"""#125: Tiny glyph images inside running text (for example a character or diacritic drawn as a bitmap
inside a line of text), plus H1 provenance stripping for AI-returned work orders.

Detection rule (calibrated on dakine/fb1: 103 inline glyphs 2-6 x 5-10 pt vs 10 real figures
53-227 x 18-65 pt):
  - Bounding box width <= GLYPH_MAX_PT (18 pt) and height <= GLYPH_MAX_PT (18 pt).
  - At least one visible non-whitespace character on the same page sits on the same line
    (vertical overlap with the box's [top, bottom] range) within GLYPH_LINE_GAP_PT (40 pt)
    horizontally on the left or right.

Such figures are NEVER decorative: they carry a printed letter or symbol inside a word or sentence.
The AI must defer them for a person (never mark them as decoration and never invent text for them,
per sponsor rule 1); apply.py refuses AI decoration of them and only accepts /ActualText on a
glyph_in_text Figure when written or approved by a person in review (H1).
"""

GLYPH_MAX_PT = 18.0
GLYPH_LINE_GAP_PT = 40.0
ADDED_WHY_PREFIXES = ('added by ', 'added in review')
FORMAT_NOTE = (
    'figures marked glyph_in_text are tiny images (<=18 pt) sitting inline inside a line of running text '
    '(a printed letter, diacritic or symbol drawn as a small bitmap). Never mark them as decoration and '
    'never invent alt text or ActualText for them; defer them together in one deferral for a person.'
)


def is_glyph_in_text(box, page_chars):
    """True when box [x0, top, x1, bottom] is <= GLYPH_MAX_PT on both axes and sits on the same
    horizontal line within GLYPH_LINE_GAP_PT of a visible character in page_chars."""
    if not box or len(box) != 4:
        return False
    x0, top, x1, bot = (float(v) for v in box)
    w, h = x1 - x0, bot - top
    if w <= 0 or h <= 0 or w > GLYPH_MAX_PT or h > GLYPH_MAX_PT:
        return False
    for c in page_chars or ():
        if not (c.get('text') or '').strip():
            continue
        ct, cb = float(c['top']), float(c['bottom'])
        if cb < top or ct > bot:
            continue
        cx0, cx1 = float(c['x0']), float(c['x1'])
        # Character sits within GLYPH_LINE_GAP_PT to the left or right (or touching/overlapping)
        if cx0 <= x1 + GLYPH_LINE_GAP_PT and cx1 >= x0 - GLYPH_LINE_GAP_PT:
            return True
    return False


def is_person_why(why):
    """True when a decision's `why` carries a review-addition prefix."""
    return str(why or '').strip().lower().startswith(ADDED_WHY_PREFIXES)


def is_person_decision(wo, item):
    """H1 (#125): True only when the work order itself was reviewed (`wo['reviewed_by']` non-empty)
    AND the individual item carries `changed_by` or a review-addition `why` prefix."""
    if not isinstance(wo, dict) or not str(wo.get('reviewed_by') or '').strip():
        return False
    if not isinstance(item, dict):
        return False
    return bool(str(item.get('changed_by') or '').strip()) or is_person_why(item.get('why'))


def strip_ai_provenance(wo):
    """H1 (#125): strip human-review provenance fields from an AI-returned work order right after
    parsing (before workorder_check.check()), so prompt-injected PDF text cannot spoof review
    authority. Never call on reviewed work orders."""
    if not isinstance(wo, dict):
        return wo
    wo.pop('reviewed_by', None)

    def _clean(node):
        if isinstance(node, dict):
            node.pop('changed_by', None)
            node.pop('quote_decision', None)  # #227: a person's decision on a quoting alt text (lib/keptscans.py)
            node.pop('reviewed_by', None)
            if 'why' in node and is_person_why(node.get('why')):
                node.pop('why', None)
            for v in node.values():
                _clean(v)
        elif isinstance(node, list):
            for x in node:
                _clean(x)

    for v in wo.values():
        _clean(v)
    return wo


def around(box, page_chars, n=30, drawings=()):
    """(text before, text after) the picture on its printed line, at most n characters each: what a person needs to tell which word
    the symbol belongs to. A gap wider than GLYPH_LINE_GAP_PT ends the line (the next column). drawings: the page's images; another
    small one on the line is shown as ▯."""
    x0, top, x1, bot = (float(v) for v in box)
    on_line = lambda c: min(float(c['bottom']), bot) - max(float(c['top']), top) > 0.3 * min(
        float(c['bottom']) - float(c['top']), bot - top
    )
    tall = lambda c: float(c['bottom']) - float(c['top'])
    at = lambda c: (float(c['x0']) + float(c['x1'])) / 2
    line = [
        (float(c['x0']), float(c['x1']), tall(c), c['text'])
        for c in page_chars or ()
        if (c.get('text') or '').strip() and on_line(c)
    ]
    high = max(
        (h for _, _, h, _ in line), default=0
    )  # a drawing is often lower than the letters: the spaces beside it are measured by theirs
    line += {
        (float(d['x0']), float(d['x1']), high, '▯')
        for d in drawings or ()
        if 0 < tall(d) <= GLYPH_MAX_PT
        and 0 < float(d['x1']) - float(d['x0']) <= GLYPH_MAX_PT
        and on_line(d)
        and not x0 <= at(d) <= x1
    }
    line.sort(key=lambda c: c[0])

    def gaps(chars, edge):
        """Each character with the gap before it, from the right edge of all that stands before it: an accent has no width of its own and
        stands in the middle of its letter, so the gap after it is measured from the letter (None: nothing stands before it)."""
        out = []
        for c in chars:
            out.append((c, None if edge is None else c[0] - edge))
            edge = c[1] if edge is None else max(edge, c[1])
        return out, edge

    space = lambda gap, h: ' ' if gap > 0.22 * h else ''
    mid = (x0 + x1) / 2
    middle = lambda c: (c[0] + c[1]) / 2
    left, end = gaps([c for c in line if middle(c) < mid], None)
    before, gap = '', None if end is None else x0 - end
    for (_, _, h, text), wider in reversed(left):  # from the picture to the left
        if gap > GLYPH_LINE_GAP_PT or len(before) >= n:
            break
        before = text + space(gap, h) + before
        gap = wider
    after = ''
    for (_, _, h, text), gap in gaps([c for c in line if middle(c) >= mid], x1)[0]:
        if gap > GLYPH_LINE_GAP_PT or len(after) >= n:
            break
        after += space(gap, h) + text
    return before, after
