"""langfilter.py: local language-candidate filters and book-level dictionary rule (#162).
Pure Python (stdlib + lib/langcands, lib/langtag, lib/dictlayout): no GNfinder, no new packages, no network.

    langfilter.filter_forms(fs, words, digest=None, run_dir=None, pdf_path=None,
                            dict_scope=None, dict_lang=None, dict_brackets_ai='auto',
                            enabled=True) -> Result dict

Filters applied in order to Latin-script, non-existing candidate forms (non-Latin scripts and
existing publisher /Lang tags are NEVER excluded or covered by the dictionary rule):
  1. Scientific names (group a):
     - Always-on strict rules (ASCII-only): higher-taxon suffixes, italic/author-followed binomials,
       abbreviated genus + italic epithet, words after var./subsp./f., italic genus before epithet.
     - Catalog/flora extended rules, gated by taxonomic density:
       (strict_a >= 50 and strict_a / total >= 0.03) or (strict_a >= 20 and strict_a / total >= 0.10).
  2. Proper names (group b): KEPT in candidates (not excluded locally) so Hawaiian/Pacific place and
     personal names can be tagged.
  3. Clear OCR fragments and garbles (c1–c4):
     - c1: digits inside a Latin form (trade-off: glued homograph numbers like "kumu-i1" also match).
     - c2: stray symbols — allows Unicode letters/combining marks, ASCII space ' ' (H1: keeps multi-word
       Hawaiian/Palauan/romanized phrases), apostrophes/'okina, ASCII & Unicode hyphens (- ‐ ‑), and
       interior dots (. ·) between letters/apostrophes.
     - c3: impossible Latin runs (3+ identical base letters, 4+ letters with no vowel, consonant run
       exceeding the book's 99.5th-percentile repeated-word limit, floor 4).
     - c4: clear pieces — 1-letter Latin stray, leading/trailing hyphen, or unjoined line-end hyphenated
       half. (Does NOT use `not p['whole']`, which falsely drops words in normal tagged paragraphs.)
  4. Pronunciation respellings after entry words (DR-04 (...) / DR-12 [...]):
     - Book-level density gate: >= 100 forms AND >= 3% of forms on the dominant pre-POS delimiter.
     - Leaves post-POS square-bracket cognates (DR-08) untouched.
  5. Suspected OCR misreads (c5, NOT sent to AI; listed separately for a person):
     - OCR/scanned books only (M2: intake.ocr.pages_with_ocr_text OR intake.ocr_layer_test OR digest scan signals).
     - Forms seen <= 2 times with a mid-word capital [a-z][A-Z] (excluding Mc/Mac) OR >= 3 unseen letter
       bigrams when the book has a large single-language reference corpus (len(ref) >= 500).
  6. Book-level Dictionary Language Rule (two scopes: 'entries' default, 'headwords' optional, 'off'):
     - Detects bilingual dictionaries/wordbooks/verb handbooks and suggests an unambiguous target language
       from title/front matter (hint only, never auto-confirmed).
     - Automatic exception guards keep non-Latin scripts, existing tags, italic_english, systematic
       post-POS [...] cognates (DR-08), and explicit third-language etymologies in the AI queue.
     - Unconfirmed dictionary forms always carry `tag: False` (fail-closed, H3) until confirmed on the review page.
"""
import os, re, json, random, hashlib, unicodedata, collections
from lib import langcands, langtag, langreq

RULE = 'dictionary'
SCOPES = ('entries', 'headwords', 'off')
APOS = "'’ʻ‘ʼ`"
HYPHEN_CHARS = '-\u2010\u2011'          # ASCII '-', Unicode hyphen '‐', non-breaking hyphen '‑' (H1)
INTERIOR_DOTS = '.\u00b7'               # ASCII '.' and middle dot '·' (H1: Hawaiian headword syllable dots)

LAT_END = re.compile(
    r'(us|um|is|ii|ae|ensis|ense|ica|icus|icum|ana|anus|inus|ella|ellus|ata|atus|ulus|ula|ulum|oides|'
    r'idae|inae|ini|oidea|aceae|ales|iformis|alis|ilis|ianus|orum|arum|iae|ia|ium|ides|osa|osus|osum|'
    r'ina|ineus|eus|eum|ea|oda|ida|ota|a|i|e|o)$'
)
LAT_STRONG = re.compile(
    r'(us|um|is|ii|ae|ensis|ense|ica|icus|icum|ana|anus|inus|ella|ellus|ata|atus|ulus|ula|ulum|oides|'
    r'idae|inae|ini|oidea|aceae|ales|iformis|alis|ilis|ianus|orum|arum|iae|ia|ium|ides|osa|osus|osum|'
    r'ina|ineus|eus|eum|oda|ota)$'
)
TAXON_END = re.compile(r'^[a-z]{3,}(idae|inae|oidea|aceae|oideae|ineae|iformes)$')
YEAR = re.compile(r'^[\(\[]?1[5-9]\d\d[a-z]?[\]\)]?[,.;:)]*$|^[\(\[]?20[0-2]\d[\]\)]?[,.;:)]*$')
CAPW = re.compile(r"^[\(\[*]?[A-Z][A-Za-z'’\-]+[.,;:)\]]*$")
GENUS = re.compile(r'^[\(\[*]?[A-Z][a-z]{3,}$')
ABBGEN = re.compile(r'^[\(\[*]?[A-Z]\.$')
BAD_ABBGEN = {'N.', 'V.', 'S.', 'E.', 'W.', 'I.', 'A.', 'O.', 'U.', 'P.'}
VARS = {'var.', 'subsp.', 'ssp.', 'f.', 'forma', 'cv.', 'sect.', 'subg.', 'sp.', 'spp.', 'gen.'}
RANK_TOKS = VARS | {'var', 'subsp', 'ssp', 'sect', 'subg'}
PROSE_STOP = {
    'the', 'and', 'of', 'in', 'to', 'for', 'with', 'from', 'on', 'at', 'by', 'or', 'is', 'are', 'was', 'were',
    'like', 'into', 'over', 'under', 'near', 'about', 'after', 'before', 'between', 'through', 'during',
    'der', 'die', 'das', 'und', 'ein', 'eine', 'des', 'dem', 'den', 'von', 'zu', 'im', 'mit', 'aus', 'bei',
    'les', 'une', 'sur', 'dans', 'par', 'pour', 'avec', 'del', 'los', 'las', 'con', 'por', 'para',
    'ka', 'ke', 'na', 'he', 'ma', 'mai', 'me', 'ua', 'ng', 'ra', 'er', 'not', 'also', 'see', 'new', 'old',
}
OCR_LIG_RE = re.compile(
    r'([a-z])f\s+(o\s*ia|olia|olium|olius|ormis|orme|lora|lorus|lorum|lore|era|erus|erum|ida|idus|idum|ic[au]s?|ic[ae]|il[ie]s?|in[aeu]s?)\b'
)
GEN_TOK = re.compile(r'^[A-Z][a-z]{3,}$')
ABB_TOK = re.compile(r'^[A-Z]\.$')
EP_TOK = re.compile(r'^[a-z][a-z\-]{2,}$')
PAGE_NUM = re.compile(r'^[\dSlI]{1,4}[a-z]?[,.;]?$')
PART = {'de', 'van', 'von', 'du', 'da', 'le', 'la', 'der', 'den', 'di', 'del', 'd', 'dos', 'des', 'ter', 'af', 'zur', 'and', '&', 'et', 'in', 'ex'}
POS_RE = re.compile(
    r'^(n|v|vt|vi|vs|adj|adv|prep|conj|pron|num|int|interj|part|dem|mod|aux|art|pref|suf|'
    r'nvi|nvt|nvs|v\.t|v\.i|v\.s|v\.r\.s|v\.a\.s|v\.pf|n\.poss)\.?$',
    re.I,
)
VERB_TABLE_RE = re.compile(r'\b(Inf\.|Perf\.|Imperf\.|Cont\.|Rec\.|Indicative|Aptative|Causative)\b')
DICT_TITLE_RE = re.compile(r'\b(dictionary|wordbook|lexicon|vocabulary|glossary|verbs?|handbook\s+of\s+\w+\s+verbs?)\b', re.I)
ETYM_RE = re.compile(
    r'\b(PPN|PMP|POC|Tah\.|Sam\.|Maori|Māori|Japn?\.|Jp\.|Sp\.|Ger\.|Fr\.|Chin\.|Greek|Hebrew|Sanskrit|Latin)\b'
    r'|\[<\s*[A-Z]|\[[CJ]\s',
    re.I,
)
VOWELS = set('aeiouy')
NON_LATIN_PREFIX = ('cjk:', 'script:')

# Front-matter target-language matching: languages written in Latin script in bilingual dictionaries
# use their plain tag (mh, haw, pau, pon, tl) or -Latn when their main script is non-Latin (ryu -> ryu-Latn).
LATIN_ROMANIZE = {'ryu': 'ryu-Latn', 'ja': 'ja-Latn', 'zh': 'zh-Latn', 'ko': 'ko-Latn',
                  'sa': 'sa-Latn', 'pi': 'pi-Latn', 'bo': 'bo-Latn', 'hi': 'hi-Latn',
                  'ar': 'ar-Latn', 'el': 'el-Latn', 'grc': 'grc-Latn', 'yue': 'yue-Latn'}
SKIP_FRONT_LANGS = {'en', 'la', 'qaa'}


def _letters(s):
    return [c for c in s if unicodedata.category(c)[0] == 'L']


def _base(c):
    return unicodedata.normalize('NFD', c)[0].lower()


def _ascii_alpha_word(s):
    return bool(s) and all(('a' <= c <= 'z') or ('A' <= c <= 'Z') or c == '-' for c in s)


def _tok(words, p, off):
    a = words.get(str(p['page'])) or []
    if p.get('w0') is None or p.get('w1') is None:
        return ''
    i = (p['w0'] + off) if off < 0 else (p['w1'] + off)
    return a[i] if 0 <= i < len(a) else ''


def _window(words, p, before, after):
    a = words.get(str(p['page'])) or []
    if p.get('w0') is None or p.get('w1') is None:
        return []
    lo = max(0, p['w0'] - before)
    hi = min(len(a), p['w1'] + after + 1)
    return a[lo:hi]


def _consonant_run(s):
    b = [_base(c) for c in _letters(s)]
    m = c = 0
    for x in b:
        if x.isascii() and x.isalpha() and x not in VOWELS:
            c += 1
            if c > m:
                m = c
        else:
            c = 0
    return m


def _author_follow(p, words, cat):
    nx = [_tok(words, p, k) for k in range(1, 12)]
    k = 0
    while k < 2 and nx[k].lower().strip('.,') in PART and not CAPW.match(nx[k]):
        k += 1
    if not CAPW.match(nx[k]):
        return False
    r = nx[k + 1:]
    if any(YEAR.match(t) for t in r[:9]):
        return True
    return cat and any(CAPW.match(t) for t in r[:2]) and any(PAGE_NUM.match(t) and re.search(r'\d', t) for t in r[:4])


def _a_strict(p, words):
    f = p['form']
    if ' ' in f or not _ascii_alpha_word(f):
        return None
    pr1, nx1 = _tok(words, p, -1), _tok(words, p, 1)
    low = f[:1].islower()
    if TAXON_END.match(f.lower()):
        return 'higher-taxon'
    if low and len(f) >= 4 and LAT_STRONG.search(f) and GENUS.match(pr1) and (p.get('italic') or CAPW.match(nx1) or nx1.startswith(')')):
        return 'binomial'
    if low and len(f) >= 4 and LAT_END.search(f) and ABBGEN.match(pr1) and pr1.lstrip('([*') not in BAD_ABBGEN and p.get('italic'):
        return 'abbreviated genus'
    if low and len(f) >= 3 and pr1 in VARS:
        return 'infraspecific rank'
    if f[:1].isupper() and not f.isupper() and len(f) >= 4 and p.get('italic'):
        nx_clean = re.sub(r'[^\w]+$', '', nx1)
        if nx_clean[:1].islower() and len(nx_clean) >= 4 and _ascii_alpha_word(nx_clean) and LAT_STRONG.search(nx_clean):
            return 'genus before epithet'
    return None


def _join_ocr_splits(s):
    """Rejoin common OCR ligature/letter splits inside multi-word scientific binomials (catalog mode only)."""
    s = OCR_LIG_RE.sub(lambda m: m.group(1) + 'f' + m.group(2).replace(' ', ''), s)
    toks = s.split()
    out = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if len(t) == 1 and t.islower() and i + 1 < len(toks) and EP_TOK.match(toks[i + 1]) and LAT_STRONG.search(toks[i + 1]):
            out.append(t + toks[i + 1])
            i += 2
            continue
        if (len(t) == 2 and t[0].isupper() and t[1].islower() and i + 2 < len(toks)
                and toks[i + 1].islower() and len(toks[i + 1]) >= 2
                and EP_TOK.match(toks[i + 2]) and LAT_END.search(toks[i + 2])):
            out.append(t + toks[i + 1])
            i += 2
            continue
        if (i + 1 < len(toks) and len(toks[i + 1]) <= 2 and toks[i + 1].islower()
                and re.match(r'^[A-Za-z][a-z]{3,}$', t)
                and (LAT_STRONG.search(t + toks[i + 1]) or (t[0].isupper() and len(t) >= 5))):
            out.append(t + toks[i + 1])
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def _a_cat_multi(p):
    """Multi-word ASCII scientific binomials (and grown binomial lists) for catalog_mode ONLY (never _a_strict).
    Strictly excludes non-ASCII characters, apostrophes/'okina, and prose stop words."""
    f = p['form']
    if ' ' not in f or not f.isascii() or any(c in f for c in APOS):
        return None
    if not all(c.isalpha() or c in ' -.' for c in f):
        return None
    toks = _join_ocr_splits(f)
    if len(toks) < 2 or any(t.lower().rstrip('.') in PROSE_STOP for t in toks):
        return None
    strong_pairs = 0
    end_pairs = 0
    has_rank = False
    bad_low = 0
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in RANK_TOKS:
            has_rank = True
            i += 1
            continue
        is_gen = bool(GEN_TOK.match(t) or (ABB_TOK.match(t) and t not in BAD_ABBGEN))
        if is_gen and i + 1 < len(toks):
            nx = toks[i + 1]
            if EP_TOK.match(nx) and len(nx) >= 4 and not langcands.in_english(nx):
                if LAT_STRONG.search(nx) or TAXON_END.match(nx):
                    strong_pairs += 1
                    i += 2
                    continue
                if LAT_END.search(nx):
                    end_pairs += 1
                    i += 2
                    continue
        if EP_TOK.match(t):
            if not (LAT_STRONG.search(t) or TAXON_END.match(t) or (i > 0 and toks[i - 1] in RANK_TOKS)):
                bad_low += 1
        elif not GEN_TOK.match(t) and not ABB_TOK.match(t):
            return None
        i += 1
    if ((strong_pairs >= 1 or (end_pairs >= 1 and has_rank)) and bad_low == 0) or (strong_pairs >= 3 and bad_low <= 1):
        return 'multi-word binomial'
    return None


def _is_unjoined_rawhy(p, words):
    """True when the raw PDF token ends with a hyphen/soft-hyphen AND langcands did not rejoin it into p['form']."""
    if not _tok(words, p, 0).endswith(('-', '\u00ad')):
        return False
    txt = p.get('text')
    if txt and len(_letters(p.get('form') or '')) > len(_letters(txt)):
        return False
    return True


def _a_cat(p, words):
    r = _a_strict(p, words)
    if r:
        return r
    f = p['form']
    if ' ' in f:
        return _a_cat_multi(p)
    if any(c in f for c in APOS):
        return None
    pr1, nx1 = _tok(words, p, -1), _tok(words, p, 1)
    low = f[:1].islower()
    if low and len(f) >= 4 and LAT_STRONG.search(f) and GENUS.match(pr1):
        return 'binomial'
    if low and len(f) >= 4 and LAT_END.search(f) and GENUS.match(pr1) and (CAPW.match(nx1) or ABBGEN.match(nx1)):
        return 'binomial with author'
    if low and len(f) >= 4 and LAT_END.search(f) and ABBGEN.match(pr1):
        return 'abbreviated genus'
    if low and len(f) >= 4 and _author_follow(p, words, True):
        return 'epithet before author'
    if low and len(f) >= 4 and p.get('italic') and re.match(r'^[\dSlI]+[,;.]?$', nx1) and re.search(r'\d', nx1) and pr1 != '':
        return 'italic index entry'
    if f[:1].isupper() and not f.isupper() and len(f) >= 4:
        nx_clean = re.sub(r'[^\w]+$', '', nx1)
        if nx_clean[:1].islower() and len(nx_clean) >= 4 and LAT_STRONG.search(nx_clean):
            return 'genus before epithet'
        if YEAR.match(nx1) or (nx1.startswith(',') and YEAR.match(_tok(words, p, 2))):
            return 'author before year'
    return None


def _is_stray_symbol(form):
    """Group c2 (H1): allow Unicode letters/combining marks, ASCII space ' ', apostrophes/'okina,
    ASCII & Unicode hyphens (- ‐ ‑), and interior dots (. ·) between letters/apostrophes."""
    for i, c in enumerate(form):
        cat = unicodedata.category(c)[0]
        if cat in ('L', 'M') or c == ' ' or c in APOS or c in HYPHEN_CHARS:
            continue
        if c in INTERIOR_DOTS:
            if i == 0 or i == len(form) - 1:
                return True
            prev_ok = form[i - 1].isalpha() or form[i - 1] in APOS
            next_ok = form[i + 1].isalpha() or form[i + 1] in APOS or (c == '.' and form[i + 1] == ' ')
            if not (prev_ok and next_ok):
                return True
            continue
        return True
    return False


def _is_respelling_place(p, words, want_delim=None):
    """Bracketed/parenthesized phonetic respelling immediately after an entry word (DR-04 (...), DR-12 [...]).
    Never matches post-POS square-bracket cognates (DR-08: 'word, n. [cognate]')."""
    a = words.get(str(p['page'])) or []
    if p.get('w0') is None or p.get('w1') is None or p['w0'] < 1:
        return None
    w0, w1 = p['w0'], p['w1']
    if w1 - w0 > 1 or w1 >= len(a):
        return None
    t0, t1 = a[w0], a[w1]
    prv1 = a[w0 - 1]
    nxt1 = a[w1 + 1] if w1 + 1 < len(a) else ''
    if t0.startswith('('):
        open_d, close_d, bi = '(', ')', w0 - 1
    elif t0.startswith('['):
        open_d, close_d, bi = '[', ']', w0 - 1
    elif prv1 in ('(', '['):
        open_d, close_d, bi = prv1, (')' if prv1 == '(' else ']'), w0 - 2
    else:
        return None
    if want_delim and open_d != want_delim:
        return None
    if bi < 0 or not (close_d in t1 or nxt1.startswith(close_d)):
        return None
    prev_tok = a[bi]
    if re.search(r'[.,;:?!\)\]]$', prev_tok):
        return None
    prev_core = re.sub(r'^[^\w]+|[^\w]+$', '', prev_tok)
    if not prev_core or POS_RE.match(prev_core) or langcands.in_english(prev_core):
        return None
    if prev_core.isupper() or prev_core.lower() in (
        'cf', 'see', 'var', 'also', 'lit', 'from', 'ppn', 'pmp', 'poc', 'eng', 'jap', 'jp', 'sp', 'ger', 'is', '3s', '1s', '2s', 'pe'
    ):
        return None
    if sum(c.isalpha() for c in prev_core) < 2:
        return None
    return open_d


def _in_square_brackets(p, words):
    a = words.get(str(p['page'])) or []
    if p.get('w0') is None or p.get('w1') is None or p['w1'] >= len(a):
        return False
    joined = ' '.join(a[p['w0']:p['w1'] + 1])
    if '[' in joined and ']' in joined:
        return True
    found_open = False
    for k in range(p['w0'], max(-1, p['w0'] - 7), -1):
        t = a[k]
        if k < p['w0'] and ']' in t and '[' not in t:
            break
        if '[' in t:
            found_open = True
            break
    if not found_open:
        return False
    for k in range(p['w1'], min(len(a), p['w1'] + 7)):
        t = a[k]
        if k > p['w1'] and '[' in t and ']' not in t:
            break
        if ']' in t:
            return True
    return False


def _has_etymology_marker(p, words):
    ctx = ' '.join(_window(words, p, 4, 4))
    return bool(ETYM_RE.search(ctx))


def _is_non_latin(f):
    if any(c.startswith(NON_LATIN_PREFIX) for c in f.get('class') or []):
        return True
    for ch in f.get('form') or '':
        if unicodedata.category(ch)[0] == 'L' and not ch.isascii() and not unicodedata.name(ch, '').startswith('LATIN'):
            return True
    return False


def is_ocr_book(run_dir=None, digest=None):
    """M2: True when the PDF has an OCR text layer (from intake OCR, an existing publisher OCR layer
    tested by intake, or audit.py's scan/OCR signals in digest.json)."""
    if run_dir:
        ip = os.path.join(run_dir, '_intake', 'intake.json')
        if os.path.isfile(ip):
            try:
                with open(ip, encoding='utf-8') as f:
                    it = json.load(f)
            except (OSError, ValueError):
                it = None
            if isinstance(it, dict):
                if (it.get('ocr') or {}).get('pages_with_ocr_text'):
                    return True
                if it.get('ocr_layer_test'):
                    return True
    if isinstance(digest, dict):
        tq = digest.get('text_quality') or {}
        if tq.get('producer_says_ocr'):
            return True
        pages = int(((digest.get('source') or {}).get('pages')) or 0)
        if pages > 0 and (tq.get('pages_with_full_page_image') or 0) > 0.5 * pages:
            return True
    return False


def suggest_target_lang(digest=None, words=None):
    """Unambiguous non-English language named in the PDF's title or front matter, or None (hint only).
    Never guesses when 0 or 2+ distinct non-English languages are named."""
    texts = []
    if isinstance(digest, dict):
        doc = digest.get('document') or {}
        for k in ('title', 'xmp_title'):
            if isinstance(doc.get(k), str) and doc[k].strip():
                texts.append(doc[k])
        for fm in (digest.get('front_matter') or [])[:6]:
            if isinstance(fm, dict) and fm.get('text'):
                texts.append(str(fm['text']))
    if not texts and isinstance(words, dict):
        for pg in sorted((int(k) for k in words if str(k).isdigit()))[:6]:
            texts.append(' '.join((words.get(str(pg)) or [])[:60]))
    if not texts:
        return None
    # Build lookup of plain language names (single-word and known aliases)
    name_to_code = {}
    for code, nm in langtag.NAMES.items():
        if code in SKIP_FRONT_LANGS or '(' in nm:
            continue
        name_to_code[nm.lower()] = LATIN_ROMANIZE.get(code, code)
    for alias, code in langtag.NAME_ALIASES.items():
        if code not in SKIP_FRONT_LANGS and len(alias) >= 4:
            name_to_code[alias.lower()] = LATIN_ROMANIZE.get(code, code)
    # Check title first (highest signal), then front matter
    title_blob = ' '.join(texts[:2]).lower()
    fm_blob = ' '.join(texts).lower()
    for blob in (title_blob, fm_blob):
        if not blob.strip():
            continue
        found = set()
        for nm, code in name_to_code.items():
            if re.search(r'(?<!\w)' + re.escape(nm) + r'(?!\w)', blob):
                found.add(code)
        if len(found) == 1:
            return next(iter(found))
        if len(found) > 1 and blob is title_blob:
            return None
    return None


def detect_dictionary(remaining, words, digest=None, pdf_path=None, cat_mode=False):
    """Detect whether the book looks like a dictionary, wordbook, or verb reference handbook.
    Returns a dict hint (or None). Never confirms a language automatically."""
    if cat_mode:
        return None
    latin = [f for f in remaining if f.get('group') != 'existing' and not _is_non_latin(f) and f.get('group') != 'italic_english']
    n_forms = len(latin)
    if n_forms < 1500:
        return None
    # 1. Title / front-matter / heading keywords
    title_signal = False
    if isinstance(digest, dict):
        doc = digest.get('document') or {}
        blob = ' '.join(
            [str(doc.get('title') or ''), str(doc.get('xmp_title') or '')]
            + [str(fm.get('text') or '') for fm in (digest.get('front_matter') or [])[:5] if isinstance(fm, dict)]
            + [str(h.get('text') or '') for h in (digest.get('headings') or [])[:15] if isinstance(h, dict)]
        )
        title_signal = bool(DICT_TITLE_RE.search(blob))
    elif isinstance(words, dict):
        blob = ' '.join(' '.join((words.get(str(pg)) or [])[:60]) for pg in sorted((int(k) for k in words if str(k).isdigit()))[:5])
        title_signal = bool(DICT_TITLE_RE.search(blob))

    # 2. POS / verb-paradigm density across pages
    pos_pages = 0
    verb_pages = 0
    total_pages = max(1, len(words or {}))
    for pw in (words or {}).values():
        if not pw:
            continue
        if sum(1 for w in pw if POS_RE.match(w)) >= 4:
            pos_pages += 1
        if sum(1 for w in pw if VERB_TABLE_RE.search(w)) >= 4:
            verb_pages += 1
    pos_share = pos_pages / total_pages
    verb_share = verb_pages / total_pages

    # 3. Layout sample (fast, 16 interior pages) when pdf_path is available and signals aren't already decisive
    layout_stats = None
    layout_signal = False
    if pdf_path and os.path.isfile(pdf_path):
        try:
            from lib import dictlayout
            layout_stats = dictlayout.sample_layout(pdf_path, n=16)
            samp = max(1, layout_stats.get('sampled') or 1)
            layout_signal = (layout_stats.get('two_col', 0) / samp >= 0.4 and layout_stats.get('entry_lines', 0) / samp >= 8) \
                or (layout_stats.get('hanging', 0) / samp >= 0.25)
        except Exception:
            layout_signal = False

    strong_struct = (pos_share >= 0.15) or (verb_share >= 0.15) or layout_signal
    if n_forms < 2500 and not strong_struct:
        return None
    if not (title_signal or strong_struct):
        return None

    # 4. Systematic post-POS bracketed cognates (DR-08 pattern: >= 200 forms and >= 10% inside [...])
    sq_count = sum(
        1 for f in latin
        if sum(1 for p in f['places'] if _in_square_brackets(p, words)) / max(1, len(f['places'])) >= 0.5
    )
    brackets_ai_default = sq_count >= 200 and (sq_count / max(1, n_forms)) >= 0.10

    suggested = suggest_target_lang(digest, words)
    kind = 'verb_tables' if verb_share >= 0.20 and not layout_signal else 'dictionary'
    return {
        'detected': True,
        'kind': kind,
        'forms': n_forms,
        'suggested_lang': suggested,
        'suggested_name': langtag.name(suggested) if suggested else None,
        'brackets_count': sq_count,
        'brackets_ai_default': brackets_ai_default,
        'sample': sample_forms(latin, words, n=20, seed=162),
        'signals': {
            'title': title_signal,
            'pos_pages_pct': round(100 * pos_share, 1),
            'verb_pages_pct': round(100 * verb_share, 1),
            'layout': layout_signal,
        },
    }


def _place_context(p, words):
    return langreq.place_text(p, words)[:260]


def sample_forms(fs, words, n=30, seed=0):
    """Stratified sample of up to n dictionary-rule forms across early/middle/late pages and case/places."""
    if not fs:
        return []
    rng = random.Random(seed)
    ordered = sorted(fs, key=lambda f: (f['places'][0]['page'] if f.get('places') else 0, f.get('form') or ''))
    if len(ordered) <= n:
        picks = list(ordered)
    else:
        # 3 page bands (early, middle, late) + capitalized slice
        k = len(ordered)
        bands = [ordered[:k // 3], ordered[k // 3:2 * k // 3], ordered[2 * k // 3:]]
        picks, seen = [], set()
        per_band = max(1, n // 3)
        for b in bands:
            if not b:
                continue
            for f in rng.sample(b, min(per_band, len(b))):
                if f['id'] not in seen:
                    seen.add(f['id'])
                    picks.append(f)
        rest = [f for f in ordered if f['id'] not in seen]
        if len(picks) < n and rest:
            picks += rng.sample(rest, min(n - len(picks), len(rest)))
        picks.sort(key=lambda f: (f['places'][0]['page'] if f.get('places') else 0, f.get('form') or ''))
    out = []
    for f in picks[:n]:
        p0 = f['places'][0] if f.get('places') else {}
        out.append({
            'key': f'{f["group"]}|{f["form"]}',
            'form': f['form'],
            'places': len(f.get('places') or []),
            'page': p0.get('page'),
            'context': _place_context(p0, words) if p0 else '',
        })
    return out


def filter_forms(fs, words, digest=None, run_dir=None, pdf_path=None,
                 dict_scope=None, dict_lang=None, dict_brackets_ai='auto',
                 enabled=True):
    """Run local exclusions and optional book-level dictionary rule on langreq.forms() list `fs`.
    Returns dict:
      kept:            forms still eligible for AI / Han reading rule
      dict_forms:      forms assigned `rule: 'dictionary'` (unconfirmed: tag False until review page confirms)
      excluded:        {'total', 'catalog_mode', 'strict_scientific', 'respelling_delim',
                        'by_kind': {'scientific', 'fragments', 'respellings'},
                        'samples': {'scientific': [...], 'fragments': [...], 'respellings': [...]}}
      ocr_misreads:    {'count', 'forms': [{form, pages, places, context, why}], 'ocr_book': bool}
      dictionary_hint: detect_dictionary() result (or None)
      dictionary_rule: dict to persist on language_parts['dictionary_rule'] when active, else None
    """
    empty_excl = {
        'total': 0, 'catalog_mode': False, 'strict_scientific': 0, 'respelling_delim': None,
        'by_kind': {}, 'samples': {},
    }
    empty_mis = {'count': 0, 'forms': [], 'ocr_book': False}
    if not enabled or not fs:
        return {
            'kept': list(fs or []), 'dict_forms': [], 'excluded': empty_excl,
            'ocr_misreads': empty_mis, 'dictionary_hint': None, 'dictionary_rule': None,
        }

    # Eligible forms for Latin local rules: never existing tags, never non-Latin scripts
    latin_ids = {f['id'] for f in fs if f.get('group') != 'existing' and not _is_non_latin(f)}
    total_latin = max(1, len(latin_ids))

    # 1. Taxonomic density gate using strict scientific-name rule
    strict_a = 0
    for f in fs:
        if f['id'] not in latin_ids:
            continue
        ps = f['places']
        na = sum(1 for p in ps if _a_strict(p, words))
        if na >= 1 and na / len(ps) >= 0.5:
            strict_a += 1
    cat_mode = (strict_a >= 50 and strict_a / total_latin >= 0.03) or (strict_a >= 20 and strict_a / total_latin >= 0.10)

    # 2. Pronunciation-respelling book-level density gate
    dcnt = collections.Counter()
    for f in fs:
        if f['id'] not in latin_ids:
            continue
        ps = f['places']
        ds = [_is_respelling_place(p, words) for p in ps]
        d_ok = [x for x in ds if x]
        if len(d_ok) / len(ps) >= 0.5:
            dcnt[collections.Counter(d_ok).most_common(1)[0][0]] += 1
    dom_delim = None
    if dcnt:
        cd, cn = dcnt.most_common(1)[0]
        if cn >= 100 and cn / total_latin >= 0.03:
            dom_delim = cd

    # 3. Reference corpus for c3 consonant-run limit and c5 unseen bigrams
    ref = [f['form'] for f in fs if f['id'] in latin_ids and len(f['places']) >= 3 and not re.search(r'\d', f['form'])]
    runs = sorted(_consonant_run(x) for x in ref) or [4]
    runlim = max(4, runs[int(len(runs) * 0.995) - 1] if len(runs) > 20 else 4)
    big = collections.Counter()
    if len(ref) >= 500:
        for x in ref:
            sb = '^' + ''.join(_base(c) for c in _letters(x)) + '$'
            for i in range(len(sb) - 1):
                big[sb[i:i + 2]] += 1
    ocr_book = is_ocr_book(run_dir, digest)

    # 4. Classify each form in order
    excl_lists = {'scientific': [], 'fragments': [], 'respellings': []}
    misreads_all = []
    remaining = []
    afn = _a_cat if cat_mode else _a_strict

    for f in fs:
        if f['id'] not in latin_ids:
            remaining.append(f)
            continue
        form = f['form']
        ps = f['places']
        n_ = len(ps)
        # a: scientific names
        na = sum(1 for p in ps if afn(p, words))
        if na >= 1 and na / n_ >= 0.5:
            excl_lists['scientific'].append(f)
            continue
        # b: proper names are KEPT in candidates (not excluded locally)
        ls = _letters(form)
        # c1: digits (OCR digit-for-letter garbles or glued page numbers; keep clean non-ASCII marked words with a
        # trailing 1-2 digit footnote/homograph number such as "Onjōji1" or "mappō12")
        marked_note = False
        if re.search(r'\d', form):
            marked_note = (not form.isascii()) and bool(re.fullmatch(r"[^\W\d_]+(?:['’ʻ\-][^\W\d_]+)*\d{1,2}", form))
            if not marked_note:
                excl_lists['fragments'].append(f)
                continue
        # c2: stray symbols (H1: spaces, Unicode hyphens, interior dots allowed)
        if _is_stray_symbol(re.sub(r'\d{1,2}$', '', form) if marked_note else form):
            excl_lists['fragments'].append(f)
            continue
        # c3: impossible Latin letter runs (checked per space-separated token so multi-word phrases stay clean)
        tokens_f = [t for t in form.split() if t]
        c3_hit = False
        for tk in tokens_f:
            tls = _letters(tk)
            lat = [c for c in tls if c.isascii() or unicodedata.name(c, '').startswith('LATIN')]
            if len(tls) >= 3 and len(lat) == len(tls):
                bl = [_base(c) for c in tls]
                if any(bl[i] == bl[i + 1] == bl[i + 2] for i in range(len(bl) - 2)):
                    c3_hit = True
                    break
                if len(tls) >= 4 and not any(x in VOWELS for x in bl):
                    c3_hit = True
                    break
                if _consonant_run(tk) > runlim:
                    c3_hit = True
                    break
        if c3_hit:
            excl_lists['fragments'].append(f)
            continue
        # c4: tightened clear pieces (NO notwhole!; skip already-joined line-end hyphen wraps)
        rawhy = sum(1 for p in ps if _is_unjoined_rawhy(p, words))
        if len(ls) <= 1 or form.startswith('-') or form.endswith('-') or rawhy / n_ >= 0.5:
            excl_lists['fragments'].append(f)
            continue
        # Pronunciation respellings (book-gated)
        if dom_delim:
            if sum(1 for p in ps if _is_respelling_place(p, words, dom_delim)) / n_ >= 0.5:
                excl_lists['respellings'].append(f)
                continue
        # c5: suspected OCR misreads (OCR books only, <= 2 places, NOT sent to AI, listed for a person)
        if ocr_book and n_ <= 2 and ' ' not in form:
            mid = re.search(r'[a-z][A-Z]', form) is not None and not re.match(r'^(Mc|Mac)[A-Z]', form)
            unseen = 0
            if len(ref) >= 500 and ls:
                sb = '^' + ''.join(_base(c) for c in ls) + '$'
                unseen = sum(1 for i in range(len(sb) - 1) if big[sb[i:i + 2]] == 0)
            if mid or unseen >= 3:
                p0 = ps[0]
                misreads_all.append({
                    'form': form,
                    'places': n_,
                    'pages': sorted({p['page'] for p in ps})[:6],
                    'context': _place_context(p0, words),
                    'why': 'mid-word capital' if mid else 'unusual letter pairs',
                })
                continue
        remaining.append(f)

    # Compact excluded summary with deterministic 20-form samples per category (for review.md/record.json)
    # and full per-category sorted lists under 'forms' (for paginated review-page inspection, #162)
    rng = random.Random(162)
    by_kind = {k: len(v) for k, v in excl_lists.items() if v}
    samples, excl_forms = {}, {}
    for k, v in excl_lists.items():
        if not v:
            continue
        all_sorted = sorted(v, key=lambda x: (x['places'][0]['page'] if x.get('places') else 0, x['form']))
        excl_forms[k] = [{'form': x['form'], 'pages': sorted({p['page'] for p in x['places']})[:4]} for x in all_sorted]
        pick = rng.sample(v, min(20, len(v)))
        pick.sort(key=lambda x: (x['places'][0]['page'] if x.get('places') else 0, x['form']))
        samples[k] = [{'form': x['form'], 'pages': sorted({p['page'] for p in x['places']})[:4]} for x in pick]
    excluded = {
        'total': sum(by_kind.values()),
        'catalog_mode': cat_mode,
        'strict_scientific': strict_a,
        'respelling_delim': dom_delim,
        'by_kind': by_kind,
        'samples': samples,
        'forms': excl_forms,
    }
    ocr_misreads = {
        'count': len(misreads_all),
        'forms': misreads_all[:200],
        'ocr_book': ocr_book,
    }

    # 5. Dictionary detection & book-level dictionary rule
    hint = detect_dictionary(remaining, words, digest=digest, pdf_path=pdf_path, cat_mode=cat_mode)
    scope = (dict_scope or '').strip().lower()
    if scope not in SCOPES:
        scope = 'entries' if (hint or dict_lang) else 'off'
    # Validate requested dict_lang if supplied
    chosen_lang = None
    if dict_lang:
        cand = langtag.without_suppressed_script(langtag.shortest(dict_lang) or dict_lang)
        if langtag.valid_part(cand) or langtag.registered(cand):
            chosen_lang = cand
    if chosen_lang is None and hint and hint.get('suggested_lang'):
        chosen_lang = hint['suggested_lang']

    if scope == 'off' or (not hint and not dict_lang):
        return {
            'kept': remaining, 'dict_forms': [], 'excluded': excluded,
            'ocr_misreads': ocr_misreads, 'dictionary_hint': hint, 'dictionary_rule': None,
        }

    # Determine brackets_ai setting
    ba = str(dict_brackets_ai or 'auto').strip().lower()
    brackets_ai = (hint['brackets_ai_default'] if hint else False) if ba == 'auto' else (ba in ('1', 'on', 'yes', 'true'))

    # Headword set only needed when scope == 'headwords'
    hw_by_page = None
    if scope == 'headwords' and pdf_path and os.path.isfile(pdf_path):
        try:
            from lib import dictlayout
            need_pages = sorted({p['page'] for f in remaining if f['id'] in latin_ids for p in f['places']})
            hw_by_page, _ = dictlayout.entries(pdf_path, pages=need_pages)
        except Exception:
            hw_by_page = {}

    dict_forms = []
    kept = []
    etym_exceptions = 0
    bracket_exceptions = 0
    for f in remaining:
        # Automatic exception guards: never cover existing tags, non-Latin scripts, or italic_english
        if f['id'] not in latin_ids or f.get('group') == 'italic_english':
            kept.append(f)
            continue
        ps = f['places']
        n_ = len(ps)
        if brackets_ai and sum(1 for p in ps if _in_square_brackets(p, words)) / n_ >= 0.5:
            bracket_exceptions += 1
            kept.append(f)
            continue
        if any(_has_etymology_marker(p, words) for p in ps):
            etym_exceptions += 1
            kept.append(f)
            continue
        if scope == 'headwords':
            lowf = f['form'].lower()
            if not hw_by_page or not any(lowf in (hw_by_page.get(p['page']) or ()) for p in ps):
                kept.append(f)
                continue
        dict_forms.append(f)

    if not dict_forms:
        return {
            'kept': remaining, 'dict_forms': [], 'excluded': excluded,
            'ocr_misreads': ocr_misreads, 'dictionary_hint': hint, 'dictionary_rule': None,
        }

    places_total = sum(len(f['places']) for f in dict_forms)
    samp30 = sample_forms(dict_forms, words, n=30, seed=162)
    keys_sha = hashlib.sha256('\n'.join(sorted(f'{f["group"]}|{f["form"]}' for f in dict_forms)).encode()).hexdigest()[:16]
    dict_rule = {
        'scope': scope,
        'lang': chosen_lang,
        'custom': bool(chosen_lang and not langtag.valid_part(chosen_lang) and langtag.registered(chosen_lang)),
        'confirmed': False,                       # H3: ALWAYS unconfirmed until a person confirms on the review page
        'declined': False,
        'brackets_ai': brackets_ai,
        'forms': len(dict_forms),
        'places': places_total,
        'exceptions': {'brackets': bracket_exceptions, 'etymology': etym_exceptions},
        'sha': keys_sha,
        'sample': samp30,
    }
    return {
        'kept': kept, 'dict_forms': dict_forms, 'excluded': excluded,
        'ocr_misreads': ocr_misreads, 'dictionary_hint': hint, 'dictionary_rule': dict_rule,
    }
