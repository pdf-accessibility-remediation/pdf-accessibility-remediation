"""test_langjoin_words.py: lib/langjoin builds a page's word list once when nothing between its two readings changes the
page (#220, part D1): the finder's result is the same as when it builds the list twice. Made-up words on tiny tagged PDFs
(tests/langpdf.py), the pages of test_langjoin.py's cases: an OCR-pattern page, words across runs, a one-letter piece, a
note mark, a drop cap, a sentence end and a page of long runs."""

import json
import pikepdf
import pytest
from lib import plpages, langcands, langjoin
import langpdf

OCR = [{'text': 'The '}, {'text': 'velunka '}, {'text': 'toramio '}, {'text': 'pasquet '}, {'text': 'here.'}]
LONG = [{'text': 'These words are all made up: velunk'}, {'text': 'a'}, {'text': ' and more words come here today.'}]
PAGES = {
    'ocr': [OCR],
    'ocr_comma': [[dict(x, text='velunka, ') if x['text'] == 'velunka ' else x for x in OCR]],
    'one_letter_piece': [[{'text': 'The '}, {'text': 'velunk'}, {'text': 'a '}, {'text': 'here.'}]],
    'pieces_are_words': [[{'text': 'The '}, {'text': 'velun'}, {'text': 'toram '}, {'text': 'here.'}]],
    'note_mark': [
        [
            {'text': 'The '},
            {'text': 'velunka'},
            {'text': '4', 'size': 6, 'rise': 5},
            {'text': ' toramio '},
            {'text': 'here.'},
        ]
    ],
    'raised_note_number': [
        [
            {'text': 'The '},
            {'text': 'velunka'},
            {'text': '43', 'size': 8, 'rise': 3},
            {'text': ' toramio '},
            {'text': 'here.'},
        ]
    ],
    'last_letter_run': [LONG],
    'two_parents': [[dict(x, parent='P1') if x['text'] == 'a' else x for x in LONG]],
    'english_cut': [
        [{'text': 'These words are all made up: problem'}, {'text': 's'}, {'text': ' and more words come here today.'}]
    ],
    'sentence_end': [
        [
            {'text': 'These words are all made up: velunka.'},
            {'text': 'Toramiopa'},
            {'text': ' and more words come here today.'},
        ]
    ],
    'drop_cap': [
        [{'text': 'V', 'size': 30, 'parent': 'P1'}, {'text': 'élunkata is a made up word and there are more of them.'}]
    ],
    'long_runs': [
        [{'text': '', 'body': ['[(These words are all made up: v) -120 (elunkata is one of them here.)] TJ']}]
    ],
    'plain': [[{'text': 'Only plain English words are written on this line.'}], [{'text': 'And on this one too.'}]],
}


def book(src):
    with pikepdf.open(src) as pdf:
        c = langcands.book(plpages.Pages(src), doc_lang='en', pdf=pdf)
    c.pop('seconds', None)
    return json.dumps(c, sort_keys=True, ensure_ascii=False, default=str)


@pytest.mark.parametrize('name', sorted(PAGES))
def test_one_word_list_gives_the_same_result_as_two(tmp_path, monkeypatch, name):
    src = langpdf.build_lines(str(tmp_path / f'{name}.pdf'), PAGES[name])
    calls = []
    real = langjoin._words
    monkeypatch.setattr(langjoin, '_words', lambda cs: (calls.append(1), real(cs))[1])
    once = book(src)
    n_once = len(calls)
    monkeypatch.setattr(langjoin, '_flags', lambda cs: object())  # never equal: the list is always built again
    calls.clear()
    twice = book(src)
    n_twice = len(calls)
    assert once == twice
    assert n_once <= n_twice


def test_a_page_that_changes_nothing_builds_its_words_once(tmp_path, monkeypatch):
    """The OCR-pattern page with nothing to join or break is read with one word list, not two."""
    src = langpdf.build_lines(str(tmp_path / 'p.pdf'), [[{'text': 'The '}, {'text': 'velunka '}, {'text': 'here.'}]])
    calls = []
    real = langjoin._words
    monkeypatch.setattr(langjoin, '_words', lambda cs: (calls.append(1), real(cs))[1])
    book(src)
    n_once = len(calls)
    monkeypatch.setattr(langjoin, '_flags', lambda cs: object())
    calls.clear()
    book(src)
    assert n_once < len(calls)
