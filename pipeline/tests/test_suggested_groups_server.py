"""#227 (wave C2): a press in "Suggested Groups" at the server: checked against the saved choices, written as a whole, recorded in review.json, carried
into the next session, and never taken from a page's own word."""

import json, os, re, time, urllib.error, urllib.request
import pytest
from ports import serving
from lib import c2groups
from review import core, server, sessions as S
from test_review_sessions import run_folder, up

A, B = 'retype:10 0 R', 'retype:12 0 R'


def group():
    rows = [
        {
            'id': i,
            'obj': i[7:],
            'page': n,
            'text': t,
            'was': 'H2',
            'now': None,
            'note': None,
            'shot': f'h{n}.png',
            'sig': f's{n}',
        }
        for n, (i, t) in enumerate(((A, 'a'), (B, 'b')), 1)
    ]
    g = {'id': 'pics', 'kind': c2groups.PICTURE, 'ten': False, 'notes': [], 'rows': rows, 'rest': []}
    return {'groups': [{**g, 'token': c2groups.token(g)}], 'outline': []}


@pytest.fixture
def served(tmp_path, monkeypatch):
    R, rec, ai, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    items = core.build_items(ai, dg)
    pdf = tmp_path / 'book.pdf'
    pdf.write_bytes(b'%PDF-1.4')
    jobs = []

    def apart(job, folder, hold=None):
        jobs.append(json.load(open(job, encoding='utf-8')))
        os.makedirs(os.path.join(folder, c2groups.FOLDER), exist_ok=True)
        for n in ('h1.png', 'h2.png', 'other.png'):
            open(os.path.join(folder, c2groups.FOLDER, n), 'wb').write(b'PNG')
        return group()

    monkeypatch.setattr(c2groups, 'apart', apart)
    S.save(
        p['items'],
        {
            'book': 'book.pdf',
            'run': 'run',
            'pages': 5,
            'pdf': str(pdf),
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
    up(t.port)

    def call(path, body=None):
        req = urllib.request.Request(
            f'http://127.0.0.1:{t.port}{path}',
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{t.port}'},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                st, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            st, raw = e.code, e.read()
        try:
            return st, json.loads(raw)
        except ValueError:
            return st, raw

    for _ in range(100):
        got = call('/suggested-groups')[1]
        if got['state'] == 'ready':
            break
        time.sleep(0.05)
    base = re.search(r'"base": "([0-9a-f.]+)"', call('/')[1].decode()).group(1)
    yield call, base, p, got, jobs, out, t, items
    if t.is_alive():
        call('/finish', {**kept(9), 'accept_unreviewed': True, 'gaps_ack': {'figures_without_alt': 'later'}})
        t.join(5)


def kept(second, base='', win='A', **d):
    return {
        'reviewer': 'Kim',
        'decisions': d.pop('decisions', {}),
        'additions': [],
        'saved_at': f'2026-10-31T12:00:{second:02d}.000Z',
        **({'base': base, 'win': win} if base else {}),
        **d,
    }


def press(got, base, win='A', was=None, **k):
    g = got['groups'][0]
    return {
        'reviewer': 'Kim',
        'base': base,
        'win': win,
        'group': g['id'],
        'token': g['token'],
        'rows': [
            {
                'id': r['id'],
                'sig': r['sig'],
                'on': True,
                'seen': True,
                'pictures': 1,
                'by_hand': False,
                'was': (was or {}).get(r['id'], {}),
            }
            for r in g['rows']
        ],
        **k,
    }


def test_opening_decides_nothing_and_only_the_groups_own_pictures_are_served(served):
    call, base, p, got, jobs, *_ = served
    assert (
        got['state'] == 'ready'
        and [r['id'] for r in got['groups'][0]['rows']] == [A, B]
        and got['presses'] == []
        and not os.path.exists(p['draft'])
    )
    assert (
        call('/suggested/h1.png') == (200, b'PNG')
        and call('/suggested/other.png')[0] == 404
        and call('/suggested/../suggested_groups.json')[0] == 404
    )
    assert set(jobs[0]) >= {'folder', 'path', 'items', 'digest', 'ai', 'trial', 'taken'}


def test_a_press_is_written_once_and_undone_as_a_whole(served):
    call, base, p, got, *_ = served
    st, a = call('/suggested', press(got, base))
    assert st == 200 and a['count'] == 2 and a['base'] != base, a
    d = S.load(p['draft'])
    assert (
        d['decisions']
        == a['saved']['decisions']
        == {i: {'status': 'approved', 'bulk': 'suggested', 'press': a['pressed']} for i in (A, B)}
    )
    assert 'reviewer' not in d['decisions'][A] and d['suggested_presses'][0]['id'] == a['pressed']
    st, again = call('/suggested', press(got, a['base']))
    assert again['code'] == 'stale' and S.load(p['draft']) == d
    ds = json.loads(json.dumps(d['decisions']))
    ds[B] = {'status': 'rejected'}
    st, k = call('/keep', kept(5, a['base'], decisions=ds))
    assert (
        k['kept'] and S.load(p['draft'])['suggested_presses'] == d['suggested_presses']
    )  # a page doesn't send the list, and it stays
    st, u = call('/suggested-undo', {'base': k['base'], 'win': 'A', 'press': a['pressed']})
    assert u['code'] == 'name' and u['saved']['decisions'] == ds  # nobody's name: refused
    st, u = call('/suggested-undo', {'reviewer': 'Kim', 'base': k['base'], 'win': 'A', 'press': a['pressed']})
    assert (u['undone'], u['stay'], u['waiting']) == (1, 1, 0) and S.load(p['draft'])['decisions'] == {
        B: {'status': 'rejected'}
    }


def test_a_draft_never_goes_over_a_press_whose_answer_was_lost(served):
    """The window sent the press and got no answer, so its next draft starts from before it: joined, as with another window's choice, and not written over."""
    call, base, p, got, *_ = served
    a = call('/suggested', press(got, base))[1]
    k = call('/keep', kept(59, base, decisions={'alt:20 0 R': {'status': 'approved'}}))[1]
    assert k['moved'] and k['base'] == a['base'] and k['saved']['suggested_presses'][0]['id'] == a['pressed']
    assert S.load(p['draft'])['decisions'] == a['saved']['decisions']
    v = call(f'/version?from={base}')[1]
    assert (
        v['base'] == a['base'] and v['saved']['decisions'] == a['saved']['decisions']
    )  # what the page asks for after a lost answer
    u = call('/suggested-undo', {'reviewer': 'Kim', 'base': a['base'], 'win': 'A', 'press': a['pressed']})[1]
    assert (
        call('/keep', kept(59, a['base'], decisions=a['saved']['decisions']))[1]['moved']
        and S.load(p['draft'])['decisions'] == {}
        and u['undone'] == 2
    )


def test_a_press_from_an_older_version_is_refused_whatever_the_other_window_changed(served):
    call, base, p, got, *_ = served
    st, k = call('/keep', kept(1, base, 'B', decisions={'alt:20 0 R': {'status': 'approved'}}))
    st, a = call('/suggested', press(got, base))
    assert (
        a['refused'] == c2groups.STALE
        and a['base'] == k['base']
        and a['saved']['decisions'] == {'alt:20 0 R': {'status': 'approved'}}
    )
    assert call('/suggested', press(got, a['base']))[1]['count'] == 2  # joined, pressed again
    assert (
        call('/suggested', press(got, ''))[1]['code'] == 'stale'
        and call('/suggested', press(got, 'ab.cd'))[1]['code'] == 'stale'
    )


def test_a_page_cant_make_a_group_approval_itself(served):
    call, base, p, got, *_ = served
    st, k = call(
        '/keep',
        kept(
            1,
            base,
            decisions={A: {'status': 'approved', 'bulk': 'suggested', 'press': 'abc'}, B: {'status': 'approved'}},
            suggested_presses=[{'id': 'abc', 'rows': [{'id': A, 'status': 'approved'}]}],
        ),
    )
    d = S.load(p['draft'])
    assert d['decisions'] == {B: {'status': 'approved'}} and 'suggested_presses' not in d


def test_the_record_names_the_group(served):
    call, base, p, got, jobs, out, t, items = served
    a = call('/suggested', press(got, base))[1]
    st, f = call(
        '/finish',
        {
            **kept(9, a['base'], decisions=a['saved']['decisions']),
            'accept_unreviewed': True,
            'gaps_ack': {'figures_without_alt': 'later'},
        },
    )
    t.join(5)
    assert st == 200 and not t.is_alive(), f
    v = S.load(os.path.join(p['dir'], 'review.json'))
    (e,) = v['suggested_groups']
    assert (
        e['name'] == 'One Picture in Many Places'
        and [r['id'] for r in e['rows']] == [A, B]
        and e['by_hand_since'] == 0
        and v['counts']['approved_in_group'] == 2
    )
    assert c2groups.count(v) == 2 and e['by'] == 'Kim'


def test_a_rejection_is_recorded_under_its_own_name(served):
    call, base, p, got, jobs, out, t, items = served
    asked = press(got, base, action='reject')
    assert call('/suggested', asked)[1]['refused'] == c2groups.PICK
    for r in asked['rows']:
        r['selected'] = True
    a = call('/suggested', asked)[1]
    assert a['count'] == 2 and {d['status'] for d in a['saved']['decisions'].values()} == {'rejected'}
    st, u = call('/suggested-undo', {'reviewer': 'Kim', 'base': a['base'], 'win': 'A', 'press': a['pressed']})
    assert u['undone'] == 2 and u['saved']['decisions'] == {}
    a = call('/suggested', {**asked, 'base': u['base']})[1]
    st, f = call(
        '/finish',
        {
            **kept(9, a['base'], decisions=a['saved']['decisions']),
            'accept_unreviewed': True,
            'gaps_ack': {'figures_without_alt': 'later'},
        },
    )
    t.join(5)
    assert st == 200 and not t.is_alive(), f
    v = S.load(os.path.join(p['dir'], 'review.json'))
    (e,) = v['suggested_groups']
    assert (
        e['action'] == 'reject'
        and v['counts']['rejected_in_group'] == 2
        and 'approved_in_group' not in v['counts']
        and [x['status'] for x in e['rows']] == ['rejected'] * 2
    )


def test_the_next_session_keeps_the_group_of_what_it_carries(tmp_path):
    R, rec, ai, dg = run_folder(tmp_path)
    items = core.build_items(ai, dg)
    now = {it['id']: it['ai'] for it in items}
    mark = {'status': 'approved', 'bulk': 'suggested', 'press': 'p1', 'set_in': '001'}
    ps = [
        {
            'id': 'p1',
            'group': 'g',
            'kind': 'picture',
            'rows': [{'id': A, 'status': 'approved'}, {'id': B, 'status': 'approved'}],
        }
    ]
    start, missed = S.carry(items, {A: {**mark, 'ai': now[A]}, B: {**mark, 'ai': 'another answer'}})
    held = c2groups.held(ps, start)
    assert list(start) == [A] and start[A]['press'] == 'p1' and [r['id'] for r in held[0]['rows']] == [A]
    assert (
        c2groups.verified_rows(start, [], held)[0] == start
        and S.preloaded(start)[A]['press'] == 'p1'
        and 'press' not in c2groups.verified_rows(start, [], [])[0].get(A, {})
    )


def test_groups_made_for_another_pdf_are_not_shown(tmp_path):
    f = tmp_path / c2groups.FILE
    f.write_text(json.dumps(group()))
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'x')
    assert (
        c2groups.kept(str(tmp_path), str(pdf), [], {}, {'source': {'sha256': 'other'}}, {})
        == {'groups': [], 'outline': []}
        and not f.exists()
    )
