"""test_unreadable_costs.py: what a PDF has cost and can't be read is never taken for $0 (lib/costread.py): the money that can be read still counts and
is shown with a note, and nothing more is sent for the PDF, or for its batch, wherever the PDF is. No book, no model.

    python -m pytest tests/test_unreadable_costs.py -q
"""

import json
import os
import re
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import costs, damage, requestbudget  # noqa: E402
from test_band_whole_lines import report  # noqa: E402
from test_batches import body, facts, ready_batch, refill  # noqa: E402
from test_damaged_details import kept_job, put, queue  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (fixtures)
from test_webapp_held import held_run  # noqa: E402
from webapp import batches as BT  # noqa: E402
from webapp import books as BK  # noqa: E402
from webapp import failures as F  # noqa: E402
from webapp import home as HM  # noqa: E402
from webapp import jobs  # noqa: E402
from webapp import newrun as NR  # noqa: E402
from webapp import runmeta as RM  # noqa: E402
from webapp import runs as RN  # noqa: E402
from webapp import spend as SP  # noqa: E402
from webapp import trash as TR  # noqa: E402

BROKEN = ('', '{', 'null', '3', 'true', 'false', '"x"', '[' * 200_000)  # no file of costs is any of these
AMOUNTS = ('1', '', True, False, -1, float('nan'), float('inf'), 1e300, [], {}, [1])
OBJECTS = (3, True, False, '', 'x', [], [1])  # where an object belongs
LISTS = (3, True, False, '', 'x', {}, {'a': 1}, [3], [None], [[]])  # where a list of objects belongs
CHECK = {'schema': 'handedit-check/1', 'cost_usd': 0.25}


def paid(**more):
    return {'model': 'anthropic/x', 'usage': {'cost_usd': 0.25}, **more}


def step(**more):
    return {'cost_usd': 0.25, **more}


def wrong_values():
    """(file, its data, with one value of a cost wrong)."""
    for bad in AMOUNTS:
        yield 'run.json', {'usage': {'cost_usd': bad}}
        yield 'run.json', paid(passes=[{'pass': '1', 'usage': {'cost_usd': bad}}])
        yield 'run.json', paid(passes=[{'pass': '1', 'calls': [{'usage': {'cost_usd': bad}}]}])
        yield 'run.json', paid(passes=[{'pass': '1', 'calls': [{'worst_usd': bad}]}])
        yield 'run.json', paid(figure_passes={'in_flight': [{'worst_usd': bad}]})
        yield 'run.json', paid(figure_passes={'stopped_in_flight': [{'paid_usd': bad}]})
        yield 'run.json', paid(figure_passes={'cut_off_retries': [{'cost_usd': bad}]})
        yield 'run.json', paid(charge_not_known={'worst_usd': bad})
        yield 'attempts.json', [{'cost_usd': bad}]
        yield 'attempts.json', [{'worst_usd': bad}]
        for name, rows in (('page_reads_run.json', 'pages'), ('language_run.json', 'requests')):
            yield name, {'cost_usd': bad}
            yield name, step(**{rows: [{'cost_usd': bad}]})
            yield name, step(**{rows: [{'worst_usd': bad}]})
            yield name, step(in_flight=[{'worst_usd': bad}])
            yield name, step(stopped_in_flight=[{'paid_usd': bad}])
        yield 'language_run.json', step(earlier_cost_usd=bad)
        for name in ('cost_usd', 'worst_usd', 'earlier_cost_usd'):
            yield '_handedit/ai_check.json', {**CHECK, name: bad}
            yield '_intake/ai_lang_suggestion.json', {'cost_usd': 0.25, name: bad}
        yield '_intake/ai_lang_suggestion.json', {'cost_usd': 0.25, 'calls': [{'cost': bad}]}
    for bad in OBJECTS:
        yield 'run.json', {'usage': bad}
        yield 'run.json', paid(figure_passes=bad)
        yield 'run.json', paid(charge_not_known=bad)
        yield 'run.json', paid(passes=[{'usage': bad}])
        yield 'attempts.json', [{'usage': bad}]
        if bad != 'x':  # a check of another version is none of this one's
            yield '_handedit/ai_check.json', {'schema': bad, 'cost_usd': 1}
    for bad in LISTS:
        yield 'run.json', paid(passes=bad)
        yield 'run.json', paid(passes=[{'calls': bad}])
        yield 'run.json', paid(figure_passes={'stopped_in_flight': bad})
        yield 'attempts.json', bad
        yield 'page_reads_run.json', step(pages=bad)
        yield 'language_run.json', step(requests=bad)
        yield 'language_run.json', step(in_flight=bad)
    for bad in (3, True, [], ['x'], {}):  # what makes a run free is never guessed
        yield 'run.json', {'response_from': bad, 'usage': {'cost_usd': 0.25}}
        yield 'language_run.json', step(response_from=bad)
    for bad in (3, 'x', [], {}):
        yield 'run.json', {'response_from': 'elsewhere', 'own_reply': bad, 'usage': {'cost_usd': 0.25}}
    for bad in (3, [], {}):
        yield 'attempts.json', [{'cost_usd': 0.25, 'usage': {'reused': bad}}]


SOURCES = {
    'run.json': 'run',
    'attempts.json': 'earlier_attempts',
    'page_reads_run.json': 'page_reads',
    'language_run.json': 'language_run',
    '_handedit/ai_check.json': 'hand_edit',
    '_intake/ai_lang_suggestion.json': 'ocr_lang_ai',
}


def never_nothing(R, what):
    """Whatever asks is told that a part of the costs can't be read, and never crashes."""
    B = os.path.dirname(R)
    a = costs.actual(R)
    assert a.get('unreadable') is True and 0 <= a['usd'] < costs.MOST_COST, what
    assert costs.cost_words(a).endswith(costs.NOT_ALL_READ) and costs.after_line(R).endswith(costs.NOT_ALL_READ), what
    assert costs.unreadable(R) and costs.batch_unreadable(B), what
    assert requestbudget.not_known(R) >= 0 and requestbudget.batch_not_known(B) >= 0, what
    with pytest.raises(ValueError, match='The saved cost record of this PDF is damaged: '):
        costs.book_spent(R)
    spent, total = costs.batch_spent(B), costs.batch([], limit=1000, folder=B)
    assert spent['unreadable'] is True and spent['usd'] >= 0, what
    assert total['unreadable'] is True and total['fits']['batch'] is False and total['fit_n'] == 0, what
    assert costs.batch([R], limit=1000)['fits']['batch'] is False, what
    assert costs.batch_over_words(total) == damage.batch_costs(B).text, what
    assert damage.costs_reason(R) in damage.REASONS, what
    assert costs.shown_words(B, {}).endswith(costs.NOT_ALL_READ), what


def empty(R):
    for name in (*SOURCES, 'record.json'):
        if os.path.lexists(os.path.join(R, name)):
            os.remove(os.path.join(R, name))


@pytest.mark.parametrize('name', SOURCES)
def test_a_file_of_costs_that_cant_be_read_is_never_nothing(tmp_path, name):
    R = str(tmp_path / 'bb' / 'one')
    put(R, 'attempts.json' if name != 'attempts.json' else 'run.json', json.dumps([{'cost_usd': 0.5}]))
    if name == 'attempts.json':
        put(R, 'run.json', json.dumps({'usage': {'cost_usd': 0.5}}))
    for text in (*BROKEN, '{}' if name == 'attempts.json' else '[]'):
        put(R, name, text)
        never_nothing(R, text[:40])
        assert costs.actual(R)['usd'] == 0.5, text[:40]  # what can be read still counts
    os.remove(os.path.join(R, name))
    assert not costs.unreadable(R)
    os.makedirs(os.path.join(R, name))  # not a file at all
    never_nothing(R, 'a folder')


def test_a_wrong_value_is_never_nothing_and_never_lowers_a_total(tmp_path):
    R = str(tmp_path / 'bb' / 'one')
    for name, data in wrong_values():
        what = f'{name} {str(data)[:120]}'
        put(R, name, json.dumps(data))
        never_nothing(R, what)
        empty(R)
        if name == '_handedit/ai_check.json':
            record = {'hand_edit': {'ai_check': data}}
            if data['schema'] != CHECK['schema']:
                continue  # the record keeps the check without it
        else:
            record = {SOURCES[name]: data}
        put(R, 'record.json', json.dumps({'run': {}, **record}))
        never_nothing(R, 'the record: ' + what)
        empty(R)


def test_a_record_that_cant_be_read_is_never_nothing(tmp_path):
    R = str(tmp_path / 'bb' / 'one')
    put(R, 'run.json', json.dumps(paid()))
    for text in (*BROKEN, '[]', '{"run": 3}', '{"run": {}, "cost_total_usd": "1"}', '{"run": {}, "hand_edit": [1]}'):
        put(R, 'record.json', text)
        never_nothing(R, text[:40])
    empty(R)
    put(R, 'run.json', json.dumps(paid()))
    assert costs.actual(R, None) == costs.actual(R)  # the caller found no record, and there is none
    put(R, 'record.json', '{')
    assert costs.actual(R, None)['unreadable'] is True  # the caller couldn't read it


def test_what_is_whole_or_was_never_there_counts_as_before(tmp_path):
    """No file, no usage yet, saved replies from elsewhere, null amounts and older files are no damage."""
    R = str(tmp_path / 'bb' / 'one')
    os.makedirs(R)
    whole = [
        ({}, 0),
        ({'run.json': {}}, 0),
        ({'run.json': {'estimate': {'worst_case_total_usd': 0.6}, 'usage': None}}, 0),
        ({'run.json': {'usage': {'cost_usd': None}, 'charge_not_known': {'worst_usd': 0.5}}}, 0),
        ({'run.json': {'usage': {'cost_usd': 0}, 'passes': []}}, 0),
        ({'run.json': {'response_from': 'elsewhere', 'usage': {'cost_usd': 3}}}, 0),
        ({'run.json': {'response_from': 'R/response.json', 'own_reply': True, 'usage': {'cost_usd': 3}}}, 3),
        ({'run.json': {'usage': {'cost_usd': 1}, 'figure_passes': {'in_flight': '2', 'state': 'calling'}}}, 1),
        ({'attempts.json': []}, 0),
        ({'attempts.json': [{'cost_usd': None, 'worst_usd': 0.4}, {'cost_usd': 0.25, 'usage': None}]}, 0.25),
        ({'run.json': {'passes': [{'usage': {'cost_usd': 0, 'reused': 'stopped-1'}}], 'usage': {'cost_usd': 0}}}, 0),
        ({'page_reads_run.json': {'cost_usd': 0.1, 'pages': [{'page': 1, 'cost_usd': 0.1}]}}, 0.1),
        ({'language_run.json': {'response_from': 'x', 'own_reply': False, 'cost_usd': 2}}, 0),
        ({'_handedit/ai_check.json': {**CHECK, 'worst_usd': None}}, 0.25),
        ({'_intake/ai_lang_suggestion.json': {'cost_usd': 0.02, 'calls': [{'cost': 0.02}]}}, 0.02),
        ({'record.json': {'run': {'usage': None}, 'earlier_attempts': [], 'page_reads': None, 'hand_edit': None}}, 0),
        ({'record.json': {'run': {'usage': {'cost_usd': 1}}, 'cost_total_usd': 1.0}}, 1),
    ]
    for files, usd in whole:
        for name, data in files.items():
            put(R, name, json.dumps(data))
        a = costs.actual(R)
        assert a['usd'] == usd and 'unreadable' not in a and not costs.unreadable(R), files
        assert costs.NOT_ALL_READ not in costs.cost_words(a) + costs.after_line(R), files
        assert costs.book_spent(R) >= 0, files
        spent = costs.batch_spent(os.path.dirname(R))
        assert 'unreadable' not in spent and costs.batch([R], limit=1000)['fits']['batch'], files
        empty(R)


def test_the_record_stands_for_a_damaged_working_file(tmp_path):
    """A finished PDF's record has the same money, so a working file left beside it doesn't matter; without it, it does."""
    R = str(tmp_path / 'bb' / 'one')
    kept = {
        'run': {'usage': {'cost_usd': 1}},
        'earlier_attempts': [{'cost_usd': 0.5}],
        'language_run': {'cost_usd': 0.25},
    }
    put(R, 'record.json', json.dumps(kept))
    for name in ('run.json', 'attempts.json', 'language_run.json'):
        put(R, name, '{')
        assert costs.actual(R)['usd'] == 1.75 and not costs.unreadable(R), name
    assert costs.book_spent(R) == 1.75
    put(R, 'page_reads_run.json', '{')
    never_nothing(R, 'no page readings in the record')
    assert costs.actual(R)['usd'] == 1.75


def test_a_folder_that_cant_be_looked_into_is_never_nothing(tmp_path):
    if os.geteuid() == 0:
        pytest.skip('root may look into every folder')
    R = tmp_path / 'bb' / 'one'
    put(str(R), 'run.json', json.dumps(paid()))
    R.chmod(0)
    try:
        assert costs.unreadable(str(R)) and costs.batch_spent(str(R.parent))['unreadable'] is True
    finally:
        R.chmod(0o755)


# ------------------------------------------------------------------ a batch in the app
@pytest.fixture
def two_pdfs(setup, monkeypatch):
    """(settings, B, their names): the first PDF was paid for ($1.14), the second has a $0.60 estimate; the batch limit is $1."""
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    monkeypatch.setattr(SP, 'check_credit', lambda s: {'usd': 50.0})
    monkeypatch.setattr(SP, 'credit_read', lambda s: 50.0)
    refill(setup)
    s = settings(setup, trash_dir=str(setup / 'Trash'), limits={'per_batch_usd': 1.0})
    ready_batch(setup, s)
    B, names = BT.folder(s, 'bb'), [b['name'] for b in BT.books_of(s, 'bb')]
    run = json.load(open(os.path.join(B, names[0], 'run.json'), encoding='utf-8'))
    put(os.path.join(B, names[0]), 'run.json', json.dumps({**run, 'usage': {'cost_usd': 1.14}}))
    return s, B, names


def nothing_is_sent(s, B, names):
    """No start, new estimate or second try for any PDF of the batch, and the page says what to do."""
    made = len(jobs.all_jobs(s['jobs']))
    st = BT.state(s, 'bb')
    for act in (
        lambda: BT.spend(s, 'bb', {'fingerprint': st['fingerprint']}),
        lambda: BT.again(s, 'bb'),
        lambda: BT.estimate_jobs(s, 'bb', [b['name'] for b in st['books']]),
        *[
            lambda n=n: SP.retry_check(s, f'batches/bb/{n}', os.path.join(B, n), 0.1, 0.1)
            for n in names
            if os.path.isdir(os.path.join(B, n))
        ],
    ):
        with pytest.raises((ValueError, SP.Refused), match='saved cost records? of .* damaged: '):
            act()
    assert len(jobs.all_jobs(s['jobs'])) == made
    why = st['costs_refused']
    assert why['heading'] == damage.COSTS_HEADING and 'New run of this PDF' in why['todo']
    assert st['spend'] is None or st['spend']['why'] == f'{why["meaning"]} {why["todo"]}'
    page = BT.page(s, 'bb')
    assert json.dumps(why['meaning'])[1:-1] in page
    assert costs.NOT_ALL_READ in st['totals']['cost_words']
    return st


@pytest.mark.parametrize(
    'text', ['{', '3', '{"usage": [1]}', '{"usage": []}', '{"usage": {"cost_usd": -1}}', '{"usage": {"cost_usd": "1"}}']
)
def test_a_pdf_whose_cost_cant_be_read_holds_its_whole_batch(two_pdfs, text):
    s, B, names = two_pdfs
    with pytest.raises(SP.Refused, match='limit'):  # $1.14 of $1 is spent
        SP.retry_check(s, f'batches/bb/{names[1]}', os.path.join(B, names[1]), 0.1, 0.1)
    put(os.path.join(B, names[0]), 'run.json', text)
    nothing_is_sent(s, B, names)
    # its PDF may be moved: what it has cost is then unknown in the batch's list of the Trash, and in the log
    mid = TR.move_batch(s, 'bb', [names[0]])['id']
    row = json.load(open(os.path.join(B, 'trashed.json'), encoding='utf-8'))[0]
    assert row['name'] == names[0] and row['cost_unreadable'] is True
    assert [e.get('cost_unreadable') for e in TR._log(s) if e.get('what') == 'batch-pdf'] == [True]
    st = nothing_is_sent(s, B, names[1:])
    assert [b['name'] for b in st['books']] == names[1:] and st['trashed'] == {'n': 1, 'cost_usd': 0, 'unread': 1}
    TR.put_back(s, mid)
    nothing_is_sent(s, B, names)
    # and the whole batch
    mid = TR.move_batch(s, 'bb')['id']
    assert [e.get('cost_unreadable') for e in TR._log(s) if e.get('what') == 'batch'] == [True]
    TR.put_back(s, mid)
    nothing_is_sent(s, B, names)


def test_a_whole_batch_still_goes_to_the_trash_and_back_with_its_costs(two_pdfs):
    s, B, names = two_pdfs
    mid = TR.move_batch(s, 'bb', [names[0]])['id']
    row = json.load(open(os.path.join(B, 'trashed.json'), encoding='utf-8'))[0]
    assert row['cost_usd'] == 1.14 and 'cost_unreadable' not in row
    st = BT.state(s, 'bb')
    assert st['trashed'] == {'n': 1, 'cost_usd': 1.14} and st['spend']['code'] == 'limit'
    TR.put_back(s, mid)
    assert not os.path.exists(os.path.join(B, 'trashed.json')) and not costs.batch_unreadable(B)


def test_the_next_step_the_page_gives_works(two_pdfs):
    """ "New run of this PDF" for the damaged PDF and for the other one, in the batch and out of it."""
    s, B, names = two_pdfs
    put(os.path.join(B, names[0]), 'run.json', '{')
    mid = TR.move_batch(s, 'bb', [names[0]])['id']
    kept = os.path.join(
        B, 'trashed.json.unreadable-20261230-101010-1'
    )  # one kept from before: only a person can remove it
    put(B, os.path.basename(kept), '{')
    for run in (f'batches/bb/{names[1]}', f'batches/bb/{names[0]}'):
        if not os.path.isdir(os.path.join(s['runs'], run)):
            TR.put_back(s, mid)
        row = next(r for r in HM.index(s)['runs'] if r['run'] == run)
        assert HM.can_new_run(s, row, set())
        job = NR.start_estimate(s, [], None, 'Once more', from_run=run)
        R = os.path.join(s['runs'], job['run'])
        assert job['kind'] == 'estimate' and not job['run'].startswith('batches/') and not costs.unreadable(R)
        assert costs.book_spent(R) == 0
        jobs.update(s['jobs'], job['id'], status='done')
    assert os.path.exists(kept) and costs.batch_unreadable(B)


def test_a_single_run_whose_cost_cant_be_read_sends_nothing(two_pdfs, monkeypatch):
    s, B, names = two_pdfs
    R = os.path.join(B, names[1])
    put(R, 'attempts.json', '{')
    e = costs.estimate(R, limits=costs.limits_of(s), credit_read=50.0)
    assert e['blocked'] == {'code': 'costs', 'words': damage.pdf_costs(R).text} and e['fits']['per_book'] is False
    made = len(jobs.all_jobs(s['jobs']))
    for kind in ('estimate', 'batch-estimate', 'spend', 'ai-retry', 'ai-estimate', 'ai-retry-estimate', 'ocr-lang'):
        with pytest.raises(ValueError, match='saved cost record of .* is damaged: it is incomplete'):
            jobs.create(s['jobs'], kind, f'batches/bb/{names[1]}', ['true'], {}, R=R, paid=kind in jobs.PAID_KINDS)
    for kind in ('spend', 'ai-retry', 'ocr-lang'):  # nor for the other PDF of its batch, whose own costs are whole
        with pytest.raises(ValueError, match="the batch limit can't be checked"):
            other = os.path.join(B, names[0])
            jobs.create(s['jobs'], kind, f'batches/bb/{names[0]}', ['true'], {}, R=other, paid=True)
    assert len(jobs.all_jobs(s['jobs'])) == made
    jobs.create(s['jobs'], 'review', f'batches/bb/{names[1]}', ['true'], {}, R=R)  # its review costs nothing


# ------------------------------------------------------------------ what a person reads
def plain(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html))


def card_words(st):
    """The card about a batch's costs as its page shows it, without its button."""
    why = st['costs_refused']
    return f'{why["heading"]} {why["meaning"]} Next Steps {why["todo"]}'


def test_the_batch_page_says_that_a_part_cant_be_read(two_pdfs, tmp_path):
    """One $1 PDF in the Trash and one whose cost can't be read, with an estimate missing: both are counted and the total is only a part."""
    s, B, names = two_pdfs
    put(os.path.join(B, names[0]), 'run.json', '{"estimate": {}}')
    put(B, 'trashed.json', json.dumps([{'name': 'gone', 'cost_usd': 1}, {'name': 'lost', 'cost_usd': None}]))
    st = BT.state(s, 'bb')
    assert st['phase'] == 'missing' and st['trashed'] == {'n': 2, 'cost_usd': 1, 'unread': 1}
    top = dict(facts(tmp_path, **st))
    assert top['Already Spent in This Batch'] == f'$1.00, {costs.NOT_ALL_READ}'
    said = plain(body(tmp_path, st))
    trashed = '2 PDFs moved to the Trash (AI cost $1.00, counted in the cost above; the cost record of 1 is damaged)'
    assert trashed in said and card_words(st) in said and 'Get new estimates' not in said
    put(B, 'trashed.json', '{')
    st = BT.state(s, 'bb')
    said = plain(body(tmp_path, st))
    assert st['trashed'] == {'n': 0, 'cost_usd': 0, 'unread': None}
    assert "The saved cost record of this batch's PDFs in the Trash is damaged." in said
    assert dict(facts(tmp_path, **st))['Already Spent in This Batch'] == f'$0.00, {costs.NOT_ALL_READ}'


def test_every_phase_of_the_batch_page_gives_the_next_step(two_pdfs, tmp_path):
    s, B, names = two_pdfs
    put(os.path.join(B, names[0]), 'attempts.json', '{')
    st = BT.state(s, 'bb')
    for phase in ('language', 'estimating', 'missing', 'needs-spend', 'ready', 'stopped', 'review'):
        said = plain(body(tmp_path, {**st, 'phase': phase, 'spend': st['spend'] if phase == 'ready' else None}))
        assert said.count(card_words(st)) == 1, phase
        assert "Each PDF's page says more." not in said, phase
        assert dict(facts(tmp_path, **{**st, 'phase': phase})) and 'Get new estimates' not in said, phase
    said = plain(body(tmp_path, {**st, 'phase': 'finished', 'spend': None}))
    assert st['costs_refused']['meaning'] not in said and damage.COSTS_HEADING not in said  # nothing is left to send
    assert costs.NOT_ALL_READ in dict(facts(tmp_path, **{**st, 'phase': 'finished'}))['Total Cost']


def test_the_run_page_says_so_too(two_pdfs):
    s, B, names = two_pdfs
    R, run = os.path.join(B, names[0]), f'batches/bb/{names[0]}'
    put(R, 'attempts.json', '[{"cost_usd": -1}]')
    assert any(x.startswith('AI Cost: $1.14') and x.endswith(costs.NOT_ALL_READ) for x in RN.details(s, run, R))
    put(R, 'run.json', '{"usage": {"cost_usd": "1"}}')  # none of it can be read: never "not recorded"
    said = next(x for x in RN.details(s, run, R) if x.startswith('AI Cost'))
    assert said == f'AI Cost: $0.00, {costs.NOT_ALL_READ}'


def test_the_run_page_offers_no_step_that_would_be_refused(two_pdfs, tmp_path):
    """panel.js's own drawing: the reason once, and no button but "Dismiss", in every phase before the PDF is sent."""
    import test_dates

    s, B, names = two_pdfs
    R = os.path.join(s['runs'], 'Alone', 'one')
    put(R, 'run.json', '{"estimate": {}, "usage": {"cost_usd": "1"}}')
    jobs.create(s['jobs'], 'review', 'Alone/one', ['true'], {}, R=R)
    st = RN.pending_state(s, 'Alone/one', R)
    why = damage.pdf_costs(R)
    assert st['costs_refused'] == {**why.card(), 'finish': False}
    put(R, 'run.json', '{"estimate": {}}')
    assert RN.pending_state(s, 'Alone/one', R)['costs_refused'] is None
    js = open(os.path.join(HERE, 'webapp', 'panel.js'), encoding='utf-8').read()
    cut = js[js.index('const NEXT = {') : js.index('// "Language of the Scanned Pages" (D4)')]
    phases = ('needs-spend', 'language', 'stopped', 'saved-reply', 'estimate', 'new')
    drawn = [{**st, 'phase': phase, 'failure': None, 'batch': None} for phase in phases]
    code = (
        "const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;');\n"
        + cut
        + f'\n(typeof print === "function" ? print : console.log)(JSON.stringify({json.dumps(drawn)}.map(pendingBlock)));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    for phase, html in zip(phases, json.loads(out.stdout)):
        assert html.count(why.meaning) == html.count(why.steps) == html.count('<h4>Next Steps</h4>') == 1, phase
        assert re.findall('data-act="(.*?)"', html) == (['dismiss'] if phase == 'needs-spend' else []), phase


def test_the_dashboard_says_which_pdf(two_pdfs, tmp_path):
    s, B, names = two_pdfs
    put(os.path.join(B, names[0]), 'attempts.json', '{')
    rows = BT.state(s, 'bb', with_dashboard=True)['dashboard']
    assert {r['name']: r['cost_unread'] for r in rows} == {names[0]: True, names[1]: False}
    result = {'needs': 0, 'ai': 0, 'safety': 'ok', 'vb': 0, 'va': 0, 'new': 0, 'pages': 1, 'reviewed': True}
    for cost, unread, cell in ((1.14, True, 'at least $1.14'), (0, True, costs.COST_NOT_KNOWN), (1.14, False, '$1.14')):
        row = {**rows[0], 'result': {**result, 'cost': cost}, 'cost_unread': unread}
        assert f'<td>{cell}</td>' in dash(tmp_path, {'phase': 'finished', 'dashboard': [row]}).replace('&#39;', "'")


def dash(tmp_path, st):
    """batch.js's dash() for one state: the dashboard's HTML."""
    import test_dates

    js = open(os.path.join(HERE, 'webapp', 'batch.js'), encoding='utf-8').read()
    code = (
        "const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;'), usd = v => '$' + Number(v).toFixed(2), LABEL = 'bb';\n"
        "const document = { querySelectorAll: () => [] }, rowMenu = () => '';\n"
        + js[js.index('const money = ') : js.index('// T2 (Patrick, 2026-11-07)')]
        + f'\n(typeof print === "function" ? print : console.log)(dash({json.dumps(st)}));'
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


# ------------------------------------------------------------------ the terminal
def script(name, *args, **env):
    path = os.path.dirname(sys.executable) + os.pathsep + os.environ.get('PATH', '')
    return subprocess.run(
        ['bash', name, *args],
        cwd=HERE,
        env={**os.environ, 'PATH': path, 'AUTO': '1', 'VERAPDF': 'off', 'INTAKE': 'off', **env},
        capture_output=True,
        text=True,
        timeout=120,
    )


def all_of(folder):
    return {
        os.path.join(at, name): open(os.path.join(at, name), 'rb').read()
        for at, _, names in os.walk(folder)
        for name in names
    }


@pytest.mark.parametrize('env', [{}, {'ESTIMATE': '1'}, {'DECIDE': 'none'}, {'AI_RETRY': '1'}])
def test_the_script_never_writes_over_costs_it_cant_read(tmp_path, env):
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    R = tmp_path / 'runs' / 'a' / 'one'
    put(str(R), 'run.json', '{')
    if 'AI_RETRY' in env:
        put(str(R), 'workorder.ai.json', '{}')
    before = all_of(R)
    out = script('run_api.sh', str(pdf), 'a', 'one', RUNS_DIR=str(tmp_path / 'runs'), **env)
    said = out.stdout + out.stderr
    assert out.returncode != 0 and 'The saved cost record of this PDF is damaged: it is incomplete.' in said, said
    assert 'Traceback' not in out.stdout + out.stderr and all_of(R) == before


def test_a_batch_from_the_terminal_stops_before_its_estimates(tmp_path):
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    B = tmp_path / 'runs' / 'batches' / 'bx'
    put(str(B / 'done'), 'run.json', '{"usage": {"cost_usd": -1}}')
    (tmp_path / 'books.txt').write_text(f'one {pdf}\n')
    out = script('batch_api.sh', 'bx', str(tmp_path / 'books.txt'), RUNS_DIR=str(tmp_path / 'runs'))
    said = out.stdout + out.stderr
    why = damage.batch_costs(str(B), terminal=True).text
    assert out.returncode != 0 and why in said and 'Traceback' not in said, said
    assert not (B / 'one').exists()


def test_the_summary_says_that_a_part_cant_be_read(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    put(str(B / 'one'), 'run.json', '{"usage": [1], "model": "anthropic/x"}')
    put(str(B / 'two'), 'run.json', '{"usage": {"cost_usd": 0.5}, "model": "anthropic/x"}')
    put(str(B), 'trashed.json', json.dumps([{'name': 'gone', 'cost_usd': 1}, {'name': 'lost', 'cost_usd': None}]))
    out = script('batch_api.sh', 'bx', RUNS_DIR=str(tmp_path / 'runs'), SUMMARY_ONLY='1')
    assert out.returncode == 0, out.stdout + out.stderr
    text = (B / 'summary.md').read_text()
    assert '| two |' in text and '$0.500' in text and '| one |' in text
    assert f'AI cost $0.500, {costs.NOT_ALL_READ}' in text
    part = 'AI cost $1.000; the cost record of 1 is damaged'
    assert f'2 PDFs moved to the Trash ({part}), not counted above' in text
    assert damage.batch_costs(str(B), terminal=True).meaning in text
    put(str(B), '.shown.json', json.dumps({'ceiling_usd': 2, 'spent_usd': 0}))
    assert script('batch_api.sh', 'bx', RUNS_DIR=str(tmp_path / 'runs'), SUMMARY_ONLY='1').returncode == 0
    text = (B / 'summary.md').read_text()
    assert re.search(r'Total Cost: \$1\.50.*' + re.escape(costs.NOT_ALL_READ), text)
    assert f'({part}), counted above' in text
    put(str(B), 'trashed.json', json.dumps([{'name': 'gone', 'cost_usd': 1}]))
    assert costs.trash_line(str(B), True) == '1 PDF moved to the Trash (AI cost $1.000), counted above'  # as before
    put(str(B), 'trashed.json', '[]')
    assert costs.trash_line(str(B), True) == ''
    put(str(B), 'trashed.json', json.dumps([{'name': 'lost', 'cost_usd': None}]))
    assert costs.trash_line(str(B), True) == f'1 PDF moved to the Trash (AI cost {costs.COST_NOT_KNOWN})'
    put(str(B), 'trashed.json', '{')
    assert costs.trash_line(str(B), True) == costs.TRASH_NOT_KNOWN


@pytest.mark.parametrize('run', [3, 'x', [1], True])
def test_the_summary_takes_a_finished_pdf_whose_run_cant_be_read(tmp_path, run):
    """A record.json that is whole but for the part about its AI request: its row says so, and the other PDFs keep theirs."""
    B = tmp_path / 'runs' / 'batches' / 'bx'
    B.mkdir(parents=True)
    report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}, 'model': 'anthropic/x'})
    for name in ('one', 'two'):
        shutil.copytree(tmp_path / 'run', B / name)
    rec = json.loads((B / 'one' / 'record.json').read_text())
    put(str(B / 'one'), 'record.json', json.dumps({**rec, 'run': run}))
    out = script('batch_api.sh', 'bx', RUNS_DIR=str(tmp_path / 'runs'), SUMMARY_ONLY='1')
    assert out.returncode == 0, out.stdout + out.stderr
    text = (B / 'summary.md').read_text()
    rows = {line.split('|')[1].strip(): line for line in text.splitlines() if line.startswith('| ')}
    assert '| done |' in rows['one'] and '| done |' in rows['two'] and '$0.500' in rows['two']
    assert 'at least $' in rows['one'] or costs.COST_NOT_KNOWN in rows['one']
    assert costs.NOT_ALL_READ in text


def test_the_batch_dashboard_says_that_a_part_cant_be_read(tmp_path):
    import report_html

    B = tmp_path / 'bx'
    B.mkdir()
    report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}, 'model': 'anthropic/x'})
    for name in ('whole', 'part', 'none'):
        shutil.copytree(tmp_path / 'run', B / name)
    rec = json.loads((B / 'part' / 'record.json').read_text())
    put(str(B / 'part'), 'attempts.json.unreadable-20261230-100000-000000', '{')
    bad = {'cost_total_usd': -1, 'ai_call': {**rec['ai_call'], 'cost_usd': -1}}
    put(str(B / 'none'), 'record.json', json.dumps({**rec, **bad}))
    page = open(report_html.summary_html(str(B)), encoding='utf-8').read()
    cells = {n: re.search(rf'href="{n}/review.html".*', page)[0] for n in ('whole', 'part', 'none')}
    assert '$0.500<br><span class="note">$0.250 per page</span>' in cells['whole']
    assert f'$0.500<br><span class="note">{costs.NOT_ALL_READ}</span>' in cells['part']
    assert f'>{costs.COST_NOT_KNOWN}</td>' in cells['none'] and '$' not in cells['none']
    assert 'The app can&#x27;t tell what caused this.' in page or "The app can't tell what caused this." in page


@pytest.mark.parametrize('value', AMOUNTS)
def test_the_reports_never_show_an_amount_that_cant_be_read(value):
    """summary.html, review.html and review.md take the AI request's cost from origin.summary(): "not recorded", never an amount or $0."""
    from lib import origin

    pages = {'document': {'pages': 4}}
    call = {'cost_usd': 0.5, 'cost_per_page_usd': 0.125, 'model': 'anthropic/x'}
    for rec in (
        {**pages, 'ai_call': {**call, 'cost_usd': value}},
        {**pages, 'run': {'response_from': 'x', 'original_call': {**call, 'cost_usd': value}}},
        {**pages, 'run': {'model': 'anthropic/x', 'usage': {'cost_usd': value}}},
    ):
        ai = origin.summary(rec)
        assert ai['cost_usd'] is None and ai['cost_per_page_usd'] is None and ai['model'] == 'anthropic/x'
        assert 'not recorded' in origin.words(ai)[0]
    ai = origin.summary({**pages, 'ai_call': {**call, 'cost_per_page_usd': value}})
    assert ai['cost_usd'] == 0.5 and ai['cost_per_page_usd'] is None and '$0.500' in origin.words(ai)[0]
    for whole in (call, {**call, 'cost_usd': None, 'cost_per_page_usd': None}, {'cost_usd': 0, 'model': None}):
        assert origin.summary({**pages, 'ai_call': whole}) is whole


def test_the_summary_takes_a_cost_per_page_that_cant_be_read(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'bx'
    B.mkdir(parents=True)
    report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}, 'model': 'anthropic/x'})
    rec = json.loads((tmp_path / 'run' / 'record.json').read_text())
    for name, value in (('one', 'x'), ('two', [1]), ('three', True), ('four', 0.25)):
        shutil.copytree(tmp_path / 'run', B / name)
        ai = {**rec['ai_call'], 'cost_per_page_usd': value}
        put(str(B / name), 'record.json', json.dumps({**rec, 'ai_call': ai}))
    out = script('batch_api.sh', 'bx', RUNS_DIR=str(tmp_path / 'runs'), SUMMARY_ONLY='1')
    assert out.returncode == 0, out.stdout + out.stderr
    text = (B / 'summary.md').read_text()
    rows = {line.split('|')[1].strip(): line for line in text.splitlines() if line.startswith('| ')}
    assert all('| $0.500 | not recorded |' in rows[name] for name in ('one', 'two', 'three'))
    assert '| $0.500 | $0.250 |' in rows['four']


def test_a_held_review_offers_no_second_try_that_would_be_refused(setup):  # noqa: F811
    s = settings(setup)
    R, _ = held_run(setup)
    run = os.path.relpath(R, s['runs'])
    before = RN.held_view(s, run, str(R))
    assert before['retry'] and before['why'] is None and before['estimate'] is True
    put(str(R), 'attempts.json', '{')
    after = RN.held_view(s, run, str(R))
    assert after['retry'] is None and after['why'].startswith(damage.pdf_costs(str(R)).meaning)
    assert after['why'].endswith('select "Review without the missing suggestions".') and after['estimate'] is False
    assert after['without']  # the review can still start without the missing suggestions


@pytest.mark.parametrize('damaged', [True, False])
def test_a_retry_stopped_by_the_damage_advises_only_what_works(setup, damaged):  # noqa: F811
    """While the damage lasts, "Get a new estimate" isn't there, so the stopped step doesn't send anyone to it."""
    s = settings(setup)
    R, _ = held_run(setup)
    run = os.path.relpath(R, s['runs'])
    kept_job(s, 1, run, kind='ai-retry', status='failed', exit=1)
    put(str(R), 'attempts.json', '{')
    log = jobs.log_path(s['jobs'], jobs.all_jobs(s['jobs'])[-1]['id'])
    put(os.path.dirname(log), os.path.basename(log), f'could not start: {damage.pdf_costs(str(R)).text}\n')
    if not damaged:
        os.remove(R / 'attempts.json')
    view = RN.held_view(s, run, str(R))
    assert view['failure']['code'] == 'P5r' and "couldn't be checked" in view['failure']['meaning']
    assert view['estimate'] is not damaged and bool(view['why']) is damaged
    assert view['failure']['todo'] == ('' if damaged else F.RETRY_TODO)


def test_the_reports_clean_up_leaves_the_kept_files(tmp_path):
    """report.py removes the working files when the record is written: not the ones that couldn't be read, and the cost still says so."""
    from lib import costread

    report(tmp_path, [], {}, run={'usage': {'cost_usd': 0.5}})
    R = tmp_path / 'run'
    (R / 'record.json').unlink()
    for name in ('attempts.json', 'language_run.json'):
        put(str(R), name, '{')
    kept = costread.keep_all(str(R), run_too=True)
    assert len(kept) == 2
    done = subprocess.run(
        [sys.executable, 'report.py', R, tmp_path / 'audit'], cwd=HERE, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    assert not (R / 'run.json').exists() and all((R / name).read_text() == '{' for name in kept)
    never_nothing(str(R), 'after the report')


def test_a_finished_review_keeps_what_cant_be_read(tmp_path):
    """Applying a review costs nothing and goes on. The record would have nothing about a file it can't read, so that file is kept."""
    from lib import costread

    R = str(tmp_path / 'bb' / 'one')
    for name in ('attempts.json', 'page_reads_run.json', 'language_run.json'):
        put(R, name, '{')
    put(R, 'run.json', json.dumps(paid()))
    costread.keep_all(R, run_too=True)
    left = sorted(os.listdir(R))
    assert [x.split('.unreadable-')[0] for x in left] == sorted(
        ['attempts.json', 'page_reads_run.json', 'language_run.json', 'run.json']
    )
    assert 'run.json' in left and costs.unreadable(R)
    os.remove(os.path.join(R, 'run.json'))
    put(R, 'record.json', json.dumps({'run': paid(), 'earlier_attempts': []}))
    never_nothing(R, 'after the review')
    for name in left[:-1]:
        os.remove(os.path.join(R, name))
    put(
        R, 'language_run.json', json.dumps(step(cost_usd=-1, model='x'))
    )  # it has more than its cost, which the report shows
    costread.keep_all(R, run_too=True)
    assert json.load(open(os.path.join(R, 'language_run.json'), encoding='utf-8')) == step(cost_usd=None, model='x')


# ------------------------------------------------------------------ damaged while a job waits in the queue
def waiting_job(s, run, kind, **env):
    """A queued job as the app would have made it: paid, or the free finish from the saved reply."""
    free = kind == 'rerun'
    env = {'SAVED_REPLY_ONLY': '1'} if free else {'AUTO': '1', **env}
    return kept_job(
        s,
        1,
        run,
        kind=kind,
        paid=not free,
        env=env,
        env_set=env,
        fingerprint='f',
        shown={'max_usd': 0.1},
        dir=os.path.join(s['runs'], *run.split('/')),
    )


@pytest.mark.parametrize('kind', ['spend', 'ai-retry', 'batch', 'rerun'])
@pytest.mark.parametrize('damaged', [None, 'its own', "another PDF's", "the Trash's"])
def test_a_job_that_waited_starts_only_while_the_costs_can_be_read(two_pdfs, monkeypatch, kind, damaged):
    s, B, (one, two) = two_pdfs
    s['limits']['per_batch_usd'] = 2.0  # room for it beside what was spent
    jid = waiting_job(s, 'batches/bb' if kind == 'batch' else f'batches/bb/{two}', kind)
    if damaged:
        where, name = {
            'its own': (two, 'attempts.json'),
            "another PDF's": (one, 'run.json'),
            "the Trash's": ('.', 'trashed.json'),
        }[damaged]
        put(os.path.join(B, where), name, '{')
    started = queue(s, monkeypatch)
    jobs.tick(s['jobs'], s)
    job = jobs.load(s['jobs'], jid)
    if damaged and kind != 'rerun':
        assert started == [] and job['status'] == 'failed' and job['exit'] == 127
        assert re.search('could not start: .*damaged.*', jobs.read_log(s['jobs'], jid)[0])
        kept_job(s, 2, 'Other/t1')
        jobs.tick(s['jobs'], s)
        assert started == ['Other/t1']  # the queue goes on
    else:
        assert started == [job['run']] and job['status'] == 'running'


def test_a_single_pdf_is_checked_again_at_its_start_too(setup, monkeypatch):  # noqa: F811
    s = settings(setup)
    R = str(setup / 'runs' / 'Atlas' / 't1')
    put(R, 'run.json', '{"usage": {"cost_usd": 0.1}}')
    jid = waiting_job(s, 'Atlas/t1', 'ai-retry')
    put(R, 'attempts.json', '[{"cost_usd": "1"}]')
    started = queue(s, monkeypatch)
    jobs.tick(s['jobs'], s)
    assert started == [] and jobs.load(s['jobs'], jid)['status'] == 'failed'
