"""compare_tags.py: do two results of the same books carry the same tags, in the same order, on the same content? No model, nothing sent,
nothing changed.

    python3 tools/compare_tags.py --old DIR [DIR ...] --new DIR [DIR ...] [--books a,b] [--expect FILE] [--jobs N] [--show N] [--counts]

DIR holds one folder per book (<book>/<book>_remediated.pdf and <book>/record.json), or is one such folder, or is a PDF. Where a book
stands in several folders the first one wins. A book found on one side only fails, unless --books leaves it out. Two PDFs are compared
whatever their names; the name of the first counts.

What is compared, book by book:
  - the whole tag tree as one sequence over all pages: every piece of marked content (its text, page and kind), every picture, link
    area and empty tag, each with the tags that open before it and close after it. So a text moved into the note beside it, or read
    after another page, differs even when every count and every page's own text stays the same. Neighbouring pieces of one tag are
    one piece: a run cut in two without a tag between is no difference;
  - spoken text (/ActualText) and language (/Lang) written into the page's own content, not on a tag;
  - of each tag: its type and heading level (also through the PDF's role map), /Lang, /ActualText, /Alt, /E, /ID, its title (/T), a table
    cell's Scope, Headers and spans, a table's Summary, a list's numbering, Placement and BBox; of a link: its description (/Contents) and
    target, also for a link area that no tag names;
  - the document's language and title; the bookmarks: title, level and page;
  - from record.json, where both sides have one: marked content in the tree, artifact and untagged characters, tag types, dangling index
    entries, and the veraPDF rules that fail.

--expect FILE names the differences a change means to make, one a line, as tab-separated fields:
    book <tab> what <tab> number <tab> reason
  what: a difference as it is printed, whole: "+BibEntry" (tags of that type more), "-Note" (fewer), "Link Contents", "moved", "text gone";
  with " @ 12" at its end only that page's. So a loss and a gain are two lines, "text gone" and "text added". number: how many there must
  be, exactly. A line that matches nothing, or another number, fails, and so does a line for a book that is not compared: an old excuse
  can't stay in the file.
--counts compares record.json only (seconds, not minutes): it can't see a wrong order.

Exit code 0 when every difference is expected and every expectation is met, 1 otherwise.
"""

import argparse, collections, difflib, hashlib, json, os, re, sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pikepdf  # noqa: E402
from lib import pikeloops, plumb_fix, tagfix  # noqa: E402,F401

OWN = ('/Lang', '/ActualText', '/Alt', '/E', '/ID', '/T')
ATTRS = ('/Scope', '/Headers', '/RowSpan', '/ColSpan', '/Summary', '/ListNumbering', '/Placement', '/BBox')
CLIP = 60


# ------------------------------------------------------------------ one PDF, read
def _kids(n):
    k = n.get('/K')
    return [] if k is None else list(k) if isinstance(k, pikepdf.Array) else [k]


def _plain(v):
    """A PDF value as text that doesn't depend on object numbers."""
    if isinstance(v, pikepdf.Array):
        return '[' + ' '.join(_plain(x) for x in v) + ']'
    if isinstance(v, pikepdf.String):
        try:
            return str(v)
        except Exception:
            return bytes(v).hex()
    return str(v)


def _clip(t, n=CLIP):
    t = re.sub(r'\s+', ' ', t or '').strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + '…'


class Book:
    """One PDF's tags as a sequence: seq [(before, piece, after)], and tags, one [type, page, attributes, first text] per tag."""

    def __init__(self, path):
        self.pdf = pikepdf.open(path)
        self.page_of = {p.obj.objgen: i for i, p in enumerate(self.pdf.pages, 1)}
        self.text = self._texts(path)
        self.root = self.pdf.Root.get('/StructTreeRoot')
        rm = (self.root.get('/RoleMap') if self.root is not None else None) or {}
        self.role = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in rm.items()}
        self.named = self._names()
        self.seq, self.tags, self.tied = [], [], set()
        self._walk()
        self.outline = self._bookmarks()
        self.loose = [
            (n, self._link(a))
            for n, p in enumerate(self.pdf.pages, 1)
            for a in p.obj.get('/Annots') or []
            if a.get('/Subtype') == '/Link' and a.objgen not in self.tied
        ]
        self.doc, self.langs = self._document(), self._content_langs()
        # plain values from here on: a helper process can send them
        self.pdf.close()
        del self.pdf, self.root, self.named, self.text, self.tied

    def _texts(self, path):
        """{(page, the form's object or None, MCID): text}, or for a run without text where its picture or drawing stands."""
        import pdfplumber

        out, art = collections.defaultdict(list), {}
        with pdfplumber.open(path) as pl:
            for n, page in enumerate(pl.pages, 1):
                key = span = (
                    None  # the last character's run, and the spoken text over it: (its number on the page, the text)
                )
                for c in page.chars:
                    if span and c.get('spoken') != span:
                        out[key].append('⟩')
                        span = None
                    if c.get('mcid') is None:
                        continue
                    key = n, c.get('mcs'), c['mcid']
                    if c.get('spoken') and not span:
                        span = c['spoken']
                        out[key].append(f'⟨read as "{span[1]}": ')
                    out[key].append(c['text'])
                if span:
                    out[key].append('⟩')
                for o in (*page.images, *page.rects, *page.lines, *page.curves):
                    said = f', read as "{o["spoken"][1]}"' if o.get('spoken') else ''
                    if o.get('mcid') is not None:
                        art.setdefault(
                            (n, o.get('mcs'), o['mcid']), f'[{round(float(o["x0"]))}, {round(float(o["top"]))}]{said}'
                        )
                page.close()
        return {
            **{k: f'picture or drawing at {v}' for k, v in art.items() if not ''.join(out.get(k) or []).strip()},
            **{k: ''.join(v) for k, v in out.items() if k not in art or ''.join(v).strip()},
        }

    def _names(self):
        out = {}

        def walk(node, depth=0):
            a = node.get('/Names')
            if a is not None:
                for j in range(0, len(a) - 1, 2):
                    out[bytes(a[j])] = a[j + 1]
            if depth < 40:
                for k in node.get('/Kids') or []:
                    walk(k, depth + 1)

        r = self.pdf.Root
        if '/Names' in r and '/Dests' in r.Names:
            walk(r.Names.Dests)
        if '/Dests' in r:
            for k, v in r.Dests.items():
                out[str(k).lstrip('/').encode()] = v
        return out

    def _dest(self, d):
        """A destination as "PDF 12", or its name when it names nothing."""
        name = None
        if isinstance(d, pikepdf.String):
            name = str(d)
            d = self.named.get(bytes(d))
        elif isinstance(d, pikepdf.Name):
            name = str(d)
            d = self.named.get(str(d).lstrip('/').encode())
        if isinstance(d, pikepdf.Dictionary) and '/D' in d:
            d = d.D
        if isinstance(d, pikepdf.Array) and len(d):
            if isinstance(d[0], pikepdf.Dictionary):
                return f'PDF {self.page_of.get(d[0].objgen, "?")}'
            if isinstance(d[0], int):
                return f'PDF {int(d[0]) + 1}'
        return f'name {name}' if name else 'none'

    def _target(self, a):
        act = a.get('/A')
        if act is not None:
            s = str(act.get('/S', ''))
            return _plain(act.get('/URI')) if s == '/URI' else self._dest(act.get('/D')) if s == '/GoTo' else s
        return self._dest(a.get('/Dest'))

    def _link(self, a):
        return f'Link → {self._target(a)} · {_plain(a.get("/Contents", ""))}'

    def _document(self):
        try:
            title = self.pdf.open_metadata(set_pikepdf_as_editor=False).get('dc:title')
        except Exception:
            title = "metadata that can't be read"
        return {
            'language': _plain(self.pdf.Root.get('/Lang', 'none')),
            'title': f'{_plain(self.pdf.docinfo.get("/Title", "none"))} · {title or "none"}',
        }

    def _content_langs(self):
        """{(page, language): the text under a /Lang that stands in the page's content or a form's}, in the order it is drawn."""
        out = collections.defaultdict(str)

        def read(n, x, res, stream, deep=0):
            raw = x.Contents if '/Contents' in x else x if isinstance(x, pikepdf.Stream) else []
            has = any(b'/Lang' in s.read_bytes() for s in (raw if isinstance(raw, pikepdf.Array) else [raw])) or any(
                '/Lang' in p for p in ((res or {}).get('/Properties') or {}).values()
            )
            open_, seen = [(None, None)], set()  # (MCID, language) of each piece of marked content that is open
            for i in pikepdf.parse_content_stream(x, 'BDC BMC EMC') if has else []:
                if str(i.operator) == 'EMC':
                    open_ = open_[:-1] or open_
                    continue
                p = (tagfix.bdc_props(i.operands, res) if str(i.operator) == 'BDC' else None) or {}
                m, lang = (
                    int(p['/MCID']) if '/MCID' in p else open_[-1][0],
                    _plain(p['/Lang']) if '/Lang' in p else open_[-1][1],
                )
                open_.append((m, lang))
                if m is not None and lang is not None and (m, lang) not in seen:
                    seen.add((m, lang))
                    out[n, lang] += self.text.get((n, stream, m), '')
            for f in ((res or {}).get('/XObject') or {}).values() if deep < 4 else []:
                if f.get('/Subtype') == '/Form':
                    read(n, f, f.get('/Resources', res), f.objgen[0], deep + 1)

        for n, p in enumerate(self.pdf.pages, 1):
            read(n, p.obj, p.resources, None)
        return {k: _squeeze(t) for k, t in out.items()}

    def _type(self, s):
        """The tag as written, and what it stands for when the role map says so: "BodyText (P)"."""
        t, seen = s, set()
        while t in self.role and t not in seen:
            seen.add(t)
            t = self.role[t]
        return s if t == s else f'{s} ({t})'

    def _attrs(self, n):
        out = {}
        for k in OWN:
            if k in n:
                out[k[1:]] = _plain(n[k])
        a = n.get('/A')
        for d in list(a) if isinstance(a, pikepdf.Array) else [a] if a is not None else []:
            if isinstance(d, pikepdf.Dictionary):
                for k in ATTRS:
                    if k in d:
                        out[k[1:]] = str([round(float(v)) for v in d[k]]) if k == '/BBox' else _plain(d[k])
        return out

    def _stream(self, s, pg):
        """The key pdfplumber's characters carry for a form's own marked content (lib/plumb_fix): its object number."""
        return None if s is None or s.objgen == self.contents.get(pg) else s.objgen[0]

    def _walk(self):
        """tags: [type, page, attributes, its first words]. seq: [the tags that open before it, (kind, page, text), how many close after
        it, the tags that hold it, its runs one by one]."""
        self.contents = {
            i: (p.obj['/Contents'].objgen if isinstance(p.obj.get('/Contents'), pikepdf.Stream) else None)
            for i, p in enumerate(self.pdf.pages, 1)
        }
        opened, held = [], []  # the tags opened since the last piece; those open now

        def piece(kind, pg, text):
            for i in held:
                t = self.tags[i]
                if t[1] is None:
                    t[1] = pg  # a tag without a page of its own: that of the first thing in it
                if len(t[3]) < 2 * CLIP:
                    t[3] += text
            last = self.seq[-1] if self.seq else None
            if last and not opened and not last[2] and kind == 'text' and last[1][:2] == (kind, pg):
                last[1] = (kind, pg, last[1][2] + text)
                last[4].append(text)
                return  # one tag's own neighbouring runs are one piece
            self.seq.append([tuple(opened), (kind, pg, text), 0, tuple(held), [text]])
            opened.clear()

        todo = [('open', k, None) for k in reversed(_kids(self.root))] if self.root is not None else []
        while todo:
            what, n, pg = todo.pop()
            if what == 'close':
                if opened:
                    self.seq.append([tuple(opened), ('empty', self.tags[held[-1]][1], ''), 1, tuple(held), ['']])
                    opened.clear()  # it holds nothing
                else:
                    self.seq[-1][2] += 1
                held.pop()
                continue
            if isinstance(n, int):
                piece('text', pg, self.text.get((pg, None, int(n)), ''))
                continue
            if not isinstance(n, pikepdf.Dictionary):
                continue
            if '/Pg' in n:
                pg = self.page_of.get(n.Pg.objgen, pg)
            if '/S' not in n:
                if '/MCID' in n:
                    piece('text', pg, self.text.get((pg, self._stream(n.get('/Stm'), pg), int(n.MCID)), ''))
                elif '/Obj' in n:
                    a = n.Obj
                    sub = str(a.get('/Subtype', '')).lstrip('/')
                    self.tied.add(a.objgen)
                    piece('object', pg, self._link(a) if sub == 'Link' else sub)
                continue
            held.append(len(self.tags))
            opened.append(held[-1])
            self.tags.append(
                [
                    self._type(str(n.get('/S')).lstrip('/')),
                    self.page_of.get(n.Pg.objgen) if '/Pg' in n else None,
                    self._attrs(n),
                    '',
                ]
            )
            todo.append(('close', None, pg))
            todo += [('open', k, pg) for k in reversed(_kids(n))]

    def _bookmarks(self):
        out = []

        def go(n, depth):
            seen = 0
            while isinstance(n, pikepdf.Dictionary) and seen < 20000 and depth < 40:
                act = n.get('/A')
                out.append(
                    f'{depth} {_plain(n.get("/Title", ""))} → {self._dest(act.get("/D") if act is not None else n.get("/Dest"))}'
                )
                if '/First' in n:
                    go(n.First, depth + 1)
                n = n.get('/Next')
                seen += 1

        o = self.pdf.Root.get('/Outlines')
        if o is not None and '/First' in o:
            go(o.First, 1)
        return out

    def tokens(self):
        """The sequence for comparing: each piece with the types of the tags opened before it and how many close after it."""
        return [(tuple(self.tags[i][0] for i in opened), p, n) for opened, p, n, *_ in self.seq]


# ------------------------------------------------------------------ two PDFs, compared
def _squeeze(t):
    return re.sub(r'\s+', '', t or '')


def _opcodes(A, B):
    """difflib's opcodes, with the equal start and end cut off first: a long book's sequences are mostly equal."""
    lo = 0
    while lo < min(len(A), len(B)) and A[lo] == B[lo]:
        lo += 1
    hi = 0
    while hi < min(len(A), len(B)) - lo and A[-1 - hi] == B[-1 - hi]:
        hi += 1
    a, b = A[lo : len(A) - hi], B[lo : len(B) - hi]
    return [
        (o, i1 + lo, i2 + lo, j1 + lo, j2 + lo)
        for o, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
        if o != 'equal'
    ]


def _same_tags(old, new):
    """{tag of the old PDF: the same tag of the new one}. Where the two sequences agree they are the same; in a stretch that differs, those
    of one type with the same first words, there or (a tag that moved) anywhere; then those left of one type, when as many are left on
    both sides of the stretch or the first words of one go on in the other (a note that got its text)."""
    A, B = old.tokens(), new.tokens()
    if A == B:
        return dict(zip(range(len(old.tags)), range(len(new.tags))))
    pair, i0, j0, parts = {}, 0, 0, []
    key = lambda t: (t[0], _squeeze(t[3])[:CLIP])
    for _, i1, i2, j1, j2 in _opcodes(A, B) + [(None, len(A), len(A), len(B), len(B))]:
        for a, b in zip(range(i0, i1), range(j0, j1)):
            pair.update(zip(old.seq[a][0], new.seq[b][0]))
        i0, j0 = i2, j2
        parts.append(
            ([x for a in range(i1, i2) for x in old.seq[a][0]], [y for b in range(j1, j2) for y in new.seq[b][0]])
        )

    def by_words(xs, ys):
        at = collections.defaultdict(collections.deque)
        for y in ys:
            at[key(new.tags[y])].append(y)
        for x in xs:
            if at.get(key(old.tags[x])):
                pair[x] = at[key(old.tags[x])].popleft()

    def left():
        got = set(pair.values())
        return [([x for x in xs if x not in pair], [y for y in ys if y not in got]) for xs, ys in parts]

    for xs, ys in parts:
        by_words(xs, ys)
    by_words([x for xs, _ in left() for x in xs], [y for _, ys in left() for y in ys])
    for xs, ys in left():
        for t in dict.fromkeys(old.tags[x][0] for x in xs):
            p, q = [x for x in xs if old.tags[x][0] == t], [y for y in ys if new.tags[y][0] == t]
            if len(p) == len(q):
                pair.update(zip(p, q))
                continue
            for x in p:
                u = _squeeze(old.tags[x][3])
                y = next(
                    (y for y in q if (v := _squeeze(new.tags[y][3])) and u and (v.startswith(u) or u.startswith(v))),
                    None,
                )
                if y is not None:
                    pair[x] = y
                    q.remove(y)
    return pair


def compare(old, new):
    """([(what, page, text)], the old tag types, the new ones): each difference between two Books."""
    ca, cb = collections.Counter(t[0] for t in old.tags), collections.Counter(t[0] for t in new.tags)
    pair = _same_tags(old, new)
    back = {y: x for x, y in pair.items()}
    out = [(f'-{t[0]}', t[1], t[3]) for x, t in enumerate(old.tags) if x not in pair] + [
        (f'+{t[0]}', t[1], t[3]) for y, t in enumerate(new.tags) if y not in back
    ]

    # what is read, piece by piece, with the tags that hold it; a tag that is only on one side is left out of them, being named already
    def read(book, there, now):
        return [
            (p[0], p[1], _squeeze(t), tuple(now(i) for i in held if i in there), t)
            for opened, p, _, held, runs in book.seq
            if p[0] != 'empty' or opened[-1] in there
            for t in runs
        ]

    A, B = read(old, pair, pair.get), read(new, back, int)
    if [x[:4] for x in A] != [x[:4] for x in B]:
        out += _reading(A, B)
    for x, y in sorted(pair.items()):
        p, q = old.tags[x][2], new.tags[y][2]
        for k in sorted(set(p) | set(q)):
            if p.get(k) != q.get(k):
                out.append(
                    (f'{old.tags[x][0]} {k}', new.tags[y][1], f'{_clip(p.get(k, "none"))} → {_clip(q.get(k, "none"))}')
                )
    for _, i1, i2, j1, j2 in _opcodes(old.outline, new.outline):
        out += [('bookmark removed', None, t) for t in old.outline[i1:i2]] + [
            ('bookmark added', None, t) for t in new.outline[j1:j2]
        ]
    out += [(f'document {k}', None, f'{old.doc[k]} → {new.doc[k]}') for k in old.doc if old.doc[k] != new.doc[k]]
    out += [
        (
            'language in the page content',
            p,
            f'{lang}: {_clip(old.langs.get((p, lang), "none"))} → {_clip(new.langs.get((p, lang), "none"))}',
        )
        for p, lang in sorted({*old.langs, *new.langs})
        if old.langs.get((p, lang)) != new.langs.get((p, lang))
    ]
    la, lb = collections.Counter(old.loose), collections.Counter(new.loose)
    out += [('link without a tag gone', *x) for x in (la - lb).elements()] + [
        ('link without a tag added', *x) for x in (lb - la).elements()
    ]
    if not out and old.tokens() != new.tokens():
        out.append(('tag tree', None, 'differs in a way that is not named'))  # never called the same
    return out, ca, cb


def _reading(A, B):
    """The differences in what is read, in its order, and in the tag that holds it."""

    def join(xs):  # neighbouring text of one page, whatever tags hold it: a tag's edge inside it is no difference
        out = []
        for x in xs:
            if out and x[0] == 'text' and out[-1][0][:2] == x[:2]:
                out[-1][0] = (*x[:2], out[-1][0][2] + x[2])
                out[-1][1].append(x)
            else:
                out.append([x[:3], [x]])
        return [k for k, _ in out], [v for _, v in out]

    ja, pa = join(A)
    jb, pb = join(B)
    held, gone, new, i0, j0 = [], [], [], 0, 0

    def same(xs, ys):  # the same text, cut in other places: each stretch with its tags on both sides
        xs, ys = [list(x) for x in xs], [list(y) for y in ys]
        i = j = 0
        while i < len(xs) and j < len(ys):
            x, y = xs[i], ys[j]
            n = min(len(x[2]), len(y[2])) if x[0] == 'text' and x[2] and y[2] else None
            if n is None and x[2] != y[2]:  # one of them holds no text
                if x[2]:
                    j += 1
                else:
                    i += 1
                continue
            if x[3] != y[3]:
                if not (held and held[-1][3:] == (x[3], y[3]) and held[-1][1] == x[1]):
                    held.append(('held by another tag', x[1], x[4], x[3], y[3]))
            if n is None or n == len(x[2]):
                i += 1
            else:
                x[2] = x[2][n:]
            if n is None or n == len(y[2]):
                j += 1
            else:
                y[2] = y[2][n:]

    for _, i1, i2, j1, j2 in _opcodes(ja, jb) + [(None, len(ja), len(ja), len(jb), len(jb))]:
        for a, b in zip(range(i0, i1), range(j0, j1)):
            same(pa[a], pb[b])
        i0, j0 = i2, j2
        la, lb = [x for i in range(i1, i2) for x in pa[i]], [y for j in range(j1, j2) for y in pb[j]]
        p0 = q0 = 0
        for _, p1, p2, q1, q2 in _opcodes([x[:3] for x in la], [y[:3] for y in lb]) + [
            (None, len(la), len(la), len(lb), len(lb))
        ]:
            for x, y in zip(la[p0:p1], lb[q0:q1]):
                same([x], [y])
            gone += la[p1:p2]
            new += lb[q1:q2]
            p0, q0 = p2, q2
    out, at = [], collections.defaultdict(collections.deque)
    for y in new:
        at[y[:3]].append(y)
    lost = []
    for x in gone:
        if not at[x[:3]]:
            lost.append(x)
            continue
        out.append(('moved', x[1], x[4] or 'empty tag'))
        same([x], [at[x[:3]].popleft()])
    more = [y for y in new if any(y is z for z in at[y[:3]])]
    for x in lost:  # a link area whose description or target changed is one difference, named by what changed
        y = next(
            (
                y
                for y in more
                if y[:2] == x[:2] and x[0] == 'object' and x[2].startswith('Link') and y[2].startswith('Link')
            ),
            None,
        )
        if y is None:
            out.append((f'{x[0]} gone', x[1], x[4]))
            continue
        more.remove(y)
        same([(*x[:2], '', *x[3:])], [(*y[:2], '', *y[3:])])
        out.append(
            ('Link target' if x[2].split('·')[0] != y[2].split('·')[0] else 'Link Contents', x[1], f'{x[4]} ⇒ {y[4]}')
        )
    return out + [(f'{y[0]} added', y[1], y[4]) for y in more] + [h[:3] for h in held]


def record(old, new):
    """The same comparison from two record.json files: [(what, None, text)]."""
    out, a, b = [], old.get('verify') or {}, new.get('verify') or {}

    def num(what, x, y):
        if x != y:
            out.append((what, None, f'{x} → {y}'))

    ta, tb = (a.get('tree') or {}), (b.get('tree') or {})
    num('marked content in the tree', ta.get('mcids_in_tree'), tb.get('mcids_in_tree'))
    for k, w in (('artifact_chars', 'artifact characters'), ('untagged_chars', 'untagged characters')):
        num(w, a.get(k), b.get(k))
    num('dangling index entries', (a.get('index') or {}).get('dangling'), (b.get('index') or {}).get('dangling'))

    def rules(r):
        return {x['id']: x.get('failed') for x in ((r.get('verapdf') or {}).get('after') or {}).get('rules') or []}

    ra, rb = rules(old), rules(new)
    for k in sorted(set(ra) | set(rb)):
        num(f'veraPDF {k}', ra.get(k, 0), rb.get(k, 0))
    xa, xb = ta.get('types') or {}, tb.get('types') or {}
    return out, collections.Counter(xa), collections.Counter(xb)


# ------------------------------------------------------------------ the books, and what is expected of them
def books(dirs):
    """{book: (its PDF, its record.json or None)}; the first folder that holds a book wins."""
    out = {}

    def add(name, pdf, rec):
        if name not in out:
            out[name] = (pdf, rec if rec and os.path.isfile(rec) else None)

    for d in dirs:
        if os.path.isfile(d):
            add(re.sub(r'_remediated$', '', os.path.splitext(os.path.basename(d))[0]), d, None)
            continue
        if not os.path.isdir(d):
            sys.exit(f'no such folder: {d}')
        for b in [os.path.basename(os.path.normpath(d))] + sorted(os.listdir(d)):
            f = (
                d
                if b == os.path.basename(os.path.normpath(d)) and os.path.isfile(f'{d}/{b}_remediated.pdf')
                else f'{d}/{b}'
            )
            p = next((p for p in (f'{f}/{b}_remediated.pdf', f'{f}/{b}.pdf') if os.path.isfile(p)), None)
            if p:
                add(b, p, f'{f}/record.json')
    return out


def expected(path):
    """[{book, what, page, n, why}] from an --expect file; a line that can't be read stops the comparison."""
    out = []
    for i, line in enumerate(open(path, encoding='utf-8'), 1):
        if not line.strip() or line.startswith('#'):
            continue
        f = line.rstrip('\n').split('\t')
        m = re.fullmatch(r'(.*?)(?: @ (\d+))?', f[1]) if len(f) == 4 else None
        if not m or not m[1] or not f[2].strip().isdigit() or not f[3].strip():
            sys.exit(f'{path}, line {i}: needs book, what, number and reason, with tabs between them')
        out.append(
            {
                'book': f[0].strip(),
                'what': m[1],
                'page': int(m[2]) if m[2] else None,
                'n': int(f[2]),
                'why': f[3].strip(),
                'line': i,
            }
        )
    return out


def judge(found, wants):
    """(found with the reason of the expectation that covers each, the expectations not met)."""
    got = collections.Counter()
    said = []
    for w in found:
        x = next((x for x in wants if w[0] == x['what'] and x['page'] in (None, w[1])), None)
        if x:
            got[x['line']] += 1
        said.append((*w, x['why'] if x else None))
    return said, [(x, got[x['line']]) for x in wants if got[x['line']] != x['n']]


def _sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


def one(job):
    """One book: (name, its differences, tag types that rose or fell)."""
    name, a, b, counts = job
    try:
        if counts:
            found, ca, cb = [], None, None
        elif _sha(a[0]) == _sha(b[0]):
            found, ca, cb = [], {}, {}  # the same file
        else:
            with ProcessPoolExecutor(2) as ex:
                found, ca, cb = compare(*ex.map(Book, (a[0], b[0])))
        if a[1] and b[1]:
            r, xa, xb = record(*(json.load(open(x[1], encoding='utf-8')) for x in (a, b)))
            found += r
            if counts:
                ca, cb = xa, xb
                found += [
                    (f'{"+" if cb[t] > ca[t] else "-"}{t}', None, '')
                    for t in sorted(set(ca) | set(cb))
                    for _ in range(abs(cb[t] - ca[t]))
                ]
        elif counts:
            return name, [('no record.json', None, a[0] if not a[1] else b[0])], {}
        return (
            name,
            found,
            {t: (ca.get(t, 0), cb.get(t, 0)) for t in sorted(set(ca) | set(cb)) if ca.get(t, 0) != cb.get(t, 0)},
        )
    except Exception as e:
        return name, [('could not be read', None, f'{type(e).__name__}: {e}')], {}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--old', nargs='+', required=True)
    ap.add_argument('--new', nargs='+', required=True)
    ap.add_argument('--books', help='only these, with commas between them')
    ap.add_argument('--expect', help='the differences meant')
    ap.add_argument('--jobs', type=int, default=1)
    ap.add_argument('--show', type=int, default=12, help='differences shown of one kind (default 12)')
    ap.add_argument('--counts', action='store_true', help='record.json only')
    a = ap.parse_args(argv)
    A, B, wants = books(a.old), books(a.new), expected(a.expect) if a.expect else []
    if all(len(d) == 1 and os.path.isfile(d[0]) for d in (a.old, a.new)):
        B = dict(zip(A, B.values()))  # two PDFs, whatever their names
    names = [b for b in a.books.split(',') if b] if a.books else sorted(set(A) | set(B))
    if not names:
        sys.exit('no book found')
    jobs = [(b, A[b], B[b], a.counts) for b in names if b in A and b in B]
    bad = 0
    for b in names:
        if b not in A or b not in B:
            bad += 1
            print(f'{b}: MISSING in {"--old" if b not in A else "--new"}')
    if a.jobs > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(a.jobs) as ex:
            res = list(ex.map(one, jobs))
    else:
        res = [one(j) for j in jobs]
    for name, found, types in res:
        said, unmet = judge(found, [x for x in wants if x['book'] == name])
        open_ = [w for w in said if w[3] is None]
        bad += bool(open_ or unmet)
        print(
            f'{name}: '
            + (
                'the same'
                if not said and not unmet
                else f'{len(open_)} not expected, {len(said) - len(open_)} expected'
                + (f', {len(unmet)} expectations not met' if unmet else '')
            )
        )
        for t, (x, y) in types.items():
            print(f'    {t}: {x} → {y}')
        shown = collections.Counter()
        for what, pg, text, why in sorted(said, key=lambda w: w[3] is not None):
            shown[what, why] += 1
            if shown[what, why] <= a.show:
                print(
                    f'  {"expected" if why else "DIFFERENT"} · {what}'
                    + (f' · PDF {pg}' if pg else '')
                    + (f' · "{_clip(text, 200 if what.startswith("Link") else CLIP)}"' if text else '')
                    + (f' · {why}' if why else '')
                )
        for (what, why), n in shown.items():
            if n > a.show:
                print(f'  … {n - a.show} more · {what}')
        for x, n in unmet:
            print(
                f'  NOT MET · line {x["line"]}: {x["what"]}'
                + (f' @ {x["page"]}' if x['page'] else '')
                + f' expected {x["n"]}, found {n}'
            )
    for x in wants:
        if x['book'] not in {j[0] for j in jobs}:
            bad += 1
            print(f'NOT MET · line {x["line"]}: {x["book"]} was not compared')
    print(
        f'{len(names)} books, {bad} with something not expected' if bad else f'{len(names)} books, nothing unexpected'
    )
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
