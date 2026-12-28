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
from tools import safe_swap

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


def by_names(folder, one, other):
    """The change of places in three steps, for a system without the call that does it in one."""
    os.rename(one, 'between', src_dir_fd=folder, dst_dir_fd=folder)
    os.rename(other, one, src_dir_fd=folder, dst_dir_fd=folder)
    os.rename('between', other, src_dir_fd=folder, dst_dir_fd=folder)


def new_log(tmp_path, name='log.jsonl'):
    return safe_swap.Log(str(tmp_path / name), str(tmp_path / 'root'), D.Guard([]).root)


def carry_out(tmp_path, swaps, clone=shutil.copyfile, metadata=shutil.copystat, busy=(), exchange=by_names):
    """Runs a plan with ordinary copies in the place of clones."""
    log = new_log(tmp_path)
    try:
        return D.Cloner(D.Guard([]), set(busy), log, clone, metadata, exchange).run(swaps)
    finally:
        log.close()


def two_files(tmp_path):
    """The plan for two identical files, and the one that would be replaced."""
    root = tmp_path / 'root'
    write(root / 'a' / '1.bin')
    target = write(root / 'b' / '2.bin')
    os.utime(root / 'b', ns=(OLD, OLD))
    return plan(root), target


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
    counts = carry_out(tmp_path, plan(root))
    assert counts['replaced'] == 1 and target.stat().st_ino != inode
    assert state(target) == before
    assert (root / 'b').stat().st_mtime_ns == OLD and os.listdir(root / 'b') == ['2.bin']
    log = str(tmp_path / 'log.jsonl')
    path = os.path.realpath(target)
    good = {'files': 1, 'gone': [], 'content': [], 'dates': [], 'beside': []}
    assert D.verify(log) == good
    row = json.loads((tmp_path / 'log.jsonl').read_text())
    beside = write(root / 'b' / row['original_kept_as'])                       # as a cut in the power would leave it
    assert D.verify(log) == {**good, 'beside': [os.path.realpath(beside)]} and D.main(['verify', log]) == 1
    beside.unlink()
    write(target, BLOCK[:-1] + b'X', OLD + 9)
    assert D.verify(log) == {**good, 'content': [path], 'dates': [path]}
    target.unlink()
    assert D.verify(log) == {**good, 'gone': [path]}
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
    swaps, target = two_files(tmp_path)
    before, inode = state(target), target.stat().st_ino
    assert carry_out(tmp_path, swaps, clone, metadata) == {why: 1}
    assert state(target) == before and target.stat().st_ino == inode
    assert os.listdir(target.parent) == ['2.bin'] and not (tmp_path / 'log.jsonl').exists()


def test_open_linked_and_changed_files_are_left(tmp_path):
    swaps, target = two_files(tmp_path)
    source = tmp_path / 'root' / 'a' / '1.bin'
    assert carry_out(tmp_path, swaps, busy=[target.stat().st_ino]) == {'left: open in a program': 1}
    for file, why in ((target, 'left: a link'), (source, 'left: changed since the plan')):
        os.link(file, tmp_path / 'second name')
        assert carry_out(tmp_path, swaps) == {why: 1}
        (tmp_path / 'second name').unlink()
    source.rename(tmp_path / 'moved')
    source.symlink_to(tmp_path / 'moved')
    assert carry_out(tmp_path, swaps) == {'left: changed since the plan': 1}
    write(target, BLOCK[:-1] + b'X')
    source.unlink()
    write(source)
    assert carry_out(tmp_path, swaps) == {'left: changed since the plan': 1}


def test_a_file_changed_during_the_copy_is_left(tmp_path):
    swaps, target = two_files(tmp_path)

    def copy_while_writing(source, copy):
        shutil.copyfile(source, copy)
        write(target, BLOCK[:-1] + b'X', OLD + 7)

    counts = carry_out(tmp_path, swaps, copy_while_writing, lambda path, copy: os.utime(copy, ns=(OLD, OLD)))
    assert counts == {'left: changed since the plan': 1} and target.read_bytes().endswith(b'X')


# ---------------------------------------------------------------- another program writes at the worst moment

LATER = BLOCK[:-1] + b'Y'                              # the same size: only the content and the date tell


def test_a_change_just_before_the_swap_is_put_back(tmp_path):
    """In place, with the old date set again: only the content shows it."""
    swaps, target = two_files(tmp_path)
    inode, calls = target.stat().st_ino, []

    def write_then_swap(folder, one, other):
        if not calls:
            write(target, LATER, OLD)
        calls.append(other)
        by_names(folder, one, other)

    assert carry_out(tmp_path, swaps, exchange=write_then_swap) == {'left: changed while it was replaced': 1}
    assert target.read_bytes() == LATER and target.stat().st_ino == inode and len(calls) == 2
    assert os.listdir(target.parent) == ['2.bin']
    assert D.verify(str(tmp_path / 'log.jsonl'))['files'] == 0                 # the log says that it was put back


def test_a_file_saved_anew_just_before_the_swap_is_put_back(tmp_path):
    """As an editor saves: another file under the same name."""
    swaps, target = two_files(tmp_path)
    calls = []

    def save_then_swap(folder, one, other):
        if not calls:
            os.replace(write(tmp_path / 'saved', LATER), target)
        calls.append(other)
        by_names(folder, one, other)

    assert carry_out(tmp_path, swaps, exchange=save_then_swap) == {'left: changed while it was replaced': 1}
    assert target.read_bytes() == LATER and os.listdir(target.parent) == ['2.bin']


def test_a_change_just_after_the_swap_is_kept(tmp_path):
    swaps, target = two_files(tmp_path)

    def swap_then_write(folder, one, other):
        by_names(folder, one, other)
        write(target, LATER, OLD + 3)

    assert carry_out(tmp_path, swaps, exchange=swap_then_write)['replaced'] == 1
    assert target.read_bytes() == LATER and os.listdir(target.parent) == ['2.bin']
    assert D.verify(str(tmp_path / 'log.jsonl'))['content'] == [os.path.realpath(target)]


def test_two_changes_around_the_swap_are_both_kept_and_the_command_stops(tmp_path):
    swaps, target = two_files(tmp_path)
    calls = []

    def write_swap_write(folder, one, other):
        if not calls:
            write(target, LATER)
        by_names(folder, one, other)
        if not calls:
            write(target, BLOCK[:-1] + b'Z')
        calls.append(other)

    with pytest.raises(D.CleanupError, match='Both versions are kept'):
        carry_out(tmp_path, swaps, exchange=write_swap_write)
    assert target.read_bytes() == LATER
    other = [name for name in os.listdir(target.parent) if name != '2.bin']
    assert len(other) == 1 and (target.parent / other[0]).read_bytes().endswith(b'Z')


NOTE = 'org.example.audit'


def set_note(path, value):
    """Another program sets an attribute of the file. Neither its content nor its date changes."""
    if sys.platform == 'darwin':
        subprocess.run(['xattr', '-w', NOTE, value, str(path)], check=True)
    else:
        os.setxattr(path, f'user.{NOTE}', value.encode())


def notes(path):
    """The attributes of a file, without those that macOS adds by itself."""
    held = os.open(path, os.O_RDONLY)
    try:
        return {name.removeprefix(b'user.').decode(): value.decode() for name, value in safe_swap.attributes(held).items() if name.endswith(NOTE.encode())}
    finally:
        os.close(held)


@pytest.mark.parametrize('real', [False, True])
def test_an_attribute_that_gets_another_value_before_the_swap_is_put_back(tmp_path, real):
    """The log is written, then the value changes. The date and the content don't show it."""
    if real and not can_clone(tmp_path):
        pytest.skip('this disk can\'t share files')
    swaps, target = two_files(tmp_path)
    set_note(target, 'old')
    inode, before, calls = target.stat().st_ino, state(target), []

    def note_then_swap(folder, one, other):
        if not calls:
            assert (tmp_path / 'log.jsonl').read_text()
            set_note(target, 'new author edits')
            assert notes(target) == {NOTE: 'new author edits'}
        calls.append(other)
        (safe_swap.exchange if real else by_names)(folder, one, other)

    means = {'clone': D.clone_file, 'metadata': D.copy_metadata} if real else {}
    assert carry_out(tmp_path, swaps, exchange=note_then_swap, **means) == {'left: changed while it was replaced': 1}
    assert notes(target) == {NOTE: 'new author edits'} and target.stat().st_ino == inode and state(target) == before
    assert os.listdir(target.parent) == ['2.bin'] and len(calls) == 2
    assert D.verify(str(tmp_path / 'log.jsonl'))['files'] == 0


def test_an_attribute_that_changes_after_it_was_copied_is_left(tmp_path):
    swaps, target = two_files(tmp_path)
    set_note(target, 'old')

    def copy_then_note(path, copy):
        shutil.copystat(path, copy)
        set_note(target, 'new author edits')

    assert carry_out(tmp_path, swaps, metadata=copy_then_note) == {'left: changed since the plan': 1}
    assert notes(target) == {NOTE: 'new author edits'} and not (tmp_path / 'log.jsonl').exists()


def test_attributes_that_change_on_both_sides_of_the_swap_are_both_kept(tmp_path):
    swaps, target = two_files(tmp_path)
    calls = []

    def note_swap_note(folder, one, other):
        if not calls:
            set_note(target, 'first')
        by_names(folder, one, other)
        if not calls:
            set_note(target, 'second')
        calls.append(other)

    with pytest.raises(D.CleanupError, match='Both versions are kept'):
        carry_out(tmp_path, swaps, exchange=note_swap_note)
    other, = [name for name in os.listdir(target.parent) if name != '2.bin']
    assert notes(target) == {NOTE: 'first'} and notes(target.parent / other) == {NOTE: 'second'}


@pytest.mark.parametrize('call, counted', [(1, 'left: Input/output error'), (4, 'left: changed while it was replaced')])
def test_attributes_that_cannot_be_read_leave_the_file(tmp_path, monkeypatch, call, counted):
    """At the first look (nothing is touched), and after the swap (it is put back)."""
    swaps, target = two_files(tmp_path)
    inode, calls, real = target.stat().st_ino, [], safe_swap.attributes

    def unreadable(descriptor):
        calls.append(descriptor)
        if len(calls) == call:
            raise OSError(5, 'Input/output error')
        return real(descriptor)

    monkeypatch.setattr(safe_swap, 'attributes', unreadable)
    assert carry_out(tmp_path, swaps) == {counted: 1}
    assert target.stat().st_ino == inode and target.read_bytes() == BLOCK and os.listdir(target.parent) == ['2.bin']


@pytest.mark.skipif(sys.platform != 'darwin', reason='on Linux the access list is one of the attributes')
def test_an_access_list_that_changes_before_the_swap_is_put_back(tmp_path):
    swaps, target = two_files(tmp_path)
    inode, calls = target.stat().st_ino, []

    def restrict_then_swap(folder, one, other):
        if not calls:
            subprocess.run(['chmod', '+a', 'everyone deny execute', str(target)], check=True)
        calls.append(other)
        by_names(folder, one, other)

    assert carry_out(tmp_path, swaps, exchange=restrict_then_swap) == {'left: changed while it was replaced': 1}
    listed = subprocess.run(['ls', '-le', str(target)], capture_output=True, text=True).stdout
    assert 'deny execute' in listed and target.stat().st_ino == inode


def test_an_original_that_cannot_be_put_back_is_named_and_kept(tmp_path):
    swaps, target = two_files(tmp_path)
    calls = []

    def once(folder, one, other):
        if calls:
            raise OSError(5, 'Input/output error')
        calls.append(other)
        write(target, LATER)
        by_names(folder, one, other)

    with pytest.raises(D.CleanupError, match=r'could not be put back .*2\.bin and \.cleanup-'):
        carry_out(tmp_path, swaps, exchange=once)
    kept = [name for name in os.listdir(target.parent) if name != '2.bin']
    assert (target.parent / kept[0]).read_bytes() == LATER
    assert D.verify(str(tmp_path / 'log.jsonl'))['beside'] == [os.path.realpath(target.parent / kept[0])]


def test_a_swap_that_the_disk_refuses_changes_nothing(tmp_path):
    swaps, target = two_files(tmp_path)

    def refused(folder, one, other):
        raise OSError(45, 'Operation not supported')

    assert carry_out(tmp_path, swaps, exchange=refused) == {'left: Operation not supported': 1}
    assert target.read_bytes() == BLOCK and os.listdir(target.parent) == ['2.bin']
    assert D.verify(str(tmp_path / 'log.jsonl'))['files'] == 0


@pytest.mark.parametrize('when', ['during the copy', 'at the swap'])
def test_another_folder_put_at_the_same_path_is_left_alone(tmp_path, when):
    """The folder is moved away and another, or a link to one, takes its path."""
    swaps, target = two_files(tmp_path)
    folder, moved, elsewhere = target.parent, tmp_path / 'moved', tmp_path / 'elsewhere'
    write(elsewhere / '2.bin', LATER)
    calls = []

    def trade():
        if not calls:
            folder.rename(moved)
            folder.symlink_to(elsewhere)
        calls.append(1)

    def copy(source, path):
        if when == 'during the copy':
            trade()
        shutil.copyfile(source, path)

    def exchange(at, one, other):
        trade()
        by_names(at, one, other)

    counts = carry_out(tmp_path, swaps, copy, shutil.copystat if when == 'at the swap' else lambda path, copy: os.utime(copy, ns=(OLD, OLD)), exchange=exchange)
    assert counts['replaced'] == 0 and sum(counts.values()) == 1
    assert (elsewhere / '2.bin').read_bytes() == LATER and os.listdir(elsewhere) == ['2.bin']
    assert (moved / '2.bin').read_bytes() == BLOCK and os.listdir(moved) == ['2.bin']


# ---------------------------------------------------------------- the log

def test_the_log_is_never_a_file_that_exists_or_a_link(tmp_path):
    two_files(tmp_path)
    precious = write(tmp_path / 'precious.txt', 'mine')
    (tmp_path / 'link').symlink_to(precious)
    (tmp_path / 'nowhere').symlink_to(tmp_path / 'root' / 'new')
    os.link(precious, tmp_path / 'second')
    for name in ('precious.txt', 'link', 'nowhere', 'second'):
        with pytest.raises(safe_swap.LogError, match='must be a new file'):
            new_log(tmp_path, name)
    assert precious.read_text() == 'mine' and not (tmp_path / 'root' / 'new').exists()


def test_the_log_is_outside_the_folder_that_is_cleaned_and_what_is_left_alone(tmp_path):
    root = tmp_path / 'root'
    two_files(tmp_path)
    (tmp_path / 'way in').symlink_to(root / 'a')
    (tmp_path / 'samples').mkdir()
    for name in ('root/log', 'root/a/log', 'way in/log'):
        with pytest.raises(safe_swap.LogError, match='outside the folder'):
            new_log(tmp_path, name)
    with pytest.raises(D.CleanupError, match='protected or excluded'):
        new_log(tmp_path, 'samples/log')
    assert D.main(['clone', str(root), '--no-exclude', '--apply', '--log', str(root / 'log')]) == 2
    assert os.listdir(root / 'a') == ['1.bin'] and sorted(os.listdir(root)) == ['a', 'b'] and not os.listdir(tmp_path / 'samples')


@pytest.mark.parametrize('what', ['deleted', 'linked', 'another file'])
def test_a_log_that_is_changed_meanwhile_stops_before_the_file_is_touched(tmp_path, what):
    swaps, target = two_files(tmp_path)
    inode, log = target.stat().st_ino, tmp_path / 'log.jsonl'
    precious = write(tmp_path / 'precious.txt', 'mine')

    def meddle(source, copy):
        shutil.copyfile(source, copy)
        if what == 'linked':
            os.link(log, tmp_path / 'second')
            return
        log.unlink()
        if what == 'another file':
            log.symlink_to(precious)

    with pytest.raises(D.CleanupError, match='moved, deleted or linked'):
        carry_out(tmp_path, swaps, meddle)
    assert target.stat().st_ino == inode and os.listdir(target.parent) == ['2.bin'] and precious.read_text() == 'mine'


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
    assert os.listdir(root / 'b') == ['ʻōlelo 2.bin']
    assert D.main(['clone', str(root), '--no-exclude', '--apply', '--log', log]) == 2
    assert 'must be a new file' in capsys.readouterr().err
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
