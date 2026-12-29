"""sideways.py: scanned pages that are printed sideways and were read as if upright, so that their hidden text is single letters and digits in
no order, or that have little or no text at all (#227, checklist 3.1 and 5.9). Local, no model. It finds and reports: the old text stays, since two
local readings of such a table can agree on a wrong number (handoff 227-deferrals/12).

    garbled(text)        -> the page's hidden text is mostly one- and two-letter pieces: worth a look
    direction(scores)    -> the way the page is printed (0, 90, 180, 270: how far to turn it counterclockwise), or None when unclear
    find(texts, pages, read, ink) -> {'pages': {page: {'direction', 'known_words', 'little_text'}}, 'unclear': […], 'not_looked_at': […], 'seconds'}
    kinds(part)          -> {page: what one part of the intake record found}: the one reader of what find() recorded
    unreadable(intake, text) -> {page: 'sideways', 'upside_down' or 'pieces'}: the pages whose text can't stand in for their picture
"""

import collections, re, time

LETTERS = re.compile(r'[A-Za-z\u00c0-\u024f\u1e00-\u1eff]+')  # Latin letters only: Korean words are short by nature
PIECES, SHORT = 40, 0.6  # at least 40 pieces, more than 60% of them one or two letters long
KNOWN, TIMES = 10, 3  # a clear direction: at least 10 different words of the book, and 3 times the next direction's
LEANS = (
    2  # no clear direction, but a sideways reading finds this many times the upright one's words: listed for a person
)
READS, HOLDS = (
    10,
    20,
)  # the old text holds this many different words of the book: it still reads (an upright page is then not
#   reported) · it reads well (not looked at: 1 of 486 sideways pages had 20, 441 of 443 under 10)
WORD, CONF = 3, 20  # a word counts from 3 letters and Tesseract confidence 20 on
PAGES_MAX = 60  # looked at per book; the rest are listed, never left out in silence
INK, LITTLE_MAX = (
    0.005,
    100,
)  # a page with fewer than HOLDS words of the book, and at least 0.5% ink, is looked at too. Its own limit: 65 scanned
#   books had 842 such pages, 84 at most in one book, 56 of them sideways
DPI = 200
NUMBER, NUMBERS = (
    re.compile(r'[\d.,%$()-]+|NA|[AD]'),
    0.7,
)  # a page whose text is mostly numbers (a table): its only letters are marks such as "NA", so it counts as in pieces, yet its
#   text reads row by row. The 4 found were 75-93% numbers and marks; the other pages in pieces 62% at most. Its direction isn't checked
TABLE_PIECES = 150  # and it has at least this many pieces: those 4 had 235 to 850, a page of charts 70, mostly the numbers along their axes


def garbled(text):
    t = LETTERS.findall(text or '')
    return len(t) >= PIECES and sum(len(x) <= 2 for x in t) > SHORT * len(t)


def vocabulary(texts):
    """The words of the book's other pages that occur more than once, lowercase."""
    n = collections.Counter(w.lower() for t in texts for w in LETTERS.findall(t or '') if len(w) >= WORD)
    return {w for w, k in n.items() if k > 1}


def words_of(text, vocab):
    return {w.lower() for w in LETTERS.findall(text or '') if len(w) >= WORD and w.lower() in vocab}


def direction(scores):
    """scores: {angle: different known words read that way}. A repeated misreading counts once. A tie or a thin lead is None."""
    r = sorted(((n, a) for a, n in scores.items()), reverse=True)
    return r[0][1] if r and r[0][0] >= KNOWN and (len(r) < 2 or r[0][0] >= TIMES * max(1, r[1][0])) else None


def known_words(tsv, vocab):
    """Different words of the book among the confident words of a Tesseract TSV."""
    out = set()
    for x in (tsv or '').splitlines()[1:]:
        x = x.split('\t')
        if len(x) == 12 and x[11].strip() and float(x[10]) > CONF:
            out |= words_of(x[11], vocab)
    return len(out)


def other_script(text):
    return sum(c.isalpha() for c in LETTERS.sub('', text or '')) >= PIECES


def find(texts, pages, read, ink=None):
    """texts: {page: its hidden text}; pages: the scanned pages, with or without text; read(page) -> {angle: Tesseract TSV of the page
    turned by angle, in a layout mode that never turns it}; ink(page) -> the dark share of the page, asked only for a page with little text (None: such
    pages are not looked at). A page with little text is reported only when it is clearly turned (`little_text`), or when there are too many to look
    at (`little_text_not_looked_at`). None when there is nothing to say, so a book without such pages is recorded as before."""
    t0 = time.time()
    garbage = {p for p in pages if garbled(texts.get(p))}
    if not garbage and ink is None:
        return None
    vocab = vocabulary(t for p, t in texts.items() if p not in garbage)
    old = {p: len(words_of(texts.get(p), vocab)) for p in pages}
    first = lambda ps: sorted(ps, key=lambda p: (old[p], p))
    few = [p for p in pages if old[p] < HOLDS]
    bad = first(p for p in few if p in garbage)
    out, unclear, upright = {}, [], []
    little = (
        first(p for p in few if p not in garbage and not other_script(texts.get(p)) and ink(p) >= INK)
        if ink and len(vocab) >= KNOWN
        else []
    )
    for p in sorted(bad[:PAGES_MAX]):
        s = {a: known_words(t, vocab) for a, t in read(p).items()}
        d = direction(s)
        if d:
            out[str(p)] = {'direction': d, 'known_words': s[d]}
        elif old[p] < READS or d is None and max(s.get(90, 0), s.get(270, 0)) >= max(KNOWN, LEANS * s.get(0, 0)):
            (unclear if d is None else upright).append(p)
    for p in sorted(little[:LITTLE_MAX]):
        s = {a: known_words(t, vocab) for a, t in read(p).items()}
        d = direction(s)
        if d:
            out[str(p)] = {'direction': d, 'known_words': s[d], 'little_text': True}
    over = sorted(little[LITTLE_MAX:])
    if not bad and not out and not over:
        return None
    return {
        'pages': out,
        'unclear': unclear,
        'upright': upright,
        'not_looked_at': sorted(bad[PAGES_MAX:]),
        **({'little_text_not_looked_at': over} if over else {}),
        'seconds': round(time.time() - t0, 1),
    }


def kinds(part):
    """{page: 'not_looked_at', 'little_text_not_looked_at', 'unclear', 'upright' (in pieces, with a clear upright direction), 'sideways' or 'upside_down'} from one part of
    the intake record (ocr_layer_test: the PDF's own text; ocr: intake's)."""
    s = (part or {}).get('sideways') or {}
    out = {}
    for k in ('not_looked_at', 'little_text_not_looked_at', 'unclear', 'upright'):
        out.update({int(p): k for p in s.get(k) or []})
    return {
        **out,
        **{
            int(p): 'upside_down' if (v or {}).get('direction') == 180 else 'sideways'
            for p, v in (s.get('pages') or {}).items()
        },
    }


def number_table(text):
    """The page's text is a table of numbers, whose pieces are its cells."""
    t = (text or '').split()
    return len(t) >= TABLE_PIECES and sum(bool(NUMBER.fullmatch(x)) for x in t) >= NUMBERS * len(t)


def unreadable(intake, text):
    """The pages whose picture must not be hidden as if their text said the same: turned ones, and ones in pieces. text(page) -> the page's text, asked only for a page in
    pieces, to leave out a page whose text is mostly numbers. A page OCR read again counts by the check of its new text. Pages nobody looked at for having little text are not
    known to be unreadable."""
    old, new = (intake or {}).get('ocr_layer_test') or {}, (intake or {}).get('ocr') or {}
    again = {int(p) for p in new.get('pages_with_ocr_text') or []} if new.get('sideways_checked') else set()
    found = {**{p: k for p, k in kinds(old).items() if p not in again}, **kinds(new)}
    out = {
        p: k if k in ('sideways', 'upside_down') else 'pieces'
        for p, k in found.items()
        if k != 'little_text_not_looked_at'
    }
    return {p: k for p, k in sorted(out.items()) if k != 'pieces' or not number_table(text(p))}


def ink_of(page):
    """The dark share of a pypdfium2 page, from a small image of it."""
    h = page.render(scale=0.25).to_pil().convert('L').histogram()
    return sum(h[:160]) / max(sum(h), 1)


def say(found, new=False):
    """[(what, why, pages)] for the report, in plain words. new: the text is intake's own OCR, not the PDF's."""
    if not found:
        return []
    name, text = ('New OCR text', 'the new OCR text') if new else ('OCR layer', 'the existing OCR text')
    rest = sorted(found['unclear'] + found['upright'] + found['not_looked_at'])
    out = []
    little = sorted(int(p) for p, v in found['pages'].items() if v.get('little_text'))
    turned = sorted(int(p) for p, v in found['pages'].items() if not v.get('little_text'))
    if turned:
        out.append(
            (
                f'{name}: pages printed sideways',
                f'{text} of these pages was read as if they were upright: it is single letters and digits in no order, and a screen reader '
                'speaks it that way. The printed page is fine. The text was left as it is: these pages require a person to type or check the text, or to describe the page',
                turned,
            )
        )
    if rest:
        out.append(
            (
                f'{name}: text in pieces',
                f'{text} of these pages is mostly single letters and digits. They may hold a table, a chart or a formula, or be printed in more than one direction. '
                'Compare them with the printed page',
                rest,
            )
        )
    if little:
        out.append(
            (
                f'{name}: sideways pages with little text',
                'these pages are printed sideways, with little or no usable text for a screen reader to speak. The printed page is fine, and nothing was '
                'changed: these pages require a person to type or check the text, or to describe the page',
                little,
            )
        )
    if found.get('little_text_not_looked_at'):
        out.append(
            (
                f'{name}: direction not checked',
                f'the direction of the print was not checked on these pages with little text: this PDF has more than {LITTLE_MAX} of them. '
                'Some may be printed sideways',
                found['little_text_not_looked_at'],
            )
        )
    return out
