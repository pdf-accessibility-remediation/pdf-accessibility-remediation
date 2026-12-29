"""Note 6e (#176 round 08): a low-confidence answer is a review row in any script, with or without a language guess;
high and medium Latin-script answers left untagged stay listed, not decided."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import langreq


def F(i, form, cls, group='marks'):
    return {
        'id': i,
        'form': form,
        'class': cls,
        'group': group,
        'places': [{'page': 1, 'mcid': 0, 'first': 0, 'last': 3, 'text': form}],
    }


def test_low_confidence_latin_answers_become_rows():
    fs = [
        F('1', 'kyū', ['marks']),
        F('2', 'Hāritī', ['marks']),
        F('3', 'Kyoto', ['unknown'], 'unknown'),
        F('4', 'mappō', ['marks']),
        F('5', '天魔', ['cjk:han_only'], 'cjk'),
    ]
    dec = {
        '1': {'lang': 'ja-Latn', 'confidence': 'low', 'why': 'language'},
        '2': {'lang': None, 'confidence': 'low', 'why': 'name'},
        '3': {'lang': None, 'confidence': 'high', 'why': 'name'},
        '4': {'lang': 'ja-Latn', 'confidence': 'high', 'why': 'language'},
        '5': {'lang': 'ja', 'confidence': 'low', 'why': 'language'},
    }
    lp = langreq.to_rows(fs, dec)
    forms = lp['forms']
    assert [bool(f.get('person')) for f in forms] == [True, True, False, False, True]
    assert [bool(f.get('tag')) for f in forms] == [False, False, False, True, False]  # a guess is never tagged
    assert sorted(langreq.to_decide(forms)) == [0, 1, 3, 4]  # Kyoto (high, a name) is listed only


def test_the_page_says_low_confidence_without_a_guess():
    page = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'review', 'page.html'),
        encoding='utf-8',
    ).read()
    assert "else if (r.confidence === 'low') bits.push('low confidence');" in page
