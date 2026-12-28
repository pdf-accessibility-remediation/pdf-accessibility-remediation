"""test_disk_cleanup.py: the disk tool (tools/disk_cleanup.py): what it never enters, the check of the AI replies, and that sharing
identical files changes no byte, date or permission. Everything runs in the test's own folder. The real macOS calls are tested
where the disk can share files; the rules around them run everywhere, with an ordinary copy in their place.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

from tools import disk_cleanup as D

BLOCK = b'0123456789abcdef' * 8192                    # 128 KiB
OLD = 1_600_000_000_000_000_000


def write(path, data=BLOCK, mtime=OLD):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode('utf-8'))
    os.utime(path, ns=(mtime, mtime))
    return path


def names(root, guard):
    return sorted(os.path.relpath(file.path, os.path.realpath(root)) for file in D.walk(guard.root(str(root)), guard))


def state(path):
    info = os.lstat(path)
    return path.read_bytes(), info.st_mtime_ns, info.st_mode


def cloner(tmp_path, clone=shutil.copyfile, metadata=shutil.copystat, guard=None, busy=()):
    return D.Cloner(guard or D.Guard([]), set(busy), str(tmp_path / 'log.jsonl'), clone, metadata)


def plan(root, guard=None, **options):
    return D.plan_clones(str(root), guard or D.Guard([]), own=lambda path: 4096, **options)


# ---------------------------------------------------------------- what is never entered

def test_protected_names_links_and_excluded_paths_are_never_entered(tmp_path):
    root = tmp_path / 'root'
    for name in ('kept/a.txt', 'samples/b.txt', 'x/Holdouts/c.txt', 'x/coordination/d.txt', '.git/e.txt', 'private/deep/f.txt', 'x/g.txt'):
        write(root / name)
    (root / 'link').symlink_to(root / 'private')
    guard = D.Guard([str(root / 'private')])
    assert names(root, guard) == ['kept/a.txt', 'x/g.txt']


def test_an_excluded_folder_is_not_opened(tmp_path, monkeypatch):
    write(tmp_path / 'root' / 'private' / 'a.txt')
    write(tmp_path / 'root' / 'b.txt')
    opened, real = [], os.scandir
    monkeypatch.setattr(D.os, 'scandir', lambda folder: opened.append(folder) or real(folder))
    guard = D.Guard([str(tmp_path / 'root' / 'private')])
    assert names(tmp_path / 'root', guard) == ['b.txt']
    assert opened == [os.path.realpath(tmp_path / 'root')]


def test_a_root_that_is_protected_or_excluded_is_refused(tmp_path):
    for name in ('samples/inside', 'private/inside', 'open'):
        (tmp_path / name).mkdir(parents=True)
    guard = D.Guard([str(tmp_path / 'private')])
    assert guard.root(str(tmp_path / 'open'))
    for name in ('samples', 'samples/inside', 'private', 'private/inside'):
        with pytest.raises(D.CleanupError, match='protected or excluded'):
            guard.root(str(tmp_path / name))


def test_an_excluded_path_that_does_not_exist_stops_the_command(tmp_path):
    with pytest.raises(D.CleanupError, match='does not exist'):
        D.Guard([str(tmp_path / 'typo')])


def test_someone_must_say_what_to_leave_alone(tmp_path, capsys):
    root = tmp_path / 'root' / 'inner'
    write(root / 'private' / 'a.txt')
    for command in (['scan', str(root)], ['clone', str(root)], ['reply-check', str(root / 'private'), '--kept', str(root)]):
        assert D.main(command) == 2
        assert '--no-exclude' in capsys.readouterr().err
    assert D.main(['scan', str(root), '--no-exclude']) == 0
    (tmp_path / 'root' / D.EXCLUDE_FILE).write_text('# left alone\n\ninner/private\n')
    assert names(root, D.make_guard([str(root)], [])) == []


# ---------------------------------------------------------------- clone

def test_identical_files_are_planned_and_others_are_not(tmp_path):
    root = tmp_path / 'root'
    for name in ('a/1.bin', 'b/2.bin', 'samples/3.bin'):
        write(root / name)
    write(root / 'other.bin', BLOCK[:-1] + b'X')
    write(root / 'small.bin', b'small')
    write(root / 'small2.bin', b'small')
    write(root / 'linked.bin')
    os.link(root / 'linked.bin', root / 'linked2.bin')
    swaps = plan(root)
    assert [(os.path.basename(swap.source), os.path.basename(swap.path)) for swap in swaps] == [('1.bin', '2.bin')]
    assert not D.plan_clones(str(root), D.Guard([]), own=lambda path: 0)       # all shared already
    shared = D.plan_clones(str(root), D.Guard([]), own=lambda path: 0 if path.endswith('2.bin') else 4096)
    assert [os.path.basename(swap.source) for swap in shared] == ['2.bin']      # the one that is shared already is the source


def test_a_replaced_file_keeps_its_bytes_date_and_permissions(tmp_path):
    root = tmp_path / 'root'
    write(root / 'a' / '1.bin', mtime=OLD + 5)
    target = write(root / 'b' / '2.bin')
    target.chmod(0o640)
    os.utime(root / 'b', ns=(OLD, OLD))
    before, inode = state(target), target.stat().st_ino
    counts = cloner(tmp_path).run(plan(root))
    assert counts['replaced'] == 1 and target.stat().st_ino != inode
    assert state(target) == before
    assert (root / 'b').stat().st_mtime_ns == OLD and os.listdir(root / 'b') == ['2.bin']
    log = str(tmp_path / 'log.jsonl')
    path = os.path.realpath(target)
    assert D.verify(log) == {'files': 1, 'gone': [], 'content': [], 'dates': []}
    write(target, BLOCK[:-1] + b'X', OLD + 9)
    assert D.verify(log) == {'files': 1, 'gone': [], 'content': [path], 'dates': [path]}
    target.unlink()
    assert D.verify(log) == {'files': 1, 'gone': [path], 'content': [], 'dates': []}
    assert D.verify(log, start=os.path.getsize(log))['files'] == 0
    assert D.main(['verify', log]) == 1 and D.main(['verify', log + 'x']) == 2


def bad_copy(source, copy):
    with open(copy, 'wb') as f:
        f.write(BLOCK[:-1] + b'X')


def no_clone(source, copy):
    raise OSError(45, 'Operation not supported')


@pytest.mark.parametrize('clone, metadata, why', [
    (bad_copy, shutil.copystat, 'left: the copy was not the same'),
    (shutil.copyfile, lambda path, copy: None, 'left: the copy was not the same'),
    (no_clone, shutil.copystat, 'left: Operation not supported'),
])
def test_a_bad_copy_never_takes_the_files_place(tmp_path, clone, metadata, why):
    root = tmp_path / 'root'
    write(root / 'a' / '1.bin')
    target = write(root / 'b' / '2.bin')
    before, inode = state(target), target.stat().st_ino
    assert cloner(tmp_path, clone, metadata).run(plan(root)) == {why: 1}
    assert state(target) == before and target.stat().st_ino == inode
    assert os.listdir(root / 'b') == ['2.bin'] and not (tmp_path / 'log.jsonl').exists()


def test_open_and_changed_files_are_left(tmp_path):
    root = tmp_path / 'root'
    write(root / 'a' / '1.bin')
    target = write(root / 'b' / '2.bin')
    swaps = plan(root)
    assert cloner(tmp_path, busy=[target.stat().st_ino]).run(swaps) == {'left: open in a program': 1}
    write(target, BLOCK[:-1] + b'X')
    assert cloner(tmp_path).run(swaps) == {'left: changed since the plan': 1}


def test_a_file_changed_during_the_copy_is_left(tmp_path):
    root = tmp_path / 'root'
    write(root / 'a' / '1.bin')
    target = write(root / 'b' / '2.bin')

    def copy_while_writing(source, copy):
        shutil.copyfile(source, copy)
        write(target, BLOCK[:-1] + b'X', OLD + 7)

    counts = cloner(tmp_path, copy_while_writing, lambda path, copy: os.utime(copy, ns=(OLD, OLD))).run(plan(root))
    assert counts == {'left: changed since the plan': 1} and target.read_bytes().endswith(b'X')


def test_clone_changes_nothing_without_apply(tmp_path, capsys):
    root = tmp_path / 'root'
    write(root / '1.bin')
    target = write(root / '2.bin')
    inode = target.stat().st_ino
    for extra in ([], ['--dry-run'], ['--log', str(tmp_path / 'log')]):
        assert D.main(['clone', str(root), '--no-exclude', *extra]) == 0
        assert 'Nothing was changed.' in capsys.readouterr().out
    assert target.stat().st_ino == inode and not (tmp_path / 'log').exists()
    assert D.main(['clone', str(root), '--no-exclude', '--apply']) == 2
    assert '--log FILE' in capsys.readouterr().err
    with pytest.raises(SystemExit):
        D.main(['clone', str(root), '--no-exclude', '--apply', '--dry-run', '--log', 'x'])


def test_apply_stops_when_the_open_files_cannot_be_listed(tmp_path, monkeypatch):
    def missing(*args, **options):
        raise FileNotFoundError('lsof')

    monkeypatch.setattr(D.subprocess, 'run', missing)
    with pytest.raises(D.CleanupError, match='could not be listed'):
        D.open_inodes()
    monkeypatch.setattr(D.subprocess, 'run', lambda *args, **options: subprocess.CompletedProcess(args, 1, '', ''))
    with pytest.raises(D.CleanupError, match='could not be listed'):
        D.open_inodes()


def can_clone(folder):
    if sys.platform != 'darwin':
        return False
    write(folder / 'try')
    try:
        D.clone_file(str(folder / 'try'), str(folder / 'try2'))
    except OSError:
        return False
    return True


def test_the_real_clone_shares_the_space_and_keeps_everything_else(tmp_path, capsys):
    if not can_clone(tmp_path):
        pytest.skip('this disk can\'t share files')
    root = tmp_path / 'root'
    source = write(root / 'a' / '1.bin', os.urandom(300_000), OLD + 5)
    target = write(root / 'b' / 'ʻōlelo 2.bin', source.read_bytes())
    subprocess.run(['xattr', '-w', 'test.source', 'one', str(source)], check=True)
    subprocess.run(['xattr', '-w', 'test.target', 'two', str(target)], check=True)
    target.chmod(0o440)
    os.utime(target, ns=(OLD, OLD))
    assert D.own_bytes(str(target)) > 0
    before = state(target)
    held = write(root / 'c' / '3.bin', source.read_bytes())
    log = str(tmp_path / 'log.jsonl')
    with open(held, 'rb'):
        assert D.main(['clone', str(root), '--no-exclude', '--apply', '--log', log]) == 0
    said = capsys.readouterr().out
    assert '1 files replaced' in said and 'open in a program: 1' in said and '0 differ in content, 0 in date' in said
    assert state(target) == before and D.own_bytes(str(target)) == 0
    listed = subprocess.run(['xattr', str(target)], capture_output=True, text=True).stdout.split()
    assert 'test.target' in listed and 'test.source' not in listed
    assert D.main(['clone', str(root), '--no-exclude']) == 0
    assert '1 files can share' in capsys.readouterr().out                       # only the one that was open is left to do


# ---------------------------------------------------------------- scan and reply-check

def test_scan_adds_up_each_folder(tmp_path, capsys):
    root = tmp_path / 'root'
    write(root / 'a' / 'deep' / '1.bin')
    write(root / 'a' / '2.bin', BLOCK + b'x')
    write(root / 'b' / '3.bin')
    found = D.scan(str(root), D.Guard([]))
    assert {name: count['files'] for name, count in found['folders'].items()} == {'a': 2, 'b': 1}
    assert found['folders']['a']['allocated'] >= 2 * len(BLOCK)
    assert D.main(['scan', str(root), '--no-exclude']) == 0
    assert 'free on this disk' in capsys.readouterr().out


REPLY = 'An answer of the model. ' * 20


def test_a_reply_kept_elsewhere_may_go_and_one_that_is_not_may_not(tmp_path, capsys):
    old, kept = tmp_path / 'runs' / 'old', tmp_path / 'runs' / 'kept'
    write(old / 'book.reply.txt', REPLY)
    write(old / 'record.json', json.dumps({'raw_reply': REPLY}))
    write(kept / 'same.json', json.dumps({'raw_reply': REPLY}))
    command = ['reply-check', str(old), '--kept', str(tmp_path / 'runs'), '--no-exclude']
    assert D.main(command) == 0
    assert 'also kept elsewhere' in capsys.readouterr().out
    write(old / 'second.reply.txt', REPLY + 'Another.')
    write(old / 'notes.json', json.dumps([{'inner': {'content': REPLY + 'A third.'}}]))
    assert D.main(command) == 1
    said = capsys.readouterr().out
    assert 'second.reply.txt' in said and 'notes.json' in said and 'Do not delete' in said


def test_the_copy_must_be_outside_all_the_folders_that_go(tmp_path):
    runs = tmp_path / 'runs'
    write(runs / 'one' / 'a.reply.txt', REPLY)
    write(runs / 'two' / 'a.reply.txt', REPLY)
    guard = D.Guard([])
    both = D.reply_check([str(runs / 'one'), str(runs / 'two')], [str(runs)], guard)
    assert len(both['files']) == 2
    assert D.reply_check([str(runs / 'one')], [str(runs)], guard)['files'] == []
    with pytest.raises(D.CleanupError, match='inside a folder to delete'):
        D.reply_check([str(runs)], [str(runs / 'two')], guard)


@pytest.mark.parametrize('name, exclude', [('release/approval.json', False), ('mine/approval.json', True)])
def test_a_folder_with_something_it_may_not_open_is_never_cleared_for_deletion(tmp_path, capsys, name, exclude):
    write(tmp_path / 'runs' / 'old' / name, '{"approved": true}')
    write(tmp_path / 'runs' / 'kept' / 'a.txt', 'x')
    inside = os.path.dirname(tmp_path / 'runs' / 'old' / name)
    options = ['--exclude', inside] if exclude else ['--no-exclude']
    assert D.main(['reply-check', str(tmp_path / 'runs' / 'old'), '--kept', str(tmp_path / 'runs'), *options]) == 1
    said = capsys.readouterr().out
    assert 'not checked, because it is protected or excluded: 1' in said and os.path.realpath(inside) in said and 'Do not delete' in said


def test_a_file_that_cannot_be_read_is_listed(tmp_path):
    write(tmp_path / 'old' / 'notes.json', '{"content": "cut')
    write(tmp_path / 'kept' / 'a.txt', 'x')
    found = D.reply_check([str(tmp_path / 'old')], [str(tmp_path / 'kept')], D.Guard([]))
    assert found['unreadable'] == [os.path.realpath(tmp_path / 'old' / 'notes.json')]
