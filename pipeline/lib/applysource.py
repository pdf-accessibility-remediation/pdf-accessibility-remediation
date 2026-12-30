"""lib/applysource.py: the settings that "Apply" starts a waiting run with (webapp/runs.py start_first_apply).

    settings(run_dir, source, own)   {OCR_LANG, INTAKE_REUSE, INTAKE, OUT: what the run stopped with}

run_api.sh writes them to review_stop.json when it stops for the review. A run that stopped before it wrote that file has none. When such a run has no
_intake/ either, it ran with INTAKE=off, and without that setting "Apply" would prepare the PDF anew: the reviewed decisions name the tags of the file
that was audited, which would then be another one. So INTAKE=off is given when the original PDF is exactly the file that was audited, and "Apply" is
refused in every other case.
"""

import hashlib
import json
import os
from typing import Any

KEPT = ('OCR_LANG', 'INTAKE_REUSE', 'INTAKE', 'OUT')
STOP = 'review_stop.json'
RUN_AGAIN = 'Nothing was changed. Start a new run of this PDF instead.'
DAMAGED = f"The settings this run stopped with can't be read, so its reviewed decisions can't be applied. {RUN_AGAIN}"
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


def settings(run_dir: str, source: str, own: str | None) -> dict[str, str]:
    """source: the original PDF that "Apply" would start from. own: the run's own copy of it, or None. Raises ValueError with the reason, in words for
    staff, when the run can't be applied as it was reviewed."""
    path = os.path.join(run_dir, STOP)
    if os.path.lexists(path):
        stop = _read(path)
        env = None if stop is None else stop.get('env') or {}
        if not isinstance(env, dict):
            raise ValueError(DAMAGED)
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
