"""test_more_requests.py (#227): what doesn't fit into the first request goes into additional ones, and nothing is left out because a list is long.

Synthetic books only, with a stand-in for the AI's answers: nothing leaves this process and the key is a dummy.

    python -m pytest tests/test_more_requests.py -q
"""

import http.client, json, sys, threading
from collections import Counter
import pytest
from test_decide_allowance import live, load, stop
from test_digestfit import long_audit, word_audit
from test_figure_requests_run import HERE, book, decide, small_audit  # noqa: F401  (book is a fixture)

sys.path.insert(0, HERE)
from lib import blankpics, digestcover, digestfit, figpasses, morepasses as M, ocrwords, replies, tablegroups as T  # noqa: E402
from review import core  # noqa: E402


def table(i, cols=3, first=None, **kw):
    return {
        'obj': f'{1000 + i} 0',
        'page': 1 + i // 4,
        'cols': cols,
        'rows': 4,
        'header_cells': 0,
        'first_rows': first or ['Word | Meaning | Page', f'a{i} | b | {i}'],
        **kw,
    }


def table_audit(book, tmp_path, n, figures=3, make=table, shown=100):
    A = small_audit(book, tmp_path, figures)
    d = load(A / 'digest.json')
    ts = [make(i) for i in range(n)]
    if ts[shown:]:
        d.update(
            tables_not_shown=ts[shown:], left_out={'tables': digestcover.note(ts, ts[:shown])}, left_out_format='x'
        )
    d['tables'] = ts[:shown]
    (A / 'digest.json').write_text(json.dumps(d))
    return A


def extract(b):
    text = b['messages'][1]['content'][0]['text']
    return json.loads(text.split('```json\n', 1)[1].rsplit('\n```', 1)[0])


def is_more(b):
    return any(M.NOTE in c.get('text', '') for c in b['messages'][1]['content'])


def answers(first=None, more=None, seen=None):
    """A stand-in: first(extract) and more(extract, how many additional requests came before) each give a work order."""
    lock, seen = threading.Lock(), seen if seen is not None else []

    def reply(b, n):
        if (
            any(str(c.get('text', '')).startswith('Figure obj "') for c in b['messages'][1]['content'])
            and not is_more(b)
            and n > 1
        ):
            return stop(b)
        x = extract(b)
        if not is_more(b):
            return stop(b, text='```json\n' + json.dumps((first or (lambda x: {}))(x)) + '\n```')
        with lock:
            k = len(seen)
            seen.append(x)
        out = (more or (lambda x, k: {}))(x, k)
        return (
            out
            if isinstance(out, Exception) or 'choices' in out
            else stop(b, text='```json\n' + json.dumps(out) + '\n```')
        )

    return reply


def heads(x, *_):
    return {'tables': [{'obj': t['obj'], 'header_rows': 1, 'why': 'names the columns'} for t in x['tables']]}


def tables_of(R):
    return {t['obj'] for t in load(R / 'workorder.json').get('tables') or []}


def listed(R):
    """The deferrals this change writes about tables."""
    return [d for d in load(R / 'workorder.json')['deferrals'] if d['why'] in M.WHY.values()]


# ------------------------------------------------------------------ from the digest to the work order
def test_250_tables_are_decided_in_three_requests(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 250)
    R = tmp_path / 'r'
    seen = []
    monkeypatch.setitem(M.MOST, 'tables', 80)
    calls, code = live(A, R, monkeypatch, reply=answers(heads, heads, seen))
    assert code is None and len(calls) == 3
    assert [len(extract(json.loads(c)).get('tables') or []) for c in calls][0] == 100 and sorted(
        len(x['tables']) for x in seen
    ) == [75, 75]
    first = json.loads(calls[0])['messages'][1]['content']
    assert (
        'tables_not_shown' not in first[0]['text']
        and 'Decide each table shown here. The others are decided separately, so do not defer them' in first[0]['text']
    )
    run = load(R / 'run.json')
    m = run['more_passes']
    assert (
        len(tables_of(R)) == 250
        and m['tables'] == {'total': 250, 'decided': 250, 'deferred': 0, 'refused': 0, 'undecided': 0}
        and not listed(R)
    )
    assert (
        m['requests'] == 2
        and m['items'] == {'tables': 150}
        and run['figure_passes']['requests'] == 0
        and run['figure_passes']['state'] == 'merged'
    )
    assert all(len(x['examples']) == 10 and x['examples'][0]['decision'] == {'header_rows': 1} for x in seen)
    assert [q['kind'] for q in load(R / 'passes.json')['more']['requests']] == ['tables'] * 2
    e = run['estimate']
    assert e['requests'] == 3 and e['worst_case_total_usd'] == pytest.approx(
        sum(p['worst_case_usd'] for p in e['passes']), abs=1e-3
    )
    assert e['worst_case_total_usd'] < e['worst_case_with_second_attempts_usd']


def test_100_tables_are_one_request_as_before(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 100)
    R = tmp_path / 'r'
    calls, code = live(A, R, monkeypatch, reply=answers(heads))
    run = load(R / 'run.json')
    assert (
        code is None
        and len(calls) == 1
        and not {'more_passes', 'figure_passes', 'passes'} & set(run)
        and 'decided separately' not in str(calls[0])
        and not (R / 'passes.json').exists()
    )


def test_a_request_cut_off_and_then_failing_leaves_its_tables_to_a_person(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 250)
    R = tmp_path / 'r'
    monkeypatch.setitem(M.MOST, 'tables', 80)
    tries = []

    def more(x, k):
        if x['tables'][-1]['obj'] != '1249 0':
            return heads(x)
        tries.append(1)
        return {
            'choices': [{'message': {'content': '{"tables": ['}, 'finish_reason': 'length'}],
            'usage': {'prompt_tokens': 1000, 'completion_tokens': 32000, 'cost': 0.3},
        }

    calls, code = live(A, R, monkeypatch, reply=answers(heads, more))
    run = load(R / 'run.json')
    m = run['more_passes']
    (d,) = listed(R)
    assert (
        code is None
        and len(tries) == 2
        and len(tables_of(R)) == 175
        and d['why'] == M.WHY['failed']
        and d['what'] == 'Headers for 75 tables'
        and d['pages'] == sorted({1 + i // 4 for i in range(175, 250)})
    )
    assert m['tables'] == {'total': 250, 'decided': 175, 'deferred': 0, 'refused': 0, 'undecided': 75} and [
        (x['kind'], x['items'], len(x['objs'])) for x in m['failed']
    ] == [('tables', 75, 75)]
    assert 'failed' not in run['figure_passes']


@pytest.mark.parametrize(
    'broken',
    [
        http.client.IncompleteRead(b'{"cho', 900),
        ConnectionResetError('reset'),
        json.JSONDecodeError('Expecting value', '<html>', 0),
    ],
    ids=['broke off', 'reset', 'not JSON'],
)
@pytest.mark.parametrize('times', [1, 2])
def test_an_answer_that_breaks_off_is_asked_for_once_more_and_never_stops_the_run(
    book, tmp_path, monkeypatch, broken, times
):
    A = table_audit(book, tmp_path, 250)
    R = tmp_path / 'r'
    monkeypatch.setitem(M.MOST, 'tables', 80)
    tries = []

    def more(x, k):
        if x['tables'][-1]['obj'] != LAST:
            return heads(x)
        tries.append(1)
        return broken if len(tries) <= times else heads(x)

    calls, code = live(A, R, monkeypatch, reply=answers(heads, more))
    assert code is None and len(tries) == 2 and len(calls) == 4
    run = load(R / 'run.json')
    assert len(tables_of(R)) == (250 if times == 1 else 175) and [d['why'] for d in listed(R)] == [M.WHY['failed']] * (
        times - 1
    )
    p = run['passes'][-1]
    assert [('cause' in (c.get('error') or {}), c.get('worst_usd', 0) > 0) for c in p['calls']] == [
        (True, True)
    ] * times + [(False, False)] * (2 - times)


def test_an_answer_about_another_requests_table_is_refused(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 250)
    R = tmp_path / 'r'
    monkeypatch.setitem(M.MOST, 'tables', 80)
    first = lambda x: {
        'tables': heads(x)['tables'] + [{'obj': '1200 0', 'header_rows': 3}]
    }  # a table the first request didn't show
    more = lambda x, k: {
        **heads(x),
        'tables': [t for t in heads(x)['tables'] if t['obj'] != '1200 0']
        + [{'obj': '1000 0', 'header_rows': 2}, {'obj': '9 9', 'header_rows': 1}],
        'document': {'lang': 'fr'},
    }
    calls, code = live(A, R, monkeypatch, reply=answers(first, more))
    assert code is None
    wo = load(R / 'workorder.json')
    assert (
        {t['obj']: t['header_rows'] for t in wo['tables']}['1000 0'] == 1
        and (wo.get('document') or {}).get('lang') != 'fr'
        and '1200 0' not in tables_of(R)
    )
    why = [x['why'] for x in load(R / 'validation.json')['dropped']]
    assert (
        any('did not show' in w for w in why)
        and sum('not one of the tables sent' in w for w in why) == 4
        and any('decides nothing else' in w for w in why)
    )
    assert listed(R)[0]['what'] == 'Headers for 1 table'


def test_a_general_deferral_of_an_additional_request_counts_for_no_table(book, tmp_path, monkeypatch):
    """Change A: whatever the AI writes, every table without a decision of its own is listed once, with its pages."""
    A = table_audit(book, tmp_path, 150)
    R = tmp_path / 'r'
    general = {
        'deferrals': [
            {'topic': 'Tables and Lists', 'what': 'Every table needs headers', 'why': 'A person looks at them.'}
        ]
    }
    _, code = live(A, R, monkeypatch, reply=answers(lambda x: general, lambda x, k: general))
    assert code is None
    wo = load(R / 'workorder.json')
    (d,) = listed(R)
    assert d['what'] == 'Headers for 150 tables' and d['pages'] == list(range(1, 39))
    assert [x['what'] for x in wo['deferrals']].count('Every table needs headers') == 1  # the first request's own stays
    assert load(R / 'run.json')['more_passes']['tables'] == {
        'total': 150,
        'decided': 0,
        'deferred': 0,
        'refused': 0,
        'undecided': 150,
    }


def test_a_deferral_that_names_its_tables_is_kept_with_their_pages(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 150)
    R = tmp_path / 'r'
    own = lambda x, k: {
        'deferrals': [{'what': 'Two tables', 'why': 'unclear', 'objs': [t['obj'] for t in x['tables'][:2]]}],
        'tables': heads(x)['tables'][2:],
    }
    live(A, R, monkeypatch, reply=answers(heads, own))
    wo = load(R / 'workorder.json')
    assert (
        [(d['what'], d['pages']) for d in wo['deferrals'] if d['what'] == 'Two tables'] == [('Two tables', [26])]
        and not listed(R)
        and load(R / 'run.json')['more_passes']['tables']['deferred'] == 2
    )


def test_without_a_decision_in_the_first_answer_one_request_goes_first_and_its_decisions_are_the_others_examples(
    book, tmp_path, monkeypatch
):
    """Change B, and C and F with it: the leading request is the one whose tables look like most of the others."""
    odd = lambda i: table(i, first=['1 | 2 | 3', '4 | 5 | 6']) if 100 <= i < 180 else table(i)
    A = table_audit(book, tmp_path, 340, make=odd)
    R = tmp_path / 'r'
    seen = []
    monkeypatch.setitem(M.MOST, 'tables', 80)
    calls, code = live(A, R, monkeypatch, reply=answers(None, heads, seen))
    assert code is None and len(calls) == 4 and len(seen) == 3
    assert (
        'examples' not in seen[0]
        and seen[0]['tables'][0]['obj'] == '1180 0'
        and all(x['examples'] for x in seen[1:])
        and len(tables_of(R)) == 240
        and listed(R)[0]['what'] == 'Headers for 100 tables'
    )
    notes = [
        c['text'] for b in calls[1:] for c in json.loads(b)['messages'][1]['content'] if M.NOTE in c.get('text', '')
    ]
    assert all(
        'Where rows are left out, row_shapes gives the row numbers' in n
        and 'Decide each table from its own rows' in n
        and 'shown in full' not in n
        for n in notes
    )
    seen = []
    live(A, tmp_path / 'r2', monkeypatch, reply=answers(None, None, seen))
    assert len(seen) == 3 and not any('examples' in x for x in seen)  # none either: the others still go out
    assert listed(tmp_path / 'r2')[0]['what'] == 'Headers for 340 tables'


def test_figure_and_table_requests_together(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 150, figures=130)
    R = tmp_path / 'r'
    calls, code = live(A, R, monkeypatch, reply=answers(heads, heads))
    assert code is None and len(calls) == 3
    run = load(R / 'run.json')
    wo = load(R / 'workorder.json')
    side = load(R / 'passes.json')
    assert (
        run['figure_passes']['requests'] == 1
        and run['more_passes']['requests'] == 1
        and len(wo['tables']) == 150
        and len(wo['alt']) == 30
    )
    assert [p['pass'] for p in side['passes']] == ['2'] and [q['pass'] for q in side['more']['requests']] == ['3']


def test_5000_lines_that_look_like_headings_are_all_asked_about(book, tmp_path, monkeypatch):
    A = long_audit(book, tmp_path, lines=5000)
    R = tmp_path / 'r'
    seen = []
    more = lambda x, k: {'retype': [{'obj': c['obj'], 'type': 'H2'} for c in x['heading_candidates'][:1]]}
    calls, code = live(
        A,
        R,
        monkeypatch,
        reply=answers(lambda x: {'retype': [{'obj': x['heading_candidates'][0]['obj'], 'type': 'H1'}]}, more, seen),
    )
    assert code is None
    asked = [c['obj'] for b in calls for c in extract(json.loads(b))['heading_candidates']]
    assert len(asked) == len(set(asked)) == 5000 and seen
    assert (
        len(load(R / 'workorder.json')['retype']) == 1 + len(seen)
        and all(x['levels_given'] and x['headings_around'] for x in seen)
        and all(json.loads(c)['max_tokens'] <= 128000 for c in calls)
        and not any('temperature' in json.loads(c) for c in calls)
    )


def test_word_forms_without_room_are_read_in_additional_requests(book, tmp_path, monkeypatch):
    A = word_audit(book, tmp_path, 9000)
    R = tmp_path / 'r'
    more = lambda x, k: {'ocr_words': {str(w['id']): w['text'].replace('kii', 'kiʻi') for w in x['ocr_words'][:1]}}
    calls, code = live(A, R, monkeypatch, '--book-max-usd', '90', reply=answers(None, more))
    assert code is None
    w = load(R / 'run.json')['ocr_words']
    assert (
        w['not_sent'] == 0
        and w['sent'] + w['in_additional_requests'] == 9000
        and len(load(R / 'workorder.json')['ocr_words']) == len(calls) - 1
    )
    assert (
        len(w['list']) == w['sent']
        and len(w['list_additional']) == w['in_additional_requests']
        and not set(w['list']) & set(w['list_additional'])
    )  # the language step takes both as asked about
    assert all(sum(c.get('type') == 'image_url' for c in json.loads(b)['messages'][1]['content']) <= 100 for b in calls)


def test_a_book_past_its_limit_is_refused_before_any_request(book, tmp_path, monkeypatch):
    """No list is cut because of the PDF's limit: the book stops, and the limit to raise is named."""
    A = table_audit(book, tmp_path, 400)
    calls, code = live(A, tmp_path / 'r', monkeypatch, '--book-max-usd', '0.5', reply=answers(heads, heads))
    assert calls == [] and 'BOOK_MAX_USD=' in str(code)


# ------------------------------------------------------------------ odd answers, and a run that stops
LAST = '1249 0'  # the last table of the 250: the request that shows it gets the odd answer


@pytest.mark.parametrize(
    'odd',
    [
        {'deferrals': [{'what': 'Some tables', 'pages': [[50, 60]]}]},
        {'deferrals': [{'what': 'Some tables', 'pages': [{'from': 50}], 'objs': {'a': 1}}, 7]},
        {'tables': [{'obj': [LAST], 'header_rows': 1}, {'obj': {'a': 1}}, 3, None]},
        {'tables': 'none', 'deferrals': 4, 'retype': None},
    ],
)
def test_odd_values_in_an_additional_answer_stop_nothing(book, tmp_path, monkeypatch, odd):
    """The leading request (the first answer decides no table here), then one of the others, gets the odd answer."""
    A = table_audit(book, tmp_path, 250)
    monkeypatch.setitem(M.MOST, 'tables', 80)
    for name, first, hit in (
        ('lead', None, lambda x, k: k == 0),
        ('other', heads, lambda x, k: x['tables'][-1]['obj'] == LAST),
    ):
        R = tmp_path / name
        calls, code = live(A, R, monkeypatch, reply=answers(first, lambda x, k: odd if hit(x, k) else heads(x)))
        assert code is None and len(calls) == 3
        t = load(R / 'run.json')['more_passes']['tables']
        assert t['decided'] == len(tables_of(R)) == (75 if name == 'lead' else 175) and t['total'] == 250 == sum(
            v for k, v in t.items() if k != 'total'
        )


def test_odd_rows_in_a_figure_answer_cost_only_themselves(book, tmp_path, monkeypatch):
    A = small_audit(book, tmp_path, 130)
    R = tmp_path / 'r'

    def reply(b, n):
        if n == 1:
            return stop(b)
        good = json.loads(stop(b)['choices'][0]['message']['content'][8:-4])
        good['alt'] += [{'obj': ['1 0'], 'alt': 'x'}, {'obj': {'a': 1}}, 5]
        good['artifacts'] = {'elements': [{'obj': [1]}, 'x']}
        good['page_figures'] = [{'page': [1], 'alt': 'x'}]
        return stop(b, text='```json\n' + json.dumps(good) + '\n```')

    calls, code = live(A, R, monkeypatch, reply=reply)
    run = load(R / 'run.json')
    assert (
        code is None
        and len(calls) == 2
        and len(load(R / 'workorder.json')['alt']) == 130
        and 'failed' not in run['figure_passes']
    )


def test_an_answer_that_cannot_be_used_counts_as_failed_and_the_others_go_on(book, tmp_path, monkeypatch):
    """Half a character pair can't be written to a file. The answer stays as it came, so a replay reaches the same result."""
    A = table_audit(book, tmp_path, 250)
    R = tmp_path / 'r'
    monkeypatch.setitem(M.MOST, 'tables', 80)
    bad = lambda x: {'tables': [{**t, 'why': '\ud800'} for t in heads(x)['tables']]}
    calls, code = live(
        A, R, monkeypatch, reply=answers(heads, lambda x, k: bad(x) if x['tables'][-1]['obj'] == LAST else heads(x))
    )
    assert code is None and len(calls) == 3
    run = load(R / 'run.json')
    (f,) = run['more_passes']['failed']
    (d,) = listed(R)
    assert (
        len(tables_of(R)) == 175
        and f['reason'] == figpasses.BAD_FORM
        and f['items'] == 75
        and d['why'] == M.WHY['failed']
    )
    assert [p['outcome'] for p in run['passes'] if p['pass'] == f['pass']] == ['failed'] and [
        q['outcome'] for q in load(R / 'passes.json')['more']['requests']
    ] == ['done', 'done']
    r = decide(A, tmp_path / 'again', '--response-file', saved(R, tmp_path))
    assert r.returncode == 0, r.stderr
    assert (
        tables_of(tmp_path / 'again') == tables_of(R)
        and load(tmp_path / 'again' / 'run.json')['more_passes']['tables'] == run['more_passes']['tables']
    )


def test_a_refused_decision_is_counted_and_listed_for_a_person(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 150)
    R = tmp_path / 'r'
    first = lambda x: {
        'tables': [
            {**t, 'header_rows': 9} if t['obj'] == '1004 0' else t for t in heads(x)['tables'] if t['obj'] != '1000 0'
        ]
    }
    more = lambda x, k: {
        'tables': [{**t, 'header_rows': 9} if t['obj'] == '1149 0' else t for t in heads(x)['tables'][1:]],
        'deferrals': [{'what': 'One table', 'why': 'unclear', 'objs': [x['tables'][0]['obj']]}],
    }
    calls, code = live(A, R, monkeypatch, reply=answers(first, more))
    assert code is None
    assert load(R / 'run.json')['more_passes']['tables'] == {
        'total': 150,
        'decided': 146,
        'deferred': 1,
        'refused': 2,
        'undecided': 1,
    }
    assert sorted((d['what'], d['why'], d['pages']) for d in listed(R)) == sorted(
        [('Headers for 2 tables', M.WHY['refused'], [2, 38]), ('Headers for 1 table', M.WHY['none'], [1])]
    )


def test_a_stopped_run_keeps_the_answers_that_had_arrived(book, tmp_path, monkeypatch):
    """The first answer and one of two additional ones had arrived: run_api.sh keeps them as a saved reply, which REPLY= reads at no cost."""
    A = table_audit(book, tmp_path, 250)
    R = tmp_path / 'r'
    monkeypatch.setitem(M.MOST, 'tables', 80)
    wait = threading.Event()

    def more(x, k):
        if x['tables'][-1]['obj'] != LAST:
            return heads(x)
        for _ in range(400):  # the other answer first
            if (R / 'passes.json').exists() and '"done"' in (R / 'passes.json').read_text():
                break
            wait.wait(0.05)
        return RuntimeError('the run was stopped')

    with pytest.raises(RuntimeError):
        live(A, R, monkeypatch, reply=answers(heads, more))
    run = load(R / 'run.json')
    assert run['figure_passes']['state'] == 'calling' and sorted(
        q['outcome'] for q in load(R / 'passes.json')['more']['requests']
    ) == ['done', 'failed']
    assert [replies.keep_stopped(str(R), run) for _again in range(2)] == ['stopped-1.txt'] * 2 and not (
        R / 'stopped-2.txt'
    ).exists()
    r = decide(A, tmp_path / 'again', '--response-file', R / 'stopped-1.txt')
    assert r.returncode == 0, r.stderr
    assert len(tables_of(tmp_path / 'again')) == 175 and [
        (d['what'], d['why']) for d in listed(tmp_path / 'again')
    ] == [('Headers for 75 tables', M.WHY['failed'])]
    (R / 'passes.json').write_text('{}')
    with pytest.raises(SystemExit, match='nothing was removed'):
        replies.keep_stopped(str(R), run)
    del run['resume']
    assert replies.keep_stopped(str(R), run) is None  # a run from before 2026-12-27


def place_audit(book, tmp_path, figures):
    """A book with one sheet of word forms and two sheets of single places of its first form."""
    audit = word_audit(book, tmp_path, 31, figures)
    d = load(audit / 'digest.json')
    d['ocr_places'] = [
        {'id': 32 + i, 'of': 1, 'text': 'kii1', 'page': 1 + i, 'nth': 1, 'at': [10.0, 20.0]} for i in range(40)
    ]
    d['ocr_place_sheets'] = [{'ids': ids, 'image': 'sheet.png'} for ids in ([32, 62], [63, 71])]
    (audit / 'digest.json').write_text(json.dumps(d))
    return audit


def labels(body):
    return [c['text'] for c in json.loads(body)['messages'][1]['content'] if c['type'] == 'text']


@pytest.mark.parametrize(
    'figures, requests, sent',
    [
        (130, 2, 40),  # 97 figures, the sheet of forms and the 2 of places; then 33 figures
        (97, 1, 40),  # all of it fits
        (98, 1, 0),  # one image too many, and no figure goes to a later request: none is added for the places
        (199, 2, 0),  # the later request is full
    ],
)
def test_single_places_get_room_before_figures_when_that_takes_no_further_request(
    book, tmp_path, monkeypatch, figures, requests, sent
):
    if figures > 130:
        base = load(book[1] / 'digest.json')
        more = [{**f, 'obj': f'{f["obj"]}9'} for f in base['figures']]
        book = (book[0], book[1], {**book[2], 'figures': base['figures'] + more})
    audit, run_dir = place_audit(book, tmp_path, figures), tmp_path / 'r'
    readings = {'ocr_words': {'1': 'kiʻi1', '33': 'kii1'}}
    calls, code = live(
        audit, run_dir, monkeypatch, '--max-usd', '9', '--book-max-usd', '90', reply=answers(lambda _request: readings)
    )
    assert code is None and len(calls) == requests
    run, texts = load(run_dir / 'run.json'), [labels(body) for body in calls]
    assert (run['ocr_words']['places']['listed'], run['ocr_words']['places']['sent']) == (40, sent)
    shown = [t.split('"')[1] for part in texts for t in part if t.startswith('Figure obj "')]
    assert len(shown) == len(set(shown)) == figures
    assert all(json.dumps(json.loads(body)).count('"image_url": {') <= 100 for body in calls)
    order = load(run_dir / 'workorder.json')
    assert [p['id'] for p in order['ocr_places']] == list(
        range(32, 72)
    )  # each is on record, so none takes the reading of its form
    assert open_places(order) == ({ocrwords.PLACE_LEFT_OUT: 39} if sent else {ocrwords.PLACE_UNSENT: 40})


def open_places(order):
    """{why: how many places have no reading of their own}."""
    return dict(Counter(p['unread'] for p in order['ocr_places'] if p.get('unread')))


# ------------------------------------------------------------------ saved answers
def saved(R, tmp_path):
    from lib import replay

    out = tmp_path / 'reply.txt'
    out.write_text((R / 'reply.txt').read_text())
    (tmp_path / 'reply.txt.passes.json').write_text((R / 'passes.json').read_text())
    run = load(R / 'run.json')
    (tmp_path / 'reply.txt.meta.json').write_text(
        json.dumps({'model': run['model'], 'figure_passes': run['figure_passes'], 'more_passes': run['more_passes']})
    )
    return out


def saved_whole(run_dir, folder):
    """A finished run's answer as a saved reply, with all that REPLY= and FROM= take along."""
    run, reply = load(run_dir / 'run.json'), folder / 'whole.txt'
    reply.write_text((run_dir / 'reply.txt').read_text())
    call = {k: run.get(k) for k in ('model', 'prompt_file', 'prompt_sha256')}
    meta = {
        'model': run['model'],
        **ocrwords.carried(run),
        **digestfit.carried(run),
        **blankpics.carried(run),
        'original_call': call,
    }
    if passes := run.get('figure_passes'):
        call.update(
            {f'figure_{k}': passes[k] for k in ('prompt_file', 'prompt_sha256') if k in passes}
        )  # neither without a request about figures
        meta['figure_passes'] = {k: passes[k] for k in ('requests', 'fingerprint') if k in passes}
        if run.get('more_passes'):
            meta['more_passes'] = run['more_passes']
        (folder / 'whole.txt.passes.json').write_text((run_dir / 'passes.json').read_text())
    (folder / 'whole.txt.meta.json').write_text(json.dumps(meta))
    return reply


@pytest.mark.parametrize(
    'figures, blank, requests',
    [
        (130, (0, 1, 120), 2),
        (
            102,
            (0, 1, 2, 3, 4),
            1,
        ),  # 97 pictures and 3 sheets are 100 images: the blank ones must not take their room when the answer is used again
        (20, (0, 19), 1),
    ],
)
def test_an_answer_with_places_and_blank_pictures_gives_the_same_work_order_again(
    book, tmp_path, monkeypatch, figures, blank, requests
):
    audit, run_dir = place_audit(book, tmp_path, figures), tmp_path / 'r'
    d = load(audit / 'digest.json')
    white = [d['figures'][i]['obj'] for i in blank]
    for i in blank:
        d['figures'][i]['blank'] = True
    (audit / 'digest.json').write_text(json.dumps(d))

    def reply(body, number):
        out = stop(body)
        if number > 1:
            return out
        shown = [t.split('"')[1] for t in labels(json.dumps(body)) if t.startswith('Figure obj "')]
        order = {
            'alt': [{'obj': o, 'alt': 'A small coloured block.'} for o in shown],
            'ocr_words': {'1': 'kiʻi1', '33': 'kii1'},
            'artifacts': {'elements': [{'obj': o, 'label': 'blank picture'} for o in white]},
        }
        out['choices'][0]['message']['content'] = '```json\n' + json.dumps(order) + '\n```'
        return out

    calls, code = live(audit, run_dir, monkeypatch, '--max-usd', '9', '--book-max-usd', '90', reply=reply)
    assert code is None and len(calls) == requests
    first = load(run_dir / 'workorder.json')
    assert len(first['alt']) == figures - len(blank) and [x['obj'] for x in first['artifacts']['elements']] == white
    assert len(first['ocr_words']) == 1 and [p['id'] for p in first['ocr_places'] if not p.get('unread')] == [33]
    replayed = decide(audit, tmp_path / 'again', '--response-file', saved_whole(run_dir, tmp_path))
    assert replayed.returncode == 0, replayed.stderr
    again = load(tmp_path / 'again' / 'workorder.json')
    assert {k: again.get(k) for k in ('alt', 'artifacts', 'ocr_words', 'ocr_places', 'deferrals')} == {
        k: first.get(k) for k in ('alt', 'artifacts', 'ocr_words', 'ocr_places', 'deferrals')
    }


def blank_run(book, tmp_path, monkeypatch, blank, named):
    """A finished run of a book in which the pictures `blank` are white; the answer calls those in `named` decoration. (audit, run folder, their tags)"""
    audit, run_dir = small_audit(book, tmp_path, 4), tmp_path / 'r'
    white = whiten(audit, blank)
    hidden = [{'obj': white[blank.index(i)], 'type': 'Layout', 'label': blankpics.LABEL} for i in named]
    calls, code = live(audit, run_dir, monkeypatch, reply=answers(lambda _shown: {'artifacts': {'elements': hidden}}))
    assert code is None and len(calls) == 1
    return audit, run_dir, white


def whiten(audit, blank):
    """Only the pictures in `blank` are proven blank from now on."""
    d = load(audit / 'digest.json')
    for i, figure in enumerate(d['figures']):
        figure.pop('blank', None)
        if i in blank:
            figure['blank'] = True
    (audit / 'digest.json').write_text(json.dumps(d))
    return [d['figures'][i]['obj'] for i in blank]


def decoration(run_dir):
    return {
        x['obj']: x.get('found_by')
        for x in (load(run_dir / 'workorder.json').get('artifacts') or {}).get('elements') or []
    }


def test_a_blank_picture_that_the_answer_left_out_is_hidden_and_says_who_found_it(book, tmp_path, monkeypatch):
    _audit, run_dir, white = blank_run(book, tmp_path, monkeypatch, [0, 2], [0])
    assert decoration(run_dir) == {white[0]: None, white[1]: 'pipeline'}
    record = load(run_dir / 'run.json')['blank_pictures']
    assert [row[0] for row in record['pictures']] == white and record['proof'].startswith(blankpics.PROOF)


@pytest.mark.parametrize('recorded', [True, False])
def test_a_picture_that_is_not_proven_blank_any_more_is_decided_by_a_person(book, tmp_path, monkeypatch, recorded):
    """The answer is used again after the audit stopped calling the first picture blank. Nobody has ever seen it, so it is not hidden."""
    audit, run_dir, white = blank_run(book, tmp_path, monkeypatch, [0, 2], [0, 2])
    saved_reply = saved_whole(run_dir, tmp_path)
    if not recorded:  # an answer from before the record: its own label says so
        path = tmp_path / 'whole.txt.meta.json'
        path.write_text(json.dumps({k: v for k, v in load(path).items() if k != blankpics.RECORD}))
    whiten(audit, [2])
    replayed = decide(audit, tmp_path / 'again', '--response-file', saved_reply)
    assert replayed.returncode == 0, replayed.stderr
    assert decoration(tmp_path / 'again') == {white[1]: None}
    order, dropped = (
        load(tmp_path / 'again' / 'workorder.json'),
        load(tmp_path / 'again' / 'validation.json')['dropped'],
    )
    assert [x['item']['obj'] for x in dropped if x['why'] == blankpics.LOST] == [white[0]]
    (entry,) = [x for x in order['deferrals'] if x['what'] == '1 picture once found blank']
    assert entry['pages'] == [load(audit / 'digest.json')['figures'][0]['page']]


# ------------------------------------------------------------------ a caption is decided with its table, by the request that decides the table
def captioned(i):
    """The 121st table has a caption. It stands past the first request's 100 tables, so an additional request decides it."""
    return table(i, **({'obj': OWNER, 'caption': {'obj': CAPTION, 'text': 'DRILLS'}} if i == 120 else {}))


CAPTION, OWNER = '10081 0', '3577 0'


def caption_order(book, tmp_path, monkeypatch, first, owner):
    """(the audit, the run folder). The digest lists the caption among its elements too, as in a book with a style for it."""
    audit, run_dir = table_audit(book, tmp_path, 150, make=captioned), tmp_path / 'r'
    d = load(audit / 'digest.json')
    d['elements'] = [*d['elements'], {'obj': CAPTION, 'style': 'Caption', 'page': 31, 'text': 'DRILLS'}]
    (audit / 'digest.json').write_text(json.dumps(d))
    calls, code = live(
        audit, run_dir, monkeypatch, reply=answers(lambda x: {**heads(x), **first}, lambda x, _k: {**heads(x), **owner})
    )
    assert code is None and len(calls) == 2
    return audit, run_dir


APART = {'flatten': [{'obj': OWNER, 'why': 'a frame'}]}


@pytest.mark.parametrize(
    'first, owner, kinds',
    [
        ('P', {**APART, 'retype': [{'obj': CAPTION, 'type': 'H3'}]}, ['H3']),
        ('P', APART, []),  # its owner gave it no type, so apply.py makes it a paragraph
        ('P', {}, []),  # the table stays, and so does its caption
        ('H2', {'retype': [{'obj': CAPTION, 'type': 'H3'}]}, []),  # a type without the table's own decision
        ('P', {**APART, 'retype': [{'obj': CAPTION, 'type': 'Span'}]}, []),
    ],
)
def test_the_request_that_decides_a_table_decides_its_caption(book, tmp_path, monkeypatch, first, owner, kinds):
    audit, run_dir = caption_order(book, tmp_path, monkeypatch, {'retype': [{'obj': CAPTION, 'type': first}]}, owner)
    order, dropped = load(run_dir / 'workorder.json'), load(run_dir / 'validation.json')['dropped']
    assert [x['type'] for x in order.get('retype') or []] == kinds
    assert M.CAPTION_ELSEWHERE in [x['why'] for x in dropped if x['item'] == {'obj': CAPTION, 'type': first}]
    replayed = decide(audit, tmp_path / 'again', '--response-file', saved_whole(run_dir, tmp_path))
    assert replayed.returncode == 0, replayed.stderr
    assert load(tmp_path / 'again' / 'workorder.json').get('retype') == order.get('retype')


def test_readings_of_places_that_changed_are_left_out_with_the_reason(book, tmp_path, monkeypatch):
    """The form keeps its reading, the places keep their OCR text, and the record says why the two readings of single places are not used."""
    audit, run_dir = place_audit(book, tmp_path, 20), tmp_path / 'r'
    readings = {'ocr_words': {'1': 'kiʻi1', '33': 'kii1', '34': 'kii1'}}
    _calls, code = live(
        audit, run_dir, monkeypatch, '--max-usd', '9', '--book-max-usd', '90', reply=answers(lambda _request: readings)
    )
    assert code is None
    d = load(audit / 'digest.json')
    d['ocr_places'][1]['at'] = [52.0, 20.0]
    (audit / 'digest.json').write_text(json.dumps(d))
    replayed = decide(audit, tmp_path / 'again', '--response-file', saved_whole(run_dir, tmp_path))
    assert replayed.returncode == 0, replayed.stderr
    order, dropped = (
        load(tmp_path / 'again' / 'workorder.json'),
        load(tmp_path / 'again' / 'validation.json')['dropped'],
    )
    assert [w['id'] for w in order['ocr_words']] == [1] and open_places(order) == {ocrwords.PLACE_UNSENT: 40}
    assert [(x['item'], x['why']) for x in dropped if x['where'] == 'ocr_words'] == [
        ('2 readings of single places', 'the places are not the ones the AI was asked about')
    ]


def test_a_replay_gives_the_same_work_order_and_a_changed_table_counts_as_not_answered(book, tmp_path, monkeypatch):
    A = table_audit(book, tmp_path, 150)
    R = tmp_path / 'r'
    live(A, R, monkeypatch, reply=answers(heads, heads))
    rp = saved(R, tmp_path)
    r = decide(A, tmp_path / 'again', '--response-file', rp)
    assert r.returncode == 0, r.stderr
    a, b = load(R / 'workorder.json'), load(tmp_path / 'again' / 'workorder.json')
    assert a['tables'] == b['tables'] and a.get('deferrals') == b.get('deferrals')
    d = load(A / 'digest.json')
    d['tables_not_shown'][3]['first_rows'][1] = 'something | else | 1'
    (A / 'digest.json').write_text(json.dumps(d))
    r = decide(A, tmp_path / 'changed', '--response-file', rp)
    assert r.returncode == 0, r.stderr
    R2 = tmp_path / 'changed'
    assert (
        tables_of(R) - tables_of(R2) == {'1103 0'}
        and [(x['what'], x['why']) for x in listed(R2)] == [('Headers for 1 table', M.WHY['stale'])]
        and load(R2 / 'run.json')['more_passes']['stale'] == ['2']
    )
    (tmp_path / 'reply.txt.passes.json').unlink()
    r = decide(A, tmp_path / 'none', '--response-file', rp)
    assert r.returncode and not (tmp_path / 'none' / 'workorder.json').exists()


def test_an_older_answer_decides_nothing_about_tables_it_was_not_shown(book, tmp_path):
    """Change D: a reply saved before there were additional requests."""
    A = table_audit(book, tmp_path, 120)
    rp = tmp_path / 'old.txt'
    rp.write_text(
        '```json\n'
        + json.dumps({'tables': [{'obj': '1000 0', 'header_rows': 1}, {'obj': '1110 0', 'header_rows': 1}]})
        + '\n```'
    )
    r = decide(A, tmp_path / 'r', '--response-file', rp)
    assert r.returncode == 0, r.stderr
    assert tables_of(tmp_path / 'r') == {'1000 0'} and any(
        'did not show' in x['why'] for x in load(tmp_path / 'r' / 'validation.json')['dropped']
    )


# ------------------------------------------------------------------ the parts by themselves
def test_a_cut_keeps_a_continued_pair_together_or_shows_the_earlier_table():
    ts = [table(i) for i in range(30)]
    [t.update(may_continue={'obj': ts[i - 1]['obj']}) for i, t in enumerate(ts) if i in (14, 15, 16)]
    linked = M._linked('tables', ts)
    parts = M.cut(ts, 15, linked, lambda a, b: False)
    assert len(parts) > 1 and not any(linked(a[-1], b[0]) for a, b in zip(parts, parts[1:]))
    [t.update(may_continue={'obj': ts[i - 1]['obj']}) for i, t in enumerate(ts) if i]
    assert len(M.cut(ts, 15, linked, lambda a, b: False)) == 2  # a chain longer than a request is cut
    d = {'source': {}, 'tables': ts[:15], 'tables_not_shown': ts[15:]}
    x = M.context('tables', ts[15:], d, d, heads({'tables': ts[:15]}))
    assert [(t['obj'], t['decision']) for t in x['earlier_tables']] == [
        ('1014 0', {'header_rows': 1})
    ] and '1014 0' not in [e['obj'] for e in x['examples']]


def test_examples_follow_the_pattern_of_the_first_two_rows():
    a = [table(i, cols=2, first=['1 | x', '2 | y']) for i in range(3)]
    b = [table(i, cols=2, first=['Word | Meaning', 'x | y']) for i in range(3, 6)]
    said = [(t, {'header_rows': 1}) for t in b + a]
    ex = M.examples('tables', [table(9, cols=2, first=['7 | q', '8 | r'])], said, 3)
    assert [e['obj'] for e in ex] == [t['obj'] for t in a]
    assert T.pattern(a[0]) == ('9a', '9a')


def test_tables_that_look_alike_with_different_headers_are_listed():
    ts = [table(i) for i in range(4)] + [table(9, first=['Other | row | here'])]
    wo = {'tables': [{'obj': t['obj'], 'header_rows': 1} for t in ts[:3]] + [{'obj': ts[4]['obj'], 'header_rows': 2}]}
    (g,) = T.uneven(ts, wo)
    assert sorted(len(v) for v in g.values()) == [1, 3] and not T.uneven(ts[:3], wo) and not T.uneven(ts, {})
    said = core.alike_notes(wo, {'tables': ts}, {})
    assert (
        set(said) == {t['obj'] for t in ts[:4]}
        and len(set(said.values())) == 1
        and '4 tables of this book' in said[ts[3]['obj']]
        and "didn't treat them the same way: 3 " in said[ts[3]['obj']]
    )
    notes = {
        i['id']: i['context'].get('notes') or [] for i in core.build_items(wo, {'tables': ts, 'source': {'pages': 40}})
    }  # #227 (332): on the card of each, beside its decision
    assert (
        all(said[t['obj']] in notes[f'tables:{t["obj"]}'] for t in ts[:3])
        and said[ts[0]['obj']] not in notes[f'tables:{ts[4]["obj"]}']
    )
