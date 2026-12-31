"""prepinput.py (#227, B1.1): the OCR text that intake takes off a scanned page is kept, and put back before apply.py reads its input.

Intake keeps the OCR text of an image-only page only when it reads like text (intake.py's textlike()). What it takes off a page is saved beside
intake.pdf, and a person decides page by page (lib/ocrpages.py) whether the page is a picture only or shows text a reader needs.

    save(ocr_pdf, out_dir, dropped, cjk)   intake.py: the hidden text of the dropped pages, before it is taken off -> the record for intake.json
    chosen(intake)                         {page: its decision} of the pages whose text a person asked for
    prepare(src)                           apply.py and verify.py: src with that text back on its pages, in a temporary file; None: nothing to put back
    lines(path, page)                      the saved words of a page with their places
    index_nodes(top)                       the nodes of an index of the tags (/ParentTree, /IDTree), read here, in apply.py and in verify.py; one without an end is refused
    stop_at_index_loop(pdf, step)          audit.py, apply.py and verify.py, first: such an index ends the program

The prepared file is src itself with the changed objects written after its end (an incremental update, ISO 32000-1 7.5.6), so every object keeps its
number: the work order names tags by them. src is never written. The page looks the same: the text is invisible, and that is checked pixel by pixel.
A page whose text can't be put back safely is left as it is, with the reason in `refused`."""

import atexit, collections, contextlib, hashlib, json, os, re, tempfile, zlib
from lib import pikeloops, plumb_fix, orphans, keptscans, support  # noqa: F401  (pikeloops: loops over a PDF's own lists; plumb_fix before pdfplumber: each character then carries the number of its marked content)
from lib import plainerrors
import pdfplumber, pikepdf

VERSION, FILE, BOXES = 1, 'no_text_kept.pdf', 'no_text_kept.json'
KEY, DECISIONS = 'no_text_kept', 'no_text_pages'  # in intake.json: ocr.no_text_kept and review.no_text_pages
PLAIN_WORDS = (
    15  # a restored page with this many words is listed in the report: its headings and lists are plain paragraphs
)
LONG_HEADING = f'its text has more than {PLAIN_WORDS} words, too many for one heading'
UNSAVED = 'its text could not be saved with its place on the page when this PDF was prepared'
CONTAINERS = {'Document', 'Part', 'Art', 'Sect', 'Div', 'NonStruct', 'DocumentFragment', 'Aside'}
DPI = 72
INDEX_LOOP = "the index of the PDF's tags leads back to itself, so it has no end"


class Refused(Exception):
    pass


def index_nodes(top):
    """Each node of an index of the tags (the number tree /ParentTree, the name tree /IDTree) once, a node before those under it, in their order. One that leads back to a
    node that it stands under has no end: Refused. A node that merely stands in two places is no loop. A list of /Kids can have an object number of
    its own, and a loop can lead through it alone, so it is followed as a node is."""
    above, done, todo = set(), set(), [(top, False)]  # above: what the object read now stands under
    while todo:
        o, finished = todo.pop()
        if finished:  # all that is under it was read
            above.remove(o.objgen)
            done.add(o.objgen)
            continue
        if not isinstance(o, (pikepdf.Dictionary, pikepdf.Array)):
            continue
        if o.is_indirect:
            if o.objgen in above:
                raise Refused(INDEX_LOOP)
            if o.objgen in done:
                continue
            above.add(o.objgen)
            todo.append((o, True))
        if isinstance(o, pikepdf.Array):
            todo += [(o[i], False) for i in reversed(range(len(o)))]
        else:
            yield o
            if '/Kids' in o:
                todo.append((o.Kids, False))


def index_nodes_or_stop(top, step: str):
    """index_nodes() for a step that can't go on without the index: a loop ends the program with the reason (exit 3)."""
    try:
        yield from index_nodes(top)
    except Refused as e:
        support.stop(step, f'{e}; a person must repair the tag tree')


def stop_at_index_loop(pdf, step: str) -> None:
    """Reads both indexes whole, that of the page's text and that of the tags' IDs, before a step does anything with the PDF. No tags, or no index:
    nothing to read."""
    root = pdf.Root.get('/StructTreeRoot')
    if isinstance(root, pikepdf.Dictionary):
        for key in ('/ParentTree', '/IDTree'):
            for _ in index_nodes_or_stop(root.get(key), step):
                pass


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _name(o):
    return pikepdf.Name(str(o))


def _ocr_forms(pg):
    """The names of OCRmyPDF's text forms in a page's resources, as intake.py's strip_ocr_layer() finds them."""
    return [
        str(k) for k in ((pg.obj.get('/Resources') or {}).get('/XObject') or {}).keys() if str(k).startswith('/OCR-')
    ]


def _inherited(obj, key):
    while obj is not None and key not in obj:
        obj = obj.get('/Parent')
    return None if obj is None else obj[key]


# ------------------------------------------------------------------ 1. intake: what is taken off is kept
def save(ocr_pdf, out_dir, dropped, cjk=None):
    """dropped: {page: {'words', 'tokens', 'text'}}. cjk: {page: how many Chinese, Japanese or Korean characters the check saw there}, for the pages it
    looked at. Writes FILE (the hidden text alone, no page image) and BOXES (each word's place), and returns the record. A page where nothing was read
    has no page in FILE; it is in the record all the same, with 0 tokens. Never stops intake: when the files can't be made, there are none, and the record
    has the words that were read and `failed` (why, for a person) with `error` (for the log). The pages still wait for a decision."""
    pages = {
        str(n): {
            'words': d['words'],
            'tokens': d['tokens'],
            'text': d['text'].replace('\r\n', '\n').strip(),
            'cjk': (cjk or {}).get(n),
        }
        for n, d in sorted(dropped.items())
    }
    try:
        return _save(ocr_pdf, out_dir, {n: dict(r) for n, r in pages.items()})
    except Exception as e:
        for f in (FILE, BOXES):  # half written, or an earlier intake's
            with contextlib.suppress(OSError):
                os.remove(os.path.join(out_dir, f))
        return {'version': VERSION, 'pages': pages, 'failed': UNSAVED, 'error': f'{type(e).__name__}: {e}'[:300]}


def _save(ocr_pdf, out_dir, pages):
    path = os.path.join(out_dir, FILE)
    with pikepdf.open(ocr_pdf) as src, pikepdf.new() as out:
        for n, r in pages.items():
            pg = src.pages[int(n) - 1]
            names = _ocr_forms(pg) if r['text'] else []
            if not names:
                continue
            new = pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=pikepdf.Array([float(v) for v in pg.mediabox]),
                Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary()),
            )
            crop, turn = _inherited(pg.obj, '/CropBox'), _inherited(pg.obj, '/Rotate')
            if crop is not None:
                new.CropBox = pikepdf.Array([float(v) for v in crop])
            if turn is not None:
                new.Rotate = int(turn)
            for k in names:
                new.Resources.XObject[k] = out.copy_foreign(pg.obj.Resources.XObject[k])
            new.Contents = out.make_stream(b'\n'.join(b'q %s Do Q' % k.encode() for k in names))
            out.pages.append(pikepdf.Page(out.make_indirect(new)))
            r['at'] = len(out.pages)
        if len(out.pages):
            out.save(path, deterministic_id=True)
        elif os.path.exists(path):
            os.remove(path)  # an earlier intake's, in the same folder
    kept = {'version': VERSION, 'pages': pages}
    boxes = {}
    if any('at' in r for r in pages.values()):
        kept['file'], kept['sha256'] = FILE, _sha(path)
        with pdfplumber.open(path) as pl:
            for n, r in pages.items():
                if 'at' not in r:
                    continue
                p = pl.pages[r['at'] - 1]
                boxes[n] = [
                    [w['text'], *(round(float(w[k]), 1) for k in ('x0', 'top', 'x1', 'bottom'))]
                    for w in p.extract_words(use_text_flow=True)
                ]
                p.close()
    with open(os.path.join(out_dir, BOXES), 'w', encoding='utf-8') as f:
        json.dump(boxes, f, ensure_ascii=False)
    return kept


def record(intake):
    k = ((intake or {}).get('ocr') or {}).get(KEY)
    return k if isinstance(k, dict) and isinstance(k.get('pages'), dict) else None


def saved(intake, page):
    """The record of a dropped page's saved text; {} when there is none (an older intake)."""
    return ((record(intake) or {}).get('pages') or {}).get(str(page)) or {}


def too_long(text):
    """Is this too much text for one heading? A heading takes all of a page's text, so it is for a title page. Chinese, Japanese and Korean have no spaces
    between words: two characters count as one word there."""
    return (
        sum(
            max(1, len(re.findall(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]', w)) // 2)
            for w in str(text or '').split()
            if re.search(r'\w', w)
        )
        > PLAIN_WORDS
    )


def chosen(intake):
    """{page: its decision} where a person asked for the page's text."""
    d = ((intake or {}).get('review') or {}).get(DECISIONS)
    return (
        {int(p): x for p, x in d.items() if str(p).isdigit() and isinstance(x, dict) and x.get('choice') == 'text'}
        if isinstance(d, dict)
        else {}
    )


def lines(path, page):
    """[[word, x0, top, x1, bottom]] of a dropped page, from the folder intake.pdf (path) is in; [] when none was saved."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(path)), BOXES), encoding='utf-8') as f:
            return json.load(f).get(str(page)) or []
    except (OSError, ValueError, AttributeError):
        return []


def page_text(path, intake, page):
    """(the text as it stands on the page, the same in the order it is drawn: lib/ocrfix.flow, what a correction is made from) of a page's saved text; None when
    it can't be read."""
    from lib import ocrfix

    r, f = saved(intake, page), os.path.join(os.path.dirname(os.path.abspath(path)), FILE)
    if 'at' not in r or not os.path.isfile(f) or _sha(f) != (record(intake) or {}).get('sha256'):
        return None
    with pdfplumber.open(f) as pl:
        p = pl.pages[r['at'] - 1]
        out = p.extract_text() or '', ocrfix.flow([{**c, 'mcid': 0, 'tag': 'P'} for c in p.chars])
        p.close()
    return out


# ------------------------------------------------------------------ 2. src with changed objects, every number kept
def _body(o):
    """A pikepdf object as it is written in a file."""
    if isinstance(o, pikepdf.Stream):
        raw = o.read_raw_bytes()
        d = pikepdf.Dictionary({k: v for k, v in o.items() if k != '/Length'})
        d.Length = len(raw)
        return d.unparse(resolved=True) + b'\nstream\n' + raw + b'\nendstream'
    return o.unparse(resolved=True)


def _compare(o):
    return (
        pikepdf.Dictionary(dict(o.items())).unparse(resolved=True)
        if isinstance(o, pikepdf.Stream)
        else o.unparse(resolved=True)
    )


def write_update(src, pdf, path):
    """Writes src plus every object of pdf (src, opened and changed in memory) that is new or differs. A stream that stood in src is never rewritten in
    place by a step here: it puts a new one in its place, so only its dictionary is compared."""
    with open(src, 'rb') as f:
        data = f.read()
    at = re.search(rb'startxref\s+(\d+)\s+%%EOF\s*$', data[-2048:])
    if at is None:
        raise Refused('the end of the PDF could not be read')
    prev = int(at.group(1))
    out, where = bytearray(data if data.endswith(b'\n') else data + b'\n'), {}
    with pikepdf.open(src) as was:
        if was.is_encrypted:
            raise Refused('the PDF is protected')
        now = [o.objgen for o in pdf.objects if isinstance(o, pikepdf.Object)]
        said = was.trailer.get('/Size')  # its numbers can have gaps, where objects were deleted
        size = max([n for n, _ in now] + [said - 1 if isinstance(said, int) else 0]) + 1
        for og in now:  # a number that was used again: no step here changes one in a PDF that intake made
            if og[1] and ((b := was.get_object(og)) is None or _compare(pdf.get_object(og)) != _compare(b)):
                raise Refused('an object that has to change was replaced before')
        for n in sorted(n for n, again in now if not again):
            o, b = pdf.get_object((n, 0)), was.get_object((n, 0))
            if isinstance(b, pikepdf.Object) and _compare(o) == _compare(b):
                continue
            where[n] = len(out)
            out += b'%d 0 obj\n' % n + _body(o) + b'\nendobj\n'
        keep = {k: v.unparse() for k, v in was.trailer.items() if k in ('/Root', '/Info', '/ID')}
    runs = []
    for n in sorted(where):
        if runs and runs[-1][-1] == n - 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    entries = b' '.join(k.encode() + b' ' + v for k, v in keep.items())
    start = len(out)
    if data[prev : prev + 4] == b'xref':
        out += b'xref\n' + b''.join(
            b'%d %d\n' % (r[0], len(r)) + b''.join(b'%010d 00000 n \n' % where[n] for n in r) for r in runs
        )
        out += b'trailer\n<< %s /Size %d /Prev %d >>\n' % (entries, size, prev)
    else:  # the file keeps its list of objects in a stream: so does the update
        runs.append([size]) if not runs or runs[-1][-1] != size - 1 else runs[-1].append(size)
        where[size] = start
        table = zlib.compress(b''.join(b'\x01' + where[n].to_bytes(5, 'big') + b'\x00\x00' for r in runs for n in r))
        out += (
            b'%d 0 obj\n<< /Type /XRef /W [1 5 2] /Index [%s] /Filter /FlateDecode /Length %d %s /Size %d /Prev %d >>\nstream\n'
            % (size, b' '.join(b'%d %d' % (r[0], len(r)) for r in runs), len(table), entries, size + 1, prev)
            + table
            + b'\nendstream\nendobj\n'
        )
    out += b'startxref\n%d\n%%%%EOF\n' % start
    with open(path, 'wb') as f:
        f.write(out)


# ------------------------------------------------------------------ 3. the text, marked and tagged
def _marked(form, numbers=None):
    """The form's content with each printed line (one text object) marked: numbers {line: MCID}, a line without one is decoration; None: every line, in order."""
    out, at, open_ = [], -1, 0
    for ins in pikepdf.parse_content_stream(form):
        op = str(ins.operator)
        if op in ('BDC', 'BMC', 'EMC'):
            continue  # OCRmyPDF writes none; the numbers are given here
        if op == 'BT':
            at += 1
            m = at if numbers is None else numbers.get(at)
            out.append(
                ([pikepdf.Name.P, pikepdf.Dictionary(MCID=m)], pikepdf.Operator('BDC'))
                if m is not None
                else ([pikepdf.Name.Artifact], pikepdf.Operator('BMC'))
            )
            open_ += 1
        out.append((ins.operands, ins.operator))
        if op == 'ET':
            out.append(([], pikepdf.Operator('EMC')))
            open_ -= 1
    if open_:
        raise Refused('its saved text could not be read')
    return pikepdf.unparse_content_stream(out)


def _lines_of(kept_path, wanted, folder):
    """{page: (paragraphs, words)} from the saved file: each paragraph a list of (form's place, line), in the order it is read."""
    trial, out = os.path.join(folder, 'lines.pdf'), {}
    with pikepdf.open(kept_path) as k:
        for n, r in wanted.items():
            xo = k.pages[r['at'] - 1].obj.Resources.XObject
            for i, name in enumerate(_ocr_forms(k.pages[r['at'] - 1])):
                form = xo[name] = k.make_stream(
                    _marked(xo[name]),
                    {a: b for a, b in xo[name].items() if a not in ('/Length', '/Filter', '/DecodeParms')},
                )
                form.StructParents = i
        k.save(trial)
    with pikepdf.open(trial) as t:  # the numbers of the forms in the file as it was saved
        keys = {
            n: {
                t.pages[r['at'] - 1].obj.Resources.XObject[name].objgen[0]: i
                for i, name in enumerate(_ocr_forms(t.pages[r['at'] - 1]))
            }
            for n, r in wanted.items()
        }
    with pdfplumber.open(trial) as pl:
        for n, r in wanted.items():
            p, by = pl.pages[r['at'] - 1], collections.OrderedDict()
            for c in p.chars:
                if c.get('mcid') is not None:
                    by.setdefault((keys[n][c['mcs']], c['mcid']), []).append(c)
            by = {m: cs for m, cs in by.items() if any(c['text'].strip() for c in cs)}
            words = [w['text'] for w in p.extract_words(use_text_flow=True)]
            p.close()
            if not by:
                raise Refused(f'PDF {n}: its saved text has no words')
            out[n] = orphans.paragraphs(list(by), by, max(c['x1'] for cs in by.values() for c in cs)), words
    os.remove(trial)
    return out


def _kids(e):
    k = e.get('/K')
    return list(k) if isinstance(k, pikepdf.Array) else [] if k is None else [k]


def _set_children(e, ks):
    """Not through apply.py's tree_set(): the open PDF is prepare()'s own, saved to a temporary file and closed before apply.py opens that file and keeps an index of its tags."""
    e.K = pikepdf.Array(ks)


def _tag(e):
    return isinstance(e, pikepdf.Dictionary) and '/S' in e


def _places(pdf, wanted):
    """{page: (parent, how many of its children come first, the page's own picture or None)}: beside the page's picture, else after the last text or
    picture of the pages before it. The tree is walked once; one whose tags lead back to themselves has no end, so no text is put back on it, and
    apply.py stops with the reason when it reads the tags (lib/apply_tree.py)."""
    st = pdf.Root.get('/StructTreeRoot')
    if st is None:
        raise Refused('the PDF has no tags')
    num = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
    roles = {str(k): str(v) for k, v in (st.get('/RoleMap') or {}).items()}

    def kind(e):
        t, seen = str(e.S), set()
        while t in roles and t not in seen:
            seen.add(t)
            t = roles[t]
        return t[1:]

    last, figure, order = {}, {}, 0  # {page: (order, parent, child)} by content
    stack = [(k, st, i, None, None, frozenset()) for i, k in reversed(list(enumerate(_kids(st)))) if _tag(k)]
    # block: (parent, place) of the nearest tag above, or this one, that stands in a container; above: the tags that it stands in
    while stack:
        e, par, i, pg, block, above = stack.pop()
        if e.is_indirect:  # every loop leads through a tag with an object number of its own
            if e.objgen in above:
                raise Refused('the tags lead back to a tag that they stand in, so they have no end')
            above |= {e.objgen}
        pg = num.get(e.Pg.objgen) if '/Pg' in e else pg
        if par.objgen == st.objgen or kind(par) in CONTAINERS and (block is None or block[2]):
            block = (par, i, kind(e) in CONTAINERS)
        own = {
            pg
            if isinstance(k, int)
            else num.get(k.Pg.objgen)
            if isinstance(k, pikepdf.Dictionary) and '/Pg' in k
            else pg
            for k in _kids(e)
            if not _tag(k)
        }
        for q in own - {None}:
            order += 1
            last[q] = (order, block, e)
            if q in wanted and kind(e) == 'Figure':
                figure.setdefault(q, []).append((block, e))
        stack += [(k, e, j, pg, block, above) for j, k in reversed(list(enumerate(_kids(e)))) if _tag(k)]
    out, doc = {}, next((k for k in _kids(st) if _tag(k)), None)
    if doc is None:
        raise Refused('the PDF has no tags')
    for n in wanted:
        fs = figure.get(n) or []
        at = fs[-1][0] if fs else next((last[q][1] for q in range(n, 0, -1) if q in last), None)
        if at is None or at[2] and not fs:
            at = (doc, -1, True)  # nothing before it: the document's first child
        if at[0].objgen == st.objgen:
            at = (doc, len(_kids(doc)) - 1 if fs or any(q in last for q in range(1, n)) else -1, True)
        out[n] = (at[0], at[1] + 1, fs[0][1] if len(fs) == 1 else None)
    return out


def _leaf(node):
    """The number tree's last leaf, and the nodes above it. Refused when any part of the tree leads back to itself."""
    collections.deque(index_nodes(node), maxlen=0)  # read to its end
    way = [node]
    while '/Nums' not in way[-1] and len(way[-1].get('/Kids') or []):
        way.append(way[-1].Kids[-1])
    return way


def _next_key(st):
    top = -1
    for n in index_nodes(st.ParentTree):
        a = n.get('/Nums') or []
        top = max([top] + [int(a[i]) for i in range(0, len(a) - 1, 2)])
    return max(top + 1, int(st.get('/ParentTreeNextKey', 0)))


def put_back(pdf, kept_path, wanted, folder):
    """Puts the saved text of the pages in wanted {page: {'at', 'decision', ...}} on their pages of pdf, in memory. Returns the log's rows."""
    grouped = _lines_of(kept_path, wanted, folder)
    places = _places(pdf, set(wanted))
    st = pdf.Root.StructTreeRoot
    if '/ParentTree' not in st:
        raise Refused('the PDF has no index of its tags')
    rows, new_kids, key = [], collections.defaultdict(list), _next_key(st)
    way = _leaf(st.ParentTree)  # the new entries go at its end
    with pikepdf.open(kept_path) as k:
        for n in sorted(wanted):
            pg, r, (paras, words) = pdf.pages[n - 1], wanted[n], grouped[n]
            level = r['decision'].get('heading')
            level = level if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= 6 else None
            res = pikepdf.Dictionary(dict((_inherited(pg.obj, '/Resources') or pikepdf.Dictionary()).items()))
            res.XObject = pikepdf.Dictionary(dict((res.get('/XObject') or pikepdf.Dictionary()).items()))
            if any(str(x).startswith('/OCR-') for x in res.XObject.keys()):
                raise Refused(f'PDF {n}: the page has OCR text already')
            of = {m: pi for pi, ms in enumerate(paras) for m in ms}
            draws = []
            stms = {}
            arrays = {}
            for i, name in enumerate(_ocr_forms(k.pages[r['at'] - 1])):
                num = {m[1]: j for j, m in enumerate(sorted(m for m in of if m[0] == i))}
                form = pdf.copy_foreign(k.pages[r['at'] - 1].obj.Resources.XObject[name])
                form.write(_marked(form, num))
                form.StructParents = key + len(arrays)
                res.XObject[name] = form
                draws.append(b'q %s Do Q\n' % name.encode())
                stms[i] = (form, num)
                arrays[i] = [None] * len(num)
            par, at, fig = places[n]
            els = []
            for ms in [[m for p in paras for m in p]] if level else paras:
                e = pdf.make_indirect(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.StructElem,
                        S=pikepdf.Name(f'/H{level}' if level else '/P'),
                        P=par,
                        Pg=pg.obj,
                        K=pikepdf.Array(
                            [
                                pikepdf.Dictionary(Type=pikepdf.Name.MCR, Pg=pg.obj, Stm=stms[i][0], MCID=stms[i][1][m])
                                for i, m in ms
                            ]
                        ),
                    )
                )
                els.append(e)
                for i, m in ms:
                    arrays[i][stms[i][1][m]] = e
            for i in sorted(arrays):
                if '/Nums' not in way[-1]:
                    way[-1].Nums = pikepdf.Array()
                way[-1].Nums.append(key)
                way[-1].Nums.append(pdf.make_indirect(pikepdf.Array(arrays[i])))
                key += 1
            for nd in way[1:]:
                if '/Limits' in nd:
                    nd.Limits = pikepdf.Array([nd.Limits[0], key - 1])
            st.ParentTreeNextKey = key
            pg.obj.Resources = res
            old = pg.obj.get('/Contents')
            pg.obj.Contents = pikepdf.Array(
                [
                    pdf.make_stream(b''.join(draws)),
                    *(list(old) if isinstance(old, pikepdf.Array) else [] if old is None else [old]),
                ]
            )
            new_kids[par.objgen].append((at, els, par))
            rows.append(
                {
                    'page': n,
                    'words': len(words),
                    'paragraphs': len(els),
                    'read_as': f'H{level}' if level else 'P',
                    'text': ' '.join(words),
                    'tags': [f'{e.objgen[0]} {e.objgen[1]}' for e in els],
                    'figure': f'{fig.objgen[0]} {fig.objgen[1]}' if fig is not None and fig.is_indirect else None,
                    **{
                        a: r['decision'].get(a)
                        for a in ('picture', 'reviewer', 'recorded', 'session')
                        if r['decision'].get(a)
                    },
                }
            )
    for more in new_kids.values():  # a tag's children are written once, from the last place to the first
        par = more[0][2]
        ks = _kids(par)
        for at, els, _ in sorted(more, key=lambda x: -x[0]):
            ks[at:at] = els
        _set_children(par, ks)
    return rows


# ------------------------------------------------------------------ 4. the prepared input
class Prepared:
    """path: the file to read instead of src. rows: what was put back. refused: [{'page', 'why'}]."""

    def __init__(self, src):
        self.src, self.path, self.rows, self.refused, self.sha256, self._dir = src, src, [], [], None, None

    def close(self):
        if self._dir:
            self._dir.cleanup()
            self._dir = None
            self.path = self.src

    def log(self):
        return {'pages': self.rows, 'refused': self.refused, **({'input_sha256': self.sha256} if self.sha256 else {})}


def _differs(a, b, pages, rows):
    """{page: why} where the prepared page doesn't look as it did, or its text isn't the saved words."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    bad = {}
    with contextlib.closing(pdfium.PdfDocument(a)) as x, contextlib.closing(pdfium.PdfDocument(b)) as y:
        if len(x) != len(y):
            return dict.fromkeys(pages, 'the number of pages changed')
        for n in pages:
            if x[n - 1].render(scale=DPI / 72).to_pil().tobytes() != y[n - 1].render(scale=DPI / 72).to_pil().tobytes():
                bad[n] = 'the page would look different'
    with pdfplumber.open(b) as pl:
        for r in rows:
            p = pl.pages[r['page'] - 1]
            got = ' '.join(w['text'] for w in p.extract_words(use_text_flow=True))
            p.close()
            if ' '.join(got.split()) != ' '.join(r['text'].split()):
                bad.setdefault(r['page'], 'its saved text did not come back whole')
    return bad


def prepare(src):
    """The input apply.py reads: a Prepared, or None when no page's text was asked for (or src has no intake record that is its own)."""
    j = keptscans._record(src)
    want = chosen(j)
    if not want or not keptscans._this_file(src, j):
        return None
    out, rec = Prepared(src), record(j)
    dropped = set((j.get('ocr') or {}).get('image_pages_without_text') or [])
    wanted = {}
    path = os.path.join(os.path.dirname(os.path.abspath(src)), FILE)

    def no(n, why):
        out.refused.append({'page': n, 'why': why})

    whole = (
        'its text was not saved when this PDF was prepared'
        if not rec
        else 'the file with its text is missing'
        if rec.get('file') and not os.path.exists(path)
        else 'the file with its text has changed'
        if rec.get('file') and _sha(path) != rec.get('sha256')
        else ''
    )
    for n in sorted(want):
        r = saved(j, n)
        if n not in dropped:
            no(n, 'it kept its OCR text')
        elif whole:
            no(n, whole)
        elif 'at' not in r:
            no(n, rec['failed'] if rec.get('failed') and r.get('text') else 'no text was read on it')
        elif want[n].get('heading') and too_long(r.get('text')):
            no(n, LONG_HEADING)
        else:
            wanted[n] = {**r, 'decision': want[n]}
    if not wanted:
        return out
    out._dir = tempfile.TemporaryDirectory(prefix='prepared-input-')
    atexit.register(out.close)
    target = os.path.join(out._dir.name, 'input.pdf')
    while wanted:
        try:
            with pikepdf.open(src) as pdf:
                rows = put_back(pdf, path, wanted, out._dir.name)
                write_update(src, pdf, target)
        except (Refused, pikepdf.PdfError, KeyError, AttributeError, IndexError, TypeError, ValueError) as e:
            n = re.match(r'PDF (\d+): ', str(e)) if isinstance(e, Refused) else None
            if not isinstance(e, Refused):
                plainerrors.note('the text could not be put back', e)
            for q in [int(n.group(1))] if n else list(wanted):
                no(
                    q,
                    str(e)[n.end() :] if n else str(e) if isinstance(e, Refused) else 'the text could not be put back',
                )
                wanted.pop(q)
            continue
        bad = _differs(src, target, sorted(wanted), rows)
        if not bad:
            out.path, out.rows, out.sha256 = target, rows, _sha(target)
            return out
        for n, why in bad.items():
            no(n, why)
            wanted.pop(n)
    out.close()
    return out


def check(src, prepared, said):
    """For verify.py: {'pages', 'problems': [{'page', 'kind', 'why'}]}. What a person asked for (intake.json), what apply.py says it did (said: its log's
    restored_text) and the text in the input made again here have to agree. The saved words are compared with intake.json's own copy, which another
    reader took from the page before the text was taken off. kind 'text': the page's text is not the saved text; 'missing': it isn't in the PDF."""
    j = keptscans._record(src) if prepared else None
    want = chosen(j)
    said = said if isinstance(said, dict) else {}
    done = {r['page']: r for r in said.get('pages') or []}
    mine = {r['page']: r for r in (prepared.rows if prepared else [])}
    bad = []
    squash = lambda t: re.sub(r'\s+', '', str(t or ''))
    for n in sorted(set(want) | set(done)):
        if n not in want:
            bad.append({'page': n, 'kind': 'text', 'why': 'text was put on this page and no person asked for it'})
        elif n not in done:
            bad.append(
                {
                    'page': n,
                    'kind': 'missing',
                    'why': next(
                        (x['why'] for x in said.get('refused') or [] if x.get('page') == n),
                        'the page still has no text',
                    ),
                }
            )
        elif (
            n not in mine
            or squash(mine[n]['text']) != squash(done[n].get('text'))
            or squash(done[n].get('text')) != squash(saved(j, n).get('text'))
        ):
            bad.append({'page': n, 'kind': 'text', 'why': 'its text is not the text that was saved'})
    return {'pages': sorted(done), 'problems': bad}
