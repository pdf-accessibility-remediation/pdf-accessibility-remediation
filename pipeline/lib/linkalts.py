"""linkalts.py (#227, 301q row 10, 304r): alt texts on links that a producer left there and that a reader would say instead of the link's words.

Some producers give every link the alt text "link object". Others leave a scrap of their own: "1" with a NUL character after it on a contents entry,
"http" on a printed web address, or the link's web address although the link also holds words. apply.py takes such an alt text away at the end of its
run, so that the printed words are read, and until then its steps treat the words as read (unspoken_owner()). lib/langboxes.py says the same about the
PDF as it came in. Both ask why_it_goes(), so the review page, a trial and the finished PDF have one answer.

    why_it_goes(link, page, reader)   why this link's alt text goes ('placeholder', 'number', 'scheme' or 'address'), or ''
    wrong(alt, said, destinations)    the same from the alt text, what a reader says without it, and where the link leads
    suspect(alt)                      the alt text has a form that can go: worth reading the page for
    speech(tag, page, reader)         what a reader says for a tag without its own alt text
    destinations(tag)                 where the areas of a link lead: web addresses, and '' for anything else
    shown(alt)                        the alt text without the NUL characters some producers end it with
    placeholder(alt)                  it is only "link object"
    names(text)                       a reader has something to say for this text
    together(rows)                    report.py: the log's `link_alts`, those with the same alt text and reason as one row

Everything else stays: a name in words ("University Library" on "University Library - new window", "Figure 1" on "Figure 1, enlarged view"), a number
that the link prints, another address than the link's own, every alt text of a link without print, one beside a spoken text of the tag's own (except
"link object", when that text says something: it is what is read), and one on a tag that can't be told from another (stored inside its parent, or in
two places of the tag tree)."""
import re
import unicodedata
from collections.abc import Callable, Collection, Iterator
from typing import Any, NamedTuple

import pikepdf

from lib import pikeloops  # noqa: F401  quick loops over pikepdf's lists

SCHEMES = {'http', 'https', 'www', 'ftp', 'mailto'}
LONG_NAME = 8                                    # a host's name of so many letters shows that the link prints the address, also without "http" or "www"
MORE = 6                                         # so many letters in words beside the address are words of the link's own
DEEP = 30                                        # tags inside each other: more is a damaged tag tree
REASONS = {'number': 'It was a number alone, and the link\'s printed words say more.',
           'scheme': 'It was only the start of a web address.',
           'address': 'It was only the web address, and the link prints other words too.'}
_HYPHENS = '-\u2010\xad'
LINE = '\n'                                      # in the text of a link: a new printed line begins here
NEXT_LINE = 3                                    # times the type size: a line that far below is still the next one
BREAK = r'[^\S\n]*\n\s*'                         # from the end of a printed line to the first character of the next one
PART_OF_ANOTHER = rf'\w(?:[@%=&/]|[{_HYPHENS}](?:{BREAK})?)?\Z'      # what stands before an address that is only the end of another one


class Reader(NamedTuple):
    """How the caller reads its PDF: apply.py from its index of the tag tree, lib/langboxes.py from the file."""
    page_of: Callable[[Any, int | None], int | None]              # (tag, the page of its parent) -> the page its content is on
    run_of: Callable[[Any, int | None], tuple | None]             # (a kid that is no tag, that page) -> its run (page, stream, MCID), or None
    chars_of: Callable[[tuple], list[dict[str, Any]]]             # run -> its characters, with their places on the page


def readable(char: dict[str, Any]) -> bool:
    """Not a space or an invisible character, and one that a reader can say."""
    text = char['text'].strip()
    if not text or text.startswith('(cid:') or ord(text[0]) == 0xFFFD:
        return False
    return unicodedata.category(text[0]) not in ('Co', 'Cn', 'Cc', 'Cf', 'Mn', 'Me')


def _between(last: dict[str, Any], char: dict[str, Any]) -> str:
    """What stands between two characters that follow each other: '' on one line, LINE where the print goes on at the start of the next line, and
    a space for any other change of height (another column, a raised number, turned text)."""
    size = max(char.get('size') or 0, last.get('size') or 0, 1)
    down = char['top'] - last['top']
    if abs(down) <= 0.5 * size:
        return ''
    return LINE if 0 < down <= NEXT_LINE * size and char['x0'] < last['x0'] else ' '


def printed(chars: list[dict[str, Any]]) -> str:
    """The text of a run's characters that a reader can say, with a space where the page has one and LINE where a new line begins. A soft
    hyphen stays, since a page can show it as a hyphen."""
    out, last = [], None
    for char in chars:
        if last is not None:
            out.append(_between(last, char))
        if readable(char) or char['text'] == '\xad':
            out.append(char['text'])
        elif char['text'].isspace():
            out.append(' ')
        last = char
    return ''.join(out)


def shown(alt: str) -> str:
    return re.sub(r'[\0\s]+\Z', '', alt).strip()


def placeholder(alt: str) -> bool:
    return ''.join(shown(alt).split()).casefold() == 'linkobject'


def names(text: str) -> bool:
    """Many readers pass over a lone "." or "-"."""
    return not placeholder(text) and any(c.isalnum() or c in '*†‡§¶#' for c in text)


def _bare(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold() if c.isalnum())


def _is_scheme(alt: str) -> bool:
    return shown(alt).casefold().rstrip(':/.') in SCHEMES


def _is_address(alt: str) -> bool:
    return bool(re.fullmatch(r'(?:https?://|ftp://|www\.)[^\s\0-\x1f]+', shown(alt), re.I))


def suspect(alt: str) -> bool:
    return placeholder(alt) or shown(alt).isdecimal() or _is_scheme(alt) or _is_address(alt)


def wrong(alt: str, said: str, destinations: Collection[str] = ()) -> str:
    """Why the alt text goes, or ''. said: speech(); destinations: destinations()."""
    if not names(said):
        return ''                                # the alt text is all the link has
    if placeholder(alt):
        return 'placeholder'
    text = shown(alt)
    if text.isdecimal():
        if _bare(text) == _bare(said):
            return ''
        cut_off = alt.rstrip().endswith('\0')    # the producer's own mark: an author's number has none
        printed = re.findall(r'\d+', unicodedata.normalize('NFKC', said))
        return 'number' if cut_off or unicodedata.normalize('NFKC', text) not in printed else ''
    if _is_scheme(alt):
        return 'scheme' if _bare(said) != _bare(text) else ''
    if _is_address(alt) and set(destinations) == {text} and _words_beside(text, said) >= MORE:
        return 'address'
    return ''


class Form(NamedTuple):
    """One way a page prints an address."""
    text: str
    least: int                                   # the length of the start that shows which address it is: to the end of the host's name
    host: int                                    # the length up to the path: letter case means nothing before it, and tells addresses apart in it


class Mark(NamedTuple):
    """A printed character that is no space."""
    char: str
    place: int                                   # in the text
    may_go: bool                                 # a hyphen at the end of a printed line: the address may have it, or the line break made it


def _words_beside(address: str, said: str) -> int:
    """How many letters the link's words have beside its printed address, or beside the start of it ("http:// www . example"): 0 when the
    print has no part of the address that shows whose it is, or goes on as another address."""
    text = unicodedata.normalize('NFKC', said)
    marks = _marks(text)
    for form in _printed_forms(address):
        for at, first in enumerate(marks):
            length, end = _match(form, marks, at)
            if length >= form.least and _stands_alone(text, first.place, end, form.text[length:]):
                return _letters_of_words(text[:first.place]) + _letters_of_words(text[end:])
    return 0


def _marks(text: str) -> list[Mark]:
    out = []
    for place, char in enumerate(text):
        if char in _HYPHENS:
            out.append(Mark('-', place, bool(re.match(BREAK, text[place + 1:]))))
        elif not char.isspace():
            out.append(Mark(char, place, False))
    return out


def _match(form: Form, marks: list[Mark], at: int) -> tuple[int, int]:
    """(how much of the form the print has from marks[at] on, the place in the text after it)."""
    length, end = 0, marks[at].place
    for mark in marks[at:]:
        if length == len(form.text):
            break
        char = mark.char.lower() if length < form.host else mark.char
        if char == form.text[length]:
            length, end = length + 1, mark.place + 1
        elif not (length and mark.may_go):
            break
    return length, end


def _printed_forms(address: str) -> Iterator[Form]:
    plain = unicodedata.normalize('NFKC', address)
    start = re.match(r'(?:\w+://)?[^/?#]*', plain)[0]
    plain, host = start.lower() + plain[len(start):], len(start.lower())
    scheme, www, name = re.match(r'((?:\w+://)?)((?:www\.)?)([^./:?#]*)', plain).groups()
    if not name:
        return
    if scheme:
        yield Form(plain, len(scheme + www + name), host)
    if www:
        yield Form(plain[len(scheme):], len(www + name), host - len(scheme))
    if len(name.replace('-', '')) >= LONG_NAME:
        yield Form(plain[len(scheme + www):], len(name), host - len(scheme + www))


def _stands_alone(text: str, begin: int, end: int, left: str) -> bool:
    """The address found in the print is no part of another one. left: what the print doesn't have of the address."""
    if re.search(PART_OF_ANOTHER, text[:begin]):
        return False                             # "my-example.org"
    if re.search(r'\w\.\Z', text[:begin]) and not re.match(r'\w+\s*:\s*/', text[begin:]):
        return False                             # "mail.example.org", but not a sentence's end right before "http://"
    goes_on = re.match(r'\S*', text[end:])[0]
    if any(c.isalnum() for c in goes_on):
        return False                             # "www.example.org/other", "examples"
    if re.match(rf'[{_HYPHENS}]{BREAK}\w', text[end:]) or text[end - 1] == '/' and re.match(rf'{BREAK}\w', text[end:]):
        return False                             # it may go on in the next line
    if left and text[end - 1] in './:' and text[end:].strip():
        return False                             # "www . example . other": the rest may be another host's
    return True


def _letters_of_words(text: str) -> int:
    words = re.findall(r"(?<!\S)[^\w\s]*([^\W\d_]+(?:['’\-][^\W\d_]*)*)[^\w\s]*(?!\S)", text)
    return sum(c.isalpha() for word in words for c in word)


def together(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """[{'alt', 'reason' (a sentence), 'count', 'pages' (each once, in order), 'no_page' (links on no known page)}], the most frequent first."""
    groups = {}
    for row in rows:
        groups.setdefault((row['alt'], row['why']), []).append(row.get('page'))
    out = []
    for (alt, why), pages in groups.items():
        known = sorted({page for page in pages if page is not None})
        out.append({'alt': alt, 'reason': REASONS.get(why, ''), 'count': len(pages), 'pages': known, 'no_page': pages.count(None)})
    return sorted(out, key=lambda group: (-group['count'], group['pages'][:1] or [0], group['alt']))


def kids_of(tag: Any) -> list:
    kids = tag.get('/K')
    return list(kids) if isinstance(kids, pikepdf.Array) else [] if kids is None else [kids]


def _is_tag(kid: Any) -> bool:
    return isinstance(kid, pikepdf.Dictionary) and '/S' in kid and str(kid.get('/Type')) not in ('/MCR', '/OBJR')


def speech(tag: Any, page: int | None, reader: Reader) -> str:
    """What a reader says for the tag, its parts with a space between them, or LINE where the print goes on at the start of the next line."""
    out, last = [], None                         # last: (page, character) that the part before ended with, when it was print
    for part in _parts(tag, page, reader, 0):
        if isinstance(part, str):
            out += [' ', part.replace(LINE, ' ')]      # the author's text: its line breaks say nothing about the page
            last = None
            continue
        on, chars = part
        if chars:
            goes_on = last is not None and last[0] == on
            out += [_between(last[1], chars[0]) or ' ' if goes_on else ' ', printed(chars)]
            last = on, chars[-1]
    return ''.join(out[1:])


def _parts(tag: Any, page: int | None, reader: Reader, depth: int) -> Iterator[str | tuple[int, list[dict[str, Any]]]]:
    """The spoken texts, and the page and characters of the runs, in the order they are read. A spoken text goes before an alt text, and both
    before the print. The alt text of the tag asked about is left out, not one inside it."""
    if '/ActualText' in tag:
        yield str(tag.ActualText)
        return
    if depth and '/Alt' in tag:
        yield str(tag.Alt)
        return
    if depth > DEEP:
        return
    page = reader.page_of(tag, page)
    for kid in kids_of(tag):
        if _is_tag(kid):
            yield from _parts(kid, page, reader, depth + 1)
            continue
        run = reader.run_of(kid, page)
        if run and run[0]:
            yield run[0], reader.chars_of(run)


def destinations(tag: Any, depth: int = 0) -> set[str]:
    found = set()
    for kid in kids_of(tag) if depth <= DEEP else []:
        if _is_tag(kid):
            found |= destinations(kid, depth + 1)
        elif isinstance(kid, pikepdf.Dictionary) and str(kid.get('/Type')) == '/OBJR':
            area = kid.get('/Obj')
            action = area.get('/A') if isinstance(area, pikepdf.Dictionary) else None
            is_web = isinstance(action, pikepdf.Dictionary) and str(action.get('/S')) == '/URI' and '/Dest' not in area
            found.add(str(action.get('/URI', '')).strip() if is_web else '')
    return found


def why_it_goes(link: Any, page: int | None, reader: Reader) -> str:
    """link: a tag that is a Link through the role map (the caller knows it), or was one when the run began."""
    if link.objgen == (0, 0) or '/Alt' not in link or not suspect(str(link.Alt)):
        return ''
    if '/ActualText' in link and not placeholder(str(link.Alt)):
        return ''
    return wrong(str(link.Alt), speech(link, page, reader), destinations(link))
