"""#227 (waves C1, C2): what the record of a review says beside the approvals of its reviewer: the decisions applied automatically, each held against the
finished PDF, the approvals made in a group, the title approval kept from the version before a hand edit, and the alt text that edit changed. Made-up pages.

    python -m pytest tests/test_review_record_parts.py -q
"""

import copy, json, os, re, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import autoclear, glance as G, handedit
from review import core, sessions
import report_html as H
from test_autoclear import BAR, DONE, R  # noqa: E402,F401   (R is a fixture)
from test_handedit import run_title, title_case  # noqa: E402
from test_review_draft import FINISH, call, start  # noqa: E402
from test_synthetic import run  # noqa: E402

GAPS = dict.fromkeys(('h1', 'figures_without_alt', 'no_title', 'weak_alt'), 'x')


def report(R, change=None):
    """The finished review applied, checked and reported: (review.md, record.json, review.html). change(verify, review): what the later steps found."""
    pdf = core.load(str(R / 'review_items.json'))['pdf']
    out = R / 'book_remediated.pdf'
    run('apply.py', pdf, R / 'workorder.json', out)
    run('verify.py', pdf, out)
    v, rv = core.load(f'{out}.verify.json'), core.load(str(R / 'review.json'))
    if change:
        change(v, rv)
        core.save(f'{out}.verify.json', v)
        core.save(str(R / 'review.json'), rv)
    run('report.py', R, R / '_audit', f'--pdf={out.name}', f'--input={pdf}')
    return (
        (R / 'review.md').read_text(encoding='utf-8'),
        core.load(str(R / 'record.json')),
        (R / 'review.html').read_text(encoding='utf-8'),
    )


def finished(R):
    port, t = start(R)
    s, b, _ = call(port, '/finish', {**DONE, 'accept_unreviewed': False, 'gaps_ack': GAPS})
    t.join(5)
    assert s == 200 and json.loads(b).get('finished'), b


def test_what_was_applied_automatically_is_listed_one_by_one_and_is_no_approval(R):  # noqa: F811
    finished(R)
    md, rec, html = report(R)
    rv = rec['review']['workorder']
    assert autoclear.count(rv) == 1 and not autoclear.unproven(rv)
    assert '**Applied Automatically (1).**' in md and re.search(
        r'\| Title Shown in the Window \| Whole PDF \| [^|]+ → The window shows the title \| Every PDF gets this setting[^|]* \| No individual review \|',
        md,
    ), md
    assert re.search(
        r'Work order reviewed by a person before it was applied \| OK \| [^|]* · 2 approved · 1 applied automatically',
        md,
    )
    assert (
        rec['glance']['ship'][0]['ok']
        and '1 decision applied automatically, without an individual review' in rec['glance']['ship'][0]['text']
    )
    assert (
        '<summary>Applied Automatically: 1</summary>' in html
        and 'No individual review' in html
        and '2 approved · 0 rejected · 0 accepted without review · 1 applied automatically' in html
    )
    assert [d['status'] for d in rec['review']['decisions'] if d['id'] == BAR] == [autoclear.COUNT]


def test_a_result_that_does_not_bear_an_automatic_decision_out_is_not_approved(R):  # noqa: F811
    finished(R)
    md, rec, html = report(R, lambda v, rv: v['doc'].update(DisplayDocTitle=False))
    s = rec['glance']['ship'][0]
    assert (
        not s['ok']
        and s['text'].startswith('Not Approved (1 automatic decision not confirmed in the finished PDF')
        and rec['glance']['ready'] is False
    )
    assert (
        'Work order reviewed by a person before it was applied | **CHECK**' in md
        and 'Not confirmed in the finished PDF: the finished PDF does not show the title' in md
        and 'Not confirmed in the finished PDF' in html
    )
    again = G.glance({**rec, 'glance': None}, md)
    assert not again['ship'][0]['ok']  # a dashboard drawn again reads the same answer


def test_approvals_made_in_a_group_are_listed_and_not_counted_twice(R):  # noqa: F811
    finished(R)

    def two(v, rv):
        ids = ['alt:16 0', 'reading_order:figures']
        rv['suggested_groups'] = [
            {
                'id': 'p1',
                'kind': 'picture',
                'name': 'One Picture in Many Places',
                'rows': [{'id': i, 'status': 'approved'} for i in ids],
                'by_hand_since': 0,
            }
        ]
        rv['counts']['approved_in_group'] = 2

    md, rec, html = report(R, two)
    assert (
        ' · 2 approved (2 of them in a group) · 1 applied automatically' in md
        and '2 approved (2 of them in a group) · 0 rejected · 0 accepted without review · 1 applied automatically'
        in html
        and '**Approved in a Group (2).**' in md
        and '| One Picture in Many Places | 2: ' in md
    )
    assert (
        '<summary>Approved in a Group: 2</summary>' in html
        and '<summary>Approved: 2</summary>' in html
        and rec['glance']['ship'][0]['ok']
    )


def test_rejections_made_in_a_group_have_a_list_of_their_own(R):  # noqa: F811
    finished(R)

    def two(v, rv):
        press = {'kind': 'picture', 'name': 'One Picture in Many Places', 'by_hand_since': 0}
        rv['suggested_groups'] = [
            {'id': 'p1', **press, 'rows': [{'id': 'alt:16 0', 'status': 'approved'}]},
            {'id': 'p2', **press, 'action': 'reject', 'rows': [{'id': 'reading_order:figures', 'status': 'rejected'}]},
        ]
        rv['counts'].update(approved=1, rejected=1, approved_in_group=1, rejected_in_group=1)

    html = report(R, two)[2]
    assert (
        '<summary>Approved in a Group: 1</summary>' in html
        and '<summary>Rejected in a Group: 1</summary>' in html
        and 'What Was Rejected' in html
    )
    assert '1 approved (1 of them in a group) · 1 rejected (1 of them in a group) · 0 accepted without review' in html


def pressed(ids, **more):
    rows = [{'id': i, 'status': 'approved'} for i in ids]
    return {'kind': 'picture', 'name': 'One Picture in Many Places', 'rows': rows, 'by_hand_since': 0, **more}


def test_rejections_made_in_a_group_have_their_own_table(R):  # noqa: F811
    finished(R)

    def both(v, rv):
        rv['suggested_groups'] = [
            pressed(['alt:16 0'], id='p1'),
            pressed(['reading_order:figures', BAR], id='p2', action='reject'),
        ]

    md, _, _ = report(R, both)
    assert '**Approved in a Group (1).**' in md and '**Rejected in a Group (2).**' in md
    assert md.index('Approved in a Group') < md.index('Rejected in a Group')
    assert 'rejected these together' in md and 'among the rejections counted above' in md


def test_the_dashboard_counts_the_two_kinds_of_group_apart():
    """Different numbers on purpose: with equal ones, two lists that were swapped or added together would look right."""
    review = {
        'reviewer': 'Kim',
        'suggested_groups': [
            pressed(['a', 'b', 'c'], id='p1'),
            pressed(['d'], id='p2', more=['7 0']),
            pressed(['e'], id='p3', action='reject'),
            pressed(['f'], id='p4', action='reject'),
        ],
    }
    html = '\n'.join(H.auto_html(review, [], {}))
    assert re.findall(r'<summary>(.*?)</summary>', html) == ['Approved in a Group: 5', 'Rejected in a Group: 2']
    approved, rejected = html.split('Rejected in a Group')
    assert approved.count('<tr><td>') == 2 and rejected.count('<tr><td>') == 2
    assert 'What Was Approved' in approved and 'What Was Rejected' in rejected
    assert (
        'Kim approved these together' in approved and '(Kim)' not in html
    )  # saved before a press had a name: the reviewer


def test_a_group_is_listed_under_the_person_who_pressed(R):  # noqa: F811
    """Lee finished the review; two of the three presses are Kim's."""
    finished(R)

    def three(v, rv):
        rv['suggested_groups'] = [
            pressed(['alt:16 0'], id='p1', by='Kim'),
            pressed([BAR], id='p2', by='Lee'),
            pressed(['reading_order:figures'], id='p3', action='reject', by='Kim'),
        ]

    md, _, html = report(R, three)
    assert 'Kim and Lee approved these together' in md and '| One Picture in Many Places (Lee) |' in md
    assert 'Kim rejected these together' in md and md.count('| One Picture in Many Places |') == 1
    assert 'Kim and Lee approved these together' in html and 'Kim rejected these together' in html


def test_a_review_that_only_rejected_in_a_group_names_no_group_approval(R):  # noqa: F811
    finished(R)

    def only_rejected(v, rv):
        rv['suggested_groups'] = [pressed(['alt:16 0'], id='p1', action='reject')]

    md, _, _ = report(R, only_rejected)
    assert '**Rejected in a Group (1).**' in md and 'Approved in a Group' not in md


def test_the_counts_are_worded_the_same_everywhere():
    c = {
        'approved': 5,
        'approved_in_group': 3,
        'accepted_unreviewed': 1,
        'applied_automatically': 2,
        'added': 1,
        'rejected': 0,
    }
    want = (
        '5 approved (3 of them in a group), 1 accepted without review, 2 applied automatically, 1 added by the reviewer'
    )
    assert G.counts_text(c) == H.counts_text(c) == want and want in sessions.summary_text(
        {'id': '001', 'review': {'counts': c, 'changes': []}}
    )


def test_what_the_reviewer_added_is_no_decision_of_the_ai():
    ai = {'alt': [{'obj': '1 0', 'alt': 'a'}], 'retype': [{'obj': '2 0', 'type': 'H2'}]}
    wo = {
        'alt': [*ai['alt'], {'obj': '3 0', 'alt': 'b'}],
        'retype': [{'obj': '2 0', 'type': 'H3'}],
        'document': {'title': 'T', 'lang': 'en'},
        'keep_lines': [{'page': 3, 'text': 'x', 'by': 'Kim'}],
    }
    rv = {'changes': core.diff(ai, wo)}
    n = G.n_added(rv, wo)
    assert n == 4 and G.n_decisions(wo) - n == 2
    ad = {'count': G.n_decisions(wo), 'added': n}
    assert G.ai_count(ad) == 2 and G.added_text(ad) == ' · 4 added by the reviewer' and G.added_text({'count': 2}) == ''


# ------------------------------------------------------------------ the title approval kept from the version before the edit (patch 8)
def carried(tmp_path):
    c = title_case(tmp_path)
    wo, r = run_title(c)
    its = core.build_items(wo, c['dg'])
    core.carry_marks(its, {}, r['carry'])
    return c, r, its


def test_a_title_approved_for_the_earlier_version_starts_approved_under_that_name(tmp_path):
    c, r, its = carried(tmp_path)
    (it,) = its
    d = core.carried_start(its)
    assert core.approved_before(it) == {
        'title': 'The Harbor',
        'reviewer': 'Kim',
        'date': '2026-12-20',
        'session': '001',
        'run': 'parent',
    } and d == {'document.title': {'status': 'approved', 'carried': True}}
    assert core.carried_verified(d, its) == d and core._status(it, d[it['id']]) == 'approved'
    (row,) = sessions.decision_list(its, {it['id']: {**d[it['id']], 'set_in': '001'}}, {'001': 'Lee'}, '001')
    assert row['approved_before']['reviewer'] == 'Kim' and 'Lee' not in json.dumps(row)
    assert [(x['reviewer'], x['date'], x['title']) for x in core.carried_approvals(its, d)] == [
        ('Kim', '2026-12-20', 'The Harbor')
    ]
    rec = {
        'review': {
            'session': '001',
            'sessions': [{'id': '001', 'status': 'applied', 'reviewer': 'Lee', 'counts': {'approved': 1}}],
            'workorder': {'reviewer': 'Lee'},
            'decisions': [row],
        }
    }
    assert 'approved by Kim on December 20, 2026, for the earlier version</td>' in ''.join(
        H.review_card(str(tmp_path), rec)
    )


@pytest.mark.parametrize(
    'change',
    [
        lambda r: r['carry'].pop('title'),
        lambda r: r['carry']['title'].update(reviewer=' '),
        lambda r: r['carry']['title'].update(title='Harbors'),
        lambda r: r['carry']['title'].pop('source'),
    ],
)
def test_without_the_proof_the_title_is_a_card_to_decide(tmp_path, change):
    c = title_case(tmp_path)
    wo, r = run_title(c)
    change(r)
    its = core.build_items(wo, c['dg'])
    core.carry_marks(its, {}, r['carry'])
    assert core.carried_start(its) == {} and core.unreviewed(its, {}) == ['document.title']
    assert core.carried_verified({'document.title': {'status': 'approved', 'carried': True}}, its) == {
        'document.title': {'status': 'approved'}
    }  # what a page says of it is not believed


@pytest.mark.parametrize(
    'd',
    [
        {'status': 'changed', 'value': 'Harbors', 'carried': True},
        {'status': 'rejected', 'carried': True},
        {'carried': True, 'note': 'x'},
    ],
)
def test_another_choice_is_the_reviewers_own(tmp_path, d):
    _, _, its = carried(tmp_path)
    got = core.carried_verified({'document.title': d}, its)['document.title']
    assert 'carried' not in got and core.carried_approvals(its, {'document.title': got}) == []


def test_the_same_approval_given_again_is_another_choice():
    assert not core.same_choice({'status': 'approved', 'carried': True}, {'status': 'approved'})


def test_a_copy_of_a_copy_names_the_person_who_approved_the_title(tmp_path):
    from lib import carryover

    c = title_case(tmp_path)
    c['rec']['review']['decisions'][0].update(
        set_in='002', approved_before={'reviewer': 'Ana', 'date': '2026-11-02', 'session': '003', 'run': 'first'}
    )
    t = carryover.title_part(c['he'], c['rec'], c['dg'], str(c['R']))[1]['title']
    assert (t['reviewer'], t['date'], t['session'], t['source']['run']) == ('Ana', '2026-11-02', '003', 'first')


def test_a_review_that_is_opened_again_does_not_get_it_from_the_edited_copy(R):  # noqa: F811
    data = core.load(str(R / 'review_items.json'))
    its = data['items']
    its.append(
        next(
            x
            for x in core.build_items(
                {'document': {'title': 'The Harbor'}}, core.load(str(R / '_audit' / 'digest.json'))
            )
            if x['id'] == 'document.title'
        )
    )
    core.carry_marks(
        its,
        {},
        {'title': {'title': 'The Harbor', 'reviewer': 'Ana', 'source': {'run': 'first', 'output_sha256': 'f' * 64}}},
    )
    data['session'] = {'key': 'k:002', 'id': '002', 'reopened': True}
    core.save(str(R / 'review_items.json'), data)
    start(R)
    assert not (R / 'review_decisions.json').exists()  # it starts from an earlier session's choices, not from here


@pytest.mark.parametrize(
    'session', [None, {'key': 'k:001', 'id': '001', 'first': True, 'name_default': 'Session 1'}]
)  # every new review has the second
def test_the_review_page_starts_with_it_and_finishing_records_whose_it_is(R, session):  # noqa: F811
    data = core.load(str(R / 'review_items.json'))
    its = data['items']
    its.append(
        next(
            x
            for x in core.build_items(
                {'document': {'title': 'The Harbor'}}, core.load(str(R / '_audit' / 'digest.json'))
            )
            if x['id'] == 'document.title'
        )
    )
    core.carry_marks(
        its,
        {},
        {
            'title': {
                'title': 'The Harbor',
                'reviewer': 'Ana',
                'date': '2026-11-02',
                'session': '001',
                'source': {'run': 'first', 'output_sha256': 'f' * 64},
            }
        },
    )
    data['session'] = session
    core.save(str(R / 'review_items.json'), data)
    ai = core.load(str(R / 'workorder.ai.json'))
    ai['document']['title'] = 'The Harbor'
    core.save(str(R / 'workorder.ai.json'), ai)
    port, t = start(R)
    assert core.load(str(R / 'review_decisions.json'))['decisions'] == {
        'document.title': {'status': 'approved', 'carried': True}
    }
    s, b, _ = call(
        port,
        '/finish',
        {
            **DONE,
            'decisions': {**DONE['decisions'], 'document.title': {'status': 'approved', 'carried': True}},
            'accept_unreviewed': False,
            'gaps_ack': GAPS,
        },
    )
    t.join(5)
    assert s == 200, b
    v = core.load(str(R / 'review.json'))
    assert [(x['reviewer'], x['run']) for x in v['carried_approvals']] == [('Ana', 'first')] and v[
        'reviewer'
    ] == FINISH['reviewer']
    assert not (R / 'run.json').exists()
    core.save(str(R / 'run.json'), {'no_model': 'no AI call (a person decides)'})
    md, rec, html = report(R)
    assert (
        'every decision is theirs, except an approval kept from the earlier version (below).' in md
    )  # an edited PDF makes no AI call
    assert (
        'The document title "The Harbor" was approved by Ana on November 2, 2026, for the earlier version (Session 1 of run `first`)'
        in md
        and 'approved by Ana on November 2, 2026, for the earlier version' in html
    )


def test_the_language_line_names_the_earlier_version():
    rec = {
        'workorder': {'language_parts': {'version': 2, 'forms': [], 'parts': []}},
        'language_review': {
            'forms': 3,
            'not_reviewed': 0,
            'reviewer': 'Kim',
            'date': '2026-12-20',
            'taken_over_from': {'run': 'rv1'},
        },
    }
    assert G.language_line(rec) == (
        True,
        'Approved (Kim on December 20, 2026, for the earlier version; the edit changed no language tag)',
    )
    rec['language_review'].pop('taken_over_from')
    assert G.language_line(rec) == (True, 'Approved (Kim on December 20, 2026)')


# ------------------------------------------------------------------ alt text changed by hand (patch 7)
HE = {
    'base': 'output',
    'by': 'Kim',
    'when': '2026-12-26T10:00:00',
    'tags_compared': True,
    'pages': [9, 9],
    'parent': {'run': '/x/rv1'},
    'alt_changed': [
        {'obj': '9 0', 'page': 5, 'before': 'A <b>boat</b> | x', 'after': 'A canoe', 'paired_by': 'image'},
        {'obj': '3 0', 'page': 2, 'before': None, 'after': 'A map', 'paired_by': 'new'},
        {
            'obj': '4 0',
            'page': 6,
            'before': 'A car',
            'after': 'A car',
            'paired_by': 'image',
            'spoken_before': None,
            'spoken_after': 'Ka',
        },
    ],
    'alt_unpaired': [
        {'page': 7, 'before': ['Left', 'Right'], 'after': ['Left', None, 'Up']},
        {'page': 8, 'before': ['A graph'], 'after': []},
    ],
}


def test_the_alt_text_an_edit_changed_in_words():
    rows = handedit.alt_rows(HE)
    assert [(r['page'], r['before'], r['after']) for r in rows] == [
        (2, ['Not a figure'], ['A map']),
        (5, ['A <b>boat</b> | x'], ['A canoe']),
        (6, ['A car', 'No spoken text'], ['A car', 'Spoken text: Ka']),
        (7, ['Left', 'Right'], ['Left', 'No alt text', 'Up']),
        (8, ['A graph'], ['The figure is no longer tagged']),
    ]
    assert handedit.alt_rows({}) == [] and core.hand_edit('x', HE)['alt_edits'] == rows
    assert (
        handedit.edited_alt(HE, 5, 'A canoe ')
        and handedit.edited_alt(HE, 7, 'Up')
        and not handedit.edited_alt(HE, 7, 'Left')
        and not handedit.edited_alt(HE, 5, 'A boat')
        and not handedit.edited_alt(None, 5, 'A canoe')
    )
    assert handedit.edited_alt(
        {'alt_unpaired': [{'page': 1, 'before': ['a', 'b'], 'after': ['b', 'a']}]}, 1, 'a'
    )  # the same texts, another order


def test_the_report_and_the_page_show_them_escaped(R, tmp_path):  # noqa: F811
    import subprocess
    from test_dates import js_file_cmd

    finished(R)
    he = copy.deepcopy(HE)
    (R / '_handedit').mkdir()
    core.save(str(R / '_handedit' / 'hand_edit.json'), he)
    md, rec, html = report(R)
    assert (
        '**5 alt texts changed in the edit**' in md
        and '| PDF 5 | "A <b>boat</b> / x" | "A canoe" |' in md
        and 'A &lt;b&gt;boat&lt;/b&gt; / x' in html
        and '<b>boat</b>' not in html
    )
    src = open(os.path.join(os.path.dirname(core.__file__), 'page.html'), encoding='utf-8').read()
    a = src.index('function handSummary() {')
    fn = src[a : src.index('\n}\n', a) + 2]
    js = """const esc = s => String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'), tc = s => s, fmtDay = s => s, PAGE_LABELS = {5: 'xii'}, todoHtml = () => '', heAiOrderTable = () => [];
const pdfPage = (n, lab) => 'PDF ' + esc(n) + (lab ? ' (printed ' + esc(lab) + ')' : ''); const AO = null, DATA = {hand_edit: %s};\n%s\nconsole.log(handSummary());"""
    if js_file_cmd('', tmp_path) is None:
        pytest.skip('no JavaScript engine runs here')
    js = js.replace('console.log(', "(typeof print === 'function' ? print : console.log)(")
    said = lambda h: subprocess.run(
        js_file_cmd(js % (json.dumps(core.hand_edit('x', h)), fn), tmp_path),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    ).stdout
    got = said(HE)
    assert (
        '5 alt texts changed in the edit.' in got
        and 'PDF 5 (printed xii)' in got
        and '&lt;b&gt;boat' in got
        and 'No figure, image' not in got
        and "can't be told" in got
    )
    assert 'No figure, image, text or tag change was found' in said(
        {**HE, 'alt_changed': [], 'alt_unpaired': []}
    ) and 'No figure, image' not in said({**HE, 'alt_changed': []})


# ------------------------------------------------------------------ the evaluation's scorecard and the batch page (patches 2, 4, 5)
@pytest.mark.parametrize(
    'ocr, put, label',
    [
        ({'pages_with_ocr_text': []}, None, 'None Found'),
        ({'image_pages_without_text': [4, 9]}, None, 'Requires a Person'),
        ({}, {'pages': [{'page': 4}]}, 'Requires a Person'),
        ({}, {'refused': [{'page': 4, 'why': 'x'}]}, 'Requires a Person'),
    ],
)
def test_no_ocr_text_is_never_concluded_while_a_scanned_pages_text_is_missing_or_was_put_back(ocr, put, label):
    from lib import evidence as V

    rec = {'intake': {'status': 'done', 'ocr': ocr}, 'apply': {'restored_text': put} if put else {}}
    e = V.evidence(rec)['ocr_pages']
    assert (
        e['label'] == label
        and e['none'] is (label == 'None Found')
        and V.nothing_found(rec, 'ocr_pages') is (label == 'None Found')
    )
    if label != 'None Found':
        assert e['pages'] and 'scanned page' in e['text']


def test_the_scorecard_says_whose_check_a_pass_was():
    e = {'label': 'Requires a Person', 'text': 'x', 'pages': [], 'section': '', 'value': None}
    from lib import release as REL

    said = lambda it: H._check(
        'headings',
        e,
        {'sec': 'screen_reader', 'name': 'Screen-Reader Test', 'state': 'completed', 'items': {'headings': it}},
        {},
        '',
    )
    assert REL.OWN_CHECK_SAVED.replace("'", '&#x27;') in said(
        {'result': 'pass', 'evidence_at_save': REL.UNCONFIRMED}
    ) and 'own check' not in said({'result': 'pass'}) + said({'result': 'fail', 'evidence_at_save': REL.UNCONFIRMED})


def test_a_batch_and_an_edited_copy_have_plain_names(tmp_path):
    B = tmp_path / 'runs' / 'batches' / 'b-1'
    B.mkdir(parents=True)
    assert H.batch_title(str(B)) == 'b-1'
    (tmp_path / 'runs' / '.app').mkdir()
    (tmp_path / 'runs' / '.app' / 'run-names.json').write_text(
        json.dumps({'batches': {'b-1': {'name': 'Spring Books'}}})
    )
    assert H.batch_title(str(B)) == 'Spring Books'
    assert 'Batch Spring Books' in open(H.summary_html(str(B)), encoding='utf-8').read()
    from lib import editlinks as EL

    (tmp_path / 'hand_edits.json').write_text(
        json.dumps({'children': [{'run': str(tmp_path / 'handedit-20201226-1727')}]})
    )
    assert EL.copies(str(tmp_path))[0]['name'] == 'Edited copy, December 26, 2020'
