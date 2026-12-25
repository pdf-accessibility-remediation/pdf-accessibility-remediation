"""lib/wordgaps.py: the words of a page whose OCR text was rewritten, counted before and after (#224).

An OCR layer often parts its words by moving the pen, with no space character. A rewritten word can then run into the next one, or come
apart, while every character of the page is right: verify.py's text check passes, and a person hears "heleiloi". So the words of such a page
are read in the source and in the result, in two readers, and a place is listed where a logged change left another number of words than it says.

    changed(before, after, pairs, said) -> [[the words before, the words after], …]
"""
import difflib, re, unicodedata

def _key(w): return ''.join(c for c in unicodedata.normalize('NFKD', w.casefold()) if c.isalnum()) or w
def _shut(s): return ''.join(str(s).split())
def _core(s): return re.sub(r'^\W+|\W+$', '', _shut(s))

def pdfium_words(page):
    """A pypdfium2 page's words. A word divided at a line's end is one: this reader puts U+FFFE for its hyphen."""
    tp = page.get_textpage()
    try: return re.sub('\ufffe(\r?\n)?', '', tp.get_text_range()).split()
    finally: tp.close()

def _said(words, text):
    """How many words in a row make up text here (outer punctuation left out), or 0."""
    want = _core(text)
    if want:
        for i in range(len(words)):
            t = ''
            for j in range(i, len(words)):
                t += words[j]
                if _core(t) == want: return j - i + 1
                if len(t) > len(want) + 8: break
    return 0

def changed(before, after, pairs, said=()):
    """before, after: a page's words in one reader. pairs: the page's logged [old, new] text changes; said: the words those stand for, as
    [the word the OCR had, its reading or a person's text]. A stretch is listed when it holds a logged change and its number of words is
    another than before, unless a change brings or takes away a space or a whole text, or the words it stands for say that number."""
    if before == after: return []
    real = [(_shut(o), _shut(n), len(o.split()) != len(n.split())) for o, n in pairs if o != n]; out = []
    a, b = [_key(w) for w in before], [_key(w) for w in after]
    for op, i0, i1, j0, j1 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == 'equal' or i1 - i0 == j1 - j0: continue
        was, now = before[i0:i1], after[j0:j1]; x, y = ''.join(was), ''.join(now)
        here = [space for o, n, space in real if o in x and n in y]
        if not here or any(here): continue
        meant = 0
        for o, n in {(str(o), str(n)) for o, n in said}:
            k, m = _said(was, o), _said(now, n)
            if k and m and m == len(n.split()): meant += m - k
        if len(now) - len(was) != meant: out.append([' '.join(was), ' '.join(now)])
    return out
