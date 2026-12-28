"""review/ahead.py: what the review page needs, worked out before it opens and kept in the review's _audit.

    untaggable(R, run_dir, data, ai, digest, items)   core.lang_untaggable(), read from _audit while nothing that it depends on has changed
    ready(R, run_dir, groups)                         that, and "Suggested Groups" where nobody waits for the page: as a run stops for its first review

Both are helps: when one can't be worked out here, the page works it out itself, as it did before.
"""
import hashlib
import json
import os
import tempfile
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from lib import c2groups
from review import core

FILE = 'lang_untaggable.json'          # in the review's _audit
PACKAGES = ('pikepdf', 'pdfplumber', 'pypdfium2')
PAIRS = ('runs',)                      # {(page, MCID): words}: JSON has no such keys, so it is kept as a list of pairs


def _code() -> str:
    """The code that makes the result: every lib/*.py and the review's own. More than is strictly needed: too much costs one reading."""
    lib = os.path.join(core.HERE, 'lib')
    files = [os.path.join(lib, n) for n in sorted(os.listdir(lib)) if n.endswith('.py')]
    files += [os.path.join(core.HERE, 'review', n) for n in ('addform.py', 'ahead.py', 'core.py')]
    h = hashlib.sha256()
    for path in files:
        with open(path, 'rb') as f:
            h.update(os.path.basename(path).encode() + b'\0' + f.read() + b'\0')
    for package in PACKAGES:
        try:
            h.update(f'{package} {version(package)}\0'.encode())
        except PackageNotFoundError:
            h.update(f'{package} none\0'.encode())
    return h.hexdigest()


def _file(path: str | None) -> str | None:
    return core.sha256_file(path) if path and os.path.isfile(path) else None


def untaggable_key(R: str, run_dir: str | None, data: dict, ai: dict, digest: dict, items: list) -> str:
    """Everything core.lang_untaggable() reads: the review's PDF; the finished PDF with the language decisions and results of its record; the
    AI's whole order; the trial run's file; the pages rewritten from OCR; the language rows; and the code."""
    from lib import langtrial
    rec = core.load(os.path.join(run_dir, 'record.json')) if run_dir and run_dir != R else None
    rec = rec if isinstance(rec, dict) else {}
    out = (rec.get('document') or {}).get('output')
    rows = [[c.get('form_key'), it.get('loc'), c.get('current')] for it in items or [] if it.get('kind') == core.LANG_KIND for c in [it.get('context') or {}]]
    return core.sha_json({
        'code': _code(),
        'pdf': _file(data.get('pdf')),
        'output': _file(os.path.join(run_dir, out)) if run_dir and out else None,
        'decided': (rec.get('workorder') or {}).get('language_parts'),
        'applied': (rec.get('apply') or {}).get('language_parts'),
        'ai': ai,
        'trial': _file(os.path.join(R, langtrial.TRIAL_FILE)),
        'rewritten': sorted(core.rewritten_pages(ai, digest)),
        'rows': rows,
    })


def pack(result: dict) -> dict:
    return {**result, **{name: [[list(key), words] for key, words in result[name].items()] for name in PAIRS}}


def unpack(kept: dict) -> dict:
    return {**kept, **{name: {tuple(key): words for key, words in kept[name]} for name in PAIRS}}


def untaggable(R: str, run_dir: str | None, data: dict, ai: dict, digest: dict, items: list) -> dict[str, Any]:
    """core.lang_untaggable(), kept. The answer is the caller's own to change. A reading that failed in part is never kept."""
    folder = os.path.join(R, '_audit')
    path = os.path.join(folder, FILE)
    try:
        key = untaggable_key(R, run_dir, data, ai, digest, items)
    except (OSError, TypeError, ValueError):
        return core.lang_untaggable(R, run_dir, data, ai, digest, items)
    try:
        old = core.load(path)
        if isinstance(old, dict) and old.get('key') == key:
            return unpack(old['result'])
    except (OSError, ValueError, KeyError, TypeError):
        pass                                                      # a damaged file: read again
    trouble: list[str] = []
    got = core.lang_untaggable(R, run_dir, data, ai, digest, items, trouble=trouble)
    if not trouble and os.path.isdir(folder):
        try:
            core.save(path, {'key': key, 'result': pack(got)})
        except (OSError, TypeError, ValueError):
            pass                                                  # not kept: the next start reads the PDF again
    return got


def ready(R: str, run_dir: str | None = None, groups: bool = True) -> None:
    """Work out both for the review in R, from its files as the server will read them. groups: False for a review that a person is waiting
    for. The server then works out "Suggested Groups" while the page is open, so that they never hold the page back."""
    try:
        data = core.load(os.path.join(R, 'review_items.json'))
        ai = core.load(os.path.join(R, 'workorder.ai.json'))
        digest = core.load(os.path.join(R, '_audit', 'digest.json'), {}) or {}
        untaggable(R, run_dir, data, ai, digest, data['items'])
        if not groups or data.get('hand_edit') or not os.path.isfile(data.get('pdf') or ''):
            return
        auto = core.auto_rows(R, data, ai, digest, run_dir)
        with tempfile.TemporaryDirectory(prefix='suggested-') as folder:
            job = os.path.join(folder, 'job.json')
            with open(job, 'w', encoding='utf-8') as f:
                json.dump(core.suggested_job(R, data, ai, digest, auto), f, ensure_ascii=False)
            c2groups.apart(job, os.path.join(R, '_audit'))
    except Exception as e:                                        # noqa: BLE001  a help, never a reason that a review can't open
        print(f'  the review page will work out its suggested groups itself ({type(e).__name__})', flush=True)
