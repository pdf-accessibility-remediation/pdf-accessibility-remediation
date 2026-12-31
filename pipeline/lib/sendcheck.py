"""lib/sendcheck.py: what run_api.sh checks again right before anything is sent to the AI service. A job can wait for hours, and so can a question,
and meanwhile the PDF can be replaced or a file of its batch can be damaged.

    other_pdf(src, approved, R)   why the PDF isn't the one that was approved, in words for a person, or None. R: the run folder once its audit is
                                  there, so that the request, which is made from the audit, is about the approved bytes too
    approved_pdfs(books, approved, B)   the same for all the PDFs of a batch, before batch_api.sh starts any
    hand_edit(R, approved, asks)  the same for the AI's check of a hand edit: its edited copy, and the reviewer's requests when it has any
    batch_costs(R)                why nothing may be sent for this PDF while a part of what its batch has cost can't be read, or None. None too
                                  for a run that isn't in a batch. The PDF's own costs are checked by lib/costread.py
    before_sending(R, why)        for a script that run_api.sh doesn't start: ends it right before its request when there is a reason (`why`, from
                                  the functions above) or when the costs can't be read now

    python3 -m lib.sendcheck pdf <PDF> <SHA-256>              other_pdf() of the file alone, before anything is written
    python3 -m lib.sendcheck send <run folder> <PDF> [SHA-256]     both, right before a request. Each exits with the reason
"""

import os
import sys
import time
from collections.abc import Callable

from lib import booklist, costread, costs, damage, savedreply
from lib.staffwords import PERSISTS

# the other PDFs of a batch write their files meanwhile, and one that is half written looks damaged
TRIES = 6
WAIT = 0.5  # seconds
OTHER_REQUEST = f'changed after the cost was approved. Nothing was sent. To continue, get a new estimate and start again. {PERSISTS}'


def other_pdf(src: str, approved: str, R: str | None = None) -> str | None:
    why = f'{os.path.basename(src)} changed after it was approved'
    steps = f'To continue, put the approved file back and start again, or start a new run of this PDF. {PERSISTS}'
    if not os.path.isfile(src):
        return f'no such PDF: {src}. Nothing was sent for it. {steps}'
    if booklist.content(src) != approved:
        return f'{why}. Nothing was sent for it. {steps}'
    if R and not savedreply.audited(R, approved):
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


def before_sending(R: str, why: str | None = None) -> None:
    costread.for_step(R)
    if why := why or batch_costs(R):
        sys.exit(f'refused before any AI request: {why}')


def _batch(R: str) -> str | None:
    """The folder of the batch that a run folder is in: batches/<label>/<short name>."""
    B = os.path.dirname(os.path.abspath(R))
    return B if os.path.basename(os.path.dirname(B)) == 'batches' else None


def batch_costs(R: str) -> str | None:
    B = _batch(R)
    if not B:
        return None
    for left in reversed(range(TRIES)):
        if not costs.batch_unreadable(B):
            return None
        if left:
            time.sleep(WAIT)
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
