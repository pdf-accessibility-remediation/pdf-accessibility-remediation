"""#227 (273, D62): an English "the" or "and" at the edge of a word form in Spanish or Sanskrit is cut from its language tag
(langreq.trim_english). Made-up words only; the language step runs against a fake OpenRouter (test_name_languages)."""

from test_name_languages import folders, run, answer_all, load
from langpdf import show
from lib import langreq
import name_languages as NL

ES = {'lang': 'es', 'confidence': 'high', 'why': 'language'}


def place(text, m=0, first=0, **kw):
    return {
        'page': 1,
        'mcid': m,
        'first': first,
        'last': first + len(text) - 1,
        'text': text,
        'form': text,
        'class': ['passage'],
        **kw,
    }


def form(i, text, *places, group='passage'):
    return {'id': i, 'form': text, 'group': group, 'class': [group], 'places': list(places) or [place(text)]}


def cut(fs, dec):
    fs, dec, trims = langreq.trim_english(fs, dec)
    return [
        (f['form'], [(p['mcid'], p['first'], p['last']) for p in f['places']], (dec.get(f['id']) or {}).get('lang'))
        for f in fs
    ], trims


def test_only_in_the_listed_languages_and_at_the_edges():
    for lang, want in (
        ('es', 'mañana y corazón'),
        ('es-MX', 'mañana y corazón'),
        ('sa-Latn', 'mañana y corazón'),
        ('da', 'the mañana y corazón and'),
        ('hwc', 'the mañana y corazón and'),
        (None, 'the mañana y corazón and'),
    ):
        got, trims = cut(
            [form('1', 'the mañana y corazón and', place('the mañana y corazón and', first=5))],
            {'1': {**ES, 'lang': lang}},
        )
        assert got[0][0] == want and bool(trims) == (want[0] == 'm')
        assert got[0][1] == ([(0, 9, 24)] if trims else [(0, 5, 28)])
    assert cut([form('1', 'pan and vino')], {'1': ES}) == ([('pan and vino', [(0, 0, 11)], 'es')], [])  # inside: left
    assert (
        cut([form('1', 'the')], {'1': ES})[1] == [] == cut([form('1', 'theatro and', place('and'))], {'1': ES})[1]
    )  # nothing left, or not there as printed
    assert cut([form('1', 'The prana')], {'1': {**ES, 'lang': 'sa-Latn'}})[0] == [('prana', [(0, 4, 8)], 'sa-Latn')]


def test_a_place_across_runs_loses_the_run_that_held_the_word():
    p = place('thepranavayu', segments=[[0, 7, 9], [1, 0, 4], [2, 0, 3]], breaks=['word', 'inside'])
    (f,) = langreq.trim_english([form('1', 'the pranavayu', p)], {'1': {**ES, 'lang': 'sa-Latn'}})[0]
    assert (
        f['places'][0]['segments'] == [[1, 0, 4], [2, 0, 3]]
        and f['places'][0]['breaks'] == ['inside']
        and f['places'][0]['mcid'] == 1
    )
    (f,) = langreq.trim_english(
        [form('1', 'the prana', place('theprana', segments=[[0, 7, 9], [1, 0, 4]], breaks=['word']))],
        {'1': {**ES, 'lang': 'sa-Latn'}},
    )[0]
    assert 'segments' not in f['places'][0] and (
        f['places'][0]['mcid'],
        f['places'][0]['first'],
        f['places'][0]['last'],
    ) == (1, 0, 4)


def test_a_form_broken_by_a_hyphen_has_a_place_for_each_part():
    fs = [form('1', 'the corazón árbol', place('the corazón ár-'), place('bol', m=1))]
    assert cut(fs, {'1': ES})[0] == [('corazón árbol', [(0, 4, 14), (1, 0, 2)], 'es')]
    fs = [form('1', 'corazón árbol and', place('corazón', m=2), place('árbol and', m=3))]
    assert cut(fs, {'1': ES})[0] == [('corazón árbol', [(2, 0, 6), (3, 0, 4)], 'es')]
    fs = [
        form('1', 'comandante and', place('comand', m=2), place('ante and', m=3))
    ]  # a part that ends (or starts) in the same letters
    assert cut(fs, {'1': ES})[0] == [('comandante', [(2, 0, 5), (3, 0, 3)], 'es')]
    fs = [form('1', 'the Eutheoria', place('the Eu'), place('theoria', m=1))]
    assert cut(fs, {'1': {**ES, 'lang': 'sa-Latn'}})[0] == [('Eutheoria', [(0, 4, 5), (1, 0, 6)], 'sa-Latn')]


def test_a_trimmed_form_joins_the_same_one():
    fs = [
        form('1', 'buen pan'),
        form('2', 'the buen pan', place('the buen pan', m=3)),
        form('3', 'buen pan and', place('buen pan and', m=4)),
    ]
    got, trims = cut(fs, {i: ES for i in '123'})
    assert got == [('buen pan', [(0, 0, 7), (3, 4, 11), (4, 0, 7)], 'es')] and [t['from'] for t in trims] == [
        'passage|the buen pan',
        'passage|buen pan and',
    ]
    assert [x[0] for x in cut(fs, {'1': {**ES, 'lang': 'pt'}, '2': ES, '3': ES})[0]] == [
        'buen pan',
        'the buen pan',
        'buen pan and',
    ]  # another language: apart
    assert cut(fs, {'2': ES, '3': ES})[0] == got  # no answer of its own: the one that came
    assert cut(fs[1:], {'2': ES, '3': ES})[0] == [('buen pan', [(3, 4, 11), (4, 0, 7)], 'es')]


def test_the_language_step_writes_the_shorter_form_and_asks_nothing_again(tmp_path, monkeypatch):
    src, A, R = folders(
        tmp_path,
        runs=[
            {'text': 'This short paragraph is written in English.'},
            {'body': [show('F1', 'the señor después corazón también niño árbol pájaro difícil')]},
        ],
    )
    (longer,) = [p['form'] for p in load(A / 'lang_candidates.json')['places'] if 'passage' in p['class']]
    assert longer.startswith('the ')
    run(src, A, R, monkeypatch, reply=answer_all('es'))
    lp = load(R / 'workorder.json')['language_parts']
    (f,) = lp['forms']
    assert (
        f['form'] == longer[4:]
        and f['key'] == 'passage|' + longer[4:]
        and f['trimmed'] == ['passage|' + longer]
        and f['tag']
    )
    assert [r[2] for r in lp['parts']] == [4]
    lr = load(R / 'language_run.json')
    assert (
        list(lr['decisions']) == ['passage|' + longer]
        and lr['trimmed'][0]['to'] == f['key']
        and f'the [{f["form"]}]' in lr['contexts'][f['key']]
    )
    assert (
        run(src, A, R, monkeypatch, '--reuse') == [] and load(R / 'workorder.json')['language_parts'] == lp
    )  # the saved answer, asked under
    assert run(src, A, R, monkeypatch, reply=answer_all('es')) == []
    assert (
        run(src, A, R, monkeypatch, '--response-file', R / 'language_run.json') == []
        and load(R / 'workorder.json')['language_parts'] == lp
    )  # the longer form


def test_a_persons_decision_on_the_shorter_form_is_found_for_the_longer_one():
    wo = lambda **k: {
        'language_parts': {
            'version': 2,
            'parts': [],
            'forms': [{'key': 'passage|prana', 'trimmed': ['passage|the prana'], 'found_in': 'correction', **k}],
        }
    }
    got = NL.reviewed_decisions(wo(decided='untagged'))
    assert set(got) == {'passage|prana', 'passage|the prana'} and got['passage|the prana']['trimmed']
    assert cut([form('1', 'the prana')], {'1': got['passage|the prana']})[0] == [('prana', [(0, 4, 8)], None)]
