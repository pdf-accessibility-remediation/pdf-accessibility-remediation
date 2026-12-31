"""verifypages.py: what verify.py reads on every page of the original and the result, page by page (#227: the time per book), and the pages
that its findings about the tag tree are on.

    same_look(a, b)            opened: page -> does it look the same in both files
    characters(a, b, log)      opened: page -> Read, all that verify.py needs from the characters of that page in both files
    link_page(link, …)         the page a link tag is on
    form_marks(doc, pages)     the numbered text of the reused drawings that number it themselves, and of the pages
    untied(pdf, live, …)       the annotations that no tag holds, or whose index entry names another tag
    tree_places(pages, …)      the pages of each kind of finding, as verify.py records them beside its counts

The first two are for lib/pagework.each, which spreads the pages over several processes: a page's result depends on that page and the
arguments only. verify.py puts the pages' results together, in page order. The others tell verify.py where
its one walk of the tag tree has found something: they open no file."""

import collections, contextlib
from collections.abc import Callable, Iterable
from typing import Any
from lib import (
    plumb_fix,  # noqa: F401  before pdfplumber reads a page
    bands,
    contentops,
    equations,
    lineendfont,
    ocrfix,
    ocrwords,
    pagenums,
    pdfium_fix,  # noqa: F401  PDFium's pages close in the thread that used them
    plpages,
    readorder,
    structrows,
    tagfix,
    wordgaps,
)
import pdfplumber, pikepdf, pypdfium2 as pdfium
from PIL import ImageChops


@contextlib.contextmanager
def same_look(a, b):
    da, db = pdfium.PdfDocument(a), pdfium.PdfDocument(b)
    yield lambda i: not ImageChops.difference(
        da[i].render(scale=1.2).to_pil().convert('RGB'), db[i].render(scale=1.2).to_pil().convert('RGB')
    ).getbbox()
    da.close()
    db.close()


# ------------------------------------------------------------------ the page's text, with the logged rewrites
NEAR = 1.5  # points: with_line_ends
MOST_PAIRS, MOST_STEPS = 400, 200_000  # _at_other_words: past these a page is not searched
_CJK = ((0x3000, 0x9FFF), (0xAC00, 0xD7AF), (0xF900, 0xFAFF), (0x20000, 0x3134F))


def _rewritten_word_edge(s, start, end, run_ids=None):
    """True when s[start:end] does not split a non-CJK alphabetic word inside one run (review 12 §0b: 'the' -> 'thé'
    must not match inside 'therapist', while touching runs ('MEE' then 'XY') and CJK characters stay allowed)."""

    def _aw(ch):
        return ch.isalpha() and not any(a <= ord(ch) <= b for a, b in _CJK)

    if start > 0 and (run_ids is None or run_ids[start] == run_ids[start - 1]) and _aw(s[start - 1]) and _aw(s[start]):
        return False
    if end < len(s) and (run_ids is None or run_ids[end] == run_ids[end - 1]) and _aw(s[end - 1]) and _aw(s[end]):
        return False
    return True


def _rewritten_find(txt, pos, o, start, subs, edges=True):
    """Find o in txt starting at `start`, at character boundaries and non-CJK word edges (edges), not overlapping `subs`."""
    k = start
    while True:
        k = txt.find(o, k)
        if k < 0:
            return -1
        first, last = pos[k], pos[k + len(o) - 1]
        char_ok = not ((k and pos[k - 1] == first) or (k + len(o) < len(pos) and pos[k + len(o)] == last))
        if (
            char_ok
            and (not edges or _rewritten_word_edge(txt, k, k + len(o)))
            and not any(i in subs for i in range(first, last + 1))
        ):
            return k
        k += 1


def _rewritten_fits(a, b, left, run_ids=None, max_steps=200000):
    """b is a with some of the pairs in left ({(old, new): count}) made, each at most its count, at places that don't
    overlap and respect non-CJK word edges inside a run, in any order; every other character, spaces too, the same."""
    steps = [0]

    def go(i, j):
        while True:
            if i == len(a):
                return j == len(b)
            for (o, n), v in list(left.items()):
                if (
                    v
                    and o
                    and a.startswith(o, i)
                    and b.startswith(n, j)
                    and _rewritten_word_edge(a, i, i + len(o), run_ids)
                ):
                    steps[0] += 1
                    if steps[0] > max_steps:
                        return False
                    left[(o, n)] -= 1
                    if go(i + len(o), j + len(n)):
                        return True
                    left[(o, n)] += 1
            if j < len(b) and a[i] == b[j]:
                i += 1
                j += 1
                continue
            return False

    return go(0, 0)


def _rewritten_unplaced(pairs, ca, cb, fixed):
    """A log with no places (written before ocr_text_rewritten_at). On a page whose runs are unchanged (the same runs, the
    same text outside them) each run that changed must be its own text with some of the page's pairs made in it; else
    the whole page's text must be the original's with some of them made. Each pair once, every space kept, in any order
    (two steps on one page logged their pairs out of drawing order: Sample T38's old outputs)."""

    def split(cs, fix):
        w, rest = collections.defaultdict(str), ''
        for c in cs:
            if c.get('mcid') is None:
                rest += fix(c)
            else:
                w[(c.get('mcs'), c['mcid'])] += fix(c)
        return w, rest

    left = collections.Counter((o, n) for o, n in pairs)
    (wa, ra), (wb, rb) = split(ca, fixed), split(cb, lambda c: c['text'])
    if ra == rb and set(wa) == set(wb) and all(wa[k] == wb[k] or _rewritten_fits(wa[k], wb[k], left) for k in wa):
        return True
    left = collections.Counter(
        (o, n) for o, n in pairs
    )  # run by run takes pairs greedily ("鎮" before "鎮西"): the page backtracks
    a_txt, rids = '', []
    for c in ca:
        t = fixed(c)
        a_txt += t
        rids += [(c.get('mcs'), c.get('mcid'))] * len(t)
    return _rewritten_fits(a_txt, ''.join(c['text'] for c in cb), left, run_ids=rids)


def rewritten(pairs, at, ca, cb, fixed):
    """True when the page's characters cb differ from ca only by the page's logged rewrites (#49, #173, #215).
    The page's text, in content order and with every space kept, is the original's with each logged [old, new] pair
    made once, at its own place: in the run (stream, MCID) apply.py logged beside the pair, at non-CJK word edges
    (review 10 F3, F10; review 12 §0b). Within a run, pairs are searched from the last match first and wrap to the run's
    start when two steps rewrite two operators of the same run out of drawing order. The whole page is compared, marked
    or not, as on a page with no rewrite: a run split by a language tag or a rebuilt index (new MCIDs) or a page number
    made an artifact (Sample T27) changes no text, so it passes; a space added or taken out anywhere does not. A log
    with no places: _rewritten_unplaced. fixed: a character of the original -> its text with the font-map corrections."""
    if not _has_places(pairs, at):
        return _rewritten_unplaced(pairs, ca, cb, fixed)
    return changes_made(pairs, at, ca, cb, fixed) is not None


def _has_places(pairs: list[Any], at: Any) -> bool:
    return len(at) == len(pairs) and all(x and x[1] is not None for x in at)


Change = collections.namedtuple('Change', 'old new at')
"""One logged rewrite where it was made: its pair, and {index of a character of the original: where it stands in `old`}."""


def changes_made(
    pairs: list[Any], at: list[Any], ca: list[dict[str, Any]], cb: list[dict[str, Any]], fixed: Callable[..., str]
) -> list[Change] | None:
    """Where each pair of rewritten() was made, or None when the pairs don't give the page's text."""
    now = ''.join(c['text'] for c in cb)
    return _in_order(pairs, at, ca, now, fixed) or _at_other_words(pairs, at, ca, now, fixed)


def _at_other_words(
    pairs: list[Any], at: list[Any], ca: list[dict[str, Any]], now: str, fixed: Callable[..., str]
) -> list[Change] | None:
    """The same for a run that holds the old text more often than it was rewritten: of two "Hawaii" in a line, the second can be the one that got
    a reading of its own. Each pair is made once, in its own run and at word edges, at the places that give the text of the result."""
    if len(pairs) > MOST_PAIRS:
        return None
    search = _Search(ca, now, fixed)
    search.left.update((o, n, (place[0], place[1]), bool(place[2:])) for (o, n), place in zip(pairs, at))
    return search.go(0, 0)


class _Search:
    """The places of _at_other_words(). left: {(old, new, run, whether it is part of a longer word): how often it is still to be made}."""

    def __init__(self, ca: list[dict[str, Any]], now: str, fixed: Callable[..., str]) -> None:
        self.now, self.steps = now, 0
        self.text, self.owner, self.runs = '', [], []  # the original: its text, and each letter's character and run
        self.left: collections.Counter[tuple[Any, ...]] = collections.Counter()
        for i, c in enumerate(ca):
            t = fixed(c)
            self.text += t
            self.owner += [i] * len(t)
            self.runs += [(c.get('mcs'), c.get('mcid'))] * len(t)

    def fits(self, pair: tuple[Any, ...], i: int, j: int) -> bool:
        """Whether the pair can be made at letter i of the original and letter j of the result."""
        old, new, run, inside = pair
        end, owner = i + len(old), self.owner
        return (
            bool(old)
            and self.text.startswith(old, i)
            and self.now.startswith(new, j)
            and all(x == run for x in self.runs[i:end])
            and not (i and owner[i - 1] == owner[i])
            and not (end < len(owner) and owner[end] == owner[end - 1])
            and (inside or _rewritten_word_edge(self.text, i, end, self.runs))
        )

    def go(self, i: int, j: int) -> list[Change] | None:
        """The changes from there on, or None when no choice of places gives the rest of the result."""
        while i < len(self.text):
            for pair in [p for p, n in self.left.items() if n and self.fits(p, i, j)]:
                self.steps += 1
                if self.steps > MOST_STEPS:
                    return None
                self.left[pair] -= 1
                rest = self.go(i + len(pair[0]), j + len(pair[1]))
                if rest is not None:
                    return [
                        Change(pair[0], pair[1], {self.owner[i + k]: k for k in reversed(range(len(pair[0])))}),
                        *rest,
                    ]
                self.left[pair] += 1
            if self.text[i] != self.now[j : j + 1]:
                return None
            i, j = i + 1, j + 1
        return [] if j == len(self.now) and not any(n and p[0] != p[1] for p, n in self.left.items()) else None


def _in_order(
    pairs: list[Any], at: list[Any], ca: list[dict[str, Any]], now: str, fixed: Callable[..., str]
) -> list[Change] | None:
    """Each pair at the first place of its run after the last one made there."""
    ta = [fixed(c) for c in ca]

    def seq(idx):
        """(text, position -> character index) of the characters idx, in order."""
        txt, pos = '', []
        for i in idx:
            txt += ta[i]
            pos += [i] * len(ta[i])
        return txt, pos

    runs = collections.defaultdict(list)
    for i, c in enumerate(ca):
        if c.get('mcid') is not None:
            runs[(c.get('mcs'), c['mcid'])].append(i)
    runs = {k: seq(v) for k, v in runs.items()}
    subs, after, made = {}, collections.Counter(), []
    for (o, n), place in zip(pairs, at):
        key = (place[0], place[1])
        if key not in runs or not o:
            return None
        txt, pos = runs[key]
        k = _rewritten_find(txt, pos, o, after[key], subs)
        if k < 0 and after[key]:
            k = _rewritten_find(txt, pos, o, 0, subs)
        if k < 0 and place[2:]:
            k = _rewritten_find(txt, pos, o, 0, subs, edges=False)  # #224: part of a longer word, as apply.py noted
        if k < 0:
            return None
        first, last = pos[k], pos[k + len(o) - 1]
        subs[first] = n
        subs.update({i: '' for i in range(first + 1, last + 1)})
        made.append(Change(o, n, {pos[x]: x - k for x in reversed(range(k, k + len(o)))}))
        if k >= after[key]:
            after[key] = k + len(o)
    return made if ''.join(subs.get(i, t) for i, t in enumerate(ta)) == now else None


# ------------------------------------------------------------------ single places of an OCR word form (#227, row 47)
JUDGED = ('placed', 'kept', 'no_reading')  # apply.py's outcomes that say what the text at the place is


def _stands_at(word: set[int], ta: list[str], made: list[Change]) -> list[int] | None:
    """The letters of the result, by their place in its text, that a word of the original (its characters' indexes) became. None when a rewrite
    around it changed the number of words."""
    change_of = {i: change for change in made for i in change.at}
    out, begun, here = set(), {}, 0
    for i, t in enumerate(ta):
        change = change_of.get(i)
        if change is None:
            if i in word:
                out.update(range(here, here + len(t)))
            here += len(t)
            continue
        if id(change) not in begun:
            begun[id(change)] = here
            here += len(change.new)
        if i in word:
            now = ocrwords.word_now(change.old, change.new, change.at[i])
            if now is None:
                return None
            out.update(begun[id(change)] + k for k in range(*now.span()))
    return sorted(out)


def _heard(letters: list[int] | None, chars: list[dict[str, Any]], texts: list[str]) -> str | None:
    """What a screen reader says for these letters: their text, or for those under a spoken text the word of it that stands in their place. None
    when that can't be told: the spoken text has another number of words, or the word is not one by itself there."""
    if letters is None:
        return None
    owner = [i for i, t in enumerate(texts) for _letter in t]
    text = ''.join(texts)
    out, told = '', set()
    for at in letters:
        number, said = chars[owner[at]].get('spoken') or (None, '')
        if number is None:
            out += text[at]
        elif number not in told:
            told.add(number)
            span = [k for k, i in enumerate(owner) if (chars[i].get('spoken') or (None,))[0] == number]
            under, begin = ''.join(text[k] for k in span), span.index(at)
            old, now = ocrwords.word_now(under, under, begin), ocrwords.word_now(under, said, begin)
            if old is None or now is None or not set(span[old.start() : old.end()]) <= set(letters):
                return None
            out += now.group(0)
    return out


def places_read(
    rows: list[dict[str, Any]],
    pno: int,
    ca: list[dict[str, Any]],
    ta: list[str],
    cb: list[dict[str, Any]],
    made: list[Change] | None,
) -> tuple[list[dict[str, Any]], list[int]]:
    """apply.py's log says what became of single places (by_place); the PDF says what is read at each. rows: those of this page. ca, cb: the page's
    characters before and after. made: changes_made(). Returns (the places where the two differ, with why; the ids of those that can't be told)."""
    tb = [c['text'] for c in cb]
    for c in ca:
        c['pg'] = pno  # the gap rule looks at what else stands on the page, as in audit.py and apply.py
    words = list(ocrwords.words(ca, lambda _page: ca))
    index = {id(c): i for i, c in enumerate(ca)}
    all_runs = {(c.get('mcs'), c.get('mcid')) for c in ca}
    found = {place['id']: words[n] for n, place in ocrwords.single_readings(words, rows).items()}
    wrong, open_ = [], []
    for row in rows:
        word = found.get(row['id'])
        named = {tuple(run) for run in row.get('runs') or []}
        at = set() if word is None or made is None else {index[id(c)] for c in word}
        after = _heard(_stands_at(at, ta, made), cb, tb) if at else None
        want = row['reads'] if row['outcome'] == 'placed' else _heard(_stands_at(at, ta, []), ca, ta)
        if after is None or want is None or not named <= all_runs:
            open_.append(row['id'])
            continue
        why = (
            'the log names another run'
            if not named <= {(c.get('mcs'), c.get('mcid')) for c in word}
            else 'the word at this place reads otherwise'
            if want not in after
            else None
        )
        if why:
            wrong.append(
                {'id': row['id'], 'page': pno, 'text': row['text'], 'reads': row['reads'], 'found': after, 'why': why}
            )
    return wrong, open_


# ------------------------------------------------------------------ the page's characters
Log = collections.namedtuple(
    'Log', 'fontmap rewrites rewrites_at said said_at whole spoken_or_joined spoken places line_ends', defaults=({},)
)
"""What of apply.py's log the reading depends on: the font-map corrections; the OCR rewrites per page and where each was written; the
words they stand for (#224: on every page, and per page); the pages whose characters are wanted whole; the runs, as (page, MCID) and
as (page, stream, MCID), whose characters are; per page, what became of single places of OCR word forms; per page, the line-end hyphens that
lib/verifyhyphens.py proved to be soft hyphens of the hidden font now (its LineEnd). They are no rewrites."""


class Read:
    """One page. MCIDs and runs are given in the order in which the page draws them."""

    same = rewritten = True  # the text; else whether the logged rewrites explain the difference
    gaps = ()  # words joined or split by a rewrite, which the text check can't see
    places_wrong = places_open = ()  # places_read()
    untagged = artifacts = untagged_in = off = 0  # characters
    added = None  # #223: untagged ones that the run added (count, opening text)
    marked_in = marked = ()  # the MCID of each marked character, before and after
    numlines, edge_numbers, equations, entry = (
        (),
        (),
        (),
        None,
    )  # lib/pagenums.py, lib/equations.py, lib/structrows.py on its printed lines
    math = None  # the MCIDs whose characters are printed with a math font
    nouni, pua = 0, None  # 3.6: characters that name no letter; private-use ones, code -> count
    chars = by_run = None  # a page wanted whole: its characters, and the same ones per run
    visible = None  # and the top and bottom of its visible area
    text, first, joined, spoken, runs_text, runs = (
        (None,) * 6
    )  # MCID -> texts; MCID -> index of its first character; the wanted runs' characters; stream and MCID -> texts, readorder.Run


def with_line_ends(chars: list[dict[str, Any]], proven: list[Any]) -> list[dict[str, Any]]:
    """A page's characters in the result, each proven soft hyphen of the hidden font (lib/verifyhyphens.py LineEnd) as the hyphen the page prints:
    so the page is held against the original, and against what apply.py's log says of it, as it was before that last step. Any other character of
    the hidden font stays the soft hyphen it is, and then the page's text is not the original's."""
    if not proven:
        return chars
    wanted = {(site.stream, site.mcid, site.char): site for site in proven}
    out, count = [], collections.Counter()
    for c in chars:
        run = (c.get('mcs'), c.get('mcid'))
        site = wanted.get((*run, count[run]))
        count[run] += 1
        there = (
            site is not None
            and c['text'] == lineendfont.SOFT
            and lineendfont.in_family(c.get('fontname'))
            and all(abs(c[edge] - at) <= NEAR for edge, at in zip(('x0', 'top'), site.at))
        )
        out.append({**c, 'text': site.hyphen} if there else c)
    return out


def _no_unicode(t):
    return t.startswith('(cid:') or t == chr(0xFFFD) or (len(t) == 1 and ord(t) < 32 and t not in '\t\n\r')


def _cpos(c):
    return (c['text'], round(float(c['x0']), 1), round(float(c['top']), 1))


@contextlib.contextmanager
def characters(a, b, log):
    fixed = lambda c: log.fontmap.get(
        (c.get('fontname'), c['text']), c['text']
    )  # the original's text with those corrections
    engine = []  # both files in the PDF engine Chrome uses, opened for the first page that asks

    def word_gaps(pno, ca, cb):
        """In the PDF engine Chrome uses and by the gaps between pdfplumber's characters; artifacts count too, or a hidden running head would be a difference."""
        if not engine:
            engine.extend((pdfium.PdfDocument(a), pdfium.PdfDocument(b)))
        flat = lambda cs: ocrfix.words(ocrfix.flow([{**c, 'mcid': 0, 'tag': None} for c in cs]))
        found = []
        for x, y in ((flat(ca), flat(cb)), tuple(wordgaps.pdfium_words(d[pno - 1]) for d in engine)):
            found += [
                w
                for w in wordgaps.changed(x, y, log.rewrites[pno], log.said + log.said_at.get(pno, []))
                if w not in found
            ]
        return found

    with pdfplumber.open(a) as pa, pdfplumber.open(b) as pb:

        def one(i):
            r, pno = Read(), i + 1
            PA, PB = pa.pages[i], pb.pages[i]
            ca, cb = PA.chars, with_line_ends(PB.chars, log.line_ends.get(pno) or [])
            ta, tb = ''.join(fixed(c) for c in ca), ''.join(c['text'] for c in cb)
            if ta != tb:
                r.same = False
                r.rewritten = pno in log.rewrites and rewritten(
                    log.rewrites[pno] or [], log.rewrites_at.get(pno) or [], ca, cb, fixed
                )
                if pno in log.rewrites:
                    r.gaps = word_gaps(pno, ca, cb)
            if rows := [x for x in log.places.get(pno) or [] if x.get('outcome') in JUDGED]:
                pairs, at = log.rewrites.get(pno) or [], log.rewrites_at.get(pno) or []
                made = [] if ta == tb else changes_made(pairs, at, ca, cb, fixed) if _has_places(pairs, at) else None
                r.places_wrong, r.places_open = places_read(rows, pno, ca, [fixed(c) for c in ca], cb, made)
            ub = [j for j, c in enumerate(cb) if c.get('mcid') is None and c.get('tag') != 'Artifact']
            r.untagged = len(ub)
            r.artifacts = sum(1 for c in cb if c.get('tag') == 'Artifact')
            r.marked_in = [c['mcid'] for c in ca if c.get('mcid') is not None]
            r.untagged_in = sum(1 for c in ca if c.get('mcid') is None and c.get('tag') != 'Artifact')
            if ub:  # #223: what the run left untagged that its input had tagged or marked
                if ta == tb and len(ca) == len(cb):  #   the same characters in the same order: each one by its index
                    add = [j for j in ub if ca[j].get('mcid') is not None or ca[j].get('tag') == 'Artifact']
                else:  #   a changed page: by text and place (that page fails "text" anyway)
                    was = collections.Counter(
                        _cpos(c) for c in ca if c.get('mcid') is None and c.get('tag') != 'Artifact'
                    )
                    add = []
                    for j in ub:
                        k_ = _cpos(cb[j])
                        if was[k_]:
                            was[k_] -= 1
                        else:
                            add.append(j)
                if add:
                    r.added = (len(add), ''.join(cb[j]['text'] for j in add[:60]))
            vx0, vt, vx1, vb = plpages.visible(PB)  # text outside the visible page area that is not an artifact
            r.off = sum(
                1
                for c in cb
                if c['text'].strip()
                and c.get('tag') != 'Artifact'
                and (c['x1'] <= vx0 or c['x0'] >= vx1 or c['bottom'] <= vt or c['top'] >= vb)
            )
            ln = []  # 70c B-report: this page's printed lines, for its number lines (lib/pagenums.py)
            for c in sorted((c for c in cb if c['text'].strip()), key=lambda c: (c['top'], c['x0'])):
                if ln and min(ln[-1][1], c['bottom']) - max(ln[-1][0], c['top']) > 0.05:
                    ln[-1][2].append(c)
                    ln[-1][0] = min(ln[-1][0], c['top'])
                    ln[-1][1] = max(ln[-1][1], c['bottom'])
                else:
                    ln.append([c['top'], c['bottom'], [c]])
            edg = bands.edge_tops(cb, vt, vb)  # 137b: the page's first and last line, for lib/bands.py's one band area
            r.numlines = [x for x in (pagenums.zone_line(l_[2], pno, vt, vb - vt, edg) for l_ in ln) if x]
            r.edge_numbers = pagenums.edge_numbers(ln, vt, vb - vt)
            r.entry = structrows.page_entry(
                ln, pno, vt, vb - vt, edg, vx0
            )  # 124b: the same lines, for the structure checks
            r.equations = list(equations.numbered(ln))  # #227 (181c)
            mf = {
                n_ for n_ in {c['fontname'] for c in cb} if equations.math_font(n_)
            }  # #227: fonts in reused drawings too, and only those the page prints with
            r.math = (
                {c.get('mcid') for c in cb if c['fontname'] in mf and c.get('tag') != 'Artifact' and c['text'].strip()}
                if mf
                else None
            )
            r.pua = {}
            for c in cb:
                if c.get('tag') == 'Artifact':
                    continue
                t = c['text']
                if _no_unicode(t):
                    r.nouni += 1
                elif len(t) == 1 and 0xE000 <= ord(t) <= 0xF8FF:
                    r.pua[ord(t)] = r.pua.get(ord(t), 0) + 1
            r.marked = [c['mcid'] for c in cb if c.get('mcid') is not None]
            if pno in log.whole:
                r.chars, r.by_run = [dict(c, pg=pno) for c in cb], {}
                r.visible = (vt, vb)
                for c in r.chars:
                    if c.get('mcid') is not None:
                        r.by_run.setdefault((c.get('mcs'), c['mcid']), []).append(c)  # form content too (OCR layers)
            r.text, r.first, r.joined, r.spoken, r.runs_text, r.runs = {}, {}, {}, {}, {}, {}
            for n_c, c in enumerate(cb):
                if c.get('mcid') is None:
                    continue
                m, run = c['mcid'], (c.get('mcs'), c['mcid'])
                r.text.setdefault(m, []).append(c['text'])
                r.first.setdefault(m, n_c)
                if (pno, m) in log.spoken_or_joined:
                    r.joined.setdefault(m, []).append({'text': c['text'], 'top': c['top'], 'size': c.get('size')})
                if (pno, *run) in log.spoken:
                    r.spoken.setdefault(run, []).append(c)
                r.runs_text.setdefault(run, []).append(c['text'])
                if run not in r.runs:
                    r.runs[run] = readorder.Run()
                r.runs[run].add(c)
            PA.close()
            PB.close()
            return r

        yield one
    for d in engine:
        d.close()


# ------------------------------------------------------------------ the pages of what the tag tree's check finds
PAGES_LISTED = 50  # different pages of one kind of finding; the rest are counted
Number = tuple[int, int]  # an object of the PDF
Run = tuple[int, int]  # a page, and a number of its marked content


# A form XObject with its own /StructParents numbers its marked content itself (OCRmyPDF's text layer once tagged by
# OpenDataLoader is one). pdfplumber reports those MCIDs as if they were the page's, so verify.py counts them against
# the MCRs that point into the form (/Stm) instead. Files without such forms are not affected (no extra pass).
def form_marks(doc: pikepdf.Pdf, pages: list[pikepdf.Page]) -> tuple[set[tuple[Number, int, int]], set[Run]]:
    """(form_mc, page_mc_seen): the MCIDs inside forms that carry their own /StructParents, as (form objgen, page, MCID),
    and the page's own MCIDs, as (page, MCID); both empty when doc has no such form (no extra pass). Read for the result,
    and for the input when the result has marked text no tag owns (#223, review 02 L5)."""
    marks: tuple[set, set] = (set(), set())
    if any(
        isinstance(o, pikepdf.Stream) and o.get('/Subtype') == '/Form' and '/StructParents' in o for o in doc.objects
    ):
        for number, page in enumerate(pages, 1):
            _read_marks(page, page.obj.get('/Resources'), number, None, 0, marks)
    return marks


def _read_marks(
    owner: Any, resources: Any, page: int, form: Any, depth: int, marks: tuple[set[tuple[Number, int, int]], set[Run]]
) -> None:
    form_mc, page_mc_seen = marks
    own_resources = owner.get('/Resources') if isinstance(owner, pikepdf.Stream) else resources
    try:
        ops = pikepdf.parse_content_stream(owner, contentops.MC_FILTER)  # BDC and Do only (#220, Decision 7a)
    except Exception:
        return
    for operands, op in ops:
        op = str(op)
        mcid = tagfix.bdc_mcid(operands, own_resources) if op == 'BDC' else None  # a named property list too
        if mcid is not None and form is not None:
            form_mc.add((form.objgen, page, mcid))
        elif mcid is not None:
            page_mc_seen.add((page, mcid))
        elif op == 'Do' and depth < 4 and resources is not None:
            drawn = (resources.get('/XObject') or {}).get(operands[0])
            if drawn is not None and drawn.get('/Subtype') == '/Form':
                inside = drawn if '/StructParents' in drawn else form
                _read_marks(drawn, drawn.get('/Resources', resources), page, inside, depth + 1, marks)


def in_forms_only(marked: set[Run], form_mc: set[tuple[Number, int, int]], page_mc_seen: set[Run]) -> set[Run]:
    """The page MCIDs pdfplumber reported, without those that are a form's own numbers (and not also the page's)."""
    if not form_mc:
        return marked
    in_forms = {(page, mcid) for _, page, mcid in form_mc}
    return {run for run in marked if run in page_mc_seen or run not in in_forms}


def _named_page(node: pikepdf.Object, page_index: dict[Number, int]) -> int | None:
    page = node.get('/Pg')
    return page_index.get(page.objgen) if isinstance(page, pikepdf.Object) else None


def _evidence(node: pikepdf.Object, page_index: dict[Number, int], live: dict[Number, int]) -> int | None:
    """The page that this tag, or this reference to content, says it is on. A reference to an annotation: where that annotation stands."""
    if str(node.get('/Type')) == '/OBJR':
        area = node.get('/Obj')
        if isinstance(area, pikepdf.Object) and area.is_indirect and area.objgen in live:
            return live[area.objgen]
    return _named_page(node, page_index)


def link_page(
    link: pikepdf.Object,
    inherited: int | None,
    page_index: dict[Number, int],
    live: dict[Number, int],
    no_page: set[Number],
) -> int | None:
    """The page of a link tag: the one it names, else the first that something inside it names or stands on, in tree order, else the one that the
    tags around it name (inherited). page_index: a page's number by its object; live: an annotation's page by its object. no_page collects the
    tags that were searched in vain, so that a tag is searched once, however many links stand inside each other."""
    seen: set[Number] = set()
    waiting = [link]
    while waiting:
        node = waiting.pop()
        if node.is_indirect:
            if node.objgen in seen or node.objgen in no_page:
                continue  # a tag that stands in two places, or a damaged tree that leads back
            seen.add(node.objgen)
        page = _evidence(node, page_index, live)
        if page is not None:
            return page
        kids = node.get('/K')
        kids = list(kids) if isinstance(kids, pikepdf.Array) else [kids]
        waiting += [kid for kid in reversed(kids) if isinstance(kid, pikepdf.Dictionary)]  # a number names no page
    no_page |= seen
    return inherited


def names_no_annotation(reference: pikepdf.Object, live: dict[Number, int]) -> bool:
    """Whether a tag's reference (/OBJR) is to an annotation that no page lists, or to nothing that the file still has. A reference to something
    else, such as a picture or a form's drawing, is a use of its own. The same rule as lib/apply_links.py _is_stale(), which takes such references
    out. live: an annotation's page by its object."""
    area = reference.get('/Obj')
    if area is None:
        return True
    if not isinstance(area, pikepdf.Dictionary) or not area.is_indirect or area.objgen in live:
        return False
    kind = area.get('/Type')
    return '/Subtype' in area if kind is None else str(kind) == '/Annot'


def untied(
    pdf: pikepdf.Pdf, live: dict[Number, int], held_by: dict[Number, Number], index: dict[int, Any]
) -> list[tuple[int, bool]]:
    """(its page, is it a link) of each annotation that no tag holds, or whose entry in the index of the tags is missing or names another tag than
    the one that holds it. held_by: the tag that holds an annotation; index: the ParentTree."""
    found = []
    for number, page in live.items():
        area = pdf.get_object(number)
        entry = index.get(int(area.get('/StructParent', -1)))
        if number not in held_by or entry is None or entry.objgen != held_by[number]:
            found.append((page, str(area.get('/Subtype')) == '/Link'))
    return found


def places(key: str, findings: Iterable[Iterable[int | None]], pages: int) -> dict[str, Any]:
    """The places of one kind of finding, for the record: `<key>_pages`, the first PAGES_LISTED different pages in order, `<key>_pages_more`, how
    many more there are, and `<key>_unlocated`, how many findings have no page that is known. findings: the pages of each one, since what
    a reused drawing holds is on every page that draws it. pages: how many the PDF has."""
    on: set[int] = set()
    unlocated = 0
    for finding in findings:
        known = {p for p in finding if isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= pages}
        on |= known
        unlocated += not known
    more = len(on) - PAGES_LISTED
    return {
        f'{key}_pages': sorted(on)[:PAGES_LISTED],
        **({f'{key}_pages_more': more} if more > 0 else {}),
        **({f'{key}_unlocated': unlocated} if unlocated else {}),
    }


def _runs_in_forms(runs: set[tuple[Number, int]], drawn: Iterable[tuple[Number, int, int]]) -> list[set[int]]:
    """The pages that draw each of these runs. A run of a reused drawing has the drawing's object and its number there."""
    on: dict[tuple[Number, int], set[int]] = {run: set() for run in runs}
    for form, page, mcid in drawn:
        if (form, mcid) in on:
            on[form, mcid].add(page)
    return list(on.values())


def tree_places(
    pages: int,
    found: dict[str, list[int | None]],
    untied_: list[tuple[int, bool]],
    no_tag: tuple[set[Run], set[tuple[Number, int]], Iterable[tuple[Number, int, int]]],
) -> dict[str, Any]:
    """Where verify.py's findings about the tag tree are, for its `tree`. found: a page for each finding, by the name of its count. no_tag: the
    runs of the pages that no tag names, those of reused drawings, (form, number), and every run of such drawings, (form, page, number). The
    three kinds that every record has a list for come first; the others are written only when there are some."""
    page_runs, form_runs, drawn = no_tag
    out = {
        **places('nested_Link_in_Link', [[p] for p in found.get('nested_Link_in_Link', [])], pages),
        **places('annotations_unresolved', [[p] for p, _link in untied_], pages),
        **places(
            'content_mcids_not_in_tree', [*([p] for p, _m in page_runs), *_runs_in_forms(form_runs, drawn)], pages
        ),
    }
    if other_kinds := sum(not link for _page, link in untied_):
        out['annotations_unresolved_nonlink'] = other_kinds
    for key, at in found.items():
        if at and f'{key}_pages' not in out:
            out.update(places(key, [[p] for p in at], pages))
    return out
