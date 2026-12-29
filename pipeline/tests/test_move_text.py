"""test_move_text.py: #227 (row 14), text read far after its page goes where a person puts it (lib/latetext.py; apply.py's move_text step; verify.py).

    python -m pytest tests/test_move_text.py -q

Made-up PDFs, no model. As in test_latefig.py, every book is a long story and, read after it, what stands on its pages.
"""

import json, os, pathlib, subprocess, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_latefig import PIPE, WORDS, book, reads
from lib import latetext as L, workorder_check as wc

N = pikepdf.Name
STORY = [('P', n, f'{w} page of the story ends here.') for n, w in enumerate(WORDS, 1)]


def tree(*late, story=None):
    return [('Sect', list(story or STORY)), *late]


SIDE = [('P', 3, 'Kim wrote the notes.'), ('P', 3, 'Lee drew the maps.')]


def run(name, *args):
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, name), *map(str, args)],
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1'),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]


def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding='utf-8'))


def source(tmp, t, change=None):
    src = book(tmp / 'in.pdf', t)
    if change:
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            change(pdf)
            pdf.save(src)
    return src


def offers(tmp, src, wo=None, *role):
    (tmp / 'wo.json').write_text(json.dumps({'schema': 'workorder/0.2', **(wo or {})}))
    run('apply.py', src, tmp / 'wo.json', tmp / 'trial.pdf', '--trial=moves', *role)
    log = load(str(tmp / 'trial.pdf') + '.log.json')
    assert not log['failed']
    return L.rows(log)


def apply(tmp, src, wo, *role):
    out = tmp / 'out.pdf'
    (tmp / 'wo.json').write_text(json.dumps({'schema': 'workorder/0.2', **wo}))
    run('apply.py', src, tmp / 'wo.json', out, *role)
    run('verify.py', src, out, *role)
    log, ver = load(str(out) + '.log.json'), load(str(out) + '.verify.json')
    assert not log['failed'], log['failed']
    assert (
        ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
        and ver['tree']['parenttree_missing'] == ver['tree']['parenttree_mismatched'] == 0
        and ver['untagged_chars'] == 0
    )
    return reads(out), log, ver


def choose(rows, wo=None, **places):
    wo = {} if wo is None else wo
    for r in rows:
        assert L.add(wo, r, places.get('all') or r['suggested'], 'Kim', '2026-12-26') is None
    said = []
    L.check_orders(wo, rows, lambda *a: said.append(a))
    assert said == []
    return wo


def moved(tmp, t, change=None):
    src = source(tmp, t, change)
    rows = offers(tmp, src)
    return rows, *apply(tmp, src, choose(rows))


# ------------------------------------------------------------------ the known shapes
def test_paragraphs_next_to_each_other_move_together_in_their_order(tmp_path):
    rows, r, log, ver = moved(tmp_path, tree(('Sect', SIDE)))
    (x,), (m,) = rows, log[L.DONE]
    assert (x['page'], x['after_page'], x['paragraphs'], len(x['tags']), x['text'], x['ends']) == (
        3,
        9,
        2,
        1,
        'Kim wrote the notes.',
        'Lee drew the maps.',
    )  # the whole section: one tag
    assert [(p['side'], p['words']) for p in x['places']] == [
        ('before', 'Third page of the story ends here.'),
        ('after', 'Third page of the story ends here.'),
    ] and x['suggested'] == 'p2'
    assert r == [
        '1:First',
        '2:Second',
        '3:Third',
        '3:Kim',
        '3:Lee',
        '4:Fourth',
        '5:Fifth',
        '6:Sixth',
        '7:Seventh',
        '8:Eighth',
        '9:Ninth',
    ]
    assert (
        (m['by'], m['was_after_page'], m['side'], m['next_to']['page']) == ('Kim', 9, 'after', 3)
        and not log['rejected']
        and ver['text_moves'] == {'checked': 1, 'problems': []}
    )


def test_paragraphs_of_a_section_that_holds_other_text_move_alone(tmp_path):
    rows, r, log, _ = moved(tmp_path, [('Sect', [*STORY, *SIDE, ('P', 10, 'Tenth page of the story ends here.')])])
    assert (
        len(rows[0]['tags']) == 2
        and r[2:6] == ['3:Third', '3:Kim', '3:Lee', '4:Fourth']
        and r[-1] == '10:Tenth'
        and log['applied']['order: text moved to the place a person chose'] == 1
    )


def test_a_text_with_its_table_moves_as_one_section(tmp_path):
    table = ('Table', [('TR', [('TH', 3, 'Boat'), ('TH', 3, 'Crew')]), ('TR', [('TD', 3, 'Red'), ('TD', 3, 'Four')])])
    rows, r, *_ = moved(
        tmp_path,
        tree(
            (
                'Sect',
                [('P', 3, 'Boats of the bay in the last year.'), table, ('P', 3, 'The harbor office counted them.')],
            )
        ),
    )
    assert (
        len(rows) == 1
        and len(rows[0]['tags']) == 1
        and r[2:9] == ['3:Third', '3:Boats', '3:Boat', '3:Crew', '3:Red', '3:Four', '3:The']
    )


def test_texts_of_two_pages_are_two_decisions(tmp_path):
    src = source(tmp_path, tree(('Sect', [*SIDE, ('P', 2, 'Printed by hand.')])))
    rows = offers(tmp_path, src)
    assert [(x['page'], x['paragraphs']) for x in rows] == [(3, 2), (2, 1)]
    wo = choose(rows[1:])
    r, log, _ = apply(tmp_path, src, wo)
    assert r[1:3] == ['2:Second', '2:Printed'] and r[-2:] == ['3:Kim', '3:Lee'] and len(log[L.DONE]) == 1


def test_the_same_words_twice_are_two_texts(tmp_path):
    src = source(
        tmp_path,
        tree(
            ('Sect', [('P', 3, 'continued')]),
            ('Sect', [('P', 12, 'Twelfth page of the story ends here.')]),
            ('Sect', [('P', 3, 'continued')]),
            ('P', 12, 'The end.'),
        ),
    )
    a, c = offers(tmp_path, src)
    assert a['id'] != c['id']
    r, log, _ = apply(tmp_path, src, choose([c]))
    assert (
        r[2:4] == ['3:Third', '3:continued']
        and r[-3:] == ['3:continued', '12:Twelfth', '12:The']
        and len(log[L.DONE]) == 1
    )


def test_two_texts_for_one_place_keep_their_order(tmp_path):
    src = source(
        tmp_path,
        tree(
            ('Sect', SIDE[:1]),
            ('Sect', [('P', 12, 'Twelfth page of the story ends here.')]),
            ('Sect', SIDE[1:]),
            ('P', 12, 'The end.'),
        ),
    )
    rows = offers(tmp_path, src)
    assert len(rows) == 2
    r, _, ver = apply(tmp_path, src, choose(rows))
    assert r[2:5] == ['3:Third', '3:Kim', '3:Lee'] and ver['text_moves']['problems'] == []


def test_a_page_with_nothing_else_on_it_is_read_between_its_neighbours(tmp_path):
    rows, r, *_ = moved(tmp_path, tree(('Sect', SIDE), story=STORY[:2] + STORY[3:]))
    assert [(p['side'], p['page']) for p in rows[0]['places']] == [('after', 2)] and r[1:4] == [
        '2:Second',
        '3:Kim',
        '3:Lee',
    ]


def test_the_title_page_ends_in_a_long_line(tmp_path):
    """No full stop at its end, but the next page begins in another style: a place after it."""
    story = [
        ('H1', 1, 'The Boats'),
        ('TI', 1, 'Edited by the harbor office and the fishers of the bay'),
        ('TX', 2, 'Copyright of the harbor office.'),
        *STORY[2:],
    ]
    rows, r, *_ = moved(tmp_path, tree(('Sect', [('P', 1, 'Bay Press')]), story=story))
    assert r[:4] == ['1:The', '1:Edited', '1:Bay', '2:Copyright']


# ------------------------------------------------------------------ figures, the index, languages
def test_the_figure_step_may_put_a_figure_between(tmp_path):
    rows, r, log, ver = moved(tmp_path, tree(('Sect', [('Figure', 3, 'A canoe')]), ('Sect', SIDE)))
    assert (
        r[2:6] == ['3:Third', '3:fig', '3:Kim', '3:Lee'] and not log['rejected'] and ver['text_moves']['problems'] == []
    )


def test_the_log_names_what_is_read_between(tmp_path):
    """And nothing when the text stands right beside its new neighbour. A second text for the same place counts once, however many paragraphs it has."""
    _, _, log, _ = moved(tmp_path, tree(('Sect', SIDE)))
    assert 'between' not in log[L.DONE][0]
    t = tree(
        ('Sect', [('Figure', 3, 'A canoe')]),
        ('Sect', SIDE),
        ('Sect', [('P', 12, 'Twelfth page of the story ends here.')]),
        ('Sect', [('P', 3, 'Pat read it.')]),
        ('P', 12, 'The end.'),
    )
    rows, r, log, _ = moved(tmp_path, t)
    assert len(rows) == 2 and r[2:7] == ['3:Third', '3:fig', '3:Kim', '3:Lee', '3:Pat']
    assert [m['between'] for m in log[L.DONE]] == [
        [{'kind': 'figure', 'pages': [3]}],
        [{'kind': 'figure', 'pages': [3]}, {'kind': 'moved text', 'pages': [3]}],
    ]


@pytest.mark.parametrize(
    'rows,said',
    [
        ([('table', [4, 5]), ('moved text', [4])], 'a table on PDF 4-5 and another moved text'),
        ([('figure', [3])], 'a figure on PDF 3'),
        (
            [('figure', [3]), ('caption', [3]), ('figure', [4]), ('moved text', [3]), ('moved text', [3])],
            '2 figures on PDF 3-4, a caption on PDF 3 and 2 other moved texts',
        ),
    ],
)
def test_what_is_read_between_in_words(rows, said):
    assert L.between_words([{'kind': k, 'pages': p} for k, p in rows]) == said


def test_a_moved_text_never_keeps_a_figure_from_its_page(tmp_path):
    """It begins with a small letter, as a sentence that goes on would: the logo of its page still goes back."""
    t = tree(
        ('Sect', [('Figure', 3, 'A logo')]),
        ('Sect', [('P', 3, 'series editors'), SIDE[0]]),
        story=STORY[:2] + STORY[3:],
    )
    before, *_ = apply(tmp_path, source(tmp_path, t), {})
    _, r, log, ver = moved(tmp_path, t)
    assert (
        before[1:4] == ['2:Second', '3:fig', '4:Fourth']
        and r[1:6] == ['2:Second', '3:fig', '3:series', '3:Kim', '4:Fourth']
        and not log.get('figures_left')
        and ver['text_moves']['problems'] == []
    )


NAMES = 'Anchors Baskets Canoes Drums Eels Fishers Gulls Harbors Islands Jetties Kites Lamps Masts Nets Oars Paddles'.split()
BACK = {
    'Index': ('Kim, 12, 14', lambda n, i: f'{n}, {i + 1}, {i + 4}'),
    'Bibliography': (
        'Kim, Ann. 1950. Boats. Hilo: Bay Press.',
        lambda n, i: f'{n}, John. {1950 + i}. The Harbor Towns. Hilo: Bay Press.',
    ),
    'Notes': ('99. See the harbor book.', lambda n, i: f'{i + 1}. {n} are named in the harbor book.'),
}


@pytest.mark.parametrize('kind', BACK)
def test_the_back_matter_never_takes_it_for_an_entry(tmp_path, kind):
    """It even reads like one, and it stands right under the heading."""
    text, entry = BACK[kind]
    role = '--role=intake' if kind == 'Notes' else '--role=original'
    src = source(
        tmp_path,
        [
            ('Sect', [*STORY, ('H1', 11, kind), *[('P', 11, entry(n, i)) for i, n in enumerate(NAMES)]]),
            ('Sect', [('P', 3, text)]),
        ],
    )
    (x,) = offers(tmp_path, src, None, role)
    heading = next(p for p in _places_on(tmp_path, src, 11) if p['kind'] == 'heading' and p['side'] == 'after')
    wo = {
        L.KEY: [
            {
                'id': x['id'],
                'page': 3,
                'text': x['text'],
                'tags': x['tags'],
                'to': {'side': 'after', 'next_to': heading['next_to']},
                'by': 'Kim',
            }
        ]
    }
    r, log, ver = apply(tmp_path, src, wo, role)
    assert r[9] == f'11:{kind}' and r[10].startswith('3:') and ver['text_moves'] == {'checked': 1, 'problems': []}, (
        r[8:13],
        log['rejected'],
        ver['text_moves'],
    )
    if kind == 'Notes':
        assert log['note_lines']['notes'] == len(NAMES) and '"problems": [{' not in json.dumps(ver['note_lines'])
    else:
        bm = log['backmatter']
        assert (bm['sections'][0]['kind'], bm['sections'][0]['entries']) == (
            'index' if kind == 'Index' else 'bib',
            len(NAMES),
        ) and ver['backmatter']['problems'] == 0


def test_beside_a_heading_that_a_person_separated_from_its_text(tmp_path):
    """Both choices of a person in one run: the heading is a tag that the pipeline made, so it has no number and is found by its words and its place."""
    both = ('P', [('Span', 3, 'RED CANOE OF THE BAY'), ('Span', 3, 'It was built of light wood.')])
    src = source(tmp_path, tree(('Sect', SIDE), story=[*STORY[:2], both, *STORY[3:]]))
    with pikepdf.open(src) as pdf:
        obj = '%d %d' % pdf.Root.StructTreeRoot.K.K[0].K[2].objgen
    wo = {
        'heading_groups': [
            {
                'id': 'j',
                'level': 'H2',
                'lines': [
                    {
                        'obj': obj,
                        'page': 3,
                        'text': 'RED CANOE OF THE BAY',
                        'cut': 'between',
                        'by': 'Kim',
                        'on': '2026-12-26',
                    }
                ],
            }
        ]
    }
    (x,) = offers(tmp_path, src, wo)
    p = next(p for p in x['places'] if (p['kind'], p['side']) == ('heading', 'after'))
    assert 'obj' not in p['next_to'] and p['next_to']['type'] == 'H2'
    r, log, ver = apply(tmp_path, src, choose([x], wo, all=p['id']))
    assert r[2:6] == ['3:RED', '3:Kim', '3:Lee', '3:It'] and not log['rejected'] and ver['text_moves']['problems'] == []


def _places_on(tmp, src, page):
    """The places of another page, from apply.py's own code."""
    code = f"""
import os, runpy, sys
sys.argv = ['apply.py', {str(src)!r}, {str(tmp / 'wo.json')!r}, {str(tmp / 'places.pdf')!r}, '--trial=moves']
os.environ['APPLY_TREE_CHECK'] = '0'
sys.path.insert(0, os.getcwd())
from lib import plumb_fix, apply_moves, latetext

real = apply_moves._late_offers

def offers(run):  # what op_move_text asks for first, before it moves anything
    late, places = apply_moves._Late(run), []
    for side, b in latetext.spots(late.blocks, set(), {page}, late.text):
        kind = 'heading' if b['heading'] else b['kind']
        places.append({{'side': side, 'kind': kind, 'next_to': late.ref(b['el'])}})
    run.log['test_places'] = places
    return real(run)

apply_moves._late_offers = offers
runpy.run_path('apply.py', run_name='__main__')
"""
    r = subprocess.run(
        [sys.executable, '-c', code],
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert r.returncode == 0, r.stderr[-1500:]
    return load(str(tmp / 'places.pdf') + '.log.json')['test_places']


def test_the_page_and_the_language_of_the_section_it_leaves_stay_its_own(tmp_path):
    def change(pdf):
        sec = pdf.Root.StructTreeRoot.K.K[1]
        sec.Lang = pikepdf.String('de')
        sec.Pg = pdf.pages[2].obj
        for k in list(sec.K)[:2]:
            del k.Pg

    rows, r, log, ver = moved(tmp_path, tree(('Sect', [*SIDE, ('P', 11, 'Elfte Seite.')])), change)
    assert r[2:5] == ['3:Third', '3:Kim', '3:Lee'] and r[-1] == '11:Elfte'
    with pikepdf.open(tmp_path / 'out.pdf') as pdf:
        langs = [str(k.get('/Lang', '')) for k in pdf.Root.StructTreeRoot.K.K[0].K]
        assert langs[2:5] == ['', 'de', 'de'] and langs[5] == ''


# ------------------------------------------------------------------ what is refused, with the tags as they were
def order(x, **changed):
    m = {
        'id': x['id'],
        'page': x['page'],
        'text': x['text'],
        'tags': x['tags'],
        'to': {'side': 'after', 'next_to': x['places'][-1]['next_to']},
        'by': 'Kim',
    }
    return {L.KEY: [{**m, **changed}]}


def refused(tmp, src, wo, why):
    plain, *_ = apply(tmp, src, {})
    r, log, ver = apply(tmp, src, wo)
    assert (
        r == plain
        and [x['why'] for x in log['rejected'] if x['op'].startswith('move_text')] == [why]
        and L.DONE not in log
        and 'text_moves' not in ver
    )


def ref_of(src, el_path, x):
    """A ref with the right words for a tag the page never offers."""
    with pikepdf.open(src) as pdf:
        el = pdf.Root.StructTreeRoot.K
        for i in el_path:
            el = el.K[i] if isinstance(el.K, pikepdf.Array) else el.K
        return {**x, 'obj': '%d %d' % el.objgen}


def test_a_text_that_changed_is_not_moved(tmp_path):
    src = source(tmp_path, tree(('Sect', SIDE)))
    (x,) = offers(tmp_path, src)
    for k, v in (('n', 3), ('sum', 'x'), ('page', 4), ('y', 5.0), ('obj', '9999 0')):
        refused(tmp_path, src, order(x, tags=[{**x['tags'][0], k: v}]), L.GONE)
    refused(
        tmp_path, src, order(x, to={'side': 'after', 'next_to': {**x['places'][0]['next_to'], 'sum': 'x'}}), L.NO_PLACE
    )


def test_nothing_leaves_or_enters_a_list_or_a_table(tmp_path):
    lst = ('L', [('LI', [('LBody', 6, 'Red canoes.')]), ('LI', [('LBody', 6, 'Blue canoes.')])])
    src = source(tmp_path, tree(('Sect', SIDE), story=[*STORY[:6], lst, *STORY[6:]]))
    (x,) = offers(tmp_path, src)
    item = ref_of(src, (0, 6, 0), x['tags'][0])
    refused(tmp_path, src, order(x, tags=[item]), L.INSIDE)
    refused(tmp_path, src, order(x, to={'side': 'after', 'next_to': item}), L.PLACE_INSIDE)


def test_never_inside_a_sentence(tmp_path):
    """The offer leaves the place out, and a work order that asks for it is refused."""
    story = list(STORY)
    story[2], story[3] = (
        ('P', 3, 'Third page goes on and on with a sentence that has no end'),
        ('P', 4, 'before the next page of the story ends here.'),
    )
    src = source(tmp_path, tree(('Sect', SIDE), story=story))
    (x,) = offers(tmp_path, src)
    assert [(p['side'], p['words'][:5]) for p in x['places']] == [('before', 'Third')]
    refused(tmp_path, src, order(x, to={'side': 'after', 'next_to': x['places'][0]['next_to']}), L.SENTENCE)


def test_a_place_in_the_text_itself_or_beside_another_moved_text(tmp_path):
    src = source(tmp_path, tree(('Sect', SIDE), ('Sect', [('P', 2, 'Printed by hand.')])))
    a, b = offers(tmp_path, src)
    refused(tmp_path, src, order(a, to={'side': 'after', 'next_to': a['tags'][0]}), L.SELF)
    wo = choose([a])
    wo[L.KEY] += order(b, to={'side': 'after', 'next_to': a['tags'][0]})[L.KEY]
    r, log, _ = apply(tmp_path, src, wo)
    assert (
        [x['why'] for x in log['rejected']] == [L.BOTH]
        and r[2:5] == ['3:Third', '3:Kim', '3:Lee']
        and r[-1] == '2:Printed'
    )


def test_only_a_person_moves_a_text(tmp_path):
    src = source(tmp_path, tree(('Sect', SIDE)))
    (x,) = offers(tmp_path, src)
    refused(tmp_path, src, order(x, by=None), 'the entry is not a choice from the review page')
    d = {
        'source': {'pages': 9},
        'elements': [],
        'figures': [],
        'headings': [],
        'styles': [],
        'ocr_words': [],
        'tables': [],
        'lists': [],
        'reading_order': [],
    }
    wo = order(x)
    assert [y['why'] for y in wc.check(wo, d, set(), set())] == [
        'unknown key'
    ] and wo == {}  # an AI's answer can't hold one
    wo = order(x)
    assert wc.check(wo, d, set(), set(), person=lambda w, drop: L.check_orders(w, [x], drop)) == [] and L.KEY in wo


# ------------------------------------------------------------------ verify.py reads the finished PDF
def test_verify_sees_a_text_that_is_read_somewhere_else(tmp_path):
    src = source(tmp_path, tree(('Sect', SIDE)))
    apply(tmp_path, src, choose(offers(tmp_path, src)))
    out = tmp_path / 'out.pdf'
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        doc = pdf.Root.StructTreeRoot.K
        doc = doc[0] if isinstance(doc, pikepdf.Array) else doc
        sec = doc.K[0] if isinstance(doc.K, pikepdf.Array) else doc.K
        ks = list(sec.K)
        sec.K = pikepdf.Array(ks[:2] + ks[3:] + [ks[2]])
        pdf.save(out)
    run('verify.py', src, out)
    (p,) = load(str(out) + '.verify.json')['text_moves']['problems']
    assert p['page'] == 3 and 'next to' in p['why']


def test_the_report_names_the_move(tmp_path):
    src = source(tmp_path, tree(('Sect', SIDE), ('P', 12, 'The end.')))
    wo = {**choose(offers(tmp_path, src)), 'source': {'file': 'in.pdf'}}
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    run('audit.py', src, A)
    (R / 'workorder.json').write_text(json.dumps(wo))
    run('apply.py', src, R / 'workorder.json', R / 'in.pdf')
    run('verify.py', src, R / 'in.pdf')
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    assert '. Text moved by a person (1)' in md or '. Text Moved by a Person (1)' in md
    assert (
        '- "Kim wrote the notes." on PDF 3 was read after PDF 9. It is now read after "Third page of the story ends here." Moved by Kim on December 26, 2026.'
        in md
    )
    assert (
        'Text moved by a person is read where it was put' in md and len(load(R / 'record.json')['apply'][L.DONE]) == 1
    )


def test_the_report_names_what_is_read_between(tmp_path):
    src = source(tmp_path, tree(('Sect', [('Figure', 3, 'A canoe')]), ('Sect', SIDE), ('P', 12, 'The end.')))
    wo = {**choose(offers(tmp_path, src)), 'source': {'file': 'in.pdf'}}
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    run('audit.py', src, A)
    (R / 'workorder.json').write_text(json.dumps(wo))
    run('apply.py', src, R / 'workorder.json', R / 'in.pdf')
    run('verify.py', src, R / 'in.pdf')
    run('report.py', R, A, '--keep')
    assert (
        'It is now read after "Third page of the story ends here.", with a figure on PDF 3 read in between. Moved by Kim on'
        in (R / 'review.md').read_text(encoding='utf-8')
    )


def box(p, y):
    return [p, 10, y, 100, y + 10]


M = {'page': 3, 'text': 'Kim', 'check': {'side': 'after', 'mine': [box(3, 50), box(3, 70)], 'beside': box(3, 30)}}


@pytest.mark.parametrize(
    'seq,why',
    [
        ([(3, 10, 30), (3, 10, 50), (3, 10, 70), (4, 10, 10)], None),
        ([(3, 10, 30), (3, 10, 50), (3, 40, 50), (3, 10, 70)], None),  # a run cut in two
        ([(3, 10, 50), (3, 10, 70), (3, 10, 30)], 'next to'),
        ([(3, 10, 30), (3, 10, 50), (4, 10, 10), (3, 10, 70)], 'between'),
        ([(3, 10, 30)], 'not found'),
        ([(3, 10, 30), (4, 10, 10), (3, 10, 50), (3, 10, 70)], 'next to'),
    ],
)
def test_in_place(seq, why):
    got = L.in_place(seq, [M])
    assert (why in got[0]['why']) if why else got == []


# ------------------------------------------------------------------ what counts as read too late
def b(i, page, kind='text', sec=1, **k):
    return {
        'id': i,
        'at': i,
        'pages': [page] if page else [],
        'kind': kind,
        'path': (0, sec),
        'heading': False,
        'list': False,
        'style': 'P',
        **k,
    }


def groups(bs):
    return [([x['id'] for x in g], reach) for g, reach in L.late(bs)]


def test_late():
    story = [b(i, i + 1) for i in range(20)]
    assert groups([*story, b(20, 3, sec=2), b(21, 3, sec=2), b(22, 21)]) == [([20, 21], 20)]
    assert (
        groups([*story, b(20, 16, sec=2)]) == []
        and groups([*story, b(20, 3, 'cap'), b(21, 3, note=True), b(22, None)]) == []
    )  # near its page; a caption, a note, an empty tag
    assert (
        groups([b(0, 90), *[b(i, i) for i in range(1, 31)]]) == []
    )  # one text read too early doesn't make the book late
    assert (
        groups([*story, *[b(20 + i, 2 + i, sec=2) for i in range(6)]]) == []
    )  # a chapter read late is the section move's work


def test_nothing_is_offered_without_a_late_text(tmp_path):
    assert offers(tmp_path, source(tmp_path, tree())) == []


def test_a_choice_in_the_work_order():
    ref = lambda t: L.ref('P', 3, 40.04, t)
    x = {
        'id': '3-a',
        'page': 3,
        'text': 'Kim',
        'tags': [ref('Kim wrote')],
        'places': [{'id': 'p1', 'side': 'after', 'next_to': ref('Third'), 'words': 'Third'}],
    }
    wo = {}
    assert L.add(wo, x, 'p9', 'Kim') and L.add(wo, x, 'p1', ' ') and wo == {}
    assert L.add(wo, x, 'p1', ' Kim ', session=2) is None and L.add(wo, x, 'p1', 'Lee') is None
    assert len(wo[L.KEY]) == 1 and L.chosen(wo, x)['by'] == 'Lee' and L.chosen(wo, {'id': 'other'}) is None
    said = []
    L.check_orders(wo, [x], lambda *a: said.append(a[2]))
    assert said == [] and L.KEY in wo
    assert (
        L.short(wo[L.KEY][0]) == {'page': 3, 'tags': 1, 'side': 'after'}
        and L.short({'page': 3, 'to': 'x'})['side'] is None
    )  # without the book's words
    for rows, w in (([], 'texts shown'), ([{**x, 'places': []}], 'places shown'), ([{**x, 'tags': []}], 'texts shown')):
        w2, said = json.loads(json.dumps(wo)), []
        L.check_orders(w2, rows, lambda *a: said.append(a[2]))
        assert L.KEY not in w2 and w in said[0]
    L.remove(wo, x)
    assert wo == {}
    assert (
        L.found(ref('Kim wrote'), [ref('Kim  wrote'), ref('Lee drew')]) == 0
        and L.found(ref('Kim wrote'), [ref('Kim wrote')] * 2) is None
    )  # two alike: not certain
    assert (
        L.found({**ref('Kim'), 'obj': '5 0'}, [ref('Kim')]) is None
        and L.found(ref('Kim'), [{**ref('Kim'), 'obj': '5 0'}]) is None
    )
