"""report_helpers.py: the small wordings that the report's tables share. report.py and the modules of lib/ that write its lines use the same ones.

show_controls(text)   the text, with a mark for each control character
exact_cell(text)      all of a text of the PDF, for a cell of a table
nc(count)             a count, or "not counted"
orphan_runs(count)    "1 orphan run", "3 orphan runs"
"""

import re

from lib.sections import in_cell

CONTROLS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')  # not a tab or a line break, which are spaces in a table


def show_controls(text: object) -> str:
    """The text with a mark such as "[control U+0007]" for each control character: nothing prints one, and a program may show or speak it anyhow.
    Before anything that takes white space together, since Python counts some of them as white space."""
    return CONTROLS.sub(lambda m: f'[control U+{ord(m[0]):04X}]', str(text or ''))


def exact_cell(text: object) -> str:
    """All of a text of the PDF for a cell of a table, with its "|" and its control characters; only a link is taken apart, as in report.py's cell()."""
    return in_cell(re.sub(r'\s+', ' ', show_controls(text)).strip()).replace('](', '] (')


def nc(count: object) -> object:
    """The count, or words for one that the verify file left empty."""
    return 'not counted' if count is None else count


def orphan_runs(count: int | None) -> str:
    return f'{nc(count)} orphan run{"" if count == 1 else "s"}'
