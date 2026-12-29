"""test_evidence.py: what the automated checks found for each of the evaluation's 17 checks (lib/evidence.py), the six areas
and the optional notes (lib/release.py), and the Read Scorecard drawn from them (report_html.scorecard, review/scorecard.css).
Synthetic records; no model, nothing sent.

    python -m pytest tests/test_evidence.py -q
"""

import copy, json, os, re
import pytest
from lib import evidence as V, glance as G, release as REL
from review import manual as M
from webapp import server as W
import report_html as H
from test_evaluation import make_run, PAC, SR, _read

KEYS = [x['key'] for s in REL.SECTIONS for x in REL.CHECKLIST[s]]


def full_rec():
    """A record with a result for everything the evidence reads, and nothing wrong in it."""
    return {
        'document': {'pages': 9},
        'verapdf': {'before': {'failed_rules': []}, 'after': {'failed_rules': []}},
        'glance': {'safety': [{'what': label, 'ok': True} for _, label in G.SAFETY], 'needs_person': {'total': 0}},
        'intake': {'status': 'done', 'ocr': {'pages_with_ocr_text': []}},
        'workorder': {'deferrals': [], 'notes_for_reviewer': ''},
        'apply': {},
        'language_status': {'state': 'decided', 'candidates': 3},
        'verify': {
            'doc': {'title': 'A Made-Up Book', 'DisplayDocTitle': True, 'lang': 'en-US'},
            'tree': {
                'types': {'Figure': 3, 'Table': 2, 'Link': 4, 'L': 5, 'H1': 1, 'H2': 6},
                'annotations_without_Contents': 0,
            },
            'figures': {'generic_or_empty': 0},
            'language': {'mismatches': 0, 'by_language': {}},
            'wcag': {
                'title_generic': False,
                'tables_without_header': [],
                'links_generic': [],
                'alt_text': {'flagged': 0, 'examples': []},
            },
        },
    }


def ev(rec, k):
    return V.evidence(rec)[k]


def without(rec, *path):
    """rec without the value at path."""
    rec = copy.deepcopy(rec)
    x = rec
    for p in path[:-1]:
        x = x[p]
    del x[path[-1]]
    return rec


# ------------------------------------------------------------------ the shape, and failing closed
def test_every_check_is_answered_and_nothing_is_changed_or_suggested():
    rec = full_rec()
    before = json.dumps(rec)
    out = V.evidence(rec)
    assert list(out) == KEYS and len(KEYS) == 17 and json.dumps(rec) == before
    for e in out.values():
        assert (
            set(e) == {'label', 'text', 'pages', 'section', 'none', 'value'}
            and e['label'] in V.LABELS
            and e['text'].endswith(('.', '"'))
        )
        assert not e['none'] or e['label'] == V.NONE_FOUND
    assert [k for k in KEYS if out[k]['value']] == ['title_language', 'title_announced'] and out['title_language'][
        'value'
    ]['title'] == 'A Made-Up Book'


@pytest.mark.parametrize(
    'rec', [None, {}, [], {'verify': None}, {'verify': {'tree': {}, 'wcag': None}, 'glance': {}, 'intake': {}}]
)
def test_a_record_with_no_results_is_never_a_pass_or_a_zero(rec):
    out = V.evidence(rec)
    assert list(out) == KEYS
    assert {e['label'] for e in out.values()} == {V.NOT_CHECKED} and not any(e['none'] for e in out.values())


def test_one_odd_value_does_not_stop_the_other_checks(capsys):
    rec = full_rec()
    rec['verify']['language']['by_language'] = 7
    out = V.evidence(rec)
    assert out['languages'] == {
        'label': V.NOT_CHECKED,
        'text': 'What the automated check found could not be read.',
        'pages': [],
        'section': '',
        'none': False,
        'value': None,
    }
    assert out['tables']['label'] == V.PASSED and 'evidence: languages: ' in capsys.readouterr().err


def test_the_live_glance_is_read_before_the_stored_one():
    rec = full_rec()
    assert ev(rec, 'needs_person')['label'] == V.NONE_FOUND
    e = V.evidence(rec, dict(rec['glance'], needs_person={'total': 2}))['needs_person']
    assert (e['label'], e['section']) == (V.PERSON, 'other-h') and '2 items' in e['text']


# ------------------------------------------------------------------ Must-fix #2: deferred is not "none"
@pytest.mark.parametrize(
    'kind,tag,words',
    [
        ('tables', 'Table', 'Eight tables are left as plain text'),
        ('lists', 'L', 'The nested lists on page 4'),
        ('links', 'Link', 'Printed URLs are not linked'),
        ('alt_text', 'Figure', 'A map needs a description'),
        ('formulas', 'Formula', 'The equations on page 7'),
    ],
)
@pytest.mark.parametrize('where', ['deferrals', 'note', 'apply'])
def test_a_kind_the_ai_deferred_is_never_none_found(kind, tag, words, where):
    rec = full_rec()
    rec['verify']['tree']['types'].pop(tag, None)
    e = ev(rec, kind)
    assert e['label'] == V.NONE_FOUND and e['none'] is True  # nothing tagged, nothing said
    if where == 'deferrals':
        rec['workorder']['deferrals'] = [{'topic': 'x', 'what': words, 'why': 'unclear'}]
    elif where == 'note':
        rec['workorder']['notes_for_reviewer'] = words
    else:
        rec['apply']['deferred'] = [{'what': words, 'why': 'refused'}]
    e = ev(rec, kind)
    assert (
        e['label'] == V.PERSON and e['none'] is False and e['section'] == 'other-h' and 'Check "Deferred."' in e['text']
    )


@pytest.mark.parametrize(
    'kind,tag,done,said',
    [
        (
            'tables',
            'Table',
            {'flatten: false table → paragraphs': 2},
            '2 tables from the original were turned into paragraphs.',
        ),
        ('lists', 'L', {'flatten: false list → paragraphs': 1}, '1 list from the original was turned into paragraphs.'),
        (
            'lists',
            'L',
            {'flatten: false list → paragraphs': 1, 'one-item list → paragraph (rule)': 3},
            '4 lists from the original were turned into paragraphs.',
        ),
    ],
)
def test_what_was_turned_into_paragraphs_is_said_and_never_none_found(kind, tag, done, said):
    rec = full_rec()
    rec['apply']['applied'] = dict(done, **{'table header cells': 5})
    e = ev(rec, kind)
    assert e['label'] in (V.PASSED, V.FOUND) and e['text'].endswith(said)  # some are still tagged
    del rec['verify']['tree']['types'][tag]
    e = ev(rec, kind)
    assert e['label'] == V.PERSON and e['none'] is False and e['text'] == f'No {kind} are tagged. {said}'
    rec['workorder']['deferrals'] = [{'topic': kind, 'what': 'left as text', 'why': 'unclear'}]
    e = ev(rec, kind)
    assert e['section'] == 'other-h' and said in e['text'] and e['text'].endswith('Check "Deferred."')
    other = 'lists' if kind == 'tables' else 'tables'
    assert 'turned into' not in ev(rec, other)['text']


@pytest.mark.parametrize(
    'apply',
    [
        {'rejected': [{'op': 'fix_tables', 'why': 'two rows overlap'}]},
        {'rejected': [{'op': 'retag', 'why': 'not a table'}]},
        {'failed': [{'op': 'fix_tables', 'args': {}, 'error': 'x'}]},
    ],
)
def test_a_refused_or_failed_change_is_never_none_found(apply):
    rec = full_rec()
    del rec['verify']['tree']['types']['Table']
    rec['apply'] = apply
    e = ev(rec, 'tables')
    assert e['label'] == V.PERSON and e['none'] is False and e['section'] == 'other-h'


def test_an_errors_own_words_are_not_a_mention():
    rec = full_rec()
    del rec['verify']['tree']['types']['L']
    rec['apply'] = {'failed': [{'op': 'retag', 'args': {}, 'error': 'list index out of range'}]}
    assert ev(rec, 'lists')['none'] is True


def test_no_tag_and_no_list_of_deferrals_is_not_none():
    rec = without(full_rec(), 'workorder')
    del rec['verify']['tree']['types']['Table']
    e = ev(rec, 'tables')
    assert e['label'] == V.NOT_CHECKED and e['none'] is False


# ------------------------------------------------------------------ Must-fix #3: languages
@pytest.mark.parametrize(
    'state,waiting,by,label',
    [
        ('decided', 3, {}, V.NONE_FOUND),
        ('off', 0, {}, V.NONE_FOUND),
        ('off', 5, {}, V.NOT_CHECKED),
        ('not_run', 5, {}, V.NOT_CHECKED),
        (None, None, {}, V.NOT_CHECKED),
        ('off', 5, {'fr': 2}, V.FOUND),
    ],
)
def test_the_language_step_turned_off_is_not_no_other_language(state, waiting, by, label):
    rec = full_rec()
    rec['language_status'] = {'state': state, 'candidates': waiting}
    rec['verify']['language']['by_language'] = by
    e = ev(rec, 'languages')
    assert e['label'] == label and e['none'] is False
    if by:
        assert 'French (2)' in e['text'] and 'may not be tagged' in e['text']
    if state == 'off' and label == V.NOT_CHECKED:
        assert e['text'] == 'No passages are tagged: the language step was turned off.'


def test_words_that_could_not_be_tagged_are_never_none_found():
    rec = full_rec()
    st = rec['language_status']
    st['unplaced'] = {'count': 12, 'forms': [{'pages': [7, 3]}, {'pages': [3]}, {}]}
    said = '12 words that may be in another language could not be tagged.'
    e = ev(rec, 'languages')
    assert (e['label'], e['text'], e['pages']) == (V.PERSON, 'No passages are tagged. ' + said, [3, 7])
    rec['verify']['language']['by_language'] = {'fr': 2}
    e = ev(rec, 'languages')
    assert e['label'] == V.FOUND and e['text'].endswith(said)


def test_no_words_found_says_when_the_text_is_from_ocr():
    rec = full_rec()
    rec['language_status'] = {'state': 'decided', 'candidates': 0}
    plain = 'The automated check found no words in another language.'
    e = ev(rec, 'languages')
    assert (e['label'], e['text']) == (V.NONE_FOUND, plain)
    for ocr in (
        {'ocr': {'pages_with_ocr_text': [2]}},
        {'ocr': {'pages_with_ocr_text': []}, 'ocr_layer_test': {'pages': [{'page': 1}]}},
    ):
        rec['intake'] = dict(ocr, status='done')
        e = ev(rec, 'languages')
        assert e['label'] == V.NONE_FOUND and e['text'].startswith(plain) and '(OCR) may have misread it' in e['text']


# ------------------------------------------------------------------ Must-fix #4: "Passed" needs every result
@pytest.mark.parametrize(
    'kind,path',
    [
        ('tables', ('verify', 'wcag', 'tables_without_header')),
        ('alt_text', ('verify', 'wcag', 'alt_text')),
        ('alt_text', ('verify', 'figures', 'generic_or_empty')),
        ('links', ('verify', 'wcag', 'links_generic')),
        ('links', ('verify', 'tree', 'annotations_without_Contents')),
        ('spot_check', ('glance', 'safety')),
    ],
)
def test_a_missing_result_is_never_passed(kind, path):
    assert ev(full_rec(), kind)['label'] == V.PASSED
    e = ev(without(full_rec(), *path), kind)
    assert (
        e['label'] in (V.FOUND, V.NOT_CHECKED)
        and e['none'] is False
        and ('not checked' in e['text'] or 'no result' in e['text'])
    )


def test_a_problem_requires_a_person_and_names_its_pages():
    rec = full_rec()
    w = rec['verify']['wcag']
    w['tables_without_header'] = [{'page': 7}, {'page': 3}]
    w['alt_text'] = {'flagged': 1, 'examples': [{'page': 4}]}
    w['links_generic'] = [{'page': 2}]
    out = V.evidence(rec)
    assert [(out[k]['label'], out[k]['pages']) for k in ('tables', 'alt_text', 'links')] == [
        (V.PERSON, [3, 7]),
        (V.PERSON, [4]),
        (V.PERSON, [2]),
    ]


# ------------------------------------------------------------------ 207b (#227): headings, reading order, and contents without links
def headed(counts=None, deferrals=(), **wcag):
    rec = full_rec()
    v = rec['verify']
    rec['workorder']['deferrals'] = list(deferrals)
    v['headings'] = {'counts': counts or {'H1': 1, 'H2': 6}, 'skipped_levels': []}
    v['wcag'].update(
        {
            'headings': {'empty': [], 'long': [], 'repeated': []},
            'reading_order': {'pages_checked': 9, 'flagged': [], 'flagged_count': 0},
            'section_order': {'new_count': 0, 'flagged': []},
        },
        **wcag,
    )
    return rec


def left(what, topic='Headings and Contents', **k):
    return dict({'what': what, 'why': 'unclear', 'pages': [4]}, **({'topic': topic} if topic else {}), **k)


@pytest.mark.parametrize(
    'counts,said', [({'H2': 3}, 'None is at the top level (H1)'), ({'H1': 2, 'H2': 3}, '2 are at the top level (H1)')]
)
def test_headings_need_one_h1(counts, said):
    assert ev(headed(), 'headings')['label'] == V.PASSED
    e = ev(headed(counts), 'headings')
    assert e['label'] == V.PERSON and said in e['text'] and e['section'] == ''


@pytest.mark.parametrize(
    'what',
    [
        'Section titles are not tagged as headings',
        'Contents page and chapter headings are plain text',
        'The contents page is a list. Two headings are missing.',
        'The Contents heading is garbled',
        'The contents page lists a section title on page 6 that is not tagged as a heading',
        'Contents entries are one paragraph. Chapter numbers are apart from their titles.',
    ],
)
def test_a_deferral_about_headings_requires_a_person(what):
    e = ev(headed(deferrals=[left(what, page_range=[6, 7])]), 'headings')
    assert (e['label'], e['pages'], e['section']) == (
        V.PERSON,
        [4, 6, 7],
        'other-h',
    ) and 'left 1 decision about headings' in e['text']


@pytest.mark.parametrize(
    'what',
    [
        'The contents page is tagged as a list',
        'On the contents page, two entries share one item',
        'Table of contents: entries run together',
        'The contents pages are tagged as lists and paragraphs, with part headings as separate lines',
        'The contents page is not tagged as a table of contents',
        'On the contents page, chapter titles are apart from their page numbers',
    ],
)
def test_a_deferral_only_about_the_contents_page_does_not_count(what):
    assert ev(headed(deferrals=[left(what)]), 'headings')['label'] == V.PASSED


def test_a_deferral_without_a_topic_counts_when_it_names_headings():
    for what, label in (
        ('Chapter headings are split', V.PERSON),
        ('The column headings of a table', V.PASSED),
        ('A map needs a description', V.PASSED),
    ):
        assert ev(headed(deferrals=[left(what, topic=None)]), 'headings')['label'] == label, what
    assert (
        ev(headed(deferrals=[left('Headings on a map', topic='Figures'), 'headings, as plain text']), 'headings')[
            'label'
        ]
        == V.PASSED
    )


def test_a_heading_problem_and_a_deferral_are_both_said():
    rec = headed(deferrals=[left('Titles are split')])
    rec['verify']['wcag']['headings']['empty'] = [{'page': 2}]
    e = ev(rec, 'headings')
    assert e['text'].startswith('7 headings: 1 empty. The AI left') and e['pages'] == [2, 4]
    e = ev(headed({'H1': 0}, [left('Titles are split')]), 'headings')
    assert e['label'] == V.PERSON and e['text'].startswith('No headings are tagged. The AI left 1')


def test_pages_read_across_or_in_doubt_require_a_person_and_are_named_once():
    assert ev(headed(), 'reading_order')['label'] == V.PASSED  # a version made before the column checks
    rec = headed()
    ro = rec['verify']['wcag']['reading_order']
    ro['read_across'] = [{'page': 3}]
    rec['verify']['structure_rules'] = {'column_order': {'in_order': [5], 'in_doubt': [3, 8]}}
    e = ev(rec, 'reading_order')
    assert (e['label'], e['pages']) == (V.PERSON, [3, 8])
    assert (
        e['text']
        == 'The text is read straight across the columns on 1 page. The order of the columns could not be confirmed on 1 page.'
    )
    ro.update(flagged=[{'page': 3}], flagged_count=1)
    e = ev(rec, 'reading_order')
    assert (
        e['pages'] == [3, 8]
        and 'across' not in e['text']
        and e['text'].startswith('The reading order jumps back up a column on 1 page.')
    )
    rec = headed()
    rec['verify']['wcag']['reading_order']['read_across'] = []
    rec['verify']['structure_rules'] = {'column_order': {'in_order': [], 'in_doubt': []}}
    assert ev(rec, 'reading_order')['label'] == V.PASSED


@pytest.mark.parametrize(
    'what,why,none',
    [
        ('The contents page is a list', 'The entries carry no contents tagging or links to chapters.', True),
        ('Contents page', 'The entries have no links.', True),
        ('The table of contents is plain text and the entries do not link to pages', '', True),
        ('The contents page has no links', 'The links on page 9 are unclear.', False),
        ('On the contents page a link goes to the wrong page', '', False),
        ('On the contents page no link goes to the right page', '', False),
        ('The contents page is a list', 'The entries do not match their links.', False),
        ('Printed addresses have no links', '', False),
        ('The contents page has no link tags on its annotations', '', False),
        ('The contents page is a list', 'Its annotations are without link tags.', False),
        ('The contents page is a list', 'Its annotations do not have link tags.', False),
    ],
)
def test_contents_entries_without_links_are_not_a_mention_of_links(what, why, none):
    rec = full_rec()
    del rec['verify']['tree']['types']['Link']
    rec['workorder']['deferrals'] = [{'topic': 'Headings and Contents', 'what': what, 'why': why}]
    e = ev(rec, 'links')
    assert e['none'] is none and e['label'] == (V.NONE_FOUND if none else V.PERSON)


def test_an_older_run_has_no_contrast_result():
    e = ev(full_rec(), 'contrast')
    assert e['label'] == V.NOT_CHECKED and e['section'] == ''


def test_the_contrast_check_is_passed_on_as_it_is(monkeypatch):
    got = {
        'state': 'x',
        'label': V.PERSON,
        'text': 'Low contrast on 2 pages.',
        'pages': [1, 2],
        'section': 'text-contrast',
    }
    monkeypatch.setattr(V.contrast, 'evidence', lambda rec: got)
    e = ev(full_rec(), 'contrast')
    assert {k: e[k] for k in ('label', 'text', 'pages', 'section')} == {
        k: got[k] for k in ('label', 'text', 'pages', 'section')
    }


# ------------------------------------------------------------------ OCR text: the app's own, or the PDF's
OWN = {'pages': [{'page': 1}]}


def test_ocr_text_of_either_kind_is_found():
    rec = full_rec()
    e = ev(rec, 'ocr_pages')
    assert e['label'] == V.NONE_FOUND and e['none'] is True
    rec['intake']['ocr_layer_test'] = OWN
    e = ev(rec, 'ocr_pages')
    assert e['label'] == V.PERSON and e['none'] is False and 'OCR text of their own' in e['text']
    rec['intake']['ocr']['pages_with_ocr_text'] = [2, 5]
    e = ev(rec, 'ocr_pages')
    assert e['pages'] == [2, 5] and 'The original also has' in e['text']
    assert ev(without(full_rec(), 'intake'), 'ocr_pages')['label'] == V.NOT_CHECKED


def test_not_applicable_needs_no_note_when_the_pdf_came_with_ocr_text(tmp_path):
    items = dict(
        SR['items'], ocr_pages={'result': 'na'}, links={'result': 'fail'}
    )  # nor does a Fail (Patrick, 2026-12-22)
    assert REL.validate('screen_reader', dict(SR, items=items), {'n_pages': 9})['items']['ocr_pages'] == {
        'result': 'na'
    }
    assert REL.complete({'items': items}, 'screen_reader')


# ------------------------------------------------------------------ the areas, and the scorecard
def test_the_six_areas_hold_each_check_once():
    ks = [k for _, _, xs in REL.AREAS for k in xs]
    assert (
        len(REL.AREAS) == 6 and sorted(ks) == sorted(KEYS) and {REL.section_of(k) for k in REL.SPEC['pac']} == {'pac'}
    )


def record(R, sec, data, **items):
    M.record(R, sec, dict(data, items=dict(data['items'], **items)), say=lambda *a: None, batch=False)


def card(R):
    h = _read(os.path.join(R, 'review.html'))
    i = h.index(W.RESULTS)
    return h, h[i : h.index('</section>', i)]


def text(h):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h)).strip()


def area(c, name):
    """An area's three cells, as text."""
    row = re.search(rf'data-det="[\w-]+">{name}</span>.*?</tr>', c, re.S).group(0)
    return [text(x) for x in re.findall(r'<td[^>]*>(.*?)</td>', row)]


def test_one_part_recorded_is_incomplete_and_says_so(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC)
    h, c = card(R)
    assert (
        'The PAC 2026 part is completed. The Screen-Reader Test part is not recorded yet, so this assessment is incomplete. All 7 checks passed.'
        in c
    )
    assert area(c, 'Color and Contrast')[1:] == ['3 Pass', 'Not Asked in This Part'] and area(c, 'Figures and Math')[
        1:
    ] == ['Not Asked in This Part', 'Not Recorded Yet']
    assert 'Issues Noted' not in c


def test_the_scorecard_shows_issues_notes_and_every_check(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC, contrast={'result': 'fail', 'note': 'Grey <b>captions</b> on page 3'})
    record(
        R,
        'screen_reader',
        dict(SR, notes='Read aloud twice.', fields={'screen_reader': 'NVDA 2026.1', 'pages_checked': '1'}),
        formulas={'result': 'na'},
        tables={'result': 'na'},
    )
    stored = _read(os.path.join(R, 'release', 'checks.json'))
    h, c = card(R)
    assert (
        'Both parts of the evaluation are completed. Of 17 checks, 14 passed, 1 has an issue noted, and 2 do not apply to this book.'
        in c
    )
    assert (
        'Issues Noted (1)' in c
        and c.count('Grey &lt;b&gt;captions&lt;/b&gt; on page 3') >= 2
        and '<b>captions' not in h
    )
    assert 'Screen Reader and Version: NVDA 2026.1 · Pages Checked: 1' in c and 'Other Notes: Screen-Reader Test' in c
    assert (
        area(c, 'Color and Contrast')[1] == '1 Issue Noted 2 Pass'
        and area(c, 'Figures and Math')[2] == '1 Pass 1 Not Applicable'
    )
    assert c.count('Automated Check: ') == 17 and all(
        H.E(REL.label(s, k)) in c for s in REL.SECTIONS for k in REL.SPEC[s]
    )
    H.review_html(R)
    assert _read(os.path.join(R, 'release', 'checks.json')) == stored  # drawing it writes nothing there


def test_not_checked_is_counted_and_never_looks_like_a_pass(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC)
    _, c = card(R)
    assert '1 Not Checked' in area(c, 'Whole Document')[0] or '2 Not Checked' in area(c, 'Whole Document')[0]
    assert re.findall(r'<span class="sc-(\w+)">(?:\d+ )?Not Checked</span>', c) and set(
        re.findall(r'<span class="sc-(\w+)">(?:\d+ )?Not Checked</span>', c)
    ) == {'none'}
    assert '"Not Checked" means that no automated check looked at it. It does not mean that it passed.' in c


def test_results_that_do_not_count_are_named_and_not_counted(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC)
    record(R, 'screen_reader', SR)
    p = os.path.join(R, 'release', 'checks.json')
    d = json.loads(_read(p))
    d['pac'][0]['pdf']['sha256'] = 'b' * 64
    del d['screen_reader'][0]['items']['links']
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(d, f)
    H.review_html(R)
    _, c = card(R)
    assert area(c, 'Whole Document')[1] == 'On a Previous Version' and area(c, 'Title and Language')[1:] == [
        'On a Previous Version',
        'Could Not Be Read in Full',
    ]
    s = re.search(r'sc-sum">(.*?)</p>', c).group(1)
    assert (
        ' passed' not in s
        and s.endswith('so this assessment is incomplete.')
        and c.count('View full results') == 2
        and 'sc-shown' not in c
    )


def test_the_page_stays_one_file_with_one_script_the_app_allows(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC)
    h, c = card(R)
    s = re.findall(r'<script>\n(.*?)\n</script>', h, re.S)
    assert (
        h.count('<script') - h.count('<script type="application/json"') == 1 and len(s) == 1
    )  # a data block is not a script and "querySelectorAll('table.sc')" in s[0] and "script-src 'self' 'sha256-" in W.csp(h)
    assert H._css('scorecard.css') in h and '<link' not in h and ' src=' not in c and '<section' not in c[1:]
    assert W.without_results(h) == (h, True)  # the app's Run Page keeps it


def test_the_details_are_in_the_page_without_the_script_and_in_print(tmp_path):
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC)
    h, c = card(R)
    rows = re.findall(r'<tr role="row" class="sc-det" id="(sc-\w+)">', c)
    assert rows == ['sc-' + a for a, _, _ in REL.AREAS] == re.findall(r'data-det="(sc-\w+)"', c)
    assert (
        'shut' not in c and '<button type="button" class="ftb sc-all" hidden>' in c and 'aria-expanded' not in c
    )  # only the script folds them
    css = H._css('scorecard.css')
    assert '#main .sc .sc-det.shut {display:table-row}' in css[css.index('@media print') :]
    assert (
        all(f'role="{r}"' in c for r in ('table', 'rowgroup', 'row', 'columnheader', 'rowheader', 'cell'))
        and c.count('data-h="Automated Checks"') == 6
    )
    assert '#' not in re.sub(r'/\*.*?\*/', '', css, flags=re.S).replace('#main', '')  # colors only from the palette
    for x in re.findall(r'href="#([^"]+)"', c):
        assert f'id="{x}"' in h


def test_the_card_starts_folded_with_its_heading_as_the_fold(tmp_path):
    """Patrick (2026-12-23): folded in review.html and on the run page; the heading (with the status) stays, and printing
    shows it all. The parts' lines carry no counts, which the summary line has."""
    R = make_run(tmp_path, True)
    record(R, 'pac', PAC, contrast={'result': 'fail'})
    h, c = card(R)
    assert re.search(
        r'<details id="mc-fold"><summary><h2 id="mc-h">Accessibility Evaluation: [^<]+</h2></?summary>', c
    ) and c.rstrip().endswith('</details>')
    assert (
        re.search(r'<strong>PAC 2026:</strong> Completed by Kim on \w+ \d+, \d{4}(?! ·)', c)
        and ' items' not in c
        and 'noted' not in c.split('sc-sum')[0]
    )
    css = H._css('report-page.css')
    assert (
        css.count('#main .band>.body,#main #mc-fold>.body {padding:') == 2
    )  # wide and narrow: its text keeps the other cards' inset
    assert re.search(
        r'#mc-fold::details-content \{[^}]*content-visibility:visible[^}]*height:auto', css[css.index('@media print') :]
    )
