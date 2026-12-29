"""keeplines.py (#227, 287): what a person chose for a line that a hiding rule names: screen readers read it, or skip it.

apply.py lists the hidden lines that look like neither a running head nor a page number (log['hidden_odd'], lib/oddlines.py), and the labels of
chapters and parts that it doesn't hide (`kept`). It also lists every line that a rule hides (log['hidden_lines'], 296), each with the rule's
number (`card`): these need no choice, and any of them can be kept. A choice is an entry of the work order's `keep_lines`:
{id, page, text, edge, at, choice, by, on}: the whole line, the edge of the page it is nearest to, how far it stands from it (pt), 'keep' or 'hide'.

    faulty(it), rank(it, words, edge, at), number_only(text)     apply.py: the entry can't be used; how well a line fits it; what is read as text
    kept_units(log, units, …)    verify.py: the runs of the kept lines among the endnotes it reads again
    offers(odds, wo, every)  the lines as the review page shows them, each with the choice of the session it starts from (wo: that session's order)
    addable(offers, …, ai)   offers() in the shape of core.addable(), under KIND. ai: the AI's order; a choice that came with an edited PDF stands there
    add(wo, t, v, reviewer)  one choice into the work order, v: {choice, by, on} as it was pressed. Returns why it is refused, or None
    renumber(odds, wo, ai)   the lines of a finished result, with the numbers of the AI's rules (the page's cards) for those of its own order
    check_orders(wo, adds)   the check's part: drops every entry that isn't exactly a current offer with a choice and a name
    check_carried(wo, last)  decide.py --no-model: the entries that lib/carryover.py brought to an edited PDF of `last` pages

The AI never writes one (lib/workorder_check.py). The name and the day are those of the press, stored with it: who finishes the review, or adds a note later, never changes them.
"""

import collections, datetime, hashlib, re
from typing import Any
from lib import runheads
from lib.oddlines import LEVEL

KEY, KIND = 'keep_lines', 'keep_line'
CHOICES = ('keep', 'hide')
SPEC = ('id', 'page', 'text', 'edge', 'at')  # what names a line: the same in the order, the log and the offer
FIELDS = (*SPEC, 'choice', 'by', 'on')
NOBODY = 'no name is given for who chose this line'
UNKNOWN = 'not a line that this review offered'
UNTAGGED = 'the line is not fully tagged, so screen readers read it only when a tag is added by hand'


def _l(x):
    return [r for r in x if isinstance(r, dict)] if isinstance(x, list) else []


def _bare(t):
    return re.sub(r'\s+', '', t)


def day(x):
    try:
        return datetime.date.fromisoformat(x) <= datetime.date.today() + datetime.timedelta(
            1
        )  # the reader's day may be ahead of this computer's
    except (TypeError, ValueError):
        return False


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def faulty(it):
    if not isinstance(it, dict):
        return 'an entry that is not a line of a page'
    if type(it.get('page')) is not int:
        return 'an entry without the page of its line'
    if not isinstance(it.get('text'), str) or not it['text'].strip():
        return 'an entry without the words of its line'
    return '' if it.get('choice', 'keep') in CHOICES else 'an entry whose choice is neither "keep" nor "hide"'


def rank(it, words, edge, at):
    """How far a line of the page stands from the entry's place, or None when it is another line. An entry without a height takes the line nearest to the edge."""
    if _bare(words) != _bare(it['text']) or it.get('edge') in ('top', 'bottom') and edge != it['edge']:
        return None
    if not _number(it.get('at')):
        return at
    d = abs(at - it['at'])
    return d if d <= LEVEL else None


def printed_lines(chars: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """A page's printed lines from edge to edge, as apply.py reads them for the hiding rules: characters whose heights overlap. Text that
    screen readers skip is left out."""
    lines, bottoms, tops = [], [], []
    shown = [char for char in chars if char['text'].strip() and char.get('tag') != 'Artifact']
    for char in sorted(shown, key=lambda c: (c['top'], c['x0'])):
        if lines and min(bottoms[-1], char['bottom']) - max(tops[-1], char['top']) > 0.05:
            lines[-1].append(char)
            tops[-1], bottoms[-1] = min(tops[-1], char['top']), max(bottoms[-1], char['bottom'])
        else:
            lines.append([char])
            tops.append(char['top'])
            bottoms.append(char['bottom'])
    return lines


def _place(line: list[dict[str, Any]], visible: tuple[float, float]) -> tuple[str, float]:
    """The edge of the visible page the line is nearest to, and how far it stands from it (apply.py line_place)."""
    top = min(char['top'] for char in line)
    from_top, from_bottom = top - visible[0], visible[1] - top
    return ('top', from_top) if from_top < from_bottom else ('bottom', from_bottom)


def _run(char: dict[str, Any]) -> tuple[int | None, int | None]:
    return char.get('mcs'), char.get('mcid')


def _kept_line(
    entry: dict[str, Any], lines: list[list[dict[str, Any]]], visible: tuple[float, float]
) -> list[dict[str, Any]] | None:
    """The one line of the page that this entry names: all its words, at its height."""
    best = None
    for line in lines:
        words = ''.join(char['text'] for char in sorted(line, key=lambda c: c['x0']))
        far = rank(entry, words, *_place(line, visible))
        if far is not None and (best is None or far < best[0]):
            best = (far, line)
    return best[1] if best else None


def kept_units(
    log_rows: list[dict[str, Any]],
    units: list[list[dict[str, Any]]],
    in_note: set[int],
    pages: dict[int, list[dict[str, Any]]],
    visible: dict[int, tuple[float, float]],
) -> set[int]:
    """verify.py: which units (each the characters of one run) are lines that screen readers still read because a person chose it (log_rows: the log's
    `lines_kept`), so no part of the note they stand in. A line counts only whole: its words and its height are the entry's, its runs hold nothing else, each of them is one of
    the units, once, and none is in a Note (in_note). "1" is never the kept line "Chapter 10". pages: {page: its characters}; visible: {page: top and bottom of its visible area}."""
    kept, lines_on = set(), {}
    for entry in log_rows:
        page = entry.get('page')
        if (
            not entry.get('found')
            or entry.get('choice', 'keep') != 'keep'
            or faulty(entry)
            or page not in pages
            or page not in visible
        ):
            continue
        if page not in lines_on:
            lines_on[page] = printed_lines(pages[page])
        line = _kept_line(entry, lines_on[page], visible[page])
        if line is None:
            continue
        on_line = {id(char) for char in line}
        runs = {_run(char) for char in line}
        elsewhere = {_run(char) for other in lines_on[page] for char in other if id(char) not in on_line}
        if any(mcid is None for _stream, mcid in runs) or runs & elsewhere:
            continue
        held = [
            (number, {_run(char) for char in unit if char.get('pg') == page and char['text'].strip()} & runs)
            for number, unit in enumerate(units)
        ]
        own = {number for number, of_line in held if of_line}
        times = collections.Counter(run for _number, of_line in held for run in of_line)
        if not own & in_note and all(times[run] == 1 for run in runs):
            kept |= own
    return kept


def number_only(text):
    return bool(runheads.value(text.strip())) or not any(c.isalpha() for c in text)


def name_of(x):
    return f'p{x["page"]}-{x["edge"]}-{round(x["at"])}-{hashlib.sha256(_bare(x["text"]).encode()).hexdigest()[:8]}'


def offers(odds, wo=None, every=None):
    """odds: the hidden_odd lists that say what is named now, the best one first. every: hidden_lines, all that the rules hide. A line no tag holds
    can't be kept by a choice: it stands in the second list only, and add() refuses it."""
    out = {}
    for x in (x for xs in (*odds, every) for x in _l(xs)):
        if (
            x.get('untagged')
            and not x.get('card')
            or faulty(x)
            or x.get('edge') not in ('top', 'bottom')
            or not _number(x.get('at'))
        ):
            continue
        o = {
            **{
                k: x[k]
                for k in (*SPEC, 'part', 'why', 'rule', 'added', 'as', 'kept', 'card', 'untagged')
                if x.get(k) is not None
            },
            'id': name_of(x),
        }
        if out.setdefault(o['id'], o) is not o and o.get('card'):
            out[o['id']]['card'] = o['card']  # named, and on its rule's list too
    rows, free = list(out.values()), {i for i, o in out.items() if not o.get('untagged')}
    for it in _l((wo or {}).get(KEY)):
        if faulty(it):
            continue
        hit = min(
            (
                (r, o['id'])
                for o in rows
                if o['id'] in free
                and o['page'] == it['page']
                and (r := rank(it, o['text'], o['edge'], o['at'])) is not None
            ),
            default=None,
        )
        e = {k: it.get(k) for k in ('choice', 'by', 'on')}
        if hit:
            free.discard(hit[1])
            out[hit[1]].update(
                {k: it[k] for k in SPEC if it.get(k) is not None}, earlier=e
            )  # its id stays: the choices of a session name it
        else:
            rows.append(
                {**{k: it[k] for k in SPEC if it.get(k) is not None}, 'earlier': e}
            )  # not named now: still shown, so that it can be taken back
    return sorted(rows, key=lambda x: (x['page'], x.get('edge') == 'bottom', x.get('at') or 0))


def renumber(odds, wo, ai):
    rules = lambda o: [
        (r.get('label'), r.get('regex'), r.get('band')) if isinstance(r, dict) else None
        for r in ((o or {}).get('artifacts') or {}).get('text_rules') or []
    ]
    mine, his = rules(wo), rules(ai)
    out = []
    for x in _l(odds):
        n = x.get('rule')
        r = mine[n - 1] if type(n) is int and 0 < n <= len(mine) else None
        out.append(
            {**{k: v for k, v in x.items() if k != 'rule'}, **({'rule': his.index(r) + 1} if r and r in his else {})}
        )
    return out


def addable(offered, labels=None, ai=None):
    stands = {it.get('id') for it in _l((ai or {}).get(KEY))}
    lab = lambda p: (labels or {}).get(str(p)) or (labels or {}).get(p)
    return [
        {
            'id': f'add:{KIND}:{o["id"]}',
            'kind': KIND,
            'key': KIND,
            'target': o['id'],
            'label': f'Line on PDF {o["page"]}',
            'page': o['page'],
            'page_label': lab(o['page']),
            'before': 'keep' if o.get('kept') else 'hide',
            'default': None,
            'edit': KIND,
            'options': list(CHOICES),
            'context': {},
            'images': [],
            'offer': {k: v for k, v in o.items() if k != 'earlier'},
            **(
                {'earlier': o['earlier'], **({'stands': True} if o['id'] in stands else {})} if o.get('earlier') else {}
            ),
        }
        for o in offered
        if o.get('id')
    ]


def add(wo, t, v, reviewer='', tag=None):
    v = v if isinstance(v, dict) else {'choice': v}
    choice = v.get('choice')
    if choice not in CHOICES:
        return 'not a choice for a line'
    if t['offer'].get('untagged'):
        return UNTAGGED
    e = t.get('earlier') or {}
    said = v if v.get('by') else e if e.get('choice') == choice and e.get('by') else {}
    who = {
        'by': str(said.get('by') or reviewer or '').strip(),
        'on': said.get('on') if day(said.get('on')) else datetime.date.today().isoformat(),
    }
    wo[KEY] = [
        it for it in wo.get(KEY) or [] if it.get('id') != t['target']
    ]  # one that came with an edited PDF: this choice takes its place
    wo[KEY].append({**{k: t['offer'][k] for k in SPEC if k in t['offer']}, 'choice': choice, **who, **(tag or {})})
    return None


def check_orders(wo, adds, drop):
    if KEY not in wo:
        return
    offered = {t['target']: t['offer'] for t in _l(adds) if not t['offer'].get('untagged')}
    good, seen = [], set()
    for it in wo[KEY] if isinstance(wo[KEY], list) else []:
        o = offered.get(it.get('id')) if isinstance(it, dict) else None
        why = (
            UNKNOWN
            if o is None or any(it.get(k) != o.get(k) for k in SPEC)
            else 'the same one twice'
            if it['id'] in seen
            else faulty(it) or ('' if it.get('by') else NOBODY)
        )
        if why:
            drop(KEY, it, why)
            continue
        seen.add(it['id'])
        good.append(it)
    if good:
        wo[KEY] = good
    else:
        del wo[KEY]


def check_carried(wo, last, drop):
    good = []
    for it in wo.get(KEY) if isinstance(wo.get(KEY), list) else []:
        why = (
            faulty(it)
            or ('' if 1 <= it['page'] <= last else 'its page is not in this PDF')
            or ('' if it.get('by') and it.get('id') else NOBODY)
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
    return {k: it.get(k) for k in ('page', 'choice')} if isinstance(it, dict) else it
