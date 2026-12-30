"""lib/applysource.py: the settings that "Apply" starts a waiting run with (webapp/runs.py start_first_apply), and "Ask the AI again" too.

    settings(run_dir, source, own)   {OCR_LANG, INTAKE_REUSE, INTAKE, OUT: what the run stopped with}
    stopped(run_dir)                 all that run_api.sh wrote when the run stopped, or {} for a run without that file
    stopped_for_retry(run_dir)       the same for "Ask the AI again" (run_api.sh, webapp/spend.py, lib/aistatus.py), with its own words
    source_of(stop)                  the original's path in that record as it was read, or '' (for a name on a page: never an error)

run_api.sh writes them to review_stop.json when it stops for the review. A run that stopped before it wrote that file has none. When such a run has no
_intake/ either, it ran with INTAKE=off, and without that setting "Apply" would prepare the PDF anew: the reviewed decisions name the tags of the file
that was audited, which would then be another one. So INTAKE=off is given when the original PDF is exactly the file that was audited, and "Apply" is
refused in every other case.

A file that is there is taken as a whole or not at all. A record without "env" is one that keeps no settings. An "env" that is there but isn't names with
text beside them, each on one line, is damaged: "Apply" is refused, because the settings the reviewed decisions were made with are lost. So is "Ask the AI again",
which would run with other settings and could write the record again as if nothing were missing.
"""

import hashlib
import json
import os
import re
from typing import Any

KEPT = ('OCR_LANG', 'INTAKE_REUSE', 'INTAKE', 'OUT')
STOP = 'review_stop.json'
NAME = re.compile(r'[A-Z][A-Z0-9_]*')
RUN_AGAIN = 'Nothing was changed. Start a new run of this PDF instead.'
DAMAGED = f"The settings this run stopped with can't be read, so its reviewed decisions can't be applied. {RUN_AGAIN}"
RETRY_DAMAGED = f"The settings this run stopped with can't be read, so the AI can't be asked again. {RUN_AGAIN}"
NOT_KNOWN = f"This run doesn't say which PDF was reviewed, so its reviewed decisions can't be applied. {RUN_AGAIN}"
OTHER_PDF = (
    f"The original PDF isn't the file that was reviewed, so the reviewed decisions can't be applied to it. {RUN_AGAIN}"
)


def _read(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _sha256(path: str) -> str | None:
    try:
        with open(path, 'rb') as f:
            return hashlib.file_digest(f, 'sha256').hexdigest()
    except OSError:
        return None


def _text(value: Any) -> bool:
    """Whether it is text that a command can be given."""
    try:
        return isinstance(value, str) and b'\0' not in os.fsencode(value)
    except UnicodeEncodeError:
        return False


def _setting(key: Any, value: Any) -> bool:
    """Whether it is a setting's name with one line of text. run_api.sh reads one setting from each line, so a second line would be another one."""
    return isinstance(key, str) and bool(NAME.fullmatch(key)) and _text(value) and not re.search(r'[\r\n]', value)


def checked(stop: Any) -> dict[str, Any]:
    """The record of the stop as it was read from its file, when nothing in it is damaged. Else a ValueError."""
    if not isinstance(stop, dict) or not all(_text(stop[key]) for key in ('src', 'name') if key in stop):
        raise ValueError(DAMAGED)
    env = stop.get('env', {})
    if not isinstance(env, dict):
        raise ValueError(DAMAGED)
    if not all(_setting(key, value) for key, value in env.items()):
        raise ValueError(DAMAGED)
    return stop


def stopped(run_dir: str) -> dict[str, Any]:
    """What run_api.sh wrote when the run stopped for its review, or {} for a run that has no such file. Raises ValueError for a damaged one."""
    path = os.path.join(run_dir, STOP)
    return checked(_read(path)) if os.path.lexists(path) else {}


def stopped_for_retry(run_dir: str) -> dict[str, Any]:
    """stopped() before the AI is asked again. Raises ValueError with the reason, in words for staff."""
    try:
        return stopped(run_dir)
    except ValueError:
        raise ValueError(RETRY_DAMAGED) from None


def source_of(stop: Any) -> str:
    """The original's path in a record of the stop, whatever was read from its file; '' when it names none that can be used."""
    path = stop.get('src') if isinstance(stop, dict) else None
    return path if _text(path) else ''


def settings(run_dir: str, source: str, own: str | None) -> dict[str, str]:
    """source: the original PDF that "Apply" would start from. own: the run's own copy of it, or None. Raises ValueError with the reason, in words for
    staff, when the run can't be applied as it was reviewed."""
    if os.path.lexists(os.path.join(run_dir, STOP)):
        env = stopped(run_dir).get('env', {})
        return {key: value for key, value in env.items() if key in KEPT and value}
    if os.path.lexists(os.path.join(run_dir, '_intake')):
        return {}
    digest = _read(os.path.join(run_dir, '_audit', 'digest.json')) or {}
    audited = digest.get('source')
    audited = audited.get('sha256') if isinstance(audited, dict) else None
    if not audited or not isinstance(audited, str):
        raise ValueError(NOT_KNOWN)
    if any(_sha256(pdf) != audited for pdf in {source, own or source}):
        raise ValueError(OTHER_PDF)
    return {'INTAKE': 'off'}
