"""lib/ocrfix.py: a person's correction of a page's OCR text (#210), the parts the review page and apply.py share.

    flow(chars)           the page's tagged text in the order it is drawn (pdfplumber chars, lib/plumb_fix's mcid and tag),
                          one line per printed line: the text the review page's editor starts from, in the order apply.py
                          meets the OCR words (pdfplumber's extract_text sorts by position, so two columns on one line merge)
    finished(chars)       the same of a finished PDF's page, spoken text included (#224: the text the editor starts from there)
    closed(text, source)  finished()'s text of a page of text down the page, without the spaces a correction left in a line (268r F4)
    flow_words(chars)     flow()'s words as lists of characters (#224: a word several operators draw is one word)
    plan(old, new)        each OCR word's share of the corrected words: [[new word, …] per old word], every new word once, in order
    plan_change(old, base, new)  the same from what the person changed (base → new) only; None when a change can't be placed
    parts(old, new)       the same shares, each with the words the person added after its word ([(share, added)], #215)
    parts_change(old, base, new) plan_change() with each share's added words named ([(share, added)] or None)
    from_start(old, start, new)  parts() of a correction whose box started from the finished PDF's text, the AI's readings in it, and
                          which of the page's words are the person's (#224)
    moved(start, text, now)      a saved correction carried onto the finished PDF's text as it is now: the AI's words follow it, the person's stay (#224)
    withdrawn(old, start, text, readings)  a saved correction without the AI readings that are gone, compared place by place (#224)
    readings_now(…), forms_now(items)      what the AI's readings of now make of a page's OCR words, for withdrawn() (268r)
    align(old, start)     which OCR words each word of the finished PDF's text came from, and whether that is certain (#224)
    texts(c)              a saved correction's texts: {text, base}, and start when it has one
    stale(old, base)      True when the page's OCR words are not the ones the correction was typed against
    sha(text)             the corrected text's fingerprint, white space folded: what Ready to Ship compares with the apply log

A correction keeps two texts beside its own: `base`, the page's OCR text as intake left it, and `start`, the text the box
showed when it opened, where a finished PDF had one (#224, review/ocr.py). apply.py writes each OCR word's share into the OCR
text, whichever program made it (op_ocr_corrections, #215, #224), and gives an operator an /ActualText span only where its
letters can't be followed; the page image never changes. The language finder pairs the words the same way (lib/langcands.corrected_words).
"""

import bisect, collections, difflib, functools, hashlib, itertools, re, unicodedata
from collections.abc import Collection
from typing import Any, NamedTuple

from lib import lineendfont, scripts

STALE_MIN = 0.6  # the OCR words and the text the correction started from must match at least this well


def words(s):
    return str(s or '').split()


def sha(text):
    return hashlib.sha256(' '.join(words(text)).encode('utf-8')).hexdigest()


def flow(chars):
    """The text of the tagged, non-artifact characters (an MCID, not an Artifact: the ones apply.py's OCR words come from),
    in drawing order. A new line starts where the next character is not on the same line (it moves across the line more
    than half its size, or back against the reading direction); a space goes where a gap of more than a sixth of the size
    separates two characters, or where the PDF draws one. Vertical text (each character below the one before) reads down
    its columns the same way."""
    cs = [c for c in chars if c.get('mcid') is not None and c.get('tag') != 'Artifact' and c.get('text')]
    if not cs:
        return ''
    steps = [(abs(b['x0'] - a['x0']), abs(b['top'] - a['top'])) for a, b in zip(cs, cs[1:])]
    vertical = len(steps) > 3 and sum(1 for dx, dy in steps if dy > dx) > 0.6 * len(steps)
    lines, cur, prev = [], '', None
    for c in cs:
        t = c['text']
        s = c.get('size') or 10
        if prev is not None:
            ps = max(s, prev.get('size') or s)
            if vertical:
                new_line = abs(c['x0'] - prev['x0']) > 0.5 * ps or c['top'] < prev['top'] - 0.5 * ps
            else:
                new_line = abs(c['top'] - prev['top']) > 0.5 * ps or c['x0'] < prev['x0'] - 0.5 * ps
            if new_line:
                lines.append(cur)
                cur = ''
            elif not t.isspace() and not cur.endswith(' '):
                gap = c['top'] - prev['bottom'] if vertical else c['x0'] - prev['x1']
                if gap > s / 6:
                    cur += ' '
        cur += ' ' if t.isspace() else t
        prev = c
    lines.append(cur)
    return '\n'.join(' '.join(l.split()) for l in lines if l.strip())


def finished(chars):
    """flow() of a page as a reader gets it (#224): each stretch of spoken text (lib/plumb_fix's `spoken`) in place of the characters under
    it. A line-end hyphen spoken as a soft hyphen stays the hyphen the page prints: the box holds the words as printed. So does one drawn in the
    hidden soft-hyphen font, when lib/lineendfont.mark_printed says which hyphen it is (only in a file that verify.py proved)."""
    out, now = [], None
    for c in chars:
        sp = c.get('spoken')
        if c.get(lineendfont.PRINTED):
            out.append({**c, 'text': c[lineendfont.PRINTED]})
            now = None
        elif not sp or sp[1] == '\xad':
            out.append(c)
            now = None
        elif sp == now:
            out[-1] = {**out[-1], 'x1': c['x1'], 'bottom': c['bottom']}
        else:
            out.append({**c, 'text': sp[1]})
            now = sp
    return flow(out)


_HAN = '[\u2e80-\u312f\u3190-\u9fff\uf900-\ufaff]'  # Chinese and Japanese letters: Korean parts its words with spaces
_PARTED = re.compile(f'(?<={_HAN}) (?={_HAN})')


def down(chars: list[dict[str, Any]]) -> bool:
    """True when a page's text runs down its columns, as flow() tells it."""
    tagged = [
        char for char in chars if char.get('mcid') is not None and char.get('tag') != 'Artifact' and char.get('text')
    ]
    steps = [
        (abs(after['x0'] - before['x0']), abs(after['top'] - before['top']))
        for before, after in zip(tagged, tagged[1:])
    ]
    return len(steps) > 3 and sum(1 for across, along in steps if along > across) > 0.6 * len(steps)


def parted(text: str) -> bool:
    """A space stands between two Chinese or Japanese letters."""
    return bool(_PARTED.search(text))


def closed(text: str, source: str) -> str:
    """268r F4: a page's finished() text without the spaces between two Chinese or Japanese letters of a line down the page that the page's own
    OCR text (source: its flow()) doesn't have there: only a longer word written into the line leaves them. A space the OCR has stays: it is
    a gap on the page, and the words on its two sides are two."""
    if not parted(text):
        return text
    letters, own = ''.join(text.split()), ''.join(source.split())
    word_ends = list(itertools.accumulate(map(len, source.split())))
    blocks = difflib.SequenceMatcher(None, letters, own, autojunk=False).get_matching_blocks()
    matched = [
        (block.a + k, block.b + k) for block in blocks for k in range(block.size)
    ]  # (a letter of the text, the same one in the source)
    places = [place_ for place_, _own in matched]
    out, last = [], 0
    for space in _PARTED.finditer(text):
        before = space.start() - sum(map(str.isspace, text[: space.start()]))
        k = bisect.bisect_left(places, before)  # the letters matched on its two sides
        low = matched[k - 1][1] if k else -1
        high = matched[k][1] if k < len(matched) else len(own)
        stays = any(low < end <= high for end in word_ends)
        out += [text[last : space.start()], ' ' if stays else '']
        last = space.end()
    return ''.join(out) + text[last:]


def letter_by_letter(own: list[str], typed: list[str], drawn: str) -> bool:
    """A word that the OCR set as single letters ("T h e"), and that was typed the same way. drawn: its own text, which has no space in it."""
    if len(own) < 3 or re.search(r'\s', drawn.strip()):
        return False
    return all(len(letter) == 1 and letter.isalpha() and not scripts.CJK.search(letter) for letter in own + typed)


def place(c):
    return c['text'], round(c['x0'], 1), round(c['top'], 1)


def hidden_numbers(chars):
    """A page's hidden page numbers, as lists of their characters: the artifacts that are a number alone on its line."""
    from .runheads import value  # 'xiv' is a number, 'Mill' and 'did' aren't

    ws = flow_words([{**c, 'tag': None, 'mcid': 0} for c in chars if c.get('tag') == 'Artifact'])
    mid = lambda w: (w[0]['top'] + w[0]['bottom']) / 2
    return [
        w
        for w in ws
        if value(''.join(c['text'] for c in w))
        and not any(v is not w and v[0]['top'] < mid(w) < v[0]['bottom'] for v in ws)
    ]


def flow_words(chars):
    """flow()'s words, by the same rules, as lists of their characters: what apply.py follows to the operators that draw them."""
    cs = [c for c in chars if c.get('mcid') is not None and c.get('tag') != 'Artifact' and c.get('text')]
    steps = [(abs(b['x0'] - a['x0']), abs(b['top'] - a['top'])) for a, b in zip(cs, cs[1:])]
    vertical = len(steps) > 3 and sum(1 for dx, dy in steps if dy > dx) > 0.6 * len(steps)
    out, cur, prev = [], [], None
    for c in cs:
        t = c['text']
        s = c.get('size') or 10
        cut = t.isspace()
        if prev is not None and not cut:
            ps = max(s, prev.get('size') or s)
            if vertical:
                new_line = abs(c['x0'] - prev['x0']) > 0.5 * ps or c['top'] < prev['top'] - 0.5 * ps
            else:
                new_line = abs(c['top'] - prev['top']) > 0.5 * ps or c['x0'] < prev['x0'] - 0.5 * ps
            cut = new_line or (c['top'] - prev['bottom'] if vertical else c['x0'] - prev['x1']) > s / 6
        if cut and cur:
            out.append(cur)
            cur = []
        if not t.isspace():
            cur.append(c)
        prev = c
    if cur:
        out.append(cur)
    return out


def plan(old, new):
    """Each old word's share of the new words, in order: words the two texts have in common stay with their own word; a
    run of old words replaced by a run of new ones shares them out in order, as evenly as the counts allow (the first
    old words first); words the person added go with the word before them (at the start, with the first word); an old
    word the person took out gets none. Every new word is given to exactly one old word."""
    return [share for share, _added in parts(old, new)]


def _codes(a, b):
    """SequenceMatcher's steps from a to b, what the two begin and end with set apart first (#224: a word changed beside its double, "a a" to
    "a o", was taken for one added and one taken out)."""
    n = min(len(a), len(b))
    i = next((k for k in range(n) if a[k] != b[k]), n)
    j = next((k for k in range(n - i) if a[-1 - k] != b[-1 - k]), n - i)
    mid = [
        (t, i1 + i, i2 + i, j1 + i, j2 + i)
        for t, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, a[i : len(a) - j], b[i : len(b) - j], autojunk=False
        ).get_opcodes()
    ]
    return (
        ([('equal', 0, i, 0, i)] if i else [])
        + mid
        + ([('equal', len(a) - j, len(a), len(b) - j, len(b))] if j else [])
    )


def parts(old, new):
    """plan(), with each share's added words named: [(share, added)] per old word, added being the words at the end of
    its share that the person added after it (words the OCR missed between it and the next word: #215 places them in the
    gap the OCR left there, lib/ocrgap). Words added before the first word, and the extra words of a replaced run, are
    not counted as added: they have no word before them, or belong to the words they replace."""
    out = [[] for _ in old]
    add = [[] for _ in old]
    if not old:
        return []
    front = []
    for tag, i1, i2, j1, j2 in _codes(old, new):
        if tag == 'equal':
            for k in range(i2 - i1):
                out[i1 + k].append(new[j1 + k])
                add[i1 + k] = []
        elif i1 == i2:  # added: after the word before
            if i1 == 0:
                front.extend(new[j1:j2])
            else:
                out[i1 - 1].extend(new[j1:j2])
                add[i1 - 1].extend(new[j1:j2])
        else:  # replaced or taken out
            n, m = i2 - i1, j2 - j1
            for k in range(n):
                out[i1 + k].extend(new[j1 + -(-k * m // n) : j1 + -(-(k + 1) * m // n)])
                add[i1 + k] = []
    out[0][:0] = front
    return list(zip(out, add))


def _map_base_to_old(base, old):
    """Map base word indices to old OCR word indices as an in-order subsequence (review 12 F13).
    First tries an exact 1-to-1 subsequence (every OCR word matches a base word in order; any other base word is an
    artifact). If that fails, allows one base word to span several consecutive OCR words glued together without space
    (e.g. CJK "德首經" from ['德', '首', '經']): those OCR words are consumed in order while leaving the base word
    unmapped so leaving it untouched keeps them and changing it defers. None when old cannot be matched in order."""
    to_old, j = {}, 0
    for i, bw in enumerate(base):
        if j < len(old) and bw == old[j]:
            to_old[i] = j
            j += 1
    if j == len(old):
        return to_old
    to_old, j = {}, 0
    for i, bw in enumerate(base):
        if j < len(old) and bw == old[j]:
            to_old[i] = j
            j += 1
        elif j < len(old) and bw.startswith(old[j]):
            acc, k = '', j
            while k < len(old) and len(acc) < len(bw):
                acc += old[k]
                k += 1
            if acc == bw and k - j >= 2:
                j = k
    return to_old if j == len(old) else None


def parts_change(old, base, new):
    """plan_change(), with each share's added words named: [(share, added)] per old word (as parts()), or None when
    old is not an in-order subsequence of base or a change falls on base words with no OCR words under them."""
    if not base:
        return parts(old, new)
    to_old = _map_base_to_old(base, old)
    if to_old is None:
        return None
    out = [[w] for w in old]
    add = [[] for _ in old]
    for tag, i1, i2, j1, j2 in _codes(base, new):
        if tag == 'equal':
            continue
        if i1 == i2:  # added: after the OCR word before, else before the one after
            if i1 and (i1 - 1) in to_old:
                k = to_old[i1 - 1]
                out[k].extend(new[j1:j2])
                add[k].extend(new[j1:j2])
            elif i1 < len(base) and i1 in to_old:
                out[to_old[i1]][:0] = new[j1:j2]
            else:
                return None
            continue
        ks = [to_old[i] for i in range(i1, i2) if i in to_old]
        if not ks:
            if j1 == j2:
                continue  # taken out, and never an OCR word: nothing to take out
            return None
        if len(ks) != i2 - i1 or ks != list(range(ks[0], ks[0] + len(ks))):
            return None
        for k, (share, ad) in zip(ks, parts(old[ks[0] : ks[-1] + 1], new[j1:j2])):
            out[k] = share
            add[k] = ad
    return list(zip(out, add))


def plan_change(old, base, new):
    """Each OCR word's share of the person's text, from what the person changed (#215, found on Sample T27): the review
    page's editor starts from base, the page's tagged text in the PDF intake made, while apply.py meets the page after
    its first steps (a page number or running head made an artifact is no OCR word there). So the person's change is
    the difference between base and new, and only that is carried onto the OCR words: base words are mapped to old in
    order as a subsequence (review 12 F13), each changed run of base words gives its OCR words their share of the new
    words (as plan), a word the person added goes with the OCR word before it (at the start, the one after), and a base
    word with no OCR word under it that the person left alone, or took out, changes nothing. Every other OCR word keeps
    itself. None when old is not an in-order subsequence of base, or when a change falls on base words that have no OCR
    words, in order, under them (an artifact the person retyped, one editor word that is several OCR words): the change
    can't be placed, so none of the page's is. With no base (a record without one), plan(old, new)."""
    p = parts_change(old, base, new)
    return None if p is None else [share for share, _added in p]


SURE = 0.5  # a start word's match is certain when every other way to match it scores at least this much lower (one word written alike scores 2)
NEAR = 40  # how far off the diagonal two words may stand, beyond what the two texts differ in length
_LETTERS = str.maketrans('01568|', 'olsgbl')  # figures an OCR writes for letters
_EAST = re.compile('[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]')


@functools.lru_cache(maxsize=100000)
def _fold(w):
    """A word as the OCR and the AI are likely to agree on it: no accents, no marks around or in it, small letters."""
    t = ''.join(c for c in unicodedata.normalize('NFD', w) if c.isalnum()).lower().translate(_LETTERS)
    return t or w


@functools.lru_cache(maxsize=400000)
def _alike(a, b):
    """0 to 1: how much an OCR word and a start word are written alike."""
    if a == b:
        return 1.0
    a, b = _fold(a), _fold(b)
    return 0.95 if a == b else 0.9 * difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def _several(ws, w):
    """The same for several words on one side that are one word on the other (the AI joined them, or split one): 0 when a part of them is as like."""
    k = len(ws)
    r = _alike(''.join(ws), w)
    return (
        r
        if r >= 0.7 and all(r > _alike(''.join(ws[a:b]), w) for a in range(k) for b in range(a + 1, k + 1) if b - a < k)
        else 0
    )


def align(old, start):
    """#224: which of the page's OCR words each word of the finished PDF's text came from, in order. The finished PDF can lack words the OCR
    has (a page number hidden from screen readers), and the AI respells, joins and splits words, so position alone can't tell: the pairing
    in which the words are most alike wins. -> [(the start words, the OCR words, certain)], every start word once; no OCR words: the page
    has none for it. Not certain: another pairing of that word is about as good, such as two OCR words beside one the AI rewrote."""
    at = _once(_pairs(start))
    fix = [
        (i, at[w]) for w, i in _once(_pairs(old)).items() if w in at
    ]  # two words in a row that both texts have once: certain by themselves
    tails, back = [], {}  # the longest run of them that is in the same order in both
    for n, (i, j) in enumerate(fix):
        k = bisect.bisect_left([fix[t][1] for t in tails], j)
        back[n] = tails[k - 1] if k else None
        tails[k : k + 1] = [n]
    n, keep = tails[-1] if tails else None, set()
    while n is not None:
        i, j = fix[n]
        keep |= {(i, j), (i + 1, j + 1)}
        n = back[n]
    out, i0, j0 = [], 0, 0
    for i, j in sorted(keep) + [(len(old), len(start))]:
        if i < i0 or j < j0:
            continue  # two runs that share a word
        out += [([j0 + y for y in ys], [i0 + x for x in xs], sure) for ys, xs, sure in _between(old[i0:i], start[j0:j])]
        if i < len(old):
            out.append(([j], [i], True))
        i0, j0 = i + 1, j + 1
    return out


def _pairs(ws):
    return list(zip(ws, ws[1:]))


def _once(xs):
    n = collections.Counter(xs)
    return {x: i for i, x in enumerate(xs) if n[x] == 1}


def _between(old, start):
    """align() for one stretch: the best pairing by its score, and for each start word how much the best other one falls short."""
    n, m = len(old), len(start)
    if not m:
        return []
    if not n:
        return [([j], [], True) for j in range(m)]
    wide = abs(n - m) + NEAR
    low = float('-inf')
    near = lambda i, j: abs(i * m - j * n) <= wide * max(n, m)

    def moves(i, j):
        """The pairings that begin at old word i and start word j: (OCR words, start words, score)."""
        r = _alike(old[i], start[j])
        yield 1, 1, 2 * r if r >= 0.5 else 0.6
        for k in (2, 3, 4):
            if i + k <= n and (r := _several(old[i : i + k], start[j])):
                yield k, 1, 2 * r + 0.8 * (k - 1)
            if j + k > m:
                continue
            if r := _several(start[j : j + k], old[i]):
                yield 1, k, 2 * r + 0.8 * (k - 1)
            elif n < m and _EAST.search(
                old[i]
            ):  # Chinese, Japanese, Korean: one OCR word the AI rewrote as several, little like it
                r = max(_alike(w, old[i]) for w in (*start[j : j + k], ''.join(start[j : j + k])))
                if r < 0.8:
                    yield 1, k, (2 * r if r >= 0.5 else 0.6) + 0.55 * (k - 1)

    F = [[low] * (m + 1) for _ in range(n + 1)]
    B = [[low] * (m + 1) for _ in range(n + 1)]
    F[0][0] = B[n][m] = 0
    mv = {}
    for i in range(n + 1):
        for j in range(m + 1):
            f = F[i][j]
            if f == low or not near(i, j):
                continue
            if i < n:
                F[i + 1][j] = max(F[i + 1][j], f)
            if j < m:
                F[i][j + 1] = max(F[i][j + 1], f)
            if i < n and j < m:
                mv[i, j] = list(moves(i, j))
                for x, y, s in mv[i, j]:
                    F[i + x][j + y] = max(F[i + x][j + y], f + s)
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            if i < n:
                B[i][j] = max(B[i][j], B[i + 1][j])
            if j < m:
                B[i][j] = max(B[i][j], B[i][j + 1])
            for x, y, s in mv.get((i, j), ()):
                B[i][j] = max(B[i][j], s + B[i + x][j + y])
    best = [
        collections.defaultdict(lambda: low) for _ in range(m)
    ]  # per start word: {its OCR words: the best score with them}
    for (i, j), ms in mv.items():
        for x, y, s in ms:
            v = F[i][j] + s + B[i + x][j + y]
            for q in range(j, j + y):
                k = (i, x)
                best[q][k] = max(best[q][k], v)
    for i in range(n + 1):
        for j in range(m):
            best[j][None] = max(best[j][None], F[i][j] + B[i][j + 1])  # with no OCR word
    top, out, i, j, eps = B[0][0], [], 0, 0, 1e-9

    def sure(js, k):
        return all(v <= top - SURE for q in js for k_, v in best[q].items() if k_ != k)

    while j < m:
        go = next(((x, y) for x, y, s in mv.get((i, j), ()) if s + B[i + x][j + y] >= B[i][j] - eps), None)
        if go:
            x, y = go
            js = list(range(j, j + y))
            out.append((js, list(range(i, i + x)), sure(js, (i, x))))
            i += x
            j += y
        elif i < n and B[i + 1][j] >= B[i][j] - eps:
            i += 1
        else:
            out.append(([j], [], sure([j], None)))
            j += 1
    return out


def from_start(old, start, new, why=None):
    """#224: the shares of a correction whose box started from the finished PDF's text (start: the OCR's words with the AI's readings in
    them). -> (parts()' list, {the old words that are the person's}), or None as parts_change. Only what differs between start and new is
    the person's; each such word is carried onto the OCR words it came from (align), whatever the AI had made of them, so a word the person
    set back to the OCR's own spelling is the person's too, though its share is the word itself. Every other OCR word keeps itself: the AI's
    reading of it is the AI's, written by the AI's step and withdrawn with it. A start word with no OCR word under it (a running head hidden
    since) can be left alone or taken out, not changed. Nothing is guessed: None too when a changed word's match isn't certain. why: a list
    that gets the reason, 'not_ocr_text' or 'not_certain', and the start word."""
    why = [] if why is None else why
    got = parts(start, new)
    mine = set()
    out = [([w], []) for w in old]
    loose = []
    kept = lambda j: got[j][0] == [start[j]]
    blocks = align(old, start) if not all(map(kept, range(len(start)))) else []
    for n, (js, os_, sure) in enumerate(blocks):
        if all(map(kept, js)):
            continue
        if not sure:
            why += ['not_certain', ' '.join(start[j] for j in js)]
            return None
        if not os_:
            share, _add = got[js[0]]
            if share[:1] == [start[js[0]]]:
                loose.append((n, share[1:]))  # added beside it
            elif share:
                why += ['not_ocr_text', start[js[0]]]
                return None
            continue
        add = list(got[js[-1]][1])
        ws = [w for j in js for w in got[j][0]]
        mine.update(os_)
        sh = [x for x, _ in parts([old[o] for o in os_], ws[: len(ws) - len(add)])]
        last = max((k for k, x in enumerate(sh) if x), default=0)
        for k, o in enumerate(os_):
            out[o] = (sh[k] + add, add) if k == last else (sh[k], [])
    for n, words_ in loose:
        at = next((x for x in reversed(blocks[:n]) if x[1]), None)
        first = at is None
        if first:
            at = next((x for x in blocks[n:] if x[1]), None)
        if at is None:
            why += ['not_ocr_text', words_[0]]
            return None
        js, os_, sure = at
        if not sure:
            why += ['not_certain', ' '.join(start[j] for j in js)]
            return None
        if not mine & set(os_):  # its words as the person saw them are the person's now
            sh = [x for x, _ in parts([old[o] for o in os_], [start[j] for j in js])]
            for o, x in zip(os_, sh):
                out[o] = (x, [])
        o = os_[0] if first else os_[-1]
        share, add = out[o]
        out[o] = (words_ + share, add) if first else (share + words_, add + words_)
        mine.update(os_)
    return out, mine


def moved(start, text, now, held=None):
    """#224: a saved correction carried onto the finished PDF's text as it is now -> (start, text). Every word the person left alone follows the
    PDF: an AI reading that was rejected or changed since no longer stands in either text. The person's words stay, and so does a word whose match
    in the PDF isn't certain. held: the text of this correction the PDF was made with, when it is an earlier one (its words are the person's too)."""
    a, b, c = words(start), words(text), words(now)
    if a == c:
        return start, text
    got = parts(a, b)
    also = got if held is None else parts(a, words(held))
    at, n, sa, sb = [], 0, {}, {}
    for share, _add in got:
        at.append(n)
        n += len(share)
    alone = lambda i: got[i][0][:1] == also[i][0][:1] == [a[i]]
    for js, os_, sure in align(a, c):
        new = ' '.join(c[j] for j in js)
        if (
            not sure
            or not os_
            or new == ' '.join(a[i] for i in os_)
            or not all(map(alone, os_))
            or any(len(got[i][0]) > 1 for i in os_[:-1])
        ):
            continue
        for k, i in enumerate(os_):
            sa[i] = sb[at[i]] = '' if k else new
    return _reword(start, sa), _reword(text, sb)


class Place(NamedTuple):
    """A stretch of a page's OCR words for which a page reading of now has text, but not one word for each of them."""

    words: tuple[int, ...]  # the numbers of the OCR words
    text: str  # what the reading has there
    sure: bool  # their match with that text is certain
    written: bool = False  # the text goes into the PDF; only how it falls on the words isn't known


class Readings(NamedTuple):
    """What the AI's readings of now make of a page's OCR words, place by place (readings_now)."""

    now: dict[int, str]  # {number of an OCR word: the word as the PDF gets it}
    places: list[Place]
    formed: set[
        int
    ]  # the words of `now` that have the reading of a form or of a single place: every mark in them is one that is written there


def withdrawn(old: list[str], start: str, text: str, readings: Readings) -> tuple[str, str, list[str]]:
    """#224: a saved correction without the AI readings that were rejected or changed since -> (start, text, unsure).

    old: the page's OCR words. Each word of `start` is compared with what the readings of now have for its own OCR words (align), never with
    the rest of the page: the same word elsewhere says nothing about this one. A word that neither the OCR nor a reading of now has there came
    from a reading that is gone. The word of now takes its place, also where the person typed a word beside it, and letter by letter in a
    line without spaces where the person changed other letters. The person's own words stay, and so do digits whose font map was corrected
    (fix_font_maps: private-use characters in the OCR's word).

    unsure: words of `start` that the person changed or typed beside, where it can't be told whether the reading still stands, or which of
    two equal words was the AI's. Such a page is for the person to open again."""
    first = words(start)
    shares = [share for share, _added in parts(first, words(text))]
    begins = list(itertools.accumulate(map(len, shares), initial=0))
    in_start, in_text, unsure = {}, {}, []
    for js, os_, sure in align(old, first):
        if not sure or not os_:
            continue
        said = ''.join(first[j] for j in js)
        stands = _stands(said, os_, old, readings)
        if stands:
            continue
        typed = [first[j] in shares[j] for j in js]
        twice = any(shares[j].count(first[j]) > 1 for j in js)
        if stands is None or all(typed) and twice:
            if any(shares[j] != [first[j]] for j in js):
                unsure.append(' '.join(first[j] for j in js))
            continue
        is_now = [readings.now.get(i, old[i]) for i in os_]
        instead = [' '.join(w for w in is_now if w)] + [''] * (len(js) - 1)
        if all(typed):
            for j, word in zip(js, instead):
                in_text[begins[j] + shares[j].index(first[j])] = word
        elif len(js) == 1 and shares[js[0]] and _EAST.search(said):
            in_text[begins[js[0]]] = _back(said, ''.join(is_now), shares[js[0]][0])
        else:
            continue  # the person's own word stays, and the text it was typed over
        in_start.update(zip(js, instead))
    return _reword(start, in_start), _reword(text, in_text), unsure


def _stands(said: str, numbers: list[int], old: list[str], readings: Readings) -> bool | None:
    """True when the OCR or a reading of now has `said` for these OCR words, False when neither has, None when it can't be told."""
    ocr = ''.join(old[n] for n in numbers)
    if any(unicodedata.category(c) == 'Co' for c in ocr) or _same(said, ocr) and not _more_okina(said, ocr):
        return True
    if any(n in readings.now for n in numbers):
        now = ''.join(readings.now.get(n, old[n]) for n in numbers)
        exact = all(n in readings.formed for n in numbers if n in readings.now)
        return _same(said, now) and not (exact and _more_okina(said, now))
    here = [p for p in readings.places if not set(numbers).isdisjoint(p.words)]
    if not here:
        return False
    covered = set().union(*(p.words for p in here))
    there = ''.join(p.text for p in here)
    if covered <= set(numbers):
        if not _same(said, there):
            return False
        return True if all(p.sure for p in here) else None
    found = _core(there).count(_core(said))
    if not found:
        return None if any(p.written for p in here) else False
    return True if found == 1 and all(p.sure for p in here) else None


_OKINA = str.maketrans(dict.fromkeys("'`\u02bc\u2018\u2019", '\u02bb'))


def _core(word: str) -> str:
    """A word as two texts of one page are compared: without the marks around it, and with one letter for every ʻokina and apostrophe."""
    return re.sub(r'^\W+|\W+$|\s+', '', unicodedata.normalize('NFC', word).translate(_OKINA))


def _same(a: str, b: str) -> bool:
    return _core(a) == _core(b)


def _more_okina(said: str, ocr: str) -> bool:
    """`said` has a real ʻokina where the OCR has an apostrophe or a quotation mark: a reading wrote it."""
    return said.count('\u02bb') > ocr.count('\u02bb')


def forms_now(items: Any) -> dict[str, str]:
    """{word form: its reading} of the work order's ocr_words, as op_ocr_words writes them: a note number that was left out is put back, and
    a reading that adds punctuation is left out."""
    from lib import (
        ocrwords,
        pagereads,
    )  # here: both load the work order's checks, which the review page's box doesn't need

    out = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not item.get('text') or not item.get('reads'):
            continue
        reading = pagereads.with_note(item['text'], item['reads'])
        if reading != item['text'] and not ocrwords.added_marks(item['text'], item['reads']):
            out[item['text']] = reading
    return out


def readings_now(
    ocr: list[str],
    pieces: list[list[tuple[int, int, int]]],
    page_readings: list[dict[str, Any]],
    forms: dict[str, str],
    texts: list[str],
    lines: list[list[int]],
    places: list[list[tuple]],
    single: dict[int, tuple[str, str]] | None = None,
    quoted: Collection[int] = (),
) -> Readings:
    """268r (a): what the AI's readings of now make of a page's OCR words, by the rules of the steps that write them (op_page_readings,
    cjk_page_reading, op_ocr_words). Read only.

    ocr: the words; pieces: where each stands, [(operator, start, end), …]; page_readings: the page's readings; forms: forms_now(); texts: the
    page's text operators; lines, places: its OCR lines as numbers of operators, and as cjkocr.stretches takes them (for a CJK reading). single:
    {word: (its form, the reading of that one place)}, used there in place of the form's. quoted: ocrwords.quoted_words()."""
    single = single or {}
    out = Readings({}, [], set())
    for reading in page_readings:
        if reading.get('kind') == 'cjk':
            _cjk_now(ocr, pieces, texts, _cjk_written(reading['text'], texts, lines, places), out)
        else:
            _words_now(ocr, reading, out)
    for n, word in enumerate(ocr):
        if n in out.now:
            continue
        if n in single:
            found = _form_of(word, dict([single[n]]))
            said = _put_form(word, *found, (), n) if found else None
        else:
            said = _with_forms(word, [end - begin for _operator, begin, end in pieces[n]], forms, quoted, n)
        if said is not None:
            out.now[n] = said
            out.formed.add(n)
    return out


def _with_forms(word: str, lengths: list[int], forms: dict[str, str], quoted: Collection[int], n: int) -> str | None:
    """The word at n as op_ocr_words writes it: it is a form, or its parts between raised numbers are ("wai4-k'e1", drawn in four pieces). None when no form is
    found there. lengths: how many letters each of its pieces has."""
    from lib import ocrwords

    if found := _form_of(word, forms):
        return _put_form(word, *found, quoted, n)
    out, any_ = word, False
    for begin, end in reversed(ocrwords.between_numbers(word, lengths)):
        if found := _form_of(word[begin:end], forms):
            out, any_ = out[:begin] + _put_form(word[begin:end], *found, quoted, n) + out[end:], True
    return out if any_ else None


def _form_of(word: str, forms: dict[str, str]) -> tuple[int, int, str] | None:
    """(start, end, reading) of the form that a word is, also with a note number or a possessive after it, as op_ocr_words finds it."""
    core = re.sub(r'^\W+|\W+$', '', word)
    if core in forms:
        begin = word.find(core)
        return begin, begin + len(core), forms[core]
    found = re.match(r'^(\W*)(.*?)(\W+\d+\W*)$', word, re.S) or re.match(r"^(\W*)(.*?)(['’]s\W*)$", word, re.S)
    if not found or found[2] not in forms:
        return None
    return found.start(2), found.end(2), forms[found[2]]


def _put_form(word: str, begin: int, end: int, reading: str, quoted: Collection[int], n: int) -> str:
    """The word at n with the reading of its form, as op_ocr_words writes it: an ʻokina at the start only over a mark that stands there."""
    from lib import ocrwords

    quotation = ocrwords.opens_quotation(word[begin:end], n, quoted)
    begin, reading = ocrwords.at_its_mark(word, begin, end, reading, quotation)
    return word[:begin] + reading + word[end:]


def _put(word: str, begin: int, end: int, reading: str) -> str:
    """The word with its letters from begin to end as the reading of the whole page has them, also with an ʻokina that the OCR text has no mark for
    (op_page_readings). A quotation mark before them that was the reading's ʻokina goes."""
    from lib import ocrwords

    if reading.startswith(ocrwords.OKINA) and word[max(0, begin - 1) : begin] in tuple(ocrwords.OKINA_LIKE):
        begin -= 1
    return word[:begin] + reading + word[end:]


def _words_now(ocr: list[str], reading: dict[str, Any], out: Readings) -> None:
    """One reading of a page word by word (op_page_readings): the words it changes, and the places where its words aren't the OCR's."""
    from lib import ocrwords, pagereads

    numbers = [n for n, word in enumerate(ocr) if ocrwords.core(word)]
    cores = [ocrwords.core(ocr[n]) for n in numbers]
    changes, _counts, _slips = pagereads.word_changes(cores, reading)
    for k, said in changes.items():
        n = numbers[k]
        begin = ocr[n].find(cores[k])
        out.now[n] = _put(ocr[n], begin, begin + len(cores[k]), said)
    said = [w for w in map(ocrwords.core, words(pagereads.okina_slip(reading['text'])[0])) if w]
    whole = 'passages' not in reading  # read for a passage: which of its other words were written isn't known here
    for js, ks, sure in align(cores, said):
        if ks and changes.keys().isdisjoint(ks):
            out.places.append(Place(tuple(numbers[k] for k in ks), ' '.join(said[j] for j in js), sure and whole))


def _cjk_written(text: str, texts: list[str], lines: list[list[int]], places: list[list[tuple]]) -> dict[int, str]:
    """{operator: its new text} of a CJK page's reading, as cjk_page_reading writes it."""
    from lib import cjkocr

    where: dict[int, int] = {}
    read, _unused, share = cjkocr.align_page([''.join(texts[k] for k in line) for line in lines], text, where=where)
    if not lines or share < cjkocr.MATCH_MIN:
        return {}
    source = text.split('\n')
    out = {}
    for li, ix, n, new in cjkocr.page_words(places, read, where, text)[0]:
        for k, said in zip(ix, new):
            operator = lines[li][k]
            core = texts[operator].strip()
            is_cjk = cjkocr.CJK.search(core) or cjkocr.CJK.search(said)
            if said != core and is_cjk and cjkocr.keeps_print(core, said, line=source[n].strip()):
                out[operator] = said
    return out


def _cjk_now(
    ocr: list[str], pieces: list[list[tuple[int, int, int]]], texts: list[str], written: dict[int, str], out: Readings
) -> None:
    """The words that operators with new text draw: one word may have several operators, and one operator may hold several words."""
    held = collections.defaultdict(list)  # operator: the words with a piece in it, in order
    for n, runs in enumerate(pieces):
        for operator, begin, _end in runs:
            held[operator].append((begin, n))
    new: dict[tuple[int, int], str] = {}  # (operator, word): what the operator draws of the word now
    unknown = set()
    for operator, said in written.items():
        numbers = [n for _begin, n in sorted(held.get(operator, []))]
        shares = [said] if len(numbers) == 1 else said.split()
        if len(shares) == len(numbers):
            new.update({(operator, n): share for n, share in zip(numbers, shares)})
        elif numbers:
            unknown.update(numbers)
            out.places.append(Place(tuple(numbers), said, sure=True, written=True))
    for n in {n for _operator, n in new} - unknown:
        out.now[n] = ''.join(new.get((operator, n), texts[operator][begin:end]) for operator, begin, end in pieces[n])


def _back(s, o, new):
    """new, a person's change of s, with the letters of s that came from o put back to o's where the person left them alone."""
    same = [
        (m.a, m.a + m.size, m.b - m.a)
        for m in difflib.SequenceMatcher(None, s, new, autojunk=False).get_matching_blocks()
    ]
    for tag, i, j, k, l in reversed(difflib.SequenceMatcher(None, s, o, autojunk=False).get_opcodes()):
        d = next((d for x, y, d in same if x <= i and j <= y), None) if tag != 'equal' else None
        if d is not None:
            new = new[: i + d] + o[k:l] + new[j + d :]
    return new


def _reword(t, to):
    """t with some of its words ({word number: the words for it, or nothing}) replaced; its lines stay."""
    n = iter(range(len(t)))

    def one(m):
        w = to.get(next(n), m[2])
        return m[1] + w if w else '\n' * ('\n' in m[1])

    return re.sub(r'\n +', '\n', re.sub(r'(\s*)(\S+)', one, t)) if to else t


def changed(old, new):
    """#224: what differs between two texts of a page, word by word, for a person to look at: [(the words before, the words now)], either ''
    for words added or taken out. Not a difference in spaces alone. Of a long word (a line in a script written without spaces), the part that changed."""
    a, b, out = words(old), words(new), []
    for tag, i1, i2, j1, j2 in _codes(a, b):
        if tag == 'equal' or ''.join(a[i1:i2]) == ''.join(b[j1:j2]):
            continue
        out += list(zip(a[i1:i2], b[j1:j2])) if i2 - i1 == j2 - j1 else [(' '.join(a[i1:i2]), ' '.join(b[j1:j2]))]
    return [_near(x, y) for x, y in out if x != y]


def _near(x, y, long=24, beside=4):
    if ' ' in x + y or max(len(x), len(y)) <= long:
        return x, y
    n = min(len(x), len(y))
    i = next((k for k in range(n) if x[k] != y[k]), n)
    j = next((k for k in range(n - i) if x[-1 - k] != y[-1 - k]), n - i)
    i, j = max(0, i - beside), max(0, j - beside)
    return tuple('…' * (i > 0) + s[i : len(s) - j] + '…' * (j > 0) for s in (x, y))


def texts(c):
    """A saved correction's texts, as the language finder takes them: {text, base}, and start when it has one."""
    return {'text': c['text'], 'base': c.get('base'), **({'start': c['start']} if c.get('start') else {})}


def stale(old, base):
    """The OCR words apply.py found on the page are not the text the person corrected (a new OCR text, another PDF)."""
    if not base:
        return False
    return difflib.SequenceMatcher(None, old, base, autojunk=False).ratio() < STALE_MIN
