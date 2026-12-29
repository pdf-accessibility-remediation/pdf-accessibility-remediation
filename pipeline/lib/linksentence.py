"""lib/linksentence.py: the sentence of the book that a web address stands in, which becomes the name of its link (lib/apply_links.py). Text only.

    OWN                               stands for the link's own address in a text
    without_others(text, addresses)   the text without the addresses that other links lead to
    sentence(text, whole)             the sentence around OWN, or with whole=True (a caption) all of the text

An address that is taken out must not make a sentence end where the book has none: in "Harbor Studies 3 (1999): 5–9. https://… (part 1)" the
sentence goes on after the address. So OTHER holds its place until the sentence is found.
"""

import re
from collections.abc import Iterable

from lib import linknames

OWN = '\x00'
OTHER = '\uffff'  # a character that no text has

# Where a sentence ends: also before the number of a note. The period after one capital letter is an initial's ("John T. Woolley", "Ā. Smith"), unless the
# number of the next note follows it: _sentences() asks that.
ENDS = re.compile(r'(?<=[.!?])\s+(?:(?=[A-Z\u00C0-\u024F\u201c"(\[])|(?P<note>(?=\d{1,3}\.\s)))')
# one letter alone, also with an ʻokina in front of it or with its marks as characters of their own, and its period
ONE_LETTER = re.compile(r'(?<!\w)\u02bb?([^\W\d_])[\u0300-\u036f]*\.$')

# A closing quotation mark after the period: a title in a list of works goes on ("“The Old Harbor.” In Collected Verses"), but words that are quoted
# from the middle of a sentence end one there ("shows “where no such harbor lies.” See …"), and so does what comes before "See" and a name or a title.
# Such words stand inside running words, right after a small letter and a space: a title that begins with a small letter comes after a period or a comma
# ("Ito, Ann. “e-Government in Asia.” Journal of Tides").
QUOTED = re.compile(
    r'((?<=[a-z\u00DF-\u00F6\u00F8-\u00FF] )\u201c[a-z\u00DF-\u00F6\u00F8-\u00FF][^\u201c\u201d]*[.!?]\u201d)\s+(?=[A-Z\u00C0-\u00DE\u201c(\[])'
)
SEE = re.compile(r'(?<=[.!?]\u201d)\s+(?=See (?:also )?[A-Z\u00C0-\u00DE\u201c])')
CUT = '\ufffe'  # a place that these two find


def without_others(text: str, addresses: Iterable[str]) -> str:
    """`text` with OTHER for every whole address of `addresses`, also one that a line change cuts. The link's own is OWN by then."""
    for address in sorted(addresses, key=len, reverse=True):
        if linknames.ADDRESS.match(address):
            # not the beginning of a longer address; with the number of the next note
            pattern = linknames.address_in(address) + r'/?(?![/?=&%#_~-]*\w)(?:\.\d{1,3}(?=\.\s))?'
            text = re.sub(pattern, OTHER, text)
    return text


def _after_an_initial(text: str) -> bool:
    """Whether a text ends with the initial of a name: a capital letter of any alphabet, alone, and a period."""
    found = ONE_LETTER.search(text)
    return bool(found) and found[1].isupper()


def _sentences(text: str) -> list[str]:
    out, begin = [], 0
    for end in ENDS.finditer(text):
        if end['note'] is None and _after_an_initial(text[begin : end.start()]):
            continue
        out.append(text[begin : end.start()])
        begin = end.end()
    return [*out, text[begin:]]


def sentence(text: str, whole: bool = False) -> str:
    # a note or an entry that ends in an address runs into the next one's number or name: no space is read at a line change inside an address
    text = re.sub(rf'(?<={OWN})([.!?][\u201d"\u2019)]*)(?=\d{{1,3}}\.\s|[A-Z][^\W\d_]*[\s,.])', r'\1 ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    if not whole:
        text = SEE.sub(CUT, QUOTED.sub(rf'\1{CUT}', text))
        text = next(part for piece in text.split(CUT) for part in _sentences(piece) if OWN in part)
    return text.replace(OTHER, '')
