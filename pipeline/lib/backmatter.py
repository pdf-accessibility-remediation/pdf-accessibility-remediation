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
front_matter, too_few_entries, low_signal, prose_length (and, from apply.py, stm_refusal, mixed_container, spoken_text).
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
def heading_kind(text):
    """'bib', 'index' or None. A heading ending in a figure is a running head with its page number ("Index to Loanwords 183")."""
    t = norm(text)
    if not t or len(t) > 60 or t[-1].isdigit(): return None
    if HEAD_BIB.match(t): return 'bib'
    if HEAD_IDX.match(t): return 'index'
    return None
RUNNING = re.compile(r'^\s*(?:\d{1,4}|[ivxlc]{1,6})\s+(.+?)\s*$|^\s*(.+?)\s+(?:\d{1,4}|[ivxlc]{1,6})\s*$|^\s*(.+?\D)(\d{1,4})\s*$', re.I)
def running_head(text):
    """A page's running head over the back matter: a bibliography or index heading with the page number before or after it
    ("336 Works Cited", "Index to Loanwords 183"). Never a heading, never an entry (normally an artifact by then)."""
    m = RUNNING.match(norm(text))
    g = next((g for g in m.groups() if g and not g.strip().isdigit()), None) if m else None
    return g is not None and heading_kind(g) is not None
def letter_heading(text):
    """An index's letter-group heading ("A", "B", "Mc"): never ends the section."""
    t = norm(text)
    return 0 < len(t) <= 3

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
IDX_GAP_PAGES, IDX_GAP_ENTRIES = 2, 3            # tier 1 index: a run ends at a page gap or after this many unstyled entries

def wrappable(text):
    """An entry that may get a BibEntry: not prose-length, and with at least 3 letters (a lone year or page number, a piece of an
    entry the auto-tagger cut off, is left as it is)."""
    t = norm(text)
    return len(t) <= BIB_LONG and sum(c.isalpha() for c in t) >= 3

def plan(blocks, npages, text, toc_pages=()):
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
        used.update(run)
        out['sections'].append({'kind': 'bib', 'tier': 1, 'heading': tx(head) if head is not None else None, 'head': head, 'members': run,
                                'wrap': [k for k in run if not blocks[k].get('spoken') and wrappable(tx(k))], 'pages': pages(run), 'entries': len(run)})

    # tier 1, index: runs of entries in an index style; unstyled entries between them are taken in (a few, on the same pages),
    # letter headings too; any other heading, a page gap or too many unstyled entries ends the run
    i = 0
    while i < n:
        b = blocks[i]
        if not (b['kind'] == 'entry' and b.get('custom') and style_kind(b['style']) == 'index') or i in used: i += 1; continue
        run, last, gap, j = [i], i, 0, i + 1
        while j < n:
            c = blocks[j]
            if c['kind'] == 'head' and not letter_heading(tx(j)): break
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
    for h, b in enumerate(blocks):
        if b['kind'] != 'head' or h in used: continue
        k = heading_kind(tx(h))
        if k is None: continue
        lvl = b.get('level')
        j = h + 1
        while j < n:
            c = blocks[j]
            if c['kind'] == 'head':
                if heading_kind(tx(j)): break
                if not letter_heading(tx(j)) and (lvl is None or c.get('level') is None or c['level'] <= lvl): break
            j += 1
        members = [h] + list(range(h + 1, j)); es = entries_of(members)
        if any(m in used for m in members): continue                        # tier 1 already read this part of the book
        page = b.get('page') or 0
        if page in toc or (k == 'index' and npages and page <= FRONT * npages): refuse(k, 2, h, page, 'front_matter', len(es)); continue
        if k == 'bib':
            if len(es) < BIB_MIN: refuse(k, 2, h, page, 'too_few_entries', len(es)); continue
            sig = [bib_signal(tx(e)) for e in es]
            if sum(sig) / len(es) < BIB_SIGNAL: refuse(k, 2, h, page, 'low_signal', len(es)); continue
            if statistics.median(len(tx(e)) for e in es) > BIB_MEDIAN: refuse(k, 2, h, page, 'prose_length', len(es)); continue
            first = es[sig.index(True)]
            wrap = [e for e in es if e >= first and not blocks[e].get('spoken') and wrappable(tx(e))]
            used.update(members)
            out['sections'].append({'kind': 'bib', 'tier': 2, 'heading': tx(h), 'head': h, 'members': members, 'wrap': wrap,
                                    'pages': pages(members), 'entries': len(es)})
        else:
            if len(es) < IDX_MIN: refuse(k, 2, h, page, 'too_few_entries', len(es)); continue
            if sum(index_signal(tx(e)) for e in es) / len(es) < IDX_SIGNAL: refuse(k, 2, h, page, 'low_signal', len(es)); continue
            if sum(len(tx(e)) for e in es) / len(es) > IDX_MEAN: refuse(k, 2, h, page, 'prose_length', len(es)); continue
            used.update(members)
            out['sections'].append({'kind': 'index', 'tier': 2, 'heading': tx(h), 'head': h, 'members': members,
                                    'pages': pages(members), 'entries': len(es)})
    out['sections'].sort(key=lambda s: s['members'][0])
    return out
