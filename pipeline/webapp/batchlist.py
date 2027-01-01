"""webapp/batchlist.py: whether the PDFs a batch's page shows are the ones batch_api.sh would be given.

A batch the app made has two files: its record (<label>.json: each PDF's short name, fingerprint and names, which the page shows) and its list
(<label>.books.txt: each PDF's short name and path, which batch_api.sh runs). Whatever starts, sends or writes something of the batch asks
checked() first, under the batch's lock (batches.meta_lock), and goes by what it returns.

    checked(s, label, send)   Checked: the record, each PDF's path in the list, and the list's fingerprint; ValueError, in plain words, when the two
                              don't name the same PDFs. send: the short names of the PDFs that are estimated or sent, whose files must still be
                              the ones in the record
    refuse_lines(s, label, saved)      damage.Refused when a line kept for a PDF in the Trash can't go back into the list
    refuse_names(s, label)    damage.Refused when a batch saved for later has a name that no batch can use
    fits(text)                whether a file's name or a folder's path can stand in a list
    places(list_path)         each PDF's short name and path in a list, also in a damaged one
    refusal(s, label)         why the page can't offer "Start remediation" (a damage.Message, or words), or None. It reads no PDF
    fingerprint(s, label)     the list's fingerprint, '' without one: part of what a person approves
    approved_contents(s, label, found, send)    the fingerprint of the PDFs themselves, which the approval covers too
"""

import os
import re
from collections.abc import Iterable
from typing import Any, NamedTuple

from lib import booklist, damage
from lib.staffwords import PERSISTS

from . import books as BK
from . import runmeta as RM
from . import savedfiles as SF


INVISIBLE = "it holds a file name with a tab, a line break or another invisible character, which a batch can't use"
FOLDER = (
    'The app is in a folder whose name has "#", "|" or an invisible character, which a batch can\'t use. '
    f'Nothing was started. To continue, start a run for each PDF instead. {PERSISTS}'
)


def fits(text: str) -> bool:
    """Whether a file's name, or a folder's path, can stand in a batch's list, where "#" starts a comment and "|" a result name."""
    return not re.search(r'[#|]', text) and not booklist.invisible(text) and text == text.strip()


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
    except booklist.Unusable:
        raise damage.Refused(damage.batch_list(INVISIBLE)) from None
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


def refuse_lines(s: dict[str, Any], label: str, saved: dict[str, dict[str, Any]]) -> None:
    """Before PDFs come back from the Trash: damage.Refused when a line that was kept for one of them isn't one line for that PDF. saved: {short
    name: what batches.book_lines() read before the move}. It writes nothing, so ask it before anything is moved."""
    for name, kept in saved.items():
        for part, separator in (('list', ' '), ('ocr', '\t')):
            line = kept.get(part)
            if not line:
                continue
            text = line.rstrip('\r\n') if isinstance(line, str) else ''
            fits = text.startswith(name + separator) and not booklist.invisible(
                text.replace('\t', '') if part == 'ocr' else text
            )
            if not fits or booklist.invisible(name):
                raise damage.Refused(damage.batch_list(INVISIBLE if booklist.invisible(text) else damage.INVALID))


def refuse_names(s: dict[str, Any], label: str) -> None:
    """Before a batch that was saved for later comes back from the Trash with its PDFs: damage.Refused when its list or its record holds a name that a
    batch can't use. Other damage doesn't keep it in the Trash, because the batch's own page says what to do about it."""
    record_path, list_path = _paths(s, label)
    shown = SF.batch(record_path).get('books') or []
    try:
        booklist.usable([(str(book.get('name') or ''), '', '') for book in shown])
        booklist.parse(_bytes(list_path) or b'', list_path)
    except booklist.Unusable:
        raise damage.Refused(damage.batch_list(INVISIBLE)) from None
    except ValueError:
        pass


def places(list_path: str) -> list[tuple[str, str]]:
    """[(short name, the PDF's path)] of a batch's list. One that can't be used is still read line by line, so that no PDF it names is taken away."""
    data = _bytes(list_path) or b''
    try:
        return [(name, path) for name, path, _ in booklist.parse(data, list_path)]
    except ValueError:
        rows = (line.partition(' ') for line in data.decode('utf-8', errors='surrogateescape').split('\n'))
        return [(name, path) for name, _, path in rows if path and not name.startswith('#')]


def refusal(s: dict[str, Any], label: str) -> damage.Message | str | None:
    try:
        _read(s, label)
    except damage.Refused as e:
        return e.message
    except ValueError as e:
        return str(e)
    return None


def approved_contents(s: dict[str, Any], label: str, found: Checked, send: Iterable[str]) -> str:
    """The fingerprint of the PDFs as they are approved (booklist.content_fingerprint): batch_api.sh starts only with these very files, however long
    the job waits. found: checked(). Each file is read once, now and never from a cache, and what was read is both compared with the batch's record,
    for the PDFs in send, and covered by the fingerprint. Every PDF of the list has to be there, as batch_api.sh asks."""
    books, wanted = {book['name']: book for book in found.record['books']}, set(send)
    shas = []
    for name, path in found.paths.items():
        try:
            shas.append(booklist.content(path))
        except OSError:
            raise damage.Refused(damage.batch_file(books[name]['book'], not os.path.lexists(path))) from None
        if name in wanted and shas[-1] != books[name]['key']:
            raise damage.Refused(damage.batch_file(books[name]['book'], False))
    return booklist.fingerprint_of(found.paths, shas)


def checked(s: dict[str, Any], label: str, send: Iterable[str] = ()) -> Checked:
    found = _read(s, label)
    books = {book['name']: book for book in found.record['books']}
    names = [name for name in send if name in books]
    shas = BK.hashes(s, [found.paths[name] for name in names])
    for name in names:
        if shas.get(found.paths[name]) != books[name]['key']:
            raise damage.Refused(damage.batch_file(books[name]['book'], not os.path.lexists(found.paths[name])))
    return found
