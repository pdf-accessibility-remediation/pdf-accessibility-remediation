"""review/order.py: the original's reading order for the review page, its findings as cards, and what a section move would do.

ro = reading_order(digest, fulltext, wo)          {entries, flagged, late, removed, removed_by, flat, detail, page_jumps, read_across}
_order_findings(ro, add, items, wo)               the findings no decision answers, as cards
chain_previews(order, [(pages, before_page)])     each move worked out on the order the earlier ones leave
figure_review(data, decisions, additions, by)     what the review showed and decided of the late figures and tables
"""

import os, re
from collections.abc import Collection
from typing import Any

from lib import gaptext, readorder, topics, workorder_check
from review.basics import _int, load
from review.choices import still_earlier


LATE_LISTED = 12  # sections named on the "read late" card (the panel lists them all)


def reading_order(digest: dict, fulltext: dict | None = None, wo: dict | None = None) -> dict[str, Any]:
    """The original's reading order for the page's list: {entries, flagged, flat, detail}. From fulltext.json when the audit
    wrote it there (every container, with what move_section needs), else from the digest's lines (runs audited before
    that: sections only, and no move preview). flat: fewer than two containers, so there is no order to show. page_jumps:
    the original's pages whose text jumps back up a column (the 1.3.2 page check; None for older runs). read_across: its
    pages in columns that are read across them (the same; None for older runs). late: small entries
    read well after their page (readorder.read_late). The work order takes care of some flagged and late entries:
      - every run matched by one of its text rules (one rule, or several together, as a running head's page number and
        its title): hidden_by_rules ([{id, label}]: those rules, by card id), run_rules (each run's rule ids, so the page
        can tell which rejections bring the entry back) and hidden_by (the first rule's label);
      - else made only of its captions style (and figures): captions tie it to its figure, so it is read with the figure
        (tied_by: {id: the captions card, label}). Needs the entry's kid_styles, from audits since they were recorded;
      - else flagged only because of siblings the text rules remove (a stray block read after the book's last section):
        once those are gone it is read in its place (cleared_by: each removed sibling's run_rules).
    removed: the indexes of the entries the text rules remove whole (any entry, flagged or not); removed_by: the same, as
    {entry id: [rule labels]}, for the move preview."""
    es = (fulltext or {}).get('reading_order')
    detail = es is not None
    if es is None:
        es = readorder.parse_lines(digest.get('reading_order'))
    fl = readorder.out_of_order(es)
    late = readorder.read_late(es, [x['i'] for x in fl])
    trs = ((wo or {}).get('artifacts') or {}).get('text_rules') or []
    labels = {
        f'artifacts.text_rules:{i}': topics.staff_label(r.get('label') if isinstance(r, dict) else None) or 'text rule'
        for i, r in enumerate(trs)
    }
    cap = ((wo or {}).get('captions') or {}).get('style') if isinstance((wo or {}).get('captions'), dict) else None
    per = {i: run_rules(e, wo) for i, e in enumerate(es) if wo}
    removed = {i for i, p in per.items() if whole(p)}
    still = {
        x['i'] for x in readorder.out_of_order([dict(e, skip=True) if i in removed else e for i, e in enumerate(es)])
    }
    for x in fl + late:
        e = es[x['i']]
        if x['i'] in removed:
            ids = list(dict.fromkeys(i for p in per[x['i']] for i in p))
            x.update(
                run_rules=per[x['i']],
                hidden_by_rules=[{'id': i, 'label': labels[i]} for i in ids],
                hidden_by=labels[ids[0]],
            )
        elif cap and e.get('kid_styles') and set(e['kid_styles']) <= {cap, 'Figure'}:
            x['tied_by'] = {'id': 'key:captions', 'label': f'captions (style “{cap}”) tied to their figures'}
        elif x in fl and x['i'] not in still:  # the removed siblings that put it out of place: read before it but
            i, f0 = x['i'], e['first']  # printed after it, or read after it but printed before it
            x['cleared_by'] = [
                per[j]
                for j in sorted(removed)
                if es[j].get('parent') == e.get('parent')
                and es[j].get('first') is not None
                and ((j < i and es[j]['first'] > f0) or (j > i and es[j]['first'] < f0))
            ]
    removed_by = {es[i]['id']: list(dict.fromkeys(labels[r] for p in per[i] for r in p)) for i in sorted(removed)}
    return {
        'entries': es,
        'flagged': fl,
        'late': late,
        'removed': sorted(removed),
        'removed_by': removed_by,
        'flat': len(es) < 2,
        'detail': detail,
        'page_jumps': (fulltext or {}).get('page_jumps'),
        'read_across': (fulltext or {}).get('read_across'),
    }


def reading_order_for(audit_dir: str, digest: dict, wo: dict | None) -> dict[str, Any]:
    """reading_order() from an audit folder's fulltext.json (when there is one), with the review's trial run of the
    executor (dryrun.json, when there is one) as dryrun, without the key it was saved with (the page has no use for it)."""
    ro = reading_order(digest, load(os.path.join(audit_dir, 'fulltext.json')), wo)
    dr = load(os.path.join(audit_dir, 'dryrun.json'))
    # page_readings: the OCR Text section has it
    ro['dryrun'] = (
        {k: v for k, v in dr.items() if k not in ('key', 'made', 'page_readings')} if isinstance(dr, dict) else dr
    )
    return ro


def run_rules(e: dict, wo: dict | None) -> list[list[str]]:
    """For each run of this one-page entry, the text rules that would mark it as decoration, as apply.py matches it (the
    whole run, the pattern as written or with its spaces optional): [[card id, …], …]. [] when the audit kept no runs."""
    runs = [t.strip() for t in e.get('runs') or [] if t.strip()]
    if not runs:
        return []
    rules = []
    for i, r in enumerate(((wo or {}).get('artifacts') or {}).get('text_rules') or []):
        ps = r.get('pages') if isinstance(r, dict) else None
        if not (isinstance(ps, list) and len(ps) > 1 and e['first'] in workorder_check.pages_named(ps)):
            continue
        try:
            rules.append(
                (f'artifacts.text_rules:{i}', gaptext.rule_patterns(r.get('regex', '.*')), r.get('regex', '.*'))
            )
        except re.error:
            continue
    hits = [
        [rid for rid, rx, _ in rules if any(x.fullmatch(t) or x.fullmatch(re.sub(r'\s+', ' ', t)) for x in rx)]
        for t in runs
    ]
    # a title in several runs that the rule's exclusion leaves out as a whole (apply.py left_out())
    for rid, _, rx in rules:
        own = [t for t, ids in zip(runs, hits) if rid in ids]
        if len(own) > 1 and gaptext.excluded(rx, [' '.join(own)]):
            hits = [[i for i in ids if i != rid] for ids in hits]
    return hits


def whole(p: list | None) -> bool:
    """True when the text rules match every run of an entry (run_rules' result): apply.py removes it whole."""
    return bool(p) and all(p)


def removed_ids(entries: list[dict] | None, wo: dict | None) -> dict[str, list[str]]:
    """The entries the work order's text rules remove whole, as apply.py's artifacts step does before the section move:
    {entry id: [rule labels]}."""
    trs = ((wo or {}).get('artifacts') or {}).get('text_rules') or []
    labels = {
        f'artifacts.text_rules:{i}': topics.staff_label(r.get('label') if isinstance(r, dict) else None) or 'text rule'
        for i, r in enumerate(trs)
    }
    out = {}
    for e in entries or []:
        p = run_rules(e, wo) if trs else []
        if whole(p):
            out[e['id']] = list(dict.fromkeys(labels[i] for ids in p for i in ids))
    return out


def after_rules(order: list[dict], removed: Collection[str]) -> list[dict]:
    """A copy of the order as the section move finds it in apply.py: each entry the text rules remove (and everything
    under it) holds no pages, and is no longer a first page of its parent's. Marked removed."""
    out, dead = [], set()
    for e in order:
        if e['id'] in removed or e.get('parent') in dead:
            dead.add(e['id'])
    gone = {}
    for e in order:
        if e['id'] in dead and e.get('parent') not in dead and e.get('first') is not None:
            gone.setdefault(e.get('parent'), []).append(e['first'])
    for e in order:
        if e['id'] in dead:
            out.append(dict(e, first=None, last=None, skip=True, removed=True, firsts=[]))
            continue
        fs = list(e.get('firsts') or [])
        for p in gone.get(e['id'], []):
            if p in fs:
                fs.remove(p)
        out.append(dict(e, firsts=fs) if e['id'] in gone else e)
    return out


def _start_of(entry: dict) -> str | None:
    """The first words of a reading-order entry, for its card."""
    return str(entry.get('text') or '').strip()[:60] or None


def _settled(finding: dict) -> Any:
    """Whether the work order takes care of a finding: reading_order() says how."""
    return finding.get('hidden_by_rules') or finding.get('tied_by') or finding.get('cleared_by')


def _order_findings(ro, add, items, wo=None):
    """The reading order's findings as cards (seen only, with a note: nothing is applied), for what no decision answers: a
    section read away from its printed place that the work order does not take care of, each page whose text jumps back up
    a column, and one card for the small sections read late. Findings the work order takes care of are listed on the
    cards that do it instead: each text rule's (hides) and the captions decision's (ties)."""
    es = ro.get('entries') or []
    by = {}
    for kind, xs in (('away', ro.get('flagged') or []), ('late', ro.get('late') or [])):
        for x in xs:
            row = {'page': x['first'], 'text': _start_of(es[x['i']]), 'late': kind == 'late'}
            for r in x.get('hidden_by_rules') or []:
                by.setdefault(r['id'], []).append(row)
            for r in {i for p in x.get('cleared_by') or [] for ids in p for i in ids}:
                by.setdefault(r, []).append(dict(row, cleared=True))
            if x.get('tied_by'):
                by.setdefault(x['tied_by']['id'], []).append(row)
    for it in items:
        if it['id'] in by:
            it['context']['ties' if it['key'] == 'captions' else 'hides'] = by[it['id']]
    for x in ro.get('flagged') or []:
        if _settled(x):
            continue
        e = es[x['i']]
        text = _start_of(e)
        add(
            f'reading_order:away:{e["id"]}',
            'reading_order',
            'Reading order check',
            None,
            {
                'finding': 'away',
                'entry': e['id'],
                'pages': [x['first'], x['last']],
                'prev': x.get('prev'),
                'next': x.get('next'),
                **({'after': x['after']} if 'after' in x else {}),
            },
            f'{e.get("style") or "Section"} on PDF {x["first"]}' + (f': “{text}”' if text else ''),
            page=x['first'],
            pages=[x['first'], x['last']],
            style=e.get('style'),
            text=text,
            prev=x.get('prev'),
            next=x.get('next'),
            show_pages=sorted({x['first'], x.get('prev'), x.get('after')} - {None}),
        )
    for j in ro.get('page_jumps') or []:
        add(
            f'reading_order:jump:{j["page"]}',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'jump', 'page': j['page'], 'jumps_up': j['jumps_up']},
            f'Text on PDF {j["page"]} jumps back up the page',
            page=j['page'],
            jumps_up=j['jumps_up'],
            show_pages=[j['page']],
        )
    # one card for all: the finding and the answer are the same on each
    ps = sorted(x['page'] for x in ro.get('read_across') or [])
    if ps:
        add(
            'reading_order:across',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'across', 'count': len(ps), 'pages': ps},
            f'{len(ps)} page{"" if len(ps) == 1 else "s"} read across the columns',
            page=ps[0],
            pages=[ps[0], ps[-1]],
            show_pages=ps[:3],
        )
    if figures_card(ro):  # the figures fix_figure_order moves: also its decision
        dr = ro['dryrun']
        fm = dr.get('figure_moves')
        if figure_rows(fm):
            # a caption or note is moved after the figures: beside its figure here
            fm = sorted(fm, key=lambda m: m['page'])
        ps = sorted({m['page'] for m in fm or [] if isinstance(m.get('page'), int)})
        add(
            'reading_order:figures',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'figures', 'count': len(fm) if fm is not None else None, 'pages': ps},
            'Figures and Tables Moved' + (' (not worked out)' if fm is None else ''),
            page=ps[0] if ps else None,
            pages=[ps[0], ps[-1]] if ps else None,
            count_moves=len(fm) if fm is not None else None,
            moves=fm or [],
            not_worked_out=dr.get('why'),
            show_pages=[] if figure_rows(fm) else ps[:3],  # each row has its own picture
            ai_off=(wo or {}).get('fix_figure_order') is False,
        )
    alls = ro.get('late') or []
    late = [x for x in alls if not _settled(x)]
    if late:
        add(
            'reading_order:late',
            'reading_order',
            'Reading order check',
            None,
            {'finding': 'late', 'count': len(late), 'pages': [x['first'] for x in late]},
            f'{len(late)} small section{"" if len(late) == 1 else "s"} read late',
            page=late[0]['first'],
            pages=[min(x['first'] for x in late), max(x['first'] for x in late)],
            count_late=len(late),
            removed=sum(1 for x in alls if x.get('hidden_by_rules')),
            tied=sum(1 for x in alls if x.get('tied_by')),
            late=[{'page': x['first'], 'after': x['after'], 'text': _start_of(es[x['i']])} for x in late[:LATE_LISTED]],
        )


def figure_rows(moves: list | None) -> bool:
    """#227: whether each figure on the card can be chosen on its own: every move names its tag (a trial run before 2026-12 names none)."""
    return bool(moves) and all(isinstance(m, dict) and m.get('obj') for m in moves)


def figures_that_stay(it: dict, d: dict | None) -> list[dict] | None:
    """#227: the figures and tables (rows of context.moves) a choice on the "Figures and Tables Moved" card leaves where they are read now
    (`stay`: their tags); None for a choice about all of them at once, as every choice was before each had a row."""
    ms = it['context'].get('moves') or []
    st = (d or {}).get('stay')
    if not isinstance(st, list) or (d or {}).get('status') not in ('approved', 'rejected') or not figure_rows(ms):
        return None
    return [m for m in ms if m['obj'] in st]


def decide_figures(wo: dict, it: dict, d: dict | None, by: str, session: dict | None) -> None:
    """The card's choice in the work order: fix_figure_order (on unless false) and figures_stay, the ones a person leaves with that person's name."""
    c = it['context']
    stay = figures_that_stay(it, d)
    if stay is None:  # reject flips the AI's choice for the whole step
        if (d or {}).get('status') == 'rejected':
            if c.get('ai_off'):
                wo.pop('fix_figure_order', None)
            else:
                wo['fix_figure_order'] = False
        return
    if len(stay) == len(c['moves']):
        wo['fix_figure_order'] = False
    elif c.get('ai_off'):
        wo.pop('fix_figure_order', None)
    if stay:
        wo['figures_stay'] = [
            {
                'obj': m['obj'],
                'page': m['page'],
                **({'name': m['name']} if m.get('name') else {}),
                'by': by,
                **({'session': session} if session else {}),
            }
            for m in stay
        ]


def _two_pages(ps: list) -> bool:
    return len(ps) == 2 and all(isinstance(p, int) for p in ps)


def figure_review(data: dict, decisions: dict[str, dict], additions: list[dict] | None, by: str) -> dict[str, Any]:
    """#227: what this review showed and decided of the late figures and tables, for apply.py (work order key figure_review, lib/latefig.py
    review()): `shown`, the moves on the "Figures and Tables Moved" card, when the trial run names them; `refused`, the pages of the AI's
    section moves a person rejected, with that person's name; `placed`, the moves whose place a person chose. The trial run is made with
    the AI's order, so without it a table whose move was rejected would be moved by the figure step, and no card would have said so."""
    dr = (data.get('reading_order') or {}).get('dryrun') or {}
    fm = dr.get('figure_moves')
    was = still_earlier(data.get('session'), decisions)
    out = {}
    if figure_rows(fm) or fm == [] and dr.get('figures_named'):
        out['shown'] = [{'obj': m['obj'], 'page': m['page']} for m in fm]
    ai = {it['id']: it for it in data.get('items') or [] if it.get('key') == 'move_section'}
    no = [
        {
            'pages': it['ai']['pages'],
            **({'by': was[i]['by'], 'session': was[i]['session']} if i in was else {'by': by}),
        }
        for i, it in ai.items()
        if (decisions.get(i) or {}).get('status') == 'rejected' and _two_pages((it.get('ai') or {}).get('pages') or [])
    ]
    first = {
        f'add:move_section:{t.get("target")}': t.get('default') or {}
        for t in (data.get('addable') or {}).get('move_section') or []
    }

    def chosen(i, ps, b):  # "Change" with the AI's own page left in the box is a choice of that page too
        if i in ai:
            return (decisions.get(i) or {}).get('status') == 'changed'
        return (ps, b) != (
            [_int(p) for p in (first.get(i) or {}).get('pages') or []],
            _int((first.get(i) or {}).get('before_page')),
        )

    yes = [
        {'pages': ps, 'before_page': b}
        for i, ps, b in move_specs(ai.values(), decisions, additions)
        if _two_pages(ps) and isinstance(b, int) and chosen(i, ps, b)
    ]
    return {**out, **({'refused': no} if no else {}), **({'placed': yes} if yes else {})}


def figures_card(ro: dict | None) -> bool:
    """True when the review has a "Figures and Tables Moved" card: a trial run that found figures to move, or could not run (an
    older run has no trial run, and so no card)."""
    dr = (ro or {}).get('dryrun')
    return dr is not None and dr.get('figure_moves') != []


def _under(order, by, e, host):
    """True when entry e lies inside the container host (following each entry's nearest container above it)."""
    p, seen = e.get('parent'), set()
    while p is not None and p not in seen:
        if p == host:
            return True
        seen.add(p)
        p = (by.get(p) or {}).get('parent')
    return False


def move_specs(
    items: list[dict] | None, decisions: dict[str, dict], additions: list[dict] | None
) -> list[tuple[str, Any, Any]]:
    """The section moves as reviewed, in the order apply.py makes them: [(card id, pages, before_page)]. The AI's moves
    (as changed, unless rejected), then the ones the reviewer added."""
    out = []
    for it in items or []:
        if it.get('key') != 'move_section':
            continue
        d = decisions.get(it['id']) or {}
        if d.get('status') == 'rejected':
            continue
        v = d.get('value') if d.get('status') == 'changed' and isinstance(d.get('value'), dict) else it.get('ai') or {}
        out.append((it['id'], [_int(p) for p in v.get('pages') or []], _int(v.get('before_page'))))
    for a in additions or []:
        v = (
            a.get('value')
            if isinstance(a, dict) and a.get('kind') == 'move_section' and isinstance(a.get('value'), dict)
            else None
        )
        if v:
            out.append(
                (
                    f'add:move_section:{a.get("target")}',
                    [_int(p) for p in v.get('pages') or []],
                    _int(v.get('before_page')),
                )
            )
    return out


def move_previews(
    data: dict, decisions: dict[str, dict], additions: list[dict] | None, wo: dict | None
) -> dict[str, dict]:
    """For /save: each reviewed section move's preview, worked out in the order apply.py makes them (each on the order
    the earlier ones leave) and with the reviewed text rules (wo): rejecting a rule brings back the blocks it removed.
    {card id: {pages, before_page, …move_preview}}."""
    specs = move_specs(data.get('items'), decisions, additions)
    es = (data.get('reading_order') or {}).get('entries')
    pvs = chain_previews(es, [(ps, b) for _, ps, b in specs], removed_ids(es, wo))
    return {i: {'pages': ps, 'before_page': b, **pv} for (i, ps, b), pv in zip(specs, pvs)}


def move_preview(
    order: list[dict] | None, a: Any, b: Any, before: Any, removed: Collection[str] | None = None
) -> dict[str, Any]:
    """What move_section would do, worked out on the original's tags with the executor's own match (lib/readorder.py):
    {candidates, host_found, moved, moved_pages, host, host_pages, lands_before, siblings_before, siblings_after, flags_before,
    flags_after}. removed ({entry id: [rule labels]}, removed_ids()): the entries the text rules remove first, as apply.py
    does; when they alone make the executor refuse the move, refused_by_rules names those rules. apply.py
    matches again on the tree it edits, which earlier steps may have changed, so this is a preview. Empty when the order
    has no detail (an older run) or the pages are not numbers."""
    return chain_previews(order, [([a, b], before)], removed)[0]


def chain_previews(
    order: list[dict] | None, specs: list[tuple[Any, Any]], removed: Collection[str] | None = None
) -> list[dict]:
    """move_preview for several moves [(pages, before_page)], in the order apply.py makes them: each is worked out on the
    order the earlier ones leave (a refused move leaves it as it was); after_moves says how many came before it."""
    if not order or not any('group' in e for e in order):
        return [{} for _ in specs]
    cur = after_rules(order, removed) if removed else order  # the order apply.py finds: with the rules' blocks gone
    raw, out = order, []  # and without, to tell when the rules alone refuse a move
    for k, (ps, before) in enumerate(specs):
        a, b = (list(ps) + [None, None])[:2] if isinstance(ps, list) else (None, None)
        if not all(isinstance(x, int) for x in (a, b, before)):
            out.append({})
            continue
        pv, after = _preview(cur, a, b, before)
        if removed and after is None:
            rpv, _ = _preview(raw, a, b, before)
            if rpv.get('candidates') == 1 and rpv.get('host_found'):
                by = {e['id']: e for e in raw}
                lo, hi = (a, b) if pv.get('candidates') != 1 else (before, before)  # the section, or where it lands
                near = [i for i in removed if i in by and by[i].get('first') is not None and lo <= by[i]['first'] <= hi]
                pv['refused_by_rules'] = list(dict.fromkeys(l for i in (near or removed) for l in removed[i]))
        if k:
            pv['after_moves'] = k
        if after is not None:
            cur = after
            if removed:
                raw = _preview(raw, a, b, before)[1] or raw
        out.append(pv)
    return out


def _with_first(e: dict, moved: dict, old: str | None, host: str) -> dict:
    """The entry with the first pages it has after the move, when it is the section that `moved` leaves (old) or joins (host)."""
    if e['id'] not in (old, host):
        return e
    fs = list(e.get('firsts') or [])
    if e['id'] == old and moved.get('first') in fs:
        fs.remove(moved['first'])
    if e['id'] == host and moved.get('first') is not None:
        fs.append(moved['first'])
    return dict(e, firsts=fs)


def _kids_of(entries: list[dict], host: str) -> list[dict]:
    return [
        {k: e.get(k) for k in ('id', 'style', 'first', 'last', 'text')}
        for e in entries
        if e.get('parent') == host and not e.get('removed')
    ]


def _preview(order, a, b, before):
    """One move on the order: (the preview, the order after it, or None when the executor would refuse it)."""
    by = {e['id']: e for e in order}
    groups = {}
    for e in order:
        if e.get('group'):
            groups.setdefault(None if e.get('top') else e.get('under'), []).append(e['id'])
    cand, host = readorder.section_move(
        None,
        lambda n: groups.get(n, []),
        lambda n: by[n].get('firsts') or [],
        lambda n: (by[n]['first'], by[n]['last']) if by[n].get('first') is not None else None,
        a,
        b,
        before,
    )
    out = {'candidates': len(cand), 'host_found': host is not None, 'flags_before': len(readorder.out_of_order(order))}
    if len(cand) != 1 or host is None:
        return out, None
    s = cand[0][0]
    out.update(
        moved_pages=[by[s]['first'], by[s]['last']],
        host=by[host]['style'],
        host_pages=[by[host]['first'], by[host]['last']],
    )
    block = [e for e in order if e['id'] == s or _under(order, by, e, s)]
    ids = {e['id'] for e in block}
    rest = [e for e in order if e['id'] not in ids]
    hi = next(i for i, e in enumerate(rest) if e['id'] == host)
    inside = [i for i in range(hi + 1, len(rest)) if _under(rest, by, rest[i], host)]
    j = next(
        (i for i in inside if rest[i].get('parent') == host and (rest[i].get('first') or 0) >= before),
        (inside[-1] + 1) if inside else hi + 1,
    )
    shift = by[host]['depth'] + 1 - by[s]['depth']
    moved = [
        {**e, 'depth': e['depth'] + shift, **({'parent': host, 'under': host, 'top': False} if e['id'] == s else {})}
        for e in block
    ]
    old = None if by[s].get('top') else by[s].get('under')  # the section it leaves
    after = []
    for e in rest[:j] + moved + rest[j:]:
        e = _with_first(e, by[s], old, host)
        # the section it joins, and those around that, now hold its pages (#227)
        if e.get('ranges') and (e['id'] == host or _under(order, by, by[host], e['id'])):
            e = dict(e, ranges=readorder.joined(e['ranges'], by[s].get('ranges')))
        after.append(e)
    return {
        **out,
        'moved': s,
        'lands_before': rest[j]['id'] if j < len(rest) else None,
        'siblings_before': _kids_of(order, host),
        'siblings_after': _kids_of(after, host),
        'flags_after': len(readorder.out_of_order(after)),
    }, after
