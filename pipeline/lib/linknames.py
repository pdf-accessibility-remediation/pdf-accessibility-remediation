"""linknames.py (#227): what a link says: the words under its area, and on a contents page the entry that it stands in. No AI.

    linknames.readable(chars, web)          # the words of a link's characters: "Japanese" where the file draws "J apanese"
    linknames.pieces(chars, web)            # the same, piece by piece, each with the character that it comes from
    linknames.without_silent_spaces(chars)  # the characters without the spaces that take no room on the page
    linknames.without_silent_soft_hyphens(chars)   # each soft hyphen inside a line as what the page shows there
    linknames.without_soft_hyphens(text, keeps)    # the words whole that a soft hyphen cuts at the end of a line
    linknames.closed(text)                  # a printed piece of a web address as the address has it
    linknames.like_an_address(text)         # whether a text without spaces is a web address or a piece of one
    linknames.leads_there(piece, address, then, before)   # whether a link's address is the printed one that this piece is part of
    linknames.words_in(text)                # its words, in small letters
    linknames.address_alone(text)           # the web address in a text that says nothing else but the day it was read
    linknames.own_address(text, address)    # a printed piece of the link's own web address, without spaces
    linknames.address_in(address)           # a pattern that finds a web address in a text, however its lines break
    linknames.spaced_as(now, spoken)        # the accepted spoken text of a link's heading, where only its spaces differ from the name
    linknames.said(words, printed)          # 'The Mission, page 31' for the entry "The Mission 31" that leads to the page printing 31, else None
    linknames.with_own_words(now, new)      # the same, with the words of its own that the link says before it now
    linknames.links_of(entry, ...)          # the links inside one entry, without those of an entry inside it
    linknames.several(words, numbers)       # whether the tag seems to hold more than one entry
    linknames.stays(now, printed)           # whether a name that this run didn't make is left as it is
    linknames.only_addresses(links)         # verify.py: the links that say nothing but a web address, or that and the day it was read

The first description of a link comes from the words under its area on the page. Areas are often taller than their line, so they
take in words or the page number of the line above, and the longest entries lose their second line. Whether a narrow space is inside a word is
best told by its whole line, of which a link has only a part: noroomwords.say_which() notes it on the characters first (`inside`). The entry's own tag has the
words in order, whatever the area covers. It is used only where the entry proves itself: its words end in one page number, no
other page number stands between them, and the link leads to the page that prints that number. A name that the PDF had already
stays, unless it says nothing or another page.
"""

import bisect
import re
import urllib.parse
from collections.abc import Callable, Collection, Iterable
from typing import Any

from lib import gaptext, linkalts, noroomwords

# characters written without a space between them, also at a line change (Korean has spaces)
CJK = re.compile(
    '[\u2e80-\u2fdf\u3000-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\U00020000-\U0003ffff]'
)
ADDRESS = re.compile(r'https?://|www\.', re.I)
# what a printed web address has, or a piece of one on the next line, and the words of a book don't
ADDRESS_LIKE = re.compile(
    r'https?:|www\.|\w\.\w+/|%[0-9A-F]{2}|\w=\w|&\w+=|\w\.(?:html?|php|pdf|cfm|aspx?|com|org|net|edu|gov)\b', re.I
)
AROUND_ADDRESS = '.,;:()<>[]"\'\u2018\u2019\u201c\u201d'
ONLY_ADDRESS = re.compile(r'\s*(?:https?://|www\.)(?P<rest>\S*)\s*')
# The words of a date, and of the day an address was read or changed: "Accessed October 3, 2023.", "Last modified May 5, 2021."
CHANGED = {'updated', 'modified', 'revised'}  # inside quotation marks each of these can be a title
LOOKED_AT = {'accessed', 'retrieved', 'visited', 'viewed', 'consulted', 'checked', *CHANGED}
MONTHS = 'january february march april may june july august september october november december'.split()
DATE_WORDS = {*LOOKED_AT, *MONTHS, *'jan feb mar apr jun jul aug sep sept oct nov dec'.split()}
DATE_FILL = {'last', 'in', 'as', 'of', 'by', 'st', 'nd', 'rd', 'th', 'archived'}
# an address in a text, also with the day right behind it: "https://two.org/a(accessed May 5, 2021)"
WITH_A_DAY = re.compile(rf'(?:https?://|www\.)\S*?(?=[(\[](?:last\s)?(?:{"|".join(sorted(LOOKED_AT))})\b|\s|$)', re.I)
FIRST_PIECE = re.compile(r'(?<!\S)\S+')
# The site that a printed address without http begins with: "example.org/a", "example.design". A file's name ("index.php/a") looks the same: only
# what the page prints before it tells them apart.
SITE = re.compile(
    r'(?:[^\W_](?:[\w-]*[^\W_])?\.)+(?:[^\W\d_]{2,}|xn--[a-z0-9-]+)(?::\d+)?(?=[/?#]|$)',
    re.I,
)
LONE_DOT = re.compile(r'(?:.*\bwww)?\.', re.I)  # a dot printed by itself, or the one behind "www"
JOINS = (
    '-/?#&=%_'  # a web address goes on after one of these, and a piece that begins with one goes on from the line above
)
# At the start of a line, or without a space before it: the address above goes on here
GOES_ON = re.compile(r'[-\u00ad\u2010\u2011/]|[\u2012\u2013.?#&=%_+~]\w')
# A slash that stands apart from the address before it and, on the same line, from the word behind it: "licence / new"
SLASH_APART = re.compile(r'(?<=\s)/[^\S\n]+(?=\S*\w)')
# "/new" or "/-new", not the slash that an address ends with ("/.")
SLASH_AND_WORD = re.compile(r'/[-\u00ad\u2010-\u2013.?#&=%_+~]?\w')
LONG_CODE = 12  # characters: "38CDEFD7429165A7"
# A space leaves less than this part of the type size between its neighbours: it takes no room. Measured on 9 books: the spaces inside words
# leave 0.05 at most, the narrowest real ones, on lines set tight, 0.062 (so gaptext.GAP_EM, 0.10, would join whole words). A space that the
# publisher didn't mark has to be narrower (noroomwords.inside_a_word): "See also" stands at 0.049.
NO_ROOM_EM = 0.06
SOFT = '\u00ad'
# A soft hyphen inside a line that has less room than this stands for a space (0.17 to 0.20 of the type size in the file that does so); a
# printed hyphen takes 0.28 or more.
HYPHEN_EM = 0.25
CUT_WORD = re.compile(rf'([^\W_]*){SOFT}+(?:\s?([^\W_]+))?')
NUMBER = re.compile(
    r'(?P<words>.*?)(?P<gap>\s*(?:[.·•…_]\s*){2,}|\s*…\s*|\s*)(?P<number>\d+|[ivxlcdm]+|[IVXLCDM]+)', re.S
)
SEVERAL = re.compile(r'\d\s*[,;&–—-]\s*$')  # "5, 7" and "12–14" are not one page number
OTHERS_END = re.compile(r'\d|(?:^|\s)[ivxlcdm]+\s*$')  # a number, or a roman one at the end: the end of another entry
COUNTED = re.compile(
    r'(?:^|\W)(?:chapter|part|section|volume|vol|book|unit|lesson|number|no|act|scene|appendix|figure|table|plate|map|war|phase|stage|'
    r'level|grade|day|week|article|module|step|case|study|type)\W*$',
    re.I,
)  # a number after one of these belongs to the title
INSIDE = re.compile(
    r'(?<![\w.,:/–—-])(\d+|[ivxlcdm]+)(?=\s+[^\W\d_])'
)  # a number between words, as the end of an entry before the next one has it
SAYS_PAGE = re.compile(r'\bpage\s+(\w+)\W*$', re.I)


def _one_line(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _upright(*chars: dict[str, Any]) -> bool:
    return all(char.get('upright', True) is not False for char in chars)


def _size(*chars: dict[str, Any]) -> float:
    return max(1.0, *(float(char.get('size') or 0) for char in chars))


def _right_edge(chars: list[dict[str, Any]], at: int) -> float:
    """The right edge of the character chars[at]. A combining mark drawn over a letter ends where that letter ends."""
    edge = chars[at]['x1']
    while at and gaptext.ZERO_WIDTH.fullmatch(chars[at]['text']) and chars[at - 1]['text'].strip():
        at -= 1
        edge = max(edge, chars[at]['x1'])
    return edge


def _no_room(chars: list[dict[str, Any]], before: int, after: int) -> bool:
    """Whether the characters at `before` and `after` stand side by side on one upright line, too close for a space between them."""
    left, right = chars[before], chars[after]
    size = _size(left, right)
    if not _upright(left, right) or abs(right['bottom'] - left['bottom']) > 0.5 * size or right['x0'] <= left['x0']:
        return False
    return right['x0'] - _right_edge(chars, before) < NO_ROOM_EM * size


def _new_line(last: dict[str, Any], char: dict[str, Any]) -> bool:
    """Whether char stands on another printed line than last. A raised note number, a large first letter and the letters of a column set one
    under another don't."""
    if last.get('page_number') != char.get('page_number'):
        return True
    if char['top'] == last['top'] or not _upright(last, char):
        return False
    shared = min(last['bottom'], char['bottom']) - max(last['top'], char['top'])
    if shared >= 0.5 * min(last['bottom'] - last['top'], char['bottom'] - char['top']):
        return False
    near = 0.3 * _size(last, char)
    return abs(char['x0'] - last['x0']) >= near or abs(char['x1'] - last['x1']) >= near


def _silent(chars: list[dict[str, Any]], before: int, after: int) -> bool:
    """Whether the spaces between the characters at `before` and `after` are inside a word or an address."""
    if not _no_room(chars, before, after):
        return False
    if any(noroomwords.says_nothing(space) for space in chars[before + 1 : after]):
        return True
    if CJK.match(chars[before]['text'][-1]) and CJK.match(chars[after]['text']):
        return True
    notes = [space['inside'] for space in chars[before + 1 : after] if 'inside' in space]
    if _in_an_address(chars, before, after):
        return noroomwords.inside_a_word(chars, before, after)
    if notes:
        return all(notes)
    return noroomwords.inside_a_word(chars, before, after) and not noroomwords.set_tight(chars, before)


def _in_an_address(chars: list[dict[str, Any]], before: int, after: int) -> bool:
    """Whether the characters at `before` and `after` are part of a printed web address, read across the spaces in it that take no room."""
    first, last = before, after
    while first and before - first < 300:
        to = first - 1
        while to and not chars[to]['text'].strip():
            to -= 1
        if first - to > 1 and not _no_room(chars, to, first):
            break
        first = to
    while last + 1 < len(chars) and last - after < 300:
        to = last + 1
        while to + 1 < len(chars) and not chars[to]['text'].strip():
            to += 1
        if to - last > 1 and not _no_room(chars, last, to):
            break
        last = to
    return like_an_address(''.join(char['text'] for char in chars[first : last + 1] if char['text'].strip()))


def like_an_address(text: str) -> bool:
    """Whether a text without spaces is a web address or a piece of one: "captains/owners", "suffers.36" and "1.66-meter" are none."""
    return bool(ADDRESS_LIKE.search(text))


def words_in(text: str) -> set[str]:
    """Its words in small letters. A month that a line change cut ("Octo-ber") is one word."""
    whole = re.sub(r'(?<=[^\W\d_])[-\u00ad]\s?(?=[a-z])', '', text)
    return {word.lower() for word in re.findall(r'[^\W\d_]+', whole)}


def address_alone(text: str) -> str:
    """The web address, or the piece of one at the beginning, in a text that says nothing else but the day it was read ("https://two.org/a (accessed
    May 5, 2021)."). Any other text as it is."""
    found = WITH_A_DAY.search(text) or FIRST_PIECE.search(text)
    if found is None:
        return text
    words = words_in(f'{text[: found.start()]} {text[found.end() :]}')
    return found[0] if words & LOOKED_AT and words <= DATE_WORDS | DATE_FILL else text


def _site_and_rest(address: str) -> tuple[str, str]:
    """The site of a web address, in small letters, and what follows it. An address without http has its site first."""
    rest = re.sub(r'^(?:https?:)?//', '', address, flags=re.I)
    end = re.search(r'[/?#]|$', rest).start()
    site = rest[:end].rpartition('@')[2].lower()
    return re.sub(r':(?:80|443)$', '', site).rstrip('.'), rest[end:]


def _apart(left: str, gap: str, right: str) -> bool:
    """Whether the white space `gap` keeps two printed texts apart: a space on one line, unless a sign of an address stands beside it. An address runs
    on over a line change, and some files print a space after its hyphens ("the- pearl- diver")."""
    return bool(gap) and '\n' not in gap and closed(left)[-1:] not in JOINS and closed(right)[:1] not in JOINS


def _around_a_dot(left: str, right: str) -> bool:
    """Whether the space between two printed texts stands beside a dot as some files draw it inside a site: "www . example . org". The full stop of a
    sentence stands right behind its word, so a dot there counts only after "www"."""
    if LONE_DOT.fullmatch(left):
        return bool(re.match(r'\w', right))
    return bool(re.search(r'\w$', left) and re.match(r'\.\w', right))


def _in_a_code(before: str, after: str) -> bool:
    """Whether a place in an address is inside a long code of letters and digits in its question: "?pid=38CD|EFD7429165A7"."""
    code = re.search(r'[^\W_]*$', before)[0] + re.match(r'[^\W_]*', after)[0]
    return '?' in before and len(code) >= LONG_CODE and bool(re.search(r'\d', code) and re.search(r'[^\W\d_]', code))


def _ends_there(target: str, end: int, then: str) -> bool:
    """Whether the address `target`, of which the page prints the part before `end`, is the one that the page prints there. then: what is printed next.
    As far as the address goes on in it, over spaces and line changes, it has to be the same, each word of it whole: "-old" is not "-older". Where
    the printed address stops, a part of the target has to end: /licence is borne out by /licence/old and /licence?from=book, and not by /licences or
    /licence-old. A line can also end inside the target's question ("?id" of "?id=7", or a part of a long code).
    A slash that stands apart behind it goes on with it on the same line too, and is read together with its word, whether they touch or not:
    "/licence /new" and "/licence / new" are neither /licence/old nor /licence/. In "/licence/ new" the slash ends a part, and the sentence goes on,
    unless the target goes on with a longer word that begins with that one: "/licence/ old" is not /licence/older.
    Two spaces on one line are read over where the target goes on with the next word: one beside a dot inside the site ("example . org"), and one
    inside the question before a word that looks like a piece of an address ("%7ctx NU%7ctxTR"). The site has to be printed to its end."""
    start, stopped, next_line = end, False, False
    site_end = re.search(r'[/?#]|$', target).start()
    then = SLASH_APART.sub('/', then)
    for found in re.finditer(r'(\s*)(\S+)', then):
        gap, raw = found.groups()
        word, more = closed(raw).lower(), target[end:]
        if not word:
            continue
        on_this_line = bool(gap) and '\n' not in gap
        beside_a_dot = end < site_end and '.' in (target[end - 1], word[0])
        in_question = '?' in target[:end] and like_an_address(word)
        if beside_a_dot or in_question or not _apart(target[:end], gap, word) or _in_a_code(target[:end], more):
            if more.startswith(word):
                end += len(word)
                continue
            last = word.rstrip(AROUND_ADDRESS)  # the sentence ends behind the address
            if last and more.startswith(last):
                end += len(last)
                stopped = True
                break
        if SLASH_AND_WORD.match(raw) or not on_this_line and GOES_ON.match(raw):
            return False  # the page goes on with another part than the target
        # another word on the next line, or behind a sign of the address that is printed by itself ("- new")
        stopped, next_line = True, raw[0] not in AROUND_ADDRESS and (not on_this_line or end > start)
        break
    if end < site_end:
        return False
    printed, more = target[:end], target[end:]
    if printed[-1] == '/':  # the end of a part, unless the next line goes on with another word than the target
        return not (more and next_line)
    if printed[-1] in JOINS:  # the address goes on after it
        return not more and not next_line
    if not more or more[0] in '/?#':
        return True
    if more[0] == '-' or '?' not in printed:
        return False
    return more[0] in '&;=' or not stopped and (not more[0].isalnum() or _in_a_code(printed, more))


def _addresses_with(piece: str, before: str) -> tuple[list[str], bool]:
    """The printed web addresses that end with this piece, each from its site on: the piece alone, or with what the page prints before it. Then whether
    the piece goes on from an address right before it, with only a line change, a sign of the address or a dot inside its site between them."""
    found: list[str] = []
    text, cut = piece, False
    dotted = 0  # how long the text was at the last printed space beside a dot
    for word in reversed(list(re.finditer(r'(\S+)(\s*)', before))):
        if _apart(word[1], word[2], text):
            if not _around_a_dot(closed(word[1]), text):
                break
            dotted = dotted or len(text)
        first = closed(word[1]).lower()
        cut = cut or text == piece and len(first) > 1 and first[-1] in JOINS  # "https://another-" ends the line above
        text = first + text
        address = text.lstrip(AROUND_ADDRESS)
        # without http the earlier line has to begin with a site itself: "another" before "example.design" makes no site of the two
        if ADDRESS.match(address) or SITE.match(first.strip(AROUND_ADDRESS)):
            if dotted and len(_site_and_rest(address)[1]) >= dotted:
                break  # the dot stands behind the site: "https://two.org/a . example.design" are two addresses
            found.append(address)
    goes_on = bool(found)
    whole = f'www{piece}' if piece[0] == '.' else piece  # "www" ends the line above
    if ADDRESS.match(piece) or not (goes_on or cut) and (ADDRESS.match(whole) or SITE.match(whole)):
        found.append(whole)
    return found, goes_on


def _same_address(printed: str, target: str, then: str) -> bool:
    """Whether a printed address that begins with its site names the target's own site, whole, and then the same way on it. A line can end inside the
    site ("https://exam", "ple.org/a"): then what the page prints next has to complete it."""
    (own, way), (site, rest) = _site_and_rest(printed), _site_and_rest(target)
    if not own:
        return False
    for begins in (own,) if ADDRESS.match(printed) else (own, f'www.{own}'):
        same = begins == site or not way and site.startswith(begins)
        if same and rest.startswith(way) and _ends_there(site + rest, len(begins + way), then):
            return True
    return False


def leads_there(piece: str, address: str, then: str = '', before: str = '') -> bool:
    """Whether a link's web address is the printed one that this piece is part of, however its hyphens and letters are printed. then, before: what the
    page prints right after the piece and right before it, with a line break where a line ends. The printed address has to name the link's own site,
    whole, and then the same way on it: https://example.org/licence is not https://anotherexample.org/licence and not https://example.org/licences.
    A piece without a site ("licence", "index.php/a") counts only with the address that the page prints before it. Where the page prints none
    there, a piece that can't begin an address ("/a", "-old") only has to stand somewhere behind the link's site."""
    whole = closed(piece).lower().lstrip(AROUND_ADDRESS.replace('.', ''))
    printed = whole.rstrip(AROUND_ADDRESS)
    if not printed:
        return False
    then = whole[len(printed) :] + then
    addresses, goes_on = _addresses_with(printed, before)
    for target in (closed(address).lower(), closed(urllib.parse.unquote(address)).lower()):
        if any(_same_address(text, target, then) for text in addresses):
            return True
        if goes_on or printed[0] not in JOINS:
            continue
        site, rest = _site_and_rest(target)
        places = re.finditer(f'(?={re.escape(printed)})', rest)
        if any(_ends_there(site + rest, len(site) + at.start() + len(printed), then) for at in places):
            return True
    return False


def without_silent_spaces(chars: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same characters without the spaces that take no room on the page: some files draw a space inside a word and move back over it
    ("J apanese"). chars: pdfplumber's, in the order they are read. A space at the start or the end, at a line change or in turned text stays,
    and so does a narrow one between two words on a line set tight ("See also")."""
    chars = [char for char in chars if char.get('text')]
    out: list[dict[str, Any]] = []
    spaces: list[dict[str, Any]] = []
    last = None
    for at, char in enumerate(chars):
        if not char['text'].strip():
            spaces.append(char)
            continue
        if spaces and (last is None or not _silent(chars, last, at)):
            out += spaces
        spaces = []
        out.append(char)
        last = at
    return out + spaces


def without_silent_soft_hyphens(chars: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same characters, with each soft hyphen inside a printed line read as what the page shows there: nothing where the letters beside it
    touch ("Acknowl|edgments"), a space where they stand a space apart (some files draw their spaces with this character), and a hyphen where
    the room is wider than a space. One at the end of a line stays: it can be part of a web address (without_soft_hyphens)."""
    chars = [char for char in chars if char.get('text')]
    if not any(SOFT in char['text'] for char in chars):
        return chars
    solid = [at for at, char in enumerate(chars) if char['text'].strip().strip(SOFT)]
    out = []
    for at, char in enumerate(chars):
        after = bisect.bisect_right(solid, at)
        if char['text'].strip() != SOFT or after in (0, len(solid)):
            out.append(char)
            continue
        left, right = solid[after - 1], solid[after]
        if not _upright(chars[left], chars[right]) or _new_line(chars[left], chars[right]):
            out.append(char)
        elif not _no_room(chars, left, right) and not any(not c['text'].strip() for c in chars[left + 1 : right]):
            room = chars[right]['x0'] - _right_edge(chars, left)
            out.append({**char, 'text': ' ' if room < HYPHEN_EM * _size(chars[left], chars[right]) else '-'})
    return out


def pieces(chars: Iterable[dict[str, Any]], web: bool = False) -> list[tuple[str, dict[str, Any] | None]]:
    """readable() piece by piece: (what is read, the character that it comes from), with None for a space that no character draws."""
    out: list[tuple[str, dict[str, Any] | None]] = []
    word = 0  # where the last word begins in out
    last = None
    for char in without_silent_soft_hyphens(without_silent_spaces(chars)):
        text = char['text'].replace(
            '\x00', ''
        )  # some files put this character into their text: a reader has nothing to say for it
        if not text:
            continue
        if not text.strip():
            out.append((text, char))
            word, last = len(out), None
            continue
        if (
            not web
            and last is not None
            and last['text'][-1] not in gaptext.HYPHENS
            and _new_line(last, char)
            and not (CJK.match(last['text'][-1]) and CJK.match(text))
            and not ADDRESS.search(''.join(said for said, _char in out[word:]))
        ):
            out.append((' ', None))
            word = len(out)
        out.append((text, char))
        last = char
    return out


def readable(chars: Iterable[dict[str, Any]], web: bool = False) -> str:
    """What a link's characters say: without_silent_spaces(), and a space where a new line begins without one, except after a hyphen,
    between two letters of Chinese or Japanese, and inside a printed web address, which can run on to the next line. web: the link leads to a
    web address, and its area may hold only a piece of it: nothing is added."""
    return ''.join(text for text, _char in pieces(chars, web))


def same_line(last: dict[str, Any], char: dict[str, Any]) -> bool:
    """Whether char stands on the same printed line as last."""
    return not _new_line(last, char)


def without_soft_hyphens(text: str, keeps: Callable[[str, str], bool]) -> str:
    """`text` with the words whole that a soft hyphen cuts at the end of a line ("Consecu|tive"). keeps(first, second): whether the book writes
    the word with a hyphen ("self-care"), which then stands there."""

    def whole(found: re.Match) -> str:
        first, second = found[1], found[2] or ''
        return f'{first}-{second}' if first and second and keeps(first, second) else f'{first}{second}'

    return CUT_WORD.sub(whole, text)


def closed(text: str) -> str:
    """A printed piece of a web address as the address has it: without spaces, and with a plain hyphen for every hyphen and dash."""
    return re.sub('[\u00ad\u2010-\u2013]', '-', re.sub('[\\s\u200b]+', '', text))


def address_in(address: str) -> str:
    """A pattern that finds a web address in a text, with http or https, with the spaces and hyphens of a line change in it, and with an en
    dash or a soft hyphen printed for a hyphen. An address that begins with www. may stand without http."""
    between = '[\\s\u00ad\u200b\u2010-]*'
    printed = {"'": "['’]", '’': "['’]", '-': '[-\u00ad\u2010-\u2013]'}
    rest = re.sub(r'^https?://', '', address, flags=re.I)
    bare = rest.lower().startswith('www.')
    start = between.join(('(?:https?:', '/', '/', ')?' if bare else ')')) if bare or rest != address else ''
    return start + between.join(printed.get(char, re.escape(char)) for char in rest) + '[\u00ad\u200b]*'


def own_address(text: str, address: str) -> str:
    """`text` with no space inside the link's own web address, which it holds whole or is a printed piece of: such a space is never part of it."""

    def unspaced(piece: str) -> str:
        return re.sub('[\\s\u200b]+', '', piece).replace(SOFT, '-')  # a hyphen at the end of a line

    if address and (found := re.search(address_in(address), text)):
        return text[: found.start()] + unspaced(found[0].rstrip(f'{SOFT}\u200b')) + text[found.end() :]
    whole = unspaced(text)
    printed = re.sub(r'^https?://', '', whole, flags=re.I).strip('.,;:()')
    is_address = '/' in whole or len(re.findall('[._=-]', whole)) > 1 or ADDRESS.match(whole)
    return whole if is_address and printed and printed.lower() in address.lower() else text


def spaced_as(now: str, spoken: str) -> str | None:
    """`spoken` in one line, where a link says exactly its characters with other spaces between them now, else None."""
    if ''.join(now.split()) != ''.join(spoken.split()):
        return None
    new = _one_line(spoken)
    return new if new and new != now else None


def several(words: str, numbers: Collection[str], above: str | None = None) -> bool:
    """Whether a contents entry seems to hold another entry before its last one ("Other Entry 1 Its Books 2"): a page number of the book stands
    between its words, and not as part of a title ("1 The Mission", "Chapter 2 The Mission"). numbers: what the book's pages print. above: the page
    of the entry before this one, where it is known. The pages of a contents list go up, so a lower number ends no entry."""
    text = _one_line(words)
    for m in INSIDE.finditer(text):
        before = text[: m.start()]
        if m[1] not in numbers or not any(c.isalpha() for c in before) or COUNTED.search(before):
            continue
        if above and above.isdigit() and m[1].isdigit() and int(m[1]) < int(above):
            continue
        return True
    return False


def stays(now: str, printed: str | None) -> bool:
    """Whether a link keeps the name that it had before this run: it says something, and no other page than the one that the link leads to."""
    if not linkalts.names(now):
        return False
    m = SAYS_PAGE.search(_one_line(now))
    return m is None or m[1] == _one_line(printed)


def said(words: str, printed: str | None) -> str | None:
    """The description for a link in an entry that reads `words` and leads to a page that prints `printed`, or None."""
    text, printed = _one_line(words), _one_line(printed)
    if not printed or not text.endswith(printed):
        return None
    m = NUMBER.fullmatch(text)
    if m is None or m['number'] != printed:
        return None
    title = m['words'].rstrip()
    if not any(c.isalpha() for c in title) or SEVERAL.search(title):
        return None
    if not printed.isdigit() and not m['gap'] and title[-1:].isalpha():
        return None  # "Civil": a word that only ends like a roman number
    return f'{title}, page {printed}'


def with_own_words(now: str, new: str) -> str:
    """`new`, after the words that the link says before it now, when they belong to no other entry ("Chapter Two …", printed above the entry
    and tagged beside it). Spaces are not compared: the entry may have them where the words under the link's area had none."""
    now, new = _one_line(now), _one_line(new)
    if not now.replace(' ', '').endswith(new.replace(' ', '')):
        return new
    at, left = len(now), len(new.replace(' ', ''))
    while left:
        at -= 1
        left -= now[at] != ' '
    before = now[:at]
    return f'{before}{new}' if before.endswith(' ') and not OTHERS_END.search(before) else new


def only_addresses(links: Iterable[tuple[int, Any]]) -> list[dict[str, Any]]:
    """[{'page', 'contents'}] for each link area that says nothing but a web address, or that and the day it was read. links: (page, the
    annotation). Where a line change comes right after "https://", the first area says only that and the next one the rest, which doesn't look like
    an address: the first counts, unless another area of the same address on the page does."""
    found = []
    for page, area in links:
        says = str(area.get('/Contents', ''))
        if begins := ONLY_ADDRESS.fullmatch(address_alone(says)):
            action = area.get('/A')
            found.append((page, says, str(action.get('/URI', '')) if hasattr(action, 'get') else '', begins['rest']))
    whole = {(page, leads) for page, _says, leads, rest in found if rest}
    return [{'page': page, 'contents': says} for page, says, leads, rest in found if rest or (page, leads) not in whole]


def links_of(
    entry: Any,
    kids: Callable[[Any], Iterable],
    is_tag: Callable[[Any], bool],
    is_link_area: Callable[[Any], bool],
    role: Callable[[Any], str],
) -> list[tuple[Any, Any]]:
    """[(the Link tag that holds it, the link's area)] for every link area in one contents entry, without those of an entry or a list inside it.
    An area under another tag, or another kind of annotation under a Link tag, is none."""
    out, stack = [], [entry]
    while stack:
        tag = stack.pop()
        for kid in kids(tag):
            if is_tag(kid):
                if role(kid) not in ('TOC', 'TOCI'):
                    stack.append(kid)
            elif role(tag) == 'Link' and is_link_area(kid):
                out.append((tag, kid.Obj))
    return out
