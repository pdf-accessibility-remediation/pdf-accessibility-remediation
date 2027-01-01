"""lib/plainerrors.py: an error in words for library staff. A message never shows the error's own name ("OSError"). It says the cause only when the
system gives one that a person can act on; the technical text goes to the log.

    because(e)      ' because the disk is full', or '' when no such cause is known: it goes after "The files couldn't be moved"
    again(e)        what to do next: 'Make some space on this computer, then try again. If the problem persists, …'
    failed(what, e) the whole message, with the technical text in the log: "The correction was not saved because the disk is full. Make some space …"
    note(what, e)   only the log line: on standard error, which a job's log keeps, or where log_to() says
    log_to(write)   the app's own log, runs/.app/server.log (webapp/server.py)
"""

import errno
import sys
import traceback
from collections.abc import Callable

from lib.staffwords import PERSISTS

_CAUSES = {
    (errno.ENOSPC, errno.EDQUOT): ('the disk is full', 'Make some space on this computer, then try again.'),
    (errno.EACCES, errno.EPERM, errno.EROFS): ("the app doesn't have permission to change a file or folder", ''),
    (errno.EBUSY, errno.ETXTBSY): ('a file is in use', 'Close the file wherever it is open, then try again.'),
    (errno.ENOENT,): ('a file or folder is missing', ''),
    (errno.EEXIST, errno.ENOTEMPTY): ('another file or folder already has that name', ''),
}


def _to_stderr(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


_write: Callable[[str], None] = _to_stderr


def log_to(write: Callable[[str], None]) -> None:
    global _write
    _write = write


def _known(e: BaseException | None) -> tuple[str, str]:
    number = e.errno if isinstance(e, OSError) else None
    return next((words for numbers, words in _CAUSES.items() if number in numbers), ('', ''))


def because(e: BaseException | None) -> str:
    cause = _known(e)[0]
    return f' because {cause}' if cause else ''


def again(e: BaseException | None = None) -> str:
    return f'{_known(e)[1] or "Try again."} {PERSISTS}'


def note(what: str, e: BaseException) -> None:
    where = '' if isinstance(e, OSError) else '\n' + ''.join(traceback.format_exception(e)).rstrip()
    line = f'note: {what} ({type(e).__name__}: {e}){where}'
    for write in (
        _write,
        _to_stderr,
    ):  # neither can be written on a full disk: the message to the person still goes out
        try:
            return write(line)
        except OSError:
            pass


def failed(what: str, e: BaseException) -> str:
    note(what, e)
    return f'{what}{because(e)}. {again(e)}'
