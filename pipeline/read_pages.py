"""read_pages.py: whole-page AI readings of scanned Hawaiian pages (issue #49) and of scanned pages with Chinese,
Japanese or Korean text (#119). PAID, its own step after decide.py.

    python read_pages.py AUDIT_DIR RUN_DIR [--dry-run] [--model ID] [--max-usd N]

The audit lists the scanned pages where most words have Hawaiian shape (AUDIT_DIR/page_reads.json, images in
page_reads/). Tesseract has no Hawaiian model, so their OCR lost the ʻokina and kahakō. Each page image goes to the
model in its own request, with prompts/page_reading_v1.md: it transcribes the page exactly as printed. The readings are
added to RUN_DIR/workorder.json as `page_readings` [{page, text}]; apply.py gives each OCR word its reading at its own
place (ActualText), and the report asks a person who reads Hawaiian to check every page.

A page chosen only for a passage of running Hawaiian (#227; the listing's `passages`) is sent and read whole, as any other, and its
reading carries the `passages`: apply.py may then change the words of those passages and no others (lib/pagereads.align_passages).

CJK pages (#119; the audit's kind cjk: scanned pages whose OCR text holds CJK) are read with their own prompt
(prompts/page_reading_cjk_v1.md) and their own model, PAGE_READS_CJK_MODEL or --cjk-model (default Claude Sonnet 5.6,
CJK_MODEL below: on 111 fresh test pages it made fewer errors than Gemini 3.8 Flash, the default before it, on 33 pages
and more on one, at about $0.019 a page; docs/cjk-ocr.md). A reply that refuses instead of reading (Sonnet 5.5
refused one test page as copyrighted, on every run; 5.6 none) is recorded as finish "refused" and never used. Their
readings go into page_readings with kind "cjk"; apply.py matches them to the OCR's lines (lib/cjkocr.py).

    RUN_DIR/page_reads_run.json   model, prompt, the estimate, and each page's reply, model, usage and cost

Pages are read AI_PARALLEL at a time (lib/aisend.py, #135 (parallel requests)). A failure is sent once more after a pause
(60 s after a 429, 20 s otherwise), and a page reading cut off is sent once more with twice the room (up to the model's
output limit), each only when its worst case fits this step's limit, the PDF's and the credit; never more than two charged calls a
page. page_reads_run.json keeps one finished entry per page, with both calls' costs in its cost_usd; the pages being read
are listed in `in_flight` with their worst case, and an interruption (Ctrl+C) keeps them in `stopped_in_flight`, counted
toward the PDF's limit (lib/costs.pages_paid), never as money spent. What such a page had paid for its first try (`paid_usd`) is
money spent, and counts from there until the page is finished and `cost_usd` has it.
A page already read from the same image, for the same kind of text, is kept, whichever model read it and with whichever version
of the prompt, and never paid for again; only the rest is sent (#227). It goes to the model named (--model, --cjk-model), else
to the one that read the last finished page of its kind, else to the default. When kept pages were read by another model,
`earlier_models` names it beside `model`; with another version of the prompt, `earlier_prompts` its hash beside `prompt_sha256`
(today's). --dry-run prints the estimate, writes it to RUN_DIR/page_reads_estimate.json (what the app's cost estimate adds to the book's, lib/costs.py)
and stops; it writes the file before the cap check, so the app sees an estimate over the default cap and judges it by its
own limits. The step refuses before any call when the worst case passes --max-usd (PAGE_READS_MAX_USD, default 25, lib/costs.py) or the credit.
The API key comes from OPENROUTER_API_KEY or the nearest .env, as for decide.py.
"""

import sys, os, re, json, time, base64, hashlib, argparse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import pagereads, costhistory, costs, aisend, cjkocr, requestbudget, settings
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)

CJK_MODEL = 'anthropic/claude-sonnet-5.6'  # CJK pages' own default, set apart from decide.py's DEFAULT_MODEL

ap = argparse.ArgumentParser()
ap.add_argument('audit_dir')
ap.add_argument('run_dir')
ap.add_argument('--dry-run', action='store_true')
ap.add_argument(
    '--model',
    default=None,
    help="OpenRouter model id (default: the one that made this run's last finished reading, else the run's work-order model, else decide.py's DEFAULT_MODEL)",
)
ap.add_argument(
    '--max-usd',
    type=float,
    default=float(settings.get('PAGE_READS_MAX_USD') or costs.DEFAULT_LIMITS['page_reads_usd']),
    help='the limit on what this step could cost, in dollars',
)
ap.add_argument(
    '--book-max-usd',
    type=float,
    default=float(settings.get('BOOK_MAX_USD') or costs.DEFAULT_LIMITS['per_book_usd']),
    help="the PDF's limit, shared with the work order and the language step (review 06, M2)",
)
ap.add_argument(
    '--max-tokens', type=int, default=8000, help='output limit per page (a dense Hawaiian page took 2,300–3,400)'
)
ap.add_argument(
    '--cjk-model',
    default=settings.get('PAGE_READS_CJK_MODEL') or None,
    help=f"the model for CJK pages (#119; PAGE_READS_CJK_MODEL), set apart from the work order's (default: the one that made this run's last finished CJK reading, else {CJK_MODEL})",
)
ap.add_argument(
    '--outcome', action='store_true', help="record how the step ended in ai_outcome.json (#151; run_api.sh's own calls)"
)
ap.add_argument(
    '--estimate-to',
    help="a dry run's estimate written here instead of page_reads_estimate.json (#151: the retry's estimate)",
)
args = ap.parse_args()

from lib import aistatus, costread, resumepass, sendcheck

costread.for_step(args.run_dir)

STATE = {'started': False, 'exc': None}


def out(why, words='', detail=''):
    """#151: how the step ended, in ai_outcome.json (only with --outcome: run_api.sh's own calls; an estimate never records)."""
    if args.outcome:
        aistatus.record(args.run_dir, 'pages', why, words, detail)


def refuse(why, msg, words=''):
    out(why, words, msg)
    sys.exit(msg)


def _hook(t, v, tb):  # #151, review 24 L2: the exception that ends the script, for on_exit
    STATE['exc'] = v
    sys.__excepthook__(t, v, tb)


sys.excepthook = _hook


def on_exit():
    """A step that stops after it started, with nothing recorded since, is an error (Ctrl-C with its own words); a refusal
    already recorded is never overwritten; a kill runs nothing and leaves `started`."""
    if args.outcome and STATE['started']:
        aistatus.on_exit(args.run_dir, 'pages', STATE['exc'] or RuntimeError('stopped'))


import atexit

atexit.register(on_exit)

CHARS_PER_TOKEN, INPUT_MARGIN = 2.2, 1.25  # decide.py's calibration
PROMPT_FILE = next(
    (
        p
        for p in (
            os.path.join(HERE, 'prompts', pagereads.PROMPT_NAME),
            os.path.join(os.path.dirname(HERE), 'prompts', pagereads.PROMPT_NAME),
        )
        if os.path.isfile(p)
    ),
    None,
)
if not PROMPT_FILE:
    refuse('error', f'no prompt file {pagereads.PROMPT_NAME} in pipeline/prompts/ or prompts/')
prompt = open(PROMPT_FILE, encoding='utf-8').read()
prompt_sha = hashlib.sha256(prompt.encode()).hexdigest()[:16]
CJK_PROMPT_FILE = next(
    (
        p
        for p in (
            os.path.join(HERE, 'prompts', pagereads.CJK_PROMPT_NAME),
            os.path.join(os.path.dirname(HERE), 'prompts', pagereads.CJK_PROMPT_NAME),
        )
        if os.path.isfile(p)
    ),
    None,
)
listing = os.path.join(args.audit_dir, 'page_reads.json')
pages = (json.load(open(listing, encoding='utf-8')).get('pages') or []) if os.path.exists(listing) else []
EST_PATH = args.estimate_to or os.path.join(args.run_dir, 'page_reads_estimate.json')
if not pages:
    if os.path.exists(EST_PATH):
        os.remove(EST_PATH)  # an earlier estimate of pages this audit no longer lists
    out('not_run')  # #151, review 24 L7: nothing to read is never a hold
    print('page readings: no scanned Hawaiian or CJK pages in this PDF, nothing to read')
    sys.exit(0)
if any(p.get('kind') == 'cjk' for p in pages) and not CJK_PROMPT_FILE:
    refuse('error', f'no prompt file {pagereads.CJK_PROMPT_NAME} in pipeline/prompts/ or prompts/')


def load_env():
    d = HERE
    while True:
        p = os.path.join(d, '.env')
        if os.path.isfile(p):
            for line in open(p, encoding='utf-8'):
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    k = k.strip().removeprefix('export ').strip()
                    if not os.environ.get(k):
                        os.environ[k] = v.strip().strip('"').strip("'")
            return
        if os.path.dirname(d) == d:
            return
        d = os.path.dirname(d)


load_env()


def get(url, key=None):
    h = {'User-Agent': 'pdfremproto1', **({'Authorization': f'Bearer {key}'} if key else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return json.load(r)


try:
    _list = get('https://openrouter.ai/api/v1/models')['data']
except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
    refuse('lookup', f'could not reach OpenRouter to look up the model: {e}')
run_json = os.path.join(args.run_dir, 'run.json')
out_path = os.path.join(args.run_dir, 'page_reads_run.json')
done = json.load(open(out_path, encoding='utf-8')) if os.path.exists(out_path) else {}


def had(cjk):  # #227: the model of the last finished reading of this kind, while OpenRouter lists it
    x = aistatus.page_model(done, cjk)
    return x if any(y['id'] == x for y in _list) else None


model = (
    args.model
    or had(False)
    or (json.load(open(run_json, encoding='utf-8')).get('model') if os.path.exists(run_json) else None)
    or re.search(
        r"^DEFAULT_MODEL = '([^']+)'", open(os.path.join(HERE, 'decide.py'), encoding='utf-8').read(), re.M
    ).group(1)
)
KINDS = {'haw': {'model': model, 'prompt': prompt, 'prompt_sha': prompt_sha, 'file': PROMPT_FILE}}
if any(p.get('kind') == 'cjk' for p in pages):
    _cp = open(CJK_PROMPT_FILE, encoding='utf-8').read()
    KINDS['cjk'] = {
        'model': args.cjk_model or had(True) or CJK_MODEL,
        'prompt': _cp,
        'prompt_sha': hashlib.sha256(_cp.encode()).hexdigest()[:16],
        'file': CJK_PROMPT_FILE,
    }


def kind_of(p):
    return p.get('kind') if p.get('kind') in KINDS else 'haw'


for _k in sorted({kind_of(p) for p in pages}):
    K = KINDS[_k]
    m = next((x for x in _list if x['id'] == K['model']), None)
    if m is None:
        refuse('lookup', f'refusing: model "{K["model"]}" is not on OpenRouter')
    if 'image' not in ((m.get('architecture') or {}).get('input_modalities') or []):
        refuse('lookup', f'refusing: {K["model"]} cannot take images')
    K.update(m=m, pin=float(m['pricing']['prompt']), pout=float(m['pricing']['completion']))
_first = KINDS['haw'] if 'm' in KINDS['haw'] else KINDS['cjk']
model, m, pin, pout = (
    _first['model'],
    _first['m'],
    _first['pin'],
    _first['pout'],
)  # the step's main model (Hawaiian pages', else CJK pages')

from PIL import Image

todo, reused = [], []
for p in pages:
    K = KINDS[kind_of(p)]
    img = os.path.join(args.audit_dir, p['image'])
    raw = open(img, 'rb').read()
    sha = hashlib.sha256(raw).hexdigest()[:16]
    prev = next((x for x in done.get('pages') or [] if x.get('page') == p['page']), None)
    if (
        prev
        and prev.get('text')
        and prev.get('finish') == 'stop'
        and prev.get('image_sha256') == sha
        and (prev.get('kind') == 'cjk') == (kind_of(p) == 'cjk')
    ):  # whichever model read it, with whichever prompt of its kind
        reused.append(
            {
                **{k: v for k, v in prev.items() if k != 'passages'},
                **({'passages': p['passages']} if p.get('passages') else {}),
            }
        )
        continue  # #227: today's passages, never an earlier audit's
    w, h = Image.open(img).size
    t_in = (len(K['prompt']) / CHARS_PER_TOKEN + w * h / 750) * INPUT_MARGIN
    todo.append(
        {
            **p,
            'kind': kind_of(p),
            'raw': raw,
            'image_sha256': sha,
            'input_est': round(t_in / INPUT_MARGIN),
            'worst': t_in * K['pin'] + args.max_tokens * K['pout'],
        }
    )
for (
    _k,
    K,
) in KINDS.items():  # who made this kind's readings: the model that is sent its missing pages (when none is left, the
    _rows = [
        x for x in reused if kind_of(x) == _k
    ]  # one of the last finished reading), and any other whose readings are kept
    K['by'] = (
        K['model']
        if any(t['kind'] == _k for t in todo)
        else aistatus.page_model({**done, 'pages': _rows}, _k == 'cjk') or K['model']
    )
    K['earlier'] = sorted({x['model'] for x in _rows if x.get('model')} - {K['by']})
    K['earlier_prompts'] = sorted({x['prompt_sha256'] for x in _rows if x.get('prompt_sha256')} - {K['prompt_sha']})
worst = sum(t['worst'] for t in todo)
est = {
    'pages': len(pages),
    'to_read': len(todo),
    'reused': len(reused),
    'worst_case_usd': round(worst, 4),
    'per_page_worst_usd': round(max((t['worst'] for t in todo), default=0), 4),
    'cap_usd': args.max_usd,
    'price_per_million': [round(pin * 1e6, 4), round(pout * 1e6, 4)],
    **(
        {
            'models': {k: K['model'] for k, K in KINDS.items() if 'm' in K},
            'cjk_pages': sum(1 for p in pages if kind_of(p) == 'cjk'),
            'cjk_to_read': sum(1 for t in todo if t['kind'] == 'cjk'),
        }
        if 'cjk' in KINDS
        else {}
    ),
}
if todo:  # the expected cost (#65): learned from past page readings, kind "page"; shown only
    try:
        est['expected'] = costhistory.expected(
            [
                {
                    'kind': 'page',
                    'input_est': t['input_est'],
                    'max_tokens': args.max_tokens,
                    'prompt': os.path.basename(KINDS[t['kind']]['file']),
                    'model': KINDS[t['kind']]['model'],
                    'prices': (KINDS[t['kind']]['pin'], KINDS[t['kind']]['pout']),
                }
                for t in todo
            ],
            model,
            pin,
            pout,
            worst,  # each page's own model: its history and its price
            cut_off=any(x.get('finish') == 'length' for x in done.get('pages') or []),
        )
    except Exception as ex:
        est['expected'] = {'none': 'error'}
        print(f'note: the expected cost could not be worked out ({type(ex).__name__})')
_kept = {}
if args.dry_run:  # one over its own cap is marked refused: never counted toward the PDF (review 08, H1)
    _new = {
        'schema': 'page-reads-estimate/1',
        'model': model,
        'prompt_sha256': _first['prompt_sha'],
        **est,
        'images': {str(t['page']): t['image_sha256'] for t in todo},
    }
    _kept = (
        {} if worst > args.max_usd else costs.kept_refusal(args.run_dir, 'page_reads', _new)
    )  # decide.py's "left out" survives this dry run
    json.dump(
        {
            **_new,
            **(
                {
                    'refused': {
                        'why': 'cap',
                        'worst_usd': worst,
                        'words': f'The page readings could cost up to ${worst:.2f}, more than their limit of ${args.max_usd:.2f}.',
                    }
                }
                if worst > args.max_usd
                else _kept
            ),
        },
        open(EST_PATH, 'w', encoding='utf-8'),
        indent=1,
    )
_nc = sum(1 for p in pages if kind_of(p) == 'cjk')
_nh = len(pages) - _nc


def _by(k):
    return KINDS[k]['by'] + (f' (earlier pages: {", ".join(KINDS[k]["earlier"])})' if KINDS[k]['earlier'] else '')


print(
    'page readings: '
    + ' and '.join(
        x
        for x in (
            f'{_nh} Hawaiian page{"s" if _nh != 1 else ""} · {_by("haw")}' if _nh else '',
            f'{_nc} CJK page{"s" if _nc != 1 else ""} · {_by("cjk")}' if _nc else '',
        )
        if x
    )
    + f' ({len(reused)} already read)'
)
if todo:
    print('page readings: ' + costhistory.terminal_line(est['expected']))
print(f'page readings: Max Estimated Cost: ${worst:.2f} · Limit: ${args.max_usd:.2f}')
if worst > args.max_usd:
    refuse(
        'cap',
        f'refusing before any AI request: the page readings could cost up to ${worst:.2f}, more than the limit of ${args.max_usd:.2f}. To run it, raise the limit for this run: PAGE_READS_MAX_USD={costs.raise_to(worst)}',
        aistatus.WORDS['cap']['pages'],
    )
if _kept and os.path.exists(
    os.path.join(args.run_dir, 'response.json')
):  # the work order has run: the readings stay left out
    refuse(
        'book', f'refusing before any AI request: {_kept["refused"].get("words")}', _kept['refused'].get('words') or ''
    )
_ref = costs.refused(args.run_dir, 'page_reads') if not args.dry_run and todo else None
if _ref and _ref.get('why') == 'book':  # decide.py left them out of the PDF's estimate: they stay out (review 08, H1)
    refuse(
        'book',
        f'refusing before any AI request: {_ref.get("words") or "the page readings were left out of this PDF's estimate"}',
        _ref.get('words') or '',
    )
_spent = costs.book_spent(args.run_dir)
if not args.dry_run and _spent + worst > args.book_max_usd:
    refuse(
        'book',
        f'refusing before any AI request: this PDF has spent ${_spent:.2f} and the page readings could add ${worst:.2f}, more than the '
        f'limit of ${args.book_max_usd:.2f} per PDF. To run it, raise the limit for this run: BOOK_MAX_USD={int(_spent + worst) + 1}',
        aistatus.WORDS['book']['pages'],
    )
# cost_usd is the step's running total: a page read again after a cut-off keeps the first charge, a page reused adds nothing.
# What an earlier attempt left in flight, or stopped, or a call of it with no reply in time not reused here, is kept at its
# worst case (review 02 M2).
_kept_ids = {id(x) for x in reused}
_stopped = (
    list(done.get('stopped_in_flight') or [])
    + aisend.stopped(done.get('in_flight') or [], 'in flight when the step stopped; any charge is not known')
    + [
        {
            'page': x.get('page'),
            'worst_usd': x['worst_usd'],
            'stopped': False,
            'note': 'no reply in time in an earlier attempt; any charge is not known',
        }
        for x in done.get('pages') or []
        if isinstance(x, dict) and x.get('worst_usd') and id(x) not in _kept_ids
    ]
)


def made(K):
    return {
        'model': K['by'],
        **({'earlier_models': K['earlier']} if K['earlier'] else {}),
        'prompt_file': os.path.basename(K['file']),
        'prompt_sha256': K['prompt_sha'],
        **({'earlier_prompts': K['earlier_prompts']} if K['earlier_prompts'] else {}),
    }


rec = {
    'schema': 'page-reads/1',
    **made(_first),
    'estimate': est,
    **({'models': {k: made(K) for k, K in KINDS.items() if 'm' in K}} if 'cjk' in KINDS else {}),
    'pages': sorted(reused, key=lambda x: x['page']),
    'cost_usd': requestbudget.rounded_up(
        max(done.get('cost_usd') or 0, sum(x.get('cost_usd') or 0 for x in done.get('pages') or []))
    ),
    **({'stopped_in_flight': _stopped} if _stopped else {}),
}
digest_file = os.path.join(args.audit_dir, 'digest.json')
if os.path.exists(digest_file):
    rec['input_sha256'] = json.load(open(digest_file))['source']['sha256']
if args.dry_run:
    print('dry run: nothing sent')
    sys.exit(0)
out('started')
STATE['started'] = True  # #151: from here a crash, a kill or Ctrl-C leaves the step unfinished
# the doubled room after a cut-off (L5 of review 02): twice --max-tokens, up to the model's output limit; none when that
# gives no more room
for K in KINDS.values():
    if 'm' in K:
        K['max_out'] = (
            (K['m'].get('top_provider') or {}).get('max_completion_tokens')
            or K['m'].get('context_length')
            or args.max_tokens
        )
        K['doubled'] = min(2 * args.max_tokens, int(K['max_out']))
if not todo:
    print('page readings: every page was read before, no cost')
else:
    key = settings.get('OPENROUTER_API_KEY') or refuse('error', 'no OPENROUTER_API_KEY: put it in .env or export it')
    credit = aisend.credit_left(get, key)
    if credit is not None and credit < worst:
        refuse(
            'credit',
            f'refusing: the page readings could cost up to ${worst:.2f}, more than the ${credit:.2f} of credit left',
        )
    sendcheck.arm(sendcheck.step(args.run_dir, args.audit_dir))  # every request below asks it first
    started = time.strftime('%Y-%m-%dT%H:%M:%S')
    try:
        digest = json.load(open(os.path.join(args.audit_dir, 'digest.json'), encoding='utf-8'))
    except (OSError, ValueError):
        digest = None
    R_ = aisend.Record(out_path, rec)
    R_.change()
    budget = aisend.Budget(
        {'page readings': (args.max_usd, 0.0), 'per-PDF': (args.book_max_usd, _spent), 'credit': (credit, 0.0)},
        {str(t['page']): t['worst'] for t in todo},
    )
    http = aisend.openrouter(key, 600)
    say = aisend.locked(print)
    fin = [0]

    def flying(d, page):
        return next((e for e in d.setdefault('in_flight', []) if e['page'] == page), None)

    def read(t):
        page, k_ = t['page'], str(t['page'])
        K = KINDS[t['kind']]
        MAX_OUT, DOUBLED, pout_ = K['max_out'], K['doubled'], K['pout']
        body = {
            'model': K['model'],
            'max_tokens': args.max_tokens,
            'usage': {'include': True},
            'provider': {'data_collection': 'deny'},
            'messages': [
                {
                    'role': 'user',
                    'content': [
                        {
                            'type': 'image_url',
                            'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(t['raw']).decode()},
                        },
                        {'type': 'text', 'text': K['prompt']},
                    ],
                }
            ],
        }
        if t['kind'] == 'cjk' and 'reasoning' in (K['m'].get('supported_parameters') or []):
            body['reasoning'] = {'effort': 'low'}  # as measured (#119)
        R_.change(
            lambda d: d.setdefault('in_flight', []).append({'page': page, 'worst_usd': aisend.rounded_up(t['worst'])})
        )

        def on_retry(k, known, w, cut_off=False):
            def f(d):
                e = flying(d, page)
                if e is not None:
                    e.update(
                        paid_usd=requestbudget.rounded_up(known),
                        worst_usd=aisend.rounded_up(w),
                        **({'cut_off': True} if cut_off else {}),
                    )

            R_.change(f)

        r = aisend.call(http, body, k_, t['worst'], budget, label=f'page {page}', say=say, on_retry=on_retry)
        calls = list(r['calls'])
        known, unknown = r['cost_usd'], r['worst_usd']
        f_ = r['final']
        doubled = None
        if f_.get('finish') == 'length':
            charged = sum(1 for c in calls if c.get('cost') or c.get('worst_usd'))
            w2 = t['worst'] - args.max_tokens * pout_ + DOUBLED * pout_
            why = (
                'this page has already been charged twice'
                if charged >= 2
                else f'the model gives no more than {MAX_OUT:,} output tokens'
                if DOUBLED <= args.max_tokens
                else None
            )
            if why is None:
                ok, no = budget.try_reserve(k_, w2)
                if not ok:
                    why = f'the {no} limit has no room for a longer reading'
            if why:
                f_['why'] = f'cut off at {args.max_tokens:,} output tokens; not sent again: {why}'
                say(f'  page {page}: {f_["why"]}')
            else:
                say(
                    f'  page {page}: cut off at {args.max_tokens:,} output tokens; sending it once more with room for {DOUBLED:,}'
                )
                on_retry(k_, known, unknown + w2, cut_off=True)
                r2 = aisend.call(
                    http,
                    dict(body, max_tokens=DOUBLED),
                    k_,
                    w2,
                    budget,
                    label=f'page {page} (twice the room)',
                    say=say,
                    retry=False,
                )
                for c in r2['calls']:
                    c.update(attempt=len(calls) + 1, doubled=True)
                    calls.append(c)
                known, f_ = requestbudget.rounded_up(known + r2['cost_usd']), r2['final']
                unknown = round(unknown + r2['worst_usd'], 6)  # both are rounded up already
                doubled = {
                    'max_tokens': DOUBLED,
                    'cost_usd': r2['cost_usd'],
                    'outcome': 'done' if f_.get('finish') == 'stop' else 'failed',
                }
        budget.release(k_)
        x = {
            'page': page,
            'label': t.get('label'),
            'text': f_.get('text') or '',
            'finish': f_.get('finish'),
            'model': K['model'],
            'prompt_sha256': K['prompt_sha'],
            'image_sha256': t['image_sha256'],
            'input_tokens': f_.get('input_tokens'),
            'output_tokens': f_.get('output_tokens'),
            'cost_usd': known,
            'seconds': round(sum(c.get('seconds') or 0 for c in calls), 1),
            'sent_at': calls[0].get('sent_at'),
            'finished_at': calls[-1].get('finished_at'),
        }
        if t.get('passages'):
            x['passages'] = t['passages']  # #227: the only words this reading may change
        if unknown:
            x['worst_usd'] = unknown  # a call with no reply in time: its charge is not known
        if len(calls) > 1 or calls[0].get('why') or f_.get('why'):
            x['calls'] = [
                {
                    k: c.get(k)
                    for k in (
                        'attempt',
                        'seconds',
                        'sent_at',
                        'finished_at',
                        'cost',
                        'finish',
                        'error',
                        'why',
                        'worst_usd',
                        'doubled',
                    )
                    if c.get(k) is not None
                }
                for c in calls
            ]
        if doubled:
            x['cut_off_retry'] = doubled
        if 'error' in f_:
            x['error'] = f_['error']
        if t['kind'] == 'cjk':
            x['kind'] = 'cjk'
            if x['finish'] == 'stop' and cjkocr.refused(
                x['text'], '字' * int(t.get('cjk') or 1)
            ):  # #119: a refusal is never a reading
                x['finish'] = 'refused'
                say(f'  page {page}: the model refused to read it: not used')

        def store(d):  # one finished entry per page, in page order; it leaves in_flight
            d['in_flight'] = [e for e in d.get('in_flight') or [] if e['page'] != page]
            if not d['in_flight']:
                d.pop('in_flight')
            d['pages'] = sorted([y for y in d['pages'] if y.get('page') != page] + [x], key=lambda y: y['page'])
            d['cost_usd'] = requestbudget.rounded_up(d['cost_usd'] + (x['cost_usd'] or 0))

        R_.change(store)
        return x

    def on_done(t, x):
        fin[0] += 1
        say(
            f'  page {x["page"]}: '
            + (
                f'no reply: {x["error"]["message"] or x["error"]["code"]}'
                if 'error' in x
                else f'{x["output_tokens"]} tokens, ${x["cost_usd"] or 0:.4f}'
            )
            + ('' if x['finish'] == 'stop' or 'error' in x else f' · cut off ({x["finish"]}): not used')
            + f' ({fin[0]} of {len(todo)} done)'
        )
        if (
            x['finish'] == 'stop' and x['input_tokens'] and x['output_tokens']
        ):  # the expected cost's history (#65); a cut-off page teaches nothing
            try:
                costhistory.append(
                    {
                        'kind': 'page',
                        'model': x['model'],
                        'prompt': os.path.basename(KINDS[t['kind']]['file']),
                        'input_est': t['input_est'],
                        'input_billed': x['input_tokens'],
                        'output': x['output_tokens'],
                        'images': 1,
                        'forms': 0,
                        'date': started,
                        'book': costhistory.book_id(args.run_dir, digest),
                        'pass': str(t['page']),
                        'attempt': len(x.get('calls') or [1]),
                    }
                )
            except Exception:
                pass  # a paid run is never stopped by the history

    def on_stop(started_):  # an interruption: nothing queued starts; what was in flight counts at its worst case
        R_.close(
            lambda d: d.update(
                stopped_in_flight=list(d.get('stopped_in_flight') or [])
                + aisend.stopped(d.pop('in_flight', None) or [])
            )
        )

    aisend.run(todo, read, aisend.cap(), on_done=on_done, on_stop=on_stop)
rec['pages'].sort(key=lambda x: x['page'])
resumepass.write_atomic(out_path, json.dumps(rec, ensure_ascii=False, indent=1))
# into the work order: only complete replies
wo_path = os.path.join(args.run_dir, 'workorder.json')
if os.path.exists(wo_path):
    wo = json.load(open(wo_path, encoding='utf-8'))
    wo['page_readings'] = [
        {
            'page': x['page'],
            'text': x['text'],
            **({'kind': 'cjk'} if x.get('kind') == 'cjk' else {}),
            **({'passages': x['passages']} if x.get('passages') else {}),
        }
        for x in rec['pages']
        if x.get('finish') == 'stop' and (x.get('text') or '').strip()
    ]
    if not wo['page_readings']:
        del wo['page_readings']
    json.dump(wo, open(wo_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
out('done')
print(
    f'page readings: {len([x for x in rec["pages"] if x.get("finish") == "stop"])} of {len(pages)} pages read · ${rec["cost_usd"]:.4f} spent on this step'
)
