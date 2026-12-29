"""headlist.py (#227, 283): the headings of a finished result in reading order, and what the open choices of a review make of them.

    entry(...)                    apply.py: one heading of the list it writes to its log (record.json's `apply.headings`)
    basis(ap, wo, offered)        what a reopened review keeps of the current result: its list, and the order that made it
    places(pdf, objs)             where the tags stand in the document, kept with that list for a line that a choice makes a heading
    after(basis, wo, digest...)   the list with a reviewed order's choices put in: [{page, text, level, card?, touched?, ...}]
    second(heads), skipped(heads) the H1s, and the pairs of headings between which a level is skipped (those a choice touched first)
    notes(heads)                  {card: [{say, links}]}: what the page says beside a choice

The digest names only a part of a long book's headings, and none that a rule made, so the review can't tell from it alone whether a level is
skipped. An entry: {page, text, level, obj?, style?, row?, rule?}. `level` is 1 to 6, or 0 for a line that a rule named and that is no heading
now. `obj` is the tag's number in the input file. `style` is a publisher's own tag name. `row` is the id of lib/ruleheads.py, `rule` the rule's level.
"""

import re
from lib import headgroups

KEY, FILE = 'headings', 'heading_list.json'
SAID, NAMED = 80, 4  # characters of a heading's text that are kept, and how many places a sentence names
HIDDEN = 'hidden'


def _l(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _d(x):
    return x if isinstance(x, dict) else {}


def level(t):
    return int(t[1]) if isinstance(t, str) and re.fullmatch('H[1-6]', t) else 0


def entry(page, text, tag, now, obj=None, row=None, rule=None):
    t = ' '.join(str(text or '').split())
    return {
        'page': page,
        'text': t if len(t) <= SAID else t[:SAID].rstrip() + '…',
        'level': level(now),
        **({'obj': obj} if obj else {}),
        **({'style': tag} if tag != now else {}),
        **({'row': row, 'rule': level(rule)} if row else {}),
    }


def decided(wo):
    """{obj: (type, card)} of the tags whose type an order sets. A hidden one is no heading."""
    wo = _d(wo)
    out = {
        r['obj']: (HIDDEN, r.get('_card') or f'artifacts.elements:{r["obj"]}')
        for r in _l(_d(wo.get('artifacts')).get('elements'))
        if r.get('obj')
    }
    group = {
        r['obj']: (it.get('level'), it.get('_card') or f'add:{headgroups.KIND}:{it.get("id")}')
        for it in _l(wo.get(headgroups.KEY))
        for r in _l(it.get('lines'))
        if r.get('obj')
    }
    return {
        **group,
        **{
            r['obj']: (r.get('type'), r.get('_card') or f'retype:{r["obj"]}')
            for r in _l(wo.get('retype'))
            if r.get('obj')
        },
        **out,
    }


def basis(ap, wo, offered=()):
    """None for a result from before the list was written. offered: lib/ruleheads.py offers(), whose ids may be an earlier session's."""
    rows = _d(ap).get(KEY)
    if not isinstance(rows, list):
        return None
    return {
        'rows': _l(rows),
        'types': {o: t for o, (t, _) in decided(wo).items()},
        'roles': _d(_d(wo).get('rolemap')),
        'offers': {o.get('row') or o['id']: o['id'] for o in offered},
        **({'set_here': marked} if (marked := sorted(set_here(wo))) else {}),
    }


def set_here(wo):
    """The tags whose level the pipeline set and no person approved: apply.py may have given one the AI's level back (lib/captionlevels.py)."""
    return {r['obj'] for r in _l(_d(wo).get('retype')) if r.get('obj') and r.get('ai_level')}


def places(path, objs):
    """{obj: its place in the tag tree} for the tags named by objs, or {} when the PDF can't be read: a new heading then goes last on its page."""
    import pikepdf
    from lib import pikeloops  # noqa: F401

    left, out, n = set(objs), {}, 0
    try:
        with pikepdf.open(path) as pdf:
            seen, stack = set(), [pdf.Root.StructTreeRoot]
            while stack and left:
                e = stack.pop()
                og = e.objgen
                o = f'{og[0]} {og[1]}'
                if og != (0, 0) and og in seen:
                    continue
                seen.add(og)
                n += 1
                if o in left:
                    out[o] = n
                    left.discard(o)
                k = e.get('/K')
                stack += [
                    x
                    for x in reversed(list(k) if isinstance(k, pikepdf.Array) else [k])
                    if isinstance(x, pikepdf.Dictionary)
                ]
    except (pikepdf.PdfError, OSError, AttributeError):
        return {}
    return out


def after(b, wo, by_obj, styles):
    """by_obj, styles: review/core.py _index(). b's `place` ({obj: its place in the document}) is for a heading that the result doesn't have yet."""
    if not b:
        return None
    new, old, roles, was = decided(wo), b['types'], _d(_d(wo).get('rolemap')), b['roles']
    place = _d(b.get('place'))
    rules = {r.get('id'): r for r in _l(_d(wo).get('rule_headings'))}
    out, seen = [], set()
    chosen = set(b.get('set_here') or ()) - set_here(
        wo
    )  # approved since: the PDF gets the level of the card, whichever it has now

    def own(o, st):  # the tag's level when no decision names the tag itself
        x = by_obj.get(o) or {}
        st = x.get('style') or st
        return (
            level(roles[st])
            if st in roles
            else level(x.get('level')) or level((styles.get(st) or {}).get('maps_to')) or level(st)
        )

    for r in b['rows']:
        o, st = r.get('obj'), (by_obj.get(r.get('obj')) or {}).get('style') or r.get('style')
        n, card = r.get('level') or 0, None
        seen.add(o)
        oid = b['offers'].get(r.get('row'))
        if o in new and (new[o][0] != old.get(o) or o in chosen):
            n, card = level(new[o][0]), new[o][1]  # the same decision as before gives what it gave
        elif r.get('row'):
            it = rules.get(oid)
            n, card = level(it.get('type')) if it else r.get('rule') or 0, f'add:rule_heading:{oid}' if oid else None
        elif o in new:
            card = new[o][1]
        elif (o in old or roles.get(st) != was.get(st)) and (o in by_obj or st):
            n = own(o, st)
            card = f'rolemap:{st}' if st in roles else None
        out.append(
            {
                **r,
                'level': n,
                **({'card': card} if card else {}),
                **({'touched': True} if n != (r.get('level') or 0) or r.get('row') and oid in rules else {}),
            }
        )
    add = []
    for o, x in by_obj.items():  # what the result doesn't have as a heading, and the open choices make one
        if o in seen or not isinstance(x.get('page'), int):
            continue
        st = x.get('style')
        if o in new:
            n, card = level(new[o][0]) if new[o][0] != old.get(o) else 0, new[o][1]
        else:
            n, card = (
                own(o, st) if o in old or st and roles.get(st) != was.get(st) else 0,
                f'rolemap:{st}' if st in roles else None,
            )
        if n:
            add.append(
                {
                    'page': x['page'],
                    'text': str(x.get('text') or '')[:SAID],
                    'level': n,
                    'obj': o,
                    **({'card': card} if card else {}),
                    'touched': True,
                }
            )
    for x in sorted(add, key=lambda x: (x['page'], place.get(x['obj'], 0))):
        mine = place.get(x['obj'])
        at = next(
            (
                i
                for i, r in enumerate(out)
                if (r.get('page') or 0) > x['page']
                or r.get('page') == x['page']
                and mine is not None
                and place.get(r.get('obj'), -1) > mine
            ),
            len(out),
        )
        out.insert(at, x)
    return out


def say(h):
    return (
        f'H{h["level"]} "{h["text"][:50]}" (PDF {h.get("page")})'
        if h.get('page')
        else f'H{h["level"]} "{h["text"][:50]}"'
    )


def link(h):
    return {
        'text': say(h),
        **({'card': h['card']} if h.get('card') else {}),
        **({'page': h['page']} if h.get('page') else {}),
    }


def second(heads):
    return [h for h in heads if h['level'] == 1]


def keys(heads):
    """{id(h): a name for the heading that stays the same from one check to the next}, so that a page can tell which ones are settled"""
    out, seen = {}, {}
    for h in heads:
        k = h.get('obj') or h.get('row') or f'{h.get("page")}|{h["text"]}'
        seen[k] = seen.get(k, 0) + 1
        out[id(h)] = k if seen[k] == 1 else f'{k}#{seen[k]}'
    return out


def skipped(heads):
    """[(a, b, the lines between them that a choice made ordinary text)]"""
    out, a, between = [], None, []
    for h in heads:
        if not h['level']:
            between += [h] if h.get('touched') and h.get('card') else []
            continue
        if a and h['level'] > a['level'] + 1:
            out.append((a, h, between))
        a, between = h, []
    return sorted(out, key=lambda s: not (s[0].get('touched') or s[1].get('touched') or s[2]))


def notes(heads):
    out, more, titled = {}, {}, set()

    def put(card, words, *named):
        x = {'say': words, 'links': [link(h) for h in named]}
        if card and x not in out.setdefault(card, []):
            out[card].append(x)

    for a, b, between in skipped(heads):
        w = f'A heading level is skipped here: {say(a)}, then {say(b)}.'
        at = {}  # a card that decides many lines gets one note for each place, and a few of them in words
        for h in (b, *([a] if a.get('touched') else []), *between):
            at.setdefault(h.get('card'), h)
        for card, h in at.items():
            if len(out.get(card, ())) < NAMED:
                put(card, w, *(x for x in (a, b) if x is not h))
            elif card:
                more[card] = more.get(card, 0) + 1
    for card, n in more.items():
        put(card, f'A heading level is also skipped at {n:,} additional place{"s" if n > 1 else ""}.')
    ones = second(heads)
    for h in ones if len(ones) > 1 else ():
        if h.get('card') in titled:
            continue
        others = [x for x in ones if x is not h]
        titled.add(h.get('card'))
        put(
            h.get('card'),
            f'The book has {len(ones)} titles (level 1). The other{"s are" if len(others) > 1 else " is"}: '
            + '; '.join(say(x) for x in others[:NAMED])
            + (f'; and {len(others) - NAMED} more' if len(others) > NAMED else '')
            + '. A book should have one.',
            *others[:NAMED],
        )
    for i, h in enumerate(heads):  # "Not a heading" for a line with smaller headings below
        if h['level'] or not h.get('touched') or not h.get('rule'):
            continue
        n = 0
        for x in heads[i + 1 :]:
            if x['level'] and x['level'] <= h['rule']:
                break
            n += bool(x['level'])
        if n:
            put(
                h.get('card'),
                f'{n} smaller heading{" follows" if n == 1 else "s follow"}. '
                + (
                    f'{"It" if n == 1 else "They"} will belong to the chapter before.'
                    if any(x['level'] for x in heads[:i])
                    else f'No heading stands before {"it" if n == 1 else "them"}.'
                ),
            )
    return out
