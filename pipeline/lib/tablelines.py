"""tablelines.py: a second look for the printed line that closes a table on a scan, where the first one found none (#227; checklist 5.9).

lib/tablereview.py's rules() reads straight, whole, dark lines. On a tilted scan a line climbs through several rows of pixels, on a worn one
pieces of it are missing, and a hairline is only a paler gray. Then a table that is closed in print looks open. This levels the strip under
the last row by the tilt of the table's own words and looks there once more.

    tilt(lines)             the slope of a table's printed lines of words, or None
    closing(page, …)        (the height of the closing line, the heights of the lines over its rows, '') or (None, [], why there is none)

Only the answer "closed" comes from here. Rows, cells and headers are never read again because of it, and a table whose closing line was
found the first time never gets here. In any doubt there is no line, and the table stays on the list for a person.
"""

from __future__ import annotations

import math
import statistics
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:  # numpy is loaded where it is used: the app and the report load this file, and need no picture
    import numpy as np

STEEPEST = 2.0  # degrees: a page tilted more than this gets no second look
AGREE = 0.3  # degrees: how far the slopes of the closing line and of the table's upper line may differ
PITCHES = 3  # how many row heights below the last row the line may stand
COVERED = 0.6  # the share of the table's width that must be inked
BREAK = 0.25  # the longest gap in it, as a share of the table's width
THICK = 4.0  # points
APART = 60.0  # two words of one line that are this far apart, in points, show its slope
SWEEP = 0.05  # degrees between two slopes that are tried
AROUND = (2.0, 4.2)  # points: a printed line is darker than what stands this far above and below it
PALEST = 0.08  # and by at least this share of the paper's gray


class Page(NamedTuple):
    gray: np.ndarray  # the page's picture
    scale: float  # its pixels in a point
    vis: tuple[float, float, float, float]  # the page's visible area: the picture's corner


class Strip(NamedTuple):
    ink: np.ndarray  # True where a thin line may run; one row of pixels a row, levelled
    dark: np.ndarray  # True where it is darker than the paper, a thin line or not
    top: float  # the height of its first row at the table's middle, in points of the page


def tilt(lines: list[list[list[Any]]]) -> float | None:
    """lines: the words [x0, top, x1, bottom, …] of each printed line of the table. The middle value of the slopes between its words, as the
    change of height over the change of place. None when no line has two words far enough apart."""
    slopes = []
    for words in lines:
        for i, a in enumerate(words):
            for b in words[i + 1 :]:
                across = (b[0] + b[2] - a[0] - a[2]) / 2
                if abs(across) >= APART:
                    slopes.append((b[1] + b[3] - a[1] - a[3]) / 2 / across)
    return statistics.median(slopes) if slopes else None


def _degrees(slope: float) -> float:
    return math.degrees(math.atan(slope))


def _strip(page: Page, x0: float, x1: float, y0: float, y1: float, slope: float) -> Strip | None:
    """The part of the page between the heights y0 and y1, given at the middle of x0 and x1, along lines of this slope."""
    import numpy as np

    high, wide = page.gray.shape
    left = max(0, round((x0 - page.vis[0]) * page.scale))
    right = min(wide, round((x1 - page.vis[0]) * page.scale))
    first = round((y0 - page.vis[1]) * page.scale)
    last = round((y1 - page.vis[1]) * page.scale)
    if right - left < 40 or last - first < 3:
        return None
    reach = round(AROUND[-1] * page.scale)
    columns = np.arange(left, right)
    climb = np.rint((columns - (left + right) / 2) * slope).astype(int)
    rows = np.arange(first - reach, last + reach)[:, None] + climb[None, :]
    level = page.gray[np.clip(rows, 0, high - 1), columns[None, :]].astype(np.float32)
    level[(rows < 0) | (rows >= high)] = 255.0
    # a line runs on where single dark or pale pixels don't: each pixel with three more on each side
    side = 3
    sums = np.cumsum(np.pad(level, ((0, 0), (side + 1, side)), mode='edge'), axis=1)
    level = (sums[:, 2 * side + 1 :] - sums[:, : -2 * side - 1]) / (2 * side + 1)
    paper = float(np.median(page.gray))
    ink = np.zeros((last - first, right - left), dtype=bool)
    middle = level[reach:-reach]
    for distance in AROUND:
        k = round(distance * page.scale)
        above, below = level[reach - k : -reach - k], level[reach + k : len(level) - reach + k]
        ink |= np.minimum(above, below) - middle > PALEST * paper
    return Strip(ink, middle < (1 - PALEST) * paper, first / page.scale + page.vis[1])


def _longest_gap(covered: np.ndarray) -> int:
    """The longest run of columns without ink, the two ends included."""
    import numpy as np

    at = np.flatnonzero(covered)
    if not len(at):
        return len(covered)
    return int(np.max(np.diff(np.concatenate(([-1], at, [len(covered)]))))) - 1


def _thickness(dark: np.ndarray, row: int) -> int:
    """How many rows of pixels are dark without a break above and below this one, in most of the columns that are dark there."""
    import numpy as np

    columns = dark[:, dark[row]]
    if not columns.size:
        return 0
    up = np.argmin(np.vstack((columns[row::-1], np.zeros(columns.shape[1], dtype=bool))), axis=0)
    down = np.argmin(np.vstack((columns[row:], np.zeros(columns.shape[1], dtype=bool))), axis=0)
    return int(np.median(up + down - 1))


def _lines(strip: Strip, scale: float) -> list[float]:
    """The heights of the lines in a strip, in points of the page: thin, long enough, without a wide gap."""
    ink = strip.ink
    high, wide = ink.shape
    share = ink.mean(axis=1)
    out, y = [], 0
    while y < high:
        if share[y] < 0.5 * COVERED:
            y += 1
            continue
        first = last = y
        while last + 1 < high and share[last + 1] >= 0.5 * COVERED:
            last += 1
        y = last + 1
        a, b = max(0, first - 1), min(high, last + 2)  # a row more on each side: the tilt is measured, not known
        covered = ink[a:b].any(axis=0)
        thick = max(last - first + 1, _thickness(strip.dark, (first + last) // 2)) / scale
        if thick <= THICK and covered.mean() >= COVERED and _longest_gap(covered) <= BREAK * wide:
            out.append(strip.top + (first + last + 1) / 2 / scale)
    return out


def _own_slope(page: Page, x0: float, x1: float, y: float, near: float) -> float | None:
    """The slope of the printed line at height y: of all slopes within a degree of `near`, the one at which most of its ink stands in one row."""
    best, found = 0.0, None
    for step in range(-round(1 / SWEEP), round(1 / SWEEP) + 1):
        slope = math.tan(math.radians(_degrees(near) + step * SWEEP))
        strip = _strip(page, x0, x1, y - 2, y + 2, slope)
        if strip is None:
            return None
        most = float(strip.ink.mean(axis=1).max())
        if most > best + 0.005 or found is not None and most > best - 0.005 and abs(slope - near) < abs(found - near):
            best, found = max(most, best), slope
    return found if best >= 0.5 * COVERED else None


def _word_between(
    words: list[list[Any]], x0: float, x1: float, over: float, y: float, slope: float, height: float
) -> bool:
    """Whether a word stands between the last row (`over`: its middle) and the line at y, or across that line."""
    for word in words:
        if word[2] <= x0 or word[0] >= x1:
            continue
        lift = ((word[0] + word[2]) / 2 - (x0 + x1) / 2) * slope
        middle = (word[1] + word[3]) / 2 - lift
        if over + 0.6 * height < middle < y:
            return True
        if word[1] - lift < y < word[3] - lift - 0.25 * height and middle > over + 0.6 * height:
            return True
    return False


def closing(
    page: Page,
    region: dict[str, Any],
    bands: list[list[float]],
    header_rows: int,
    lines: list[list[list[Any]]],
    words: list[list[Any]],
) -> tuple[float | None, list[float], str]:
    """region: the table as lib/scantables.py found it. bands: the top and bottom of each of its rows, header rows first. lines: the words of each
    printed line. words: all words of the page."""
    slope = tilt(lines)
    if slope is None or abs(_degrees(slope)) > STEEPEST or len(bands) <= header_rows:
        return None, [], 'its tilt is not known, or too steep'
    x0, _, x1, _ = region['bbox']
    height, ys, columns = region['H'], region['ys'], region['cols']
    pitch = statistics.median([b - a for a, b in zip(ys, ys[1:])] or [1.4 * height])
    last = bands[-1][1] - 0.7 * height  # the middle of the last row
    under = _strip(page, x0, x1, last + 0.4 * height, last + 0.7 * height + PITCHES * pitch, slope)
    found = _lines(under, page.scale) if under else []
    if not found:
        return None, [], 'no line under its last row'
    y = found[0]
    if _word_between(words, x0, x1, last, y, slope, height):
        return None, [], 'words stand over the line'
    # the lines over its first row of values: two lines of one table run side by side
    first = bands[header_rows][0] + 0.7 * height
    over = _strip(page, x0, x1, bands[0][0] - 3 * height, first - 0.4 * height, slope)
    upper = _lines(over, page.scale) if over else []
    if not upper:
        return None, [], 'no line over its rows to compare it with'
    names = [v for v in ys if bands[0][0] < v < bands[header_rows - 1][1]] if header_rows else []
    if any(a < line < b for line in upper for a, b in zip(names, names[1:])):
        return None, [], 'a line parts its header'  # what stands over that line may be the end of the title
    own, other = (_own_slope(page, x0, x1, v, slope) for v in (y, upper[-1]))
    if own is None or other is None or abs(_degrees(own) - _degrees(other)) > AGREE:
        return None, [], 'the two lines do not run side by side'
    if columns[0][1] <= x0 or columns[-1][0] >= x1:
        return None, [], 'its columns are not known'
    return round(y, 1), upper, ''
