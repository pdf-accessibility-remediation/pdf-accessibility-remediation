"""test_langcands_round06.py: the finder's four rules from #176's item 7 (lib/langcands.py; Patrick, 2026-11-26): a bracket
ends a phrase (a), a marked word whose plain letters are English is a candidate (b), italic words on the English list are
candidates (c, the wide version) and never join a real candidate, and title growth crosses an English word between two
candidates in one italic run (d). Synthetic pages (tests/langpdf.py: F3 roman with macrons, F6 italic, F7 italic with
macrons); no book content.

    python -m pytest tests/test_langcands_round06.py -q
"""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import plumb_fix, plpages, langcands  # noqa: F401,E402

ALL = set(langcands.DEFAULT_RULES) | {'grow'}


def forms(tmp_path, name, runs, rules=None):
    src = langpdf.build(str(tmp_path / name), runs)
    return [
        p['form']
        for p in langcands.book(plpages.Pages(src), doc_lang='en', rules=ALL if rules is None else rules)['places']
    ]


def line(tmp_path, name, parts, rules=None):
    """One run (one MCID) drawn in several fonts: parts = [(font, text), …]."""
    body = [f'/{f} 11 Tf ' + langpdf.show(f, t) for f, t in parts]
    return forms(tmp_path, name, [{'body': body}], rules)


def test_rules_are_on_by_default():
    assert {'brackets', 'marked', 'italic_english', 'grow_english'} <= set(langcands.DEFAULT_RULES)
    assert langcands.rules_from_env('')[0] == set(langcands.DEFAULT_RULES)


def test_a_bracket_ends_a_phrase(tmp_path):
    """ "moxibustion (kyū)": two forms, "kyū" alone; without the rule one ("moxibustion kyū", the miss on cadaverous)."""
    runs = [{'font': 'F3', 'text': 'Treated by moxibustion (kyū) twice.'}]
    assert sorted(forms(tmp_path, 'a.pdf', runs)) == ['kyū', 'moxibustion']
    assert forms(tmp_path, 'a0.pdf', runs, ALL - {'brackets'}) == ['moxibustion kyū']
    runs = [{'font': 'F3', 'text': 'The mappōji] onryō here.'}]  # a closing bracket after the word ends it too
    assert sorted(forms(tmp_path, 'a2.pdf', runs)) == ['mappōji', 'onryō']


def test_b_a_marked_word_colliding_with_english_is_a_candidate(tmp_path):
    """hōe (法会) is "hoe" without its mark: a candidate now; plain "hoe" and words without marks are unchanged; a word
    the list holds with its accent (café) stays English. naïve, listed only as "naive", is a candidate for the AI to call
    English, as sūtra is."""
    assert langcands.classify('hōe', extra={'marked'}) and langcands.classify('hōe') == []
    assert langcands.classify('sūtra', extra={'marked'}) == ['marks']
    assert langcands.classify('naïve', extra={'marked'}) == ['accented']
    for w in ('hoe', 'house', 'café', 'aloha'):
        assert langcands.classify(w, extra={'marked'}) == [], w
    runs = [{'font': 'F3', 'text': 'They held a hōe for the dead, with a hoe.'}]
    assert forms(tmp_path, 'b.pdf', runs) == ['hōe']
    assert forms(tmp_path, 'b0.pdf', runs, ALL - {'marked'}) == []


def test_c_italic_english_list_words_are_candidates(tmp_path):
    """mono, kami, qi in italics are candidates (class `italic`); the same words in roman are not."""
    got = line(
        tmp_path,
        'c.pdf',
        [('F1', 'The '), ('F6', 'mono'), ('F1', ' and the '), ('F6', 'kami'), ('F1', ' and mono and kami.')],
    )
    assert got == ['mono', 'kami']
    src = langpdf.build(
        str(tmp_path / 'c1.pdf'),
        [
            {
                'body': [
                    '/F1 11 Tf ' + langpdf.show('F1', 'The '),
                    '/F6 11 Tf ' + langpdf.show('F6', 'qi'),
                    '/F1 11 Tf ' + langpdf.show('F1', ' flows.'),
                ]
            }
        ],
    )
    p = langcands.book(plpages.Pages(src), doc_lang='en', rules=ALL)['places']
    assert [(x['form'], x['class'], x['source']) for x in p] == [('qi', ['italic_english'], ['italic_english'])]
    assert line(tmp_path, 'c0.pdf', [('F1', 'The '), ('F6', 'mono'), ('F1', ' here.')], ALL - {'italic_english'}) == []


def test_c_an_italic_english_title_never_swallows_a_foreign_word(tmp_path):
    """The miss the measurement found (clans): "Studies of mappoji temples" in italics stays three places, the foreign
    word alone, as before the rule; italic English words join only each other ("mono no aware" is one)."""
    got = line(tmp_path, 'c2.pdf', [('F1', 'See '), ('F6', 'Studies of mappoji temples'), ('F1', ' for more.')])
    assert got == ['Studies of', 'mappoji', 'temples']
    assert line(tmp_path, 'c3.pdf', [('F1', 'The idea of '), ('F6', 'mono no aware'), ('F1', ' here.')]) == [
        'mono no aware'
    ]


def test_c_italic_english_words_make_no_passage(tmp_path):
    """An italic English run counts no candidates toward a passage: its words stay apart from a foreign word in it."""
    got = forms(tmp_path, 'c4.pdf', [{'font': 'F6', 'text': 'A note on the great mappoji of the old capital city'}])
    assert 'mappoji' in got and not any('mappoji' in f and f != 'mappoji' for f in got)


def test_d_growth_crosses_an_english_word_between_two_candidates(tmp_path):
    """ "yoi no sō" in one italic run is one form ("no" and, without its mark, "so" are on the English list); without d,
    two ("yoi", "sō"). An English word at the run's edge still stops it: "sō no" before roman text is "sō"."""
    parts = [('F1', 'The practice of '), ('F7', 'yoi no sō'), ('F1', ' was kept.')]
    assert line(tmp_path, 'd.pdf', parts) == ['yoi no sō']
    assert line(tmp_path, 'd0.pdf', parts, ALL - {'grow_english', 'italic_english', 'grow_romanized'}) == ['yoi', 'sō']
    assert line(tmp_path, 'd2.pdf', parts, ALL - {'grow_english', 'grow_romanized'}) == [
        'yoi',
        'no',
        'sō',
    ]  # c alone: "no" a place of its own
    assert line(tmp_path, 'd3.pdf', parts, ALL - {'grow_english'}) == ['yoi no sō']  # round 08's edge rule joins it too
    assert line(
        tmp_path, 'd1.pdf', [('F1', 'The '), ('F7', 'sō no'), ('F1', ' was kept.')], ALL - {'italic_english'}
    ) == ['sō']


def test_unmarked_roman_words_unchanged(tmp_path):
    """A line with no marks and no italics finds the same places under the new rules as before them."""
    runs = [{'text': 'The anthropotechnics of the house (and garden), seen again.'}]
    assert forms(tmp_path, 'u.pdf', runs) == forms(
        tmp_path, 'u0.pdf', runs, ALL - {'brackets', 'marked', 'italic_english', 'grow_english'}
    )


def test_c_shin_kokin_wakashu_stays_one_form(tmp_path):
    """The builder's change to rule c (round 06): an italic English-list word ("Shin") is grouped after the real phrases,
    so title growth still takes it: "Shin kokin wakashu" is one word form, as before this round, with nothing left over."""
    parts = [('F1', 'See the anthology '), ('F6', 'Shin kokin wakashu'), ('F1', ' for more.')]
    assert line(tmp_path, 's.pdf', parts) == ['Shin kokin wakashu']
    assert line(tmp_path, 's0.pdf', parts, ALL - {'brackets', 'marked', 'italic_english', 'grow_english'}) == [
        'Shin kokin wakashu'
    ]


def test_c_yi_is_not_swallowed_into_an_english_title(tmp_path):
    """The builder's change to rule c (round 06; clans): an italic English title around a foreign word keeps the word as
    a form of its own ("Yi"), as before this round; the title's English words are forms of their own."""
    got = line(
        tmp_path,
        'y.pdf',
        [('F1', 'In '), ('F6', 'The Remembered Shadow of the Yi Dynasty'), ('F1', ' the author writes.')],
    )
    assert 'Yi' in got and not any('Yi' in f and f != 'Yi' for f in got)
    assert 'Yi' in line(
        tmp_path,
        'y0.pdf',
        [('F1', 'In '), ('F6', 'The Remembered Shadow of the Yi Dynasty'), ('F1', ' the author writes.')],
        ALL - {'brackets', 'marked', 'italic_english', 'grow_english'},
    )


def test_c_a_grown_title_keeps_its_classes_and_its_passage(tmp_path):
    """The builder's change to rule c (round 06; cadaverous's long titles): inside a real phrase an italic English-list
    word is a title word, as before this round, so a run that was a passage still is one, with the same form and classes."""
    runs = [{'font': 'F6', 'text': 'Hara no mushi no kenkyu Nihon no shinjinkan wo saguru'}]
    old = ALL - {'brackets', 'marked', 'italic_english', 'grow_english'}

    def got(name, rules):
        src = langpdf.build(str(tmp_path / name), runs)
        return [
            (p['form'], p['class'], p.get('source'))
            for p in langcands.book(plpages.Pages(src), doc_lang='en', rules=rules)['places']
        ]

    assert got('p.pdf', ALL) == got('p0.pdf', old) and got('p.pdf', ALL)[0][1][0] == 'passage'
