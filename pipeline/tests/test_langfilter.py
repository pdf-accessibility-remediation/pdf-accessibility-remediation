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
    p0 = {
        'form': form,
        'page': page,
        'mcid': mcid,
        'first': 0,
        'last': max(0, len(form) - 1),
        'w0': w0,
        'w1': w1,
        'italic': italic,
        'whole': whole,
    }
    places = [p0] + list(extra_places or [])
    return {'id': fid, 'form': form, 'group': group, 'class': ['marked'], 'places': places}


def _words_from(tokens, page=1):
    """Build {str(page): [tok, ...]} as lang_candidates.json stores page tokens."""
    return {str(page): list(tokens)}


# ------------------------------------------------------------------ H1: c1-c4 fragments & negative tests


def test_c2_allows_spaces_unicode_hyphens_and_middle_dot_in_phrases():
    """H1: multi-word Hawaiian, Palauan, and romanized phrases with spaces, Unicode hyphens, and interior dots stay."""
    phrases = [
        'Nā Hale Kukui O Koʻamalu Poko',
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
        'Metrosideros',
        'polymorphus',
        'Gaud.',
        'is',
        'called',
        'ʻōhiʻa',
        'on',
        'Kahoʻolawe',
        'near',
        'Kīlauea',
        'Cyanea',
        'superbis',
        'subsp.',
        'regina',
        'and',
        'Hibiscus',
        'arnottianus',
        'var.',
        'immaculatus',
        'historische',
        'politische',
        'soziologische',
        'Pele',
        'Māui',
        'Asteraceae',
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
    assert not langfilter.is_ocr_book(
        str(tmp_path), {'source': {'pages': 100}, 'text_quality': {'pages_with_full_page_image': 5}}
    )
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
        fs,
        words,
        digest={'source': {'pages': 10}, 'text_quality': {'producer_says_ocr': True}},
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
    toks = [
        'aloha',
        'n.',
        'love',
        'mahalo',
        'n.',
        'thanks',
        'kōkua',
        'v.',
        'help',
        'shuri',
        'n.',
        '[',
        'nihongo',
        ']',
        '漢字',
    ]
    words = _words_from(toks, page=1)
    fs = [
        _mk_form(0, 'aloha', w0=0, w1=0),
        _mk_form(1, 'mahalo', w0=3, w1=3),
        _mk_form(2, 'kōkua', w0=6, w1=6),
        _mk_form(3, 'nihongo', w0=12, w1=12),
        _mk_form(4, '漢字', w0=14, w1=14, group='han'),
    ]
    digest = {'source': {'pages': 100, 'title': 'The Lantern Bay Hawaiian Dictionary'}}

    # Explicit target language + scope='entries', brackets sent to AI
    out = langfilter.filter_forms(
        fs,
        words,
        digest=digest,
        dict_scope='entries',
        dict_lang='haw',
        dict_brackets_ai='1',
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
        fs,
        words,
        digest=digest,
        dict_scope='off',
        dict_lang='haw',
        dict_brackets_ai='0',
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
        _p(0, 'inumaki', 'inuma', 0),  # joined ASCII hyphen -> KEPT
        _p(1, 'aheahea', 'ahea', 1),  # joined U+00AD soft hyphen -> KEPT
        _p(2, "Makapu'u", 'Maka', 2),  # joined U+00AD Hawaiian place -> KEPT
        _p(3, 'senti', 'senti', 3),  # unjoined ASCII hyphen -> DROPPED
        _p(4, 'lepi', 'lepi', 4),  # unjoined U+00AD soft hyphen -> DROPPED
        _p(5, 'frag', None, 5),  # unjoined without text field -> DROPPED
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
        'Nā Hale Kukui O Koʻamalu Poko',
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


# ------------------------------------------------------------------ #220 part C: false exclusions found on saved runs
# Short forms from the books' own text (born-digital and scanned books of the repo's runs; a dictionary sample by label
# only): each rule keeps the real words and still drops the fragments it was made for.

OCR = {'source': {'pages': 10}, 'text_quality': {'producer_says_ocr': True}}


def _kept(fs, words, digest=None):
    out = langfilter.filter_forms(fs, words, digest=digest or {'source': {'pages': 10}})
    return {f['form'] for f in out['kept']}, out


def test_web_addresses_and_file_names_have_their_own_kind():
    """A URL's pieces (a domain, a path, a file name), with an anchor within reach, are "web", never fragments or sent;
    dotted headwords and OCR words with a dot stay what they were."""
    toks = [
        'at',
        'https://',
        'english.vov.vn',
        '/society',
        '/buddhist-sangha-proposes-paper-',
        'and',
        '//colbase.nich.go.jp',
        '/collection_items',
        '/kyuhaku',
        'also',
        'mr22mar10.pdf',
        'and',
        'ka.la.ni',
        'R.tem',
        '/uvo',
    ]
    words = _words_from(toks)
    fs = [
        _mk_form(0, 'english.vov.vn', w0=2, w1=2),
        _mk_form(1, 'buddhist-sangha-proposes-paper', w0=4, w1=4),
        _mk_form(2, 'colbase.nich.go.jp collection_items kyuhaku', w0=6, w1=8),
        _mk_form(3, 'mr22mar10.pdf', w0=10, w1=10),
        _mk_form(4, 'ka.la.ni', w0=12, w1=12),
        _mk_form(5, 'R.tem uvo', w0=13, w1=14),
    ]
    kept, out = _kept(fs, words)
    web = {x['form'] for x in out['excluded']['forms']['web']}
    assert web == {
        'english.vov.vn',
        'buddhist-sangha-proposes-paper',
        'colbase.nich.go.jp collection_items kyuhaku',
        'mr22mar10.pdf',
    }
    assert 'ka.la.ni' in kept  # a dotted headword: .ni is a country domain, but no label of four letters
    assert not langfilter._web_anchor('remem.ber') and langfilter._web_anchor('dl.ndl.go.jp')
    assert langfilter._web_anchor('xroads.php') and langfilter._web_anchor(
        '//www.oﬀoﬀ.com'
    )  # a font's own digit, ligatures


def test_c1_digit_words_by_shape():
    """c1 judged word by word: counters ("1150-nen", "4-kai", "7-chōme") and numbered words ("Dai-1") pass when their
    letters are not English; a sense number passes when the book prints the same letters with another number; years,
    English and misreads stay out."""
    toks = [
        'kichō',
        '1150-nen',
        'tokubetsuten',
        'Dai',
        '4-kai',
        'Kokusai',
        'mid-1950s',
        'cobalt-60',
        'ikko-1972',
        'tomika1',
        'tomika2',
        'Osak6',
        'Dai-1',
        'kai',
        '7-chōme',
    ]
    words = _words_from(toks)
    fs = [
        _mk_form(0, 'kichō 1150-nen tokubetsuten', w0=0, w1=2),
        _mk_form(1, 'Dai 4-kai Kokusai', w0=3, w1=5),
        _mk_form(2, 'mid-1950s', w0=6, w1=6),
        _mk_form(3, 'cobalt-60', w0=7, w1=7),
        _mk_form(4, 'ikko-1972', w0=8, w1=8),
        _mk_form(5, 'tomika2', w0=10, w1=10),
        _mk_form(6, 'Osak6', w0=11, w1=11),
        _mk_form(7, 'Dai-1 kai', w0=12, w1=13),
        _mk_form(8, '7-chōme', w0=14, w1=14),
    ]
    kept, _ = _kept(fs, words)
    assert {'kichō 1150-nen tokubetsuten', 'Dai 4-kai Kokusai', 'tomika2', 'Dai-1 kai', '7-chōme'} <= kept
    assert not kept & {'mid-1950s', 'cobalt-60', 'ikko-1972', 'Osak6'}
    assert langfilter._digit_word('2-rtoma', ocr_book=True) is None  # in an OCR book a counter needs a romanized shape
    assert langfilter._digit_word('3-chōme', ocr_book=True) == 'chōme'


def test_c2_words_joined_without_a_space():
    """A comma, an equals sign, an ellipsis or a tilde between two words that are not English joins them; English beside
    it, too few letters, or a word the book never prints on its own keeps the form out."""
    s = langfilter._stray
    seen = {'maka', 'ma', 'kalu', 'mena', 'lani', 'kalpana'}  # each word printed on its own elsewhere in the book
    assert (
        not s('maka-,ma', seen) and not s('kalu...mena', seen) and not s('lani=kalpana', seen) and not s('kalo-pai,n')
    )
    assert s('maka-,ma') and s(
        'maka-,ikafor', seen
    )  # never printed alone: a word the finder joined across a line ("ika- for")
    assert (
        s('curriculum,Yan') and s('water...are') and s('and..then') and s('òk,l') and s('y,kotoba') and s('Cank,-sutta')
    )
    assert not s('lo~chuan', {'lo-chuan', 'lo', 'chuan'}) and s(
        'pani~ads', {'pani', 'ads'}
    )  # a tilde for a hyphen only where the book prints it
    assert not s('St.-Étienne') and s('U.S.-China') and s('Jf.-gveda')
    assert s('gover,nment', {'gover'}) and not s('vovit,Sororem', {'vovit', 'sororem'})
    assert s('maka-,ma', seen, cat_mode=True)


def test_c3_triples_across_okina_and_vowel_triples():
    """Three letters across an ʻokina or a hyphen are no triple unless every part is English or a part has no vowel; a
    vowel's three is a printed word in a book with no OCR text."""
    t = langfilter._triple
    assert not t("ka'a'ala", True) and not t("ni'i'i", True) and not t('koo-olani', True)
    assert t('small-little', False) and t("kanofel'll", True) and t("kaa'eee", True)
    assert not t('naaaráman', False) and t('naaaráman', True) and t('unremittting', False)
    words = _words_from(['Kōgai', 'Genron', 'III', 'III'])
    kept, _ = _kept([_mk_form(0, 'Kōgai Genron III', w0=0, w1=2), _mk_form(1, 'III', w0=3, w1=3)], words)
    assert 'Kōgai Genron III' in kept and 'III' not in kept  # a title's volume numeral, not a numeral alone


def test_c3_triple_in_a_word_the_book_repeats():
    """In an OCR book a triple inside one part passes when the book prints the word three times or more ("hooolu",
    invented); printed twice, a roman numeral, or a word the audit lists as an OCR misread, it stays out."""
    toks = ['hooolu', 'hooolu', 'hooolu', 'kaaalo', 'kaaalo', 'Iii', 'Iii', 'Iii', 'kraaal', 'kraaal', 'kraaal']
    words = _words_from(toks)
    fs = [
        _mk_form(0, 'hooolu', w0=0, w1=0),
        _mk_form(1, 'kaaalo', w0=3, w1=3),
        _mk_form(2, 'Iii', w0=5, w1=5),
        _mk_form(3, 'kraaal', w0=8, w1=8),
    ]
    kept, out = _kept(fs, words, digest={**OCR, 'ocr_words': [{'text': 'kraaal'}]})
    assert kept == {'hooolu'}, out['excluded']
    assert langfilter._repeated_word('hooolu', {'seen_n': {'hooolu': 3}}) and not langfilter._repeated_word(
        "hoo'olu", {'seen_n': {"hoo'olu": 3}}
    )  # across parts: _triple decides


def test_c3_consonant_runs_read_sch_and_hyphens():
    """German and Dutch sch and words between hyphens keep real words; English and vowel-less Sanskrit misreads stay out."""
    toks = ['Tijdschrift', 'voor', 'Indië', 'Zeitschrift', 'Witchcraft', 'paramdrtha', 'Scherenschnitt-Erzählungen']
    words = _words_from(toks)
    fs = [
        _mk_form(0, 'Tijdschrift voor Indië', w0=0, w1=2),
        _mk_form(1, 'Zeitschrift', w0=3, w1=3),
        _mk_form(2, 'Witchcraft', w0=4, w1=4),
        _mk_form(3, 'paramdrtha', w0=5, w1=5),
        _mk_form(4, 'Scherenschnitt-Erzählungen', w0=6, w1=6),
    ]
    kept, _ = _kept(fs, words)
    assert {'Tijdschrift voor Indië', 'Zeitschrift', 'Scherenschnitt-Erzählungen'} <= kept
    assert not kept & {'Witchcraft', 'paramdrtha'}
    words = _words_from(['Lindströms', 'Förlag', 'Kndstrom'])  # a run of five, past the floor of four
    fs = [_mk_form(0, 'Lindströms Förlag', w0=0, w1=1), _mk_form(1, 'Kndstrom', w0=2, w1=2)]
    kept, _ = _kept(fs, words)
    assert kept == {'Lindströms Förlag'}  # a diacritic: the publisher's own spelling
    kept, _ = _kept(fs, words, digest=OCR)
    assert 'Lindströms Förlag' not in kept  # an OCR book keeps the limit
    assert langfilter._english_token('handscroll') and langfilter._english_token('all-KMT')
    assert not langfilter._english_token('Tijdschrift')


def test_c4_an_inline_hyphen_is_no_line_end_half():
    """The finder's hy_end: False (a space after the hyphen inside its line: a cited affix "maka-") keeps the form on a
    born-digital book; True (a line end, the half not joined), a place from before #220 (no hy_end) and any place of an
    OCR book drop it as before."""
    words = _words_from(['maka-', 'senti-', 'frag-'])
    fs = [_mk_form(0, 'maka', w0=0, w1=0), _mk_form(1, 'senti', w0=1, w1=1), _mk_form(2, 'frag', w0=2, w1=2)]
    fs[0]['places'][0].update(text='maka', hy_end=False)
    fs[1]['places'][0].update(text='senti', hy_end=True)
    fs[2]['places'][0].update(text='frag')
    kept, _ = _kept(fs, words)
    assert kept == {'maka'}
    kept, _ = _kept(fs, words, digest=OCR)  # an OCR book: the mark is not read ("grandpar- ents" on one OCR line)
    assert kept == set()


def test_c4_rawhy_sends_a_born_digital_title_whose_other_words_the_book_repeats():
    """#220: a form of two words or more ending in an unjoined line-end half is sent on a born-digital book when every
    word before the half is printed twice or more in the book; a word printed once, a one-word half and any OCR book's
    form stay excluded as before."""
    words = {
        '1': ['Kalo', 'mana', 'loa', 'pai-', 'Ruvo', 'teska', 'pai-', 'senti-'],
        '2': ['Kalo', 'mana', 'loa', 'Ruvo'],
    }
    fs = [
        _mk_form(0, 'Kalo mana loa pai', w0=0, w1=3),
        _mk_form(1, 'Ruvo teska pai', w0=4, w1=6),
        _mk_form(2, 'senti', w0=7, w1=7),
    ]
    for f in fs:
        f['places'][0].update(text=f['form'], hy_end=True)
    kept, out = _kept(fs, words)
    assert kept == {'Kalo mana loa pai'}  # "teska" is printed once: still a fragment
    assert out['excluded']['by_kind'].get('fragments') == 2
    kept, _ = _kept(fs, words, digest=OCR)  # an OCR book keeps the c4 rule
    assert kept == set()


def test_scientific_rule_skips_language_names_and_romanized_words():
    """A word after a language's name ("the Hawaiian alii") or a romanized word after a language abbreviation
    ("J. kekkai") is no binomial; real binomials stay scientific."""
    words = _words_from(
        ['the', 'Hawaiian', 'alii', 'J.', 'kekkai', 'Barringtonia', 'racemosa', 'C.', 'album', 'Gufeng', 'wujia']
    )
    fs = [
        _mk_form(0, 'alii', w0=2, w1=2, italic=True),
        _mk_form(1, 'kekkai', w0=4, w1=4, italic=True),
        _mk_form(2, 'racemosa', w0=6, w1=6, italic=True),
        _mk_form(3, 'album', w0=8, w1=8, italic=True),
        _mk_form(4, 'wujia', w0=10, w1=10, italic=True),
    ]
    kept, out = _kept(fs, words)
    assert {'alii', 'kekkai', 'wujia'} <= kept
    assert not kept & {'racemosa', 'album'}
    # a catalog's etymology ("from the Greek lithos, stone") cites a word of a language, no binomial
    words = _words_from(['from', 'the', 'Greek', 'lithos,', 'stone', 'Barringtonia', 'racemosa'])
    assert langfilter._a_cat(_mk_form(0, 'lithos', w0=3, w1=3)['places'][0], words) is None
    assert langfilter._a_cat(_mk_form(1, 'racemosa', w0=6, w1=6)['places'][0], words) == 'binomial'


def test_the_six_new_names_in_the_word_filter_and_the_suggested_language():
    """215r condition 6: the table also decides which words go to the AI and which language a dictionary's title suggests."""
    for name, sent in (
        ('Bislama', True),
        ('Rotuman', True),
        ('Bengali', True),
        ('Wangka', False),
        ('Barringtonia', False),
    ):  # a name of one word, like the others
        kept, _ = _kept(
            [_mk_form(0, 'racemosa', w0=2, w1=2, italic=True)], _words_from(['the', name, 'racemosa', 'and'])
        )
        assert ('racemosa' in kept) == sent, name
    said = lambda t: langfilter.suggest_target_lang({'document': {'title': t}})
    for t, code in (
        ('A Bengali Word Book', 'bn-Latn'),
        ('A Hebrew Word Book', 'he-Latn'),
        ('A Japanese Word Book', 'ja-Latn'),
        ('A Bislama Word Book', 'bi'),
        ('A Rotuman Word Book', 'rtm'),
        ('Martu Wangka Words', 'mpj'),
        ('Bengali and Hebrew Words', None),
        ('A Word Book', None),
    ):
        assert said(t) == code, t


def test_a_book_about_pidgin_gets_the_language_hint_it_got_before():
    """#227 (274): Hawaiʻi Creole English is in the table under a name with parentheses, which a title is not searched for. "Pidgin" in a
    title may be another country's, and "Hawaiʻi" stays the hint for Hawaiian."""
    said = lambda t: langfilter.suggest_target_lang({'document': {'title': t}})
    for t, code in (
        ('A Pidgin Word Book', None),
        ('Creole English Words', None),
        ('Pidgin Words of Hawaiʻi', 'haw'),
        ('Pidgin and Tok Pisin Words', 'tpi'),
    ):
        assert said(t) == code, t
    assert not {'Pidgin', 'Creole'} & langfilter.LANG_WORDS


def test_c5_bigram_spares_romanized_words():
    """An OCR book's unusual-letter-pair rule never lists a word of pinyin or Hepburn shape as a misread."""
    assert langfilter._romanized('qiangzhi') and langfilter._romanized('ryoogoku') and langfilter._romanized('kekkai')
    assert not langfilter._romanized('blortyfeew')
