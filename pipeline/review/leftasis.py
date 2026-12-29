"""leftasis.py (#227): "leave it as it is", said by a person, in the sections of the review page where doing nothing used to look like not having decided:
tables on scans, pages that look like plain text, lines that look like headings, text read late, symbols inside words, and figures of a PDF edited by hand.

    mark(targets, symbols, …)  the hash of what is shown, on each figure and each symbol's place (the others carry their own)
    draft(x, additions)      the choices as review_decisions.json keeps them with the draft: {id: {sha, by, on}}
    offers(adds, …)          {id: what is shown now, with its hash}
    record(left, now)        for review.json: the choices whose hash still fits
    again(rows)              those back in the draft's shape, for the session's record and the next session
    who(rows, kinds, day, …) (how many, "by … on …") for the report's findings, which stay open

Such a choice changes nothing in the PDF. It is no entry of the work order and no passed check: what it leaves open stays a finding in the report, with the
name and the day beside it. An id is the one its item would have as an addition ("add:<kind>:<target>"), so an item holds one choice or the other, never both.
A changed item has another hash, and is asked about again.
"""

import hashlib, re
from lib import headgroups, latetext

KEY = 'left_as_is'  # in the draft, the session's record and review.json
KINDS = ('scan_table', 'text_page', headgroups.KIND, latetext.KIND, 'actual_text', 'alt', 'page_figures')


def _sha(*x):
    return hashlib.sha256('\x1f'.join(str(v) for v in x).encode()).hexdigest()[:16]


def mark(targets, symbols, pdf):
    """Each symbol's place is known by its drawing and the words around it, each figure of a PDF edited by hand by the PDF it stands in (pdf: its sha256)."""
    for g in symbols or []:
        for p in g['places']:
            p['sha'] = _sha(p.get('drawing') or p['obj'], p.get('page'), p.get('before'), p.get('after'))
    for t in targets or []:
        t['sha'] = _sha(pdf, t['target'], t.get('page'), t.get('why'), t.get('old_alt'))


def draft(x, additions=()):
    done = {f'add:{a.get("kind")}:{a.get("target")}' for a in additions or [] if isinstance(a, dict)} | {
        f'add:alt:{a.get("target")}' for a in additions or [] if isinstance(a, dict) and a.get('kind') == 'decoration'
    }
    return (
        {
            k: {'sha': v['sha'][:64], 'by': str(v.get('by') or '').strip()[:200], 'on': v['on']}
            for k, v in x.items()
            if isinstance(v, dict)
            and isinstance(v.get('sha'), str)
            and re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(v.get('on') or ''))
            and isinstance(k, str)
            and k.startswith('add:')
            and k.split(':')[1] in KINDS
            and k not in done
        }
        if isinstance(x, dict)
        else {}
    )


def groups(x):
    """The groups among them as additions, for headgroups.widen(): one that a person started from a line is not among those offered to everyone."""
    return [
        {'kind': headgroups.KIND, 'target': k.split(':', 2)[2]}
        for k in x or {}
        if k.startswith(f'add:{headgroups.KIND}:')
    ]


def offers(adds, symbols=None, targets=None):
    out = {}
    for k in ('scan_table', 'text_page', headgroups.KIND, latetext.KIND):
        for t in adds.get(k) or []:
            ls = [r for r in t['offer']['lines'] if not r.get('why')] if k == headgroups.KIND else None
            out[t['id']] = {
                'kind': k,
                'target': t['target'],
                'page': t.get('page'),
                'sha': t.get('sha'),
                **(
                    {
                        'lines': len(ls),
                        'pages': sorted({r['page'] for r in ls}),
                        'headings': sum(1 for r in ls if r.get('level')),
                    }
                    if ls is not None
                    else {}
                ),
            }
    for g in symbols or []:
        for p in g['places']:
            out[f'add:actual_text:{p["obj"]}'] = {
                'kind': 'actual_text',
                'target': p['obj'],
                'page': p.get('page'),
                'sha': p.get('sha'),
            }
    for t in targets or []:
        out[f'add:{t["kind"]}:{t["target"]}'] = {
            'kind': t['kind'],
            'target': t['target'],
            'page': t.get('page'),
            'sha': t.get('sha'),
        }
    return out


def record(left, now, reviewer='', unread=()):
    """unread: kinds whose items could not be read in this session (the lines of an older run). A choice about them is kept, not dropped in silence."""
    out = []
    for k, v in (left or {}).items():
        o = now.get(k)
        kind, target = k.split(':', 2)[1:]
        if o and o['sha'] == v['sha'] or not o and kind in unread:
            out.append(
                {
                    **(o or {'kind': kind, 'target': target}),
                    'id': k,
                    'sha': v['sha'],
                    'by': v['by'] or str(reviewer or '').strip(),
                    'on': v['on'],
                }
            )
    return sorted(out, key=lambda x: (KINDS.index(x['kind']), x.get('page') or 0, x['id']))


def again(rows):
    return {
        x['id']: {k: x.get(k) for k in ('sha', 'by', 'on')} for x in rows or [] if isinstance(x, dict) and x.get('id')
    }


def who(rows, kinds, day, targets=None, page=None):
    """(how many choices there are about these targets, or on this page, the people and days behind them in words)."""
    mine = [
        x
        for x in rows or []
        if x['kind'] in kinds
        and (targets is None or x['target'] in targets)
        and (page is None or x.get('page') == page)
    ]
    return len(mine), ' and '.join(f'by {b} on {day(d)}' for b, d in dict.fromkeys((x['by'], x['on']) for x in mine))
