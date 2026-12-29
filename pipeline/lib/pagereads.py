"""pagereads.py: whole-page AI readings of scanned Hawaiian pages (issue #49, docs/ocr-words.md).

    pagereads.hawaiian_share(words)        -> share of a page's longer words that have Hawaiian shape, or None (too few)
    pagereads.align(ocr_words, ai_words)   -> {ocr index: reading} for the words to respell, and counts
    pagereads.okina_slip(text)             -> (text, n): a reading that wrote every ʻokina as a quote mark, corrected
    pagereads.page_choice(words)           -> is a page read whole, or for its passages of running Hawaiian (#227)
    pagereads.unread_hawaiian(text)        -> a page that prints Hawaiian beside its English and isn't read: listed for a person (#227)
    pagereads.word_changes(ocr_words, it)  -> (changes, counts, slip) for one reading of the work order: everything that applies a
                                              Hawaiian reading calls this, so a page read for a passage is limited everywhere

The audit picks pages where most words look Hawaiian (Tesseract has no Hawaiian model, so the OCR lost the ʻokina and
kahakō). read_pages.py sends each page image to the model, which transcribes it exactly as printed. The executor then
gives each OCR word the reading at its own place (ActualText). Unlike ocr_words, a reading is per occurrence, not per
form: in Hawaiian the same letters can be two words (na / nā, ʻaina / ʻāina), so only the page context tells them apart.
"""

import difflib, re, unicodedata
from lib import ocrwords
from lib.workorder_check import distance, skeleton, JUNK

SHARE_MIN = 0.5  # a page is read when at least half its longer words have Hawaiian shape (Makalei: 86 of 90 pages)
WORDS_MIN = 20  # longer words a page needs before its share counts
LONG = 4  # letters a word needs to count: short English words (he, me, no) have Hawaiian shape too
PROMPT_NAME = 'page_reading_v1.md'
CJK_PROMPT_NAME = 'page_reading_cjk_v1.md'  # CJK pages (#119)
OKINA_LIKE = ocrwords.OKINA_LIKE + ocrwords.OKINA


def hawaiian_share(words):
    """words: a page's word texts. The share of its longer words (LONG+ letters) with Hawaiian shape; None when it has
    fewer than WORDS_MIN of them (a figure page, a short page)."""
    long_ = [w for w in (ocrwords.core(x) for x in words) if len(re.sub(f'[{OKINA_LIKE}]', '', w)) >= LONG]
    if len(long_) < WORDS_MIN:
        return None
    return sum(ocrwords.hawaiian_shape(w) for w in long_) / len(long_)


FOREIGN_MAX = 0.10  # a page is not Hawaiian when 10% of its words (2+ letters) use a letter Hawaiian lacks and are not


# English (review 08, H2). Real Hawaiian OCR (kalo-1911, 15 pages): 0.4–3.9%, OCR misreadings such as
# rnaikai; other Pacific languages (synthetic sentences): 22–70%.
def foreign_share(words):
    """The share of a page's words of 2+ letters that ocrwords.not_hawaiian_letters rules out; None with none."""
    ws = [w for w in (ocrwords.core(x) for x in words) if len(w) >= 2 and any(ch.isalpha() for ch in w)]
    return sum(ocrwords.not_hawaiian_letters(w) for w in ws) / len(ws) if ws else None


def hawaiian_page(words):
    """(share, foreign): the page's Hawaiian share (hawaiian_share) and its foreign share; a page is read as Hawaiian when
    share >= SHARE_MIN and foreign < FOREIGN_MAX."""
    return hawaiian_share(words), foreign_share(words)


# ---- #227: a passage of running Hawaiian on a page of another language. The share rule above never reaches a ten-line chant on an
#      English page. Running Hawaiian is full of short particles (ka, ke, o, i, me, ua); lists of names, places and species aren't.
PARTICLES = frozenset(
    'ka ke o i a me ma na no ua e he la ia mai aku ana ai oe au kou ko ku kuu nei hoi i ole aole ae iho kela keia lakou kakou makou oukou'.split()
)
ENGLISH_LIKE = frozenset(
    'a i me he no one more some make like home name time here are were have we line life wine mine pine nine ole uke woke hope hole pole role '
    'lake male pale wake mile while alike alone ape ai'.split()
)  # English words that have Hawaiian shape
_FOLD = str.maketrans(
    'āēīōūÂÄÀÁàáâäåêëèéïîìíôöòóûüùú', 'aeiouAAAAaaaaaeeeeiiiioooouuuu'
)  # kahakō, and what the OCR makes of it
_SHAPE = re.compile(r'^(?:[hklmnpw]?[aeiou])+$')
_PACIFIC = re.compile(r'^(?:(?:ng|[bdfghklmnprstvw])?[aeiou])+$')
_LIST = re.compile(
    r',\s*\d[\d,;\s]*$|^\s*\d{3,}\s|\([^)]*\w[-.«»]\s?\w[^)]*\)|\[[^\]]*\w\.\w[^\]]*\]'
)  # an index entry (name, page), a numbered catalog entry,
#   a word respelled for its sound: (Ma-ku-lo-a), [mo.ku]
_ENDS = re.compile(
    r'(?:\b\d{1,3}|\b[A-Z][a-z]{0,2}\s?\d{1,2}(?:\s\d)?)\W*$'
)  # a line that ends in a page number or a map reference (C4, Wa 30 B2): contents, place names


def _words(line):
    """The line's words without ʻokina and kahakō. A name joined by hyphens (Lani-i-ke-kai) is one word, so its parts are no particles, and
    a 1 inside a word is an ʻokina the OCR misread (mo1o)."""
    line = re.sub(r'(?<=[^\W\d_])1(?=[^\W\d_])', '', line.translate(_FOLD))
    q = re.escape(OKINA_LIKE) + '´'
    return [
        w for w in (re.sub(f'[{q}-]', '', w).lower() for w in re.findall(rf'[^\W\d_]+(?:[{q}-]+[^\W\d_]+)*', line)) if w
    ]


def _running(line):
    """(particles, words) when a line reads as running Hawaiian, else None: three words or more, 80% of Hawaiian shape, half of them no
    English word, one a particle; never a repeated syllable (a page read sideways: o o o o) or a list entry (_LIST)."""
    ws = _words(line)
    if (
        len(ws) < 3
        or _LIST.search(line)
        or sum(bool(re.search(r'(.)\1\1', w)) for w in ws) >= 2
        or len(re.findall(r'[^\W\d_]\.[^\W\d_]', line)) >= 2
    ):
        return None
    good = [w for w in ws if _SHAPE.match(w)]
    part = [w for w in ws if w in PARTICLES]
    if sum(len(w) >= 3 for w in ws) < 0.3 * len(ws) or len(set(ws)) < 0.5 * len(ws):
        return None
    return (
        (part, ws)
        if part and len(good) >= 0.8 * len(ws) and sum(w not in ENGLISH_LIKE for w in good) >= 0.5 * len(ws)
        else None
    )


PASSAGE_GAP, PASSAGE_WORDS, ONE_LINE_WORDS, PASSAGE_PARTICLES, PASSAGE_DIFFERENT, SORTED_SHARE = 2, 8, 7, 3, 5, 0.85
PASSAGE_FOREIGN, LINE_FOREIGN, NEAR_LINES, NEAR_FOREIGN, NEAR_MARKERS = 0.12, 0.34, 8, 3, 2
OTHER_PACIFIC = frozenset(
    'te ta tau tei vau aita raa le ki kia mo fua tatou matou ratou latou'.split()
)  # small words of Tahitian, Māori, Samoan, Tongan


def _other_pacific(lines):
    """True when the lines read as another Pacific language: NEAR_FOREIGN different words of Pacific shape with a letter Hawaiian lacks,
    English left out, and NEAR_MARKERS of its small words (OTHER_PACIFIC). Letters alone can't tell: Hawaiian was printed with t and r
    until about 1826. Only lines mostly of Pacific shape count: an English line naming a Māori place says nothing about the Hawaiian
    beside it."""
    from lib import langcands

    lines = [
        x
        for x in lines
        if sum(bool(_PACIFIC.match(w)) and (len(w) < 3 or not langcands.in_english(w)) for w in _words(x))
        >= 0.6 * max(1, len(_words(x)))
    ]
    odd = {
        w
        for x in lines
        for w in _words(x)
        if len(w) >= 2 and re.search('[bdfgrstv]', w) and _PACIFIC.match(w) and not langcands.in_english(w)
    }
    return len(odd) >= NEAR_FOREIGN and sum(w in OTHER_PACIFIC for x in lines for w in _words(x)) >= NEAR_MARKERS


def _foreign(ws):
    return sum(bool(re.search('[bcdfgjqrstvxyz]', w)) for w in ws)  # words with a letter Hawaiian doesn't have


def passages(lines):
    """lines: a page's lines of OCR text, in order. [(first line, last line)] of running Hawaiian: two running lines or more (at most
    PASSAGE_GAP - 1 other lines between them) with PASSAGE_WORDS words, or one line of ONE_LINE_WORDS; three particles, two of them
    different, a fifth of the words, and PASSAGE_DIFFERENT different words. Not when most of its lines end in a page number or map reference, nor when its words stand in
    alphabetical order (a word list), nor when its own words or the lines around it look like another Pacific language."""
    found = []
    for i, x in enumerate(lines):
        r = _running(x)
        if r is None:
            continue
        if found and i - found[-1]['b'] <= PASSAGE_GAP:
            f = found[-1]
            f['b'] = i
            f['n'] += len(r[1])
            f['part'] += r[0]
            f['lines'] += 1
        else:
            found.append(
                {
                    'a': i,
                    'b': i,
                    'n': len(r[1]),
                    'part': list(r[0]),
                    'lines': 1,
                    'in': [],
                    'ends': 0,
                    'up': 0,
                    'pairs': 0,
                }
            )
            f = found[-1]
        f['in'].append(i)
        f['ends'] += bool(_ENDS.search(x))
        f['pairs'] += len(r[1]) - 1
        f['up'] += sum(a <= b for a, b in zip(r[1], r[1][1:]))
    out = []
    for f in found:
        if (
            f['n'] < (PASSAGE_WORDS if f['lines'] >= 2 else ONE_LINE_WORDS)
            or len(f['part']) < max(PASSAGE_PARTICLES, 0.2 * f['n'])
            or len(set(f['part'])) < 2
        ):
            continue
        if len(set(ws := [w for k in f['in'] for w in _words(lines[k])])) < PASSAGE_DIFFERENT:
            continue
        if f['ends'] > 0.5 * f['lines'] or f['up'] >= SORTED_SHARE * f['pairs']:
            continue
        if _foreign(ws) > PASSAGE_FOREIGN * len(ws):
            continue
        if len(set(''.join(ws)) & set('aeiou')) < 3:
            continue  # a table's zeros and ones read as the letters o and i
        if _other_pacific(lines[max(0, f['a'] - NEAR_LINES) : f['b'] + 1 + NEAR_LINES]):
            continue
        a = f[
            'a'
        ]  # a line between two running ones stays in the passage, unless it is English (a translation under each line)
        for k in range(f['a'], f['b'] + 1):
            if k not in f['in'] and _foreign(_words(lines[k])) > LINE_FOREIGN * len(_words(lines[k])):
                out.append((a, k - 1))
                a = k + 1
        out.append((a, f['b']))
    return out


BESIDE_LINES, BESIDE_PARTICLES, BESIDE_WORDS, BESIDE_ENGLISH = 6, 6, 6, 0.6


def _beside(line):
    """The Hawaiian words that open a line which goes on in English ("Ua ala ka manu  The bird is awake"), else None: two words or more on
    each side, the Hawaiian ones not all English words too, the others mostly English. A speaker's letter or a number before them is left out."""
    from lib import langcands

    if _LIST.search(line) or _ENDS.search(line):
        return None
    ws = _words(re.sub(r'^\s*(?:[A-Z]|\d{1,2})\.\s+', '', line))
    k = 0
    while k < len(ws) and _SHAPE.match(ws[k]):
        k += 1
    while 0 < k < len(ws) and ws[k - 1] in ENGLISH_LIKE:
        k -= 1
    haw, eng = ws[:k], ws[k:]
    if len(haw) < 2 or len(eng) < 2 or all(w in ENGLISH_LIKE for w in haw):
        return None
    return haw if sum(langcands.in_english(w) for w in eng) >= BESIDE_ENGLISH * len(eng) else None


def beside_english(lines):
    """True for a page that prints Hawaiian and its English side by side (a song beside its translation, a lesson): BESIDE_LINES such lines, at most
    two others between them, with BESIDE_PARTICLES particles and BESIDE_WORDS different longer words. passages() finds no run there, and a reading
    would have to change half of each line, so such a page is only listed for a person (intake.py)."""
    runs = []
    for i, x in enumerate(lines):
        h = _beside(x)
        if h is None:
            continue
        if runs and i - runs[-1]['b'] <= 3:
            runs[-1]['b'] = i
            runs[-1]['ws'] += h
            runs[-1]['n'] += 1
        else:
            runs.append({'a': i, 'b': i, 'ws': list(h), 'n': 1})
    return any(
        f['n'] >= BESIDE_LINES
        and sum(w in PARTICLES for w in f['ws']) >= BESIDE_PARTICLES
        and len({w for w in f['ws'] if len(w) > 2 and w not in PARTICLES}) >= BESIDE_WORDS
        and not _other_pacific(lines[max(0, f['a'] - NEAR_LINES) : f['b'] + 1 + NEAR_LINES])
        for f in runs
    )


def unread_hawaiian(text):
    """True when a page's text prints Hawaiian beside English and no reading is chosen for it (page_choice: whole, or a passage)."""
    lines = [x.rstrip('\r') for x in (text or '').split('\n')]
    if not beside_english(lines):
        return False
    share, foreign = hawaiian_page((text or '').split())
    return not (share is not None and share >= SHARE_MIN and (foreign or 0) < FOREIGN_MAX) and not passages(lines)


SLIP_MIN = 5  # quote marks inside Hawaiian-shaped words, with no ʻokina at all, before a reading counts as a slip


def okina_slip(text):
    """The model sometimes writes every ʻokina on a page as a quote mark (Makalei p. 59: 169 times as ‘ in one run, all
    as ʻ in another, same prompt and image). A reading with no U+02BB at all and SLIP_MIN or more quote marks inside
    words of Hawaiian shape has them changed to ʻ. A page that prints an apostrophe once or twice (No ka hooulu's ma'u)
    stays as read. -> (text, number changed)."""
    if ocrwords.OKINA in text:
        return text, 0

    def fix(w):
        """A token with its ʻokina look-alikes made ʻ: inside a word of Hawaiian shape, and at its start (‘o, ‘ana)."""
        lead = re.match(r'^\W*', w).group(0)
        c = ocrwords.core(w)
        if not (ocrwords.hawaiian_shape(c) or (lead and c.lower() in ocrwords.HAW_VOWELS)):
            return w  # ‘o, ‘O: one vowel after the mark
        if lead and lead[-1] in "‘'`":
            lead = lead[:-1] + ocrwords.OKINA
        body = ''.join(ocrwords.OKINA if ch in ocrwords.OKINA_LIKE else ch for ch in c)
        return lead + body + w[len(re.match(r'^\W*', w).group(0)) + len(c) :]

    toks = re.findall(r'\S+', text)
    if sum(fix(t) != t for t in toks) < SLIP_MIN:
        return text, 0
    out = re.sub(r'\S+', lambda m: fix(m.group(0)), text)
    return out, sum(a != b for a, b in zip(out, text))


def key(w):
    """What the OCR and the page have in common: letters only, lower case, no marks, no ʻokina or look-alike."""
    d = unicodedata.normalize('NFD', w.lower())
    return ''.join(c for c in d if c.isalnum() and c not in OKINA_LIKE and not unicodedata.combining(c))


LETTERS_MIN = 4  # letters a reading needs before its letters (not only its marks) may differ from the OCR word
REFUSED = (
    'too different',
    'added punctuation',
)  # accept()'s refusals, counted together: the word stays as the OCR read it


def accept(ocr, reading):
    """None if the reading may replace the OCR word at this place, else why not. Marks alone (ʻokina, kahakō) may always
    differ. In a word of LETTERS_MIN+ letters, letters may differ as for an ocr_words reading (up to a third of it, at
    least 2, OCR junk counting a quarter); in a shorter word only where the OCR has junk (junk_only): on a hard page (two
    columns, a curved photo) a short OCR word can be paired with the wrong word (a → sea, to → of)."""
    if not reading or re.search(r'\s', reading):
        return 'not one word'
    if reading == ocr:
        return 'same'
    if ocrwords.added_marks(ocr, reading):
        return 'added punctuation'  # #224: before the next line, which looks at letters only
    if key(reading) == key(ocr):
        return None  # only marks differ: ʻokina, kahakō, case of a mark
    o_, r_ = (re.sub(f'[{OKINA_LIKE}]', '', w) for w in (ocr, reading))  # an ʻokina is a mark here, not a letter
    n = len(skeleton(r_))
    if min(n, len(skeleton(o_))) < LETTERS_MIN:
        return None if junk_only(o_, r_) else 'too different'  # either word short
    if distance(o_, r_) > max(2, 0.34 * n):
        return 'too different'
    return None


def with_note(ocr, reads):
    """#224: an ocr_words reading with the note number the AI left out put back, as the OCR has it: "kappanii).11" read as "kappanā)"
    gives "kappanā).11". Digits that stand for letters are no note: "va;1" read as "vaṇ" stays "vaṇ". Nor are they after a square bracket, a
    quotation mark, or another bracket right before them, when the word before ends in another letter than the reading (161r): "gahakiirakal]1"
    is a misread "gahakārakaṃ". An "ii" there may stand for a long vowel ("matii]1", "matā")."""
    m = re.search(r'\W+\d+\W*$', ocr)
    if not m or not m.start() or re.search(r'\d\W*$', reads):
        return reads
    tail, a, b = m.group(0), key(ocr[: m.start()]), key(reads)
    if re.match(r'[\]"\'’”]|[)}]\d', tail):
        if a[-1:] != b[-1:] and not (a.endswith('ii') and b[-1:] in ('a', 'u')):
            return reads
    elif tail[0] not in ',.)' and len(a) < len(b):
        return reads
    n = next(
        n for n in range(len(tail), -1, -1) if reads.endswith(tail[:n])
    )  # ")" is there already: only ".11" is added
    return reads + tail[n:]


SHORT_JUNK = set(JUNK) | set(
    '0123456789@d'
)  # what OCR makes of a letter it can't read in a short word: o → 0, lā → 1a, pū → pi, nō → nd


def junk_only(ocr, reading):
    """A short word's letters may differ only where the OCR has junk: every character it replaced or dropped is in
    SHORT_JUNK, nothing was added and the word is no longer (a → sea, th → the, 0 → formed; e → 34 replaces a real letter)."""
    a, b = skeleton(ocr), skeleton(reading)
    if len(b) > len(a):
        return False  # junk stands for letters, never for more of them (1 → Molokaʻi)
    for op, i1, i2, _, _ in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'insert' or (op in ('replace', 'delete') and not set(a[i1:i2]) <= SHORT_JUNK):
            return False
    return True


def align(ocr_words, ai_words):
    """ocr_words, ai_words: the cores of the words in order (ocrwords.core). Pairs them by key(); only one-to-one
    pairs count (a word the OCR split or joined is left as it is). -> (changes {ocr index: reading}, counts)."""
    a, b = [key(w) for w in ocr_words], [key(w) for w in ai_words]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    changes, n = (
        {},
        {
            'ocr_words': len(ocr_words),
            'ai_words': len(ai_words),
            'paired': 0,
            'changed': 0,
            'too_different': 0,
            'unpaired': 0,
        },
    )
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                o, r = ocr_words[i1 + k], unicodedata.normalize('NFC', ai_words[j1 + k])
                n['paired'] += 1
                why = accept(o, r)
                if why is None:
                    changes[i1 + k] = r
                    n['changed'] += 1
                elif why in REFUSED:
                    n['too_different'] += 1
        else:
            n['unpaired'] += i2 - i1
    return changes, n


# ---- #227: a page chosen for a passage. The whole page is sent and read, but only the passage's own words may change.
CONTEXT = 8  # words before and after a passage, kept to tell two printings of the same lines apart
PASSAGE_PAIRED = 0.6  # of the passage's words must be found in the reading, or nothing on the page changes


def page_lines(words):
    """words: a page's words as ocrwords.words gives them (lists of characters), in content order. -> [[word numbers]], one list per
    printed line: a word starts a new line when it lies higher or lower than the one before by more than half its height, or left of it."""
    out = []
    last = None
    for i, w in enumerate(words):
        top, bottom, x = min(c['top'] for c in w), max(c['bottom'] for c in w), w[0]['x0']
        if last is None or abs((top + bottom) / 2 - last[0]) > 0.5 * max(bottom - top, last[1]) or x < last[2]:
            out.append([])
        out[-1].append(i)
        last = ((top + bottom) / 2, bottom - top, x)
    return out


def page_choice(words):
    """What the audit asks about one scanned page (words as above): {'share', 'foreign', 'whole': True when most of it is Hawaiian (the rule
    of #49, unchanged), 'passages': when it isn't whole, its passages of running Hawaiian as passage_record gives them}."""
    words = list(words)
    texts = [''.join(c['text'] for c in w) for w in words]
    share, foreign = hawaiian_page(texts)
    whole = share is not None and share >= SHARE_MIN and (foreign or 0) < FOREIGN_MAX
    got = []
    if not whole:
        L = page_lines(words)
        for a, b in passages([' '.join(texts[i] for i in line) for line in L]):
            got.append(passage_record(texts, L[a][0], L[b][-1]))
    return {'share': share, 'foreign': foreign, 'whole': whole, 'passages': got}


def passage_record(texts, first, last):
    """The passage by its own OCR words and the CONTEXT words on each side, never by position: the executor splits words its own way."""
    return {
        'text': ' '.join(texts[first : last + 1]),
        'before': ' '.join(texts[max(0, first - CONTEXT) : first]),
        'after': ' '.join(texts[last + 1 : last + 1 + CONTEXT]),
    }


def listed_noun(listed):
    """What review.md calls the Hawaiian pages the audit listed: a page listed for a passage isn't mostly Hawaiian (E265's page was
    called so when nothing was read)."""
    return (
        ('page' if len(listed) == 1 else 'pages') + ' with Hawaiian text'
        if any('passages' in x for x in listed)
        else 'mostly Hawaiian page' + ('' if len(listed) == 1 else 's')
    )


def unread_words(listed, pgs):
    """review.md's words for listed pages when none was read. pgs: page numbers -> how the report cites them."""
    whole = [x.get('page') for x in listed if 'passages' not in x]
    part = [x.get('page') for x in listed if 'passages' in x]
    one = len(listed) == 1
    says = (
        [f'{len(whole)} scanned page{" looks" if len(whole) == 1 else "s look"} mostly Hawaiian ({pgs(whole)})']
        if whole
        else []
    ) + (
        [f'{len(part)} scanned page{" holds" if len(part) == 1 else "s hold"} a passage in Hawaiian ({pgs(part)})']
        if part
        else []
    )
    return (
        ' and '.join(says)
        + f'; {"its" if one else "their"} OCR has no ʻokina or kahakō, and {"it was" if one else "they were"} not read by the AI '
        '(turned off, declined, refused over the limit or the credit, or the step ended with an error: see the run log)'
    )


def locate(ocr_words, passage):
    """(first, last + 1) of the passage among a page's word cores, or None: not there, not on word edges, or there twice and the words
    around it don't tell which."""
    ks = [key(w) for w in ocr_words]
    at, pos = {}, 0
    for i, k in enumerate(ks):
        if k:
            at[pos] = i
            pos += len(k)
    ends = {p + len(ks[i]): i + 1 for p, i in at.items()}
    page = ''.join(ks)
    want = key(passage.get('text') or '')
    hits = []
    k = page.find(want) if want else -1
    while k >= 0:
        if k in at and k + len(want) in ends:
            hits.append((k, k + len(want)))
        k = page.find(want, k + 1)
    if len(hits) > 1:
        b, a = key(passage.get('before') or ''), key(passage.get('after') or '')
        hits = [
            (s, e)
            for s, e in hits
            if page[:s].endswith(b) and page[e:].startswith(a) and (b or s == 0) and (a or e == len(page))
        ]
    return (at[hits[0][0]], ends[hits[0][1]]) if len(hits) == 1 else None


def _pairs(a, b):
    """{index in a: index in b} of align's one-to-one pairs: equal words, and runs of the same length between them."""
    out = {}
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
            out.update(zip(range(i1, i2), range(j1, j2)))
    return out


def align_passages(ocr_words, ai_words, passages_):
    """align() for a page chosen for its passages: (changes, counts) with changes on the passages' own words only. A word changes only
    when reading the page forward and backward pairs it with the same word of the AI's reading: on a repeated line the two can differ,
    and then the OCR word stays. counts adds 'in_passages' (words), 'outside_kept' (changes refused outside), 'ties', 'passages_refused'."""
    a, b = [key(w) for w in ocr_words], [key(w) for w in ai_words]
    fw = _pairs(a, b)
    na, nb = len(a) - 1, len(b) - 1
    bw = {na - i: nb - j for i, j in _pairs(a[::-1], b[::-1]).items()}
    n = {
        'ocr_words': len(a),
        'ai_words': len(b),
        'paired': 0,
        'changed': 0,
        'too_different': 0,
        'unpaired': 0,
        'in_passages': 0,
        'outside_kept': 0,
        'ties': 0,
        'passages_refused': 0,
    }
    inside, changes = set(), {}
    for p in passages_ or []:
        span = locate(ocr_words, p)
        if span is None or sum(i in fw and a[i] == b[fw[i]] for i in range(*span)) < PASSAGE_PAIRED * (
            span[1] - span[0]
        ):
            n['passages_refused'] += 1
            continue
        inside |= set(range(*span))
    n['in_passages'] = len(inside)
    for i, o in enumerate(ocr_words):
        j = fw.get(i)
        if j is None:
            n['unpaired'] += i in inside
            continue
        r = unicodedata.normalize('NFC', ai_words[j])
        why = accept(o, r)
        if i not in inside:
            n['outside_kept'] += why is None
            continue
        n['paired'] += 1
        if why is None:
            if bw.get(i) != j:
                n['ties'] += 1
            else:
                changes[i] = r
                n['changed'] += 1
        elif why in REFUSED:
            n['too_different'] += 1
    return changes, n


def word_changes(ocr_words, item):
    """(changes {OCR word number: reading}, counts, ʻokina slips) for one Hawaiian page reading {'text', 'passages'?} of the work order
    (or the reading's text alone). With passages, only their own words can change; a reading whose passages aren't a list of records changes nothing."""
    if isinstance(item, str):
        item = {'text': item}
    text, slip = okina_slip(item['text'])
    ai = [c for c in (re.match(r'^\W*(.*?)\W*$', t, re.S).group(1) for t in text.split()) if c]
    if 'passages' not in item:
        return (*align(ocr_words, ai), slip)
    ps = item['passages']
    return (
        *align_passages(ocr_words, ai, [p for p in ps if isinstance(p, dict)] if isinstance(ps, list) else []),
        slip,
    )


# ---- #227: an old OCR layer often writes one word with several text operators (Acrobat sets a word's last letter on its own: "Lanter", "n").
#      Read operator by operator, such a page has no whole words, and a reading finds next to nothing to pair with.
def op_words(texts, words, whole=None):
    """texts: the page's text operators' strings, in order; words: its words as the audit has them (ocrwords.words, as strings). ->
    [(core, [(operator, start, end), …])], each word's letters between its outer punctuation and where they stand, or None when the two
    don't hold the same characters in the same order (then apply.py follows them letter by letter, _left_words). whole: a list that gets every
    word the same way with its punctuation, a mark that stands alone too: where the page's words begin and end (#224)."""
    at = [(k, i) for k, t in enumerate(texts) for i, c in enumerate(t) if not c.isspace()]
    words = list(words)
    if ''.join(texts[k][i] for k, i in at) != ''.join(c for w in words for c in w if not c.isspace()):
        return None
    out, n = [], 0
    for w in words:
        w = ''.join(c for c in w if not c.isspace())
        m = re.match(r'^\W*(.*?)\W*$', w, re.S)
        a, b = m.span(1)
        if b > a:
            out.append((w[a:b], _runs(at[n + a : n + b])))
        if whole is not None and w:
            whole.append((w, _runs(at[n : n + len(w)])))
        n += len(w)
    return out


def _runs(at):
    out = []
    for k, i in at:
        if out and out[-1][0] == k and out[-1][2] == i:
            out[-1][2] = i + 1
        else:
            out.append([k, i, i + 1])
    return [tuple(p) for p in out]


def split_reading(parts, reading):
    """A word's reading shared out over the operators that write it: parts are their texts. Each gets as many letters as it had, and an
    ʻokina stays on the side where the OCR had its quote mark. None when the reading has more or fewer letters than the OCR word."""
    reading = unicodedata.normalize('NFC', reading)
    if len(parts) == 1:
        return [reading]
    need = [len(key(p)) for p in parts]
    if sum(need) != len(key(reading)):
        return None
    out, i = [], 0
    for j, p in enumerate(parts):
        a, n = i, 0
        while i < len(reading) and n < need[j]:
            n += len(key(reading[i]))
            i += 1
        if j == len(parts) - 1:
            i = len(reading)
        elif p and not key(p[-1]):
            while i < len(reading) and not key(reading[i]):
                i += 1
        out.append(reading[a:i])
    return out
