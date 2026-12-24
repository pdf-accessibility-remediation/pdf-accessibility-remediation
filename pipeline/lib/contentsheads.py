"""contentsheads.py: headings a book's own contents page names (#227, 224b H-2). A typewritten book sets its headings in the size and
weight of its text, so the auto-tagger makes them paragraphs and the audit has no line to offer the AI. The contents page still
names each one and its page. Reads only: apply.py's fix_contents_heads() gives the entries it built and the book's lines, and
writes the tags.

A line becomes a heading when it is the entry's title, stands on the page that the entry's number points to, and its level is
certain. Every doubt leaves the line as it was (225r C4-C7): a heading that is wrong is worse than one that is missing."""
import collections, difflib, re
from lib import bandlines, contents

LINE_MAX = 200                  # characters: a longer tag is a paragraph
AGREE = 3                       # entries that must agree on how far the printed page numbers stand from the PDF's
LETTERS_MIN = 4                 # a title with fewer letters says too little
ALIKE_MIN, ALIKE = 8, 0.88      # a title this long may differ by an OCR slip: this alike
SET_IN = 12                     # pt: an entry printed this far to the right of its page's others belongs to the one above it
SAME_X = 3
WORD = r'(?:chapter|appendix|lesson|unit|part|section|book)'
NO = r'(?:[ivxlc]{1,7}|\d{1,3}|[a-z])'
LABEL = re.compile(rf'^(?:{WORD}\s+)?{NO}\s?[.:)]\s+|^{WORD}\s+{NO}\s+', re.I)
LABEL_KEY = re.compile(rf'{WORD}?(?:\d{{1,3}}|[a-z]|([ivxl]{{2,7}}))|{WORD}', re.I)      # the same, letters and digits only
CAPTION = re.compile(r'^(?:fig(?:ure)?s?|tables?|maps?|plates?|charts?|photo(?:graph)?s?|illustrations?)\b|^\d+[.-]\d+\b', re.I)


def key(t): return ''.join(c for c in t.casefold() if c.isalnum())
def letters(t): return ''.join(c for c in t.casefold() if c.isalpha())


def entries(items):
    """[{'page', 'text', 'number', 'x'}] of the built contents entries, in order -> the titles to look for: 'title', 'keys' (with its own
    label and without it), 'label', and what the item had. A figure, table or map in a list of them is no heading."""
    out = []
    for it in items:
        t = (re.sub(r'[\s.·…]+[\divxlcIO]{1,6}$', '', it['text']) if it['number'] else it['text']).strip(' .')
        if CAPTION.match(t): continue
        bare = LABEL.sub('', t)
        out.append({**it, 'title': t, 'keys': {k for k in (key(t), key(bare)) if sum(c.isalpha() for c in k) >= LETTERS_MIN}, 'label': bare != t})
    return out


def _alike(a, b):
    """The same words, an OCR slip aside; their digits must agree ("Survey 1901" isn't "Survey 1902")."""
    if a == b: return True
    if len(b) < ALIKE_MIN or abs(len(a) - len(b)) > max(2, len(b) // 10) or re.findall(r'\d+', a) != re.findall(r'\d+', b): return False
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() > ALIKE


def same_title(text, keys):
    """The line is the title, at most with a number or label of its own before it ("III. The Tides"), never other words
    ("He took The Stone Road", 225r C6)."""
    k = key(text)
    if any(_alike(k, q) for q in keys): return True
    for q in keys:
        m = LABEL_KEY.fullmatch(k[:-len(q)]) if len(q) >= ALIKE_MIN and k.endswith(q) else None
        if m and not (m[1] and not contents.ROMAN.match(m[1])): return True
    return False


def offset(ents, lines):
    """How far the PDF's pages stand from the printed numbers, when enough entries agree and no other distance has as many."""
    n = collections.Counter(p - e['number'][1] for e in ents if e['number'] and e['number'][0] == 1 for p in {l['page'] for l in e['hits']})
    top = n.most_common(2)
    return top[0][0] if top and top[0][1] >= AGREE and (len(top) < 2 or top[1][1] < top[0][1]) else None


def running(l, top, head_at):
    """The line is a running head: it opens its page and a page near it opens with the same words, or it stands at the height of
    the running heads that are hidden (a chapter of two pages has no second one, 225r C6). top(page): the page's first line."""
    k = letters(l['text'])
    if sum(abs(at - l['at']) <= bandlines.HEIGHT for at in head_at) >= bandlines.AS_HIGH: return True
    def opens(p): t = letters(top(p)); return t == k or abs(len(t) - len(k)) < 3 and difflib.SequenceMatcher(None, k, t, autojunk=False).ratio() > ALIKE
    return opens(l['page']) and any(opens(l['page'] + d) for d in (-4, -3, -2, -1, 1, 2, 3, 4))


def parents(ents):
    """The entry each one belongs to (its place in ents), None for one that stands by itself, or 'unknown'. Indents are compared within
    one contents page, since the next may be printed further to the right (225r C5)."""
    left = {}
    for e in ents: left[e['page']] = min(left.get(e['page'], e['x']), e['x'])
    out = []
    for j, e in enumerate(ents):
        before = [i for i in range(j) if ents[i]['page'] == e['page']]
        if e['x'] > left[e['page']] + SET_IN: out.append(next((i for i in reversed(before) if ents[i]['x'] < e['x'] - SET_IN / 2), 'unknown')); continue
        up = next((i for i in reversed(range(j)) if not ents[i]['label']), None)       # numbered parts under a title without a page number
        out.append(up if e['label'] and up is not None and not ents[up]['number'] else None)
    return out


def plan(items, lines, top, head_at=()):
    """What to change: {'made': [(line's place, level)], 'already': n, 'level': [line's place], 'offset': n or None}. 'level': titles that
    were found but left as they were, because their level isn't certain.
    lines: the book's headings and short paragraphs in reading order, {'page', 'text', 'level' (None: a paragraph; 0: a heading without
    one), 'free' (the step may change its tag), 'at' (its height on the page)}."""
    ents = entries(items); toc = {i['page'] for i in items}
    out = {'made': [], 'already': 0, 'level': [], 'offset': None}
    at = [i for i, l in enumerate(lines) if l['page'] and l['page'] not in toc]
    for e in ents: e['hits'] = [{**lines[i], 'i': i} for i in at if same_title(lines[i]['text'], e['keys'])]
    off = out['offset'] = offset(ents, lines)
    if off is None: return out
    for e in ents: e['on'] = e['number'][1] + off if e['number'] and e['number'][0] == 1 else None
    found, level = {}, {}                                   # entry -> its line that can become a heading; entry -> the level it has or gets
    for j, e in reversed(list(enumerate(ents))):
        page = e['on']
        if page is None and not e['number'] and j + 1 < len(ents): page = ents[j + 1]['on']      # a title over its parts: on the first one's page
        here = [h for h in e['hits'] if h['page'] == page] if page else []
        if e['on'] is None and here:                        # and just above it: "Population" could be a table's title anywhere else (225r C6)
            nx = found.get(j + 1) or ents[j + 1].get('head')
            here = [h for h in here if nx and h['i'] < nx['i'] and not any(lines[i]['page'] == page for i in range(h['i'] + 1, nx['i']))]
        heads = [h for h in here if h['level'] is not None] or \
                [{**lines[i], 'i': i} for i in at if e['on'] and lines[i]['page'] == e['on'] and lines[i]['level'] is not None and any(len(q) >= ALIKE_MIN and q in key(lines[i]['text']) for q in e['keys'])]
        if heads: e['head'] = heads[0]; out['already'] += 1; level[j] = heads[0]['level']; continue
        here = [h for h in here if not running(h, top, head_at)]
        if len(here) == 1 and here[0]['free']: found[j] = here[0]
    ups = parents(ents); had = dict(level)
    tops = collections.Counter(v for j, v in had.items() if v and ups[j] is None)
    for j in sorted(found):
        e, up = ents[j], ups[j]
        like = collections.Counter(had[i] for i in had if had[i] and i != j and ents[i]['page'] == e['page'] and abs(ents[i]['x'] - e['x']) <= SAME_X and ups[i] == up)
        if like: to = like.most_common(1)[0][0]             # the entries beside it are headings already: their level
        elif up is None: to = tops.most_common(1)[0][0] if tops else 2
        else: to = level[up] + 1 if up != 'unknown' and level.get(up) else None      # its title wasn't found, so it has nothing to stand under
        i = found[j]['i']; now = {**{n: l['level'] for n, l in enumerate(lines) if l['level']}, **dict(out['made'])}
        before = now[max(n for n in now if n < i)] if any(n < i for n in now) else 1
        after = now[min(n for n in now if n > i)] if any(n > i for n in now) else 0
        #   never a new level 1, and no level skipped before it or after it (225r C5)
        if to is None or not 2 <= to <= 6 or to > before + 1 or after > to + 1 and after <= before + 1: out['level'].append(i); continue
        out['made'].append((i, to)); level[j] = to
    return out
