"""#176 round 08 item 10 (`grow_romanized`, on by default): title growth in an italic run takes an italic English-list
word of Hepburn or pinyin shape that is no common English word, so a romanized title goes out whole. Synthetic pages
(tests/langpdf.py: F1 roman, F6 italic, F7 italic with macrons); no book content."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import plumb_fix, plpages, langcands  # noqa: F401,E402

ALL = set(langcands.DEFAULT_RULES) | {'grow'}
OFF = ALL - {'grow_romanized'}


def line(tmp_path, name, parts, rules=ALL):
    body = [f'/{f} 11 Tf ' + langpdf.show(f, t) for f, t in parts]
    src = langpdf.build(str(tmp_path / name), [{'body': body}])
    return [p['form'] for p in langcands.book(plpages.Pages(src), doc_lang='en', rules=rules)['places']]


def test_the_rule_is_on_by_default():
    assert 'grow_romanized' in langcands.DEFAULT_RULES and 'grow_romanized' in langcands.RULE_NAMES
    assert (
        'grow_romanized' in langcands.rules_from_env('')[0]
        and 'grow_romanized' not in langcands.rules_from_env('-grow_romanized')[0]
    )


def test_shinko_no_chichi_is_one_form(tmp_path):
    parts = [('F1', 'His essay '), ('F7', 'shinkō no chichi'), ('F1', ' was read.')]
    assert line(tmp_path, 's.pdf', parts) == ['shinkō no chichi']
    assert line(tmp_path, 's0.pdf', parts, OFF) == ['shinkō', 'no chichi']  # round 06: two pieces


def test_a_particle_before_an_edge_word_joins(tmp_path):
    parts = [('F1', 'See '), ('F7', 'Chūgoku igaku koten to Nihon'), ('F1', ' for this.')]
    assert line(tmp_path, 'n.pdf', parts) == ['Chūgoku igaku koten to Nihon']
    assert line(tmp_path, 'n0.pdf', parts, OFF) == ['Chūgoku igaku koten', 'to Nihon']
    parts = [('F1', 'The '), ('F6', 'kuni no kami'), ('F1', ' grew.')]
    assert line(tmp_path, 'k.pdf', parts) == ['kuni no kami']


def test_english_words_still_stop_growth(tmp_path):
    """A short English word is no particle before an edge word ("in Kyushu"), and common words never join (Tale)."""
    assert line(tmp_path, 'e.pdf', [('F1', 'On '), ('F7', 'Shugendō in Kyushu'), ('F1', ' see the notes.')]) == [
        'Shugendō',
        'in Kyushu',
    ]
    assert line(tmp_path, 't.pdf', [('F1', 'In '), ('F7', 'Genji Tale'), ('F1', ' we read.')]) == ['Genji', 'Tale']


def test_roman_text_is_unchanged(tmp_path):
    """Only italic runs grow this way: the same words in roman find what they found before."""
    parts = [('F3', 'His essay shinkō no chichi was read.')]
    assert line(tmp_path, 'r.pdf', parts) == line(tmp_path, 'r0.pdf', parts, OFF)
