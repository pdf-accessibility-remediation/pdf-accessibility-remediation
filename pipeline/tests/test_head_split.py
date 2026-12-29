"""F4a (#227, row 15): a heading in the same paragraph as its text. The audit says whether the two can be separated, a person ticks it, and apply.py makes the
heading a tag of its own. Invented pages only."""

import copy, json, os, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import headgroups as G, headlist
from review import core
from test_headgroups import NAME, chosen, data, line, run
import pdfplumber
from lib import plumb_fix  # noqa: F401

N, D, A = pikepdf.Name, pikepdf.Dictionary, pikepdf.Array
BODY = [f'The boats of the bay were built of light wood and carried four people, line {i}' for i in range(4)]
HEAD = 'RED CANOE OF THE BAY'


def tag(s, *kids, **attrs):
    return (s, kids, attrs)


def head(t=HEAD, top=100, font='F2', size=12):
    return [(t, top, font, size)]


def text(top=116, lines=BODY):
    return [(t, top + 14 * i, 'F1', 10) for i, t in enumerate(lines)]


def together(*runs):
    return [x for r in runs for x in r]  # one run of marked content with several printed lines


def joined(**attrs):
    return tag('P', head(), text(), **attrs)


def make(path, *pages, form=False, title='H1'):
    """A book: a first page with its title, then these pages. A page is a list of tags; a list among a tag's kids is one run: [(words, top, font, size)].
    form: the pages' text is drawn in a form object, as OCR text is."""
    pdf = pikepdf.new()
    nums = []
    F = lambda b: pdf.make_indirect(D(Type=N.Font, Subtype=N.Type1, BaseFont=N('/' + b), Encoding=N.WinAnsiEncoding))
    fonts = D(F1=F('Helvetica'), F2=F('Helvetica-Bold'), F3=F('Helvetica-Oblique'))
    root = pdf.make_indirect(D(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=root, K=A([])))
    root.K = A([doc])
    at = {}
    for n, tags in enumerate(([tag(title, [('The Boats of the Bay', 60, 'F2', 24)]), tag('P', text(100))], *pages), 1):
        page = pdf.add_blank_page(page_size=(432, 648)).obj
        page = pdf.pages[-1].obj
        page.Resources = D(Font=fonts)
        row, out = A([]), []
        fx = pdf.make_stream(b' ') if form and n > 1 else None

        def put(t, par):
            s, ks, attrs = t
            e = pdf.make_indirect(D(Type=N.StructElem, S=N('/' + s), P=par, Pg=page, K=A([])))
            for k, v in attrs.items():
                e['/' + k] = pikepdf.String(v)
            at[f'{n}/{s}'] = e
            for k in ks:
                if isinstance(k, tuple):
                    e.K.append(put(k, e))
                    continue
                m = len(row)
                row.append(e)
                e.K.append(m if fx is None else D(Type=N.MCR, Pg=page, Stm=fx, MCID=m))
                out.append(
                    f'/{s} <</MCID {m}>> BDC '
                    + ' '.join(f'BT /{f} {z} Tf 40 {648 - top - z} Td ({w}) Tj ET' for w, top, f, z in k)
                    + ' EMC'
                )
            return e

        for t in tags:
            doc.K.append(put(t, doc))
        body = '\n'.join(out).encode('latin-1')
        if fx is None:
            page.Contents = pikepdf.Stream(pdf, body)
            page.StructParents = n - 1
        else:
            fx.write(body)
            fx.Type, fx.Subtype, fx.BBox, fx.Resources, fx.StructParents = (
                N.XObject,
                N.Form,
                A([0, 0, 432, 648]),
                D(Font=fonts),
                n - 1,
            )
            page.Resources = D(XObject=D(Fx=fx))
            page.Contents = pikepdf.Stream(pdf, b'q /Fx Do Q')
        nums += [n - 1, pdf.make_indirect(row)]
    root.ParentTree = pdf.make_indirect(D(Nums=A(nums)))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = D(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    with pdf.open_metadata() as m:
        m['dc:title'] = 'The Boats of the Bay'
    pdf.save(path)
    return str(path)


def own_label(number, *more):
    """A paragraph in the text's look whose first line is a label."""
    return tag('P', head(f'Lesson {number}', font='F1', size=10, top=102), text(lines=[*more, *BODY]))


def test_a_label_printed_like_the_text_is_separated_from_it(tmp_path):
    """#227 (322): "Lesson 10" on a line of its own that opens its paragraph. Not offered; a person starts from it, and the label becomes a heading of its own."""
    in_one_part = tag('P', head('Lesson 12', font='F1', size=10, top=102) + text())
    in_a_list = tag('L', tag('LI', tag('LBody', own_label(13))))
    src = make(
        tmp_path / 'b.pdf',
        [own_label(10)],
        [own_label(11, 'boats came first.')],
        [own_label('shows')],
        [in_one_part],
        [in_a_list],
    )
    got = audit(src, tmp_path / 'a')
    labels = [(x['text'], x['cut'], x.get('runs_on')) for x in got['lines'] if x.get('by_label')]
    assert labels == [('Lesson 10', 'between', None), ('Lesson 11', 'between', True), ('Lesson 12', 'inside', None)]
    assert G.addable(got) == []
    start = line_of(got, 'Lesson 10')['obj']
    order = {}
    assert G.add(order, G.find({}, got, start), {'level': 'H2', 'on': [start]}, NAME) is None
    out, _log, _ = apply(tmp_path, src, order)
    assert [(row[0], row[1]) for row in out if 'Lesson 1' in row[1]][0] == ('H2', 'Lesson 10')
    assert [row[0] for row in out if 'Lesson 11' in row[1]] == ['P']


def audit(src, d):
    run('audit.py', src, d, env={'AUDIT_ONLY': 'lines'})
    return core.load(os.path.join(str(d), G.FILE))


def line_of(got, t=HEAD):
    return next((x for x in got['lines'] if x['text'] == t), None)


def order(got, level='H2', texts=(HEAD,)):
    """What a person's ticks for these headings write."""
    wo = {}
    for t in G.addable(got):
        on = [r['obj'] for r in t['offer']['lines'] if not r.get('why') and r['text'] in texts]
        if on:
            assert G.add(wo, t, {'level': level, 'on': on}, NAME) is None
    assert wo, [r for t in G.addable(got) for r in t['offer']['lines']]
    said = []
    G.check_orders(wo, got, lambda k, it, w: said.append(w))
    assert said == []
    return wo


def apply(tmp, src, wo, **env):
    (tmp / 'wo.json').write_text(json.dumps({'schema': 'workorder/0.2', **wo}))
    out = str(tmp / 'out.pdf')
    run('apply.py', src, tmp / 'wo.json', out, **({'env': env} if env else {}))
    run('verify.py', src, out)
    log, ver = (core.load(out + x) for x in ('.log.json', '.verify.json'))
    assert not log['failed'], log['failed']
    assert (
        ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and not ver['index'].get('dangling')
        and ver['tree']['parenttree_missing'] == ver['tree']['parenttree_mismatched'] == 0
    ), ver['tree']
    return tree(out), log, ver


def tree(path):
    """[(type, its own and its spans' words, language, parent's type)] of the block tags in reading order."""
    with pdfplumber.open(path) as pl:
        t = {}
        for p in pl.pages:
            for c in p.chars:
                t[(p.page_number, c['mcs'], c['mcid'])] = t.get((p.page_number, c['mcs'], c['mcid']), '') + c['text']
    out = []
    with pikepdf.open(path) as pdf:
        num = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}

        def words(e, pg):
            pg, s = num[e.Pg.objgen] if '/Pg' in e else pg, ''
            for k in e.K if isinstance(e.get('/K'), pikepdf.Array) else [e.K] if '/K' in e else []:
                if isinstance(k, pikepdf.Dictionary) and '/S' in k:
                    s += words(k, pg)
                elif isinstance(k, pikepdf.Dictionary) and '/MCID' in k:
                    s += t.get(
                        (num[k.Pg.objgen] if '/Pg' in k else pg, k.Stm.objgen[0] if '/Stm' in k else None, int(k.MCID)),
                        '',
                    )
                elif not isinstance(k, pikepdf.Dictionary):
                    s += t.get((pg, None, int(k)), '')
            return s

        def walk(e, par):
            s = str(e.S)[1:]
            ks = [
                k
                for k in (e.K if isinstance(e.get('/K'), pikepdf.Array) else [e.K])
                if isinstance(k, pikepdf.Dictionary) and '/S' in k
            ]
            if s not in ('Document', 'Span', 'Sect', 'Div'):
                out.append((s, words(e, None), str(e.get('/Lang', '')), par))
            for k in ks:
                assert k.P.objgen == e.objgen
                walk(k, s)

        walk(pdf.Root.StructTreeRoot.K[0], None)
    return out


WHOLE = ''.join(BODY)


# ------------------------------------------------------------------ what the audit says
CASES = {
    'between': (joined(), 'between'),
    'one run': (tag('P', together(head(), text())), 'inside'),
    'not first': (tag('P', text(116), head()), 'order'),
    'a span holds it': (tag('P', tag('Span', head()), text()), 'between'),
    'the span holds more': (tag('P', tag('Span', head(), text(116, BODY[:1])), text(130, BODY[1:])), 'inside'),
    'beside it': (tag('P', head('RED CANOE'), [('and then on the same line', 101, 'F1', 10)], text()), None),
}


@pytest.mark.parametrize('what', CASES)
def test_where_the_heading_ends(tmp_path, what):
    t, cut = CASES[what]
    got = audit(make(tmp_path / 'b.pdf', [t]), tmp_path / 'a')
    x = next((x for x in got['lines'] if x.get('joined')), None)
    if cut is None:
        assert x is None or x['cut'] != 'between'
        return  # a heading that shares its printed line with text isn't one of these
    assert (
        (x['text'], x['cut'], x['page']) == (HEAD, cut, 2)
        and x['after'].startswith(BODY[0][:40])
        and len(x['after']) <= G.AFTER
    )
    (r,) = [r for p in [G.on_page({}, got, 2)] for r in p if r['obj'] == x['obj']]
    assert r.get('why') == (None if cut == 'between' else G.NOT_SAFE) and r['cut'] == cut
    cards = G.addable(got)
    assert bool(cards) is (cut == 'between')  # nothing to decide: no card
    if cards:
        (r,) = cards[0]['offer']['lines']
        assert (
            cards[0]['offer']['joined'] is True
            and r['on'] is False
            and r['note'] == G.SEPARATED
            and r['after'] == x['after']
            and cards[0]['label'].startswith('Headings in the same paragraph as their text')
        )


def test_nothing_is_ticked_and_odd_ones_say_why(tmp_path):
    """A first line that is bold or in small capitals by its design, or by chance, and a copyright line: shown with the words that follow."""
    caps = tag(
        'P',
        head('MANY OF THE BOATS OF THE BAY'),
        text(116, ['were built of light wood, and they carried four people over the water', *BODY[1:]]),
    )
    law = tag('P', head('COPYRIGHT 2004 BY THE BAY PRESS'), text())
    got = audit(make(tmp_path / 'b.pdf', [caps], [law], [joined()]), tmp_path / 'a')
    rows = [r for t in G.addable(got) for r in t['offer']['lines']]
    assert {r['text']: (r['on'], r.get('odd')) for r in rows} == {
        'MANY OF THE BOATS OF THE BAY': (False, G.RUNS_ON),
        'COPYRIGHT 2004 BY THE BAY PRESS': (False, G.COPYRIGHT),
        HEAD: (False, None),
    }


CONTROLS = {
    'bold words inside a sentence': tag(
        'P',
        text(100, BODY[:1]),
        [('IMPORTANT WORDS', 114, 'F2', 10)],
        [('that stand in the middle of a sentence of the paragraph', 126, 'F1', 10)],
        text(140, BODY[2:]),
    ),
    'a drop cap': tag(
        'P',
        [('T', 98, 'F2', 24)],
        [('he boats of the bay were built of light wood and carried four people', 100, 'F1', 10)],
        text(114),
    ),
}


@pytest.mark.parametrize('what', CONTROLS)
def test_what_is_never_offered(tmp_path, what):
    got = audit(make(tmp_path / 'b.pdf', [CONTROLS[what]]), tmp_path / 'a')
    assert not [x for x in got['lines'] if x.get('joined')] and G.addable(got) == []


IN = {
    'a table': ('Table', 'TR', 'TD'),
    'a list': ('L', 'LI', 'LBody'),
    'a note': ('Note',),
    'a caption': ('Caption',),
    'the contents list': ('TOC', 'TOCI'),
    'a bibliography entry': ('BibEntry',),
    'the index': ('Index',),
}


def inside(what, t):
    for k in reversed(IN[what]):
        t = tag(k, t)
    return t


@pytest.mark.parametrize('what', IN)
def test_a_heading_cannot_stand_there(tmp_path, what):
    """The audit says so; and apply.py asks again, for an order made before another decision put the paragraph there."""
    got = audit(make(tmp_path / 'b.pdf', [inside(what, joined())]), tmp_path / 'a')
    x = line_of(got)
    assert x['place'] == what and G.addable(got) == []
    assert [r['why'] for r in G.on_page({}, got, 2) if r['obj'] == x['obj']] == [
        G.IN_TABLE_NOW if what == 'a table' else G.in_place(what)
    ]
    row = {**{k: x[k] for k in ('obj', 'page', 'text', 'y', 'of', 'cut')}, 'by': NAME, 'on': '2026-12-26'}
    wo = {G.KEY: [{'id': 'j1', 'level': 'H2', 'lines': [row]}]}
    said = []
    G.check_orders(copy.deepcopy(wo), got, lambda k, it, w: said.append(w))
    assert said == [G.UNKNOWN]
    src = str(tmp_path / 'b.pdf')
    was = apply(tmp_path, src, {})[0]
    now, log, _ = apply(tmp_path, src, wo)
    assert now == was and [y['why'] for y in log[G.KEY]['left']] == [G.INSIDE_NOW.format(what)]


# ------------------------------------------------------------------ the result
@pytest.mark.parametrize('form', [False, True])
def test_the_heading_gets_a_tag_of_its_own(tmp_path, form):
    src = make(
        tmp_path / 'b.pdf',
        [joined(Lang='haw')],
        [tag('P', tag('Span', head('LONG SKIFF OF THE BAY')), text())],
        form=form,
    )
    got = audit(src, tmp_path / 'a')
    now, log, ver = apply(tmp_path, src, order(got, texts=(HEAD, 'LONG SKIFF OF THE BAY')))
    assert now[2:] == [
        ('H2', HEAD, 'haw', 'Document'),
        ('P', WHOLE, 'haw', 'Document'),
        ('H2', 'LONG SKIFF OF THE BAY', '', 'Document'),
        ('P', WHOLE, '', 'Document'),
    ]
    assert (
        [len(g['lines']) for g in log[G.KEY]['done']] == [2]
        and log[G.KEY]['left'] == []
        and ver['headings']['counts'] == {'H1': 1, 'H2': 2}
        and ver['untagged_chars'] == 0
    )
    obj = {x['text']: x['obj'] for x in got['lines']}
    heads = log[headlist.KEY]
    assert [(h['text'], h['level'], h.get('obj')) for h in heads[1:]] == [
        (t, 2, obj[t]) for t in (HEAD, 'LONG SKIFF OF THE BAY')
    ]  # found again by the number the choice names
    with pikepdf.open(tmp_path / 'out.pdf') as p, p.open_outline() as o:
        assert [c.title for a in o.root for c in a.children] == [HEAD, 'LONG SKIFF OF THE BAY']


def test_the_list_of_headings_follows_a_later_choice(tmp_path):
    """Another level, or the choice taken back, in the next review: the split heading is the line that changes, not a second one."""
    src = make(tmp_path / 'b.pdf', [joined()])
    got = audit(src, tmp_path / 'a')
    wo = order(got)
    _, log, _ = apply(tmp_path, src, wo)
    b = headlist.basis(log, wo)
    o = line_of(got)['obj']
    of = lambda w: [
        (h['text'], h['level'])
        for h in headlist.after(b, w, {o: {'obj': o, 'page': 2, 'text': HEAD, 'style': 'P'}}, {})
    ]
    assert of(wo)[1:] == [(HEAD, 2)] and of(order(got, 'H4'))[1:] == [(HEAD, 4)] and of({})[1:] == [(HEAD, 0)]


@pytest.mark.parametrize(
    'change,why',
    [
        ({'text': 'BLUE CANOE'}, G.MOVED_ON),
        ({'y': 300}, G.MOVED_ON),
        ({'of': 2}, G.MOVED_ON),
        ({'page': 1}, G.MOVED_ON),
        ({'cut': None}, G.OTHER),
    ],
)
def test_another_line_than_the_person_saw_is_left(tmp_path, change, why):
    src = make(tmp_path / 'b.pdf', [joined()])
    got = audit(src, tmp_path / 'a')
    wo = order(got)
    r = wo[G.KEY][0]['lines'][0]
    r.update(change)
    if r['cut'] is None:
        del r['cut']  # an order from before this: the paragraph is never made a heading whole
    now, log, _ = apply(tmp_path, src, wo)
    assert [x['why'] for x in log[G.KEY]['left']] == [why] and [x[0] for x in now] == ['H1', 'P', 'P']


def test_it_is_judged_when_it_is_done_and_not_before(tmp_path):
    """The steps before it may have joined another paragraph to it, or given it spoken text."""
    src = make(tmp_path / 'b.pdf', [tag('Lead', text(60, ['A short line that goes on'])), joined()])
    got = audit(src, tmp_path / 'a')
    wo = order(got)
    o = line_of(got)['obj']
    now, log, _ = apply(tmp_path, src, {**wo, 'merges': [{'style': 'Lead', 'direction': 'next', 'with': ['P']}]})
    assert (
        len(now) == 3
        and now[2][1].startswith('A short line that goes on' + HEAD)
        and [x['why'] for x in log[G.KEY]['left']] == [G.MOVED_ON]
    )
    src = make(tmp_path / 'c.pdf', [joined(ActualText=HEAD + ' and all of it')])
    got = audit(src, tmp_path / 'c')
    now, log, _ = apply(tmp_path, src, order(got))
    assert [x['why'] for x in log[G.KEY]['left']] == [G.SPOKEN] and len(now) == 3


def test_an_older_file_of_lines_offers_none_of_them():
    x = line('THE HARBOR BELL', 40, joined=True)
    d = data(x)
    assert G.addable(d) == [] and G.like(d, x['obj']) == G.JOINED
    y = {**x, 'cut': 'between', 'after': 'It hung'}
    (t,) = G.addable(data(y))
    wo = chosen(t)
    assert wo[G.KEY][0]['lines'][0]['cut'] == 'between'
    said = []
    G.check_orders(wo, d, lambda k, it, w: said.append(w))
    assert said == [G.UNKNOWN]  # the file was made anew by older code: no longer known to be safe


def test_a_line_is_shown_in_one_group_only():
    ls = [line(f'BOAT NUMBER {"ABCDEFGHIJKLMN"[i]}', 3 + 2 * i) for i in range(14)]
    j = [line(f'HARBOR {w}', 40 + i, joined=True, cut='between', after='x') for i, w in enumerate(('BELL', 'LAMP'))]
    big = line('A GREAT TITLE', 50, size=20, joined=True, cut='between', after='x')
    cards = G.addable(data(*ls, *j, big))
    assert [[r['text'] for r in t['offer']['lines'] if r.get('joined')] for t in cards] == [
        ['HARBOR BELL', 'HARBOR LAMP'],
        ['A GREAT TITLE'],
    ]
    was = chosen(cards[1])
    again = G.addable(data(*ls, *j, big), was=was)
    assert again[0]['earlier']['level'] == 'H3' and sorted(
        r['obj'] for t in again for r in t['offer']['lines']
    ) == sorted({r['obj'] for t in cards for r in t['offer']['lines']})
    adds = {G.KIND: G.addable(data(*ls, big, j[0]))[:1]}
    t = G.find(adds, data(*ls, big, j[0]), big['obj'])
    assert [r['text'] for r in t['offer']['lines']] == ['A GREAT TITLE'] and t['offer']['start'] == big['obj']


# ------------------------------------------------------------------ with the steps that read headings afterwards
def test_a_split_references_heading_starts_the_bibliography_of_its_chapter(tmp_path):
    """The first entry stands in the paragraph under the heading, the others in their own: with the heading, all of them are entries."""
    ref = (
        lambda i: f'Hill, A. {1950 + i}. The {("Harbor", "River", "Garden", "Island")[i % 4]} and the people of the old town by the sea. Harbor: River Press.'
    )
    page = [tag('H2', head('Boats of the Shore', 60, 'F2', 16)), tag('P', head('REFERENCES', 90), text(106, [ref(0)]))]
    page += [tag('P', text(106 + 14 * i, [ref(i)])) for i in range(1, 9)]
    src = make(tmp_path / 'b.pdf', page, [tag('H2', head('Boats of the Deep', 60, 'F2', 16)), tag('P', text(90))])
    got = audit(src, tmp_path / 'a')
    before, was, _ = apply(tmp_path, src, {})
    now, log, ver = apply(tmp_path, src, order(got, 'H3', ('REFERENCES',)))
    assert (
        was['backmatter']['bib_entries'] == 0
        and log['backmatter']['bib_entries'] == 9
        and [(s['heading'], s['pages']) for s in log['backmatter']['sections']] == [('REFERENCES', [2, 2])]
    ), log['backmatter']
    heads = [x[:2] for x in now if x[0][0] == 'H']
    assert heads == [
        ('H1', 'The Boats of the Bay'),
        ('H2', 'Boats of the Shore'),
        ('H3', 'REFERENCES'),
        ('H2', 'Boats of the Deep'),
    ]
    assert (
        ''.join(x[1] for x in now if x[3] == 'Document') == ''.join(x[1] for x in before if x[3] == 'Document')
        and ver['headings']['skipped_levels'] == []
    )


def test_a_split_chapter_title_in_the_notes_ends_nothing(tmp_path):
    """The auto-tagger put the next chapter's title and its first notes in one paragraph. The notes under the title are built with it and without it."""
    from test_notelines import X, case, items, said, tags, twos

    a, ga = items(twos(1, 15), [3, 9], 2, 'a')
    block = {'S': 'P', 'lines': [(X, 'CHAPTER TWO')] + twos(1, 9), 'page': 3}
    blocks = [{'S': 'H1', 'text': 'Notes', 'page': 2}, *a, block]
    wo = {'sections': {'notes_pages': [2, 3]}}
    nums = lambda pdf: [said(pdf, e)[0].split('.')[0] for e in tags(pdf)]
    want = [str(i) for r in (range(1, 16), range(1, 10)) for i in r]
    pdf, was, ver = case(tmp_path, blocks, wo, groups=ga)
    assert nums(pdf) == want and tags(pdf, 'H2') == [] and ver['note_lines']['problems'] == []
    pdf.close()
    got = audit(str(tmp_path / 'b.pdf'), tmp_path / 'a')
    pdf, nl, ver = case(tmp_path, blocks, {**wo, **order(got, 'H2', ('CHAPTER TWO',))}, groups=ga, name='split')
    assert (
        nums(pdf) == want
        and [said(pdf, e) for e in tags(pdf, 'H2')] == [['CHAPTER TWO']]
        and ver['note_lines']['problems'] == []
        and (nl['notes'], nl['pages']) == (was['notes'], was['pages'])
    )
    pdf.close()
    far = {'sections': {'notes_pages': [2, 2]}}  # … and past the pages the AI named
    pdf, was, _ = case(tmp_path, blocks, far, groups=ga, name='far')
    told = nums(pdf)
    pdf.close()
    pdf, nl, ver = case(tmp_path, blocks, {**far, **order(got, 'H2', ('CHAPTER TWO',))}, groups=ga, name='on')
    assert (
        nums(pdf) == told
        and nl['read_on'] == was['read_on']
        and nl['stopped'] == was['stopped']
        and [said(pdf, e) for e in tags(pdf, 'H2')] == [['CHAPTER TWO']]
        and ver['note_lines']['problems'] == []
    )
    pdf.close()
