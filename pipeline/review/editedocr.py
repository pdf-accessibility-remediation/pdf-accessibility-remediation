"""review/editedocr.py (#224): what a run made from an edited copy (handedit.py import) takes over about the OCR text from the run it came from.

The edited PDF is tagged, so intake has nothing to do in the new run and says nothing about its OCR text. The text is still the earlier run's:

    taken_over      {run, pages}: the earlier run, and the copy's pages whose OCR text requires approval (lib/ocrpages.py required); `gone` when the
                    earlier run is no longer there, and which pages have OCR text can't be known
                    A scanned page without text (B1.1) keeps its decision, and stays open without one; where the edited copy has text on it, that text
                    requires approval
    ocr, ocr_layer_test, cjk_probe, language       what the earlier run's intake found, with the copy's page numbers
    review          its verdicts, page by page: one stays for each page whose text the edit left alone. A page whose text changed is open and says
                    so (ENDED 'edit'), and so is one whose picture looks different or that has other spoken text on its tags; one that was open
                    there, or that the edit added, is open here

    take_over(R, intake)      intake with these blocks; intake itself for every other run, and for one that has them already
    intake_of(R)              the run's own _intake/intake.json, read that way

intake.py stores them when the copy is made. A copy from before that has none: they are worked out when it is read, and stored with its next verdict or
apply. A PDF is read only when a verdict is carried, when pages were added to a book without OCR text, or when the earlier run is gone; none is written."""

import collections, copy, hashlib, os, re, sys
import pikepdf
from . import core
from lib import editlinks, ocrpages as OP, ocrtext, release as REL

KEY = 'taken_over'
BLOCKS = (KEY, 'ocr', 'ocr_layer_test', 'cjk_probe', 'language')  # beside `review`
_SEEN = {}  # compared pages in this process, by the two files' names, sizes and times


def _load(p):
    try:
        x = core.load(p)
    except (OSError, ValueError):
        return None
    return x if isinstance(x, dict) else None


def _ints(ps):
    return {p for p in ps or [] if isinstance(p, int) and not isinstance(p, bool)}


def intake_of(R, rec=None):
    p = os.path.join(R, '_intake', 'intake.json')
    return take_over(R, core.load(p), rec) if os.path.exists(p) else None


def take_over(R, intake, rec=None):
    """R: the run folder, or a previous result's; rec: its record ({}: there is none yet). Never raises: what can't be worked out leaves the requirement open, saying so."""
    if not isinstance(intake, dict) or KEY in intake:
        return intake
    rec = _load(os.path.join(R, 'record.json')) if rec is None else rec
    run = REL.run_dir_of(R)
    he = editlinks.hand_edit(run, rec)
    par = editlinks.parent(run, rec) if he else None
    if not par or he.get('base') == 'original' and intake.get('status') != 'skipped':
        return intake  # an edited original is an ordinary book: intake looks at it itself, unless it was tagged by hand
    out = copy.deepcopy(intake)
    try:
        found = _found(R, run, par['run'], he, out, rec)
    except Exception as e:
        print(
            f'note: what the earlier run says about the OCR text could not be read ({type(e).__name__}: {e})',
            file=sys.stderr,
        )
        found = None
    if found is None:
        found = _gone(run, par['run'], out)
    out.update(found)
    return out


def share(intake, other):
    """Put the blocks of `intake` into another copy of the same run's intake that has none (review/ocr.py mirror, ocrcover.put)."""
    if KEY not in intake or KEY in other:
        return
    for k in BLOCKS:
        if k in intake:
            other[k] = copy.deepcopy(intake[k])


def _gone(run, P, own):
    """The earlier run isn't there: whether the text is OCR text is only known from the copy's own pages. Every page of a scanned book is asked for; of
    another book the pages with an OCR layer, or none."""
    from lib import langfilter
    from . import ocrcover as C

    digest, some = (
        next(
            (d for d in (_load(os.path.join(run, *p, '_audit', 'digest.json')) for p in ((), ('reviews',))) if d), None
        ),
        [],
    )
    try:
        if digest and not langfilter.is_ocr_book(digest=digest):
            some = (
                sorted(_scanned(C.source_of(run)))
                if (digest.get('text_quality') or {}).get('pages_with_full_page_image') != 0
                else []
            )
            if not some:
                return {KEY: {'run': P, 'pages': []}}
    except Exception as e:
        print(f'note: whether the edited PDF has OCR text could not be read ({type(e).__name__}: {e})', file=sys.stderr)
    return {KEY: {'run': P, 'pages': some, 'gone': True}, 'ocr_layer_test': _unknown(own, some)}


def _unknown(own, pages):
    """The layer test's block for OCR text nothing is known about."""
    return {
        **(own.get('ocr_layer_test') or {}),
        'verdict': 'not enough pages scored',
        **({'layer_pages': pages} if pages else {}),
    }


def _file(p):
    s = os.stat(p)
    return p, s.st_size, s.st_mtime_ns


def _kept(key, work):
    if key not in _SEEN:
        got = work()
        if len(_SEEN) > 200:
            _SEEN.clear()
        _SEEN[key] = got
    return _SEEN[key]


def _scanned(path, only=None):
    """The pages (of `only`) whose text is an OCR layer: hidden text over a picture of the page, as intake.py sorts pages."""

    def work():
        import intake

        with pikepdf.open(path) as pdf:
            return {
                n
                for n, pg in enumerate(pdf.pages, 1)
                if (only is None or n in only) and _images(pg) and intake.page_inventory(pg)['kind'] == 'ocr-layer'
            }

    return _kept((_file(path), tuple(sorted(only or ()))), work)


def _found(R, run, P, he, own, rec):
    """The blocks from the earlier run P; None when it has no result left to ask."""
    from . import ocrcover as C

    prec = _load(os.path.join(P, 'record.json'))
    if not prec:
        return None
    prec = C.current(P, prec, _load(os.path.join(P, '_intake', 'intake.json')) or prec.get('intake'))
    it = prec.get('intake') or {}  # a copy of a copy: P takes over from its own first
    if (it.get(KEY) or {}).get('gone'):
        return None
    need, pm = OP.required(it), he.get('page_map') or {}
    added = _ints(pm.get('added'))
    n = pm.get('before') or (it.get('original') or {}).get('pages') or max(need, default=0)
    to = dict(
        zip(
            (p for p in range(1, n + 1) if p not in _ints(pm.get('removed'))),
            (p for p in range(1, (pm.get('after') or n) + 1) if p not in added),
        )
    )  # pages in order: a moved one is removed and added
    on = lambda ps: sorted(to[p] for p in _ints(ps) if p in to)
    bare, texted = _bare(R, run, it, to, C)
    if bare:
        own['ocr'] = {**(own.get('ocr') or {}), **bare[0]}
        own['review'] = {**(own.get('review') or {}), **bare[1]}
    out_ = set((bare or ({},))[0].get('image_pages_without_text') or [])
    need = {p for p in need if to.get(p) not in out_} | {p for p in to if to[p] in texted}
    if not on(need):  # no OCR text there, or the edit removed all of its pages: only a scanned page it added
        some = sorted(_scanned(C.source_of(run), added)) if added else []
        return {
            KEY: {'run': P, 'pages': some},
            **({'ocr_layer_test': _unknown(own, some)} if some else {}),
            **({k: own[k] for k in ('ocr', 'review')} if bare else {}),
        }
    out = {KEY: {'run': P, 'pages': sorted({*on(need), *added})}}
    ocr = on((it.get('ocr') or {}).get('pages_with_ocr_text'))
    if bare:
        out.update(ocr=own['ocr'], review=own['review'])
    if ocr:
        out['ocr'] = {
            **(own.get('ocr') or {}),
            'pages_with_ocr_text': sorted({*ocr, *_ints((own.get('ocr') or {}).get('pages_with_ocr_text'))}),
        }
    from lib.glance import ocr_layer_flagged

    if ocr_layer_flagged(it) and not ocr_layer_flagged(own):
        out['ocr_layer_test'] = _layer(it['ocr_layer_test'], to, on)
    probe = it.get('cjk_probe') or {}
    if probe.get('cjk_pages') and not own.get('cjk_probe'):
        out['cjk_probe'] = {**probe, 'cjk_pages': on(probe['cjk_pages'])}
    lang = (it.get('settings') or {}).get('OCR_LANG') or (it.get('language') or {}).get(
        'ocr_lang'
    )  # which languages a reader has to know
    if lang and not (own.get('language') or {}).get('ocr_lang'):
        out['language'] = {**(own.get('language') or {}), 'ocr_lang': lang}
    mine = own.get('review') or {}
    if not mine.get('ocr_text_approved') and not mine.get('ocr_text_reset'):
        rv = _review(R, run, P, he, it, prec, rec, to, set(out[KEY]['pages']))
        if rv:
            out['review'] = {**mine, **rv}
    return out


def _bare(R, run, it, to, C):
    """B1.1: ((the ocr block's keys, review's keys) or None, the copy's pages that have text now) for the scanned pages the earlier run's intake left without text.
    A page the edit gave text, or whose saved text was put back there, is a page with OCR text from here on. The saved text is only shown: it can't be put back
    on a copy (lib/prepinput.py reads it beside intake.pdf alone)."""
    from lib import prepinput

    pages = [p for p in OP.dropped(it) if p in to]
    if not pages:
        return None, set()
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    doc = pdfium.PdfDocument(C.source_of(run))
    try:
        texted = {
            to[p]
            for p in pages
            if to[p] <= len(doc) and re.search(r'\w', doc[to[p] - 1].get_textpage().get_text_range())
        }
    finally:
        doc.close()
    left = [p for p in pages if to[p] not in texted]
    if not left:
        return None, texted
    kept, per = (
        (prepinput.record(it) or {}).get('pages') or {},
        [x for x in (it.get('ocr') or {}).get('per_page') or [] if isinstance(x, dict) and x.get('page') in left],
    )
    had = {
        str(to[p]): {**d, **({'choice': OP.REPAIR} if d['choice'] == OP.TEXT else {})}
        for p, d in OP.decisions(it).items()
        if p in left
    }  # asked for and not there: by hand now
    return (
        {
            'image_pages_without_text': sorted(to[p] for p in left),
            'per_page': [{**x, 'page': to[x['page']]} for x in per],
            **(
                {
                    prepinput.KEY: {
                        'version': prepinput.VERSION,
                        'pages': {
                            str(to[p]): {k: v for k, v in kept[str(p)].items() if k != 'at'}
                            for p in left
                            if str(p) in kept
                        },
                    }
                }
                if kept
                else {}
            ),
        },
        {OP.DECISIONS: had} if had else {},
    ), texted


def _layer(ol, to, on):
    """The layer test's block with the copy's page numbers. A list with none of its pages left goes: an empty one would still flag the layer."""
    ol = copy.deepcopy(ol)
    if isinstance(ol.get('pages'), list):
        ol['pages'] = [{**p, 'page': to[p['page']]} for p in ol['pages'] if isinstance(p, dict) and p.get('page') in to]
    if ol.get('layer_pages'):
        ol['layer_pages'] = on(ol['layer_pages'])
    for k in ('cjk_kept', 'cjk_on_images'):
        x = ol.get(k)
        ps = on(x.get('pages') if isinstance(x, dict) else x if isinstance(x, list) else None)
        if not ps:
            ol.pop(k, None)
            continue
        ol[k] = {**x, 'pages': ps} if isinstance(x, dict) else ps
        if isinstance(x, dict) and isinstance(x.get('counts'), dict):
            ol[k]['counts'] = {str(to[int(p)]): c for p, c in x['counts'].items() if str(p).isdigit() and int(p) in to}
    return ol


def _open(it, rec):
    """The pages of the earlier run that have no approval of the text its PDF holds now; None: any of them."""
    from lib import glance as G

    rv = it.get('review') or {}
    un = rv.get(G.UNSURE)
    v = OP.verdict_of(it) or G.ended_approval(rv)
    if isinstance(un, dict) and not un.get('pages') or any(x.get('covers_note') for x in OP.parts(v)):
        return None
    ds = G.draft_state(it, rec)
    return {
        *OP.waiting(it),
        *_ints(rv.get(G.SINCE)),
        *_ints((un or {}).get('pages')),
        *(p for ps in ds.values() for p in ps),
        *(p for ps in G.corrections_waiting(it, rec) for p in ps),
    }


def _review(R, run, P, he, it, prec, rec, to, need):
    """The earlier run's verdicts on the copy's pages. need: the pages that require approval there. {} when none is left."""
    from . import ocrcover as C
    from lib import glance as G

    rv = it.get('review') or {}
    v = OP.verdict_of(it) or G.ended_approval(rv)
    open_ = _open(it, prec)
    every = OP.required(it)
    parts, taken = [], set()
    for x in OP.parts(v):
        yes = x.get('verdict') == OP.APPROVED
        ps = OP.listed(x.get('pages'))
        ps = (every if ps is None else ps) - taken
        taken |= ps
        if yes:
            ps = ps - open_ if open_ is not None else set()
        ps = {to[p] for p in ps if p in to} & need
        if ps:
            parts.append((x, yes, ps))
    if not parts:
        return {}
    source, out, was = C.source_of(run), C._result(R, rec), C._result(P, prec)
    said = _ints(x.get('page') for x in he.get('text_pages') or [] if isinstance(x, dict)) | _ints(
        (he.get('page_map') or {}).get('place')
    )
    differ = _differ(
        was,
        out or source,
        to,
        source if os.path.isfile(source) else out,
        he.get('images_new') != 0 or he.get('images_removed') != 0,
    )
    changed = (set(to.values()) if differ is None else differ | said) & need
    parts = [
        (x, yes, q) for x, yes, ps in parts for q in [ps if yes else ps - changed] if q
    ]  # a "not approved" says nothing about a changed page; an approval there ends, below
    if not parts:
        return {}

    def part(x, ps):
        y = {k: a for k, a in OP.part(x, ps).items() if k not in ('session', 'checked_on')}
        on = sorted(to[p] for p in OP.listed(x.get('checked_on')) or () if p in to)
        if ps == need and not x.get('pages'):
            y.pop('pages')  # it was for every page, and still is
        return {**y, **({'checked_on': OP.span(on)} if on else {})}

    now = part(parts[0][0], parts[0][2])
    if len(parts) > 1:
        now['earlier'] = [part(x, ps) for x, _, ps in parts[1:]]
    if any(
        yes for _, yes, _ in parts
    ):  # for the text the edited PDF has: every reading and correction is part of it by now
        now[C.COVERS] = {
            'input': C.file_sha(source),
            'code': C.code_sha(),
            'readings': {},
            'corrections': {},
            'words': {},
            **({'result': C.file_sha(out)} if out else {}),
        }
    new = {'ocr_text_approved': now}
    if C.note_change(
        new, {'date': he.get('when'), 'action': C.TEXT_CHANGED, 'why': 'unknown' if differ is None else 'edit'}, changed
    ):
        # the text approved there is not in the copy: an apply that leaves the page as the edit made it must not give the approval back
        for h in new.get('history') or []:
            h[C.COVERS]['result'] = C.file_sha(was) or 'not kept'
        for e in (new['ocr_text_approved'] or {}).get('ended') or []:
            e.pop(C.COVERS, None)
    return new


def _differ(a, b, to, edited, pictures):
    """The copy's pages whose text is not the earlier PDF's (a: the earlier one, b: the copy's), whose picture looks different in the edited PDF or that
    have other spoken text on their tags there; None when they can't be compared. pictures: the edit changed some (hand_edit.json's counts)."""
    try:
        key = (*map(_file, (a, b, edited)), pictures, tuple(to.items()))
    except (OSError, TypeError):
        return None

    def work():
        try:
            with ocrtext.Reader(a) as old, ocrtext.Reader(b) as new:
                # as the approval compares them: a hyphen that the hidden soft-hyphen font replaced is the printed one (lib/lineendfont.py)
                got = {
                    q
                    for p, q in to.items()
                    if p > len(old) or q > len(new) or not ocrtext.same(old.page(p), new.page(q))
                }
            with pikepdf.open(a) as old, pikepdf.open(edited) as new:
                x, y = _spoken(old), _spoken(new)
                got |= {q for p, q in to.items() if x.get(p) != y.get(q)}
                look = (
                    [
                        (p, q)
                        for p, q in to.items()
                        if q not in got
                        and p <= len(old.pages)
                        and q <= len(new.pages)
                        and _images(old.pages[p - 1]) != _images(new.pages[q - 1])
                    ]
                    if pictures
                    else []
                )
            return got | _other_look(a, edited, look)
        except Exception as e:
            print(
                f"note: the edited PDF's text could not be compared with the earlier one ({type(e).__name__}: {e})",
                file=sys.stderr,
            )
            return None

    return _kept(key, work)


def _spoken(pdf):
    """{page: its tags' spoken text}: ActualText set on a tag (Acrobat's "Actual Text"), which is read instead of the page's text."""
    st = pdf.Root.get('/StructTreeRoot')
    at = {p.obj.objgen: n for n, p in enumerate(pdf.pages, 1)}
    out, seen, todo = collections.defaultdict(collections.Counter), set(), [(st, None, None)]
    while todo:  # text: the spoken text above, until a page is known
        n, pg, text = todo.pop()
        if isinstance(n, pikepdf.Array):
            todo += [(k, pg, text) for k in n]
            continue
        if not isinstance(n, pikepdf.Dictionary) or n.is_indirect and n.objgen in seen:
            continue
        if n.is_indirect:
            seen.add(n.objgen)
        if isinstance(n.get('/Pg'), pikepdf.Dictionary):
            pg = at.get(n.Pg.objgen, pg)
        if '/ActualText' in n:
            text = ocrtext.norm(str(n.ActualText))
        if text is not None and pg:
            out[pg][text] += 1
            text = None
        if '/K' in n:
            todo.append((n.K, pg, text))
    return out


def _images(page):
    """The pictures the page draws, by their own bytes."""
    out, seen = [], set()

    def walk(res, depth):
        for x in (res.get('/XObject') or {}).values() if res is not None else ():
            if not isinstance(x, pikepdf.Stream) or x.objgen in seen:
                continue
            seen.add(x.objgen)
            if str(x.get('/Subtype')) == '/Image':
                out.append(hashlib.sha256(x.read_raw_bytes()).hexdigest())
            elif depth < 4:
                walk(x.get('/Resources'), depth + 1)

    res, up = page.obj.get('/Resources'), page.obj.get('/Parent')
    while res is None and up is not None:
        res, up = up.get('/Resources'), up.get('/Parent')  # inherited
    walk(res, 0)
    return sorted(out)


TILE, OTHER = (
    8,
    18,
)  # a square of the page as drawn below, and how much its mean grey may move: a scan saved again as a JPEG moves it about 5, at half the size up to 18, a word of three letters 21 or more


def _other_look(a, b, pairs):
    """The pages of b in pairs [(page of a, page of b)] that look different. A picture that was only saved again (an editing program compresses them) looks the same."""
    if not pairs:
        return set()
    import numpy as np, pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    def tiles(doc, n):
        page = doc[n - 1]
        w, h = page.get_size()
        bm = page.render(scale=800 / max(w, h, 1), grayscale=True)
        x = bm.to_numpy().reshape(bm.height, bm.width, -1)[..., 0].astype(np.float32)
        bm.close()
        page.close()
        x = x[: x.shape[0] // TILE * TILE, : x.shape[1] // TILE * TILE]
        return x.reshape(x.shape[0] // TILE, TILE, -1, TILE).mean(axis=(1, 3))

    out = set()
    old, new = pdfium.PdfDocument(a), pdfium.PdfDocument(b)
    try:
        for p, q in pairs:
            x, y = tiles(old, p), tiles(new, q)
            if x.shape != y.shape or np.abs(x - y).max(initial=0) > OTHER:
                out.add(q)
    finally:
        old.close()
        new.close()
    return out
