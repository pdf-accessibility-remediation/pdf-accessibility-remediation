"""test_language_crossing.py (#227): a language place the PDF draws in two text objects is tagged with one Span over its
pieces, and an English month name after a title in another language stays out of its tag. Synthetic PDFs only.

    python -m pytest tests/test_language_crossing.py -q
"""

import json, os, sys

import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from test_lang_actualtext_split import _apply_verify, _locate, _part, _run, _read_json  # noqa: E402
from lib import langtag  # noqa: E402


def spans(pdf_path, lang):
    """Each Span of that language: the MCIDs it holds, in order."""
    with pikepdf.open(pdf_path) as pdf:
        return [
            [int(k) for k in o.K]
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and str(o.get('/S', '')) == '/Span' and str(o.get('/Lang', '')) == lang
        ]


def good(v):
    assert v['pixel_pages_differing'] == [] and v['text_pages_changed'] == []
    assert v['index']['dangling'] == 0 and v['language']['all_match'], v['language']


TWO = [
    {
        'lang': 'en-US',
        'outside': True,
        'body': ['(See Ka pono ) Tj', 'ET', 'BT /F1 11 Tf 300 740 Td', '(kahiko mau and dharma.) Tj'],
    }
]


def test_one_span_over_both_pieces_in_order(tmp_path):
    src = langpdf.build(str(tmp_path / 's.pdf'), TWO, 'en')
    a, b = _locate(src, 0, 'Ka pono kahiko mau')
    c, d = _locate(src, 0, 'dharma')
    _, out, log, v = _apply_verify(tmp_path, TWO, [_part(1, 0, a, b, 'haw'), _part(1, 0, c, d, 'sa-Latn')])
    lp = log['language_parts']
    assert lp['split'] == 2 and not lp['refused'], lp
    one = next(s for s in lp['spans'] if s['lang'] == 'haw')
    assert one['text'] == 'Ka pono kahiko mau' and len(one['mcids']) == 2
    assert spans(out, 'haw') == [one['mcids']]  # one Span, not one for each piece
    assert len(spans(out, 'sa-Latn')) == 1
    good(v)


def test_three_text_objects(tmp_path):
    runs = [
        {
            'outside': True,
            'body': [
                '(Title: Kagawa ) Tj',
                'ET',
                'BT /F1 11 Tf 200 740 Td',
                '(shiki ) Tj',
                'ET',
                'BT /F1 11 Tf 300 740 Td',
                '(kumiai, 1933) Tj',
            ],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    a, b = _locate(src, 0, 'Kagawa shiki kumiai')
    _, out, log, v = _apply_verify(tmp_path, runs, [_part(1, 0, a, b, 'ja-Latn')])
    assert [len(x) for x in spans(out, 'ja-Latn')] == [3] and not log['language_parts']['refused']
    good(v)


def test_a_settled_code_is_cut_and_one_in_question_waits(tmp_path):
    """The same place, its language contradicted by its explanation: it waits for a person; decided by one, it is tagged."""
    src = langpdf.build(str(tmp_path / 's.pdf'), TWO, 'en')
    a, b = _locate(src, 0, 'Ka pono kahiko mau')
    form = {
        'form': 'Ka pono kahiko mau',
        'key': 'k0',
        'group': 'unknown',
        'class': ['unknown'],
        'lang': 'aly',
        'confidence': 'high',
        'evidence': 'Anindilyakwa words',
        'tag': True,
    }
    other = {
        **form,
        'form': 'Ka lei',
        'key': 'k1',
    }  # 115c: a code is questioned from 2 word forms; this one has no place here
    for n, (extra, want) in enumerate(
        (({}, {'the language code is in question': 1}), ({'lang': 'aoi', 'decided': 'changed'}, {}))
    ):
        out = str(tmp_path / f'o{n}.pdf')
        wo = tmp_path / f'w{n}.json'
        wo.write_text(
            json.dumps(
                {'language_parts': {'version': 2, 'forms': [{**form, **extra}, other], 'parts': [[1, 0, a, b, 0]]}}
            ),
            encoding='utf-8',
        )
        _run('apply.py', src, wo, out)
        _run('verify.py', src, out)
        lp = _read_json(out + '.log.json')['language_parts']
        assert dict(lp['refused']) == want, lp
        assert len(spans(out, 'aoi')) == n and not spans(out, 'aly')
        good(_read_json(out + '.verify.json'))


@pytest.mark.parametrize(
    'text, lang, kept',
    [
        ('Kagawa shiki kumiai," October', 'ja-Latn', 'Kagawa shiki kumiai'),
        ('Kagawa shiki kumiai,” December', 'ja-Latn', 'Kagawa shiki kumiai'),
        ('Ka nupepa o Maui, July', 'haw', 'Ka nupepa o Maui'),
        ('Le journal, Octobre', 'fr', None),  # a foreign month name keeps its tag
        ('Paris, 5 octobre', 'fr', None),
        ('Zeitung, November', 'de', None),  # German spells this month the same way
        ('Berita, September', 'id', None),
        ('Acta, October', 'la', None),
        ('Ka lei, May', 'haw', None),  # ordinary words, left out of the rule
        ('Ka lei, March', 'haw', None),
        ('Kagawa june', 'ja-Latn', None),  # not the exact spelling
        ('Tanaka June', 'ja-Latn', None),  # no comma or closing quote before it: a name
        ('June no hana', 'ja-Latn', None),  # not at the end
        ('October', 'ja-Latn', None),  # nothing would be left
        ('Title, October', 'en', None),
    ],
)
def test_where_a_passage_ends_before_an_english_month(text, lang, kept):
    n = langtag.english_month_end(text, lang)
    assert (None if n is None else text[:n]) == kept


def test_the_month_stays_out_of_the_tag(tmp_path):
    runs = [
        {
            'lang': 'en-US',
            'outside': True,
            'body': ['(148. "Kagawa ) Tj', 'ET', 'BT /F1 11 Tf 300 740 Td', '(shiki kumiai," October 3, 1932) Tj'],
        }
    ]
    src = langpdf.build(str(tmp_path / 's.pdf'), runs, 'en')
    a, b = _locate(src, 0, 'Kagawa shiki kumiai," October')
    _, out, log, v = _apply_verify(tmp_path, runs, [_part(1, 0, a, b, 'ja-Latn')])
    lp = log['language_parts']
    assert lp['spans'][0]['text'] == 'Kagawa shiki kumiai' and lp['month_ends'][0]['left_out'] == '," October'
    assert len(spans(out, 'ja-Latn')) == 1
    good(v)
