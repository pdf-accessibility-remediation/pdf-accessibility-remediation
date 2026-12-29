"""restorecheck.py (#227): the lines that lib/restoreline.py gave back, looked at once more in the finished PDF, for verify.py. Local, no model.

    misread(path, log)                       the lines given back that the finished PDF doesn't read as apply.py's log says
    without_given_back(found, log, pages)    verify.py's findings about running heads still read, without those lines

A line is known by its page, its words and its place on the page (`box` in the log), never by its words alone.
"""

from collections import Counter
from collections.abc import Iterable
from typing import Any

import pikepdf

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page: it patches pdfplumber
import pdfplumber

from lib import colorder, hiddenlines, pikeloops  # noqa: F401
from lib.restoreline import LOG, same_place, spot


def _bare(text: Any) -> str:
    return ''.join(str(text or '').split())


def _given_back(log: dict | None) -> list[dict]:
    return [row for row in (log or {}).get(LOG) or [] if row.get('done')]


def _inside(char: dict, box: list, top: float) -> bool:
    """Whether the middle of a character stands in a line's place. top: of the visible page."""
    x, y = (char['x0'] + char['x1']) / 2, (char['top'] + char['bottom']) / 2 - top
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _speech(el: Any, row: dict, roles: dict[str, str]) -> str:
    """What is wrong with the tag that reads a line given back, or ''."""
    type_ = hiddenlines.standard(str(el.get('/S')), roles)
    if type_ != f'/{row.get("role") or "P"}' and not (row.get('joined') and type_ in hiddenlines.GOES_ON_IN):
        return f'it is read as another kind of tag ({type_[1:]})'
    for _ in range(hiddenlines.DEEP):
        if not isinstance(el, pikepdf.Dictionary) or '/S' not in el:
            break
        if '/ActualText' in el or '/Alt' in el:
            return 'other words are read in its place'
        el = el.get('/P')
    return ''


class _Finished:
    """The finished PDF: its marked content in reading order, each by hiddenlines._key(), with its tag."""

    def __init__(self, pdf: pikepdf.Pdf, pl: Any) -> None:
        self.pdf, self.pl = pdf, pl
        self.order = [(hiddenlines._key(pdf, w), w[3]) for w in hiddenlines._walk(pdf, colorder.document(pdf))]
        self.place = {key: i for i, (key, _) in enumerate(self.order)}
        self.roles = hiddenlines.roles_of(pdf)

    def key(self, page: int, char: dict) -> tuple:
        return hiddenlines._key(self.pdf, (page, char.get('mcs'), char.get('mcid') or 0))

    def line(self, row: dict) -> tuple[str, set]:
        """(what is wrong with a line given back, or '', its marked content)."""
        if not row.get('box'):
            return 'its place was not recorded', set()
        seen, visible = hiddenlines._seen(self.pl.pages[row['page'] - 1])
        chars = [c for c in seen if _inside(c, row['box'], visible[1])]
        if Counter(''.join(c['text'] for c in chars)) != Counter(_bare(row['text'])):
            return 'its words are not found at their place', set()
        if any(c.get('tag') == 'Artifact' or c.get('mcid') is None for c in chars):
            return 'screen readers still skip it', set()
        runs = {self.key(row['page'], c) for c in chars}
        if not runs <= self.place.keys():
            return 'no tag reads it', set()
        said = [_speech(self.order[self.place[run]][1], row, self.roles) for run in runs]
        return next((why for why in said if why), ''), runs

    def moved(self, row: dict, runs: set, new: set) -> bool:
        """Whether a line is read at another place than right after (or before) the text that apply.py put it next to. new: the marked content of every
        line given back."""
        side = next((k for k in ('read_after', 'read_before') if k in row), None)
        if side is None:
            return False
        step = -1 if side == 'read_after' else 1
        at = (min if step < 0 else max)(self.place[run] for run in runs) + step
        while 0 <= at < len(self.order) and self.order[at][0] in new:  # another line given back at the same place
            at += step
        if not 0 <= at < len(self.order):
            return True
        page, left, top = row[side]
        return not any(
            spot(c)[1:] == (left, top) and self.key(page, c) == self.order[at][0] for c in self.pl.pages[page - 1].chars
        )


def misread(path: str, log: dict | None) -> list[dict[str, Any]]:
    """[{'page', 'text', 'why'}]: the lines given back that the PDF at path doesn't read as the log says. The steps after them ran in between."""
    rows = _given_back(log)
    if not rows:
        return []
    wrong, runs_of = {}, {}
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as pl:
        finished = _Finished(pdf, pl)
        for i, row in enumerate(rows):
            wrong[i], runs_of[i] = finished.line(row)
        new = set().union(*runs_of.values())
        for i, row in enumerate(rows):
            if not wrong[i] and finished.moved(row, runs_of[i], new):
                wrong[i] = 'it is read at another place'
    return [{'page': row['page'], 'text': row['text'], 'why': wrong[i]} for i, row in enumerate(rows) if wrong[i]]


def _is_given_back(finding: dict, entry: dict | None, rows: list[dict]) -> bool:
    """Whether a finding is about exactly a line given back: the printed line it names stands at that line's place and holds its words, no more. entry:
    the page's lines (lib/structrows.py's page_entry())."""
    edge = ('first',) if finding.get('zone') == 'top' else ('above_last', 'last')
    named = [line for key in edge for line in (entry or {}).get(key) or [] if line['text'][:80] == finding.get('text')]
    if len(named) != 1 or not named[0].get('x'):
        return False
    line = named[0]
    box = [line['x'][0], line['top_pt'], line['x'][1], line['bottom_pt']]
    return any(_bare(row['text']) == _bare(line['text']) and same_place(box, row.get('box')) for row in rows)


def without_given_back(found: dict, log: dict | None, pages: Iterable[dict] = ()) -> dict:
    """verify.py's findings about lines at the edge of the page (lib/structrows.py's find()) without the lines given back: they are text, so the
    advice to hide them as running heads would undo it. Any other line stays, also one with the same words. pages: page_entry() of every page. found is
    changed and returned."""
    back: dict[Any, list[dict]] = {}
    for row in _given_back(log):
        back.setdefault(row.get('page'), []).append(row)
    entries = {entry['page']: entry for entry in pages if entry['page'] in back}
    for key in ('heads', 'close', 'maybe') if back else ():
        found[key] = [
            x
            for x in found.get(key) or []
            if not _is_given_back(x, entries.get(x.get('page')), back.get(x.get('page')) or [])
        ]
    return found
