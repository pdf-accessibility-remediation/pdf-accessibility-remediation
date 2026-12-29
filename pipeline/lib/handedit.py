"""lib/handedit.py: what changed when a person edited a run's PDF by hand (Acrobat or another tool), for handedit.py import.

    from lib import handedit
    imgs = handedit.page_images(path)              # {page: [{'sha256', 'box'}]}: each image drawn on a page, by its stream
    figs = handedit.figures(path)                  # [{'obj', 'page', 'alt', 'actual', 'shas'}]: each Figure and the images it holds
    ch   = handedit.changed(base_path, edited_path) # new images per page, figures whose image changed or that were lost,
                                                   # pages whose text changed, pages added or removed (each edited page is
                                                   # compared with the earlier page it is, lib/pagemap.py #195), and the tag changes
                                                   # of lib/tagdiff.py (reading order, tables, headings, tags removed)
    left = handedit.strip_stale_alt(edited_path, out_path, objs)   # a copy with /Alt and /ActualText removed from those figures
    more = handedit.alt_only(base_path, edited_path, base, record)  # the proof that only alt text changed (lib/altonly.py)
    m    = handedit.matched(base_path, edited_path) # {'matched', 'of', 'different'}: whether the PDF is an edited copy at all (quick)

An image is the same when its stream's raw bytes are the same (sha256), compared page by page, so an Acrobat save that
renumbers every object changes nothing here. A figure "changed" when it holds an image that is not on the same page of
the base file: its old alt text described the old image, so it is removed in a working copy and written again (by the
AI, or by a person on the review page). A figure is "lost" when the base file's Figure held an image and no Figure on the
edited page holds it any more (Acrobat's Edit PDF can rewrite a page and drop its tags, as its automatic text recognition
did to a cover). A page's text "changed" when its characters differ; it still reads the same (`heard_same`) when the text
with spaces from gaps (lib/gaptext.py) is the same, as when Acrobat drops space characters between words. The tag tree is
compared by lib/tagdiff.py (#101), from the same characters. The edited file itself is never written to.

Alt text a person rewrote on a figure whose image is the same is listed too (`alt_changed`), so nothing the edit changed goes
unsaid; so is a Figure tag added on something the page already had, and a figure's spoken text (/ActualText). A figure is the same one
when it holds the same images on the same page; figures without images are paired in order. Where that can't be told (another
number of them, or the same alt texts in another order), the page's alt texts are listed as they were and as they are
(`alt_unpaired`) and nothing is claimed about which figure changed.

Whether a PDF is a copy of the book at all (matched()) goes by its pages' text and pictures. Pages without text are alike to that
comparison, so each such pair counts only when it has the same pictures or looks the same when drawn.
"""

import re, hashlib, unicodedata
from lib import plumb_fix  # noqa: F401  patches pdfplumber first, so each image carries the nearest enclosing MCID
from lib import altonly, gaptext, plpages, tagdiff, pagemap, pikeloops  # noqa: F401
import pdfplumber, pikepdf


def _sha(img):
    s = img.get('stream')
    try:
        return hashlib.sha256(s.get_rawdata() if s is not None else b'').hexdigest()
    except Exception:
        return None  # an image whose stream can't be read: never counted as the same


def read(path):
    """One pass with pdfplumber: ({page: [{'sha256', 'box', 'mcid'}]} for every image, inline ones included,
    {page: [characters]} with plpages.KEEP_KEYS and 'pg')."""
    imgs, chars = {}, {}
    with pdfplumber.open(path) as pl:
        for n, p in enumerate(pl.pages, 1):
            imgs[n] = [
                {
                    'sha256': _sha(i),
                    'box': [round(float(i[k]), 1) for k in ('x0', 'top', 'x1', 'bottom')],
                    'mcid': i.get('mcid'),
                }
                for i in p.images
            ]
            chars[n] = [{**{k: c.get(k) for k in plpages.KEEP_KEYS}, 'pg': n} for c in p.chars]
            p.close()
    return imgs, chars


def page_images(path):
    """{page: [{'sha256', 'box', 'mcid'}]} for every image pdfplumber sees on each page (inline images included)."""
    return read(path)[0]


def heard(chars):
    """A page's text as a reader hears it: spaces from gaps (lib/gaptext.py), all white space as one space."""
    return re.sub(r'\s+', ' ', gaptext.gap_text(chars, lambda pg: chars)).strip()


def _kids(n):
    k = n.get('/K')
    return [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])


def figures(path, imgs=None):
    """Each Figure element (after RoleMap) with its page, alt and the sha256 of every image under its marked content."""
    imgs = page_images(path) if imgs is None else imgs
    out = []
    with pikepdf.open(path) as pdf:
        st = pdf.Root.get('/StructTreeRoot')
        if st is None:
            return out
        pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pdf.pages)}
        rm = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}

        def mapped(s):
            seen = set()
            while s in rm and s not in seen:
                seen.add(s)
                s = rm[s]
            return s

        def mcids(n, pg, acc, depth=0):  # every (page, mcid) under n, nested elements included
            if depth > 40:
                return acc
            for k in _kids(n):
                if isinstance(k, int):
                    acc.append((pg, k))
                elif isinstance(k, pikepdf.Dictionary):
                    t = str(k.get('/Type'))
                    if t == '/MCR':
                        acc.append((pidx.get(k.Pg.objgen) if '/Pg' in k else pg, int(k.MCID)))
                    elif t != '/OBJR':
                        mcids(k, pidx.get(k.Pg.objgen) if '/Pg' in k else pg, acc, depth + 1)
            return acc

        stack, seen = (
            [(k, None, False) for k in reversed(_kids(st))],
            set(),
        )  # with whether a tag above is read by other words than its own
        while stack:
            n, pg, masked = stack.pop()
            if not isinstance(n, pikepdf.Dictionary) or str(n.get('/Type')) in ('/MCR', '/OBJR'):
                continue
            if n.is_indirect:
                if n.objgen in seen:
                    continue
                seen.add(n.objgen)
            pg = pidx.get(n.Pg.objgen) if '/Pg' in n else pg
            if mapped(str(n.get('/S', '')).lstrip('/')) == 'Figure':
                ms = mcids(n, pg, [])
                shas = sorted({i['sha256'] or '' for p, m in ms for i in imgs.get(p, []) if i['mcid'] == m})
                pages = sorted({p for p, _ in ms if p})
                out.append(
                    {
                        'obj': f'{n.objgen[0]} {n.objgen[1]}',
                        'page': pages[0] if pages else pg,
                        'pages': pages,
                        'alt': str(n.Alt) if '/Alt' in n else None,
                        'actual': str(n.ActualText) if '/ActualText' in n else None,
                        'shas': shas,
                        **({'masked': True} if masked or '/ActualText' in n else {}),
                    }
                )
            masked = masked or '/ActualText' in n or '/Alt' in n
            for k in reversed(_kids(n)):
                stack.append((k, pg, masked))
    return out


def _quick_pages(path):
    """pagemap.fingerprints of a PDF, read quickly (PDFium's text, and the images its pages name): enough to tell whether two PDFs
    are the same book, not what changed. A 400-page book takes seconds, where read() takes minutes."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    imgs, chars = {}, {}

    def shas(res, seen, depth=0):
        out = []
        for x in ((res or {}).get('/XObject') or {}).values() if depth < 6 else ():
            if not isinstance(x, pikepdf.Stream) or (x.is_indirect and x.objgen in seen):
                continue
            if x.is_indirect:
                seen.add(x.objgen)
            if str(x.get('/Subtype')) == '/Image':
                try:
                    out.append({'sha256': hashlib.sha256(x.read_raw_bytes()).hexdigest()})
                except pikepdf.PdfError:
                    out.append({'sha256': None})
            elif str(x.get('/Subtype')) == '/Form':
                out += shas(x.get('/Resources'), seen, depth + 1)
        return out

    with pikepdf.open(path) as pdf:
        for n, p in enumerate(pdf.pages, 1):
            try:
                imgs[n] = shas(p.resources, set())
            except (pikepdf.PdfError, ValueError, TypeError, AttributeError):
                imgs[n] = []
    doc = pdfium.PdfDocument(path)
    try:
        for n in range(1, len(doc) + 1):
            chars[n] = [{'text': doc[n - 1].get_textpage().get_text_range()}]
    finally:
        doc.close()
    return pagemap.fingerprints(imgs, chars)


LITTLE = 20  # characters without white space: a page with fewer on both sides is compared by how it looks
LOOKS = 0.68  # likeness from which two drawn pages are the same one. On 103 pages of ten scanned books: at most 0.59
# between different pages, at least 0.77 for a page with a tenth covered and saved again as a poor JPEG
DRAWN = 40  # most pairs drawn; with more, evenly spread ones stand for the rest


def _look(doc, n):
    """What page n looks like in a few numbers, for a comparison: small, gray, its broad shading (which all pages of a book share) taken away.
    None: blank, or of one color."""
    import numpy as np
    from PIL import Image, ImageChops

    pg = doc[n - 1]
    im = pg.render(scale=300 / max(*pg.get_size(), 1)).to_pil().convert('L')
    x0, y0, x1, y1 = ImageChops.difference(im, Image.new('L', im.size, im.getpixel((0, 0)))).getbbox() or (0, 0, 0, 0)
    if x1 - x0 < 12 or y1 - y0 < 12 or np.asarray(im.crop((x0 + 4, y0 + 4, x1 - 4, y1 - 4)), float).std() < 1:
        return None  # nothing, or one plain area: it could be any book's
    small = lambda k: im.resize((k, k), Image.BOX)
    a = np.asarray(small(64), float) - np.asarray(small(8).resize((64, 64), Image.BILINEAR), float)
    a -= a.mean()
    return a.ravel() / (a.std() * 64) if a.std() > 1 else None


def _same_looks(base, edited, pairs):
    """(how many of the page pairs look the same, how many are blank on both sides), from at most DRAWN of them."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    if not pairs:
        return 0, 0
    some = pairs if len(pairs) <= DRAWN else [pairs[i * len(pairs) // DRAWN] for i in range(DRAWN)]
    db, de, same, blank = pdfium.PdfDocument(base), pdfium.PdfDocument(edited), 0, 0
    try:
        for b, e in some:
            x, y = _look(db, b), _look(de, e)
            if x is None and y is None:
                blank += 1
            elif x is not None and y is not None and float(x @ y) >= LOOKS:
                same += 1
    finally:
        db.close()
        de.close()
    return round(same * len(pairs) / len(some)), round(blank * len(pairs) / len(some))


DIFFERENT = 0.5  # under this share of matching pages, a PDF is asked about before it is brought back


def matched(base, edited):
    """{'matched': the edited PDF's pages that are pages of the base file, 'of': the page count of the smaller file, 'different': True when
    fewer than half match}: another book chosen by mistake is asked about before anything is made. Pages removed on purpose don't count
    against a copy. A page of pictures that got a text layer (or lost it) still matches by its pictures. Two pages with (almost) no text
    match when at least half of their pictures are the same, or when they look the same; two blank pages count only beside others that match,
    so a PDF whose every page is blank is asked about."""
    fb, fe = _quick_pages(base), _quick_pages(edited)
    pm = pagemap.align(fb, fe)
    n, draw = 0, []
    for i, j in pm['to'].items():
        b, e = fb[i - 1], fe[j - 1]
        if max(len(b['text']), len(e['text'])) >= LITTLE:
            n += 1
            continue
        x, y = {h for h in b['id'][1] if h}, {h for h in e['id'][1] if h}
        if x and len(x & y) * 2 >= max(len(x), len(y)):
            n += 1
        else:
            draw.append((i, j))
    same, blank = _same_looks(base, edited, draw)
    n += same
    back = {}
    for f in fe:
        back.setdefault(f['id'][1], []).append(f)
    for i, f in enumerate(fb, 1):  # text recognized (or removed) on a scan: the same pictures, text on one side only
        if i in pm['to'] or not f['id'][1]:
            continue
        e = next((e for e in back.get(f['id'][1], []) if bool(e['text']) != bool(f['text'])), None)
        if e:
            back[f['id'][1]].remove(e)
            n += 1
    of = min(len(fb), len(fe))
    n = min(n, of)
    seen = of - min(blank, of)  # the pages that can say something
    different = of > 0 and (not seen or n / seen < DIFFERENT)
    return {
        'matched': n if different else min(n + blank, of),
        'of': of,
        'pages': [len(fb), len(fe)],
        'different': different,
    }


def match_words(m):
    """The matched pages in a sentence, for the terminal and the app's question."""
    n, of = m['matched'], m['of']
    pages = 'page' if of == 1 else 'pages'
    if m['pages'][0] < m['pages'][1]:
        return f"{n} of the book's {of} {pages} {'matches' if n == 1 else 'match'} this PDF's pages."  # the count is the smaller file's
    return f"{n} of its {of} {pages} {'matches' if n == 1 else 'match'} the book's pages."


def _alt_changes(bfigs, efigs, pm, new):
    """(alt_changed, alt_unpaired) of changed(): the alt text, and the spoken text (/ActualText) read in its place, of the figures on the pages the
    edit left. new: the edited figures that hold a new image (obj), whose texts are removed and written again, so they are not listed here."""
    done, open_ = [], []
    clean = lambda t: unicodedata.normalize('NFC', t or '').strip() or None
    words = lambda f: (clean(f['alt']), clean(f.get('actual')))
    shown = lambda w: w[0] if not w[1] else (f'{w[0]} ' if w[0] else '') + f'(spoken text: {w[1]})'
    row = lambda f, ep, x, y, how: {
        'obj': f['obj'],
        'page': ep,
        'before': x[0],
        'after': y[0],
        'paired_by': how,
        **({'masked': True} if f.get('masked') else {}),
        **({'spoken_before': x[1], 'spoken_after': y[1]} if x[1] != y[1] else {}),
    }
    key = lambda f: tuple(f['shas']) if any(f['shas']) else ()
    order = lambda ws: sorted(ws, key=str)
    for pg, ep in [(None, None), *sorted(pm['to'].items())]:  # None: figures whose page can't be told
        B = [f for f in bfigs if f['page'] == pg]
        E = [f for f in efigs if f['page'] == ep and f['obj'] not in new]
        left, gone, added = [], [], []
        for k in dict.fromkeys(
            key(f) for f in B + E
        ):  # the same images (two figures may hold the same one), then those with none
            b, e = [f for f in B if key(f) == k], [f for f in E if key(f) == k]
            if not e:
                gone += b
                continue
            if not b:
                added += e
                continue
            a0, a1 = [words(f) for f in b], [words(f) for f in e]
            if a0 == a1:
                continue
            if len(b) == len(e) and order(a0) != order(a1):
                done += [
                    row(f, ep, x, y, 'image' if k and len(b) == 1 else 'order') for f, x, y in zip(e, a0, a1) if x != y
                ]
            else:
                left.append((a0, a1))  # another number of them, or the same texts in another order
        for f in added:  # a figure that lost or gained one of its images is still that figure; else its tag is new
            was = max(gone, key=lambda g: len(set(filter(None, g['shas'])) & set(f['shas'])), default=None)
            if was is not None and set(filter(None, was['shas'])) & set(f['shas']):
                gone.remove(was)
                x, how = words(was), 'image'
            else:
                x, how = (None, None), 'new'
            if x != words(f):
                done.append(row(f, ep, x, words(f), how))
        lost = [
            words(f) for f in gone if not key(f) and words(f) != (None, None)
        ]  # a drawing's figure is gone; one with an image: figures_lost says so
        if lost:
            left.append((lost, []))
        if left:
            open_.append(
                {
                    'page': ep,
                    'before': [shown(x) for a, _ in left for x in a],
                    'after': [shown(x) for _, a in left for x in a],
                }
            )
    return done, open_


NO_ALT, GONE = 'No alt text', 'The figure is no longer tagged'


def alt_rows(he):
    """hand_edit.json's `alt_changed` and `alt_unpaired` in words, for the review page and the report: [{page, before: [text], after: [text], note}],
    by page. The texts are a person's: whoever shows them escapes them."""

    def said(alt, spoken, has):
        return [alt or NO_ALT] + ([f'Spoken text: {spoken}' if spoken else 'No spoken text'] if has else [])

    rows = []
    for x in he.get('alt_changed') or []:
        if isinstance(x, dict):
            has = 'spoken_after' in x or 'spoken_before' in x
            rows.append(
                {
                    'page': x.get('page'),
                    'before': ['Not a figure']
                    if x.get('paired_by') == 'new'
                    else said(x.get('before'), x.get('spoken_before'), has),
                    'after': said(x.get('after'), x.get('spoken_after'), has),
                    'note': 'A new figure tag.' if x.get('paired_by') == 'new' else '',
                }
            )
    for x in he.get('alt_unpaired') or []:
        if isinstance(x, dict):
            a = [t or NO_ALT for t in x.get('after') or []]
            rows.append(
                {
                    'page': x.get('page'),
                    'before': [t or NO_ALT for t in x.get('before') or []],
                    'after': a or [GONE],
                    'note': "Which figure each text belongs to can't be told: check every figure on the page."
                    if a
                    else '',
                }
            )
    return sorted(rows, key=lambda r: (r['page'] is None, r['page'] or 0))


def alt_edited(he):
    """(page, alt text) of the figures whose alt text the edit wrote: a list of alt texts that "were not changed" leaves them out."""
    clean = lambda t: unicodedata.normalize('NFC', t or '').strip()
    out = set()
    for x in (he or {}).get('alt_changed') or []:
        if isinstance(x, dict):
            out.add((x.get('page'), clean(x.get('after'))))
    for x in (he or {}).get('alt_unpaired') or []:
        if isinstance(x, dict):
            b, a = (
                [clean(str(t).split(' (spoken text: ')[0]) for t in x.get(k) or [] if t] for k in ('before', 'after')
            )
            out |= {(x.get('page'), t) for t in a if t not in b or sorted(a) == sorted(b)}
    return out


def edited_alt(he, page, alt):
    return (page, unicodedata.normalize('NFC', alt or '').strip()) in alt_edited(he)


def changed(base, edited):
    """What the person changed: {'pages': (base count, edited count), 'new_images': [{page, box}],
    'removed_images': [{page, box}], 'figures': [{obj, page, alt}] whose image is new (obj in the EDITED file),
    'outside_figures': [{page, box}] new images that no Figure holds, 'figures_lost': [{page, alt}] base figures that held an
    image and that no edited Figure stands for, 'text_pages': [{page, chars_before, chars_after, heard_same}],
    'alt_changed': [{obj, page, before, after, paired_by: 'image', 'order' or 'new'}] figures with the same image and another alt text (None:
    no alt text; 'new': the tag is new, on something the page already had), with spoken_before and spoken_after when the spoken text
    changed, 'alt_unpaired': [{page, before, after}] pages where which figure changed can't be told}, and
    lib/tagdiff.compare's keys: 'tags_compared', 'order_pages', 'tables', 'headings', 'tags_removed', 'roles', 'lists' (or 'tags_why'), …"""
    (bi, bc), (ei, ec) = read(base), read(edited)
    pm = pagemap.align(
        pagemap.fingerprints(bi, bc), pagemap.fingerprints(ei, ec)
    )  # which earlier page each edited page is (#195)
    back = {e: b for b, e in pm['to'].items()}
    new, gone = [], []
    for pg, ims in ei.items():
        had = {i['sha256'] for i in bi.get(back.get(pg), []) if i['sha256']}
        new += [
            {'page': pg, 'box': i['box'], 'sha256': i['sha256'], 'mcid': i['mcid']}
            for i in ims
            if not i['sha256'] or i['sha256'] not in had
        ]
    for pg, ims in bi.items():
        has = {i['sha256'] for i in ei.get(pm['to'].get(pg), []) if i['sha256']}
        gone += [{'page': pg, 'box': i['box']} for i in ims if not i['sha256'] or i['sha256'] not in has]
    new_by_page = {}
    for i in new:
        new_by_page.setdefault(i['page'], set()).add(i['sha256'] or '')
    figs, held, efigs = [], set(), figures(edited, ei)
    for f in efigs:
        hit = [s for p in f['pages'] for s in new_by_page.get(p, ()) if s in f['shas']]
        if hit:
            figs.append({'obj': f['obj'], 'page': f['page'], 'alt': f['alt']})
            held.update((p, s) for p in f['pages'] for s in hit)
    outside = [{'page': i['page'], 'box': i['box']} for i in new if (i['page'], i['sha256'] or '') not in held]
    # lost figures: per page, a base figure is still there when an edited figure on that page holds one of its images, or
    # (in order) when an edited figure there holds a new image; a base figure with no image (vector art) is never counted;
    # a page the edit removed took its figures with it on purpose, so they are not lost
    lost, bfigs = [], figures(base, bi)
    for pg in sorted({f['page'] for f in bfigs if f['page']}):
        ep = pm['to'].get(pg)
        here = [f for f in bfigs if f['page'] == pg and any(f['shas'])]
        if not here or ep is None:
            continue
        theirs = [f for f in efigs if f['page'] == ep and any(f['shas'])]
        left = [f for f in here if not any(set(f['shas']) & set(e['shas']) for e in theirs)]
        spare = len([e for e in theirs if e['obj'] in {x['obj'] for x in figs}])
        lost += [{'page': ep, 'alt': f['alt']} for f in left[spare:]]
    alts, unpaired = _alt_changes(bfigs, efigs, pm, {f['obj'] for f in figs})
    text = []
    for pg, ep in sorted(pm['to'].items()):
        a, b = bc[pg], ec[ep]
        if [c['text'] for c in a] != [c['text'] for c in b]:
            text.append(
                {
                    'page': ep,
                    **({'page_before': pg} if pg != ep else {}),
                    'chars_before': len(a),
                    'chars_after': len(b),
                    'heard_same': heard(a) == heard(b),
                }
            )
    return {
        'pages': [len(bi), len(ei)],
        'new_images': [{'page': i['page'], 'box': i['box']} for i in new],
        'removed_images': gone,
        'figures': figs,
        'outside_figures': outside,
        'figures_lost': lost,
        'text_pages': text,
        'alt_changed': alts,
        'alt_unpaired': unpaired,
        'page_map': pagemap.summary(pm),
        **tagdiff.compare(base, edited, bc, ec, bi, ei),
    }


def alt_only(base_pdf: str, edited: str, base: str, record: dict) -> dict:
    """hand_edit.json's `alt_only_proof`: whether the copy differs from its parent in alt text only (lib/altonly.py), with the hashes of the two files
    it is about. Nothing for a copy made from the original, or from a result that no person reviewed completely: there is no approval that could
    still hold."""
    if base != 'output' or not reviewed_whole(record):
        return {}
    return {
        'alt_only_proof': {
            **altonly.prove_alt_only(base_pdf, edited),
            'parent_sha256': _file_sha(base_pdf),
            'edited_sha256': _file_sha(edited),
        }
    }


def reviewed_whole(record: dict) -> bool:
    """Whether a person reviewed a run's result completely: with a name, every card answered, and nothing left open."""
    review = (record.get('review') or {}).get('workorder') or {}
    counts, language = review.get('counts') or {}, review.get('language') or {}
    return bool(review.get('reviewer')) and not (
        counts.get('accepted_unreviewed') or review.get('gaps') or language.get('not_reviewed')
    )


def known_alt_rows(he: dict) -> list[dict] | None:
    """The changed alt texts of an edit as [{obj, page, before, after}], when each one is a new text for one known figure: the only one on its page with
    its picture, read by its alt text and by no other words. None when any is not, when the edit changed anything else, or when that was not proven for
    exactly these two files."""
    proof, rows = he.get('alt_only_proof'), he.get('alt_changed')
    if (
        not isinstance(proof, dict)
        or proof.get('same') is not True
        or he.get('alt_unpaired')
        or not isinstance(rows, list)
        or not rows
    ):
        return None
    files = he.get('base_sha256'), (he.get('edited') or {}).get('sha256')
    if None in files or files != (proof.get('parent_sha256'), proof.get('edited_sha256')):
        return None
    for row in rows:
        if (
            not isinstance(row, dict)
            or not row.get('obj')
            or not row.get('page')
            or row.get('paired_by') != 'image'
            or row.get('masked')
        ):
            return None
        if 'spoken_before' in row or 'spoken_after' in row or not str(row.get('after') or '').strip():
            return None
    return [{'obj': r['obj'], 'page': r['page'], 'before': r.get('before') or '', 'after': r['after']} for r in rows]


def _file_sha(path: str) -> str:
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def strip_stale_alt(edited, out, objs):
    """Write a copy of `edited` to `out` with /Alt and /ActualText removed from the Figure elements `objs` ("N G" in the edited
    file). Returns the objs that could not be found (left as they are; nothing is half-changed). `edited` is never written to."""
    missing = []
    with pikepdf.open(edited) as pdf:
        for o in objs:
            try:
                n, g = (int(x) for x in str(o).split())
                el = pdf.get_object((n, g))
            except Exception:
                el = None
            if not isinstance(el, pikepdf.Dictionary) or '/S' not in el:
                missing.append(o)
                continue
            for k in ('/Alt', '/ActualText'):
                if k in el:
                    del el[k]
        pdf.save(out)
    return missing


if __name__ == '__main__':  # the app asks in a process of its own, so a damaged PDF can't stop the app
    import sys, json

    print(json.dumps(matched(sys.argv[1], sys.argv[2])))
