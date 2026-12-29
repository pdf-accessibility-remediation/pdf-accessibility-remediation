"""lib/formcopies.py: one copy of a shared drawing for each page that is tagged through it (#227; checklist 1.3.1, 6.2).

A PDF can keep a drawing once (a form XObject) and draw it on several pages. The auto-tagger tags the text in it on every page,
so the same marked text gets two tags, and a screen reader can read it on the wrong page, or twice. After tagging, every page but
the first gets a copy of the form, and its references (/MCR … /Stm) point at that copy.

    split(pdf)   -> {'pages': [pages that got a copy], 'forms': forms copied, 'copies': n, 'bytes': added, 'left': [[page, why]]}

Only a form that shows text itself and is tagged on more than one page is copied. A form that draws it (up to
tagfix.FORM_DEPTH deep) is copied too, since only its own resources can name the copy. Fonts and images stay shared. A page
where the form isn't found in the resources keeps the shared one, and is listed. Nothing drawn changes; intake.py compares the
pages before it uses the result. Pure pikepdf."""

import collections
import pikepdf
from lib import strays, tagfix

TEXT_OPS = 'Tj TJ \' "'
N = pikepdf.Name


def _refs(pdf):
    """{form objgen: {page number: [(reference, element, MCID)]}} of the tag tree's references into forms."""
    pno = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    root = pdf.Root.get('/StructTreeRoot')
    seen, todo = set(), [(root, None)] if root is not None else []
    while todo:
        e, page = todo.pop()
        page = e.get('/Pg', page)
        ks = e.get('/K')
        for k in [] if ks is None else ks if isinstance(ks, pikepdf.Array) else [ks]:
            if not isinstance(k, pikepdf.Dictionary):
                continue
            kind = str(k.get('/Type'))
            if kind == '/MCR':
                pg = k.get('/Pg', page)
                if isinstance(k.get('/Stm'), pikepdf.Stream) and pg is not None and pg.objgen in pno:
                    out[k.Stm.objgen][pno[pg.objgen]].append((k, e, int(k.MCID)))
            elif kind != '/OBJR':
                if k.is_indirect:
                    if k.objgen in seen:
                        continue
                    seen.add(k.objgen)
                todo.append((k, page))
    return out


def _shows_text(form):
    try:
        return any(True for _ in pikepdf.parse_content_stream(form, TEXT_OPS))
    except Exception:
        return False


def split(pdf):
    out = {'pages': [], 'forms': 0, 'copies': 0, 'bytes': 0, 'left': []}
    refs = _refs(pdf)
    want = {
        f
        for f, by in refs.items()
        if len(by) > 1 and '/StructParent' not in pdf.get_object(f) and _shows_text(pdf.get_object(f))
    }
    if not want:
        return out
    st = pdf.Root.StructTreeRoot
    if '/ParentTree' not in st:
        return out
    tree = pikepdf.NumberTree(st.ParentTree)
    key = max([int(st.get('/ParentTreeNextKey', 0))] + [int(k) + 1 for k in tree])
    first = {f: min(refs[f]) for f in want}
    touched = set()

    def slots(form, rs):  # the form's own entry in the index: its elements by number
        nonlocal key
        a = [None] * (max((m for _, _, m in rs), default=-1) + 1)
        for _, e, m in rs:
            a[m] = e
        if '/StructParents' not in form:
            form.StructParents = key
            key += 1
        tree[int(form.StructParents)] = pdf.make_indirect(pikepdf.Array(a))

    for n in sorted({n for f in want for n in refs[f] if n != first[f]}):
        need = {f for f in want if n in refs[f] and n != first[f]}
        made = {}

        def own(res, depth):  # these resources with the page's own copies in them, or None
            xo = (res or {}).get('/XObject') or {}
            new = {}
            for name, x in xo.items():
                if not isinstance(x, pikepdf.Stream) or x.get('/Subtype') != N.Form:
                    continue
                if x.objgen not in made:
                    inner = own(x.get('/Resources'), depth + 1) if depth < tagfix.FORM_DEPTH else None
                    if x.objgen not in need and inner is None:
                        continue
                    raw = x.read_raw_bytes()
                    c = pdf.make_stream(raw)
                    for k, v in x.items():
                        if k not in ('/Length', '/StructParents'):
                            c[k] = v
                    if inner is not None:
                        c.Resources = inner
                    made[x.objgen] = c
                    out['copies'] += 1
                    out['bytes'] += len(raw)
                new[name] = made[x.objgen]
            if not new:
                return None
            r = pikepdf.Dictionary(dict(res.items()))
            r.XObject = pikepdf.Dictionary({**dict(xo.items()), **new})
            return r

        page = pdf.pages[n - 1].obj
        r = own(tagfix.inherited(pdf.pages[n - 1], '/Resources'), 0)
        if r is not None:
            page.Resources = r
        if need - set(made):
            out['left'].append([n, "the shared drawing was not found in the page's resources"])
        for f, c in made.items():
            rs = refs[f].pop(n, []) if f in refs else []
            for mcr, _, _ in rs:
                strays.tree_set(mcr, '/Stm', c)  # intake only: apply.py has no index yet
            if rs:
                slots(c, rs)
            touched.add(f)
        if made:
            out['pages'].append(n)
    for f in touched:
        rs = [x for by in refs[f].values() for x in by] if f in refs else []
        if rs or '/StructParents' in pdf.get_object(f):
            slots(pdf.get_object(f), rs)
    st.ParentTreeNextKey = key
    out['forms'] = len(touched & want)
    return out
