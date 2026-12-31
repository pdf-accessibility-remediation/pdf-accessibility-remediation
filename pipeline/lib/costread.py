"""lib/costread.py: what a run folder's files say that its AI requests cost, and whether all of it can be read. An amount that can't be read is never
taken for $0: the rest still counts, `whole` is False, and whoever decides whether something may be sent refuses (lib/costs.py).

A cost can't be read when its file is there but isn't the JSON it should be, when a value that belongs to it is of another kind, or when an amount is no
sum of money (a text, true, less than 0, infinite). No file, no usage yet, an amount of null (a charge that isn't known; its worst case is beside it) and
a saved reply from elsewhere are no damage.

    read(R)               Read: each source without what can't be read, and whether they are whole. A finished PDF's record comes first; a working file
                          counts beside it only when the record says nothing about its source
    unreadable(R)         whether a part of what this folder has cost can't be read
    refuse(R)             Unreadable (a ValueError) for such a folder, in words for a person
    working(R)            the same as read() for the working files, as the paid steps count them (costs.book_spent). The record stands in for one that
                          can't be read
    keep_unreadable(R)    before a reviewed PDF's record is written: a file that can't be read at all is kept beside it under another name, or the record
                          would have nothing about it

    python3 -m lib.costread check <run folder>     exits with the refusal (run_api.sh, before anything of the folder is written over)
    python3 -m lib.costread keep <run folder>      keep_unreadable()
"""

import datetime
import json
import math
import os
import sys
from collections.abc import Callable
from typing import Any, NamedTuple

MOST_COST = 1e9  # no PDF has cost this much, so an amount past it is damage (and adding up such amounts could overflow)
UNREADABLE = '.unreadable-'  # after its name: a damaged file that was kept when a new one was written
REFUSED = (
    "Some of what this PDF has already cost can't be read, so its cost limit can't be checked and nothing was sent. Start a new run of this PDF from the "
    'home page, or ask whoever looks after the app to check it.'
)
RECORD = 'record.json'

Reader = Callable[[str], Any]
Clean = Callable[[Any], tuple[Any, bool]]  # a value → (what of it can be read, whether that is all of it)


class Unreadable(ValueError):
    """A part of what a PDF has cost can't be read. Its text says what to do."""


# ------------------------------------------------------------------ one value
def amount(value: Any) -> int | float | None:
    """A sum of money: a number that is one. True is not, and neither are the "Infinity" and "NaN" that Python's JSON reader takes."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def is_cost(value: Any) -> bool:
    return amount(value) is not None and 0 <= value < MOST_COST


def _money(value: Any) -> tuple[Any, bool]:
    return (value, True) if value is None or is_cost(value) else (None, False)


def _kind(*kinds: type) -> Clean:
    """A value of one of these kinds, or none."""

    def clean(value: Any) -> tuple[Any, bool]:
        return (value, True) if value is None or type(value) in kinds else (None, False)

    return clean


def _fields(**parts: Clean) -> Clean:
    """An object, or none. What isn't named here has nothing to do with a cost and stays as it is. One that is whole stays the same object."""

    def clean(value: Any) -> tuple[Any, bool]:
        if value is None:
            return None, True
        if not isinstance(value, dict):
            return None, False
        bad = {}
        for name, part in parts.items():
            if name in value:
                kept, whole = part(value[name])
                if not whole:
                    bad[name] = kept
        return ({**value, **bad}, False) if bad else (value, True)

    return clean


def _rows(part: Clean) -> Clean:
    """A list of objects, or none."""

    def clean(value: Any) -> tuple[Any, bool]:
        if value is None:
            return None, True
        if not isinstance(value, list):
            return None, False
        rows = [part(row) if isinstance(row, dict) else (None, False) for row in value]
        if all(whole for _, whole in rows):
            return value, True
        return [row for row, _ in rows if row is not None], False

    return clean


# ------------------------------------------------------------------ what each source has
_FLYING = _rows(_fields(worst_usd=_money, paid_usd=_money, cost_usd=_money))


def _flying(value: Any) -> tuple[Any, bool]:
    """An older run has the number of its one request here, with the amounts beside it (run_api.sh log_attempt reads both forms)."""
    return (value, True) if type(value) in (int, str) and value != '' else _FLYING(value)


_USAGE = _fields(cost_usd=_money, reused=_kind(bool, str))  # reused: true, or the stopped run that has the charge
_ORIGIN = {'response_from': _kind(str), 'own_reply': _kind(bool)}
_CALLS = _rows(_fields(usage=_USAGE, worst_usd=_money))
RUN = _fields(
    **_ORIGIN,
    usage=_USAGE,
    passes=_rows(_fields(usage=_USAGE, calls=_CALLS)),
    figure_passes=_fields(
        in_flight=_flying,
        in_flight_worst_usd=_money,
        in_flight_paid_usd=_money,
        stopped_in_flight=_FLYING,
        cut_off_retries=_rows(_fields(cost_usd=_money)),
    ),
    charge_not_known=_fields(worst_usd=_money),
)
ATTEMPTS = _rows(_fields(cost_usd=_money, worst_usd=_money, usage=_USAGE))


def _step(entries: str) -> Clean:
    rows = _rows(_fields(cost_usd=_money, worst_usd=_money))
    return _fields(
        **_ORIGIN,
        cost_usd=_money,
        earlier_cost_usd=_money,
        in_flight=_FLYING,
        stopped_in_flight=_FLYING,
        **{entries: rows},
    )


PAGES, LANGUAGE = _step('pages'), _step('requests')
CHECK = _fields(cost_usd=_money, worst_usd=_money, earlier_cost_usd=_money)
SUGGESTION = _fields(cost_usd=_money, worst_usd=_money, earlier_cost_usd=_money, calls=_rows(_fields(cost=_money)))


class Source(NamedTuple):
    key: str  # its place in the record
    file: str
    clean: Clean
    kind: type


SOURCES = (
    Source('run', 'run.json', RUN, dict),
    Source('earlier_attempts', 'attempts.json', ATTEMPTS, list),
    Source('page_reads', 'page_reads_run.json', PAGES, dict),
    Source('language_run', 'language_run.json', LANGUAGE, dict),
    Source('ai_check', os.path.join('_handedit', 'ai_check.json'), CHECK, dict),
    Source('ocr_lang_ai', os.path.join('_intake', 'ai_lang_suggestion.json'), SUGGESTION, dict),
)
_RECORD = _fields(
    **{source.key: source.clean for source in SOURCES if source.key != 'ai_check'},
    hand_edit=_fields(ai_check=CHECK),
    cost_total_usd=_money,
)


class Read(NamedTuple):
    record: (
        dict[str, Any] | None
    )  # None: the PDF isn't finished, or its record can't be read, and `parts` has the working files
    parts: dict[str, Any]
    whole: bool


# ------------------------------------------------------------------ a folder
def load(path: str) -> Any:
    try:
        with open(path, encoding='utf-8') as file:
            return json.load(file)
    except (OSError, ValueError, RecursionError):
        return None


def there(path: str) -> bool:
    """Whether there is something by this name, or it can't be told."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    return True


def _file(R: str, source: Source, rd: Reader) -> tuple[Any, bool]:
    path = os.path.join(R, source.file)
    data = rd(path)
    if data is None:
        return None, not there(path)
    if source.key == 'ai_check' and isinstance(data, dict):
        from . import hecheck

        if data.get('schema') != hecheck.FORMAT:  # of another version: no cost of this one's. Of no version: damage
            return None, isinstance(data.get('schema'), str) and bool(data['schema'])
    return source.clean(data)


def _from_record(record: dict[str, Any], key: str) -> Any:
    return (record.get('hand_edit') or {}).get(key) if key == 'ai_check' else record.get(key)


def _kept(R: str) -> set[str]:
    """The files of this folder that couldn't be read and were kept under another name."""
    try:
        names = os.listdir(R)
    except (FileNotFoundError, NotADirectoryError):
        return set()
    except OSError:
        return {source.file for source in SOURCES}
    return {name.split(UNREADABLE)[0] for name in names if UNREADABLE in name}


_NOT_READ = object()


def _record(R: str, rec: Any, rd: Reader) -> tuple[Any, bool]:
    """(the record without what can't be read, whether that is all of it); (None, True) without one."""
    path = os.path.join(R, RECORD)
    data = rd(path) if rec is _NOT_READ else rec
    if data is None and there(path):
        data = load(path)  # the caller's reader looked before it was written, or it can't be read
        if data is None:
            return None, False
    return _RECORD(data)


def read(R: str, rec: Any = _NOT_READ, rd: Reader | None = None) -> Read:
    """rec: record.json as the caller already read it (None: there is none). rd: the caller's JSON reader, so that a page reads each file once."""
    rd = rd or load
    record, whole = _record(R, rec, rd)
    kept = _kept(R)
    if isinstance(record, dict):
        parts = {source.key: _from_record(record, source.key) for source in SOURCES}
        for source in SOURCES:
            # the record has an empty list of attempts when their file was kept aside
            if parts[source.key] is None or source.key == 'earlier_attempts' and source.file in kept:
                data, good = _file(R, source, rd)
                whole = whole and good and source.file not in kept
                if source.key == 'ai_check':  # a check made after the PDF was finished
                    parts[source.key] = data
        return Read(record, parts, whole)
    parts = {}
    for source in SOURCES:
        parts[source.key], good = _file(R, source, rd)
        whole = whole and good and source.file not in kept
    return Read(None, parts, whole)


def working(R: str) -> dict[str, Any]:
    """What costs.book_spent() counts, by the source's place in the record."""
    out, record = {}, None
    for source in SOURCES:
        data, good = _file(R, source, load)
        if not good:
            record = record or read(R)
            data = record.parts[source.key] if record.record else data
        out[source.key] = data
    return out


def unreadable(R: str, rd: Reader | None = None) -> bool:
    return not read(R, rd=rd).whole


def refuse(R: str) -> None:
    if unreadable(R):
        raise Unreadable(REFUSED)


def for_step(R: str) -> str:
    """The run folder of a step's script, before it reads or writes anything in it. Costs that can't be read end the script with the reason."""
    if unreadable(R):
        sys.exit(f'refused before any AI request: {REFUSED}')
    return R


def keep_unreadable(R: str) -> list[str]:
    """The files that were kept, by their new names. One that can be read but has a wrong amount stays where it is: the record takes it as it is."""
    kept = []
    for source in SOURCES[
        1:4
    ]:  # the ones that go when the record is written; run.json stops that, and the two checks stay
        path = os.path.join(R, source.file)
        if there(path) and not isinstance(load(path), source.kind):
            name = source.file + UNREADABLE + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            os.replace(path, os.path.join(R, name))
            kept.append(name)
    return kept


def main(args: list[str]) -> None:
    if len(args) != 2 or args[0] not in ('check', 'keep'):
        sys.exit('usage: python3 -m lib.costread check|keep <run folder>')
    if args[0] == 'keep':
        for name in keep_unreadable(args[1]):
            print(f"note: what a step has cost can't be read; its file is kept as {name}, and the run's cost says so")
    elif unreadable(args[1]):
        sys.exit(f'refused: {REFUSED} (terminal: give it another run name; what is in {args[1]} stays as it is)')


if __name__ == '__main__':
    main(sys.argv[1:])
