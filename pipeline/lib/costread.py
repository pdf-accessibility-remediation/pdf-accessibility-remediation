"""lib/costread.py: what a run folder's files say that its AI requests cost, and whether all of it can be read. An amount that can't be read is never
taken for $0: the rest still counts, `whole` is False, and whoever decides whether something may be sent refuses (lib/costs.py).

A cost can't be read when its file is there but isn't the JSON it should be, when a value that belongs to it is of another kind, or when an amount is no
sum of money (a text, true, less than 0, infinite). Nor can it when a file contradicts itself: its total is empty or 0 beside charges of its own, or a
finished PDF's record has no cost where the file it was made from has one. No file, no usage yet, an amount of null (a charge that isn't known; its worst case is beside it) and
a saved reply from elsewhere are no damage.

    read(R)               Read: each source without what can't be read, and whether they are whole. A finished PDF's record comes first; a working file
                          counts beside it only when the record says nothing about its source
    unreadable(R)         whether a part of what this folder has cost can't be read
    faults(R)             which files make it so, for the words a person reads (lib/damage.py)
    refuse(R)             Unreadable (a ValueError) for such a folder, in those words
    working(R)            the same as read() for the working files, as the paid steps count them (costs.book_spent). The record stands in for one that
                          can't be read
    keep_all(R)           before damaged files are written over or removed (a PDF finished from its saved reply, a record written): each is kept under
                          another name, all or none, and the steps go on with what of it can be read

A file that was kept says for good that a part can't be read, also beside whole files and a record. So does a record's ai_call (`cost_not_all_read`).

    python3 -m lib.costread check <run folder>     exits with the refusal (run_api.sh, before anything of the folder is written over)
    python3 -m lib.costread keep <run folder>      keep_all(), before the record is written
"""

import contextlib
import datetime
import json
import math
import os
import shutil
import sys
from collections.abc import Callable
from typing import Any, NamedTuple

MOST_COST = 1e9  # no PDF has cost this much, so an amount past it is damage (and adding up such amounts could overflow)
UNREADABLE = '.unreadable-'  # after its name: a damaged file that was kept when a new one was written
RECORD = 'record.json'
NOT_ALL = 'cost_not_all_read'  # in a record's ai_call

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


def _agreeing(part: Clean, agree: Callable[[dict[str, Any]], dict[str, Any] | None]) -> Clean:
    """part, for an object whose amounts must agree with each other too. agree: what a contradiction becomes (its total is then what its charges come
    to, and the result agrees with itself), or None without one."""

    def clean(value: Any) -> tuple[Any, bool]:
        kept, whole = part(value)
        put = agree(kept) if isinstance(kept, dict) else None
        return (kept, whole) if put is None else (put, False)

    return clean


def _elsewhere(value: Any) -> bool:
    """Whether the reply behind it was paid for by another run: what it says of a cost isn't this folder's."""
    return isinstance(value, dict) and bool(value.get('response_from')) and not value.get('own_reply')


def _usage_cost(value: dict[str, Any]) -> int | float:
    usage = value.get('usage') or {}
    return 0 if usage.get('reused') else usage.get('cost_usd') or 0


def _attempt_agrees(row: dict[str, Any]) -> dict[str, Any] | None:
    charged = 0 if row.get('cost_usd') else _usage_cost(row)
    return {**row, 'cost_usd': charged} if charged else None


def _pass_cost(row: dict[str, Any]) -> int | float:
    if (row.get('usage') or {}).get('reused'):
        return 0
    return sum(_usage_cost(call) for call in row.get('calls') or []) or _usage_cost(row)


def _run_agrees(run: dict[str, Any]) -> dict[str, Any] | None:
    """An answer that didn't say what it cost has its charge in charge_not_known (decide.py). With tokens and neither, something is missing. A cost of
    exactly 0 is none: a request that ended with an error can cost nothing."""
    usage = run.get('usage') or {}
    if usage.get('cost_usd') or usage.get('reused') or _elsewhere(run):
        return None
    retried = sum(row.get('cost_usd') or 0 for row in (run.get('figure_passes') or {}).get('cut_off_retries') or [])
    charged = max(sum(_pass_cost(row) for row in run.get('passes') or []), retried)
    if charged:
        return {**run, 'usage': {**usage, 'cost_usd': charged}}
    sent = usage.get('cost_usd') is None and (usage.get('prompt_tokens') or usage.get('completion_tokens'))
    return {**run, 'charge_not_known': {'worst_usd': 0}} if sent and not run.get('charge_not_known') else None


def _rows_agree(entries: str, cost: str) -> Callable[[dict[str, Any]], dict[str, Any] | None]:
    """For a step with a row for each of its requests. earlier_cost_usd has what an earlier start of the step paid, whose rows can be here too."""

    def agree(step: dict[str, Any]) -> dict[str, Any] | None:
        if step.get('cost_usd') or _elsewhere(step):
            return None
        charged = sum(row.get(cost) or 0 for row in step.get(entries) or [])
        return {**step, 'cost_usd': charged} if charged > (step.get('earlier_cost_usd') or 0) else None

    return agree


_USAGE = _fields(cost_usd=_money, reused=_kind(bool, str))  # reused: true, or the stopped run that has the charge
_ORIGIN = {'response_from': _kind(str), 'own_reply': _kind(bool)}
_CALLS = _rows(_fields(usage=_USAGE, worst_usd=_money))
RUN = _agreeing(
    _fields(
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
    ),
    _run_agrees,
)
ATTEMPTS = _rows(_agreeing(_fields(cost_usd=_money, worst_usd=_money, usage=_USAGE), _attempt_agrees))


def _step(entries: str) -> Clean:
    rows = _rows(_fields(cost_usd=_money, worst_usd=_money))
    fields = _fields(
        **_ORIGIN,
        cost_usd=_money,
        earlier_cost_usd=_money,
        in_flight=_FLYING,
        stopped_in_flight=_FLYING,
        **{entries: rows},
    )
    return _agreeing(fields, _rows_agree(entries, 'cost_usd'))


PAGES, LANGUAGE = _step('pages'), _step('requests')
CHECK = _fields(cost_usd=_money, worst_usd=_money, earlier_cost_usd=_money)
SUGGESTION = _agreeing(
    _fields(cost_usd=_money, worst_usd=_money, earlier_cost_usd=_money, calls=_rows(_fields(cost=_money))),
    _rows_agree('calls', 'cost'),
)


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


def _cost_in(key: str, data: Any) -> int | float:
    """What a source that can be read says this folder paid."""
    if isinstance(data, list):
        return sum(row.get('cost_usd') or 0 for row in data)
    if not isinstance(data, dict) or _elsewhere(data):
        return 0
    return _usage_cost(data) if key == 'run' else data.get('cost_usd') or 0


def _hides(R: str, source: Source, part: Any, rd: Reader) -> bool:
    """Whether a record has this part without a cost while the file that it was made from has one. The file is read only then. A reply from elsewhere
    and a run without the AI have none to say."""
    if _cost_in(source.key, part) or _elsewhere(part) or (isinstance(part, dict) and part.get('no_model')):
        return False
    return bool(_cost_in(source.key, _file(R, source, rd)[0]))


def _kept(R: str) -> list[str]:
    """The files of costs that couldn't be read and were kept in this folder under another name. Those of a folder in it are kept here too."""
    try:
        names = os.listdir(R)
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError:
        return [source.file for source in SOURCES]
    own = {os.path.basename(source.file) for source in SOURCES}
    return [name for name in names if UNREADABLE in name and name.split(UNREADABLE)[0] in own]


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
    # a file that was kept has costs that no newer file and no record says anything about, whatever else is whole
    whole = whole and not _kept(R)
    if isinstance(record, dict):
        parts = {source.key: _from_record(record, source.key) for source in SOURCES}
        for source in SOURCES:
            if parts[source.key] is None:
                data, good = _file(R, source, rd)
                whole = whole and good
                if source.key == 'ai_check':  # a check made after the PDF was finished
                    parts[source.key] = data
            elif _hides(R, source, parts[source.key], rd):
                whole = False
        return Read(record, parts, whole and not is_part(record.get('ai_call')))
    parts = {}
    for source in SOURCES:
        parts[source.key], good = _file(R, source, rd)
        whole = whole and good
    return Read(None, parts, whole)


def is_part(ai_call: Any) -> bool:
    """Whether a record's `ai_call` says that a part of what the PDF has cost can't be read (lib/origin.py in_run)."""
    return isinstance(ai_call, dict) and bool(ai_call.get(NOT_ALL))


def was_paid(run: dict[str, Any]) -> bool:
    """Whether run.json says that its AI request was charged, or may have been. An amount that can't be read is no sign that it cost nothing."""
    usage = run.get('usage')
    cost = usage.get('cost_usd') if isinstance(usage, dict) else usage
    return bool(run.get('charge_not_known')) or not _money(cost)[1] or bool(_usage_cost(RUN(run)[0] or {}))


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


class Fault(NamedTuple):
    path: str
    held: Any  # what the file holds; None when it isn't JSON at all
    good: Any  # what of it can be read


def faults(R: str) -> list[Fault]:
    """The files that make a folder's costs unreadable, those that were kept under another name included. None are named when only the record's own
    ai_call says so."""
    record, whole = _record(R, _NOT_READ, load)
    path = os.path.join(R, RECORD)
    out = [] if whole else [Fault(path, load(path), record)]
    hiding = [x for x in SOURCES if isinstance(record, dict) and _from_record(record, x.key) is not None]
    if not out and any(_hides(R, source, _from_record(record, source.key), load) for source in hiding):
        out.append(Fault(path, record, None))
    for source in SOURCES:
        if source not in hiding:
            good, whole = _file(R, source, load)
            if not whole:
                path = os.path.join(R, source.file)
                out.append(Fault(path, load(path), good))
    for name in _kept(R):
        source = next(x for x in SOURCES if os.path.basename(x.file) == name.split(UNREADABLE)[0].split(os.sep)[-1])
        path = os.path.join(R, name)
        out.append(Fault(path, load(path), source.clean(load(path))[0]))
    return out


def refuse(R: str) -> None:
    if unreadable(R):
        from lib import damage

        raise Unreadable(damage.pdf_costs(R).text)


def for_step(R: str, saved: bool = False) -> str:
    """The run folder of a step's script, before it reads or writes anything in it. Costs that can't be read end the script with the reason.
    saved: the step only uses a saved answer. It may go on once every damaged file was kept (keep_all), because it sends nothing."""
    if unreadable(R) and not (saved and not _not_kept(R)):
        from lib import damage

        sys.exit(f'refused before any AI request: {damage.pdf_costs(R, terminal=True).text}')
    return R


def _bytes(path: str) -> bytes:
    with open(path, 'rb') as file:
        return file.read()


def _not_kept(R: str) -> list[tuple[Source, Any]]:
    """The damaged files of costs that have no copy under another name yet, each with what of it can be read."""
    out, kept = [], _kept(R)
    for source in SOURCES:
        data, whole = _file(R, source, load)
        path, base = os.path.join(R, source.file), os.path.basename(source.file)
        if not whole:
            copies = [os.path.join(R, name) for name in kept if name.split(UNREADABLE)[0] == base]
            if not os.path.isfile(path) or not any(_bytes(copy) == _bytes(path) for copy in copies):
                out.append((source, data))
    return out


def _new_name(source: Source) -> str:
    return os.path.basename(source.file) + UNREADABLE + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')


def keep_all(R: str, run_too: bool = False) -> list[str]:
    """Every damaged file of costs is copied under another name, and the steps go on with what of it can be read. The new names. All or nothing: an
    OSError when one can't be kept, and then the folder is as it was. Before a PDF is finished from its saved reply (lib/savedreply.py), and before
    the record is written, which would have nothing about them (run_too).
    run_too: run.json too. Otherwise only its copy is made, because decide.py needs what it says of the reply, and writes a new one."""
    todo = _not_kept(R)
    kept: list[tuple[str, str]] = []  # (the file, its copy)
    changed: list[str] = []  # the files that may no longer be as they were: only these are put back from their copies
    try:
        for source, _ in todo:
            path, copy = os.path.join(R, source.file), os.path.join(R, _new_name(source))
            kept.append((path, copy))
            shutil.copy2(path, copy)
        for (source, data), (path, _) in zip(todo, kept):
            if source.key == 'run' and (data is None or not run_too):
                continue  # one that can't be read at all stops the report
            if data is not None:
                with open(path + '.new', 'w', encoding='utf-8') as file:
                    json.dump(data, file, ensure_ascii=False, indent=1)
            changed.append(path)
            if data is None:
                os.remove(path)
            else:
                os.replace(path + '.new', path)
    except OSError:
        for path, copy in kept:
            for left in (path + '.new', copy):
                with contextlib.suppress(OSError):
                    if left == copy and path in changed:
                        os.replace(copy, path)
                    else:
                        os.remove(left)
        raise
    return [os.path.basename(copy) for _, copy in kept]


def keep_or_stop(R: str, run_too: bool = False) -> None:
    """keep_all() for a script, which ends with the reason when a file can't be kept."""
    try:
        kept = keep_all(R, run_too)
    except OSError as e:
        sys.exit(
            f"refused: a damaged file of costs can't be kept under another name ({e.strerror}). Nothing was changed."
        )
    for name in kept:
        print(f"note: this PDF's saved cost record is damaged; the damaged file is kept as {name}")


def main(args: list[str]) -> None:
    if len(args) != 2 or args[0] not in ('check', 'keep'):
        sys.exit('usage: python3 -m lib.costread check|keep <run folder>')
    if args[0] == 'keep':
        keep_or_stop(args[1], run_too=True)
    elif unreadable(args[1]):
        from lib import damage

        sys.exit(f'refused: {damage.pdf_costs(args[1], terminal=True).text}')


if __name__ == '__main__':
    main(sys.argv[1:])
