"""contrast.py: text contrast (WCAG 1.4.3) as the report and the evaluation page read it.

verify.py measures the finished PDF in a separate process, beside veraPDF:
    job = contrast.start(pdf); ...; out['contrast'] = contrast.finish(job, pages)

The result lands in record.json as verify.contrast (schema "contrast/1"); lib/contrast_measure.py measures, this module
groups what was measured and holds every word shown about it. Standard library only: the app and the report never load
numpy. Nothing is recolored, and nothing here can block shipping. Older runs have no result: read as "not checked".

    CONTRAST_TIMEOUT=900   whole seconds (default: 900, or 2 per page in a book of over 450 pages); CONTRAST=off skips the check

The book's state is the first of these that applies:

    not_run          the check did not finish, or was turned off ({'schema', 'not_run': why})
    below_limit      text below the limit was found
    cant_tell        nothing below the limit, but the answer depends on which bit of the background is compared, or a page
                     could not be read by the check
    passes           nothing found, and the text of at least 90% of the pages with content was measured
    not_measurable   most of the book is scanned or pictures
"""

import os, re, sys, json, math, time, atexit, tempfile, subprocess, collections

SCHEMA = 'contrast/1'
ROW = 'Text contrast: none below the WCAG limit (1.4.3)'  # the row's name in "Automated Checks"
SECTION = 'Text Contrast'
SECTION_KEY = 'text-contrast'
LEAST, PER_PAGE = 900, 2  # seconds; a scan of 1,467 pages took over 900 on a busy computer
COVERED = 0.9  # the share of the pages with content that must be measured for "passes"
PICTURE, PICTURE_LETTERS = 0.5, 50  # a page at least half pictures needs this many printed letters to count as measured
TOL, TOL_SCAN = 24, 40  # two colors are alike when every channel is this near
STRAY_PAGES = 2  # stray letters on more pages than this are a pattern, not an accident: listed
MARGIN = 0.2  # scan noise: a scanned word is below the limit only by more than this
KINDS = {
    'running': 'Running heads and page numbers',
    'labels': 'Figure, table and map labels',
    'picture': 'Text over a picture',
    'web': 'Web addresses',
    'headings': 'Headings and bold text',
    'other': 'Other text',
    'scanned': 'Scanned headings and labels',
}
LABELS = ('Passed', 'Requires a Person', 'Not Checked')  # the evaluation page's words for automated evidence
LOW = 'most of this book was not measured'
CAPTION = re.compile(r'^(figure|fig\.?|table|map|plate|illustration|photo|diagram|chart|box)\s*\d', re.I)
WEB = re.compile(r'https?:|www\.|\.(org|com|edu|net)\b', re.I)


# ---- the check as a process


def start(pdf):
    """Start the check on pdf in the background. Returns a job for finish(). The process stops with verify.py, also when
    verify.py stops halfway."""
    job = {'t0': time.time(), 'why': None}
    if os.environ.get('CONTRAST') == 'off':
        job['why'] = 'turned off for this run (CONTRAST=off)'
        job['off'] = True
        return job
    try:
        job['out'], job['err'] = tempfile.TemporaryFile(), tempfile.TemporaryFile()
        job['proc'] = subprocess.Popen(
            [sys.executable, '-m', 'lib.contrast_measure', os.path.abspath(pdf)],
            stdout=job['out'],
            stderr=job['err'],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        )
        atexit.register(stop, job)
    except OSError as e:
        job['why'] = f'the contrast check could not start ({e})'
    return job


def stop(job):
    p = job.get('proc')
    if p and p.poll() is None:
        p.kill()
        p.wait()


def time_limit(pages):
    """Seconds: CONTRAST_TIMEOUT, or from the number of pages when it is not set or not a whole number above 0 ("15m")."""
    try:
        most = int(os.environ.get('CONTRAST_TIMEOUT') or 0)
    except ValueError:
        most = 0
    return most if most > 0 else max(LEAST, PER_PAGE * pages)


def finish(job, pages=0):
    """Wait for the job and return its result, or {'schema', 'not_run': reason}. The time limit counts from the start and grows
    with the number of pages."""

    def no(why):
        return {'schema': SCHEMA, 'not_run': why, **({'off': True} if job.get('off') else {})}

    if job.get('why'):
        return no(job['why'])
    most = time_limit(pages)
    try:
        rc = job['proc'].wait(timeout=max(1, most - (time.time() - job['t0'])))
    except subprocess.TimeoutExpired:
        stop(job)
        return no(f'the contrast check took longer than {most} s')
    finally:
        atexit.unregister(stop)
    job['out'].seek(0)
    job['err'].seek(0)
    try:
        got = json.loads(job['out'].read())
    except ValueError:
        got = None
    if rc or not isinstance(got, dict) or got.get('schema') != SCHEMA:
        last = [x for x in job['err'].read().decode('utf-8', 'replace').splitlines() if x.strip()]
        return no(f'the contrast check stopped (exit {rc}): {(last[-1] if last else "no result written")[:300]}')
    return got


# ---- limits


def limit(size, bold):
    """The ratio WCAG requires: 3 from 18 pt, or 14 pt in bold; else 4.5. The .05 absorbs rounding in font matrices."""
    return 3.0 if size >= 17.95 or bold and size >= 13.95 else 4.5


def scan_verdict(ratio, size):
    """(result, limit) of a scanned word. OCR gives no weight, so 14 to 18 pt is below only under the lower limit; under 1.3
    the box may have missed the word."""
    need = 3.0 if size >= 17.95 else 4.5
    sure = (3.0 if size >= 13.95 else 4.5) - MARGIN
    return ('cant_tell' if ratio < 1.3 else 'fail' if ratio < sure else 'cant_tell' if ratio < need else 'pass'), need


# ---- grouping


def alike(a, b, tol=TOL):
    return a is None and b is None or a is not None and b is not None and all(abs(x - y) <= tol for x, y in zip(a, b))


def is_separator(run):
    return not any(c.isalnum() for c in run['text'])


def is_cjk(c):
    """A Chinese, Japanese or Korean character: Han with its repeat marks, kana, bopomofo, hangul and jamo, half-width kana."""
    return any(
        a <= ord(c) <= b
        for a, b in (
            (0x3005, 0x3007),
            (0x3040, 0x9FFF),
            (0x1100, 0x11FF),
            (0xAC00, 0xD7AF),
            (0xF900, 0xFAFF),
            (0xFF66, 0xFF9F),
            (0x20000, 0x10FFFF),
        )
    )


def is_letter(c):
    return c.isalpha() and not is_cjk(c)


def same_word(q, run):
    """True when run touches q, no space between them, at a letter: "wor" beside "d", not a digit or a Chinese, Japanese or Korean
    character. A mark joins them only when run's contrast is unclear ("]" beside a symbol): a pale "of" before a dark comma is a
    word below the limit. The letters' indexes in the page's text leave a gap at every space."""
    a, b = q['ids'], run['ids']
    c = q['text'][-1] if b[0] == a[-1] + 1 else q['text'][0] if b[-1] == a[0] - 1 else None
    return c is not None and (is_letter(c) or run['result'] == 'cant_tell' and not c.isalnum())


def is_stray(run, body):
    """One or two letters of a word whose other letters pass ('near', from same_word), by accident in another color or size:
    never a digit (note numbers) or a Chinese, Japanese or Korean character (a word of its own), not real small capitals
    ("NE" of "ONE": the neighbor has the same color and another limit) and not a drop capital (twice the body size)."""
    return (
        run['n'] <= 2
        and run['size'] < 2 * body
        and run['ids'][-1] - run['ids'][0] < run['n']
        and all(is_letter(c) for c in run['text'] if c.isalnum())
        and any(
            q['need'] == run['need'] or not (alike(q['ink'], run['ink']) and alike(q['background'], run['background']))
            for q in run.get('near') or []
        )
    )


def kind_of(run, body):
    """What kind of text a run is, from its place and size, never from the tags: a wrong tag cannot hide or rename it."""
    if run['source'] == 'scanned':
        return 'scanned'
    if run['y'] < 0.09 or run['y'] > 0.92:
        return 'running'
    if CAPTION.match(run['text']) and run['n'] < 14:
        return 'labels'
    if 'image' in run['over'] and run['varies'] > 2:
        return 'picture'
    if WEB.search(run['text']):
        return 'web'
    return 'headings' if run['bold'] or run['size'] >= 1.12 * body else 'other'


def entries(runs, result):
    """The runs with this result, one entry per text style: same source, kind and limit, and like colors; the lowest ratio
    first. Text that cannot be decided is one entry per kind, since its colors are not certain."""
    out, lowest = (
        [],
        lambda x: 99 if x['ratio'] is None else x['ratio'],
    )  # None: no clear ink to measure, always cant_tell
    for r in sorted((r for r in runs if r['result'] == result), key=lambda r: (lowest(r), r['page'])):
        tol = TOL_SCAN if r['source'] == 'scanned' else TOL
        e = next(
            (
                e
                for e in out
                if e['source'] == r['source']
                and e['kind'] == r['kind']
                and (
                    result == 'cant_tell'
                    or e['required'] == r['need']
                    and alike(e['ink'], r['ink'], tol)
                    and alike(e['background'], r['background'], tol)
                )
            ),
            None,
        )
        if not e:
            e = {
                'source': r['source'],
                'kind': r['kind'],
                'ratio': r['ratio'],
                'ratio_highest': r['ratio'],
                'required': r['need'],
                'ink': r['ink'],
                'background': r['background'],
                'letters': 0,
                'pages': set(),
                'example': None,
            }
            out.append(e)
        if r['ratio'] is not None:
            e['ratio_highest'] = r['ratio']
        e['letters'] += r['n']
        e['pages'].add(r['page'])
        said = sum(c.isalnum() for c in r.get('example') or '')
        if said and (e['example'] is None or min(said, 4) > e['_said']):
            e['example'] = {'page': r['page'], 'text': r['example'][:200]}
            e['_said'] = min(said, 4)
    for e in out:
        e['pages'] = sorted(e['pages'])
        e.pop('_said', None)
    return sorted(out, key=lambda e: (lowest(e), e['pages'][0]))


class Book:
    """Collects the pages lib/contrast_measure.py measured and turns them into the result. Keeps only the runs below the limit
    or undecided, each with the passing runs beside it when it is short (is_stray)."""

    def __init__(self, total):
        self.total, self.runs, self.sizes = total, [], collections.Counter()
        self.letters, self.words, self.same = collections.Counter(), collections.Counter(), []
        self.content, self.measured, self.printed_only = 0, 0, []  # printed_only: measured, but at least half pictures
        self.unmeasured = {'picture_only': [], 'mostly_picture': [], 'scanned': [], 'hidden_text': [], 'error': []}
        self.errors = {}

    def error(self, p, why):
        self.content += 1
        self.unmeasured['error'].append(p)
        self.errors[p] = why

    def add(self, p, page):
        n = collections.Counter(page['letters'])
        drawn = n['pass'] + n['fail'] + n['cant_tell']
        half = page['pictures'] >= PICTURE
        hidden = page['hidden'] + n['not_drawn']  # OCR text is stored as invisible text, or lies under the page picture
        self.letters.update(n)
        if n['same_colour']:
            self.same.append(p)
        if drawn or hidden or n['same_colour'] or page['pictures'] >= 0.3:
            self.content += 1
            if drawn and drawn >= hidden and not (half and drawn < PICTURE_LETTERS):
                self.measured += 1
                if half:
                    self.printed_only.append(p)
            elif drawn > hidden:
                self.unmeasured['mostly_picture'].append(p)
            elif page['pictures'] < 0.3:
                self.unmeasured['hidden_text'].append(p)
            else:
                self.unmeasured['scanned' if hidden else 'picture_only'].append(p)
        ok = [r for r in page['runs'] if r['result'] == 'pass']
        for r in page['runs']:
            self.sizes[round(r['size'], 1)] += r['n']
            if r['result'] == 'pass':
                continue
            r.update(source='drawn', page=p, y=(r['box'][1] + r['box'][3]) / 2 / max(page['height'], 1))
            if r['n'] <= 2:
                r['near'] = [{k: q[k] for k in ('need', 'ink', 'background')} for q in ok if same_word(q, r)]
            self.runs.append(r)
        for r in page['scanned']:
            self.words[r['result']] += 1
            if r['result'] != 'pass':
                r.update(source='scanned', page=p, y=0.5)
                self.runs.append(r)

    def result(self, tool, seconds):
        body = self.sizes.most_common(1)[0][0] if self.sizes else 0
        left, listed = {k: {'below_limit': 0, 'cant_tell': 0, 'pages': set()} for k in ('separators', 'strays')}, []
        strays = [r for r in self.runs if r['source'] == 'drawn' and not is_separator(r) and is_stray(r, body)]
        strays = {id(r) for r in strays} if len({r['page'] for r in strays}) <= STRAY_PAGES else set()
        for r in self.runs:
            out = left['separators'] if is_separator(r) else left['strays'] if id(r) in strays else None
            if out:
                out['below_limit' if r['result'] == 'fail' else 'cant_tell'] += r['n']
                out['pages'].add(r['page'])
            else:
                r['kind'] = kind_of(r, body)
                listed.append(r)
        for x in left.values():
            x['pages'] = sorted(x['pages'])
        n, w = self.letters, self.words
        res = {
            'schema': SCHEMA,
            'state': None,
            'tool': tool,
            'seconds': seconds,
            'letters': {
                'passes': n['pass'],
                'below_limit': n['fail'],
                'cant_tell': n['cant_tell'],
                'not_visible': {
                    'covered': n['not_drawn'],
                    'same_color': n['same_colour'],
                    'same_color_pages': self.same,
                },
            },
            'scanned_words': {'passes': w['pass'], 'below_limit': w['fail'], 'cant_tell': w['cant_tell']},
            'pages': {
                'total': self.total,
                'with_content': self.content,
                'measured': self.measured,
                'printed_only': self.printed_only,
                'not_measurable': self.unmeasured,
            },
            **({'errors': {str(k): v for k, v in self.errors.items()}} if self.errors else {}),
            'below_limit': entries(listed, 'fail'),
            'cant_tell': entries(listed, 'cant_tell'),
            'not_listed': left,
        }
        res['state'] = state(res)
        return res


# ---- reading a result


def of(rec):
    """A record.json's contrast result, or None (a run made before the check)."""
    v = (rec or {}).get('verify')
    c = v.get('contrast') if isinstance(v, dict) else None
    return c if isinstance(c, dict) and (c.get('not_run') or c.get('pages')) else None


def error_pages(con):
    return ((con.get('pages') or {}).get('not_measurable') or {}).get('error') or []


def mostly_measured(con):
    p = con['pages']
    return p['measured'] > 0 and p['measured'] >= COVERED * p['with_content']


def state(con):
    if con.get('not_run'):
        return 'not_run'
    if con['below_limit']:
        return 'below_limit'
    if con['cant_tell'] or error_pages(con):
        return 'cant_tell'
    return 'passes' if mostly_measured(con) else 'not_measurable'


def pages_of(es):
    return sorted({p for e in es for p in e['pages']})


def unclear_pages(con):
    """The pages where a person has something to decide: unclear text, or a page the check could not read (the Pages strip
    marks only these; the pages with text below the limit are listed in the section)."""
    return sorted(set(pages_of(con.get('cant_tell') or [])) | set(error_pages(con)))


# ---- words


def show_ratio(x):
    """Cut to two decimals, never rounded up: 2.996 against a limit of 3 reads "2.99"."""
    return f'{math.floor(x * 100 + 1e-6) / 100:.2f}'


HUES = (
    (15, 'red'),
    (40, 'orange'),
    (65, 'yellow'),
    (160, 'green'),
    (195, 'teal'),
    (255, 'blue'),
    (290, 'purple'),
    (345, 'pink'),
    (361, 'red'),
)


def color_name(c):
    """A plain name for a color: black, gray, white, red, orange, brown, yellow, green, teal, blue, purple or pink, with "light"
    or "dark"."""
    if c is None:
        return 'a color that could not be read'
    r, g, b = c
    hi, lo = max(c), min(c)
    d = hi - lo
    mid = (hi + lo) / 510
    if d <= 20:
        return (
            'white'
            if lo >= 243
            else 'black'
            if hi <= 45
            else 'dark gray'
            if mid < 0.36
            else 'light gray'
            if mid > 0.68
            else 'gray'
        )
    h = 60 * (((g - b) / d) % 6 if hi == r else (b - r) / d + 2 if hi == g else (r - g) / d + 4)
    name = next(n for top, n in HUES if h < top)
    if name in ('red', 'orange', 'yellow') and 12 <= h < 55 and mid < 0.85 and (hi < 180 or d / hi < 0.5):
        return ('light ' if mid > 0.5 else 'dark ' if mid < 0.2 else '') + 'brown'
    if name == 'red' and mid > 0.7:
        return 'light pink' if mid > 0.85 else 'pink'
    return ('light ' if mid > 0.65 else 'dark ' if mid < 0.27 else '') + name


def many(n, one, more=None):
    return f'{n:,} {one if n == 1 else more or one + "s"}'


def runs_in(pages):
    """[(first, last)] of the page ranges in a list of pages."""
    runs = []
    for p in sorted(set(pages)):
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    return [tuple(r) for r in runs]


def short_ranges(pages, ranges, n=10):
    """A page list outside the section: its first ten ranges, "and N more pages"."""
    runs = runs_in(pages)
    rest = sum(b - a + 1 for a, b in runs[n:])
    return ranges([p for a, b in runs[:n] for p in range(a, b + 1)]) + (
        f' and {many(rest, "more page")}' if rest else ''
    )


WHY = {
    'picture_only': ('is only a picture', 'are only pictures'),
    'mostly_picture': ('is mostly a picture', 'are mostly pictures'),
    'scanned': ('is scanned', 'are scanned'),
    'hidden_text': ('has mostly text that cannot be seen', 'have mostly text that cannot be seen'),
    'error': ('could not be read by the check', 'could not be read by the check'),
}


def unmeasured(con, ranges=None):
    """Why pages were not measured: "PDF 1 is only a picture" with the report's page_ranges, else "1 is only a picture"."""
    nm = con['pages']['not_measurable']
    return ', '.join(
        f'{short_ranges(ps, ranges, 3) if ranges else f"{len(ps):,}"} {WHY[k][len(ps) > 1]}'
        for k in WHY
        if (ps := nm.get(k))
    )


def printed_only(con, ranges=None, every=False):
    """The measured pages that are mostly pictures, or '': "PDF 1–5 are mostly pictures; only their printed text was measured"
    (without ranges "5 pages are …"). every: all of them, for the section, not the first three ranges."""
    ps = con['pages'].get('printed_only') or []
    one = len(ps) == 1
    return (
        ps
        and f'{many(len(ps), "page") if not ranges else ranges(ps) if every else short_ranges(ps, ranges, 3)} {WHY["mostly_picture"][not one]}; only {"its" if one else "their"} printed text was measured'
        or ''
    )


def not_measured(con):
    return con['pages']['with_content'] - con['pages']['measured']


def which(x):
    """What letters counted without an entry are: below the limit, unclear, or some of each."""
    return (
        'unclear'
        if not x.get('below_limit')
        else 'below the limit'
        if not x.get('cant_tell')
        else 'below the limit or unclear'
    )


def not_listed(con):
    """The letters counted without an entry: "300 separator marks below the limit", "1 stray letter that is unclear"."""
    bits = []
    for k, one in (('separators', 'separator mark'), ('strays', 'stray letter')):
        x = (con.get('not_listed') or {}).get(k) or {}
        n = x.get('below_limit', 0) + x.get('cant_tell', 0)
        if n:
            bits.append(f'{many(n, one)} {"with unclear contrast" if which(x) == "unclear" else which(x)}')
    return ' and '.join(bits)


def row(con, ranges):
    """(result, detail) of the row in "Automated Checks"."""
    st = state(con) if con else None
    if not con:
        return 'Not Checked', 'this version was made before the contrast check was added'
    if st == 'not_run':
        return 'CHECK', f'not checked: {con["not_run"]}'
    p, err, bits = con['pages'], error_pages(con), []
    if st == 'not_measurable':
        return 'Not Checked', (
            'there is no text to measure'
            if not p['with_content']
            else 'most of this book is scanned or pictures; black and gray scanned text is not measured'
        )
    if st == 'below_limit':
        bits.append(
            f'{many(len(con["below_limit"]), "text style")} below the limit on {many(len(pages_of(con["below_limit"])), "page")}'
        )
    elif st == 'cant_tell':
        bits.append('none below the limit')
    else:
        bits.append(f'none found on the {many(p["measured"], "page")} measured')
    if con['cant_tell']:
        bits.append(f'contrast is unclear on {many(len(pages_of(con["cant_tell"])), "page")}')
    if err:
        bits.append(f'{many(len(err), "page")} could not be read by the check')
    if st == 'passes' and not_measured(con):
        bits.append(f'{many(not_measured(con), "page")} not measured: {unmeasured(con, ranges)}')
    if st == 'passes' and printed_only(con):
        bits.append(printed_only(con, ranges))
    if st == 'passes' and not_listed(con):
        bits.append(f'{not_listed(con)}, not counted as text')
    if st == 'passes' and con['letters']['not_visible']['same_color']:
        bits.append(
            f'{many(con["letters"]["not_visible"]["same_color"], "letter")} with the same color as the background'
        )
    if not mostly_measured(con):
        bits.append(LOW)
    return ('OK' if st == 'passes' else 'CHECK'), ' · '.join(bits)


def log_line(con):
    """verify.py's line in the run's log."""
    r, det = row(con, lambda ps: f'{many(len(ps), "page")}')
    return f'text contrast: {r}: {det}' + (f' ({con["seconds"]} s)' if con.get('seconds') is not None else '')


def item_text(con):
    """The words of the one item under "Deferred" (lib/glance.py), for a row that needs a look."""
    st = state(con) if con else 'not_run'
    err = len(error_pages(con)) if con and st != 'not_run' else 0
    if st == 'below_limit':
        return f'Text below the contrast limit ({many(len(con["below_limit"]), "text style")})'
    if st == 'cant_tell':
        bad = f'{many(err, "page")} could not be checked'
        if not con['cant_tell']:
            return f'Text contrast: {bad}'
        return f'Text whose contrast could not be determined ({many(len(con["cant_tell"]), "text style")})' + (
            f'; {bad}' if err else ''
        )
    return 'Text contrast was not checked'


def has_section(con):
    """True when there is something to list: an entry, a page error, or letters counted without an entry."""
    return (
        bool(con)
        and not con.get('not_run')
        and bool(
            con['below_limit']
            or con['cant_tell']
            or error_pages(con)
            or not_listed(con)
            or con['letters']['not_visible']['same_color']
            or con['letters']['not_visible']['covered']
        )
    )


INTRO = (
    'Low-contrast text is hard to read for people with low vision. Each text style is listed once, with the lowest contrast first. '
    'WCAG 2.1 AA requires at least 4.5 to 1, or 3 to 1 for large text (18 pt, or 14 pt in bold). The pipeline does not change the colors '
    'of a published book, so this list is for information and does not affect "Ready to Ship?"'
)
SCAN_GAP = (
    'Black and gray scanned text, scanned text on gray or colored panels, scanned words of fewer than 3 letters '
    '(2 characters in Chinese, Japanese or Korean), and scanned words missing from the OCR text are not measured'
)


def section(con, ranges, line):
    """The lines of "Text Contrast" after its heading; line(text, key=, pages=, entry=) is lib/sections.py's, text's excerpts whole."""

    def eg(e):
        return f' For example "{e["example"]["text"]}".' if e.get('example') else ''

    def approx(e):
        return ' Measured on the page image, so the ratio is approximate.' if e['source'] == 'scanned' else ''

    L = [INTRO, '']
    if con['below_limit']:
        L += ['**Below the Limit**', '']
        L += [
            line(
                f'- {KINDS[e["kind"]]}, {color_name(e["ink"])} on {color_name(e["background"])}: {show_ratio(e["ratio"])} to 1, requires '
                f'{e["required"]:g} to 1{" (large text)" if e["required"] == 3 else ""}.{eg(e)} {ranges(e["pages"])}.{approx(e)}',
                key='contrast:below',
                pages=e['pages'],
            )
            for e in con['below_limit']
        ] + ['']
    if con['cant_tell']:
        L += ['**Contrast Is Unclear**', '']
        L += [
            line(
                f'- {KINDS[e["kind"]]}: '
                + (
                    'the measured contrast is too close to the limit, or the size and weight are not certain.'
                    if e['source'] == 'scanned'
                    else 'the background varies too much to give one answer.'
                )
                + f'{eg(e)} {ranges(e["pages"])}.',
                key='contrast:unclear',
                pages=e['pages'],
            )
            for e in con['cant_tell']
        ] + ['']
    nm, nl, inv = con['pages']['not_measurable'], con.get('not_listed') or {}, con['letters']['not_visible']
    N = []

    def on(ps):
        return ranges(ps)

    if nm['error']:
        N.append(
            line(
                f'- {many(len(nm["error"]), "page")} could not be read by the contrast check: {on(nm["error"])}.',
                key='contrast:error',
                pages=nm['error'],
            )
        )
    if not mostly_measured(con):
        N.append(
            line(
                f'- {LOW[0].upper() + LOW[1:]}: {con["pages"]["measured"]:,} of {many(con["pages"]["with_content"], "page")} with text or pictures.',
                entry=False,
            )
        )
    N.append(
        line(
            '- Text inside pictures and in form fields is not measured.'
            + ''.join(f' {on(nm[k])} {WHY[k][len(nm[k]) > 1]}.' for k in ('picture_only', 'mostly_picture') if nm[k])
            + (f' {printed_only(con, on, every=True)}.' if printed_only(con) else ''),
            entry=False,
        )
    )
    if nm['scanned']:
        N.append(line(f'- {SCAN_GAP} ({many(len(nm["scanned"]), "scanned page")}: {on(nm["scanned"])}).', entry=False))
    if nm['hidden_text']:
        N.append(line(f'- {on(nm["hidden_text"])} {WHY["hidden_text"][len(nm["hidden_text"]) > 1]}.', entry=False))
    for k, one, eg_ in (
        ('separators', 'separator mark', ', such as "|",'),
        ('strays', 'stray letter', ' beside text that passes'),
    ):
        x = nl.get(k) or {}
        n = x.get('below_limit', 0) + x.get('cant_tell', 0)
        if n:
            N.append(
                line(
                    f'- {many(n, one)}{eg_} {"is" if n == 1 else "are"} {which(x)} '
                    f'and {"is" if n == 1 else "are"} not listed above: {on(x["pages"])}.',
                    entry=False,
                )
            )
    if inv['same_color']:
        N.append(
            line(
                f'- {many(inv["same_color"], "letter")} {"has" if inv["same_color"] == 1 else "have"} the same color as {"its" if inv["same_color"] == 1 else "their"} '
                f'background and cannot be seen: {on(inv["same_color_pages"])}.',
                entry=False,
            )
        )
    if inv['covered']:
        N.append(
            line(
                f'- {many(inv["covered"], "letter")} {"is" if inv["covered"] == 1 else "are"} covered, cut off or fully transparent and cannot be seen.',
                entry=False,
            )
        )
    return L + ['**Not Measured**', ''] + N + ['']


def evidence(rec):
    """What the automated check says about a version, for the evaluation page: {'state', 'label', 'text', 'pages', 'section'}.
    'label' is one of LABELS; 'section' the anchor of "Text Contrast" in its report, '' without one. Never a suggestion."""
    con = of(rec)
    st = state(con) if con else 'no_result'
    ps, label = [], 'Not Checked'
    if st == 'no_result':
        text = 'This version was made before the contrast check was added.'
    elif st == 'not_run':
        text = (
            'The contrast check was turned off for this version.'
            if con.get('off')
            else 'The contrast check did not finish for this version.'
        )
    elif st == 'not_measurable':
        text = (
            'This book has no text to measure.'
            if not con['pages']['with_content']
            else 'Most of this book is scanned or pictures, so its contrast was not measured.'
        )
    else:
        err, unclear = error_pages(con), pages_of(con['cant_tell'])
        label = 'Passed' if st == 'passes' else 'Requires a Person'
        low = not mostly_measured(con)
        if st == 'below_limit':
            ps = pages_of(con['below_limit'])
            text = f'The automated check found text below the contrast limit on {many(len(ps), "page")}.'
            if unclear:
                text += f' It could not decide on {many(len(unclear), "page")}.'
        elif st == 'cant_tell':
            ps = unclear_pages(con)
            text = 'The automated check found no text below the limit' + (
                f', but could not decide on {many(len(unclear), "page")}.' if unclear else '.'
            )
        else:
            text = f'The automated check found no low-contrast text on the {many(con["pages"]["measured"], "page")} it measured.'
            text += (
                f' {many(not_measured(con), "page")} {"was" if not_measured(con) == 1 else "were"} not measured: {unmeasured(con)}.'
                if not_measured(con)
                else ''
            )
            if printed_only(con):
                text += f' {printed_only(con)}.'
            if not_listed(con):
                text += f' It also found {not_listed(con)}, not counted as text.'
            text += ' Text inside pictures and in form fields was not measured.'
        if err:
            text += f' {many(len(err), "page")} could not be read by the check.'
        if low:
            text += f' {LOW[0].upper() + LOW[1:]}.'
    sec = next(
        (
            s.get('anchor') or ''
            for s in (rec or {}).get('sections') or []
            if isinstance(s, dict) and s.get('key') == SECTION_KEY
        ),
        '',
    )
    return {'state': st, 'label': label, 'text': text, 'pages': ps, 'section': sec}
