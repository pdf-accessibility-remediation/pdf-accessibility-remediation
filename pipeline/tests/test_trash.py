"""test_trash.py: "Move to Trash" (#45 D8, webapp/trash.py): a run, a batch whole or in part, a PDF added through "Add a
PDF". Everything goes to a Trash folder of the test's own (trash_dir), by rename, logged; a refused move moves nothing;
a partial batch move rewrites the batch's book list and keeps the spend shown; a run whose original PDF was moved says
so and refuses "Review again" in plain words. No book, no model.

    python -m pytest tests/test_trash.py -q
"""

import io, os, re, sys, json, errno, shutil
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
from lib import requestbudget  # noqa: E402
from webapp import trash as TR, jobs, books as BK, batches as BT, names as NM, runs as RN  # noqa: E402
from test_webapp import setup, settings, get, app  # noqa: E402,F401
from test_webapp_home import pdf_bytes  # noqa: E402


def S(t):
    return settings(t, trash_dir=str(t / 'Trash'))


def finished_run(t, name='bk', label='r1', sha='a' * 64, cost=0.25, shipped=False):
    R = t / 'runs' / name / label
    R.mkdir(parents=True)
    (R / 'record.json').write_text(
        json.dumps(
            {
                'document': {'file': f'{name}.pdf', 'sha256': sha},
                'run': {'started': '2026-11-01T10:00:00', 'usage': {'cost_usd': cost}},
                'cost_total_usd': cost,
            }
        )
    )
    (R / 'bk_remediated.pdf').write_bytes(b'%PDF-1.7 result')
    if shipped:
        (R / 'release').mkdir()
        (R / 'release' / 'shipped.json').write_text(json.dumps([{'n': 1, 'shipped': '2026-11-02T10:00:00'}]))
    return R


def test_a_run_goes_to_the_trash_and_is_logged(setup):
    s = S(setup)
    R = finished_run(setup)
    NM.set_run_name(s, 'bk/r1', 'Spring pass')
    p = TR.plan_run(s, 'bk/r1')
    assert p['name'] == 'Spring pass' and p['words'] == ['The remediated PDF goes with it.'] and not p['refused']
    TR.move_run(s, 'bk/r1')
    assert not R.exists() and (setup / 'Trash' / 'bk - r1' / 'bk_remediated.pdf').read_bytes() == b'%PDF-1.7 result'
    log = json.load(open(os.path.join(s['jobs'], 'trash-log.json')))
    assert log[-1]['what'] == 'run' and log[-1]['name'] == 'Spring pass' and log[-1]['to'].endswith('bk - r1')
    assert NM.run_name(s, 'bk/r1') is None  # the plain name moved into the log
    R2 = finished_run(setup)
    TR.move_run(s, 'bk/r1')
    assert not R2.exists() and (setup / 'Trash' / 'bk - r1 2').is_dir()  # a name taken in the Trash: "… 2"


def test_the_question_names_only_what_the_run_has(setup):
    """Blind QA #25: a run that never started was said to have a remediated PDF, a report and a review."""
    s = S(setup)
    words = lambda run: TR.plan_run(s, run)['words']
    E = setup / 'runs' / 'bk' / 'new'
    (E / '_intake').mkdir(parents=True)
    (E / '_intake' / 'intake.json').write_text('{}')
    assert words('bk/new') == [TR.CONFIRM_NONE]
    R = finished_run(setup)
    (R / 'review.html').write_text('x')
    assert words('bk/r1') == ['The remediated PDF and its report go with it.']
    (R / 'review.json').write_text('{}')
    assert words('bk/r1') == ['The remediated PDF, its report and its review go with it.']
    W = finished_run(setup, name='bk', label='w')
    (W / 'record.json').unlink()
    (W / 'bk_remediated.pdf').unlink()
    (W / 'review_decisions.json').write_text('{}')
    (W / 'workorder.ai.json').write_text('{}')
    assert words('bk/w') == ['The review goes with it.']
    assert TR.batch_words([str(R), str(R)], False) == "Each one's remediated PDF, report and review go with it."
    assert (
        TR.batch_words([str(R), str(E)], True)
        == "Each one's remediated PDF, report and review go with it, if it has them. The batch's dashboard goes too."
    )
    assert (
        TR.batch_words([str(E), str(E)], False) == 'They have no remediated PDF, report or review yet.'
        and TR.batch_words([str(E)], False) == TR.CONFIRM_NONE
    )


def test_a_shipped_run_is_warned_about(setup):
    s = S(setup)
    finished_run(setup, shipped=True)
    assert TR.plan_run(s, 'bk/r1')['words'] == ['The remediated PDF goes with it.', TR.CONFIRM_SHIPPED]


@pytest.mark.parametrize('state', ['queued', 'running', 'needs-spend', 'finish-gap'])
def test_a_refused_move_moves_nothing(setup, state):
    s = S(setup)
    R = finished_run(setup)
    if state == 'finish-gap':
        (R / 'record.json').unlink()
        (R / 'workorder.ai.json').write_text('{}')
        (R / 'review.json').write_text('{}')
    else:
        j = jobs.create(s['jobs'], 'apply', 'bk/r1', ['true'], {}, R=str(R))
        jobs.update(s['jobs'], j['id'], status=state)
    before = sorted(os.listdir(R))
    with pytest.raises(TR.Refused):
        TR.move_run(s, 'bk/r1')
    assert (
        sorted(os.listdir(R)) == before
        and not (setup / 'Trash').exists()
        and not os.path.exists(os.path.join(s['jobs'], 'trash-log.json'))
    )


def test_another_disk_is_refused(setup, monkeypatch):
    s = S(setup)
    R = finished_run(setup)

    def exdev(a, b):
        raise OSError(errno.EXDEV, 'cross-device')

    monkeypatch.setattr(TR.os, 'rename', exdev)
    with pytest.raises(TR.Refused, match='another disk'):
        TR.move_run(s, 'bk/r1')
    assert R.exists()


def batch(setup, s):
    for n in ('a', 'b', 'c'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    js = BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Spring')
    for j in js:
        jobs.update(s['jobs'], j['id'], status='done')
    B = setup / 'runs' / 'batches' / 'Spring'
    for n, c in (('a', 0.10), ('b', 0.20)):
        (B / n / 'record.json').write_text(
            json.dumps({'document': {'file': f'{n}.pdf'}, 'run': {'usage': {'cost_usd': c}}, 'cost_total_usd': c})
        )
    (B / 'b.log').write_text('log')
    (B / 'summary.md').write_text('# Batch Spring')
    return B


def test_a_pdf_in_the_trash_keeps_its_charge_that_is_not_known(setup):
    """The batch limit counts it until the PDF is put back, and then once."""
    s = S(setup)
    B = batch(setup, s)
    record = json.loads((B / 'b' / 'record.json').read_text())
    (B / 'b' / 'record.json').write_text(json.dumps({**record, 'earlier_attempts': [{'worst_usd': 0.4}]}))
    assert requestbudget.batch_not_known(str(B)) == 0.4
    TR.move_batch(s, 'Spring', ['a', 'b'])
    a, b = json.load(open(B / 'trashed.json'))
    assert 'not_known_usd' not in a and b['not_known_usd'] == 0.4
    assert requestbudget.batch_not_known(str(B)) == 0.4
    os.rename(setup / 'Trash' / 'batch - Spring - b', B / 'b')
    assert requestbudget.batch_not_known(str(B)) == 0.4


def test_part_of_a_batch_goes_and_its_spend_stays_shown(setup):
    s = S(setup)
    B = batch(setup, s)
    p = TR.plan_batch(s, 'Spring', ['b'])
    assert not p['whole'] and [x['name'] for x in p['pdfs']] == ['b'] and not p['refused']
    TR.move_batch(s, 'Spring', ['b'])
    assert (
        not (B / 'b').exists()
        and (setup / 'Trash' / 'batch - Spring - b' / '_batch-files' / 'b.log').read_text() == 'log'
    )
    assert [l.split(' ', 1)[0] for l in open(BT.list_path(s, 'Spring')) if not l.startswith('#')] == [
        'a',
        'c',
    ]  # never sent again
    assert [b['name'] for b in json.load(open(BT.meta_path(s, 'Spring')))['books']] == ['a', 'c']
    assert json.load(open(B / 'trashed.json'))[0]['cost_usd'] == 0.2
    st = BT.state(s, 'Spring')
    assert [b['name'] for b in st['books']] == ['a', 'c'] and st['trashed'] == {'n': 1, 'cost_usd': 0.2}
    assert any(
        j['kind'] == 'summary' and j['argv'] == ['bash', 'batch_api.sh', 'Spring'] for j in jobs.all_jobs(s['jobs'])
    )  # summary.md again
    assert TR.plan_batch(s, 'Spring', ['a'])['refused'].startswith(
        'It is waiting to start'
    )  # its summary job still queued
    for j in jobs.all_jobs(s['jobs']):
        if j['kind'] == 'summary':
            jobs.update(s['jobs'], j['id'], status='done')  # as the dispatcher would run it
    p = TR.plan_batch(s, 'Spring', ['a', 'c'])
    assert p['whole']  # every PDF left: the batch itself goes
    TR.move_batch(s, 'Spring', ['a', 'c'])
    assert not B.exists() and (setup / 'Trash' / 'batch - Spring' / 'trashed.json').exists()


def test_a_batch_that_runs_is_refused(setup):
    s = S(setup)
    B = batch(setup, s)
    j = jobs.create(s['jobs'], 'batch', 'batches/Spring', ['true'], {}, R=str(B), paid=True, fingerprint='f')
    jobs.update(s['jobs'], j['id'], status='running')
    with pytest.raises(TR.Refused, match='processed right now'):
        TR.move_batch(s, 'Spring', ['a'])
    assert (B / 'a').exists()


def test_a_pdf_used_by_runs_goes_and_the_run_says_so(setup):
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    R = finished_run(setup, sha=key)  # a tagged run: no intake copy, so it needs the original
    p = TR.plan_pdf(s, key)
    assert [r['name'] for r in p['runs']] == ['r1'] and p['words'] == [TR.CONFIRM_USED] and not p['refused']
    assert p['runs'][0]['effect'] == TR.NEEDS_BACK  # no copy of its own: it needs the original
    TR.move_pdf(s, key)
    assert (
        not (setup / 'uploads' / 'bk.pdf').exists()
        and (setup / 'Trash' / 'bk.pdf').exists()
        and BK.by_key(s, key) is None
    )
    assert TR.moved_pdf(s, key)['runs'] == ['r1']
    st = RN.state(s, 'bk/r1', str(R))
    assert st['pdf_moved']['text'] == (
        'The original PDF was moved to the Trash. "Review again" requires it: to continue, '
        'recover it from Trash in My Workspace on the home page, or upload the same PDF again with "Choose PDFs".'
    )  # #96
    assert st['pdf_moved']['needed'] is True  # #203: the panel hides "Review again", which is refused
    with pytest.raises(ValueError, match='recover it from Trash in My Workspace'):
        RN.start_review(s, 'bk/r1', str(R), 8123)
    shutil.copyfile(
        setup / 'Trash' / 'bk.pdf', setup / 'uploads' / 'bk-again.pdf'
    )  # uploaded again, under another name
    assert 'pdf_moved' not in RN.state(s, 'bk/r1', str(R))  # found again by its content


def test_a_pdf_whose_run_is_busy_is_refused(setup):
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    R = finished_run(setup, sha=key)
    j = jobs.create(s['jobs'], 'estimate', 'bk/r1', ['true'], {}, R=str(R))
    jobs.update(s['jobs'], j['id'], status='running')
    with pytest.raises(TR.Refused, match='processed right now'):
        TR.move_pdf(s, key)
    assert (setup / 'uploads' / 'bk.pdf').exists()


def test_the_routes(app):
    from test_webapp_panel import post

    t = app['t']
    c = json.loads((t / 'app.json').read_text())
    c['trash_dir'] = str(t / 'Trash')
    (t / 'app.json').write_text(json.dumps(c))
    st, b = post(app['port'], '/api/trash/plan', {'what': 'run', 'run': 'old/r0'})
    assert st == 200 and b['what'] == 'run' and b['words'] == [TR.CONFIRM_NONE]
    for bad in ('../x', '.app/jobs', 'old/../.app', 'old'):  # never the app's own folders, never outside
        assert post(app['port'], '/api/trash/plan', {'what': 'run', 'run': bad})[0] == 409, bad
        assert post(app['port'], '/api/trash/move', {'what': 'run', 'run': bad})[0] == 409, bad
    assert (t / 'runs' / '.app').is_dir() and not (t / 'Trash').exists()
    st, _ = post(app['port'], '/api/trash/move', {'what': 'run', 'run': 'old/r0'}, origin='http://evil.example')
    assert st == 403 and (t / 'runs' / 'old' / 'r0').is_dir()  # another site's page: refused, nothing moved
    page = get(app['port'], '/')[1].decode()
    assert 'data-trash="run"' in page and '/app/trash.js' in page


def test_a_pdf_an_estimate_is_reading_is_refused(setup):
    """Found in the browser check: a run with no record yet (its estimate just started) is known only from its job; the
    move is refused while any job's command names the file."""
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    b = BK.listing(s)[0]
    R = setup / 'runs' / 'batches' / 'B1' / 'bk'
    R.mkdir(parents=True)
    j = jobs.create(
        s['jobs'],
        'batch-estimate',
        'batches/B1/bk',
        ['bash', 'run_api.sh', b['path'], 'bk', 'B1'],
        {},
        R=str(R),
        book_sha=b['key'],
    )
    p = TR.plan_pdf(s, b['key'])
    assert [r['name'] for r in p['runs']] == ['B1'] and 'waiting to start' in p['refused']
    jobs.update(s['jobs'], j['id'], status='done')
    (setup / 'runs' / 'other' / 'x').mkdir(parents=True)
    jobs.create(
        s['jobs'],
        'estimate',
        'other/x',
        ['bash', 'run_api.sh', b['path'], 'other', 'x'],
        {},
        R=str(setup / 'runs' / 'other' / 'x'),
    )
    assert 'being read by a job' in TR.plan_pdf(s, b['key'])['refused']
    with pytest.raises(TR.Refused):
        TR.move_pdf(s, b['key'])
    assert (setup / 'uploads' / 'bk.pdf').exists()


def test_a_batch_summary_job_never_makes_the_batch_folder_a_run(setup):
    """Found in the browser check: the summary job after a partial move named the batch folder, so runs.pending() took the
    batch for a run and its PDFs' pages were not found."""
    s = S(setup)
    B = batch(setup, s)
    TR.move_batch(s, 'Spring', ['b'])
    assert not RN.pending(s, str(B))


def test_a_pdfs_note_goes_with_it(setup):
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    (setup / 'uploads' / 'bk.json').write_text('{"name": "bk.pdf"}')
    key = BK.listing(s)[0]['key']
    TR.move_pdf(s, key)
    assert (setup / 'Trash' / 'bk.json').exists() and not (setup / 'uploads' / 'bk.json').exists()


def _listed(s):
    return [l.split(' ', 1)[0] for l in open(BT.list_path(s, 'Spring')) if not l.startswith('#')]


def test_a_partial_move_refused_under_the_locks_moves_nothing(setup, monkeypatch):
    """Review 10 H1: c is free when the plan is shown, then a job is queued for it; the check under the locks refuses
    before anything moves, so the book list, the record and the Trash all still agree."""
    s = S(setup)
    B = batch(setup, s)
    real = TR._locks

    def racing(Rs):
        jobs.create(s['jobs'], 'batch-estimate', 'batches/Spring/c', ['true'], {}, R=str(B / 'c'))
        return real(Rs)

    monkeypatch.setattr(TR, '_locks', racing)
    with pytest.raises(TR.Refused, match='waiting to start'):
        TR.move_batch(s, 'Spring', ['a', 'c'])
    assert (
        (B / 'a').is_dir()
        and not (setup / 'Trash').exists()
        and _listed(s) == ['a', 'b', 'c']
        and not (B / 'trashed.json').exists()
    )
    assert [b['name'] for b in json.load(open(BT.meta_path(s, 'Spring')))['books']] == ['a', 'b', 'c']


def test_a_partial_move_that_errors_halfway_moves_nothing(setup, monkeypatch):
    """An error after the first PDF moved: its folder comes back, so the batch, its records and its costs are as they were, and nothing is in
    the Trash that the batch still lists (review 10 H1)."""
    s = S(setup)
    B = batch(setup, s)
    jobs_done(s)
    before, recs = tree(B), records(s, 'Spring')
    real, n = TR._rename, []

    def failing(s_, src, base):
        n.append(base)
        if len(n) == 2:
            raise OSError('disk trouble')
        return real(s_, src, base)

    monkeypatch.setattr(TR, '_rename', failing)
    with pytest.raises(
        TR.Refused, match=r"^The files couldn't be moved to the Trash\. Nothing was moved\. Try again\. "
    ):
        TR.move_batch(s, 'Spring', ['a', 'c'])
    assert tree(B) == before and records(s, 'Spring') == recs and _listed(s) == ['a', 'b', 'c']
    assert in_trash(setup) == [] and not os.path.exists(os.path.join(s['jobs'], 'trash-log.json'))
    assert not jobs.busy(s['jobs'], 'batches/Spring', str(B))


def test_a_job_queued_during_the_moves_skips_only_the_summary(setup, monkeypatch):
    """Review 12 N3: a job queued for the batch right after the move is written down (it waits until then) makes the
    summary job refuse; the move still completes, is logged, and the batch's lists are right."""
    s = S(setup)
    B = batch(setup, s)
    for j in jobs.all_jobs(s['jobs']):
        if j['kind'] == 'summary':
            jobs.update(s['jobs'], j['id'], status='done')
    real = BT.summary_again

    def queue_then_summary(*args):
        jobs.create(s['jobs'], 'review', 'batches/Spring/b', ['true'], {}, counted=False, R=str(B / 'b'))
        return real(*args)

    monkeypatch.setattr(BT, 'summary_again', queue_then_summary)
    r = TR.move_batch(s, 'Spring', ['a', 'c'])
    assert r['moved'] == ['a', 'c'] and _listed(s) == ['b']
    assert [x['pdf'] for x in json.load(open(os.path.join(s['jobs'], 'trash-log.json')))[-2:]] == ['a', 'c']
    assert [x['name'] for x in json.load(open(B / 'trashed.json'))] == ['a', 'c']
    assert not [j for j in jobs.all_jobs(s['jobs']) if j['kind'] == 'summary' and j['status'] == 'queued']


def test_a_picked_pdf_with_no_folder_is_only_forgotten(setup):
    import shutil

    s = S(setup)
    B = batch(setup, s)
    shutil.rmtree(B / 'c')  # its estimate failed before a folder was made
    r = TR.move_batch(s, 'Spring', ['a', 'c'])
    assert r['moved'] == ['a'] and r['forgotten'] == ['c']
    assert _listed(s) == ['b'] and [b['name'] for b in json.load(open(BT.meta_path(s, 'Spring')))['books']] == ['b']
    assert [x['name'] for x in json.load(open(B / 'trashed.json'))] == ['a']  # only what is in the Trash
    assert sorted(os.listdir(setup / 'Trash')) == ['batch - Spring - a']


def test_nothing_selected_is_never_the_whole_batch(setup):
    s = S(setup)
    batch(setup, s)
    with pytest.raises(TR.Refused, match='Select one or more'):
        TR.plan_batch(s, 'Spring', [])


def test_a_second_pdf_of_the_same_name_keeps_its_extension(setup):
    """Review 10 L2: "ilokano 2.pdf" and "ilokano 2.json", never "ilokano.pdf 2"."""
    s = S(setup)
    (setup / 'Trash').mkdir()
    (setup / 'Trash' / 'bk.pdf').write_bytes(b'x')
    (setup / 'Trash' / 'bk.json').write_text('{}')
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    (setup / 'uploads' / 'bk.json').write_text('{}')
    TR.move_pdf(s, BK.listing(s)[0]['key'])
    assert (setup / 'Trash' / 'bk 2.pdf').exists() and (setup / 'Trash' / 'bk 2.json').exists()


def pinned(R, inp, sha):
    """A run made since review-loop: reviews/basis.json names its input, with the kept digest beside it."""
    (R / 'reviews' / '_audit').mkdir(parents=True)
    (R / 'reviews' / '_audit' / 'digest.json').write_text('{}')
    (R / 'reviews' / 'basis.json').write_text(
        json.dumps({'schema': 'reviews/1', 'input': {'path': str(inp), 'sha256': sha}})
    )


def test_a_tagged_run_reviewed_from_the_moved_pdf_is_warned(setup):
    """Review 12 M2: a tagged PDF's review basis names the original itself (run_api.sh PSRC=$SRC), so a run made from a PDF
    added through "Add a PDF" has no copy of its own: "will need it back", unless another copy is in the app's folders.
    A basis naming another file with the same content still works; so does a run with its own intake copy."""
    s = S(setup)
    up = setup / 'uploads' / 'bk.pdf'
    up.write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    pinned(finished_run(setup, label='tagged', sha=key), up, key)
    other = setup / 'elsewhere.pdf'
    other.write_bytes(up.read_bytes())
    pinned(finished_run(setup, label='elsewhere', sha=key), other, key)
    own = finished_run(setup, label='untagged', sha=key)
    pinned(own, own / '_intake' / 'intake.pdf', key)
    (own / '_intake').mkdir()
    (own / '_intake' / 'intake.pdf').write_bytes(b'%PDF-1.7 intake copy')
    eff = {r['name']: r['effect'] for r in TR.plan_pdf(s, key)['runs']}
    assert eff == {'tagged': TR.NEEDS_BACK, 'elsewhere': TR.STILL_ELSEWHERE, 'untagged': TR.STILL_WORKS}
    TR.move_pdf(s, key)  # and what each sentence promised holds
    R = lambda l: str(setup / 'runs' / 'bk' / l)
    assert RN.pdf_needed(s, R('tagged'), RN.load(R('tagged') + '/record.json'))[1] == RN.MOVED
    assert RN.pdf_needed(s, R('elsewhere'), {}) == (None, None) and RN.pdf_needed(s, R('untagged'), {}) == (None, None)


def test_a_tagged_run_with_another_copy_still_works(setup):
    s = S(setup)
    up = setup / 'uploads' / 'bk.pdf'
    up.write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    pinned(finished_run(setup, label='tagged', sha=key), up, key)
    (setup / 'samples' / 'copy.pdf').write_bytes(up.read_bytes())
    assert 'another copy of the PDF is in the app' in TR.plan_pdf(s, key)['runs'][0]['effect']
    TR.move_pdf(s, key)
    p, why = RN.pdf_needed(s, str(setup / 'runs' / 'bk' / 'tagged'), {'document': {'file': 'bk.pdf'}})
    assert not why and p.endswith('copy.pdf')


def test_a_run_that_cannot_be_reviewed_again_anyway_says_so(setup):
    """Review 12 N2: a run whose own intake result is missing, or whose record names no PDF, is not told that putting the
    PDF back helps: plain words for what is actually wrong, shown as a note, not a warning."""
    s = S(setup)
    up = setup / 'uploads' / 'bk.pdf'
    up.write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    lost = finished_run(setup, label='lost', sha=key)
    pinned(lost, lost / '_intake' / 'intake.pdf', key)
    eff = {r['name']: r['effect'] for r in TR.plan_pdf(s, key)['runs']}
    assert eff == {'lost': TR.ALREADY_LOST}
    assert TR.effect(s, {'R': str(finished_run(setup, label='nosha', sha=''))}, key, str(up)) == TR.ALREADY_UNKNOWN
    assert "/still works|doesn't change that/.test(r.effect)" in open(os.path.join(HERE, 'webapp', 'trash.js')).read()


def test_the_warning_says_per_run_whether_review_again_still_works(setup):
    """Patrick, 2026-11-07: a run whose intake kept its own copy still reviews again; never claim it doesn't."""
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    finished_run(setup, label='tagged', sha=key)
    own = finished_run(setup, label='untagged', sha=key)
    rec = json.loads((own / 'record.json').read_text())
    rec['intake'] = {'result': {'pdf': 'intake.pdf'}}
    (own / 'record.json').write_text(json.dumps(rec))
    eff = {r['name']: r['effect'] for r in TR.plan_pdf(s, key)['runs']}
    assert eff == {'tagged': TR.NEEDS_BACK, 'untagged': TR.STILL_WORKS}
    (setup / 'samples' / 'copy.pdf').write_bytes(
        (setup / 'uploads' / 'bk.pdf').read_bytes()
    )  # another copy: found by sha256
    assert 'still works' in {r['name']: r['effect'] for r in TR.plan_pdf(s, key)['runs']}['tagged']


# ------------------------------------------------------------------ a hand-edited copy and its parent (#98)
def linked_pair(t):
    """runs/bk/r1 and its edited copy runs/bk/he, each with a report; r1's review.html lists the copy as finished."""
    import report_html as H

    P = finished_run(t)
    C = finished_run(t, label='he')
    rec = json.loads((C / 'record.json').read_text())
    rec['hand_edit'] = {'parent': {'run': str(P)}}
    (C / 'record.json').write_text(json.dumps(rec))
    (P / 'hand_edits.json').write_text(
        json.dumps({'children': [{'when': '2026-11-09T10:00:00', 'run': str(C), 'by': 'Pat', 'note': 'n'}]})
    )
    for R in (C, P):  # the copy first: the parent links its page
        (R / 'review.md').write_text('# Review\n\n## Automated Checks\n\n')
        H.review_html(str(R))
    assert (
        '<a href="../he/review.html">he</a>' in (P / 'review.html').read_text()
        and 'Finished.' in (P / 'review.html').read_text()
    )
    return P, C


def test_moving_a_copy_to_the_trash_redraws_its_parents_page(setup):
    s = S(setup)
    P, C = linked_pair(setup)
    TR.move_run(s, 'bk/he')
    page = (P / 'review.html').read_text()
    assert (
        '<strong>he</strong>' in page and 'Its folder is no longer there.' in page and '../he/review.html' not in page
    )


def test_moving_a_parent_to_the_trash_redraws_its_copys_page(setup):
    s = S(setup)
    P, C = linked_pair(setup)
    TR.move_run(s, 'bk/r1')
    page = (C / 'review.html').read_text()
    assert "Made from a hand edit of <strong>bk/r1</strong>: that run's folder is no longer there." in page


def test_moving_a_batch_pdf_redraws_its_copys_page(setup):
    S(setup)
    B = setup / 'runs' / 'batches' / 'b1'
    P, C = linked_pair(setup)
    (B).mkdir(parents=True)
    shutil.move(str(P), str(B / 'bk'))  # the parent is a batch PDF; its copy stays at runs/bk/he
    rec = json.loads((C / 'record.json').read_text())
    rec['hand_edit']['parent']['run'] = str(B / 'bk')
    (C / 'record.json').write_text(json.dumps(rec))
    TR._refresh_linked(TR._linked(str(B / 'bk')))  # what a move does afterwards, here with the parent in place
    assert '../../batches/b1/bk/review.html' in (C / 'review.html').read_text()
    assert TR._linked(str(B / 'bk')) == [str(C)] and TR._linked(str(C)) == [str(B / 'bk')]


# ------------------------------------------------------------------ Recover (#96; put_back in the code)
LOCKS = ('.record.lock', '.lock')  # made by a move's locks, empty: not the item's


def tree(p):
    """{path under p: its bytes, or None for a folder}: what "byte for byte" compares (the locks' own empty files left out)."""
    out = {}
    for d, subs, fs in os.walk(p):
        for x in subs:
            out[os.path.relpath(os.path.join(d, x), p)] = None
        for x in fs:
            if x not in LOCKS:
                out[os.path.relpath(os.path.join(d, x), p)] = open(os.path.join(d, x), 'rb').read()
    return out


def the_log(s):
    return json.load(open(os.path.join(s['jobs'], 'trash-log.json')))


def in_trash(t):
    return sorted(os.listdir(t / 'Trash')) if (t / 'Trash').exists() else []


def item(s, mid):
    return next(x for x in TR.listing(s) if x['id'] == mid)


def records(s, label):
    return open(BT.list_path(s, label)).read(), json.load(open(BT.meta_path(s, label)))


def jobs_done(s):
    for j in jobs.all_jobs(s['jobs']):
        if j['status'] in jobs.ACTIVE:
            jobs.update(s['jobs'], j['id'], status='done')  # as the dispatcher would run them


def test_a_run_is_put_back_as_it_was(setup):
    from webapp import home as HM

    s = S(setup)
    R = finished_run(setup)
    (R / 'reviews').mkdir()
    (R / 'reviews' / 'basis.json').write_text('{"a": 1}')
    (R / 'review.md').write_text('# Review')
    NM.set_run_name(s, 'bk/r1', 'Spring pass')
    before = tree(R)
    r = TR.move_run(s, 'bk/r1')
    it = item(s, r['id'])
    assert (it['what'], it['name'], it['kind'], it['came_from'], it['file'], it['why']) == (
        'run',
        'Spring pass',
        'Single Run',
        'Single Runs',
        'bk.pdf',
        None,
    )
    out = TR.put_back(s, r['id'])
    assert out == {'put_back': 'Spring pass', 'what': 'run', 'id': r['id'], 'names': ['Spring pass']}
    assert tree(R) == before and in_trash(setup) == []  # byte for byte, under its old name
    assert NM.run_name(s, 'bk/r1') == 'Spring pass' and 'bk/r1' in {x['run'] for x in HM.index(s)['runs']}
    assert the_log(s)[-1]['what'] == 'put-back' and the_log(s)[-1]['move'] == r['id'] and TR.listing(s) == []
    with pytest.raises(TR.Refused, match='recovered already'):
        TR.put_back(s, r['id'])
    assert TR.move_run(s, 'bk/r1')['id'] != r['id'] and not R.exists()  # and it can be moved again


def test_a_whole_batch_is_put_back_as_it_was(setup):
    from webapp import home as HM

    s = S(setup)
    B = batch(setup, s)
    jobs_done(s)
    before, recs = tree(B), records(s, 'Spring')
    r = TR.move_batch(s, 'Spring')
    assert not B.exists() and NM.batch_name(s, 'Spring') is None
    it = item(s, r['id'])
    assert (it['what'], it['name'], it['kind'], it['came_from'], it['why']) == (
        'batch',
        'Spring',
        'Batch · 3 PDFs',
        'Batches',
        None,
    )
    TR.put_back(s, r['id'])
    assert tree(B) == before and records(s, 'Spring') == recs and NM.batch_name(s, 'Spring') == 'Spring'
    assert 'Spring' in {b['label'] for b in HM.index(s)['batches']} and in_trash(setup) == []


def test_chosen_pdfs_of_a_batch_are_put_back_with_the_batchs_records(setup):
    s = S(setup)
    B = batch(setup, s)
    jobs_done(s)
    kept, books = (
        setup / 'c.pdf',
        Path(BT.list_path(s, 'Spring')),
    )  # an older batch: its PDF was read where it was uploaded
    shutil.copy(next((B / 'c' / 'source').glob('*.pdf')), kept)
    books.write_text(re.sub(r'(?m)^c .*$', f'c {kept}', books.read_text()))
    shutil.rmtree(B / 'c')  # c had no folder: the move only took it out of the batch
    meta = json.load(open(BT.meta_path(s, 'Spring')))
    meta['langs'] = {'b': 'jpn+eng', 'c': 'kor+eng'}
    json.dump(meta, open(BT.meta_path(s, 'Spring'), 'w'))
    (B / 'ocr_langs.tsv').write_text("# the batch's OCR languages\nb\tjpn+eng\nc\tkor+eng\n")
    before, recs = tree(B), records(s, 'Spring')
    r = TR.move_batch(s, 'Spring', ['b', 'c'])
    assert (
        _listed(s) == ['a'] and not (B / 'b').exists() and not (B / 'b.log').exists() and (B / 'trashed.json').exists()
    )
    it = item(s, r['id'])
    assert (it['what'], it['name'], it['kind'], it['came_from'], it['why']) == (
        'batch-pdfs',
        'Book b and Book c',
        '2 PDFs from a Batch',
        'The Batch "Spring"',
        None,
    )
    out = TR.put_back(s, r['id'])  # its summary job, still waiting to start, doesn't stop it
    assert out['names'] == ['Book b', 'Book c']
    assert (
        tree(B) == before and records(s, 'Spring') == recs
    )  # folders, side files, lines and their order, OCR languages
    st = BT.state(s, 'Spring')
    assert [b['name'] for b in st['books']] == ['a', 'b', 'c'] and st['trashed'] == {'n': 0, 'cost_usd': 0}
    jobs_done(s)
    assert [j['run'] for j in BT.again(s, 'Spring')] == ['batches/Spring/c'] and in_trash(
        setup
    ) == []  # c, never finished: on the to-do list again


def test_an_unrun_batch_is_put_back_with_its_pdfs_from_the_upload_list(setup):
    s = S(setup)
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Later', estimate=False)
    (setup / 'uploads' / 'a.pdf').write_bytes(
        pdf_bytes(1, 'Another a')
    )  # its name taken meanwhile: given back as a-2.pdf
    B = setup / 'runs' / 'batches' / 'Later'
    before, ups = tree(B), tree(setup / 'uploads')
    r = TR.move_batch(s, 'Later')
    assert {b['file'] for b in BK.listing(s)} == {'a.pdf', 'a-2.pdf', 'b.pdf'}  # S7: back to the upload list
    TR.put_back(s, r['id'])
    assert (
        tree(B) == before and tree(setup / 'uploads') == ups and BT.saved(s, 'Later')
    )  # each under its own name again
    assert [l.split(' ', 1)[1].strip() for l in open(BT.list_path(s, 'Later')) if not l.startswith('#')] == [
        str(B / 'a' / 'source' / 'a.pdf'),
        str(B / 'b' / 'source' / 'b.pdf'),
    ]


def test_an_uploaded_pdf_is_put_back_with_its_note(setup):
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    (setup / 'uploads' / 'bk.json').write_text('{"name": "bk.pdf"}')
    key = BK.listing(s)[0]['key']
    ups = tree(setup / 'uploads')
    r = TR.move_pdf(s, key)
    it = item(s, r['id'])
    assert (it['what'], it['name'], it['file'], it['came_from'], it['why']) == (
        'pdf',
        'A Book',
        'bk.pdf',
        'The Upload List',
        None,
    )
    TR.put_back(s, r['id'])
    assert (
        tree(setup / 'uploads') == ups and BK.by_key(s, key) and TR.moved_pdf(s, key) is None and in_trash(setup) == []
    )


def uploads(t, s, *names):
    """These PDFs in the upload list, each with its note; their keys, in this order."""
    for n in names:
        (t / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
        (t / 'uploads' / f'{n}.json').write_text(json.dumps({'name': f'{n}.pdf'}))
    ks = {b['file']: b['key'] for b in BK.listing(s)}
    return [ks[f'{n}.pdf'] for n in names]


def test_several_uploaded_pdfs_go_and_are_recovered_in_one_move(setup):
    """Patrick, 2026-12-23: the PDFs ticked in the PDF list: one id, an entry per PDF, one row in the Trash view."""
    s = S(setup)
    a, b, c = uploads(setup, s, 'a', 'b', 'c')
    ups = tree(setup / 'uploads')
    finished_run(setup, sha=b)
    p = TR.plan_pdfs(s, [a, b, b])
    assert (
        [x['pdf'] for x in p['pdfs']] == ['Book a', 'Book b'] and p['words'] == [TR.CONFIRM_USED] and not p['refused']
    )
    assert [r['name'] for r in p['pdfs'][1]['runs']] == ['r1'] and p['pdfs'][0]['runs'] == []
    r = TR.move_pdfs(s, [a, b])
    assert (
        r['moved'] == ['a.pdf', 'b.pdf']
        and in_trash(setup) == ['a.json', 'a.pdf', 'b.json', 'b.pdf']
        and [x['key'] for x in BK.listing(s)] == [c]
    )
    assert [(e['move'], e['name'], e['runs']) for e in the_log(s)] == [
        (r['id'], 'Book a', []),
        (r['id'], 'Book b', ['r1']),
    ]
    assert TR.count(s) == 1 and TR.moved_pdf(s, a) and TR.moved_pdf(s, b)
    it = item(s, r['id'])
    assert (it['what'], it['name'], it['kind'], it['file'], it['came_from'], it['why']) == (
        'pdf',
        'Book a and Book b',
        '2 Uploaded PDFs',
        'a.pdf, b.pdf',
        'The Upload List',
        None,
    )
    assert TR.put_back(s, r['id'])['names'] == ['Book a', 'Book b']
    assert (
        tree(setup / 'uploads') == ups
        and in_trash(setup) == []
        and TR.pdfs_in_trash(s) == set()
        and TR.listing(s) == []
    )


def test_several_uploaded_pdfs_are_refused_together(setup):
    s = S(setup)
    a, b = uploads(setup, s, 'a', 'b')
    ups = tree(setup / 'uploads')
    R = finished_run(setup, sha=b)
    j = jobs.create(s['jobs'], 'estimate', 'bk/r1', ['true'], {}, R=str(R))
    jobs.update(s['jobs'], j['id'], status='running')
    assert TR.plan_pdfs(s, [a, b])['refused'].startswith('"Book b": ')
    with pytest.raises(TR.Refused, match='^"Book b": .*processed right now'):
        TR.move_pdfs(s, [a, b])
    with pytest.raises(TR.Refused, match='Select one or more PDFs first'):
        TR.move_pdfs(s, [])
    with pytest.raises(TR.Refused, match='of a selected PDF has changed or is gone'):
        TR.move_pdfs(s, [a, 'f' * 64])
    assert (
        tree(setup / 'uploads') == ups
        and in_trash(setup) == []
        and not os.path.exists(os.path.join(s['jobs'], 'trash-log.json'))
    )


def test_several_uploaded_pdfs_stay_together_when_a_step_fails(setup, monkeypatch):
    s = S(setup)
    ks = uploads(setup, s, 'a', 'b')
    ups = tree(setup / 'uploads')

    def second_fails(real, n):
        def f(*x):
            n.append(x)
            if len(n) == 3:
                raise OSError('disk trouble')
            return real(*x)

        return f

    with monkeypatch.context() as m:
        m.setattr(TR, '_rename', second_fails(TR._rename, []))  # a.pdf, a.json, then b.pdf fails
        with pytest.raises(
            TR.Refused, match=r"^The files couldn't be moved to the Trash\. Nothing was moved\. Try again\. "
        ):
            TR.move_pdfs(s, ks)
    assert tree(setup / 'uploads') == ups and in_trash(setup) == []
    mid = TR.move_pdfs(s, ks)['id']
    trash, log = tree(setup / 'Trash'), the_log(s)
    with monkeypatch.context() as m:
        m.setattr(TR, '_rename_back', second_fails(TR._rename_back, [0]))  # a.pdf, then b.pdf fails
        with pytest.raises(TR.Refused, match=r"^The files couldn't be recovered\. Nothing was changed\. Try again\. "):
            TR.put_back(s, mid)
    assert tree(setup / 'uploads') == {} and tree(setup / 'Trash') == trash and the_log(s) == log
    shutil.copyfile(setup / 'Trash' / 'b.pdf', setup / 'uploads' / 'again.pdf')
    refused(
        s, mid, '"Book b": the same PDF is in the upload list already, as "Book b", so this copy stays in the Trash.'
    )


@pytest.mark.parametrize('at', ['write', 'close'])
def test_several_uploaded_pdfs_stay_in_the_list_when_the_log_cannot_be_written(setup, monkeypatch, at):
    """A full disk, seen while the log is written or only when its file is closed: nothing moved, the log as it was."""
    s = S(setup)
    first, *ks = uploads(setup, s, 'z', 'a', 'b', 'c')
    TR.move_pdf(s, first)
    ups, trash, log = tree(setup / 'uploads'), tree(setup / 'Trash'), the_log(s)

    class Full(io.TextIOWrapper):
        def write(self, x):
            if at == 'write' and 'b.pdf' in x:
                raise OSError(errno.ENOSPC, 'disk full')
            return super().write(x)

        def close(self):
            was = self.closed
            super().close()
            if at == 'close' and not was:
                raise OSError(errno.ENOSPC, 'disk full')

    def full(p, mode='r', **k):
        return Full(open(p, 'wb'), **k) if mode == 'w' and 'trash-log.json' in str(p) else open(p, mode, **k)

    with monkeypatch.context() as m:
        m.setattr(TR.AON, 'open', full, raising=False)
        with pytest.raises(TR.Refused) as x:
            TR.move_pdfs(s, ks)
    assert str(x.value).startswith(
        "The files couldn't be moved to the Trash because the disk is full. Nothing was moved. Make some space on this computer, then try again. "
    )
    assert tree(setup / 'uploads') == ups and tree(setup / 'Trash') == trash and the_log(s) == log and TR.count(s) == 1
    mid = TR.move_pdfs(s, ks)['id']  # room again: the same move works
    assert [e['file'] for e in the_log(s) if e['move'] == mid] == ['a.pdf', 'b.pdf', 'c.pdf']


def test_uploaded_pdfs_moved_and_logged_stay_moved_when_their_sha256_cannot_be_kept(setup, monkeypatch):
    s = S(setup)
    ks = uploads(setup, s, 'a', 'b')
    ups = tree(setup / 'uploads')

    def full(*x):
        raise OSError(errno.ENOSPC, 'disk full')

    with monkeypatch.context() as m:
        m.setattr(BK, '_save', full)
        mid = TR.move_pdfs(s, ks)['id']
    assert len(the_log(s)) == 2 and BK.listing(s) == []
    TR.put_back(s, mid)
    assert tree(setup / 'uploads') == ups


def refused(s, mid, why):
    """The view says why, put_back() raises the same words, and nothing changes: the Trash, the log."""
    assert item(s, mid)['why'] == why
    log, trash = the_log(s), sorted(os.listdir(trash_dir := TR.trash_dir(s)))
    with pytest.raises(TR.Refused) as e:
        TR.put_back(s, mid)
    assert str(e.value) == why and the_log(s) == log and sorted(os.listdir(trash_dir)) == trash


def test_put_back_refuses_in_plain_words_and_changes_nothing(setup):
    s = S(setup)
    ids = {
        l: TR.move_run(s, f'bk/{l}')['id']
        for l in ('taken', 'busy', 'emptied', 'other')
        if finished_run(setup, label=l)
    }
    finished_run(setup, label='taken')
    refused(s, ids['taken'], TR.TAKEN_RUN)  # its old place has another run now
    assert (setup / 'Trash' / 'bk - taken').is_dir()
    j = jobs.create(s['jobs'], 'estimate', 'bk/busy', ['true'], {})
    jobs.update(s['jobs'], j['id'], status='running')
    refused(s, ids['busy'], TR.BUSY_NAME)  # a job uses its name
    jobs.update(s['jobs'], j['id'], status='done')
    TR.put_back(s, ids['busy'])
    shutil.rmtree(setup / 'Trash' / 'bk - emptied')
    refused(s, ids['emptied'], TR.EMPTIED)  # emptied from the Trash
    os.rename(setup / 'Trash' / 'bk - other', setup / 'elsewhere')  # emptied, and another item has its name there now
    (setup / 'Trash' / 'bk - other').mkdir()
    refused(s, ids['other'], TR.OTHER_ITEM)
    for bad in ('', '../x', 'log-999', 'x' * 41):
        with pytest.raises(TR.Refused, match='no such item'):
            TR.put_back(s, bad)


def test_a_pdf_uploaded_again_or_changed_in_the_trash_stays_there(setup):
    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    r = TR.move_pdf(s, key)
    shutil.copyfile(setup / 'Trash' / 'bk.pdf', setup / 'uploads' / 'bk-again.pdf')
    refused(s, r['id'], 'The same PDF is in the upload list already, as "A Book", so this copy stays in the Trash.')
    os.remove(setup / 'uploads' / 'bk-again.pdf')
    with open(setup / 'Trash' / 'bk.pdf', 'ab') as f:
        f.write(b'\n% changed')
    with pytest.raises(TR.Refused, match='changed since it was moved'):
        TR.put_back(s, r['id'])
    assert (setup / 'Trash' / 'bk.pdf').exists() and not (setup / 'uploads' / 'bk.pdf').exists()


def test_pdfs_of_a_batch_in_the_trash_wait_for_their_batch(setup):
    s = S(setup)
    B = batch(setup, s)
    jobs_done(s)
    part = TR.move_batch(s, 'Spring', ['b'])['id']
    jobs_done(s)
    whole = TR.move_batch(s, 'Spring', ['a', 'c'])['id']  # every PDF left: the batch itself goes
    assert TR.listing(s)[1]['id'] == part and 'recover the batch first' in item(s, part)['why']
    with pytest.raises(TR.Refused, match='recover the batch first'):
        TR.put_back(s, part)
    TR.put_back(s, whole)
    jobs_done(s)
    TR.put_back(s, part)
    assert sorted(x for x in os.listdir(B) if (B / x).is_dir()) == ['a', 'b', 'c'] and _listed(s) == ['a', 'b', 'c']


def test_a_put_back_that_fails_halfway_returns_everything_to_the_trash(setup, monkeypatch):
    s = S(setup)
    B = batch(setup, s)
    jobs_done(s)
    r = TR.move_batch(s, 'Spring', ['a', 'b'])
    jobs_done(s)
    before, recs, trash, log = tree(B), records(s, 'Spring'), tree(setup / 'Trash'), the_log(s)
    real, n = TR._rename_back, []

    def failing(src, dst):
        n.append(dst)
        if len(n) == 2:
            raise OSError('disk trouble')
        return real(src, dst)

    monkeypatch.setattr(TR, '_rename_back', failing)
    with pytest.raises(TR.Refused, match=r"^The files couldn't be recovered\. Nothing was changed\. Try again\. "):
        TR.put_back(s, r['id'])
    assert tree(B) == before and records(s, 'Spring') == recs and tree(setup / 'Trash') == trash and the_log(s) == log


def test_an_unrun_batch_whose_pdf_left_the_upload_list_is_refused_whole(setup, monkeypatch):
    from webapp import newrun as NR

    s = S(setup)
    for n in ('a', 'b'):
        (setup / 'uploads' / f'{n}.pdf').write_bytes(pdf_bytes(1, f'Book {n}'))
    BT.start(s, [], [b['key'] for b in BK.listing(s)], 'Later', estimate=False)
    r = TR.move_batch(s, 'Later')
    a = next(b for b in BK.listing(s) if b['file'] == 'a.pdf')
    pa = TR.move_pdf(s, a['key'])['id']
    refused(
        s,
        r['id'],
        'Its PDF "Book a" is no longer in the upload list, so the batch can\'t be recovered. '
        'Recover that PDF, or upload it again with "Choose PDFs", then try again.',
    )
    TR.put_back(s, pa)
    ups, trash = tree(setup / 'uploads'), tree(setup / 'Trash')
    real, n = NR.take_pdf, []

    def failing(s_, book, R):  # the second PDF fails: the first goes back too
        n.append(R)
        if len(n) == 2:
            raise ValueError("This PDF's file has changed or is gone. Go back to the home page to see the list again.")
        return real(s_, book, R)

    monkeypatch.setattr(NR, 'take_pdf', failing)
    with pytest.raises(TR.Refused, match='changed or is gone'):
        TR.put_back(s, r['id'])
    assert (
        tree(setup / 'uploads') == ups
        and tree(setup / 'Trash') == trash
        and not (setup / 'runs' / 'batches' / 'Later').exists()
    )


def test_moves_logged_before_put_back_existed(setup):
    """A run, a batch or a PDF logged before #96 (no id, no inode) can be recovered; a partial batch move from then can't:
    the log doesn't hold the lines it took out of the batch's records."""
    s = S(setup)
    T = setup / 'Trash'
    T.mkdir()
    R = finished_run(setup)
    os.rename(R, T / 'bk - r1')
    old = [
        {
            'what': 'run',
            'run': 'bk/r1',
            'from': os.path.realpath(R),
            'to': str(T / 'bk - r1'),
            'name': 'Old pass',
            'shipped': False,
            'at': '2026-11-20T10:00:00',
        },
        {
            'what': 'batch-pdf',
            'label': 'B0',
            'pdf': 'x',
            'from': str(setup / 'runs' / 'batches' / 'B0' / 'x'),
            'to': str(T / 'batch - B0 - x'),
            'cost_usd': 0,
            'at': '2026-11-21T10:00:00',
        },
    ]
    os.makedirs(s['jobs'], exist_ok=True)
    json.dump(old, open(os.path.join(s['jobs'], 'trash-log.json'), 'w'))
    (T / 'batch - B0 - x').mkdir()
    (setup / 'runs' / 'batches' / 'B0').mkdir(parents=True)
    assert [(x['id'], x['name'], x['why']) for x in TR.listing(s)] == [
        ('log-1', 'x', TR.OLD_LOG),
        ('log-0', 'Old pass', None),
    ]
    assert TR.listing(s)[1]['file'] == 'bk.pdf'  # read from the run's own record in the Trash
    TR.put_back(s, 'log-0')
    assert R.is_dir() and NM.run_name(s, 'bk/r1') == 'Old pass'


def _row(page):
    """My Workspace's status row: its buttons, from "All" to "Trash (N)"."""
    r = page[page.index('aria-label="Filter by Status"') :]
    return r[: r.index('</div>')]


def test_the_trash_is_a_filter_of_each_view(setup):
    """Demo, 2026-12-07: "Trash (N)" ends the status row on Single Runs and Batches and filters the view the switch has
    pressed: Single Runs' Trash holds the runs and uploaded PDFs, Batches' Trash the batches and the PDFs taken from a
    batch; the switch keeps its pressed button, the row stays whole, and only "Trash (N)" is current."""
    from webapp import home as HM

    s = S(setup)
    for l in ('first', 'second', 'gone'):
        finished_run(setup, label=l)
    a = TR.move_run(s, 'bk/first')['id']
    b = TR.move_run(s, 'bk/second')['id']
    g = TR.move_run(s, 'bk/gone')['id']
    shutil.rmtree(setup / 'Trash' / 'bk - gone')
    batch(setup, s)
    p = TR.move_batch(s, 'Spring', ['b'])['id']  # PDFs taken from a batch: Batches' Trash
    assert (TR.count(s, 'runs'), TR.count(s, 'batches')) == (3, 1)
    page = HM.page(s, group='trash')
    assert page.index(f'data-putback="{b}"') < page.index(f'data-putback="{a}"') and f'data-putback="{g}"' not in page
    assert (
        TR.EMPTIED.replace("'", '&#x27;') in page
        and '3 items in the Trash' in page
        and f'data-putback="{p}"' not in page
    )
    row = _row(page)
    assert row.endswith('<a class="pp-btn hm-f hm-f-trash" href="/?group=trash" aria-current="true">Trash (3)</a>')
    assert (
        row.count('aria-current="true"') == 1
        and '>All (' in row
        and '>Failed (' in row
        and 'href="/?group=failed"' in row
    )
    assert 'value="runs" aria-pressed="true">Single Runs</button>' in page and '>Trash</button>' not in page
    assert '<input type="hidden" name="group" value="trash">' in page  # the switch carries the Trash to the other view
    assert _row(HM.page(s, view='trash')) == row  # an older address: Single Runs' Trash
    bp = HM.page(s, view='batches', group='trash')
    assert f'data-putback="{p}"' in bp and f'data-putback="{b}"' not in bp and '1 item in the Trash' in bp
    assert _row(bp).endswith(
        '<a class="pp-btn hm-f hm-f-trash" href="/?view=batches&amp;group=trash" aria-current="true">Trash (1)</a>'
    )
    assert (
        'value="batches" aria-pressed="true">Batches</button>' in bp
        and 'href="/?view=batches&amp;group=done"' in _row(bp)
    )
    assert '<label for="hm-q">Search by Name</label>' in page and '1 item in the Trash matching' in HM.page(
        s, group='trash', q='second'
    )
    assert '0 items in the Trash matching' in HM.page(s, view='batches', group='trash', q='second')  # only that kind
    assert 'href="/?q=second&amp;group=trash" aria-current="true">Trash (3)</a>' in HM.page(
        s, group='trash', q='second'
    )  # N: the whole Trash's
    for v, n in (('runs', 3), ('batches', 1)):  # outside the Trash: the last, not current
        pg = HM.page(s, view=v)
        assert _row(pg).endswith(f'aria-current="false">Trash ({n})</a>') and 'items in the Trash' not in pg
    TR.put_back(s, a)
    assert (
        f'data-putback="{a}"' not in HM.page(s, group='trash') and TR.count(s) == 2
    )  # put back: no longer in the Trash


def test_the_trash_shows_more_from_the_trash(setup, monkeypatch):
    from webapp import home as HM

    s = S(setup)
    fake = [
        {
            'id': f'm{i}',
            'what': 'run',
            'name': f'run {i}',
            'kind': 'Single Run',
            'book': None,
            'file': '',
            'came_from': 'Single Runs',
            'at': '2026-12-01T10:00:00',
            'why': None,
        }
        for i in range(30)
    ]
    monkeypatch.setattr(TR, 'listing', lambda s, nm=None, q='', view=None: fake)
    page = HM.page(s, group='trash')
    assert (
        '30 items in the Trash · the newest 25 are shown' in page
        and 'href="/?group=trash&amp;n=50#hm-more" id="hm-more">Show more from the Trash</a>' in page
    )
    assert 'data-putback="m29"' in HM.page(s, group='trash', n=50)


def test_the_trash_view_says_the_app_never_deletes(setup):
    """#203: the Trash view says once, above its table and even when empty, that nothing is deleted until the computer's
    Trash is emptied; the other views don't."""
    from webapp import home as HM

    s = S(setup)
    line = TR.NEVER_DELETES.replace("'", '&#x27;')
    empty = HM.page(s, group='trash')
    assert (
        empty.count(line) == 1
        and '0 items in the Trash' in empty
        and HM.page(s, view='batches', group='trash').count(line) == 1
    )
    finished_run(setup)
    TR.move_run(s, 'bk/r1')
    page = HM.page(s, group='trash')
    assert page.count(line) == 1 and page.index('1 item in the Trash') < page.index(line) < page.index(
        'aria-label="Trash Table"'
    )
    assert line not in HM.page(s) and line not in HM.page(s, view='batches')


def test_the_messages_offer_undo_while_it_can_be_done(setup):
    from webapp import home as HM

    s = S(setup)
    finished_run(setup)
    batch(setup, s)
    jobs_done(s)
    r = TR.move_run(s, 'bk/r1')['id']
    assert f'<p id="hm-added" hidden data-undo="{r}">Moved to the Trash: bk.</p>' in HM.page(s, trashed='bk', undo=r)
    assert '<p id="hm-added" hidden>Moved to the Trash: bk.</p>' in HM.page(s, trashed='bk', undo='nope')
    p = TR.move_batch(s, 'Spring', ['b'])['id']
    assert f'<p id="bt-trashed" hidden data-undo="{p}">Moved to the Trash: Book b.</p>' in BT.page(
        s, 'Spring', trashed=['Book b'], undo=p
    )
    TR.put_back(s, r)
    assert 'data-undo' not in HM.page(s, trashed='bk', undo=r)  # nothing left to undo
    assert '<p id="hm-added" hidden>Recovered: r1 &lt;x&gt;.</p>' in HM.page(s, restored='r1 <x>')
    assert '<p id="hm-added" hidden>Recovered from the Trash.</p>' in HM.page(s, restored='1')
    assert '<p id="hm-added" hidden>Moved to the Trash.</p>' in HM.page(s, trashed='1') and 'hm-added' not in HM.page(
        s, trashed=' '
    )
    assert '<p id="bt-trashed" hidden>Recovered: Book b.</p>' in BT.page(s, 'Spring', restored=['Book b'])
    assert '<p id="hm-added" hidden>Moved to the Trash: A, B, C and 2 more.</p>' in HM.page(
        s, trashed=['A', 'B', 'C'], trashed_more='2'
    )
    assert '<p id="hm-added" hidden>Recovered: A and B.</p>' in HM.page(s, restored=['A', 'B'])


def test_trash_js_puts_back_and_says_how(setup):
    t = open(os.path.join(HERE, 'webapp', 'trash.js'), encoding='utf-8').read()
    assert "post('/api/trash/put-back', { id: b.dataset.putback })" in t and 'cannot be restored' not in t
    assert (
        ' under Trash in My Workspace on the home page.' in t
        and 'undo(r)' in t
        and 'select "Recover" for' in t
        and 'put back' not in t.lower()
    )
    for f in ('home.js', 'batch.js'):
        assert (
            'data-putback="\' + esc(undo) + \'">Undo</button>'
            in open(os.path.join(HERE, 'webapp', f), encoding='utf-8').read()
        ), f


@pytest.fixture
def trash_app(setup, request):
    """The app with a Trash folder of the test's own, set before it starts (it reads its settings once)."""
    settings(setup, trash_dir=str(setup / 'Trash'))
    return request.getfixturevalue('app')


def test_undo_and_put_back_through_the_app(trash_app):
    from test_webapp_panel import post

    port, t = trash_app['port'], trash_app['t']
    st, r = post(port, '/api/trash/move', {'what': 'run', 'run': 'old/r0'})
    assert st == 200 and r['id'] and (t / 'Trash' / 'old - r0').is_dir()
    assert f'data-undo="{r["id"]}">Moved to the Trash: r0.</p>' in get(port, '/?trashed=r0&undo=' + r['id'])[1].decode()
    tv = get(port, '/?view=trash')[1].decode()  # an older address: Single Runs' Trash
    assert f'data-putback="{r["id"]}"' in tv and '<td>Single Runs</td>' in tv
    assert f'data-putback="{r["id"]}"' in get(port, '/?group=trash')[1].decode()
    assert (
        f'data-putback="{r["id"]}"' not in get(port, '/?view=batches&group=trash')[1].decode()
    )  # Batches' Trash: no runs
    assert (
        post(port, '/api/trash/put-back', {'id': r['id']}, origin='http://evil.example')[0] == 403
    )  # another site: refused
    st, b = post(port, '/api/trash/put-back', {'id': r['id']})
    assert (
        st == 200
        and b['put_back'] == 'r0'
        and (t / 'runs' / 'old' / 'r0' / 'record.json').exists()
        and not (t / 'Trash' / 'old - r0').exists()
    )
    st, b = post(port, '/api/trash/put-back', {'id': r['id']})
    assert st == 409 and b['error'] == TR.DONE
    for bad in ('', '../x', 'log-999'):
        assert post(port, '/api/trash/put-back', {'id': bad})[0] == 409
    assert 'data-undo' not in get(port, '/?trashed=r0&undo=' + r['id'])[1].decode()


def test_the_ticked_pdfs_through_the_app(trash_app):
    from test_webapp_panel import post

    port, t = trash_app['port'], trash_app['t']
    ks = uploads(t, S(t), 'x', 'y')
    st, p = post(port, '/api/trash/plan', {'what': 'pdfs', 'keys': ks})
    assert st == 200 and [x['pdf'] for x in p['pdfs']] == ['Book x', 'Book y'] and not (t / 'Trash').exists()
    st, r = post(port, '/api/trash/move', {'what': 'pdfs', 'keys': ks})
    assert st == 200 and r['moved'] == ['x.pdf', 'y.pdf'] and not (t / 'uploads' / 'x.pdf').exists()
    assert (
        f'data-undo="{r["id"]}">Moved to the Trash: Book x and Book y.</p>'
        in get(port, '/?trashed=Book+x&trashed=Book+y&undo=' + r['id'])[1].decode()
    )
    tv = get(port, '/?group=trash')[1].decode()
    assert (
        '2 Uploaded PDFs' in tv
        and re.search(rf'data-putback="{r["id"]}"[^>]*>Recover</button>', tv)
        and 'put back' not in tv.lower()
    )
    st, b = post(port, '/api/trash/put-back', {'id': r['id']})
    assert st == 200 and b['names'] == ['Book x', 'Book y'] and (t / 'uploads' / 'y.pdf').exists()
    assert (
        '>Recovered: A, B, C and 1 more.</p>'
        in get(port, '/?restored=A&restored=B&restored=C&restored_more=1')[1].decode()
    )
    for bad in (None, 'x', []):
        assert post(port, '/api/trash/move', {'what': 'pdfs', 'keys': bad}) == (
            409,
            {'error': 'Select one or more PDFs first.'},
        )


def test_new_run_of_this_pdf_is_offered_only_when_its_pdf_can_be_found(setup):
    """#203: the home page's "⋯" menu offers "New run of this PDF" for a run with its own copy (<run>/source/), or a run
    made before that whose original is not in the Trash; not when the original was moved to the Trash (until it is recovered), nor
    for a run whose record names no sha256. The pop-up still finds the original itself."""
    from webapp import home as HM

    s = S(setup)
    (setup / 'uploads' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    key = BK.listing(s)[0]['key']
    finished_run(setup, label='old', sha=key)  # before R17: finds its original by sha256
    own = finished_run(setup, label='own', sha=key)
    (own / 'source').mkdir()
    (own / 'source' / 'bk.pdf').write_bytes(pdf_bytes(1, 'A Book'))
    nosha = finished_run(setup, label='nosha')
    rec = json.loads((nosha / 'record.json').read_text())
    rec['document'].pop('sha256')
    (nosha / 'record.json').write_text(json.dumps(rec))

    def offered(run):
        return f'data-dialog="/api/form?what=run&amp;run=bk/{run}"' in HM.page(s)

    assert offered('old') and offered('own') and not offered('nosha')
    mid = TR.move_pdf(s, key)['id']
    assert key in TR.pdfs_in_trash(s) and not offered('old') and offered('own')  # its own copy: still offered
    TR.put_back(s, mid)
    assert key not in TR.pdfs_in_trash(s) and offered('old')
    js = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'webapp', 'batch.js'),
        encoding='utf-8',
    ).read()
    assert "(r.new_run === false ? '' :" in js  # the batch dashboard's menu: the same check


# ------------------------------------------------------------------ a damaged log
DAMAGE = (None, '', 'x', 7, True, [], [1], ['x'], {}, {'x': 1}, [{'file': 3}])
FIELDS = 'what move at label run from to pdf pdfs file name sha256 saved kind cost_usd ino key items'.split()


def test_the_number_is_that_of_the_rows_whatever_the_log_holds(setup):
    """ "Trash (N)" counts what the Trash lists: a damaged entry is in neither, stays in the log, and hides no other one."""
    s = S(setup)
    for label in ('one', 'two'):
        finished_run(setup, label=label)
        TR.move_run(s, f'bk/{label}')
    batch(setup, s)
    TR.move_batch(s, 'Spring', ['b'])
    path = os.path.join(s['jobs'], 'trash-log.json')
    good = the_log(s)

    def write(entries):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(entries, f)
        with open(path, 'rb') as f:
            return f.read()

    fields = sorted({*FIELDS, *(k for e in good for k in e)})
    for i, entry in enumerate(good):
        for field in fields:
            for bad in DAMAGE:
                kept = write([*good[:i], {**entry, field: bad}, *good[i + 1 :]])
                rows = {view: TR.listing(s, view=view) for view in ('runs', 'batches')}
                case = i, field, bad
                assert {v: TR.count(s, v) for v in rows} == {v: len(x) for v, x in rows.items()}, case
                assert sum(map(len, rows.values())) >= len(good) - 1, case
                with open(path, 'rb') as f:
                    assert f.read() == kept, case
    for bad in DAMAGE:
        write([*good, bad])
        assert (TR.count(s, 'runs'), TR.count(s, 'batches')) == (2, 1) and len(TR.listing(s)) == 3
