"""webapp/savedfiles.py: the files the app keeps for itself (jobs, batches, credit) and the first look at a PDF's language, whatever they hold.

    job(data, jid)          a job file as the queue and the pages may read it, or None when it doesn't say which job it is
    holds(data, jid, run)   whether a job file that can't be used may still be a job of this run that waits or runs
    process(v)              a process number that may be asked about or signalled, or None

    batch(path)             a batch's record (batches/<label>.json), or {} when it is missing or can't be used
    batch_damaged(path)     whether there is one and it can't be used: nothing of the batch may then be sent or written
    refuse_batch(path)      ValueError for such a record
    trash_costs_damaged(folder)     whether what its PDFs in the Trash have cost can't be read: the batch limit can't be checked then

    credit(data)            the last credit read, or {} when any of it can't be used
    estimate(data)          a language estimate, for what the pages say about it, or {}
    first_look(data)        languages.json, or {}
    page_numbers(v)         the page numbers in a list, or []

A value that only describes something is left out when it is of another kind. A value that decides what is started, sent or stopped is never guessed:
a job whose command or settings can't be read keeps its place in the list, but has no command, so nothing can start it or copy it.
"""

import datetime
import math
import os
from typing import Any

from . import runmeta as RM

TRASH_COSTS = 'trashed.json'  # in the batch's folder: its PDFs in the Trash and what each has cost
UNREADABLE = '.unreadable-'
ENDED = ('done', 'failed', 'interrupted', 'superseded')
TEXTS = (
    'started',
    'ended',
    'dir',
    'url',
    'after',
    'note',
    'what',
    'child',
    'then_why',
    'fingerprint',
    'book_sha',
    'book_file',
    'book_name',
    'run_name',
    'ocr_name',
)
MARKS = ('auto_apply', 'first', 'check', 'ask')  # each only ever adds something when it is true

BATCH = {
    ('created',): str,
    ('ocr_lang',): str,
    ('ocr_name',): str,
    ('saved',): bool,
    ('books',): list,
    ('langs',): dict,
    ('reocr',): dict,
    ('keep',): dict,
    ('reocr_pages',): dict,
}
ESTIMATE = {
    ('held_back_limit',): dict,
    ('held_back',): int,
    ('forms',): int,
    ('local',): int,
    ('reused',): int,
    ('to_send',): int,
}
FIRST_LOOK = {
    ('suggestion',): str,
    ('found',): str,
    ('evidence',): dict,
    ('evidence', 'text_layer'): dict,
    ('evidence', 'scan_scripts'): dict,
    ('evidence', 'text_other_scripts'): dict,
    ('evidence', 'scan_pages'): list,
    ('evidence', 'stray_readings'): list,
    ('evidence', 'vietnamese_letters'): int,
    ('evidence', 'sampled_scans'): int,
    ('evidence', 'scans_with_no_text'): int,
}


# ------------------------------------------------------------------ jobs
def _command(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(part, str) for part in value)


def _settings(value: Any) -> bool:
    return isinstance(value, dict) and all(isinstance(part, str) for part in value.values())


def _flag(value: Any) -> bool:
    return value is None or isinstance(value, bool)


def _follow_up(value: Any) -> bool:
    """Whether a job's `then`, and each one after it, is whole."""
    while value is not None:
        if not (
            isinstance(value, dict)
            and RM.text(value.get('kind'))
            and _command(value.get('argv'))
            and _settings(value.get('env'))
            and (value.get('env_set') is None or _settings(value['env_set']))
            and (value.get('extra') is None or isinstance(value['extra'], dict))
            and _flag(value.get('paid'))
            and _flag(value.get('counted'))
        ):
            return False
        value = value.get('then')
    return True


def _runs(data: dict[str, Any]) -> bool:
    """Whether what a job runs, and with which settings, can be read. A file without one of them is an older one: tick() starts none without both."""
    return (
        (data.get('argv') is None or _command(data['argv']))
        and (data.get('env') is None or _settings(data['env']))
        and (data.get('env_set') is None or _settings(data['env_set']))
        and _flag(data.get('paid'))
    )


def _shown(value: Any) -> dict[str, Any] | None:
    """The amounts agreed to at the click, without any that isn't an amount."""
    if not isinstance(value, dict):
        return None
    return {k: v for k, v in value.items() if not k.endswith('_usd') or v is None or amount(v) is not None}


def job(data: Any, jid: str) -> dict[str, Any] | None:
    """The job as every reader may use it. jid: its file's name, which its id has to be: a job is saved under its id."""
    if not isinstance(data, dict) or data.get('id') != jid:
        return None
    if not all(isinstance(data.get(key), str) and data[key] for key in ('kind', 'run', 'status')):
        return None
    out = dict(data)
    for key in TEXTS:
        if key in out and not isinstance(out[key], str):
            out[key] = None
    for key in MARKS:
        if key in out:
            out[key] = out[key] is True
    out['created'] = RM.text(data.get('created'))
    if 'pages' in out:
        out['pages'] = RM.pages(out['pages'])
    if 'exit' in out and type(out['exit']) is not int:
        out['exit'] = None
    if 'counted' in out and not isinstance(out['counted'], bool):
        out['counted'] = True  # it takes a place, as nearly every job does
    if 'shown' in out:
        out['shown'] = _shown(out['shown'])
    if not _runs(data):
        out.update(argv=[], env=None, env_set={}, paid=data.get('paid') not in (None, False))
    out['argv'] = out.get('argv') or []
    if out.get('then_job') is not None and not isinstance(out['then_job'], str):
        out['then_job'] = 'refused'  # what follows it was dealt with once: never started a second time
    if not _follow_up(out.get('then')):
        out.update(then=None, then_job=out.get('then_job') or 'refused')
    return out


def holds(data: Any, jid: str, run: str, related: Any) -> bool:
    """Whether this job file can't be used and names this run (or one related to it) without saying that the job has ended."""
    if not isinstance(data, dict) or job(data, jid) is not None:
        return False
    name, status = data.get('run'), data.get('status')
    return isinstance(name, str) and bool(name) and related(name, run) and status not in ENDED


def process(value: Any) -> int | None:
    return value if type(value) is int and 1 < value < 2**31 else None


# ------------------------------------------------------------------ batches
def _own_name(value: Any) -> bool:
    """A PDF's folder in the batch: one name, never a path."""
    return isinstance(value, str) and bool(value) and not value.startswith('.') and '/' not in value


def _batch_whole(data: Any) -> bool:
    if not RM.usable(data, BATCH):
        return False
    for book in data.get('books') or []:
        if not isinstance(book, dict) or not _own_name(book.get('name')):
            return False
        if any(book.get(key) is not None and not isinstance(book[key], str) for key in ('key', 'file', 'book')):
            return False
    if any(value is not None and not isinstance(value, str) for value in (data.get('langs') or {}).values()):
        return False
    if any(not _flag(value) for value in (data.get('reocr') or {}).values()):
        return False
    lists = [value for key in ('keep', 'reocr_pages') for value in (data.get(key) or {}).values()]
    return all(value is None or isinstance(value, list) and page_numbers(value) == value for value in lists)


def batch(path: str, rd: RM.Reader | None = None) -> dict[str, Any]:
    data = (rd or RM.load)(path)
    return {k: v for k, v in data.items() if v is not None} if _batch_whole(data) else {}


def batch_damaged(path: str) -> bool:
    return os.path.lexists(path) and not _batch_whole(RM.load(path))


def refuse_batch(path: str) -> None:
    if batch_damaged(path):
        raise ValueError(RM.BATCH_RECORD_REFUSED)


def _trash_costs_whole(data: Any) -> bool:
    return isinstance(data, list) and all(
        isinstance(row, dict)
        and isinstance(row.get('name'), str)
        and amount(row.get('cost_usd')) is not None
        and amount(row.get('not_known_usd') or 0) is not None
        and row['cost_usd'] >= 0
        and (row.get('not_known_usd') or 0) >= 0
        for row in data
    )


def trash_costs_damaged(folder: str) -> bool:
    """Whether what the batch's PDFs in the Trash have cost can't be read, now or before (set_aside_trash_costs): it counts toward the batch limit."""
    path = os.path.join(folder, TRASH_COSTS)
    if os.path.lexists(path) and not _trash_costs_whole(RM.load(path)):
        return True
    return os.path.isdir(folder) and any(name.startswith(TRASH_COSTS + UNREADABLE) for name in os.listdir(folder))


def set_aside_trash_costs(folder: str) -> None:
    """A damaged one is kept beside the one that is written next."""
    path = os.path.join(folder, TRASH_COSTS)
    if os.path.lexists(path) and not _trash_costs_whole(RM.load(path)):
        os.replace(path, path + UNREADABLE + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))


# ------------------------------------------------------------------ amounts, languages and pages
def amount(value: Any) -> int | float | None:
    """A sum of money: a number that is one. True is not, and neither are the "Infinity" and "NaN" that Python's JSON reader takes."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def credit(data: Any) -> dict[str, Any]:
    """{usd, why, at, t, key_limit} as it was saved. {} says that no credit was read, so a damaged amount never lets anything be sent."""
    if not isinstance(data, dict) or amount(data.get('t')) is None:
        return {}
    if data.get('usd') is not None and amount(data['usd']) is None:
        return {}
    texts = all(data.get(key) is None or isinstance(data[key], str) for key in ('why', 'at'))
    return data if texts and _flag(data.get('key_limit')) else {}


def estimate(data: Any) -> dict[str, Any]:
    """A language estimate, for what the pages say about it; {} when that can't be read. What may be sent is lib/costs.py's to say."""
    if not RM.usable(data, ESTIMATE):
        return {}
    limit = (data.get('held_back_limit') or {}).get('usd')
    return data if limit is None or amount(limit) is not None else {}


def first_look(data: Any) -> dict[str, Any]:
    if not RM.usable(data, FIRST_LOOK):
        return {}
    evidence = data.get('evidence') or {}
    counts = [
        n for key in ('text_layer', 'scan_scripts', 'text_other_scripts') for n in (evidence.get(key) or {}).values()
    ]
    pages = [*(evidence.get('scan_pages') or []), *(evidence.get('stray_readings') or [])]
    if any(type(n) is not int for n in counts) or any(not isinstance(page, dict) for page in pages):
        return {}
    whole = all(
        (page.get('script') is None or isinstance(page['script'], str))
        and (page.get('page') is None or type(page['page']) is int)
        and (page.get('orient_conf') is None or amount(page['orient_conf']) is not None)
        for page in pages
    )
    return data if whole else {}


def page_numbers(value: Any) -> list[int]:
    return [n for n in value if type(n) is int and n > 0] if isinstance(value, list) else []
