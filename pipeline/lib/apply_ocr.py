"""apply_ocr.py: the hidden text of scanned pages: misread words given the reading that was approved for them.

    apply_ocr.setup(run)
    op_page_readings(run, spec)      a page's own reading, each word at its place
    op_ocr_corrections(run)          what a person typed beside the page image (APPLY_OCR_CORRECTIONS)
    now_cut(run, …), run_text_now(run, …)    a run's text after these steps, for the steps that read it later

lib/apply_ocrwrite.py writes what these steps decide (_write_fixes). lib/apply_ocrwords.py corrects each misread form that the work
order names, wherever it stands in the book, with the same writer.

The image of the page is never touched, and no text is written that nobody approved. review/ocrcover.py counts this file among
the code whose change ends the approval of a text it could now place differently.
"""

import bisect, collections, difflib, json, re, unicodedata
from typing import Any

import pikepdf

from lib import hidfont, ocrfix, ocrgap, ocrwords, opwords, pagereads, scripts, settings, tagfix
from lib.apply_fonts import _font_name
from lib.apply_ocrlayer import _decoder, _fit, _hidden, _ocr_font_map, _page_words, _respelled
from lib.apply_ocrwrite import _ocr_layout, _write_fixes
from lib.apply_run import ApplyRun, ok
from lib.apply_text import elem_gaptext, run_chars
from lib.apply_tree import TEXT_OPS, S, _parsed, all_elems, is_elem, kids, mapped, own_mcids, skey


def setup(run: ApplyRun) -> None:
    run._FORM_USES = None  # form objgen -> how many times a page draws it (_form_uses), counted once
    run._FONT_MAPS = {}  # font objgen -> its ToUnicode as {code: text} and back, with codes added
    # page objgen -> the original text of each operator rewritten in place
    run._REWRITTEN = collections.defaultdict(list)
    # page objgen -> [old text, new text] per operator rewritten, in drawing order
    run._REWRITES = collections.defaultdict(list)
    # page objgen -> [stream, MCID] of each of those operators' runs (review 10 F10), and True after them where the text is part
    # of a longer word of its run (#224: a word in pieces)
    run._REWRITE_AT = collections.defaultdict(list)
    # #215: per run (page, MCID), what the OCR rewrites and spoken-text fixes changed there, for the steps that read the run later:
    # the character codes added (+) or taken out (-) by a rewrite in place, the runs rewritten in place, and
    # [(old text, new text)] per operator changed (rewritten or spoken text)
    run._RUN_DELTA = collections.Counter()
    run._RUN_REWRITTEN = set()
    run._RUN_SUBS = collections.defaultdict(list)
    # #224: which of the source's characters each code of a run stands for, so that the language step still finds its places in a
    # run with corrected words: (page, MCID) -> [(first source character, last, the character now, or None where it is the
    # source's own)], or None: not known. A word the OCR missed stands for none: '\0' before its character
    run._RUN_MAP = {}
    # #224: the hidden font (lib/hidfont.py). An OCR layer not in OCRmyPDF's shape has no room in its own font for new letters, and
    # spoken text reaches few readers there: a corrected word is written in a blank font of the pipeline's own, at the old word's
    # place. vertical? -> the font's map; layer font -> its decoder
    run._HID, run._HID_DEC = {}, {}
    run._ADDED = collections.defaultdict(list)  # #215: page objgen -> [OCR word, words written in the gap after it]
    run._RW_KEYS = set()  # (container key, instruction index) rewritten in place by the last _write_fixes
    # why the last _write_fixes wrapped an operator in spoken text: 'draft', 'visible', 'font'
    run._SPAN_WHY = collections.Counter()
    # #224: (page objgen, container key) -> {instruction index: the source's text of an operator rewritten or added}
    run._SOURCE = {}
    # #224: as _SOURCE, for the stretches kept of an operator that was split: (its [old, new] in _REWRITES, that text's parts, the
    # list this stretch is in, its place there). A later step's change of it goes into the same pair, so verify has one pair a
    # source operator
    run._PAIR = {}
    # #119 4b: draft readings a person who reads the language approved on the OCR approval ("I read …"), as <page>:<sha256 of the
    # reading's exact text>, …; review/sessions.py reapply() passes them from the run's own record (review/ocr.py cjk_checked).
    # #227: a page number alone approves nothing, since the wording on a page can change after the approval
    run.CJK_CHECKED = collections.defaultdict(set)
    for x in settings.text('APPLY_CJK_CHECKED').split(','):
        page, _, sha = x.strip().partition(':')
        if page.isdigit() and re.fullmatch('[0-9a-f]{64}', sha):
            run.CJK_CHECKED[int(page)].add(sha)
    run.OCR_CORRECTED = set()  # pages whose correction was attached
    # #224: {page: {the number of each source character in the person's words: what the box held of its word that the person
    # left}}. The other words of such a page keep the AI's readings; a corrected page not named here (a correction with no
    # `start`) is the person's whole
    run.OCR_MINE = {}
    run.CORR_RUNS = set()  # #215: (page, MCID) runs whose words a person's correction changed


_drawn = lambda words: [(w, opwords.runs(p)) for w, p in words if p]


def places_read(run: ApplyRun) -> dict[int, list[dict[str, Any]]]:
    """{page: [place]}: the places of a word form that have a reading of their own (lib/ocrwords.py), a note number put back as for a form."""
    out = collections.defaultdict(list)
    for it in run.wo.get('ocr_places') or []:
        if not ocrwords.added_marks(it['text'], it['reads']):
            out[it['page']].append({**it, 'reads': pagereads.with_note(it['text'], it['reads'])})
    return out


# ================================================================== page readings: each OCR word on a Hawaiian page given its printed spelling at its own place


def _form_uses(run: ApplyRun):
    """How many times each form XObject is drawn from a page (by object), counted once per run."""
    if run._FORM_USES is None:
        run._FORM_USES = collections.Counter()
        for pg in run.pages:
            for ins in _parsed(run, pg):
                if str(ins.operator) == 'Do':
                    x = ((pg.obj.get('/Resources') or {}).get('/XObject') or {}).get(ins.operands[0])
                    if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form':
                        run._FORM_USES[x.objgen] += 1
    return run._FORM_USES


def _page_text_ops(run: ApplyRun, page, no_decoder=None, spanned=None, state=None, other=None):
    """The page's OCR text in drawing order: [(container, instruction index, text)] for each text-showing operator in
    tagged content (an MCID, not an artifact, not already in an ActualText span), and {container key: (container,
    instructions)}. A form XObject drawn from only this one place is followed (OCRmyPDF 17 draws each page's OCR layer
    in its own form, with its own MCIDs); a shared form is not, since a change there would show wherever it is drawn.
    spanned: a list that gets the operators already inside an ActualText span, in the same shape (to count, not change).
    state: a dict that gets {(container key, instruction index): (font, text render mode, horizontal scaling, MCID of its run,
    {fs, tc, tw: the font size, letter and word spacing; name: the font's resource name; res: the resources it is in})} per candidate.
    other: a list that gets the page's remaining text operators (decoration, untagged, already in a span), in the same shape."""
    conts, cand, decs = {}, [], {}

    def walk(c, ckey, res, depth, tr=0, tz=100.0, more=(0.0, 0.0, 0.0, None)):
        fs, tc, tw, fname = more
        fonts = (res.get('/Font') or {}) if res is not None else {}
        xobjs = (res.get('/XObject') or {}) if res is not None else {}
        ins_list = _parsed(run, c)
        conts[ckey] = (c, ins_list)
        stack, gs, cur, mcs = [], [], None, []
        for i, ins in enumerate(ins_list):
            op, ops = str(ins.operator), ins.operands
            if op == 'Tr' and ops:
                tr = int(ops[0])
            elif op == 'Tz' and ops:
                tz = float(ops[0])
            elif op == 'Tc' and ops:
                tc = float(ops[0])
            elif op == 'Tw' and ops:
                tw = float(ops[0])
            elif op == '"' and len(ops) > 2:
                tw, tc = float(ops[0]), float(ops[1])
            if op in ('BDC', 'BMC'):
                props = tagfix.bdc_props(ops, res) if op == 'BDC' else None  # a named property list too (review 04 H1)
                stack.append(
                    'art'
                    if str(ops[0]) == '/Artifact'
                    else 'at'
                    if props is not None and '/ActualText' in props
                    else 'mc'
                    if props is not None and '/MCID' in props
                    else 'x'
                )
                mcs.append(
                    int(props.MCID) if props is not None and '/MCID' in props and isinstance(props.MCID, int) else None
                )
            elif op == 'EMC':
                if stack:
                    stack.pop()
                if mcs:
                    mcs.pop()
            elif op == 'q':
                gs.append((cur, tr, tz, fs, tc, tw, fname))
            elif op == 'Q':
                if gs:
                    cur, tr, tz, fs, tc, tw, fname = gs.pop()
            elif op == 'Tf':
                cur = fonts.get(ops[0])
                fs, fname = float(ops[1]), str(ops[0])
            elif op == 'Do' and depth < 3 and 'art' not in stack and 'at' not in stack:
                x = xobjs.get(ops[0])
                if (
                    isinstance(x, pikepdf.Stream)
                    and str(x.get('/Subtype')) == '/Form'
                    and _form_uses(run)[x.objgen] == 1
                    and x.objgen not in conts
                ):
                    walk(x, x.objgen, x.get('/Resources') or res, depth + 1, tr, tz, (fs, tc, tw, fname))
            elif (
                op in TEXT_OPS
                and cur is not None
                and 'mc' in stack
                and 'art' not in stack
                and ('at' not in stack or spanned is not None)
            ):
                key = cur.objgen if cur.objgen != (0, 0) else id(cur)
                if key not in decs:
                    decs[key] = _decoder(cur)
                if decs[key] is None:
                    if no_decoder is not None:
                        no_decoder.add(_font_name(cur))
                    continue
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                (spanned if 'at' in stack else cand).append((ckey, i, ''.join(decs[key](bytes(s)) for s in strs)))
                if state is not None:
                    state[(ckey, i)] = (
                        cur,
                        tr,
                        tz,
                        next((m for m in reversed(mcs) if m is not None), None),
                        {'fs': fs, 'tc': tc, 'tw': tw, 'name': fname, 'res': res},
                    )
            elif other is not None and op in TEXT_OPS and cur is not None:
                key = cur.objgen if cur.objgen != (0, 0) else id(cur)
                if key not in decs:
                    decs[key] = _decoder(cur)
                strs = [ops[-1]] if op != 'TJ' else [y for y in ops[0] if isinstance(y, pikepdf.String)]
                if decs[key] is not None:
                    other.append((ckey, i, ''.join(decs[key](bytes(s)) for s in strs)))

    walk(page, 'page', page.obj.get('/Resources'), 0)
    return cand, conts


def now_cut(run: ApplyRun, pno, m, f, l):
    """(first, last) of the run's codes now for the source's characters f to l, a word cut in the middle taken whole, or None."""
    mp, rc = run._RUN_MAP[(pno, m)], run_chars(run, pno, m)
    f0, l0 = f, l
    while True:
        cut = [
            (lo, hi)
            for lo, hi, ch in mp
            if hi < len(rc) and (lo < f <= hi or lo <= l < hi) and not (ch or '').startswith('\0')
        ]
        if not cut:
            break
        f, l = min(f, *(x for x, _ in cut)), max(l, *(y for _, y in cut))
    for g in (''.join(c['text'] for c in rc[f:f0]).lstrip(), ''.join(c['text'] for c in rc[l0 + 1 : l + 1]).rstrip()):
        if any(ch.isalnum() for ch in g) and any(ch.isspace() for ch in g):
            return None
    us = [k for k, (lo, hi, _ch) in enumerate(mp) if lo >= f and hi <= l]
    return (us[0], us[-1]) if us and us[-1] - us[0] + 1 == len(us) else None


def now_chars(run: ApplyRun, pno, m):
    rc = run_chars(run, pno, m)
    return [rc[lo]['text'] if c is None else c.lstrip('\0') for lo, _hi, c in run._RUN_MAP[(pno, m)]]


def text_now(run: ApplyRun, pno, m, a, b):
    """The source's characters a to b of a run as the output has them."""
    g = now_cut(run, pno, m, a, b) if run._RUN_MAP.get((pno, m)) else None
    return (
        ''.join(now_chars(run, pno, m)[g[0] : g[1] + 1])
        if g
        else ''.join(c['text'] for c in run_chars(run, pno, m)[a : b + 1])
    )


def run_text_now(run: ApplyRun, pno, m, text):
    """The run's text as a reader now gets it: text (its characters as read from the source) with each operator's change
    made (#215: bookmarks follow a person's correction and the AI's page reading)."""
    at = 0  # #224: in drawing order, so a short piece ("a") is found at its own place
    for sub in run._RUN_SUBS.get((pno, m), []):
        if sub is None:
            at = 0
            continue
        old, new = sub
        o, n = old.strip(), new.strip()
        if o and o in text:
            j = text.find(o, at)
            j = text.find(o) if j < 0 else j
            if new[-1:] == ' ' and not text[j + len(o) : j + len(o) + 1].isspace():
                n += ' '  # the space written after a word on its side (_write_fixes)
            text = text[:j] + n + text[j + len(o) :]
            at = j + len(n)
        elif not o or len(run._RUN_SUBS[(pno, m)]) == 1:
            text = new
            at = 0
    return text


def _text_units(m, text):
    """text's glyph widths (1/1000 em) in the OCR font m, as _encode would write it, without adding any code."""
    out = 0.0
    for ch in text:
        if ch in m['rev']:
            out += m['widths'].get(m['rev'][ch], m['dw'])
            continue
        base = unicodedata.normalize('NFD', ch)[0]
        out += m['widths'].get(m['rev'][base], m['dw']) if base in m['rev'] and base != ch else m['dw']
    return out


def _gap_after(run: ApplyRun, page, conts, cand, ci, st, text, lays):
    """#215: the gap the OCR left after candidate ci's word on its line, wide enough for text (lib/ocrgap), or (None, why).
    The word must be invisible text apply.py can write: in its own OCR font (_ocr_font_map) or in the hidden font (_hidden, #224: across
    the page only); lays caches each container's layout."""
    ckey, i, _t = cand[ci]
    f, tr, _tz = (tuple(st.get((ckey, i)) or (None, 0, 100.0)))[:3]
    m = _ocr_font_map(run, f) if tr == 3 and str(conts[ckey][1][i].operator) == 'Tj' else None
    hid = _hidden(run, conts[ckey][1][i], st.get((ckey, i))) if m is None else None
    if m is None and (hid is None or hid[1]):
        return None, "its font can't be written"
    j = next((cand[k][1] for k in range(ci + 1, len(cand)) if cand[k][0] == ckey and cand[k][2].strip()), None)
    if j is None:
        return None, 'no word after it on the line'
    lay = _ocr_layout(run, page, conts, ckey, lays)
    g, why = ocrgap.gap(lay, i, j, _text_units(m, text) if m else hidfont.units(text))
    if g:
        g.update(a=lay[i]['tlm'][0], fs=lay[i]['fs'], tc=lay[i]['tc'])
    return g, why


def _ocr_places(run: ApplyRun, L, cand, page, conts, lays):
    """#227: one OCR line's words with their places, as cjkocr.stretches takes them: [(text, x0, x1, type size)], None where the layout
    doesn't know the place or the text matrix turns the line. An upright line OCRmyPDF turned with cm has its places down the column."""
    out = []
    for ci in L:
        ckey, i, t = cand[ci]
        g = _ocr_layout(run, page, conts, ckey, lays).get(i)
        out.append(
            (t.strip(), g['x0'], g['x1'], g['fs'] * g['tlm'][0])
            if g and not g['skew']
            else (t.strip(), None, None, None)
        )
    return out


HAW_SHARE, HAW_MIN = 0.6, 3  # a line or element is Hawaiian when 60% of its words, and at least 3, have Hawaiian shape
HAW_BLOCKS = {
    'P',
    'H',
    'H1',
    'H2',
    'H3',
    'H4',
    'H5',
    'H6',
    'LI',
    'LBody',
    'Lbl',
    'TD',
    'TH',
    'Caption',
    'BlockQuote',
    'Quote',
    'Note',
    'Span',
}


def haw_elements(run: ApplyRun, pnos, readings=None):
    """L6 of 03 (#118): on scanned pages read whole by the AI (page readings, Hawaiian pages), the local rule tags a whole
    element haw when most of its words (60%, at least 3) have Hawaiian shape (lib/ocrwords.hawaiian_shape) and one of
    them is not in the English list (SCOWL lists ka, hale, wahine), as langcands's run rule: one /Lang on the element (a P,
    a list item, a cell), never a Span per word. Elements with a /Lang already, or in a Hawaiian document, are left alone.
    The letter guard (review 08, H2): an element with any word outside the English list that uses a letter Hawaiian lacks
    (te, fiefia, whare: Māori, Tongan, Samoan …) is not tagged. Reads the OCR text, with each word the page reading
    changed read as the reading has it (readings: {page: {OCR word: reading}}), so an OCR misreading such as rnaikai does
    not trip the guard. Each element tagged is listed (log['haw_elements']['elements']) for the Hawaiian reader."""
    from lib import ocrwords, langcands

    out = {'pages': sorted(pnos), 'tagged': 0, 'ruled_out': 0, 'elements': []}
    run.log['haw_elements'] = out
    if not pnos or str(run.pdf.Root.get('/Lang') or '').lower().startswith('haw'):
        return
    readings = readings or {}
    for n, _par in all_elems(run):
        if mapped(run, S(n)) not in HAW_BLOCKS or '/Lang' in n or any(is_elem(run, k) for k in kids(run, n)):
            continue
        pg = run.eff_pg.get(n.objgen)
        own = own_mcids(run, n, pg)
        if not own or any(p not in pnos for p, _ in own):
            continue
        fix = readings.get(pg) or {}
        words = [
            fix.get(c, c)
            for c in (re.sub(r"^[^\w‘’ʻ']+|[^\w‘’ʻ']+$", '', w) for w in elem_gaptext(run, n).split())
            if len(c) >= 2 and any(ch.isalpha() for ch in c)
        ]
        haw = [w for w in words if ocrwords.hawaiian_shape(w)]
        if len(haw) >= HAW_MIN and len(haw) >= HAW_SHARE * len(words) and any(not langcands.in_english(w) for w in haw):
            bad = [w for w in words if ocrwords.not_hawaiian_letters(w)]
            if bad:
                out['ruled_out'] += 1
                continue
            n.Lang = pikepdf.String('haw')
            out['tagged'] += 1
            # verify.py finds the element again by its marked content
            out['elements'].append(
                {
                    'page': pg,
                    'type': mapped(run, S(n)),
                    'words': len(words),
                    'hawaiian': len(haw),
                    'text': ' '.join(words[:12]),
                    'keys': [[p, m] for p, m in own],
                }
            )
    if out['tagged']:
        ok(run, 'Hawaiian lines on page-read pages tagged haw (whole element)', out['tagged'])


def _ocr_lines(cand, conts):
    """The page's OCR text operators grouped into lines: OCRmyPDF writes each line as its own text object (BT … ET), so a
    line is the candidates between one BT and the next, in drawing order. -> [[candidate index, …], …]."""
    bts = {ck: [i for i, x in enumerate(ins) if str(x.operator) == 'BT'] for ck, (_, ins) in conts.items()}
    lines = collections.OrderedDict()
    for ci, (ckey, idx, _t) in enumerate(cand):
        lines.setdefault((ckey, bisect.bisect_right(bts.get(ckey) or [], idx) - 1), []).append(ci)
    return list(lines.values())


def _line_sizes(lines, cand, conts):
    """The font size each OCR line is drawn at (OCRmyPDF sets it from Tesseract's line height): the last Tf before the
    line's first word, within its text object. None where none is found."""
    out = []
    for L in lines:
        ckey, idx, _t = cand[L[0]]
        ins = conts[ckey][1]
        size = None
        for i in range(idx, -1, -1):
            op = str(ins[i].operator)
            if op == 'Tf' and len(ins[i].operands) > 1:
                try:
                    size = float(ins[i].operands[1])
                except (TypeError, ValueError):
                    size = None
                break
            if op == 'BT':
                break
        out.append(size)
    return out


def cjk_checked_draft(run: ApplyRun, it, page, cand, conts, lines, st):
    """#119 4b: a draft page (too few lines matched) whose reading a person who reads the language approved on the OCR
    approval (CJK_CHECKED: exactly this wording). Attached as spoken text, never as a replacement for the OCR text: the reading's lines are
    spread over the OCR's lines in order, as evenly as their counts allow; each OCR line's first word is wrapped in an
    ActualText span carrying its share, and the line's other words in spans of a single space, so a screen reader reads
    the approved text in order near where it is printed. The OCR text, its fonts and the page image stay as they were."""
    rl = [x.strip() for x in it['text'].split('\n') if x.strip()]
    share_of = collections.defaultdict(list)
    for i, x in enumerate(rl):
        share_of[min(len(lines) - 1, i * len(lines) // len(rl))].append(x)
    wrap = collections.defaultdict(dict)
    changes, at = [], []
    for li, L in enumerate(lines):
        new = ' '.join(share_of.get(li) or [])
        for k, ci in enumerate(L):
            ckey, idx, t = cand[ci]
            nw = new if k == 0 else ''
            if nw == t.strip():
                continue
            wrap[ckey][idx] = (nw + ' ') if nw else ' '
            changes.append([t.strip(), nw])
            at.append([li, 'draft'])
    n_rw, n_sp = _write_fixes(run, page, conts, wrap, st, spans=True) if wrap else (0, 0)
    if changes:
        ok(run, 'CJK page readings: a reading approved by a person attached as spoken text', len(changes))
    return {
        'checked_draft': True,
        'changed': len(changes),
        'operators': n_rw + n_sp,
        'rewritten': n_rw,
        'spans': n_sp,
        **_word_list(changes, at, cand, lines),
    }


def _word_list(changes, at, cand, lines, also=()):
    """#227: every OCR word a CJK reading replaced or took out, none left off: changes [[OCR word, what is read instead], …], changed_at
    [[OCR line number, why], …] in the same order (replaced, blanked, furigana, draft), and those lines' OCR text, with that of the lines in
    also. For the list a person compares with the page (review/ocr.py cjk_removed). Only recorded: nothing in the PDF depends on it."""
    named = sorted({a for a, _ in at} | set(also))
    return {
        'changes': changes,
        **({'changed_at': at} if changes else {}),
        **({'ocr_lines': {str(li): ''.join(cand[ci][2] for ci in lines[li]).strip() for li in named}} if named else {}),
    }


def cjk_page_reading(run: ApplyRun, it, page):
    """#119: a CJK page's AI reading (read_pages.py, kind cjk) matched to the page's OCR lines (lib/cjkocr.align_page:
    order kept, each pair similar enough); each matched line's reading is split over the line's OCR words by character
    alignment (cjkocr.split_line) and written into each word's hidden text (_write_fixes: rewritten in place, else an
    ActualText span). A word the reading has no characters for keeps a single space. A page where too few lines match
    (cjkocr.MATCH_MIN: a map, a newspaper, lines the OCR never found) is left as it was: its reading is a draft for a
    person who reads the language. The page image never changes.
    #227: each result says how many of the reading's Chinese, Japanese and Korean characters the finished page doesn't hold
    (cjkocr.unplaced: reading_chars, unplaced, unplaced_lines): a reading line with no OCR line, characters a word kept out.
    Counting only: nothing is written for it, it makes no page a draft and it asks for no approval.
    An OCR line across two columns takes more than one line of the reading (cjkocr.side_by_side): parts lists [OCR line, the reading line's
    number, words] for each stretch, parts_text [the OCR's text of those words, what they read now] in the same order, kept_elsewhere_list
    [OCR line, word] for each word that stays, its characters written nowhere else. A person compares them with the page (review/ocr.py)."""
    from lib import cjkocr

    st, other = {}, []
    cand, conts = _page_text_ops(run, page, state=st, other=other)
    # #224: the operators with a person's words, left as they are; given: what the reading has for them
    held, given = (set(), {})
    if it['page'] in run.OCR_MINE:
        st_, sp_ = {}, []
        cand_, conts_ = _page_text_ops(run, page, state=st_, spanned=sp_)
        wcs = ocrfix.flow_words(run.PL.pages[it['page'] - 1].chars)
        words_, loose_, done_ = _page_words(run, it['page'], wcs, cand_, conts_, st_, sp_)
        held = _persons(run, it['page'], wcs, words_, loose_, done_, cand_ + sp_, conts_, st_)[1]
    # the reading is paired with the OCR's own words, a person's or not: paired with the person's, their neighbour's characters could go to theirs
    own = {ci: cand[ci][2] for ci in held if ci < len(cand)}
    cand = [(ck, i, done_.get(ci, t) if ci in own else t) for ci, (ck, i, t) in enumerate(cand)]
    added = {ci for ci in own if not cand[ci][2]}  # words the OCR missed
    lines = [L for L in ([ci for ci in L if ci not in added] for L in _ocr_lines(cand, conts)) if L]
    beside = [''.join(other[k][2] for k in L) for L in _ocr_lines(other, conts)] + [own[ci] for ci in sorted(added)]
    texts = [''.join(cand[ci][2] for ci in L) for L in lines]
    where = {}
    read, unused, share = cjkocr.align_page(texts, it['text'], where=where)
    r = {
        'page': it['page'],
        'kind': 'cjk',
        'lines': len(lines),
        'matched': len(read),
        'share': round(share, 3),
        'unused_lines': len(unused),
    }

    def missing(pieces, now):  # pieces: page_words'; now(ci): a word's finished text
        paired = collections.defaultdict(str)
        for li, ix, n, _new in pieces:
            # added to: a part's line can also be paired with an OCR line whose words can't take it
            paired[n] += ''.join(now(lines[li][k]) for k in ix)
        n, gone, rows = cjkocr.unplaced(
            it['text'], paired, [''.join(map(now, L)) for li, L in enumerate(lines) if li not in read] + beside
        )
        return {'reading_chars': n, 'unplaced': gone, **({'unplaced_lines': rows} if rows else {})}

    draft, sha = not lines or share < cjkocr.MATCH_MIN, cjkocr.reading_sha(it['text'])
    if draft and it['page'] in run.OCR_MINE:
        return None  # nothing of it is attached: the page has the person's text
    if lines and draft and sha in run.CJK_CHECKED.get(it['page'], ()):
        # the whole reading is attached
        return {
            **r,
            'reading_sha256': sha,
            **cjk_checked_draft(run, it, page, cand, conts, lines, st),
            'reading_chars': len(cjkocr.letters(it['text'])),
            'unplaced': 0,
        }
    if draft:  # other_wording: a reading of this page is approved, but not this one; not_attached: this one is, and the page has nothing to carry it
        ok_ = run.CJK_CHECKED.get(it['page']) or ()
        as_paired = [(li, range(len(lines[li])), where[li], None) for li in read]
        return {
            **r,
            'draft': True,
            **(
                {'reading_sha256': sha, 'not_attached': 'no OCR words'}
                if sha in ok_
                else {'other_wording': True}
                if ok_
                else {}
            ),
            'changed': 0,
            'operators': 0,
            'rewritten': 0,
            'spans': 0,
            'changes': [],
            **missing(as_paired, lambda ci: cand[ci][2]),
        }
    wrap = collections.defaultdict(dict)
    changes, at, n_chars, n_ais, skipped_latin, kept_mixed = [], [], 0, 0, 0, []
    lays = {}
    places = [_ocr_places(run, L, cand, page, conts, lays) for L in lines]
    pieces, parts, kept = cjkocr.page_words(places, read, where, it['text'])
    kept_words = [[li, places[li][k][0]] for li in read for k in sorted(kept.get(li, ()))]
    source = it['text'].split('\n')
    for li, ix, n, new in pieces:
        L = [lines[li][k] for k in ix]
        words = [cand[ci][2] for ci in L]
        reading = source[n].strip()
        cores = [w.strip() for w in words]
        # each word keeps its own trailing space: dropping it where the reading has none (two OCR boxes of one printed word)
        # made pdfium drop characters whose box overlaps the next word's (measured on a real OCRmyPDF layer, 2026-11-22)
        for ci, w, core, nw in zip(L, words, cores, new):
            if nw == core:
                continue
            # a person's; what the AI changed in it and the person left is still the AI's, and listed as such
            if ci in held:
                given[ci] = nw
                ais = _left_of(core, nw, own[ci].strip()) if ci in own else []
                changes += ais
                at += [[li, 'replaced'] for _ in ais]
                n_chars += sum(cjkocr.lev(a, b) for a, b in ais)
                n_ais += bool(ais)
                continue
            # only CJK words: the reading's other words (quotes straightened, Markdown asterisks, a quote read as a note number:
            # Sample T38) keep the OCR text, never AI-written Latin
            if not (cjkocr.CJK.search(core) or cjkocr.CJK.search(nw)):
                skipped_latin += 1
                continue
            # review 10 F4, 12 F15: inside a CJK word, only its CJK characters change ("“Tang唐”", "首都3" keep their quotes and
            # digits)
            if not cjkocr.keeps_print(core, nw, line=reading):
                kept_mixed.append([core, nw])
                continue
            ckey, idx, _t = cand[ci]
            wrap[ckey][idx] = (nw + (' ' if w.endswith(' ') else '')) or ' '
            changes.append([core, nw])
            at.append([li, 'replaced' if nw else 'blanked'])
            n_chars += cjkocr.lev(core, nw)
    # furigana the OCR read as its own line (much smaller type, mostly kana) and the reading left out: blanked, so a screen
    # reader doesn't read the word twice (今日きょう). Only on a page whose reading was attached; logged like every rewrite.
    sizes = _line_sizes(lines, cand, conts)
    known = sorted(x for x in sizes if x)
    med = known[len(known) // 2] if known else None
    ruby = 0
    for li, L in enumerate(lines):
        if li in read or not med or not sizes[li]:
            continue
        if cjkocr.is_ruby(texts[li], sizes[li], med):
            ruby += 1
            for ci in L:
                ckey, idx, t = cand[ci]
                if t.strip() and ci not in held:
                    wrap[ckey][idx] = ' '
                    changes.append([t.strip(), ''])
                    at.append([li, 'furigana'])
    now = lambda ci: own[ci] if ci in own else (wrap.get(cand[ci][0]) or {}).get(cand[ci][1], cand[ci][2])
    # a person settled those words: the reading isn't short of them
    lost = missing(pieces, lambda ci: given.get(ci, cand[ci][2]) if ci in own else now(ci))
    recovered = [[li, n, ix] for li, xs in sorted(parts.items()) for ix, n in xs]
    whole = lambda li, ix, read_as: ' '.join(''.join(read_as(lines[li][k]) for k in ix).split())
    n_rw, n_sp = _write_fixes(run, page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}) if wrap else (0, 0)
    if changes:
        ok(run, 'CJK page readings: printed text written into the OCR text', len(changes))
    return {
        **r,
        'changed': len(changes),
        'chars_changed': n_chars,
        'furigana_lines': ruby,
        'operators': n_rw + n_sp,
        'rewritten': n_rw,
        'spans': n_sp,
        'latin_kept': skipped_latin,
        **({'corrected_by_person': len(given) - n_ais} if len(given) > n_ais else {}),
        **({'cjk_words_kept': len(kept_mixed), 'cjk_words_kept_list': kept_mixed} if kept_mixed else {}),
        **(
            {
                'parts': [[li, n, len(ix)] for li, n, ix in recovered],
                'parts_text': [[whole(li, ix, lambda ci: cand[ci][2]), whole(li, ix, now)] for li, _n, ix in recovered],
            }
            if recovered
            else {}
        ),
        **({'kept_elsewhere': len(kept_words), 'kept_elsewhere_list': kept_words} if kept_words else {}),
        **lost,
        **_word_list(changes, at, cand, lines, also=[x[0] for x in recovered + kept_words]),
    }


# ================================================================== #210: a person's corrections of a page's OCR text
# Typed beside the page image on the review page (review/ocr.py record_correction) and named by APPLY_OCR_CORRECTIONS:
# the run's _intake/intake.json (its review.ocr_corrections), or a list of {page, text, base}. Not part of the work order.
# the marked run an operator stands in, as a character names it (mcs, mcid)
_run_of = lambda op, conts, st: (None if op[0] == 'page' else skey(conts[op[0]][0]), st[op[:2]][3])


def _persons(run: ApplyRun, pno, wcs, words, loose, done, ops, conts, st):
    """#224: what a person's correction settled on a page: ([(the words of it the person left as the box had them,) for each word of wcs that is the person's, else False], the operators that hold one).
    wcs: the page's words as lists of its characters; words, loose, done: what _page_words made of them; ops: cand, then sp."""
    if pno not in run.OCR_CORRECTED:
        return [False] * len(wcs), set()
    if pno not in run.OCR_MINE:
        return [False] * len(wcs), set(done)
    cs = run.PL.pages[pno - 1].chars
    mine = {id(cs[i]): (left,) for i, left in run.OCR_MINE[pno].items()}
    runs_ = {(cs[i].get('mcs'), cs[i]['mcid']) for i in run.OCR_MINE[pno]}
    is_ = [next((mine[id(c)] for c in w if id(c) in mine), False) for w in wcs]
    return is_, (
        {k for f, (_w, p) in zip(is_, words) if f and p for _ch, k, _x in p}
        | {k for k, s in done.items() if not s}  # words added: no source text
        | {k for k in loose if _run_of(ops[k], conts, st) in runs_}
    )


def _left_of(ocr, read, now):
    """What an AI reading changed in an OCR word that a person then changed as well, where the AI's letters still stand in it: [[the OCR's letters, the AI's]]."""
    edits = lambda b: {
        (i1, i2): b[j1:j2]
        for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ocr, b, autojunk=False).get_opcodes()
        if t != 'equal'
    }
    if now == read:
        return [[ocr, read]] if ocr != read else []
    x = edits(now)
    return [[ocr[i1:i2], t] for (i1, i2), t in edits(read).items() if t and i2 > i1 and x.get((i1, i2)) == t]


def _bare_span(word: str) -> tuple[int, int]:
    """Where a word begins and ends without its outer punctuation."""
    return re.match(r'^\W*(.*?)\W*$', word, re.S).span(1)


def _left_words(run: ApplyRun, pno, cand, conts, st, sp):
    """#224: a page's words, for the AI's reading of it, on a page a person corrected in part or whose text isn't its operators' in order: ([(the word without its outer punctuation, [(operator,
    start, end), …], what _persons says of it)], loose, _drawn's words with their punctuation). A word the reading can't change has no operators; it stays in its place among the others."""
    chars_ = lambda pg: run.PL.pages[pg - 1].chars
    ops = cand + list(sp)
    wcs = list(ocrwords.words(chars_(pno), chars_))
    words, loose, done = _page_words(run, pno, wcs, cand, conts, st, sp)
    is_, held = _persons(run, pno, wcs, words, loose, done, ops, conts, st)
    out = []

    def put(w, f, rs, key_):
        out.append((key_, (w, [] if f or any(k >= len(cand) or k in done for k, *_ in rs) else rs, f)))

    for n, (f, (w, p)) in enumerate(zip(is_, words)):
        if p:
            a, b = _bare_span(w)
            if b > a:
                key_ = (str(ops[p[0][1]][0]), ops[p[0][1]][1], p[0][2]) if loose else n
                put(w[a:b], f, opwords.runs(p[a:b]), key_)
    for k in loose:  # a run that can't be followed letter by letter: its operators' own words, in their place
        for m in re.finditer(r'\S+', ops[k][2]):
            a, b = _bare_span(m.group(0))
            if b > a:
                key_ = (str(ops[k][0]), ops[k][1], m.start())
                put(m.group(0)[a:b], k in held, [(k, m.start() + a, m.start() + b)], key_)
    return [x for _k, x in sorted(out, key=lambda x: x[0])], loose, _drawn(words)


def _ocr_corrections(run: ApplyRun):
    p = settings.text('APPLY_OCR_CORRECTIONS')
    if not p:
        return []
    d = json.load(open(p, encoding='utf-8'))
    xs = (
        d
        if isinstance(d, list)
        else ((d.get('review') or {}).get('ocr_corrections') or [])
        if isinstance(d, dict)
        else []
    )
    return sorted(
        (
            x
            for x in xs
            if isinstance(x, dict)
            and isinstance(x.get('page'), int)
            and not isinstance(x.get('page'), bool)
            and 1 <= x['page'] <= len(run.pages)
            and isinstance(x.get('text'), str)
            and x['text'].strip()
        ),
        key=lambda x: x['page'],
    )


CORR_WHY = {  # why a page's correction was not attached (log `reason`): each page is told its own
    'no_text': 'the page has no tagged OCR text',
    'other_text': "the page's OCR text is not the text the correction was made from",
    'not_ocr_text': 'a change falls on text that is no OCR word here, such as a running head or a page number that is hidden from screen readers',
    'not_certain': "a changed word can't be matched to one word of the page's OCR text with certainty, so nothing is written on the page",
    'not_followed': "the letters of the page's OCR text can't be followed to the text operators that draw them",
}
CORR_DO = {  # and what can help (#224: "corrects it again" can't, when the page is refused each time)
    'no_text': 'the correction is removed on the review page: the page has nothing it can be attached to',
    'other_text': 'a person checks the page against the scan and corrects it again from the text it has now',
    'not_ocr_text': 'a person corrects the page again and leaves the text that is hidden as it was',
    'not_certain': 'a person opens the correction again, puts back the word the review page names and saves the rest',
    'not_followed': 'correcting it again does not help: the correction is removed on the review page, and the page listed as one to repair outside the pipeline',
}


def _chars_beside(cs: list[dict[str, Any]], op: Any, conts: dict[Any, Any], st: dict[Any, Any]) -> list[dict[str, Any]]:
    """The page's characters (cs) that stand in the same marked run as a text operator."""
    return [c for c in cs if (c.get('mcs'), c.get('mcid')) == _run_of(op, conts, st)]


def _without_gone(run: ApplyRun, item: dict, at: list, cand: list, conts: dict) -> tuple[str, str, list[str]]:
    """A saved correction without the AI readings that are gone: ocrfix.withdrawn's (start, text, unsure). at: op_ocr_corrections' OCR words."""
    readings = [
        x
        for x in run.wo.get('page_readings') or []
        if isinstance(x, dict) and x.get('page') == item['page'] and isinstance(x.get('text'), str)
    ]
    lines, places, layouts = [], [], {}
    if any(x.get('kind') == 'cjk' for x in readings):
        lines = _ocr_lines(cand, conts)
        places = [_ocr_places(run, line, cand, run.pages[item['page'] - 1], conts, layouts) for line in lines]
    old, their_chars = [word for _runs, word, _chars in at], [chars for _runs, _word, chars in at]
    single = ocrwords.single_readings(their_chars, places_read(run).get(item['page'], []))
    now = ocrfix.readings_now(
        old,
        [runs for runs, _word, _chars in at],
        readings,
        ocrfix.forms_now(run.wo.get('ocr_words')),
        [text for _key, _index, text in cand],
        lines,
        places,
        {n: (p['text'], p['reads']) for n, p in single.items()},
        ocrwords.quoted_words(old, their_chars),
    )
    return ocrfix.withdrawn(old, item['start'], item['text'], now)


def op_ocr_corrections(run: ApplyRun, _spec=None):
    """Each correction is a page's text as a person typed it from the scan. The page's OCR words (its characters' words as
    the review page's editor has them, each followed to the operators that draw it, one or several: _page_words, #224) are
    aligned with the corrected words (lib/ocrfix.plan): a word both have is left alone, and each text operator whose words
    changed gets its share of the corrected words (a word taken out: a single space, so it is not read). #215: written into the
    OCR text itself (_write_fixes: an OCRmyPDF layer's word at the same width; #224: any other layer's in the hidden font, in the
    old word's place), however long it is, as the AI's page readings are (#49), so search, selection, copying and every reader
    give the person's words too. Only visible text, and a font whose letters can't be followed, is wrapped in
    /Span <</ActualText (…)>> BDC … EMC instead (log spans_why). The page image and the tag tree stay as they were. Runs before the
    headings' spoken text (op_actual_text corrects it from these words), the page readings and OCR words. #224: the box starts from
    the finished PDF's text, the AI's readings in it, saved as `start`; only what differs from it is the person's (ocrfix.from_start,
    OCR_MINE; kept_ocr: the words set back to the OCR's own spelling), and the AI's steps have the page's other words. With no
    `start` (an older correction, a page with an approved draft) the whole page is the person's and its reading isn't attached. A
    page whose OCR words are not the text the correction was made from (lib/ocrfix.stale) is left as it was, and deferred.
    Words the OCR missed (lib/ocrfix.parts: added after an OCR word, Patrick's answer 2 to 01-builder-proposal): where the
    OCR left a gap for them on the line (lib/ocrgap), they are written in it as hidden text of their own, inside the word
    before's marked content, so search highlights them where they are printed (log missed_in_gaps); with no such gap they
    stay in the word before's share, written into its width (log missed_off_print: their highlight is that word's)."""
    items = _ocr_corrections(run)
    if not items:
        return
    res = []
    for it in items:
        page = run.pages[it['page'] - 1]
        r = {
            'page': it['page'],
            'reviewer': it.get('reviewer'),
            'date': it.get('date'),
            'text_sha256': ocrfix.sha(it['text']),
            'base_sha256': ocrfix.sha(it.get('base')),
            **({'start_sha256': ocrfix.sha(it['start'])} if it.get('start') else {}),
        }
        st, sp = {}, []
        cand, conts = _page_text_ops(run, page, spanned=sp, state=st)
        cs = run.PL.pages[it['page'] - 1].chars
        wcs = ocrfix.flow_words(cs)
        words, loose, _done = _page_words(run, it['page'], wcs, cand, conts, st, sp)
        whose = [(w, p, x) for (w, p), x in zip(words, wcs) if p and all(k < len(cand) for _ch, k, _x in p)]
        words = [x[:2] for x in whose]
        # #224: the page's words as the person saw them, each with its piece in every operator that draws it and its characters; an operator
        # that can't be followed letter by letter gives its own words, in its place among them, with the characters of its whole run
        at = sorted(
            [(opwords.runs(p), w, x) for w, p, x in whose]
            + [
                ([(k, m.start(), m.end())], m.group(0), _chars_beside(cs, cand[k], conts, st))
                for k in sorted(loose)
                if k < len(cand)
                for m in re.finditer(r'\S+', cand[k][2])
            ],
            key=lambda x: x[0][0][:2],
        )
        old = [w for _, w, _x in at]
        if not old:
            res.append({**r, 'attached': False, 'reason': 'no_text', 'why': CORR_WHY['no_text']})
            continue
        if ocrfix.stale(old, ocrfix.words(it.get('base'))):
            c = 'not_followed' if any(k < len(cand) for k in loose) else 'other_text'
            res.append({**r, 'attached': False, 'reason': c, 'why': CORR_WHY[c]})
            continue
        if it.get('start'):  # #224: an AI reading rejected since is in neither text
            # and one changed since stands there as it is now
            started, corrected, unsure = _without_gone(run, it, at, cand, conts)
            if unsure:  # it can't be told whether the word beside the person's is still the AI's
                res.append(
                    {**r, 'attached': False, 'reason': 'not_certain', 'why': CORR_WHY['not_certain'], 'word': unsure[0]}
                )
                continue
            if (started, corrected) != (it['start'], it['text']):
                r['readings_gone'] = {'start': started, 'text': corrected}
                it = {**it, 'start': started, 'text': corrected}
        start = ocrfix.words(it.get('start'))
        mine = ()
        no = []
        if start:
            # #224: only what differs from the text the box started with is the person's
            planned, mine = ocrfix.from_start(old, start, ocrfix.words(it['text']), no) or (None, ())
        else:
            planned = ocrfix.parts_change(old, ocrfix.words(it.get('base')), ocrfix.words(it['text']))
        # a change on words apply meets as no OCR word, or on one whose OCR word isn't certain (#224: word, as
        # the box showed it)
        if planned is None:
            c, word = no or ('not_ocr_text', '')
            res.append({**r, 'attached': False, 'reason': c, 'why': CORR_WHY[c], **({'word': word} if word else {})})
            continue
        # words the person set back to the OCR's own spelling: the AI's readings leave them alone
        kept_ocr = [at[n][1] for n in sorted(mine) if planned[n][0] == [at[n][1]]]
        whole = collections.Counter()
        for rs, w, _x in at:
            whole[rs[0][0]] += len(w) if len(rs) == 1 else 0
        # operators holding more than whole words
        in_pieces = {k for rs, _w, _x in at for k, *_ in rs if whole[k] != len(''.join(cand[k][2].split()))}
        per, own, added, last = collections.defaultdict(list), collections.defaultdict(list), {}, {}
        missed = collections.Counter()
        of = collections.defaultdict(list)
        for n, ((rs, w, _x), (share, add)) in enumerate(zip(at, planned)):
            # an operator of whole words takes its words' shares together; one that holds a piece, word by word
            u = rs[0][0] if rs[0][0] not in in_pieces else (n,)
            per[u].extend(share)
            own[u].append(w)
            last[u] = n
            missed[u] += len(add)
            of[u].append([*rs[0][1:], w, share])
            if add:
                added[u] = (n, add)
        # subs: each operator's new text; fine: the same word by word, so the hidden font takes only the words that change (_fit)
        subs, fine, changes, adds, lays = collections.defaultdict(list), collections.defaultdict(list), [], {}, {}
        in_gap, off_print, no_gap = [], [], collections.Counter()
        for u in sorted(per, key=lambda u: last[u]):
            rs = at[u[0]][0] if isinstance(u, tuple) else [(u, 0, len(cand[u][2]))]
            ci, _x, end = rs[-1]
            ckey, i, t = cand[ci]
            share = per[u]
            full = ' '.join(share)
            was = ' '.join(own[u])
            typed = share  # all of it: the part before a gap is taken from share below
            ad = added.get(u)
            # #215: words the OCR missed after this word: in the gap it left, if any
            if ad and ad[0] == last[u] and not t[end:].strip():
                sep = ' ' if t[-1:].isspace() else ''
                g, why = _gap_after(run, page, conts, cand, ci, st, ' '.join(ad[1]) + sep, lays)
                if g:
                    adds[(ckey, i)] = {**g, 'text': ' '.join(ad[1]) + sep}
                    share = share[: len(share) - len(ad[1])]
                    in_gap.append([was, ' '.join(ad[1])])
                    missed[u] -= len(ad[1])
                    of[u][-1][3] = of[u][-1][3][: len(of[u][-1][3]) - len(ad[1])]
                else:
                    no_gap[why] += 1
            new = ' '.join(share)
            if full == was:
                continue
            # 268r F2: a word the OCR set letter by letter, with no space in its own text ("T h e"), typed the same way, is one word: verify.py took it for words run together
            spaced = not isinstance(u, tuple) and ocrfix.letter_by_letter(own[u], typed, cand[u][2])
            changes.append([was, ''.join(typed) if spaced else full])
            run.CORR_RUNS.update(
                (it['page'], m) for m in ((st.get(cand[k][:2]) or (None,) * 4)[3] for k, *_ in rs) if m is not None
            )
            if new == was:
                continue  # only words added after it, in the gap
            if isinstance(u, tuple):
                was_ = [cand[k][2][a:b] for k, a, b in rs]
                parts = (opwords.share_out(was_, new) if new else None) or [new] + [''] * (len(rs) - 1)
                # #224: letters shared over pieces of very different size read with a space inside: the whole word in its first piece, a Chinese or Japanese line letter by letter
                if any(not 1 / 1.5 <= len(s_) / (b - a) <= 1.5 for (k, a, b), s_ in zip(rs, parts)):
                    parts = (opwords.share_line(was_, new) if new and scripts.CJK.search(new) else None) or [new] + [
                        ''
                    ] * (len(rs) - 1)
                for (k, a, b), s_ in zip(rs, parts):
                    subs[k].append((a, b, s_))
                    fine[k].append((a, b, s_))
            else:
                # " Period": its own space before the word stays (161r)
                subs[u].append(
                    (len(t) - len(t.lstrip()), end, new + (' ' if t[-1:].isspace() else '')) if new else (0, end, ' ')
                )
                fine[u] = (
                    [(a, b if s_ else b + (t[b : b + 1].isspace()), ' '.join(s_)) for a, b, w, s_ in of[u] if s_ != [w]]
                    if new
                    else [(0, end, ' ')]
                )
            # more words than it read: words the OCR missed, or a run of them it read as fewer. One word it ran together, split again, is neither (#224)
            if (
                missed[u]
                or len(share) > len(own[u])
                and difflib.SequenceMatcher(None, ''.join(own[u]), ''.join(share), autojunk=False).ratio() < 0.75
            ):
                off_print.append(((ckey, i), [was, new]))
        wrap = _respelled(run, cand, conts, st, subs, words, loose)
        olds = {(ckey, i): t for ckey, i, t in cand}
        n_rw, n_sp = (
            _write_fixes(run, page, conts, wrap, st, olds=olds, adds=adds, fit=_fit(cand, fine, _drawn(words)))
            if (wrap or adds)
            else (0, 0)
        )
        # rewritten into the word's width: its highlight is the word's
        off_print = [x for k, x in off_print if k in run._RW_KEYS]
        run.OCR_CORRECTED.add(it['page'])
        if start:
            ids = {id(c): [w for w in planned[n][0] if w in start] for n in mine for c in at[n][2]}
            run.OCR_MINE[it['page']] = {i: ids[id(c)] for i, c in enumerate(cs) if id(c) in ids}
        res.append(
            {
                **r,
                'attached': True,
                'changed': len(changes),
                'operators': n_rw + n_sp,
                'rewritten': n_rw,
                'spans': n_sp,
                **({'ai_kept': True} if start else {}),
                **({'kept_ocr': kept_ocr} if kept_ocr else {}),
                **({'spans_why': dict(run._SPAN_WHY)} if n_sp else {}),
                **({'missed_in_gaps': len(in_gap), 'missed_words': in_gap} if in_gap else {}),
                **(
                    {'missed_off_print': len(off_print), 'off_print_words': off_print, 'no_gap': dict(no_gap)}
                    if off_print
                    else {}
                ),
                'changes': changes,
            }
        )
        if n_rw:
            ok(run, 'OCR text corrected by a person: written into the OCR text', n_rw)
        if n_sp:
            ok(run, 'OCR text corrected by a person: attached as spoken text', n_sp)
        if in_gap:
            ok(
                run,
                'OCR text corrected by a person: missed words written in the gap the OCR left',
                sum(len(x[1].split()) for x in in_gap),
            )
    run.log['ocr_corrections'] = {'pages': res}
    left = [x['page'] for x in res if not x['attached']]
    if left:
        why = [
            (f'{w} (PDF {{}}): {CORR_DO[c]}', [x['page'] for x in res if not x['attached'] and x['reason'] == c])
            for c, w in CORR_WHY.items()
        ]
        run.log['deferred'].append(
            {
                'what': f'{len(left)} correction{"" if len(left) == 1 else "s"} of the OCR text by a person not attached',
                'why': '; '.join(w.format(', '.join(map(str, ps))) for w, ps in why if ps),
                'pages': left,
            }
        )


def op_page_readings(run: ApplyRun, spec):
    """Each item is a whole-page AI reading of a scanned page (read_pages.py, issue #49): {page, text}. The page's OCR
    words (_page_text_ops) are paired with the reading's words in order (lib/pagereads.py); an OCR word whose reading
    differs only by its marks, or by a misreading ocr_words would also accept, gets that reading. Each changed operator
    is rewritten in the OCR text or, where it can't be, wrapped in /Span <</ActualText (…)>> BDC … EMC with its own text
    respelled (_write_fixes). Per place, not per form: na and nā are both right, each where the page prints it. Runs before
    ocr_words, which leaves operators already in a span alone. On a page a person corrected (#210), the words that are the
    person's stay as they left them and the reading has the others (#224: OCR_MINE, counted as corrected_by_person). A correction
    made before the box started from the finished text is the person's whole page: its reading is not attached, nor is a draft
    of any corrected page (log ocr_corrections.page_readings_not_attached)."""
    items = [
        it
        for it in spec or []
        if isinstance(it, dict) and isinstance(it.get('page'), int) and 1 <= it['page'] <= len(run.pages)
    ]
    not_attached = {it['page'] for it in items if it['page'] in run.OCR_CORRECTED and it['page'] not in run.OCR_MINE}
    items = [it for it in items if it['page'] not in not_attached]
    res, read_as = [], {}
    for it in items:
        page = run.pages[it['page'] - 1]
        mine = it['page'] in run.OCR_MINE
        persons, loose, whole = {}, (), []
        if it.get('kind') == 'cjk':
            r = cjk_page_reading(run, it, page)
            if r is None:
                not_attached.add(it['page'])
            else:
                res.append(r)
            continue
        st, sp = {}, []
        cand, conts = _page_text_ops(run, page, state=st, spanned=sp)
        # every word of the page's OCR text: (core, [(candidate index, start, end)]). Words as the audit has them, so one that
        # several operators write is one word (#227); where the two don't hold the same characters, letter by letter (#224), as on
        # a page a person corrected: the reading then reaches the same words with a correction and without
        chars_ = lambda pg: run.PL.pages[pg - 1].chars
        words = (
            None
            if mine
            else pagereads.op_words(
                [t for _, _, t in cand],
                (''.join(c['text'] for c in w) for w in pagereads.ocrwords.words(chars_(it['page']), chars_)),
                whole,
            )
        )
        if words is None:  # #224: the words a person corrected or set back are theirs; the reading has the others
            words, loose, whole = _left_words(run, it['page'], cand, conts, st, sp)
            persons = {n: w[2] for n, w in enumerate(words) if w[2]}
            words = [w[:2] for w in words]
        # #227: on a page read for a passage, that passage's words only
        changes, n, slip = pagereads.word_changes([w[0] for w in words], it)
        by_cand = collections.defaultdict(list)
        before = {y[:2]: x for _w, rs in whole for x, y in zip(rs, rs[1:])}  # the run of its word before each run
        for wi, reading in list(changes.items()):
            if not words[wi][1]:
                if isinstance(persons.get(wi), tuple) and reading in map(pagereads.ocrwords.core, persons[wi][0]):
                    continue  # a word was added beside it: the reading is there, and the AI's
                k_ = 'corrected_by_person' if wi in persons else 'split_left'
                del changes[wi]
                n['changed'] -= 1
                n[k_] = n.get(k_, 0) + 1
                continue
            parts = pagereads.split_reading([cand[ci][2][a:b] for ci, a, b in words[wi][1]], reading)
            if parts is None:
                del changes[wi]
                n['changed'] -= 1
                n['split_left'] = n.get('split_left', 0) + 1
                continue  # its letters don't fit the operators
            for (ci, a, b), part in zip(words[wi][1], parts):
                if part.startswith(pagereads.ocrwords.OKINA) and cand[ci][2][max(0, a - 1) : a] in tuple(
                    pagereads.OKINA_LIKE
                ):
                    a -= 1  # the OCR's quote mark was the ʻokina the reading now has: ‘o → ʻo, never ‘ʻo
                # #224: the mark drawn by the operator before the word's
                elif part.startswith(pagereads.ocrwords.OKINA) and (ci, a) in before:
                    k, _x, y = before[ci, a]
                    if k < len(cand) and cand[k][2][y - 1 : y] in tuple(pagereads.OKINA_LIKE):
                        by_cand[k].append((y - 1, y, ''))
                by_cand[ci].append((a, b, part))
        drawn = [(w, [(None, ci, a) for ci, a, _b in ps]) for w, ps in words if ps]
        # container key -> {instruction index: ActualText}
        wrap = _respelled(run, cand, conts, st, by_cand, drawn, loose)
        # its words here are without their punctuation; where a word begins and ends in the text is the whole word's (#224: a layer that parts
        # its words by moving the pen has no space there, and they ran together)
        n_rw, n_sp = _write_fixes(
            run, page, conts, wrap, st, olds={(ck, i): t for ck, i, t in cand}, fit=_fit(cand, by_cand, whole)
        )
        examples = [[words[wi][0], r] for wi, r in sorted(changes.items())]
        res.append(
            {
                'page': it['page'],
                **n,
                'operators': n_rw + n_sp,
                'rewritten': n_rw,
                'spans': n_sp,
                **({'spans_why': dict(run._SPAN_WHY)} if n_sp else {}),
                'changes': examples,
                **({'okina_slip': slip} if slip else {}),
            }
        )
        read_as[it['page']] = {words[wi][0]: r for wi, r in changes.items()}
        if n['changed']:
            ok(run, 'page readings: printed spelling written into the OCR text', n['changed'])
    run.log['page_readings'] = res
    if not_attached:
        run.log.setdefault('ocr_corrections', {'pages': []})['page_readings_not_attached'] = sorted(not_attached)
    haw_elements(run, {r['page'] for r in res if r.get('kind') != 'cjk'}, read_as)
    haw_ = [r for r in res if r.get('kind') != 'cjk']
    cjk_ = [r for r in res if r.get('kind') == 'cjk' and not r.get('draft')]
    drafts = [r for r in res if r.get('kind') == 'cjk' and r.get('draft')]
    if haw_:
        run.log['deferred'].append(
            {
                'what': f'{len(haw_)} pages read by the AI',
                'why': 'AI text is a draft: a person who reads Hawaiian checks each page against the scan before the book ships',
                'pages': [r['page'] for r in haw_],
            }
        )
    if cjk_:
        run.log['deferred'].append(
            {
                'what': f'{len(cjk_)} CJK pages read by the AI',
                'why': 'AI text is a draft: a person who reads the language checks each page against the scan before the book ships',
                'pages': [r['page'] for r in cjk_],
            }
        )
    part = [r for r in cjk_ if r.get('unplaced')]
    if part:
        run.log['deferred'].append(
            {
                'what': f'Characters of AI readings not placed ({len(part)} page{"" if len(part) == 1 else "s"})',
                'why': "part of the AI's reading could not be placed in these pages' OCR text, so a screen reader doesn't read it: "
                + '; '.join(
                    f'PDF {r["page"]}, {r["unplaced"]} of {r["reading_chars"]} Chinese, Japanese or Korean characters'
                    for r in part
                ),
                'pages': [r['page'] for r in part],
            }
        )
    if drafts:
        run.log['deferred'].append(
            {
                'what': f'CJK OCR: needs a person ({len(drafts)} pages)',
                'why': "the AI's reading of these pages did not match the OCR's lines (a map, a newspaper, lines the OCR missed): "
                'it is kept as a draft, not attached; a person who reads the language checks the page against the scan',
                'pages': [r['page'] for r in drafts],
            }
        )
        other = [r['page'] for r in drafts if r.get('other_wording')]
        if other:  # #227: the approval was of other wording
            run.log['deferred'].append(
                {
                    'what': f'Changed AI readings waiting for approval ({len(other)} page{"" if len(other) == 1 else "s"})',
                    'why': 'the wording of this reading changed after a person approved it, so it is not attached: a person who reads '
                    'the language approves the new wording in the review page\'s "OCR Text" section',
                    'pages': other,
                }
            )
        bare = [r['page'] for r in drafts if r.get('not_attached')]
        if bare:  # #227 (38c): the approved wording itself, with no OCR word on the page to carry it
            run.log['deferred'].append(
                {
                    'what': f'Approved AI readings that could not be attached ({len(bare)} page{"" if len(bare) == 1 else "s"})',
                    'why': 'OCR found no words on this page, so there is nothing to attach the approved reading to, and another try gives the same '
                    'result: choose "Leave it out" in the review page\'s "OCR Text" section. A screen reader doesn\'t read this page\'s '
                    'text until a person adds it to the PDF',
                    'pages': bare,
                }
            )
    if run.CJK_CHECKED:
        # #227: the approved wordings this apply was given
        run.log['cjk_checked'] = sorted(
            (f'{p}:{s}' for p, ss in run.CJK_CHECKED.items() for s in ss), key=lambda x: (int(x.split(':')[0]), x)
        )
