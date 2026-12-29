"""test_langcands.py: which words may be in another language (lib/langcands.py; #118, language tagging). Strings and one
synthetic page; no book content. The offline English list (pipeline/data/english-words.txt) is committed, so no download.

    python -m pytest tests/test_langcands.py -q
"""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from lib import plumb_fix, plpages, langcands  # noqa: F401,E402


def test_english_list_with_marks_folded():
    """Patrick, 2026-11-12: a word in the English list printed with Hawaiian marks is part of English."""
    for w in ('aloha', 'lūʻau', 'ʻukulele', 'karma', 'sushi', 'began', 'self-esteem', 'naïve'):
        assert langcands.in_english(w), w
    for w in ('mappō', 'Heiankyo', 'kuleana', 'onryō'):
        assert not langcands.in_english(w), w


def test_classes():
    c = langcands.classify
    assert c('mappō') == ['hawaiian']  # Hawaiian shape and a kahakō: the AI decides (Japanese here)
    assert c('onryō') == ['marks'] and c('dhāraṇī') == ['marks'] and c('āveśa') == ['marks']
    assert c('ʻāina') == ['hawaiian'] and c('Hawai‘i') == []  # Hawaii is in the English list once the ʻokina is folded
    assert c('Sørensen') == ['accented'] and c('déjà') == ['accented']
    assert c('kuleana') == ['hawaiian']  # 4+ letters, Hawaiian shape, not in the list
    assert c('anthropotechnics') == ['unknown']
    assert c('Ελληνικά') == ['script:greek'] and c('Русский') == ['script:cyrillic']
    for w in ('house', 'aloha', 'xiv', '1984', 'https', 'koreatimes.com', 'the'):
        assert c(w) == [], w


def test_places_on_a_page(tmp_path):
    runs = [
        {'font': 'F3', 'text': 'The word mappō and onryō here.'},
        {'text': 'An oppor-'},
        {'text': 'tunities word.'},
        {'font': 'F2', 'text': 'The ʻāina mōʻī word.'},
    ]
    src = langpdf.build(str(tmp_path / 'p.pdf'), runs)
    places, words = langcands.page_places(1, plpages.Pages(src).pages[0].chars)
    by = {(p['mcid'], p['text']): p for p in places}
    assert (0, 'mappō') in by and (0, 'onryō') in by  # two places, not one phrase ("and" is English)
    assert not any(p['mcid'] in (1, 2) for p in places)  # "oppor-" + "tunities" rejoined: English
    p = by[(0, 'mappō')]
    assert (p['first'], p['last'], p['n'], p['whole']) == (9, 13, 30, False)
    assert words[p['w0']].startswith('mapp')


def test_hyphen_english_rule():
    """#140 (hyphen at a line end): the form with its hyphen counts as English only for halves of 3+ plain letters whose
    joined form has no romanized shape (Hepburn or pinyin, a doubled consonant read as one)."""
    h = langcands.hyphen_english
    assert h('long', 'standing') and h('highest', 'ranking') and h('white', 'robed')
    assert not h('keg', 'are') and not h('ship', 'pei')  # kegare, shippei: Japanese split into English-looking halves
    assert not h('Kō', 'dan') and not h('ho', 'jo')  # marks, short halves
    assert not h('infor', 'mation')  # no hyphen form: classify's joined check decides it


def test_english_compound_broken_at_its_hyphen(tmp_path):
    """#140: "long-" / "standing" across two runs (and two lines) is no candidate; "infor-" / "mation" neither."""
    runs = [{'text': 'A long-'}, {'text': 'standing rule, and infor-'}, {'text': 'mation here.'}]
    places, _ = langcands.page_places(1, plpages.Pages(langpdf.build(str(tmp_path / 'h.pdf'), runs)).pages[0].chars)
    assert places == []


def test_romanized_word_broken_across_runs(tmp_path):
    """#140: a romanized word broken across two runs is one form with two places, the second half's place with the form
    and classes of its first half's phrase; the phrase ends at the second half ("pusa" is a phrase of its own)."""
    runs = [
        {'text': 'The sutra qianyan guanshi-'},
        {'text': 'yin pusa here.'},
        {'text': 'A keg-'},
        {'text': 'are rite.'},
    ]
    places, _ = langcands.page_places(1, plpages.Pages(langpdf.build(str(tmp_path / 'r.pdf'), runs)).pages[0].chars)
    by = {(p['mcid'], p['text']): p for p in places}
    first, second = by[(0, 'qianyan guanshi')], by[(1, 'yin')]
    assert first['form'] == second['form'] == 'qianyan guanshiyin'
    assert first['class'] == second['class']
    assert (1, 'pusa') in by and by[(1, 'pusa')]['form'] == 'pusa'
    assert (
        by[(2, 'keg')]['form'] == by[(3, 'are')]['form'] == 'kegare'
    )  # English-looking halves of a Hepburn word stay a candidate


def test_romanized_word_broken_in_one_run(tmp_path):
    """#140: both halves in the same run: one place covering them, with the joined form."""
    runs = [{'body': ['(The sutra qianyan guanshi-) Tj', 'T*', '(yin pusa here.) Tj']}]
    places, _ = langcands.page_places(1, plpages.Pages(langpdf.build(str(tmp_path / 'o.pdf'), runs)).pages[0].chars)
    p = next(p for p in places if p['form'] == 'qianyan guanshiyin')
    assert p['text'].endswith('yin') and 'pusa' not in p['text']
    assert any(q['form'] == 'pusa' for q in places)


def _c(text, x0, x1, top, size=10.0):
    return {'text': text, 'x0': x0, 'x1': x1, 'top': top, 'bottom': top + size, 'size': size}


def test_line_end_on_its_own():
    """review 04, H1: a hyphen ends its line when nothing visible sits to its right within one em, and the joined word
    starts its own line when nothing visible sits to its left within one em."""
    hy, first = _c('-', 100, 104, 0), _c('y', 72, 77, 13)
    base = [_c('a', 90, 95, 0), _c('b', 95, 100, 0), hy, first, _c('i', 77, 80, 13)]
    assert langcands.line_end(hy, first, base)
    assert not langcands.line_end(
        hy, first, base + [_c('W', 104.3, 112, 0)]
    )  # "homes-abroad": the next part right after
    assert not langcands.line_end(hy, first, base + [_c('W', 108, 116, 0)])  # "non- Western": a 4 pt gap, inside one em
    assert langcands.line_end(hy, first, base + [_c('X', 130, 136, 0)])  # another column, 26 pt away
    assert langcands.line_end(hy, first, base + [_c(' ', 105, 107, 0)])  # a space is not visible
    assert not langcands.line_end(hy, first, base + [_c('o', 64, 69, 13)])  # the joined word is inside its line
    # review 06, M1: a "W" kerned 1 pt under the hyphen, the next letter past one em: the "W" counts
    assert not langcands.line_end(hy, first, base + [_c('W', 103, 114.5, 0), _c('e', 115, 120, 0)])
    assert not langcands.line_end(
        hy, first, base + [_c('o', 68, 73, 13)]
    )  # the mirror: a letter kerned under the first
    assert not langcands.line_end(None, first, base) and not langcands.line_end(_c('a', 100, 104, 0), first, base)


MIDLINE = {  # review 04, H1 (migrant's cases, synthetic): the second part is drawn after the next line's first word
    'homes-abroad': ['(The homes-) Tj', 'T*', '(are here.) Tj', '1 0 0 1 130.7 740 Tm', '(abroad) Tj'],
    'non- Western': ['(We use non-) Tj', 'T*', '(to the end.) Tj', '1 0 0 1 138.4 740 Tm', '(Western) Tj'],
    'neo- Tahiti': ['(the \\223neo-) Tj', 'T*', '(continuation of it.) Tj', '1 0 0 1 120 740 Tm', '(Tahiti,\\224) Tj'],
}


def test_a_mid_line_compound_gives_the_next_lines_word_no_place(tmp_path):
    """review 04, H1, and the stricter join (#140, 07 §5.1): a hyphen inside its line is no join, so "homes-" is not
    paired with the next line's "are": no garbage form ("homesare", "nonto", "neocontinuation"), no second-half place,
    and each half is a word of its own (here all English: no candidate)."""
    for name, body in MIDLINE.items():
        src = langpdf.build(str(tmp_path / f'{name[:4]}.pdf'), [{'body': body}])
        places, _ = langcands.page_places(1, plpages.Pages(src).pages[0].chars)
        assert not any(p.get('half') for p in places), (name, places)
        assert not any(p['form'] in ('homesare', 'nonto', 'neocontinuation') for p in places), (name, places)
        assert not any(set(p['text'].split()) & {'are', 'to', 'continuation'} for p in places), (name, places)


def test_a_non_english_word_after_a_mid_line_hyphen_is_its_own_candidate(tmp_path):
    """#140 (review 11, L1): what the stricter join gives back. "homes-abroad" is drawn after the next line, which starts
    with a non-English word: "pendhopo" is a place of its own form, and no "homespendhopo" form is made (on e401caf's
    finder the word was glued to "homes" and lost its candidacy)."""
    body = ['(The homes-) Tj', 'T*', '(pendhopo is here.) Tj', '1 0 0 1 130.7 740 Tm', '(abroad) Tj']
    places, _ = langcands.page_places(
        1, plpages.Pages(langpdf.build(str(tmp_path / 'j.pdf'), [{'body': body}])).pages[0].chars
    )
    assert [(p['text'], p['form']) for p in places] == [('pendhopo', 'pendhopo')], places
    assert not any(p['form'] == 'homespendhopo' for p in places)


def test_a_real_break_the_line_end_test_misjudges_joins_when_english(tmp_path):
    """#140 (07 §5.1): "prac-" at a line end with another column's text 5 pt to its right fails the line-end test, but
    "practices" is English, so the halves are joined and neither is a candidate (no fragment "prac")."""
    body = ['(Old prac-) Tj', 'T*', '(tices here.) Tj', '1 0 0 1 122.2 740 Tm', '(Upper) Tj']
    places, _ = langcands.page_places(
        1, plpages.Pages(langpdf.build(str(tmp_path / 'g.pdf'), [{'body': body}])).pages[0].chars
    )
    assert not any('prac' in p['text'] or 'tices' in p['text'] for p in places), places


def test_a_second_half_after_a_passage_takes_the_passages_form(tmp_path):
    """#140: when the first half's run is a passage, the second half (in its own run) is a place of the passage's form;
    a second half counts toward no passage on its own."""
    runs = [{'text': 'qianyan zhibing heyao pusa jingdian nangajuk-'}, {'text': 'wama is a word.'}]
    places, _ = langcands.page_places(1, plpages.Pages(langpdf.build(str(tmp_path / 'p.pdf'), runs)).pages[0].chars)
    by = {(p['mcid'], p['text']): p for p in places}
    first = next(p for p in places if p['mcid'] == 0)
    assert (
        first['class'][0] == 'passage'
        and by[(1, 'wama')]['form'] == first['form']
        and by[(1, 'wama')]['class'] == first['class']
    )


def _two_pages(tmp_path, first_runs, second_runs):
    import pikepdf

    a = langpdf.build(str(tmp_path / 'p1.pdf'), first_runs)
    b = langpdf.build(str(tmp_path / 'p2.pdf'), second_runs)
    out = tmp_path / 'book.pdf'
    with pikepdf.open(a) as pa, pikepdf.open(b) as pb:
        pa.pages.extend(pb.pages)
        pa.save(out)
    return str(out)


def test_a_word_the_book_prints_whole_stays_a_candidate_when_broken(tmp_path):
    """#140, the printed-whole check: "bum-" / "bye" at a line end on page 2 would be taken for English (both halves
    are English words), but page 1 prints "bumbye" whole, so both halves stay places of the form "bumbye". Without page
    1 they are no candidate. page_places reports what it removed through `removed`, and keeps what `keep` names."""
    broken = [{'text': 'The word bum-'}, {'text': 'bye here.'}]
    src = _two_pages(tmp_path, [{'text': 'He said bumbye we go.'}], broken)
    c = langcands.book(plpages.Pages(src))
    got = sorted((p['page'], p['text']) for p in c['places'] if p['form'] == 'bumbye')
    assert got == [(1, 'bumbye'), (2, 'bum'), (2, 'bye')], c['places']
    alone = langcands.book(plpages.Pages(langpdf.build(str(tmp_path / 'b.pdf'), broken)))
    assert not any(p['form'] == 'bumbye' for p in alone['places'])
    chars = plpages.Pages(src).pages[1].chars
    rm = []
    places, words = langcands.page_places(2, chars, removed=rm)
    assert rm == ['bumbye'] and not places and words  # the return shape is unchanged
    kept, _ = langcands.page_places(2, chars, keep={'bumbye'})
    assert [p['form'] for p in kept] == ['bumbye', 'bumbye']


def test_whole_spellings_skip_line_end_breaks_and_count_urls():
    ws = langcands.whole_spellings({'1': ['He', 'said', 'bumbye,', 'www.smalltown.com', 'bum-', 'O‘ahu']})
    assert {'bumbye', 'smalltown', 'o‘ahu', 'he'} <= ws and 'bum' not in ws


def test_cjk_document_reverse_direction(tmp_path):
    """In a Chinese, Japanese or Korean document, Latin-script words are candidates even when English ('latin'), and
    CJK text in the document's own language is not."""
    runs = [{'text': 'see the house here'}, {'font': 'F3', 'text': 'mappō'}]
    src = langpdf.build(str(tmp_path / 'z.pdf'), runs, doc_lang='zh')
    chars = plpages.Pages(src).pages[0].chars
    zh, _ = langcands.page_places(1, chars, doc_lang='zh')
    en, _ = langcands.page_places(1, chars, doc_lang='en')
    assert any('latin' in p['class'] and p['text'] == 'see the house here' for p in zh)
    assert not any('latin' in p['class'] for p in en)
    assert any(p['text'] == 'mappō' for p in zh) and any(p['text'] == 'mappō' for p in en)


def test_spoken_text_finds_what_ocr_hid(tmp_path):
    """review 02, M5: on a scanned page the OCR lost the marks (ʻāina → aina, Māui → Maui); the readings (OCR-word forms,
    or a page reading paired word by word) decide the class, and the place stays on the OCR characters."""
    runs = [{'text': 'The aina was'}, {'text': 'good on Maui here'}]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs)
    chars = plpages.Pages(src).pages[0].chars
    plain, _ = langcands.page_places(1, chars)
    assert not any(p['form'] in ('ʻāina', 'āina') for p in plain)
    by_form, _ = langcands.page_places(1, chars, spoken={'forms': {'aina': 'ʻāina'}})
    p = next(p for p in by_form if p['text'] == 'aina')
    # the OCR text has no mark for the ʻokina, so apply.py writes the word without it
    assert p['form'] == 'āina' and 'hawaiian' in p['class'] and (p['mcid'], p['first'], p['last']) == (0, 4, 7)
    by_page, words = langcands.page_places(1, chars, spoken={'reading': 'The ʻāina was good on Māui here'})
    assert {p['form'] for p in by_page} >= {'ʻāina'} and any('ʻāina' in w for w in words)


def test_title_growth_takes_the_whole_italic_title(tmp_path):
    """review 06, M4: a romanized title is one place, capitalized and short words included; an English title around a
    foreign word is not swallowed."""
    runs = [
        {'font': 'F6', 'text': 'Nihon koten bungaku taikei'},
        {'text': 'See the'},
        {'font': 'F6', 'text': 'Annals of mappoji Buddhism'},
    ]
    src = langpdf.build(str(tmp_path / 't.pdf'), runs)
    chars = plpages.Pages(src).pages[0].chars
    off = {p['form'] for p in langcands.page_places(1, chars)[0]}
    on = {p['form'] for p in langcands.page_places(1, chars, grow=True)[0]}
    assert 'koten bungaku taikei' in off and 'Nihon koten bungaku taikei' in on
    assert 'mappoji' in on and not any('Annals' in f for f in on)


def test_title_growth_leaves_common_english_words_out(tmp_path):
    """review 08, M6: a common English word with a romanized shape (King, China) or an English name of a people (Japanese)
    never joins a title through the shape exception; a rarer one (Nihon, Kamakura) still does. Synthetic lines."""
    runs = [
        {'font': 'F6', 'text': 'King Kujaku myoo'},
        {'text': 'and'},
        {'font': 'F6', 'text': 'Kamakura bukkyo'},
        {'text': 'in'},
        {'font': 'F6', 'text': 'Konjaku monogatarishu Japanese'},
    ]
    src = langpdf.build(str(tmp_path / 'c.pdf'), runs)
    on = {p['form'] for p in langcands.page_places(1, plpages.Pages(src).pages[0].chars, grow=True)[0]}
    assert 'Kamakura bukkyo' in on and not any('King' in f or 'Japanese' in f for f in on)
    assert (
        langcands.common_romanized('China')
        and langcands.common_romanized('Kongō') is False
        and langcands.common_romanized('Japanese')
    )
    assert (
        not langcands.common_romanized('Hō')
        and not langcands.common_romanized('Tang')
        and not langcands.common_romanized('Song')
    )  # review 10, L4


def test_shin_joins_a_title_but_not_english_beyond_it(tmp_path):
    """Proposal 20 (b): "shin" is off data/english-common-romanized.txt, so the Japanese title prefix 新 grows with its
    title ("Shin kokin wakashu", italic); "Shin" followed by an English word stays out ("Shin splints"). F6: oblique."""

    def places(name, text):
        src = langpdf.build(
            str(tmp_path / name),
            [
                {
                    'body': [
                        '/F1 11 Tf ' + langpdf.show('F1', 'See the anthology '),
                        '/F6 11 Tf ' + langpdf.show('F6', text),
                        '/F1 11 Tf ' + langpdf.show('F1', ' for more.'),
                    ]
                }
            ],
        )
        return [
            (p['form'], p['text'])
            for p in langcands.book(plpages.Pages(src), doc_lang='en', grow=True)['places']
            if p['class'] != ['italic_english']
        ]  # an italic English-list word's own place (#176 item 7 c) left out

    assert not langcands.common_romanized('Shin') and langcands.common_romanized('King')
    assert places('a.pdf', 'Shin kokin wakashu') == [('Shin kokin wakashu', 'Shin kokin wakashu')]
    assert places('b.pdf', 'Shin splints, kokin wakashu') == [('kokin wakashu', 'kokin wakashu')]


def test_capital_second_half_joined_and_inline_hyphen_marked(tmp_path):
    """#220 part C: a line-end hyphen before a capital ("d’Extrême-" / "Asie") joins at a real line end with its hyphen
    kept, when the book prints that spelling inside a line (caps); without caps each half stays a word, as before; a
    hyphen with its next word on the same line ("maka- ma") is marked hy_end False, one at a line end hy_end True."""
    runs = [{'text': "Cahiers d'Extrême-"}, {'text': 'Asie and the affix maka- ma here.'}]
    chars = plpages.Pages(langpdf.build(str(tmp_path / 'c.pdf'), runs)).pages[0].chars
    info = {}
    plain, _ = langcands.page_places(1, chars, info=info)
    assert not any(p['form'].endswith('-Asie') for p in plain)
    assert info['caps'] == {"d'extrême-asie"}
    places, _ = langcands.page_places(1, chars, caps={"d'extrême-asie"})
    forms = {p['form'] for p in places}
    assert any(f.endswith("d'Extrême-Asie") for f in forms), forms
    first = next(p for p in places if p['mcid'] == 0)
    assert first['hy_end'] is True
    mk = next(p for p in places if p['text'] == 'maka')
    assert mk['hy_end'] is False


def test_capital_join_only_for_a_spelling_printed_whole(tmp_path):
    """#220 part C (book()): "d'Extrême-" / "Asie" joins because the book also prints "d'Extrême-Asie" inside a line;
    "Tala-" / "Tal." (a two-column list read across) is printed whole nowhere, so it stays two words, as before #220."""
    runs = [
        {'text': "Annales de l'École française d'Extrême-"},
        {'text': 'Asie and Farmers Tala-'},
        {'text': "Tal. lany and again the Cahiers d'Extrême-Asie here."},
    ]
    res = langcands.book(plpages.Pages(langpdf.build(str(tmp_path / 'b.pdf'), runs)), doc_lang='en')
    forms = [p['form'] for p in res['places']]
    assert "l'École française d'Extrême-Asie" in forms and "d'Extrême-Asie" in forms, forms  # both halves: one form
    assert not any('Tala-Tal' in f for f in forms), forms


def test_capital_join_in_a_passage_writes_its_second_half_once(tmp_path):
    """#220 part C: a passage (a run most of whose words are candidates) holding "Société-" / "Générale" on two lines of
    one run writes the joined word once in its form, never "Société-Générale Générale"."""
    from langpdf import show

    body = [show('F1', 'élève théâtre préféré écoutée Société-'), 'T*', show('F1', 'Générale déjà répété bientôt')]
    chars = plpages.Pages(langpdf.build(str(tmp_path / 's.pdf'), [{'body': body}])).pages[0].chars
    places, _ = langcands.page_places(1, chars, caps={'société-générale'})
    pas = [p for p in places if 'passage' in p['class']]
    assert (
        pas
        and 'Société-Générale' in pas[0]['form']
        and 'Générale Générale' not in pas[0]['form']
        and pas[0]['form'].count('Générale') == 1
    ), [p['form'] for p in places]


def test_lowercase_and_continuation_joins_in_a_passage_write_the_word_once(tmp_path):
    """#220 (Decision 2): a passage holding "kalé-" / "mània" (a line-end join) writes "kalémània" once, never twice; so
    does the continuation rule's join ("kalé-" touched by "mània" drawn later, on when `extra` names it). The form
    written before the fix is kept as `form_was` on that passage only, for saved decisions made by its old key."""
    from langpdf import show

    body = [show('F1', 'élève théâtre préféré écoutée kalé-'), 'T*', show('F1', 'mània déjà répété bientôt')]
    places, _ = langcands.page_places(
        1, plpages.Pages(langpdf.build(str(tmp_path / 'l.pdf'), [{'body': body}])).pages[0].chars
    )
    assert [(p['form'], p['form_was']) for p in places] == [
        (
            'élève théâtre préféré écoutée kalémània déjà répété bientôt',
            'élève théâtre préféré écoutée kalémània kalémània déjà répété bientôt',
        )
    ]
    m = (
        plpages.Pages(langpdf.build(str(tmp_path / 'm.pdf'), [{'body': [show('F1', 'élève théâtre préféré kalé-')]}]))
        .pages[0]
        .chars
    )
    x1 = round([c for c in m if c['text'] == '-'][-1]['x1'], 2)
    body = [
        show('F1', 'élève théâtre préféré kalé-'),
        'T*',
        show('F1', 'déjà répété bientôt écoutée'),
        f'1 0 0 1 {x1} 740 Tm',
        show('F1', 'mània'),
    ]
    chars = plpages.Pages(langpdf.build(str(tmp_path / 'c.pdf'), [{'body': body}])).pages[0].chars
    places, _ = langcands.page_places(1, chars, extra=('continuation',))
    assert [(p['form'], p['form_was']) for p in places] == [
        (
            'élève théâtre préféré kalé-mània déjà répété bientôt écoutée',
            'élève théâtre préféré kalé-mània déjà répété bientôt écoutée mània',
        )
    ]
    places, _ = langcands.page_places(1, chars)  # the rule off: no join, nothing written twice, no form_was
    assert [(p['form'], 'form_was' in p) for p in places] == [
        ('élève théâtre préféré kalé déjà répété bientôt écoutée mània', False)
    ]


def test_a_hyphen_touched_by_its_continuation_stays_a_line_end_half(tmp_path):
    """#220 part C: "Sigalé-" whose continuation "galé" touches the hyphen but is drawn later in content order (the next
    word in order, "appeared", is on the same line) is still a piece of a word (hy_end True, as a line-end half); a cited
    affix "säko-" with a space after it is not (hy_end False)."""
    m = plpages.Pages(langpdf.build_lines(str(tmp_path / 'm.pdf'), [[{'text': 'Sigalé-'}]])).pages[0].chars
    x1 = max(c['x1'] for c in m)
    src = langpdf.build_lines(
        str(tmp_path / 't.pdf'),
        [
            [
                {'text': 'Sigalé-'},
                {'text': 'appeared and the affix säko- ma here', 'xy': (x1 + 60, 740)},
                {'text': 'galé', 'xy': (x1, 740)},
            ]
        ],
    )
    places, _ = langcands.page_places(1, plpages.Pages(src).pages[0].chars)
    by = {p['form']: p.get('hy_end') for p in places}
    assert by.get('Sigalé') is True and by.get('säko') is False, by
