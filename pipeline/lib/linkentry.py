"""lib/linkentry.py: sentences that name nothing beside a web address, and the entry that names it then (lib/apply_links.py). Text only.

    only_a_date(text)             whether a sentence says no more than a date, or the day an address was read
    only_points(before)           whether the words before an address only say that something is there, or to read it there
    ends_with_a_pointer(before)   whether the words before an address end with "Online:" or the like
    of(before, after)             the words of a list's or a note's one entry up to its address, or None

"Kim Ann. 2004. “A History of Tides.” The Harbor Project. Online: https://… (retrieved February 22, 2019)." names its link in the sentences before the one
that the address stands in. They are used only where the text shows that it is one entry and that the address is its own:

- its shape is one that an entry of such a list has: the date of publication as a sentence of its own ("2004."), once, with an author or a title
  beside it; or it is a numbered note that ends with the place and the year in brackets ("(London: Macmillan, 1869)");
- it is one entry (_one_entry, _one_note): one author or title before the date, at most one title in quotation marks, no year of another work, no
  second author, and nothing after its publisher. Each quotation mark and bracket that closes in it was opened in it;
- nothing else in it is an address, no other note's number stands in it, and no other address comes after its own;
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
# The same as a request: "Read more at", "See the full report at", "To learn more, visit". What it is about ("Read more about tides at") says where the
# link goes.
ASKS = 'read|see|view|visit|find|learn|watch|download|access|consult|check|browse'
SMALL = r'(?: (?!(?:about|on|of|for|in|regarding|concerning)\b)[a-z]+){0,4}'
REQUEST = re.compile(
    rf'(?:(?:please|click here to) )?(?:{ASKS})(?-i:{SMALL})(?: (?:at|from|here|via|on):?|:)'
    rf'|to (?:{ASKS})(?-i:{SMALL}),? (?:please )?(?:visit|see|go to|click here):?',
    re.I,
)
ONLINE = re.compile(
    r'(?:[Aa]rchived |[Aa]vailable )?[Oo]nline(?: at)?:?|[Aa]vailable (?:at|from):?'
)  # the work that the entry names

LONGEST = 300  # characters: a longer text is more than an entry
MOST_PARTS = 4  # the sentences after the date: a title, what it stands in, its number and a publisher
YEAR = r'(?:1[4-9]|20)\d\d[a-z]?'
MONTH = '(?:' + '|'.join(month.capitalize() for month in linknames.MONTHS) + ')'
# the date of publication as a sentence of its own
DATED = re.compile(
    rf'(?:^|(?<=[.!?\u201d"\u2019)\]]\s))(?:{MONTH} (?:\d{{1,2}}, )?{YEAR}|\d{{1,2}} {MONTH} {YEAR}|{YEAR}|n\.d)\.(?=\s|$)'
)
# a year, and not a part of "1953–1961" or "1945–47"
ONE_YEAR = re.compile(rf'(?<!\d)(?<!\d[\u2013-]){YEAR}(?![\u2013-]?\d)')
LAST_YEAR = re.compile(rf'(?<!\d)(?<!\d[\u2013-]){YEAR}\W*$')
NOTE = re.compile(r'\d{1,3}\.\s+')
# another note's number, which "vol. 5, no. 11. Online:" has none of
NEXT_NOTE = re.compile(r'(?<!\b[Nn]o)(?<!\b[Vv]ol)[.!?)\u201d"]\s+\d{1,3}\.\s+(?=[A-Z\u201c"])')
FIRST_PRINTED = re.compile(rf'\({YEAR}\)\s*$')  # "Reed, Ben. (1711) 2001."
PLACE_AND_YEAR = re.compile(rf'\([^()]*(?<!\d){YEAR}\)')
# what parts one sentence of an entry from the next, also after a closing quotation mark; a translation in brackets goes on
PART = re.compile(r'[.!?]["\u201d\u2019)\]]*(\s+)(?=["\u201c\u2018]|[^\W\d_]|[\u2014\u2013-]{2})')
SHORT_WORD = re.compile(r'\b(?:[Nn]o|[Vv]ol|[Ee]ds?|[Tt]rans|[Pp]p?|[Pp]t|[Rr]ev|[Ss]er|St|Dr|Mrs?|Ms|Jr|Sr|Mt)\.$')
# "Reed, Ben." and "Reed, Ben, and Ann Ito." as a sentence, with more after it. "Washington, DC: …" is none
GIVEN = r"(?:[^\W\d_a-z][^\W\d_]*\.?(?:[-'\u2019][^\W\d_]+\.?)?)"
AUTHOR_NAME = rf"(?:[a-z]{{1,3}} )?[^\W\d_a-z][^\W\d_]*(?:[ '\u2019-][^\W\d_]+){{0,2}}, {GIVEN}(?: {GIVEN}){{0,2}}(?:,? (?:and|&) {GIVEN}(?: {GIVEN}){{0,3}})?(?:, (?:eds?|trans|dir)\.?)?\.?"
AUTHOR = re.compile(AUTHOR_NAME)
# the same after the end of a sentence or a semicolon, also with initials ("Reed, B. J. Waves."); "Washington, D. C.: …" is a place
NEXT_AUTHOR = re.compile(
    rf'(?:[.!?]["\u201d\u2019)\]]*|;)\s+{AUTHOR_NAME}(?<=\.)\s+(?![A-Z]\.:)(?=["\u201c\u2018]|[^\W\d_])'
)
SINGLE = re.compile(r'(?<![^\s(])\u2018[^\u2018\u2019]*[.,?!]\u2019')  # a title in single quotation marks: ‘Tides.’
# "Ann Ito, …" and "Ito, Ann, …" at the beginning of a sentence
NAMED_FIRST = re.compile(rf'{GIVEN}(?: {GIVEN}){{0,3}}, ')
# a sentence that names the publisher, with which an entry ends: "Harbor Press.", "Washington, DC: The Harbor Office."
PUBLISHER = re.compile(
    r'.*\b(?:Press|Publish(?:ers|ing)(?: House)?|Books|Verlag)\W*|(?!In )[^\W\d_a-z][^:"\u201c]{1,40}: [^\W\d_a-z].*'
)
SAME_AUTHOR = re.compile(rf'[\u2014\u2013-]{{2,}}\.?\s+(?:{YEAR}\.\s+)?')
DOI = re.compile(r'\bdoi\b|\b10\.\d{4,}/', re.I)


def only_a_date(text: str) -> bool:
    """Whether a sentence without its address says no more than a date, with or without words that point: "See (accessed May 5, 2021)." names
    nothing."""
    words = linknames.words_in(text)
    dates = linknames.DATE_WORDS - linknames.CHANGED if re.search('["\u201c\u201d]', text) else linknames.DATE_WORDS
    return bool(words & dates) and words <= POINTING_ONLY | dates | linknames.DATE_FILL


def only_points(before: str) -> bool:
    """Whether the words of a sentence before its address only say that something is there, or ask to read it there."""
    words = before.strip(' ([<')
    return bool(ONLY_AVAILABLE.fullmatch(words) or REQUEST.fullmatch(words))


def _leads_to_it(sentence: str) -> bool:
    """Whether a sentence says that the work itself is at the address, and no more. "Read more at" can lead to another one."""
    return bool(ONLY_AVAILABLE.fullmatch(sentence.strip().rstrip(' ([<')) or ONLINE.fullmatch(sentence))


def ends_with_a_pointer(before: str) -> bool:
    """Whether the words before an address, a part of an entry, end with a sentence that says that the work itself is there."""
    sentences = _after_a_title(linksentence.sentences(before.strip()))
    return len(sentences) > 1 and _leads_to_it(sentences[-1])


def _day_it_was_read(sentence: str) -> bool:
    return only_a_date(sentence) and bool(linknames.words_in(sentence) & linknames.LOOKED_AT)


def _only_points_on(sentence: str) -> bool:
    words = linknames.words_in(sentence)
    return bool(words) and words <= POINTING_ONLY or bool(REQUEST.fullmatch(sentence.strip()))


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


def _outside_quotes(text: str) -> str | None:
    """`text`, as long as it is, with an x for each character inside quotation marks and square brackets, so that a title's own periods, years and
    names count for nothing. The period that ends a title stays. None where a mark closes that nothing opened, or never closes: the text begins in
    another entry, or runs into one. A book can print ” for the ] of a translation ("[Since When?”")."""
    out, open_marks = [], []
    for at, char in enumerate(text):
        inside = bool(open_marks)
        if char == '"' and '"' in open_marks or char == '\u201d':
            if not open_marks or open_marks[-1] not in ('"' if char == '"' else '\u201c', '['):
                return None
            open_marks.pop()
        elif char == ']' and open_marks:
            if open_marks.pop() != '[':
                return None
        elif char in '"\u201c[':
            open_marks.append(char)
        ends_a_title = char in '.!?' and text[at + 1 : at + 2] in ('"', '\u201d', ']')
        shown = not inside or not open_marks or ends_a_title
        out.append(char if shown else 'x')
    return None if open_marks else ''.join(out)


def _parts(outside: str) -> list[str]:
    """The sentences of an entry, from its text as _outside_quotes() has it. Initials ("Reed, B. J.") and short words ("vol. 5") end none."""
    parts, begin = [], 0
    for end in PART.finditer(outside):
        before = outside[begin : end.start(1)]
        if linksentence.after_an_initial(before) or SHORT_WORD.search(before) and not AUTHOR.fullmatch(before.strip()):
            continue  # "Reed, Ben, ed." is a sentence of its own
        parts.append(before)
        begin = end.end()
    return [part for part in [*parts, outside[begin:]] if re.search(r'[^\W\d_]{2,}', part)]


def _titles(outside: str) -> int:
    """How many titles in quotation marks stand in a text beside each other. One in round brackets and the one that a work stands in ("“Tides.” In
    “Harbors,” edited by Ben Reed") are no other work's."""
    outside = re.sub(r'\([^()]*\)', '', outside)
    outside = re.sub(r'(?<=["\u201d] )In (?:\u201cx*[^\w\s]*\u201d|"x*[^\w\s]*")', '', outside)
    return outside.count('\u201c') + (outside.count('"') + 1) // 2 + len(SINGLE.findall(outside))


def _another_work(outside: str) -> bool:
    """Whether a text names more than one work: two titles in quotation marks, a second author, or the line for "the same author" inside it."""
    if _titles(outside) > 1 or NEXT_AUTHOR.search(outside):
        return True
    return bool(re.search(r'[.!?]["\u201d)\]]*\s+[\u2014\u2013-]{2}', outside))


def _goes_on(parts: list[str]) -> bool:
    """Whether the sentences of a work, from its title on, are of one work alone: none is another author's name with more after it, and none comes after
    the publisher but its place ("The Harbor Office. Canberra, Australia.")."""
    for at, part in enumerate(parts[:-1]):
        if AUTHOR.fullmatch(part.strip()):
            return False
        a_place = at + 2 == len(parts) and AUTHOR.fullmatch(parts[-1].strip())
        if (at or _titles(part)) and PUBLISHER.fullmatch(part.strip()) and not a_place:
            return False
    return len(parts) <= MOST_PARTS


def _one_entry(text: str) -> bool:
    """Whether a text is one entry of a list of works, with one date of publication as a sentence of its own: an author or a title, the date, and what
    follows it: a title, what it stands in and a publisher; or all of these and then the date. The same year can stand in it again ("New York Times,
    February 25, 2019")."""
    outside = _outside_quotes(text)
    dates = list(DATED.finditer(outside)) if outside is not None else []
    if len(dates) != 1 or _another_work(outside):
        return False
    first = FIRST_PRINTED.sub('', outside[: dates[0].start()])
    if ONE_YEAR.search(first):
        return False
    before, after = _parts(first), _parts(outside[dates[0].end() :])
    if len(before + after) < 2 and not _titles(outside):
        return False
    if not after:
        return _goes_on(before[1:])
    year = re.search(r'\d{4}', dates[0][0])
    for at, part in enumerate(after):
        # a title without quotation marks can have a year in it, but not at its end
        years = [LAST_YEAR.search(part)] if at == 0 and not _titles(part) else ONE_YEAR.finditer(part)
        if any(found and (year is None or found[0][:4] != year[0]) for found in years):
            return False
    return len(before) <= 1 and _goes_on(after)


def _one_note(text: str) -> bool:
    """Whether the text of a numbered note is one work, which ends with its place and year in brackets."""
    outside = _outside_quotes(text)
    places = list(PLACE_AND_YEAR.finditer(outside)) if outside is not None else []
    if len(places) != 1 or _another_work(outside) or outside[places[0].end() :].strip(' .'):
        return False
    named = outside[: places[0].start()]
    parts = _parts(named)
    printed = ONE_YEAR.search(places[0][0])
    others = [  # "Harbors Act of 1967 (1967)" names its own year: one after a comma is another work's
        found
        for found in ONE_YEAR.finditer(named)
        if not printed or found[0] != printed[0] or named[: found.start()].endswith(', ')
    ]
    return (
        ';' not in named
        and not others
        and not DATED.search(outside)
        and len(parts) <= 2
        and not any(NAMED_FIRST.match(part) for part in parts[1:])
    )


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
    return named if _one_entry(text) or numbered and _one_note(text) else None
