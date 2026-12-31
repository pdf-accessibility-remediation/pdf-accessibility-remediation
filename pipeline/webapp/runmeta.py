"""webapp/runmeta.py: a run's own details (record.json, run.json, _intake/intake.json) as the app may use them, whatever the files hold.

    damaged(R, rd)         which of the files can't be used ('record.json', …), or None. The one test that decides what may be started
    refuse(R)              ValueError(REFUSED) for such a run: called where a job is made and where an original PDF is looked for
    refusal(R, action)     the words for an action of the run's page, or None when it may go on
    state(...)             the run page's view of such a run: its name, what happened, and nothing to start

    part(d, key), sha(v), text(v), name(v), pages(v)     one value in the shape a page needs, or an empty one
    book_details(v)                                      a PDF's entry of books-cache.json, or None when it must be read from the PDF again
    intake(R, rd), original(R, rd), document(rec), source(run)     the same for the parts most pages read

The second group is for showing a run and never raises. A value it leaves out is only left out of the page, so nothing may be started, sent or shipped
because one of them is empty: a file that is there and can't be read is not a file that isn't there. A run made with INTAKE=off has no intake.json and is
a whole run; one whose intake.json names its original as a piece of text is damaged.

A finished run is described by record.json alone, so a damaged intake.json beside a good record leaves its row and its page as they are. What reads
intake.json for its work (a review, an apply, the OCR text) is refused then too: a person's corrections of the OCR text are kept there.
"""

import json
import os
from collections.abc import Callable
from typing import Any

from lib import costs
from lib.titles import title_case
from . import books as BK

Reader = Callable[[str], Any]

RECORD, RUN, INTAKE = 'record.json', 'run.json', os.path.join('_intake', 'intake.json')
UNAVAILABLE = title_case('Run details unavailable')
REFUSED = (
    "This run's details can't be read, so nothing was started or changed. Start a new run of this PDF from the home page, or ask whoever looks after "
    'the app to check it.'
)
BATCH_REFUSED = "The run details of {} can't be read, so this batch can't be sent. Move {} to the Trash, then start the batch again."
_NEW_BATCH = 'Upload its PDFs again and start a new batch, or ask whoever looks after the app to check it.'
BATCH_RECORD_REFUSED = f"This batch's saved details can't be read, so nothing was started or changed. {_NEW_BATCH}"
BATCH_LIST_REFUSED = (
    f"This batch's list of PDFs doesn't match its saved details, so nothing was started or changed. {_NEW_BATCH}"
)
BATCH_PDF_REFUSED = (
    'The file of "{}" is missing or doesn\'t match this batch\'s saved details, so nothing was started or changed. '
    + _NEW_BATCH
)
BATCH_NOT_FROM_APP = "This batch wasn't made from the home page, so its settings aren't known here."
BATCH_COSTS_REFUSED = (
    f'{costs.BATCH_REFUSED} To go on with the PDFs that are left, select "New run of this PDF" in the "⋯" menu of each one, or upload them again and start a '
    'new batch.'
)
FREE = (
    'stop',
    'stop-other',
    'dismiss',
)  # these end work that is under way or hide its card, and read none of the files

# Where a value of another kind makes the file unusable. A missing value, or null, is an older or shorter file and is fine
SHAPES: dict[str, dict[tuple[str, ...], type]] = {
    RECORD: {
        ('document',): dict,
        ('document', 'file'): str,
        ('document', 'sha256'): str,
        ('document', 'output'): str,
        ('document', 'output_sha256'): str,
        ('run',): dict,
        ('run', 'usage'): dict,
        ('intake',): dict,
        ('intake', 'result'): dict,
        ('review',): dict,
        ('workorder',): dict,
        ('workorder', 'source'): dict,
        ('glance',): dict,
    },
    RUN: {
        ('source',): dict,
        ('source', 'file'): str,
        ('source', 'sha256'): str,
        ('estimate',): dict,
        ('usage',): dict,
        ('figure_passes',): dict,
    },
    INTAKE: {
        ('original',): dict,
        ('original', 'file'): str,
        ('original', 'sha256'): str,
        ('status',): str,
        ('flags',): list,
        ('settings',): dict,
        ('triage',): dict,
        ('triage', 'pages'): dict,
        ('triage', 'counts'): dict,
        ('ocr_layer_test',): dict,
        ('ocr_layer_test', 'cjk_on_images'): dict,
        ('ocr_layer_test', 'cjk_on_images', 'pages'): list,
        ('reread',): dict,
        ('review',): dict,
        ('result',): dict,
    },
}


def load(path: str) -> Any:
    """The file's JSON, or None when it is missing or can't be read."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return None


# ------------------------------------------------------------------ whether anything may be started
def usable(data: Any, shapes: dict[tuple[str, ...], type]) -> bool:
    """Whether what was read from a file is an object whose parts are of the kinds the app reads them as."""
    if not isinstance(data, dict):
        return False
    for keys, kind in shapes.items():
        value: Any = data
        for key in keys:
            value = value.get(key) if isinstance(value, dict) else None
        if value is not None and not isinstance(value, kind):
            return False
    return True


def _bad(R: str, files: tuple[str, ...], rd: Reader | None) -> str | None:
    for file in files:
        path = os.path.join(R, file)
        if os.path.lexists(path) and not usable((rd or load)(path), SHAPES[file]):
            return file
    return None


def damaged(R: str, rd: Reader | None = None) -> str | None:
    """The file that makes this run's details unusable, or None. Once a run has finished only its record counts (see above).
    rd: the request's JSON reader (home.reader)."""
    if os.path.lexists(os.path.join(R, RECORD)):
        return _bad(R, (RECORD,), rd)
    return _bad(R, (INTAKE, RUN), rd)


def whole_intake(R: str) -> bool:
    """Whether intake.json can be used, or was never there. For a finished run, whose record says nothing about it."""
    return not _bad(R, (INTAKE,), None)


def reviewed(R: str) -> bool:
    """Whether a person finished the run's review: applying it sends nothing, so it needs no costs (run_api.sh has the same rule)."""
    return all(os.path.isfile(os.path.join(R, name)) for name in ('workorder.ai.json', 'review.json'))


def in_batch(run: str) -> bool:
    """Whether the run is a PDF of a batch: batches/<label>/<short name>."""
    return run.startswith('batches/') and len(run.split('/')) == 3


def costs_refusal(run: str, R: str) -> str | None:
    """Why nothing more may be sent for this run while a part of what it, or its batch, has cost can't be read; or None."""
    if in_batch(run) and costs.batch_unreadable(os.path.dirname(R)):
        return BATCH_COSTS_REFUSED
    return costs.PDF_REFUSED if costs.unreadable(R) else None


def refuse(R: str) -> None:
    """ValueError when any of the run's files can't be used: for whatever starts work on the run. Also a finished run's intake.json, which its reviews read."""
    if _bad(R, (RECORD, INTAKE), None) or damaged(R):
        raise ValueError(REFUSED)


def refusal(R: str, action: str) -> str | None:
    """Why this action of the run's page can't be taken, or None. "Withdraw this shipment" corrects the shipments alone, so it needs the record only."""
    if action in FREE:
        return None
    if action == 'withdraw':
        return REFUSED if damaged(R) else None
    try:
        refuse(R)
    except ValueError as e:
        return str(e)
    return None


def batch_refusal(names: list[str]) -> str | None:
    """Why a batch that holds these PDFs with damaged details can't be sent: batch_api.sh is given the whole batch, so none of it is."""
    if not names:
        return None
    return BATCH_REFUSED.format(
        names[0] if len(names) == 1 else f'{len(names)} PDFs', 'it' if len(names) == 1 else 'them'
    )


# ------------------------------------------------------------------ one value, for showing only
def part(data: Any, key: str) -> dict[str, Any]:
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, dict) else {}


def whole_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def text(value: Any) -> str:
    return value if isinstance(value, str) else ''


def sha(value: Any) -> str | None:
    """A PDF's fingerprint as it was recorded; None for anything that isn't text (it is looked up in tables, and found by content)."""
    return value if isinstance(value, str) and value else None


def name(value: Any) -> str:
    """A file's own name, without the folders a record may give before it; '' when there is none."""
    base = text(value).replace('\\', '/').rstrip('/').split('/')[-1]
    shown = BK.shown_file(base).strip() if base else ''
    return '' if shown in ('.', '..') else shown


def folder_name(run: str) -> str:
    """The name to show when no file names the PDF: the folder its runs are kept in, which was made from the PDF's name."""
    parts = run.split('/')
    return parts[-1] if parts[0] == 'batches' or len(parts) < 2 else parts[-2]


def pages(value: Any) -> int | None:
    """A page count: a whole number above 0, or one written as "1,234". True is not a count."""
    if isinstance(value, str):
        digits = value.strip().replace(',', '')
        value = int(digits) if digits.isascii() and digits.isdigit() and len(digits) < 10 else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


BOOK_MARKS = ('locked', 'protected', 'draft', 'unreadable')  # what books.cant_start() goes by


def book_details(value: Any) -> dict[str, Any] | None:
    """A PDF's kept {title, pages, locked, protected, draft, …} (books-cache.json), its page count as pages() has it. None for an entry of another
    kind, or one from before #227, which has no `draft`: the PDF is read again, so a damaged mark never lets a protected PDF start a run."""
    if not isinstance(value, dict) or any(not isinstance(value.get(key), bool) for key in BOOK_MARKS):
        return None
    title, count = value.get('title'), value.get('pages')
    if not (title is None or isinstance(title, str)):
        return None
    if pages(count) is None and count is not None and (type(count) is not int or count < 0):
        return None
    return {**value, 'pages': pages(count)}


def record(path: str, rd: Reader | None = None) -> dict[str, Any]:
    """The file as an object; {} for anything else."""
    data = (rd or load)(path)
    return data if isinstance(data, dict) else {}


def intake(R: str, rd: Reader | None = None) -> dict[str, Any]:
    """The run's intake.json, or {} when it is missing or can't be used as a whole."""
    data = (rd or load)(os.path.join(R, INTAKE))
    return data if usable(data, SHAPES[INTAKE]) else {}


def _book(value: dict[str, Any]) -> dict[str, Any]:
    return {'file': name(value.get('file')), 'sha256': sha(value.get('sha256')), 'pages': pages(value.get('pages'))}


def original(R: str, rd: Reader | None = None) -> dict[str, Any]:
    """{file, sha256, pages} of the original in the run's intake.json, each empty when it isn't there or isn't usable."""
    return _book(part((rd or load)(os.path.join(R, INTAKE)), 'original'))


def document(rec: Any) -> dict[str, Any]:
    """{file, sha256, pages} of a finished run's record."""
    return _book(part(rec, 'document'))


def source(run: Any) -> dict[str, Any]:
    """{file, sha256, pages} of the PDF run.json names."""
    return _book(part(run, 'source'))


def known(R: str, rd: Reader | None = None) -> dict[str, Any]:
    """{file, sha256, pages}: what the run's files still say about its PDF, from the first that says it. For its name on a page."""
    held = [
        original(R, rd),
        document((rd or load)(os.path.join(R, RECORD))),
        source((rd or load)(os.path.join(R, RUN))),
    ]
    return {key: next((x[key] for x in held if x[key]), None) for key in ('file', 'sha256', 'pages')}


def state(base: dict[str, Any], batch: str | None) -> dict[str, Any]:
    """The run page's view of a run whose details can't be used. base: its names, facts and jobs (runs.pending_state)."""
    todo = (
        'Move this PDF to the Trash on the batch page, then upload it again and start a new run.'
        if batch
        else 'Start a new run of this PDF from the home page. If its details are needed, whoever looks after the app can check them.'
    )
    return {
        **base,
        'phase': 'damaged',
        'language': None,
        'estimate': None,
        'sent': None,
        'spend': None,
        'retry': None,
        'failure': {
            'code': 'D',
            'headline': UNAVAILABLE,
            'heading': UNAVAILABLE,
            'meaning': "The app can't read this run's saved details, so nothing can be started, sent or shipped from here. Its files weren't changed.",
            'todo': todo,
            'next': [],
            'details': {},
        },
    }
