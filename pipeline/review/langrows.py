"""review/langrows.py: the "Languages" section: its folds, their rows, and the counts the record keeps of them.

language_summary(items)               the folds, for the page's first load
language_rows(items, group, start)    one page of a fold's rows
language_review(items, decisions)     the section's decisions, counted for the record
held_back_info(R), no_reading_info(R) the word forms the language step did not send, and those the AI could not read
"""

import collections, os, re
from collections.abc import Callable, Collection
from typing import Any

from lib import langrecord, langreq, langtag
from review.basics import LANG_KIND, load
from review.choices import GROUP_BUTTONS, _status, group_button


LANG_UNTAGGED, LANG_EXISTING = 'Left Untagged by the AI', 'Existing Language Tags'
LANG_PIDGIN = 'Described as Pidgin but Left Untagged'  # #227 (291): optional, a decision only once a person makes one
# #215: words only a person's correction of the OCR text holds (no AI answer)
LANG_CORRECTED = 'Found in OCR Corrections'
LANG_PAGE = 25  # rows the review page asks for at a time (Patrick, round 12: 25)


def lang_group(it: dict) -> str:
    """The fold a language row sits in on the review page: its language's name, or one of the two folds for rows the AI
    left untagged and for the PDF's own tags."""
    c = it.get('context') or {}
    if c.get('current') is not None or c.get('group') == 'existing':
        return LANG_EXISTING
    if c.get('found_in') == FOUND_IN:
        return LANG_CORRECTED
    if c.get('suggest'):
        return LANG_PIDGIN
    if it.get('ai') is None:
        return LANG_UNTAGGED
    return langtag.name(it['ai']) or 'Another Language'


def lang_written(it: dict) -> str | None:
    """The value a row writes into the PDF as it stands (review 12, C; Patrick, 2026-11-13: shown in the "Languages" section
    only): the AI's tag as checked (langtag.valid_part keeps it in its shortest form); for the PDF's own tag kept, what
    apply.py leaves: on an element, fix_lang_values's tidied value (langtag.kept_value, worked out on the word form's text),
    in the marks alone, the value as written; both values when its places differ. None when nothing is written."""
    c = it.get('context') or {}
    cur = c.get('current')
    if not cur:
        return it.get('ai') or c.get('suggest')
    el, raw = langtag.kept_value(cur, it.get('label') or ''), str(cur)
    # no `carried` (made before it): on an element
    vals = {'marks': [raw], 'mixed': [el, raw]}.get(c.get('carried'), [el])
    return ', '.join(dict.fromkeys(vals))


def language_summary(items: list[dict], older: Collection[str] = ()) -> dict[str, Any]:
    """The Languages section's folds, for the page's first load (the rows themselves come by language_rows). `code`: the
    one value the fold's rows write, when they all write the same (review 12, C), else None. `reading_ids`: the fold's
    rows that "Approve forms with matching readings" may approve (#124), whether their rows are loaded or not. `ids`:
    every row of the fold, in the order the pages show them, so the fold's "not reviewed" count covers the whole language
    while one page of LANG_PAGE rows is loaded (review 31, Patrick's pages). `page`: LANG_PAGE. #227 (291): `optional` marks
    the fold of words described as Pidgin, which stands where Pidgin's own fold does and is in no count of what is left to
    review (`total`); `pidgin_ids`: its rows the group button may approve."""
    g = collections.OrderedDict()
    codes = collections.defaultdict(set)
    for it in items:
        if it.get('kind') != LANG_KIND:
            continue
        k = lang_group(it)
        x = g.setdefault(
            k,
            {
                'group': k,
                'count': 0,
                'bulk': 0,
                'places': 0,
                'ids': [],
                'reading_ids': [],
                'rule_ids': [],
                'pidgin_ids': [],
                'tally': [],
            },
        )
        c = it.get('context') or {}
        x['count'] += 1
        x['bulk'] += bool(c.get('bulk'))
        x['places'] += c.get('places') or 0
        # round 43, review 27 N1: each row's places a tag can reach, for the fixed heading
        x['tally'].append(c.get('ptag', c.get('places') or 0))
        x['ids'].append(it['id'])  # review 31 (pages): the fold counts the whole language
        if c.get('reading_bulk'):
            x['reading_ids'].append(it['id'])  # #124: every qualifying row of the fold, loaded or not
        if c.get('rule_bulk'):
            x['rule_ids'].append(it['id'])  # #132: the rows the reading rule decided
        if c.get('pidgin_bulk'):
            x['pidgin_ids'].append(it['id'])  # #227 (291)
        if c.get('suggest'):
            x['optional'] = True
        codes[k].add(lang_written(it))
    for k, x in g.items():
        x['code'] = next(iter(codes[k])) if len(codes[k]) == 1 and k != LANG_UNTAGGED else None
    order = sorted(
        g.values(),
        key=lambda x: (
            x['group'] in (LANG_UNTAGGED, LANG_EXISTING, LANG_CORRECTED),
            langtag.name('hwc') + '\uffff' if x['group'] == LANG_PIDGIN else x['group'],
        ),
    )
    names = sorted({(code, name) for code, name in langtag.NAMES.items() if code != 'qaa'}, key=lambda x: x[1])
    return {
        'groups': order,
        'total': sum(x['count'] for x in order if not x.get('optional')),
        'names': [{'code': c, 'name': n} for c, n in names],
        'page': LANG_PAGE,
        'code_conflicts': code_conflicts(items, older),
        'publisher_tags': code_conflicts(items, older, 'publisher_tag'),
    }


def add_suggested(data: dict, ai: dict | None, digest: dict, contexts: dict) -> bool:
    """#227 (291): a review prepared before the optional Pidgin fold existed gets its rows when it is opened. True when any was added."""
    lp = (ai or {}).get('language_parts')
    if not langreq.has_forms(lp):
        return False
    # looked up when called, so a replaced core.build_items is the one that runs
    from review import core

    have = {it['id'] for it in data['items']}
    new = [
        it
        for it in core.build_items({'language_parts': lp}, digest, contexts=contexts)
        if (it.get('context') or {}).get('suggest') and it['id'] not in have
    ]
    data['items'].extend(new)
    return bool(new)


def code_conflicts(items: list[dict], older: Collection[str] = (), key: str = 'code_conflict') -> list[dict]:
    """#227: the groups of word forms whose language code their explanations contradict, for the box above the folds: every
    form with its pages and explanation, none left out. older: language_older's form keys. key 'publisher_tag': the groups of publisher_tags()."""
    g = collections.OrderedDict()
    for it in items:
        c = it.get('context') or {}
        if it.get('kind') != LANG_KIND or not c.get(key):
            continue
        x = g.setdefault(c[key]['lang'], {**c[key], 'rows': []})
        x['rows'].append(
            {
                'id': it['id'],
                'form': it['label'],
                'pages': c.get('page_list') or [],
                'places': c.get('places'),
                'evidence': c.get('evidence'),
                **({'older': True} if c.get('form_key') in older else {}),
            }
        )
    return list(g.values())


def language_contexts(R: str) -> dict[str, Any]:
    """{form key: the words around its first place}: the language step's own file while the run waits for review, else the
    copy report.py keeps beside the digest. {} when neither is there (the rows then show no sentence)."""
    if os.path.exists(os.path.join(R, langrecord.FILE)):
        return langrecord.record(R).get('contexts') or {}
    x = load(os.path.join(R, 'reviews', '_audit', 'language_contexts.json'))
    return x if isinstance(x, dict) else {}


NEAR = 200  # characters on each side of a place: at 100 a word in a list of another people's forms was missed, at 300 whole word lists fell under one mention


def pidgin_contexts(R: str, pdf: str, lp: dict | None) -> dict[str, Any]:
    """#227 (291r): language_contexts() with the words around every place of the words the optional Pidgin fold calls clear. That file holds the first
    place only, and a later one may speak of another people's pidgin. A page that can't be read adds nothing."""
    # looked up when called, so a replaced core.language_contexts is the one that runs
    from review import core

    ctx = core.language_contexts(R) or core.language_contexts(os.path.dirname(os.path.normpath(R)))
    forms = (lp or {}).get('forms') if langreq.has_forms(lp) else None
    clear = (
        {i for i, x in langtag.pidgin_left(forms, ctx, set(langreq.to_decide(forms))).items() if x['clear']}
        if forms
        else ()
    )
    if not clear or not pdf or not os.path.isfile(pdf):
        return ctx
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    pages = collections.defaultdict(set)
    out = dict(ctx)
    for page, _, i in langreq.rows(lp):
        if i in clear:
            pages[page].add(i)
    doc = pdfium.PdfDocument(pdf)
    try:
        for page, some in sorted(pages.items()):
            try:
                t = re.sub(r'\s+', ' ', doc[page - 1].get_textpage().get_text_range())
            except Exception:
                continue
            for i in sorted(some):
                f = forms[i]
                near = [
                    t[max(0, m.start() - NEAR) : m.end() + NEAR]
                    for m in re.finditer(r'(?<!\w)' + re.escape(f['form']) + r'(?!\w)', t)
                ]
                if near:
                    out[f['key']] = ' … '.join([out.get(f['key']) or '', *near])
    finally:
        doc.close()
    return out


def language_refused(R: str) -> dict[str, str]:
    """{form key: the language tag the AI answered that is not in the pipeline's list, or names a group} (Patrick, 6f), from the language
    step's own record of dropped answers (code 'tag'). {} when there is none."""
    out = {}
    for e in langrecord.record(R).get('dropped') or []:
        if e.get('code') == 'tag' and e.get('key') and isinstance(e.get('lang'), str):
            out.setdefault(e['key'], e['lang'])
    return out


def language_older(R: str) -> set[str]:
    """The form keys that keep an earlier try's answer, the last request having brought none (#227): from the language step's own
    record while the run waits for review, else from record.json."""
    from lib import aistatus

    return set(
        aistatus.older_used(langrecord.record(R) or (load(os.path.join(R, 'record.json')) or {}).get('language_run'))
    )


def form_italics(lp: dict | None, key: str, search: Any) -> dict[str, bool] | None:
    """Round 30 (Patrick): {'all': every place of the word form printed in italics, 'first': its first place is}, read from
    the PDF by the review server's search (row_italic: the finder's rule on the characters' fonts); None when no place can
    be read. Visual only: the page sets the row's title and its context line's pill in italics accordingly."""
    if search is None or not langreq.has_forms(lp):
        return None
    forms = lp.get('forms') or []
    fi = next((i for i, f in enumerate(forms) if isinstance(f, dict) and (f.get('key') or f'form{i}') == key), None)
    if fi is None:
        return None
    v = [x for x in (search.row_italic(pg, segs) for pg, segs, i in langreq.rows(lp) if i == fi) if x is not None]
    if not v:
        return None
    first = v[0]
    return {'all': first if all(x == first for x in v) else False, 'first': first}


def language_rows(
    items: list[dict],
    group: str,
    start: int = 0,
    n: int = LANG_PAGE,
    contexts: dict | None = None,
    refused: dict[str, str] | None = None,
    italic_of: Callable[[str], dict | None] | None = None,
    older: Collection[str] = (),
) -> dict[str, Any]:
    """One page of a fold's rows: what the review page shows per word form. italic_of(form key) -> form_italics' answer
    (round 30), or None. older: language_older's form keys (#227)."""
    rows = [it for it in items if it.get('kind') == LANG_KIND and lang_group(it) == group]
    out = []
    for it in rows[start : start + n]:
        c = it.get('context') or {}
        ital = (italic_of(c.get('form_key')) if italic_of and c.get('form_key') else None) or {}
        rd = c.get('reading') if isinstance(c.get('reading'), dict) else None
        out.append(
            {
                'id': it['id'],
                'form': it['label'],
                'ai': it['ai'],
                'lang_name': c.get('lang_name'),
                'confidence': c.get('confidence'),
                'evidence': c.get('evidence'),
                'why': c.get('why'),
                'current': c.get('current'),
                'places': c.get('places'),
                'pages': c.get('page_list'),
                'form_key': c.get('form_key'),
                **({'untag': c['untag']} if c.get('untag') else {}),
                'ptag': c.get('ptag', c.get('places')),  # review 25
                **({'joined': c['joined']} if c.get('joined') else {}),
                **({'part': c['part']} if c.get('part') else {}),  # review 27
                **(
                    {
                        'refused_lang': (refused or {})[c.get('form_key')],
                        'refused_name': langtag.name((refused or {})[c.get('form_key')]),
                    }
                    if c.get('no_answer') == 'tag' and c.get('form_key') in (refused or {})
                    else {}
                ),
                'snippet': c.get('snippet') or (contexts or {}).get(c.get('form_key')),
                **({'italic_all': ital['all']} if ital.get('all') else {}),
                **({'italic_first': ital['first']} if ital.get('first') else {}),
                'bulk': bool(c.get('bulk')),
                'needs_person': bool(c.get('needs_person')),
                'written': lang_written(it),
                'guess': c.get('guess'),
                'guess_name': langtag.name(c['guess']) if c.get('guess') else None,
                'rule': c.get('rule'),
                'reading_bulk': bool(c.get('reading_bulk')),
                'rule_bulk': bool(c.get('rule_bulk')),
                'no_answer': c.get('no_answer'),
                'latin_list': bool(c.get('latin_list')),
                'latin_phrase': c.get('latin_phrase'),  # proposal 14: shown, never decided
                **({k: c[k] for k in ('code_conflict', 'publisher_tag') if c.get(k)}),  # #227
                # #227 (291)
                **({k: c[k] for k in ('suggest', 'suggest_name', 'pidgin_why', 'pidgin_bulk') if c.get(k)}),
                **({'older': True} if c.get('form_key') in older else {}),  # #227
                # #215
                **(
                    {'found_in': c['found_in'], 'corrected_pages': c.get('corrected_pages') or []}
                    if c.get('found_in')
                    else {}
                ),
                **(
                    {
                        'reading': {
                            'text': rd.get('text'),
                            'lang': rd.get('lang'),
                            'langs': rd.get('langs') or [],
                            'names': [langtag.name(x) or x for x in rd.get('langs') or []],
                            'with': rd.get('with'),
                            'places': rd.get('places'),
                        }
                    }
                    if rd
                    else {}
                ),
                **current_words(c.get('current')),
            }
        )
    return {'group': group, 'start': start, 'total': len(rows), 'rows': out}


def current_words(cur: str | None) -> dict[str, str | None]:
    """A publisher's /Lang value as staff read it (review 08, L4, M4): the language's name; the value as written too when it
    is a name rather than a code ("Hawaii"); a value that is neither is marked so. {} when there is none."""
    if not cur:
        return {}
    code = langtag.norm(cur)
    if code:
        return {
            'current_name': langtag.name(langtag.shortest(code)) or langtag.name(code) or cur,
            'current_written': None,
        }
    code = langtag.from_name(cur)
    if code:
        return {'current_name': langtag.name(code) or code, 'current_written': str(cur).strip()}
    return {'current_name': None, 'current_written': str(cur).strip()}


# #215 part 2: words only a person's correction of the OCR text holds, as rows of the "Languages" section. They are found
# when the correction is saved (and when the review page opens), by the finder on that page with the correction
# (lib/langcands.corrected_words: the pairing apply.py writes), never from the review's OCR text, which can't hold them.
# They are not saved anywhere of their own: the corrections are (the intake), and the rows are found from them again.
FOUND_IN = 'correction'


def _language_run(R: str, run_dir: str) -> dict[str, Any]:
    return langrecord.record(R) or langrecord.record(run_dir)


RECORD_LOST = (
    "A part of the saved record of the AI's language suggestions is damaged. The suggestions themselves are kept and can be reviewed here. The text around "
    "some word forms may be missing, and so may the lists of the word forms that weren't sent to the AI, that it gave no reading for, or that were left out. "
    'To see where a word form is in the PDF, open its "Places". To give a language to a word that isn\'t listed here, select "Add a word form".'
)


def record_info(R: str, run_dir: str) -> dict[str, Any]:
    """What the Languages section shows from the language step's record, and that a part of it can't be read."""
    return {
        'held_back': held_back_info(R, run_dir),
        'no_reading': no_reading_info(R, run_dir),
        'record_lost': RECORD_LOST if langrecord.lost(run_dir) else None,
    }


def held_back_info(R: str, run_dir: str | None = None) -> dict[str, Any] | None:
    """#159: the word forms the language step held back, for the review page: from language_run.json while the run waits for
    its first review, else from record.json's language_status (a "Review again": the tidy removed language_run.json;
    review 29 L5). {count, sha, why, limit, by_kind: [[plain kind, n]], forms: [[plain kind, [forms]]], sentence, accepted}
    or None. `accepted` is the earlier session's acceptance when it names the same forms (count and hash, review 29 L2)."""
    from lib import aistatus as AS, langreq as LQ, glance as G

    run_dir = run_dir or R
    lr = _language_run(R, run_dir)
    rec = load(os.path.join(run_dir, 'record.json')) or {}
    hb = langrecord.held_back(lr)
    if hb:
        est = lr.get('estimate') or {}
        hb['total'] = (est.get('forms') or 0) - (est.get('local') or 0)
    else:
        hb = (
            ((rec.get('language_status') or {}).get('held_back'))
            if isinstance(rec.get('language_status'), dict)
            else None
        )
        if not hb:
            return None
        hb = dict(hb)
    est = {
        'held_back': hb['count'],
        'forms': hb.get('total') or 0,
        'held_back_why': hb.get('why'),
        'held_back_limit': hb.get('limit') or {},
    }
    kinds = list((hb.get('by_kind') or {}).items())
    acc = ((rec.get('language_review') or {}).get('held_back_accepted')) or {}
    return {
        'count': hb['count'],
        'sha': hb.get('sha'),
        'why': hb.get('why'),
        'limit': hb.get('limit'),
        # review 31 L3: lines of their own, in sentence case
        'by_kind': [[(lambda w: w[:1].upper() + w[1:])(str(LQ.KIND_WORDS.get(k, k))), n] for k, n in kinds],
        'forms': hb.get('forms') or [],
        'sentence': AS.held_back_words(est, after=True) or '',
        'reason': G.held_back_reason(hb),  # review 31 L3: after the run, in the past tense
        'accepted': acc
        if acc.get('by') and acc.get('count') == hb['count'] and acc.get('sha') == hb.get('sha')
        else None,
    }


def no_reading_info(R: str, run_dir: str | None = None) -> dict[str, Any] | None:
    """#227: the word forms lost because the AI gave no usable reading of an OCR word (language_run.json while the run waits
    for its first review, else record.json language_status.no_reading), every one, for the review page's list, with 'said',
    what happened in words; or None."""
    run_dir = run_dir or R
    nr = _language_run(R, run_dir).get('no_reading')
    if not nr:
        st = (load(os.path.join(run_dir, 'record.json')) or {}).get('language_status')
        nr = st.get('no_reading') if isinstance(st, dict) else None
    from lib import langfilter

    return {**nr, 'said': langfilter.no_reading_said(nr)} if isinstance(nr, dict) and nr.get('count') else None


def language_review(items: list[dict], decisions: dict[str, dict] | None) -> dict[str, Any] | None:
    """The Languages section's decisions, counted for the record (record language_review; lib/glance.py's Language Tags
    line reads it): every word form a person had to decide, how many were tagged, left untagged or changed, how many in a
    group approval (and by which button, #124), how many the reading rule had decided (#123), and how many were left
    without a decision. None when the work order has no language rows. #227 (291): `pidgin` counts the optional fold's
    decisions on their own, once there are any."""
    ls = [it for it in items if it.get('kind') == LANG_KIND and not (it.get('context') or {}).get('suggest')]
    if not ls:
        return None
    pid = collections.Counter(
        _status(it, decisions.get(it['id']))
        for it in items
        if it.get('kind') == LANG_KIND and (it.get('context') or {}).get('suggest')
    )
    pid = {k: pid[k] for k in ('approved', 'changed', 'rejected') if pid[k]}
    c = collections.Counter(_status(it, decisions.get(it['id'])) for it in ls)
    grp = collections.Counter(
        group_button(decisions.get(it['id']))
        for it in ls
        if group_button(decisions.get(it['id'])) and _status(it, decisions.get(it['id'])) == 'approved'
    )
    # #227
    cc = collections.Counter(
        _status(it, d) for it in ls for d in [decisions.get(it['id'])] if group_button(d) == 'code_conflict'
    )
    pt = collections.Counter(
        _status(it, d) for it in ls for d in [decisions.get(it['id'])] if group_button(d) == 'publisher_tag'
    )
    return {
        'forms': len(ls),
        'approved': c['approved'],
        'changed': c['changed'],
        'rejected': c['rejected'],
        **(
            {'code_conflict': {'changed': cc['changed'], 'kept': cc['approved']}}
            if cc['changed'] or cc['approved']
            else {}
        ),
        **(
            {'publisher_tag': {'removed': pt['rejected'], 'kept': pt['approved']}}
            if pt['rejected'] or pt['approved']
            else {}
        ),
        'not_reviewed': c['accepted_unreviewed'] + c['seen'],
        'bulk': sum(grp.values()),
        'bulk_by': {b: grp[b] for b in GROUP_BUTTONS},
        'local': sum(1 for it in ls if (it.get('context') or {}).get('rule')),
        **({'pidgin': pid} if pid else {}),
    }
