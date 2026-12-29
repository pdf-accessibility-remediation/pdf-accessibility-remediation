"""lib/tabletitles.py: marks a line in capitals that may be the title of a printed table (#227).

    mark(text, below, size, body_size)   {'table_title': 'maybe'} or {}

Such a title looks like a heading to the AI and to auto-taggers. Real headings can look the same, so a marked line is never left out. A
book's own title and a chapter's heading are larger than the text and get no mark: in 42 books every real table title was printed at
1.05 times the text's size or smaller, and every one of those was at 1.19 times or larger.
"""
import re

from lib import headfilter

KEY = 'table_title'
WORDS = 4                  # words of two letters or more that a title has
LARGEST = 1.15             # times the size of the book's text
FORMAT = ('. table_title "maybe": the line is in capitals, has four or more words, is about as large as the text or smaller, and the line after it is in capitals too or opens '
          'with "(in". The title of a printed table looks so, above its units or its column names, and is no heading. A heading over two lines, or one with another heading '
          'under it, looks the same: decide it from its words, its page and its neighbors')


def _capitals(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) > 3 and sum(c.isupper() for c in letters) >= .9 * len(letters)


def mark(text: str, below: str, size: float | None, body_size: float) -> dict[str, str]:
    """below: the text of the next line on the same page, or ''. size: the line's own, None when it has no printed letters."""
    if not size or size > LARGEST * body_size:
        return {}
    if not _capitals(text) or len(re.findall(r'[^\W\d_]{2,}', text)) < WORDS:
        return {}
    below = below.strip()[:80]
    if re.match(r'\(\s*in\b', below, re.I):
        return {KEY: 'maybe'}
    if not _capitals(below) or headfilter.PART.match(below) or below.split() == text.split():
        return {}
    return {KEY: 'maybe'}
