"""apply_spoken.py: words that a screen reader gets as spoken text over their pieces, planned here and written by the language
step's late pass (lib/apply_langpass.py).

    apply_spoken.setup(run)              which steps run, and their entries in the log
    op_hyphens(run, spec)                words broken at a line end (#176)
    op_spoken_words(run, spec)           words and headings whose spoken text the work order gives (#180)
    op_split_words(run, spec)            words drawn with a space inside: a marked one, or one that takes no room (#177)
    plan_spoken_span(run, …)             the shared plan of one Span over the pieces of a word
    hy_on(run, …), hy_off(run, …)        a planned phrase put into a pass or taken out of it
    spoken_finish(run)                   after the late pass: an item it refused goes back to the whole element's spoken text
"""

import collections, functools, re
from collections.abc import Collection
from typing import Any

import pikepdf

from lib import (
    affixes,
    hyphens,
    langjoin,
    langreq,
    linknames,
    mcsplit,
    noroomwords,
    ocrwords,
    settings,
    spokenwords,
    tagfix,
    textmodes,
)
from lib.apply_fonts import _inherited
from lib.apply_forms import (
    _form_ins,
    _page_forms,
    elem_of,
    index_set,
    rewritten_pages,
    run_at,
    run_marks,
    run_spoken,
    stream_key,
)
from lib.apply_language import lang_refuse, unspoken_owner, whole_tag_line
from lib.apply_parts import alt_goes
from lib.apply_run import ApplyRun, ok
from lib.apply_speech import SP_WHY, _sp_why, sp_role, spoken_link_whole
from lib.apply_text import GT, desc_runs, elem_chars, run_chars
from lib.apply_tree import (
    S,
    _parsed,
    elem_text,
    is_elem,
    is_mcr,
    is_objr,
    kid_key,
    kids,
    kids_kept,
    mapped,
    mc_entry_index,
    mc_text,
    own_runs,
    pt_set,
    reindex,
    same,
    set_kids,
    skey,
    tree_set,
)
from lib.noroomwords import same_line as sw_same_line


def setup(run: ApplyRun) -> None:
    run.HY_STEP = settings.not_off('APPLY_HYPHENS')
    run.HYR = run.log['hyphens'] = {
        'line_end': 0,
        'planned': 0,
        'joined': 0,
        'case_a': 0,
        'case_b': 0,
        'left': collections.Counter(),
        'refused': collections.Counter(),
        'waited': 0,
        'written': [],
        'left_examples': [],
        'retried_pages': [],
        'restored_pages': [],
    }
    # page -> [(x0, top, why)] of the hyphens of the words left as printed: lib/apply_scanhyphens.py marks some of them later
    run.HY_LEFT_AT = collections.defaultdict(list)
    # this pass's planned pairs, phrase-shaped (gid ('h', hid)); cleared with _LANG_PHRASES by #172's second pass
    run._HY_PHRASES = []
    run._HY_BY = {}  # hid -> its plan
    run.HY_ON = {}  # hid -> True while the pair may still be written in this pass
    run.HY_OFF = {}  # hid -> why it was taken out
    run.HY_DONE = set()  # hids written
    run.PAIR_SPANS = set()  # objgens of the pair Spans written
    run.HY_CAND = {}  # hid -> (page, the finder's pair): what a second pass plans again
    run.HY_WAIT = []  # hids waiting for #172's second pass: kept apart from what that pass clears (review 03 L2)
    run._HY_INVIS = {}
    # objgen of a Span the late pass wrote -> (kind, [its records], stream): what a late fallback takes back
    run.WROTE = {}
    run.SW_STEP = settings.not_off('APPLY_SPLITWORDS')
    run.SPLITR = run.log['split_words'] = {
        'found': 0,
        'found_compounds': 0,
        'marks': collections.Counter(),
        'planned': 0,
        'joined': 0,
        'case_a': 0,
        'case_b': 0,
        'left': collections.Counter(),
        'refused': collections.Counter(),
        'written': [],
        'left_examples': [],
    }
    # hids of the planned words with a space in them that takes no room and has no publisher's mark
    run.SW_UNMARKED = set()
    # those, the planned words inside a link that says nothing of its own, and pieces of a web address: asked about again after op_links
    # (_sw_after_links)
    run.SW_ASK_AGAIN = set()
    run.SW_WORDS = {}  # {each of them: (its characters, what it says)}


# ================================================================== 6b. line-end hyphens (#176)
# #176 (Executor: join words broken by a line-end hyphen for screen readers; sponsor checklist 3.3): a word broken at a real
# line end ("anthol-" | "ogy") gets one Span over both halves (and the hyphen, or the publisher's hyphen Span, between
# them) with the joined word as its spoken text ("anthology"). The spoken text differs from print only by the line-end
# hyphen (sponsor rule 1), and no AI decides it, so no person's approval is needed. Planned here, after "language", and
# written in fix_language_parts' late pass beside the language places, as a phrase of its own kind (review 09 H1): one
# content edit and one render check per page for both. A pair never costs a language tag (review 03 H1): a unit refused
# while it holds a pair is tried again without the pair's cuts, a word whose language tag moved onto the pair gets it
# back, and a pair refused beside a place #172 retries waits for that second pass. APPLY_HYPHENS=off turns the step off
# (measurement and the NVDA control files only).


def hy_left(run: ApplyRun, pno, why, r=None, detail=None):
    run.HYR['left'][why] += 1
    if r and r.get('hy'):
        run.HY_LEFT_AT[pno].append((r['hy']['x0'], r['hy']['top'], why))
    if len(run.HYR['left_examples']) < 200 and why not in ('mid_line', 'keep', 'same_line_next', 'not_line_end'):
        run.HYR['left_examples'].append(
            {
                'page': pno,
                'why': why,
                'word': f'{(r or {}).get("a", "")}-{(r or {}).get("b", "")}',
                **({'detail': detail} if detail else {}),
            }
        )
    return None


def _hy_invisible(run: ApplyRun, pno: int, f: Any) -> set[int]:
    """The MCIDs drawn as invisible text (an OCR layer) in the page's content or in form f, which begins with the text mode of the place that
    draws it. All of a form's when nothing on the page was found to draw it: its text isn't known to be seen."""
    if pno not in run._HY_INVIS:
        if pno not in run._CONTENT:
            try:
                run._CONTENT[pno] = _parsed(run, run.pages[pno - 1])
            except Exception:
                run._CONTENT[pno] = None
        res = _inherited(run.pages[pno - 1], '/Resources') or {}
        run._HY_INVIS[pno] = textmodes.hidden_runs(run._CONTENT[pno] or [], res, functools.partial(_form_ins, run))
    known = run._HY_INVIS[pno]
    key = stream_key(f)
    if key not in known:
        known[key] = mcsplit.drawn_mcids(_form_ins(run, f) or [], f.get('/Resources'))
    return known[key]


def _hy_letters(run: ApplyRun, pno, m, a, b):
    rc = run_chars(run, pno, m)
    return {j for j in range(a, b + 1) if j < len(rc) and re.search(r'[^\W_]', rc[j]['text'])}


# A word may be drawn in more than one run on each side of its line end: "ex" "-revolu-" | "tionaries", or an accented letter or a
# ligature in a run of its own ("Dic" "-" | "t" "é" "e"). Its runs, the hyphen's own included, number at most this many.
MOST_RUNS = 6


def _word_runs(
    run: ApplyRun, pno: int, keys: list[tuple], hy: dict[str, Any], cs: list[dict[str, Any]]
) -> tuple[str | None, list[tuple], int | None, int]:
    """How a broken word lies in its runs keys [(MCID, stream)], in reading order: (why it is left or None, the runs of its letters,
    the hyphen's run when that has a tag of its own, how many of the letters' runs come before it). A run between the first and the
    last holds nothing but the word."""
    ms = [m for m, _s in keys]
    if len(set(ms)) != len(ms) or len(ms) > MOST_RUNS:
        return 'halves_runs', [], None, 0
    cover = {id(c) for c in cs}
    for m in ms[1:-1]:
        if any(id(c) not in cover and c['text'].strip() for c in run_chars(run, pno, m)):
            return 'text_between', [], None, 0
    at = ms.index(hy['mcid'])
    if 0 < at < len(ms) - 1 and ''.join(c['text'] for c in run_chars(run, pno, ms[at])).strip() == hy['text']:
        mine, first = elem_of(run, pno, ms[at]), elem_of(run, pno, ms[0])
        if mine is None or first is None or not same(mine, first):
            return None, keys[:at] + keys[at + 1 :], ms[at], at
    return None, keys, None, 0


def _tag_language(run: ApplyRun, o: Any) -> str:
    """The language of text in tag o: its own /Lang, the nearest one above it, or the document's."""
    for _ in range(200):
        if o is None or not is_elem(run, o):
            break
        if '/Lang' in o:
            return str(o.Lang)
        o = run.parent_of.get(o.objgen)
    return str(run.pdf.Root.get('/Lang', ''))


def _why_not_over(
    run: ApplyRun, pno: int, segkeys: list[tuple], r: dict[str, Any], o: Any, fx: Any, wrapped: dict[int, Any]
) -> str | None:
    """Why a word of three or more runs of letters is left, or None. A run that is taken in whole is never cut, so the checks of a cut
    don't see it: its marks may hold a spoken text or another language of their own. o: the word's tag; wrapped: as plan_spoken_span."""
    ms = [m for m, _s in segkeys]
    if any(run_spoken(run, pno, m, fx) for m in ms) or any(run_marks(run, pno, m, fx)[0] for m in ms[1:-1]):
        return 'spoken_owner'
    if not wrapped and len({run_marks(run, pno, m, fx)[1] or _tag_language(run, o) for m in ms}) > 1:
        return 'language_part_of_word'
    start, end = r['second'][0], r['second'][-1]
    size = float(start.get('size') or 0)
    if float(end.get('size') or 0) < 0.85 * size and end['bottom'] < start['bottom'] - 0.15 * size:
        return 'text_between'  # a raised note letter after the word: "employed" and "c"
    return None


def _planned_already(run: ApplyRun, pno: int, r: dict[str, Any], runs: int) -> bool:
    """Whether another planned word holds some of this one's letters (a word over three lines is two pairs), when either of them has three
    or more runs. Two words of at most two runs each are always cut, and the cut refuses the second."""
    mine = {id(c) for c in r['first'] + r['second']}
    return any(
        id(c) in mine
        for ph in run._HY_PHRASES
        if ph['page'] == pno and run.HY_ON.get(ph['hyphen']) and (runs > 2 or len(ph['segs']) > 2)
        for m, a_, b_, _w in ph['segs']
        for c in run_chars(run, pno, m)[a_ : b_ + 1]
    )


def _with_edge_spaces(run: ApplyRun, pno: int, segkeys: list[tuple], cs: list[dict[str, Any]], spoken: str) -> str:
    """The spoken text with the space that its first run begins with and its last run ends with, when the Span takes those runs in
    whole: without it the word runs into its neighbour."""
    cover = {id(c) for c in cs}
    lead = _blank_edges(run_chars(run, pno, segkeys[0][0]), cover)[0]
    trail = _blank_edges(run_chars(run, pno, segkeys[-1][0]), cover)[1]
    return (' ' if lead else '') + spoken + (' ' if trail else '')


def plan_pair(run: ApplyRun, pno, r, again=False):
    """One finder pair to a planned phrase of its own kind, or None (left as printed, counted). Checks, before any edit:
    tagged, upright text not rewritten from OCR and not invisible (asked before the runs' shape, so that OCR text is counted
    as OCR text), not printed over a page picture, no URL; at most MOST_RUNS runs, those inside the word holding nothing else
    (one of them may be a publisher's hyphen Span: review 03 M1's admission); every run placeable in one stream; all of them
    under one element with no spoken text above it and no Link; the pieces next to each other in its /K (blank runs between);
    and how the language step's places lie over the word (cases A and B, review 09; 10 §2)."""
    hid = len(run.HY_CAND)
    run.HY_CAND[hid] = (pno, r)

    def left(why, detail=None):
        return hy_left(run, pno, why, r, detail)

    first, second, hy = r['first'], r['second'], r['hy']
    cs = first + second
    if any(c.get('mcid') is None for c in cs):
        return left('untagged')
    if any(c.get('upright') is False for c in cs):
        return left('rotated')
    if pno in rewritten_pages(run):
        return left('ocr_rewritten')
    if ocrwords.URL.search(r.get('words') or r['text']):
        return left('url')
    if not hyphens.spoken_matches_print(r['spoken'], cs):
        return left('rule1')
    for m in {c['mcid'] for c in cs}:
        o_, f_, why = run_at(run, pno, m, len(run_chars(run, pno, m)))
        if o_ is not None and not why and m in _hy_invisible(run, pno, f_):
            return left('ocr_invisible')
    if r['over_picture']:
        return left('over_picture')
    keys = []
    for c in cs:
        k = (c['mcid'], c.get('mcs'))
        if not keys or keys[-1] != k:
            keys.append(k)
    why, segkeys, child_m, hyphen_at = _word_runs(run, pno, keys, hy, cs)
    if why:
        return left(why)
    ms = [k[0] for k in segkeys] + ([child_m] if child_m is not None else [])
    own_, fs_ = {}, {}
    for m in ms:
        o_, f_, why = run_at(run, pno, m, len(run_chars(run, pno, m)))
        if o_ is None or why:
            return left('not_placeable', why)
        own_[m], fs_[m] = o_, f_
    if len({stream_key(f_) for f_ in fs_.values()}) != 1:
        return left('streams')
    fx = fs_[ms[0]]
    sk = stream_key(fx)
    if child_m is not None and (pno, child_m) in run._LANG_UNDO:
        return left('language_whole_run')
    # a half tag_run tagged as a whole run (teika's italic romanized words): its language Span moves into the pair Span
    # as a child, keeping its /Lang; the pair Span carries the same language (case A, without withdrawing anything)
    wrapped = {}
    in_pair = {id(c_) for c_ in cs}  # round 20 (step times): built once, not per character
    for k in segkeys:
        m = k[0]
        if (pno, m) not in run._LANG_UNDO:
            continue
        kind_, o_, x_, _f = run._LANG_UNDO[(pno, m)]
        sp_ = x_[1] if kind_ == 'wrap' else o_
        rc = run_chars(run, pno, m)
        if not same(sp_, own_[m]) or '/Lang' not in sp_:
            return left('language_whole_run', 'the tag is not over the half alone')
        outside = ''.join(c['text'] for c in rc if id(c) not in in_pair).strip()
        if re.search(r'[^\W_]', outside):
            return left('language_whole_run', f'its run holds more: "{outside[:20]}"')
        wrapped[m] = sp_
    if wrapped and any(id(c) not in in_pair and c['text'].strip() for m in wrapped for c in run_chars(run, pno, m)):
        # punctuation beside a half tagged whole ("suki."): the pair covers the whole runs, and its spoken text keeps the punctuation
        allc = []
        for k in keys:
            allc += run_chars(run, pno, k[0])
        r = dict(r, spoken=hyphens.spoken_of(allc, r['hy']), text=''.join(c['text'] for c in allc))
        cs = [c for c in allc if c['text'].strip()]
        if not hyphens.spoken_matches_print(r['spoken'], cs):
            return left('rule1')
        run.HY_CAND[hid] = (pno, r)

    def owner_of(m):
        return run.parent_of.get(wrapped[m].objgen) if m in wrapped else own_[m]

    o = owner_of(segkeys[0][0])
    if o is None or any(not same(owner_of(k[0]), o) for k in segkeys):
        return left('different_elements')
    if wrapped and (len(wrapped) != len(segkeys) or len({str(x.Lang) for x in wrapped.values()}) != 1):
        return left('language_part_of_word')
    children, e = {sp_.objgen: [m] for m, sp_ in wrapped.items()}, None
    if child_m is not None:  # review 03 M1: the publisher's hyphen Span
        e = own_[child_m]
        why = langjoin.why_hyphen(run.CHILD_RULE, e)
        if why is None and not same(run.parent_of.get(e.objgen), o):
            why = "the hyphen's tag is not in the halves' element"
        if why is None and [x[2] for x in own_runs(run, e, run.eff_pg.get(e.objgen))] != [child_m]:
            why = "the hyphen's tag holds other text"
        if why is None and any(
            x[0] != pno or x[1] != (None if fx is None else skey(fx))
            for x in own_runs(run, e, run.eff_pg.get(e.objgen))
        ):
            why = "the hyphen's tag is on another page or stream"
        if why is None:
            info = _page_forms(run, pno)
            if info['sources'][child_m] != 1 or (fx is not None and child_m in info['page_mcids']):
                why = "the text's number is used twice on the page"
        if why:
            return left('hyphen_tag', why)
        children[e.objgen] = [child_m]
    if _planned_already(run, pno, r, len(segkeys)):
        return left('halves_runs')
    spoken = r['spoken']
    if len(segkeys) > 2:
        why = _why_not_over(run, pno, segkeys, r, o, fx, wrapped)
        if why:
            return left(why)
        spoken = _with_edge_spaces(run, pno, segkeys, cs, spoken)
    return plan_spoken_span(
        run,
        pno,
        hid,
        o,
        segkeys,
        cs,
        fx,
        sk,
        wrapped,
        children,
        e,
        left,
        again,
        run.HYR,
        {'form': f'{r["a"]}-{r["b"]}', 'text': r['text'], 'spoken': spoken},
        hyphen_at=hyphen_at,
    )


def in_its_link(run: ApplyRun, link: pikepdf.Dictionary, o: pikepdf.Dictionary, kind: str) -> bool:
    """Words of tag o may get a spoken text inside this link: a heading group in its own Link (step 6), words op_link_text put there (#227), and a
    split word or a word broken at a line's end where the link's alt text, which hid all its words, goes at the end (304r). A split word also gets
    one in a link that says nothing of its own, so that its words are read."""
    if same(link, o) and (kind == 'heading' or link.objgen in run.NAMED_LINKS):
        return True
    if kind == 'heading':
        return False
    return alt_goes(run, link) or kind == 'split' and _says_only_its_words(link)


def _says_only_its_words(link: pikepdf.Dictionary) -> bool:
    return '/Alt' not in link and '/ActualText' not in link


def plan_spoken_span(
    run: ApplyRun,
    pno,
    hid,
    o,
    segkeys,
    cs,
    fx,
    sk,
    wrapped,
    children,
    e,
    left,
    again,
    tally,
    fields,
    kind='pair',
    part_extra=None,
    hyphen_at: int = 1,
):
    """#180 (refactor of #176's plan_pair): one Span with its own spoken text over the characters cs, which lie in the runs
    segkeys [(MCID, stream)] of the element o, planned as a phrase of its own kind in fix_language_parts' late pass. Shared
    by a line-end pair (kind 'pair') and a heading's corrected words (#180, kind 'heading'). Checks: no spoken text above o
    and no Link; the pieces next to each other in o's /K (blank runs between); each run's share contiguous, with nothing
    but space outside the pieces between runs; and how the language step's places lie over the characters (cases A and B,
    #176 review 09; 10 §2). wrapped: {MCID: the language Span tag_run wrote over that whole run}; children: {objgen:
    [MCID]} child tags the Span takes in whole; e: the publisher's hyphen Span (pairs only), after hyphen_at of the runs. tally: the counters to add to
    (HYR for pairs). fields: form, text and spoken text. None when left (counted by `left`), else the plan."""
    if unspoken_owner(run, o):
        return left('spoken_owner')
    n_ = o
    for _ in range(200):
        if n_ is None or not is_elem(run, n_):
            break
        if mapped(run, S(n_)) == 'Link' and not in_its_link(run, n_, o, kind):
            return left('link')
        n_ = run.parent_of.get(n_.objgen)
    ks = kids(run, o)

    def elem_at(el):
        return next((j for j, k in enumerate(ks) if is_elem(run, k) and same(k, el)), None)

    def slot(m):
        return elem_at(wrapped[m]) if m in wrapped else mc_entry_index(run, o, pno, m, sk)

    # every run of a pair; a heading's or a split word's third run and later ones are looked at again right before they are written
    idx = [slot(m) for m, _s in (segkeys if kind == 'pair' else segkeys[:2])]
    if e is not None:
        idx.insert(hyphen_at, elem_at(e))
    if None in idx or any(b_ <= a_ for a_, b_ in zip(idx, idx[1:])):
        return left('not_next')
    blank = []
    info = _page_forms(run, pno) if fx is not None else None
    for i0, i1 in zip(idx, idx[1:]):
        for k in ks[i0 + 1 : i1]:
            kk = kid_key(run, o, k, pno)
            if kk is None or kk[0] != sk or mc_text(run, pno, kk[1]).strip():
                return left('not_next')
            if info is not None and (kk[1] in info['page_mcids'] or info['sources'][kk[1]] != 1):
                return left('not_next')
            blank.append(kk[1])
            run._STREAM[(pno, kk[1])] = fx
    plan, letters, cover = [], {}, {id(c) for c in cs}
    for i, (m, _s) in enumerate(segkeys):
        rc = run_chars(run, pno, m)
        at = [j for j, c in enumerate(rc) if id(c) in cover]
        if not at or at != list(range(at[0], at[-1] + 1)):
            return left('halves_runs')
        a_, b_ = at[0], at[-1]
        before, after = ''.join(c['text'] for c in rc[:a_]), ''.join(c['text'] for c in rc[b_ + 1 :])
        if len(segkeys) > 1 and ((i > 0 and before.strip()) or (i < len(segkeys) - 1 and after.strip())):
            return left('text_between')
        # spoken text: the piece is its whole run only when nothing but space is outside it
        whole = not before.strip() and not after.strip()
        plan.append((m, a_, b_, whole))
        letters[m] = _hy_letters(run, pno, m, a_, b_)
    # the language step's places over the word (10 §2): none, exactly over it (A), wider (B), or over part of it (left)
    lang, case, wider, withdrawn = None, None, None, []
    over = []
    if wrapped:
        lang, case = str(next(iter(wrapped.values())).Lang), 'A'
        plan = [(m, a_, b_, True) if m in wrapped else (m, a_, b_, w_) for m, a_, b_, w_ in plan]
    for m in [p_[0] for p_ in plan]:
        for p_ in run._LANG_SPLITS.get((pno, m), []):
            if 'phrase' in p_ or p_.get('withdrawn_by') is not None or p_.get('spoken_refused'):
                continue
            got = _hy_letters(run, pno, m, p_['first'], p_['last'])
            if got & letters[m]:
                over.append(('part', p_, {m: got}))
    for ph in run._LANG_PHRASES:
        if ph['page'] != pno or ph.get('withdrawn_by') is not None or ph.get('spoken_refused'):
            continue
        got = {}
        for m, a_, b_, w_ in ph['segs']:
            rc = run_chars(run, pno, m)
            got[m] = _hy_letters(run, pno, m, 0, len(rc) - 1) if w_ else _hy_letters(run, pno, m, a_, b_)
        if any(got.get(m, set()) & letters[m] for m in letters):
            over.append(('phrase', ph, got))
    if over and wrapped:
        return left('language_part_of_word')
    if over:
        pair_letters = {(m, j) for m, js in letters.items() for j in js}
        item_letters = [{(m, j) for m, js in g.items() for j in js} for _k, _x, g in over]
        langs = {x['lang'] for _k, x, _g in over}
        union = set().union(*item_letters)
        kinds = [k for k, _x, _g in over]
        if (
            len(langs) == 1
            and all(il <= pair_letters for il in item_letters)
            and union >= pair_letters
            and (all(k == 'part' for k in kinds) or kinds == ['phrase'])
        ):
            case, lang = 'A', next(iter(langs))
        elif (
            kinds == ['phrase']
            and item_letters[0] > pair_letters
            and not over[0][1].get('children')
            and e is None
            and same(over[0][1]['owner'], o)
        ):
            ph = over[0][1]
            segm = {m_: (a_, b_, w_) for m_, a_, b_, w_ in ph['segs']}
            ok_ = True
            for m, a_, b_, _w in plan:
                if m not in segm:
                    ok_ = False
                    break
                pa, pb, pw = segm[m]
                if not pw and not (pa <= a_ and pb >= b_):
                    ok_ = False
                    break
            if not ok_:
                return left('language_part_of_word')
            case, lang, wider = 'B', None, ph
        else:
            return left('language_part_of_word')
    gid = ('h', hid)
    segs = plan
    if e is not None and hyphen_at != 1:
        # the late pass looks for a child tag's run after the first run, unless the runs themselves say where it stands
        m = children[e.objgen][0]
        segs = plan[:hyphen_at] + [(m, 0, len(run_chars(run, pno, m)) - 1, True)] + plan[hyphen_at:]
    ph_ = {
        'gid': gid,
        'page': pno,
        'owner': o,
        'segs': segs,
        'blank': blank,
        'lang': lang,
        'form': fields['form'],
        'text': fields['text'],
        'stream': sk,
        'fx': fx,
        'place': None,
        'children': children,
        'hyphen': hid,
        'spoken': fields['spoken'],
        'case': case,
        'in_phrase': wider['gid'] if wider is not None else None,
        'wrapped': bool(wrapped),
    }
    if kind != 'pair':
        ph_['kind'] = kind
    if case == 'A' and wrapped and not again:
        tally['case_a'] += 1
    elif case == 'A':  # the pair Span carries the language: the places over the word step back while it is on
        # review 27 B: the word form's places it stands for
        ph_['lang_places'] = [x if k_ == 'part' else (x.get('place') or {}) for k_, x, _g in over]
        for k_, x, _g in over:
            x['withdrawn_by'] = hid
            withdrawn.append(x)
            if k_ == 'phrase':
                for m_, _a, _b, _w in x['segs']:
                    for p_ in run._LANG_SPLITS.get((pno, m_), []):
                        if p_.get('phrase') == x['gid']:
                            p_['withdrawn_by'] = hid
        if not again:
            tally['case_a'] += 1
    for m, a_, b_, whole in plan:
        if whole:
            continue
        if case == 'B':  # review 03 M2: the phrase's part is cut at the pair's boundaries
            for p_ in list(run._LANG_SPLITS.get((pno, m), [])):
                if p_.get('phrase') != wider['gid'] or p_.get('cut_for') is not None or p_.get('cut_by') is not None:
                    continue
                p_['cut_for'] = hid
                if p_['first'] < a_:
                    run._LANG_SPLITS[(pno, m)].append(
                        dict(
                            p_,
                            last=a_ - 1,
                            cut_for=None,
                            cut_by=hid,
                            text=''.join(c['text'] for c in run_chars(run, pno, m)[p_['first'] : a_]),
                        )
                    )
                if p_['last'] > b_:
                    run._LANG_SPLITS[(pno, m)].append(
                        dict(
                            p_,
                            first=b_ + 1,
                            cut_for=None,
                            cut_by=hid,
                            text=''.join(c['text'] for c in run_chars(run, pno, m)[b_ + 1 : p_['last'] + 1]),
                        )
                    )
        run._LANG_SPLITS[(pno, m)].append(
            {
                'page': pno,
                'mcid': m,
                'first': a_,
                'last': b_,
                'lang': lang,
                'phrase': gid,
                'hyphen': hid,
                'text': ''.join(c['text'] for c in run_chars(run, pno, m)[a_ : b_ + 1]),
                **(part_extra or {}),
            }
        )
    if case == 'B':
        wider.setdefault('pairs', []).append(hid)
        if not again:
            tally['case_b'] += 1
    run._HY_PHRASES.append(ph_)
    run._HY_BY[hid] = ph_
    run.HY_ON[hid] = True
    if not again:
        tally['planned'] += 1  # review 05 L6: a pair planned again in the second pass is counted once
    return ph_


def op_hyphens(run: ApplyRun, spec):
    """Plans every line-end pair the finder (lib/hyphens) decides to join. Runs on every book (ALWAYS); writes nothing."""
    if not run.HY_STEP or spec is False:
        run.HYR['off'] = True
        return
    with kids_kept(run):
        _op_hyphens(run)


def _op_hyphens(run: ApplyRun):
    import time

    t0 = time.time()
    reindex(run)
    ws_ = {}
    texts = []
    for pno in range(1, len(run.pages) + 1):
        ch = run.PL.pages[pno - 1].chars
        ws_[pno] = hyphens.words(ch)
        texts += [''.join(c['text'] for c in w) for w in ws_[pno]]
    whole, inner = hyphens.spellings(texts)
    cited = sum(map(affixes.cited, ws_.values()), collections.Counter())
    for pno, ws in ws_.items():
        pg = run.PL.pages[pno - 1]
        for r in hyphens.page_pairs(pg.chars, ws, pg.images, whole, inner):
            run.HYR['line_end'] += 1
            if r['why'] == 'ok' and affixes.keeps(r['a'], r['b'], cited):
                r['why'] = 'keep'  # 321r: "ma-" | "in the infinitive", an affix the book cites
            if r['why'] != 'ok':
                hy_left(run, pno, r['why'], r)
                continue
            plan_pair(run, pno, r)
    run.HYR['plan_seconds'] = round(time.time() - t0, 2)


# ------------------------------------------------------------------ #180 phase 2: each narrowed item's groups, planned
SP_LANG_WHY = 'inside a word given its spoken text'  # Q4 (Patrick): a language place over part of a corrected word


def _sp_under(run: ApplyRun, o, el):
    """Whether element o is el or under it, by the tree's own /P (the late pass writes split Spans with no parent_of entry)."""
    n = o
    for _ in range(300):
        if n is None or not is_elem(run, n):
            return False
        if same(n, el):
            return True
        n = run.parent_of.get(n.objgen) or n.get('/P')
    return False


def undo_whole_tag(run: ApplyRun, pno, m, why):
    """tag_run's whole-run tag on run (pno, m) taken back and listed as refused (as take_back does for one run)."""
    if (pno, m) not in run._LANG_UNDO:
        return
    kind, o, x, f = run._LANG_UNDO.pop((pno, m))
    if kind == 'lang':
        if x is None:
            del o['/Lang']
        else:
            o.Lang = pikepdf.String(x)
    else:
        old, sp = x
        par = run.parent_of.get(sp.objgen) or o
        ks = kids(run, par)
        i = next((j for j, k in enumerate(ks) if is_elem(run, k) and same(k, sp)), None)
        sk_ = kids(run, sp)
        only = len(sk_) == 1 and (
            (isinstance(sk_[0], int) and sk_[0] == m) or (is_mcr(run, sk_[0]) and sk_[0].get('/MCID') == m)
        )
        if i is None or not only:
            if '/Lang' in sp:
                del sp['/Lang']
        else:
            ks[i] = old
            set_kids(run, par, ks)
            pt_set(run, pno, m, par, f)
            index_set(run, pno, m, par, f)
            run.parent_of.pop(sp.objgen, None)
            run.eff_pg.pop(sp.objgen, None)
    for sp_ in [r for r in run.LANG['spans'] if r.get('whole') and r['page'] == pno and r['mcid'] == m]:
        run.LANG['spans'].remove(sp_)
        run.LANG['whole'] -= 1
        unok(run, whole_tag_line(kind, sp_['lang']))
        lang_refuse(run, pno, m, why, sp_)
        for x in (
            [x for x in run.LANG.get('local_rule_places') or [] if x['page'] == pno and x['mcid'] == m]
            if sp_.get('source') == 'rule'
            else []
        ):
            # review 04 M3: the fixed rule's run taken back: its word forms' places too (as take_back)
            run.LANG['local_rule_places'].remove(x)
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


def unok(run: ApplyRun, k, n=1):
    """review 04 L2: an applied count taken back with what it counted (a Span unwrapped by a late fallback)."""
    run.log['applied'][k] -= n
    if run.log['applied'][k] <= 0:
        del run.log['applied'][k]


def lang_refuse_rec(run: ApplyRun, r, why):
    """A written language record listed as refused: by each of its places' ids when it stood for several (a case A
    pair, heading group or split word carries 'pids'; review 04 M1), else as it is."""
    if r.get('key') and r.get('pids'):
        for pid in r['pids']:
            lang_refuse(run, r['page'], r['mcid'], why, {k: v for k, v in r.items() if k != 'pids'} | {'pid': pid})
    else:
        lang_refuse(run, r['page'], r['mcid'], why, r)


def unwrap_span(run: ApplyRun, og, why):
    """A Span the late pass wrote under an element that fell back to its whole spoken text: its kids put back in its place,
    its records taken out and listed as refused (review 02 H2: the records count exactly what was tagged)."""
    kind, recs, f = run.WROTE.pop(og)
    sp = run.pdf.get_object(og)
    par = run.parent_of.get(og) or sp.get('/P')
    if par is None or not is_elem(run, par):
        return
    pno = run.eff_pg.get(og) or (run.pidx[sp.Pg.objgen] if '/Pg' in sp else None)
    ks = kids(run, par)
    i = next((j for j, k in enumerate(ks) if is_elem(run, k) and same(k, sp)), None)
    if i is None:
        return
    sk_ = kids(run, sp)
    ks[i : i + 1] = sk_
    set_kids(run, par, ks)
    for k in sk_:
        if isinstance(k, int):
            pt_set(run, pno, k, par, None)
            index_set(run, pno, k, par, None)
        elif is_mcr(run, k):
            p_ = run.pidx[k.Pg.objgen] if '/Pg' in k and k.Pg.objgen in run.pidx else pno
            ff = k.Stm if isinstance(k.get('/Stm'), pikepdf.Stream) else None
            pt_set(run, p_, int(k.MCID), par, ff)
            index_set(run, p_, int(k.MCID), par, ff)
        elif is_elem(run, k):
            tree_set(run, k, '/P', par)
            run.parent_of[k.objgen] = par
    run.parent_of.pop(og, None)
    run.eff_pg.pop(og, None)
    run.PAIR_SPANS.discard(og)
    for r in recs:
        if r in run.LANG['spans']:
            run.LANG['spans'].remove(r)
            if r.get('hyphen'):
                run.LANG['hyphen_spans'] = run.LANG.get('hyphen_spans', 0) - 1  # case A: counted with its Span below
            elif r.get('segments'):
                run.LANG['phrases'] = run.LANG.get('phrases', 0) - 1
                unok(run, f'language: {r["lang"]} Span (a place across {r["segments"]} runs)')
            else:
                run.LANG['split'] -= 1
                unok(run, f'language: {r["lang"]} Span (part of a run)')
            lang_refuse_rec(run, r, why)
        if r in run.HYR['written']:
            run.HYR['written'].remove(r)
            run.HYR['joined'] -= 1
            run.HYR['refused'][why] += 1
            unok(run, 'hyphens: word joined across a line end (spoken text)')
        if r in run.SPOKEN['written']:
            run.SPOKEN['written'].remove(r)
            unok(run, WORDS_LINE if r.get('source') is None else SPACE_LINE)
        if r in run.SPLITR['written']:
            run.SPLITR['written'].remove(r)
            run.SPLITR['joined'] -= 1
            run.SPLITR['refused'][why] += 1
            unok(run, 'split words: word joined inside a line (spoken text)')


def spoken_whole(run: ApplyRun, og, why, late=False):
    """#180: a narrowed item falls back to today's spoken text on the whole element (review 02 H1), and everything placed
    or planned under that element is taken back or refused with today's reason (H2): language places (whole-run tags,
    split places, phrases), line-end pairs, and the Spans the late pass already wrote. late: after the late pass, where
    every plan was written (taken back here) or refused already (recorded with its own reason), so plans are not swept."""
    P = run._SP_PENDING.pop(og, None)
    if P is None:
        return
    el = P['el']
    el['/ActualText'] = pikepdf.String(P['spoken'])
    ok(run, 'heading: ActualText')
    P['item'].update(outcome='whole', why=_sp_why(why))
    P['item'].pop('groups', None)
    run.SPOKEN['whole'][_sp_why(why)] += 1
    for h in P['hids']:
        hy_off(run, h, why)
    sw = langreq.SPOKEN_WHY
    # review 04 M2: pairs and split words under it go first, so the places a case A
    for ph in [] if late else run._HY_PHRASES:
        if ph.get('kind') != 'heading' and run.HY_ON.get(ph['hyphen']) and _sp_under(run, ph['owner'], el):
            hy_off(run, ph['hyphen'], sw)  # one withdrew are swept too
    for (pno, m), parts in [] if late else run._LANG_SPLITS.items():
        if not _sp_under(run, elem_of(run, pno, m), el):
            continue
        for p in parts:
            if 'hyphen' in p or not _on(run, p) or p.get('spoken_refused'):
                continue
            p['spoken_refused'] = True
            if 'phrase' not in p:
                lang_refuse(run, pno, m, sw, p)
    for ph in [] if late else run._LANG_PHRASES:
        if ph.get('spoken_refused') or not _on(run, ph) or not _sp_under(run, ph['owner'], el):
            continue
        ph['spoken_refused'] = True
        pl_ = ph.get('place') or {}
        lang_refuse(
            run,
            ph['page'],
            ph['segs'][0][0],
            sw,
            {
                'text': ph['form'],
                'lang': ph['lang'],
                'key': pl_.get('key'),
                'pid': pl_.get('pid'),
                **({'piece': pl_['piece'], 'pieces': pl_['pieces']} if pl_.get('pieces') else {}),
            },
        )
    keep = []
    for p, w in run.FB['late']:
        if _sp_under(run, elem_of(run, p['page'], p['segments'][0][0]), el):
            lang_refuse(
                run,
                p['page'],
                p['segments'][0][0],
                sw,
                {'text': p.get('form'), 'lang': p.get('lang'), 'key': p.get('key'), 'pid': p.get('pid')},
            )
        else:
            keep.append((p, w))
    run.FB['late'][:] = keep
    for og_ in [g for g in run.WROTE if _sp_under(run, run.pdf.get_object(g), el) and g != el.objgen]:
        unwrap_span(run, og_, sw)
    for pno, m in [k for k in run._LANG_UNDO if _sp_under(run, elem_of(run, *k), el)]:
        undo_whole_tag(run, pno, m, sw)


def _sp_lang_letters(run: ApplyRun, pno, ms):
    """{(MCID, index)} of the letters the language step's planned places hold in runs ms (whole runs tag_run tagged
    included), for choosing where a missing space goes (review 02 L2)."""
    out = set()
    for m in ms:
        if (pno, m) in run._LANG_UNDO:
            out |= {(m, j) for j in _hy_letters(run, pno, m, 0, len(run_chars(run, pno, m)) - 1)}
        for p in run._LANG_SPLITS.get((pno, m), []):
            if 'hyphen' in p or not _on(run, p) or p.get('spoken_refused'):
                continue
            out |= {(m, j) for j in _hy_letters(run, pno, m, p['first'], p['last'])}
    for ph in run._LANG_PHRASES:
        if ph['page'] != pno or not _on(run, ph) or ph.get('spoken_refused'):
            continue
        for m, a_, b_, w_ in ph['segs']:
            if m in ms and w_:
                out |= {(m, j) for j in _hy_letters(run, pno, m, 0, len(run_chars(run, pno, m)) - 1)}
    return out


def op_spoken_words(run: ApplyRun, _spec):
    """#180 phase 2: every narrowed item's groups planned as Spans with their own spoken text (plan_spoken_span), after the
    language step and the line-end pairs. Runs on every book (ALWAYS); writes nothing but the fallbacks. First, being the step after
    op_links, it takes out the split words that op_links left no place for."""
    _sw_after_links(run)
    if not run._SP_PENDING:
        return
    with kids_kept(run):
        reindex(run)
        for og in list(run._SP_PENDING):
            try:
                why = plan_heading_spoken(run, og)
            except Exception as e:
                why = SP_WHY['other']
                run.log['failed'].append({'op': f'spoken_words {og}', 'error': f'{type(e).__name__}: {e}'[:300]})
            if why:
                spoken_whole(run, og, why)


def _note_why(whys: list[str], why: str, detail: str | None = None) -> None:
    """What plan_spoken_span tells of a word it can't plan, kept in `whys` (the detail is for the callers that count it)."""
    whys.append(why)


def _blank_edges(chars: list[dict], cover: set[int]) -> tuple[bool, bool]:
    """Whether a run has white space before, and after, the characters that `cover` names (by id), and nothing else outside them."""
    at = [j for j, c in enumerate(chars) if id(c) in cover]
    if (
        at
        and not ''.join(c['text'] for c in chars[: at[0]]).strip()
        and not ''.join(c['text'] for c in chars[at[-1] + 1 :]).strip()
    ):
        return at[0] > 0, at[-1] + 1 < len(chars)
    return False, False


def _whole_tags_over(run: ApplyRun, pno: int, keys: list[tuple], gl: set, own_: dict) -> dict:
    """{run: its whole-run language tag} for a group of a heading's letters gl over the runs keys (own_: {run: its tag}). Q4 (Patrick): a
    whole-run tag that the group covers only in part is taken back; whole runs it covers ride along."""
    wrapped = {}
    for m, _s in keys:
        if (pno, m) not in run._LANG_UNDO:
            continue
        kind_, o_, x_, _f = run._LANG_UNDO[(pno, m)]
        sp_ = x_[1] if kind_ == 'wrap' else o_
        rl = {(m, j) for j in _hy_letters(run, pno, m, 0, len(run_chars(run, pno, m)) - 1)}
        if rl <= gl and same(sp_, own_[m]) and '/Lang' in sp_:
            wrapped[m] = sp_
        else:
            undo_whole_tag(run, pno, m, SP_LANG_WHY)
            run.SPOKEN['language_refused'] += 1
    if wrapped and (len(wrapped) != len(keys) or len({str(x.Lang) for x in wrapped.values()}) != 1):
        for m in list(wrapped):
            undo_whole_tag(run, pno, m, SP_LANG_WHY)
            run.SPOKEN['language_refused'] += 1
        wrapped = {}
    return wrapped


def _places_over(run: ApplyRun, pno: int, keys: list[tuple], gl: set) -> list[tuple]:
    """The planned language places with letters among gl: ('part' or 'phrase', the place, its letters, its run or None)."""
    over = []
    for m, _s in keys:
        for p in run._LANG_SPLITS.get((pno, m), []):
            if 'phrase' in p or 'hyphen' in p or not _on(run, p) or p.get('spoken_refused'):
                continue
            got = {(m, j) for j in _hy_letters(run, pno, m, p['first'], p['last'])}
            if got & gl:
                over.append(('part', p, got, m))
    for ph in run._LANG_PHRASES:
        if ph['page'] != pno or not _on(run, ph) or ph.get('spoken_refused'):
            continue
        got = set()
        for m, a_, b_, w_ in ph['segs']:
            got |= {
                (m, j)
                for j in (
                    _hy_letters(run, pno, m, 0, len(run_chars(run, pno, m)) - 1)
                    if w_
                    else _hy_letters(run, pno, m, a_, b_)
                )
            }
        if got & gl:
            over.append(('phrase', ph, got, None))
    return over


def _settle_places(run: ApplyRun, pno: int, over: list[tuple], gl: set, o, wrapped: dict) -> None:
    """Q4: refuses the language places over a group that are neither exactly its letters (case A) nor one phrase around it (case B).
    o: the group's tag."""
    langs = {x['lang'] for _k, x, _g, _m in over}
    union = set().union(*[g_ for _k, _x, g_, _m in over])
    case_a = (
        len(langs) == 1
        and all(g_ <= gl for _k, _x, g_, _m in over)
        and union >= gl
        and (all(k == 'part' for k, *_ in over) or [k for k, *_ in over] == ['phrase'])
    )
    case_b = (
        [k for k, *_ in over] == ['phrase']
        and over[0][2] > gl
        and same(over[0][1]['owner'], o)
        and not over[0][1].get('children')
    )
    if not (case_a or case_b) or wrapped:
        for k, x, _g, m in over:
            x['spoken_refused'] = True
            run.SPOKEN['language_refused'] += 1
            if k == 'part':
                lang_refuse(run, pno, m, SP_LANG_WHY, x)
            else:
                pl_ = x.get('place') or {}
                lang_refuse(
                    run,
                    pno,
                    x['segs'][0][0],
                    SP_LANG_WHY,
                    {'text': x['form'], 'lang': x['lang'], 'key': pl_.get('key'), 'pid': pl_.get('pid')},
                )


def plan_heading_spoken(run: ApplyRun, og):
    """One narrowed item's groups: None when every group is planned, else the reason (the caller falls back)."""
    P = run._SP_PENDING[og]
    el, spoken = P['el'], P['spoken']
    if spoken_link_whole(run, el):
        return SP_WHY['link']  # step 6: links op_links built (planning runs after it)
    runs = desc_runs(run, el, run.eff_pg.get(el.objgen))
    if not runs or len({p_ for p_, _s, _m in runs}) != 1:
        return SP_WHY['pages']
    pno = runs[0][0]
    cs = elem_chars(run, el)
    an = spokenwords.analyse(cs, spoken, lambda pg: run.PL.pages[pg - 1].chars)
    if an is None:
        return SP_WHY['match']
    ac = an['chars']
    pos = {}
    run_ms = []
    for _p, sk, m in runs:
        if m in run_ms:
            continue
        run_ms.append(m)
        for j, c in enumerate(run_chars(run, pno, m)):
            pos[id(c)] = (m, j)
    if any(id(c) not in pos for c in ac):
        return SP_WHY['separate']
    tagged = _sp_lang_letters(run, pno, run_ms)

    def letters(a, b):
        return {pos[id(ac[q])] for q in range(a, b + 1) if re.search(r'[^\W_]', ac[q]['text'])}

    def run_span(m):
        idx = [q for q in range(len(ac)) if pos[id(ac[q])][0] == m]
        return (idx[0], idx[-1])

    # intervals over ac: the differing words' groups, and a carrier for each missing space (policy S, review 02 L2)
    iv = []
    for g in spokenwords.groups_of(an):
        ix = [q for w in g for q in an['words'][w]]
        iv.append([min(ix), max(ix)])
    carried = []
    for p, i in an['missing']:
        mp, mi = pos[id(ac[p])][0], pos[id(ac[i])][0]
        wp, wi = an['words'][an['word'][p]], an['words'][an['word'][i]]
        cands = ([(run_span(mp), 'trail'), (run_span(mi), 'lead')] if mp != mi else []) + [
            ((wp[0], wp[-1]), 'trail'),
            ((wi[0], wi[-1]), 'lead'),
        ]
        pick = next(((ab, side) for ab, side in cands if not (letters(*ab) & tagged)), cands[-2])
        iv.append([pick[0][0], pick[0][1]])
        carried.append((p, i, pick[1]))
    iv.sort()
    merged = []
    for a, b in iv:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])

    def owner_of_run(m):  # a run's element, a whole-run language Span counting as its parent's
        u = run._LANG_UNDO.get((pno, m))
        if u is not None and u[0] == 'wrap':
            return run.parent_of.get(u[2][1].objgen) or elem_of(run, pno, m)
        return elem_of(run, pno, m)

    # step 6 (review 04 §5.2 B): a group across an owner boundary (a Link that holds part of it) is cut there, on a word boundary
    # only, one Span per owner
    pieces = []
    for a, b in merged:
        lead = any(side == 'lead' and i == a for p, i, side in carried)
        trail = any(side == 'trail' and p == b for p, i, side in carried)
        cuts_, prev = [a], None
        for q in range(a, b + 1):
            if not ac[q]['text'].strip():
                continue
            o_ = owner_of_run(pos[id(ac[q])][0])
            if prev is not None and o_ is not None and prev[1] is not None and not same(o_, prev[1]):
                pq = prev[0]
                if an['word'][pq] == an['word'][q] and not any(not ac[x]['text'].strip() for x in range(pq + 1, q)):
                    return (
                        SP_WHY['link']
                        if any(mapped(run, S(x)) == 'Link' for x in (o_, prev[1]))
                        else SP_WHY['separate']
                    )
                cuts_.append(q)
            prev = (q, o_)
        bounds = list(zip(cuts_, [c - 1 for c in cuts_[1:]] + [b]))
        for n_, (pa, pb) in enumerate(bounds):
            la = lead if n_ == 0 else False
            tb = trail if n_ == len(bounds) - 1 else False
            if n_ < len(bounds) - 1:  # an inner boundary: the space the spoken text has there goes on the first piece
                lastq = max(q for q in range(pa, pb + 1) if ac[q]['text'].strip() and q in an['span'])
                nxtq = min(
                    q
                    for q in range(bounds[n_ + 1][0], bounds[n_ + 1][1] + 1)
                    if ac[q]['text'].strip() and q in an['span']
                )
                tb = tb or (
                    spoken[an['span'][lastq][1] : an['span'][nxtq][0]].strip() == ''
                    and an['span'][lastq][1] < an['span'][nxtq][0]
                )
            pieces.append((pa, pb, la, tb))
    groups = []
    for a, b, lead, trail in pieces:
        sp_trail = trail  # Policy S's direction, before whole-run edge whitespace is preserved
        cover_ = {id(ac[q]) for q in range(a, b + 1)}
        # plan_spoken_span wraps the whole run: keep its leading space in the spoken text
        lead = lead or _blank_edges(run_chars(run, pno, pos[id(ac[a])][0]), cover_)[0]
        # likewise a trailing space outside [a, b] in the same run (performing, teika PDF 8)
        trail = trail or _blank_edges(run_chars(run, pno, pos[id(ac[b])][0]), cover_)[1]
        lead = lead or not ac[a]['text'].strip()  # white space the Span covers at its edge is spoken as one space
        trail = trail or not ac[b]['text'].strip()
        idx = [q for q in range(a, b + 1) if ac[q]['text'].strip()]
        if not idx:
            continue
        gsp = spokenwords.slice_of(an, spoken, idx, lead, trail)
        gcs = [ac[q] for q in idx]
        if not gcs or not hyphens.spoken_matches_print(gsp, gcs):
            return SP_WHY['match']
        # review 04 L4
        only_space = not any(an['word'][q] in an['differ'] for q in range(a, b + 1) if an['word'][q] is not None)
        groups.append((a, b, gsp, ('after' if sp_trail else 'before') if only_space else None))
    hids = []
    sp_kind = {}
    for a, b, gsp, space in groups:
        gall = ac[a : b + 1]
        keys = []
        for c in gall:
            k = (c['mcid'], c.get('mcs'))
            if not keys or keys[-1] != k:
                keys.append(k)
        if len(set(keys)) != len(keys):
            return SP_WHY['separate']
        own_, fs_ = {}, {}
        for m, _s in keys:
            o_, f_, why = run_at(run, pno, m, len(run_chars(run, pno, m)))
            if o_ is None or why:
                return SP_WHY['separate']
            own_[m], fs_[m] = o_, f_
        if len({stream_key(f_) for f_ in fs_.values()}) != 1:
            return SP_WHY['separate']
        fx = fs_[keys[0][0]]
        sk = stream_key(fx)
        if any(m in _hy_invisible(run, pno, fx) for m, _s in keys):
            return SP_WHY['separate']
        gl = letters(a, b)
        wrapped = _whole_tags_over(run, pno, keys, gl, own_)
        o = run.parent_of.get(wrapped[keys[0][0]].objgen) if keys[0][0] in wrapped else own_[keys[0][0]]
        if o is None or any(
            not same(run.parent_of.get(wrapped[m].objgen) if m in wrapped else own_[m], o) for m, _s in keys
        ):
            return SP_WHY['separate']
        over = _places_over(run, pno, keys, gl)
        if over:
            _settle_places(run, pno, over, gl, o, wrapped)
        # Q5 (Patrick): a line-end pair over these letters gives way: the work order's spelling wins
        for ph in run._HY_PHRASES:  # step 6: split words too, since op_split_words now runs before this planning
            if ph.get('kind') == 'heading' or ph['page'] != pno or not run.HY_ON.get(ph['hyphen']):
                continue
            pl = {(m, j) for m, a_, b_, w_ in ph['segs'] for j in _hy_letters(run, pno, m, a_, b_)}
            if pl & gl:
                hy_off(run, ph['hyphen'], "a heading's spoken text covers the word")
        hid = len(run.HY_CAND)
        run.HY_CAND[hid] = ('heading', pno)
        fail = []
        printed = ''.join(c['text'] for c in gall)
        shown = GT(run, [c for c in gall]).strip() or printed.strip()  # review 04 L5: quoted as the gap text reads it
        r_ = plan_spoken_span(
            run,
            pno,
            hid,
            o,
            keys,
            gall,
            fx,
            sk,
            wrapped,
            {sp_.objgen: [m] for m, sp_ in wrapped.items()},
            None,
            functools.partial(_note_why, fail),
            False,
            run.SPOKEN,
            {'form': shown, 'text': printed, 'spoken': gsp},
            kind='heading',
            part_extra={'cross': True},
        )
        if r_ is None:
            P['hids'] = hids
            P['item']['detail'] = fail[0] if fail else None
            return {'link': SP_WHY['link'], 'spoken_owner': SP_WHY['picture']}.get(
                fail[0] if fail else '', SP_WHY['separate']
            )
        r_['element'] = og
        hids.append(hid)
        sp_kind[hid] = space
    P['hids'] = hids
    P['item']['groups'] = [
        {
            'printed': run._HY_BY[h]['form'],
            'spoken': run._HY_BY[h]['spoken'],
            **({'space': sp_kind[h]} if sp_kind.get(h) else {}),
        }
        for h in hids
    ]
    run.SPOKEN['groups'] += len(hids)
    return None


# ------------------------------------------------------------------ #177: words split by a marked space inside a line
# #177 (Executor: join words split by a space inside a line for screen readers; sponsor checklist 3.3–3.5): a publisher
# draws a space glyph inside a word ("Japa nese") and marks it with silent spoken text (a span with spoken text U+00AD,
# no MCID), often each piece and the space in a text object of its own. NVDA was heard reading such words in pieces. Each
# such word gets one Span over its pieces with the joined word as its spoken text ("Japanese"), which differs from print
# only in spacing (sponsor rule 1), so no person's approval is needed; so does a compound drawn with a marked space after
# its hyphen ("thirty- one" read as "thirty-one", SW_HYPHENS). It is
# planned with plan_spoken_span (crossing cuts, one per text object) and written in the late pass like a line-end pair.
# Other books have the same spaces without a mark ("specifi c", "Resist ance"). Such a space is inside a word when it takes no
# room on the page (lib/noroomwords.py, which tells it from a narrow space between two words); the word is then joined in the
# same way. In the log, `found_unmarked` and `joined_unmarked` count them and their records in `written` have `unmarked`; the
# words whose spaces may be real ones stand under `left` by the guard's name, and aren't among the words found.
# A word that can't be joined is left as printed and counted by reason. APPLY_SPLITWORDS=off turns the step off (the
# final NVDA listen's control file). That listen (2026-12-05, NVDA's Speech Viewer, teika PDF 11) heard the publisher's
# marking whole on some words and in pieces on others in one paragraph ("predecessor" whole, "Lit er a ture." in
# pieces), so the step is needed; the word in pieces was one the finder had glued to the next line (see _sw_words).
# A second listen to the fixed output heard it, and the run-edge space case (plan_split_word), read whole.


# why a planned word is not written after all
IN_A_LINK = 'inside a link'
ENTRY_MOVED = "the text's tag entry moved before the split was written"
# log['applied']: a Span with the spoken text of a heading's words, from the work order and from lib/apply_joinspace.py
WORDS_LINE = 'spoken text: placed on the corrected words'
SOURCE = 'local'  # of the records of such a Span that no work order asked for
SPACE_LINE = 'heading: missing space added where two of its lines meet (spoken text)'


def sw_left(run: ApplyRun, pno, why, word=''):
    run.SPLITR['left'][why] += 1
    if len(run.SPLITR['left_examples']) < 200:
        run.SPLITR['left_examples'].append({'page': pno, 'why': why, 'word': word})
    return None


def _sw_glyphs(ins, res):
    """[(soft span number or None, MCID or None)] per character code drawn in these instructions, in content order (a
    soft span: marked content with spoken text U+00AD and no MCID, the publisher's silent space)."""
    out, stack, font, nsoft = [], [], None, 0
    fonts = (res or {}).get('/Font') or {}
    for x in ins:
        op = str(x.operator)
        if op in ('BDC', 'BMC'):
            p = tagfix.bdc_props(x.operands, res) if op == 'BDC' else None
            soft = isinstance(p, pikepdf.Dictionary) and '/MCID' not in p and str(p.get('/ActualText', '')) == '\xad'
            if soft:
                nsoft += 1
            stack.append(
                (nsoft if soft else None, int(p.MCID) if isinstance(p, pikepdf.Dictionary) and '/MCID' in p else None)
            )
        elif op == 'EMC':
            if stack:
                stack.pop()
        elif op == 'Tf':
            font = fonts.get(x.operands[0])
        elif op in ('Tj', 'TJ', "'", '"'):
            try:
                nb = mcsplit.code_bytes(font)
            except mcsplit.Refuse:
                nb = 1  # a font the splitter refuses: the count then won't line up, and the stream is left
            ss = [x.operands[-1]] if op != 'TJ' else [a for a in x.operands[0] if isinstance(a, pikepdf.String)]
            soft = next((s for s, _m in reversed(stack) if s is not None), None)
            m = next((m for _s, m in reversed(stack) if m is not None), None)
            for s in ss:
                out += [(soft, m)] * (len(bytes(s)) // (nb or 1))
    return out


SW_GAP_EM = 0.15  # review 04 M4: wider than this, the letters either side of a marked space are two words


def sw_close(c1, c2):
    """The letters either side of a marked space sit on one line (their tops less than half the type size apart) with a gap
    under SW_GAP_EM of it, and the second isn't drawn back over the first: one word the publisher split, not two words (a line change, a table
    cell, a real space, a jump back to another column)."""
    size = max(float(c1.get('size') or 0), float(c2.get('size') or 0), 1.0)
    room = float(c2['x0']) - float(c1['x1'])
    return sw_same_line(c1, c2) and noroomwords.OVERLAP_EM * size <= room < SW_GAP_EM * size


# #177, the probe of 2026-12-03 (teika, migrant): about one marked space in seven follows a hyphen inside a line, in a
# compound the publisher drew with a space after its hyphen ("thirty- one", "Go- Toba", "boom- and- bust", "200- mile").
# It is joined like a split word, its hyphen kept ("thirty-one"): only the spacing differs from print (sponsor rule 1).
# A hyphen with a space before it ("study - finds") is a separator, and one at a line end is the line-end step's (#176).
SW_HYPHENS = '-‐‑'
ADDRESS_AROUND = 600  # characters before and after a piece of a printed web address: the rest of the address is in them
SW_LETTER = re.compile(r'[^\W\d_]')  # a letter
SW_ALNUM = re.compile(r'[^\W_]')  # a letter or a digit
# The publisher's marked spaces, by what sits either side (the checklist's count of each pattern, 3.3–3.5). The first two
# are joined; the rest sit between words or over printed text and need no change.
SW_MARKS = (
    'inside_word',
    'after_hyphen',
    'beside_space',
    'after_line_end_hyphen',
    'apart',
    'after_punctuation',
    'over_text',
    'edge',
    'other',
    'empty',
    'unread',
)


def sw_mark(cs, ks):
    """The pattern of one marked space (the indexes ks of its characters in cs), one of SW_MARKS."""
    if ''.join(cs[k]['text'] for k in ks).strip():
        return 'over_text'
    a, z = ks[0] - 1, ks[-1] + 1
    if a < 0 or z >= len(cs):
        return 'edge'
    prev, nxt = cs[a]['text'][-1:], cs[z]['text'][:1]
    if not prev.strip() or not nxt.strip():
        return 'beside_space'
    if SW_LETTER.match(prev) and SW_LETTER.match(nxt):
        return 'inside_word' if sw_close(cs[a], cs[z]) else 'apart'
    if prev in SW_HYPHENS and a > 0 and SW_ALNUM.match(cs[a - 1]['text'][-1:] or '') and SW_ALNUM.match(nxt):
        if sw_close(cs[a], cs[z]):
            return 'after_hyphen'
        return 'apart' if sw_same_line(cs[a], cs[z]) else 'after_line_end_hyphen'
    return 'other' if SW_ALNUM.match(prev) and SW_ALNUM.match(nxt) else 'after_punctuation'  # other: a digit beside it


def _sw_words(
    cs: list[dict[str, Any]], gm: list[tuple[int | None, int | None]], unmarked: Collection[int] = frozenset()
) -> tuple[list[list[int]], set[int], set[int], collections.Counter]:
    """The words to join in one stream: [[character indexes]] of each stretch between real white space that holds a
    marked space with a letter on each side (the probe's "inside a word" class) or after a compound's hyphen; the indexes
    of those spaces; the indexes of the ones after a hyphen; and a Counter of every marked space by pattern (SW_MARKS).
    unmarked: the spaces without a mark that take no room (_sw_unmarked), inside a word like a marked one. A word ends without white space too,
    where the next character is placed apart (a page number, another column: noroomwords.word_ends)."""

    def goes_on(j: int) -> bool:
        """Whether the word of cs[j - 1] goes on in cs[j]."""
        if not cs[j]['text'].strip():
            return j in inside
        return sw_same_line(cs[j - 1], cs[j]) and not (
            cs[j - 1]['text'].strip() and noroomwords.word_ends(cs, j - 1, j)
        )

    groups = collections.OrderedDict()
    for k, (soft, _m) in enumerate(gm):
        if soft is not None:
            groups.setdefault(soft, []).append(k)
    inside, hyph, marks = set(), set(), collections.Counter()
    for ks in groups.values():
        mark = sw_mark(cs, ks)
        marks[mark] += 1
        if mark in ('inside_word', 'after_hyphen'):
            inside |= set(ks)
        if mark == 'after_hyphen':
            hyph |= set(ks)
    inside |= set(unmarked)
    out, k = [], 0
    while k < len(cs):
        if not cs[k]['text'].strip() and k not in inside:
            k += 1
            continue
        j, has = k, False
        # A word stops at a line change too: a paragraph's last word and the next line's first often have no space
        # character between them ("Lit er a ture.At", teika PDF 11, heard in pieces in the final listen; inside one tag
        # the joined word took in the next line's word). A marked space at a line change is never inside a word (sw_mark).
        while j < len(cs) and (j == k or goes_on(j)):
            has |= j in inside
            j += 1
        if has:
            out.append(list(range(k, j)))
        k = j
    return out, inside, hyph, marks


def _sw_unmarked(
    run: ApplyRun, pno: int, cs: list[dict[str, Any]], gm: list[tuple[int | None, int | None]], form: Any
) -> set[int]:
    """The indexes of the spaces of one stream that have no publisher's mark and take no room inside a word (lib/noroomwords.py). A word
    whose spaces may be real ones is counted under `left` by that reason and isn't a word found. Letters in no tag are left out: they aren't read.
    A word that is read but whose space is in no tag is found, and plan_split_word leaves it as it is.
    form: the form the stream is, None for the page's own content. OCR text is no word drawn by a publisher: the places of its characters are
    the OCR program's guess, so nothing in it is looked for."""
    if pno in rewritten_pages(run):
        return set()
    marked = {k for k, (soft, _m) in enumerate(gm) if soft is not None}
    found: set[int] = set()
    for word in noroomwords.split_words(cs, marked):
        chars = cs[word.first : word.last + 1]
        if any(c['text'].strip() and (c.get('mcid') is None or c.get('tag') == 'Artifact') for c in chars):
            continue
        if any(c.get('mcid') in _hy_invisible(run, pno, form) for c in chars if c['text'].strip()):
            continue
        if word.refused:
            sw_left(run, pno, word.refused, ''.join(c['text'] for c in chars))
        else:
            found.update(word.spaces)
    return found


def op_split_words(run: ApplyRun, spec):
    """#177: finds and plans every word split inside a line by a marked space, or by one that takes no room (page content, and
    forms the page draws once). Runs on every book (ALWAYS) before links and heading spoken text (op_spoken_words runs after
    op_links); writes nothing."""
    if not run.SW_STEP or spec is False:
        run.SPLITR['off'] = True
        return
    import time

    t0 = time.time()
    with kids_kept(run):
        reindex(run)
        for pno in range(1, len(run.pages) + 1):
            try:
                _sw_page(run, pno)
            except Exception as e:
                run.log['failed'].append({'op': f'split_words page {pno}', 'error': f'{type(e).__name__}: {e}'[:300]})
    run.SPLITR['plan_seconds'] = round(time.time() - t0, 2)


def _sw_page(run: ApplyRun, pno):
    if pno not in run._CONTENT:
        try:
            run._CONTENT[pno] = _parsed(run, run.pages[pno - 1])
        except Exception:
            run._CONTENT[pno] = None
    if run._CONTENT[pno] is None:
        return
    res = _inherited(run.pages[pno - 1], '/Resources') or {}
    streams = [(None, run._CONTENT[pno], res, None, None)]
    info = _page_forms(run, pno)
    for og, d in (info.get('direct') or {}).items():
        f = d['form']
        fi = _form_ins(run, f)
        if fi is None:
            continue
        streams.append((og[0], list(fi), f.get('/Resources') or res, d['uses'], f))
    pchars = run.PL.pages[pno - 1].chars
    taken, heads = set(), set()
    for ph in run._HY_PHRASES:
        if ph['page'] == pno and run.HY_ON.get(ph['hyphen']):
            places = heads if ph.get('kind') == 'heading' else taken
            places.update((m, j) for m, a_, b_, _w in ph['segs'] for j in range(a_, b_ + 1))
    for mk, ins, sres, uses, form in streams:
        nsoft = sum(
            1
            for x in ins
            if str(x.operator) == 'BDC'
            and x.operands
            and isinstance(tagfix.bdc_props(x.operands, sres), pikepdf.Dictionary)
            and '/MCID' not in tagfix.bdc_props(x.operands, sres)
            and str(tagfix.bdc_props(x.operands, sres).get('/ActualText', '')) == '\xad'
        )
        gm = _sw_glyphs(ins, sres) if nsoft else []
        cs = [c for c in pchars if c.get('mcs') == mk]
        if nsoft and len(gm) != len(cs):  # nothing to count reliably: the stream is left as it is
            run.SPLITR['marks']['unread'] += nsoft
            sw_left(run, pno, 'glyphs')
            continue
        unmarked = _sw_unmarked(run, pno, cs, gm, form)
        if not nsoft and not unmarked:
            continue
        words, inside, hyph, marks = _sw_words(cs, gm, unmarked)
        marks['empty'] += nsoft - sum(marks.values())  # a marked span that draws no character
        run.SPLITR['marks'].update(marks)
        for w in words:
            spaces = {id(cs[k]) for k in w if k in inside}
            bare = {id(cs[k]) for k in w if k in unmarked}
            why = 'form_twice' if uses is not None and uses != 1 else 'cut_off' if noroomwords.cut_off(cs, w[0]) else ''
            if why:
                _sw_count(run, w, hyph, spaces, bare)
                sw_left(run, pno, why, ''.join(cs[k]['text'] for k in w))
            elif not bare or bare == spaces:
                _sw_count(run, w, hyph, spaces, bare)
                plan_split_word(run, pno, [cs[k] for k in w], spaces, taken, heads, bare)
            elif plan_split_word(run, pno, [cs[k] for k in w], spaces, taken, heads, bare, quiet=True):
                _sw_count(run, w, hyph, spaces, bare)
            else:  # the marked part of the word alone, as if its other spaces were real ones
                for part in _sw_words(cs, gm)[0]:
                    if w[0] <= part[0] <= w[-1]:
                        _sw_count(run, part, hyph, spaces - bare, set())
                        plan_split_word(run, pno, [cs[k] for k in part], spaces - bare, taken, heads)


def _sw_count(run: ApplyRun, word: list[int], hyph: set[int], spaces: set[int], bare: set[int]) -> None:
    """One word found (its indexes). spaces: the ids of the spaces inside it; bare: of those without a publisher's mark. A word with spaces of both
    kinds counts in `found_unmarked` and in `found_both`."""
    run.SPLITR['found'] += 1
    if any(k in hyph for k in word):
        run.SPLITR['found_compounds'] += 1
    if bare:
        run.SPLITR['found_unmarked'] = run.SPLITR.get('found_unmarked', 0) + 1
    if bare and spaces - bare:
        run.SPLITR['found_both'] = run.SPLITR.get('found_both', 0) + 1


def plan_split_word(
    run: ApplyRun,
    pno: int,
    wcs: list[dict[str, Any]],
    spaces: set[int],
    taken: set[tuple[int, int]],
    heads: set[tuple[int, int]],
    bare: Collection[int] = frozenset(),
    quiet: bool = False,
) -> dict[str, Any] | None:
    """One word (its characters, the spaces inside it included) to a planned Span with the joined word as spoken text, or left.
    spaces: the ids of the characters that are those spaces; bare: of the ones without a publisher's mark. taken, heads: the
    (run, place in it) of the characters that a line-end pair or another word, and a heading's spoken text, have already.
    quiet: a word that is left isn't counted, since the caller has another way."""
    printed = ''.join(c['text'] for c in wcs)
    spoken = ''.join(c['text'] for c in wcs if id(c) not in spaces)

    def left(why, detail=None):
        return None if quiet else sw_left(run, pno, why, printed)

    if any(c.get('mcid') is None for c in wcs):
        return left('untagged')
    if any(c.get('upright') is False for c in wcs):
        return left('rotated')
    if pno in rewritten_pages(run):
        return left('ocr_rewritten')
    if not hyphens.spoken_matches_print(spoken, [c for c in wcs if c['text'].strip()]):
        return left('rule1')
    keys = []
    for c in wcs:
        k = (c['mcid'], c.get('mcs'))
        if not keys or keys[-1] != k:
            keys.append(k)
    if len(set(keys)) != len(keys):
        return left('runs')
    pos = {}
    for m, _s in keys:
        for j, c in enumerate(run_chars(run, pno, m)):
            pos[id(c)] = (m, j)
    if any(id(c) not in pos for c in wcs):
        return left('runs')
    if any(pos[id(c)] in taken for c in wcs):
        return left('pair')
    if any(pos[id(c)] in heads for c in wcs):
        return left('heading')
    own_, fs_ = {}, {}
    for m, _s in keys:
        o_, f_, why = run_at(run, pno, m, len(run_chars(run, pno, m)))
        if o_ is None or why:
            return left('not_placeable')
        own_[m], fs_[m] = o_, f_
    if len({stream_key(f_) for f_ in fs_.values()}) != 1:
        return left('streams')
    fx = fs_[keys[0][0]]
    sk = stream_key(fx)
    if any(m in _hy_invisible(run, pno, fx) for m, _s in keys):
        return left('rule1')
    wrapped = {}
    in_word = {id(c) for c in wcs}
    for m, _s in keys:
        if (pno, m) not in run._LANG_UNDO:
            continue
        kind_, o_, x_, _f = run._LANG_UNDO[(pno, m)]
        sp_ = x_[1] if kind_ == 'wrap' else o_
        outside = ''.join(c['text'] for c in run_chars(run, pno, m) if id(c) not in in_word).strip()
        if not same(sp_, own_[m]) or '/Lang' not in sp_ or re.search(r'[^\W_]', outside):
            return left('language_whole_run')
        wrapped[m] = sp_
    if wrapped and (len(wrapped) != len(keys) or len({str(x.Lang) for x in wrapped.values()}) != 1):
        return left('language_part_of_word')
    o = run.parent_of.get(wrapped[keys[0][0]].objgen) if keys[0][0] in wrapped else own_[keys[0][0]]
    if o is None or any(
        not same(run.parent_of.get(wrapped[m].objgen) if m in wrapped else own_[m], o) for m, _s in keys
    ):
        return left('different_elements')
    if _another_address(run, pno, o, wcs, spoken):
        return left('url')

    # plan_spoken_span takes in a whole run when only space lies outside the word in it: that space is kept in the spoken
    # text, or the word runs into its neighbour (teika PDF 11's running head, "x" + " Acknowl edgments" read "xAcknowledgments").
    # The same rule as a heading's spoken text (plan_heading_spoken's lead and trail).
    def edges(m):
        rc = run_chars(run, pno, m)
        at = [j for j, c in enumerate(rc) if id(c) in in_word]
        bef, aft = ''.join(c['text'] for c in rc[: at[0]]), ''.join(c['text'] for c in rc[at[-1] + 1 :])
        return (bef != '' and not bef.strip() and not aft.strip(), aft != '' and not aft.strip() and not bef.strip())

    lead, trail = edges(keys[0][0])[0], edges(keys[-1][0])[1]
    spoken = (' ' if lead else '') + spoken + (' ' if trail else '')
    hid = len(run.HY_CAND)
    run.HY_CAND[hid] = ('split', pno)
    r_ = plan_spoken_span(
        run,
        pno,
        hid,
        o,
        keys,
        wcs,
        fx,
        sk,
        wrapped,
        {sp_.objgen: [m] for m, sp_ in wrapped.items()},
        None,
        left,
        False,
        run.SPLITR,
        {'form': printed, 'text': printed, 'spoken': spoken},
        kind='split',
        part_extra={'cross': True},
    )
    if r_ is not None:
        for c in wcs:
            taken.add(pos[id(c)])
        if bare:
            run.SW_UNMARKED.add(hid)
        address = linknames.like_an_address(spoken)
        if bare or address or any(_says_only_its_words(link) for link in _links_over(run, o)):
            run.SW_ASK_AGAIN.add(hid)
            run.SW_WORDS[hid] = wcs, spoken.strip()
    return r_


def _another_address(run: ApplyRun, pno: int, o: pikepdf.Dictionary, wcs: list[dict[str, Any]], spoken: str) -> bool:
    """Whether a word is a piece of a printed web address whose link leads somewhere else, so that nothing proves the space in it to be none.
    o: the tag that holds it, wcs: its characters. A piece may look like a word ("licen ce" on the second line of an address): then the link's own
    words say that it is one. An address that no link covers has nothing to be compared with."""
    links = _links_over(run, o)
    if linknames.like_an_address(spoken):
        areas = _link_areas_over(run, pno, wcs)
    elif any(linknames.ADDRESS.match(elem_text(run, link).lstrip()) for link in links):
        areas = []
    else:
        return False
    areas += [kid.Obj for link in links for kid in kids(run, link) if is_objr(run, kid) and '/Obj' in kid]
    leads = [str(area.A.get('/URI', '')) for area in areas if isinstance(area.get('/A'), pikepdf.Dictionary)]
    before, then = _printed_around(run, pno, wcs)
    return bool(areas) and not any(linknames.leads_there(spoken, address, then, before) for address in leads)


def _printed_around(run: ApplyRun, pno: int, wcs: list[dict[str, Any]]) -> tuple[str, str]:
    """What the page draws right before these characters and right after them in the same content, with a line break where a new line begins: whole
    words, out of ADDRESS_AROUND characters at most."""
    chars = [c for c in run.PL.pages[pno - 1].chars if c.get('mcs') == wcs[0].get('mcs')]
    at = {id(c): k for k, c in enumerate(chars)}
    first, last = at.get(id(wcs[0])), at.get(id(wcs[-1]))
    if first is None or last is None:
        return '', ''
    start, end = max(0, first - ADDRESS_AROUND), min(len(chars), last + 1 + ADDRESS_AROUND)
    # each character with the line change in front of it: the one between the text before and the word belongs to the text before
    said = {
        k: ('' if k == 0 or linknames.same_line(chars[k - 1], chars[k]) else '\n', chars[k]['text'])
        for k in (*range(start, first + 1), *range(last + 1, end))
    }
    before = ''.join(line + text for line, text in (said[k] for k in range(start, first))) + said[first][0]
    after = ''.join(line + text for line, text in (said[k] for k in range(last + 1, end)))
    if start:
        before = re.sub(r'^\S+', '', before)
    if end < len(chars):
        after = re.sub(r'\S+$', '', after)
    return before, after


def _link_areas_over(run: ApplyRun, pno: int, wcs: list[dict[str, Any]]) -> list[pikepdf.Dictionary]:
    """The link areas of a page that take in the middle of one of these characters."""
    height = float(run.PL.pages[pno - 1].height)
    middles = [((c['x0'] + c['x1']) / 2, height - (c['top'] + c['bottom']) / 2) for c in wcs if c['text'].strip()]
    found = []
    for area in run.pages[pno - 1].obj.get('/Annots') or []:
        if not isinstance(area, pikepdf.Dictionary) or str(area.get('/Subtype')) != '/Link' or '/Rect' not in area:
            continue
        x0, y0, x1, y1 = (float(side) for side in area.Rect)
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        if any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in middles):
            found.append(area)
    return found


def _links_over(run: ApplyRun, o: pikepdf.Dictionary) -> list[pikepdf.Dictionary]:
    """The links that tag o is or stands in."""
    links, n_ = [], o
    for _ in range(200):
        if n_ is None or not is_elem(run, n_):
            break
        if mapped(run, S(n_)) == 'Link':
            links.append(n_)
        n_ = run.parent_of.get(n_.objgen)
    return links


def _sw_after_links(run: ApplyRun) -> None:
    """Asked right after op_links, which can give a link an alt text or put text into a link of its own: a planned word that can no longer be
    written there is taken out now. The late pass would refuse it too, but with every other word and line-end pair of its page. The words
    that only marked spaces brought in outside plain links are left to that pass, as before."""
    asked = [run._HY_BY[h] for h in sorted(run.SW_ASK_AGAIN) if run.HY_ON.get(h)]
    if not asked:
        return
    with kids_kept(run):
        reindex(run)
        for ph in asked:
            if unspoken_owner(run, ph['owner']) or any(
                not in_its_link(run, link, ph['owner'], 'split') for link in _links_over(run, ph['owner'])
            ):
                hy_off(run, ph['hyphen'], IN_A_LINK)
            elif _another_address(run, ph['page'], ph['owner'], *run.SW_WORDS[ph['hyphen']]):
                hy_off(run, ph['hyphen'], IN_A_LINK)
            elif not all(_sw_in_place(run, ph, m) for m, _a, _b, _w in ph['segs']):
                hy_off(run, ph['hyphen'], ENTRY_MOVED)


def _sw_in_place(run: ApplyRun, ph: dict[str, Any], m: int) -> bool:
    """Whether run m still stands in the /K of the phrase's owner, or in the /K of the tag inside it that it was planned in."""
    owner = elem_of(run, ph['page'], m)
    if owner is None or mc_entry_index(run, owner, ph['page'], m, ph['stream']) is None:
        return False
    if owner.objgen in ph['children']:
        return same(run.parent_of.get(owner.objgen), ph['owner'])
    return same(owner, ph['owner'])


def _sw_say_unmarked(run: ApplyRun) -> None:
    """The record of each written word with a space that has no publisher's mark gets `unmarked`: True, and joined_unmarked counts them. The
    late pass writes the words of a page in the order they were planned in, and its records don't name the plan."""
    if not run.SPLITR.get('found_unmarked'):
        return
    planned = collections.defaultdict(list)
    for hid in sorted(run.HY_DONE):
        ph = run._HY_BY[hid]
        if ph.get('kind') == 'split':
            planned[(ph['page'], ph['text'], ph['spoken'])].append(hid in run.SW_UNMARKED)
    joined = 0
    for rec in run.SPLITR['written']:
        same_words = planned[(rec['page'], rec['text'], rec['spoken'])]
        if same_words and same_words.pop(0):
            rec['unmarked'] = True
            joined += 1
    run.SPLITR['joined_unmarked'] = joined


def spoken_finish(run: ApplyRun):
    """#180, after the late pass: a narrowed item every group of which was written stays narrowed; any other falls back
    to the whole element's spoken text (review 02 H1: whatever refused a group, a render check or not), taking back the
    Spans already written under it. Then the counts, and each item's outcome on actual_text_checked (review.md, the
    review page)."""
    for og, P in list(run._SP_PENDING.items()):
        if P['hids'] and all(h in run.HY_DONE for h in P['hids']):
            run.SPOKEN['narrowed'] += 1
            run._SP_PENDING.pop(og)
            continue
        why = next((run.HY_OFF[h] for h in P['hids'] if h in run.HY_OFF), None) or SP_WHY['other']
        spoken_whole(run, og, why, late=True)
    run.SPOKEN['whole'] = dict(run.SPOKEN['whole'])
    # where verify finds the element: its runs now, and its type (objects are numbered anew on save)
    for it in run.SPOKEN['items']:
        el = run._SP_EL.get(it['obj'])
        if el is None:
            continue
        it['S'] = S(el)
        it['role'] = sp_role(run, el)  # its role after retypes and role maps (a styled P becomes a heading)
        it['keys'] = [
            [p_, (sk[0] if isinstance(sk, tuple) else sk), m]
            for p_, sk, m in desc_runs(run, el, run.eff_pg.get(el.objgen))
        ]
    by_obj = {x['obj']: x for x in run.SPOKEN['items']}
    for x in (run.log.get('actual_text_checked') or {}).get('accepted_different') or []:
        it = by_obj.get(x['obj'])
        if it:
            x.update({k: it[k] for k in ('outcome', 'why', 'groups', 'role') if k in it})
    if not run.SPOKEN['items']:
        run.log.pop('spoken_text', None)
    _sw_say_unmarked(run)
    # #177: every marked space, by pattern
    run.SPLITR['marks'] = {k: run.SPLITR['marks'][k] for k in SW_MARKS if run.SPLITR['marks'].get(k)}
    if run.SPLITR.get('off'):
        run.log['split_words'] = {'off': True}  # the listen's control file: review.md says the step was off
    elif not run.SPLITR['found'] and not run.SPLITR['left']:
        run.log.pop('split_words', None)  # #177: no such word in the book


def _on(run: ApplyRun, x):
    """Whether a planned part or phrase takes part in this pass: a pair's own, while the pair is on; a language place a
    case A pair stands in for (withdrawn_by), or a phrase part a case B pair cut (cut_for), while it is off; the cut pieces
    (cut_by) while it is on. #180: a place refused for a heading's spoken text (spoken_refused) never does."""
    if x.get('spoken_refused') or x.get('cut_off'):
        return False  # cut_off (#227): left out while its unit is tried cut by cut
    h = x.get('hyphen')
    if h is not None:
        return bool(run.HY_ON.get(h))
    for k, want in (('withdrawn_by', False), ('cut_for', False), ('cut_by', True)):
        h = x.get(k)
        if h is not None:
            return bool(run.HY_ON.get(h)) == want
    return True


def splits_first(ons):
    """#177: of a refused unit's spoken phrases, the split words alone when it holds any (a pair is taken out only if the
    unit still fails without them), else all of them."""
    sp = [ph for ph in ons if ph.get('kind') == 'split']
    return sp or ons


def hy_on(run: ApplyRun, hid):
    """A phrase taken out while its unit was tried, put back (review 04 M5)."""
    run.HY_ON[hid] = True
    run.HY_OFF.pop(hid, None)


def hy_off(run: ApplyRun, hid, why):
    if run.HY_ON.get(hid):
        run.HY_ON[hid] = False
        run.HY_OFF[hid] = why


def forget_plan(run: ApplyRun, hids: list[int], why: str) -> None:
    """Takes planned Spans out again, as if they had never been planned: their cuts too, so that the late pass groups the page's other words as it would
    have without them."""
    gone = set(hids)
    for hid in hids:
        hy_off(run, hid, why)
    run._HY_PHRASES[:] = [phrase for phrase in run._HY_PHRASES if phrase['hyphen'] not in gone]
    for key, parts in list(run._LANG_SPLITS.items()):
        if any(part.get('hyphen') in gone for part in parts):
            left = [part for part in parts if part.get('hyphen') not in gone]
            if left:
                parts[:] = left
            else:
                del run._LANG_SPLITS[key]


def PHR(run: ApplyRun, gid):
    return run._HY_BY[gid[1]] if isinstance(gid, tuple) else run._LANG_PHRASES[gid]


def gid_order(g):
    return (1, g[1]) if isinstance(g, tuple) else (0, g)  # main's numeric order for language groups, pairs' after


def unit_order(u):
    return (u[0],) + gid_order(u[1])
