"""gaptext.py: text as a reader hears it, from characters that may carry no space characters.

Many PDFs (Prince, TeX) mark word breaks only by a gap between glyphs. Joining their characters gives "aswellasowning".
gap_text() puts a space where a line holds a gap wider than GAP_EM of the type size and wider than GAP_TYPICAL times
the typical gap on that line (so letter-spaced type stays one word), and between lines (except after a hyphen). After an
accent drawn as a mark of its own, with no width, the gap is measured from the letter under it.
Used for the digest and review.md, and by apply.py to match text rules whitespace-insensitively. It never changes
the PDF.
"""

import functools, re

GAP_EM = 0.10  # a gap narrower than 0.10 of the type size is never a word break
GAP_TYPICAL = 2.5  # ... nor one under 2.5 times the line's typical gap (letter-spaced type, as in some running heads)
HYPHENS = '-‐‑­'


def _upright(c):
    return c.get('upright', True) is not False


def _stacked(p, c):
    """Glyphs set one under another in a column (vertical text that is not flagged as rotated)."""
    size = max(float(c.get('size') or 0), float(p.get('size') or 0), 1.0)
    return (
        abs(c['x0'] - p['x0']) < 0.3 * size
        and abs(c['x1'] - p['x1']) < 0.3 * size
        and abs(c['top'] - p['top']) < 3 * size
    )


def _vertical(p, c):
    return not _upright(c) or (
        _stacked(p, c) and abs(c['bottom'] - p['bottom']) > 0.5 * max(float(c.get('size') or 0), 1.0)
    )


def _gap(p, c):
    if not _vertical(p, c):
        return c['x0'] - p['x1']
    return max(c['top'] - p['bottom'], p['top'] - c['bottom'])


def _same_line(p, c):
    size = max(float(c.get('size') or 0), float(p.get('size') or 0), 1.0)
    if _upright(c) != _upright(p):
        return False
    if _upright(c) and _stacked(p, c):
        return True  # a column of glyphs counts as one line
    if _upright(c):
        return abs(c['bottom'] - p['bottom']) <= 0.5 * size and c['x0'] >= p['x0'] - 0.5 * size
    return abs((c['x0'] + c['x1']) / 2 - (p['x0'] + p['x1']) / 2) <= 0.5 * size


_LINES = {}


def _line_index(lst):
    """The page's upright, non-space glyphs bucketed by baseline (2-point bands), cached per page."""
    key = id(lst)
    if key not in _LINES:
        idx = {}
        for o in lst:
            if o['text'].strip() and _upright(o):
                idx.setdefault(int(o['bottom'] // 2), []).append(o)
        _LINES[key] = (lst, idx)  # keep lst alive so its id is not reused
    return _LINES[key][1]


def _filled(p, c, page_chars):
    """True when a glyph that is not in this text (another tag, or untagged) sits in the gap between p and c: the gap is a
    hole left by that glyph, not a word break (e.g. an accented letter drawn in another font)."""
    if page_chars is None or 'pg' not in c or not _upright(c):
        return False
    size = max(float(c.get('size') or 0), 1.0)
    lo, hi = p['x1'], c['x0']
    idx = _line_index(page_chars(c['pg']))
    band = int(c['bottom'] // 2)
    reach = int(0.5 * size // 2) + 1
    for k in range(band - reach, band + reach + 1):
        for o in idx.get(k, ()):
            if o is p or o is c:
                continue
            if abs(o['bottom'] - c['bottom']) <= 0.5 * size and min(o['x1'], hi) - max(o['x0'], lo) > 0.5 * (hi - lo):
                return True
    return False


ZERO_WIDTH = re.compile('[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]+')  # combining marks


def _under(cs, i):
    """The letter under the mark cs[i], through marks stacked on it, when cs[i] is a combining mark without a width of its own that stands over
    that letter (some fonts draw an accent so, at the letter's middle); else None. What follows the mark stands beside the letter, so the gap
    is measured from the letter's right edge: from the mark, half a wide letter ("hæ̀w") looked like a space."""
    m = cs[i]
    size = max(float(m.get('size') or 0), 1.0)
    j = i
    while j >= 0 and ZERO_WIDTH.fullmatch(cs[j]['text']) and abs(cs[j]['x1'] - cs[j]['x0']) < 0.01 * size:
        j -= 1
    b = cs[j] if 0 <= j < i else None
    if b is None or not b['text'][-1:].isalpha() or not (_upright(m) and _upright(b)) or not _same_line(b, m):
        return None
    return b if all(b['x0'] <= c['x0'] < b['x1'] for c in cs[j + 1 : i + 1]) else None


def breaks(chars, page_chars=None):
    """The characters gap_text() reads (those with text), and for each one whether a word break comes before it: a gap
    wider than GAP_EM of the type size and GAP_TYPICAL times the line's typical gap, or a new line (except after a hyphen).
    Used by gap_text() and by ocrwords.py, which splits OCR words the same way."""
    cs = [c for c in chars if c.get('text') is not None]
    if not cs:
        return cs, []
    typical, start = [0.0] * len(cs), 0  # the typical gap of each line (a letter-spaced line has its own)
    for i in range(1, len(cs) + 1):
        if i == len(cs) or not _same_line(cs[i - 1], cs[i]):
            g = sorted(
                _gap(cs[j - 1], cs[j])
                for j in range(start + 1, i)
                if cs[j - 1]['text'].strip() and cs[j]['text'].strip()
            )
            for j in range(start, i):
                typical[j] = g[len(g) // 2] if g else 0.0
            start = i
    brk, last = [False] * len(cs), cs[0]['text']
    for i, (p, c) in enumerate(zip(cs, cs[1:]), 1):
        t = c['text']
        if t.strip() and last and not last[-1].isspace():
            if _same_line(p, c):
                g = _gap(p, c)
                size = max(float(c.get('size') or 0), 1.0)
                brk[i] = g > GAP_EM * size and g > GAP_TYPICAL * typical[i] and not _filled(p, c, page_chars)
                if brk[i] and t[0].isalpha() and (b := _under(cs, i - 1)) is not None:
                    g = _gap(b, c)
                    brk[i] = g > GAP_EM * size and g > GAP_TYPICAL * typical[i] and not _filled(b, c, page_chars)
            else:
                brk[i] = last[-1] not in HYPHENS
        last = t
    if any('_join' in c for c in cs):  # langjoin (#150, #161): no break before a letter joined back to its word
        brk = [False if c.get('_join') else x for c, x in zip(cs, brk)]
    return cs, brk


def gap_text(chars, page_chars=None):
    """chars: pdfplumber-style dicts (text, x0, x1, top, bottom, size, upright; 'pg' optional) in content order.
    page_chars(pg): every character on that page, so a gap filled by a glyph outside this text is not taken for a space."""
    cs, brk = breaks(chars, page_chars)
    if not cs:
        return ''
    out = [cs[0]['text']]
    for i in range(1, len(cs)):
        if brk[i]:
            out.append(' ')
        out.append(cs[i]['text'])
    return re.sub(r'\s+', ' ', ''.join(out)).strip()


def loosen(pattern):
    """The same regular expression with every space (a literal space, '\\ ', '\\s', '\\s+', '\\s*') made optional, so a
    pattern written against spaced text also matches the text a PDF gives without space characters, and vice versa."""
    return re.sub(r'(?:\\s[+*?]?|\\ | +)+', r'\\s*', pattern)


_TOKEN = re.compile(r'\\.|\[\^?\]?(?:\\.|[^\\\]])*\]|\(\?(?:<?[=!]|P<\w+>|[\w-]*:)|\{\d*,?\d*\}|.', re.S)
_AROUND = ('(?!', '(?<!', '(?<=')


def _between_words(toks):
    """An exclusion's pattern with the spaces between its words optional. A space at its start or end, or beside a bar or a
    bracket's inner side, stays as written: "(?!A )" is about the word "A", never about "Asia"."""
    out, i = [], 0
    while i < len(toks):
        j = i
        while j < len(toks) and toks[j] in (' ', '\\ ', '\\s'):
            j += 1
            while j < len(toks) and (toks[j] in '+*?' or toks[j][0] == '{' and len(toks[j]) > 1):
                j += 1
        if j == i:
            out.append(toks[i])
            i += 1
            continue
        inside = i and toks[i - 1] not in '|^' and toks[i - 1][0] != '(' and j < len(toks) and toks[j] not in '|)$'
        out += ['\\s*'] if inside else toks[i:j]
        i = j
    return ''.join(out)


@functools.lru_cache(maxsize=None)
def rule_patterns(regex):
    """The patterns that read a running-head rule's regex: as written, and with every space optional (loosen()), since most PDFs
    draw no space characters. Use this for a rule, never loosen() alone: a line without spaces ("PARTONE 3") slips past an exclusion
    written with one ("(?!PART ONE)"), so in both patterns the spaces between an exclusion's words are optional. What stands behind
    a look-behind has a fixed length and stays as written. A form that doesn't compile is left out; a regex that doesn't compile
    raises re.error."""
    re.compile(regex, re.S)
    toks, firm, loose, i = _TOKEN.findall(regex), '', '', 0
    while i < len(toks):
        j, depth = i + 1, 1
        if toks[i] in _AROUND:
            while j < len(toks) and depth:
                depth += (toks[j][0] == '(') - (toks[j] == ')')
                j += 1
            part = _between_words(toks[i + 1 : j - 1]) if toks[i] == '(?!' else ''.join(toks[i + 1 : j - 1])
            part = toks[i] + part + ')'
            firm += part
            loose += part
        else:
            while j < len(toks) and toks[j] not in _AROUND:
                j += 1
            part = ''.join(toks[i:j])
            firm += part
            loose += loosen(part)
        i = j
    out = []
    for p in (firm, loose):
        try:
            out.append(re.compile(p, re.S))
        except re.error:
            pass
    return tuple(out) or (re.compile(regex, re.S),)


@functools.lru_cache(maxsize=None)
def _without_exclusions(regex):
    """rule_patterns() of a rule's regex without its exclusions, or () when it has none."""
    toks, keep, i = _TOKEN.findall(regex), [], 0
    while i < len(toks):
        if toks[i] != '(?!':
            keep.append(toks[i])
            i += 1
            continue
        depth = 1
        i += 1
        while i < len(toks) and depth:
            depth += (toks[i][0] == '(') - (toks[i] == ')')
            i += 1
    if len(keep) == len(toks):
        return ()
    try:
        return rule_patterns(''.join(keep))
    except re.error:
        return ()


def excluded(regex, texts):
    """True when only an exclusion keeps a running-head rule from one of these readings of a line. OCR may draw a title in pieces
    ("GATEWA", "Y"): a piece, or the pieces with a space between each two, slips past "(?!GATEWAY )", so the line is asked as a whole."""
    bare = _without_exclusions(regex)
    rxs = rule_patterns(regex)
    return bool(bare) and any(
        any(r.fullmatch(f) for r in bare) and not any(r.fullmatch(f) for r in rxs)
        for t in texts
        for f in (t, re.sub(r'\s+', '', t))
    )
