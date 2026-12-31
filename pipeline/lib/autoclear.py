"""autoclear.py (#227, wave C2): the few decisions of the AI that the file itself proves, applied without a person's choice. Local code, no AI.

Each is listed under "Records" on the review page with its page, its evidence and what changes, and "Decide this yourself" makes a normal card of
it again. It is never an approval: a decision here has no status, `applied_automatically` counts it, and review.json lists it under `local_auto`,
beside what a person approved and what was accepted without review.

    title_bar       the title in the window's title bar. Every PDF gets this setting, so there is nothing to choose
    blank_picture   a picture that is white in every one of its pixels and stands alone on its page
    page_numbers    a rule that hides page numbers and nothing else, each proven by the book's own count
    optional_numbers   page numbers that no rule of the AI names, proven the same way: an offer of the page, not a card (lib/provennumbers.py)

    optional_numbers(...)       the page numbers that no rule hides and the file proves, for lib/provennumbers.py; nothing is hidden by the list itself
    evidence(...)               {card: row}: what the PDF, the AI's order and its trial run prove. Nothing a person chose is read here
    kept(...)                   the same, read once and kept in _audit/autoclear.json until the PDF, the order, the trial or a rule here changes
    current(rows, ...)          the cards applied automatically now: proven, and touched by no choice, note, addition, problem or open difference
    draft(x, rows, decisions)   the cards a person took over ("Decide this yourself"), as review_decisions.json keeps them
    records(rows, ids, ai)      for review.json
    of(review) / count(review) / words(n)          for the report, "At a Glance" and the release gate
    check_numbers(pdf, path, log)                  for verify.py: whether the finished PDF really skips the page numbers and the blank pictures
    reconcile(records, apply, verify, order)       what the finished PDF hides, against what was proven, both ways: [(card, why)]
    unproven(review) / unproven_words(review)      what report.py found so, for the same readers: such a review isn't approved

Every test fails closed: what can't be read, isn't proven or is contradicted anywhere stays a card. Tests: tests/test_autoclear.py."""

import collections, hashlib, json, os, re, tempfile
from collections.abc import Iterable
from typing import Any, NamedTuple
from lib import bands, gaptext, keeplines, pagenums, plainerrors
from lib.workorder_check import pages_named

VERSION = 2  # of the rules below: a new number reads every book again
# of what check_numbers() writes. 1 counted what it looked at, 2 named it too, and neither says its number: _is_current() tells them apart
CHECK_VERSION = 3
KEY, OUT, COUNT, FILE, OPEN = 'local_auto', 'auto_out', 'applied_automatically', 'autoclear.json', 'local_auto_unproven'
TITLE, BLANK, NUMBERS, OPTIONAL = 'title_bar', 'blank_picture', 'page_numbers', 'optional_numbers'
NAMES = {
    TITLE: 'Title Shown in the Window',
    BLANK: 'Blank Picture',
    NUMBERS: 'Page Numbers',
    OPTIONAL: 'Page Numbers without a Rule',
}
OUTER, APART, SAME_AT, SAME_SIZE, IN_A_ROW = (
    0.15,
    10.0,
    3.0,
    0.1,
    3,
)  # the page's outer part, pt from the text, pt of height, share of the type size, pages that count alike
MANY = 10  # pages that count alike confirm a number that the PDF has no label for
SAME_X = 20.0  # pt between the middles of numbers in one column; odd and even pages have a column each
MOST_PIXELS = 80_000_000  # a larger picture isn't read
SAME_BOX = 0.9  # share of the larger box that both cover when they are one picture: a small one on a scan is another
ROLES = pagenums.NOT_IN | {'Title', 'TOF'}
HEADING = re.compile(r'H[1-6]?$')
OBJ = re.compile(r'\d+ \d+')


class No(Exception):
    """Why a decision isn't proven: it stays a card."""


def _bare(t):
    return re.sub(r'\s+', '', str(t or ''))


def _sha(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str).encode()
    ).hexdigest()[:16]


def _rows(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _objs(x):
    """Every tag an order names, wherever it names it."""
    if isinstance(x, dict):
        return set().union(*map(_objs, x.values())) if x else set()
    if isinstance(x, list):
        return set().union(*map(_objs, x)) if x else set()
    return {x} if isinstance(x, str) and OBJ.fullmatch(x) else set()


def _near(a, b, by):
    return a[0] - by < b[2] and b[0] < a[2] + by and a[1] - by < b[3] and b[1] < a[3] + by  # x0, top, x1, bottom


# ------------------------------------------------------------------ the tags over a run
class Tags:
    """The standard types over a run of the page's own content, from its tag up to the root: read through the PDF's ParentTree and believed only when the
    tag names the run too."""

    def __init__(self, pdf):
        import pikepdf
        from lib import pikeloops  # noqa: F401

        st = pdf.Root.StructTreeRoot
        self.pdf, self.pages, self.tree = pdf, pdf.pages, pikepdf.NumberTree(st.ParentTree)
        self.roles = {str(k)[1:]: str(v)[1:] for k, v in (st.get('/RoleMap') or {}).items()}

    def style(self, n):
        s, seen = str(n.get('/S', ''))[1:], set()
        while s in self.roles and s not in seen:
            seen.add(s)
            s = self.roles[s]
        return s

    def tag(self, p, mcs, mcid):
        """The tag over a run, or None. Text that a form draws is never looked at: such a line stays a card."""
        import pikepdf
        from lib import pikeloops  # noqa: F401

        if mcs is not None or mcid is None:
            return None
        page = self.pages[p - 1]
        try:
            n = self.tree[int(page.StructParents)][mcid]
        except (KeyError, IndexError, AttributeError, TypeError, ValueError):
            return None
        if not isinstance(n, pikepdf.Dictionary):
            return None
        ks = n.get('/K')
        ks = [] if ks is None else list(ks) if isinstance(ks, pikepdf.Array) else [ks]
        mine = [
            k
            for k in ks
            if isinstance(k, int)
            and int(k) == mcid
            or isinstance(k, pikepdf.Dictionary)
            and str(k.get('/Type')) == '/MCR'
            and int(k.get('/MCID', -1)) == mcid
            and '/Stm' not in k
        ]
        return n if len(mine) == 1 else None

    def chain(self, p, mcs, mcid):
        n = self.tag(p, mcs, mcid)
        out = []
        while n is not None and '/S' in n and len(out) < 100:
            out.append(self.style(n))
            n = n.get('/P')
        return out or None

    def names(self, p, mcs, mcid):
        """The object numbers of the same tags, as the AI's order writes them."""
        n = self.tag(p, mcs, mcid)
        out = []
        while n is not None and '/S' in n and len(out) < 100:
            out.append('%d %d' % n.objgen)
            n = n.get('/P')
        return out


# ------------------------------------------------------------------ the title bar
def title_bar(it, last=None):
    """last: the finished result's record. A result whose PDF doesn't show the title, although every PDF should, is for a person."""
    if it.get('ai') is not True:
        raise No('not switched on')
    was = (((last or {}).get('verify') or {}).get('doc') or {}).get('DisplayDocTitle')
    if last and last.get('apply') and was is not True:
        raise No('the finished PDF does not show it')
    return {
        'was': 'The window shows the file name' if it.get('before') is not True else 'The window shows the title',
        'now': 'The window shows the title',
        'evidence': ['Every PDF gets this setting, so the title is shown whatever is chosen here.'],
        'fixed': True,
    }


# ------------------------------------------------------------------ a blank picture
def _draws(pdf, page):
    """What the page's content draws, in order: ('image', name, MCIDs around it, the tags of the content around it) or ('other', operator). Text shown counts as other."""
    import pikepdf
    from lib import pikeloops  # noqa: F401

    out, open_ = [], []
    for ops, op in pikepdf.parse_content_stream(page):
        o = str(op)
        if o in ('BDC', 'BMC'):
            d = ops[1] if len(ops) > 1 else {}
            if isinstance(d, pikepdf.Name):
                d = (page.Resources.get('/Properties') or {}).get(str(d)) or {}
            open_.append(
                (
                    str(ops[0]),
                    int(d['/MCID']) if isinstance(d, pikepdf.Dictionary) and '/MCID' in d else None,
                    isinstance(d, pikepdf.Dictionary) and any(k != '/MCID' for k in d.keys()),
                )
            )
        elif o == 'EMC':
            open_ and open_.pop()
        elif o == 'Do':
            out.append(
                (
                    'image',
                    str(ops[0]),
                    [m for _, m, _ in open_ if m is not None],
                    [t for t, _, more in open_ if t != '/Figure' or more],
                )
            )
        elif o in (
            'S',
            's',
            'f',
            'F',
            'f*',
            'B',
            'B*',
            'b',
            'b*',
            'sh',
            'Tj',
            'TJ',
            "'",
            '"',
            'INLINE IMAGE',
            'BI',
            'EI',
        ):
            out.append(('other', o))
        elif o == 'gs':
            out.append(('other', o))
    return out


def _white(path, p, size):
    """The page's only picture, decoded in full, holds one value, and the page drawn at the picture's own resolution is white everywhere it stands."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    doc = pdfium.PdfDocument(path)
    try:
        page = doc[p - 1]
        ims = [o for o in page.get_objects() if o.type == 3]
        if len(ims) != 1 or len(list(page.get_objects())) != 1:
            raise No('something else is drawn')
        got = ims[0].get_bitmap(render=False).to_numpy()
        if got.shape[1] != size[0] or got.shape[0] != size[1] or got.min() != got.max():
            raise No('it holds a mark')
        l, b, r, t = ims[0].get_bounds()
        scale = max(size[0] / max(r - l, 1), size[1] / max(t - b, 1), 1)
        w, h = page.get_size()
        if w * h * scale * scale > MOST_PIXELS:
            raise No('too large to read')
        if page.render(scale=scale).to_numpy().min() != 255:
            raise No('it is not white')
    finally:
        doc.close()


def blank_picture(it, path, pdf, tags, page, digest, rest, dropped):
    """page: lib/plpages.py's. rest: the tags that the AI's order names anywhere else. dropped: the pages some other decision is about."""
    import pikepdf
    from lib import pikeloops  # noqa: F401

    obj, p = it['ai'].get('obj'), it.get('page')
    if not isinstance(obj, str) or type(p) is not int:
        raise No('no page')
    if obj in rest or p in dropped:
        raise No('another decision is about it')
    n = pdf.get_object(tuple(map(int, obj.split())))
    if not isinstance(n, pikepdf.Dictionary) or tags.style(n) != 'Figure':
        raise No('no picture')
    if any(k in n for k in ('/Alt', '/ActualText', '/E', '/T', '/Ref')):
        raise No('the file says something about it')
    ks = n.get('/K')
    ks = [ks] if not isinstance(ks, pikepdf.Array) else list(ks)
    if (
        len(ks) != 1
        or not isinstance(ks[0], int)
        and not (isinstance(ks[0], pikepdf.Dictionary) and str(ks[0].get('/Type')) == '/MCR' and '/Stm' not in ks[0])
    ):
        raise No('more than one part')
    mcid = int(ks[0]) if isinstance(ks[0], int) else int(ks[0].MCID)
    at = n.get('/Pg') if isinstance(ks[0], int) or '/Pg' not in ks[0] else ks[0].Pg
    if at is None or at.objgen != pdf.pages[p - 1].obj.objgen:
        raise No('on another page')
    over = tags.tag(p, None, mcid)
    if over is None or over.objgen != n.objgen:
        raise No('its content belongs to another tag')
    parent = n.get('/P')
    near = parent.get('/K') if isinstance(parent, pikepdf.Dictionary) else None
    near = list(near) if isinstance(near, pikepdf.Array) else []
    i = next((i for i, k in enumerate(near) if isinstance(k, pikepdf.Dictionary) and k.objgen == n.objgen), None)
    for k in [] if i is None else near[max(0, i - 1) : i + 2]:
        if isinstance(k, pikepdf.Dictionary) and tags.style(k) == 'Caption':
            raise No('it has a caption')
    size = _white_and_alone(pdf, path, p, page, mcid)
    return {
        'was': 'Announced as a picture',
        'now': 'Skipped by screen readers',
        'runs': [[p, None, mcid]],
        'evidence': [
            f'All {size[0] * size[1]:,} pixels of the picture are white.',
            'Nothing else is drawn on the page: no text, no other picture and no link.',
        ],
    }


def _white_and_alone(pdf: Any, path: str, p: int, page: Any, mcid: int | None) -> tuple[int, int]:
    """The size in pixels of the only thing on page p: a picture that is white everywhere. Raises No with what is against it. page: lib/plpages.py's.
    mcid: the marked content that the picture stands in, or None in a finished PDF, where it has to stand in one /Artifact and nothing else."""
    pg = pdf.pages[p - 1]
    if len(pg.get('/Annots') or []):
        raise No('a link or a note stands on it')
    if page.chars:
        raise No('text stands on the page')
    d = _draws(pdf, pg)
    around = ([], ['/Artifact']) if mcid is None else ([mcid], [])
    if len(d) != 1 or d[0][0] != 'image' or d[0][2:] != around:
        raise No('something else is drawn')
    im = pg.Resources.XObject[d[0][1]]
    if (
        str(im.get('/Subtype')) != '/Image'
        or any(k in im for k in ('/SMask', '/Mask', '/Alternates', '/OC', '/SMaskInData', '/OPI'))
        or im.get('/ImageMask') is True
    ):
        raise No('it has a mask or another version')
    size = int(im.Width), int(im.Height)
    if size[0] * size[1] > MOST_PIXELS:
        raise No('too large to read')
    if len(page.images) != 1 or page.images[0].get('mcid') != mcid:
        raise No('another picture')
    _white(path, p, size)
    return size


# ------------------------------------------------------------------ page numbers
def _upright(pg):
    """The page without the sideways text in its margin that the file already hides: no line of the page, though its letters stand at the heights of many."""
    if any(c.get('upright') is False and c.get('tag') == 'Artifact' for c in pg.chars):
        pg.chars = [c for c in pg.chars if c.get('upright') is not False or c.get('tag') != 'Artifact']
    return pg


def _where(x):
    return x.get('page'), x.get('edge'), _bare(x.get('text'))


def _said(it, n, trial, labels):
    """What the trial run and the PDF's page labels say of the rule, before a page is read: ({page, edge, number} of its lines, the proof of each that the
    book gives). n: the rule's number, from 1."""
    r = it['ai']
    lines = [x for x in _rows(trial.get('hidden_lines')) if x.get('card') == n]
    said = trial.get('page_numbers') or {}
    if (
        r.get('band') not in ('top', 'bottom')
        or not isinstance(r.get('regex'), str)
        or r.get('orphans')
        or r.get('type') not in (None, 'Pagination')
    ):
        raise No('not a rule for one edge')
    if not lines:
        raise No('it hides nothing')
    if (it.get('context') or {}).get('notes'):
        raise No('there is something to check')
    for x in lines:
        if (
            not pagenums.alone(x.get('text'))
            or x.get('as') != 'text'
            or any(x.get(k) for k in ('part', 'untagged', 'added', 'kept'))
            or x.get('edge') != r['band']
        ):
            raise No('not a page number alone on its line')
        lab = (labels or {}).get(x['page'])
        if lab is not None and pagenums.alone(str(lab)) != pagenums.alone(x['text']):
            raise No('the PDF names the page differently')
    own = {_where(x) for x in lines}
    if len({x['page'] for x in lines}) != len(lines):
        raise No('two on one page')
    if any(_where(x) in own for x in _rows(trial.get('hidden_odd'))):
        raise No('the trial run names one of them')
    if any(x.get('rule') == n for k in ('added', 'offered') for x in _rows(said.get(k))):
        raise No('more numbers belong to it')
    book = {
        _where(x): x
        for x in _rows(said.get('by_rule'))
        if x.get('rule') == n
        and x.get('way') == 'hidden'
        and x.get('fits') is True
        and (x.get('near') or 0) >= IN_A_ROW
    }
    kinds = collections.defaultdict(set)
    for x in lines:
        v = pagenums.alone(x['text'])
        kinds[v[0]].add(v[1] - x['page'])
    if any(len(c) != 1 for c in kinds.values()):
        raise No('they do not count with the pages')
    if any(
        _where(x) not in book
        and sum(pagenums.alone(y['text'])[0] == pagenums.alone(x['text'])[0] for y in lines) < IN_A_ROW
        for x in lines
    ):
        raise No('nothing confirms the number')
    return own, book


def _figure_boxes(digest: dict) -> dict[int, list]:
    """{page: the boxes of its pictures}, from the audit."""
    out = collections.defaultdict(list)
    for f in _rows(digest.get('figures')) + _rows(digest.get('page_figures')):
        if f.get('bbox_pt'):
            out[f.get('page')].append(f['bbox_pt'])
    return out


def _alone_at_edge(p: int, pg, el: dict, ln: dict, top: bool, tags: Tags, figures: list, rest: set) -> float | None:
    """The points between a number's line and the nearest text of page p, None without any; refused (No) unless the line stands alone at the edge of the
    page. el: pagenums.edge_lines()'s. top: at the top edge. figures: the boxes of the page's pictures. rest: the tags that a decision names."""
    vt, h = pg.vis[1], el['height']
    box = (ln['x0'], ln['top'] + vt, ln['x1'], ln['bottom'] + vt)
    if ln['state'] != 'read' or len(ln['runs']) != 1:
        raise No('partly hidden, or in several parts')
    if ln['tags'] & ROLES or any(HEADING.match(t) for t in ln['tags']):
        raise No('in a heading, a list, a table or another structure')
    if set(tags.names(p, *ln['runs'][0])) & rest:
        raise No('another decision is about its tag')
    outermost = ln['i'] == (0 if top else el['rows'] - 1)
    in_the_margin = ln['bottom'] <= OUTER * h if top else ln['top'] >= (1 - OUTER) * h
    if not outermost or not in_the_margin:
        raise No('not at the edge of the page')
    run = tuple(ln['runs'][0])
    text = [c for c in pg.chars if c['text'].strip() and c.get('tag') != 'Artifact']
    num = [c for c in text if (c.get('mcs'), c.get('mcid')) == run]
    others = [c for c in text if (c.get('mcs'), c.get('mcid')) != run]
    if _bare(''.join(c['text'] for c in sorted(num, key=lambda c: c['x0']))) != _bare(ln['text']):
        raise No('its tag holds more')
    sizes, feet = [c['size'] or 0 for c in num], [c['bottom'] for c in num]
    if max(sizes) > (1 + SAME_SIZE) * min(sizes) or max(feet) - min(feet) > 1:
        raise No('raised or mixed')
    gap = min((c['top'] - box[3] if top else box[1] - c['bottom'] for c in others), default=None)
    if gap is not None and gap < APART:
        raise No('too near the text')
    pictures = [(i['x0'], i['top'], i['x1'], i['bottom']) for i in pg.images] + list(figures)
    if any(_near(box, b, APART) for b in pictures):
        raise No('beside a picture')
    next_ = (min if top else max)(others, key=lambda c: c['top'], default=None)
    if next_ is not None and set(tags.chain(p, next_.get('mcs'), next_.get('mcid')) or ['Table']) & {
        'Table',
        'Figure',
        'Formula',
    }:
        raise No('beside a table')
    if sum(pagenums.alone(x['text']) is not None for x in el['lines']) != 1:
        raise No('a second number on the page')
    return gap


def page_numbers(it, n, rules, trial, pages, tags, labels, digest, rest):
    """pages: {page: lib/plpages.py's}. The rule is cleared as a whole or not at all, by its own lines only: another rule's lines, or another rule's
    proof, never count for it."""
    r = it['ai']
    own, book = _said(it, n, trial, labels)
    pats = [
        (i, q, gaptext.rule_patterns(q['regex']))
        for i, q in enumerate(rules, 1)
        if isinstance(q, dict) and isinstance(q.get('regex'), str)
    ]
    takes = lambda rxs, ln: any(rx.fullmatch(t) for rx in rxs for t in (' '.join(ln['words']), ''.join(ln['words'])))
    figures = _figure_boxes(digest)
    found = {}
    for p in pages_named(r['pages']):
        if p not in pages:
            raise No('a page could not be read')
        pg = pages[p] = _upright(pages[p])
        vt, vb = pg.vis[1], pg.vis[3]
        edges = bands.edge_tops(pg.chars, vt, vb)
        el = pagenums.edge_lines(pg, p, tags.chain)
        for ln in el['lines']:
            if (
                ln['state'] == 'hidden'
                or bands.reach(r['band'], ln['top'] + vt, vt, vb, edges) is None
                or not takes(next(rx for i, _, rx in pats if i == n), ln)
            ):
                continue
            for i, q, rxs in pats:
                if (
                    i != n
                    and p in pages_named(q['pages'])
                    and (
                        q.get('band') not in ('top', 'bottom')
                        or bands.reach(q['band'], ln['top'] + vt, vt, vb, edges) is not None
                    )
                    and takes(rxs, ln)
                ):
                    raise No('another rule takes the same line')
            if p in found:
                raise No('it takes two lines of one page')
            found[p] = (pg, el, ln)
    if {(p, r['band'], _bare(ln['text'])) for p, (_, _, ln) in found.items()} != own:
        raise No('the rule and its trial run differ')
    out, counts = [], collections.defaultdict(list)
    for p, (pg, el, ln) in sorted(found.items()):
        h, v, top = el['height'], pagenums.alone(ln['text']), r['band'] == 'top'
        gap = _alone_at_edge(p, pg, el, ln, top, tags, figures[p], rest)
        counts[v[0]].append((ln['size'], ln['top'] if top else h - ln['bottom']))
        out.append(
            {
                'page': p,
                'text': ln['text'],
                'edge': r['band'],
                'run': [p, *ln['runs'][0]],
                'gap': None if gap is None else round(gap, 1),
                'rule': n,
            }
        )
    sizes, ats = zip(*(c for cs in counts.values() for c in cs))
    if max(ats) - min(ats) > SAME_AT or max(sizes) > (1 + SAME_SIZE) * min(sizes):
        raise No('not at one height, or not in one size')
    for x in out:
        if b := book.get(_where(x)):
            x['near'] = b['near']
    gaps = [x['gap'] for x in out if x['gap'] is not None]
    one = len(out) == 1
    edge = 'top' if r['band'] == 'top' else 'bottom'
    say = [
        f'{"The line holds" if one else f"Each of the {len(out)} lines holds"} only a page number, alone at the {edge} of its page'
        + (f', at least {int(min(gaps))} points from the text.' if gaps else '.'),
        ('It counts' if one else 'They count')
        + ' as the pages do'
        + (
            f', like the page numbers of at least {min(x["near"] for x in out if "near" in x)} pages nearby that the file already hides.'
            if any('near' in x for x in out)
            else '.'
        ),
    ]
    return {
        'was': 'Read aloud',
        'now': 'Skipped by screen readers',
        'evidence': say,
        'pages': sorted(found),
        'runs': [x['run'] for x in out],
        'lines': [{k: x[k] for k in ('page', 'text', 'edge')} for x in out],
    }


# ------------------------------------------------------------------ the page numbers that no rule of the AI hides (lib/morenumbers.py)
class Found(NamedTuple):
    """A page number that stands alone at the edge of its page, with what other numbers are compared with. row: as the proof lists it."""

    row: dict[str, Any]
    counts: tuple[str, int]  # the kind of number, and how far it runs ahead of its page
    at: float  # points from the edge of the page
    middle: float
    size: float
    labelled: bool  # the PDF's own label for the page is the same number


def _label_agrees(x: dict, labels: dict | None) -> bool:
    """Whether the PDF's own label for the page is this number. No: the PDF has no label for it. A label that says something else refuses the number,
    whatever the rest of the book says."""
    label = (labels or {}).get(x['page'])
    if label is None:
        return False
    if pagenums.alone(str(label)) != pagenums.alone(x['text']):
        raise No('the PDF names the page differently')
    return True


def _backs(other: Found, one: Found) -> bool:
    return (
        other.row['page'] != one.row['page']
        and other.row['edge'] == one.row['edge']
        and other.counts == one.counts
        and abs(other.at - one.at) <= SAME_AT
        and max(other.size, one.size) <= (1 + SAME_SIZE) * min(other.size, one.size)
    )


def _peers(one: Found, found: list[Found]) -> list[Found]:
    """The numbers of other pages that back this one: at the same edge, as far from it, in the same type size, and counting the same way."""
    return [other for other in found if _backs(other, one)]


def _backing(one: Found, found: list[Found]) -> str:
    """What the book says for one number, or No. Its place has to be the place of other page numbers, and the PDF's label for the page or MANY pages
    (its own among them) have to confirm how it counts."""
    peers = _peers(one, found)
    if len({other.row['page'] for other in peers if abs(other.middle - one.middle) <= SAME_X}) < IN_A_ROW:
        raise No('no other page numbers stand in the same place')
    if one.labelled:
        return 'the PDF gives this page the same number'
    pages = len({other.row['page'] for other in peers}) + 1
    if pages < MANY:
        raise No('nothing confirms the number')
    return f'the numbers on {pages} pages stand in the same place and count the same way'


def optional_numbers(
    path: str, trial: dict | None, digest: dict, labels: dict | None = None, ai: dict | None = None
) -> dict:
    """{'proven': [{page, text, edge, at, gap, evidence}], 'left': [{page, text, edge, why}]} for the page numbers that apply.py's trial run offers to hide
    (`page_numbers.offered`) without a rule of the AI: proven when the number stands alone at the edge of its page, as page_numbers() asks of a rule's
    lines, in the place and the type size of page numbers on other pages, and the book confirms it. Every other one stays with the person.

    path: the PDF the trial run read. labels: {page: its label}, None for a PDF without any. This list hides nothing, and evidence() does
    not hold it: lib/provennumbers.py makes the offer that is applied automatically, and lib/morenumbers.py writes its numbers into the work order."""
    offered = _rows(((trial or {}).get('page_numbers') or {}).get('offered'))
    out = {'proven': [], 'left': []}
    if not offered:
        return out
    named = {o for k, v in (ai or {}).items() if k != 'artifacts' for o in _objs(v)}
    named |= {x.get('obj') for x in _rows(((ai or {}).get('artifacts') or {}).get('elements'))}
    figures, found = _figure_boxes(digest or {}), []
    times = collections.Counter(x.get('page') for x in offered)
    try:
        import pikepdf
        from lib import pikeloops  # noqa: F401

        with pikepdf.open(path) as pdf:
            tags, pages = Tags(pdf), _read(pdf, path, sorted({x['page'] for x in offered}))
            for x in offered:
                try:
                    if times[x['page']] > 1:
                        raise No('a second number on the page')
                    found.append(_optional(x, pages, tags, figures, named, labels))
                except No as e:
                    out['left'].append({**_shown(x), 'why': str(e)})
    except Exception as e:  # what can't be read isn't proven
        plainerrors.note('the numbers offered to be hidden could not be read', e)
        return {'proven': [], 'left': [{**_shown(x), 'why': 'could not be read'} for x in offered]}
    for one in found:
        try:
            why = _backing(one, found)
        except No as e:
            out['left'].append({**_shown(one.row), 'why': str(e)})
        else:
            alone = f'The line holds only a page number, alone at the {one.row["edge"]} of its page.'
            out['proven'].append({**one.row, 'evidence': [alone, f'{why[0].upper()}{why[1:]}.']})
    return out


def _shown(x: dict) -> dict:
    return {k: x.get(k) for k in ('page', 'text', 'edge')}


def _optional(x: dict, pages: dict, tags: Tags, figures: dict, named: set, labels: dict | None) -> Found:
    """The number, found again alone at the edge of its page, or No."""
    p, top = x['page'], x.get('edge') == 'top'
    value = pagenums.alone(x.get('text'))
    if value is None or x.get('edge') not in ('top', 'bottom'):
        raise No('not a page number alone on its line')
    pg = pages[p] = _upright(pages[p])
    el = pagenums.edge_lines(pg, p, tags.chain)
    half = el['height'] / 2
    lines = [ln for ln in el['lines'] if _bare(ln['text']) == _bare(x['text']) and (ln['bottom'] <= half) == top]
    if len(lines) != 1:
        raise No('the line is not found again')
    line = lines[0]
    gap = _alone_at_edge(p, pg, el, line, top, tags, figures[p], named)
    row = {**_shown(x), 'at': x.get('at'), 'gap': None if gap is None else round(gap, 1)}
    return Found(
        row,
        (value[0], value[1] - p),
        line['top'] if top else el['height'] - line['bottom'],
        (line['x0'] + line['x1']) / 2,
        line['size'] or 0,
        _label_agrees(x, labels),
    )


# ------------------------------------------------------------------ every card of a review
def _wanted(items, trial):
    """The rules worth opening the PDF for: those whose lines in the trial run are lone numbers."""
    by = collections.defaultdict(list)
    for x in _rows(trial.get('hidden_lines')):
        by[x.get('card')].append(x)
    for it in items:
        if it.get('key') != 'artifacts' or it['loc'][1] != 'text_rules' or not isinstance(it.get('ai'), dict):
            continue
        n = it['loc'][2] + 1
        r = it['ai']
        if (
            by[n]
            and r.get('regex')
            and r.get('band') in ('top', 'bottom')
            and not r.get('orphans')
            and all(pagenums.alone(x.get('text')) and not x.get('untagged') for x in by[n])
        ):
            yield it, n


def _read(pdf, path, want):
    """{page: lib/plpages.py's}. A few pages are read from a file of their own: opening a long PDF for its text can take far longer than reading them."""
    import pikepdf
    from lib import pikeloops  # noqa: F401
    from lib import pagework, plpages

    if len(want) >= pagework.LEAST or 2 * len(want) > len(pdf.pages):
        return dict(zip(want, pagework.each(plpages.reading, (path,), want)))
    with tempfile.TemporaryDirectory(prefix='autoclear-') as d, pikepdf.new() as few:
        for p in want:
            few.pages.append(pdf.pages[p - 1])
        at = os.path.join(d, 'pages.pdf')
        few.save(at, object_stream_mode=pikepdf.ObjectStreamMode.disable)
        with plpages.reading(at) as one:
            return {p: one(i) for i, p in enumerate(want, 1)}


def evidence(items, digest, ai, trial, path=None, adds=(), labels=None, last=None, why=None):
    """{card: {rule, version, label, page, was, now, evidence, adds, ...}}. path: the PDF the decisions were made on. trial: apply.py's trial run of the
    AI's order. adds: the page's addable entries; those about the same lines or pictures are named in `adds`, and one of them takes the card back.
    why: a dict that takes the reason for each card looked at and left alone."""
    out = {}
    why = {} if why is None else why
    adds = [a for a in adds if isinstance(a, dict) and a.get('id')]

    def tried(it, rule, f):
        try:
            got = f()
        except No as e:
            why[it['id']] = str(e)
            return
        except Exception as e:
            plainerrors.note(f'{it["id"]} could not be read', e)
            why[it['id']] = 'could not be read'
            return
        out[it['id']] = {
            'rule': rule,
            'version': VERSION,
            'label': NAMES[rule],
            'page': it.get('page'),
            'adds': [],
            **got,
        }

    for it in items:
        if it['id'] == 'document.display_doc_title':
            tried(it, TITLE, lambda: title_bar(it, last))
    trial = trial or {}
    numbers = list(_wanted(items, trial))
    blanks = [
        it
        for it in items
        if it.get('key') == 'artifacts'
        and it['loc'][1] == 'elements'
        and isinstance(it.get('ai'), dict)
        and re.search(r'\bblank\b|\bscan\b|background', str(it['ai'].get('label') or ''), re.I)
    ]
    if not (numbers or blanks) or not path or not os.path.isfile(path):
        return out
    import pikepdf
    from lib import pikeloops  # noqa: F401

    named = collections.Counter(o for k, v in (ai or {}).items() for o in (_objs(v) if k != 'artifacts' else ()))
    elements = collections.Counter(x.get('obj') for x in _rows(((ai or {}).get('artifacts') or {}).get('elements')))
    dropped = {
        p
        for k in ('page_figures', 'text_pages', 'page_readings', 'deferrals')
        for x in _rows((ai or {}).get(k))
        for p in ([x['page']] if type(x.get('page')) is int else [])
        + [q for q in x.get('pages') or [] if type(q) is int]
    }
    dropped |= {a.get('page') for a in adds if a.get('kind') in ('text_page', 'page_readings')}
    rules = ((ai or {}).get('artifacts') or {}).get('text_rules') or []
    try:
        with pikepdf.open(path) as pdf:
            N = len(pdf.pages)
            tags = Tags(pdf)
            given = {p: v for p, v in (labels or {}).items()} if '/PageLabels' in pdf.Root else None
            for it, n in list(numbers):  # the quick tests first: many pages are read for those that pass them
                try:
                    _said(it, n, trial, given)
                except No as e:
                    why[it['id']] = str(e)
                    numbers.remove((it, n))
            want = sorted(
                {p for it, _ in numbers for p in pages_named(it['ai']['pages']) if 1 <= p <= N}
                | {it['page'] for it in blanks if type(it.get('page')) is int and 1 <= it['page'] <= N}
            )
            pages = _read(pdf, path, want)
            for it in blanks:
                rest = set(named) | {o for o, c in elements.items() if c > 1}
                tried(it, BLANK, lambda: blank_picture(it, path, pdf, tags, pages[it['page']], digest, rest, dropped))
            for it, n in numbers:
                tried(
                    it,
                    NUMBERS,
                    lambda: page_numbers(it, n, rules, trial, pages, tags, given, digest, set(named) | set(elements)),
                )
    except Exception as e:
        plainerrors.note('the blank pictures and page numbers could not be read', e)
        for it in [*blanks, *(i for i, _ in numbers)]:
            out.pop(it['id'], None)
            why[it['id']] = 'could not be read'
        return out
    for k, row in out.items():
        at = {(x['page'], x['edge'], _bare(x['text'])) for x in row.get('lines') or []}
        obj = k.split(':', 1)[1] if row['rule'] == BLANK else None
        n = int(k.rsplit(':', 1)[1]) + 1 if row['rule'] == NUMBERS else None
        for a in adds:
            o = a.get('offer') or {}
            if (
                at
                and o.get('page')
                and (o['page'], o.get('edge'), _bare(o.get('text'))) in at
                or n
                and a.get('kind') == NUMBERS
                and n in (o.get('rule'), o.get('rejected'))
                or obj
                and (
                    a.get('target') == obj
                    or a.get('page') == row['page']
                    and a.get('kind') in ('page_figures', 'text_page')
                )
            ):
                row['adds'].append(a['id'])
        row['adds'].sort()
    return out


def kept(folder, items, digest, ai, trial, path=None, adds=(), labels=None, last=None):
    """evidence(), read again only when something it read has changed. folder: the review's _audit."""
    at = os.path.join(folder, FILE)
    src = (ai or {}).get('source') or {}
    try:
        st = os.stat(path) if path else None
    except OSError:
        st = None
    fits = (
        bool(st) and _file(path) == src.get('sha256') if src.get('sha256') else bool(st)
    )  # another PDF than the one the decisions were made on proves nothing
    if not fits:
        path = None
    ids = [a.get('id') for a in adds if isinstance(a, dict)]
    key = _sha(
        [
            VERSION,
            src.get('sha256') if path else None,
            ai,
            trial,
            sorted(map(str, ids)),
            {str(k): v for k, v in (labels or {}).items()},
            ((last or {}).get('verify') or {}).get('doc'),
            bool((last or {}).get('apply')),
        ]
    )
    try:
        old = json.load(open(at, encoding='utf-8'))
    except (OSError, ValueError):
        old = None
    if isinstance(old, dict) and old.get('key') == key and isinstance(old.get('rows'), dict):
        return old['rows']
    why = {}
    rows = evidence(items, digest or {}, ai, trial, path, adds, labels, last, why)
    try:
        with open(at + '.part', 'w', encoding='utf-8') as f:
            json.dump({'key': key, 'version': VERSION, 'rows': rows, 'left': why}, f, ensure_ascii=False, indent=1)
        os.replace(at + '.part', at)
    except OSError:
        pass  # it is worked out again the next time
    return rows


def source_fits(path: str | None, digest: dict | None, ai: dict | None) -> bool:
    """Whether the PDF at `path` is the one that the order was made for and that the audit read. Without the order's SHA-256 nothing says so."""
    made_for = ((ai or {}).get('source') or {}).get('sha256')
    audited = ((digest or {}).get('source') or {}).get('sha256')
    if not made_for or audited and audited != made_for or not path or not os.path.isfile(path):
        return False
    return _file(path) == made_for


def _file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


# ------------------------------------------------------------------ with what a person chose
def draft(
    x: Any, rows: dict | None, decisions: dict | None = None, additions: Any = (), known: Iterable[str] = ()
) -> dict[str, bool]:
    """The cards a person took over: those the page says, and every one that holds a choice (also one among the additions), so that clearing the choice
    leaves a card to decide. known: the ids that can be taken over although nothing proves them now. The proof may be back at the next start, and what
    a person took over stays a person's."""
    on = {k for k, v in x.items() if v is True} if isinstance(x, dict) else set()
    on |= {f'add:{a.get("kind")}:{a.get("target")}' for a in _rows(additions)}
    chosen = {k for k in rows or {} if k in on or ((decisions or {}).get(k) or {}).get('status')}
    return {k: True for k in sorted(chosen | on & set(known))}


def current(rows, decisions=None, additions=(), out=None, problems=None, differs=None):
    """The cards applied automatically now, in the order of the rows. review/page.html autoNow() is the same test."""
    ds, out = decisions or {}, out or {}
    made = {f'add:{a.get("kind")}:{a.get("target")}' for a in additions or [] if isinstance(a, dict)}
    bad = {p.get('card') for p in _rows((problems or {}).get('fields'))} | {
        c for p in _rows((problems or {}).get('conflicts')) for c in p.get('cards') or []
    }
    open_ = {str(o.get('key') or '').split(':', 1)[-1] for o in _rows((differs or {}).get('open'))}
    return [
        k
        for k, r in (rows or {}).items()
        if r.get('version') == VERSION
        and k not in out
        and k not in bad
        and k not in open_
        and not (ds.get(k) or {}).get('status')
        and not str((ds.get(k) or {}).get('note') or '').strip()
        and not made & set(r.get('adds') or [])
    ]


def _same(r):
    return [r.get(k) for k in ('label', 'regex', 'band', 'pages')] if isinstance(r, dict) else None


def records(rows, ids, ai=None):
    """ai: the AI's order. A hiding rule is recorded with what it says (`hides`): its number changes when a person rejects a rule before it."""
    rules = ((ai or {}).get('artifacts') or {}).get('text_rules') or []
    at = lambda k: int(k.rsplit(':', 1)[1])
    return [
        {
            'id': k,
            **{
                f: rows[k][f]
                for f in ('rule', 'version', 'label', 'page', 'pages', 'was', 'now', 'evidence', 'lines', 'runs')
                if rows[k].get(f) is not None
            },
            **({'hides': _same(rules[at(k)])} if rows[k]['rule'] == NUMBERS and at(k) < len(rules) else {}),
        }
        for k in ids
        if k in (rows or {})
    ]


# ------------------------------------------------------------------ for the steps after the review
def of(review):
    """The records of a finished review: review.json, or record.json review.workorder."""
    return [x for x in _rows((review or {}).get(KEY)) if x.get('id')] if isinstance(review, dict) else []


def count(review):
    return len(of(review))


def words(n):
    return (
        f'{n} {"decision" if n == 1 else "decisions"} applied automatically, without an individual review' if n else ''
    )


def unproven(review):
    return _rows((review or {}).get(OPEN)) if isinstance(review, dict) else []


def unproven_words(review):
    n = len(unproven(review))
    return f'{n} automatic {"decision" if n == 1 else "decisions"} not confirmed in the finished PDF' if n else ''


def _hidden_numbers(log: dict | None) -> list[dict]:
    """The page numbers without a rule that apply.py's log says are hidden. A rule may hide them too, when a person changed one."""
    said = (log or {}).get('page_numbers') or {}
    return _rows(said.get('added')) + _rows(said.get('by_rule'))


def _state(page: Any, row: dict) -> str:
    """What the finished PDF does with a page number: 'hidden', 'read' or 'lost' (not found on its page). Found as _optional() found it. page: lib/plpages.py's."""
    page = _upright(page)
    seen = pagenums.edge_lines(page, row['page'], lambda p, stream, mcid: None if mcid is None else ('tagged',))
    half = seen['height'] / 2
    lines = [
        line
        for line in seen['lines']
        if _bare(line['text']) == _bare(row['text']) and (line['bottom'] <= half) == (row['edge'] == 'top')
    ]
    if not lines:
        return 'lost'
    return 'hidden' if all(line['state'] == 'hidden' for line in lines) else 'read'


def _rule_numbers(log: dict | None) -> list[dict]:
    """The page numbers that apply.py's log says a rule hid, each alone on its line. A running head in words is left out: _state() finds numbers only.
    A line that a person keeps readable is among them (_kept_lines()): the log lists it with the rule all the same."""
    return [
        x
        for x in _rows((log or {}).get('hidden_lines'))
        if x.get('card')
        and not any(x.get(k) for k in ('added', 'read', 'part'))
        and keeplines.number_only(str(x.get('text') or ''))
    ]


def _kept_lines(log: dict | None) -> set[tuple]:
    """The lines that a person keeps readable, as _where() gives them."""
    return {_where(x) for x in _rows((log or {}).get('lines_kept')) if x.get('choice') != 'hide'}


def _shared(a: tuple, b: tuple) -> float:
    """How much of the larger of two boxes (x0, top, x1, bottom) both cover."""
    wide, high = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    larger = max((box[2] - box[0]) * (box[3] - box[1]) for box in (a, b))
    return max(wide, 0) * max(high, 0) / larger if larger > 0 else 0


def _picture_state(page: Any, box: list[float]) -> str:
    """What the finished PDF does with the picture that stood in this box of its page: 'hidden', 'read' (a tag announces it), 'unmarked' (it is neither) or
    'lost' (no picture stands there). page: lib/plpages.py's."""
    there = [i for i in page.images if _shared((i['x0'], i['top'], i['x1'], i['bottom']), tuple(box)) >= SAME_BOX]
    if not there:
        return 'lost'
    if any(i.get('tag') != 'Artifact' and i.get('mcid') is not None for i in there):
        return 'read'
    return 'hidden' if all(i.get('tag') == 'Artifact' for i in there) else 'unmarked'


def check_numbers(pdf: Any, path: str, log: dict | None) -> dict[str, Any] | None:
    """For verify.py: what apply.py hid without a person's choice, looked at in the finished PDF itself, or None when there is nothing to look at.
    pdf: the finished PDF, open; path: its file.

        version             CHECK_VERSION: such a result has to be complete, and a part that is missing from it is no older result (_is_current())
        checked, problems   the book's proven page numbers that no rule names: how many, and [{page, text, edge, state}] of those not hidden
        lines               the same for the page numbers that a rule hides
        pictures            the same for the pictures on pages without text (apply.py's `hidden_pictures`): [{page, obj, state}]

    What was looked at is named, so that reconcile() can tell it from what was not:
        covered             in the first and in `lines`: [[page, edge, text]] of every number looked at
        kept                in `lines`: [{page, text, edge}] of the numbers that a person keeps readable, which are not looked at
        blank, not_blank    in `pictures`: [[page, obj]] of each hidden picture that is white in every pixel and alone on its page, asked again of the
                            finished page, and [{page, obj, why}] of the others. A person may hide a picture that isn't blank: only the record of a
                            blank picture asks for this"""
    hidden = _hidden_numbers(log)
    rows = [x for x in hidden if (x.get('auto') or x.get('group') == 'sure') and not x.get('read')]
    lines, pictures = _rule_numbers(log), _rows((log or {}).get('hidden_pictures'))
    if not (hidden or lines or pictures):
        return None
    readable = _kept_lines(log)
    kept, lines = [x for x in lines if _where(x) in readable], [x for x in lines if _where(x) not in readable]
    pages = _read(pdf, path, sorted({x['page'] for x in (*rows, *lines, *pictures)}))

    def looked_at(numbers: list[dict]) -> dict[str, Any]:
        states = [(x, _state(pages[x['page']], x)) for x in numbers]
        return {
            'checked': len(numbers),
            'problems': [{**_shown(x), 'state': state} for x, state in states if state != 'hidden'],
            'covered': [list(_where(x)) for x in numbers],
        }

    return {
        'version': CHECK_VERSION,
        **looked_at(rows),
        **({'lines': {**looked_at(lines), 'kept': [_shown(x) for x in kept]}} if lines or kept else {}),
        **({'pictures': _pictures_seen(pdf, path, pages, pictures)} if pictures else {}),
    }


def _pictures_seen(pdf: Any, path: str, pages: dict[int, Any], pictures: list[dict]) -> dict[str, Any]:
    problems: list[dict] = []
    blank: list[list] = []
    not_blank: list[dict] = []
    for x in pictures:
        named = {'page': x['page'], 'obj': x['obj']}
        state = _picture_state(pages[x['page']], x['box'])
        if state != 'hidden':
            problems.append({**named, 'state': state})
            continue
        try:
            _white_and_alone(pdf, path, x['page'], pages[x['page']], None)
            blank.append([x['page'], x['obj']])
        except No as why:
            not_blank.append({**named, 'why': str(why)})
        except Exception as e:
            plainerrors.note(f'the picture {x["obj"]} could not be read', e)
            not_blank.append({**named, 'why': 'it could not be read'})
    return {'checked': len(pictures), 'problems': problems, 'blank': blank, 'not_blank': not_blank}


NOT_LOOKED_FOR = 'unknown: its lines could not be looked for in the finished PDF'
ANNOUNCED = 'the picture is still announced'
NOT_LOOKED_AT = 'unknown: the picture could not be looked at in the finished PDF'
INCOMPLETE = 'unknown: the check of the finished PDF is incomplete'
NO_LINES = 'unknown: the record names no lines'


def _is_current(found: dict) -> bool:
    """Whether a result of check_numbers() is of the kind that names what it looked at. One key of that kind is enough, so that a result with a part
    missing is an incomplete one, never an older one that claims less."""
    lines, pictures = _part(found, 'lines'), _part(found, 'pictures')
    return (
        'version' in found
        or 'covered' in found
        or not {'covered', 'kept'}.isdisjoint(lines)
        or not {'blank', 'not_blank'}.isdisjoint(pictures)
    )


def _part(found: dict, name: str) -> dict:
    part = found.get(name)
    return part if isinstance(part, dict) else {}


def _numbers_looked_at(part: dict) -> set[tuple] | None:
    """The numbers that a current result names in this part, as _where() gives them, or None when the part is missing or contradicts itself: it counts
    exactly the numbers it names, and each problem is one of them, in a state that _state() gives."""
    covered, problems = part.get('covered'), part.get('problems')
    if not isinstance(covered, list) or not isinstance(problems, list) or part.get('checked') != len(covered):
        return None
    if not all(isinstance(x, (list, tuple)) and all(isinstance(v, (int, str)) for v in x) for x in covered):
        return None
    named = {tuple(x) for x in covered}
    if all(isinstance(x, dict) and _where(x) in named and x.get('state') in ('read', 'lost') for x in problems):
        return named
    return None


def _not_said_hidden(wanted: set, rows: list[dict]) -> set:
    """The lines of a record that these rows of apply.py's log don't say are hidden. A row about a line that is still read, or hidden in part, says
    the contrary."""
    open_ = [x for x in rows if x.get('read') or x.get('part')]
    return wanted - {_where(x) for x in rows} | wanted & {_where(x) for x in open_}


def _not_hidden(wanted: set, missed: set, found: dict, name: str | None = None) -> str:
    """Why the lines of a record are not all hidden, or ''. wanted: its lines, as _where() gives them. missed: those that apply.py's log doesn't
    list as hidden. found: what check_numbers() saw in the finished PDF; name: the part of it about such lines, None for the first one. A current result
    has to be complete and to name every line of the record. An older one doesn't say what it looked at, so only the problems it lists count."""
    if not wanted:
        return NO_LINES
    part = _part(found, name) if name else found
    state = {_where(x): x.get('state') for x in _rows(part.get('problems'))}
    read = missed | {x for x in wanted if state.get(x) == 'read'}
    lost = {x for x in wanted - read if state.get(x) == 'lost'}
    kept, unseen, incomplete = set(), set(), False
    if _is_current(found):
        covered = _numbers_looked_at(part)
        incomplete = covered is None or _numbers_looked_at(found) is None
        incomplete = incomplete or bool(name) and not isinstance(part.get('kept'), list)
        kept = wanted & {_where(x) for x in _rows(part.get('kept'))} - read
        unseen = set() if incomplete else wanted - read - lost - kept - (covered or set())
    said = [
        (read, 'still read'),
        (lost, 'not found in the finished PDF'),
        (kept, 'left for screen readers by a person'),
        (unseen, 'missing from the check of the finished PDF'),
    ]
    why = ' and '.join(
        f'{len(lines)} of its lines {"is" if len(lines) == 1 else "are"} {what}' for lines, what in said if lines
    )
    return why or (INCOMPLETE if incomplete else '')


def _still_read(row: dict, apply: dict | None, verify: dict | None = None) -> str:
    """Why the finished PDF doesn't bear out page numbers that no rule names, or ''. verify: with what check_numbers() found in the finished PDF. A result
    from before that check has only apply.py's log to ask."""
    wanted = {_where(x) for x in row.get('lines') or []}
    found = (verify or {}).get('hidden_numbers') or {}
    if found.get('error'):
        return NOT_LOOKED_FOR
    return _not_hidden(wanted, _not_said_hidden(wanted, _hidden_numbers(apply)), found)


def _picture_announced(obj: str, apply: dict | None, verify: dict | None) -> str:
    """Why the finished PDF doesn't bear out that a blank picture is hidden and still blank, or ''. A log from before apply.py listed such pictures
    (`hidden_pictures`) claims nothing. With one that lists them, a current result has to prove this picture. An older one didn't ask whether a picture is
    blank: it counts for what it did look at, whether each listed picture is hidden."""
    if 'hidden_pictures' not in (apply or {}):
        return ''
    found = (verify or {}).get('hidden_numbers') or {}
    seen = _part(found, 'pictures')
    states = {x.get('state') for x in _rows(seen.get('problems')) if x.get('obj') == obj}
    if 'read' in states:
        return ANNOUNCED
    if states:
        return 'unknown: the picture was not found hidden in the finished PDF'
    if whys := sorted({str(x.get('why')) for x in _rows(seen.get('not_blank')) if x.get('obj') == obj}):
        return f'unknown: the picture is not proven blank in the finished PDF ({"; ".join(whys)})'
    listed = _rows((apply or {}).get('hidden_pictures'))
    wanted = {(x.get('page'), obj) for x in listed if x.get('obj') == obj}
    if not wanted or not seen or found.get('error'):
        return NOT_LOOKED_AT
    if not _is_current(found):
        looked = isinstance(seen.get('problems'), list) and seen.get('checked') == len(listed)
        return '' if looked else NOT_LOOKED_AT
    parts = [seen.get(k) for k in ('problems', 'blank', 'not_blank')]
    if not all(isinstance(x, list) for x in parts) or seen.get('checked') != sum(map(len, parts)):
        return INCOMPLETE
    if _numbers_looked_at(found) is None:
        return INCOMPLETE
    return '' if all(list(x) in seen['blank'] for x in wanted) else NOT_LOOKED_AT


def reconcile(rows, apply=None, verify=None, order=None):
    """[(card, why)]: the records that the finished PDF doesn't bear out. apply: apply.py's log; verify: verify.py's; order: the work order that was applied,
    whose own numbers the log gives the hiding rules. A log that doesn't list the hidden lines says nothing about them, and nothing is claimed: `unknown` in
    the reason. The same for a picture that isn't in the log's list of the tags it hid (`artifact_elements`): no refusal is no proof. A line that is hidden like a running head beside the rule (`added`) isn't the rule's.
    A line that the log lists as still read, or as hidden in part, is no hidden line. Whatever the log says, what check_numbers() saw in the finished PDF
    counts, and what it should have looked at and didn't is `unknown`, as is all of a result that is incomplete (_is_current()). A result from before it
    looked at them has only the log."""
    out = []
    lines = (apply or {}).get('hidden_lines')
    no = _rows((apply or {}).get('rejected')) + _rows((apply or {}).get('failed'))
    step = any(x.get('op') == 'artifacts' for x in _rows((apply or {}).get('failed')))
    rules = [_same(r) for r in ((order or {}).get('artifacts') or {}).get('text_rules') or []]
    for r in rows:
        if r['rule'] == TITLE and ((verify or {}).get('doc') or {}).get('DisplayDocTitle') is not True:
            out.append((r['id'], 'the finished PDF does not show the title'))
        elif r['rule'] == OPTIONAL:
            why = _still_read(r, apply, verify)
            if why:
                out.append((r['id'], why))
        elif r['rule'] == NUMBERS:
            if not isinstance(lines, list):
                out.append((r['id'], 'unknown: the finished PDF does not list its hidden lines'))
                continue
            n = int(r['id'].rsplit(':', 1)[1]) + 1
            if order is not None and r.get('hides'):
                if r['hides'] not in rules:
                    out.append((r['id'], 'its rule is not in the work order that was applied'))
                    continue
                n = rules.index(r['hides']) + 1
            mine = [x for x in _rows(lines) if x.get('card') == n and not x.get('added')]
            then = {_where(x) for x in r.get('lines') or []}
            found = (verify or {}).get('hidden_numbers') or {}
            why = _not_hidden(then, _not_said_hidden(then, mine), found, 'lines')
            why = why or (NOT_LOOKED_FOR if found.get('error') else '')
            if why:
                out.append((r['id'], why))
            if more := {_where(x) for x in mine if not x.get('read')} - then:
                out.append((r['id'], f'it hides {len(more)} more than was proven'))
        elif r['rule'] == BLANK:
            ref = re.compile(
                r'(?<!\d)%s,? %s(?!\d)' % tuple(r['id'].split(':', 1)[1].split())
            )  # apply.py writes both "18 0" and "(18, 0)"
            if step or any(ref.search(json.dumps(x, ensure_ascii=False)) for x in no):
                out.append((r['id'], ANNOUNCED))
            elif r['id'].split(':', 1)[1] not in ((apply or {}).get('artifact_elements') or []):
                out.append((r['id'], 'unknown: the list of hidden pictures does not name it'))
            elif why := _picture_announced(r['id'].split(':', 1)[1], apply, verify):
                out.append((r['id'], why))
    return out
