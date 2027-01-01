"""name_languages.py: the language step (#118, language tagging; WCAG 3.1.2). PAID, its own step after decide.py and
read_pages.py, with its own model (LANGUAGE_MODEL) and limit (LANGUAGE_MAX_USD).

    python name_languages.py AUDIT_DIR RUN_DIR --pdf PDF [--dry-run] [--model ID] [--max-usd N]
                             [--response-file F | --reuse]

The candidates are the audit's (AUDIT_DIR/lang_candidates.json, lib/langcands.py). On a scanned book whose work order
gives OCR words or pages a reading (ocr_words, page_readings), they are found again over what a screen reader speaks
(review 02, M5). The PDF's own language tags (lib/langcands.existing) go too, so a person can confirm, correct or remove
them. lib/langreq.py builds the requests with prompts/language_v4.md: one decision per printed form, about 15 words of
context, each snippet once per request, data_collection deny. The decisions become workorder.json's `language_parts`.

    RUN_DIR/language_estimate.json   --dry-run: the worst case and expected cost (lib/costs.py adds it to the PDF's)
    RUN_DIR/language_run.json        model, prompt, the estimate, every request's reply, usage and cost, the decisions by form
    RUN_DIR/language_requests/       each request as sent (local only)

No request is ever sent with --response-file (a saved language_run.json: FROM= or REPLY=) or --reuse (this folder's own
language_run.json, complete): the saved decisions are applied by printed form (review 02, M4), and forms no longer found
or not decided are listed. A request already answered with the same prompt is kept, whichever model answered it, and never
paid for again; only the rest is sent (#227): to the model named (--model, LANGUAGE_MODEL), else to the one that answered
last, else to the default. Each request names its model; when kept ones are another model's, `earlier_models` names it
beside `model`. A form this try brought no decision for keeps the one an earlier try in this folder made (another prompt's, or a
request whose words changed or whose reply was cut off): `older_answers`, by form key, with its model and prompt. The step is
unfinished all the same, and the form is sent again.
The step sends what fits its dollar limit (--max-usd: LANGUAGE_MAX_USD, default 25, lib/costs.py; #159) and refuses before any call over the credit, for any
model (review 02, M7). The dollar limits decide what is sent (#159): the step's own limit and the room left in the PDF's
limit (BOOK_MAX_USD); the rest is held back and listed, never the step refused for its own cost. LANGUAGE_MAX_FORMS is an
override only (off by default): at most that many forms are sent.

Words in Chinese characters alone with a reading printed beside every place (kana or a Hepburn word, pinyin, hangul
or a Korean romanization), all naming one language, are decided by a local rule (lib/hanreading.py, #123): never sent,
never counted in the estimate, the same way every time. Their
decisions carry `rule: "reading"` and the reading as evidence; a person approves them on the review page like the AI's.
Every Han-only form's reading (#124: bibliographies left out) is kept in its language_parts entry as `reading`, for the
review page's "Approve forms with matching readings". LANG_READING_RULE=off turns the rule off (every form to the AI).

Two options (review 08, M6): title growth, on by default since #136 (Patrick, 2026-11-20; LANG_GROW=off turns it off),
finds the candidates with a title's whole extent (lib/langcands.book grow=True), and LANG_GROUP=on (--group, off by
default) makes adjacent one-character Han places one form (lib/langreq.forms group=True). language_run.json records them
under `options`.
"""

import sys, os, json, time, hashlib, argparse, urllib.request, urllib.error, collections

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import (
    aistatus,
    plumb_fix,  # noqa: F401  it patches pdfplumber
    plpages,
    langcands,
    langreq,
    langtag,
    costhistory,
    costread,
    costs,
    workorder_check,
    hanreading,
    aisend,
    langfilter,
    ocrfix,
    ocrwords,
    requestbudget,
    resumepass,
    sendcheck,
)
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)

RULE_NAME = hanreading.RULE
PROMPT_NAME = 'language_v4.md'  # v3 with the italics and marks rules (#176 item 7 e, Patrick 2026-11-26); v3: v1 with
# v2's form echo and dictionary-phrase line (adopted 2026-11-13, 11 §2)
DEFAULT_MODEL = 'anthropic/claude-sonnet-5.6'  # level with Sonnet 5.5 on 927 test items (language_v4.md) and preferred where the two differ on
# real books (#227, Patrick 2026-12-24); round 15: Opus 5.5 no more accurate than 5.5 at 2.2 times the cost
CHARS_PER_TOKEN = 3.5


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


def get(url, key=None):
    h = {'User-Agent': 'pdfremproto1', **({'Authorization': f'Bearer {key}'} if key else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
        return json.load(r)


def form_key(f):
    return f'{f["group"]}|{f["form"]}' + (f'|{f["current"]}' if f.get('current') else '')


def bindings(book, fs, words):
    """{form key: [places, request]}: short hashes of where each form stands and of what a request of its own would hold, so
    a later replay can tell whether a saved answer was given for the same text (lib/replay.py). Each form is hashed alone:
    which other forms shared its request doesn't change the answer's scope."""
    from lib.replayevidence import short

    out = {}
    for f in fs:
        places = [[p.get(k) for k in ('page', 'mcid', 'first', 'last', 'text', 'segments')] for p in f['places']]
        out[form_key(f)] = [
            short([f['class'], f.get('current'), places]),
            short(langreq.user_text(langreq.requests(book, [dict(f, id='x')], words)[0])),
        ]
    return out


def old_key(f):
    """#220 (Decision 2): the key f had before a passage wrote a joined word once (`form_was`, kept by the finder on
    such passages only), or None."""
    return form_key({**f, 'form': f['form_was']}) if f.get('form_was') else None


def saved_key(f, saved):
    """The key under which saved (decisions or reasons by form key) holds f: its own, else its old key, else None. A
    replay (FROM=, a person's "Found in OCR Corrections" decisions) made before the passage fix still finds its decision."""
    k = form_key(f)
    if k in saved:
        return k
    k = old_key(f)
    return k if k is not None and k in saved else None


DROPPED_KEPT = 2000  # dropped answers kept in the record (#137; was 200), with dropped_count for the rest


def keyed(dropped, id_keys, form_of):
    """Dropped entries with the form key and the item's form beside the id as sent (#137): the record names the word."""
    out = []
    for e in dropped:
        k = id_keys.get(e.get('id')) if e.get('id') is not None else None
        out.append({**e, **({'key': k, 'form': form_of.get(k, k.split('|')[1] if '|' in k else k)} if k else {})})
    return out


def code_of(why):
    """A dropped entry's code from its `why`, for a record made before codes (#137)."""
    w = str(why or '')
    return (
        'echo'
        if w.startswith('its form does not match')
        else 'tag'
        if w.startswith('tag not allowed')
        else 'invalid'
        if w.startswith(('confidence not allowed', 'reason not allowed', 'not an object'))
        else 'not_answered'
        if w == 'not answered'
        else 'unknown_id'
        if w == 'unknown id'
        else 'twice'
        if w == 'answered twice'
        else 'unreadable'
        if w.startswith('reply is not')
        else 'partial'
        if w.startswith('reply not valid JSON')
        else None
    )


def marks_for(x, folder, prompt_sha):
    """The marks a saved request entry carried ({sent id: marked texts}, #137): its own `id_marks`, or for a run made
    before them, its request file in the run folder that sent it (language_requests/NNN.request.json), used only when the
    file is the request that entry answered: sha256(prompt + its user content) equals the entry's `sha256` (review 02, M5:
    a later run may have written another request under the same number). None: the echo is compared with forms alone."""
    if isinstance(x.get('id_marks'), dict):
        return x['id_marks']
    if not (folder and prompt_sha and x.get('sha256') and x.get('n') is not None):
        return None
    try:
        body = json.load(
            open(os.path.join(folder, 'language_requests', f'{int(x["n"]):03d}.request.json'), encoding='utf-8')
        )
        text = body['messages'][1]['content']
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    if hashlib.sha256((prompt_sha + text).encode()).hexdigest()[:16] != x['sha256']:
        return None
    return langreq.marks_of(json.loads(text))


def spoken_of(wo, digest, corrected=None):
    """What a screen reader speaks on a scanned book: {'forms': {OCR form: reading}, 'pages': {page: reading},
    'corrected': {page: {text, base, start}}}, or None. corrected: a person's corrections of the OCR text (corrections_of)."""
    forms = {
        it['text']: it['reads']
        for it in wo.get('ocr_words') or []
        if isinstance(it, dict) and it.get('text') and it.get('reads')
    }
    pages = {
        it['page']: {k: it[k] for k in ('text', 'passages') if k in it}
        for it in wo.get('page_readings') or []
        if isinstance(it, dict) and isinstance(it.get('page'), int) and it.get('text')
    }
    places = collections.defaultdict(list)  # one place of a form, with a reading of its own (lib/ocrwords.py)
    for it in wo.get('ocr_places') or []:
        places[it['page']].append(it)
    if not (forms or pages or corrected or places):
        return None
    return {
        'forms': forms,
        'pages': pages,
        'corrected': corrected or {},
        **({'places': dict(places)} if places else {}),
    }


def corrections_of(R):
    """#215: the corrections of the OCR text a person saved on the review page (RUN_DIR/_intake/intake.json, review/ocr.py),
    {page: {text, base, start}}: apply.py writes them into the OCR text, so the finder reads the words they hold (a word OCR
    missed or garbled). Words only a correction holds are found the next time this step runs over the book; with --reuse
    or --response-file the forms decided before keep their decisions and new ones are listed as not decided."""
    if not R:
        return {}
    try:
        it = json.load(open(os.path.join(R, '_intake', 'intake.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    xs = ((it.get('review') or {}).get('ocr_corrections') or []) if isinstance(it, dict) else []
    return {
        x['page']: ocrfix.texts(x)
        for x in xs
        if isinstance(x, dict)
        and isinstance(x.get('page'), int)
        and not isinstance(x.get('page'), bool)
        and isinstance(x.get('text'), str)
        and x['text'].strip()
    }


def reviewed_decisions(wo):
    """#215: a person's decisions on "Found in OCR Corrections" forms from a reviewed workorder.json, by form key.
    Carries them into a later language-step run so forms already decided on the review page are not asked or paid again."""
    out = {}
    for f in ((wo or {}).get('language_parts') or {}).get('forms') or []:
        if not (isinstance(f, dict) and f.get('key') and f.get('found_in') == 'correction' and f.get('decided')):
            continue
        if f.get('tag') and f.get('lang') and langtag.valid_part(f['lang']):
            out[f['key']] = {'lang': f['lang'], 'confidence': 'high', 'why': 'language'}
        elif f.get('decided') == 'untagged':
            out[f['key']] = {'lang': None, 'confidence': 'high', 'why': 'doc_lang'}
        if f['key'] in out:
            out.update(
                {k: {**out[f['key']], 'trimmed': True} for k in f.get('trimmed') or []}
            )  # the finder still finds the longer form
    return out


def candidates(args, wo):
    """(places, words, doc_lang, how): the audit's, found again over spoken text on a scanned book, plus existing tags."""
    doc_lang = ((wo.get('document') or {}).get('lang')) or ''
    path = os.path.join(args.audit_dir, 'lang_candidates.json')
    saved = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None
    sp = spoken_of(wo, None, corrections_of(getattr(args, 'run_dir', None)))  # #215; callers without a run folder: none
    PL = None
    rules, note = langcands.rules_from_env(grow=args.grow)
    # an audit made before #150 (version 1), or with other rules, is found again with today's (03 §2.1, review 02 M4):
    # its forms may differ, so the estimate is made again and #159's hold catches more forms than were shown
    stale = saved is not None and (
        saved.get('version') != 2 or sorted((saved.get('reading') or {}).get('asked') or []) != sorted(rules)
    )
    if sp or saved is None or stale or (doc_lang and saved.get('document_lang', '') != doc_lang):
        PL = plpages.Pages(args.pdf)
        import pikepdf
        from lib import pikeloops  # noqa: F401

        with pikepdf.open(args.pdf) as pdf_:
            c = langcands.book(PL, doc_lang=doc_lang or None, spoken=sp, grow=args.grow, pdf=pdf_, rules=rules)
        how = (
            (
                'found again over the spoken text'
                if sp
                else "found with the work order's document language"
                if (doc_lang and saved and saved.get('document_lang', '') != doc_lang)
                else "found again with today's reading"
                if stale and not args.grow
                else 'found again'
                if args.grow
                else "found with the work order's document language"
            )
            + (', titles grown (LANG_GROW)' if args.grow else '')
            + (f' ({note})' if note else '')
        )
    else:
        c, how = saved, "the audit's"
    places = list(c['places'])
    try:
        import pikepdf
        from lib import pikeloops  # noqa: F401

        with pikepdf.open(args.pdf) as pdf:
            places += langcands.existing(pdf, PL or plpages.Pages(args.pdf), doc_lang or str(pdf.Root.get('/Lang', '')))
    except Exception as e:
        print(f'language step: existing tags not read ({type(e).__name__})')
    return places, c['words'], doc_lang, how, c.get('fingerprint')


def local_rule(args, fs, words, doc_lang, places):
    """The reading rule (#123) and every Han-only form's reading (#124): (local {form id: decision}, readings {form id:
    compact evidence}, stats). Off (nothing local) with LANG_READING_RULE=off; readings are kept either way."""
    try:
        digest = json.load(open(os.path.join(args.audit_dir, 'digest.json'), encoding='utf-8'))
    except (OSError, ValueError):
        digest = None  # no headings: the rule still runs; #124's evidence needs the bibliography's pages
    local, evid, stats = hanreading.decide(fs, words, digest or {}, doc_lang, places)
    if os.environ.get('LANG_READING_RULE', 'on').lower() in ('0', 'off', 'no', 'false'):
        local, stats = {}, {**stats, 'decided': 0, 'by_language': {}, 'off': 'LANG_READING_RULE=off'}
    return local, {i: hanreading.compact(e) for i, e in evid.items()}, stats


def fill_room(args, R, spent):
    """#159, review 29 M4: the most the language step may add: the smaller of its own limit and the room left in the
    PDF's limit. In a dry run, the work order's and the page readings' maximum still to be paid count against that room
    (run_api.sh prices the work order before this step's estimate); once they are paid, book_spent has them."""
    pending = 0.0
    if args.dry_run:
        rj = _load(os.path.join(R, 'run.json')) or {}
        if not (rj.get('usage') or {}).get('cost_usd'):
            pending += float((rj.get('estimate') or {}).get('worst_case_total_usd') or 0)
        pe = _load(os.path.join(R, 'page_reads_estimate.json')) or {}
        if not pe.get('refused') and not os.path.exists(os.path.join(R, 'page_reads_run.json')):
            pending += float(pe.get('worst_case_usd') or 0)
    return {
        'usd': round(max(0.0, min(args.max_usd, args.book_max_usd - spent - pending)), 6),
        'step_usd': args.max_usd,
        'book_usd': args.book_max_usd,
        'by': 'step' if args.max_usd <= args.book_max_usd - spent - pending else 'book',
    }


RESERVE_TITLE = '中' * 300  # review 31 M2: 300 characters at the costliest rate (one token each, as Chinese characters)
RESERVE_LANG = 'x' * 35  # the longest language tag the work order could name


def price_book(audit_dir, wo_path):
    """review 31 M2 (Patrick: option (a)): an estimate made before the work order prices each request's `book` field at
    a reserve, since the real run carries the AI's title and language in every request: the title at RESERVE_TITLE, or
    the PDF's own metadata title when that counts more tokens, the language at RESERVE_LANG. None once the work order is
    there (its own title and language are priced). Only the price changes: the requests and their hashes keep the real
    field."""
    if os.path.exists(wo_path):
        return None
    d = (_load(os.path.join(audit_dir, 'digest.json')) or {}).get('document') or {}
    metas = [str(d.get(k)) for k in ('title', 'xmp_title') if isinstance(d.get(k), str) and d.get(k)]
    return {'title': max([RESERVE_TITLE] + metas, key=langreq.tokens), 'language': RESERVE_LANG}


def likely_book(audit_dir):
    """Round 20 (Patrick: the estimate at "Get the estimate" read $3.94 and the one at sending $3.83 for the same 21
    requests): before the work order exists, the expected figure prices each request's `book` field with the PDF's own
    title and language, the likeliest stand-in for the AI's, while the maximum keeps price_book's reserve (a ceiling must
    not read low). The two can still differ by the AI's title against the PDF's: its extra tokens in every request."""
    d = (_load(os.path.join(audit_dir, 'digest.json')) or {}).get('document') or {}
    metas = [str(d.get(k)) for k in ('title', 'xmp_title') if isinstance(d.get(k), str) and d.get(k)]
    return {'title': max(metas, key=langreq.tokens) if metas else '', 'language': str(d.get('lang') or '')}


def fill(fs, book, words, prompt, prompt_sha, answered, pin, pout, room, pbook=None):
    """(sent, held) for the dollar fill: whole requests (langreq's chunks, in order) while the running worst case of the
    requests still to send fits room['usd'] (a request answered before costs nothing), then the largest part of the next
    request that fits. `pbook`: the book field each request is priced with (price_book), else its own."""
    per, limit, total, n = langreq.FORMS_PER_REQUEST, room['usd'] + 1e-9, 0.0, 0

    def cost(chunk):
        r = langreq.requests(book, chunk, words)[0]
        if hashlib.sha256((prompt_sha + langreq.user_text(r)).encode()).hexdigest()[:16] in answered:
            return 0.0
        return (
            langreq.size(dict(r, book=pbook) if pbook else r, prompt) * pin
            + costs.allowance('language', len(r['items'])) * pout
        )

    for i in range(0, len(fs), per):
        chunk = fs[i : i + per]
        w = cost(chunk)
        if total + w <= limit:
            total += w
            n = i + len(chunk)
            continue
        lo, hi, best = 1, len(chunk) - 1, 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if total + cost(chunk[:mid]) <= limit:
                best, lo = mid, mid + 1
            else:
                hi = mid - 1
        n = i + best
        break
    return fs[:n], fs[n:]


def held_summary(held, why, room=None):
    """What the estimate and the record say about forms held back (#159): count, kinds, the first 200, a short hash of
    their keys (review 29 L2: an acceptance names these forms), and why (the dollar limit, or LANGUAGE_MAX_FORMS)."""
    keys = sorted(form_key(f) for f in held)
    return {
        'held_back_by_kind': dict(collections.Counter(f['group'] for f in held).most_common()),
        'held_back_sha': hashlib.sha256('\n'.join(keys).encode()).hexdigest()[:16],
        'held_back_why': why,
        **(
            {
                'held_back_limit': {
                    'usd': room['step_usd'] if room['by'] == 'step' else room['book_usd'],
                    'which': room['by'],
                }
            }
            if why == 'dollars' and room
            else {}
        ),
    }


def _load(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def reusable(done):
    """{request sha256: [entries]} of a finished language_run.json that a rerun with the same prompt keeps, whichever model
    answered (#227): a request that finished (finish 'stop'), with its resend when it had one, and a request cut off whose
    resend finished (01 §4.6: the pair is reused together, and both replies are read). Each entry names its model: a record
    made before the entries did has one for the whole step."""
    # #151: the one rule aistatus.finished() also holds the review by (review 22 H1, 24 M1): an unreadable reply, and a
    # request whose resend was needed but failed or wasn't sent, are not reused: a retry sends them again
    out = {}
    for r, rs in aistatus.pairs(done):
        if not r.get('sha256') or not aistatus.finished(r, rs):
            continue
        for x in (r, rs):
            if x and not x.get('model') and done.get('model'):
                x['model'] = done['model']
        out[r['sha256']] = [r] + ([rs] if rs else [])
    return out


def read_replies(old, folder, fs):
    """(decisions, dropped, reasons), by form key, of a language_run.json with its requests. The saved replies themselves are
    read again (review 06, M3): a step that stopped after paying and before parsing left decisions {} beside complete
    replies; reading them costs nothing. folder: the run that sent the requests (review 02, M5)."""
    found = dict(old.get('decisions') or {})
    drops, why_by_key = [], {}  # #137: what the saved replies threw away, by form key
    form_of = {form_key(f): f['form'] for f in fs}
    for x in old['requests']:
        if not x.get('text'):
            continue
        idk = x.get('id_keys') or dict(zip(x.get('ids') or [], x.get('keys') or []))
        # with the forms and the marks as sent, as the first parse: a decision whose form echo names another item stays
        # dropped (review 12, M1; #137 rule U)
        d, dr = langreq.parse(
            x['text'],
            set(idk),
            forms={i: form_of.get(k, k.split('|')[1] if '|' in k else k) for i, k in idk.items()},
            marks=marks_for(x, folder, old.get('prompt_sha256')),
        )
        for i, v in d.items():
            found.setdefault(idk[i], v)
        drops += keyed(dr, idk, form_of)  # review 02, M5: the codes on the replay path too
        for i, c in langreq.no_answer([i for i in idk if i not in d], dr, x.get('finish')).items():
            why_by_key.setdefault(idk[i], c)
    if not any(x.get('text') for x in old['requests']):  # a finished run's record keeps no reply text: its own list
        ik = {i: k for x in old['requests'] for i, k in (x.get('id_keys') or {}).items()}
        drops = keyed(
            [
                {**e, 'code': e.get('code') or code_of(e.get('why'))}
                for e in old.get('dropped') or []
                if isinstance(e, dict)
            ],
            ik,
            form_of,
        )
        # #176 round 12 (Patrick): an answer refused as "tag not allowed" when its run was made is read again against
        # today's tag table (pharmakon, el-Latn, allowed since): it decides the form as a parsed answer would
        for e in [e for e in drops if e.get('code') == 'tag' and e.get('key') and e['key'] not in found]:
            lg = langtag.without_suppressed_script(e.get('lang'))
            if lg and langtag.valid_part(lg) and e.get('confidence') in langreq.CONF:
                found[e['key']] = {'lang': lg, 'confidence': e['confidence'], 'why': 'language'}
                drops.remove(e)
        why_by_key = {e['key']: e['code'] for e in drops if e.get('key') and e.get('code') in langreq.NO_ANSWER}
    return found, drops, why_by_key


def older_answers(done, folder, fs, input_sha):
    """#227: {form key: {answer, model, prompt_file, prompt_sha256}}: what this folder's earlier record decided, and under it
    the still older answers that record kept. A form this try brings no decision for takes its answer from here (stand_in); it is
    sent and counted as missing all the same. {} when the record is of another PDF."""
    if not done or done.get('input_sha256', input_sha) != input_sha:
        return {}
    out = {k: {x: v for x, v in e.items() if x != 'used'} for k, e in (done.get('older_answers') or {}).items()}
    by = {
        k: x.get('model')
        for x in done.get('requests') or []
        if not x.get('error')
        for k in (x.get('id_keys') or {}).values()
    }
    for k, d in read_replies({**done, 'requests': done.get('requests') or []}, folder, fs)[0].items():
        out[k] = {
            'answer': d,
            'model': by.get(k) or done.get('carried_model') or done.get('model'),
            'prompt_file': done.get('prompt_file'),
            'prompt_sha256': done.get('prompt_sha256'),
        }
    was = {
        form_key(f): k for f in fs if (k := saved_key(f, out)) not in (None, form_key(f))
    }  # an answer under a passage's old key (#220) goes under the key the review page looks up
    gone = set(was.values()) - {form_key(f) for f in fs}
    return {**{k: e for k, e in out.items() if k not in gone}, **{n: out[k] for n, k in was.items()}}


def stand_in(older, sent, got):
    """{form id: its key in `older`} of the forms of `sent` with no decision in `got`."""
    return {f['id']: k for f in sent if f['id'] not in got and (k := saved_key(f, older)) is not None}


def models_of(done):
    """The models a language_run.json's decisions came from: those of its requests that brought a reply, and its `earlier_models`
    (with no request of its own, every decision was kept: the record's model made them)."""
    rs = [x for x in done.get('requests') or [] if isinstance(x, dict)]
    own = {x.get('model') or done.get('model') for x in rs if not x.get('error')} if rs else {done.get('model')}
    return (own | set(done.get('earlier_models') or [])) - {None}


def carried(done, reuse_ok, answered):
    """What an earlier attempt in this folder leaves that the new record keeps whatever reuse says (review 02, M2):
    (requests whose charge is not known, at their worst case: those it left in flight or that an interruption stopped,
    and its timed-out requests that are not reused; what it paid that the new record's cost_usd does not carry)."""
    if not isinstance(done, dict) or not done:
        return [], 0
    kept = {id(x) for xs in answered.values() for x in xs}
    st = list(done.get('stopped_in_flight') or []) + aisend.stopped(
        done.get('in_flight') or [], 'in flight when the step stopped; any charge is not known'
    )
    st += [
        {
            'n': r.get('n'),
            'worst_usd': r['worst_usd'],
            'stopped': False,
            'note': 'no reply in time in an earlier attempt; any charge is not known',
        }
        for r in done.get('requests') or []
        if isinstance(r, dict) and r.get('worst_usd') and (not reuse_ok or id(r) not in kept)
    ]
    own = not done.get('response_from') or done.get('own_reply')
    paid = (done.get('earlier_cost_usd') or 0) + (0 if reuse_ok or not own else (done.get('cost_usd') or 0))
    return st, requestbudget.rounded_up(paid)


def send_live(
    R,
    rec_d,
    send,
    todo,
    sent,
    words,
    title,
    doc_lang,
    model,
    prompt,
    prompt_file,
    supported,
    pin,
    pout,
    key,
    digest,
    max_usd,
    book_spent,
    book_max_usd,
    credit,
):
    """The requests, LANGUAGE_PARALLEL at a time (aisend.language_cap: 32, above 16 only within 96 across BOOKS_AT_ONCE books;
    AI_PARALLEL instead, as before, when only it is set; #135 (parallel requests), #220). Each failure is sent once more after a pause, when its worst case still fits the step's limit, the PDF's and the credit (one locked step). A reply cut off or read only in
    pieces keeps the decisions it finished, and its undecided forms (`not_answered`: those it never reached) are sent once
    more as one smaller request (01 §4.3, §5); answers refused as echo, tag or invalid are never resent. language_run.json
    is changed only through one lock and written whole each time (each call stored as it comes back), and keeps the
    requests in their order. An interruption: nothing queued starts, and every request in flight is kept in
    stopped_in_flight at its worst case."""
    rec = aisend.Record(os.path.join(R, 'language_run.json'), rec_d)
    by_id = {f['id']: f for f in sent}
    budget = aisend.Budget(
        {'language step': (max_usd, 0.0), 'per-PDF': (book_max_usd, book_spent), 'credit': (credit, 0.0)},
        {str(t['n']): t['worst'] for t in send},
    )
    http = aisend.openrouter(key, 900)
    say = aisend.locked(print)
    fin = [0]

    def path(n, resend):
        return os.path.join(R, 'language_requests', f'{n:03d}{"r" if resend else ""}.request.json')

    def entry(t, r, req):
        f = r['final']
        ids = [it['id'] for it in req['items']]
        x = {
            'n': t['n'],
            'sha256': t['sha256'],
            'model': model,
            'ids': ids,
            'id_keys': {i: form_key(by_id[i]) for i in ids if i in by_id},
            'id_marks': langreq.marks_of(req),  # #137: what the reply may echo, by the ids as sent (review 02, M5)
            'text': f.get('text') or '',
            'finish': f.get('finish'),
            'input_tokens': f.get('input_tokens'),
            'output_tokens': f.get('output_tokens'),
            'cost_usd': r['cost_usd'],
            'seconds': round(sum(c.get('seconds') or 0 for c in r['calls']), 1),
            'sent_at': r['calls'][0].get('sent_at'),
            'finished_at': r['calls'][-1].get('finished_at'),
        }  # epoch s: the peak across PDFs
        if r['worst_usd']:
            x['worst_usd'] = r['worst_usd']  # a call with no reply in time: its charge is not known
        if len(r['calls']) > 1 or r['calls'][0].get('why'):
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
                    )
                    if c.get(k) is not None
                }
                for c in r['calls']
            ]
        if 'error' in f:
            x['error'] = f['error']
            x.pop('text')
        if t.get('resend_of'):
            x.update(resend_of=t['resend_of'], resend_of_sha256=t['resend_of_sha256'])
        return x

    def flying(d):
        return d.setdefault('in_flight', [])

    def call(t, req, keyname, worst, label):
        body = langreq.body(req, model, prompt, t['max_tokens'], supported)
        body['usage'] = {'include': True}
        json.dump(body, open(path(t['n'], t.get('resend_of')), 'w', encoding='utf-8'), ensure_ascii=False)
        tag = {'n': t['n'], **({'resend': True} if t.get('resend_of') else {})}
        rec.change(lambda d: flying(d).append({**tag, 'worst_usd': aisend.rounded_up(worst)}))

        def on_retry(k, known, w):
            def f(d):
                e = next((e for e in flying(d) if e['n'] == t['n'] and e.get('resend') == tag.get('resend')), None)
                if e is not None:
                    e.update(paid_usd=requestbudget.rounded_up(known), worst_usd=aisend.rounded_up(w))

            rec.change(f)

        ids = [it['id'] for it in req['items']]
        return aisend.call(
            http,
            body,
            keyname,
            worst,
            budget,
            label=label,
            say=say,
            on_retry=on_retry,
            readable=lambda text: not any(e.get('code') == 'unreadable' for e in langreq.parse(text, set(ids))[1]),
        )

    def store(x):  # a call came back: its entry joins the requests, in order, and leaves in_flight
        def f(d):
            d['in_flight'] = [
                e
                for e in d.get('in_flight') or []
                if not (e['n'] == x['n'] and bool(e.get('resend')) == bool(x.get('resend_of')))
            ]
            if not d['in_flight']:
                d.pop('in_flight')
            d['requests'] = sorted(d['requests'] + [x], key=lambda y: (y.get('n') or 0, 1 if y.get('resend_of') else 0))
            d['cost_usd'] = requestbudget.rounded_up(d['cost_usd'] + (x['cost_usd'] or 0))

        rec.change(f)

    def job(t):
        n = t['n']
        r = call(t, t['req'], str(n), t['worst'], f'request {n}')
        out = [entry(t, r, t['req'])]
        x = out[0]
        store(x)
        if 'error' in x:
            return out
        d, dr = langreq.parse(x['text'], set(x['ids']))
        pieces = any(e.get('code') == 'partial' for e in dr)
        # the forms the reply never reached: no decision and no refused answer of their own (echo, tag, invalid are never
        # resent). A reply cut off before its first decision closed reads as unreadable, with no code per form: every
        # form of it is then unreached, and the whole request is sent once more as its resend
        refused = {e.get('id') for e in dr if e.get('code') in ('echo', 'tag', 'invalid', 'twice')}
        again = [i for i in x['ids'] if i not in d and i not in refused]
        if not again or not (x['finish'] == 'length' or pieces):
            return out
        req2 = langreq.requests({'title': title, 'language': doc_lang}, [by_id[i] for i in again if i in by_id], words)[
            0
        ]
        mt2 = costs.allowance('language', len(req2['items']))
        ins2 = langreq.size(req2, prompt)
        w2 = ins2 * pin + mt2 * pout
        t2 = {
            'n': n,
            'resend_of': n,
            'resend_of_sha256': t['sha256'],
            'max_tokens': mt2,
            'input_est': ins2,
            'sha256': hashlib.sha256((rec_d['prompt_sha256'] + langreq.user_text(req2)).encode()).hexdigest()[:16],
        }
        why = 'cut off' if x['finish'] == 'length' else 'read only in pieces'
        ok, no = budget.try_reserve(f'{n}r', w2)
        if not ok:
            rec.change(
                lambda d: x.update(
                    resend=f'{len(req2["items"])} undecided forms not sent again: the {no} limit has no room for them'
                )
            )
            say(f'  request {n}: {why}; {x["resend"]}')
            return out
        say(f'  request {n}: {why}; its {len(req2["items"])} undecided forms are sent once more')
        rec.change(lambda d: x.update(resend=f'{len(req2["items"])} undecided forms sent once more'))
        r2 = call(t2, req2, f'{n}r', w2, f'request {n} (its undecided forms)')
        out.append(entry(t2, r2, req2))
        store(out[-1])
        return out

    def on_done(t, xs):  # the calling thread: the progress line and the cost history
        fin[0] += 1
        for x in xs:
            ok_ = x.get('finish') == 'stop'
            say(
                f'  request {x["n"]}{" (its undecided forms)" if x.get("resend_of") else ""} of {len(todo)}: '
                + (
                    f'no reply: {x["error"]["message"] or x["error"]["code"]}'
                    if 'error' in x
                    else f'{x["output_tokens"]} tokens, ${x["cost_usd"] or 0:.4f}'
                )
                + f', done in {x["seconds"]:.0f} s'
                + ('' if ok_ or 'error' in x else f' · cut off ({x["finish"]}): its finished decisions are kept')
                + (f' ({fin[0]} of {len(send)} done)' if x is xs[-1] else '')
            )
            if ok_ and x['input_tokens'] and x['output_tokens']:
                try:
                    costhistory.append(
                        {
                            'kind': 'language',
                            'model': model,
                            'prompt': os.path.basename(prompt_file),
                            'input_est': next((y['input_est'] for y in todo if y['n'] == x['n']), None)
                            if not x.get('resend_of')
                            else None,
                            'input_billed': x['input_tokens'],
                            'output': x['output_tokens'],
                            'images': 0,
                            'forms': len(x['ids']),
                            'date': rec_d['started'],
                            'book': costhistory.book_id(R, digest),
                            'pass': str(x['n']) + ('r' if x.get('resend_of') else ''),
                            'attempt': len(x.get('calls') or [1]),
                        }
                    )
                except Exception:
                    pass

    def on_stop(started):  # an interruption: nothing queued starts; what was in flight is counted at its worst case
        rec.close(
            lambda d: d.update(
                stopped_in_flight=list(d.get('stopped_in_flight') or [])
                + aisend.stopped(d.pop('in_flight', None) or [])
            )
        )

    rec.change()
    aisend.run(
        send, job, aisend.language_cap(), on_done=on_done, on_stop=on_stop
    )  # LANGUAGE_PARALLEL (#220), not AI_PARALLEL


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('audit_dir')
    ap.add_argument('run_dir')
    ap.add_argument('--pdf', required=True)
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--model', default=None)
    ap.add_argument(
        '--max-usd',
        type=float,
        default=float(os.environ.get('LANGUAGE_MAX_USD') or costs.DEFAULT_LIMITS['language_usd']),
    )
    ap.add_argument(
        '--max-forms',
        type=int,
        default=int(os.environ.get('LANGUAGE_MAX_FORMS') or 0) or None,  # #159: off unless set (an override)
        help='at most this many word forms sent (LANGUAGE_MAX_FORMS; off by default: the dollar limits decide, #159)',
    )
    ap.add_argument(
        '--book-max-usd',
        type=float,
        default=float(os.environ.get('BOOK_MAX_USD') or costs.DEFAULT_LIMITS['per_book_usd']),
        help="the PDF's limit, shared with the work order and the page readings (review 06, M2)",
    )
    on = lambda k, d='off': os.environ.get(k, d).lower() in ('1', 'on', 'yes', 'true')
    ap.add_argument(
        '--grow',
        action='store_true',
        default=on('LANG_GROW', 'on'),
        help="a title's whole extent (on by default since #136, Patrick 2026-11-20; LANG_GROW=off turns it off)",
    )
    ap.add_argument(
        '--group',
        action='store_true',
        default=on('LANG_GROUP'),
        help='adjacent one-character Han places as one form (LANG_GROUP=on; off by default)',
    )
    ap.add_argument(
        '--dict-scope',
        default=os.environ.get('DICT_SCOPE') or None,
        choices=('entries', 'headwords', 'off'),
        help='dictionary language rule scope (#162; DICT_SCOPE: entries, headwords, off; default: auto)',
    )
    ap.add_argument(
        '--dict-lang',
        default=os.environ.get('DICT_LANG') or None,
        help='proposed BCP 47 target language for the dictionary rule (#162; DICT_LANG; still confirmed on the review page)',
    )
    ap.add_argument(
        '--dict-brackets-ai',
        default=os.environ.get('DICT_BRACKETS_AI') or 'auto',
        help='send post-POS bracketed notes [...] to the AI when dictionary rule is active (#162; DICT_BRACKETS_AI: auto|on|off)',
    )
    ap.add_argument(
        '--no-filter',
        action='store_true',
        default=os.environ.get('LANG_FILTER', 'on').lower() in ('0', 'off', 'no', 'false'),
        help='disable local scientific-name, fragment, respelling, OCR-misread, and dictionary filters (#162; LANG_FILTER=off)',
    )
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--response-file')
    g.add_argument('--reuse', action='store_true')
    ap.add_argument(
        '--outcome',
        action='store_true',
        help="record how the step ended in ai_outcome.json (#151; run_api.sh's own calls)",
    )
    ap.add_argument(
        '--estimate-to',
        help="a dry run's estimate written here instead of language_estimate.json (#151: the retry's estimate)",
    )
    args = ap.parse_args()
    R = costread.for_step(args.run_dir, saved=args.reuse and not args.dry_run)
    STATE.update(R=R, outcome=args.outcome)

    def refuse(why, msg, words=''):  # #151: a refusal recorded (with --outcome), then the step stops
        out(why, words, msg)
        sys.exit(msg)

    wo_path = os.path.join(R, 'workorder.json')
    wo = json.load(open(wo_path, encoding='utf-8')) if os.path.exists(wo_path) else {}
    prompt_file = next(
        (
            p
            for p in (
                os.path.join(HERE, 'prompts', PROMPT_NAME),
                os.path.join(os.path.dirname(HERE), 'prompts', PROMPT_NAME),
            )
            if os.path.isfile(p)
        ),
        None,
    )
    if not prompt_file:
        refuse('error', f'no prompt file {PROMPT_NAME}')
    prompt = open(prompt_file, encoding='utf-8').read()
    prompt_sha = hashlib.sha256(prompt.encode()).hexdigest()[:16]
    places, words, doc_lang, how, fp = candidates(args, wo)
    fs = langreq.forms(
        places, group=args.group
    )  # LANG_GROUP: adjacent one-character Han places as one form (review 08, M6)
    est_path, run_path = (
        args.estimate_to or os.path.join(R, 'language_estimate.json'),
        os.path.join(R, 'language_run.json'),
    )
    from lib import replay as saved_steps

    input_sha = (wo.get('source') or {}).get('sha256') or saved_steps.sha(args.pdf)
    if args.response_file:
        old = saved_steps.read(args.response_file)
        try:
            saved_steps.validate_language(old)
            saved_steps.check(old.get('input_sha256', input_sha) == input_sha, 'wrong language input')
        except ValueError as exc:
            sys.exit(str(exc))
    if not fs:
        for p in (est_path,):
            if os.path.exists(p):
                os.remove(p)
        print('language step: no candidates in this PDF, nothing to send')
        if args.dry_run:
            return  # an estimate writes nothing into the work order (#151: the stop's estimates)
        out('done')
        empty = None
        if args.response_file:
            empty = dict(
                schema='language-run/1',
                input_sha256=input_sha,
                decisions=old['decisions'],
                requests=[],
                cost_usd=0,
                original_cost_usd=old.get('original_cost_usd', old.get('cost_usd')),
                saved_unfinished=old.get('saved_unfinished', aistatus.language_unfinished(old)),
                response_from=os.path.abspath(args.response_file),
                bindings=old.get('bindings'),
            )
            try:
                saved_steps.languages(R, {}, old.get('bindings'), {})
            except ValueError as exc:
                sys.exit(str(exc))
        merge(R, wo_path, fs, {}, empty)
        return
    digest_ = _load(os.path.join(args.audit_dir, 'digest.json'))
    flt = langfilter.filter_forms(
        fs,
        words,
        digest=digest_,
        run_dir=R,
        pdf_path=args.pdf,
        dict_scope=args.dict_scope,
        dict_lang=args.dict_lang,
        dict_brackets_ai=args.dict_brackets_ai,
        enabled=not args.no_filter,
    )
    excl, misreads, dict_hint, dict_rule = (
        flt['excluded'],
        flt['ocr_misreads'],
        flt['dictionary_hint'],
        flt['dictionary_rule'],
    )
    run_ow = ((_load(os.path.join(R, 'run.json')) if R else None) or {}).get(
        'ocr_words'
    ) or {}  # #227: sent for a reading, none came back, dropped
    no_reading = langfilter.without_reading(
        fs,
        flt,
        [*(run_ow.get('list') or {}).values(), *(run_ow.get('list_additional') or {}).values()]
        or [w.get('text') for w in (digest_ or {}).get('ocr_words') or []],
        [
            it.get('text')
            for key in ('ocr_words', 'ocr_places')
            for it in wo.get(key) or []
            if isinstance(it, dict) and it.get('reads')
        ],
        words,
        ocrwords.refused(
            ((_load(os.path.join(R, 'validation.json')) if R else None) or {}).get('dropped'),
            (digest_ or {}).get('ocr_words'),
        ),
    )
    if no_reading:
        print(
            f'language step: {no_reading["count"]:,} word form{"" if no_reading["count"] == 1 else "s"} dropped as OCR damage with no reading from the AI '
            + (
                f'({no_reading["left_out"]:,} with no different reading given, {no_reading["refused"]:,} with one that was not used; '
                if 'left_out' in no_reading
                else '('
            )
            + f'{no_reading["no_reading"]:,} of {no_reading["asked"]:,} words sent have none); listed for a person'
        )
    dict_fs, kept_fs = flt['dict_forms'], flt['kept']
    dict_local = (
        {
            f['id']: {
                'lang': dict_rule.get('lang'),
                'confidence': 'high',
                'why': 'language',
                'rule': langfilter.RULE,
                **({'custom': True} if dict_rule.get('custom') else {}),
            }
            for f in dict_fs
        }
        if dict_rule
        else {}
    )
    dict_settings = (
        {
            'scope': args.dict_scope or (dict_rule['scope'] if dict_rule else 'off'),
            'lang': dict_rule.get('lang') if dict_rule else (args.dict_lang or (dict_hint or {}).get('suggested_lang')),
            'brackets_ai': bool(dict_rule.get('brackets_ai'))
            if dict_rule
            else bool((dict_hint or {}).get('brackets_ai_default')),
        }
        if (dict_hint or dict_rule or args.dict_scope or args.dict_lang)
        else None
    )
    if dict_hint and not (dict_rule and dict_rule.get('sample')):
        preview_src = [f for f in kept_fs if f.get('group') not in ('existing', 'italic_english')]
        dict_hint = {**dict_hint, 'preview_sample': langfilter.sample_forms(preview_src, words, n=20, seed=162)}
    elif dict_hint and dict_rule and dict_rule.get('sample'):
        dict_hint = {**dict_hint, 'preview_sample': dict_rule['sample'][:20]}
    local, readings, rule = local_rule(args, kept_fs, words, doc_lang, places)  # #123: decided here, never sent
    local_all = {**local, **dict_local}
    ai_fs = [f for f in kept_fs if f['id'] not in local]
    sent, held = (
        (ai_fs[: args.max_forms], ai_fs[args.max_forms :]) if args.max_forms else (ai_fs, [])
    )  # #159: a count only when set
    held_why = 'forms' if held else None
    sent_ids = {x['id'] for x in sent}
    written = [
        f for f in fs if f['id'] in local_all or f['id'] in sent_ids
    ]  # the forms written into the work order, in their order
    title = str(((wo.get('document') or {}).get('title')) or '')
    reqs = langreq.requests({'title': title, 'language': doc_lang}, sent, words)
    rule_rec = {'rule': RULE_NAME, 'decided': len(local), **{k: v for k, v in rule.items() if k != 'decided'}}
    if excl.get('total'):
        bits = ', '.join(f'{k} {v:,}' for k, v in excl.get('by_kind', {}).items())
        print(
            f'language step: {excl["total"]:,} word form{"" if excl["total"] == 1 else "s"} excluded locally ({bits}; no AI request)'
        )
    if misreads.get('count'):
        print(
            f'language step: {misreads["count"]:,} suspected OCR misread{"" if misreads["count"] == 1 else "s"} listed for a person (not sent to the AI)'
        )
    if dict_rule:
        dl_nm = langtag.name(dict_rule['lang']) if dict_rule.get('lang') else None
        if not args.dict_lang:
            print(
                f'language step: {len(dict_fs):,} dictionary word form{"" if len(dict_fs) == 1 else "s"} held locally '
                f'({dict_rule["scope"]}'
                + (f', suggested {dl_nm}' if dl_nm else ', target language not set')
                + ') — confirm on the review page, or set DICT_LANG=<tag> / DICT_SCOPE=off'
            )
        else:
            print(
                f'language step: {len(dict_fs):,} dictionary word form{"" if len(dict_fs) == 1 else "s"} assigned '
                f'{dl_nm or dict_rule["lang"]} locally ({dict_rule["scope"]}; confirm on the review page)'
            )
    if local or rule.get('off'):
        print(
            f'language step: {len(local)} word form{"" if len(local) == 1 else "s"} in Han characters decided by the reading printed '
            f'beside every place (no AI request)'
            + (f' · {", ".join(f"{k} {v}" for k, v in sorted(rule.get("by_language", {}).items()))}' if local else '')
            + (f' · rule off: {rule["off"]}' if rule.get('off') else '')
        )

    def _ctx_written(ws_list):
        sample_keys = {x['key'] for x in (dict_rule or {}).get('sample') or []}
        need = [f for f in ws_list if f['id'] not in dict_local or form_key(f) in sample_keys]
        return contexts_of(need, words, reqs)

    flt_meta = {
        **({'no_reading': no_reading} if no_reading else {}),
        **({'excluded': excl} if excl.get('total') else {}),
        **({'ocr_misreads': misreads} if misreads.get('count') else {}),
        **({'dictionary_hint': dict_hint} if dict_hint else {}),
        **({'dictionary_rule': dict_rule} if dict_rule else {}),
        **({'dictionary_settings': dict_settings} if dict_settings else {}),
    }
    est_flt_meta = {
        'local': len(local) + len(dict_fs),
        'local_reading': len(local),
        'local_dictionary': len(dict_fs),
        **({'excluded': excl} if excl.get('total') or excl.get('catalog_mode') else {}),
        **({'ocr_misreads': {'count': misreads['count']}} if misreads.get('count') else {}),
        **({'dictionary_hint': dict_hint} if dict_hint else {}),
        **({'dictionary_settings': dict_settings} if dict_settings else {}),
    }
    # --- replay: decisions by printed form (M4), never a request
    if args.response_file or args.reuse:
        src = args.response_file or run_path
        if args.reuse:
            old = _load(run_path)
        # what this folder's own record holds that the replay's record must keep (review 02 M2): a step interrupted here
        # and replayed with --reuse (run_api.sh, after a later step failed), or overwritten by a saved reply from elsewhere
        try:
            here = json.load(open(run_path, encoding='utf-8')) if os.path.exists(run_path) else {}
        except ValueError:
            here = {}
        st_, paid_ = carried(here, True, {'': here.get('requests') or []}) if args.reuse else carried(here, False, {})
        keep = {**({'earlier_cost_usd': paid_} if paid_ else {}), **({'stopped_in_flight': st_} if st_ else {})}
        if isinstance(old, dict) and old.get('requests'):
            old['decisions'], old['_drops'], old['_why'] = read_replies(old, os.path.dirname(os.path.abspath(src)), fs)
        if not isinstance(old, dict) or not isinstance(old.get('decisions'), dict):
            sys.exit('missing or malformed saved language decisions')
        # Only explicit recovery of this very run may include corrections by a person.
        by_key = dict(old['decisions'])
        if args.reuse:
            by_key.update(reviewed_decisions(wo))
        if not args.reuse and old.get('held_back_count'):
            count = old['held_back_count']
            held = ai_fs[-count:]
            if len(held) != count or held_summary(held, 'forms')['held_back_sha'] != old.get('held_back_sha'):
                if not saved_steps.comparing(saved_steps.plan(R)):
                    sys.exit('saved held-back language targets changed')
                held = []  # a comparison: listed as forms without a saved answer
            sent = ai_fs[:-count] if held else ai_fs
            reqs = langreq.requests({'title': title, 'language': doc_lang}, sent, words)
            sent_ids = {f['id'] for f in sent}
            written = [f for f in fs if f['id'] in local_all or f['id'] in sent_ids]
        dec = {f['id']: by_key[k] for f in sent if (k := saved_key(f, by_key)) is not None}
        older = old.get('older_answers') or {}  # #227: the forms that held an earlier try's answer hold it again
        use = stand_in({k: e for k, e in older.items() if e.get('used')}, sent, dec)
        if not args.reuse:  # each answer against the text it was given for (lib/replay.py)
            asked = {f['id']: saved_key(f, old.get('bindings') or {}) or form_key(f) for f in sent}
            now_bound = bindings({'title': title, 'language': doc_lang}, sent, words)
            try:
                left_out = saved_steps.languages(
                    R,
                    {asked[f['id']]: now_bound[form_key(f)] for f in sent},
                    old.get('bindings'),
                    {asked[i] for i in [*dec, *use]},
                    len(held),
                )
            except ValueError as exc:
                sys.exit(str(exc))
            dec, use = ({i: v for i, v in d.items() if asked[i] not in left_out} for d in (dec, use))
        kept_older = {k: e for k, e in older.items() if k in use.values() or (args.reuse and not e.get('used'))}
        now_keys = {form_key(f) for f in sent} | {old_key(f) for f in sent if old_key(f)}  # #220: an old key found too
        local_keys = {
            form_key(f) for f in fs if f['id'] in local_all
        }  # decided by a local rule now: never the saved answer
        replay = {
            'from': os.path.abspath(src),
            'used': len(dec),
            'vanished': sorted(k for k in by_key if k not in now_keys and k not in local_keys)[:200],
            'vanished_count': sum(1 for k in by_key if k not in now_keys and k not in local_keys),
            'not_decided': sum(1 for f in sent if saved_key(f, by_key) is None),
            'local': len(local_all),
            'local_over_saved': sum(1 for k in by_key if k in local_keys),
            'saved_fingerprint': old.get('fingerprint'),
            'fingerprint': fp,
        }
        rec = {
            **{
                k: old.get(k)
                for k in ('schema', 'model', 'prompt_file', 'prompt_sha256', 'started')
                + (('estimate',) if args.reuse else ())
            },
            **{k: old[k] for k in ('earlier_models', 'carried_model') if old.get(k)},
            'response_from': os.path.abspath(src),
            'own_reply': bool(args.reuse) or os.path.abspath(src) == os.path.abspath(run_path),
            'replay': replay,
            'decisions': old['decisions'],
            'requests': old.get('requests') if args.reuse else [],
            'cost_usd': (old.get('cost_usd') or 0) if args.reuse else 0,
            'original_cost_usd': old.get('original_cost_usd', old.get('cost_usd')),
            'candidates': how,
            'reading_rule': rule_rec,
            **keep,
            **flt_meta,
            **({'older_answers': kept_older} if kept_older else {}),
            'local': {form_key(f): local[f['id']] for f in kept_fs if f['id'] in local},
            **(
                {'dropped': old['_drops'][:DROPPED_KEPT], 'dropped_count': len(old['_drops'])}
                if old.get('_drops')
                else {}
            ),
        }
        reasons = {
            f['id']: old['_why'][k]
            for f in sent
            if f['id'] not in dec and (k := saved_key(f, old.get('_why') or {})) is not None
        }
        if not args.reuse:
            rec['input_sha256'] = input_sha
            rec['bindings'] = old.get('bindings')  # the first request's, never today's
            if left_out:
                rec['replay']['left_out'] = sorted(left_out)[:200]
                rec['replay']['left_out_count'] = len(left_out)
            rec['saved_unfinished'] = old.get('saved_unfinished', aistatus.language_unfinished(old))
            rec['replay']['saved_targets_sha256'] = old.get('targets_sha256')
            if held:
                rec['estimate'] = {k: v for k, v in old.items() if k.startswith('held_back_')}
            resumepass.write_atomic(run_path, json.dumps(rec, ensure_ascii=False, indent=1))
        merge(
            R,
            wo_path,
            written,
            {**dec, **{i: older[k]['answer'] for i, k in use.items()}, **local_all},
            rec,
            held=held,
            contexts=_ctx_written(written),
            readings=readings,
            reasons=reasons,
            dict_rule=dict_rule,
            older=use,
        )
        print(
            f'language step: saved decisions applied by form ({len(dec)} of {len(sent)} forms; {replay["vanished_count"]} no longer found; '
            f'{replay["not_decided"]} not decided{older_words(use)}) · {len(local)} decided by the reading rule'
            + (f' · {len(dict_fs)} by dictionary rule' if dict_fs else '')
            + ' · no AI request'
        )
        return
    if not ai_fs:  # every form handled locally (#123/#162): nothing to send, no network
        if args.dry_run:
            with open(est_path, 'w', encoding='utf-8') as f_:
                json.dump(
                    {
                        'schema': 'language-estimate/1',
                        'model': None,
                        'prompt_sha256': prompt_sha,
                        'forms': len(fs),
                        'sent': 0,
                        'held_back': 0,
                        'requests': 0,
                        'to_send': 0,
                        'reused': 0,
                        'worst_case_usd': 0.0,
                        'per_call_worst_usd': 0.0,
                        'cap_usd': args.max_usd,
                        'max_tokens': [],
                        'words_sent': 0,
                        **est_flt_meta,
                    },
                    f_,
                    indent=1,
                )
            print(f'language step: {len(fs)} forms, all handled locally · nothing to send')
            print('dry run: nothing sent')
            return
        stopped_before, earlier_usd = carried(
            json.load(open(run_path, encoding='utf-8')) if os.path.exists(run_path) else {}, False, {}
        )  # what this folder paid before still counts (#227)
        rec = {
            'schema': 'language-run/1',
            'model': None,
            'prompt_file': os.path.basename(prompt_file),
            'prompt_sha256': prompt_sha,
            'started': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'fingerprint': fp,
            'candidates': how,
            'options': {'grow': bool(args.grow), 'group': bool(args.group)},
            'reading_rule': rule_rec,
            'local': {form_key(f): local[f['id']] for f in kept_fs if f['id'] in local},
            **flt_meta,
            'requests': [],
            'decisions': {},
            'bindings': {},
            'cost_usd': 0,
            'not_decided': 0,
            **({'earlier_cost_usd': earlier_usd} if earlier_usd else {}),
            **({'stopped_in_flight': stopped_before} if stopped_before else {}),
        }
        resumepass.write_atomic(run_path, json.dumps(rec, ensure_ascii=False, indent=1))
        merge(
            R,
            wo_path,
            written,
            dict(local_all),
            rec,
            contexts=_ctx_written(written),
            readings=readings,
            dict_rule=dict_rule,
        )
        out('done')
        print(
            f'language step: {len(local_all)} of {len(fs)} forms handled locally · no AI request · $0.0000 spent on this step'
        )
        return
    # --- the model, its price and parameters (any model is capped: M7)
    load_env()
    done = json.load(open(run_path, encoding='utf-8')) if os.path.exists(run_path) else {}
    can_reuse = done.get('prompt_sha256') == prompt_sha and (
        not done.get('response_from') or done.get('own_reply')
    )  # #151: this folder's own replay too
    try:
        listed = {x['id']: x for x in get('https://openrouter.ai/api/v1/models')['data']}
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        refuse('lookup', f'could not reach OpenRouter to look up the model: {e}')
    answered = reusable(done) if can_reuse else {}  # #227: whichever model answered; only the rest is sent
    had = (
        aistatus.language_model(done) if can_reuse else None
    )  # the model of the last finished request, while OpenRouter lists it
    model = (
        args.model or os.environ.get('LANGUAGE_MODEL') or (had if had in listed else None) or DEFAULT_MODEL
    )  # its own default, never the work order's (Patrick, 2026-11-14)
    m = listed.get(model)
    if m is None:
        refuse('lookup', f'refusing: model "{model}" is not on OpenRouter')
    pin, pout = float(m['pricing']['prompt']), float(m['pricing']['completion'])
    supported = m.get('supported_parameters')
    carry = {}  # #215: after a person's correction of the OCR text, the forms this
    if can_reuse and corrections_of(R):  # folder's own run decided keep their decisions, never asked or paid again;
        by_key_ = {
            **(done.get('decisions') or {}),
            **reviewed_decisions(wo),
        }  # also a person's "Found in OCR Corrections" decisions
        carry = {f['id']: by_key_[k] for f in sent if (k := saved_key(f, by_key_)) is not None}
        sent = [f for f in sent if f['id'] not in carry]
    # #159 (Language step: words over the 5,000-form limit are never tagged or shown): the dollar fill. Forms are sent in
    # their order (kinds, then pages) while the step's worst case fits the smaller of its own limit and the room left in
    # the PDF's (review 29 M4); the rest is held back and shown, never the step refused or left out whole for its cost.
    room = fill_room(args, R, costs.book_spent(R))
    pbook = (
        price_book(args.audit_dir, wo_path) if args.dry_run else None
    )  # review 31 M2: the title and language reserved
    lbook = likely_book(args.audit_dir) if pbook else None  # round 20: the expected figure's stand-in
    sent, more = fill(
        sent, {'title': title, 'language': doc_lang}, words, prompt, prompt_sha, answered, pin, pout, room, pbook
    )
    if more:
        held, held_why = more + held, 'dollars'
    sent_ids = {x['id'] for x in sent}
    written = [f for f in fs if f['id'] in local_all or f['id'] in sent_ids or f['id'] in carry]
    reqs = langreq.requests({'title': title, 'language': doc_lang}, sent, words)
    todo = []
    for n, r in enumerate(reqs, 1):
        text = langreq.user_text(r)
        sha = hashlib.sha256((prompt_sha + text).encode()).hexdigest()[:16]
        mt = costs.allowance('language', len(r['items']))
        ins = langreq.size(dict(r, book=pbook) if pbook else r, prompt)
        ins_x = langreq.size(dict(r, book=lbook), prompt) if lbook else ins
        todo.append(
            {
                'n': n,
                'req': r,
                'sha256': sha,
                'max_tokens': mt,
                'input_est': ins,
                'input_exp': ins_x,
                'worst': ins * pin + mt * pout,
                'reused': sha in answered,
            }
        )
    send = [t for t in todo if not t['reused']]
    used = {t['sha256']: answered[t['sha256']] for t in todo if t['reused']}
    by = (
        model if send else had or model
    )  # who answered: the model sent the rest (none left: the last finished request's), and any other whose answers are kept
    earlier = sorted(
        ({x['model'] for xs in used.values() for x in xs if x.get('model')} | (models_of(done) if carry else set()))
        - {by}
    )
    worst = sum(t['worst'] for t in send)
    est = {
        'forms': len(fs),
        'sent': len(sent),
        'held_back': len(held),
        **est_flt_meta,
        **(held_summary(held, held_why, room) if held else {}),
        **(
            {
                'all_usd_about': round(
                    sum(t['worst'] for t in todo if not t['reused']) * (len(sent) + len(held)) / max(len(sent), 1), 2
                )
            }
            if held and sent
            else {}
        ),
        'requests': len(todo),
        'to_send': len(send),
        'reused': len(todo) - len(send),
        'worst_case_usd': round(worst, 4),
        'per_call_worst_usd': round(max((t['worst'] for t in send), default=0), 4),
        'cap_usd': args.max_usd,
        'price_per_million': [round(pin * 1e6, 4), round(pout * 1e6, 4)],
        'max_tokens': [t['max_tokens'] for t in send],
        'words_sent': sum(len(s['text'].split()) for r in reqs for s in r['snippets']),
    }
    if send:
        try:
            est['expected'] = costhistory.expected(
                [{'kind': 'language', 'input_est': t['input_exp'], 'max_tokens': t['max_tokens']} for t in send],
                model,
                pin,
                pout,
                worst,
            )
        except Exception as ex:
            est['expected'] = {'none': 'error'}
            print(f'note: the expected cost could not be worked out ({type(ex).__name__})')
    over_cap = worst > args.max_usd
    kept = {}
    if args.dry_run:  # one over its own cap is marked refused: never counted toward the PDF (review 08, H1)
        new = {'schema': 'language-estimate/1', 'model': model, 'prompt_sha256': prompt_sha, **est}
        kept = (
            {} if over_cap else costs.kept_refusal(R, 'language', new)
        )  # decide.py's "left out" survives this dry run
        json.dump(
            {
                **new,
                **(
                    {
                        'refused': {
                            'why': 'cap',
                            'worst_usd': worst,
                            'words': f'The language step could cost up to ${worst:.2f}, more than its limit of ${args.max_usd:.2f}.',
                        }
                    }
                    if over_cap
                    else kept
                ),
            },
            open(est_path, 'w', encoding='utf-8'),
            indent=1,
        )
    if carry:
        print(
            f'language step: {len(carry)} word form{"" if len(carry) == 1 else "s"} decided before the correction of the OCR text kept (no AI request)'
        )
    print(
        f'language step: {len(fs)} forms ({len(local)} decided by the reading rule; {len(held)} held back{" by the dollar limit" if held_why == "dollars" else " by LANGUAGE_MAX_FORMS" if held else ""}); '
        f'{len(sent)} in {len(todo)} requests ({len(todo) - len(send)} answered before) · {by}'
        + (f' (earlier requests: {", ".join(earlier)})' if earlier else '')
    )
    if send:
        print('language step: ' + costhistory.terminal_line(est['expected']))
    print(f'language step: Max Estimated Cost: ${worst:.2f} · Limit: ${args.max_usd:.2f}')
    if over_cap:
        refuse(
            'cap',
            f'refusing before any AI request: the language step could cost up to ${worst:.2f}, more than the limit of ${args.max_usd:.2f}. '
            f'To run it, raise the limit for this run: LANGUAGE_MAX_USD={costs.raise_to(worst)}',
            aistatus.WORDS['cap']['language'],
        )
    if kept and os.path.exists(os.path.join(R, 'response.json')):  # the work order has run: the step stays left out
        refuse(
            'book',
            f'refusing before any AI request: {kept["refused"].get("words")}',
            kept['refused'].get('words') or '',
        )
    ref = costs.refused(R, 'language') if not args.dry_run and send else None
    if ref and ref.get('why') == 'book':  # decide.py left it out of the PDF's estimate: it stays out (review 08, H1)
        refuse(
            'book',
            f'refusing before any AI request: {ref.get("words") or "the language step was left out of this PDF's estimate"}',
            ref.get('words') or '',
        )
    spent = costs.book_spent(R)
    if not args.dry_run and spent + worst > args.book_max_usd:
        refuse(
            'book',
            f'refusing before any AI request: this PDF has spent ${spent:.2f} and the language step could add ${worst:.2f}, more than the '
            f'limit of ${args.book_max_usd:.2f} per PDF. To run it, raise the limit for this run: BOOK_MAX_USD={int(spent + worst) + 1}',
            aistatus.WORDS['book']['language'],
        )
    if args.dry_run:
        print('dry run: nothing sent')
        return
    out('started')
    STATE['started'] = True  # #151: from here a crash, a kill or Ctrl-C leaves the step unfinished
    stopped_before, earlier_usd = carried(done, can_reuse, used)  # review 02 M2: kept whatever reuse says
    rec = {
        'schema': 'language-run/1',
        'model': by,
        **({'earlier_models': earlier} if earlier else {}),
        **({'carried_model': had} if carry and had else {}),
        'prompt_file': os.path.basename(prompt_file),
        'prompt_sha256': prompt_sha,
        'started': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'estimate': est,
        'fingerprint': fp,
        'candidates': how,
        'options': {'grow': bool(args.grow), 'group': bool(args.group)},
        'reading_rule': rule_rec,
        **flt_meta,
        'local': {form_key(f): local[f['id']] for f in kept_fs if f['id'] in local},
        'requests': [x for xs in used.values() for x in xs],
        'decisions': {
            form_key(f): carry[f['id']] for f in fs if f['id'] in carry
        },  # from the start: a kill leaves them there
        'cost_usd': requestbudget.rounded_up(done.get('cost_usd') or 0) if can_reuse else 0,
        **({'earlier_cost_usd': earlier_usd} if earlier_usd else {}),
        **({'stopped_in_flight': stopped_before} if stopped_before else {}),
    }
    older = older_answers(done, R, fs, input_sha)

    def close():  # the decisions by form, from every reply that came, into the record and the work order
        dec, dropped, reasons = {}, [], {}
        by_id = {f['id']: f for f in sent}
        for x in rec['requests']:  # a reply cut off (finish 'length') keeps every decision it finished
            if x.get('error'):
                continue  # no reply (an error, no reply in time, after its retry): its forms are `failed`
            d, dr = langreq.parse(
                x.get('text') or '',
                set(x['ids']),
                forms={i: by_id[i]['form'] for i in x['ids'] if i in by_id},
                marks=marks_for(x, R, rec.get('prompt_sha256')),
            )
            dec.update(d)
            dropped += keyed(dr, x.get('id_keys') or {}, {form_key(f): f['form'] for f in sent})
            reasons.update(langreq.no_answer([i for i in x['ids'] if i not in d], dr, x.get('finish')))
        for f in sent:  # #137: a form whose request has no reply at all (an error, no reply in time)
            if f['id'] not in dec and f['id'] not in reasons:
                reasons[f['id']] = 'failed'
        reasons = {i: c for i, c in reasons.items() if i not in dec}
        rec['decisions'] = {
            form_key(by_id[i]): v for i, v in dec.items() if i in by_id
        }  # the AI's only: the rule's are under `local`
        rec['decisions'].update(
            {form_key(f): carry[f['id']] for f in fs if f['id'] in carry}
        )  # #215: the AI's, from this folder's run before
        rec['bindings'] = bindings(
            {'title': title, 'language': doc_lang}, [f for f in fs if f['id'] in sent_ids or f['id'] in carry], words
        )
        if carry:
            rec['carried'] = len(carry)
        rec['dropped'] = dropped[:DROPPED_KEPT]
        rec['dropped_count'] = len(dropped)
        rec['not_decided'] = sum(
            1 for f in sent if f['id'] not in dec
        )  # cut off, invalid, or never sent: listed for a person
        # #227: a form with no decision keeps the answer of an earlier try, marked `used`. The answers not needed now stay in the
        # record while a request is unfinished or forms are held back (the next try may need them); those of a form decided now go
        use = stand_in(older, sent, dec)
        gone = {saved_key(f, older) for f in fs if f['id'] in dec or f['id'] in carry or f['id'] in local_all}
        open_ = bool(aistatus.language_unfinished(rec) or held)
        rec.pop('older_answers', None)
        if left := {
            k: {**e, 'used': True} if k in use.values() else e
            for k, e in older.items()
            if k in use.values() or (open_ and k not in gone)
        }:
            rec['older_answers'] = left
        resumepass.write_atomic(run_path, json.dumps(rec, ensure_ascii=False, indent=1))
        merge(
            R,
            wo_path,
            written,
            {**dec, **{i: older[k]['answer'] for i, k in use.items()}, **carry, **local_all},
            rec,
            held=held,
            contexts=_ctx_written(written),
            readings=readings,
            reasons=reasons,
            dict_rule=dict_rule,
            older=use,
        )
        return dec, use

    if send:
        key = os.environ.get('OPENROUTER_API_KEY') or refuse(
            'error', 'no OPENROUTER_API_KEY: put it in .env or export it'
        )
        credit = aisend.credit_left(get, key)
        if credit is not None and credit < worst:
            refuse(
                'credit',
                f'refusing: the language step could cost up to ${worst:.2f}, more than the ${credit:.2f} of credit left',
            )
        sendcheck.arm(sendcheck.step(R, args.audit_dir, args.pdf))  # every request below asks it first
        os.makedirs(os.path.join(R, 'language_requests'), exist_ok=True)
        try:
            digest = json.load(open(os.path.join(args.audit_dir, 'digest.json'), encoding='utf-8'))
        except (OSError, ValueError):
            digest = None
        if older:  # in the record from the start: a kill leaves them there, and the work order as it was
            now = set(
                stand_in(
                    older, [f for f in sent if f['id'] in {it['id'] for t in send for it in t['req']['items']}], ()
                ).values()
            )
            rec['older_answers'] = {k: {**e, 'used': True} if k in now else e for k, e in older.items()}
        try:
            send_live(
                R,
                rec,
                send,
                todo,
                sent,
                words,
                title,
                doc_lang,
                model,
                prompt,
                prompt_file,
                supported,
                pin,
                pout,
                key,
                digest,
                args.max_usd,
                spent,
                args.book_max_usd,
                credit,
            )
        except (
            BaseException
        ):  # Ctrl-C, or a request that broke the step: what came, and the earlier answers for the rest
            if older:
                close()
            raise
    dec, use = close()
    out('done')
    print(
        f'language step: {len(dec)} of {len(sent)} forms decided by the AI ({rec["not_decided"]} not decided{older_words(use)}), {len(local)} by the reading rule'
        + (f', {len(dict_fs)} by the dictionary rule' if dict_fs else '')
        + f' · ${rec["cost_usd"]:.4f} spent on this step'
    )


CONTEXT_CUT = 2000  # characters: well above the longest adopted context (sentence mode caps each side)


def contexts_of(fs, words, reqs=None):
    """{form id: its first place's context as the requests sent it, the place in [brackets]}: what the review page shows
    beside a form. Taken from the built requests' own snippets (langreq.sent_contexts, review 19 L1); a form no snippet
    shows falls back to langreq.place_text. Rows of a finished run keep the contexts stored when its step ran."""
    sent = langreq.sent_contexts(reqs or [])
    out = {}
    for f in fs:
        if f['id'] in sent:
            out[f['id']] = sent[f['id']][:CONTEXT_CUT]
            continue
        p = next((q for q in f['places'] if q.get('w0') is not None), None)
        if p is None:
            continue
        out[f['id']] = langreq.place_text(p, words)[:CONTEXT_CUT]
    return out


def older_words(use):
    return (
        f'; {len(use)} of them {"keeps the answer" if len(use) == 1 else "keep the answers"} of an earlier try'
        if use
        else ''
    )


def merge(
    R, wo_path, fs, dec, rec, held=(), note=None, contexts=None, readings=None, reasons=None, dict_rule=None, older=()
):
    """workorder.json's language_parts from the decisions (checked as every work order is), and, beside them in
    language_run.json, what a person must decide: non-Latin places the AI left untagged (review 02, M6) and every
    existing tag's answer. Always written, on every path (a fresh call, a reuse, a saved reply), so a later rebuild of
    workorder.json (decide.py --response-file) can put them back (review 02, M8). older: the ids of the forms whose decision
    is an earlier try's (#227): still counted as not decided."""
    if not os.path.exists(wo_path):
        return
    wo = json.load(open(wo_path, encoding='utf-8'))
    asked = [form_key(f) for f in fs]  # as they were sent; from here on without an English "the" or "and" at an edge
    fs, dec, trims = langreq.trim_english(fs, dec)
    lp = langreq.to_rows(fs, dec, readings=readings, reasons=reasons, dict_rule=dict_rule)
    tmp = {'language_parts': lp}
    dropped = workorder_check.check_language_parts(tmp, 10**6)
    if tmp.get('language_parts', {}).get('parts'):
        wo['language_parts'] = tmp['language_parts']
    else:
        wo.pop('language_parts', None)
    lp = wo.get('language_parts') or {}
    json.dump(wo, open(wo_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if rec is None:
        return
    if (wo.get('source') or {}).get('sha256'):
        rec['input_sha256'] = wo['source']['sha256']
    rec['targets_sha256'] = hashlib.sha256(json.dumps(asked).encode()).hexdigest()
    rec.pop('trimmed', None)
    if trims:
        rec['trimmed'] = [{k: v for k, v in t.items() if k not in ('id', 'forms')} for t in trims]
    person = []
    for f in fs:
        d = dec.get(f['id'])
        if d and d.get('rule') == langfilter.RULE:
            continue
        non_latin = any(c.startswith(langreq.NON_LATIN) for c in f['class'])
        if (
            f['group'] == 'existing' or (not d and non_latin) or (d and langreq.needs_person(f, d))
        ):  # note 6e: low in any script
            person.append(
                {
                    'form': f['form'],
                    'group': f['group'],
                    'places': len(f['places']),
                    'current': f.get('current'),
                    'answer': d,
                    'pages': sorted({p['page'] for p in f['places']})[:20],
                }
            )
    rec['needs_person'] = person
    rec['parts'] = len(langreq.expand(wo.get('language_parts')))
    rec['parts_dropped'] = dropped[:50]
    rec['language_parts'] = wo.get('language_parts') or {
        'parts': []
    }  # decide.py puts these back when it rebuilds workorder.json (M8)
    if contexts:  # the words around each form, for the review page only (kept beside the digest, never in the record)
        key_of = {f['id']: e['key'] for f, e in zip(fs, (wo.get('language_parts') or {}).get('forms') or [])}
        for t in trims:  # the brackets around the shorter form
            old, new = t['forms']
            a, _, b = old.partition(new)
            if t['id'] in contexts:
                contexts = {**contexts, t['id']: contexts[t['id']].replace(f'[{old}]', f'{a}[{new}]{b}', 1)}
        rec['contexts'] = {key_of[i]: c for i, c in contexts.items() if i in key_of}
    rec['held_back'] = [f['form'] for f in held][:200]
    rec['held_back_count'] = len(held)
    if held:  # #159: kinds, the keys' hash, and why (from the step's own estimate when it ran)
        e_ = rec.get('estimate') or {}
        rec.update(held_summary(held, e_.get('held_back_why') or 'forms'))
        if e_.get('held_back_limit'):
            rec['held_back_limit'] = e_['held_back_limit']
    else:
        for k in ('held_back_by_kind', 'held_back_sha', 'held_back_why', 'held_back_limit'):
            rec.pop(k, None)
    nd = collections.defaultdict(list)  # forms with no decision (cut off, invalid, a failed request), by group
    for f in fs:
        if f['id'] not in dec or f['id'] in older:
            nd[f['group']].append(f['form'])
    rec['not_decided_forms'] = {g: v[:200] for g, v in nd.items()}
    rec['not_decided'] = sum(len(v) for v in nd.values())
    rec['parts_local'] = sum(1 for f in (wo.get('language_parts') or {}).get('forms') or [] if f.get('rule'))  # #123
    if note:
        rec['note'] = note
    resumepass.write_atomic(os.path.join(R, 'language_run.json'), json.dumps(rec, ensure_ascii=False, indent=1))


STATE = {'R': None, 'outcome': False, 'started': False}


def out(why, words='', detail=''):
    """#151: how the step ended, in ai_outcome.json (only with --outcome: run_api.sh's own calls; an estimate never records)."""
    if STATE['outcome'] and STATE['R']:
        aistatus.record(STATE['R'], 'language', why, words, detail)


def on_exit(e):
    """#151, review 24 L2: a step that stops after it started, with nothing recorded since, is recorded as an error (Ctrl-C
    with its own words). A refusal already recorded is never overwritten; a kill runs nothing and leaves `started`."""
    if STATE['outcome'] and STATE['started'] and STATE['R']:
        aistatus.on_exit(STATE['R'], 'language', e)


if __name__ == '__main__':
    try:
        main()
    except BaseException as e:
        on_exit(e)
        raise
