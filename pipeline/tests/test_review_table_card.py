"""The card of a table read from a scan, when the table goes on over several pages: its name, its pictures and its notes. The page's own functions run
through node or macOS's jsc."""

import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_review_views import PAGE, cut, run_js


def run(tmp_path, body, given=''):
    part = PAGE[PAGE.index('const stParts = ') : PAGE.index('function stStatus(')]
    part = part.replace('for (const t of SCANT)', given + '\nfor (const t of SCANT)')
    stubs = """
const finished = false, tc = x => x, drop = id => { state.additions = state.additions.filter(a => aid(a) !== id); }, aid = a => 'add:' + a.kind + ':' + a.target;
const SCANT = [], state = { additions: [] }, added = t => state.additions.find(a => aid(a) === t.id), saved = [], persist = () => saved.push(1), nav = persist, progress = persist, renderScanTables = persist;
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
    part = cut('function stShot(p, many, done) {') + cut('function stName(t) {')
    assert "sgEl('img'" in part and 'innerHTML' not in part and "'<" not in part
    for name in ('data-opens', 'data-page', 'data-lab', 'data-part', 'aria-label', 'tabindex', 'title', 'role'):
        assert name in part, name  # what opens the picture larger, and what the keyboard needs
    assert "d.querySelector('.st-name').textContent = stName(t)" in PAGE


# ---- a page whose picture is missing
DAMAGED = """const cases = [p => { delete p.crop_box; }, p => { p.crop_box = null; }, p => { p.crop_box = [0, 0, 9]; }, p => { p.crop_box = [9, 0, 9, 9]; }, p => { p.crop_box = [0, 9, 9, 0]; },
  p => { p.crop_box = [0, 0, NaN, 9]; }, p => { p.crop_box = ['0', '0', '9', '9']; }, p => { delete p.crop; }];
const three = () => ({ ...many([[0, 2], [2, 4], [4, 5]]), id: 'add:scan_table:t-30-1', target: 't-30-1' });
"""


def test_a_damaged_part_never_makes_it_a_table_of_one_page(tmp_path):
    r = run(
        tmp_path,
        DAMAGED
        + """const look = t => { stSeen[t.id] = [true, true, true]; return [stMany(t), stShots(t).map(p => p.page), stLeft(t), stFixed(t) !== '', stReady(t), stName(t), stPartOf(t, 2)]; };
P(JSON.stringify([look(three()), ...cases.map(c => { const t = three(); c(t.offer.parts[1]); return look(t); }), look((t => { t.offer.parts.pop(); return t; })(three())), look((t => { delete t.offer.parts; return t; })(three())),
  look((t => { t.offer.parts[1] = null; return t; })(three()))].map(x => x)));""",
    )
    good, *bad = r
    assert good == [True, [30, 31, 32], 'Not one table', True, True, 'Table on PDF 30–32', 1]
    assert len(bad) == 11
    for one in bad:
        assert one[:6] == [True, [30, 31, 32], 'Not one table', True, False, 'Table on PDF 30–32'], one


def test_the_table_waits_for_the_picture_of_every_page(tmp_path):
    r = run(
        tmp_path,
        DAMAGED
        + """const t = three(), out = [], at = () => out.push([stReady(t), stLostWhy(t)]); at(); stSeen[t.id] = [true, true]; at(); stSeen[t.id][2] = false; at(); stSeen[t.id][2] = true; at();
const one = { ...old, id: 'x' }; stSeen.x = [false]; out.push([stReady(one), stLostWhy(one)]); P(JSON.stringify(out));""",
    )
    assert [x[0] for x in r] == [False, False, False, True, False] and [bool(x[1]) for x in r] == [0, 0, 1, 0, 1]
    assert r[2][1] == (
        "The picture of PDF 32 can't be shown, so this table can't be compared with the page or built. "
        'Reload the page to try again, or select "Not one table".'
    )
    assert r[4][1].endswith('or select "Leave as it is".')


def test_a_saved_approval_of_a_damaged_table_is_taken_back(tmp_path):
    r = run(
        tmp_path,
        "P(JSON.stringify([state.additions.map(aid), [...stTaken], stLostWhy(SCANT[1]).endsWith('The approval was taken back.')]));",
        DAMAGED
        + """const u = three(), v = three(); u.id = 'add:scan_table:u'; v.id = 'add:scan_table:v'; cases[0](v.offer.parts[1]); SCANT.push(u, v);
state.additions = [{ kind: 'scan_table', target: 'u' }, { kind: 'scan_table', target: 'v' }];""",
    )
    assert r == [['add:scan_table:u'], ['add:scan_table:v'], True]


def test_the_press_itself_asks_for_every_picture():
    """Not only the button: a press that comes another way is refused too."""
    press = PAGE[PAGE.index("  if (b.dataset.st === 'build') {") :]
    assert press.index('if (!stReady(t)) return msg(') < press.index("kind: 'scan_table'")
    gate = cut('function stGate(t, body) {')
    assert 'build.disabled = !stReady(t)' in gate and 'textContent' in gate and 'innerHTML' not in gate
