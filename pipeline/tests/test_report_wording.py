"""What review.md says in words, so that a count of one reads as one, a page is named when it is known, and nothing that was left out reads as done (#227).
Made-up runs, no PDF content and no model.

    python -m pytest tests/test_report_wording.py -q
"""

import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_whole_lines import report  # noqa: E402
from test_vera_rules import fault, result  # noqa: E402

from lib.hyphenlines import hyphen_line  # noqa: E402

SET = 'Spoken text set by the AI (should match what is printed):'
UNNEEDED = 'Spoken text left out because the words already read this way: '
NO_PAGE = 'page: not on this tag'
TREE = {
    'root_children': {'Document': 1},
    'parenttree_missing': 0,
    'parenttree_mismatched': 0,
    'annotations_unresolved': 0,
    'annotations_without_Contents': 0,
    'stale_OBJRs': 0,
    'nested_Link_in_Link': 0,
}


def line_with(md, start):
    (found,) = [x for x in md.splitlines() if x.startswith(start)]
    return found


# ------------------------------------------------------------------ counts
@pytest.mark.parametrize(
    'count, found, remains',
    [
        (0, '0 orphan runs', '0 orphan runs remain'),
        (1, '1 orphan run', '1 orphan run remains'),
        (2, '2 orphan runs', '2 orphan runs remain'),
        (None, 'not counted orphan runs', 'not counted orphan runs remain'),
    ],
)
def test_orphan_runs_are_counted_in_words_that_fit(tmp_path, count, found, remains):
    before = {
        'unowned_content': ['1|x'] if count == 1 else ['1|x', '2|y'],
        'unowned_content_totals': {'orphan': count or 0, 'untagged': count or 0},
    }
    md, rec = report(tmp_path, [], {}, checks={'tree': {**TREE, 'content_mcids_not_in_tree': count}}, digest=before)
    assert line_with(md, '| All marked text reachable from the tag tree |').endswith(f'| {found} |')
    said = next(x for x in md.splitlines() if 'outside the tag tree: ' in x)
    assert f'After this run: 0 untagged characters, {remains}' in said
    if count == 1:
        assert said.startswith(
            '1 page had text outside the tag tree: 1 orphan run (marked, but no tag owns it) and 1 untagged run. '
        )
        assert any('from the tag tree: 1 orphan run' in x['text'] for x in rec['glance']['issues'])
        assert 'orphan runs' not in md
    else:
        assert said.startswith('2 pages had text') and 'no tag owns them) and ' in said and ' untagged runs. ' in said


@pytest.mark.parametrize(
    'count, said',
    [
        (
            1,
            '; 1 on scanned pages has its hidden hyphen replaced by a soft hyphen at the same place, which means that it is there only',
        ),
        (
            5,
            '; 5 on scanned pages have their hidden hyphens replaced by soft hyphens at the same place, which means that they are there only',
        ),
    ],
)
def test_the_hidden_hyphens_of_scanned_pages(count, said):
    (_, line) = hyphen_line({}, {}, {'verified': count, 'in_font': {'original': 0, 'result': count}})
    assert said in line and 'hyphen replaced by soft hyphens' not in line


# ------------------------------------------------------------------ veraPDF
def test_the_wider_count_of_rules_names_both_standards(tmp_path):
    """The line above it counts WCAG's rules alone, so the two numbers can differ."""
    other = {**fault('7.1-8', 1), 'scope': 'ua_only', 'wcag': []}
    report(tmp_path, [], {}, checks={'verapdf': result(fault('7.1-3', 2))})
    (tmp_path / 'audit' / 'verapdf.json').write_text(json.dumps(result(fault('7.1-3', 2), other)), encoding='utf-8')
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'report.py')
    subprocess.run([sys.executable, script, str(tmp_path / 'run'), str(tmp_path / 'audit'), '--keep'], check=True)
    row = line_with(
        (tmp_path / 'run' / 'review.md').read_text(encoding='utf-8'),
        '| veraPDF: no rule newly failing or failing more often |',
    )
    assert 'WCAG and PDF/UA rules: 1 fixed · ' in row


# ------------------------------------------------------------------ spoken texts
SHOWN = 'An Aloha Economy— Give, Take'
SPACE = {
    'obj': '5 0',
    'page': 1,
    'printed': SHOWN,
    'raw': 'An Aloha Economy—Give, Take ',
    'spoken': SHOWN,
    'outcome': 'narrowed',
    'groups': [{'printed': 'Economy—', 'spoken': 'Economy— ', 'space': 'after'}],
}


def accepted(tmp_path, *rows):
    md, _ = report(tmp_path, [], {'actual_text_checked': {'accepted_different': list(rows), 'rejected': []}})
    return [x for x in md.splitlines() if x.startswith('- Accepted, ')]


def test_a_change_of_spacing_alone_says_so(tmp_path):
    """Both texts look the same here, so "reads A → spoken A" told nobody what had changed."""
    (said,) = accepted(tmp_path, SPACE)
    assert said == f'- Accepted, PDF 1: only the spacing changes in "{SHOWN}". A space is added after “Economy—”.'


def test_any_other_change_shows_both_texts(tmp_path):
    case = {'obj': '6 0', 'page': 1, 'printed': 'ChaPter 1', 'raw': 'ChaPter 1', 'spoken': 'Chapter 1'}
    spaced = {'obj': '7 0', 'page': 1, 'printed': 'Chap ter 2', 'raw': 'Chap ter 2', 'spoken': 'Chapter 2'}
    hyphen = {'obj': '8 0', 'page': 2, 'printed': 'Harbor life', 'raw': 'Har-bor life', 'spoken': 'Harbor life'}
    said = accepted(tmp_path, case, spaced, hyphen)
    for row, line in zip((case, spaced, hyphen), said, strict=True):
        assert f'the text in the PDF reads "{row["printed"]}" → spoken "{row["spoken"]}". ' in line


def test_a_spoken_text_that_was_not_needed_is_not_listed_as_set(tmp_path):
    order = {'actual_text': [{'obj': f'{n} 0', 'text': f'Chapter {n}'} for n in (5, 6, 7)]}
    digest = {'elements': [{'obj': f'{n} 0', 'page': 1, 'type': 'H2'} for n in (5, 6, 7)]}
    outcomes = {'5 0': 'narrowed', '6 0': 'not_needed', '7 0': 'whole'}
    items = [{'obj': o, 'page': 1, 'outcome': how} for o, how in outcomes.items()]
    md, _ = report(tmp_path, [], {'spoken_text': {'items': items}}, order=order, digest=digest)
    assert f'{SET}\n\n| Page | Text |\n|---|---|\n| PDF 1 | Chapter 5 |\n| PDF 1 | Chapter 7 |\n\n' in md
    assert UNNEEDED + 'PDF 1, "Chapter 6"\n' in md


def test_no_empty_table_when_none_was_needed(tmp_path):
    order = {'actual_text': [{'obj': '5 0', 'text': 'Chapter 5'}]}
    log = {'spoken_text': {'items': [{'obj': '5 0', 'page': 2, 'outcome': 'not_needed'}]}}
    md, _ = report(tmp_path, [], log, order=order)
    assert SET not in md and UNNEEDED + 'PDF 2, "Chapter 5"\n' in md


# ------------------------------------------------------------------ pages
def test_a_tag_that_names_no_page_is_cited_by_the_page_that_was_found_for_it(tmp_path):
    """apply.py finds it from the tags around it and inside it. A figure's own entry in the digest names it too."""
    order = {
        'actual_text': [{'obj': f'{n} 0', 'text': f'Words {n}'} for n in (5, 6, 7, 8)],
        'retype': [{'obj': '9 0', 'type': 'Span'}],
    }
    log = {
        'spoken_text': {'items': [{'obj': '5 0', 'page': 2, 'outcome': 'whole'}]},
        'rejected': [
            {'op': 'actual_text 6 0', 'why': 'no printed text', 'page': 1},
            {'op': 'actual_text 8 0', 'why': 'x'},
        ],
    }
    figures = [{'obj': f'{n} 0', 'page': 2, 'alt': None, 'image': None, 'next': None} for n in (7, 9)]
    md, _ = report(tmp_path, [], log, order=order, digest={'figures': figures})
    assert '| PDF 2 | Words 5 |' in md and '| PDF 2 | Words 7 |' in md and 'PDF 1, "Words 6"' in md
    assert '| PDF 2 | (no text) | Figure | Span |' in md
    assert f'{NO_PAGE}, "Words 8"' in md, 'a page that nothing names is never made up'


# ------------------------------------------------------------------ retyped tags
def retyped(tmp_path, *kinds):
    """kinds: (the style now, its level, the type asked for)."""
    order = {'retype': [{'obj': f'{n} 0', 'type': kind} for n, (_s, _l, kind) in enumerate(kinds, 5)]}
    lines = [
        {'obj': f'{n} 0', 'page': 1, 'style': style, **({'level': level} if level else {}), 'text': f'Line {n}'}
        for n, (style, level, _kind) in enumerate(kinds, 5)
    ]
    return report(tmp_path, [], {}, order=order, digest={'headings': lines})[0]


def test_a_tag_that_had_the_type_already_is_not_listed_as_retyped(tmp_path):
    md = retyped(tmp_path, ('H2', 'H2', 'H2'), ('P', None, 'H2'), ('H3', 'H3', 'H3'), ('H1', 'H1', 'H2'))
    assert (
        'Elements Retyped by the AI (2)' in md and '| PDF 1 | Line 6 | P | H2 |\n| PDF 1 | Line 8 | H1 | H2 |\n\n' in md
    )
    assert '| H2 | H2 |' not in md and '| H3 | H3 |' not in md
    assert '2 more were named with the type they already had, so nothing changed there.' in md


def test_a_style_that_became_a_real_heading_is_still_listed(tmp_path):
    """The file's own style "Head_2" had the level, and the tag is a standard H2 now."""
    md = retyped(tmp_path, ('Head_2', 'H2', 'H2'))
    assert (
        'Elements Retyped by the AI (1)' in md and '| PDF 1 | Line 5 | H2 | H2 |' in md and 'nothing changed' not in md
    )


def test_the_section_stays_when_nothing_changed(tmp_path):
    md = retyped(tmp_path, ('H2', 'H2', 'H2'))
    assert 'Elements Retyped by the AI (0)' in md and '| Page | Text | Before | After |' not in md
    assert '1 more was named with the type it already had, so nothing changed there.' in md


# ------------------------------------------------------------------ the AI's note
NOTE = 'Running heads and page numbers are hidden.'
BEFORE = 'The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. '


@pytest.mark.parametrize(
    'log, dropped, where',
    [
        ({'rejected': [{'op': 'artifact x', 'why': 'y'}]}, (), '"Decisions Not Applied"'),
        ({'deferred': [{'what': 'running head "x" was not hidden', 'why': 'y'}]}, (), '"Deferred by the Pipeline"'),
        (
            {'deferred': [{'what': 'running head "x" was not hidden', 'why': 'y'}]},
            [{'where': 'toc', 'item': {}, 'why': 'z'}],
            '"Deferred by the Pipeline" and "Decisions Not Applied"',
        ),
        ({}, (), None),
    ],
    ids=['refused', 'deferred', 'both', 'all done'],
)
def test_the_ais_note_is_told_from_what_was_done(tmp_path, log, dropped, where):
    """The note is quoted as written, and the line after it says that it isn't the result, when something wasn't done."""
    md, _ = report(tmp_path, [], log, order={'notes_for_reviewer': NOTE}, dropped=dropped)
    assert f'\nReviewer note from the AI: {NOTE}\n' in md
    if where:
        assert f'{NOTE}\n\n{BEFORE}What was not done is listed under {where}.\n' in md
        for name in where.replace('"', '').split(' and '):
            assert any(x.startswith('### ') and name in x for x in md.splitlines()), name
    else:
        assert BEFORE not in md
