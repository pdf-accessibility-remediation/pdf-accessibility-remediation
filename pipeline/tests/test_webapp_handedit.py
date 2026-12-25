"""test_webapp_handedit.py: Bring Back an Edited PDF in the app (webapp/runs.py start_bring_back, the bring-back route, the
panel), the run state's uploads and hand edits, and downloads of the current version logged as exports (#62).

    python -m pytest tests/test_webapp_handedit.py -q

No book, no model: the job is queued and checked, never run (tests/test_handedit.py runs handedit.py itself).
"""
import os, sys, json, socket, hashlib, http.client, urllib.parse
import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))            # pipeline/
sys.path.insert(0, HERE)
from webapp import jobs, runs, books  # noqa: E402
from test_webapp import setup, settings, get, app, wait  # noqa: E402,F401  (fixtures)
from test_webapp_panel import post  # noqa: E402
from test_webapp_checks import mapp, req  # noqa: E402,F401

def src(rel): return open(os.path.join(HERE, rel), encoding='utf-8').read()
def sha(p): return hashlib.sha256(open(p, 'rb').read()).hexdigest()

def finished_run(t):
    """runs/book/r1: a finished run whose PDF is the one its record describes."""
    R = t / 'runs' / 'book' / 'r1'; R.mkdir(parents=True, exist_ok=True)
    (R / 'book_remediated.pdf').write_bytes(b'%PDF-1.7 result')
    (R / 'record.json').write_text(json.dumps({'document': {'output': 'book_remediated.pdf', 'output_sha256': sha(R / 'book_remediated.pdf')}}))
    return R

def upload(t, name='edited.pdf', data=b'%PDF-1.7 edited'):
    E = t / 'uploads' / '.edited'; E.mkdir(parents=True, exist_ok=True); (E / name).write_bytes(data); return E / name

# ------------------------------------------------------------------ start_bring_back
def test_bring_back_queues_handedit_import_as_a_new_run(setup):
    s = settings(setup); R = finished_run(setup); f = upload(setup)
    j = runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', ' Pat ', 'replaced the photo on PDF 12')
    assert j['kind'] == 'bring_back' and j['what'] == 'Bring Back an Edited PDF' and j['status'] == 'queued'
    label = j['argv'][-1]
    assert j['argv'][1:] == ['handedit.py', 'import', str(R), str(f), '--by', 'Pat', '--note', 'replaced the photo on PDF 12', '--label', label]
    assert label.startswith('handedit-') and j['child'] == f'book/{label}'
    assert 'DECIDE' not in j['env'] and 'REVIEW' not in j['env']                # handedit.py sets them for run_api.sh itself
    v = runs.job_view(s, jobs.update(s['jobs'], j['id'], status='done', ended='2026-11-09T10:00:00'))
    assert v['title'] == f'Bring Back an Edited PDF → brought back as {label} (10:00 AM)' and v['child_url'] is None
    (setup / 'runs' / 'book' / label).mkdir()
    assert runs.job_view(s, jobs.load(s['jobs'], j['id']))['child_url'] == f'/run/book/{label}/'

def test_the_label_never_reuses_a_folder(setup, monkeypatch):
    s = settings(setup); R = finished_run(setup); upload(setup)
    import datetime as DT
    class Fixed(DT.datetime):
        @classmethod
        def now(cls, tz=None): return cls(2026, 11, 9, 10, 0)
    monkeypatch.setattr(runs.datetime, 'datetime', Fixed)
    (setup / 'runs' / 'book' / 'handedit-20261109-1000').mkdir()
    j = runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n')
    assert j['argv'][-1] == 'handedit-20261109-1000-2'

@pytest.mark.parametrize('name, by, note, words', [
    ('gone.pdf', 'Pat', 'n', 'is not in the uploads folder'),
    ('../edited.pdf', 'Pat', 'n', 'is not in the uploads folder'),
    ('edited.txt', 'Pat', 'n', 'Choose the edited PDF'),
    (None, 'Pat', 'n', 'Choose the edited PDF'),
    ('edited.pdf', '', 'n', 'Say who edited the PDF'),
    ('edited.pdf', 'Pat', '  ', 'Say what was changed'),
    ('edited.pdf', 'Pat', 'a\nb', 'in one line'),
    ('edited.pdf', 'Pat', 'x' * 201, 'in one line')])
def test_bring_back_refuses_with_words_for_the_dialog(setup, name, by, note, words):
    s = settings(setup); R = finished_run(setup); upload(setup)
    with pytest.raises(ValueError, match=words): runs.start_bring_back(s, 'book/r1', str(R), name, by, note)
    assert jobs.all_jobs(s['jobs']) == []

def test_bring_back_refuses_a_locked_or_protected_edited_pdf(setup):
    """Said in the dialog, before a job starts: an encrypted edited PDF can't be brought back."""
    import pikepdf
    s = settings(setup); R = finished_run(setup); f = upload(setup)
    for user, words in (('u', 'is locked with a password. Save an unlocked copy'), ('', 'is protected: its settings restrict copying or changing it')):
        with pikepdf.new() as p: p.add_blank_page(); p.save(f, encryption=pikepdf.Encryption(owner='o', user=user))
        with pytest.raises(ValueError, match=words): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n')
    assert jobs.all_jobs(s['jobs']) == []

def test_bring_back_refuses_an_edited_draft(setup):
    import pikepdf
    s = settings(setup); R = finished_run(setup); f = upload(setup)
    with pikepdf.new() as p: p.add_blank_page(); p.docinfo['/RemediationDraft'] = pikepdf.String('Not final'); p.save(f)
    with pytest.raises(ValueError, match='is a draft from a review. Edit the finished PDF or the original instead'): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n')
    assert jobs.all_jobs(s['jobs']) == []

def test_bring_back_refuses_the_same_file_and_a_run_whose_pdf_changed(setup):
    s = settings(setup); R = finished_run(setup)
    upload(setup, 'same.pdf', (R / 'book_remediated.pdf').read_bytes())
    with pytest.raises(ValueError, match='same file as this run'): runs.start_bring_back(s, 'book/r1', str(R), 'same.pdf', 'Pat', 'n')
    upload(setup); (R / 'book_remediated.pdf').write_bytes(b'%PDF-1.7 edited in place')
    with pytest.raises(ValueError, match='was changed after the run made it'): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n')
    (R / 'record.json').unlink()
    with pytest.raises(ValueError, match='not finished'): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n')

def test_a_refusal_from_handedit_is_the_job_cards_reason(setup):
    assert "print(msg if msg == __doc__ else f'refused: {msg}', file=sys.stderr)" in src('handedit.py')
    v = {'status': 'failed', 'outcome': 'refused: the edited PDF is not supported yet: PDF 2.0', 'exit': 3}
    assert runs.reason(v) == 'The edited PDF is not supported yet: PDF 2.0'

# ------------------------------------------------------------------ #194: an edit made from the original
ORIG = b'%PDF-1.7 the original'

def with_original(R, where='source', data=ORIG, record=True):
    """finished_run's record gains the original's sha256 and file; the original is put in <R>/source/ (or not)."""
    rec = json.loads((R / 'record.json').read_text())
    if record: rec['document'].update(sha256=hashlib.sha256(ORIG).hexdigest(), file='book.pdf')
    (R / 'record.json').write_text(json.dumps(rec))
    if where == 'source':
        (R / 'source').mkdir(exist_ok=True); (R / 'source' / 'book.pdf').write_bytes(data); return R / 'source' / 'book.pdf'

def test_an_edit_of_the_original_passes_base_and_the_original_found_by_the_app(setup):
    s = settings(setup); R = finished_run(setup); upload(setup); o = with_original(R)
    j = runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n', 'original')
    assert j['argv'][-4:] == ['--base', 'original', '--base-pdf', str(o)]
    assert 'DECIDE' not in j['env'] and j['kind'] == 'bring_back'                      # still the free review path

def test_the_result_base_is_unchanged_and_an_unknown_base_is_refused(setup):
    s = settings(setup); R = finished_run(setup); upload(setup); with_original(R)
    with pytest.raises(ValueError, match='Say which PDF the edit was made from'): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n', '../x')
    j = runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n', 'output')
    assert '--base' not in j['argv']

def test_the_original_is_found_in_uploads_by_its_sha256(setup):
    s = settings(setup); R = finished_run(setup); upload(setup); with_original(R, where=None)
    (setup / 'uploads' / 'whatever.pdf').write_bytes(ORIG)
    j = runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n', 'original')
    assert j['argv'][-1] == str(setup / 'uploads' / 'whatever.pdf')

@pytest.mark.parametrize('where, data, record, words', [
    (None, ORIG, True, "wasn't found in the folder of original PDFs"),                    # nowhere
    ('source', b'%PDF-1.7 another file', True, 'is not the file the run was made from'),   # its own copy is a different file
    (None, ORIG, False, "doesn't say which PDF it was made from")])                        # the record names none
def test_a_missing_or_wrong_original_is_refused_in_words_before_a_job(setup, where, data, record, words):
    s = settings(setup); R = finished_run(setup); upload(setup); with_original(R, where, data, record)
    with pytest.raises(ValueError, match=words): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n', 'original')
    assert jobs.all_jobs(s['jobs']) == []

def test_an_edit_identical_to_the_original_is_refused(setup):
    s = settings(setup); R = finished_run(setup); upload(setup, 'same.pdf', ORIG); with_original(R)
    with pytest.raises(ValueError, match="same file as this run's original"): runs.start_bring_back(s, 'book/r1', str(R), 'same.pdf', 'Pat', 'n', 'original')

def test_a_hand_edit_child_offers_its_own_source_as_the_original(setup):
    s = settings(setup); R = finished_run(setup); upload(setup)
    (R / '_handedit').mkdir(); (R / '_handedit' / 'edited.pdf').write_bytes(ORIG)
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps({'edited': {'file': 'edited.pdf'}}))
    with_original(R, where=None)
    j = runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n', 'original')
    assert j['argv'][-1] == str(R / '_handedit' / 'edited.pdf')

def test_start_keeps_the_base_of_a_copy_never_run(setup):
    s = settings(setup); R = finished_run(setup); C = child(setup, R, 'cold'); o = with_original(R)
    hp = C / '_handedit' / 'hand_edit.json'; he = json.loads(hp.read_text()); he['base'] = 'original'; hp.write_text(json.dumps(he))
    j = runs.resume_bring_back(s, 'book/r1', str(R), 'cold')
    assert j['argv'][-4:] == ['--base', 'original', '--base-pdf', str(o)]
    o.unlink()
    jobs.update(s['jobs'], j['id'], status='done')
    with pytest.raises(ValueError, match="wasn't found"): runs.resume_bring_back(s, 'book/r1', str(R), 'cold')

def test_each_edited_copy_says_which_pdf_it_was_made_from(setup):
    s = settings(setup); R = finished_run(setup)
    child(setup, R, 'old'); child(setup, R, 'logged'); child(setup, R, 'result')
    hp = setup / 'runs' / 'book' / 'old' / '_handedit' / 'hand_edit.json'; he = json.loads(hp.read_text()); he['base'] = 'original'; hp.write_text(json.dumps(he))
    d = json.loads((R / 'hand_edits.json').read_text())
    d['children'][1]['base'] = 'original'; d['children'][2]['base'] = 'output'; (R / 'hand_edits.json').write_text(json.dumps(d))
    assert [(c['label'], c['base']) for c in runs.hand_edits(s, str(R), {})['children']] == [('old', 'original'), ('logged', 'original'), ('result', 'output')]

def test_the_route_takes_base_and_the_panel_asks_for_it(app):
    port, t, R = app['port'], app['t'], app['R']
    rec = json.loads((R / 'record.json').read_text()); rec['document'].update(output_sha256=sha(R / 'book_remediated.pdf'), sha256=hashlib.sha256(ORIG).hexdigest(), file='book.pdf')
    (R / 'record.json').write_text(json.dumps(rec)); upload(t)
    st, b = post(port, '/api/run/book/r1/bring-back', {'file': 'edited.pdf', 'by': 'Pat', 'note': 'n', 'base': 'original'})
    assert st == 409 and "wasn't found" in b['error']
    (t / 'uploads' / 'book.pdf').write_bytes(ORIG)
    st, b = post(port, '/api/run/book/r1/bring-back', {'file': 'edited.pdf', 'by': 'Pat', 'note': 'n', 'base': 'original'})
    assert st == 202 and jobs.load(str(t / 'runs' / '.app'), b['job']['id'])['argv'][-3:-1] == ['original', '--base-pdf']
    p = src('webapp/panel.js')
    assert 'name="pp-bring-base" value="original"' in p and 'value="output" checked' in p and '{ file: u.file, by, note, base }' in p
    assert "edit of the ' + (c.base === 'original'" in p and 'uploads folder' not in p
    assert "he.base === 'original' ? 'the original PDF'" in src('review/page.html')    # the review page's summary already names it

# ------------------------------------------------------------------ the run state
def child(t, R, label, to='review', state='not started'):
    """An edited copy of R, as handedit.py import leaves it: its _handedit/ only (not started), stopped for review, or finished."""
    C = t / 'runs' / 'book' / label; (C / '_handedit').mkdir(parents=True)
    (C / '_handedit' / 'edited.pdf').write_bytes(b'%PDF-1.7 edited ' + label.encode())
    (C / '_handedit' / 'hand_edit.json').write_text(json.dumps({'to': to, 'by': 'Pat', 'note': 'new photo', 'edited': {'file': 'edited.pdf'},
                                                                'parent': {'run': str(R)}}))
    if state == 'waiting': (C / 'workorder.ai.json').write_text('{}')
    if state == 'finished': (C / 'record.json').write_text(json.dumps({'hand_edit': {'parent': {'run': str(R)}}}))
    hp = R / 'hand_edits.json'; d = json.loads(hp.read_text()) if hp.exists() else {'exports': [], 'children': []}
    d['children'].append({'when': '2026-11-09T10:00:00', 'run': str(C), 'by': 'Pat', 'note': 'new photo'}); hp.write_text(json.dumps(d))
    return C

def test_each_edited_copy_says_its_state_and_only_real_runs_are_linked(setup):
    s = settings(setup); R = finished_run(setup)
    assert runs.hand_edits(s, str(R), {}) is None
    child(setup, R, 'done', state='finished'); child(setup, R, 'wait', state='waiting'); child(setup, R, 'cold'); child(setup, R, 'paid', to='pipeline')
    d = json.loads((R / 'hand_edits.json').read_text())
    d['children'].append({'when': '2026-11-08T10:00:00', 'run': str(setup / 'runs' / 'book' / 'gone'), 'by': 'Kim', 'note': 'old'})
    (R / 'hand_edits.json').write_text(json.dumps(d))
    he = runs.hand_edits(s, str(R), {})
    assert he['parent'] is None and [(c['label'], c['state'], c['url'], c['startable']) for c in he['children']] == [
        ('done', 'finished', '/run/book/done/', False), ('wait', 'waiting for its review', '/run/book/wait/', False),
        ('cold', 'not started', None, True), ('paid', 'not started', None, False), ('gone', 'removed', None, False)]
    j = runs.resume_bring_back(s, 'book/r1', str(R), 'cold')                      # being prepared while its job is queued
    assert next(c for c in runs.hand_edits(s, str(R), {})['children'] if c['label'] == 'cold')['state'] == 'being prepared'
    assert runs.hand_edits(s, str(setup / 'runs' / 'book' / 'done'), {'hand_edit': {'parent': {'run': str(R)}}})['parent'] == {
        'label': 'book/r1', 'url': '/run/book/r1/'}

def test_start_runs_the_same_import_again_for_a_copy_never_run(setup):
    s = settings(setup); R = finished_run(setup); C = child(setup, R, 'cold')
    j = runs.resume_bring_back(s, 'book/r1', str(R), 'cold')
    assert j['kind'] == 'bring_back' and j['child'] == 'book/cold' and j['argv'][1:] == [
        'handedit.py', 'import', str(R), str(C / '_handedit' / 'edited.pdf'), '--by', 'Pat', '--note', 'new photo', '--label', 'cold']

@pytest.mark.parametrize('label, state, to, words', [('paid', 'not started', 'pipeline', 'full pipeline'), ('wait', 'waiting', 'review', 'nothing to start'),
                                                      ('nope', None, None, 'No edited copy')])
def test_start_is_refused_for_a_paid_copy_one_already_run_and_an_unknown_name(setup, label, state, to, words):
    s = settings(setup); R = finished_run(setup)
    if state: child(setup, R, label, to=to, state=state)
    with pytest.raises(ValueError, match=words): runs.resume_bring_back(s, 'book/r1', str(R), label)

# ------------------------------------------------------------------ the route and the panel
def test_the_bring_back_route(app):
    port, t, R = app['port'], app['t'], app['R']
    rec = json.loads((R / 'record.json').read_text()); rec['document']['output_sha256'] = sha(R / 'book_remediated.pdf')
    (R / 'record.json').write_text(json.dumps(rec))
    st, b = post(port, '/api/run/book/r1/bring-back', {'file': 'edited.pdf', 'by': 'Pat', 'note': 'n'})
    assert st == 409 and 'is not in the uploads folder' in b['error']
    upload(t)
    st, b = post(port, '/api/run/book/r1/bring-back', {'file': 'edited.pdf', 'by': 'Pat', 'note': 'n'})
    assert st == 202 and b['job']['kind'] == 'bring_back'
    st, b = post(port, '/api/run/book/r1/bring-back', {'file': 'edited.pdf', 'by': 'Pat', 'note': 'n'})
    assert st == 409 and 'already' in b['error']                                    # one job per run

def test_the_panel_has_the_button_the_dialog_and_the_links():
    p = src('webapp/panel.js')
    assert 'data-act="bring-back"' in p and "api(API + '/bring-back', { file:" in p
    assert '<label for="pp-bring-by">Edited By</label>' in p and 'autocomplete="name"' in p and 'role="alert"' in p
    assert 'uncheck "Recognize scanned text."' in p and 'no AI call, no cost. This run is not changed.' in p
    assert '<input type="file" id="pp-bring-file" accept="application/pdf,.pdf">' in p and "'Uploading… '" in p and 'xhr.abort()' in p
    assert 'uploads folder' not in p                                                 # the person never sees a folder (app-run-page.md)
    assert 'data-act="bring-start"' in p and '{ resume: b.dataset.label }' in p
    assert 'Open the Edited Run' in p and '<h3 id="pp-g-copies">Edited Copies</h3>' in p and 'Made from an edited copy of run ' in p
    assert "esc('Open Run ' + he.parent.label)" in p and '>Start This Copy</button>' in p and 'brought back but not run yet' not in p   # #203

# ------------------------------------------------------------------ a download of the current version, logged as an export
def test_a_current_pdf_download_is_logged_as_an_export(mapp):
    port, R = mapp['port'], mapp['R']
    RUN = 'batches/d1/sample'
    st, body, h = req(port, 'GET', f'/run/{RUN}/download?what=pdf&v=current')
    assert st == 200
    ex = json.load(open(os.path.join(R, 'hand_edits.json')))['exports']
    assert len(ex) == 1 and ex[0]['via'] == 'app download' and ex[0]['by'] is None and ex[0]['base'] == 'output'
    assert ex[0]['sha256'] == sha(os.path.join(R, 'sample_remediated.pdf'))
    assert req(port, 'GET', f'/run/{RUN}/download?what=record&v=current')[0] == 200
    assert len(json.load(open(os.path.join(R, 'hand_edits.json')))['exports']) == 1      # the record ZIP is not an export

def test_a_log_that_cannot_be_written_never_stops_the_download(mapp):
    port, R = mapp['port'], mapp['R']
    os.mkdir(os.path.join(R, 'hand_edits.json'))                                        # a folder where the log would go
    assert req(port, 'GET', '/run/batches/d1/sample/download?what=pdf&v=current')[0] == 200

def test_a_cleared_book_is_never_brought_back_or_started(setup):
    s = settings(setup); R = finished_run(setup); upload(setup)
    (R / 'release').mkdir(); (R / 'release' / 'cleared.json').write_text(json.dumps({'state': 'done'}))   # "Clear This PDF's Files"
    with pytest.raises(ValueError, match='were cleared'): runs.start_bring_back(s, 'book/r1', str(R), 'edited.pdf', 'Pat', 'n')
    with pytest.raises(ValueError, match='were cleared'): runs.resume_bring_back(s, 'book/r1', str(R), 'cold')
    assert "s.cleared ? ' · this PDF\\'s files were cleared, so it can\\'t be started'" in src('webapp/panel.js')     # and the panel offers no Start

# ------------------------------------------------------------------ the upload (POST /api/run/<run>/upload, raw PDF bytes)
def put(port, path, data, name='edited.pdf', ctype='application/pdf', length=None, origin=None, ours=True):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=15)
    try:
        c.putrequest('POST', path, skip_host=True, skip_accept_encoding=True)
        c.putheader('Host', f'127.0.0.1:{port}'); c.putheader('Content-Type', ctype)
        c.putheader('Content-Length', str(len(data)) if length is None else length)
        if name is not None: c.putheader('X-File-Name', urllib.parse.quote(name))
        if ours: c.putheader('X-Pdfrem-Upload', '1')
        if origin: c.putheader('Origin', origin)
        c.endheaders(data)
        r = c.getresponse(); return r.status, json.loads(r.read() or b'{}')
    except OSError: return None, {}
    finally: c.close()

def test_an_uploaded_pdf_is_saved_under_a_clean_name_and_never_replaces_another(app):
    port, t = app['port'], app['t']; U = t / 'uploads' / '.edited'
    st, b = put(port, '/api/run/book/r1/upload', b'%PDF-1.7 one', 'edited.pdf')
    assert st == 200 and b == {'file': 'edited.pdf', 'sha256': hashlib.sha256(b'%PDF-1.7 one').hexdigest(), 'size': 12}
    assert (U / 'edited.pdf').read_bytes() == b'%PDF-1.7 one'
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7 one', 'edited.pdf')[1]['file'] == 'edited.pdf'    # the same file: its name
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7 two', 'edited.pdf')[1]['file'] == 'edited-2.pdf'  # another: a new name
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7 x', '../../x\x01y')[1]['file'] == 'xy.pdf'
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7 z', '.hidden.PDF')[1]['file'] == 'hidden.pdf'
    assert sorted(os.listdir(U)) == ['edited-2.pdf', 'edited.pdf', 'hidden.pdf', 'xy.pdf']   # no .part file left
    assert not [n for n in os.listdir(t / 'uploads') if n.endswith('.pdf')]              # beside the books, never among them
    assert books.listing(settings(t)) == []                                                # so never offered as a book

def test_an_upload_is_refused_before_anything_is_kept(app):
    port, t = app['port'], app['t']
    assert put(port, '/api/run/book/r1/upload', b'not a pdf at all')[0] == 400
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7', ctype='application/json')[0] == 415
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7', length='12a')[0] == 411
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7', origin='http://evil.example')[0] == 403
    assert put(port, '/api/run/book/r1/upload', b'%PDF-1.7', ours=False)[0] == 403              # no X-Pdfrem-Upload
    assert put(port, '/api/run/book/nope/upload', b'%PDF-1.7')[0] == 404
    st, b = put(port, '/api/run/book/r1/upload', b'%PDF-1.7', length=str(1025 << 20))           # upload_max_mb, 1024 by default
    assert st == 413 and b['error'] == 'The PDF is larger than the limit of 1 GB.'
    sk = socket.create_connection(('127.0.0.1', port))                             # Cancel: the body stops before its length
    sk.sendall(f'POST /api/run/book/r1/upload HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/pdf\r\n'
               f'Content-Length: 100000\r\nX-Pdfrem-Upload: 1\r\nX-File-Name: half.pdf\r\n\r\n'.encode() + b'%PDF-1.7 half'); sk.close()
    E = t / 'uploads' / '.edited'
    parts = lambda: [f for f in (os.listdir(E) if E.exists() else []) if f.endswith('.part') or f == 'half.pdf']
    assert wait(lambda: parts() == [], 10), parts()

def test_upload_then_bring_back_queues_the_import_of_that_file(app):
    port, t, R = app['port'], app['t'], app['R']
    rec = json.loads((R / 'record.json').read_text()); rec['document']['output_sha256'] = sha(R / 'book_remediated.pdf')
    (R / 'record.json').write_text(json.dumps(rec))
    st, u = put(port, '/api/run/book/r1/upload', b'%PDF-1.7 edited', 'My edit.pdf')
    st, b = post(port, '/api/run/book/r1/bring-back', {'file': u['file'], 'by': 'Pat', 'note': 'new photo'})
    assert st == 202
    j = jobs.load(str(t / 'runs' / '.app'), b['job']['id'])
    assert j['argv'][4] == str(t / 'uploads' / '.edited' / 'My edit.pdf')

# ------------------------------------------------------------------ a run with no AI call: "the beginning", never "the AI's"
def test_the_panel_and_jobs_of_an_edited_run_never_credit_the_ai(setup):
    s = settings(setup); W = setup / 'runs' / 'book' / 'he'; W.mkdir(parents=True)
    (W / 'workorder.ai.json').write_text('{}'); (W / 'review_items.json').write_text('{}'); (W / 'run.json').write_text(json.dumps({'no_model': 'x'}))
    assert runs.start_first_review(s, 'book/he', str(W), 8123)['what'] == 'Review the edited PDF'
    p = src('webapp/panel.js')
    assert "s.no_model ? 'Start Over from the Beginning'" in p and "s.no_model ? 'the beginning'" in p
    assert runs.waiting_state(s, 'book/he', str(W))['no_model'] is True                  # #203: its waiting page says so too
    assert "s.no_model ? 'The edited PDF is waiting for your review.'" in p and "(s.no_model ? 'The edited PDF is' : 'The AI\\'s decisions are')" in p
    W2 = setup / 'runs' / 'book' / 'ai'; W2.mkdir(); (W2 / 'workorder.ai.json').write_text('{}'); (W2 / 'run.json').write_text('{}')
    assert runs.waiting_state(s, 'book/ai', str(W2))['no_model'] is False               # a run the AI decided keeps its words
