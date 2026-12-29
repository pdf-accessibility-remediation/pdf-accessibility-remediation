"""apply_outline.py: the bookmarks, made from the heading tags when the file has none."""

from typing import Any

import pikepdf

from lib import plpages
from lib.apply_parts import HEADING_LEVEL, live_types
from lib.apply_run import ApplyRun, ok
from lib.apply_text import desc_mcids, desc_runs, elem_chars
from lib.apply_tree import S, all_elems, elem_text, norm_ws, reindex


def setup(run: ApplyRun) -> None:
    run.OUTLINE_OF = {}  # heading -> (title, page, place) of its bookmark
    run.LABEL_OF: dict[
        tuple[int, int], str
    ] = {}  # heading -> the chapter label that became its start, as it is printed
    # [(tag, its level, its entry in OUTLINE_OF)] of the headings that the bookmarks were last built from
    run.OUTLINE_MADE_OF: list[tuple[tuple[int, int], int, tuple | None]] = []


def headings_now(run: ApplyRun) -> list[tuple[pikepdf.Dictionary, int]]:
    """[(tag, its level)] of every heading in the tag tree, in reading order. Only after fix_standard_remaps(): from then on a tag is what its type says."""
    type_now = live_types(run)
    levels = ((el, HEADING_LEVEL.get(type_now(S(el)))) for el, _parent in all_elems(run))
    return [(el, level) for el, level in levels if level]


def _made_of(
    run: ApplyRun, tree: list[tuple[pikepdf.Dictionary, int]]
) -> list[tuple[tuple[int, int], int, tuple | None]]:
    return [(el.objgen, level, run.OUTLINE_OF.get(el.objgen)) for el, level in tree]


def finish_outline(run: ApplyRun) -> None:
    """The bookmarks that fix_outline() built are built again when a later step added, removed or changed a heading, or the words it begins with."""
    if (run.log['bookmarks'] or {}).get('built') and _made_of(run, headings_now(run)) != run.OUTLINE_MADE_OF:
        fix_outline(run)


def starts_with(run: ApplyRun, tag: tuple[int, int], words: str, top: float) -> None:
    """A heading took other words at its start after its bookmark was made: the bookmark gets them too, and leads to where they are printed (top, on the page
    of the heading). finish_outline() writes it. The rest of the title stays as it was read before the language step moved any text."""
    if tag in run.OUTLINE_OF:
        title, page, _place = run.OUTLINE_OF[tag]
        run.OUTLINE_OF[tag] = (norm_ws(f'{words} {title}')[:200], page, _place_of(run, page, top))


def _label_as_printed(run: ApplyRun, tag: tuple[int, int], title: str) -> str:
    """The title of a heading that a chapter label was joined to, with the label's own spaces: "CHAPTER" and "3" on two lines have none between them in the
    text. A label whose letters a correction changed stays as the title has it."""
    label = norm_ws(run.LABEL_OF.get(tag, ''))
    end = 0
    for char in label.replace(' ', ''):
        while title[end : end + 1].isspace():
            end += 1
        if title[end : end + 1] != char:
            return title
        end += 1
    return norm_ws(f'{label} {title[end:]}') if label else title


def title_chars(run: ApplyRun, el: pikepdf.Dictionary) -> list[dict[str, Any]]:
    """The characters of a tag, those of a heading without the chapter label that was joined to it automatically: for the steps that hold a heading's words
    against a list of titles, the notes, the bibliography or the index. "CHAPTER 2 Harbor" is the title "Harbor" to them, as it was above it."""
    chars = elem_chars(run, el)
    left = len(''.join(run.LABEL_OF.get(el.objgen, '').split()))
    at = 0
    while left > 0 and at < len(chars):
        left -= len(''.join(chars[at]['text'].split()))
        at += 1
    return chars[at:]


def _place_of(run: ApplyRun, page: int, top: float) -> dict[str, float]:
    """Where a bookmark leads: a little above `top`, in the PDF's own coordinates."""
    pc = run.PL.pages[page - 1]
    x, _, _, y = plpages.in_pdf(pc, pc.mediabox[0], top, pc.mediabox[2], top)
    above = -4 if pc.rotation in (90, 180) else 4
    # a page on its side: its height is the PDF's x
    return {'left': x + above} if pc.rotation in (90, 270) else {'top': y + above}


def fix_outline(run: ApplyRun):
    """Only when the file has heading tags and no bookmarks at all: build them from the headings, in tag-tree order,
    nested by level. Title = the heading's ActualText if it has one, else its text (as a reader gets it: the OCR rewrites
    and a person's corrections made, #215); target = the heading's page and top.
    An existing bookmark tree is never touched. Called again for the headings fix_contents_heads() makes: the bookmarks
    made before keep the title and place they have, read before the language step moved any text."""
    ol_root = run.pdf.Root.get('/Outlines')
    if ol_root is not None and '/First' in ol_root and not (run.log['bookmarks'] or {}).get('built'):
        run.log['bookmarks'] = {'built': False, 'why': 'the file already has bookmarks'}
        return
    reindex(run)
    heads = []
    tree = headings_now(run)
    for el, lvl in tree:
        if el.objgen in run.OUTLINE_OF:
            heads.append((lvl, *run.OUTLINE_OF[el.objgen]))
            continue
        # #180 L4; #215: corrected words
        title = (
            norm_ws(run.SPOKEN_OF[el.objgen])
            if el.objgen in run.SPOKEN_OF
            else norm_ws(str(el.get('/ActualText')))
            if '/ActualText' in el
            else norm_ws(elem_text(run, el, now=True))
        )
        title = _label_as_printed(run, el.objgen, title)
        ms = desc_mcids(run, el, run.eff_pg.get(el.objgen))
        pg = run.eff_pg.get(el.objgen) or min((p for p, _ in ms if p), default=None)
        if not title or pg is None:
            continue
        # #166: by stream
        tops = [
            c['top']
            for p_, sk, m in desc_runs(run, el, run.eff_pg.get(el.objgen))
            if p_ == pg
            for c in run.RI.chars_at(pg, sk, m)
        ]
        top = min(tops, default=run.PL.pages[pg - 1].mediabox[1])  # no text: the page's top
        run.OUTLINE_OF[el.objgen] = (title[:200], pg, _place_of(run, pg, top))
        heads.append((lvl, *run.OUTLINE_OF[el.objgen]))
    run.OUTLINE_MADE_OF[:] = _made_of(run, tree)
    if not heads:
        if (run.log['bookmarks'] or {}).get('built'):  # a person turned the last heading into a paragraph
            with run.pdf.open_outline() as outline:
                outline.root.clear()
        run.log['bookmarks'] = {'built': False, 'why': 'no heading tags with text'}
        return
    with run.pdf.open_outline() as outline:
        outline.root.clear()
        stack = []  # (level, OutlineItem)
        for lvl, title, pg, at in heads:
            item = pikepdf.OutlineItem(title, pg - 1, 'XYZ', **at)
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            (stack[-1][1].children if stack else outline.root).append(item)
            stack.append((lvl, item))
    ok(run, 'bookmarks: built from heading tags', len(heads) - (run.log['bookmarks'] or {}).get('items', 0))
    run.log['bookmarks'] = {'built': True, 'items': len(heads)}
