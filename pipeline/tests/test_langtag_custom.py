"""#176 round 08 (review 07, M3; item 5): "Custom tag"'s check against the IANA registry (lib/langtag_registry.json,
File-Date 2026-11-18): tags with no voice, private use, deprecated regions, and variants against their Prefix."""

import os, sys, json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import langtag


def test_variants_are_checked_against_their_prefix():
    assert langtag.custom('fr-hepburn') is None and langtag.custom('ja-hepburn') is None
    assert langtag.custom('ja-Latn-hepburn') == 'ja-Latn-hepburn'
    assert langtag.custom('ar-Latn-alalc97') == 'ar-Latn-alalc97'
    assert (
        langtag.custom('sl-rozaj-biske') == 'sl-rozaj-biske' and langtag.custom('sl-biske') is None
    )  # a prefix of two subtags
    assert (
        langtag.custom('de-1901') == 'de-1901' and langtag.custom('de-Latn-1901') == 'de-1901'
    )  # suppressed script left out


def test_a_variant_given_twice_is_refused():
    assert langtag.custom('de-1901-1901') is None


def test_tags_with_no_voice_and_private_use_are_refused():
    for t in (
        'und',
        'und-Latn',
        'mul',
        'mis',
        'zxx',
        'qaa',
        'qtz',
        'ja-Zyyy',
        'ja-Zxxx',
        'ja-Zzzz',
        'ja-Qaaa',
        'ja-Qabx',
        'en-AA',
        'en-QM',
        'en-QZ',
        'en-XA',
        'en-XZ',
        'en-ZZ',
    ):
        assert langtag.custom(t) is None, t
        assert not langtag.registered(t)


def test_a_deprecated_region_is_replaced_or_refused():
    assert langtag.custom('en-BU') == 'en-MM' and langtag.registered('en-MM') and not langtag.registered('en-BU')
    assert langtag.custom('en-CS') is None  # deprecated with no single preferred value


def test_the_registry_keeps_prefixes_preferred_values_and_its_date():
    reg = langtag._registry()
    assert (
        reg['source']
        == 'IANA Language Subtag Registry, File-Date 2026-11-18 (https://www.iana.org/assignments/language-subtag-registry)'
    )  # exact (CodeQL: no substring test on a URL)
    assert reg['variant']['hepburn'] == ['ja-Latn'] and reg['variant']['1901'] == ['de']
    assert reg['region']['bu'] == {'deprecated': True, 'preferred': 'MM'}
    assert reg['language']['und'] == {'scope': 'special'}
    assert 'kleinsch' in reg['variant'] and 'hnm' in reg['language']  # added since 2024-05-16
    assert 'File-Date 2026-11-18' in langtag._registry.__doc__


def test_the_converter_reads_the_registry_format(tmp_path):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
    import langtag_registry as conv

    text = (
        'File-Date: 2030-01-01\n%%\nType: language\nSubtag: xx\nDescription: Test\nAdded: 2030-01-01\nScope: special\n%%\n'
        'Type: region\nSubtag: YY\nDescription: Old\nAdded: 2005-10-16\nDeprecated: 2030-01-01\nPreferred-Value: ZY\n%%\n'
        'Type: variant\nSubtag: testvar\nDescription: A test\n  continued\nAdded: 2030-01-01\nPrefix: xx-Latn\nPrefix: xx\n%%\n'
        'Type: language\nSubtag: qaa..qtz\nDescription: Private use\nAdded: 2005-10-16\nScope: private-use\n'
    )
    reg, recs = conv.convert(text)
    assert reg['language'] == {'xx': {'scope': 'special'}} and reg['region'] == {
        'yy': {'deprecated': True, 'preferred': 'ZY'}
    }
    assert reg['variant'] == {'testvar': ['xx-Latn', 'xx']} and 'File-Date 2030-01-01' in reg['source']
    ch = conv.changes(recs, '2029-12-31')
    assert ('added', 'variant', 'testvar', '2030-01-01', 'A test continued') in ch and (
        'deprecated',
        'region',
        'YY',
        '2030-01-01',
        'Old (preferred: ZY)',
    ) in ch


def test_a_collection_is_refused_with_its_own_reason():
    """Round 10 (review 09 L1): a language whose Scope is collection names a group, which no voice reads."""
    assert langtag.custom_why('bih') == (None, 'collection') and langtag.custom_why('bh') == (
        None,
        'collection',
    )  # bh → bih
    assert (
        langtag.CUSTOM_MESSAGES['collection']
        == 'This tag names a group of languages, not one language. Choose the language itself.'
    )


def test_a_deprecated_subtag_with_no_replacement_is_refused():
    """Round 10: variants as regions already were; a language too. One with a replacement is replaced."""
    for t in ('sa-Latn-vaidika', 'sa-laukika', 'hy-arevela', 'en-CS', 'agp'):
        assert langtag.custom_why(t) == (None, 'deprecated'), t
    assert langtag.custom('ja-Latn-hepburn-heploc') == 'ja-Latn-hepburn-alalc97' and langtag.custom('dek') == 'sqm'
    assert langtag.CUSTOM_MESSAGES['deprecated'] == 'This tag is no longer in use.'
    reg = langtag._registry()
    assert reg['deprecated']['variant'] == {
        'arevela': None,
        'arevmda': None,
        'heploc': 'alalc97',
        'laukika': None,
        'vaidika': None,
    }


def test_every_refusal_has_a_message():
    for t, why in (('klingon', 'invalid'), ('fr-hepburn', 'invalid'), ('bih', 'collection'), ('agp', 'deprecated')):
        assert langtag.custom_why(t)[1] == why and langtag.CUSTOM_MESSAGES[why]
