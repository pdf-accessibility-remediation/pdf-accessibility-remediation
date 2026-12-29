"""#227 (08a): the digest says how each heading and each line that looks like one is printed (font, italics, capitals), so the AI can tell two ranks of
one size apart (lib/printedlook.py). The made-up books go through audit.py. No book content; nothing is sent anywhere.

    python -m pytest tests/test_printedlook.py -q
"""

import copy, os, sys
import pikepdf, pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import morepasses, printedlook as L  # noqa: E402
from test_topheads import audit, body, made  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT = os.path.join(os.path.dirname(HERE), 'prompts', 'workorder_v20.md')


@pytest.mark.parametrize(
    'name, font, italic',
    [
        ('ABCDEF+PalatinoLTStd-BoldItalic', 'PalatinoLTStd-BoldItalic', True),
        ('PalatinoLTStd-Bold', 'PalatinoLTStd-Bold', False),
        ('MinionPro-It', 'MinionPro-It', True),
        ('XVFMQQ+ABCDEF+MinionPro-BoldIt', 'MinionPro-BoldIt', True),
        ('Futura-MediumItDisp', 'Futura-MediumItDisp', True),
        ('Helvetica-Oblique', 'Helvetica-Oblique', True),
        ('SERIF-OBLIQUE', 'SERIF-OBLIQUE', True),
        ('SERIF-BOLDITAL', 'SERIF-BOLDITAL', True),
        ('Serif-bolditalic', 'Serif-bolditalic', True),
        ('SANS-DIGITAL', 'SANS-DIGITAL', False),
        ('Sans-CapitalBold', 'Sans-CapitalBold', False),
        ('DejaVuSerif,Bold', 'DejaVuSerif,Bold', False),
        ('DigitalSans-Bold', 'DigitalSans-Bold', False),
        ('ITCGaramond-ITC', 'ITCGaramond-ITC', False),
        ('', None, False),
        (None, None, False),
    ],
)
def test_a_fonts_name_and_its_italics(name, font, italic):
    assert (L.font(name), L.is_italic(name)) == (font, italic)


@pytest.mark.parametrize(
    'text, share',
    [
        ('CHAPTER ONE', 1.0),
        ('Chapter One', 0.0),
        ('NASA Missions', 0.33),
        ('PART I', 1.0),
        ('A Short History', 0.0),
        ('I', 1.0),
        ('A', 1.0),
        ('ʻĀINA', 1.0),
        ('1902', 0.0),
        ('', 0.0),
        (None, 0.0),
        ('第一章', 0.0),
        ('USES OF Abutilon', 0.43),
    ],
)
def test_the_share_in_capitals(text, share):
    assert L.caps(text) == share


def test_the_look_of_a_line():
    cs = [{'text': t, 'fontname': 'AAAAAA+Serif-Bold'} for t in 'Uses of '] + [
        {'text': t, 'fontname': 'BBBBBB+Serif-BoldItalic'} for t in 'koa'
    ]
    assert L.look(cs, 'Uses of koa') == {
        'font': 'Serif-Bold',
        'italic': 0.33,
        'caps': 0.0,
    }  # one italic word in a bold heading
    assert (
        L.look([{'text': ' ', 'fontname': 'Serif'}], '')
        == L.look([], '')
        == {'font': None, 'italic': None, 'caps': None}
    )


def two_ranks(tmp_path, types=None):
    """Four pages, each with a line in 14 pt: bold on PDF 1 and 3, bold italic on PDF 2 and 4."""
    src = made(
        tmp_path,
        [
            [(t, 72, 660, 14)] + body(i)
            for i, t in enumerate(('Problems with Tools', 'Slow Replies', 'Problems with People', 'LOST WORDS'))
        ],
        types,
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        for n, p in enumerate(pdf.pages):
            name = pikepdf.Name('/ABCDEF+Serif-Bold' + ('Italic' if n % 2 else ''))
            f = pdf.make_indirect(
                pikepdf.Dictionary(
                    Type=pikepdf.Name.Font,
                    Subtype=pikepdf.Name.Type1,
                    Encoding=pikepdf.Name.WinAnsiEncoding,
                    BaseFont=name,
                    FirstChar=32,
                    Widths=pikepdf.Array([500] * 95),
                    FontDescriptor=pikepdf.Dictionary(
                        Type=pikepdf.Name.FontDescriptor, FontName=name, Flags=32, Ascent=800, Descent=-200
                    ),
                )
            )
            p.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=f))
        pdf.save(src)
    return src


@pytest.mark.parametrize('tag, key', [('H2', 'headings'), ('P', 'heading_candidates')])
def test_two_ranks_of_one_size_are_told_apart_in_the_digest(tmp_path, tag, key):
    d = audit(tmp_path, two_ranks(tmp_path, {(n, 0): tag for n in range(1, 5)}))['digest.json']
    rows = {r['page']: r for r in d[key] if r['size'] == 14}
    assert len(rows) == 4 and {(r['size'], r['bold']) for r in rows.values()} == {(14.0, 1.0)}  # what the AI had before
    assert [(rows[n]['font'], rows[n]['italic']) for n in range(1, 5)] == [
        ('Serif-Bold', 0.0),
        ('Serif-BoldItalic', 1.0),
    ] * 2 and [rows[n]['caps'] for n in range(1, 5)] == [0.0, 0.0, 0.0, 1.0]
    assert L.FORMAT in d[key + '_format'] and ('headings_format' in d) == bool(d['headings'])


@pytest.mark.parametrize(
    'n, font, end, shown',
    [
        (70, 'Bold', '', True),
        (71, 'Bold', '', True),
        (90, 'Bold', '', True),
        (91, 'Bold', '', False),
        (80, 'Bold', '.', False),
        (80, 'Regular', '', False),
    ],
)
def test_a_bold_line_in_the_size_of_the_text_is_listed_up_to_90_characters(tmp_path, n, font, end, shown):
    """A chapter's subtitle in bold can be longer than 70 characters (15a). A sentence, a longer line and a line that isn't bold stay out."""
    line = (
        'How the Boats of the Island Came Back Late and the Market Was Closed for a Season and Then a Whole Year' * 2
    )[: n - len(end)].replace(' ', '_') + end
    src = made(tmp_path, [[(line, 72, 660, 10)] + body(0), body(1), body(2)])
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pg = pdf.pages[0]
        f = pg.obj.Resources.Font
        key = next(iter(f.keys()))
        data = pg.Contents.read_bytes()
        at = data.index(b'BT')
        f.F9 = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Font,
                Subtype=pikepdf.Name.Type1,
                Encoding=pikepdf.Name.WinAnsiEncoding,
                BaseFont=pikepdf.Name('/Helvetica-' + font if font == 'Bold' else '/Helvetica'),
            )
        )
        end_ = data.index(b'ET', at)
        pg.Contents = pdf.make_stream(data[:at] + data[at:end_].replace(key.encode(), b'/F9') + data[end_:])
        pdf.save(src)
    assert [r['text'] for r in audit(tmp_path, src)['digest.json']['heading_candidates'] if r['page'] == 1] == (
        [line] if shown else []
    )


def test_the_lines_that_look_alike_know_the_same_italics(tmp_path):
    """audit.py had a rule of its own there, which knew "Italic" but not "MinionPro-It"."""
    src = two_ranks(tmp_path)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        for p in list(pdf.pages)[1::2]:
            p.obj.Resources.Font.F1.BaseFont = p.obj.Resources.Font.F1.FontDescriptor.FontName = pikepdf.Name(
                '/ABCDEF+Serif-It'
            )
        pdf.save(src)
    rows = {r['page']: r for r in audit(tmp_path, src)['heading_lines.json']['lines'] if r['size'] == 14}
    assert [rows[n]['italic'] for n in range(1, 5)] == [0.0, 1.0] * 2


def test_an_additional_request_shows_the_look_of_the_headings_around(tmp_path):
    d = audit(tmp_path, two_ranks(tmp_path, {(n, 0): 'H2' for n in range(1, 5)}))['digest.json']
    hs = d['headings']
    x = morepasses.context('headings', hs[1:2], d, d, {'retype': []})
    assert x['headings_format'] == d['headings_format'] and x['headings'][0]['italic'] == 1.0
    assert [(h['font'], h['italic']) for h in x['headings_around']] and {'bold', 'font', 'italic', 'caps'} <= set(
        x['headings_around'][0]
    )
    old = copy.deepcopy(d)
    [h.pop(k) for h in old['headings'] for k in ('font', 'italic', 'caps')]  # a digest made before
    assert set(
        morepasses.context('headings', old['headings'][1:2], old, old, {'retype': []})['headings_around'][0]
    ) == {'level', 'page', 'text', 'size'}
    assert morepasses.sig('headings', hs[0]) == morepasses.sig(
        'headings', old['headings'][0]
    )  # a saved answer still fits


def test_the_prompt_names_every_field():
    with open(PROMPT, encoding='utf-8') as f:
        t = f.read()
    step = next(l for l in t.splitlines() if l.strip().startswith('Tell printed ranks apart'))
    assert all(f'`{k}`' in step for k in ('font', 'italic', 'caps'))
    assert (
        'one level below' in step
        and 'on a scan' in step
        and all(
            f'`{k}`' in next(l for l in t.splitlines() if l.startswith('Each entry of `headings`'))
            for k in ('size', 'bold', 'italic', 'caps', 'font')
        )
    )
