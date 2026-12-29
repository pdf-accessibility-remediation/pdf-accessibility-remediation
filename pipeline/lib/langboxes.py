"""lib/langboxes.py: the review copy's boxes (#143 (Review page: open the PDF in Acrobat at a word form, with tag boxes on
all word forms)). Never writes the PDF it reads: a box is drawn only into a copy (write_copy).

    from lib import langboxes as LB
    res = LB.from_tags(tagged_pdf, input_pdf, places, doc_lang)   # boxes around every element with its own language,
                                                                  #   and the check of each place against the tags (flags)
    res = LB.from_places(input_pdf, places)                       # before the tags exist: dashed boxes at the places
    LB.write_copy(base_pdf, out, res, form_key=…, page=…, …)       # the copy, with a Square annotation per box

places: {form key: {'form': text, 'lang': the tag the form gets, 'rows': [(page, [(mcid, first, last), …]), …]}}.

The rules (review 03 M3, L1, §2):
- a box surrounds an element's content, one rectangle per line, as Acrobat's tag box does: the element's own marked
  content and its child elements', every run keyed by (page, stream, MCID), the stream being the form an /MCR's /Stm
  names (lib/plumb_fix's `mcs` on pdfplumber's characters);
- only elements with their own /Lang that differs from the document's in language or script (a region alone, en-GB in
  an en-US book, gets no box), and only the outermost of nested elements in the same language;
- a character's language is the innermost /Lang over it, a /Lang in its run's marks overriding the elements' (review 02,
  H1); a place is covered when each of its characters, found in the tagged PDF by text and order on its line or within
  0.25 pt, white space left out, has the form's language (the full tag, case ignored);
- coordinates: pdfplumber measures from the MediaBox's top-left corner after the page's /Rotate; they are turned back
  into the page's user space. A page whose MediaBox doesn't start at 0 0 gets no boxes (counted).
"""

import os, re, hashlib, collections, datetime
from collections.abc import Callable
from typing import Any
import pikepdf
from lib import linkalts, pikeloops  # noqa: F401

PAD = 1.0  # points around each line's characters
TOL = 0.25  # points: a character found again in another file of the same page


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def lang_key(tag):
    """(language, script), lower case, the region left out: en-GB and en-US are one; ja and ja-Latn are not."""
    parts = re.split(r'[-_]', str(tag or '').strip().lower())
    return parts[0], next((p for p in parts[1:] if len(p) == 4 and p.isalpha()), '')


def same_tag(a, b):
    return str(a or '').strip().lower() == str(b or '').strip().lower()


def frame(page):
    """(width, height, rotate, usable) of a page: the MediaBox's size, /Rotate, and whether it starts at 0 0 (L1)."""
    n, mb, rot = page.obj, None, 0
    for _ in range(30):
        if n is None:
            break
        if mb is None and '/MediaBox' in n:
            mb = [float(x) for x in n.MediaBox]
        if '/Rotate' in n and rot == 0:
            rot = int(n.Rotate) % 360
        n = n.get('/Parent')
    mb = mb or [0, 0, 612, 792]
    return mb[2] - mb[0], mb[3] - mb[1], rot, abs(mb[0]) < 0.01 and abs(mb[1]) < 0.01


def to_user(box, fr):
    """pdfplumber's (x0, top, x1, bottom) to the page's user space [x0, y0, x1, y1] (an annotation's /Rect)."""
    x0, top, x1, bottom = box
    W, H, rot, _ok = fr
    if rot == 90:
        return [top, x0, bottom, x1]
    if rot == 180:
        return [W - x1, top, W - x0, bottom]
    if rot == 270:
        return [W - bottom, H - x1, W - top, H - x0]
    return [x0, H - bottom, x1, H - top]


def line_boxes(chars, fr=None):
    """One rectangle per line around the characters, white space left out, padded: in the page's user space when fr (the
    page's frame) is given, else in pdfplumber's. Lines are found in user space, where the text stands upright whatever
    the page's /Rotate."""
    cs = [c for c in chars if c['text'].strip()]
    boxes = [
        (
            to_user((c['x0'], c['top'], c['x1'], c['bottom']), fr) if fr else [c['x0'], c['top'], c['x1'], c['bottom']],
            max(float(c.get('size') or 0), 1.0),
        )
        for c in cs
    ]
    lines = []
    for b, em in sorted(boxes, key=lambda t: ((t[0][1] + t[0][3]) / 2, t[0][0])):
        mid = (b[1] + b[3]) / 2
        for ln in lines:
            if abs(ln['mid'] - mid) <= em / 2:
                ln['bs'].append(b)
                break
        else:
            lines.append({'mid': mid, 'bs': [b]})
    return [
        [
            min(b[0] for b in ln['bs']) - PAD,
            min(b[1] for b in ln['bs']) - PAD,
            max(b[2] for b in ln['bs']) + PAD,
            max(b[3] for b in ln['bs']) + PAD,
        ]
        for ln in lines
    ]


def parent_tree(pdf):
    """{key: entry} of the file's tag-tree index."""
    out = {}

    def walk(node, d=0):
        if d > 40 or node is None:
            return
        if '/Nums' in node:
            a = node.Nums
            for i in range(0, len(a), 2):
                out[int(a[i])] = a[i + 1]
        for k in node.get('/Kids') or []:
            walk(k, d + 1)

    st = pdf.Root.get('/StructTreeRoot')
    if st is not None and '/ParentTree' in st:
        walk(st.ParentTree)
    return out


def _elements(pdf, twice: set | None = None):
    """{(page, stream objnum or None, MCID): element}, {element objgen: parent element or None}, from one walk of the tree.
    twice: a set that gets the objgen of each element met again."""
    pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pdf.pages)}
    st = pdf.Root.get('/StructTreeRoot')
    own, par = {}, {}
    if st is None:
        return own, par
    k0 = st.get('/K')
    ks0 = list(k0) if isinstance(k0, pikepdf.Array) else ([k0] if k0 is not None else [])
    stack = [(k, None, None) for k in ks0]
    seen = set()
    while stack:
        n, p, pg = stack.pop()
        if not isinstance(n, pikepdf.Dictionary) or '/S' not in n:
            continue
        if n.objgen in seen:
            if twice is not None:
                twice.add(n.objgen)
            continue
        seen.add(n.objgen)
        par[n.objgen] = p
        if '/Pg' in n and n.Pg.objgen in pidx:
            pg = pidx[n.Pg.objgen]
        k = n.get('/K')
        ks = list(k) if isinstance(k, pikepdf.Array) else ([k] if k is not None else [])
        for x in ks:
            if isinstance(x, int):
                own[(pg, None, int(x))] = n
            elif isinstance(x, pikepdf.Dictionary) and str(x.get('/Type')) == '/MCR' and '/MCID' in x:
                p_ = pidx.get(x.Pg.objgen, pg) if '/Pg' in x else pg
                stm = x.get('/Stm')
                own[(p_, stm.objgen[0] if isinstance(stm, pikepdf.Stream) else None, int(x.MCID))] = n
            elif isinstance(x, pikepdf.Dictionary) and '/S' in x:
                stack.append((x, n, pg))
    return own, par


HEADINGS = {'/H1', '/H2', '/H3', '/H4', '/H5', '/H6'}


def _links_to_ask(own: dict, par: dict, mapped: Callable[[str], str]) -> list[Any]:
    """The Link tags above a run whose alt text has a form that can go (linkalts.suspect)."""
    links, seen = {}, set()
    for tag in own.values():
        while tag is not None and tag.objgen not in seen:
            seen.add(tag.objgen)
            if '/Alt' in tag and mapped(str(tag.get('/S'))) == '/Link' and linkalts.suspect(str(tag.Alt)):
                links[tag.objgen] = tag
            tag = par.get(tag.objgen)
    return list(links.values())


def _page_above(tag: Any, par: dict, page_numbers: dict) -> int | None:
    """The page a tag has from the tags above it."""
    for _ in range(200):
        tag = par.get(tag.objgen) if tag is not None else None
        if tag is None:
            return None
        if '/Pg' in tag and tag.Pg.objgen in page_numbers:
            return page_numbers[tag.Pg.objgen]
    return None


def _run_key(kid: Any, page: int | None, page_numbers: dict) -> tuple | None:
    """(page, form or None, MCID) of a kid that is no tag, as _elements() and _chars() name it."""
    if isinstance(kid, int):
        return page, None, int(kid)
    if not isinstance(kid, pikepdf.Dictionary) or str(kid.get('/Type')) != '/MCR' or '/MCID' not in kid:
        return None
    if '/Pg' in kid:
        page = page_numbers.get(kid.Pg.objgen, page)
    form = kid.get('/Stm')
    return page, form.objgen[0] if isinstance(form, pikepdf.Stream) else None, int(kid.MCID)


def _alts_that_go(
    pdf_path: str, pdf: pikepdf.Pdf, own: dict, par: dict, twice: set, mapped: Callable[[str], str]
) -> set[tuple[int, int]]:
    """The links (objgens) whose alt text apply.py takes away at the end of its run, so that their words are read and can get a language tag:
    linkalts.why_it_goes(), as apply.py asks it (#227, 304r). The pages of the links it is asked about are read once, for their print, but not for
    "link object": it goes whenever the link prints a word, and only runs with a word in them are asked about here. (A book can have such links on
    every page, and reading them all took most of a minute.) twice: tags met more than once in the tag tree."""
    links = [link for link in _links_to_ask(own, par, mapped) if link.objgen not in twice]
    if not links:
        return set()
    page_numbers = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
    pages, runs = set(), collections.defaultdict(list)

    def page_of(tag: Any, above: int | None) -> int | None:
        return page_numbers.get(tag.Pg.objgen, above) if '/Pg' in tag else above

    def run_of(kid: Any, page: int | None) -> tuple | None:
        return _run_key(kid, page, page_numbers)

    def only_its_page(run: tuple) -> list[dict[str, Any]]:
        pages.add(run[0])
        return []

    asked = [(link, _page_above(link, par, page_numbers)) for link in links]
    for link, page in asked:
        if not linkalts.placeholder(str(link.Alt)):
            linkalts.speech(link, page, linkalts.Reader(page_of, run_of, only_its_page))
    for page, chars in (_chars(pdf_path, pages) if pages else {}).items():
        for char in chars:
            runs[page, char.get('mcs'), char.get('mcid')].append(char)
    reader = linkalts.Reader(page_of, run_of, runs.__getitem__)
    a_word = linkalts.Reader(page_of, run_of, lambda _run: [{'text': 'word', 'x0': 0, 'top': 0}])
    return {
        link.objgen
        for link, page in asked
        if linkalts.why_it_goes(link, page, a_word if linkalts.placeholder(str(link.Alt)) else reader)
    }


def untaggable_runs(pdf_path, add_spoken=None):
    """Review 25 E: {(page, MCID): (why, heading)} for every run of pdf_path that a language tag can't reach: under an element
    with its own spoken (or alt) text (apply.py's SPOKEN_WHY; heading True when that element is H1-H6 or a role mapped to
    one), or inside a Figure or Formula. add_spoken: {element objgen 'N G': role or None} that will get spoken text (the
    work order's actual_text, before a result exists). A Span's own spoken text (a line-end hyphen's) covers part of a run
    and is not counted. A run's first piece keeps its MCID through the executor's splits, so the input's (page, MCID)
    finds it in the result."""
    from lib import langreq

    if not pdf_path or not os.path.isfile(pdf_path):
        return {}
    add = {tuple(int(x) for x in str(k).split()): v for k, v in (add_spoken or {}).items() if len(str(k).split()) == 2}
    out = {}
    with pikepdf.open(pdf_path) as pdf:
        twice = set()
        own, par = _elements(pdf, twice)
        st = pdf.Root.get('/StructTreeRoot')
        rm = st.get('/RoleMap') if st is not None else None

        def mapped(s):
            for _ in range(10):
                if (
                    s in HEADINGS
                    or s in ('/Figure', '/Formula')
                    or not isinstance(rm, pikepdf.Dictionary)
                    or s not in rm
                ):
                    return s
                s = str(rm[s])
            return s

        goes = _alts_that_go(pdf_path, pdf, own, par, twice, mapped)  # links whose words are read once apply.py is done
        owner = {}  # element objgen -> (why, heading), or None (nothing above it hides a tag)
        for (pg, stm, m), e in own.items():
            if pg is None or (pg, m) in out:
                continue
            path, n, hit = [], e, None
            for _ in range(200):
                if n is None:
                    break
                if n.objgen in owner:
                    hit = owner[n.objgen]
                    break
                path.append(n.objgen)
                role = mapped(str(n.get('/S')))
                if n.objgen in add:
                    hit = (langreq.SPOKEN_WHY, (mapped(add[n.objgen]) if add[n.objgen] else role) in HEADINGS)
                    break
                if ('/ActualText' in n or '/Alt' in n and n.objgen not in goes) and role != '/Span':
                    hit = (langreq.SPOKEN_WHY, role in HEADINGS)
                    break
                if role in ('/Figure', '/Formula'):
                    hit = (f'inside a {role[1:]}', False)
                    break
                n = par.get(n.objgen)
            for og in path:
                owner[og] = hit
            if hit is not None:
                out[(pg, m)] = hit
    return out


def spoken_runs(pdf_path):
    """Round 40: {(page, MCID): heading or not} for the runs under spoken text (untaggable_runs, spoken text only)."""
    from lib import langreq

    return {k: v[1] for k, v in untaggable_runs(pdf_path).items() if v[0] == langreq.SPOKEN_WHY}


def spoken_roles(pdf_path, keys):
    """Round 40: spoken_runs() for the given (page, MCID) runs only; a run not found is left out (worded as text)."""
    keys = {(p, m) for p, m in keys or () if isinstance(p, int) and isinstance(m, int)}
    if not keys:
        return {}
    return {k: v for k, v in spoken_runs(pdf_path).items() if k in keys}


def _marks_langs(pdf, pages):
    """{(page, stream objnum or None, MCID): the /Lang in that run's own marks}, from each page's content and the forms
    it draws directly."""
    from lib import tagfix

    out = {}
    for pno in pages:
        page = pdf.pages[pno - 1]
        res = page.obj.get('/Resources') or {}

        def scan(ins, rs, key):
            for x in ins:
                if str(x.operator) != 'BDC':
                    continue
                pr = tagfix.bdc_props(x.operands, rs)
                if isinstance(pr, pikepdf.Dictionary) and '/MCID' in pr and '/Lang' in pr:
                    out[(pno, key, int(pr.MCID))] = str(pr.Lang)

        try:
            scan(pikepdf.parse_content_stream(page), res, None)
        except Exception:
            pass
        for x in (res.get('/XObject') or {}).values() if isinstance(res, pikepdf.Dictionary) else []:
            if isinstance(x, pikepdf.Stream) and str(x.get('/Subtype')) == '/Form':
                try:
                    scan(pikepdf.parse_content_stream(x), x.get('/Resources') or res, x.objgen[0])
                except Exception:
                    pass
    return out


def _chars(path, pages):
    """{page: [chars]} for the given pages, with pdfplumber (lib/plumb_fix's `mcs` on each)."""
    from lib import plumb_fix  # noqa: F401
    import pdfplumber

    out = {}
    with pdfplumber.open(path) as pl:
        for pno in sorted(pages):
            if 1 <= pno <= len(pl.pages):
                p = pl.pages[pno - 1]
                out[pno] = [
                    {k: c.get(k) for k in ('text', 'x0', 'x1', 'top', 'bottom', 'size', 'mcid', 'mcs')} for c in p.chars
                ]
                p.close()
    return out


def _place_chars(chars, segs):
    """The characters of one place on its page's input characters, or None when an MCID is drawn in two streams."""
    out = []
    for m, a, b in segs:
        run = [c for c in chars if c.get('mcid') == m]
        if len({c.get('mcs') for c in run}) > 1 or b >= len(run):
            return None
        out += run[a : b + 1]
    return out


def _places_pages(places):
    return {pg for p in places.values() for pg, _s in p['rows']}


def from_places(input_pdf, places, rects=None, pages=None, lock=None):
    """Before the tags exist: a dashed box per recorded place, on the input PDF. {'pages': {page: [{form, lang, rects,
    kind}]}, 'not_shown': {form key: places}, 'skipped_pages': [...], 'dashed': True}
    rects (#176 round 14, review 13 M1): a dict the caller keeps for this input PDF (its sha256), {(page, segments):
    rectangles or None} and the pages' frames, filled as places are first boxed: the input never changes, so after a
    change of choices only places never boxed before (an added word form) read the page's characters again.
    pages: box only the places on these pages (a page link's copy: the clicked page and its neighbours).
    lock (review 17 M1): the caller's lock for rects, held only while the dict is read or written, never while the
    page's characters are read, so a page link isn't kept waiting by the whole book's first build. Two callers may then
    read the same page at once; the second store writes the same rectangles."""
    import contextlib

    held = lock if lock is not None else contextlib.nullcontext()
    rects = {} if rects is None else rects
    rows = [
        (key, pg, tuple(tuple(x) for x in segs))
        for key, p in places.items()
        for pg, segs in p['rows']
        if not pages or pg in pages
    ]
    with held:
        frames0 = dict(rects.setdefault('_frames', {}))
        todo = {pg for _k, pg, sg in rows if (pg, sg) not in rects}
        known = {(pg, sg): rects[(pg, sg)] for _k, pg, sg in rows if (pg, sg) in rects}
    new_frames, new = {}, {}
    if todo:
        with pikepdf.open(input_pdf) as pdf:
            for p_ in todo - set(frames0):
                if 1 <= p_ <= len(pdf.pages):
                    new_frames[p_] = frame(pdf.pages[p_ - 1])
        frames = {**frames0, **new_frames}
        chars = _chars(input_pdf, todo)
        for _k, pg, sg in rows:
            if (pg, sg) in known or (pg, sg) in new:
                continue
            fr = frames.get(pg)
            if fr is None or not fr[3]:
                new[(pg, sg)] = 'skipped'
                continue
            cs = _place_chars(chars.get(pg, []), [list(x) for x in sg])
            new[(pg, sg)] = line_boxes(cs, fr) if cs else None
        with held:
            rects['_frames'].update(new_frames)
            rects.update(new)
    got = {**known, **new}
    out, not_shown, skipped = collections.defaultdict(list), collections.Counter(), set()
    for key, pg, sg in rows:
        r = got.get((pg, sg))
        if r == 'skipped':
            skipped.add(pg)
            not_shown[key] += 1
            continue
        if not r:
            not_shown[key] += 1
            continue
        out[pg].append({'form': key, 'lang': places[key].get('lang'), 'kind': 'form', 'rects': r})
    return {
        'pages': dict(out),
        'not_shown': dict(not_shown),
        'skipped_pages': sorted(skipped),
        'dashed': True,
        'flags': {},
    }


def from_tags(tagged_pdf, input_pdf, places, doc_lang=None):
    """Boxes from the tag tree of tagged_pdf (a draft, or the current result), and the check of each place (read on
    input_pdf) against the language its characters carry there."""
    with pikepdf.open(tagged_pdf) as pdf:
        doc_lang = doc_lang or str(pdf.Root.get('/Lang') or '')
        own, par = _elements(pdf)

        def chain(e):
            out = []
            while e is not None and len(out) < 60:
                out.append(e)
                e = par.get(e.objgen)
            return out

        el_lang, spoken = {}, set()
        pages_with = set()
        for k, e in own.items():
            for x in chain(e):
                if x.objgen not in el_lang:
                    el_lang[x.objgen] = str(x.Lang) if '/Lang' in x else None
                    if '/ActualText' in x or '/Alt' in x:
                        spoken.add(x.objgen)  # round 18: read in place of its words
                if el_lang[x.objgen]:
                    pages_with.add(k[0])
        need = pages_with | _places_pages(places)
        frames = {p: frame(pdf.pages[p - 1]) for p in need if 1 <= p <= len(pdf.pages)}
        marks = _marks_langs(pdf, need)
        chain_of = {k: [x.objgen for x in chain(e)] for k, e in own.items() if k[0] in need}
    tchars = _chars(tagged_pdf, need)
    ichars = _chars(input_pdf, need) if input_pdf else {}  # once: the places' pages and the boxes' pages
    dkey = lang_key(doc_lang)

    def inner_lang(c, pno):
        k = (pno, c.get('mcs'), c.get('mcid'))
        if c.get('mcid') is None:
            return doc_lang
        if k in marks:
            return marks[k]
        for og in chain_of.get(k, ()):
            if el_lang.get(og):
                return el_lang[og]
        return doc_lang

    # boxes: per element with its own language (not the document's, region aside), the outermost of a nested same language
    boxes, skipped = collections.defaultdict(list), set()
    elem_chars = collections.defaultdict(list)
    for pno, cs in tchars.items():
        for c in cs:
            if c.get('mcid') is None or not c['text'].strip():
                continue
            ch = chain_of.get((pno, c.get('mcs'), c['mcid']), [])
            last = None
            for og in reversed(ch):  # outermost first
                lg = el_lang.get(og)
                if not lg or lang_key(lg) == dkey or (last and lang_key(last) == lang_key(lg)):
                    last = lg or last
                    continue
                elem_chars[(pno, og)].append(c)
                last = lg

    # which form each element is: its characters overlap a place of that form. A character is found in the tagged PDF by
    # its order on its line (the line's text is the same in both files; a split may move a glyph sideways, by 0.45 pt on
    # teika PDF 240), else by text and position within TOL (review 03 M3)
    def lines_of(cs):
        out = collections.defaultdict(list)
        for c in cs:
            if c['text'].strip():
                out[round(c['top'] / TOL)].append(c)
        return {k: sorted(v, key=lambda c: c['x0']) for k, v in out.items()}

    tl = {pno: lines_of(cs) for pno, cs in tchars.items()}
    il = {pno: lines_of(cs) for pno, cs in ichars.items()}

    def find(pno, c):
        k = round(c['top'] / TOL)
        a, b = il.get(pno, {}).get(k), tl.get(pno, {}).get(k)
        if a and b and [x['text'] for x in a] == [x['text'] for x in b]:
            i = next((j for j, x in enumerate(a) if x is c), None)
            if i is not None:
                return b[i]
        for dk in (0, -1, 1):
            for d in tl.get(pno, {}).get(k + dk, ()):
                if d['text'] == c['text'] and abs(d['x0'] - c['x0']) <= TOL and abs(d['top'] - c['top']) <= TOL:
                    return d
        return None

    form_of_char, flags, not_shown = {}, {}, collections.Counter()
    for key, p in places.items():
        bad, under = [], []
        for pg, segs in p['rows']:
            cs = _place_chars(ichars.get(pg, []), segs)
            if not cs:
                not_shown[key] += 1
                continue
            ok, spk = True, False
            for c in cs:
                if not c['text'].strip():
                    continue
                d = find(pg, c)
                if d is None:
                    ok = False
                    continue
                form_of_char[id(d)] = key
                if p.get('lang') and not same_tag(inner_lang(d, pg), p['lang']):
                    ok = False
                    if any(og in spoken for og in chain_of.get((pg, d.get('mcs'), d.get('mcid')), ())):
                        spk = True
            if not ok and p.get('lang'):
                bad.append(pg)
                if spk:
                    under.append(pg)
        if bad:
            flags[key] = {
                'lang': p.get('lang'),
                'pages': sorted(set(bad)),
                'count': len(bad),
                **({'spoken_pages': sorted(set(under))} if under else {}),
            }  # round 18: inside text with its own spoken or alt text
    ilang = {}
    if input_pdf:  # the input's own language over a box's characters: the publisher's tag
        with pikepdf.open(input_pdf) as ipdf:
            iown, ipar = _elements(ipdf)
            imarks = _marks_langs(ipdf, {pg for pg, _og in elem_chars})
            ichars2 = {pg: ichars.get(pg, []) for pg in {pg for pg, _og in elem_chars}}

            def ichain_lang(pno, c):
                k = (pno, c.get('mcs'), c.get('mcid'))
                if k in imarks:
                    return imarks[k]
                e = iown.get(k)
                while e is not None:
                    if '/Lang' in e:
                        return str(e.Lang)
                    e = ipar.get(e.objgen)
                return None

            for pno, cs in ichars2.items():
                for c in cs:
                    if c['text'].strip():
                        ilang[(pno, c['text'], round(c['x0']), round(c['top']))] = ichain_lang(pno, c)
    for (pno, og), cs in elem_chars.items():
        fr = frames.get(pno)
        if fr is None or not fr[3]:
            skipped.add(pno)
            continue
        keys = collections.Counter(form_of_char.get(id(c)) for c in cs)
        key = next((k for k, _n in keys.most_common() if k), None)
        lg = el_lang.get(og)
        pub = any(
            ilang.get((pno, c['text'], round(c['x0']), round(c['top'])))
            and same_tag(ilang.get((pno, c['text'], round(c['x0']), round(c['top']))), lg)
            for c in cs
        )
        from lib import scripts

        # review 05 L4: "fixed" only for kana and hangul (the executor's own rule); any other tag says no "tagged by"
        kind = (
            'form'
            if key
            else 'publisher'
            if pub
            else 'fixed'
            if scripts.kind(''.join(c['text'] for c in cs)) in ('kana', 'hangul')
            else 'other'
        )
        boxes[pno].append({'form': key, 'lang': lg, 'kind': kind, 'rects': line_boxes(cs, fr)})
    return {
        'pages': dict(boxes),
        'flags': flags,
        'not_shown': dict(not_shown),
        'skipped_pages': sorted(skipped),
        'dashed': False,
    }


AMBER, BLUE = (0.902, 0.624, 0.0), (0.0, 0.447, 0.698)  # #E69F00, #0072B2 (Okabe–Ito)


def _ap(pdf, rect, color, width, dashed):
    w, h = rect[2] - rect[0], rect[3] - rect[1]
    d = f'[3 2] 0 d ' if dashed else ''
    s = f'{color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width} w {d}{width / 2:.2f} {width / 2:.2f} {max(w - width, 0):.2f} {max(h - width, 0):.2f} re S'
    return pdf.make_stream(s.encode(), Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=[0, 0, w, h])


def write_copy(
    base,
    out,
    res,
    page,
    form_key=None,
    comment=None,
    title_suffix=' (Review Copy, Not for Release)',
    stem=None,
    pages=None,
):
    """The review copy: base with a Square annotation per box (amber and 2.5 pt for form_key's boxes, blue and 1.25 pt
    for the rest, dashed before the tags exist), not printing and locked, with an appearance stream; opening at `page`
    (/OpenAction); its Title (and XMP title) marked, and /ReviewCopy in its document information. comment(box) gives each
    box's comment text (built by the caller from its own rows, never from a request). base is opened read-only."""
    with pikepdf.open(base) as pdf:
        for pno, bs in (res.get('pages') or {}).items():
            pno = int(pno)
            if not 1 <= pno <= len(pdf.pages):
                continue
            pg = pdf.pages[pno - 1]
            annots = list(pg.obj.get('/Annots') or [])
            for i, b in enumerate(bs):
                hit = form_key is not None and b.get('form') == form_key
                color, width = (AMBER, 2.5) if hit else (BLUE, 1.25)
                for r in b['rects']:
                    r = [round(v, 2) for v in r]
                    a = pikepdf.Dictionary(
                        Type=pikepdf.Name.Annot,
                        Subtype=pikepdf.Name.Square,
                        Rect=r,
                        C=list(color),
                        F=128 | 512,
                        BS=pikepdf.Dictionary(
                            W=width,
                            S=pikepdf.Name('/D') if res.get('dashed') else pikepdf.Name('/S'),
                            **({'D': [3, 2]} if res.get('dashed') else {}),
                        ),
                        T=pikepdf.String('Review Copy'),
                        Subj=pikepdf.String('Language tag'),
                        NM=pikepdf.String(f'langbox-{pno}-{i}-{len(annots)}'),
                        Contents=pikepdf.String(comment(b, pno) if comment else ''),
                        AP=pikepdf.Dictionary(N=_ap(pdf, r, color, width, res.get('dashed'))),
                    )
                    annots.append(pdf.make_indirect(a))
            if annots:
                pg.obj.Annots = pikepdf.Array(annots)
        if 1 <= page <= len(pdf.pages):
            pdf.Root.OpenAction = pikepdf.Array([pdf.pages[page - 1].obj, pikepdf.Name('/Fit')])
        title = (
            str(pdf.docinfo.get('/Title') or '').strip() or stem or os.path.splitext(os.path.basename(base))[0]
        ) + title_suffix  # review 05 L5
        pdf.docinfo['/Title'] = title
        pdf.docinfo['/ReviewCopy'] = (
            "Not for release: language tag boxes drawn for the review. The book's PDF is not changed."
        )
        try:
            with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                meta['dc:title'] = title
        except Exception:
            pass
        pdf.save(out)
    return out


def write_drawn(base, out, res, page, title_suffix=' (Review Copy, Not for Release)', stem=None):
    """The Quick View copy (#176 round 16, Patrick: round14/acrobat/B.pdf opened at once where 5,951 comments lagged for
    minutes): base with every box drawn into its page's content, no comments. Each page's own content is wrapped in
    q ... Q first (review 15 L3: a page ending inside a cm or an unbalanced q would move the boxes), then the boxes follow
    as an artifact (/Artifact BMC ... EMC), so the tag tree and its ParentTree are untouched. The boxes are in the page's
    default user space, as the comments' /Rect are, so a rotated page's land on its text too; dashed before the tags
    exist, as the comments. Marked as a review copy, opening at `page`. base is opened read-only."""
    with pikepdf.open(base) as pdf:
        for pno, bs in (res.get('pages') or {}).items():
            pno = int(pno)
            if not 1 <= pno <= len(pdf.pages) or not bs:
                continue
            pg = pdf.pages[pno - 1]
            if '/Contents' in pg.obj:
                pg.contents_coalesce()
                body = pg.obj.Contents.read_bytes()
                depth = 0  # review 17 L2: marked content the page leaves open is closed first,
                for _ops, op in pikepdf.parse_content_stream(
                    pg
                ):  # so the boxes' artifact never sits inside tagged content
                    op = str(op)
                    if op in ('BMC', 'BDC'):
                        depth += 1
                    elif op == 'EMC' and depth:
                        depth -= 1
                pg.obj.Contents = pdf.make_stream(b'q\n' + body + b'\n' + b'EMC\n' * depth + b'Q\n')
            ops = [
                '/Artifact BMC',
                'q',
                f'{BLUE[0]:.3f} {BLUE[1]:.3f} {BLUE[2]:.3f} RG',
                '1.25 w',
                '[3 2] 0 d' if res.get('dashed') else '[] 0 d',
            ]
            for b in bs:
                for x0, y0, x1, y1 in b['rects']:
                    ops.append(f'{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re S')
            ops += ['Q', 'EMC']
            pg.contents_add(pdf.make_stream('\n'.join(ops).encode()), prepend=False)
        if 1 <= page <= len(pdf.pages):
            pdf.Root.OpenAction = pikepdf.Array([pdf.pages[page - 1].obj, pikepdf.Name('/Fit')])
        title = (
            str(pdf.docinfo.get('/Title') or '').strip() or stem or os.path.splitext(os.path.basename(base))[0]
        ) + title_suffix
        pdf.docinfo['/Title'] = title
        pdf.docinfo['/ReviewCopy'] = (
            "Not for release: language tag boxes drawn on the pages for the review. The book's PDF is not changed."
        )
        try:
            with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                meta['dc:title'] = title
        except Exception:
            pass
        pdf.save(out)
    return out
