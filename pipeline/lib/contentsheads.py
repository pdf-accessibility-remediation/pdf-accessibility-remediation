"""contentsheads.py: headings a book's own contents page names (#227, 224b H-2). A typewritten book sets its headings in the size and
weight of its text, so the auto-tagger makes them paragraphs and the audit has no line to offer the AI. The contents page still
names each one and its page. Reads only: apply.py's fix_contents_heads() gives the entries it built and the book's lines, and
writes the tags.

A line becomes a heading when it is the entry's title, stands on the page that the entry's number points to, and its level is
certain. Every doubt leaves the line as it was (225r C4-C7): a heading that is wrong is worse than one that is missing."""

import collections, difflib, re
from lib import bandlines, contents

LINE_MAX = 200  # characters: a longer tag is a paragraph
AGREE = 3  # entries that must agree on how far the printed page numbers stand from the PDF's
LETTERS_MIN = 4  # a title with fewer letters says too little
ALIKE_MIN, ALIKE = 8, 0.88  # a title this long may differ by an OCR slip: this alike
SET_IN = 12  # pt: an entry printed this far to the right of its page's others belongs to the one above it
SAME_X = 3
A_LETTER = 10  # pt: the most a letter of a numeral takes, when numerals are lined up on the right by eye
WORD = r'(?:chapter|appendix|lesson|unit|part|section|book)'
NO = r'(?:[ivxlc]{1,7}|\d{1,3}|[a-z])'
LABEL = re.compile(rf'^(?:{WORD}\s+)?{NO}\s?[.:)]\s+|^{WORD}\s+{NO}\s+', re.I)
SERIES = re.compile(
    rf'^(?:({WORD})\s+)?{NO.replace("(?:", "(", 1)}(?:\s?([.:)])\s+|\s+)', re.I
)  # the word, the number, its punctuation
LABEL_KEY = re.compile(rf'{WORD}?(?:\d{{1,3}}|[a-z]|([ivxl]{{2,7}}))|{WORD}', re.I)  # the same, letters and digits only
LABEL_LONG = 15  # the longest one: "appendix" and a numeral of seven letters
CAPTION = re.compile(
    r'^(?:fig(?:ure)?s?|tables?|maps?|plates?|charts?|photo(?:graph)?s?|illustrations?)\b|^\d+[.-]\d+\b', re.I
)
KINDS = r'(?:tables?|figures?|maps?|plates?|charts?|graphs?|diagrams?|photographs?|illustrations?|exhibits?)'
PAGE_NO, CONT = (
    r'(?:[ivxlc\d]{1,6})',
    r'(?:\s*\(?cont(?:inued|[.\'’]?d)?\.?\)?)?',
)  # the page's own number beside the title; "(continued)"
LIST_TITLE = re.compile(
    rf'^(?:{PAGE_NO}\s+)?(?:(?:a\s+)?list\s+of\s+)?{KINDS}(?:(?:\s*,\s*|\s+(?:and|&)\s+|\s*,\s*and\s+){KINDS})*{CONT}[\s.:]*{PAGE_NO}?$',
    re.I,
)
CONTENTS_TITLE = re.compile(rf'^(?:{PAGE_NO}\s+)?(?:table\s+of\s+)?contents{CONT}[\s.:]*{PAGE_NO}?$', re.I)
CAPTIONED = re.compile(
    r'^(?:fig(?:ure)?s?|tables?|maps?|plates?|charts?|graphs?|diagrams?|photo(?:graph)?s?|illustrations?|exhibits?)\b[\s.]*(?:'
    r'(?:[a-z][-–.]?)?\d+(?:[.\-–]\d+)*[a-z]?\b|(?:[ivxlc]+|[a-z])[.:)]|'  # "Table 4", "Fig. 4.2a", "Table C-3", "Table II."
    r'(?-i:(?=[XVILC]{2})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})(?!\w)|[XVI]$))',
    re.I,
)  # "Table II" too, but not "Map A Route" or "Map I Drew"


def key(t):
    return ''.join(c for c in t.casefold() if c.isalnum())


def letters(t):
    return ''.join(c for c in t.casefold() if c.isalpha())


def in_lists(pages):
    """The ids of the entries that stand in a list of tables, figures or maps, where a table's title may have no "Table 4" before it. pages: [(page,
    [(text, segments before it)] of its first line and its heading tags, [(segment, item)])], in order. A list goes on over the next pages, until a
    page opens with "Contents" where the one before didn't, or "Contents" stands further down a page and the page numbers start again below it. Where a
    page's first line could be a list's title or an entry ("Maps 245"), it is a title: a heading that is missing is better than a wrong one."""
    out, on, was, top, last, over = (
        set(),
        False,
        None,
        '',
        None,
        False,
    )  # over: "Contents" stands above the page's first entry
    arabic = lambda it: it['number'][1] if it['number'] and it['number'][0] == 1 else None
    for p, heads, got in pages:
        first = heads[0][0] if heads else ''
        if p - 1 != was or CONTENTS_TITLE.match(first) and not CONTENTS_TITLE.match(top):
            on, last = False, None
        head = over and p - 1 == was  # on the page before too: a running head, also under the page's own number
        over = any(
            CONTENTS_TITLE.match(t)
            for t in (*(t for t, n in heads if not n), *(it['text'] for _, it in got[:1] if it['kind'] == 'heading'))
        )
        was, top, todo = p, first, list(heads)
        nos = [arabic(it) for _, it in got]
        after = lambda k: next((n for n in nos[k:] if n is not None), None)
        for k, (seg, it) in enumerate(got):
            again = last is not None and after(k) is not None and after(k) < last  # the page numbers start again here
            here, todo = [t for t, n in todo if n <= seg], [(t, n) for t, n in todo if n > seg]
            line = it['text'] if it['kind'] == 'heading' and not it['unread'] else ''  # a title among the entries
            if (
                on
                and again
                and (k or not (CONTENTS_TITLE.match(first) or head))
                and any(CONTENTS_TITLE.match(t) for t in (*here, line))
            ):
                on = False  # never by the running head over a list that goes on
            if any(LIST_TITLE.match(t) for t in here) or again and LIST_TITLE.match(line):
                on = True
            if on:
                out.add(id(it))
            if nos[k] is not None:
                last = nos[k]
    return out


def entries(items):
    """[{'page', 'text', 'number', 'x', 'starts', 'in_list'}] of the built contents entries, in order -> the titles to look for: 'title', 'keys' (with
    its own label and without it), 'label', and what the item had. A figure, table or map in a list of them is no heading."""
    out = []
    for it in items:
        t = (re.sub(r'[\s.·…]+[\divxlcIO]{1,6}$', '', it['text']) if it['number'] else it['text']).strip(' .')
        if CAPTION.match(t) or it.get('in_list'):
            continue
        bare = LABEL.sub('', t)
        out.append(
            {
                **it,
                'title': t,
                'keys': {k for k in (key(t), key(bare)) if sum(c.isalpha() for c in k) >= LETTERS_MIN},
                'label': bare != t,
            }
        )
    return out


def _alike(a, b):
    """The same words, an OCR slip aside; their digits must agree ("Survey 1901" isn't "Survey 1902")."""
    if a == b:
        return True
    if (
        len(b) < ALIKE_MIN
        or abs(len(a) - len(b)) > max(2, len(b) // 10)
        or re.findall(r'\d+', a) != re.findall(r'\d+', b)
    ):
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return (
        m.real_quick_ratio() > ALIKE and m.quick_ratio() > ALIKE and m.ratio() > ALIKE
    )  # the quick ones are never below ratio()


def same_title(k, q):
    """The line (its key()) is the title (its key), at most with a number or label of its own before it ("III. The Tides"), never other
    words ("He took The Stone Road", 225r C6)."""
    if _alike(k, q):
        return True
    m = LABEL_KEY.fullmatch(k[: -len(q)]) if len(q) >= ALIKE_MIN and k.endswith(q) else None
    return bool(m and not (m[1] and not contents.ROMAN.match(m[1])))


def hits(keys, by_len):
    """The places of the lines that are the title under any of its keys, in order. by_len: {length: {a line's key(): [its places]}}. Only lines whose
    length can match are compared: a book has thousands of lines for each entry."""
    out = set()
    for q in keys:
        off = max(2, len(q) // 10)  # as _alike() allows; a label before the title makes the line longer
        for n in range(len(q) - off, len(q) + max(off, LABEL_LONG) + 1):
            for k, at in by_len.get(n, {}).items():
                if same_title(k, q):
                    out.update(at)
    return sorted(out)


def offset(ents, lines):
    """How far the PDF's pages stand from the printed numbers, when enough entries agree and no other distance has as many."""
    n = collections.Counter(
        p - e['number'][1] for e in ents if e['number'] and e['number'][0] == 1 for p in {l['page'] for l in e['hits']}
    )
    top = n.most_common(2)
    return top[0][0] if top and top[0][1] >= AGREE and (len(top) < 2 or top[1][1] < top[0][1]) else None


def running(l, top, head_at):
    """The line is a running head: it opens its page and a page near it opens with the same words, or it stands at the height of
    the running heads that are hidden (a chapter of two pages has no second one, 225r C6). top(page): the page's first line."""
    k = letters(l['text'])
    if sum(abs(at - l['at']) <= bandlines.HEIGHT for at in head_at) >= bandlines.AS_HIGH:
        return True

    def opens(p):
        t = letters(top(p))
        return (
            t == k or abs(len(t) - len(k)) < 3 and difflib.SequenceMatcher(None, k, t, autojunk=False).ratio() > ALIKE
        )

    return opens(l['page']) and any(opens(l['page'] + d) for d in (-4, -3, -2, -1, 1, 2, 3, 4))


def numbering(e):
    """An entry's own number: ({what kind of numbering it can be: its value}, where the title after it starts or None, its length), or None
    without one. "C." is a letter or a Roman 100, so it has two readings; a misread numeral ("VIL.") has none."""
    m = SERIES.match(e['text'])
    if not m or not (m[3] or m[1] or m[2].isdigit() or m[2].isupper() and contents.roman(m[2])):
        return None
    no, word = m[2], (m[1] or '').lower()
    case = no.isupper()
    if no.isdigit():
        vals = {(word, 'arabic'): int(no)}
    else:
        vals = {
            (word, k, case): v
            for k, v in (('roman', contents.roman(no)), ('letter', len(no) == 1 and ord(no.lower())))
            if v
        }
    label, seen = ''.join(m[0].split()), ''
    for x, t in e.get('starts') or ():
        if len(seen) >= len(label):
            return vals, x if seen == label else None, len(no)
        seen += t
    return vals, None, len(no)


def places(ents):
    """Sets where each entry starts for the comparison ('at'), and 'unsure' when that says nothing about its level (227r F1).
    Chapters of one series (I, II, III …) start at one place, the leftmost, also when their numerals are lined up on the right: "I." is
    then printed further in than "VIII.", and only the titles after them start alike."""
    runs = []  # [{'page', 'vals': the last member's, 'in': its members}]
    for j, e in enumerate(ents):
        e['at'], e['unsure'], e['numbered'] = e['x'], False, e['label']
        n = numbering(e)
        e['title_x'], e['digits'] = n[1:] if n else (None, 0)
        if not n:
            continue
        best = None
        for r in runs:
            if r['page'] != e['page']:
                continue
            last = ents[r['in'][-1]]
            beside = (
                e['title_x'] is not None
                and last['title_x'] is not None
                and abs(e['title_x'] - last['title_x']) <= SAME_X
            )
            step = min((v - r['vals'][k] for k, v in n[0].items() if k in r['vals'] and v > r['vals'][k]), default=None)
            #   the very next number, not quite in line: further in for each letter it is shorter by, further out for each it is longer by
            shift, more = e['x'] - last['x'], last['digits'] - e['digits']
            if beside or abs(shift) <= SAME_X:
                rank = (
                    (0, step) if step else (2, 0) if beside and not n[0] else None
                )  # (2, 0): a misread numeral, in its place
            else:
                rank = (1, step) if step == 1 and shift * more > 0 and abs(shift) <= A_LETTER * abs(more) else None
            if rank and (best is None or rank <= best[0]):
                best = rank, r
        if best is None:
            runs.append({'page': e['page'], 'vals': n[0], 'in': [j]})
            continue
        r = best[1]
        r['in'].append(j)
        if n[0]:
            r['vals'] = {k: v for k, v in n[0].items() if v > r['vals'].get(k, v)}
    left, wide = {}, {}  # wide: kind of numbering -> its widest numeral, when they are lined up on the right
    for e in ents:
        left[e['page']] = min(left.get(e['page'], e['x']), e['x'])
    for r in runs:
        xs, ts = [ents[i]['x'] for i in r['in']], [ents[i]['title_x'] for i in r['in']]
        r['right'] = None not in ts and max(xs) - min(xs) > max(SAME_X, max(ts) - min(ts))
        r['title'] = min(ts) if r['right'] else None
        for k in r['vals'] if r['right'] else ():
            wide[k] = max(wide.get(k, 0), *(t - x for t, x in zip(ts, xs)))
    for r in runs:
        r['at'] = min(
            ents[i]['x'] for i in r['in']
        )  # short numerals only ("I." to "III."): the place of the widest one in the contents
        if r['right'] and not any(
            q is not r and q['page'] == r['page'] and q['vals'].keys() & r['vals'].keys() for q in runs
        ):
            r['at'] = min(r['at'], max(left[r['page']], r['title'] - max(wide[k] for k in r['vals'])))
        for i in r['in']:
            ents[i]['at'] = r['at']
            ents[i]['numbered'] = any(ents[n]['label'] for n in r['in'])
    for r in runs:
        for i, e in enumerate(ents):
            if e['page'] != r['page'] or i in r['in']:
                continue
            #   it starts among the numerals, or as a numeral of the same column, but is none of the series: a misread one
            if (
                r['right']
                and e['x'] > r['at'] + SET_IN
                and (
                    e['x'] < r['title'] - SAME_X
                    or e['title_x'] is not None
                    and abs(e['title_x'] - r['title']) <= SAME_X
                )
            ):
                e['unsure'] = True
            #   "Bibliography" below the last chapter's title: a chapter too, unless the chapters before have entries there as well
            own = ents[r['in'][-1]]['title_x']
            if (
                len(r['in']) >= AGREE
                and i > r['in'][-1]
                and own is not None
                and abs(e['x'] - own) <= SAME_X
                and e['title_x'] is None
                and not any(
                    ents[n]['title_x'] is None and abs(ents[n]['x'] - e['x']) <= SAME_X
                    for n in range(r['in'][0], r['in'][-1])
                    if n not in r['in']
                )
            ):
                e['unsure'] = True
    for p in left:  # centered titles: nearly every entry starts at a place of its own
        here = [e for e in ents if e['page'] == p]
        starts = []
        for x in sorted(e['at'] for e in here):
            if not starts or x > starts[-1] + SAME_X:
                starts.append(x)
        if len(starts) > max(3, len(here) / 2):
            for e in here:
                e['unsure'] = True


def parents(ents):
    """The entry each one belongs to (its place in ents), None for one that stands by itself, or 'unknown'. Indents are compared within
    one contents page, since the next may be printed further to the right (225r C5)."""
    places(ents)
    left = {}
    for e in ents:
        left[e['page']] = min(left.get(e['page'], e['at']), e['at'])
    out = []
    for j, e in enumerate(ents):
        before = [i for i in range(j) if ents[i]['page'] == e['page']]
        if e['at'] > left[e['page']] + SET_IN:
            out.append(next((i for i in reversed(before) if ents[i]['at'] < e['at'] - SET_IN / 2), 'unknown'))
            continue
        up = next(
            (i for i in reversed(range(j)) if not ents[i]['numbered']), None
        )  # numbered parts under a title without a page number
        out.append(up if e['numbered'] and up is not None and not ents[up]['number'] else None)
    return out


def plan(items, lines, top, head_at=()):
    """What to change: {'made': [(line's place, level)], 'already': n, 'level': [line's place], 'offset': n or None}. 'level': titles that
    were found but left as they were, because their level isn't certain.
    lines: the book's headings and short paragraphs in reading order, {'page', 'text', 'level' (None: a paragraph; 0: a heading without
    one), 'free' (the step may change its tag), 'at' (its height on the page)}."""
    ents = entries(items)
    toc = {i['page'] for i in items}
    out = {'made': [], 'already': 0, 'level': [], 'offset': None}
    at = [i for i, l in enumerate(lines) if l['page'] and l['page'] not in toc]
    keyed, by_len = {i: key(lines[i]['text']) for i in at}, {}  # each line's key once, not once for each entry
    for i, k in keyed.items():
        by_len.setdefault(len(k), {}).setdefault(k, []).append(i)
    for e in ents:
        e['hits'] = [{**lines[i], 'i': i} for i in hits(e['keys'], by_len)]
    off = out['offset'] = offset(ents, lines)
    if off is None:
        return out
    for e in ents:
        e['on'] = e['number'][1] + off if e['number'] and e['number'][0] == 1 else None
    found, level = {}, {}  # entry -> its line that can become a heading; entry -> the level it has or gets
    for j, e in reversed(list(enumerate(ents))):
        page = e['on']
        if page is None and not e['number'] and j + 1 < len(ents):
            page = ents[j + 1]['on']  # a title over its parts: on the first one's page
        here = (
            [
                h
                for h in e['hits']
                if h['page'] == page and (h['level'] is not None or not CAPTIONED.match(h['text'].strip()))
            ]
            if page
            else []
        )  # nor a table's own caption
        if e['on'] is None and here:  # and just above it: "Population" could be a table's title anywhere else (225r C6)
            nx = found.get(j + 1) or ents[j + 1].get('head')
            here = [
                h
                for h in here
                if nx and h['i'] < nx['i'] and not any(lines[i]['page'] == page for i in range(h['i'] + 1, nx['i']))
            ]
        heads = [h for h in here if h['level'] is not None] or [
            {**lines[i], 'i': i}
            for i in at
            if e['on']
            and lines[i]['page'] == e['on']
            and lines[i]['level'] is not None
            and any(len(q) >= ALIKE_MIN and q in keyed[i] for q in e['keys'])
        ]
        if heads:
            e['head'] = heads[0]
            out['already'] += 1
            level[j] = heads[0]['level']
            continue
        here = [
            h for h in here if not running(h, lambda p: '' if p in toc else top(p), head_at)
        ]  # the contents page may open with this very entry
        if len(here) == 1 and here[0]['free']:
            found[j] = here[0]
    ups = parents(ents)
    had = dict(level)
    tops = collections.Counter(v for j, v in had.items() if v and ups[j] is None)
    for j in sorted(found):
        e, up = ents[j], ups[j]
        like = collections.Counter(
            had[i]
            for i in had
            if had[i]
            and i != j
            and ents[i]['page'] == e['page']
            and abs(ents[i]['at'] - e['at']) <= SAME_X
            and ups[i] == up
        )
        if e['unsure']:
            to = None
        elif like:
            to = like.most_common(1)[0][0]  # the entries beside it are headings already: their level
        elif up is None:
            to = tops.most_common(1)[0][0] if tops else 2
        else:
            to = (
                level[up] + 1 if up != 'unknown' and level.get(up) else None
            )  # its title wasn't found, so it has nothing to stand under
        i = found[j]['i']
        now = {**{n: l['level'] for n, l in enumerate(lines) if l['level']}, **dict(out['made'])}
        before = now[max(n for n in now if n < i)] if any(n < i for n in now) else 1
        after = now[min(n for n in now if n > i)] if any(n > i for n in now) else 0
        #   never a new level 1, and no level skipped before it or after it (225r C5)
        if to is None or not 2 <= to <= 6 or to > before + 1 or after > to + 1 and after <= before + 1:
            out['level'].append(i)
            continue
        out['made'].append((i, to))
        level[j] = to
    return out
