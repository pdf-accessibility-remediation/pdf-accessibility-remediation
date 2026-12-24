"""cjkocr.py: CJK OCR checks and AI page readings matched to OCR lines (#119). Local only: no model, no network.

    cjkocr.score(ref, got)                -> {ref, ocr, matched, edits}: CJK characters only (the measure of #119)
    cjkocr.align_page(lines, reading)     -> (readings {line index: text}, unused AI lines, matched share)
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
import re, difflib, collections, unicodedata, hashlib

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
CJK_WORD = re.compile(r'[\u3000-\u303f\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af\uff00-\uffef\u1100-\u11ff\u3130-\u318f\U00020000-\U0003134F]')

def keeps_print(word, reading, line=None):
    """Review 10 F4 + review 12 F15: may a CJK page reading replace this OCR word? Only its CJK characters may change:
    the characters outside CJK_WORD (Latin letters, digits, quotes) must be the same on both sides ("“Tang唐”" read
    '"Tang唐"', "首都3" read "首都", "「Ran」" read "「ラン」": the OCR word is kept). One exception: an OCR word with no
    CJK at all whose letters were noise for CJK the OCR missed ("MEE" read "博物館과"): its letters may go, its digits
    and marks stay, except when those letters are an English word (langcands.in_english) or also appear as a word in
    the reading line itself ("Ming 明" where OCR missed 明: Ming stays)."""
    a, b = CJK_WORD.sub('', word), CJK_WORD.sub('', reading)
    if a == b: return True
    if CJK_WORD.search(word) or b != re.sub(r'[^\W\d_]', '', a): return False
    parts = re.findall(r"[^\W\d_]+(?:[-'ʻ’][^\W\d_]+)*", a)
    if not parts: return False
    from lib import langcands
    if all(langcands.in_english(p) for p in parts): return False
    if line is not None:
        line_words = {m.group(0).casefold() for m in re.finditer(r"[^\W\d_]+(?:[-'ʻ’][^\W\d_]+)*", CJK_WORD.sub(' ', line))}
        if any(p.casefold() in line_words for p in parts): return False
    return True
MARKS = re.compile(r'[0-9%‰$£¥€₩₫§¶©®°†‡*=+×÷<>≤≥]')          # numbers and signs a printed page can hold beside CJK text
def may_be_printed(word, by, reading):
    """#227: could this OCR word, replaced by `by` or taken out, be something the page prints and the AI left out? True for a Latin
    word of three letters or more, one with a marked letter, a capital with a period (an initial) or a number or sign, when neither
    `by` nor `reading` (the reading's text at this place) holds it; and for CJK taken out with nothing of it left there. A sort
    order for the person who compares the list with the page: every word is listed, and nothing is decided by it."""
    there = unicodedata.normalize('NFKC', f'{by} {reading}').casefold(); w = unicodedata.normalize('NFKC', word)      # NFKC: full-width digits and letters are digits and letters
    for p in re.findall(r"[^\W\d_]+(?:[-'ʻ’][^\W\d_]+)*\.?", CJK_WORD.sub(' ', w)):
        bare = p.rstrip('.')
        if (len(bare) >= 3 or any(ord(c) > 127 for c in bare) or (p.endswith('.') and bare[:1].isupper())) and bare.casefold() not in there: return True
    if any(c not in there for c in MARKS.findall(w)): return True
    han = letters(w); return not by and len(han) >= 2 and not any(c in there for c in han)

ACCEPT = 0.2          # similarity a Tesseract line and an AI line need to be paired (order is kept: a skip costs nothing).
                      # Measured: 0.5 left Hanja lines Tesseract read as junk unpaired (Korean with Hanja 92.5% read);
                      # 0.2 read 99.7% there and 98.4% overall, with no wrong pairing found
MATCH_MIN = 0.7       # share of a page's text lines that must be paired for its reading to be attached line by line;
                      # below it the page (a map, a newspaper, lines Tesseract never found) is a draft for a person.
                      # Measured: 0.57–0.79 on the four map and chart pages, 0.82–1.0 on the text pages
GAP_MAX = 3            # unpaired lines filled by order between two pairs (equal counts on both sides only)
RUBY_HEIGHT, RUBY_KANA = 0.7, 0.8   # furigana: under 0.7 of the page's median line height, 80%+ of its letters kana

def lev(a, b):
    """Edit distance (insertions, deletions, substitutions)."""
    if len(a) < len(b): a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1): cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]

def score(ref, got):
    """The test set's measure, CJK characters only: matched (in order), edits, and both lengths. read = matched / ref,
    invented = (ocr - matched) / ocr, CER = edits / ref."""
    r, o = ''.join(CJK.findall(ref or '')), ''.join(CJK.findall(got or ''))
    m = sum(b.size for b in difflib.SequenceMatcher(None, r, o, autojunk=False).get_matching_blocks())
    return {'ref': len(r), 'ocr': len(o), 'matched': m, 'edits': lev(r, o)}

def norm(t): return ''.join(c for c in (t or '').lower() if c.isalnum())

def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b: return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()

def align_page(lines, reading, accept=ACCEPT, where=None):
    """lines: the OCR's lines in reading order (strings); reading: the AI's text, one printed line per line. A monotone
    alignment of the two sequences, each pair scored by sim (pairs under accept never made; a skip on either side costs
    nothing), so the order of lines is kept. Returns (readings {line index: AI line}, the AI lines left unused, the share
    of the OCR's text lines that were paired). where: a dict that gets {line index: the AI line's number in the reading}."""
    ai = [x.strip() for x in (reading or '').split('\n') if norm(x)]
    n, m = len(lines), len(ai)
    S = [[0.0] * (m + 1) for _ in range(n + 1)]; B = [[None] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best, how = S[i - 1][j], 'up'
            if S[i][j - 1] > best: best, how = S[i][j - 1], 'left'
            s = sim(lines[i - 1], ai[j - 1])
            if s >= accept and S[i - 1][j - 1] + s > best: best, how = S[i - 1][j - 1] + s, 'diag'
            S[i][j], B[i][j] = best, how
    i, j, read, used = n, m, {}, set()
    while i > 0 and j > 0:
        h = B[i][j]
        if h == 'diag': read[i - 1] = ai[j - 1]; used.add(j - 1); i -= 1; j -= 1
        elif h == 'up': i -= 1
        else: j -= 1
    # gaps (#119): between two paired lines (or a page edge and a paired line), the same number of unpaired text lines on
    # both sides, at most GAP_MAX, are the same printed lines in the same order: a line the OCR read as junk (mostly Latin
    # noise, too unlike its reading to pair on its own) still gets its reading. Unequal gaps stay unpaired.
    idx = _pairs(read, ai, used)
    bounds = [(-1, -1)] + idx + [(n, m)]
    for (i0, j0), (i1, j1) in zip(bounds, bounds[1:]):
        gi = [k for k in range(i0 + 1, i1) if norm(lines[k])]; gj = [k for k in range(j0 + 1, j1)]
        if gi and len(gi) == len(gj) <= GAP_MAX and (i0 >= 0 or i1 < n):          # never a page with no anchor at all
            for k, j in zip(gi, gj): read[k] = ai[j]; used.add(j)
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
        j = next(j for j in free if ai[j] == read[i]); free.remove(j); out.append((i, j))
    return out

def letters(t):
    """The Chinese, Japanese and Korean characters of a text, in order (the middle dot between katakana is no letter)."""
    return ''.join(c for c in CJK.findall(t or '') if c.isalnum())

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
        if not stays or keeps_print(word, new[k], line=line): continue
        for j, without in ((k - 1, str.removesuffix), (k + 1, str.removeprefix)):
            if not 0 <= j < len(new) or not keeps_print(words[j], new[j], line=line): continue
            t = without(new[j], stays)
            if t == new[j] or len(letters(t)) < len(letters(words[j])): continue
            shorter = new[:j] + [t if letters(t) else words[j]] + new[j + 1:]                    # ")" read "園)" beside a printed 園: ")" again
            if _errors(words, shorter, line) <= _errors(words, new, line): new = shorter; break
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
    lines = (reading or '').split('\n'); pool = [x for x in map(letters, rest) if x]; gone = []        # gone: [line number, missing piece, a whole line]
    for n, line in enumerate(lines):
        a = letters(line)
        if not a:
            if letters(paired.get(n)): pool.append(letters(paired[n]))     # none in the reading's line (a page number), but its OCR line kept some
            continue
        if n not in paired: gone.append([n, a, True]); continue
        b = letters(paired[n]); i = j = 0
        for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
            if a[i:m.a]: gone.append([n, a[i:m.a], False])
            if b[j:m.b]: pool.append(b[j:m.b])
            i, j = m.a + m.size, m.b + m.size
    left = collections.defaultdict(str)
    for n, piece, whole in gone:
        if whole and piece in pool: pool.remove(piece); continue
        todo, keep = [(0, piece)], []
        while todo:
            at, p = todo.pop()
            best = max(((difflib.SequenceMatcher(None, p, t, autojunk=False).find_longest_match(0, len(p), 0, len(t)), k) for k, t in enumerate(pool)),
                       key=lambda x: x[0].size, default=None)
            if best is None or best[0].size < 2: keep.append((at, p)); continue
            m, k = best; t = pool.pop(k)
            pool += [x for x in (t[:m.b], t[m.b + m.size:]) if x]
            todo += [(at + s, x) for s, x in ((0, p[:m.a]), (m.a + m.size, p[m.a + m.size:])) if x]
        left[n] += ''.join(p for _, p in sorted(keep))
    out = [{'n': n, 'line': lines[n], 'chars': c} for n, c in sorted(left.items()) if c]
    return len(letters(reading)), sum(len(x['chars']) for x in out), out

def is_ruby(text, height, median):
    """Furigana cut out as its own line: shorter than RUBY_HEIGHT of the page's median line height, and RUBY_KANA or
    more of its letters kana. Judged on the OCR's own text, never an AI reading."""
    letters = [c for c in (text or '') if c.isalpha()]
    return bool(letters) and bool(median) and height < RUBY_HEIGHT * median and sum(1 for c in letters if KANA.match(c)) >= RUBY_KANA * len(letters)

REFUSAL = re.compile(
    r"(?i)\b(?:i can(?:'|no)t|i (?:am|'m) (?:not able|unable)|cannot (?:transcribe|reproduce|help)"
    r"|copyrighted\s+(?:material|text|content|work|book|image|page)|copyright\s+(?:law|restrictions?|policy|protection|issues?)"
    r"|(?:protected\s+by|under|subject\s+to)\s+copyright)\b")
def refused(reading, ocr_text=''):
    """A refusal instead of the page's text (Sonnet 5.5 refused one test page as copyrighted, the same page on every
    run): refusal wording, and the reading holds no CJK although the OCR found some. Never used as a reading."""
    t = reading or ''
    if not t.strip(): return True
    return bool(REFUSAL.search(t[:400])) and (not CJK.search(t) or bool(CJK.search(ocr_text or '')) and len(CJK.findall(t)) < 0.2 * len(CJK.findall(ocr_text)))

def split_line(words, reading, spaces=False):
    """words: the OCR words of one line, in order (strings); reading: the line's AI reading. One reading per word, so each
    word's hidden text can be respelled where it sits. When the reading has as many space-separated words as the OCR line
    (Korean, mixed CJK and Latin), they map one to one. Otherwise the characters are aligned (difflib): each OCR word takes
    the reading characters aligned to its own; characters the OCR dropped go to the word before them, or, when they start
    a word of the reading (a space before them), to the word after.
    spaces: return [(text, space after)] instead, space after true where the reading has a space after that word's part
    (so two OCR boxes of one printed word are written without a space between them)."""
    if not words: return []
    r = (reading or '').strip()
    toks = r.split()
    if len(toks) == len(words): return [(t, k < len(toks) - 1) for k, t in enumerate(toks)] if spaces else toks
    ocr = ''.join(words); owner = []
    for k, w in enumerate(words): owner += [k] * len(w)
    out = [[] for _ in words]; last_pos = [-1] * len(words)
    sm = difflib.SequenceMatcher(None, ocr, r, autojunk=False); last = 0
    for tag, a, b, c, d in sm.get_opcodes():
        if tag == 'equal' or tag == 'replace':
            for x in range(d - c):
                src = a + min(x, max(0, b - a - 1)) if b > a else max(0, a - 1)
                k = owner[src] if src < len(owner) else last; last = k
                if r[c + x] != ' ': out[k].append(r[c + x]); last_pos[k] = max(last_pos[k], c + x)      # a space separates, never belongs
        elif tag == 'insert':
            k = owner[a] if a < len(owner) and (a == 0 or (c > 0 and r[c - 1] == ' ')) else owner[a - 1] if a > 0 else 0
            for x in range(c, d):
                if r[x] != ' ': out[k].append(r[x]); last_pos[k] = max(last_pos[k], x)
            last = k
        else:                                         # delete: the OCR has characters the reading doesn't
            if a < len(owner): last = owner[min(b, len(owner)) - 1]
    texts = [''.join(x).strip() for x in out]
    if not spaces: return texts
    def space_after(k):
        e = last_pos[k]
        return e >= 0 and e + 1 < len(r) and r[e + 1] == ' '
    return [(t, space_after(k)) for k, t in enumerate(texts)]
