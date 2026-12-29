"""opwords.py: where each letter of a page's words stands in the text operators that draw it (#224).

    places(chars, ops)     -> ({id(character): [(operator number, offset), …]}, runs that don't match)
    pieces(word, at)       -> [(letter, operator number, offset), …] of one word, or None when a letter has no place
    runs(pieces)           -> [(operator number, start, end), …]: the word's piece in each operator
    share_out(parts, new)  -> the new spelling cut into one slice per piece, or None when it has too few letters
    share_line(parts, new) -> as share_out for a Chinese or Japanese line, where a slice may be longer or empty; None when a Latin word it changes stands in several pieces

Many OCR layers draw one word with several operators, often each in its own marked content ("nibbii", "na"). Read operator by
operator, such a word is never found. Here the words come from the page's characters, as the audit and the review page have them,
and each letter is followed to its operator. A piece can only be changed where it stands, so a new spelling is shared out over
the word's pieces. Nothing here changes a PDF.
"""

import collections, difflib
from lib import scripts


def places(chars, ops):
    """chars: a page's characters (lib/plumb_fix: text, mcid, mcs) in the order they are drawn. ops: its text operators as [(stream
    key, MCID, text)]; the operators of one marked run stand in drawing order. Run by run, the two must hold the same letters in the
    same order: a run that doesn't gives no place, and its (stream key, MCID) is named in the second value."""
    by_c, by_o = collections.defaultdict(list), collections.defaultdict(list)
    for c in chars:
        if c.get('mcid') is not None and not c['text'].isspace():
            by_c[(c.get('mcs'), c['mcid'])].append(c)
    for k, (sk, m, t) in enumerate(ops):
        by_o[(sk, m)] += [(k, i, ch) for i, ch in enumerate(t) if not ch.isspace()]
    out, bad = {}, []
    for key, os_ in by_o.items():
        cs = [
            (c, ch) for c in by_c.get(key, ()) for ch in c['text'] if not ch.isspace()
        ]  # a ligature is one character and two letters
        same = lambda: ''.join(ch for _, ch in cs) == ''.join(ch for *_, ch in os_)
        if not same():
            os_ = [o for o in os_ if o[2] != '\xad']  # pdfplumber gives a simple font's soft hyphen as a space (#224)
        if not same():
            bad.append(key)
            continue
        for (c, _), (k, i, _ch) in zip(cs, os_):
            out.setdefault(id(c), []).append((k, i))
    return out, bad


def pieces(word, at):
    out = []
    for c in word:
        ps = at.get(id(c))
        if not ps:
            return None
        out += [(ch, k, i) for (k, i), ch in zip(ps, [x for x in c['text'] if not x.isspace()])]
    return out


def runs(p):
    out = []
    for _ch, k, i in p:
        if out and out[-1][0] == k and out[-1][2] == i:
            out[-1][2] = i + 1
        else:
            out.append([k, i, i + 1])
    return [tuple(x) for x in out]


def share_out(parts, new):
    """parts: a word's pieces, in order. The slices join back to new exactly, and each has a letter at least. A letter both spellings
    have stays in its own piece; a changed stretch that runs across a cut is divided in proportion."""
    if len(parts) == 1:
        return [new]
    if len(new) < len(parts):
        return None
    old = ''.join(parts)
    a, b = (t.casefold() if len(t.casefold()) == len(t) else t for t in (old, new))
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    cuts, n = [], 0
    for j, p in enumerate(parts[:-1], 1):
        n += len(p)
        at = len(new)
        for tag, i1, i2, j1, j2 in ops:
            if i1 <= n <= i2 and i2 > i1:
                at = (
                    j1 + (n - i1) if tag == 'equal' else j2 if n == i2 else j1 + round((n - i1) * (j2 - j1) / (i2 - i1))
                )
                break
        cuts.append(min(max(at, (cuts[-1] if cuts else 0) + 1), len(new) - (len(parts) - j)))
    b = [0, *cuts, len(new)]
    return [new[x:y] for x, y in zip(b, b[1:])]


def share_line(parts, new):
    """A Chinese or Japanese line has no spaces, so a page's words have it as one word, often drawn letter by letter. Every letter stays in its
    piece, an added one goes to the letter before it. Where letters are taken out, those after them move up, so the empty pieces are the last
    ones: a hole inside the line would read as a space."""
    own = [k for k, p in enumerate(parts) for _ in p]
    out = [''] * len(parts)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ''.join(parts), new, autojunk=False).get_opcodes():
        for x in range(j1, j2):
            out[
                own[
                    i1 + x - j1
                    if tag == 'equal'
                    else i1 + (x - j1) * (i2 - i1) // (j2 - j1)
                    if i2 > i1
                    else max(i1 - 1, 0)
                ]
            ] += new[x]
    if '' in out:
        k = out.index('')
        rest = ''.join(out[k:])
        for j in range(k, len(parts)):
            n = len(parts[j]) if j < len(parts) - 1 else len(rest)
            out[j], rest = rest[:n], rest[n:]
    latin = lambda c: c.isalnum() and not scripts.CJK.match(c)
    full = [j for j, q in enumerate(out) if q]
    return (
        None
        if any(
            (parts[j], parts[k]) != (out[j], out[k]) and latin(out[j][-1]) and latin(out[k][0])
            for j, k in zip(full, full[1:])
        )
        else out
    )
