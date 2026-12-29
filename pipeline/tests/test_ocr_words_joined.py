"""test_ocr_words_joined.py: verify.py lists the words that a rewrite of the OCR text joined or split (#224, lib/wordgaps.py). Its text check
compares the characters, and where a text layer parts its words by moving the pen, no character says that two words ran together.

Made-up words on a made-up page. No model, nothing sent.

    python -m pytest tests/test_ocr_words_joined.py -q
"""

import json, os, sys
import pikepdf, pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from lib import glance as G, plainwhy, topics, wordgaps  # noqa: E402
from test_ocr_corrections import run  # noqa: E402
from test_ocr_hidden_font import line, page  # noqa: E402

LOI = [['loi,', 'loʻi,']]


@pytest.mark.parametrize(
    'before, after, pairs, said, want',
    [
        ('hele i loi, nui', 'hele i loʻi, nui', LOI, (), []),
        ('hele i loi, nui', 'heleiloʻi,nui', LOI, (), [['hele i loi, nui', 'heleiloʻi,nui']]),
        ('ka Iepo nui', 'ka le po nui', [['Ie', 'le']], (), [['Iepo', 'le po']]),
        (
            'hele i loi, nui',
            'helei loi, nui',
            LOI,
            (),
            [],
        ),  # not at a rewritten place: another step's work, such as a hyphen joined
        ('ka makani', 'ka ma kani', [['makani', 'ma kani']], (), []),  # the change itself brings the space
        ('ka makani nui', 'ka nui', [['makani', '']], (), []),  # or takes the whole text away
        (
            'ka pail nui',
            'ka hou pali nui',
            [['ka', 'ka hou'], ['pail', 'pali']],
            (),
            [],
        ),  # a person's word added after one that didn't change, beside another change
        ('ka hou pail nui', 'ka pali nui', [['ka hou', 'ka'], ['pail', 'pali']], (), []),  # or taken out
        (
            'ka pail nui',
            'ka pa li nui',
            [['nui', 'nui hou'], ['pail', 'pali']],
            (),
            [['pail', 'pa li']],
        ),  # one added somewhere else explains nothing here
        (
            "H A W A I 'I nui",
            'HAWAIʻI nui',
            [["HAWAI'", 'HAWAIʻ']],
            [["HAWAI'I", 'HAWAIʻI']],
            [],
        ),  # a spaced heading the OCR step took as one word, now read as one
        (
            "H A W A I 'I nui",
            'HAWAIʻInui',
            [["HAWAI'", 'HAWAIʻ']],
            [["HAWAI'I", 'HAWAIʻI']],
            [["H A W A I 'I nui", 'HAWAIʻInui']],
        ),
        ('a 0 ko', 'ao ko', [['0', 'o']], [['0', 'o']], [['a 0', 'ao']]),
    ],
)
def test_which_places_are_listed(before, after, pairs, said, want):
    assert wordgaps.changed(before.split(), after.split(), pairs, said) == want


def finished(tmp_path, body, text):
    src = page(tmp_path / 'src.pdf', body)
    wo = tmp_path / 'wo.json'
    out = str(tmp_path / 'out.pdf')
    wo.write_text(json.dumps({'page_readings': [{'page': 1, 'text': text}]}))
    run('apply.py', src, str(wo), out)
    return src, out


def verified(src, out):
    run('verify.py', src, out)
    return json.load(open(out + '.verify.json'))


def test_verify_lists_words_that_ran_together_although_every_character_is_right(tmp_path):
    src, out = finished(tmp_path, line('[(hele) -371 (i) -371 (loi,) -371 (nui)] TJ'), 'hele i loʻi, nui')
    assert 'ocr_words_joined_or_split' not in verified(src, out)
    with pikepdf.open(
        out, allow_overwriting_input=True
    ) as p:  # the same text with the moves between its words taken out
        ins = [
            (
                [
                    pikepdf.Array(
                        [
                            0 if isinstance(x, (int, float)) or not isinstance(x, pikepdf.String) else x
                            for x in i.operands[0]
                        ]
                    )
                ],
                i.operator,
            )
            if str(i.operator) == 'TJ'
            else i
            for i in pikepdf.parse_content_stream(p.pages[0])
        ]
        p.pages[0].Contents = p.make_stream(pikepdf.unparse_content_stream(ins))
        p.save(out)
    v = verified(src, out)
    (r,) = v['ocr_words_joined_or_split']
    assert (
        v['text_pages_changed'] == []
        and r['page'] == 1
        and any('loʻi' in b and len(b.split()) < len(a.split()) for a, b in r['words'])
    ), r


WIDE = '8 Tc ({}) Tj 0 Tc 60 0 Td (nui loa) Tj'


@pytest.mark.parametrize(
    'ocr, was, text, logged, listed',
    [
        ('The', 'T h e', 'T h o', ['T h e', 'Tho'], None),  # typed as the box shows it: one word, set letter by letter
        ('The', 'T h e', 'Tho', ['T h e', 'Tho'], None),
        (
            'The',
            'T h e',
            'T ho',
            ['T h e', 'T ho'],
            ['T h e', 'Tho'],
        ),  # typed as two words, read as one: a person looks
        ('ia', 'i a', 'i o', ['i a', 'i o'], None),  # two letters can be two words: logged as typed
    ],
    ids=['spaced', 'closed', 'two words', 'two letters'],
)
def test_a_word_set_letter_by_letter_is_not_listed_as_words_run_together(tmp_path, ocr, was, text, logged, listed):
    """268r F2."""
    from test_ocr_corrections import corrected

    page(tmp_path / 'src.pdf', line(WIDE.format(ocr)))
    _src, _out, log, v = corrected(tmp_path, text=f'{text} nui loa', base=f'{was} nui loa')
    (r,) = log['ocr_corrections']['pages']
    assert (
        r['changes'] == [logged]
        and v['text_pages_changed'] == []
        and [x['words'] for x in v.get('ocr_words_joined_or_split') or []] == ([[listed]] if listed else [])
    )


def test_the_row_has_its_words_on_the_report_page():
    name = 'OCR words: none joined or split by a rewrite'
    assert (
        G.FAIL_LABEL[name] == 'OCR words joined or split'
        and topics.CHECK_ROWS[name] == 'OCR and Text'
        and name not in dict(G.SAFETY)
    )
    assert any(name.startswith(k) for ks, _t in plainwhy.DO for k in ks)
