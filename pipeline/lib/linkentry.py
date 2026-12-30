"""lib/linkentry.py: sentences that name nothing beside a web address, and the entry that names it then (lib/apply_links.py). Text only.

    only_a_date(text)             whether a sentence says no more than a date, or the day an address was read
    only_points(before)           whether the words before an address only say that something is there
    of(before, after)             the words of a list's or a note's one entry up to its address, or None

"Kim Ann. 2004. “A History of Tides.” The Harbor Project. Online: https://… (retrieved February 22, 2019)." names its link in the sentences before the one
that the address stands in. They are used only where the text shows that it is one entry and that the address is its own:

- its shape is one that an entry of such a list has: the date of publication as a sentence of its own ("2004."), once, with an author or a title
  beside it; or it is a numbered note that ends with the place and the year in brackets ("(London: Macmillan, 1869)");
- nothing else in it is an address, no other note's number stands in it, and no other sentence but its last ends with a year;
- the words right before the address say that this is the work itself ("Online:", "Text available at"), give the day it was read, or are the end
  of the entry. "See" and "For details, see" lead to something else.

What fails any of this stays with a person: a title of another work is worse than an address. The words are the book's own. Only what belongs to the
address goes: the pointer, the day it was read, a note's number, and the line that stands for the author of the entry above with its year.
"""

import re

from lib import linknames, linksentence

# Review 06 R2 as Patrick settled it (07): a URL that ended its sentence "where the remaining words only point to it" is
# listed for a person. The words that only point or fill in such a sentence; any other word (a name, "record", "license",
# a title) says where the link goes, and the sentence stays the description.
POINTING_ONLY = {
    *'see at visit from via here for details detail more further information info please'.split(),
    *'go to available online can be found is are also click and or the a an this'.split(),
    *'link links website web site page on'.split(),
}

# A sentence that only says that something is at the address. Its words name no title, no person and no place: one to three small words after "the" or
# "this", also twice ("The full worksheet is available at", "The trailer for the film can be viewed online"); a word like "text" alone, or none ("Text
# available at", "Manuscript digitalized at", "Transliterated at"). "LC record available at" says what is there, and so does a sentence with more in it.
THING = '[Tt]ext|[Dd]ocument|[Ff]ile|[Cc]opy|[Tt]ranscript|[Mm]anuscript|[Aa]rticle|[Bb]ook|[Ii]mage|[Vv]ideo|[Ff]ilm|[Mm]ap|[Rr]ecording'
MADE = '[Tt]ransliterated|[Tt]ranscribed|[Tt]ranslated|[Dd]igiti[sz]ed|[Dd]igitali[sz]ed|[Rr]eproduced|[Aa]rchived|[Pp]osted'
ONLY_AVAILABLE = re.compile(
    r'(?:[Tt]h(?:e|is|ese)|[Aa]n?)(?: [a-z]+){1,3}(?: (?:for|of|to) (?:the|this|these)(?: [a-z]+){1,3})? (?:is|are|can be|may be) (?:also )?'
    r'(?:available|found|accessed|downloaded|viewed|seen|watched|heard|read) (?:(?:online )?(?:at|from|here)|online):?'
    rf'|(?:[Ff]ull )?(?:{THING}) available (?:(?:online )?(?:at|from|here)|online):?'
    rf'|(?:(?:{THING}) )?(?:{MADE}) (?:online )?(?:at|from):?'
)
ONLINE = re.compile(
    r'(?:[Aa]rchived |[Aa]vailable )?[Oo]nline(?: at)?:?|[Aa]vailable (?:at|from):?'
)  # the work that the entry names

# The words of a date, and of the day an address was read or changed: "Accessed October 3, 2023.", "Last modified May 5, 2021."
CHANGED = {'updated', 'modified', 'revised'}  # inside quotation marks each of these can be a title
LOOKED_AT = {'accessed', 'retrieved', 'visited', 'viewed', 'consulted', 'checked', *CHANGED}
MONTHS = 'january february march april may june july august september october november december'.split()
DATE_ONLY = {*LOOKED_AT, *MONTHS, *'jan feb mar apr jun jul aug sep sept oct nov dec'.split()}
DATE_FILL = {'last', 'in', 'as', 'of', 'by', 'st', 'nd', 'rd', 'th', 'archived'}

LONGEST = 300  # characters: a longer text is more than an entry
YEAR = r'(?:1[4-9]|20)\d\d[a-z]?'
MONTH = '(?:' + '|'.join(month.capitalize() for month in MONTHS) + ')'
# the date of publication as a sentence of its own
DATED = re.compile(
    rf'(?:^|(?<=[.!?\u201d"\u2019)\]]\s))(?:{MONTH} (?:\d{{1,2}}, )?{YEAR}|\d{{1,2}} {MONTH} {YEAR}|{YEAR}|n\.d)\.(?=\s|$)'
)
ENDS_WITH_YEAR = re.compile(rf'(?<!\d){YEAR}\.(?=\s)')
NOTE = re.compile(r'\d{1,3}\.\s+')
# another note's number, which "vol. 5, no. 11. Online:" has none of
NEXT_NOTE = re.compile(r'(?<!\b[Nn]o)(?<!\b[Vv]ol)[.!?)\u201d"]\s+\d{1,3}\.\s+(?=[A-Z\u201c"])')
PLACE_AND_YEAR = re.compile(rf'\([^()]*(?<!\d){YEAR}\)')
SAME_AUTHOR = re.compile(rf'[\u2014\u2013-]{{2,}}\.?\s+(?:{YEAR}\.\s+)?')
DOI = re.compile(r'\bdoi\b|\b10\.\d{4,}/', re.I)


def _words(text: str) -> set[str]:
    """Its words in small letters. A month that a line change cut ("Octo-ber") is one word."""
    whole = re.sub(r'(?<=[^\W\d_])[-\u00ad]\s?(?=[a-z])', '', text)
    return {word.lower() for word in re.findall(r'[^\W\d_]+', whole)}


def only_a_date(text: str) -> bool:
    """Whether a sentence without its address says no more than a date, with or without words that point: "See (accessed May 5, 2021)." names
    nothing."""
    words = _words(text)
    dates = DATE_ONLY - CHANGED if re.search('["\u201c\u201d]', text) else DATE_ONLY
    return bool(words & dates) and words <= POINTING_ONLY | dates | DATE_FILL


def only_points(before: str) -> bool:
    """Whether the words of a sentence before its address only say that something is there."""
    return bool(ONLY_AVAILABLE.fullmatch(before.strip().rstrip(' ([<')))


def _leads_to_it(sentence: str) -> bool:
    """Whether a sentence says that the work itself is at the address, and no more."""
    return only_points(sentence) or bool(ONLINE.fullmatch(sentence))


def _day_it_was_read(sentence: str) -> bool:
    return only_a_date(sentence) and bool(_words(sentence) & LOOKED_AT)


def _only_points_on(sentence: str) -> bool:
    return bool(_words(sentence)) and _words(sentence) <= POINTING_ONLY


def _after_a_title(sentences: list[str]) -> list[str]:
    """The sentences, with the words that only belong to an address apart from a quoted title before them: a quotation in a reference ends no
    sentence (lib/linksentence.py), so "“Tide Tables.” Online:" is one."""
    parts = []
    for sentence in sentences:
        title = re.fullmatch(r'(.*[.!?]["\u201d])\s+([^"\u201c\u201d]+)', sentence)
        apart = title and (_leads_to_it(title[2]) or _day_it_was_read(title[2]) or _only_points_on(title[2]))
        parts += [title[1], title[2]] if apart else [sentence]
    return parts


def _without_pointer(sentences: list[str]) -> list[str] | None:
    """The sentences without those that belong to the address at the end. None: the last one leads to something else than the work itself."""
    sentences = _after_a_title(sentences)
    if sentences and _leads_to_it(sentences[-1]):
        sentences.pop()
    while sentences and _day_it_was_read(sentences[-1]):
        sentences.pop()
    if not sentences or _only_points_on(sentences[-1]):
        return None
    return sentences


def _has_an_address(text: str) -> bool:
    return bool(DOI.search(text)) or any(linknames.like_an_address(word) for word in text.split())


def _begins_as_an_entry(text: str) -> bool:
    """Not in the middle of a sentence or of a title, as the second part of an entry does that a tagger cut in two."""
    first = re.match(r'[\s"\'\u2018\u201c(\[]*(\S)', text)
    marks = re.findall('[\u201c\u201d]', text)
    return bool(first) and first[1].isupper() and marks[:1] != ['\u201d']


def _dated(text: str) -> bool:
    """Whether it has the shape of an entry in a list of works: one date of publication as a sentence of its own, with an author or a title."""
    dates = list(DATED.finditer(text))
    if len(dates) != 1:
        return False
    others = [m for m in ENDS_WITH_YEAR.finditer(text) if not dates[0].start() <= m.start() < dates[0].end()]
    rest = f'{text[: dates[0].start()]} {text[dates[0].end() :]}'
    parts = [part for part in linksentence.sentences(rest) if re.search(r'[^\W\d_]{2,}', part)]
    return not others and (len(parts) > 1 or '\u201d' in rest)


def of(before: str, after: str) -> str | None:
    """The words of the entry that ends with an address, for its link, or None when nothing proves them. before, after: all the text of its tag before
    and after the address."""
    text, after = (re.sub(r'\s+', ' ', linksentence.plain(part)).strip() for part in (before, after))
    if _has_an_address(text) or _has_an_address(after):
        return None
    numbered = NOTE.match(text)
    text = text[numbered.end() :] if numbered else text
    if NEXT_NOTE.search(text):
        return None
    sentences = _without_pointer(linksentence.sentences(text))
    if sentences is None:
        return None
    text = ' '.join(sentences).strip(' ,;:')
    above = SAME_AUTHOR.match(text)
    named = text[above.end() :] if above else text
    if len(named) > LONGEST or not _begins_as_an_entry(named):
        return None
    places = list(PLACE_AND_YEAR.finditer(text))
    a_note = bool(numbered) and len(places) == 1 and not text[places[0].end() :].strip(' .') and not DATED.search(text)
    return named if _dated(text) or a_note else None
