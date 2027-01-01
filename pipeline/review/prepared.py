"""review/prepared.py: the last local step before a first review: the review page's data (review_items.json). No AI, no cost.

    page(run, pdf)       writes it from the AI's order (review_workorder.py --prepare, which run_api.sh runs when it stops for the review)
    ready(run)           whether the review can open: both files can be read, and neither is older than what it was made from
    make(run, original)  does that step again for a run that was interrupted before it had finished, as run_api.sh does it (review_workorder.py --serve
                         --original, which the app's "Open the review page" runs). Ends the program with "refused: …" when it can't

run_api.sh copies the finished order to workorder.ai.json, notes the settings in run.json (lib/replay.py stop) and prepares the page. An interruption
in between left a run that waits for its review and couldn't be opened. "Ask the AI again" goes through the same steps, so the files of the first stop
can be there and be older than the new answers.
"""

import json
import os
import shutil
import sys
import time
from typing import Any

from lib import plainerrors
from lib.damage import NEW_RUN
from lib.staffwords import PERSISTS

ORDER, FINAL, ITEMS = 'workorder.ai.json', 'workorder.json', 'review_items.json'
ANSWERS = ('language_run.json', 'page_reads_run.json')  # what "Ask the AI again" brings, before it goes into the order
OTHER_PDF = (
    "The review page can't be prepared because the PDF isn't the one that the decisions were made for. Nothing was changed. "
    f'To continue, {NEW_RUN} {PERSISTS}'
)


def failed(error: BaseException) -> str:
    return (
        f"The review page couldn't be prepared{plainerrors.because(error)}. Nothing was sent to the AI service, and everything that was saved before is "
        f'kept. To continue, select "Open the review page" again. {PERSISTS}'
    )


class OtherPdf(ValueError):
    """The PDF that the page would be made from isn't the audited one."""


def _object(path: str) -> dict[str, Any] | None:
    try:
        with open(path, encoding='utf-8') as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _time(path: str) -> int:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


def _order_ready(run: str) -> bool:
    order = os.path.join(run, ORDER)
    newest = max(_time(os.path.join(run, name)) for name in ANSWERS)
    return _time(order) >= newest and _object(order) is not None


def ready(run: str) -> bool:
    items = os.path.join(run, ITEMS)
    return _order_ready(run) and _time(items) >= _time(os.path.join(run, ORDER)) and _object(items) is not None


def page(run: str, pdf: str) -> dict[str, Any]:
    from review import core, sessions

    data = core.prepare(run, pdf)
    basis = sessions.first_basis(run, pdf)  # the run id: the page's browser draft is this run's alone
    data['session'] = {'key': f'{basis["run_id"]}:001', 'id': '001', 'first': True, 'name_default': 'Session 1'}
    core.save(os.path.join(run, ITEMS), data)
    return data


def _input(run: str, original: str) -> str:
    """The PDF that the pipeline worked on, chosen as run_api.sh does (PSRC). OtherPdf when it isn't the audited one."""
    from review import core

    kept = (os.path.join(run, '_intake', 'intake.pdf'), os.path.join(run, '_handedit', 'input.pdf'))
    pdf = next((path for path in kept if os.path.isfile(path)), original)
    source = (_object(os.path.join(run, '_audit', 'digest.json')) or {}).get('source')
    if not isinstance(source, dict) or source.get('sha256') != core.sha256_file(pdf):
        raise OtherPdf(pdf)
    return pdf


def _copy_order(run: str) -> None:
    final, order = os.path.join(run, FINAL), os.path.join(run, ORDER)
    if _object(final) is None:
        raise ValueError("the finished work order can't be read")
    part = f'{order}.{os.getpid()}.part'
    shutil.copyfile(final, part)
    os.replace(part, order)


def _hand_edit(run: str, original: str, pdf: str) -> None:
    """What only a PDF edited by hand has at its stop: whether its short review is enough (run_api.sh, review/altapplied.py), and where "Apply" finds
    it, because it is in neither the folder of originals nor that of uploads."""
    from lib import applysource, resumepass
    from review import altapplied, core

    edit = _object(os.path.join(run, '_handedit', 'hand_edit.json'))
    if edit is None:
        return
    if core.ALT_APPLIED not in edit and os.path.basename(pdf) != 'intake.pdf':
        try:
            altapplied.after_apply(run, pdf)
        except Exception as error:  # noqa: BLE001  the full review opens
            plainerrors.note('whether only alt texts changed could not be checked, so the review opens in full', error)
    stop = os.path.join(run, applysource.STOP)
    if not os.path.lexists(stop):
        env = {'OUT': (edit.get('parent') or {}).get('output')}
        if not os.path.lexists(os.path.join(run, '_intake')):
            env['INTAKE'] = 'off'
        name = os.path.basename(os.path.dirname(os.path.abspath(run)))
        kept = {'src': original, 'name': name, 'env': {key: value for key, value in env.items() if value}}
        resumepass.write_atomic(stop, json.dumps(kept, indent=1))


def make(run: str, original: str) -> None:
    from lib import replay

    started = time.time()
    print('▶ review: page images (no model)', flush=True)  # run_api.sh's own words for this step
    try:
        pdf = _input(run, original)
        if not _order_ready(run):
            _copy_order(run)
        _hand_edit(run, original, pdf)
        noted = _object(os.path.join(run, 'run.json')) or {}
        if not noted.get('decision_settings') or noted.get('saved_stop'):
            replay.stop(run, os.path.join(run, '_audit'), original, pdf)
        page(run, pdf)
    except OtherPdf as error:
        plainerrors.note('the review page was not prepared', error)
        sys.exit(f'refused: {OTHER_PDF}')
    except (Exception, SystemExit) as error:  # noqa: BLE001  whatever it was, the person reads why and what to do
        plainerrors.note('the review page was not prepared', error)
        sys.exit(f'refused: {failed(error)}')
    print(f'  ✓ review: page images (no model): {time.time() - started:.1f}s', flush=True)
