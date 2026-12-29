"""lib/markspeech.py: which words a screen reader is given instead of the printed ones by the marks in a page's content, not by its tags.

    replaced(page, runs, printed)      why some of these runs are not read as they are printed, or ''

"/P <</MCID 4 /ActualText (Chapter Three)>> BDC … EMC" replaces the text of run 4, and a mark around several runs replaces them all: also a mark on the
page around a form that it draws ("/Span <</ActualText (…)>> BDC /Fm0 Do EMC"). lib/restorecheck.py asks this of the finished PDF, lib/apply_headings.py
of a chapter label before it joins it to its title. Local, no model; nothing is written.
"""

from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

import pikepdf

from lib import tagfix

Run = tuple[int | None, int]  # (the form's object number, None: the page's own content; MCID)
SHOWS = {'Tj', 'TJ', "'", '"'}
SAYS = ('/ActualText', '/Alt', '/E')
DEEP = 8  # forms inside forms

OTHER = 'the marks in its text give other words in its place'
UNREADABLE = "the marks in the page's content could not be read"


@dataclass(eq=False)
class _Mark:
    """One piece of marked content: from its BDC or BMC to its EMC."""

    run: Run | None  # when it has an MCID
    says: dict[str, str]  # its replacement texts
    shows: list[int] = field(default_factory=list)  # the text operators in it, numbered over the page
    runs: list[Run] = field(default_factory=list)  # the runs that begin in it, itself included
    within: list['_Mark'] = field(default_factory=list)  # the marks around it


def _bare(text: Any) -> str:
    return ''.join(str(text or '').split())


def _form(operands: Any, resources: Any) -> Any:
    found = ((resources or {}).get('/XObject') or {}).get(operands[0]) if len(operands) else None
    return found if isinstance(found, pikepdf.Stream) and str(found.get('/Subtype')) == '/Form' else None


def _marks(page: Any) -> list[_Mark]:
    """Every mark of a page, in the order they open, those in the forms it draws included."""
    out: list[_Mark] = []
    count = 0

    def read(source: Any, resources: Any, stream: int | None, around: list[_Mark], depth: int) -> None:
        nonlocal count
        open_ = list(around)
        for ins in pikepdf.parse_content_stream(source):
            op = str(ins.operator)
            if op in ('BDC', 'BMC'):
                props = tagfix.bdc_props(ins.operands, resources) if op == 'BDC' else None
                props = {} if props is None else props
                run = (stream, int(props['/MCID'])) if '/MCID' in props else None
                mark = _Mark(run, {key: str(props[key]) for key in SAYS if key in props}, within=list(open_))
                open_.append(mark)
                out.append(mark)
                if run is not None:
                    for one in open_:
                        one.runs.append(run)
            elif op == 'EMC' and len(open_) > len(around):
                open_.pop()
            elif op in SHOWS:
                count += 1
                for one in open_:
                    one.shows.append(count)
            elif op == 'Do' and depth < DEEP and (form := _form(ins.operands, resources)) is not None:
                read(form, form.get('/Resources') or resources, form.objgen[0], open_, depth + 1)

    obj = getattr(page, 'obj', page)
    read(page, tagfix.inherited(page, '/Resources') or obj.get('/Resources'), None, [], 0)
    return out


def _covers(mark: _Mark) -> list[Run] | None:
    """The runs whose whole text a mark replaces, or None when it replaces a part of a run."""
    if mark.runs:
        return mark.runs
    around = next((one for one in reversed(mark.within) if one.run is not None), None)
    return [around.run] if around is not None and around.shows == mark.shows else None


def replaced(page: Any, runs: Collection[Run], printed: Callable[[Run], str]) -> str:
    """'' when every replacement text on, around or inside `runs` says what is printed there. An /Alt or an /E is never that, and a text for a part of a run
    can't be held against the print. printed(run): the characters that a run draws."""
    asked = set(runs)
    try:
        marks = _marks(page)
    except Exception:
        return UNREADABLE
    for mark in marks:
        if not mark.says or not mark.shows and not _bare(''.join(mark.says.values())):
            continue
        if asked.isdisjoint(mark.runs) and not any(one.run in asked for one in mark.within):
            continue
        covered = _covers(mark)
        if covered is None or set(mark.says) != {'/ActualText'}:
            return OTHER
        if _bare(mark.says['/ActualText']) != ''.join(_bare(printed(run)) for run in covered):
            return OTHER
    return ''
