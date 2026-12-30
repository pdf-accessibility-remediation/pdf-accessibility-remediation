"""lib/backmatter.py: #209 (Executor: recognize Index and Bibliography structure by shape and tag Index / BibEntry). The
detection only: which entries of a book are bibliography entries and which runs of the tag tree are an index, read from the
publisher's style names (tier 1) or from a heading and the shape of what follows it (tier 2). apply.py's fix_backmatter()
gives it the book's blocks in reading order and writes the tags; nothing here touches a PDF.

    plan(blocks, npages, text, toc_pages)   {'sections': [...], 'refused': [...]}

A block is a dict: {'kind': 'head' | 'entry', 'level': 1-6 or None (a heading written as a P), 'style': the tag's own name,
'custom': True when that name is the publisher's (mapped to P by the RoleMap), 'page': int, 'spoken': True when the element
or one above it carries spoken text (/ActualText or /Alt)}. text(i) gives block i's text (read lazily: most books have
thousands of paragraphs and only headings, styled entries and the entries of a candidate section are read).

A section: {'kind': 'bib' | 'index', 'tier': 1 | 2, 'heading': text or None, 'head': i or None, 'members': [i, ...] (an index:
its heading, letter headings and entries, in order), 'wrap': [i, ...] (a bibliography: the entries that get a BibEntry),
'pages': [first, last], 'entries': n}. A refusal: {'kind', 'tier', 'heading', 'page', 'why', 'entries'}; why is one of
front_matter, too_few_entries, low_signal, prose_length, chapter_endnotes, entries_not_aligned (with 'complete': the entries
that line up; see alignment()) (and, from apply.py, stm_refusal, mixed_container, spoken_text).
Nothing in a refused section is tagged (apply.py: all or nothing per section).
"""

import collections, re, statistics
from typing import Any

# Old-style figures some fonts map to the Private Use Area (U+F730-F739): read as 0-9 before any test (the "significant" book)
PUA_DIGITS = {0xF730 + i: str(i) for i in range(10)}


def norm(t):
    return ' '.join((t or '').translate(PUA_DIGITS).split())


# ------------------------------------------------------------------ tier 1: the publisher's style names (mapped to P)
STYLE_BIB = re.compile(r'^(?:dev_p)?bib(?:lio|ul)?\d*$|^bib_?(?:entry|item)$', re.I)
STYLE_IDX = re.compile(r'^(?:dev_p\.)?index\d*$|^ix[a-z0-9_]*$', re.I)


def style_kind(style):
    s = style or ''
    if STYLE_BIB.match(s):
        return 'bib'
    if STYLE_IDX.match(s):
        return 'index'
    return None


# ------------------------------------------------------------------ tier 2: the heading, then the shape
# Spaces optional between words: a tagged run per word, as auto-tagged intakes draw, reads "IndextoLoanwords"
_NUM = r'(?:(?:\d+|[ivxlc]+|[A-Z])[.:)]?\s+)?'
HEAD_BIB = re.compile(
    r'^' + _NUM + r'(?:selected\s*|select\s*)?(?:bibliography|bibliographies|references(?:\s*cited)?|works\s*cited|'
    r'literature\s*cited|sources(?:\s*cited)?|list\s*of\s*references)\.?$',
    re.I,
)
_IDXQ = (
    r'(?:general|subject|subjects|name|names|author|authors|place|places|personal|proper|title|topical|systematic|'
    r'taxonomic|geographic(?:al)?|cumulative|chronological|botanical|zoological|scientific|species|analytical|biographical)'
)
HEAD_IDX = re.compile(
    r'^'
    + _NUM
    + r'(?:'
    + _IDXQ
    + r'\s*(?:(?:and|&)\s*'
    + _IDXQ
    + r'\s*)?)?index(?:\s*(?:to|of)\s+.{1,40}|(?:to|of)[A-Z].{0,40})?\.?$',
    re.I,
)
#   ^ "Systematic Index" (Sample U73), "Name and Subject Index"; a qualifier from the list only ("Consumer Price Index" is none)
SMALL_LAST = re.compile(r'\s(?:the|of|and|by|in|to|a|an|for|on|with|from)$', re.I)


def heading_kind(text):
    """'bib', 'index' or None. A heading ending in a figure is a running head with its page number ("Index to Loanwords 183");
    one ending in a small word is a title cut at its line end, an index entry ("Index of all Grants Issued by the", Sample T16)."""
    t = norm(text)
    if not t or len(t) > 60 or t[-1].isdigit() or SMALL_LAST.search(t):
        return None
    if HEAD_BIB.match(t):
        return 'bib'
    if HEAD_IDX.match(t):
        return 'index'
    w = re.sub(r'[\W\d_]', '', t).lower()  # an OCR-garbled "Index": five or six letters one edit from it ("Indi ex",
    if (
        len(w) in (5, 6)
        and _edits(w, 'index') <= 1
        and len(re.sub(r'\s', '', t)) <= len(w) + 1
        and not re.search(r'\d', t)
    ):
        return 'index'  #   Sample U23; "lndex"), the letters nearly all its text: never a turnover line
        #   of page references holding the word ("442, 444; index, 342, 387", Sample U43)
    return None


def _edits(a, b):
    """Levenshtein distance (short words only)."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


RUNNING = re.compile(
    r'^\s*(?:\d{1,4}|[ivxlc]{1,6})\s+(.+?)\s*$|^\s*(.+?)\s+(?:\d{1,4}|[ivxlc]{1,6})\s*$|^\s*(.+?\D)(\d{1,4})\s*$|'
    r'^\s*\d{3,4}[.:]\s*(.+?)\s*$',
    re.I,
)  # "352. Index" (Sample U52): a page number of 3 or 4 figures, no chapter's


def running_heading(text):
    """A page's running head over the back matter, a bibliography or index heading with the page number before or after it
    ("336 Works Cited", "Index to Loanwords 183"): the heading's own text, else None."""
    m = RUNNING.match(norm(text))
    g = next((g for g in m.groups() if g and not g.strip().isdigit()), None) if m else None
    g = (
        g.strip(' \t•·|–—-:') if g is not None else None
    )  # "References • 201" (Sample T14): the separator is not the heading's
    return g if g and heading_kind(g) is not None else None


def running_head(text):
    """A running head (running_heading()): never a heading, never an entry (normally an artifact by then). apply.py leaves it
    out of the blocks and gives plan() its page and text (`running`)."""
    return running_heading(text) is not None


END_MATTER = re.compile(
    r'^(?:about\s+the\s+(?:authors?|editors?|contributors?|translators?|illustrators?|series)|'
    r'(?:notes\s+on\s+(?:the\s+)?|list\s+of\s+)?contributors|colophon|production\s+notes?|'
    r'(?:other\s+)?(?:books|titles|volumes)\s+(?:in|by|from|of)\s.+|also\s+(?:by|available|from|in)\s.+|'
    r'(?:\S+\s+){2,}series)\.?$',
    re.I,
)


def end_matter(text):
    """A title of what follows the back matter ("About the Author", "Notes on Contributors", "Colophon", "Other Books in the
    Series", a publisher's "… Monograph Series" list): it ends a tier 2 section, as a heading or as a short paragraph atop its
    page (Samples T29, T30: the auto-tagger left "ABOUT THE AUTHOR" a P, the series list a heading below the index's level)."""
    t = re.sub(
        r'^(?:\d|[^\w\s])\s+', '', norm(text)
    )  # a lone figure or mark before it: an OCR'd ornament ("0 Production
    return 0 < len(t) <= 100 and not re.search(r'\d', t) and bool(END_MATTER.match(t))  #   Notes", Sample U43)


def letter_heading(text):
    """An index's letter-group heading ("A", "B", "Mc"): never ends the section."""
    t = norm(text)
    return 0 < len(t) <= 3


NUMBER = re.compile(r'^(?:\d[\d\s,;.\-–—]*|[ivxlc]{1,6})$', re.I)
REFS_ONLY = re.compile(
    r'^(?=.*\d)(?:[\d\s,;.:\-–—()]|\bnn?\.)+$', re.I
)  # page references with note numbers ("435 (n. 36)",
#   Sample U70: an entry's last line tagged as a heading)
ENTRY_HEAD = re.compile(r',.*\d\s*[,;.)]?$')


def inert_heading(text, kind=None):
    """A heading that never ends a section (#209 testing ground, auto-tagged books): a letter-group heading; numbers alone, a
    page number an auto-tagger tagged as a heading ("1740", OCR'd "18 13") or a line of page references ("459,480-485"); and
    inside an index (kind 'index'), an index entry tagged as a heading ("ambigua, 8, 811"; a comma, then a number at the end);
    inside a bibliography (kind 'bib'), an author's name or a piece of a citation (bib_piece())."""
    t = norm(text)
    return (
        letter_heading(t)
        or bool(NUMBER.match(t))
        or (kind == 'index' and len(t) <= 120 and (bool(ENTRY_HEAD.search(t)) or bool(REFS_ONLY.match(t))))
        or (kind == 'bib' and bib_piece(t))
    )


def bib_piece(t):
    """Inside a bibliography, a heading that is part of its entries (Sample T3, an auto-tagger's headings on an OCR layer): an
    author's name with initials ("Frey, R.", "Bock,I. R.", "Cresson, E.T., Jr."), also after the page's running head
    ("Bibliography 705 Basden, E. B."); or a piece of a citation ("833: 1-2.", "(5)10:90-94.", "85: 425-449, 2 tables, 3 pis.
    Carson, H. L., and Wheeler, M. R.")."""
    t = norm(t)
    if len(t) > 160:
        return False
    return bool(
        AUTHOR_NAME.match(HEAD_PREFIX.sub('', t))
        or VOL_PAGES.search(t)
        or re.match(r'^[\d(].*\d.*[.)]$', t)
        and re.search(r'\d\s?:\s?\d', t)
        or (bib_signal(t) and AUTHOR_END.search(t))
    )


_NAME = r"(?:(?:von|van|de|der|den|da|du|di|le|la|del|dos)\s)*[A-Z][\w’ʻ'-]+(?:[ -][A-Z][\w’ʻ'-]+)?"
_INI = r'(?:[A-Z0][a-z]?\.\s?)+(?:,?\s?(?:Jr|Sr)\.)?'  # OCR reads an O as 0 ("Beaver, 0.")
_AUTH = rf'{_NAME},\s?{_INI}(?:,\s?{_NAME},\s?{_INI})*(?:,?\s(?:and|&)\s{_NAME},\s?{_INI})?'
AUTHOR_NAME = re.compile(rf'^{_AUTH}$')
AUTHOR_END = re.compile(rf'(?:^|\s){_AUTH}$')  # a citation's end with the next author's name run on (an OCR'd line)
HEAD_PREFIX = re.compile(
    r'^(?:\d{1,4}\s+)?(?:selected\s+)?(?:bibliography|references|works\s+cited)(?:\s+\d{1,4})?\s+', re.I
)


#   ^ inside a bibliography, an author's name tagged as a heading ("Frey, R.", "Frey, R., Tiensuu, L., and Stora, R.": Sample
#     T3, whose works are listed under each author): never ends the section; it stays a heading, never wrapped
def repeated_head(text, head_text, page, head_page):
    """The section's own heading again on a later page, before anything ended the section: a running head an auto-tagger
    kept as a heading ("INDEX" over every index page, its page number tagged apart). Compared without case ("Subject Index",
    "SUBJECT INDEX"), and the running head may shorten it ("Bibliography" over a "Selected Bibliography"). A chapter-end
    bibliography's heading repeated after the next chapter is not one: the chapter's own heading ends the section first."""
    t, ht = norm(text).casefold(), norm(head_text).casefold()
    if not (page and head_page and page > head_page and t):
        return False
    if t == ht or ht.endswith(' ' + t):
        return True
    tc, hc = (
        re.sub(r'[\W\d_]', '', t),
        re.sub(r'[\W\d_]', '', ht),
    )  # one of them OCR-garbled ("Indi ex" over "Index", Sample U23)
    return (
        bool(tc)
        and len(tc) <= 6
        and len(hc) <= 6
        and _edits(tc, hc) <= 1
        and heading_kind(t) is not None
        and heading_kind(t) == heading_kind(ht)
    )


def _char_ranges(pred):
    out, a, b = [], None, None
    for c in range(0x10000):
        if pred(chr(c)):
            if a is None:
                a = b = c
            elif c == b + 1:
                b = c
            else:
                out.append(f'{chr(a)}-{chr(b)}' if b > a else chr(a))
                a = b = c
    if a is not None:
        out.append(f'{chr(a)}-{chr(b)}' if b > a else chr(a))
    return ''.join(out)


_UC, _LC = _char_ranges(str.isupper), _char_ranges(str.islower)
_CJK = r'[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]'

# the shape of one entry
YEAR = re.compile(r'(?<!\d)(?:1[5-9]\d\d|20[0-2]\d)[a-z]?(?!\d)')
YEAR_LEAD = re.compile(
    r'^[\[(]?(?:[1Iil][5-9]\d\d|20[0-2]\d)(?!\d)|^n\.\s?d\.', re.I
)  # a work led by its year (OCR: "i960";
#   read on norm()'s text, which has no spaces)
NUM_LEAD = re.compile(r'^[\[(]?(\d{1,3})[\]).]')  # an entry led by its number ("(1)", "12.", "[3]"), on norm()'s text
NOTE_NUM = re.compile(
    r'^[\[(]?(\d{1,3})(?:[\]).]|\s+(?=\S))'
)  # numbered note or reference ("1.", "(1)", or bare "1 Author…")
NUM_SHARE = 0.8  # numbered: this share of the numbers one up from the last
NUM_LINES = 0.25  #   and at least this share of the margin lines numbered (flush turnovers)
YEAR_ONLY = re.compile(r'^[\[(]?(?:[1Iil][5-9]\d\d|20[0-2]\d)[a-z]?[\])]?[.,]?$|^n\.\s?d\.$', re.I)  # a year alone
REPEAT_LEAD = re.compile(
    rf'^(?:(?i:trans|tr|ed|eds|comp|comps)\.?,?\s*)?[\[(]?(?:[1Iil][5-9]\d\d|20[0-2]\d)[a-zA-Z]?[\])]?'
    rf'(?:(\s*[.,:])|\s+(?:["“‘\'(\[]|[{_UC}]|{_CJK}))'
)
# a repeated author's work whose dash is a drawn rule or lost to OCR, or a year-led
#   work under a standalone author line ("(1956),", "1969d.", '1998 "…"', "1988 徽州…")
DASH_LOST = re.compile(
    r'^\.\s*["“‘\'(\[]|^\.\s+[A-Za-z]'
)  # a work under a repeated author whose dash the text layer lacks: the dash's
#   period left at the line's start ('. "The Dynamics of …"': Sample T19)
AD_SHARE = 0.8  # author-date: this share of the first-step lines led by a year
DASH = re.compile(r'^\s*(?:[—–-](?:\s*[—–-]){1,}|[⸺⸻]|_(?:\s*_){2,}|_\s*_(?=\s*[.,:]))')
#   two underscores alone are also a blank to fill in, so they count only before the mark that ends an author ("__ .")
CITE = re.compile(
    r'\bIn\s+[A-Z]|\b(?:[Ee]ds?|trans|comp|repr|vol|no|n\.\s?d)\.|\b(?:Press|Journal|University|Publishers?|Publishing|Books)\b|'
    r'\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)?:\s+[A-Z]'
)


def bib_signal(text):
    t = norm(text)
    return bool(YEAR.search(t) or DASH.search(t) or CITE.search(t))


PAGE_REF = re.compile(
    r'(?:,|\s)\s*(?:\d{1,4}(?:\s*[-–—]\s*\d{1,4})?(?:\s*n+\.?\s*\d*|[nf]{1,2}\.?)?|[ivxlc]{1,6}(?:\s*[-–—]\s*[ivxlc]{1,6})?)\s*[,;.)]?\s*$',
    re.I,
)
PAGE_IN = re.compile(r',\s*\d{1,4}(?:\s*[-–—]\s*\d{1,4})?(?:[nf]\d*)?\s*[,;]')
SEE = re.compile(r'\bSee(?:\s+also)?\b')
REF_IN = re.compile(r',\s*\d{1,4}\b')  # a page reference anywhere (an auto-tagger's paragraph of several entries)


def index_signal(text):
    t = norm(text)
    return bool(PAGE_REF.search(t) or PAGE_IN.search(t) or SEE.search(t))


# #227 (187c item 3): an index that names a text by a code before the page or line ("(C1) 345, (H2) 12.3"). The code holds a letter: a
# year, a list's number or an issue number in brackets is no code. Asked only where an index's own entries are, never of a bibliography
CODE_REF = re.compile(
    r'(?<!\w)\((?=[^)]*[A-Za-z])[A-Z0-9][0-9lI][a-z]?\)\s?\d{1,4}(?:\.\d{1,2})?(?=\s*(?:\*\s*)?(?:[,;.]|$))'
)


def index_entry(text):
    return index_signal(text) or bool(CODE_REF.search(norm(text)))


# ------------------------------------------------------------------ the thresholds (handoff/209-index-bib-and-211-ai-lang/01 §1.3)
T1_MIN, T1_SIGNAL = 3, 0.25  # tier 1: entries in a run, the share that look like their kind
BIB_MIN, BIB_SIGNAL, BIB_MEDIAN = 4, 0.35, 800  # tier 2 bibliography
BIB_LONG = 1200  #   an entry longer than this is prose, never a BibEntry
IDX_MIN, IDX_SIGNAL, IDX_MEAN = 8, 0.30, 160  # tier 2 index
FRONT = 0.15  # tier 2 index headings only: one in the first 15% of pages is front matter (a contents
#   line); a chapter-end bibliography there (hawaii3's Works Cited, p.21) still counts
INDEX_ON = 0.7  # tier 2 index: the share of entries with a page reference past a heading the index goes on over
TOP_HEAD = 40  # tier 2 index: a heading this short, with a number, above every entry of its page, is a
#   running head (auto-tagged scans: "ln~x 418", "lnde:1& 799"), never the index's end
RUN_NUM = re.compile(
    r'^\d{1,4}\s+\S.*\D$|^\D.*\S\s+\d{1,4}$'
)  # a running head: a page number before or after its words
IDX_GAP_PAGES, IDX_GAP_ENTRIES = 2, 3  # tier 1 index: a run ends at a page gap or after this many unstyled entries

# ------------------------------------------------------------------ do the tagged paragraphs line up with the printed entries?
# (handoff 07, fix 4) An auto-tagger's paragraphs can hold part of a bibliography entry, or the end of one and the start of the
# next. A bibliography's hanging indent shows where entries begin: a line at the column's left margin starts an entry, an
# indented line continues one. Measured on the 19 books (handoff 07 §4): the publishers' paragraphs line up (99% and more,
# fishers 95%: entries split at a page break, and a few holding two), auto-tagged ones mostly don't (dakine 41%, significant
# 44%, bringing 55%, transnational 70%; expedition 99%).
ALIGN_MIN = 0.90  # a bibliography whose entries line up less than this is refused whole
ALIGN_INDENT = (3.0, 50.0)  # an indent, in points, from the column's left margin
ALIGN_COLUMN_GAP = 60.0  # line starts further apart than this are in different columns
BIO = re.compile(r'^[^.,;:()“”"\[\]]{3,90}?\s(?:is|was|are|were|has|have|lives?|serves?|teaches|works)\s')
BIO_CRED = re.compile(r'^[^.,;:()“”"]{3,60},\s*(?:PhD|Ph\.\s?D\.|MD|M\.D\.|EdD|JD|MPH|DrPH)\b')
AUTHOR_LEAD = re.compile(
    r"^(?:[A-Z][\w’ʻ'-]+(?:\s+[A-Z][\w’ʻ'-]+){0,2},|[-–—_]{2,}[.,]?)\s"
)  # "Serafini, U., …", "------. 1990":


#   a citation's author (or the repeated author's dash) first
def bio_like(text):
    """A contributor's note ("Noelani Goodyear-Kaʻōpua is a professor …", "Rosanna Alegado, PhD, Associate Professor …"),
    or a note about the essay ("This essay was written by …"): never a BibEntry. A citation names its author before a comma
    or a period, so a verb before the first one is not a citation's."""
    t = re.sub(r'^(?:Dr|Prof|Professor|Rev)\.?\s+', '', norm(text))
    return bool(BIO.match(t) or BIO_CRED.match(t))


def alignment(chars_of):
    """chars_of: each entry's characters in reading order (dicts with pg, x0, top, bottom, text), entries in section order.
    Per entry {'first': 'start' | 'cont' | 'mid' | None, 'starts': n, 'lines': n, 'hangs': bool, 'complete': bool}:
      first     the line its first character sits on: 'start' (at the column's margin), 'cont' (indented), 'mid' (another
                entry's text begins that line), None (no characters);
      starts    further lines of its own that begin at the margin (a second entry inside it);
      hangs     a single line, or a continuation line indented (a block paragraph, such as a contributor's note, doesn't);
      complete  first is 'start', starts is 0, and the next entry begins at the margin too (or it is the last).
    A column whose lines show no indent counts every line as a start (each line its own entry, or a block paragraph).
    Only the hanging layout is read: a layout with the first line indented reads as misaligned and is refused (the safe side:
    paragraphs cut one line off the printed entries look exactly like it)."""
    lines = {}  # pg -> [[top, bottom, [(x0, i)]]]
    firsts = []
    for i, cs in enumerate(chars_of):
        f = None
        for c in cs:
            if not str(c.get('text') or '').strip() or c.get('pg') is None:
                continue
            mid = (float(c['top']) + float(c['bottom'])) / 2
            x = float(c['x0'])
            L = lines.setdefault(c['pg'], [])
            # the same line: overlapping heights and near the line's last character (two columns' lines share their heights)
            ln = next(
                (
                    l
                    for l in reversed(L[-6:])
                    if l[0] - 0.5 <= mid <= l[1] + 0.5 and -ALIGN_COLUMN_GAP <= x - l[3] <= ALIGN_COLUMN_GAP
                ),
                None,
            )
            if ln is None:
                ln = [float(c['top']), float(c['bottom']), [], x]
                L.append(ln)
            else:
                ln[0] = min(ln[0], float(c['top']))
                ln[1] = max(ln[1], float(c['bottom']))
                ln[3] = x
            ln[2].append((x, i))
            if f is None:
                f = (c['pg'], id(ln))
        firsts.append(f)
    cls = {}  # (pg, id(line)) -> ('start' | 'cont', owner of its first character)
    for pg, L in lines.items():
        heads = []
        for ln in L:
            x, i = min(ln[2])
            heads.append((x, i, ln))
        xs = sorted(x for x, _, _ in heads)
        cols, cur = [], [xs[0]] if xs else []
        for x in xs[1:]:
            if x - cur[-1] > ALIGN_COLUMN_GAP:
                cols.append(cur)
                cur = [x]
            else:
                cur.append(x)
        if cur:
            cols.append(cur)
        for x, i, ln in heads:
            col = next(c_ for c_ in cols if c_[0] <= x <= c_[-1])
            m = col[0]
            ind = sorted(v - m for v in col if ALIGN_INDENT[0] <= v - m <= ALIGN_INDENT[1])
            st, cur = [], []  # the indent steps; the first one that repeats sets the line between a start
            for v in ind:  #   and a continuation (with two steps, as in an author-date list's years and
                if cur and v - cur[-1] > INDENT_GAP:
                    st.append(cur)
                    cur = []  # their turnovers, both are continuations)
                cur.append(v)
            if cur:
                st.append(cur)
            first = next((c_ for c_ in st if len(c_) >= 2), st[0] if st else None)
            half = first[len(first) // 2] / 2 if first else None
            cls[(pg, id(ln))] = ('start' if half is None or x - m < half else 'cont', i)
    out = []
    for i, f in enumerate(firsts):
        if f is None:
            out.append({'first': None, 'starts': 0, 'lines': 0, 'hangs': False, 'complete': False})
            continue
        own = [(k, v[0]) for k, v in cls.items() if v[1] == i]
        k0, o0 = cls[f]
        first = 'mid' if o0 != i else k0
        n_lines = sum(1 for pg, L in lines.items() for ln in L if any(j == i for _, j in ln[2]))
        starts = sum(1 for k, c_ in own if c_ == 'start' and k != f)
        out.append(
            {
                'first': first,
                'starts': starts,
                'lines': n_lines,
                'hangs': n_lines == 1 or any(c_ == 'cont' for _, c_ in own),
                'complete': False,
            }
        )
    for i, a in enumerate(out):
        nxt = out[i + 1]['first'] if i + 1 < len(out) else 'start'
        a['complete'] = a['first'] == 'start' and a['starts'] == 0 and nxt == 'start'
    return out


_OK = r"[ʻʼ‘']?"  # optional ʻokina or modifier apostrophe before a capital ("ʻĪʻī", "ʼAlī")
_NW = r"[\w’ʻʼ'-]"
_PART = r"(?:(?:de|da|di|du|des|del|dos|van|von|der|den|le|la|el|al)(?:\s+|[-'’])|d['’])"
_CAP = rf'{_OK}[{_UC}]{_NW}*'
_SUR = rf'{_PART}*{_CAP}(?:\s+{_PART}*{_CAP}){{0,2}}'
_CORP_CAP = rf'{_CAP}(?:\.[{_UC}])*'
_CORP_W = rf'(?:{_CORP_CAP}\.?|of|the|and|&|for|on|in|to|at|de|la|des|du|van|von|[{_LC}])'
_YR = r'(?:1[5-9]\d\d|20[0-2]\d|n\.\s?d\.)'

VOL_PAGES = re.compile(
    r'\d{1,4}\s?(?:\(\d{1,3}\)\s?)?:\s?\d{1,4}\s?[-–—]\s?\d{1,4}'
)  # a journal's volume and pages ("58: 1-35")
BIB_RUN_END = 3  # tier 2 bibliography: this many entries in a row that don't read as citations end it
BIB_AHEAD = 12  #   unless at least half of this many entries after them do (at least 6 to look at)
ENTRY_AUTHOR = re.compile(
    rf'^(?:{_SUR}(?:,\s+(?:{_OK}[{_UC}]\.|{_OK}[{_UC}]{_NW}*(?!{_NW}*\s+[{_LC}]))|\s+(?:and|&)\s+{_PART}*{_CAP},)'
    rf'|{_CAP}(?:\s+{_CAP}){{0,2}}\s*{_CJK}(?:[\s·・]?{_CJK}){{1,7}}(?:\s*[.,，。]|\s*[\[(（]?\s*{_YR})'
    rf'|{_CJK}(?:[\s·・]?{_CJK}){{1,7}}(?:\.\s|\s*[.,，。]?\s*[\[(（]?\s*{_YR})'
    rf'|{_CORP_CAP}\.?(?:\s+{_CORP_W}){{0,11}}\.\s*[\[(]?{_YR})'
)
# review 10 F1 + review 12 F14: an entry opens with its author:
#   - Unicode surname (+ optional ʻokina or particle) then initial/given name
#     ("Smith, J.", "ʻĪʻī, John Papa.", "Ōta, Kenji.", "de Certeau, Michel.",
#     "al-Faruqi, Ismail.", "Hawaii State Archives, Honolulu.") or two names
#     ("Smith and Jones,"); never "However, the …" or "Thus, Hawaii was …"
#   - Chinese/East Asian order with CJK ("Wang Guowei 王國維. 1920.") or direct CJK
#     ("王國維. 1920.")
#   - corporate author chain ending in a period before a year ("United States
#     Department of Agriculture. 1950.", "Hawaiian Kingdom. Foreign Office … 1890.")
_MONTH = r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Spring|Summer|Fall|Autumn|Winter)\.?'
PROSE_CITE = re.compile(
    rf'{_CAP}(?:\s+(?:and|&)\s+{_CAP}|\s+et\s+al\.)?\s+\({_YR}(?!\s*[-–—])'
    rf'|\((?:see\s+(?:also\s+)?|cf\.\s+)?(?!{_MONTH}\b){_CAP}(?:\s+(?:and|&)\s+{_CAP}|\s+et\s+al\.)?,?\s+(?:1[5-9]\d\d|20[0-2]\d)'
)
# an in-text citation, the mark of running prose in an author-date book:
#   "Linnekin (1990: 45)", "(Kuykendall 1967, 3: 650)", "(see Merry 2000)";
#   never a parenthesized lifespan ("(1763-?)") or issue date ("(September 1992)")
PROSE_VERB = re.compile(
    r'\b(?:is|was|were|are|had|has|have|did)\s+[a-z]'
)  # running prose's verb ("was annexed", "were moved"); a
#   title-case title ("The Land Was Lost") has none
PIECE_MAX = 200  # a piece of an entry (an auto-tagger's line or two of it) is no longer than this
CHAPTER = re.compile(
    r'^(?:chapter|part)\s+(?:\d{1,3}|[ivxlc]{1,6}|[a-z]+)\b', re.I
)  # "Chapter 3. The Second Essay", "Part II"


def opens_entry(text):
    """A block that opens as a list's entry does (review 10 F1, review 12 F14): its author (ENTRY_AUTHOR), a repeated author's
    dash or the dash's period left behind, a work led by its year, a year alone, a list label."""
    t = norm(text)
    m_rep = REPEAT_LEAD.match(t)
    return bool(
        ENTRY_AUTHOR.match(t)
        or DASH.match(t)
        or DASH_LOST.match(t)
        or (m_rep and (m_rep.group(1) or not (PROSE_VERB.search(t) and not CITE.search(t))))
        or YEAR_ONLY.match(t)
        or NUM_LEAD.match(t)
    )


def cites_like(text):
    """R3's run rule (review 10 F1, review 12 F14): a block reads as part of a reference list when it opens as an entry
    does, or holds no in-text citation or prose verb and either is a short piece of one (<= PIECE_MAX) with a citation's
    words (bib_signal or VOL_PAGES), or (up to BIB_LONG) holds publisher/journal citation structure (CITE or VOL_PAGES:
    covers auto-tagger paragraphs that merge a turnover line with the next entries, Samples T6, T19). Plain prose with a
    bare year or in-text citations never counts."""
    t = norm(text)
    if opens_entry(t):
        return True
    if PROSE_CITE.search(t) or PROSE_VERB.search(t):
        return False
    if len(t) <= PIECE_MAX:
        return bool(bib_signal(t) or VOL_PAGES.search(t))
    return len(t) <= BIB_LONG and bool(CITE.search(t) or VOL_PAGES.search(t))


def _prose_like(text):
    """A block that reads as running prose (review 12 F14): does not read as a citation (cites_like), and carries an
    in-text citation, a prose verb, or runs longer than PIECE_MAX."""
    t = norm(text)
    if not t or cites_like(t):
        return False
    return bool(PROSE_CITE.search(t) or PROSE_VERB.search(t) or len(t) > PIECE_MAX)


def chapter_title(text, next_text=None):
    """A paragraph that reads as the next chapter's title ends a reference list (review 10 F1, review 12 F14): "Chapter 3 …",
    "Part II", or a short line with no closing period that opens no entry, ends as a title (letter, digit, or quote,
    with balanced parentheses — never OCR noise like "45 ABLAZE )-"), followed by a paragraph that reads as prose
    (a subheading in the list, "Hawaiian-Language Sources", has entries after it, not prose)."""
    t = norm(text)
    if not t or len(t) > SUBHEAD_MAX or t.endswith('.') or opens_entry(t):
        return False
    if CHAPTER.match(t):
        return not VOL_PAGES.search(t)
    if t.count('(') != t.count(')') or t.count('[') != t.count(']') or not re.search(r'[\w"”’?!]$', t):
        return False
    return (
        bool(re.match(rf'^(?:\d{{1,2}}\.?\s+)?{_CAP}', t))
        and not bib_signal(t)
        and next_text is not None
        and _prose_like(next_text)
    )


_ORD = r'(?:\d{1,3}|[ivxlc]{1,6}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)'
_AFTER = r'(?:appendix|appendices)(?:\s+(?:[a-z]|\d{1,2}|[ivx]{1,5})\b(?!\s+(?:in|of|to)\b)|\s*(?:$|[.:–—-]))|glossary\s*(?:$|[.:–—-]|of\s)'
CLOSER = re.compile(rf'^(?:(?:chapter|part)\s+{_ORD}\b(?!\s+(?:in|of)\b)|' + _AFTER + ')', re.I)
LIST_TITLE = re.compile(
    r'^(?:'
    + _AFTER
    + r'|(?:(?:list|table)\s+of\s+|key\s+to\s+)?(?:the\s+)?(?:abbreviations|acronyms)(?:\s+(?:and|used|in)\b.{0,40})?\W*$'
    r'|(?:(?:a|brief|short|general|selected)\s+)*(?:chronology|time\s?line)(?:\s+of\b.{0,40})?\W*$)',
    re.I,
)


def list_title(text):
    """The title of a list at the back of a book that is no list of works ("Appendix A", "Glossary", "List of Abbreviations", "Chronology of
    Events"): it ends the endnotes (lib/notelines.py reach(), #227). Without "Chapter 3" or "Part II", which are among a book's endnotes too."""
    t = norm(text)
    return bool(LIST_TITLE.match(t)) and len(t) <= SUBHEAD_MAX and not (CITE.search(t) or VOL_PAGES.search(t))


LABEL_ALONE = re.compile(
    rf'^(?:(?:chapter|part)\s+{_ORD}|(?:appendix|appendices)(?:\s+(?:[a-z]|\d{{1,2}}|[ivx]{{1,5}}))?|glossary)\s?\.$',
    re.I,
)


def closes_list(text, before=None):
    """A paragraph that is the title of what comes after a bibliography, whatever follows it (#227): a short "Chapter 3 …",
    "Part II", "Appendix A …" or "Glossary …" that holds no citation. The next chapter may bring references of its own, so
    the citations after such a title never belong to the list before it. "Appendix to the Journals …" is a citation's. A
    closing period is a title's only after the label and its number alone ("CHAPTER III.", "Appendix A."), and never when the
    paragraph before it stops in mid-sentence ("Journal of Rivers 12," then "Part 2.": the end of an entry)."""
    t = norm(text)
    if not CLOSER.match(t) or len(t) > SUBHEAD_MAX or CITE.search(t) or VOL_PAGES.search(t):
        return False
    if not t.endswith('.'):
        return True
    return bool(LABEL_ALONE.match(t)) and (before is None or bool(re.search(r'[.!?)\]"”’]$', norm(before))))


SET_YEAR = re.compile(
    rf'(?:^|[.,;(\[]\s*|\d\s?[-–—]\s?|(?<!^){_CAP}\s?:\s*){_YR}[a-z]?(?=\s*(?:[-–—.,;:)\]]|$))'
)  # a year set as a citation sets


#   it: between marks, after its place and a colon or in a range ("Honolulu, 1902.",
#   "(Hilo: 1933)", "1933-1968"), never "In 1902 the …", "Chapter 1: 1902 was …" or a paragraph's own first word ("Note: 1902, …")
def prose_paragraph(text: str, over: int = PIECE_MAX) -> bool:
    """A full paragraph of running prose inside a bibliography (the note at the head of a part of it: #227), never an entry:
    longer than a line or two (over), it opens as a sentence does and holds a prose verb or an in-text citation, and
    nothing of a citation's (CITE, VOL_PAGES, a SET_YEAR). A citation that goes on into an annotation keeps its place in
    the list: it opens mid-sentence, or holds its place and year."""
    t = norm(text)
    if len(t) <= over or cites_like(t) or not re.match(rf'^["“‘(\[]?{_OK}[{_UC}]', t):
        return False
    if not (PROSE_CITE.search(t) or PROSE_VERB.search(t)):
        return False
    return not (CITE.search(t) or VOL_PAGES.search(t) or SET_YEAR.search(PROSE_CITE.sub(' ', t)))


NAMES_MIN = 3  # a list of names holds at least this many
_NAME_WORD = re.compile(
    rf'^(?!(?:The|And|Of|In)$)(?:{_OK}[{_UC}]{_NW}*|[{_UC}]\.(?:-?[{_UC}]\.)*|(?:Jr|Sr|Dr|Mr|Mrs|Ms|Rev)\.|II|III|de|da|di|du|des|del|dos|van|von|der|den|la|le)$'
)


def names_only(text):
    """How many people a paragraph names when it holds nothing but names, surname first ("Adams, John K. Baker, Ruth"): no
    figure, no closing period, no other word; else 0. An author's line above a dated work reads the same: plan() asks what
    stands around it (_name_lists)."""
    w = re.sub(r',', ', ', norm(text)).split()
    k = [x.rstrip(',') for x in w]
    n = sum(x.endswith(',') for x in w)
    return n if n and len(w) <= 5 * n and w[-1][-1] != ',' and all(_NAME_WORD.match(x) for x in k) else 0


def bib_like(text):
    """A citation by its words (bib_signal), or one that opens with an author and a comma and is citation-length (an archival
    source with no year: "Hawaii State Archives, Honolulu. Foreign Office files."); a body paragraph is neither."""
    t = norm(text)
    return bib_signal(t) or (len(t) <= 400 and bool(AUTHOR_LEAD.match(t)))


# ------------------------------------------------------------------ entries rebuilt from the lines (review 08 §3 A)
# An auto-tagger's paragraphs follow the page's lines or blocks, not the printed entries: one paragraph may hold many index
# entries (refused prose_length), or parts of several citations (refused entries_not_aligned). The printed layout still
# shows where each entry begins: read_entries() reads the section's lines from its characters and splits them into entries
# by their indents; apply.py then moves each entry's marked content into a paragraph of its own and tags it as usual.
REBUILD_LINES_MAX = 12  # an entry rebuilt longer than this many lines: the layout was misread
REBUILD_LINES_MAX_INDEX = 45  # in an index (a run-in entry may fill a column: Sample T14's 13 lines)
REBUILD_REFUSED_MAX = 0.10  # more than this share of entries that can't be moved refuses the section
GUTTER_MIN = 8.0  # a vertical strip this wide with no character splits a page's lines into columns
GUTTER_CROSS = (1, 0.03)  # ... or one crossed by at most this many lines (at least 1, else 3% of the page's)
INDENT_GAP = 3.0  # indents closer than this are one step (OCR jitters by a point or two)
SUBHEAD_MAX = 60  # a subheading between entries: this short, no closing period, not a citation


def _columns(cs):
    """Column bounds [(lo, hi)] for one page's characters: split at each vertical strip of GUTTER_MIN or more that at most
    GUTTER_CROSS of the page's lines cross (a running head or page number set across the gutter: Sample T3's index), the
    page's top and foot lines left out of the count, when both sides hold at least a fifth of the characters (a stray mark
    doesn't make a column)."""
    if not cs:
        return []
    rows = {}  # a line: its characters' tops within 2 points
    for c in cs:
        rows.setdefault(round(float(c['top']) / 2), []).append(c)
    x0 = min(float(c['x0']) for c in cs)
    x1 = max(float(c.get('x1', float(c['x0']) + 1)) for c in cs)
    nb = int((x1 - x0) * 2) + 2
    cnt = [0] * nb  # half-point strips: how many lines cross each
    ks = sorted(rows)
    edge = {ks[0], ks[-1]} if len(ks) >= 5 else set()  # the page's top and foot lines (a heading over
    for k_, r in rows.items():  #   both columns, a page number centred under them: Sample T18) never count
        if k_ in edge:
            continue
        hit = set()
        for c in r:
            a = float(c['x0'])
            b = float(c.get('x1', a + 1))
            hit.update(range(int((a - x0) * 2), int((b - x0) * 2) + 1))
        for i in hit:
            cnt[i] += 1
    tol = max(GUTTER_CROSS[0], int(GUTTER_CROSS[1] * len(rows)))
    gaps, i = [], 0
    while i < nb:
        if cnt[i] > tol:
            i += 1
            continue
        j = i
        while j < nb and cnt[j] <= tol:
            j += 1
        if (j - i) / 2 >= GUTTER_MIN and i > 0 and j < nb:
            gaps.append(x0 + (i + j) / 4)
        i = j
    xs, n, cuts = [float(c['x0']) for c in cs], len(cs), []
    for g in gaps:
        left = sum(1 for a in xs if a < g)
        if min(left, n - left) >= n / 5 and len(cuts) < 2:
            cuts.append(g)
    bounds, lo = [], float('-inf')
    for g in cuts:
        bounds.append((lo, g))
        lo = g
    return bounds + [(lo, float('inf'))]


SIDE_LINES = 3  # a part of a page set in two columns: at least this many lines side by side


def _side_by_side(ls, units):
    """The lines of one page column, those of a part set in two columns (under a full-width part, where the page has no gutter
    of its own: #227) taken apart: {id(line): (left part, right part)}, each part a list of (u, k), with the group's top. Two
    columns only when the content order says so: every left part comes before every right part. A line written left to right
    before the next one is one line, whatever its gaps, and so is a year or a number standing apart (Sample T3's years)."""

    def cut(l):  # the widest gap with words on both sides: (left's end, right's start, left, right)
        cs = sorted(
            (
                (float(units[u][k]['x0']), float(units[u][k].get('x1', float(units[u][k]['x0']) + 1)), (u, k))
                for u, k in l['chars']
            )
        )
        best, end = None, cs[0][1]
        for i in range(1, len(cs)):
            if cs[i][0] - end >= GUTTER_MIN and (best is None or cs[i][0] - end > best[1] - best[0]):
                best = (end, cs[i][0], i)
            end = max(end, cs[i][1])
        if best is None:
            return None
        a, b = [c[2] for c in cs[: best[2]]], [c[2] for c in cs[best[2] :]]
        if any(sum(str(units[u][k].get('text') or '').isalpha() for u, k in s) < 3 for s in (a, b)):
            return None
        return best[0], best[1], a, b

    out, run = {}, []  # run: [(line, left part, right part)]

    def close():
        while run and not run[-1][2]:
            run.pop()  # lines after the part, on its left only: the page's own again
        if sum(bool(a and b) for _, a, b in run) >= SIDE_LINES and max(max(a) for _, a, _ in run if a) < min(
            min(b) for _, _, b in run if b
        ):
            for l, a, b in run:
                out[id(l)] = (a, b, run[0][0]['top'])
        run.clear()

    lo = hi = 0.0
    for l in sorted(ls, key=lambda l: l['top']):
        c = cut(l)
        if c is None and run and l['x'] >= hi - 2:
            run.append((l, [], l['chars']))
            continue  # one column longer than the other
        if c is None and run and l['x1'] <= lo + 2:
            run.append((l, l['chars'], []))
            continue
        if c is None:
            close()
            continue
        if run and min(hi, c[1]) - max(lo, c[0]) < GUTTER_MIN:
            close()  # the gutter moved: another part
        lo, hi = (max(lo, c[0]), min(hi, c[1])) if run else (c[0], c[1])
        run.append((l, c[2], c[3]))
    close()
    return out


def read_lines(units, visual=None, found=None, sides=False):
    """units: each unit's characters in content order (dicts with pg, x0, x1, top, bottom, text). Lines in reading order:
    [{'pg', 'col', 'x', 'top', 'bottom', 'chars': [(u, k)]}]; whitespace characters are left out of lines. visual: the pages
    to read top to bottom (None: those whose content order goes back up the page); found: a set given the pages read so.
    sides: a part of a page set in two columns is read one column at a time (_side_by_side), its right column as 'col' + 0.5."""
    by_pg = {}
    for u, cs in enumerate(units):
        for k, c in enumerate(cs):
            if str(c.get('text') or '').strip() and c.get('pg') is not None:
                by_pg.setdefault(c['pg'], []).append((u, k, c))
    lines = []
    for pg, items in by_pg.items():
        cols = _columns([c for _, _, c in items])
        open_ = {}  # col -> lines of this page and column, most recent last
        for u, k, c in items:
            x = float(c['x0'])
            col = next(i for i, (lo, hi) in enumerate(cols) if lo <= x < hi)
            top, bot = float(c['top']), float(c['bottom'])
            h = max(bot - top, 1.0)
            L = open_.setdefault(col, [])
            ln = next(
                (
                    l
                    for l in reversed(L[-6:])
                    if min(bot, l['bottom']) - max(top, l['top']) >= 0.5 * min(h, l['bottom'] - l['top'])
                ),
                None,
            )
            if ln is None:
                ln = {'pg': pg, 'col': col, 'x': x, 'x1': x, 'top': top, 'bottom': bot, 'chars': []}
                L.append(ln)
                lines.append(ln)
            ln['x'] = min(ln['x'], x)
            ln['x1'] = max(ln['x1'], float(c.get('x1', x + 1)))
            ln['chars'].append((u, k))
        for col in range(1, len(cols)):  # a line set across the gutter (a running head) stays one line, in the
            for ln in list(open_.get(col, ())):  #   column where it starts: its two sides closer than GUTTER_MIN
                h = ln['bottom'] - ln['top']
                q = next(
                    (
                        l
                        for l in open_.get(col - 1, ())
                        if ln['x'] - l['x1'] < GUTTER_MIN
                        and min(ln['bottom'], l['bottom']) - max(ln['top'], l['top'])
                        >= 0.5 * min(h, l['bottom'] - l['top'])
                    ),
                    None,
                )
                if q is None:
                    continue
                q['chars'] += ln['chars']
                q['x1'] = max(q['x1'], ln['x1'])
                open_[col].remove(ln)
                lines.remove(ln)
        for col, ls in open_.items() if sides else ():
            two = _side_by_side(ls, units)

            def side(s, c, t0):
                def box(f, n):
                    return f(float(units[u][k].get(n, float(units[u][k]['x0']) + 1)) for u, k in s)

                return {
                    'pg': pg,
                    'col': c,
                    'part': t0,
                    'x': box(min, 'x0'),
                    'x1': box(max, 'x1'),
                    'top': box(min, 'top'),
                    'bottom': box(max, 'bottom'),
                    'chars': sorted(s),
                }

            lines = [l for l in lines if id(l) not in two] + [
                side(s, c, t0) for a, b, t0 in two.values() for s, c in ((a, col), (b, col + 0.5)) if s
            ]
    inv, prev, hi = set(), {}, {}  # a page whose content order goes back up the page (an OCR layer written
    for l in sorted(lines, key=lambda l: min(l['chars'])):  # column by column: Sample T3's years, then their text, then
        a = prev.get((l['pg'], l['col']))  #   turnovers), or goes back to a column after a later one (the layer
        if a is not None and l['top'] < a['top'] - max(a['bottom'] - a['top'], l['bottom'] - l['top']):
            inv.add(l['pg'])
        if int(l['col']) < hi.get(l['pg'], 0):
            inv.add(l['pg'])  # alternating between the columns a few lines at a time: Sample T19)
        prev[(l['pg'], l['col'])] = l
        hi[l['pg']] = max(hi.get(l['pg'], 0), int(l['col']))
    if visual is not None:
        inv = set(visual)  # verify: the pages apply read so (the rebuilt tags change the order)
    if found is not None:
        found |= inv
    lines.sort(
        key=lambda l: min(l['chars'])
    )  # reading order: the order of each line's first character in content order
    if not inv:
        return lines
    out, done = [], set()  # such a page is read top to bottom instead, column by column, its pieces
    for l in lines:  #   of one printed line joined, at the place of its first line
        if l['pg'] not in inv:
            out.append(l)
            continue
        if l['pg'] in done:
            continue
        done.add(l['pg'])
        rows = []
        for r in sorted(
            (m for m in lines if m['pg'] == l['pg']),
            key=lambda m: (int(m['col']), m.get('part', m['top']), m['col'], m['top'], m['x']),
        ):
            q = rows[-1] if rows and rows[-1]['col'] == r['col'] else None
            if q is not None and min(r['bottom'], q['bottom']) - max(r['top'], q['top']) >= 0.5 * min(
                r['bottom'] - r['top'], q['bottom'] - q['top']
            ):
                q['x'] = min(q['x'], r['x'])
                q['top'] = min(q['top'], r['top'])
                q['bottom'] = max(q['bottom'], r['bottom'])
                q['chars'] = q['chars'] + r['chars']
                continue
            rows.append(dict(r))
        out += rows
    return out


def line_chars(line, units):
    """A line's characters for its text: each unit's characters in content order, the units left to right (an OCR layer may
    write a line's year after its text: Sample T3)."""
    by_u = {}
    for u, k in line['chars']:
        by_u.setdefault(u, []).append(k)
    order = sorted(by_u, key=lambda u: min(float(units[u][k]['x0']) for k in by_u[u]))
    return [units[u][k] for u in order for k in sorted(by_u[u])]


SLANT_MAX, SLANT_STEP = 0.03, 0.0005  # a scanned page set at a slant: its left edges drift up to 3 points per 100 down
SLANT_TOL, SLANT_GAIN, SLANT_LINES = (
    1.0,
    3,
    10,
)  # lines within SLANT_TOL of the margin; a slope must bring SLANT_GAIN more onto it


def _slant(ls):
    """The slope (points of x per point down the page) that brings the most of a page column's lines onto one left margin,
    or 0.0 when none brings SLANT_GAIN lines more than the column as it is (born-digital pages, straight scans). Sample
    T18: a scanned index page whose margin drifts 4 points from top to foot, its lower main entries read as indents."""
    if len(ls) < SLANT_LINES:
        return 0.0
    t0 = min(l['top'] for l in ls)

    def on(b):
        xs = sorted(l['x'] - b * (l['top'] - t0) for l in ls)
        m = next(
            (x for k, x in enumerate(xs[:-1]) if xs[k + 1] - x <= SLANT_TOL), xs[0]
        )  # the lowest x another line shares
        return sum(1 for x in xs if m <= x <= m + SLANT_TOL)

    n = round(SLANT_MAX / SLANT_STEP)
    base = on(0.0)
    best = max(((on(k * SLANT_STEP), -abs(k), k * SLANT_STEP) for k in range(-n, n + 1) if k), default=(0, 0, 0.0))
    return best[2] if best[0] >= base + SLANT_GAIN else 0.0


def _levels(lines):
    """Each line's indent level: 0 at its page column's margin, 1 and 2 at the section's first and second indent steps,
    None for a line that fits neither (ragged, centred, a stray mark). Also the number of indent steps found. A column set
    at a slant (_slant) is measured along its slope."""
    marg, xk = {}, {}
    for key in {(l['pg'], l['col']) for l in lines}:
        ls = [l for l in lines if (l['pg'], l['col']) == key]
        b, t0 = _slant(ls), min(l['top'] for l in ls)
        for l in ls:
            xk[id(l)] = l['x'] - b * (l['top'] - t0)
        xs = sorted(xk[id(l)] for l in ls)
        sup = [x for x in xs if sum(1 for y in xs if abs(y - x) <= 2.5) >= 2]
        marg[key] = min(sup) if sup else xs[0]
    d = [xk[id(l)] - marg[(l['pg'], l['col'])] for l in lines]
    ind = sorted(v for v in d if ALIGN_INDENT[0] <= v <= ALIGN_INDENT[1])
    steps, cur = [], []
    for v in ind:
        if cur and v - cur[-1] > INDENT_GAP:
            steps.append(cur)
            cur = []
        cur.append(v)
    if cur:
        steps.append(cur)
    steps = [st for st in steps if len(st) >= max(2, 0.03 * len(lines))][:2]
    lv = []
    for v in d:
        if v < ALIGN_INDENT[0]:
            lv.append(0)
            continue
        lv.append(next((i + 1 for i, st in enumerate(steps) if st[0] - 0.5 <= v <= st[-1] + 0.5), None))
    return lv, len(steps)


EDGE_HEAD = re.compile(
    r'^\d{0,4}[^a-z0-9]{0,2}(?:[a-z]+)?(?:index|bibliography|references|literaturecited|workscited|sources)(?:in[a-z]+)?\d{0,4}$'
)
EDGE_NUM = re.compile(r'^\d{1,4}$')


def edge_heads(lines, txt):
    """The lines that are a page's running head or page number inside the section (an OCR layer or auto-tagger kept them as
    text: Samples T3, T5, T7): at the very top or bottom of their page, reading (spaces left out) as the running head's
    words with or without a page number ("INDEX", "604 SUBJECT INDEX", "1916 LITERAT U RE CITED IN SUPPLEMENT"), or as a
    page number alone with no other line at its height."""
    out, by_pg = set(), {}
    for i, l in enumerate(lines):
        by_pg.setdefault(l['pg'], []).append(i)
    for pg, ii in by_pg.items():
        if len(ii) < 3:
            continue
        top, bot = min(lines[i]['top'] for i in ii), max(lines[i]['bottom'] for i in ii)
        band = [
            i
            for i in ii
            if lines[i]['top'] <= top + max(2.0, lines[i]['bottom'] - lines[i]['top'])
            or lines[i]['bottom'] >= bot - max(2.0, lines[i]['bottom'] - lines[i]['top'])
        ]
        t_ = {i: re.sub(r'\s+', '', txt[i]).lower() for i in band}
        words = {i for i in band if EDGE_HEAD.match(t_[i])}
        out |= words
        for i in band:
            l = lines[i]
            if (
                i not in words
                and EDGE_NUM.match(t_[i])
                and not any(
                    j != i
                    and j not in words
                    and min(l['bottom'], lines[j]['bottom']) - max(l['top'], lines[j]['top']) > 0
                    for j in ii
                )
            ):
                out.add(i)  # alone at its height, or beside the running head's words
    return out


PUBLISHER = re.compile(r'\b(?:Press|Journal|Publish\w*|Books)\b|\b(?:vol|no|pp)\.', re.I)


def _author_runs_on(text):
    """An author-date list's margin line (its works stand a step in) that isn't the whole of its author, told only when the
    next line stands on the margin too, so no work follows it: names with no year, page range, publisher or "See …" ("Hale,
    John, Ruth Moreno, K." over "Baker, and T. Ford"). A closing period says nothing: initials end in one."""
    return not (YEAR.search(text) or VOL_PAGES.search(text) or SEE.search(text) or PUBLISHER.search(text)) and bool(
        re.search(r'[^\W\d_]{2}', text)
    )


NOTE_MARK = re.compile(r'^[*†‡•]')  # a note's mark; "•" is how OCR reads some asterisks
NOTE_SPACE = 1.5  # the note stands this many of its own line steps or more under the list


def column_notes(lines, txt, lv, edge):
    """A note under a column of a hanging-indent bibliography ("* An asterisk marks …"), told by its shape: its first line is
    indented and its others stand on the margin, the other way round from an entry (#227). {first line: [its lines]}, for a note of
    two lines or more that ends its column, below more space than its own lines have. An entry led by the same mark starts on the
    margin; a turnover led by one stands close under its line or ends its entry's sentence; and a line below that opens as an entry,
    or a publisher's or journal's words in it (CITE: a turnover over a work listed by title), makes it no note."""
    out, by_col = {}, {}
    for i, l in enumerate(lines):
        if i not in edge:
            by_col.setdefault((l['pg'], l['col']), []).append(i)
    for ii in by_col.values():
        a = next(
            (k for k in range(len(ii) - 1, 0, -1) if lv[ii[k]] != 0), None
        )  # the column's last line off the margin
        if (
            a is None
            or a == len(ii) - 1
            or not lv[ii[a]]
            or not NOTE_MARK.match(txt[ii[a]])
            or txt[ii[a]].endswith('.')
        ):
            continue
        above, first, last = (lines[ii[k]]['top'] for k in (a - 1, a, -1))
        if first - above < NOTE_SPACE * (last - first) / (len(ii) - 1 - a):
            continue
        if not any(opens_entry(txt[i]) for i in ii[a + 1 :]) and not CITE.search(' '.join(txt[i] for i in ii[a:])):
            out[ii[a]] = ii[a:]
    return out


REMARKS = 3  # as many such blocks, one or more for every REMARK_EACH entries, are the entries' own remarks
REMARK_EACH = 5
ENDED = re.compile(r'[.!?)\]][)\]"”’]*$')  # a finished sentence or entry


def _column(line: dict[str, Any]) -> tuple[Any, Any]:
    return line['pg'], line['col']


def _line_steps(lines: list[dict[str, Any]], on: list[int]) -> dict[int, float]:
    """{line: how far it stands under the line before it}, for two lines of one column."""
    return {
        below: lines[below]['top'] - lines[above]['top']
        for above, below in zip(on, on[1:])
        if _column(lines[above]) == _column(lines[below]) and lines[below]['top'] > lines[above]['top']
    }


def _paragraphs(
    lines: list[dict[str, Any]], txt: list[str], rest: list[int], spaced: set[int], starts: set[int]
) -> list[list[int]]:
    """The paragraphs from the first of these lines up to the next line that starts an entry: a new one at every line in spaced. They end with
    their column when its last line ends a sentence."""
    found = [[rest[0]]]
    for above, line in zip(rest, rest[1:]):
        if line in starts or _column(lines[line]) != _column(lines[above]) and ENDED.search(txt[above]):
            break
        if line in spaced:
            found.append([])
        found[-1].append(line)
    return found


def spaced_notes(lines: list[dict[str, Any]], txt: list[str], starts: set[int], skip: set[int]) -> dict[int, list[int]]:
    """A note of prose between the entries of a hanging-indent bibliography, all its lines set in as the entries' second lines are, so
    that only the space above it tells it from the entry it stands under (#227). {first line: [its lines]}, for a block of two lines or
    more: NOTE_SPACE times the usual step to a second line, or more, below the last line of a finished entry in its column, up to the next
    line that starts an entry, and prose with nothing of a citation in it (prose_paragraph). A further paragraph after it is one of the
    note's own when it is such prose too, also on a single line; any other, as a publisher's line with its year, is not (read_entries
    makes it an entry). A note that stops in mid-sentence at its column's end goes on in the next. In an annotated bibliography the
    entries' own remarks stand so: where they are many (REMARKS, REMARK_EACH) they stay with their entries.
    starts: the lines that begin an entry (at any indent); skip: running heads, authors' names and other lines that are no part of one."""
    on = [i for i in range(len(lines)) if i not in skip]
    steps = _line_steps(lines, on)
    usual = [step for line, step in steps.items() if line not in starts]
    if not usual:
        return {}
    wide = NOTE_SPACE * statistics.median(usual)
    spaced = {line for line, step in steps.items() if step >= wide and line not in starts}
    notes, k = {}, 1
    while k < len(on):
        if on[k] not in spaced or not ENDED.search(txt[on[k - 1]]):
            k += 1
            continue
        paragraphs = _paragraphs(lines, txt, on[k:], spaced, starts)
        prose = [prose_paragraph(' '.join(txt[line] for line in paragraph), 0) for paragraph in paragraphs]
        if prose[0] and len(paragraphs[0]) > 1:
            notes.update((paragraph[0], paragraph) for paragraph, is_prose in zip(paragraphs, prose) if is_prose)
        k += sum(map(len, paragraphs))
    many = len(notes) >= REMARKS and REMARK_EACH * len(notes) >= len(starts)
    return {} if many else notes


def read_entries(kind, units, text_of, author_heads=False, visual=None):
    """The section's printed entries, read from its lines. kind 'bib': an entry starts at a line on its column's margin and
    runs through the indented lines under it (a hanging indent). kind 'index': a main entry starts on the margin, a
    subentry one indent step in, turnover lines a further step (with one step only, an indented line after a line that
    ends on a page reference is a subentry, else a turnover). A short line with no closing period that is no citation,
    standing between entries, is a subheading: an entry of its own kind 'head', never wrapped as an entry. So is a note under
    a bibliography's column (column_notes) or between its entries (spaced_notes), all its lines together.
    text_of(chars) gives a line's text. Returns {'entries': [{'kind': 'entry' | 'head', 'lines': n, 'parts': [(u, first,
    last)]}], 'fit': share of lines on the margin or an indent step, 'tangled': [entry indexes whose characters a unit
    holds out of order], 'lines': n}. A unit that holds characters of several entries gives one part per entry.
    author_heads (a bibliography whose authors' names are tagged as headings, Sample T3): on a page column whose works are led
    by their years, a line left of the years' column is an author's name, an entry of kind 'head' left out of the line-up,
    and each work (its year's line and the lines under it) is an entry. visual: as read_lines(); the pages read top to
    bottom are returned as 'visual_pages' when there are any."""
    vis = set()
    lines = read_lines(units, visual, vis, sides=kind == 'bib')
    if not lines:
        return {'entries': [], 'fit': 0.0, 'tangled': [], 'lines': 0}
    txt = [norm(text_of(line_chars(l, units))) for l in lines]
    auth = set()
    if author_heads and kind == 'bib':
        for key in {(l['pg'], l['col']) for l in lines}:
            on = [i for i, l in enumerate(lines) if (l['pg'], l['col']) == key]
            yx = [lines[i]['x'] for i in on if YEAR_LEAD.match(txt[i])]
            sup = [x for x in yx if sum(1 for y in yx if abs(y - x) <= 2.5) >= 2]
            if sup:
                auth.update(i for i in on if lines[i]['x'] < min(sup) - ALIGN_INDENT[0])
    rest = [i for i in range(len(lines)) if i not in auth]
    lv_, nsteps = _levels([lines[i] for i in rest])
    lv = [None] * len(lines)
    for i, v in zip(rest, lv_):
        lv[i] = v
    one = [
        i for i in range(len(lines)) if lv[i] == 1
    ]  # author-date (Sample T14, T3): the author on the margin, each work one
    ad = (
        kind == 'bib'
        and nsteps == 2
        and len(one) >= 3
        and sum(1 for i in one if YEAR_LEAD.match(txt[i])) >= AD_SHARE * len(one)
    )  # step in,
    #   led by its year, its turnovers a step further: one entry per author block
    m0 = [
        i for i in range(len(lines)) if lv[i] == 0
    ]  # a numbered list ("(1)", "12."): a margin line that isn't numbered is
    nums = [
        int(NUM_LEAD.match(txt[i]).group(1)) for i in m0 if NUM_LEAD.match(txt[i])
    ]  #   a turnover (Sample T1: numbered
    numbered = (
        kind == 'bib'
        and len(nums) >= max(3, NUM_LINES * len(m0))
        and sum(1 for a, b in zip(nums, nums[1:]) if b == a + 1) >= NUM_SHARE * (len(nums) - 1)
    )  #   references set either way)
    last_num = max((i for i in m0 if NUM_LEAD.match(txt[i])), default=-1)
    cnt = collections.Counter(lv[i] for i in rest)  # a hanging indent with two steps: the one more lines sit on is the
    tstep = (
        2 if kind == 'bib' and not ad and not numbered and nsteps == 2 and cnt[2] > cnt[1] else 1
    )  # turnovers' (Sample
    #   T11: an archive list set 9 points in at the end, the citations' turnovers 18 points in)
    rep = (
        set()
        if kind != 'bib' or ad or numbered or nsteps < 2 or tstep == 2
        else {i for i in rest if lv[i] == 2 and i and REPEAT_LEAD.match(txt[i])}
    )
    if kind == 'bib' and not ad and not numbered:  # at any indent step: a line that opens with the lost dash's period
        rep |= {
            i for i in rest if i and lv[i] and DASH_LOST.match(txt[i])
        }  # a hanging indent with the repeated author's works
        #   a step further in, their dash drawn or not read (Sample T32, T33): each starts
    edge = edge_heads(lines, txt)
    more = set()  # author-date: a margin line the author above it runs on into (#227)
    if ad:
        for a, b in zip(rest, rest[1:]):
            if (
                lv[a] == 0 == lv[b]
                and a not in edge
                and b not in edge
                and not running_head(txt[a])
                and _author_runs_on(txt[a])
            ):
                more.add(b)
    notes = column_notes(lines, txt, lv, edge) if kind == 'bib' and not ad and not numbered else {}
    spaced = {}
    if kind == 'bib' and not ad:
        skip = edge | auth | {i for ii in notes.values() for i in ii} | {i for i in rest if running_head(txt[i])}
        spaced = spaced_notes(lines, txt, {i for i in rest if lv[i] == 0 or i in rep}, skip)
        notes = {**spaced, **notes}
    noted = {i for ii in notes.values() for i in ii}
    ent, cur = [], None  # ent: [{'kind', 'lines': [line indexes]}]

    def is_sub(i):
        t = txt[i]
        if i in more or i + 1 in more:
            return False
        if not t or len(t) > SUBHEAD_MAX or t.endswith('.') or bib_like(t) or index_signal(t):
            return False
        if numbered and NUM_LEAD.match(t):
            return False  # "(4) A. Benvenuti, et al., Phys. Rev. 34;": a numbered entry
        nxt_new = i + 1 >= len(lines) or lv[i + 1] == 0
        prev_end = i == 0 or txt[i - 1].endswith(('.', ')')) or (kind == 'index' and bool(PAGE_REF.search(txt[i - 1])))
        return (
            nxt_new
            and prev_end
            and (kind == 'bib' or letter_heading(t) or len(t.split()) <= 4 and lv[i] == 0 and i + 1 < len(lines))
        )

    for i, l in enumerate(lines):
        if i in noted:  # an entry carried over the page goes on past it, as past a running head
            if i in notes:
                ent.append({'kind': 'head', 'lines': notes[i]})
            if i in spaced:  # the entry above it was finished: a line after it is no part of that one
                cur = None
            continue
        if (
            i in edge or running_head(txt[i]) and not (i in auth or is_sub(i))
        ):  # a running head the auto-tagger put in a paragraph
            ent.append({'kind': 'head', 'lines': [i]})
            continue  # (Sample T14, p.214): a paragraph of its own, never wrapped; an
            #   entry carried over the page goes on past it (Sample T11: apply leaves a running head's own paragraph out, verify reads it)
        if i in auth or is_sub(i):
            ent.append({'kind': 'head', 'lines': [i]})
            cur = None
            continue
        new = (
            i in rep
            or lv[i] == 0
            and (
                not numbered
                or bool(NUM_LEAD.match(txt[i]))
                or (i > last_num and txt[i - 1].endswith('.') and (bio_like(txt[i]) or not bib_signal(txt[i])))
            )
        )
        #   ^ after the last numbered entry, a line after a full stop that reads as a note (not a citation) starts its own
        if i in more:
            new = False
        if kind == 'index' and lv[i] == 1:  # the line above it, past a running head or page number between them (#227:
            up = next(
                (txt[x] for x in range(i - 1, -1, -1) if x not in edge), None
            )  #   an index entry's list goes on over a page)
            new = nsteps >= 2 or up is None or bool(PAGE_REF.search(up))
        if new or cur is None:
            cur = {'kind': 'entry', 'lines': [i]}
            ent.append(cur)
        else:
            cur['lines'].append(i)
    of = {}  # (u, k) -> entry index
    for e_i, e in enumerate(ent):
        for i in e['lines']:
            for uk in lines[i]['chars']:
                of[uk] = e_i
    parts, tangled = [[] for _ in ent], set()
    for u, cs in enumerate(units):
        seq = []  # entry index per character; whitespace takes its neighbour's
        for k in range(len(cs)):
            seq.append(of.get((u, k)))
        last = None
        for k in range(len(seq)):
            if seq[k] is None:
                seq[k] = last
            else:
                last = seq[k]
        nxt = None
        for k in range(len(seq) - 1, -1, -1):
            if seq[k] is None:
                seq[k] = nxt
            else:
                nxt = seq[k]
        if not seq or seq[0] is None:
            continue  # a unit with no characters on a line: apply.py places it by its neighbours
        k0 = 0
        for k in range(1, len(seq) + 1):
            if k == len(seq) or seq[k] != seq[k0]:
                if parts[seq[k0]] and parts[seq[k0]][-1][0] == u:
                    tangled.add(seq[k0])
                if k < len(seq) and seq[k] < seq[k0]:
                    tangled.update((seq[k], seq[k0]))
                parts[seq[k0]].append((u, k0, k - 1))
                k0 = k
    fit = sum(
        1 for i in rest if lv[i] is not None and (kind == 'index' or ad or lv[i] in (0, tstep) or i in rep)
    ) / max(len(rest), 1)

    def longest(e):  # author-date: the longest work (from one year-led line to the next)
        if not ad:
            return len(e['lines'])
        runs, cur = [], 0
        for i in e['lines']:
            if lv[i] == 1 and cur:
                runs.append(cur)
                cur = 0
            cur += 1
        return max(runs + [cur])

    def work(e):  # author-date: the block cut at each work's first line (longest_work())
        ps = []
        for i in e['lines']:
            if not ps or lv[i] == 1 and YEAR_LEAD.match(txt[i]):
                ps.append([])
            ps[-1].append(txt[i])
        n = longest_work([' '.join(p) for p in ps]) if ad and e['kind'] == 'entry' else None
        return {'work': n} if n else {}

    def order(e):  # the entry's units as printed: line by line, each line's units left to right
        seen = []
        for i in e['lines']:
            by_u = {}
            for u, k in lines[i]['chars']:
                by_u.setdefault(u, []).append(float(units[u][k]['x0']))
            seen += [u for u in sorted(by_u, key=lambda u: min(by_u[u])) if u not in seen]
        return seen

    return {
        'entries': [
            {
                'kind': e['kind'],
                'lines': len(e['lines']),
                'parts': p,
                'order': order(e),
                **({'longest': longest(e)} if ad else {}),
                **work(e),
            }
            for e, p in zip(ent, parts)
        ],
        'fit': fit,
        'tangled': sorted(tangled),
        'lines': len(lines),
        **({'layout': 'author-date'} if ad else {}),
        **({'visual_pages': sorted(vis)} if vis else {}),
    }


def bib_subhead(text, prev):
    """A subheading between a bibliography's entries ("Published Sources cited in Western languages", fishers), whatever
    its indent: short, no digit, no closing period, not a citation, after an entry that ends with a period. Left out of the
    line-up check, so the entry above it is read as complete; never wrapped."""
    t, pv = norm(text), norm(prev)
    return (
        0 < len(t) <= SUBHEAD_MAX
        and not re.search(r'\d', t)
        and not t.endswith(('.', ')', ',', ';', ':'))
        and not bib_like(t)
        and not index_signal(t)
        and pv.endswith(('.', ')'))
    )


SHORT_HEADS = {
    'workscited',
    'references',
    'bibliography',
}  # a section under fewer than BIB_MIN entries counts only under these


def longest_work(pieces):
    """An author's block in an author-date list, cut before each line led by a year: the characters of its longest work, the author's name
    counted with the first (#227). None when there is one work, or when any piece doesn't read as a citation: cites_like(), with a
    publisher's or a journal's words (CITE, VOL_PAGES) and no in-text citation or prose verb. A note in prose can hold a line that happens
    to begin with a year ("1898 the United States …"), so its halves are never measured apart."""
    ps = [norm(p) for p in pieces]
    prose = lambda t: bool(PROSE_CITE.search(t) or PROSE_VERB.search(t))
    lead = '' if not ps or YEAR_LEAD.match(ps[0]) else ps.pop(0)
    if len(ps) < 2 or len(lead) > PIECE_MAX or prose(lead):
        return None
    if not all(cites_like(t) and (CITE.search(t) or VOL_PAGES.search(t)) and not prose(t) for t in ps):
        return None
    return max(len(f'{lead} {ps[0]}'.strip()), *(len(t) for t in ps[1:]))


def wrappable(text, work=None):
    """An entry that may get a BibEntry: not prose-length, and with at least 3 letters (a lone year or page number, a piece of an
    entry the auto-tagger cut off, is left as it is). work: the length of an author's longest work (longest_work()), measured in
    place of the whole block: an author with many works has a long block that is no prose."""
    t = norm(text)
    return min(len(t), work or len(t)) <= BIB_LONG and sum(c.isalpha() for c in t) >= 3


def _bare_work(text):
    """A work named by its title alone, as a rebuilt entry above a bibliography's first citation (#227): it closes with a
    period and holds no prose verb or in-text citation, unlike a note to the reader or a subheading."""
    t = norm(text)
    return t.endswith('.') and wrappable(t) and not (PROSE_VERB.search(t) or PROSE_CITE.search(t) or bio_like(t))


def _name_lists(ix, blocks, tx):
    """The paragraphs of a bibliography that list people, not works ("Interviews and Conversations", #227): a stretch from one
    heading or subheading to the next where every paragraph holds only names, NAMES_MIN of them or more in all."""
    out, run, n = {}, [], 0
    for m in [*ix, None]:
        t = '' if m is None else tx(m)
        edge = m is None or blocks[m]['kind'] == 'head' or not names_only(t) and bib_subhead(t, '.')
        if not edge:
            if run is not None:
                k = names_only(t)
                run, n = (run + [m], n + k) if k else (None, 0)
            continue
        if run and n >= NAMES_MIN:
            out.update({x: 'names' for x in run})
        run, n = [], 0
    return out


def untagged(es, wrap, first, blocks, tx):
    """The printed entries of a section that get no BibEntry, for the report (#227): paragraphs lined() keeps as entries that plan() doesn't
    wrap, [{'page', 'starts', 'pieces'}]. first: each one's place on its first line (alignment()). One that doesn't start at the entry margin,
    right after another without a tag, is a piece of that entry ('pieces': how many, when more than one). A contributor's note, a paragraph
    with spoken text, one that holds the publisher's own BibEntry ('own') and a subheading a rebuild made are no such entries."""
    out, on, wrap = [], False, set(wrap)
    for e in es:
        if e in wrap or any(blocks[e].get(k) for k in ('spoken', 'nowrap', 'own')) or bio_like(tx(e)) or not tx(e):
            on = False
            continue
        if on and first.get(e) != 'start':
            out[-1]['pieces'] = out[-1].get('pieces', 1) + 1
            continue
        out.append({'page': blocks[e].get('page'), 'starts': tx(e)[:40]})
        on = True
    return out


def plan(blocks, npages, text, toc_pages=(), chars=None, running=None):
    """chars(i): block i's characters (apply.py's own), for the line-up check of each bibliography; None leaves it out.
    running: [(page, text)] of the running heads apply.py left out of the blocks (running_head()), read only where an index
    may go on past a heading (index_goes_on)."""
    toc = set(toc_pages or ())
    out = {
        'sections': [],
        'refused': [],
        'rebuild': [],
    }  # rebuild: sections whose entries apply.py may read again from the
    #   lines (review 08 §3 A): refused bibliographies (entries_not_aligned)
    #   and every tier 2 index (its paragraphs may hold many entries)
    used = set()  # blocks a section took (tier 1 first)
    T = {}

    def tx(i):
        if i not in T:
            T[i] = norm(text(i))
        return T[i]

    def entries_of(ix):
        return [i for i in ix if blocks[i]['kind'] == 'entry']

    def refuse(kind, tier, head, page, why, n):
        out['refused'].append(
            {
                'kind': kind,
                'tier': tier,
                'heading': tx(head) if head is not None else None,
                'page': page,
                'why': why,
                'entries': n,
            }
        )

    def pages(ix):
        ps = [blocks[i]['page'] for i in ix if blocks[i].get('page')]
        return [min(ps), max(ps)] if ps else None

    def lined(es, tier, head, page, short_ok=False):
        """A bibliography's entries checked against the printed ones (chars given): trailing paragraphs that don't hang, or
        that read as a contributor's note, are left out of the section; then (es, complete entries, alignment record, where
        each entry's first line starts), or None when refused (entries_not_aligned, or too_few_entries for a short section that doesn't qualify)."""
        if chars is None:
            return es, set(es), None, {}
        al = alignment([chars(e) for e in es])
        for n_, e in enumerate(es):  # a paragraph apply.py rebuilt from the lines holds one printed entry, lined up
            if blocks[e].get('read'):
                al[n_] = {**al[n_], 'first': 'start', 'starts': 0, 'hangs': True, 'complete': True}  # by that read
        k = k0 = len(es)
        while k and (bio_like(tx(es[k - 1])) or not al[k - 1]['hangs']):
            k -= 1
        cut = sum(1 for e in es[k:] if AUTHOR_LEAD.match(norm(tx(e))) and bib_signal(tx(e)) and not bio_like(tx(e)))
        # ^ citations the trim left out (a contributor's note never opens with an author and a comma: "Sean Connelly (b. 1984, …")
        es, al = es[:k], al[:k]
        if al:
            al[-1]['complete'] = al[-1]['first'] == 'start' and al[-1]['starts'] == 0  # the section ends after it
        good = {e for e, a in zip(es, al) if a['complete'] and not bio_like(tx(e))}
        if not es:  # nothing left but contributors' notes, or paragraphs holding several entries
            out['refused'].append(
                {
                    'kind': 'bib',
                    'tier': tier,
                    'heading': tx(head) if head is not None else None,
                    'page': page,
                    'why': 'entries_not_aligned',
                    'entries': k0,
                    'complete': 0,
                }
            )
            return None
        if (
            len(es) < BIB_MIN <= len(es) + cut and tier == 2
        ):  # cut short by the trim, not short as printed (Sample T9: a
            out['refused'].append(
                {
                    'kind': 'bib',
                    'tier': tier,
                    'heading': tx(head) if head is not None else None,
                    'page': page,
                    'why': 'entries_not_aligned',
                    'entries': len(es) + cut,
                    'complete': len(good),
                }
            )
            return None  #   14-item numbered list, 1 left; contributors' notes trimmed don't count)
        if len(es) < BIB_MIN and tier == 2 and not (short_ok and all(bib_signal(tx(e)) for e in es)):
            refuse('bib', tier, head, page, 'too_few_entries', len(es))
            return None
        if len(good) < (len(es) if len(es) < BIB_MIN else ALIGN_MIN * len(es)):  # a short section: every entry lines up
            out['refused'].append(
                {
                    'kind': 'bib',
                    'tier': tier,
                    'heading': tx(head) if head is not None else None,
                    'page': page,
                    'why': 'entries_not_aligned',
                    'entries': len(es),
                    'complete': len(good),
                }
            )
            return None
        return es, good, {'entries': len(es), 'complete': len(good)}, {e: a['first'] for e, a in zip(es, al)}

    # tier 1, bibliography: runs of entries in a bibliography style (each of sands' chapter-end WORKS CITED is its own run)
    i, n = 0, len(blocks)
    while i < n:
        b = blocks[i]
        if not (b['kind'] == 'entry' and b.get('custom') and style_kind(b['style']) == 'bib'):
            i += 1
            continue
        j = i
        while (
            j < n
            and blocks[j]['kind'] == 'entry'
            and blocks[j].get('custom')
            and style_kind(blocks[j]['style']) == 'bib'
        ):
            j += 1
        run = list(range(i, j))
        i = j
        head = run[0] - 1 if run[0] > 0 and blocks[run[0] - 1]['kind'] == 'head' else None
        if len(run) < T1_MIN:
            refuse('bib', 1, head, blocks[run[0]]['page'], 'too_few_entries', len(run))
            continue
        if sum(bib_signal(tx(k)) for k in run) / len(run) < T1_SIGNAL:
            refuse('bib', 1, head, blocks[run[0]]['page'], 'low_signal', len(run))
            continue
        ln = lined(run, 1, head, blocks[run[0]]['page'])
        used.update(run)
        if ln is None:
            continue
        es1, good, arec, first = ln
        wrap = [k for k in es1 if k in good and not blocks[k].get('spoken') and wrappable(tx(k))]
        loose = untagged(es1, wrap, first, blocks, tx)
        out['sections'].append(
            {
                'kind': 'bib',
                'tier': 1,
                'heading': tx(head) if head is not None else None,
                'head': head,
                'members': run,
                'wrap': wrap,
                'pages': pages(run),
                **({'untagged': loose} if loose else {}),
                'entries': len(es1),
                **({'aligned': arec} if arec else {}),
            }
        )

    # tier 1, index: runs of entries in an index style; unstyled entries between them are taken in (a few, on the same pages),
    # letter headings too; any other heading, a page gap or too many unstyled entries ends the run
    i = 0
    while i < n:
        b = blocks[i]
        if not (b['kind'] == 'entry' and b.get('custom') and style_kind(b['style']) == 'index') or i in used:
            i += 1
            continue
        run, last, gap, j = [i], i, 0, i + 1
        while j < n:
            c = blocks[j]
            if c['kind'] == 'head' and not inert_heading(tx(j), 'index'):
                break
            if c.get('page') and blocks[last].get('page') and c['page'] - blocks[last]['page'] > IDX_GAP_PAGES:
                break
            if c['kind'] == 'entry' and c.get('custom') and style_kind(c['style']) == 'index':
                run.append(j)
                last, gap = j, 0
            elif c['kind'] == 'entry':
                gap += 1
                if gap > IDX_GAP_ENTRIES:
                    break
            j += 1
        members = list(range(run[0], last + 1))
        i = last + 1
        head = (
            run[0] - 1
            if run[0] > 0 and blocks[run[0] - 1]['kind'] == 'head' and heading_kind(tx(run[0] - 1)) == 'index'
            else None
        )
        if head is not None:
            members = [head] + members
        es = entries_of(members)
        if len(run) < T1_MIN:
            refuse('index', 1, head, blocks[run[0]]['page'], 'too_few_entries', len(es))
            continue
        if sum(index_entry(tx(k)) for k in es) / len(es) < T1_SIGNAL:
            refuse('index', 1, head, blocks[run[0]]['page'], 'low_signal', len(es))
            continue
        used.update(members)
        out['sections'].append(
            {
                'kind': 'index',
                'tier': 1,
                'heading': tx(head) if head is not None else None,
                'head': head,
                'members': members,
                'pages': pages(members),
                'entries': len(es),
            }
        )

    # tier 2: a Bibliography / References / Works Cited / Index heading, then the shape of what follows it
    read = set()  # headings inside a section already read

    def index_goes_on(j, h):
        """Inside an index, heading j that would end it doesn't when the index's own heading repeats (a running head) by the
        end of the next page, with most entries on the way holding a page reference: the index goes on past it. The running
        head may be one apply.py left out of the blocks ("102 INDEX", Sample T13): atop heading j's page or the next."""
        pj, hp = blocks[j].get('page'), blocks[h].get('page')
        if not pj:
            return False
        es_, rep = [], None
        for m in range(j + 1, n):
            pm = blocks[m].get('page') or pj
            if pm > pj + 1:
                break
            if blocks[m]['kind'] == 'entry':
                es_.append(m)
                continue
            if heading_kind(tx(m)):
                rep = repeated_head(tx(m), tx(h), pm, hp)
                break
        if rep is None:  # no heading of a kind by the end of the next page: a left-out running head?
            rep = any(
                p and pj <= p <= pj + 1 and repeated_head(running_heading(t) or '', tx(h), p, hp)
                for p, t in running or ()
            )
        return (
            bool(rep)
            and bool(es_)
            and sum(bool(index_entry(tx(e)) or REF_IN.search(tx(e))) for e in es_) >= INDEX_ON * len(es_)
        )

    def refs_follow(j):
        """Review 08 R2: do the entries after block j hold page references, as an index's do? The rest of j's page, or,
        when j ends its page, the first 5 entries of the next one."""
        pj = blocks[j].get('page')
        es_ = [m for m in range(j + 1, n) if blocks[m]['kind'] == 'entry' and blocks[m].get('page') == pj]
        if not es_:
            es_ = [
                m for m in range(j + 1, n) if blocks[m]['kind'] == 'entry' and pj and blocks[m].get('page') == pj + 1
            ][:5]
        return bool(es_) and sum(bool(index_entry(tx(e)) or REF_IN.search(tx(e))) for e in es_) >= INDEX_ON * len(es_)

    def last_entry_page(h, j):
        return next(
            (blocks[m].get('page') for m in range(j - 1, h, -1) if blocks[m]['kind'] == 'entry'), blocks[h].get('page')
        )

    top, seen_pg, entry_on = [False] * n, None, False  # a block above every entry of its page: where running heads sit
    for i_, b_ in enumerate(blocks):
        if b_.get('page') != seen_pg:
            seen_pg, entry_on = b_.get('page'), False
        top[i_] = not entry_on
        if b_['kind'] == 'entry':
            entry_on = True
    for h, b in enumerate(blocks):
        if b['kind'] != 'head' or h in used or h in read:
            continue
        k = heading_kind(tx(h))
        if k is None:
            continue
        lvl = b.get('level')
        j = h + 1
        while j < n:
            c = blocks[j]
            if (c['kind'] == 'head' or top[j]) and end_matter(
                tx(j)
            ):  # "About the Author", a series list: the book's end;
                if not (k == 'index' and (index_goes_on(j, h) or refs_follow(j))):
                    break  # inside an index, only when no page
                    #   references follow (an entry "… Series" atop a page: R2)
            if c['kind'] == 'head':
                if heading_kind(tx(j)):
                    if repeated_head(tx(j), tx(h), c.get('page'), b.get('page')) and (
                        k == 'index' or (top[j] and c.get('page') == (last_entry_page(h, j) or 0) + 1)
                    ):
                        j += 1
                        continue  # a running head: the section goes on (a bibliography's
                    break  #   only atop the page after its last entry: R3)
                if (
                    k == 'bib' and top[j] and len(tx(j)) <= 80 and RUN_NUM.match(norm(tx(j)))
                ):  # the book's running head with its
                    nx = [x for x in range(j + 1, min(n, j + 8)) if blocks[x]['kind'] == 'entry'][
                        :3
                    ]  #   page number tagged a
                    if nx and sum(bool(AUTHOR_LEAD.match(norm(tx(x))) and bib_signal(tx(x))) for x in nx) >= min(
                        2, len(nx)
                    ):
                        j += 1
                        continue
                    #   heading, citations led by an author below it (Sample U29; for example "444 Harbor Light and Coastal
                    #   Almanac" ended a chapter's References)
                if (
                    k == 'index' and top[j] and len(tx(j)) <= TOP_HEAD and re.search(r'\d', tx(j))
                ):  # an OCR'd running head ("ln~x
                    nx = next(
                        (x for x in range(j + 1, min(n, j + 6)) if blocks[x]['kind'] == 'entry'), None
                    )  #   418"), when the
                    if nx is not None and (index_entry(tx(nx)) or REF_IN.search(tx(nx))):
                        j += 1
                        continue  #   index goes on below it
                if (
                    k == 'index'
                    and c.get('page') == b.get('page')
                    and not any(blocks[x]['kind'] == 'entry' for x in range(h + 1, j))
                ):
                    nx = [x for x in range(j + 1, min(n, j + 8)) if blocks[x]['kind'] == 'entry'][
                        :5
                    ]  # a heading between the
                    if nx and sum(bool(index_entry(tx(x)) or REF_IN.search(tx(x))) for x in nx) >= INDEX_ON * len(
                        nx
                    ):  #   index's
                        j += 1
                        continue  #   heading and its first entry, entries below: a credit line or subtitle ("PREPARED
                        #   BY …" tagged H2 under an "Index" set as a paragraph, Sample U71)
                if not inert_heading(tx(j), k) and (lvl is None or c.get('level') is None or c['level'] <= lvl):
                    if k == 'index' and index_goes_on(j, h):
                        j += 1
                        continue  # an entry tagged as a heading ("Tree", Sample T7)
                    break
            j += 1
        apart = {}  # paragraphs of a bibliography that are no entries: {block: 'prose' | 'names'}
        if k == 'bib':  # R3: a bibliography ends before 3 entries in a row that don't read as citations
            seen, run0, cnt, full = (
                False,
                None,
                0,
                0,
            )  #   (the next chapter's title and body, when its title isn't tagged a heading)
            ents_ = [m for m in range(h + 1, j) if blocks[m]['kind'] == 'entry']
            cite_ = [bool(cites_like(tx(m)) or blocks[m].get('rebuilt')) for m in ents_]
            for q, m in enumerate(ents_):
                t_ = norm(tx(m))
                ahead = cite_[q + 1 : q + 1 + BIB_AHEAD]
                goes_on = 2 * len(ahead) >= BIB_AHEAD and 2 * sum(ahead) >= len(
                    ahead
                )  # #227: the list goes on past a subheading, a
                #   note or a few authors' lines set apart from their works, when at least half of the next 12 entries cite
                if seen and (
                    closes_list(t_, tx(ents_[q - 1]))
                    or not goes_on
                    and chapter_title(t_, tx(ents_[q + 1]) if q + 1 < len(ents_) else None)
                ):
                    j = m if run0 is None else run0
                    break  # the next chapter's title, set as a paragraph (review 10 F1)
                if cite_[q]:  # opens as an entry, or a short piece of one (a work's year
                    seen, run0, cnt, full = True, None, 0, 0
                    continue  #   alone, its "22:249-270": Sample T3); rebuilt from the lines
                if not seen:
                    continue
                if run0 is None:
                    run0 = m
                cnt += 1
                full += prose_paragraph(t_)
                if full >= BIB_RUN_END or cnt >= BIB_RUN_END and not goes_on:
                    j = run0
                    break  # 3 full paragraphs: a chapter's body,
        while j - 1 > h and blocks[j - 1]['kind'] == 'head' and NUMBER.match(tx(j - 1)):
            j -= 1  # the next chapter's number: not the section's
        members = [h] + list(range(h + 1, j))
        es = entries_of(members)  #   whatever comes after it
        if k == 'bib':
            apart = {
                **{m: 'prose' for m in es if not blocks[m].get('rebuilt') and prose_paragraph(tx(m))},
                **_name_lists(members[1:], blocks, tx),
            }
            es = [m for m in es if m not in apart]
        if any(m in used for m in members):
            continue  # tier 1 already read this part of the book
        read.update(
            m for m in members[1:] if blocks[m]['kind'] == 'head'
        )  # its running heads never start a section of their own,
        #   refused or not (a fragment of a refused index)
        page = b.get('page') or 0
        if page in toc or (k == 'index' and npages and page <= FRONT * npages):
            refuse(k, 2, h, page, 'front_matter', len(es))
            continue
        if k == 'bib':
            short_ok = (
                re.sub(r'\s+', '', tx(h)).lower().rstrip('.') in SHORT_HEADS
            )  # exactly "Works Cited", "References", "Bibliography"
            if len(es) < BIB_MIN and not (chars is not None and short_ok and es):
                refuse(k, 2, h, page, 'too_few_entries', len(es))
                continue
            sig = [bib_signal(tx(e)) for e in es]
            if sum(sig) / len(es) < BIB_SIGNAL:
                refuse(k, 2, h, page, 'low_signal', len(es))
                continue
            if statistics.median(len(tx(e)) for e in es) > BIB_MEDIAN:
                refuse(k, 2, h, page, 'prose_length', len(es))
                continue
            if any(CHAPTER.match(tx(m)) and len(tx(m)) <= SUBHEAD_MAX for m in members[1:]):

                def _lead_num(e):
                    m = NOTE_NUM.match(tx(e))
                    if not m and chars is not None:
                        cs = chars(e)[:12]
                        if cs:
                            parts = []
                            for ci, c in enumerate(cs):
                                if (
                                    ci
                                    and float(c['x0']) - float(cs[ci - 1].get('x1', float(cs[ci - 1]['x0']) + 1)) > 1.0
                                ):
                                    parts.append(' ')
                                parts.append(str(c.get('text') or ''))
                            m = NOTE_NUM.match(norm(''.join(parts)))
                    return int(m.group(1)) if m else None

                nums = [v for v in (_lead_num(e) for e in es) if v is not None]
                if len(nums) >= max(3, int(NUM_LINES * len(es))) and nums.count(1) >= 2:
                    refuse(k, 2, h, page, 'chapter_endnotes', len(es))
                    continue
            first = es[sig.index(True)]
            nref = len(out['refused'])
            fi = es.index(first)  # the rebuild also reads the paragraphs just before the first citation when
            while fi and not norm(tx(es[fi - 1])).endswith(('.', ')')):
                fi -= 1  #   they end mid-sentence (Sample T1, p.571:
            r_first = es[fi]  #   "Aharonov and Bohm 59--Y. Aharonov and D. Bohm," then its turnover)
            q = es.index(first)  # #227: the works read from the lines above it, no words of a citation in them
            while q and blocks[es[q - 1]].get('read') and _bare_work(tx(es[q - 1])):
                q -= 1  #   ("Atlas of the Islands."), are entries too
            first = es[q]
            ln = lined(
                [
                    e
                    for k_, e in enumerate(es)
                    if e >= first and not blocks[e].get('nowrap') and not (k_ and bib_subhead(tx(e), tx(es[k_ - 1])))
                ],
                2,
                h,
                page,
                short_ok,
            )
            if ln is None:
                used.update(members)
                if len(out['refused']) > nref and out['refused'][-1]['why'] == 'entries_not_aligned':
                    out['rebuild'].append(
                        {
                            'kind': 'bib',
                            'refused': out['refused'][-1],
                            'head': h,
                            'members': members,
                            'entries': [e for e in es if e >= r_first],
                            **({'apart': apart} if apart else {}),
                        }
                    )
                continue
            es2, good, arec, first = ln
            wrap = [
                e
                for e in es2
                if e in good
                and not blocks[e].get('spoken')
                and not blocks[e].get('nowrap')
                and wrappable(tx(e), blocks[e].get('work'))
            ]
            used.update(members)
            out['sections'].append(
                {
                    'kind': 'bib',
                    'tier': 2,
                    'heading': tx(h),
                    'head': h,
                    'members': members,
                    'wrap': wrap,
                    'pages': pages(members),
                    'entries': len(es2) if arec else len(es),
                    **({'aligned': arec} if arec else {}),
                    **({'untagged': loose} if (loose := untagged(es2, wrap, first, blocks, tx)) else {}),
                    **({'apart': apart} if apart else {}),
                }
            )
        else:
            cand = {'kind': 'index', 'refused': None, 'head': h, 'members': members, 'entries': es}
            if es:
                out['rebuild'].append(cand)  # paragraphs holding many entries (an auto-tagger's): read again
            if len(es) < IDX_MIN:
                refuse(k, 2, h, page, 'too_few_entries', len(es))
                cand['refused'] = out['refused'][-1]
                continue
            if sum(index_entry(tx(e)) for e in es) / len(es) < IDX_SIGNAL:
                refuse(k, 2, h, page, 'low_signal', len(es))
                cand['refused'] = out['refused'][-1]
                continue
            if sum(len(tx(e)) for e in es) / len(es) > IDX_MEAN:
                refuse(k, 2, h, page, 'prose_length', len(es))
                cand['refused'] = out['refused'][-1]
                continue
            used.update(members)
            out['sections'].append(
                {
                    'kind': 'index',
                    'tier': 2,
                    'heading': tx(h),
                    'head': h,
                    'members': members,
                    'pages': pages(members),
                    'entries': len(es),
                }
            )
    out['sections'].sort(key=lambda s: s['members'][0])
    took = {
        (s['kind'], s['heading'], (s['pages'] or [None])[0]) for s in out['sections']
    }  # a short run tier 1 passed over and
    out['refused'] = [
        r for r in out['refused'] if (r['kind'], r['heading'], r['page']) not in took
    ]  # tier 2 took: not a refusal
    return out
