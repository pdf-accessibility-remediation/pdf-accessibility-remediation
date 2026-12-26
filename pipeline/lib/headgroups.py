"""headgroups.py (#227, 283): groups of lines that look alike and like headings, which a person may make headings in one step.

The audit writes every line that could belong to such a group to a file of its own (FILE). The AI never sees it and can't write such a choice.

    rows, head_part                   for the audit: printed lines, and a heading in the same paragraph as its text
    spot(text, chars, page), alike    a line's place on its page, and whether two of them are the same line
    kind(text, italic)                what makes a line look like a heading: capitals, a number in front, or italics
    unsuitable(line, book)            why a line can't belong to a group, or None (a table's head, a map's label, a line of the contents pages)
    offers(data, level_of)            the groups to offer: ten or more lines in one look that stand alone, over eight pages or more
    like(data, obj, level_of)         the lines that look like this one, without those three conditions; or the words why there are none
    marked(lines)                     each line with what is odd about it, odd ones first, and whether it is ticked beforehand
    suggested(data, lines, level_of)  the level that fits the headings around them
    addable, on_page, find, widen     the groups as the review page shows them, and those a person starts from one line of a page (forget: and removes)
    add, settle, check_orders, short  a choice in the work order, as in lib/ruleheads.py
    retypes(wo)                       {obj: (level, group)}: the changes a choice makes, for apply.py and the review page's checks

A choice is an entry of the work order's `heading_groups`: {id, level, lines: [{obj, page, text, y, of, by, on}], left: [the same]}. Every line keeps
the name and the day of the person who decided it, so a later review that changes one line doesn't sign the others again. `y` (the height on the page, in
points) and `of` (how often its words stand on the page) must still be the same when the choice is applied: a tag's number alone could name another line.
"""
import collections, datetime, hashlib, re, statistics
from lib import headfilter, ruleheads

KEY, KIND, FILE = 'heading_groups', 'heading_group', 'heading_lines.json'
MIN, PAGES = 10, 8               # lines, and the pages they are spread over
ALONE, NUMBERS = .8, .3          # the share that stands alone on its line, and the share with more numbers in it, as measures and dates have
SAME_LOOK = 2                    # points between the smallest and the largest text of one look: text recognition gives slightly different sizes
ODD_SIZE, ODD_FEW = 1.25, 3      # points from the group's usual size; and how many odd lines may stand in a group that is ticked beforehand
ITALIC = .5                       # the share of italic letters: a plant's Latin name is followed by its variety in upright letters
FEW_VOTES = .05                  # the share of a group's lines that must have or vote for a level before it is suggested
EDGE = 80                        # points from the page's edge, where running heads and page numbers stand
LEVELS = ('H1', 'H2', 'H3', 'H4', 'H5', 'H6')

NUMBERED = re.compile(r'\W*(?:\d{1,2}(?:\.\d{1,2})*[.)]?|(?:[A-Z]|[ivx]{1,4}|[IVX]{1,4})[.)])\s+\S')
STYLES = {'roman': r'[IVX]+[.)]', 'capital': r'[A-Z][.)]', 'small': r'[a-z]{1,4}[.)]', 'parentheses': r'\(\d+\)', 'number': r'\d'}      # how a line is numbered
PAGE_AT_END = re.compile(r'(?:\.\s?){3,}\s*\d+\W*$|\s{3,}\d+$|[^\W\d_],\s*\d{1,3}$')
START = re.compile(r'[\s"“”‘’\'(\[¿¡ʻʼ*•·–—-]*')

NOBODY = 'no name is given for who chose these lines'
UNKNOWN = 'not a line that this review offered'
ELSEWHERE = 'the level of a ticked line is also decided on another card'
TWICE = 'a ticked line is also ticked in another group'
IN_TABLE = 'its text is now in a table a person approved'
GONE = 'its tag is no longer there: the text was hidden, joined to another tag or taken apart by another decision'
IN_TABLE_NOW = 'This line stands in a table, where no heading can stand.'
IN_PICTURE = 'This line stands in a picture, so it is part of what the picture shows.'
TEXT, LABEL = 'already decided to be ordinary text', 'a part or chapter label, which usually has a higher level'
NUMBERING = 'numbered in another way than most of the others'
OTHER = 'its words or its place on the page are not those of the line that was chosen'
JOINED = 'This heading is in the same paragraph as its text, so it can\'t be made a heading here.'


def _l(x): return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []
def _bare(x): return re.sub(r'\s', '', x['text'])
def _letters(t): return re.sub(r'\W', '', t)


def spot(text, chars, page):
    """chars: the line's own on that page. page: lib/plpages.py's."""
    return {'y': round(min(c['top'] for c in chars) - page.vis[1], 1), 'of': _letters(''.join(c['text'] for c in page.chars)).count(_letters(text))}


def alike(a, b):
    """The same words, at the same height, as often on the page. The words are compared without spaces and signs, which every reader sets its own way."""
    same = lambda k, near: a.get(k) is None or b.get(k) is None or abs(a[k] - b[k]) <= near
    return _letters(a.get('text') or '') == _letters(b.get('text') or '') and same('y', ruleheads.Y_NEAR) and same('of', 0)


def capitals(t):
    a = [c for c in t if c.isalpha()]
    return len(a) >= 4 and sum(c.isupper() for c in a) > .8 * len(a)


def kind(text, italic):
    return 'capitals' if capitals(text) else 'numbered' if NUMBERED.match(text) else 'italics' if (italic or 0) >= ITALIC else None


def rows(chars):
    """The characters by printed line, from the top."""
    out = []
    for c in sorted(chars, key=lambda c: c['bottom']):
        if out and c['bottom'] - out[-1][-1]['bottom'] < .35 * max(c['size'], 5): out[-1].append(c)
        else: out.append([c])
    return out


def head_part(chars, bold):
    """The first lines of a paragraph when they look like a heading and the rest doesn't: capitals, bold or larger letters over ordinary text."""
    printed = rows(chars); out = []
    if len(printed) < 2: return None
    def look(cs):
        a = [c for c in cs if c['text'].isalpha()]
        return sum(c['text'].isupper() for c in a) / max(len(a), 1), sum(map(bold, cs)) / len(cs), statistics.median(c['size'] for c in cs), len(a)
    caps, heavy, size, _ = look([c for r in printed[2:] or printed[1:] for c in r])
    for r in printed[:3]:
        c, b, s, n = look(r)
        if not (c > .8 and caps < .4 and n >= 4 or b - heavy > .7 or s >= 1.15 * size): break
        out += r
    return out if 0 < len(out) <= 90 and len(out) < len(chars) else None


def _look(x): return kind(x['text'], x['italic']), (x['bold'] or 0) >= .9, (x['italic'] or 0) >= ITALIC


class Book:
    """What only the whole file shows: the filter's reasons, and the numbers that count along with the pages."""
    def __init__(self, data):
        self.data, self.lines = data, _l(data.get('lines')); self.body = data.get('body') or 10; self.pages = data.get('pages') or 1
        self.by_obj = {x['obj']: x for x in self.lines}; self.contents = set(data.get('contents') or [])
        self.why = headfilter.unlikely(self.lines, self.pages, self.body, self.contents)
        self.count = collections.defaultdict(set)
        for x in self.lines:
            for n in self._ends(x['text']): self.count[(x['page'] or 1) - n].add(x['page'])

    @staticmethod
    def _ends(t): return {int(a or b) for a, b in re.findall(r'^\W*(\d{1,4})\b|\b(\d{1,4})\W*$', t)}

    def page_number(self, x):
        """The line ends in a page number, as a line of a contents list does, or stands at the page's edge with the page's own number in front."""
        t, p = x['text'].strip(), x['page'] or 1
        if headfilter.PART.match(t): return False
        counts = lambda n: len(self.count[p - n]) >= headfilter.REPEATS
        if PAGE_AT_END.search(t): return True
        if (n := re.search(r'\s(\d{1,4})\W*$', t)) and (counts(int(n[1])) or len(headfilter.words(t[:n.start()])) >= 2 and int(n[1]) <= self.pages): return True
        return at_edge(x, 1.4 * EDGE) and any(counts(n) for n in self._ends(t))


def at_edge(x, far=EDGE): return x['box'][1] - x['vis'][1] < far or x['vis'][3] - x['box'][3] < far


def unsuitable(x, book):
    if x.get('joined'): return 'in the same paragraph as its text'
    if x.get('table'): return 'in a table'
    if x.get('picture'): return 'in a picture'
    if x['obj'] in book.why: return book.why[x['obj']]
    if book.page_number(x): return 'has a page number'
    if x.get('possible') or x.get('level'): return None
    # the wider rule, for lines the AI's list leaves out: capitals that stand alone, away from the page's edges, with some space above
    if not capitals(x['text']) or len(_bare(x)) < 3 or x['lines'] > 3 or x['size'] < .8 * book.body or not alone(x): return 'ordinary text'
    if at_edge(x): return "at the page's edge"
    if x['above'] is not None and x['above'] < .45 * max(x['size'], 6): return 'part of the text above it'
    return None


def alone(x): return x['left'] is None and x['right'] is None


def windows(lines):
    """[lines whose sizes lie within SAME_LOOK points of each other], the largest group first."""
    left, out = list(lines), []
    while left:
        sizes = collections.Counter(x['size'] for x in left)
        low = max(sizes, key=lambda s: (sum(n for z, n in sizes.items() if s <= z <= s + SAME_LOOK), -s))
        out.append([x for x in left if low <= x['size'] <= low + SAME_LOOK]); left = [x for x in left if not low <= x['size'] <= low + SAME_LOOK]
    return out


def _under(a, b):
    """b stands directly under a: the next printed line of the same page, with no more than a line's space between."""
    return a['page'] == b['page'] and 0 <= b['box'][1] - a['box'][1] and b['box'][1] - a['box'][3] < 1.5 * max(a['size'], b['size']) \
        and min(a['box'][2], b['box'][2]) > max(a['box'][0], b['box'][0]) and a.get('next') and a['next'][1][:40] == b['text'].strip()[:40]


def _order(x): return x['page'] or 0, x['box'][1], x['box'][0]


def fits(lines):
    n = len(lines)
    return n >= MIN and len({x['page'] for x in lines}) >= PAGES and sum(map(alone, lines)) >= ALONE * n \
        and sum(bool(re.search(r'\d.*\d', x['text'].strip()[3:])) for x in lines) < NUMBERS * n


def offers(data, level_of=lambda x: x.get('level')):
    """[{id, kind, lines}], the group that comes first in the book first. A line that is a heading already belongs to its group, and is not counted."""
    book = Book(data); looks = collections.defaultdict(list)
    for x in book.lines:
        k = _look(x)
        if k[0] and not unsuitable(x, book): looks[k].append(x)
    groups = [(k[0], g) for k, xs in looks.items() for g in windows(xs)]
    new = lambda g: [x for x in g if not level_of(x)]
    groups = [(k, g) for k, g in groups if fits(new(g))]
    # of lines directly under each other only the first is offered: the second is mostly the same entry's other name
    at = sorted(((x, i) for i, (_, g) in enumerate(groups) for x in g), key=lambda z: _order(z[0])); second = set()
    for (a, _), (b, _) in zip(at, at[1:]):
        if _under(a, b): second.add(b['obj'])
    out = []
    for k, g in groups:
        g = sorted((x for x in g if x['obj'] not in second), key=_order)
        if fits(new(g)): out.append({'id': 'g' + g[0]['obj'].replace(' ', '-'), 'kind': k, 'lines': g})
    return sorted(out, key=lambda o: _order(o['lines'][0]))


def like(data, obj, level_of=lambda x: x.get('level'), taken=()):
    """The lines that look like this one, as a group of offers()' shape, or the words why there is none. The person chose the line, so the three
    conditions don't count, and a reason the line has itself isn't held against the others. taken: lines that another group shows already."""
    book = Book(data); x = book.by_obj.get(obj)
    if x is None: return 'This line can\'t be found any more. Reload the page.'
    if x.get('joined'): return JOINED
    if x.get('table'): return IN_TABLE_NOW
    if x.get('picture'): return IN_PICTURE
    if _look(x)[0] is None and x['size'] < 1.1 * book.body and not _look(x)[1]:
        return 'This line looks like the ordinary text of the book, so there is no look to search for.'
    mine = unsuitable(x, book)
    same = [y for y in book.lines if y is x or _look(y) == _look(x) and abs(y['size'] - x['size']) <= SAME_LOOK and y['obj'] not in taken and unsuitable(y, book) in (None, mine)]
    low = max({y['size'] for y in same if y['size'] <= x['size']}, key=lambda s: (sum(s <= y['size'] <= s + SAME_LOOK for y in same), -s))
    return {'id': 'like-' + obj.replace(' ', '-'), 'kind': _look(x)[0], 'start': obj, 'lines': sorted((y for y in same if low <= y['size'] <= low + SAME_LOOK), key=_order)}


def with_text(data, group):
    """The headings in this look that share their paragraph with the text after them. They are shown and can't be ticked."""
    a = group['lines'][0]; sizes = [x['size'] for x in group['lines']]
    return sorted((x for x in _l(data.get('lines')) if x.get('joined') and _look(x) == _look(a) and min(sizes) <= x['size'] <= max(sizes)), key=_order)


def _numbering(t): return next((k for k, r in STYLES.items() if re.match(r, t.strip())), None)


def _odd(x, usual, gap, other, digits):
    t = x['text'].strip()
    if x['obj'] in other: return 'larger than most of the others' if x['size'] > usual else 'smaller than most of the others'
    if x['above'] is None and x['box'][1] - x['vis'][1] < EDGE and (x['below'] or 0) > max(2 * gap, gap + 12): return 'at the top of the page, where running heads stand'
    c = START.sub('', t)[:1]
    if not c or not c.isalnum() or c.isdigit() and digits: return 'an unusual first character'
    if c.islower(): return 'starts with a small letter'
    return None if re.search(r'[^\W\d_]{3}', t) or not t.isascii() else 'no whole word in it'


def marked(lines, text=()):
    """[(line, what is odd about it or None, ticked beforehand)], the odd ones first. When more than a few are odd, no line is ticked: the group is
    then likely to be a mixed one, and the person looks at it first. text: the lines that a decision turned from headings into text. Those, and part or
    chapter labels among other headings, are odd for a known reason and don't count for that, unless they are a tenth of the group."""
    if not lines: return []
    few = max(ODD_FEW, .05 * len(lines)); usual = statistics.median(x['size'] for x in lines); below = [x['below'] for x in lines if x['below'] is not None]
    digits = sum(START.sub('', x['text'].strip())[:1].isdigit() for x in lines) < .1 * len(lines)
    other = {x['obj'] for x in lines if abs(x['size'] - usual) > ODD_SIZE}; other = other if len(other) <= few else set()      # many of them: this book's sizes simply vary
    way = {x['obj']: k for x in lines if kind(x['text'], 0) == 'numbered' and (k := _numbering(x['text']))} if len(lines) >= MIN else {}
    most = collections.Counter(way.values()).most_common(1)[0][0] if 2 * len(way) > len(lines) else None      # "I.", "A." and "(1)" mostly stand for three levels
    part = {x['obj'] for x in lines if headfilter.PART.match(x['text'].strip())}; part = part if 2 * len(part) < len(lines) else set()
    known = [TEXT if x['obj'] in text else LABEL if x['obj'] in part else None for x in lines]; many = {k for k in (TEXT, LABEL) if known.count(k) >= .1 * len(lines)}
    odd = [k or _odd(x, usual, statistics.median(below) if below else 0, other, digits) or (NUMBERING if most and way.get(x['obj'], most) != most else None) for x, k in zip(lines, known)]
    sure = sum(bool(o) and (not k or k in many) for o, k in zip(odd, known)) <= few
    return sorted(((x, o, sure and not o) for x, o in zip(lines, odd)), key=lambda z: z[1] is None)


def suggested(data, lines, level_of=lambda x: x.get('level')):
    """The level that fits the headings around the lines. Lines that are headings already show the book's own choice. Otherwise each line votes for the
    level under the heading above it, and of the levels that enough lines have or vote for, the one with the fewest skipped levels is taken: the
    heading above a chapter's title is often the last one of the chapter before, and the title doesn't belong under it."""
    mine = {x['obj'] for x in lines}; have = collections.Counter(l for x in lines if (l := level_of(x)))
    if have.total() >= .2 * len(lines): return have.most_common(1)[0][0]
    if 2 * sum(bool(headfilter.PART.match(x['text'].strip())) for x in lines) > len(lines): return 'H2'      # chapter labels: under the book's title
    n, votes, seq = 0, collections.Counter({int(l[1]): k for l, k in have.items()}), []      # seq: the headings in the document's order, None for a line of the group
    for x in _l(data.get('lines')):
        if x['obj'] in mine: votes[min(max(n + 1, 2), 6)] += 1; seq.append(None)
        elif l := level_of(x): n = int(l[1:] or 1); seq.append(n)
    if not votes: return 'H2'
    def skips(level): s = [v or level for v in seq]; return sum(b > a + 1 for a, b in zip(s, s[1:]))
    return f"H{min((v for v in votes if votes[v] >= FEW_VOTES * len(lines)), key=lambda v: (skips(v), -votes[v], v))}"

def levels(data, wo=None, ap=None):
    """{obj: level} of the lines as they are before a person's choice here: the file's own tags, then the order's decisions, then the rules' (ap: a
    finished result's log). A choice made here is left out, so that taking it back shows what was there before."""
    wo = wo if isinstance(wo, dict) else {}; roles = wo.get('rolemap') if isinstance(wo.get('rolemap'), dict) else {}
    out = {x['obj']: roles.get(x.get('style')) or x.get('level') for x in _l(data.get('lines'))}
    out.update({r['obj']: r.get('type') for r in _l(wo.get('retype')) if r.get('obj') in out})
    out.update({r['obj']: r['now'] for r in (ruleheads.rows(ap) if ap else []) if r.get('obj') in out})
    return {k: v for k, v in out.items() if v in LEVELS}


# ---- the choice, in the shape of review/core.py addable()
def addable(data, wo=None, ap=None, was=None, labels=None):
    """The groups as the review page shows them. was: the order of the session a review starts from; its groups come first, with the same lines."""
    if not isinstance(data, dict): return []
    now = levels(data, wo, ap); level_of = lambda x: now.get(x['obj']); by = {x['obj']: x for x in _l(data.get('lines'))}; out, taken = [], set()
    for it in _l((was or {}).get(KEY)):
        old = [r.get('obj') for k in ('lines', 'left') for r in _l(it.get(k))]; g = sorted((by[o] for o in old if o in by), key=_order)
        if g: out.append(_item({'id': it.get('id'), 'kind': kind(g[0]['text'], g[0]['italic']), 'lines': g}, data, level_of, labels, it)); taken |= set(old)
    art = (wo or {}).get('artifacts'); hidden = {r.get('obj') for r in _l((art if isinstance(art, dict) else {}).get('elements'))}
    for o in offers({**data, 'lines': [x for x in _l(data.get('lines')) if x['obj'] not in hidden]}, level_of):      # a line hidden from screen readers is no heading
        g = [x for x in o['lines'] if x['obj'] not in taken]
        if len(g) < len(o['lines']) and not fits([x for x in g if not level_of(x)]): continue
        out.append(_item({**o, 'id': 'g' + g[0]['obj'].replace(' ', '-'), 'lines': g}, data, level_of, labels))
    return out


def sha(rows):
    """What a group shows, for a choice to leave it as it is (review/leftasis.py): the same lines with the same words, in any order."""
    return hashlib.sha256('\x1f'.join(sorted(f'{r["obj"]}|{r["page"]}|{r["text"]}' for r in rows)).encode()).hexdigest()[:16]


def _item(g, data, level_of, labels=None, earlier=None):
    lab = lambda p: (labels or {}).get(str(p)) or (labels or {}).get(p); p = g['lines'][0]['page']
    rows = [{'obj': x['obj'], 'page': x['page'], 'label': lab(x['page']), 'text': x['text'].strip(), 'box': x['box'], 'vis': x['vis'], **{k: x[k] for k in ('y', 'of') if k in x}, **({'odd': o} if o else {}), 'on': on,
             **({'level': l} if (l := level_of(x)) else {})} for x, o, on in marked(g['lines'], {x['obj'] for x in g['lines'] if x.get('level') and not level_of(x)})]
    rows += [{'obj': x['obj'], 'page': x['page'], 'label': lab(x['page']), 'text': x['text'].strip(), 'box': x['box'], 'vis': x['vis'], 'on': False, 'why': JOINED} for x in with_text(data, g)]
    e = None if not earlier else {'level': earlier.get('level'), **{k: {r['obj']: {'by': r.get('by'), 'on': r.get('on')} for r in _l(earlier.get(k))} for k in ('lines', 'left')}}
    return {'id': f'add:{KIND}:{g["id"]}', 'kind': KIND, 'key': KIND, 'target': g['id'], 'label': f'Lines that look alike, from PDF {p}', 'page': p, 'page_label': lab(p), 'before': None, 'default': None,
            'edit': KIND, 'options': list(LEVELS), 'context': {}, 'images': [], 'sha': sha(rows), 'offer': {'kind': g['kind'], 'level': suggested(data, g['lines'], level_of), 'lines': rows, **({'start': g['start']} if g.get('start') else {})},
            **({'earlier': e} if e else {})}


def find(adds, data, obj, wo=None, ap=None, labels=None):
    """"Find lines that look like this one": the card that holds the line, added to adds when no group shows it yet; or the words why there is none."""
    have = adds.setdefault(KIND, [])
    if t := next((t for t in have if any(r['obj'] == obj and not r.get('why') for r in t['offer']['lines'])), None): return t
    now = levels(data, wo, ap); level_of = lambda x: now.get(x['obj'])
    g = like(data, obj, level_of, {r['obj'] for t in have for r in t['offer']['lines']})
    if isinstance(g, str): return g
    have.append(_item(g, data, level_of, labels)); return have[-1]


def on_page(adds, data, page, wo=None, ap=None, labels=None):
    """The lines of a page that a person may start a group from, from the top: {obj, text, box, vis, level?, card?: the group that shows it, why?}."""
    now = levels(data, wo, ap); card = {r['obj']: t['id'] for t in adds.get(KIND) or [] for r in t['offer']['lines'] if not r.get('why')}
    why = lambda x: JOINED if x.get('joined') else IN_TABLE_NOW if x.get('table') else IN_PICTURE if x.get('picture') else None
    return [{'obj': x['obj'], 'text': x['text'].strip(), 'box': x['box'], 'vis': x['vis'], **({'level': now[x['obj']]} if x['obj'] in now else {}),
             **({'card': card[x['obj']]} if x['obj'] in card else {}), **({'why': w} if (w := why(x)) else {})}
            for x in sorted((x for x in _l(data.get('lines')) if x['page'] == page), key=_order)]


def widen(adds, data, additions, wo=None, ap=None, labels=None):
    """A saved draft's groups that a person started from one line, found again: they are not among the groups offered to everyone."""
    have = {t['target'] for t in adds.get(KIND) or []}
    for a in _l(additions):
        t = str(a.get('target') or '')
        if a.get('kind') == KIND and t.startswith('like-') and t not in have and isinstance(data, dict): find(adds, data, t[5:].replace('-', ' '), wo, ap, labels); have.add(t)


def forget(adds, ids, additions):
    """Groups that a person started from one line and removed again (their ids): their lines are free for another group. One with a saved choice, in this
    draft (additions) or in an earlier session, stays."""
    kept = {str(a.get('target') or '') for a in _l(additions)}; ids = set(ids) if isinstance(ids, list) and all(isinstance(i, str) for i in ids) else ()
    adds[KIND] = [t for t in adds.get(KIND) or [] if t['id'] not in ids or not t['target'].startswith('like-') or t['target'] in kept or t.get('earlier')]


def add(wo, t, v, reviewer='', tag=None, by='', names=None):
    """One choice into the work order: {level, on: [the ticked lines]}. A line that has the level already is left out: nothing changes there. by: the
    name stored with the press on the group's button (review/core.py press_name); names: {obj: who ticked or cleared that line after it}. A line whose
    choice is the earlier session's keeps the name and the day it was made under, unless someone else makes it anew."""
    v = v if isinstance(v, dict) else {}; to, on = v.get('level'), v.get('on'); rows = {r['obj']: r for r in t['offer']['lines'] if not r.get('why')}
    if to not in LEVELS: return 'not a heading level'
    if not isinstance(on, list) or not on: return 'no line is ticked'
    if any(not isinstance(o, str) or o not in rows for o in on): return UNKNOWN
    e = t.get('earlier') or {}; today = datetime.date.today().isoformat(); on = set(on); names = names if isinstance(names, dict) else {}
    def row(r, was):
        w, n = was.get(r['obj']) or {}, str(names.get(r['obj']) or by or '').strip()
        return {**{k: r[k] for k in ('obj', 'page', 'text', 'y', 'of') if k in r}, **(dict(w) if w.get('by') and n in ('', w['by']) else {'by': n or str(reviewer or '').strip(), 'on': today})}
    new = [row(r, (e.get('lines') or {}) if e.get('level') == to else {}) for o, r in rows.items() if o in on and r.get('level') != to]
    left = [row(r, e.get('left') or {}) for o, r in rows.items() if o not in on and r.get('level') != to]
    if not new: return 'every ticked line has this level already'
    wo.setdefault(KEY, []).append({'id': t['target'], 'level': to, 'lines': new, **({'left': left} if left else {}), **(tag or {})})
    return None


def settle(wo, refused):
    """One line, one level. The AI's own level gives way; one that a person gave on a card, or the choice for a rule's heading, does not."""
    if KEY not in wo: return
    person = lambda r: r.get('changed_by') or str(r.get('why') or '').startswith(('added by ', 'added in review'))
    fixed = {r.get('obj') for r in _l(wo.get('retype')) if person(r)} | {r.get('obj') for r in _l(wo.get('rule_headings'))}; keep, mine = [], set()
    for it in wo[KEY]:
        objs = {r['obj'] for r in it['lines']}; clash = objs & fixed
        if clash or objs & mine:
            refused.append({'id': f'add:{KIND}:{it["id"]}', 'why': ELSEWHERE if clash else TWICE, 'lines': sorted(clash or objs & mine)}); continue
        keep.append(it); mine |= objs
    if keep: wo[KEY] = keep
    else: del wo[KEY]
    if mine and wo.get('retype'):
        wo['retype'] = [r for r in wo['retype'] if not (isinstance(r, dict) and r.get('obj') in mine)]
        if not wo['retype']: del wo['retype']


def check_orders(wo, data, drop):
    """drop(where, item, why) for each entry that isn't a person's choice for lines of this book as the audit wrote them."""
    if KEY not in wo: return
    by = {x['obj']: x for x in _l((data or {}).get('lines'))}; good, seen = [], set()
    for it in wo[KEY] if isinstance(wo[KEY], list) else []:
        rows = _l(it.get('lines')) if isinstance(it, dict) else []; both = rows + (_l(it.get('left')) if rows else [])
        ok = lambda r: (x := by.get(r.get('obj'))) and x['page'] == r.get('page') and alike(x, r) and not (x.get('joined') or x.get('table') or x.get('picture'))
        why = ('' if rows else 'no line is ticked') or ('not a heading level' if it.get('level') not in LEVELS else UNKNOWN if not all(map(ok, both)) else NOBODY if not all(r.get('by') for r in both)
                                                       else TWICE if seen & {r['obj'] for r in rows} or len({r['obj'] for r in both}) < len(both) else '')
        if why: drop(KEY, short(it), why); continue
        seen |= {r['obj'] for r in rows}; good.append(it)
    if good: wo[KEY] = good
    else: del wo[KEY]


def short(it):
    """An entry without the words of the book, for the list of what the reviewer changed."""
    return {'level': it.get('level'), 'lines': len(_l(it.get('lines'))), 'left': len(_l(it.get('left')))} if isinstance(it, dict) else it


def retypes(wo):
    """{obj: (level, the group's id)}: every line that a person's choice makes a heading."""
    return {r['obj']: (it.get('level'), it.get('id')) for it in _l((wo or {}).get(KEY)) for r in _l(it.get('lines')) if r.get('obj')}


def people(it, day=str):
    """Who decided the lines of an entry, in words: "Kim on December 24, 2026", or each with their number of lines."""
    n = collections.Counter((r.get('by'), r.get('on')) for r in _l(it.get('lines')))
    if len(n) == 1: (by, on), = n; return f'{by} on {day(on)}'
    return ', '.join(f'{by} on {day(on)} ({k} {"line" if k == 1 else "lines"})' for (by, on), k in n.most_common())
