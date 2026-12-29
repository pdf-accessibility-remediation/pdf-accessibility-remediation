"""bands.py: which lines at the top and bottom of a page are running heads and folios, for apply.py's leftover-text step
(#223 (Report page: make the page cleaner and easier to read), review 02 H4, review 04 N2), and the line and text helpers
apply.py's off-page step shares with it. Pure functions on pdfplumber characters (lib/plpages.py's keys), so that
runs/223-report-page/band_audit.py measures the same code on the publisher's own tagged pages.

A line in the top 70 pt or bottom 60 pt of the visible page (a zone) is decided in this order:
  1. match: its text without the folio is a decoration line two pages away, or it is the folio alone: decoration,
     whatever its distance from the text;
  2. block: the text block of the tagged pages nearby (near_block): a line inside the block (to MARGIN) is body text; a
     line wholly above the block's top, or wholly below its bottom, is a band line when the line next to it on the text's
     side lies inside the block and the gap between them is more than half the page's line spacing (a contents page set
     a line higher, or a page a line longer than its neighbours, keeps its text, but is never joined across pages);
  3. gap: no tagged page nearby gives a text block, or the page's own text does not sit in it (step 2's neighbour is
     outside the block too): a band line when it stands apart from the text, more than a line's spacing (or two type
     sizes) from the nearest line on the text's side.
A zone line at the height of a matched line is part of that band line. A head or a folio is the outermost line of its
zone: a band line from step 2 or 3 with a text line beyond it is text.
Only a body line that is outside the zones, or that step 2 placed inside the text block, may be joined across pages.
runs/223-report-page/band_audit.txt has the audit's counts on the tagged samples.
"""

import collections, re

TOP, BOTTOM = 70, 60  # the zones, from the visible page area's top and bottom (op_artifacts' bands)
MARGIN = 2  # pt: how far outside the nearby text block a line must lie to be a head or a folio
# 137b Fix 1 (#227): the one area a band text rule may hide in, shared by apply.py (its band search and orphan check),
# lib/pagenums.py and lib/structrows.py (verify.py's reports). A line is in a rule's top band when it starts within TOP pt of
# the visible page's top, or when it is the page's first printed line and starts within EDGE_TOP of the visible height; in
# its bottom band when it starts within BOTTOM pt of the bottom, or when it is the page's last printed line and starts within
# EDGE_BOTTOM of the height. Scans set their running heads below 70 pt (71–83 pt on cov8v18's books), born-digital books
# above it. The leftover-text step above keeps its fixed TOP/BOTTOM zones: it decides untagged lines, not rule targets.
# EDGE_TOL (147b, 212b): a run is part of the first (last) line within 4 pt; one end of a skewed scan's head sits 2.0-3.8 pt lower.
EDGE_TOP, EDGE_BOTTOM, EDGE_TOL = 0.15, 0.12, 4.0


def edge_tops(chars, vt, vb):
    """(top of the page's first printed line, top of its last), from the characters inside the visible area vt..vb, artifacts
    included (a hidden folio above a chapter title keeps the title from being the first line); (None, None) on an empty page."""
    tops = [c['top'] for c in chars if c['text'].strip() and c['top'] >= vt - 1 and c['bottom'] <= vb + 1]
    return (min(tops), max(tops)) if tops else (None, None)


def reach(band, top, vt, vb, edges):
    """How a line whose glyphs start at top (page coordinates) lies in a rule's band: 'band' inside the fixed TOP/BOTTOM pt,
    'zone' only as the page's first (last) line inside EDGE_TOP (EDGE_BOTTOM) of the visible height, None outside. A band that
    is neither 'top' nor 'bottom' takes every line ('band'). edges: edge_tops() of the page."""
    t, vh = top - vt, vb - vt
    if band == 'top':
        if t < TOP:
            return 'band'
        return 'zone' if edges[0] is not None and abs(top - edges[0]) < EDGE_TOL and t < EDGE_TOP * vh else None
    if band == 'bottom':
        if t > vh - BOTTOM:
            return 'band'
        return (
            'zone' if edges[1] is not None and abs(top - edges[1]) < EDGE_TOL and t > (1 - EDGE_BOTTOM) * vh else None
        )
    return 'band'


def char_lines(chars, gap_em):
    """Lines of characters: same orientation, baselines within 30% of the type size, no gap along the line wider than
    gap_em em. Returns lists of indices into chars."""
    by_dir = collections.defaultdict(list)
    for i, c in enumerate(chars):
        up = c.get('upright', True) is not False
        by_dir[up].append(((c['bottom'] if up else (c['x0'] + c['x1']) / 2), i))
    lines = []
    for up, items in by_dir.items():
        items.sort()
        cluster, last = [], None
        for pos, i in items + [(None, None)]:
            size = max(float(chars[i].get('size') or 0), 1.0) if i is not None else 0
            if cluster and (pos is None or pos - last > 0.3 * size):
                along = sorted(cluster, key=lambda j: chars[j]['x0'] if up else chars[j]['top'])
                seg = [along[0]]
                for j, k in zip(along, along[1:]):
                    gap = (chars[k]['x0'] - chars[j]['x1']) if up else (chars[k]['top'] - chars[j]['bottom'])
                    if gap > gap_em * max(float(chars[k].get('size') or 0), 1.0):
                        lines.append(seg)
                        seg = []
                    seg.append(k)
                lines.append(seg)
                cluster = []
            if pos is not None:
                cluster.append(i)
                last = pos
    return lines


def line_text(chars, ix):
    """The characters as one readable string: a space where the reader found a gap but no space character. A gap
    counts when it is over 15% of the type size and over twice the typical gap in the line (letter-spaced display type)."""
    ix = sorted(ix)

    def gap(p, c):  # either direction along the line (rotated text runs up)
        if c.get('upright', True) is not False:
            return max(c['x0'] - p['x1'], p['x0'] - c['x1'])
        return max(c['top'] - p['bottom'], p['top'] - c['bottom'])

    gaps = sorted(
        gap(chars[a], chars[b]) for a, b in zip(ix, ix[1:]) if chars[a]['text'] != ' ' and chars[b]['text'] != ' '
    )
    typical = max(gaps[len(gaps) // 2], 0) if gaps else 0
    out, prev = '', None
    for i in ix:
        c = chars[i]
        if prev is not None and out and not out.endswith(' ') and c['text'] != ' ':
            g = gap(prev, c)
            if g > 0.15 * max(float(c.get('size') or 0), 1.0) and g > 2 * typical:
                out += ' '
        out += c['text']
        prev = c
    return re.sub(r'\s+', ' ', out).strip()


def norm_ws(t):
    return re.sub(r'\s+', ' ', t).strip()


def no_folio(text, folios):
    """text without the page's folio (its words equal to the page's label or number)."""
    return ' '.join(t for t in norm_ws(text).split(' ') if t and t not in folios)


def zone(top, vis):
    tt = top - vis[1]
    return 'top' if tt < TOP else 'bottom' if tt > (vis[3] - vis[1]) - BOTTOM else None


def deco_texts(chars, vis, z, folios, gap_em):
    """The decoration lines (Artifact characters) in zone z ('top' or 'bottom') of a page, each without its folio."""
    cs = [c for c in chars if c.get('tag') == 'Artifact' and c['text'].strip() and zone(c['top'], vis) == z]
    return {no_folio(line_text(cs, seg), folios) for seg in char_lines(cs, gap_em)}


def text_block(chars, vis):
    """(top, bottom) of a page's tagged text, from the visible area's top: the characters a tag owns, inside the visible
    area. None when the page has no tagged text."""
    cs = [
        c
        for c in chars
        if c.get('mcid') is not None
        and c['text'].strip()
        and vis[0] < c['x1']
        and c['x0'] < vis[2]
        and vis[1] < c['bottom']
        and c['top'] < vis[3]
    ]
    if not cs:
        return None
    return min(c['top'] for c in cs) - vis[1], max(c['bottom'] for c in cs) - vis[1]


def near_block(pno, n, page):
    """The text block of the tagged pages near pno (step 2): the pages two, four and six before and after (the same side of
    the spread), else one, three and five; of those with tagged text, the middle top (the higher middle value of an even
    count) and the middle bottom (the lower one), so that one page whose publisher tagged its own running head or folio, or
    a chapter's first page, does not move the block. None when none has tagged text. page(q) gives page q's (chars, vis);
    n is the number of pages."""
    for ds in ((-2, 2, -4, 4, -6, 6), (-1, 1, -3, 3, -5, 5)):
        bs = [b for b in (text_block(*page(q)) for q in (pno + d for d in ds) if 1 <= q <= n) if b]
        if bs:
            tops, bots = sorted(b[0] for b in bs), sorted(b[1] for b in bs)
            return tops[len(tops) // 2], bots[(len(bots) - 1) // 2]
    return None


def group(items):
    """Lines from boxes drawn in content order: items [(key, top, bottom, x0, x1, size)]; a box joins the first line it
    overlaps in height and lies near along (within three type sizes). Returns [{ops: [keys], top, bottom, x0, x1, size}]."""
    lines = []
    for key, t, b, x0, x1, sz in items:
        hit = next(
            (
                L
                for L in lines
                if min(b, L['bottom']) - max(t, L['top']) > 0.05
                and x0 < L['x1'] + 3 * max(sz, 1)
                and L['x0'] < x1 + 3 * max(sz, 1)
            ),
            None,
        )
        if hit is None:
            lines.append({'ops': [key], 'top': t, 'bottom': b, 'x0': x0, 'x1': x1, 'size': sz})
            continue
        hit['ops'].append(key)
        hit['top'] = min(hit['top'], t)
        hit['bottom'] = max(hit['bottom'], b)
        hit['x0'] = min(hit['x0'], x0)
        hit['x1'] = max(hit['x1'], x1)
        hit['size'] = max(hit['size'], sz)
    return lines


def classify(lines, vis, deco, block):
    """Sets each line's zone, band ('top', 'bottom' or None: body text) and how ('match', 'block', 'near' (text kept by its
    spacing outside the block), 'height', 'gap', or None outside the zones), in the order the module's docstring gives. lines: {top, bottom, size, rest (the text without the folio)};
    deco: {'top': set, 'bottom': set} of decoration lines two pages away; block: the nearby text block (top, bottom) from
    the visible area's top, or None."""
    # the page's line spacing: the usual distance from one line of text to the next, among the lines outside the zones (a
    # head's distance to the text is not one); 12 pt when there are not two such lines
    tops = sorted(L['top'] for L in lines if zone(L['top'], vis) is None)
    steps = sorted(b - a for a, b in zip(tops, tops[1:]) if b - a > 1)
    pitch = steps[(len(steps) - 1) // 2] if steps else 12.0
    by_top = sorted(lines, key=lambda L: L['top'])
    for k, L in enumerate(by_top):
        z = L['zone'] = zone(L['top'], vis)
        L['band'] = None
        L['how'] = None
        if z is None:
            continue
        if not L['rest'] or L['rest'] in deco.get(z, ()):
            L['band'], L['how'] = z, 'match'
            continue
        # the next line on the text's side: the nearest one that doesn't share its height (group's 0.05 pt; lines set solid
        # touch, the first's bottom the second's top)
        nxt = next((M for M in by_top[k + 1 :] if M['top'] >= L['bottom'] - 0.05), None) if z == 'top' else None
        prv = next((M for M in reversed(by_top[:k]) if M['bottom'] <= L['top'] + 0.05), None) if z == 'bottom' else None
        M = nxt if z == 'top' else prv
        gap = None if M is None else (M['top'] - L['bottom'] if z == 'top' else L['top'] - M['bottom'])
        apart = gap is None or gap > min(pitch, 2 * max(L['size'], M['size']))
        if block is not None:
            # inside the block: text. Outside it: a head or a folio when the line next to it on the text's side lies inside
            # the block and the line is more than half a line's spacing from it (text set one line above or below the
            # block, a contents page or a page a line longer than its neighbours, stays text); when that line is outside
            # too, the page's own text does not sit in the block (a page laid out apart from its neighbours, footnotes
            # below their text): the gap test decides.
            if (
                z == 'top'
                and L['bottom'] - vis[1] >= block[0] - MARGIN
                or z == 'bottom'
                and L['top'] - vis[1] <= block[1] + MARGIN
            ):
                L['how'] = 'block'
                continue
            if M is None or (
                M['top'] - vis[1] >= block[0] - MARGIN if z == 'top' else M['bottom'] - vis[1] <= block[1] + MARGIN
            ):
                if gap is None or gap > pitch / 2:
                    L['band'], L['how'] = z, 'block'
                else:
                    L['how'] = 'near'  # text by its spacing, outside the block: kept as text, never joined
                continue
        L['how'] = 'gap'
        L['band'] = z if apart else None
    # a zone line at the height of a matched head or folio is part of that band line (a running head beside its folio)
    for L in lines:
        if (
            L['zone']
            and L['band'] is None
            and any(
                M['how'] == 'match'
                and M['zone'] == L['zone']
                and min(L['bottom'], M['bottom']) - max(L['top'], M['top']) > 0.05
                for M in lines
            )
        ):
            L['band'], L['how'] = L['zone'], 'height'
    # a head or a folio is the outermost line of its zone: a band line with text beyond it (a caption that starts in the
    # bottom zone below a figure) is text, unless its words matched; never joined, as the evidence disagrees
    for z, order in (('top', by_top), ('bottom', by_top[::-1])):
        text_beyond = False
        for L in order:
            if L['zone'] != z:
                continue
            if L['band'] is None:
                text_beyond = True
            elif text_beyond and L['how'] != 'match':
                L['band'], L['how'] = None, 'gap'
    return lines


def joinable(L):
    """A body line that may be joined across pages: outside the zones, or placed inside the nearby text block."""
    return L['band'] is None and L.get('how') in (None, 'block')
