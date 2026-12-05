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
front_matter, too_few_entries, low_signal, prose_length, entries_not_aligned (with 'complete': the entries that line up;
see alignment()) (and, from apply.py, stm_refusal, mixed_container, spoken_text).
Nothing in a refused section is tagged (apply.py: all or nothing per section).
"""
import re, statistics

# Old-style figures some fonts map to the Private Use Area (U+F730-F739): read as 0-9 before any test (the "significant" book)
PUA_DIGITS = {0xF730 + i: str(i) for i in range(10)}
def norm(t): return ' '.join((t or '').translate(PUA_DIGITS).split())

# ------------------------------------------------------------------ tier 1: the publisher's style names (mapped to P)
STYLE_BIB = re.compile(r'^(?:dev_p)?bib(?:lio|ul)?\d*$|^bib_?(?:entry|item)$', re.I)
STYLE_IDX = re.compile(r'^(?:dev_p\.)?index\d*$|^ix[a-z0-9_]*$', re.I)
def style_kind(style):
    s = style or ''
    if STYLE_BIB.match(s): return 'bib'
    if STYLE_IDX.match(s): return 'index'
    return None

# ------------------------------------------------------------------ tier 2: the heading, then the shape
# Spaces optional between words: a tagged run per word, as auto-tagged intakes draw, reads "IndextoLoanwords"
_NUM = r'(?:(?:\d+|[ivxlc]+|[A-Z])[.:)]?\s+)?'
HEAD_BIB = re.compile(r'^' + _NUM + r'(?:selected\s*|select\s*)?(?:bibliography|bibliographies|references(?:\s*cited)?|works\s*cited|'
                      r'literature\s*cited|sources(?:\s*cited)?|list\s*of\s*references)\.?$', re.I)
HEAD_IDX = re.compile(r'^' + _NUM + r'(?:(?:general|subject|subjects|name|names|author|place|places)\s*)?index(?:\s*(?:to|of)\s+.{1,40}|(?:to|of)[A-Z].{0,40})?\.?$', re.I)
SMALL_LAST = re.compile(r'\s(?:the|of|and|by|in|to|a|an|for|on|with|from)$', re.I)
def heading_kind(text):
    """'bib', 'index' or None. A heading ending in a figure is a running head with its page number ("Index to Loanwords 183");
    one ending in a small word is a title cut at its line end, an index entry ("Index of all Grants Issued by the", Sample T16)."""
    t = norm(text)
    if not t or len(t) > 60 or t[-1].isdigit() or SMALL_LAST.search(t): return None
    if HEAD_BIB.match(t): return 'bib'
    if HEAD_IDX.match(t): return 'index'
    return None
RUNNING = re.compile(r'^\s*(?:\d{1,4}|[ivxlc]{1,6})\s+(.+?)\s*$|^\s*(.+?)\s+(?:\d{1,4}|[ivxlc]{1,6})\s*$|^\s*(.+?\D)(\d{1,4})\s*$', re.I)
def running_heading(text):
    """A page's running head over the back matter, a bibliography or index heading with the page number before or after it
    ("336 Works Cited", "Index to Loanwords 183"): the heading's own text, else None."""
    m = RUNNING.match(norm(text))
    g = next((g for g in m.groups() if g and not g.strip().isdigit()), None) if m else None
    return g.strip() if g is not None and heading_kind(g) is not None else None
def running_head(text):
    """A running head (running_heading()): never a heading, never an entry (normally an artifact by then). apply.py leaves it
    out of the blocks and gives plan() its page and text (`running`)."""
    return running_heading(text) is not None
END_MATTER = re.compile(r'^(?:about\s+the\s+(?:authors?|editors?|contributors?|translators?|illustrators?|series)|'
                        r'(?:notes\s+on\s+(?:the\s+)?|list\s+of\s+)?contributors|colophon|production\s+notes?|'
                        r'(?:other\s+)?(?:books|titles|volumes)\s+(?:in|by|from|of)\s.+|also\s+(?:by|available|from|in)\s.+|'
                        r'(?:\S+\s+){2,}series)\.?$', re.I)
def end_matter(text):
    """A title of what follows the back matter ("About the Author", "Notes on Contributors", "Colophon", "Other Books in the
    Series", a publisher's "… Monograph Series" list): it ends a tier 2 section, as a heading or as a short paragraph atop its
    page (Samples T29, T30: the auto-tagger left "ABOUT THE AUTHOR" a P, the series list a heading below the index's level)."""
    t = norm(text)
    return 0 < len(t) <= 100 and not re.search(r'\d', t) and bool(END_MATTER.match(t))
def letter_heading(text):
    """An index's letter-group heading ("A", "B", "Mc"): never ends the section."""
    t = norm(text)
    return 0 < len(t) <= 3
NUMBER = re.compile(r'^(?:\d[\d\s,;.\-–—]*|[ivxlc]{1,6})$', re.I)
ENTRY_HEAD = re.compile(r',.*\d\s*[,;.)]?$')
def inert_heading(text, kind=None):
    """A heading that never ends a section (#209 testing ground, auto-tagged books): a letter-group heading; numbers alone, a
    page number an auto-tagger tagged as a heading ("1740", OCR'd "18 13") or a line of page references ("459,480-485"); and
    inside an index (kind 'index'), an index entry tagged as a heading ("ambigua, 8, 811"; a comma, then a number at the end)."""
    t = norm(text)
    return letter_heading(t) or bool(NUMBER.match(t)) or (kind == 'index' and len(t) <= 120 and bool(ENTRY_HEAD.search(t)))
def repeated_head(text, head_text, page, head_page):
    """The section's own heading again on a later page, before anything ended the section: a running head an auto-tagger
    kept as a heading ("INDEX" over every index page, its page number tagged apart). Compared without case ("Subject Index",
    "SUBJECT INDEX"), and the running head may shorten it ("Bibliography" over a "Selected Bibliography"). A chapter-end
    bibliography's heading repeated after the next chapter is not one: the chapter's own heading ends the section first."""
    t, ht = norm(text).casefold(), norm(head_text).casefold()
    return bool(page and head_page and page > head_page and t and (t == ht or ht.endswith(' ' + t)))

# the shape of one entry
YEAR = re.compile(r'(?<!\d)(?:1[5-9]\d\d|20[0-2]\d)[a-z]?(?!\d)')
DASH = re.compile(r'^\s*(?:[—–-]{2,}|[⸺⸻]|_{3,})')
CITE = re.compile(r'\bIn\s+[A-Z]|\b(?:eds?|trans|comp|repr|vol|no)\.|\b(?:Press|Journal|University|Publishers?|Publishing|Books)\b|'
                  r'\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)?:\s+[A-Z]')
def bib_signal(text):
    t = norm(text)
    return bool(YEAR.search(t) or DASH.search(t) or CITE.search(t))
PAGE_REF = re.compile(r'(?:,|\s)\s*(?:\d{1,4}(?:\s*[-–—]\s*\d{1,4})?(?:\s*n+\.?\s*\d*|[nf]{1,2}\.?)?|[ivxlc]{1,6}(?:\s*[-–—]\s*[ivxlc]{1,6})?)\s*[,;.)]?\s*$', re.I)
PAGE_IN = re.compile(r',\s*\d{1,4}(?:\s*[-–—]\s*\d{1,4})?(?:[nf]\d*)?\s*[,;]')
SEE = re.compile(r'\bSee(?:\s+also)?\b')
REF_IN = re.compile(r',\s*\d{1,4}\b')                # a page reference anywhere (an auto-tagger's paragraph of several entries)
def index_signal(text):
    t = norm(text)
    return bool(PAGE_REF.search(t) or PAGE_IN.search(t) or SEE.search(t))

# ------------------------------------------------------------------ the thresholds (handoff/209-index-bib-and-211-ai-lang/01 §1.3)
T1_MIN, T1_SIGNAL = 3, 0.25                      # tier 1: entries in a run, the share that look like their kind
BIB_MIN, BIB_SIGNAL, BIB_MEDIAN = 4, 0.35, 800   # tier 2 bibliography
BIB_LONG = 1200                                  #   an entry longer than this is prose, never a BibEntry
IDX_MIN, IDX_SIGNAL, IDX_MEAN = 8, 0.30, 160     # tier 2 index
FRONT = 0.15                                     # tier 2 index headings only: one in the first 15% of pages is front matter (a contents
                                                 #   line); a chapter-end bibliography there (hawaii3's Works Cited, p.21) still counts
INDEX_ON = 0.7                                   # tier 2 index: the share of entries with a page reference past a heading the index goes on over
TOP_HEAD = 40                                    # tier 2 index: a heading this short, with a number, above every entry of its page, is a
                                                 #   running head (auto-tagged scans: "ln~x 418", "lnde:1& 799"), never the index's end
IDX_GAP_PAGES, IDX_GAP_ENTRIES = 2, 3            # tier 1 index: a run ends at a page gap or after this many unstyled entries

# ------------------------------------------------------------------ do the tagged paragraphs line up with the printed entries?
# (handoff 07, fix 4) An auto-tagger's paragraphs can hold part of a bibliography entry, or the end of one and the start of the
# next. A bibliography's hanging indent shows where entries begin: a line at the column's left margin starts an entry, an
# indented line continues one. Measured on the 19 books (handoff 07 §4): the publishers' paragraphs line up (99% and more,
# fishers 95%: entries split at a page break, and a few holding two), auto-tagged ones mostly don't (dakine 41%, significant
# 44%, bringing 55%, transnational 70%; expedition 99%).
ALIGN_MIN = 0.90                                 # a bibliography whose entries line up less than this is refused whole
ALIGN_INDENT = (3.0, 40.0)                       # an indent, in points, from the column's left margin
ALIGN_COLUMN_GAP = 60.0                          # line starts further apart than this are in different columns
BIO = re.compile(r'^[^.,;:()“”"\[\]]{3,90}?\s(?:is|was|are|were|has|have|lives?|serves?|teaches|works)\s')
BIO_CRED = re.compile(r'^[^.,;:()“”"]{3,60},\s*(?:PhD|Ph\.\s?D\.|MD|M\.D\.|EdD|JD|MPH|DrPH)\b')
AUTHOR_LEAD = re.compile(r"^(?:[A-Z][\w’ʻ'-]+(?:\s+[A-Z][\w’ʻ'-]+){0,2},|[-–—_]{2,}[.,]?)\s")   # "Serafini, U., …", "------. 1990":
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
    lines = {}                                   # pg -> [[top, bottom, [(x0, i)]]]
    firsts = []
    for i, cs in enumerate(chars_of):
        f = None
        for c in cs:
            if not str(c.get('text') or '').strip() or c.get('pg') is None: continue
            mid = (float(c['top']) + float(c['bottom'])) / 2; x = float(c['x0'])
            L = lines.setdefault(c['pg'], [])
            # the same line: overlapping heights and near the line's last character (two columns' lines share their heights)
            ln = next((l for l in reversed(L[-6:]) if l[0] - 0.5 <= mid <= l[1] + 0.5 and -ALIGN_COLUMN_GAP <= x - l[3] <= ALIGN_COLUMN_GAP), None)
            if ln is None: ln = [float(c['top']), float(c['bottom']), [], x]; L.append(ln)
            else: ln[0] = min(ln[0], float(c['top'])); ln[1] = max(ln[1], float(c['bottom'])); ln[3] = x
            ln[2].append((x, i))
            if f is None: f = (c['pg'], id(ln))
        firsts.append(f)
    cls = {}                                     # (pg, id(line)) -> ('start' | 'cont', owner of its first character)
    for pg, L in lines.items():
        heads = []
        for ln in L:
            x, i = min(ln[2]); heads.append((x, i, ln))
        xs = sorted(x for x, _, _ in heads); cols, cur = [], [xs[0]] if xs else []
        for x in xs[1:]:
            if x - cur[-1] > ALIGN_COLUMN_GAP: cols.append(cur); cur = [x]
            else: cur.append(x)
        if cur: cols.append(cur)
        for x, i, ln in heads:
            col = next(c_ for c_ in cols if c_[0] <= x <= c_[-1])
            m = col[0]; ind = sorted(v - m for v in col if ALIGN_INDENT[0] <= v - m <= ALIGN_INDENT[1])
            half = ind[len(ind) // 2] / 2 if ind else None
            cls[(pg, id(ln))] = ('start' if half is None or x - m < half else 'cont', i)
    out = []
    for i, f in enumerate(firsts):
        if f is None: out.append({'first': None, 'starts': 0, 'lines': 0, 'hangs': False, 'complete': False}); continue
        own = [(k, v[0]) for k, v in cls.items() if v[1] == i]
        k0, o0 = cls[f]
        first = 'mid' if o0 != i else k0
        n_lines = sum(1 for pg, L in lines.items() for ln in L if any(j == i for _, j in ln[2]))
        starts = sum(1 for k, c_ in own if c_ == 'start' and k != f)
        out.append({'first': first, 'starts': starts, 'lines': n_lines, 'hangs': n_lines == 1 or any(c_ == 'cont' for _, c_ in own),
                    'complete': False})
    for i, a in enumerate(out):
        nxt = out[i + 1]['first'] if i + 1 < len(out) else 'start'
        a['complete'] = a['first'] == 'start' and a['starts'] == 0 and nxt == 'start'
    return out

BIB_RUN_END = 3                                  # tier 2 bibliography: this many entries in a row that don't read as citations end it
def bib_like(text):
    """A citation by its words (bib_signal), or one that opens with an author and a comma and is citation-length (an archival
    source with no year: "Hawaii State Archives, Honolulu. Foreign Office files."); a body paragraph is neither."""
    t = norm(text)
    return bib_signal(t) or (len(t) <= 400 and bool(AUTHOR_LEAD.match(t)))

SHORT_HEADS = {'workscited', 'references', 'bibliography'}   # a section under fewer than BIB_MIN entries counts only under these

def wrappable(text):
    """An entry that may get a BibEntry: not prose-length, and with at least 3 letters (a lone year or page number, a piece of an
    entry the auto-tagger cut off, is left as it is)."""
    t = norm(text)
    return len(t) <= BIB_LONG and sum(c.isalpha() for c in t) >= 3

def plan(blocks, npages, text, toc_pages=(), chars=None, running=None):
    """chars(i): block i's characters (apply.py's own), for the line-up check of each bibliography; None leaves it out.
    running: [(page, text)] of the running heads apply.py left out of the blocks (running_head()), read only where an index
    may go on past a heading (index_goes_on)."""
    toc = set(toc_pages or ())
    out = {'sections': [], 'refused': []}
    used = set()                                 # blocks a section took (tier 1 first)
    T = {}
    def tx(i):
        if i not in T: T[i] = norm(text(i))
        return T[i]
    def entries_of(ix): return [i for i in ix if blocks[i]['kind'] == 'entry']
    def refuse(kind, tier, head, page, why, n):
        out['refused'].append({'kind': kind, 'tier': tier, 'heading': tx(head) if head is not None else None, 'page': page, 'why': why, 'entries': n})
    def pages(ix): ps = [blocks[i]['page'] for i in ix if blocks[i].get('page')]; return [min(ps), max(ps)] if ps else None
    def lined(es, tier, head, page, short_ok=False):
        """A bibliography's entries checked against the printed ones (chars given): trailing paragraphs that don't hang, or
        that read as a contributor's note, are left out of the section; then (es, complete entries, alignment record), or
        None when refused (entries_not_aligned, or too_few_entries for a short section that doesn't qualify)."""
        if chars is None: return es, set(es), None
        al = alignment([chars(e) for e in es])
        k = k0 = len(es)
        while k and (bio_like(tx(es[k - 1])) or not al[k - 1]['hangs']): k -= 1
        cut = sum(1 for e in es[k:] if AUTHOR_LEAD.match(norm(tx(e))) and bib_signal(tx(e)) and not bio_like(tx(e)))
        # ^ citations the trim left out (a contributor's note never opens with an author and a comma: "Sean Connelly (b. 1984, …")
        es, al = es[:k], al[:k]
        if al: al[-1]['complete'] = al[-1]['first'] == 'start' and al[-1]['starts'] == 0     # the section ends after it
        good = {e for e, a in zip(es, al) if a['complete'] and not bio_like(tx(e))}
        if not es:                                 # nothing left but contributors' notes, or paragraphs holding several entries
            out['refused'].append({'kind': 'bib', 'tier': tier, 'heading': tx(head) if head is not None else None, 'page': page,
                                   'why': 'entries_not_aligned', 'entries': k0, 'complete': 0}); return None
        if len(es) < BIB_MIN <= len(es) + cut and tier == 2:   # cut short by the trim, not short as printed (Sample T9: a
            out['refused'].append({'kind': 'bib', 'tier': tier, 'heading': tx(head) if head is not None else None, 'page': page,
                                   'why': 'entries_not_aligned', 'entries': len(es) + cut, 'complete': len(good)})
            return None                            #   14-item numbered list, 1 left; contributors' notes trimmed don't count)
        if len(es) < BIB_MIN and tier == 2 and not (short_ok and all(bib_signal(tx(e)) for e in es)):
            refuse('bib', tier, head, page, 'too_few_entries', len(es)); return None
        if len(good) < (len(es) if len(es) < BIB_MIN else ALIGN_MIN * len(es)):     # a short section: every entry lines up
            out['refused'].append({'kind': 'bib', 'tier': tier, 'heading': tx(head) if head is not None else None, 'page': page,
                                   'why': 'entries_not_aligned', 'entries': len(es), 'complete': len(good)})
            return None
        return es, good, {'entries': len(es), 'complete': len(good)}

    # tier 1, bibliography: runs of entries in a bibliography style (each of sands' chapter-end WORKS CITED is its own run)
    i, n = 0, len(blocks)
    while i < n:
        b = blocks[i]
        if not (b['kind'] == 'entry' and b.get('custom') and style_kind(b['style']) == 'bib'): i += 1; continue
        j = i
        while j < n and blocks[j]['kind'] == 'entry' and blocks[j].get('custom') and style_kind(blocks[j]['style']) == 'bib': j += 1
        run = list(range(i, j)); i = j
        head = run[0] - 1 if run[0] > 0 and blocks[run[0] - 1]['kind'] == 'head' else None
        if len(run) < T1_MIN: refuse('bib', 1, head, blocks[run[0]]['page'], 'too_few_entries', len(run)); continue
        if sum(bib_signal(tx(k)) for k in run) / len(run) < T1_SIGNAL: refuse('bib', 1, head, blocks[run[0]]['page'], 'low_signal', len(run)); continue
        ln = lined(run, 1, head, blocks[run[0]]['page'])
        used.update(run)
        if ln is None: continue
        es1, good, arec = ln
        out['sections'].append({'kind': 'bib', 'tier': 1, 'heading': tx(head) if head is not None else None, 'head': head, 'members': run,
                                'wrap': [k for k in es1 if k in good and not blocks[k].get('spoken') and wrappable(tx(k))], 'pages': pages(run),
                                'entries': len(es1), **({'aligned': arec} if arec else {})})

    # tier 1, index: runs of entries in an index style; unstyled entries between them are taken in (a few, on the same pages),
    # letter headings too; any other heading, a page gap or too many unstyled entries ends the run
    i = 0
    while i < n:
        b = blocks[i]
        if not (b['kind'] == 'entry' and b.get('custom') and style_kind(b['style']) == 'index') or i in used: i += 1; continue
        run, last, gap, j = [i], i, 0, i + 1
        while j < n:
            c = blocks[j]
            if c['kind'] == 'head' and not inert_heading(tx(j), 'index'): break
            if c.get('page') and blocks[last].get('page') and c['page'] - blocks[last]['page'] > IDX_GAP_PAGES: break
            if c['kind'] == 'entry' and c.get('custom') and style_kind(c['style']) == 'index':
                run.append(j); last, gap = j, 0
            elif c['kind'] == 'entry':
                gap += 1
                if gap > IDX_GAP_ENTRIES: break
            j += 1
        members = list(range(run[0], last + 1)); i = last + 1
        head = run[0] - 1 if run[0] > 0 and blocks[run[0] - 1]['kind'] == 'head' and heading_kind(tx(run[0] - 1)) == 'index' else None
        if head is not None: members = [head] + members
        es = entries_of(members)
        if len(run) < T1_MIN: refuse('index', 1, head, blocks[run[0]]['page'], 'too_few_entries', len(es)); continue
        if sum(index_signal(tx(k)) for k in es) / len(es) < T1_SIGNAL: refuse('index', 1, head, blocks[run[0]]['page'], 'low_signal', len(es)); continue
        used.update(members)
        out['sections'].append({'kind': 'index', 'tier': 1, 'heading': tx(head) if head is not None else None, 'head': head, 'members': members,
                                'pages': pages(members), 'entries': len(es)})

    # tier 2: a Bibliography / References / Works Cited / Index heading, then the shape of what follows it
    read = set()                                 # headings inside a section already read
    def index_goes_on(j, h):
        """Inside an index, heading j that would end it doesn't when the index's own heading repeats (a running head) by the
        end of the next page, with most entries on the way holding a page reference: the index goes on past it. The running
        head may be one apply.py left out of the blocks ("102 INDEX", Sample T13): atop heading j's page or the next."""
        pj, hp = blocks[j].get('page'), blocks[h].get('page')
        if not pj: return False
        es_, rep = [], None
        for m in range(j + 1, n):
            pm = blocks[m].get('page') or pj
            if pm > pj + 1: break
            if blocks[m]['kind'] == 'entry': es_.append(m); continue
            if heading_kind(tx(m)): rep = repeated_head(tx(m), tx(h), pm, hp); break
        if rep is None:                            # no heading of a kind by the end of the next page: a left-out running head?
            rep = any(p and pj <= p <= pj + 1 and repeated_head(running_heading(t) or '', tx(h), p, hp) for p, t in running or ())
        return bool(rep) and bool(es_) and sum(bool(index_signal(tx(e)) or REF_IN.search(tx(e))) for e in es_) >= INDEX_ON * len(es_)
    def refs_follow(j):
        """Review 08 R2: do the entries after block j hold page references, as an index's do? The rest of j's page, or,
        when j ends its page, the first 5 entries of the next one."""
        pj = blocks[j].get('page')
        es_ = [m for m in range(j + 1, n) if blocks[m]['kind'] == 'entry' and blocks[m].get('page') == pj]
        if not es_: es_ = [m for m in range(j + 1, n) if blocks[m]['kind'] == 'entry' and pj and blocks[m].get('page') == pj + 1][:5]
        return bool(es_) and sum(bool(index_signal(tx(e)) or REF_IN.search(tx(e))) for e in es_) >= INDEX_ON * len(es_)
    def last_entry_page(h, j):
        return next((blocks[m].get('page') for m in range(j - 1, h, -1) if blocks[m]['kind'] == 'entry'), blocks[h].get('page'))
    top, seen_pg, entry_on = [False] * n, None, False   # a block above every entry of its page: where running heads sit
    for i_, b_ in enumerate(blocks):
        if b_.get('page') != seen_pg: seen_pg, entry_on = b_.get('page'), False
        top[i_] = not entry_on
        if b_['kind'] == 'entry': entry_on = True
    for h, b in enumerate(blocks):
        if b['kind'] != 'head' or h in used or h in read: continue
        k = heading_kind(tx(h))
        if k is None: continue
        lvl = b.get('level')
        j = h + 1
        while j < n:
            c = blocks[j]
            if (c['kind'] == 'head' or top[j]) and end_matter(tx(j)):     # "About the Author", a series list: the book's end;
                if not (k == 'index' and (index_goes_on(j, h) or refs_follow(j))): break   # inside an index, only when no page
                                                                            #   references follow (an entry "… Series" atop a page: R2)
            if c['kind'] == 'head':
                if heading_kind(tx(j)):
                    if repeated_head(tx(j), tx(h), c.get('page'), b.get('page')) and (
                            k == 'index' or (top[j] and c.get('page') == (last_entry_page(h, j) or 0) + 1)):
                        j += 1; continue                                    # a running head: the section goes on (a bibliography's
                    break                                                   #   only atop the page after its last entry: R3)
                if k == 'index' and top[j] and len(tx(j)) <= TOP_HEAD and re.search(r'\d', tx(j)):   # an OCR'd running head ("ln~x
                    nx = next((x for x in range(j + 1, min(n, j + 6)) if blocks[x]['kind'] == 'entry'), None)   #   418"), when the
                    if nx is not None and (index_signal(tx(nx)) or REF_IN.search(tx(nx))): j += 1; continue   #   index goes on below it
                if not inert_heading(tx(j), k) and (lvl is None or c.get('level') is None or c['level'] <= lvl):
                    if k == 'index' and index_goes_on(j, h): j += 1; continue    # an entry tagged as a heading ("Tree", Sample T7)
                    break
            j += 1
        if k == 'bib':                             # R3: a bibliography ends before 3 entries in a row that don't read as citations
            seen, run0, cnt = False, None, 0       #   (the next chapter's title and body, when its title isn't tagged a heading)
            for m in range(h + 1, j):
                if blocks[m]['kind'] != 'entry': continue
                if bib_like(tx(m)): seen, cnt = True, 0; continue
                if not seen: continue
                if cnt == 0: run0 = m
                cnt += 1
                if cnt >= BIB_RUN_END: j = run0; break
        while j - 1 > h and blocks[j - 1]['kind'] == 'head' and NUMBER.match(tx(j - 1)): j -= 1   # the next chapter's number: not the section's
        members = [h] + list(range(h + 1, j)); es = entries_of(members)
        if any(m in used for m in members): continue                        # tier 1 already read this part of the book
        read.update(m for m in members[1:] if blocks[m]['kind'] == 'head')  # its running heads never start a section of their own,
                                                                            #   refused or not (a fragment of a refused index)
        page = b.get('page') or 0
        if page in toc or (k == 'index' and npages and page <= FRONT * npages): refuse(k, 2, h, page, 'front_matter', len(es)); continue
        if k == 'bib':
            short_ok = re.sub(r'\s+', '', tx(h)).lower().rstrip('.') in SHORT_HEADS        # exactly "Works Cited", "References", "Bibliography"
            if len(es) < BIB_MIN and not (chars is not None and short_ok and es): refuse(k, 2, h, page, 'too_few_entries', len(es)); continue
            sig = [bib_signal(tx(e)) for e in es]
            if sum(sig) / len(es) < BIB_SIGNAL: refuse(k, 2, h, page, 'low_signal', len(es)); continue
            if statistics.median(len(tx(e)) for e in es) > BIB_MEDIAN: refuse(k, 2, h, page, 'prose_length', len(es)); continue
            first = es[sig.index(True)]
            ln = lined([e for e in es if e >= first], 2, h, page, short_ok)
            if ln is None: used.update(members); continue
            es2, good, arec = ln
            wrap = [e for e in es2 if e in good and not blocks[e].get('spoken') and wrappable(tx(e))]
            used.update(members)
            out['sections'].append({'kind': 'bib', 'tier': 2, 'heading': tx(h), 'head': h, 'members': members, 'wrap': wrap,
                                    'pages': pages(members), 'entries': len(es2) if arec else len(es), **({'aligned': arec} if arec else {})})
        else:
            if len(es) < IDX_MIN: refuse(k, 2, h, page, 'too_few_entries', len(es)); continue
            if sum(index_signal(tx(e)) for e in es) / len(es) < IDX_SIGNAL: refuse(k, 2, h, page, 'low_signal', len(es)); continue
            if sum(len(tx(e)) for e in es) / len(es) > IDX_MEAN: refuse(k, 2, h, page, 'prose_length', len(es)); continue
            used.update(members)
            out['sections'].append({'kind': 'index', 'tier': 2, 'heading': tx(h), 'head': h, 'members': members,
                                    'pages': pages(members), 'entries': len(es)})
    out['sections'].sort(key=lambda s: s['members'][0])
    took = {(s['kind'], s['heading'], (s['pages'] or [None])[0]) for s in out['sections']}   # a short run tier 1 passed over and
    out['refused'] = [r for r in out['refused'] if (r['kind'], r['heading'], r['page']) not in took]   # tier 2 took: not a refusal
    return out
