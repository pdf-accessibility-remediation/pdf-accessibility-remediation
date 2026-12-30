"""lib/figuresleft.py: the figures a person left far from their page in the earlier version of a PDF that was edited by hand (#227).

    add_note(items, edit, digest, pdf_path)   the note on the "Figures and Tables Moved" card of the edited PDF's review
    kept_label(row)                           the words for one of these choices in the list of what was not carried over

A PDF edited by hand starts a new review, where every figure that is read late is selected to move again. The note says which ones a
person left where they are read. The selections stay as they are: the edit may have changed the reason.

The note says that a row is the same figure only when that is proven:
- the earlier run's record is still that of the exact PDF that was edited (its sha256), and so is the file its tag numbers belong to
- the edit left the page as it was
- one figure of the page, in either file, holds exactly these images, at the same place, and its caption has the same name
Any other figure is only listed with its earlier page. A table or a caption holds no image, so it is always one of these.
No tag number and no person's name is in the note.
"""

import collections
import hashlib
import json
import os
from typing import Any

import pdfplumber

from lib import plumb_fix  # noqa: F401  patches pdfplumber before it reads a page
from lib import handedit

CARD = 'reading_order:figures'
NAMED = 20  # figures a note names one by one; the others are counted
NEAR = 1  # points: how far apart the same place may be in the two files
NO_IMAGE = ('', None, hashlib.sha256(b'').hexdigest())  # what handedit gives for an image it can't read

Print = tuple[tuple[str, ...], list[list[float]]]  # (a figure's images, where they stand on the page)


def _load(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _is_file(path: Any, sha256: Any) -> bool:
    """The file is there, and it is the one with this sha256."""
    if not path or not sha256 or not os.path.isfile(path):
        return False
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest() == sha256


def _name(row: dict[str, Any]) -> str:
    return ' '.join(str(row.get('name') or '').split())


def kept_label(row: dict[str, Any]) -> str:
    """What lib/carryover.py lists such a choice under: it is told to a person, never taken over."""
    name = _name(row)
    return f'{name}, left where it is read' if name else 'a figure or table left where it is read'


def left_rows(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The figures and tables that a person left (`figures_stay` of the run's work order), in the order of their pages."""
    order = record.get('workorder')
    rows = order.get('figures_stay') if isinstance(order, dict) else None
    if not isinstance(rows, list):
        return []
    good = [row for row in rows if isinstance(row, dict) and row.get('by') and type(row.get('page')) is int]
    return sorted(good, key=lambda row: row['page'])


def page_now(page: int, page_map: Any) -> int | None:
    """The page's place in the edited PDF when the edit left it as it was, else None. page_map: pagemap.summary(), whose kept pages stay
    in their order; `place` holds the pages whose text or pictures changed."""
    if not isinstance(page_map, dict) or not page_map.get('before'):
        return None
    removed, added = set(page_map.get('removed') or []), set(page_map.get('added') or [])
    before = [p for p in range(1, page_map['before'] + 1) if p not in removed]
    after = [p for p in range(1, (page_map.get('after') or 0) + 1) if p not in added]
    now = dict(zip(before, after)).get(page)
    return None if now in (page_map.get('place') or []) else now


def prints(path: str, pages: set[int]) -> dict[tuple[int, str], Print]:
    """{(page, tag): its images and where they stand} of the figures on these pages. A figure whose images another figure of the page holds
    too is left out, and so is one that runs over two pages: neither can be told apart by its images."""
    images = {}
    with pdfplumber.open(path, pages=sorted(pages)) as pdf:
        for page in pdf.pages:
            images[page.page_number] = [
                {
                    'sha256': handedit._sha(image),
                    'mcid': image.get('mcid'),
                    'box': [float(image[side]) for side in ('x0', 'top', 'x1', 'bottom')],
                }
                for image in page.images
            ]
    figures = [figure for figure in handedit.figures(path, images) if figure['page'] in images]
    held = collections.Counter((figure['page'], tuple(figure['shas'])) for figure in figures)
    out = {}
    for figure in figures:
        page, shas = figure['page'], tuple(figure['shas'])
        if not shas or any(sha in NO_IMAGE for sha in shas) or held[page, shas] > 1 or len(figure['pages']) > 1:
            continue
        out[page, figure['obj']] = shas, sorted(image['box'] for image in images[page] if image['sha256'] in shas)
    return out


def _same_print(one: Print | None, other: Print | None) -> bool:
    if not one or not other or one[0] != other[0] or len(one[1]) != len(other[1]):
        return False
    return all(abs(a - b) <= NEAR for box, box2 in zip(one[1], other[1]) for a, b in zip(box, box2))


def _earlier_pdf(edit: dict[str, Any], record: dict[str, Any]) -> str | None:
    """The file that the tag numbers of the earlier choices belong to, or None when the record is no longer that of the edited PDF: a
    later review of that run may have changed the choices."""
    parent = edit['parent']
    exported, recorded = parent.get('output_sha256'), (record.get('document') or {}).get('output_sha256')
    if edit.get('confirmed_different') or not exported or exported != recorded:
        return None
    source = _load(os.path.join(parent['run'], 'reviews', 'basis.json')).get('input') or {}
    return source['path'] if _is_file(source.get('path'), source.get('sha256')) else None


def find_again(
    rows: list[dict[str, Any]], moves: list[dict[str, Any]], earlier: str, edited: str, page_map: Any
) -> dict[int, int]:
    """{place in rows: page in the edited PDF} of the figures that are surely among the card's moves."""
    asked = {}
    for number, row in enumerate(rows):
        page = page_now(row['page'], page_map)
        if page and any(move.get('page') == page and _name(move) == _name(row) for move in moves):
            asked[number] = page
    if not asked:
        return {}
    before = prints(earlier, {rows[number]['page'] for number in asked})
    after = prints(edited, set(asked.values()))
    times = collections.Counter(row.get('obj') for row in rows)
    out = {}
    for number, page in asked.items():
        row = rows[number]
        own = before.get((row['page'], row.get('obj')))
        same = [
            move
            for move in moves
            if move.get('page') == page
            and _name(move) == _name(row)
            and _same_print(own, after.get((page, move.get('obj'))))
        ]
        if len(same) == 1 and times[row.get('obj')] == 1:
            out[number] = page
    return out


def _listed(names: list[str]) -> str:
    more = len(names) - NAMED
    return ', '.join(names[:NAMED]) + (f', and {more} more' if more > 0 else '')


def words(rows: list[dict[str, Any]], again: dict[int, int], selected: bool) -> list[str]:
    """The note's sentences. again: find_again(). selected: the card's rows are selected to move beforehand."""
    here = [f'{_name(rows[number]) or "a figure without a name"} (PDF {page})' for number, page in again.items()]
    others = [
        f'{_name(row) or "a figure or table without a name"} (PDF {row["page"]} of the earlier version)'
        for number, row in enumerate(rows)
        if number not in again
    ]
    notes = []
    if here:
        one = len(here) == 1
        ask = ''
        if selected:
            ask = (
                ' It is selected to move here. Deselect it if it should stay.'
                if one
                else ' They are selected to move here. Deselect each one that should stay.'
            )
        what = 'this figure where it was' if one else f'these {len(here)} figures where they were'
        notes.append(f'In the earlier version of this PDF, a person left {what} read: {_listed(here)}.{ask}')
    if others:
        one = len(others) == 1
        what = 'a figure or table where it was' if one else f'{len(others)} figures or tables where they were'
        notes.append(
            f'The record of the earlier version says that a person left {what} read: {_listed(others)}. '
            f'Whether {"it is" if one else "they are"} among the rows here is not certain. '
            'Compare the rows with the pages.'
        )
    return notes


def add_note(items: list[dict[str, Any]], edit: dict[str, Any] | None, digest: dict[str, Any], pdf_path: str) -> None:
    """edit: hand_edit.json. digest, pdf_path: the edited PDF's audit and the file it was made from."""
    card = next((item for item in items if item['id'] == CARD), None)
    parent = (edit or {}).get('parent') or {}
    if card is None or not parent.get('run'):
        return
    record = _load(os.path.join(parent['run'], 'record.json'))
    rows = left_rows(record)
    if not rows:
        return
    context = card['context']
    moves = [move for move in context.get('moves') or [] if isinstance(move, dict)]
    again = {}
    earlier = _earlier_pdf(edit, record)
    if earlier and _is_file(pdf_path, (digest.get('source') or {}).get('sha256')):
        try:
            again = find_again(rows, moves, earlier, pdf_path, edit.get('page_map'))
        except Exception as error:  # a PDF that can't be read here: the note says less, and the review goes on
            print(f'note: the figures left in the earlier version could not be compared ({type(error).__name__})')
    context['notes'] = list(context.get('notes') or []) + words(rows, again, not context.get('ai_off'))
