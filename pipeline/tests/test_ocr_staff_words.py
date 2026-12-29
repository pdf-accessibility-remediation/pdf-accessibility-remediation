"""test_ocr_staff_words.py: what staff read about the OCR text on the review page and in review.md (#224): the words the AI gave no reading for and
where to add one, the order of the OCR word cards, the pages the Finish dialog names, who read each word, and how a difference is said without
percentages of a "character error rate". The page's own functions run through node or macOS's jsc, as in test_review_views.py. Invented words only.

    python -m pytest tests/test_ocr_staff_words.py -q
"""

import os, re, sys, json, subprocess
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import glance as G  # noqa: E402
from review import core  # noqa: E402
from test_dates import js_runner, js_file_cmd  # noqa: E402

PAGE = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()


def func(name):
    return re.search(r'^function ' + name + r'\(.*?^\}', PAGE, re.M | re.S).group(0)


def line(start):
    return next(x for x in PAGE.splitlines() if x.startswith(start))


def js(code, calls, folder):
    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    code += '\n(typeof print === "function" ? print : console.log)(JSON.stringify([' + ', '.join(calls) + ']));'
    out = subprocess.run(js_file_cmd(code, folder), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# ------------------------------------------------------------------ the review page
def test_the_ocr_section_leads_to_the_words_without_a_reading(tmp_path):
    code = (
        '\n'.join(line(s) for s in ('function fmtN(', 'const plural = '))
        + '\nlet OCR_ONLY = false, finished = false, left = 1204; const addTargets = k => k === "ocr_words" ? Array(left) : [];\n'
        + func('unreadLine')
    )
    many, one, none, done, ocr = js(
        code,
        [
            'unreadLine()',
            '(left = 1, unreadLine())',
            '(left = 0, unreadLine())',
            '(left = 3, finished = true, unreadLine())',
            '(finished = false, OCR_ONLY = true, unreadLine())',
        ],
        tmp_path,
    )
    assert (
        '1,204 words that look misread have no reading.' in many and 'data-add-kind="ocr_words">Show them</a>' in many
    )
    assert '1 word that looks misread has no reading.' in one and '>Show it</a>' in one
    assert none == done == ocr == ''  # nothing to add to: no line
    assert (
        "document.getElementById('ocrUnread'); if (un) un.innerHTML = unreadLine();" in PAGE
    )  # and it counts down as readings are added


def test_the_finish_dialog_names_ten_pages_and_counts_the_rest(tmp_path):
    got = js(
        line('const plural = ')
        + '\n'
        + func('pdfList')
        + '\nconst ps = n => Array.from({length: n}, (_, i) => i + 1);',
        [
            'pdfList([4])',
            'pdfList([4, 9])',
            'pdfList([4, 9, 12])',
            'pdfList(ps(10)).slice(-17)',
            'pdfList(ps(11)).slice(-24)',
            'pdfList(ps(14)).slice(-25)',
            'pdfList([1, 2, 3], true)',
            'pdfList(ps(14), true).slice(-22)',
        ],
        tmp_path,
    )
    assert got == [
        'PDF 4',
        'PDF 4 and PDF 9',
        'PDF 4, PDF 9 and PDF 12',
        ' PDF 9 and PDF 10',
        ' PDF 10 and 1 other page',
        ' PDF 10 and 4 other pages',
        'PDF 1, PDF 2, PDF 3 and other pages',
        'PDF 10 and other pages',
    ]


def test_an_approval_that_came_back_says_so(tmp_path):
    code = (
        'const VERDICT_LABEL = {approved: "Approved"}, OCR = {}, fmtDay = v => "DAY " + v, langName = x => x;\n'
        + PAGE[PAGE.index('const verdictWho = ') : PAGE.index('const verdictName = ')]
    )
    v = {
        'verdict': 'approved',
        'reviewer': 'Lee',
        'date': '2026-12-01',
        'reason': 'compared',
        'returned': {'ended': 'E', 'page': 12, 'date': 'R', 'reviewer': 'Ana'},
    }
    back, plain = js(
        code,
        [
            f'verdictText({json.dumps(v)})',
            f'verdictText({json.dumps({k: x for k, x in v.items() if k != "returned"})})',
        ],
        tmp_path,
    )
    assert (
        back
        == plain
        + '. Ended on DAY E by a correction of PDF 12, and back in force on DAY R: Ana removed the correction before it was written into the PDF'
    )


def test_the_page_keeps_an_opened_card_and_clears_a_stale_message():
    assert (
        '...ocrShown])]' in PAGE and 'ocrShown.add(n);' in PAGE
    )  # "Show Another Page": a redraw keeps the card, in page order
    assert (
        "if (rv.value.trim()) solved('name');" in PAGE
        and "rv.focus(); msg('Enter your name as the reviewer first.', true, true, 'name');" in PAGE
    )
    assert "' of ' + all + ' cards reviewed'" in PAGE


# ------------------------------------------------------------------ the cards
def test_ocr_word_cards_come_last_in_check_first_the_most_frequent_first():
    words = [('rare', 1, 3), ('often', 90, 40), ('some', 12, 8)]
    dg = {
        'source': {'pages': 100},
        'ocr_words': [{'id': i, 'text': t, 'count': n, 'pages': [p]} for i, (t, n, p) in enumerate(words, 1)],
    }
    wo = {
        'ocr_words': [{'id': i, 'text': t, 'reads': t + 'ā'} for i, (t, _, _) in enumerate(words, 1)],
        'deferrals': [{'what': 'whole book', 'pages': []}],
    }
    its = core.build_items(wo, dg, [])
    got = core.order(its)
    assert [it['before'] for it in got if it['key'] == 'ocr_words'] == ['often', 'some', 'rare'] and [
        it['key'] for it in got
    ][-3:] == ['ocr_words'] * 3
    assert line('const MOST_FIRST = ').startswith(
        'const MOST_FIRST = new Set([' + ', '.join(map(str, sorted(core.MOST_FIRST))) + '])'
    )  # the page sorts the same groups


# ------------------------------------------------------------------ review.md
def test_review_md_says_who_read_each_word_and_which_have_no_reading(tmp_path):
    from test_ocr_word_pieces import layer, run

    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    src = layer(
        str(tmp_path / 'src.pdf'), [['the'] * 10] * 2 + [['nibbiina', 'viid', 'rajii', 'odd', 'odder', 'odder']]
    )
    word = lambda i, t, r, n=1: {'id': i, 'text': t, 'reads': r, 'count': n}
    ai = {
        'schema': 'workorder/0.2',
        'source': {'file': 'src.pdf'},
        'ocr_words': [word(1, 'nibbiina', 'nibbāna'), word(2, 'viid', 'vād')],
    }
    wo = {**ai, 'ocr_words': [word(1, 'nibbiina', 'nibbāna'), word(2, 'viid', 'vāda'), word(3, 'rajii', 'rājā')]}
    dg = {
        'source': {'file': 'src.pdf', 'pages': 1},
        'ocr_words': [
            {'id': i, 'text': t, 'count': n, 'pages': [1]}
            for i, (t, n) in enumerate([('nibbiina', 1), ('viid', 1), ('rajii', 1), ('odd', 1), ('odder', 2)], 1)
        ],
    }
    for d, name, x in (
        (R, 'workorder.json', wo),
        (R, 'review.json', {'reviewer': 'Kim', 'date': '2026-12-01'}),
        (R, 'workorder.ai.json', ai),
        (A, 'digest.json', dg),
    ):
        (d / name).write_text(json.dumps(x), encoding='utf-8')
    run('apply.py', src, R / 'workorder.json', R / 'book.pdf')
    run('verify.py', src, R / 'book.pdf')
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    for s in (
        '| nibbiina | nibbāna | AI | 1 |',
        '| viid | vāda | AI, changed by a person | 1 |',
        '| rajii | rājā | Added by a person | 1 |',
        'and a person changed or added some of the readings in review',
        '- 2 forms have no reading, the most frequent first: "odder" (2 places, first: PDF 1); "odd" (1 place: PDF 1). A person can add a reading on the review page.',
    ):
        assert s in md, s


def test_a_difference_is_said_in_characters():
    got = [G.differ_words(x) for x in (0, 0.0005, 0.0006, 0.0094, 0.0095, 0.08, 0.994, 0.999, 1, 1.7)]
    assert (
        got
        == ['almost no characters differ'] * 2
        + [
            'about 1 in 1,000 characters differ',
            'about 9 in 1,000 characters differ',
            'about 1 in 100 characters differ',
            'about 8 in 100 characters differ',
            'about 99 in 100 characters differ',
        ]
        + ['almost none of the characters match'] * 3
    )


def test_an_ended_approval_names_its_pages_once():
    r = {'pages': [3, 9], 'on': [3], 'action': 'saved', 'more': [{'action': 'edited', 'pages': [9]}]}
    assert (
        G.ocr_ended_words(r)
        == 'the approval no longer covers PDF 3, PDF 9 (corrections of the OCR text): these pages require a new approval'
    )
    two = G.ocr_ended_words({**r, 'more': [{'action': 'text changed', 'pages': [9]}]})
    assert '(a correction of the OCR text: PDF 3; other text attached: PDF 9)' in two


@pytest.mark.parametrize('title, key', [(f'9. {t}', k) for t, k in zip((G.LEFT_TITLE, *G.OLD_TITLES), G.LEFT_KEYS)])
def test_the_list_deferred_by_the_pipeline_is_found_under_its_old_names_too(title, key):
    from lib import sections as S

    rec = {
        'document': {'file': 'b.pdf', 'pages': 9},
        'apply': {'deferred': [{'what': 'caption', 'page': 4}]},
        'verify': {},
        'workorder': {},
        'sections_version': S.VERSION,
        'sections': [{'n': 9, 'title': title, 'level': 3, 'anchor': '9-' + key, 'key': key, 'items': []}],
    }
    got = G.glance(rec, None, {}, [], sections=rec['sections'])
    x = next(x for x in got['issues'] if x['kind'] == 'executor')
    assert x['where']['anchor'] == '9-' + key
