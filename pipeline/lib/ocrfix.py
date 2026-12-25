"""lib/ocrfix.py: a person's correction of a page's OCR text (#210), the parts the review page and apply.py share.

    flow(chars)           the page's tagged text in the order it is drawn (pdfplumber chars, lib/plumb_fix's mcid and tag),
                          one line per printed line: the text the review page's editor starts from, in the order apply.py
                          meets the OCR words (pdfplumber's extract_text sorts by position, so two columns on one line merge)
    finished(chars)       the same of a finished PDF's page, spoken text included (#224: the text the editor starts from there)
    flow_words(chars)     flow()'s words as lists of characters (#224: a word several operators draw is one word)
    plan(old, new)        each OCR word's share of the corrected words: [[new word, …] per old word], every new word once, in order
    plan_change(old, base, new)  the same from what the person changed (base → new) only; None when a change can't be placed
    parts(old, new)       the same shares, each with the words the person added after its word ([(share, added)], #215)
    parts_change(old, base, new) plan_change() with each share's added words named ([(share, added)] or None)
    from_start(old, start, new)  parts() of a correction whose box started from the finished PDF's text, the AI's readings in it, and
                          which of the page's words are the person's (#224)
    texts(c)              a saved correction's texts: {text, base}, and start when it has one
    stale(old, base)      True when the page's OCR words are not the ones the correction was typed against
    sha(text)             the corrected text's fingerprint, white space folded: what Ready to Ship compares with the apply log

A correction keeps two texts beside its own: `base`, the page's OCR text as intake left it, and `start`, the text the box
showed when it opened, where a finished PDF had one (#224, review/ocr.py). apply.py writes each OCR word's share into the OCR
text, whichever program made it (op_ocr_corrections, #215, #224), and gives an operator an /ActualText span only where its
letters can't be followed; the page image never changes. The language finder pairs the words the same way (lib/langcands.corrected_words).
"""
import collections, difflib, hashlib

STALE_MIN = 0.6                  # the OCR words and the text the correction started from must match at least this well

def words(s): return str(s or '').split()

def sha(text): return hashlib.sha256(' '.join(words(text)).encode('utf-8')).hexdigest()

def flow(chars):
    """The text of the tagged, non-artifact characters (an MCID, not an Artifact: the ones apply.py's OCR words come from),
    in drawing order. A new line starts where the next character is not on the same line (it moves across the line more
    than half its size, or back against the reading direction); a space goes where a gap of more than a sixth of the size
    separates two characters, or where the PDF draws one. Vertical text (each character below the one before) reads down
    its columns the same way."""
    cs = [c for c in chars if c.get('mcid') is not None and c.get('tag') != 'Artifact' and c.get('text')]
    if not cs: return ''
    steps = [(abs(b['x0'] - a['x0']), abs(b['top'] - a['top'])) for a, b in zip(cs, cs[1:])]
    vertical = len(steps) > 3 and sum(1 for dx, dy in steps if dy > dx) > 0.6 * len(steps)
    lines, cur, prev = [], '', None
    for c in cs:
        t = c['text']; s = c.get('size') or 10
        if prev is not None:
            ps = max(s, prev.get('size') or s)
            if vertical: new_line = abs(c['x0'] - prev['x0']) > 0.5 * ps or c['top'] < prev['top'] - 0.5 * ps
            else: new_line = abs(c['top'] - prev['top']) > 0.5 * ps or c['x0'] < prev['x0'] - 0.5 * ps
            if new_line: lines.append(cur); cur = ''
            elif not t.isspace() and not cur.endswith(' '):
                gap = c['top'] - prev['bottom'] if vertical else c['x0'] - prev['x1']
                if gap > s / 6: cur += ' '
        cur += ' ' if t.isspace() else t
        prev = c
    lines.append(cur)
    return '\n'.join(' '.join(l.split()) for l in lines if l.strip())

def finished(chars):
    """flow() of a page as a reader gets it (#224): each stretch of spoken text (lib/plumb_fix's `spoken`) in place of the characters under
    it. A line-end hyphen spoken as a soft hyphen stays the hyphen the page prints: the box holds the words as printed."""
    out, now = [], None
    for c in chars:
        sp = c.get('spoken')
        if not sp or sp[1] == '\xad': out.append(c); now = None
        elif sp == now: out[-1] = {**out[-1], 'x1': c['x1'], 'bottom': c['bottom']}
        else: out.append({**c, 'text': sp[1]}); now = sp
    return flow(out)

def flow_words(chars):
    """flow()'s words, by the same rules, as lists of their characters: what apply.py follows to the operators that draw them."""
    cs = [c for c in chars if c.get('mcid') is not None and c.get('tag') != 'Artifact' and c.get('text')]
    steps = [(abs(b['x0'] - a['x0']), abs(b['top'] - a['top'])) for a, b in zip(cs, cs[1:])]
    vertical = len(steps) > 3 and sum(1 for dx, dy in steps if dy > dx) > 0.6 * len(steps)
    out, cur, prev = [], [], None
    for c in cs:
        t = c['text']; s = c.get('size') or 10; cut = t.isspace()
        if prev is not None and not cut:
            ps = max(s, prev.get('size') or s)
            if vertical: new_line = abs(c['x0'] - prev['x0']) > 0.5 * ps or c['top'] < prev['top'] - 0.5 * ps
            else: new_line = abs(c['top'] - prev['top']) > 0.5 * ps or c['x0'] < prev['x0'] - 0.5 * ps
            cut = new_line or (c['top'] - prev['bottom'] if vertical else c['x0'] - prev['x1']) > s / 6
        if cut and cur: out.append(cur); cur = []
        if not t.isspace(): cur.append(c)
        prev = c
    if cur: out.append(cur)
    return out

def plan(old, new):
    """Each old word's share of the new words, in order: words the two texts have in common stay with their own word; a
    run of old words replaced by a run of new ones shares them out in order, as evenly as the counts allow (the first
    old words first); words the person added go with the word before them (at the start, with the first word); an old
    word the person took out gets none. Every new word is given to exactly one old word."""
    return [share for share, _added in parts(old, new)]

def parts(old, new):
    """plan(), with each share's added words named: [(share, added)] per old word, added being the words at the end of
    its share that the person added after it (words the OCR missed between it and the next word: #215 places them in the
    gap the OCR left there, lib/ocrgap). Words added before the first word, and the extra words of a replaced run, are
    not counted as added: they have no word before them, or belong to the words they replace."""
    out = [[] for _ in old]; add = [[] for _ in old]
    if not old: return []
    front = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1): out[i1 + k].append(new[j1 + k]); add[i1 + k] = []
        elif i1 == i2:                                   # added: after the word before
            if i1 == 0: front.extend(new[j1:j2])
            else: out[i1 - 1].extend(new[j1:j2]); add[i1 - 1].extend(new[j1:j2])
        else:                                            # replaced or taken out
            n, m = i2 - i1, j2 - j1
            for k in range(n): out[i1 + k].extend(new[j1 + -(-k * m // n):j1 + -(-(k + 1) * m // n)]); add[i1 + k] = []
    out[0][:0] = front
    return list(zip(out, add))

def _map_base_to_old(base, old):
    """Map base word indices to old OCR word indices as an in-order subsequence (review 12 F13).
    First tries an exact 1-to-1 subsequence (every OCR word matches a base word in order; any other base word is an
    artifact). If that fails, allows one base word to span several consecutive OCR words glued together without space
    (e.g. CJK "德首經" from ['德', '首', '經']): those OCR words are consumed in order while leaving the base word
    unmapped so leaving it untouched keeps them and changing it defers. None when old cannot be matched in order."""
    to_old, j = {}, 0
    for i, bw in enumerate(base):
        if j < len(old) and bw == old[j]:
            to_old[i] = j; j += 1
    if j == len(old): return to_old
    to_old, j = {}, 0
    for i, bw in enumerate(base):
        if j < len(old) and bw == old[j]:
            to_old[i] = j; j += 1
        elif j < len(old) and bw.startswith(old[j]):
            acc, k = '', j
            while k < len(old) and len(acc) < len(bw):
                acc += old[k]; k += 1
            if acc == bw and k - j >= 2: j = k
    return to_old if j == len(old) else None

def parts_change(old, base, new):
    """plan_change(), with each share's added words named: [(share, added)] per old word (as parts()), or None when
    old is not an in-order subsequence of base or a change falls on base words with no OCR words under them."""
    if not base: return parts(old, new)
    to_old = _map_base_to_old(base, old)
    if to_old is None: return None
    out = [[w] for w in old]; add = [[] for _ in old]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, base, new, autojunk=False).get_opcodes():
        if tag == 'equal': continue
        if i1 == i2:                                     # added: after the OCR word before, else before the one after
            if i1 and (i1 - 1) in to_old:
                k = to_old[i1 - 1]
                out[k].extend(new[j1:j2]); add[k].extend(new[j1:j2])
            elif i1 < len(base) and i1 in to_old: out[to_old[i1]][:0] = new[j1:j2]
            else: return None
            continue
        ks = [to_old[i] for i in range(i1, i2) if i in to_old]
        if not ks:
            if j1 == j2: continue                        # taken out, and never an OCR word: nothing to take out
            return None
        if len(ks) != i2 - i1 or ks != list(range(ks[0], ks[0] + len(ks))): return None
        for k, (share, ad) in zip(ks, parts(old[ks[0]:ks[-1] + 1], new[j1:j2])):
            out[k] = share; add[k] = ad
    return list(zip(out, add))

def plan_change(old, base, new):
    """Each OCR word's share of the person's text, from what the person changed (#215, found on Sample T27): the review
    page's editor starts from base, the page's tagged text in the PDF intake made, while apply.py meets the page after
    its first steps (a page number or running head made an artifact is no OCR word there). So the person's change is
    the difference between base and new, and only that is carried onto the OCR words: base words are mapped to old in
    order as a subsequence (review 12 F13), each changed run of base words gives its OCR words their share of the new
    words (as plan), a word the person added goes with the OCR word before it (at the start, the one after), and a base
    word with no OCR word under it that the person left alone, or took out, changes nothing. Every other OCR word keeps
    itself. None when old is not an in-order subsequence of base, or when a change falls on base words that have no OCR
    words, in order, under them (an artifact the person retyped, one editor word that is several OCR words): the change
    can't be placed, so none of the page's is. With no base (a record without one), plan(old, new)."""
    p = parts_change(old, base, new)
    return None if p is None else [share for share, _added in p]

def from_start(old, start, new):
    """#224: the shares of a correction whose box started from the finished PDF's text (start: the OCR's words with the AI's readings in
    them). -> (parts()' list, {the old words that are the person's}), or None as parts_change. Only what differs between start and new is
    the person's; each such word is carried onto its OCR word, whatever the AI had made of it, so a word the person set back to the OCR's
    own spelling is the person's too, though its share is the word itself. Every other OCR word keeps itself: the AI's reading of it is
    the AI's, written by the AI's step and withdrawn with it. A start word with no OCR word under it (a running head hidden since) can be
    left alone or taken out, not changed."""
    own = [None] * len(start)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, start, autojunk=False).get_opcodes():
        if tag == 'equal': own[j1:j2] = range(i1, i2)
        elif tag == 'replace': own[j1:j2] = [i1 + k for k, xs in enumerate(plan(old[i1:i2], start[j1:j2])) for _ in xs]
    got = parts(start, new); mine = set(); has = collections.defaultdict(list); out = [([w], []) for w in old]; loose = []
    for k, o in enumerate(own):
        share, add = got[k]
        if o is not None:
            has[o].append(k)
            if share != [start[k]]: mine.add(o)
        elif share[:1] == [start[k]]: loose += [(k, share[1:])] if share[1:] else []      # added beside it
        elif share: return None
    for o in mine: out[o] = ([w for k in has[o] for w in got[k][0]], list(got[has[o][-1]][1]))
    for k, words_ in loose:
        before = [o for o in own[:k] if o is not None]; after = [o for o in own[k:] if o is not None]
        if not before and not after: return None
        o = before[-1] if before else after[0]
        share, add = out[o] if o in mine else ([start[k_] for k_ in has[o]], [])
        out[o] = (share + words_, add + words_) if before else (words_ + share, add); mine.add(o)
    return out, mine

def texts(c):
    """A saved correction's texts, as the language finder takes them: {text, base}, and start when it has one."""
    return {'text': c['text'], 'base': c.get('base'), **({'start': c['start']} if c.get('start') else {})}

def stale(old, base):
    """The OCR words apply.py found on the page are not the text the person corrected (a new OCR text, another PDF)."""
    if not base: return False
    return difflib.SequenceMatcher(None, old, base, autojunk=False).ratio() < STALE_MIN
