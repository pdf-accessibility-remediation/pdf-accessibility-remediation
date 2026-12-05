"""lib/ocrfix.py: a person's correction of a page's OCR text (#210), the parts the review page and apply.py share.

    flow(chars)           the page's tagged text in the order it is drawn (pdfplumber chars, lib/plumb_fix's mcid and tag),
                          one line per printed line: the text the review page's editor starts from, in the order apply.py
                          meets the OCR words (pdfplumber's extract_text sorts by position, so two columns on one line merge)
    plan(old, new)        each OCR word's share of the corrected words: [[new word, …] per old word], every new word once, in order
    parts(old, new)       the same shares, each with the words the person added after its word ([(share, added)], #215)
    stale(old, base)      True when the page's OCR words are not the ones the correction was typed against
    sha(text)             the corrected text's fingerprint, white space folded: what Ready to Ship compares with the apply log

apply.py writes each OCR word's share into the OCR text where the layer allows (op_ocr_corrections, #215), else gives
that operator an /ActualText span; the page image never changes. The language finder pairs the words the same way
(lib/langcands.corrected_words). The review page's editor keeps reading the OCR text as intake left it.
"""
import difflib, hashlib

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

def stale(old, base):
    """The OCR words apply.py found on the page are not the text the person corrected (a new OCR text, another PDF)."""
    if not base: return False
    return difflib.SequenceMatcher(None, old, base, autojunk=False).ratio() < STALE_MIN
