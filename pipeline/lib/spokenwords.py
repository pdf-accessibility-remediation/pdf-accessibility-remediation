"""spokenwords.py: which printed words a spoken text (the work order's actual_text) actually changes (#180, Executor:
spoken text on a whole heading hides the language of words inside it). Pure functions on pdfplumber-style characters;
apply.py places the result (op_actual_text, plan_heading_spoken) and verify.py reads an element back the same way.

    analyse(chars, spoken, page_chars=None) -> dict, or None when the spoken text doesn't line up with the characters

A printed word is a stretch of characters between white-space characters or gaps (lib/gaptext.breaks, the gap text's own
word breaks). Against the spoken text, a word differs when the spoken text
  - changes a letter's case ("ChaPter" -> "Chapter");
  - drops a line-end hyphen ("Entrench-|ment" -> "Entrenchment");
  - joins it to the next word: the print has a space character or a gap there and the spoken text has none ("Japa nese"
    -> "Japanese", "T EIKA" -> "Teika").
A missing space is a place where the spoken text has a space and the characters have no space character: the label |
title boundary that `merges` leaves ("ChaPter 6" | "Demons…"). Under policy S (Patrick, 2026-11-30, Q3) the spoken text
keeps every such space, so apply.py carries it in the spoken text of a Span beside it. An element whose characters hold
no space character at all (an OCR layer like sojourners') is read from its gaps everywhere, so there a gap counts as a
space and no space is missing.

Sponsor rule 1 still decides what may be spoken (lib/hyphens.spoken_matches_print); this module only finds where the
spoken text differs, so the Span covers the fewest words."""

import unicodedata
from lib import gaptext

HY = '-‐‑­'


def nf(t):
    return unicodedata.normalize('NFKC', t).casefold()


def analyse(chars, spoken, page_chars=None):
    """chars: the element's characters in content order (dicts with text, x0, x1, top, bottom, size; others kept).
    Returns {'chars': the characters read (those with text), 'word': word number per character (None for white space),
    'words': [[character indexes]], 'differ': {word number: {kinds}}, 'missing': [(p, i)] (a space the spoken text adds
    between characters p and i), 'span': {character index: (start, end) in spoken}, 'nospace': bool}, or None."""
    cs, brk = gaptext.breaks(chars, page_chars)
    if not cs:
        return None
    nospace = not any(not c['text'].strip() for c in cs)
    word, words, cur = [None] * len(cs), [], None
    prev_ws = True
    for i, c in enumerate(cs):
        if not c['text'].strip():
            prev_ws = True
            continue
        if prev_ws or brk[i] or cur is None:
            words.append([])
            cur = len(words) - 1
        word[i] = cur
        words[cur].append(i)
        prev_ws = False
    ns = [i for i in range(len(cs)) if word[i] is not None]
    differ, missing, span = {}, [], {}

    def mark(w, k):
        differ.setdefault(w, set()).add(k)

    j, n = 0, len(spoken)
    for t, i in enumerate(ns):
        gap = 0
        while j < n and spoken[j].isspace():
            j += 1
            gap += 1
        if t > 0:
            p = ns[t - 1]
            raw_ws = any(not cs[q]['text'].strip() for q in range(p + 1, i))
            gt_sp = word[p] != word[i]
            if gap and not raw_ws and not (nospace and gt_sp):
                missing.append((p, i))
            if (raw_ws or gt_sp) and not gap and span[p][0] < span[p][1]:
                mark(word[p], 'joined')
                mark(word[i], 'joined')
        ch = cs[i]['text']
        L = len(nf(ch))
        seg = spoken[j : j + L]
        if L and len(seg) == L and not any(x.isspace() for x in seg) and nf(seg) == nf(ch):
            if unicodedata.normalize('NFKC', seg) != unicodedata.normalize('NFKC', ch):
                mark(word[i], 'letter case')
            span[i] = (j, j + L)
            j += L
        elif ch in HY and len(ch) == 1:
            mark(word[i], 'line-end hyphen')
            nxt = next((q for q in ns[t + 1 :]), None)
            if nxt is not None and word[nxt] != word[i]:
                mark(word[nxt], 'line-end hyphen')
            span[i] = (j, j)
        else:
            return None
    while j < n and spoken[j].isspace():
        j += 1
    if j != n:
        return None
    return {
        'chars': cs,
        'word': word,
        'words': words,
        'differ': differ,
        'missing': missing,
        'span': span,
        'nospace': nospace,
    }


def slice_of(an, spoken, idx, lead=False, trail=False):
    """The spoken text for the characters idx (indexes into an['chars'], in order): from the first character's spoken start
    to the last one's end, as the spoken text has it, with a space before (lead) or after (trail) when the Span carries a
    missing space."""
    ks = [i for i in idx if i in an['span']]
    if not ks:
        return ''
    s = spoken[an['span'][ks[0]][0] : an['span'][ks[-1]][1]]
    return (' ' if lead else '') + s + (' ' if trail else '')


def groups_of(an):
    """The differing words, adjacent ones together: [[word numbers]]."""
    out, cur = [], []
    for w in range(len(an['words'])):
        if w in an['differ']:
            cur.append(w)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def reads_as(text):
    """White space as a reader hears it: runs collapsed to one space, the ends stripped (verify's invariant, review 02 M3)."""
    return ' '.join(str(text or '').split())


def placed_words(item):
    """Where an accepted spoken text went, in plain words for library staff (the review page's helper line and review.md;
    review 02 L5): book text in double quotes, the element named by its role. An item from a record made before #180 has
    no outcome and reads as the whole element's (L6)."""
    oc = (item or {}).get('outcome')
    if oc == 'narrowed':
        gs = [g for g in item.get('groups') or [] if (g.get('printed') or '').strip()]
        words = [g['printed'] for g in gs if not g.get('space')]
        spaces = [g for g in gs if g.get('space')]  # review 04 L4: a group that only carries a space the print lacks
        out = []
        if words:
            out.append('Applied to ' + ' and '.join(f'“{w}”' for w in words) + ' only')
        if spaces:
            s_ = ' and '.join(f'{g["space"]} “{g["printed"]}”' for g in spaces)
            out.append(('a space is added ' if words else 'A space is added ') + s_)
        if out:
            return '; '.join(out)
    if oc == 'not_needed':
        return 'Not needed: the printed words already read this way'
    if oc == 'removed':
        return 'Not applied' + (f': {item["why"]}' if item.get('why') else '')  # #215: words a person corrected beneath
    role = (item or {}).get('role')
    whole = f'Applied to the whole {role}' if role and role != 'element' else 'Applied to all of its text'
    return whole + (f': {item["why"]}' if item.get('why') else '')
