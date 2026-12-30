"""#227: the later looks at a table read from a scan: worn and tilted closing lines (lib/tablelines.py), the checks before an offer
(lib/tablechecks.py), and page pictures of tables and forms treated as text (lib/textclumps.py). Synthetic pages, invented words.

    python -m pytest tests/test_scan_tables_new.py -q
"""

import json
import math
import os

import numpy as np
import pikepdf
import pytest
import scanpages as sp
from PIL import Image, ImageDraw
from test_approvals import NAME, a_run, choice, core, data_of, execute, finish, tags
from test_tablereview import offer_of, texts

from lib import auditrows, plpages, scantables, tablechecks, tablelines, tablereview, textclumps, textpages
from review import approvals

NOT_CLOSED = tablechecks.NOT_CLOSED
LINES = [sp.words(134, *zip(sp.XS, sp.HEAD))] + sp.grid(152)  # a header and six rows, the last one at 212
TITLE = sp.words(110, (40, 'Table 3. Houses and wells'))
LAST = 227  # where the closing line stands in sp.frame()


def drawn(path, lines, rules, slope=0.0, gray=0.0):
    """A page whose words and lines climb by `slope`. rules: (y at the page's left edge, [(x0, x1), …]): a worn line has several pieces."""
    tilted = [[(x, round(y + slope * x, 2), t) for x, y, t in line] for line in lines]
    sp.pdf(path, [(tilted, [])])
    ops = [f'/Artifact BMC {gray} G 0.8 w']
    for y, pieces in rules:
        for a, b in pieces:
            ops.append(f'{a} {sp.H - y - slope * a:.2f} m {b} {sp.H - y - slope * b:.2f} l S')
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        page = p.pages[0]
        page.obj.Contents = p.make_stream('\n'.join([*ops, 'EMC\n']).encode() + page.obj.Contents.read_bytes())
        p.save(path, deterministic_id=True)
    return path


def whole(y):
    return y, [(36, 325)]


def worn(y, pieces=12, share=0.8, x0=36, x1=325):
    step = (x1 - x0) / pieces
    return y, [(round(x0 + i * step, 1), round(x0 + (i + share) * step, 1)) for i in range(pieces)]


def listed(got):
    return [x['why'] for x in got['not_offered']]


# ---- the closing line
@pytest.mark.parametrize('degrees', [-1.0, -0.6, 0.6, 1.0, 1.5])
def test_a_tilted_worn_table_is_still_closed(tmp_path, degrees):
    slope = math.tan(math.radians(degrees))
    path = drawn(str(tmp_path / 'a.pdf'), [TITLE, *LINES], [worn(130), worn(147), worn(LAST)], slope)
    got = offer_of(path)
    assert [texts(o)[0] for o in got['offers']] == [list(sp.HEAD)], listed(got)
    (o,) = got['offers']
    assert texts(o)[1:] == [list(r) for r in sp.ROWS]
    assert 'end' not in o and not any('No printed line' in t for t in o['uncertain'])


@pytest.mark.parametrize(
    'name, rules, more',
    [
        ('nothing below', [whole(130), whole(147)], []),
        ('too short', [whole(130), whole(147), (LAST, [(36, 150)])], []),
        ('a wide gap', [whole(130), whole(147), (LAST, [(36, 130), (220, 325)])], []),
        ('three rows further down', [whole(130), whole(147), worn(LAST + 60)], []),
        (
            'the line of the notes under a sentence',
            [whole(130), whole(147), worn(250)],
            [sp.words(234, (40, sp.PROSE))],
        ),
        ('an underlined word', [whole(130), whole(147), (222, [(40, 62)])], []),
    ],
)
def test_what_is_no_closing_line(tmp_path, name, rules, more):
    got = offer_of(drawn(str(tmp_path / 'a.pdf'), [TITLE, *LINES, *more], rules))
    assert got['offers'] == [], name
    assert len(listed(got)) == 1


def look(gray, rows, slope=0.0, words=(), header_rows=1):
    """closing() on a drawn picture. rows: the middle of each printed line, the header first; 100 pixels are 100 points."""
    lines = [[[x, y - 4 + slope * x, x + 30, y + 4 + slope * x, 'word', set()] for x in (40, 160, 300)] for y in rows]
    region = {
        'bbox': [40, rows[0] - 5, 330, rows[-1] + 5],
        'H': 7.0,
        'ys': rows,
        'cols': [(40, 70), (160, 190), (300, 330)],
    }
    bands = [[y - 4.9, y + 4.9] for y in rows]
    page = tablelines.Page(gray, 1.0, (0.0, 0.0, 400.0, 300.0))
    return tablelines.closing(page, region, bands, header_rows, lines, [*(w for l in lines for w in l), *words])


def paper(*rules, slope=0.0):
    """rules: (y, thickness) or (y, thickness, its own slope)."""
    out = np.full((300, 400), 235, dtype=np.uint8)
    for y, thick, *own in rules:
        for x in range(38, 332):
            top = round(y + (own[0] if own else slope) * x)
            out[top : top + thick, x] = 60
    return out


ROWS = [50, 70, 82, 94, 106]


def test_the_closing_line_is_measured_on_the_page_itself():
    y, upper, why = look(paper((40, 1), (60, 1), (118, 1)), ROWS)
    assert why == '' and y == pytest.approx(118.5, abs=0.6) and len(upper) >= 1


@pytest.mark.parametrize(
    'name, gray, slope, words, why',
    [
        ('a bar', paper((40, 1), (60, 1), (118, 6)), 0.0, [], 'no line under'),
        ('steep', paper((40, 1), (60, 1), (118, 1), slope=0.05), 0.05, [], 'tilt'),
        ('another slope', paper((40, 1), (60, 1), (118, 1, 0.012)), 0.0, [], 'side by side|no line under'),
        ('no line above', paper((118, 1)), 0.0, [], 'compare'),
        (
            'a note over it',
            paper((40, 1), (60, 1), (125, 1)),
            0.0,
            [[50, 112, 90, 120, 'Source', set()]],
            'words stand',
        ),
    ],
)
def test_a_doubtful_line_is_none(name, gray, slope, words, why):
    y, _, said = look(gray, ROWS, slope, words)
    assert y is None and any(part in said for part in why.split('|')), (name, said)


def test_a_closed_table_never_gets_a_second_look(tmp_path, monkeypatch):
    monkeypatch.setattr(tablelines, 'closing', lambda *a: pytest.fail('its closing line was found already'))
    assert len(offer_of(sp.plain(str(tmp_path / 'a.pdf')))['offers']) == 1


# ---- the checks
def test_an_offer_without_a_new_finding_has_no_new_key(tmp_path):
    (o,) = offer_of(sp.plain(str(tmp_path / 'a.pdf')))['offers']
    assert set(o) == {
        *('id', 'page', 'source', 'bbox', 'crop', 'crop_sha256', 'crop_box', 'caption', 'cols', 'lines', 'rows'),
        *('header_rows', 'header_cols', 'uncertain', 'confidence', 'left_out'),
    }


def cells(*rows):
    return [[{'text': t, 'runs': [], 'col': c, 'colspan': 1, 'rowspan': 1} for c, t in enumerate(row)] for row in rows]


def test_a_brace_over_two_rows_is_seen():
    head = ('Town', 'Houses', 'Wells')
    braced = {'cols': [0] * 3, 'header_rows': 1, 'rows': cells(head, ('Hana', '12 )', '40'), ('Kula', '14 >', ''))}
    plain = {'cols': [0] * 3, 'header_rows': 1, 'rows': cells(head, ('Hana', '12%', '40'), ('Kula', '14*', ''))}
    assert tablechecks.brace_joins_rows({**braced, 'rows': cells(head, ('Hana', '12 ]', '40'), ('Kula', '14 ]', ''))})
    assert not tablechecks.brace_joins_rows(plain)


def test_a_row_name_over_two_lines_is_seen():
    def names(*rows):
        return tablechecks.name_runs_on(
            {'cols': [0] * 3, 'header_rows': 1, 'rows': cells(('Town', 'Houses', 'Wells'), *rows)}
        )

    assert names(('Hana and the', '12', ''), ('valley above', '9', '3'))
    assert names(('Hana', '', ''), ('above', '9', '3'), ('Kula', '', ''), ('below', '7', '1'))
    assert not names(('Hana', '12', '4'), ('valley above', '9', '3'))
    assert not names(('Men', '', ''), ('Hana', '9', '3'), ('Kula', '7', '1'), ('Women', '', ''), ('Hana', '9', '3'))


def test_a_header_that_may_hold_a_row_is_seen():
    """Two printed lines of the header start in the first column and stand as far apart as the rows do."""
    columns, height = [(40, 90), (160, 190)], 8.0
    w = lambda x, y, t, n: [x, y, x + 25, y + 8, t, {(0, n)}]
    words = [w(40, 100, 'Town', 1), w(160, 100, 'Wells', 2), w(40, 112, 'Hana', 3), w(160, 112, '14', 4)]
    words += [w(40, 124 + 12 * i, 'Kula', 10 + i) for i in range(4)]
    rows = [
        [
            {'col': 0, 'text': 'Town Hana', 'runs': [[0, 1], [0, 3]]},
            {'col': 1, 'text': 'Wells 14', 'runs': [[0, 2], [0, 4]]},
        ]
    ]
    rows += [[{'col': 0, 'text': 'Kula', 'runs': [[0, 10 + i]]}] for i in range(4)]
    bands = [[98.0, 122.0]] + [[122.4 + 12 * i, 133.6 + 12 * i] for i in range(4)]
    offer = {'rows': rows, 'header_rows': 1, 'cols': columns, 'lines': bands}
    region = {'bbox': [40, 98, 190, 170], 'H': height, 'cols': columns}

    def page(rules):
        return tablechecks.Page(offer, region, words, rules, None, 1.0, (0.0, 0.0, 400.0, 600.0))

    assert tablechecks.header_holds_a_row(page([(95.0, 36.0, 200.0)]))
    assert not tablechecks.header_holds_a_row(page([(95.0, 36.0, 200.0), (121.0, 36.0, 200.0)]))


def left_over(text, worn_line):
    w = lambda x, y, t, n: [x, y, x + 30, y + 8, t, {(0, n)}]
    words = [w(100, 104, t, 50 + i) for i, t in enumerate(text)] + [w(40, 120, 'Town', 1), w(160, 120, 'Wells', 2)]
    words += [w(40, 140, 'Hana', 3), w(160, 140, '14', 4)]
    rows = [[{'col': 0, 'text': 'x', 'runs': [[0, 1], [0, 2]]}], [{'col': 0, 'text': 'x', 'runs': [[0, 3], [0, 4]]}]]
    offer = {'rows': rows, 'header_rows': 1, 'cols': [(40, 90), (160, 190)], 'lines': [[118, 130], [138, 150]]}
    region = {'bbox': [40, 118, 190, 150], 'H': 8.0, 'cols': [(40, 90), (160, 190)]}
    rules = [(134.0, 36.0, 200.0)] + ([] if worn_line else [(98.0, 36.0, 200.0)])
    return tablechecks.words_left_over(
        tablechecks.Page(offer, region, words, rules, None, 1.0, (0.0, 0.0, 400.0, 600.0), (98.0,) if worn_line else ())
    )


@pytest.mark.parametrize('worn_line', [False, True])
def test_words_between_the_upper_lines_that_no_cell_holds_are_seen(worn_line):
    assert left_over(['Counted', 'later'], worn_line) == 'Counted later'
    assert left_over(['Table', '3.'], worn_line) == ''  # the table's own title


def test_a_value_between_two_rows_is_seen():
    def offer(y, above=''):
        rows = [('Hana', above, '0.4'), ('Kula', '70', '0.5'), ('Paia', '22', '0.6')]
        placed = cells(('Town', 'Houses', 'Share'), *rows)
        for i, row in enumerate(placed):
            for c in row:
                top = y if c['text'] == '70' else 12 * i
                c['bbox'] = [40 * c['col'], top, 40 * c['col'] + 20, top + 7]
        return {
            'cols': [0] * 3,
            'header_rows': 1,
            'rows': placed,
            'lines': [[12 * i - 2, 12 * i + 9] for i in range(4)],
        }

    assert tablechecks.value_between_rows(offer(18.5))
    assert not tablechecks.value_between_rows(offer(18.5, above='48'))  # the row above has its own
    assert not tablechecks.value_between_rows(offer(22))


def test_a_value_that_was_not_read_beside_a_name_on_two_lines_is_named(tmp_path):
    rows = [*sp.ROWS[:2], ('Makawao and', '', '', ''), ('upper valley', '55', '', '1.1'), *sp.ROWS[2:]]
    for y in (176, 188):  # beside the first or the second line of the name
        rules = [whole(130), whole(147), whole(LAST + 24), *((y + 2 + i, [(236, 243)]) for i in range(5))]
        (o,) = offer_of(drawn(str(tmp_path / 'a.pdf'), [TITLE, LINES[0], *sp.grid(152, rows)], rules))['offers']
        assert len(o['rows']) == 8 and o['notes'] == [
            'Something is printed in row 4, column 3, but no text was read there.'
        ]


def test_ink_in_an_empty_cell_is_named_and_the_table_stays_offered(tmp_path):
    rows = [list(r) for r in sp.ROWS]
    rows[2][2] = ''
    path = drawn(
        str(tmp_path / 'a.pdf'),
        [TITLE, LINES[0], *sp.grid(152, rows)],
        [whole(130), whole(147), whole(LAST), *((178 + i, [(236, 243)]) for i in range(5))],
    )
    (o,) = offer_of(path)['offers']
    assert o['notes'] == ['Something is printed in row 4, column 3, but no text was read there.']
    clean = drawn(
        str(tmp_path / 'b.pdf'), [TITLE, LINES[0], *sp.grid(152, rows)], [whole(130), whole(147), whole(LAST)]
    )
    (o,) = offer_of(clean)['offers']
    assert 'notes' not in o


# ---- offers that a person approved before these checks were there
def test_an_offer_approved_earlier_stays_as_it_was(tmp_path, monkeypatch):
    """The table has no closing line. It was approved when such a table was still offered: a new audit of that run keeps the offer and its hash."""
    audit = tmp_path / 'run' / '_audit'
    audit.mkdir(parents=True)
    path = drawn(str(audit / 'intake.pdf'), [TITLE, *LINES], [whole(130), whole(147)])
    monkeypatch.setattr(tablechecks, 'refusal', lambda page, closed: '')
    monkeypatch.setattr(tablereview, '_once_more', lambda offer, *a, **k: (offer, ''))
    (old,) = offer_of(path)['offers']
    monkeypatch.undo()
    assert listed(offer_of(path)) == [NOT_CLOSED]
    order = {
        'id': old['id'],
        'page': 1,
        'header_rows': 1,
        'header_cols': 1,
        'sha': tablereview.sha(old),
        'offer': old,
        'approved': {'by': NAME, 'on': '2026-12-20'},
    }
    (tmp_path / 'run' / 'workorder.json').write_text(json.dumps({'tables_from_scans': [order]}))
    (new,) = offer_of(path)['offers']
    assert tablereview.sha(new) == tablereview.sha(old) == order['sha']
    assert new['approved_before'] and NOT_CLOSED in new['notes'][0] and new['uncertain'] == old['uncertain']
    dropped = []
    wo = {'tables_from_scans': [json.loads(json.dumps(order))]}
    approvals.check_orders(wo, {'tables': {new['id']: new}, 'text_pages': {}}, lambda *a: dropped.append(a))
    assert not dropped and wo['tables_from_scans'][0]['sha'] == order['sha']
    changed = {**new, 'rows': new['rows'][:-1]}  # the exception is for what the later check says, not for the table
    approvals.check_orders(wo, {'tables': {new['id']: changed}, 'text_pages': {}}, lambda *a: dropped.append(a))
    assert [a[2] for a in dropped] == [approvals.AGAIN]


# ---- pages of tables and forms, treated as text
def scan_of(path, lines, rules, more=lambda d: None):
    """The page of drawn(), with a picture of itself as its only Figure: blocks for the words, the ruled lines, and what `more` draws."""
    sp.pdf(path, [(lines, [])])
    im = Image.new('L', (sp.W * 2, sp.H * 2), 255)
    d = ImageDraw.Draw(im)
    for line in lines:
        for x, y, t in line:
            d.rectangle([2 * x + 1, 2 * y + 3, 2 * (x + 4.2 * len(t)), 2 * y + 12], fill=0)
    for y, pieces in rules:
        for a, b in pieces:
            d.rectangle([2 * a, 2 * y, 2 * b, 2 * y + 2], fill=0)
    more(d)
    N = pikepdf.Name
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        page = p.pages[0].obj
        x = p.make_stream(im.tobytes())
        x.Type, x.Subtype, x.Width, x.Height = N.XObject, N.Image, *im.size
        x.ColorSpace, x.BitsPerComponent = N.DeviceGray, 8
        n = sum(map(len, lines))
        root = p.Root.StructTreeRoot
        page.Resources.XObject = pikepdf.Dictionary(Im0=x)
        page.Contents = p.make_stream(
            f'/Figure <</MCID {n}>> BDC q {sp.W} 0 0 {sp.H} 0 0 cm /Im0 Do Q EMC\n'.encode()
            + page.Contents.read_bytes().replace(b'/F1 8 Tf', b'3 Tr /F1 8 Tf')
        )
        f = p.make_indirect(
            pikepdf.Dictionary(Type=N.StructElem, S=N.Figure, P=root.K[0], Pg=page, K=pikepdf.Array([n]))
        )
        root.K[0].K.append(f)
        root.ParentTree.Nums[1].append(f)
        p.save(path, deterministic_id=True)
    return im


FORM = [(330 + 14 * i, [(36, 360)]) for i in range(16)]  # the empty lines of a form
TABLE_AND_FORM = ([*sp.prose(30, 5), TITLE, *LINES], [whole(130), whole(147), whole(LAST), *FORM])


def seen_on(tmp_path, lines, rules, more=lambda d: None):
    path = str(tmp_path / 'page.pdf')
    im = scan_of(path, lines, rules, more)
    page = plpages.Pages(path).pages[0]
    words = scantables.page_words(page.chars, page.vis)
    found = [t for t in scantables.find(words, page.width, page.height) if t['kind'] in ('table', 'unclear')]
    return textclumps.look(im, words, (sp.W, sp.H), found, (0.0, 0.0))


def signature(d):
    d.line([(500, 1000), (540, 950), (560, 1010), (600, 940), (640, 1010), (690, 960)], fill=0, width=7)


def chart(d):
    for k in range(10):
        d.line([(80 + 60 * k, 1000 - 22 * k), (140 + 60 * k, 1000 - 22 * (k + 1) + 30 * (k % 2))], fill=0, width=5)
        d.ellipse([80 + 60 * k, 940 - 20 * k, 96 + 60 * k, 956 - 20 * k], fill=0)


def marks(d):
    for k in (2, 4):  # beside a row name, where no word was read
        y = 2 * (152 + 12 * k)
        d.line([(478, y + 8), (484, y + 14), (496, y + 2)], fill=0, width=4)


def test_ruled_lines_are_not_a_picture(tmp_path):
    seen = seen_on(tmp_path, *TABLE_AND_FORM)
    assert textclumps.is_text(seen) and (seen.tables, seen.marks, seen.clumps) == (1, 0, 0)


@pytest.mark.parametrize('drawing', [signature, chart])
def test_a_signature_and_a_chart_stay_pictures(tmp_path, drawing):
    assert not textclumps.is_text(seen_on(tmp_path, *TABLE_AND_FORM, drawing))
    assert not textclumps.is_text(seen_on(tmp_path, sp.prose(30, 12), FORM, drawing))


def test_marks_that_were_not_read_keep_the_picture(tmp_path):
    rows = [(a, b, '' if k in (2, 4) else c, d) for k, (a, b, c, d) in enumerate(sp.ROWS)]
    lines = [*sp.prose(30, 5), TITLE, LINES[0], *sp.grid(152, rows)]
    assert textclumps.is_text(seen_on(tmp_path, lines, TABLE_AND_FORM[1]))
    seen = seen_on(tmp_path, lines, TABLE_AND_FORM[1], marks)
    assert seen.marks == 2 and not textclumps.is_text(seen)


def test_a_page_that_names_a_figure_stays_a_picture():
    line = lambda y, text: [[40 + 30 * i, y, 65 + 30 * i, y + 8, t, set()] for i, t in enumerate(text.split())]
    text = [w for i in range(6) for w in line(100 + 12 * i, 'the keeper counted all the boats')]
    assert textclumps.names_a_picture([*text, *line(300, 'Figure 4. The harbor')])
    assert textclumps.names_a_picture([*text, *line(300, 'MAP 2')])
    assert not textclumps.names_a_picture([*text, *line(300, 'as figure 4 shows')])


def test_without_the_audits_pages_nothing_new_is_offered(tmp_path):
    """audit.py asks as it always did until it hands over its pages: the same file, the same offers."""
    figure = {'obj': '9 0', 'page': 1, 'image': 'p.png', 'kept_by_picture_test': {'ink_outside_text': 0.05}}
    record = {'ocr_layer_test': {'sideways_checked': True}}
    assert textpages.offers([figure], {1: (200, 200, 0)}, record, str(tmp_path), 's' * 64)['offers'] == []
    assert not (tmp_path / textpages.FILE).exists()


def test_a_page_is_treated_as_text_and_its_table_is_built(tmp_path, monkeypatch):
    """Both approvals together: the table is a Table, the other words are still read, and the picture isn't announced any more."""
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    R, path = a_run(tmp_path, lambda f: scan_of(f, *TABLE_AND_FORM), {'1': 0.05})
    before = (R / '_audit' / 'digest.json').read_bytes()
    digest = json.loads(before)
    (figure,) = digest['figures']
    assert 'looks_like_text' not in figure and textpages.to_reach(digest['figures']) == [figure]
    pages = plpages.Pages(path).pages
    words = scantables.page_words(pages[0].chars, pages[0].vis)
    reached = textpages.reached(words, {run for w in words for run in w[5]})
    record = json.loads((tmp_path / '_intake' / 'intake.json').read_text())
    got = textpages.offers(
        digest['figures'], {1: reached}, record, str(R / '_audit'), digest['source']['sha256'], pages
    )
    (offer,) = got['offers']
    assert offer['text_note'] == textpages.TABLE_THERE and offer['why'] == textpages.WITH_LINES
    assert (R / '_audit' / 'digest.json').read_bytes() == before
    core.prepare(str(R), path)
    addable = data_of(R)[0]['addable']
    (table,), (page,) = addable['scan_table'], addable['text_page']
    finish(R, [choice(table, header_rows=1, header_cols=1), choice(page)])
    r, out, log = execute(R, path, tmp_path)
    assert r.returncode == 0, r.stderr
    assert not log['rejected'] and not log['failed'], (log['rejected'], log['failed'])
    assert len(log['tables_from_scans']['built']) == 1 and len(log['text_pages']['as_text']) == 1
    assert (tags(path, 'Figure'), tags(out, 'Figure')) == (1, 0)
    assert tags(out, 'Table') == 1 and tags(out, 'TR') == 7 and tags(out, 'P') >= 5
    assert os.path.getsize(out)


# ---- headings that the file hides from a screen reader
def hide(path, page, *runs):
    """Marks these runs of a page as decoration, as the auto-tagger does with what it takes for a running head."""
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        body = p.pages[page - 1].obj.Contents.read_bytes()
        for run in runs:
            body = body.replace(b'/P <</MCID %d>> BDC' % run, b'/Artifact BMC')
        p.pages[page - 1].obj.Contents = p.make_stream(body)
        gone = p.Root.StructTreeRoot.ParentTree.Nums[2 * (page - 1) + 1]
        for run in runs:
            element = gone[run]
            element.K = pikepdf.Array([k for k in element.K if k != run])
        p.save(path, deterministic_id=True)
    return path


def runs_of(lines, *which):
    first = [sum(map(len, lines[:i])) for i in range(len(lines) + 1)]
    return [run for i in which for run in range(first[i], first[i + 1])]


def test_a_table_with_hidden_column_names_is_listed_with_that_reason(tmp_path):
    lines = [TITLE, *LINES]
    path = drawn(str(tmp_path / 'a.pdf'), lines, [whole(130), whole(147), whole(LAST)])
    assert 'hidden' not in offer_of(path)
    got = offer_of(hide(path, 1, *runs_of(lines, 1)))
    assert got['offers'] == [] and listed(got) == [tablechecks.HIDDEN_NAMES]
    assert got['hidden'] == [{'page': 1, 'table': 0, 'hidden_names': 'Town Houses Wells Share'}]
    assert 'Town' not in json.dumps([r['grid'] for r in regions_of(path)])  # never a row


def regions_of(path, page=1):
    p = plpages.Pages(path).pages[page - 1]
    return scantables.find(scantables.page_words(p.chars, p.vis), p.width, p.height)


@pytest.mark.parametrize('text', ['112 THE VALLEY', 'THE VALLEY 113', '[ 404 ] Glossary', '231'])
def test_a_hidden_running_head_is_no_heading_of_the_table(tmp_path, text):
    lines = [sp.words(118, (120, text)), *LINES]
    path = drawn(str(tmp_path / 'a.pdf'), lines, [whole(130), whole(147), whole(LAST)])
    got = offer_of(hide(path, 1, *runs_of(lines, 0)))
    assert len(got['offers']) == 1 and 'hidden' not in got


def test_a_hidden_line_ties_two_pages_together(tmp_path):
    """The second page says "continued" only in a line that a screen reader doesn't get."""
    path = str(tmp_path / 'a.pdf')
    first, second = [TITLE, *LINES], [sp.words(116, (40, 'Table 3 (continued)')), *LINES[:5]]
    ends = (LAST, LAST - 24)
    sp.pdf(path, [(part, [(y, 36, 325) for y in (130, 147, end)]) for part, end in zip((first, second), ends)])
    hide(path, 2, *runs_of(second, 0))
    got = offer_of(path)
    (offer,) = got['offers']  # one table over both pages (lib/tablespan.py)
    assert offer['pages'] == [1, 2] and offer['parts'][1]['continued_line'] is None
    assert got['hidden'] == [{'page': 2, 'table': 0, 'hidden_title': 'Table 3 (continued)'}]
    second[1] = sp.words(134, *zip(sp.XS, ('Town', 'Houses', 'Roads', 'Share')))  # not the same table for sure
    sp.pdf(path, [(part, [(y, 36, 325) for y in (130, 147, end)]) for part, end in zip((first, second), ends)])
    got = offer_of(hide(path, 2, *runs_of(second, 0)))
    assert got['offers'] == []
    assert listed(got) == ['it may go on over another page', 'it may go on from the page before']


def test_a_page_is_read_with_its_hidden_lines_only_beside_a_table_with_the_same_number(tmp_path):
    first = [TITLE, *LINES]
    second = [sp.words(116, (40, 'Table 3')), sp.words(134, *zip(sp.XS, sp.HEAD)), *sp.grid(152)]
    for number, seen in (('Table 3', True), ('Table 4', False)):
        path = str(tmp_path / 'a.pdf')
        second[0] = sp.words(116, (40, number))
        sp.pdf(path, [(part, [(y, 36, 325) for y in (130, 147, LAST)]) for part in (first, second)])
        hide(path, 2, *runs_of(second, *range(len(second))))
        got = offer_of(path)
        assert bool(got.get('hidden')) == seen and bool(got['offers']) != seen, number


def test_the_report_names_what_is_hidden_beside_a_table():
    found = [{'page': 4, 'kind': 'table'}, {'page': 4, 'kind': 'table'}]
    rows = [
        {'page': 4, 'table': 1, 'hidden_title': 'Table 3 (continued)'},
        {'page': 5, 'rows': 6, 'cols': 4, 'found': 'x'},
    ]
    said = auditrows._hidden_beside(found, {'hidden': rows}, lambda ps: f'PDF {ps[0]}')
    assert id(found[0]) not in said
    assert '"Table 3 (continued)"' in said[id(found[1])] and 'Another part of it on PDF 5' in said[id(found[1])]
