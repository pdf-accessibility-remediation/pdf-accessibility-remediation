"""dropcaps.py: a paragraph's large first letter that stands in a tag of its own (#227, checklist 4.4). Reading only: apply.py's
drop_caps step moves the letter's content to the front of its paragraph and removes the emptied tag.

    body_size(chars)                    -> the page's usual type size when it holds a large capital, or None
    pairs(blocks, size, text, known)    -> [(the letter's tag, the paragraph, the letter, the paragraph's first word)]

A pair needs all of these: the letter is the only text of a paragraph (P) and much larger than the page's type; exactly one tag on
the page starts beside it, and it is a P; the letter and that paragraph's first word make a known word; and that first word is all
small letters or all capitals. "X" beside "THE" and "V" beside "The" make no word, and "C" beside "An" fails on its capitals.
"""

import re, statistics, unicodedata

LARGE = 2.2  # the letter's size: at least this many times the page's usual size, and the paragraph's
PLAIN = 1.5  # the paragraph's own type: at most this many times the page's usual size
ACROSS, DOWN = (
    (-0.6, 1.0),
    (-0.2, 1.6),
)  # where the paragraph starts, in usual sizes: from the letter's right edge, and from its top
QUOTES = '"“‘\''
WORD = re.compile(r"[^\W\d_]+(?:[ʻ‘’'`][^\W\d_]+)*")
ALONE = {'A', 'I', 'O'}  # words of one letter: "H" beside "A boat" is no drop capital


def body_size(chars):
    cs = [c for c in chars if c['text'].strip()]
    if not cs:
        return None
    size = statistics.median(c['size'] for c in cs)
    return size if size > 0 and any(c['size'] >= LARGE * size and c['text'].isupper() for c in cs) else None


def one_case(text):
    """The first word when it is all small letters or all capitals (an ʻokina has no case), else ''. Capitals must go on in small
    letters further down: a line all in capitals beside a letter is a heading, not the opening of a paragraph."""
    text = text.lstrip()
    m = WORD.match(text)
    if not m:
        return ''
    w = m.group()
    cased = ''.join(ch for ch in w if unicodedata.category(ch) in ('Lu', 'Ll'))
    if cased.islower():
        return w
    if not cased.isupper() or not any(ch.islower() for ch in text):
        return ''
    after = WORD.search(text, m.end())
    return '' if w in ALONE and not (after and len(after.group()) > 1 and after.group().isupper()) else w


def pairs(blocks, size, text, known):
    """blocks: (tag, its standard type, its characters in content order) for every tag that holds text on the page, tags inside a
    line counted with the block around them. text(chars) -> their text with word spaces; known(word) -> is it a word."""
    starts = [(b, next((c for c in b[2] if c['text'].strip()), None)) for b in blocks]
    out = []
    for block, first in starts:
        if block[1] != 'P' or first is None:
            continue
        letter = ''.join(c['text'] for c in block[2]).strip().strip(QUOTES)
        if len(letter) != 1 or not letter.isupper():
            continue
        cap = max((c for c in block[2] if c['text'].strip()), key=lambda c: c['size'])
        if cap['size'] < LARGE * size:
            continue
        beside = [
            b
            for b, f in starts
            if b is not block
            and f is not None
            and f['size'] <= PLAIN * size
            and cap['size'] >= LARGE * f['size']
            and ACROSS[0] * size <= f['x0'] - cap['x1'] <= ACROSS[1] * size
            and DOWN[0] * size <= f['top'] - cap['top'] <= DOWN[1] * size
        ]
        if len(beside) != 1 or beside[0][1] != 'P':
            continue
        said = [
            one_case(t) for t in (''.join(c['text'] for c in beside[0][2]), text(beside[0][2]))
        ]  # as drawn, then with spaces from gaps: a PDF may draw none
        word = next((w for w in said if w and known(letter + w)), None)
        if word:
            out.append((block[0], beside[0][0], letter, word))
    twice = [id(p[1]) for p in out]
    return [
        p for p in out if twice.count(id(p[1])) == 1
    ]  # two letters beside one paragraph: neither is its first letter
