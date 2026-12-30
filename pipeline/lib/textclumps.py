"""textclumps.py: page pictures that hold only text, tables and forms, although much ink stands outside their words (#227; checklist 8.1, WCAG 1.1.1).

lib/scanpics.py calls a page scan text when almost nothing is inked outside its words. The ruled lines of a table or a form are such ink, so those
pages stayed pictures. Here the ruled lines are left out, and what remains must be thin and scattered: a drawing, a chart or a signature stands
in clumps.

    figures_to_look_at(figures)         the page pictures of the digest that this may still find to be text
    look(image, words, size, boxes)     what is inked there besides words and ruled lines: Look, or None for a page with color or a photograph
    is_text(seen)                       whether that is little enough
    pages_of_text(figures, pages, …)    {object of the picture: Look} for lib/textpages.py, the only caller

Nothing here goes into the digest or changes a PDF. A person sees the page beside its text and decides.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Any, NamedTuple

from PIL import Image

from lib import scanpics, scantables, tablechecks

if TYPE_CHECKING:  # numpy is loaded where it is used: the app and the report load this file, and need no picture
    import numpy as np

SQUARE = 24  # pixels at 60 dpi: 0.4 inch
FULL = 12  # more pixels than this in a square are a clump
ALONE = 1  # clumps a page of text may have
WITH_TABLE = 5  # and one that holds a found table: dotted lines, braces and marks between its columns
AROUND = 14  # points around a found table that still belong to it
LONGEST = 12  # a ruled line is at least this many pixels long, and at least a twelfth of the page's width
THIN = 3  # pixels
PICTURE_NAME = re.compile(
    r'^\W*(fig(ure|\.)?|map|plate|chart|graph|diagram|illustration|photo(graph)?)\s*[\dIVX]+\b', re.I
)


class Look(NamedTuple):
    share: float  # of the page: ink that is neither word nor ruled line
    clumps: int
    apart: int  # the clumps outside its tables
    tables: int
    marks: int  # empty cells of its tables with something printed in them that OCR didn't read


def _runs(row: np.ndarray) -> list[list[int]]:
    """The inked stretches of one row of pixels, breaks of up to three pixels closed."""
    import numpy as np

    edges = np.flatnonzero(np.diff(np.concatenate(([0], row, [0]))))
    out: list[list[int]] = []
    for start, end in zip(edges[::2], edges[1::2]):
        if out and start - out[-1][1] <= 3:
            out[-1][1] = int(end)
        else:
            out.append([int(start), int(end)])
    return out


def _level_lines(ink: np.ndarray, least: int) -> np.ndarray:
    """The pixels that stand on long thin level lines; a line may climb by a pixel from one place to the next."""
    import numpy as np

    out = np.zeros_like(ink)
    near = ink.copy()
    near[1:] |= ink[:-1]
    near[:-1] |= ink[1:]
    for y in np.flatnonzero(near.sum(axis=1) >= 0.5 * least):
        for start, end in _runs(near[y].astype(np.int8)):
            if end - start < least:
                continue
            thick = ink[max(0, y - 3) : y + 4, start:end].sum(axis=0)
            if np.median(thick) > THIN:
                continue
            rows = slice(max(0, y - 1), y + 2)
            out[rows, start:end] |= ink[rows, start:end] & (thick <= THIN + 1)
    return out


def ruled(ink: np.ndarray) -> np.ndarray:
    """The pixels of a page's ruled lines, level and upright."""
    least = max(LONGEST, ink.shape[1] // 12)
    return _level_lines(ink, least) | _level_lines(ink.T, least).T


def _clumps(ink: np.ndarray) -> int:
    high, wide = (n // SQUARE * SQUARE for n in ink.shape)
    squares = ink[:high, :wide].reshape(high // SQUARE, SQUARE, wide // SQUARE, SQUARE)
    return int((squares.sum(axis=(1, 3)) > FULL).sum())


def _marks(rest: np.ndarray, table: dict[str, Any], corner: tuple[float, float]) -> int:
    height, count = table['H'], 0
    for y, row in zip(table['ys'], table['grid']):
        for k, text in enumerate(row):
            box = (
                None
                if text
                else tablechecks.cell_box(table, k, [y - 0.7 * height, y + 0.7 * height], (*corner, 0.0, 0.0))
            )
            count += box is not None and tablechecks.ink(rest, scanpics.DOTS, box, height) >= tablechecks.INK
    return count


def look(
    image: Image.Image,
    words: list[list[Any]],
    size: tuple[float, float],
    tables: list[dict[str, Any]],
    corner: tuple[float, float],
) -> Look | None:
    """image: the page's picture; size and corner: its size and its top left corner in points of the page. words: of the page, from that corner.
    tables: as lib/scantables.py found them, in points of the page."""
    import numpy as np

    parted = scanpics.ink(image, words, *size)
    if parted is None or scanpics.photos(image, words, *size)['boxes']:
        return None
    whole, outside = (np.asarray(m) > 0 for m in parted)
    rest = outside & ~ruled(whole)
    of_tables = np.zeros_like(rest)
    s = scanpics.DOTS
    for table in tables:
        x0, x1 = (table['bbox'][k] - corner[0] for k in (0, 2))
        y0, y1 = (table['bbox'][k] - corner[1] for k in (1, 3))
        rows = slice(max(0, int((y0 - AROUND) * s)), max(0, int((y1 + AROUND) * s) + 1))
        of_tables[rows, max(0, int((x0 - AROUND) * s)) : max(0, int((x1 + AROUND) * s) + 1)] = True
    marks = sum(_marks(rest, table, corner) for table in tables)
    return Look(round(float(rest.mean()), 5), _clumps(rest), _clumps(rest & ~of_tables), len(tables), marks)


def is_text(seen: Look | None) -> bool:
    """A signature or a small drawing stands apart from the tables, so there the limit is the same with and without one. A mark that OCR didn't read
    would be lost with the picture: such a page stays one."""
    if seen is None or seen.share >= scanpics.TEXT_PAGE or seen.marks or seen.apart > ALONE:
        return False
    return seen.clumps <= (WITH_TABLE if seen.tables else ALONE)


def names_a_picture(words: list[list[Any]]) -> bool:
    """Whether a printed line of the page starts with the number of a figure, a map or a plate."""
    lines = scantables.lines_of(words)[0] if words else []
    return any(PICTURE_NAME.match(' '.join(w[4] for w in line['w'])) for line in lines)


def figures_to_look_at(figures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Page scans that intake kept as a picture, without a reason a person gave and without more than one photograph."""
    return [
        f
        for f in figures
        if f.get('kept_by_picture_test')
        and not f['kept_by_picture_test'].get('reason')
        and not f.get('looks_like_text')
        and not f.get('photographs')
        and f.get('image')
        and f.get('bbox_pt')
    ]


def pages_of_text(figures: list[dict[str, Any]], pages: Any, out_dir: str) -> dict[str, Look]:
    """pages: the audit's open pages (lib/plpages.py). out_dir: where the pictures of the figures are."""
    out = {}
    for f in figures_to_look_at(figures):
        page = pages[f['page'] - 1]
        words = scantables.page_words(page.chars, page.vis)
        if len(words) < scantables.WORDS_MIN or names_a_picture(words):
            continue
        box, vis = f['bbox_pt'], page.vis
        x0, y0, x1, y1 = max(box[0], vis[0]), max(box[1], vis[1]), min(box[2], vis[2]), min(box[3], vis[3])
        found = [t for t in scantables.find(words, page.width, page.height) if t['kind'] in ('table', 'unclear')]
        placed = [[w[0] - x0, w[1] - y0, w[2] - x0, w[3] - y0, *w[4:]] for w in words]
        with Image.open(os.path.join(out_dir, f['image'])) as image:
            seen = look(image, placed, (x1 - x0, y1 - y0), found, (x0, y0))
        if seen is not None and is_text(seen):
            out[f['obj']] = seen
    return out
