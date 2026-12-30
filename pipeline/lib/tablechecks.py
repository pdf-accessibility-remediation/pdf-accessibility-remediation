"""tablechecks.py: what is looked at once more before a table read from a scan is offered to a person (#227; checklist 5.9, WCAG 1.3.1).

lib/tablereview.py reads a table and refuses what speaks against the reading. On known answers one offer in eight was still wrong. Each check
here stands for one kind of those mistakes. A table that one of them stops stays on the list for a person, with the reason.

    refusal(page, closed)        '' or why the table isn't offered: no closing line, a header that may hold a row, words over its columns
                                 that are in no cell, a brace, a row name over two lines, a value between two rows
    ink_notes(page)              one sentence for each cell without text in which something is printed: the table stays offered
    cell_box(…), ink(…)          where an empty cell is, and how much is printed there (also for lib/textclumps.py)
    approved(out_dir)            the offers of this run that a person approved: they stay as they were (kept())

Nothing here changes a cell, a row or a header.
"""

from __future__ import annotations

import glob
import json
import os
import re
import statistics
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # numpy is loaded where it is used: the app and the report load this file, and need no picture
    import numpy as np

NOT_CLOSED = 'no printed line closes it'
HEADER_ROW = 'its header may hold a row of the table'
LEFT_OVER = 'words above its columns are in no cell'
BRACE = 'a brace joins two of its rows'
LONG_NAME = 'a row name runs over two lines'
BETWEEN = 'a value stands between two of its rows'
HIDDEN_NAMES = 'its column names are hidden from a screen reader'

AS_ROWS = 0.8  # two header lines this far apart, in row heights, may be two rows
OFF_ROW = 0.3  # a value this far from the middle of its row, in row heights, may belong to the row beside it too
FIRST_ROW = 1.25  # and the first row this close below them
INK = 0.10  # the longest stretch of inked columns in an empty cell, by the square of the letter height: less is a speck
BLACK = 128
RULE = 0.8  # a row of pixels inked over this share of a cell is a printed line across it
TITLE = re.compile(r'\b(table|exhibit|figure|chart)\s*[\dIVX]+', re.I)
LOOSE_SIGN = re.compile(r'\d\s*[^\d\s.,%)*]$')  # a number with one stray sign behind it: how OCR reads half a brace

Word = list[Any]  # [x0, top, x1, bottom, text, runs]


@dataclass
class Page:
    """A table that passed its reading, and where it stands."""

    offer: dict[str, Any]
    region: dict[str, Any]  # of lib/scantables.py
    words: list[Word]  # all words of the page
    rules: list[tuple[float, float, float]]  # the printed lines around the table: (y, x0, x1), in points
    image: Any  # the page in gray
    scale: float  # its pixels in a point
    vis: tuple[float, float, float, float]
    worn: tuple[float, ...] = ()  # the heights of long lines over its rows that only lib/tablelines.py saw


def _middle(word: Word) -> tuple[float, float]:
    return (word[0] + word[2]) / 2, (word[1] + word[3]) / 2


def _printed_lines(words: list[Word], height: float) -> list[tuple[float, list[Word]]]:
    """Words grouped by the printed line they stand on: [(its height on the page, its words)]."""
    out: list[tuple[float, list[Word]]] = []
    for word in sorted(words, key=lambda w: _middle(w)[1]):
        if out and _middle(word)[1] - out[-1][0] < 0.5 * height:
            line = [*out[-1][1], word]
            out[-1] = (statistics.mean(_middle(w)[1] for w in line), line)
        else:
            out.append((_middle(word)[1], [word]))
    return out


def _column_of(word: Word, columns: list[tuple[float, float]]) -> int:
    x = _middle(word)[0]
    return min(
        range(len(columns)),
        key=lambda c: (max(0, columns[c][0] - word[2], word[0] - columns[c][1]) + 0.001 * abs(x - sum(columns[c]) / 2)),
    )


def _runs(rows: list[list[dict[str, Any]]]) -> set[tuple[int, int]]:
    return {tuple(run) for row in rows for cell in row for run in cell['runs']}


def _full_rules(page: Page) -> list[float]:
    """The heights of the printed lines over the whole table: over four fifths of its width, starting left of its second column."""
    x0, _, x1, _ = page.region['bbox']
    first = page.region['cols'][0][1]
    return sorted(y for y, a, b in page.rules if min(b, x1) - max(a, x0) > 0.8 * (x1 - x0) and a < first)


def _head(page: Page) -> tuple[list[tuple[float, list[Word]]], float, float]:
    """The printed lines of the header, the height of the first row of values, and the usual distance of two rows."""
    offer, height = page.offer, page.region['H']
    count, bands = offer['header_rows'], offer['lines']
    runs = _runs(offer['rows'][:count])
    first = bands[count][0] + 0.7 * height
    words = [
        w
        for w in page.words
        if set(map(tuple, w[5])) & runs and w[1] < first and bands[0][0] - 6 * height < _middle(w)[1]
    ]
    rows = [(a + b) / 2 for a, b in bands[count:]]
    pitch = statistics.median([b - a for a, b in zip(rows, rows[1:])] or [1.4 * height])
    return _printed_lines(words, height), first, pitch


def header_holds_a_row(page: Page) -> bool:
    """Two lines of the header both name a row and stand as far apart as the rows do, and no printed line parts the header from the first row."""
    lines, first, pitch = _head(page)
    if not lines or round((first - lines[-1][0]) / pitch, 2) >= FIRST_ROW:
        return False
    if any(lines[-1][0] < y < first for y in _full_rules(page)):
        return False
    columns = page.region['cols']
    names_row = [any(_column_of(w, columns) == 0 for w in words) for _, words in lines]
    return any(
        names_row[i] and names_row[i + 1] and round((lines[i + 1][0] - lines[i][0]) / pitch, 2) >= AS_ROWS
        for i in range(len(lines) - 1)
    )


def words_left_over(page: Page) -> str:
    """The words between the table's uppermost printed line and its first line of names that no cell holds. '' when there are none, or when they are
    the table's own numbered title."""
    height = page.region['H']
    x0, _, x1, _ = page.region['bbox']
    lines, first_row, _ = _head(page)
    first = lines[0][0] if lines else first_row
    over = sorted(y for y in (*_full_rules(page), *page.worn) if y < first_row)
    if not over or first - over[0] >= 9 * height:
        return ''
    runs = _runs(page.offer['rows'])
    left = [
        w
        for w in page.words
        if over[0] < _middle(w)[1] < first - 0.5 * height
        and w[2] > x0
        and w[0] < x1
        and not set(map(tuple, w[5])) & runs
    ]
    text = ' '.join(w[4] for w in sorted(left, key=lambda w: (round(_middle(w)[1] / height), w[0])))
    return '' if TITLE.search(text) else text


def _values(offer: dict[str, Any]) -> list[dict[int, str]]:
    return [{c['col']: c['text'] for c in row} for row in offer['rows'][offer['header_rows'] :]]


def brace_joins_rows(offer: dict[str, Any]) -> bool:
    """Two rows end in a stray sign behind their numbers in one column, and the second has nothing to the right of it: a printed brace gives one
    value to both."""
    rows, columns = _values(offer), len(offer['cols'])
    for above, below in zip(rows, rows[1:]):
        for k in range(1, columns - 1):
            if (
                LOOSE_SIGN.search(above.get(k) or '')
                and LOOSE_SIGN.search(below.get(k) or '')
                and all(above.get(j) and not below.get(j) for j in range(k + 1, columns))
            ):
                return True
    return False


def name_runs_on(offer: dict[str, Any]) -> bool:
    """A row lacks a value and the name of the next one goes on in small letters, or names stand alone over exactly one row of values, twice or
    more, and nowhere over several: each is one row, printed on two lines."""
    rows = _values(offer)
    rest = range(1, len(offer['cols']))
    for above, below in zip(rows, rows[1:]):
        given = [bool(above.get(k)) for k in rest]
        if above.get(0) and (below.get(0) or '')[:1].islower() and any(given) and not all(given):
            return True
    filled = [any(row.get(k) for k in rest) for row in rows]
    under, i = [], 0  # how many rows with values stand under each name that has none
    while i < len(filled):
        if filled[i]:
            i += 1
            continue
        end = i + 1
        while end < len(filled) and filled[end]:
            end += 1
        under.append(end - i - 1)
        i = end
    return len(under) >= 2 and all(n == 1 for n in under)


def value_between_rows(offer: dict[str, Any]) -> bool:
    """A value is printed between two rows, and the other one has none in that column: it may stand for both."""
    head, bands = offer['header_rows'], offer['lines']
    rows = offer['rows'][head:]
    pitch = statistics.median([b[0] - a[0] for a, b in zip(bands[head:], bands[head + 1 :])] or [0])
    given = [{c['col']: (c['bbox'][1] + c['bbox'][3]) / 2 for c in row if c['text']} for row in rows]
    high = [max((c['bbox'][3] - c['bbox'][1] for c in row if c['text']), default=0) for row in rows]
    for i, row in enumerate(given):
        if len(row) < 3 or high[i] > 0.9 * pitch:
            continue  # too few to say where the row stands, or a row of several lines
        for column, y in row.items():
            off = y - statistics.median(v for k, v in row.items() if k != column)
            beside = i + 1 if off > 0 else i - 1
            if (
                column
                and abs(off) >= OFF_ROW * pitch
                and 0 <= beside < len(given)
                and len(given[beside]) > 1
                and column not in given[beside]
            ):
                return True
    return False


def refusal(page: Page, closed: bool) -> str:
    """Why this table isn't offered, or ''. closed: a printed line stands under its last row (lib/tablelines.py had its second look)."""
    if not closed:
        return NOT_CLOSED
    if header_holds_a_row(page):
        return HEADER_ROW
    if words_left_over(page):
        return LEFT_OVER
    if brace_joins_rows(page.offer):
        return BRACE
    if name_runs_on(page.offer):
        return LONG_NAME
    if value_between_rows(page.offer):
        return BETWEEN
    return ''


# ---- ink in a cell without text
def ink(dark: np.ndarray, scale: float, box: tuple[float, float, float, float], height: float) -> float:
    """How much is printed in a box, given in points of the picture: the inked pixels of its longest unbroken stretch of columns, by the square of the
    letter height. A printed line across the box doesn't count."""
    x0, y0, x1, y1 = (max(0, int(v * scale)) for v in box)
    cell = dark[y0:y1, x0:x1].copy()
    if not cell.size:
        return 0.0
    cell[cell.mean(axis=1) > RULE] = False
    best = run = 0
    for count in cell.sum(axis=0):
        run = run + int(count) if count else 0
        best = max(best, run)
    return round(best / (height * scale) ** 2, 3)


def cell_box(
    region: dict[str, Any], column: int, band: list[float], vis: tuple[float, float, float, float]
) -> tuple[float, float, float, float] | None:
    """The part of an empty cell that can only hold its own value: between its neighbours, one line high in a row of one line, else over all of its lines.
    In points from the visible area's corner."""
    height, columns = region['H'], region['cols']
    left = columns[column - 1][1] if column else region['bbox'][0] - 1
    right = columns[column + 1][0] if column + 1 < len(columns) else region['bbox'][2] + 0.6 * height
    x0 = max(left + 1, columns[column][0] - 0.6 * height)
    x1 = min(right - 1, columns[column][1] + 0.6 * height)
    middle = sum(band) / 2
    reach = 0.7 * height if band[1] - band[0] < 2 * height else (band[1] - band[0]) / 2 - 0.2 * height
    y0, y1 = max(band[0], middle - reach), min(band[1], middle + reach)
    if y1 - y0 < 3 or x1 - x0 < 3:
        return None
    return x0 - vis[0], y0 - vis[1], x1 - vis[0], y1 - vis[1]


def ink_notes(page: Page) -> list[str]:
    """Rows and columns are counted from 1, header rows included, as the review page counts them."""
    import numpy as np

    offer, region = page.offer, page.region
    dark = np.asarray(page.image) < BLACK
    x0, y0, x1, y1 = region['bbox']
    high = [w[3] - w[1] for w in page.words if x0 <= _middle(w)[0] <= x1 and y0 <= _middle(w)[1] <= y1]
    letters = min(statistics.median(high or [region['H']]), region['H'])  # its own print may be smaller than the page's
    out = []
    for j in range(offer['header_rows'], len(offer['rows'])):
        for cell in offer['rows'][j]:
            if cell['text'] or cell['colspan'] > 1:
                continue
            box = cell_box(region, cell['col'], offer['lines'][j], page.vis)
            if box and ink(dark, page.scale, box, letters) >= INK:
                out.append(
                    f'Something is printed in row {j + 1}, column {cell["col"] + 1}, but no text was read there.'
                )
    return out


# ---- tables that a person approved before these checks were there
def approved(out_dir: str) -> set[str]:
    """The fingerprints of the table offers that a person approved in this run, whose audit is being made again: from the saved choices and the
    work orders of its reviews."""
    run = os.path.dirname(os.path.abspath(out_dir))
    if os.path.basename(run) == 'reviews':
        run = os.path.dirname(run)
    found = set()
    for path in (
        os.path.join(run, 'workorder.json'),
        os.path.join(run, 'review_decisions.json'),
        *glob.glob(os.path.join(glob.escape(run), 'reviews', 'sessions', '*.json')),
    ):
        try:
            with open(path, encoding='utf-8') as f:
                saved = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(saved, dict):
            continue
        for row in saved.get('tables_from_scans') or []:
            if isinstance(row, dict) and (row.get('approved') or {}).get('by'):
                found.add(str(row.get('sha')))
        for row in saved.get('additions') or []:
            if isinstance(row, dict) and row.get('kind') == 'scan_table' and isinstance(row.get('value'), dict):
                found.add(str(row['value'].get('sha')))
    return found - {'None'}


def kept(offer: dict[str, Any], why: str, notes: list[str]) -> dict[str, Any]:
    """An offer that a person approved as it was: its fingerprint stays (tablereview.sha()), and what is known of it now stands on its card."""
    caution = (
        [f'This table was approved before a later check found this: {why}. Compare it with the page again.']
        if why
        else []
    )
    shown = caution + notes
    return {**offer, 'approved_before': True, 'notes': shown} if shown else offer
