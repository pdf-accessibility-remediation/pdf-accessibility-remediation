"""apply_language.py: language tags (#118): which runs get which language, and which places are refused, with the reason.

op_language(run, spec)           the step: whole runs are tagged here, parts of runs wait for lib/apply_langpass.py
plan_phrase(run, …)              a place that covers several runs
fallback_groups(…), run_fallbacks(run, …)    a grown place that was refused, piece by piece (#172)
fix_lang_values(run)             languages the PDF has already, written the way PDF/UA wants
"""

import collections, re

import pikepdf

from lib import langjoin, langreq, langtag, scripts
from lib.apply_forms import _page_forms, elem_of, index_set, run_at, run_spoken, stream_key
from lib.apply_ocr import run_text_now, text_now
from lib.apply_parts import alt_goes
from lib.apply_run import PG, ApplyRun, ok, reject, rule_fix
from lib.apply_text import elem_gaptext, misfit, run_chars
from lib.apply_tree import (
    S,
    all_elems,
    is_elem,
    kid_key,
    kids,
    mapped,
    mc_entry_index,
    mc_text,
    mcr,
    new_elem,
    own_runs,
    pt_set,
    reindex,
    set_kids,
    skey,
    tree_set,
)


def setup(run: ApplyRun) -> None:
    # #118 (language tagging): a tag on a whole run is written here (structure only); a tag on part of a run waits for
    # fix_language_parts, after fix_paths, which makes every content edit in one late pass: the splits, and removing the /Lang
    # that most born-digital books put inside every run's marks ('en-US'), which would override the tag (review 02, H1).
    run._LANG_WHOLE = []  # (page, mcid): runs tagged whole, whose marks lose their /Lang
    run._LANG_SPLITS = collections.defaultdict(list)  # (page, mcid) -> parts to split out of that run
    run._LANG_DROP = []  # (page, mcid): runs whose marks lose a publisher's /Lang a person removed
    run._LANG_PHRASES = []  # #150, #161: places across several runs, planned in op_language, written only in
    # fix_language_parts' last step, after their group passed every check (review 04 H3a)
    run.LANG = run.log['language_parts'] = {
        'record': 2,  # review 25: every refusal with its word form (key, pid) or source, no limit; spans' source
        'spans': [],
        'whole': 0,
        'split': 0,
        'refused': collections.Counter(),
        'refused_places': [],
        'retried_pages': [],
        'restored_pages': [],
        'marks_lang_removed': 0,
    }
    run._LANG_UNDO = {}  # (page, mcid) -> how tag_run's tag over that whole run is taken back (review 09, L3)
    run._LANG_UNSET = []  # (page, mcid, element or None, value, 'remove' or 'kept'): remove_existing's decisions
    # review 27 L1: (page, mcid) -> word form places inside a fixed rule's run, until it is tagged
    run._RULE_HELD = collections.defaultdict(list)
    run._CODE_ASKED = {}
    # #170: the finder's own rule for a letters-only child tag (lib/langjoin); rebuilt in op_language
    run.CHILD_RULE = langjoin.ChildRule(run.pdf)
    # #172: a grown place (title growth joined words across runs) that apply.py refuses is not lost whole: it is split at its
    # "word" breaks (the finder's `breaks`, review 02 M6) and each group goes on as a place of its own, one run through the
    # single-run path (language_parts: its own rules still refuse what applies to a piece), several joined inside a word all
    # or nothing. A word joined across runs ("inside") is never split. An old row without breaks has no fallback.
    run.FB = {'parts': [], 'phrases': [], 'late': [], 'ctx': None, 'second': False}


def lang_refuse(run: ApplyRun, pno, m, why, part=None, source=None):
    """A language tag not placed. Every place is recorded (review 25 B: no limit), with its word form's key and place id
    (langreq.expand's `key`, `pid`) when it comes from one, else its source (review 25 C): 'rule' (kana or hangul, the fixed
    rule), 'explicit' (a v10 run), 'removal' (a publisher's tag a person removed or kept), 'other'."""
    run.LANG['refused'][why] += 1
    part = part or {}
    # review 27 A: one of a place's pieces
    run.LANG['refused_places'].append(
        {
            'page': pno,
            'mcid': m,
            'why': why,
            **(
                {
                    'text': part.get('text') if part.get('text') is not None else part.get('form'),
                    'lang': part.get('lang'),
                }
                if part
                else {}
            ),  # review 27 E
            **(
                {'key': part['key'], 'pid': part.get('pid')}
                if part.get('key')
                else {'source': part.get('source') or source or 'other'}
            ),
            **({'piece': part['piece'], 'pieces': part['pieces']} if part.get('pieces') else {}),
        }
    )


def run_refusal(run: ApplyRun, pno, m):
    """Why the fixed rule's run (pno, m) was not tagged: its own refusal's reason, else 'this text is not in the tag tree'
    (the one path that rejects without a refusal)."""
    return next(
        (
            x['why']
            for x in reversed(run.LANG['refused_places'])
            if x['page'] == pno and x['mcid'] == m and x.get('source') in ('rule', 'explicit')
        ),
        'this text is not in the tag tree',
    )


def rule_held_refused(run: ApplyRun, pno, m, why, held=None):
    """The fixed rule's run (pno, m) was not tagged: the word form places (or #172's pieces) it would have held are refused
    with its reason."""
    for x in held if held is not None else run._RULE_HELD.pop((pno, m), []):
        lang_refuse(
            run,
            pno,
            m,
            why,
            {
                'text': x.get('text'),
                'lang': x.get('form_lang'),
                'key': x.get('key'),
                'pid': x.get('pid'),
                **({'piece': x['piece'], 'pieces': x['pieces']} if x.get('pieces') else {}),
            },
        )


def rule_held_done(run: ApplyRun, pno, m):
    """After the page's rule loop tagged or refused the run (pno, m): its held places are the rule's, or refused."""
    if (pno, m) not in run._RULE_HELD:
        return
    if (pno, m) in run._LANG_WHOLE:
        run.LANG.setdefault('local_rule_places', []).extend(run._RULE_HELD.pop((pno, m)))
    else:
        rule_held_refused(run, pno, m, run_refusal(run, pno, m))


def unspoken_owner(run: ApplyRun, o):
    """Why a tag under this element would never be heard: it or an ancestor has its own spoken text or alt text, or is a
    Figure or Formula (review 02, M9.3). None when a tag there is read. A link's alt text that goes at the end of the run counts as gone."""
    n = o
    for _ in range(200):
        if n is None or not is_elem(run, n):
            return None
        if '/ActualText' in n or '/Alt' in n and not alt_goes(run, n):
            return 'under an element with its own spoken or alt text'
        if mapped(run, S(n)) in ('Figure', 'Formula'):
            return f'inside a {mapped(run, S(n))}'
        n = run.parent_of.get(n.objgen)
    return None


def whole_part(run: ApplyRun, pno, m, lang, text=None):
    """A refused whole-run tag as review.md lists it (its words and language), like a refused part."""
    return {'text': text if text is not None else ''.join(c['text'] for c in run_chars(run, pno, m)), 'lang': lang}


def whole_tag_line(kind: str, lang: str) -> str:
    """The line of log['applied'] that counts a tag_run() tag, when it is written and when it is taken back. kind: as in _LANG_UNDO."""
    return f'language: {lang} on existing Span' if kind == 'lang' else f'language: {lang} Span'


def tag_run(run: ApplyRun, pno, m, lang, text=None, part=None, source=None):
    if (pno, m) not in run._STREAM:  # every caller resolves the run first; a direct call resolves it here (#165)
        o, f, why = run_at(run, pno, m, len(run_chars(run, pno, m)))
        if o is None or why:
            reject(run, f'lang {PG(run, pno)} m{m}', why or 'run not in tree')
            return
    o, f = elem_of(run, pno, m), run._STREAM[(pno, m)]
    if o is None:
        reject(run, f'lang {PG(run, pno)} m{m}', 'run not in tree')
        return
    why = unspoken_owner(run, o)
    # review 25 C
    who = {'key': part['key'], 'pid': part.get('pid')} if part and part.get('key') else {'source': source or 'other'}
    if why:
        reject(run, f'lang {PG(run, pno)} m{m}', why)
        lang_refuse(run, pno, m, why, {**whole_part(run, pno, m, lang, text), **who})
        return
    if S(o) == 'Span' and len(kids(run, o)) == 1:
        run._LANG_UNDO[(pno, m)] = ('lang', o, str(o.Lang) if '/Lang' in o else None, f)
        o.Lang = pikepdf.String(lang)
        ok(run, whole_tag_line('lang', lang))
    else:
        i = mc_entry_index(run, o, pno, m, stream_key(f))
        if i is None:
            reject(run, f'lang {PG(run, pno)} m{m}', 'entry not found')
            return
        ks = kids(run, o)
        old = ks[i]
        if f is None:
            sp = new_elem(
                run,
                'Span',
                o,
                [m if isinstance(ks[i], int) else ks[i]],
                pg=pno if isinstance(ks[i], int) else None,
                Lang=pikepdf.String(lang),
            )
            if isinstance(ks[i], int) and run.eff_pg.get(o.objgen) != pno:
                tree_set(run, sp, '/K', pikepdf.Array([mcr(run, pno, m)]))
        else:  # an /MCR … /Stm kid moves under the Span, which names the page (#165)
            sp = new_elem(run, 'Span', o, [ks[i]], pg=pno, Lang=pikepdf.String(lang))
        ks[i] = sp
        set_kids(run, o, ks)
        pt_set(run, pno, m, sp, f)
        index_set(run, pno, m, sp, f)
        run.eff_pg[sp.objgen] = pno
        # the Span itself: links may since own the run inside it (review 15, L1)
        run._LANG_UNDO[(pno, m)] = ('wrap', o, (old, sp), f)
        ok(run, whole_tag_line('wrap', lang))
    run._LANG_WHOLE.append((pno, m))
    run.LANG['whole'] += 1
    text = text if text is not None else mc_text(run, pno, m)
    if (pno, m) in run._RUN_REWRITTEN:
        text = run_text_now(run, pno, m, text)  # #215: the run as rewritten, which verify reads
    run.LANG['spans'].append(
        {
            'page': pno,
            'mcid': m,
            'lang': lang,
            'text': text,
            'whole': True,
            **who,
            **({'script': part['script']} if part and part.get('script') else {}),
        }
    )


def remove_existing(run: ApplyRun, lp):
    """The PDF's own language tags a person decided on the review page (language_parts version 2: forms with `current`).
    Removed ('remove'): the element that carries that value over the run loses its /Lang, and the run's marks lose theirs
    (in the late pass). Kept ('kept', "Keep the tag", review 08 M5): when an element over the run carries the value, the
    run's marks lose their own /Lang (an en-US in the marks would be read instead of the kept tag, 02 H1); a value carried
    by the marks alone stays as it is. A tag a person changed is tagged anew like any other part (expand)."""
    if not langreq.has_forms(lp):
        return
    forms = lp.get('forms') or []
    for pno, segs, fi in langreq.rows(lp):
        f = forms[fi]
        if not (f.get('current') and f.get('decided') in ('remove', 'kept')):
            continue
        for m, _a, _b in segs:  # an existing tag's place is one run; a row of several is read run by run
            el, _f, why = run_at(run, pno, m)  # its stream: a form run's marks are edited in the form (#165)
            if why == 'this text is not in the tag tree':
                # not drawn in the page's own content: a removal there would do nothing
                if m not in _page_forms(run, pno)['page_mcids']:
                    lang_refuse(
                        run, pno, m, why, {'text': mc_text(run, pno, m), 'lang': f.get('current')}, source='removal'
                    )
                    continue  # (review 11, L2)
                el = None
                run._STREAM[(pno, m)] = None  # marks in the page, as before #165
            elif why:
                lang_refuse(
                    run, pno, m, why, {'text': mc_text(run, pno, m), 'lang': f.get('current')}, source='removal'
                )
                continue
            carrier = None
            for _ in range(8):
                if el is None or not is_elem(run, el):
                    break
                if '/Lang' in el and str(el.Lang).strip() == str(f['current']).strip():
                    carrier = el
                    break
                el = run.parent_of.get(el.objgen)
            if f['decided'] == 'kept':
                if carrier is not None:
                    run._LANG_DROP.append((pno, m))
                    run.LANG['existing_kept'] = run.LANG.get('existing_kept', 0) + 1
                    run._LANG_UNSET.append((pno, m, None, str(f['current']), 'kept'))
                continue
            run._LANG_UNSET.append(
                (pno, m, carrier, str(carrier.Lang) if carrier is not None else str(f['current']), 'remove')
            )
            if carrier is not None:
                del carrier['/Lang']
                ok(run, 'language: a tag in the PDF removed')
            run._LANG_DROP.append((pno, m))
            run.LANG['existing_removed'] = run.LANG.get('existing_removed', 0) + 1


def language_parts(run: ApplyRun, parts):
    """The language step's tags (workorder.json `language_parts`, checked by workorder_check.check_language_parts): a
    place that covers its whole run (no letter or digit outside it) is tagged as a run; any other is queued for a split.
    Returns the (page, mcid) runs the parts covered, so the CJK rules below leave them alone."""
    done = set()
    for p in parts:
        pno, m, f, l, lang = p['page'], p['mcid'], p['first'], p['last'], p['lang']
        if not (1 <= pno <= len(run.pages)):
            lang_refuse(run, pno, m, 'page not in the book', p)
            continue
        cs = run_chars(run, pno, m)
        if l >= len(cs):
            lang_refuse(run, pno, m, misfit(run, pno, m), p)
            continue
        # #227: an English date after a title is no part of it
        keep_ = langtag.english_month_end(''.join(c['text'] for c in cs[f : l + 1]), lang)
        if keep_ is not None:
            n_ = 0
            for k in range(f, l + 1):
                n_ += len(cs[k]['text'])
                if n_ >= keep_:
                    break
            run.LANG.setdefault('month_ends', []).append(
                {
                    'page': pno,
                    'mcid': m,
                    'key': p.get('key'),
                    'pid': p.get('pid'),
                    'left_out': ''.join(c['text'] for c in cs[k + 1 : l + 1]),
                }
            )
            l = k
            p = {**p, 'last': l}
        rest = ''.join(c['text'] for k, c in enumerate(cs) if k < f or k > l)
        text = ''.join(c['text'] for c in cs[f : l + 1])
        done.add((pno, m))
        o, _f, why = run_at(run, pno, m, len(cs))  # the page's content or a form's (#165)
        if o is None or why:
            lang_refuse(run, pno, m, why or 'this text is not in the tag tree', p)
            continue
        if not re.search(r'[^\W_]', rest):
            tag_run(run, pno, m, lang, ''.join(c['text'] for c in cs), part=p)
            continue
        why = unspoken_owner(run, o)
        if why:
            lang_refuse(run, pno, m, why, p)
            continue
        if (pno, m) in run._RUN_REWRITTEN and not run._RUN_MAP.get((pno, m)):
            lang_refuse(run, pno, m, 'text rewritten from OCR: whole pieces of text only', p)
            continue  # #215: that run only
        # rotated or vertical text: not covered yet (#118 stress run, sands)
        if any(c.get('upright') is False for c in cs):
            lang_refuse(run, pno, m, 'rotated or vertical text: whole pieces of text only', p)
            continue
        run._LANG_SPLITS[(pno, m)].append({**p, 'text': text, **crossing(run, p)})
    return done


def crossing(run: ApplyRun, p):
    """Whether a place may be cut where the PDF draws it in two text objects (#227): yes ('cross'), unless its language
    code is one its own explanations contradict and no person has decided it. Such a place was never tagged before, so it
    waits ('ask') rather than gain a tag in question; places that need no such cut keep the tag, flagged for a person."""
    if 'of' not in run._CODE_ASKED:
        fs_ = (
            (run.wo.get('language_parts') or {}).get('forms')
            if langreq.has_forms(run.wo.get('language_parts'))
            else None
        )
        run._CODE_ASKED['of'] = {
            (fs_[i].get('key') or f'form{i}') for x in langtag.code_conflicts(fs_) for i in x['forms']
        }
    return {'ask': True} if p.get('key') in run._CODE_ASKED['of'] else {'cross': True}


def fallback_groups(p):
    segs, brk = p['segments'], p.get('breaks') or []
    if 'word' not in brk or len(brk) != len(segs) - 1:
        return None
    groups = [[segs[0]]]
    for i, b in enumerate(brk):
        if b == 'word':
            groups.append([segs[i + 1]])
        else:
            groups[-1].append(segs[i + 1])
    return groups


def queue_fallback(run: ApplyRun, p, why, when):
    """Queues the groups of refused place p; True when it had "word" breaks (and so was not refused whole)."""
    groups = fallback_groups(p)
    if groups is None:
        return False
    explicit, doc_lang, spec = run.FB['ctx']
    pno = p['page']
    kept = []
    n = len(groups)  # review 27 A: each piece names its place (key, pid) and its index of n
    for i, g in enumerate(groups):
        if len(g) == 1:
            m, a, b = g[0]
            t = ''.join(c['text'] for c in run_chars(run, pno, m))
            k = scripts.kind(t)
            what, val = (
                ('tag', explicit[(pno, m)])
                if (pno, m) in explicit
                else (scripts.action(k, t, doc_lang, spec.get('kana_runs')) if k else (None, None))
            )
            if what == 'tag':  # a fixed rule (kana, hangul, an explicit run) tags that run itself
                x_ = {
                    'page': pno,
                    'mcid': m,
                    'key': p.get('key'),
                    'pid': p.get('pid'),
                    'text': p.get('form'),
                    'lang': val,
                    'form_lang': p.get('lang'),
                    'piece': i,
                    'pieces': n,
                }
                if any(
                    sp['page'] == pno
                    and sp['mcid'] == m
                    and sp.get('whole')
                    and sp.get('source') in ('rule', 'explicit')
                    for sp in run.LANG['spans']
                ):
                    run.LANG.setdefault('local_rule_places', []).append(x_)  # its run is tagged already
                elif run.FB['second'] or any(
                    x['page'] == pno and x['mcid'] == m and x.get('source') in ('rule', 'explicit')
                    for x in run.LANG['refused_places']
                ):
                    # review 29 L1: its run was refused: so is the piece
                    rule_held_refused(run, pno, m, run_refusal(run, pno, m), [x_])
                else:
                    run._RULE_HELD[(pno, m)].append(x_)  # the page's rule loop decides its run later: held until then
                continue
            run.FB['parts'].append(
                {k_: v for k_, v in p.items() if k_ not in ('segments', 'breaks')}
                | {'mcid': m, 'first': a, 'last': b, 'fallback': True, 'piece': i, 'pieces': n}
            )
        else:
            run.FB['phrases'].append(
                dict(
                    p,
                    segments=g,
                    breaks=['inside'] * (len(g) - 1),
                    mcid=g[0][0],
                    first=g[0][1],
                    last=g[0][2],
                    piece=i,
                    pieces=n,
                )
            )
        kept.append(len(g))
    run.LANG.setdefault('fallback', []).append(
        {'page': pno, 'text': p.get('form'), 'lang': p.get('lang'), 'why': why, 'when': when, 'groups': kept}
    )
    return True


def plan_phrase(run: ApplyRun, p, explicit, doc_lang, spec):
    """A place across several runs (#150, #161; language_parts version 3), checked before any edit. Nothing is written into
    the tree here (review 04 H3a): the place is recorded in _LANG_PHRASES, its partial first or last segment queued for a
    split flagged with the phrase, and fix_language_parts writes one Span over all of it, or nothing. Refused whole, and
    listed once, when: a run is not in the tree, not drawn in the page, rotated, or on a page rewritten from OCR; a run is
    one a fixed rule tags (kana, hangul, an explicit run: that rule tags it, as without the phrase); the runs have different
    elements, or the element has spoken text; they are not next to each other in its /K (only blank runs between); or
    letters other than the place's sit between its pieces."""
    pno, segs, lang = p['page'], p['segments'], p['lang']
    m0 = segs[0][0]

    def no(why):
        if why != 'page not in the book' and run.FB['ctx'] is not None and queue_fallback(run, p, why, 'planning'):
            return None  # #172
        lang_refuse(
            run,
            pno,
            m0,
            why,
            {
                'text': p.get('form'),
                'lang': lang,
                'key': p.get('key'),
                'pid': p.get('pid'),
                **({'piece': p['piece'], 'pieces': p['pieces']} if p.get('pieces') else {}),
            },
        )
        run.LANG['phrases_refused'] = run.LANG.get('phrases_refused', 0) + 1
        return None

    if not (1 <= pno <= len(run.pages)):
        return no('page not in the book')
    os_, texts, fs_ = [], [], {}
    for n_, (m, a, b) in enumerate(segs):
        cs = run_chars(run, pno, m)
        if b >= len(cs):
            return no(misfit(run, pno, m))
        if (
            (pno, m) in run._RUN_REWRITTEN
            and not run._RUN_MAP.get((pno, m))
            and (
                (n_ == 0 and re.search(r'[^\W_]', ''.join(c['text'] for c in cs[:a])))
                or (n_ == len(segs) - 1 and re.search(r'[^\W_]', ''.join(c['text'] for c in cs[b + 1 :])))
            )
        ):
            return no('text rewritten from OCR: whole pieces of text only')  # #215: only a part of a rewritten run
        if any(c.get('upright') is False for c in cs):
            return no('rotated or vertical text: whole pieces of text only')
        o, f, why = run_at(run, pno, m, len(cs))  # the page's content or a form's (#165)
        if o is None or why:
            return no(why or 'this text is not in the tag tree')
        t = ''.join(c['text'] for c in cs)
        k = scripts.kind(t)
        what = (
            'tag' if (pno, m) in explicit else (scripts.action(k, t, doc_lang, spec.get('kana_runs'))[0] if k else None)
        )
        if what == 'tag':
            return no('text inside it is tagged by a fixed rule')
        os_.append(o)
        texts.append(''.join(c['text'] for c in cs[a : b + 1]))
        fs_[stream_key(f)] = f
    if len(fs_) != 1:
        return no('its words sit in different content streams')
    ((sk, fx),) = fs_.items()
    children = {}  # #170: a letters-only child tag of the place's element is one slot of it
    if len({o_.objgen for o_ in os_}) != 1:

        def slot_owner(o_):
            par = run.parent_of.get(o_.objgen)
            if par is None or run.CHILD_RULE.why(o_):
                return o_
            return par if len(own_runs(run, o_, run.eff_pg.get(o_.objgen))) == len(kids(run, o_)) else o_

        sos = [slot_owner(o_) for o_ in os_]
        if len({x.objgen for x in sos}) != 1:
            return no('its words sit under different tags')
        for (m, _a, _b), o_, so in zip(segs, os_, sos):
            if o_.objgen != so.objgen:
                children.setdefault(o_.objgen, (o_, []))[1].append(m)
        o = sos[0]
        if o.objgen in children:
            return no('its words sit under different tags')
        for og_, (e_, ms_) in children.items():
            rs = [r for r in own_runs(run, e_, run.eff_pg.get(e_.objgen))]
            if sorted(r[2] for r in rs) != sorted(ms_) or any(
                r[0] != pno or r[1] != (None if fx is None else skey(fx)) for r in rs
            ):
                return no('the child tag holds more than this word')
            if not langjoin.letters_only(''.join(c['text'] for m_ in ms_ for c in run_chars(run, pno, m_)).strip()):
                return no('the child tag holds more than letters')
            if any(run_spoken(run, pno, m_, fx) for m_ in ms_):
                return no("the child tag's text has its own spoken text")
    else:
        o = os_[0]
    why = unspoken_owner(run, o)
    if why:
        return no(why)
    ks = kids(run, o)

    def slot_at(m):  # (index in the element's /K, index inside a child or -1)
        for og_, (e_, ms_) in children.items():
            if m in ms_:
                i_ = next((j for j, k in enumerate(ks) if is_elem(run, k) and k.objgen == og_), None)
                return None if i_ is None else (i_, mc_entry_index(run, e_, pno, m, sk))
        i_ = mc_entry_index(run, o, pno, m, sk)
        return None if i_ is None else (i_, -1)

    idx = [slot_at(m) for m, _, _ in segs]
    if None in idx or any(x is None for t in idx for x in t) or any(b_ <= a_ for a_, b_ in zip(idx, idx[1:])):
        return no('its pieces of text are not next to each other in the tag tree')
    blank = []
    info = _page_forms(run, pno) if fx is not None else None
    for (i0, _), (i1, _) in zip(idx, idx[1:]):
        for k in ks[i0 + 1 : i1]:
            kk = kid_key(run, o, k, pno)  # a blank run between the pieces, in the same stream (review 09, R1)
            if kk is None or kk[0] != sk or mc_text(run, pno, kk[1]).strip():
                return no('its pieces of text are not next to each other in the tag tree')
            if info is not None and (kk[1] in info['page_mcids'] or info['sources'][kk[1]] != 1):
                return no("the text's number is used twice on the page")
            blank.append(kk[1])
            run._STREAM[(pno, kk[1])] = fx
    plan, texts = [], []
    in_child = {m for _e, ms_ in children.values() for m in ms_}
    for n_, (m, a, b) in enumerate(segs):
        cs = run_chars(run, pno, m)
        before, after = ''.join(c['text'] for c in cs[:a]), ''.join(c['text'] for c in cs[b + 1 :])
        if (n_ > 0 and before.strip()) or (n_ < len(segs) - 1 and after.strip()):
            return no('other text sits between its pieces')
        # a piece is its whole run when nothing outside it is a letter or digit: the single-run rule (language_parts), so a
        # title ending "isshu." covers its run, period and all, with no split (review 02 §4: teika PDF 216's render refusal)
        whole = not re.search(r'[^\W_]', before) and not re.search(r'[^\W_]', after)
        if m in in_child and not whole:
            return no('the child tag holds more than this word')  # #170: the child is covered whole
        plan.append((m, a, b, whole))
        texts.append(text_now(run, pno, m, *((0, len(cs) - 1) if whole else (a, b))))
    ph = {
        'gid': len(run._LANG_PHRASES),
        'page': pno,
        'owner': o,
        'segs': plan,
        'blank': blank,
        'lang': lang,
        'form': p.get('form'),
        'text': ''.join(texts),
        'stream': sk,
        'fx': fx,
        'place': p,
        'children': {og_: ms_ for og_, (_e, ms_) in children.items()},
    }
    for m, a, b, whole in plan:
        if not whole:
            run._LANG_SPLITS[(pno, m)].append(
                {
                    **{k: v for k, v in p.items() if k != 'segments'},
                    'mcid': m,
                    'first': a,
                    'last': b,
                    **crossing(run, p),
                    'text': ''.join(c['text'] for c in run_chars(run, pno, m)[a : b + 1]),
                    'phrase': ph['gid'],
                }
            )
    run._LANG_PHRASES.append(ph)
    return ph


def run_fallbacks(run: ApplyRun):
    """Plans the queued fallback groups (#172): several runs joined inside a word as one place (never split again), one run
    through language_parts. Returns the (page, MCID) runs they touch."""
    touched = set()
    explicit, doc_lang, spec = run.FB['ctx']
    while run.FB['phrases']:
        ph = plan_phrase(run, run.FB['phrases'].pop(0), explicit, doc_lang, spec)
        if ph:
            touched |= {(ph['page'], m) for m, _, _, _ in ph['segs']} | {(ph['page'], m) for m in ph['blank']}
    parts, run.FB['parts'] = run.FB['parts'], []
    if parts:
        touched |= language_parts(run, parts)
    return touched


def op_language(run: ApplyRun, spec):
    """CJK runs (lib/scripts.py): a run in the document's own language needs no tag (Han-only text in a Chinese, Japanese
    or Korean document; hangul in a Korean one; kana in a Japanese one). Otherwise hangul runs get ko, kana runs the AI's
    kana_runs (ja when it gave none), explicit runs the AI's language; Han-only runs are listed for a person (never
    guessed). Runs on every book (ALWAYS), with or without a `language` key, so no CJK run is left unlisted (3.1.2)."""
    spec = spec or {}
    reindex(run)
    # review 06 S2: built here, so it reads the role map op_rolemap left, not the source's
    run.CHILD_RULE = langjoin.ChildRule(run.pdf)
    explicit = {(r['page'], r['mcid']): r['lang'] for r in spec.get('runs', [])}
    lp_ = run.wo.get('language_parts') if isinstance(run.wo.get('language_parts'), dict) else {}
    fs_ = lp_.get('forms') or [] if langreq.has_forms(lp_) else []
    decided = {(pg_, m_) for pg_, segs_, fi_ in langreq.rows(lp_) if fs_[fi_].get('decided') for m_, _, _ in segs_}
    for k in decided & set(explicit):  # a person's decision on a form wins over a v10 explicit run (review 08, L2)
        explicit.pop(k)
        run.LANG['explicit_overridden'] = run.LANG.get('explicit_overridden', 0) + 1
    doc_lang = str(run.pdf.Root.get('/Lang', ''))  # set by op_document, which runs before this step
    han, counts = [], collections.Counter()
    # The language step's parts (#118). The local rule comes first on the runs they touch (review 06, H1): a run it tags
    # whole today (kana → ja, hangul → ko) is tagged whole again; an AI part in that run with the same language, or one
    # covering the whole run, adds nothing and is dropped; a part in another language stays, split out under the new
    # Span. Han the AI left untagged in a run the local rule defers goes on the deferred list, as without the step.
    by_run = collections.defaultdict(list)
    phrases = []
    for p in langreq.expand(run.wo.get('language_parts')):  # versions 2 and 3: the rows of forms marked to tag
        if p.get('segments'):
            phrases.append(p)  # across several runs (#150, #161): planned below, never through tag_run
        else:
            by_run[(p['page'], p['mcid'])].append(p)
    remove_existing(run, run.wo.get('language_parts'))
    keep, local_tag, local_defer = [], {}, {}
    for (pno, m), ps in by_run.items():
        cs = run_chars(run, pno, m) if 1 <= pno <= len(run.pages) else []
        t = ''.join(c['text'] for c in cs)
        k = scripts.kind(t)
        what, val = scripts.action(k, t, doc_lang, spec.get('kana_runs')) if k else (None, None)
        if (pno, m) in explicit:
            what, val = 'tag', explicit[(pno, m)]
        if what == 'tag':
            local_tag[(pno, m)] = (k, val)
            for p in ps:
                rest = ''.join(c['text'] for i, c in enumerate(cs) if i < p['first'] or i > p['last'])
                if scripts.primary(p['lang']) == scripts.primary(val) or not re.search(r'[^\W_]', rest):
                    run.LANG['dropped_by_local_rule'] = run.LANG.get('dropped_by_local_rule', 0) + 1
                    # recorded once the run is tagged
                    run._RULE_HELD[(pno, m)].append(
                        {
                            'page': pno,
                            'mcid': m,
                            'key': p.get('key'),
                            'pid': p.get('pid'),
                            'text': p.get('form'),  # review 25 D, 27 L1:
                            'lang': val,
                            'form_lang': p.get('lang'),
                        }
                    )
                    continue
                keep.append(p)
        else:
            keep += ps
            if what == 'defer':
                local_defer[(pno, m)] = (k, val, t, ps)
    for (pno, m), (k, val) in sorted(local_tag.items()):
        counts[f'{k or "explicit"}: tag'] += 1
        o_, _f, why = run_at(run, pno, m, len(run_chars(run, pno, m)))  # the page's content or a form's (#165)
        # as before #165; review 29 M1: its held places refused too
        if o_ is None and why == 'this text is not in the tag tree':
            reject(run, f'lang {PG(run, pno)} m{m}', 'run not in tree')
            rule_held_refused(run, pno, m, 'this text is not in the tag tree')
            continue
        src = 'explicit' if (pno, m) in explicit else 'rule'
        if why:
            reject(run, f'lang {PG(run, pno)} m{m}', why)
            lang_refuse(run, pno, m, why, whole_part(run, pno, m, val), source=src)
            rule_held_refused(run, pno, m, why)
            continue
        tag_run(run, pno, m, val, source=src, part={'script': k} if src == 'rule' else None)
        if (pno, m) in run._LANG_WHOLE:
            # review 27 L1: tagged
            run.LANG.setdefault('local_rule_places', []).extend(run._RULE_HELD.pop((pno, m), []))
        else:
            rule_held_refused(run, pno, m, run_refusal(run, pno, m))
    for pno, m in list(run._RULE_HELD):  # review 29 M1: a safety net, nothing held is left unrecorded
        rule_held_refused(run, pno, m, run_refusal(run, pno, m))
    language_parts(run, keep)
    phrase_runs = set()
    run.FB['ctx'] = (explicit, doc_lang, spec)
    for p in phrases:  # after tag_run and the splits of single runs: a run either touched is refused
        ph = plan_phrase(run, p, explicit, doc_lang, spec)
        if ph:
            phrase_runs |= {(ph['page'], m) for m, _, _, _ in ph['segs']} | {(ph['page'], m) for m in ph['blank']}
    phrase_runs |= run_fallbacks(run)  # #172: the groups of refused grown places
    queued = {(pno, m): [(p['first'], p['last']) for p in ps] for (pno, m), ps in run._LANG_SPLITS.items()}
    tagged_whole = {(sp['page'], sp['mcid']) for sp in run.LANG['spans'] if sp.get('whole')}
    for (pno, m), (k, val, t, ps) in sorted(local_defer.items()):
        counts[f'{k}: defer'] += 1
        if (pno, m) in tagged_whole:
            continue
        cs = run_chars(run, pno, m)
        spans_ = queued.get((pno, m), [])
        left = [
            i for i, c in enumerate(cs) if scripts.CJK.search(c['text']) and not any(a <= i <= b for a, b in spans_)
        ]
        if not left:
            continue
        if k == 'han_only':
            # round 18 (Patrick): the page and run only; a person decides them on the review page
            han.append({'page': pno, 'mcid': m})
        else:
            run.log['deferred'].append({'page': pno, 'mcid': m, 'what': val})
    covered = set(by_run) | phrase_runs
    for pno in range(1, len(run.pages) + 1):
        by, n_chars = collections.defaultdict(str), collections.Counter()
        for c in run.PL.pages[pno - 1].chars:
            if c.get('mcid') is not None:
                by[c['mcid']] += c['text']
                n_chars[c['mcid']] += 1

        def ok_here(m, lang):  # never a run drawn in a form under a page run's number; a form's
            o_, _f, why = run_at(run, pno, m, n_chars[m])  # own run only through its /MCR … /Stm (#165)
            if o_ is None and why == 'this text is not in the tag tree':
                reject(run, f'lang {PG(run, pno)} m{m}', 'run not in tree')
                return False  # as before #165
            if why:
                reject(run, f'lang {PG(run, pno)} m{m}', why)
                lang_refuse(
                    run,
                    pno,
                    m,
                    why,
                    {'text': by[m], 'lang': lang},
                    source='explicit' if (pno, m) in explicit else 'rule',
                )
            return why is None

        for m, t in by.items():
            if (pno, m) in covered:
                continue  # the language step decided this run
            if (pno, m) in explicit:
                if ok_here(m, explicit[(pno, m)]):
                    tag_run(run, pno, m, explicit[(pno, m)], source='explicit')
                rule_held_done(run, pno, m)  # review 29 L1
                continue
            k = scripts.kind(t)
            if k is None:
                continue
            what, val = scripts.action(k, t, doc_lang, spec.get('kana_runs'))
            counts[f'{k}: {what}'] += 1
            if what == 'tag' and ok_here(m, val):
                tag_run(run, pno, m, val, source='rule', part={'script': k})
            if what == 'tag':
                rule_held_done(run, pno, m)  # review 29 L1: #172's pieces held for this run
            elif what == 'defer' and k == 'han_only':
                # round 18 (Patrick): the page and run only; a person decides them on the review page
                han.append({'page': pno, 'mcid': m})
            elif what == 'defer':
                run.log['deferred'].append({'page': pno, 'mcid': m, 'what': val})
    for pno_, m_ in list(run._RULE_HELD):
        rule_held_done(run, pno_, m_)  # review 29 M1, L1: nothing held is left unrecorded
    if han:
        run.log['deferred'].append({'what': 'Han-only runs (ja vs zh)', 'count': len(han)})
    run.log['han_only'] = han
    run.log['language_runs'] = {'document_lang': doc_lang, 'runs': dict(counts)}


def fix_lang_values(run: ApplyRun):
    """veraPDF 7.2-29: a /Lang value must be a language tag. Spelling only is tidied (en_US → en-US, case, spaces); an
    empty /Lang on a tag is removed (it inherits); anything else is listed for a person, never guessed."""
    reindex(run)
    n, named, bad, misfit, names = 0, 0, [], [], {}

    def tidy(d, where, page, root=False):
        nonlocal n, named
        v = d.get('/Lang')
        if v is None:
            return
        raw = str(v)
        if not raw.strip():
            if not root:
                del d['/Lang']
                n += 1
            else:
                bad.append((where, raw, page))
            return
        tag = langtag.norm(raw)
        # a language's name with one certain code (#118): "Hawaiian", "Marshallese "
        if tag is None and langtag.from_name(raw):
            code = langtag.from_name(raw)
            text = '' if root else elem_gaptext(run, d)
            why = langtag.name_misfit(code, text)
            if why:  # review 08, M4: "Hungarian" on a Hawaiian name stays for a person
                misfit.append((where, raw, code, why, text, page))
                return
            d.Lang = pikepdf.String(code)
            named += 1
            # "Marshallese " is "Marshallese" (review 10)
            c = names.setdefault(
                (raw.strip(), code), {'value': raw.strip(), 'code': code, 'count': 0, 'samples': [], 'pages': []}
            )
            c['count'] += 1
            if text.strip() and len(c['samples']) < 5 and text.strip()[:40] not in c['samples']:
                c['samples'].append(text.strip()[:40])
            if page and page not in c['pages'] and len(c['pages']) < 8:
                c['pages'].append(page)
            return
        if tag is not None:
            tag = langtag.shortest(tag)  # the shortest form: jpn → ja (#118, review 02 L2)
        if tag is None:
            bad.append((where, raw, page))
        elif tag != raw:
            d.Lang = pikepdf.String(tag)
            n += 1

    tidy(run.pdf.Root, 'document', None, root=True)
    for e, _ in all_elems(run):
        tidy(e, S(e), run.eff_pg.get(e.objgen))
    if n:
        ok(run, 'language: /Lang spelling tidied', n)
    if named:
        ok(run, 'language: a language name written as /Lang replaced by its code', named)
    n += named
    if names:
        # review.md lists each (review 08, M4)
        run.LANG['names_converted'] = sorted(names.values(), key=lambda c: -c['count'])
    if misfit:
        run.LANG['names_not_converted'] = [
            {'value': r, 'code': c, 'why': w, 'text': t.strip()[:60], 'page': p} for _, r, c, w, t, p in misfit[:50]
        ]
    for where, raw, code, why, text, page in misfit[:20]:
        where_w = ' on the document' if where == 'document' else ''
        run.log['deferred'].append(
            {
                'what': f'Language tag "{raw[:40]}"{where_w} names {langtag.name(code) or code}, but {why}: "{text.strip()[:40]}"',
                'why': 'set the right tag (e.g. haw, en), or remove it',
                **({'page': page} if page else {}),
            }
        )
    if len(misfit) > 20:
        run.log['deferred'].append(
            {
                'what': f'{len(misfit) - 20} more language names whose words look like another language',
                **({'pages': ps} if (ps := sorted({x[5] for x in misfit[20:] if x[5]})) else {}),
            }
        )
    rule_fix(run, '7.2-29', n)
    for where, raw, page in bad[:20]:
        where_w = ' on the document' if where == 'document' else ''
        run.log['deferred'].append(
            {
                'what': f'Language tag "{raw[:40]}"{where_w} is not a valid language tag',
                'why': 'set the right tag (e.g. en, ja, zh-Hant)',
                **({'page': page} if page else {}),
            }
        )
    if len(bad) > 20:
        run.log['deferred'].append({'what': f'{len(bad) - 20} more invalid language tags'})
