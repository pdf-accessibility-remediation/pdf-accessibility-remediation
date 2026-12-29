"""Pages whose page label isn't the number they print are cited by the printed one, or by none (lib/pagenums.py disputed()): in apply.py's log, verify.py, the
reports and the review page. The PDF's own labels, and what decides about page numbers, stay as they are. A made-up book whose front matter is labelled one ahead."""

import json, os

import pikepdf
import pytest

from lib import intakerows, pagenums
from review import core
from test_band_rules import apply, book
from test_hidden_lines_list import drawn
from test_hyphens import run

ROMAN = ['', 'i', 'ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii']
PRINTS = {p: ROMAN[p - 1] for p in (4, 6, 7, 9, 11)} | {
    p: str(p - 12) for p in range(14, 25)
}  # PDF 1 to 12 are labelled i to xii, the rest 1 to 12
SAYS = {4: 'iii', 6: 'v', 7: 'vi', 9: 'viii', 11: 'x'} | dict.fromkeys((1, 2, 3, 5, 8, 10, 12), '')


@pytest.fixture(scope='module')
def ahead(tmp_path_factory):
    d = tmp_path_factory.mktemp('ahead')
    pages = [
        [(0, 'Body text of the page.', 72, 600, None)] + ([('art', PRINTS[p], 290, 30, None)] if p in PRINTS else [])
        for p in range(1, 25)
    ]
    path = book(str(d / 's.pdf'), pages, [('P', p, [0]) for p in range(1, 25)])
    D = pikepdf.Dictionary
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.Root.PageLabels = D(Nums=pikepdf.Array([0, D(S=pikepdf.Name.r), 12, D(S=pikepdf.Name.D)]))
        pdf.save(path, deterministic_id=True)
    return path


def labels(path):
    with pikepdf.open(path) as pdf:
        return [str(p.label) for p in pdf.pages]


def test_the_run_and_the_report_cite_the_printed_number(ahead, tmp_path, monkeypatch):
    log, out = apply(
        tmp_path,
        ahead,
        [{'label': 'never there', 'regex': 'nothing like it', 'band': 'top', 'type': 'Pagination'}],
        monkeypatch,
    )
    assert pagenums.says(log) == SAYS
    R, A_ = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A_.mkdir()
    (R / 'workorder.json').write_text('{"notes_for_reviewer": "-"}')
    pdf = str(R / 'book.pdf')
    run('apply.py', ahead, R / 'workorder.json', pdf)
    run('verify.py', ahead, pdf)
    with open(pdf + '.log.json', encoding='utf-8') as f:
        log = json.load(f)
    log.setdefault('links_unnamed', []).extend({'page': p} for p in (4, 5, 14))
    core.save(pdf + '.log.json', log)
    run('report.py', R, A_, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    rec = core.load(str(R / 'record.json'))
    assert [l.split(':')[0] for l in md.splitlines() if 'This link has no name' in l] == [
        '- PDF 4 (printed iii)',
        '- PDF 5',
        '- PDF 14 (printed 2)',
    ]
    assert pagenums.says(rec['verify']) == SAYS and labels(pdf) == labels(ahead) == ROMAN[1:] + [
        str(n) for n in range(1, 13)
    ]
    from report_html import labels_of

    got = labels_of(str(R), rec)
    assert (got[4], got[5], got[14]) == ('iii', '', '2')
    assert core.label_says(str(R)) == SAYS  # "Review again" of a finished run


def test_a_book_whose_labels_are_right_has_nothing_new_in_its_files(ahead, tmp_path, monkeypatch):
    path = str(tmp_path / 'right.pdf')
    D = pikepdf.Dictionary
    with pikepdf.open(ahead) as pdf:
        pdf.Root.PageLabels = D(
            Nums=pikepdf.Array([0, D(P=pikepdf.String('Cover')), 1, D(S=pikepdf.Name.r), 12, D(S=pikepdf.Name.D)])
        )
        pdf.save(path)
    log, out = apply(tmp_path, path, [], monkeypatch)
    run('verify.py', path, out)
    with open(str(out) + '.verify.json', encoding='utf-8') as f:
        assert 'disputed' not in json.load(f)['page_numbers'] and 'label_says' not in log


def test_the_trial_run_carries_it_to_the_review_page(tmp_path):
    os.makedirs(tmp_path / '_audit')
    got = core.trial_result({'label_says': {'10': 'ix', '11': ''}}, 1, None)
    core.save(str(tmp_path / '_audit' / 'dryrun.json'), got)
    assert core.label_says(str(tmp_path)) == {10: 'ix', 11: ''} and 'label_says' not in core.trial_result({}, 1, None)
    assert core._index({'page_map': ['10|x|…']})[0] == {10: 'x'}  # what the rules and the automatic decisions are given


def test_the_review_page_says_the_printed_number(tmp_path, monkeypatch):
    say = "[pg(10, 'x'), pg(11, 'xi'), pg(12, 'xii'), pdfPage(10, 'x'), pdfPage(11, 'xi'), pdfPage(12, 'xii'), pdfPage(13, null)]"
    assert drawn(tmp_path, monkeypatch, say, label_says={'10': 'ix', '11': ''}) == [
        'PDF p. 10 (printed ix)',
        'PDF p. 11',
        'PDF p. 12 (printed xii)',
        'PDF 10 (printed ix)',
        'PDF 11',
        'PDF 12 (printed xii)',
        'PDF 13',
    ]


def test_the_lists_of_a_review_and_the_note_of_a_table_say_it_too(tmp_path):
    """A decision is saved with the file's own label ("x"); the page prints "ix", and no number that could be told on PDF 11."""
    from lib import autoclear
    from report_html import review_card

    ds = [
        {
            'id': f'alt:{p}',
            'kind': 'Alt Text',
            'label': f'Figure {p}',
            'page': p,
            'page_label': lab,
            'status': 'approved',
        }
        for p, lab in ((10, 'x'), (11, 'xi'), (12, 'xii'))
    ]
    auto = {
        'id': 'artifacts.text_rules:0',
        'rule': autoclear.NUMBERS,
        'label': 'Page Numbers',
        'pages': list(range(9, 16)),
        'evidence': [],
    }
    rec = {
        'review': {
            'session': '001',
            'sessions': [{'id': '001', 'status': 'applied', 'counts': {'approved': 3}}],
            'decisions': ds,
            'workorder': {autoclear.KEY: [auto]},
        },
        'verify': {'page_numbers': {'disputed': {'10': 'ix', '11': '', '15': 'xiv'}}},
    }
    html = ''.join(review_card(str(tmp_path), rec))
    assert [f'<td>{x}</td>' in html for x in ('PDF 10 (printed ix)', 'PDF 11', 'PDF 12 (printed xii)')] == [True] * 3
    assert (
        '<td>PDF 9, PDF 10 (printed ix), PDF 11, PDF 12 (printed xii), PDF 13, PDF 14, PDF 15 (printed xiv)</td>'
        in html
        and 'printed x)' not in html
        and 'printed xi)' not in html
    )
    ts = [
        {
            'obj': f'{p} 0',
            'page': p,
            'rows': 3,
            'cols': 2,
            'first_rows': ['Word | Meaning'],
            **({'may_continue': {'obj': f'{p - 1} 0'}} if p > 10 else {}),
        }
        for p in (10, 11, 12)
    ]
    dg = {'source': {'pages': 20}, 'page_map': ['10|x|…', '11|xi|…', '12|xii|…'], 'tables': ts}
    wo = {
        'tables': [
            {'obj': '10 0', 'header_rows': 1},
            {'obj': '11 0', 'header_rows': 1},
            {'obj': '12 0', 'header_rows': 2},
        ]
    }

    def notes(printed):
        return [' '.join(it['context'].get('notes') or []) for it in core.build_items(wo, dg, printed=printed)]

    was, now = notes(None), notes({10: 'ix', 11: ''})
    assert (
        'the table on PDF 10 (printed x) ends' in was[1]
        and 'the table on PDF 10 (printed ix) ends' in now[1]
        and 'the table on PDF 11 ends' in now[2]
    )
    assert '(PDF 10, 11 (printed x, xi))' in was[0] and '(PDF 10, 11)' in now[0] and '(PDF 12 (printed xii))' in now[0]
    add = {
        t['target']: ' '.join(t['context'].get('notes') or [])
        for t in core.addable({}, dg, printed={10: 'ix'})['tables']
    }
    assert 'the table on PDF 10 (printed ix) ends' in add['11 0']


def test_a_list_of_pages_with_an_unknown_number_names_none():
    assert (
        intakerows.spell([10, 11, 12], {10: 'ix', 11: 'x', 12: 'xi'}) == 'PDF 10 to 12 (printed ix to xi)'
        and intakerows.spell([10, 11, 12], {10: 'ix', 11: '', 12: 'xi'}) == 'PDF 10 to 12'
    )
