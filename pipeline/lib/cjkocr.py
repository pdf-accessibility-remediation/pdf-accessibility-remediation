"""cjkocr.py: CJK OCR checks and AI page readings matched to OCR lines (#119). Local only: no model, no network.

    cjkocr.score(ref, got)                -> {ref, ocr, matched, edits}: CJK characters only (the measure of #119)
    cjkocr.align_page(lines, reading)     -> (readings {line index: text}, unused AI lines, matched share)
    cjkocr.stretches(words)               -> an OCR line's words, cut where a column gap stands (#227)
    cjkocr.side_by_side(lines, read, where, reading) -> (parts, kept): the words of a paired line that another line of the reading is for,
                                             and the ones that stay as the OCR has them (#227)
    cjkocr.page_words(lines, read, where, reading) -> (pieces, parts, kept): the new text of each word of the paired lines (#227)
    cjkocr.unplaced(reading, paired, rest) -> the reading's characters the finished page doesn't hold, line by line (#227)
    cjkocr.is_ruby(line_text, height, median_height) -> True for furigana cut out as its own line
    cjkocr.refused(reading)               -> True when a model answered with a refusal instead of the page's text
    cjkocr.split_line(words, reading)     -> one reading per OCR word of a line, by character alignment
    cjkocr.once(words, new, line)         -> split_line's result without the characters a word beside keeps as printed (#227)
    cjkocr.reading_sha(text)              -> the fingerprint a person's approval of a whole-page reading is bound to (#227)
    cjkocr.keeps_print(word, reading)     -> True when the reading changes only the word's CJK characters (review 10 F4)

Measured on 27 test pages (20 born-digital pages made to look scanned, 7 synthetic: vertical Japanese and Chinese,
furigana, Korean with Hanja, Japanese only; 2026-11-22, tools/cjk_ocr_test.py): a whole-page AI reading matched back to
Tesseract's lines read 98.4% of the CJK characters (Tesseract alone 89.7%) and invented 1.2%. Pages whose lines don't
match (maps, newspapers) are left to a person as a whole-page draft (MATCH_MIN).
"""

import re, difflib, collections, itertools, unicodedata, hashlib


def reading_sha(text):
    """#227: the sha256 of a whole-page reading, character for character. apply.py attaches an approved draft only when the text it is about
    to write has the fingerprint the person approved; review/ and lib/glance.py work it out with this same function."""
    return hashlib.sha256(str(text if text is not None else '').encode('utf-8', 'surrogatepass')).hexdigest()


CJK = re.compile(r'[぀-ヿ㐀-鿿豈-﫿가-힯]')
KANA = re.compile(r'[぀-ヿ]')
# CJK counts the characters a page reading is listed and matched by. It leaves out CJK punctuation and full-width forms
# (U+3000-303F, FF00-FFEF), Hangul Jamo (U+1100-11FF, 3130-318F) and the Ext B+ ideographs (U+20000 up): a page made of
# those alone is not listed, so its OCR text stays as it was (fails safe; review 10 nit). CJK_WORD adds them, to tell
# whether an OCR word is a CJK word at all (keeps_print).
CJK_WORD = re.compile(
    r'[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af\uff00-\uffef\u1100-\u11ff\u3130-\u318f\U00020000-\U0003134F]'
)


def keeps_print(word, reading, line=None):
    """Review 10 F4 + review 12 F15: may a CJK page reading replace this OCR word? Only its CJK characters may change:
    the characters outside CJK_WORD (Latin letters, digits, quotes) must be the same on both sides ("“Tang唐”" read
    '"Tang唐"', "首都3" read "首都", "「Ran」" read "「ラン」": the OCR word is kept). One exception: an OCR word with no
    CJK at all whose letters were noise for CJK the OCR missed ("MEE" read "博物館과"): its letters may go, its digits
    and marks stay, except when those letters are an English word (langcands.in_english) or also appear as a word in
    the reading line itself ("Ming 明" where OCR missed 明: Ming stays)."""
    a, b = CJK_WORD.sub('', word), CJK_WORD.sub('', reading)
    if a == b:
        return True
    if CJK_WORD.search(word) or b != re.sub(r'[^\W\d_]', '', a):
        return False
    parts = re.findall(r"[^\W\d_]+(?:[-'ʻ’][^\W\d_]+)*", a)
    if not parts:
        return False
    from lib import langcands

    if all(langcands.in_english(p) for p in parts):
        return False
    if line is not None:
        line_words = {
            m.group(0).casefold() for m in re.finditer(r"[^\W\d_]+(?:[-'ʻ’][^\W\d_]+)*", CJK_WORD.sub(' ', line))
        }
        if any(p.casefold() in line_words for p in parts):
            return False
    return True


MARKS = re.compile(r'[0-9%‰$£¥€₩₫§¶©®°†‡*=+×÷<>≤≥]')  # numbers and signs a printed page can hold beside CJK text


def may_be_printed(word, by, reading):
    """#227: could this OCR word, replaced by `by` or taken out, be something the page prints and the AI left out? True for a Latin
    word of three letters or more, one with a marked letter, a capital with a period (an initial) or a number or sign, when neither
    `by` nor `reading` (the reading's text at this place) holds it; and for CJK taken out with nothing of it left there. A sort
    order for the person who compares the list with the page: every word is listed, and nothing is decided by it."""
    there = unicodedata.normalize('NFKC', f'{by} {reading}').casefold()
    w = unicodedata.normalize('NFKC', word)  # NFKC: full-width digits and letters are digits and letters
    for p in re.findall(r"[^\W\d_]+(?:[-'ʻ’][^\W\d_]+)*\.?", CJK_WORD.sub(' ', w)):
        bare = p.rstrip('.')
        if (
            len(bare) >= 3 or any(ord(c) > 127 for c in bare) or (p.endswith('.') and bare[:1].isupper())
        ) and bare.casefold() not in there:
            return True
    if any(c not in there for c in MARKS.findall(w)):
        return True
    han = letters(w)
    return not by and len(han) >= 2 and not any(c in there for c in han)


ACCEPT = 0.2  # similarity a Tesseract line and an AI line need to be paired (order is kept: a skip costs nothing).
# Measured: 0.5 left Hanja lines Tesseract read as junk unpaired (Korean with Hanja 92.5% read);
# 0.2 read 99.7% there and 98.4% overall, with no wrong pairing found
MATCH_MIN = 0.7  # share of a page's text lines that must be paired for its reading to be attached line by line;
# below it the page (a map, a newspaper, lines Tesseract never found) is a draft for a person.
# Measured: 0.57–0.79 on the four map and chart pages, 0.82–1.0 on the text pages
GAP_MAX = 3  # unpaired lines filled by order between two pairs (equal counts on both sides only)
COLUMN_GAP = 1.5  # #227, side_by_side: a gap this many times the type size cuts an OCR line into stretches
PART_MIN = 0.5  # likeness a stretch and a free line of the reading need to be the same words
RUN_MIN = (
    2  # characters in a row that a stretch and a free line share, and that keep a word in a line with a column gap
)
KEEP_RUN = 4  # characters in a row that keep a word in a line without a column gap
# Varied on 239 test pages (2026-12-24): a gap of 0.8 to 4, a likeness of 0.35 to 0.7 and a run of 2 to 6
# gave nearly the same text
COMPARE_FIRST = 0.8  # a stretch less like its new text than this is the first a person compares with the page (4 of 63 on those pages).
# A sort order only: every stretch is listed, and nothing is decided by it
RUBY_HEIGHT, RUBY_KANA = 0.7, 0.8  # furigana: under 0.7 of the page's median line height, 80%+ of its letters kana


def lev(a, b):
    """Edit distance (insertions, deletions, substitutions)."""
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def score(ref, got):
    """The test set's measure, CJK characters only: matched (in order), edits, and both lengths. read = matched / ref,
    invented = (ocr - matched) / ocr, CER = edits / ref."""
    r, o = ''.join(CJK.findall(ref or '')), ''.join(CJK.findall(got or ''))
    m = sum(b.size for b in difflib.SequenceMatcher(None, r, o, autojunk=False).get_matching_blocks())
    return {'ref': len(r), 'ocr': len(o), 'matched': m, 'edits': lev(r, o)}


def norm(t):
    return ''.join(c for c in (t or '').lower() if c.isalnum())


def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def align_page(lines, reading, accept=ACCEPT, where=None):
    """lines: the OCR's lines in reading order (strings); reading: the AI's text, one printed line per line. A monotone
    alignment of the two sequences, each pair scored by sim (pairs under accept never made; a skip on either side costs
    nothing), so the order of lines is kept. Returns (readings {line index: AI line}, the AI lines left unused, the share
    of the OCR's text lines that were paired). where: a dict that gets {line index: the AI line's number in the reading}."""
    ai = [x.strip() for x in (reading or '').split('\n') if norm(x)]
    n, m = len(lines), len(ai)
    S = [[0.0] * (m + 1) for _ in range(n + 1)]
    B = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best, how = S[i - 1][j], 'up'
            if S[i][j - 1] > best:
                best, how = S[i][j - 1], 'left'
            s = sim(lines[i - 1], ai[j - 1])
            if s >= accept and S[i - 1][j - 1] + s > best:
                best, how = S[i - 1][j - 1] + s, 'diag'
            S[i][j], B[i][j] = best, how
    i, j, read, used = n, m, {}, set()
    while i > 0 and j > 0:
        h = B[i][j]
        if h == 'diag':
            read[i - 1] = ai[j - 1]
            used.add(j - 1)
            i -= 1
            j -= 1
        elif h == 'up':
            i -= 1
        else:
            j -= 1
    # gaps (#119): between two paired lines (or a page edge and a paired line), the same number of unpaired text lines on
    # both sides, at most GAP_MAX, are the same printed lines in the same order: a line the OCR read as junk (mostly Latin
    # noise, too unlike its reading to pair on its own) still gets its reading. Unequal gaps stay unpaired.
    idx = _pairs(read, ai, used)
    bounds = [(-1, -1)] + idx + [(n, m)]
    for (i0, j0), (i1, j1) in zip(bounds, bounds[1:]):
        gi = [k for k in range(i0 + 1, i1) if norm(lines[k])]
        gj = [k for k in range(j0 + 1, j1)]
        if gi and len(gi) == len(gj) <= GAP_MAX and (i0 >= 0 or i1 < n):  # never a page with no anchor at all
            for k, j in zip(gi, gj):
                read[k] = ai[j]
                used.add(j)
    if where is not None:
        at = [k for k, x in enumerate((reading or '').split('\n')) if norm(x)]
        where.update({i: at[j] for i, j in _pairs(read, ai, used)})
    texty = [k for k, t in enumerate(lines) if norm(t)]
    share = sum(1 for k in texty if k in read) / len(texty) if texty else 0.0
    return read, [ai[k] for k in range(m) if k not in used], share


def _pairs(read, ai, used):
    """(line index, AI line index) of each pair align_page made: the AI line paired with a line is the used one holding
    its text, taken in order (two equal AI lines pair in order)."""
    out, free = [], sorted(used)
    for i in sorted(read):
        j = next(j for j in free if ai[j] == read[i])
        free.remove(j)
        out.append((i, j))
    return out


def stretches(words):
    """#227: an OCR line cut where a column gap stands in it (COLUMN_GAP). words: [(text, x0, x1, type size)], None for a place or size
    that isn't known (no cut there). -> [[word index, …], …], in the OCR's order."""
    if not words:
        return []
    out = [[0]]
    for k in range(1, len(words)):
        end, (_, start, _, size) = words[k - 1][2], words[k]
        known = None not in (end, start, size) and size > 0
        if known and start - end > COLUMN_GAP * size:
            out.append([k])
        else:
            out[-1].append(k)
    return out


def page_words(lines, read, where, reading):
    """#227: what a page's reading puts in place of each OCR word of the paired lines. lines, read, where, reading: as side_by_side takes them.
    -> (pieces, parts, kept). pieces: [(line index, [word index, …], the reading line's number, [new text, …]), …], for each paired line the
    words that are its own, then its parts. parts, kept: side_by_side's. Whether a word can take its new text (keeps_print) is for the caller."""
    source = (reading or '').split('\n')
    parts, kept = side_by_side(lines, read, where, reading)
    pieces = []
    for li in read:
        own, stay = _own_words(len(lines[li]), parts.get(li, ())), kept.get(li, ())
        for ix, n in [(own, where[li])] + parts.get(li, []):
            words, line = [lines[li][k][0] for k in ix], source[n].strip()
            new = split_line(words, line)
            new = [word if k in stay else x for k, word, x in zip(ix, words, new)]
            if n != where[li]:
                new = without_strays(words, new, line)
            pieces.append((li, ix, n, once(words, new, line)))
    return pieces, parts, kept


def _own_words(count, parts):
    """The indices of an OCR line's words that no part of it took."""
    taken = {k for ix, _ in parts for k in ix}
    return [k for k in range(count) if k not in taken]


def without_strays(words, new, line):
    """#227: a part's CJK word goes when its reading has no CJK and the part's line holds none of its characters: "口" read for a printed ①.
    words, new, line: as once takes them. -> new, put right."""
    held = set(letters(line))
    out = []
    for word, x in zip(words, new):
        stray = letters(word) and not letters(x) and not held & set(letters(word))
        out.append('' if stray else x)
    return out


def side_by_side(lines, read, where, reading):
    """#227: two languages printed side by side, or a table, can come out of the OCR as one line across the columns. align_page pairs it with
    one line of the reading, and the other column's words would be taken out, although the reading holds them in a line of its own.
    lines: every OCR line's words, as stretches takes them; read, where: align_page's. -> (parts, kept), for paired lines only:
    parts {line index: [([word index, …], the reading line's number), …]}: words that are another line of the reading (_parts);
    kept {line index: {word index, …}}: words that stay as the OCR has them, since the reading holds them where nothing is written (_kept)."""
    source = (reading or '').split('\n')
    words = [[w[0] for w in line] for line in lines]
    written, free = _free_lines(words, read, where, source)
    if not free:
        return {}, {}
    cut = {}  # {line index: its stretches}, for the paired lines with a column gap
    for li in read:
        pieces = stretches(lines[li])
        if len(pieces) > 1:
            cut[li] = pieces
    parts, placed = _parts(words, cut, read, source, written, free)
    return parts, _kept(words, cut, read, where, source, free, parts, placed)


def _free_lines(words, read, where, source):
    """side_by_side: -> (written, free), numbers of the reading's lines: the ones an OCR line takes, and the ones with CJK that would be written
    nowhere. A line is free too when its OCR line can't take any of its CJK (Latin words alone)."""
    written = set()
    for li, n in where.items():
        nowhere = _nowhere(words[li], split_line(words[li], read[li]), read[li])
        if nowhere.strip('\n') != letters(read[li]):
            written.add(n)
    return written, [n for n, line in enumerate(source) if n not in written and letters(line)]


def _parts(words, cut, read, source, written, free):
    """side_by_side: a stretch of a cut line, or neighbouring ones (two cells the reading holds in one line), that are a free line's words. The two
    share two characters in a row and are alike (PART_MIN), more than the stretch and its own line, and more than the stretch and any line
    already written. An OCR line with no pair that is more like the free line holds it back: that text stands on the page already.
    -> (parts, the free lines that are placed or held back)."""
    fits = _stretch_fits(words, cut, read, source, written, free) + _unpaired_fits(words, read, source, free)
    fits.sort(key=lambda fit: (-fit[0], *fit[1:]))  # the best first; each reading line and each stretch once
    parts, placed, done = {}, set(), set()
    for _likeness, li, n, numbers in fits:
        if n in placed or any((li, number) in done for number in numbers):
            continue
        placed.add(n)
        done.update((li, number) for number in numbers)
        if li in read:
            parts.setdefault(li, []).append(([k for number in numbers for k in cut[li][number]], n))
    return parts, placed


def _stretch_fits(words, cut, read, source, written, free):
    """_parts: -> [(likeness, OCR line, free line, (stretch number, …)), …], every stretch or neighbouring ones that can be a free line."""
    fits = []
    for li, pieces in cut.items():
        new = split_line(words[li], read[li])
        for first, end in itertools.combinations(range(len(pieces) + 1), 2):
            if end - first == len(pieces):
                continue  # the whole line: align_page has chosen for it
            ix = [k for piece in pieces[first:end] for k in piece]
            text = ' '.join(words[li][k] for k in ix)
            near = [n for n in free if _runs(letters(text), letters(source[n]))]
            if not near:
                continue
            share = ' '.join(new[k] for k in ix)  # what the stretch gets of its own line
            own = max(sim(text, read[li]), sim(text, share))
            for n in near:
                likeness = sim(text, source[n])
                if likeness < PART_MIN or likeness <= own:
                    continue
                if any(sim(text, source[m]) > likeness for m in written):
                    continue
                fits.append((likeness, li, n, tuple(range(first, end))))
    return fits


def _unpaired_fits(words, read, source, free):
    """_parts: the same for an OCR line with no pair, which is one piece (None)."""
    fits = []
    for li, line in enumerate(words):
        if li in read:
            continue
        for n in free:
            likeness = sim(' '.join(line), source[n])
            if likeness >= PART_MIN:
                fits.append((likeness, li, n, (None,)))
    return fits


def _kept(words, cut, read, where, source, free, parts, placed):
    """side_by_side: words next to each other that would lose most of their characters, although the reading holds these in a row where nothing is
    written: in a free line, or in the CJK its own OCR line can't take. In a row: RUN_MIN characters in a line with a column gap, else KEEP_RUN
    or the whole of a short line (columns too close to cut). Each place in the reading counts once."""
    left = {n: letters(source[n]) for n in free if n not in placed}  # {reading line: its CJK written nowhere}
    new = {}  # {OCR line: {word index: its reading}}, without the parts' words
    for li in read:
        ix = _own_words(len(words[li]), parts.get(li, ()))
        own = [words[li][k] for k in ix]
        got = split_line(own, read[li])
        new[li] = dict(zip(ix, got))
        if where[li] not in placed:
            left.setdefault(where[li], _nowhere(own, got, read[li]))
    kept = {}
    for li in read:
        column = {k: number for number, ix in enumerate(cut.get(li, ())) for k in ix}
        if column:
            least = dict.fromkeys(left, RUN_MIN)
        else:
            least = {n: min(KEEP_RUN, len(letters(source[n]))) for n in left}
        for going in _losing(words[li], new[li], column):
            found = _take_rows(''.join(c for _, c in going), left, least)
            if found:
                kept.setdefault(li, set()).update(going[at][0] for at in found)
    return kept


def _losing(words, new, column):
    """_kept: the words that would lose most of their characters, [[(word index, character), …], …]: together when they stand next to each other
    in one column. new: {word index: its reading}; column: {word index: its stretch}. A word without CJK between them doesn't part them."""
    out = [[]]
    for k, x in new.items():
        old = letters(words[k])
        if not old:
            continue
        same = sum((collections.Counter(old) & collections.Counter(x)).values())
        if 2 * same >= len(old):
            out.append([])
            continue
        if out[-1] and column.get(k) != column.get(out[-1][-1][0]):
            out.append([])
        out[-1] += [(k, c) for c in old]
    return [going for going in out if going]


def _take_rows(text, left, least):
    """_kept: the characters of text that stand in a row in left ({reading line: its CJK written nowhere}), the longest row first. least: {reading line:
    how many a row needs}. -> their positions in text. What is found is blanked on both sides, in left for the next call too."""
    found = set()
    while True:
        best = None  # (length, start in text, start in the reading's line, that line)
        for n, nowhere in left.items():
            for at, there, size in _runs(text, nowhere):
                if size >= least[n] and (best is None or size > best[0]):
                    best = (size, at, there, n)
        if best is None:
            return found
        size, at, there, n = best
        found.update(range(at, at + size))
        text = text[:at] + '\0' * size + text[at + size :]
        left[n] = left[n][:there] + '\n' + left[n][there + size :]


def _nowhere(words, new, line):
    """The CJK of a reading line that falls on words that can't take it (Latin words keeps_print keeps): it would be written nowhere. A line break
    stands for each word that takes its reading, or holds CJK itself."""
    return ''.join('\n' if letters(w) or keeps_print(w, x, line=line) else letters(x) for w, x in zip(words, new))


def _runs(a, b):
    """Where characters of a stand in b, RUN_MIN or more in a row, each place in b once: [(start in a, start in b, length)]."""
    return [
        (m.a, m.b, m.size)
        for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
        if m.size >= RUN_MIN
    ]


def letters(t):
    """The Chinese, Japanese and Korean characters of a text, in order (the middle dot between katakana is no letter)."""
    return ''.join(c for c in CJK.findall(t or '') if c.isalnum())


def across(x):
    """#227: a page's OCR lines that run across columns (side_by_side), from its entry x in apply.py's log: {parts: [{ocr, by, line, n, first}],
    stayed: [{word, line}]}, a key only when it has something. parts: words that got another line of the reading (n, its number), the least
    alike first; first: under COMPARE_FIRST. stayed: words left as the OCR has them. Any of them can be right: what the AI left out or
    misread can't be told from here, so all are listed. {} for a page without such lines, and for an older result."""
    lines, parts = x.get('ocr_lines') or {}, []
    for (li, n, _words), (ocr, by) in zip(x.get('parts') or [], x.get('parts_text') or []):
        likeness = sim(letters(ocr), letters(by))
        parts.append(
            (
                likeness,
                {'ocr': ocr, 'by': by, 'line': lines.get(str(li)) or '', 'n': n, 'first': likeness < COMPARE_FIRST},
            )
        )
    parts = [p for _likeness, p in sorted(parts, key=lambda p: p[0])]
    stayed = [{'word': w, 'line': lines.get(str(li)) or ''} for li, w in x.get('kept_elsewhere_list') or []]
    return {**({'parts': parts} if parts else {}), **({'stayed': stayed} if stayed else {})}


def across_counts(rows):
    """#227: the numbers said about those lines, for the review page, the report's "Deferred" and review.md alike: {all, parts, stayed, first,
    pages, first_pages}, None when there are none. rows: a book's pages, each with its number (`page`) and what across says."""
    rows = [r for r in rows if r.get('parts') or r.get('stayed')]
    if not rows:
        return None
    parts, stayed = sum(len(r.get('parts') or []) for r in rows), sum(len(r.get('stayed') or []) for r in rows)
    first = [r['page'] for r in rows for p in r.get('parts') or [] if p['first']]
    return {
        'all': parts + stayed,
        'parts': parts,
        'stayed': stayed,
        'first': len(first),
        'pages': sorted({r['page'] for r in rows}),
        'first_pages': sorted(set(first)),
    }


def once(words, new, line):
    """#227: a word that stays as printed (keeps_print refuses its reading) isn't also read in the word beside it. "花園 市 GARDENCITY"
    read "花園市 GARDEN CITY" has as many words by chance, so split_line maps them one to one: 花園市 goes to the first word, and 市,
    which can't become "GARDEN", stays and would be read twice. The word beside it gives those characters up, but never holds
    fewer than the OCR has there, and only when the line is then at least as close to the reading: the same character can be printed
    twice ("臺館 館22", the first 館 missed by the OCR). words: the OCR's; new: split_line's, one per word; line: the reading's line.
    -> new, put right."""
    new = list(new)
    for k, word in enumerate(words):
        stays = letters(word)
        if not stays or keeps_print(word, new[k], line=line):
            continue
        for j, without in ((k - 1, str.removesuffix), (k + 1, str.removeprefix)):
            if not 0 <= j < len(new) or not keeps_print(words[j], new[j], line=line):
                continue
            t = without(new[j], stays)
            if t == new[j] or len(letters(t)) < len(letters(words[j])):
                continue
            shorter = (
                new[:j] + [t if letters(t) else words[j]] + new[j + 1 :]
            )  # ")" read "園)" beside a printed 園: ")" again
            if _errors(words, shorter, line) <= _errors(words, new, line):
                new = shorter
                break
    return new


def _errors(words, new, line):
    """once: how far the CJK characters an OCR line would hold are from the reading's line (a word whose reading is refused stays as printed)."""
    return lev(letters(''.join(x if keeps_print(w, x, line=line) else w for w, x in zip(words, new))), letters(line))


def unplaced(reading, paired, rest):
    """#227: the characters of a page's AI reading that the page's finished text doesn't hold.
    paired: {the reading's line number: the finished text of the OCR line it was matched to}; rest: the finished text of the
    page's other lines (lines nothing was matched to, text hidden as decoration). Each line of the reading is first compared
    with its own OCR line, in order, so a character that stands somewhere else on the page doesn't hide its loss. What is
    missing there, or has no OCR line, is then looked for in the text no line accounts for: two or more characters in a row,
    or a whole line; each place counts once. Returns (characters in the reading, characters missing,
    [{'n': line number, 'line': the reading's line as it stands, 'chars': its missing characters}])."""
    lines = (reading or '').split('\n')
    pool = [x for x in map(letters, rest) if x]
    gone = []  # gone: [line number, missing piece, a whole line]
    for n, line in enumerate(lines):
        a = letters(line)
        if not a:
            if letters(paired.get(n)):
                pool.append(
                    letters(paired[n])
                )  # none in the reading's line (a page number), but its OCR line kept some
            continue
        if n not in paired:
            gone.append([n, a, True])
            continue
        b = letters(paired[n])
        i = j = 0
        for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
            if a[i : m.a]:
                gone.append([n, a[i : m.a], False])
            if b[j : m.b]:
                pool.append(b[j : m.b])
            i, j = m.a + m.size, m.b + m.size
    left = collections.defaultdict(str)
    for n, piece, whole in gone:
        if whole and piece in pool:
            pool.remove(piece)
            continue
        todo, keep = [(0, piece)], []
        while todo:
            at, p = todo.pop()
            best = max(
                (
                    (difflib.SequenceMatcher(None, p, t, autojunk=False).find_longest_match(0, len(p), 0, len(t)), k)
                    for k, t in enumerate(pool)
                ),
                key=lambda x: x[0].size,
                default=None,
            )
            if best is None or best[0].size < 2:
                keep.append((at, p))
                continue
            m, k = best
            t = pool.pop(k)
            pool += [x for x in (t[: m.b], t[m.b + m.size :]) if x]
            todo += [(at + s, x) for s, x in ((0, p[: m.a]), (m.a + m.size, p[m.a + m.size :])) if x]
        left[n] += ''.join(p for _, p in sorted(keep))
    out = [{'n': n, 'line': lines[n], 'chars': c} for n, c in sorted(left.items()) if c]
    return len(letters(reading)), sum(len(x['chars']) for x in out), out


def is_ruby(text, height, median):
    """Furigana cut out as its own line: shorter than RUBY_HEIGHT of the page's median line height, and RUBY_KANA or
    more of its letters kana. Judged on the OCR's own text, never an AI reading."""
    letters = [c for c in (text or '') if c.isalpha()]
    return (
        bool(letters)
        and bool(median)
        and height < RUBY_HEIGHT * median
        and sum(1 for c in letters if KANA.match(c)) >= RUBY_KANA * len(letters)
    )


REFUSAL = re.compile(
    r"(?i)\b(?:i can(?:'|no)t|i (?:am|'m) (?:not able|unable)|cannot (?:transcribe|reproduce|help)"
    r'|copyrighted\s+(?:material|text|content|work|book|image|page)|copyright\s+(?:law|restrictions?|policy|protection|issues?)'
    r'|(?:protected\s+by|under|subject\s+to)\s+copyright)\b'
)


def refused(reading, ocr_text=''):
    """A refusal instead of the page's text (Sonnet 5.5 refused one test page as copyrighted, the same page on every
    run): refusal wording, and the reading holds no CJK although the OCR found some. Never used as a reading."""
    t = reading or ''
    if not t.strip():
        return True
    return bool(REFUSAL.search(t[:400])) and (
        not CJK.search(t) or bool(CJK.search(ocr_text or '')) and len(CJK.findall(t)) < 0.2 * len(CJK.findall(ocr_text))
    )


def split_line(words, reading, spaces=False):
    """words: the OCR words of one line, in order (strings); reading: the line's AI reading. One reading per word, so each
    word's hidden text can be respelled where it sits. When the reading has as many space-separated words as the OCR line
    (Korean, mixed CJK and Latin), they map one to one. Otherwise the characters are aligned (difflib): each OCR word takes
    the reading characters aligned to its own; characters the OCR dropped go to the word before them, or, when they start
    a word of the reading (a space before them), to the word after.
    spaces: return [(text, space after)] instead, space after true where the reading has a space after that word's part
    (so two OCR boxes of one printed word are written without a space between them)."""
    if not words:
        return []
    r = (reading or '').strip()
    toks = r.split()
    if len(toks) == len(words):
        return [(t, k < len(toks) - 1) for k, t in enumerate(toks)] if spaces else toks
    ocr = ''.join(words)
    owner = []
    for k, w in enumerate(words):
        owner += [k] * len(w)
    out = [[] for _ in words]
    last_pos = [-1] * len(words)
    sm = difflib.SequenceMatcher(None, ocr, r, autojunk=False)
    last = 0
    for tag, a, b, c, d in sm.get_opcodes():
        if tag == 'equal' or tag == 'replace':
            for x in range(d - c):
                src = a + min(x, max(0, b - a - 1)) if b > a else max(0, a - 1)
                k = owner[src] if src < len(owner) else last
                last = k
                if r[c + x] != ' ':
                    out[k].append(r[c + x])
                    last_pos[k] = max(last_pos[k], c + x)  # a space separates, never belongs
        elif tag == 'insert':
            k = owner[a] if a < len(owner) and (a == 0 or (c > 0 and r[c - 1] == ' ')) else owner[a - 1] if a > 0 else 0
            for x in range(c, d):
                if r[x] != ' ':
                    out[k].append(r[x])
                    last_pos[k] = max(last_pos[k], x)
            last = k
        else:  # delete: the OCR has characters the reading doesn't
            if a < len(owner):
                last = owner[min(b, len(owner)) - 1]
    texts = [''.join(x).strip() for x in out]
    if not spaces:
        return texts

    def space_after(k):
        e = last_pos[k]
        return e >= 0 and e + 1 < len(r) and r[e + 1] == ' '

    return [(t, space_after(k)) for k, t in enumerate(texts)]
