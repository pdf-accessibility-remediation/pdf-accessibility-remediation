"""lib/pagemap.py: which page of an earlier PDF each page of an edited one is (#195), for lib/carryover.py and lib/handedit.py.

    from lib import pagemap
    fb = pagemap.fingerprints(images, chars)         # a page's text and pictures, from handedit.read: [one per page, in order]
    pm = pagemap.align(fb, fe)                       # the page map of the earlier file (fb) and the edited one (fe)
    pagemap.shift(pm, 12)                            # (new page, 'same' | 'place', None)  or  (None, None, why)
    pagemap.shift_range(pm, [201, 230])              # ([first, last] in the edited file, how, None)  or  (None, None, why)
    pagemap.words(pagemap.summary(pm))               # the change in a sentence for a report, '' when no page moved

A page is "the same" (`'same'`) when its text without white space and its pictures (sha256) are those of exactly one earlier
page, found by difflib's SequenceMatcher over the pages in order. A page that is paired only by its place (`'place'`) is one whose
text or pictures were edited but which sits between two matched pages and still reads about the same (a text ratio of at least
0.6, or no text and the same number of pictures; in a block that gained or lost pages, the most alike page with text, in order, and a
page with no text when it is the only one with its number of pictures on each side; only for small blocks), or a page that looks like another that was kept or removed (a repeated
fingerprint whose count differs, so which of them went is unknown). Every other page is `added` (only in the edited file) or
`removed` (only in the earlier one). With the same page count and every page paired with its own number the map is the identity:
every page is then taken as `'same'`, as the page keys were before the page count could change.
A range shifts as `'same'` only when every page in it is `'same'` and none was added or removed inside it; a page added or
removed inside it, or paired by place, makes it `'place'`; a range whose first or last page was removed is not carried.
Nothing is read from disk here and nothing is sent anywhere.
"""

import re, difflib, hashlib, unicodedata

SIMILAR = 0.6  # text ratio at which an edited page still counts as the one it was
SAMPLE = 2000  # characters of a page's text compared for that ratio
BLOCK_PAIRS = 400  # most comparisons made to pair the pages of one unequal replaced block


def _key(t):
    return re.sub(r'\s+', '', unicodedata.normalize('NFC', t or ''))


def fingerprints(imgs, chars):
    """[{'text': the page's text without white space (the first SAMPLE characters), 'id': (hash of all of it, sha256s of its images),
    'n': its image count}] for page 1..N: `imgs` {page: [{'sha256'}]} and `chars` {page: [{'text'}]} as lib/handedit.read gives."""
    out = []
    for pg in range(1, max(len(imgs), len(chars)) + 1):
        t = _key(''.join(c.get('text') or '' for c in chars.get(pg, [])))
        shas = tuple(sorted(i.get('sha256') or '' for i in imgs.get(pg, [])))
        out.append({'text': t[:SAMPLE], 'id': (hashlib.sha1(t.encode('utf-8')).hexdigest(), shas), 'n': len(shas)})
    return out


def _ratio(a, b):
    """How much two pages with different fingerprints read alike: 0 to 1 by their text; pages with no text alike only by 1.0 when they
    hold as many pictures."""
    if not a['text'] and not b['text']:
        return 1.0 if a['n'] == b['n'] else 0.0
    if not a['text'] or not b['text']:
        return 0.0
    sm = difflib.SequenceMatcher(None, a['text'], b['text'], autojunk=False)
    return sm.ratio() if sm.real_quick_ratio() >= SIMILAR and sm.quick_ratio() >= SIMILAR else 0.0


def _close(a, b):
    return _ratio(a, b) >= SIMILAR


def _pair_in_order(fb, fe, a0, a1, b0, b1):
    """[(earlier index, edited index)] for the pages of an unequal replaced block that still read alike, each earlier page taking the
    most alike later edited page, in order. Only pages with text, and only blocks of at most BLOCK_PAIRS comparisons: a larger one is
    not guessed."""
    out, j0 = [], b0
    if (a1 - a0) * (b1 - b0) > BLOCK_PAIRS:
        return out
    for a in range(a0, a1):
        if not fb[a]['text']:
            continue
        best, bj = SIMILAR - 1e-9, None
        for j in range(j0, b1):
            if not fe[j]['text']:
                continue
            r = _ratio(fb[a], fe[j])
            if r > best:
                best, bj = r, j
        if bj is not None:
            out.append((a, bj))
            j0 = bj + 1
    # pages with no text (a cover that is one picture): paired when each side has exactly one with that many pictures, and not crossing a pair
    for n in {fb[a]['n'] for a in range(a0, a1) if not fb[a]['text']}:
        ea = [a for a in range(a0, a1) if not fb[a]['text'] and fb[a]['n'] == n]
        eb = [j for j in range(b0, b1) if not fe[j]['text'] and fe[j]['n'] == n]
        if len(ea) == 1 and len(eb) == 1 and not any((a < ea[0]) != (j < eb[0]) for a, j in out):
            out.append((ea[0], eb[0]))
    return sorted(out)


def align(fb, fe):
    """The page map: {'to': {earlier page: edited page}, 'how': {earlier page: 'same'|'place'}, 'added': [edited pages],
    'removed': [earlier pages], 'before': count, 'after': count, 'identity': bool}."""
    ib, ie = [f['id'] for f in fb], [f['id'] for f in fe]
    to, how, added, removed = {}, {}, [], []
    cb, ce = {}, {}
    for x in ib:
        cb[x] = cb.get(x, 0) + 1
    for x in ie:
        ce[x] = ce.get(x, 0) + 1
    for op, a0, a1, b0, b1 in difflib.SequenceMatcher(None, ib, ie, autojunk=False).get_opcodes():
        if op == 'equal':
            for k in range(a1 - a0):
                to[a0 + k + 1] = b0 + k + 1
                how[a0 + k + 1] = (
                    'same' if cb[ib[a0 + k]] == ce[ib[a0 + k]] else 'place'
                )  # a repeated page: which of them went is unknown
        elif op == 'replace' and a1 - a0 == b1 - b0:
            for k in range(a1 - a0):
                if _close(fb[a0 + k], fe[b0 + k]):
                    to[a0 + k + 1] = b0 + k + 1
                    how[a0 + k + 1] = 'place'
                else:
                    removed.append(a0 + k + 1)
                    added.append(b0 + k + 1)
        else:
            pairs = (
                _pair_in_order(fb, fe, a0, a1, b0, b1) if op == 'replace' else []
            )  # a cover added beside an edited page
            for a, b in pairs:
                to[a + 1] = b + 1
                how[a + 1] = 'place'
            removed += [x for x in range(a0 + 1, a1 + 1) if x not in to]
            added += [x for x in range(b0 + 1, b1 + 1) if x not in {v for v in to.values()}]
    ident = not added and not removed and len(fb) == len(fe) and all(b == e for b, e in to.items())
    if ident:
        how = {b: 'same' for b in to}
    return {
        'to': to,
        'how': how,
        'added': sorted(added),
        'removed': sorted(removed),
        'before': len(fb),
        'after': len(fe),
        'identity': ident,
    }


def shift(pm, page):
    """(new page, how, None) for an earlier page, or (None, None, why in words) when the edit removed it."""
    if pm['identity']:
        return page, 'same', None
    if isinstance(page, bool) or not isinstance(page, int):
        return None, None, 'its page is not a number'
    if page in pm['to']:
        return pm['to'][page], pm['how'][page], None
    return (
        None,
        None,
        'the edit removed its page' if 1 <= page <= pm['before'] else 'its page is not in the earlier PDF',
    )


def shift_range(pm, pages):
    """([first, last], how, None) for an earlier page range, or (None, None, why in words)."""
    if not (
        isinstance(pages, (list, tuple))
        and len(pages) == 2
        and all(isinstance(p, int) and not isinstance(p, bool) for p in pages)
    ):
        return None, None, 'its pages are not a range'
    a, b = pages
    if pm['identity']:
        return [a, b], 'same', None
    if a not in pm['to'] or b not in pm['to']:
        return (
            None,
            None,
            'the edit removed a page at the end of its range'
            if 1 <= a <= b <= pm['before']
            else 'its pages are not in the earlier PDF',
        )
    na, nb = pm['to'][a], pm['to'][b]
    if nb < na:
        return None, None, 'the edit moved the pages of its range apart'
    inside = [p for p in range(a, b + 1) if pm['to'].get(p) is not None]
    sure = nb - na == b - a and all(pm['how'][p] == 'same' for p in inside) and len(inside) == b - a + 1
    return [na, nb], 'same' if sure else 'place', None


def shift_rule(pm, pages):
    """A hiding rule's pages: a range as shift_range() moves it, or three or more pages, each moved on its own. A list the edit took a
    page of keeps the others, as one to check, but never fewer than three: two numbers would be read as a range."""
    if not (
        isinstance(pages, (list, tuple))
        and len(pages) > 2
        and all(isinstance(p, int) and not isinstance(p, bool) for p in pages)
    ):
        return shift_range(pm, pages)
    if pm['identity']:
        return list(pages), 'same', None
    if any(not 1 <= p <= pm['before'] for p in pages):
        return None, None, 'its pages are not in the earlier PDF'
    kept = [p for p in pages if pm['to'].get(p) is not None]
    new = [pm['to'][p] for p in kept]
    if len(new) < 3:
        return None, None, 'the edit removed pages of its list, and too few are left'
    if any(a >= b for a, b in zip(new, new[1:])):
        return None, None, 'the edit moved the pages of its list apart'
    return new, 'same' if len(new) == len(pages) and all(pm['how'][p] == 'same' for p in kept) else 'place', None


def _spans(pages):
    pages = sorted(pages)
    out = []
    for p in pages:
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return ', '.join(f'PDF {a}' if a == b else f'PDF {a}–{b}' for a, b in out)


def words(sm):
    """What the edit did to the pages, in a sentence for a report; '' when every page is where it was. `sm` is `summary(pm)`."""
    if not sm or not (sm.get('added') or sm.get('removed') or sm.get('place')):
        return ''
    n = lambda l: f'{len(l)} page{"s" if len(l) != 1 else ""}'
    out = []
    if sm.get('added'):
        out.append(f'{n(sm["added"])} added ({_spans(sm["added"])} of the edited PDF)')
    if sm.get('removed'):
        out.append(f'{n(sm["removed"])} removed ({_spans(sm["removed"])} of the earlier PDF)')
    if sm.get('place'):
        out.append(
            f'{n(sm["place"])} paired only by their place, since their text or pictures changed ({_spans(sm["place"])})'
        )
    return '; '.join(out)


def summary(pm):
    """The map as a small dict for run.json and hand_edit.json: the counts and the pages that changed, never the whole map."""
    return {
        'before': pm['before'],
        'after': pm['after'],
        'added': pm['added'],
        'removed': pm['removed'],
        'place': sorted(e for b, e in pm['to'].items() if pm['how'][b] == 'place'),
    }
