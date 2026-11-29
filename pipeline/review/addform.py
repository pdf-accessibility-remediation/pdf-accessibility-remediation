"""review/addform.py: "Add a Word Form" in the review page's "Languages" section (#176 round 08, item 13; report 06 §10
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
  apply.py refuses for language (a run not in the tag tree, a page rewritten from OCR); a place overlapping a row's place
  (mcsplit refuses overlaps, which would cost that row's tag too, review 07 §2.1).
"""
import os, re, threading, unicodedata, collections

SHOWN = 200                                            # places listed at once (review 07 §2.2); "Select All" takes every one
CONTEXT = 6                                            # words of context on each side, as the rows show it

def norm(text):
    """The form as recorded: NFC, single spaces."""
    return ' '.join(unicodedata.normalize('NFC', str(text or '')).split())

def key(text):
    """Two forms are the same word form when this is equal: case and spacing ignored, marks kept (review 07 §2.3)."""
    return norm(text).casefold().replace(' ', '')

def fold(text):
    """Marks and case removed, for the page filter and for "Found with different letters"."""
    d = unicodedata.normalize('NFD', str(text or '')).casefold()
    return unicodedata.normalize('NFC', ''.join(c for c in d if not unicodedata.combining(c)))

_NONWORD = re.compile(r"[^\wʻʼ'’‘ʻ]+")

def _page_fold(t):
    """A page's text for the filter: folded, every run of non-word characters one space, and a hyphen at a line end
    joined ("infor-\\nmation")."""
    t = re.sub('[-­‐]\\s*[\\r\\n]+\\s*|[￾\x02]\\s*', '', fold(t))   # PDFium marks a line-end hyphen U+FFFE
    return ' ' + _NONWORD.sub(' ', t).strip() + ' '

def place_id(rows):
    """One occurrence's stable id from its rows ([page, mcid, first, last], or [page, segments(, breaks)] across runs):
    the same after any later search of the same PDF."""
    out = []
    for r in rows:
        if isinstance(r[1], int): out.append(f'{r[0]}:{r[1]}.{r[2]}-{r[3]}')     # [page, mcid, first, last]
        else: out.append(f'{r[0]}:' + '+'.join(f'{m}.{a}-{b}' for m, a, b in r[1]))
    return ';'.join(out)

_PDFIUM = threading.Lock()                              # pdfium in this process, when no server lock is given

class Search:
    """One per review server (the PDF opened once, about ten seconds on a long book). find() is cached per form and safe
    from several request threads.
    lp: the AI's language_parts (forms and rows): its forms are "already listed", its rows' places may not be overlapped.
    labels: {page: printed label}. held: the word forms the language step held back. rewritten: pages whose text apply.py
    rewrites from OCR (no language tag there). row_of(form key) -> {id, group, index} of an existing row, for the page."""
    def __init__(self, pdf, lp=None, labels=None, held=(), rewritten=(), doc_lang=None, row_of=None):
        self.pdf, self.labels, self.doc_lang, self.row_of = pdf, labels or {}, doc_lang, row_of
        self.rewritten = set(rewritten or ())
        self.lock, self.cache, self._open = threading.Lock(), {}, None
        self.pdfium_lock = _PDFIUM                       # final round: the review server passes its render_lock (pdfium is not thread-safe)
        lp = lp or {}
        from lib import langreq
        forms = lp.get('forms') or [] if langreq.has_forms(lp) else []
        self.listed = {}
        for f in forms:
            if isinstance(f, dict) and f.get('form'): self.listed.setdefault(key(f['form']), f)
        self.held = {key(h): h for h in held or () if isinstance(h, str)}
        self.by_key = {f.get('key') or f.get('form'): f for f in forms if isinstance(f, dict)}
        self.rows = collections.defaultdict(list)       # (page, mcid) -> [(first, last, form)] of the forms a person decides
        decide = set(langreq.to_decide(forms))           # review 09 M1: a form tagged or with a row on the page; a form the AI
        for page, segs, fi in langreq.rows(lp):           # left untagged with no row (English, a name) blocks no addition
            if fi not in decide: continue
            f = forms[fi] if 0 <= fi < len(forms) else {}
            for m, a, b in segs: self.rows[(page, m)].append((a, b, f.get('form') or '', f.get('key') or f.get('form') or ''))

    def _load(self):
        if self._open is None:
            import pikepdf, pypdfium2 as pdfium
            from lib import plumb_fix, plpages  # noqa: F401
            with self.pdfium_lock:                       # never beside the page images' pdfium (a crash, exit 133, on bikol)
                doc = pdfium.PdfDocument(self.pdf); texts = []
                for i in range(len(doc)):                # every object closed here, under the lock: one left to the garbage
                    pg = doc[i]; tp = pg.get_textpage()      # collector is closed in whatever thread it runs, beside a render
                    texts.append(_page_fold(tp.get_text_range())); tp.close(); pg.close()
                doc.close()
            from lib import langjoin
            pdf = pikepdf.open(self.pdf)
            self._open = {'PL': plpages.Pages(self.pdf), 'pdf': pdf, 'texts': texts, 'struct': langjoin.Structure(pdf)}
        return self._open

    def close(self):
        if self._open: self._open['pdf'].close(); self._open = None

    def find(self, text):
        k = key(text)
        with self.lock:
            if k not in self.cache: self.cache[k] = self._find(text)
            return self.cache[k]

    def occurrences(self, text):
        """Round 18: every place a listed word form occurs, with its context, for a row whose places a person chooses (a
        form the AI found to vary). find() answers "already listed" for such a form."""
        k = ('occ', key(text))
        with self.lock:
            if k not in self.cache: self.cache[k] = self._find(text, listed=False)
            return self.cache[k]

    def _find(self, text, listed=True):
        from lib import langcands
        form = norm(text); words = langcands.phrase_words(form)
        if not words: return {'state': 'empty', 'form': form}
        k = key(form)
        ai_left = None
        if k in self.listed and listed:
            f = self.listed[k]; row = self.row_of(f) if self.row_of else None
            if row is None and self.row_of and not f.get('tag') and not f.get('current'):
                # listed, but no row: the AI left it untagged (a name, part of English), so nobody decides it on the page. Its
                # places are listed like any search's (review 07 §2.2 and §2.4 apply); its own untagged rows are no overlap
                ai_left = {'why': f.get('why'), 'form': f.get('form')}
            else:
                return {'state': 'listed', 'form': form, 'listed': f.get('form'), 'row': row}
        if k in self.held and ai_left is None:          # review 09 M2: held back (never sent to the AI) has no row: its places
            ai_left = {'held': True, 'form': self.held[k]}   # are listed, and it is added as a form of its own
        o = self._load()
        cjk = len(words) == 1 and langcands._is_cjk(words[0]) and not langcands.LATIN.search(words[0])
        want = fold(words[0]) if cjk else ' ' + ' '.join(_NONWORD.sub(' ', fold(w)).strip() for w in words) + ' '
        pages = {n for n, t in enumerate(o['texts'], 1) if want in (t.replace(' ', '') if cjk else t)}   # CJK: inside a run of characters
        if not pages: return {'state': 'not_found', 'form': form, 'variants': []}
        res = langcands.book(o['PL'], pages=pages, doc_lang=self.doc_lang, grow=True, pdf=o['pdf'], only=words)
        ws = res['words']
        occ = collections.OrderedDict()
        for p in res['places']: occ.setdefault((p['page'], p.get('occ')), []).append(p)
        pieces = {(u['page'], u.get('occ')) for u in res.get('unplaced') or [] if u.get('reason') == 'pieces'}
        struct = o['struct']
        out = []
        for (pno, n), ps in sorted(occ.items(), key=lambda kv: (kv[0][0], kv[1][0].get('w0') or 0)):
            rows = []
            for p in ps:
                segs = p.get('segments') or [[p['mcid'], p['first'], p['last']]]
                rows.append([pno, segs, p['breaks']] if len(segs) > 1 and p.get('breaks') else [pno, segs] if len(segs) > 1 else [pno, p['mcid'], p['first'], p['last']])
            pl = {'id': place_id(rows), 'page': pno, 'label': self.labels.get(pno) or self.labels.get(str(pno)),
                  'text': ps[0].get('form') or ' '.join(p['text'] for p in ps), 'context': self._context(ws, pno, ps), 'rows': rows, 'ok': True}
            why = self._why(struct, pno, rows, skip=k if ai_left else None) if (pno, n) not in pieces else ('pieces', None)
            if why:
                pl['ok'] = False; pl['why'], pl['other'] = why[0], why[1]; pl['blockers'] = why[2] if len(why) > 2 else []
                bf = self.by_key.get(pl['blockers'][0]) if pl['blockers'] else None   # round 12: the row "listed" links to
                if bf is not None and self.row_of: pl['other_row'] = self.row_of(bf)
            out.append(pl)
        for (pno, n) in sorted(pieces - set(occ)):                 # occurrences with no place at all
            out.append({'id': f'{pno}:pieces:{n}', 'page': pno, 'label': self.labels.get(pno) or self.labels.get(str(pno)),
                        'text': form, 'context': '', 'rows': [], 'ok': False, 'why': 'pieces', 'other': None})
        if not out:
            return {'state': 'not_found', 'form': form, 'variants': self._variants(ws, words)}
        english = all(langcands.in_english(w) for w in words)
        return {'state': 'found', 'form': form, 'places': out, 'total': len(out), 'ok': sum(1 for p in out if p['ok']),
                'english': english, **({'ai_left': ai_left} if ai_left else {})}

    def _context(self, ws, pno, ps):
        """[words before, the place's words, words after] (round 12: the page shows the place's words in bold), or ''."""
        w = ws.get(str(pno)) or []
        w0 = min((p.get('w0') for p in ps if p.get('w0') is not None), default=None)
        w1 = max((p.get('w1') for p in ps if p.get('w1') is not None), default=None)
        if w0 is None: return ''
        return [' '.join(w[max(0, w0 - CONTEXT):w0]), ' '.join(w[w0:w1 + 1]), ' '.join(w[w1 + 1:w1 + 1 + CONTEXT])]

    def _why(self, struct, pno, rows, skip=None):
        """('page' | 'part' | 'holds' | 'overlaps', other form, [the keys of every form it overlaps]) when the place can't be
        added, else None. The keys let a request release forms the reviewer has decided to leave untagged (review 11 L3)."""
        if pno in self.rewritten: return 'page', None
        if struct.ok:
            o = self._load()
            struct.use_streams(pno, o['PL'].pages[pno - 1].chars)
        for r in rows:
            segs = [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]
            for m, a, b in segs:
                if not struct.ok: return 'page', None
                try: el = struct.parent(pno, m)
                except Exception: el = None
                if el is None: return 'page', None
        first, keys = None, []
        for r in rows:
            segs = [[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1]
            for m, a, b in segs:
                for a_, b_, f, fk in self.rows.get((pno, m)) or []:
                    if skip is not None and key(f) == skip: continue        # the form's own rows (the AI left it untagged)
                    if a_ <= b and a <= b_:
                        if first is None: first = ('part' if a_ <= a and b <= b_ else 'holds' if a <= a_ and b_ <= b else 'overlaps'), f
                        if fk not in keys: keys.append(fk)
        return (*first, keys) if first else None

    def _variants(self, ws, words):
        """The printed forms on the candidate pages that match only with marks or case removed ("Found with different
        letters"), most frequent first."""
        from lib import langcands
        want = [fold(w) for w in words]; c = collections.Counter()
        for shown in ws.values():
            cores = [langcands.phrase_words(x) for x in shown]
            flat = [w for x in cores for w in x]
            for i in range(len(flat) - len(want) + 1):
                if [fold(w) for w in flat[i:i + len(want)]] == want: c[' '.join(flat[i:i + len(want)])] += 1
        return [f for f, _ in c.most_common(5)]

OVERLAP = ('part', 'holds', 'overlaps')

def release(res, released):
    """A copy of a search's answer in which a place blocked only by forms the reviewer decided to leave untagged
    (released: their keys) can be ticked again (review 11 L3); the cached answer is not changed."""
    if not isinstance(res, dict) or res.get('state') != 'found' or not released: return res
    r = dict(res); out = []
    for p in res['places']:
        if not p['ok'] and p.get('why') in OVERLAP and p.get('blockers') and set(p['blockers']) <= set(released):
            p = {k: v for k, v in p.items() if k not in ('why', 'other', 'blockers')}; p['ok'] = True
        out.append(p)
    r['places'] = out; r['ok'] = sum(1 for p in out if p['ok'])
    return r

def chosen(res, value, taken=None, released=()):
    """The places an addition names (value: {places: [ids]} or {all: true}), as rows; (rows, why) with why None when
    every named place is in the search and can take a tag. taken: (page, run) -> character ranges the additions before
    it hold, which "all" leaves out (review 11 L1: the page showed those places as not tickable). released: the keys of
    forms the reviewer decided to leave untagged, which no longer block a place (L3)."""
    res = release(res, released)
    if not isinstance(res, dict) or res.get('state') != 'found': return [], {'listed': 'already listed', 'held': 'already listed'}.get((res or {}).get('state'), 'not in the PDF')
    by = {p['id']: p for p in res['places']}
    if value.get('all') is True:
        free = lambda p: not taken or not any(x <= b_ and a_ <= y for pg, m, x, y in segments(p['rows']) for a_, b_ in taken.get((pg, m)) or [])
        pick = [p for p in res['places'] if p['ok'] and free(p)]
    else:
        ids = [i for i in value.get('places') or [] if isinstance(i, str)]
        if not ids: return [], 'no places chosen'
        if any(i not in by for i in ids): return [], 'a place is no longer in the PDF'
        pick = [by[i] for i in ids]
        if any(not p['ok'] for p in pick): return [], 'a place can\'t take a language tag'
    if not pick: return [], 'no places chosen'
    return [r for p in pick for r in p['rows']], None

def segments(rows):
    """[(page, run, first, last)] of an occurrence's rows."""
    return [(r[0], m, a, b) for r in rows for m, a, b in ([[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1])]

def mark_taken(res, taken):
    """A copy of a search's answer in which every place that overlaps another addition's places can't be ticked, said as
    for a listed row ("This place is part of the word form "…", already added."). taken: [(form, rows)] of the reviewer's
    other additions (Patrick, round 08b: places already in another addition can't be ticked)."""
    if not isinstance(res, dict) or res.get('state') != 'found' or not taken: return res
    r = dict(res); out = []
    for p in res['places']:
        q = dict(p)
        if q['ok']:
            mine = segments(q['rows'])
            for form, rows in taken:
                for pg, m, a, b in segments(rows):
                    hit = [(a_, b_) for pg_, m_, a_, b_ in mine if pg_ == pg and m_ == m and a <= b_ and a_ <= b]
                    if hit:
                        a_, b_ = hit[0]
                        q.update(ok=False, why='part' if a <= a_ and b_ <= b else 'holds' if a_ <= a and b <= b_ else 'overlaps', other=form, added=True)
                        break
                if not q['ok']: break
        out.append(q)
    r['places'] = out; r['ok'] = sum(1 for p in out if p['ok'])
    return r

