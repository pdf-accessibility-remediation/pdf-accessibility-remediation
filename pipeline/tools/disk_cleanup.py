"""disk_cleanup.py: how much disk old runs take, and how to give some of it back without deleting anything. Free, macOS (APFS).

    python3 tools/disk_cleanup.py scan ROOT                               which folders are large
    python3 tools/disk_cleanup.py reply-check FOLDER ... --kept ROOT ...  before you delete a folder: is each AI reply in it kept elsewhere?
    python3 tools/disk_cleanup.py clone ROOT                              what sharing identical files would give back (changes nothing)
    python3 tools/disk_cleanup.py clone ROOT --apply --log LOG            do it
    python3 tools/disk_cleanup.py verify LOG                              read every replaced file again

clone makes identical files share their disk space, as `cp -c` does, but never falls back to an ordinary copy. Every path keeps
its bytes, modification date, permissions and extended attributes. The SHA-256 is checked before the copy, on the copy, and after the
file is replaced. A file that another program changes meanwhile is put back with the change (safe_swap.py). LOG must be a new file
outside ROOT. Nothing here deletes a file of yours: to delete a folder stays your own step.

Never entered: folders named in PROTECTED, links, other disks, and what you exclude. Say what to leave alone with --exclude PATH
(may be repeated), or once and for all in a file named .cleanup-exclude in ROOT or a folder above it: one path per line,
relative to that file. Without either, every command that reads folders stops, unless you add --no-exclude.
Files open in a program are never replaced. When the open files can't be listed, clone --apply stops.
"""
import argparse
import collections
import ctypes
import functools
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from typing import Any, NamedTuple

if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools import safe_swap

PROTECTED = frozenset({'samples', 'holdouts', 'coordination', '.git', 'uploads', 'release'})
EXCLUDE_FILE = '.cleanup-exclude'
MIN_SIZE, MAX_SIZE = 64 * 1024, 2 * 1024 * 1024
# Files that may hold an AI reply, a decision, a cost or a release record, by name.
REPLY_NAME = re.compile(r'(reply|response|language.*\.json|passes.*\.json|decision|cost|spend|ledger|receipt|manual_check|shipped|release|'
                        r'record\.json$|run\.json$|\.meta\.json$|figures.*\.json|alt.*\.json|approv|hand_?edit)', re.I)
REPLY_KEY = re.compile(r'(reply|response|raw|content|answer)', re.I)
REPLY_MIN = 200  # characters: a shorter text in a JSON file is a label, not a reply
NOT_REPLACED = (stat.UF_IMMUTABLE | stat.UF_APPEND | stat.SF_IMMUTABLE | stat.SF_APPEND | stat.UF_COMPRESSED
                | 0x40000000)  # the last: SF_DATALESS, a file whose content is only in iCloud


class CleanupError(Exception):
    """The command stopped before, or instead of, changing anything."""


class File(NamedTuple):
    """A regular file as the walk met it."""
    path: str
    size: int
    allocated: int
    links: int
    inode: int
    flags: int


class Swap(NamedTuple):
    """A planned replacement: `path` becomes a clone of `source`, whose bytes are the same."""
    sha256: str
    source: str
    path: str
    size: int
    own: int


# ---------------------------------------------------------------- what is never entered

class Guard:
    """Which folders and files the walk leaves out, decided before they are opened."""

    def __init__(self, excluded: list[str]) -> None:
        self.paths = set()
        self.ids = set()
        for path in excluded:
            try:
                info = os.stat(path)
            except OSError:
                raise CleanupError(f'the excluded path does not exist: {path}') from None
            self.paths.add(os.path.realpath(path))
            self.ids.add((info.st_dev, info.st_ino))

    def skips(self, entry: os.DirEntry) -> bool:
        """Is this entry protected by its name, excluded, or a link?"""
        if entry.name.lower() in PROTECTED or entry.is_symlink() or entry.path in self.paths:
            return True
        if not self.ids:
            return False
        info = entry.stat(follow_symlinks=False)
        return (info.st_dev, info.st_ino) in self.ids

    def root(self, path: str) -> str:
        """The real path of a folder to walk. Stops when it is, or is inside, something left out."""
        real = os.path.realpath(path)
        if not os.path.isdir(real):
            raise CleanupError(f'no such folder: {path}')
        step = real
        while True:
            info = os.stat(step)
            if os.path.basename(step).lower() in PROTECTED or step in self.paths or (info.st_dev, info.st_ino) in self.ids:
                raise CleanupError(f'this folder is protected or excluded: {path}')
            parent = os.path.dirname(step)
            if parent == step:
                return real
            step = parent


def exclude_files(roots: list[str]) -> list[str]:
    """The .cleanup-exclude files in these folders and in the folders above them."""
    found = []
    for root in roots:
        step = os.path.realpath(root)
        while True:
            path = os.path.join(step, EXCLUDE_FILE)
            if os.path.isfile(path) and path not in found:
                found.append(path)
            parent = os.path.dirname(step)
            if parent == step:
                break
            step = parent
    return found


def read_exclude_file(path: str) -> list[str]:
    """The paths in an exclude file, relative to its folder. Empty lines and lines that start with # are left out."""
    with open(path, encoding='utf-8') as f:
        lines = [line.strip() for line in f]
    return [os.path.join(os.path.dirname(path), line) for line in lines if line and not line.startswith('#')]


def make_guard(roots: list[str], exclude: list[str], no_exclude: bool = False) -> Guard:
    """The guard for these folders. Stops when nobody said what to leave alone."""
    excluded = list(exclude)
    for path in exclude_files(roots):
        excluded += read_exclude_file(path)
    if not excluded and not no_exclude:
        raise CleanupError(f'say what to leave alone with --exclude PATH or a {EXCLUDE_FILE} file, or add --no-exclude')
    return Guard(excluded)


def walk(root: str, guard: Guard, also_skip: frozenset[str] = frozenset(), problems: list[str] | None = None,
         left_out: list[str] | None = None) -> Iterator[File]:
    """Every regular file under root that the guard lets through. Links are not followed, and other disks not entered.
    problems collects the folders that can't be read, left_out what was not opened (links aside)."""
    device = os.stat(root).st_dev
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            with os.scandir(folder) as listing:
                entries = sorted(listing, key=lambda entry: entry.name)
        except OSError:
            if problems is not None:
                problems.append(folder)
            continue
        for entry in entries:
            if entry.path in also_skip:
                continue
            info = entry.stat(follow_symlinks=False)
            if guard.skips(entry) or info.st_dev != device:
                if left_out is not None and not entry.is_symlink():
                    left_out.append(entry.path)
                continue
            if stat.S_ISDIR(info.st_mode):
                stack.append(entry.path)
            elif stat.S_ISREG(info.st_mode):
                yield File(entry.path, info.st_size, info.st_blocks * 512, info.st_nlink, info.st_ino, getattr(info, 'st_flags', 0))


# ---------------------------------------------------------------- macOS calls

@functools.cache
def system() -> ctypes.CDLL:
    """macOS's C library, loaded when first needed: the checks and the tests also run on Linux."""
    if sys.platform != 'darwin':
        raise CleanupError('files can share their disk space only on macOS (APFS)')
    lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
    lib.clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
    lib.copyfile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
    lib.getattrlist.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32]
    lib.listxattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
    lib.listxattr.restype = ctypes.c_ssize_t
    lib.removexattr.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    return lib


def failed(path: str) -> OSError:
    """The error of the last macOS call."""
    code = ctypes.get_errno()
    return OSError(code, os.strerror(code), path)


def own_bytes(path: str) -> int | None:
    """The bytes on disk that this file shares with no other (0: already a clone), or None where that can't be read."""
    if sys.platform != 'darwin':
        return None
    returned, private = 0x80000000, 0x8  # ATTR_CMN_RETURNED_ATTRS, ATTR_CMNEXT_PRIVATESIZE
    wanted = ctypes.create_string_buffer(struct.pack('=HHIIIII', 5, 0, returned, 0, 0, 0, private))
    answer = ctypes.create_string_buffer(64)
    if system().getattrlist(os.fsencode(path), wanted, answer, len(answer), 0x1 | 0x20):  # no links followed, extended attributes
        return None
    fields = struct.unpack_from('=I5Iq', answer.raw)
    return fields[6] if fields[5] & private else None


def attributes(path: str) -> list[bytes]:
    """The names of a file's extended attributes."""
    name = os.fsencode(path)
    size = system().listxattr(name, None, 0, 1)
    if size < 0:
        raise failed(path)
    if size == 0:
        return []
    names = ctypes.create_string_buffer(size)
    size = system().listxattr(name, names, size, 1)
    if size < 0:
        raise failed(path)
    return sorted(part for part in names.raw[:size].split(b'\0') if part)


def clone_file(source: str, copy: str) -> None:
    """A new file that shares its disk space with source. Fails where the disk can't do that."""
    if system().clonefile(os.fsencode(source), os.fsencode(copy), 1):
        raise failed(copy)


def copy_metadata(path: str, copy: str) -> None:
    """Gives copy the access list, attributes, permissions and dates of path, and none of its own attributes."""
    os.chmod(copy, 0o600)
    for name in attributes(copy):
        if system().removexattr(os.fsencode(copy), name, 1):
            raise failed(copy)
    if system().copyfile(os.fsencode(path), os.fsencode(copy), None, 0x1 | 0x2 | 0x4):  # access list, stat, extended attributes
        raise failed(copy)
    info = os.lstat(path)
    os.chmod(copy, stat.S_IMODE(info.st_mode))
    os.utime(copy, ns=(info.st_atime_ns, info.st_mtime_ns))
    if attributes(copy) != attributes(path):
        raise OSError(0, 'the extended attributes could not be copied', path)


def open_inodes() -> set[int]:
    """The inode numbers of the files open in your programs, on any disk. Stops when they can't be listed."""
    try:
        listed = subprocess.run(['lsof', '-nP', '-Fi'], capture_output=True, text=True, errors='replace').stdout
    except OSError as error:
        raise CleanupError(f'the open files could not be listed: {error}') from None
    found = {int(line[1:]) for line in listed.splitlines() if line[:1] == 'i' and line[1:].isdigit()}
    if not found:  # this Python has files open itself, so an empty list is a failure (lsof's exit code says little)
        raise CleanupError('the open files could not be listed')
    return found


# ---------------------------------------------------------------- scan

def sha256_file(path: str) -> str | None:
    """The SHA-256 of a file, or None when it can't be read."""
    try:
        with open(path, 'rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()
    except OSError:
        return None


def scan(root: str, guard: Guard) -> dict[str, Any]:
    """The size of root's own subfolders: files, bytes on disk, and the bytes shared with no other file."""
    real = guard.root(root)
    problems: list[str] = []
    folders: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for file in walk(real, guard, problems=problems):
        inside = os.path.relpath(file.path, real).split(os.sep)
        own = own_bytes(file.path)
        count = folders[inside[0] if len(inside) > 1 else '(files in the folder itself)']
        count['files'] += 1
        count['allocated'] += file.allocated
        count['own'] += file.allocated if own is None else own
    return {'folders': dict(folders), 'unreadable': problems}


# ---------------------------------------------------------------- reply-check

def text_hash(text: str) -> str:
    """The SHA-256 of a text without the white space around it."""
    return hashlib.sha256(text.strip().encode('utf-8', 'surrogatepass')).hexdigest()


def reply_texts(value: Any, key: str = '') -> Iterator[str]:
    """The long texts under a key such as raw_reply, content or answer, anywhere in a JSON value."""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from reply_texts(inner, str(name))
    elif isinstance(value, list):
        for inner in value:
            yield from reply_texts(inner, key)
    elif isinstance(value, str) and len(value) > REPLY_MIN and REPLY_KEY.search(key) and not value.startswith('/'):
        yield value


def replies_in(path: str) -> list[str] | None:
    """The hashes of the reply texts a file holds: the texts in a JSON or JSON Lines file, or a text file as a whole. None when the
    file can't be read."""
    try:
        with open(path, encoding='utf-8') as f:
            text = f.read()
        if path.endswith('.json'):
            return [text_hash(reply) for reply in reply_texts(json.loads(text))]
        if path.endswith('.jsonl'):
            return [text_hash(reply) for line in text.splitlines() if line.strip() for reply in reply_texts(json.loads(line))]
        return [text_hash(text)]
    except (OSError, ValueError, RecursionError):
        return None


def may_hold_reply(path: str) -> bool:
    """Is this a text or JSON file whose reply texts are worth reading?"""
    return path.endswith(('.json', '.jsonl')) or (path.endswith('.txt') and 'reply' in os.path.basename(path).lower())


def hashes(paths: list[str], jobs: int) -> dict[str, str | None]:
    """{path: SHA-256}, several at a time."""
    with ThreadPoolExecutor(max(1, jobs)) as pool:
        return dict(zip(paths, pool.map(sha256_file, paths)))


def replies(paths: list[str], jobs: int) -> dict[str, list[str] | None]:
    """{path: the hashes of its reply texts}, with several processes for a long list."""
    if jobs <= 1 or len(paths) < 200:
        return {path: replies_in(path) for path in paths}
    with ProcessPoolExecutor(jobs) as pool:
        return dict(zip(paths, pool.map(replies_in, paths, chunksize=32)))


def reply_check(folders: list[str], kept: list[str], guard: Guard, jobs: int = 4) -> dict[str, Any]:
    """What would be lost with these folders: named files without an identical copy, and reply texts found nowhere else, among
    the kept folders. What can't be read, and what is protected or excluded and so was not opened, is listed too."""
    going = [guard.root(folder) for folder in folders]
    roots = [guard.root(folder) for folder in kept]
    for root in roots:
        if any(root == folder or root.startswith(folder + os.sep) for folder in going):
            raise CleanupError(f'a kept folder is inside a folder to delete: {root}')
    unreadable: list[str] = []
    not_checked: list[str] = []
    leaving = {file.path: file for folder in going for file in walk(folder, guard, problems=unreadable, left_out=not_checked)}
    staying = {file.path: file for root in roots for file in walk(root, guard, also_skip=frozenset(going))}
    named = [path for path, file in leaving.items() if REPLY_NAME.search(os.path.basename(path)) and file.size > 2]
    sizes = {leaving[path].size for path in named}
    same_size = [path for path, file in staying.items() if file.size in sizes]
    digests = hashes(named + same_size, jobs)
    have = {digests[path] for path in same_size} - {None}
    inside = replies([path for path in leaving if may_hold_reply(path)], jobs)
    texts = {text for found in replies([path for path in staying if may_hold_reply(path)], jobs).values() for text in found or []}
    unreadable += [path for path, found in inside.items() if found is None and path not in set(named)]
    files = []
    for path in named:
        plain_reply = path.endswith('.txt') and inside.get(path) and set(inside[path]) <= texts
        if digests[path] not in have and not plain_reply:
            files.append(path)
    lost_texts = sorted(path for path, found in inside.items() if set(found or []) - texts and not path.endswith('.txt'))
    return {'files': sorted(files), 'texts': lost_texts, 'unreadable': unreadable, 'not_checked': sorted(not_checked),
            'checked': len(named), 'kept': len(staying)}


# ---------------------------------------------------------------- clone

def plan_clones(root: str, guard: Guard, smallest: int = MIN_SIZE, largest: int = MAX_SIZE, jobs: int = 4,
                own: Callable[[str], int | None] = own_bytes) -> list[Swap]:
    """The files that can share the disk space of an identical one. Reads files, changes nothing."""
    by_size = collections.defaultdict(list)
    for file in walk(guard.root(root), guard):
        if smallest <= file.size <= largest and file.links == 1 and not file.flags & NOT_REPLACED:
            by_size[file.size].append(file)
    groups = []
    for files in by_size.values():
        if len(files) > 1:
            with_own = [(file, own(file.path)) for file in files]
            if any(size != 0 for _, size in with_own):
                groups.append([(file, file.allocated if size is None else size) for file, size in with_own])
    digests = hashes([file.path for group in groups for file, _ in group], jobs)
    swaps = []
    for group in groups:
        same = collections.defaultdict(list)
        for file, size in group:
            if digests[file.path]:
                same[digests[file.path]].append((file, size))
        for digest, files in same.items():
            files.sort(key=lambda pair: (pair[1] > 0, pair[0].path))  # the source: a file that is shared already, if there is one
            source = files[0][0]
            swaps += [Swap(digest, source.path, file.path, file.size, size) for file, size in files[1:] if size > 0]
    return swaps


def is_whole(path: str, sha256: str) -> bool:
    """Is this path itself, through no link, a regular file with a single name and this content?"""
    info = os.lstat(path)
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and os.path.realpath(path) == path and sha256_file(path) == sha256


class Cloner:
    """Carries out a plan, and writes each replacement to a log before it is made (safe_swap.py)."""

    def __init__(self, guard: Guard, busy: set[int], log: safe_swap.Log, clone: Callable[[str, str], None] = clone_file,
                 metadata: Callable[[str, str], None] = copy_metadata,
                 exchange: Callable[[int, str, str], None] = safe_swap.exchange) -> None:
        self.guard, self.busy, self.log = guard, busy, log
        self.clone, self.metadata, self.exchange = clone, metadata, exchange
        self.lock, self.stop = threading.Lock(), threading.Event()
        self.counts: collections.Counter = collections.Counter()

    def count(self, what: str, number: int = 1) -> None:
        """Adds to a count, from any thread."""
        with self.lock:
            self.counts[what] += number

    def replace(self, swap: Swap) -> None:
        """Replaces one file by a clone of its identical source, or leaves it as it is."""
        path, name = os.path.split(swap.path)
        self.guard.root(path)
        with safe_swap.Folder(path) as folder:
            before = folder.info(name)
            if before.st_ino in self.busy:
                self.count('left: open in a program')
                return
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or os.path.realpath(swap.path) != swap.path:
                self.count('left: a link')
                return
            if not is_whole(swap.source, swap.sha256):
                self.count('left: changed since the plan')
                return
            held = folder.open(name)
            try:
                self.exchanged(swap, folder, name, held)
            finally:
                os.close(held)
        self.count('replaced')
        self.count('bytes', swap.own)

    def exchanged(self, swap: Swap, folder: safe_swap.Folder, name: str, held: int) -> None:
        """Makes the clone beside the open file and lets the two change places. The folder keeps its date, and the clone never stays behind."""
        before, folder_before = os.fstat(held), os.fstat(folder.at)
        copy = f'.cleanup-{uuid.uuid4().hex}.tmp'
        full = os.path.join(folder.path, copy)
        keep = False
        try:
            self.clone(swap.source, full)
            self.metadata(swap.path, full)
            if sha256_file(full) != swap.sha256 or not safe_swap.same_state(os.lstat(full), before):
                raise safe_swap.Changed('the copy was not the same')
            row = {'sha256': swap.sha256, 'source': swap.source, 'path': swap.path, 'size': swap.size, 'mtime_ns': before.st_mtime_ns}
            safe_swap.replace(folder, name, copy, held, before, swap.sha256, self.log, row, self.exchange)
        except safe_swap.NotRestored:
            keep = True                                    # the name of the clone now holds something that is nowhere else
            raise
        finally:
            if not keep:
                folder.discard(copy)
            os.utime(folder.at, ns=(folder_before.st_atime_ns, folder_before.st_mtime_ns))

    def folder(self, swaps: list[Swap]) -> None:
        """The files of one folder, one after the other, so that the folder's own date can be put back."""
        for swap in swaps:
            if self.stop.is_set():
                return
            try:
                self.replace(swap)
            except safe_swap.Changed as why:
                self.count(f'left: {why}')
            except OSError as error:
                self.count(f'left: {error.strerror or error}')
            except (safe_swap.LogError, safe_swap.NotRestored) as error:
                self.stop.set()
                raise CleanupError(str(error)) from None

    def run(self, swaps: list[Swap], jobs: int = 4) -> collections.Counter:
        """The whole plan, several folders at a time."""
        folders = collections.defaultdict(list)
        for swap in swaps:
            folders[os.path.dirname(swap.path)].append(swap)
        with ThreadPoolExecutor(max(1, jobs)) as pool:
            for done in [pool.submit(self.folder, mine) for mine in folders.values()]:
                done.result()
        return self.counts


def verify(log: str, jobs: int = 4) -> dict[str, Any]:
    """Reads every file of a log again: is it still there, with the logged content and date? Is an original still beside it, because the command was cut short?"""
    rows = safe_swap.rows(log)
    digests = hashes([row['path'] for row in rows], jobs)
    read = [row for row in rows if digests[row['path']]]
    beside = [os.path.join(os.path.dirname(row['path']), row['original_kept_as']) for row in rows if 'original_kept_as' in row]
    return {
        'beside': sorted(path for path in beside if os.path.lexists(path)),
        'files': len(rows),
        'gone': sorted(row['path'] for row in rows if not digests[row['path']]),
        'content': sorted(row['path'] for row in read if digests[row['path']] != row['sha256']),
        'dates': sorted(row['path'] for row in read if os.lstat(row['path']).st_mtime_ns != row['mtime_ns']),
    }


# ---------------------------------------------------------------- the command line

def size_text(count: int) -> str:
    """'1.25 GiB' or '340.0 MiB'."""
    return f'{count / 2 ** 30:,.2f} GiB' if count >= 2 ** 30 else f'{count / 2 ** 20:,.1f} MiB'


def show_paths(title: str, paths: list[str], most: int = 20) -> None:
    """A titled list of paths, cut after `most`. Nothing when there are none."""
    if not paths:
        return
    print(f'{title}: {len(paths):,}')
    for path in paths[:most]:
        print(f'  {path}')
    if len(paths) > most:
        print(f'  … and {len(paths) - most:,} more')


def do_scan(args: argparse.Namespace) -> int:
    """scan"""
    found = scan(args.root, make_guard([args.root], args.exclude, args.no_exclude))
    print(f'{"on disk":>12} {"not shared":>12} {"files":>10}  folder')
    for name, count in sorted(found['folders'].items(), key=lambda pair: -pair[1]['allocated'])[:args.top]:
        print(f'{size_text(count["allocated"]):>12} {size_text(count["own"]):>12} {count["files"]:>10,}  {name}')
    show_paths('could not be read', found['unreadable'])
    print(f'free on this disk: {size_text(shutil.disk_usage(args.root).free)}')
    return 0


def do_reply_check(args: argparse.Namespace) -> int:
    """reply-check"""
    guard = make_guard(args.folders + args.kept, args.exclude, args.no_exclude)
    found = reply_check(args.folders, args.kept, guard, args.jobs)
    print(f'{found["checked"]:,} files checked against {found["kept"]:,} kept files')
    show_paths('no identical copy is kept', found['files'], args.top)
    show_paths('holds a reply text that is kept nowhere else', found['texts'], args.top)
    show_paths('could not be read', found['unreadable'], args.top)
    show_paths('not checked, because it is protected or excluded', found['not_checked'], args.top)
    lost = bool(found['files'] or found['texts'] or found['unreadable'] or found['not_checked'])
    print('Do not delete these folders yet.' if lost else 'Every reply in these folders is also kept elsewhere.')
    return 1 if lost else 0


def do_clone(args: argparse.Namespace) -> int:
    """clone"""
    if args.apply and not args.log:
        raise CleanupError('--apply needs --log FILE, the list that verify reads')
    guard = make_guard([args.root], args.exclude, args.no_exclude)
    guard.root(args.root)
    try:
        log = safe_swap.Log(args.log, args.root, guard.root) if args.apply else None
    except safe_swap.LogError as error:
        raise CleanupError(str(error)) from None
    written = False
    try:
        swaps = plan_clones(args.root, guard, args.min_size, args.max_size, args.jobs)[:args.limit]
        print(f'{len(swaps):,} files can share an identical one: at most {size_text(sum(swap.own for swap in swaps))}')
        if log is None:
            print('Nothing was changed. Add --apply --log FILE to do it.')
            return 0
        counts = Cloner(guard, open_inodes(), log).run(swaps, args.jobs)
    finally:
        if log is not None:
            written = log.close()
    print(f'{counts.pop("replaced", 0):,} files replaced, at most {size_text(counts.pop("bytes", 0))}')
    for what, number in sorted(counts.items()):
        print(f'  {what}: {number:,}')
    return show_verified(verify(log.path, args.jobs)) if written else 0


def do_verify(args: argparse.Namespace) -> int:
    """verify"""
    if not os.path.isfile(args.log):
        raise CleanupError(f'no such log: {args.log}')
    return show_verified(verify(args.log, args.jobs))


def show_verified(found: dict[str, Any]) -> int:
    """Prints what verify found: 0 when every file is as it was."""
    print(f'{found["files"]:,} replaced files read again: {len(found["content"]):,} differ in content, {len(found["dates"]):,} in date')
    show_paths('no longer there', found['gone'])
    show_paths('content differs', found['content'])
    show_paths('date differs', found['dates'])
    show_paths('the original is still there under another name: compare it with the file before you delete either', found['beside'])
    return 1 if found['gone'] or found['content'] or found['dates'] or found['beside'] else 0


def parser() -> argparse.ArgumentParser:
    """The command line's options."""
    main_parser = argparse.ArgumentParser(description='Disk space of old runs: sizes, a check of the AI replies, and shared copies.')
    commands = main_parser.add_subparsers(dest='command', required=True)
    reads = argparse.ArgumentParser(add_help=False)
    reads.add_argument('--exclude', action='append', default=[], metavar='PATH', help='never enter this path (may be repeated)')
    reads.add_argument('--no-exclude', action='store_true', help=f'there is nothing to leave alone but the protected folders ({", ".join(sorted(PROTECTED))})')
    speed = argparse.ArgumentParser(add_help=False)
    speed.add_argument('--jobs', type=int, default=4, help='files read at a time')

    one = commands.add_parser('scan', parents=[reads], help='the size of each folder in ROOT')
    one.add_argument('root')
    one.add_argument('--top', type=int, default=30, help='folders shown')
    one.set_defaults(work=do_scan)

    two = commands.add_parser('reply-check', parents=[reads, speed], help='is each AI reply in these folders kept elsewhere?')
    two.add_argument('folders', nargs='+', metavar='FOLDER')
    two.add_argument('--kept', action='append', required=True, metavar='ROOT', help='where to look for the copies (may be repeated)')
    two.add_argument('--top', type=int, default=20, help='paths shown in each list')
    two.set_defaults(work=do_reply_check)

    three = commands.add_parser('clone', parents=[reads, speed], help='let identical files share their disk space')
    three.add_argument('root')
    how = three.add_mutually_exclusive_group()
    how.add_argument('--dry-run', action='store_true', help='only say what would be done (this is the default)')
    how.add_argument('--apply', action='store_true', help='replace the files')
    three.add_argument('--log', metavar='FILE', help='a new file outside ROOT for the list of replaced files')
    three.add_argument('--min-size', type=int, default=MIN_SIZE, help='bytes')
    three.add_argument('--max-size', type=int, default=MAX_SIZE, help='bytes')
    three.add_argument('--limit', type=int, help='only the first so many files, for a trial')
    three.set_defaults(work=do_clone)

    four = commands.add_parser('verify', parents=[speed], help='read the replaced files of a log again')
    four.add_argument('log')
    four.set_defaults(work=do_verify)
    return main_parser


def main(argv: list[str] | None = None) -> int:
    """Runs one command. 0: done, 1: something is wrong, 2: stopped, and the message says why."""
    args = parser().parse_args(argv)
    try:
        return args.work(args)
    except CleanupError as error:
        print(f'disk_cleanup.py: {error}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
