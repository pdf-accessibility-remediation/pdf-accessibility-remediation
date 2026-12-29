"""digestfit.py: what one AI request holds of a book whose digest is very long (#227).

The audit puts every likely heading line, every heading, every list that needs a decision, every page with text outside the tag tree and
every bookmark into the digest: no number stops them. What stops them is the request itself, which only decide.py knows: what it may cost, and
how much the model can read and write. A book past that is not stopped. As much as fits is sent, and the rest comes back as what is left over.

    fit(digest, ok)                (the digest to send, what is left over {kind: rows}, n): the fewest rows go so that ok(digest) holds; as many
                                   as can go when nothing helps. This is the one place that decides it
    split(digest, n)               (the digest without n rows and with notes about them, those rows). Bookmarks only inform, so they are left
                                   out and noted, but not among those rows. In this order: the deepest bookmarks, pages
                                   with text outside the tag tree, lists inside other lists, lines that look like headings, lists, headings,
                                   never below FLOORS
    rows_over(digest)              rows to decide about beyond FLOORS: the answer needs room for each (lib/costs.py)
    most(digest)                   how many rows can go
    load(folder, restore)          the digest of an audit folder; restore: the whole one again when an earlier attempt sent a part of it
    save(folder, digest)           writes a digest that was cut, and keeps the whole one beside it
    carried(run)                   what a saved answer takes with it into a later reuse
    left_out_words(left_out)       the note that goes with left_out; separately: when additional requests ask about the rest (lib/morepasses.py),
                                   in the text the AI gets, never in the saved digest
"""

import json, os
from lib import digestcover, headfilter

FLOORS = {
    'bookmarks': 120,
    'unowned_content': 300,
    'heading_candidates': 200,
    'lists': 200,
    'headings': 400,
}  # a book within these fitted into one request before
WORDS_FLOOR = 700  # the same for OCR word forms, whose sheets decide.py chooses
DECIDED = ('heading_candidates', 'lists', 'headings')  # each row may bring an answer
NAMES = {
    'unowned_content': 'pages with text outside the tags',
    'heading_candidates': 'lines that look like headings',
    'lists': 'lists',
    'headings': 'headings',
}
LOCAL = (
    'headings_not_shown',
    'lists_not_shown',
    'lists_inside_not_shown',
    'unowned_not_shown',
    'tables_not_shown',
    'cut_to_fit',
)  # for the report and the review page: never sent
WHOLE = 'digest_whole.json'
UNLIKELY = '. Of the heading candidates, lines that look like captions, running heads, page numbers and the like were left out first; unlikely counts them by kind'
INSIDE = (
    '. inside: the list this one stands in, a level of it. Flattening the outer list flattens this one with it, so decide the outer one first, and list '
    'an inner one under flatten only when the outer one is a real list and the inner one is not'
)


NO_ROOM = '. The others, the deepest levels first, had no room in this request'
AT_EDGE = (
    'at_page_edge: that many of the heading candidates left out stand at the top or bottom of their page and are running heads or page numbers. The report names '
    'them for a person by itself, so do not defer them'
)


def left_out_words(left_out, separately=False):
    lines = left_out.get('heading_candidates') or {}
    edge = lines.get('at_page_edge')
    if edge and len(left_out) == 1 and edge == lines['total'] - lines['shown']:
        return AT_EDGE  # nothing was left out for want of room
    each = 'one' if 'tables' not in left_out else 'table' if len(left_out) == 1 else 'table and each other item'
    return (
        'this book has more of the kinds in left_out than one request holds. For each: how many there are, how many are shown and the PDF pages whose items are '
        'not shown. '
        + (
            f'Decide each {each} shown here. The others are decided separately, so do not defer them'
            if separately
            else 'Decide only about what is shown; the report names these pages for a person by itself, so do not defer them'
        )
        + (UNLIKELY if lines.get('unlikely') else '')
        + ('. ' + AT_EDGE if edge else '')
    )


def _parts(d):
    lists = d.get('lists') or []
    return {
        'bookmarks': d.get('bookmarks') or [],
        'unowned_content': d.get('unowned_content') or [],
        'inside': [l for l in lists if l.get('inside')],
        'heading_candidates': d.get('heading_candidates') or [],
        'lists': [l for l in lists if not l.get('inside')],
        'headings': d.get('headings') or [],
    }


def rows_over(d):
    return sum(max(0, len(d.get(k) or []) - FLOORS[k]) for k in DECIDED)


def most(d):
    return sum(max(0, len(v) - FLOORS.get(k, 0)) for k, v in _parts(d).items())


def _lines(xs, cap):
    """The lines that look like headings when there is room for cap of them. Those in the body text's size (lib/plainheads.py) stay: the largest are chosen, and they never are."""
    plain = [x for x in xs if x.get('plain')]
    if not plain or len(xs) <= cap:
        return headfilter.choose(xs, {}, cap)
    keep = headfilter.choose(plain, {}, cap)
    keep = (
        keep + headfilter.choose([x for x in xs if not x.get('plain')], {}, cap - len(keep))
        if len(keep) < cap
        else keep
    )
    kept = {id(x) for x in keep}
    return [x for x in xs if id(x) in kept]


def split(d, n):
    if n <= 0:
        return d, {}
    have, room, cut = _parts(d), {}, n
    for k, v in have.items():
        go = min(n, max(0, len(v) - FLOORS.get(k, 0)))
        n -= go
        room[k] = len(v) - go
    shown = {k: digestcover.cover(have[k], room[k]) for k in ('unowned_content', 'lists', 'headings')}
    shown['bookmarks'] = (
        digestcover.bookmarks(have['bookmarks'], room['bookmarks'])[0]
        if room['bookmarks'] < len(have['bookmarks'])
        else have['bookmarks']
    )
    shown['heading_candidates'] = _lines(have['heading_candidates'], room['heading_candidates'])
    shown['inside'] = digestcover.inside(
        have['inside'], {l['obj']: l['inside'] for l in have['inside']}, shown['lists'], room['inside']
    )
    gone = {}
    for k, v in shown.items():
        at = {id(x) for x in v}
        gone[k] = [x for x in have[k] if id(x) not in at]
    page = lambda x: x.get('page') or 0
    left, hid = dict(d.get('left_out') or {}), {k: list(v) for k, v in (d.get('not_shown_objects') or {}).items()}
    for k in ('heading_candidates', 'lists', 'headings', 'unowned_content'):
        if not gone[k]:
            continue
        items = sorted(have[k] + (d.get('not_shown_lines') or []), key=page) if k == 'heading_candidates' else have[k]
        left[k] = {
            **digestcover.note(items, shown[k]),
            **{w: u for w in ('unlikely', 'at_page_edge') if (u := (left.get(k) or {}).get(w))},
        }
    for k, name in (('heading_candidates',) * 2, ('lists',) * 2, ('inside', 'lists'), ('headings',) * 2):
        if gone[k]:
            hid[name] = hid.get(name, []) + [x['obj'] for x in gone[k]]
    at = {l['obj'] for k in ('lists', 'inside') for l in shown[k]}
    new = {
        'heading_candidates': shown['heading_candidates'],
        'headings': shown['headings'],
        'lists': [l for l in d.get('lists') or [] if l['obj'] in at],
        'not_shown_objects': hid,
        'not_shown_lines': sorted((d.get('not_shown_lines') or []) + gone['heading_candidates'], key=page),
    }
    if gone['unowned_content']:
        new['unowned_content'] = shown['unowned_content']
    if gone['bookmarks']:
        new.update(
            bookmarks=shown['bookmarks'],
            bookmarks_format=digestcover.bookmarks_format(len(shown['bookmarks']), len(have['bookmarks'])) + NO_ROOM,
        )
    if gone['inside'] and 'lists_format' in d:
        new['lists_format'] = (
            d['lists_format'].replace(INSIDE, INSIDE if shown['inside'] else '')
            + f'. {len(gone["inside"])} lists inside another list are not shown: flattening the outer list flattens them with it'
        )
    out = {}
    for k, v in d.items():  # the note stands where the audit writes it, before what it is about
        if k in ('left_out', 'left_out_format'):
            continue
        out[k] = new.pop(k, v)
        if k == 'body_font_size' and left:
            out['left_out_format'] = left_out_words(left)
            out['left_out'] = left
    if left and 'left_out' not in out:
        out['left_out_format'] = left_out_words(left)
        out['left_out'] = left
    out.update({k: v for k, v in new.items() if v})
    if gone['headings']:
        out['headings_not_shown'] = gone['headings']
    if gone['lists'] or gone['inside']:
        out['lists_not_shown'] = gone['lists'] + gone['inside']
    if gone['inside']:
        out['lists_inside_not_shown'] = len(gone['inside'])
    if gone['unowned_content']:
        out['unowned_not_shown'] = gone['unowned_content']
    out['cut_to_fit'] = cut  # split() again with this number gives the same digest (review/sessions.py)
    over = {k: gone[k] for k in ('unowned_content', 'heading_candidates', 'headings') if gone[k]}
    if gone['lists'] or gone['inside']:
        over['lists'] = gone['lists'] + gone['inside']
    return out, over


def fit(d, ok):
    if ok(d):
        return d, {}, 0
    lo, hi = 0, most(d)  # lo doesn't fit; hi is the most that can go, whether it helps or not
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(split(d, mid)[0]):
            hi = mid
        else:
            lo = mid
    return (*split(d, hi), hi)


def carried(run):
    """What a saved answer takes with it into a later reuse, like ocrwords.carried(): how many rows its request left out."""
    return {'rows_left_out': run['rows_left_out']} if run.get('rows_left_out') else {}


def _read(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def load(folder, restore):
    p, w = os.path.join(folder, 'digest.json'), os.path.join(folder, WHOLE)
    d = _read(p)
    if restore and os.path.exists(w):
        if d.get('cut_to_fit') and (whole := _read(w)).get('source') == d.get('source'):
            os.replace(w, p)
            return whole
        os.remove(w)  # an audit made since then wrote the digest anew
    return d


def save(folder, d):
    p, w = os.path.join(folder, 'digest.json'), os.path.join(folder, WHOLE)
    whole, cut = (
        w + '.part',
        p + '.part',
    )  # both written first, then the whole one named, then the cut one: a stop in between leaves a digest.json
    with open(p, 'rb') as f, open(whole, 'wb') as g:
        g.write(f.read())
    with open(cut, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(whole, w)
    os.replace(cut, p)
