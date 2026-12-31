"""The missing space where two lines of a joined heading meet, written as the spoken text of the words beside it (lib/apply_joinspace.py): where it is
written, what leaves a heading as it is printed, and that nothing else changes. Made-up books only.

    python -m pytest tests/test_join_heading_spaces.py -q
"""

import copy
import hashlib
import json
import types

import pikepdf
import pytest
from test_band_rules import apply
from test_final_heading_report import BIG, into_a_form, opening
from test_heading_spoken import lang_rows
from test_hiddenlines import book
from test_hyphens import run
from test_label_join_pdf import LABEL, PAGES, REUSED, TITLE, T, applied, chapter, result, tag_names, titles

from lib import apply_joinspace, apply_tree, headlist, spokenwords
from lib.apply_speech import SP_WHY

TWO = ['Chapter One', 'A Documentary Biography']  # one of them has no space where they meet
WHOLE = ' '.join(TWO)
OPENING = [('P', 2, [0]), ('H2', 2, [1])]


def heading(path, at=4):
    """The tag of the heading as (its own spoken text, [an MCID, or (type, spoken text, language, [the same again])])."""

    def inside(tag):
        out = []
        for kid in tag.K:
            if isinstance(kid, int) or '/MCID' in kid:
                out.append(int(kid) if isinstance(kid, int) else int(kid.MCID))
            elif '/S' in kid:
                said, language = (str(kid[key]) if key in kid else None for key in ('/ActualText', '/Lang'))
                out.append((str(kid.S)[1:], said, language, inside(kid)))
        return out

    with pikepdf.open(path) as pdf:
        tag = pdf.Root.StructTreeRoot.K[0].K[at]
        return str(tag.ActualText) if '/ActualText' in tag else None, inside(tag)


def spoken_in(kids):
    """Every spoken text under a tag, in reading order."""
    out = []
    for kid in kids:
        if not isinstance(kid, int):
            out += [kid[1]] if kid[1] is not None else spoken_in(kid[3])
    return out


def reads(log):
    (row,) = log['joined_headings']
    return row['text'], row['touching']


def nothing_written(log, out, at=4):
    """Whether no space was written: no Span, no spoken text on the heading, no entry and no count."""
    own, kids = heading(out, at)
    return (
        own is None
        and not any(text.startswith(' ') or text.endswith(' ') for text in spoken_in(kids))
        and not any(x.get('source') for x in (log.get('spoken_text') or {}).get('items') or [])
        and not any('missing space added' in line for line in log['applied'])
    )


def verified(path, out):
    """verify.py's report of a result that looks and reads the same as its input and whose spoken texts are all as the log says."""
    run('verify.py', path, out)
    ver = json.load(open(f'{out}.verify.json', encoding='utf-8'))
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and ver['index']['dangling'] == 0
    said = ver['spoken_text']
    assert (said['span_mismatches'], said['reads_otherwise'], said['under_spoken_text']) == (0, 0, 0), said
    return ver


# ------------------------------------------------------------------ what is written
def test_the_space_and_its_record(tmp_path, monkeypatch):
    log, out = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    assert heading(out) == (None, [('Span', 'Chapter One ', None, [0]), 1])
    assert reads(log) == (WHOLE, []) and log['join_spaces'] == {'written': 1, 'left': []}
    (item,) = log['spoken_text']['items']
    assert item == {
        'obj': log['joined_headings'][0]['obj'],
        'page': 2,
        'role': 'heading',
        'printed': WHOLE,
        'spoken': WHOLE,
        'outcome': 'join_space',
        'source': 'local',
        'groups': [{'printed': 'Chapter One', 'spoken': 'Chapter One ', 'space': 'after'}],
        'S': 'H2',
        'keys': [[2, None, 0], [2, None, 1]],
    }
    (span,) = log['spoken_text']['written']
    assert (span['spoken'], span['source'], span['mcids']) == ('Chapter One ', 'local', [0])
    # nothing here is a decision of the AI
    counts = ('narrowed', 'not_needed', 'groups', 'planned', 'case_a', 'case_b', 'language_refused')
    assert not any(log['spoken_text'][key] for key in counts) and not log['spoken_text']['whole']
    assert 'actual_text_checked' not in log and not any('corrected words' in line for line in log['applied'])
    assert log['applied']['heading: missing space added where two of its lines meet (spoken text)'] == 1
    assert verified(tmp_path / 'book.pdf', out)['spoken_text']['spans_written'] == 1


@pytest.mark.parametrize(
    'lines, text',
    [
        (['Chapter 1:', 'The Coastal Society'], 'Chapter 1: The Coastal Society'),
        (['Land, Sea,', 'and Boats'], 'Land, Sea, and Boats'),
        (['The \x93Old Harbor\x94', 'and Its Boats'], 'The “Old Harbor” and Its Boats'),
        (['The Old Harbor', '\x93New\x94 Boats'], 'The Old Harbor “New” Boats'),
        (['Part\xa01', 'The Old Harbor'], 'Part 1 The Old Harbor'),
        (['The Harbor of', 'Boats and', 'Old Ships', 'at Sea'], 'The Harbor of Boats and Old Ships at Sea'),
    ],
    ids=['colon', 'comma', 'closing quote', 'opening quote', 'a no-break space elsewhere', 'three places'],
)
def test_where_two_lines_touch_a_space_is_written(tmp_path, monkeypatch, lines, text):
    log, out = opening(tmp_path, monkeypatch, lines)
    assert reads(log) == (text, []) and heading(out)[0] is None
    assert len(spoken_in(heading(out)[1])) == len(lines) - 1 and log['join_spaces'] == {'written': 1, 'left': []}


@pytest.mark.parametrize(
    'lines',
    [
        ['The Trans-', 'Pacific Boats'],
        ['The Old Har\xad', 'bor and Boats'],
        ['The Harbor 1900\x96', '1950 and Later'],
        ['The Harbor\x97', 'A Short History'],
        ['The Land/', 'Sea Routes'],
        ['The Harbor \x93', 'Old\x94 Boats'],
        ['The Old Harbor', ': A History'],
        ['The Old Harbor', ', Its Boats'],
        ['Chapter One\xa0', 'A Documentary Biography'],
        ['Chapter One ', 'A Documentary Biography'],
        ['Chapter One', ' A Documentary Biography'],
    ],
    ids=[
        'hyphen',
        'soft hyphen',
        'en dash',
        'em dash',
        'slash',
        'opening quote',
        'colon',
        'comma',
        'no-break space',
        'space',
        'space on the next line',
    ],
)
def test_where_no_space_belongs_none_is_written(tmp_path, monkeypatch, lines):
    log, out = opening(tmp_path, monkeypatch, lines)
    assert nothing_written(log, out) and 'join_spaces' not in log and reads(log)[1] == []


def char(text, x, line=0):
    """A printed character as pdfplumber gives it."""
    top = 100.0 + 20 * line
    return dict(text=text, x0=x, x1=x + 6.0, top=top, bottom=top + 10, size=10.0, upright=True, pg=1, fontname='F')


@pytest.mark.parametrize(
    'first, second, touch',
    [
        ('港', '船', False),
        ('港', 'A', False),
        ('A', '港', False),
        ('の', 'A', False),
        ('한', '글', True),
        ('e', 'A', True),
    ],
)
def test_chinese_and_japanese_are_written_without_spaces(first, second, touch):
    chars = [char(first, 200), char(second, 10, line=1)]
    pieces = [spokenwords.Said(c['text'], False, n) for n, c in enumerate(chars)]
    found = spokenwords.touching(pieces, chars, lambda _page: chars)
    assert [(place.at, place.other_line) for place in found] == ([(1, True)] if touch else [])


@pytest.mark.parametrize(
    'sign, safe',
    [
        ('a', True),
        ('1', True),
        ('”', True),
        ('\u0301', False),
        ('\ufffd', False),
        ('\x07', False),
        ('ก', False),
        ('א', False),
    ],
)
def test_a_sign_that_does_not_show_where_a_word_ends(sign, safe):
    assert apply_joinspace._no_word_edge(sign) is not safe


# ------------------------------------------------------------------ lines of the publisher's own title
def test_a_line_break_inside_one_piece_of_marked_content(tmp_path, monkeypatch):
    """fishers PDF 80: the title is one tag, and its lines have no space between them. The word before the break is cut out of its line."""
    title = 'The Old Harbor) Tj 0 -24 Td (Boats and Ships'
    path = chapter(tmp_path, lines=[(0, 'Chapter 3 ', 72, 700, None), (1, title, 72, 670, BIG)])
    log, out = result(tmp_path, monkeypatch, path)
    assert reads(log) == ('Chapter 3 The Old Harbor Boats and Ships', [])
    own, kids = heading(out)
    assert own is None and spoken_in(kids) == ['Harbor ']
    verified(path, out)


def test_a_gap_on_one_line_gets_no_space(tmp_path, monkeypatch):
    """Such a gap may be the only sign of a space in the book, or a wide letter pair: nobody can tell from the PDF. The join is not kept from its space."""
    title = 'The Old) Tj 110 0 Td (Harbor of Boats'
    path = chapter(tmp_path, lines=[(0, 'Chapter 3', 72, 700, None), (1, title, 72, 670, BIG)])
    log, out = result(tmp_path, monkeypatch, path)
    assert reads(log) == ('Chapter 3 The OldHarbor of Boats', []) and spoken_in(heading(out)[1]) == ['Chapter 3 ']


def test_words_that_touch_on_one_line_are_left(tmp_path, monkeypatch):
    lines = [(0, 'Chapter 3', 72, 700, BIG), (1, 'The Old Harbor', 190, 700, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('H2', 2, [0]), ('H2', 2, [1])])
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    assert nothing_written(log, out) and reads(log)[1] == [['3', 'The']]
    assert [row['why'] for row in log['join_spaces']['left']] == [apply_joinspace.ONE_LINE]


# ------------------------------------------------------------------ what leaves a heading as it is printed
def left(log):
    assert log['join_spaces']['written'] == 0
    (row,) = log['join_spaces']['left']
    assert (row['obj'], row['page']) == (log['joined_headings'][0]['obj'], 2)
    return row['why']


def test_a_heading_without_any_space(tmp_path, monkeypatch):
    log, out = opening(tmp_path, monkeypatch, ['Preface', 'Boats'])
    assert nothing_written(log, out) and left(log) == apply_joinspace.NO_SPACES
    assert reads(log) == ('PrefaceBoats', [['Preface', 'Boats']])


def test_a_heading_on_two_pages(tmp_path, monkeypatch):
    lines, more = [(0, LABEL, 72, 700, None), (1, 'The Old', 72, 670, BIG)], [(1, 'Harbor and Boats', 72, 700, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, ('mcr', 3, 1)])], more=more)
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    assert log['rejected'] and nothing_written(log, out, at=5)  # no such join is made


def test_a_heading_that_reaches_onto_another_page(tmp_path, monkeypatch):
    """No step joins across pages. Should a later one do so, no space is written there."""
    real = apply_joinspace._words_of

    def longer(*args):
        words = real(*args)
        words.runs.append((3, None, 10))
        return words

    monkeypatch.setattr(apply_joinspace, '_words_of', longer)
    log, out = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    assert nothing_written(log, out) and left(log) == SP_WHY['pages']


def test_a_sign_without_a_letter_is_never_said(tmp_path, monkeypatch):
    """The font doesn't say what the tab is: the PDF reader's "(cid:9)" is no spoken text."""
    log, out = opening(tmp_path, monkeypatch, ['Chapter One\t', 'A Documentary Biography'])
    assert nothing_written(log, out) and left(log) == apply_joinspace.UNCERTAIN
    (tmp_path / 'b').mkdir()
    log, out = opening(tmp_path / 'b', monkeypatch, ['The\tHarbor', 'and Its Boats'])
    assert all('cid' not in text for text in spoken_in(heading(out)[1]))


def linked(where, words=True):
    """A change of the book that gives its opening a link annotation, and its tag. where: "title" or "label". words: the Link holds the words of that tag;
    without them it is empty, but for the annotation."""

    def change(pdf):
        page = pdf.pages[1]
        doc = pdf.Root.StructTreeRoot.K[0]
        tag = doc.K[4 if where == 'label' else 5]
        note = pdf.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Annot,
                Subtype=pikepdf.Name.Link,
                Rect=pikepdf.Array([70, 665, 400, 690]),
                Dest=pikepdf.Array([pdf.pages[0].obj, pikepdf.Name.Fit]),
                StructParent=50,
            )
        )
        page.obj.Annots = pikepdf.Array([note])
        objr = pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=note, Pg=page.obj)
        name = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Link, Pg=page.obj)
        link = pdf.make_indirect(name)
        nums = pdf.Root.StructTreeRoot.ParentTree.Nums
        link.P, link.K = tag, pikepdf.Array([*(tag.K if words else []), objr])
        if words:
            nums[3][int(tag.K[0])] = link
        tag.K = pikepdf.Array([link] if words else [*tag.K, link])
        nums.extend([50, link])
        pdf.Root.StructTreeRoot.ParentTreeNextKey = 51

    return change


def opened(tmp_path, monkeypatch, change=None, tags=None, lines=None):
    """TWO as a label's tag and a title's tag, joined by the work order."""
    lines = lines or [(0, TWO[0], 72, 700, None), (1, TWO[1], 72, 670, BIG)]
    path = chapter(tmp_path, lines=lines, tags=tags or [('P', 2, [0]), ('H2', 2, [1])], change=change)
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    return log, out, path


def annotations(path):
    with pikepdf.open(path) as pdf:
        return [(str(note.Subtype), [float(x) for x in note.Rect]) for note in pdf.pages[1].obj.Annots]


@pytest.mark.parametrize('where', ['title', 'label'])
def test_a_link_that_holds_words_of_the_heading_keeps_them(tmp_path, monkeypatch, where):
    """virtual and teika: the title leads back to the contents. The Span stands beside the Link or inside it."""
    log, out, path = opened(tmp_path, monkeypatch, linked(where))
    assert reads(log) == (WHOLE, []) and log['join_spaces'] == {'written': 1, 'left': []}
    own, kids = heading(out)
    span = ('Span', 'Chapter One ', None, [0])
    assert own is None and kids == (
        [span, ('Link', None, None, [1])] if where == 'title' else [('Link', None, None, [span]), 1]
    )
    assert annotations(out) == annotations(path)
    verified(path, out)


def test_no_span_reaches_over_the_edge_of_a_link(tmp_path, monkeypatch):
    """Both words beside the gap are printed half inside a Link and half outside."""
    lines = [
        (0, 'Chapter O', 72, 700, None),
        (1, 'ne', 116.5, 700, None),
        (2, 'Do', 72, 670, None),
        (3, 'cuments of Boats', 84.8, 670, None),
    ]
    link = [('el', ('Link', 2, [n])) for n in range(4)]
    tags = [('P', 2, [0, link[1]]), ('H2', 2, [link[2], 3])]
    log, out, path = opened(tmp_path, monkeypatch, tags=tags, lines=lines)
    for kid in heading(out)[1]:
        assert isinstance(kid, int) or kid[0] == 'Link' or len(kid[3]) == 1
    assert reads(log)[0].replace(' ', '') == 'ChapterOneDocumentsofBoats'
    verified(path, out)


def test_an_empty_link_in_the_heading(tmp_path, monkeypatch):
    """teika PDF 56: the Link holds its annotation and no words."""
    log, out, _path = opened(tmp_path, monkeypatch, linked('title', words=False))
    assert left(log) == 'the heading also holds a link with no words of its own'
    assert nothing_written(log, out) and reads(log)[1] == [['One', 'A']]


@pytest.mark.parametrize(
    'shape, why',
    [
        ('under a link', 'the heading sits inside a link'),
        ('under a link, with an empty one inside', 'the heading sits inside a link'),
        ('an annotation of its own', 'the heading holds a link annotation directly'),
        ('an annotation of its own, and an empty link', 'the heading holds a link annotation directly'),
        ('an annotation in a Span', 'the heading holds a link annotation directly'),
        ('an empty link', 'the heading also holds a link with no words of its own'),
        ('an empty link in a Span', 'the heading also holds a link with no words of its own'),
    ],
)
def test_other_links_of_a_heading(tmp_path, monkeypatch, shape, why):
    """The lines of such a heading aren't joined. Should a step give a joined heading this shape, no space is written there."""
    real, asked = apply_joinspace.op_join_spaces, []

    def step(run_, spec):
        (og,) = run_.JOIN_LINES
        tag = run_.pdf.get_object(og)
        note = pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=pikepdf.Array([70, 665, 400, 690])
        )
        objr = pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=run_.pdf.make_indirect(note), Pg=run_.pages[1].obj)
        inside = []
        if 'empty' in shape:
            inside = [apply_tree.new_elem(run_, 'Link', tag, [objr], pg=2)]
        if 'annotation of its own' in shape:
            inside.append(objr)
        if 'in a Span' in shape:
            inside = [apply_tree.new_elem(run_, 'Span', tag, inside or [objr], pg=2)]
            for kid in apply_tree.kids(run_, inside[0]):
                if apply_tree.is_elem(run_, kid):
                    apply_tree.tree_set(run_, kid, '/P', inside[0])
        apply_tree.set_kids(run_, tag, [*apply_tree.kids(run_, tag), *inside])
        if 'under a link' in shape:
            link = apply_tree.new_elem(run_, 'Link', tag.P, [tag, objr], pg=2)
            beside = [link if kid.objgen == og else kid for kid in apply_tree.kids(run_, tag.P)]
            apply_tree.set_kids(run_, tag.P, beside)
            apply_tree.tree_set(run_, tag, '/P', link)
        real(run_, spec)
        asked.append(([row['why'] for row in run_.JOIN_SPACES_LEFT], dict(run_.JOIN_SPACES)))

    monkeypatch.setattr(apply_joinspace, 'op_join_spaces', step)
    opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    assert asked == [([why], {})]


@pytest.mark.parametrize('shape', ['under a link', 'an annotation of its own', 'an empty link'])
def test_a_link_that_a_later_step_gives_a_heading_is_named(tmp_path, monkeypatch, shape):
    """The same reasons right before the late pass, for a heading whose space was planned."""
    real, asked = apply_joinspace._changed, []

    def step(run_, plan):
        tag = plan.el
        assert real(run_, plan) is None
        note = run_.pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link))
        objr = pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=note)
        was, above = apply_tree.kids(run_, tag), run_.parent_of[tag.objgen]
        if shape == 'under a link':
            run_.parent_of[tag.objgen] = link = apply_tree.new_elem(run_, 'Link', above, [tag], pg=2)
            run_.parent_of[link.objgen] = above
        else:
            more = objr if shape == 'an annotation of its own' else apply_tree.new_elem(run_, 'Link', tag, [objr], pg=2)
            apply_tree.set_kids(run_, tag, [*was, more])
        asked.append(real(run_, plan))
        run_.parent_of[tag.objgen] = above
        apply_tree.set_kids(run_, tag, was)
        return None

    monkeypatch.setattr(apply_joinspace, '_changed', step)
    log, _out = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    whys = {
        'under a link': apply_joinspace.UNDER_LINK,
        'an annotation of its own': apply_joinspace.HOLDS_AREA,
        'an empty link': apply_joinspace.EMPTY_LINK,
    }
    assert asked == [whys[shape]] and log['join_spaces'] == {'written': 1, 'left': []}


# ------------------------------------------------------------------ spoken texts inside the heading
def broken(said, printed=' ', key='ActualText'):
    """(the lines, the tags) of an opening whose title has a Span with this spoken text between its two lines."""
    lines = [
        (0, 'Chapter One', 72, 700, None),
        (1, 'A Documentary', 72, 670, BIG),
        (2, printed, 210, 670, BIG),
        (3, 'Biography of Boats', 72, 646, BIG),
    ]
    return dict(lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, ('el', ('Span', 2, [2], {key: said})), 3])])


@pytest.mark.parametrize('said', ['\n', ' ', '\r\n'])
def test_a_line_break_of_the_publisher_is_no_spoken_text(tmp_path, monkeypatch, said):
    """moralfoods: a Span said as a line break stands between two lines of most titles."""
    log, out, path = opened(tmp_path, monkeypatch, **broken(said))
    assert reads(log)[1] == [] and log['join_spaces'] == {'written': 1, 'left': []}
    texts = spoken_in(heading(out)[1])
    assert texts[0] == 'Chapter One ' and len(texts) == 2 and texts[1].isspace()
    (span,) = log['spoken_text']['written']
    assert span['mcids'] == [0]
    verified(path, out)


@pytest.mark.parametrize(
    'said, printed, key',
    [
        ('\xad', ' ', 'ActualText'),
        ('Early', ' ', 'ActualText'),
        (' ', 'x', 'ActualText'),
        (' ', ' ', 'Alt'),
        (' ', ' ', 'E'),
    ],
    ids=['a soft hyphen', 'a word', 'over a letter', 'Alt', 'E'],
)
def test_any_other_text_of_a_tag_inside_is_one(tmp_path, monkeypatch, said, printed, key):
    log, out, _path = opened(tmp_path, monkeypatch, **broken(said, printed, key))
    assert left(log) == apply_joinspace.OWN_WORDS and heading(out)[0] is None
    assert not (log.get('spoken_text') or {}).get('written')


@pytest.mark.parametrize('key', ['ActualText', 'Alt', 'E'])
def test_a_heading_with_words_of_its_own_inside(tmp_path, monkeypatch, key):
    inner = ('el', ('Span', 2, [2], {key: 'Biography'}))
    lines = [(0, TWO[0], 72, 700, None), (1, 'A Documentary ', 72, 670, BIG), (2, 'Biography', 210, 670, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, inner])])
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    assert nothing_written(log, out) and left(log) == apply_joinspace.OWN_WORDS


def test_a_heading_whose_marks_in_the_page_have_a_spoken_text(tmp_path, monkeypatch):
    lines = [(0, LABEL, 72, 700, None), (1, 'THE HARBOR', 72, 670, {'ActualText': 'The Harbor'})]
    log, out = result(tmp_path, monkeypatch, chapter(tmp_path, lines=lines))
    assert nothing_written(log, out) and left(log) == apply_joinspace.OWN_WORDS


def marked(first, more=''):
    """The two lines of an opening; `first` is the content of the first one, marks and all."""
    lines = [(0, f'{first}{more}', 72, 700, None), (1, 'A Documentary Biography', 72, 670, BIG)]
    return dict(lines=lines, tags=[('H2', 2, [0]), ('H2', 2, [1])])


def inner(props, printed):
    """The rest of a line: a mark with these entries around `printed`, and a word after it."""
    return f') Tj /Span <<{props}>> BDC ({printed}) Tj EMC (One'


@pytest.mark.parametrize(
    'said',
    ['(\\t)', '( )', '<FEFF00A0>', '(\\r\\n)', '(\\t\\007)', '(\\007)', '<FEFF0009000700200085>'],
    ids=['tab', 'space', 'no-break space', 'line break', 'tab and bell', 'bell', 'several control characters'],
)
def test_white_space_that_a_mark_says_over_white_space(tmp_path, monkeypatch, said):
    """teika PDF 101, moralfoods PDF 60: a mark in the page says a tab as a tab, moralfoods PDF 36 as a tab and U+0007. That piece of marked content is left alone, the other line has the space."""
    log, out, path = opened(tmp_path, monkeypatch, **marked('Chapter', inner(f'/ActualText {said}', ' ')))
    assert reads(log)[1] == [] and log['join_spaces'] == {'written': 1, 'left': []}
    assert heading(out) == (None, [0, ('Span', ' A Documentary Biography', None, [1])])
    verified(path, out)


@pytest.mark.parametrize(
    'props, printed',
    [
        ('/ActualText (\\255)', ' '),
        ('/ActualText <FEFF0009000700AD>', ' '),
        ('/ActualText <FEFF0009200D>', ' '),
        ('/ActualText <FEFF0007FEFF>', ' '),
        ('/ActualText ()', ' '),
        ('/ActualText <FEFF>', ' '),
        ('/ActualText (\\t\\007a)', ' '),
        ('/ActualText (\\t\\007.)', ' '),
        ('/ActualText (\\t\\0071)', ' '),
        ('/ActualText (\\t\\007)', 'A'),
        ('/ActualText (\\007)', ' A '),
        ('/ActualText (\\t\\007)', ''),
        ('/ActualText (\\t\\007) /Alt ( )', ' '),
        ('/ActualText (Part)', ' '),
        ('/ActualText ( )', 'x'),
        ('/ActualText ( )', ''),
        ('/Alt ( )', ' '),
        ('/E ( )', ' '),
        ('/ActualText ( ) /E ( )', ' '),
    ],
    ids=[
        'soft hyphen',
        'tab, bell and soft hyphen',
        'tab and joiner',
        'bell and byte order mark',
        'nothing',
        'nothing in UTF-16',
        'tab, bell and a letter',
        'tab, bell and a full stop',
        'tab, bell and a digit',
        'tab and bell over a letter',
        'bell over a letter between spaces',
        'tab and bell over nothing',
        'tab, bell and an Alt',
        'a word',
        'over a letter',
        'over nothing',
        'Alt',
        'E',
        'and an E',
    ],
)
def test_any_other_text_of_a_mark_leaves_the_heading(tmp_path, monkeypatch, props, printed):
    log, out, _path = opened(tmp_path, monkeypatch, **marked('Chapter ', inner(props, printed)))
    assert nothing_written(log, out) and left(log) == apply_joinspace.OWN_WORDS


@pytest.mark.parametrize('said', ['\\t', '\\t\\007'], ids=['tab', 'tab and bell'])
def test_marked_content_with_such_a_mark_on_both_sides(tmp_path, monkeypatch, said):
    """Neither line may carry the space."""
    tab = f') Tj /Span <</ActualText ({said})>> BDC ( ) Tj EMC ('
    lines = [(0, f'Chapter{tab}One', 72, 700, None), (1, f'A{tab}Documentary', 72, 670, BIG)]
    log, out, _path = opened(tmp_path, monkeypatch, lines=lines, tags=[('H2', 2, [0]), ('H2', 2, [1])])
    assert nothing_written(log, out) and left(log) == apply_joinspace.IN_USE


def test_a_rotated_heading(tmp_path, monkeypatch):
    def turned(pdf):
        pdf.pages[1].obj.Rotate = 90

    path = chapter(tmp_path, change=turned)
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    assert nothing_written(log, out) and left(log) == SP_WHY['rotated']


# ------------------------------------------------------------------ the other steps come first
def test_the_spoken_text_of_the_work_order_is_the_only_one(tmp_path, monkeypatch):
    """It has the space already, so the heading isn't one of those that were left either."""
    log, out = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'}, spoken='Chapter One A DOCUMENTARY Biography')
    (item,) = log['spoken_text']['items']
    assert 'source' not in item and item['outcome'] in ('narrowed', 'whole') and 'join_spaces' not in log
    assert reads(log)[1] == [] and not any(x.get('source') for x in log['spoken_text']['written'])


def languages(kids):
    return [
        kid[2]
        for kid in kids
        if not isinstance(kid, int)
        for kid in [kid, *kid[3]]
        if not isinstance(kid, int) and kid[2]
    ]


def test_a_language_on_the_word_beside_the_gap_stays(tmp_path, monkeypatch):
    """The work order gives the last word of the first line a language: the space goes to a word without one."""
    lines = [(0, 'The Book of MAIGETSUSHO', 72, 700, BIG), (1, 'A Documentary Biography', 72, 670, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('H2', 2, [0]), ('H2', 2, [1])])
    first, second = tag_names(path, 4, 5)
    rows = lang_rows([[2, 0, 12, 22, 0]], 'MAIGETSUSHO')
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': second, 'into': first}], language_parts=rows)
    own, kids = heading(out)
    assert own is None and languages(kids) == ['ja-Latn'] and not log['language_parts']['refused']
    assert spoken_in(kids) == [' A Documentary Biography']
    assert reads(log) == ('The Book of MAIGETSUSHO A Documentary Biography', [])
    assert verified(path, out)['language']['all_match']


def test_with_a_language_on_both_sides_the_heading_is_left(tmp_path, monkeypatch):
    lines = [(0, 'The Book of MAIGETSUSHO', 72, 700, BIG), (1, 'KOKINSHU and Its Poets', 72, 670, BIG)]
    path = chapter(tmp_path, lines=lines, tags=[('H2', 2, [0]), ('H2', 2, [1])])
    first, second = tag_names(path, 4, 5)
    rows = lang_rows([[2, 0, 12, 22, 0]], 'MAIGETSUSHO')
    rows['forms'] += lang_rows([[2, 1, 0, 7, 1]], 'KOKINSHU')['forms']
    rows['parts'].append([2, 1, 0, 7, 1])
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': second, 'into': first}], language_parts=rows)
    assert nothing_written(log, out) and left(log) == apply_joinspace.IN_USE
    assert languages(heading(out)[1]) == ['ja-Latn', 'ja-Latn'] and not log['language_parts']['refused']


def test_a_word_joined_at_a_line_end_stays_joined(tmp_path, monkeypatch):
    """The title's last line ends in a soft hyphen: the step for line ends joins the word, with or without the space beside the label."""
    title = 'The Boats and Har\xad) Tj 0 -24 Td (bor Masters'
    path = chapter(tmp_path, lines=[(0, 'Chapter 3', 72, 700, None), (1, title, 72, 670, BIG)])
    log, out = result(tmp_path, monkeypatch, path)
    with monkeypatch.context() as patch:
        patch.setattr(apply_joinspace, 'few_spaces_in_book', lambda _run: True)
        without, _out = result(tmp_path, patch, path, name='without')
    joined = [(row['page'], row['spoken']) for row in log['hyphens']['written']]
    assert joined == [(row['page'], row['spoken']) for row in without['hyphens']['written']]
    assert log['join_spaces']['written'] == 1 and without['join_spaces']['written'] == 0
    assert spoken_in(heading(out)[1])[0] == 'Chapter 3 '
    verified(path, out)


@pytest.mark.parametrize('hook', ['PAIR_FAIL', 'PIXEL_FAIL_RUN', 'CUT_FAIL'])
def test_a_page_that_would_look_different_is_left_without_the_space(tmp_path, monkeypatch, hook):
    """No spoken text on the whole tag instead, no Span left behind, and the language beside it is tagged as if no space had been planned."""
    # the language stands two words before the break, so that the word at the break can carry the space
    title = 'A Book of MAIGETSUSHO Poems) Tj 0 -24 Td (and Its Poets'
    path = chapter(tmp_path, lines=[(0, 'Chapter 3 ', 72, 700, None), (1, title, 72, 670, BIG)])
    rows = lang_rows([[2, 1, 10, 20, 0]], 'MAIGETSUSHO')
    asked = {'PAIR_FAIL': 'Poems ', 'PIXEL_FAIL_RUN': '2:1', 'CUT_FAIL': 'Poems'}[hook]
    good, _out = result(tmp_path, monkeypatch, path, name='good', language_parts=rows)
    assert [x['spoken'] for x in good['spoken_text']['written']] == ['Poems ']
    monkeypatch.setenv(f'APPLY_TEST_{hook}', asked)
    log, out = result(tmp_path, monkeypatch, path, language_parts=rows)
    assert nothing_written(log, out) and left(log) == SP_WHY['look']
    assert reads(log)[1] == [['Poems', 'and']]
    if hook != 'PIXEL_FAIL_RUN':  # there the language's own cut fails as well
        assert languages(heading(out)[1]) == ['ja-Latn'] and not log['language_parts']['refused']


def test_a_plan_that_fails_leaves_the_heading_and_the_other_steps(tmp_path, monkeypatch):
    """Whatever goes wrong in the middle of a heading with two places, neither of them is written."""
    real, calls = apply_joinspace._plan_span, []

    def second_fails(*args):
        calls.append(args)
        return SP_WHY['separate'] if len(calls) == 2 else real(*args)

    monkeypatch.setattr(apply_joinspace, '_plan_span', second_fails)
    log, out = opening(tmp_path, monkeypatch, ['The Harbor of', 'Boats and', 'Old Ships'])
    assert len(calls) == 2 and nothing_written(log, out) and left(log) == SP_WHY['separate']
    assert heading(out) == (None, [0, 1, 2]) and 'spoken_text' not in log


def test_a_heading_that_a_later_step_changed_is_left(tmp_path, monkeypatch):
    monkeypatch.setattr(apply_joinspace, '_changed', lambda _run, _plan: apply_joinspace.CHANGED)
    log, out = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    assert nothing_written(log, out) and left(log) == apply_joinspace.CHANGED and heading(out) == (None, [0, 1])


def test_the_bookmarks_and_the_list_of_headings_stay_the_same(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(apply_joinspace, 'few_spaces_in_book', lambda _run: True)
        before, was = opening(tmp_path, patch, TWO, into=1, kinds={0: 'P'}, name='before')
    after, now = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    assert before['join_spaces']['written'] == 0 and after['join_spaces']['written'] == 1
    assert titles(now) == titles(was) and titles(now)[1][0] == WHOLE
    assert after[headlist.KEY] == before[headlist.KEY]


# ------------------------------------------------------------------ a book that marks few of its word breaks with a space
def counted(spaces, gaps):
    return {'space_characters': spaces, 'gaps_only': gaps}


def book_of(intake=None, src='no such file'):
    return types.SimpleNamespace(FEW_SPACES=[], INTAKE_OF=[] if intake is None else [intake], SRC=src)


@pytest.mark.parametrize(
    'breaks, few',
    [(counted(1000, 9000), False), (counted(999, 9000), True), (counted(78200, 398), False), (counted(64, 9337), True)],
    ids=['one in ten', 'fewer than one in ten', 'virtual', 'ilokano'],
)
def test_the_count_of_the_intake_decides(monkeypatch, breaks, few):
    monkeypatch.setattr(apply_joinspace, '_breaks_in', lambda _path: pytest.fail('counted again'))
    assert apply_joinspace.few_spaces_in_book(book_of({'word_breaks': breaks})) is few


@pytest.mark.parametrize(
    'breaks, few',
    [(counted(1000, 9000), False), (counted(999, 9000), True), (counted(0, 0), None)],
    ids=['one in ten', 'fewer than one in ten', 'no word break'],
)
def test_a_tagged_book_without_an_intake_is_counted_once(monkeypatch, breaks, few):
    calls = []
    monkeypatch.setattr(apply_joinspace, '_breaks_in', lambda path: calls.append(path) or breaks)
    book = book_of({})
    assert [apply_joinspace.few_spaces_in_book(book) for _ in range(3)] == [few] * 3 and len(calls) == 1


def test_a_book_that_cannot_be_counted(monkeypatch):
    assert apply_joinspace.few_spaces_in_book(book_of({})) is None


def test_the_spaces_of_a_file_are_counted(tmp_path):
    breaks = apply_joinspace._breaks_in(chapter(tmp_path))
    assert breaks['space_characters'] > 100 and breaks['gaps_only'] == 0


@pytest.mark.parametrize(
    'breaks, why',
    [
        (counted(1000, 9000), None),
        (counted(999, 9000), apply_joinspace.FEW_SPACES),
        (counted(0, 0), apply_joinspace.NOT_COUNTED),
    ],
    ids=['one in ten', 'fewer', 'none'],
)
def test_only_a_book_with_spaces_gets_one(tmp_path, monkeypatch, breaks, why):
    monkeypatch.setattr(apply_joinspace, '_breaks_in', lambda _path: breaks)
    log, out = opening(tmp_path, monkeypatch, TWO, into=1, kinds={0: 'P'})
    if why is None:
        assert reads(log) == (WHOLE, [])
    else:
        assert nothing_written(log, out) and left(log) == why


# ------------------------------------------------------------------ a label that came back from the hidden lines
def test_a_label_given_back_at_the_end_gets_its_space_too(tmp_path):
    """virtual: 14 of 14. The language step has written its Spans by then. The space stands before the title, so the label is still read by its own words."""
    log, out, src = applied(tmp_path, PAGES, REUSED, form=False)
    own, kids = heading(out, at=2)
    assert own is None and spoken_in(kids) == [f' {TITLE.split()[0]} ']
    assert reads(log) == (f'{LABEL} {TITLE}', []) and log['join_spaces'] == {'written': 1, 'left': []}
    (item,) = log['spoken_text']['items']
    assert (item['source'], item['outcome'], item['S']) == ('local', 'join_space', 'H2')
    assert (item['printed'], item['spoken']) == (f'{LABEL} {TITLE}',) * 2
    ver = verified(src, out)
    assert ver['restored_lines'] == {'checked': 1, 'problems': []} and ver['spoken_text']['spans_written'] == 1


def test_a_title_of_two_lines_gets_all_its_spaces_when_its_label_comes_back(tmp_path):
    words = [T('The Old', 90, tag='H2', size=18), T('Harbor', 112, tag='H2', size=18, new=False)]
    pages = [PAGES[0], [PAGES[1][0], *words, *PAGES[1][2:]], PAGES[2]]
    log, out, src = applied(tmp_path, pages, REUSED, form=False)
    assert reads(log) == (f'{LABEL} The Old Harbor', []) and log['join_spaces']['written'] == 1
    assert spoken_in(heading(out, at=2)[1]) == [' The ', 'Old ']
    verified(src, out)


def test_a_label_given_back_in_a_book_with_few_spaces(tmp_path, monkeypatch):
    def intake(pdf):
        """One long line of words that only gaps set apart."""
        page = pdf.pages[2]
        words = ''.join(f'BT /F1 9 Tf {72 + 24 * (n % 18)} {500 - 14 * (n // 18)} Td (ab) Tj ET\n' for n in range(500))
        page.contents_add(pdf.make_stream(f'/Artifact BMC\n{words}EMC\n'.encode()))

    log, out, src = applied(tmp_path, PAGES, REUSED, form=False, change=intake)
    assert log['join_spaces'] == {
        'written': 0,
        'left': [{'obj': log['joined_headings'][0]['obj'], 'page': 2, 'why': apply_joinspace.FEW_SPACES}],
    }
    assert nothing_written(log, out, at=2) and reads(log)[1] == [['3', 'The']]


# ------------------------------------------------------------------ an error in the middle of such a late write
TWO_LINES = [T('The Old', 90, tag='H2', size=18), T('Harbor', 112, tag='H2', size=18, new=False)]
# a space belongs after the label, and between the title's lines
TWO_PLACES = [PAGES[0], [PAGES[1][0], *TWO_LINES, *PAGES[1][2:]], PAGES[2]]
LATE = [' The ', 'Old ']


def given_back(tmp_path, monkeypatch, name='late'):
    """apply.py in this process on a book whose label comes back: (the log, the result's path)."""
    folder = tmp_path / '_intake'
    folder.mkdir(exist_ok=True)
    path = book(str(folder / 'intake.pdf'), TWO_PLACES, form=False)
    done = {'pdf': 'intake.pdf', 'sha256': hashlib.sha256((folder / 'intake.pdf').read_bytes()).hexdigest()}
    (folder / 'intake.json').write_text(json.dumps({'status': 'done', 'result': done, 'hidden_lines': REUSED}))
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    log, out = apply(tmp_path, path, [], monkeypatch, name=name, role='intake')
    return log, str(out)


def state(run_):
    """The whole tag tree, its index and everything the late write records, to compare."""

    def plain(value):
        if isinstance(value, pikepdf.Object):
            return value.objgen if value.is_indirect else value.unparse()
        return value

    apply_tree.reindex(run_)
    tags = [run_.st, *(tag for tag, _parent in apply_tree.all_elems(run_))]
    nums = run_.st.ParentTree.Nums
    return {
        'tree': [(tag.objgen, [plain(kid) for kid in apply_tree.kids(run_, tag)]) for tag in tags],
        'index': [[plain(x) for x in entry] if isinstance(entry, pikepdf.Array) else plain(entry) for entry in nums],
        'parents': {tag: parent.objgen for tag, parent in run_.parent_of.items()},
        'owners': {place: tag.objgen for place, tag in run_.owner.items()},
        'pages': dict(run_.eff_pg),
        'spans': set(run_.PAIR_SPANS),
        'spoken': copy.deepcopy(run_.SPOKEN),
        'items': sorted(run_._SP_EL),
        'log': copy.deepcopy({key: run_.log.get(key) for key in ('spoken_text', 'join_spaces', 'applied')}),
    }


def around(monkeypatch, before_it=lambda _run: None):
    """Takes the state before the heading is settled and after, except for the list of the headings that were left."""
    real, seen = apply_joinspace._settle_late, []

    def settle(run_, late):
        before_it(run_)
        seen.append(state(run_))
        real(run_, late)
        seen.append(state(run_))
        assert seen[1]['log'].pop('join_spaces')['written'] == 0 and seen[0]['log'].pop('join_spaces') is None

    monkeypatch.setattr(apply_joinspace, '_settle_late', settle)
    return seen


def left_whole(log, out, seen):
    """Whether the heading was left as it was, with a reason, in a run that went on to its end."""
    assert len(seen) == 2 and seen[0] == seen[1]
    assert nothing_written(log, out, at=2) and 'spoken_text' not in log
    assert heading(out, at=2) == (None, [22, 23, 0, 1, 2])
    return left(log) == SP_WHY['other']


def test_the_book_of_these_tests_gets_both_its_spaces(tmp_path, monkeypatch):
    log, out = given_back(tmp_path, monkeypatch)
    assert spoken_in(heading(out, at=2)[1]) == LATE and log['join_spaces'] == {'written': 1, 'left': []}
    assert not log['failed'] and not any('entries repaired' in line for line in log['applied'])


def no_entry(run_):
    del run_.pages[1].obj['/StructParents']


def no_list(run_):
    run_.st.ParentTree.Nums[3] = pikepdf.Dictionary()


def nothing_there(run_):
    run_.st.ParentTree.Nums[3] = None


def no_tag_in_it(run_):
    apply_tree.pt_arr(run_, 2)[1] = 7  # the second of the two places


@pytest.mark.parametrize('damage', [no_entry, no_list, nothing_there, no_tag_in_it])
def test_a_page_without_a_usable_index_is_refused_before_any_change(tmp_path, monkeypatch, damage):
    """The first tag was written, and only then did its entry in the index turn out to be missing."""
    monkeypatch.setattr(apply_joinspace, 'new_elem', lambda *_args, **_more: pytest.fail('a Span was made'))
    monkeypatch.setattr(apply_joinspace, 'set_kids', lambda *_args: pytest.fail('a tag was changed'))
    seen = around(monkeypatch, damage)
    log, out = given_back(tmp_path, monkeypatch)
    assert left_whole(log, out, seen) and not any('join_spaces' in row['op'] for row in log['failed'])


@pytest.mark.parametrize(
    'name, answer',
    [
        ('run_at', lambda real: (None, None, 'this text is not in the tag tree')),
        ('run_at', lambda real: (real[0], None, 'the tag tree names this text twice')),
        ('run_at', lambda real: (real[0], pikepdf.Dictionary(), None)),
        ('_kid_at', lambda real: None),
    ],
    ids=['no tag', 'two tags', 'a form', 'not among its children'],
)
def test_a_second_place_that_cannot_be_written_stops_the_first(tmp_path, monkeypatch, name, answer):
    """Every place is looked at before the first one is written."""
    real, plan, calls = getattr(apply_joinspace, name), apply_joinspace._late_span, []

    def second(*args):
        calls.append(args)
        found = getattr(apply_joinspace, name)
        monkeypatch.setattr(apply_joinspace, name, (lambda *a: answer(real(*a))) if len(calls) == 2 else found)
        return plan(*args)

    monkeypatch.setattr(apply_joinspace, '_late_span', second)
    monkeypatch.setattr(apply_joinspace, 'set_kids', lambda *_args: pytest.fail('a tag was changed'))
    seen = around(monkeypatch)
    log, out = given_back(tmp_path, monkeypatch)
    assert len(calls) == 2 and left_whole(log, out, seen) and not log['failed']


def breaking(monkeypatch, name, nth, done, lasting=False):
    """The nth call of a function of the module fails once the write has begun: before it did its work, or after (done)."""
    real, calls, begun = getattr(apply_joinspace, name), [], []
    note = apply_joinspace._Before.__init__

    def noted(*args):
        note(*args)
        begun.append(True)

    def broken(*args, **more):
        if not begun:
            return real(*args, **more)
        calls.append(name)
        if len(calls) == nth or lasting and len(calls) > nth:
            if done:
                real(*args, **more)
            raise RuntimeError(f'{name} broke')
        return real(*args, **more)

    monkeypatch.setattr(apply_joinspace._Before, '__init__', noted)
    monkeypatch.setattr(apply_joinspace, name, broken)
    return calls


WRITES = ['new_elem', 'set_kids', 'pt_set', 'index_set', 'ok']  # what one Span takes, in this order


@pytest.mark.parametrize('done', [False, True], ids=['before', 'after'])
@pytest.mark.parametrize('nth', [1, 2], ids=['the first Span', 'the second Span'])
@pytest.mark.parametrize('name', WRITES)
def test_an_error_while_the_spans_are_written_takes_them_all_back(tmp_path, monkeypatch, name, nth, done):
    seen, calls = around(monkeypatch), breaking(monkeypatch, name, nth, done)
    log, out = given_back(tmp_path, monkeypatch)
    assert len(calls) >= nth and left_whole(log, out, seen)
    (row,) = log['failed']
    assert row['op'].startswith('join_spaces ') and row['error'] == f'RuntimeError: {name} broke'


@pytest.mark.parametrize('name', ['desc_runs', 'GT', 'sp_role'])
def test_an_error_while_the_record_is_made_takes_the_spans_back(tmp_path, monkeypatch, name):
    seen, _calls = around(monkeypatch), breaking(monkeypatch, name, 1, False)
    log, out = given_back(tmp_path, monkeypatch)
    assert left_whole(log, out, seen) and [row['error'] for row in log['failed']] == [f'RuntimeError: {name} broke']


@pytest.mark.parametrize('nth', [1, 2])
def test_an_index_that_the_write_made_longer_is_short_again(tmp_path, monkeypatch, nth):
    def shorter(run_):
        slots = apply_tree.pt_arr(run_, 2)
        while len(slots) > 1:
            del slots[len(slots) - 1]

    seen, _calls = around(monkeypatch, shorter), breaking(monkeypatch, 'pt_set', nth, True)
    log, out = given_back(tmp_path, monkeypatch)
    assert left_whole(log, out, seen) and len(seen[1]['index'][3]) == 1


@pytest.mark.parametrize('fails', [False, True])
def test_a_record_from_before_the_label_came_back_says_the_label_too(tmp_path, monkeypatch, fails):
    """The late pass had written a space between the title's lines, say: its record stays, whether or not the label gets its own."""
    earlier = {'printed': 'Old', 'spoken': 'Old ', 'space': 'after'}
    real, seen = apply_joinspace._settle_late, []

    def settle(run_, late):
        name = f'{late.el.objgen[0]} {late.el.objgen[1]}'
        item = {'obj': name, 'page': 2, 'source': 'local', 'printed': 'x', 'spoken': 'x', 'groups': [earlier]}
        run_.SPOKEN['items'].append(item)
        run_.log['join_spaces'] = {'written': 1, 'left': []}
        real(run_, late)
        rows = run_.log['join_spaces']
        seen.append((dict(run_.SPOKEN['items'][0]), len(run_.SPOKEN['written']), rows['written'], [*rows['left']]))

    monkeypatch.setattr(apply_joinspace, '_settle_late', settle)
    if fails:
        breaking(monkeypatch, 'pt_set', 2, True)
    given_back(tmp_path, monkeypatch)
    ((item, spans, headings, rows),) = seen
    assert (item['printed'], item['S'], len(item['keys']), headings) == (f'{LABEL} The Old Harbor', 'H2', 5, 1)
    assert item['groups'][-1] == earlier and (len(item['groups']), spans) == ((1, 0) if fails else (3, 2))
    assert item['spoken'] == (f'{LABEL}The OldHarbor' if fails else f'{LABEL} The Old Harbor')
    assert [row['why'] for row in rows] == ([SP_WHY['other']] if fails else [])


def stopped(tmp_path, start):
    """Whether apply.py stopped with a message about the spaces, and left neither a PDF nor a log."""
    with pytest.raises(SystemExit) as stop:
        start()
    assert str(stop.value).startswith('apply.py stopped, and no PDF was written: ')
    return not list(tmp_path.glob('broken.pdf*')) and 'could not be taken back' in str(stop.value)


@pytest.mark.parametrize('name, nth', [('set_kids', 1), ('set_kids', 2), ('pt_set', 1), ('pt_set', 2)])
def test_spans_that_cannot_be_taken_back_stop_the_run(tmp_path, monkeypatch, name, nth):
    breaking(monkeypatch, name, nth, True)
    monkeypatch.setattr(apply_joinspace._Before, 'undo', lambda _self: 1 / 0)
    assert stopped(tmp_path, lambda: given_back(tmp_path, monkeypatch, name='broken'))


def test_an_error_that_lasts_stops_the_run(tmp_path, monkeypatch):
    """The write fails after the change, and so does putting the tag's children back."""
    breaking(monkeypatch, 'set_kids', 1, True, lasting=True)
    assert stopped(tmp_path, lambda: given_back(tmp_path, monkeypatch, name='broken'))


def test_a_tree_that_is_not_as_it_was_stops_the_run(tmp_path, monkeypatch):
    """Putting the children back raised nothing, but did nothing either."""
    calls = breaking(monkeypatch, 'pt_set', 1, True)
    real = apply_joinspace.set_kids
    monkeypatch.setattr(apply_joinspace, 'set_kids', lambda *args: None if calls else real(*args))
    assert stopped(tmp_path, lambda: given_back(tmp_path, monkeypatch, name='broken'))


# ------------------------------------------------------------------ an error after the late pass wrote the Spans
def test_a_heading_whose_record_cannot_be_made_loses_its_spaces(tmp_path, monkeypatch):
    path = chapter(tmp_path, lines=[(n, text, 72, 700 - 26 * n, BIG) for n, text in enumerate(TWO)], tags=OPENING)
    label, title = tag_names(path, 4, 5)
    monkeypatch.setattr(apply_joinspace, '_as_read', lambda *_args: 1 / 0)
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    log, out = apply(tmp_path, path, [], monkeypatch, join=[{'obj': label, 'into': title}])
    assert nothing_written(log, out) and left(log) == SP_WHY['other'] and heading(out) == (None, [0, 1])
    assert [row['error'].split(':')[0] for row in log['failed']] == ['ZeroDivisionError'] and 'spoken_text' not in log


def test_spaces_of_the_late_pass_that_cannot_be_taken_back_stop_the_run(tmp_path, monkeypatch):
    path = chapter(tmp_path, lines=[(n, text, 72, 700 - 26 * n, BIG) for n, text in enumerate(TWO)], tags=OPENING)
    label, title = tag_names(path, 4, 5)
    monkeypatch.setattr(apply_joinspace, '_as_read', lambda *_args: 1 / 0)
    monkeypatch.setattr(apply_joinspace, 'unwrap_span', lambda *_args: 1 / 0)
    order = {'join': [{'obj': label, 'into': title}]}
    assert stopped(tmp_path, lambda: apply(tmp_path, path, [], monkeypatch, name='broken', **order))


# ------------------------------------------------------------------ the text layer of a scan
def test_a_heading_that_a_form_draws_is_left(tmp_path, monkeypatch):
    """The form gets another object number when the file is saved, and verify.py looks for the heading by the old one: nothing is written unproved."""
    path = chapter(tmp_path, change=into_a_form)
    label, title = tag_names(path, 4, 5)
    log, out = result(tmp_path, monkeypatch, path, join=[{'obj': label, 'into': title}])
    assert nothing_written(log, out) and left(log) == apply_joinspace.IN_A_FORM
    assert reads(log)[1] == [['3', 'The']] and 'spoken_text' not in log
