"""safe_swap.py: puts an identical copy in a file's place without ever losing what another program wrote meanwhile (for disk_cleanup.py).

    Log(path, root, guard)     a new list of the replaced files: never an existing file, a link, or a file inside the folder that is cleaned
    Folder(path)               a folder held open: every step names its files through it, so another folder put at the same path is noticed
    replace(...)               the replacement itself

A plain rename over the file would delete what was there, and with it a change made a moment before. Here the copy and the file change places in one step
(macOS: renameatx_np), so the file itself is still there under the copy's name. Only once it has been read again and found as it was is it removed. Otherwise the
two change back.
"""
import ctypes
import errno
import functools
import hashlib
import json
import os
import sys
import threading
from collections.abc import Callable
from typing import Any, NamedTuple

RENAME_SWAP = 0x2                    # sys/stdio.h
ACL_EXTENDED = 0x100                 # sys/acl.h: ACL_TYPE_EXTENDED
NO_LINK = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
PLAIN = ('st_size', 'st_mtime_ns', 'st_mode', 'st_uid', 'st_gid', 'st_flags')


class LogError(Exception):
    """The list of replaced files can't be used, so nothing more is replaced."""


class Changed(Exception):
    """The file, its source or its folder is not what it was: the file stays, or is back, as another program left it."""


class NotRestored(Exception):
    """The file and the copy could not change back. Both are there: the message names them."""


def same_state(a: os.stat_result, b: os.stat_result) -> bool:
    """The same size, dates, permissions, owner and flags?"""
    return all(getattr(a, name, None) == getattr(b, name, None) for name in PLAIN)


def same_file(a: os.stat_result, b: os.stat_result) -> bool:
    """The very same file on the disk?"""
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


@functools.cache
def _system() -> ctypes.CDLL:
    """macOS's C library, with the calls that Python has no function for."""
    lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib', use_errno=True)
    lib.renameatx_np.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    lib.flistxattr.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
    lib.flistxattr.restype = ctypes.c_ssize_t
    lib.fgetxattr.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
    lib.fgetxattr.restype = ctypes.c_ssize_t
    lib.acl_get_fd_np.argtypes = [ctypes.c_int, ctypes.c_int]
    lib.acl_get_fd_np.restype = ctypes.c_void_p
    lib.acl_to_text.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.acl_to_text.restype = ctypes.c_void_p
    lib.acl_free.argtypes = [ctypes.c_void_p]
    return lib


def _failed(name: str | None = None) -> OSError:
    """The error of the last macOS call."""
    code = ctypes.get_errno()
    return OSError(code, os.strerror(code), name)


def exchange(folder: int, one: str, other: str) -> None:
    """Two files of an open folder change places in one step."""
    if sys.platform != 'darwin':
        raise OSError(0, 'two files can change places in one step only on macOS', other)
    if _system().renameatx_np(folder, os.fsencode(one), folder, os.fsencode(other), RENAME_SWAP):
        raise _failed(other)


def _whole(call: Callable[[Any, int], int]) -> bytes:
    """What a call writes into a buffer (buffer, its size) that first has to be asked how large it must be. A value that grows in between is an error."""
    size = call(None, 0)
    if size < 0:
        raise _failed()
    if size == 0:
        return b''
    buffer = ctypes.create_string_buffer(size)
    size = call(buffer, size)
    if size < 0:
        raise _failed()
    return buffer.raw[:size]


def attributes(descriptor: int) -> dict[bytes, bytes]:
    """The extended attributes of an open file, each with its value. OSError when one can't be read."""
    if sys.platform != 'darwin':                           # Python has these two on Linux only
        return {os.fsencode(name): os.getxattr(descriptor, name) for name in os.listxattr(descriptor)}
    lib = _system()
    names = _whole(lambda buffer, size: lib.flistxattr(descriptor, buffer, size, 0)).split(b'\0')
    return {name: _whole(functools.partial(_value, descriptor, name)) for name in names if name}


def _value(descriptor: int, name: bytes, buffer: Any, size: int) -> int:
    return _system().fgetxattr(descriptor, name, buffer, size, 0, 0)


def access_list(descriptor: int) -> bytes:
    """The access list of an open file as text, b'' without one. On Linux it is one of the attributes."""
    if sys.platform != 'darwin':
        return b''
    lib = _system()
    entries = lib.acl_get_fd_np(descriptor, ACL_EXTENDED)
    if not entries:
        if ctypes.get_errno() == errno.ENOENT:
            return b''
        raise _failed()
    try:
        text = lib.acl_to_text(entries, None)
        if not text:
            raise _failed()
        try:
            return ctypes.string_at(text)
        finally:
            lib.acl_free(text)
    finally:
        lib.acl_free(entries)


class Snapshot(NamedTuple):
    """An open file as it was: all that a change can touch without changing its content."""
    info: os.stat_result
    attributes: dict[bytes, bytes]
    access: bytes


def snapshot(descriptor: int) -> Snapshot:
    """The state is read last: a change during the reading shows in it. OSError when something can't be read."""
    named, access = attributes(descriptor), access_list(descriptor)
    return Snapshot(os.fstat(descriptor), named, access)


def same_snapshot(a: Snapshot, b: Snapshot) -> bool:
    return same_file(a.info, b.info) and same_state(a.info, b.info) and a.attributes == b.attributes and a.access == b.access


def digest(descriptor: int) -> str:
    """The SHA-256 of an open file, from its start."""
    os.lseek(descriptor, 0, os.SEEK_SET)
    with os.fdopen(descriptor, 'rb', closefd=False) as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


class Folder:
    """A folder held open while its files are replaced."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.at = os.open(path, NO_LINK | os.O_DIRECTORY)

    def __enter__(self) -> 'Folder':
        return self

    def __exit__(self, *exc: object) -> None:
        os.close(self.at)

    def still_there(self) -> bool:
        """Whether this very folder is still what its path leads to."""
        try:
            return os.path.realpath(self.path) == self.path and same_file(os.stat(self.path, follow_symlinks=False), os.fstat(self.at))
        except OSError:
            return False

    def info(self, name: str) -> os.stat_result:
        return os.stat(name, dir_fd=self.at, follow_symlinks=False)

    def open(self, name: str) -> int:
        return os.open(name, NO_LINK, dir_fd=self.at)

    def remove(self, name: str) -> None:
        os.unlink(name, dir_fd=self.at)

    def discard(self, name: str) -> None:
        """Removes our own copy, which has a name of its own: here, or where the path led when it was made."""
        try:
            self.remove(name)
        except FileNotFoundError:
            path = os.path.join(self.path, name)
            if os.path.lexists(path):
                os.unlink(path)


class Log:
    """The list of replaced files, one JSON object in each line, on the disk before the file it names is touched."""

    def __init__(self, path: str, root: str, allowed: Callable[[str], Any]) -> None:
        """root: the folder that is cleaned. allowed(folder): raises when a folder is protected or excluded."""
        folder = os.path.realpath(os.path.dirname(os.path.abspath(path)))
        self.path = os.path.join(folder, os.path.basename(path))
        allowed(folder)
        if _inside(folder, root):
            raise LogError(f'the log must be outside the folder that is cleaned: {path}')
        try:
            self.file = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            raise LogError(f'the log must be a new file, and this one is there already: {path}') from None
        except OSError as error:
            raise LogError(f'the log could not be made: {error}') from None
        self.lock = threading.Lock()

    def write(self, row: dict[str, Any]) -> None:
        line = (json.dumps(row) + '\n').encode('utf-8')
        with self.lock:
            now = os.fstat(self.file)
            try:
                there = os.stat(self.path, follow_symlinks=False)
            except OSError:
                there = None
            if now.st_nlink != 1 or there is None or not same_file(there, now):
                raise LogError(f'the log was moved, deleted or linked meanwhile: {self.path}')
            while line:
                line = line[os.write(self.file, line):]
            os.fsync(self.file)

    def close(self) -> bool:
        """Whether anything was written. A list that stayed empty is removed again."""
        now = os.fstat(self.file)
        os.close(self.file)
        if now.st_size:
            return True
        try:
            if same_file(os.stat(self.path, follow_symlinks=False), now):
                os.unlink(self.path)
        except OSError:
            pass                                           # moved or deleted meanwhile
        return False


def _inside(folder: str, root: str) -> bool:
    """Is this real folder the root, or in it? By the folders themselves: a path may be written in capitals too."""
    top = os.stat(root)
    while not same_file(os.stat(folder), top):
        above = os.path.dirname(folder)
        if above == folder:
            return False
        folder = above
    return True


def rows(path: str) -> list[dict[str, Any]]:
    """The files of a log that stayed replaced: one that was put back is left out."""
    kept: dict[str, dict[str, Any]] = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if 'put_back' in row:
                kept.pop(row['put_back'], None)
            else:
                kept[row['path']] = row
    return list(kept.values())


def _untouched(folder: Folder, name: str, held: int, was: Snapshot, sha256: str) -> bool:
    """Is the open file still the one of this name, with the content, the state, the attributes with their values, the access list and the single name it had?
    The content is read first, which takes longest: a change during the reading shows."""
    try:
        if digest(held) != sha256:
            return False
        named = folder.info(name)
        now = snapshot(held)
    except OSError:                                        # what can't be read is not known to be the same
        return False
    return same_file(named, now.info) and now.info.st_nlink == 1 and same_snapshot(now, was)


def replace(folder: Folder, name: str, copy: str, held: int, before: os.stat_result, sha256: str, log: Log, row: dict[str, Any],
            swap: Callable[[int, str, str], None] = exchange) -> None:
    """The copy takes the place of the file `name`, which is open as `held` and had the state `before`. Both are in `folder`, and both have this SHA-256.
    Raises Changed when the file is not as it was: it is then where it was, with whatever another program wrote to it."""
    ours = folder.open(copy)
    try:
        made, was = snapshot(ours), snapshot(held)
        # `before` is older than the copy. With the same ctime nothing was changed since, not even an attribute, so `was` is what the copy was made from
        if not folder.still_there() or was.info.st_ctime_ns != before.st_ctime_ns or not _untouched(folder, name, held, was, sha256):
            raise Changed('changed since the plan')
        log.write({**row, 'original_kept_as': copy})
        try:
            swap(folder.at, copy, name)
        except OSError:
            log.write({'put_back': row['path']})
            raise
        if _original_removed(folder, copy, held, was, made, ours, sha256):
            return
        _put_back(folder, name, copy, made, ours, sha256, swap)
        log.write({'put_back': row['path']})
        raise Changed('changed while it was replaced')
    finally:
        os.close(ours)


def _original_removed(folder: Folder, copy: str, held: int, was: Snapshot, made: Snapshot, ours: int, sha256: str) -> bool:
    """After the change of places: removes the original, now called `copy`, when it is as it was and the copy reads well. What another program writes to the file
    from here on goes to the copy, as it should."""
    try:
        damaged = digest(ours) != sha256 and same_state(os.fstat(ours), made.info)
        if damaged or not folder.still_there() or not _untouched(folder, copy, held, was, sha256):
            return False
        folder.remove(copy)
    except OSError:
        return False
    return True


def _put_back(folder: Folder, name: str, copy: str, made: Snapshot, ours: int, sha256: str, swap: Callable[[int, str, str], None]) -> None:
    """The original is `copy` now. It takes its name again, whatever was written to it. Something else that got the name meanwhile is not lost either: it stays under
    the other name, and the command stops and says so."""
    both = f'{os.path.join(folder.path, name)} and {copy} beside it'
    try:
        swap(folder.at, copy, name)
    except OSError as error:
        raise NotRestored(f'a file changed while it was replaced and could not be put back ({error.strerror or error}). Compare {both}') from None
    if not _untouched(folder, copy, ours, made, sha256):
        raise NotRestored(f'two programs wrote to a file while it was replaced. Both versions are kept. Compare {both}')
