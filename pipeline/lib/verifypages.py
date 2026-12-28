"""verifypages.py: what verify.py reads on every page of the original and the result, page by page (#227: the time per book).

    same_look(a, b)            opened: page -> does it look the same in both files
    characters(a, b, log)      opened: page -> Read, all that verify.py needs from the characters of that page in both files

Both are for lib/pagework.each, which spreads the pages over several processes: a page's result depends on that page and the
arguments only. verify.py puts the pages' results together, in page order."""
import collections, contextlib
from lib import plumb_fix, bands, equations, ocrfix, pagenums, pdfium_fix, plpages, readorder, structrows, wordgaps  # noqa: F401  plumb_fix before pdfplumber reads a page
import pdfplumber, pypdfium2 as pdfium
from PIL import ImageChops

@contextlib.contextmanager
def same_look(a, b):
    da, db = pdfium.PdfDocument(a), pdfium.PdfDocument(b)
    yield lambda i: not ImageChops.difference(da[i].render(scale=1.2).to_pil().convert('RGB'), db[i].render(scale=1.2).to_pil().convert('RGB')).getbbox()
    da.close(); db.close()

# ------------------------------------------------------------------ the page's text, with the logged rewrites
_CJK = ((0x3000, 0x9fff), (0xac00, 0xd7af), (0xf900, 0xfaff), (0x20000, 0x3134f))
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
        if k < 0: return -1
        first, last = pos[k], pos[k + len(o) - 1]
        char_ok = not ((k and pos[k - 1] == first) or (k + len(o) < len(pos) and pos[k + len(o)] == last))
        if char_ok and (not edges or _rewritten_word_edge(txt, k, k + len(o))) and not any(i in subs for i in range(first, last + 1)):
            return k
        k += 1
def _rewritten_fits(a, b, left, run_ids=None, max_steps=200000):
    """b is a with some of the pairs in left ({(old, new): count}) made, each at most its count, at places that don't
    overlap and respect non-CJK word edges inside a run, in any order; every other character, spaces too, the same."""
    steps = [0]
    def go(i, j):
        while True:
            if i == len(a): return j == len(b)
            for (o, n), v in list(left.items()):
                if v and o and a.startswith(o, i) and b.startswith(n, j) and _rewritten_word_edge(a, i, i + len(o), run_ids):
                    steps[0] += 1
                    if steps[0] > max_steps: return False
                    left[(o, n)] -= 1
                    if go(i + len(o), j + len(n)): return True
                    left[(o, n)] += 1
            if j < len(b) and a[i] == b[j]: i += 1; j += 1; continue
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
            if c.get('mcid') is None: rest += fix(c)
            else: w[(c.get('mcs'), c['mcid'])] += fix(c)
        return w, rest
    left = collections.Counter((o, n) for o, n in pairs)
    (wa, ra), (wb, rb) = split(ca, fixed), split(cb, lambda c: c['text'])
    if ra == rb and set(wa) == set(wb) and all(wa[k] == wb[k] or _rewritten_fits(wa[k], wb[k], left) for k in wa): return True
    left = collections.Counter((o, n) for o, n in pairs)      # run by run takes pairs greedily ("鎮" before "鎮西"): the page backtracks
    a_txt, rids = '', []
    for c in ca:
        t = fixed(c); a_txt += t; rids += [(c.get('mcs'), c.get('mcid'))] * len(t)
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
    if len(at) != len(pairs) or any(not x or x[1] is None for x in at): return _rewritten_unplaced(pairs, ca, cb, fixed)
    ta = [fixed(c) for c in ca]
    def seq(idx):
        """(text, position -> character index) of the characters idx, in order."""
        txt, pos = '', []
        for i in idx: txt += ta[i]; pos += [i] * len(ta[i])
        return txt, pos
    runs = collections.defaultdict(list)
    for i, c in enumerate(ca):
        if c.get('mcid') is not None: runs[(c.get('mcs'), c['mcid'])].append(i)
    runs = {k: seq(v) for k, v in runs.items()}
    subs, after = {}, collections.Counter()
    for (o, n), place in zip(pairs, at):
        key = (place[0], place[1])
        if key not in runs or not o: return False
        txt, pos = runs[key]
        k = _rewritten_find(txt, pos, o, after[key], subs)
        if k < 0 and after[key]: k = _rewritten_find(txt, pos, o, 0, subs)
        if k < 0 and place[2:]: k = _rewritten_find(txt, pos, o, 0, subs, edges=False)      # #224: part of a longer word, as apply.py noted
        if k < 0: return False
        first, last = pos[k], pos[k + len(o) - 1]
        subs[first] = n; subs.update({i: '' for i in range(first + 1, last + 1)})
        if k >= after[key]: after[key] = k + len(o)
    return ''.join(subs.get(i, t) for i, t in enumerate(ta)) == ''.join(c['text'] for c in cb)

# ------------------------------------------------------------------ the page's characters
Log = collections.namedtuple('Log', 'fontmap rewrites rewrites_at said said_at whole spoken_or_joined spoken')
"""What of apply.py's log the reading depends on: the font-map corrections; the OCR rewrites per page and where each was written; the
words they stand for (#224: on every page, and per page); the pages whose characters are wanted whole; the runs, as (page, MCID) and
as (page, stream, MCID), whose characters are."""

class Read:
    """One page. MCIDs and runs are given in the order in which the page draws them."""
    same = rewritten = True                            # the text; else whether the logged rewrites explain the difference
    gaps = ()                                          # words joined or split by a rewrite, which the text check can't see
    untagged = artifacts = untagged_in = off = 0       # characters
    added = None                                       # #223: untagged ones that the run added (count, opening text)
    marked_in = marked = ()                            # the MCID of each marked character, before and after
    numlines, edge_numbers, equations, entry = (), (), (), None          # lib/pagenums.py, lib/equations.py, lib/structrows.py on its printed lines
    math = None                                        # the MCIDs whose characters are printed with a math font
    nouni, pua = 0, None                               # 3.6: characters that name no letter; private-use ones, code -> count
    chars = by_run = None                              # a page wanted whole: its characters, and the same ones per run
    visible = None                                     # and the top and bottom of its visible area
    text, first, joined, spoken, runs_text, runs = (None,) * 6     # MCID -> texts; MCID -> index of its first character; the wanted runs' characters; stream and MCID -> texts, readorder.Run

def _no_unicode(t): return t.startswith('(cid:') or t == chr(0xfffd) or (len(t) == 1 and ord(t) < 32 and t not in '\t\n\r')
def _cpos(c): return (c['text'], round(float(c['x0']), 1), round(float(c['top']), 1))

@contextlib.contextmanager
def characters(a, b, log):
    fixed = lambda c: log.fontmap.get((c.get('fontname'), c['text']), c['text'])     # the original's text with those corrections
    engine = []                                        # both files in the PDF engine Chrome uses, opened for the first page that asks
    def word_gaps(pno, ca, cb):
        """In the PDF engine Chrome uses and by the gaps between pdfplumber's characters; artifacts count too, or a hidden running head would be a difference."""
        if not engine: engine.extend((pdfium.PdfDocument(a), pdfium.PdfDocument(b)))
        flat = lambda cs: ocrfix.words(ocrfix.flow([{**c, 'mcid': 0, 'tag': None} for c in cs])); found = []
        for x, y in ((flat(ca), flat(cb)), tuple(wordgaps.pdfium_words(d[pno - 1]) for d in engine)):
            found += [w for w in wordgaps.changed(x, y, log.rewrites[pno], log.said + log.said_at.get(pno, [])) if w not in found]
        return found
    with pdfplumber.open(a) as pa, pdfplumber.open(b) as pb:
        def one(i):
            r, pno = Read(), i + 1
            PA, PB = pa.pages[i], pb.pages[i]
            ca, cb = PA.chars, PB.chars
            ta, tb = ''.join(fixed(c) for c in ca), ''.join(c['text'] for c in cb)
            if ta != tb:
                r.same = False
                r.rewritten = pno in log.rewrites and rewritten(log.rewrites[pno] or [], log.rewrites_at.get(pno) or [], ca, cb, fixed)
                if pno in log.rewrites: r.gaps = word_gaps(pno, ca, cb)
            ub = [j for j, c in enumerate(cb) if c.get('mcid') is None and c.get('tag') != 'Artifact']
            r.untagged = len(ub)
            r.artifacts = sum(1 for c in cb if c.get('tag') == 'Artifact')
            r.marked_in = [c['mcid'] for c in ca if c.get('mcid') is not None]
            r.untagged_in = sum(1 for c in ca if c.get('mcid') is None and c.get('tag') != 'Artifact')
            if ub:                                        # #223: what the run left untagged that its input had tagged or marked
                if ta == tb and len(ca) == len(cb):       #   the same characters in the same order: each one by its index
                    add = [j for j in ub if ca[j].get('mcid') is not None or ca[j].get('tag') == 'Artifact']
                else:                                     #   a changed page: by text and place (that page fails "text" anyway)
                    was = collections.Counter(_cpos(c) for c in ca if c.get('mcid') is None and c.get('tag') != 'Artifact')
                    add = []
                    for j in ub:
                        k_ = _cpos(cb[j])
                        if was[k_]: was[k_] -= 1
                        else: add.append(j)
                if add: r.added = (len(add), ''.join(cb[j]['text'] for j in add[:60]))
            vx0, vt, vx1, vb = plpages.visible(PB)        # text outside the visible page area that is not an artifact
            r.off = sum(1 for c in cb if c['text'].strip() and c.get('tag') != 'Artifact'
                        and (c['x1'] <= vx0 or c['x0'] >= vx1 or c['bottom'] <= vt or c['top'] >= vb))
            ln = []                                       # 70c B-report: this page's printed lines, for its number lines (lib/pagenums.py)
            for c in sorted((c for c in cb if c['text'].strip()), key=lambda c: (c['top'], c['x0'])):
                if ln and min(ln[-1][1], c['bottom']) - max(ln[-1][0], c['top']) > 0.05:
                    ln[-1][2].append(c); ln[-1][0] = min(ln[-1][0], c['top']); ln[-1][1] = max(ln[-1][1], c['bottom'])
                else: ln.append([c['top'], c['bottom'], [c]])
            edg = bands.edge_tops(cb, vt, vb)             # 137b: the page's first and last line, for lib/bands.py's one band area
            r.numlines = [x for x in (pagenums.zone_line(l_[2], pno, vt, vb - vt, edg) for l_ in ln) if x]
            r.edge_numbers = pagenums.edge_numbers(ln, vt, vb - vt)
            r.entry = structrows.page_entry(ln, pno, vt, vb - vt, edg, vx0)   # 124b: the same lines, for the structure checks
            r.equations = list(equations.numbered(ln))    # #227 (181c)
            mf = {n_ for n_ in {c['fontname'] for c in cb} if equations.math_font(n_)}      # #227: fonts in reused drawings too, and only those the page prints with
            r.math = {c.get('mcid') for c in cb if c['fontname'] in mf and c.get('tag') != 'Artifact' and c['text'].strip()} if mf else None
            r.pua = {}
            for c in cb:
                if c.get('tag') == 'Artifact': continue
                t = c['text']
                if _no_unicode(t): r.nouni += 1
                elif len(t) == 1 and 0xE000 <= ord(t) <= 0xF8FF: r.pua[ord(t)] = r.pua.get(ord(t), 0) + 1
            r.marked = [c['mcid'] for c in cb if c.get('mcid') is not None]
            if pno in log.whole:
                r.chars, r.by_run = [dict(c, pg=pno) for c in cb], {}
                r.visible = (vt, vb)
                for c in r.chars:
                    if c.get('mcid') is not None: r.by_run.setdefault((c.get('mcs'), c['mcid']), []).append(c)   # form content too (OCR layers)
            r.text, r.first, r.joined, r.spoken, r.runs_text, r.runs = {}, {}, {}, {}, {}, {}
            for n_c, c in enumerate(cb):
                if c.get('mcid') is None: continue
                m, run = c['mcid'], (c.get('mcs'), c['mcid'])
                r.text.setdefault(m, []).append(c['text']); r.first.setdefault(m, n_c)
                if (pno, m) in log.spoken_or_joined: r.joined.setdefault(m, []).append({'text': c['text'], 'top': c['top'], 'size': c.get('size')})
                if (pno, *run) in log.spoken: r.spoken.setdefault(run, []).append(c)
                r.runs_text.setdefault(run, []).append(c['text'])
                if run not in r.runs: r.runs[run] = readorder.Run()
                r.runs[run].add(c)
            PA.close(); PB.close()
            return r
        yield one
    for d in engine: d.close()
