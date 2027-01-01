"""apply_captions.py: the caption of a small picture that was hidden as decoration becomes a paragraph.

A publisher tags an icon beside a line of text as a Figure and that line as its Caption. Once the icon is hidden as decoration, the line is a caption of
nothing. It is read as ordinary text then: its tag's type changes from Caption to P, and nothing else does.

    is_loose_caption(parent, siblings)     whether a Caption stands beside nothing it could belong to
    captions_as_they_were(run)             before the first step: the groups of the input that hold only pictures and their caption
    demote_captions(run)                   after the last step that moves, retypes or gives back a tag
    settle_captions(run)                   right before the file is saved: only what is a paragraph in the end stays in the log

A caption stays one unless everything below holds. Its group in the input is a Sect or a Div that holds pictures and this one caption on one page, and
nothing else. The work order or a person names every one of these pictures as decoration, and each of them was hidden whole. No decision names the
caption, or changes what its style means. It isn't numbered ("Figure 3"): such a caption beside a hidden picture means that something else is wrong. No
page scan is among the pictures. In the end it still stands alone in its group.
"""

import collections
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

import pikepdf

from lib.apply_parts import goes_in_a_circle, live_types, order_of_style
from lib.apply_run import ApplyRun, ok
from lib.apply_text import desc_runs, elem_gaptext
from lib.apply_tree import CT_SPOKEN, S, all_elems, is_elem, kids, mapped, reindex

LOG = 'decorative_captions'  # the log's key
LINE = 'figure: caption of a hidden decorative picture made ordinary text'  # in log['applied']
OWNERS = ('Figure', 'Table', 'L', 'TOC', 'Formula')  # a caption in one of these is its caption
PICTURED = ('Figure', 'Table', 'Formula')  # and one beside one of these may be
GROUPS = ('Sect', 'Div')
# what a group may stand in: anything else, such as a list or a table, gives its parts another meaning
AROUND = {'Document', 'DocumentFragment', 'Part', 'Art', 'Sect', 'Div', 'NonStruct'}
INLINE = {
    'Span',
    'Link',
    'Quote',
    'Em',
    'Strong',
    'Code',
    'Reference',
    'Lbl',
    'NonStruct',
}  # tags that a caption may hold
NUMBERED = re.compile(
    r'\W*(?:figures?|figs?|tables?|maps?|plates?|charts?|photos?|photographs?|illustrations?|images?|diagrams?|graphs?|box)'
    r'\b\W*(?:(?:no|nos|number)\b\W*)?(?:[a-z]{0,2}[-.]?\d|[ivxlc]+\b)',
    re.I,
)

Tag = tuple[int, int]
Run = tuple[int, int | None, int]  # (page, stream, MCID)


@dataclass(frozen=True)
class _Group:
    """One group of the input: a Sect or a Div that holds pictures and their caption, and nothing else."""

    caption: Tag
    parent: Tag
    page: int
    figures: dict[Tag, set[Run]]  # in the order they are read, each with its marked content
    runs: tuple[Run, ...]  # the caption's marked content
    others: frozenset[tuple[int, int]]  # (page, MCID) of every other tag's content on the page
    text: str


def setup(run: ApplyRun) -> None:
    run.CAPTION_GROUPS: list[_Group] = []
    # {a tag that the work order names as decoration: its marked content that is hidden now} (lib/apply_hiding.py)
    run.HIDDEN_RUNS: dict[Tag, set[Run]] = {}


def is_loose_caption(parent: str, siblings: Iterable[str]) -> bool:
    """Whether a Caption stands beside nothing it could be the caption of. parent: the type of the tag it stands in ("root" for none); siblings: the types
    of the tags in that one, itself included. verify.py counts such captions by the same rule."""
    return parent not in OWNERS and not any(kind in PICTURED for kind in siblings)


def _above(run: ApplyRun, el: pikepdf.Dictionary) -> Iterator[pikepdf.Dictionary]:
    tag = run.parent_of.get(el.objgen)
    while tag is not None and is_elem(run, tag) and tag.objgen != run.st.objgen:
        yield tag
        tag = run.parent_of.get(tag.objgen)


def _inside(run: ApplyRun, el: pikepdf.Dictionary) -> Iterator[pikepdf.Dictionary]:
    for kid in kids(run, el):
        if is_elem(run, kid):
            yield kid
            yield from _inside(run, kid)


def _runs(run: ApplyRun, el: pikepdf.Dictionary) -> list[Run]:
    return desc_runs(run, el, run.eff_pg.get(el.objgen))


def _speaks(tag: pikepdf.Dictionary) -> bool:
    return any(key in tag for key in CT_SPOKEN)


def _plain(run: ApplyRun, el: pikepdf.Dictionary, kind: str) -> bool:
    """Whether a tag's type can only mean `kind`: the file's role map gives it one meaning, and no decision changes that."""
    style = S(el)
    return (
        live_types(run)(style) == mapped(run, style) == kind
        and not goes_in_a_circle(run, style)
        and order_of_style(run, style)[0] is None
        and style not in run.PENDING_STD
    )


# ------------------------------------------------------------------ the input
def captions_as_they_were(run: ApplyRun) -> None:
    """Before any step: only here can one see which picture a caption was made for."""
    named = {row.get('obj') for row in _named(run)}
    if not named:
        return
    reindex(run)
    tags = all_elems(run)
    times = collections.Counter(el.objgen for el, _parent in tags)
    owned = collections.defaultdict(set)
    for page, mcid in (*run.owner, *run.fowner):
        owned[page].add((page, mcid))
    for el, parent in tags:
        if mapped(run, S(el)) == 'Caption' and parent.objgen != run.st.objgen:
            if group := _group(run, el, parent, times, named, owned):
                run.CAPTION_GROUPS.append(group)


def _named(run: ApplyRun) -> list[dict[str, Any]]:
    """The tags that the work order, or a person through it, names one by one as decoration."""
    order = run.wo.get('artifacts')
    rows = order.get('elements') if isinstance(order, dict) else None
    return [row for row in rows or [] if isinstance(row, dict) and row.get('type', 'Layout') == 'Layout']


def _group(
    run: ApplyRun,
    el: pikepdf.Dictionary,
    parent: pikepdf.Dictionary,
    times: collections.Counter[Tag],
    named: set[str],
    owned: dict[int, set[tuple[int, int]]],
) -> _Group | None:
    """The group of a caption when it is one that demote_captions() may act on."""
    if parent.objgen == (0, 0) or not any(_plain(run, parent, kind) for kind in GROUPS):
        return None
    if not all(mapped(run, S(tag)) in AROUND for tag in _above(run, parent)) or not _plain(run, el, 'Caption'):
        return None
    parts = kids(run, parent)
    figures = [part for part in parts if is_elem(run, part) and part.objgen != el.objgen]
    if not figures or len(figures) != len(parts) - 1 or not all(_plain(run, figure, 'Figure') for figure in figures):
        return None
    if any(times[part.objgen] != 1 or part.get('/P') is None or part.P.objgen != parent.objgen for part in parts):
        return None
    if not all(f'{figure.objgen[0]} {figure.objgen[1]}' in named for figure in figures):
        return None
    if any(_speaks(tag) for tag in (el, parent, *_above(run, parent), *_inside(run, el))):
        return None
    if not all(mapped(run, S(tag)) in INLINE for tag in _inside(run, el)):
        return None
    runs, text = _runs(run, el), elem_gaptext(run, el)
    pages = {page for part in parts for page, _stream, _mcid in _runs(run, part)}
    if not runs or not text or NUMBERED.match(text) or len(pages) != 1 or None in pages:
        return None
    page = pages.pop()
    if page in run.KEPT_SCANS or page in run.RESTORED_PAGES or page in run.UNREADABLE:
        return None  # a picture there may be the page itself
    if not all(_is_picture(run, figure, page) for figure in figures):
        return None
    hidden = {figure.objgen: set(_runs(run, figure)) for figure in figures}
    others = frozenset(owned[page] - {(at, mcid) for at, _stream, mcid in runs})
    return _Group(el.objgen, parent.objgen, page, hidden, tuple(runs), others, text)


def _is_picture(run: ApplyRun, figure: pikepdf.Dictionary, page: int) -> bool:
    """Whether a Figure draws an image and holds no tag of its own."""
    runs = {(stream, mcid) for _page, stream, mcid in _runs(run, figure)}
    images = run.PL.pages[page - 1].images
    return not any(_inside(run, figure)) and any((i.get('mcs'), i.get('mcid')) in runs for i in images)


# ------------------------------------------------------------------ the end of the run
def _mentions(value: Any, name: str) -> bool:
    """Whether a decision, at any depth, names this tag."""
    if isinstance(value, dict):
        return any(_mentions(part, name) for part in value.values())
    if isinstance(value, (list, tuple)):
        return any(_mentions(part, name) for part in value)
    return value == name


def _was_hidden(run: ApplyRun, figure: Tag, before: set[Run]) -> bool:
    """Whether a picture is hidden whole, in this run and by its own entry, and is still out of the tag tree."""
    name = f'{figure[0]} {figure[1]}'
    return (
        bool(before)
        and before <= run.HIDDEN_RUNS.get(figure, set())
        and name in (run.log.get('artifact_elements') or ())
        and figure not in run.parent_of
        and not any(_owned(run, at) for at in before)
    )


def _owned(run: ApplyRun, at: Run) -> bool:
    page, stream, mcid = at
    if stream is None:
        return (page, mcid) in run.owner
    return any(form.objgen[0] == stream for _el, form in run.fowner.get((page, mcid), ()))


def _still_alone(run: ApplyRun, group: _Group, kind_of: Any) -> pikepdf.Dictionary | None:
    """The caption, when it stands in its old group with its own words and nothing else does."""
    parent = run.parent_of.get(group.caption)
    if parent is None or parent.objgen != group.parent or kind_of(S(parent)) not in GROUPS:
        return None
    parts = kids(run, parent)
    if len(parts) != 1 or not is_elem(run, parts[0]) or parts[0].objgen != group.caption:
        return None
    el = parts[0]
    kinds = [kind_of(S(el))]
    if kinds != ['Caption'] or not is_loose_caption(kind_of(S(parent)), kinds):
        return None
    if any(_speaks(tag) for tag in (el, parent)) or any(kind_of(S(tag)) not in AROUND for tag in _above(run, parent)):
        return None
    if any(kind_of(S(tag)) not in INLINE for tag in _inside(run, el)):
        return None
    now = _runs(run, el)
    if not set(group.runs) <= set(now) or any(page != group.page for page, _stream, _mcid in now):
        return None  # its words were cut into more pieces at most, by a language or a joined word
    return el if group.others.isdisjoint((page, mcid) for page, _stream, mcid in now) else None


def demote_captions(run: ApplyRun) -> None:
    if not run.CAPTION_GROUPS:
        return
    reindex(run)
    kind_of = live_types(run)
    labels = {row.get('obj'): row.get('label') for row in _named(run)}
    decided = {key: value for key, value in run.wo.items() if key != 'artifacts'}
    rows = []
    for group in run.CAPTION_GROUPS:
        name = f'{group.caption[0]} {group.caption[1]}'
        figures = [f'{figure[0]} {figure[1]}' for figure in group.figures]
        if not all(_was_hidden(run, figure, before) for figure, before in group.figures.items()):
            continue
        if _mentions(decided, name) or (el := _still_alone(run, group, kind_of)) is None:
            continue
        el.S = pikepdf.Name.P
        ok(run, LINE)
        label = next((labels[figure] for figure in figures if labels.get(figure)), 'element')
        rows.append({'obj': name, 'page': group.page, 'figures': figures, 'text': group.text, 'label': label})
    if rows:
        run.log[LOG] = rows


def settle_captions(run: ApplyRun) -> None:
    """A caption that a later step took up again is not one of these."""
    rows = run.log.pop(LOG, None)
    if not rows:
        return
    reindex(run)
    kind_of = live_types(run)
    kept = []
    for row in rows:
        el = run.pdf.get_object(tuple(map(int, row['obj'].split())))
        if el.objgen in run.parent_of and kind_of(S(el)) == 'P':
            kept.append(row)
    run.log['applied'][LINE] -= len(rows) - len(kept)
    if kept:
        run.log[LOG] = kept
    else:
        del run.log['applied'][LINE]
