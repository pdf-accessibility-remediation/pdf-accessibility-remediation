"""tagnuls.py: the NUL characters (U+0000) that some publishers' files have at the end of a tag's text ("figure 1.1" and a NUL).

    without_end_nuls(string)   the PDF string without them, or None when it ends with none
    clean(tags)                takes them off /Alt, /ActualText, /E and /T of these tags; the number of strings changed
    shown(text)                a text of digest.json without them, for the report and the review page

A NUL is not printed and says nothing, but a program that reads the text may show or speak something for it. Only the NULs at the very
end go: a space before them, a NUL inside the text and every other character stay. In a UTF-16 string every second byte of plain
English text is zero, so what a string ends with is asked of its characters, never of its bytes.
"""

import re
from collections.abc import Iterable

import pikepdf

from lib import pikeloops  # noqa: F401  for its loops over arrays

NUL = '\x00'
KEYS = ('/Alt', '/ActualText', '/E', '/T')
UTF16_MARKS = (b'\xfe\xff', b'\xff\xfe')


def without_end_nuls(string: pikepdf.String) -> pikepdf.String | None:
    """The string without the NUL characters it ends with, its other bytes as they are; None when it ends with none."""
    text = str(string)
    wanted = text.rstrip(NUL)
    if wanted == text:
        return None
    raw = bytes(string)
    width = 2 if raw.startswith(UTF16_MARKS) else 1
    kept = pikepdf.String(raw[: len(raw) - width * (len(text) - len(wanted))])
    return kept if str(kept) == wanted else pikepdf.String(wanted)


def shown(text: str | None) -> str | None:
    """A tag's text from digest.json as a person is shown it. audit.py writes each NUL there as the four characters \\x00; those at the end go,
    as they do from the finished PDF. None when the tag has no such text."""
    return None if text is None else re.sub(r'(?:\\x00|\x00)+\Z', '', text)


def clean(tags: Iterable[pikepdf.Dictionary]) -> int:
    """Takes the NUL characters off the end of these tags' texts. Returns how many strings changed; a second pass changes none."""
    changed = 0
    for tag in tags:
        for key in KEYS:
            string = tag.get(key)
            kept = without_end_nuls(string) if isinstance(string, pikepdf.String) else None
            if kept is not None:
                tag[key] = kept
                changed += 1
    return changed
