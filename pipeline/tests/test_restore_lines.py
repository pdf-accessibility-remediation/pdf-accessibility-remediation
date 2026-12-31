"""The lines that intake left hidden and a person may restore (review/restorelines.py): which are offered, what the server saves, and that a choice
goes on into the record and the next session. And the rule for a review of the alt texts only (core.alt_only)."""

import datetime
import json
import os
import re
import urllib.request

import pytest
from ports import serving
from test_review_sessions import run_folder, up

from lib import hiddenlines, restoreline
from review import core, restorelines as RL, server, sessions as S

EDGE, WORDS = (
    {'page': 3, 'text': 'A line near the edge', 'why': 'edge'},
    {'page': 5, 'text': 'ʻŌlelo Hawaiʻi', 'why': 'words'},
)


def intake(*rows):
    return {'hidden_lines': {'left': list(rows)}}


def choice(row, action='restore', role='H2'):
    return {
        'id': RL.row_id(row['page'], row['text']),
        'page': row['page'],
        'text': row['text'],
        'action': action,
        'role': role,
    }


def test_the_id_is_the_page_and_the_words():
    assert RL.row_id(3, 'abc') == 'hl:3:a9993e36'  # the first 8 digits of the published SHA-1 of "abc"
    assert RL.row_id(3, 'a') != RL.row_id(4, 'a') and RL.row_id(3, 'a ') != RL.row_id(3, 'a')


def test_the_page_and_the_executor_share_one_source():
    """An id or a reason that the page and apply.py worked out differently would refuse a person's choice."""
    for name in ('row_id', 'reason', 'KEY', 'ROLES', 'RESTORE', 'KEEP'):
        assert getattr(RL, name) is getattr(restoreline, name), name
    assert set(RL.SAY) == set(restoreline.OFFERED)
    rows = [
        {'page': n, 'text': f'line {n}', 'why': why}
        for n, why in enumerate((*hiddenlines.WHY, *hiddenlines.WHY.values(), *restoreline.SAID, 'x', None), 1)
    ]
    assert [r['page'] for r in RL.offers(intake(*rows))] == [r['page'] for r in rows if restoreline.offerable(r)]


def test_only_the_two_reasons_a_person_can_judge_are_offered():
    others = [
        {'page': n, 'text': f'line {n}', 'why': w}
        for n, w in enumerate(
            (
                'reused',
                'unseen',
                'shared',
                'mixed',
                'no entry',
                'place',
                'check',
                'short',
                'turned',
                'number',
                'height',
                '',
                None,
                'new',
            ),
            10,
        )
    ]
    got = RL.offers(intake(WORDS, *others, EDGE))
    assert [(r['page'], r['why']) for r in got] == [(3, 'edge'), (5, 'words')] and all(
        r['say'].endswith('.') for r in got
    )
    said = [
        {**EDGE, 'why': 'near the edge, but not like a running head or page number'},
        {**WORDS, 'why': 'the same words are hidden on other pages too'},
    ]
    assert [r['why'] for r in RL.offers(intake(*said))] == ['edge', 'words']


def test_two_lines_that_cannot_be_told_apart_are_not_offered():
    assert RL.offers(intake(EDGE, EDGE, WORDS)) == RL.offers(intake(WORDS))
    assert (
        RL.offers(intake(EDGE, {**EDGE, 'why': 'reused'})) == []
    )  # one of the two has another reason: still not known which
    for bad in (
        None,
        {},
        {'hidden_lines': None},
        {'hidden_lines': {'left': 'x'}},
        intake(
            None,
            {'page': '3', 'text': 'a', 'why': 'edge'},
            {'page': True, 'text': 'a', 'why': 'edge'},
            {'page': 3, 'text': ' ', 'why': 'edge'},
        ),
    ):
        assert RL.offers(bad) == []


def test_a_choice_is_checked_against_the_runs_own_record():
    offered = RL.offers(intake(EDGE, WORDS))
    assert RL.draft([choice(WORDS, 'keep_hidden', 'H3'), choice(EDGE)], offered) == [
        choice(EDGE),
        choice(WORDS, 'keep_hidden', 'P'),
    ]
    good = choice(EDGE)
    for bad in (
        {**good, 'text': 'other words'},
        {**good, 'page': 4},
        {**good, 'id': 'hl:3:00000000'},
        {**good, 'role': 'H1'},
        {**good, 'role': None},
        {**good, 'action': 'delete'},
        choice({'page': 9, 'text': 'never listed'}),
        'x',
        None,
    ):
        assert RL.draft([bad], offered) == [], bad
    assert RL.draft('x', offered) == [] and RL.draft([good, choice(EDGE, role='H4')], offered) == [
        choice(EDGE, role='H4')
    ]
    assert RL.draft([good], [], [good]) == [good]  # chosen before: it stays when the record no longer lists the line


def test_a_choice_keeps_who_made_it_until_it_is_another_choice():
    offered = RL.offers(intake(EDGE, WORDS))
    lee = {**choice(EDGE), 'by': 'Lee', 'on': '2026-12-20'}

    def after(row, saved=(lee,), who='Kim'):
        return RL.draft([row], offered, saved, who, '2026-12-27')[0]

    kim = {'by': 'Kim', 'on': '2026-12-27'}
    assert (
        after(choice(EDGE)) == lee and after({**choice(EDGE), **kim}) == lee
    )  # the page's own word for the name is not taken
    assert after(choice(EDGE, role='H3')) == {**choice(EDGE, role='H3'), **kim}
    assert after(choice(EDGE, 'keep_hidden', 'P')) == {**choice(EDGE, 'keep_hidden', 'P'), **kim}
    assert after(choice(EDGE), saved=[choice(EDGE)]) == {**choice(EDGE), **kim}  # saved before a name was typed
    assert after(choice(EDGE), saved=()) == {**choice(EDGE), **kim} and after(choice(EDGE), (), '') == choice(EDGE)


def test_an_earlier_sessions_choices_keep_or_get_their_name():
    lee = {**choice(EDGE), 'by': 'Lee', 'on': '2026-12-20'}
    rows = RL.signed([lee, choice(WORDS)], 'Kim', '2026-12-27')
    assert rows == [lee, {**choice(WORDS), 'by': 'Kim', 'on': '2026-12-27'}]
    assert RL.signed(None, 'Kim', None) == [] and RL.signed([choice(EDGE)], None, None) == [choice(EDGE)]
    assert RL.ordered([lee, choice(WORDS)], 'Ann', '2026-12-28') == [
        {**choice(EDGE), 'reviewer': 'Lee', 'on': '2026-12-20'},
        {**choice(WORDS), 'reviewer': 'Ann', 'on': '2026-12-28'},
    ]


@pytest.fixture
def served(tmp_path):
    R_, rec, ai, dg = run_folder(tmp_path)
    S.save(
        os.path.join(R_, '_intake', 'intake.json'),
        {**rec['intake'], **intake(EDGE, WORDS, {'page': 6, 'text': 'x', 'why': 'reused'})},
    )
    S.check_basis(R_, rec)
    p = S.P(R_)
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
    t = serving(lambda port: server.serve(p['dir'], '2026-12-27', port, open_browser=False, run_dir=R_))
    up(t.port)

    def call(path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            f'http://127.0.0.1:{t.port}{path}', data=data, headers={'Content-Type': 'application/json'}
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
        return raw.decode() if path == '/' else json.loads(raw)

    yield call, p, t, R_, rec
    if t.is_alive():
        call('/finish', body(59, accept_unreviewed=True))
        t.join(5)


def body(second, base='', win='A', **k):
    return {
        'reviewer': 'Kim',
        'decisions': {},
        'additions': [],
        'saved_at': f'2026-12-27T12:00:{second:02d}.000Z',
        'gaps_ack': {'figures_without_alt': 'later'},
        **({'base': base, 'win': win} if base else {}),
        **k,
    }


def test_the_server_keeps_the_choices_through_finish(served):
    call, p, t, *_ = served
    page = call('/')
    assert (
        '"hidden_offers": [{"id": "hl:3:' in page
        and page.count('"why": "edge"') == 1
        and '"why": "reused"' not in page.split('"hidden_offers"')[1][:600]
    )
    base = re.search(r'"base": "([0-9a-f.]+)"', page).group(1)
    one = call('/keep', body(1, base, restore_hidden_lines=[choice(EDGE), choice({'page': 6, 'text': 'x'})]))
    today = datetime.date.today().isoformat()
    kim, lee = {'by': 'Kim', 'on': today}, {'by': 'Lee', 'on': today}
    first = {**choice(EDGE), **kim}
    assert one['kept'] and S.load(p['draft'])[RL.KEY] == [first]
    call('/keep', body(2, one['base']))  # a page from before this choice existed doesn't send it: it stays
    assert S.load(p['draft'])[RL.KEY] == [first]
    other = call(
        '/keep', body(3, base, 'B', restore_hidden_lines=[choice(WORDS)])
    )  # another window, from an older version: joined, nothing written
    assert other['moved'] and other['saved'][RL.KEY] == [first]
    call(
        '/keep', body(4, other['base'], 'B', reviewer='Lee', restore_hidden_lines=[choice(EDGE), choice(WORDS)])
    )  # the joined choices come back from that window
    assert S.load(p['draft'])[RL.KEY] == [first, {**choice(WORDS), **lee}]  # each with the name of who chose it
    rows = [choice(EDGE), {**choice(WORDS, 'keep_hidden', 'P'), 'by': 'Somebody'}]  # changed by Lee, who finishes
    assert call('/finish', body(9, reviewer='Lee', restore_hidden_lines=rows, accept_unreviewed=True))['finished']
    t.join(5)
    kept = [first, {**choice(WORDS, 'keep_hidden', 'P'), **lee}]
    assert S.load(os.path.join(p['dir'], 'review.json'))[RL.KEY] == kept
    ordered = [
        {**choice(EDGE), 'reviewer': 'Kim', 'on': today},
        {**choice(WORDS, 'keep_hidden', 'P'), 'reviewer': 'Lee', 'on': today},
    ]
    assert S.load(os.path.join(p['dir'], 'workorder.json'))[RL.KEY] == ordered  # for apply.py


def test_clearing_a_choice_takes_it_out(served):
    call, p, *_ = served
    call('/keep', body(1, restore_hidden_lines=[choice(EDGE)]))
    call('/keep', body(2, restore_hidden_lines=[]))
    assert RL.KEY not in S.load(p['draft'])


def test_the_draft_pdf_gets_the_choices_and_the_ai_order_never_does(tmp_path, monkeypatch):
    given = {}

    def run_apply(pdf, wo, out, **k):
        given.update(wo)
        return 1, None

    monkeypatch.setattr(core, 'run_apply', run_apply)
    monkeypatch.setattr(core, 'check', lambda R, wo: [])
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'x')
    with pytest.raises(ValueError, match="The draft couldn't be built"):
        core.draft_pdf(str(tmp_path), str(pdf), {}, {}, str(tmp_path / 'draft.pdf'), restored=[choice(EDGE)])
    assert given[RL.KEY] == [choice(EDGE)]
    assert RL.KEY not in S.ai_order({'workorder': {'schema': 1, RL.KEY: [choice(EDGE)]}})
    assert core.diff({}, {RL.KEY: [choice(EDGE)]}) == []


class DraftIsWritten(Exception):
    """Ends open_session() once the next session and its draft are saved: the PDF of this run is a stand-in, so no picture can be made from it."""


def test_the_session_and_the_next_one_keep_them(tmp_path, monkeypatch):
    R_, rec, ai, dg = run_folder(tmp_path)
    p = S.P(R_)
    s = {'id': '001', 'from': 'ai', 'status': 'open', 'started': 'x', 'start': {}}
    S.save_session(R_, s)
    rows = [choice(EDGE), choice(WORDS, 'keep_hidden', 'P')]
    S.save(p['items'], {'items': core.build_items(ai, dg)})
    S.save(p['draft'], {'decisions': {}, 'additions': [], RL.KEY: rows})
    S.save(os.path.join(p['dir'], 'review.json'), {'reviewer': 'Kim', 'method': 'page', RL.KEY: rows})
    S.save(os.path.join(p['dir'], 'workorder.json'), ai)
    done = S.finish_session(R_, s, rec)
    assert (
        done[RL.KEY] == rows
        and {'id': RL.KEY, 'was': 0, 'now': 2} in done['since_start']
        and S.session(R_, '001')[RL.KEY] == rows
    )

    def stop(*args) -> None:
        raise DraftIsWritten

    monkeypatch.setattr(core, 'prepare', lambda folder, pdf: {'items': core.build_items(ai, dg)})
    monkeypatch.setattr(S, 'render_figures', stop)
    with pytest.raises(DraftIsWritten):
        S.open_session(
            R_, rec, '001', say=lambda *a: None
        )  # these were saved without a name: the next session has the reviewer's
    assert S.load(p['draft'])[RL.KEY] == [{**row, 'by': 'Kim'} for row in rows]


# ------------------------------------------------------------------ alt texts only
def edit(**k):
    changed = [{'obj': '12 0', 'page': 4, 'before': 'A map', 'after': 'A map of Oʻahu', 'paired_by': 'image'}]
    return {
        'alt_only_proof': {
            'same': True,
            'reasons': [],
            'checked': ['the pages', 'the tags'],
            'parent_sha256': 'a',
            'edited_sha256': 'b',
        },
        'base_sha256': 'a',
        'edited': {'sha256': 'b'},
        core.ALT_APPLIED: {'same': True, 'input_sha256': 'b', 'parent_sha256': 'a'},
        'alt_changed': changed,
        'alt_unpaired': [],
        **k,
    }


def test_only_a_proof_and_known_figures_open_the_short_review():
    assert core.alt_only(edit()) == {
        'checked': ['the pages', 'the tags'],
        'rows': [{'obj': '12 0', 'page': 4, 'before': 'A map', 'after': 'A map of Oʻahu'}],
    }
    row = edit()['alt_changed'][0]
    for bad in (
        {'alt_only_proof': None},
        {'alt_only_proof': {}},
        {'alt_only_proof': {'same': 'true'}},
        {'alt_only_proof': {'same': 1}},
        {'alt_only_proof': {'same': False}},
        {'alt_changed': []},
        {'alt_changed': None},
        {'alt_changed': [{**row, 'paired_by': 'new'}]},
        {'alt_changed': [row, {**row, 'spoken_after': 'x'}]},
        {'alt_changed': [{**row, 'spoken_before': None}]},
        {'alt_changed': [{**row, 'obj': None}]},
        {'alt_changed': ['x']},
        {'alt_unpaired': [{'page': 4, 'before': ['a'], 'after': ['b']}]},
        {core.ALT_APPLIED: None},
        {core.ALT_APPLIED: {'same': False}},
        {core.ALT_APPLIED: {'same': True, 'input_sha256': 'c', 'parent_sha256': 'a'}},
    ):
        assert core.alt_only(edit(**bad)) is None, bad
