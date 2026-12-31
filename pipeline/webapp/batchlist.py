"""webapp/batchlist.py: whether the PDFs a batch's page shows are the ones batch_api.sh would be given.

A batch the app made has two files: its record (<label>.json: each PDF's short name, fingerprint and names, which the page shows) and its list
(<label>.books.txt: each PDF's short name and path, which batch_api.sh runs). Whatever starts, sends or writes something of the batch asks
checked() first, under the batch's lock (batches.meta_lock), and goes by what it returns.

    checked(s, label, send)   Checked: the record, each PDF's path in the list, and the list's fingerprint; ValueError, in plain words, when the two
                              don't name the same PDFs. send: the short names of the PDFs that are estimated or sent, whose files must still be
                              the ones in the record
    refusal(s, label)         why the page can't offer "Start remediation" (a damage.Message, or words), or None. It reads no PDF
    fingerprint(s, label)     the list's fingerprint, '' without one: part of what a person approves
    approved_contents(s, label, found)      the fingerprint of the PDFs themselves, which the approval covers too
"""

import os
from collections.abc import Iterable
from typing import Any, NamedTuple

from lib import booklist, damage

from . import books as BK
from . import runmeta as RM
from . import savedfiles as SF


class Checked(NamedTuple):
    record: dict[str, Any]
    paths: dict[str, str]
    sha256: str


def _paths(s: dict[str, Any], label: str) -> tuple[str, str]:
    base = os.path.join(s['jobs'], 'batches', label)
    return f'{base}.json', f'{base}.books.txt'


def _bytes(path: str) -> bytes | None:
    try:
        with open(path, 'rb') as file:
            return file.read()
    except OSError:
        return None


def fingerprint(s: dict[str, Any], label: str) -> str:
    data = _bytes(_paths(s, label)[1])
    return '' if data is None else booklist.digest(data)


def _read(s: dict[str, Any], label: str) -> Checked:
    record_path, list_path = _paths(s, label)
    if not os.path.lexists(record_path):
        if os.path.lexists(list_path):
            raise damage.Refused(damage.batch_details(None))
        raise ValueError(RM.BATCH_NOT_FROM_APP)
    SF.refuse_batch(record_path)
    record, data = SF.batch(record_path), _bytes(list_path)
    if data is None:
        raise damage.Refused(damage.batch_list(missing=not os.path.lexists(list_path), reason=damage.UNREADABLE))
    if not data.strip():
        raise damage.Refused(damage.batch_list(damage.EMPTY))
    try:
        rows = booklist.parse(data, list_path)
    except ValueError:
        raise damage.Refused(damage.batch_list(damage.UNREADABLE)) from None
    shown = [book['name'] for book in record.get('books') or []]
    paths = {name: path for name, path, _ in rows}
    if (
        not shown
        or sorted(name for name, _, _ in rows) != sorted(shown)  # a name listed twice is one too many
        or len({os.path.realpath(path) for path in paths.values()}) != len(rows)
        or any(result != '-' for _, _, result in rows)  # the app gives none
    ):
        raise damage.Refused(damage.batch_list())
    return Checked(record, paths, booklist.digest(data))


def refusal(s: dict[str, Any], label: str) -> damage.Message | str | None:
    try:
        _read(s, label)
    except damage.Refused as e:
        return e.message
    except ValueError as e:
        return str(e)
    return None


def content_fingerprint(list_path: str) -> str:
    """The fingerprint of the PDFs that the list names, in its order: SHA-256 over "<short name><tab><SHA-256 of the file's bytes>" and a line end for
    each. Read from the files now, never from a cache."""
    rows = booklist.read(list_path)
    return booklist.digest(''.join(f'{name}\t{BK.sha_file(path)}\n' for name, path, _ in rows).encode())


def approved_contents(s: dict[str, Any], label: str, found: Checked) -> str:
    """content_fingerprint() of the batch as it is approved: batch_api.sh starts only with these very PDFs, however long the job waits. found:
    checked(), for the PDFs that are sent. Every PDF of the list has to be there, as batch_api.sh asks."""
    books = {book['name']: book['book'] for book in found.record['books']}
    for name, path in found.paths.items():
        if not os.access(path, os.R_OK):
            raise damage.Refused(damage.batch_file(books[name], not os.path.lexists(path)))
    return content_fingerprint(_paths(s, label)[1])


def checked(s: dict[str, Any], label: str, send: Iterable[str] = ()) -> Checked:
    found = _read(s, label)
    books = {book['name']: book for book in found.record['books']}
    names = [name for name in send if name in books]
    shas = BK.hashes(s, [found.paths[name] for name in names])
    for name in names:
        if shas.get(found.paths[name]) != books[name]['key']:
            raise damage.Refused(damage.batch_file(books[name]['book'], not os.path.lexists(found.paths[name])))
    return found
