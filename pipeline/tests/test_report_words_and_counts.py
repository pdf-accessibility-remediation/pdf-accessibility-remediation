"""What the reports tell library staff to do, what they call a refused rule, and that their counts agree (lib/plainwhy.py, lib/notapplied.py,
lib/topics.py, lib/report_html_helpers.py, lib/reportlocal.py). Made-up books only.

    python -m pytest tests/test_report_words_and_counts.py -q
"""

import json
import os
import re
import subprocess
import sys

import pytest
from test_band_whole_lines import report

import report_html
from lib import glance, notapplied, pagenums, plainwhy, report_html_helpers, reportlocal, rulemisses, structrows, topics

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTE = 'The rule for PDF 2 hides only the repeated printing.'
NOT_APPLIED = 'The pipeline could not apply this rule on PDF 2, so the text may still be read twice.'
LEFT = 'running head "repeated table header" (rule 1) left visible on PDF 2'


def cite(pages):
    return ', '.join(f'PDF {page}' for page in pages)


def refusal(tag, label='repeated table header', page=2):
    return {
        'op': f'artifact {label} ({tag}, 0)',
        'why': 'element is not a single marked-content run',
        'page': page,
    }


def section(md, title):
    return md.split(title, 1)[1].split('\n### ')[0].split('\n## ')[0]


# ------------------------------------------------------------------ what to do when the language step did not run
@pytest.mark.parametrize('src', ['exec:han', 'vera:7.2-29', 'vera:7.2-2'])
def test_languages_is_named_only_when_the_language_step_ran(src):
    row = {'src': src, 'kind': 'executor', 'text': 'x'}
    ran, not_run = (plainwhy.to_do(row, languages=languages) for languages in (True, False))
    assert ran == plainwhy.to_do(row)
    if src in ('exec:han', 'vera:7.2-29'):
        assert '"Languages"' in ran and '"Languages"' not in not_run
        assert ('new run of the original PDF with the language step turned on' in not_run) == (src == 'exec:han')
        assert ("correct their language in the PDF's tags" in not_run) == (src != 'exec:han')
    else:  # the book's main language is missing: the review page asks for it with or without the step
        assert ran == not_run == plainwhy.LANGUAGE


@pytest.mark.parametrize(
    'apply, ran',
    [
        ({'han_only_runs': 3, 'han_only_open': None}, False),
        ({'han_only_runs': 3, 'han_only_open': 2}, True),
        ({'han_only_runs': 3}, True),  # a record from before this was kept
    ],
)
def test_the_report_gives_the_advice_for_its_own_run(apply, ran):
    record = {'apply': apply, 'workorder': {}, 'verify': {}, 'sections': []}
    failed = {'id': '7.2-29', 'failed': 1, 'pages': [1]}
    record['verify'] = {'verapdf': {'rules': [failed]}}
    (row,) = [x for x in glance.glance(record, None, sections=[])['issues'] if x['src'] == 'exec:han']
    assert ('Choose the language of each on the review page' in row['note']) == ran
    assert ('language step turned on' in row['note']) == (not ran)


# ------------------------------------------------------------------ the text of a tag that was not hidden
def test_a_refused_tag_is_quoted_and_lines_alike_are_one(tmp_path):
    tags = {'42 0': '나라 나라', '44 0': '이름 이름', '46 0': 'P', '48 0': 'P'}
    digest = {'elements': [{'obj': tag, 'page': 1, 'text': text} for tag, text in tags.items()]}
    log = {'rejected': [refusal(42), refusal(44), refusal(46), refusal(48), refusal(50)]}
    md, record = report(tmp_path, [], log, digest=digest)
    said = section(md, 'Decisions Not Applied (5)')
    start = '- **Text to hide as a running head, page number or other decoration: "repeated table header"** on PDF 2'
    assert [line.split(start)[1].split(':')[0] for line in said.splitlines() if line.startswith(start)] == [
        ', the text "나라 나라"',
        ', the text "이름 이름"',
        ', the text "P" (2 places)',
        '',  # the audit names no text
    ]
    (listed,) = [s for s in record['sections'] if 'decisions not applied' in str(s['title']).lower()]
    assert sum(item.get('n_entries', 1) for item in listed['items'] if item['text'].startswith('- **')) == 5
    assert [row.get('tag_text') for row in record['apply']['rejected']] == [*tags.values(), None]


def test_the_text_of_a_dropped_decision_is_kept_when_the_audit_is_gone(tmp_path):
    drop = {'where': 'artifacts.elements', 'item': {'obj': '10 0', 'label': 'ornament'}, 'why': 'x'}
    digest = {'elements': [{'obj': '10 0', 'page': 2, 'text': 'Boats'}]}
    report(tmp_path, [], {}, digest=digest, dropped=[drop])
    run = tmp_path / 'run'
    first = json.loads((run / 'record.json').read_text(encoding='utf-8'))
    (tmp_path / 'audit' / 'digest.json').write_text('{}', encoding='utf-8')
    (run / 'old.json').write_text(json.dumps(first), encoding='utf-8')
    again = [sys.executable, os.path.join(PIPE, 'report.py'), str(run), str(tmp_path / 'audit'), '--keep']
    subprocess.run([*again, f'--from-record={run / "old.json"}'], check=True, capture_output=True)
    assert (run / 'review.md').read_text(encoding='utf-8').count('the text "Boats"') == 1


def test_only_a_decision_to_hide_a_tag_gets_its_text():
    elements = {'10 0': {'text': 'Boats'}, '20 0': {'text': ' '}, '30 0': {'text': 'A long…'}}
    rows = [
        {'op': 'alt 10 0'},
        {'op': 'artifact folio (20, 0)'},
        {'op': 'artifact folio (99, 0)'},
        {'op': 'artifact p2 mcid 7'},
        {'where': 'flatten', 'item': '10 0'},
        {'where': 'artifacts.elements', 'item': {'obj': ['10 0']}},
        {'where': 'artifacts.elements', 'item': None},
        {'op': 'artifact folio (10, 0)', 'tag_text': 'kept'},
        'odd',
    ]
    assert notapplied.with_text(rows, elements, None) == rows
    (whole,) = notapplied.with_text([{'op': 'artifact 30 0'}], elements, {'elements': {'30 0': 'A long day'}})
    assert whole['tag_text'] == 'A long day'
    (bare,) = notapplied.with_text([{'where': 'artifacts.elements[0]', 'item': '10 0'}], elements)
    assert bare['tag_text'] == 'Boats'


def test_lines_that_differ_in_page_or_reason_stay_apart():
    rows = [refusal(1), refusal(2, page=3), {**refusal(3), 'why': 'not in the structure tree'}, refusal(4)]
    said = notapplied.lines(rows, cite, 9, lambda _row: '')
    assert len(said) == 3 and ' (2 places): ' in said[0] and not [s for s in said[1:] if 'places' in s]


# ------------------------------------------------------------------ the AI's note on a rule that was not carried out
def test_the_ais_note_stays_and_the_refusal_is_said_beside_it(tmp_path):
    left = {'what': LEFT, 'why': 'x', 'pages': [2], 'rule': 1}
    md, record = report(
        tmp_path, [], {'rejected': [refusal(42)], 'deferred': [left]}, order={'notes_for_reviewer': NOTE}
    )
    assert f'Reviewer note from the AI: {NOTE}\n\n{NOT_APPLIED}\n' in md
    assert '- "repeated table header" (rule 1) left visible on PDF 2: x' in md and 'running head "repeated' not in md
    rows = record['glance']['issues']
    (row,) = [x for x in rows if x['src'] == 'check:The pipeline applied every decision']
    assert not [x for x in rows if x['src'].startswith('exec:running head')]
    assert row['sources'] == ['check', 'executor'] and '"repeated table header" left visible' in row['note']
    assert 'running head or page number' not in row['note']


@pytest.mark.parametrize(
    'text, said',
    [
        (NOTE, NOT_APPLIED),
        (
            'The repeated header on PDF 1-3 is hidden.',
            NOT_APPLIED.replace('apply this rule', 'hide this text').replace('the text', 'it'),
        ),
        ('A rule hides the table header on PDF 2.', NOT_APPLIED),  # its label says "repeated"
        ('The rule for PDF 1 hides it. See PDF 2.', ''),  # another sentence names the page
        ('The rule for PDF 3 hides the repeated row.', ''),
        ('The rule for PDF 22 hides the repeated row.', ''),
        ('The table goes on to PDF 2, where its names are repeated.', ''),  # no word on hiding
        ('The page number on PDF 2 is hidden by a rule.', ''),  # another kind of text
        ('No rule hides the repeated row on PDF 2.', ''),
        ('The repeated row on PDF 2 is not hidden.', ''),
        ('', ''),
        (None, ''),
    ],
)
def test_the_sentence_is_added_only_where_the_note_names_the_refused_page(text, said):
    assert notapplied.rule_note(text, {'rejected': [refusal(42)]}, cite) == said


@pytest.mark.parametrize(
    'log', [None, {}, {'rejected': None, 'deferred': None}, {'rejected': [{'op': 'alt 1 0', 'page': 2}]}]
)
def test_nothing_is_added_without_a_refused_rule(log):
    assert notapplied.rule_note(NOTE, log, cite) == ''


def test_a_text_that_stands_once_is_not_said_to_be_read_twice():
    log = {'rejected': [refusal(7, 'folio', 4)]}
    said = notapplied.rule_note('A rule hides the page number on PDF 4.', log, cite)
    assert said == 'The pipeline could not apply this rule on PDF 4, so the text may still be read aloud.'


def test_a_note_for_a_person_says_it_too():
    asked = [{'what': 'Check the header row', 'why': NOTE, 'pages': [2]}, {'what': 'Check PDF 2', 'why': 'x'}, 'odd']
    notes = structrows.page_notes({}, asked, None, {'deferred': [{'what': LEFT, 'pages': [2]}]})
    assert notes == {0: NOT_APPLIED}


# ------------------------------------------------------------------ the AI's labels
@pytest.mark.parametrize(
    'what, shown',
    [
        (LEFT, '"repeated table header" (rule 1) left visible on PDF 2'),
        (
            'running head "hidden filler text (untagged-owner)" was not hidden on PDF 3',
            '"hidden filler text (where it has no tag)" was not hidden on PDF 3',
        ),
        (
            'running foot "folio (tagged)" left visible on PDF 3',
            'running foot "folio (where it has a tag)" left visible on PDF 3',
        ),
        (
            '2 orphan runs in the top band were not matched by rule "folio (untagged)"',
            '2 orphan runs in the top band were not matched by rule "folio (where it has no tag)"',
        ),
        ('Odd tag "a (tagged)" on PDF 3', 'Odd tag "a (tagged)" on PDF 3'),  # no rule: the words are the book's
        ('running head "The Table" left visible on PDF 3', 'running head "The Table" left visible on PDF 3'),
        ('CJK mixed with Latin in one run', 'CJK mixed with Latin in one run'),
        (None, ''),
    ],
)
def test_a_rule_is_called_what_it_hides(what, shown):
    assert topics.rule_row(what) == shown


TWO_RULES = [
    {'label': 'hidden filler text (tagged)', 'pages': [1, 2], 'regex': 'x', 'band': 'any'},
    {'label': 'hidden filler text (untagged-owner)', 'pages': [1, 2], 'regex': 'x', 'band': 'any', 'orphans': True},
]


@pytest.mark.parametrize('failed, tag', [(1, 'a'), (2, 'no')])
@pytest.mark.parametrize('old', [False, True], ids=['new log', 'older log'])
def test_two_rules_for_one_text_are_told_apart(tmp_path, failed, tag, old):
    """The AI's marks are not shown, and every place that names the rule which hid nothing names that one: they differ in nothing but the tag."""
    raw = TWO_RULES[failed - 1]['label']
    what = f'running head "{raw}" was not hidden on ' if old else topics.rh_deferred_what(raw, 'was not hidden', '')
    log = {
        'deferred': [{'what': f'{what}PDF 1–2', 'why': rulemisses.ONE, 'pages': [1, 2], 'rule': failed}],
        'applied': {f'artifact: "{TWO_RULES[2 - failed]["label"]}" (inside a form)': 5},
    }
    md, record = report(tmp_path, TWO_RULES, log)
    label, other = (f'"hidden filler text (where it has {one} tag)"' for one in (tag, 'no' if tag == 'a' else 'a'))
    assert 'Rule 1, "hidden filler text (where it has a tag)": ' in md
    assert 'Rule 2, "hidden filler text (where it has no tag)": ' in md
    assert f'- {label} was not hidden on PDF 1–2: ' in md and f'| artifact: {other} (inside a form) | 5 |' in md
    (row,) = [x for x in record['glance']['issues'] if 'filler' in x['text']]
    assert row['text'] == f'{label} not found on PDF 1–2'
    page = (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')
    assert not [text for text in (md, page) if '(tagged)' in text or 'untagged-owner' in text]


def test_a_refusal_is_said_of_its_own_rule_only():
    """Two rules for one text: the pages of one never stand for the other's."""
    log = {'rejected': [refusal(7, TWO_RULES[0]['label'], 1)]}
    log['deferred'] = [{'what': topics.rh_deferred_what(TWO_RULES[1]['label'], 'left visible', 'PDF 2'), 'pages': [2]}]
    assert notapplied.hiding_refused(log) == {
        'hidden filler text (where it has a tag)': {1},
        'hidden filler text (where it has no tag)': {2},
    }


@pytest.mark.parametrize(
    'label, shown',
    [
        ('folio (Tagged owner)', 'folio (where it has a tag)'),
        ('folio (untagged) at the foot', 'folio (where it has no tag) at the foot'),
        ('(untagged-owner)', ''),
        ('folio (tagged by hand)', 'folio (tagged by hand)'),
        ('folio', 'folio'),
        (None, ''),
    ],
)
def test_the_ais_mark_on_tags_in_plain_words(label, shown):
    assert topics.staff_label(label) == shown == topics.staff_label(topics.staff_label(label))


def test_a_dropped_or_refused_decision_has_the_plain_label_too():
    dropped = {'where': 'artifacts.text_rules[1]', 'item': TWO_RULES[1], 'why': 'x'}
    refused = {'op': 'artifact hidden filler text (untagged-owner) (7, 0)', 'page': 1, 'why': 'x'}
    for row in (dropped, refused):
        (said,) = notapplied.lines([row], cite, 9, lambda _row: '')
        assert ': "hidden filler text (where it has no tag)"' in said and 'untagged' not in said


# ------------------------------------------------------------------ counts
def misfit(count=1):
    return {
        'kind': 'executor',
        'text': 'Language tag "x" names Hawaiian, but "Tengan" is not spelled with Hawaiian letters: "Tengan"',
        'count': count,
        'src': 'exec:x',
    }


def more(count):
    return {**misfit(), 'text': f'{count} more language names whose words look like another language', 'src': 'exec:m'}


@pytest.mark.parametrize(
    'rows, says',
    [
        (
            [misfit(5), *[misfit()] * 11, misfit(4), more(8)],
            '28 language tags whose words look like another language (20 in the 13 lines below, 8 more)',
        ),
        ([misfit(), misfit(), more(5)], '7 language tags whose words look like another language (2 listed, 5 more)'),
        ([misfit(3), more(5)], '8 language tags whose words look like another language (3 in the line below, 5 more)'),
        ([misfit(3), misfit()], '4 language tags whose words look like another language (in the 2 lines below)'),
        ([misfit(), misfit()], '2 language tags whose words look like another language'),
    ],
)
def test_a_grouped_row_counts_every_place(rows, says):
    (row,) = topics.fold_issues(rows)
    assert row['text'] == says and row['count'] == len(rows)


def test_invalid_language_tags_are_counted_the_same_way():
    one = {**misfit(3), 'text': 'Language tag "xx-yy" is not a valid language tag'}
    rest = {**misfit(), 'text': '4 more language tags that are not valid language tags'}
    (row,) = topics.fold_issues([one, {**one, 'count': 1}, rest])
    assert row['text'] == '8 invalid language tags (4 in the 2 lines below, 4 more)'


@pytest.mark.parametrize(
    'rows, says',
    [
        ([misfit(5), misfit()], ', grouped into 1 row'),
        ([misfit(), misfit(), {'kind': 'executor', 'text': 'y', 'src': 'exec:y'}], ', grouped into 2 rows'),
        ([misfit(5), {'kind': 'ai', 'text': 'z', 'src': 'ai:0'}], ''),  # one finding, one row
        ([{'kind': 'executor', 'text': 't', 'src': 'lang:unplaced', 'n': 3}], ', including 3 language tags not placed'),
        (
            [misfit(), misfit(), {'kind': 'executor', 'text': 't', 'src': 'lang:unplaced', 'n': 3}],
            ', including 3 language tags not placed, grouped into 2 rows',
        ),
        ([], ''),
    ],
)
def test_the_line_by_source_says_why_the_table_is_shorter(rows, says):
    assert report_html_helpers.pipeline_note(rows) == says


@pytest.mark.parametrize(
    'whats, says',
    [
        ([], '0 deferred'),
        (['a', 'b'], '2 deferred'),
        (['a', 'a', 'b'], '3 places deferred in 2 findings'),
        (['a', 'a'], '2 places deferred in 1 finding'),
    ],
)
def test_places_and_findings_are_told_apart(whats, says):
    assert reportlocal.deferred_count({'what': what} for what in whats) == says


def test_the_check_and_the_overview_agree(tmp_path):
    rows = [{'what': 'Odd tag', 'why': 'x', 'pages': [page]} for page in (1, 2)] + [{'what': 'Other', 'why': 'y'}]
    pdfua = {'what': 'Claim', 'why': 'z', 'scope': 'pdfua'}
    md, record = report(tmp_path, [], {'deferred': [*rows, pdfua]})
    assert '| 3 places deferred in 2 findings, and 1 for PDF/UA only (listed under' in md
    assert record['glance']['needs_person']['executor_deferrals'] == 2
    page = (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')
    assert '3 places deferred in 2 findings (listed under' in page
    assert reportlocal.deferred_count([pdfua]) == '1 deferred for PDF/UA only'
    assert reportlocal.deferred_count([rows[2], pdfua]) == '1 deferred, and 1 for PDF/UA only'


@pytest.mark.parametrize('added, shown', [(0, 12), (3, 9)])
def test_the_batch_page_leaves_out_what_the_reviewer_added(tmp_path, monkeypatch, added, shown):
    book = tmp_path / 'book'
    book.mkdir()
    (book / 'record.json').write_text('{}', encoding='utf-8')
    (book / 'review.html').write_text('x', encoding='utf-8')
    summary = {
        'verapdf': {},
        'ready': False,
        'needs_person': {'total': 0, 'ai_deferrals': 0, 'executor_deferrals': 0, 'check_rows': 0},
        'ai_decisions': {'count': 12, 'added': added},
        'ship': [{'ok': True}],
    }
    monkeypatch.setattr(report_html, 'glance_of', lambda *_args: summary)
    monkeypatch.setattr(report_html, 'safety_state', lambda _glance: 'ok')
    (row,) = report_html.summary_rows(str(tmp_path))
    assert row['ai'] == shown
    report_html.summary_html(str(tmp_path))
    page = (tmp_path / 'summary.html').read_text(encoding='utf-8')
    assert f'<td class="num" data-v="{shown}">{shown}</td>' in page


# ------------------------------------------------------------------ single sentences
def test_the_words_for_captions_of_hidden_pictures():
    assert reportlocal.made_ordinary(1) == (
        '1 caption of a hidden decorative picture is now an ordinary paragraph, and screen readers still read it. '
        "No action is required unless it starts a section. In that case, set its heading level in the PDF's tags."
    )
    assert reportlocal.made_ordinary(19) == (
        '19 captions of hidden decorative pictures are now ordinary paragraphs, and screen readers still read them. '
        "No action is required unless one of them starts a section. In that case, set its heading level in the PDF's tags."
    )


def test_one_line_and_several():
    assert pagenums.counted('numeral', 1) == '1 unclear numeral (a roman numeral in mixed letter case)'
    assert pagenums.counted('numeral', 2) == '2 unclear numerals (roman numerals in mixed letter case)'
    assert {pagenums.counted(group, 1).split(' ', 1)[0] for group in pagenums.WORDS} == {'1'}


def test_a_finding_on_the_outermost_tags_is_about_the_whole_book():
    assert report_html_helpers.no_pages({'src': 'check:One Document root'}) == 'Whole book'
    assert report_html_helpers.no_pages({'src': 'check:No empty tags'}) == 'see the details'
    assert report_html_helpers.no_pages({}) == 'see the details'


@pytest.mark.parametrize('file', ['report.py', 'intake.py', 'lib/auditrows.py', 'lib/plainwhy.py', 'lib/notapplied.py'])
def test_no_inner_names_in_the_words_for_staff(file):
    with open(os.path.join(PIPE, file), encoding='utf-8') as source:
        text = ''.join(line for line in source if not line.lstrip().startswith('#'))  # a comment is for a developer
    for words in (
        "today's limit",
        "today's checks",
        'with move_section:',
        'kept with `keep_lists`',
        'overlap in InDesign books',
        'on bringing PDF',
        "earlier test book's glossary",
    ):
        assert words not in text, words
    assert re.search(r'def |import ', text)  # the file was read


@pytest.mark.parametrize(
    'error', ["TypeError: 'NoneType' object is not iterable", 'KeyError', 'PdfError: x', 'UserWarning: y']
)
def test_an_unexpected_error_promises_nothing_about_the_pdf(error):
    """A step may fail after it changed a part of the tag tree: only a look at the PDF tells."""
    said = plainwhy.refused(error)
    assert said == 'the step stopped with an unexpected error, so a person inspects the PDF and the run log'
    listed = plainwhy.refused_counts([{'op': 'join_spaces', 'error': error}])
    assert said in listed and not re.search(r'changed nothing|nothing changed|no change|unchanged', listed)
