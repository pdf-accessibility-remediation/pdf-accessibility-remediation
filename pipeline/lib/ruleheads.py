"""ruleheads.py (#227, 259): the headings that a rule added or changed after the AI's decisions, and what a person chose for each.

Two steps of apply.py do this: `missed_h1` (a second title given the level of the same kind of heading on its page) and `contents_heads`
(a paragraph that is a title the contents page names). They run after the work order, so the first review never showed them.

    rows(ap)                 every such heading of a finished result (record.json's `apply`), decided or not, in the rules' order
    offers(ap, wo)           them as "Review Again" shows them: with the choice of the session it starts from (wo: that session's order)
    addable(offers)          offers() in the shape of core.addable(), under KIND
    add(wo, t, v, reviewer)  one choice into the work order. Returns why it is refused, or None
    settle(wo, refused)      after every addition: a tag whose type is also decided elsewhere keeps that decision
    check_orders(wo, adds)   the check's part: drops every entry that isn't exactly a current offer with a choice and a name
    match(rows, spec)        apply.py: {place in spec: place in rows}

A choice is an entry of the work order's `rule_headings`: {id, step, obj?, page, text, at, type, by, on}. type is P ("Not a Heading") or H1 to H6.
A tag of the input file is found by its object number. One made while the book was processed has no number that lasts, so it is found by its
page, its text and `at`, its place among the rows with the same step, page and text. Who chose comes from the server, as in review/approvals.py.
"""
import collections, datetime, hashlib

KEY, KIND = 'rule_headings', 'rule_heading'
STEPS = ('missed_h1', 'contents_heads')
TYPES = ('P', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6')
SPEC = ('id', 'step', 'obj', 'page', 'text', 'at')                # what names a heading: the same in the order, the log and the offer
GONE = 'the rule did not add or change this heading this time, so there was nothing to decide'
NOBODY = 'no name is given for who chose this heading'
UNKNOWN = 'not a heading that this review offered'
ELSEWHERE = 'the level of this heading is also decided on another card'

def _l(x): return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []
def _name(r): return r.get('step'), r.get('page'), r.get('text')
def _id(r): return r.get('obj') or f'p{r["page"]}-{r["step"]}-{hashlib.sha256(str(r["text"]).encode()).hexdigest()[:8]}-{r["at"]}'

def rows(ap):
    """[{id, step, obj?, page, text, at, now, like?, decided?}]: `now` is the level the rule gave, or P for a title it left as a paragraph."""
    ap = ap or {}; ch = ap.get('contents_heads') or {}; done = _l((ap.get(KEY) or {}).get('done')); taken = collections.defaultdict(set)
    for d in done: taken[_name(d)].add(d.get('at'))
    out = [{**{k: d[k] for k in (*SPEC, 'like') if d.get(k) is not None}, 'now': d.get('was') or 'P', 'decided': {k: d.get(k) for k in ('to', 'by', 'on')}} for d in done]
    for step, rs in (('missed_h1', ap.get('missed_h1')), ('contents_heads', ch.get('made')), ('contents_heads', ch.get('level'))):
        for r in _l(rs):
            x = {'step': step, **{k: r[k] for k in ('obj', 'page', 'text', 'like') if r.get(k) is not None}, 'now': r.get('to') or 'P'}
            if not isinstance(x.get('page'), int) or 'text' not in x: continue
            x['at'] = next(n for n in range(len(taken[_name(x)]) + 1) if n not in taken[_name(x)]); taken[_name(x)].add(x['at'])
            out.append({'id': _id(x), **x})
    return sorted(out, key=lambda x: (x['page'], STEPS.index(x['step']), x.get('at') or 0))

def match(rs, spec):
    """By object number first. Two that both have a number and differ are never the same heading."""
    seen, at, out = collections.Counter(), [], {}
    for r in rs: at.append(r.get('at', seen[_name(r)])); seen[_name(r)] += 1      # its own place when it has one: rs may be only a part of the rows
    free = set(range(len(rs)))
    for n, it in enumerate(spec):
        hit = next((i for i in sorted(free) if it.get('obj') and rs[i].get('obj') == it['obj'] and rs[i].get('step') == it.get('step')), None)
        if hit is not None: out[n] = hit; free.discard(hit)
    for n, it in enumerate(spec):
        if n in out: continue
        hit = next((i for i in sorted(free) if _name(rs[i]) == _name(it) and at[i] == it.get('at') and not (it.get('obj') and rs[i].get('obj'))), None)
        if hit is not None: out[n] = hit; free.discard(hit)
    return out

def offers(ap, wo=None):
    out = rows(ap); spec = _l((wo or {}).get(KEY)); by_id = {r['id']: i for i, r in enumerate(out)}; hits = {}
    rest = [n for n, it in enumerate(spec) if by_id.get(it.get('id')) is None]
    for n, it in enumerate(spec):
        if n not in rest: hits[n] = by_id[it['id']]
    left = [i for i in range(len(out)) if i not in hits.values()]
    hits.update({rest[n]: left[i] for n, i in match([out[i] for i in left], [spec[n] for n in rest]).items()})
    for n, it in enumerate(spec):
        e = {k: it.get(k) for k in ('type', 'by', 'on')}
        if n in hits: out[hits[n]].update(id=it['id'], earlier=e)      # its id stays: the choices of a session name it
        else: out.append({**{k: it[k] for k in SPEC if it.get(k) is not None}, 'now': None, 'earlier': e})     # no longer found: still shown, so that it can be taken back
    return sorted(out, key=lambda x: (x.get('page') or 0, STEPS.index(x['step']) if x.get('step') in STEPS else 9))

def addable(offered, labels=None):
    lab = lambda p: (labels or {}).get(str(p)) or (labels or {}).get(p)
    return [{'id': f'add:{KIND}:{o["id"]}', 'kind': KIND, 'key': KIND, 'target': o['id'], 'label': f'Heading on PDF {o.get("page")}', 'page': o.get('page'), 'page_label': lab(o.get('page')),
             'before': o.get('now'), 'default': None, 'edit': KIND, 'options': list(TYPES), 'context': {}, 'images': [], 'offer': {k: o[k] for k in (*SPEC, 'like', 'now') if o.get(k) is not None},
             **({'earlier': o['earlier']} if o.get('earlier') else {})} for o in offered]

def add(wo, t, v, reviewer='', tag=None):
    if v not in TYPES: return 'not a heading level'
    e = t.get('earlier') or {}; same = e.get('type') == v and e.get('by')
    who = {'by': e['by'], 'on': e.get('on')} if same else {'by': str(reviewer or '').strip(), 'on': datetime.date.today().isoformat()}
    wo.setdefault(KEY, []).append({**{k: t['offer'][k] for k in SPEC if k in t['offer']}, 'type': v, **who, **(tag or {})})
    return None

def settle(wo, refused):
    also = {it.get('obj') for it in _l(wo.get('retype'))} - {None}; keep = []
    for it in wo.get(KEY) or []:
        if it.get('obj') in also: refused.append({'id': f'add:{KIND}:{it["id"]}', 'why': ELSEWHERE})
        else: keep.append(it)
    if KEY not in wo: return
    if keep: wo[KEY] = keep
    else: del wo[KEY]

def check_orders(wo, adds, drop):
    if KEY not in wo: return
    offered = {t['target']: t['offer'] for t in _l(adds)}; good, seen = [], set()
    for it in wo[KEY] if isinstance(wo[KEY], list) else []:
        o = offered.get(it.get('id')) if isinstance(it, dict) else None
        why = (UNKNOWN if o is None or any(it.get(k) != o.get(k) for k in SPEC) else 'the same one twice' if it['id'] in seen else 'not a heading level' if it.get('type') not in TYPES
               else NOBODY if not it.get('by') else '')
        if why: drop(KEY, it, why); continue
        seen.add(it['id']); good.append(it)
    if good: wo[KEY] = good
    else: del wo[KEY]

def short(it): return {k: it.get(k) for k in ('page', 'type')} if isinstance(it, dict) else it

def became(d):
    """What a decided heading (a row of the log's `done`) is now, in words."""
    to, was = d.get('to'), d.get('was') or 'P'
    if to == 'P': return 'not a heading' if was != 'P' else 'stays a paragraph'
    return f'stays {to}' if to == was else f'is now {to}'
