"""hyphenpdf.py: tiny tagged PDFs for the line-end hyphen tests (#176): made-up lines, no book content.

    build(path, pieces, step=14, form=False, parents=None, refs=(), objr=())  -> path

pieces: drawn left to right in one text object (Helvetica 11 pt, lines `step` points apart). Each piece is a dict, or the
string 'NL' (the next line starts at the left margin):
    text      what it draws; texts: a list of strings and 'NL' drawn inside one run (a run that crosses a line end);
              raw: content lines drawn as given; objects: [(x, [content lines])], the run opened outside its text objects,
              each text object drawn at x points from the left margin on the current line (#180)
    parent    the element it belongs to (a key of `parents`, default 'P0')
    child     a dict: the piece is the one run of its own child element under its parent (S Span unless child['S']
              says otherwise), with the other keys as the element's entries (ActualText, ID, …)
    lang, at  a /Lang or an /ActualText in the run's own marks (the BDC)
    untagged  drawn with no marks
parents: {key: {'S': type (P), 'in': the key of its parent (None: the Document)}}; a parent is placed in its own
parent's /K where its first piece is drawn. form: every run drawn inside one form XObject the page draws once (#165:
named by /MCR … /Stm). refs: MCIDs whose child element another element names in /Ref. objr: MCIDs whose child element
also holds an /OBJR to an annotation. Every run gets the next MCID in drawing order."""

import pikepdf


def lit(t):
    return '(' + t.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') + ')'


def build(path, pieces, step=14, form=False, parents=None, refs=(), objr=(), doc_lang='en', y0=740):
    pdf = pikepdf.new()
    helv = pikepdf.Dictionary(
        Type=pikepdf.Name.Font,
        Subtype=pikepdf.Name.Type1,
        BaseFont=pikepdf.Name.Helvetica,
        Encoding=pikepdf.Name.WinAnsiEncoding,
    )
    F = pikepdf.Dictionary(F1=helv)
    parents = dict(parents or {})
    parents.setdefault('P0', {'S': 'P', 'in': None})
    out = ['BT', '/F1 11 Tf', f'72 {y0} Td']
    n = 0
    y = y0
    runs = []  # (mcid, parent key, child spec or None)
    for pc in pieces:
        if pc == 'NL':
            out.append(f'0 -{step} Td')
            y -= step
            continue
        props = (
            f'<</MCID {n}'
            + (f' /Lang ({pc["lang"]})' if pc.get('lang') else '')
            + (f' /ActualText {lit(pc["at"])}' if pc.get('at') else '')
            + '>>'
        )
        if pc.get('objects'):  # #180: a run opened outside its text objects, each drawn at (72 + x, the line):
            out += [
                'ET',
                f'/Span {props} BDC',
            ]  #   [(x, [content lines]), …], as publishers draw a word's marked spaces
            for x, lines in pc['objects']:
                out += ['BT', '/F1 11 Tf', f'{72 + x} {y} Td', *lines, 'ET']
            out += ['EMC', 'BT', '/F1 11 Tf', f'72 {y} Td']
            runs.append((n, pc.get('parent', 'P0'), pc.get('child')))
            n += 1
            continue
        texts = pc.get('texts') or ([] if pc.get('raw') else [pc['text']])
        body = list(pc.get('raw') or [])  # #180: content lines drawn as given (a TJ with gaps and no space characters)
        for t in texts:
            if t == 'NL':
                body.append(f'0 -{step} Td')
            else:
                body.append(f'{lit(t)} Tj')
        if pc.get('untagged'):
            out += body
            continue
        out += [f'/Span {props} BDC', *body, 'EMC']
        runs.append((n, pc.get('parent', 'P0'), pc.get('child')))
        n += 1
    out.append('ET')
    content = '\n'.join(out).encode('latin-1')
    page = pdf.add_blank_page(page_size=(612, 792))
    if form:
        fx = pdf.make_stream(content)
        fx.Type = pikepdf.Name.XObject
        fx.Subtype = pikepdf.Name.Form
        fx.BBox = [0, 0, 612, 792]
        fx.Resources = pikepdf.Dictionary(Font=F)
        fx.StructParents = 1
        page.obj.Resources = pikepdf.Dictionary(Font=F, XObject=pikepdf.Dictionary(Fm0=fx))
        page.obj.Contents = pdf.make_stream(b'q /Fm0 Do Q')
    else:
        page.obj.Resources = pikepdf.Dictionary(Font=F)
        page.obj.Contents = pdf.make_stream(content)
        page.obj.StructParents = 0
    st = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot))
    doc = pdf.make_indirect(
        pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, P=st, K=pikepdf.Array())
    )
    els = {}

    def el(key):
        if key in els:
            return els[key]
        spec = parents[key]
        par = doc if spec.get('in') is None else el(spec['in'])
        e = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem,
                S=pikepdf.Name('/' + spec.get('S', 'P')),
                P=par,
                Pg=page.obj,
                K=pikepdf.Array(),
            )
        )
        par.K.append(e)
        els[key] = e
        return e

    def kid(m):
        return pikepdf.Dictionary(Type=pikepdf.Name.MCR, Stm=fx, MCID=m) if form else m

    arr = []
    annots = []
    for m, key, child in runs:
        par = el(key)
        if child is not None:
            extra = {k: (pikepdf.String(v) if isinstance(v, str) else v) for k, v in child.items() if k != 'S'}
            e = pdf.make_indirect(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.StructElem,
                    S=pikepdf.Name('/' + child.get('S', 'Span')),
                    P=par,
                    Pg=page.obj,
                    K=pikepdf.Array([kid(m)]),
                    **{k.lstrip('/'): v for k, v in extra.items()},
                )
            )
            par.K.append(e)
            arr.append(e)
            if m in refs:  # another element names it in /Ref
                o = pdf.make_indirect(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, K=pikepdf.Array(), Ref=pikepdf.Array([e])
                    )
                )
                doc.K.append(o)
            if m in objr:  # it also holds an annotation
                a = pdf.make_indirect(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.Annot,
                        Subtype=pikepdf.Name.Text,
                        Rect=[0, 0, 10, 10],
                        StructParent=2,
                        Contents=pikepdf.String('note'),
                    )
                )
                e.K.append(pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=a, Pg=page.obj))
                annots.append((a, e))
        else:
            par.K.append(kid(m))
            arr.append(par)
    st.K = pikepdf.Array([doc])
    nums = [1 if form else 0, pdf.make_indirect(pikepdf.Array(arr))]
    for a, e in annots:
        nums += [2, e]
    if annots:
        page.obj.Annots = pikepdf.Array([a for a, _ in annots])
    st.ParentTree = pikepdf.Dictionary(Nums=pikepdf.Array(nums))
    st.ParentTreeNextKey = 3
    pdf.Root.StructTreeRoot = st
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String(doc_lang)
    pdf.docinfo['/Title'] = 'Synthetic hyphen test'
    pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
    pdf.save(path, deterministic_id=True)
    return path
