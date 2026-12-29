"""lib/tagdiff.py: what a hand edit changed in the tags (#101): reading order, tables, headings, tags removed. For
lib/handedit.py's changed(), which already holds both files' characters from its one pdfplumber pass.

    from lib import tagdiff
    els = tagdiff.walk(path, chars, imgs)          # [{role, style, page, depth, runs, kids, seq, attrs, own, text, at}], tree order
    d   = tagdiff.compare(base_path, edited_path, base_chars, edited_chars, base_imgs, edited_imgs)
        # {'tags_compared': True, 'order_pages': [{page, moved, text}], 'tables': [{page, change, …}],
        #  'headings': [{page, change, text, …}], 'tags_removed': [{page, role, text, now}],
        #  'roles': [{page, text, before, after}], 'lists': [{page, change, items, text}]}, with 'tags_rebuilt': True
        # when most tags have no match, '<key>_total' when a list was cut at CAP, or {'tags_compared': False, 'tags_why'}

chars: {page: [pdfplumber characters with 'mcid', 'mcs', 'tag' and 'pg']}, as lib/handedit.read() gives them (lib/plumb_fix
must have patched pdfplumber). Tags are matched by role and by what they hold (their text with all white space taken out,
or for a tag with no text its page and how many runs it holds), never by object number: an Acrobat save renumbers every
object. So a pair of tags holding the same text read in a new order is seen once, as one moved. Tags with the same key
(identical text, or none: two figures) are told apart by where they are drawn (#183): a key held the same number of times in
both files, every one with a place (`at`: its first character, or its image's box from imgs: {page: [{box, mcid}]} as
lib/handedit.read() gives them, or a layout /BBox, which is how a figure drawn as vector art is placed), is split by the rank of those places on the page, so a swap is seen and a small move or a
save with new object numbers is not. Any other key is matched as before (a tag drawn nowhere has no place). Reading order is compared over the whole PDF, so a section moved to another place in the order is
listed by its pages even when each page reads as before. Lost figures are lib/handedit's figures_lost, never a removed tag;
text that is gone from a page is a text change there, never a removed tag. Neither file is written to.
"""

import re, difflib, collections
from lib import gaptext, readorder, pikeloops, plpages  # noqa: F401
import pikepdf

CAP = 200  # entries kept per list; the full count goes in '<key>_total'
REBUILT = 0.5  # more than this share of the base file's text tags with no match: the tags were rebuilt
REBUILT_MIN = 20  # ... counted only when it has at least this many (a tiny PDF is listed, never called rebuilt)
CLIP = 60
TAG_LISTS = ('order_pages', 'tables', 'headings', 'tags_removed', 'roles', 'lists')  # the lists compare() returns
HEADING = re.compile(r'H[1-6]?')
SECTIONS = ('THead', 'TBody', 'TFoot')
INLINE = ('Span', 'NonStruct', 'Private')  # a tag that only wraps text: what a reader hears is its parent's role (#182)
NOT_BLOCK = ('Document', 'L', 'Table', 'TR') + SECTIONS
ROLE_WORDS = {
    'P': 'paragraph',
    'LBody': 'list item',
    'LI': 'list item',
    'Lbl': 'list label',
    'L': 'list',
    'Caption': 'caption',
    'Span': 'span',
    'BlockQuote': 'block quote',
    'Quote': 'quote',
    'Note': 'note',
    'Code': 'code',
    'Reference': 'reference',
    'Link': 'link',
    'TOC': 'table of contents',
    'TOCI': 'contents entry',
    'Formula': 'formula',
}


def _kids(n):
    k = n.get('/K')
    return [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])


def _key(t):
    return re.sub(r'\s+', '', t or '')


def _clip(t):
    t = re.sub(r'\s+', ' ', t or '').strip()
    return t if len(t) <= CLIP else t[: CLIP - 1].rstrip() + '…'


def _table_attrs(n):
    """Scope, RowSpan and ColSpan of a table cell, from its /A (one dictionary or an array of them, /O /Table)."""
    a = n.get('/A')
    out = {}
    for d in a if isinstance(a, pikepdf.Array) else [a] if a is not None else []:
        if isinstance(d, pikepdf.Dictionary) and str(d.get('/O')) == '/Table':
            for k in ('/Scope', '/RowSpan', '/ColSpan'):
                if k in d:
                    out[k[1:]] = str(d[k]).lstrip('/')
    return out


def _box(n, pg, pdf):
    """(page, top, x0) of a tag's layout /BBox (its /A, /O /Layout), with top counted down from the page's top as pdfplumber
    does; None when it has none or the page is unknown (#183: a figure drawn as vector art has no image to place it by)."""
    a = n.get('/A')
    for d in a if isinstance(a, pikepdf.Array) else [a] if a is not None else []:
        if (
            isinstance(d, pikepdf.Dictionary)
            and str(d.get('/O')) == '/Layout'
            and '/BBox' in d
            and pg
            and 0 < pg <= len(pdf.pages)
        ):
            try:
                page = pdf.pages[pg - 1]
                mb = [float(v) for v in page.mediabox]
                turn, up = page.obj, 0
                while '/Rotate' not in turn and '/Parent' in turn and up < 30:
                    turn, up = turn.Parent, up + 1  # /Rotate is inherited
                turn = int(turn.get('/Rotate', 0)) % 360
                x0, top, _, _ = plpages.as_seen([float(v) for v in d['/BBox']], mb, turn)
                left, above = (
                    (mb[1], -mb[0]) if turn in (90, 270) else (mb[0], -mb[1])
                )  # pdfplumber counts from the sheet's own corner
                return (pg, top + above, x0 + left)
            except (TypeError, ValueError, IndexError, pikepdf.PdfError):
                return None
    return None


def walk(path, chars, imgs=None):
    """Every structure element in tree order: role (RoleMap applied), style (as tagged), page, depth, runs (its own marked
    content, (page, stream, mcid)), obj ("N G", None when direct),
    kids (indexes), seq (its kids in /K order: ('run', key) or ('el', index)), attrs (a table
    cell's Scope and spans), box (its layout /BBox as a place, see at), own (its own runs' text), text (a heading's or table cell's whole text, nested tags
    included; own for any other tag) and at ((page, top, x0) of its first character, else of its first image in imgs, else
    its layout /BBox; None when it has none of these, #183). None when the file has no tag tree."""
    by = collections.defaultdict(list)
    for pg, cs in chars.items():
        for c in cs:
            if c.get('mcid') is not None:
                by[(pg, c.get('mcs'), c['mcid'])].append(c)

    def heard(cs):
        return gaptext.gap_text(cs, lambda pg: chars.get(pg, []))

    out = []
    with pikepdf.open(path) as pdf:
        st = pdf.Root.get('/StructTreeRoot')
        if st is None:
            return None
        pidx = {p.obj.objgen: i + 1 for i, p in enumerate(pdf.pages)}
        rm = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in (st.get('/RoleMap') or {}).items()}

        def mapped(s):
            seen = set()
            while s in rm and s not in seen:
                seen.add(s)
                s = rm[s]
            return s

        def pg_of(n, pg):
            p = n.get('/Pg')
            return pidx.get(p.objgen, pg) if isinstance(p, pikepdf.Dictionary) else pg

        stack, seen = [(k, None, None, 0) for k in reversed(_kids(st))], set()
        while stack:
            n, par, pg, depth = stack.pop()
            if not isinstance(n, pikepdf.Dictionary) or str(n.get('/Type')) in ('/MCR', '/OBJR') or depth > 40:
                continue
            if n.is_indirect:
                if n.objgen in seen:
                    continue
                seen.add(n.objgen)
            pg = pg_of(n, pg)
            style = str(n.get('/S', '')).lstrip('/')
            e = {
                'role': mapped(style),
                'style': style,
                'page': pg,
                'depth': depth,
                'runs': [],
                'kids': [],
                'seq': [],
                'attrs': {},
                'obj': f'{n.objgen[0]} {n.objgen[1]}' if n.is_indirect else None,
            }  # "N G" as the work order names it (#105)
            i = len(out)
            out.append(e)
            if par is not None:
                out[par]['kids'].append(i)
                out[par]['seq'].append(('el', i))
            if e['role'] in ('TH', 'TD'):
                e['attrs'] = _table_attrs(n)
            e['box'] = _box(n, pg_of(n, pg), pdf)
            for k in _kids(n):
                r = None
                if isinstance(k, int):
                    r = (pg, None, int(k))
                elif isinstance(k, pikepdf.Dictionary) and str(k.get('/Type')) == '/MCR' and '/MCID' in k:
                    stm = k.get('/Stm')
                    r = (pg_of(k, pg), stm.objgen[0] if isinstance(stm, pikepdf.Stream) else None, int(k.MCID))
                if r:
                    e['runs'].append(r)
                    e['seq'].append(('run', r))
            if e['runs'] and e['runs'][0][0]:
                e['page'] = e['runs'][0][0]
            for k in reversed(_kids(n)):
                stack.append((k, i, pg, depth + 1))
    pics = collections.defaultdict(dict)
    for pg, ims in (imgs or {}).items():
        for i in ims:
            if i.get('mcid') is not None and i.get('box'):
                pics[pg].setdefault(i['mcid'], i['box'])

    def place(runs):
        for r in runs:
            cs = by.get(r)
            if cs:
                return (r[0], cs[0].get('top'), cs[0].get('x0'))
        for r in runs:
            b = pics.get(r[0], {}).get(r[2]) if r[1] is None else None
            if b:
                return (r[0], b[1], b[0])
        return None

    memo = {}

    def all_chars(i, depth=0):
        if i in memo:
            return memo[i]
        cs = []
        for kind, x in out[i]['seq']:
            if kind == 'run':
                cs += by.get(x, [])
            elif depth < 40:
                cs += all_chars(x, depth + 1)
        memo[i] = cs
        return cs

    for i in range(len(out) - 1, -1, -1):  # children come after their parent: fill them first
        e = out[i]
        e['own'] = heard([c for r in e['runs'] for c in by.get(r, [])]) if e['runs'] else ''
        e['at'] = place(e['runs']) or e.get('box')
        # the whole text only where it is compared (a heading, a table cell): a Document's would be the whole PDF's
        e['text'] = heard(all_chars(i)) if HEADING.fullmatch(e['role'] or '') or e['role'] in ('TH', 'TD') else e['own']
        if e['page'] is None:  # a grouping tag with no /Pg: the page of its first kid that has one
            e['page'] = next((out[k]['page'] for k in e['kids'] if out[k]['page']), None)
    return out


def _owners(els):
    """The tags that hold marked content of their own, in tree order (what a reader hears, tag by tag)."""
    return [e for e in els if e['runs']]


def _okey(e):
    t = _key(e['own'])
    return (e['role'], t) if t else (e['role'], e['page'], len(e['runs']))


def _pairs(a, b):
    """Index pairs (i in a, j in b) of the longest matching runs of two key lists."""
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return [(blk.a + k, blk.b + k) for blk in sm.get_matching_blocks() for k in range(blk.size)]


def _split_twins(es, ks, other):
    """ks with each key that the two files hold the same number of times (more than once), every one drawn somewhere, made
    (key, rank), the rank by place on the page (page, top, x0, tree order): twins are told apart by where they are (#183)."""
    out = list(ks)
    for k, n in collections.Counter(ks).items():
        if n < 2 or other.get(k) != n:
            continue
        idx = [i for i, x in enumerate(ks) if x == k]
        if any(not (es[i]['at'] and None not in es[i]['at']) for i in idx):
            continue
        for r, i in enumerate(
            sorted(idx, key=lambda i: (es[i]['at'][0], round(es[i]['at'][1]), round(es[i]['at'][2]), i))
        ):
            out[i] = (k, r)
    return out


def moved(base, ed):
    """The edited file's tags (elements of ed, tree order) that hold content in both files and are read at a new place in the
    order, each with a page. Tags only in one file (new, removed, text changed) never count."""
    ob, oe = _owners(base), _owners(ed)
    kb, ke = [_okey(e) for e in ob], [_okey(e) for e in oe]
    cb, ce = collections.Counter(kb), collections.Counter(ke)
    kb, ke = _split_twins(ob, kb, ce), _split_twins(oe, ke, cb)
    common = collections.Counter(kb) & collections.Counter(ke)

    def only(es, ks):
        left, out = dict(common), []
        for e, k in zip(es, ks):
            if left.get(k, 0) > 0:
                left[k] -= 1
                out.append((e, k))
        return out

    a, b = only(ob, kb), only(oe, ke)
    kept = {j for _, j in _pairs([k for _, k in a], [k for _, k in b])}
    return [e for j, (e, _) in enumerate(b) if j not in kept and e['page']]


def order(base, ed):
    """Pages where tags that hold content in both files are read at a new place in the order: [{page, moved, text}], page
    order; text is the first moved tag's."""
    pages = {}
    for e in moved(base, ed):
        p = pages.setdefault(e['page'], {'page': e['page'], 'moved': 0, 'text': _clip(e['own'] or e['text'])})
        p['moved'] += 1
    return [pages[p] for p in sorted(pages)]


TAG_CLIP = 80  # characters of a tag's text in what the AI check sends (#103)


def _flat(t):
    return re.sub(r'\s+', ' ', t or '').strip()[:TAG_CLIP]


def page_order(ed, mv, page, n=60):
    """What the AI check reads of one page's reading order (#103): the page's content-owning tags in the new tree order,
    [{role, text, moved?, read_after?}]. mv: moved()'s tags. A moved tag read right after a tag of another page says so
    (read_after: {page, text}), so a section moved elsewhere shows even when the page reads as before. Over n tags, the
    ones within two places of a moved tag are kept first. Returns (tags, how many were left out)."""
    own = _owners(ed)
    ids = {id(e) for e in mv}
    idx = [i for i, e in enumerate(own) if e['page'] == page]
    total = len(idx)
    if total > n:
        near = [
            i for k, i in enumerate(idx) if any(id(own[idx[j]]) in ids for j in range(max(0, k - 2), min(total, k + 3)))
        ]
        idx = (near or idx)[:n]
    out = []
    for i in idx:
        e = own[i]
        t = {'role': e['role'], 'text': _flat(e['own'])}
        if id(e) in ids:
            t['moved'] = True
            if i and own[i - 1]['page'] not in (None, page):
                t['read_after'] = {'page': own[i - 1]['page'], 'text': _flat(own[i - 1]['own'])}
        out.append(t)
    return out, total - len(out)


def containers(els):
    """The elements as lib/readorder.py's entries: one per section or Div, with its parent container, its first and last
    PDF pages (from the marked content below it), the pages between them that hold some of it, and skip for a container of
    figures or notes."""
    n = len(els)
    cont = [readorder.is_container(e['style'], e['role']) for e in els]
    up = [None] * n
    for i, e in enumerate(els):
        for k in e['kids']:
            up[k] = i
    par = []
    for i in range(n):
        j = up[i]
        while j is not None and not cont[j]:
            j = up[j]
        par.append(j)
    on = [None] * n
    for i in range(n - 1, -1, -1):  # children come after their parent
        on[i] = {r[0] for r in els[i]['runs'] if r[0]}.union(*(on[k] for k in els[i]['kids']))
    return [
        {
            'id': i,
            'parent': par[i],
            'style': e['style'],
            'first': min(on[i], default=None),
            'last': max(on[i], default=None),
            'ranges': readorder.ranges(on[i]),
            'depth': e['depth'],
            'text': _clip(e['own']),
            'skip': readorder.skip(e['role'], [els[k]['role'] for k in e['kids']]),
        }
        for i, e in enumerate(els)
        if cont[i]
    ]


def read_away(ed, pages):
    """Containers of the edited file that lib/readorder.py reads away from their printed place (out_of_order) or well after
    it (read_late), for the AI check: {page: [{tag, pages: [first, last], text, read_between | read_after_page}]} for each
    page in `pages` that the container touches."""
    ents = containers(ed)
    flagged = readorder.out_of_order(ents)
    late = readorder.read_late(ents, [x['i'] for x in flagged])
    out = {p: [] for p in pages}

    def put(x, extra):
        e = ents[x['i']]
        for p in pages:
            if e['first'] is not None and e['first'] <= p <= e['last']:
                out[p].append({'tag': e['style'], 'pages': [e['first'], e['last']], 'text': e['text'], **extra})

    for x in flagged:
        put(x, {'read_after_page': x['after']} if 'after' in x else {'read_between': [x['prev'], x['next']]})
    for x in late:
        put(x, {'read_after_page': x['after']})
    return out


def headings(base, ed):
    """Headings added, removed or given a new level: [{page, change: added|removed|level, text, level | before, after}].
    Paired by their text (in order), so a heading whose words changed is one removed and one added."""
    hb = [e for e in base if HEADING.fullmatch(e['role'] or '')]
    he = [e for e in ed if HEADING.fullmatch(e['role'] or '')]
    pairs = _pairs([_key(e['text']) for e in hb], [_key(e['text']) for e in he])
    pa, pe, out = {i for i, _ in pairs}, {j for _, j in pairs}, []
    free = collections.defaultdict(list)  # a heading read at another place (a moved section) is paired too:
    for j, e in enumerate(he):  # its move is order_pages', not a heading removed and one added
        if j not in pe:
            free[_key(e['text'])].append(j)
    for i, e in enumerate(hb):
        if i not in pa and free.get(_key(e['text'])):
            j = free[_key(e['text'])].pop(0)
            pairs.append((i, j))
            pa.add(i)
            pe.add(j)
    for i, j in pairs:
        if hb[i]['role'] != he[j]['role']:
            out.append(
                {
                    'page': he[j]['page'],
                    'change': 'level',
                    'text': _clip(he[j]['text']),
                    'before': hb[i]['role'],
                    'after': he[j]['role'],
                }
            )
    out += [
        {'page': e['page'], 'change': 'removed', 'text': _clip(e['text']), 'level': e['role']}
        for i, e in enumerate(hb)
        if i not in pa
    ]
    out += [
        {'page': e['page'], 'change': 'added', 'text': _clip(e['text']), 'level': e['role']}
        for j, e in enumerate(he)
        if j not in pe
    ]
    return sorted(out, key=lambda x: (x['page'] or 0, ('level', 'removed', 'added').index(x['change'])))


def _row_els(els, i, depth=0):
    """A table's rows (through THead/TBody/TFoot), each the indexes of its TH/TD cells."""
    rows = []
    for k in els[i]['kids']:
        r = els[k]['role']
        if r == 'TR':
            rows.append([c for c in els[k]['kids'] if els[c]['role'] in ('TH', 'TD')])
        elif r in SECTIONS and depth < 3:
            rows += _row_els(els, k, depth + 1)
    return rows


def _rows(els, i):
    """A table's rows, each a list of (TH|TD, scope, rowspan, colspan, text key)."""
    return [
        [
            (
                els[c]['role'],
                els[c]['attrs'].get('Scope', ''),
                els[c]['attrs'].get('RowSpan', '1'),
                els[c]['attrs'].get('ColSpan', '1'),
                _key(els[c]['text']),
            )
            for c in row
        ]
        for row in _row_els(els, i)
    ]


def grid(els, index, rows=30, cell=40):
    """One table as the AI check reads it (#103): the index-th Table of els as {page, rows: [text], rows_total}, one text per row
    numbered from 0 as in the work order's row_shapes: cells joined by " | ", each "[TH Column] text" with its Scope, and
    RowSpan / ColSpan when they are not 1 ("[TD r2 c3] text"). None when there is no such table."""
    ts = [i for i, e in enumerate(els) if e['role'] == 'Table']
    if not 0 <= index < len(ts):
        return None
    rs = _row_els(els, ts[index])
    out = []
    for r in rs[:rows]:
        cs = []
        for c in r:
            a = els[c]['attrs']
            tag = els[c]['role'] + (' ' + a['Scope'] if a.get('Scope') else '')
            if a.get('RowSpan', '1') != '1':
                tag += ' r' + a['RowSpan']
            if a.get('ColSpan', '1') != '1':
                tag += ' c' + a['ColSpan']
            t = re.sub(r'\s+', ' ', els[c]['text'] or '').strip()
            cs.append(f'[{tag}] ' + (t if len(t) <= cell else t[: cell - 1].rstrip() + '…'))
        out.append(f'{len(out)}: ' + ' | '.join(cs))
    return {'page': els[ts[index]]['page'], 'rows': out, 'rows_total': len(rs)}


def tables(base, ed):
    """Tables whose structure changed: [{page, change: 'structure', rows: [before, after], header_cells: [before, after],
    scope_changed, cells_changed, index}], or {page, change: 'added'|'removed', rows} ('index': the table's place among the
    edited file's tables, for the AI check, #103; a removed table has none). Tables are paired by their text, then
    the ones left by page, in order; text alone changing in a cell is a text change, not counted here."""

    def tabs(els):
        return [{'page': els[i]['page'], 'rows': _rows(els, i)} for i, e in enumerate(els) if e['role'] == 'Table']

    tb, te = tabs(base), tabs(ed)

    def tkey(t):
        return '|'.join(c[4] for r in t['rows'] for c in r)

    pairs = _pairs([tkey(t) for t in tb], [tkey(t) for t in te])
    pa, pe = {i for i, _ in pairs}, {j for _, j in pairs}
    for i, t in enumerate(tb):  # left over: the next one on the same page, in order
        if i in pa:
            continue
        j = next((j for j, u in enumerate(te) if j not in pe and u['page'] == t['page']), None)
        if j is not None:
            pairs.append((i, j))
            pa.add(i)
            pe.add(j)
    out = []
    for i, j in sorted(pairs):
        a, b = tb[i]['rows'], te[j]['rows']

        def heads(rows):
            return sum(1 for r in rows for c in r if c[0] == 'TH')

        scope = cells = 0
        for r in range(max(len(a), len(b))):
            ra, rb = a[r] if r < len(a) else [], b[r] if r < len(b) else []
            for c in range(max(len(ra), len(rb))):
                ca, cb = ra[c] if c < len(ra) else None, rb[c] if c < len(rb) else None
                if ca is None or cb is None:
                    cells += 1
                elif (ca[0], ca[2], ca[3]) != (cb[0], cb[2], cb[3]):
                    cells += 1
                elif ca[1] != cb[1]:
                    scope += 1
        if scope or cells:
            out.append(
                {
                    'page': te[j]['page'],
                    'change': 'structure',
                    'rows': [len(a), len(b)],
                    'header_cells': [heads(a), heads(b)],
                    'scope_changed': scope,
                    'cells_changed': cells,
                    'index': j,
                }
            )
    out += [{'page': t['page'], 'change': 'removed', 'rows': len(t['rows'])} for i, t in enumerate(tb) if i not in pa]
    out += [
        {'page': t['page'], 'change': 'added', 'rows': len(t['rows']), 'index': j}
        for j, t in enumerate(te)
        if j not in pe
    ]
    return sorted(out, key=lambda x: x['page'] or 0)


def removed(base, ed, ed_chars):
    """Tags of the base file that held text, are gone from the edited file, and whose text is still on the page, now
    outside any tag ('untagged') or marked as decoration ('artifact'): [{page, role, text, now}]. Figures are left out
    (lib/handedit's figures_lost), and so is text that is gone (a text change)."""
    have = collections.defaultdict(set)
    owned = set()
    for e in _owners(ed):
        have[e['page']].add(_key(e['own']))
        owned.update(e['runs'])
    loose = {}

    def outside(pg):
        if pg not in loose:
            art, un = [], []
            for c in ed_chars.get(pg, []):
                if c.get('tag') == 'Artifact':
                    art.append(c['text'])
                elif c.get('mcid') is None or (pg, c.get('mcs'), c['mcid']) not in owned:
                    un.append(c['text'])
            loose[pg] = (_key(''.join(art)), _key(''.join(un)))
        return loose[pg]

    out = []
    for e in _owners(base):
        k = _key(e['own'])
        if not k or e['role'] == 'Figure' or k in have.get(e['page'], ()):
            continue
        art, un = outside(e['page'])
        now = 'artifact' if k in art else 'untagged' if k in un else None
        if now:
            out.append({'page': e['page'], 'role': e['role'], 'text': _clip(e['own']), 'now': now})
    return out


def role_words(r):
    """A role as a person reads it: "list item (LBody)"; a role with no plain word is shown as written."""
    return f'{ROLE_WORDS[r]} ({r})' if r in ROLE_WORDS else str(r or 'no role')


def _up(els):
    up = [None] * len(els)
    for i, e in enumerate(els):
        for k in e['kids']:
            up[k] = i
    return up


def _heard_role(els, up, i):
    """The role a listener hears for a tag that holds content: its own, except that a bare Span (or NonStruct, Private) inside
    a block tag takes the block's, so a tool wrapping a paragraph's text in a Span changes nothing."""
    r = els[i]['role']
    j = up[i]
    if r in INLINE and j is not None:
        pr = els[j]['role']
        if pr and pr not in NOT_BLOCK and pr not in INLINE and not readorder.is_container(els[j]['style'], pr):
            return pr
    return r


def roles(base, ed):
    """Tags that hold content in both files, with the same text, read as another role: [{page, text, before, after}], page
    order (#182). Paired by their text (in order), then the ones left by their text wherever they sit, so a tag both moved and
    re-tagged is still found. Left out: headings (headings()), table cells (tables()), figures (figures_lost), and a role
    changed only by a RoleMap (the roles are compared after it)."""
    ob = [(i, e) for i, e in enumerate(base) if e['runs'] and _key(e['own'])]
    oe = [(j, e) for j, e in enumerate(ed) if e['runs'] and _key(e['own'])]
    ub, ue = _up(base), _up(ed)
    kb, ke = [_key(e['own']) for _, e in ob], [_key(e['own']) for _, e in oe]
    pairs = _pairs(kb, ke)
    pa, pe = {i for i, _ in pairs}, {j for _, j in pairs}
    free = collections.defaultdict(list)
    for j, k in enumerate(ke):
        if j not in pe:
            free[k].append(j)
    for i, k in enumerate(kb):
        if i not in pa and free.get(k):
            j = free[k].pop(0)
            pairs.append((i, j))
            pa.add(i)
            pe.add(j)
    out = []
    for i, j in pairs:
        (bi, b), (ej, e) = ob[i], oe[j]
        rb, re_ = _heard_role(base, ub, bi), _heard_role(ed, ue, ej)
        if rb == re_ or any(HEADING.fullmatch(r or '') or r in ('TH', 'TD', 'Figure') for r in (rb, re_)):
            continue
        out.append({'page': e['page'], 'text': _clip(e['own']), 'before': rb, 'after': re_})
    return sorted(out, key=lambda x: x['page'] or 0)


def _below(els, i, depth=0):
    """The text of a tag and of every tag under it, in tree order, white space taken out."""
    t = _key(els[i]['own'])
    return t + ('' if depth > 40 else ''.join(_below(els, k, depth + 1) for k in els[i]['kids']))


def lists(base, ed):
    """Lists whose items were merged, split or divided again: [{page, change: 'items', items: [before, after], text}] (#182).
    Lists are paired by their text, then the ones left by page, in order; a list added or removed outright is left to roles()
    (its items change role). text is the first item that differs, from the edited list."""

    def ls(els):
        return [
            {
                'page': els[i]['page'],
                'items': [_below(els, k) for k in els[i]['kids'] if els[k]['role'] == 'LI'],
                'texts': [els[k] for k in els[i]['kids'] if els[k]['role'] == 'LI'],
                'els': els,
            }
            for i, e in enumerate(els)
            if e['role'] == 'L'
        ]

    lb, le = ls(base), ls(ed)

    def lkey(l):
        return ''.join(l['items'])

    pairs = _pairs([lkey(l) for l in lb], [lkey(l) for l in le])
    pa, pe = {i for i, _ in pairs}, {j for _, j in pairs}
    for i, l in enumerate(lb):
        if i in pa:
            continue
        j = next((j for j, u in enumerate(le) if j not in pe and u['page'] == l['page']), None)
        if j is not None:
            pairs.append((i, j))
            pa.add(i)
            pe.add(j)
    out = []
    for i, j in sorted(pairs):
        a, b = lb[i], le[j]
        if a['items'] == b['items'] or not a['items'] or not b['items']:
            continue
        diff = next((k for k in range(len(b['items'])) if k >= len(a['items']) or a['items'][k] != b['items'][k]), 0)
        first = b['texts'][diff]
        out.append(
            {
                'page': b['page'],
                'change': 'items',
                'items': [len(a['items']), len(b['items'])],
                'text': _clip(' '.join(x['own'] for x in [first] + [b['els'][k] for k in first['kids']])),
            }
        )
    return sorted(out, key=lambda x: x['page'] or 0)


def _rebuilt(base, ed):
    kb = [_key(e['own']) for e in _owners(base) if _key(e['own'])]
    ke = {_key(e['own']) for e in _owners(ed)}
    return len(kb) >= REBUILT_MIN and sum(1 for k in kb if k not in ke) > REBUILT * len(kb)


def compare(base_path, ed_path, base_chars, ed_chars, base_imgs=None, ed_imgs=None):
    """The tag changes from base_path to ed_path (see the module docstring)."""
    try:
        base, ed = walk(base_path, base_chars, base_imgs), walk(ed_path, ed_chars, ed_imgs)
    except (pikepdf.PdfError, ValueError, KeyError, AttributeError, TypeError) as x:
        return {'tags_compared': False, 'tags_why': 'the tags could not be read'}
    if not base:
        return {'tags_compared': False, 'tags_why': 'the PDF it was made from has no tags'}
    if not ed:
        return {'tags_compared': False, 'tags_why': 'the edited PDF has no tags'}
    out = {'tags_compared': True}
    if _rebuilt(base, ed):
        out['tags_rebuilt'] = True
        for k in TAG_LISTS:
            out[k] = []
        return out
    for k, v in (
        ('order_pages', order(base, ed)),
        ('tables', tables(base, ed)),
        ('headings', headings(base, ed)),
        ('tags_removed', removed(base, ed, ed_chars)),
        ('roles', roles(base, ed)),
        ('lists', lists(base, ed)),
    ):
        out[k] = v[:CAP]
        if len(v) > CAP:
            out[f'{k}_total'] = len(v)
    return out
