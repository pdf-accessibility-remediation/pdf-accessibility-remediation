"""textmodes.py: which marked text of a page is drawn invisibly (the hidden text of a scan), also inside forms.

    hidden_runs(content, resources, inside)   {stream: its MCIDs with hidden text}; stream: None for the page's own content, else the form's objgen

The text mode (Tr) is part of the graphics state: a form begins with the one in force where it is drawn, and what it sets itself ends with it. So the
page is read in the order it draws, with q and Q, and each form is read again where another mode is in force. A form that is drawn both visibly and
invisibly has hidden text. A stream that isn't in the result is drawn by nothing that was read here, so nothing is known of its text.
"""

from collections.abc import Callable, Iterable
from typing import Any

import pikepdf

from lib import mcsplit

HIDDEN = (3, 7)  # nothing is painted: 7 only clips what is drawn after it
SHOWS = ('Tj', 'TJ', "'", '"')
Stream = tuple[int, int] | None
Run = tuple[Stream, int] | None


def hidden_runs(
    content: Iterable[Any], resources: Any, inside: Callable[[Any], Iterable[Any] | None]
) -> dict[Stream, set[int]]:
    """content: the page's instructions; inside(form): a form's, or None when they can't be read (it is then left out)."""
    found: dict[Stream, set[int]] = {}
    read: set[tuple[Stream, int, Run]] = set()

    def walk(instructions: Iterable[Any], res: Any, stream: Stream, mode: int, around: Run) -> None:
        found.setdefault(stream, set())
        saved: list[int] = []
        marks: list[Run] = [around]
        for x in instructions:
            op = str(x.operator)
            if op == 'q':
                saved.append(mode)
            elif op == 'Q' and saved:
                mode = saved.pop()
            elif op == 'Tr' and len(x.operands):
                mode = int(x.operands[0])
            elif op in ('BDC', 'BMC'):
                mcid = mcsplit._mcid(x, res) if op == 'BDC' else None
                marks.append(marks[-1] if mcid is None else (stream, mcid))
            elif op == 'EMC' and len(marks) > 1:
                marks.pop()
            elif op in SHOWS and mode in HIDDEN and marks[-1] is not None:
                found[marks[-1][0]].add(marks[-1][1])
            elif op == 'Do' and len(x.operands):
                draw(((res or {}).get('/XObject') or {}).get(x.operands[0]), res, mode, marks[-1])

    def draw(form: Any, res: Any, mode: int, around: Run) -> None:
        if not isinstance(form, pikepdf.Stream) or str(form.get('/Subtype')) != '/Form':
            return
        here = (form.objgen, mode, around)
        instructions = None if here in read else inside(form)
        if instructions is not None:
            read.add(here)  # before it is read: a form that draws itself is read once
            walk(instructions, form.get('/Resources') or res, form.objgen, mode, around)

    walk(content, resources, None, 0, None)
    return found
