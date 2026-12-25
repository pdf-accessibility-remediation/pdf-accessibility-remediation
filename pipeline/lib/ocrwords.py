"""ocrwords.py: which OCR words in a scanned book look misread, for audit.py's word sheets (docs/ocr-words.md).

    ocrwords.words(chars, page_chars)   -> lists of characters, one list per word
    ocrwords.suspect(core)              -> True when the word should be read from the scan

Words are split where a reader hears a break: a space character, a gap between glyphs (gaptext.breaks, the rule the digest
uses; OCR layers such as Acrobat 8's draw each word apart with no space character), a new line, or untagged text.

A word is a suspect when OCR's look-alikes for letters it doesn't know show in it:
  - "ii" for ā, ū, ü or ñ (nibbāna → nibbiina), or ; : ¢ £ | between letters for ṇ, ḍ, ṃ (put;l¢arlka);
  - a quote mark for the ʻokina inside a word of Hawaiian shape (Hawai‘i, Moloka‘i; never don't or O'Brien).
One reading is applied to every occurrence of a form, so a form must stand for one printed word. A kahakō that OCR
dropped (Māui → Maui) leaves a normal-looking word, and in Hawaiian the same letters can be two words (na / nā, ʻaina /
ʻāina), so such words are not suspects: fixing them needs a reading per occurrence.
"""
import difflib, re, unicodedata
from lib import gaptext

SUSPECT = re.compile(r'(?<=[A-Za-z])ii|ii(?=[a-z])|[A-Za-z][;:¢£·|][A-Za-z¢£]|[¢£]')
OKINA = 'ʻ'                                  # U+02BB, the correct character
OKINA_LIKE = "‘’'`"                          # what OCR and typists put for it
HAW_LETTERS = set('aeiouāēīōūhklmnpw')       # the Hawaiian alphabet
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
        if c.get('_soft') and word: continue          # lib/langjoin (#161): a space between a letter and its word, kept in place, read through
        if c.get('mcid') is None or c['text'].isspace() or brk[i] or (word and abs(c['top'] - word[-1]['top']) > 3 and not c.get('_join')
                                                                       and not _column(word[-1], c)):   # _join: a drop cap's word (lib/langjoin)
            if word: yield word
            word = []
        if c.get('mcid') is not None and not c['text'].isspace(): word.append(c)
    if word: yield word

def hawaiian_shape(w):
    """Only Hawaiian letters (with an ʻokina or a look-alike between them), at least two letters, ending in a vowel:
    every Hawaiian word has this shape; few English words do (they end in a consonant or use b, d, r, s, t …)."""
    w = unicodedata.normalize('NFC', w.lower())
    letters = [ch for ch in w if ch not in OKINA_LIKE and ch != OKINA]
    return len(letters) >= 2 and all(ch in HAW_LETTERS for ch in letters) and letters[-1] in HAW_VOWELS

NOT_HAW_LETTERS = set('bcdfgjqrstvxyz')       # letters the Hawaiian alphabet lacks (review 08, H2)
def not_hawaiian_letters(w):
    """A word outside the English list that uses a letter Hawaiian lacks: te, ko te, fiefia, ngangi, whare (Māori,
    Tongan, Samoan, Marquesan …). Marks are folded first, so a kahakō the OCR read as ä still counts as a, never as a
    foreign letter. Hawaiian has none of these words; other Pacific languages that pass the shape test have many."""
    from lib import langcands
    w = re.sub(r"[’']s$", '', core(w))                   # ʻāina’s: an English possessive on a Hawaiian word
    def bad(part):
        c = ''.join(ch for ch in unicodedata.normalize('NFD', part.lower()) if not unicodedata.combining(ch))
        return len(c) >= 2 and any(ch in NOT_HAW_LETTERS for ch in c) and not langcands.in_english(part)
    return any(bad(p) for p in re.split(r'[-‐‑]', w))      # ʻāina-based: an English part is English, never a foreign letter

def okina_lookalike(w):
    """A quote mark standing for an ʻokina inside a word of Hawaiian shape (Hawai‘i, Lili‘uokalani)."""
    return hawaiian_shape(w) and any(ch in OKINA_LIKE for ch in w)

KAHAKO = re.compile('[āēīōūĀĒĪŌŪ]')
def hawaiian_marks(text):
    """Whether a word of text is spelled with an ʻokina (or a quote mark standing for one) or a kahakō. A word's `hawaiian` class doesn't say
    this: it is also given for the shape alone ("kine"), and to every word of a Hawaiian sentence."""
    return any(OKINA in w or KAHAKO.search(w) or okina_lookalike(w) for w in unicodedata.normalize('NFC', str(text or '')).split())

LETTER_MARKS = 'ʻʼʾʿ'                        # romanization's letters that look like an apostrophe: in a reading they are letters, never added marks
APOSTROPHES = LETTER_MARKS + OKINA_LIKE + '´′'      # what the OCR prints for one
def added_marks(ocr, reads):
    """True when an AI reading has more punctuation than the OCR word has marks for (#224): "viida" read as "vada.", "coop" as "co-op",
    "dont" as "don't". An AI reading may correct letters, never add punctuation (sponsor rule 1). One mark may stand for another (an
    apostrophe or dash of another kind, a real one for OCR junk such as ; or ¢), and ‘ before a vowel is an ʻokina, a letter. An OCR
    apostrophe that such a letter took the place of is used up: "Koke'e" read as "Kōkeʻe." adds its period."""
    mark = lambda ch: unicodedata.category(ch)[0] in 'PS'
    vowel = lambda ch: unicodedata.normalize('NFD', ch.lower())[:1] in tuple('aeiou')
    fold = lambda t: ["'" if ch in APOSTROPHES else (unicodedata.normalize('NFD', ch)[:1] or ch).lower() for ch in t]
    letter = [ch in LETTER_MARKS or ch == '‘' and vowel(reads[i + 1:i + 2]) for i, ch in enumerate(reads)]
    used = sum(letter[j + k] and ocr[i + k] in APOSTROPHES
               for i, j, n in difflib.SequenceMatcher(None, fold(ocr), fold(reads), autojunk=False).get_matching_blocks() for k in range(n))
    return sum(mark(ch) and not x for ch, x in zip(reads, letter)) > sum(mark(ch) or ch in LETTER_MARKS for ch in ocr) - used

TOO_DIFFERENT, ADDS_MARK, NOT_ONE_WORD = ('too different from the OCR text to be a misreading of it', 'adds a punctuation mark the OCR text does not have', 'not one word')
REFUSED = {TOO_DIFFERENT: 'it differs too much from the OCR text', ADDS_MARK: 'it adds a punctuation mark the OCR text does not have', NOT_ONE_WORD: 'it is not one word'}
LEFT_OUT = 'the OCR may be right, or the print may be unreadable'      # #227: the prompt leaves out both, so the answer doesn't say which
def refused(dropped, words):
    """The OCR words the AI gave a reading that lib/workorder_check.py refused (#227): {OCR word: why, in words}. dropped: validation.json's
    list, words: the digest's ocr_words. None when that can't be told: no list, or a saved reply whose readings were dropped together."""
    if dropped is None: return None
    mine = [x for x in dropped if x.get('where') == 'ocr_words']; text = {str(w.get('id')): w.get('text') for w in words or []}
    if any(not isinstance(x.get('item'), dict) for x in mine): return None
    return {text[str(x['item'].get('id'))]: REFUSED[x['why']] for x in mine if x.get('why') in REFUSED and str(x['item'].get('id')) in text}

URL = re.compile(r'@|://|www\.|\.(?:com|org|net|edu|gov)\b', re.I)

def suspect(w):
    if not w or re.fullmatch(r'[ivxlcdm]+', w.lower()): return False     # a roman numeral (ii, iii, xii)
    if URL.search(w): return False                                       # a web or email address (koreatimeshawaii.com)
    return bool(SUSPECT.search(w)) or okina_lookalike(w)

# ---- a saved reply reused (REPLY= / FROM= / the regression test): do its ids still name the words it was written for?
# The model answers by id, and an id is a place in the audit's list; decide.py fingerprints the list it sends.

def replay_verdict(saved_fp, now_fp, then_n=None, now_n=None):
    """saved_fp: the fingerprint of the list the reply was written for (None: not recorded); now_fp: today's list.
    then_n, now_n: the number of forms then and now (then_n None: not recorded).
    -> ('same list', None) | ('list changed', why) | ('no fingerprint', why). Only 'same list' lets the readings be used."""
    if saved_fp and saved_fp == now_fp: return 'same list', None
    if then_n is not None and then_n != now_n:
        return 'list changed', f'the word list changed since ({then_n} forms then, {now_n} now)'
    if saved_fp: return 'list changed', 'the word list changed since'
    return 'no fingerprint', 'the reply predates the OCR-word fingerprint, so its ids cannot be checked against the current word list'

def placed(x):
    """An apply log's ocr_words row (by_form) -> (places given the printed spelling, places the form has in text a reader meets).
    #224: review.md, its checks and the word's card all count from here. A record from before not_placed was kept says nothing is left."""
    done = (x.get('found') or 0) + (x.get('in_page_readings') or 0)
    return done, done + (x.get('not_placed') or 0)

def placed_words(x):
    """The same row in words, for the word's card on the review page."""
    done, n = placed(x); left = x.get('not_placed_pages') or []; hid = x.get('hidden') or 0
    s = f'Corrected in {done} of {n} places. Not corrected on: {", ".join(f"PDF {p}" for p in left)}.' if n > done else \
        f'Corrected in {done} place{"" if done == 1 else "s"}.' if done else '' if hid else 'Not found in the page text.'
    return ' '.join(filter(None, [s, f'{hid} place{" is" if hid == 1 else "s are"} in text hidden from screen readers.' if hid else '']))

def carried(run):
    """What a saved reply takes with it into a later reuse (FROM=, regression.py --seed): the fingerprint, size and
    list (id → form) of the OCR-word list the reply was written for. A run that made the call passes on its own list;
    a run that reused a reply passes on what it was given, never the list it was replayed against."""
    ow = run.get('ocr_words') or {}
    if run.get('response_from'): fp, n, lst = ow.get('reply_fingerprint'), ow.get('reply_read'), ow.get('reply_list')
    else: fp, n, lst = ow.get('fingerprint'), ow.get('sent') or None, ow.get('list')
    return {k: v for k, v in (('ocr_words_fingerprint', fp), ('ocr_words_sent', n), ('ocr_words_list', lst)) if v is not None}
