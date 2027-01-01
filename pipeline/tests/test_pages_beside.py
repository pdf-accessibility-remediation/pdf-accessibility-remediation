"""#227 (326): what a person has to compare stands beside it on the review page, without a click: the page with the line outlined, the printed line of
a symbol, the pages a decision names. A list drawn again keeps the pictures it shows. Made-up entries, no book content.

    python -m pytest tests/test_pages_beside.py -q
"""

import re
import pytest
from lib import auditrows, keeplines as K
from review import core
from test_hidden_lines_list import AUDIT, FOUND, FULL, PAGE, PARTS, drawn

pic = lambda n, kind='page': f'/review_pages/{kind}_{n:03d}.png'
SIZES = {f'review_pages/page_{n:03d}.png': [600, 800] for n in range(1, 41)}
LINES = [
    {'page': 1, 'text': 'A Head', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 43},
    {'page': 2, 'text': 'A Foot', 'card': 1, 'as': 'text', 'edge': 'bottom', 'at': 60},
    {'page': 3, 'text': 'Middle', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 403},
]


def said(tmp_path, monkeypatch, js, **own):
    return drawn(tmp_path, monkeypatch, say=js, **{'items': [], 'img_sizes': SIZES, **own})


def pictures(html):
    return ['/' + s.lstrip('/') for s in re.findall(r'<img [^>]*?src="([^"]+)"', html)]


def tops(html):
    return [float(x) for x in re.findall(r'<i style="left:.6%;top:([\d.]+)%', html)]


# ------------------------------------------------------------------ a hidden line and its page
def test_a_hidden_line_stands_beside_the_half_of_its_page_with_an_outline_at_its_height(tmp_path, monkeypatch):
    items = core.build_items(
        {'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'pages': [1, 3]}]}}, AUDIT, PARTS, FOUND
    )
    adds = K.addable(K.offers([], None, LINES))
    rows = said(
        tmp_path, monkeypatch, 'ADDABLE.keep_line.map(hlRow)', items=items, addable={K.KIND: adds}, hidden_lines=LINES
    )
    by = {re.search('“(A Head|A Foot|Middle)”</h5>', r).group(1): r for r in rows}
    assert {k: pictures(r) for k, r in by.items()} == {'A Head': [pic(1)], 'A Foot': [pic(2)], 'Middle': [pic(3)]}
    assert {k: tops(r) for k, r in by.items()} == {
        'A Head': [10.0],
        'A Foot': [84.25],
        'Middle': [49.25],
    }  # 40, 337 and 197 of the half's 400 points: 3 above the line
    assert [
        re.search(r'<img [^>]*?style="top:(-?[\d.]+)%;height:([\d.]+)%"', by[k]).groups()
        for k in ('A Head', 'A Foot', 'Middle')
    ] == [('0', '200'), ('-100', '200'), ('-50.75', '200')]
    for r in rows:
        assert 'loading="lazy"' in r and r.index('<img') < r.index('<h5>') < r.index(
            'Let screen readers read this line'
        )  # the words and the button after the page, in the second column


def test_a_line_to_check_shows_the_whole_page_with_each_of_its_lines(tmp_path, monkeypatch):
    two = [
        {'page': 2, 'page_label': '8', 'offer': {'text': 'A Head', 'edge': 'top', 'at': 83}},
        {'page': 2, 'offer': {'text': 'A Foot', 'edge': 'bottom', 'at': 77}},
    ]
    html, bare = said(
        tmp_path,
        monkeypatch,
        f'(ts => [linesPage(2, ts), (delete SIZES[png(2).slice(1)], linesPage(2, ts))])({core.json.dumps(two)})',
    )
    assert tops(html) == [10.0, 90.0] and 'the lines outlined: “A Head”, “A Foot”' in html and 'width:330px' in html
    assert (
        pictures(bare) == [pic(2)] and '<i ' not in bare and 'outlined' not in bare
    )  # a page whose size isn't known says nothing of an outline


# ------------------------------------------------------------------ one card: the picture on the left, the words and the choices beside it
def test_a_page_has_one_card_with_its_picture_before_its_lines(tmp_path, monkeypatch):
    line = lambda n, w, at: {
        'id': f'add:keep_line:{w}',
        'kind': 'keep_line',
        'target': w,
        'page': n,
        'offer': {'text': w, 'why': 'odd', 'edge': 'top', 'at': at, 'as': 'text'},
    }
    head = lambda n, w: {
        'id': f'add:rule_heading:{w}',
        'kind': 'rule_heading',
        'target': w,
        'page': n,
        'offer': {'text': w, 'now': 'H2', 'pic': {'vis': [0, 0, 600, 800], 'boxes': [[[60, 100, 300, 120], '']]}},
    }
    hidden, heads = said(
        tmp_path,
        monkeypatch,
        "(renderHiddenLines(), renderRuleHeads(), [els['hidden-lines'].innerHTML, els['rule-heads'].innerHTML])",
        addable={
            K.KIND: [line(1, 'A Head', 43), line(1, 'Another', 83), line(2, 'A Foot', 60)],
            'rule_heading': [head(3, 'One'), head(3, 'Two')],
        },
    )
    for html, pages, ids in ((hidden, [pic(1), pic(2)], 'data-ids='), (heads, [pic(3)], 'data-page=')):
        assert html.count('class="pg-card"') == len(pages) and pictures(html) == pages and 'st-two' not in html
        assert all(
            c.index('<h3>') < c.index('<img') < c.index('class="rh-list"') < c.index(ids)
            for c in html.split('class="pg-card"')[1:]
        )


def test_a_line_of_a_group_and_a_symbol_have_their_words_after_the_picture():
    text = open(PAGE, encoding='utf-8').read()
    assert (
        'hgPictures' not in text and 'hg-pics' not in text
    )  # no pictures of a few lines above the list of all of them
    assert (
        "'<li>' + picBeside(hgStrip(r), " in text
        and 'picBeside(hgStrip({ ...r, page: f.shown }), ' in text
        and 'picBeside(hgStrip({ page: t.page, text: t.offer.text' in text
    )


# ------------------------------------------------------------------ a list drawn again
def test_a_list_drawn_again_keeps_the_pictures_it_still_shows(tmp_path, monkeypatch):
    js = """(() => { const made = []; let now = [];
      const img = h => ({ outerHTML: h, replaceWith(o) { now[now.indexOf(this)] = o; } });
      const box = { querySelectorAll: () => [...now], set innerHTML(h) { now = (h.match(/<img[^>]*>/g) || []).map(img); made.push(now.length); } };
      redraw(box, '<img a><img b><img b>'); const was = [...now]; redraw(box, 'x<img b><img c><img b><img a>y');
      return [made, now.map(i => was.indexOf(i))]; })()"""
    assert said(tmp_path, monkeypatch, js) == [[3, 4], [1, -1, 2, 0]]


def test_a_fold_stays_as_the_person_left_it(tmp_path, monkeypatch):
    js = """(() => { const rows = Array.from({ length: 23 }, (_, i) => i), make = open => longList('x', 'T', '', rows, r => '<li>' + r + '</li>', 'c', open);
      const body = { innerHTML: '', querySelectorAll: () => [] }, d = { dataset: { long: 'x' }, open: false, querySelector: () => body }, first = make(true);
      longDraw(d); const shut = make(true); d.open = true; LONG.x.page = 3; longDraw(d); return [first, shut, make(true), body.innerHTML]; })()"""
    first, shut, again, body = said(tmp_path, monkeypatch, js)
    n = lambda h: h.count('<li>')
    assert (
        (n(first), n(shut), n(again), n(body)) == (10, 0, 3, 3)
        and ' open>' in first
        and ' open>' not in shut
        and ' open>' in again
        and '>Page 3 of 3<' in again
    )


# ------------------------------------------------------------------ the pages a decision names
def test_a_card_shows_the_pages_it_names_and_folds_many(tmp_path, monkeypatch):
    d = lambda **x: {'what': 'A thing', 'why': 'unclear', **x}
    wo = {
        'deferrals': [d(pages=[9, 4]), d(pages=list(range(5, 17))), d(page_range=[7, 9]), d(page_range=[1, 30])],
        'notes_for_reviewer': 'See PDF 12.',
    }
    items = core.build_items(wo, {**AUDIT, 'source': {'pages': 40}}, PARTS, FOUND)
    html = drawn(tmp_path, monkeypatch, items=items, pages=40, img_sizes=SIZES)[1]
    by = dict(re.findall(r'<article class="card" id="card-([^"]+)"(.*?)</article>', html, re.S))
    of = lambda i: sorted(set(pictures(by[i])))
    assert (
        of('deferrals:0') == [pic(4), pic(9)]
        and of('deferrals:2') == [pic(7), pic(8), pic(9)]
        and of('notes_for_reviewer') == [pic(12)]
    )
    assert (
        '<summary>Pages Named (12)</summary>' in by['deferrals:1']
        and of('deferrals:1') == []
        and of('deferrals:3') == []
        and 'Pages Named' not in by['deferrals:3']
    )  # more than half of the book is no page in particular


def test_what_the_audit_marked_isnt_on_the_page_and_the_sentence_about_the_others_names_the_report(
    tmp_path, monkeypatch
):
    """#227 (332): what offers no choice stands in the report; a section with choices says in one sentence how many others the report lists, and where."""
    one, many, none = said(
        tmp_path,
        monkeypatch,
        "[notHere(1, 'table stays.', 'tables stay.'), notHere(1200, 'table stays.', 'tables stay.'), notHere(0, 'a', 'b')]",
    )
    assert (
        one == '<p class="not-here">1 additional table stays.</p>'
        and many == '<p class="not-here">1,200 additional tables stay.</p>'
        and none == ''
    )
    page = open(PAGE, encoding='utf-8').read()
    assert (
        page.count(
            'area that looks like a printed table can\\\'t be built here. The report lists it under "Deferred", in "Tables and Lists". After the review, compare it with its page'
        )
        == 1
        and page.count('lists it under "Deferred", in "Figures and Alt Text"') == 1
    )
    assert not any(x in page for x in ('renderToCheck', 'Marked for a Person', 'leftOut('))


# ------------------------------------------------------------------ symbols inside words
def test_a_symbol_s_place_shows_its_printed_line_with_the_drawing_outlined(tmp_path, monkeypatch):
    p = lambda n, **x: {
        'obj': f'{n} 0',
        'page': n,
        'label': None,
        'image': 'figures/a.png',
        'before': 'k',
        'after': 'm',
        **x,
    }
    seen = {'box': [100, 300, 106, 308], 'vis': [0, 0, 600, 800]}
    gs = [{'places': [p(1, **seen), p(2, box=seen['box']), p(3)]}, {'places': [p(n, **seen) for n in range(4, 16)]}]
    html = said(
        tmp_path,
        monkeypatch,
        '(renderSymbols(), els.symbols.innerHTML)',
        symbols=gs,
        addable={
            'actual_text': [
                {'id': f'add:actual_text:{n} 0', 'kind': 'actual_text', 'target': f'{n} 0', 'page': n}
                for n in range(1, 16)
            ]
        },
    )
    first, many = html.split('<strong>Drawing 2</strong>')
    assert [x for x in pictures(first) if 'large' in x] == [pic(1, 'large')] and first.count(
        'class="hg-strip"'
    ) == 1  # no place on the page, or no page size: its words only
    strip = first[first.index('class="hg-strip"') :]
    assert (
        '<i style="left:16.5%;top:45%;width:1.333%;height:10%">' in strip
        and 'with the drawing outlined: “k▯m”' in strip
    )
    assert 'Places (12)' in many and many.count('class="hg-strip"') == 10 and ' open' in many
    assert (
        'without their size or height, so raised numbers and small capitals look like ordinary ones.</p><ul class="sym-list">'
        in first
    )


def test_the_audit_gives_a_drawing_s_place(tmp_path):
    g = {'page': 1, 'label': None, 'image': 'a.png', 'before': 'k', 'after': 'm', 'same_drawing': 'aa'}
    (one,) = auditrows.symbols(
        {'glyphs_in_text': [{'obj': '4 0', **g}, {'obj': '5 0', **g}]},
        {'figures': [{'obj': '4 0', 'bbox_pt': [1, 2, 3, 4]}, {'obj': '5 0'}]},
    )
    a, b = one['places']
    assert a['box'] == [1, 2, 3, 4] and 'box' not in b


def test_the_server_adds_the_printed_area_of_each_symbol_s_page(tmp_path, monkeypatch):
    place = lambda n, **x: {'obj': f'{n} 0', 'page': n, 'before': 'k', 'after': 'm', **x}
    box = {'box': [1, 2, 3, 4]}

    def areas(at, *places):
        at.mkdir()
        monkeypatch.setattr(core, 'symbols_info', lambda *a: [{'places': [dict(p) for p in places]}])
        got, labels = said(at, monkeypatch, '[DATA.symbols, DATA.page_labels]')
        assert isinstance(labels, dict)
        return [p.get('vis') for p in got[0]['places']]

    ((l, t, r, b),) = areas(tmp_path / 'a', place(1, **box))
    assert l == t == 0 and r > 100 and b > 100
    assert areas(tmp_path / 'b', place(1)) == [None] and areas(tmp_path / 'c', place(99, **box)) == [
        None
    ]  # nothing to outline, or no such page: the words alone


# ------------------------------------------------------------------ a page, larger
# The dialog with its parts, a picture of page 12 (300 x 400 on the screen, from 100, 50) and what happened, in order. The view is 1000 x 500 in a
# dialog from 50, 50 to 950, 650, page 12 is 600 x 800 points
ZOOM = """(() => { const log = [], view = any({ clientWidth: 1000, clientHeight: 500, left: 0, top: 0, get scrollLeft() { return this.left; }, set scrollLeft(v) { this.left = Math.max(0, v); }, get scrollTop() { return this.top; }, set scrollTop(v) { this.top = Math.max(0, v); }, focus: () => log.push('the page has the focus'), scrollBy: (x, y) => log.push([x, y]) });
  const shape = { style: {}, get offsetWidth() { return parseFloat(this.style.width) || 0; }, get offsetHeight() { return this.offsetWidth * 4 / 3; } }, pic = any(shape), big = any({ naturalWidth: 300, naturalHeight: 100 }), ends = {}, end = k => any({ setAttribute: (_, v) => { ends[k] = v; } }), plus = end('+'), minus = end('-');
  const dlg = any({ dataset: {}, querySelector: s => ({ '.zoom-view': view, '.zoom-pic': pic, img: big, '[data-zoom="1.25"]': plus, '[data-zoom="0.8"]': minus })[s], getBoundingClientRect: () => ({ left: 50, top: 50, right: 950, bottom: 650 }), showModal: () => log.push('opens on top'), close: () => dlg.onclose() }); els.zoom = dlg;
  const press = v => dlg.onclick({ target: { dataset: { zoom: v } } }), KEY = { detail: 0 }, now = () => [Math.round(shape.offsetWidth), Math.round(view.scrollLeft), Math.round(view.scrollTop), els.zoomSize.innerHTML.replace(/<[^>]*>/g, '')];
  const img = (src, o) => any({ src, alt: 'A “box”', dataset: {}, tagName: 'IMG', isConnected: true, focus: () => log.push('the picture has the focus'), closest: () => null, getBoundingClientRect: () => ({ left: 100, top: 50, width: 300, height: 400 }), ...o }), page = o => img('/review_pages/page_012.png', { dataset: { lab: 'xi' }, ...o });
  %s })()"""


def test_a_page_opens_on_top_of_the_review_page_and_the_focus_returns_to_its_picture(tmp_path, monkeypatch):
    log, html, src, behind = said(
        tmp_path,
        monkeypatch,
        ZOOM
        % 'openZoom(page(), KEY); const html = dlg.innerHTML; press("close"); return [log, html, big.src, pic.style.backgroundImage];',
    )
    assert (
        log == ['opens on top', 'the page has the focus', 'the picture has the focus']
        and src == pic(12, 'large')
        and behind == f'url("{pic(12)}")'
    )
    signs = re.findall(r'<button[^>]*aria-label="([^"]*)">(.*?)</button>', html)
    assert [n for n, _ in signs] == ['Zoom out', 'Zoom in', 'Close'] and all(
        re.fullmatch(r'<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="[^"]+"/></svg>', s)
        for _, s in signs
    )  # drawn, with no words of their own
    assert '<div class="buttons"><span id="zoomSize" role="status">100%</span><button' in html  # 100%, −, +, ×
    assert (
        '<h2 id="zoomTitle">PDF 12 (printed xi)</h2>' in html and 'class="zoom-view" tabindex="0" role="region"' in html
    )
    text = open(PAGE, encoding='utf-8').read()
    part = text[
        text.index('function openZoom(') : text.index(
            "document.addEventListener('keydown', e => { if (e.key === 'Escape'"
        )
    ]
    assert (
        '<dialog id="zoom" aria-labelledby="zoomTitle">' in text and 'cancel' not in part and "'Escape'" not in part
    )  # Escape closes it: the browser does that for a dialog opened with showModal()


def test_only_a_click_beside_the_page_closes_it(tmp_path, monkeypatch):
    js = """const at = (x, y, target) => ({ clientX: x, clientY: y, target: target || dlg }), tried = (down, up) => { openZoom(page(), KEY); log.length = 0; dlg.onpointerdown(down); dlg.onclick(up); return log.length > 0; };
      return [tried(at(10, 10), at(10, 10)), tried(at(500, 700), at(20, 700)), tried(at(60, 60), at(60, 60)), tried(at(500, 300, big), at(10, 10)), tried(at(10, 10), at(500, 300, view)), tried(at(10, 10, big), at(10, 10, big))];"""
    js = js.replace('big)', 'any({ dataset: {} }))').replace('view)', 'any({ dataset: {} }))')
    assert said(tmp_path, monkeypatch, ZOOM % js) == [
        True,
        True,
        False,
        False,
        False,
        False,
    ]  # not on its edge, not a drag that starts or ends inside


def test_the_page_grows_and_shrinks_around_its_middle(tmp_path, monkeypatch):
    at, ends = said(
        tmp_path,
        monkeypatch,
        ZOOM
        % """const at = [], see = () => at.push(now()), key = (k, o) => dlg.onkeydown({ key: k, target: view, preventDefault() {}, ...o }); openZoom(page(), KEY); see(); view.scrollTop = 250; press("1.25"); see(); press("0.8"); see();
      key('+'); see(); key('-'); see(); key('+', { metaKey: true }); see(); for (let i = 0; i < 20; i++) press("1.25"); see(); const most = { ...ends }; for (let i = 0; i < 40; i++) press("0.8"); see(); return [at, [most, ends]];""",
    )
    assert (
        at[0] == [1000, 0, 0, '100%']
        and at[1] == [1250, 125, 375, '125%']
        and at[2] == [1000, 0, 250, '100%']
        and at[3:6] == [at[1], at[2], at[2]]
    )  # the middle was at 500 of 1333, and stays there
    assert (
        at[6][0] == 3333
        and at[6][3] == '333%, the largest size'
        and at[7][0] == 200
        and at[7][3] == '20%, the smallest size'
        and ends == [{'+': True, '-': False}, {'+': False, '-': True}]
    )  # twice its 200 dpi


def test_arrow_keys_scroll_the_page_from_the_buttons_too(tmp_path, monkeypatch):
    log = said(
        tmp_path,
        monkeypatch,
        ZOOM
        % 'openZoom(page(), KEY); log.length = 0; const key = (k, t) => dlg.onkeydown({ key: k, target: t, preventDefault: () => log.push("mine") }); key("ArrowDown", plus); key("ArrowRight", plus); key("ArrowDown", view); key("Escape", plus); key("Tab", plus); return log;',
    )
    assert log == ['mine', [0, 60], 'mine', [60, 0]]  # on the page itself the browser scrolls


def test_any_picture_opens_larger(tmp_path, monkeypatch):
    js = """const seen = [], open = (i, two) => { openZoom(i, KEY); if (two) big.onload(); seen.push([big.src, dlg.innerHTML.match(/<h2[^>]*>(.*?)<\\/h2>/)[1], shape.style.width || '']); press('close'); shape.style = {}; };
      open(page()); open(img('http://127.0.0.1:1/review_pages/large_012.png', { dataset: { lab: 'xi' } })); open(img('/_audit/figures/crop.png', { dataset: { page: '12', lab: 'xi' } })); open(any({ tagName: 'BUTTON', dataset: { opens: '12', lab: 'xi' } })); open(img('/_audit/figures/a.png'), true); return seen;"""
    one = [pic(12, 'large'), 'PDF 12 (printed xi)', '1000px']
    got = said(tmp_path, monkeypatch, ZOOM % js)
    assert got == [
        one,
        one,
        one,
        one,
        ['/_audit/figures/a.png', 'A “box”', '600px'],
    ]  # a figure is no page: twice its size, or as large as the window holds


def test_the_page_opens_at_the_place_clicked_or_at_the_outlined_line(tmp_path, monkeypatch):
    js = """const seen = [], open = (i, e) => { openZoom(i, e); seen.push(now()[2]); const h = dlg.innerHTML; press('close'); return h; }, mark = any({ innerHTML: '<b>2</b>', getBoundingClientRect: () => ({ left: 130, top: 250, width: 240, height: 40 }) });
      open(page(), { detail: 1, clientX: 250, clientY: 250 }); const strip = any({ querySelectorAll: () => [mark] }), h = open(page({ closest: s => s === '.hg-strip' ? strip : null }), KEY);
      const cut = { dataset: { page: '12', part: '60 400 540 800' } }; open(img('/_audit/figures/crop.png', cut), { detail: 1, clientX: 250, clientY: 250 }); return [seen, h.match(/<i .*<\\/i>/)[0]];"""
    seen, mark = said(tmp_path, monkeypatch, ZOOM % js)
    assert seen == [417, 483, 750]  # 1/2, 0.55 and 3/4 of 1333, less half the view
    assert [round(float(x), 6) for x in re.findall(r':([\d.]+)%', mark)] == [
        10,
        50,
        80,
        10,
    ] and '<b>2</b></i>' in mark  # the outline goes with it


def test_enter_and_the_space_bar_press_a_picture():
    text = open(PAGE, encoding='utf-8').read()
    assert (
        "(e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('img[data-opens]')) { e.preventDefault(); if (!e.repeat) openZoom(e.target, e); }"
        in text
    )
    made = re.search(r'^function opens\(.*$', text, re.M).group(0)
    assert all(w in made for w in ('role="button"', 'tabindex="', 'title="Open larger"', ': open larger"'))


def test_no_button_enlarges_and_every_picture_on_a_card_opens(tmp_path, monkeypatch):
    items = core.build_items(FULL, AUDIT, PARTS, FOUND)
    figs = re.findall(r'<figure.*?</figure>', drawn(tmp_path, monkeypatch, items=items, img_sizes=SIZES)[1], re.S)
    assert len(figs) > 5 and all(f.count(' data-opens role="button"') == 1 and '<button' not in f for f in figs)
    text = open(PAGE, encoding='utf-8').read()
    assert (
        not re.search(r'enlarge|>larger<|show the page larger', text, re.I)
        and 'whole_page/' not in text
        and 'the whole page: ' not in text
    )
    own_tab = ('documentation', 'review copy', '/result/review.html')  # the last: the notes about the finished PDF
    assert all(any(what in l for what in own_tab) for l in text.splitlines() if 'target="_blank"' in l)


def test_the_two_columns_become_one_on_a_narrow_window():
    css = open(PAGE, encoding='utf-8').read()
    assert '@media (max-width: 900px) { .ln-two { grid-template-columns: 1fr; } }' in css
    assert (
        '@media (max-width: 900px) { .ft-two { grid-template-columns: 1fr; } li[data-ft-id] > .ft-end, li[data-ft-id] > .note { grid-column: 1 / -1; } }'
        in css
        and '@media (max-width: 800px) { .ocr-pair { grid-template-columns: 1fr; } }' in css
    )


@pytest.mark.parametrize('grid, width', [('ft-two', 560), ('ocr-pair', 440), ('ln-two', 560)])
def test_the_words_stand_directly_beside_a_picture_in_a_wide_window(grid, width):
    css = open(PAGE, encoding='utf-8').read()  # the first column is never wider than its picture
    assert re.search(
        rf'\.{grid} {{ display: grid; grid-template-columns: minmax\(0, {width}px\) minmax\(\d+%, 1fr\)', css
    )
