"""test_lineend_matrix.py: the hidden soft-hyphen font (lib/lineendfont.py) in every place it can go wrong. Made-up lines on made-up pages, no book
content, no veraPDF.

    python -m pytest tests/test_lineend_matrix.py -q

- The approval of a page's OCR text: which correction the page has, against the PDF that the approval was given for.
- A finished PDF or a record that was tampered with: verify.py's checks, the page's text and the approval each say so.
- What is written: letter spacing, stretched text, tilted lines, negative sizes, fonts of every kind, forms, corrected words, words that keep
  their hyphen.
"""

import collections
import json
import os
import shutil
import sys
from collections.abc import Callable
from typing import Any

import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import apply_scanhyphens as M  # noqa: E402
from lib import lineendfont, ocrtext, verifyhyphens, verifypages  # noqa: E402
from review import editedocr, ocr, ocrcover  # noqa: E402
from test_scan_hyphens import (  # noqa: E402
    A,
    D,
    FIRST,
    GOOD,
    N,
    ONE_P,
    SECOND,
    SPACED,
    assert_same_page,
    chars,
    inside,
    line,
    marked,
    marks,
    prove,
    same_approval,
    scan,
    truetype,
    type1,
)
from test_scan_hyphens import apply as applied  # noqa: E402
from test_scan_hyphens_e2e import verify  # noqa: E402

SOFT = lineendfont.SOFT


def text_of(path: str) -> str:
    return ''.join(c['text'] for c in chars(path))


def apply(
    tmp_path: Any, src: str, monkeypatch: Any, name: str = 'out', typed_in: Any = None, **order: Any
) -> tuple[dict[str, Any], str]:
    """apply.py; typed_in: the corrections a person typed in the review page's box."""
    with monkeypatch.context() as m:
        if typed_in:
            fixes = tmp_path / f'{name}.corrections.json'
            fixes.write_text(json.dumps(typed_in), encoding='utf-8')
            m.setenv('APPLY_OCR_CORRECTIONS', str(fixes))
        return applied(tmp_path, src, m, name, **order)


def off(tmp_path: Any, monkeypatch: Any, src: str, name: str, **order: Any) -> tuple[dict[str, Any], str]:
    """The same run without this step."""
    with monkeypatch.context() as m:
        m.setenv('APPLY_HYPHENS', 'off')
        return apply(tmp_path, src, m, name, **order)


def approved(a: str, b: str) -> bool:
    """The OCR approval given for a holds for b."""
    with ocrtext.Reader(a) as ra, ocrtext.Reader(b) as rb:
        return ocrcover.judge({}, [1], rb, ra, ra, {'texts': {}, 'corrections': {}}, None, {}, 'new') == ([], [])


# ------------------------------------------------------------------ the approval of the OCR text
OCR = ['The keeper wrote of the rernedi-', 'atlon of the harbour and the goverment.']
RIGHT = ['The keeper wrote of the remedi-', 'ation of the harbour and the government.']


def reading(first: str = OCR[0], second: str = OCR[1]) -> dict[str, Any]:
    return {'page_readings': [{'page': 1, 'text': f'{first}\n{second}'}]}


def typed(words: list[str], first: str, second: str) -> dict[str, Any]:
    """The page's text as a person typed it in the review page's box."""
    fix = {
        'page': 1,
        'text': f'{first}\n{second}',
        'base': '\n'.join(words),
        'reviewer': 'A reviewer',
        'date': '2026-12-01',
    }
    return {'typed_in': [fix]}


# what the page's text is, and the correction that was made: the words of the OCR layer, the order of the run
PLAIN = [RIGHT[0], 'ation of the harbour and the goverment.']
CORRECTIONS = {
    'none': (RIGHT, {}),
    'first half': ([OCR[0], RIGHT[1]], reading(*RIGHT)),
    'second half': ([RIGHT[0], OCR[1].replace('goverment', 'government')], reading(*RIGHT)),
    'elsewhere': (PLAIN, reading(*RIGHT)),
    'first half, typed': ([OCR[0], RIGHT[1]], typed([OCR[0], RIGHT[1]], *RIGHT)),
    'both halves and elsewhere, typed': (OCR, typed(OCR, *RIGHT)),
}


def page(words: list[str]) -> str:
    return line(0, f'({words[0]}) Tj', 600) + line(1, f'({words[1]}) Tj', 587)


def with_older_marks(control: str, path: str) -> str:
    """The control as an older run left it: the hyphen stays, in a mark whose spoken text is a soft hyphen."""
    said = pikepdf.String(SOFT)
    begin = pikepdf.ContentStreamInstruction([N.Span, D(ActualText=said)], pikepdf.Operator('BDC'))
    end = pikepdf.ContentStreamInstruction([], pikepdf.Operator('EMC'))
    with pikepdf.open(control) as pdf:
        out, done, codes, font = [], 0, {}, None
        fonts = pdf.pages[0].obj.Resources.Font
        for x in pikepdf.parse_content_stream(pdf.pages[0]):
            if str(x.operator) == 'Tf':
                font = fonts[str(x.operands[0])]
                codes[font.objgen] = codes.get(font.objgen) or ocrtext.decoder(font)
            shown = x.operands[-1] if str(x.operator) in ('Tj', 'TJ') else None
            if shown is None or done:
                out.append(x)
                continue
            data = b''.join(
                bytes(s) for s in (shown if isinstance(shown, A) else [shown]) if isinstance(s, pikepdf.String)
            )
            width = 2 if str(font.Subtype) == '/Type0' else 1
            text = codes[font.objgen](data)
            if not text.rstrip().endswith('-'):
                out.append(x)
                continue
            at = len(text.rstrip()) - 1
            out += M.split_show(x, at, width, data[at * width : (at + 1) * width], begin, end)[0]
            done += 1
        assert done == 1
        pdf.pages[0].obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
        pdf.save(path)
    assert [c['spoken'][1] for c in chars(path) if c.get('spoken')] == [SOFT]
    return path


def kept_version(path: str, folder: Any) -> str:
    """A result as reviews/versions/ keeps it: the PDF and its record, without verify.py's own file."""
    folder.mkdir()
    with open(path + '.verify.json', encoding='utf-8') as f:
        checks = json.load(f)
    (folder / 'record.json').write_text(json.dumps({'verify': checks}), encoding='utf-8')
    return shutil.copyfile(path, folder / 'Result.pdf') and str(folder / 'Result.pdf')


def bases(tmp_path: Any, monkeypatch: Any, src: str, order: dict[str, Any], name: str) -> dict[str, str]:
    """The three PDFs that an approval can have been given for, all with this run's corrections."""
    _log, control = off(tmp_path, monkeypatch, src, f'{name}-control', **order)
    log, on = apply(tmp_path, src, monkeypatch, f'{name}-before', **order)
    prove(src, on, log, log.get('ocr_text_rewritten') and [1] or ())
    return {
        'the original': control,
        'older marks': with_older_marks(control, str(tmp_path / f'{name}-older.pdf')),
        'a kept version': kept_version(on, tmp_path / f'{name}-kept'),
    }


@pytest.mark.parametrize('correction', CORRECTIONS)
def test_an_approval_stands_when_only_the_line_end_hyphen_was_replaced(
    tmp_path: Any, monkeypatch: Any, correction: str
) -> None:
    words, order = CORRECTIONS[correction]
    src = scan(tmp_path / 'src.pdf', page(words), ONE_P)
    given = bases(tmp_path, monkeypatch, src, order, 'a')
    control = given['the original']
    log, out = apply(tmp_path, src, monkeypatch, **order)
    (row,) = log['scan_hyphens']['written']
    assert (row['a'], row['b'], row['hyphen']) == ('remedi', 'ation', '-')
    assert text_of(out) == text_of(control).replace('remedi-', 'remedi' + SOFT)
    rewritten = log.get('ocr_text_rewritten')
    assert bool(rewritten) == bool(order) and SOFT not in json.dumps(rewritten, ensure_ascii=False)
    for base in (given['the original'], given['older marks']):
        assert not same_approval(base, out), 'not proven yet: the text is read as it stands'
    assert approved(given['a kept version'], out), 'the same characters, proven or not'
    section = prove(src, out, log, [1] if rewritten else ())
    assert section['all_match'], section['problems']
    for name, base in given.items():
        assert same_approval(base, out), name
    if order:  # against the text before the correction it is another text
        _log, before = off(tmp_path, monkeypatch, src, 'uncorrected')
        assert not same_approval(before, out)


def test_an_approval_ends_when_a_correction_takes_the_hyphen_out(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    given = bases(tmp_path, monkeypatch, src, {}, 'a')
    order = typed(RIGHT, RIGHT[0].rstrip('-'), RIGHT[1])
    log, out = apply(tmp_path, src, monkeypatch, **order)
    assert log['scan_hyphens']['written'] == [] and marks(out) == [] and 'remediation' in text_of(out).replace(' ', '')
    for name, base in given.items():
        assert not same_approval(base, out), name


def test_an_approval_ends_when_a_correction_puts_a_hyphen_in(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    given = bases(tmp_path, monkeypatch, src, {}, 'a')
    order = typed(RIGHT, RIGHT[0], RIGHT[1].replace('harbour', 'har-bour'))
    log, out = apply(tmp_path, src, monkeypatch, **order)
    assert prove(src, out, log, [1])['all_match']
    for name, base in given.items():
        assert not same_approval(base, out), name


def test_a_corrected_first_half_goes_through_verify(tmp_path: Any, monkeypatch: Any) -> None:
    """rernedi- is corrected to remedi-, in the pipeline's font for corrections, and then loses its hyphen: only the correction is a rewrite."""
    words, order = CORRECTIONS['first half']
    src = scan(tmp_path / 'src.pdf', page(words), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch, **order)
    assert log['scan_hyphens']['written'][0]['was_font'] == 'HiddenCorrection'
    checks = verify(src, out)
    assert checks['scan_hyphens']['all_match'], checks['scan_hyphens']['problems']
    assert checks['text_pages_changed'] == [] == checks['pixel_pages_differing']
    assert checks['ocr_text_rewritten']['pages'] == [1]
    _log, control = off(tmp_path, monkeypatch, src, 'off', **order)
    assert same_approval(control, out)


def test_a_page_with_no_correction_is_never_a_rewritten_one(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    checks = verify(src, out)
    assert 'ocr_text_rewritten' not in log and 'ocr_text_rewritten' not in checks
    assert checks['text_pages_changed'] == [] and checks['scan_hyphens']['all_match']


def test_a_language_tag_over_the_word_still_holds_the_logged_text(tmp_path: Any, monkeypatch: Any) -> None:
    """apply.py logged the text under a language tag before this last step, with the hyphen."""
    src = scan(tmp_path / 'src.pdf', page(RIGHT), inside('Span', Lang='en-GB'))
    _log, out = apply(tmp_path, src, monkeypatch)
    with open(out + '.log.json', encoding='utf-8') as f:
        log = json.load(f)
    assert log['scan_hyphens']['marked'] == 1
    span = {'page': 1, 'mcid': 0, 'mcids': [0], 'lang': 'en-GB', 'text': RIGHT[0], 'parent_type': 'P'}
    log['language_parts'] = {'spans': [span]}
    with open(out + '.log.json', 'w', encoding='utf-8') as f:
        json.dump(log, f)
    found = verify(src, out)['language']
    assert 'holds other text' not in json.dumps(found), found


def test_the_codes_of_the_program_that_reads_ocr_are_part_of_the_fingerprint() -> None:
    assert 'lib/lineendfont.py' in ocrcover.CODE_FILES


def test_a_copy_edited_by_hand_differs_only_where_its_words_do(tmp_path: Any, monkeypatch: Any) -> None:
    """The hyphens are replaced in the copy or already in the earlier result: neither is a change of the page's text. Another word is one."""
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    prove(src, out, log)
    other = scan(tmp_path / 'other.pdf', page([RIGHT[0], RIGHT[1].replace('harbour', 'garbour')]), ONE_P)
    for earlier, copy, pages in ((src, out, set()), (out, src, set()), (out, out, set()), (out, other, {1})):
        assert editedocr._differ(earlier, copy, {1: 1}, copy, False) == pages, (earlier, copy)


# ------------------------------------------------------------------ who may say that a file is proven
def test_only_the_very_file_that_was_verified_is_read_as_printed(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    prove(src, out, log)
    assert lineendfont.proven(out) and same_approval(src, out)
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        pdf.Root.PageMode = N.UseNone
        pdf.save(out)
    assert not lineendfont.proven(out) and not same_approval(src, out)
    prove(src, out, {'scan_hyphens': {**log['scan_hyphens'], 'marked': 2}})
    assert not lineendfont.proven(out), 'a record that is wrong anywhere proves nothing'
    with open(out + '.verify.json', 'w', encoding='utf-8') as f:
        f.write('{"scan_hyphens": [')
    assert not lineendfont.proven(out) and not lineendfont.proven(str(tmp_path / 'none.pdf'))


def test_an_unrelated_finding_keeps_the_proof(tmp_path: Any, monkeypatch: Any) -> None:
    """Tags under other spoken text are a finding of the same section, and none about a hyphen."""
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    section = verifyhyphens.scan_section(src, out, log['scan_hyphens'], 1, lambda *_: D(), under_spoken_text=3)
    with open(out + '.verify.json', 'w', encoding='utf-8') as f:
        json.dump({'scan_hyphens': section}, f)
    assert not section['all_match'] and same_approval(src, out)


def test_the_same_unproven_text_is_the_same(tmp_path: Any, monkeypatch: Any) -> None:
    """Two files with the same characters hold the same text, whoever proved them; one with another hyphen under the soft one does not."""
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    copy, other = str(tmp_path / 'copy' / 'a.pdf'), str(tmp_path / 'copy' / 'b.pdf')
    os.mkdir(tmp_path / 'copy')
    prove(src, out, log)
    shutil.copyfile(out, copy)
    with pikepdf.open(out) as pdf:
        set_code(pdf, 0x0201)
        pdf.save(other)
    with ocrtext.Reader(out) as a, ocrtext.Reader(copy) as b, ocrtext.Reader(other) as c:
        assert a.page(1)['all'] != b.page(1)['all'] and ocrtext.same(a.page(1), b.page(1))
        assert not ocrtext.same(a.page(1), c.page(1)) and not ocrtext.same(b.page(1), c.page(1))
        assert 'remedi' + SOFT in b.page(1)['show']


def test_a_hyphen_that_is_not_proven_is_not_nothing(tmp_path: Any, monkeypatch: Any) -> None:
    """Soft hyphens don't count when texts are compared. An unproven one stands for a hyphen that the approved text may not have."""
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    joined = scan(tmp_path / 'joined.pdf', page([RIGHT[0].rstrip('-'), RIGHT[1]]), ONE_P)
    _log, out = apply(tmp_path, src, monkeypatch)
    assert not approved(joined, out) and not approved(src, out)


# ------------------------------------------------------------------ a finished PDF or a record that is wrong
TWO = line(0, FIRST, 600) + line(1, SECOND, 587)
TWO += line(2, '(It served the whole commu-) Tj', 560, size=12) + line(
    3, '(nity of the well-known islands.) Tj', 545, size=12
)
TWO_P = [*ONE_P, ('P', 1, [2, 3])]


def hidden_shows(pdf: pikepdf.Pdf) -> list[Any]:
    """[the page's instructions, where the hidden font is set in them]"""
    parts = list(pikepdf.parse_content_stream(pdf.pages[0]))
    fonts = pdf.pages[0].obj.Resources.Font
    return parts, [
        i
        for i, x in enumerate(parts)
        if str(x.operator) == 'Tf' and lineendfont.in_family(fonts[str(x.operands[0])].BaseFont)
    ]


def put(pdf: pikepdf.Pdf, parts: list[Any]) -> None:
    pdf.pages[0].obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(parts))


def ins(pdf: pikepdf.Pdf, text: str) -> list[Any]:
    return list(pikepdf.parse_content_stream(pdf.make_stream(text.encode('latin-1'))))


def around(before: str, after: str, wide: int = 1) -> Callable[[pikepdf.Pdf], None]:
    """Instructions before and after the first soft hyphen's own operator; wide: how many instructions it takes from the font's Tf on."""

    def change(pdf: pikepdf.Pdf) -> None:
        parts, at = hidden_shows(pdf)
        i = at[0] + 1
        parts[i : i + wide] = [*ins(pdf, before), *parts[i : i + wide], *ins(pdf, after)]
        put(pdf, parts)

    return change


def replace_first(text: str, count: int = 3) -> Callable[[pikepdf.Pdf], None]:
    def change(pdf: pikepdf.Pdf) -> None:
        parts, at = hidden_shows(pdf)
        parts[at[0] : at[0] + count] = ins(pdf, text)
        put(pdf, parts)

    return change


def hidden_font(pdf: pikepdf.Pdf) -> Any:
    return next(f for f in pdf.pages[0].obj.Resources.Font.values() if lineendfont.in_family(f.BaseFont))


def set_code(pdf: pikepdf.Pdf, code: int) -> None:
    """The first soft hyphen gets another code, which its font holds as well as the old one."""
    parts, at = hidden_shows(pdf)
    parts[at[0] + 1] = ins(pdf, f'[0 <{code:04X}>] TJ')[0]
    put(pdf, parts)
    font = hidden_font(pdf)
    width = font.DescendantFonts[0].W[1][0]
    font.DescendantFonts[0].W = A([code, A([width])])
    font.DescendantFonts[0].CIDToGIDMap.write(b'\0\7' * (code + 1))
    font.ToUnicode.write(font.ToUnicode.read_bytes().replace(b'<0101>', b'<%04X>' % code))


def wrong_width(pdf: pikepdf.Pdf) -> None:
    hidden_font(pdf).DescendantFonts[0].W = A([0x0101, A([500])])


def no_width(pdf: pikepdf.Pdf) -> None:
    del hidden_font(pdf).DescendantFonts[0].W


def glyphs(data: bytes) -> Callable[[pikepdf.Pdf], None]:
    return lambda pdf: hidden_font(pdf).DescendantFonts[0].CIDToGIDMap.write(data)


def meaning(new: bytes) -> Callable[[pikepdf.Pdf], None]:
    def change(pdf: pikepdf.Pdf) -> None:
        said = hidden_font(pdf).ToUnicode
        assert said.read_bytes().count(b'<00AD>') == 1
        said.write(said.read_bytes().replace(b'<00AD>', new))

    return change


def unlogged(pdf: pikepdf.Pdf) -> None:
    """The hyphen of well-known, which breaks nothing, as a soft hyphen too."""
    parts, at = hidden_shows(pdf)
    begin, shown = parts[at[-1]], parts[at[-1] + 1]
    i = next(i for i, x in enumerate(parts) if str(x.operator) == 'Tj' and b'well-known' in bytes(x.operands[0]))
    before, after = bytes(parts[i].operands[0]).split(b'-')
    back = parts[at[-1] + 2]
    first, last = (
        pikepdf.ContentStreamInstruction([pikepdf.String(x)], pikepdf.Operator('Tj')) for x in (before, after)
    )
    parts[i : i + 1] = [first, begin, shown, back, last]
    put(pdf, parts)


def one_more(pdf: pikepdf.Pdf) -> None:
    """A second soft hyphen right behind the first: no character of the original stood there."""
    parts, at = hidden_shows(pdf)
    parts[at[0] + 3 : at[0] + 3] = parts[at[0] : at[0] + 3]
    put(pdf, parts)


def renamed(pdf: pikepdf.Pdf) -> None:
    font = hidden_font(pdf)
    font.BaseFont = font.DescendantFonts[0].BaseFont = font.DescendantFonts[0].FontDescriptor.FontName = N('/Another')


def one_name_only(pdf: pikepdf.Pdf) -> None:
    hidden_font(pdf).DescendantFonts[0].BaseFont = N('/Another')


def no_program(pdf: pikepdf.Pdf) -> None:
    hidden_font(pdf).DescendantFonts[0].FontDescriptor.FontFile2.write(b'nothing')


TAMPERED = {
    'the hyphen is back': (replace_first('[0 (-)] TJ'), 'no soft hyphen stands there'),
    'nothing stands there': (replace_first(''), 'no soft hyphen stands there'),
    'one that is not in the record': (unlogged, 'a soft hyphen in the hidden font is not in the record'),
    'one more in the same place': (one_more, 'a soft hyphen in the hidden font is not in the record'),
    'another width': (wrong_width, 'its hidden character is not as wide as the hyphen it replaced'),
    'no width': (no_width, 'its hidden font is not built as it should be'),
    'the glyph .notdef': (glyphs(b'\0\0' * 0x102), 'its hidden character has no glyph of its own'),
    'no glyph': (glyphs(b'\0\7'), 'its hidden character has no glyph of its own'),
    'a glyph the font does not have': (glyphs(b'\0\x7f' * 0x102), 'its hidden character has no glyph of its own'),
    'it says hyphen': (meaning(b'<002D>'), 'its hidden character does not say soft hyphen'),
    'it says nothing': (meaning(b'<>'), 'its hidden character does not say soft hyphen'),
    'a byte order mark in its meaning': (meaning(b'<FEFF00AD>'), 'its hidden character does not say soft hyphen'),
    'another hyphen than the page prints': (
        lambda pdf: set_code(pdf, 0x0201),
        'the hyphen it stands for is another character than the one recorded',
    ),
    'a code of no hyphen': (
        lambda pdf: set_code(pdf, 0x0901),
        'the hyphen it stands for is another character than the one recorded',
    ),
    'another code': (lambda pdf: set_code(pdf, 0x0102), 'the soft hyphen is another character than the one recorded'),
    'visible': (around('0 Tr', '3 Tr'), 'the soft hyphen is not drawn by itself'),
    'visible, with its font around': (
        lambda pdf: (around('', '')(pdf), visible(pdf, 0)),
        'the marked hyphen is not hidden OCR text',
    ),
    'clipping': (lambda pdf: visible(pdf, 7), 'the marked hyphen is not hidden OCR text'),
    'inside spoken text': (
        around('/Span <</ActualText (x)>> BDC', 'EMC'),
        'the soft hyphen is inside other spoken text',
    ),
    'two in one operator': (
        lambda pdf: replace_first('/HL0 10 Tf [0 <01010101>] TJ /F1 10 Tf')(pdf),
        'the soft hyphen is not drawn by itself',
    ),
    'its font stays': (
        lambda pdf: replace_first('/HL0 10 Tf [0 <0101>] TJ')(pdf),
        'the soft hyphen is not drawn by itself',
    ),
    'another size afterwards': (
        lambda pdf: replace_first('/HL0 10 Tf [0 <0101>] TJ /F1 11 Tf')(pdf),
        'the soft hyphen is not drawn by itself',
    ),
    'another size': (
        lambda pdf: replace_first('/HL0 14 Tf [0 <0101>] TJ /F1 10 Tf')(pdf),
        'the original has no such hyphen there',
    ),
    'a font of another name': (renamed, 'no soft hyphen stands there'),
    'a font with two names': (one_name_only, 'its hidden font is not built as it should be'),
    'a font that cannot be read': (no_program, 'its hidden font is not built as it should be'),
}


# what verify.py alone can find: the characters are the good result's, and the font, the place or the mode is wrong
SAME_TEXT = {
    'another width',
    'no width',
    'the glyph .notdef',
    'no glyph',
    'a glyph the font does not have',
    'visible',
    'visible, with its font around',
    'clipping',
    'its font stays',
    'another size afterwards',
    'another size',
    'a font with two names',
    'a font that cannot be read',
}


def visible(pdf: pikepdf.Pdf, mode: int) -> None:
    parts, at = hidden_shows(pdf)
    parts[at[0] : at[0] + 3] = [*ins(pdf, f'{mode} Tr'), *parts[at[0] : at[0] + 3], *ins(pdf, '3 Tr')]
    put(pdf, parts)


def judged(src: str, out: str, log: dict[str, Any]) -> tuple[dict[str, Any] | None, list[int]]:
    """verify.py's section and its pages whose text changed, by the functions that it calls."""
    scanned = log.get('scan_hyphens') or {}
    found = verifyhyphens.read_scan(src, out, scanned, 1)
    section = verifyhyphens.scan_section(src, out, scanned, 1, lambda *_: D(), scan=found)
    ends = found.line_ends() if found else {}
    wanted = verifypages.Log({}, {}, {}, [], {}, set(), set(), set(), {}, ends)
    with verifypages.characters(src, out, wanted) as one:
        read = one(0)
    with open(out + '.verify.json', 'w', encoding='utf-8') as f:
        json.dump({'scan_hyphens': section}, f)
    return section, verifyhyphens.changed_text([] if read.same else [1], section)


@pytest.fixture(scope='module')
def written(tmp_path_factory: Any) -> tuple[str, dict[str, Any], str]:
    """A page with two replaced hyphens and one that stays."""
    folder = tmp_path_factory.mktemp('written')
    src = scan(folder / 'src.pdf', TWO, TWO_P)
    with pytest.MonkeyPatch.context() as m:
        log, out = apply(folder, src, m)
    assert [r['a'] for r in log['scan_hyphens']['written']] == ['adminis', 'commu']
    section, changed = judged(src, out, log)
    assert section['all_match'] and changed == [] and same_approval(src, out)
    return src, log, out


@pytest.mark.parametrize('case', TAMPERED)
def test_a_pdf_that_was_tampered_with_fails_every_check(tmp_path: Any, written: Any, case: str) -> None:
    src, log, good = written
    change, why = TAMPERED[case]
    out = str(tmp_path / 'out.pdf')
    with pikepdf.open(good) as pdf:
        change(pdf)
        pdf.save(out)
    section, changed = judged(src, out, log)
    assert why in [p['why'] for p in section['problems']], section['problems']
    assert not section['all_match'] and changed == [1]
    assert not lineendfont.proven(out)
    assert not approved(src, out)
    # against the good result, which an approval can have been given for: only its place or its look can be wrong while the text is the same
    assert approved(good, out) == (case in SAME_TEXT)


def marks_in(path: str) -> bool:
    return any(lineendfont.in_family(c['fontname']) for c in chars(path))


def rows(log: dict[str, Any], *changes: dict[str, Any]) -> dict[str, Any]:
    scanned = log['scan_hyphens']
    written_ = [{**row, **change} for row, change in zip(scanned['written'], [*changes, {}, {}])]
    return {'scan_hyphens': {**scanned, 'written': written_}}


def swapped(log: dict[str, Any]) -> dict[str, Any]:
    first, second = log['scan_hyphens']['written']
    places = ('mcid', 'op_index', 'char', 'at')
    return rows(log, {k: second[k] for k in places}, {k: first[k] for k in places})


def without_way(log: dict[str, Any]) -> dict[str, Any]:
    changed = rows(log)
    for key in ('way', 'font', 'code', 'width', 'was_font'):
        del changed['scan_hyphens']['written'][0][key]
    return changed


RECORDS = {
    'none at all': lambda log: {},
    'one row less': lambda log: {
        'scan_hyphens': {**log['scan_hyphens'], 'marked': 1, 'written': log['scan_hyphens']['written'][:1]}
    },
    'the same row twice': lambda log: rows(log, {}, log['scan_hyphens']['written'][0]),
    'two places exchanged': swapped,
    'an older record for a new hyphen': without_way,
    'another way': lambda log: rows(log, {'way': 'other'}),
    'no width': lambda log: rows(log, {'width': None}),
    'another width': lambda log: rows(log, {'width': 400.0}),
    'another code': lambda log: rows(log, {'code': 0x0102}),
    'another font': lambda log: rows(log, {'font': 'HiddenLineEnd9'}),
    'another hyphen': lambda log: rows(log, {'hyphen': '\u2010'}),
    'another character': lambda log: rows(log, {'char': 3}),
    'another place': lambda log: rows(log, {'at': [72, 300]}),
    'another word': lambda log: rows(log, {'a': 'minis' + 'x'}),
    'another page': lambda log: rows(log, {'page': 2}),
}


@pytest.mark.parametrize('case', RECORDS)
def test_a_record_that_is_wrong_fails_every_check(tmp_path: Any, written: Any, case: str) -> None:
    src, log, good = written
    out = shutil.copyfile(good, str(tmp_path / 'out.pdf'))
    section, changed = judged(src, out, RECORDS[case](log))
    assert not section['all_match'] and section['mismatches'] and 1 in changed, section
    assert not same_approval(src, out)


def test_verify_itself_names_an_unlogged_character(tmp_path: Any, written: Any) -> None:
    src, log, good = written
    out = str(tmp_path / 'out.pdf')
    with pikepdf.open(good) as pdf:
        unlogged(pdf)
        pdf.save(out)
    with open(out + '.log.json', 'w', encoding='utf-8') as f:
        json.dump(log, f)
    checks = verify(src, out)
    assert checks['text_pages_changed'] == [1] and not checks['scan_hyphens']['all_match']
    assert 'ocr_text_rewritten' not in checks
    with open(out + '.log.json', 'w', encoding='utf-8') as f:
        json.dump({}, f)
    checks = verify(src, out)  # and without any record
    assert checks['text_pages_changed'] == [1] and checks['scan_hyphens']['mismatches'] == 3


# ------------------------------------------------------------------ a finished PDF that comes back as the input
def test_a_pdf_that_comes_back_keeps_its_soft_hyphens(tmp_path: Any, monkeypatch: Any) -> None:
    """Its characters are the original's by now. A new one gets a font of another name, and each is accounted for."""
    src = scan(tmp_path / 'src.pdf', TWO, TWO_P)
    with monkeypatch.context() as m:
        find = M.hyphens.page_pairs
        m.setattr(M.hyphens, 'page_pairs', lambda *a, **k: find(*a, **k)[:1])
        first, back = apply(tmp_path, src, m, 'first')
    assert first['scan_hyphens']['marked'] == 1
    log, out = apply(tmp_path, back, monkeypatch, 'second')
    (row,) = log['scan_hyphens']['written']
    assert (row['a'], row['font']) == ('commu', 'HiddenLineEnd2')
    section, changed = judged(back, out, log)
    assert section['all_match'] and changed == [] and section['in_font'] == {'original': 1, 'result': 2}
    assert section['soft_hyphens'] == {'original': 1, 'result': 2, 'expected': 2}
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        replace_first('[0 (-)] TJ')(pdf)
        pdf.save(out)
    section, changed = judged(back, out, log)
    assert 'a soft hyphen that the original has in the hidden font is gone' in [p['why'] for p in section['problems']]
    assert changed == [1]


# ------------------------------------------------------------------ what is written
def dressed(
    change: Callable[[Any], None], kind: Callable[[pikepdf.Pdf], Any] = truetype
) -> Callable[[pikepdf.Pdf], Any]:
    def font(pdf: pikepdf.Pdf) -> Any:
        made = kind(pdf)
        change(made)
        return made

    return font


def heights(ascent: float | None, descent: float | None) -> Callable[[Any], None]:
    def change(font: Any) -> None:
        for key, value in (('/Ascent', ascent), ('/Descent', descent)):
            if value is None:
                del font.FontDescriptor[key]
            else:
                font.FontDescriptor[key] = value

    return change


def turned(content: str) -> str:
    """The lines run a little uphill, as on a scan that lay askew."""
    return content.replace('72 600 Td', '0.99998 0.006 -0.006 0.99998 72 600 Tm').replace(
        '72 587 Td', '0.99998 0.006 -0.006 0.99998 72.08 587 Tm'
    )


KERNED = '[(The gov) -30 (ernment) 12 (and its ad) 4 (mi) -7 (nis-) 21] TJ'
WRITTEN = {
    'spaced and narrow': (line(0, SPACED + FIRST, 600) + line(1, SPACED + SECOND, 587), type1),
    'spaced and wide': (line(0, '1.1 Tc 130 Tz ' + FIRST, 600) + line(1, SECOND, 587), type1),
    'tilted': (turned(GOOD), type1),
    'tilted, in an embedded font': (turned(GOOD), truetype),
    'tilted, with odd heights': (turned(GOOD), dressed(heights(712.5, -381.75))),
    'a descent above the line': (turned(GOOD), dressed(heights(800, 215))),
    'no heights': (turned(GOOD), dressed(heights(None, None))),
    'a width between two': (GOOD, dressed(lambda f: f.Widths.__setitem__(13, 333.25))),
    'a negative size': (
        GOOD.replace('/F1 10 Tf', '/F1 -10 Tf')
        .replace('72 600 Td', '-1 0 0 -1 72 600 Tm')
        .replace('72 587 Td', '-1 0 0 -1 72 587 Tm'),
        type1,
    ),
    'kerned pieces': (line(0, KERNED, 600) + line(1, SECOND, 587), type1),
    'raised, in a state of its own': (
        f'q 1 0 0 1 0 0 cm {line(0, "2 Ts " + FIRST, 600)} Q {line(1, SECOND, 587)}',
        type1,
    ),
}


@pytest.mark.parametrize('case', WRITTEN)
def test_nothing_moves(tmp_path: Any, monkeypatch: Any, case: str) -> None:
    content, font = WRITTEN[case]
    src = scan(tmp_path / 'src.pdf', content, ONE_P, font=font)
    log, out = apply(tmp_path, src, monkeypatch)
    assert log['scan_hyphens']['marked'] == 1, log['scan_hyphens']
    _log, control = off(tmp_path, monkeypatch, src, 'off')
    assert_same_page(control, out, log)
    with pikepdf.open(out) as a, pikepdf.open(control) as b:
        states = [
            [
                (str(x.operator), [str(y) for y in x.operands])
                for x in pikepdf.parse_content_stream(pdf.pages[0])
                if str(x.operator) in ('Tc', 'Tw', 'Tz', 'Ts', 'Tr', 'Td', 'Tm', 'BDC', 'EMC')
            ]
            for pdf in (a, b)
        ]
        assert states[0] == states[1]


@pytest.mark.parametrize('users', [1, 2])
def test_a_form_is_changed_only_when_one_page_draws_it(tmp_path: Any, monkeypatch: Any, users: int) -> None:
    src = scan(tmp_path / 'src.pdf', GOOD, ONE_P, forms=1)
    if users == 2:
        with pikepdf.open(src, allow_overwriting_input=True) as pdf:
            pdf.add_blank_page(page_size=(612, 792))
            pdf.pages[1].obj.Resources = D(XObject=D(Fm0=pdf.pages[0].obj.Resources.XObject.Fm0))
            pdf.pages[1].obj.Contents = pdf.make_stream(b'q /Fm0 Do Q')
            pdf.save(src)
    log, out = apply(tmp_path, src, monkeypatch)
    if users == 1:
        assert log['scan_hyphens']['marked'] == 1
        assert_same_page(src, out, log)
    else:
        assert log['scan_hyphens']['left'] == {'shared_form': 1} and marks(out) == []


def test_a_hyphen_under_other_spoken_text_is_left_and_the_next_one_is_not(tmp_path: Any, monkeypatch: Any) -> None:
    said = f'/Span <</ActualText (adminis)>> BDC {FIRST} EMC'
    content = TWO.replace(FIRST, said)
    src = scan(tmp_path / 'src.pdf', content, TWO_P)
    log, out = apply(tmp_path, src, monkeypatch)
    found = log['scan_hyphens']
    assert [r['a'] for r in found['written']] == ['commu'] and found['left'] == {'spoken': 1}
    assert prove(src, out, log)['all_match'] and approved(src, out)


def test_words_that_keep_their_hyphen(tmp_path: Any, monkeypatch: Any) -> None:
    words = ['It is a well-', 'known sample of the air-', 'sea exchange, G-', '22388, in the well-known air-sea paper']
    content = ''.join(line(i, f'({w}) Tj', 600 - 13 * i) for i, w in enumerate(words))
    found, out = marked(tmp_path, monkeypatch, content, [('P', 1, [0, 1, 2, 3])])
    assert found['marked'] == 0 and marks(out) == [] and SOFT not in text_of(out)


def type3(pdf: pikepdf.Pdf) -> Any:
    glyph = pdf.make_stream(b'500 0 0 0 400 500 d1 0 0 400 500 re f')
    names = [f'/g{c}' for c in range(32, 127)]
    from fontTools import agl

    return D(
        Type=N.Font,
        Subtype=N.Type3,
        FontBBox=[0, 0, 500, 500],
        FontMatrix=[0.001, 0, 0, 0.001, 0, 0],
        FirstChar=32,
        LastChar=126,
        Widths=[500] * 95,
        CharProcs=D({name: glyph for name in names}),
        Encoding=D(Differences=[32, *(N('/' + agl.UV2AGL[c]) for c in range(32, 127))]),
        Resources=D(),
    )


def space_is_hyphen(font: Any) -> None:
    """The font draws the hyphen with code 32, to which a program adds the word spacing."""
    font.Encoding = D(BaseEncoding=N.WinAnsiEncoding, Differences=[32, N.hyphen, 1, N.space])
    font.FirstChar, font.Widths = 1, A([500] * 126)


def in_a_state(pdf: pikepdf.Pdf) -> None:
    page_ = pdf.pages[0].obj
    page_.Resources.ExtGState = D(G0=D(Font=A([pdf.make_indirect(page_.Resources.Font.F1), 10])))


def outside(pdf: pikepdf.Pdf) -> None:
    """The page sets the font, and the form it draws only the text."""
    page_ = pdf.pages[0].obj
    form = page_.Resources.XObject.Fm0
    form.write(form.read_bytes().replace(b'/F1 10 Tf', b''))
    page_.Contents.write(page_.Contents.read_bytes().replace(b'/Fm0 Do', b'/F1 10 Tf /Fm0 Do'))


REFUSED = {
    'a Type 3 font': (GOOD, {'font': type3}, 'not_placeable'),
    'no width for the hyphen': (GOOD, {'font': dressed(lambda f: f.Widths.__setitem__(13, 0))}, 'not_placeable'),
    'a font from a graphics state': (
        GOOD.replace('/F1 10 Tf', '/G0 gs'),
        {'change': in_a_state},
        'not_placeable',
    ),
    'a font set outside the form': (GOOD, {'change': outside, 'forms': 1}, 'not_placeable'),
}


@pytest.mark.parametrize('case', REFUSED)
def test_what_is_not_certain_is_left(tmp_path: Any, monkeypatch: Any, case: str) -> None:
    content, more, why = REFUSED[case]
    found, out = marked(tmp_path, monkeypatch, content, **more)
    assert (found['marked'], marks_in(out)) == (0, False), found
    assert found['left'] in ({why: 1}, {}), found


def test_a_hyphen_that_gets_the_word_spacing_is_left(tmp_path: Any, monkeypatch: Any) -> None:
    show = lambda text: '(' + text.replace(' ', '\\001').replace('-', '\\040') + ') Tj'  # noqa: E731
    content = line(0, show('The government and its adminis-'), 600) + line(1, show('tration of the islands.'), 587)
    found, out = marked(tmp_path, monkeypatch, content, font=dressed(space_is_hyphen))
    assert '-' in text_of(out), 'the font draws a hyphen'
    assert (found['marked'], found['left']) == (0, {'not_placeable': 1}), found


def test_another_hyphen_character_is_left(tmp_path: Any, monkeypatch: Any) -> None:
    def other(font: Any) -> None:
        font.Encoding = D(BaseEncoding=N.WinAnsiEncoding, Differences=[45, N('/uni2010')])

    found, out = marked(tmp_path, monkeypatch, GOOD, font=dressed(other))
    assert '\u2010' in text_of(out)
    assert (found['marked'], found['left']) == (0, {'not_placeable': 1}), found


def test_a_page_that_failed_leaves_the_other_pages_fonts(tmp_path: Any, monkeypatch: Any) -> None:
    """The pages share one /Resources. The fonts of a page that got its content back go, and nothing of the shared dictionary changes."""
    src = scan(tmp_path / 'src.pdf', TWO, TWO_P)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.pages[0].obj.Resources = pdf.make_indirect(pdf.pages[0].obj.Resources)
        pdf.add_blank_page(page_size=(612, 792))
        pdf.pages[1].obj.Resources = pdf.pages[0].obj.Resources
        pdf.save(src)
    log, out = apply(tmp_path, src, monkeypatch)
    assert log['scan_hyphens']['marked'] == 2
    with pikepdf.open(out) as pdf:
        assert list(pdf.pages[1].obj.Resources.Font.keys()) == ['/F1']
        assert sorted(pdf.pages[0].obj.Resources.Font.keys()) == ['/F1', '/HL0']


# ------------------------------------------------------------------ the fonts by themselves
def test_a_font_for_each_pair_of_heights_and_a_code_for_each_width() -> None:
    with pikepdf.new() as pdf:
        fonts = lineendfont.LineEndFonts(pdf)
        times, helvetica = (D(Type=N.Font, Subtype=N.Type1, BaseFont=N(n)) for n in ('/Times-Roman', '/Helvetica'))
        got = [
            fonts.hidden_hyphen(*x, owner)
            for owner, x in enumerate(
                [
                    (times, '-', 333.0),
                    (helvetica, '-', 333.0),
                    (times, '-', 250.5),
                    (times, '\u2010', 333.0),
                    (times, '-', 333.0),
                ]
            )
        ]
        assert [(h.basefont, h.code) for h in got] == [
            ('HiddenLineEnd', 0x0101),
            ('HiddenLineEnd2', 0x0101),
            ('HiddenLineEnd', 0x0102),
            ('HiddenLineEnd', 0x0201),
            ('HiddenLineEnd', 0x0101),
        ]
        assert [lineendfont.hyphen_of(c) for c in (0x0101, 0x02FF, 0x0301, 0x0100, 0x0001, 0x0401)] == [
            '-',
            '\u2010',
            '\u2011',
            None,
            None,
            None,
        ]
        fonts.finish()
        for hidden, width in zip(got, (333, 333, 250.5, 333, 333)):
            assert lineendfont.font_problem(hidden.font, hidden.code, width) is None
        fonts.release(2)
        fonts.finish()  # the width of the page that gave its hyphen back is gone, and no other
        assert lineendfont.font_problem(got[0].font, 0x0102, 250.5) == 'its hidden character has no glyph of its own'
        assert lineendfont.font_problem(got[0].font, 0x0201, 333) is None


def test_more_widths_than_one_font_can_hold() -> None:
    with pikepdf.new() as pdf:
        fonts = lineendfont.LineEndFonts(pdf)
        times = D(Type=N.Font, Subtype=N.Type1, BaseFont=N('/Times-Roman'))
        got = [(w, fonts.hidden_hyphen(times, '-', float(w), 1)) for w in range(200, 500)]
        fonts.finish()
        assert collections.Counter(h.basefont for _w, h in got) == {'HiddenLineEnd': 255, 'HiddenLineEnd2': 45}
        assert all(lineendfont.font_problem(h.font, h.code, w) is None for w, h in got)
        blocks = got[0][1].font.ToUnicode.read_bytes().split(b' beginbfchar')[:-1]
        assert [int(b.split()[-1]) for b in blocks] == [100, 100, 55]


def test_the_font_program_has_the_heights_of_the_font_it_stands_for() -> None:
    import io

    from fontTools.ttLib import TTFont

    with pikepdf.new() as pdf:
        hidden = lineendfont.LineEndFonts(pdf).hidden_hyphen(dressed(heights(712.5, 381.75))(pdf), '-', 400.0, 1)
        descriptor = hidden.font.DescendantFonts[0].FontDescriptor
        assert (float(descriptor.Ascent), float(descriptor.Descent)) == (712.5, -381.75)
        program = TTFont(io.BytesIO(descriptor.FontFile2.read_bytes()))
        assert (program['hhea'].ascent, program['hhea'].descent) == (712, -382)
        assert {r.toUnicode() for r in program['name'].names if r.nameID == 1} == {'HiddenLineEnd'}


def test_a_box_of_a_file_that_is_proven_later_is_read_again(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    assert 'remedi' + SOFT in ocr.finished_flow(out, 1)
    prove(src, out, log)
    assert 'remedi-' in ocr.finished_flow(out, 1)
