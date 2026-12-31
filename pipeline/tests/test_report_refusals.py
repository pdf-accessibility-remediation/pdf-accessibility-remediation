"""208r (#227): review.md tells what was done from what was refused: spoken texts set or not applied, the AI's contents entry
that was refused while its pages have contents tags, and a line a rule matched but left visible. Made-up text, no PDF content.

    python -m pytest tests/test_report_refusals.py -q
"""

import os, re, sys

import report_html
from lib.sections import cells

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_rules import HEAD  # noqa: E402
from test_band_whole_lines import report  # noqa: E402

ATS = {'actual_text': [{'obj': '5 0', 'text': 'Chapter 1 Boats'}, {'obj': '6 0', 'text': 'Chapter 2 Nets'}]}
ELEMS = {'elements': [{'obj': '5 0', 'page': 1, 'type': 'H2'}, {'obj': '6 0', 'page': 2, 'type': 'H2'}]}
SET, NOT = (
    'Spoken text set by the AI (should match what is printed):',
    'Spoken text not applied (see "Decisions Not Applied"): ',
)


def spoken(tmp_path, **log):
    tmp_path.mkdir(exist_ok=True)
    md, _ = report(tmp_path, [], log, order=ATS, digest=ELEMS)
    return md


def refused(o):
    return {'op': f'actual_text {o}', 'why': 'the spoken text adds or changes words or punctuation (sponsor rule 1)'}


def test_a_vertical_bar_in_a_link_or_a_book_takes_no_cell_of_its_own(tmp_path):
    """The same number of cells as the table's head in both reports, and the text as the book has it on the page."""
    uri, said, spoken_ = 'https://one.org/a|b', 'Harbor | Tides, 2020.', 'Boats | Nets'
    rows = [
        {'page': 1, 'url': uri, 'description': said, 'how': 'entry'},
        {'page': 2, 'url': uri, 'description': None, 'why': 'the sentence around the URL only points to it'},
    ]
    order = {'actual_text': [{'obj': '5 0', 'text': spoken_}]}
    md, _ = report(tmp_path, [], {'link_descriptions': rows}, order=order, digest=ELEMS)
    lines = md.splitlines()
    tables = [ln for ln in lines if ln.startswith('| PDF ') and ('Boats' in ln or cells(ln)[1] == uri)]
    links = [ln for ln in tables if cells(ln)[1] == uri]
    assert len(tables) == 3 and all('one.org/a\\|b' in ln for ln in links)
    assert [cells(ln)[1:] for ln in links] == [
        [uri, said],
        [uri, '**still the URL: the sentence around the URL only points to it**'],
    ]
    page, _listed = report_html.md_html(lines)
    drawn = [re.findall(r'<td[^>]*>(.*?)</td>', row) for row in re.findall(r'<tr[^>]*>(.*?)</tr>', page)]
    for text, cells_ in ((said, 3), (spoken_, 2)):
        assert [len(row) for row in drawn if text in row] == [cells_], text
    assert 'the description is the rest of the same entry in the list or note.' in md


def test_a_refused_spoken_text_is_not_listed_as_set(tmp_path):
    md = spoken(tmp_path, rejected=[refused('6 0')])
    assert SET in md and '| PDF 1 | Chapter 1 Boats |' in md and '| PDF 2 | Chapter 2 Nets |' not in md
    assert NOT + 'PDF 2, "Chapter 2 Nets"' in md


def test_all_refused_still_shows_the_line(tmp_path):
    md = spoken(tmp_path, rejected=[refused('5 0'), refused('6 0')])
    assert SET not in md and NOT + 'PDF 1, "Chapter 1 Boats"; PDF 2, "Chapter 2 Nets"' in md


def test_a_step_stopped_by_an_error_sets_only_what_it_recorded(tmp_path):
    err = {'op': 'actual_text', 'error': 'KeyError: x'}
    md = spoken(tmp_path / 'a', failed=[err])
    assert SET not in md and NOT + 'PDF 1, "Chapter 1 Boats"; PDF 2' in md
    md = spoken(tmp_path / 'b', failed=[err], spoken_text={'items': [{'obj': '5 0', 'page': 1, 'outcome': 'whole'}]})
    assert '| PDF 1 | Chapter 1 Boats |' in md and NOT + 'PDF 2, "Chapter 2 Nets"' in md
    md = spoken(tmp_path / 'c', failed=[{'op': 'actual_text 5 0', 'error': 'KeyError: x'}])
    assert '| PDF 2 | Chapter 2 Nets |' in md and NOT + 'PDF 1, "Chapter 1 Boats"' in md


def test_a_spoken_text_left_out_for_a_corrected_word_is_not_listed_as_set(tmp_path):
    """210r F2: it isn't a refusal either, so "Decisions Not Applied" does not hold it."""
    out = {
        'items': [
            {'obj': '5 0', 'page': 1, 'outcome': 'whole'},
            {'obj': '6 0', 'page': 2, 'outcome': 'removed', 'why': 'a person corrected its words'},
        ]
    }
    said = 'Spoken text left out because a person corrected its words: PDF 2, "Chapter 2 Nets"'
    for name, log in (('a', {}), ('b', {'failed': [{'op': 'actual_text', 'error': 'KeyError: x'}]})):
        md = spoken(tmp_path / name, spoken_text=out, **log)
        assert SET in md and '| PDF 1 | Chapter 1 Boats |' in md and '| PDF 2 | Chapter 2 Nets |' not in md
        assert said in md and NOT not in md


def test_all_set_reads_as_before(tmp_path):
    md = spoken(tmp_path)
    assert '| PDF 1 | Chapter 1 Boats |\n| PDF 2 | Chapter 2 Nets |' in md and 'Spoken text not applied' not in md


def test_a_checked_spoken_text_names_the_text_in_the_pdf(tmp_path):
    """The PDF's own text can hold OCR errors the page does not print, so it isn't called "printed"."""
    row = {'obj': '5 0', 'page': 1, 'printed': 'ChaPter 1 Boats', 'spoken': 'Chapter 1 Boats'}
    md, _ = report(
        tmp_path,
        [],
        {
            'actual_text_checked': {
                'accepted_different': [row],
                'rejected': [dict(row, page=2, spoken='Chapter 1 Ships')],
            }
        },
    )
    assert '- Accepted, PDF 1: the text in the PDF reads "ChaPter 1 Boats" → spoken "Chapter 1 Boats". ' in md
    assert '- **Rejected**, PDF 2: the text in the PDF reads "ChaPter 1 Boats" → spoken "Chapter 1 Ships"' in md


def contents(tmp_path, pages, built, name):
    d = tmp_path / name
    d.mkdir()
    drop = [{'where': 'toc', 'item': {'pages': pages, 'entry_styles': ['P']}, 'why': 'these styles are not in the PDF'}]
    rows = [{'page': p, 'entries': 8, 'no_number': [], 'unread': [], 'layout': 'number_last'} for p in built]
    md, _ = report(d, [], {'contents': {'built': rows, 'refused': []}} if built else {}, dropped=drop)
    return next(x for x in md.splitlines() if x.startswith('- **Contents page'))


def test_a_refused_contents_entry_says_when_the_pages_were_built(tmp_path):
    said = '. The contents on PDF {} were built from their printed lines.'
    assert contents(tmp_path, [1, 2], [1, 2], 'a').endswith('these styles are not in the PDF' + said.format('1–2'))
    assert contents(tmp_path, [1, 1], [1, 2], 'b').endswith(said.format('1'))
    for name, pages, built in (('one page not built', [1, 2], [1]), ('none', [1, 2], []), ('no pages', None, [1])):
        assert 'were built' not in contents(tmp_path, pages, built, name), name


def test_a_line_left_visible_may_be_a_running_head(tmp_path):
    row = {'page': 1, 'rule': 'page number', 'index': 1, 'text': '12', 'line': '12 Boats and Nets'}
    md, _ = report(tmp_path, [dict(HEAD, pages=[1, 2])], {'text_rule_guard': [row]})
    assert (
        'Such a line is usually part of the text, but it can be a running head that shares its line with a page number.'
        in md
    )
    assert 'They are body lines' not in md
