"""morenumbers.py (#227, 288): the page numbers that the AI's page-number rule missed and that the book itself confirms (lib/pagenums.py, proof()).

apply.py hides them with the rule, and says in log['page_numbers'] what became of each. When a person reviews the work order, only the numbers they saw
are hidden: a choice is an entry of the work order's `page_numbers`, {id, rule, choice, numbers, by, on}: the rule's number in the AI's order, 'hide' or
'leave', and the numbers that were shown, each {page, text, edge, at}: which edge of its page it stands at, and how far from it (pt).

    asked(wo)                the numbers to hide and those to leave, each with its entry, or None: nobody decided about them, so every confirmed one is hidden
    same(spec, row)          the two name the same number on the page
    faulty(it)               why an entry can't be used, or ''
    carry(entries, shift)    an edited PDF: the entries with the pages their numbers have there, and what could not come along (lib/carryover.py)
    report(said, …)          log['page_numbers'] as the lines of review.md
    addable(said, ai, …)     the review page: one offer for each rule that has such numbers, from the trial run's log['page_numbers'] (core.addable()'s shape)
    add(wo, t, v, reviewer)  one choice into the work order, v: {choice, sha, by, on} as it was pressed. Returns why it is refused, or None
    check_orders(wo, adds)   the check's part: an entry that isn't an offer as it was shown is dropped, and one whose rule is gone goes with the rule
    check_carried(wo, last)  decide.py --no-model: the entries that came along, on an edited PDF of `last` pages
The AI never writes one (lib/workorder_check.py)."""
import datetime, hashlib, json, re, statistics
from lib import keeplines

KEY = KIND = 'page_numbers'
CHOICES = ('hide', 'leave')
SPEC = ('page', 'text', 'edge', 'at')
SAME = 1.5                                       # pt: the same height on the page
LABEL = 'page number confirmed by the book'
NOBODY = 'no name is given for who chose these page numbers'
AGAIN = 'these page numbers have changed since they were approved'
UNKNOWN = 'not the page numbers that this review offered'
WAYS = ('place', 'label', 'hidden')              # how a number is confirmed (pagenums.proof), the weakest proof first
CHANGED = 'the page no longer matches what was approved'

def _l(x): return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []
def _bare(t): return re.sub(r'\s+', '', str(t))
def _number(x): return isinstance(x, (int, float)) and not isinstance(x, bool)
def spec(x): return {k: x[k] for k in SPEC}

def faulty(it):
    if not isinstance(it, dict): return 'an entry that is not a list of page numbers'
    if it.get('choice') not in CHOICES: return 'an entry whose choice is neither "hide" nor "leave"'
    if not str(it.get('by') or '').strip(): return NOBODY
    ns = it.get('numbers')
    return '' if isinstance(ns, list) and ns and all(isinstance(n, dict) and type(n.get('page')) is int and n.get('edge') in ('top', 'bottom') and _number(n.get('at')) and str(n.get('text') or '').strip()
                                                     for n in ns) else 'an entry without the page, the edge, the height or the text of a number'

def same(a, b): return a['page'] == b['page'] and a['edge'] == b['edge'] and _bare(a['text']) == _bare(b['text']) and abs(a['at'] - b['at']) <= SAME

def asked(wo):
    if not wo.get('reviewed_by') and KEY not in wo: return None
    out = {c: [] for c in CHOICES}
    for it in wo.get(KEY) if isinstance(wo.get(KEY), list) else []:
        if not faulty(it): out[it['choice']] += [(n, it) for n in it['numbers']]
    return out

def carry(entries, shift):
    """shift(page): (the page in the edited PDF, how, why not). Returns (entries, [(why, the pages before, the choice)])."""
    out, lost = [], {}
    for it in entries if isinstance(entries, list) else []:
        bad = faulty(it)
        if bad: lost.setdefault((bad, ''), []); continue
        kept = []
        for n in it['numbers']:
            p, _how, why = shift(n['page'])
            if p is None: lost.setdefault((why, it['choice']), []).append(n['page'])
            else: kept.append({**n, 'page': p})
        if kept: out.append({**it, 'numbers': kept})
    return out, [(why, pages, choice) for (why, choice), pages in lost.items()]

def sha(numbers): return hashlib.sha256(json.dumps([[n[k] for k in SPEC] for n in numbers], ensure_ascii=False).encode()).hexdigest()[:16]
def _rules(wo): return _l(((wo or {}).get('artifacts') or {}).get('text_rules'))
def _rule_is(r): return {k: r.get(k) for k in ('regex', 'band', 'pages')}
def _shares(it, numbers): return any(same(a, b) for a in it['numbers'] for b in numbers)

def addable(said, ai, labels=None):
    """said: the trial run's log['page_numbers']; ai: the order it ran, whose rules' numbers are those of the page's cards. `first`: the numbers shown with
    a picture: the weakest proof, the fewest hidden page numbers nearby, the height that differs most. `was`: the entries that an edited PDF brought along."""
    rules, by, came = ((ai or {}).get('artifacts') or {}).get('text_rules') or [], {}, [it for it in (ai or {}).get(KEY) or [] if not faulty(it)]; out = []
    for x in _l((said or {}).get('added')) + _l((said or {}).get('offered')):
        if x.get('edge') in ('top', 'bottom') and all(x.get(k) is not None for k in SPEC): by.setdefault(x.get('rule'), []).append(x)
    for n, xs in by.items():
        if type(n) is not int or not 0 < n <= len(rules) or not isinstance(rules[n - 1], dict): continue
        xs.sort(key=lambda x: (x['page'], x['edge'] == 'bottom')); usual = {e: statistics.median([x['at'] for x in xs if x['edge'] == e] or [0]) for e in ('top', 'bottom')}
        weak = sorted(range(len(xs)), key=lambda i: (WAYS.index(xs[i]['way']) if xs[i].get('way') in WAYS else 0, xs[i].get('near') or 0, -abs(xs[i]['at'] - usual[xs[i]['edge']])))
        was = [it for it in came if _shares(it, xs)]; came = [it for it in came if it not in was]; list_ = sha(xs); told = ((said.get('rules') or {}).get(str(n))) or {}
        out.append({'id': f'add:{KIND}:{n}', 'kind': KIND, 'key': KIND, 'target': str(n), 'label': count(len(xs)), 'page': xs[0]['page'], 'page_label': (labels or {}).get(xs[0]['page']),
                    'before': 'leave', 'default': None, 'edit': KIND, 'options': list(CHOICES), 'context': {}, 'images': [], 'sha': list_,
                    'offer': {'rule': n, 'rule_is': _rule_is(rules[n - 1]), 'numbers': [{k: x[k] for k in (*SPEC, 'x', 'way', 'across') if x.get(k) is not None} for x in xs], 'first': sorted(weak[:3]),
                              'already': told.get('already') or 0, 'labels': bool(told.get('labels')), 'tagger': bool(said.get('tagger'))},
                    **({'was': was, 'earlier': {'choice': was[0]['choice'], 'same': len(was) == 1 and sha(was[0]['numbers']) == list_}} if was else {})})
    if came: out.append({'id': f'add:{KIND}:0', 'kind': KIND, 'key': KIND, 'target': '0', 'label': 'earlier page numbers', 'before': 'leave', 'default': None, 'context': {}, 'images': [], 'sha': '', 'was': came})      # none is offered now: apply.py lists them
    return out

def add(wo, t, v, reviewer='', tag=None):
    v = v if isinstance(v, dict) else {}
    if v.get('choice') not in CHOICES or not t.get('offer'): return UNKNOWN
    if v.get('sha') != t['sha']: return AGAIN
    ns = [spec(n) for n in t['offer']['numbers']]
    wo[KEY] = [it for it in wo.get(KEY) or [] if faulty(it) or not _shares(it, ns)]      # one that came with an edited PDF: this choice takes its place
    wo[KEY].append({'id': f'n{t["target"]}', 'rule': t['offer']['rule'], 'choice': v['choice'], 'numbers': ns, 'by': str(v.get('by') or reviewer or '').strip(),
                    'on': v['on'] if keeplines.day(v.get('on')) else datetime.date.today().isoformat(), **(tag or {})})
    return None

def check_orders(wo, adds, drop):
    """A rule that isn't in the order as the AI wrote it (rejected, or with other pages or text) takes its additional numbers with it."""
    if KEY not in wo: return
    good, rules = [], [_rule_is(r) for r in _rules(wo)]
    for it in wo[KEY] if isinstance(wo[KEY], list) else []:
        bare = {k: v for k, v in it.items() if k != '_card'} if isinstance(it, dict) else it
        t = next((t for t in _l(adds) if bare in (t.get('was') or []) or t.get('offer') and not faulty(it) and it.get('id') == f'n{t["target"]}' and [spec(n) for n in it['numbers']] == [spec(n) for n in t['offer']['numbers']]), None)
        why = faulty(it) or ('' if t else UNKNOWN)
        if why: drop(KEY, it, why)
        elif not t.get('offer') or t['offer']['rule_is'] in rules: good.append(it)
    if good: wo[KEY] = good
    else: del wo[KEY]

def check_carried(wo, last, drop):
    good = []
    for it in wo.get(KEY) if isinstance(wo.get(KEY), list) else []:
        why = faulty(it) or ('' if all(1 <= n['page'] <= last for n in it['numbers']) else 'a page of it is not in this PDF')
        if why: drop(KEY, it, why)
        else: good.append(it)
    if good: wo[KEY] = good
    else: wo.pop(KEY, None)

def short(it): return {'choice': it.get('choice'), 'pages': sorted({n.get('page') for n in _l(it.get('numbers'))})} if isinstance(it, dict) else it

def count(n, more=True): return f'{n} {"additional " if more else ""}page number{"" if n == 1 else "s"}'

def report(said, pg, ranges):
    """pg(page), ranges(pages): how the report names a page and a list of pages. Every number is named by its page, none cut off."""
    out, by = [], {}
    on = lambda xs: ranges(sorted({x['page'] for x in xs}))
    each = lambda xs: '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in xs)
    for x in _l(said.get('added')): by.setdefault((x.get('by'), x.get('on')), []).append(x)
    for (who, day), xs in by.items():
        out.append(f'{count(len(xs))} hidden, ' + (f'approved by {who} on {day}' if who else 'not yet approved by a person') + f': {on(xs)}.'
                   + ' The AI\'s rule missed them. They were found by a comparison with the page numbers that were already hidden and with the page labels stored in the PDF.')
    left = {}
    for x in _l(said.get('offered')): left.setdefault(x.get('by'), []).append(x)
    for who, xs in left.items():
        out.append(f'{count(len(xs), False)} still read aloud: ' + (f'{who} chose to leave {"it" if len(xs) == 1 else "them"} readable' if who else 'offered, not hidden') + f', on {on(xs)}.')
    whys = {}
    for x in _l(said.get('left')): whys.setdefault(x.get('why') or 'no reason was recorded', []).append(x)
    for why, xs in whys.items(): out.append(f'{count(len(xs), False)} not hidden: {why} ({each(xs)}).')
    return out
