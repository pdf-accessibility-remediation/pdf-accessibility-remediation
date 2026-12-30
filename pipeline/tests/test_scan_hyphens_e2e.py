"""test_scan_hyphens_e2e.py: a scanned page's broken words through apply.py, verify.py and report.py, one after the other: each step reads what
the one before really wrote. Made-up lines on made-up pages, no book content, no veraPDF.

    python -m pytest tests/test_scan_hyphens_e2e.py -q
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pikepdf
import pytest

from test_band_whole_lines import report
from test_scan_hyphens import ONE_P, PIPE, SECOND, FIRST, apply, assert_same_page, line, marks, same_approval, scan

ROW = 'Soft hyphens on scanned pages: each one at its line end'
# two broken words of the hidden OCR text
CONTENT = (
    line(0, FIRST, 600)
    + line(1, SECOND, 587)
    + line(2, '(The keeper of the har-) Tj', 560)
    + line(3, '(bor wrote it down.) Tj', 547)
)
TREE = [*ONE_P, ('P', 1, [2, 3])]


def verify(before: str, after: str) -> dict[str, Any]:
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), before, after],
        env={**os.environ, 'VERAPDF': 'off'},
        capture_output=True,
        check=True,
        cwd=PIPE,
    )
    return json.loads(Path(after + '.verify.json').read_text(encoding='utf-8'))


def reported(folder: Path, log: dict[str, Any], checks: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    folder.mkdir()
    kept = {k: checks[k] for k in ('hyphens', 'scan_hyphens', 'actual_text_spans') if k in checks}
    return report(folder, [], {k: log[k] for k in ('hyphens', 'scan_hyphens')}, checks=kept)


@pytest.mark.parametrize('forms', [0, 1], ids=['the page itself', 'a form'])
def test_the_marks_are_written_found_again_and_counted_once(tmp_path: Path, monkeypatch: Any, forms: int) -> None:
    src = scan(tmp_path / 'src.pdf', CONTENT, TREE, forms=forms)
    log, out = apply(tmp_path, src, monkeypatch)
    written = log['scan_hyphens']['written']
    assert [(r['a'], r['b'], r['counted']) for r in written] == [
        ('adminis', 'tration', 'ocr_invisible'),
        ('har', 'bor', 'ocr_invisible'),
    ]
    assert len(marks(out)) == 2
    assert_same_page(
        src, out, log
    )  # the look, the characters and the approval of the OCR text (review/ocrcover.py judge)

    checks = verify(src, out)
    assert same_approval(src, out)
    scanned = checks['scan_hyphens']
    assert scanned['all_match'] and (scanned['marked'], scanned['verified'], scanned['problems']) == (2, 2, [])
    assert scanned['counted_as_left'] == {'ocr_invisible': 2}
    assert checks['pixel_pages_differing'] == checks['text_pages_changed'] == []

    md, rec = reported(tmp_path / 'good', log, checks)
    (said,) = [x for x in md.splitlines() if x.startswith('Line-end hyphens')]
    words = checks['hyphens']['line_end_words']
    assert (
        f'0 of {words} words broken' in said
        and '; 2 on scanned pages have their hidden hyphens replaced by soft hyphens at the same place' in said
    )
    assert 'left as printed' not in said and words == 2
    (row,) = [x for x in md.splitlines() if x.startswith(f'| {ROW} |')]
    assert 'OK' in row and '2 of 2 marked hyphens found' in row
    assert 'Marks for Broken Words' not in md and not [x for x in rec['glance']['issues'] if x['src'] == f'check:{ROW}']


@pytest.mark.parametrize('forms', [0, 1], ids=['the page itself', 'a form'])
def test_a_mark_moved_to_the_same_word_further_on_reaches_the_person(
    tmp_path: Path, monkeypatch: Any, forms: int
) -> None:
    """The same word is broken twice, and only the first break can be marked: its second half stands right below, the other's far away."""
    shows = '(This is the adminis) Tj (-) Tj 0 -13 Td (tration today.) Tj 0 -13 Td (This is the adminis) Tj (-) Tj 0 -71 Td (tration today.) Tj'
    src = scan(tmp_path / 'src.pdf', line(0, shows, 680), [('P', 1, [0])], forms=forms)
    log, out = apply(tmp_path, src, monkeypatch)
    (row,) = log['scan_hyphens']['written']
    assert row['char'] == len('This is the adminis') and verify(src, out)['scan_hyphens']['all_match']
    replaced = marks(out)
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        page = pdf.pages[0]
        owner = page.Resources.XObject.Fm0 if forms else page
        parts = list(pikepdf.parse_content_stream(owner))
        (second,) = (i for i, x in enumerate(parts) if str(x.operator) == 'Tj' and bytes(x.operands[0]) == b'-')
        begin = next(i for i, x in enumerate(parts) if str(x.operator) == 'Tf' and str(x.operands[0]) == '/HL0')
        hidden, plain = parts[begin : begin + 3], parts[second]
        moved = [*parts[:begin], plain, *parts[begin + 3 : second], *hidden, *parts[second + 1 :]]
        data = pikepdf.unparse_content_stream(moved)
        if forms:
            owner.write(data)
        else:
            page.obj.Contents = pdf.make_stream(data)
        pdf.save(out)
    checks = verify(src, out)
    found = checks['scan_hyphens']
    assert (found['all_match'], found['verified'], marks(out)) == (False, 0, replaced)
    assert [p['why'] for p in found['problems']] == ['the marked hyphen is another one than the one recorded']
    assert checks['text_pages_changed'] == [1] and not same_approval(src, out)
    md, rec = reported(tmp_path / 'moved', log, checks)
    assert 'soft hyphens marked on scanned pages.**' in md and 'Marks for Broken Words' in md
    (finding,) = [x for x in rec['glance']['issues'] if x['src'] == f'check:{ROW}']
    assert finding['pages'] == [1] and finding['topic'] == 'OCR and Text'


def test_a_soft_hyphen_that_is_lost_afterwards_reaches_the_person(tmp_path: Path, monkeypatch: Any) -> None:
    src = scan(tmp_path / 'src.pdf', CONTENT, TREE, forms=1)
    log, out = apply(tmp_path, src, monkeypatch)
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        form = pdf.pages[0].Resources.XObject.Fm0
        parts = list(pikepdf.parse_content_stream(form))
        begin = next(i for i, x in enumerate(parts) if str(x.operator) == 'Tf' and str(x.operands[0]) == '/HL0')
        parts[begin : begin + 3] = pikepdf.parse_content_stream(pdf.make_stream(b'[0 (-)] TJ'))
        form.write(pikepdf.unparse_content_stream(parts))
        pdf.save(out)
    checks = verify(src, out)
    assert len(marks(out)) == checks['scan_hyphens']['verified'] == 1 and not checks['scan_hyphens']['all_match']
    assert checks['text_pages_changed'] == [1]
    md, rec = reported(tmp_path / 'bad', log, checks)
    assert (
        '; 1 on scanned pages has its hidden hyphen replaced' in md
        and '; 1 is left as printed (1 is in OCR text)' in md
    )
    assert 'soft hyphens marked on scanned pages.**' in md and 'Marks for Broken Words' in md
    (finding,) = [x for x in rec['glance']['issues'] if x['src'] == f'check:{ROW}']
    assert finding['pages'] == [1] and finding['topic'] == 'OCR and Text'
