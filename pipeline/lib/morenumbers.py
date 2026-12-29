"""morenumbers.py (#227, 288): the page numbers that a screen reader still reads and that no rule of the AI hides (lib/pagenums.py, proof()).

Part 1: the AI wrote a rule for page numbers, and the book itself confirms more of them. apply.py hides those with the rule. Part 2: a `group` of numbers
without such a rule, `sure` (the book confirms them) or `unsure` (nothing does): only a person hides them. log['page_numbers'] says what became of each.

When a person reviews the work order, only the numbers they saw are hidden: a choice is an entry of the work order's `page_numbers`, {id, rule, choice,
numbers, left, by, on}: the rule's number in the AI's order (0 for a group), 'hide' or 'leave', and the numbers that were shown, each {page, text, edge,
at}: which edge of its page it stands at, and how far from it (pt). `left`: those of a group that is hidden which the person took out, one by one.

    shown(it)                every number that a choice was made on, those taken out included
    asked(wo)                the numbers to hide and those to leave, each with its entry, or None: nobody decided about them, so every confirmed one is hidden
    same(spec, row)          the two name the same number on the page
    faulty(it)               why an entry can't be used, or ''
    carry(entries, shift)    an edited PDF: the entries with the pages their numbers have there, and what could not come along (lib/carryover.py)
    report(said, …)          log['page_numbers'] as the lines of review.md
    addable(said, ai, …)     the review page: one offer for each rule that has such numbers, and one for each group, from the trial run's
                             log['page_numbers'] (core.addable()'s shape). `r1`: the numbers of rule 1, offered as a group once that rule is rejected; `r1u`: those
                             among them that nothing in the book confirms. A number that several rules hide has them in `rules` and stands in the group of the
                             last one, and the offer's `rule_specs` says what these rules are: it is read aloud only when every one of them is rejected
    add(wo, t, v, reviewer)  one choice into the work order, v: {choice, sha, except, by, on} as it was pressed (except: the places in the list of those
                             taken out). Returns why it is refused, or None
    check_orders(wo, adds)   the check's part: an entry that isn't an offer as it was shown is dropped, and one whose rule is gone goes with the rule. A
                             number leaves the group of a rejected rule while any other of its `rules` is in the order as `rule_specs` has it
    check_carried(wo, last)  decide.py --no-model: the entries that came along, on an edited PDF of `last` pages
    add_proven(wo, adds, ids)   the numbers that the PDF itself proves (lib/provennumbers.py; the offer `proven`, `ids`: applied automatically now): an entry
                             with `auto` and without a name, since no person chose it
    without_auto(wo)         the work order without such entries
The AI never writes one (lib/workorder_check.py)."""

import datetime, hashlib, json, re, statistics
from typing import Any
from lib import keeplines

KEY = KIND = 'page_numbers'
CHOICES = ('hide', 'leave')
SPEC = ('page', 'text', 'edge', 'at')
SAME = 1.5  # pt: the same height on the page
LABEL = 'page number confirmed by the book'
UNPROVEN = 'page number approved by a person'
PLACE = 'Page Numbers Still Read Aloud'  # part 2's section on the review page
NOBODY = 'no name is given for who chose these page numbers'
AGAIN = 'these page numbers have changed since they were approved'
UNKNOWN = 'not the page numbers that this review offered'
GROUPS = ('sure', 'unsure')  # part 2: confirmed by the book, or by nothing in it
PROVEN = 'proven'  # the offer of the numbers of `sure` that the PDF itself proves (lib/provennumbers.py)
WAYS = (
    'unsure',
    'front',
    'place',
    'label',
    'hidden',
)  # how a number is confirmed (pagenums.proof), the weakest proof first
PROVEN_ID = f'add:{KIND}:{PROVEN}'
CHANGED = 'the page no longer matches what was approved'
AUTO_CHANGED = 'the number is no longer where the automatic check found it'  # nobody approved it
KEPT = 'a person chose to let screen readers read this line'


def _l(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _bare(t):
    return re.sub(r'\s+', '', str(t))


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def spec(x):
    return {k: x[k] for k in SPEC}


def back(x):
    return f'r{x.get("rule")}' + (
        'u' if x.get('group') == 'unsure' else ''
    )  # the group a rule's number belongs to once that rule is rejected


def of_rejected(it):
    return bool(re.fullmatch(r'nr\d+u?', str(it.get('id'))))  # an entry (add) for such a group


def draft(x):
    """The pages taken out of a group before a choice is made ({target: {sha, except}}), as review_decisions.json keeps them with the draft."""
    return (
        {
            str(k)[:20]: {'sha': v['sha'][:16], 'except': [i for i in v['except'] if type(i) is int]}
            for k, v in x.items()
            if isinstance(v, dict) and isinstance(v.get('sha'), str) and isinstance(v.get('except'), list)
        }
        if isinstance(x, dict)
        else {}
    )


def automatic(it: Any) -> bool:
    """Whether the entry was applied automatically: no person chose it, and it only ever hides."""
    return isinstance(it, dict) and it.get('auto') is True and it.get('choice') == 'hide'


def chosen(it: dict[str, Any]) -> dict[str, Any]:
    """Who hid or left a number, for its row in the log: a person and the day, or that it was applied automatically."""
    return {'auto': True} if automatic(it) else {'by': it['by'], 'on': it.get('on')}


def without_auto(wo: dict[str, Any]) -> dict[str, Any]:
    entries = wo.get(KEY)
    if not isinstance(entries, list) or not any(automatic(it) for it in entries):
        return wo
    left = [it for it in entries if not automatic(it)]
    return {**{key: value for key, value in wo.items() if key != KEY}, **({KEY: left} if left else {})}


def faulty(it):
    if not isinstance(it, dict):
        return 'an entry that is not a list of page numbers'
    if it.get('choice') not in CHOICES:
        return 'an entry whose choice is neither "hide" nor "leave"'
    if not str(it.get('by') or '').strip() and not automatic(it):
        return NOBODY
    ns, left = it.get('numbers'), it.get('left', [])
    return (
        ''
        if isinstance(ns, list)
        and ns
        and isinstance(left, list)
        and all(
            isinstance(n, dict)
            and type(n.get('page')) is int
            and n.get('edge') in ('top', 'bottom')
            and _number(n.get('at'))
            and str(n.get('text') or '').strip()
            for n in ns + left
        )
        else 'an entry without the page, the edge, the height or the text of a number'
    )


def same(a, b):
    return (
        a['page'] == b['page']
        and a['edge'] == b['edge']
        and _bare(a['text']) == _bare(b['text'])
        and abs(a['at'] - b['at']) <= SAME
    )


def shown(it):
    return it['numbers'] + it.get('left', [])


def asked(wo):
    if not wo.get('reviewed_by') and KEY not in wo:
        return None
    out = {c: [] for c in CHOICES}
    for it in wo.get(KEY) if isinstance(wo.get(KEY), list) else []:
        if not faulty(it):
            out[it['choice']] += [(n, it) for n in it['numbers']]
            out['leave'] += [(n, it) for n in it.get('left', [])]
    return out


def carry(entries, shift):
    """shift(page): (the page in the edited PDF, how, why not). Returns (entries, [(why, the pages before, the choice)])."""
    out, lost = [], {}
    for it in entries if isinstance(entries, list) else []:
        if automatic(it):  # proven for the earlier PDF only, so a person is asked again
            continue
        bad = faulty(it)
        if bad:
            lost.setdefault((bad, ''), [])
            continue
        kept = {'numbers': [], 'left': []}
        for name, xs in kept.items():
            for n in it.get(name, []):
                p, _how, why = shift(n['page'])
                if p is None:
                    lost.setdefault((why, it['choice'] if name == 'numbers' else 'leave'), []).append(n['page'])
                else:
                    xs.append({**n, 'page': p})
        if kept['numbers']:
            out.append({k: v for k, v in {**it, **kept}.items() if k != 'left' or v})
    return out, [(why, pages, choice) for (why, choice), pages in lost.items()]


def sha(numbers):
    return hashlib.sha256(json.dumps([[n[k] for k in SPEC] for n in numbers], ensure_ascii=False).encode()).hexdigest()[
        :16
    ]


def _rules(wo):
    return _l(((wo or {}).get('artifacts') or {}).get('text_rules'))


def _rule_is(r):
    return {k: r.get(k) for k in ('regex', 'band', 'pages')}


def _shares(it, numbers):
    return any(same(a, b) for a in shown(it) for b in numbers)


def owners(row: dict[str, Any]) -> list[int]:
    """The hiding rules that name the number, when there are several (apply.py writes them as `rules`), else none."""
    rules = row.get('rules')
    numbers = {n for n in rules if type(n) is int and n > 0} if isinstance(rules, list) else set()
    return sorted(numbers) if len(numbers) > 1 else []


def with_rule(row: dict[str, Any]) -> dict[str, Any]:
    """A row that names only its several rules belongs to the last of them, which is the one that hides the number."""
    several = owners(row)
    return {**row, 'rule': several[-1]} if several and not row.get('rule') else row


def offered_number(row: dict[str, Any]) -> dict[str, Any]:
    """A number as the review page gets it: its place, its proof, and the rules that hide it when there are several."""
    several = owners(row)
    number = {key: row[key] for key in (*SPEC, 'x', 'way', 'across') if row.get(key) is not None}
    return {**number, 'rules': several} if several else number


def specs_of(rows: list[dict[str, Any]], said: dict[str, Any], rules: list[Any] = ()) -> dict[str, Any]:
    """What the rules are that these rows name together, by number: `rule_specs` of the log, or else the rule in the order the log is of."""
    logged = said.get('rule_specs')
    logged = logged if isinstance(logged, dict) else {}
    out = {}
    for number in sorted({rule for row in rows for rule in owners(row)}):
        if str(number) in logged:
            out[str(number)] = logged[str(number)]
        elif number <= len(rules) and isinstance(rules[number - 1], dict):
            out[str(number)] = _rule_is(rules[number - 1])
    return out


def still_hidden(offer: dict[str, Any], rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The numbers of a rejected rule's group that another rule still hides, so no choice about them means anything. rules: _rule_is() of each
    rule in the order now."""
    if 'rejected' not in offer:
        return []
    active = {number for number, rule in (offer.get('rule_specs') or {}).items() if rule in rules}
    return [number for number in offer['numbers'] if active & {str(rule) for rule in number.get('rules') or ()}]


def without(entry: dict[str, Any], hidden: list[dict[str, Any]]) -> dict[str, Any]:
    """The entry without the numbers that are still hidden."""
    if not hidden:
        return entry
    out = {
        **entry,
        **{
            key: [number for number in entry[key] if not _shares({'numbers': [number]}, hidden)]
            for key in ('numbers', 'left')
            if key in entry
        },
    }
    return {key: value for key, value in out.items() if key != 'left' or value}


def _offer_of(entry: Any, adds: Any, rules: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """(the offer this entry answers, or None, its numbers that a rule still hides). An entry that lost those numbers already is still its answer."""
    if faulty(entry):
        return None, []
    bare = {key: value for key, value in entry.items() if key != '_card'}
    for target in _l(adds):
        offer = target.get('offer')
        hidden = still_hidden(offer, rules) if offer else []
        if any(bare in (was, without(was, hidden)) for was in target.get('was') or []):
            return target, hidden
        if (
            offer
            and entry.get('id') == f'n{target["target"]}'
            and all(number in _in_order(offer['numbers']) for number in _in_order(shown(entry)))
        ):
            return target, hidden
    return None, []


def _answers(entry: dict[str, Any], target: dict[str, Any], hidden: list[dict[str, Any]]) -> bool:
    """Whether a person's choice in this review is about exactly the numbers that no rule hides now. An entry that came with an edited PDF names its own."""
    if entry.get('id') != f'n{target["target"]}' or any(_shares(entry, shown(was)) for was in target.get('was') or []):
        return True
    return _in_order(shown(entry)) == _in_order(
        [number for number in target['offer']['numbers'] if number not in hidden]
    )


def _in_order(numbers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted((spec(number) for number in numbers), key=lambda n: (n['page'], n['edge'], n['at']))


def addable(said, ai, labels=None):
    """said: the trial run's log['page_numbers']; ai: the order it ran, whose rules' numbers are those of the page's cards. `first`: the numbers shown with
    a picture: the weakest proof, the fewest hidden page numbers nearby, the height that differs most. `was`: the entries that an edited PDF brought along."""
    rules, by, came = (
        ((ai or {}).get('artifacts') or {}).get('text_rules') or [],
        {},
        [it for it in (ai or {}).get(KEY) or [] if not faulty(it)],
    )
    out = []
    whole = lambda x: x.get('edge') in ('top', 'bottom') and all(x.get(k) is not None for k in SPEC)
    for how in ('added', 'by_rule', 'offered'):
        for x in _l((said or {}).get(how)):
            if not whole(x):
                continue
            x = with_rule(x)
            if x.get('group') in GROUPS and (how != 'by_rule' or not x.get('rule')):
                by.setdefault(PROVEN if x.get('proven') else x['group'], []).append(x)
                continue
            if how != 'by_rule':
                by.setdefault(x.get('rule'), []).append(x)
            if how != 'offered':
                by.setdefault(back(x), []).append(x)
    for to in sorted(by, key=str):
        of = re.fullmatch(r'r(\d+)(u?)', str(to))
        xs = by[to]
        no_rule = to in (*GROUPS, PROVEN)
        if no_rule:
            group, n = 'sure' if to == PROVEN else to, 0
        else:
            group, n = (('unsure' if of[2] else 'sure') if of else None), (int(of[1]) if of else to)
        proof = {'proof': said['proof']} if to == PROVEN and said.get('proof') else {}
        if not no_rule and (type(n) is not int or not 0 < n <= len(rules) or not isinstance(rules[n - 1], dict)):
            continue
        xs.sort(key=lambda x: (x['page'], x['edge'] == 'bottom'))
        usual = {e: statistics.median([x['at'] for x in xs if x['edge'] == e] or [0]) for e in ('top', 'bottom')}
        weak = sorted(
            range(len(xs)),
            key=lambda i: (
                WAYS.index(xs[i]['way']) if xs[i].get('way') in WAYS else 0,
                xs[i].get('near') or 0,
                -abs(xs[i]['at'] - usual[xs[i]['edge']]),
            ),
        )
        was = [it for it in came if _shares(it, xs) and (not group) == bool(it.get('rule'))]
        came = [it for it in came if it not in was]
        list_ = sha(xs)
        confirmed = said.get('rules') or {}
        told = confirmed.get(group if no_rule else str(to)) or confirmed.get(str(n)) or {}
        out.append(
            {
                'id': f'add:{KIND}:{to}',
                'kind': KIND,
                'key': KIND,
                'target': str(to),
                'label': count(len(xs), not group),
                'page': xs[0]['page'],
                'page_label': (labels or {}).get(xs[0]['page']),
                'before': 'leave',
                'default': None,
                'edit': KIND,
                'options': list(CHOICES),
                'context': {},
                'images': [],
                'sha': list_,
                **proof,
                'offer': {
                    'rule': 0 if group else n,
                    **({'group': group} if group else {}),
                    **({'rule_is': _rule_is(rules[n - 1])} if n else {}),
                    **({'rejected': n} if group and n else {}),
                    'numbers': [offered_number(x) for x in xs],
                    **({'rule_specs': specs} if (specs := specs_of(xs, said, rules)) else {}),
                    'first': sorted(weak[:3]),
                    'already': told.get('already') or 0,
                    'labels': bool(told.get('labels')),
                    'tagger': bool(said.get('tagger')),
                },
                **(
                    {
                        'was': was,
                        'earlier': {
                            'choice': was[0]['choice'],
                            **(
                                {
                                    'except': [
                                        i
                                        for i, x in enumerate(xs)
                                        if any(same(x, l) for it in was for l in it.get('left', []))
                                    ]
                                }
                                if group
                                else {}
                            ),
                            'same': len(was) == 1
                            and sha(sorted(shown(was[0]), key=lambda x: (x['page'], x['edge'] == 'bottom'))) == list_,
                        },
                    }
                    if was
                    else {}
                ),
            }
        )
    if came:
        out.append(
            {
                'id': f'add:{KIND}:0',
                'kind': KIND,
                'key': KIND,
                'target': '0',
                'label': 'earlier page numbers',
                'before': 'leave',
                'default': None,
                'context': {},
                'images': [],
                'sha': '',
                'was': came,
            }
        )  # none is offered now: apply.py lists them
    return out


def numbers_seen(offer: dict[str, Any], choice: dict[str, Any]) -> set[int] | None:
    """The places in the offer's list of the numbers that a choice was made for. In the group of a rejected rule whose numbers other rules name too,
    these are the ones that the page showed then (its `seen`): a number that comes in later, when another rule is rejected, needs a choice of its own.
    None when such a choice doesn't say them."""
    every = range(len(offer['numbers']))
    if 'rejected' not in offer or not any(number.get('rules') for number in offer['numbers']):
        return set(every)
    seen = choice.get('seen')
    if not isinstance(seen, list) or not seen or any(type(i) is not int or i not in every for i in seen):
        return None
    return set(seen)


def add(wo, t, v, reviewer='', tag=None):
    v = v if isinstance(v, dict) else {}
    if v.get('choice') not in CHOICES or not t.get('offer'):
        return UNKNOWN
    if v.get('sha') != t['sha']:
        return AGAIN
    ns = [spec(n) for n in t['offer']['numbers']]
    off = (
        v.get('except')
        if v['choice'] == 'hide' and t['offer'].get('group') and isinstance(v.get('except'), list)
        else []
    )
    seen = numbers_seen(t['offer'], v)
    if seen is None:
        return AGAIN
    hid, left = ([n for i, n in enumerate(ns) if i in seen and (i in off) == out] for out in (False, True))
    if not hid:
        return UNKNOWN
    wo[KEY] = [
        it for it in wo.get(KEY) or [] if faulty(it) or not _shares(it, ns)
    ]  # one that came with an edited PDF: this choice takes its place
    wo[KEY].append(
        {
            'id': f'n{t["target"]}',
            'rule': t['offer']['rule'],
            'choice': v['choice'],
            'numbers': hid,
            **({'left': left} if left else {}),
            'by': str(v.get('by') or reviewer or '').strip(),
            'on': v['on'] if keeplines.day(v.get('on')) else datetime.date.today().isoformat(),
            **(tag or {}),
        }
    )
    return None


def add_proven(wo: dict[str, Any], adds: Any, ids: Any) -> None:
    """adds: addable()'s. ids: the offers that are applied automatically now (lib/autoclear.py, current())."""
    for offer in _l(adds):
        if offer.get('id') not in ids or not offer.get('proof') or not offer.get('offer'):
            continue
        numbers = [spec(number) for number in offer['offer']['numbers']]
        wo.setdefault(KEY, []).append(
            {'id': f'n{offer["target"]}', 'rule': 0, 'choice': 'hide', 'numbers': numbers, 'auto': True}
        )


def check_orders(wo, adds, drop):
    """A rule that isn't in the order as the AI wrote it (rejected, or with other pages or text) takes its additional numbers with it. Only then may its
    numbers be hidden as a group, without those that another rule of the order still hides."""
    if KEY not in wo:
        return
    good, rules = [], [_rule_is(r) for r in _rules(wo)]
    for it in wo[KEY] if isinstance(wo[KEY], list) else []:
        t, hidden = _offer_of(it, adds, rules)
        why = faulty(it) or ('' if t and (t.get('proof') or not automatic(it)) else UNKNOWN)
        if why:
            drop(KEY, it, why)
        elif (
            not t.get('offer')
            or 'rule_is' not in t['offer']
            or (t['offer']['rule_is'] in rules) != ('rejected' in t['offer'])
        ):
            free = without(it, hidden)
            if t.get('offer') and len(hidden) == len(t['offer']['numbers']):
                continue  # a rule hides all of them again: there is nothing to choose
            if t.get('offer') and not _answers(it, t, hidden):
                drop(KEY, it, AGAIN)
            elif free['numbers']:
                good.append(free)
    if good:
        wo[KEY] = good
    else:
        del wo[KEY]


def check_carried(wo, last, drop):
    good = []
    for it in wo.get(KEY) if isinstance(wo.get(KEY), list) else []:
        why = faulty(it) or (
            '' if all(1 <= n['page'] <= last for n in shown(it)) else 'a page of it is not in this PDF'
        )
        if why:
            drop(KEY, it, why)
        else:
            good.append(it)
    if good:
        wo[KEY] = good
    else:
        wo.pop(KEY, None)


def short(it):
    return (
        {
            'choice': it.get('choice'),
            'pages': sorted({n.get('page') for n in _l(it.get('numbers'))}),
            **({'left': sorted({n.get('page') for n in _l(it['left'])})} if it.get('left') else {}),
        }
        if isinstance(it, dict)
        else it
    )


def count(n, more=True):
    return f'{n} {"additional " if more else ""}page number{"" if n == 1 else "s"}'


def report(said, pg, ranges):
    """pg(page), ranges(pages): how the report names a page and a list of pages. Every number is named by its page, none cut off."""
    out, by = [], {}
    on = lambda xs: ranges(sorted({x['page'] for x in xs}))
    each = lambda xs: '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in xs)
    alone = [x for x in _l(said.get('added')) if x.get('auto')]
    if alone:
        out.append(
            f'{count(len(alone), False)} hidden automatically, without an individual review: {on(alone)}. No rule of the AI named '
            f'{"it" if len(alone) == 1 else "them"}. The PDF itself proves that {"this is a page number" if len(alone) == 1 else "these are page numbers"}.'
        )
    for x in _l(said.get('added')):
        if not x.get('auto'):
            by.setdefault((x.get('by'), x.get('on'), x.get('group'), bool(x.get('rejected'))), []).append(x)
    for (who, day, group, rejected), xs in by.items():
        out.append(
            f'{count(len(xs), not group)} hidden, '
            + (f'approved by {who} on {day}' if who else 'not yet approved by a person')
            + f': {on(xs)}.'
            + (" The AI's rule for them was rejected." if rejected else '')
            + (
                ' Nothing else in the book confirms that they are page numbers.'
                if group == 'unsure'
                else ('' if rejected else ' No rule of the AI named them.' if group else " The AI's rule missed them.")
                + ' They were found by a comparison with the page numbers that were already hidden and with the page labels stored in the PDF.'
            )
        )
    left = {}
    for x in _l(said.get('offered')):
        left.setdefault((x.get('by'), x.get('group') if not x.get('by') else None), []).append(x)
    for (who, group), xs in left.items():
        out.append(
            f'{count(len(xs), False)} still read aloud: '
            + (
                f'{who} chose to let screen readers read {"it" if len(xs) == 1 else "them"}'
                if who
                else f'offered under "{PLACE}" in "Review again", not hidden'
                if group
                else 'offered, not hidden'
            )
            + f', on {on(xs)}.'
        )
    whys = {}
    for x in _l(said.get('left')):
        whys.setdefault(x.get('why') or 'no reason was recorded', []).append(x)
    for why, xs in whys.items():
        out.append(f'{count(len(xs), False)} not hidden: {why} ({each(xs)}).')
    return out
