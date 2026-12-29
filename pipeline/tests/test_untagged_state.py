"""test_untagged_state.py: #223 A4 (03 §5 with review 04's N3): the states of "All content tagged or marked as decoration":
OK, Not Met (what is untagged is the input's own: nothing was damaged), Not Checked (a run made before verify compared the
result with its input) and Failed; the Safety Checks line, summary.html, the issue's rank and a hand edit's comparison with
its parent. Synthetic records and a one-page synthetic PDF; no model, nothing sent.

    python -m pytest tests/test_untagged_state.py -q
"""

import os
import pytest
import pikepdf
from lib import release as REL, glance as G, sections as SEC
from review import core
import report_html as H

SAFE = [
    'Every page looks the same as the original',
    'Published text unchanged',
    'All content tagged or marked as decoration',
    'Tag-tree index points only into the tree',
    'Fonts: every embedded font program could be read',
]
SHA, EDITED, INPUT = 'a' * 64, 'b' * 64, 'c' * 64


def rec(role='original', chars=1560, objects=73, added=0, lang=0, sha=SHA, **extra):
    """A record whose input left `chars` characters and `objects` objects untagged on PDF 5."""
    r = {
        'document': {'file': 'b.pdf', 'sha256': SHA},
        'verify': {
            'untagged_chars': chars,
            'language': {'not_in_tree': lang},
            'untagged_objects': {'total': objects, 'by_kind': {'text': objects}, 'top_pages': [[5, {'text': objects}]]}
            if objects
            else {'total': 0},
            'untagged_added': {'chars': added, 'objects': 0, 'orphan_runs': 0, 'pages': []},
        },
    }
    if role is not None:
        r['verify']['input'] = {'role': role, 'sha256': sha}
    r.update(extra)
    return r


def test_nothing_untagged_is_ok_whatever_the_role():
    """N3.1: a clean result is OK even with no role (a session re-apply, a tool run, an old record)."""
    assert G.untagged_state(rec(role=None, chars=0, objects=0)) == ('ok', None)
    assert G.untagged_state(rec(role='intake', chars=0, objects=0)) == ('ok', None)


def test_an_old_record_is_not_checked_not_failed():
    """N3.2: something untagged and no verify.input: its own state, worded for a person."""
    st, why = G.untagged_state(rec(role=None))
    assert (
        st == 'not checked' and why == 'this run was made before the check compared the result with its input'
    )  # the action is the step's (R5)


def test_the_inputs_own_untagged_text_is_not_met():
    assert G.untagged_state(rec()) == ('input', None)
    he = rec(
        role='handedit',
        sha=INPUT,
        hand_edit={'edited': {'sha256': EDITED}},
        document={
            'file': 'b.pdf',
            'sha256': EDITED,
            'pipeline_input': {'file': '_handedit/input.pdf', 'sha256': INPUT},
        },
    )
    assert G.untagged_state(he) == ('input', None)  # N3.3: compared with input.pdf, the file the pipeline worked on
    assert G.untagged_detail(he).startswith('the edited PDF leaves 1,560 characters and 73 objects untagged on PDF 5')


@pytest.mark.parametrize(
    'r, why',
    [
        (rec(added=1), 'this run left'),
        (rec(lang=2), 'language tags outside'),
        (rec(sha='f' * 64), 'not the file'),
        (rec(role='intake', intake={'result': {'pdf': 'intake.pdf'}}), "intake's own result"),
        (
            rec(role='original', intake={'result': {'pdf': 'intake.pdf'}}),
            "made from intake's tagged PDF",
        ),  # N1 before its fix
        (rec(role='original', hand_edit={'edited': {'sha256': EDITED}}), 'made from a hand-edited PDF'),
        (rec(role='handedit'), 'made from the original PDF'),
        (rec(role=''), 'no input role'),
    ],
)
def test_what_the_run_did_or_could_not_check_is_failed(r, why):
    if why == "intake's own result":
        r['verify']['input']['sha256'] = SHA
    st, w = G.untagged_state(r)
    assert st == 'failed' and why in w, w


def test_no_count_of_what_the_run_added_is_failed():
    r = rec()
    del r['verify']['untagged_added']
    assert G.untagged_state(r)[0] == 'failed'


def five(state=None, others_ok=True, detail='the original leaves 1 character untagged on PDF 5; nothing was damaged'):
    out = [{'what': label, 'ok': others_ok} for _, label in G.SAFETY]
    out[2] = dict({'what': G.UNTAGGED, 'ok': False}, **({'state': state, 'detail': detail} if state else {}))
    return out


def test_the_safety_line_and_the_batch_state():
    assert G.safety_line(five('input')) == (
        False,
        'Not Met (the original leaves 1 character untagged on PDF 5; nothing was damaged)',
    )
    assert G.safety_line(five('not checked', detail=G.NOT_CHECKED_UNTAGGED))[1].startswith(
        'Not Checked (this run was made before'
    )
    assert G.safety_line(five())[1] == f'Failed ({G.UNTAGGED})'
    assert G.safety_line(five('input', others_ok=False))[1].startswith(
        'Failed (pages look the same'
    )  # a damage failure comes first
    assert H.safety_state({'safety': five('input'), 'safety_ok': False}) == 'not met'
    assert H.safety_state({'safety': five('not checked'), 'safety_ok': False}) == 'not checked'
    assert H.safety_state({'safety': five(), 'safety_ok': False}) == 'failed'
    assert H.safety_state({'safety': five('input', others_ok=False), 'safety_ok': False}) == 'failed'


@pytest.mark.parametrize('kw, word', [({}, 'NOT MET'), ({'role': None}, 'NOT CHECKED'), ({'added': 4}, 'FAILED ✘')])
def test_the_overview_safety_line_says_the_state(tmp_path, kw, word):
    """review.md's "**Safety checks:**" line uses the report page's words: FAILED ✘ only for a check that failed."""
    g = H.glance_of(make_run(tmp_path, 'b', rec(**kw)))
    line = [x for x in G.glance_md(g) if x.startswith('**Safety checks:**')][0]
    assert f'{word} {G.UNTAGGED}' in line and line.count('OK ✔') == 4


def test_a_glance_stored_before_a4_gets_its_state_on_read():
    """No schema bump: a stored entry without `state` is worked out from the record when it is read."""
    g = {
        'schema': G.SCHEMA,
        'ship': [{'what': 'Safety checks', 'ok': False, 'text': 'Failed (all content tagged or decoration)'}],
        'safety': five(),
    }
    out = G.with_release(g, rec())
    assert [s['text'] for s in out['ship'] if s['what'] == 'Safety checks'] == [
        'Not Met (the original leaves 1,560 characters and 73 objects untagged on PDF 5; nothing was damaged)'
    ]

    def line(r):
        return [s['text'] for s in G.with_release(g, r)['ship'] if s['what'] == 'Safety checks'][0]

    assert line(rec(added=3)) == f'Failed ({G.UNTAGGED})'
    assert line(rec(role=None)).startswith('Not Checked (this run was made before')


@pytest.mark.parametrize(
    'parent, child, worse',
    [
        ('ok', 'input', True),  # review 04: a hand edit that removed tags is worse than an OK parent
        ('ok', 'failed', True),
        ('input', 'input', False),  # "not met" as the parent was: not worse
        ('input', 'failed', True),
        ('input', 'not checked', True),
        ('failed', 'failed', False),  # already failing in the parent
        ('not checked', 'failed', True),  # review 06 R8: a failure the parent could not check is worse (fail closed)
        ('not checked', 'input', True),
        ('not checked', 'not checked', False),
        ('failed', 'input', False),
        ('ok', 'ok', False),
    ],
)
def test_a_hand_edit_is_worse_than_its_parent(parent, child, worse):
    def r(st):  # the stored entry and the record it was made from agree
        e = five(st if st in ('input', 'not checked') else None)
        if st == 'ok':
            e[2] = {'what': G.UNTAGGED, 'ok': True}
        made = {'ok': rec(chars=0, objects=0), 'input': rec(), 'failed': rec(added=1), 'not checked': rec(role=None)}[
            st
        ]
        return {'glance': {'safety': e}, **made}

    assert G.safety_worse(r(child), r(parent)) == ([G.UNTAGGED] if worse else [])


# ------------------------------------------------------------------ a run folder: the line, the issue, summary.html
def make_run(tmp_path, name, record):
    R = tmp_path / name
    R.mkdir(parents=True)
    doc = pikepdf.new()
    doc.add_blank_page(page_size=(300, 300))
    doc.save(str(R / 'b_remediated.pdf'), deterministic_id=True)
    record = dict(
        record,
        document=dict(
            record['document'],
            output='b_remediated.pdf',
            pages=6,
            output_sha256=REL.sha_file(str(R / 'b_remediated.pdf')),
        ),
        verapdf={'before': {'not_run': 'VERAPDF=off'}, 'after': {'not_run': 'VERAPDF=off'}},
    )
    rows = [
        f'| {n} | {"**CHECK**" if n == SAFE[2] else "OK"} | {"1560 untagged characters · 73 untagged objects (73 text) on PDF 5" if n == SAFE[2] else "x"} |'
        for n in SAFE
    ]
    L = (
        [
            '# Remediation Review: b.pdf',
            '',
            'Result: `b_remediated.pdf`',
            '',
            '## Overview',
            '',
            'old',
            '',
            'Automated checks are evidence, not legal sign-off.',
            '',
            '## Automated Checks',
            '',
            '| Check | Result | Detail |',
            '|---|---|---|',
        ]
        + rows
        + ['']
    )
    record['sections_version'] = SEC.VERSION
    record['sections'] = SEC.to_sections(L)
    core.save(str(R / 'record.json'), record)
    (R / 'review.md').write_text('\n'.join(L), encoding='utf-8')
    return str(R)


def test_not_met_is_for_a_person_not_damage(tmp_path):
    R = make_run(tmp_path, 'teika', rec())
    g = H.glance_of(R)
    line = [s for s in g['ship'] if s['what'] == 'Safety checks'][0]
    assert line['ok'] is False and line['text'].startswith(
        'Not Met (the original leaves 1,560 characters and 73 objects untagged on PDF 5'
    )
    it = [x for x in g['issues'] if x['text'].startswith('Untagged content')][0]
    assert it['rank'] == 1 and it['kind'] == 'check'  # needs a person, not a safety failure
    assert g['page_level'].get('5') == 'person' or g['page_level'].get(5) == 'person'
    assert g['ready'] is False  # Not Met still blocks Ready


def test_summary_html_counts_not_met_apart(tmp_path):
    make_run(tmp_path, 'teika', rec())
    make_run(tmp_path, 'old', rec(role=None))
    make_run(tmp_path, 'bad', rec(added=4))
    H.summary_html(str(tmp_path))
    with open(os.path.join(str(tmp_path), 'summary.html'), encoding='utf-8') as f:
        s = f.read()
    assert '<strong>Safety checks failed:</strong> 1 books · not met: 1 books · not checked: 1 books' in s
    assert '>Not Met</span>' in s and '>Not Checked</span>' in s and '>Failed</span>' in s
