"""Unit tests for #162: local pre-AI filters (scientific names, OCR fragments, respellings,
suspected OCR misreads, dictionary detection/scopes) and U+00AD soft-hyphen line-end joins."""
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from lib import langcands, langfilter, langtag


def _mk_form(fid, form, page=1, mcid=0, w0=0, w1=0, italic=False, whole=True, group='single', extra_places=None):
    p0 = {'form': form, 'page': page, 'mcid': mcid, 'first': 0, 'last': max(0, len(form) - 1),
          'w0': w0, 'w1': w1, 'italic': italic, 'whole': whole}
    places = [p0] + list(extra_places or [])
    return {'id': fid, 'form': form, 'group': group, 'class': ['marked'], 'places': places}


def _words_from(tokens, page=1):
    """Build {str(page): [tok, ...]} as lang_candidates.json stores page tokens."""
    return {str(page): list(tokens)}


# ------------------------------------------------------------------ H1: c1-c4 fragments & negative tests

def test_c2_allows_spaces_unicode_hyphens_and_middle_dot_in_phrases():
    """H1: multi-word Hawaiian, Palauan, and romanized phrases with spaces, Unicode hyphens, and interior dots stay."""
    phrases = [
        'Nā Wahi Pana O Koʻolau Poko',
        'berius daob',
        'Chūgoku igaku koten',
        'hōkū\u2010lele',
        'kū\u2011puna',
        'kō·kua',
        'St. Kīlauea',
    ]
    for ph in phrases:
        assert not langfilter._is_stray_symbol(ph), f'should keep valid phrase: {ph!r}'


def test_c2_drops_stray_symbols_and_c1_handles_digits_vs_marked_footnotes():
    """c1 drops ASCII digit garbles; keeps clean non-ASCII marked words with 1-2 trailing footnote digits;
    c2 drops stray punctuation/symbols; whole=False does not trigger exclusion."""
    assert langfilter._is_stray_symbol('@foo')
    assert langfilter._is_stray_symbol('foo$bar')
    assert langfilter._is_stray_symbol('a=b')

    words = _words_from(['ala1', 'x3a', 'Onjōji1', 'mappō12', 'berius daob', 'foo$bar', 'kōkua'])
    fs = [
        _mk_form(0, 'ala1', w0=0, w1=0),
        _mk_form(1, 'x3a', w0=1, w1=1),
        _mk_form(2, 'Onjōji1', w0=2, w1=2),
        _mk_form(3, 'mappō12', w0=3, w1=3),
        _mk_form(4, 'berius daob', w0=4, w1=4, whole=False),
        _mk_form(5, 'foo$bar', w0=5, w1=5),
        _mk_form(6, 'kōkua', w0=6, w1=6, whole=False),
    ]
    out = langfilter.filter_forms(fs, words, digest={'source': {'pages': 10}})
    kept = {f['form'] for f in out['kept']}
    assert 'ala1' not in kept and 'x3a' not in kept and 'foo$bar' not in kept
    assert {'Onjōji1', 'mappō12', 'berius daob', 'kōkua'} <= kept


# ------------------------------------------------------------------ Scientific names (group a) & group b kept

def test_scientific_names_excluded_while_german_and_pacific_names_kept():
    """Strict binomials and taxonomic ranks are excluded; German bibliography words and Hawaiian/Pacific
    vernacular or proper names stay in candidates."""
    toks = [
        'Metrosideros', 'polymorphus', 'Gaud.', 'is', 'called', 'ʻōhiʻa', 'on', 'Kahoʻolawe', 'near', 'Kīlauea',
        'Cyanea', 'superbis', 'subsp.', 'regina', 'and', 'Hibiscus', 'arnottianus', 'var.', 'immaculatus',
        'historische', 'politische', 'soziologische', 'Pele', 'Māui', 'Asteraceae',
    ]
    words = _words_from(toks)
    fs = [
        _mk_form(0, 'polymorphus', w0=1, w1=1, italic=True),
        _mk_form(1, 'ʻōhiʻa', w0=5, w1=5),
        _mk_form(2, 'Kahoʻolawe', w0=7, w1=7),
        _mk_form(3, 'Kīlauea', w0=9, w1=9),
        _mk_form(4, 'superbis', w0=11, w1=11, italic=True),
        _mk_form(5, 'arnottianus', w0=16, w1=16, italic=True),
        _mk_form(6, 'historische', w0=19, w1=19, italic=True),
        _mk_form(7, 'politische', w0=20, w1=20, italic=True),
        _mk_form(8, 'soziologische', w0=21, w1=21, italic=True),
        _mk_form(9, 'Pele', w0=22, w1=22),
        _mk_form(10, 'Māui', w0=23, w1=23),
        _mk_form(11, 'Asteraceae', w0=24, w1=24),
    ]
    out = langfilter.filter_forms(fs, words, digest={'source': {'pages': 20}})
    kept = {f['form'] for f in out['kept']}
    assert 'polymorphus' not in kept
    assert 'arnottianus' not in kept
    assert 'Asteraceae' not in kept
    assert out['excluded']['by_kind'].get('scientific', 0) >= 3
    for keep_word in ('ʻōhiʻa', 'Kahoʻolawe', 'Kīlauea', 'historische', 'politische', 'soziologische', 'Pele', 'Māui'):
        assert keep_word in kept, f'wrongly excluded: {keep_word}'


# ------------------------------------------------------------------ M2: c5 OCR-only gate + vocab floor

def test_is_ocr_book_checks_intake_and_digest_scan_detector(tmp_path):
    """M2: c5 OCR gate triggers on intake.ocr, intake.ocr_layer_test, or digest scan signals; false on born-digital."""
    assert not langfilter.is_ocr_book(None, {'source': {'pages': 100}})
    assert not langfilter.is_ocr_book(str(tmp_path), {'source': {'pages': 100}, 'text_quality': {'pages_with_full_page_image': 5}})
    assert langfilter.is_ocr_book(None, {'source': {'pages': 100}, 'text_quality': {'producer_says_ocr': True}})
    assert langfilter.is_ocr_book(None, {'source': {'pages': 100}, 'text_quality': {'pages_with_full_page_image': 60}})
    inc = tmp_path / '_intake'
    inc.mkdir()
    (inc / 'intake.json').write_text(json.dumps({'ocr_layer_test': {'checked': True}}), encoding='utf-8')
    assert langfilter.is_ocr_book(str(tmp_path), {'source': {'pages': 100}})
    (inc / 'intake.json').write_text(json.dumps({'ocr': {'pages_with_ocr_text': [1, 2]}}), encoding='utf-8')
    assert langfilter.is_ocr_book(str(tmp_path), {'source': {'pages': 100}})


def test_c5_misreads_gated_on_ocr_and_vocabulary_size():
    """c5 triggers on OCR books (mid-word capital or >=3 unseen bigrams with len(ref) >= 500), never on born-digital."""
    toks = ['the', 'mountain', 'valley', 'island', 'forest', 'mounTain']
    words = _words_from(toks, page=1)
    fs = [_mk_form(0, 'mounTain', w0=5, w1=5)]

    # Born-digital: NOT moved to ocr_misreads
    out_digital = langfilter.filter_forms(fs, words, digest={'source': {'pages': 10}})
    assert out_digital['ocr_misreads']['count'] == 0
    assert 'mounTain' in {f['form'] for f in out_digital['kept']}

    # OCR book: mid-word capital moved to ocr_misreads
    out_ocr = langfilter.filter_forms(
        fs, words, digest={'source': {'pages': 10}, 'text_quality': {'producer_says_ocr': True}},
    )
    assert out_ocr['ocr_misreads']['count'] == 1
    assert out_ocr['ocr_misreads']['forms'][0]['form'] == 'mounTain'
    assert out_ocr['ocr_misreads']['forms'][0]['why'] == 'mid-word capital'
    assert out_ocr['kept'] == []


# ------------------------------------------------------------------ M3: U+00AD soft hyphen at line end vs continuation

def test_soft_hyphen_line_end_only_not_in_continuation():
    """M3: U+00AD is in LINE_END_HYPHENS for line-end joins, and NOT in HYPHENS used by same-line continuation."""
    assert '\u00ad' in langcands.LINE_END_HYPHENS
    assert '\u00ad' not in langcands.HYPHENS
    # Stripping a line-end U+00AD joins a split English word cleanly
    tok = 'long\u00ad'
    assert tok[-1] in langcands.LINE_END_HYPHENS
    assert langcands.hyphen_english(tok[:-1], 'standing')


# ------------------------------------------------------------------ Dictionary detection, scopes, brackets, langtag

def test_langtag_palauan_and_ponapean():
    assert langtag.NAMES['pau'] == 'Palauan'
    assert langtag.from_name('Palauan') == 'pau'
    assert langtag.from_name('Ponapean') == 'pon'


def test_dictionary_rule_scopes_and_brackets_guard():
    """Dictionary rule assigns rule='dictionary' under scope='entries'; respects scope='off',
    keeps non-Latin scripts out of the dictionary rule, and sends post-POS [...] cognates to AI when dict_brackets_ai=True."""
    toks = ['aloha', 'n.', 'love', 'mahalo', 'n.', 'thanks', 'kōkua', 'v.', 'help',
            'shuri', 'n.', '[', 'nihongo', ']', '漢字']
    words = _words_from(toks, page=1)
    fs = [
        _mk_form(0, 'aloha', w0=0, w1=0),
        _mk_form(1, 'mahalo', w0=3, w1=3),
        _mk_form(2, 'kōkua', w0=6, w1=6),
        _mk_form(3, 'nihongo', w0=12, w1=12),
        _mk_form(4, '漢字', w0=14, w1=14, group='han'),
    ]
    digest = {'source': {'pages': 100, 'title': 'Hawaiian-English Dictionary'}}

    # Explicit target language + scope='entries', brackets sent to AI
    out = langfilter.filter_forms(
        fs, words, digest=digest,
        dict_scope='entries', dict_lang='haw', dict_brackets_ai='1',
    )
    assert out['dictionary_rule'] is not None
    assert out['dictionary_rule']['lang'] == 'haw'
    assert out['dictionary_rule']['confirmed'] is False
    dict_forms = {f['form'] for f in out['dict_forms']}
    kept_forms = {f['form'] for f in out['kept']}
    assert {'aloha', 'mahalo', 'kōkua'} <= dict_forms
    # CJK (other script) and [...] bracketed note stay out of dictionary rule
    assert '漢字' in kept_forms
    assert 'nihongo' in kept_forms

    # Scope 'off' sends all forms to AI
    out_off = langfilter.filter_forms(
        fs, words, digest=digest,
        dict_scope='off', dict_lang='haw', dict_brackets_ai='0',
    )
    assert out_off['dictionary_rule'] is None
    assert out_off['dict_forms'] == []
    assert len(out_off['kept']) == len(fs)


# ------------------------------------------------------------------ Finding A: rawhy joined vs unjoined line wraps

def test_c4_rawhy_keeps_joined_line_wraps_and_drops_unjoined_fragments():
    """Finding A: langcands-joined line-end hyphen/soft-hyphen words (form extended past text) stay;
    truly unjoined hyphen/soft-hyphen fragments are still dropped."""
    words = _words_from(['inuma-', "'ahea\u00ad", 'Maka\u00ad', 'senti-', 'lepi\u00ad', 'frag-'])

    def _p(fid, form, text, w):
        f = _mk_form(fid, form, w0=w, w1=w)
        if text is not None:
            f['places'][0]['text'] = text
        return f

    fs = [
        _p(0, 'inumaki', 'inuma', 0),        # joined ASCII hyphen -> KEPT
        _p(1, 'aheahea', 'ahea', 1),         # joined U+00AD soft hyphen -> KEPT
        _p(2, "Makapu'u", 'Maka', 2),        # joined U+00AD Hawaiian place -> KEPT
        _p(3, 'senti', 'senti', 3),          # unjoined ASCII hyphen -> DROPPED
        _p(4, 'lepi', 'lepi', 4),            # unjoined U+00AD soft hyphen -> DROPPED
        _p(5, 'frag', None, 5),              # unjoined without text field -> DROPPED
    ]
    out = langfilter.filter_forms(fs, words, digest={'source': {'pages': 20}})
    kept = {f['form'] for f in out['kept']}
    assert {'inumaki', 'aheahea', "Makapu'u"} <= kept
    assert 'senti' not in kept and 'lepi' not in kept and 'frag' not in kept
    assert out['excluded']['by_kind'].get('fragments') == 3


# ------------------------------------------------------------------ Finding B: multi-word binomials (catalog_mode only)

def test_multiword_binomials_excluded_only_in_catalog_mode_and_phrases_kept():
    """Finding B: multi-word ASCII scientific binomials (including OCR ligature splits) are excluded
    ONLY in catalog_mode; outside catalog_mode they stay untouched; Hawaiian, Palauan, German, and
    English prose phrases are kept even in catalog_mode."""
    binomials = [
        'Ipomoea pes-caprae',
        'Alyxia oliviformis',
        'Cyanea superba subsp. regina',
        'Casuarina equisetif olia',
        'Chamaesyce multif ormis',
        'Cyrtandra longif o ia',
        'Alyxia oliviformis Chamaesyce remyi Cheirodendron trigynum',
    ]
    keep_phrases = [
        'ʻŌhiʻa Lama',
        'Nā Wahi Pana O Koʻolau Poko',
        'Mauna Loa',
        "Pu'u Maka'ala",
        'Pua niinii honua',
        'Koa Māmane',
        'berius daob',
        'die historische Entwicklung',
        'Politische Geschichte',
        'University campus',
        'Main focus',
        'like Mauna Loa',
    ]

    # 1. Outside catalog_mode (no strict taxonomic density): multi-word binomials are NOT excluded
    toks_noncat = ['text'] * (len(binomials) + len(keep_phrases))
    words_noncat = _words_from(toks_noncat)
    fs_noncat = [_mk_form(i, s, w0=i, w1=i, italic=True) for i, s in enumerate(binomials + keep_phrases)]
    out_noncat = langfilter.filter_forms(fs_noncat, words_noncat, digest={'source': {'pages': 50}})
    assert out_noncat['excluded']['catalog_mode'] is False
    kept_noncat = {f['form'] for f in out_noncat['kept']}
    for b in binomials + keep_phrases:
        assert b in kept_noncat, f'non-catalog mode must not exclude: {b!r}'

    # 2. Inside catalog_mode (>= 20 strict scientific names & >= 10% density): binomials excluded, phrases kept
    strict_taxa = [f'Taxon{chr(65 + (i % 26))}{chr(97 + (i // 26))}aceae' for i in range(25)]
    all_toks = strict_taxa + ['text'] * (len(binomials) + len(keep_phrases))
    words_cat = _words_from(all_toks)
    fs_cat = [_mk_form(i, s, w0=i, w1=i) for i, s in enumerate(strict_taxa)]
    off = len(strict_taxa)
    for j, s in enumerate(binomials + keep_phrases):
        fs_cat.append(_mk_form(off + j, s, w0=off + j, w1=off + j, italic=True))
    out_cat = langfilter.filter_forms(fs_cat, words_cat, digest={'source': {'pages': 200}})
    assert out_cat['excluded']['catalog_mode'] is True
    kept_cat = {f['form'] for f in out_cat['kept']}
    for b in binomials:
        assert b not in kept_cat, f'catalog_mode should exclude multi-word binomial: {b!r}'
    for ph in keep_phrases:
        assert ph in kept_cat, f'catalog_mode must keep non-binomial phrase: {ph!r}'
