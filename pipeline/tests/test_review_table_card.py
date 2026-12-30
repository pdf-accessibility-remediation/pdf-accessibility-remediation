"""The card of a table read from a scan, when the table goes on over several pages: its name, its pictures and its notes. The page's own functions run
through node or macOS's jsc."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_review_views import PAGE, cut, run_js


def run(tmp_path, body):
    part = PAGE[PAGE.index('const stParts = ') : PAGE.index('function stStatus(')]
    stubs = """
const P = typeof print === 'function' ? print : console.log, esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;'), PAGE_LABELS = {}, printedNo = (n, l) => l;
const pageWords = (n, l) => 'PDF ' + n + (l && l !== String(n) ? ' (printed ' + l + ')' : '');
const row = p => [{ text: 'x', bbox: [0, 0, 1, 1], page: p }], crop = (p, rows) => ({ page: p, crop: 'p' + p + '.png', crop_box: [0, 0, 9, 9], ...(rows ? { rows } : {}) });
const old = { page: 30, page_label: '30', offer: { page: 30, crop: 'a.png', crop_box: [0, 0, 9, 9], rows: [row(), row(), row()] } };
const many = rows => ({ page: 30, page_label: '30', label: 'Table on PDF 30–32', offer: { page: 30, pages: [30, 31, 32], crop: 'p30.png', crop_box: [0, 0, 9, 9], rows: [0, 1, 2, 3, 4].map(() => row()), parts: rows.map((r, i) => crop(30 + i, r)) } });
"""
    return run_js(stubs + part + body, tmp_path)


def test_an_offer_of_one_page_is_shown_as_before(tmp_path):
    r = run(
        tmp_path,
        'P(JSON.stringify([stMany(old), stShots(old), stLeft(old), stName(old), stPartOf(old, 2), stMany({ ...old, offer: { ...old.offer, parts: [crop(30)] } })]));',
    )
    assert r[0] is False and [x['crop'] for x in r[1]] == ['a.png']
    assert r[2:] == ['Left as ordinary text', 'PDF 30', 0, False]


def test_a_table_over_three_pages_has_every_picture_in_order(tmp_path):
    r = run(
        tmp_path,
        """const t = many([null, null, null]); t.offer.parts.reverse(); const out = [stMany(t), stShots(t).map(x => x.crop), stName(t), stLeft(t)]; PAGE_LABELS[30] = '18'; PAGE_LABELS[32] = '20'; out.push(stName(t)); P(JSON.stringify(out));""",
    )
    assert r[:4] == [True, ['p30.png', 'p31.png', 'p32.png'], 'Table on PDF 30–32', 'Not one table']
    assert '30–32' in r[4] and '18–20' in r[4]


def test_a_read_row_is_marked_on_its_own_page_or_nowhere(tmp_path):
    r = run(
        tmp_path,
        """const at = rows => [0, 1, 2, 3, 4].map(i => stPartOf(many(rows), i)); P(JSON.stringify([at([[0, 2], [2, 3], [3, 5]]), at([[0, 1], [2, 2], [3, 4]]), at([null, null, null]), at([[0, 2], null, [3, 5]])]));""",
    )
    assert r[0] == r[1] == [0, 0, 1, 2, 2] and set(r[2]) == {-1} and set(r[3]) == {-1}


def test_the_header_rows_of_a_joined_table_are_fixed(tmp_path):
    """The later pages repeat them. Another number would be refused when the review is finished."""
    r = run(
        tmp_path,
        """const t = { ...many([[0, 2], [2, 4], [4, 5]]), target: 't-30-1' }; P(JSON.stringify([stFixed(old), stFixed(t), stFixedWhy({ header_rows: 1 }), stFixedWhy({ header_rows: 2 })]));""",
    )
    assert r[:2] == ['', ' readonly aria-describedby="sthr-t-30-1"']
    assert r[2:] == [
        "The later pages print this header row again, so the number of header rows can't be changed here.",
        "The later pages print these header rows again, so the number of header rows can't be changed here.",
    ]
    assert PAGE.count('stFixed(t)') == 1 and PAGE.count('stFixedWhy(o)') == 1


def test_the_words_of_a_note_go_in_as_text():
    part = cut('function sayInto(box, words) {')
    assert 'textContent' in part and 'innerHTML' not in part and 'insertAdjacentHTML' not in part
    assert PAGE.count("sayInto(body.querySelector('.st-notes'), o.notes)") == 1
    assert PAGE.count("sayInto(li.querySelector('.tp-note'), t.offer.text_note)") == 1
    assert PAGE.index('id="scan-tables"') < PAGE.index('id="text-pages"')  # the table is offered first
    assert 'fmtWhen' not in PAGE


def test_the_pictures_and_the_name_are_elements_and_text():
    part = cut('function stShot(p, many) {') + cut('function stName(t) {')
    assert "sgEl('img'" in part and 'innerHTML' not in part and "'<" not in part
    for name in ('data-opens', 'data-page', 'data-lab', 'data-part', 'aria-label', 'tabindex', 'title', 'role'):
        assert name in part, name  # what opens the picture larger, and what the keyboard needs
    assert "d.querySelector('.st-name').textContent = stName(t)" in PAGE
