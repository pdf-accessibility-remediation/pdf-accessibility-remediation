"""#227: a new OCR reading that turns superscript note numbers into punctuation says so. Made-up sentences."""
import pytest
from lib import reread as R


@pytest.mark.parametrize('old, new, kept, lost', [
    ('the old control.1 was', 'the old control.! was', 0, ['control.1']), ('said “leadership.”20 The', 'said “leadership.”” The', 0, ['leadership.”20']),
    ('near Tianjin.32 Soon', 'near Tianjin.32 Soon', 1, []), ('near Tianjin.32 Soon', 'near Tianjin. 32 Soon', 1, []), ('near Tianjin.32 Soon', 'near Tianjin.82 Soon', 0, ['Tianjin.32']),
    ('see Chapter 12 and page 3', 'see Chapter and page', 0, []),                       # a plain number is no note
    ('near Tianjin.32 Soon', 'near something else', 0, []), ('Tianjin.32 so', 'Tianjin.? and Tianjin.* so', 0, [])])   # word gone, or there twice
def test_note_numbers_are_compared_after_the_same_word(old, new, kept, lost): assert R.note_numbers(old, new) == (kept, lost)


def test_only_a_real_loss_is_reported():
    words = ['temple', 'village', 'harvest', 'teacher', 'mountain', 'festival', 'province', 'household']
    old = {p: f'{words[p]}.{p + 1} end' for p in range(8)}; new = lambda bad: {p: f'{words[p]}.{"?" if p < bad else p + 1} end' for p in range(8)}
    assert R.notes_lost(old, new(8)) == {'pages': {str(p): 1 for p in range(8)}, 'lost': 8, 'compared': 8}
    assert R.notes_lost(old, new(4)) is None and R.notes_lost(old, old) is None and R.notes_lost({}, {}) is None and R.notes_lost({1: None}, {}) is None
    assert R.notes_lost({**old, **{p: ' '.join(f'{a}{b}.7' for a in words for b in words) for p in range(20, 22)}}, {**new(5), **{p: ' '.join(f'{a}{b}.7' for a in words for b in words) for p in range(20, 22)}}) is None
