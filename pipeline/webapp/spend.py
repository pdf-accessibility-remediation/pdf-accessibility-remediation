"""webapp/spend.py: the one gate every "Spend" goes through (#45, 03 §11). Nothing else in the app makes a job that may
send to the AI service, and jobs.create() refuses one that did not come from here (03 §2).

    authorize(s, kind, run, R, fingerprint) → {argv, env_set, extra}, or raises Refused(words)
    current_model_and_prompt()     decide.py's DEFAULT_MODEL and its prompt's sha256[:16], read from its source (never
                                   imported: importing it would read .env and parse arguments)

What a Spend checks, in this order, at the click:
  1. the estimate shown is the estimate on disk now: the fingerprint lib/costs.py made (the estimate without the credit,
     request.json, the digest, the model, the prompt);
  2. decide.py's DEFAULT_MODEL and prompt are still the ones the estimate used, and the model is a Claude model (the
     dollar limits hold for every model, but only Claude's token counts were compared with its bills). The job then also gets
     MODEL=<that model>, so a change while it waits in the queue cannot change the cost;
  3. the estimate fits the limits and the credit (lib/costs.py `blocked`);
  4. the book's file is still the one the estimate was made from (its sha256); after a person moved it to the Trash and
     uploaded it again, under any name, the copy found by its content (uploaded_again, #93) is sent instead.
Then the job: AUTO=1, MAX_USD, BOOK_MAX_USD (BATCH_MAX_USD for a batch) bound to the estimate shown, PAGE_READS=1 with
PAGE_READS_MAX_USD when the estimate included page readings (#49), and the person's real limits for
a figure request's doubled retry only (FIGURE_RETRY_MAX_USD, FIGURE_RETRY_BOOK_MAX_USD; docs/options.md),
the settings copied from the estimate's own job (never from a form again), paid, with the estimate's fingerprint.
Test mode (test_reply_dir / test_batch_from from --config): REPLY= (or FROM=) instead of the call; prices offline are
allowed, a missing saved reply is refused, never sent instead.
"""

import os, re, sys, json, time, datetime, contextlib
from lib import applysource, costs, requestbudget
from . import allornone as AON, config, jobs, books as BK, runmeta as RM, sharedmoney as SM


class Refused(Exception):
    """A Spend that is refused, in plain words for the page."""


CHANGED = 'The estimate changed since it was shown. Look at the new estimate.'
OUT_OF_DATE = 'The estimate is out of date. Get a new estimate.'


def _decide_source():
    return open(os.path.join(config.PIPELINE, 'decide.py'), encoding='utf-8').read()


def current_model_and_prompt():
    """(DEFAULT_MODEL, the prompt file's sha256[:16] as decide.py computes it), from decide.py's source, or (None, None)."""
    try:
        src = _decide_source()
    except OSError:
        return None, None
    m = re.search(r"^DEFAULT_MODEL = '([^']+)'", src, re.M)
    pn = re.search(r"^PROMPT_NAME = '([^']+)'", src, re.M)
    sha = None
    if pn:
        import hashlib

        for d in (
            os.path.join(config.PIPELINE, 'prompts'),
            os.path.join(config.ROOT, 'prompts'),
        ):  # as DEFAULT_PROMPT finds it
            p = os.path.join(d, pn.group(1))
            if os.path.isfile(p):
                sha = hashlib.sha256(open(p, encoding='utf-8').read().encode()).hexdigest()[:16]
                break
    return (m.group(1) if m else None), sha


def current_language_prompt():
    """The language step's prompt sha256[:16] as name_languages.py computes it (issue 118), or None."""
    try:
        src = open(os.path.join(config.PIPELINE, 'name_languages.py'), encoding='utf-8').read()
    except OSError:
        return None
    pn = re.search(r"^PROMPT_NAME = '([^']+)'", src, re.M)
    if not pn:
        return None
    import hashlib

    for d in (os.path.join(config.PIPELINE, 'prompts'), os.path.join(config.ROOT, 'prompts')):
        p = os.path.join(d, pn.group(1))
        if os.path.isfile(p):
            return hashlib.sha256(open(p, encoding='utf-8').read().encode()).hexdigest()[:16]
    return None


def current_language_model():
    """The language step's DEFAULT_MODEL, from name_languages.py's source, or None."""
    try:
        src = open(os.path.join(config.PIPELINE, 'name_languages.py'), encoding='utf-8').read()
    except OSError:
        return None
    m = re.search(r"^DEFAULT_MODEL = '([^']+)'", src, re.M)
    return m.group(1) if m else None


def current_cjk_model():
    """The model for CJK pages' readings (CJK_MODEL), from read_pages.py's source, or None."""
    try:
        src = open(os.path.join(config.PIPELINE, 'read_pages.py'), encoding='utf-8').read()
    except OSError:
        return None
    m = re.search(r"^CJK_MODEL = '([^']+)'", src, re.M)
    return m.group(1) if m else None


def page_models(est):
    """{'haw': model, 'cjk': model} of a page readings estimate, only for the kinds it has a page to send of."""
    m = est.get('models') or {}
    cjk = int(est.get('cjk_to_read') or 0)
    return {
        **({'haw': str(m.get('haw') or est.get('model') or '')} if int(est.get('to_read') or 0) > cjk else {}),
        **({'cjk': str(m.get('cjk') or '')} if cjk else {}),
    }


def language_env(est):
    """The language step as the estimate showed it (issue 118): its cap and model when it was in the estimate, else off, so a
    job never sends what the person was not shown (config.child_env keeps it off otherwise). #162: carries dictionary_settings
    (DICT_SCOPE, DICT_LANG, DICT_BRACKETS_AI) onto both paid and local-only ($0.00) language runs."""
    lg = est.get('language') if isinstance(est, dict) else None
    ds = (
        est.get('dictionary_settings')
        if isinstance(est, dict) and isinstance(est.get('dictionary_settings'), dict)
        else None
    )
    dict_env = {}
    if ds:
        if ds.get('scope'):
            dict_env['DICT_SCOPE'] = str(ds['scope'])
        if ds.get('lang'):
            dict_env['DICT_LANG'] = str(ds['lang'])
        if ds.get('brackets_ai') is not None:
            dict_env['DICT_BRACKETS_AI'] = '1' if ds['brackets_ai'] else '0'
    if not lg or est['bounds'].get('LANGUAGE_MAX_USD') is None:  # config.child_env: off unless set here
        # #123 / #162: every word form decided locally (printed reading or dictionary rule): the step runs with a $0 cap,
        # so it sends nothing (any form it would send is refused); never when the estimate left the language step out
        if (
            isinstance(est, dict)
            and est.get('language_local')
            and not any((x or {}).get('kind') == 'language' for x in est.get('left_out') or [])
        ):
            return {'LANG_TAGS': 'on', 'LANGUAGE_MAX_USD': '0.00', **dict_env}
        return {}
    return {
        'LANG_TAGS': 'on',
        'LANGUAGE_MAX_USD': f'{est["bounds"]["LANGUAGE_MAX_USD"]:.2f}',
        'LANGUAGE_MODEL': lg['model'],
        **dict_env,
    }


def last_estimate_job(s, run):
    """The run's newest estimate job that finished: its settings are the ones Spend uses."""
    ej = [
        j for j in jobs.all_jobs(s['jobs']) if j['run'] == run and j['kind'] == 'estimate' and j['status'] == 'done'
    ]  # a single run's (a batch's book: the batch's Spend)
    return ej[-1] if ej else None


def check_estimate(s, R, fingerprint, test, limits):
    """The estimate on disk, after checks 2–4; raises Refused."""
    est = costs.estimate(
        R, 'workorder', limits, credit_read=credit_read(s)
    )  # U8: a fresh "Check credit again" read counts
    if est is None:
        raise Refused('There is no estimate for this run yet: select "Get a new estimate".')
    if fingerprint != est['fingerprint']:
        raise Refused(CHANGED)
    model, prompt = current_model_and_prompt()
    if not est['claude'] or model != est['model'] or not prompt or prompt != est['prompt_sha256']:
        raise Refused(OUT_OF_DATE)  # fails closed (05 M5)
    lg = est.get('language')
    if lg and (
        not str(lg.get('model') or '').startswith('anthropic/') or lg.get('prompt_sha256') != current_language_prompt()
    ):
        raise Refused(OUT_OF_DATE)
    b = est['blocked']
    if b and not (test and b['code'] in ('offline', 'no_credit')):
        raise Refused(b['words'])
    return est


# ------------------------------------------------------------------ "Check credit again" (U8, Patrick 2026-11-07)
CREDIT_WHY = {
    None: 'The credit couldn\'t be checked when the estimate was made. Select "Check credit again".',
    'no_key': 'The app has no OpenRouter key, so the credit can\'t be checked. A key must be added outside the app. Then select "Check credit again".',
    'refused': "OpenRouter refused the app's key, so the credit can't be checked (the key may have been revoked or replaced). "
    'The key must be checked at OpenRouter. Then select "Check credit again".',
    'unreachable': 'OpenRouter couldn\'t be reached. Check this computer\'s connection, then select "Check credit again".',
    'no_limit': "The app's key is billed to an AI provider's own account and has no spending limit, so OpenRouter can't say how much is left. "
    'A limit must be set for the key at OpenRouter. Then select "Check credit again".',
    'error': 'OpenRouter didn\'t give the credit. Select "Check credit again" in a moment.',
}


def _credit_p(s):
    return os.path.join(s['jobs'], SM.CREDIT_FILE)


def credit_saved(s):
    """The last credit read by "Check credit again": {usd, why, at}, or {} (none, or older than sharedmoney.CREDIT_FRESH)."""
    return SM.saved_credit(s['jobs'])


def credit_read(s):
    """A fresh read's dollars for the checks, or None (the estimates' own credit is used as before)."""
    d = credit_saved(s)
    v = d.get('usd')
    return (costs.KeyLimit if d.get('key_limit') else float)(v) if isinstance(v, (int, float)) else None


def check_credit(s):
    """ "Check credit again": read the credit now (no book content is sent, nothing is paid), keep it for CREDIT_FRESH, with what the running jobs
    had been charged by then (sent) and which had just ended (over), so that no charge counts twice or not at all."""
    from . import credit as CR

    J = s['jobs']
    with jobs.locked(J):
        al, t = jobs.all_jobs(J), time.time()
        over = SM.just_over(al, t, lambda j: jobs.group_alive(J, j))
    sent = SM.sent_so_far(al)
    usd, why = CR.check()  # stored as it is, test mode too (21-L1): a failed read is no
    #   credit (test mode lets that through), never $0.00
    d = {
        'usd': round(usd, 4) if usd is not None else None,
        'why': why,
        'at': datetime.datetime.now().isoformat(timespec='seconds'),
        't': t,
        **({'key_limit': True} if isinstance(usd, costs.KeyLimit) else {}),
        **({'sent': sent} if sent else {}),
        **({'over': over} if over else {}),
    }
    with contextlib.suppress(OSError):  # a full disk: the figure of the last time stays, whole
        os.makedirs(s['jobs'], exist_ok=True)
        AON.write_json(_credit_p(s), d)
    return d


def credit_words(s):
    """Why the credit isn't known, in plain words, for the run and batch pages."""
    d = credit_saved(s)
    return CREDIT_WHY.get(d.get('why'), CREDIT_WHY['error']) if d else CREDIT_WHY[None]


def credit_unread(why):
    """The refusal of a click whose credit read failed (why: its reason). The same words, but the way on is the button that was selected, which
    reads the credit again: "Check credit again" isn't on these pages."""
    words = CREDIT_WHY.get(why or 'error', CREDIT_WHY['error'])
    return 'Nothing was started. ' + words.replace('"Check credit again"', 'the button again')


# ------------------------------------------------------------------ beside the other paid jobs (webapp/sharedmoney.py)
def _read_at(*paths):
    """When an estimate was made, so also when it read the credit: the oldest of its files; 0 when that can't be told."""
    try:
        return min((os.path.getmtime(p) for p in paths), default=0.0)
    except OSError:
        return 0.0


def _credit_figure(s, usd=None, t=0.0):
    """The credit to compare with: a fresh "Check credit again", else the estimate's own (usd, read at t)."""
    d, fresh = credit_saved(s), credit_read(s)
    return SM.read_figure({**d, 'usd': fresh}) if fresh is not None else SM.figure(usd, t)


def beside_others(s, job, a, usd=None, t=0.0):
    """The approval `a` ({argv, env_set, extra}) with what jobs.create() checks again under its lock, or Refused: the job has to fit its batch's
    limit and the credit together with what the other waiting and running jobs may still spend. When the figure for the credit was read before one
    of them was charged, or is too low, the credit is read again first (free). When that fails, the last figure still counts, with every running job at
    its maximum; but once a job has ended since that figure, nothing tells what is left, so nothing is started."""
    if a['extra']['test']:
        return a
    J, L = s['jobs'], costs.limits_of(s)
    al, credit = jobs.all_jobs(J), _credit_figure(s, usd, t)
    over = jobs.beside_others(J, job, al, L, credit)
    # a job of $0 goes on from saved replies: no credit is needed
    if SM.approved(job) and ((credit and SM.stale(al, credit)) or (over and over.credit)):
        for _ in range(2):  # when a job ended during the read, the figure may lack its charge: both are read once more
            read = check_credit(s)
            again, al = SM.read_figure(read), jobs.all_jobs(J)
            if not again and SM.ended_since(al, credit):
                raise Refused(credit_unread(read.get('why')))
            credit = again or credit
            over = jobs.beside_others(J, job, al, L, credit)
            if not (again and over and over.credit and SM.ended_since(al, credit)):
                break
    if over:
        raise Refused(over.words)
    a['extra']['money'] = {'limits': L, 'credit': credit}
    return a


def blocked(s, kind, R, est, check=False):
    """A single run's estimate's `blocked` for the page, or {code: 'held', words} when only the other waiting and running jobs are in the way."""
    if est['blocked'] or s.get('test_reply_dir'):
        return est['blocked']
    run = os.path.relpath(os.path.realpath(R), os.path.realpath(s['runs']))
    return held_by_others(s, SM.asked(kind, run, R, est['ceiling_usd'], check), est['credit_usd'])


def batch_held(s, label, B, total):
    """blocked() for a batch that fits its limit and the credit on its own."""
    return held_by_others(s, SM.asked('batch', f'batches/{label}', B, total['ceiling_usd']), total['credit_usd'])


def held_by_others(s, job, usd=None):
    over = jobs.beside_others(
        s['jobs'], job, jobs.all_jobs(s['jobs']), costs.limits_of(s), _credit_figure(s, usd), 'page'
    )
    return {'code': 'held', 'words': over.words} if over and over.held else None


MOVED = (
    'This PDF was moved to the Trash. To continue, recover it from Trash in My Workspace on the home page, or upload the same PDF '
    'again with "Choose PDFs", then try again.'
)  # #96: Recover


def _sha_now(p):
    """The file's sha256 read now, never from the shared cache (a copy found again is checked afresh before it is used)."""
    import hashlib

    h = hashlib.sha256()
    try:
        with open(p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
    except OSError:
        return None
    return h.hexdigest()


def uploaded_again(s, ej):
    """An estimate job's PDF that a person moved to the Trash (#45 D8) and uploaded again, under any file name (#93, review
    09 M1): the copy found by its content in samples/ or uploads/, its sha256 checked afresh, or None (the job's own file is
    still there, it was not moved by the app, or no copy is back). Its content is the estimate's, byte for byte, and the
    estimate's fingerprint covers only the run folder's files (lib/costs.py), so the estimate stays valid for it."""
    src = ej['argv'][2] if len(ej.get('argv') or []) > 2 else None
    sha = ej.get('book_sha')
    if not src or not sha or os.path.isfile(src):
        return None
    from . import runs as RN

    if not RN.moved_words(s, sha):
        return None
    p = RN.find_original(s, sha, os.path.basename(src))
    return p if p and _sha_now(p) == sha else None


def current_check_prompt():
    """The AI check of a hand edit's prompt (handedit_check_v3.md): its sha256[:16] as handedit_check.py computes it, or None."""
    import hashlib
    from lib import hecheck

    p = hecheck.prompt_path(
        config.PIPELINE
    )  # the one lookup handedit_check.py uses, so the two always read the same file
    return hashlib.sha256(open(p, encoding='utf-8').read().encode()).hexdigest()[:16] if p else None


def authorize_handedit_check(s, run, R, fingerprint, asks=None):
    """The AI's check of a hand edit (#100), for an edited copy waiting for its first review: the estimate shown is the one on disk
    now, the model and instructions are the ones it used, and it fits the limits and the credit. The job runs handedit_check.py with
    AUTO=1 and the estimate's caps (MAX_USD, BOOK_MAX_USD). Test mode: --reply with <test_reply_dir>/handedit_check.txt, no request.
    asks not None (#179): the reviewer's requests after a finished check. The estimate is the one for those requests
    (_handedit/ai_ask_estimate.json, which holds them), the posted requests must be exactly its own, and the job runs
    handedit_check.py --asks with the estimate's requests written to _handedit/ai_asks.json (test mode: handedit_ask.txt).
    The job also carries what was approved, so that nothing else is sent (webapp/stillapproved.py, lib/sendcheck.py): the edited copy, which must
    still be the one that was brought back, the requests, and the estimate's own fingerprint of what it would send (--plan)."""
    test = bool(s.get('test_reply_dir'))
    ask = asks is not None
    est = costs.estimate(R, 'handedit_ask' if ask else 'handedit_check', costs.limits_of(s), credit_read=credit_read(s))
    if est is None:
        raise Refused(
            'There is no estimate for these requests yet: select "Get an estimate".'
            if ask
            else 'There is no estimate for this check yet: select "Get an estimate".'
        )
    if fingerprint != est['fingerprint'] or (ask and asks != est['asks']):
        raise Refused(CHANGED)
    model, _ = current_model_and_prompt()
    if (
        not est['claude']
        or model != est['model']
        or not est.get('prompt_sha256')
        or est['prompt_sha256'] != current_check_prompt()
    ):
        raise Refused(OUT_OF_DATE)  # fails closed
    b = est['blocked']
    if b and not (test and b['code'] in ('offline', 'no_credit')):
        raise Refused(b['words'])
    from lib import editlinks, hecheck
    from .failures import EDITED_PDF

    sha = _sha_now(hecheck.edited_copy(R))
    if not sha or sha != ((editlinks.hand_edit(R) or {}).get('edited') or {}).get('sha256'):
        raise Refused(EDITED_PDF.text)
    argv = [sys.executable, 'handedit_check.py', R, f'--pdf-sha256={sha}', f'--plan={est["plan"]}']
    if ask:
        jobs.refuse_busy(s['jobs'], run, R, 'spend')  # before a waiting job's own requests are written over
        asks_path = hecheck.save_asks(R, est['asks'])  # the estimate's own, never the page's
        argv += ['--asks', asks_path, f'--asks-sha256={_sha_now(asks_path)}']
    if test:
        reply = os.path.join(s['test_reply_dir'], 'handedit_ask.txt' if ask else 'handedit_check.txt')
        if not os.path.isfile(reply):
            raise Refused(
                'There is no saved test reply for these requests.'
                if ask
                else 'There is no saved test reply for this check.'
            )
        argv += ['--reply', reply]
        env = {}
    else:
        env = {
            'AUTO': '1',
            'MAX_USD': f'{est["bounds"]["MAX_USD"]:.2f}',
            'BOOK_MAX_USD': f'{est["bounds"]["BOOK_MAX_USD"]:.2f}',
        }
        argv += ['--model', est['model']]
    extra = {
        'fingerprint': fingerprint,
        'started_by_click': datetime.datetime.now().isoformat(timespec='seconds'),
        'shown': {
            'ceiling_usd': est['ceiling_usd'],
            'per_call_ceiling_usd': est['per_call_ceiling_usd'],
            'expected_usd': None,
            'bounds': est['bounds'],
            'model': est['model'],
        },
        'test': test,
        'what': ('The AI requests for the hand edit' if ask else 'The AI check of the hand edit')
        + (' (test: a saved reply)' if test else ''),
    }
    a = {'argv': argv, 'env_set': env, 'extra': extra}
    at = _read_at(os.path.join(R, hecheck.ASK_ESTIMATE if ask else hecheck.ESTIMATE))
    return beside_others(s, SM.asked('spend', run, R, est['ceiling_usd'], check=True), a, est['credit_usd'], at)


def current_ocr_lang(R=None, kind=None):
    """ "Suggest language with AI" (#211): (the model it uses now, its prompt's sha256[:16]), as suggest_ocr_lang.py reads them
    (OCR_LANG_AI_MODEL, else lib/ocrlang.py DEFAULT_MODEL; the question's prompt: prompts/ocr_lang_cjk_v1.md for a question
    about Chinese, Japanese or Korean text, else prompts/ocr_lang_v1.md), or (model, None) without the prompt file."""
    from lib import ocrlang

    model = os.environ.get('OCR_LANG_AI_MODEL') or ocrlang.DEFAULT_MODEL
    p = ocrlang.prompt_path(config.PIPELINE, ocrlang.prompt_file(ocrlang.scope(R, kind) if R else 'all'))
    return model, (ocrlang.prompt_sha(open(p, encoding='utf-8').read()) if p else None)


def authorize_ocr_lang(s, run, R, fingerprint, argv, kind, codes, sha):
    """ "Suggest language with AI" (#211): the estimate shown is the one on disk now, made for this PDF (sha256), this question
    and these languages, with today's model and instructions (an Anthropic model: the cost guard of the other steps), and it
    fits the check's own cap, the limits and the credit. The job runs suggest_ocr_lang.py with AUTO=1, the estimate's caps
    (OCR_LANG_MAX_USD, BOOK_MAX_USD) and --plan, so what is sent is exactly what the estimate covered. Test mode: --reply with
    <test_reply_dir>/ocr_lang.txt, no request."""
    test = bool(s.get('test_reply_dir'))
    est = costs.estimate(R, 'ocr_lang', costs.limits_of(s), credit_read=credit_read(s))
    if est is None:
        raise Refused('There is no estimate for this check yet: select "Suggest language with AI".')
    if fingerprint != est['fingerprint']:
        raise Refused(CHANGED)
    model, prompt = current_ocr_lang(R, kind)
    if (
        not est['claude']
        or model != est['model']
        or not prompt
        or est.get('prompt_sha256') != prompt
        or est.get('pdf_sha256') != sha
        or est.get('kind_of_question') != kind
        or est.get('choices') != list(codes)
        or not est.get('plan_sha256')
    ):
        raise Refused(OUT_OF_DATE)  # fails closed
    b = est['blocked']
    if b and not (test and b['code'] in ('offline', 'no_credit')):
        raise Refused(b['words'])
    argv = list(argv) + ['--plan', est['plan_sha256'], f'--pdf-sha256={sha}']
    if test:
        reply = os.path.join(s['test_reply_dir'], 'ocr_lang.txt')
        if not os.path.isfile(reply):
            raise Refused('There is no saved test reply for this check.')
        argv += ['--reply', reply]
        env = {}
    else:
        env = {
            'AUTO': '1',
            'OCR_LANG_MAX_USD': f'{est["bounds"]["OCR_LANG_MAX_USD"]:.2f}',
            'BOOK_MAX_USD': f'{est["bounds"]["BOOK_MAX_USD"]:.2f}',
        }
        argv += ['--model', est['model']]
    extra = {
        'fingerprint': fingerprint,
        'started_by_click': datetime.datetime.now().isoformat(timespec='seconds'),
        'shown': {
            'ceiling_usd': est['ceiling_usd'],
            'per_call_ceiling_usd': est['per_call_ceiling_usd'],
            'expected_usd': None,
            'bounds': est['bounds'],
            'model': est['model'],
        },
        'test': test,
        'what': 'The AI language check of the scanned pages' + (' (test: a saved reply)' if test else ''),
    }
    a = {'argv': argv, 'env_set': env, 'extra': extra}
    at = _read_at(os.path.join(R, '_intake', 'ai_lang_estimate.json'))
    return beside_others(s, SM.asked('ocr-lang', run, R, est['ceiling_usd']), a, est['credit_usd'], at)


def authorize(s, kind, run, R, fingerprint, asks=None):
    """A single run's Spend (kind 'workorder'), "Ask the AI again" for a run held at its review stop (kind 'retry', #151), or
    the AI's check of a hand edit (kind 'handedit_check', #100). Returns {argv, env_set, extra} for jobs.create(kind='spend' or
    'ai-retry', paid=True)."""
    if RM.refusal(R, 'spend'):
        raise Refused(RM.message(R).text)  # before any estimate is read
    if kind == 'retry':
        return authorize_retry(s, run, R, fingerprint)
    if kind == 'handedit_check':
        return authorize_handedit_check(s, run, R, fingerprint)
    if kind == 'handedit_ask':
        return authorize_handedit_check(s, run, R, fingerprint, asks if isinstance(asks, list) else [])
    if kind != 'workorder':
        raise Refused("This kind of AI step can't be sent from here yet.")
    test = bool(s.get('test_reply_dir'))
    L = costs.limits_of(s)
    est = check_estimate(s, R, fingerprint, test, L)
    ej = last_estimate_job(s, run)
    if not ej:
        raise Refused('There is no estimate for this run yet: select "Get a new estimate".')
    argv = [*ej['argv'], f'--pdf-sha256={ej.get("book_sha")}']  # the script asks again right before it sends
    src = argv[2] if len(ej['argv']) > 2 else None
    if not src or not os.path.isfile(src) or BK.hashes(s, [src]).get(src) != ej.get('book_sha'):
        back = uploaded_again(s, ej)  # moved to the Trash, then uploaded again: the copy is used
        if back:
            argv[2] = back
        else:
            from . import runs as RN

            if RN.moved_words(s, ej.get('book_sha')) and not (src and os.path.isfile(src)):
                raise Refused(MOVED)  # D8: no copy back yet
            raise Refused(
                "This PDF's file has changed or is gone since the estimate. Go back to the home page and start a new run."
            )
    keep = {
        k: v
        for k, v in (ej.get('env_set') or {}).items()
        if k in ('OCR_LANG', 'REOCR', 'REOCR_PAGES', 'KEEP_CJK_PAGES')
    }  # #121, review 06: the intake it was estimated on
    keep['REVIEW'] = '1'  # every app run stops for review (D2, Patrick 2026-11-06), whatever an older job file says
    if test:
        reply = os.path.join(s['test_reply_dir'], f'{ej["argv"][3]}.txt')
        if not os.path.isfile(reply):
            raise Refused('There is no saved test reply for this book.')
        env = {**keep, 'REPLY': reply, 'INTAKE_REUSE': '1'}
    else:
        env = {**keep, 'AUTO': '1', 'MAX_USD': f'{est["bounds"]["MAX_USD"]:.2f}', 'MODEL': est['model']}
        if est['bounds'].get('BOOK_MAX_USD') is not None:
            env['BOOK_MAX_USD'] = f'{est["bounds"]["BOOK_MAX_USD"]:.2f}'
        env.update(costs.retry_env(L))
        if (
            est['bounds'].get('PAGE_READS_MAX_USD') is not None
        ):  # #49: the pages read whole, as the estimate showed them
            env.update(PAGE_READS='1', PAGE_READS_MAX_USD=f'{est["bounds"]["PAGE_READS_MAX_USD"]:.2f}')
        env.update(language_env(est))  # #118: the language step only as the estimate showed it
        env['SHOWN_CEILING_USD'] = (
            f'{est["ceiling_usd"]:.4f}'  # round 20 (Patrick): the figures shown and agreed to at the click,
        )
        if (est['expected'] or {}).get(
            'usd'
        ) is not None:  # recorded by decide.py into run.json, so the cost line reads them
            env['SHOWN_EXPECTED_USD'] = f'{est["expected"]["usd"]:.4f}'
        if env.get('LANG_TAGS') == 'on':  # review 33 F1: the word forms the run page said were held back
            from lib import aistatus

            try:
                with open(os.path.join(R, 'language_estimate.json'), encoding='utf-8') as f:
                    shown = json.load(f)
            except (OSError, ValueError):
                shown = None
            env['LANG_HELD_SHOWN'] = str(aistatus.held_count(shown))
    extra = {
        'fingerprint': fingerprint,
        'started_by_click': datetime.datetime.now().isoformat(timespec='seconds'),
        'shown': {
            'ceiling_usd': est['ceiling_usd'],
            'per_call_ceiling_usd': est['per_call_ceiling_usd'],
            'expected_usd': (est['expected'] or {}).get('usd'),
            'bounds': est['bounds'],
            'model': est['model'],
        },
        'test': test,
        **{k: ej.get(k) for k in ('book_sha', 'book_name', 'book_file', 'run_name')},
    }
    a = {'argv': argv, 'env_set': env, 'extra': extra}
    at = _read_at(os.path.join(R, 'run.json'))
    return beside_others(s, SM.asked('spend', run, R, est['ceiling_usd']), a, est['credit_usd'], at)


# ------------------------------------------------------------------ "Ask the AI again" (#151: a run held at its review stop)
# run_api.sh's AI_RETRY=1 sends the next unfinished part (lib/aistatus.py retry_parts: the page readings first, else the
# language step); its stop wrote that part's estimate (or the app's "Get a new estimate" did). The click is checked
# against that estimate as it was shown (retry_fingerprint), the limits, the credit and, for a batch's PDF, what is left
# of the batch's limit; the job is then bound to the "Max Estimated Cost" shown.
RETRY_FILES = {'pages': 'page_reads_retry_estimate.json', 'language': 'language_retry_estimate.json'}
TEST_MODE = "This isn't available in test mode."
NO_RETRY_ESTIMATE = 'There is no estimate for asking the AI again yet. Select "Get a new estimate".'
RETRY_CHANGED = 'The estimate changed since it was shown. Select "Get a new estimate" and look at the new cost.'
NOTHING_TO_RETRY = 'Nothing that the AI can be asked again is missing in this run.'


def _load(p):
    return RM.load(p)


def retry_fingerprint(R, part):
    """sha256 over the part's retry estimate file, language_run.json and page_reads_run.json (a missing file counts as
    missing): what the card showed, so the job sends only that."""
    import hashlib

    h = hashlib.sha256(f'{part}\0'.encode())
    for f in (RETRY_FILES.get(part) or '-', 'language_run.json', 'page_reads_run.json'):
        try:
            b = open(os.path.join(R, f), 'rb').read()
        except OSError:
            b = b'\0missing'
        h.update(f.encode() + b'\0' + b + b'\0')
    return h.hexdigest()


def retry_estimate(R, part):
    """The part's retry estimate (a dict), or None."""
    d = _load(os.path.join(R, RETRY_FILES[part])) if part in RETRY_FILES else None
    return d if isinstance(d, dict) else None


def retry_refusal(R):
    """Why this run can't be asked again, as run_api.sh refuses it (in plain words), or None."""
    if not os.path.isfile(os.path.join(R, 'workorder.ai.json')) or os.path.isfile(os.path.join(R, 'record.json')):
        return "This run isn't waiting for its review, so there is nothing to ask the AI again."
    if os.path.isfile(os.path.join(R, 'review.json')):
        return 'The review is finished: its decisions are being applied.'
    if os.path.isfile(os.path.join(R, 'review_decisions.json')):
        return "A review of this run was started, so the AI can't be asked again."
    if os.path.isfile(os.path.join(R, 'ai_override.json')):
        return "The review was opened without the missing suggestions, so the AI can't be asked again."
    try:
        applysource.stopped_for_retry(R)
    except ValueError as damaged:
        return str(damaged)
    return None


def retry_check(s, run, R, worst, per_call):
    """The limits, the batch's limit and the credit for a retry costing up to `worst` (one request up to `per_call`);
    raises Refused."""
    L = costs.limits_of(s)
    if per_call > L['per_call_usd']:
        raise Refused(costs.over_limit_words('per_call', per_call, L['per_call_usd']))
    lost = RM.costs_message(run, R)
    if lost:
        raise Refused(lost.text)
    spent, unknown = costs.book_spent(R), requestbudget.run_not_known(R)
    if spent + unknown + worst > L['per_book_usd']:
        raise Refused(costs.over_limit_words('per_book', worst, L['per_book_usd'], spent, unknown))
    if over := _over_batch(s, run, R, worst):  # a batch's PDF: what is left of the batch's limit
        raise Refused(over.words)
    credit = credit_read(s)  # a fresh "Check credit again" read, else one now (free: nothing of the book is sent)
    if credit is None or worst > credit:  # credit may have been added since
        read = check_credit(s)
        credit = read.get('usd')
        if credit is None:
            raise Refused(credit_unread(read.get('why')))
    if worst > credit:
        raise Refused(
            f'Asking the AI again could cost up to ${costs.up(worst):.2f}, more than the ${credit:.2f} of credit left.'
        )
    return L


def _over_batch(s, run, R, worst):
    """Why a retry costing up to `worst` doesn't fit what its batch's limit has left beside the waiting and running jobs, or None."""
    J = s['jobs']
    return jobs.beside_others(J, SM.asked('ai-retry', run, R, worst), jobs.all_jobs(J), costs.limits_of(s), None)


def _retry_cap(s, run, R, worst):
    """The limit that the retry's step gets: its worst case up to the cent, and never more than the batch has left."""
    cap, J = costs.round_up(worst), s['jobs']
    if RM.in_batch(run):
        others = SM.unfinished(jobs.all_jobs(J), lambda j: jobs.group_alive(J, j))
        room = SM.batch_room(SM.asked('ai-retry', run, R, worst), others, costs.limits_of(s)['per_batch_usd'])
        cap = max(worst, min(cap, room.left if room else worst))
    return cap


def _retry_requests(part, est):
    return int(est.get('to_read' if part == 'pages' else 'to_send') or 0)


def retry_why(s, run, R, part, est):
    """Why the page can't offer "Ask the AI again" for this estimate, or None: it is missing or was refused, or there isn't room for it beside the
    jobs that wait or run."""
    if est and isinstance(est.get('refused'), dict):
        return est['refused'].get('words') or 'Asking the AI again was left out for its cost.'
    if not est or not _retry_requests(part, est):
        return NO_RETRY_ESTIMATE
    worst = float(est.get('worst_case_usd') or 0)
    over = _over_batch(s, run, R, worst)
    held = None if over else held_by_others(s, SM.asked('ai-retry', run, R, worst))
    return over.words if over else held['words'] if held else None


def authorize_retry(s, run, R, fingerprint):
    """ "Ask the AI again" (#151): AI_RETRY=1 AUTO=1 bash run_api.sh, in the run's folder (RUN_DIR) with the settings it
    stopped with (review_stop.json), its part's limit bound to the estimate shown and BOOK_MAX_USD to the per-PDF limit."""
    if s.get('test_reply_dir') or s.get('test_batch_from'):
        raise Refused(TEST_MODE)
    why = retry_refusal(R)
    if why:
        raise Refused(why)
    from lib import aistatus

    st = aistatus.status(R)
    part = aistatus.retry_parts(st)
    if not st['held'] or not part:
        raise Refused(NOTHING_TO_RETRY)
    est = retry_estimate(R, part)
    if est is None:
        raise Refused(NO_RETRY_ESTIMATE)
    if fingerprint != retry_fingerprint(R, part):
        raise Refused(RETRY_CHANGED)
    if isinstance(est.get('refused'), dict):
        raise Refused(est['refused'].get('words') or 'Asking the AI again was left out for its cost.')
    if not _retry_requests(part, est):
        raise Refused(NO_RETRY_ESTIMATE)
    sends = (
        page_models(est) if part == 'pages' else {'language': str(est.get('model') or '')}
    )  # the model of each request to send
    model = str(est.get('model') or '')
    if part == 'pages' and 'haw' not in sends and not model.startswith('anthropic/'):
        model = sends['cjk']  # only CJK pages are left to send
    if not all(x.startswith('anthropic/') for x in sends.values()):
        raise Refused(
            "The AI model set for the app isn't one whose cost the app can check, so it can't be sent from here."
        )
    if part == 'language' and est.get('prompt_sha256') != current_language_prompt():
        raise Refused(OUT_OF_DATE)
    worst = float(est.get('worst_case_usd') or 0)
    per_call = float(est.get('per_page_worst_usd' if part == 'pages' else 'per_call_worst_usd') or 0)
    L = retry_check(s, run, R, worst, per_call)
    from . import runs as RN

    src, why = RN.first_original(s, R)
    if why:
        raise Refused(why.replace('Applying the reviewed decisions requires', 'Asking the AI again requires'))
    # what first_original() has just found the file by
    sha = RM.original(R)['sha256'] or RM.source(_load(os.path.join(R, '_audit', 'digest.json')))['sha256']
    stop = applysource.stopped_for_retry(R)
    se = stop.get('env', {})
    most = _retry_cap(s, run, R, worst)
    cap = f'{most:.2f}' if round(most, 2) == most else f'{most:.6f}'
    env = {
        'RUN_DIR': R,
        **{k: str(v) for k, v in se.items() if k in ('OCR_LANG', 'INTAKE_REUSE', 'INTAKE', 'OUT') and v},
        'AI_RETRY': '1',
        'AUTO': '1',
        'BOOK_MAX_USD': f'{L["per_book_usd"]:.2f}',
    }
    other = se.get(
        'LANGUAGE_MODEL' if part == 'pages' else 'MODEL'
    )  # the other step's model, as the run had it (Claude only)
    if part == 'pages':
        env.update(
            MODEL=model, PAGE_READS_MAX_USD=cap, **({'PAGE_READS_CJK_MODEL': sends['cjk']} if 'cjk' in sends else {})
        )
        if str(other or '').startswith('anthropic/'):
            env['LANGUAGE_MODEL'] = other
    else:
        env.update(LANGUAGE_MODEL=model, LANGUAGE_MAX_USD=cap)
        if str(other or '').startswith('anthropic/'):
            env['MODEL'] = other
    name_, label_ = stop.get('name') or os.path.basename(os.path.dirname(R)), os.path.basename(R)
    p_ = run.split('/')
    if p_[0] == 'batches' and len(p_) == 3:
        name_, label_ = p_[2], p_[1]  # a batch's PDF: runs/batches/<label>/<name>
    x = est.get('expected') if isinstance(est.get('expected'), dict) else {}
    extra = {
        'fingerprint': fingerprint,
        'started_by_click': datetime.datetime.now().isoformat(timespec='seconds'),
        'part': part,
        'shown': {
            'part': part,
            'ceiling_usd': worst,
            'max_usd': most,
            'expected_usd': x.get('usd'),
            'model': model,
        },
        'test': False,
        'book_sha': sha,
    }
    argv = ['bash', 'run_api.sh', src, name_, label_, f'--pdf-sha256={sha}']
    return beside_others(s, SM.asked('ai-retry', run, R, most), {'argv': argv, 'env_set': env, 'extra': extra})


def authorize_batch(s, label, books_list, total, fingerprint, list_sha256, pdfs_sha256):
    """A batch's Spend: books_list is the app's book list file, total the costs.batch() shown (its fingerprint checked by
    the caller against the one shown). list_sha256: the list's fingerprint, and pdfs_sha256 that of the PDFs in it, which the approval covers: batch_api.sh runs
    no other list and no other PDFs.
    Returns {argv, env_set, extra}."""
    test_from = s.get('test_batch_from')
    jobs_n = str(int(s.get('batch_jobs') or 10))  # books in progress at once inside the batch (one place of max_jobs)
    if test_from:
        env = {'AUTO': '1', 'FROM': test_from, 'JOBS': jobs_n}  # FROM: every book runs from a saved reply (REPLY=)
    else:
        model, prompt = current_model_and_prompt()
        models = {b['estimate']['model'] for b in total['books'] if b.get('estimate')}
        prompts = {b['estimate']['prompt_sha256'] for b in total['books'] if b.get('estimate')}
        if not model or models - {model} or not model.startswith('anthropic/') or not prompt or prompts - {prompt}:
            raise Refused(OUT_OF_DATE)
        if total['blocked']:
            raise Refused(total['blocked'][0][1]['words'])
        if not total['fits']['batch']:
            raise Refused(costs.batch_over_words(total))
        if total['fits']['credit'] is False:
            raise Refused(
                f'This batch could cost up to ${costs.up(total["ceiling_usd"]):.2f}, more than the ${total["credit_usd"]:.2f} of credit left.'
            )
        if total['credit_usd'] is None and total['sends']:
            raise Refused("The credit couldn't be checked, so the cost can't be compared with it.")
        env = {'AUTO': '1', 'JOBS': jobs_n, 'BATCH_MAX_USD': f'{total["bounds"]["BATCH_MAX_USD"]:.2f}', 'MODEL': model}
        if total['bounds'].get('MAX_USD'):
            env['MAX_USD'] = f'{total["bounds"]["MAX_USD"]:.2f}'
        if total['bounds'].get('BOOK_MAX_USD'):
            env['BOOK_MAX_USD'] = (
                f'{total["bounds"]["BOOK_MAX_USD"]:.2f}'  # the largest book's total (#63): decide.py holds each book to it
            )
        env.update(costs.retry_env(costs.limits_of(s)))
        if total['bounds'].get(
            'PAGE_READS_MAX_USD'
        ):  # #49: some books have pages read whole; each is held to the largest's cap
            env.update(PAGE_READS='1', PAGE_READS_MAX_USD=f'{total["bounds"]["PAGE_READS_MAX_USD"]:.2f}')
        if total['bounds'].get('LANGUAGE_MAX_USD'):  # #118: each book's language step held to the largest's cap
            env.update(LANG_TAGS='on', LANGUAGE_MAX_USD=f'{total["bounds"]["LANGUAGE_MAX_USD"]:.2f}')
        elif total.get('language_local'):  # #123: only forms decided by a printed reading: the step, sending nothing
            env.update(LANG_TAGS='on', LANGUAGE_MAX_USD='0.00')
    env['REVIEW'] = '1'  # every book stops for review (D2a, Patrick 2026-11-06)
    x = (
        total.get('expected') or {}
    )  # a figure only when every PDF to send has one: a part of them would mislead after the run
    extra = {
        'fingerprint': fingerprint,
        'started_by_click': datetime.datetime.now().isoformat(timespec='seconds'),
        'shown': {
            'ceiling_usd': total['ceiling_usd'],
            'bounds': total['bounds'],
            'expected_usd': x.get('usd') if x.get('books') == x.get('of') else None,
            'spent_usd': total['spent_usd'],
            'retry_usd': total['retry_usd'],
        },
        'test': bool(test_from),
    }
    argv = ['bash', 'batch_api.sh', label, f'--list-sha256={list_sha256}', f'--pdfs-sha256={pdfs_sha256}', books_list]
    if not test_from:  # what it may spend now: its limit without what the batch had cost before
        most = total['bounds']['BATCH_MAX_USD'] - total['spent_usd'] - total['not_known_usd']
        extra['shown']['max_usd'] = (
            max(total['ceiling_usd'], requestbudget.rounded_down(most)) if total['sends'] else 0.0
        )
    R = os.path.join(s['runs'], 'batches', label)
    at = _read_at(*(os.path.join(b['R'], 'run.json') for b in total['books'] if b.get('estimate')))
    job = SM.asked('batch', f'batches/{label}', R, extra['shown'].get('max_usd'))
    return beside_others(s, job, {'argv': argv, 'env_set': env, 'extra': extra}, total['credit_usd'], at)
