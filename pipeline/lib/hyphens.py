"""lib/hyphens.py: words broken by a hyphen at a line end (#176 (Executor: join words broken by a line-end hyphen for
screen readers), sponsor checklist 3.3). Pure functions on pdfplumber characters: which line-end hyphens break a word
(and which are a hyphen the word keeps), where each half lies, and sponsor rule 1's check of a spoken text against the
printed characters. apply.py plans and writes the Spans (op_hyphens, fix_language_parts); verify.py checks them.

    from lib import hyphens
    whole, inner = hyphens.spellings(words_by_page)     # the book's own spellings, printed whole and hyphenated in a line
    for p in hyphens.page_pairs(chars, words, images, whole, inner): ...   # every line-end hyphen on a page, decided
    hyphens.spoken_matches_print(spoken, chars)          # rule 1: spacing, case and line-end hyphens only

The rules (handoff/166-form-text-tag-tree/08 §3–§4, 10 §3):
- a real line end (lib/langcands.line_end): nothing visible to the hyphen's right on its line within one em, and nothing
  to the left of the next word on its line within one em;
- the second half is the first word of the next line in the hyphen's column: more than 0.5 em and at most 2 em below,
  its left edge within 3 em of the hyphen line's start, nothing drawn between (rule 2, `geometry`; a picture behind both
  lines, such as a page's scan, isn't between them);
- break or keep (`decide`): a number keeps the hyphen; a capitalized second half keeps it; then the book's own spellings
  (printed whole, or hyphenated inside a line), then the English word list; neither: can't tell;
- a half cut short by a space glyph inside the word ("per-" "for" | "mance", "u-" of "hu-mors") is left as printed.

A typescript is often double-spaced, so its next line stands more than 2 em below. page_pairs() asks its caller's `spaced` about such
a pair and about no other; WideLines answers from the lines around it (lib/apply_scanhyphens.py, for scanned text only).
"""

import collections
import re
import unicodedata
from collections.abc import Callable
from typing import Any, NamedTuple

from lib import langcands as L, ocrwords

HY = '-‐‑'
HYPH_ANY = '-‐‑­‒'  # rule 1: the characters that count as a hyphen
LEAD = re.compile(r'^[\W_]+')
TRAIL = re.compile(r'[\W_]+$')
NOTE = re.compile(r"(?<=[^\W\d_])[.,;:!?)\]”’\"']*\d+[a-z]?$")  # a note number after the word: "ing.12"
POSS = re.compile(r"[’']s$")
GLUE = re.compile(r'[—–/]|\.(?=[A-Za-z])')  # two words glued by a dash, a slash or a period: "ers—with"
DY_MIN, DY_MAX, DX = 0.5, 2.0, 3.0  # rule 2, in ems of the hyphen's font size (10 §3: 3 em, Patrick)
LIGS = {'ﬀ': 'ff', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬃ': 'ffi', 'ﬄ': 'ffl', 'ﬅ': 'st', 'ﬆ': 'st'}


def core(t):
    return TRAIL.sub('', LEAD.sub('', t))


def clean(t, side=None):
    """core(), with a trailing note number and an English possessive taken off. side 'a' (a first half): the part after
    the last dash or slash; 'b' (a second half): the part before the first dash, slash or glued period."""
    c = core(t)
    if side == 'a':
        c = core(re.split(r'[—–/]', c)[-1])
    elif side == 'b':
        c = core(GLUE.split(c)[0])
    c = core(NOTE.sub('', c))
    return core(POSS.sub('', c))


def spoken_matches_print(spoken, chars):
    """Sponsor rule 1: a spoken text (ActualText) may differ from the printed characters only in white space, letter case,
    and line-end hyphens (kept or dropped). Ligatures count as their letters (NFKC). A hyphen counts as a line end when the
    next visible character is lower on the page by half the font size."""

    def norm(t):
        return unicodedata.normalize('NFKC', t).casefold().translate({ord(h): '-' for h in HYPH_ANY})

    parts = []
    for i, c in enumerate(chars):
        t = norm(c['text'])
        if not t.strip():
            continue
        nxt = next((d for d in chars[i + 1 :] if d['text'].strip()), None)
        line_end = t == '-' and nxt is not None and nxt['top'] > c['top'] + 0.5 * max(float(c.get('size') or 0), 1.0)
        parts.append(re.escape(t) + ('?' if line_end else ''))
    return bool(parts) and re.fullmatch(''.join(parts), re.sub(r'\s+', '', norm(spoken))) is not None


def words(chars):
    """A page's words as lists of characters (lib/ocrwords, the language finder's word builder)."""
    return [w for w in ocrwords.words(chars, lambda _p, _c=chars: _c)]


def spellings(texts):
    """(whole, inner): Counters of the book's own spellings, lower case: printed whole (a word that doesn't end in a
    hyphen) and printed with a hyphen inside a line. texts: every word's text, the whole book."""
    whole, inner = collections.Counter(), collections.Counter()
    for t in texts:
        if t.rstrip()[-1:] in HY:
            continue
        for part in GLUE.split(core(t)):
            c_ = clean(part).lower()
            if not c_:
                continue
            if re.search(f'[{HY}]', c_):
                inner[re.sub(f'[{HY}]', '-', c_)] += 1
            else:
                whole[c_] += 1
    return whole, inner


def decide(a, b, whole, inner):
    """('break' | 'printed' | 'unsure', rule): break drops the hyphen in the spoken text, printed keeps it, unsure leaves
    the pair as printed. The book's own spellings first, then the English word list (08 §4, Patrick)."""
    if re.fullmatch(r'[\d.,]+', a) or re.fullmatch(r'[\d.,]+', b):
        return 'printed', 'number'
    j, h = (a + b).lower(), f'{a}-{b}'.lower()
    if b[:1].isupper() and not b.isupper():
        return 'printed', 'capital'
    pw, ph = whole[j], inner[h]
    if pw and not ph:
        return 'break', 'book_whole'
    if ph and not pw:
        return 'printed', 'book_hyphen'
    if pw and ph:
        return (
            ('break', 'book_both_whole')
            if pw > ph
            else ('printed', 'book_both_hyphen')
            if ph > pw
            else ('unsure', 'book_both_tie')
        )
    ej, eh = L.in_english(j), L.in_english(h)
    if ej and not eh:
        return 'break', 'list_whole'
    if eh and not ej:
        return 'printed', 'list_hyphen'
    if ej and eh:
        return 'break', 'list_both'
    if not L.in_english(a):
        return 'unsure', 'neither_half_not_word'
    return 'unsure', 'neither'


def behind(i, hy, b0, left=None):
    """Image i lies behind both lines of a pair (a page's scan, a panel): it reaches past the hyphen's line and the second
    half's on every side, so it isn't drawn between them. left: where the hyphen's line starts, else the hyphen itself."""
    return (
        i['x0'] <= min(hy['x0'] if left is None else left, b0['x0']) + 1
        and i['x1'] >= max(hy['x1'], b0['x1']) - 1
        and i['top'] <= hy['top'] + 1
        and i['bottom'] >= b0['bottom'] - 1
    )


def geometry(hy, b0, chars, images, LI=None, dy_max=DY_MAX):
    """Rule 2: (why, dx, dy). why 'ok' when the second half's first character b0 starts the next line in the hyphen's
    column: 'up' (not below), 'far' (more than dy_max em below), 'not_below' (more than 3 em from the hyphen line's start, which
    is found by walking left from the hyphen while each gap is under 1.5 em), 'between' (a character or image between; an
    image behind both lines is not)."""
    em = L._em(hy)
    mid = (hy['top'] + hy['bottom']) / 2
    near = LI.near(hy) if LI is not None else chars  # review 05 M2: the hyphen's line only, from the page's line index
    line = sorted(
        (
            c
            for c in near
            if c['text'].strip() and abs((c['top'] + c['bottom']) / 2 - mid) <= em / 2 and c['x1'] <= hy['x1'] + 0.5
        ),
        key=lambda c: c['x0'],
    )
    start = hy['x0']
    for c in reversed(line):
        if c['x1'] < start - 1.5 * em:
            break
        start = min(start, c['x0'])
    dx = (b0['x0'] - start) / em
    dy = (b0['top'] - hy['top']) / em
    if dy <= DY_MIN:
        return 'up', dx, dy
    if dy > dy_max:
        return 'far', dx, dy
    if dx < -DX or dx > DX:
        return 'not_below', dx, dy
    lo, hi = hy['bottom'] + 0.5, b0['top'] - 0.5
    x0, x1 = min(start, b0['x0']) - 0.5 * em, hy['x1']
    for c in LI.band(lo, hi) if LI is not None else chars:
        if (
            c['text'].strip()
            and c is not hy
            and c is not b0
            and c['top'] >= lo
            and c['bottom'] <= hi
            and c['x1'] > x0
            and c['x0'] < x1
        ):
            return 'between', dx, dy
    for i in images:
        if i['bottom'] > lo and i['top'] < hi and i['x1'] > x0 and i['x0'] < x1 and not behind(i, hy, b0, start):
            return 'between', dx, dy
    return 'ok', dx, dy


class LineStart(NamedTuple):
    """Where a line of text begins: its left edge, its bottom, its size in points."""

    x0: float
    bottom: float
    em: float


class WideLines:
    """Whether the text around a pair is double-spaced, so that a next line more than 2 em below is still the next line.

    block_of(character): the paragraph the character belongs to, or None for text that isn't running text (a note, a caption, a table
    cell). The answer comes from the lines around the pair in its own column, never from the page as a whole: two lines far apart, or a
    page that is double-spaced elsewhere, prove nothing."""

    MOST = 3.5  # ems: the widest line distance that counts
    SAME = 0.1  # two line distances are the same when they differ by less than this share
    SIZE = 0.15  # so for two type sizes
    NEAREST, LEAST = 6, 3  # the line distances looked at, and how many of them must be the pair's own
    REACH = 8  # how far from the pair they may stand, in its own line distances

    def __init__(self, chars: list[dict[str, Any]], block_of: Callable[[dict[str, Any]], Any]) -> None:
        self.block_of = block_of
        self.starts: list[LineStart] = []
        index = L.LineIndex(chars)
        for c in index.chars:
            em = L._em(c)
            follows = any(
                other is not c and other['x0'] < c['x0'] and c['x0'] - other['x1'] < 1.5 * em for other in index.near(c)
            )
            if not follows and block_of(c) is not None:
                self.starts.append(LineStart(c['x0'], c['bottom'], em))

    def holds(self, hy: dict[str, Any], b0: dict[str, Any]) -> bool:
        """The second half b0 stands one line of double-spaced text below the hyphen hy."""
        em, gap = L._em(hy), b0['bottom'] - hy['bottom']
        block = self.block_of(hy)
        if block is None or block != self.block_of(b0) or not 0 < gap <= self.MOST * em:
            return False
        if abs(L._em(b0) - em) > self.SIZE * em:
            return False
        near = self._distances(hy, b0, em, gap)
        same = [d for d in near if abs(d - gap) <= self.SAME * gap]
        closer = [d for d in near if d < (1 - self.SAME) * gap]
        return len(same) >= self.LEAST and 2 * len(same) >= len(near) and not closer

    def _distances(self, hy: dict[str, Any], b0: dict[str, Any], em: float, gap: float) -> list[float]:
        """The distances between the lines nearest to the pair that stand in its column and have its size, the pair's own left out."""
        rows: list[LineStart] = []
        for s in sorted(self.starts, key=lambda s: (s.bottom, s.x0)):
            in_column = b0['x0'] - em <= s.x0 <= b0['x0'] + DX * em
            if not in_column or abs(s.em - em) > self.SIZE * em:
                continue
            if not rows or s.bottom - rows[-1].bottom > em / 2:
                rows.append(s)
        middle = (hy['bottom'] + b0['bottom']) / 2
        apart = []
        for upper, lower in zip(rows, rows[1:]):
            away = max(upper.bottom - middle, middle - lower.bottom)
            if 0 <= away <= self.REACH * gap:  # below 0 the pair's own distance lies between them
                apart.append((away, lower.bottom - upper.bottom))
        return [d for _away, d in sorted(apart)[: self.NEAREST]]


def _span(chars, token, side):
    """The characters of `token` (a cleaned half) inside a word's characters: (first index, last index) or None when the
    token doesn't start (side 'b') or end before the hyphen (side 'a') on a character boundary."""
    t, at = '', []
    for i, c in enumerate(chars):
        at.append(len(t))
        t += c['text']
    if side == 'a':
        k = t.rfind(token)
        tail = t[k + len(token) :] if k >= 0 else ''
        if k < 0 or len(tail) != 1 or tail not in HY or k not in at:
            return None
        return at.index(k), len(chars) - 1  # through the hyphen
    k = t.find(token)
    if k < 0 or LEAD.sub('', t[:k]) or k not in at:
        return None
    e = k + len(token)
    last = max(i for i, s in enumerate(at) if s < e)
    if at[last] + len(chars[last]['text']) != e:
        return None
    return at.index(k), last


def spoken_of(chars, hy=None):
    """The joined spelling of a pair's characters: the line-end hyphen (hy) left out, and only it ("self-de-|fense" is
    "self-defense", review 05 L1); ligatures as their letters. Without hy, the last hyphen is the line-end one."""
    if hy is None:
        hy = next((c for c in reversed(chars) if c['text'] in HY), None)
    return ''.join(LIGS.get(c['text'], c['text']) for c in chars if c is not hy and c['text'].strip())


def page_pairs(chars, ws, images, whole, inner, next_first=None, spaced=None):
    """Every hyphen that ends a word in tagged text on one page, decided: a list of dicts {why, page-local data}.
    why 'ok' for a pair to join (decided 'break', rule 2 passed, no half cut short); otherwise the reason it stays as
    printed: 'mid_line', 'same_line_next', 'not_line_end', 'page_break', 'up', 'far', 'not_below', 'between',
    'cut_short', 'keep' (a hyphen the word keeps), 'unsure', 'no_second_half', 'halves'. ws: words(chars).
    A pair carries 'first' (the first half's characters, through the hyphen), 'hy', 'second' (the second half's), a, b,
    'cls', 'rule', 'spoken', 'over_picture' (an image lies behind both halves: apply.py leaves the word as printed).
    spaced(hy, b0): asked only about a pair that is 'far', whether its lines are double-spaced (WideLines.holds). Every other rule
    then applies to it as to any pair."""
    out = []
    texts = [''.join(c['text'] for c in w) for w in ws]
    LI = None
    for k, (w, t) in enumerate(zip(ws, texts)):
        if t.rstrip()[-1:] not in HY:
            continue
        hy = next((c for c in reversed(w) if c['text'] in HY), None)
        a = clean(t, 'a')
        if not a or not any(x.isalpha() or x.isdigit() for x in a):
            continue
        LI = LI or L.LineIndex(chars)
        right = any(
            abs((c['top'] + c['bottom']) / 2 - (hy['top'] + hy['bottom']) / 2) <= L._em(hy) / 2
            and c['x1'] > hy['x1'] + 0.5
            and c['x0'] - hy['x1'] < L._em(hy)
            for c in LI.near(hy)
            if c is not hy and c['text'].strip()
        )
        r = {'a': a, 'hy': hy}
        if right:
            out.append(dict(r, why='mid_line'))
            continue
        if k + 1 >= len(ws):
            out.append(dict(r, why='page_break'))
            continue
        nxt, nt = ws[k + 1], texts[k + 1]
        b0 = next((c for c in nxt if c['text'].strip()), None)
        if b0 is None:
            out.append(dict(r, why='no_second_half'))
            continue
        if abs(b0['top'] - hy['top']) <= 3:
            out.append(dict(r, why='same_line_next'))
            continue
        if not L.line_end(hy, b0, LI.near(hy, b0)):
            out.append(dict(r, why='not_line_end'))
            continue
        b = clean(nt, 'b')
        if not b:
            out.append(dict(r, why='no_second_half'))
            continue
        cls, rule = decide(a, b, whole, inner)
        r.update(b=b, cls=cls, rule=rule)
        g = geometry(hy, b0, chars, images, LI)[0] if b0['top'] > hy['top'] else 'up'
        if g == 'far' and spaced is not None and spaced(hy, b0):
            g = geometry(hy, b0, chars, images, LI, WideLines.MOST)[0]
        if g != 'ok':
            out.append(dict(r, why=g))
            continue
        n_ = clean(texts[k + 2], 'b') if k + 2 < len(ws) else ''
        j2, j3 = (a + b).lower(), (a + b + n_).lower()
        b_cut = (
            bool(n_)
            and n_[:1].islower()
            and not (whole[j2] or L.in_english(j2))
            and bool(whole[j3] or L.in_english(j3))
        )
        p_ = (
            clean(texts[k - 1], 'a')
            if k > 0 and texts[k - 1][-1:].isalpha() and abs(ws[k - 1][-1]['top'] - w[0]['top']) <= 3
            else ''
        )
        jp = (p_ + a + b).lower()
        a_cut = bool(p_) and not (whole[j2] or L.in_english(j2)) and bool(whole[jp] or L.in_english(jp))
        if b_cut or a_cut:
            out.append(dict(r, why='cut_short'))
            continue
        if cls == 'printed':
            out.append(dict(r, why='keep'))
            continue
        if cls == 'unsure':
            out.append(dict(r, why='unsure'))
            continue
        sa, sb = _span(w, a, 'a'), _span(nxt, b, 'b')
        if sa is None or sb is None:
            out.append(dict(r, why='halves'))
            continue
        first, second = w[sa[0] : sa[1] + 1], nxt[sb[0] : sb[1] + 1]
        out.append(
            dict(
                r,
                why='ok',
                first=first,
                second=second,
                spoken=spoken_of(first + second, hy),
                text=''.join(c['text'] for c in first + second),
                words=f'{t} {nt}',
                over_picture=any(behind(i, hy, b0) for i in images),
            )
        )
    return out


def invisible_mcids(ins, res=None):
    """{MCID} of the marked content in a content stream drawn with an invisible text mode (Tr 3 or 7): an OCR layer."""
    from lib import mcsplit

    out, stack, gs, tr = set(), [], [], 0
    for x in ins:
        op = str(x.operator)
        if op == 'q':
            gs.append(tr)
        elif op == 'Q' and gs:
            tr = gs.pop()
        elif op == 'Tr' and x.operands:
            tr = int(x.operands[0])
        elif op in ('BDC', 'BMC'):
            stack.append(mcsplit._mcid(x, res) if op == 'BDC' else None)
        elif op == 'EMC' and stack:
            stack.pop()
        elif op in ('Tj', 'TJ', "'", '"') and tr in (3, 7):
            m = next((v for v in reversed(stack) if v is not None), None)
            if m is not None:
                out.add(m)
    return out
