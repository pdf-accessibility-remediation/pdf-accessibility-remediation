"""What staff read when a file changed between two AI requests of a step (lib/sendcheck.py Gate), and when a batch holds a name that no list can carry.
The log lines are the scripts' own, made by the same functions."""

import io
import os
import re

import pytest
from lib import booklist, sendcheck
from test_batch_list import listed, ready, write_list  # noqa: F401  (ready: a fixture)
from test_batch_names import MARKS, UNSEEN
from test_batches import refill
from test_damaged_details import put
from test_failures import AUDIT, CALL
from test_still_approved import PLAIN
from test_trash_whole import a_saved_batch, everything, part_of_a_batch
from test_webapp import settings, setup  # noqa: F401  (setup: a fixture)
from test_webapp_home import pdf_bytes
from webapp import batches as BT
from webapp import batchlist as BL
from webapp import books as BK
from webapp import failures as F
from webapp import jobs, stillapproved
from webapp import runs as RN
from webapp import trash as TR


# ------------------------------------------------------------------ between two requests
def line(capsys, R, changed=lambda: None, files=()):
    """What the script's own gate prints for the second request."""
    capsys.readouterr()
    assert sendcheck.Gate(str(R), changed, files)()
    return capsys.readouterr().out


def replaced(tmp_path, capsys, R):
    src = str(tmp_path / 'book.pdf')
    put(str(tmp_path), 'book.pdf', '%PDF-1.4 another')
    return line(capsys, R, lambda: sendcheck.other_pdf(src, 'a' * 64), (src,))


def gone(tmp_path, capsys, R):
    src = str(tmp_path / 'nothing.pdf')
    return line(capsys, R, lambda: sendcheck.other_pdf(src, 'a' * 64), (src,))


def edited(tmp_path, capsys, R):
    return line(capsys, R, lambda: sendcheck.hand_edit(str(R), 'a' * 64), ('x',))


def own_costs(tmp_path, capsys, R):
    put(str(R), 'run.json', '{')
    return line(capsys, R)


def batch_costs(tmp_path, capsys, R):
    top = tmp_path / 'batches' / 'bx'
    put(str(top / 'two'), 'run.json', '{')
    (top / 'one').mkdir()
    return line(capsys, top / 'one')


def other_request(tmp_path, capsys, R):
    return line(capsys, R, lambda: f'the requests {sendcheck.OTHER_REQUEST}', ('x',))


STOPS = {
    replaced: ('P13', 'start a new run'),
    gone: ('P13', 'start a new run'),
    edited: ('P13e', '"Bring back an edited PDF"'),
    other_request: ('P13q', '"Get a new estimate"'),
    own_costs: ('P13c', '"Get a new estimate"'),
    batch_costs: ('P13c', '"Get a new estimate"'),
}


@pytest.mark.parametrize('stop', STOPS, ids=lambda f: f.__name__)
def test_a_step_that_stopped_between_requests_says_what_is_kept(setup, tmp_path, monkeypatch, capsys, stop):  # noqa: F811
    monkeypatch.setattr(sendcheck.time, 'sleep', lambda seconds: None)
    s, R = settings(setup), setup / 'runs' / 'bk' / 'l1'
    R.mkdir(parents=True)
    said = CALL + stop(tmp_path, capsys, R) + 'the AI request was not sent: a file changed.\n'
    assert said.count(sendcheck.NO_MORE) == 1
    job = {'id': '20261231-000000-1-spend', 'kind': 'spend', 'run': 'bk/l1', 'status': 'failed', 'exit': 1}
    put(jobs.folder(s['jobs']), f'{job["id"]}.json', '{}')
    put(jobs.folder(s['jobs']), f'{job["id"]}.log', said)
    card = F.explain(s, str(R), job)
    code, step = STOPS[stop]
    assert card['code'] == code and step in card['todo'] and card['todo'].endswith("app's developers."), card
    assert 'sent before that are kept with their cost, and no more were sent' in card['meaning']
    assert 'Nothing was sent' not in card['meaning'] and not PLAIN.search(f'{card["heading"]} {card["meaning"]}')
    assert card['details']['line'].startswith(sendcheck.NO_MORE)
    reason = RN.reason({'status': 'failed', 'outcome': None}, said)
    assert reason.startswith(card['meaning']) and (step in reason) is (code in ('P13e', 'P13q'))

    # the step can go on without the rest, and then something else ended the run
    put(jobs.folder(s['jobs']), f'{job["id"]}.log', said + '▶ 4/5 apply (no model)\nboom\n')
    assert F.explain(s, str(R), job)['code'] == 'H2'


# ------------------------------------------------------------------ names
def test_a_batch_with_a_name_that_no_list_can_carry_says_so(ready):  # noqa: F811
    s, _ = ready
    job = BT.spend(s, 'bb', {'fingerprint': BT.state(s, 'bb')['fingerprint']})
    whole = listed(s)
    path = whole.splitlines()[1].split(' ', 1)[1]
    write_list(s, whole.replace(path, f'{path}\tvol.pdf'))
    why = stillapproved.changed(s['jobs'], job)
    write_list(s, whole)
    assert booklist.CHANGED in why  # the list's fingerprint is asked first
    with pytest.raises(booklist.Unusable) as refused:
        booklist.usable([('one', 'a\tb.pdf', '-')])
    jobs.update(s['jobs'], job['id'], status='failed', exit=1)
    for start in ('', 'could not start: '):
        log = f'{start}{refused.value}\n'
        put(jobs.folder(s['jobs']), f'{job["id"]}.log', log)
        card = BT.state(s, 'bb')['not_started']
        assert card['heading'] == F.NOT_STARTED and 'has a tab, a line break or' in card['meaning'], card
        assert 'upload' in card['todo'] and not PLAIN.search(' '.join(card.values()))
        assert F.stop_reason(AUDIT + log) == f'{card["meaning"]} {card["todo"]}'


@pytest.mark.parametrize('name', [*MARKS, *(f'book{mark}vol.pdf' for mark in UNSEEN.values())])
def test_an_uploaded_pdf_with_such_a_name_makes_a_working_batch(setup, monkeypatch, name):  # noqa: F811
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    s = settings(setup)
    refill(setup)
    data = pdf_bytes(4)
    BK.receive(s, io.BytesIO(data), len(data), name)
    book = next(b for b in BK.listing(s) if b['pages'] == 4)
    other = next(b for b in BK.listing(s) if b['pages'] == 1)
    BT.start(s, [], [book['key'], other['key']], 'bb')
    rows = booklist.read(BT.list_path(s, 'bb'))
    assert len(rows) == 2 and all(os.path.isfile(path) for _, path, _ in rows) and BL.refusal(s, 'bb') is None


@pytest.mark.parametrize('folder', ['PDFs #1', 'a | b', 'a\tb'])
def test_the_apps_own_folder_can_have_a_name_that_no_batch_can_use(setup, monkeypatch, folder):  # noqa: F811
    monkeypatch.setattr(BK, 'installed_langs', lambda s: ['eng'])
    refill(setup)
    s = settings(setup)
    keys = [b['key'] for b in BK.listing(s)][:2]
    s = {**s, 'runs': str(setup / folder / 'runs')}
    before = sorted(BK.pdfs_in(s['uploads']))
    with pytest.raises(ValueError, match='start a run for each PDF instead') as refused:
        BT.start(s, [], keys, 'bb')
    assert sorted(BK.pdfs_in(s['uploads'])) == before and not PLAIN.search(str(refused.value))


# ------------------------------------------------------------------ the Trash asks before it moves anything
def moves(monkeypatch):
    """The files and folders that are moved from now on."""
    out, real = [], os.rename
    monkeypatch.setattr(os, 'rename', lambda src, dst, *a, **k: (out.append(src), real(src, dst, *a, **k))[1])
    return out


def test_pdfs_with_a_line_that_does_not_fit_stay_in_the_trash(setup, monkeypatch):  # noqa: F811
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    mid = part_of_a_batch(setup, s)()['id']
    log = TR._log_path(s)
    text = open(log, encoding='utf-8').read()
    bad = re.sub(r'(source/c)(\.pdf\\n)', r'\1\\u0085\2', text)
    assert bad != text
    open(log, 'w', encoding='utf-8').write(bad)
    before, moved = everything(setup), moves(monkeypatch)
    with pytest.raises(TR.Refused, match="which a batch can't use") as refused:
        TR.put_back(s, mid)
    assert moved == [] and everything(setup) == before and not PLAIN.search(str(refused.value))
    open(log, 'w', encoding='utf-8').write(text)
    TR.put_back(s, mid)
    assert BL.refusal(s, 'bb') is None


@pytest.mark.parametrize('part', ['the list', 'the record'])
def test_a_saved_batch_with_such_a_name_stays_in_the_trash(setup, monkeypatch, part):  # noqa: F811
    s = settings(setup, trash_dir=str(setup / 'Trash'))
    mid = a_saved_batch(setup, s)()['id']
    path = BT.list_path(s, 'bb') if part == 'the list' else BT.meta_path(s, 'bb')
    text = open(path, encoding='utf-8').read()
    bad = text.replace('/a.pdf', '/a\x85.pdf') if part == 'the list' else text.replace('"name": "a"', '"name": "a\\t"')
    assert bad != text
    open(path, 'w', encoding='utf-8').write(bad)
    before, moved = everything(setup), moves(monkeypatch)
    with pytest.raises(TR.Refused, match="which a batch can't use"):
        TR.put_back(s, mid)
    assert moved == [] and everything(setup) == before
    open(path, 'w', encoding='utf-8').write(text)
    TR.put_back(s, mid)
    assert BL.refusal(s, 'bb') is None


def test_an_upload_that_an_older_batch_reads_is_still_needed_whatever_its_name(setup):  # noqa: F811
    """The list is read as the batch script reads it, and a list that can't be used still keeps the PDFs it names."""
    s = settings(setup)
    refill(setup)
    path = os.path.join(s['uploads'], 'two\u2028part.pdf')
    os.rename(os.path.join(s['uploads'], 'two.pdf'), path)
    R = os.path.join(BT.folder(s, 'old'), 'one')
    os.makedirs(R)
    for text in (f'one {path}\n', f'\n  one\t"{path}"  # said\n', f'x\none {path}\n'):
        put(os.path.join(s['jobs'], 'batches'), 'old.books.txt', text)
        clean = '\u2028' not in text or '\t' not in text
        found = TR.upload_still_needed(s, path, BK.sha_file(path))
        assert (found == 'batches/old/one') is clean, text
    plain = os.path.join(s['uploads'], 'plain.pdf')
    os.rename(path, plain)
    for text in (f'one {plain}\n', f'\n  one\t"{plain}"  # said\n', f'x\none {plain}\n'):
        put(os.path.join(s['jobs'], 'batches'), 'old.books.txt', text)
        assert TR.upload_still_needed(s, plain, BK.sha_file(plain)) == 'batches/old/one', text
