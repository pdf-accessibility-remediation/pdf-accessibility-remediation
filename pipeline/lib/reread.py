"""reread.py: which scanned pages are read again by OCR, and what the new reading lost or left out (#227, checklist 3.1 and 3.6).
Local, no model, text and counts only. Used by intake.py (the work) and webapp/lang.py (the question), so both follow one rule.

A re-read for Chinese, Japanese or Korean uses other language packs, and Tesseract then reads most superscript note numbers as
punctuation ("word.32" comes back as "word.?*"): on one test book 220 of 233. So only the pages that need it are read again, each
page read again is compared with its old text, and a person sees every difference. Every result here is a suspicion from a comparison,
never a verified error; a page that isn't listed is not thereby correct.

    proposal(named, layer, image, kept, poor) -> {page: reason}   the pages offered, with one page on each side of a page found
    whole_only(layer_test)         -> why only the whole PDF is offered, or ''
    parse(text, pages) / spell(pages)   "35-37, 41" <-> [35, 36, 37, 41]
    notes_of(old, new)             -> {'kept', 'lost', 'changed', 'not_compared'} of one page's note numbers
    notes(old, new)                -> ({page: ...}, totals)
    lone_kana(rows)                -> the words of the check's reading that are one kana between Latin letters
    repaired(seen, text)           -> None, or ('not_repaired' | 'unclear', record)
"""

import bisect, difflib, re

NAMED, NEXT, POOR, NO_TEXT = 'named by the check', 'next to a named page', 'existing text hard to read', 'no text'


# ------------------------------------------------------------------ which pages
def proposal(named, layer, image=(), kept=(), poor=()):
    """One page on each side of a page found is enough: on 22 test books it took in 6 of 17 pages the check had missed, and filling longer
    gaps as well took in one more. layer: the pages with an existing OCR layer; a page with its own text is never offered."""
    ok = set(layer) - set(kept)
    out = {p: NO_TEXT for p in image}
    out.update({p: POOR for p in poor if p in ok})
    out.update({q: NEXT for p in named if p in ok for q in (p - 1, p + 1) if q in ok})
    out.update({p: NAMED for p in named if p in ok})
    return dict(sorted(out.items()))


def whole_only(layer_test):
    """Old text that is doubtful throughout isn't worth keeping on the other pages."""
    t = layer_test or {}
    if t.get('verdict') not in ('doubtful', 'unusable'):
        return ''
    n = t.get('scored') or 0
    return f'The existing OCR text is doubtful throughout the PDF: on {n} sample page{"" if n == 1 else "s"} it often differs from a second reading. So all scanned pages are read again, not only some.'


def spell(pages):
    """[35, 36, 37, 41] -> '35-37, 41'."""
    out = []
    for p in sorted(set(pages)):
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return ', '.join(str(a) if a == b else f'{a}-{b}' for a, b in out)


def parse(text, pages):
    """The pages a person (or REOCR_PAGES) names. ValueError, in plain words, for anything that isn't a page of the PDF."""
    t = '-'.join(p.strip() for p in re.split(r'[-\u2010-\u2014]', str(text or '')))
    out = set()
    if not t:
        raise ValueError('Enter at least one page number.')
    for x in re.split(r'[\s,;]+', t):
        if not x:
            continue
        m = re.fullmatch(r'(\d{1,5})(?:-(\d{1,5}))?', x)
        if not m:
            raise ValueError(f'"{x[:20]}" isn\'t a page number. Enter pages such as 35-37, 41.')
        a, b = int(m[1]), int(m[2] or m[1])
        if a > b:
            raise ValueError(f'"{x[:20]}" runs backward. Enter the lower page first.')
        if a < 1 or b > pages:
            raise ValueError(f'This PDF has pages 1 to {pages:,}, so "{x[:20]}" isn\'t in it.')
        out |= set(range(a, b + 1))
    return sorted(out)


# ------------------------------------------------------------------ note numbers
WORDS = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
TIGHT = re.compile(
    r"([.,;:)\]!?\"'\u201d\u2019\u00bb]{0,3})(\d{1,3})(?![\w%]|[.,:/\u2013-]\d)"
)  # "harbor.12", "harbor,\u201d12", "harbor12"
LOOSE = re.compile(
    r"([.!?)\]\"\u201d\u2019\u00bb]{1,3}) (\d{1,3})(?=\s+[\"'\u201c\u2018(]?[A-Z]|\s*$)"
)  # "harbor. 12 The": only between two sentences
AROUND = re.compile(r'[^\w\s]{0,6}(?:\s{0,2}[^A-Za-z\s]{1,5})?')  # what the new reading has there
LONG = 4  # letters of the word before it: "No. 12" and "p. 3" are no notes


def note_marks(text):
    """[(the word's number on the page, word, mark, number)]: a note number right after a word, or after its punctuation. An ordinary
    number stands after a space inside its sentence ("Drawer 15", "in March, 12 boats"), so it isn't one."""
    t = text or ''
    out = []
    ws = [(m.start(), m.end(), m.group()) for m in WORDS.finditer(t)]
    for i, (a, b, w) in enumerate(ws):
        if len(w) < LONG or a and t[a - 1].isdigit():
            continue
        m = TIGHT.match(t, b) or LOOSE.match(t, b)
        if m:
            out.append((i, w, m[1], m[2]))
    return ws, out


def notes_of(old, new):
    """The old text's note numbers against the new text. The two texts are lined up word by word, so a word that stands on the page twice is
    compared at its own place. not_compared: the word itself came back differently, so nothing can be said about its number."""
    ws, marks = note_marks(old)
    r = {'kept': 0, 'lost': [], 'changed': [], 'not_compared': 0}
    if not marks:
        return r
    nw = [(m.start(), m.end(), m.group()) for m in WORDS.finditer(new or '')]
    sm = difflib.SequenceMatcher(None, [w.lower() for _, _, w in ws], [w.lower() for _, _, w in nw], autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    at = [b.a for b in blocks]
    seen = {}
    for j, (_, _, w) in enumerate(nw):
        seen.setdefault(w.lower(), []).append(j)
    for i, w, mark, n in marks:
        k = bisect.bisect_right(at, i) - 1
        j = None
        if k >= 0 and i < blocks[k].a + blocks[k].size:
            j = blocks[k].b + i - blocks[k].a
        elif len(seen.get(w.lower(), [])) == 1:
            j = seen[w.lower()][0]  # read in another place (columns): there only once
        if j is None:
            r['not_compared'] += 1
            continue
        m = AROUND.match(new, nw[j][1])
        got = re.sub(r'\D', '', m[0])
        if got == n:
            r['kept'] += 1
        elif got:
            r['changed'].append(f'{n} \u2192 {got}')
        else:
            r['lost'].append(n)
    return r


# ------------------------------------------------------------------ the characters the check saw
CHARS = re.compile(r'[\u3041-\u3096\u30a1-\u30fa\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]')
# compared from 6 clear characters on, 6 of them different (on all 5 test pages with fewer different ones, long dashes and accents had been read as の or 一, and the
# pages print no such character) · fewer than 60% of all the check read there written = not repaired (170 pages of 22 test books: 83 listed, against 46 when only the
# clear characters counted; 15 of the 16 added pages looked at lacked characters, and the sixteenth is one of those 5) · 10 written where few were seen
# One more page of romanized Japanese reached 6 different ones: its letters with a macron, such as ō, had been read as の, ヵ or な. So a single kana between
# Latin letters isn't counted here (lone_kana).
SEEN, SHARE, FALSE = 6, 0.6, 10
KANA = re.compile(r'[\u3041-\u3096\u30a1-\u30fa]')
LATIN = re.compile(r'[A-Za-z\u00c0-\u024f\u1e00-\u1eff]')
TOUCH = 0.3  # of the letter height: a gap up to this is inside a word, or a tight one between two


def lone_kana(rows):
    """The numbers of the words (Tesseract's TSV rows, dicts) that are one kana between Latin letters: the words beside it on its line all hold a Latin letter,
    and one of them touches it. A single Chinese character, two kana together and a kana standing apart are none of these: print can hold them."""
    lines, out = {}, set()
    for i, w in enumerate(rows):
        if (w.get('text') or '').strip():
            lines.setdefault(tuple(w.get(k) for k in ('block_num', 'par_num', 'line_num')), []).append((i, w))
    num = lambda w, k: int(w.get(k) or 0)
    for ws in lines.values():
        for k, (i, w) in enumerate(ws):
            if not KANA.fullmatch(w['text'].strip()):
                continue
            pairs = [(ws[j][1], w) if j < k else (w, ws[j][1]) for j in (k - 1, k + 1) if 0 <= j < len(ws)]
            if not pairs or not all(LATIN.search((b if a is w else a)['text']) for a, b in pairs):
                continue
            try:
                near = any(
                    num(b, 'left') - num(a, 'left') - num(a, 'width') <= TOUCH * max(num(a, 'height'), num(b, 'height'))
                    for a, b in pairs
                )
            except ValueError:
                continue
            if near:
                out.add(i)
    return out


def scripts(text):
    """How many of a text's characters are Chinese characters (Japanese and Korean print use them too), kana and Hangul."""
    c = CHARS.findall(text or '')
    kana = sum('\u3041' <= x <= '\u30fa' for x in c)
    hangul = sum('\uac00' <= x <= '\ud7af' for x in c)
    return {'han': len(c) - kana - hangul, 'kana': kana, 'hangul': hangul}


def repaired(seen, text):
    """seen: what intake's check read on the page image (cn: clear characters; cd: different ones among them; n60: all it read with fair confidence).
    text: the new reading. Clear characters decide whether the page prints any. The new text is then measured against the wider count, because on
    small glossary print the clear ones are a fraction of the page. Counting only: as many characters as the check saw is no proof that they are the
    right ones, so a page that passes isn't reported as correct anywhere."""
    if not seen:
        return None
    seen = {**seen, **(seen.get('apart') or {})}  # without a single kana between Latin letters, when the page has one
    n, w = seen.get('cn') or 0, len(CHARS.findall(text or ''))
    d = seen.get('cd', n) or 0
    m = max(n, seen.get('n60') or 0)
    if min(n, d) >= SEEN and w < SHARE * m:
        return 'not_repaired', {
            'seen': m,
            'written': w,
            'why': f'the check read about {m} characters on the page image, and the new text holds {w or "none"}',
        }
    if min(n, d) < SEEN and w >= FALSE:
        few = f', only {d} of them different,' if n >= SEEN else ''
        return 'unclear', {
            'seen': n,
            'different': d,
            'written': w,
            'why': f'the new text holds {w} characters, and the check read {n or "none"}{few} on the page image: they may be misread print',
        }
    return None


def result(base, old, new, seen, scanned, images, language):
    """intake.json's `reread` after the reading. base: what was offered and asked. old, new: {page: text} of the pages read again."""
    b = dict(base or {})
    asked = b.get('asked') or []
    kept = b.get('kept') or []
    prop = b.get('proposed') or {}
    left = sorted(set(scanned) - set(new))
    n = len(left)
    r = {
        **b,
        'scope': 'pages' if asked else 'book',
        'language': language,
        'read': sorted(new),
        'left': n,
        'added_by_person': [p for p in asked if str(p) not in prop],
        'not_repaired': {},
        'unclear': {},
    }
    if images:
        r['read_first_time'] = sorted(images)
    for p in sorted(new):
        x = repaired(seen.get(p), new[p])
        if x:
            r[x[0]][str(p)] = x[1]
    r['notes'], r['notes_total'] = notes(old, new)
    k = f'{"On PDF " + spell(kept) + " a person kept the existing OCR text."}' if kept else ''
    r['scripts'] = {
        str(p): scripts(new[p]) for p in sorted(new) if p in seen
    }  # the new text's own characters, zeros included
    r['saw'] = {
        str(p): {s: seen[p].get(s) or 0 for s in ('han', 'kana', 'hangul')}
        for p in sorted(new)
        if isinstance(seen.get(p), dict) and 'kana' in seen[p]
    }  # and the page image's, read before
    looked = sum(p in seen for p in new)
    rest = len(new) - looked
    r['compared'] = looked  # a whole PDF: the pages the check named, their neighbors and a sample
    if asked and n:
        r['unchecked'] = (
            (f'The other {n:,} scanned pages keep their' if n > 1 else 'One other scanned page keeps its')
            + ' existing OCR text. '
            + ('They were not read again and may' if n > 1 else 'It was not read again and may')
            + ' still lack characters.'
            + (' ' + k if k else '')
        )
    elif kept:
        r['unchecked'] = k[:-1] + ', so it was not read again there.'
    if rest:
        r['unchecked'] = ' '.join(
            x
            for x in (
                r.get('unchecked'),
                f'Only {looked:,} of the {len(new):,} pages read again {"was" if looked == 1 else "were"} compared with the page image for missing characters.'
                if looked
                else 'The pages read again were not compared with the page image for missing characters.',
            )
            if x
        )
    return r


def say(r):
    """[(what, why, pages)] for the report's CHECK list, in plain words."""
    out = []
    t = r.get('notes_total') or {}
    pg = lambda d: sorted(map(int, d))
    if r.get('notes'):
        ex = '; '.join(f'PDF {p}: ' + ', '.join(v['lost'] + v['changed']) for p, v in list(r['notes'].items())[:6])
        more = len(r['notes']) - 6
        out.append(
            (
                'OCR text read again: note numbers lost',
                f'compared with the old text, the new OCR reading seems to have lost {t["lost"]} and changed {t["changed"]} of '
                f'{t["lost"] + t["changed"] + t["kept"]} note numbers ("word.32" read as "word.?"): {ex}'
                + (f' and {more} more page{"s" if more > 1 else ""}' if more > 0 else '')
                + (f'. {t["not_compared"]} more could not be compared' if t['not_compared'] else '')
                + '. This is a comparison, not a verified error. The printed pages are unchanged and show the numbers: compare each page before the new text is approved',
                pg(r['notes']),
            )
        )
    if r.get('not_repaired'):
        out.append(
            (
                'OCR text read again: not repaired',
                'on these pages the new text holds far fewer Chinese, Japanese or Korean characters than the check read on the page image ('
                + '; '.join(
                    f'PDF {p}: {v["written"]} of about {v["seen"]}' for p, v in list(r['not_repaired'].items())[:12]
                )
                + '). The text is still missing from them: a person who reads the language types it, '
                'or describes the page',
                pg(r['not_repaired']),
            )
        )
    if r.get('unclear'):
        out.append(
            (
                'OCR text read again: characters to compare',
                'on these pages the new text holds Chinese, Japanese or Korean characters that the check did not read on the page image. They may be misread '
                'print: a person compares them with the page',
                pg(r['unclear']),
            )
        )
    return out


def notes(old, new):
    """old, new: {page: text}. ({page: {'lost', 'changed', 'not_compared'}}, totals): a page is listed from one number on."""
    out, tot = {}, {'lost': 0, 'changed': 0, 'kept': 0, 'not_compared': 0}
    for p in sorted(old):
        r = notes_of(old[p], new.get(p))
        tot['kept'] += r['kept']
        tot['not_compared'] += r['not_compared']
        tot['lost'] += len(r['lost'])
        tot['changed'] += len(r['changed'])
        if r['lost'] or r['changed']:
            out[str(p)] = {
                'lost': r['lost'],
                'changed': r['changed'],
                **({'not_compared': r['not_compared']} if r['not_compared'] else {}),
            }
    return out, tot
