"""test_review_sessions.py: the review loop's records (review/sessions.py), on a synthetic digest and work order. No PDF
is rendered and no model is called.

    python -m pytest tests/test_review_sessions.py -q

What is tested: choices carried only onto the same decision; a review made before sessions were kept rebuilt per card only
when the rebuilt order gives exactly the recorded changes and counts; the basis refusals; a finished session's record
(who set each choice); promotion of a new result (and completing an interrupted one); the lock; ready to ship while a
finished session waits to be applied; the server's /save and /finish in a reviews/ folder; and that two runs of the
same input get different browser-draft keys.
"""

import os, sys, json, copy, threading, time, urllib.request, urllib.error, subprocess
import pytest
from ports import printed_port, serving
from review import core, server, sessions as S


def digest():
    return {
        'source': {'pages': 5, 'file': 'book.pdf', 'sha256': 'f' * 64},
        'elements': [
            {'obj': '10 0 R', 'text': 'Introduction', 'page': 1, 'style': 'P'},
            {'obj': '12 0 R', 'text': 'Chapter one', 'page': 2, 'style': 'P'},
        ],
        'headings': [{'obj': '11 0 R', 'text': 'The Book', 'page': 1, 'style': 'Title', 'level': 'H1'}],
        'heading_candidates': [],
        'lists': [],
        'tables': [],
        'figures': [
            {'obj': '20 0 R', 'page': 2, 'alt': None, 'image': None},
            {'obj': '21 0 R', 'page': 3, 'alt': None, 'image': None},
        ],
        'styles': [
            {'style': 'Title', 'count': 1, 'pages': [1, 1], 'maps_to': 'H1'},
            {'style': 'P', 'count': 40, 'pages': [1, 5], 'maps_to': 'P'},
        ],
    }


def ai_order():
    return {
        'source': {'file': 'book.pdf', 'sha256': 'f' * 64},
        'decided_by': 'model via OpenRouter · prompt workorder_v8.md (abc)',
        'retype': [
            {'obj': '10 0 R', 'type': 'H2', 'why': 'a section head'},
            {'obj': '12 0 R', 'type': 'H2', 'why': 'a chapter'},
        ],
        'alt': [{'obj': '20 0 R', 'alt': 'A map of the island', 'why': 'informative'}],
        'document': {'title': 'The Book'},
        'deferrals': [{'what': 'a table on PDF 4', 'why': 'unclear headers', 'pages': [4]}],
    }


def review(ai, dg, decisions, additions=(), reviewer='Pat'):
    """What review/core.py's finish records for these choices: the final order, its changes and counts."""
    items = core.build_items(ai, dg)
    wo = core.apply_decisions(ai, items, decisions)
    assert not core.add_entries(wo, list(additions), core.addable(ai, dg), reviewer)
    from lib import workorder_check

    workorder_check.check(wo, dg, set(), set())
    st = [core._status(it, decisions.get(it['id'])) for it in items]
    counts = {s: st.count(s) for s in ('approved', 'changed', 'rejected', 'seen', 'accepted_unreviewed')}
    if additions:
        counts['added'] = len(additions)
    wo['reviewed_by'] = f'{reviewer} on 2026-10-20'
    return wo, {
        'reviewer': reviewer,
        'date': '2026-10-20',
        'method': 'page',
        'changes': core.diff(ai, wo),
        'counts': counts,
        'dropped_on_check': [],
    }


ALL = {
    'retype:10 0 R': {'status': 'approved'},
    'retype:12 0 R': {'status': 'approved'},
    'alt:20 0 R': {'status': 'approved'},
    'document.title': {'status': 'approved'},
    'deferrals:0': {'status': 'seen'},
}


# ------------------------------------------------------------------ carrying choices
def test_carry_same_id_same_ai_only():
    items = core.build_items(ai_order(), digest())
    src = {
        'retype:10 0 R': {'status': 'changed', 'value': 'H3', 'ai': 'H2', 'set_in': '001'},
        'retype:12 0 R': {'status': 'approved', 'ai': 'H1', 'set_in': '001'},  # the AI value differs now
        'alt:99 0 R': {'status': 'approved', 'ai': 'x', 'set_in': '001'},
    }  # no such decision
    carried, missed = S.carry(items, src)
    assert list(carried) == ['retype:10 0 R']
    assert {m['id'] for m in missed} == {'retype:12 0 R', 'alt:99 0 R'}


def test_the_page_gets_each_preloaded_choice_in_its_own_format():
    """#58: the page's "Set in a Previous Session" view compares each card with the choice it was preloaded with: the
    page's format only (status, value, note, bulk; never ai, set_in or inferred), for the same ids as set_in."""
    start = {
        'retype:10 0 R': {'status': 'changed', 'value': 'H3', 'note': 'n', 'ai': 'H2', 'set_in': '001'},
        'alt:20 0 R': {'status': 'approved', 'bulk': 'all_shown', 'ai': 'x', 'set_in': '002', 'inferred': True},
        'document.title': {'status': 'approved', 'ai': 'T'},
    }  # no set_in: not preloaded
    assert S.preloaded(start) == {
        'retype:10 0 R': {'status': 'changed', 'value': 'H3', 'note': 'n'},
        'alt:20 0 R': {'status': 'approved', 'bulk': 'all_shown'},
    }
    assert S.preloaded(None) == {}


# ------------------------------------------------------------------ a review recorded before sessions were kept
def test_summary_with_changes_is_rebuilt_per_card():
    ai, dg = ai_order(), digest()
    dec = dict(ALL, **{'retype:10 0 R': {'status': 'changed', 'value': 'H3'}, 'alt:20 0 R': {'status': 'rejected'}})
    adds = [{'kind': 'alt', 'target': '21 0 R', 'value': 'A photograph of the harbour'}]
    final, rv = review(ai, dg, dec, adds)
    got = S.from_summary(ai, final, rv, dg)
    assert got is not None
    d, a = got
    assert {k: v['status'] for k, v in d.items()} == {k: v['status'] for k, v in dec.items()}
    assert d['retype:10 0 R']['value'] == 'H3'
    assert a == adds


def test_summary_with_unreviewed_items_stays_summary_only():
    ai, dg = ai_order(), digest()
    dec = dict(ALL)
    dec.pop('retype:12 0 R')
    final, rv = review(ai, dg, dec)
    assert rv['counts']['accepted_unreviewed'] == 1
    assert S.from_summary(ai, final, rv, dg) is None


def test_summary_whose_counts_do_not_match_stays_summary_only():
    ai, dg = ai_order(), digest()
    final, rv = review(ai, dg, ALL)
    rv['counts'] = dict(
        rv['counts'], approved=rv['counts']['approved'] - 1, rejected=1
    )  # recorded counts the order cannot give
    assert S.from_summary(ai, final, rv, dg) is None


def test_summary_whose_changes_do_not_match_stays_summary_only():
    ai, dg = ai_order(), digest()
    final, rv = review(ai, dg, ALL)
    rv['changes'] = [
        {'where': 'retype', 'id': 'obj 10 0 R', 'change': 'changed', 'ai': {'type': 'H2'}, 'person': {'type': 'H4'}}
    ]
    assert S.from_summary(ai, final, rv, dg) is None


def test_summary_text_wording():
    s = {
        'id': '001',
        'review': {
            'counts': {'approved': 159, 'changed': 0, 'rejected': 0, 'seen': 8, 'accepted_unreviewed': 0},
            'changes': [],
        },
    }
    t = S.summary_text(s)
    assert t.startswith(
        'Session 1 (summary only): 159 approved, 8 seen, no changes; per-decision choices were not recorded before '
    )
    assert 'legacy' not in t


# ------------------------------------------------------------------ a run folder
def run_folder(tmp_path, reviewed=False):
    """A finished run with reviews/ kept: record.json, a remediated 'PDF', the input file and the basis."""
    R = tmp_path / 'run'
    R.mkdir()
    (R / '_intake').mkdir()
    inp = R / '_intake' / 'intake.pdf'
    inp.write_bytes(b'%PDF-1.7 synthetic input')
    dg = digest()
    dg['source']['sha256'] = S.sha_file(str(inp))
    ai = ai_order()
    ai['source']['sha256'] = dg['source']['sha256']
    os.makedirs(R / 'reviews' / '_audit')
    S.save(str(R / 'reviews' / '_audit' / 'digest.json'), dg)
    rec = {
        'schema': 'record/0.1',
        'written': '2026-10-20T10:00:00',
        'document': {'file': 'book.pdf', 'output': 'book_remediated.pdf'},
        'intake': {'result': {'pdf': 'intake.pdf'}},
        'workorder': ai,
        'run': {
            'digest_sha256': S.sha_file(str(R / 'reviews' / '_audit' / 'digest.json'))[:16],
            'model': 'm',
            'prompt_file': 'workorder_v8.md',
            'prompt_sha256': 'abc',
            'usage': {'cost_usd': 0.25},
        },
        'cost_total_usd': 0.25,
    }
    S.save(str(R / 'record.json'), rec)
    (R / 'book_remediated.pdf').write_bytes(b'old result')
    (R / 'review.md').write_text('old review')
    (R / 'review.html').write_text('<p>old</p>')
    b = S.new_basis(str(R), str(inp), S.sha_file(str(inp)), str(R / 'reviews' / '_audit' / 'digest.json'), ai, 'test')
    S.save(S.P(str(R))['basis'], b)
    return str(R), rec, ai, dg


def test_basis_check_passes_and_refuses(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    b, inp, got = S.check_basis(R, rec)
    assert got == ai and os.path.exists(S.P(R)['ai'])
    # the kept digest edited: refused
    d2 = copy.deepcopy(dg)
    d2['elements'][0]['text'] = 'Changed'
    S.save(os.path.join(S.P(R)['audit'], 'digest.json'), d2)
    with pytest.raises(S.Refused, match='not the one the AI decided on'):
        S.check_basis(R, rec)
    S.save(os.path.join(S.P(R)['audit'], 'digest.json'), dg)
    # the AI order changed: refused
    ai2 = copy.deepcopy(ai)
    ai2['retype'][0]['type'] = 'H3'
    S.save(S.P(R)['ai'], ai2)
    with pytest.raises(S.Refused, match='not the one the basis recorded'):
        S.check_basis(R, rec)
    S.save(S.P(R)['ai'], ai)
    # the input changed: refused
    with open(os.path.join(R, '_intake', 'intake.pdf'), 'ab') as f:
        f.write(b' edited')
    with pytest.raises(S.Refused, match='not the file this run worked on'):
        S.check_basis(R, rec)


def test_record_fingerprint_must_match_too(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    rec2 = dict(rec, run=dict(rec['run'], digest_sha256='0' * 16))
    with pytest.raises(S.Refused, match='not the one the AI decided on'):
        S.check_basis(R, rec2)


def test_two_runs_of_the_same_input_get_different_draft_keys(tmp_path):
    (tmp_path / 'a').mkdir()
    (tmp_path / 'b').mkdir()
    R1, rec1, ai, dg = run_folder(tmp_path / 'a')
    R2, rec2, _, _ = run_folder(tmp_path / 'b')
    assert S.basis(R1)['digest_sha256'] == S.basis(R2)['digest_sha256']
    assert S.basis(R1)['run_id'] != S.basis(R2)['run_id']


# ------------------------------------------------------------------ finishing a session
def test_finish_session_records_who_set_each_choice(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(p['items'], {'items': items})
    start = {k: dict(v, ai=next(it['ai'] for it in items if it['id'] == k), set_in='001') for k, v in ALL.items()}
    s = {'id': '002', 'from': '001', 'status': 'open', 'start': start, 'start_additions': []}
    now = dict(ALL, **{'retype:12 0 R': {'status': 'changed', 'value': 'H3'}})
    S.save(p['draft'], {'reviewer': 'Kim', 'decisions': now, 'additions': []})
    wo = core.apply_decisions(ai, items, now)
    S.save(os.path.join(p['dir'], 'workorder.json'), wo)
    S.save(
        os.path.join(p['dir'], 'review.json'),
        {'reviewer': 'Kim', 'date': '2026-10-27', 'method': 'page', 'changes': core.diff(ai, wo)},
    )
    os.makedirs(p['sessions'], exist_ok=True)
    s = S.finish_session(R, s, rec)
    assert s['status'] == 'finished' and s['reviewer'] == 'Kim'
    assert s['decisions']['retype:12 0 R']['set_in'] == '002'
    assert s['decisions']['retype:10 0 R']['set_in'] == '001'
    assert s['carried'] == 4
    assert [x['id'] for x in s['since_start']] == ['retype:12 0 R']
    assert os.path.exists(os.path.join(p['sessions'], '002.workorder.json'))
    assert not os.path.exists(p['draft']) and not os.path.exists(p['items'])
    row = S.summary_row(s)
    assert row['carried'] == 4 and row['since_start'] == 1


def test_finish_session_keeps_a_group_approval_mark(tmp_path):
    """Review 33 F3: the session record keeps a choice's group-approval button (`bulk`) beside its status; an unchanged
    choice stays carried from the session that set it."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(p['items'], {'items': items})
    marked = dict(ALL, **{'alt:20 0 R': {'status': 'approved', 'bulk': 'all_shown'}})
    start = {k: dict(v, ai=next(it['ai'] for it in items if it['id'] == k), set_in='001') for k, v in marked.items()}
    s = {'id': '002', 'from': '001', 'status': 'open', 'start': start, 'start_additions': []}
    S.save(p['draft'], {'reviewer': 'Kim', 'decisions': S.page_decisions(start), 'additions': []})
    wo = core.apply_decisions(ai, items, marked)
    S.save(os.path.join(p['dir'], 'workorder.json'), wo)
    S.save(
        os.path.join(p['dir'], 'review.json'),
        {'reviewer': 'Kim', 'date': '2026-11-19', 'method': 'page', 'changes': core.diff(ai, wo)},
    )
    os.makedirs(p['sessions'], exist_ok=True)
    s = S.finish_session(R, s, rec)
    assert s['decisions']['alt:20 0 R']['bulk'] == 'all_shown' and s['decisions']['alt:20 0 R']['set_in'] == '001'
    assert 'bulk' not in s['decisions']['retype:10 0 R'] and s['since_start'] == []


def test_a_kept_alt_text_stays_kept_from_session_to_session(tmp_path):
    """#227: "Keep this text as my choice" is part of the choice: kept in the session's record and its decision list with the name of who
    kept it, preloaded by the next session, and a new choice once the mark is gone."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(p['items'], {'items': items})
    k = 'alt:20 0 R'
    text = next(it['ai'] for it in items if it['id'] == k)
    kept = dict(ALL, **{k: {'status': 'changed', 'value': text, 'kept': True}})
    start = {i: dict(v, ai=next(it['ai'] for it in items if it['id'] == i), set_in='001') for i, v in kept.items()}
    assert S.preloaded(start)[k]['kept'] is True
    row = next(r for r in S.decision_list(items, start, {'001': 'Pat'}) if r['id'] == k)
    assert (row['status'], row['kept_by']) == ('changed', 'Pat')
    os.makedirs(p['sessions'], exist_ok=True)
    for sid, now, by, n in (
        ('002', kept, '001', 0),
        ('003', dict(kept, **{k: {'status': 'changed', 'value': text}}), '003', 1),
    ):
        S.save(p['items'], {'items': items})
        S.save(p['draft'], {'reviewer': 'Kim', 'decisions': S.page_decisions(now), 'additions': []})
        wo = core.apply_decisions(ai, items, now)
        S.save(os.path.join(p['dir'], 'workorder.json'), wo)
        S.save(
            os.path.join(p['dir'], 'review.json'),
            {'reviewer': 'Kim', 'date': '2026-12-24', 'method': 'page', 'changes': core.diff(ai, wo)},
        )
        s = S.finish_session(
            R, {'id': sid, 'from': '001', 'status': 'open', 'start': start, 'start_additions': []}, rec
        )
        assert (
            s['decisions'][k]['set_in'] == by
            and s['decisions'][k].get('kept') is (True if not n else None)
            and len(s['since_start']) == n
        )


def test_the_figures_left_and_the_name_go_on_into_the_next_session(tmp_path):
    """#227: which figures stay is part of the choice; a note in a later session changes neither the name nor the session of the press."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    k = 'reading_order:figures'
    os.makedirs(p['sessions'], exist_ok=True)
    moves = [
        {'page': 3, 'was_after_page': 60, 'now_after_page': 3, 'obj': '90 0', 'name': 'Figure 1'},
        {'page': 4, 'was_after_page': 60, 'now_after_page': 4, 'obj': '91 0'},
    ]
    items = core.build_items(ai, dg, None, {'dryrun': {'figure_moves': moves}})
    assert k in {i['id'] for i in items}

    def finish(sid, start, d):
        now = dict(ALL, **{k: d})
        S.save(p['items'], {'items': items})
        S.save(p['draft'], {'reviewer': 'Lee', 'decisions': S.page_decisions(now), 'additions': []})
        wo = core.apply_decisions(ai, items, now)
        S.save(os.path.join(p['dir'], 'workorder.json'), wo)
        S.save(
            os.path.join(p['dir'], 'review.json'),
            {'reviewer': 'Lee', 'date': '2026-12-24', 'method': 'page', 'changes': core.diff(ai, wo)},
        )
        return S.finish_session(
            R, {'id': sid, 'from': 'ai', 'status': 'open', 'start': start, 'start_additions': []}, rec
        )['decisions'][k]

    one = finish('001', {}, {'status': 'approved', 'stay': ['91 0'], 'by': 'Kim'})
    assert (one['stay'], one['by'], one['by_in']) == (['91 0'], 'Kim', '001')
    on = S.preloaded({k: one})[k]
    assert on['stay'] == ['91 0']
    two = finish('002', {k: one}, dict(on, note='a plate'))
    assert (two['stay'], two['by'], two['by_in'], two['set_in']) == (['91 0'], 'Kim', '001', '002')
    three = finish('003', {k: two}, {'status': 'approved', 'stay': [], 'by': 'Lee', 'note': 'a plate'})
    assert (three['by'], three['by_in']) == ('Lee', '003')


@pytest.mark.parametrize('choice', ['kept', 'approved'])
def test_a_choice_on_an_alt_text_keeps_the_name_of_who_pressed_it(tmp_path, choice):
    """#227: Kim presses and Lee finishes: Kim's. Lee's later note changes no name. Lee takes it back and presses again: Lee's. A session
    whose record can't be read gives no name at all."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    k = 'alt:20 0 R'
    text = next(it['ai'] for it in items if it['id'] == k)
    os.makedirs(p['sessions'], exist_ok=True)
    d = {'status': 'changed', 'value': text, 'kept': True} if choice == 'kept' else {'status': 'approved'}

    def finish(sid, start, now, who):
        now = dict(ALL, **{k: now})
        S.save(p['items'], {'items': items})
        S.save(p['draft'], {'reviewer': who, 'decisions': S.page_decisions(now), 'additions': []})
        wo = core.apply_decisions(ai, items, now)
        S.save(os.path.join(p['dir'], 'workorder.json'), wo)
        S.save(
            os.path.join(p['dir'], 'review.json'),
            {'reviewer': who, 'date': '2026-12-24', 'method': 'page', 'changes': core.diff(ai, wo)},
        )
        return S.finish_session(
            R, {'id': sid, 'from': 'ai', 'status': 'open', 'start': start, 'start_additions': []}, rec
        )['decisions']

    def row(dec, now):
        return next(r for r in S.decision_list(items, dec, S.reviewers(R, S.pressed_ids(dec)), now) if r['id'] == k)

    one = finish('001', {}, dict(d, by='Kim'), 'Lee')
    assert (one[k]['by'], one[k]['by_in']) == ('Kim', '001')
    two = finish('002', one, dict(S.preloaded(one)[k], note='checked again'), 'Lee')
    assert (two[k]['by'], two[k]['by_in'], two[k]['set_in']) == ('Kim', '001', '002')
    if choice == 'kept':
        assert (row(one, '001').get('kept_in'), row(two, '002')['kept_by'], row(two, '002')['kept_in']) == (
            None,
            'Kim',
            '001',
        )
    three = finish('003', two, dict(d, by='Lee', note='checked again'), 'Lee')
    assert (three[k]['by'], three[k]['by_in']) == ('Lee', '003')
    old = {k: {**d, 'ai': text, 'set_in': '001'}}  # a record from before the names were kept with the choice
    open(os.path.join(p['sessions'], '001.json'), 'w').write('{')
    lost = finish('004', old, dict(d, note='x'), 'Lee')
    assert (lost[k]['by'], lost[k]['by_in']) == ('', '001')
    if choice == 'kept':
        r = row(lost, '004')
        assert 'kept_by' not in r and r['kept_in'] == '001'


def test_a_reopened_review_names_who_made_the_choices_it_carries(tmp_path):
    """#227: the page's session block names the earlier session's reviewer, read from the run's folder and not from the folder the page is
    served from, so a text kept in session 1 isn't shown, or recorded, as kept by the person who opens session 2."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    os.makedirs(p['sessions'], exist_ok=True)
    S.save(
        os.path.join(p['sessions'], '001.json'), {'id': '001', 'from': 'ai', 'status': 'finished', 'reviewer': 'Pat'}
    )
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'set_in': {'alt:20 0 R': '001'}, 'start': {}},
        },
    )
    port = serving(lambda port: server.serve(p['dir'], '2026-12-24', port, open_browser=False, run_dir=R)).port
    up(port)
    with urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=20) as r:
        html = r.read().decode('utf-8')
    assert '"set_by": {"001": "Pat"}' in html


def test_reading_order_cards_carry_and_reach_the_record(tmp_path):
    """A reading-order finding is a card like any other: its choice (seen, with a note) carries to the next session, is
    listed in record.json review.decisions, and its note goes to review.json's notes, as review/core.py finish writes them."""
    dg = digest()
    ai = ai_order()
    A = str(tmp_path)
    es = [
        {
            'id': 'body',
            'parent': None,
            'style': 'Sect',
            'first': 1,
            'last': 5,
            'depth': 1,
            'text': 'Body',
            'skip': False,
        },
        {
            'id': 'ab',
            'parent': None,
            'style': 'Sect',
            'first': 2,
            'last': 2,
            'depth': 1,
            'text': 'About',
            'skip': False,
        },
        {'id': 'end', 'parent': None, 'style': 'Sect', 'first': 4, 'last': 4, 'depth': 1, 'text': 'End', 'skip': False},
    ]
    S.save(
        os.path.join(A, 'fulltext.json'), {'reading_order': es, 'page_jumps': [{'page': 3, 'jumps_up': 2, 'runs': 9}]}
    )
    ro = core.reading_order_for(A, dg, ai)
    items = core.build_items(ai, dg, ro['entries'], ro)
    ids = {it['id'] for it in items if it['key'] == 'reading_order'}
    assert ids == {'reading_order:jump:3'}  # the sections read in page order: only the page jump is a finding
    dec = dict(ALL, **{'reading_order:jump:3': {'status': 'seen', 'note': 'fix the column order in Acrobat'}})
    src = {k: dict(v, ai=next(it['ai'] for it in items if it['id'] == k), set_in='001') for k, v in dec.items()}
    carried, missed = S.carry(items, src)
    assert carried['reading_order:jump:3']['status'] == 'seen' and not missed
    row = next(r for r in S.decision_list(items, dec) if r['id'] == 'reading_order:jump:3')
    assert (
        row['status'] == 'seen'
        and row['note'] == 'fix the column order in Acrobat'
        and row['kind'] == 'Reading order check'
    )
    wo = core.apply_decisions(ai, items, dec)
    assert wo == ai  # nothing applied: a finding is not in the work order


def test_reviewer_notes_are_named_by_their_card():
    rv = {
        'notes': {
            'reading_order:jump:10': 'fix the column order in Acrobat',
            'add:alt:21 0 R': 'map',
            'gone:1': 'old card',
        }
    }
    decisions = [{'id': 'reading_order:jump:10', 'label': 'Text on PDF 10 jumps back up the page', 'status': 'seen'}]
    rows = S.note_rows(rv, decisions, [{'id': 'gone:2', 'label': 'from the page'}])
    assert rows == [
        ('Text on PDF 10 jumps back up the page', 'reading_order:jump:10', 'fix the column order in Acrobat'),
        ('Your addition: alt text, 21 0 R', 'add:alt:21 0 R', 'map'),
        (None, 'gone:1', 'old card'),
    ]  # no label known: review.md prints the id alone
    assert (
        S.note_rows(rv, None, [{'id': 'reading_order:jump:10', 'label': 'from review_items.json'}])[0][0]
        == 'from review_items.json'
    )


def test_an_added_move_carries_to_a_reopened_session(tmp_path):
    """A reopen copies the session's additions; the page keeps one only while today's addable lists its target, which
    for a section move is the flagged section's id: stable while the kept digest and fulltext are the same."""
    dg = digest()
    ai = ai_order()
    A = str(tmp_path)
    es = [
        {
            'id': 'part',
            'parent': None,
            'style': 'Part',
            'first': 1,
            'last': 5,
            'depth': 1,
            'text': 'Front',
            'skip': False,
            'group': True,
            'firsts': [1, 3, 2, 5],
        },
        {
            'id': 'front',
            'parent': 'part',
            'style': 'Sect',
            'first': 1,
            'last': 1,
            'depth': 2,
            'text': 'Front',
            'skip': False,
            'group': True,
            'firsts': [1],
        },
        {
            'id': 'body',
            'parent': 'part',
            'style': 'Sect',
            'first': 3,
            'last': 4,
            'depth': 2,
            'text': 'Body',
            'skip': False,
            'group': True,
            'firsts': [3],
        },
        {
            'id': 'about',
            'parent': 'part',
            'style': 'Sect',
            'first': 2,
            'last': 2,
            'depth': 2,
            'text': 'About',
            'skip': False,
            'group': True,
            'firsts': [2],
        },
        {
            'id': 'end',
            'parent': 'part',
            'style': 'Sect',
            'first': 5,
            'last': 5,
            'depth': 2,
            'text': 'End',
            'skip': False,
            'group': True,
            'firsts': [5],
        },
    ]
    S.save(os.path.join(A, 'fulltext.json'), {'reading_order': es})
    ids = lambda: [t['id'] for t in core.addable(ai, dg, core.reading_order_for(A, dg, ai)).get('move_section', [])]
    assert ids() == ['add:move_section:about'] == ids()


# ------------------------------------------------------------------ promotion
def test_promote_moves_the_old_result_and_keeps_a_record_at_the_top(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    W = S.P(R)['work']
    os.makedirs(W)
    new = dict(rec, review={'workorder': {'reviewer': 'Kim'}, 'session': '002'})
    S.save(os.path.join(W, 'record.json'), new)
    for n, t in (('book_remediated.pdf', 'new result'), ('review.md', 'new review'), ('review.html', '<p>new</p>')):
        open(os.path.join(W, n), 'w').write(t)
    S.promote(R, '002', 'book_remediated.pdf', say=lambda *a: None)
    V = os.path.join(S.P(R)['versions'], 'ai')
    assert open(os.path.join(V, 'book_remediated.pdf')).read() == 'old result'
    assert open(os.path.join(V, 'review.md')).read() == 'old review'
    assert S.load(os.path.join(V, 'record.json')) == rec  # the replaced record, as it was
    assert open(os.path.join(R, 'book_remediated.pdf')).read() == 'new result'
    assert S.load(os.path.join(R, 'record.json'))['review']['session'] == '002'
    assert not os.path.exists(S.P(R)['promoting']) and not os.path.exists(W)


def test_an_interrupted_promotion_is_completed(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    W = S.P(R)['work']
    os.makedirs(W)
    S.save(os.path.join(W, 'record.json'), dict(rec, written='new'))
    open(os.path.join(W, 'book_remediated.pdf'), 'w').write('new result')
    V = os.path.join(S.P(R)['versions'], 'ai')
    os.makedirs(V)  # crashed after saving the old record
    S.save(os.path.join(V, 'record.json'), rec)
    S.save(S.P(R)['promoting'], {'to': '002', 'from': 'ai', 'out': 'book_remediated.pdf', 'stage': 'save old'})
    assert os.path.exists(os.path.join(R, 'record.json'))
    S.promote(R, None, None, say=lambda *a: None)
    assert S.load(os.path.join(R, 'record.json'))['written'] == 'new'
    assert open(os.path.join(V, 'book_remediated.pdf')).read() == 'old result'


# ------------------------------------------------------------------ the lock
def test_lock_refuses_a_second_review_and_takes_over_a_dead_one(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    other = subprocess.Popen(
        [sys.executable, '-c', 'import time; time.sleep(60)', 'review_workorder.py']
    )  # a live review process
    try:
        S.save(S.P(R)['lock'], {'pid': other.pid, 'since': 'then', 'what': 'reopen'})
        with pytest.raises(S.Refused, match='another review'):
            S.Lock(R, 'apply')
    finally:
        other.kill()
        other.wait()
    S.save(S.P(R)['lock'], {'pid': 999999, 'since': 'then', 'what': 'reopen'})  # a process that has ended
    S.Lock(R, 'apply').release()
    assert not os.path.exists(S.P(R)['lock'])
    S.save(
        S.P(R)['lock'], {'pid': os.getpid(), 'since': 'then', 'what': 'reopen'}
    )  # a live pid that is not a review (a reused pid)
    S.Lock(R, 'apply').release()  # taken over: it never blocks the run
    assert not os.path.exists(S.P(R)['lock'])


# ------------------------------------------------------------------ ready to ship
def test_finished_but_not_applied_is_not_ready():
    from lib import glance as G

    rec = {
        'workorder': ai_order(),
        'review': {
            'workorder': {'reviewer': 'Pat', 'date': '2026-10-20', 'method': 'page', 'counts': {'approved': 5}},
            'pending': {'session': '003', 'status': 'finished', 'reviewer': 'Kim'},
        },
        'sections': [],
        'apply': {},
        'verify': {},
    }
    g = G.glance(rec, None, {}, [], sections=[])
    assert g['ship'][0]['ok'] is False and 'Session 3' in g['ship'][0]['text'] and 'not applied' in g['ship'][0]['text']
    rec['review']['pending']['status'] = 'open'  # an open draft changes nothing
    assert G.glance(rec, None, {}, [], sections=[])['ship'][0]['ok'] is True


# ------------------------------------------------------------------ the server in a reviews/ folder
def up(port, timeout=15):
    """Wait until the server on port answers (any HTTP status): a cold start (code just edited) can take a second or more."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/', timeout=2).close()
            return
        except urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f'the server on port {port} did not answer within {timeout} s')


def test_server_save_and_finish_in_a_reviews_folder(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True},
        },
    )
    S.save(p['draft'], {'reviewer': '', 'decisions': ALL, 'additions': []})
    out = {}
    t = serving(
        lambda port: out.update(
            v=server.serve(
                p['dir'],
                '2026-10-27',
                port,
                open_browser=False,
                files={'/result/review.html': os.path.join(R, 'review.html')},
            )
        )
    )
    port = t.port
    up(port)

    def call(path, body=None):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=None if body is None else json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(req) as r:
            return r.read()

    assert b'old' in call('/result/review.html')
    assert b'abc:002' in call('/')
    dec = dict(ALL, **{'alt:20 0 R': {'status': 'changed', 'value': 'A map of Oʻahu'}})
    assert json.loads(call('/save', {'reviewer': 'Kim', 'decisions': dec, 'additions': []}))['changes'] == 1
    r = json.loads(
        call(
            '/finish',
            {'reviewer': 'Kim', 'decisions': dec, 'additions': [], 'gaps_ack': {'figures_without_alt': 'drawn later'}},
        )
    )
    assert r['finished'] and r['changes'] == 1
    t.join(5)
    assert out['v']['reviewer'] == 'Kim'
    assert S.load(os.path.join(p['dir'], 'workorder.json'))['alt'][0]['alt'] == 'A map of Oʻahu'


# ------------------------------------------------------------------ digests this version cannot read, and KEEP=1 review runs
def test_a_digest_the_review_step_cannot_read_is_refused(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    bad = copy.deepcopy(dg)
    del bad['source']  # e.g. a digest schema change
    S.save(os.path.join(S.P(R)['audit'], 'digest.json'), bad)
    b = S.basis(R)
    b['digest_sha256'] = S.sha_file(os.path.join(S.P(R)['audit'], 'digest.json'))[:16]
    S.save(S.P(R)['basis'], b)
    rec = dict(rec, run=dict(rec['run'], digest_sha256=b['digest_sha256']))
    with S.Lock(R, 'reopen'):
        with pytest.raises(S.Refused, match='cannot be read by this version'):
            S.open_session(R, rec, say=lambda *a: None)
    assert not os.path.exists(S.P(R)['lock'])
    assert sorted(os.listdir(S.P(R)['dir'])) == [
        '_audit',
        'basis.json',
        'workorder.ai.json',
    ]  # no session, no review files


def test_pin_keeps_the_run_id_of_a_basis_without_a_digest(tmp_path, monkeypatch):
    R, rec, ai, dg = run_folder(tmp_path)
    run_id = S.basis(R)['run_id']
    os.remove(os.path.join(S.P(R)['audit'], 'digest.json'))  # a KEEP=1 review run: basis written, digest not kept

    def fake_audit(inp, out):
        os.makedirs(out, exist_ok=True)
        S.save(os.path.join(out, 'digest.json'), dg)
        S.save(
            os.path.join(out, 'fulltext.json'), {'elements': {'10 0 R': 'Introduction, in full'}, 'table_layout': {}}
        )

    monkeypatch.setattr(S, 'reaudit', fake_audit)
    assert S.pin(R, say=lambda *a: None) == 'pinned'
    assert S.basis(R)['run_id'] == run_id and os.path.exists(os.path.join(S.P(R)['audit'], 'digest.json'))
    assert os.path.exists(os.path.join(S.P(R)['audit'], 'fulltext.json'))  # --pin keeps fulltext.json too
    assert S.pin(R, say=lambda *a: None) == 'already pinned'


def files_of(R):
    """Every file under R with its sha256: what a top-up may and may not change."""
    out = {}
    for d, _, fs in os.walk(R):
        for f in fs:
            out[os.path.relpath(os.path.join(d, f), R)] = S.sha_file(os.path.join(d, f))
    return out


def test_top_up_adds_only_fulltext_and_a_second_run_changes_nothing(tmp_path, monkeypatch):
    R, rec, ai, dg = run_folder(tmp_path)  # pinned before --pin kept fulltext.json
    kept = open(os.path.join(S.P(R)['audit'], 'digest.json'), 'rb').read()

    def fake_audit(inp, out):  # today's audit: the same digest, byte for byte
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, 'digest.json'), 'wb').write(kept)
        S.save(
            os.path.join(out, 'fulltext.json'), {'elements': {'10 0 R': 'Introduction, in full'}, 'table_layout': {}}
        )

    monkeypatch.setattr(S, 'reaudit', fake_audit)
    before = files_of(R)
    assert S.pin(R, say=lambda *a: None) == 'already pinned; fulltext.json added'
    after = files_of(R)
    assert set(after) - set(before) == {os.path.join('reviews', '_audit', 'fulltext.json')}
    assert all(after[k] == v for k, v in before.items())  # nothing else changed
    assert S.pin(R, say=lambda *a: None) == 'already pinned'
    assert files_of(R) == after  # a second run changes nothing


def test_top_up_adds_only_the_table_layout_to_a_fulltext_from_before_it(tmp_path, monkeypatch):  # #82
    R, rec, ai, dg = run_folder(tmp_path)
    kept = open(os.path.join(S.P(R)['audit'], 'digest.json'), 'rb').read()
    ft = os.path.join(S.P(R)['audit'], 'fulltext.json')
    S.save(
        ft, {'elements': {'10 0 R': 'kept as it was'}, 'reading_order': [{'id': 'part'}]}
    )  # pinned before #82: no table_layout
    lay = {'30 0': {'rows': [[[1, 1, False]]], 'caption': False, 'other_rows': [], 'link_rows': [], 'nopage_rows': []}}

    def fake_audit(inp, out):
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, 'digest.json'), 'wb').write(kept)
        S.save(os.path.join(out, 'fulltext.json'), {'elements': {'10 0 R': 'changed text'}, 'table_layout': lay})

    monkeypatch.setattr(S, 'reaudit', fake_audit)
    before = files_of(R)
    assert S.pin(R, say=lambda *a: None) == 'already pinned; the table layout added to fulltext.json'
    assert S.load(ft) == {
        'elements': {'10 0 R': 'kept as it was'},
        'reading_order': [{'id': 'part'}],
        'table_layout': lay,
    }
    after = files_of(R)
    assert [k for k in after if after[k] != before.get(k)] == [os.path.join('reviews', '_audit', 'fulltext.json')]
    assert S.pin(R, say=lambda *a: None) == 'already pinned' and files_of(R) == after


def test_top_up_keeps_nothing_when_the_audit_does_not_reproduce(tmp_path, monkeypatch):
    R, rec, ai, dg = run_folder(tmp_path)

    def fake_audit(inp, out):  # today's audit differs from the kept digest
        os.makedirs(out, exist_ok=True)
        S.save(os.path.join(out, 'digest.json'), dict(dg, changed=True))
        S.save(os.path.join(out, 'fulltext.json'), {'elements': {}})

    monkeypatch.setattr(S, 'reaudit', fake_audit)
    before = files_of(R)
    assert 'does not reproduce' in S.pin(R, say=lambda *a: None)
    assert files_of(R) == before


# ------------------------------------------------------------------ the fallback for a run that can no longer be reviewed
def test_replay_to_copies_intake_and_reply_with_its_meta(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    rec = dict(rec, raw_reply='{"retype": []}', intake={'result': {'pdf': 'intake.pdf'}})
    rec['run'] = dict(
        rec['run'],
        temperature=0,
        ocr_words={'fingerprint': 'abc123', 'sent': 2, 'list': {'1': 'Maiiana', '2': 'Kaimuki'}},
    )
    S.save(os.path.join(R, 'record.json'), rec)
    S.save(os.path.join(R, '_intake', 'intake.json'), {'status': 'done'})
    D = str(tmp_path / 'new')
    reply, cmd = S.replay_to(R, D)
    assert open(reply, encoding='utf-8').read() == '{"retype": []}' and reply == D + '.reply.txt'
    assert sorted(os.listdir(os.path.join(D, '_intake'))) == ['intake.json', 'intake.pdf']
    meta = S.load(reply + '.meta.json')
    assert meta['model'] == 'm' and meta['temperature'] == 0
    assert (
        meta['ocr_words_fingerprint'] == 'abc123' and meta['ocr_words_sent'] == 2
    )  # the list the reply was written for
    assert 'INTAKE_REUSE=1' in cmd and f'RUN_DIR={D}' in cmd and 'REVIEW=1' in cmd
    with pytest.raises(S.Refused, match='not empty'):
        S.replay_to(R, D)  # never into a used folder


def test_refusals_name_the_fallback(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    rec2 = dict(rec, run=dict(rec['run'], digest_sha256='0' * 16))
    with pytest.raises(S.Refused, match='--replay-to'):
        S.check_basis(R, rec2)
    with pytest.raises(S.Refused, match='--replay-to'):
        S.readable(lambda: {}['x'])


# ------------------------------------------------------------------ session names and notes (#47)
def test_name_and_notes_are_cleaned_and_limited():
    bidi = ''.join(chr(c) for c in (0x202A, 0x202E, 0x2066, 0x2069))
    assert core.clean_text(f'a{bidi}b\r\nc\x07‍d‌  ') == 'ab\nc‍d‌'  # ZWJ and ZWNJ stay
    assert core.clean_text(' two\n lines\t', one_line=True) == 'two lines'
    for n in ('Session 5', ' session  5 ', 'SESSION 5', ''):  # up to case and spacing: no name
        assert core.session_fields({'session_name': n}, '005') == (None, None)
    assert core.session_fields({'session_name': 'Session 4'}, '005')[0] == 'Session 4'  # another number is a name
    astral = '𠀀' * 80  # 80 code points, 160 UTF-16 units
    assert core.session_fields({'session_name': astral}, '001')[0] == astral
    with pytest.raises(ValueError, match='at most 80'):
        core.session_fields({'session_name': astral + 'x'}, '001')
    assert core.session_fields({'session_notes': 'n' * 4000}, '001')[1] == 'n' * 4000
    with pytest.raises(ValueError, match='at most 4,000'):
        core.session_fields({'session_notes': 'n' * 4001}, '001')
    assert S.name_notes({'session_name': 'x' * 81}, '001') == {}  # a hand-written draft over the limit: nothing kept


def test_finish_and_abandon_keep_the_name_and_notes(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    os.makedirs(p['sessions'], exist_ok=True)
    S.save(p['items'], {'items': items})
    S.save(
        p['draft'],
        {
            'reviewer': 'Kim',
            'decisions': ALL,
            'additions': [],
            'session_name': 'Chapters 1–4',
            'session_notes': 'Stopped at PDF 40.\nCheck the maps.',
        },
    )
    wo = core.apply_decisions(ai, items, ALL)
    S.save(os.path.join(p['dir'], 'workorder.json'), wo)
    S.save(
        os.path.join(p['dir'], 'review.json'),
        {'reviewer': 'Kim', 'date': '2026-10-31', 'method': 'page', 'changes': []},
    )
    s = S.finish_session(R, {'id': '002', 'from': 'ai', 'status': 'open', 'start': {}, 'start_additions': []}, rec)
    assert (s['name'], s['notes']) == ('Chapters 1–4', 'Stopped at PDF 40.\nCheck the maps.')
    assert 'session_name' not in json.dumps(
        S.load(os.path.join(p['sessions'], '002.workorder.json'))
    )  # never in the order
    assert 'Chapters' not in json.dumps(s['review'])  # nor in review.json
    row = S.summary_row(s)
    assert (row['name'], row['notes']) == ('Chapters 1–4', 'Stopped at PDF 40.\nCheck the maps.')
    # an open session discarded: its name and notes stay with it
    S.save(
        p['draft'],
        {
            'reviewer': 'Lee',
            'decisions': {},
            'additions': [],
            'session_name': 'Session 3',
            'session_notes': 'half done',
        },
    )
    s3 = {'id': '003', 'from': '002', 'status': 'open'}
    S.save_session(R, s3)
    S.abandon(R, s3, say=lambda *a: None)
    kept = S.session(R, '003')
    assert (
        kept['status'] == 'abandoned' and kept['notes'] == 'half done' and 'name' not in kept
    )  # "Session 3" is no name


def test_report_shows_names_and_notes_as_text(tmp_path):
    import report_html as H

    ss = [
        {
            'id': '001',
            'from': 'ai',
            'status': 'applied',
            'reviewer': 'Kim',
            'date': '2026-10-28',
            'counts': {'approved': 5},
            'name': '<script>alert(1)</script>',
            'notes': '[x](javascript:alert(1))\nline two',
        },
        {
            'id': '002',
            'from': '001',
            'status': 'applied',
            'reviewer': 'Lee',
            'date': '2026-10-29',
            'counts': {'approved': 5},
        },
    ]
    out = ''.join(H.review_card(str(tmp_path), {'review': {'session': '001', 'sessions': ss}}))
    assert '<script>' not in out and 'href="javascript' not in out
    assert '<strong>Session 1: &lt;script&gt;alert(1)&lt;/script&gt;</strong>' in out
    # the notes: a button that opens the pop-up box, right under the session's line; the text beside it, hidden, as typed
    note = (
        '<button type="button" class="nopen" data-session="1" data-title="Notes: Session 1 · &lt;script&gt;alert(1)&lt;/script&gt;">{}</button>'
        '<span class="ntext" hidden>[x](javascript:alert(1))\nline two</span>'
    )
    assert (
        '</p><p class="snotes">' + note.format('Session notes') + '</p>' in out
        and '<td class="notes">' + note.format('Notes') + '</td>' in out
    )
    assert '<p class="sumline"><strong>Session 1:' in out and '<details class="fold"><summary>Session Notes' not in out
    assert (
        'Session 2</strong>' not in out and '<td><span class="nowrap">2</span></td>' in out
    )  # no name: the number alone


SLOW_KEEP = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
from review import core, server
real = core.save
def slow(path, obj):
    if path.endswith('review_decisions.json'): print('saving', flush=True); time.sleep(2); real(path, obj); print('saved', flush=True)
    else: real(path, obj)
core.save = slow
server.serve(sys.argv[2], '2026-10-31', 0, open_browser=False)
print('ended', flush=True)
"""


def test_ctrl_c_during_an_auto_save_waits_for_it(tmp_path):
    """Handoff 13 (b): an auto-save (POST /keep) under way when Stop or Ctrl+C comes is written whole: the server's gate
    lets it end before the server stops, and the draft on disk is that save's."""
    import signal, subprocess, sys

    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
        },
    )
    pr = subprocess.Popen(
        [sys.executable, '-c', SLOW_KEEP, os.path.dirname(os.path.dirname(os.path.abspath(__file__))), p['dir']],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        port = printed_port(pr)
        pr.stdout.readline()
        res = {}

        def keep():
            req = urllib.request.Request(
                f'http://127.0.0.1:{port}/keep',
                data=json.dumps(
                    {'reviewer': 'Kim', 'decisions': ALL, 'additions': [], 'session_notes': 'the last edit'}
                ).encode(),
                headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
            )
            with urllib.request.urlopen(req, timeout=20) as r:
                res['st'] = r.status

        th = threading.Thread(target=keep)
        th.start()
        assert pr.stdout.readline().strip() == 'saving'
        pr.send_signal(signal.SIGINT)  # Ctrl+C in the middle of the auto-save
        th.join(15)
        rest = pr.communicate(timeout=20)[0]
        assert res.get('st') == 200 and rest.index('saved') < rest.index('stopped:') < rest.index('ended')
        assert S.load(p['draft'])['session_notes'] == 'the last edit'
    finally:
        if pr.poll() is None:
            pr.kill()


def test_the_draft_keeps_the_acceptance_of_held_back_forms(tmp_path):
    """review 31 L3: "Accept without the word forms not sent" is kept in the draft with the count and hash of the forms
    it was given for (a reload keeps it); a value of another shape is dropped. The page restores it only for the same forms."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
        },
    )
    t = serving(lambda port: server.serve(p['dir'], '2026-10-31', port, open_browser=False))
    port = t.port
    up(port)

    def call(path, body):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())

    base = {'reviewer': 'Kim', 'decisions': ALL, 'additions': []}
    call('/keep', dict(base, held_back_draft={'count': 2400, 'sha': 'abcd1234'}, saved_at='2026-10-31T12:00:01.000Z'))
    assert S.load(p['draft'])['held_back_draft'] == {'count': 2400, 'sha': 'abcd1234'}
    call('/keep', dict(base, held_back_draft={'count': True, 'sha': 'x'}, saved_at='2026-10-31T12:00:02.000Z'))
    assert 'held_back_draft' not in S.load(p['draft'])
    out = {'r2': {'sha': 'abcd1234', 'except': [4]}}  # #227: page numbers taken out of a group that has no choice yet
    call('/keep', dict(base, held_back_draft=None, pn_out=out, saved_at='2026-10-31T12:00:03.000Z'))
    assert 'held_back_draft' not in S.load(p['draft']) and S.load(p['draft'])['pn_out'] == out
    call('/keep', dict(base, pn_out={}, saved_at='2026-10-31T12:00:03.500Z'))
    assert 'pn_out' not in S.load(p['draft'])
    call('/finish', dict(base, saved_at='2026-10-31T12:00:04.000Z', gaps_ack={'figures_without_alt': 'later'}))
    t.join(5)
    page = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html'),
        encoding='utf-8',
    ).read()
    assert (
        'function heldDraftOk(h) { const x = state.held_back_draft; return !!(h && x && x.count === h.count && x.sha === h.sha); }'
        in page
    )
    assert (
        'let HELD_ACCEPT = heldDraftOk((DATA.languages || {}).held_back);' in page and "'Undo the acceptance'" in page
    )


def test_an_older_draft_never_overwrites_a_newer_one(tmp_path):
    """Review 14 L5: /keep and the Finish dialog's /save skip a draft whose saved_at is older than the one on disk (a
    request handled late can't put an older draft back); /keep says so and still gives the open gaps; Finish always writes."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
        },
    )
    t = serving(lambda port: server.serve(p['dir'], '2026-10-31', port, open_browser=False))
    port = t.port
    up(port)

    def call(path, body):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())

    base = {'reviewer': 'Kim', 'decisions': ALL, 'additions': []}
    st, b = call('/keep', dict(base, session_notes='newer', saved_at='2026-10-31T12:00:05.000Z'))
    assert st == 200 and b['kept'] is True and isinstance(b['gaps'], list)
    st, b = call('/keep', dict(base, session_notes='older', saved_at='2026-10-31T12:00:01.000Z'))  # handled late
    assert st == 200 and b['kept'] is False and b['older'] is True and S.load(p['draft'])['session_notes'] == 'newer'
    call('/save', dict(base, session_notes='older too', saved_at='2026-10-31T12:00:02+00:00'))
    assert S.load(p['draft'])['session_notes'] == 'newer'
    st, b = call(
        '/finish',
        dict(
            base, session_notes='final', saved_at='2026-10-31T11:00:00.000Z', gaps_ack={'figures_without_alt': 'later'}
        ),
    )
    t.join(5)
    assert b['finished'] and S.load(p['draft'])['session_notes'] == 'final'  # Finish: the last word


def test_keep_and_save_together_never_cut_the_draft(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
        },
    )
    out = {}
    t = serving(lambda port: out.update(v=server.serve(p['dir'], '2026-10-31', port, open_browser=False)))
    port = t.port
    up(port)

    def call(path, body):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
        except OSError:
            return None, None  # the server stopped after Finish

    base = {'reviewer': 'Kim', 'decisions': ALL, 'additions': []}
    assert call('/save', dict(base, session_notes='n' * 4001))[0] == 400
    errs = []

    def hammer(path, i):
        st, b = call(path, dict(base, session_name=f'pass {i}', session_notes='x' * 3000))
        if st not in (200, 409):
            errs.append((path, st, b))
        S.load(p['draft'])  # parses at every moment: never cut short

    for wave in range(6):  # 4 at a time: the server's listen queue is 5
        th = [threading.Thread(target=hammer, args=(('/keep', '/save')[i % 2], wave * 4 + i)) for i in range(4)]
        for x in th:
            x.start()
        for x in th:
            x.join()
    assert not errs and S.load(p['draft'])['session_notes'] == 'x' * 3000
    assert not [n for n in os.listdir(p['dir']) if n.endswith('.tmp')]
    # Finish with Keeps racing it: every Keep is kept before Finish or refused after (409 while Finish runs, 503 while the
    # server closes) or finds the server stopped, so the draft is Finish's
    fin = dict(base, session_name='final', session_notes='done', gaps_ack={'figures_without_alt': 'drawn later'})
    th = [threading.Thread(target=hammer, args=('/keep', i)) for i in range(6)]
    for x in th[:3]:
        x.start()
    st, b = call('/finish', fin)
    for x in th[3:]:
        x.start()  # after Finish: refused, or the server has stopped
    for x in th:
        x.join()
    t.join(5)
    assert st == 200 and b['finished'] and not [e for e in errs if e[1] not in (None, 503)]
    assert S.load(p['draft'])['session_name'] == 'final' and S.load(p['draft'])['session_notes'] == 'done'


def test_the_draft_keeps_each_group_approvals_undo_across_a_restart(tmp_path):
    """Round 34 (Patrick, item 2): each group approval's record (which button, which rows) is kept in the session's draft,
    so a restarted review page hands it back to the page (its "Undo (N)" with its count); a value of another shape is
    dropped."""
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': '',
            'groups': core.GROUPS,
            'levels': core.LEVELS,
            'add_kinds': core.ADD_KINDS,
            'items': items,
            'addable': core.addable(ai, dg),
            'session': {'key': 'abc:002', 'id': '002', 'reopened': True, 'name_default': 'Session 2'},
        },
    )

    def serve():
        t = serving(lambda port: server.serve(p['dir'], '2026-10-31', port, open_browser=False))
        up(t.port)
        return t.port, t

    def call(port, path, body=None):
        req = urllib.request.Request(
            f'http://127.0.0.1:{port}{path}',
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{port}'},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode('utf-8')

    bu = {'Japanese': {'bulk': ['language:a', 'language:b'], 'printed_reading': ['language:c']}}
    base = {'reviewer': 'Kim', 'decisions': ALL, 'additions': []}
    port, t = serve()
    call(port, '/keep', dict(base, bulk_undo=bu, saved_at='2026-10-31T12:00:01.000Z'))
    assert S.load(p['draft'])['bulk_undo'] == bu
    port2, t2 = serve()  # the review page restarted
    st, html = call(port2, '/')
    assert (
        st == 200
        and '"bulk_undo": {"Japanese": {"bulk": ["language:a", "language:b"], "printed_reading": ["language:c"]}}'
        in html
    )
    call(port2, '/keep', dict(base, bulk_undo={'Japanese': {'nope': ['x']}}, saved_at='2026-10-31T12:00:02.000Z'))
    assert 'bulk_undo' not in S.load(p['draft'])
    call(port2, '/finish', dict(base, saved_at='2026-10-31T12:00:03.000Z', gaps_ack={'figures_without_alt': 'later'}))
    t2.join(5)
