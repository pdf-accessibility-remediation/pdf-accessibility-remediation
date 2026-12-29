"""blankpics.py: pictures that are white in every pixel, found before the AI is asked (#227, row 12).

An empty page of a scan is a Figure like any other, so the AI was sent a white image of it. The proof is lib/autoclear.py's own, which the review page
applies too: the picture is the only thing on its page, it is decoded in full, it has no mask, alt text, caption or link, and no text stands on the page.
What can't be read or proven stays a normal figure, with its image.

run.json records the pictures that an answer was given without an image of (RECORD), and a later reuse of the answer takes the record along. The proof
is never taken from there: a picture that is not proven today loses its decision, and a person makes it.

    mark(figures, folder, path, pdf, pages)    sets blank: True on each proven figure of the digest; returns how many
    shown(figure)                              False for one whose image isn't sent
    record(figures, objs) / carried(run)       what run.json records, and what a saved answer takes with it
    without_image(kept, figures)               the pictures that the saved answer was given no image of
    settle(wo, figures, unseen, recorded)      the decisions about them, held against today's proof
    deferral(lost)                             the entry for a person about those that are not proven any more
    again(audit, run)                          the same proof for a work order that is applied without decide.py (run_api.sh, after a later step failed)

    python3 -m lib.blankpics AUDIT_DIR RUN_DIR      again()
"""

import json
import os
import sys
from collections.abc import Collection, Sequence
from typing import Any

from lib import autoclear, figpasses, resumepass, topics

RECORD = 'blank_pictures'
PROOF = 'autoclear.blank_picture'
LABEL = 'blank picture'  # the prompt's label for them (workorder_v20.md)
FOUND_BY, PIPELINE = 'found_by', 'pipeline'  # on a decoration entry that no AI wrote
NOTE = 'The AI did not name this picture. The pipeline found it: every pixel is white, and the picture stands alone on its page.'  # on its card
LOST = 'the picture was called blank without being sent, and today it is not proven blank'


def _all_white(image: str) -> bool:
    """A first look at the crop the audit saved, so the full proof is worked out only for a picture that can pass it."""
    from PIL import Image

    try:
        with Image.open(image) as picture:
            return all(low == 255 for low, _high in picture.convert('RGB').getextrema())
    except OSError:
        return False


def _proven(figure: dict[str, Any], path: str, pdf: Any, tags: autoclear.Tags, pages: Sequence[Any]) -> bool:
    card = {'ai': {'obj': figure['obj']}, 'page': figure['page']}
    try:
        autoclear.blank_picture(card, path, pdf, tags, pages[figure['page'] - 1], None, set(), set())
    except Exception:  # autoclear.No says why it isn't proven; anything else could not be read
        return False
    return True


def mark(figures: list[dict[str, Any]], folder: str, path: str, pdf: Any, pages: Sequence[Any]) -> int:
    white = [f for f in figures if f.get('image') and f.get('page') and _all_white(os.path.join(folder, f['image']))]
    if not white:
        return 0
    try:
        tags = autoclear.Tags(pdf)
    except Exception:  # no ParentTree to prove a tag's content by
        return 0
    proven = [f for f in white if _proven(f, path, pdf, tags, pages)]
    for figure in proven:
        figure['blank'] = True
    return len(proven)


def shown(figure: dict[str, Any]) -> bool:
    return bool(figure.get('image')) and not figure.get('blank')


def record(figures: list[dict[str, Any]], objs: Collection[str]) -> dict[str, Any]:
    """run.json's: the pictures left out of the request, each as a saved answer names a figure ([obj, page, width, height]), and what proved them."""
    return {
        'proof': f'{PROOF} {autoclear.VERSION}',
        'pictures': [figpasses.sig(f) for f in figures if f['obj'] in objs],
    }


def carried(run: dict[str, Any]) -> dict[str, Any]:
    """What a saved answer takes with it into a later reuse, like ocrwords.carried()."""
    return {RECORD: run[RECORD]} if isinstance(run.get(RECORD), dict) else {}


def without_image(kept: dict[str, Any], figures: list[dict[str, Any]]) -> set[str]:
    """The pictures that the answer was given no image of: those on its record, or today's when it has none."""
    if RECORD in kept:
        return {row[0] for row in kept[RECORD].get('pictures') or []}
    return {f['obj'] for f in figures if f.get('image') and not shown(f)}


def _rows(value: Any) -> list[dict[str, Any]]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def settle(
    wo: dict[str, Any], figures: list[dict[str, Any]], unseen: Collection[str], recorded: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the dropped entries, the figures that lost their proof). wo: before its check, changed in place. unseen: without_image(). recorded: the answer
    has a record of them; without one, an entry with the prompt's label for a blank picture counts as given unseen.

    A picture that is proven blank today, and that no decision names, becomes decoration here, marked as found by the pipeline."""
    hidden = wo.get('artifacts') if isinstance(wo.get('artifacts'), dict) else {}
    rows = _rows(hidden.get('elements'))
    for row in rows:
        row.pop(FOUND_BY, None)  # only the entries made below have it, whatever an answer says
    gone, lost = _withdraw(wo, figures, unseen, recorded)
    named = {
        str(row.get('obj'))
        for part in (rows, *(_rows(wo.get(key)) for key in ('retype', 'actual_text')))
        for row in part
    }
    named |= {
        obj
        for row in _rows(wo.get('deferrals'))
        if isinstance(row.get('objs'), list)
        for obj in row['objs']
        if isinstance(obj, str)
    }
    found = [f for f in figures if f['obj'] in unseen and f.get('blank') and f['obj'] not in named]
    if found and ('artifacts' not in wo or hidden is wo['artifacts']) and isinstance(hidden.get('elements', []), list):
        wo['artifacts'] = hidden
        hidden.setdefault('elements', []).extend(
            {
                'obj': f['obj'],
                'type': 'Layout',
                'label': LABEL,
                'why': 'every pixel of the picture is white, and it stands alone on its page',
                FOUND_BY: PIPELINE,
            }
            for f in found
        )
    return gone, lost


def _withdraw(
    wo: dict[str, Any], figures: list[dict[str, Any]], unseen: Collection[str], recorded: bool
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Takes the pictures that are not proven blank today out of the order's decoration. Returns what settle() returns."""
    today = {f['obj']: f for f in figures}
    hidden = wo.get('artifacts') if isinstance(wo.get('artifacts'), dict) else {}
    rows = _rows(hidden.get('elements'))
    called_blank = set() if recorded else {str(row.get('obj')) for row in rows if row.get('label') == LABEL}
    lost = {obj for obj in called_blank.union(unseen) if obj in today and not today[obj].get('blank')}
    gone = [row for row in rows if row.get('obj') in lost]
    if gone:
        hidden['elements'] = [row for row in hidden['elements'] if row not in gone]
    return [{'where': 'artifacts.elements', 'item': row, 'why': LOST} for row in gone], [
        today[obj] for obj in sorted(lost)
    ]


def again(audit: str, run_dir: str) -> int:
    """A finished work order is applied after a later step failed, and the audit may have been made again since. Returns how many pictures lost their
    proof: their decoration is taken out of workorder.json, validation.json lists it, and a person gets the entry. An order whose AI saw every image
    (a prompt before v20), or whose proofs still hold, stays as it is."""
    paths = {name: os.path.join(run_dir, name) for name in ('workorder.json', 'validation.json', 'run.json')}
    wo, validation, run = (_load(path) for path in paths.values())
    if not topics.names_every_heading((run.get('original_call') or {}).get('prompt_file') or run.get('prompt_file')):
        return 0
    figures = _load(os.path.join(audit, 'digest.json')).get('figures') or []
    gone, lost = _withdraw(wo, figures, without_image(run, figures), RECORD in run)
    if not lost:
        return 0
    entry = deferral(lost)
    others = [
        row
        for row in wo.get('deferrals') or []
        if not (isinstance(row, dict) and str(row.get('what')).endswith(ONCE_BLANK))
    ]  # from an earlier restart
    wo['deferrals'] = [*others, entry]
    resumepass.write_atomic(paths['workorder.json'], json.dumps(wo, indent=1, ensure_ascii=False))
    if gone:
        validation['dropped'] = [*(validation.get('dropped') or []), *gone]
        run['dropped_items'] = len(validation['dropped'])
        resumepass.write_atomic(paths['validation.json'], json.dumps(validation, indent=1, ensure_ascii=False))
        resumepass.write_atomic(paths['run.json'], json.dumps(run, indent=1, ensure_ascii=False))
    return len(lost)


def _load(path: str) -> dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as file:
        return json.load(file)


ONCE_BLANK = ' once found blank'


def deferral(lost: list[dict[str, Any]]) -> dict[str, Any]:
    """The entry for a person: the AI never saw these pictures, and nothing proves them blank any more."""
    number = len(lost)
    return {
        'what': f'{number} picture{"" if number == 1 else "s"}{ONCE_BLANK}',
        'why': 'when the AI was asked, every pixel of these pictures was white, so their images were not sent. That is not certain any more, so a person looks '
        'at each one: it gets alt text, or is marked as decoration.',
        'topic': 'Figures and Alt Text',
        'pages': sorted({f['page'] for f in lost if isinstance(f.get('page'), int)}),
    }


if __name__ == '__main__':
    if count := again(sys.argv[1], sys.argv[2]):
        print(
            f'{count} picture{"" if count == 1 else "s"} that the AI was not sent {"is" if count == 1 else "are"} not proven blank any more: left to a person'
        )
