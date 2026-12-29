"""hiddenlines.py: lines of the text that the auto-tagger hid from screen readers by mistake (#227, checklist 4.2, 4.3 and 5.5). Local, no model.

The auto-tagger marks a line as decoration when it takes it for a running head or foot: the same words at the same height on pages near
each other. A photo credit repeated on two facing pages, or the labels of a map printed twice, are taken for one too, and nothing says so.
intake.py therefore looks at every line the tagger hid, and gives a line that stands alone its tag back.

    find(path, own)               -> {'lines', 'crowded', 'own'}: the hidden lines that are no running head or foot (own: the PDF before tagging)
    restore(path, dst, lines)     -> writes dst: path with those lines tagged; [what was done], and sets 'why' on a line it leaves
    restore_open(pdf, path, lines, set_key) -> the same in a PDF that is open, for lib/restoreline.py
    right(path, dst, done)        -> what is wrong in dst beside path, or None: the reading order, the tag-tree index, the text read aloud
    flags(record)                 -> what intake.md and the report say about it: [(what, why, pages, check)]

A hidden line is looked at when it stands outside the margins (lib/bands.py) and is no running head or foot: a line at a height where lines
are hidden on HEADS pages or more, with a page number at one end or words hidden on WORDS pages or more. Pages where the words are much
smaller don't count: a part's title is repeated in the running heads of its pages. Up to ALONE such lines on a page
are given back; more of them are a map or a diagram, whose labels only a person can judge, so the page is listed. A line that may still be
a running head is listed too, never given back, unless a hidden page number stands beside it: then it is one. A single letter (a stray mark
that OCR read as one) stays in intake.json only. A line that was passed over because of its height, but looks like no running head, is listed
too (_no_heads). The number at the end of "APPENDIX 1" is no page number: such a label is given back when it is much larger than the running
heads, wherever it stands, and listed when a running head stands nearer the edge (_labels).

A line that directly follows a paragraph (one line below it, at the same left edge) goes into that paragraph's tag, at its place there; any
other becomes a paragraph of its own after what stands above it, or, on a page where nothing else is read, between the pages around it. Each
hidden piece of the line gets the next free number of its own stream (the page's or the form's), with its entry in the tag-tree index.
Nothing that is drawn changes.
"""

import collections, contextlib, os, re, tempfile
from collections.abc import Callable
import pikepdf
from lib import plumb_fix  # noqa: F401  (patches pdfplumber; import before it)
import pdfplumber
import pypdfium2 as pdfium
from lib import bandlines, bands, colorder, pagework, pdfium_fix, plpages, reread, strays, tagfix  # noqa: F401

HEADS = 5  # lines hidden at one height (within bandlines.HEIGHT) on this many pages may be running heads or feet
ALONE = 2  # hidden lines on a page that may be given back; more of them are listed
WORDS = 3  # the same words hidden on this many pages may be a running head
LARGER = 1.5  # a line this many times as large as the same words on another page is no running head like them
SHARE = 0.25  # of the pages: numbers that rise with them on so many are page numbers, also in a book with no others to compare them with
LETTERS = 3  # letters a line needs to be told from a stray mark
SECOND = 2.2  # times its height: a line this far below a running head is not the head's second line
APART = 3  # em: a wider space parts two columns, so a line hidden beside other text is found too
STEP, EDGE = (
    1.6,
    4,
)  # a line directly follows another: at most so many times the type size lower, its left edge within EDGE pt
INK = 48  # gray levels between the darkest and the lightest point of a line that can be seen
BASE = 10**6  # numbers for the hidden pieces in the temporary copy, far above any the tagger gives
JOIN = ('/P', '/Caption', '/Note', '/LBody', '/BlockQuote')  # tags a line can go on in
GOES_ON_IN = ('/P', '/Caption', '/LBody', '/BlockQuote')  # those of them that are paragraphs (plain_paragraph())
DEEP = 200  # tags above a tag that are looked at, against a tag tree that runs in a circle
TEXT_ONLY = {
    'BT',
    'ET',
    'Tf',
    'Td',
    'TD',
    'Tm',
    'T*',
    'Tc',
    'Tw',
    'Tz',
    'TL',
    'Ts',
    'Tr',
    'Tj',
    'TJ',
    "'",
    '"',
    'q',
    'Q',
    'cm',
    'gs',
    'w',
    'J',
    'j',
    'd',
    'M',
    'g',
    'G',
    'rg',
    'RG',
    'k',
    'K',
    'cs',
    'CS',
    'sc',
    'SC',
    'scn',
    'SCN',
}  # what a hidden piece of a line may hold
WHY = {
    'number': 'a number at one end may be a page number',
    'words': 'the same words are hidden on other pages too',
    'height': 'running heads stand at this height on other pages',
    'short': 'too short to tell from a stray mark',
    'turned': 'the text is not printed upright',
    'edge': 'it stands near the edge of the page, but it does not look like a running head or a page number',
    'unseen': 'nothing can be seen on the page there',
    'shared': 'the text is part of a drawing used in more than one place',
    'no entry': 'the page has no entry in the tag-tree index',
    'mixed': 'the hidden text cannot be told apart from other content',
    'place': 'its place in the reading order is not clear',
    'check': 'the result did not pass its own check',
    'reused': 'found in an earlier intake used again, whose PDF stays as it is',
}
BACK, TO_CHECK = 'Hidden lines read aloud again', 'Hidden lines to check'
CUT = 80  # letters of a line quoted in a note
GOES_ON = {
    'continued',
    'cont',
    'contd',
}  # a line of nothing else stands at the edge of a table that runs over two pages


# ------------------------------------------------------------------ finding
def _line(cs, page, vis):
    top, bottom = min(c['top'] for c in cs), max(c['bottom'] for c in cs)
    return {
        **bandlines.line(cs, bands.line_text(cs, range(len(cs))), page, top - vis[1]),
        'foot': vis[3] - bottom,
        'top': top,
        'bottom': bottom,
        'x0': min(c['x0'] for c in cs),
        'x1': max(c['x1'] for c in cs),
        'vis': vis,
        'upright': all(c.get('upright', True) is not False for c in cs),
    }


def _seen(g):
    """The characters of a pdfplumber page that stand in its visible area, and that area."""
    v = plpages.visible(g)
    return [
        c
        for c in g.chars
        if c['text'].strip() and v[0] < c['x1'] and c['x0'] < v[2] and v[1] < c['bottom'] and c['top'] < v[3]
    ], v


def _lines(cs, vis, n):
    """The hidden lines among the characters of page n: every character is decoration, and one is a letter or digit. ix: their places among cs."""
    if not any(c.get('tag') == 'Artifact' for c in cs):
        return []
    lines = [
        ix if cs[ix[0]].get('upright', True) is not False else sorted(ix) for ix in bands.char_lines(cs, APART)
    ]  # sideways text in the file's order, which is how it is read
    return [
        {**_line([cs[i] for i in ix], n, vis), 'ix': ix}
        for ix in lines
        if all(cs[i].get('tag') == 'Artifact' for i in ix) and any(cs[i]['text'].isalnum() for i in ix)
    ]


@contextlib.contextmanager
def _hidden_on(path):
    """For lib/pagework.py: the hidden lines of one page. A helper imports this module, and so plumb_fix, before it opens the PDF."""
    with pdfplumber.open(path) as pl:

        def one(n):
            g = pl.pages[n - 1]
            got = _lines(*_seen(g), n)
            g.close()
            return got

        yield one


def hidden(path, pages=None):
    """(every hidden line of these pages, or of all; the number of pages)."""
    with pdfplumber.open(path) as pl:
        count = len(pl.pages)
    return [x for got in pagework.each(_hidden_on, (path,), pages or range(1, count + 1)) for x in got], count


def _at_heads(every, k, among=None):
    """The places in `every` of the lines at a height (k: 'at' from the top, 'foot' from the foot) where lines are hidden on HEADS pages or more.
    among: only these places count as such lines."""
    xs = sorted(range(len(every)), key=lambda i: every[i][k])
    ys = xs if among is None else [i for i in xs if i in among]
    on = collections.Counter()
    a = b = 0
    out = set()
    for i in xs:
        while b < len(ys) and every[ys[b]][k] <= every[i][k] + bandlines.HEIGHT:
            on[every[ys[b]]['page']] += 1
            b += 1
        while a < b and every[ys[a]][k] < every[i][k] - bandlines.HEIGHT:
            p = every[ys[a]]['page']
            on[p] -= 1
            a += 1
            if not on[p]:
                del on[p]
        if len(on) >= HEADS:
            out.add(i)
    return out


def _heads(every, said, pages):
    """(The places in `every` of the running heads and feet, those of the other lines at their heights.) The height alone makes no running head:
    the labels of maps and the credits of photos share heights too. The line also has a page number at one end, or words hidden on WORDS pages."""
    heads, near = set(), set()
    for k in ('at', 'foot'):
        got = {i for i in _at_heads(every, k) if _like_head(every[i], said, pages)}
        heads |= got
        near |= _at_heads(every, k, got)
    return heads, near - heads


def _like_head(x, said, pages):
    """'number' or 'words' (WHY) for a line that has what a running head has, else ''. said: _said()."""
    if _page_number(x, pages):
        return 'number'
    if len(x['letters']) < 2:
        return ''  # one letter is no words: a stray mark, the N of a map

    def alike(ps):
        return {p for p, z in ps.items() if z * LARGER > x['size']}

    on = {x['page']} | alike(said[x['letters']])
    for t, ps in said.items():
        if len(on) >= WORDS:
            return 'words'
        if not ps.keys() <= on and bandlines.same_letters(x['letters'], t):
            on |= alike(ps)
    return 'words' if len(on) >= WORDS else ''


def _said(every):
    """{letters: {page: the largest type size of the hidden lines with them; no limit when a size isn't known}}."""
    said = collections.defaultdict(dict)
    for x in every:
        ps = said[x['letters']]
        ps[x['page']] = max(ps.get(x['page'], 0), x['size'] or float('inf'))
    return said


def _page_number(x, pages):
    """A number at one end that can be a page number: a year at the end of a credit is none."""
    return any(n['end'] and n['value'] <= max(999, 2 * pages) for n in x['numbers'])


def _numbered_head(x, every, pages):
    """A hidden line that holds only a page number stands beside the line."""
    return any(
        y['page'] == x['page']
        and y is not x
        and y['top'] < x['bottom']
        and x['top'] < y['bottom']
        and _page_number(y, pages)
        and sum(any(c.isalnum() for c in t) for t in y['text'].split()) == 1
        for y in every
    )


def find(path, own=None):
    """See the top. lines: each with why ('' to be given back, else a key of WHY); crowded: {page: its number of lines}; own: the pages with
    lines that the PDF itself marks as decoration, which stay so."""
    every, pages = hidden(path)
    by, said = collections.defaultdict(list), _said(every)
    heads, near = _heads(every, said, pages)
    edge = collections.defaultdict(list)
    usual, below = _beside_heads(every, heads, near, pages)
    labels = _labels(every, usual, below, pages)
    for i, x in enumerate(every):
        x['near'], x['label'] = i in near, labels.get(i)
        if x['label'] == '' or x['at'] >= bands.TOP and x['foot'] >= bands.BOTTOM and i not in heads:
            by[x['page']].append(x)
        elif i in labels:
            edge[x['page']].append(x)
    for x in _no_heads(path, every, heads, near, said, pages, usual, below, labels):
        edge[x['page']].append(x)
    out = {'lines': [], 'crowded': {}, 'held': {}, 'own': []}
    if own and (by or edge):
        with pdfplumber.open(own) as pl:
            for n in sorted({*by, *edge}):
                was = [c for c in _seen(pl.pages[n - 1])[0] if c.get('tag') == 'Artifact']
                pl.pages[n - 1].close()
                for of in (by, edge):
                    keep = [
                        x
                        for x in of.get(n, [])
                        if not any(abs(c['top'] - x['top']) < 1 and x['x0'] - 1 <= c['x0'] <= x['x1'] for c in was)
                    ]
                    if len(keep) < len(of.get(n, [])) and n not in out['own']:
                        out['own'].append(n)
                    if n in of:
                        of[n] = keep
    for n, xs in sorted(by.items()):
        if len(xs) > ALONE:
            out['crowded'][n] = len(xs)
            out['held'][n] = xs
            continue
        for x in sorted(xs, key=lambda x: x['top']):
            x['why'] = _doubt(x, said, pages)
            if x['why'] != 'height' or not _numbered_head(x, every, pages):
                out['lines'].append(x)
    for n, xs in sorted(edge.items()):  # listed only: they change nothing for the other lines of the page
        for x in xs:
            x['why'] = 'edge'
        if n in out['held']:
            out['held'][n] = out['held'][n] + xs
        else:
            out['lines'] += xs
    out['lines'].sort(key=lambda x: (x['page'], x['top']))
    _look(path, [x for x in out['lines'] if x['why'] in ('', 'edge')])
    return out


def _tall(x):
    return x['bottom'] - x['top']


def _beside_heads(every, heads, near, pages):
    """(The usual type size of the running heads, of those without a number if there are any, 0 when there are none; a test whether one stands more than a line nearer the edge of a line's page.)"""
    on = collections.defaultdict(list)
    for i in heads | near:
        on[every[i]['page']].append(every[i])

    def below(x):
        k = 'at' if x['at'] < x['foot'] else 'foot'
        return any(y[k] + SECOND * max(_tall(x), _tall(y)) < x[k] for y in on[x['page']])

    sizes = sorted(every[i]['size'] for i in heads if every[i]['size'] and not _page_number(every[i], pages)) or sorted(
        every[i]['size'] for i in heads if every[i]['size']
    )
    return sizes[
        len(sizes) // 2
    ] if sizes else 0, below  # the labels ("APPENDIX 1") must not set the size they are measured against


def _labels(every, usual, below, pages):
    """{the place in `every` of a line whose number is a label's ("APPENDIX 1", "TEST 2"), not a page's: '' to be given back, or 'edge' to be listed}.
    It has words beside the number, and is LARGER than the running heads (given back) or has one more than a line nearer the edge (listed). It is a
    running head after all, and not here, when its number rises with the pages: WORDS such lines or more stand as far from their page's place in the
    PDF as the page numbers of the other hidden lines do. When those have none, it takes a SHARE of the pages; fewer such lines are listed. A larger one is no label either when the very same line is hidden on
    WORDS pages, or a page number stands beside it."""
    off = lambda x: {x['page'] - n['value'] for n in x['numbers'] if n['end'] and n['value'] <= max(999, 2 * pages)}
    ask = {
        i
        for i, x in enumerate(every)
        if len(x['letters']) >= LETTERS and _page_number(x, pages) and (_larger(x, usual) or below(x))
    }
    if not ask:
        return {}
    of, mine, same = collections.defaultdict(set), collections.defaultdict(set), collections.defaultdict(set)
    line = lambda x: ' '.join(x['text'].casefold().split())
    for i, x in enumerate(every):
        for o in off(x):
            (mine if i in ask else of)[o].add(x['page'])
        same[line(x)].add(x['page'])
    folios = {o for o, ps in of.items() if len(ps) >= HEADS}
    out = {}
    for i in sorted(ask):
        x = every[i]
        rises = [o for o in off(x) if len(mine[o]) >= WORDS and (not folios or o in folios)]
        if any(folios or len(mine[o]) >= SHARE * pages for o in rises):
            continue
        if rises:
            out[i] = 'edge'  # one-page appendices, or a running head: a person looks
        elif _larger(x, usual) and len(same[line(x)]) < WORDS and not _numbered_head(x, every, pages):
            out[i] = ''
        elif below(x):
            out[i] = 'edge'
    return out


def _larger(x, usual):
    return bool(usual) and (x['size'] or 0) >= LARGER * usual


def _no_heads(path, every, heads, near, said, pages, usual, below, labels):
    """The lines passed over as running heads or feet that look like none, besides the numbered ones (_labels). One in the margins, at no height of theirs
    and with no words of theirs, that follows the text of the page directly (the last line of a table or a caption), has a running head more than a line
    nearer the edge, or is LARGER than the running heads (the title of a chapter). And one taken for a running head although another stands so much nearer
    the edge of its page (the title of a figure or a table, repeated on its pages)."""
    out, ask = [], collections.defaultdict(list)
    for i, x in enumerate(every):
        if len(x['letters']) < LETTERS or i in labels:
            continue
        k = 'at' if x['at'] < x['foot'] else 'foot'
        if i in heads:
            if _like_head(x, said, pages) == 'words' and below(x):
                out.append(x)
        elif (x['at'] < bands.TOP or x['foot'] < bands.BOTTOM) and i not in near and not _like_head(x, said, pages):
            if below(x) or _larger(x, usual):
                out.append(x)
            else:
                ask[x['page']].append((x, k))
    if ask:
        with pdfplumber.open(path) as pl:
            for n, xs in ask.items():
                cs = _seen(pl.pages[n - 1])[0]
                pl.pages[n - 1].close()
                out += [
                    x
                    for x, k in xs
                    if any(
                        -1 < (c['top'] - x['bottom'] if k == 'at' else x['top'] - c['bottom']) < _tall(x) for c in cs
                    )
                ]
    return out


def _doubt(x, said, pages):
    if not x['upright']:
        return 'turned'
    if x.get('label') is not None:
        return x['label']
    like = _like_head(x, said, pages)
    if like == 'number':
        return like
    if len(x['letters']) < LETTERS:
        return 'short'
    return like or ('height' if x['near'] else '')


def _look(path, xs):
    """Set why on the lines where the page shows nothing: text in the paper's color, or under a picture, may be hidden on purpose."""
    if not xs:
        return
    doc = pdfium.PdfDocument(path)
    try:
        for x in xs:
            im = doc[x['page'] - 1].render(scale=2, grayscale=True).to_pil()
            v = x['vis']
            k = im.width / (v[2] - v[0])
            lo, hi = im.crop(
                [round(k * d) for d in (x['x0'] - v[0], x['top'] - v[1], x['x1'] - v[0], x['bottom'] - v[1])]
            ).getextrema()
            if hi - lo < INK:
                x['why'] = 'unseen'
    finally:
        doc.close()


# ------------------------------------------------------------------ giving a line its tag back
def tree_set(n, key, value):
    """The one write of a tag-tree key here (tests/test_apply_tree_writes.py's rule 1), for intake.py, on a file it opens and saves
    itself. apply.py gives restore_open() its own tree_set, which its kept tag-tree index relies on."""
    n[key] = value


def _kids(e):
    k = e.get('/K')
    return [] if k is None else list(k) if isinstance(k, pikepdf.Array) else [k]


def _walk(pdf, doc):
    """All marked content in reading order: [(page, stream (None: the page's own), MCID, its tag, the top-level tag's place, its place among the tag's kids)]."""
    idx = {p.obj.objgen: n for n, p in enumerate(pdf.pages, 1)}
    out = []
    for slot, top in enumerate(doc.K):
        todo = [(top, None, None, None)]
        while todo:
            e, p, el, at = todo.pop()
            if isinstance(e, int):
                out.append((p, None, int(e), el, slot, at))
                continue
            if not isinstance(e, pikepdf.Dictionary):
                continue
            if '/Pg' in e:
                p = idx.get(e.Pg.objgen, p)
            if e.get('/Type') == '/MCR' and '/MCID' in e:
                out.append(
                    (
                        p,
                        e.Stm.objgen[0] if isinstance(e.get('/Stm'), pikepdf.Stream) else None,
                        int(e.MCID),
                        el,
                        slot,
                        at,
                    )
                )
                continue
            todo.extend((k, p, e, i) for i, k in reversed(list(enumerate(_kids(e)))))
    return out


def _blocks(ops):
    """The pieces of a stream marked as decoration that hold text only and stand in no other marked content: the places of their opening operators."""
    out, open_ = {}, []
    for i, o in enumerate(ops):
        op = str(o.operator)
        if op == 'EMC':
            if open_:
                open_.pop()
            continue
        if open_ and open_[0] in out and op not in TEXT_ONLY:
            out[open_[0]] = False
        if op in ('BMC', 'BDC'):
            if not open_ and str(o.operands[0]) == '/Artifact':
                out[i] = True
            open_.append(i)
    return [i for i, ok in out.items() if ok]


def _opening(tag, mcid):
    return pikepdf.ContentStreamInstruction([pikepdf.Name(tag), pikepdf.Dictionary(MCID=mcid)], pikepdf.Operator('BDC'))


class _Stream:
    """The operators of a page's own content (form None) or of a form. key, entry: its number and its list in the tag-tree index; next: its next free MCID."""

    def __init__(self, page, form, res, index):
        self.page, self.form, self.ops = page, form, list(pikepdf.parse_content_stream(page if form is None else form))
        self.blocks = _blocks(self.ops)
        owner = page.obj if form is None else form
        self.key = int(owner.StructParents) if '/StructParents' in owner else None
        e = index.get(self.key)
        self.entry = e if isinstance(e, pikepdf.Array) else None
        used = [tagfix.bdc_mcid(o.operands, res) for o in self.ops if str(o.operator) == 'BDC']
        self.next = (
            max([len(self.entry) - 1 if self.entry is not None else -1] + [m for m in used if m is not None]) + 1
        )

    def write(self, pdf, ops):
        """In pdf, which is the file this stream was read from, or the same file opened again."""
        data = pikepdf.unparse_content_stream(ops)
        at = pdf.get_object((self.page.obj if self.form is None else self.form).objgen)
        if self.form is None:
            at.Contents = pdf.make_stream(data)
        else:
            at.write(data)


def _streams(page, index, known):
    """[_Stream] of a page: its own content and every form it draws, at any depth. known: {object number: _Stream} of forms met before."""
    out, todo = [], [(None, tagfix.inherited(page, '/Resources') or {}, 0)]
    while todo:
        form, res, depth = todo.pop()
        s = known.get(form.objgen) if form is not None else None
        if s is None:
            s = _Stream(page, form, res, index)
            if form is not None:
                known[form.objgen] = s
        out.append(s)
        forms = tagfix.xforms(res)
        for name in (
            {str(o.operands[0]) for o in s.ops if str(o.operator) == 'Do'} & set(forms)
            if depth < tagfix.FORM_DEPTH
            else ()
        ):
            todo.append((forms[name], forms[name].get('/Resources') or res, depth + 1))
    return out


def restore(path: str, dst: str, lines: list[dict], plain_only: bool = False) -> list[dict]:
    """See the top. lines: find()'s; those with why '' are given back. Returns [{'page', 'text', 'tag', 'joined', 'runs': [content key], 'after': the key
    of what is read just before it, or 'before': of what is read just after it}] (keys: _key()); nothing is written when it is empty. plain_only: _plan()'s."""
    if all(x['why'] for x in lines):
        return []
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as pl:
        doc, done = _plan(pdf, pl, path, lines, plain_only)
        if not done:
            return done
        out = _write(pdf, doc, done)
        pdf.save(dst)
        return out


class HalfWritten(RuntimeError):
    """The open PDF was changed and then failed a check, so it must not be saved as a result."""


def roles_of(pdf: pikepdf.Pdf) -> dict[str, str]:
    """The PDF's own names for tags: {name: the name it stands for}."""
    return {str(name): str(value) for name, value in (pdf.Root.StructTreeRoot.get('/RoleMap') or {}).items()}


def standard(name: str, roles: dict[str, str]) -> str:
    """The standard type that a tag's name stands for."""
    seen = set()
    while name in roles and name not in seen:
        seen.add(name)
        name = roles[name]
    return name


def plain_paragraph(el: pikepdf.Object, roles: dict[str, str]) -> bool:
    """Whether words added to this tag are read as part of a paragraph: it stands for one (GOES_ON_IN), and neither it nor a tag above it is a note or
    is read by other words than its own (/ActualText, /Alt)."""
    if standard(str(el.get('/S')), roles) not in GOES_ON_IN:
        return False
    for _ in range(DEEP):
        if not isinstance(el, pikepdf.Dictionary) or '/S' not in el:
            return True
        if '/ActualText' in el or '/Alt' in el or standard(str(el.S), roles) == '/Note':
            return False
        el = el.get('/P')
    return False


def _plan(pdf: pikepdf.Pdf, pl, path: str, lines: list[dict], plain_only: bool = False) -> tuple:
    """(the document's tag, [what _write() is to do]) for the lines with why ''. pdf, pl: path, opened. Sets 'why' on a line that can't be given back.
    plain_only: a line goes on only in a plain_paragraph(). A line with 'apart' gets a tag of its own and none goes on in it."""
    want = [x for x in lines if not x['why']]
    pages, done = sorted({x['page'] for x in want}), []
    doc = colorder.document(pdf)
    if doc is None:
        for x in want:
            x['why'] = 'place'
        return doc, done
    index, known, draws = strays._pt(pdf), {}, []

    def drawn():
        if not draws:
            draws.append(tagfix.form_draws(pdf.pages, lambda f: f.read_bytes()))
        return draws[0]

    streams = {id(s): s for n in pages for s in _streams(pdf.pages[n - 1], index, known)}
    pieces = [(s, i) for s in streams.values() for i in s.blocks]
    walked, numbered = _walk(pdf, doc), _numbered(path, pieces, pages)
    roles = roles_of(pdf) if plain_only else None
    for x in want:
        got = [pieces[k] for k in _pieces(x, numbered[x['page']])]
        st = got[0][0] if got else None
        starts = [i for _, i in got]
        if not got or any(s is not st for s, _ in got):
            x['why'] = 'mixed'
            continue
        why = tagfix.form_run_why(st.form, lambda f, entry=st.entry: entry, drawn) if st.form is not None else None
        if st.entry is None or why:
            x['why'] = 'shared' if why == tagfix.WHY_SHARED else 'no entry'
            continue
        d = next(
            (
                d
                for d in done
                if d['page'] == x['page']
                and d['stream'] is st
                and _follows(x, d['lines'][-1])
                and not x.get('apart')
                and not d['lines'][-1].get('apart')
            ),
            None,
        )
        if d:  # the second line of the same credit
            d['lines'].append(x)
            d['starts'] += starts
            continue
        spot = _place(x, pl.pages[x['page'] - 1], walked, roles)
        if spot is None:
            x['why'] = 'place'
            continue
        done.append({'page': x['page'], 'lines': [x], 'stream': st, 'starts': starts, **spot})
    return doc, done


def restore_open(pdf: pikepdf.Pdf, path: str, lines: list[dict], set_key: Callable) -> list[tuple]:
    """restore() in a PDF that is open, for a later step than intake (lib/restoreline.py): path is a copy of it, saved just before. The plan is made on
    the copy and carried over by place in the reading order, never by object number, since saving gives new ones; so the numbers in the open PDF, which a
    work order names, stay as they are. set_key(tag, key, value) writes a tag-tree key. Returns [(what restore() says, the line's tag, its form or None, its
    entries of `lines`)]. An error while it writes is a HalfWritten."""
    with pikepdf.open(path) as copy, pdfplumber.open(path) as pl:
        doc_, done = _plan(copy, pl, path, lines, plain_only=True)
        if not done:
            return []
        doc = colorder.document(pdf)
        there, here = _walk(copy, doc_), _walk(pdf, doc)
        names = [[(_key(f, w), str(w[3].get('/S')), *w[4:]) for w in walk] for f, walk in ((copy, there), (pdf, here))]
        if names[0] != names[1]:
            raise ValueError('the open PDF and its copy do not read the same')
        tag = {w[3].objgen: mine[3] for w, mine in zip(there, here)}
        run = {w[:3]: mine[:3] for w, mine in zip(there, here)}
        index, known, on = strays._pt(pdf), {}, {}
        for d in done:
            if d['page'] not in on:
                on[d['page']] = _streams(pdf.pages[d['page'] - 1], index, known)
            theirs = d['stream']
            drawing = pikepdf.unparse_content_stream(theirs.ops)
            mine = [
                s
                for s in on[d['page']]
                if s.key == theirs.key
                and (s.form is None) == (theirs.form is None)
                and pikepdf.unparse_content_stream(s.ops) == drawing
            ]
            if len(mine) != 1:
                raise ValueError('the drawing that holds a line is not found again in the open PDF')
            d['stream'] = mine[0]
            if 'el' in d:
                d['el'] = tag[d['el'].objgen]
            d.update({k: run[d[k]] for k in ('after', 'before') if k in d})
        try:
            out = _write(pdf, doc, done, set_key)
        except Exception as e:
            raise HalfWritten(f'hidden lines were only partly given back ({type(e).__name__}: {e})') from e
    return [(row, d['el'], d['stream'].form, d['lines']) for row, d in zip(out, done)]


def _follows(x, a):
    """Line x directly follows line a: one line below it, at the same left edge."""
    return 0 < x['top'] - a['top'] <= STEP * max(a['size'], x['size']) and abs(x['x0'] - a['x0']) <= EDGE


def _numbered(path, pieces, pages):
    """{page: its characters}, read from a temporary copy of path in which the characters of piece k carry the MCID BASE + k."""
    with tempfile.TemporaryDirectory() as d:
        t = os.path.join(d, 'numbered.pdf')
        ops = {}
        for k, (s, i) in enumerate(pieces):
            ops.setdefault(id(s), (s, s.ops[:]))[1][i] = _opening('/Hidden', BASE + k)
        with pikepdf.open(path) as pdf:
            for s, o in ops.values():
                s.write(pdf, o)
            pdf.save(t)
        with pdfplumber.open(t) as pl:
            return {n: _seen(pl.pages[n - 1])[0] for n in pages}


def _pieces(x, chars):
    """The numbers of the pieces that make up the line, in the order they are drawn; none when a piece also holds other text."""
    ks = {(chars[i].get('mcid') or 0) - BASE for i in x['ix']} if max(x['ix']) < len(chars) else {-1}
    same = (
        min(ks) >= 0
        and ''.join(chars[i]['text'] for i in x['ix']) == ''.join(x['text'].split())
        and sum((c.get('mcid') or 0) - BASE in ks for c in chars) == len(x['ix'])
    )
    return sorted(ks) if same else []


def _place(x, g, walked, roles=None):
    """Where the line is read: {'el', 'at'} (the tag it goes on in, and its place among that tag's kids) or {'slot'} (a paragraph of its own at that
    place), with 'after'/'before' (the marked content next to it). None: not clear. g: the page; walked: _walk(); roles: roles_of(), when the line goes
    on only in a plain_paragraph()."""
    n = x['page']
    cs, v = _seen(g)
    cs = [c for c in cs if c.get('mcid') is not None and c.get('tag') != 'Artifact']
    own = {(p, s, m): k for k, (p, s, m, *_) in enumerate(walked)}
    parts = []
    for ix in bands.char_lines(cs, APART):
        q = [cs[i] for i in ix]
        parts.append(
            {
                'top': min(c['top'] for c in q),
                'bottom': max(c['bottom'] for c in q),
                'x0': min(c['x0'] for c in q),
                'x1': max(c['x1'] for c in q),
                'size': max(c.get('size') or 0 for c in q),
                'text': True,
                'ks': {own.get((n, c.get('mcs'), c['mcid'])) for c in q},
            }
        )
    for i in g.images:
        big = (min(i['x1'], v[2]) - max(i['x0'], v[0])) * (
            min(i['bottom'], v[3]) - max(i['top'], v[1])
        ) >= colorder.SCAN * (v[2] - v[0]) * (v[3] - v[1])
        if i.get('mcid') is not None and i.get('tag') != 'Artifact' and not big:
            parts.append(
                {
                    **{k: i[k] for k in ('top', 'bottom', 'x0', 'x1')},
                    'size': 0,
                    'text': False,
                    'ks': {own.get((n, i.get('mcs'), i['mcid']))},
                }
            )
    parts = [p for p in parts if None not in p['ks']]
    beside = [p for p in parts if p['x0'] < x['x1'] and x['x0'] < p['x1']]
    low = lambda p: p['top'] > x['top'] - 1  # stands beside the line or below it
    up = [p for p in beside if not low(p)]
    down = [p for p in beside if low(p)]

    def on(slot):
        return [w for w in walked if w[4] == slot]

    def below(test):
        return any(low(p) and any(test(walked[k]) for k in p['ks']) for p in parts)

    if up:
        a = max(up, key=lambda p: (p['bottom'], p['top']))
        last = walked[max(a['ks'])]
        el, slot, at = last[3:]
        goes_on = str(el.get('/S')) in JOIN and not x.get('apart') and (roles is None or plain_paragraph(el, roles))
        if a['text'] and _follows(x, a) and goes_on and len({walked[k][3].objgen for k in a['ks']}) == 1:
            return None if below(lambda w: w[:3] == last[:3]) else {'el': el, 'at': at + 1, 'after': last[:3]}
        if below(lambda w: w[4] == slot) or any((w[0] or 0) > n for w in on(slot)):
            return None  # the tag above goes on below the line
        return {'slot': slot + 1, 'after': on(slot)[-1][:3]}
    if down:
        slot = min(walked[k][4] for k in min(down, key=lambda p: p['top'])['ks'])
        if any(w[0] != n for w in on(slot)):
            return None  # it begins on the page before
        return {'slot': slot, 'before': on(slot)[0][:3]}
    return None if any(w[0] == n for w in walked) else _between(n, walked)


def _between(n, walked):
    """_place() for a line on page n, where nothing is read: after the last tag of the pages before it, when the next tag is the first of the pages
    after it. None when a tag goes on across the page, or the pages around it aren't read one after the other."""
    by = {}
    for w in walked:
        by.setdefault(w[4], set()).add(w[0] or 0)
    if any(min(ps) < n < max(ps) for ps in by.values()):
        return None
    read = {p for ps in by.values() for p in ps if p}
    p, q = max((p for p in read if p < n), default=None), min((p for p in read if p > n), default=None)
    if p is None or q is None:
        return None
    a = max(k for k, ps in by.items() if p in ps)
    b = min(k for k, ps in by.items() if q in ps)
    if a > b or any(a < k < b for k in by):
        return None
    return {'slot': a + 1, 'after': [w for w in walked if w[4] == a][-1][:3]}


def _write(pdf, doc, done, set_key=None):
    """Number the pieces of each line, tag them and enter them in the index. The last places first, so that the places found stay right."""
    out = []
    set_key = set_key or tree_set
    for d in done:
        st, page, joined = d['stream'], pdf.pages[d['page'] - 1].obj, 'el' in d
        d['tag'] = str(d['el'].S) if joined else '/P'
        runs = []
        if not joined:
            d['el'] = pdf.make_indirect(
                pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=page, K=pikepdf.Array([]))
            )
        for i in d['starts']:
            m = st.next
            st.next += 1
            st.ops[i] = _opening(d['tag'], m)
            runs.append(m)
            while len(st.entry) < m:
                st.entry.append(None)
            st.entry.append(d['el'])
        d['kids'] = [
            pikepdf.Dictionary(
                Type=pikepdf.Name.MCR, Pg=page, MCID=m, **({'Stm': st.form} if st.form is not None else {})
            )
            for m in runs
        ]
        out.append(
            {
                'page': d['page'],
                'text': ' '.join(x['text'] for x in d['lines']),
                'lines': len(d['lines']),
                'tag': d['tag'],
                'joined': joined,
                'index': st.key,
                'runs': [(d['page'], st.key if st.form is not None else None, m) for m in runs],
                **{k: _key(pdf, d[k]) for k in ('after', 'before') if k in d},
            }
        )
    for st in {id(d['stream']): d['stream'] for d in done}.values():
        st.write(pdf, st.ops)
    last_first = lambda k: sorted(
        (d for d in done if k in d), key=lambda d: (d[k], d['page'], d['lines'][0]['top']), reverse=True
    )
    for d in last_first('at'):
        ks = _kids(d['el'])
        set_key(d['el'], '/K', pikepdf.Array(ks[: d['at']] + d['kids'] + ks[d['at'] :]))
    ks = list(doc.K)
    for d in last_first('slot'):
        set_key(d['el'], '/K', pikepdf.Array(d['kids']))
        ks.insert(d['slot'], d['el'])
    set_key(doc, '/K', pikepdf.Array(ks))
    return out


# ------------------------------------------------------------------ the check, and what is said about it
def _key(pdf, w):
    """Marked content by a name that stays the same when the file is saved: (page, its form's index number (None: the page's own content, -1: a form without one), MCID)."""
    p, stream, m = w[:3]
    return p, None if stream is None else int(pdf.get_object(stream, 0).get('/StructParents', -1)), m


def _tags(path):
    """(all marked content in reading order: [(key, its tag's type, its tag)], the tag-tree index: {(number, MCID): (its tag's type, its tag)})."""
    with pikepdf.open(path) as pdf:
        doc = colorder.document(pdf)
        name = lambda e: (str(e.get('/S')), e.objgen) if isinstance(e, pikepdf.Dictionary) else (None, None)
        return (
            [(_key(pdf, w), *name(w[3])) for w in _walk(pdf, doc)],
            {
                (k, m): name(e)
                for k, v in strays._pt(pdf).items()
                for m, e in enumerate(v if isinstance(v, pikepdf.Array) else [v])
                if e is not None
            },
        )


def right(path, dst, done):
    """See the top. done: what restore() returned."""
    (was, index), (now, index_) = _tags(path), _tags(dst)
    new = {r for d in done for r in d['runs']}
    at = {k: i for i, (k, *_) in enumerate(now)}
    if [w[:2] for w in now if w[0] not in new] != [w[:2] for w in was]:
        return 'the reading order of other text changed'
    entries = {(d['index'], m) for d in done for _, _, m in d['runs']}
    if {k: v[0] for k, v in index_.items() if k not in entries} != {k: v[0] for k, v in index.items()} or entries & set(
        index
    ):
        return 'the tag-tree index changed for other text'
    for d in done:
        i = [at.get(r) for r in d['runs']]
        if None in i or i != list(range(i[0], i[0] + len(i))):
            return 'a line is not read in one piece'
        a, b = i[0] - 1, i[-1] + 1
        while a >= 0 and now[a][0] in new:
            a -= 1  # another line put back at the same place
        while b < len(now) and now[b][0] in new:
            b += 1
        if (
            'after' in d
            and (a < 0 or now[a][0] != d['after'])
            or 'before' in d
            and (b == len(now) or now[b][0] != d['before'])
        ):
            return 'a line is read at another place'
        if any(
            index_.get((d['index'], m)) != now[at[r]][1:] or now[at[r]][1] != d['tag'] for r in d['runs'] for m in r[2:]
        ):
            return 'the tag-tree index does not lead to a line'
    pages = sorted({d['page'] for d in done})
    solid = lambda t: ''.join(t.split())
    with pikepdf.open(dst) as pdf, pdfplumber.open(dst) as pl:
        for n in pages:
            cs, _ = _seen(pl.pages[n - 1])
            keys = {m: _key(pdf, (n, m, 0))[1] for m in {c.get('mcs') for c in cs}}
            for d in (d for d in done if d['page'] == n):
                own = [c for c in cs if (n, keys[c.get('mcs')], c.get('mcid')) in d['runs']]
                if any(c.get('tag') == 'Artifact' for c in own) or solid(''.join(c['text'] for c in own)) != solid(
                    d['text']
                ):
                    return 'a line is not read aloud as printed'
    left = lambda p: collections.Counter((x['page'], round(x['top']), solid(x['text'])) for x in hidden(p, pages)[0])
    was, now = left(path), left(dst)
    if sum((was - now).values()) != sum(d['lines'] for d in done) or now - was:
        return 'other hidden text changed'
    return None


def text_like(x):
    """Whether a hidden line may be text that a person should look at: LETTERS letters or more, or two numbers or more (a table's row of years).
    Not one with the marks of a running head: a page number at one end, or the height of the running heads on other pages. Nor a bare "(continued)"."""
    if x.get('why') in ('unseen', 'number', 'height'):
        return False
    letters = x['letters'] if 'letters' in x else ''.join(c for c in x['text'].casefold() if c.isalpha())
    return letters not in GOES_ON and len(letters) >= LETTERS or len(re.findall(r'\S*\d\S*', x['text'])) >= 2


def to_check(lines, held):
    """The row on the "Deferred" list (lib/auditrows.py): {'lines': [{page, text}], 'many': {page: number}}. lines: those left hidden; held: {page: its
    lines} of the crowded pages. A crowded page counts only its lines that may be text, and is quoted when no more than ALONE of them are."""
    out = {'lines': [{'page': x['page'], 'text': x['text']} for x in lines if text_like(x)], 'many': {}}
    for n, xs in held.items():
        xs = [x for x in xs if text_like(x)]
        if len(xs) > ALONE:
            out['many'][str(n)] = len(xs)
        else:
            out['lines'] += [{'page': int(n), 'text': x['text']} for x in xs]
    out['lines'].sort(key=lambda x: x['page'])
    return out


def recorded(rec, path):
    """to_check() of intake's record. One made before it was kept has no words for the crowded pages: they are read from intake's PDF (path)."""
    if 'to_check' in rec:
        return rec['to_check']
    pages, held = [int(n) for n in rec.get('crowded') or {}], collections.defaultdict(list)
    for x in hidden(path, pages)[0] if pages else []:
        if x['at'] >= bands.TOP and x['foot'] >= bands.BOTTOM:
            held[x['page']].append(x)
    return to_check(rec.get('left') or [], held)


def notes(notes_, rec):
    """intake's own notes for the report, without the lines and pages that the row on the "Deferred" list names (rec: `hidden_lines`, with `to_check`)."""
    tc = rec.get('to_check') or {}
    if (
        not tc.get('lines') and not tc.get('many') and not rec.get('given_back')
    ):  # given_back: lib/restoreline.py, lines that apply.py gave back
        return notes_
    lines = tc.get('lines') or []
    said, on = {(x['page'], x['text']) for x in lines}, {str(x['page']) for x in lines} | set(tc.get('many') or {})
    less = flags(
        {
            'left': [x for x in rec.get('left') or [] if (x['page'], x['text']) not in said],
            'crowded': {n: k for n, k in (rec.get('crowded') or {}).items() if str(n) not in on},
        }
    )
    out = []
    for f in notes_:
        if f.get('what') != TO_CHECK:
            out.append(f)
            continue
        out += [{'what': w, 'why': why, 'pages': ps, 'check': check} for w, why, ps, check in less]
    return out


def flags(rec):
    """[(what, why, pages, check)] from intake's record of this step (`hidden_lines`)."""
    out = []
    quote = lambda x: f'“{x["text"][:CUT]}{"…" if len(x["text"]) > CUT else ""}”'
    by = lambda xs: '; '.join(f'PDF {x["page"]}: {quote(x)}' for x in xs)
    left = [
        x
        for x in rec.get('left') or []
        if x['why'] != 'short' or sum(c.isalnum() for c in x['text']) > 1 or any(c >= '⺀' for c in x['text'])
    ]  # one Han character can be a word
    if rec.get('restored'):
        out.append(
            (
                BACK,
                'the auto-tagger marked these lines as decoration, as it does with running heads, so a screen reader would have skipped them. They belong to the text of the '
                'page, and each was given its tag back at its place in the reading order. ' + by(rec['restored']),
                sorted({x['page'] for x in rec['restored']}),
                False,
            )
        )
    if left or rec.get('crowded'):
        why = []
        if rec.get('crowded'):
            why.append(
                f'PDF {reread.spell(int(n) for n in rec["crowded"]).replace("-", "–")}: {sum(rec["crowded"].values())} lines that may be the labels of a map or a diagram. '
                'A person checks that the description of the picture gives what the labels say'
            )
        for w, t in WHY.items():
            xs = [x for x in left if x['why'] == w]
            if xs:
                why.append(
                    f'{by(xs)} ({t}). A person checks whether it belongs to the text'
                    if len(xs) == 1
                    else f'{by(xs)} ({t}). A person checks whether they belong to the text'
                )
        out.append(
            (
                TO_CHECK,
                'the auto-tagger marked these lines as decoration, so a screen reader skips them, and they may belong to the text of the page. '
                + '. '.join(why),
                sorted({x['page'] for x in left} | {int(n) for n in rec.get('crowded') or {}}),
                True,
            )
        )
    if rec.get('error') and not left:
        out.append(
            (
                'Hidden lines not checked',
                'the lines the auto-tagger marked as decoration could not be checked: a person listens to a few pages with photo credits, captions or maps',
                None,
                True,
            )
        )
    return out
