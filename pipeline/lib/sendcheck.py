"""lib/sendcheck.py: what is checked again right before anything is sent to the AI service. A job can wait for hours, and so can a question, and
meanwhile the PDF can be replaced or a file of its batch can be damaged. Both can happen between two requests of a step too, so every script that sends
sets up a gate, and no request goes out that didn't pass it (lib/aisend.py post). run_api.sh asks at its start too, before it writes anything.

    arm(gate)                     before a script's first request: ends it when nothing may be sent, and from then on each request asks the gate
    step(R, A, pdf)               the gate of decide.py, read_pages.py and name_languages.py
    Gate(R, changed, files)       any other: changed() is one of the functions below, files are those it reads

    other_pdf(src, approved, R, A)   why the PDF isn't the one that was approved, in words for a person, or None. R: the run folder once its audit is
                                  there, so that the request, which is made from the audit, is about the approved bytes too. A: the audit's folder,
                                  when a step was given one
    approved_pdfs(books, approved, B)   the same for all the PDFs of a batch, before batch_api.sh starts any
    hand_edit(R, approved, asks)  the same for the AI's check of a hand edit: its edited copy, and the reviewer's requests when it has any
    batch_costs(R)                why nothing may be sent for this PDF while a part of what its batch has cost can't be read, or None. None too
                                  for a run that isn't in a batch
    own_costs(R)                  the same for what the PDF itself has cost

    python3 -m lib.sendcheck pdf <PDF> <SHA-256>              other_pdf() of the file alone, before anything is written
    python3 -m lib.sendcheck send <run folder> <PDF> [SHA-256]     both, right before a request. Each exits with the reason
"""

import os
import re
import sys
import threading
import time
from collections.abc import Callable

from lib import aisend, booklist, costread, costs, damage, savedreply
from lib.staffwords import PERSISTS

# every file with costs is replaced whole, but one of them can be gone between two looks at it (a step's file once the record has it)
TRIES = 6
WAIT = 0.5  # seconds
COST_FILES = (costread.RECORD, *(source.file for source in costread.SOURCES))
NO_MORE = 'stopped: no more AI requests are sent.'  # a refusal after the first request (webapp/failures.py)
NOTHING_SENT = re.compile(r'Nothing was sent(?: for it)?\.')
OTHER_REQUEST = f'changed after the cost was approved. Nothing was sent. To continue, get a new estimate and start again. {PERSISTS}'


def other_pdf(src: str, approved: str, R: str | None = None, A: str | None = None) -> str | None:
    why = f'{os.path.basename(src)} changed after it was approved'
    steps = f'To continue, put the approved file back and start again, or start a new run of this PDF. {PERSISTS}'
    if not os.path.isfile(src):
        return f'no such PDF: {src}. Nothing was sent for it. {steps}'
    if booklist.content(src) != approved:
        return f'{why}. Nothing was sent for it. {steps}'
    if R and not savedreply.audited(R, approved, A):
        return f'{why}: another file was in its place when it was checked. Nothing was sent for it. {steps}'
    return None


def approved_pdfs(books: list[tuple[str, str]], approved: str, B: str) -> list[str]:
    """The SHA-256 of each PDF of a batch, [(short name, path)], when together they are the approved ones (booklist.content_fingerprint). ValueError
    in words for a person when they aren't. It names those that the batch's own folder B knows as another file, from their estimate."""
    names = [name for name, _ in books]
    shas = [booklist.content(path) for _, path in books]
    if booklist.fingerprint_of(names, shas) == approved:
        return shas
    known = [savedreply.original_of(os.path.join(B, name)) for name in names]
    other = [f'"{name}"' for name, sha, first in zip(names, shas, known) if first and first != sha]
    which = f'the PDF of {", ".join(other)}' if other else 'a PDF of this batch'
    raise ValueError(
        f'refused: {which} changed after it was approved. Nothing was started or changed. To continue, put the approved file back and start the batch '
        f'again from its page, or upload its PDFs again and start a new batch. {PERSISTS}'
    )


def hand_edit(
    R: str, approved: str, asks: str | None = None, content: Callable[[str], str | None] = booklist.content
) -> str | None:
    """approved, asks: the SHA-256 of the edited copy and of the file with the requests (hecheck.ASKS_FILE; None: the check has none).
    content: how the copy's SHA-256 is read (the app's dispatcher keeps those it knows)."""
    from lib import hecheck

    copy, requests = hecheck.edited_copy(R), os.path.join(R, hecheck.ASKS_FILE)
    again = f'Nothing was sent for it. To continue, bring your edited PDF back again from the run it was made from. {PERSISTS}'
    if not os.path.isfile(copy):
        return f'the edited PDF is no longer in its place. {again}'
    if content(copy) != approved:
        return f'the edited PDF changed after the cost was approved. {again}'
    if asks and (not os.path.isfile(requests) or booklist.content(requests) != asks):
        return f'the requests {OTHER_REQUEST}'
    return None


def _mark(path: str) -> tuple[int, ...] | None:
    """What changes with a file or a folder; None when it isn't there. The inode's own time changes too when a program puts the others back."""
    try:
        s = os.stat(path)
    except OSError:
        return None
    return s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


class Gate:
    """Whether an AI request of this run may go out now. Called right before each one (lib/aisend.py post), from every worker. The answer stays no
    once it was no: the requests that wait behind it end at once.

    The PDF is read once, and again only when its file looks another. So are the files with costs: only a run that was whole is remembered."""

    def __init__(self, R: str, changed: Callable[[], str | None] = lambda: None, files: tuple[str, ...] = ()) -> None:
        """changed(): why the PDF isn't the approved one, from its bytes, or None. files: those it reads."""
        self.R, self.changed, self.files = R, changed, files
        self.seen: list[tuple[int, ...] | None] | None = None
        self.whole: dict[str, list[tuple[int, ...] | None]] = {}
        self.why = ''
        self.lock = threading.Lock()

    def _pdf(self) -> str | None:
        marks = [_mark(path) for path in self.files]
        if marks == self.seen:
            return None
        why = self.changed()
        if not why and marks == [
            _mark(path) for path in self.files
        ]:  # else it was written meanwhile, and is read again next time
            self.seen = marks
        return why

    def _unreadable(self, R: str) -> bool:
        marks = [_mark(path) for path in (R, *(os.path.join(R, name) for name in COST_FILES))]
        if self.whole.get(R) == marks:
            return False
        lost = costread.unreadable(R)
        if not lost:
            self.whole[R] = marks
        return lost

    def _costs(self) -> str | None:
        return own_costs(self.R, self._unreadable) or batch_costs(self.R, self._unreadable)

    def first(self) -> str | None:
        """Why nothing may be sent, in words for a person, or None."""
        return self._pdf() or self._costs()

    def __call__(self) -> str | None:
        with self.lock:
            if not self.why:
                if other := self._pdf():
                    self.why = 'the PDF or the request changed after it was approved'
                    self._say(NOTHING_SENT.sub('The AI requests before this were for the approved file.', other))
                elif lost := self._costs():
                    self.why = 'a saved cost record is damaged'
                    self._say(lost)
            return f'not sent: {self.why}' if self.why else None

    @staticmethod
    def _say(why: str) -> None:
        print(f'{NO_MORE} {why}', flush=True)


def arm(gate: Gate, now: bool = True) -> None:
    """Before a script's first request: from here on every request asks the gate. now: the script ends when nothing may be sent (one that has all its
    answers already may still ask for something later)."""
    if now and (why := gate.first()):
        sys.exit(f'refused before any AI request: {why}')
    aisend.arm(gate)


def step(R: str, A: str, pdf: str | None = None) -> Gate:
    """The gate of a step of run_api.sh, which names the PDF that was approved in APPROVED_PDF and APPROVED_PDF_SHA256. Started by itself, a step
    that is given the PDF compares it with its audit (A); the others send only what the audit holds."""
    src, approved = os.environ.get('APPROVED_PDF', ''), os.environ.get('APPROVED_PDF_SHA256', '')
    if not (src and approved) and pdf:
        source = (costread.load(os.path.join(A, 'digest.json')) or {}).get('source') or {}
        src, approved = pdf, source.get('sha256') or ''
    if not (src and approved):
        return Gate(R)
    return Gate(R, lambda: other_pdf(src, approved, R, A), (src,))


def _batch(R: str) -> str | None:
    """The folder of the batch that a run folder is in: batches/<label>/<short name>."""
    B = os.path.dirname(os.path.abspath(R))
    return B if os.path.basename(os.path.dirname(B)) == 'batches' else None


def _stays(lost: Callable[[], bool]) -> bool:
    """Whether it is still so after a while."""
    for left in reversed(range(TRIES)):
        if not lost():
            return False
        if left:
            time.sleep(WAIT)
    return True


def own_costs(R: str, unreadable: Callable[[str], bool] = costread.unreadable) -> str | None:
    """Why nothing may be sent while a part of the PDF's own costs can't be read, or None."""
    return damage.pdf_costs(R, terminal=True).text if _stays(lambda: unreadable(R)) else None


def batch_costs(R: str, unreadable: Callable[[str], bool] = costread.unreadable) -> str | None:
    B = _batch(R)
    if not B or not _stays(lambda: costs.batch_unreadable(B, each=unreadable)):
        return None
    free = (
        f' To finish this PDF from its saved reply, at no cost, put {savedreply.NAME}=1 before the same command.'
        if savedreply.ready(R)
        else ''
    )
    return damage.batch_costs(B, terminal=True).text + free


def main(args: list[str]) -> None:
    command, *rest = args or ['']
    if command == 'pdf' and len(rest) == 2:
        why = other_pdf(*rest)
    elif command == 'send' and len(rest) in (2, 3):
        R, src, *approved = rest
        why = (other_pdf(src, approved[0], R) if approved and approved[0] else None) or batch_costs(R)
    else:
        sys.exit('usage: python3 -m lib.sendcheck pdf <PDF> <SHA-256> | send <run folder> <PDF> [SHA-256]')
    if why:
        print(f'refused before any AI request: {why}')
        sys.exit(1)


if __name__ == '__main__':
    main(sys.argv[1:])
