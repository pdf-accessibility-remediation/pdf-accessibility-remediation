"""#227 (326): what a person has to compare stands beside it on the review page, without a click: the page with the line outlined, the printed line of
a symbol, the pages a decision names. A list drawn again keeps the pictures it shows. Made-up entries, no book content.

    python -m pytest tests/test_pages_beside.py -q
"""
import re
import pikepdf, pytest
from lib import auditrows, keeplines as K
from review import core
from test_hidden_lines_list import AUDIT, FOUND, FULL, PAGE, PARTS, drawn
from test_review_draft import FINISH, call, start

pic = lambda n, kind='page': f'/review_pages/{kind}_{n:03d}.png'
SIZES = {f'review_pages/page_{n:03d}.png': [600, 800] for n in range(1, 41)}
LINES = [{'page': 1, 'text': 'A Head', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 43}, {'page': 2, 'text': 'A Foot', 'card': 1, 'as': 'text', 'edge': 'bottom', 'at': 60},
         {'page': 3, 'text': 'Middle', 'card': 1, 'as': 'text', 'edge': 'top', 'at': 403}]


def said(tmp_path, monkeypatch, js, **own):
    return drawn(tmp_path, monkeypatch, say=js, **{'items': [], 'img_sizes': SIZES, **own})


def pictures(html): return ['/' + s.lstrip('/') for s in re.findall(r'<img [^>]*?src="([^"]+)"', html)]
def tops(html): return [float(x) for x in re.findall(r'<i style="left:.6%;top:([\d.]+)%', html)]


# ------------------------------------------------------------------ a hidden line and its page
def test_a_hidden_line_stands_beside_the_half_of_its_page_with_an_outline_at_its_height(tmp_path, monkeypatch):
    items = core.build_items({'artifacts': {'text_rules': [{'label': 'heads', 'regex': 'x', 'pages': [1, 3]}]}}, AUDIT, PARTS, FOUND); adds = K.addable(K.offers([], None, LINES))
    rows = said(tmp_path, monkeypatch, 'ADDABLE.keep_line.map(hlRow)', items=items, addable={K.KIND: adds}, hidden_lines=LINES); by = {re.search('“(A Head|A Foot|Middle)”</h5>', r).group(1): r for r in rows}
    assert {k: pictures(r) for k, r in by.items()} == {'A Head': [pic(1)], 'A Foot': [pic(2)], 'Middle': [pic(3)]}
    assert {k: tops(r) for k, r in by.items()} == {'A Head': [10.0], 'A Foot': [84.25], 'Middle': [49.25]}      # 40, 337 and 197 of the half's 400 points: 3 above the line
    assert [re.search(r'<img [^>]*?style="top:(-?[\d.]+)%;height:([\d.]+)%"', by[k]).groups() for k in ('A Head', 'A Foot', 'Middle')] == [('0', '200'), ('-100', '200'), ('-50.75', '200')]
    for r in rows: assert 'loading="lazy"' in r and r.index('<img') < r.index('<h5>') < r.index('Let screen readers read this line')      # the words and the button after the page, in the second column


def test_a_line_to_check_shows_the_whole_page_with_each_of_its_lines(tmp_path, monkeypatch):
    two = [{'page': 2, 'page_label': '8', 'offer': {'text': 'A Head', 'edge': 'top', 'at': 83}}, {'page': 2, 'offer': {'text': 'A Foot', 'edge': 'bottom', 'at': 77}}]
    html, bare = said(tmp_path, monkeypatch, f'(ts => [linesPage(2, ts), (delete SIZES[png(2).slice(1)], linesPage(2, ts))])({core.json.dumps(two)})')
    assert tops(html) == [10.0, 90.0] and 'the lines outlined: “A Head”, “A Foot”' in html and 'width:330px' in html
    assert pictures(bare) == [pic(2)] and '<i ' not in bare and 'outlined' not in bare      # a page whose size isn't known says nothing of an outline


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
    first, shut, again, body = said(tmp_path, monkeypatch, js); n = lambda h: h.count('<li>')
    assert (n(first), n(shut), n(again), n(body)) == (10, 0, 3, 3) and ' open>' in first and ' open>' not in shut and ' open>' in again and '>Page 3 of 3<' in again


# ------------------------------------------------------------------ the pages a decision names
def test_a_card_shows_the_pages_it_names_and_folds_many(tmp_path, monkeypatch):
    d = lambda **x: {'what': 'A thing', 'why': 'unclear', **x}
    wo = {'deferrals': [d(pages=[9, 4]), d(pages=list(range(5, 17))), d(page_range=[7, 9]), d(page_range=[1, 30])], 'notes_for_reviewer': 'See PDF 12.'}
    items = core.build_items(wo, {**AUDIT, 'source': {'pages': 40}}, PARTS, FOUND); html = drawn(tmp_path, monkeypatch, items=items, pages=40, img_sizes=SIZES)[1]
    by = dict(re.findall(r'<article class="card" id="card-([^"]+)"(.*?)</article>', html, re.S)); of = lambda i: sorted(set(pictures(by[i])))
    assert of('deferrals:0') == [pic(4), pic(9)] and of('deferrals:2') == [pic(7), pic(8), pic(9)] and of('notes_for_reviewer') == [pic(12)]
    assert '<summary>Pages Named (12)</summary>' in by['deferrals:1'] and of('deferrals:1') == [] and of('deferrals:3') == [] and 'Pages Named' not in by['deferrals:3']      # more than half of the book is no page in particular


def test_what_was_marked_stands_beside_its_page(tmp_path, monkeypatch):
    rows = [{'slug': 'a', 'title': 'some tables', 'count': '2', 'intro': 'read them', 'lines': [['PDF 5 (printed v): likely a table', [5]], ['Two pages', [6, 7]]]},
            {'slug': 'b', 'title': 'many pages', 'count': '1', 'intro': 'read them', 'lines': [['All of these', list(range(1, 13))]]}]
    js = "(els['to-check'].innerHTML = '', renderToCheck(), [els['to-check'].innerHTML, longRows(LONG['check-a']), longRows(LONG['check-b']), leftOut([{ page: 5, why: 'too small' }], 'Left')])"
    box, a, b, left = said(tmp_path, monkeypatch, js, to_check=rows, page_labels={5: 'v'})
    assert 'id="check-a"' in box and '<img' not in box      # nothing loads before its fold is opened
    assert pictures(a) == [pic(5)] and '<h4>PDF 5 (printed v)</h4><p>Likely a table</p>' in a and 'Pages Named (2)' in a
    assert len(pictures(b)) == 10 and 'Page 1 of 2' in b and '>Left (1)</summary>' in left


# ------------------------------------------------------------------ symbols inside words
def test_a_symbol_s_place_shows_its_printed_line_with_the_drawing_outlined(tmp_path, monkeypatch):
    p = lambda n, **x: {'obj': f'{n} 0', 'page': n, 'label': None, 'image': 'figures/a.png', 'before': 'k', 'after': 'm', **x}; seen = {'box': [100, 300, 106, 308], 'vis': [0, 0, 600, 800]}
    gs = [{'places': [p(1, **seen), p(2, box=seen['box']), p(3)]}, {'places': [p(n, **seen) for n in range(4, 16)]}]
    html = said(tmp_path, monkeypatch, "(renderSymbols(), els.symbols.innerHTML)", symbols=gs, addable={'actual_text': [{'id': f'add:actual_text:{n} 0', 'kind': 'actual_text', 'target': f'{n} 0', 'page': n} for n in range(1, 16)]}); first, many = html.split('<strong>Drawing 2</strong>')
    assert [x for x in pictures(first) if 'large' in x] == [pic(1, 'large')] and first.count('class="hg-strip"') == 1      # no place on the page, or no page size: its words only
    strip = first[first.index('class="hg-strip"'):]; assert '<i style="left:16.5%;top:45%;width:1.333%;height:10%">' in strip and 'with the drawing outlined: “k▯m”' in strip
    assert 'Places (12)' in many and many.count('class="hg-strip"') == 10 and ' open' in many
    assert 'without their size or height, so raised numbers and small capitals look like ordinary ones.</p><ul class="sym-list">' in first


def test_the_audit_gives_a_drawing_s_place(tmp_path):
    g = {'page': 1, 'label': None, 'image': 'a.png', 'before': 'k', 'after': 'm', 'same_drawing': 'aa'}
    one, = auditrows.symbols({'glyphs_in_text': [{'obj': '4 0', **g}, {'obj': '5 0', **g}]}, {'figures': [{'obj': '4 0', 'bbox_pt': [1, 2, 3, 4]}, {'obj': '5 0'}]}); a, b = one['places']
    assert a['box'] == [1, 2, 3, 4] and 'box' not in b


def test_the_server_adds_the_printed_area_of_each_symbol_s_page(tmp_path, monkeypatch):
    place = lambda n, **x: {'obj': f'{n} 0', 'page': n, 'before': 'k', 'after': 'm', **x}; box = {'box': [1, 2, 3, 4]}
    def areas(at, *places):
        at.mkdir(); monkeypatch.setattr(core, 'symbols_info', lambda *a: [{'places': [dict(p) for p in places]}])
        got, labels = said(at, monkeypatch, '[DATA.symbols, DATA.page_labels]'); assert isinstance(labels, dict); return [p.get('vis') for p in got[0]['places']]
    (l, t, r, b), = areas(tmp_path / 'a', place(1, **box)); assert l == t == 0 and r > 100 and b > 100
    assert areas(tmp_path / 'b', place(1)) == [None] and areas(tmp_path / 'c', place(99, **box)) == [None]      # nothing to outline, or no such page: the words alone


# ------------------------------------------------------------------ a page enlarged
# The dialog with its parts, a button of page 12 and what happened, in order. The view is 1000 x 500, page 12 is 600 x 800 points
ZOOM = """(() => { const log = [], view = any({ clientWidth: 1000, clientHeight: 500, scrollLeft: 0, scrollTop: 0, focus: () => log.push('the page has the focus'), scrollBy: (x, y) => log.push([x, y]) });
  const shape = { style: {}, get offsetWidth() { return parseFloat(this.style.width) || 0; }, get offsetHeight() { return this.offsetWidth * 4 / 3; } }, pic = any(shape), big = any({ naturalWidth: 300, naturalHeight: 100 });
  const dlg = any({ dataset: {}, querySelector: s => ({ '.zoom-view': view, '.zoom-pic': pic, img: big })[s], showModal: () => log.push('opens on top'), close: () => dlg.onclose() }); els.zoom = dlg;
  const button = any({ dataset: { enlarge: '12', lab: 'xi' }, isConnected: true, focus: () => log.push('the button has the focus') }), press = v => dlg.onclick({ target: { dataset: { zoom: v } } });
  button.closest = s => s === '[data-enlarge]' ? button : null; const img = (src, o) => any({ src, alt: 'A “box”', dataset: {}, tagName: 'IMG', closest: s => s.startsWith('figure') ? any({ querySelector: () => button }) : null, ...o });
  %s })()"""


def test_a_page_is_enlarged_on_top_of_the_review_page_and_the_focus_returns(tmp_path, monkeypatch):
    log, html, src, behind = said(tmp_path, monkeypatch, ZOOM % 'openZoom(button); const html = dlg.innerHTML; press("close"); return [log, html, big.src, pic.style.backgroundImage];')
    assert log == ['opens on top', 'the page has the focus', 'the button has the focus'] and src == pic(12, 'large') and behind == f'url("{pic(12)}")'
    assert '<h2 id="zoomTitle">PDF 12 (printed xi)</h2>' in html and re.findall(r'<button[^>]*>([^<]*)</button>', html) == ['Larger', 'Smaller', 'Close'] and 'class="zoom-view" tabindex="0" role="region"' in html
    text = open(PAGE, encoding='utf-8').read(); part = text[text.index('function openZoom('):text.index("document.addEventListener('keydown', e => { if (e.key === 'Escape'")]
    assert '<dialog id="zoom" aria-labelledby="zoomTitle">' in text and 'cancel' not in part and "'Escape'" not in part      # Escape closes it: the browser does that for a dialog opened with showModal()


def test_an_enlarged_page_grows_and_shrinks_around_its_middle(tmp_path, monkeypatch):
    now = 'at.push([Math.round(shape.offsetWidth), Math.round(view.scrollLeft), Math.round(view.scrollTop), document.getElementById("zoomSize").textContent]);'
    at = said(tmp_path, monkeypatch, ZOOM % f'const at = []; openZoom(button); {now} view.scrollTop = 250; press("1.25"); {now} press("0.8"); {now} for (let i = 0; i < 20; i++) press("1.25"); {now} for (let i = 0; i < 40; i++) press("0.8"); {now} return at;')
    assert at[0] == [1000, 0, 0, ''] and at[1] == [1250, 125, 375, 'Size: 125%'] and at[2] == [1000, 0, 250, 'Size: 100%']      # the middle was at 500 of 1333, and stays there
    assert at[3][0] == 3333 and at[3][3] == 'Size: 333%, the largest' and at[4][0] == 200 and at[4][3] == 'Size: 20%, the smallest'      # twice its 200 dpi


def test_arrow_keys_scroll_the_page_from_the_buttons_too(tmp_path, monkeypatch):
    log = said(tmp_path, monkeypatch, ZOOM % 'openZoom(button); log.length = 0; const key = (k, t) => dlg.onkeydown({ key: k, target: t, preventDefault: () => log.push("mine") }); key("ArrowDown", button); key("ArrowRight", button); key("ArrowDown", view); key("Escape", button); key("Tab", button); return log;')
    assert log == ['mine', [0, 60], 'mine', [60, 0]]      # on the page itself the browser scrolls


def test_a_click_on_any_picture_enlarges_it(tmp_path, monkeypatch):
    js = """const seen = [], open = i => { openZoom(i); seen.push([big.src, dlg.innerHTML.match(/<h2[^>]*>(.*?)<\\/h2>/)[1], shape.style.width || '']); press('close'); shape.style = {}; };
      open(img('http://127.0.0.1:1/review_pages/page_012.png')); open(img('http://127.0.0.1:1/review_pages/large_012.png')); open(img('/_audit/figures/crop.png', { dataset: { page: '12' } }));
      const crop = img('/_audit/figures/a.png'); openZoom(crop); big.onload(); seen.push([big.src, dlg.innerHTML.match(/<h2[^>]*>(.*?)<\\/h2>/)[1], pic.style.width]); return seen;"""
    page = [pic(12, 'large'), 'PDF 12 (printed xi)', '1000px']; got = said(tmp_path, monkeypatch, ZOOM % js)
    assert got == [page, page, page, ['/_audit/figures/a.png', 'A “box”', '600px']]      # a figure is no page: twice its size, or as large as the window holds


def test_every_picture_on_a_card_has_a_button_and_no_page_opens_in_a_new_tab(tmp_path, monkeypatch):
    items = core.build_items(FULL, AUDIT, PARTS, FOUND); figs = re.findall(r'<figure.*?</figure>', drawn(tmp_path, monkeypatch, items=items, img_sizes=SIZES)[1], re.S)
    assert len(figs) > 5 and all(f.count('data-enlarge="') == 1 for f in figs) and any('>Enlarge the figure</button>' in f for f in figs)
    text = open(PAGE, encoding='utf-8').read(); assert 'whole_page/' not in text and 'the whole page: ' not in text
    assert all('documentation' in l or 'review copy' in l for l in text.splitlines() if 'target="_blank"' in l)


def test_the_two_columns_become_one_on_a_narrow_window():
    css = open(PAGE, encoding='utf-8').read(); assert '@media (max-width: 900px) { .ln-two { grid-template-columns: 1fr; } }' in css
