"""lib/pagenums.py: lines that hold only a number where page numbers stand and are still read as text (#227, 70c B-report).

A report only: nothing here changes a tag or a page. Not every line it finds is a page
number (a catalogue number, a chapter number or a table value can look the same), so each is listed for a person by group.
proof(), below, is stricter: it says which numbers the book itself confirms, and only those may be hidden (apply.py).

    zone_line(chars, page, vt, vh)       one printed line of a page, measured from the visible area, or None (not a number line)
    find(lines, owner_of, chain_of, labels)   the candidates with their group, from every page's number lines
    chapters(lines)    those of the "mismatch" group that are probably chapter numbers (report.py lists them apart, not counted)

A candidate is a line in the top or bottom 100 pt whose text, spaces removed, is only a number (arabic or roman) and whose
every run is tagged. In the page-number band (the band rules' area, lib/bands.py's reach(): the top 70 pt or the bottom
60 pt by the glyph top, or the page's first line in the top 15 % or its last line in the bottom 12 %, 137b) it is a
candidate as it is; just outside the band only when number lines (of any state) stand at the same height, within 1 pt, on
3 or more other pages. Groups, the first that applies:
    structure   inside the contents, the index, a list, a table, a note, a link or similar (the final tag tree)
    numeral     a roman numeral in mixed letter case ("Xl"): what it says can't be told
    outside     just outside the area hiding rules reach, at a height page numbers recur at (both glyph edges are given)
    nolabels    the book has no printed page labels (/PageLabels) to compare it with
    mismatch    it differs from its page's printed label
    probable    it equals its page's printed label: probably a page number
A line whose characters mix digits and letters (an OCR misreading such as "I34") is no bare number and is never a candidate."""

import re, statistics, collections
from typing import Any
from lib import runheads, bands, gaptext

ZONE, SAME_HEIGHT, RECUR = 100, 1.0, 3  # 137b: the band itself is lib/bands.py's, shared with apply.py
CHAPTER_START, CHAPTER_PAGES, CHAPTER_MIN = (
    3,
    3,
    4,
)  # chapters(): the first number at most, pages apart for each step, numbers at least
EDGE = 2.0  # pt: a lone number is the first (last) line only this close to it; 147b widened bands.EDGE_TOL for matched rules, not for this
STRUCTURE = {
    'TOC',
    'TOCI',
    'L',
    'LI',
    'Lbl',
    'LBody',
    'Table',
    'TR',
    'TD',
    'TH',
    'THead',
    'TBody',
    'TFoot',
    'Note',
    'Link',
    'Reference',
    'BibEntry',
    'Annot',
    'Form',
    'Figure',
    'Caption',
    'Index',
    'Quote',
    'BlockQuote',
    'Code',
    'Formula',
}
GROUPS = ('probable', 'outside', 'sequence', 'mismatch', 'nolabels', 'numeral', 'structure')
WORDS = {
    'probable': "equal to the page's printed label, probably page numbers",
    'sequence': "in the book's page sequence near the top or bottom of the page, where the height test doesn't reach (124b)",
    'outside': 'just outside the area hiding rules reach, at a height page numbers recur at',
    'mismatch': "different from the page's printed label",
    'nolabels': 'in a book with no printed page labels to compare them with',
    'numeral': 'unclear numerals (roman numerals in mixed letter case)',
    'structure': 'inside the contents, the index or another structure',
}
ONE = {  # the words for a single line, where they differ
    'probable': "equal to the page's printed label, probably a page number",
    'numeral': 'unclear numeral (a roman numeral in mixed letter case)',
}


def counted(group: str, count: int) -> str:
    """ "1 unclear numeral (…)", "3 unclear numerals (…)": how many of the lines are in this group."""
    return f'{count} {ONE.get(group, WORDS[group]) if count == 1 else WORDS[group]}'


def number(text):
    """The squashed text when it is a bare page number (arabic, or roman in one letter case or mixed), else None."""
    t = re.sub(r'\s+', '', text or '')
    if not t or not re.fullmatch(r'[0-9]+|[ivxlcdmIVXLCDM]+', t):
        return None
    return t if runheads.value(t) else None


def chapters(lines):
    """The lines (find()'s) that are probably chapter numbers, which open a chapter where page numbers stand: a sequence of one
    kind (arabic or roman) that starts at CHAPTER_START or lower, rises by 1 or 2 from each to the next, and stands at least
    CHAPTER_PAGES pages apart for each step, CHAPTER_MIN of them or more. Page numbers rise on every page, so they never form
    one. The longest such sequence, or []."""
    best = []
    for kind in ('arabic', 'roman'):
        pts = [
            (x['page'], v, x)
            for x in sorted(lines, key=lambda x: x['page'])
            for k, v in _values(x['text'])
            if k == kind
        ]
        to = []  # per number: (length of the longest sequence ending here, the one before it)
        for i, (p, v, _x) in enumerate(pts):
            c = (1, None) if v <= CHAPTER_START else (0, None)
            for j in range(i):
                step = v - pts[j][1]
                if to[j][0] >= max(c[0], 1) and 1 <= step <= 2 and p - pts[j][0] >= CHAPTER_PAGES * step:
                    c = (to[j][0] + 1, j)
            to.append(c)
        n, i = max(((c[0], i) for i, c in enumerate(to)), default=(0, None))
        if n < CHAPTER_MIN or n <= len(best):
            continue
        best = []
        while i is not None:
            best.append(pts[i][2])
            i = to[i][1]
    return best[::-1]


def _values(t):
    """What a number line can say: its value, and for "I" or "II" also 1 or 11, which OCR reads that way."""
    v = runheads.value(t)
    return ([v] if v else []) + ([('arabic', int('1' * len(t)))] if t and set(t) <= {'I', 'l'} else [])


def zone_line(chars, page, vt, vh, edges=(None, None)):
    """One printed line (its characters, whitespace left out) as a number line, or None. Measured from the visible area's top
    vt; vh is its height. edges: lib/bands.py's edge_tops() of the page (page coordinates), so the line knows whether it is
    the page's first or last line (137b)."""
    cs = sorted((c for c in chars if c['text'].strip()), key=lambda c: c['x0'])
    if not cs:
        return None
    top0 = min(c['top'] for c in cs)
    top, bot = top0 - vt, max(c['bottom'] for c in cs) - vt
    if not (top < ZONE or top > vh - ZONE):
        return None
    t = number(''.join(c['text'] for c in cs))
    if t is None:
        return None
    first, last = (e is not None and abs(top0 - e) < EDGE for e in edges)
    return {
        'page': page,
        'text': t,
        'top': round(top, 2),
        'bottom': round(bot, 2),
        'vh': round(vh, 2),
        'first': first,
        'last': last,
        'size': round(max(c.get('size') or 0 for c in cs), 1),
        'runs': sorted({(c.get('mcs'), c.get('mcid'), c.get('tag') == 'Artifact') for c in cs}, key=str),
    }


def zone(x):
    return 'top' if x['top'] < x['vh'] / 2 else 'bottom'


def edge(x):
    return x['top'] if zone(x) == 'top' else x['vh'] - x['bottom']  # the near edge of the glyphs from the page edge


def in_band(x):
    """Inside the area band rules reach (lib/bands.py's reach(), measured here from the visible top: vt 0)."""
    return (
        bands.reach(
            zone(x), x['top'], 0, x['vh'], (x['top'] if x.get('first') else None, x['top'] if x.get('last') else None)
        )
        is not None
    )


def edges_words(x):
    """Both glyph edges from the nearer page edge, in points."""
    if zone(x) == 'top':
        return f'glyph top {x["top"]:.1f} pt and bottom {x["bottom"]:.1f} pt below the page top'
    return f'glyph top {x["vh"] - x["top"]:.1f} pt and bottom {x["vh"] - x["bottom"]:.1f} pt above the page bottom'


def find(lines, owner_of, chain_of, labels):
    """lines: every page's number lines (zone_line). owner_of(page, stream, MCID) -> the tag over a run or None; chain_of(tag)
    -> the standard types (role map resolved) from the tag up to the root; labels: {page: printed label} from /PageLabels, or
    None when the book has none. Returns the candidates, each {page, text, label, zone, band, edges, group}."""
    peers = collections.defaultdict(list)  # (zone, page) -> near edges of every number line, any state
    for x in lines:
        peers[zone(x)].append((x['page'], edge(x)))
    out = []
    for x in lines:
        runs = x['runs']
        if not runs or any(a or m is None for _s, m, a in runs):
            continue  # an artifact or untagged glyph: not read as text
        owners = [owner_of(x['page'], s, m) for s, m, _a in runs]
        if any(o is None for o in owners):
            continue  # orphan runs are the leftover step's
        band = in_band(x)
        if not band and sum(1 for p, e in peers[zone(x)] if p != x['page'] and abs(e - edge(x)) <= SAME_HEIGHT) < RECUR:
            continue  # just outside: only at a recurring height
        chain = {t for o in owners for t in chain_of(o)}
        lab = None if labels is None else labels.get(x['page'])
        t = x['text']
        group = (
            'structure'
            if chain & STRUCTURE
            else 'numeral'
            if not t.isdigit() and t != t.lower() and t != t.upper()
            else 'outside'
            if not band
            else 'nolabels'
            if labels is None
            else 'mismatch'
            if lab is None or str(lab).casefold() != t.casefold()
            else 'probable'
        )
        out.append(
            {
                'page': x['page'],
                'text': t,
                'label': lab,
                'zone': zone(x),
                'band': band,
                'edges': edges_words(x),
                'group': group,
            }
        )
    return sorted(out, key=lambda c: (c['page'], c['zone']))


# ---- the proof (271b, 271r): which numbers at a page's edge are page numbers, confirmed by the book itself -----------------------------------
# Read from the PDF as it comes in, before any rule of the AI has hidden a line: only a number that was hidden already, or the PDF's page labels,
# confirms how the pages count. Reading only: proof() says which numbers are confirmed, and the caller decides what becomes of them.
EDGE_PART, NEAR_PAGES, SAME_PLACE, SAME_SIZE = (
    0.16,
    12,
    3.0,
    0.1,
)  # the page's top and bottom part, pages each way, pt, share of the type size
CONFIRM, PLACE, RUN, NOT_HERE, OVER = 3, 3, 2, 3, 50  # see proof()
LONGER, LEADING = 3, 1.2  # lines more on a long page at most, and a line's height in type sizes: _nearer_the_edge()
FRONT = (-4, 2)  # front matter: the roman number less the PDF page
PAIRS = {
    '(': ')',
    '[': ']',
    '{': '}',
    '<': '>',
    '«': '»',
    '-': '-',
    '–': '–',
    '—': '—',
    '·': '·',
    '•': '•',
    '*': '*',
    '~': '~',
    '|': '|',
    '/': '/',
}
NOT_IN = {
    'Table',
    'TR',
    'TD',
    'TH',
    'L',
    'LI',
    'LBody',
    'Lbl',
    'TOC',
    'TOCI',
    'Index',
    'Note',
    'Reference',
    'BibEntry',
    'Link',
    'Annot',
    'Figure',
    'Formula',
    'Form',
    'Caption',
    'Code',
}
HEADING = re.compile(
    r'H[1-6]?$|Title$'
)  # not refused here: on the PDF as it comes in, the tagger has made headings of many page numbers
LAST_IN = {'Index', 'L', 'LI', 'LBody'}  # the tagger puts a page's last line into the index or the list that it follows
NUMBERED = {
    'art',
    'article',
    'articles',
    'no',
    'nr',
    'num',
    'number',
    'psalm',
    'hymn',
    'song',
    'poem',
    'chapter',
    'chap',
    'ch',
    'section',
    'sec',
    'lesson',
    'unit',
    'part',
    'entry',
    'plate',
    'pl',
    'fig',
    'figure',
    'table',
    'item',
    'day',
    'letter',
    'canto',
    'verse',
    'act',
    'scene',
    'book',
    'vol',
    'volume',
    'case',
    'document',
    'doc',
    'exercise',
    'text',
    'tale',
    'story',
    'stanza',
    'haiku',
    'sonnet',
    'ode',
    'question',
    'problem',
    'example',
    'map',
    'paragraph',
    'para',
    'mokuna',
    'paukū',
    'pauku',
    'helu',
    'mele',
    'hīmeni',
    'himeni',
    'artikel',
    'kapitel',
    'nummer',
    'lied',
    'gedicht',
    'abschnitt',
    'numéro',
    'numero',
    'número',
    'chapitre',
    'chanson',
    'poème',
    'capítulo',
    'capitulo',
    'artículo',
    'articulo',
    'poema',
    'canción',
    'cancion',
    'lección',
    'leccion',
    'kabanata',
}
ORDINAL = ('第', '제')  # "第 12", "제 12": what stands before the number of a chapter, a lesson or an issue
COUNTERS = {
    '章',
    '節',
    '节',
    '回',
    '卷',
    '巻',
    '篇',
    '編',
    '编',
    '部',
    '条',
    '條',
    '課',
    '课',
    '話',
    '话',
    '首',
    '番',
    '号',
    '號',
    '図',
    '圖',
    '图',
    '表',
    '冊',
    '册',
    '集',
    '幕',
    '段',
    '曲',  # and what
    '장',
    '절',
    '권',
    '편',
    '부',
    '과',
    '조',
    '항',
    '회',
    '화',
    '호',
    '번',
}  # stands after or before it ("12 章", "卷 12"). Never what counts pages: 頁, 页, 面, 葉, ページ, 쪽
CJK_MARKS = '「」『』【】〔〕《》〈〉（）［］・：、。'  # around such a word
WHY = {
    'edge': 'not the first or last line of its page',
    'tag': 'in a list, a table or another structure',
    'part': 'partly hidden or without a tag',
    'has': 'the page has its page number already',
    'two': 'a second number stands on the page',
    'high': 'higher than the number of pages',
    'place': 'on pages nearby, this place does not hold the page number',
    'alone': 'does not follow the numbers of the pages around it',
    'proof': 'nothing else in the book confirms it',
    'other': 'the hidden page numbers nearby count differently',
    'run': 'no hidden page number in its own run',
    'few': 'too few numbers stand at its height',
    'table': 'a table stands on the page',
}


def alone(text):
    """(kind, number) of a lone number, with or without a pair of marks around it ("12", "[12]", "- 12 -"); None for "12." or "(12"."""
    t = (text or '').strip()
    while len(t) > 2 and PAIRS.get(t[0]) == t[-1]:
        t = t[1:-1].strip()
    return runheads.value(t) if t.isalnum() and t.isascii() and (t.isdigit() or t in (t.lower(), t.upper())) else None


def page_number_rule(rule):
    """The rule is meant for page numbers: it stands at the page's top or bottom, its label says so, and it takes a bare number and no words."""
    label = str(rule.get('label', '')).lower()
    if (
        rule.get('band') not in ('top', 'bottom')
        or not re.search(r'page[- ]?num|folio|page no|pagination', label)
        or re.search(r'(chapter|section|part|verse|line|hymn|entry) num', label)
    ):
        return False
    try:
        rxs = gaptext.rule_patterns(rule.get('regex') or '.*')
    except (re.error, TypeError):
        return False
    takes = lambda *ts: any(rx.fullmatch(t) for rx in rxs for t in ts)
    return takes('7', '45', '123', 'xii', 'XII') and not takes(
        'Chapter One', 'The History of', 'Introduction 12', 'and'
    )


def edge_lines(page, p, chain_of):
    """What stands near the top and the bottom of page p (a lib/plpages.py page), for proof(): {page, height, rows, table, lines}. chain_of(page,
    stream, MCID) -> the standard types from the tag over a run up to the root, or None without one. Hidden and visible lines are read together."""
    vt, vb = page.vis[1], page.vis[3]
    h = vb - vt
    rows = []
    gone = lambda c: c.get('tag') == 'Artifact'
    for c in sorted(
        (c for c in page.chars if c['text'].strip() and c['bottom'] >= vt and c['top'] <= vb),
        key=lambda c: (c['top'], c['x0']),
    ):
        if rows and min(rows[-1][1], c['bottom']) - max(rows[-1][0], c['top']) > 0.05:
            a = rows[-1]
            a[0], a[1] = min(a[0], c['top']), max(a[1], c['bottom'])
            a[2].append(c)
        else:
            rows.append([c['top'], c['bottom'], [c]])
    lines = []
    for i, (top, bottom, cs) in enumerate(rows):
        if top - vt > EDGE_PART * h and vb - bottom > EDGE_PART * h:
            continue
        cs.sort(key=lambda c: c['x0'])
        words = [cs[0]['text']]
        last = cs[0]
        for c in cs[1:]:
            if c['x0'] - last['x1'] > 0.2 * max(last['size'] or 0, 1):
                words.append('')
            words[-1] += c['text']
            last = c
        runs = sorted({(c.get('mcs'), c.get('mcid')) for c in cs if not gone(c)}, key=str)
        chains = [chain_of(p, *r) for r in runs]
        state = 'hidden' if not runs else 'part' if not all(chains) or any(gone(c) for c in cs) else 'read'
        lines.append(
            {
                'i': i,
                'text': ''.join(words),
                'words': words,
                'top': top - vt,
                'bottom': bottom - vt,
                'x0': cs[0]['x0'],
                'x1': max(c['x1'] for c in cs),
                'size': statistics.median(c['size'] or 0 for c in cs),
                'state': state,
                'tags': {t for ch in chains if ch for t in ch},
                'runs': runs,
            }
        )
    table = any(
        'Table' in (chain_of(p, *r) or ()) for r in {(c.get('mcs'), c.get('mcid')) for c in page.chars if not gone(c)}
    )
    return {'page': p, 'height': h, 'rows': len(rows), 'table': table, 'lines': lines}


def _named(line: dict[str, Any], number: tuple[str, int]) -> bool:
    """The word beside the number at an end of a hidden line names something else that is numbered ("Art. 12", "Psalm 12", "§ 12", "第 12", "12 章").
    A title may begin with any of the CJK counters ("12 章太炎"), so a counter must be the whole word; 第 at a word's end always belongs to the number."""
    words = line['words']
    if len(words) < 2:
        return False
    number_is_last = alone(words[-1]) == number
    beside = words[-2] if number_is_last else words[1]
    cjk = beside.strip().strip(CJK_MARKS)
    if beside.lower().strip('.,:;()§ ') in NUMBERED or beside.strip().startswith('§') or cjk in COUNTERS:
        return True
    return number_is_last and cjk.endswith(ORDINAL)


def _lone(ln):
    return alone(ln['text']) if len(ln['text']) < 20 else None


def _zones(pg, ln):
    return [
        (z, d)
        for z, d in (('top', ln['top']), ('bottom', pg['height'] - ln['bottom']))
        if d <= EDGE_PART * pg['height']
    ]


Count = tuple[str, int]  # (kind, number less PDF page): the same for every page number of one run


def _counts(pages: list[dict[str, Any]]) -> tuple[dict[Count, set[int]], dict[int, set[Count]], dict[int, set[Count]]]:
    """What the hidden numbers say: {count: the pages with a page number that counts so}, {page: the counts of its page numbers} and {page: the
    counts of every number on it}. The last one also holds the number of a chapter or an article (_named): it may take a page number's place on
    its page, but it says nothing about how the pages count."""
    counts, page_numbers, every_number = (
        collections.defaultdict(set),
        collections.defaultdict(set),
        collections.defaultdict(set),
    )
    for page in pages:
        number = page['page']
        for line in page['lines']:
            if line['state'] != 'hidden' or not _zones(page, line):
                continue
            lone = _lone(line)
            for value in {lone} if lone else {alone(line['words'][0]), alone(line['words'][-1])} - {None}:
                count = (value[0], value[1] - number)
                every_number[number].add(count)
                if lone or not _named(line, value):
                    counts[count].add(number)
                    page_numbers[number].add(count)
    return counts, page_numbers, every_number


def _nearer_the_edge(x: dict[str, Any], y: dict[str, Any]) -> bool:
    """x is y's page number on a page with a few more lines of text, which push it nearer the page's edge: it counts the same and keeps its size and
    its side. x, y: numbers as proof() holds them."""
    mine, other, size = x['line'], y['line'], x['line']['size']
    if (
        x['way'] != 'hidden'
        or x['zone'] != y['zone']
        or x['count'] != y['count']
        or abs(x['page'] - y['page']) > NEAR_PAGES
    ):
        return False
    if not 0 <= y['far'] - x['far'] <= LONGER * LEADING * size or abs(size - other['size']) > SAME_SIZE * size:
        return False
    return min(abs(mine['x0'] - other['x0']), abs(mine['x1'] - other['x1'])) <= SAME_PLACE


def confirmed_by(pages, labels, numbers):
    """What the review page and the report say about these numbers of proof(): (how many pages have a hidden page number that counts as they do,
    whether the PDF's page labels show every one of them)."""
    counts, _, _ = _counts(pages)
    same = {x['count'] for x in numbers}
    return len(set().union(*(counts.get(c, ()) for c in same))) if same else 0, bool(numbers) and all(
        alone(str((labels or {}).get(x['page']))) == alone(x['text']) for x in numbers
    )


def across(pages, numbers):
    """{(page, zone): the words of the line at the page's other edge} for these numbers of proof(), for a person to see that no other number stands there."""
    by = {pg['page']: pg for pg in pages}
    out = {}
    for x in numbers:
        pg = by[x['page']]
        far = [(d, ln) for ln in pg['lines'] for z, d in _zones(pg, ln) if z != x['zone']]
        if far:
            out[x['page'], x['zone']] = ' '.join(min(far, key=lambda a: a[0])[1]['words'])
    return out


def proof(pages, labels, last_page=None, ask=None):
    """pages: every page's edge_lines(), on the PDF as it comes in; labels: {page: printed label} from /PageLabels, or None. Returns (confirmed,
    left): the numbers a screen reader still reads that the book itself confirms as page numbers, in page order, and {(page, zone): why not}, in
    the words of WHY. `heading` says that the number stands in a heading tag: the AI's decisions often undo such a tag, so the caller refuses the
    number when it still has one in the end. "Counts the same" means: the number less the PDF page is the same, arabic or roman. A number is confirmed by

        hidden    CONFIRM page numbers or more that were hidden already, within NEAR_PAGES pages, count the same;
        label     the PDF's page label is this number, and the labels say more than the PDF's own count (CONFIRM hidden page numbers show them);
        place     it follows its neighbours, stands where PLACE numbers of the two kinds above stand (edge, height, type size), and its own run
                  of numbers reaches RUN pages whose page number is hidden or confirmed so; the hidden ones nearby don't count differently.

    And always: it is the first or last line of its page, in no list, table or other structure (NOT_IN), alone as a number on its page,
    not higher than the page count and OVER, at a height where PLACE other numbers stand (hidden ones or, in the first two ways, others confirmed so:
    the numbers of chapters don't count; in the first way also nearer the page's edge than PLACE of them, as on a page with up to LONGER lines more, when it
    keeps their size and side: a chapter's number stands deeper in the page), and not at a place that holds something else on NOT_HERE + 1 pages nearby. That last test comes before the third way, so numbers of that kind never confirm each other.

    ask: a list that takes the numbers a person may decide on, in the shape of the confirmed ones: `way` 'front' (roman numbers that count from the start
    of the book, where the hidden arabic ones after them stand), 'hidden' or 'label' (confirmed, but too few stand at their height), or 'unsure'
    (they follow their neighbours at one height, and nothing in the book confirms them)."""
    n = last_page or max((pg['page'] for pg in pages), default=0)
    left, seen, hidden, read = {}, [], [], []
    counts, page_numbers, every_number = _counts(pages)
    for pg in pages:
        p = pg['page']
        for ln in pg['lines']:
            v = _lone(ln)
            for z, d in _zones(pg, ln) if v else ():
                x = {'page': p, 'zone': z, 'far': d, 'value': v, 'count': (v[0], v[1] - p), 'line': ln, 'pg': pg}
                seen.append(x)
                (hidden if ln['state'] == 'hidden' else read).append(x)
    label = {p: alone(str(t)) for p, t in (labels or {}).items()}
    real = (
        any(v != ('arabic', p) for p, v in label.items())
        and sum(bool(v := label.get(p)) and (v[0], v[1] - p) in cs for p, cs in page_numbers.items()) >= CONFIRM
    )
    near = lambda ps, p: sum(q != p and abs(q - p) <= NEAR_PAGES for q in ps)
    same = lambda x, y: x['zone'] == y['zone'] and abs(x['far'] - y['far']) <= SAME_PLACE
    like = lambda x, y: same(x, y) and abs(x['line']['size'] - y['line']['size']) <= SAME_SIZE * x['line']['size']
    others, follows = collections.defaultdict(list), collections.defaultdict(set)
    for x in seen:
        others[x['page']].append(x)
    for x in read:
        follows[x['zone'], x['count']].add(x['page'])
    ok, two = [], []
    for x in read:
        p, ln = x['page'], x['line']
        x['way'] = (
            'hidden'
            if near(counts[x['count']], p) >= CONFIRM
            else 'label'
            if real and label.get(p) == x['value']
            else None
        )
        by_hidden = x['way'] == 'hidden'
        why = None
        if ln['i'] != (0 if x['zone'] == 'top' else x['pg']['rows'] - 1):
            why = 'edge'
        elif ln['tags'] & (NOT_IN - LAST_IN if by_hidden else NOT_IN):
            why = 'tag'
        elif ln['state'] != 'read':
            why = 'part'
        elif x['count'] in every_number.get(p, ()):
            why = 'has'
            two.append(x)
        elif any(y['line'] is not ln and (y['count'] == x['count'] or not by_hidden) for y in others[p]):
            why = 'two'
            two.append(x)
        elif x['value'][1] > n + OVER:
            why = 'high'
        if why:
            left[p, x['zone']] = why
        else:
            ok.append(x)
    busy = (
        lambda x: sum(same(x, y) and y['page'] != x['page'] and abs(y['page'] - x['page']) <= NEAR_PAGES for y in two)
        > NOT_HERE
    )
    out = [x for x in ok if busy(x)]
    for x in out:
        left[x['page'], x['zone']] = 'place'
    gone = {id(x) for x in out}
    drop = [x for x in ok if id(x) not in gone and x['way'] != 'hidden' and sum(same(x, y) for y in out) >= CONFIRM]
    for x in drop:
        left[x['page'], x['zone']] = 'place'
    gone |= {id(x) for x in drop}
    ok = [x for x in ok if id(x) not in gone]
    sure = [x for x in ok if x['way']]
    by_page = {x['page'] for x in sure}
    confirmed = []
    row = lambda x, way: {
        'page': x['page'],
        'zone': x['zone'],
        'text': x['line']['text'],
        'far': round(x['far'], 1),
        'way': way,
        'near': near(counts[x['count']], x['page']),
        'count': x['count'],
        'heading': any(HEADING.match(t) for t in x['line']['tags']),
        **{k: x['line'][k] for k in ('top', 'bottom', 'x0', 'x1', 'size', 'runs')},
    }
    few = (
        lambda x: sum(same(x, y) or _nearer_the_edge(x, y) for y in (sure if x['way'] else ok) + hidden if y is not x)
        < PLACE
    )

    def front(x):
        if x['value'][0] != 'roman' or not FRONT[0] <= x['count'][1] <= FRONT[1]:
            return False
        after = [y['page'] for y in hidden if y['value'][0] == 'arabic' and like(x, y)]
        roman = [y for y in seen if y['value'][0] == 'roman' and y['line'] is not x['line'] and like(x, y)]
        if (
            len(after) < PLACE
            or min(after) <= x['page']
            or any(y['count'] != x['count'] or y['page'] > min(after) for y in roman)
        ):
            return False
        return len(roman) >= 2 or real and label.get(x['page']) == x['value']

    for x in ok:
        p, count = x['page'], x['count']
        why = None
        way = x['way']
        if not way:
            way = 'place'
            around = collections.Counter(
                c
                for q in range(p - NEAR_PAGES, p + NEAR_PAGES + 1)
                for c in page_numbers.get(q, ())
                if c[0] == count[0]
            )
            if near(follows[x['zone'], count], p) < 2:
                why = 'alone'
            elif sum(like(x, y) for y in sure) < PLACE:
                why = 'proof'
            elif around and not around[count] and max(around.values()) >= CONFIRM:
                why = 'other'
            else:
                run = {y['page'] for y in ok if same(x, y) and y['count'] == count} | counts[count]
                reach, go = {p}, [p]
                while go:
                    q = go.pop()
                    new = {r for r in run - reach if abs(r - q) <= NEAR_PAGES}
                    reach |= new
                    go += new
                if len(reach & (counts[count] | by_page)) < RUN:
                    why = 'run'
        if not why and few(x):
            why = 'few'
        if not why and way != 'hidden' and x['pg']['table']:
            why = 'table'
        if why:
            left[p, x['zone']] = why
        else:
            confirmed.append(row(x, way))
        if why and ask is not None and (x['way'] == 'hidden' or not x['pg']['table']):
            chapter = (
                why == 'few' and sum(same(x, y) for y in ok if y is not x) >= PLACE
            )  # the numbers at its height count something else
            may = (
                None
                if chapter
                else x['way']
                if x['way']
                else None
                if few(x)
                else 'front'
                if front(x)
                else 'unsure'
                if why in ('proof', 'run')
                else None
            )
            if may:
                ask.append(row(x, may))
    return sorted(confirmed, key=lambda x: (x['page'], x['zone'])), left


# ---- the page's own number against the PDF's page label (227-deferrals-audit) ----------------------------------------------------------------
# For what a person reads only ("PDF 10 (printed ix)"). The labels in the file, and every step that finds pages by them, stay as they are.
def edge_numbers(lines, vt, vh):
    """The numbers at the page's edges, alone on their line or at an end of it: [[zone, text]]. lines: [[top, bottom, characters]] in the page's order,
    hidden and visible ones together, since page numbers are often hidden from screen readers."""
    out = []
    for i, (top, bottom, cs) in enumerate(lines):
        zones = [z for z, d in (('top', top - vt), ('bottom', vt + vh - bottom)) if d <= EDGE_PART * vh]
        if not zones:
            continue
        cs = sorted(cs, key=lambda c: c['x0'])
        words = [cs[0]['text']]
        last = cs[0]
        for c in cs[1:]:
            if c['x0'] - last['x1'] > 0.2 * max(last.get('size') or 0, 1):
                words.append('')
            words[-1] += c['text']
            last = c
        out += _at_ends(i, len(lines), zones, words)
    return out


def _at_ends(i, rows, zones, words):
    if 1 < i < rows - 2:
        return []  # a page number is one of the two outermost lines
    whole = ''.join(words)
    found = (
        [whole]
        if len(whole) < 20 and alone(whole)
        else [w for w in dict.fromkeys((words[0], words[-1])) if alone(w) and not _named({'words': words}, alone(w))]
    )
    return [[z, w] for z in zones for w in found]


def edge_numbers_of(pg):
    """The same from a page of edge_lines(), which apply.py has read already."""
    return [
        x for ln in pg['lines'] for x in _at_ends(ln['i'], pg['rows'], [z for z, _d in _zones(pg, ln)], ln['words'])
    ]


def disputed(seen, labels):
    """{page: the number that the page prints, or '' when it can't be told}, only for pages whose page label isn't to be cited as printed.
    seen: {page: edge_numbers()}; labels: {page: label} from /PageLabels, or None. A printed number counts against a label only when CONFIRM pages
    or more, NEAR_PAGES apart at most, print one at the same edge that counts the same: a chapter number or a year never does. A page that prints
    no number keeps its label, unless the nearest page of its own run of labels that does print one contradicts it; then nothing is cited, since
    the number is never worked out from other pages."""
    lab = {p: v for p, t in (labels or {}).items() if (v := alone(str(t)))}
    at = collections.defaultdict(set)
    says = {}
    for p, xs in seen.items():
        for z, t in xs:
            v = alone(t)
            at[z, v[0], v[1] - p].add(p)
    for p, own in lab.items():
        xs = [(z, t, alone(t)) for z, t in seen.get(p) or []]
        if any(v == own for _z, _t, v in xs):
            says[p] = None
            continue
        sure = {
            v: t.strip() for z, t, v in xs if sum(abs(q - p) <= NEAR_PAGES for q in at[z, v[0], v[1] - p]) >= CONFIRM
        }
        if sure:
            says[p] = next(iter(sure.values())) if len(sure) == 1 else ''
    out = {p: t for p, t in says.items() if t is not None}
    for p, own in lab.items():
        if p in says:
            continue
        for step in (-1, 1):
            q = p + step
            while q in lab and lab[q] == (own[0], own[1] + q - p) and q not in says:
                q += step
            if q in lab and lab[q] == (own[0], own[1] + q - p) and says.get(q) is not None:
                out[p] = ''
                break
    return out


def says(record):
    """{page: the number to cite, or '' for none} that disputed() found: verify.py's `page_numbers`, or `label_says` of apply.py's log or a trial run."""
    d = (
        ((record or {}).get('page_numbers') or {}).get('disputed')
        if isinstance((record or {}).get('page_numbers'), dict)
        else None
    )
    return {int(p): t for p, t in ((record or {}).get('label_says') or d or {}).items()}


def cited(labels, record):
    """The labels to cite beside a page in a report: the PDF's own, but for the pages that print another number."""
    return {**(labels or {}), **says(record)}
