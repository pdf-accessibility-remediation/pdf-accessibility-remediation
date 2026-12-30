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


def test_a_section_with_any_finding_proves_nothing(tmp_path: Any, monkeypatch: Any) -> None:
    """Tags under other spoken text are a finding of the same section: nothing in it may be open."""
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    section = verifyhyphens.scan_section(src, out, log['scan_hyphens'], 1, lambda *_: D(), under_spoken_text=3)
    say(out, section)
    assert not section['all_match'] and not lineendfont.proven(out) and not same_approval(src, out)


def say(path: str, section: dict[str, Any], record: dict[str, Any] | None = None) -> None:
    """What verify.py says of the file, and what the record beside it says."""
    with open(path + '.verify.json', 'w', encoding='utf-8') as f:
        json.dump({'scan_hyphens': section}, f)
    if record is not None:
        with open(os.path.join(os.path.dirname(path), 'record.json'), 'w', encoding='utf-8') as f:
            json.dump({'verify': {'scan_hyphens': record}}, f)


def test_two_answers_on_one_file_have_to_agree(tmp_path: Any, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', page(RIGHT), ONE_P)
    log, out = apply(tmp_path, src, monkeypatch)
    good = prove(src, out, log)
    say(out, good, good)
    assert lineendfont.proven(out)
    say(out, good, {**good, 'pdf_sha256': '0' * 64, 'mismatches': 4})
    assert lineendfont.proven(out), 'the record is about an earlier file'
    wrong = ({'all_match': False}, {'all_match': None}, {'mismatches': 1}, {'verified': 0}, {'problems': [{'page': 1}]})
    for change in wrong:
        say(out, good, {**good, **change})
        assert not lineendfont.proven(out), change
        say(out, {**good, **change}, good)
        assert not lineendfont.proven(out), change


NO_COUNTS = ('marked', 'verified')
CONTRADICTORY = {
    'a page without proof and no counts': ({'unproven_pages': [20]}, NO_COUNTS),
    'no counts': ({}, NO_COUNTS),
    'nothing marked is said': ({}, ('marked',)),
    'nothing verified is said': ({}, ('verified',)),
    'no count of what is wrong': ({}, ('mismatches',)),
    'a page without proof': ({'unproven_pages': [1]}, ()),
    'pages without proof that are no list': ({'unproven_pages': None}, ()),
    'both counts are null': ({'marked': None, 'verified': None}, ()),
    'both counts are true': ({'marked': True, 'verified': True}, ()),
    'both counts are false': ({'marked': False, 'verified': False}, ()),
    'both counts are below 0': ({'marked': -1, 'verified': -1}, ()),
    'both counts are fractions': ({'marked': 1.0, 'verified': 1.0}, ()),
    'both counts are text': ({'marked': '1', 'verified': '1'}, ()),
    'false for how many are wrong': ({'mismatches': False}, ()),
    'all_match is 1': ({'all_match': 1}, ()),
    'problems that are no list': ({'problems': None}, ()),
    'tags under other spoken text': ({'under_spoken_text': 2}, ()),
    'spoken text that is no number': ({'under_spoken_text': None}, ()),
    'none marked, one more in the result': ({'marked': 0, 'verified': 0}, ()),
    'two marked, one more in the result': ({'marked': 2, 'verified': 2}, ()),
    'more in the result than expected': ({'soft_hyphens': {'original': 0, 'result': 2, 'expected': 1}}, ()),
    'totals without the result': ({'soft_hyphens': {'original': 0, 'expected': 1}}, ()),
    'totals that are no counts': ({'soft_hyphens': []}, ()),
    'fewer in the font than the input had': ({'in_font': {'original': 2, 'result': 1}}, ()),
    'more in the font than were marked': ({'in_font': {'original': 0, 'result': 2}}, ()),
    'nothing said of the font': ({'in_font': {}}, ()),
}


@pytest.fixture(scope='module')
def verified(tmp_path_factory: Any) -> tuple[str, dict[str, Any]]:
    """A result with one replaced hyphen, and what verify.py found."""
    folder = tmp_path_factory.mktemp('verified')
    src = scan(folder / 'src.pdf', page(RIGHT), ONE_P)
    with pytest.MonkeyPatch.context() as m:
        log, out = apply(folder, src, m)
    good = prove(src, out, log)
    assert (good['marked'], good['verified'], good['in_font']) == (1, 1, {'original': 0, 'result': 1})
    return out, good


@pytest.mark.parametrize('case', CONTRADICTORY)
def test_a_record_that_contradicts_itself_proves_nothing(verified: Any, case: str) -> None:
    """Two numbers that are both missing are equal, and that said that the file was proven."""
    out, good = verified
    change, gone = CONTRADICTORY[case]
    say(out, good)
    assert lineendfont.proven(out)
    say(out, {k: v for k, v in {**good, **change}.items() if k not in gone})
    assert not lineendfont.proven(out)


def counted(marked: int, total: tuple[int, int], in_font: tuple[int, int] | None) -> dict[str, Any]:
    """What a record counts. total: the soft hyphens in the input and in the result; in_font: those of them in the hidden font."""
    said = {
        'marked': marked,
        'verified': marked,
        'soft_hyphens': {'original': total[0], 'result': total[1], 'expected': total[0] + marked},
    }
    if in_font is not None:
        said['in_font'] = {'original': in_font[0], 'result': in_font[1]}
    return said


# what the record counts, and whether such a file can be
TOTALS = {
    'new: more in the font than there are, in both files': (counted(5, (0, 5), (1, 6)), False),
    'new: more in the font than there are, in the input': (counted(5, (0, 5), (1, 5)), False),
    'inherited: in the font, but there are none': (counted(0, (0, 0), (5, 5)), False),
    'inherited: one more in the font than there are': (counted(0, (4, 4), (5, 5)), False),
    'mixed: more in the font than there are, in the input': (counted(5, (3, 8), (4, 8)), False),
    'mixed: more in the font than there are, in the result': (counted(5, (3, 8), (3, 9)), False),
    'new: all in the font': (counted(5, (0, 5), (0, 5)), True),
    'new: some in the font': (counted(5, (0, 5), (0, 3)), True),
    'new: none in the font': (counted(5, (0, 5), None), True),
    'inherited: all in the font': (counted(0, (5, 5), (5, 5)), True),
    'inherited: some in the font': (counted(0, (5, 5), (2, 2)), True),
    'mixed: all in the font': (counted(5, (3, 8), (3, 8)), True),
    'mixed: some in the font': (counted(5, (3, 8), (1, 6)), True),
    'none at all': (counted(0, (0, 0), (0, 0)), True),
    'none at all, and nothing said of the font': (counted(0, (0, 0), None), True),
}


@pytest.mark.parametrize('case', TOTALS)
def test_those_in_the_font_are_some_of_all_soft_hyphens(verified: Any, case: str) -> None:
    """Each of the two groups of counts can fit on its own while both together can't be true of one file."""
    out, good = verified
    counts, can_be = TOTALS[case]
    say(out, {**{k: v for k, v in good.items() if k != 'in_font'}, **counts})
    assert lineendfont.proven(out) is can_be


def test_the_least_that_a_record_has_to_say(verified: Any) -> None:
    out, good = verified
    least = {'all_match': True, 'mismatches': 0, 'pdf_sha256': good['pdf_sha256']}
    say(out, {**least, 'unproven_pages': [20]})
    assert not lineendfont.proven(out)
    say(out, least)
    assert not lineendfont.proven(out)
    for count in (0, 1):  # 0: every one of its characters came with the input
        say(out, {**least, 'marked': count, 'verified': count, 'unproven_pages': []})
        assert lineendfont.proven(out)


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
        assert 'unsure' not in a.page(1) and 'unsure' not in b.page(1)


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
    # nor against the good result, which an approval can have been given for, nor as a copy of it that was edited by hand
    assert not approved(good, out)
    assert editedocr._differ(good, out, {1: 1}, out, False) == {1}


def marks_in(path: str) -> bool:
    return any(lineendfont.in_family(c['fontname']) for c in chars(path))


def larger(pdf: pikepdf.Pdf) -> None:
    """The first soft hyphen is one point larger than the text around it."""
    parts, at = hidden_shows(pdf)
    name, size = parts[at[0]].operands
    parts[at[0]] = pikepdf.ContentStreamInstruction([name, float(size) + 1], pikepdf.Operator('Tf'))
    put(pdf, parts)


@pytest.mark.parametrize(
    ('change', 'why'),
    [
        (larger, verifyhyphens.OTHER_SIZE),
        (glyphs(b'\0\0' * 0x102), 'its hidden character has no glyph of its own'),
        (meaning(b'<0058>'), 'its hidden character does not say soft hyphen'),
        (lambda pdf: visible(pdf, 0), 'the marked hyphen is not hidden OCR text'),
    ],
    ids=['another size', 'no glyph', 'it says X', 'visible'],
)
def test_a_damaged_character_on_a_page_with_corrected_words(
    tmp_path: Any, monkeypatch: Any, change: Callable[[pikepdf.Pdf], None], why: str
) -> None:
    """The input's words stand elsewhere there, so nothing is held against the hyphen that it had."""
    words, order = CORRECTIONS['first half']
    src = scan(tmp_path / 'src.pdf', page(words), ONE_P)
    log, good = apply(tmp_path, src, monkeypatch, **order)
    assert prove(src, good, log, [1])['all_match'] and lineendfont.proven(good)
    out = saved(good, tmp_path / 'damaged.pdf', change)
    section = prove(src, out, log, [1])
    assert why in [p['why'] for p in section['problems']], section['problems']
    assert verifyhyphens.changed_text([], section) == [1] and not lineendfont.proven(out)
    assert not approved(good, out)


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


def saved(pdf_path: str, path: Any, change: Callable[[pikepdf.Pdf], None] = lambda pdf: None) -> str:
    with pikepdf.open(pdf_path) as pdf:
        change(pdf)
        pdf.save(path)
    return str(path)


def test_a_copy_that_was_only_saved_again_keeps_the_approval(tmp_path: Any, written: Any) -> None:
    """The copy isn't proven. Its characters are those of the proven result, and nothing is wrong with any of them."""
    _src, _log, good = written
    copy = saved(good, tmp_path / 'copy.pdf')
    assert lineendfont.proven(good) and not lineendfont.proven(copy)
    assert approved(good, copy) and approved(copy, good) and approved(copy, saved(copy, tmp_path / 'again.pdf'))
    assert editedocr._differ(good, copy, {1: 1}, copy, False) == set()


def test_a_damaged_font_is_no_match_even_for_itself(tmp_path: Any, written: Any) -> None:
    _src, _log, good = written
    out = saved(good, tmp_path / 'out.pdf', glyphs(b'\0\0' * 0x102))
    assert not approved(out, shutil.copyfile(out, str(tmp_path / 'copy.pdf')))
    with ocrtext.Reader(out) as r:
        assert r.page(1)['unsure'] and 'administration' not in r.page(1)['all'], 'the hyphen is not simply gone'


# a PDF that comes back, damaged before it did: the input and the result hold the same. These leave a character that is right by itself, or none
NO_TRACE = {
    'the hyphen is back',
    'nothing stands there',
    'a font of another name',
    'another hyphen than the page prints',
    'another code',
}


@pytest.mark.parametrize('case', [k for k in TAMPERED if k not in NO_TRACE])
def test_a_damaged_character_that_comes_back_gets_no_proof(tmp_path: Any, written: Any, case: str) -> None:
    _src, _log, good = written
    back = saved(good, tmp_path / 'back.pdf', TAMPERED[case][0])
    out = saved(back, tmp_path / 'out.pdf')
    section, changed = judged(back, out, {})
    assert not section['all_match'] and changed == section['unproven_pages'] == [1], section
    assert not lineendfont.proven(out) and not approved(good, out)


def test_verify_itself_looks_at_what_the_input_had(tmp_path: Any, written: Any) -> None:
    src, _log, good = written
    out = saved(good, tmp_path / 'out.pdf')
    checks = verify(good, out)
    assert checks['scan_hyphens']['all_match'] and checks['text_pages_changed'] == [] and same_approval(src, out)
    back = saved(good, tmp_path / 'back.pdf', meaning(b'<0058>'))
    checks = verify(back, shutil.copyfile(back, out))
    assert checks['scan_hyphens']['mismatches'] == 2 and checks['text_pages_changed'] == [1]
    assert 'ocr_text_rewritten' not in checks and not lineendfont.proven(out)


def test_a_font_that_says_another_letter_is_never_read_as_the_hyphen(tmp_path: Any, written: Any) -> None:
    """Its map says X now. The input and the result agree on that, and a record that calls the file proven doesn't make a hyphen of it."""
    _src, _log, good = written
    back = saved(good, tmp_path / 'back.pdf', meaning(b'<0058>'))
    section, changed = judged(back, back, {})
    assert {p['why'] for p in section['problems']} == {'its hidden character does not say soft hyphen'}
    assert (section['mismatches'], section['in_font'], changed) == (2, {'original': 2, 'result': 2}, [1])
    forged = {'all_match': True, 'mismatches': 0, 'marked': 0, 'verified': 0, 'pdf_sha256': section['pdf_sha256']}
    say(back, forged)
    assert lineendfont.proven(back)
    page_chars = chars(back)
    assert lineendfont.mark_printed(back, 1, page_chars) is page_chars
    assert 'adminisX' in ocr.finished_flow(back, 1)
    with ocrtext.Reader(back) as r:
        assert 'adminisX' in r.page(1)['show'] and r.page(1)['unsure']
    assert not approved(good, back)


def test_a_clean_pdf_that_comes_back_is_proven_again(tmp_path: Any, written: Any) -> None:
    src, _log, good = written
    out = saved(good, tmp_path / 'out.pdf')
    section, changed = judged(good, out, {})
    assert section['all_match'] and changed == [] and 'unproven_pages' not in section
    assert (section['marked'], section['in_font']) == (0, {'original': 2, 'result': 2})
    assert lineendfont.proven(out) and same_approval(src, out)


@pytest.mark.parametrize(
    ('tag', 'why'),
    [
        (None, 'its text is not in the tag tree'),
        (D(S=N.P, ActualText='x'), 'a tag around it has spoken text or alt text of its own'),
    ],
)
def test_the_tag_over_a_character_that_came_back_counts_too(written: Any, tag: Any, why: str) -> None:
    _src, _log, good = written
    section = verifyhyphens.scan_section(good, good, {}, 1, lambda *_: tag)
    assert [p['why'] for p in section['problems']] == [why] * 2 and verifyhyphens.changed_text([], section) == [1]


def test_every_character_gone_without_a_record(tmp_path: Any, written: Any) -> None:
    """The input had two, the result has none and not even the font, and the log says nothing."""
    _src, _log, good = written

    def gone(pdf: pikepdf.Pdf) -> None:
        replace_first('[0 (-)] TJ')(pdf)
        replace_first('[0 (-)] TJ')(pdf)
        fonts = pdf.pages[0].obj.Resources.Font
        for name in [k for k, font in fonts.items() if lineendfont.family_font(font)]:
            del fonts[name]

    out = saved(good, tmp_path / 'out.pdf', gone)
    assert not lineendfont.used_in(out) and lineendfont.used_in(good)
    for log in ({}, {'found': 0, 'marked': 0, 'left': {}, 'written': []}):
        section = verifyhyphens.scan_section(good, out, log, 1, lambda *_: D())
        assert [p['why'] for p in section['problems']] == [verifyhyphens.GONE['hidden']] * 2
        assert verifyhyphens.changed_text([], section) == [1]
    with open(out + '.log.json', 'w', encoding='utf-8') as f:
        json.dump({}, f)
    checks = verify(good, out)
    assert checks['scan_hyphens']['mismatches'] == 2 and checks['text_pages_changed'] == [1]


# ------------------------------------------------------------------ every page is looked at, and a check that failed says so
def pages_of(path: str, out: Any, count: int, change: Callable[[pikepdf.Pdf], None] = lambda pdf: None) -> str:
    """The page as often as wanted, all with the same resources, which have a number of their own."""
    with pikepdf.open(path) as pdf:
        first = pdf.pages[0].obj
        first.Resources = pdf.make_indirect(first.Resources)
        for _ in range(count - 1):
            other = D(Type=N.Page, MediaBox=first.MediaBox, Resources=first.Resources, Contents=first.Contents)
            pdf.pages.append(pikepdf.Page(pdf.make_indirect(other)))
        change(pdf)
        pdf.save(out)
    return str(out)


def look(src: str, out: str, log: dict[str, Any], pages: int) -> tuple[verifyhyphens.Scan, dict[str, Any], list[int]]:
    found = verifyhyphens.read_scan(src, out, log, pages)
    section = verifyhyphens.scan_section(src, out, log, pages, lambda *_: D(), scan=found)
    return found, section, verifyhyphens.changed_text([], section)


def test_resources_are_asked_as_often_as_wanted() -> None:
    """Shared by pages and by forms, in a circle, and further down than anything draws: the answer stays the same."""
    with pikepdf.new() as pdf:
        named = pdf.make_indirect(D(Font=D(HL0=D(Type=N.Font, BaseFont=N.HiddenLineEnd))))
        without: set[Any] = set()
        assert [lineendfont.fonts_near(named, without) for _ in range(3)] == [True] * 3 and not without

        def form(resources: Any) -> Any:
            return pdf.make_stream(b'', Type=N.XObject, Subtype=N.Form, BBox=[0, 0, 1, 1], Resources=resources)

        deep = named
        for _ in range(12):
            deep = pdf.make_indirect(D(XObject=D(Fm=form(deep))))
        first, second = pdf.make_indirect(D(XObject=D())), pdf.make_indirect(D(XObject=D()))
        first.XObject.Fm, second.XObject.Fm = form(second), form(first)
        empty = pdf.make_indirect(D(Font=D(F1=D(Type=N.Font, BaseFont=N.Helvetica)), XObject=D(Fm=form(first))))
        assert [lineendfont.fonts_near(x, without) for x in (deep, first, empty, deep, None)] == [
            True,
            False,
            False,
            True,
            False,
        ]
        assert {first.objgen, second.objgen, empty.objgen} <= without and deep.objgen not in without
        without.clear()
        first.XObject.Named = form(named)
        assert [lineendfont.fonts_near(x, without) for x in (second, first, second, empty)] == [True] * 4
        # a form that draws itself, with resources that are written in place and have no number
        itself = form(D())
        itself.Resources = D(XObject=D(Fm=itself))
        assert [lineendfont.fonts_near(D(XObject=D(Fm=itself)), without) for _ in range(2)] == [False] * 2
        itself.Resources.XObject.Named = form(named)
        without.clear()
        assert [lineendfont.fonts_near(D(XObject=D(Fm=itself)), without) for _ in range(2)] == [True] * 2


@pytest.mark.parametrize('forms', [0, 2])
def test_an_unlogged_character_on_a_later_page_with_the_same_resources(
    tmp_path: Any, monkeypatch: Any, forms: int
) -> None:
    """The log names page 1. Pages 2 and 3 share its resources, or its forms' own, and nobody recorded theirs."""
    src = scan(tmp_path / 'src.pdf', GOOD, ONE_P, forms=forms)
    log, out = apply(tmp_path, src, monkeypatch)
    log = log['scan_hyphens']
    before, after = (pages_of(x, tmp_path / f'{i}.pdf', 3) for i, x in enumerate((src, out)))
    _found, section, changed = look(before, after, log, 3)
    named = {p['page'] for p in section['problems'] if p['why'] == verifyhyphens.NEW['hidden']}
    assert named >= {2, 3} and set(changed) >= {2, 3}
    assert look(before, after, {}, 3)[2] == [1, 2, 3]


def test_a_total_that_is_wrong_leaves_no_page_proven(tmp_path: Any, written: Any) -> None:
    """It names no page, so it can be any."""
    src, log, good = written
    before, after = (pages_of(x, tmp_path / f'{i}.pdf', 3) for i, x in enumerate((src, good)))
    rows_ = [{**row, 'page': page} for page in (1, 2, 3) for row in log['scan_hyphens']['written']]
    right = {**log['scan_hyphens'], 'marked': 6, 'written': rows_}
    found, section, changed = look(before, after, right, 3)
    assert section['all_match'] and changed == [] and sorted(found.line_ends()) == [1, 2, 3]
    for total in (5, 7, 0, None):
        found, section, changed = look(before, after, {**right, 'marked': total}, 3)
        (problem,) = section['problems']
        assert problem['page'] is None and 'way' not in problem
        assert changed == [1, 2, 3] and found.line_ends() == {}
    for page_ in (0, 4, -1, '2', None, True):
        found, section, changed = look(
            before, after, {**right, 'written': [{**rows_[0], 'page': page_}, *rows_[1:]]}, 3
        )
        assert changed == [1, 2, 3] and found.line_ends() == {}, page_


def test_a_page_that_cannot_be_read_has_no_proof(tmp_path: Any, written: Any) -> None:
    """Nobody recorded anything there, and what stands there is not known. The other pages keep their proof."""
    src, log, good = written

    def broken(pdf: pikepdf.Pdf) -> None:
        pdf.pages[1].obj.Contents = pdf.make_stream(b'BT /HL0 Tf [0 <0101>] TJ ET')

    before, after = pages_of(src, tmp_path / 'a.pdf', 2), pages_of(good, tmp_path / 'b.pdf', 2, broken)
    found, section, changed = look(before, after, log['scan_hyphens'], 2)
    assert [(p['page'], p['why']) for p in section['problems']] == [(2, verifyhyphens.UNREADABLE)]
    assert changed == [2] and list(found.line_ends()) == [1]


def test_another_number_of_pages_is_no_proof(tmp_path: Any, written: Any) -> None:
    src, log, good = written
    after = pages_of(good, tmp_path / 'b.pdf', 2)
    found, section, changed = look(src, after, log['scan_hyphens'], 1)
    assert [p['why'] for p in section['problems']] == ['the PDF has more or fewer pages than the original']
    assert changed == [1] and found.line_ends() == {}


def test_two_readings_of_a_page_that_do_not_fit_are_no_proof(tmp_path: Any, written: Any) -> None:
    """The input and the result are the same file: the characters that only one reader finds are missed in both."""
    _src, _log, good = written

    def half(pdf: pikepdf.Pdf) -> None:
        hidden_font(pdf).DescendantFonts[0].FontDescriptor.FontName = N('/Another')

    back = saved(good, tmp_path / 'back.pdf', half)
    _found, section, changed = look(back, back, {}, 1)
    assert [p['why'] for p in section['problems']] == [verifyhyphens.APART] and changed == [1]


@pytest.mark.parametrize('part', ['ToUnicode', 'W'])
def test_a_font_that_says_two_things_of_a_code(tmp_path: Any, written: Any, part: str) -> None:
    """Which of them a reader takes is not known."""
    _src, _log, good = written

    def twice(pdf: pikepdf.Pdf) -> None:
        font = hidden_font(pdf)
        if part == 'W':
            font.DescendantFonts[0].W = A([*font.DescendantFonts[0].W, 0x0101, A([333])])
        else:
            said = font.ToUnicode.read_bytes()
            font.ToUnicode.write(said.replace(b'<0101> <00AD>', b'<0101> <0058>\n<0101> <00AD>'))

    back = saved(good, tmp_path / 'back.pdf', twice)
    _found, section, changed = look(back, back, {}, 1)
    assert {p['why'] for p in section['problems']} == {lineendfont.NO_FONT} and changed == [1]
    assert not approved(good, back)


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
