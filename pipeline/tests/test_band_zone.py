"""137b Fix 1 (#227): the one area a band text rule may hide in (lib/bands.py's reach()). Besides the fixed top 70 pt and
bottom 60 pt of the visible page, a rule reaches the page's first line in the top 15 % and its last line in the bottom 12 %,
where scanned books set their running heads (71–83 pt on cov8v18's). Synthetic pages (tests/test_band_rules.py's builder,
612 x 792 pt: a line drawn at y has its glyph top at about 784 - y); every case reads the finished PDF back.

    python -m pytest tests/test_band_zone.py -q
"""

import os, sys
import pdfplumber

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_band_rules import book, apply, artifacts, BODY  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lib import bands  # noqa: E402

TOP_RULE = {
    'label': 'running head',
    'regex': r'Introduction \d+',
    'band': 'top',
    'pages': [1, 1],
    'type': 'Pagination',
    'subtype': 'Header',
}
LOOSE = dict(TOP_RULE, label='running heads in capitals', regex=r'[A-Z][A-Z ]+')
FOLIO = {
    'label': 'page number',
    'regex': r'\d+',
    'band': 'bottom',
    'pages': [1, 1],
    'type': 'Pagination',
    'subtype': 'Footer',
}
Y76, Y80, Y60 = 708, 704, 724  # glyph tops at about 76, 80 and 60 pt from the top


def page(tmp_path, name, runs):
    """One page: each (mcid, text, x, y) run its own P, then the body."""
    tree = [('P', 1, [r[0]]) for r in runs if isinstance(r[0], int)] + [('P', 1, [9])]
    return book(str(tmp_path / f'{name}.pdf'), [[*(r + (None,) for r in runs), BODY]], tree)


def read(out):
    """{text: True when every glyph is an artifact} for each printed line of page 1."""
    with pdfplumber.open(out) as p:
        ls = {}
        for c in p.pages[0].chars:
            ls.setdefault(round(c['top']), []).append(c)
        return {
            ''.join(c['text'] for c in sorted(cs, key=lambda c: c['x0'])).strip(): all(
                c.get('tag') == 'Artifact' for c in cs if c['text'].strip()
            )
            for cs in ls.values()
        }


def test_a_running_head_set_at_76_pt_is_hidden_and_listed_for_a_person(tmp_path, monkeypatch):
    src = page(tmp_path, 'a', [(0, 'Introduction 3', 72, Y76)])
    log, out = apply(tmp_path, src, [TOP_RULE], monkeypatch)
    assert read(out)['Introduction 3'] and not read(out)['Body text of the page.']
    (b,) = log['band_rules']
    assert b['hidden'] == {'1': 1} and b['zone'] == [
        {'page': 1, 'text': 'Introduction 3'}
    ]  # reached only by the wider area


def test_a_line_inside_70_pt_is_hidden_as_before_and_not_listed(tmp_path, monkeypatch):
    src = page(tmp_path, 'b', [(0, 'Introduction 3', 72, Y60)])
    log, out = apply(tmp_path, src, [TOP_RULE], monkeypatch)
    (b,) = log['band_rules']
    assert read(out)['Introduction 3'] and b['hidden'] == {'1': 1} and 'zone' not in b


def test_a_chapter_title_set_high_that_the_rule_does_not_name_stays(tmp_path, monkeypatch):
    src = page(tmp_path, 'c', [(0, 'CHAPTER ONE THE BEGINNING', 72, Y80)])
    log, out = apply(tmp_path, src, [TOP_RULE], monkeypatch)
    assert artifacts(out) == 0 and read(out)['CHAPTER ONE THE BEGINNING'] is False
    assert 'zone' not in log['band_rules'][0]


def test_a_loose_capitals_pattern_on_a_high_chapter_title_hides_it_and_lists_it(tmp_path, monkeypatch):
    """The outcome chosen (139r condition 3): the rule's own pattern decides, as it does inside 70 pt; a line reached only by the
    wider area is listed under the rule (report.py: "reached only as the page's first line … check them on the page")."""
    src = page(tmp_path, 'd', [(0, 'CHAPTER ONE THE BEGINNING', 72, Y80)])
    log, out = apply(tmp_path, src, [LOOSE], monkeypatch)
    (b,) = log['band_rules']
    assert read(out)['CHAPTER ONE THE BEGINNING'] and b['zone'] == [{'page': 1, 'text': 'CHAPTER ONE THE BEGINNING'}]


def test_the_second_line_inside_15_percent_is_not_reached(tmp_path, monkeypatch):
    src = page(
        tmp_path, 'e', [(0, 'Introduction 3', 72, Y76), (1, 'Introduction 4', 72, 689)]
    )  # tops about 76 and 95 pt
    log, out = apply(tmp_path, src, [TOP_RULE], monkeypatch)
    r = read(out)
    assert r['Introduction 3'] and r['Introduction 4'] is False and log['band_rules'][0]['hidden'] == {'1': 1}


def test_a_head_whose_end_sits_lower_is_hidden_whole_or_not_at_all(tmp_path, monkeypatch):
    """212b: on a crooked scan the number sits lower than the words. Up to 4 pt it is the same line; further off, the line isn't all in
    reach, so nothing of it is hidden. The body line under it never is."""
    for low, hidden in ((3.5, True), (4.5, False)):
        src = page(
            tmp_path,
            f'low{low}',
            [(0, 'Introduction', 72, Y76), (1, '3', 200, Y76 - low), (2, 'Introduction of the plants 3', 72, Y76 - 14)],
        )
        _log, out = apply(tmp_path, src, [TOP_RULE], monkeypatch, name=f'out{low}')
        assert artifacts(out) == (2 if hidden else 0)
        assert read(out)['Introduction of the plants 3'] is False


def test_a_hidden_folio_above_a_title_keeps_the_title_out_of_reach(tmp_path, monkeypatch):
    """The page's first line counts artifacts too: a folio already hidden above a chapter title is the first line."""
    src = page(tmp_path, 'f', [('art', '12', 300, Y76), (0, 'CHAPTER ONE', 72, 690)])  # title top about 94 pt
    log, out = apply(tmp_path, src, [LOOSE], monkeypatch)
    assert read(out)['CHAPTER ONE'] is False and 'zone' not in log['band_rules'][0]


def test_a_footnote_as_the_last_line_stays_and_a_folio_there_is_hidden(tmp_path, monkeypatch):
    """Bottom 12 %: the last line at about 712 pt (outside the fixed 60 pt) is reached; a page-number rule takes a bare number,
    never a footnote."""
    src = page(tmp_path, 'g', [(1, '1 A note on the text.', 72, 72)])
    log, out = apply(tmp_path, src, [FOLIO], monkeypatch)
    assert artifacts(out) == 0 and read(out)['1 A note on the text.'] is False
    src = page(tmp_path, 'h', [(1, '17', 300, 72)])
    log, out = apply(tmp_path, src, [FOLIO], monkeypatch, name='out2')
    (b,) = log['band_rules']
    assert read(out)['17'] and b['zone'] == [{'page': 1, 'text': '17'}]


def test_a_retype_of_a_head_the_rule_hid_is_not_needed_and_not_a_rejection(tmp_path, monkeypatch):
    """Hiding a running head whose tag holds nothing else takes the tag out of the tree; the AI's retype of that tag (an
    auto-tagged heading made a paragraph) is then moot: counted as not needed, never "not in the structure tree"."""
    import json, runpy, io, contextlib
    import pikepdf

    src = book(str(tmp_path / 'r.pdf'), [[(0, 'Introduction 3', 72, Y76, None), BODY]], [('H2', 1, [0]), ('P', 1, [9])])
    with pikepdf.open(src) as p:
        og = p.Root.StructTreeRoot.K[0].K[0].objgen
    wo = tmp_path / 'r.wo.json'
    out = tmp_path / 'r.out.pdf'
    wo.write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'artifacts': {'text_rules': [TOP_RULE]},
                'retype': [{'obj': f'{og[0]} {og[1]}', 'type': 'P'}],
            }
        )
    )
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(sys, 'argv', ['apply.py', str(src), str(wo), str(out)])
    pipe = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    monkeypatch.syspath_prepend(pipe)
    with contextlib.redirect_stdout(io.StringIO()):
        runpy.run_path(os.path.join(pipe, 'apply.py'), run_name='__main__')
    log = json.load(open(str(out) + '.log.json'))
    assert log['rejected'] == [] and log['applied'].get('retype: not needed, its text is hidden as page furniture') == 1
    assert 'retype → P' not in log['applied'] and read(out)['Introduction 3']


def test_reach_is_one_rule_for_every_reader():
    """lib/bands.py's reach(), as apply.py, lib/pagenums.py and lib/structrows.py call it (visible page 0–792 pt)."""
    e = (76.0, 712.0)
    assert bands.reach('top', 60.0, 0, 792, e) == 'band' and bands.reach('top', 76.0, 0, 792, e) == 'zone'
    assert bands.reach('top', 95.0, 0, 792, e) is None  # not the first line
    assert bands.reach('top', 130.0, 0, 792, (130.0, 712.0)) is None  # past 15 % (118.8 pt)
    assert bands.reach('bottom', 740.0, 0, 792, e) == 'band' and bands.reach('bottom', 712.0, 0, 792, e) == 'zone'
    assert bands.reach('bottom', 690.0, 0, 792, (76.0, 690.0)) is None  # above the bottom 12 % (697 pt)
    assert bands.reach('any', 300.0, 0, 792, e) == 'band'
