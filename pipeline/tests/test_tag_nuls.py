"""test_tag_nuls.py: the NUL characters at the end of a tag's text (lib/tagnuls.py): only those go, whatever the string's encoding, and a link's
alt text that is to go still goes. Made-up pages, no model.

    python -m pytest tests/test_tag_nuls.py -q
"""

import pikepdf
import pytest

import hyphenpdf
from lib import tagnuls
from test_hyphens import apply_verify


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
