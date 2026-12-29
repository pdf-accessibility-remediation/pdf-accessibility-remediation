"""lib/edgelines.py: the page numbers and running heads still in the tags, as whole printed lines, for the digest (#227, 169d Gaps 1
and 2, 171r conditions 1-11). It only tells the AI what stands at the top and bottom of the pages: nothing is hidden because of it.

    page_lines(chars, page, vis, chain_of)  the lines of one page a hiding rule can reach (lib/bands.py)
    page_numbers(lines)                     the digest's page_number_lines, or {}
    heads(lines, headings, hidden)          a scanned book's repeated_lines: whole lines, not the single words OCR draws
    book_heads(lines, headings, hidden)     those, and its probable_running_heads: a list of its own, since a person must look at each page

A hiding rule hides every line its pattern takes on its pages. So the pages given here for a pattern are only those where such a rule
hides page numbers or running heads and nothing else: they are split around a chapter number, a note number, a section's own title and
any line that can't be told from one. Those are named beside them.
"""

import collections, re, statistics
from collections.abc import Sequence
from typing import Any
from lib import bandlines, bands, gaptext, pagenums, runheads, scantables

MIN, BARE = (
    3,
    5,
)  # pages a sequence or a running head needs; a head with no page number beside it (a caption comes back too)
DRIFT = 6  # pt: a page number's place on a skewed scan (E216: up to 5.8 from the usual height)
LEFT = 18  # pt: a number this close to where the text's lines start may be a note's
LISTED = {
    'L',
    'LI',
    'Lbl',
    'LBody',
}  # an auto-tagger puts some page numbers in a list: they join a sequence, never make one
UNDER = 4  # other lines a page needs, or its head may be a part's title (runheads.mark's measure)
LETTERS, SPELLINGS = 4, 5  # letters a head needs; spellings of one head the digest lists at most
NUMBERS_FORMAT = (
    'lines that hold only a number, at the top or bottom of the page, and are still in the tags. sequences: page numbers that rise with the '
    'pages. pages lists PDF page ranges, not printed numbers. Each range is already split around the chapter, note and other numbers in the same '
    'place, so write one text rule per range, with its position as band and its pattern as regex, and never join two ranges. '
    'chapter_numbers: likely chapter or section numbers, [PDF page, text, position], not to be hidden. unclear: numbers that could not be '
    'told, some of them page numbers. Add no rule for one unless the digest shows what it is. The report lists every page number still '
    'read by itself, so do not defer them'
)
HEADS_FORMAT = (
    'scanned book: whole printed lines that come back at the top or bottom of nearby pages. The regex of a text rule is matched against the '
    'whole printed line here, not only against one run, and spaces do not matter. So no separate rule is needed for each word or for the page '
    'number: the regex takes the words in line and in every one of its spellings (OCR misreads some), with an optional page number at either end '
    'and the sign between them if there is one, as in example. Where example shows other changing numbers ("Notes to Pages 12-15"), let the regex '
    'take any numbers there. pages lists PDF page ranges, not printed numbers. Write one rule per range, and use these ranges, not the pages of '
    "running_heads. title_on: PDF pages where the same words are the section's own title. unclear: PDF pages where they may be. Both are left out "
    'of pages: never hide the line there with a rule from this list. orphan: how many of these lines no tag owns; hiding those takes a rule with "orphans": true'
)
PROBABLE_FORMAT = (
    'scanned book: whole printed lines that are probably running heads but not certainly, on pages repeated_lines does not give. Their words come '
    "back on too few pages, or one sign speaks against them. Each carries its page number, stands where the book's other running heads stand, in "
    "type no larger than theirs, with text below it (or above it, at the bottom). A section's own title can look the same. For each one, write a text "
    'rule as repeated_lines_format says, with these pages, "confidence": 0.7 and "why": "probable running head", so that a person looks at the page '
    'before it is hidden. This holds for a page repeated_lines calls unclear too. Write no rule where headings or page_map show that the line is the '
    "section's own title. The report lists every line still read by itself, so do not defer them"
)
_value = runheads.value


def page_lines(chars, page, vis, chain_of):
    """chain_of(stream, MCID): the standard types from the tag that owns a run up to the root, or None when no tag owns it."""
    vt, vb = vis[1], vis[3]
    edges = bands.edge_tops(chars, vt, vb)
    rows, spaces = [], []
    for c in sorted(chars, key=lambda c: (c['top'], c['x0'])):
        if c.get('tag') == 'Artifact':
            continue
        if not c['text'].strip():
            spaces.append(c)
        elif rows and min(rows[-1][1], c['bottom']) - max(rows[-1][0], c['top']) > 0.05:
            r = rows[-1]
            r[0], r[1] = min(r[0], c['top']), max(r[1], c['bottom'])
            r[2].append(c)
        else:
            rows.append([c['top'], c['bottom'], [c]])
    starts = [min(c['x0'] for c in r[2]) for r in rows]
    out = []
    for i, (top, bottom, cs) in enumerate(rows):
        where = next((b for b in ('top', 'bottom') if bands.reach(b, top, vt, vb, edges)), None)
        if not where or any(c.get('mcid') is None for c in cs):
            continue
        chains = [chain_of(s, m) for s, m in {(c.get('mcs'), c['mcid']) for c in cs}]
        a, b = starts[i], max(c['x1'] for c in cs)
        cs = cs + [c for c in spaces if a < c['x0'] < b and min(bottom, c['bottom']) - max(top, c['top']) > 0.05]
        text = gaptext.gap_text(sorted(cs, key=lambda c: c['x0']))
        others = starts[:i] + starts[i + 1 :]
        out.append(
            {
                **bandlines.line(cs, text, page, top - vt if where == 'top' else vb - top),
                'where': where,
                'top': top,
                'bottom': bottom,
                'row': i,
                'rows': len(rows),
                'number': pagenums.number(text),
                'in': {t for ts in chains if ts for t in ts} & pagenums.STRUCTURE,
                'orphan': any(t is None for t in chains),
                'indent': a - statistics.median(others) if len(others) > 2 else None,
            }
        )
    return out


def hidden(chars: list[dict[str, Any]], page: int, vis: Sequence[float]) -> list[dict[str, Any]]:
    """The same for the text that the file already hides. Each line is marked `hidden`, for lib/topheads.py: audit.py and apply.py judge alike."""
    artifacts = [dict(c, tag=None, mcid=c.get('mcid') or 0) for c in chars if c.get('tag') == 'Artifact']
    return [{**line, 'hidden': True} for line in page_lines(artifacts, page, vis, lambda sk, m: ())]


def ranges(pages, stops, near=None):
    """[[first, last]]: the pages in as few ranges as hold none of the stops (and, with near, no gap wider than that)."""
    out, stops = [], sorted(stops)
    for p in sorted(set(pages) - set(stops)):
        if out and (near is None or p - out[-1][1] <= near) and not any(out[-1][1] < s < p for s in stops):
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


# ---- page numbers
def _pattern(kind, xs):
    return (
        r'\d{1,4}'
        if any(_value(x['number'])[1] > 999 for x in xs)
        else r'\d{1,3}'
        if kind == 'arabic'
        else '[ivxlcIVXLC]+'
    )


def _notes(xs):
    """Numbers at the foot that start where the text's lines start, on left and right pages alike: as likely note numbers as page numbers."""
    sides = [[x['indent'] for x in xs if x['page'] % 2 == odd and x['indent'] is not None] for odd in (0, 1)]
    return xs[0]['where'] == 'bottom' and all(sides) and all(abs(statistics.median(s)) <= LEFT for s in sides)


def page_numbers(lines):
    lines = [x for x in lines if not x['orphan']]
    numbers = [x for x in lines if x['number']]
    groups = collections.defaultdict(list)
    for x in numbers:
        kind, v = _value(x['number'])
        groups[(x['where'], kind, v - x['page'])].append(x)
    sequences, used = [], set()
    for (where, kind, _off), xs in groups.items():
        own = [x for x in xs if not x['in']]
        if not own:
            continue
        at = statistics.median(x['at'] for x in own)
        own = [x for x in own if abs(x['at'] - at) <= DRIFT]
        if len({x['page'] for x in own}) < MIN or _notes(own):
            continue
        xs = [x for x in xs if x['in'] <= LISTED and abs(x['at'] - at) <= DRIFT]
        mine = {id(x) for x in xs}
        pattern = _pattern(kind, xs)
        rx = re.compile(pattern)
        stops = {
            x['page']
            for x in lines
            if x['where'] == where and id(x) not in mine and rx.fullmatch(re.sub(r'\s+', '', x['text']))
        }
        found = ranges([x['page'] for x in xs], stops)
        kept = [x for x in xs if x['page'] not in stops]
        if not found:
            continue
        used |= {id(x) for x in kept}
        sequences.append(
            {
                'position': where,
                'numerals': kind,
                'count': len(kept),
                'pages': found,
                'example': kept[0]['text'],
                'pattern': pattern,
            }
        )
    rest = [x for x in numbers if id(x) not in used and x['in'] <= LISTED]
    chapters = []
    for where in ('top', 'bottom'):
        left = [{'page': x['page'], 'text': x['number'], 'line': x} for x in rest if x['where'] == where]
        found = pagenums.chapters(left)
        while found:
            chapters += [x['line'] for x in found]
            done = {id(x) for x in found}
            left = [x for x in left if id(x) not in done]
            found = pagenums.chapters(left)
    named = {id(x) for x in chapters}
    row = lambda x: [x['page'], x['number'], x['where']]
    unclear = [row(x) for x in rest if id(x) not in named]
    return {
        **({'sequences': sorted(sequences, key=lambda s: s['pages'][0])} if sequences else {}),
        **({'chapter_numbers': sorted(map(row, chapters))} if chapters else {}),
        **({'unclear': unclear} if unclear else {}),
    }


# ---- running heads on a scan
def _candidates(lines):
    """The first (last) line of each page, after any page number on a line of its own."""
    rows = collections.defaultdict(dict)
    for x in lines:
        rows[(x['page'], x['where'])][x['row'] if x['where'] == 'top' else x['rows'] - 1 - x['row']] = x
    for found in rows.values():
        i = 0
        while i in found and found[i]['number']:
            i += 1
        if i in found:
            yield found[i]


def _digits(t):
    return any(c.isdigit() for c in t)


def _slip(t, f):
    """t is the figures f with one digit misread as something else ("194S-1963")."""
    odd = [a for a, b in zip(t, f) if a != b]
    return len(t) == len(f) > 3 and len(odd) == 1 and not odd[0].isdigit()


def _words(x, own, fixed=frozenset()):
    """(the line's words without its page number, whether it had one): one that fits the pages around it, also when OCR put a space in it
    ("2 45"), or any other figures at an end, which OCR may have misread ("io2"). fixed: figures that are part of the head ("World War 2");
    OCR may have joined the page number to them ("1873-71")."""
    w, had = x['text'].split(), False
    for side in (1, -1):
        w = w[::side]
        while w and not re.search(r'\w', w[0]):
            w = w[1:]
        k = next(
            (
                k
                for k in (3, 2, 1)
                if len(w) > k and (v := _value(''.join(w[:k][::side]))) and (v[0], v[1] - x['page']) in own
            ),
            0,
        )
        w = w[k:]
        had |= k > 0
        while len(w) > 1 and (not re.search(r'\w', w[0]) or _digits(w[0])):
            f = next((f for f in fixed if w[0] == f or _slip(w[0], f)), None)
            if f:
                break
            f = next(
                (
                    f
                    for f in fixed
                    if len(f) > 3
                    and (w[0].startswith(f) if side < 0 else w[0].endswith(f))
                    and _digits(w[0].replace(f, '', 1))
                ),
                None,
            )
            had |= _digits(w[0])
            w = ([f] if f else []) + w[1:]
        w = w[::side]
    return w, had


def _letters(words):
    return ''.join(c for c in ' '.join(words).casefold() if c.isalpha())


def _figures(words, fixed=frozenset()):
    return tuple(next((f for f in fixed if _slip(t, f)), t) for t in words if _digits(t))


def _split(words, i, page, own):
    """A piece of a number OCR put a space in, so no part of the head: two single digits side by side ("Notes to Pages 1 0 - 15"), unless one
    is the page number, or two figures that make a fitting page number ("2 45"). The 2 of "World War 2 14" is neither."""
    fits = lambda t: (v := _value(t)) and (v[0], v[1] - page) in own
    for a in (i - 1, i):
        two = words[a : a + 2] if a >= 0 else []
        if len(two) == 2 and (
            fits(''.join(two)) or all(len(t) == 1 and t.isdigit() for t in two) and not any(map(fits, two))
        ):
            return True
    return False


def _fits(x, own):
    return any(n['end'] and n['off'] in own for n in x['numbers'])


def heads(lines, headings=(), hidden=()):
    return book_heads(lines, headings, hidden)[0]


def book_heads(lines, headings=(), hidden=()):
    """(the repeated_lines, the probable_running_heads). headings: [(page, text, the running_head mark lib/runheads.py gave it or None)].
    A page whose own heading is the line, and isn't marked 'likely', is unclear, unless the mark is 'unclear' and the line is no first one: it carries its page number, the same words
    stand within the 16 pages before it, and text follows. hidden: page_lines() of what intake already hid. Those with a fitting page
    number, at the same edge, only count as earlier uses: they are never listed."""
    cands = [x for x in _candidates(lines) if len(x['letters']) >= LETTERS]
    offs = collections.defaultdict(set)
    for x in lines:
        for n in x['numbers']:
            if n['end']:
                offs[n['off']].add(x['page'])
    own = {o for o, ps in offs.items() if len(ps) >= MIN}
    seen = collections.defaultdict(set)  # a figure at an end that comes back with the same words is part of the head
    for x in cands:
        k = _letters(_words(x, own)[0])
        ts = x['text'].split()
        for i, t in enumerate(ts):
            v = _value(t)
            if _digits(t) and not (v and (v[0], v[1] - x['page']) in own) and not _split(ts, i, x['page'], own):
                seen[(k, t)].add(x['page'])
    known = collections.defaultdict(set)
    for (k, t), ps in seen.items():
        if len(ps) >= MIN:
            known[k].add(t)

    def read(x):
        k = _letters(_words(x, own)[0])
        fixed = known.get(k) or next((ts for a, ts in known.items() if bandlines.same_letters(a, k)), frozenset())
        w, had = _words(x, own, fixed)
        return w, had, _figures(w, fixed)

    told = {id(x): read(x) for x in lines}
    words = lambda x: told[id(x)][0]
    groups = collections.defaultdict(list)
    for x in cands:
        groups[(x['where'], told[id(x)][2], _letters(words(x)))].append(x)
    joined = []  # OCR's spellings of one head, before the pages are counted: a rare one stands far from its like
    for key, xs in sorted(groups.items(), key=lambda g: -len(g[1])):
        if len(key[2]) < LETTERS:
            continue
        home = next(
            (g for g in joined if g['key'][:2] == key[:2] and bandlines.same_letters(g['key'][2], key[2])), None
        )
        if home:
            home['lines'] += xs
            home['letters'].add(key[2])
        else:
            joined.append({'key': key, 'lines': list(xs), 'letters': {key[2]}})
    said = collections.defaultdict(list)
    for p, text, mark in headings:
        said[p].append((_letters(text.split()), mark))
    gone = [h for h in hidden if _fits(h, own)]
    uses = [*cands, *gone, *({**bandlines.line([], t, p, 0), 'where': None} for p, t, _mark in headings)]

    def follows(x):
        """A running head after all, although runheads can't tell: not the first use of its words, which may be the section's title. "Lesson 2"
        is no use of "Lesson 3"."""
        return over_text(x) and any(
            0 < x['page'] - y['page'] <= runheads.NEAR
            and y['where'] in (None, x['where'])
            and bandlines.alike(x, y, own)
            for y in uses
        )

    def over_text(x):
        """It carries its page number, the page's text is on it too, and it doesn't say "(continued)"."""
        return (
            _fits(x, own)
            and (x['rows'] - 1 - x['row'] if x['where'] == 'top' else x['row']) >= UNDER
            and not scantables.CONT.search(x['text'])
        )

    gone = [(h['page'], h['where'], *read(h)[::2]) for h in gone]
    out, sure, titles = [], [], set()
    for g in joined:
        where, figures, _k = g['key']
        xs = g['lines']
        pages = {x['page'] for x in xs}
        bare = {id(x): not told[id(x)][1] for x in xs}
        numbered = 2 * sum(not b for b in bare.values()) >= len(xs)
        least = MIN if numbered else BARE
        used = pages | {
            p
            for p, at, w, f in gone
            if numbered
            and (at, f) == (where, figures)
            and any(bandlines.same_letters(k, _letters(w)) for k in g['letters'])
        }
        near = [
            (a, b) for a, b in ranges(used, (), runheads.NEAR) if sum(a <= p <= b for p in used) >= least
        ]  # with those hidden at intake
        if not near:
            continue
        keep = {
            x['page'] for x in xs if not bare[id(x)] or any(a <= x['page'] <= b for a, b in near)
        }  # far from the others: only with a page number
        xs = [x for x in xs if x['page'] in keep]
        u = {**bandlines.usual(xs), 'numbered': numbered}
        title, unclear = set(), set()
        # "Notes to Pages 12-15  408": no two of these are the same line, so runheads can't mark them, and no mark says nothing about them
        changing = 2 * sum(sum(map(_digits, x['text'].split())) - sum(map(_digits, words(x))) > 1 for x in xs) >= len(
            xs
        )
        for x in xs:
            signs = [s for s in bandlines.signs(x, u, keep) if s != 'no number' or bare[id(x)]]
            if u['numbered'] and bare[id(x)] and 'no number' not in signs:
                signs.append('no number')
            if bandlines.clear(signs):
                title.add(x['page'])
            elif signs or bare[id(x)] and abs(x['at'] - u['at']) > bandlines.HEIGHT:
                unclear.add(x['page'])
            elif any(
                mark != 'likely'
                and (mark or not changing)
                and k in (x['letters'], _letters(words(x)))
                and not (mark == 'unclear' and follows(x))
                for k, mark in said.get(x['page'], ())
            ):
                unclear.add(x['page'])
        mine = {
            id(x) for x in xs
        }  # the same words on another line in the rule's reach: hidden with it, so not on these pages
        for x in lines:
            if id(x) in mine or x['where'] != where or x['page'] in title or not min(keep) <= x['page'] <= max(keep):
                continue
            if told[id(x)][2] == figures and any(bandlines.same_letters(k, _letters(words(x))) for k in g['letters']):
                unclear.add(x['page'])
        stops = title | unclear
        good = [x for x in xs if x['page'] not in stops]
        titles |= {(p, where) for p in title}
        if len(good) < 2:
            continue
        sure += good
        spelled = collections.Counter(' '.join(words(x)) for x in good)
        line = spelled.most_common(1)[0][0]
        orphans = sum(x['orphan'] for x in good)
        plain = lambda t: re.sub(r'\s+', '', t)
        shown = {plain(line)}
        others = []
        for t, _n in spelled.most_common():
            if plain(t) not in shown:
                shown.add(plain(t))
                others.append(t[:100])
        out.append(
            {
                'line': line[:100],
                'position': where,
                'count': len(good),
                'pages': ranges([x['page'] for x in good], stops, runheads.NEAR),
                'example': good[len(good) // 2]['text'][:100],
                **({'spellings': others[:SPELLINGS]} if others else {}),
                **({'spellings_count': len(others)} if len(others) > SPELLINGS else {}),
                **({'title_on': sorted(title)} if title else {}),
                **({'unclear': sorted(unclear)} if unclear else {}),
                **({'orphan': orphans} if orphans else {}),
            }
        )
    # what stands on too few pages to be sure of, or where one sign speaks against it, and looks like the book's other heads in every way (212b M1d)
    told_, probable = {id(x) for x in sure}, []
    for where in ('top', 'bottom'):
        like = [x for x in sure if x['where'] == where]
        if len({x['page'] for x in like}) < MIN:
            continue  # no usual place to compare with
        at, size = statistics.median(x['at'] for x in like), statistics.median(x['size'] for x in like)
        rows = []
        for x in cands:
            if id(x) in told_ or x['where'] != where or (x['page'], where) in titles or not over_text(x):
                continue
            if abs(x['at'] - at) > bandlines.HEIGHT or x['size'] > bandlines.LARGER * size:
                continue
            w, _had, f = told[id(x)]
            k = _letters(w)
            row = next((r for r in rows if r['figures'] == f and bandlines.same_letters(r['letters'], k)), None)
            if row:
                row['lines'].append(x)
            else:
                rows.append({'figures': f, 'letters': k, 'lines': [x]})
        for r in rows:
            xs = r['lines']
            mine = {x['page'] for x in xs}
            orphans = sum(x['orphan'] for x in xs)
            stops = {
                x['page']
                for x in lines
                if x['where'] == where and bandlines.same_letters(r['letters'], _letters(words(x)))
            } - mine
            spelled = list(dict.fromkeys(' '.join(words(x))[:100] for x in xs))
            probable.append(
                {
                    'line': spelled[0],
                    'position': where,
                    'count': len(xs),
                    'pages': ranges(mine, stops, runheads.NEAR),
                    'example': xs[0]['text'][:100],
                    **({'spellings': spelled[1 : SPELLINGS + 1]} if spelled[1:] else {}),
                    **({'orphan': orphans} if orphans else {}),
                }
            )
    return sorted(out, key=lambda r: (-r['count'], r['pages'][0])), sorted(probable, key=lambda r: r['pages'][0])
