"""webapp/stillapproved.py: whether a paid job that is about to start would still work on the PDFs that a person approved. A job can wait for hours, and
meanwhile a file can be replaced. The dispatcher asks (jobs.tick), and a job that would work on another file ends without starting. The scripts ask
again right before anything is sent (lib/sendcheck.py): theirs is the last check.

    changed(J, job)     the reason, for the job's log, or None

A file whose size and time are the same isn't read again here (books.hashes), because the dispatcher holds every other job meanwhile. The scripts read
the bytes themselves.
"""

import os
from typing import Any

from lib import booklist, sendcheck

from . import books as BK

LIST, PDFS = '--list-sha256=', '--pdfs-sha256='  # a batch
PDF, ASKS = '--pdf-sha256=', '--asks-sha256='  # one PDF, and the reviewer's requests about a hand edit


def _given(argv: list[str], flag: str) -> str | None:
    return next((arg[len(flag) :] for arg in argv if arg.startswith(flag)), None)


def _one(J: str, src: str, approved: str) -> str | None:
    if not os.path.isfile(src):
        return f'no such PDF: {src}'
    return None if BK.hashes({'jobs': J}, [src]).get(src) == approved else sendcheck.other_pdf(src, approved)


def _batch(J: str, job: dict[str, Any], approved: str) -> str | None:
    try:
        books = [(name, path) for name, path, _ in booklist.read(job['argv'][-1], _given(job['argv'], LIST))]
        if gone := [path for _, path in books if not os.path.isfile(path)]:
            return 'no such PDF: ' + '; '.join(gone)
        shas = BK.hashes({'jobs': J}, [path for _, path in books])
        if booklist.fingerprint_of((name for name, _ in books), (shas.get(path, '') for _, path in books)) != approved:
            sendcheck.approved_pdfs(books, approved, job.get('dir') or '')
    except ValueError as e:
        return str(e)
    return None


def changed(J: str, job: dict[str, Any]) -> str | None:
    if not job.get('paid'):
        return None
    try:
        if job['kind'] == 'batch' and (approved := _given(job['argv'], PDFS)):
            return _batch(J, job, approved)
        if job['argv'][1:2] == ['run_api.sh'] and job.get('book_sha'):
            return _one(J, job['argv'][2], job['book_sha'])
        approved = _given(job['argv'], PDF)
        if approved and job['argv'][1] == 'handedit_check.py':
            known = lambda path: BK.hashes({'jobs': J}, [path]).get(path)
            return sendcheck.hand_edit(job['argv'][2], approved, _given(job['argv'], ASKS), known)
        if approved and job['argv'][1] == 'suggest_ocr_lang.py':
            return _one(J, job['argv'][job['argv'].index('--pdf') + 1], approved)
    except OSError as e:
        return f"a PDF or the list of PDFs can't be read ({e.strerror})"
    return None
