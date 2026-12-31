"""review/notices.py: what a reopened review says about the finished PDF that it started from. Nothing here is a choice: no count of
decisions, no gap and no check reads it.

    now(run_dir, version_of)   {'joined_heading_check': …, 'decorative_caption_note': …}

Each is None, or {'sha256', 'version', 'count', 'pages', 'anchor'}:
  joined_heading_check       the joined headings in which words touch, for a person to listen to (lib/joinedheads.py)
  decorative_caption_note    the captions that became paragraphs because their pictures were hidden as decoration

They are read from the record of the finished PDF, and only while the file in the run's folder is the one that the record describes and the
one that the review session it came from recorded.
A result that is missing, was replaced or can't be read has no notice, and never stops a review.
"""

import os
import threading
from collections.abc import Callable
from typing import Any

from lib import joinedheads
from review.basics import load, sha256_file

JOINED, CAPTIONS = 'joined_heading_check', 'decorative_caption_note'
CAPTION_SECTION = 'decorative-captions'  # the report's section of these captions
# {run folder: (the two files as they were, the PDF's sha256, the record's part on its review, what the record says)}: nothing that depends on a
# session's own file, which changes without these two
_KEPT: dict[str, tuple[Any, str, dict[str, Any], dict[str, Any]]] = {}
_LOCK = threading.Lock()


def none() -> dict[str, Any]:
    return {JOINED: None, CAPTIONS: None}


def _mark(path: str) -> tuple[int, ...]:
    """Another mark after every write to the file and after every replacement of it."""
    at = os.stat(path)
    return at.st_dev, at.st_ino, at.st_size, at.st_mtime_ns, at.st_ctime_ns


def _pages(rows: list[dict[str, Any]]) -> list[int]:
    return sorted({n for n in (row.get('page') for row in rows) if type(n) is int and n > 0})


def _caption_rows(log: dict[str, Any]) -> list[dict[str, Any]]:
    rows = log.get('decorative_captions')
    return [row for row in rows if isinstance(row, dict) and row.get('obj')] if isinstance(rows, list) else []


def _output(run_dir: str, record: dict[str, Any]) -> tuple[str, str] | None:
    """The finished PDF's path and the sha256 that its record gives. Only a file of the run's own folder is one."""
    doc = record.get('document')
    name, sha = (doc.get('output'), doc.get('output_sha256')) if isinstance(doc, dict) else (None, None)
    if not isinstance(name, str) or not isinstance(sha, str) or not sha or name != os.path.basename(name):
        return None
    path = os.path.join(run_dir, name)
    return (path, sha) if os.path.isfile(path) else None


def _read(record: dict[str, Any]) -> dict[str, Any]:
    """{count, pages, anchor} for each notice. The anchor is '' (the report as a whole) unless exactly one section of the report is about it."""
    log = record.get('apply')
    log = log if isinstance(log, dict) else {}
    sections = record.get('sections') if isinstance(record.get('sections'), list) else []
    out = none()
    for key, rows, section in (
        (JOINED, joinedheads.listen_rows(log), 'headings'),
        (CAPTIONS, _caption_rows(log), CAPTION_SECTION),
    ):
        if rows:
            anchor = joinedheads.notice_target(sections, section) or ''
            out[key] = {'count': len(rows), 'pages': _pages(rows), 'anchor': anchor}
    return out


def _verified(run_dir: str) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    """(the PDF's sha256, the record's part on its review, what the record says), or None when the PDF isn't the one that the record describes.
    Kept while neither file changes."""
    record_path = os.path.join(run_dir, 'record.json')
    record_mark = _mark(record_path)
    with _LOCK:
        kept = _KEPT.get(run_dir)
    if kept and kept[0][0] == record_mark and _mark(kept[0][1]) == kept[0][2]:
        return kept[1:]
    record = load(record_path)
    found = _output(run_dir, record) if isinstance(record, dict) else None
    if not found:
        return None
    path, sha = found
    pdf_mark = _mark(path)
    if sha256_file(path) != sha:
        return None
    review, notes = {'review': record.get('review')}, _read(record)
    if (_mark(record_path), _mark(path)) != (record_mark, pdf_mark):
        return None  # replaced while it was read
    with _LOCK:
        _KEPT[run_dir] = ((record_mark, path, pdf_mark), sha, review, notes)
    return sha, review, notes


def now(run_dir: str, version_of: Callable[[dict[str, Any]], tuple[str, str | None]]) -> dict[str, Any]:
    """The notices of the result that is in the run's folder at this moment. version_of({'review': …}), given the record's part on its review: the
    result's name for staff, and the sha256 that the review session it came from recorded for its PDF (None: not recorded). It is asked every time,
    as the session has a file of its own; the record and the PDF are read again only when one of them has changed."""
    try:
        found = _verified(os.path.abspath(run_dir))
        if not found:
            return none()
        sha, review, notes = found
        version, session_sha = version_of(review)
        if session_sha not in (None, sha):
            return none()
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return none()
    return {
        key: {'sha256': sha, 'version': version, **note, 'pages': list(note['pages'])} if note else None
        for key, note in notes.items()
    }
