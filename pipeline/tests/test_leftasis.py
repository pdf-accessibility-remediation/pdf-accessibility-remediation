"""#227 (327): "leave it as it is", said by a person (review/leftasis.py). Such a choice is stored with the draft, the session and review.json, stays a
finding in the report, never reaches the work order, and is asked again when its item has changed. Synthetic pages and made-up books.

    python -m pytest tests/test_leftasis.py -q
"""

import json, os, sys

import pytest

from lib import auditrows, headgroups as G
from review import approvals, core, leftasis as LA, sessions as S
from test_approvals import NAME, T, data_of, execute, order, page, quiet, table, tags, target  # noqa: F401 (fixtures)
from test_headgroups import BOATS, OTHER, audited, finished  # noqa: F401
from test_review_two_windows import CARD, of, served, windows  # noqa: F401

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
DAY = '2026-12-24'


def left(sha, by=NAME, on=DAY):
    return {'sha': sha, 'by': by, 'on': on}


def finish_left(R, choices, adds=()):
    d, ai = data_of(R)
    wo, refused = order(R, list(adds))
    assert not refused, refused
    rows = LA.record(LA.draft(choices, adds), LA.offers(d['addable']), NAME)
    return core.finish(
        str(R),
        ai,
        wo,
        NAME,
        DAY,
        'page',
        decisions={},
        items=d['items'],
        additions=list(adds),
        gap_default='a test',
        left=rows,
    ), rows


# ------------------------------------------------------------------ the choice itself
def test_a_draft_keeps_only_complete_choices_and_one_choice_per_item():
    good = {'add:scan_table:t-1-1': left('a'), 'add:alt:7 0': left('b'), 'add:actual_text:8 0': left('c')}
    assert LA.draft(good) == good
    assert (
        LA.draft(
            {
                **good,
                'add:retype:1 0': left('d'),
                'x': left('e'),
                'add:text_page:2 0': {'sha': 'f', 'by': NAME},
                'add:text_page:3 0': 'yes',
            }
        )
        == good
    ), 'another kind, no day, no hash'
    assert list(
        LA.draft(good, [{'kind': 'scan_table', 'target': 't-1-1'}, {'kind': 'decoration', 'target': '7 0'}])
    ) == ['add:actual_text:8 0'], 'an addition for the same item wins'
    assert LA.draft(None) == LA.draft([]) == {}


def test_a_changed_item_is_not_recorded_and_an_unread_one_is_kept():
    now = {
        'add:scan_table:t-1-1': {'kind': 'scan_table', 'target': 't-1-1', 'page': 4, 'sha': 'new'},
        'add:text_page:9 0': {'kind': 'text_page', 'target': '9 0', 'page': 2, 'sha': 'same'},
    }
    mine = {
        'add:scan_table:t-1-1': left('old'),
        'add:text_page:9 0': left('same', by=''),
        f'add:{G.KIND}:g1': left('g'),
    }
    assert [(x['kind'], x['page'], x['by']) for x in LA.record(mine, now, OTHER)] == [('text_page', 2, OTHER)]
    assert [x['kind'] for x in LA.record(mine, now, OTHER, unread=(G.KIND,))] == ['text_page', G.KIND], (
        'lines that could not be read in this session: the choice stays'
    )


def test_the_hash_follows_what_is_shown():
    def s(**more):
        p = {'obj': '5 0', 'page': 3, 'before': 'a', 'after': 'b', 'drawing': 'x', **more}
        LA.mark([], [{'places': [p]}], 'pdf')
        return p['sha']

    assert s() == s() and len({s(), s(page=4), s(before='c'), s(drawing='y')}) == 4

    def f(pdf, **more):
        t = {'target': '5 0', 'kind': 'alt', 'page': 3, **more}
        LA.mark([t], [], pdf)
        return t['sha']

    assert f('one') == f('one') and len({f('one'), f('two'), f('one', old_alt='A map')}) == 3
    a, b = {'obj': '1 0', 'page': 1, 'text': 'RED CANOE'}, {'obj': '2 0', 'page': 2, 'text': 'WHITE RAFT'}
    assert G.sha([a, b]) == G.sha([b, a]) != G.sha([a]), 'the same lines in any order'


# ------------------------------------------------------------------ finished: the record, the work order and the PDF
def test_a_table_left_as_text_is_recorded_and_never_reaches_the_work_order(table, tmp_path):  # noqa: F811
    R, path = table
    t = target(R, 'scan_table')
    assert t['id'] == T
    v, rows = finish_left(R, {T: left(t['sha'])})
    assert v['approvals']['tables'] == {
        'offered': 1,
        'built': [],
        'kept': [{'page': 1, 'by': NAME, 'on': DAY}],
        'left': [],
    }
    assert [(x['id'], x['by'], x['on']) for x in core.load(str(R / 'review.json'))[LA.KEY]] == [(T, NAME, DAY)]
    wo = core.load(str(R / 'workorder.json'))
    assert not wo.get('tables_from_scans') and LA.KEY not in json.dumps(wo)
    _, out, log = execute(R, path, tmp_path)
    assert tags(out, 'Table') == 0 and not (log.get('tables_from_scans') or {}).get('built')
    md = '\n'.join(approvals.said(v['approvals'], {}, lambda ps: 'PDF ' + ', '.join(map(str, ps)), str))
    assert f'PDF 1: left as ordinary text by {NAME} on {DAY}.' in md and 'not approved' not in md


def test_a_page_kept_as_a_picture_is_recorded(page, tmp_path):  # noqa: F811
    R, path, _ = page
    t = target(R, 'text_page')
    v, _ = finish_left(R, {t['id']: left(t['sha'])})
    assert v['approvals']['text_pages'] == {
        'offered': 1,
        'as_text': [],
        'kept': [{'page': 1, 'by': NAME, 'on': DAY}],
        'left': [],
    }
    _, out, _ = execute(R, path, tmp_path)
    assert tags(out, 'Figure') == 1


def test_a_choice_for_another_reading_of_the_table_is_dropped(table):  # noqa: F811
    R, _ = table
    v, rows = finish_left(R, {T: left('another reading')})
    assert (
        rows == []
        and LA.KEY not in v
        and v['approvals']['tables']['left'] == [1]
        and 'kept' not in v['approvals']['tables']
    )


def test_the_report_keeps_the_finding_and_names_the_person():
    pages = lambda ps: 'PDF ' + ', '.join(map(str, ps))
    rows = [
        {'kind': 'scan_table', 'target': 't', 'page': 4, 'by': NAME, 'on': DAY},
        {'kind': 'actual_text', 'target': '5 0', 'page': 3, 'by': NAME, 'on': DAY},
    ]
    by = lambda kinds, **k: LA.who(rows, kinds, lambda d: d, **k)
    assert (
        by(('scan_table',), page=4) == (1, f'by {NAME} on {DAY}')
        and by(('scan_table',), page=5) == (0, '')
        and by(('actual_text',), targets={'5 0', '6 0'})[0] == 1
    )
    dg = {
        'scan_tables': [
            {'page': 4, 'rows': 3, 'cols': 2, 'kind': 'table'},
            {'page': 5, 'rows': 3, 'cols': 2, 'kind': 'table'},
        ]
    }
    was, now = auditrows.findings(dg, {}, {}, pages), auditrows.findings(dg, {}, {}, pages, left=by)
    assert len(was) == len(now) == 1, 'no finding is taken away'
    text = json.dumps(now, default=str)
    assert text.count(f'. Left as ordinary text by {NAME} on {DAY}') == 1 and 'Left as' not in json.dumps(
        was, default=str
    )


# ------------------------------------------------------------------ the next session
def test_the_next_session_shows_the_choice_and_a_changed_group_is_asked_about_again(audited, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    R, rec, ai, _ = finished(tmp_path, audited)
    p = S.P(str(R))
    for n in (1, 2, 3):
        s = S.open_session(str(R), rec, None, say=lambda *a: None)
        items, draft = core.load(p['items']), core.load(p['draft'])
        (t,) = items['addable'][G.KIND]
        now = LA.offers(items['addable'])
        assert now[t['id']]['lines'] == len(BOATS)
        if n == 1:
            assert LA.KEY not in draft
            mine = {t['id']: left(t['sha'])}
        else:
            assert draft[LA.KEY] == mine == s[LA.KEY], 'with the name and the day of the person who chose'
        if n == 3:
            now = {t['id']: {**now[t['id']], 'sha': G.sha(t['offer']['lines'][1:])}}  # a line of the group is gone
        wo = core.apply_decisions(ai, items['items'], {})
        rows = LA.record(LA.draft(mine), now, OTHER)
        assert bool(rows) == (n < 3)
        S.save(p['draft'], {**draft, 'reviewer': OTHER, 'additions': []})
        core.finish(
            p['dir'],
            ai,
            wo,
            OTHER,
            '2026-12-25',
            'page',
            decisions={},
            items=items['items'],
            additions=[],
            gap_default='a test',
            left=rows,
        )
        s = S.finish_session(str(R), S.session(str(R), s['id']), rec)
        made = core.load(os.path.join(p['sessions'], f'{s["id"]}.workorder.json'))
        assert G.KEY not in made and LA.KEY not in json.dumps(made) and s.get(LA.KEY) == (mine if n < 3 else None)
        rec = {**rec, 'workorder': made}
        S.save(str(R / 'record.json'), rec)


# ------------------------------------------------------------------ the server's draft
def test_the_draft_keeps_the_choice_and_a_page_from_before_this_change_does_not_drop_it(served):  # noqa: F811
    call, opened, draft, _ = served
    mine = {'add:text_page:9 0': left('a')}
    base = call('/keep', of(1, opened(), 'A', {CARD: 'approved'}, left_as_is=mine))[1]['base']
    assert core.load(draft)[LA.KEY] == mine
    st, r = call('/keep', of(2, base, 'A', {CARD: 'rejected'}))
    assert st == 200 and core.load(draft)[LA.KEY] == mine, "an older page doesn't send the field"
    st, r = call('/keep', of(3, r['base'], 'A', {CARD: 'rejected'}, left_as_is={}))
    assert st == 200 and LA.KEY not in core.load(draft), 'taken back'


# ------------------------------------------------------------------ the page
def test_two_windows_join_their_choices_and_show_a_difference(tmp_path):
    windows(
        tmp_path,
        r"""
  const L = { sha: 's', by: 'Pat', on: '2026-12-24' }, A = 'add:text_page:1 0', B = 'add:scan_table:t-2-1';
  fresh(); let a = opened(), b = opened();
  a.state().left_as_is[A] = L; a.persist(); await a.keep(); is('stored', disk.saved.left_as_is, { [A]: L });
  b.state().left_as_is[B] = L; b.persist(); await b.keep(); is('joined', Object.keys(disk.saved.left_as_is).sort(), [B, A].sort());
  await a.keep(); a.persist(); await a.keep(); is('seen in the first window', Object.keys(a.state().left_as_is).sort(), [B, A].sort());
  delete a.state().left_as_is[A]; a.persist(); await a.keep(); is('taken back', Object.keys(disk.saved.left_as_is), [B]);
  fresh(); a = opened(); b = opened();
  a.state().left_as_is[A] = L; a.persist(); await a.keep();
  b.state().additions.push({ kind: 'text_page', target: '1 0', value: { sha: 's' } }); b.persist(); await b.keep();
  is('one item, two choices: a person decides', b.open().length, 1);
  is('and only one of them is held', [(b.state().additions || []).length, Object.keys(b.state().left_as_is).length].sort(), [0, 1]);
""",
    )


def test_the_page_words_the_choice_in_every_section():
    for w in (
        'Leave as it is',
        'Left as ordinary text',
        'Keep as a picture',
        ">Leave these lines as ' + (hgAsText(t) ? 'text' : 'they are')",
        'Left as they are',
        'Leave without text',
        'Leave without alt text',
        'Mark as decoration',
        '>Clear choice</button>',
        'Screen readers announce a figure without a description.',
    ):
        assert w in PAGE, w
    nav = PAGE[PAGE.index('function nav()') :][:9000]
    assert (
        all(f'countOf({x})' in nav for x in ('SCANT', 'TEXTP', 'HG', 'symAll()'))
        and 'navOf(touched.filter(handDone).length, touched.length)' in nav
    ), 'the counts take both choices'
    leave = PAGE[PAGE.index('const leave = ') :].split('\n')[0]
    assert 'drop(itemId(t))' in leave and 'additions.push' not in leave, 'the choice is no addition'


if __name__ == '__main__':
    sys.exit(pytest.main([__file__, '-q']))
