"""lib/ocrlang.py: "Suggest language with AI" (#211 (Intake: suggest OCR language with a small vision-AI check when local
detection cannot tell Chinese from Japanese)). The pure parts of suggest_ocr_lang.py, shared with the app: which scanned
pages are sent, the prompt, the reply's reading, and the files the step leaves in the run's _intake/. No network here.

    pick_pages(flagged, scanned, skip, n)   up to n pages: spread evenly over the flagged pages first, then topped up from
                                            evenly spaced interior scanned pages
    pages_for(R, kind, pdf)                 (flagged, scanned, skip) for a question kind: first | cjk | reocr
    search(R, …, probe, …)                  a CJK question with fewer than 4 flagged pages: more CJK pages found by probing
                                            (the flagged pages' neighbours, the last 10%, the rest spread) before topping up
    scope(R, kind), offered(scope, codes)   which languages the AI may answer with: 'cjk' (a question about Chinese, Japanese
                                            or Korean text) offers the CJK packs only, with prompts/ocr_lang_cjk_v1.md; 'all' (a
                                            script other than Latin, or none told) every installed one, with prompts/ocr_lang_v1.md
    prompt_text(template, choices)          the prompt with the offered languages listed
    parse(text, allowed)                    {lang, reason, note}: one offered code or None; anything else is None with a note
    saved(R), paid(R), current(R, sha)      the saved suggestion, what it cost this folder, the one for this PDF (its sha256)

Files (all in <run>/_intake/, kept with the intake):
    ai_lang_pages/p<N>.jpg       the page images sent (150 DPI, long side at most 1,500 px)
    ai_lang_cjk_search.json      a CJK question with fewer than 4 flagged pages: the pages probed for CJK text and those found
                                 (search(); reused by the paid job and by a second estimate for the same PDF)
    ai_lang_estimate.json        the free estimate (--dry-run): pages, images' sha256, model, prompt, choices, worst case
    ai_lang_suggestion.json      the answer: {lang, reason, note, pages, model, prompt, cost_usd, …}; its cost counts toward
                                 the PDF's limit (lib/costs.py book_spent) and in the record's total (report.py)

The model is anthropic/claude-sonnet-5.6 by default (OCR_LANG_AI_MODEL; #227). On calibration c's 72 books and pages it had two
complete runs with every answer right or rightly none, and 16 more right before the credit ran out in the third (56 not given).
The calibrations below are Sonnet 5.5's, the default before it. Calibration b (handoff/209-index-bib-and-211-ai-lang/05,
runs/209-index-bib-and-211-ai-lang/calibration_211b.json), each set run twice on the production page selection: with every
language offered, 5 of 28 CJK books got English or another wrong answer in a run; with the CJK packs only, none got English,
and 1-2 got the wrong CJK pack (a mixed Chinese and Japanese book, and one with a handful of mixed character forms); on 15
non-CJK scans and test pages, no wrong answer. Calibration c (handoff 07, runs/209-index-bib-and-211-ai-lang/
calibration_211c.json), after search() and intake's stray-reading rule, each book three times against keys settled before
any call: no wrong answer in 216; of 48 CJK books, 43 a right pack every run, 5 none (4 acceptable: mixed Chinese and
Japanese, or no CJK on the pages; 1 with Traditional, Simplified and a Japanese title in its footnotes); 24 non-CJK or
picture-only scans right or none, one answer changing between two acceptable ones.
"""

import os, re, json, hashlib

PROMPT_FILE = 'ocr_lang_v1.md'  # scope 'all': every installed OCR language, the Latin-script rule
PROMPT_CJK = 'ocr_lang_cjk_v1.md'  # scope 'cjk': the CJK packs only (the calibrated wording of 03 §2)
# The CJK packs (webapp/books.py OCR_CHOICES): each includes English, so a CJK question loses nothing by offering only these
CJK_CODES = ('chi_tra+eng', 'chi_sim+eng', 'jpn+eng', 'jpn_vert+jpn+eng', 'kor+eng')
PAGES_DIR, ESTIMATE, SAVED = 'ai_lang_pages', 'ai_lang_estimate.json', 'ai_lang_suggestion.json'
N_PAGES, DPI, LONG_SIDE, JPEG_QUALITY = 4, 150, 1500, 85
MAX_TOKENS = 2048
DEFAULT_MODEL = 'anthropic/claude-sonnet-5.6'
DEFAULT_MAX_USD = 0.10  # OCR_LANG_MAX_USD: the most one check may cost
INPUT_MARGIN = 1.25  # the worst case's room over the input estimate (as the other steps)
KINDS = ('first', 'cjk', 'reocr')
# Tesseract OSD's script names that mean Chinese, Japanese or Korean (intake.py OSD_SCRIPTS reads them as kana / hangul / han)
CJK_SCRIPTS = {'Han', 'HanS', 'HanT', 'Japanese', 'Hiragana', 'Katakana', 'Korean', 'Hangul'}


class Stop(Exception):
    """The check can't be made, in plain words."""


def _load(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def intake_dir(R):
    return os.path.join(R, '_intake')


def scope(R, kind):
    """'cjk' or 'all': the languages a question lets the AI answer with. CJK (the CJK packs only): intake's CJK stop ('cjk'),
    the stop for CJK under an existing OCR layer ('reocr'), and a 'first' question whose scans showed Han characters with no
    kana or Hangul, or kana and Hangul both (languages.json han_only, found 'cjk' or 'mixed'). All (every installed language):
    a 'first' question about another script, or none told (found 'other', 'unknown')."""
    if kind in ('cjk', 'reocr'):
        return 'cjk'
    lj = _load(os.path.join(intake_dir(R), 'languages.json')) or {}
    return 'cjk' if lj.get('han_only') or lj.get('found') in ('cjk', 'mixed') else 'all'


def offered(sc, codes):
    """The languages the AI may answer with, in the question's order: for scope 'cjk' the CJK packs only."""
    return [c for c in codes if c in CJK_CODES] if sc == 'cjk' else list(codes)


def prompt_file(sc):
    return PROMPT_CJK if sc == 'cjk' else PROMPT_FILE


def prompt_path(pipeline_dir, name=PROMPT_FILE):
    """pipeline/prompts/, else the repo's prompts/: the one lookup the script and the app's Spend both use."""
    for d in (os.path.join(pipeline_dir, 'prompts'), os.path.join(os.path.dirname(pipeline_dir), 'prompts')):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def prompt_sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def prompt_text(template, choices):
    """The prompt with the offered languages, one line each: - "code": Name."""
    return template.replace('{CHOICES}', '\n'.join(f'- "{c}": {n}' for c, n in choices))


# ------------------------------------------------------------------ the pages
def even(xs, n):
    """n items of xs spread evenly from first to last (all of them when there are no more than n)."""
    xs = list(xs)
    if n <= 0:
        return []
    if len(xs) <= n:
        return xs
    if n == 1:
        return [xs[len(xs) // 2]]
    return [xs[round(i * (len(xs) - 1) / (n - 1))] for i in range(n)]


def interior(pages, n=N_PAGES):
    """The scanned pages without up to 3 at each end (covers, back matter), when enough remain to spare (as intake's sampling)."""
    pages = list(pages)
    trim = min(3, max(0, (len(pages) - n) // 2))
    return pages[trim : len(pages) - trim] if trim else pages


def pick_pages(flagged, scanned, skip=(), n=N_PAGES):
    """Up to n pages, in page order: spread evenly over the flagged pages first; when fewer than n are flagged, the rest from
    evenly spaced interior scanned pages (skip: pages known to hold no readable text)."""
    fl = sorted({int(p) for p in flagged or []})
    if len(fl) >= n:
        return even(fl, n)
    sk = {int(p) for p in skip or []}
    pool = [p for p in interior(sorted({int(p) for p in scanned or []}), n) if p not in fl and p not in sk]
    return sorted(fl + even(pool, n - len(fl)))


# ------------------------------------------------------------------ the CJK page search (review 06 M3)
SEARCH = 'ai_lang_cjk_search.json'
SEARCH_PROBES, SEARCH_SECONDS = (
    24,
    90,
)  # the most probes, and seconds, one search may take. Measured (handoff 07 §4: 48 CJK
#   books, one at a time on an idle machine): 42 searched, median 28.9 s and 5 probes,
#   at most 15 probes; 8 stopped at the 90 s limit (the probe under way finishes: up to
#   101 s), none at 24 probes; pages sent holding CJK, 34 books with a text-layer
#   census: 0.48 of up to four before the search, 0.88 with it
SEARCH_TAIL = 0.10  # the last 10% of the pages to OCR: glossaries, character lists


def _midpoint(xs):
    """xs spread out: the middle first, then the middles of each half, and so on."""
    out, q = [], [(0, len(xs) - 1)]
    while q:
        lo, hi = q.pop(0)
        if lo > hi:
            continue
        m = (lo + hi) // 2
        out.append(xs[m])
        q += [(lo, m - 1), (m + 1, hi)]
    return out


def search_order(flagged, scanned, skip=(), done=()):
    """The order a CJK question's pages are probed in: (1) the flagged pages' neighbours, ±1 then ±2 (CJK sits in clusters:
    a glossary, a quoted passage); (2) the last 10% of the scanned pages, spread; (3) the rest, spread. Never a flagged page,
    a page in skip (no text to read) or in done (the CJK stop already probed it and found no strong CJK there)."""
    sc = sorted({int(p) for p in scanned or []})
    have = set(sc)
    fl = sorted({int(p) for p in flagged or []})
    out_ = set(fl) | {int(p) for p in skip or []} | {int(p) for p in done or []}
    order, seen = [], set()

    def add(p):
        if p in have and p not in out_ and p not in seen:
            order.append(p)
            seen.add(p)

    for d in (1, 2):
        for f in fl:
            add(f - d)
            add(f + d)
    for p in _midpoint(sc[len(sc) - max(1, -(-len(sc) * 10 // 100)) :] if sc else []):
        add(p)
    for p in _midpoint(sc):
        add(p)
    return order


def cjk_probe_todo(ps, mode, probe_sample):
    """The order intake's CJK stop probes the pages to OCR in (intake.py calls this; stop_probed reads it back): every page
    ('all'), a spread sample of probe_sample pages ('sample'), or the sample then the rest in page order ('until the first
    CJK page')."""
    ps = list(ps)
    sample = (
        sorted({ps[int(k * (len(ps) - 1) / (probe_sample - 1))] for k in range(probe_sample)})
        if len(ps) > 1
        else list(ps)
    )
    return ps if mode == 'all' else sample if mode == 'sample' else sample + [p for p in ps if p not in sample]


def stop_probed(ij, probe_sample):
    """The pages intake's CJK stop probed, from intake.json: the first pages_checked of cjk_probe_todo()."""
    cp = (ij or {}).get('cjk_probe') or {}
    ps = ((ij or {}).get('plan') or {}).get('ocr_pages') or []
    if not ps or not cp.get('pages_checked'):
        return []
    return cjk_probe_todo(ps, cp.get('mode'), probe_sample)[: int(cp['pages_checked'])]


def search(
    R,
    pdf_sha,
    kind,
    flagged,
    scanned,
    skip,
    probe,
    done=(),
    want=N_PAGES,
    max_probes=SEARCH_PROBES,
    max_seconds=SEARCH_SECONDS,
    langs=None,
    clock=None,
    on_start=None,
):
    """More pages with CJK text for a CJK question that has fewer than `want` flagged: probe (page -> {strong, …}) in
    search_order until the flagged and found pages make `want`, or max_probes, or max_seconds. Saved in
    _intake/ai_lang_cjk_search.json and reused while the PDF (sha256), the question, its flagged pages and the settings are
    the same (a second estimate and the paid job never probe again); a search saved for another PDF is ignored.
    Returns {pdf_sha256, kind, flagged, settings, probed: [{page, strong, …}], found, seconds, stopped, reused}."""
    import time, datetime

    clock = clock or time.time
    fl = sorted({int(p) for p in flagged or []})
    settings = {'want': want, 'max_probes': max_probes, 'max_seconds': max_seconds, 'langs': langs}
    p = os.path.join(intake_dir(R), SEARCH)
    old = _load(p)
    if (
        isinstance(old, dict)
        and old.get('pdf_sha256') == pdf_sha
        and old.get('kind') == kind
        and old.get('flagged') == fl
        and old.get('settings') == settings
    ):
        return dict(old, reused=True)
    if on_start:
        on_start()
    t0 = clock()
    probed, found, stopped = [], [], 'order'
    for pg in search_order(fl, scanned, skip, done):
        if len(fl) + len(found) >= want:
            stopped = 'enough'
            break
        if len(probed) >= max_probes:
            stopped = 'probes'
            break
        if clock() - t0 >= max_seconds:
            stopped = 'seconds'
            break
        r = dict(probe(pg) or {})
        r['strong'] = bool(r.get('strong'))
        probed.append({'page': pg, **r})
        if r['strong']:
            found.append(pg)
    else:
        if len(fl) + len(found) >= want:
            stopped = 'enough'
    d = {
        'schema': 'ocr-lang-cjk-search/1',
        'date': datetime.datetime.now().isoformat(timespec='seconds'),
        'pdf_sha256': pdf_sha,
        'kind': kind,
        'flagged': fl,
        'settings': settings,
        'skipped_as_probed': len(set(done or [])),
        'probed': probed,
        'found': found,
        'seconds': round(clock() - t0, 1),
        'stopped': stopped,
    }
    os.makedirs(intake_dir(R), exist_ok=True)
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)
    return dict(d, reused=False)


def text_less_pages(pdf):
    """The pages with no text at all (pypdfium2): what a 'first' question's scanned pages are (intake's image-only pages,
    whose list languages.json doesn't keep)."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    doc = pdfium.PdfDocument(pdf)
    out = []
    try:
        for i in range(len(doc)):
            tp = doc[i].get_textpage()
            if tp.count_chars() == 0:
                out.append(i + 1)
    finally:
        doc.close()
    return out


def pages_for(R, kind, pdf):
    """(flagged, scanned, skip) for a question kind. first: the sampled scans Tesseract read as Chinese, Japanese or Korean
    (languages.json), scanned = the pages with no text; cjk: the pages intake's CJK check named ("OCR language needed"),
    scanned = the pages to be OCR'd; reocr: the pages whose images show CJK the existing OCR text lacks, scanned = the pages
    with an OCR layer."""
    I = intake_dir(R)
    if kind == 'first':
        lj = _load(os.path.join(I, 'languages.json')) or {}
        sp = [
            d
            for d in (lj.get('evidence') or {}).get('scan_pages') or []
            if isinstance(d, dict) and isinstance(d.get('page'), int)
        ]
        return (
            [d['page'] for d in sp if d.get('script') in CJK_SCRIPTS],
            text_less_pages(pdf),
            [d['page'] for d in sp if not d.get('script')],
        )
    ij = _load(os.path.join(I, 'intake.json')) or {}
    if kind == 'cjk':
        f = next((f for f in ij.get('flags') or [] if f.get('what') == 'OCR language needed'), {}) or {}
        return (f.get('pages') or [], (ij.get('plan') or {}).get('ocr_pages') or [], [])
    if kind == 'reocr':
        c = (ij.get('ocr_layer_test') or {}).get('cjk_on_images') or {}
        return (
            [p for p in c.get('pages') or [] if isinstance(p, int)],
            ((ij.get('triage') or {}).get('pages') or {}).get('ocr-layer') or [],
            [],
        )
    raise Stop(f'no such question: {kind}')


def render(pdf, pages, out_dir):
    """Each page at DPI, its long side at most LONG_SIDE px, as JPEG: [{page, file, sha256, width, height}]. Same input, same bytes."""
    import pypdfium2 as pdfium
    from PIL import Image
    from lib import pdfium_fix  # noqa: F401

    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):  # only this check's pages stay
        if re.fullmatch(r'p\d+\.jpg', f):
            os.remove(os.path.join(out_dir, f))
    doc = pdfium.PdfDocument(pdf)
    out = []
    try:
        for p in pages:
            bm = doc[p - 1].render(scale=DPI / 72)
            im = bm.to_pil().convert('RGB')
            bm.close()
            w, h = im.size
            if max(w, h) > LONG_SIDE:
                s = LONG_SIDE / max(w, h)
                im = im.resize((max(1, int(w * s)), max(1, int(h * s))), Image.LANCZOS)
            f = os.path.join(out_dir, f'p{p}.jpg')
            im.save(f, format='JPEG', quality=JPEG_QUALITY)
            out.append(
                {
                    'page': p,
                    'file': os.path.relpath(f, os.path.dirname(os.path.dirname(out_dir))),
                    'sha256': sha_file(f),
                    'width': im.size[0],
                    'height': im.size[1],
                }
            )
    finally:
        doc.close()
    return out


def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def input_estimate(images, prompt):
    """Input tokens, from above: each image at width × height / 750 (the model scales larger ones down), the prompt at a token
    per three characters."""
    return sum(-(-i['width'] * i['height'] // 750) for i in images) + len(prompt) // 3 + 50


def plan_sha(p):
    """What the request will send, as one hash: the PDF, the question, the pages and their images, the model, the prompt and
    the languages offered. The app's Spend passes the one it showed; a different one is refused."""
    keep = {
        k: p.get(k) for k in ('pdf_sha256', 'kind', 'pages', 'model', 'prompt_sha256', 'choices', 'max_tokens', 'scope')
    }
    keep['images'] = [i.get('sha256') for i in p.get('images') or []]
    if p.get('cjk_search'):
        keep['cjk_found'] = (p['cjk_search'] or {}).get('found')  # review 06 M3: the pages the search found
    return hashlib.sha256(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ------------------------------------------------------------------ the reply
def _obj(text):
    s = (text or '').strip()
    m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', s, re.S) or re.search(r'\{.*\}', s, re.S)
    if m:
        s = m.group(1) if m.re.groups else m.group(0)
    try:
        o = json.loads(s)
    except ValueError:
        return None
    return o if isinstance(o, dict) else None


def readable(text):
    """A reply that can be read (for the one retry rule, lib/aisend.py): a JSON object with a lang key."""
    o = _obj(text)
    return o is not None and 'lang' in o


RAW_KEPT = 300  # the start of a reply that gave no answer, kept in the record (never on the page)


def parse(text, allowed, finish=None):
    """{lang, reason, note}. lang is one of `allowed` (the languages this question offers) or None; an empty reply, a reply
    that isn't the JSON asked for, or a code not offered here is read as None, with a note saying so (never an invented code).
    A reply that gives no answer at all says which (`no_answer`): 'declined' (refusal wording, lib/cjkocr.REFUSAL, or the
    finish reason content_filter), 'empty' (nothing, no filter flag) or 'unreadable' (anything else that can't be read),
    with its first RAW_KEPT characters (`raw_head`)."""
    from lib.cjkocr import REFUSAL

    t = text or ''

    def none(kind, note):
        return {
            'lang': None,
            'reason': '',
            'note': note,
            'no_answer': kind,
            **({'raw_head': t[:RAW_KEPT]} if t.strip() else {}),
        }

    o = _obj(t) if t.strip() else None
    if o is None or 'lang' not in o:
        if finish == 'content_filter' or REFUSAL.search(t[:400]):
            return none('declined', 'the AI declined to answer')
        if not t.strip():
            return none('empty', 'the AI gave an empty reply')
        return none('unreadable', "the AI's reply was not in the form asked for")
    reason = ' '.join(str(o.get('reason') or '').split())[:600]
    lang = o.get('lang')
    if lang is None or (isinstance(lang, str) and lang.strip().lower() in ('', 'null', 'none')):
        return {'lang': None, 'reason': reason, 'note': None}
    if isinstance(lang, str) and lang in set(allowed):
        return {'lang': lang, 'reason': reason, 'note': None}
    return {
        'lang': None,
        'reason': reason,
        'note': f'the AI named a language that is not one of those offered here ({str(lang)[:40]})',
        'named': str(lang)[:40],
    }  # review 06 M1: the code stays in the record; the page shows a name (webapp/lang.py)


def no_answer(d):
    """'declined', 'empty' or 'unreadable' for a saved answer that gave none (a record saved before `no_answer` read from its
    note), else None."""
    if not isinstance(d, dict) or d.get('lang') or d.get('named'):
        return None
    if d.get('no_answer'):
        return d['no_answer']
    return {'the AI gave an empty reply': 'empty', "the AI's reply was not in the form asked for": 'unreadable'}.get(
        d.get('note') or ''
    )


# ------------------------------------------------------------------ what is kept
def saved(R):
    """The saved suggestion, or None. Its cost_usd is in six places, but `calls` has each charge as OpenRouter gave it: the cost is taken
    from there and rounded up, so that no limit counts less than was paid."""
    from lib import costread

    return exact(costread.SUGGESTION(_load(os.path.join(intake_dir(R), SAVED)))[0])


def exact(d):
    """A saved suggestion with its cost as its calls have it, or None. Its amounts are read already (lib/costread.py)."""
    if not isinstance(d, dict):
        return None
    paid_ = sum(c.get('cost') or 0 for c in d.get('calls') or [])
    if paid_ and abs(paid_ - (d.get('cost_usd') or 0)) <= 1e-6:
        return {**d, 'cost_usd': _rounded_up(paid_)}
    return d


def _rounded_up(amount: float) -> float:
    """In millionths of a dollar, never less than the amount: as lib/costs.py counts what was paid."""
    from lib import requestbudget  # here, so that reading a suggestion doesn't load the AI steps

    return requestbudget.rounded_up(amount)


def estimate_file(R):
    d = _load(os.path.join(intake_dir(R), ESTIMATE))
    return d if isinstance(d, dict) else None


def paid(R):
    """What the check cost this run folder: its known cost plus any charge not known at its worst case (a call with no
    reply in time), as the other steps count them toward the PDF's limit."""
    d = saved(R)
    return total(d)


def total(d):
    """A saved suggestion's money: this check's cost, any charge not known at its worst case, and earlier checks' (a check
    asked again replaces the answer, never the money). Rounded up, as the limits count it."""
    from lib import costread

    d = costread.SUGGESTION(d)[0] or {}
    return _rounded_up(sum(float(d.get(k) or 0) for k in ('cost_usd', 'worst_usd', 'earlier_cost_usd')))


def current(R, sha):
    """The saved suggestion when it was made for this PDF (its sha256), else None (a stale one is never shown)."""
    d = saved(R)
    return d if d and sha and d.get('pdf_sha256') == sha and d.get('outcome') == 'done' else None


def summary(d):
    """For record.json (report.py): the answer and its cost, without the images."""
    if not isinstance(d, dict):
        return None
    return {
        k: d.get(k)
        for k in (
            'kind',
            'scope',
            'choices',
            'pages',
            'model',
            'prompt_file',
            'prompt_sha256',
            'lang',
            'reason',
            'note',
            'named',
            'no_answer',
            'raw_head',
            'cjk_search',
            'outcome',
            'cost_usd',
            'worst_usd',
            'earlier_cost_usd',
            'date',
            'pdf_sha256',
        )
        if d.get(k) is not None
    }
