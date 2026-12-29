"""lib/plainheads.py: headings printed in the body text's own size and weight, for the AI's list (#227).

The audit lists a line as a possible heading when it is larger or bolder than the text. Some books set their headings like the text. Two kinds
of such lines can still be told by what they are, so the AI gets them too:

    capitals   a line of headgroups.offers(): many lines in one look, all in capitals, numbered or in italics, each alone, over many pages
    label      "Lesson 12", "Chapter 3": a division's label with its number, alone in its paragraph or with the title on the next line.
               "Supplementary Lesson 4" belongs to a series of its own

    labels(lines)       the objects of the lines whose label belongs to a series: the same word comes back with rising numbers
    grouped(data)       the objects of the lines headgroups.offers() finds that aren't headings yet

lines: [{obj, page, text, printed (its printed lines), y (from the visible top), and, where true, listed (a heading, or in the AI's list already),
contents (on a contents page), inside (in a table, a list, a contents list or a picture), edge (where running heads stand)}, and next (the tag
and first words after it, or None)]. A heading and a listed line are never named here, but they are part of the series.
"""

import bisect, collections, re
from lib import headgroups, oddlines

EXTRA = re.compile(r'(supplementa(?:ry|l)\s+)?(.*)', re.I | re.S)
LONGEST, PRINTED = 90, 3  # characters and printed lines of a label with its title
SERIES = 3  # labels with rising numbers, on as many pages, that make a series; numbers 1 and 2 alone make one too
NEAR, LEVEL = 6, 12  # pages and pt: the same label again so near and at the same height is a running head
FORMAT = (
    '. plain: the line is printed in the size and weight of the body text. capitals: many lines in the same look stand alone on their lines, over many pages. '
    "label: a division's label with its number, one of a series that rises through the book. Decide it from its words, its page and its neighbors"
)


def apart(text):
    """(True, 'Lesson 4') of "Supplementary Lesson 4", (False, the text) of any other."""
    m = EXTRA.fullmatch(text.strip())
    return bool(m[1]), m[2]


def _label(x):
    """(('lesson', False), 12) of the label the line opens with, or None; True for a supplementary one. A heading may go on after it on the same line; other text may not."""
    extra, first = apart(x['printed'][0] if x.get('printed') else x['text'])
    found = oddlines.label_of(first)
    if not found and x.get('listed') and (m := oddlines.LABEL.match(apart(x['text'])[1])):
        found = oddlines.label_of(m[0])
    return ((found[0], extra), found[1]) if found else None


def _title_ends(x):
    """The label's paragraph holds a title or nothing after the label, and not the start of the text that goes on in the next paragraph. One
    word in small letters there is the end of the title, in a tag of its own."""
    kind, text = x['next'] or ('', '')
    return len(x['printed']) == 1 or not (kind == 'P' and text[:1].islower() and len(text.split()) > 1)


def _in_contents(x, label):
    """The label stands right before a list that opens with a later one of its series: the entry of a contents page whose other entries the auto-tagger made a list."""
    kind, text = x['next'] or ('', '')
    extra, text = apart(text)
    m = oddlines.LABEL.match(text)
    then = oddlines.label_of(m[0]) if m else None
    return kind == 'L' and bool(then) and (then[0], extra) == label[0] and then[1] > label[1]


def _through(values, up):
    """For each number, how many the longest rising row that ends (or, from the back, starts) with it has."""
    tails, out = [], []
    for v in values:
        i = bisect.bisect_left(tails, v if up else -v)
        tails[i : i + 1] = [v if up else -v]
        out.append(i + 1)
    return out


def labels(lines):
    series = collections.defaultdict(list)
    for x in lines:
        if not x.get('contents') and not x.get('inside') and (l := _label(x)) and not _in_contents(x, l):
            series[l[0]].append((l[1], x))
    out = set()
    for xs in series.values():
        xs.sort(key=lambda z: (z[1]['page'], z[1]['y']))
        many = collections.Counter(
            x['page'] for _v, x in xs
        )  # two of them on one page: a list of the parts, or a contents page
        heads = {
            x['obj']
            for v, x in xs
            if any(v == w and 0 < abs(x['page'] - y['page']) <= NEAR and abs(x['y'] - y['y']) <= LEVEL for w, y in xs)
        }
        xs = [(v, x) for v, x in xs if many[x['page']] == 1 and x['obj'] not in heads and not x.get('edge')]
        values = [v for v, _x in xs]
        before, after = _through(values, True), _through(values[::-1], False)[::-1]
        pair = sorted(values) == [1, 2] == values
        out |= {
            x['obj']
            for (_v, x), b, a in zip(xs, before, after)
            if (b + a - 1 >= SERIES or pair)
            and not x.get('listed')
            and len(x['text']) <= LONGEST
            and len(x['printed']) <= PRINTED
            and _title_ends(x)
        }
    return out


def grouped(data):
    return {x['obj'] for g in headgroups.offers(data) for x in g['lines'] if not x.get('level')}
