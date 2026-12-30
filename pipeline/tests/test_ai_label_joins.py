"""A chapter's label that the AI joins to its title (the work order's `join`) counts for the later steps like one that the pipeline joins by itself
(run.LABEL_OF): the bibliography, the index, a chapter's notes and the bookmarks still know the title. A subtitle is no label. Made-up books only.

    python -m pytest tests/test_ai_label_joins.py -q
"""

import json

import pikepdf
import pytest
from test_backmatter import BODY, CITES, IDX, book, go
from test_chapter_notes import A4, G4, ONE, P, WO, body, h, sections, then
from test_label_join_pdf import HEAD, LABEL, TITLE, chapter, result, tag_names, titles

from lib import apply_headings


def opening(pdf, page):
    """The tags of a page's lines, as a work order names them, in the order they are read. A list's tag names no page."""
    own = pdf.pages[page - 1].obj.objgen
    tags = [k for k in pdf.Root.StructTreeRoot.K[0].K if '/Pg' in k and k.Pg.objgen == own]
    return [f'{k.objgen[0]} {k.objgen[1]}' for k in tags]


def notes_of(tmp_path, blocks, pairs=(), page=3):
    """(the sections of notes that were read in a book, the lines that were joined). pairs: the lines that the AI joins, (line, into), by their places
    on the page."""
    order = dict(WO)

    def name_them(pdf):
        names = opening(pdf, page)
        order['join'] = [{'obj': names[line], 'into': names[into]} for line, into in pairs]

    got = sections(tmp_path, blocks, G4, wo=order, mod=name_them)[0]
    log = json.loads((tmp_path / 'out.pdf.log.json').read_text())
    return got, [(row['text'], row['into'], bool(row.get('auto'))) for row in log.get('joined') or []]


# ------------------------------------------------------------------ titles that a later step knows by their words
@pytest.mark.parametrize(
    'title, texts, found', [('Bibliography', CITES, (6, 0)), ('Index', IDX, (0, 1))], ids=['bibliography', 'index']
)
def test_a_label_joined_by_the_ai_does_not_hide_the_section(tmp_path, title, texts, found):
    blocks = [{'S': 'P', 'text': 'APPENDIX B', 'page': 5}, {'S': 'H1', 'text': title, 'page': 5}]
    path = book(str(tmp_path / 'a.pdf'), 5, [*BODY, *blocks, *({'S': 'P', 'text': t, 'page': 5} for t in texts)])
    with pikepdf.open(path) as pdf:
        label, heading = opening(pdf, 5)[:2]
    _out, log, ver = go(tmp_path, path, {'join': [{'obj': label, 'into': heading}]})
    assert [(row['text'], row['into'], row.get('auto')) for row in log['joined']] == [('APPENDIX B', title, None)]
    assert (log['backmatter']['bib_entries'], log['backmatter']['index_sections']) == found
    assert ver['backmatter']['problems'] == 0


def test_a_label_joined_to_the_notes_heading_does_not_hide_the_notes(tmp_path):
    chapter_one = [h('Chapter One', 2, 'H1'), body(2), P('APPENDIX A', 2), h('Notes', 2, 'H2')]
    got, joined = notes_of(tmp_path, chapter_one + A4 + then(3), [(2, 3)], page=2)
    assert got == [([2, 2], 4, None)] and joined == [('APPENDIX A', 'Notes', False)]


@pytest.mark.parametrize('label', ['PART II', 'Part Two', 'Chapter 2', 'Appendix B'])
def test_a_label_joined_by_the_ai_ends_the_notes_like_one_joined_by_rule(tmp_path, label):
    after = [P(label, 3), h('The Garden', 3, 'H3'), body(3), *then(4)]
    got = []
    for name, pairs in (('rule', []), ('ai', [(0, 1)])):
        (tmp_path / name).mkdir()
        got.append(notes_of(tmp_path / name, ONE + A4 + after, pairs))
    assert got[0] == ([([2, 2], 4, None)], [(label, 'The Garden', True)])
    assert got[1] == ([([2, 2], 4, None)], [(label, 'The Garden', False)])


def test_a_subtitle_joined_by_the_ai_does_not_end_the_notes(tmp_path):
    after = [h('The Garden', 3, 'H3'), P('A Short History', 3), body(3), *then(4)]
    got, joined = notes_of(tmp_path, ONE + A4 + after, [(1, 0)])
    assert got == [([2, 2], 0, 'not_chapter_end')] and joined == [('A Short History', 'The Garden', False)]


# ------------------------------------------------------------------ what is recorded
@pytest.fixture
def recorded(monkeypatch):
    """Every run.LABEL_OF that op_join leaves, as {the heading: its label}."""
    seen = []
    true = apply_headings.join_labels

    def noted(run):
        true(run)
        seen.append({f'{tag[0]} {tag[1]}': text for tag, text in run.LABEL_OF.items()})

    monkeypatch.setattr(apply_headings, 'join_labels', noted)
    return seen


LINES = [*HEAD, (2, 'A Short History', 72, 645, None)]
TAGS = [('P', 2, [0]), ('H2', 2, [1]), ('P', 2, [2])]


@pytest.mark.parametrize(
    'joined, label',
    [((0,), LABEL), ((2,), None), ((0, 2), LABEL)],
    ids=['the label', 'the subtitle', 'both'],
)
def test_only_a_label_is_recorded(tmp_path, monkeypatch, recorded, joined, label):
    path = chapter(tmp_path, lines=LINES, tags=TAGS)
    names = tag_names(path, 4, 5, 6)
    log, _out = result(tmp_path, monkeypatch, path, join=[{'obj': names[i], 'into': names[1]} for i in joined])
    assert len(log['joined']) == len(joined) and not any(row.get('auto') for row in log['joined'])
    assert recorded == [{names[1]: label} if label else {}]


def test_a_heading_above_the_title_that_is_no_label_is_not_recorded(tmp_path, monkeypatch, recorded):
    lines = [(0, 'Boats of the North', 72, 700, {'_size': 20}), (1, TITLE, 72, 670, {'_size': 20})]
    path = chapter(tmp_path, lines=lines, tags=[('H2', 2, [0]), ('H2', 2, [1])])
    above, title = tag_names(path, 4, 5)
    log, _out = result(tmp_path, monkeypatch, path, join=[{'obj': above, 'into': title}])
    assert len(log['joined']) == 1 and recorded == [{}]


def test_a_refused_join_records_nothing(tmp_path, monkeypatch, recorded):
    path = chapter(tmp_path)
    label, title = tag_names(path, 4, 5)
    log, _out = result(tmp_path, monkeypatch, path, join=[{'obj': title, 'into': label}])
    assert len(log['rejected']) == 1 and recorded == [{}]


# ------------------------------------------------------------------ the bookmarks
def test_the_bookmark_has_the_label_as_it_is_printed(tmp_path, monkeypatch):
    """A label on two lines has no space between them in the text: the bookmark gets it, whoever joined the two."""
    lines = [(0, 'CHAPTER', 72, 715, None), (2, '3', 72, 700, None), (1, TITLE, 72, 670, {'_size': 20})]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0, 2]), ('H2', 2, [1])])
    label, title = tag_names(path, 4, 5)
    _log, by_rule = result(tmp_path, monkeypatch, path, name='rule')
    log, by_ai = result(tmp_path, monkeypatch, path, name='ai', join=[{'obj': label, 'into': title}])
    assert [row.get('auto') for row in log['joined']] == [None]
    assert titles(by_ai) == titles(by_rule) and titles(by_ai)[1][0] == f'{LABEL} {TITLE}'


def test_a_spoken_text_given_to_the_joined_heading_stays_its_bookmark(tmp_path, monkeypatch, recorded):
    lines = [(0, LABEL, 72, 700, None), (1, 'TheOldHarbor', 72, 670, {'_size': 20})]
    path = chapter(tmp_path, lines=lines)
    label, title = tag_names(path, 4, 5)
    spoken = {'obj': title, 'text': 'CHAPTER 3 The Old Harbor'}
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}], actual_text=[spoken])
    assert recorded == [{}] and not log['rejected']
    assert titles(out)[1][0] == 'CHAPTER 3 The Old Harbor'
