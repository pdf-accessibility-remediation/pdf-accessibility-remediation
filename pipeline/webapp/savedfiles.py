"""webapp/savedfiles.py: the files the app keeps for itself (jobs, batches, credit) and the first look at a PDF's language, whatever they hold.

    job(data, jid)          a job file as the queue and the pages may read it, or None when it doesn't say which job it is
    sealed(job)             the job as it is saved, with its checksum
    altered(job)            whether its file was changed by something else than the app: what it says about money, its run and its process may be wrong
    has_ended(data)         whether a job file says that its job has ended; one that can't be used and doesn't say so holds its run (webapp/jobholds.py)
    process(v)              a process number that may be asked about or signalled, or None

    batch(path)             a batch's record (batches/<label>.json), or {} when it is missing or can't be used
    batch_damaged(path)     whether there is one and it can't be used: nothing of the batch may then be sent or written
    refuse_batch(path)      ValueError for such a record
    set_aside_trash_costs(folder)   keeps a damaged trashed.json (what its PDFs in the Trash have cost; lib/costs.py reads it) before a new one is written

    credit(data)            the last credit read, or {} when any of it can't be used
    estimate(data)          a language estimate, for what the pages say about it, or {}
    first_look(data)        languages.json, or {}
    page_numbers(v)         the page numbers in a list, or []

A value that only describes something is left out when it is of another kind. A value that decides what is started, sent or stopped is never guessed:
a job whose command or settings can't be read keeps its place in the list, but has no command, so nothing can start it or copy it.
"""

import datetime
import hashlib
import json
import os
from typing import Any

from lib import costs, damage
from lib.costs import amount

from . import runmeta as RM

ENDED = ('done', 'failed', 'interrupted', 'superseded')
STATUSES = ('queued', 'running', 'needs-spend', *ENDED)  # every one that the app writes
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


# ------------------------------------------------------------------ a job file's checksum
# Of everything in the file, so no list of fields has to be kept. A new job gets the key (webapp/jobs.py), and jobs.save() fills it in each time. In
# the program its value only says one thing: False is a file that didn't match when it was read, and it is saved as False again, so it never matches
# later. A file without the key is from before there was one: nothing is known about it, and it never gets one.
CHECKSUM = 'checksum'


def _checksum(data: dict[str, Any]) -> str:
    rest = {key: value for key, value in data.items() if key != CHECKSUM}
    return hashlib.sha256(json.dumps(rest, sort_keys=True).encode()).hexdigest()


def sealed(job: dict[str, Any]) -> dict[str, Any]:
    if CHECKSUM not in job or altered(job):
        return job
    return {**job, CHECKSUM: _checksum(json.loads(json.dumps(job)))}  # of what a reader will find in the file


def checked(data: Any) -> Any:
    """What was read from a job file, marked when it doesn't match its checksum."""
    if not isinstance(data, dict) or CHECKSUM not in data or data[CHECKSUM] == _checksum(data):
        return data
    return {**data, CHECKSUM: False}


def altered(job: Any) -> bool:
    return isinstance(job, dict) and job.get(CHECKSUM) is False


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
    """The amounts agreed to at the click. One that isn't an amount is None, so that no other is taken for it."""
    if not isinstance(value, dict):
        return None
    return {k: None if k.endswith('_usd') and amount(v) is None else v for k, v in value.items()}


def job(data: Any, jid: str) -> dict[str, Any] | None:
    """The job as every reader may use it. data: checked(). jid: its file's name, which its id has to be: a job is saved under its id."""
    if not isinstance(data, dict) or data.get('id') != jid:
        return None
    if not all(isinstance(data.get(key), str) and data[key] for key in ('kind', 'run', 'status')):
        return None
    if data['status'] not in STATUSES:
        return None  # it may be running (webapp/jobholds.py)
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
        out.update(argv=[], env=None, env_set={}, paid=data.get('paid') is not False)
    out['argv'] = out.get('argv') or []
    if out.get('then_job') is not None and not isinstance(out['then_job'], str):
        out['then_job'] = 'refused'  # what follows it was dealt with once: never started a second time
    if not _follow_up(out.get('then')):
        out.update(then=None, then_job=out.get('then_job') or 'refused')
    return out


def has_ended(data: Any) -> bool:
    """Whether a job file, one that can't be used included, says that its job has ended."""
    return isinstance(data, dict) and isinstance(data.get('status'), str) and data['status'] in ENDED


def process(value: Any) -> int | None:
    return value if type(value) is int and 1 < value < 2**31 else None


# ------------------------------------------------------------------ batches
def _own_name(value: Any) -> bool:
    """A PDF's folder in the batch: one name, never a path."""
    return isinstance(value, str) and bool(value) and not value.startswith('.') and '/' not in value


def _batch_whole(data: Any) -> bool:
    if not RM.usable(data, BATCH):
        return False
    books = data.get('books') or []
    for book in books:
        if not isinstance(book, dict) or not _own_name(book.get('name')):
            return False
        if not all(isinstance(book.get(key), str) and book[key] for key in ('key', 'file', 'book')):
            return False  # the app has always written all four
    if len({book['name'] for book in books}) != len(books):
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
        raise damage.Refused(damage.batch_details(damage.file_reason(path) or damage.NOT_WHOLE))


def set_aside_trash_costs(folder: str) -> None:
    """A damaged trashed.json is kept beside the one that is written next: costs.trash_costs_damaged() still finds it."""
    if costs.trash_file_damaged(folder):
        path = os.path.join(folder, costs.TRASH_COSTS)
        os.replace(path, path + costs.UNREADABLE + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))


# ------------------------------------------------------------------ amounts, languages and pages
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
