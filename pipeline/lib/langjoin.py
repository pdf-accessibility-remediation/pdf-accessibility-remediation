"""langjoin.py: how the language step's finder reads a page's words across marked-content runs (#150, #161). Local only.

    langjoin.Structure(pdf)                        the tag tree's facts the joins need (a pikepdf.Pdf, or None)
    langjoin.reading(pno, chars, struct, rules)    -> Reading, or None when the page is read as its runs (today's reading)
    Reading.map(place)                              -> the place on the PDF's own runs (with `segments` when it spans several)

The finder (lib/langcands.book) reads a page as a list of *stretches*: by default each marked-content run is one, as
before. A Reading gives the finder copies of the page's characters, each stretch labelled with a pseudo MCID, and maps
every place the finder makes back to the PDF's own runs and character counts. Character indexes in the PDF never move:
a place's segments are [mcid, first, last] on the real runs, so a space drawn between two pieces stays inside the place.

The rules (`rules`, a set; lib/langcands.RULES):
  join   (#150) OCR-pattern pages (median words per text run at most 1.5: what OpenDataLoader and OCR layers write): runs
         are joined, never split, into stretches. Between two runs a stretch ends at a new line, a change of parent
         element, a gap over GAP x the page's median word gap, a word ending in , ; : . ? !, the first word of a line
         after a line ending in a hyphen (#140's check keeps its half), an opening quote or bracket (not one inside a
         word, nor one before a word of Hawaiian shape: an ʻokina), a note mark in its own run, and a run the tag tree
         keeps apart (not next to the last in its parent's /K, or under spoken text). Inside a word drawn across runs,
         the pieces stay one word when the piece beside the change holds one letter (cut at a dash, slash or quote) or
         when the letters joined are English and a piece is not; otherwise the change is a word break. Pieces with a
         space drawn over the next letter ("prob lems") are one word when English joined. The one-letter join: a single
         letter set apart from its word by under FRAG_GAP em (or a drop cap) is joined back (h4 round 14, reviews 22–26).
         A raised note number in its own run ends the word before it (#227). A word the tag tree or a line change (sideways
         text) cuts is read whole and returned in Reading.unplaced_keys, to be listed, not placed.
  inrun  (#161 A) on other pages, the one-letter join inside one run (a gap or a space character between a first letter
         and the rest). An ordinary place: no executor change.
  cross  (#161 B) on other pages, a word cut across two runs (a letter in its own run; or the reader kept it whole) is
         read with #150's word checks across runs: a note mark or a , ; : . ? ! before the change is a word break; else
         rule 1, then the one-letter join. A word that passes is read whole. It is placed (its two runs one stretch) only
         when the tag tree allows one tag over it: same parent, next to each other in /K, no spoken text in the way, one
         line. A drop cap is read whole and never placed (Patrick, 2026-11-19). A word read whole but not placed is
         returned in Reading.unplaced when its whole spelling is a candidate (#161 addition 3).
"""

import re, statistics, collections, unicodedata
from collections.abc import Collection
from typing import Any

import pikepdf
from lib import ocrwords, tagfix

GAP, FRAG_GAP = 2.0, 0.15
ON_LINE = (
    1 / 3
)  # characters whose heights share this much of the smaller one stand on one line; lines set close share less
SCALE = 1.6  # letters this many times as large as the ones beside them are set in type of another scale; small capitals stay well under it
NOTE_RISE = 0.1  # how far a note number sits above the character before it, in that character's size
OPEN = set('‘“"([{«„‚\'')
ENDS = set(',;:')
STOPS = set('.?!')
HYPH = set('-‐‑­')
PSEUDO = 1_000_000  # pseudo MCIDs of stretches start here (real MCIDs are far smaller)


def is_letter(ch):
    return ch.isalpha() or unicodedata.category(ch) in ('Mn', 'Mc')


# ---------------------------------------------------------------- the tag tree's facts
_DO = re.compile(rb'/([^\s/\[\]<>(){}%]+)\s+Do\b')
_SINGLE = {}


def single_use_forms(pdf):
    """{page: [form XObject]}: the forms holding marked content that the page's own content draws, each drawn once in the
    whole document (from a page or another form). Their runs are tagged the way the page's are (#165); the marks of a form
    drawn in several places are read as before: not at all (apply.py refuses its runs). Counted once per PDF."""
    if _SINGLE.get('pdf') is pdf:
        return _SINGLE['out']  # one entry, holding the PDF itself: an id() can be reused (review 11, L3)

    def xforms(res):
        return {
            str(k): v
            for k, v in ((res or {}).get('/XObject') or {}).items()
            if isinstance(v, pikepdf.Stream) and str(v.get('/Subtype')) == '/Form'
        }

    def raw(c):
        try:
            return (
                b'' if c is None else b'\n'.join(x.read_bytes() for x in (c if isinstance(c, pikepdf.Array) else [c]))
            )
        except Exception:
            return b''

    def res_of(page):
        n_ = page.obj
        for _ in range(30):
            if n_ is None:
                return {}
            if '/Resources' in n_:
                return n_.Resources
            n_ = n_.get('/Parent')
        return {}

    uses, direct = collections.Counter(), {}

    def walk(b, res, depth, pno):
        xs = xforms(res)
        for nm in _DO.findall(b):
            x = xs.get('/' + nm.decode('latin-1'))
            if x is None:
                continue
            uses[x.objgen] += 1
            if depth == 0:
                direct.setdefault(pno, {})[x.objgen] = (x, x.get('/Resources') or res)
            if depth < 4:
                walk(raw(x), x.get('/Resources') or res, depth + 1, pno)

    for pno, page in enumerate(pdf.pages, 1):
        walk(raw(page.obj.get('/Contents')), res_of(page), 0, pno)
    out = {}
    for pno, fs in direct.items():
        keep = [
            x for og, (x, xres) in fs.items() if uses[og] == 1 and tagfix.form_has_mcids(x, xres, raw(x))
        ]  # named too (review 06 §2)
        if keep:
            out[pno] = keep
    _SINGLE.clear()
    _SINGLE.update(pdf=pdf, out=out)
    return out


# #170 (words whose letters sit in a child tag of the same paragraph): a publisher's export can put one letter of a word
# (an accented "ô" drawn in another font) in its own Span inside the paragraph: P [MCID "…Ky", Span [MCID "ô"], MCID "nggi…"].
# Such a child counts as one slot of its parent, so one Span can cover the whole word, when (review 02 M5, review 04 §7):
# its keys are /Type /S /P /K /Pg /C /ID only; its role-mapped type is Span; nothing names its /ID (a table cell's /Headers)
# and nothing else refers to it (a /Ref, a bookmark: anything but its parent, the IDTree and the ParentTree); it holds runs
# only, of letters and marks; and (checked where the place is known) no spoken text on or around its runs, every run of
# it a whole piece of the place. One rule for the finder (Structure) and apply.py (plan_phrase).
CHILD_KEYS = {'/Type', '/S', '/P', '/K', '/Pg', '/C', '/ID'}
HYPHEN_KEYS = CHILD_KEYS | {
    '/ActualText'
}  # #176: a publisher's hyphen Span (spoken text U+00AD) may also carry its spoken text


class ChildRule:
    """letters_child's element checks for one book: why(el) is None when el may be a letters-only child, else why not."""

    def __init__(self, pdf):
        self.pdf, self._why, self._ids, self._refd = pdf, {}, None, None
        st = pdf.Root.get('/StructTreeRoot') if pdf is not None else None
        rm = (st.get('/RoleMap') if st is not None else None) or {}
        self.rm = {str(k).lstrip('/'): str(v).lstrip('/') for k, v in rm.items()}

    def mapped(self, t):
        seen = set()
        while t in self.rm and t not in seen:
            seen.add(t)
            t = self.rm[t]
        return t

    def _scan(self):
        """The /ID strings a table cell's /Headers names (in /A, inline or referenced, a dictionary or an array of them), and
        the elements anything refers to beyond parent, IDTree and ParentTree (lib/strays._referenced), once per book."""
        ids, cands = set(), set()
        for o in self.pdf.objects:
            if not isinstance(o, pikepdf.Dictionary) or '/S' not in o or '/P' not in o:
                continue
            a = o.get('/A')
            for d in list(a) if isinstance(a, pikepdf.Array) else [a]:
                if isinstance(d, pikepdf.Dictionary) and isinstance(d.get('/Headers'), pikepdf.Array):
                    ids |= {bytes(h) for h in d.Headers if isinstance(h, pikepdf.String)}
            if set(map(str, o.keys())) <= HYPHEN_KEYS:
                cands.add(o.objgen)  # #176 review 03 M1: hyphen Spans are scanned too
        from lib import strays

        self._ids, self._refd = ids, strays._referenced(self.pdf, cands)

    def why(self, el):
        og = el.objgen
        if og in self._why:
            return self._why[og]
        w = None
        extra = sorted(set(map(str, el.keys())) - CHILD_KEYS)
        if extra:
            w = 'the child tag carries ' + ', '.join(extra)
        elif self.mapped(str(el.get('/S', '')).lstrip('/')) != 'Span':
            w = 'the child tag is not a Span'
        else:
            k = el.get('/K')
            ks = list(k) if isinstance(k, pikepdf.Array) else ([k] if k is not None else [])
            if not ks or not all(
                isinstance(x, int) or (isinstance(x, pikepdf.Dictionary) and str(x.get('/Type')) == '/MCR') for x in ks
            ):
                w = 'the child tag holds something other than text'
            else:
                if self._ids is None:
                    self._scan()
                if '/ID' in el and bytes(el.ID) in self._ids:
                    w = "a table header names the child tag's ID"
                elif self._refd.get(og):
                    w = 'something refers to the child tag'
        self._why[og] = w
        return w


def why_hyphen(rule, el):
    """#176 (line-end hyphens), review 03 M1: why el, a publisher's tag over a line-end hyphen, can't move whole into the
    word's new Span (None when it can): no keys beyond a letters child's and /ActualText; a Span after the role map; its
    spoken text U+00AD (soft hyphen) or empty, or none; only marked content in /K; no table header names its /ID; nothing
    else refers to it. The run, page, stream, parent and place in /K are checked by apply.py (op_hyphens)."""
    extra = sorted(set(map(str, el.keys())) - HYPHEN_KEYS)
    if extra:
        return "the hyphen's tag carries " + ', '.join(extra)
    if rule.mapped(str(el.get('/S', '')).lstrip('/')) != 'Span':
        return "the hyphen's tag is not a Span"
    if '/ActualText' in el and str(el.ActualText) not in ('\u00ad', ''):
        return "the hyphen's tag has other spoken text"
    k = el.get('/K')
    ks = list(k) if isinstance(k, pikepdf.Array) else ([k] if k is not None else [])
    if not ks or not all(
        isinstance(x, int) or (isinstance(x, pikepdf.Dictionary) and str(x.get('/Type')) == '/MCR') for x in ks
    ):
        return "the hyphen's tag holds something other than text"
    if rule._ids is None:
        rule._scan()
    if '/ID' in el and bytes(el.ID) in rule._ids:
        return "a table header names the hyphen's tag"
    if rule._refd.get(el.objgen):
        return "something refers to the hyphen's tag"
    return None


def letters_only(t):
    """The child's text is letters and marks only (no space, digit or punctuation)."""
    t = t or ''
    return bool(t) and all(unicodedata.category(ch)[0] in 'LM' for ch in t)


class Structure:
    """Built once per book by walking the tag tree from the StructTreeRoot (as apply.py indexes it: an MCID's owner is the
    element whose /K holds it, its page the element's /Pg or an MCR's own), never from the ParentTree alone: some
    auto-tagged PDFs have a tag tree but pages with no /StructParents. Each page's content marks are read when first
    asked. status: 'ok', 'unreadable' (no tag tree, or it could not be read) or 'not given' (no PDF)."""

    def __init__(self, pdf):
        self.pdf, self.par, self.status = pdf, {}, 'not given'
        self.pg_par, self.stm_par, self.streams = {}, {}, {}
        self._parent, self._el, self.rule = {}, {}, None  # #170: each element's parent and object, and the child rule
        self._kids, self._marks = {}, {}
        if pdf is None:
            return
        try:
            st = pdf.Root.get('/StructTreeRoot')
            if st is None or '/K' not in st:
                self.status = 'unreadable'
                return
            pidx = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
            seen, stm = set(), {}

            def key(el):
                return el.objgen if el.objgen != (0, 0) else ('direct', id(el))

            stack = [(k, None) for k in (list(st.K) if isinstance(st.K, pikepdf.Array) else [st.K])]
            while stack:
                el, pg = stack.pop()
                if not isinstance(el, pikepdf.Dictionary) or str(el.get('/Type', '')) in ('/MCR', '/OBJR'):
                    continue
                k_ = key(el)
                if k_ in seen:
                    continue
                seen.add(k_)
                if '/Pg' in el:
                    pg = pidx.get(el.Pg.objgen, pg)
                k = el.get('/K')
                seq = []
                for kid in list(k) if isinstance(k, pikepdf.Array) else ([k] if k is not None else []):
                    if isinstance(kid, int):
                        seq.append(('mcid', pg, int(kid)))
                        if pg is not None:
                            self.par.setdefault((pg, int(kid)), k_)
                    elif isinstance(kid, pikepdf.Dictionary):
                        t = str(kid.get('/Type', ''))
                        if t == '/MCR':
                            kp = pidx.get(kid.Pg.objgen) if '/Pg' in kid else pg
                            seq.append(('mcid', kp, int(kid.MCID)))
                            if kp is not None:
                                # numbered inside a form XObject (/Stm): pdfplumber lists its characters under that number
                                # on the page; kept apart, and used only where the page's own content has no such MCID
                                (stm if '/Stm' in kid else self.par).setdefault((kp, int(kid.MCID)), k_)
                        elif t == '/OBJR':
                            seq.append(('objr',))
                        else:
                            seq.append(('elem', key(kid)))
                            stack.append((kid, pg))
                            self._parent.setdefault(key(kid), k_)
                            self._el[key(kid)] = kid
                    else:
                        seq.append(('other',))
                self._kids[k_] = (
                    seq,
                    '/ActualText' in el,
                    {(s[1], s[2]): i for i, s in enumerate(seq) if s[0] == 'mcid'},
                )
            self.pg_par, self.stm_par = dict(self.par), stm  # #166: kept apart, read by the run's stream (use_streams)
            for k_, v in stm.items():
                self.par.setdefault(k_, v)
            self.status = 'ok' if self.par else 'unreadable'
            self.rule = ChildRule(pdf)
        except Exception:
            self.par, self.status = {}, 'unreadable'

    @property
    def ok(self):
        return self.status == 'ok'

    def use_streams(self, pno, chars):
        """#166: which stream draws each run of page pno (lib/plumb_fix's `mcs` on its characters), so a run drawn in a
        form is owned by the element its /MCR … /Stm names, and a run drawn in the page by its page kid's element (before,
        a page kid won whatever drew the run: a stray page kid then took a form's run)."""
        d = {}
        for c in chars:
            if c.get('mcid') is not None:
                d.setdefault(c['mcid'], c.get('mcs'))
        self.streams[pno] = d

    def _p(self, pno, m):
        d = self.streams.get(pno)
        if d is None or m not in d:
            return self.par.get((pno, m))
        return self.pg_par.get((pno, m)) if d[m] is None else self.stm_par.get((pno, m))

    def child_slot(self, pno, m, run_text=None):
        """#170: (parent key, (index of the child in the parent's kids, index of the run in the child's)) when run m's owner
        is a letters-only child (ChildRule, every kid a run on this page, its text letters and marks when run_text is
        given), else None."""
        e = self._p(pno, m)
        O = self._parent.get(e)
        if e is None or O is None or self.rule is None or not isinstance(e, tuple) or e[0] == 'direct':
            return None
        el = self._el.get(e)
        if el is None or self.rule.why(el):
            return None
        seq, _, ix = self._kids.get(e) or ((), False, {})
        if not seq or any(x[0] != 'mcid' or x[1] != pno for x in seq):
            return None
        if run_text is not None and not letters_only(''.join((run_text.get(x[2]) or '') for x in seq).strip()):
            return None
        oseq = (self._kids.get(O) or ((),))[0]
        j = next((n for n, x in enumerate(oseq) if x[0] == 'elem' and len(x) > 1 and x[1] == e), None)
        return None if j is None else (O, (j, ix.get((pno, m))))

    def slot(self, pno, m, run_text=None):
        """(owner key, position) of run m for one tag over several runs: the run's own element and its index there, or for a
        run in a letters-only child (#170) the child's parent and (the child's index, the run's index in the child)."""
        cs = self.child_slot(pno, m, run_text)
        if cs is not None:
            return cs
        e = self._p(pno, m)
        ix = (self._kids.get(e) or ((), False, {}))[2]
        i = ix.get((pno, m))
        return e, (None if i is None else (i, -1))

    def parent(self, pno, m):
        return self.slot(pno, m)[0]

    def adjacent(self, pno, m1, m2):
        """Runs m1 and m2 of page pno belong to the same element and sit next to each other among its kids (an MCID or an
        MCR each): a title broken at a line end, each line its own run (proposal 20 (b), growth into the adjacent run)."""
        a = self._p(pno, m1)
        if a is None or a != self._p(pno, m2):
            return False
        ix = (self._kids.get(a) or ((), False, {}))[2]
        return (pno, m1) in ix and (pno, m2) in ix and abs(ix[(pno, m1)] - ix[(pno, m2)]) == 1

    def _seq(self, og):
        return self._kids.get(og, (None, True, {}))

    def in_order(self, pno, segs, run_text):
        """apply.py's rule for a place over several runs: one owner, each piece's run after the one before among its kids (a
        letters-only child, #170, is one slot of its parent), and only blank runs of this page between them (run_text:
        {mcid: text})."""
        sl = [self.slot(pno, m, run_text) for m, _, _ in segs]
        own = {o for o, _ in sl}
        if len(own) != 1 or None in own or any(p is None for _, p in sl):
            return False
        seq = (self._kids.get(own.pop()) or ((), False, {}))[0]
        at = [p for _, p in sl]
        if any(b <= a for a, b in zip(at, at[1:])):
            return False
        for a, b in zip(at, at[1:]):
            if a[0] == b[0]:
                continue  # two runs of one child: next to each other inside it
            for k in seq[a[0] + 1 : b[0]]:
                if k[0] != 'mcid' or k[1] != pno or (run_text.get(k[2]) or '').strip():
                    return False
        return True

    def marks(self, pno):
        """{mcid: (own ActualText, under an enclosing ActualText)} from the page's content stream, and from the forms it
        draws that are drawn nowhere else (#165: their runs are tagged like the page's, so spoken text there counts too)."""
        if pno not in self._marks:
            out = {}
            try:
                page = self.pdf.pages[pno - 1]
                from lib import strays  # the page's resources, inherited ones too (review 04 H1)

                srcs = [(page, (strays._res(page) or {}).get('/Properties', {}) or {})]
                srcs += [
                    (f, (f.get('/Resources') or {}).get('/Properties', {}) or {})
                    for f in single_use_forms(self.pdf).get(pno, [])
                ]
                for obj, props in srcs:
                    if obj is page:
                        c_ = page.obj.get('/Contents')
                        raw = b''.join(
                            x.read_bytes()
                            for x in (list(c_) if isinstance(c_, pikepdf.Array) else [c_])
                            if x is not None
                        )
                    else:
                        raw = obj.read_bytes()
                    if b'ActualText' not in raw and not any(
                        isinstance(v, pikepdf.Dictionary) and '/ActualText' in v for v in props.values()
                    ):
                        continue  # no spoken text in these marks: no need to parse the content (speed)
                    stack = []
                    for x in pikepdf.parse_content_stream(obj, 'BDC BMC EMC'):
                        op = str(x.operator)
                        if op == 'BMC':
                            stack.append(False)
                            continue
                        if op == 'EMC':
                            if stack:
                                stack.pop()
                            continue
                        pr = x.operands[1] if len(x.operands) > 1 else None
                        if isinstance(pr, pikepdf.Name):
                            pr = props.get(pr)
                        own = isinstance(pr, pikepdf.Dictionary) and '/ActualText' in pr
                        if isinstance(pr, pikepdf.Dictionary) and '/MCID' in pr:
                            out.setdefault(int(pr.MCID), (own, any(stack)))
                        stack.append(own)
            except Exception:
                out = None
            self._marks[pno] = out
        return self._marks[pno]

    def why_apart(self, pno, ma, mb, run_text):
        """None when one tag may cover runs ma and mb (in that order) on page pno, else the reason: parent, not_adjacent,
        actualtext. run_text: {mcid: text} of the page, so blank runs between may be skipped."""
        if not self.ok:
            return 'parent'
        (pa, sa), (pb, sb) = (
            self.slot(pno, ma, run_text),
            self.slot(pno, mb, run_text),
        )  # #170: a letters-only child is a slot
        if pa is None or pa != pb:
            return 'parent'
        seq, el_at, where = self._seq(pa)
        if seq is None:
            return 'not_adjacent'
        if sa is None or sb is None or sb < sa:
            return 'not_adjacent'
        if sa[0] != sb[0]:
            for s in seq[sa[0] + 1 : sb[0]]:
                if s[0] != 'mcid' or s[1] != pno or (run_text.get(s[2]) or '').strip():
                    return 'not_adjacent'
        if el_at:
            return 'actualtext'
        mk = self.marks(pno)
        if mk is None:
            return 'actualtext'
        for m in (ma, mb):
            o, e = mk.get(m, (False, False))
            if o or e:
                return 'actualtext'
        return None


# ---------------------------------------------------------------- page helpers (h4.py, round 14)
def lines_of(cs):
    out, m, prev = [], 0, None
    for c in cs:
        if prev is not None and abs((c['top'] or 0) - (prev['top'] or 0)) > 0.5 * max(prev.get('size') or 0, 1):
            m += 1
        out.append(m)
        prev = c
    return out


def ocr_pattern(cs):
    per = collections.defaultdict(str)
    for c in cs:
        if c.get('mcid') is not None:
            per[c['mcid']] += c['text'] or ''
    wpr = [len(t.split()) for t in per.values() if t.strip()]
    return bool(wpr) and statistics.median(wpr) <= 1.5


def notes_of(cs, ln):
    med = collections.defaultdict(list)
    base = collections.defaultdict(list)
    for c, l in zip(cs, ln):
        if (c['text'] or '').isalpha():
            med[l].append(c.get('size') or 0)
            base[l].append(c['bottom'] or 0)
    out = set()
    for k, (c, l) in enumerate(zip(cs, ln)):
        if c.get('mcid') is None or not med[l]:
            continue
        ms, mb = statistics.median(med[l]), statistics.median(base[l])
        t = c['text'] or ' '
        if not t.isalpha() and t.strip() and ((c.get('size') or 0) < 0.8 * ms or (c['bottom'] or 0) < mb - 0.25 * ms):
            out.add(k)
    return out


def letters(ws):
    return ''.join(ch for w in ws for c in w for ch in c['text'] if ch.isalpha())


def haw_rest(t):
    """The word after an opening quote read as Hawaiian: marks folded, punctuation around it stripped; a lone vowel counts."""
    t = ''.join(ch for ch in unicodedata.normalize('NFD', t.lower()) if not unicodedata.combining(ch))
    t = t.strip('.,;:!?)]}"”’\'')
    return ocrwords.hawaiian_shape(t) or (len(t) == 1 and t in 'aeiou')


def quote_kept(a, b, g):
    """No break at an opening quote drawn with no gap before it (inside a word), or before a word of Hawaiian shape."""
    if g <= FRAG_GAP * max(b[0].get('size') or 0, 1):
        return True
    return len(b) > 1 and haw_rest(''.join(x['text'] for x in b[1:]))


def _cut(c):
    from lib import langcands

    return c['text'] in langcands.CUT


def _tail(w):
    t = []
    for c in w:
        t = [] if _cut(c) else t + [c]
    return t


def _head(w):
    t = []
    for c in w:
        if _cut(c):
            break
        t.append(c)
    return t


def _nlet(cs_):
    return sum(1 for c in cs_ for ch in c['text'] if is_letter(ch))


def _lets(cs_):
    return ''.join(ch for c in cs_ for ch in c['text'] if ch.isalpha())


def one_letter(cs, ln, words, pos, drop, joins, allow):
    """The one-letter join (h4 round 14, review 24 M6): letters the word reader set apart, joined back. allow(a_char,
    b_char, kind) says whether a link between two words may join (the page's rules: in-run only, cross-run only, or
    both). Joined links are returned in `joins` as (first char of the second word, kind); spaces between go to `drop`."""
    from lib import langcands

    def lone_vowel(cs_):
        return _nlet(cs_) == 1 and unicodedata.normalize('NFD', _lets(cs_).lower())[:1] in tuple('aeiouy')

    def lets_h(cs_):
        return ''.join(ch for c in cs_ for ch in c['text'] if ch.isalpha() or ch in '-‐‑')

    def a_word(cs_):
        return any(len(t) >= 2 and (langcands.in_english(t) or haw_rest(t)) for t in re.split(r'[-‐‑]', lets_h(cs_)))

    def geom(a, b):
        ka, kb = pos[id(a[-1])], pos[id(b[0])]
        if any(not cs[k]['text'].isspace() for k in range(ka + 1, kb)) or not b[0]['text'][:1].isalpha():
            return None
        ta, hb = _tail(a), _head(b)
        if not _nlet(ta) or not _nlet(hb) or not (_nlet(ta) == 1 or _nlet(hb) == 1):
            return None
        L1, B0 = ta[-1], b[0]
        if (
            _nlet(ta) == 1
            and (L1.get('size') or 0) >= 2 * (B0.get('size') or 1)
            and (L1['top'] or 0) - 1 <= (B0['top'] or 0) <= (L1['bottom'] or 0)
            and B0['x0'] - L1['x1'] <= 0.5 * max(B0.get('size') or 0, 1)
        ):
            kind = 'drop cap'
        elif not (ln[ka] == ln[kb] and (B0['x0'] - L1['x1']) <= FRAG_GAP * max(B0.get('size') or 0, 1)):
            return None
        else:
            kind = 'close'
        return kind if allow(a[-1], b[0], kind) else None

    g = [geom(a, b) for a, b in zip(words, words[1:])]
    one = [_nlet(w) == 1 for w in words]
    spaced = [False] * len(words)
    x = 0
    while x < len(words):
        y = x
        while y < len(words) - 1 and one[y] and one[y + 1] and g[y] == 'close':
            y += 1
        if y - x >= 2:
            for z in range(x, y + 1):
                spaced[z] = True
        x = max(y, x + 1)

    def link(n):
        k = g[n]
        if not k or k == 'drop cap' or spaced[n] or spaced[n + 1]:
            return k
        ta, hb = _tail(words[n]), _head(words[n + 1])
        if lone_vowel(ta) and lone_vowel(hb):
            return None
        if lone_vowel(ta) and a_word(hb):
            return None
        if lone_vowel(hb) and a_word(ta):
            return None
        if _nlet(hb) == 1 and _nlet(ta) > 1 and not langcands.in_english(_lets(ta) + _lets(hb)):
            return None
        if _nlet(ta) == 1 and _nlet(hb) == 1 and not langcands.in_english(_lets(ta) + _lets(hb)):
            return None
        return k

    i = 0
    while i < len(words) - 1:
        j, kinds = i, []
        while j < len(words) - 1:
            k = link(j)
            if not k:
                break
            kinds.append(k)
            j += 1
        if j == i:
            i += 1
            continue
        chain = words[i : j + 1]
        for a, b, k in zip(chain, chain[1:], kinds):
            drop.update(range(pos[id(a[-1])] + 1, pos[id(b[0])]))
            b[0]['_join'] = True  # the word reader keeps no break before it (gaptext.breaks, ocrwords.words)
            joins.append((b[0], k, a[-1]))
        i = j


LOCATOR = re.compile(r"([^\W\d_]+(?:[-‐‑'’][^\W\d_]+)*),\d{1,4}(?:[-–,]\d{1,4})*")


def index_locator(form: str, italic: bool = False, extra: Collection[str] = ()) -> bool:
    """An English word with the page numbers of an index drawn against it ("harvest,212"): no word of another language. False in italics and for a word
    that is a candidate by itself (hōe)."""
    from lib import langcands

    m = LOCATOR.fullmatch(form)
    return bool(m) and not italic and langcands.in_english(m[1]) and not langcands.classify(m[1], italic, extra)


# ---------------------------------------------------------------- one page's reading
def off_the_line(x: dict[str, Any], y: dict[str, Any]) -> bool:
    """y stands beside x on its line, but lower (a subscript) or in type of another scale (a large initial, a display letter), so the two are no
    piece of one title. Measured the same way from either side: their heights overlap, and their tops are half the smaller height apart, or one letter is SCALE times the other. False for a
    new line, for the letters of one size on one line (italics, descenders, small capitals), and for a small raised mark (a note number)."""
    small, large = sorted((x, y), key=lambda c: c['bottom'] - c['top'])
    height, most = small['bottom'] - small['top'], large['bottom'] - large['top']
    if height <= 0 or min(x['bottom'], y['bottom']) - max(x['top'], y['top']) < ON_LINE * height:
        return False
    if not (x['x0'] < y['x0'] and y['x0'] - x['x1'] <= most):
        return False  # not beside it: the start of the next line
    if x['text'].isalpha() and y['text'].isalpha() and most >= SCALE * height:
        return True  # a large initial too, whose top is level with the text beside it
    if height < 0.8 * most and small['top'] + small['bottom'] < large['top'] + large['bottom']:
        return False
    return abs(y['top'] - x['top']) >= 0.5 * height


def _meeting(a_chars, b_chars):
    """The last visible character of run a and the first one of run b, or None."""
    x = next((c for c in reversed(a_chars) if c['text'].strip()), None)
    y = next((c for c in b_chars if c['text'].strip()), None)
    return None if x is None or y is None else (x, y)


def run_break_ok(a_chars, b_chars):
    """Two runs, a before b in reading order, meet at a word break (H1 (a), review 24 §6.1): a new line, or on one line a
    space at a's end or b's start. A run change inside a word on one line ("Griefi" | "ng", the fi ligature) is none, nor
    is one to a lowered or much larger neighbor (off_the_line)."""
    met = _meeting(a_chars, b_chars)
    if met is None or off_the_line(*met):
        return False
    x, y = met
    if abs(y['top'] - x['top']) >= 0.5 * max(x['bottom'] - x['top'], 1):
        return True
    return a_chars[-1]['text'].isspace() or b_chars[0]['text'].isspace()


def pieces_fill(real_runs, segs):
    """A place over several runs leaves no other text between its pieces (apply.py's own rule): nothing visible after
    any piece but the last in its run, nor before any piece but the first."""
    for n_, (m, a, b) in enumerate(segs):
        cs = real_runs.get(m) or []
        if (n_ > 0 and ''.join(c['text'] for c in cs[:a]).strip()) or (
            n_ < len(segs) - 1 and ''.join(c['text'] for c in cs[b + 1 :]).strip()
        ):
            return False
    return True


class Reading:
    """A page read in stretches. chars: copies of the page's characters (pseudo MCIDs, `_m` the real MCID, `_k` the index
    in the real run, `_syn` for a space put in at a word break). unplaced: words read whole across runs that no tag can
    cover, whose whole spelling the finder will classify (langcands keeps those that are candidates). break_why: why each
    stretch after the first started ('line', 'gap', 'punct', … on an OCR page; 'run' on another page)."""

    def __init__(self, pno, chars, real_runs, kind):
        self.pno, self.chars, self.real_runs, self.kind = pno, chars, real_runs, kind
        self.runs = collections.defaultdict(list)
        for c in chars:
            if c.get('mcid') is not None:
                self.runs[c['mcid']].append(c)
        self.stretch_of = {}  # pseudo MCID -> 'join' (OCR page, several runs), 'cross' (#161 B) or None
        self.unplaced_keys = {}  # id(first char of the word) -> reason
        self.words = None
        self._wid = None  # id(character) -> the index of its word in self.words (#172's breaks)
        self.break_why = {}  # pseudo MCID -> why that stretch started

    def ends(self, s):
        """The first and last real runs of stretch s (its visible characters), or (None, None)."""
        real = [
            c for c in self.runs.get(s) or () if not c.get('_syn') and c.get('_m') is not None and c['text'].strip()
        ]
        return (real[0]['_m'], real[-1]['_m']) if real else (None, None)

    def adjacent(self, struct, sa, sb):
        """Growth may go from stretch sa into stretch sb (H1 (a), review 24 §6.1): next to each other (stretches of spaces
        between them, such as a run's leading space read as a stretch of its own, don't count), each break between them
        a line break on an OCR page ('line' only: a gap, a phrase end, a quote or a structure break stays) or a run
        change on another page, the two real runs at the break adjacent in one element (Structure.adjacent), and a word
        break there (run_break_ok: a new line, or a space), not a lowered or much larger neighbor (off_the_line)."""
        if struct is None or not struct.ok or sa is None or sb is None or sa == sb:
            return False
        lo, hi = min(sa, sb), max(sa, sb)
        if any(self.ends(s)[0] is not None for s in range(lo + 1, hi)):
            return False  # only stretches of spaces between
        why = 'line' if self.kind == 'ocr' else 'run'
        if any(self.break_why.get(s) != why for s in range(lo + 1, hi + 1)):
            return False
        a, b = self.ends(lo)[1], self.ends(hi)[0]
        if a is None or b is None or a == b or not struct.adjacent(self.pno, a, b):
            return False
        ra, rb = self.real_runs.get(a) or [], self.real_runs.get(b) or []
        if (
            why == 'line'
        ):  # read as a new line from the change of height alone (lines_of): a lowered or larger run changes it too
            met = _meeting(ra, rb)
            return met is None or not off_the_line(*met)
        return run_break_ok(ra, rb)

    def can_map(self, segs, struct=None):
        """A place over these stretch segments maps to the PDF's runs (no real run twice), its pieces fill their runs
        (pieces_fill), and with struct, they follow each other in the tag tree (Structure.in_order): apply.py's rules."""
        q = self.map({'mcid': segs[0][0], 'first': segs[0][1], 'last': segs[0][2], 'segments': segs})
        if q is None:
            return False
        real = q.get('segments') or [[q['mcid'], q['first'], q['last']]]
        if not pieces_fill(self.real_runs, real):
            return False
        return (
            struct is None
            or len(real) < 2
            or struct.in_order(self.pno, real, {m: ''.join(c['text'] for c in rr) for m, rr in self.real_runs.items()})
        )

    def map(self, p):
        """A place on the stretch -> the same place on the PDF's runs: (mcid, first, last) for one run, or with
        `segments` [[mcid, first, last], …] in reading order. A place grown across stretches (H1 (a)) carries stretch
        `segments`: each maps through its stretch, and the real segments join in reading order. None when a run would
        appear twice (not in order)."""
        pseudo = p.get('segments') or [[p['mcid'], p['first'], p['last']]]
        real, per, stretch_of = [], [], []
        for si, (sm, f, l) in enumerate(pseudo):
            cs = self.runs.get(sm)
            if cs is None:
                if len(pseudo) == 1:
                    return p
                return None
            r = [c for c in cs[f : l + 1] if not c.get('_syn')]
            real += r
            per.append((sm, r))
            stretch_of += [si] * len(r)
        if not real:
            return None
        segs, seg_st, ends = (
            [],
            [],
            [],
        )  # the stretch each real segment starts in, and its first and last characters (#172)
        for c, si in zip(real, stretch_of):
            if segs and segs[-1][0] == c['_m']:
                segs[-1][2] = c['_k']
                ends[-1][1] = c
            else:
                segs.append([c['_m'], c['_k'], c['_k']])
                seg_st.append(si)
                ends.append([c, c])
        if len({s[0] for s in segs}) != len(segs):
            return None
        q = dict(p)
        q.pop('segments', None)
        m, f, l = segs[0]
        rr = self.real_runs.get(m) or []
        q.update(mcid=m, first=f, last=l, n=len(rr))
        if len(segs) == 1:
            q['text'] = ''.join(c['text'] for c in rr[f : l + 1])
            q['whole'] = not re.search(r'[^\W_]', ''.join(c['text'] for k, c in enumerate(rr) if k < f or k > l))
        else:
            q['segments'] = segs
            q['text'] = ''.join(c['text'] for s in segs for c in (self.real_runs.get(s[0]) or [])[s[1] : s[2] + 1])
            q['whole'] = False
            # #172 (review 02 M6): "inside" where one of the reading's words has characters on both sides of the boundary (a
            # join), else "word" inside one stretch, and between stretches the finder's own break for them
            if self._wid is None and self.words is not None:
                self._wid = {
                    id(c): n_
                    for n_, w in enumerate(self.words)
                    for c in (w.get('chars') or () if isinstance(w, dict) else w)
                }
            wid = self._wid or {}
            pb = p.get('breaks') or []

            def brk(i):
                a_, b_ = wid.get(id(ends[i][1])), wid.get(id(ends[i + 1][0]))
                if a_ is not None and a_ == b_:
                    return 'inside'
                if seg_st[i] == seg_st[i + 1]:
                    return 'word' if wid else 'inside'
                return pb[seg_st[i + 1] - 1] if seg_st[i + 1] - 1 < len(pb) else 'inside'

            q['breaks'] = [brk(i) for i in range(len(segs) - 1)]
        src = set(q.get('source') or [])
        for sm, r in per:  # a stretch of several runs that the place spans names its reading
            st = self.stretch_of.get(sm)
            if st and len({c['_m'] for c in r}) > 1:
                src.add(st)
        if any(c.get('_join') and c.get('_jin') for c in real):
            src.add('inrun')
        if any(c.get('_join') and not c.get('_jin') for c in real) and self.kind == 'ocr':
            src.add('join')
        if src:
            q['source'] = sorted(src)
        return q


def reading(pno, chars, struct, rules):
    """None when the page is read as its runs (no rule applies). Otherwise a Reading."""
    if not chars or not rules:
        return None
    real_runs = collections.defaultdict(list)
    copies = []
    for c in chars:
        m = c.get('mcid')
        k = None
        if m is not None:
            k = len(real_runs[m])
            real_runs[m].append(c)
        copies.append(dict(c, _m=m, _k=k))
    ocr = ocr_pattern(copies)
    if ocr:
        if 'join' not in rules:
            return None
        return _ocr_page(pno, copies, real_runs, struct)
    if not ({'inrun', 'cross'} & set(rules)):
        return None
    return _other_page(pno, copies, real_runs, struct, rules)


def _words(cs):
    return list(ocrwords.words(cs, lambda _p, _c=cs: _c))


def _flags(cs):
    """What the word reader reads of a page's characters besides themselves (ocrwords.words, gaptext.breaks): `_join` and
    `_soft`. #220 (D1): when the passes before _rebuild drop no character, put in no space and change neither flag, the
    rebuilt page holds the same characters in the same order and the word list is the one already built."""
    return [(c.get('_join'), c.get('_soft')) for c in cs]


def _rule1(words, pos, put_space, notes=None, strict=False):
    """A word drawn across runs: kept whole when the piece beside the change holds one letter (cut at a dash, slash or
    quote), or its letters joined are English and a piece is not; else a word break before the next piece with letters.
    strict (#161 B): a note mark after the change, or , ; : . ? ! before it, is always a word break."""
    from lib import langcands

    for w in words:
        pieces, cur = [], [w[0]]
        for c in w[1:]:
            if c.get('_m') != cur[-1].get('_m'):
                pieces.append(cur)
                cur = [c]
            else:
                cur.append(c)
        pieces.append(cur)
        if len(pieces) == 1:
            continue
        lets = [''.join(ch for c in pc for ch in c['text'] if ch.isalpha()) for pc in pieces]
        english = langcands.in_english(''.join(lets)) and not all(langcands.in_english(x) for x in lets if x)
        lp = [i for i, x in enumerate(lets) if x]
        if strict:
            cut = (
                ENDS | STOPS | langcands.CUT
            )  # #189: a bracket, quote, dash or slash across a run boundary is never a split word
            for i in range(1, len(pieces)):
                a, b = pieces[i - 1], pieces[i]
                if (notes is not None and pos[id(b[0])] in notes) or a[-1]['text'] in cut or b[0]['text'] in cut:
                    put_space.add(pos[id(b[0])])
        for i0, i1 in zip(lp, lp[1:]):
            a, b = pieces[i0], pieces[i1]
            ta, hb = [], []
            for c in a:
                ta = [] if _cut(c) else ta + [c]
            for c in b:
                if _cut(c):
                    break
                hb.append(c)
            single = any(_nlet(pc) == 1 for pc in (ta, hb))
            if single or english:
                continue
            put_space.add(pos[id(b[0])])


def _note_breaks(words, pos, notes, put_space):
    """#227 (163r): a raised note number in its own run ends the word before it ("velunkata" + "43"). The digit has to sit
    higher than the character before it: notes_of also counts a small digit on the baseline ("CO2", a smaller "4" in a line)."""
    for w in words:
        for a, b in zip(w, w[1:]):
            if a.get('_m') == b.get('_m') or pos[id(b)] not in notes or pos[id(a)] in notes or not b['text'].isdigit():
                continue
            if (b['bottom'] or 0) < (a['bottom'] or 0) - NOTE_RISE * max(a.get('size') or 0, 1):
                put_space.add(pos[id(b)])


def _glue(cs, ln, words, pos, drop, cross_only=False):
    """Pieces of one word with a space drawn over the next letter ("prob lems"): one word when English joined."""
    from lib import langcands

    i = 0
    while i < len(words) - 1:
        glued = False
        for n in (3, 2):
            grp = words[i : i + n]
            if len(grp) < n or len({ln[pos[id(w[0])]] for w in grp}) > 1:
                continue
            ok = True
            for a, b in zip(grp, grp[1:]):
                ka, kb = pos[id(a[-1])], pos[id(b[0])]
                if not (a[-1]['text'].isalpha() and b[0]['text'].isalpha()) or kb == ka + 1:
                    ok = False
                    break
                if any(not cs[k]['text'].isspace() for k in range(ka + 1, kb)):
                    ok = False
                    break
                if (b[0]['x0'] - a[-1]['x1']) > FRAG_GAP * max(a[-1].get('size') or 0, 1):
                    ok = False
                    break
                if cross_only and a[-1].get('_m') == b[0].get('_m'):
                    ok = False
                    break
            if not ok:
                continue
            parts = [letters([w]) for w in grp]
            if min(len(x) for x in parts) < 2:
                continue
            if langcands.in_english(''.join(parts)) and not all(langcands.in_english(x) for x in parts):
                for a, b in zip(grp, grp[1:]):
                    drop.update(range(pos[id(a[-1])] + 1, pos[id(b[0])]))
                    b[0]['_join'] = True
                i += n
                glued = True
                break
        if not glued:
            i += 1


def _rebuild(cs, ln, notes, drop, put_space):
    out, oln, onote = [], [], []
    for k, c in enumerate(cs):
        if k in drop:
            continue
        if k in put_space:
            out.append(dict(c, text=' ', x1=c['x0'], _syn=True, _join=False))
            oln.append(ln[k])
            onote.append(False)
        out.append(c)
        oln.append(ln[k])
        onote.append(k in notes)
    return out, oln, onote


def _ocr_page(pno, cs, real_runs, struct):
    ln = lines_of(cs)
    notes = notes_of(cs, ln)
    pos = {id(c): k for k, c in enumerate(cs)}
    words = _words(cs)
    f0 = _flags(cs)
    put_space, drop = set(), set()
    _rule1(words, pos, put_space)
    _note_breaks(words, pos, notes, put_space)
    _glue(cs, ln, words, pos, drop)
    joins = []
    one_letter(cs, ln, words, pos, drop, joins, lambda a, b, kind: True)
    same = not drop and not put_space and _flags(cs) == f0  # #220 (D1): the same characters and flags, the same words
    cs, ln, onote = _rebuild(cs, ln, notes, drop, put_space)
    pos = {id(c): k for k, c in enumerate(cs)}
    if not same:
        words = _words(cs)
    gaps_page = []
    for a, b in zip(words, words[1:]):
        if ln[pos[id(a[-1])]] == ln[pos[id(b[0])]]:
            g = b[0]['x0'] - a[-1]['x1']
            if g >= 0:
                gaps_page.append(g)
    med = statistics.median(gaps_page) if gaps_page else None
    first_of = {pos[id(w[0])]: w for w in words}
    last_before = {}
    for a, b in zip(words, words[1:]):
        last_before[pos[id(b[0])]] = a
    hy_half = set()
    for a, b in zip(words, words[1:]):
        if ln[pos[id(a[-1])]] != ln[pos[id(b[0])]] and a[-1]['text'] in HYPH:
            hy_half.add(id(b[0]))
    run_text = {m: ''.join(c['text'] for c in rr) for m, rr in real_runs.items()}
    R = Reading(pno, cs, real_runs, 'ocr')
    seg, prev_m, prev_note, members = 0, None, False, collections.defaultdict(set)
    brk_why = {}  # position -> why the runs are kept apart: the tag tree, or a line change (a word cut there: unplaced)
    for k, c in enumerate(cs):
        m0 = c.get('_m')
        if c.get('mcid') is None:
            continue
        why = None
        if prev_m is not None and m0 != prev_m:
            if onote[k] or prev_note:
                why = 'note'
            elif k and ln[k] != ln[k - 1]:
                why = 'line'
            elif (
                struct is None
                or not struct.ok
                or struct.slot(pno, prev_m, run_text)[0] != struct.slot(pno, m0, run_text)[0]
            ):
                why = 'parent'
            elif k in first_of and k in last_before:
                a, b = last_before[k], first_of[k]
                g = b[0]['x0'] - a[-1]['x1']
                if med is not None and g > GAP * max(med, 0.5):
                    why = 'gap'
                elif a[-1]['text'] in ENDS:
                    why = 'punct'
                elif a[-1]['text'] in STOPS:
                    why = 'stop'
                elif id(a[0]) in hy_half:
                    why = 'hyphen half'
                elif b[0]['text'] in OPEN and not quote_kept(a, b, g):
                    why = 'quote'
            if why is None:
                apart = struct.why_apart(pno, prev_m, m0, run_text)
                if apart:
                    why = 'structure'
                    brk_why[k] = apart
            elif why == 'parent':
                brk_why[k] = 'parent'
            elif why in ('line', 'note') and ln[k] != ln[k - 1] or why == 'note' and c['text'] in ocrwords.APOSTROPHES:
                brk_why[k] = (
                    'line'  # #227 (163r, 166r): sideways text; an ʻokina there is read as a note mark, on the letter's line or not
                )
        if why:
            seg += 1
            R.break_why[PSEUDO + seg] = why
        c['mcid'] = PSEUDO + seg
        if m0 is not None:
            members[PSEUDO + seg].add(m0)
        if m0 is not None and not c['text'].isspace():
            prev_m = m0
        prev_note = onote[k]
    R.runs = collections.defaultdict(list)
    for c in cs:
        if c.get('mcid') is not None:
            R.runs[c['mcid']].append(c)
    R.stretch_of = {s: 'join' for s, ms in members.items() if len(ms) > 1}
    R.words = words  # the finder reads these words again otherwise (the same characters)
    for w in words:  # a word the tag tree or a line change cuts (runs under different elements, out of order, sideways): read whole, unplaced
        why = next(
            (
                brk_why[pos[id(c)]]
                for i_, c in enumerate(w[1:], 1)
                if pos[id(c)] in brk_why and w[i_ - 1]['text'] not in ENDS | STOPS and w[i_]['text'] not in ENDS | STOPS
            ),
            None,
        )  # never a list label glued on ("a" + ".Labials")
        if why:
            for c in w:
                R.unplaced_keys[id(c)] = why
    return R


def _other_page(pno, cs, real_runs, struct, rules):
    """#161 on a page that isn't an OCR-pattern page: in-run one-letter joins (A) and words across two runs (B)."""
    ln = lines_of(cs)
    notes = notes_of(cs, ln)
    pos = {id(c): k for k, c in enumerate(cs)}
    words = _words(cs)
    f0 = _flags(cs)
    put_space, drop = set(), set()
    cross = 'cross' in rules
    if cross:
        _rule1(words, pos, put_space, notes, strict=True)
    _glue(
        cs, ln, words, pos, drop, cross_only='inrun' not in rules
    )  # "prob lems": English joined (within a run only with inrun)
    joins = []
    from lib import langcands

    last_of = {id(w[-1]): i for i, w in enumerate(words)}

    def touching(i):  # words i and i + 1 drawn with no real gap (a space drawn over the next letter)
        a, b = words[i], words[i + 1]
        return ln[pos[id(a[-1])]] == ln[pos[id(b[0])]] and (b[0]['x0'] - a[-1]['x1']) <= FRAG_GAP * max(
            b[0].get('size') or 0, 1
        )

    def piece_of_english(i):
        """Words i and i + 1 joined are not English, but with the words touching them they are ("geo graph i cal": "i" and
        "cal" are pieces of "geographical", never a word "ical"): such a letter is not joined."""
        if langcands.in_english(letters(words[i : i + 2])):
            return False
        for lo in range(i, max(-1, i - 4), -1):
            if lo < i and not touching(lo):
                break
            for hi in range(i + 1, min(len(words), i + 5)):
                if hi > i + 1 and not touching(hi - 1):
                    break
                if (
                    (lo, hi) != (i, i + 1)
                    and len(letters(words[lo : hi + 1])) >= 4
                    and langcands.in_english(letters(words[lo : hi + 1]))
                ):
                    return True
        return False

    def allow(a, b, kind):
        same = a.get('_m') == b.get('_m')
        if not (('inrun' in rules) if same else (cross and pos[id(b)] not in notes)):
            return False
        if kind != 'drop cap' and a['text'] in ENDS | STOPS:
            return False  # "L. Camacho", "v. Asian", "C., and": a word end (review 06, M2)
        i = last_of.get(id(a))
        return kind == 'drop cap' or i is None or i + 1 >= len(words) or not piece_of_english(i)

    one_letter(cs, ln, words, pos, drop, joins, allow)
    # on these pages the spaces between joined pieces stay where they are (soft: the word reader reads through them):
    # taking them out changes the line's typical gap, and the reader then splits other words ("geo graph ical")
    for k in drop:
        cs[k]['_soft'] = True
    soft = bool(drop)
    drop = set()
    crossing = cross and any(len({c.get('_m') for c in w if c.get('_m') is not None}) > 1 for w in words)
    if not joins and not soft and not put_space and not crossing:
        return None
    for b, kind, a in joins:
        if a.get('_m') == b.get('_m'):
            b['_jin'] = True
        elif kind == 'drop cap':
            b['_drop'] = True
    if cross:  # a word the reader kept whole across runs that is itself a piece of an English word
        for i, w in enumerate(
            words
        ):  # drawn with touching neighbours ("po" "l|iti" "cal"): a word break at the run change
            if len({c.get('_m') for c in w if c.get('_m') is not None}) < 2 or langcands.in_english(letters([w])):
                continue
            spans = []
            if i > 0 and touching(i - 1):
                spans += [(i - 1, i)] + ([(i - 2, i)] if i > 1 and touching(i - 2) else [])
            if i + 1 < len(words) and touching(i):
                spans += [(i, i + 1)] + ([(i, i + 2)] if i + 2 < len(words) and touching(i + 1) else [])
            if i > 0 and i + 1 < len(words) and touching(i - 1) and touching(i):
                spans.append((i - 1, i + 1))
            if any(langcands.in_english(letters(words[lo : hi + 1])) for lo, hi in spans):
                for k_ in range(1, len(w)):
                    if w[k_].get('_m') != w[k_ - 1].get('_m'):
                        put_space.add(pos[id(w[k_])])
    same = not drop and not put_space and _flags(cs) == f0  # #220 (D1): the same characters and flags, the same words
    cs, ln, onote = _rebuild(cs, ln, notes, drop, put_space)
    pos = {id(c): k for k, c in enumerate(cs)}
    if not same:
        words = _words(cs)
    run_text = {m: ''.join(c['text'] for c in rr) for m, rr in real_runs.items()}
    # where a word crosses runs: placed (no stretch break) when one tag may cover it, else read whole, unplaced
    keep = set()
    R = Reading(pno, cs, real_runs, 'other')
    for w in words:
        ms = [c.get('_m') for c in w]
        if len(set(m for m in ms if m is not None)) < 2:
            continue
        why = None
        for i in range(1, len(w)):
            if ms[i] == ms[i - 1] or ms[i] is None or ms[i - 1] is None:
                continue
            if w[i].get('_drop'):
                why = 'drop_cap'
                break
            if not cross:
                why = 'cross_off'
                break
            why = (struct.why_apart(pno, ms[i - 1], ms[i], run_text) if struct is not None else 'parent') or why
            if why:
                break
            if abs(ln[pos[id(w[i])]] - ln[pos[id(w[i - 1])]]) > 0:
                why = 'line'
                break
        if why:
            for c in w:
                R.unplaced_keys[id(c)] = why
        else:
            for i in range(1, len(w)):
                if ms[i] != ms[i - 1]:
                    keep.add(pos[id(w[i])])
    seg, prev_m, members = 0, None, collections.defaultdict(set)
    for k, c in enumerate(cs):
        m0 = c.get('_m')
        if c.get('mcid') is None:
            continue
        if c.get('_soft'):
            c['mcid'] = PSEUDO + seg
            continue  # inside a joined word: never a stretch break
        if prev_m is not None and m0 != prev_m and k not in keep:
            seg += 1
            R.break_why[PSEUDO + seg] = 'run'
        c['mcid'] = PSEUDO + seg
        if m0 is not None:
            members[PSEUDO + seg].add(m0)
        if m0 is not None and not c['text'].isspace():
            prev_m = m0
    R.runs = collections.defaultdict(list)
    for c in cs:
        if c.get('mcid') is not None:
            R.runs[c['mcid']].append(c)
    R.stretch_of = {s: 'cross' for s, ms in members.items() if len(ms) > 1}
    R.words = words
    return R
