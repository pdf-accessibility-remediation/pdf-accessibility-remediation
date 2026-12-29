"""review/basics.py: what every module of the review step uses: its JSON files, a file's sha256, and the values a person types on a card.

It imports nothing from the review, so any module of it can import this one.
"""

import hashlib, json, os, re, threading
from typing import Any

LANG_KIND = 'Languages'  # the kind of a word form's card


def save(path: str | os.PathLike, obj: Any) -> None:
    """Through a temp file and os.replace, so a stop mid-write never leaves a cut-short JSON file. The temp file is this
    process and thread's own, so two writers never share one."""
    tmp = f'{path}.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(json.dumps(obj, ensure_ascii=False, indent=1))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load(path: str | os.PathLike, default: Any = None) -> Any:
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else default


def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return v  # left as it is: the check refuses it with its reason


def _rows(v):
    """A table card's Group Rows or Repeated Header Rows (#82): what the reviewer typed ("2, 5", counted from 1, as the card's
    row list counts) as the work order's row numbers (from 0). A list is already that. Anything that isn't a whole number
    from 1 up is kept as it is, so the check refuses it with its reason (as the move card does for its pages)."""
    if isinstance(v, list):
        return v
    out = []
    for t in re.split(r'[,\s]+', str(v or '').strip()):
        if t:
            out.append(int(t) - 1 if re.fullmatch(r'\d+', t) else t)
    return out


def table_value(it: Any) -> dict[str, Any]:
    """The six fields of a table card from a work-order item: the counts as they are, the row lists as the work order has them (from 0)."""
    it = it if isinstance(it, dict) else {}
    return {
        'header_rows': it.get('header_rows', 0),
        'header_cols': it.get('header_cols', 0),
        'title_rows': it.get('title_rows', 0),
        'note_rows': it.get('note_rows', 0),
        'group_rows': list(it.get('group_rows') or []),
        'repeat_rows': list(it.get('repeat_rows') or []),
    }
