"""review/altapplied.py (#227): an edit by hand that changed alt texts only, looked at again after the pipeline's own steps ran on it. No AI.

    python3 -m review.altapplied RUN_DIR INPUT.pdf     # run_api.sh, before it stops for the review

lib/altonly.py proves about the edited file that nothing but alt texts differs from the PDF it was made from. The pipeline then applies its work order
to that file, and its steps may change more: they repair and tag what they find. So the work order of this run is applied here once, to a file that is
thrown away, and the result is compared with the earlier PDF. Only when that comparison also finds nothing but alt texts does the review open with the
changed alt texts alone (core.alt_only()). In every other case, and on any error, it is the full review.

    after_apply(run, pdf)      writes the answer into hand_edit.json (core.ALT_APPLIED) and returns it; None when there is nothing to ask
    finished(he, pdf, review)  the same comparison with the finished PDF, for the report
"""

import os
import sys
import tempfile
from typing import Any

if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import altonly, handedit
from review import core, restorelines

ORDER = 'workorder.ai.json'  # the order that the review starts from


def _parent_pdf(he: dict) -> str | None:
    """The PDF that the edited copy was made from, or None where it is not the same file any more."""
    parent = he.get('parent') or {}
    path = os.path.join(parent.get('run') or '', parent.get('output') or '')
    if not parent.get('run') or not os.path.isfile(path) or core.sha256_file(path) != he.get('base_sha256'):
        return None
    return path


def _applied(run: str, he: dict, pdf: str) -> dict[str, Any]:
    order = os.path.join(run, ORDER)
    out: dict[str, Any] = {
        'same': False,
        'reasons': [],
        'input_sha256': core.sha256_file(pdf),
        'parent_sha256': he['base_sha256'],
        'workorder_sha256': core.sha256_file(order),
    }
    parent = _parent_pdf(he)
    if parent is None:
        out['reasons'] = ['the PDF that it was made from is not there any more, or it changed']
        return out
    with tempfile.TemporaryDirectory() as folder:
        result = os.path.join(folder, 'applied.pdf')
        code, _log = core.run_apply(pdf, core.load(order), result, role='handedit')
        if code != 0 or not os.path.isfile(result):
            out['reasons'] = [f'the work order could not be applied (exit {code})']
            return out
        found = altonly.prove_alt_only(parent, result)
    out.update(same=found['same'], reasons=found['reasons'])
    return out


def after_apply(run: str, pdf: str) -> dict[str, Any] | None:
    """What applying the run's work order to the edited PDF changes besides alt texts. Only asked about an edit that could have the short review."""
    path = os.path.join(run, '_handedit', 'hand_edit.json')
    he = core.load(path)
    if not isinstance(he, dict) or handedit.known_alt_rows(he) is None:
        return None
    he[core.ALT_APPLIED] = _applied(run, he, pdf)
    core.save(path, he)
    return he[core.ALT_APPLIED]


def finished(he: dict, pdf: str, review: dict | None) -> dict[str, Any] | None:
    """{'same', 'reasons'} for the finished PDF, when the review could open with the changed alt texts alone and the person changed nothing else. None
    otherwise: then other changes are expected. review: review.json, with its `changes`."""
    if core.alt_only(he) is None:
        return None
    others = [c for c in (review or {}).get('changes') or [] if str(c.get('where')).split('.')[0] != 'alt']
    if others or (review or {}).get(restorelines.KEY):
        return None
    parent = _parent_pdf(he)
    if parent is None:
        return {'same': False, 'reasons': ['the PDF that it was made from is not there any more, or it changed']}
    found = altonly.prove_alt_only(parent, pdf)
    return {'same': found['same'], 'reasons': found['reasons']}


def main(argv: list[str]) -> None:
    got = after_apply(argv[0], argv[1])
    if got is None:
        return
    if got['same']:
        print('  the edit changed alt texts only: the review opens with them')
    else:
        print(f"  the pipeline's steps change more than alt texts ({got['reasons'][0]}): the review opens in full")


if __name__ == '__main__':
    main(sys.argv[1:])
