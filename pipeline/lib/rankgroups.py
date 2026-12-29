"""rankgroups.py (#227, wave C2): the AI's heading changes, with the headings that the book prints alike in one decision. Local code, no AI.

A book prints each rank of heading in one look: a font, a size, bold or italic, capitals. The AI is told the size and the share of bold only, so it can
give two printed ranks one level. A group holds the changes of one printed look, and a person sees every line of it before one press sets the level.

    outline(lines, digest, wo)      the book's headings in reading order, with the level before and after the AI's order
    look(chars), readable(...)      how a line is printed, and whether the file's font names say it at all
    alone(...)                      why a change stays a decision of its own, or None
    groups(...)                     [{id, look, level, rows, more, notes}], or, where the print can't be read, ten at a time (`ten`)
    skips(outline, levels)          the headings that would skip a level with the levels given
    listed(outline, pages)          a heading's depth in the book's printed contents, as depths() has it from the bookmarks

A group with a note is never ready to approve: a person confirms the note first. A row with a note is never ticked beforehand.
"""

import collections, re, statistics
from lib import headgroups, headlist

LEAST = 3  # changes of one look that make a group
SAME_SIZE = 0.5  # points: sizes of one look
LONG, WORDS = 20, 8  # words of a line that is hardly a heading; and of one that ends as a sentence does
SCAN_PAGES = 0.5  # the share of pages that are one picture, in a scan
LEVEL = re.compile(r'H[1-6]$')
STYLED = re.compile(
    r'bold|ital|obli|regular|roman|medium|semi|light|black|book|demi|heavy|condensed|sc\b|smallcaps', re.I
)
SPLIT = re.compile(r'\W*(appendix|appendices|appendixes|part|chapter|book|volume|title page)\b', re.I)
BOLD, ITALIC = re.compile(r'bold|black|heavy|demi', re.I), re.compile(r'ital|obli|[-,]it$', re.I)

SHARED, TWO, SCAN, UNREAD = (
    'Different Printed Look',
    'One Printed Look at Two Levels',
    'Printed Look Estimated from a Scan',
    'Printed Look Not Readable',
)
SENTENCE, SKIPS = 'Looks Like a Sentence', 'Skips a Level'
SAY = {
    'to or from text that is no heading': 'it becomes a heading, or stops being one',
    'to or from level 1': 'it changes to or from level 1',
    'there is something to check': 'its card has something to check',
    'a part, a chapter or an appendix': 'it is a part, a chapter or an appendix',
    'too few alike': 'too few lines printed like it change to the same level',
}  # alone()'s reasons, for the list below a group


def _l(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _key(t):
    return re.sub(r'[\W_]+', '', str(t or '')).casefold()


# ------------------------------------------------------------------ the headings
def outline(lines, digest, wo):
    """lines: the audit's file of lines (headgroups.FILE), in reading order. [{obj, page, text, was, now, style}]: every heading before or after the order.
    A line that shares its tag with the paragraph after it (`joined`) is left out: a level given to that tag would make the whole paragraph a heading."""
    wo = wo or {}
    roles = wo.get('rolemap') or {}
    new = {r['obj']: r.get('type') for r in _l(wo.get('retype')) if r.get('obj')}
    hidden = {r.get('obj') for r in _l((wo.get('artifacts') or {}).get('elements'))} | {
        r.get('obj') for r in _l(wo.get('join'))
    }  # folded into another heading
    rows = [x for x in _l((lines or {}).get('lines')) if not x.get('joined')]
    have = {x.get('obj') for x in rows}
    more = [
        x
        for k in ('headings', 'heading_candidates', 'elements')
        for x in _l((digest or {}).get(k))
        if x.get('obj') not in have and not have.add(x.get('obj'))
    ]
    if more:
        rows = sorted(
            [*rows, *more], key=lambda x: x.get('page') or 0
        )  # stable: the file's own order stays within a page
    out = []
    for x in rows:
        o, st = x.get('obj'), x.get('style')
        was = x.get('level') if LEVEL.match(str(x.get('level') or '')) else st if LEVEL.match(str(st or '')) else None
        now = None if o in hidden else new[o] if o in new else roles.get(st, was) if st in roles else was
        now = now if LEVEL.match(str(now or '')) else None
        if was or now:
            out.append(
                {
                    'obj': o,
                    'page': x.get('page'),
                    'text': ' '.join(str(x.get('text') or '').split()),
                    'was': was,
                    'now': now,
                    'style': st,
                }
            )
    return out


def skips(rows, levels=None):
    """{obj} of the headings with a level left out before them. levels: {obj: a level} in the place of the order's."""
    out, last = set(), 0
    for x in rows:
        n = headlist.level((levels or {}).get(x['obj'], x['now']))
        if not n:
            continue
        if last and n > last + 1:
            out.add(x['obj'])
        last = n
    return out


def depths(rows, digest):
    """{obj: its depth in the PDF's own bookmarks}, for the headings that a bookmark names on the same page."""
    by = collections.defaultdict(list)
    for b in (digest or {}).get('bookmarks') or []:
        if isinstance(b, (list, tuple)) and len(b) >= 3 and isinstance(b[0], int):
            by[b[2]].append((_key(b[1]), b[0], str(b[1]).rstrip().endswith('…')))
    out = {}
    for x in rows:
        k = _key(x['text'])
        hit = {
            d
            for t, d, cut in by.get(x['page'], ())
            if len(k) > 3
            and t
            and (t == k or cut and k.startswith(t) or min(len(t), len(k)) > 7 and (t.endswith(k) or k.endswith(t)))
        }
        if len(hit) == 1:
            out[x['obj']] = hit.pop()
    return out


def against(rows, deep):
    """{obj}: the headings whose place in the bookmarks contradicts the level the order gives them: no deeper than the heading above them, or at another
    depth than most headings of the level."""
    out, above, at = set(), {}, collections.defaultdict(collections.Counter)
    for x in rows:
        if x['now'] and x['obj'] in deep:
            at[x['now']][deep[x['obj']]] += 1
    usual = {n: c.most_common(1)[0] for n, c in at.items()}
    for x in rows:
        n = headlist.level(x['now'])
        if not n:
            continue
        above = {k: v for k, v in above.items() if k < n}
        d = deep.get(x['obj'])
        over = next((above[k] for k in sorted(above, reverse=True) if above[k] is not None), None)
        if d is not None:
            most, count = usual[x['now']]
            if over is not None and d <= over or d != most and count > 1:
                out.add(x['obj'])
        above[n] = d
    return out


ENTRY_NO = re.compile(
    r'[\s.·•…_|]+(?:\d{1,4}|[ivxlc]{1,7})\W*$', re.I
)  # an entry's page number, with the dots before it
OWN_NO = re.compile(
    r'^\W*(?:(?:chapter|part|section|unit|lesson)\s+)?(?:\d{1,3}(?:\.\d{1,3})*|[ivxlc]{1,6})[.:)]?\s+', re.I
)
INDENT = 3  # points between two depths of a contents page


def listed(rows, pages):
    """{obj: its depth in the book's own printed contents}, for the headings that one entry names. pages: {page: [(x0, text, look or None)]}, the printed
    lines of the contents pages. An entry's depth is how far it is set in; among entries set in alike, how it is printed, in the order of the page. A title
    that stands there or in the book more than once says nothing here."""
    lines = []
    for p, ls in sorted((pages or {}).items()):
        left = min(
            (x for q, l in pages.items() if q % 2 == p % 2 for x, *_ in l), default=0
        )  # a left page and a right one have their own margins
        for x, t, k in ls:
            t = ' '.join(str(t).split())
            cut = ENTRY_NO.sub('', t)
            for name in {_key(cut), _key(OWN_NO.sub('', cut))}:
                if len(name) > 3:
                    lines.append((name, x - left, k, p))
    named = collections.defaultdict(set)
    for name, x, k, p in lines:
        named[name].add((x, k, p))
    heads = collections.defaultdict(set)
    last = max(pages or {0: 0})
    for x in rows:
        if x['now'] and (x['page'] or 0) > last:
            for name in {_key(x['text']), _key(OWN_NO.sub('', x['text']))}:
                heads[name].add(x['obj'])
    got = {}
    for name, objs in heads.items():
        hit = named.get(name) or set().union(
            *[v for n, v in named.items() if min(len(n), len(name)) > 9 and (n.startswith(name) or name.startswith(n))]
            or [set()]
        )
        if len(objs) == 1 and len(hit) == 1:
            got[next(iter(objs))] = next(iter(hit))
    steps, at = {}, None
    for x in sorted({x for x, _, _ in got.values()}):
        at = x if at is None or x - at > INDENT else at
        steps[x] = at
    kinds = {}
    for name, x, k, p in lines:
        if x in steps:
            kinds.setdefault((steps[x], k), len(kinds))
    rank = {c: i for i, c in enumerate(sorted(kinds, key=lambda c: (c[0], kinds[c])))}
    return {o: rank[steps[x], k] for o, (x, k, _) in got.items()}


# ------------------------------------------------------------------ how a line is printed
def look(chars):
    """(the font, bold, italic, capitals, size), or None for a line in two fonts or sizes. Spaces and signs don't count."""
    cs = [c for c in chars or [] if c['text'].isalnum()]
    if not cs:
        return None
    fonts = {re.sub(r'^[A-Z]{6}\+', '', str(c.get('fontname') or '')) for c in cs}
    sizes = [c.get('size') or 0 for c in cs]
    if len(fonts) != 1 or max(sizes) - min(sizes) > SAME_SIZE:
        return None
    f = fonts.pop()
    return (
        f,
        bool(BOLD.search(f)),
        bool(ITALIC.search(f)),
        headgroups.capitals(''.join(c['text'] for c in cs)),
        round(statistics.median(sizes) * 2) / 2,
    )


def scanned(digest):
    """The letters are another tool's reading of a picture, so what they say of the print is that tool's guess."""
    q, n = (digest or {}).get('text_quality') or {}, ((digest or {}).get('source') or {}).get('pages') or 0
    return bool(n) and (q.get('pages_with_full_page_image') or 0) > SCAN_PAGES * n


def readable(looks, digest):
    """None, or why the print can't be read from the file."""
    if scanned(digest):
        return SCAN
    got = [k for k in looks.values() if k]
    names = {k[0] for k in got}
    return (
        None
        if got and sum(bool(STYLED.search(k[0])) for k in got) >= 0.3 * len(got) and len(got) > len(names)
        else UNREAD
    )


def say(k):
    """A look in words, as in 'bold italic, 10.5 points'."""
    font, bold, italic, caps, size = k
    return (
        ' '.join(w for w, on in (('bold', bold), ('italic', italic)) if on)
        + (
            ', capitals'
            if caps and (bold or italic)
            else 'capitals'
            if caps
            else ''
            if bold or italic
            else 'ordinary letters'
        )
        + f', {size:g} points ({re.sub(r"[-_,]+", " ", font).strip()})'
    )


# ------------------------------------------------------------------ the groups
def alone(it, row, named, lost, off, merged):
    """Why the change stays a card of its own. row: its line in outline(). named: tags that another decision names too. lost: skips(). off: against().
    merged: the styles that a merge joins."""
    a, b, t = it.get('before'), it.get('ai'), it.get('label') or ''
    if not (LEVEL.match(str(a or '')) and LEVEL.match(str(b or ''))):
        return 'to or from text that is no heading'
    if 'H1' in (a, b):
        return 'to or from level 1'
    if a == b:
        return 'the level stays'
    o = (it.get('context') or {}).get('obj')
    if row is None:
        return 'its line is not known'
    if (it.get('context') or {}).get('notes'):
        return 'there is something to check'
    return apart(row, t, named, lost, off, merged)


def apart(row, t, named, lost, off, merged):
    """What keeps a line out of every group, a line that the AI left as it is as well."""
    if SPLIT.match(t):
        return 'a part, a chapter or an appendix'
    if row['obj'] in named or row.get('style') in merged:
        return 'another decision is about it'
    if row['obj'] in off:
        return 'the bookmarks or the contents pages place it elsewhere'
    if row['obj'] in lost:
        return 'it skips a level'
    return None


def sentence(t):
    n = len(str(t).split())
    return n > LONG or n >= WORDS and bool(re.search(r'[.!;:,]["”’)\]]*$', str(t).strip()))


def groups(items, rows, looks, digest, wo, named=(), addable=(), why=None, contents=None):
    """items: the review's cards. rows: outline(). looks: {obj: look()}. named: the tags other decisions name. addable: the tags whose level a person may
    set. why: a dict that takes the reason for each card left alone. contents: listed(). [{id, ten, look, level, rows: [{id, obj, page, text, was, now, note}],
    more: [{obj, page, text, was, note}], notes: [{key, title, say}], levels: {a level: its notes}, left: [{id, obj, page, text, was, now, why}]}]. `notes` are
    those of the AI's level. `left`: the changes of lines printed alike that stay cards of their own."""
    why = {} if why is None else why
    at = {x['obj']: x for x in rows}
    lost, off = skips(rows), against(rows, depths(rows, digest)) | against(rows, contents or {})
    merged = {s for m in _l((wo or {}).get('merges')) for s in [m.get('style'), *(m.get('with') or [])]}
    cards = {}
    for it in items:
        if it.get('key') != 'retype':
            continue
        o = (it.get('context') or {}).get('obj')
        cards[o] = it
        r = alone(it, at.get(o), named, lost, off, merged)
        if r:
            why[it['id']] = r
    free = [it for it in cards.values() if it['id'] not in why]
    if not free:
        return []
    line = lambda it: {
        'id': it['id'],
        'obj': it['context']['obj'],
        'page': it.get('page'),
        'text': at[it['context']['obj']]['text'] or it['label'],
        'was': it['before'],
        'now': it['ai'],
        'note': SENTENCE if sentence(it['label']) else None,
    }
    place = {x['obj']: i for i, x in enumerate(rows)}
    unread = readable(looks, digest)
    out = []
    if unread:
        by = collections.defaultdict(list)
        for it in free:
            by[it['before'], it['ai']].append(it)
        for (a, b), its in sorted(by.items(), key=lambda g: (-len(g[1]), g[0])):
            if len(its) < LEAST:
                why.update({it['id']: 'too few alike' for it in its})
                continue
            out.append(
                {
                    'id': f'levels:{a}-{b}',
                    'ten': True,
                    'look': None,
                    'level': b,
                    'more': [],
                    'rows': [
                        {**line(it), 'note': line(it)['note'] or unread}
                        for it in sorted(its, key=lambda it: place[it['context']['obj']])
                    ],
                    'notes': [
                        {
                            'key': 'look',
                            'title': unread,
                            'say': "How these lines are printed can't be read from the file, so nothing is selected beforehand.",
                        }
                    ],
                }
            )
        return out
    prints = []
    size = _sizes(looks)
    of = lambda o: size.get(looks.get(o)) if looks.get(o) else None
    by = collections.defaultdict(list)
    for it in free:
        k = of(it['context']['obj'])
        if k is None:
            why[it['id']] = 'printed in more than one font, or its letters were not found'
        else:
            by[k, it['ai']].append(it)
    level_looks = collections.defaultdict(collections.Counter)  # after the order, every line, however few share a look
    for x in rows:
        if x['now']:
            level_looks[x['now']][of(x['obj'])] += 1
    for (k, b), its in sorted(by.items(), key=lambda g: (-len(g[1]), str(g[0]))):
        if len(its) < LEAST:
            why.update({it['id']: 'too few alike' for it in its})
            continue
        mine = {it['context']['obj'] for it in its}

        def notes(lv):  # what a person has to know about a level before all of these lines get it
            out = []
            others = [(o, n) for o, n in level_looks[lv].most_common() if o != k]
            other = collections.Counter(
                x['now'] for x in rows if x['now'] and x['now'] != lv and x['obj'] not in mine and of(x['obj']) == k
            )
            if others:
                n = sum(c for _, c in others)
                named_ = '; '.join(
                    f'{c} {"line" if c == 1 else "lines"} in '
                    + (say(o) if o else 'more than one font, or not readable')
                    for o, c in others[:3]
                )
                out.append(
                    {
                        'key': 'shared' + lv,
                        'title': SHARED,
                        'say': f"In the AI's order, level {lv[1]} also holds {n:,} {'heading that is' if n == 1 else 'headings that are'} printed differently: {named_}{'; and others' if len(others) > 3 else ''}. "
                        'Two printed looks usually mean two levels.',
                    }
                )
            if other:
                out.append(
                    {
                        'key': 'two' + lv,
                        'title': TWO,
                        'say': "In the AI's order, other lines printed like these have another level: "
                        + ', '.join(f'{c} at level {x[1]}' for x, c in sorted(other.items()))
                        + '.',
                    }
                )
            return out

        more = [
            {
                'obj': x['obj'],
                'page': x['page'],
                'text': x['text'],
                'was': x['now'],
                'note': SENTENCE if sentence(x['text']) else None,
            }
            for x in rows
            if x['now']
            and 'H1' not in (x['now'], x['was'])
            and of(x['obj']) == k
            and x['obj'] not in cards
            and x['obj'] in addable
            and not apart(x, x['text'], named, lost, off, merged)
        ]
        prints.append(k)
        out.append(
            {
                'id': 'look:' + '|'.join(map(str, (*k, b))),
                'ten': False,
                'look': say(k),
                'level': b,
                'more': more,
                'notes': notes(b),
                'levels': {lv: notes(lv) for lv in ('H2', 'H3', 'H4', 'H5', 'H6')},
                'rows': [line(it) for it in sorted(its, key=lambda it: place[it['context']['obj']])],
            }
        )
    for g, k in zip(out, prints):  # known only now: a level with too few changes is found on the way
        g['left'] = [
            {
                'id': it['id'],
                'obj': x['obj'],
                'page': it.get('page'),
                'text': x['text'] or it['label'],
                'was': it['before'],
                'now': it['ai'],
                'why': SAY.get(why[it['id']], why[it['id']]),
            }
            for x in rows
            for it in [cards.get(x['obj'])]
            if it and it['id'] in why and of(x['obj']) == k
        ]
    return out


def _sizes(looks):
    """{look: the same look with the smallest of the sizes that lie half a point apart or less}: one rank can be set in 10.5 and 11 points."""
    by = collections.defaultdict(set)
    for k in looks.values():
        if k:
            by[k[:4]].add(k[4])
    out = {}
    for flags, sizes in by.items():
        first = last = None
        for s in sorted(sizes):
            if last is None or s - first > SAME_SIZE:
                first = s
            out[flags + (s,)] = flags + (first,)
            last = s
    return out
