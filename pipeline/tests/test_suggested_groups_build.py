"""#227: the groups of a small tagged PDF, from the file to the pictures of the rows: headings by their print, and one picture that a page draws
itself, through a form, and as an artifact."""

import hashlib, json, os
import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name
from lib import c2groups as c2


def book(path, words_in_figure=False, tree=True, turned=False):
    """Six pages, each with a heading; the odd ones in 20 points, the others in 12. The picture stands on pages 2 (drawn by the page), 4 (by a form; turned: on its side) and
    6 (as an artifact). {'heads': [objects], 'figures': [objects], 'sha': …}"""
    pdf = pikepdf.new()
    font = pdf.make_indirect(
        Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name('/Helvetica-Bold'), Encoding=Name.WinAnsiEncoding)
    )
    img = pdf.make_stream(
        bytes([200, 30, 30] * 16),
        Type=Name.XObject,
        Subtype=Name.Image,
        Width=4,
        Height=4,
        ColorSpace=Name.DeviceRGB,
        BitsPerComponent=8,
    )
    copy = pdf.make_stream(
        bytes([200, 30, 30] * 16),
        Type=Name.XObject,
        Subtype=Name.Image,
        Width=4,
        Height=4,
        ColorSpace=Name.DeviceRGB,
        BitsPerComponent=8,
    )  # the same picture, saved twice
    form = pdf.make_stream(
        b'q 0 40 -40 0 40 0 cm /I Do Q' if turned else b'q 40 0 0 40 0 0 cm /I Do Q',
        Type=Name.XObject,
        Subtype=Name.Form,
        BBox=Array([0, 0, 40, 40]),
        Resources=Dictionary(XObject=Dictionary(I=copy)),
    )
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot))
    doc = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, P=root))
    kids = []
    for n in range(1, 7):
        big = n % 2
        page = pdf.add_blank_page(page_size=(400, 400))
        art = {
            2: b'q 40 0 0 40 100 200 cm /I Do Q',
            4: b'q 1 0 0 1 100 200 cm /F1x Do Q',
            6: b'q 40 0 0 40 100 200 cm /I Do Q',
        }.get(n)
        text = b'/H <</MCID 0>> BDC BT /F %d Tf 50 340 Td (%s) Tj ET EMC\n' % (
            20 if big else 12,
            b'Chapter of page %d' % n if big else b'Section on page %d' % n,
        )
        if art:
            text += (
                (b'/Artifact BMC ' if n == 6 else b'/Figure <</MCID 1>> BDC ')
                + (b'BT /F 9 Tf 100 180 Td (words) Tj ET ' if words_in_figure and n == 2 else b'')
                + art
                + b' EMC\n'
            )
        page.obj.Contents = pdf.make_stream(text)
        page.obj.Resources = Dictionary(Font=Dictionary(F=font), XObject=Dictionary(I=img, F1x=form))

        def tag(kind, mcid):
            e = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name(kind), P=doc, Pg=page.obj, K=mcid))
            kids.append(e)

        tag('/H2', 0)
        if n in (2, 4):
            tag('/Figure', 1)
    doc.K = Array(kids)
    root.K = Array([doc])
    nums = []
    for i, page in enumerate(pdf.pages):
        page.obj.StructParents = i
        nums += [i, Array([k for k in kids if k.Pg.objgen == page.obj.objgen])]
    if tree:
        root.ParentTree = pdf.make_indirect(Dictionary(Nums=Array(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(path)
    pdf.close()
    return saved(path)


def saved(path):
    """What book() returns, with the objects numbered as they were saved."""
    with pikepdf.open(path) as pdf:
        at = lambda kind: ['%d %d' % e.objgen for e in pdf.Root.StructTreeRoot.K[0].K if e.S == kind]
        heads, figures = at('/H2'), at('/Figure')
    return {'heads': heads, 'figures': figures, 'sha': hashlib.sha256(open(path, 'rb').read()).hexdigest()}


def order(b, **more):
    text = lambda n: ('Chapter of page %d' if n % 2 else 'Section on page %d') % n
    small = b['heads'][1::2]
    ai = {
        'source': {'sha256': b['sha']},
        'retype': [{'obj': o, 'type': 'H3'} for o in small],
        'artifacts': {'elements': [{'obj': o, 'type': 'Layout', 'label': 'ornament'} for o in b['figures']]},
        **more,
    }
    lines = {
        'lines': [
            {'obj': o, 'page': n, 'text': text(n), 'style': 'H2', 'level': 'H2'} for n, o in enumerate(b['heads'], 1)
        ]
    }
    items = [
        {
            'id': f'retype:{o}',
            'key': 'retype',
            'loc': ['retype', i],
            'before': 'H2',
            'ai': 'H3',
            'label': text(2 * i + 2),
            'page': 2 * i + 2,
            'context': {'obj': o},
        }
        for i, o in enumerate(small)
    ]
    items += [
        {
            'id': f'artifacts.elements:{o}',
            'key': 'artifacts',
            'loc': ['artifacts', 'elements', i],
            'before': None,
            'ai': ai['artifacts']['elements'][i],
            'label': 'ornament',
            'page': (2, 4)[i],
            'context': {},
        }
        for i, o in enumerate(b['figures'])
    ]
    return {
        'items': items,
        'digest': {
            'source': {'pages': 6},
            'figures': [
                {
                    'obj': o,
                    'page': (2, 4)[i],
                    'prev': {'style': 'P', 'text': 'before'},
                    'next': {'style': 'P', 'text': 'after'},
                }
                for i, o in enumerate(b['figures'])
            ],
        },
        'ai': ai,
        'trial': {},
        'lines': lines,
        'addable': b['heads'],
    }


def test_a_book_from_the_file_to_the_pictures_of_the_rows(tmp_path):
    b = book(tmp_path / 'a.pdf')
    job = {'folder': str(tmp_path / 'audit'), 'path': str(tmp_path / 'a.pdf'), **order(b)}
    os.makedirs(job['folder'])
    f = tmp_path / 'job.json'
    f.write_text(json.dumps(job))
    held = []
    got = c2.apart(str(f), job['folder'], held.append)
    assert held and [g['kind'] for g in got['groups']] == ['headings', 'picture'], got[
        'left'
    ]  # in a process of its own, as the server does it
    h, p = got['groups']
    assert (
        h['look'] == 'bold, 12 points (Helvetica Bold)'
        and h['notes'] == []
        and [r['page'] for r in h['rows']] == [2, 4, 6]
        and [n['title'] for n in h['levels']['H2']] == ['Different Printed Look']
    )
    assert (
        [(r['page'], r['before'], r['after']) for r in p['rows']] == [(2, 'before', 'after'), (4, 'before', 'after')]
        and [(r['page'], r['state']) for r in p['rest']] == [(6, 'hidden already')]
        and p['notes'] == []
    )
    shots = c2.names(got)
    assert len(shots) == len(set(shots)) == 6 and all(
        os.path.getsize(os.path.join(job['folder'], c2.FOLDER, n)) > 100 for n in shots
    )
    from PIL import Image

    for r in (
        p['rows'] + p['rest']
    ):  # each picture shows the drawing where the page has it, also the one that a form draws
        im = Image.open(os.path.join(job['folder'], c2.FOLDER, r['shot'])).convert('RGB')
        assert im.getpixel((im.width // 2, im.height // 2)) == (200, 30, 30), r['page']
    assert c2.kept(**{k: v for k, v in job.items()})['key'] == got['key']
    assert (
        c2.kept(**{**job, 'taken': [job['items'][0]['id']]})['groups'][0]['kind'] == 'picture'
    )  # two changes are too few


def test_a_place_that_isnt_a_decoration_and_a_tag_with_words(tmp_path):
    b = book(tmp_path / 'a.pdf')
    o = order(b)
    o['ai']['alt'] = []
    o['items'].pop()
    o['ai']['artifacts']['elements'].pop()
    why = {}
    assert [
        g['kind'] for g in c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), why=why, **o)['groups']
    ] == ['headings'] and 'only place' in why[o['items'][-1]['id']]
    b = book(tmp_path / 'b.pdf', words_in_figure=True)
    o = order(b)
    why = {}
    assert [
        g['kind'] for g in c2.build(str(tmp_path / 'b.pdf'), folder=str(tmp_path / 's'), why=why, **o)['groups']
    ] == ['headings']
    assert 'also holds text' in why[o['items'][-2]['id']] and 'only place' in why[o['items'][-1]['id']]


def test_the_same_picture_on_its_side_is_decided_on_its_own(tmp_path):
    b = book(tmp_path / 'a.pdf', turned=True)
    o = order(b)
    why = {}
    got = c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), why=why, **o)
    assert [g['kind'] for g in got['groups']] == ['headings']
    assert all('looks like this' in why[it['id']] for it in o['items'][-2:])


def third(path, change):
    """book(), with one more decoration of the picture on page 5, drawn as `change` says. Returns what build() takes."""
    b = book(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        page, doc = pdf.pages[4].obj, pdf.Root.StructTreeRoot.K[0]
        page.Contents = pdf.make_stream(
            page.Contents.read_bytes() + b'/Figure <</MCID 1>> BDC q 40 0 0 40 100 200 cm /I Do Q EMC ' + change
        )
        fig = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Figure, P=doc, Pg=page, K=1))
        doc.K.append(fig)
        pdf.Root.StructTreeRoot.ParentTree.Nums[9].append(fig)
        pdf.save(path)
    with pikepdf.open(path) as pdf:
        obj = '%d %d' % pdf.Root.StructTreeRoot.K[0].K[-1].objgen
    b['sha'] = hashlib.sha256(open(path, 'rb').read()).hexdigest()
    o = order(b)
    o['ai']['artifacts']['elements'].append({'obj': obj, 'type': 'Layout', 'label': 'ornament'})
    first = o['items'][-1]
    loc = ['artifacts', 'elements', 2]
    o['items'].append(
        {**first, 'id': f'artifacts.elements:{obj}', 'loc': loc, 'ai': o['ai']['artifacts']['elements'][2], 'page': 5}
    )
    return o


def test_a_decoration_with_something_on_it_stays_a_card_and_is_named_beside_the_group(tmp_path):
    for change, said in (
        (b'', None),
        (b'0 g 110 210 10 10 re f', 'painted over it'),
        (b'/P <</MCID 9>> BDC BT /F 12 Tf 105 210 Td (IV) Tj ET EMC', 'letters are printed on it'),
    ):
        o, why = third(tmp_path / 'a.pdf', change), {}
        groups = c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), why=why, **o)['groups']
        g = next(g for g in groups if g['kind'] == 'picture')
        rest = {r['page']: r['state'] for r in g['rest']}
        assert [r['page'] for r in g['rows']] == ([2, 4] if said else [2, 4, 5])
        assert rest == ({5: c2.APART, 6: 'hidden already'} if said else {6: 'hidden already'})
        assert g['notes'] == []  # the AI calls every one of them a decoration
        assert not said or said in why[o['items'][-1]['id']]


def test_a_pdf_without_a_parent_tree_still_has_its_groups(tmp_path):
    b = book(tmp_path / 'a.pdf', tree=False)
    assert [g['kind'] for g in c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), **order(b))['groups']] == [
        'headings',
        'picture',
    ]


def test_a_heading_that_is_split_or_moved_stays_alone(tmp_path):
    b = book(tmp_path / 'a.pdf')
    o = order(b, split_headings=[{'obj': b['heads'][1], 'at': 7}])
    why = {}
    assert [
        g['kind'] for g in c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), why=why, **o)['groups']
    ] == ['picture'] and 'another decision' in why['retype:' + b['heads'][1]]


PICTURE = b'q 40 0 0 40 100 200 cm /I Do Q'
RECTANGLE = b'100 100 120 60 re f'  # beside the picture


def drawn_by(path, draws, inner=b''):
    """book(), with the picture's tag on page 2 holding `draws`, and a form /Inner that draws `inner`. Returns what build() takes."""
    book(path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        page = pdf.pages[1].obj
        content = page.Contents.read_bytes()
        assert content.count(PICTURE) == 1
        page.Contents = pdf.make_stream(content.replace(PICTURE, draws))
        xs = page.Resources.XObject
        page.Resources.XObject = Dictionary(
            I=xs.I,
            J=pdf.make_stream(
                bytes(range(48)),
                Type=Name.XObject,
                Subtype=Name.Image,
                Width=4,
                Height=4,
                ColorSpace=Name.DeviceRGB,
                BitsPerComponent=8,
            ),
            Inner=pdf.make_stream(
                inner,
                Type=Name.XObject,
                Subtype=Name.Form,
                BBox=Array([0, 0, 400, 400]),
                Resources=Dictionary(XObject=Dictionary(I=xs.I)),
            ),
        )
        page.Resources.Shading = Dictionary(
            S=Dictionary(
                ShadingType=2,
                ColorSpace=Name.DeviceGray,
                Coords=Array([0, 0, 1, 0]),
                Function=Dictionary(FunctionType=2, Domain=Array([0, 1]), N=1),
            )
        )
        pdf.save(path)
    return order(saved(path))


@pytest.mark.parametrize(
    'draws, inner, said',
    [
        (RECTANGLE + b' ' + PICTURE, b'', 'draws something else'),
        (PICTURE + b' ' + RECTANGLE, b'', 'draws something else'),
        (b'/Inner Do', RECTANGLE + b' ' + PICTURE, 'draws something else'),
        (b'/Inner Do', PICTURE + b' ' + RECTANGLE, 'draws something else'),
        (PICTURE + b' /Inner Do', RECTANGLE, 'draws something else'),
        (PICTURE + b' q 100 100 120 60 re W n /S sh Q', b'', 'draws something else'),
        (PICTURE + b' q 40 0 0 40 300 100 cm /J Do Q', b'', 'draws more than one picture'),
        (PICTURE + b' /Artifact BMC q 40 0 0 40 300 100 cm /J Do Q EMC', b'', 'draws something else'),
        (PICTURE + b' BT /F 9 Tf 100 100 Td (words) Tj ET', b'', 'holds text'),
    ],
)
def test_a_picture_with_a_drawing_of_its_own_in_the_same_tag_is_in_no_group(tmp_path, draws, inner, said):
    o, why = drawn_by(tmp_path / 'a.pdf', draws, inner), {}
    got = c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), why=why, **o)
    assert [g['kind'] for g in got['groups']] == ['headings']
    assert said in why[o['items'][-2]['id']] and 'only place' in why[o['items'][-1]['id']]


@pytest.mark.parametrize(
    'draws, inner',
    [(PICTURE, b''), (b'/Inner Do', PICTURE), (PICTURE + b' EMC /Artifact BMC ' + RECTANGLE, b'')],
)
def test_the_same_picture_alone_in_its_tags_is_still_one_group(tmp_path, draws, inner):
    o = drawn_by(tmp_path / 'a.pdf', draws, inner)
    groups = c2.build(str(tmp_path / 'a.pdf'), folder=str(tmp_path / 's'), **o)['groups']
    assert [g['kind'] for g in groups] == ['headings', 'picture'] and [r['page'] for r in groups[1]['rows']] == [2, 4]
