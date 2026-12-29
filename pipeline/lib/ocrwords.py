"""ocrwords.py: which OCR words in a scanned book look misread, for audit.py's word sheets (docs/ocr-words.md).

    ocrwords.words(chars, page_chars)   -> lists of characters, one list per word
    ocrwords.suspect(core)              -> True when the word should be read from the scan

Words are split where a reader hears a break: a space character, a gap between glyphs (gaptext.breaks, the rule the digest
uses; OCR layers such as Acrobat 8's draw each word apart with no space character), a new line, or untagged text.

A word is a suspect when OCR's look-alikes for letters it doesn't know show in it:
  - "ii" for ā, ū, ü or ñ (nibbāna → nibbiina), or ; : ¢ £ | between letters for ṇ, ḍ, ṃ (put;l¢arlka);
  - a quote mark for the ʻokina inside a word of Hawaiian shape (Hawai‘i, Moloka‘i; never don't or O'Brien).
A word whose only such mark stands in front of it ('Ohana) is no suspect by its letters: opening_okina() finds it, and audit.py lists it after them.
One reading is applied to every occurrence of a form, so a form must stand for one printed word. A kahakō that OCR
dropped (Māui → Maui) leaves a normal-looking word, and in Hawaiian the same letters can be two words (na / nā, ʻaina /
ʻāina), so such words are not suspects: fixing them needs a reading per occurrence.
"""

import collections
import difflib
import hashlib
import json
import re
import unicodedata
from collections.abc import Callable, Collection
from typing import Any

from lib import gaptext, okinaplaces

SUSPECT = re.compile(r'(?<=[A-Za-z])ii|ii(?=[a-z])|[A-Za-z][;:¢£·|][A-Za-z¢£]|[¢£]')
OKINA = 'ʻ'  # U+02BB, the correct character
OKINA_LIKE = "‘’'`"  # what OCR and typists put for it
HAW_LETTERS = set('aeiouāēīōūhklmnpw')  # the Hawaiian alphabet
HAW_VOWELS = set('aeiouāēīōū')


def core(t):
    """The word without the punctuation around it (the executor splits words the same way)."""
    return re.sub(r'^\W+|\W+$', '', t)


def _column(p, c):
    """#74: p and c are one after the other in a column of vertical text (tategaki), where each glyph's top is below the last
    one's: the top test below is for horizontal lines only (a new column is a new line, which gaptext.breaks marks)."""
    return gaptext._vertical(p, c) and gaptext._same_line(p, c)


def words(chars, page_chars=None):
    """chars: a page's characters in content order. Yields one list of characters per word, in tagged content only."""
    cs, brk = gaptext.breaks(chars, page_chars)
    word = []
    for i, c in enumerate(cs):
        if c.get('_soft') and word:
            continue  # lib/langjoin (#161): a space between a letter and its word, kept in place, read through
        if (
            c.get('mcid') is None
            or c['text'].isspace()
            or brk[i]
            or (word and abs(c['top'] - word[-1]['top']) > 3 and not c.get('_join') and not _column(word[-1], c))
        ):  # _join: a drop cap's word (lib/langjoin)
            if word:
                yield word
            word = []
        if c.get('mcid') is not None and not c['text'].isspace():
            word.append(c)
    if word:
        yield word


def hawaiian_shape(w):
    """Only Hawaiian letters (with an ʻokina or a look-alike between them), at least two letters, ending in a vowel:
    every Hawaiian word has this shape; few English words do (they end in a consonant or use b, d, r, s, t …)."""
    w = unicodedata.normalize('NFC', w.lower())
    letters = [ch for ch in w if ch not in OKINA_LIKE and ch != OKINA]
    return len(letters) >= 2 and all(ch in HAW_LETTERS for ch in letters) and letters[-1] in HAW_VOWELS


NOT_HAW_LETTERS = set('bcdfgjqrstvxyz')  # letters the Hawaiian alphabet lacks (review 08, H2)


def not_hawaiian_letters(w):
    """A word outside the English list that uses a letter Hawaiian lacks: te, ko te, fiefia, ngangi, whare (Māori,
    Tongan, Samoan, Marquesan …). Marks are folded first, so a kahakō the OCR read as ä still counts as a, never as a
    foreign letter. Hawaiian has none of these words; other Pacific languages that pass the shape test have many."""
    from lib import langcands

    w = re.sub(r"[’']s$", '', core(w))  # ʻāina’s: an English possessive on a Hawaiian word

    def bad(part):
        c = ''.join(ch for ch in unicodedata.normalize('NFD', part.lower()) if not unicodedata.combining(ch))
        return len(c) >= 2 and any(ch in NOT_HAW_LETTERS for ch in c) and not langcands.in_english(part)

    return any(bad(p) for p in re.split(r'[-‐‑]', w))  # ʻāina-based: an English part is English, never a foreign letter


def okina_lookalike(w):
    """A quote mark standing for an ʻokina inside a word of Hawaiian shape (Hawai‘i, Lili‘uokalani)."""
    return hawaiian_shape(w) and any(ch in OKINA_LIKE for ch in w)


KAHAKO = re.compile('[āēīōūĀĒĪŌŪ]')
POSSESSIVE = re.compile(r"['’‘ʻ`]s$", re.I)


MARK_BEFORE = (
    'mark_before'  # the digest's: in the OCR text, a mark like an ʻokina stands in front of the form's first letter
)
QUOTE_LEFT_OUT = 'the quotation mark in front of the word is left out: the OCR text has no mark there, so it is no letter of the word'


def mark_before(word: str) -> bool:
    """Whether a word of the OCR text, with its punctuation, has a mark like an ʻokina right before the first letter: "‘ama'ama" does, "ama'ama" doesn't."""
    at = word.find(core(word)) if core(word) else 0
    return at > 0 and word[at - 1] in OKINA_LIKE + OKINA


def opens_with_a_quote(reading: str) -> bool:
    """Whether a reading of Hawaiian shape begins with a mark that may be an ʻokina or an opening quotation mark."""
    first = re.split('[-‐‑]', POSSESSIVE.sub('', unicodedata.normalize('NFC', reading)))[0]
    return hawaiian_shape(first) and first[0] in OKINA_LIKE and first[1].lower() in HAW_VOWELS


CLOSING_QUOTE = re.compile(
    r"(?<=\S)['’]\W*\d*\W*$"
)  # a mark that ends a word: "aloha'", "aloha,'", "aloha'.26" (a note number)
QUOTE_NEAR = 5  # words after an opening mark in which a closing one makes the two a pair of quotation marks


def has_closing_quote_ahead(word: str, following: list[str]) -> bool:
    """Whether a closing single quotation mark ends the word, or one of the next QUOTE_NEAR words of its line: then the mark in front of the word may
    open a quotation ("'Alana Kealoha'"). A possessive or a contraction (Keola's, don't) has its mark inside the word, so it closes nothing."""
    return any(CLOSING_QUOTE.search(text) for text in [word, *following[:QUOTE_NEAR]])


def following_on_line(page_words: list[list[dict[str, Any]]], n: int) -> list[str]:
    """The words after the word at n that stand on its line, QUOTE_NEAR at most: what has_closing_quote_ahead() looks at."""
    out: list[str] = []
    last = page_words[n][-1]
    for word in page_words[n + 1 : n + 1 + QUOTE_NEAR]:
        if not gaptext._same_line(last, word[0]):
            break
        out.append(''.join(c['text'] for c in word))
        last = word[-1]
    return out


def opening_okina(word_text: str) -> bool:
    """Whether the mark in front of a word may be the ʻokina that the word begins with: "'Ohana", which suspect() can't tell, since core() leaves
    the mark out. The word has Hawaiian shape and begins with a vowel after the mark. Its first part is no English word ("'one", "'One-sided"), and
    no closing quotation mark ends it ("'aloha'")."""
    from lib import langcands

    letters = core(word_text)
    at = word_text.find(letters) if letters else 0
    if at < 1 or word_text[at - 1] not in OKINA_LIKE or not opens_with_a_quote(word_text[at - 1] + letters):
        return False
    first = re.split('[-‐‑]', POSSESSIVE.sub('', letters))[0]
    if re.fullmatch('i+', first.lower()):  # a roman numeral in quotation marks
        return False
    return not langcands.in_english(first) and not has_closing_quote_ahead(word_text, [])


def at_its_mark(text: str, start: int, end: int, reading: str, quotation: bool = False) -> tuple[int, str]:
    """(where to write, what to write) for a reading of the word whose letters stand from start to end in the OCR text. An ʻokina that begins the
    reading takes the place of the mark standing there, and is never added where the OCR text has none: the rest of the reading is written without
    it. quotation: the mark standing there opens a quotation, so it is no ʻokina."""
    if reading[:1] not in tuple(OKINA_LIKE + OKINA) or text[start] in LETTER_MARKS:
        return start, reading
    if start and text[start - 1] in OKINA_LIKE and not quotation:
        return start - 1, reading
    return start, reading.lstrip(OKINA_LIKE + OKINA) or text[start:end]


def between_numbers(word: str, lengths: list[int]) -> list[tuple[int, int]]:
    """(start, end) of the parts of a word between the raised tone or note numbers drawn on their own beside them ("3", "k'e", "4"; the compound "hsi", "1",
    "-k'e", "4"): each is compared with the forms by itself. A number inside the word parts it only before a hyphen, and digits in a letter's own piece never
    do: the OCR makes them of letters. lengths: how many letters each piece of the word has, in order."""
    if len(lengths) < 2 or sum(lengths) != len(word):
        return [(0, len(word))]
    out, at, part = [], 0, None
    for length in lengths:
        begin, at = at, at + length
        piece = word[begin:at]
        if any(ch.isalpha() for ch in piece):
            part = (part[0] if part else begin, at)
        elif part and any(ch.isdigit() for ch in piece) and word[at : at + 1] in ('-', '‐'):
            out.append(part)
            part = None
    return out + [part] if part else out or [(0, len(word))]


def quoted_words(texts: list[str], chars: list[list[dict[str, Any]]]) -> set[int]:
    """The numbers of a page's words that begin with a quotation mark: a closing one ends the word, or one of the next QUOTE_NEAR on its line.
    texts: the words with their punctuation. chars: the characters of each, by which their lines are told; a word may come without any."""
    out = set()
    for n, text in enumerate(texts):
        if not mark_before(text):
            continue
        last, following = chars[n], []
        for after, its_chars in zip(texts[n + 1 : n + 1 + QUOTE_NEAR], chars[n + 1 : n + 1 + QUOTE_NEAR]):
            if last and its_chars and not gaptext._same_line(last[-1], its_chars[0]):
                break
            following.append(after)
            last = its_chars or last
        if has_closing_quote_ahead(text, following):
            out.add(n)
    return out


def opens_quotation(form: str, n: int, quoted: Collection[int]) -> bool:
    """Whether the mark in front of the word at n keeps its place although the form's reading begins with an ʻokina. That holds only for a form
    known by that mark alone: one that looks misread by its letters is written as op_ocr_words always wrote it. quoted: quoted_words()."""
    return n in quoted and not suspect(form)


def speak_words(words: list[dict[str, Any]], spoken: dict[str, Any], punctuation: float) -> None:
    """Gives each word of a page ('text', 'all': with its punctuation, 'chars') the reading that op_ocr_words writes there, as word['spoken'].
    spoken: {'forms': {form: reading}, 'places': the places of this page with a reading of their own}. An ʻokina that is not written, because
    the OCR text has no mark for it, is no part of what is spoken."""
    forms, chars = spoken.get('forms') or {}, [word['chars'] for word in words]
    quoted = quoted_words([word['all'] for word in words], chars) if forms else set()
    readings = {
        n: (forms[word['text']], opens_quotation(word['text'], n, quoted))
        for n, word in enumerate(words)
        if word['text'] in forms
    }
    for n, place in single_readings(chars, spoken.get('places') or [], punctuation).items():
        readings[n] = (place['reads'], False)
    for n, (reading, quotation) in readings.items():
        form, over = words[n]['text'], False
        shown = unicodedata.normalize('NFC', words[n]['all'])
        start = shown.find(form) if form else -1
        if start >= 0:
            begin, reading = at_its_mark(shown, start, start + len(form), reading, quotation)
            over = begin < start
        speak(words[n], reading, over)


def speak(word: dict[str, Any], reading: str, over: bool | None = None) -> None:
    """Gives a word its word['spoken']. over: whether the reading's ʻokina stands in the place of the mark in front of the word, as at_its_mark() says
    ('over_mark'). None: a reading that is written with its ʻokina in any case (op_page_readings), which takes the mark when there is one."""
    if over is None:
        at = word['all'].find(word['text'])
        over = reading.startswith(OKINA) and at > 0 and word['all'][at - 1] in OKINA_LIKE
    word['spoken'], word['over_mark'] = unicodedata.normalize('NFC', reading), over


def as_spoken(word: dict[str, Any]) -> str:
    """The word with its punctuation as a screen reader gets it: what speak() gave it, in the place of its letters and of the mark that it stands over."""
    at = word['all'].find(word['text']) if word['text'] else -1
    if at < 0:
        return word['all']
    begin = at - 1 if at and word.get('over_mark') else at
    return word['all'][:begin] + word['spoken'] + word['all'][at + len(word['text']) :]


def one_okina(reading: str, marked: bool = False) -> str:
    """An AI reading with every ʻokina written as ʻ (U+02BB), whatever mark stands for it: "Hawai'i" and "Hawai‘i" become "Hawaiʻi".

    Only a mark between two vowels, or in front of the vowel that begins the word, in a word of Hawaiian shape. So an apostrophe stays one:
    "Hawaiʻi's", "don't", "ma'am", "Jun'ichi", "l'anno". At the start of a reading the mark may be an opening quote ("‘one"), so it counts only
    when the OCR text has a mark there too (marked: mark_before()), and the word must hold a kahakō or another ʻokina, or be no English word."""
    from lib import langcands

    end = POSSESSIVE.search(reading)
    stem = reading[: end.start()] if end else reading
    parts = re.split(r'([-‐‑])', stem)
    return (
        ''.join(_okina_in(part, langcands.in_english, marked or n > 0) for n, part in enumerate(parts))
        + reading[len(stem) :]
    )


def _okina_in(word: str, in_english: Callable[[str], bool], first: bool) -> str:
    """first: a mark in front of the word can be its first letter."""
    if not okina_lookalike(word):
        return word
    letters = list(word)
    vowel = [ch.lower() in HAW_VOWELS for ch in unicodedata.normalize('NFC', word)]
    if len(vowel) != len(letters):  # not NFC: the places don't line up, so nothing is changed
        return word
    for i in range(1, len(letters) - 1):
        if letters[i] in OKINA_LIKE and vowel[i - 1] and vowel[i + 1]:
            letters[i] = OKINA
    if first and letters[0] in OKINA_LIKE and vowel[1]:
        rest = ''.join(letters[1:])
        if OKINA in rest or KAHAKO.search(rest) or not in_english(rest):
            letters[0] = OKINA
    return ''.join(letters)


# ---- one place of a form (#227, row 47): a book can print "Hawaii's" on one page and "Hawaiʻi's" on another, and the OCR reads both alike
PLACES_MOST = 60  # crops of single places in a book: a form past them keeps its OCR text, for a person (TOO_MANY)
PLACE = (
    'id',
    'of',
    'text',
    'page',
    'nth',
    'at',
)  # what a place is: an answer about it holds only while all of these are the same
# why a place has no reading (`unread` in a work order): it keeps its OCR text, also where its form gets a reading
PLACE_LEFT_OUT = 'the AI gave no reading for this place'
PLACE_REFUSED = "the AI's reading of this place did not fit the OCR text"
PLACE_UNSENT = 'the AI was not sent the picture of this place as it is now'


def may_vary(form: str) -> bool:
    """A form that the print may spell in two ways, so each of its places is read from its own crop."""
    return 'awaii' in form.lower()


def occurrences(page_words: list[list[dict[str, Any]]]) -> list[tuple[str, int]]:
    """For each of a page's words (words()): its form (core()) and which one of that form on the page it is, from 1. audit.py names a place
    with it and apply.py finds the place again, so both count here."""
    seen: collections.Counter[str] = collections.Counter()
    out = []
    for word in page_words:
        form = core(''.join(c['text'] for c in word))
        seen[form] += 1
        out.append((form, seen[form]))
    return out


def corner(word: list[dict[str, Any]]) -> list[float]:
    """Where a word stands on its page: its left edge and its top, in points."""
    return [round(min(c['x0'] for c in word), 1), round(min(c['top'] for c in word), 1)]


SAME_SPOT = 0.5  # points: the same word read from the same file stands at the same spot


def single_readings(
    page_words: list[list[dict[str, Any]]], places: list[dict[str, Any]], punctuation: float = 0.0
) -> dict[int, dict[str, Any]]:
    """{number of the word in page_words: its place}, for the places of one page that have a reading of their own. A place is found by its form and
    the spot it stands at. Its count on the page only decides between two words printed at one spot, so another order of the words changes
    nothing. punctuation: how far to the right the words may begin, when they come without the punctuation before them."""
    if not places:
        return {}
    named = list(enumerate(zip(occurrences(page_words), page_words)))
    out = {}
    for place in places:
        x, top = place['at']
        here = [
            (n, nth)
            for n, ((form, nth), word) in named
            if form == place['text']
            and -SAME_SPOT <= corner(word)[0] - x <= SAME_SPOT + punctuation
            and abs(corner(word)[1] - top) <= SAME_SPOT
        ]
        found = [n for n, nth in here if nth == place['nth']] if len(here) > 1 else [n for n, _nth in here]
        if len(found) == 1 and found[0] not in out:
            out[found[0]] = place
    return out


def forms_by_place(ranked: list[tuple[str, int]], most: int = PLACES_MOST) -> tuple[list[str], list[str]]:
    """ranked: (form, how often) -> (the forms read place by place, those with too many places for that). A form that stands once has only its one
    reading. The rarest come first, whole, so that as many forms as possible fit."""
    varied = [(form, n) for form, n in ranked if n > 1 and may_vary(form)]
    taken, room = set(), most
    for form, n in sorted(varied, key=lambda row: row[1]):
        if n <= room:
            taken.add(form)
            room -= n
    return [form for form, _n in varied if form in taken], [form for form, _n in varied if form not in taken]


def word_now(then: str, now: str, start: int) -> re.Match[str] | None:
    """The word of `now` that stands where the word with the letter at `start` stood in `then`: the same text before and after the reading of a whole
    page was written into it. None when the two have different numbers of words, so that nothing tells which is which."""
    before, after = (list(re.finditer(r'\S+', text)) for text in (then, now))
    if len(before) != len(after):
        return None
    return next((new for old, new in zip(before, after) if old.start() <= start < old.end()), None)


def beside_page_reading(place: dict[str, Any], now: list[re.Match[str] | None], writable: bool) -> str:
    """What becomes of a place with a reading of its own on a page that was read whole. now: its word there, one match for each operator that draws it.
    writable: one operator holds it, and it can be changed. The page's reading stands ('in_page_reading') when it says the same, the place's own is
    written ('placed') where the page's left the OCR text, and where the two differ, or can't be compared, a person decides ('page_differs')."""
    if not now or any(m is None for m in now):
        return 'page_differs'
    word = core(''.join(m.group(0) for m in now))
    if word == core(place['reads']):
        return 'in_page_reading'
    return 'placed' if word == place['text'] and writable else 'page_differs'


def places_print(places: list[dict[str, Any]]) -> str:
    """The fingerprint of the places a request asked about. An answer names a place by its id, so a replay uses it only while every id still stands
    for the same word at the same spot: its form, its page, which one on the page it is, and where it is printed."""
    rows = [json.dumps([p[k] for k in PLACE], ensure_ascii=False) for p in places]
    return hashlib.sha256('\n'.join(rows).encode()).hexdigest()[:16]


def as_its_form(place: dict[str, Any], form_reads: dict[int, str]) -> bool:
    """Whether a place was read as its form was. The review page shows no card for it: the card of the form stands for both."""
    return not place.get('unread') and place.get('of') in form_reads and place.get('reads') == form_reads[place['of']]


def follow_forms(ai_wo: dict[str, Any], wo: dict[str, Any]) -> None:
    """After a person's decisions: a place that the AI read as its form follows what the person chose for the form, in wo."""
    if not ai_wo.get('ocr_places'):
        return
    before, now = ({x['id']: x['reads'] for x in order.get('ocr_words') or []} for order in (ai_wo, wo))
    follow = {x['id'] for x in ai_wo['ocr_places'] if as_its_form(x, before)}
    if follow and before != now:
        wo['ocr_places'] = [
            {**x, 'reads': now[x['of']]} if x['id'] in follow else x
            for x in wo.get('ocr_places') or []
            if x['id'] not in follow or x['of'] in now
        ]


def without_places(
    readings: dict[str, str] | list[Any], forms: dict[str, str]
) -> tuple[dict[str, str] | list[Any], int]:
    """(the readings of an answer without those of single places, how many those were). forms: {id: form} of the forms that the answer was asked about."""
    if isinstance(readings, dict):
        rest = {i: reads for i, reads in readings.items() if str(i) in forms}
    else:
        rest = [it for it in readings if not isinstance(it, dict) or str(it.get('id')) in forms]
    return rest, len(readings) - len(rest)


def hawaiian_marks(text):
    """Whether a word of text is spelled with an ʻokina (or a quote mark standing for one) or a kahakō. A word's `hawaiian` class doesn't say
    this: it is also given for the shape alone ("kine"), and to every word of a Hawaiian sentence."""
    return any(
        OKINA in w or KAHAKO.search(w) or okina_lookalike(w)
        for w in unicodedata.normalize('NFC', str(text or '')).split()
    )


LETTER_MARKS = (
    'ʻʼʾʿ'  # romanization's letters that look like an apostrophe: in a reading they are letters, never added marks
)
APOSTROPHES = LETTER_MARKS + OKINA_LIKE + '´′'  # what the OCR prints for one


def added_marks(ocr, reads):
    """True when an AI reading has more punctuation than the OCR word has marks for (#224): "viida" read as "vada.", "coop" as "co-op",
    "dont" as "don't". An AI reading may correct letters, never add punctuation (sponsor rule 1). One mark may stand for another (an
    apostrophe or dash of another kind, a real one for OCR junk such as ; or ¢), and ‘ before a vowel is an ʻokina, a letter. An OCR
    apostrophe that such a letter took the place of is used up: "Koke'e" read as "Kōkeʻe." adds its period."""
    mark = lambda ch: unicodedata.category(ch)[0] in 'PS'
    vowel = lambda ch: unicodedata.normalize('NFD', ch.lower())[:1] in tuple('aeiou')
    fold = lambda t: ["'" if ch in APOSTROPHES else (unicodedata.normalize('NFD', ch)[:1] or ch).lower() for ch in t]
    letter = [ch in LETTER_MARKS or ch == '‘' and vowel(reads[i + 1 : i + 2]) for i, ch in enumerate(reads)]
    used = sum(
        letter[j + k] and ocr[i + k] in APOSTROPHES
        for i, j, n in difflib.SequenceMatcher(None, fold(ocr), fold(reads), autojunk=False).get_matching_blocks()
        for k in range(n)
    )
    return (
        sum(mark(ch) and not x for ch, x in zip(reads, letter))
        > sum(mark(ch) or ch in LETTER_MARKS for ch in ocr) - used
    )


TOO_DIFFERENT, ADDS_MARK, NOT_ONE_WORD = (
    'too different from the OCR text to be a misreading of it',
    'adds a punctuation mark the OCR text does not have',
    'not one word',
)
TOO_MANY = (
    'one reading for a word that the print may spell in two ways, and that has too many places to read one by one'
)
REFUSED = {
    TOO_DIFFERENT: 'it differs too much from the OCR text',
    ADDS_MARK: 'it adds a punctuation mark the OCR text does not have',
    NOT_ONE_WORD: 'it is not one word',
    TOO_MANY: 'the print may spell the word in two ways, and it has too many places to read one by one',
}


def reaches_too_many(form: str, digest: dict[str, Any]) -> bool:
    """Whether a reading of this form would be written at places that nobody has read: those of a form with more places than PLACES_MOST lets the AI
    read, and "Hawaii" is read in "Hawaii's" too (apply.py op_ocr_words)."""
    return may_vary(form) and any(form in x['text'] for x in digest.get('ocr_forms_one_reading') or [])


def too_many_deferral(dropped: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The entry for a person about the forms whose one reading was not used. dropped: the check's list."""
    rows = [x for x in dropped if x.get('where') == 'ocr_words' and x.get('why') == TOO_MANY]
    if not rows:
        return None
    words_ = ', '.join(f'"{x["text"]}", first read as "{x["item"].get("reads")}"' for x in rows)
    return {
        'what': f'OCR words left with their OCR spelling, because they have too many places to read one by one: {len(rows)}',
        'why': f'the print may spell them with an ʻokina in one place and without in another, and the AI saw only the first place. A person compares the places with the scan: {words_}',
        'topic': 'OCR and Text',
        'pages': sorted({p for x in rows for p in x.get('pages') or []}),
    }


LEFT_OUT = 'the OCR may be right, or the print may be unreadable'  # #227: the prompt leaves out both, so the answer doesn't say which


def refused(dropped, words):
    """The OCR words the AI gave a reading that lib/workorder_check.py refused (#227): {OCR word: why, in words}. dropped: validation.json's
    list, words: the digest's ocr_words. None when that can't be told: no list, or a saved reply whose readings were dropped together."""
    if dropped is None:
        return None
    mine = [x for x in dropped if x.get('where') == 'ocr_words']
    text = {str(w.get('id')): w.get('text') for w in words or []}
    if any(not isinstance(x.get('item'), dict) for x in mine):
        return None
    return {
        text[str(x['item'].get('id'))]: REFUSED[x['why']]
        for x in mine
        if x.get('why') in REFUSED and str(x['item'].get('id')) in text
    }


URL = re.compile(r'@|://|www\.|\.(?:com|org|net|edu|gov)\b', re.I)


def suspect(w):
    if not w or re.fullmatch(r'[ivxlcdm]+', w.lower()):
        return False  # a roman numeral (ii, iii, xii)
    if URL.search(w):
        return False  # a web or email address (koreatimeshawaii.com)
    return bool(SUSPECT.search(w)) or okina_lookalike(w)


# ---- a saved reply reused (REPLY= / FROM= / the regression test): do its ids still name the words it was written for?
# The model answers by id, and an id is a place in the audit's list; decide.py fingerprints the list it sends.


def replay_verdict(
    saved_fp: str | None,
    now_fp: str | None,
    then_n: int | None = None,
    now_n: int | None = None,
    first_n: Callable[[int], str] | None = None,
) -> tuple[str, str | None]:
    """saved_fp: the fingerprint of the list the reply was written for (None: not recorded); now_fp: today's list.
    then_n, now_n: the number of forms then and now (then_n None: not recorded). first_n(n): the fingerprint of the first n of today's.
    -> ('same list', None) | ('list changed', why) | ('no fingerprint', why). Only 'same list' lets the readings be used: today's list, or one
    that today's begins with. What was added after it moved no id, so every reading still names the word it was written for."""
    if saved_fp and saved_fp == now_fp:
        return 'same list', None
    if (
        saved_fp
        and first_n
        and isinstance(then_n, int)
        and isinstance(now_n, int)
        and 0 < then_n < now_n
        and first_n(then_n) == saved_fp
    ):
        return 'same list', None
    if then_n is not None and then_n != now_n:
        return 'list changed', f'the word list changed since ({then_n} forms then, {now_n} now)'
    if saved_fp:
        return 'list changed', 'the word list changed since'
    return (
        'no fingerprint',
        'the reply predates the OCR-word fingerprint, so its ids cannot be checked against the current word list',
    )


placed = (
    okinaplaces.counts
)  # (places with the whole reading, places the form has in text a reader meets) of a row of by_form


def left_words(log_words: dict[str, Any], pages_text: Callable[[list[int]], str]) -> str:
    """The end of the report's row about OCR words: the places without the reading, and those where its first ʻokina was left out. Each part is listed as
    an item of its own too, which lib/glance.py knows by these words. log_words: the apply log's ocr_words. pages_text(pages) -> "PDF 3, PDF 5"."""
    rows = [row for row in log_words.get('by_form') or [] if row.get('not_placed')]
    count = sum(row['not_placed'] for row in rows)
    pages = [page for row in rows for page in row.get('not_placed_pages') or []]
    said = f' · not corrected in {count} more place{"" if count == 1 else "s"}: {pages_text(pages)}' if count else ''
    return said + okinaplaces.row_end(log_words, pages_text)


MET = (
    'in_page_readings',
    'hidden',
    'not_placed',
    'single_places',
    'unread_places',
    'no_mark',
)  # by_form: counts of places the step met without giving them the form's reading
# what the last result did with one place of a form (apply.py's log, by_place)
PLACE_SAYS = {
    'placed': 'Corrected in this place.',
    'kept': 'Left as the OCR read it.',
    'person': 'A person corrected this page.',
    'no_reading': 'Left as the OCR read it: the AI gave no usable reading of this place.',
    'hidden': 'In text hidden from screen readers.',
    'in_page_reading': 'Read with its whole page.',
    'page_differs': 'Not used: the AI also read this whole page, and that reading stands here.',
    'not_placed': "Not corrected: the text here can't be followed.",
    'not_found': 'Not found in the page text.',
}


def placed_words(x: dict[str, Any], log_words: dict[str, Any] | None = None) -> str:
    """The same row in words, for the word's card on the review page. log_words: the log's ocr_words that it is from."""
    done, n = placed(x, log_words)
    left = x.get('not_placed_pages') or []
    hid = x.get('hidden') or 0
    s = (
        f'Corrected in {done} of {n} places. Not corrected on: {", ".join(f"PDF {p}" for p in left)}.'
        if x.get('not_placed')
        else f'Corrected in {done} place{"" if done == 1 else "s"}.'
        if done
        else ''
        if any(x.get(k) for k in MET)
        else 'Not found in the page text.'
    )
    for count, says in (
        (okinaplaces.one_by_one(x, log_words), 'read one by one'),
        (x.get('unread_places'), 'left as the OCR read it, without a reading of its own'),
    ):
        if count:
            s = f'{s} {count} place{" was" if count == 1 else "s were"} {says if count == 1 else says.replace("its own", "their own")}.'.strip()
    return ' '.join(
        filter(
            None,
            [
                s,
                f'{hid} place{" is" if hid == 1 else "s are"} in text hidden from screen readers.' if hid else '',
                *okinaplaces.card(x, log_words),
            ],
        )
    )


def carried(run):
    """What a saved reply takes with it into a later reuse (FROM=, regression.py --seed): the fingerprint, size and
    list (id → form) of the OCR-word list the reply was written for. A run that made the call passes on its own list;
    a run that reused a reply passes on what it was given, never the list it was replayed against."""
    ow = run.get('ocr_words') or {}
    if run.get('response_from'):
        fp, n, lst, places = (
            ow.get('reply_fingerprint'),
            ow.get('reply_read'),
            ow.get('reply_list'),
            ow.get('reply_places'),
        )
    else:
        fp, n, lst, places = (
            ow.get('fingerprint'),
            ow.get('sent') or None,
            ow.get('list'),
            (ow.get('places') or {}).get('fingerprint'),
        )
    return {
        k: v
        for k, v in (
            ('ocr_words_fingerprint', fp),
            ('ocr_words_sent', n),
            ('ocr_words_list', lst),
            ('ocr_places_fingerprint', places),
        )
        if v is not None
    }
