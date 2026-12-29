"""latetext.py: text that is read far after the page it is printed on, and the place a person gives it (#227, row 14). No PDF library: it works on
lib/latefig.py's blocks, so apply.py keeps its own tree walk and the tests need no PDF.

    from lib import latetext
    latetext.late(blocks)                 # the texts read too late, one group of blocks for each printed page
    latetext.whole(blocks, group)         # the tags to move: the highest ones that hold nothing but the group
    latetext.spots(blocks, moved, page)   # the places on that page between two whole paragraphs
    latetext.nearest(spots, box, boxes)   # the place where the text is printed
    latetext.ref(…) / latetext.found(ref, tags)      # what a tag is known by, and the one tag that still is it
    latetext.rows(log) / addable(rows)               # for the review page: the offers of a trial run, and the same in the shape of its other choices
    latetext.add / remove / chosen                   # a person's choice in the work order
    latetext.check_orders(wo, offers, drop)          # the work-order check's part

Work order key move_text (only a person writes it): [{id, page, text, tags: [ref, …], to: {side: 'after' | 'before', next_to: ref}, by, on, session}].
A ref is {obj, type, page, y, n, sum, text}: the tag's number (only when the PDF came with it), its type, its first page, its height there, how many
letters and digits it holds, a short sum of them, and its first words, for people.

A text moves whole, in one piece and in its own order: one tag, or tags that stand next to each other in the same section. It goes only to a place
between two whole paragraphs, and never out of a list, a table or a note.
"""

import collections, datetime, hashlib, json
from . import latefig, ocrpages, readorder

KEY = KIND = 'move_text'
LOG, DONE = 'late_texts', 'text_moves'  # apply.py's log: the offers of a trial run; the moves made
FAR = readorder.LATE_PAGES  # read more than so many pages after its own
MOST = 4  # a late run on more pages than this is a section of its own: the section move's work
TITLE = 2 * latefig.LINE  # a line of a title page is shorter than this
SAME = 2  # two heights on a page (points) are the same
GONE = 'the text was not found as it was shown on the review page, because another decision changed it'
NO_PLACE = 'the text it should be read next to was not found as it was shown on the review page'
INSIDE = 'it is part of a list, a table, a note or a figure'
PLACE_INSIDE = 'the place is inside a list, a table, a note or a figure'
APART = 'its paragraphs no longer stand next to each other in one section'
SELF = 'the place is inside the text that moves'
BOTH = 'the place is next to a text that is moved too'
SENTENCE = 'it would be read inside a sentence'
TWICE = 'another move already takes this text'
NOBODY = 'no name is given for who chose this place'
AGAIN = 'the text or its places changed since this was chosen'
UNKNOWN = 'not one of the places offered for this text'


def letters(t):
    return ''.join(c for c in t or '' if c.isalnum())


def ref(type_, page, y, text, obj=None):
    """What a tag is known by. text: its whole text, in reading order."""
    t = letters(text)
    return {
        **({'obj': obj} if obj else {}),
        'type': type_,
        'page': page,
        'y': None if y is None else round(y, 1),
        'n': len(t),
        'sum': hashlib.sha1(t.encode()).hexdigest()[:12],
        'text': cut(text),
    }


def alike(a, b):
    """The same words at the same place."""
    ys = a.get('y'), b.get('y')
    return all(a.get(k) == b.get(k) for k in ('page', 'n', 'sum')) and (
        ys == (None, None) or None not in ys and abs(ys[0] - ys[1]) <= SAME
    )


def found(r, tags):
    """The number (from 0) of the one tag of tags (refs) that r names, or None. A tag the PDF came with is known by its number and must still hold the
    same words at the same place. One that the pipeline made has a new number in each result: its type, words and place must fit exactly one tag."""
    got = [
        i
        for i, t in enumerate(tags)
        if (t.get('obj') == r['obj'] if r.get('obj') else not t.get('obj') and t.get('type') == r.get('type'))
        and alike(r, t)
    ]
    return got[0] if len(got) == 1 else None


def cut(t, n=80, end=False):
    """The first n characters of a text, or its last ones, in whole words."""
    t = ' '.join((t or '').split())
    if len(t) <= n:
        return t
    return '…' + t[-n:].split(' ', 1)[-1] if end else t[:n].rsplit(' ', 1)[0] + '…'


def late(blocks, far=FAR):
    """[(blocks, the last page read before them)]: the text read more than far pages after its own page, one group for each run of blocks that begin
    on the same page. The text that reads in page order (readorder's rule for sections) is what the others are measured against. Captions and notes
    are placed where they are referred to: never listed."""
    rows = [b for b in blocks if b['pages'] and b['kind'] == 'text' and not b.get('note')]
    keep = readorder._backbone([{'first': b['pages'][0], 'last': b['pages'][-1]} for b in rows])
    out, reach, run = [], 0, []

    def close():
        if run and len({p for b in run for p in b['pages']}) <= MOST:
            for b in run:
                if out and out[-1][0][-1] is before.get(id(b)) and out[-1][0][0]['pages'][0] == b['pages'][0]:
                    out[-1][0].append(b)
                else:
                    out.append(([b], reach))
        run.clear()

    before = {id(b): a for a, b in zip(rows, rows[1:])}
    for i, b in enumerate(rows):
        if i not in keep and reach - b['pages'][-1] > far:
            run.append(b)
            continue
        close()
        if i in keep:
            reach = max(reach, b['pages'][-1])
    close()
    return out


def whole(blocks, group):
    """[(id of a tag, id of its parent)]: the tags that hold the group. A section goes whole when all in it that has a page is of the group or a figure,
    table, caption or note of the same pages; so does such a figure between two of the group's own tags."""
    ids, ps = {b['id'] for b in group}, {p for b in group for p in b['pages']}
    mine = (
        lambda b: b['id'] in ids or not b['pages'] or (b['kind'] != 'text' or b.get('note')) and set(b['pages']) <= ps
    )
    other = {p for b in blocks if not mine(b) for p in b['path']}
    out = []

    def top(b):
        k = next(
            (k for k in range(1, len(b['path'])) if b['path'][k] not in other), None
        )  # path[0] is the document itself
        return (b['path'][k], b['path'][k - 1]) if k else (b['id'], b['path'][-1])

    for b in blocks[group[0]['at'] : group[-1]['at'] + 1]:
        if mine(b) and (t := top(b)) not in out:
            out.append(t)
    return out


def _heads(b):
    return b is not None and b['kind'] == 'text' and b.get('heading')


def in_sentence(y, z, text):
    """A sentence goes on from text block y to text block z (None: the book begins or ends there). A heading is whole, and so is the last line of a
    title page: it is short, and the next page begins in another style."""
    if z is None:
        return False
    if latefig.runs_on(text(z)):
        return True
    if y is None or _heads(y) or not latefig.cut_short(text(y)):
        return False
    t = text(y).strip()
    return not (
        len(t) < TITLE
        and t[-1] not in ',:;-‐–—'
        and y['pages'][-1] < z['pages'][0]
        and y.get('style') != z.get('style')
    )


def spots(blocks, moved, page, text, away=()):
    """[(side, block)]: the places where a text of this page can be read, in reading order: before the first block of each stretch of the page, and after
    each block that ends on it. moved: the ids of the blocks that move; away: those of other late texts, which are no neighbours, nor is a
    figure or table read after its page: the figure step moves it. On a page with nothing else on it, the place between the pages before and after it."""
    bs, out, reach = [], [], 0
    for b in blocks:
        if not b['pages'] or b['id'] in moved or b['id'] in away or b['kind'] != 'text' and reach > b['pages'][0] + 1:
            continue
        bs.append(b)
        reach = max(reach, b['pages'][-1]) if b['kind'] == 'text' else reach
    read = [b if b['kind'] == 'text' else None for b in bs]

    def prev(i):
        return next((b for b in reversed(read[:i]) if b), None)

    def next_(i):
        return next((b for b in read[i:] if b), None)

    def ok(i):
        return not in_sentence(prev(i), next_(i), text)  # the place just before bs[i]

    for i, b in enumerate(bs):
        if b['pages'][0] == page and not (i and page in bs[i - 1]['pages']) and ok(i):
            out.append(('before', b))
        if b['pages'][-1] == page and ok(i + 1):
            out.append(('after', b))
    if not out and not any(page in b['pages'] for b in bs):
        i = next(
            (i for i, b in enumerate(bs) if b['pages'][0] > page and (not i or bs[i - 1]['pages'][-1] < page)), None
        )
        if i is None and bs and bs[-1]['pages'][-1] < page:
            i = len(bs)
        if i is not None and ok(i):
            out.append(('after', bs[i - 1]) if i else ('before', bs[0]))
    return out


def nearest(spots_, box, boxes):
    """The number of the place where the text is printed, or None. box: the text's (x0, top, x1, bottom); boxes: those of the places' blocks on the same
    page (None: not on it). After the lowest block above it, in the same column when there is one, else before the first one below it."""
    if len(spots_) == 1:
        return 0
    if box is None:
        return None
    up = [
        (min(b[2], box[2]) > max(b[0], box[0]), b[3], i)
        for i, ((side, _), b) in enumerate(zip(spots_, boxes))
        if side == 'after' and b and b[3] <= box[1] + SAME
    ]
    if up:
        return max(up)[2]
    down = [
        (b[1], -i)
        for i, ((side, _), b) in enumerate(zip(spots_, boxes))
        if side == 'before' and b and b[1] >= box[3] - SAME
    ]
    return -min(down)[1] if down else None


# ---- the review page: the offers of a trial run (apply.py --trial=moves), and a person's choice
def _l(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def rows(log):
    """The texts read too late, as the trial run found them: [{id, page, label, after_page, text, ends, tags, box, places: [{id, side, page, kind, words, next_to}], suggested}].
    suggested: the id of the place where the text is printed, or None. They are the same whatever a person has chosen for them already."""
    return _l((log or {}).get(LOG))


def sha(row):
    """What a person saw: the text, where it is read now, and the places to choose from. A place's id is only its number in that list."""
    return hashlib.sha256(
        json.dumps(
            [row.get(k) for k in ('id', 'page', 'after_page', 'text', 'ends', 'tags', 'places')],
            sort_keys=True,
            ensure_ascii=False,
        ).encode()
    ).hexdigest()[:16]


def addable(rows_):
    """The offers in the shape of review/core.py addable(), in page order."""
    return [
        {
            'id': f'add:{KIND}:{r["id"]}',
            'kind': KIND,
            'key': KIND,
            'target': r['id'],
            'label': f'Text read late, printed on PDF {r["page"]}',
            'page': r['page'],
            'page_label': r.get('label'),
            'before': None,
            'default': None,
            'edit': KIND,
            'options': [],
            'context': {},
            'images': [],
            'sha': sha(r),
            'offer': r,
        }
        for r in sorted(_l(rows_), key=lambda r: (r['page'], r['id']))
    ]


def choose(wo, t, v, reviewer='', tag=None, by=''):
    """A choice made on the review page (addable()'s t; v: {sha, place}) into the work order. None, or why it can't be."""
    v = v if isinstance(v, dict) else {}
    if v.get('sha') != t['sha']:
        return AGAIN
    who = str(by or reviewer or '').strip()
    if not who:
        return NOBODY
    why = add(wo, t['offer'], v.get('place'), who, datetime.date.today().isoformat())
    if why:
        return UNKNOWN
    if tag:
        wo[KEY][-1].update(tag)
    return None


def chosen(wo, row):
    """The person's choice for this text: its entry in the work order, or None."""
    return next((m for m in _l((wo or {}).get(KEY)) if m.get('id') == row['id']), None)


def add(wo, row, place, by, on=None, session=None):
    """Writes a person's choice into the work order: this text is read at this place (a place's id). None, or why it can't be."""
    at = next((p for p in row.get('places') or [] if p['id'] == place), None)
    if at is None:
        return 'Choose one of the places listed.'
    if not (by or '').strip():
        return 'Enter your name first.'
    remove(wo, row)
    wo.setdefault(KEY, []).append(
        {
            'id': row['id'],
            'page': row['page'],
            'text': row['text'],
            'tags': row['tags'],
            'to': {k: at[k] for k in ('side', 'next_to')},
            'by': by.strip(),
            **({'on': on} if on else {}),
            **({'session': session} if session else {}),
        }
    )
    return None


def remove(wo, row):
    """The text stays where it is read now."""
    kept = [m for m in _l(wo.get(KEY)) if m.get('id') != row['id']]
    if kept:
        wo[KEY] = kept
    else:
        wo.pop(KEY, None)


def short(it):
    """An entry without the words of the book, for the list of what the reviewer changed."""
    return (
        {
            'page': it.get('page'),
            'tags': len(_l(it.get('tags'))),
            'side': it['to'].get('side') if isinstance(it.get('to'), dict) else None,
        }
        if isinstance(it, dict)
        else it
    )


def asked(wo):
    """(the well-formed entries of the work order, the others)."""

    def ok(r):
        return (
            isinstance(r, dict)
            and isinstance(r.get('page'), int)
            and isinstance(r.get('n'), int)
            and isinstance(r.get('sum'), str)
            and isinstance(r.get('type'), str)
            and (r.get('obj') is None or isinstance(r['obj'], str))
        )

    def good(m):
        t = m.get('to')
        return (
            bool(_l(m.get('tags')))
            and all(map(ok, m['tags']))
            and isinstance(t, dict)
            and t.get('side') in ('after', 'before')
            and ok(t.get('next_to'))
            and bool(m.get('by'))
        )

    raw = (wo or {}).get(KEY)
    raw = raw if isinstance(raw, list) else [raw] if raw else []
    return [m for m in raw if isinstance(m, dict) and good(m)], [
        m for m in raw if not (isinstance(m, dict) and good(m))
    ]


def check_orders(wo, offers, drop):
    """drop(where, item, why) for each entry that isn't a person's choice among the offers (rows()) of this book."""
    if KEY not in wo:
        return
    good, bad = asked(wo)
    by, kept, seen = {r['id']: r for r in _l(offers)}, [], set()
    for m in bad:
        drop(KEY, m, 'not a choice from the review page')
    for m in good:
        r = by.get(m.get('id'))
        why = (
            'not one of the texts shown'
            if r is None or r['tags'] != m['tags']
            else 'not one of the places shown'
            if not any(p['side'] == m['to']['side'] and p['next_to'] == m['to']['next_to'] for p in r['places'])
            else TWICE
            if m['id'] in seen
            else ''
        )
        if why:
            drop(KEY, {k: m.get(k) for k in ('page', 'text', 'by')}, why)
            continue
        seen.add(m['id'])
        kept.append(m)
    if kept:
        wo[KEY] = kept
    else:
        del wo[KEY]


# ---- verify.py: the finished PDF reads the text where the move put it
def in_place(seq, moves):
    """[{page, text, why}]: the moves whose text is not read where apply.py put it. seq: [(page, x0, top)] of the first character of each run of text, in
    reading order, whatever its tag. moves: the log's rows, whose check is {mine: boxes, beside: box or None, side}; a box is
    [page, x0, top, x1, bottom], the area of one run. A later step may cut a run in two: each part still begins inside the area of the run it was."""

    def inside(r, b):
        return r[0] == b[0] and b[1] - 1 <= r[1] <= b[3] + 1 and b[2] - 1 <= r[2] <= b[4] + 1

    out, moved = [], [b for m in moves for b in (m.get('check') or {}).get('mine') or []]
    for m in moves:
        c = m.get('check')
        if not c or not c.get('mine'):
            continue
        at = [i for i, r in enumerate(seq) if any(inside(r, b) for b in c['mine'])]
        why = None
        if not at:
            why = 'its text was not found'
        elif any(not any(inside(r, b) for b in moved) for r in seq[at[0] : at[-1] + 1]):
            why = 'other text is read between its lines'
        else:
            step = -1 if c['side'] == 'after' else 1
            i = (at[0] if step < 0 else at[-1]) + step
            while (
                0 <= i < len(seq)
                and any(inside(seq[i], b) for b in moved)
                and not (c.get('beside') and inside(seq[i], c['beside']))
            ):
                i += step
            if (0 <= i < len(seq)) != bool(c.get('beside')) or c.get('beside') and not inside(seq[i], c['beside']):
                why = 'it is no longer read next to the text that the person chose'
        if why:
            out.append({'page': m['page'], 'text': m['text'], 'why': why})
    return out


def between_words(rows):
    """What is read between a moved text and the text it was put beside (apply.py's log: [{kind, pages}]), in words: "a table on PDF 4-5 and another moved text"."""
    by = {}
    for r in rows:
        by.setdefault(r['kind'], []).append(r['pages'])
    out = []
    for kind, ps in by.items():
        n = len(ps)
        out.append(
            ('another moved text' if n == 1 else f'{n} other moved texts')
            if kind == 'moved text'
            else f'a {kind}'
            if n == 1
            else f'{n} {kind}s'
        )
        if kind != 'moved text':
            out[-1] += f' on PDF {ocrpages.span(p for q in ps for p in q)}'
    return ', '.join(out[:-1]) + ' and ' + out[-1] if len(out) > 1 else ''.join(out)
