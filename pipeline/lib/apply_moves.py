"""apply_moves.py: the reading order: sections, texts and figures moved to where they are read.

op_move_section(run, spec)       pages, or a section, read somewhere else
op_move_text(run, spec)          a text that is read far after its page, put where a person chose (lib/latetext.py)
op_fix_figure_order(run, …)      figures and tables read far from their page go back to it (lib/latefig.py)
"""

import collections, re
from typing import Any

from lib import plumb_fix  # noqa: F401  before pdfplumber reads a page: it patches pdfplumber
import pdfplumber
import pikepdf

from lib import latefig, latetext, plainwhy, readorder
from lib.apply_parts import _rm
from lib.apply_run import PG, ApplyRun, obj, ok, reject
from lib.apply_text import box_of, box_of_all, desc_runs, elem_gaptext, pages_of, pp
from lib.apply_tree import (
    S,
    detach,
    elem_text,
    is_container,
    is_elem,
    kids,
    kids_kept,
    mapped,
    reindex,
    run_of,
    same,
    set_kids,
    tree_set,
    without,
)


def setup(run: ApplyRun) -> None:
    run.PLACED = set()  # #227: the sections a person chose a place for: the figure step leaves them there
    run.MOVED_TEXT = {}  # the blocks of a text a person moved: the back matter step never takes them for its entries (_bm_collect)


def op_move_to_document_start(run: ApplyRun, spec):
    for ref in spec:
        o = obj(run, ref)
        if any(same(k, o) for k in kids(run, run.st)):
            set_kids(run, run.st, without(kids(run, run.st), o))
        elif o.objgen in run.parent_of and not same(run.parent_of[o.objgen], run.DOC):
            detach(run, o)
        elif o.objgen in run.parent_of and same(kids(run, run.DOC)[0], o):
            continue  # already first
        elif o.objgen in run.parent_of:
            set_kids(run, run.DOC, without(kids(run, run.DOC), o))
        else:
            reject(run, f'move {ref}', 'not in the structure tree')
            continue
        tree_set(run, o, '/P', run.DOC)
        set_kids(run, run.DOC, [o] + kids(run, run.DOC))
        ok(run, 'figure: moved into Document, first')
    reindex(run)


def op_move_section(run: ApplyRun, _spec):
    """Each section move in the order listed (one, or up to readorder.MAX_MOVES), each matched on the tree as the earlier
    ones left it. Where each went: log section_moves (report.py checks them against the review page's preview);
    section_move is the first, as before."""
    with kids_kept(run):
        _move_sections(run, readorder.moves(run.wo))


def _move_sections(run: ApplyRun, ms):
    F = None  # the reading order, read once and again after each move
    kept = {}  # a tag's pages, until the next move: every search reads the whole tree
    # #227: a person chose where it goes
    placed = [(tuple(x['pages']), x.get('before_page')) for x in latefig.review(run.wo)[2]]

    def pp(n):
        if n.objgen == (0, 0):
            return pages_of(run, n) - {None}
        if n.objgen not in kept:
            kept[n.objgen] = pages_of(run, n) - {None}
        return kept[n.objgen]

    for i, spec in enumerate(ms, 1):
        a, b = spec['pages']
        before = spec['before_page']
        tag = f'move {i} (PDF {a}–{b}): ' if len(ms) > 1 else ''
        sec, host = readorder.section_move(
            run.DOC,
            lambda n: [k for k in kids(run, n) if is_elem(run, k) and is_container(run, k)],
            lambda c: [min(pp(k)) for k in kids(run, c) if is_elem(run, k) and pp(k)],
            lambda c: (min(pp(c)), max(pp(c))) if pp(c) else None,
            a,
            b,
            before,
        )
        if len(sec) != 1 or host is None:
            reject(run, 'move_section', tag + plainwhy.section_why(len(sec), host is not None))
            run.log.setdefault('section_moves', []).append(None)
            continue
        s, spar = sec[0]
        to = None
        chosen = ((a, b), before) in placed
        if max(pp(s)) - min(pp(s)) < latefig.SMALL:  # #227: a small section never lands inside a sentence
            F = F or Flow(run)
            mine = _inside(F, s)
            at, now, why = figure_place(run, F, s)
            late = not chosen and now is not None and now > min(pp(s)) + 1
            covered = latefig.host(F.blocks, min(pp(s)), {b['id'] for b in mine})[0] is not None
            if late and covered and at is None:
                reject(run, 'move_section', tag + why)
                run.log.setdefault('section_moves', []).append(None)
                continue
            if late and at is not None:  # it goes back to its page as the figure step puts a figure there
                done = {'pages': [min(pp(s)), max(pp(s))], 'own_place': True}
                put_after(run, F, s, spar, at, min(pp(s)))
                kept.clear()
                host = at['par']
                hk = kids(run, host)
                i_ = next(x for x, k in enumerate(hk) if same(k, s))
                ok(run, 'order: section moved')
                done.update(
                    host=S(host),
                    host_pages=[min(pp(host)), max(pp(host))],
                    after_page=at['pages'][-1],
                    **_two_pages(run, at['el'], pp),
                    before_page=next((min(pp(k)) for k in hk[i_ + 1 :] if is_elem(run, k) and pp(k)), before),
                )
                run.log.setdefault('section_moves', []).append(done)
                run.log.setdefault('section_move', done)
                continue
            ids = {b['id'] for b in mine}
            tos = [k for k in kids(run, host) if is_elem(run, k) and pp(k) and min(pp(k)) >= before]
            # a person's page: its first place between two whole paragraphs
            for to in [k for k in tos if min(pp(k)) <= before + 1] or tos[:1] if chosen else tos[:1]:
                z = next((b for b in _inside(F, to) if b['kind'] == 'text'), None)
                y = z and next(
                    (
                        b
                        for b in reversed(F.blocks[: z['at']])
                        if b['kind'] == 'text' and b['pages'] and b['id'] not in ids
                    ),
                    None,
                )
                cut = z and (latefig.runs_on(F.text(z)) or y and latefig.cut_short(F.text(y)))
                if not cut:
                    break
            if cut:
                reject(run, 'move_section', f'{tag}it would land inside a sentence')
                run.log.setdefault('section_moves', []).append(None)
                continue
            if late and y and y['pages'][-1] > max(pp(s)) + 1:
                reject(run, 'move_section', f'{tag}no place between two whole paragraphs at its page')
                run.log.setdefault('section_moves', []).append(None)
                continue
        set_kids(run, spar, without(kids(run, spar), s))
        hk = kids(run, host)
        j = next(
            i
            for i, k in enumerate(hk)
            if is_elem(run, k) and (same(k, to) if to is not None else pp(k) and min(pp(k)) >= before)
        )
        set_kids(run, host, hk[:j] + [s] + hk[j:])
        tree_set(run, s, '/P', host)
        ok(run, 'order: section moved')
        kept.clear()
        if F:
            F.read(spar, host)
        if chosen:
            run.PLACED.add(s.objgen)
        before_ = next((k for k in reversed(hk[:j]) if is_elem(run, k) and pp(k)), None)
        prev = max(pp(before_)) if before_ is not None else None
        done = {
            'pages': [min(pp(s)), max(pp(s))],
            'host': S(host),
            'host_pages': [min(pp(host)), max(pp(host))],
            'before_page': min(pp(hk[j])),
            'after_page': prev,
            **_two_pages(run, before_, pp),
        }
        run.log.setdefault('section_moves', []).append(done)
        run.log.setdefault('section_move', done)


def _two_pages(run: ApplyRun, n, pp):
    """{'after_first': the first page of the paragraph that tag n ends with} when it goes on over a page (#227), for the report's words."""
    while n is not None and _boxes(run, n):
        n = next((k for k in reversed(kids(run, n)) if is_elem(run, k) and pp(k)), None)
    return {'after_first': min(pp(n))} if n is not None and mapped(run, S(n)) == 'P' and min(pp(n)) < max(pp(n)) else {}


def _figure_div(run: ApplyRun, n):
    return 'Div' in (S(n), mapped(run, S(n))) and any(
        is_elem(run, k) and mapped(run, S(k)) in ('Figure', 'Table', 'Caption') for k in kids(run, n)
    )


def _boxes(run: ApplyRun, n):
    return not _figure_div(run, n) and (S(n) == 'Document' or readorder.is_container(S(n), mapped(run, S(n))))


def _holds(run: ApplyRun, el, types):
    return any(is_elem(run, k) and (mapped(run, S(k)) in types or _holds(run, k, types)) for k in kids(run, el))


def _own_text(run: ApplyRun, el):
    return ''.join(
        _own_text(run, k) if is_elem(run, k) else elem_text_of(run, el, k)
        for k in kids(run, el)
        if not (is_elem(run, k) and mapped(run, S(k)) in ('Figure', 'Table', 'Caption'))
    )


def elem_text_of(run: ApplyRun, el, k):
    r = run_of(run, k, run.eff_pg.get(el.objgen))
    return ''.join(c['text'] for c in run.RI.chars_at(*r)) if r and r[0] else ''


def left_a_table(run: ApplyRun, el):
    return any(el.objgen in t['before'] or el.objgen in t['after'] for t in run.LEFT_TABLE.values())


def fig_kind(run: ApplyRun, el):
    """latefig.kind of a tag: a figure or table (its caption and panel letters with it), a caption alone, or text."""
    m = mapped(run, S(el))
    if m in ('Figure', 'Table', 'Caption'):
        return latefig.kind(m, None)
    if left_a_table(run, el):
        return 'cap'  # a heading or paragraph that stood in the table: read with it
    if _boxes(run, el) or _figure_div(run, el):
        return (
            'text'
            if any(not is_elem(run, k) for k in kids(run, el))
            else latefig.kind(m, str, [fig_kind(run, k) for k in kids(run, el)])
        )
    if _holds(run, el, ('Table',)):
        return 'fig'  # InDesign's paragraph around a table
    k = latefig.kind(m, lambda: _own_text(run, el))
    return 'fig' if k == 'cap' and _holds(run, el, ('Figure',)) else k


class Flow:
    """The tag tree as lib/latefig.py's blocks, in reading order, read again after each move. A block's pages and text are kept: a
    move changes neither."""

    def __init__(self, run: ApplyRun):
        self.run = run
        self.pages, self.texts, self.kinds, self.kept, self.edges = {}, {}, {}, {}, {}
        self.read()

    def lines(self, p, el=None):
        """[(x0, x1, y)]: the printed lines of one tag on a page, or of the page's text. A caption beside the text, a running head and
        words off the page don't say where the text begins. A wide gap (between two columns) ends a line."""
        if el is None:
            return [
                l
                for b in self.blocks
                if b['kind'] == 'text' and p in b['pages'] and self.kind(b['el']) == 'text'
                for l in self.lines(p, b['el'])
            ]
        cs, rows, out = (
            [
                c
                for r in desc_runs(self.run, el, self.run.eff_pg.get(el.objgen))
                if r[0] == p
                for c in self.run.RI.chars_at(*r)
            ],
            [],
            [],
        )
        for c in sorted((c for c in cs if c['text'].strip() and c.get('upright', True)), key=lambda c: c['bottom']):
            if rows and rows[-1][1] - max(rows[-1][0], c['top']) > (c['bottom'] - c['top']) / 2:
                r = rows[-1]
                r[0], r[1] = min(r[0], c['top']), c['bottom']
                r[2].append(c)  # a raised note number is of its line
            else:
                rows.append([c['top'], c['bottom'], [c]])
        for _top, y, cs in rows:
            for i, c in enumerate(sorted(cs, key=lambda c: c['x0'])):
                if i and c['x0'] - out[-1][1] <= 1.5 * c['size']:
                    out[-1][1] = max(out[-1][1], c['x1'])
                else:
                    out.append([c['x0'], c['x1'], y])
        return out

    def edge(self, p):
        """(the left edges of the page's columns, how far the paragraphs around it set in their first line), or None: no clear edge."""
        if p not in self.edges:
            raw = lambda q: latefig.left_edge(self.lines(q)) if 1 <= q <= len(self.run.pages) else None
            ls = self.lines(p)
            x = latefig.left_edge(ls, (raw(p - 2), raw(p + 2)))
            self.edges[p] = None
            if x is not None:
                es, usual = latefig.columns(ls, x), collections.Counter()
                for b in self.blocks:
                    if (
                        b['kind'] != 'text'
                        or b['heading']
                        or b['list']
                        or not any(abs(q - p) <= 2 for q in b['pages'][:1])
                    ):
                        continue
                    own = self.lines(b['pages'][0], b['el'])
                    if len(own) > 1:
                        usual[round(own[0][0] - min(l[0] for l in own[1:]))] += 1
                self.edges[p] = es, next((d for d, _ in usual.most_common() if d > latefig.IN), 0)
        return self.edges[p]

    def inset(self, a, z):
        """lib/latefig.py's inset for the last lines of block a and the first ones of block z."""
        at = []
        for b, p in ((a, a['pages'][-1]), (z, z['pages'][0])):
            e, ls = self.edge(p), self.lines(p, b['el'])
            at.append(latefig.set_in(ls, e[0], len(b['pages']) == 1) if e and ls else None)
        return latefig.inset(*at, usual=(self.edge(a['pages'][-1]) or (0, 0))[1])

    def pp(self, n):
        if n.objgen not in self.pages:
            self.pages[n.objgen] = sorted(pages_of(self.run, n, self.run.eff_pg.get(n.objgen)) - {None})
        return self.pages[n.objgen]

    def kind(self, n):
        if n.objgen not in self.kinds:
            self.kinds[n.objgen] = fig_kind(self.run, n)
        return self.kinds[n.objgen]

    def text(self, b):
        """A block's words. A list has one line for each of its items (latefig.landing asks whether the last one is whole)."""
        if b['id'] not in self.texts:
            self.texts[b['id']] = (
                '\n'.join(elem_text(self.run, k).strip() for k in kids(self.run, b['el']) if is_elem(self.run, k))
                if b['list']
                else elem_text(self.run, b['el'])
            )
        return self.texts[b['id']]

    def what(self, n, rm):
        """None for a section, else what a block's own tag says. Kept by read(): a move changes only the two tags it names there."""
        if _boxes(self.run, n):
            return None
        h, seen = S(n), set()
        while h in rm and h not in seen:
            seen.add(h)
            h = rm[h]
        m = mapped(self.run, S(n))
        f = (
            m in ('Figure', 'Table', 'Caption')
            or _figure_div(self.run, n)
            or m == 'P'
            and _holds(self.run, n, ('Table',))
        )
        return {
            'pages': self.pp(n),
            'kind': 'fig' if f else 'cap' if left_a_table(self.run, n) else 'text',
            'heading': bool(re.fullmatch(r'H[1-6]?|Title', h)),
            'list': m in ('L', 'TOC', 'Index'),
            'style': S(n),
        }

    def read(self, *changed):
        for c in changed:  # what is kept of the two tags and of the sections around them is read again
            while is_elem(self.run, c) and c.objgen != (0, 0):
                for d in (self.kept, self.pages, self.kinds):
                    d.pop(c.objgen, None)
                if same(c, self.run.DOC) or '/P' not in c:
                    break
                c = c.P
        # the role map as it is now: mapped() doesn't know the styles the AI made headings
        self.blocks, stack, rm = ([], [(self.run.DOC, None, ())], _rm(self.run))
        while stack:
            n, par, path = stack.pop()
            i = getattr(n, 'objgen', None)
            if i not in self.kept or i == (0, 0):
                if not is_elem(self.run, n):
                    continue
                self.kept[i] = self.what(n, rm)
            w = self.kept[i]
            if w is None:
                stack += [(k, n, path + (i,)) for k in reversed(kids(self.run, n))]
            else:
                self.blocks.append({'id': i, 'el': n, 'par': par, 'path': path, 'at': len(self.blocks), **w})
        for i, b in enumerate(self.blocks):  # a paragraph beside a figure that begins "Figure 3" is its caption
            if (
                b['kind'] == 'text'
                and any(
                    0 <= j < len(self.blocks)
                    and self.blocks[j]['kind'] == 'fig'
                    and self.blocks[j]['par'].objgen == b['par'].objgen
                    for j in (i - 1, i + 1)
                )
                and latefig.named(self.text(b))
            ):
                b['kind'] = 'cap'


def figure_units(run: ApplyRun, F):
    """The figures, tables and captions that may be read away from their page, in reading order: (tag, its parent, kind). A section of
    at most latefig.SMALL pages with nothing else in it, whole; its one tag when it holds only that; or a figure that stands alone."""
    out, stack = [], [(run.DOC, None)]
    while stack:
        n, par = stack.pop()
        if not is_elem(run, n):
            continue
        if (
            _boxes(run, n)
            and par is not None
            and F.pp(n)
            and F.pp(n)[-1] - F.pp(n)[0] < latefig.SMALL
            and F.kind(n) in ('fig', 'cap')
        ):
            while _boxes(run, n) and len(kids(run, n)) == 1:
                n, par = kids(run, n)[0], n
            out.append((n, par, F.kind(n)))
        elif _boxes(run, n):
            for k in reversed(kids(run, n)):
                stack.append((k, n))
        elif S(n) == 'Div' and any(is_elem(run, k) and S(k) == 'Figure' for k in kids(run, n)):
            out.append((n, par, 'fig'))  # as before: with other text too
        elif (
            F.pp(n)
            and F.pp(n)[-1] - F.pp(n)[0] < latefig.SMALL
            and (mapped(run, S(n)) in latefig.FIGURES or _figure_div(run, n) or _holds(run, n, ('Table',)))
            and F.kind(n) == 'fig'
        ):
            out.append((n, par, 'fig'))
    return out


def own_captions(run: ApplyRun, F, U):
    """The captions that stand directly beside the lone figures of U, or beside such a caption: (tag, its parent, 'own')."""
    have, out = {n.objgen for n, *_ in U}, []
    for n, par, kd in U:
        if kd != 'fig' or _boxes(run, n) or not F.pp(n):
            continue
        ks = kids(run, par)
        i = next((x for x, k in enumerate(ks) if same(k, n)), None)
        for by in (1, -1):
            j = i + by
            while 0 <= j < len(ks) and is_elem(run, ks[j]) and F.pp(ks[j])[:1] == F.pp(n)[:1]:
                k = ks[j]
                j += by
                if k.objgen in have or left_a_table(run, k):
                    continue  # what left the table comes along by itself (bring_what_left)
                if _boxes(run, k) or mapped(run, S(k)) != 'Caption' and not latefig.named(elem_text(run, k)):
                    break
                have.add(k.objgen)
                out.append((k, par, 'own'))
    return out


def _inside(F, n):
    return [b for b in F.blocks if b['id'] == n.objgen or n.objgen in b['path']]


def page_text_beside(F, n, par):
    """The text read just before or just after a figure, in the same section, is of the figure's own page."""
    ids = [b['id'] for b in _inside(F, n)]
    row = [
        b
        for b in F.blocks
        if b['path'] and b['path'][-1] == par.objgen and b['pages'] and (b['kind'] == 'text' or b['id'] in ids)
    ]
    at = [i for i, b in enumerate(row) if b['id'] in ids]
    return bool(at) and any(0 <= i < len(row) and F.pp(n)[0] in row[i]['pages'] for i in (at[0] - 1, at[-1] + 1))


CHAPTER_OVER = (
    'the text of its chapter ends near its page, and only a figure read after later text of its own chapter is moved'
)


def read_past(run: ApplyRun, F: Any, n: pikepdf.Dictionary) -> int | None:
    """The last page of the text read between a figure's own section and the figure, or None: a figure of a chapter's last pages, read after a later
    chapter. Nothing of its own section says that it is late, so figure_place(), asked just before, finds no move."""
    mine = _inside(F, n)
    aside = {block['id'] for block in mine} | run.MOVED_TEXT.keys()
    at = mine[0]['at']
    own = max((block['at'] for block in F.host or () if block['at'] < at), default=None)
    if own is None:
        return None
    between = [
        block
        for block in F.blocks[own + 1 : at]
        if block['kind'] == 'text' and block['pages'] and block['id'] not in aside
    ]
    return max((block['pages'][-1] for block in between), default=None)


def figure_place(run: ApplyRun, F, n):
    """(the block a figure is put after, the last page read before it now, None) or (None, that page, why): lib/latefig.py's rule."""
    mine = _inside(F, n)
    ids = {b['id'] for b in mine} | run.MOVED_TEXT.keys()
    at = mine[0]['at']
    fp = F.pp(n)[0]  # a text a person placed: the figure is placed as if it weren't there
    d, why = latefig.host(F.blocks, fp, ids)
    F.host = d
    now = max(
        (b['pages'][-1] for b in d or F.blocks if b['at'] < at and b['pages'] and b['kind'] == 'text'), default=None
    )
    if d is None:
        return None, now, why
    a, why = latefig.landing(F.blocks, d, fp, F.text, ids, F.inset)
    return a, now, why


def put_after(run: ApplyRun, F, n, par, a, fp):
    """Tag n moved to read after block a, after the figures of its page or an earlier one already there. Sections left empty go."""
    set_kids(run, par, without(kids(run, par), n))
    tp = a['par']
    tk = kids(run, tp)
    j = next(x for x, k in enumerate(tk) if same(k, a['el'])) + 1
    while (
        j < len(tk)
        and is_elem(run, tk[j])
        and F.pp(tk[j])
        and F.pp(tk[j])[0] <= fp
        and (F.kind(tk[j]) != 'text' or _figure_div(run, tk[j]))
    ):
        j += 1
    set_kids(run, tp, tk[:j] + [n] + tk[j:])
    tree_set(run, n, '/P', tp)
    _drop_empty(run, par)
    F.read(par, tp)


def put_first(run: ApplyRun, F, n, par, fp):
    """Tag n moved to the start of the book, with its section when it is alone there, after the figures of an earlier page."""
    while not same(par, run.DOC) and len(kids(run, par)) == 1:
        n, par = par, par.P
    set_kids(run, par, without(kids(run, par), n))
    tk = kids(run, run.DOC)
    j = 0
    while j < len(tk) and is_elem(run, tk[j]) and F.pp(tk[j]) and F.pp(tk[j])[-1] <= fp:
        j += 1
    set_kids(run, run.DOC, tk[:j] + [n] + tk[j:])
    tree_set(run, n, '/P', run.DOC)
    _drop_empty(run, par)
    F.read(par, run.DOC)


def put_beside(run: ApplyRun, F, c, par, n, tp, after):
    """Caption c moved right after its figure n, in tp, or right before it."""
    set_kids(run, par, without(kids(run, par), c))
    tk = kids(run, tp)
    j = next(x for x, k in enumerate(tk) if same(k, n)) + bool(after)
    set_kids(run, tp, tk[:j] + [c] + tk[j:])
    tree_set(run, c, '/P', tp)
    _drop_empty(run, par)
    F.read(par, tp)


def bring_what_left(run: ApplyRun, F, n, par):
    """The headings and paragraphs that left table n in this run and stood beside it in par: beside it again, in the same order."""
    left = run.LEFT_TABLE.get(n.objgen) or {}
    for side, after in (('before', False), ('after', True)):
        ks = [k for k in kids(run, par) if is_elem(run, k) and k.objgen in left.get(side, ())]
        for c in reversed(ks) if after else ks:
            put_beside(run, F, c, par, n, n.P, after)


def _drop_empty(run: ApplyRun, c):
    while _boxes(run, c) and not same(c, run.DOC) and not kids(run, c):
        up = c.P
        set_kids(run, up, without(kids(run, up), c))
        c = up


def _mark(run: ApplyRun, n):
    """The tag a move is known by, for a person's choice to leave it: the first figure, table or caption tag in it, else the tag itself."""
    stack = [n]
    while stack:
        k = stack.pop()
        if mapped(run, S(k)) in ('Figure', 'Table', 'Caption'):
            return k
        stack += [x for x in reversed(kids(run, k)) if is_elem(run, x)]
    return n


def _name(run: ApplyRun, n):
    """What its caption calls a figure or table ("Figure 8.1"), or None."""
    stack = [n]
    while stack:
        k = stack.pop()
        m = mapped(run, S(k))
        t = latefig.label(elem_gaptext(run, k).strip()) if m not in ('Figure', 'Table') and not _boxes(run, k) else None
        if t:
            return t
        stack += [
            x
            for x in reversed(kids(run, k))
            if is_elem(run, x) and mapped(run, S(x)) not in ('TR', 'THead', 'TBody', 'TFoot')
        ]
    # a caption the AI made a heading, beside its table now
    left = run.LEFT_TABLE.get(n.objgen) or {'before': [], 'after': []}
    return (
        next(
            (
                t
                for k in kids(run, n.P)
                if is_elem(run, k) and k.objgen in left['before'] + left['after']
                for t in [_name(run, k)]
                if t
            ),
            None,
        )
        if left['before'] or left['after']
        else None
    )


def _cut(t, end=False, n=60):
    """The first n characters of a text, or its last ones, in whole words."""
    t = ' '.join(t.split())
    if len(t) <= n:
        return t
    return '…' + t[-n:].split(' ', 1)[-1] if end else t[:n].rsplit(' ', 1)[0] + '…'


def _drawn_box(run: ApplyRun, el, p):
    """box_of with the lines and shapes of a drawing: a map or a chart is often nothing else."""
    rs = {(sk, m) for q, sk, m in desc_runs(run, el, run.eff_pg.get(el.objgen)) if q == p}
    b = [box_of(run, el, p)]
    with pdfplumber.open(run.READ, pages=[p]) as one:  # PL keeps no lines or shapes
        pg = one.pages[0]
        b += [
            (o['x0'], o['top'], o['x1'], o['bottom'])
            for o in pg.rects + pg.lines + pg.curves
            if (o.get('mcs'), o.get('mcid')) in rs
        ]
    b = [x for x in b if x]
    return (min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)) if b else None


def _printed_beside(run: ApplyRun, c, els, p):
    """Note c is printed directly above or below one of the tags els on page p: at most three of its lines away, and over or under it."""
    b = box_of(run, c, p)
    size = max(
        (x['size'] for r in desc_runs(run, c, run.eff_pg.get(c.objgen)) if r[0] == p for x in run.RI.chars_at(*r)),
        default=0,
    )
    for e in els:
        f = _drawn_box(run, e, p)
        if (
            b
            and f
            and min(b[2], f[2]) > max(b[0], f[0])
            and max(b[1] - f[3], f[1] - b[3]) <= 3.6 * size
            and (b[1] >= f[3] - size or b[3] <= f[1] + size)
        ):
            return True
    return False


# ---- #227 (row 14): text that is read far after its page, and the place a person gives it (lib/latetext.py has the rules)
class _Late:
    """The reading order as lib/latetext.py's blocks, and what it asks of a tag. A caption, or a paragraph that only holds a figure's words, is no text
    of its own: the figure step places it."""

    def __init__(self, run: ApplyRun):
        self.run = run
        reindex(self.run)
        self.F = Flow(self.run)
        self.kept = {}
        self.read()

    def read(self):
        self.blocks = [
            {
                **b,
                'kind': 'cap' if b['kind'] == 'text' and self.F.kind(b['el']) != 'text' else b['kind'],
                'note': mapped(self.run, S(b['el'])) == 'Note',
            }
            for b in self.F.blocks
        ]
        self.by = {b['id']: b for b in self.blocks}
        self.tags = {b['id']: b['el'] for b in self.blocks}
        # and the sections around them: a tag that stands in a list, a table or a note is none of these
        for b in self.blocks:
            n = b['par']
            while is_elem(self.run, n) and n.objgen not in self.tags and not same(n, self.run.DOC):
                self.tags[n.objgen] = n
                n = n.P

    def text(self, b):
        return self.F.text(b)

    def words(self, el):
        return ''.join(
            c['text']
            for r in desc_runs(self.run, el, self.run.eff_pg.get(el.objgen))
            if r[0]
            for c in self.run.RI.chars_at(*r)
        )

    def ref(self, el):
        """lib/latetext.py's ref of a tag. Kept: a move changes neither its words nor its place on the page."""
        og = el.objgen
        if og not in self.kept:
            ps = self.F.pp(el)
            b = box_of(self.run, el, ps[0]) if ps else None
            self.kept[og] = {
                **latetext.ref(
                    S(el),
                    ps[0] if ps else None,
                    b and b[1],
                    self.words(el),
                    f'{og[0]} {og[1]}' if og in self.run.INPUT_TAGS else None,
                ),
                'text': latetext.cut(
                    elem_gaptext(self.run, el)
                    if not _boxes(self.run, el)
                    else ' '.join(elem_gaptext(self.run, b_['el']) for b_ in _inside(self.F, el))
                ),
            }
        return self.kept[og]

    def find(self, r):
        """The one tag a ref names, a block of text or a section with a page. None: it is gone, changed, or inside a list, a table or a note."""
        if r.get('obj'):
            els = [e for og, e in self.tags.items() if og in self.run.INPUT_TAGS and f'{og[0]} {og[1]}' == r['obj']]
        else:
            els = [
                e
                for og, e in self.tags.items()
                if og not in self.run.INPUT_TAGS and S(e) == r['type'] and self.F.pp(e)[:1] == [r['page']]
            ]
        i = latetext.found(r, [self.ref(e) for e in els])
        return None if i is None else els[i]


def _late_offers(run: ApplyRun):
    """The texts read too late, with the places a person can choose from (written into the log, for the review page)."""
    T = _Late(run)
    out = []
    got = latetext.late(T.blocks)
    away = {b['id'] for g, _ in got for b in g}
    for g, reach in got:
        tops = [t for t, _ in latetext.whole(T.blocks, g)]
        parts = _side_by_side(run, [T.tags[t] for t in tops])
        for els in parts:
            mine = {b['id'] for e in els for b in _inside(T.F, e)}
            bs = [b for b in T.blocks if b['id'] in mine and b['pages']]
            tx = [b for b in bs if b['kind'] == 'text']
            if not tx:
                continue
            p = min(b['pages'][0] for b in bs)
            say = tx[0]
            box = box_of_all(run, els, p)
            sp = latetext.spots(T.blocks, mine, p, T.text, away)
            at = latetext.nearest(sp, box, [box_of(run, b['el'], p) if p in b['pages'] else None for _, b in sp])
            places = []
            for i, (side, b) in enumerate(sp):
                n = _outermost(run, b['el'], b['par'], side)
                t = elem_gaptext(run, b['el'])
                m = mapped(run, S(b['el']))
                places.append(
                    {
                        'id': f'p{i + 1}',
                        'side': side,
                        'page': b['pages'][-1 if side == 'after' else 0],
                        'kind': 'heading'
                        if b['heading']
                        else 'table'
                        if m == 'Table' or b['kind'] == 'fig' and _holds(run, b['el'], ('Table',))
                        else {'fig': 'figure', 'cap': 'caption'}.get(b['kind'], 'text'),
                        'words': latetext.cut(t, 60, side == 'after' and not b['heading']),
                        'next_to': T.ref(n),
                    }
                )
            r = [T.ref(e) for e in els]
            id_ = f'{r[0]["page"]}-{r[0]["sum"]}'
            same_ = sum(x['id'].startswith(id_) for x in out)  # the same words twice on a page: two texts
            out.append(
                {
                    'id': f'{id_}-{same_ + 1}' if same_ else id_,
                    'page': p,
                    'label': run.labels.get(p),
                    'after_page': reach,
                    'text': latetext.cut(T.text(say)),
                    'ends': latetext.cut(T.text(tx[-1]), 60, True) if len(tx) > 1 else None,
                    'paragraphs': len(tx),
                    'tags': r,
                    'box': [round(x, 1) for x in box] if box else None,
                    'places': places,
                    'suggested': places[at]['id'] if at is not None else None,
                }
            )
    return out


def _side_by_side(run: ApplyRun, els):
    """These tags as groups that stand next to each other in one section (an empty tag between two of them is no gap)."""
    out = []
    for e in els:
        if out and same(out[-1][-1].P, e.P):
            ks = kids(run, e.P)
            a, z = (next(i for i, k in enumerate(ks) if same(k, x)) for x in (out[-1][-1], e))
            if all(is_elem(run, k) and not pp(run, k) for k in ks[min(a, z) + 1 : max(a, z)]):
                out[-1].append(e)
                continue
        out.append([e])
    return out


def _outermost(run: ApplyRun, el, par, side):
    """The tag a text is placed beside: the Div that el ends (or begins), when it stands in one, so that no text goes into the Divs of a table's cells."""
    while (
        'Div' in (S(par), mapped(run, S(par)))
        and not same(par, run.DOC)
        and _boxes(run, par)
        and same([k for k in kids(run, par) if not is_elem(run, k) or pp(run, k)][-1 if side == 'after' else 0], el)
    ):
        el, par = par, par.P
    return el


def _lang_above(run: ApplyRun, el):
    while is_elem(run, el) and '/Lang' not in el and el.objgen in run.parent_of:
        el = run.parent_of[el.objgen]
    return str(el.Lang) if is_elem(run, el) and '/Lang' in el else str(run.pdf.Root.get('/Lang', ''))


def op_move_text(run: ApplyRun, spec):
    """#227 (row 14): each text that a person gave a place (work order key move_text) is read there: one tag, or tags that stand next to each other, whole
    and in their order. Everything is asked before anything is written; one that can't be moved stays as it is and is listed. After the section moves,
    so that a section's move takes no text back, and before the figure step, which may put a figure of the page beside it."""
    with kids_kept(run):
        # for the review page, before the moves: the same offers whatever the person chose. In both kinds of
        # trial run, and in a run's own apply, which review/core.py's keep_trial() takes for one
        run.log[latetext.LOG] = _late_offers(run)
        good, bad = latetext.asked({latetext.KEY: spec})
        for m in bad:
            reject(run, 'move_text', 'the entry is not a choice from the review page')
        if not good:
            return
        T = _Late(run)
        todo, taken = [], set()
        for m in good:
            why, els = None, [T.find(r) for r in m['tags']]
            n = T.find(m['to']['next_to'])
            mine = {b['id'] for e in els if e is not None for b in _inside(T.F, e)}
            # there, but in a list, a table or a note
            held = lambda r: any(
                f'{og[0]} {og[1]}' == r.get('obj') for og in run.eff_pg if og in run.INPUT_TAGS and og not in T.tags
            )
            if None in els or not mine:
                why = latetext.INSIDE if any(e is None and held(r) for e, r in zip(els, m['tags'])) else latetext.GONE
            elif n is None:
                why = latetext.PLACE_INSIDE if held(m['to']['next_to']) else latetext.NO_PLACE
            elif len(_side_by_side(run, els)) != 1:
                why = latetext.APART
            elif not all(_boxes(run, e.P) for e in (*els, n)) or any(e.objgen in run.IN_TABLE for e in els):
                why = latetext.INSIDE
            elif mine & taken:
                why = latetext.TWICE
            elif {b['id'] for b in _inside(T.F, n)} & mine:
                why = latetext.SELF
            if why:
                reject(run, f'move_text PDF {m["page"]}', why)
                continue
            taken |= mine
            todo.append((m, els, n, mine))
        for x in list(todo):
            m, els, n, mine = x
            at = _inside(T.F, n)
            i = at[-1]['at'] + 1 if m['to']['side'] == 'after' else at[0]['at']
            read = lambda bs: next((b for b in bs if b['kind'] == 'text' and b['pages'] and b['id'] not in taken), None)
            why = (
                latetext.BOTH
                if {b['id'] for b in at} & taken
                else latetext.SENTENCE
                if latetext.in_sentence(read(reversed(T.blocks[:i])), read(T.blocks[i:]), T.text)
                else None
            )
            if why:
                reject(run, f'move_text PDF {m["page"]}', why)
                todo.remove(x)
        put = {}  # the last text put after a tag: the next one for the same place is read after it
        for m, els, n, mine in sorted(todo, key=lambda x: min(T.by[i]['at'] for i in x[3])):
            par, tp, side = els[0].P, n.P, m['to']['side']
            was = max(
                (
                    b['pages'][-1]
                    for b in T.blocks[: min(T.by[i]['at'] for i in mine)]
                    if b['pages'] and b['kind'] == 'text' and b['id'] not in mine
                ),
                default=None,
            )
            for e in els:  # its page and its language may come from the section it leaves
                epg, la = run.eff_pg.get(e.objgen), _lang_above(run, e)
                if '/Pg' not in e and epg:
                    tree_set(run, e, '/Pg', run.pages[epg - 1].obj)
                if '/Lang' not in e and la != _lang_above(run, tp):
                    e.Lang = pikepdf.String(la)
            ids = {e.objgen for e in els}
            set_kids(run, par, [k for k in kids(run, par) if not (is_elem(run, k) and k.objgen in ids)])
            ks = kids(run, tp)
            j = next(i for i, k in enumerate(ks) if same(k, put.get((n.objgen, side), n))) + (side == 'after')
            set_kids(run, tp, ks[:j] + els + ks[j:])
            for e in els:
                tree_set(run, e, '/P', tp)
            if side == 'after':
                put[(n.objgen, side)] = els[-1]
            _drop_empty(run, par)
            T.F.read(par, tp)
            reindex(run)
            for e in els:
                run.PLACED.add(e.objgen)
                run.MOVED_TEXT.update({b['id']: b['el'] for b in _inside(T.F, e)})
            ok(run, 'order: text moved to the place a person chose')
            r = m['to']['next_to']
            run.log.setdefault(latetext.DONE, []).append(
                {
                    'id': m.get('id'),
                    'page': m['page'],
                    'label': run.labels.get(m['page']),
                    'text': m.get('text') or els and T.ref(els[0])['text'],
                    'tags': len(els),
                    'was_after_page': was,
                    'side': side,
                    'next_to': {
                        'page': T.F.pp(n)[-1 if side == 'after' else 0],
                        'text': latetext.cut(r.get('text') or ''),
                        'type': S(n),
                    },
                    'by': m['by'],
                    **{k: m[k] for k in ('on', 'session') if m.get(k)},
                    '_els': els,
                    '_n': n,
                }
            )


def _check_text_moves(run: ApplyRun):
    """After the figure step: each moved text still stands next to the tag the person chose, with nothing but figures, tables, captions and other moved text
    between them. The marked text it is read next to, of any type, is written into the log, for verify.py to find again in the finished PDF."""
    # tags: out of the log before anything can fail
    ms = [(m, m.pop('_els'), m.pop('_n')) for m in run.log.get(latetext.DONE) or [] if '_els' in m]
    if not ms:
        return
    T = _Late(run)

    def areas(b):
        out = []
        for p, sk, k in desc_runs(run, b['el'], run.eff_pg.get(b['id'])):
            cs = run.RI.chars_at(p, sk, k) if p else []
            if any(c['text'].strip() for c in cs):
                out.append(
                    [
                        p,
                        *(
                            round(f(c[k_] for c in cs), 1)
                            for f, k_ in ((min, 'x0'), (min, 'top'), (max, 'x1'), (max, 'bottom'))
                        ),
                    ]
                )
        return out

    for m, els, n in ms:
        after = m['side'] == 'after'
        mine = {b['id'] for e in els for b in _inside(T.F, e)}
        own = [b for b in T.blocks if b['id'] in mine]
        at = [i for i, b in enumerate(T.blocks) if b['id'] in mine]
        to = [b['at'] for b in _inside(T.F, n)]
        gap = T.blocks[to[-1] + 1 : at[0]] if after else T.blocks[at[-1] + 1 : to[0]]
        if (
            not at
            or not to
            or (to[-1] > at[0] if after else at[-1] > to[0])
            or any(b['kind'] == 'text' and b['pages'] and b['id'] not in run.MOVED_TEXT for b in gap)
        ):
            reject(
                run,
                f'move_text PDF {m["page"]}',
                'after the later steps it was not next to the text that the person chose',
            )
            continue
        near = next(
            (
                b
                for b in (reversed(T.blocks) if after else T.blocks)
                if b['id'] not in run.MOVED_TEXT and areas(b) and (b['at'] < at[0] if after else b['at'] > at[-1])
            ),
            None,
        )
        between = [
            {
                'kind': 'table'
                if mapped(run, S(b['el'])) == 'Table' or _holds(run, b['el'], ('Table',))
                else 'caption'
                if b['kind'] == 'cap'
                else 'figure',
                'pages': b['pages'],
            }
            for b in gap
            if b['pages'] and b['id'] not in run.MOVED_TEXT
        ]
        others = [
            o['page']
            for o, es, _n in ms
            if o is not m and {b['id'] for e in es for b in _inside(T.F, e)} & {b['id'] for b in gap}
        ]
        if between or others:
            # for the report: what is read between the two
            m['between'] = between + [{'kind': 'moved text', 'pages': [p]} for p in others]
        m['check'] = {
            'side': m['side'],
            'mine': [a for b in own for a in areas(b)],
            'beside': near and areas(near)[-1 if after else 0],
        }


def op_fix_figure_order(run: ApplyRun, _spec):
    """Figures and tables read away from their page go back to it (lib/latefig.py says where, or why not), but for the ones a person
    left where they are (work order key figures_stay). The step before this rule took the last block before the first one of a later
    page, whatever section it stood in: still used for a figure's Div when the rule finds no section for its page."""
    with kids_kept(run):
        F = Flow(run)
        U = figure_units(run, F)
        gone, moved, stay = set(), [], {}
        first = lambda n: min((b['at'] for b in _inside(F, n)), default=0)
        if own := own_captions(run, F, U):
            U = sorted(U + own, key=lambda u: first(u[0]))
        ends = [[f([b['at'] for b in _inside(F, n)], default=0) for f in (min, max)] for n, *_ in U]

        def touch(i, j):
            # as the book was read before any move
            return not any(b['kind'] == 'text' for b in F0[ends[min(i, j)][1] + 1 : ends[max(i, j)][0]])

        F0 = F.blocks
        of, row_ = {}, []  # {a caption: its figure}, in each row of figures and captions of one page
        what = (
            lambda i: 'fig'
            if U[i][2] == 'fig'
            else 'cap'
            if latefig.label(_own_text(run, U[i][0]).strip())
            or not latefig.named(_own_text(run, U[i][0]))
            and mapped(run, S(_mark(run, U[i][0]))) == 'Caption'
            else 'note'
        )
        for i in range(len(U) + 1):
            if row_ and (i == len(U) or F.pp(U[i][0])[:1] != F.pp(U[i - 1][0])[:1] or not touch(i - 1, i)):
                of.update({row_[c]: row_[f] for c, f in latefig.pairs([what(x) for x in row_]).items()})
                row_ = []
            row_.append(i)
        shown, refused, chosen_ = latefig.review(run.wo)
        seen = None if shown is None else set()
        # the moves the review page listed: by their tags, else by the page when it has no more units than
        # rows left
        if shown:
            by = {}
            for i, (n, _, kd) in enumerate(U):
                if kd != 'own' and F.pp(n):
                    by.setdefault(F.pp(n)[0], []).append(i)
            for p, us in by.items():
                rows = [r['obj'] for r in shown if r['page'] == p]
                hit = [i for i in us if '%d %d' % _mark(run, U[i][0]).objgen in rows]
                rest = [i for i in us if i not in hit and U[i][2] == 'fig']
                seen.update(hit)
                seen.update(rest if len(rest) <= len(rows) - len(hit) else [])
                if seen & set(us):
                    seen.update(i for i in us if U[i][2] == 'cap')  # a caption goes with the figure of its page
        for r in latefig.stays(run.wo):  # by its tag, else the one figure of that page
            on = [i for i, (n, _, kd) in enumerate(U) if kd != 'own' and F.pp(n)[:1] == [r['page']]]
            it = [i for i in on if '%d %d' % _mark(run, U[i][0]).objgen == r['obj']] or on
            if len(it) == 1:
                stay[it[0]] = r
            else:
                reject(run, f'figures_stay PDF {r["page"]}', 'the figure to leave where it is was not found')

        def left(i, fp, was):
            # after a review, only what its page listed is moved: any other one stays, and the report
            # names it
            if i not in stay:
                if seen is not None and i in seen:
                    return False
                r, own_ = (
                    next((x for x in xs if x['pages'][0] <= fp <= x['pages'][1]), None) for xs in (refused, chosen_)
                )
                if r is None and own_ is None and seen is None:
                    return False
                run.log.setdefault('figures_left', []).append(
                    {
                        'page': fp,
                        'label': run.labels.get(fp),
                        'after_page': was,
                        'name': _name(run, U[i][0]),
                        'reviewed': True,
                        **({'refused': True, 'by': r.get('by'), 'session': r.get('session')} if r else {}),
                        'why': 'its move was rejected'
                        if r
                        else 'it could not be moved to the place that a person chose'
                        if own_
                        else 'the review page did not list it, because another decision changed it',
                    }
                )
                return True
            run.log.setdefault('figures_kept', []).append(
                {
                    'page': fp,
                    'label': run.labels.get(fp),
                    'after_page': was,
                    'name': _name(run, U[i][0]),
                    'by': stay[i].get('by'),
                    'session': stay[i].get('session'),
                }
            )
            return True

        def note_move(n, row):
            moved.append((n, row))
            run.log.setdefault('figure_moves', []).append(row)

        for i, (n, par, kd) in enumerate(U):
            if kd != 'fig' or not F.pp(n):
                continue
            fp = F.pp(n)[0]
            at = _inside(F, n)[0]['at']
            old = S(n) == 'Div'
            prev = next((b['pages'] for b in reversed(F.blocks[:at]) if b['pages']), [fp])
            was = prev[-1]
            a, now, why = figure_place(run, F, n)
            late = now is not None and now > fp + 1
            if run.PLACED & {o for b in _inside(F, n) for o in b['path'] + (b['id'],)}:
                continue
            if not (late or old and was > fp + 1):
                past = read_past(run, F, n)
                if past and past > fp + 1 and not (i in stay and left(i, fp, past)):
                    why_left = (
                        'it stands beside other text of its page' if page_text_beside(F, n, par) else CHAPTER_OVER
                    )
                    run.log.setdefault('figures_left', []).append(
                        {'page': fp, 'label': run.labels.get(fp), 'after_page': past, 'why': why_left}
                    )
                continue
            if page_text_beside(F, n, par):  # a boxed text with its own figure: the two stay together
                if late:
                    run.log.setdefault('figures_left', []).append(
                        {
                            'page': fp,
                            'label': run.labels.get(fp),
                            'after_page': max(was, now),
                            'why': 'it stands beside other text of its page',
                        }
                    )
                continue
            if (
                a is not None
                and at
                and not any(b['kind'] == 'text' for b in F.blocks[min(a['at'], at) + 1 : max(a['at'], at)])
                and a['at'] < at
            ):
                continue  # it stands there now
            how = None
            # a cover: no text on or before its page
            if (
                a is None
                and late
                and not any(b['pages'] and b['pages'][0] <= fp for b in F.blocks if b['kind'] != 'fig')
            ):
                if left(i, fp, max(was, now)):
                    continue
                put_first(run, F, n, par, fp)
                bring_what_left(run, F, n, par)
                ok(run, 'order: figure moved to its page')
                note_move(
                    n,
                    {
                        'page': fp,
                        'label': run.labels.get(fp),
                        'was_after_page': max(was, now),
                        'now_after_page': None,
                        'first': True,
                    },
                )
                continue
            if a is None and old and was > fp + 1:
                for b in F.blocks:
                    if b['id'] == n.objgen or not b['pages']:
                        continue
                    if b['pages'][0] <= fp and b['kind'] != 'fig':
                        a = b
                    if b['pages'][0] > fp:
                        break
                how = why
            if a is None:
                if late:
                    run.log.setdefault('figures_left', []).append(
                        {'page': fp, 'label': run.labels.get(fp), 'after_page': max(was, now or 0), 'why': why}
                    )
                if old and was > fp + 1:
                    reject(run, f'figure order {PG(run, fp)}', 'no target block')
                continue
            row = {
                'page': fp,
                'label': run.labels.get(fp),
                'was_after_page': max(was, now or 0) if late else was,
                'now_after_page': a['pages'][-1],
                **(
                    {'table': True}
                    if mapped(run, S(n)) == 'Table' or not _holds(run, n, ('Figure',)) and mapped(run, S(n)) != 'Figure'
                    else {}
                ),
                **({'as_before': how} if how else {}),
            }
            if left(i, fp, row['was_after_page']):
                continue
            put_after(run, F, n, par, a, fp)
            bring_what_left(run, F, n, par)
            ok(run, 'order: figure moved to its page')
            mine = [j for j in of if of[j] == i and j not in gone]
            # its own captions, read right beside it
            for j in [j for j in mine if j < i] + [j for j in reversed(mine) if j > i]:
                if not latefig.note(_own_text(run, U[j][0])) or _printed_beside(run, U[j][0], [n], fp):
                    put_beside(run, F, *U[j][:2], n, a['par'], j > i)
                    gone.add(j)
                    row['caption'] = True
                    row.setdefault('name', _name(run, U[j][0]))
            note_move(n, row)
        # a caption, or the note printed under one, still read far away: to the one figure of its page
        for j, (c, par, kd) in enumerate(U):
            if kd != 'cap' or j in gone or not F.pp(c) or not latefig.named(_own_text(run, c)):
                continue
            p, at = F.pp(c)[0], _inside(F, c)[0]['at']
            before = [b for b in F.blocks[:at] if b['pages']]
            figs = [
                b for b in F.blocks if b['kind'] == 'fig' and mapped(run, S(b['el'])) != 'Caption' and p in b['pages']
            ]
            if len(figs) != 1 or figs[0]['at'] > at or before[-1]['pages'][-1] <= p + 1:
                continue
            to = figs[0]
            tk = kids(run, to['par'])
            i = i0 = next(x for x, k in enumerate(tk) if same(k, to['el']))
            while i + 1 < len(tk) and is_elem(run, tk[i + 1]) and F.kind(tk[i + 1]) == 'cap' and p in F.pp(tk[i + 1]):
                i += 1
            if latefig.note(_own_text(run, c)) and not _printed_beside(run, c, tk[i0 : i + 1], p):
                continue  # the note of an index, with an ornament on its page
            if left(j, p, before[-1]['pages'][-1]):
                continue
            put_beside(run, F, c, par, tk[i], to['par'], True)
            ok(run, 'order: caption moved to its figure')
            note_move(
                c,
                {
                    'page': p,
                    'label': run.labels.get(p),
                    'was_after_page': before[-1]['pages'][-1],
                    'now_after_page': p,
                    'alone': True,
                    **({'note': True} if latefig.note(_own_text(run, c)) else {}),
                },
            )
        for n, row in moved:  # for the review page, once every figure stands where it is read
            mine = _inside(F, n)
            row['obj'] = '%d %d' % _mark(run, n).objgen
            row['name'] = row.get('name') or _name(run, n)
            y = next((b for b in reversed(F.blocks[: mine[0]['at']]) if b['kind'] == 'text' and b['pages']), None)
            z = next((b for b in F.blocks[mine[-1]['at'] + 1 :] if b['kind'] == 'text' and b['pages']), None)
            h = next(
                (b for b in reversed(F.blocks[: mine[0]['at']]) if b['heading'] and not left_a_table(run, b['el'])),
                None,
            )
            row.update(
                after=_cut(elem_gaptext(run, y['el']), True) if y else None,
                before=_cut(elem_gaptext(run, z['el'])) if z else None,
                under=_cut(elem_gaptext(run, h['el']), n=80) if h else None,
            )
