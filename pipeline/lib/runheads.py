"""runheads.py: which "headings" of a scanned book are its running heads, read from the whole printed line at the top of each page.

On a scan the auto-tagger often tags the running head of page after page as a heading. Each OCR word is a run of its own there, so the
audit's repeated_lines shows single words. This puts the words back into lines and compares the lines of nearby pages (checklist 7.1, 7.4).

    top_lines(pages)           {page: the first line with letters near the top of the page, its size and place}
    without_numbers(tops)      the same, each line with its own page number taken off (only a number the pages around it confirm)
    mark(headings, tops, runs) {obj: 'likely' | 'unclear'}; a heading that isn't in it has nothing that speaks against it
    heads(tops)                the running heads themselves, with their pages, for the digest

pages: {page: (words, height)}, words as lib/scantables.page_words gives them. It only marks: no heading is dropped, retyped or hidden
because of it. Kept without a mark: a label alone ("Chapter 7"), a line larger or lower than the running heads around it, a line larger than
the book's body text (a half title, a part title), a repeat on pages far apart (a "Notes" that closes each chapter). "unclear": the first
page that shows the line, words that name a section, a "(continued)" title, a page with almost nothing below the line, and a line with few
repeats and no page number beside it.

The same words can stand twice on a page: in its running head and in the text below. So a heading is marked only when the marked runs that print it
belong to the top line itself.
"""

import difflib, re, statistics
from collections.abc import Collection, Mapping
from typing import Any
from . import scantables

NEAR = 16  # pages each way that count as near: a chapter's running head comes back within them
TOP = 0.2  # a running head stands in the top fifth of the page
NUM = '(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|[ivxlc]+|[0-9]+|[a-h])'
NAMED = 'chapter|part|lesson|appendix|unit|book|section|volume|exercise|figure|fig|table|plate|map|act|scene|no|vol|chap|sec'
LABEL = re.compile(rf'^(?:{NAMED})(?: {NUM})?$')  # nothing but a label and its number: never marked
SECTION = re.compile(
    r'^(?:notes?(?: to .*)?|references|bibliography|works cited|index|appendix.*|appendices|glossary|contents|introduction|preface|foreword|'
    r'acknowledge?ments?|conclusions?|summary|abbreviations|epilogue|prologue|sources)$'
)
ROMAN = re.compile(r'^(?=[ivxlc])(x{0,3}|xl|l?x{0,3}|xc|c{1,3})(ix|iv|v?i{0,3})$')
_key = lambda t: re.sub(r'[\W_]+', ' ', t.casefold()).strip()
_joined = lambda k: k.replace(' ', '')
_numbers = lambda k: [t for t in k.split() if re.search(r'\d', t) or ROMAN.match(t)]


def value(token):
    """('arabic' | 'roman', number) of a printed page number, or None. Letters OCR puts for digits count only beside a digit."""
    t = re.sub(r'^\W+|\W+$', '', token)
    if re.search(r'\d', t):
        d = t.translate(str.maketrans('lIoOSB', '110058'))
        return ('arabic', int(d)) if d.isdigit() and len(d) < 5 else None
    t = t.casefold()
    if not t or not ROMAN.match(t):
        return None
    v = [dict(i=1, v=5, x=10, l=50, c=100)[c] for c in t]
    return 'roman', sum(-a if a < b else a for a, b in zip(v, v[1:] + [0]))


def top_lines(pages):
    out = {}
    for p, (words, h) in pages.items():
        if not words:
            continue
        lines, letter = scantables.lines_of(words)
        alone = None
        for q in lines[:3]:
            if q['m'] > TOP * h:
                break
            toks = [w[4] for w in q['w'] if re.search(r'\w', w[4])]
            text = ' '.join(toks)
            if sum(c.isalpha() for c in text) < 3:  # a page number on a line of its own
                if len(toks) == 1 and value(toks[0]):
                    alone = toks[0]
                continue
            hs = [w[3] - w[1] for w in q['w'] if re.search(r'\w', w[4])]
            out[p] = {
                'tokens': toks,
                'size': statistics.median(hs),
                'y': q['m'] / h,
                'alone': alone,
                'letter': letter,
                'below': sum(1 for x in lines if x['m'] > q['m']),
                'runs': set().union(*(w[5] for w in q['w'] if len(w) > 5)),
            }  # the marked content that prints it
            break
    return out


def without_numbers(tops):
    """Take the page's own number off each line. A number counts as the page's own only when at least two pages near it are numbered with the
    same distance from their place in the file, and no label stands before it ("Chapter 7" keeps its 7)."""
    ends = {}
    for p, t in tops.items():
        k = t['tokens']
        ends[p] = []
        for at in (0, -1) if len(k) > 1 else ():
            v = value(k[at])
            before = _key(k[-2]) if at == -1 else ''
            if v and not re.fullmatch(NAMED, before):
                ends[p].append((at, v[0], v[1] - p))
        if t['alone'] and value(t['alone']):
            v = value(t['alone'])
            ends[p].append((None, v[0], v[1] - p))
    out = {}
    for p, t in tops.items():
        sure = [
            at
            for at, kind, off in ends[p]
            if sum(any((k, o) == (kind, off) for _, k, o in ends.get(q, ())) for q in range(p - 8, p + 9) if q != p)
            >= 2
        ]
        toks = list(t['tokens'])
        if -1 in sure:
            toks = toks[:-1]
        if 0 in sure:
            toks = toks[1:]
        out[p] = {**t, 'key': _key(' '.join(toks)), 'text': ' '.join(toks), 'number': bool(sure)}
    return out


def same(a, b):
    """The same printed words, allowing for OCR slips in the letters, never in a number. Spaces don't count: OCR splits letter-spaced
    capitals on one page ("T H E O L D T O W N") and not on the next."""
    x, y = _joined(a), _joined(b)
    if x == y:
        return bool(x)
    if min(len(x), len(y)) < 6 or _numbers(a) != _numbers(b):
        return False
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.86


def near(p, key, tops):
    return [q for q in range(p - NEAR, p + NEAR + 1) if q != p and q in tops and same(key, tops[q]['key'])]


def prints(runs: Collection[tuple[int | None, int | None, int]], page: int, top: Mapping[str, Any]) -> bool:
    """Whether these runs, (page, stream, MCID) each, are a part of the page's top line. A page and a form number their runs apart, so a run is the same
    one only on the same page and in the same stream. Without runs nothing is certain, so the answer is False."""
    return bool(runs) and all(at == page and (stream or 0, mcid) in top['runs'] for at, stream, mcid in runs)


def mark(
    headings: list[dict[str, Any]],
    tops: Mapping[int, dict[str, Any]],
    runs: Mapping[str, Collection[tuple[int | None, int | None, int]]] | None = None,
) -> dict[str, str]:
    """tops: without_numbers(). runs: {obj: the runs that print the heading}; a heading whose runs aren't all in the top line gets no mark. None: the
    caller has compared the runs itself (lib/unhiddenheads.py)."""
    out = {}
    body = statistics.median(t['letter'] for t in tops.values()) if tops else 0  # letter height of the book's text
    for h in headings:
        t = tops.get(h['page'])
        text = _key(h['text'])  # the same line as t's, whose letters may be spaced ("C H A P T E R  7")
        if not t or not t['key'] or LABEL.match(t['key']) or LABEL.match(text):
            continue
        if _joined(text) not in (_joined(t['key']), _joined(_key(' '.join(t['tokens'])))):
            continue  # the heading isn't the page's top line
        if runs is not None and not prints(runs.get(h['obj']) or (), h['page'], t):
            continue  # the same words, printed somewhere else on the page
        others = near(h['page'], t['key'], tops)
        if len(others) < 2:
            continue
        later = [
            q for q in others if near(q, t['key'], tops) and any(x < q for x in others + [h['page']])
        ] or others  # not the run's own first page
        size, y = (statistics.median(tops[q][k] for q in later) for k in ('size', 'y'))
        if t['size'] > 1.18 * size or t['y'] - y > 0.03:
            continue  # printed larger or lower: a heading in its own right
        if t['size'] > 1.25 * body:
            continue  # larger than the text: a printed title, even if it comes back
        first = min(others) > h['page']
        bare = not t['number']
        out[h['obj']] = (
            'unclear'
            if (
                first
                or t['below'] < 4
                or scantables.CONT.search(h['text'])
                or bare
                and (SECTION.match(t['key']) or SECTION.match(text) or len(others) < 4)
            )
            else 'likely'
        )
    return out


def heads(tops, cap=25):
    """The lines that come back at the top of near pages: [{'text', 'count', 'pages': [first, last]}], most frequent first."""
    groups = []
    for p in sorted(tops):
        k = tops[p]['key']
        if not k:
            continue
        g = next((g for g in reversed(groups) if p - g['pages'][-1] <= NEAR and same(g['key'], k)), None)
        if g:
            g['pages'].append(p)
        else:
            groups.append({'key': k, 'text': tops[p]['text'], 'pages': [p]})
    found = [g for g in groups if len(g['pages']) >= 3]
    found.sort(key=lambda g: (-len(g['pages']), g['pages'][0]))
    return [
        {'text': g['text'][:80], 'count': len(g['pages']), 'pages': [g['pages'][0], g['pages'][-1]]}
        for g in found[:cap]
    ]
