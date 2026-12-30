"""#227 (286): after a PDF was edited by hand, the "Figures and Tables Moved" card says which figures a person left in the earlier version
(lib/figuresleft.py). It says "this figure" only when the images, the place and the files prove it. Made-up PDFs, no book content.

    python -m pytest tests/test_figuresleft.py -q
"""

import hashlib
import json

import pikepdf
import pytest

from lib import figuresleft, handedit
from review import core
from test_handedit import figures_pdf
from test_hyphens import run

BLUE, RED, GREEN = b'\x00\x00\xff', b'\xff\x00\x00', b'\x00\xff\x00'
SAME_PAGE = {'before': 1, 'after': 1, 'added': [], 'removed': [], 'place': []}
NOT_SURE = 'is not certain'


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def objects(path):
    """The tag numbers of the page's figures, from the top."""
    return [figure['obj'] for figure in handedit.figures(path)]


class Edited:
    """An earlier run whose reviewer left one figure, and the PDF that was edited after it. Each part can be changed before note()."""

    def __init__(self, tmp_path, before=None, after=None, name='Figure 2', which=1):
        self.earlier = figures_pdf(tmp_path / 'earlier.pdf', **(before or {}))
        self.pdf = figures_pdf(tmp_path / 'edited.pdf', shuffle=True, **(after or {}))
        self.run = tmp_path / 'first'
        (self.run / 'reviews').mkdir(parents=True)
        self.input = {'path': self.earlier, 'sha256': sha(self.earlier)}
        self.record = {
            'document': {'output_sha256': 'result'},
            'workorder': {
                'figures_stay': [{'obj': objects(self.earlier)[which], 'page': 1, 'name': name, 'by': 'Kim'}]
            },
        }
        self.edit = {'parent': {'run': str(self.run), 'output_sha256': 'result'}, 'page_map': dict(SAME_PAGE)}
        self.moves = [
            {'obj': obj, 'page': 1, 'name': f'Figure {number}'} for number, obj in enumerate(objects(self.pdf), 1)
        ]
        self.context = {}

    def save(self):
        (self.run / 'reviews' / 'basis.json').write_text(json.dumps({'input': self.input}))
        (self.run / 'record.json').write_text(json.dumps(self.record))

    def notes(self):
        self.save()
        card = {'id': figuresleft.CARD, 'context': {'moves': self.moves, **self.context}}
        before = json.dumps(self.moves)
        figuresleft.add_note(
            [{'id': 'alt:1 0', 'context': {}}, card], self.edit, {'source': {'sha256': sha(self.pdf)}}, self.pdf
        )
        assert json.dumps(card['context']['moves']) == before
        return card['context'].get('notes')


def test_a_figure_proven_by_its_image_and_place_is_named_as_the_same(tmp_path):
    (note,) = Edited(tmp_path).notes()
    assert note == (
        'In the earlier version of this PDF, a person left this figure where it was read: Figure 2 (PDF 1). '
        'It is selected to move here. Deselect it if it should stay.'
    )


def test_a_page_added_in_front_is_followed_and_nothing_is_approved(tmp_path):
    """The figure is found on its new page. The card keeps its selection, and nobody's name or approval comes with the note."""
    book = Edited(tmp_path)
    with pikepdf.open(book.pdf, allow_overwriting_input=True) as pdf:
        pdf.pages.insert(
            0, pikepdf.Page(pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, 432, 576])))
        )
        pdf.save(book.pdf)
    book.edit['page_map'] = {'before': 1, 'after': 2, 'added': [1], 'removed': [], 'place': []}
    book.moves = [{'obj': o, 'page': 2, 'name': f'Figure {n}'} for n, o in enumerate(objects(book.pdf), 1)]
    (note,) = book.notes()
    assert 'left this figure where it was read: Figure 2 (PDF 2). It is selected to move here.' in note
    assert 'Kim' not in note and not {'approved', 'decision', 'by'} & set(book.context)


def test_a_card_with_nothing_selected_does_not_ask_to_deselect(tmp_path):
    book = Edited(tmp_path)
    book.context = {'ai_off': True}
    (note,) = book.notes()
    assert note.endswith('read: Figure 2 (PDF 1).')


def test_a_figure_without_a_name_is_the_same_only_by_its_own_image(tmp_path):
    book = Edited(tmp_path, name=None)
    book.moves[1]['name'] = None
    (note,) = book.notes()
    assert 'left this figure where it was read: a figure without a name (PDF 1)' in note


def two_alike(tmp_path):
    same = {'colors': (RED, RED)}
    return Edited(tmp_path, before=same, after=same)


def two_alike_without_names(tmp_path):
    book = two_alike(tmp_path)
    book.record['workorder']['figures_stay'][0]['name'] = None
    for move in book.moves:
        move['name'] = None
    return book


def second_copy_in_the_edited_file(tmp_path):
    return Edited(tmp_path, after={'colors': (RED, RED)})


def another_image(tmp_path):
    return Edited(tmp_path, after={'colors': (BLUE, GREEN)})


def images_changed_places(tmp_path):
    book = Edited(tmp_path, after={'colors': (RED, BLUE)})
    for move in book.moves:
        move['name'] = 'Figure 2'
    return book


def another_caption(tmp_path):
    book = Edited(tmp_path)
    book.moves[1]['name'] = 'Figure 3'
    return book


def not_on_the_card(tmp_path):
    book = Edited(tmp_path)
    book.moves = [{**book.moves[0], 'name': 'Figure 2'}]
    return book


def a_later_review_of_the_earlier_run(tmp_path):
    book = Edited(tmp_path)
    book.record['document']['output_sha256'] = 'another result'
    return book


def no_sha_in_the_record(tmp_path):
    book = Edited(tmp_path)
    book.record['document'] = {}
    book.edit['parent'].pop('output_sha256')
    return book


def another_book_confirmed(tmp_path):
    book = Edited(tmp_path)
    book.edit['confirmed_different'] = True
    return book


def the_earlier_file_changed(tmp_path):
    book = Edited(tmp_path)
    book.input['sha256'] = '0' * 64
    return book


def the_page_changed(tmp_path):
    book = Edited(tmp_path)
    book.edit['page_map']['place'] = [1]
    return book


def the_page_was_removed(tmp_path):
    book = Edited(tmp_path)
    book.edit['page_map'].update(removed=[1], added=[1])
    return book


def no_page_map(tmp_path):
    book = Edited(tmp_path)
    book.edit['page_map'] = None
    return book


def a_tag_that_is_no_figure(tmp_path):
    book = Edited(tmp_path)
    book.record['workorder']['figures_stay'][0]['obj'] = '999 0'
    return book


@pytest.mark.parametrize(
    'case',
    [
        two_alike,
        two_alike_without_names,
        second_copy_in_the_edited_file,
        another_image,
        images_changed_places,
        another_caption,
        not_on_the_card,
        a_later_review_of_the_earlier_run,
        no_sha_in_the_record,
        another_book_confirmed,
        the_earlier_file_changed,
        the_page_changed,
        the_page_was_removed,
        no_page_map,
        a_tag_that_is_no_figure,
    ],
)
def test_without_the_proof_only_the_earlier_page_is_named(tmp_path, case):
    (note,) = case(tmp_path).notes()
    assert '(PDF 1 of the earlier version)' in note
    assert NOT_SURE in note and 'this figure' not in note and 'selected' not in note and 'Kim' not in note


def test_nothing_is_said_without_a_choice_a_card_or_an_earlier_run(tmp_path):
    book = Edited(tmp_path)
    book.record['workorder']['figures_stay'] = [{'obj': '6 0', 'page': 4}, 'x']
    assert book.notes() is None
    figuresleft.add_note([], book.edit, {}, book.pdf)
    card = {'id': figuresleft.CARD, 'context': {}}
    figuresleft.add_note([card], None, {}, book.pdf)
    figuresleft.add_note([card], {'parent': {'run': str(tmp_path / 'gone')}}, {}, book.pdf)
    assert card['context'] == {}


def test_a_page_is_followed_only_when_the_edit_left_it_as_it_was():
    page_map = {'before': 7, 'after': 8, 'added': [1, 5], 'removed': [2], 'place': [7]}
    assert [figuresleft.page_now(page, page_map) for page in range(1, 9)] == [2, None, 3, 4, 6, None, 8, None]
    assert figuresleft.page_now(1, None) is None


def test_a_long_list_is_counted_after_twenty():
    rows = [{'page': page, 'name': f'Figure {page}'} for page in range(1, 26)]
    (note,) = figuresleft.words(rows, {}, True)
    assert note.count('Figure ') == 20 and ', and 5 more.' in note
    same, others = figuresleft.words(rows[:3], {0: 4, 2: 6}, True)
    assert 'left these 2 figures where they were read: Figure 1 (PDF 4), Figure 3 (PDF 6). They are selected' in same
    assert 'Figure 2 (PDF 2 of the earlier version)' in others


@pytest.mark.parametrize('base', ['output', 'original'])
def test_the_note_stands_on_the_card_when_the_review_is_prepared(tmp_path, monkeypatch, base):
    monkeypatch.setenv('VERAPDF', 'off')
    book = Edited(tmp_path)
    book.save()
    moves = [{**move, 'was_after_page': 9, 'now_after_page': 1} for move in book.moves]
    monkeypatch.setattr(core, 'dry_run', lambda _run, _pdf: {'figure_moves': moves})
    child = tmp_path / 'run'
    (child / '_handedit').mkdir(parents=True)
    (child / '_handedit' / 'hand_edit.json').write_text(json.dumps({'base': base, 'pages': [1, 1], **book.edit}))
    run('audit.py', book.pdf, child / '_audit')
    (child / 'workorder.ai.json').write_text(json.dumps({'schema': 'workorder/0.1'}))
    data = core.prepare(str(child), book.pdf)
    (card,) = [item for item in data['items'] if item['id'] == figuresleft.CARD]
    (note,) = card['context']['notes']
    assert 'left this figure where it was read: Figure 2 (PDF 1).' in note and 'Kim' not in json.dumps(data)
    assert card['context']['moves'] == moves
