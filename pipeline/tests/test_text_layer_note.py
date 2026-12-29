"""intake.text_scope and text_layer_note (#227, checklist 1.2): what is said when the digital-text test has too little to score.
Over a scanned book that test only sees an added cover; the scanned pages' own test speaks for the book, and only for what it
compared. Synthetic values: no PDF, no Tesseract."""

import pytest
import intake
from lib import glance

SHORT = {'verdict': 'not enough pages scored', 'scored': 0}


def said(text_pages, ocrl, ol, tt=SHORT):
    t = dict(tt, scope=intake.text_scope(text_pages, ocrl, ol))
    return intake.text_layer_note(t, ol), t


def test_a_scanned_book_whose_text_agrees_gets_a_note_that_says_what_it_is():
    (words, check), t = said(range(1, 301), range(2, 301), {'verdict': 'usable', 'scored': 9})
    assert (
        not check
        and 'closely matches a second machine reading on 9 sample pages' in words
        and 'no person has read it' in words
    )
    assert words.endswith('The digital page in front (PDF 1) was not tested')
    assert t['scope'] == {'digital_pages': 1, 'scanned_pages': 299, 'front': [1], 'body': 'scanned', 'body_scored': 9}
    assert not any(w in words.lower() for w in ('correct', 'accurate', 'usable'))  # agreement is not proof


def test_no_digital_page_is_mentioned_when_there_is_none():
    (words, check), t = said(range(1, 301), range(1, 301), {'verdict': 'usable', 'scored': 10})
    assert not check and 'digital' not in words and 'cover' not in words and t['scope']['front'] == []


def test_two_digital_pages_in_front():
    (words, _), _ = said(range(1, 11), range(3, 11), {'verdict': 'usable', 'scored': 8}, dict(SHORT, scored=1))
    assert 'digital' not in words  # one was scored
    (words, _), _ = said(range(1, 11), range(3, 11), {'verdict': 'usable', 'scored': 8})
    assert 'digital pages in front (PDF 1, 2) were not tested' in words


@pytest.mark.parametrize('n', [0, 1, 4])
def test_agreement_on_too_few_scanned_pages_is_still_a_warning(n):
    (words, check), _ = said(range(1, 50), range(2, 50), {'verdict': 'usable', 'scored': n})
    assert check and f'only {n} sample page' in words and 'scanned pages' in words


@pytest.mark.parametrize('v', ['doubtful', 'unusable', 'not enough pages scored', 'not tested'])
def test_a_bad_or_unscored_layer_has_its_own_warning_so_nothing_is_said_twice(v):
    assert said(range(1, 50), range(2, 50), {'verdict': v, 'scored': 8})[0] is None


def test_a_digital_body_with_too_little_text_keeps_its_warning():
    (words, check), t = said(range(1, 5), [], None)
    assert check and 'text layer was not tested enough' in words and t['scope']['body'] == 'digital'


@pytest.mark.parametrize('digital', [range(1, 4), [1, 200], range(150, 190)])
def test_a_mixed_book_is_never_answered_by_its_scanned_pages(digital):
    """A digital chapter in a scanned book: the scanned pages agree, the digital text was still not tested."""
    (words, check), t = said(
        range(1, 301), [p for p in range(1, 301) if p not in digital], {'verdict': 'usable', 'scored': 10}
    )
    assert (
        check
        and 'digital text was not tested enough' in words
        and t['scope']['body'] == 'digital'
        and 'body_scored' not in t['scope']
    )


def test_a_scored_text_layer_says_nothing_here():
    assert said(range(1, 50), [], None, {'verdict': 'usable', 'scored': 10})[0] is None
    assert said(range(1, 50), [], None, {'verdict': 'doubtful', 'scored': 10})[0] is None


def test_the_one_line_summary_drops_the_empty_warning_only_when_the_scanned_pages_answer():
    def line(ol, text=range(1, 50), ocr=range(2, 50)):
        return intake.describe(
            {'status': 'done', 'text_test': dict(SHORT, scope=intake.text_scope(text, ocr, ol)), 'ocr_layer_test': ol}
        )

    assert 'not enough' not in line({'verdict': 'usable', 'scored': 9})
    assert 'not enough' in line({'verdict': 'usable', 'scored': 4}) and 'OCR layer unusable' in line(
        {'verdict': 'unusable', 'scored': 9}
    )
    assert 'not enough' in line({'verdict': 'usable', 'scored': 9}, ocr=range(20, 50))
    assert 'not enough' in intake.describe({'status': 'done', 'text_test': SHORT})  # an older record, without scope


def test_ready_reads_the_scanned_pages_test_only():
    """The scope and the note never reach "Ready to Ship?": the same answer with and without them."""
    for v in ('usable', 'doubtful', 'unusable', 'not enough pages scored'):
        ol = {'verdict': v, 'scored': 9}
        a = {'ocr_layer_test': ol, 'text_test': SHORT}
        b = {'ocr_layer_test': ol, 'text_test': dict(SHORT, scope=intake.text_scope(range(1, 9), range(2, 9), ol))}
        assert glance.ocr_layer_flagged(a) == glance.ocr_layer_flagged(b) == (v != 'usable')
