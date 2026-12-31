"""apply_langsplit.py: one pass of the language step's late work: the runs that hold a language place, or a word given its spoken text,
are split, each page is drawn again and compared, and only what passed is written into the tag tree.

    _fix_language_pass(run)      lib/apply_langpass.py runs it, a second time for the places and pairs that wait for it (#172)

- A unit is ('r', a run with splits) or ('g', a group of phrases that share runs). It is kept or refused whole.
- _edit() works out a page's new contents (a _PageDraft) and changes nothing; the page is written in _write_page() only.
- The helpers share one _Pass, made anew for each pass.
"""

import collections, re
from collections.abc import Iterable
from typing import Any

import pikepdf

from lib import langreq, mcsplit, settings
from lib.apply_fonts import _inherited, _render_pages, _same_image, write_new
from lib.apply_forms import _form_ins, _page_forms, elem_of, index_set, kid_for, stream_key
from lib.apply_language import fallback_groups, lang_refuse, whole_tag_line
from lib.apply_ocr import now_chars, now_cut
from lib.apply_run import ApplyRun, ok
from lib.apply_spoken import (
    ENTRY_MOVED,
    IN_A_LINK,
    PHR,
    SOURCE,
    SPACE_LINE,
    WORDS_LINE,
    _on,
    forget_plan,
    gid_order,
    hy_off,
    hy_on,
    in_its_link,
    splits_first,
    unit_order,
    unok,
)
from lib.apply_text import run_chars
from lib.apply_tree import (
    S,
    _parsed,
    is_elem,
    kid_key,
    kids,
    mapped,
    mc_entry_index,
    mc_text,
    new_elem,
    pt_arr,
    pt_form_arr,
    pt_set,
    reindex,
    same,
    set_kids,
    tree_set,
)


def _root_of(root: dict[Any, Any], x: Any) -> Any:
    """The group that x belongs to by now: {member: another member of its group, or itself at the group's root}."""
    while root[x] != x:
        root[x] = root[root[x]]
        x = root[x]
    return x


def _slot_of(
    run: ApplyRun, pno: int, m: int, o: Any, ks: list[Any], chil: dict[Any, Any], sk: Any
) -> tuple[int, int | None] | None:
    """Where run m stands in the /K (ks) of a phrase's owner o: (entry, -1), or (the child tag's entry, its own entry there) for a
    run that sits in a child tag (chil: {objgen: its runs}). None when it stands there no longer."""
    for og_, ms_ in chil.items():
        if m in ms_:
            i_ = next((j for j, k in enumerate(ks) if is_elem(run, k) and k.objgen == og_), None)
            e_ = elem_of(run, pno, m)
            if i_ is None or e_ is None or e_.objgen != og_:
                return None
            return (i_, mc_entry_index(run, e_, pno, m, sk))
    e_ = elem_of(run, pno, m)
    if e_ is None or not same(e_, o):
        return None
    i_ = mc_entry_index(run, o, pno, m, sk)
    return None if i_ is None else (i_, -1)


def _owner_tokens(
    run: ApplyRun, pno: int, plans: list[Any], built: list[Any], ph: dict[str, Any]
) -> tuple[list[Any], dict[int, Any]]:
    """What a phrase's owner will hold once the page's splits (plans, built) are written: (its tokens in order, {run: its pieces}).
    A token is an MCID of the phrase's own stream on this page, ('el', objgen) for a child tag of the phrase (#170: a
    letters-only child tag is one token), or None for anything else."""
    o = ph['owner']
    toks = []
    split_of = {m: pieces for (m, pieces, _), (oo, *_r) in zip(plans, built) if same(oo, o)}
    chil = ph.get('children') or {}
    for k in kids(run, o):
        if is_elem(run, k) and k.objgen in chil:
            toks.append(('el', k.objgen))
            continue
        # an element may run across pages: an MCID counts only on this page, and only in the phrase's own stream (review 09, R1)
        kk = kid_key(run, o, k, pno)
        mm = kk[1] if kk is not None and kk[0] == ph['stream'] else None
        toks += [x for x, _, _ in split_of[mm]] if mm in split_of else [mm]
    return toks, split_of


def _phrase_tokens(
    run: ApplyRun,
    pno: int,
    plans: list[Any],
    built: list[Any],
    phrase_mc: dict[Any, dict[int, list[int]]],
    pair_inside: dict[Any, list[Any]],
    ph: dict[str, Any],
    collapse: Iterable[Any],
) -> list[Any]:
    """The tokens of its owner (_owner_tokens) that a phrase's Span will hold, from its first piece to its last. phrase_mc: {phrase:
    {run: its pieces' MCIDs}}; pair_inside: {pair: its own tokens}; collapse: the pairs that stand inside this phrase (case B), each
    one token there, ('pair', its number). Raises ValueError when a piece is missing or something else stands between them."""
    toks, split_of = _owner_tokens(run, pno, plans, built, ph)
    gid = ph['gid']
    chil = ph.get('children') or {}
    tok_of = {m: ('el', og_) for og_, ms_ in chil.items() for m in ms_}
    extra = set()
    for h in collapse:
        pt_ = pair_inside[h]
        if not pt_ or pt_[0] not in toks:
            raise ValueError(f'phrase on page {pno}: a pair inside it is missing')
        j = toks.index(pt_[0])
        if toks[j : j + len(pt_)] != pt_:
            raise ValueError(f'phrase on page {pno}: a pair inside it is not whole')
        toks[j : j + len(pt_)] = [('pair', h)]
        extra.add(('pair', h))

    def end(seg, first_end):
        m, _a, _b, w = seg
        if m in tok_of:
            return tok_of[m]
        if w and m not in split_of:
            return m
        ps = {x for x, _, _ in split_of.get(m, [])} or {m}
        own_mc = set(phrase_mc[gid].get(m, ()))
        # a whole run a case B pair cut, or a part split into this phrase's own pieces plus a case B pair inside it
        cand = [
            t
            for t in toks
            if (w and t in ps)
            or (not w and t in own_mc)
            or (isinstance(t, tuple) and t[0] == 'pair' and set(pair_inside[t[1]]) & ps)
        ]
        return (cand[0] if first_end else cand[-1]) if cand else None

    first, last = end(ph['segs'][0], True), end(ph['segs'][-1], False)
    if first is None or last is None or first not in toks or last not in toks:
        raise ValueError(f'phrase on page {pno}: a piece is missing')
    i0, i1 = toks.index(first), toks.index(last)
    inside = toks[i0 : i1 + 1]
    allowed = (
        {x for m, _, _, _ in ph['segs'] for x in phrase_mc[gid].get(m, [None])}
        | {m for m, _, _, w in ph['segs'] if w}
        | set(ph['blank'])
        | set(tok_of.values())
        | extra
    )
    for m, _, _, w in ph['segs']:  # the blank pieces a split leaves inside the phrase
        if not w:
            allowed |= {x for x, kind, _ in split_of.get(m, []) if kind == 'run'}
        else:
            # a whole run a case B pair cut (review 03 M2)
            allowed |= {x for x, _, _ in split_of.get(m, [])}
    if i1 < i0 or any(x is None or x not in allowed for x in inside):
        raise ValueError(
            f'phrase on page {pno}: its pieces are not next to each other ({[x for x in inside if x is None or x not in allowed][:5]} between {first} and {last})'
        )
    return inside


def _kids_once(run: ApplyRun, kc: dict[Any, tuple[Any, list[Any]]], o: Any) -> list[Any]:
    """An owner's /K as the one list that a page's edits share (kc: {objgen: (owner, that list)})."""
    if o.objgen not in kc:
        kc[o.objgen] = (o, kids(run, o))
    return kc[o.objgen][1]


def _kid_at(run: ApplyRun, kc: dict[Any, tuple[Any, list[Any]]], pno: int, o: Any, m: int, sk: Any) -> int | None:
    """The entry of run m of stream sk in that list, as the edits so far left it."""
    return next((j for j, k in enumerate(_kids_once(run, kc, o)) if kid_key(run, o, k, pno) == (sk, m)), None)


def _write_span(
    run: ApplyRun,
    pno: int,
    kc: dict[Any, tuple[Any, list[Any]]],
    pair_span: dict[Any, Any],
    pair_mcids: dict[Any, list[int]],
    ph: dict[str, Any],
    inside: list[Any],
    **extra: Any,
) -> tuple[Any, list[int], list[dict[str, Any]]]:
    """One Span over a phrase's tokens (_phrase_tokens), at its first piece's place in the owner's /K: (the Span, the MCIDs it holds
    itself, a record of each tag that moved into it). pair_span and pair_mcids: the pairs' Spans written on this page before it, and
    the MCIDs in each. extra: the Span's own entries (Lang, ActualText)."""
    o, sk, fx = ph['owner'], ph['stream'], ph['fx']
    ks = _kids_once(run, kc, o)

    def at(t):  # a token's index in the owner's /K: a run's entry, a child tag (#170), a pair (#176)
        if isinstance(t, tuple) and t[0] == 'pair':
            return next(j for j, k in enumerate(ks) if is_elem(run, k) and same(k, pair_span[t[1]]))
        if isinstance(t, tuple):
            return next(j for j, k in enumerate(ks) if is_elem(run, k) and k.objgen == t[1])
        return _kid_at(run, kc, pno, o, t, sk)

    i0, i1 = at(inside[0]), at(inside[-1])
    tmpl = next((ks[at(t)] for t in inside if not isinstance(t, tuple)), None)
    els = {t: (pair_span[t[1]] if t[0] == 'pair' else run.pdf.get_object(t[1])) for t in inside if isinstance(t, tuple)}
    sp = new_elem(
        run,
        'Span',
        o,
        [els[t] if isinstance(t, tuple) else kid_for(run, pno, t, fx, tmpl) for t in inside],
        pg=pno,
        **extra,
    )
    ks[i0 : i1 + 1] = [sp]
    for t in inside:
        if isinstance(t, tuple):  # the child moves in whole: its runs and their entries stay its own
            tree_set(run, els[t], '/P', sp)
            run.parent_of[els[t].objgen] = sp
        else:
            pt_set(run, pno, t, sp, fx)
            index_set(run, pno, t, sp, fx)
    run.eff_pg[sp.objgen] = pno
    run.parent_of[sp.objgen] = o
    mc_list = [t for t in inside if not isinstance(t, tuple)]
    chil_rec = []
    for n_, t in enumerate(inside):
        if not isinstance(t, tuple):
            continue
        if t[0] == 'pair':
            chil_rec.append(
                {
                    'obj': f'{pair_span[t[1]].objgen[0]} {pair_span[t[1]].objgen[1]}',
                    'mcids': pair_mcids[t[1]],
                    'at': n_,
                    'hyphen': True,
                }
            )
        else:
            chil_rec.append({'obj': f'{t[1][0]} {t[1][1]}', 'mcids': list((ph.get('children') or {})[t[1]]), 'at': n_})
    return sp, mc_list, chil_rec


def _marks_of_group(run: ApplyRun, grp: dict[str, Any]) -> set[int]:
    """A group's own marks edits, for what takes part now (review 04 H3b; #176 review 03 M2: a pair that carries a
    language (case A), or sits inside one (case B), takes the /Lang out of its whole runs' and its child's marks)."""
    out = set()
    for ph in grp['phrases']:
        if not _on(run, ph):
            continue
        if 'hyphen' in ph and not ph.get('lang') and ph.get('case') != 'B':
            continue
        out |= {m for m, _, _, whole in ph['segs'] if whole} | set(ph['blank'])
        if 'hyphen' in ph:
            out |= {m for ms_ in (ph.get('children') or {}).values() for m in ms_}
    return out


class _Pass:
    """What one pass works on."""

    # page -> {'drop': runs, 'split': {run: places}, 'groups': {id: phrases, runs}, 'of': {run: group}}
    jobs: dict[int, dict]
    owned_on: dict[int, set]  # page -> its MCIDs in the tag tree, once: owner changes only when a page is written
    fowned_on: dict[int, set]  # the same for runs drawn inside a form (#165)
    whole_at: dict[tuple, list]  # (page, MCID) -> the Spans tag_run wrote over that whole run
    blame: dict[tuple, Any]  # unit -> the spoken phrase (hid) whose own cut split_run refused (review 04 M5)
    LINK_LOST: set[tuple]  # (page, group) refused at the last check for a Link above its pieces
    # page -> (its content, the new one or None, plans, marks edits, the units kept, places left out)
    edited: dict[int, tuple]
    before: dict[int, Any]  # page -> its picture
    after: dict[int, Any]  # and with its new content
    before_text: dict[int, str]
    after_text: dict[int, str]
    WHY: dict[str, str]  # _check()'s answers in words
    spacing: list[int]  # log: pages kept whose text differs only in whitespace
    # failures that tests ask for (lib/settings.py APPLY_TEST_ONLY)
    hook: tuple | None
    page_hook: str
    thook: tuple | None
    bhook: str
    chook: list[set]
    phook: str
    lose: set[int]
    hy_fail: set[int]


def _gather_jobs(run: ApplyRun, work: _Pass, only: int | None = None):
    """What there is to do on each page: marks to drop, runs to split, and phrases grouped with those that share a run with them. only: the one page to
    gather again."""
    if only is None:
        work.jobs = collections.defaultdict(lambda: {'drop': set(), 'split': {}, 'groups': {}, 'of': {}})
    else:
        work.jobs.pop(only, None)
    for pno, m in run._LANG_WHOLE + run._LANG_DROP:
        if only in (None, pno):
            work.jobs[pno]['drop'].add(m)
    for (pno, m), parts in run._LANG_SPLITS.items():
        if only in (None, pno):
            work.jobs[pno]['split'][m] = sorted(parts, key=lambda p: p['first'])
    by_page = collections.defaultdict(list)
    for ph in run._LANG_PHRASES + run._HY_PHRASES:
        if only in (None, ph['page']):
            by_page[ph['page']].append(ph)
    for pno, phs in by_page.items():  # phrase groups: union of phrases that share a run
        job, root = work.jobs[pno], {}
        runs_of = {ph['gid']: {m for m, _, _, _ in ph['segs']} | set(ph['blank']) for ph in phs}
        for g in runs_of:
            root[g] = g
        owner_run = {}
        for g, rs in runs_of.items():
            for m in rs:
                if m in owner_run:
                    root[_root_of(root, g)] = _root_of(root, owner_run[m])
                else:
                    owner_run[m] = g
        for ph in phs:
            g = _root_of(root, ph['gid'])
            grp = job['groups'].setdefault(g, {'phrases': [], 'runs': set()})
            grp['phrases'].append(ph)
            grp['runs'] |= runs_of[ph['gid']]
        for g, grp in job['groups'].items():
            for m in grp['runs']:
                job['of'][m] = g


def _unit(job, m):
    return ('g', job['of'][m]) if m in job['of'] else ('r', m)


def _units(work: _Pass, pno):
    job = work.jobs[pno]
    return {_unit(job, m) for m in job['split']} | {('g', g) for g in job['groups']}


def _on_pairs(run: ApplyRun, work: _Pass, pno, u):
    if u[0] != 'g':
        return []
    return [ph for ph in work.jobs[pno]['groups'][u[1]]['phrases'] if 'hyphen' in ph and run.HY_ON.get(ph['hyphen'])]


def _lang_in(run: ApplyRun, work: _Pass, pno, act):
    """Whether the page's active work holds any language place (else only pairs: counted in the hyphen record, M2)."""
    job = work.jobs[pno]
    if job['drop']:
        return True
    for u in act:
        if u[0] == 'r':
            return True
        grp = job['groups'][u[1]]
        if any(('hyphen' not in ph or ph.get('kind')) and _on(run, ph) for ph in grp['phrases']):
            return True
        if any('phrase' not in p and _on(run, p) for m in grp['runs'] for p in job['split'].get(m, [])):
            return True
    return False


def _refuse_phrase(run: ApplyRun, pno, ph, why):
    """One language place across runs not placed; True when #172 tries it again as its groups, after this pass."""
    if not run.FB['second'] and fallback_groups(ph['place']) is not None:
        run.FB['late'].append((ph['place'], why))
        return True
    pl_ = ph['place'] or {}
    lang_refuse(
        run,
        pno,
        ph['segs'][0][0],
        why,
        {
            'text': ph['form'],
            'lang': ph['lang'],
            'key': pl_.get('key'),
            'pid': pl_.get('pid'),
            **({'piece': pl_['piece'], 'pieces': pl_['pieces']} if pl_.get('pieces') else {}),
        },
    )
    run.LANG['phrases_refused'] = run.LANG.get('phrases_refused', 0) + 1
    return False


def _refuse_unit(run: ApplyRun, work: _Pass, pno, u, why):
    job = work.jobs[pno]
    if u[0] == 'g':
        grp = job['groups'][u[1]]
        for ph in grp['phrases']:  # its pairs go first: what they stood in for takes part again (H1.2)
            if 'hyphen' in ph:
                hy_off(run, ph['hyphen'], why)
        late = False
        for ph in grp['phrases']:
            if 'hyphen' in ph or not _on(run, ph):
                continue
            late = _refuse_phrase(run, pno, ph, why) or late
        # review 03 H1.3: a pair refused beside a place #172 retries waits for that pass
        if late and not run.FB['second']:
            for ph in grp['phrases']:
                if 'hyphen' in ph and not ph.get('kind') and ph['hyphen'] not in run.HY_DONE:
                    run.HY_WAIT.append(ph['hyphen'])
        for m in grp['runs']:  # a single-run place split in the same run goes with the group
            for p in job['split'].get(m, []):
                if 'phrase' not in p and _on(run, p):
                    lang_refuse(run, pno, m, why, p)
    else:
        for p in job['split'].get(u[1], []):
            if 'phrase' not in p and _on(run, p):
                lang_refuse(run, pno, u[1], why, p)


class _PageDraft:
    """A page's new contents while _edit() works them out. A stream is None (the page's own content) or a form's objgen."""

    pno: int
    job: dict[str, Any]  # the page's entry of _Pass.jobs
    act: set[tuple]  # the units that take part
    pins: list  # the page's instructions as they are
    res: Any  # its resources
    streams: dict[Any, list]  # stream -> its instructions, edited so far
    fobj: dict[tuple, Any]  # objgen -> the form
    changed: set  # the streams that differ
    dropped: int  # how many marks lost their /Lang
    plans: list[tuple]  # (run, its pieces, its places) of each split
    refused: dict[tuple, str]  # unit -> why
    skipped: dict[tuple, list]  # unit -> the places left out of a run that is split all the same
    nxt: list[int]  # the next new MCID of the page: one counter for all its streams
    bidx: dict[Any, dict]  # stream -> its BDCs by MCID, once, positions kept up to date (review 05 M2)
    sstate: dict[Any, dict]  # stream -> mcsplit's scan state, kept from one split to the next (round 21)

    def __init__(self, pno):
        self.pno = pno


# the stream drawing run m; 'unknown' never defaults to the page (review 09)
def _key_of(run: ApplyRun, draft: _PageDraft, m):
    if (draft.pno, m) not in run._STREAM:
        return 'unknown'
    f = run._STREAM[(draft.pno, m)]
    if f is None:
        return None
    if f.objgen not in draft.streams:
        fi = _form_ins(run, f)
        if fi is None:
            return 'unknown'
        draft.streams[f.objgen] = list(fi)
        draft.fobj[f.objgen] = f
    return f.objgen


def _sres(draft: _PageDraft, k):
    # the stream's resources (named runs, review 06 §2)
    return draft.res if k is None else (draft.fobj[k].get('/Resources') or draft.res)


def _drop_marks(run: ApplyRun, draft: _PageDraft):
    """Takes the /Lang out of the marks of the runs tagged whole, and of the groups that are kept."""
    draft.dropped = 0
    drop = set(draft.job['drop'])
    for g, grp in draft.job['groups'].items():
        if ('g', g) in draft.act:
            # a phrase group's own marks edits, only while it is kept (review 04 H3b)
            drop |= _marks_of_group(run, grp)
    by_stream = collections.defaultdict(list)
    for m in sorted(drop):
        k = _key_of(run, draft, m)
        if k == 'unknown':
            run.LANG['marks_stream_unknown'] = run.LANG.get('marks_stream_unknown', 0) + 1
            continue
        by_stream[k].append(m)
    for k, ms in by_stream.items():  # one pass per stream (a form's runs number in the thousands)
        draft.streams[k], ch = mcsplit.drop_lang_many(draft.streams[k], ms, res=_sres(draft, k))
        draft.dropped += ch
        if ch:
            draft.changed.add(k)


def _split_runs(run: ApplyRun, work: _Pass, draft: _PageDraft, todo):
    """Splits each run of todo at its places, in the stream that draws it."""
    # new MCIDs avoid every number on the page (its content, every form it reaches, both indexes), since pdfplumber
    # and verify key characters by (page, MCID), and land past the target stream's index array (review 09, R4)
    used = (
        set(_page_forms(run, draft.pno)['sources'])
        | mcsplit.drawn_mcids(draft.pins, draft.res)
        | work.owned_on[draft.pno]
        | work.fowned_on[draft.pno]
    )
    draft.nxt = [max(used | {-1}) + 1]
    draft.bidx = {}  # review 05 M2: each stream's BDCs indexed once, positions kept up to date
    draft.sstate = {}  # round 21: each stream's scan state kept from one split to the next

    for m, parts in sorted(todo.items()):
        _split_one(run, work, draft, m, parts)


def _hint(draft: _PageDraft, k, m):  # (split_run checks the hint and scans the stream itself if it is off)
    if k not in draft.bidx:
        draft.bidx[k] = mcsplit.bdc_index(draft.streams[k], _sres(draft, k))
    return draft.bidx[k].get(m)


def _shifted(draft: _PageDraft, k, end, d):
    if d and k in draft.bidx:
        for mm, pos in draft.bidx[k].items():
            if pos > end:
                draft.bidx[k][mm] = pos + d


def _split_one(run: ApplyRun, work: _Pass, draft: _PageDraft, m, parts):
    """One run split at its places, or the reason why not."""
    k = _key_of(run, draft, m)
    if k == 'unknown':
        draft.refused[_unit(draft.job, m)] = "the text's place in the content was not found"
        return
    arr = pt_arr(run, draft.pno) if k is None else pt_form_arr(run, draft.fobj[k])
    if arr is None:
        draft.refused[_unit(draft.job, m)] = 'page has no tag-tree index' if k is None else 'the form has no tag entry'
        return
    draft.nxt[0] = max(draft.nxt[0], len(arr))

    def new_mcid(arr=arr):
        while draft.nxt[0] < len(arr) and arr[draft.nxt[0]] is not None:
            draft.nxt[0] += 1
        m_ = draft.nxt[0]
        draft.nxt[0] += 1
        assert m_ >= len(arr) or arr[m_] is None, 'a new MCID would land on a used index entry'
        return m_

    fonts = draft.res.get('/Font') if k is None else (draft.fobj[k].get('/Resources') or draft.res).get('/Font')
    rc_texts = [c['text'] for c in run_chars(run, draft.pno, m)]
    # #224: the run holds words in the hidden font: its places by the characters it has now
    if run._RUN_MAP.get((draft.pno, m)):
        rc_texts = now_chars(run, draft.pno, m)
        now_, bad = [], None
        for p in parts:
            g = now_cut(run, draft.pno, m, p['first'], p['last'])
            if g:
                now_.append(dict(p, first=g[0], last=g[1], text=''.join(rc_texts[g[0] : g[1] + 1])))
            elif 'phrase' in p or p.get('hyphen') is not None:
                bad = 'a boundary falls inside a corrected word'
            else:
                draft.skipped.setdefault(_unit(draft.job, m), []).append(
                    (m, p, 'a boundary falls inside a corrected word')
                )
        if bad:
            draft.refused[_unit(draft.job, m)] = bad
            return
        parts = now_
        if not parts:
            return
    skip_w = {i for i, p in enumerate(parts) if 'phrase' in p or p.get('hyphen') is not None}
    wid_cuts = mcsplit.widen_cuts(
        draft.streams[k],
        fonts,
        m,
        [(p['first'], p['last']) for p in parts],
        rc_texts,
        res=_sres(draft, k),
        hint=_hint(draft, k, m),
        state=draft.sstate.setdefault(k, {}),
        skip=skip_w,
    )
    cur_parts = [
        dict(p, first=nf, last=nl, text=''.join(rc_texts[nf : nl + 1])) if (nf, nl) != (p['first'], p['last']) else p
        for p, (nf, nl) in zip(parts, wid_cuts)
    ]
    orig_parts = list(parts)
    dropped_here = []
    ins2, pieces = _cut_run(work, draft, k, m, fonts, cur_parts, orig_parts, dropped_here, rc_texts, new_mcid)
    if ins2 is None:
        return
    if dropped_here:
        draft.skipped.setdefault(_unit(draft.job, m), []).extend(dropped_here)
    ins2 = _drop_inner_marks(run, draft, k, m, ins2, pieces, cur_parts)
    draft.streams[k] = ins2
    draft.changed.add(k)
    draft.plans.append((m, pieces, cur_parts))


def _cut_run(work: _Pass, draft: _PageDraft, k, m, fonts, cur_parts, orig_parts, dropped_here, rc_texts, new_mcid):
    """The stream with run m cut, and its pieces. A place that cannot be cut goes to dropped_here, and the rest is tried again. (None, None): refused."""
    ins2 = pieces = None
    while cur_parts:
        try:
            sp_ = []
            # #180: a spoken word across text objects
            ins2, pieces = mcsplit.split_run(
                draft.streams[k],
                fonts,
                m,
                [(p['first'], p['last']) for p in cur_parts],
                new_mcid,
                expect_n=len(rc_texts),
                res=_sres(draft, k),
                hint=_hint(draft, k, m),
                span=sp_,
                state=draft.sstate.setdefault(k, {}),
                cross={i for i, p in enumerate(cur_parts) if p.get('cross')},
            )
            if sp_:
                _shifted(draft, k, sp_[1], sp_[2])
            break
        except mcsplit.Refuse as e:
            if (
                e.cut is not None
                and 0 <= e.cut < len(cur_parts)
                and cur_parts[e.cut].get('ask')
                and 'two text objects' in str(e)
            ):
                # #227: it could be cut, once a person settles its language
                e = mcsplit.Refuse(langreq.CODE_WHY, e.cut)
            # #223 M1 part 2: when one single-run place can't be cut, drop just that place and retry the run
            if (
                e.cut is not None
                and 0 <= e.cut < len(cur_parts)
                and 'phrase' not in cur_parts[e.cut]
                and cur_parts[e.cut].get('hyphen') is None
                and len(cur_parts) > 1
            ):
                dropped_here.append((m, orig_parts.pop(e.cut), str(e)))
                cur_parts.pop(e.cut)
                continue
            draft.refused[_unit(draft.job, m)] = str(e)
            if e.cut is not None and e.cut < len(cur_parts) and cur_parts[e.cut].get('hyphen') is not None:
                # review 04 M5: the spoken phrase whose own cut failed
                work.blame[_unit(draft.job, m)] = cur_parts[e.cut]['hyphen']
            ins2 = None
            break
    return ins2, pieces


def _drop_inner_marks(run: ApplyRun, draft: _PageDraft, k, m, ins2, pieces, cur_parts):
    """Takes the /Lang out of the marks of the pieces that stand inside a phrase, between its first and its last segment."""
    # the blank pieces a phrase's split leaves inside it (after its first segment, before its last) lose their /Lang too
    for k_, (mc, kind, ci) in enumerate(pieces):
        if kind != 'span' or 'phrase' not in cur_parts[ci]:
            continue
        ph = PHR(run, cur_parts[ci]['phrase'])
        if 'hyphen' in ph and not ph.get('lang') and ph.get('case') != 'B':
            continue  # #176 M2: a pair with no language keeps the book's marks
        pos_ = [sm for sm, _, _, _ in ph['segs']].index(m)
        inner = pieces[k_ + 1 :] if pos_ < len(ph['segs']) - 1 else []
        inner += pieces[:k_] if pos_ > 0 else []
        for mc2, kind2, _ in inner:
            if kind2 == 'run':
                ins2, ch = mcsplit.drop_lang(ins2, mc2, res=_sres(draft, k))
                draft.dropped += ch
    return ins2


def _edit(run: ApplyRun, work: _Pass, pno, active=None):
    """(new contents or None, plans, marks edits, {unit: why refused}, {unit: [(mcid, orig_part, why), ...]}) for page pno:
    the marks edits, and the splits and phrase groups of the `active` units (all when None). new: {'page': a content stream
    or None, 'forms': {form objgen: content bytes}}: a run is edited in the stream that draws it (#165), each parsed from its
    original content. `skipped` holds single-run places dropped from a run whose remaining places still split cleanly."""
    draft = _PageDraft(pno)
    page, draft.job = run.pages[draft.pno - 1], work.jobs[draft.pno]
    draft.act = _units(work, draft.pno) if active is None else set(active)
    try:
        draft.pins = _parsed(run, page)
    except Exception:
        return None, [], 0, {u: 'page content not readable' for u in draft.act}, {}
    draft.res = _inherited(page, '/Resources') or {}
    draft.streams, draft.fobj, draft.changed = {None: draft.pins}, {}, set()

    _drop_marks(run, draft)
    draft.plans, draft.refused, draft.skipped = [], {}, {}
    todo = {}
    for m, ps in draft.job['split'].items():
        if _unit(draft.job, m) not in draft.act:
            continue
        ps = [p for p in ps if _on(run, p)]
        if ps:
            todo[m] = ps
    if todo:
        _split_runs(run, work, draft, todo)
    if not draft.changed:
        return None, draft.plans, draft.dropped, draft.refused, draft.skipped
    new = {
        'page': run.pdf.make_stream(pikepdf.unparse_content_stream(draft.streams[None]))
        if None in draft.changed
        else None,
        'forms': {og: pikepdf.unparse_content_stream(draft.streams[og]) for og in draft.changed if og is not None},
    }
    return new, draft.plans, draft.dropped, draft.refused, draft.skipped


def _settle(run: ApplyRun, work: _Pass, pno, active=None):
    """edit(), with every group a split refused taken out whole and the page edited again without it. A group that holds
    a pair is first tried again with its pairs taken out (#176, review 03 H1.1)."""
    act = _units(work, pno) if active is None else set(active)
    while True:
        new, plans, dropped, refused, skipped = _edit(run, work, pno, act)
        bad = {u for u in refused if u[0] == 'g' and u in act}
        if not bad:
            return new, plans, dropped, refused, act, skipped
        for u in bad:
            ons = _on_pairs(run, work, pno, u)
            h_ = work.blame.pop(u, None)
            if h_ is not None and run.HY_ON.get(h_):
                hy_off(run, h_, refused[u])  # review 04 M5: only the phrase whose cut failed
            elif ons:
                for ph in splits_first(ons):
                    hy_off(run, ph['hyphen'], refused[u])  # #177: a split word goes before a line-end pair
            else:
                _refuse_unit(run, work, pno, u, refused[u])
                act.discard(u)


def _take_back(run: ApplyRun, pno, why):
    """The page keeps its original content (review 09, L3): tag_run's whole-run tags on it are taken back out of the tree
    and listed as refused, and a publisher's /Lang that remove_existing took off an element is put back, since the marks
    edits they rely on are not written."""
    for (pg_, m), (kind, o, x, f) in list(run._LANG_UNDO.items()):
        if pg_ != pno:
            continue
        if (x[1] if kind == 'wrap' else o).objgen in run.parent_of and run.parent_of[
            (x[1] if kind == 'wrap' else o).objgen
        ].objgen in run.PAIR_SPANS:
            continue  # review 05 L3: a half a first-pass pair Span holds; the pair keeps the language
        if kind == 'lang':
            if x is None:
                del o['/Lang']
            else:
                o.Lang = pikepdf.String(x)
        else:
            old, sp = x
            ks = kids(run, o)  # sp: the Span tag_run wrote, not the run's owner now (review 15, L1)
            i = next((j for j, k in enumerate(ks) if is_elem(run, k) and same(k, sp)), None)
            # still only the run's kid (its MCID, or an MCR naming it)? A link wrapped inside it holds the Link instead
            sk = kids(run, sp)
            only = len(sk) == 1 and (
                (isinstance(sk[0], int) and sk[0] == m)
                or (
                    isinstance(sk[0], pikepdf.Dictionary)
                    and str(sk[0].get('/Type')) == '/MCR'
                    and sk[0].get('/MCID') == m
                )
            )
            # moved since (links, section moves), or holding more than the run: it stays, without its language, and is refused
            # like the others (review 11 L1; review 17 L1-b: unwrapping would drop the Link and name the run twice)
            if i is None or not only:
                if '/Lang' in sp:
                    del sp['/Lang']
            else:
                ks[i] = old
                set_kids(run, o, ks)
                pt_set(run, pno, m, o, f)
                index_set(run, pno, m, o, f)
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
                # review 27 L1: the rule's run taken back: its word forms' places too
                run.LANG['local_rule_places'].remove(x)
                # review 31 L1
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
        del run._LANG_UNDO[(pg_, m)]
    for t in [t for t in run._LANG_UNSET if t[0] == pno]:
        _pg, m, el, val, how = t
        if el is not None:
            el.Lang = pikepdf.String(val)
            unok(run, 'language: a tag in the PDF removed')
        key = 'existing_removed' if how == 'remove' else 'existing_kept'
        run.LANG[key] = run.LANG.get(key, 1) - 1
        lang_refuse(run, pno, m, why, {'text': mc_text(run, pno, m), 'lang': val}, source='removal')
        run._LANG_UNSET.remove(t)


def _item(run: ApplyRun, pno, new, old):  # the page drawn with its new content, and its forms' (#165)
    if new is None:
        return (run.pages[pno - 1], old)
    return (run.pages[pno - 1], new['page'] if new['page'] is not None else old, new['forms'])


def _formed(new):
    return bool(new and new['forms'])


def _read_test_hooks(work: _Pass):
    """The failures that tests ask for."""
    # tests only: 'page:mcid', a split of that run "looks different"
    work.hook = settings.text('APPLY_TEST_PIXEL_FAIL_RUN')
    work.hook = tuple(int(x) for x in work.hook.split(':')) if re.fullmatch(r'\d+:\d+', work.hook) else None
    # tests only: that page "looks different" whatever is on it (review 09, L3)
    work.page_hook = settings.text('APPLY_TEST_PIXEL_FAIL_PAGE')
    # tests only: 'page:mcid', a split of that run "reads differently" (R7)
    work.thook = settings.text('APPLY_TEST_TEXT_FAIL_RUN')
    work.thook = tuple(int(x) for x in work.thook.split(':')) if re.fullmatch(r'\d+:\d+', work.thook) else None
    # tests only: the page whose pair and language splits differ together
    work.bhook = settings.text('APPLY_TEST_PAIR_WITH_LANG')
    # tests only: places that "look different" when all are cut ('a+b|c')
    work.chook = [set(x.split('+')) for x in settings.text('APPLY_TEST_CUT_FAIL').split('|') if x]
    # tests only: the joined spelling of a pair whose split "looks different"
    work.phook = settings.text('APPLY_TEST_PAIR_FAIL')


def _squash(t):
    return re.sub(r'\s+', '', t or '')


def _check(run: ApplyRun, work: _Pass, pno, img, plans, text=None, form_edit=False):
    """None when the page draws the same and, where a form was edited, reads the same; else 'look' or 'read'. A form's
    text is often invisible (3 Tr), so a broken split there draws nothing a pixel check can see (review 09, R7). The text
    is compared with all whitespace removed: pdfium may read a space or line break where a run was split, with nothing
    added, lost or moved (review 11 §2; Patrick: counted in the log, never a refusal)."""
    if work.page_hook == str(pno):
        return 'look'
    if form_edit:
        if _squash(text) != _squash(work.before_text.get(pno)):
            return 'read'
        if work.thook and work.thook[0] == pno and any(m == work.thook[1] for m, _, _ in plans):
            return 'read'
    if not _same_image(work.before[pno], img) or (
        work.hook and work.hook[0] == pno and any(m == work.hook[1] for m, _, _ in plans)
    ):
        return 'look'
    if work.phook and any(
        p_.get('hyphen') is not None and run._HY_BY[p_['hyphen']]['spoken'] == work.phook
        for _m, _pcs, parts_ in plans
        for p_ in parts_
    ):
        return 'look'  # tests only: a pair's split "looks different" (review 03 H1)
    if work.chook:
        cut_ = {
            PHR(run, p_['phrase']).get('form') if 'phrase' in p_ else p_.get('text')
            for _m, _pcs, parts_ in plans
            for p_ in parts_
        }
        if any(x <= cut_ for x in work.chook):
            return 'look'
    if (
        work.bhook == str(pno)
        and any(p_.get('hyphen') is not None for _m, _pcs, ps_ in plans for p_ in ps_)
        and any(p_.get('hyphen') is None for _m, _pcs, ps_ in plans for p_ in ps_)
    ):
        return 'look'  # tests only: a pair and a language place, each fine alone, differ together (review 05 M1)
    return None


def _note_spacing(work: _Pass, pno, text, form_edit):
    if (
        form_edit
        and text is not None
        and text != work.before_text.get(pno)
        and _squash(text) == _squash(work.before_text.get(pno))
    ):
        work.spacing.append(pno)


def _alone(run: ApplyRun, work: _Pass, pno, old, us):
    tt = []
    trial = [_edit(run, work, pno, {u}) for u in us]
    ims = _render_pages(run, [_item(run, pno, t[0], old) for t in trial], texts=tt)
    return {u: _check(run, work, pno, im, t[1], tx, _formed(t[0])) for u, im, tx, t in zip(us, ims, tt, trial)}


def _cuts_of(run: ApplyRun, work: _Pass, pno, u):
    """A unit's language places, in reading order: a place across runs is one cut, with every part it has in the unit's
    runs, so it is kept or left out whole. [(where, the place or phrase, every record of it)]"""
    job = work.jobs[pno]
    ms = job['groups'][u[1]]['runs'] if u[0] == 'g' else [u[1]]
    out = [
        ((m, p['first'], p['last']), p, [p])
        for m in ms
        for p in job['split'].get(m, [])
        if 'phrase' not in p and p.get('hyphen') is None and _on(run, p)
    ]
    for ph in job['groups'][u[1]]['phrases'] if u[0] == 'g' else []:
        if 'hyphen' not in ph and _on(run, ph):
            out.append(
                (
                    tuple(ph['segs'][0][:3]),
                    ph,
                    [ph] + [p for m in ms for p in job['split'].get(m, []) if p.get('phrase') == ph['gid']],
                )
            )
    return sorted(out, key=lambda c: c[0])


def _keep_passing(run: ApplyRun, work: _Pass, pno, old, u):
    """#227: a unit that looks different is tried again with fewer of its cuts, each time built from the page's original
    content: every cut alone, then those that pass together, or one by one in reading order when together they differ.
    The others are left out (cut_off) and returned with their reasons; None when nothing passes, or when leaving a place
    out would stop #172 trying its words in a run that is now cut."""
    cs = _cuts_of(run, work, pno, u)
    if len(cs) < 2:
        return None

    def off(keep):
        for i, c in enumerate(cs):
            for x in c[2]:
                if i in keep:
                    x.pop('cut_off', None)
                else:
                    x['cut_off'] = True

    def tried(sets):
        got = []
        for s in sets:
            off(s)
            got.append(_edit(run, work, pno, {u}))
        tt = []
        ims = _render_pages(run, [_item(run, pno, t[0], old) for t in got], texts=tt)
        run.LANG['cut_trials'] = run.LANG.get('cut_trials', 0) + len(got)
        return [t[3].get(u) or _check(run, work, pno, im, t[1], tx, _formed(t[0])) for t, im, tx in zip(got, ims, tt)]

    why = dict(enumerate(tried([{i} for i in range(len(cs))])))
    ok_ = [i for i, w in why.items() if w is None]
    kept = set(ok_)
    if ok_ and (len(ok_) == len(cs) or tried([kept])[0] is not None):
        kept = {ok_[0]}
        for i in ok_[1:]:
            w = tried([kept | {i}])[0]
            if w is None:
                kept.add(i)
            else:
                why[i] = w
    out = [(i, c) for i, c in enumerate(cs) if i not in kept]
    runs = {
        m
        for i in kept
        for m in ([m for m, *_ in cs[i][1]['segs']] + list(cs[i][1]['blank']) if 'segs' in cs[i][1] else [cs[i][0][0]])
    }
    again_ = [
        c[1] for _, c in out if 'segs' in c[1] and not run.FB['second'] and fallback_groups(c[1]['place']) is not None
    ]
    if (
        not kept
        or any(runs & ({m for m, *_ in ph['segs']} | set(ph['blank'])) for ph in again_)
        or (again_ and any('hyphen' in ph for ph in work.jobs[pno]['groups'][u[1]]['phrases']))
    ):
        off(set(range(len(cs))))
        return None
    off(kept)
    run.LANG.setdefault('kept_cuts', []).append({'page': pno, 'kept': len(kept), 'of': len(cs)})
    return [(c, work.WHY.get(why[i], why[i])) for i, c in out]


def _retry_page(run: ApplyRun, work: _Pass, pno):
    """A page that draws differently is tried again unit by unit, and what fails is left out. If it still differs, it gets its content back."""
    fe = _formed(work.edited[pno][1])
    why0 = _check(run, work, pno, work.after[pno], work.edited[pno][2], work.after_text[pno], fe)
    if why0 is None:
        _note_spacing(work, pno, work.after_text[pno], fe)
        return
    old, _, plans, _, act, _ = work.edited[pno]
    # tried again unit by unit (#176 M2: pairs only, in its record)
    (run.LANG if _lang_in(run, work, pno, act) else run.HYR)['retried_pages'].append(pno)
    us = sorted(act, key=unit_order)
    why_of = _alone(run, work, pno, old, us)
    again = [u for u in us if why_of[u] is not None and _on_pairs(run, work, pno, u)]
    taken = {}
    for u in again:  # review 03 H1.1: a unit that differs with its pairs is tried without them
        offs = splits_first(_on_pairs(run, work, pno, u))
        taken[u] = [ph for ph in offs if ph.get('kind') == 'split']  # (#177: its split words first)
        for ph in offs:
            hy_off(run, ph['hyphen'], work.WHY[why_of[u]])
    if again:
        why_of.update(_alone(run, work, pno, old, again))
    # still differs without its split words: its pairs go, and the split words come back (review 04 M5)
    again2 = [u for u in again if why_of[u] is not None and _on_pairs(run, work, pno, u)]
    for u in again2:
        for ph in _on_pairs(run, work, pno, u):
            hy_off(run, ph['hyphen'], work.WHY[why_of[u]])
        for ph in taken.get(u, []):
            hy_on(run, ph['hyphen'])
    if again2:
        why_of.update(_alone(run, work, pno, old, again2))
    # and if it still differs, they go again
    again3 = [u for u in again2 if why_of[u] is not None and _on_pairs(run, work, pno, u)]
    for u in again3:
        for ph in _on_pairs(run, work, pno, u):
            hy_off(run, ph['hyphen'], work.WHY[why_of[u]])
    if again3:
        why_of.update(_alone(run, work, pno, old, again3))
    left = []  # #227: the cuts left out of a unit that keeps its others
    for u in us:
        if why_of[u] is None:
            continue
        out = _keep_passing(run, work, pno, old, u)
        if out is not None:
            why_of[u] = None
            left += out
    good = {u for u, w in why_of.items() if w is None}
    last = why0
    # review 05 M1: the units that drew the same alone, then the same with every pair taken out (what they
    # stood in for back in), then nothing
    for keep in (good, 'no pairs', set()):
        if keep == 'no pairs':
            ons = [ph for u in good for ph in _on_pairs(run, work, pno, u)]
            if not ons:
                continue
            for ph in ons:
                hy_off(run, ph['hyphen'], work.WHY[last])
            keep = good
        new, plans2, dropped, refused2, act2, skipped2 = _settle(run, work, pno, keep)
        act2 = {u for u in act2 if u not in refused2}
        tx = []
        img = _render_pages(run, [_item(run, pno, new, old)], texts=tx)[0] if new is not None else work.before[pno]
        w = _check(run, work, pno, img, plans2, tx[0] if tx else work.before_text[pno], _formed(new))
        if w is None:
            _note_spacing(work, pno, tx[0] if tx else None, _formed(new))
            work.edited[pno] = (old, new, plans2, dropped, act2, skipped2)
            break
        last = w
    else:
        work.edited[pno] = (old, None, [], 0, set(), {})
        (run.LANG if _lang_in(run, work, pno, act) else run.HYR)['restored_pages'].append(pno)
        _take_back(run, pno, work.WHY[last])  # even the marks-only page differs: no tag on it may rely on its marks
    for u in act - work.edited[pno][4]:
        _refuse_unit(run, work, pno, u, work.WHY[why_of.get(u) or last])
    for (where, x, _), why in left:
        if 'segs' in x:
            _refuse_phrase(run, pno, x, why)
        else:
            lang_refuse(run, pno, where[0], why, x)


def _group_order_ok(run: ApplyRun, work: _Pass, job, g, pno):
    """Each phrase's runs still in its element's /K, in order, with only blank runs between (links, section moves and
    figure order may have moved entries since op_language)."""
    for ph in job['groups'][g]['phrases']:
        why = _phrase_moved(run, ph, pno) if _on(run, ph) else None
        if why == IN_A_LINK:
            work.LINK_LOST.add((pno, g))
        if why is not None:
            return False
    return True


def _phrase_moved(run: ApplyRun, ph: dict[str, Any], pno: int) -> str | None:
    """Why a phrase can't be written at its place any more, or None."""
    o, sk = ph['owner'], ph['stream']
    chil = ph.get('children') or {}  # #170: a child tag's runs sit in the child, which sits in the owner
    ks = kids(run, o)
    seq = [m for m, _, _, _ in ph['segs']]
    if 'hyphen' in ph:  # the publisher's hyphen Span between the halves
        mid = [m for ms_ in chil.values() for m in ms_ if m not in seq]
        seq = seq[:1] + mid + seq[1:]
    idx = [_slot_of(run, pno, m, o, ks, chil, sk) for m in seq]
    if None in idx or any(x is None for t in idx for x in t) or any(b_ <= a_ for a_, b_ in zip(idx, idx[1:])):
        return ENTRY_MOVED
    for (i0, _), (i1, _) in zip(idx, idx[1:]):
        for k in ks[i0 + 1 : i1]:
            kk = kid_key(run, o, k, pno)
            if kk is None or kk[0] != sk or kk[1] not in ph['blank']:
                return ENTRY_MOVED
    # review 09 M1: a half under a Link (links ran after planning); step 6: a heading group planned in its own Link is the
    # one exception
    if 'hyphen' in ph:
        n_ = o
        for _ in range(200):
            if n_ is None or not is_elem(run, n_):
                break
            if mapped(run, S(n_)) == 'Link' and not in_its_link(run, n_, o, ph.get('kind')):
                return IN_A_LINK
            n_ = run.parent_of.get(n_.objgen)
    return None


def _moved(run: ApplyRun, work: _Pass, pno: int, plans: list, groups_on: list) -> tuple[list[int], list]:
    """(the split runs without a tag entry, the groups with a phrase that isn't at its place any more)."""
    lost = [
        m
        for m, _, _ in plans
        if pno in work.lose
        or elem_of(run, pno, m) is None
        or mc_entry_index(run, elem_of(run, pno, m), pno, m, stream_key(run._STREAM.get((pno, m)))) is None
    ]
    work.LINK_LOST.clear()
    job = work.jobs[pno]
    return lost, [g for g in groups_on if pno in work.lose or not _group_order_ok(run, work, job, g, pno)]


def _without_moved_words(run: ApplyRun, work: _Pass, pno: int, act: set, old: Any, lost: list, groups_on: list):
    """Only the joined words (split inside a line, or broken at its end) whose own text moved are taken out, and the page is edited and drawn
    again with the others: _without_pairs' answer. None when nothing can be saved that way: a place with a language moved too, or
    the page draws differently."""
    if pno in work.lose:
        return None
    moved = []
    for g in groups_on:
        for ph in work.jobs[pno]['groups'][g]['phrases']:
            if not _on(run, ph):
                continue
            why = _phrase_moved(run, ph, pno)
            if why is None and any(m in lost for m, *_ in ph['segs']):
                why = ENTRY_MOVED
            if why is not None and 'hyphen' not in ph:
                return None
            if why is not None:
                moved.append((ph, why))
    if not moved:
        return None
    for ph, why in moved:
        hy_off(run, ph['hyphen'], why)
    return _drawn_again(run, work, pno, act, old)


def _without_pairs(run: ApplyRun, work: _Pass, pno, act, old, why):
    """review 03 H1.1 at the last checks: every pair on the page taken out, the page edited again and drawn again.
    (new, plans, dropped, act, skipped) when it still draws the same, else None."""
    for u in act:
        for ph in _on_pairs(run, work, pno, u):
            hy_off(run, ph['hyphen'], why)
    return _drawn_again(run, work, pno, act, old)


def _drawn_again(run: ApplyRun, work: _Pass, pno, act, old):
    """The page edited and drawn again after some of its phrases were taken out."""
    new2, plans2, dropped2, refused2, act2, skipped2 = _settle(run, work, pno, act)
    for u, w in refused2.items():
        if u[0] == 'r':
            _refuse_unit(run, work, pno, u, w)
    act2 = {u for u in act2 if u not in refused2}
    if new2 is not None:
        if pno not in work.before:
            bt2 = []
            work.before[pno] = _render_pages(run, [(run.pages[pno - 1], old)], texts=bt2)[0]
            work.before_text[pno] = bt2[0]
        tx = []
        img = _render_pages(run, [_item(run, pno, new2, old)], texts=tx)[0]
        if _check(run, work, pno, img, plans2, tx[0], _formed(new2)) is not None:
            return None
    return new2, plans2, dropped2, act2, skipped2


def _join_spaces_on(run: ApplyRun, pno: int) -> list[int]:
    """The planned Spans of a page that only add a missing space to a joined heading (lib/apply_joinspace.py)."""
    return [
        ph['hyphen']
        for ph in run._HY_PHRASES
        if ph['page'] == pno and ph.get('join_space') and run.HY_ON.get(ph['hyphen'])
    ]


def _try_join_spaces(run: ApplyRun, work: _Pass) -> None:
    """The pages with such Spans, edited and drawn once before anything counts. Where one of them can't be cut, or the page doesn't come out the same, they
    are taken out and the page is gathered again, so that its languages and joined words are worked out as if no space had been planned: none of them
    gives way to a space, at any check below."""
    pages = [pno for pno in sorted({ph['page'] for ph in run._HY_PHRASES}) if _join_spaces_on(run, pno)]
    if not pages:
        return
    unknown = run.LANG.get('marks_stream_unknown')
    edits = {pno: _edit(run, work, pno) for pno in pages}
    work.blame.clear()
    if unknown is not None:
        run.LANG['marks_stream_unknown'] = unknown
    else:
        run.LANG.pop('marks_stream_unknown', None)
    drawn = [pno for pno in pages if edits[pno][0] is not None]
    old = {pno: run.pages[pno - 1].obj.get('/Contents') for pno in drawn}
    texts: list[str] = []
    items = [(run.pages[pno - 1], old[pno]) for pno in drawn] + [
        _item(run, pno, edits[pno][0], old[pno]) for pno in drawn
    ]
    images = _render_pages(run, items, texts=texts)
    for n, pno in enumerate(drawn):
        work.before[pno], work.before_text[pno] = images[n], texts[n]
    for pno in pages:
        new, plans, _dropped, refused, skipped = edits[pno]
        why = next((w for u, w in refused.items() if u[0] == 'g'), None)
        if why is None and any(u[0] == 'g' for u in skipped):
            why = work.WHY['look']
        if why is None and new is not None:
            n = len(drawn) + drawn.index(pno)
            why = work.WHY.get(_check(run, work, pno, images[n], plans, texts[n], _formed(new)))
        if why is not None:
            forget_plan(run, _join_spaces_on(run, pno), why)
            _gather_jobs(run, work, pno)


def _page_has_pairs(run: ApplyRun, work: _Pass, pno, act):
    return any(_on_pairs(run, work, pno, u) for u in act)


def _finish_page(run: ApplyRun, work: _Pass, pno):
    """The last checks of one page's tag entries, then its plan, then all of it written: once more without its pairs when a check fails."""
    old, new, plans, dropped, act, skipped = work.edited[pno]
    job = work.jobs[pno]
    for attempt in (0, 1):
        groups_on = sorted((u[1] for u in act if u[0] == 'g'), key=gid_order)
        if new is None and not groups_on:
            break
        # resolve every run's tag entry before the page's content is written (review 06, M6): a run whose entry moved
        # since op_language (links, section moves, figure order) is refused, and the page keeps only its marks edits
        lost, lost_g = _moved(run, work, pno, plans, groups_on)
        # a joined word that moved is taken out by itself first: each turn leaves fewer of them, and the last one has none to take out
        while (lost or lost_g) and (r_ := _without_moved_words(run, work, pno, act, old, lost, groups_on)) is not None:
            new, plans, dropped, act, skipped = r_
            groups_on = sorted((u[1] for u in act if u[0] == 'g'), key=gid_order)
            lost, lost_g = _moved(run, work, pno, plans, groups_on)
        if new is None and not groups_on:
            break
        # review 04 §5.2 D: a link refusal says so
        moved_why = (
            IN_A_LINK if lost_g and not lost and all((pno, g) in work.LINK_LOST for g in lost_g) else ENTRY_MOVED
        )
        if (lost or lost_g) and attempt == 0 and _page_has_pairs(run, work, pno, act):
            r_ = _without_pairs(run, work, pno, act, old, moved_why)
            if r_ is not None:
                new, plans, dropped, act, skipped = r_
                continue
        if lost or lost_g:
            for u in act:
                _refuse_unit(run, work, pno, u, moved_why)
            new, plans, dropped, _, skipped = _edit(run, work, pno, set())
            groups_on = []
            act = set()
            if new is None:
                break
        try:  # first the page's whole plan, with nothing in the tree changed yet (review 08, L1)
            built, pair_plans, phrase_plans = _plan_page(run, work, pno, job, plans, groups_on)
        # one page's failure stays on that page (review 06, M6; review 09 §2): every split and phrase on it refused, and only its
        # marks edits written, as on the lost-entry path, so tag_run's and remove_existing's tags hold
        except Exception as e:
            # the spaces of joined headings go before anything else, and the page is planned again with all the rest
            if spaces := _join_spaces_on(run, pno):
                for hid in spaces:
                    hy_off(run, hid, 'the page could not be planned')
                if (r_ := _drawn_again(run, work, pno, act, old)) is not None:
                    work.edited[pno] = (old, *r_)
                    return _finish_page(run, work, pno)
            # review 03 H1.1: first the page again with its pairs taken out
            if attempt == 0 and _page_has_pairs(run, work, pno, act):
                r_ = _without_pairs(run, work, pno, act, old, 'the page could not be planned')
                if r_ is not None:
                    new, plans, dropped, act, skipped = r_
                    continue
            (run.LANG if _lang_in(run, work, pno, act) else run.HYR)['restored_pages'].append(pno)
            for u in act:
                _refuse_unit(run, work, pno, u, 'the page could not be planned')
            run.log['failed'].append(
                {'op': f'fix_language_parts page {pno}', 'error': f'{type(e).__name__}: {e}'[:300]}
            )
            new, _p, dropped, _r, _sk = _edit(run, work, pno, set())
            if new is not None:
                write_new(run, pno, new)
                run.LANG['marks_lang_removed'] += dropped
            break
        # then all of it: the content (page and form), each owner's /K, the index, the records
        _write_page(run, work, pno, new, dropped, act, skipped, built, pair_plans, phrase_plans)
        break


def _plan_page(run: ApplyRun, work: _Pass, pno, job, plans, groups_on):
    """The page's whole plan, with nothing in the tree changed yet: (built, pair_plans, phrase_plans)."""
    built = []  # (owner, entry index, its new kids, [(mcid, element)], [Span records], run, pieces)
    # phrase id -> {run: its phrase pieces' MCIDs, in order (#180: one per text object a
    # crossing cut reaches)}
    phrase_mc = collections.defaultdict(dict)
    if settings.text('APPLY_FAIL_LANG_PAGE') == str(pno):
        raise RuntimeError('test: a failure while the page is planned')  # tests only
    for m, pieces, parts in plans:
        _plan_run(run, pno, m, pieces, parts, phrase_mc, built)
    # (phrase, its tokens from first to last, as they will stand in the owner's /K)
    pair_plans, phrase_plans = [], []
    pair_inside = {}
    for g in groups_on:
        for ph in job['groups'][g]['phrases']:
            if 'hyphen' not in ph or not _on(run, ph):
                continue
            if pno in work.hy_fail:
                raise RuntimeError("test: a pair's plan fails")  # tests only
            inside = _phrase_tokens(run, pno, plans, built, phrase_mc, pair_inside, ph, ())
            pair_inside[ph['hyphen']] = inside
            pair_plans.append((ph, inside))
    for g in groups_on:
        for ph in job['groups'][g]['phrases']:
            if 'hyphen' in ph or not _on(run, ph):
                continue
            inner = [h for h in ph.get('pairs') or [] if run.HY_ON.get(h) and h in pair_inside]
            inside = _phrase_tokens(run, pno, plans, built, phrase_mc, pair_inside, ph, inner)
            phrase_plans.append((ph, inside))
    return built, pair_plans, phrase_plans


def _plan_run(run: ApplyRun, pno, m, pieces, parts, phrase_mc, built):
    """One split run: what its pieces become in its owner's /K."""
    o, f = elem_of(run, pno, m), run._STREAM[(pno, m)]
    i = mc_entry_index(run, o, pno, m, stream_key(f)) if o is not None else None
    if i is None:
        raise ValueError(f'run {m}: its tag entry is gone')
    tmpl = kids(run, o)[i]  # the kid the pieces replace: int, page MCR, or /MCR … /Stm (#165)
    new_k, maps, recs = [], [], []
    part_span = {}  # #227: a place cut across text objects is one Span over its pieces, in order
    for mc, kind, ci in pieces:
        # a phrase's piece, or a pair's (#176 M2: 'phrase' names either)
        if kind == 'run' or 'phrase' in parts[ci]:
            new_k.append(kid_for(run, pno, mc, f, tmpl))
            maps.append((mc, o))
            if kind != 'run':
                phrase_mc[parts[ci]['phrase']].setdefault(m, []).append(mc)
        else:
            part = parts[ci]
            if ci in part_span:
                sp, r_ = part_span[ci]
                set_kids(run, sp, kids(run, sp) + [mc if f is None else kid_for(run, pno, mc, f, tmpl)])
                maps.append((mc, sp))
                r_.setdefault('mcids', [r_['mcid']]).append(mc)
                continue
            # not in any /K until written below
            sp = new_elem(
                run,
                'Span',
                o,
                [mc if f is None else kid_for(run, pno, mc, f, tmpl)],
                pg=pno,
                Lang=pikepdf.String(part['lang']),
            )
            new_k.append(sp)
            maps.append((mc, sp))
            # review 25 C
            recs.append(
                {
                    'page': pno,
                    'mcid': mc,
                    'lang': part['lang'],
                    'text': part['text'],
                    'whole': False,
                    **({'key': part['key'], 'pid': part.get('pid')} if part.get('key') else {}),
                }
            )
            part_span[ci] = (sp, recs[-1])
            if run._SP_PENDING:
                # #180: what a late fallback may take back
                run.WROTE[sp.objgen] = ('lang', [recs[-1]], f)
    built.append((o, i, new_k, maps, recs, m, pieces, f))


def _write_page(run: ApplyRun, work: _Pass, pno, new, dropped, act, skipped, built, pair_plans, phrase_plans):
    """The page's content, each owner's /K, the index and the records."""
    write_new(run, pno, new)
    run.LANG['marks_lang_removed'] += dropped
    for u_ in sorted(act, key=unit_order):
        for m_, p_, why_ in skipped.get(u_, ()):
            lang_refuse(run, pno, m_, why_, p_)
    kc = {}  # review 05 M2: each owner's /K edited as a list, written once at the page's end
    for o, _i, new_k, maps, recs, m, pieces, f in built:
        # on the /K as it is now: an earlier split of this owner moved its entries (review 10, H1)
        i = _kid_at(run, kc, pno, o, m, stream_key(f))
        ks = _kids_once(run, kc, o)
        ks[i : i + 1] = new_k
        for mc, el in maps:
            pt_set(run, pno, mc, el, f)
            index_set(run, pno, mc, el, f)
            if el is not o:
                run.eff_pg[el.objgen] = pno
        for r in recs:
            run.LANG['spans'].append(r)
            run.LANG['split'] += 1
            ok(run, f'language: {r["lang"]} Span (part of a run)')
        # a run tagged whole and split under its Span: the Span holds every piece
        for sp in work.whole_at.get((pno, m), ()):
            sp['mcids'] = [mc for mc, _, _ in pieces]
    pair_span, pair_mcids = {}, {}
    # #176: each pair's Span first, so a wider language phrase can hold it (case B)
    for ph, inside in pair_plans:
        _write_pair(run, pno, kc, pair_span, pair_mcids, ph, inside)
    for ph, inside in phrase_plans:  # one Span over the phrase, at its first piece's place in the owner's /K
        _write_phrase(run, pno, kc, pair_span, pair_mcids, ph, inside)
    for o_, ks_ in kc.values():
        set_kids(run, o_, ks_)  # one write per owner per page


def _write_pair(run: ApplyRun, pno, kc, pair_span, pair_mcids, ph, inside):
    """The Span with the spoken text of one pair (a word split across a line end or inside a line, or a heading), and its record."""
    extra = {'ActualText': pikepdf.String(ph['spoken'])}
    if ph.get('lang'):
        extra['Lang'] = pikepdf.String(ph['lang'])
    sp, mc_list, chil_rec = _write_span(run, pno, kc, pair_span, pair_mcids, ph, inside, **extra)
    h = ph['hyphen']
    pair_span[h] = sp
    pair_mcids[h] = mc_list
    run.HY_DONE.add(h)
    run.PAIR_SPANS.add(sp.objgen)
    rec = {
        'page': pno,
        'mcids': mc_list,
        'spoken': ph['spoken'],
        'text': ph['text'],
        'parent_type': S(ph['owner']),
        'case': ph.get('case'),
        **({'lang': ph['lang']} if ph.get('lang') else {}),
        **({'children': chil_rec} if chil_rec else {}),
        **({'source': SOURCE} if ph.get('join_space') else {}),
    }
    ph['span'] = sp.objgen
    if ph.get('kind') == 'heading':  # #180: a heading's corrected words, spoken text on them only
        run.SPOKEN['written'].append(rec)
        ok(run, SPACE_LINE if ph.get('join_space') else WORDS_LINE)
    elif ph.get('kind') == 'split':  # #177: a word split by a marked space inside a line
        run.SPLITR['written'].append(rec)
        run.SPLITR['joined'] += 1
        ok(run, 'split words: word joined inside a line (spoken text)')
    else:
        run.HYR['written'].append(rec)
        run.HYR['joined'] += 1
        ok(run, 'hyphens: word joined across a line end (spoken text)')
    if run._SP_PENDING or ph.get('join_space'):
        run.WROTE[sp.objgen] = ('heading' if ph.get('kind') else 'pair', [rec], ph['fx'])
    # case A: the pair Span is the word's language tag (verify reads it as a phrase);
    if ph.get('lang') and not ph.get('wrapped'):
        # halves tag_run tagged whole keep their own records (their Spans move in whole)
        lp_ = [(x.get('key'), x.get('pid')) for x in ph.get('lang_places') or [] if x.get('key')]
        # review 27 B
        run.LANG['spans'].append(
            {
                'page': pno,
                'mcid': mc_list[0] if mc_list else ph['segs'][0][0],
                'mcids': mc_list,
                'lang': ph['lang'],
                'text': ph['text'],
                'whole': False,
                'segments': len(ph['segs']),
                'parent_type': S(ph['owner']),
                'hyphen': True,
                'spoken': ph['spoken'],
                **({'children': chil_rec} if chil_rec else {}),
                **(
                    {'key': lp_[0][0], 'pids': sorted({pid for _k, pid in lp_ if pid})}
                    if lp_ and len({k for k, _ in lp_}) == 1
                    else {}
                ),
            }
        )
        run.LANG['hyphen_spans'] = run.LANG.get('hyphen_spans', 0) + 1
        if sp.objgen in run.WROTE:
            run.WROTE[sp.objgen][1].append(run.LANG['spans'][-1])


def _write_phrase(run: ApplyRun, pno, kc, pair_span, pair_mcids, ph, inside):
    """One Span with a language over a place across several runs, at its first piece's place in the owner's /K."""
    sp, mc_list, chil_rec = _write_span(
        run, pno, kc, pair_span, pair_mcids, ph, inside, Lang=pikepdf.String(ph['lang'])
    )
    run.LANG['spans'].append(
        {
            'page': pno,
            'mcid': mc_list[0] if mc_list else ph['segs'][0][0],
            'mcids': mc_list,
            'lang': ph['lang'],
            'text': ph['text'],
            'whole': False,
            'segments': len(ph['segs']),
            'parent_type': S(ph['owner']),
            **({'children': chil_rec} if chil_rec else {}),
            **(
                {'key': ph['place']['key'], 'pid': ph['place'].get('pid')} if (ph.get('place') or {}).get('key') else {}
            ),
        }
    )
    if run._SP_PENDING:
        run.WROTE[sp.objgen] = ('lang', [run.LANG['spans'][-1]], ph['fx'])
    run.LANG['phrases'] = run.LANG.get('phrases', 0) + 1
    ok(run, f'language: {ph["lang"]} Span (a place across {len(ph["segs"])} runs)')


def _fix_language_pass(run: ApplyRun):
    """One pass of fix_language_parts (its answer, whether it reached its end, is no longer used: review 05 H1)."""
    work = _Pass()
    import time

    t0 = time.time()
    # each form is parsed again from its current content (review 11 §3): fix_paths may have marked rules in it as artifacts since
    # op_language read it; the cached counts and marks stay right (no MCID or text moved)
    run._FINS.clear()
    _gather_jobs(run, work)
    if not work.jobs:
        return True
    _read_test_hooks(work)
    work.WHY = {'look': 'the page would look different', 'read': 'the page would read differently'}
    reindex(run)
    # page -> its MCIDs in the tag tree, once: owner changes only in the write loop below
    work.owned_on = collections.defaultdict(set)
    for pg_, mm_ in run.owner:
        work.owned_on[pg_].add(mm_)
    work.fowned_on = collections.defaultdict(set)  # the same for runs drawn inside a form (fowner, #165)
    for pg_, mm_ in run.fowner:
        work.fowned_on[pg_].add(mm_)
    # (page, MCID) -> the Spans tag_run wrote over that whole run (none are added below)
    work.whole_at = collections.defaultdict(list)
    for sp_ in run.LANG['spans']:
        if sp_.get('whole'):
            work.whole_at[(sp_['page'], sp_['mcid'])].append(sp_)

    work.blame = {}  # unit -> the spoken phrase (hid) whose own cut split_run refused (review 04 M5)
    work.LINK_LOST = set()  # (page, group) refused at the last check for a Link above its pieces
    work.before, work.before_text = {}, {}
    _try_join_spaces(run, work)
    if not work.jobs:
        return True

    work.edited = {}
    for pno in sorted(work.jobs):
        new, plans, dropped, refused, act, skipped = _settle(run, work, pno)
        for u, why in refused.items():
            if u[0] == 'r':
                _refuse_unit(run, work, pno, u, why)
        act = {u for u in act if u not in refused}
        groups_on = {u[1] for u in act if u[0] == 'g'}
        if new is not None or groups_on:
            old = run.pages[pno - 1].obj.get('/Contents')
            work.edited[pno] = (old, new, plans, dropped, act, skipped)
    if not work.edited:
        return False
    order = sorted(work.edited)
    changed = [p for p in order if work.edited[p][1] is not None]

    bt, at = [], []
    work.before = dict(
        zip(changed, _render_pages(run, [(run.pages[p - 1], work.edited[p][0]) for p in changed], texts=bt))
    )
    work.after = dict(
        zip(
            changed,
            _render_pages(run, [_item(run, p, work.edited[p][1], work.edited[p][0]) for p in changed], texts=at),
        )
    )
    work.before_text, work.after_text = dict(zip(changed, bt)), dict(zip(changed, at))
    # summed over #172's second, smaller pass
    run.LANG['pages_checked'] = run.LANG.get('pages_checked', 0) + len(changed)

    # pages kept whose text differs only in whitespace (review 11 §2)
    work.spacing = run.LANG.setdefault('text_whitespace_only', [])

    for pno in changed:
        _retry_page(run, work, pno)
    # tests only (review 06, M6)
    work.lose = set(settings.numbers('APPLY_TEST_LOSE_ENTRY'))
    # tests only: a pair's tree plan fails
    work.hy_fail = set(settings.numbers('APPLY_TEST_HYPHEN_FAIL_PAGE'))

    for pno in order:
        _finish_page(run, work, pno)
    run.LANG['render_check_seconds'] = round(run.LANG.get('render_check_seconds', 0) + time.time() - t0, 2)
    if run._HY_PHRASES:
        # the language late pass, with its pairs
        run.HYR['late_pass_seconds'] = round(run.HYR.get('late_pass_seconds', 0) + time.time() - t0, 2)
    return True
