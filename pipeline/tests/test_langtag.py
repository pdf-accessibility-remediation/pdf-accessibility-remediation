"""test_langtag.py: BCP 47 tags are tidied (separator, case, spaces), never guessed.

python -m pytest tests/test_langtag.py -q
"""

import json
import pytest
from lib import langtag


@pytest.mark.parametrize(
    'value, tag',
    [
        ('en_US', 'en-US'),
        (' EN ', 'en'),
        ('en', 'en'),
        ('haw', 'haw'),
        ('zh-hant-tw', 'zh-Hant-TW'),
        ('es-419', 'es-419'),
        ('ja-JP', 'ja-JP'),
        ('x-klingon', 'x-klingon'),
        ('en-x-pig', 'en-x-pig'),
    ],
)
def test_tidied(value, tag):
    assert langtag.norm(value) == tag


@pytest.mark.parametrize('value', ['english', 'English', '', 'en US', 'en--US', 'e', '12', 'en-'])
def test_not_a_tag(value):
    assert langtag.norm(value) is None


def test_from_name_maps_only_certain_names():
    from lib import langtag as L

    assert [
        L.from_name(x)
        for x in ('Hawaiian', 'Hawaii', 'Marshallese ', ' japanese', 'Hawai', 'Kyoto', 'English (US)', '')
    ] == ['haw', 'haw', 'mh', 'ja', 'haw', None, None, None]
    assert L.shortest('jpn-Latn') == 'ja-Latn' and L.shortest('haw') == 'haw'


def test_kept_value_is_what_fix_lang_values_leaves():
    """review 12, C: a code in its shortest form, a name as its code when its words fit, anything else as written."""
    from lib import langtag as L

    assert L.kept_value('fr-FR') == 'fr-FR' and L.kept_value('jpn') == 'ja' and L.kept_value('en_US') == 'en-US'
    assert L.kept_value('Hawaiian', 'Aloha mai kakou e hele ana') == 'haw'
    assert L.kept_value('Hawaii', 'Oahu, a Giant Military Base') == 'Hawaii'  # mostly English: for a person
    assert (
        L.kept_value('Hungarian', 'Kaleo Mahoe Akana') == 'Hungarian' and L.kept_value('xx-nonsense!') == 'xx-nonsense!'
    )
    import os

    src = open(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'apply.py'), encoding='utf-8'
    ).read()
    assert 'def name_misfit' not in src and 'langtag.name_misfit(code, text)' in src  # one copy, in lib/langtag.py


def test_every_tag_the_language_prompt_names_is_allowed():
    """#137 (dropped language answers): a tag the language prompt asks for is one the step may write. Every BCP 47-shaped
    word in the prompt's backticks is checked, except the ones it forbids and the reply's field names."""
    import os, re
    import name_languages

    prompt = open(
        os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            'prompts',
            name_languages.PROMPT_NAME,
        ),
        encoding='utf-8',
    ).read()
    forbidden, fields = {'jp', 'cn', 'eng', 'jpn'}, {'id', 'low', 'why'}
    tags = set(re.findall(r'`([a-z]{2,3}(?:-[A-Za-z]{2,4})?)`', prompt)) - forbidden - fields
    assert {'yue-Latn', 'ja-Latn', 'zh', 'haw'} <= tags  # the scan finds the tags it should
    assert [t for t in sorted(tags) if not langtag.valid_part(t)] == []
    assert not any(langtag.valid_part(t) for t in forbidden)


def test_tags_once_refused_are_named():
    """#137: romanized Cantonese and Ancient Greek, and Tok Pisin (Patrick, 2026-11-17)."""
    for t, n in (
        ('yue-Latn', 'Cantonese (Romanized)'),
        ('grc-Latn', 'Ancient Greek (Romanized)'),
        ('tpi', 'Tok Pisin'),
        ('jv', 'Javanese'),
        ('aoi', 'Anindilyakwa'),
    ):  # #140's stricter join gives these words back
        assert langtag.valid_part(t) and langtag.name(t) == n
    assert langtag.shortest('jav') == 'jv' and not langtag.valid_part('jav')  # the shortest form only


def test_hawaii_creole_english_has_its_own_tag():
    """#227 (274): refused until then, so its words were read with the English or the Hawaiian voice. The name staff see is none a
    publisher's /Lang or a title is matched with: "Pidgin" alone names other languages too."""
    from review import core

    name = 'Hawaiʻi Creole English (Pidgin)'
    assert langtag.valid_part('hwc') and langtag.name('hwc') == name and langtag.custom_why('hwc') == ('hwc', None)
    assert langtag.without_suppressed_script('hwc-Latn') == 'hwc'
    assert (
        langtag.from_name(name) is None
        and langtag.from_name('Pidgin') is None
        and langtag.from_name('Hawaiʻi') == 'haw'
    )
    assert ['hwc', name] in core.languages() and {'code': 'hwc', 'name': name} in core.language_summary([])[
        'names'
    ]  # "Change Language" and the dictionaries' list
    # words of Hawaiian shape belong to it as they do to Hawaiian; another language is still questioned
    assert (
        langtag.name_misfit('hwc', 'make kala pau hana') is None
        and langtag.name_misfit('hu', 'make kala pau hana') == 'its words look Hawaiian'
    )


def test_the_languages_the_ladder_named_are_written():
    """#137, round 11: languages the AI named in the reference books' answers and the table lacked, each a language
    subtag in the IANA registry. A specific language stays itself: Central Bikol is bcl, never its macrolanguage bik."""
    for t, n in (
        ('bcl', 'Central Bikol'),
        ('ban', 'Balinese'),
        ('su', 'Sundanese'),
        ('min', 'Minangkabau'),
        ('aly', 'Alyawarr'),
        ('bbc', 'Batak Toba'),
        ('mak', 'Makasar'),
        ('rar', 'Rarotongan'),
        ('jv-Latn', 'Javanese (Latin script)'),
        ('ryu-Latn', 'Okinawan (Romanized)'),
        ('bo-Latn', 'Tibetan (Romanized)'),
        ('hi-Latn', 'Hindi (Romanized)'),
        ('ar-Latn', 'Arabic (Romanized)'),
        ('ks-Latn', 'Kashmiri (Romanized)'),
        ('kk-Latn', 'Kazakh (Romanized)'),
    ):
        assert langtag.valid_part(t) and langtag.name(t) == n, t
    assert langtag.name('bcl') != langtag.name('bik')


def test_the_languages_later_runs_named_are_written():
    """#227: the languages and romanizations the AI named in the paid runs and the table lacked. The three-letter code of
    one that has a two-letter code is shortened; Icelandic needs no -Latn; piv is Vaeakau-Taumako."""
    for t, n in (
        ('is', 'Icelandic'),
        ('sr', 'Serbian'),
        ('ta', 'Tamil'),
        ('te', 'Telugu'),
        ('yi', 'Yiddish'),
        ('cr', 'Cree'),
        ('piv', 'Vaeakau-Taumako'),
        ('pmt', 'Tuamotuan'),
        ('yap', 'Yapese'),
        ('hak', 'Hakka Chinese'),
        ('hmn', 'Hmong'),
        ('lo-Latn', 'Lao (Romanized)'),
        ('nan-Latn', 'Min Nan Chinese (Romanized)'),
        ('kaw-Latn', 'Kawi (Romanized)'),
    ):
        assert langtag.valid_part(t) and langtag.name(t) == n, t
    for long, short in (
        ('isl', 'is'),
        ('ice', 'is'),
        ('srp', 'sr'),
        ('tam', 'ta'),
        ('tel', 'te'),
        ('yid', 'yi'),
        ('cre', 'cr'),
    ):
        assert langtag.shortest(long) == short and not langtag.valid_part(long), long
    assert (
        langtag.without_suppressed_script('is-Latn') == 'is'
        and langtag.without_suppressed_script('ta-Latn') == 'ta-Latn'
    )


def test_the_languages_the_holdout_books_named_are_written():
    """212b: six the AI named and the table lacked. pup is Pulabu, not the atoll language it was given for; nah and btk stay out."""
    for t, n in (
        ('bi', 'Bislama'),
        ('mpj', 'Martu Wangka'),
        ('rtm', 'Rotuman'),
        ('bn', 'Bengali'),
        ('bn-Latn', 'Bengali (Romanized)'),
        ('he-Latn', 'Hebrew (Romanized)'),
    ):
        assert langtag.valid_part(t) and langtag.name(t) == n and langtag.without_suppressed_script(t) == t, t
    assert (
        langtag.shortest('bis') == 'bi'
        and langtag.shortest('ben-Latn') == 'bn-Latn'
        and langtag.from_name('Rotuman') == 'rtm'
    )
    assert not any(langtag.valid_part(t) for t in ('bis', 'ben', 'pup', 'nah', 'btk'))


def test_every_tag_in_the_table_is_one_registered_language():
    """Each tag is in the IANA registry in this spelling: no group of languages (nah, btk) and no tag out of use. A
    macrolanguage (Chinese, Malay, Hmong) is a language. qaa is the placeholder, for local use."""
    assert {t: langtag.custom_why(t) for t in langtag.NAMES if t != 'qaa' and langtag.custom_why(t) != (t, None)} == {}
    assert (
        langtag.custom_why('nah') == (None, 'collection')
        and 'nah' not in langtag.NAMES
        and not langtag.valid_part('nah')
    )
    reg = langtag._registry()['language']
    latn = {
        t for t in langtag.NAMES if '-' not in t and isinstance(reg.get(t), dict) and reg[t].get('suppress') == 'Latn'
    }
    assert latn == langtag.SUPPRESS_LATN
    assert all(v in langtag.NAMES for v in langtag.SHORT.values())


def test_a_latn_subtag_the_registry_suppresses_is_left_out():
    """BCP 47: a script subtag equal to the language's Suppress-Script is left out. ms-Latn is ms; a romanization of a
    language written in another script keeps it, and so does a language with no Suppress-Script (jv)."""
    w = langtag.without_suppressed_script
    assert w('ms-Latn') == 'ms' and w('vi-Latn') == 'vi' and w('tl-Latn') == 'tl' and w('en-Latn') == 'en'
    assert (
        w('ja-Latn') == 'ja-Latn'
        and w('bo-Latn') == 'bo-Latn'
        and w('ryu-Latn') == 'ryu-Latn'
        and w('jv-Latn') == 'jv-Latn'
    )
    assert w('ms') == 'ms' and w(None) is None and w('ms-Latn-MY') == 'ms-Latn-MY'


def test_a_tag_the_table_cannot_name_is_still_refused():
    """A collection code (btk, "Batak languages") and an unknown tag stay refused: their words go to a person."""
    assert not langtag.valid_part('btk') and not langtag.valid_part('xx-Zzzz') and not langtag.valid_part('qqq')


def test_the_reply_parse_reads_ms_latn_as_ms_and_keeps_the_new_tags():
    from lib import langreq

    reply = json.dumps(
        {
            'decisions': [
                {'id': '1', 'lang': 'ms-Latn', 'confidence': 'high', 'why': 'language'},
                {'id': '2', 'lang': 'bcl', 'confidence': 'high', 'why': 'language'},
                {'id': '3', 'lang': 'btk', 'confidence': 'medium', 'why': 'language'},
                {'id': '4', 'lang': 'hwc-Latn', 'confidence': 'medium', 'why': 'language'},
            ]
        }
    )
    d, dr = langreq.parse(reply, {'1', '2', '3', '4'})
    assert (
        d['1']['lang'] == 'ms'
        and d['2']['lang'] == 'bcl'
        and d['4']['lang'] == 'hwc'
        and '3' not in d
        and [e['code'] for e in dr if e['id'] == '3'] == ['tag']
    )
