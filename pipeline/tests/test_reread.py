"""#227: a new OCR reading that turns superscript note numbers into punctuation says so. Made-up sentences."""
import pytest
from lib import reread as R


@pytest.mark.parametrize('old, new, kept, lost', [
    ('a torn sail.4 Nobody', 'a torn sail.! Nobody', 0, ['sail.4']), ('called it “seaworthy.”47 Two', 'called it “seaworthy.”” Two', 0, ['seaworthy.”47']),
    ('past Osterwick.63 Gulls', 'past Osterwick.63 Gulls', 1, []), ('past Osterwick.63 Gulls', 'past Osterwick. 63 Gulls', 1, []), ('past Osterwick.63 Gulls', 'past Osterwick.68 Gulls', 0, ['Osterwick.63']),
    ('open Drawer 15 and shelf 6', 'open Drawer and shelf', 0, []),                     # a plain number is no note
    ('past Osterwick.63 Gulls', 'past another buoy', 0, []), ('Osterwick.63 Gulls', 'Osterwick.? and Osterwick.* Gulls', 0, [])])   # word gone, or there twice
def test_note_numbers_are_compared_after_the_same_word(old, new, kept, lost): assert R.note_numbers(old, new) == (kept, lost)


def test_only_a_real_loss_is_reported():
    words = ['temple', 'village', 'harvest', 'teacher', 'mountain', 'festival', 'province', 'household']
    old = {p: f'{words[p]}.{p + 1} end' for p in range(8)}; new = lambda bad: {p: f'{words[p]}.{"?" if p < bad else p + 1} end' for p in range(8)}
    assert R.notes_lost(old, new(8)) == {'pages': {str(p): 1 for p in range(8)}, 'lost': 8, 'compared': 8}
    assert R.notes_lost(old, new(4)) is None and R.notes_lost(old, old) is None and R.notes_lost({}, {}) is None and R.notes_lost({1: None}, {}) is None
    assert R.notes_lost({**old, **{p: ' '.join(f'{a}{b}.7' for a in words for b in words) for p in range(20, 22)}}, {**new(5), **{p: ' '.join(f'{a}{b}.7' for a in words for b in words) for p in range(20, 22)}}) is None
