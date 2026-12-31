"""lib/langrecord.py: the language step's own record (language_run.json) for the review page and the report, when it may be damaged.

The AI's language suggestions are in the work order, so a damaged record takes none of them away. What only the record has is the text around each word
form, and the lists of the forms that weren't sent, those the AI gave no reading for and those left out. How many weren't sent is in the step's
estimate too, so the acceptance of those forms (#159) is still asked for.

    record(R)       what of it can be read, {} without one. A lost one has the estimate's counts of the forms that weren't sent, without their list
    lost(R)         whether a part of it that the review shows can't be read. A damaged amount alone is not: lib/costread.py has those
    held_back(lr)   record(R)'s forms that weren't sent, or a finished run's own; None without any
    refuse(R)       "refused: …" (SystemExit) when neither says whether any weren't
"""

import os
from typing import Any

from . import costread

FILE, ESTIMATE = 'language_run.json', 'language_estimate.json'
LOST = (  # in the report
    "**Saved record damaged:** a part of the saved record of the AI's language suggestions could not be read. Lists here may be incomplete: word forms that "
    "weren't sent to the AI, that it gave no reading for, or that were left out. Check the language tags of this PDF by hand."
)
_OBJECT, _LIST, _NUMBER, _TEXT = (costread._kind(kind) for kind in (dict, list, int, str))
_ROW = costread._rows(costread._fields())


def _by_key(kind: type) -> costread.Clean:
    """An object whose values are all of this kind, or none."""

    def clean(value: Any) -> tuple[Any, bool]:
        if value is None:
            return None, True
        if not isinstance(value, dict):
            return None, False
        kept = {k: v for k, v in value.items() if isinstance(v, kind)}
        return (value, True) if len(kept) == len(value) else (kept, False)

    return clean


def _list_of_forms(*numbers: str) -> costread.Clean:
    """{count, these numbers, forms: [{form}]}, or none: as a whole or not at all, because its words count what it lists."""

    def clean(value: Any) -> tuple[Any, bool]:
        if value is None:
            return None, True
        good = isinstance(value, dict) and all(type(value.get(name)) is int for name in ('count', *numbers))
        forms = value.get('forms') or [] if good else None
        good = isinstance(forms, list) and all(isinstance(x, dict) and isinstance(x.get('form'), str) for x in forms)
        return (value, True) if good else (None, False)

    return clean


_HELD = {
    'held_back_count': _NUMBER,
    'held_back_by_kind': _by_key(int),
    'held_back_sha': _TEXT,
    'held_back_why': _TEXT,
    'held_back_limit': _OBJECT,
}
_CLEAN = costread._fields(
    **_HELD,
    held_back=_LIST,
    contexts=_by_key(str),
    dropped=_ROW,
    older_answers=_by_key(dict),
    no_reading=_list_of_forms('no_reading', 'asked'),
    ocr_misreads=_list_of_forms(),
    excluded=_OBJECT,
    dictionary_rule=_OBJECT,
    estimate=costread._fields(forms=_NUMBER, local=_NUMBER, requests=_NUMBER),
    requests=_ROW,
    language_parts=_OBJECT,
)
_ESTIMATE = costread._fields(**_HELD, held_back=_NUMBER, forms=_NUMBER, local=_NUMBER, to_send=_NUMBER)


def _read(R: str) -> tuple[dict[str, Any], bool]:
    """(what of it can be read, whether that is all of it). Without one: whether a damaged one that was kept under another name lost anything."""
    path = os.path.join(R, FILE)
    data, whole = _CLEAN(costread.load(path))
    if data or costread.there(path):
        return data or {}, whole and bool(data)
    kept = [_CLEAN(costread.load(os.path.join(R, name))) for name in costread._kept(R) if name.startswith(FILE)]
    return {}, all(whole and copy for copy, whole in kept)


def _estimated(R: str) -> dict[str, Any]:
    """What the step's estimate says of the forms that weren't sent (0 of them too), under the record's names; {} when it doesn't."""
    est = _ESTIMATE(costread.load(os.path.join(R, ESTIMATE)))[0] or {}
    if est.get('held_back') is None:
        return {}
    counts = {name: est[name] for name in ('forms', 'local') if est.get(name) is not None}
    held = {name: est[name] for name in _HELD if est.get(name) is not None}
    return {**held, 'held_back_count': est['held_back'], 'to_send': est.get('to_send') or 0, 'estimate': counts}


def record(R: str) -> dict[str, Any]:
    data, whole = _read(R)
    if whole or data.get('held_back_count') is not None:
        return data
    est = _estimated(R)
    return {**data, **est, **({'estimate': data['estimate']} if data.get('estimate') else {})}


def lost(R: str) -> bool:
    return not _read(R)[1]


def held_back(lr: dict[str, Any] | None) -> dict[str, Any] | None:
    """{count, by_kind, forms (the first 200), sha, why, limit}."""
    if not isinstance(lr, dict) or not lr.get('held_back_count'):
        return None
    return {
        'count': lr['held_back_count'],
        'by_kind': lr.get('held_back_by_kind') or {},
        'forms': [form for form in lr.get('held_back') or [] if isinstance(form, str)][:200],
        'sha': lr.get('held_back_sha'),
        'why': lr.get('held_back_why') or 'forms',
        **({'limit': lr['held_back_limit']} if lr.get('held_back_limit') else {}),
    }


def refuse(R: str) -> None:
    if lost(R) and record(R).get('held_back_count') is None:
        raise SystemExit(
            "refused: the record of the language suggestions is damaged, so it can't be told whether any word forms weren't sent to the AI. "
            'Nothing was changed.'
        )
