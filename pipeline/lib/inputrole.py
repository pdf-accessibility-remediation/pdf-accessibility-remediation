"""inputrole.py: which file a run's apply.py and verify.py work on (#223 (Report page: make the page cleaner and easier to
read), review 02 H2 and H3).

    original  the book's own PDF, as it was given (a tagged book that intake left alone)
    intake    intake's result (_intake/intake.pdf): OCR and the auto-tagger's tags, made by the pipeline
    handedit  a PDF a person edited and brought back (_handedit/input.pdf)

run_api.sh chooses the input in one place (PSRC) and passes its role to apply.py and verify.py as `--role=…`. A missing or
unknown role is never read as the original: apply.py's leftover-text step runs only on `original`, and verify.py records
the role with the input's sha256 so that the report can tell what the run itself left untagged from what the original
did. The review page's trial runs and drafts, and a session's re-apply, have no PSRC: of_run() works the role out from
sha256, never from a path alone.
"""

import os, json, hashlib

from lib import applysource

ROLES = ('original', 'intake', 'handedit')


def take(argv, prog, also=()):
    """(role or None, the other arguments): `--role=X` taken out of argv. An unknown role, or any other `--` argument not
    named in also, stops the program (exit 2), so a typo can't turn into a run with no role."""
    role, rest = None, []
    for a in argv:
        if a.startswith('--role='):
            v = a.split('=', 1)[1]
            if v not in ROLES:
                raise SystemExit(f'{prog}: unknown input role {v!r} (one of {", ".join(ROLES)})')
            role = v
        elif a.startswith('--') and not any(a == x or a.startswith(x + '=') for x in also):
            raise SystemExit(f'{prog}: unknown argument {a!r}')
        else:
            rest.append(a)
    return role, rest


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def _load(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def edited_original(pdf):
    """#227: is pdf the run's _handedit/input.pdf, made from the book's own PDF and not from a remediated result (hand_edit.json beside it)?"""
    return (
        os.path.basename(pdf) == 'input.pdf'
        and (_load(os.path.join(os.path.dirname(pdf), 'hand_edit.json')) or {}).get('base') == 'original'
    )


def edited_result(pdf: str) -> bool:
    """#227: is pdf, the input of a run with the role 'handedit', made from a remediated result and not from the book's own PDF (hand_edit.json beside it)?"""
    return (_load(os.path.join(os.path.dirname(pdf), 'hand_edit.json')) or {}).get('base') != 'original'


def original_shas(R):
    """The sha256 of the run's original PDF, from every place the run records it (the record, intake's record, the file
    the review stop names). Several when the run was made again from the same original: they are the same value."""
    out = set()
    rec = _load(os.path.join(R, 'record.json')) or {}
    out.add(((rec.get('document') or {}).get('sha256')))
    out.add((((_load(os.path.join(R, '_intake', 'intake.json')) or {}).get('original')) or {}).get('sha256'))
    src = applysource.source_of(_load(os.path.join(R, 'review_stop.json')))
    if src and os.path.isfile(src):
        try:
            out.add(sha256_file(src))
        except OSError:
            pass  # unreadable now: the recorded sha256s still name the original
    return out - {None, ''}


def handedit_shas(R):
    """The sha256 of a hand-edited run's input, from _handedit/hand_edit.json: the edited file as brought back, and the
    copy with stale alt text removed when handedit.py made one (input.pdf). A hand edit's record names the edited file as
    its document, so it must be told apart before the original is tried (review 04 N1)."""
    he = _load(os.path.join(R, '_handedit', 'hand_edit.json'))
    if not isinstance(he, dict):
        return set()
    return {(he.get(k) or {}).get('sha256') for k in ('edited', 'input') if isinstance(he.get(k), dict)} - {None, ''}


def of_run(R, pdf):
    """The role of pdf as run R's input, worked out from sha256: the run's intake result, its hand-edited input (with or
    without input.pdf), or its original. None when it is none of them (or can't be read): the leftover-text step then
    doesn't run. R may be the run's reviews folder, where "Review again" works."""
    if os.path.basename(os.path.normpath(R)) == 'reviews':
        R = os.path.dirname(os.path.normpath(R))
    try:
        s = sha256_file(pdf)
    except OSError:
        return None
    p = os.path.join(R, '_intake', 'intake.pdf')
    if os.path.isfile(p):
        try:
            if sha256_file(p) == s:
                return 'intake'
        except OSError:
            pass  # unreadable: not intake's file, the next candidates decide
    if s in handedit_shas(R):
        return 'handedit'
    p = os.path.join(R, '_handedit', 'input.pdf')
    if os.path.isfile(p):
        try:
            if sha256_file(p) == s:
                return 'handedit'
        except OSError:
            pass  # unreadable: the original's recorded sha256s decide
    return 'original' if s in original_shas(R) else None
