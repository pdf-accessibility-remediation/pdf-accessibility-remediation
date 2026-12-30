"""approvals.py (#227): the two decisions only a person can make beside the page: building a table from a scan's words (lib/tablereview.py) and
treating a page picture as the text it shows (lib/textpages.py). The audit offers them in files of its own; the AI never sees them.

    load(R)                  the offers that still fit this run: {'tables', 'text_pages', 'by_hand', 'kept', 'stale'}
    addable(found, before)   them in addable()'s shape, under 'scan_table' and 'text_page', each with the hash of what is shown
    add(wo, t, value, …)     one approval into the work order. Returns why it is refused, or None
    settle(wo, …)            after every addition: a page treated as text keeps no alt text and no decoration decision of the AI's
    clashes(items, …)        a page treated as text whose alt text or decoration the person accepted or wrote on its card
    check_orders(wo, found)  the check's part: drops every entry that isn't exactly a current offer with an approval
    before(wo)               the approvals of an earlier session, from its own reviewed order, so each keeps the name it was given under
    record(wo, found, as_is) what review.json says: offered, approved or left as it is (by whom, when), and those without a choice
    said(rec, log, …)        record()'s answer as review.md's lines, with what apply.py then did

An approval is for one offer and one hash. A changed PDF, picture, word, row, column or caution gives another hash, and the approval is refused.
Who approved is the person named under "Reviewer" at the press, stored with it (core.press_name()), else the earlier session's order, else who finishes.
Nothing here approves anything, and there is no approval of several tables at once.
"""

import datetime, hashlib, os
from lib import tablereview, tablespan, textpages

KEYS = {
    'tables_from_scans': ('scan_table', 'id', 'tables', tablereview),
    'text_pages': ('text_page', 'obj', 'text_pages', textpages),
}  # work-order key: kind, target field, load()'s key, helper
KINDS = {v[0] for v in KEYS.values()}
AGAIN = 'what it shows has changed since it was approved: compare it with the page again'
NOBODY = 'approved by nobody'
OVERLAP = 'a part of it stands in another table that is approved too: approve one of the two'
ALT_TOO = 'this page has a description you added: remove that first, or keep the page as a picture'
ALT_CARD = 'this page is treated as text, and its description or decoration is accepted on another card'


def _sha_file(f):
    with open(f, 'rb') as h:
        return hashlib.sha256(h.read()).hexdigest()


def _shown_whole(A, o):
    """Whether everything a person has to see of an offer is there: each part of it with its rows, its place on the page, and its picture as it was."""
    return tablespan.whole(o) and all(
        os.path.isfile(f := os.path.join(A, name)) and _sha_file(f) == sha for name, sha in tablespan.pictures(o)
    )


def load(R):
    """R: the review folder (the run's, or its reviews/ when reviewing again). Only offers read from the PDF this digest was made from, whose picture is
    still the one the hash covers (each of them, when a table goes on over several pages); the others are counted as stale, never shown."""
    from review import core

    A = os.path.join(R, '_audit')
    out = {'tables': {}, 'text_pages': {}, 'by_hand': [], 'kept': [], 'stale': 0}
    src = ((core.load(os.path.join(A, 'digest.json')) or {}).get('source') or {}).get('sha256')
    for name, key, kind, rest in (
        (tablereview.FILE, 'id', 'tables', 'by_hand'),
        (textpages.FILE, 'obj', 'text_pages', 'kept'),
    ):
        d = core.load(os.path.join(A, name))
        if not isinstance(d, dict):
            continue
        out[rest] = [x for x in d.get('not_offered') or [] if isinstance(x, dict)]
        for o in d.get('offers') or []:
            if not src or not isinstance(o, dict) or o.get('source') != src or not _shown_whole(A, o):
                out['stale'] += 1
                continue
            out[kind][o[key]] = o
    return out


def before(wo):
    out = {}
    for key, (kind, idk, _, _) in KEYS.items():
        for it in (wo or {}).get(key) or []:
            if isinstance(it, dict) and (it.get('approved') or {}).get('by'):
                out[f'add:{kind}:{it.get(idk)}'] = {
                    k: it.get(k) for k in ('sha', 'header_rows', 'header_cols', 'approved')
                }
    return out


def addable(found, earlier=None):
    out = {}
    e = earlier or {}

    def one(kind, o, target, label, default, helper):
        i = f'add:{kind}:{target}'
        out.setdefault(kind, []).append(
            {
                'id': i,
                'kind': kind,
                'key': kind,
                'target': target,
                'label': label,
                'page': o['page'],
                'page_label': o.get('label'),
                'before': None,
                'default': default,
                'edit': kind,
                'options': None,
                'context': {},
                'images': [],
                'offer': o,
                'sha': helper.sha(o),
                **({'earlier': e[i]} if i in e else {}),
            }
        )

    for o in found['tables'].values():
        one(
            'scan_table',
            o,
            o['id'],
            f'Table on PDF {o["page"]}' + (f'–{o["pages"][-1]}' if o.get('pages') else ''),
            {'header_rows': o['header_rows'], 'header_cols': o['header_cols']},
            tablereview,
        )
    for o in found['text_pages'].values():
        one('text_page', o, o['obj'], f'PDF {o["page"]}', None, textpages)
    return out


def add(wo, t, value, reviewer='', tag=None, by=''):
    """by: the name stored with the press. The same approval of an earlier session keeps its name and date, unless someone else gives it anew."""
    v = value if isinstance(value, dict) else {}
    o, e = t['offer'], t.get('earlier') or {}
    if v.get('sha') != t['sha']:
        return AGAIN
    hr, hc = v.get('header_rows'), v.get('header_cols')
    table = t['kind'] == 'scan_table'
    why = tablereview.check(o, hr, hc).rstrip('.') if table else ''
    if why:
        return why
    if table and _taken(o, wo.get('tables_from_scans') or []):
        return OVERLAP
    same = (
        e.get('sha') == t['sha']
        and (not table or (e.get('header_rows'), e.get('header_cols')) == (hr, hc))
        and (not by or by == e['approved'].get('by'))
    )
    seal = {
        'sha': t['sha'],
        'offer': o,
        'approved': dict(e['approved'])
        if same
        else {'by': by or str(reviewer or '').strip(), 'on': datetime.date.today().isoformat()},
        **(tag or {}),
    }
    if table:
        wo.setdefault('tables_from_scans', []).append(
            {'id': o['id'], 'page': o['page'], 'header_rows': hr, 'header_cols': hc, **seal}
        )
    else:
        wo.setdefault('text_pages', []).append({'obj': o['obj'], 'page': o['page'], **seal})
    return None


def _pages(o):
    """The pages of an offer: several for a table that goes on (lib/tablespan.py)."""
    return o.get('pages') or [o['page']]


def _taken(o, others):
    """Whether a table shares a word with one of these entries of the work order: a page approved alone, and again as a part of a longer table."""
    mine = tablespan.runs(o)
    return any(mine & tablespan.runs(it['offer']) for it in others if it.get('id') != o['id'])


def _others(rows: list, obj: str) -> list:
    """The decisions that aren't about this tag."""
    return [x for x in rows if not (isinstance(x, dict) and x.get('obj') == obj)]


def settle(wo, additions, refused):
    """A page a person treats as text has no picture left to describe: the AI's alt text or decoration for it is taken out. One the person added themself
    is never dropped in silence: the page is refused instead (one accepted on its card: clashes())."""
    if 'text_pages' not in wo:
        return
    mine = {a.get('target') for a in additions or [] if isinstance(a, dict) and a.get('kind') in ('alt', 'decoration')}
    keep = []
    for it in wo['text_pages']:
        if it['obj'] in mine:
            refused.append({'id': f'add:text_page:{it["obj"]}', 'why': ALT_TOO})
            continue
        keep.append(it)
        if wo.get('alt'):
            wo['alt'] = _others(wo['alt'], it['obj'])
            if not wo['alt']:
                del wo['alt']
        a = wo.get('artifacts')
        if isinstance(a, dict) and a.get('elements'):
            a['elements'] = _others(a['elements'], it['obj'])
    if keep:
        wo['text_pages'] = keep
    else:
        del wo['text_pages']


def clashes(items, decisions, additions):
    """[[the other card's id, the page's own id]]: a description or decoration the person approved or changed, on a page they treat as text."""
    pages = {a.get('target') for a in additions or [] if isinstance(a, dict) and a.get('kind') == 'text_page'}
    out = []
    for it in items or [] if pages else []:
        loc = it.get('loc') or []
        obj = it['ai'].get('obj') if isinstance(it.get('ai'), dict) else None
        obj = obj or str(it['id']).rpartition(':')[2]
        if (
            (loc[:1] == ['alt'] or loc[:2] == ['artifacts', 'elements'])
            and obj in pages
            and (decisions.get(it['id']) or {}).get('status') in ('approved', 'changed')
        ):
            out.append([it['id'], f'add:text_page:{obj}'])
    return out


def _same_offer(it, o, helper):
    """Whether an entry of the work order is for this offer as it stands. An offer approved before a later check was there keeps its hash
    (tablereview.sha()), and its copy in the order lacks what that check says: there the two hashes decide."""
    copy = it.get('offer')
    alike = copy == o or bool(o.get('approved_before')) and isinstance(copy, dict) and helper.sha(copy) == helper.sha(o)
    return alike and it.get('sha') == helper.sha(o)


def check_orders(wo, found, drop):
    """drop(where, item, why) for each entry that isn't a current offer, approved as it stands. The entry's copy of the offer must be the offer."""
    for key, (_, idk, kind, helper) in KEYS.items():
        if key not in wo:
            continue
        good, seen = [], set()
        for it in wo[key] if isinstance(wo[key], list) else []:
            o = found[kind].get(it.get(idk)) if isinstance(it, dict) else None
            why = (
                'not something this review offered'
                if o is None
                else 'the same one twice'
                if it[idk] in seen
                else NOBODY
                if not (it.get('approved') or {}).get('by')
                else AGAIN
                if not _same_offer(it, o, helper)
                else OVERLAP
                if helper is tablereview and _taken(o, good)
                else tablereview.check(o, it.get('header_rows'), it.get('header_cols')).rstrip('.')
                if helper is tablereview
                else ''
            )
            if why:
                drop(key, {k: v for k, v in it.items() if k != 'offer'} if isinstance(it, dict) else it, why)
                continue
            seen.add(it[idk])
            good.append(it)
        if good:
            wo[key] = good
        else:
            del wo[key]


def short(key, it):
    """An approved entry without the words of the book, for the list of what the reviewer changed."""
    if not isinstance(it, dict):
        return it
    pages = (it.get('offer') or {}).get('pages')
    return {
        **{k: it.get(k) for k in (('page', 'header_rows', 'header_cols') if key == 'tables_from_scans' else ('page',))},
        **({'pages': pages} if pages else {}),
    }


def record(wo, found, as_is=()):
    """For review.json, or None when nothing was offered. as_is: leftasis.record()'s rows. `kept`: a person chose to leave it as it is; `left`: offered and
    not chosen, no decision. Neither changes anything."""
    T, P = found['tables'], found['text_pages']
    if not T and not P:
        return None
    t, p = ({it[KEYS[k][1]]: it for it in wo.get(k) or []} for k in KEYS)
    out = {}

    def rest(offers, chosen, kind):
        mine = {x['target']: x for x in as_is or [] if x['kind'] == kind}
        kept = [
            {'page': page, 'by': mine[i]['by'], 'on': mine[i]['on']}
            for i, o in offers.items()
            if i in mine and i not in chosen
            for page in _pages(o)
        ]
        return {
            **({'kept': kept} if kept else {}),
            'left': [page for i, o in offers.items() if i not in chosen and i not in mine for page in _pages(o)],
        }

    if T:
        out['tables'] = {
            'offered': len(T),
            'built': [{**short('tables_from_scans', t[i]), **t[i]['approved']} for i in T if i in t],
            **rest(T, t, 'scan_table'),
        }
    if P:
        out['text_pages'] = {
            'offered': len(P),
            'as_text': [{'page': o['page'], **p[i]['approved']} for i, o in P.items() if i in p],
            **rest(P, p, 'text_page'),
        }
    return out


def said(rec, log, pages, day):
    """review.md's lines: what apply.py's log says was done and refused, then record()'s pages left alone. An approval alone is never reported as done.
    pages(list of page numbers) -> their words; day(date) -> its words."""
    L = [
        'Tables and pages on scans that only a person can approve. Each was offered from where the words stand on the scan. The AI decided none of them.',
        '',
    ]
    n = lambda k, one, many: f'{k} {one if k == 1 else many}'
    for k, key, done, title, verb, kept, left in (
        (
            'tables',
            'tables_from_scans',
            'built',
            'Tables on scanned pages',
            'built',
            'left as ordinary text',
            'left as ordinary text: not approved',
        ),
        (
            'text_pages',
            'text_pages',
            'as_text',
            'Scanned pages that look like plain text',
            'treated as text and no longer tagged as a picture',
            'kept as a picture',
            'kept as a picture: no choice was made',
        ),
    ):
        r = rec.get(k)
        if not r:
            continue
        got, no = ((log.get(key) or {}).get(x) or [] for x in (done, 'refused'))
        lost = len(r[done]) - len(got) - len(no)
        L.append(f'- {title}: {r["offered"]} offered, {len(got)} {verb}.')
        L += [
            f'  - {pages(_pages(x))}: approved by {x["by"]} on {day(x["on"])}'
            + (
                f', with {n(x["header_rows"], "header row", "header rows")} and {n(x["header_cols"], "header column", "header columns")}'
                if k == 'tables'
                else ''
            )
            + '.'
            for x in got
        ]
        L += [f'  - {pages([x["page"]])}: approved, but not done: {x["why"].rstrip(".")}.' for x in no]
        if lost > 0:
            L.append(
                f'  - {n(lost, "approval", "approvals")} more {"was" if lost == 1 else "were"} given, and the record does not say that {"it was" if lost == 1 else "they were"} carried out.'
            )
        for by, on in dict.fromkeys((x['by'], x['on']) for x in r.get('kept') or []):
            L.append(
                f'  - {pages([x["page"] for x in r["kept"] if (x["by"], x["on"]) == (by, on)])}: {kept} by {by} on {day(on)}.'
            )
        if r['left']:
            L.append(f'  - {pages(r["left"])}: {left}.')
    return L
