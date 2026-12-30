"""test_tag_nuls.py: the NUL characters at the end of a tag's text (lib/tagnuls.py): only those go, whatever the string's encoding, and a link's
alt text that is to go still goes. Made-up pages, no model.

    python -m pytest tests/test_tag_nuls.py -q
"""

import pikepdf
import pytest

import hyphenpdf
from lib import tagnuls
from test_band_whole_lines import report
from test_hyphens import apply_verify
from test_link_names import page
from test_linknames import contents


N = pikepdf.Name


def utf16(text: str) -> bytes:
    return b'\xfe\xff' + text.encode('utf-16-be')


@pytest.mark.parametrize(
    'raw, left',
    [
        (b'figure 1.1\0', b'figure 1.1'),
        (b'62\0\0\0', b'62'),
        (b'figure 2.1 \0', b'figure 2.1 '),  # the space before it stays
        (b',62.\0', b',62.'),
        (b'a\0b\0', b'a\0b'),  # one inside stays
        (b'caf\xe9 \x90\0', b'caf\xe9 \x90'),  # PDFDocEncoding: é and a curly quote
        (b'\x9f\0', b'\x9f'),  # a byte the encoding gives no character stays that byte
        (utf16('Dictée\0'), utf16('Dictée')),
        (utf16('ʻokina \0\0'), utf16('ʻokina ')),
        (utf16('漢字\0'), utf16('漢字')),
        (utf16('Ā\0'), utf16('Ā')),  # U+0100: its own last byte is zero
        (utf16('一\0'), utf16('一')),  # U+4E00
        (utf16('a\0b\0'), utf16('a\0b')),
        (utf16('\U00020000\0'), utf16('\U00020000')),
        (b'\xff\xfe' + 'Aé\0'.encode('utf-16-le'), b'\xff\xfe' + 'Aé'.encode('utf-16-le')),
        (b'\xef\xbb\xbf' + 'Ā\0'.encode(), b'\xef\xbb\xbf' + 'Ā'.encode()),
        (b'\0', b''),
    ],
)
def test_only_the_nuls_at_the_end_go(raw, left):
    was = pikepdf.String(raw)
    now = tagnuls.without_end_nuls(was)
    assert bytes(now) == left and str(now) == str(was).rstrip('\0')
    assert tagnuls.without_end_nuls(now) is None


@pytest.mark.parametrize(
    'raw', [b'', b'62', b'end ', b'a\0b', b'\0a', utf16(''), utf16('Ā'), utf16('一'), utf16('Plain'), utf16('a\0b')]
)
def test_other_strings_are_left_alone(raw):
    assert tagnuls.without_end_nuls(pikepdf.String(raw)) is None


def test_the_four_texts_of_a_tag_and_no_other_entry():
    text = pikepdf.String('x\0')
    tag = pikepdf.Dictionary(Alt=text, ActualText=text, E=text, T=text, ID=text, Lang=text, S=pikepdf.Name.Span)
    assert tagnuls.clean([tag, pikepdf.Dictionary(S=pikepdf.Name.P, Alt=pikepdf.Name.x)]) == 4
    assert {k: str(v) for k, v in tag.items()} == {
        **dict.fromkeys(('/Alt', '/ActualText', '/E', '/T'), 'x'),
        **dict.fromkeys(('/ID', '/Lang'), 'x\0'),
        '/S': '/Span',
    }
    assert tagnuls.clean([tag]) == 0


def finished(path) -> dict[str, tuple]:
    """{the /ID given to a tag: its four texts} of the finished PDF."""
    with pikepdf.open(path) as pdf:
        return {
            str(o.ID): tuple(str(o[k]) if k in o else None for k in tagnuls.KEYS)
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and '/S' in o and '/ID' in o
        }


def test_the_finished_pdf_has_none(tmp_path):
    pieces = [
        {'text': 'See 12', 'child': {'S': 'Link', 'ID': 'kept', 'Alt': 'figure 1.1 \0'}},
        'NL',
        {'text': 'Map of the World', 'child': {'S': 'Link', 'ID': 'goes', 'Alt': '1\0'}},
        'NL',
        {'text': 'The Memoirs', 'child': {'S': 'P', 'ID': 'said', 'ActualText': 'The Memoirs \0', 'T': 'Dictée ʻo\0'}},
        'NL',
        {'text': 'UH', 'child': {'ID': 'short', 'E': 'University\0 of Hawaii\0'}},
    ]
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), pieces)
    assert finished(src)['goes'][0] == '1\0'
    out, log, _ver = apply_verify(tmp_path, src)
    assert finished(out) == {
        'kept': ('figure 1.1 ', None, None, None),
        'goes': (
            None,
            None,
            None,
            None,
        ),  # a number that said less than the printed words: taken away, as without the NUL
        'said': (None, 'The Memoirs ', None, 'Dictée ʻo'),
        'short': (None, None, 'University\0 of Hawaii', None),
    }
    assert (
        log['applied']["tag text: the publisher's NUL character at its end removed"] == 4
    )  # not the one that went whole
    again = tmp_path / 'again'
    again.mkdir()
    twice, log, _ver = apply_verify(again, out)
    assert finished(twice) == finished(out)
    assert not any('NUL' in line for line in log['applied'])


@pytest.mark.parametrize(
    'digest, seen',
    [
        ('A map\\x00', 'A map'),  # audit.py writes the NUL as four characters
        ('A map\\x00\\x00', 'A map'),
        ('A map\0', 'A map'),
        ('A\\x00 map', 'A\\x00 map'),  # one inside stays
        ('A map', 'A map'),
        ('\\x00', ''),
        ('', ''),
        (None, None),
    ],
)
def test_a_person_is_shown_the_text_without_the_nuls_at_its_end(digest, seen):
    assert tagnuls.shown(digest) == seen


def test_the_report_shows_the_old_alt_text_without_them(tmp_path):
    figures = [{'obj': '5 0', 'page': 1, 'alt': 'Old map\\x00'}, {'obj': '6 0', 'page': 2, 'alt': 'Kept chart\\x00'}]
    order = {'alt': [{'obj': '5 0', 'alt': 'A map of the harbour'}]}
    text, _record = report(tmp_path, [], {'ok': {'alt': ['5 0']}}, order=order, digest={'figures': figures})
    assert '| Old map | A map of the harbour |' in text and '| Kept chart |' in text and '\\x00' not in text


def texts_of_tags(pdf):
    return [
        str(o[k])
        for o in pdf.objects
        if isinstance(o, pikepdf.Dictionary) and '/S' in o
        for k in tagnuls.KEYS
        if k in o
    ]


def link_of(tmp_path, link, change=None, **kw):
    """(the link's description, its alt text) after a run on a PDF edited by hand, which keeps the descriptions it has."""
    says, log = contents(tmp_path, [link], change=change, role='handedit', **kw)
    with pikepdf.open(tmp_path / 'out.pdf') as pdf:
        (alt,) = [
            str(o.Alt)
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and o.get('/S') == N.Link and '/Alt' in o
        ]
        assert not any('\0' in text for text in texts_of_tags(pdf))
    return says[0], alt, log


def away(pdf):
    pdf.pages[0].Annots[0].Rect = [300, 20, 320, 40]  # no printed words near it


def test_a_link_named_by_its_description_gets_no_nul(tmp_path):
    """The name is written after the publisher's texts were cleaned."""
    link = {'over': [3], 'into': (2,), 'to': page(3), 'says': 'The third chapter\0'}
    _says, alt, log = link_of(tmp_path, link, away, parents={'Q': {'S': 'P'}, 'R': {'S': 'P'}}, wo={'alt': []})
    assert alt == 'The third chapter' and log['links_named'][0]['name'] == alt


def test_a_name_from_a_contents_entry_goes_into_both_places(tmp_path):
    """The alt text was made from the description, which still ends with the NUL: they count as equal."""
    link = {'over': [3], 'into': (2,), 'to': page(3), 'says': 'The third chapter\0'}
    says, alt, log = link_of(tmp_path, link, away)
    assert says == alt == 'The Letters, page 3' == log['links_named'][0]['name']


def test_a_name_kept_from_the_edited_pdf_loses_its_nul_in_the_tag(tmp_path):
    link = {'over': [3], 'into': (2,), 'to': page(3), 'says': 'Read the letters\0', 'alt': 'Read the letters\0'}
    says, alt, log = link_of(tmp_path, link)
    assert says.rstrip('\0') == alt == 'Read the letters' and 'links_by_entry' not in log
