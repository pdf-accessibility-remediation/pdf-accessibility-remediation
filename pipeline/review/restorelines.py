"""review/restorelines.py: "Hidden Lines to Check", the lines that intake left hidden and a person may restore.

    offers(intake)                 the lines a person is asked about: [{id, page, text, why, say}]
    draft(rows, offered, saved)    the choices as review_decisions.json keeps them, checked against the run's own record

The auto-tagger hides some lines from screen readers. Intake gives back those it can prove, and records the rest with a reason
(lib/hiddenlines.py: hidden_lines.left in intake.json). Only two of the reasons are a person's to judge. Every other one says that the line
can't be read, can't be told apart, or was already handled, so it is never offered here.

A choice names the line by its page and its words. Two lines with the same page and the same words can't be told apart: neither is offered.
"""
import collections
import hashlib
from typing import Any

KEY = 'restore_hidden_lines'           # in review_decisions.json, the session's record, review.json and the reviewed work order
RESTORE, KEEP = 'restore', 'keep_hidden'
ROLES = ('P', 'H2', 'H3', 'H4', 'H5', 'H6')
SAY = {
    'edge': 'It stands near the edge of the page, but it does not look like a running head or a page number.',
    'words': 'The same words are hidden on other pages too.',
}
SENTENCES = {                          # the same two reasons, for a record that holds them as sentences
    'near the edge, but not like a running head or page number': 'edge',
    'the same words are hidden on other pages too': 'words',
}


def row_id(page: int, text: str) -> str:
    return f'hl:{page}:{hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]}'


def offers(intake: dict | None) -> list[dict[str, Any]]:
    left = ((intake or {}).get('hidden_lines') or {}).get('left')
    rows = [r for r in left if isinstance(r, dict) and type(r.get('page')) is int and isinstance(r.get('text'), str) and r['text'].strip()] if isinstance(left, list) else []
    ids = [row_id(r['page'], r['text']) for r in rows]
    times = collections.Counter(ids)
    out = []
    for i, r in zip(ids, rows):
        why = SENTENCES.get(str(r.get('why')), r.get('why'))
        if why in SAY and times[i] == 1:
            out.append({'id': i, 'page': r['page'], 'text': r['text'], 'why': why, 'say': SAY[why]})
    return sorted(out, key=lambda r: r['page'])


def _choice(row: Any) -> dict[str, Any] | None:
    """One choice with its five fields, or None when a field isn't what the page sends."""
    if not isinstance(row, dict) or type(row.get('page')) is not int or not isinstance(row.get('text'), str):
        return None
    if row.get('id') != row_id(row['page'], row['text']) or row.get('action') not in (RESTORE, KEEP):
        return None
    role = row.get('role') if row['action'] == RESTORE else 'P'
    if role not in ROLES:
        return None
    return {'id': row['id'], 'page': row['page'], 'text': row['text'], 'action': row['action'], 'role': role}


def draft(rows: Any, offered: list[dict], saved: Any = ()) -> list[dict[str, Any]]:
    """One choice for each line that the run's own record offers. A line chosen earlier stays (saved: the choices on disk), so that a choice
    isn't lost when a later record no longer lists the line."""
    known = {r['id'] for r in offered} | {r.get('id') for r in saved or () if isinstance(r, dict)}
    out = {}
    for row in rows if isinstance(rows, list) else []:
        choice = _choice(row)
        if choice and choice['id'] in known:
            out[choice['id']] = choice
    return sorted(out.values(), key=lambda r: (r['page'], r['id']))
