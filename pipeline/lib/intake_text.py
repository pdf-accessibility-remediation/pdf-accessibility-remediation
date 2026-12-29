"""intake_text.py: what intake.py measures in a page's text, from strings and Tesseract's word tables only (checklist 1.2, 3.1, 3.6, 3.7).

    norm(t), cer(ocr, layer), bag_diff(ocr, layer)    the text-layer test: how far OCR and the text layer are apart
    marked_letters / marked_vowels / word_vowels      letters with diacritics, which OCR or an old OCR layer may lack
    textlike(text), junk_stats(text)                  whether OCR text reads as words
    cjk_probe_tsv(tsv), cjk_script(p), cjk_page()     what Tesseract's Chinese, Japanese and Korean packs read on a page image
    text_scope(), text_layer_note()                   which of the two text tests speaks for the book, and what a person is told

No file is opened, no tool started and no setting read here.
"""

import collections, difflib, re, statistics, unicodedata

from lib import reread

# Checklist 1.2 thresholds on the book score (starting point; tune on real scores)
CER_OK, CER_BAD = 0.05, 0.15
# Fewer scored pages than this: "not enough pages scored" (CHECK)
MIN_SCORED = 5
# OCR text on an image-only page is kept only above both
TEXTLIKE_WORDS, TEXTLIKE_SHARE = 15, 0.6

# Before OCR (and on existing OCR layers), each probed page is rendered at intake's OCR_DPI (300) and read once with the CJK packs
#   (--psm 3 tsv): clean CJK letters at 80%+ confidence (pure-CJK token, h >= 14 px, aspect 0.35-2.5, excluding ・/ー/iteration
#   marks); all CJK chars at 60%+ give the median confidence (CJK_PROBE_MED_CONF) and the Tier-2 CHECK.
CJK_PROBE_MIN, CJK_PROBE_CONF = 10, 80
CJK_PROBE_WEAK_CONF = 60
CJK_PROBE_MIN_H, CJK_PROBE_ASP = 14, (0.35, 2.5)
#   Strong CJK page (intake.cjk_page_strong): >= 10 clean CJK letters with >= 20 different, or >= 10 different at >= 50% share
#   (short pages & repetitive drills: zh-bridges p38 13/25=0.52),
CJK_PROBE_DISTINCT = 20
CJK_PROBE_SHORT, CJK_PROBE_SHARE = 10, 0.50
#   or repetitive high-conf page (40+ clean, 12+ diff, 30+ on lines, med>=85)
CJK_PROBE_REP_MIN, CJK_PROBE_REP_DISTINCT, CJK_PROBE_REP_LINE, CJK_PROBE_REP_CONF = 40, 12, 30, 85.0
#   AND median conf >= 75.0 (handwriting/maps/woven photos: 71.6-74.6) AND >= 6 clean chars on lines with >= 2 clean chars
#   (scattered map/chart specks: 0-4).
CJK_PROBE_MED_CONF, CJK_PROBE_LINE_CHARS = 75.0, 6
#   Weak trigger for _vert: cd >= 3 or n60 >= 5 (horizontal Tesseract can read vertical CJK mostly at conf 60-79; _vert stays
#   gated by cjk_page_strong + med60 >= 85).
CJK_PROBE_WEAK_DISTINCT, CJK_PROBE_WEAK_N60 = 3, 5
#   Calibrated (#121, #154, #120; runs/154-intake-checks/tsv_154.json, tsv_120.json):
#   - #121 M3 (6 false, 22 real) + M2 (2 false picture-like Cost 22 p35, Cost 40 p41; 8 real): 0/10 false, 22/22 M3 real
#     and 7/8 M2 real stop (Cost 23 p81 calligraphy plate 8/8 -> Tier-2 CHECK; Cost 23 stops on p366 30/28);
#   - #154 77 survey stops (17 false, 60 real): 0/17 false stop (all go on with Tier-2 CHECK), 58/60 real stop + 2/60 CHECK (0 missed);
#   - #120 6 Latin scans + ko-prof p36 (13 false pages): 0/13 stop; 10/10 CJK/mixed books stop (vertical JA gets _vert hint).

# Katakana middle dot, prolonged sound mark, iteration marks: Tesseract reads dashes/lines as these
CJK_NOISE = frozenset('・ーヽヾゝゞゟヿ゠')
# review 08 §3 C: kana (or Hangul) read as at least this share of a page's clean CJK letters, and at least this many, name the
#   script; a few kana in Chinese text are Tesseract's misreadings (ロ for 口), never Japanese
SCRIPT_SHARE, SCRIPT_MIN = 0.2, 10
JUNK_SYMBOLS = set('#@®©&§¶|\\^~{}<>¤¢£¥€°±×÷=+*_™')

# White space and the invisible marks PDFium adds to page text (U+FFFE at a line-end hyphen, U+200B): only these are left out when
#   text outside the page is counted
INVISIBLE = re.compile('\\s|[\x00-\x1f\x7f-\x9f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff\ufffe\uffff]')
# Digital text only on the first pages: a cover added in front of a scanned book
FRONT_DIGITAL = 2
QUOTES = str.maketrans(
    {
        '‘': "'",
        '’': "'",
        '‚': "'",
        '‛': "'",
        '“': '"',
        '”': '"',
        '„': '"',
        '–': '-',
        '—': '-',
        '−': '-',
        '\u2010': '-',
        '\u2011': '-',
        '\u00a0': ' ',
        '\u00ad': '',
    }
)
WORDLIKE = re.compile(r'^[^\W\d_]{2,}$')


# ------------------------------------------------------------------ scripts and characters
def scripts(text: str) -> collections.Counter:
    c = collections.Counter()
    for ch in text:
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF:
            c['kana'] += 1
        elif 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
            c['hangul'] += 1
        elif 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF:
            c['han'] += 1
        elif ch.isalpha() and o < 0x250 or 0x1E00 <= o <= 0x1EFF:
            c['latin'] += 1
        elif 0xE000 <= o <= 0xF8FF:
            c['private_use'] += 1
        elif ch.isalpha():
            c['other'] += 1
    return c


def is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF
        or 0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xAC00 <= o <= 0xD7AF
        or 0xFF00 <= o <= 0xFFEF
    )


def cjk_char(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3040 <= o <= 0x30FF
        or 0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0xAC00 <= o <= 0xD7AF
        or 0xF900 <= o <= 0xFAFF
    )


def cjk_letter(ch: str) -> bool:
    """A CJK character excluding katakana punctuation/prolongation/iteration marks (・ーヽヾゝゞゟヿ゠) that Tesseract misreads from rules/dashes."""
    return cjk_char(ch) and ch not in CJK_NOISE


def math_symbols(t: str) -> int:
    """Math symbols (Unicode Sm, apart from + = < > | ~ ¬ and arrows, which glosses use: dakine's →), Greek letters and
    math alphanumerics in a text."""
    return sum(
        1
        for ch in t
        if unicodedata.category(ch) == 'Sm'
        and ch not in '+=<>|~¬'
        and not 0x2190 <= ord(ch) <= 0x21FF
        or 0x370 <= ord(ch) <= 0x3FF
        or 0x1D400 <= ord(ch) <= 0x1D7FF
    )


# ------------------------------------------------------------------ OCR against the text layer (1.2)
def norm(t: str) -> str:
    t = unicodedata.normalize('NFKC', t).translate(QUOTES)
    # a word hyphenated at a line end counts once
    t = re.sub(r'-\s*\n\s*', '', t)
    # OCR never reads fill-in rules
    return ''.join(ch for ch in t.lower() if not ch.isspace() and not is_cjk(ch) and ch != '_')


def norm_cjk(t: str) -> str:
    """norm() with CJK characters kept: for comparing CJK OCR layers."""
    t = unicodedata.normalize('NFKC', t).translate(QUOTES)
    t = re.sub(r'-\s*\n\s*', '', t)
    return ''.join(ch for ch in t.lower() if not ch.isspace() and ch != '_')


def marked_letters(t: str) -> int:
    """Letters carrying a diacritic (tone marks, accents, breves: anything that decomposes with a combining mark)."""
    return sum(
        1 for ch in t if ch.isalpha() and any(unicodedata.combining(c) for c in unicodedata.normalize('NFD', ch))
    )


def strip_marks(t: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', t) if not unicodedata.combining(c))


def marked_vowels(t: str) -> int:
    """Vowels carrying a mark (ö ŏ ù ā …): what romanized and accented text has, and stray OCR marks rarely are."""
    return sum(
        1
        for ch in t
        if ch.isalpha()
        and unicodedata.normalize('NFD', ch)[0].lower() in 'aeiouy'
        and any(unicodedata.combining(c) for c in unicodedata.normalize('NFD', ch))
    )


def word_vowels(t: str) -> int:
    """The marked vowels that stand in ordinary words: 3 letters or more, in small letters, capitals or one capital first (#227). Math read as
    letters ("mè", "iôK") has few of them."""
    n = 0
    for w in re.findall(r'[^\W\d_]{3,}', unicodedata.normalize('NFC', t)):
        # the ʻokina has no case: ʻŌhiʻa is one capital first
        b = ''.join(ch for ch in w if unicodedata.category(ch) != 'Lm')
        if b.isupper() or b[1:].islower():
            n += marked_vowels(w)
    return n


def cer(ocr: str, layer: str) -> float:
    """Edits needed to turn the OCR text into the text layer, per OCR character (difflib alignment)."""
    sm = difflib.SequenceMatcher(None, ocr, layer, autojunk=False)
    edits = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != 'equal')
    return edits / max(len(ocr), 1)


def bag_diff(ocr: str, layer: str) -> float:
    """Same characters in any order (the any-order error rate): tells a reading-order difference from wrong characters."""
    a, b = collections.Counter(ocr), collections.Counter(layer)
    return sum(((a - b) + (b - a)).values()) / max(len(ocr), 1)


def moved_fragments(a: str, b: str, n: int = 5) -> list[str]:
    """Up to n stretches of text that sit elsewhere in b than in a (white space removed), each at most 60 characters."""
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ('delete', 'replace') and a[i1:i2] not in out:
            out.append(a[i1:i2])
    return [f[:60] for f in out[:n]]


def text_scope(text_pages: list[int], ocrl: list[int], ol: dict | None) -> dict:
    """Which of the two text tests speaks for the book (#227): {'digital_pages', 'scanned_pages', 'front': the digital pages when they
    are only a cover or title page before a scanned book, 'body': 'scanned' | 'digital', 'body_scored': sample pages compared}. body is
    'scanned' only when every digital page is one of the first FRONT_DIGITAL pages: one digital chapter keeps the digital test's word."""
    sc = set(ocrl)
    dig = [p for p in text_pages if p not in sc]
    scanned = bool(sc) and all(p <= FRONT_DIGITAL for p in dig)
    return {
        'digital_pages': len(dig),
        'scanned_pages': len(sc),
        'front': dig if scanned else [],
        'body': 'scanned' if scanned else 'digital',
        **({'body_scored': (ol or {}).get('scored') or 0} if scanned else {}),
    }


def text_layer_note(tt: dict, ol: dict | None) -> tuple[str, bool] | None:
    """(words, check) about a digital-text test that scored too few pages, or None. Over a scanned book that test only sees the
    cover (all 405 surveyed books), so the scanned pages' own test decides: agreement is a note that claims no more than it
    showed; too few pages compared is a CHECK; a doubtful, unusable or unscored layer already has its own CHECK (OCR layer …)."""
    if tt.get('verdict') != 'not enough pages scored':
        return None
    s = tt.get('scope') or {}
    n = tt.get('scored') or 0
    m = s.get('body_scored') or 0
    few = lambda k: f'only {k} sample page{"s" if k != 1 else ""} could be scored (fewer than {MIN_SCORED})'
    if s.get('body') != 'scanned':
        return (
            f'{few(n)}: the {"digital text" if s.get("scanned_pages") else "text layer"} was not tested enough; a person should compare a few pages by eye',
            True,
        )
    if (ol or {}).get('verdict') != 'usable':
        return None
    if m < MIN_SCORED:
        return (
            f'{few(m)} on the scanned pages: their existing OCR text was not tested enough; a person should compare a few pages by eye',
            True,
        )
    front = s.get('front') or []
    return (
        f'the existing OCR text of the scanned pages closely matches a second machine reading on {m} sample pages. Two machines can make the '
        'same mistake, and no person has read it'
        + (
            f'. The digital page{"s" if len(front) > 1 else ""} in front (PDF {", ".join(map(str, front))}) '
            f'{"were" if len(front) > 1 else "was"} not tested'
            if front and not n
            else ''
        ),
        False,
    )


# ------------------------------------------------------------------ does OCR text read as words?
def textlike(text: str) -> tuple[bool, int, int]:
    toks = [t.strip('.,;:!?()[]"\'') for t in text.split()]
    toks = [t for t in toks if t]
    good = [t for t in toks if WORDLIKE.match(t) and re.search(r'[aeiouyAEIOUY]', t) or any(is_cjk(c) for c in t)]
    return len(good) >= TEXTLIKE_WORDS and len(good) / max(len(toks), 1) >= TEXTLIKE_SHARE, len(good), len(toks)


def junk_stats(text: str) -> dict:
    """Share of OCR tokens that look like junk: a symbol from JUNK_SYMBOLS, capitals with no vowel ("MBH"), or letters and
    digits mixed ("f7") other than ordinals; CJK tokens and plain numbers are fine."""
    toks = [t.strip('.,;:!?()[]"\'’‘“”-–—') for t in text.split()]
    toks = [t for t in toks if t]
    bad = []
    for t in toks:
        if any(cjk_char(c) for c in t):
            continue
        letters = re.sub(r'[^A-Za-z]', '', t)
        if (
            any(c in JUNK_SYMBOLS for c in t)
            or (t.isupper() and len(letters) >= 2 and not re.search(r'[AEIOUY]', letters))
            or (letters and re.search(r'\d', t) and not re.fullmatch(r'\d+(st|nd|rd|th|s)|\d+[a-z]', t))
        ):
            bad.append(t)
    return {'share': round(len(bad) / max(len(toks), 1), 3), 'junk': len(bad), 'tokens': len(toks), 'examples': bad[:8]}


# ------------------------------------------------------------------ what the CJK packs read on a page image
def cjk_probe_tsv(stdout: str) -> dict:
    """Parse Tesseract `--psm 3 tsv` output from a page image rendered at OCR_DPI (300 dpi: h >= CJK_PROBE_MIN_H px assumes
    300 dpi, ~3.4 pt). Returns {'n60', 'd60', 'med60', 'cn', 'cd', 'ln2', 'read'}:
      read: the letters and digits of any script at conf >= CJK_PROBE_WEAK_CONF (60);
      n60, d60, med60: all CJK characters at conf >= CJK_PROBE_WEAK_CONF (60) and their median confidence;
      cn, cd: clean CJK letters at conf >= CJK_PROBE_CONF (80) in pure-CJK tokens (no ASCII letters) with glyph height
              >= 14 px and per-character width/height in [0.35, 2.5];
      ln2: clean CJK letters sitting on TSV lines with at least 2 clean CJK letters.
    With 'apart': {'cn', 'cd', 'n60'}, the same counts without a single kana between Latin letters (reread.lone_kana), when the page
    has one. Only the comparison after a new reading uses it: the triage and the CJK stop keep the full counts."""
    import csv, io

    c60, confs60, clean = [], [], []
    apart60, apart = [], []
    read = 0
    by_line = collections.defaultdict(list)
    lo_asp, hi_asp = CJK_PROBE_ASP
    rows = list(csv.DictReader(io.StringIO(stdout or ''), delimiter='\t', quoting=csv.QUOTE_NONE))
    lone = reread.lone_kana(rows)
    for i, w in enumerate(rows):
        txt = (w.get('text') or '').strip()
        if not txt:
            continue
        try:
            conf = float(w.get('conf') or -1)
        except ValueError:
            continue
        if conf < CJK_PROBE_WEAK_CONF:
            continue
        cj60 = [ch for ch in txt if cjk_char(ch)]
        read += sum(ch.isalnum() for ch in txt)
        if cj60:
            c60.extend(cj60)
            confs60.extend([conf] * len(cj60))
            if i not in lone:
                apart60.extend(cj60)
        if conf < CJK_PROBE_CONF:
            continue
        cj = [ch for ch in txt if cjk_letter(ch)]
        if not cj or any(ch.isascii() and ch.isalpha() for ch in txt):
            continue
        try:
            bw, bh = int(w.get('width') or 0), int(w.get('height') or 0)
            blk, par, ln = int(w.get('block_num') or 0), int(w.get('par_num') or 0), int(w.get('line_num') or 0)
        except ValueError:
            continue
        if bh >= CJK_PROBE_MIN_H and lo_asp <= (bw / max(len(txt), 1)) / bh <= hi_asp:
            clean.extend(cj)
            by_line[(blk, par, ln)].extend(cj)
            if i not in lone:
                apart.extend(cj)
    # review 08 §3 C: which CJK script the clean letters are in (cjk_script below)
    sc = scripts(''.join(clean))
    return {
        'n60': len(c60),
        'd60': len(set(c60)),
        'med60': round(statistics.median(confs60), 1) if confs60 else 0.0,
        'cn': len(clean),
        'cd': len(set(clean)),
        'ln2': sum(len(v) for v in by_line.values() if len(v) >= 2),
        'read': read,
        'kana': sc.get('kana', 0),
        'hangul': sc.get('hangul', 0),
        'han': sc.get('han', 0),
        **({'apart': {'cn': len(apart), 'cd': len(set(apart)), 'n60': len(apart60)}} if lone else {}),
    }


def cjk_script(p: dict | None) -> str | None:
    """The CJK script a probe read on a page: 'kana' (Japanese), 'hangul' (Korean), 'han' (Han characters only: Chinese
    or Japanese), or None (no clean CJK letters, or a probe made before the counts were kept)."""
    if not isinstance(p, dict) or 'kana' not in p:
        return None
    cn = max(p.get('cn') or 0, 1)
    for k in ('kana', 'hangul'):
        if p[k] >= SCRIPT_MIN and p[k] >= SCRIPT_SHARE * cn:
            return k
    return 'han' if p.get('han') else None


def cjk_page(n: int, nd: int) -> bool:
    """Legacy / Tier-2 CJK page floor (#121, #154): 10+ CJK characters at 60%+ with 20+ different, or 10+ different that are
    60%+ of those read. Used as Tier-2 non-blocking CHECK when intake.cjk_page_strong() does not fire."""
    return n >= CJK_PROBE_MIN and (nd >= CJK_PROBE_DISTINCT or nd >= CJK_PROBE_SHORT and nd / n >= 0.6)
