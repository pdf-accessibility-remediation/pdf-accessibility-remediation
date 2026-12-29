"""review/decisions.py: a person's decisions put into the work order, and the page's own records kept with them.

wo = apply_decisions(ai_wo, items, decisions, reviewer, earlier)    approve, change or reject, on a copy of the AI's order
refused = add_entries(wo, additions, adds, reviewer)                what the person added, in the shape the AI writes
"""

import collections, copy
from typing import Any

from lib import (
    c2groups,
    captionlevels,
    headgroups,
    keeplines,
    keptscans,
    labeljoin,
    langreq,
    langtag,
    latetext,
    morenumbers,
    ocrwords,
    readorder,
    ruleheads,
)
from review import approvals
from review.basics import _int, _rows
from review.choices import alt_quote_choice, group_button, group_evidence, group_ok, press_name, quote_seen
from review.order import decide_figures


# not applied by apply.py: a person marks them seen, with a note
SEEN_ONLY = {'deferrals', 'notes_for_reviewer', 'reading_order'}
# left out of the order once every item is rejected, as the AI would
LEFT_OUT_EMPTY = (
    'retype',
    'alt',
    'page_figures',
    'tables',
    'actual_text',
    'merges',
    'join',
    'headings_kept',
    'flatten',
    'keep_lists',
    'ocr_words',
    'ocr_places',
    'page_readings',
    'document',
    'rolemap',
    'adopt_orphans',
    'move_to_document_start',
    'move_section',
)


def _ws(x):
    """Text with its white space collapsed (review 11 L3): an added space or line break leaves the AI's alt text the AI's."""
    return ' '.join(x.split()) if isinstance(x, str) else x


def _ticked(lp: dict, form: int, places: list) -> tuple[set[str], set[str]]:
    """The rows of a word form, and those of them whose places a person ticked. An occurrence's rows come together, joined by ";" (review 19 L2)."""
    mine = {langreq.row_id(pg_, sg_) for pg_, sg_, fi_ in langreq.rows(lp) if fi_ == form}
    return mine, {y for x in places if isinstance(x, str) for y in x.split(';')} & mine


def _group_approval(f: dict, it: dict, st: str | None, button: Any) -> None:
    """What the form records of the group button its decision came from."""
    if st == 'approved' and button not in (None, 'code_conflict', c2groups.MARK) and f.get('tag'):
        f['group_approval'] = {'button': button, 'lang': f.get('lang'), 'evidence': group_evidence(f, button)}
    # #227: which way the group was decided, and the AI's own code
    if button == 'code_conflict' and st in ('approved', 'changed'):
        cc = it['context']['code_conflict']
        f['group_approval'] = {
            'button': 'code_conflict',
            'lang': cc['says'] if st == 'changed' else f.get('lang'),
            'from': f.get('lang'),
            'evidence': f'{cc["named"]} of {cc["of"]} explanations name {cc["says_name"]}',
        }


def _change_form(lp: dict, form: int, d: dict, suggested: str | None) -> None:
    """The language a person gave a word form."""
    f = lp['forms'][form]
    f['lang'] = str(d['value']).strip()
    f['tag'] = True
    f['decided'] = 'changed'
    # round 18: the places a person ticked, only; never on the PDF's own tag, changed per word form only (review 21 L1)
    if f.get('why') == 'varies' and not suggested and not f.get('current') and isinstance(d.get('places'), list):
        _mine, ticked = _ticked(lp, form, d['places'])
        if ticked:
            f['picked'] = sorted(ticked)
        else:  # none ticked: left untagged
            f['tag'] = False
            f['decided'] = 'untagged'
            f.pop('picked', None)
    if not langtag.valid_part(f['lang']):
        # review 07 M3: a saved custom value in canonical form, so the check never drops it untagged
        f['lang'] = langtag.custom(f['lang']) or f['lang']
    if not langtag.valid_part(f['lang']) and langtag.registered(f['lang']):
        f['custom'] = True  # Patrick (6g): a person's own tag
    else:
        f.pop('custom', None)


def _decide_form(wo: dict, it: dict, d: dict, reviewer: str, was: dict | None) -> None:
    """A word form's tag, for all its places at once: the form is never removed from the list. was: still_earlier()'s entry for its card."""
    if not group_ok(it, d):
        return  # #124: a group approval the row doesn't qualify for decides nothing
    lp, form = wo['language_parts'], it['loc'][2]
    f, st = lp['forms'][form], d.get('status')
    sug = (it.get('context') or {}).get('suggest')
    if sug and st:  # #227 (291): the tag comes from the AI's explanation and this person's approval
        by = was['by'] if was else str(reviewer or '').strip()
        f['suggested'] = {'lang': sug, 'from': 'explanation', **({'by': by} if by else {})}
        if st == 'approved':
            f['lang'] = sug
            f['tag'] = True
    _group_approval(f, it, st, group_button(d))
    if st == 'rejected':
        f['tag'] = False
        f['decided'] = 'remove' if f.get('current') else 'untagged'  # the PDF's own tag: removed
    elif st == 'changed' and d.get('value'):
        _change_form(lp, form, d, sug)
    elif st in ('approved', 'changed'):
        # "Keep the tag" (review 08, M5)
        f['decided'] = 'tagged' if f.get('tag') else 'kept' if f.get('current') else 'untagged'
    # round 21 (Patrick): any row's "Places" fold, a place unticked
    if (
        st in ('approved', 'changed')
        and (sug or f.get('why') != 'varies')
        and not f.get('current')
        and f.get('tag')
        and isinstance(d.get('places'), list)
    ):
        mine, ticked = _ticked(lp, form, d['places'])
        if ticked < mine:  # all ticked: nothing recorded, the form tagged everywhere as before
            if ticked:
                f['picked'] = sorted(ticked)
            else:
                f['tag'] = False
                f['decided'] = 'untagged'  # none ticked: left untagged


def _change_table(cur: dict, v: dict) -> None:
    """The rows and columns a person named on a table's card."""
    for f in ('header_rows', 'header_cols', 'title_rows', 'note_rows'):
        try:
            n = int(v.get(f, cur.get(f, 0)))
        except (TypeError, ValueError):
            n = v.get(f)
        # #82: a count the AI left out stays out while it is 0
        if n == 0 and f not in cur and f not in ('header_rows', 'header_cols'):
            continue
        cur[f] = n
    if cur.get('no_headers') is True and (cur.get('header_rows') or cur.get('header_cols')):
        del cur['no_headers']  # #227: the person named some
    for f in ('group_rows', 'repeat_rows'):
        if f in v and (v[f] or f in cur):
            cur[f] = _rows(v[f])


def _change_value(wo: dict, it: dict, v: Any, by: str, session: str | None) -> None:
    """A person's own value on a card, in the place of the AI's. by, session: who gave it, and in which earlier session."""
    parent = wo
    for k in it['loc'][:-1]:
        parent = parent[k]
    last = it['loc'][-1]
    if it['edit'] == 'table':
        _change_table(parent[last], v or {})
    elif it['edit'] == 'move':  # {pages: [a, b], before_page}: whole numbers, else left for the check to refuse
        v, was = v or {}, parent[last]
        ps = v.get('pages') if isinstance(v.get('pages'), list) else was.get('pages')
        parent[last] = {
            **was,
            'pages': [_int(x) for x in ps],
            'before_page': _int(v.get('before_page', was.get('before_page'))),
        }
    elif it['field']:
        entry = parent[last]
        entry[it['field']] = v
        # review 11 L3
        if it['key'] == 'alt' and it['field'] == 'alt' and isinstance(entry, dict) and _ws(v) != _ws(it.get('ai')):
            # review 08, decision 2: a person's alt text; apply.py's alt-text guard (lib/keptscans.py) refuses the AI's, never a person's
            entry['changed_by'] = 'person'
            # #227: whose words they are now, should they still copy the page
            if it['context'].get('kept_scan') and isinstance(v, str) and (by or session):
                entry['quote_decision'] = keptscans.decided(keptscans.whose(it['ai'], v), by, v, session)
    else:
        parent[last] = v


def _drop(wo: dict, locs: list[list]) -> None:
    """Takes the rejected items out, the last of each list first."""
    for loc in sorted(locs, key=lambda l: [str(x) if not isinstance(x, int) else f'{x:09d}' for x in l], reverse=True):
        parent = wo
        for k in loc[:-1]:
            parent = parent[k]
        if isinstance(parent, list):
            del parent[loc[-1]]
        else:
            parent.pop(loc[-1], None)


def _without_past_choices(wo: dict) -> None:
    """Takes out what only a choice in this review may write."""
    for x in wo.get('alt') or []:
        if isinstance(x, dict):
            x.pop('quote_decision', None)  # this review's own, never one from before
    lp = wo.get('language_parts')
    for x in (lp.get('forms') if isinstance(lp, dict) else None) or []:
        if isinstance(x, dict):
            x.pop('suggested', None)  # #227 (291): a person's press only, never the AI's word


def apply_decisions(
    ai_wo: dict, items: list[dict], decisions: dict[str, dict], reviewer: str = '', earlier: dict | None = None
) -> dict:
    """A copy of the AI's work order with a person's decisions applied. Unreviewed and approved items stay as the AI wrote them.
    #227: the alt text of a kept page scan that a person kept, approved on its own card or wrote carries that decision and the person's name
    (keptscans.decided): the one stored with the press, else the reviewer; an earlier session's with that session (earlier: still_earlier()).
    Without a name it stays undecided, and so does an approval made before the card named the copied words."""
    wo = copy.deepcopy(ai_wo)
    _without_past_choices(wo)
    drop = []
    for it in items:
        d = decisions.get(it['id']) or {}
        st = d.get('status')
        was = (earlier or {}).get(it['id'])
        by, in_ = (was['by'], was['session']) if was else (press_name(d) or str(reviewer or '').strip(), None)
        if it['id'] == 'reading_order:figures':
            decide_figures(wo, it, d, by, in_)
            continue  # this card is the fix_figure_order decision
        if it['key'] == 'fix_figure_order' and st == 'rejected':
            wo['fix_figure_order'] = False
            continue  # on unless false
        if it['key'] == 'language_parts':
            _decide_form(wo, it, d, reviewer, was)
            continue
        if it['loc'] is None:
            continue  # a reading-order finding: not in the work order
        how = alt_quote_choice(it, d)
        if how:  # #227: the words stay the AI's, so no changed_by
            e = wo['alt'][it['loc'][1]]
            if (by or in_) and (how == 'kept' or quote_seen(was)):
                e['quote_decision'] = keptscans.decided(how, by, e['alt'], in_)
            continue
        if it.get('key') == 'alt' and d.get('kept') is True and d.get('value') == it['ai']:
            continue  # a text that can't be kept: the AI's still
        if it['key'] == 'ocr_places' and st in ('approved', 'changed'):
            wo['ocr_places'][it['loc'][1]].pop('unread', None)  # now a person has read this place
        if it['key'] == 'retype' and st in ('approved', 'changed'):
            # a person's level now: apply.py never takes it back
            wo['retype'][it['loc'][1]].pop(captionlevels.AI_LEVEL, None)
        if st == 'rejected' and it['key'] not in SEEN_ONLY:
            drop.append(it['loc'])
        elif st == 'changed' and it['edit']:
            _change_value(wo, it, d.get('value'), by, in_)
    _drop(wo, drop)
    ocrwords.follow_forms(ai_wo, wo)
    for k in LEFT_OUT_EMPTY:
        if k in wo and wo[k] in ([], {}) and ai_wo.get(k):
            del wo[k]
    return wo


def ai_mark(t: dict, v: Any) -> dict[str, str]:
    """{'ai_draft': 'approved'} for an alt text the person added as the AI drafted it (the card's default, #100), 'changed' when
    they edited it, {} for an addition that was never the AI's: report.py says "drafted by the AI, approved by …" from it."""
    d = ((t.get('context') or {}).get('suggested_by_ai') and t.get('default')) or ''
    return {'ai_draft': 'approved' if str(v).strip() == str(d).strip() else 'changed'} if str(d).strip() else {}


def _refuse(refused: list[dict], card: str, why: str) -> None:
    refused.append({'id': card, 'why': why})


def add_entries(
    wo: dict,
    additions: list[dict] | None,
    adds: dict[str, list[dict]] | None,
    reviewer: str = '',
    mark: bool = False,
    forms: Any = None,
) -> list[dict]:
    """The person's own decisions added to wo (in place), each in the shape the AI writes. Returns what was refused:
    [{id, why}]. Only targets listed by addable() are taken, and never one that wo already decides. mark: each added
    entry carries _card (its add: id), for problems() to name the card a dropped entry came from. forms: the review
    server's "Add a word form" search (review/addform.Search), which every language_form addition is checked against
    (#176 round 08, item 13); without it such an addition is refused."""
    by_id = {it['id']: it for v in (adds or {}).values() for it in v}
    why = f'added by {reviewer.strip()} in review' if (reviewer or '').strip() else 'added in review'
    refused, seen, taken = [], set(), collections.defaultdict(list)
    for a in additions or []:
        a = a if isinstance(a, dict) else {}
        aid = f'add:{a.get("kind")}:{a.get("target")}'
        t, v = by_id.get(aid), a.get('value')
        if a.get('kind') == 'language_form':  # "Add a word form": no addable target, the search is the list
            if aid in seen:
                _refuse(refused, aid, 'added twice')
                continue
            seen.add(aid)
            w_ = add_form(wo, a, forms, press_name(a) or reviewer, {'_card': aid} if mark else {}, taken)
            if w_:
                _refuse(refused, aid, w_)
            continue
        if t is None:
            _refuse(refused, aid, 'not something the review can add (a decision the AI made is changed on its card)')
            continue
        if aid in seen:
            _refuse(refused, aid, 'added twice')
            continue
        seen.add(aid)
        k, target = t['kind'], t['target']
        tag = {'_card': aid} if mark else {}
        if k in approvals.KINDS:  # #227: for what was shown, under the name stored with the press
            w_ = approvals.add(wo, t, v, reviewer, tag, press_name(a))
            if w_:
                _refuse(refused, aid, w_)
            continue
        if k == ruleheads.KIND:  # #227: a heading the rules added or changed after the AI's decisions
            w_ = ruleheads.add(wo, t, v, reviewer, tag, press_name(a))
            if w_:
                _refuse(refused, aid, w_)
            continue
        # #227: a line that a hiding rule names, read by screen readers after all or hidden again
        if k == keeplines.KIND:
            w_ = keeplines.add(wo, t, {**v, 'by': press_name(v)} if isinstance(v, dict) else v, reviewer, tag)
            if w_:
                _refuse(refused, aid, w_)
            continue
        # a chapter label that is joined to its title automatically, kept separate or joined after all
        if k == labeljoin.KIND:
            w_ = labeljoin.add(wo, t, {**v, 'by': press_name(v)} if isinstance(v, dict) else v, reviewer, tag)
            if w_:
                _refuse(refused, aid, w_)
            continue
        # #227: the page numbers that a rule missed, hidden with it or still read by screen readers
        if k == morenumbers.KIND:
            w_ = morenumbers.add(wo, t, {**v, 'by': press_name(v)} if isinstance(v, dict) else v, reviewer, tag)
            if w_:
                _refuse(refused, aid, w_)
            continue
        if k == latetext.KIND:  # #227: text read far after its page, read at the place a person chose
            w_ = latetext.choose(wo, t, v, reviewer, tag, press_name(a))
            if w_:
                _refuse(refused, aid, w_)
            continue
        if k == headgroups.KIND:  # #227: lines that look alike, made headings in one step
            w_ = headgroups.add(wo, t, v, reviewer, tag, press_name(a), a.get('names'))
            if w_:
                _refuse(refused, aid, w_)
            continue
        if k == 'retype':
            if any(it.get('obj') == target for it in wo.get('retype') or []):
                _refuse(refused, aid, 'already decided: change it on its card')
                continue
            wo.setdefault('retype', []).append({'obj': target, 'type': v, 'why': why, **tag})
        elif k == 'alt':
            if any(it.get('obj') == target for it in (wo.get('artifacts') or {}).get('elements') or []):
                _refuse(refused, aid, 'the AI marked this figure as decoration: reject that decision first')
                continue
            if any(it.get('obj') == target for it in wo.get('alt') or []):
                _refuse(refused, aid, 'already decided: change it on its card')
                continue
            wo.setdefault('alt', []).append({'obj': target, 'alt': v, 'why': why, **ai_mark(t, v), **tag})
        elif k == 'actual_text':
            if any(it.get('obj') == target for it in (wo.get('artifacts') or {}).get('elements') or []):
                _refuse(refused, aid, 'the AI marked this figure as decoration: reject that decision first')
                continue
            if any(it.get('obj') == target for it in wo.get('actual_text') or []):
                _refuse(refused, aid, 'already decided: change it on its card')
                continue
            wo.setdefault('actual_text', []).append({'obj': target, 'text': v, 'why': why, **tag})
        elif k == 'decoration':
            if any(it.get('obj') == target for it in (wo.get('artifacts') or {}).get('elements') or []):
                _refuse(refused, aid, 'the AI marked this figure as decoration: reject that decision first')
                continue
            wo.setdefault('artifacts', {}).setdefault('elements', []).append(
                {'obj': target, 'type': 'Layout', 'label': str(v or '').strip() or 'ornament', 'why': why, **tag}
            )
        elif k == 'page_figures':
            wo.setdefault('page_figures', []).append({'page': target, 'alt': v, 'why': why, **ai_mark(t, v), **tag})
        elif k == 'tables':
            v = v if isinstance(v, dict) else {}
            wo.setdefault('tables', []).append(
                {
                    'obj': target,
                    'header_rows': _int(v.get('header_rows', 0)),
                    'header_cols': _int(v.get('header_cols', 0)),
                    # #82: all six reach the work order
                    **{f: _int(v[f]) for f in ('title_rows', 'note_rows') if f in v},
                    **{f: _rows(v[f]) for f in ('group_rows', 'repeat_rows') if f in v},
                    'why': why,
                    **tag,
                }
            )
        elif k == 'rolemap':
            wo.setdefault('rolemap', {})[target] = v
        elif k == 'document':
            wo.setdefault('document', {})[target] = v
        elif k == 'ocr_words':
            wo.setdefault('ocr_words', []).append({'id': target, 'reads': v, **tag})
        elif k == 'move_section':  # after the AI's moves; the check refuses overlaps with its reason
            have = readorder.moves(wo)
            if len(have) >= readorder.MAX_MOVES:
                _refuse(
                    refused,
                    aid,
                    f'a work order holds at most {readorder.MAX_MOVES} section moves: change or reject one on its card first',
                )
                continue
            v = v if isinstance(v, dict) else {}
            wo['move_section'] = have + [
                {
                    'pages': [_int(p) for p in (v.get('pages') or [])],
                    'before_page': _int(v.get('before_page')),
                    'why': why,
                    **tag,
                }
            ]
    approvals.settle(wo, additions, refused)
    ruleheads.settle(wo, refused)
    headgroups.settle(wo, refused)
    return refused


def add_form(wo: dict, a: dict, search: Any, reviewer: str, tag: Any, taken: dict) -> str | None:
    """One "Add a word form" addition into wo's language_parts (#176 round 08, item 13): a form of group "added", tagged
    with the person's language, its rows the places the search gives and the person chose. Returns why it is refused, or
    None. taken: (page, run) -> character ranges of the additions before it, which a later one may not overlap."""
    from review import addform

    v = a.get('value') if isinstance(a.get('value'), dict) else {}
    if search is None:
        return "the PDF's text can't be searched here"
    lang = str(v.get('lang') or '').strip()
    custom = False
    if not langtag.valid_part(lang):
        c = langtag.custom(lang)
        if not c:
            return 'not a language tag the PDF can take'
        lang, custom = c, not langtag.valid_part(c)
    form = addform.norm(a.get('target'))
    res = search.find(form)
    lp0 = wo.get('language_parts') or {}
    # review 11 L3: forms left untagged as decided block nothing
    released = (
        {
            f.get('key')
            for f in (lp0.get('forms') or [])
            if isinstance(f, dict) and f.get('key') and not f.get('tag') and not f.get('current')
        }
        if langreq.has_forms(lp0)
        else set()
    )
    rows, why = addform.chosen(res, v, taken=taken, released=released)
    if why:
        return why
    segs = [(r[0], m, x, y) for r in rows for m, x, y in ([[r[1], r[2], r[3]]] if isinstance(r[1], int) else r[1])]
    if any(x <= y_ and x_ <= y for pg_, m, x, y in segs for x_, y_ in taken[(pg_, m)]):
        return 'overlaps another added word form'
    lp = wo.get('language_parts')
    if langreq.has_forms(lp):  # review 09 M1: against the work order as decided, so a form a person
        fs_ = lp.get('forms') or []  # tagged after the search ("Change Language") still blocks it
        for pg_, sg_, fi_ in langreq.rows(lp):
            f_ = fs_[fi_] if 0 <= fi_ < len(fs_) else {}
            if not f_.get('tag') or f_.get('decided') == 'added':
                continue
            if any(pg_ == p2 and m == m2 and x <= b2 and a2 <= y for p2, m, x, y in segs for m2, a2, b2 in sg_):
                return f'overlaps the word form "{f_.get("form")}", which ' + (
                    'you tagged' if f_.get('decided') == 'changed' else 'is tagged'
                )
    if lp is None:
        lp = wo['language_parts'] = {'version': 2, 'forms': [], 'parts': []}
    elif not langreq.has_forms(lp):
        return "this run's language tags are in an older form"
    for pg_, m, x, y in segs:
        taken[(pg_, m)].append((x, y))
    fi = len(lp['forms'])
    lp['forms'].append(
        {
            'key': f'added|{form}',
            'form': form,
            'group': 'added',
            'class': ['added'],
            'lang': lang,
            'tag': True,
            'places': len(rows),
            'decided': 'added',
            'added': {'by': (reviewer or '').strip() or None, 'on': v.get('added_on')},
            **({'custom': True} if custom else {}),
            **({'note': a['note']} if a.get('note') else {}),
            **tag,
        }
    )
    for r in rows:
        if isinstance(r[1], int):
            lp['parts'].append([r[0], r[1], r[2], r[3], fi])
        else:
            lp['parts'].append([r[0], r[1], fi] + ([r[2]] if len(r) > 2 else []))
            lp['version'] = 3
    return None


# the review page's group-approval buttons (round 34: one Undo each)
BULK_ACTS = ('bulk', 'readings', 'printed_reading', 'pidgin')


def bulk_undo_record(x: Any) -> dict | None:
    """Round 34 (Patrick): the review page's record of each group approval's last use, {language: {button: [row ids]}},
    kept in the session's draft so its "Undo (N)" survives a reload. Only what has that shape is kept (the four buttons,
    row ids as text, sizes bounded); anything else is dropped, so a draft without it loads with no Undo."""
    if not isinstance(x, dict):
        return None
    out = {}
    for g, acts in list(x.items())[:200]:
        if not isinstance(g, str) or len(g) > 200 or not isinstance(acts, dict):
            continue
        a = {
            k: [i for i in v if isinstance(i, str) and len(i) <= 400][:50000]
            for k, v in acts.items()
            if k in BULK_ACTS and isinstance(v, list)
        }
        a = {k: v for k, v in a.items() if v}
        if a:
            out[g] = a
    return out or None


def two_windows_record(x: Any) -> dict | None:
    """The open differences between two windows of one review, {'open': [{key, now}]}, kept with the draft so that every window shows them and
    "Finish review" waits for them: key, the piece of the review that was decided differently (review/page.html twParts); now, the choice that is not saved
    (None: taken away). None when none is open; a draft from before this was added has none."""
    rows = x.get('open') if isinstance(x, dict) else None
    out = (
        [
            {'key': o['key'], 'now': o.get('now')}
            for o in rows
            if isinstance(o, dict) and isinstance(o.get('key'), str) and o['key']
        ]
        if isinstance(rows, list)
        else []
    )
    return {'open': out} if out else None
