"""review/edited.py: the review of a PDF that was edited by hand and brought back (handedit.py import).

hand_edit(R)                  what the page's banner and its "Edited by Hand" section say
carry_marks(items, he, …)     the cards of the earlier decisions that were matched by content
hand_edit_ai(R, data)         the AI's check of the edit, as the defaults of what a person can add
earlier_review(he_raw)        the decisions of the run it came from, for reference only
"""

import json, os, re
from typing import Any

from lib import handedit, keeplines, keptscans, labeljoin, latetext, morenumbers, pagemap, tagdiff
from review.basics import load, save, sha256_file
from review.items import with_caption_places


def hand_edit_raw(R: str) -> dict | None:
    """hand_edit.json of a PDF edited by hand and brought back (handedit.py import): the run's _handedit/ at the review stop,
    else record.json's copy when reviewing again (R is then the run's reviews/). None for every other run."""
    he = load(os.path.join(R, '_handedit', 'hand_edit.json'))
    if he is None and os.path.basename(os.path.normpath(R)) == 'reviews':
        he = (load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')) or {}).get('hand_edit')
    return he if isinstance(he, dict) else None


def hand_edit(R: str, he: dict | None = None) -> dict[str, Any] | None:
    """For the page's banner and its Edited by Hand section (see hand_edit_raw). None for every other run."""
    he = hand_edit_raw(R) if he is None else he
    if not isinstance(he, dict):
        return None
    fc = he.get('figures_changed') or []
    pg = he.get('pages') or [None, None]
    return {
        'by': he.get('by'),
        'when': he.get('when'),
        'note': he.get('note'),
        'base': he.get('base'),
        'changed': [{'page': f.get('page'), 'alt': f.get('alt')} for f in fc],
        'parent_pages_same': pg[0] == pg[1],
        'figure_pages': sorted({f['page'] for f in fc if f.get('page')}),
        'alt_removed': sum(1 for f in fc if f.get('alt')),
        'outside_pages': sorted({x['page'] for x in he.get('outside_figures') or [] if x.get('page')}),
        'lost': [{'page': f.get('page'), 'alt': f.get('alt')} for f in he.get('figures_lost') or []],
        'text_differs': sorted(x['page'] for x in he.get('text_pages') or [] if not x.get('heard_same')),
        'text_same': sum(1 for x in he.get('text_pages') or [] if x.get('heard_same')),
        'alt_edits': handedit.alt_rows(he),
        'alt_only': alt_only(he) if _as_applied(R, he) else None,
        **hand_edit_tags(he),
    }


def _as_applied(R: str, he: dict) -> bool:
    """Whether R is the first review of an edited PDF with the work order that review/altapplied.py applied. "Review again" is about a later result."""
    if not he.get(ALT_APPLIED) or os.path.basename(os.path.normpath(R)) == 'reviews':
        return False
    order = os.path.join(R, 'workorder.ai.json')
    return os.path.isfile(order) and he[ALT_APPLIED].get('workorder_sha256') == sha256_file(order)


ALT_APPLIED = 'alt_only_applied'  # hand_edit.json: the same comparison with the result of applying the work order (review/altapplied.py)


def alt_only(he: dict) -> dict | None:
    """{checked, rows: [{obj, page, before, after}]} when an edited PDF needs only its changed alt texts looked at: lib/altonly.py proved that nothing
    else differs from the PDF it was made from, both in the edited file and after the pipeline's own steps ran on it (review/altapplied.py), and each
    changed text belongs to one known figure. None for every other edit: the full review."""
    rows, applied = handedit.known_alt_rows(he), he.get(ALT_APPLIED)
    if rows is None or not isinstance(applied, dict) or applied.get('same') is not True:
        return None
    if applied.get('input_sha256') != he['edited']['sha256'] or applied.get('parent_sha256') != he['base_sha256']:
        return None
    return {'checked': [str(x) for x in he['alt_only_proof'].get('checked') or [] if str(x).strip()], 'rows': rows}


def hand_edit_tags(he: dict) -> dict[str, Any]:
    """The tag changes (lib/tagdiff.py, #101) as the page shows them: pages, and counts (the full count when a list was
    cut). tags_compared is None for a hand edit imported before tags were compared, so the page says nothing about them."""

    def pages(k):
        return sorted({x['page'] for x in he.get(k) or [] if isinstance(x, dict) and x.get('page')})

    def total(k):
        return he.get(f'{k}_total') or len(he.get(k) or [])

    hd = [x for x in he.get('headings') or [] if isinstance(x, dict)]
    return {
        'tags_compared': he.get('tags_compared'),
        'tags_why': he.get('tags_why'),
        'tags_rebuilt': bool(he.get('tags_rebuilt')),
        'order_pages': pages('order_pages'),
        'tables': total('tables'),
        'table_pages': pages('tables'),
        'headings': total('headings'),
        'heading_pages': pages('headings'),
        'heading_levels': [
            {'page': x.get('page'), 'text': x.get('text'), 'before': x.get('before'), 'after': x.get('after')}
            for x in hd
            if x.get('change') == 'level'
        ],
        'tags_removed': total('tags_removed'),
        'removed_pages': pages('tags_removed'),
        'roles': total('roles'),
        'role_pages': pages('roles'),
        'role_changes': [
            {
                'page': x.get('page'),
                'text': x.get('text'),
                'before': tagdiff.role_words(x.get('before')),
                'after': tagdiff.role_words(x.get('after')),
            }
            for x in he.get('roles') or []
            if isinstance(x, dict)
        ][:5],
        'lists': total('lists'),
        'list_pages': pages('lists'),
    }


CARRY_HOW = {
    'image': 'the same picture',
    'text': 'the same text',
    'position': 'the same place on the page',
    'page': 'its page, found again in the edited PDF',
    'page_place': 'a page in the same place, whose text or pictures were edited',
}


def carry_marks(items: list[dict], he: dict | None, carry: dict | None) -> None:
    """A PDF edited from the original (#105): the earlier decisions decide.py matched by content (run.json `carry`) are ordinary
    cards, marked `carried_from_parent` and put in Check First, since a match is no longer certain; what matched nothing is
    listed in the summary (he['not_carried']) with its reason, and a person decides it."""
    if not isinstance(carry, dict):
        return
    marks, keys = carry.get('items') or {}, set(carry.get('keys') or [])
    t = carry.get('title')
    for it in items:  # the title a person approved for the earlier version, by lib/carryover.py title_part()
        if (
            it['id'] == 'document.title'
            and isinstance(t, dict)
            and t.get('title') == it['ai']
            and str(t.get('reviewer') or '').strip()
            and (t.get('source') or {}).get('output_sha256')
        ):
            it['context']['approved_before'] = {
                'title': t['title'],
                'reviewer': t['reviewer'],
                'date': t.get('date'),
                'session': t.get('session'),
                'run': t['source'].get('run'),
            }
    n = 0
    for it in items:
        m = marks.get(it['id'])
        if m is None and it['id'].split(':')[0] not in keys:
            continue
        m = m or {}
        it['context']['carried_from_parent'] = {
            'how': CARRY_HOW.get(m.get('how')),
            'page_before': m.get('page_before'),
            'page': m.get('page'),
        }
        it['priority'] = 1
        n += 1
    he['carried_cards'] = n
    he['not_carried'] = [
        {
            'label': x.get('label') or 'a decision',
            'page': x.get('page'),
            'why': x.get('why') or 'no reason was recorded',
        }
        for x in carry.get('not_carried') or []
    ]
    if carry.get('why'):
        he['carry_why'] = carry['why']
    he['carry_pages'] = pagemap.words(carry.get('pages')) or None  # #195: pages the edit added or removed, in words


def _span(ps):
    ps = sorted(p for p in ps or [] if isinstance(p, int))
    return '' if not ps else f' (PDF {ps[0]})' if ps[0] == ps[-1] else f' (PDF {ps[0]}–{ps[-1]})'


def carried_words(key: str, v: Any) -> str:
    """A carried decision in plain words, for the Edited by Hand summary: "contents pages (PDF 6–11)"."""
    if key == 'sections' and isinstance(v, dict):
        out = []
        if v.get('toc_pages'):
            out.append('contents pages' + _span(v['toc_pages']))
        if v.get('notes_pages'):
            out.append('notes pages' + _span(v['notes_pages']))
        if v.get('index_from'):
            out.append(f'the index (from PDF {v["index_from"]})')
        return ', '.join(out) or 'which pages are contents, notes and index'
    if key == 'links':
        return "fixes to the contents links' text"
    if key == keeplines.KEY:
        return 'choices for hidden lines'
    if key == morenumbers.KEY:
        return 'choices for additional page numbers'
    if key == latetext.KEY:
        return 'places chosen for text read late'
    if key == labeljoin.KEY:
        return 'chapter labels kept separate from their titles'
    return key


def hand_edit_targets(he: dict, adds: dict[str, list[dict]]) -> list[dict]:
    """The banner's "Add alt text" links for a PDF edited by hand: [{kind, target, page, suggest}] from addable()'s items
    (adds), so a figure the work order already decides is left to its card. A figure holding a new image (its page in
    he['figure_pages'], no alt left) gets no suggestion: its old alt described the old image. A figure that lost its tag
    (he['lost']) suggests the alt it had, since it is usually the same picture: as a whole-page figure when its page has no
    tags left (page_figures), else as a figure on that page with no alt."""
    out, seen = [], set()

    def take(it, why, old, suggest=None):
        if it['id'] in seen:
            return
        seen.add(it['id'])
        out.append(
            {
                'kind': it['kind'],
                'target': it['target'],
                'page': it.get('page'),
                'why': why,
                'old_alt': old or None,
                'suggest': suggest or None,
            }
        )

    bare = [
        it
        for it in adds.get('alt') or []
        if not str(it.get('before') or '').strip() and not (it.get('context') or {}).get('decoration')
    ]
    for f in he.get('lost') or []:
        whole = [it for it in adds.get('page_figures') or [] if it['target'] == f.get('page')]
        for it in whole or [it for it in bare if it.get('page') == f.get('page')]:
            take(it, 'lost_tag', f.get('alt'), f.get('alt'))
    old = {}
    for f in he.get('changed') or []:
        old.setdefault(f.get('page'), f.get('alt'))  # the old image's alt: shown, never suggested
    for p in he.get('figure_pages') or []:
        for it in bare:
            if it.get('page') == p:
                take(it, 'new_image', old.get(p))
    return sorted(out, key=lambda t: (t['page'] or 0, t['kind']))


def _ai_saved(R):
    """The AI's check of the hand edit (#100) for run folder R: _handedit/ai_check.json, else, when R is the run's reviews/
    folder (reviewing again), the summary record.json keeps in hand_edit.ai_check. None when there is none."""
    from lib import hecheck

    s = hecheck.saved(R)
    if s is None and os.path.basename(os.path.normpath(R)) == 'reviews':
        s = (
            (load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')) or {}).get('hand_edit') or {}
        ).get('ai_check')
    return s if isinstance(s, dict) else None


def hand_edit_ai(R: str, data: dict) -> bool:
    """Put the AI's check of a PDF edited by hand into the page data (in place; the same again changes nothing): each answer is
    the default of its figure's addition, marked context.suggested_by_ai, so a person still adds (approves) or edits it; nothing
    here is a decision. Also he['ai_check'] (what was asked, when, the cost), he['ai_estimate'] (an estimate made and not yet
    spent), he['text_checks'] (the AI's reading of each changed page), he['order_checks'] and he['table_checks'] (of each reading-order page and table), he['ai_deferrals'] (what it left to a person) and, on a target, `ai` and `ai_decoration`.
    Returns whether the data changed."""
    from lib import hecheck

    he = data.get('hand_edit')
    if not isinstance(he, dict):
        return False
    s = _ai_saved(R)
    if not s:
        est = load(os.path.join(R, hecheck.ESTIMATE))
        if (
            isinstance(est, dict)
            and isinstance(est.get('worst_case_usd'), (int, float))
            and he.get('ai_estimate') != est['worst_case_usd']
        ):
            he['ai_estimate'] = est['worst_case_usd']
            return True
        return False
    ans = hecheck.answers(s)
    by_id = {it['id']: it for its in (data.get('addable') or {}).values() for it in its}
    for t in he.get('targets') or []:
        it = by_id.get(f'add:{t["kind"]}:{t["target"]}')
        if not it:
            continue
        name = t['target'] if t['kind'] == 'alt' else f'page {t["target"]}'
        for k in ('ai_concern', 'ai_asked', 'ai_deferral'):
            t.pop(k, None)  # a request may have changed these since the last refresh (#179)
        txt = (ans['alt'] if t['kind'] == 'alt' else ans['page_figures']).get(t['target'])
        if txt:
            t['ai'] = True
            t['suggest'] = txt
            it['default'] = txt
            it['context'].pop('suggested_from_before_edit', None)
            it['context']['suggested_by_ai'] = True
            if ans['concern'].get(name):
                t['ai_concern'] = it['context']['ai_concern'] = ans['concern'][name]  # one line from the AI
            else:
                it['context'].pop('ai_concern', None)
            if name in ans['asked']:
                t['ai_asked'] = ans['asked'][name]  # drafted after a request of the reviewer
        elif t['kind'] == 'alt' and t['target'] in ans['decoration']:
            t['ai_decoration'] = it['context']['ai_decoration'] = ans['decoration'][t['target']] or 'it says nothing'
        elif ans['why_deferred'].get(name):
            t['ai_deferral'] = ans['why_deferred'][name]  # said why; the run page's Ask the AI for More asks again
    he.pop('ai_estimate', None)
    he['ai_check'] = {
        'model': s.get('model'),
        'cost_usd': hecheck.total(s),
        'date': s.get('date'),
        'outcome': s.get('outcome'),
        'words': hecheck.words(s),
    }
    he['text_checks'] = [{'page': p, **v} for p, v in sorted(ans['text'].items())]
    # #103: the AI's reading of each reading-order page
    he['order_checks'] = [{'page': p, **v} for p, v in sorted(ans['order'].items())]
    he['table_checks'] = sorted(ans['tables'], key=lambda t: t['page'])  # ... and of each changed table
    he['ai_deferrals'] = ans['deferrals']  # what the AI left to a person: shown in the summary, never applied
    # #179: requests of the reviewer with no usable answer: listed, nothing applied for them
    he['ai_unanswered'] = ans['unanswered']
    # what a page read again shows
    he['ai_reads_as'] = {str(pg): v['reads_as'] for pg, v in sorted(ans['text'].items()) if v.get('reads_as')}
    return True


def refresh_ai_check(R: str) -> bool:
    """After handedit_check.py saved its answers: put them into review_items.json, so the review page and a later apply read the
    same defaults. Returns whether the file changed."""
    p = os.path.join(R, 'review_items.json')
    data = load(p)
    if not isinstance(data, dict) or not hand_edit_ai(R, data):
        return False
    save(p, data)
    return True


EARLIER_STATUS = {
    'approved': 'approved',
    'changed': 'changed by the reviewer',
    'rejected': 'rejected (not applied)',
    'seen': 'seen',
    'accepted_unreviewed': 'accepted without review',
}


def _short(v, n=160):
    t = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if v is not None else ''
    t = re.sub(r'\s+', ' ', t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + '…'


def earlier_review(he_raw: dict | None) -> dict[str, Any] | None:
    """The decisions of the run a PDF edited by hand came from, for the page's read-only Earlier Review section: they are
    already in the edited file, so they are shown for reference only. {reviewed_by, reviewed_on, items: [{id, kind, label,
    page, page_label, value, status, note}]}, or None when the parent's record or kept digest is gone. Items: the parent's
    applied work order labelled by build_items (its kept digest), with each card's status and note from the record's
    review.decisions; a decision with no item (a reading-order check, a rejected decision) is listed from that row."""
    # looked up when called, so a replaced core.build_items is the one that runs
    from review import core

    P = ((he_raw or {}).get('parent') or {}).get('run')
    if not P:
        return None
    rec, digest = load(os.path.join(P, 'record.json')), load(os.path.join(P, 'reviews', '_audit', 'digest.json'))
    if not isinstance(rec, dict) or not isinstance(digest, dict):
        return None
    digest = with_caption_places(os.path.join(P, 'reviews'), digest)
    try:
        items = core.build_items(rec.get('workorder') or {}, digest)
    except Exception:
        items = []  # a digest older than today's build_items: the decisions list alone
    rv = rec.get('review') or {}
    dec = {d['id']: d for d in rv.get('decisions') or [] if isinstance(d, dict) and d.get('id')}
    default = 'added by the reviewer' if rv else 'applied as the AI wrote it'
    out = []

    def row(id_, kind, label, page, page_label, value, d):
        out.append(
            {
                'id': id_,
                'kind': kind,
                'label': _short(label, 100),
                'page': page,
                'page_label': page_label,
                'value': _short(value) or None,
                'status': keptscans.kept_row(d)  # #227
                or EARLIER_STATUS.get(d.get('status'), default if not d else d.get('status')),
                'note': d.get('note') or None,
            }
        )

    for it in items:
        if it.get('key') == 'reading_order':
            continue  # only the cards the parent's review recorded (below)
        if (it.get('context') or {}).get('suggest') and it['id'] not in dec:
            continue  # #227 (291): a suggestion nobody decided
        row(
            it['id'], it['kind'], it['label'], it.get('page'), it.get('page_label'), it.get('ai'), dec.pop(it['id'], {})
        )
    for d in dec.values():
        row(d['id'], d.get('kind'), d.get('label'), d.get('page'), d.get('page_label'), None, d)
    wr = rv.get('workorder') or {}
    return {
        'reviewed_by': wr.get('reviewer') or None,
        'reviewed_on': wr.get('date') or None,
        'items': sorted(out, key=lambda x: (str(x['kind']), x['page'] if isinstance(x['page'], int) else 10**9)),
    }
