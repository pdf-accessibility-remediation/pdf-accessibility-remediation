"""review/addform.py: "Add a word form" in the review page's "Languages" section (#176 round 08, item 13; report 06 §10
with review 07 §2). A person types a word or phrase as the PDF prints it; Search.find() lists every place it occurs in
the PDF's text, any word at all, not only the finder's candidates, and says which places can take a language tag. The
person ticks places and picks a language; the addition is checked again when it is applied (core.add_entries) against
the same search, so no place the search did not give is ever tagged, and no AI request is made.

    s = Search(pdf, lp, labels=…, held=…, rewritten=…, doc_lang=…, row_of=…)
    s.find('Tale of Genji')   -> {state: empty | listed | held | not_found | found, …}

How places are found:
- the pages: each page's text (PDFium, read once per server), marks and case folded, holds the phrase's words in a row
  (a word broken by a hyphen at a line end read joined);
- the places: the finder's own word splitter on those pages only (lib/langcands.book with only=), words in a row, case
  ignored and marks kept, a line-end hyphen joined as the finder joins it; places in the shape every word form's places
  have (segments when a place spans runs, #172), so apply.py places them and verify checks them as any other;
- what can't take a tag, said in place of the tick box: a word drawn in two pieces the joined reading can't map; a page
  apply.py refuses for language (a run not in the tag tree, part of a word on a page rewritten from OCR); a place overlapping a row's place
  (mcsplit refuses overlaps, which would cost that row's tag too, review 07 §2.1).
"""

import re, threading, unicodedata, collections
from contextlib import closing

SHOWN = 200  # places listed at once (review 07 §2.2); "Select all" takes every one
CONTEXT = 10  # words of context on each side (round 22, Patrick: 10, was 6); the row's own line is apart
CONTEXT_PIECES = 25  # round 26 (Patrick): at most this many pieces on each side, words or not


def norm(text):
    """The form as recorded: NFC, single spaces."""
    return ' '.join(unicodedata.normalize('NFC', str(text or '')).split())


def unapos(text):
    """The text without apostrophes (' ’ ‘ ʼ, round 28, Patrick; the ʻokina, U+02BB, is a letter and stays): "Ton'ishō",
    "Ton’ishō" and "Tonishō" match. Review 25 L2: a mark inside a word of Hawaiian shape is an ʻokina printed as a quote (langcands.apos_drop), kept: "pa‘u" is not "pau"."""
    from lib import langcands

    return ''.join(langcands.apos_drop(w) for w in re.split(r'(\s+)', str(text or '')))


def key(text):
    """Two forms are the same word form when this is equal: case, spacing and apostrophes ignored (round 28), marks kept
    (review 07 §2.3)."""
    return unapos(norm(text).casefold().replace(' ', ''))


def fold(text):
    """Marks, case and apostrophes removed, for the page filter and for "Found with different letters"."""
    d = unicodedata.normalize('NFD', unapos(text)).casefold()
    return unicodedata.normalize('NFC', ''.join(c for c in d if not unicodedata.combining(c)))


_NONWORD = re.compile(r"[^\wʻʼ'’‘ʻ]+")


def _page_fold(t):
    """A page's text for the filter: folded, every run of non-word characters one space, and a hyphen at a line end
    joined ("infor-\\nmation")."""
    t = re.sub('[-­‐]\\s*[\\r\\n]+\\s*|[￾\x02]\\s*', '', fold(t))  # PDFium marks a line-end hyphen U+FFFE
    return ' ' + _NONWORD.sub(' ', t).strip() + ' '


def part_of_run(chars, m, a, b):
    """True when the place (characters a to b of run m) leaves letters or digits of its run outside it: on a page whose
    text is rewritten from OCR, apply.py tags whole words only (#215)."""
    cs = [c for c in chars if c.get('mcid') == m]
    return bool(re.search(r'[^\W_]', ''.join(c['text'] for k, c in enumerate(cs) if k < a or k > b)))


def is_word(piece):
    """Round 26 (Patrick): a piece counts as a word of context when it holds at least one letter, in any script (Chinese
    and Japanese characters are letters too); numbers and punctuation are shown as printed but not counted."""
    return any(c.isalpha() for c in str(piece))


def side(w, i, step):
    """Where the context on one side of a place ends: walking from piece i in direction step (-1 before, 1 after), the
    pieces up to the CONTEXT-th word, at most CONTEXT_PIECES pieces (an index line of page numbers doesn't run on).
    Returns a slice bound: the first piece's index before the place, one past the last piece's after it."""
    words = taken = 0
    end = i - step
    while 0 <= i < len(w) and words < CONTEXT and taken < CONTEXT_PIECES:
        taken += 1
        end = i
        if is_word(w[i]):
            words += 1
        i += step
    return end if step < 0 else end + 1


def place_id(rows):
    """One occurrence's stable id from its rows ([page, mcid, first, last], or [page, segments(, breaks)] across runs):
    the same after any later search of the same PDF."""
    out = []
    for r in rows:
        if isinstance(r[1], int):
            out.append(f'{r[0]}:{r[1]}.{r[2]}-{r[3]}')  # [page, mcid, first, last]
        else:
            out.append(f'{r[0]}:' + '+'.join(f'{m}.{a}-{b}' for m, a, b in r[1]))
    return ';'.join(out)


_PDFIUM = threading.Lock()  # pdfium in this process, when no server lock is given


class Search:
    """One per review server (the PDF opened once, about ten seconds on a long book). find() is cached per form and safe
    from several request threads.
    lp: the AI's language_parts (forms and rows): its forms are "already listed", its rows' places may not be overlapped.
    labels: {page: printed label}. held: the word forms the language step held back. rewritten: pages whose text apply.py
    rewrites from OCR (no language tag there). row_of(form key) -> {id, group, index} of an existing row, for the page."""

    def __init__(
        self, pdf, lp=None, labels=None, held=(), rewritten=(), doc_lang=None, row_of=None, untag=None, corrected=None
    ):
        self.pdf, self.labels, self.doc_lang, self.row_of = pdf, labels or {}, doc_lang, row_of
        # #215 (Patrick's answer 5): {page: {text, base}}, a person's corrections of the OCR text: their words are searched
        # too (the page filter reads the corrected text beside PDFium's), and found where apply.py writes them
        # (lib/langcands.corrected_words), so a corrected word the finder didn't list can be added
        self.corrected = {
            p: c for p, c in (corrected or {}).items() if isinstance(c, dict) and str(c.get('text') or '').strip()
        }
        self._cfold = {p: _page_fold(c['text']) for p, c in self.corrected.items()}
        self.rewritten = set(rewritten or ())
        self.untag = dict(untag or {})  # review 25 E: (page, MCID) -> why a tag can't reach that run, in words
        self.lock, self.cache = threading.Lock(), {}
        self.pdfium_lock = _PDFIUM  # final round: the review server passes its render_lock (pdfium is not thread-safe)
        # round 22 (Patrick, item 10): the PDF is read in parts, each by whoever needs it first: the server's preload (in
        # the background, a page at a time, waiting while fg says a page image, Acrobat boxes or a search is under way) or
        # a search, which reads only what it lacks. fg: the server's foreground gate (wait_idle()), None outside a server.
        self.fg, self._closed = None, False
        self._texts, self._pdoc = None, None  # pdfium's text per page, read under pdfium_lock (which guards both)
        self._PL, self._pl_lock = None, threading.Lock()  # plpages.Lazy: each page read when first used
        self._pdf, self._struct, self._pk = None, None, threading.Lock()  # pikepdf and the tag tree: one user at a time
        self._flat, self._flat_lock = (
            None,
            threading.Lock(),
        )  # #227 (319): the PDF again, for read_parts, which needs no tag tree and so waits for none
        self._runs = {}  # round 30: page -> {run: its characters}, for row_italic
        lp = lp or {}
        from lib import langreq

        forms = lp.get('forms') or [] if langreq.has_forms(lp) else []
        self.listed = {}
        for f in forms:
            if isinstance(f, dict) and f.get('form'):
                self.listed.setdefault(key(f['form']), f)
        self.held = {key(h): h for h in held or () if isinstance(h, str)}
        self.by_key = {f.get('key') or f.get('form'): f for f in forms if isinstance(f, dict)}
        self.rows = collections.defaultdict(list)  # (page, mcid) -> [(first, last, form)] of the forms a person decides
        decide = set(langreq.to_decide(forms))  # review 09 M1: a form tagged or with a row on the page; a form the AI
        for page, segs, fi in langreq.rows(lp):  # left untagged with no row (English, a name) blocks no addition
            if fi not in decide:
                continue
            f = forms[fi] if 0 <= fi < len(forms) else {}
            for m, a, b in segs:
                self.rows[(page, m)].append((a, b, f.get('form') or '', f.get('key') or f.get('form') or ''))

    def _text_pages(self, background=False):
        """Every page's folded text (pdfium), one page per hold of pdfium_lock, so a page image waits for one page at most.
        In the background, waits before each page while the server's foreground work is under way."""
        while True:
            if background:
                self._pause()
            if self._texts is not None and self._pdoc is None and not self._closed:
                return self._texts  # all read (_pdoc is set before _texts)
            with self.pdfium_lock:  # never beside the page images' pdfium (a crash, exit 133, on bikol);
                if self._closed:
                    raise RuntimeError('closed')
                if self._texts is not None and self._pdoc is None:
                    return self._texts  # every object closed under it
                import pypdfium2 as pdfium
                from lib import pdfium_fix  # noqa: F401

                if self._pdoc is None:
                    self._pdoc = pdfium.PdfDocument(self.pdf)
                    self._texts = [None] * len(self._pdoc)
                i = self._texts.index(None)
                with (
                    closing(self._pdoc[i]) as pg,
                    closing(pg.get_textpage()) as tp,
                ):  # #227: closed under the lock after an error too
                    self._texts[i] = _page_fold(tp.get_text_range())
                if None not in self._texts:
                    self._pdoc.close()
                    self._pdoc = None

    def _pages(self):
        with self._pl_lock:
            if self._closed:
                raise RuntimeError('closed')  # review 23 L2: never a handle opened after close()
            if self._PL is None:
                from lib import plumb_fix, plpages  # noqa: F401

                self._PL = plpages.Lazy(self.pdf)
            return self._PL

    def _tree(self):
        """(pikepdf, langjoin.Structure); the caller holds self._pk."""
        if self._closed:
            raise RuntimeError('closed')  # review 23 L2
        if self._pdf is None:
            import pikepdf
            from lib import langjoin, pikeloops  # noqa: F401

            self._pdf = pikepdf.open(self.pdf)
            self._struct = langjoin.Structure(self._pdf)
        return self._pdf, self._struct

    def read_parts(self, objs):
        """#227 (319): {object: {parts: [{page, text, box}] in the order they are read, vis: {page: its visible area}}} for tables and lists
        (lib/flatgroups.Tree). One that can't be read has no parts."""
        from lib import flatgroups

        PL, out = self._pages(), {}
        with self._flat_lock:
            if self._closed:
                raise RuntimeError('closed')
            if self._flat is None:
                import pikepdf
                from lib import pikeloops  # noqa: F401

                pdf = pikepdf.open(self.pdf)
                self._flat = flatgroups.Tree(pdf, PL.pages, {p.obj.objgen[0]: n for n, p in enumerate(pdf.pages, 1)})
            for obj in objs:
                try:
                    parts = self._flat.parts(obj)
                except Exception:
                    parts = []
                out[obj] = {
                    'parts': parts,
                    'vis': {p: [round(v, 1) for v in PL.pages[p - 1].vis] for p in sorted({x['page'] for x in parts})},
                }
        return out

    def _pause(self):
        if self._closed:
            raise RuntimeError('closed')
        if self.fg is not None:
            self.fg.wait_idle(stop=lambda: self._closed)  # review 23 L2: a close ends the wait at once
        if self._closed:
            raise RuntimeError('closed')

    def preload(self):
        """Round 22 (item 10): read what a search needs before the first one, in the background: every page's text, the
        tag tree, then each page's characters, a page at a time, giving way to the server's foreground work before each.
        Returns the seconds it took, or None when it stopped (the server closing, or the PDF unreadable)."""
        import time

        t = time.time()
        try:
            self._text_pages(background=True)
            self._pause()
            with self._pk:
                self._tree()
            PL = self._pages()
            for n in PL.missing():
                self._pause()
                PL.page(n)
        except Exception:
            return None
        return round(time.time() - t, 1)

    def _load(self):
        """What a search reads from: the parts the preload has read, and what it lacks read now."""
        texts = self._text_pages()
        with self._pk:
            pdf, struct = self._tree()
        return {'PL': self._pages(), 'pdf': pdf, 'texts': texts, 'struct': struct}

    def row_italic(self, page, segs):
        """Round 30 (+ mixed italics): how a row's place ([[run, first, last], …] on a page) is printed in italics, by
        the finder's rule (langcands.italic_font) on its characters' fonts: True when every non-space character is
        italic, False when none is, [[chunk_lower, is_italic], …] when mixed (e.g. italic + upright multi-word form),
        or None when its characters can't be read."""
        from lib import langcands

        try:
            runs = self._runs.get(page)
            if runs is None:
                runs = collections.defaultdict(list)
                for c in self._pages().pages[page - 1].chars:
                    if c.get('mcid') is not None:
                        runs[c['mcid']].append(c)
                self._runs[page] = runs
        except Exception:
            return None
        cs = [c for m, a, b in segs for c in runs.get(m, [])[a : b + 1] if (c.get('text') or '').strip()]
        if not cs:
            return None
        flags = [bool(langcands.italic_font(c.get('fontname'))) for c in cs]
        if all(flags):
            return True
        if not any(flags):
            return False
        out = []
        for c, it in zip(cs, flags):
            ch = unicodedata.normalize('NFC', c['text']).lower()
            if out and out[-1][1] == it:
                out[-1][0] += ch
            else:
                out.append([ch, it])
        return out

    def close(self):
        self._closed = True
        with self.pdfium_lock:  # a text read stopped between pages: its document closed here,
            if self._pdoc is not None:
                self._pdoc.close()
                self._pdoc = None  # under the lock, never by the garbage collector
        with self._pk:
            if self._pdf is not None:
                self._pdf.close()
                self._pdf = None
        with self._flat_lock:
            if self._flat is not None:
                self._flat.pdf.close()
                self._flat = None
        with self._pl_lock:  # after _closed is set, _pages() opens no new handle
            if self._PL is not None:
                self._PL.close()

    def find(self, text):
        k = key(text)
        with self.lock:
            if k not in self.cache:
                self.cache[k] = self._find(text)
            return self.cache[k]

    def occurrences(self, text):
        """Round 18: every place a listed word form occurs, with its context, for a row whose places a person chooses (a
        form the AI found to vary). find() answers "already listed" for such a form."""
        k = ('occ', key(text))
        with self.lock:
            if k not in self.cache:
                self.cache[k] = self._find(text, listed=False)
            return self.cache[k]

    def _find(self, text, listed=True):
        from lib import langcands

        form = norm(text)
        words = langcands.phrase_words(form)
        if not words:
            return {'state': 'empty', 'form': form}
        k = key(form)
        ai_left = None
        if k in self.listed and listed:
            f = self.listed[k]
            row = self.row_of(f) if self.row_of else None
            if row is None and self.row_of and not f.get('tag') and not f.get('current'):
                # listed, but no row: the AI left it untagged (a name, part of English), so nobody decides it on the page. Its
                # places are listed like any search's (review 07 §2.2 and §2.4 apply); its own untagged rows are no overlap
                ai_left = {'why': f.get('why'), 'form': f.get('form')}
            else:
                return {'state': 'listed', 'form': form, 'listed': f.get('form'), 'row': row}
        if k in self.held and ai_left is None:  # review 09 M2: held back (never sent to the AI) has no row: its places
            ai_left = {'held': True, 'form': self.held[k]}  # are listed, and it is added as a form of its own
        o = self._load()
        cjk = len(words) == 1 and langcands._is_cjk(words[0]) and not langcands.LATIN.search(words[0])
        want = fold(words[0]) if cjk else ' ' + ' '.join(_NONWORD.sub(' ', fold(w)).strip() for w in words) + ' '
        pages = {
            n
            for n, t in list(enumerate(o['texts'], 1)) + list(self._cfold.items())
            if want in (t.replace(' ', '') if cjk else t)
        }  # CJK: inside a run of characters; #215: a corrected page's text too
        if not pages:
            return {'state': 'not_found', 'form': form, 'variants': []}
        with self._pk:
            return self._found(form, words, k, ai_left, o, pages)  # pikepdf: one user at a time (the preload too)

    def _found(self, form, words, k, ai_left, o, pages):
        from lib import langcands

        corr = {p: c for p, c in self.corrected.items() if p in pages}
        res = langcands.book(
            o['PL'],
            pages=pages,
            doc_lang=self.doc_lang,
            grow=True,
            pdf=o['pdf'],
            only=words,
            spoken={'corrected': corr} if corr else None,
        )
        ws = res['words']
        occ = collections.OrderedDict()
        for p in res['places']:
            occ.setdefault((p['page'], p.get('occ')), []).append(p)
        pieces = {(u['page'], u.get('occ')) for u in res.get('unplaced') or [] if u.get('reason') == 'pieces'}
        struct = o['struct']
        out = []
        for (pno, n), ps in sorted(occ.items(), key=lambda kv: (kv[0][0], kv[1][0].get('w0') or 0)):
            rows = []
            for p in ps:
                segs = p.get('segments') or [[p['mcid'], p['first'], p['last']]]
                rows.append(
                    [pno, segs, p['breaks']]
                    if len(segs) > 1 and p.get('breaks')
                    else [pno, segs]
                    if len(segs) > 1
                    else [pno, p['mcid'], p['first'], p['last']]
                )
            segs_all = [s for r in rows for s in ([[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1])]
            it_pat = self.row_italic(pno, segs_all)
            if it_pat is None:
                it_pat = all(bool(p.get('italic')) for p in ps)
            pl = {
                'id': place_id(rows),
                'page': pno,
                'label': self.labels.get(pno) or self.labels.get(str(pno)),
                'text': ps[0].get('form') or ' '.join(p['text'] for p in ps),
                'context': self._context(ws, pno, ps),
                'rows': rows,
                'ok': True,
                'italic': it_pat,
            }  # round 30 (+ mixed italics): bool or [[chunk, bool], ...]
            why = (
                self._why(struct, pno, rows, skip=k if ai_left else None)
                if (pno, n) not in pieces
                else ('pieces', None)
            )
            if why:
                pl['ok'] = False
                pl['why'], pl['other'] = why[0], why[1]
                pl['blockers'] = why[2] if len(why) > 2 else []
                bf = (
                    self.by_key.get(pl['blockers'][0]) if pl['blockers'] else None
                )  # round 12: the row "listed" links to
                if bf is not None and self.row_of:
                    pl['other_row'] = self.row_of(bf)
            out.append(pl)
        for pno, n in sorted(pieces - set(occ)):  # occurrences with no place at all
            out.append(
                {
                    'id': f'{pno}:pieces:{n}',
                    'page': pno,
                    'label': self.labels.get(pno) or self.labels.get(str(pno)),
                    'text': form,
                    'context': '',
                    'rows': [],
                    'ok': False,
                    'why': 'pieces',
                    'other': None,
                }
            )
        if not out:
            return {'state': 'not_found', 'form': form, 'variants': self._variants(ws, words)}
        english = all(langcands.in_english(w) for w in words)
        printed = collections.Counter(p['text'] for p in out if p.get('ok') and p.get('text')).most_common(1)
        if (
            printed and printed[0][0] != form and key(printed[0][0]) == key(form)
        ):  # round 28: typed with another apostrophe
            form = printed[0][0]  #   (or none): recorded as printed
        return {
            'state': 'found',
            'form': form,
            'places': out,
            'total': len(out),
            'ok': sum(1 for p in out if p['ok']),
            'english': english,
            **({'ai_left': ai_left} if ai_left else {}),
        }

    def _context(self, ws, pno, ps):
        """[words before, the place's words, words after] (round 12: the page shows the place's words in bold), or ''."""
        w = ws.get(str(pno)) or []
        w0 = min((p.get('w0') for p in ps if p.get('w0') is not None), default=None)
        w1 = max((p.get('w1') for p in ps if p.get('w1') is not None), default=None)
        if w0 is None:
            return ''
        return [
            ' '.join(w[side(w, w0 - 1, -1) : w0]),
            ' '.join(w[w0 : w1 + 1]),
            ' '.join(w[w1 + 1 : side(w, w1 + 1, 1)]),
        ]

    def _why(self, struct, pno, rows, skip=None):
        """('page' | 'part' | 'holds' | 'overlaps' | 'untag', other form, [the keys of every form it overlaps]) when the
        place can't be added, else None. The keys let a request release forms the reviewer has decided to leave untagged
        (review 11 L3). Review 25 E: 'untag', with the reason in words as the other, for a run a tag can't reach (spoken
        text, a Figure or Formula: the server's one walk of the result, or of the PDF before a result)."""
        for r in rows:
            for m, a, b in [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]:
                if (pno, m) in self.untag:
                    return 'untag', self.untag[(pno, m)], []
        chars = self._pages().pages[pno - 1].chars
        if pno in self.rewritten and any(
            part_of_run(chars, m, a, b)
            for r in rows
            for m, a, b in ([[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1])
        ):
            return 'page', None  # #215: apply.py tags a whole word there, never part of one
        for r in rows:  # review 25 E: the executor's rule (apply.py language_parts): part of a run
            for m, a, b in (
                [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]
            ):  # with rotated or vertical characters is refused
                cs = [c for c in chars if c.get('mcid') == m]
                if any(c.get('upright') is False for c in cs) and re.search(
                    r'[^\W_]', ''.join(c['text'] for k, c in enumerate(cs) if k < a or k > b)
                ):
                    return 'untag', 'In rotated or vertical text', []
        if struct.ok:
            struct.use_streams(pno, self._pages().pages[pno - 1].chars)
        for r in rows:
            segs = [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]
            for m, a, b in segs:
                if not struct.ok:
                    return 'page', None
                try:
                    el = struct.parent(pno, m)
                except Exception:
                    el = None
                if el is None:
                    return 'page', None
        first, keys = None, []
        for r in rows:
            segs = [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]
            for m, a, b in segs:
                for a_, b_, f, fk in self.rows.get((pno, m)) or []:
                    if skip is not None and key(f) == skip:
                        continue  # the form's own rows (the AI left it untagged)
                    if a_ <= b and a <= b_:
                        if first is None:
                            first = (
                                ('part' if a_ <= a and b <= b_ else 'holds' if a <= a_ and b_ <= b else 'overlaps'),
                                f,
                            )
                        if fk not in keys:
                            keys.append(fk)
        return (*first, keys) if first else None

    def _variants(self, ws, words):
        """The printed forms on the candidate pages that match only with marks or case removed ("Found with different
        letters"), most frequent first."""
        from lib import langcands

        want = [fold(w) for w in words]
        c = collections.Counter()
        for shown in ws.values():
            cores = [langcands.phrase_words(x) for x in shown]
            flat = [w for x in cores for w in x]
            for i in range(len(flat) - len(want) + 1):
                if [fold(w) for w in flat[i : i + len(want)]] == want:
                    c[' '.join(flat[i : i + len(want)])] += 1
        return [f for f, _ in c.most_common(5)]


OVERLAP = ('part', 'holds', 'overlaps')


def release(res, released):
    """A copy of a search's answer in which a place blocked only by forms the reviewer decided to leave untagged
    (released: their keys) can be ticked again (review 11 L3); the cached answer is not changed."""
    if not isinstance(res, dict) or res.get('state') != 'found' or not released:
        return res
    r = dict(res)
    out = []
    for p in res['places']:
        if not p['ok'] and p.get('why') in OVERLAP and p.get('blockers') and set(p['blockers']) <= set(released):
            p = {k: v for k, v in p.items() if k not in ('why', 'other', 'blockers')}
            p['ok'] = True
        out.append(p)
    r['places'] = out
    r['ok'] = sum(1 for p in out if p['ok'])
    return r


def chosen(res, value, taken=None, released=()):
    """The places an addition names (value: {places: [ids]} or {all: true}), as rows; (rows, why) with why None when
    every named place is in the search and can take a tag. taken: (page, run) -> character ranges the additions before
    it hold, which "all" leaves out (review 11 L1: the page showed those places as not tickable). released: the keys of
    forms the reviewer decided to leave untagged, which no longer block a place (L3)."""
    res = release(res, released)
    if not isinstance(res, dict) or res.get('state') != 'found':
        return [], {'listed': 'already listed', 'held': 'already listed'}.get(
            (res or {}).get('state'), 'not in the PDF'
        )
    by = {p['id']: p for p in res['places']}
    if value.get('all') is True:
        free = lambda p: not taken or not any(
            x <= b_ and a_ <= y for pg, m, x, y in segments(p['rows']) for a_, b_ in taken.get((pg, m)) or []
        )
        pick = [p for p in res['places'] if p['ok'] and free(p)]
    else:
        ids = [i for i in value.get('places') or [] if isinstance(i, str)]
        if not ids:
            return [], 'no places chosen'
        if any(i not in by for i in ids):
            return [], 'a place is no longer in the PDF'
        pick = [by[i] for i in ids]
        if any(not p['ok'] for p in pick):
            return [], "a place can't take a language tag"
    if not pick:
        return [], 'no places chosen'
    return [r for p in pick for r in p['rows']], None


def segments(rows):
    """[(page, run, first, last)] of an occurrence's rows."""
    return [(r[0], m, a, b) for r in rows for m, a, b in ([[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1])]


def mark_taken(res, taken):
    """A copy of a search's answer in which every place that overlaps another addition's places can't be ticked, said as
    for a listed row ("This place is part of the word form "…", already added."). taken: [(form, rows)] of the reviewer's
    other additions (Patrick, round 08b: places already in another addition can't be ticked)."""
    if not isinstance(res, dict) or res.get('state') != 'found' or not taken:
        return res
    r = dict(res)
    out = []
    for p in res['places']:
        q = dict(p)
        if q['ok']:
            mine = segments(q['rows'])
            for form, rows in taken:
                for pg, m, a, b in segments(rows):
                    hit = [(a_, b_) for pg_, m_, a_, b_ in mine if pg_ == pg and m_ == m and a <= b_ and a_ <= b]
                    if hit:
                        a_, b_ = hit[0]
                        q.update(
                            ok=False,
                            why='part' if a <= a_ and b_ <= b else 'holds' if a_ <= a and b <= b_ else 'overlaps',
                            other=form,
                            added=True,
                        )
                        break
                if not q['ok']:
                    break
        out.append(q)
    r['places'] = out
    r['ok'] = sum(1 for p in out if p['ok'])
    return r
