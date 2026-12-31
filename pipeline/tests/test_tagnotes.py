"""lib/tagnotes.py: the report on the tag-tree index and on empty tags that were kept says how many and where, without the numbers and names of
the PDF format, which the record keeps.

    python -m pytest tests/test_tagnotes.py -q
"""

import re

import pytest
from test_band_whole_lines import report

from lib import tagnotes

RAW = re.compile(r'ParentTree|IDTree|MCID|\bkey \d|/(?:ActualText|Alt|ID|E)\b')
CLEANUP = {
    'parenttree': [
        {'key': 7, 'mcid': 48, 'page': 2, 'tag': 'Link'},
        {'key': 7, 'mcid': 49, 'page': 2, 'tag': 'Link'},
        {'key': 3, 'mcid': 5, 'page': 1, 'tag': 'SERTF'},
        {'key': 6754, 'mcid': 33085, 'page': None, 'tag': 'Artifact'},
        {'key': 9, 'page': None, 'tag': '?'},
    ],
    'idtree': [{'id': 'note-0838', 'tag': 'Note'}, {'id': 'x', 'tag': 'null: points at nothing'}],
}
STEPS = {
    'tag tree index: entries pointing outside the tree cleared (ParentTree)': 5,
    'tag tree index: entries pointing outside the tree removed (IDTree)': 2,
}


def pg(page):
    return f'PDF {page}'


def pgs(pages):
    return ', '.join(pg(page) for page in sorted(set(pages)))


def on_page(page):
    return '(page: not on this tag)' if page is None else f'on {pg(page)}'


def test_the_cleared_entries_are_counted_by_page():
    lines = tagnotes.index_section(CLEANUP, 8, pg)
    assert lines[0] == '### 8. Tag-tree index entries cleared (7)'
    entries = [x for x in lines if x.startswith('- ')]
    assert entries == [
        '- PDF 1: 1 entry',
        '- PDF 2: 2 entries',
        '- 2 entries tied to no page: for links and other annotations, for reused graphics, or used by nothing',
        '- 2 entries for the IDs of tags that are no longer there',
    ]
    assert [x.n_entries for x in entries] == [1, 2, 2, 2]  # the section's count of its items
    assert not RAW.search('\n'.join(lines)) and 'No action is required.' in lines[2]


def test_one_entry_and_a_missing_list():
    ids = tagnotes.index_section({'idtree': [{'id': 'x', 'tag': 'P'}]}, 2, pg)
    assert ids[0].endswith('(1)') and '- 1 entry for the ID of a tag that is no longer there' in ids
    tree = tagnotes.index_section({'parenttree': [{'key': 1, 'page': None, 'tag': 'P'}], 'idtree': None}, 2, pg)
    assert any(x.startswith('- 1 entry tied to no page: ') for x in tree) and not any('the ID' in x for x in tree)


@pytest.mark.parametrize(
    'examples, said',
    [
        ([], '0 dangling entries'),
        ([{'index': 'ParentTree', 'key': 5, 'mcid': 1, 'page': 3}], '1 dangling entry (PDF 3)'),
        ([{'index': 'IDTree', 'id': 'x1', 'page': None}], '1 dangling entry (1 is tied to no page)'),
        (
            [
                {'index': 'ParentTree', 'key': 5, 'mcid': 1, 'page': 3},
                {'index': 'ParentTree', 'key': 5, 'mcid': 2, 'page': 3},
                {'index': 'ParentTree', 'key': 6, 'page': None},
                {'index': 'IDTree', 'id': 'x1', 'page': None},
            ],
            '4 dangling entries (PDF 3; 2 are tied to no page)',
        ),
    ],
)
def test_dangling_entries_have_their_pages(examples, said):
    index = {'dangling': len(examples), 'dangling_examples': examples, 'stale_entries': 2}
    assert tagnotes.dangling_words(index, pgs) == f'{said} · 2 stale entries (marked content no longer drawn)'


def test_a_step_has_no_name_of_the_pdf_format():
    for step in STEPS:
        assert not RAW.search(tagnotes.changed_row(step)) and tagnotes.changed_row(step).startswith('tag tree index: ')
    assert tagnotes.changed_row('figure: alt text') == 'figure: alt text' and tagnotes.changed_row(None) == ''


# ------------------------------------------------------------------ empty tags that were kept
@pytest.mark.parametrize(
    'why, said',
    [
        ('carries /ActualText "Copyright Page"', 'it carries the spoken text "Copyright Page"'),
        ('carries /Alt "A \\"map\\" of /ID"', 'it carries the alt text "A \\"map\\" of /ID"'),
        ('carries /E "et cetera"', 'it carries the expansion text "et cetera"'),
        ('carries /ID "x1"', 'it carries the ID "x1"'),
        ('IDTree "x1"', 'the tag-tree index lists it under the ID "x1"'),
        ('TD inside it: carries /ID "x1"', 'the TD tag inside it carries the ID "x1"'),
        (
            'ParentTree key 5 (a Link annotation on PDF 3 (printed 1))',
            'the tag-tree index ties it to a Link annotation on PDF 3 (printed 1)',
        ),
        ('ParentTree key 5, MCID 3 on PDF 4', 'the tag-tree index ties it to marked content on PDF 4'),
        (
            'ParentTree key 5, MCID 3 on PDF 4 (printed ii) (what is drawn there could not be read)',
            'the tag-tree index ties it to marked content on PDF 4 (printed ii)',
        ),
        ('ParentTree key 5, MCID 3', 'the tag-tree index ties it to marked content'),
        ('ParentTree key 5 (an object in the file uses this key)', 'the tag-tree index still names it'),
        ('/Ref of Note tag on PDF 4', 'a Note tag on PDF 4 refers to it'),
        ('/SE of a bookmark', 'a bookmark refers to it'),
        ('an entry of an array', 'an array refers to it'),
        ('Table inside it: /Ref of Note tag', 'a Note tag refers to the Table tag inside it'),
        ('a reason of a later version', 'a reason of a later version'),
    ],
)
def test_a_reason_is_a_sentence(why, said):
    line = tagnotes.kept_line({'tag': 'P', 'page': 7, 'why': [why]}, on_page)
    assert line == f'- **Kept, empty: P on PDF 7**, because {said}.'


def test_a_tag_without_a_page_says_how_to_find_it():
    said = tagnotes.kept_line({'tag': 'P', 'page': None, 'why': ['carries /ActualText "Copyright Page"']}, on_page)
    assert said == (
        '- **Kept, empty: P (page: not on this tag)**, because it carries the spoken text "Copyright Page". '
        'The PDF ties this tag to no page. Find it in the tag tree by the text quoted here.'
    )
    other = tagnotes.kept_line({'tag': 'P', 'page': None, 'why': ['/SE of a bookmark', '/SE of a bookmark']}, on_page)
    assert other.endswith('because a bookmark refers to it. The PDF ties this tag to no page. Find it in the tag tree.')


# ------------------------------------------------------------------ the whole report
def test_the_report_is_plain_and_the_record_keeps_every_identifier(tmp_path):
    kept = [
        {
            'tag': 'P',
            'type': 'P',
            'page': None,
            'why': ['carries /ActualText "Copyright Page"', 'ParentTree key 5, MCID 3'],
        }
    ]
    index = {
        'dangling': 1,
        'dangling_examples': [{'index': 'ParentTree', 'key': 44, 'mcid': 1, 'page': 2}],
        'stale_entries': 0,
    }
    log = {'index_cleanup': CLEANUP, 'empty_tags': {'kept': kept}, 'applied': STEPS}
    md, record = report(tmp_path, [], log, checks={'index': index})
    page = (tmp_path / 'run' / 'review.html').read_text(encoding='utf-8')
    for text in (md, page):
        assert not re.search(r'ParentTree|IDTree|MCID|note-0838|because carries|/ActualText "', text)
        assert '1 dangling entry (PDF 2)' in text and '2 entries' in text
    assert 'because it carries the spoken text "Copyright Page"; the tag-tree index ties it to marked content.' in md
    assert record['apply']['index_cleanup'] == CLEANUP and record['apply']['empty_tags_kept'] == kept
    assert record['apply']['applied'] == STEPS and record['verify']['index'] == index


def test_a_report_with_nothing_cleared_has_no_such_section(tmp_path):
    md, record = report(tmp_path, [], {'index_cleanup': {'parenttree': [], 'idtree': []}, 'empty_tags': {'kept': []}})
    assert 'entries cleared' not in md.lower()
    assert 'index_cleanup' not in record['apply'] and 'empty_tags_kept' not in record['apply']
