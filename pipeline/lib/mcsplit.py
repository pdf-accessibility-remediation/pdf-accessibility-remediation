"""mcsplit.py: tag part of a marked-content run, by splitting it into new runs (#118, language tagging). Pure functions
on a page's content-stream instructions (pikepdf); apply.py writes the structure (fix_language_parts).

    split_run(ins, fonts_at, mcid, cuts, new_mcid)  -> (instructions, pieces)  or raises Refuse(reason)
    drop_lang(ins, mcid)                             -> (instructions, True if a /Lang was removed)
    drawn_mcids(ins, res=None)                       -> MCIDs drawn in these instructions (res: see _props)

A place is found by counting character codes, never by decoding text (review 02, H2): `cuts` are (first, last) indexes
of the run's characters, counted as pdfplumber lists them (one character per character code, in content order; the codes
under a nested spoken-text span are counted, the span's own text is not). One byte per code for a simple font, two for a
Type0 font with Identity-H; anything else is refused. So a font with no ToUnicode map, a /Differences encoding or a
bfrange map is split the same way.

How a run is split, with nothing that draws or moves the pen added, removed or changed:
  1. A run opened outside its text object (BDC BT … ET EMC) has its marks moved inside each text object it holds (BT BDC
     … EMC ET), one run per text object (the first keeps the MCID, later ones get new MCIDs), so no marked content crosses
     a text object once it is split. A run that draws anything outside its text objects is refused.
  2. Text-showing operators are cut at each place's first and last character: a Tj into Tj + Tj, a TJ into TJ + TJ, each
     kerning number staying with the text before it when a string precedes it in that piece, else moving to the next
     piece (the pen moves the same either way). ' becomes T* Tj inside the run; a run with " is refused (pdfminer
     reads " without its line move, so the text verify.py reads would change).
  3. Marks: the run is closed before the place, /Span <</MCID s>> opened for it (no /Lang: the structure element carries
     the language, and marked content that names another language would override it: review 02, H1), and the run
     reopened after it with its own properties and a new MCID.
A boundary inside a glyph (a ligature) or inside a spoken-text span, or a place across two text objects, is refused.
`pieces` lists the run's new marked-content sequences in content order: (mcid, 'run' | 'span', index of the cut or None).
"""

import pikepdf
from lib import tagfix

I, Op = pikepdf.ContentStreamInstruction, pikepdf.Operator
SHOW = {'Tj', 'TJ', "'", '"'}
DRAW = {'f', 'F', 'f*', 'B', 'B*', 'b', 'b*', 'S', 's', 'sh', 'Do', 'BI', 'INLINE IMAGE', 'EI'}


class Refuse(Exception):
    """A split refused, with why. `cut`: the index of the cut that caused it, when one did (review 04 M5: the caller blames
    that place alone), else None."""

    def __init__(self, why, cut=None):
        super().__init__(why)
        self.cut = cut


# res (review 06 §2, S1): the /Resources of the stream these instructions come from. With it, a BDC that names its
# property list (/P /MC0 BDC) is read through res's /Properties, as tagfix.bdc_props reads it; without it (None), only an
# inline dictionary counts, as before. A run whose properties are named is rewritten with an inline copy when edited.
def _props(x, res=None):
    return tagfix.bdc_props(x.operands, res) if str(x.operator) == 'BDC' and len(x.operands) > 1 else None


def _mcid(x, res=None):
    p = _props(x, res)
    return int(p.MCID) if p is not None and '/MCID' in p else None


def drawn_mcids(ins, res=None):
    return {m for m in (_mcid(x, res) for x in ins) if m is not None}


def bdc_index(ins, res=None):
    """{MCID: the index of its first BDC} for a stream's instructions, in one pass (#176 review 05 M2: split_run's hint)."""
    out = {}
    for i, x in enumerate(ins):
        if str(x.operator) == 'BDC':
            m = _mcid(x, res)
            if m is not None and m not in out:
                out[m] = i
    return out


def find_run(ins, mcid, res=None, hint=None):
    """(start, end): indexes of the run's BDC and its matching EMC, or None when it is not drawn here. hint: where the
    BDC is expected (from bdc_index, kept up to date by the caller); used when it holds that run's BDC, else the stream is
    scanned from its start as before."""
    if hint is not None and 0 <= hint < len(ins) and str(ins[hint].operator) == 'BDC' and _mcid(ins[hint], res) == mcid:
        start = hint
    else:
        start = next((i for i, x in enumerate(ins) if _mcid(x, res) == mcid), None)
    if start is None:
        return None
    d = 0
    for k in range(start, len(ins)):
        op = str(ins[k].operator)
        if op in ('BDC', 'BMC'):
            d += 1
        elif op == 'EMC':
            d -= 1
            if d == 0:
                return start, k
    raise Refuse("the text's marked content is not closed")


def count_codes(ins, fonts, mcid, xobjects=None, res=None):
    """How many character codes run `mcid` shows in these instructions, nested marked content and spoken-text spans
    included: the count pdfplumber gives its MCID when the run is drawn here. Raises Refuse only when the run is not
    drawn here, or its codes can't be counted (a font with an unknown encoding, a form drawn inside it). Unlike
    split_run, nothing else refuses: a run with a path, an image, its own ActualText or a " operator is still counted
    (review 06, M1: apply.py's check that a tag lands on the run pdfplumber read)."""
    se = find_run(ins, mcid, res)
    if se is None:
        raise Refuse('the text is not drawn in the page content')
    start, end = se
    cur = _font_state(ins, start, fonts)
    q = []
    n = 0
    for i in range(start + 1, end):
        x = ins[i]
        op = str(x.operator)
        if op == 'Tf':
            cur = (str(x.operands[0]), fonts.get(x.operands[0]) if fonts is not None else None)
        elif op == 'q':
            q.append(cur)
        elif op == 'Q' and q:
            cur = q.pop()
        elif op == 'Do':  # an image adds no characters; a form may (with or without its own MCIDs)
            xo = (xobjects or {}).get(x.operands[0]) if xobjects is not None else None
            if xo is None or str(xo.get('/Subtype')) != '/Image':
                raise Refuse('cannot count: a form drawn inside the text')
        elif op in ('Tj', 'TJ', "'", '"'):
            f = cur[1] if cur else None
            if f is None:
                raise Refuse('cannot count: text before any font')
            st = str(f.get('/Subtype'))
            if st == '/Type0':
                if str(f.get('/Encoding')) not in ('/Identity-H', '/Identity-V'):
                    raise Refuse('cannot count: two-byte font with another encoding')
                nb = 2
            else:
                nb = 1
            arg = x.operands[-1]
            strs = [y for y in arg if isinstance(y, pikepdf.String)] if op == 'TJ' else [arg]
            n += sum(len(bytes(y)) // nb for y in strs)
    return n


def count_all(ins, fonts, xobjects=None, res=None):
    """{mcid: count, or the reason count_codes would refuse} for every run in these instructions, in one pass (#165: a
    form's text is thousands of runs, and count_codes scans the whole list for each). The same rules as count_codes: a
    run's own codes and those of marked content nested in it; the first run of a number only (find_run's); the font in
    force from the start (Tf, q and Q); a form drawn inside a run, text before any font, or a two-byte font with another
    encoding refuse the runs open at that point; a run never closed is refused as find_run refuses it."""
    out, open_, seen, cur, q = {}, [], set(), None, []

    def refuse(why):
        for _d, m in open_:
            if m is not None and not isinstance(out[m], str):
                out[m] = why

    for x in ins:
        op = str(x.operator)
        if op in ('BDC', 'BMC'):
            m = _mcid(x, res)
            if m is not None and m in seen:
                m = None  # a second run of the same number: find_run takes the first
            if m is not None:
                seen.add(m)
                out[m] = 0
            open_.append((len(open_), m))
            continue
        if op == 'EMC':
            if open_:
                open_.pop()
            continue
        if op == 'Tf':
            cur = (str(x.operands[0]), fonts.get(x.operands[0]) if fonts is not None else None)
        elif op == 'q':
            q.append(cur)
        elif op == 'Q' and q:
            cur = q.pop()
        elif op == 'Do':
            if not any(m is not None for _d, m in open_):
                continue
            xo = (xobjects or {}).get(x.operands[0]) if xobjects is not None else None
            if xo is None or str(xo.get('/Subtype')) != '/Image':
                refuse('cannot count: a form drawn inside the text')
        elif op in ('Tj', 'TJ', "'", '"'):
            if not any(m is not None for _d, m in open_):
                continue
            f = cur[1] if cur else None
            if f is None:
                refuse('cannot count: text before any font')
                continue
            if str(f.get('/Subtype')) == '/Type0':
                if str(f.get('/Encoding')) not in ('/Identity-H', '/Identity-V'):
                    refuse('cannot count: two-byte font with another encoding')
                    continue
                nb = 2
            else:
                nb = 1
            arg = x.operands[-1]
            k = sum(
                len(bytes(y)) // nb
                for y in ([y for y in arg if isinstance(y, pikepdf.String)] if op == 'TJ' else [arg])
            )
            for _d, m in open_:
                if m is not None and not isinstance(out[m], str):
                    out[m] += k
    for _d, m in open_:
        if m is not None:
            out[m] = "the text's marked content is not closed"
    return out


def drop_lang_many(ins, mcids, res=None):
    """drop_lang for several runs in one pass: (instructions, how many /Lang were removed)."""
    ins, n, todo = list(ins), 0, set(mcids)
    for i, x in enumerate(ins):
        if not todo:
            break
        m = _mcid(x, res)
        if m in todo:
            todo.discard(m)
            p = _props(x, res)
            if '/Lang' in p:
                ins[i] = I([x.operands[0], pikepdf.Dictionary({k: v for k, v in p.items() if k != '/Lang'})], Op('BDC'))
                n += 1
    return ins, n


def code_bytes(font):
    """Bytes per character code: 1 (simple font), 2 (Type0, Identity-H). Refused otherwise."""
    if font is None:
        raise Refuse('text before any font')
    st = str(font.get('/Subtype'))
    if st == '/Type3':
        raise Refuse('Type3 font')
    if st == '/Type0':
        enc = str(font.get('/Encoding'))
        if enc == '/Identity-H':
            return 2
        raise Refuse('vertical writing' if enc == '/Identity-V' else 'two-byte font with another encoding')
    return 1


def drop_lang(ins, mcid, res=None):
    """The run's BDC without /Lang (the structure element carries the language: review 02, H1)."""
    ins = list(ins)
    for i, x in enumerate(ins):
        if _mcid(x, res) == mcid:
            p = _props(x, res)
            if '/Lang' not in p:
                return ins, False
            d = pikepdf.Dictionary({k: v for k, v in p.items() if k != '/Lang'})
            ins[i] = I([x.operands[0], d], Op('BDC'))
            return ins, True
    return ins, False


def _font_state(ins, upto, fonts):
    """The font in force just before instruction `upto` (Tf is graphics state: saved by q, restored by Q)."""
    cur, gs = None, []
    for x in ins[:upto]:
        op = str(x.operator)
        if op == 'Tf':
            cur = fonts.get(x.operands[0]) if fonts is not None else None
            cur = (str(x.operands[0]), cur)
        elif op == 'q':
            gs.append(cur)
        elif op == 'Q' and gs:
            cur = gs.pop()
    return cur


def _scan_state(ins, a, b, st, fonts):
    """The state _font_state and split_run's text-object count track, carried from instruction a to just before b: st is
    [text-object depth, font in force, saved fonts (q/Q)], changed in place (round 21: one pass, not one per question)."""
    for i in range(a, b):
        x = ins[i]
        op = str(x.operator)
        if op == 'BT':
            st[0] += 1
        elif op == 'ET':
            st[0] -= 1
        elif op == 'Tf':
            st[1] = (str(x.operands[0]), fonts.get(x.operands[0]) if fonts is not None else None)
        elif op == 'q':
            st[2].append(st[1])
        elif op == 'Q' and st[2]:
            st[1] = st[2].pop()
    return st


def _run_segs_units(ins, fonts, start, end, st, inside):
    """(segs, units) for the run ins[start..end]: text-object segments and character-code units with ActualText group ids."""
    segs, b0 = [], None
    if inside:
        for j in range(start + 1, end):
            if str(ins[j].operator) in ('BT', 'ET'):
                raise Refuse('the text crosses into another text object')
        segs = [(start, end)]
    else:
        for j in range(start + 1, end):
            op = str(ins[j].operator)
            if op == 'BT':
                if b0 is not None:
                    raise Refuse('nested text objects')
                b0 = j
            elif op == 'ET':
                if b0 is None:
                    raise Refuse("text object not opened inside the text's marked content")
                segs.append((b0, j))
                b0 = None
            elif b0 is None and (op in DRAW or op in SHOW or op in ('BDC', 'BMC', 'EMC')):
                raise Refuse("the text's marked content draws outside its text objects")
        if b0 is not None or not segs:
            raise Refuse('the text has no closed text object')
    units = []  # dict(seg, i, e, b0, b1, group)
    fcur = st[1]  # the font in force before the run's BDC (inside a text object, where its codes start)
    fst, fat = (
        [st[0], st[1], list(st[2])],
        start,
    )  # carried on to each text object's BT (as _font_state(ins, a) reads it)
    gid, q = 0, []
    for s, (a, z) in enumerate(segs):
        if not inside:
            _scan_state(ins, fat, a, fst, fonts)
            fat = a
            fcur = fst[1]
        depth, group = 0, None
        for i in range(a + 1, z):
            x = ins[i]
            op = str(x.operator)
            if op == 'Tf':
                fcur = (str(x.operands[0]), fonts.get(x.operands[0]) if fonts is not None else None)
            elif op == 'q':
                q.append(fcur)
            elif op == 'Q' and q:
                fcur = q.pop()
            elif op in ('Do', 'BI', 'INLINE IMAGE'):
                raise Refuse('an image or form drawn inside the text')
            elif op in ('BDC', 'BMC'):
                p = _props(x)
                if depth == 0 and p is not None and '/ActualText' in p and '/MCID' not in p:
                    gid += 1
                    group = gid
                    depth = 1
                elif depth == 0 and op == 'BDC' and isinstance(x.operands[1], pikepdf.Name):
                    raise Refuse('named property list')
                else:
                    raise Refuse('other marked content nested in the text')
            elif op == 'EMC':
                if depth:
                    depth, group = 0, None
            elif op == '"':
                raise Refuse('the text uses the " operator')
            elif op in ('Tj', 'TJ', "'"):
                nb = code_bytes(fcur[1] if fcur else None)
                parts = (
                    [(None, x.operands[0])]
                    if op != 'TJ'
                    else [(e, y) for e, y in enumerate(x.operands[0]) if isinstance(y, pikepdf.String)]
                )
                for e, sv in parts:
                    raw = bytes(sv)
                    if len(raw) % nb:
                        raise Refuse('odd byte count in a two-byte font')
                    for b in range(0, len(raw), nb):
                        units.append({'seg': s, 'i': i, 'e': e, 'b0': b, 'b1': b + nb, 'group': group})
    return segs, units


def widen_cuts(ins, fonts, mcid, cuts, chars, res=None, hint=None, state=None, skip=(), widen_joined=True):
    """Widen cuts whose first or last character falls inside a nested /ActualText group out to that group's edge:
    always when the characters gained are only spaces or punctuation, and (when `widen_joined` is true) also when
    extra letters or digits are joined to the word with no space break (never across a space into another word).
    Places must not overlap after widening: any widening that would overlap another cut is reverted. Returns a list of
    (first, last) pairs of the same length as `cuts`."""
    cuts = list(cuts)
    if not cuts or not chars:
        return cuts
    se = find_run(ins, mcid, res, hint)
    if se is None:
        return cuts
    start, end = se
    if not any(
        str(ins[j].operator) == 'BDC' and (_props(ins[j]) or {}).get('/ActualText') is not None
        for j in range(start + 1, end)
    ):
        return cuts
    kept = state.get('at') if state is not None and state.get('ins') is ins else None
    if kept is not None and kept[0] <= start:
        st = _scan_state(ins, kept[0], start, [kept[1], kept[2], list(kept[3])], fonts)
    else:
        st = _scan_state(ins, 0, start, [0, None, []], fonts)
    try:
        _, units = _run_segs_units(ins, fonts, start, end, st, st[0] > 0)
    except Refuse:
        return cuts
    n = len(units)
    if n != len(chars):
        return cuts
    gspans = {}
    for idx, un in enumerate(units):
        g = un['group']
        if g is not None:
            if g not in gspans:
                gspans[g] = [idx, idx]
            else:
                gspans[g][1] = idx

    def can_widen(gained, side):
        if not any(ch.isalnum() for ch in gained):
            return True
        if not widen_joined:
            return False
        trimmed = gained.lstrip() if side == 'left' else gained.rstrip()
        return not any(ch.isspace() for ch in trimmed)

    cand = []
    for i, (f, l) in enumerate(cuts):
        if i in skip or not (0 <= f <= l < n):
            cand.append((f, l))
            continue
        nf, nl = f, l
        if f > 0 and units[f]['group'] is not None and units[f]['group'] == units[f - 1]['group']:
            g0 = gspans[units[f]['group']][0]
            if can_widen(''.join(chars[g0:f]), 'left'):
                nf = g0
        if l + 1 < n and units[l + 1]['group'] is not None and units[l + 1]['group'] == units[l]['group']:
            g1 = gspans[units[l]['group']][1]
            if can_widen(''.join(chars[l + 1 : g1 + 1]), 'right'):
                nl = g1
        cand.append((nf, nl))
    # Never let a widened cut overlap any other cut's original or widened span
    for i in range(len(cand)):
        if cand[i] == cuts[i]:
            continue
        if any(not (cand[i][1] < cuts[j][0] or cand[i][0] > cuts[j][1]) for j in range(len(cuts)) if j != i):
            cand[i] = cuts[i]
    revert = set()
    for i in range(len(cand)):
        for j in range(i + 1, len(cand)):
            if not (cand[i][1] < cand[j][0] or cand[i][0] > cand[j][1]):
                if cand[i] != cuts[i]:
                    revert.add(i)
                if cand[j] != cuts[j]:
                    revert.add(j)
    for i in revert:
        cand[i] = cuts[i]
    return cand


def split_run(ins, fonts, mcid, cuts, new_mcid, expect_n=None, res=None, hint=None, span=None, state=None, cross=()):
    """ins: the page's instructions. fonts: the page's /Font resources. cuts: [(first, last), …], indexes of the run's
    characters, not overlapping. new_mcid(): the next free MCID on the page. expect_n: how many characters pdfplumber
    lists for this MCID; any other count of codes here refuses the run (the content changed since, or a code the two
    count differently).
    hint: where the run's BDC is expected (find_run). span: a list the run's (start, end) and the new instructions' length
    change are put in, for a caller that keeps BDC positions up to date.
    state: a dict a caller keeps per stream (round 21, apply.py's slowdown: every split scanned the stream from its first
    instruction, two or three times): the text-object depth and font in force just before this run's BDC, kept with the
    instructions returned, so the next split of the same list scans only from there. Used only when the list given is the
    one this call returned last time (`is`) and the run starts at or after the kept place; anything else scans from the
    start. The answer is the same either way: a split changes only what lies inside its run, and keeps every BT, ET, Tf,
    q and Q there.
    cross: indexes of cuts that may cross text objects (#180, #177: a word whose pieces and marked spaces the publisher
    draws in text objects of their own). Such a cut becomes one 'span' piece per text object it touches, each with the
    same cut index; any other cut across text objects is refused as before.
    Returns (new instructions, pieces) with pieces [(mcid, kind, cut index or None)], or raises Refuse."""
    n0 = len(ins)
    ins_given = ins
    ins = list(ins)
    se = find_run(ins, mcid, res, hint)
    if se is None:
        raise Refuse('the text is not drawn in the page content')
    start, end = se
    p0 = _props(ins[start], res)
    tag = ins[start].operands[0]
    if '/ActualText' in p0 or '/Alt' in p0:
        raise Refuse('the text has its own spoken text')
    kept = state.get('at') if state is not None and state.get('ins') is ins_given else None
    if kept is not None and kept[0] <= start:
        st = _scan_state(ins, kept[0], start, [kept[1], kept[2], list(kept[3])], fonts)
    else:
        st = _scan_state(ins, 0, start, [0, None, []], fonts)
    at_start = (start, st[0], st[1], tuple(st[2]))
    inside = st[0] > 0
    # 1–2. text-object segments and character-code units (with nested spoken-text groups)
    segs, units = _run_segs_units(ins, fonts, start, end, st, inside)
    # 3. pieces: every unit gets a piece number; cuts must sit between units of different groups, in one segment
    n = len(units)
    if expect_n is not None and n != expect_n:
        raise Refuse('the characters do not line up with the text')
    piece = [0] * n
    order = sorted(cuts)
    bounds = []  # (unit index where a piece starts, kind, cut index)
    prev_last = -1
    for ci, (f, l) in sorted(enumerate(cuts), key=lambda t: t[1]):
        if not (0 <= f <= l < n):
            raise Refuse('the characters do not line up with the text', ci)
        if f <= prev_last:
            raise Refuse('places overlap', ci)
        prev_last = l
        if units[f]['seg'] != units[l]['seg'] and ci not in cross:
            raise Refuse('the place crosses two text objects', ci)
        for at in (f, l + 1):
            if 0 < at < n and units[at]['group'] is not None and units[at]['group'] == units[at - 1]['group']:
                raise Refuse('a boundary falls inside a spoken-text span', ci)
        bounds.append((f, 'span', ci))
        bounds.append((l + 1, 'run', None))
    del order
    # piece boundaries: the cuts, and each new segment
    starts = {}
    for s in range(len(segs)):
        first_u = next((u for u in range(n) if units[u]['seg'] == s), None)
        if first_u is not None:
            starts.setdefault(first_u, ('run', None))
    for at, kind, ci in bounds:
        if at < n:
            starts[at] = (kind, ci)
    for ci in cross:  # a crossing cut: each text object it reaches past its first starts another piece of it
        if ci >= len(cuts):
            continue
        f, l = cuts[ci]
        for u in range(f + 1, l + 1):
            if units[u]['seg'] != units[u - 1]['seg']:
                starts[u] = ('span', ci)
    plist = []  # (first unit, kind, cut index)
    for at in sorted(starts):
        plist.append((at,) + starts[at])
    if not plist or plist[0][0] != 0:
        plist.insert(0, (0, 'run', None))
    # a 'run' piece with no units (a cut at the run's very end) disappears
    pieces = []
    for pi, (at, kind, ci) in enumerate(plist):
        nxt = plist[pi + 1][0] if pi + 1 < len(plist) else n
        if nxt <= at:
            continue
        for u in range(at, nxt):
            piece[u] = len(pieces)
        pieces.append([None, kind, ci, units[at]['seg']])
    if len(pieces) == 1 and pieces[0][1] == 'run':
        if span is not None:
            span[:] = [start, end, 0]
        if state is not None:
            state['ins'], state['at'] = ins, at_start
        return ins, [(mcid, 'run', None)]
    for k_, pc in enumerate(pieces):
        pc[0] = mcid if k_ == 0 else new_mcid()

    # 4. rewrite each segment: cut showing operators where the piece changes, and put marks between pieces
    def bdc(pc):
        if pc[1] == 'span':
            return I([pikepdf.Name.Span, pikepdf.Dictionary(MCID=pc[0])], Op('BDC'))
        drop = (
            ('/MCID',) if pc[0] == mcid else ('/MCID', '/E')
        )  # /E (the expansion of an abbreviation) stays on the first piece only
        return I(
            [tag, pikepdf.Dictionary({**{k: v for k, v in p0.items() if k not in drop}, '/MCID': pc[0]})], Op('BDC')
        )

    by_ins = {}
    for u, un in enumerate(units):
        by_ins.setdefault(un['i'], []).append(u)
    out = list(ins[:start]) if inside else list(ins[:start])

    def seg_body(s, a, z):
        res, cur = [], None
        first_u = next((u for u in range(n) if units[u]['seg'] == s), None)
        cur = piece[first_u] if first_u is not None else None
        if cur is None:
            return list(ins[a + 1 : z]), None
        res.append(bdc(pieces[cur]))
        j = a + 1
        while j < z:
            x = ins[j]
            op = str(x.operator)
            us = by_ins.get(j)
            if op in ('BDC', 'BMC') and j + 1 < z:
                # a nested spoken-text span: switch pieces before it when its first unit starts a new piece
                nu = next((by_ins[t][0] for t in range(j + 1, z) if t in by_ins), None)
                if nu is not None and piece[nu] != cur and all(units[t]['group'] is not None for t in [nu]):
                    res += [I([], Op('EMC')), bdc(pieces[piece[nu]])]
                    cur = piece[nu]
                res.append(x)
                j += 1
                continue
            if not us:
                res.append(x)
                j += 1
                continue
            if op == "'":
                res.append(I([], Op('T*')))
                x = I([x.operands[0]], Op('Tj'))
                op = 'Tj'
            if op == 'Tj':
                raw = bytes(x.operands[0])
                chunk = b''
                cp = piece[us[0]]
                if cp != cur:
                    res += [I([], Op('EMC')), bdc(pieces[cp])]
                    cur = cp
                for u in us:
                    if piece[u] != cur:
                        if chunk:
                            res.append(I([pikepdf.String(chunk)], Op('Tj')))
                        res += [I([], Op('EMC')), bdc(pieces[piece[u]])]
                        cur = piece[u]
                        chunk = b''
                    chunk += raw[units[u]['b0'] : units[u]['b1']]
                if chunk:
                    res.append(I([pikepdf.String(chunk)], Op('Tj')))
            else:  # TJ
                arr = list(x.operands[0])
                el, chunk = [], b''
                ue = {}
                for u in us:
                    ue.setdefault(units[u]['e'], []).append(u)
                cp = piece[us[0]]
                if cp != cur:
                    res += [I([], Op('EMC')), bdc(pieces[cp])]
                    cur = cp
                for e, y in enumerate(arr):
                    if not isinstance(y, pikepdf.String):
                        el.append(y)
                        continue
                    raw = bytes(y)
                    chunk = b''
                    for u in ue.get(e, []):
                        if piece[u] != cur:
                            if chunk:
                                el.append(pikepdf.String(chunk))
                            if any(isinstance(z_, pikepdf.String) and len(bytes(z_)) for z_ in el):
                                res.append(I([pikepdf.Array(el)], Op('TJ')))
                                res += [I([], Op('EMC')), bdc(pieces[piece[u]])]
                                el = []
                            else:  # only kerning numbers so far: they move to the next piece
                                res += [I([], Op('EMC')), bdc(pieces[piece[u]])]
                            cur = piece[u]
                            chunk = b''
                        chunk += raw[units[u]['b0'] : units[u]['b1']]
                    if chunk or not raw:
                        el.append(pikepdf.String(chunk))
                if el:
                    res.append(I([pikepdf.Array(el)], Op('TJ')))
            j += 1
        res.append(I([], Op('EMC')))
        return res, cur

    if inside:
        body, _ = seg_body(0, start, end)
        out += body
        out += ins[end + 1 :]
    else:
        j = start + 1
        for s, (a, z) in enumerate(segs):
            out += ins[j:a]  # state operators between text objects, now outside marked content
            out.append(ins[a])  # BT
            body, _ = seg_body(s, a, z)
            out += body
            out.append(ins[z])  # ET
            j = z + 1
        out += ins[j:end]
        out += ins[end + 1 :]
    if span is not None:
        span[:] = [start, end, len(out) - n0]
    if state is not None:
        state['ins'], state['at'] = out, at_start
    return out, [(pc[0], pc[1], pc[2]) for pc in pieces]
