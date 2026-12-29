"""review/boxes.py: the Acrobat boxes (lib/langboxes.py) worked out in a process of their own.

    res, rects = apart(kind, pdf, input_pdf, places, rects, folder, hold)
    python -m review.boxes <job.json>        what apart() starts

A long book's boxes are minutes of Python. In the review server's own process they held back every request; here they only use a
processor, at low priority. Nothing is written beside the PDFs: the job and its result are files in the server's own draft folder.

JSON has no tuples and only text as keys, so the places, the boxes and the kept rectangles are written as lists of pairs and read back
in the form lib/langboxes.py gives them.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from typing import Any

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRAMES = '_frames'  # the pages' frames, kept among the rectangles (langboxes.from_places)


def _segments(segs: Any) -> tuple:
    return tuple(tuple(x) for x in segs)


def pack_places(places: dict) -> dict:
    return {
        key: {**p, 'rows': [[page, [list(x) for x in segs]] for page, segs in p['rows']]} for key, p in places.items()
    }


def unpack_places(places: dict) -> dict:
    return {
        key: {**p, 'rows': [(page, [tuple(x) for x in segs]) for page, segs in p['rows']]} for key, p in places.items()
    }


def pack_rects(rects: dict) -> dict:
    return {
        'frames': [[page, frame] for page, frame in rects.get(FRAMES, {}).items()],
        'places': [
            [page, [list(x) for x in segs], got]
            for (page, segs), got in ((k, v) for k, v in rects.items() if k != FRAMES)
        ],
    }


def unpack_rects(packed: dict) -> dict:
    out: dict = {FRAMES: {page: tuple(frame) if isinstance(frame, list) else frame for page, frame in packed['frames']}}
    out.update({(page, _segments(segs)): got for page, segs, got in packed['places']})
    return out


def pack_result(res: dict) -> dict:
    return {**res, 'pages': [[page, boxes] for page, boxes in res['pages'].items()]}


def unpack_result(res: dict) -> dict:
    return {**res, 'pages': {page: boxes for page, boxes in res['pages']}}


def work(kind: str, pdf: str, input_pdf: str | None, places: dict, rects: dict) -> dict:
    """The boxes: at the recorded places of the input PDF, or from the tags of a draft or a result."""
    from lib import langboxes

    if kind == 'input':
        return langboxes.from_places(pdf, places, rects=rects)
    return langboxes.from_tags(pdf, input_pdf, places)


def apart(
    kind: str,
    pdf: str,
    input_pdf: str | None,
    places: dict,
    rects: dict,
    folder: str,
    hold: Callable[[subprocess.Popen], None],
) -> tuple[dict, dict]:
    """work() in a process of its own: (the result, the rectangles with the new ones). hold(process): for a server that stops
    meanwhile. Raises when the process fails."""
    handle, job = tempfile.mkstemp(prefix='boxes-', suffix='.json', dir=folder)
    made = job + '.made'
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as f:
            json.dump(
                {
                    'kind': kind,
                    'pdf': pdf,
                    'input_pdf': input_pdf,
                    'places': pack_places(places),
                    'rects': pack_rects(rects),
                },
                f,
                ensure_ascii=False,
            )
        nice = ['nice', '-n', '10'] if shutil.which('nice') else []
        p = subprocess.Popen(
            nice + [sys.executable, '-m', 'review.boxes', job],
            cwd=HERE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        hold(p)
        if p.wait():
            raise ValueError('the boxes ended with an error')
        with open(made, encoding='utf-8') as f:
            got = json.load(f)
    finally:
        for path in (job, made):
            if os.path.exists(path):
                os.remove(path)
    return unpack_result(got['result']), unpack_rects(got['rects'])


def main(job: str) -> None:
    with open(job, encoding='utf-8') as f:
        asked = json.load(f)
    rects = unpack_rects(asked['rects'])
    res = work(asked['kind'], asked['pdf'], asked['input_pdf'], unpack_places(asked['places']), rects)
    part = job + '.part'
    with open(part, 'w', encoding='utf-8') as f:
        json.dump({'result': pack_result(res), 'rects': pack_rects(rects)}, f, ensure_ascii=False)
    os.replace(part, job + '.made')


if __name__ == '__main__':
    main(sys.argv[1])
