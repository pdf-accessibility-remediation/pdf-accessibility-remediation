"""A chapter's label joined to the title below it in the tag tree of a PDF (lib/labeljoin.py): labels that have a tag from the start
(lib/apply_headings.py) and those that apply.py gave back from the hidden lines (lib/apply_finish.py), their bookmarks (lib/apply_outline.py), and what
verify.py says of them (lib/structrows.py, lib/restorecheck.py). Made-up books only.

    python -m pytest tests/test_label_join_pdf.py -q
"""

import json
import re
import shutil

import pikepdf
import pytest
from test_band_rules import apply, book
from test_hiddenlines import T, heard
from test_hyphens import run
from test_restoreline import applied, choice, record

from lib import joinheads, labeljoin, restorecheck, restoreline

LABEL, TITLE = 'CHAPTER 3', 'The Old Harbor'
WHOLE = f'{LABEL} {TITLE}'
TEXT = 'The boats came back late and the market was closed by then.'


def body(first=10, y=560):
    return [(first + n, f'{TEXT} {n}', 72, y - 20 * n, None) for n in range(3)]


def chapter(tmp_path, lines=None, tags=None, more=(), more_tags=(), change=None):
    """A book of three pages: text, a chapter's opening, text. lines, tags: the opening's, without them a label above its title; more, more_tags: of the
    third page."""
    lines = [(0, LABEL, 72, 700, None), (1, TITLE, 72, 670, {'_size': 20})] if lines is None else lines
    tags = [('P', 2, [0]), ('H2', 2, [1])] if tags is None else tags
    path = book(
        str(tmp_path / 'book.pdf'),
        [[(0, 'Harbors and Boats', 72, 700, {'_size': 24}), *body()], [*lines, *body()], [*more, *body()]],
        [
            ('H1', 1, [0]),
            *(('P', 1, [n]) for n in (10, 11, 12)),
            *tags,
            *(('P', 2, [n]) for n in (10, 11, 12)),
            *more_tags,
            *(('P', 3, [n]) for n in (10, 11, 12)),
        ],
    )
    if change:
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            change(pdf)
            pdf.save(path)
    return path


def tag_names(path, *places):
    with pikepdf.open(path) as pdf:
        kids = pdf.Root.StructTreeRoot.K[0].K
        return [f'{kids[i].objgen[0]} {kids[i].objgen[1]}' for i in places]


def result(tmp_path, monkeypatch, path, rules=(), **order):
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    log, out = apply(tmp_path, path, list(rules), monkeypatch, **order)
    assert not log['failed'], log['failed']
    return log, str(out)


def automatic(log):
    return [row for row in log.get('joined') or [] if row.get('auto')]


def reasons(log):
    return [row['why'] for row in (log.get(labeljoin.LOG) or {}).get('refused') or []]


def titles(path):
    """[(a bookmark's title, how high on its page it leads)]."""
    out = []
    with pikepdf.open(path) as pdf, pdf.open_outline() as outline:
        waiting = list(outline.root)
        while waiting:
            item = waiting.pop(0)
            waiting = [*item.children, *waiting]
            place = item.destination
            out.append((item.title, float(place[3]) if place is not None else None))
    return out


# ------------------------------------------------------------------ labels with a tag from the start
def test_a_label_becomes_the_start_of_its_title(tmp_path, monkeypatch):
    path = chapter(tmp_path)
    log, out = result(tmp_path, monkeypatch, path)
    assert log['joined'] == [{'page': 2, 'text': LABEL, 'into': TITLE, 'reads': WHOLE, 'auto': True, 'source': 'tag'}]
    assert not log['rejected'] and labeljoin.LOG not in log
    assert log['applied']['heading: a chapter label joined to its title automatically'] == 1
    before, after = heard(path), heard(out)
    assert after[4] == ('H2', LABEL + TITLE) and after[:4] + after[5:] == before[:4] + before[6:]
    with pikepdf.open(out) as pdf:
        heading = pdf.Root.StructTreeRoot.K[0].K[4]
        row = pdf.Root.StructTreeRoot.ParentTree.Nums[3]
        # the label's own Span carries the space between the two (lib/apply_joinspace.py)
        assert [row[0].P.objgen, row[1].objgen] == [heading.objgen] * 2 and str(row[0].ActualText) == f'{LABEL} '
    # the bookmark has the label too, and leads to it
    assert titles(out)[1][0] == WHOLE and titles(out)[1][1] > 700


def test_the_report_no_longer_lists_a_joined_label(tmp_path):
    path = chapter(tmp_path)
    for name, order in (('joined', {}), ('apart', {'keep_apart': [{'page': 2, 'text': LABEL, 'into': TITLE}]})):
        (tmp_path / f'{name}.json').write_text(json.dumps(order))
        out = tmp_path / f'{name}.pdf'
        run('apply.py', path, tmp_path / f'{name}.json', out)
        run('verify.py', path, out)
        ver = json.load(open(f'{out}.verify.json'))
        assert ver['pixel_pages_differing'] == [] == ver['text_pages_changed'] and ver['index']['dangling'] == 0
        assert [x['page'] for x in ver['structure_rules']['labels']] == ([] if name == 'joined' else [2])


def test_a_person_can_keep_the_two_apart(tmp_path, monkeypatch):
    path = chapter(tmp_path)
    kept = [{'page': 2, 'text': 'CHAPTER  3', 'into': TITLE, 'by': 'Kim', 'on': '2026-12-29'}]
    log, out = result(tmp_path, monkeypatch, path, keep_apart=kept)
    assert 'joined' not in log and heard(out) == heard(path) and not log['rejected']
    assert log[labeljoin.LOG] == {'kept_apart': [{'page': 2, 'text': LABEL, 'into': TITLE, 'source': 'tag'}]}
    other = result(tmp_path, monkeypatch, path, name='other', keep_apart=[{**kept[0], 'page': 3}, {'page': 2}])[0]
    assert len(automatic(other)) == 1 and [x['op'] for x in other['rejected']] == ['keep_apart']


def test_a_choice_for_another_title_does_not_keep_this_one_apart(tmp_path, monkeypatch):
    kept = [{'page': 2, 'text': LABEL, 'into': 'A Former Title', 'by': 'Kim', 'on': '2026-12-29'}]
    log, _out = result(tmp_path, monkeypatch, chapter(tmp_path), keep_apart=kept)
    ((op, why),) = [(x['op'], x['why']) for x in log['rejected']]
    assert len(automatic(log)) == 1 and op == 'keep_apart' and why.startswith(labeljoin.OTHER_TITLE)
    assert '“A Former Title”' in why and 'PDF 2' in why


HEAD = [(0, LABEL, 72, 700, None), (1, TITLE, 72, 670, {'_size': 20})]


@pytest.mark.parametrize(
    'case, reason',
    [
        ({'more': [(0, LABEL, 72, 740, None)], 'more_tags': [('P', 3, [0])]}, labeljoin.RUNNING),
        ({'more': [('art', f'41 {LABEL}', 72, 740, None)]}, labeljoin.RUNNING),
        ({'tags': [('P', 2, [0]), ('H2', 2, [1], {'ActualText': 'The Old Harbour'})]}, labeljoin.SPOKEN),
        ({'tags': [('P', 2, [0], {'Lang': 'fr'}), ('H2', 2, [1])]}, joinheads.LANGUAGE),
        ({'tags': [('P', 2, [0], {'ID': 'n1'}), ('H2', 2, [1])]}, 'other parts of the file can point at its tag'),
        ({'tags': [('P', 2, [('el', ('Link', 2, [0]))]), ('H2', 2, [1])]}, labeljoin.LINKED),
        (
            {'tags': [('L', 2, [('el', ('LI', 2, [('el', ('P', 2, [0])), ('el', ('H2', 2, [1]))]))])]},
            labeljoin.CONTAINER,
        ),
        ({'lines': [(0, LABEL, 400, 700, None), HEAD[1]]}, labeljoin.COLUMN),
        ({'lines': [(0, LABEL, 72, 640, None), HEAD[1]]}, labeljoin.NOT_ABOVE),
        ({'lines': [*HEAD, (2, 'A word between', 72, 690, None)], 'more_tags': []}, labeljoin.TEXT_BETWEEN),
        ({'lines': [HEAD[0], (1, 'Part I', 72, 670, None)]}, labeljoin.NO_TITLE),
    ],
)
def test_a_doubt_leaves_the_page_as_it_was(tmp_path, monkeypatch, case, reason):
    path = chapter(tmp_path, **case)
    log, out = result(tmp_path, monkeypatch, path)
    assert reasons(log) == [reason] and 'joined' not in log
    # not a decision that was turned down: nobody asked for it
    assert not log['rejected'] and [t for _s, t in heard(out)] == [t for _s, t in heard(path)]


@pytest.mark.parametrize(
    'tags',
    [
        [('P', 2, [0]), ('P', 2, [2]), ('H2', 2, [1])],  # a line is read between the two
        [('H2', 2, [1]), ('P', 2, [0])],  # read after the title
        [('Sect', 2, [('el', ('P', 2, [0]))]), ('H2', 2, [1])],  # another part of the tree
        [('P', 2, [2, 0]), ('H2', 2, [1])],  # the last line of a paragraph
    ],
)
def test_what_is_no_pair_is_not_even_counted(tmp_path, monkeypatch, tags):
    lines = [(2, 'A word before', 72, 730, None), *HEAD]
    path = chapter(tmp_path, lines=lines, tags=tags)
    log, out = result(tmp_path, monkeypatch, path)
    assert 'joined' not in log and labeljoin.LOG not in log and heard(out) == heard(path)


def test_an_empty_tag_between_the_two_is_no_text(tmp_path, monkeypatch):
    path = chapter(tmp_path, tags=[('P', 2, [0]), ('P', 2, []), ('H2', 2, [1])])
    log, _out = result(tmp_path, monkeypatch, path)
    assert len(automatic(log)) == 1


def test_a_paragraph_that_ends_with_the_name_of_a_part_is_left_alone_and_not_listed(tmp_path):
    lines = [(n, f'Line {n} of a long note on the parts', 72, 740 - 14 * n, None) for n in range(5)]
    lines += [(5, 'Part II.', 72, 670, None), (6, 'Part I', 72, 640, None)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0, 1, 2, 3, 4, 5]), ('H5', 2, [6])])
    (tmp_path / 'wo.json').write_text('{}')
    out = tmp_path / 'out.pdf'
    run('apply.py', path, tmp_path / 'wo.json', out)
    run('verify.py', path, out)
    log, ver = (json.load(open(f'{out}.{name}.json')) for name in ('log', 'verify'))
    assert 'joined' not in log and labeljoin.LOG not in log and ver['structure_rules']['labels'] == []


def test_the_contents_pages_and_a_hiding_rule_are_left_alone(tmp_path, monkeypatch):
    path = chapter(tmp_path)
    log, _ = result(tmp_path, monkeypatch, path, name='contents', sections={'notes_pages': [2, 2]})
    assert reasons(log) == [labeljoin.PART_OF_THE_BOOK]
    rule = {
        'label': 'running head',
        'regex': r'CHAPTER \d+',
        'band': 'bottom',
        'type': 'Pagination',
        'subtype': 'Header',
    }
    log, _ = result(tmp_path, monkeypatch, path, name='rule', rules=[{**rule, 'pages': [1, 3]}])
    assert reasons(log) == [labeljoin.HIDDEN]


# ------------------------------------------------------------------ what the role map makes of a style once the order has changed it
def styled(tags, **roles):
    """chapter()'s arguments for a page whose tags have styles of the publisher's own, and a paragraph below that carries OldTitle too."""

    def change(pdf):
        root = pdf.Root.StructTreeRoot
        root.RoleMap = pikepdf.Dictionary({f'/{style}': pikepdf.Name(f'/{to}') for style, to in roles.items()})
        root.K[0].K[-1].S = pikepdf.Name.OldTitle

    return {'tags': tags, 'change': change}


def type_in(path, place):
    """The type of a tag of the Document, through the role map."""
    with pikepdf.open(path) as pdf:
        root = pdf.Root.StructTreeRoot
        kind, roles = str(root.K[0].K[place].S), root.get('/RoleMap') or {}
        for _ in range(9):
            kind = str(roles.get(kind, kind))
        return kind[1:]


ALIAS = [('P', 2, [0]), ('TitleAlias', 2, [1])]


def test_a_title_that_its_role_map_makes_text_takes_no_label(tmp_path, monkeypatch):
    """TitleAlias is an OldTitle, and the order makes every OldTitle a paragraph: the title is no heading in the end."""
    path = chapter(tmp_path, **styled(ALIAS, OldTitle='H2', TitleAlias='OldTitle'))
    log, out = result(tmp_path, monkeypatch, path, rolemap={'OldTitle': 'P'})
    assert 'joined' not in log and labeljoin.LOG not in log and not log['rejected']
    assert [t for _s, t in heard(out)][4:6] == [LABEL, TITLE] and type_in(out, 5) == 'P'
    assert [t for t, _ in titles(out)] == ['Harbors and Boats']


@pytest.mark.parametrize('order, level', [({}, 2), ({'OldTitle': 'H3'}, 3)], ids=['as it was', 'another level'])
def test_a_title_whose_role_map_leads_to_a_heading_takes_its_label(tmp_path, monkeypatch, order, level):
    roles = {'OldTitle': 'H2', 'TitleAlias': 'OldTitle'}
    path = chapter(tmp_path, more=[(0, 'Tides', 72, 740, None)], more_tags=[('H2', 3, [0])], **styled(ALIAS, **roles))
    log, out = result(tmp_path, monkeypatch, path, **({'rolemap': order} if order else {}))
    if level == 2:
        assert len(automatic(log)) == 1 and heard(out)[4][1] == LABEL + TITLE and type_in(out, 4) == 'H2'
        assert WHOLE in [t for t, _ in titles(out)]
    else:  # below an H1, an H3 is no level that a join may leave behind; what is logged is what the file has
        assert type_in(out, 4 if automatic(log) else 5) == 'H3'


@pytest.mark.parametrize('was, becomes', [('Sect', 'Note'), ('Sect', 'Caption')])
def test_a_part_of_the_tree_that_becomes_a_note_or_a_caption_joins_nothing(tmp_path, monkeypatch, was, becomes):
    """The tag around the two is a Box, which leads to a Frame: the order gives the Frame another type."""
    around = [('Box', 2, [('el', ('P', 2, [0])), ('el', ('H2', 2, [1]))])]
    path = chapter(tmp_path, **styled(around, Frame=was, Box='Frame', OldTitle='P'))
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        pdf.Root.StructTreeRoot.K[0].K[-1].S = pikepdf.Name.Frame
        pdf.save(path)
    assert len(automatic(result(tmp_path, monkeypatch, path, name='kept')[0])) == 1
    log, out = result(tmp_path, monkeypatch, path, rolemap={'Frame': becomes})
    assert 'joined' not in log and reasons(log) == [labeljoin.CONTAINER], log.get(labeljoin.LOG)


def test_a_role_map_that_goes_in_a_circle_joins_nothing(tmp_path, monkeypatch):
    path = chapter(tmp_path, **styled(ALIAS, OldTitle='TitleAlias', TitleAlias='OldTitle'))
    log, _out = result(tmp_path, monkeypatch, path)
    assert 'joined' not in log


def around(*styles):
    """The label and its title together in one tag, or in one inside the other."""
    inner = [('el', ('P', 2, [0])), ('el', ('H2', 2, [1]))]
    for style in reversed(styles):
        inner = [('el', (style, 2, inner))]
    return [inner[0][1]]


INSIDE = [('P', 2, [('el', ('Span', 2, [('el', ('Box', 2, [0]))]))]), ('H2', 2, [1])]


@pytest.mark.parametrize(
    'tags, roles',
    [
        (around('Box'), {'Box': 'Frame', 'Frame': 'Box'}),
        (around('Box', 'Sect'), {'Box': 'Frame', 'Frame': 'Box'}),
        (around('Alias'), {'Alias': 'Box', 'Box': 'Frame', 'Frame': 'Box'}),
        (around('Box'), {'Box': 'Box'}),
        (around('Sect'), {'Sect': 'Div', 'Div': 'Sect'}),
        (INSIDE, {'Box': 'Frame', 'Frame': 'Box'}),
    ],
    ids=['around', 'further out', 'a way into it', 'itself', 'standard types', 'inside the label'],
)
def test_a_circle_around_or_inside_the_two_joins_nothing(tmp_path, monkeypatch, tags, roles):
    path = chapter(tmp_path, **styled(tags, **roles, OldTitle='P'))
    log, out = result(tmp_path, monkeypatch, path)
    assert 'joined' not in log and reasons(log) == [labeljoin.CIRCLE]
    assert WHOLE not in [t for t, _ in titles(out)]


@pytest.mark.parametrize(
    'tags, roles, order',
    [
        (around('Box'), {'Box': 'Frame', 'Frame': 'Box'}, {'Box': 'P'}),
        (around('Box'), {'Box': 'Frame', 'Frame': 'Sect'}, {}),
        (around('Sect'), {}, {}),
        (around('Sect'), {'Sect': 'Sect', 'Document': 'Document'}, {}),
        (INSIDE, {'Box': 'Span'}, {}),
    ],
    ids=['the order ends the circle', 'a longer way', 'a section', 'a type named as itself', 'inside the label'],
)
def test_a_known_type_around_or_inside_the_two_lets_them_join(tmp_path, monkeypatch, tags, roles, order):
    path = chapter(tmp_path, **styled(tags, **roles, OldTitle='P'))
    log, out = result(tmp_path, monkeypatch, path, **({'rolemap': order} if order else {}))
    assert len(automatic(log)) == 1 and WHOLE in [t for t, _ in titles(out)]


def test_a_standard_tag_that_the_order_gives_another_level_is_no_alias_of_itself(tmp_path, monkeypatch):
    """ "H2 → P" is carried out on the tags named H2 alone: a style that leads to H2 stays a heading and keeps its label."""
    path = chapter(
        tmp_path,
        more=[(0, 'Tides', 72, 740, None)],
        more_tags=[('H2', 3, [0])],
        **styled(ALIAS, OldTitle='H2', TitleAlias='OldTitle'),
    )
    log, out = result(tmp_path, monkeypatch, path, rolemap={'H2': 'P'})
    assert len(automatic(log)) == 1 and type_in(out, 4) == 'H2' and WHOLE in [t for t, _ in titles(out)]


# ------------------------------------------------------------------ the bookmark of a label on two lines
@pytest.mark.parametrize('label', [[0, 2], [3]], ids=['two runs', 'one run'])
def test_the_bookmark_of_a_label_on_two_lines_has_its_space(tmp_path, monkeypatch, label):
    lines = [(1, TITLE, 72, 640, {'_size': 20})]
    if label == [3]:
        lines += [(3, 'CHAPTER', 72, 700, None), (3, '3', 72, 680, None)]
    else:
        lines += [(0, 'CHAPTER', 72, 700, None), (2, '3', 72, 680, None)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, label), ('H2', 2, [1])])
    log, out = result(tmp_path, monkeypatch, path)
    assert [row['reads'] for row in automatic(log)] == [WHOLE]
    title, top = titles(out)[1]
    assert title == WHOLE and 700 < top < 720  # it leads above the label's first line


def test_a_word_of_the_label_in_two_runs_gets_no_space(tmp_path, monkeypatch):
    lines = [(0, 'CHAP', 72, 700, None), (2, 'TER 3', 72 + 34, 700, None), (1, TITLE, 72, 670, {'_size': 20})]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0, 2]), ('H2', 2, [1])])
    log, out = result(tmp_path, monkeypatch, path)
    reads = [row['reads'] for row in automatic(log)]
    assert reads in ([WHOLE], []) and all(t in (WHOLE, 'Harbors and Boats', TITLE) for t, _ in titles(out))


# ------------------------------------------------------------------ beside the decisions of the AI
def test_a_title_with_a_spoken_text_keeps_it(tmp_path, monkeypatch):
    path = chapter(tmp_path)
    label, title = tag_names(path, 4, 5)
    said = [{'obj': title, 'text': 'The Old Harbor'}]
    log, out = result(tmp_path, monkeypatch, path, actual_text=said)
    assert reasons(log) == [labeljoin.SPOKEN] and 'joined' not in log and heard(out)[4] == ('P', LABEL)
    alone, _ = result(tmp_path, monkeypatch, path, name='alone', actual_text=[{'obj': label, 'text': 'Chapter Three'}])
    assert reasons(alone) == [labeljoin.NAMED]


def spans(depth, **more):
    """The label's run in Spans inside each other, the innermost with these entries."""
    tag = ('Span', 2, [0], more)
    for _ in range(depth - 1):
        tag = ('Span', 2, [('el', tag)])
    return [('P', 2, [('el', tag)]), ('H2', 2, [1])]


@pytest.mark.parametrize('depth', [1, 2, 3])
@pytest.mark.parametrize('key', ['ActualText', 'Alt', 'E'])
def test_a_label_with_other_words_in_a_tag_inside_it_is_left_alone(tmp_path, monkeypatch, key, depth):
    path = chapter(tmp_path, tags=spans(depth, **{key: 'Section Nine'}))
    log, out = result(tmp_path, monkeypatch, path)
    assert 'joined' not in log and reasons(log) == [labeljoin.SPOKEN_LABEL]
    assert WHOLE not in [t for t, _ in titles(out)]


@pytest.mark.parametrize('depth', [1, 2, 3])
def test_a_label_in_plain_inline_tags_is_joined(tmp_path, monkeypatch, depth):
    log, out = result(tmp_path, monkeypatch, chapter(tmp_path, tags=spans(depth)))
    assert len(automatic(log)) == 1 and WHOLE in [t for t, _ in titles(out)]


def test_a_reading_inside_the_title_stays_where_it_is(tmp_path, monkeypatch):
    """The words of a part of the title that are read in another way: the part keeps its tag, and the label comes before it."""
    inner = ('el', ('Span', 2, [2], {'ActualText': "Hawai'i"}))
    lines = [HEAD[0], (1, 'The Harbors of ', 72, 670, None), (2, 'Hawaii', 150, 670, None)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1, inner])])
    log, out = result(tmp_path, monkeypatch, path)
    assert len(automatic(log)) == 1
    with pikepdf.open(out) as pdf:
        heading = pdf.Root.StructTreeRoot.K[0].K[4]
        assert str(heading.S) == '/H2' and '/ActualText' not in heading
        assert str(heading.K[-1].S) == '/Span' and str(heading.K[-1].ActualText) == "Hawai'i"


def test_the_joins_and_refusals_of_the_ai_stay_the_same(tmp_path, monkeypatch):
    lines = [*HEAD, (2, 'A Short History', 72, 645, None)]
    path = chapter(tmp_path, lines=lines, tags=[('P', 2, [0]), ('H2', 2, [1]), ('P', 2, [2])])
    label, title, subtitle = tag_names(path, 4, 5, 6)
    asked = [{'obj': label, 'into': title}, {'obj': subtitle, 'into': title}]
    log, out = result(tmp_path, monkeypatch, path, join=asked)
    assert len(log['joined']) == 2 and not automatic(log) and heard(out)[4][1] == LABEL + TITLE + 'A Short History'
    # the AI's own join of the subtitle names the title, so the label is left to a person
    log, _ = result(tmp_path, monkeypatch, path, name='one', join=asked[1:])
    assert len(log['joined']) == 1 and not automatic(log) and reasons(log) == [labeljoin.NAMED]
    # a refused one is refused as before, and is not tried again
    log, _ = result(tmp_path, monkeypatch, path, name='bad', join=[{'obj': title, 'into': label}])
    assert [x['why'] for x in log['rejected']] == [joinheads.NO_HEADING] and reasons(log) == [labeljoin.NAMED]


def test_a_level_that_the_order_gives_the_title_is_kept(tmp_path, monkeypatch):
    path = chapter(tmp_path, tags=[('P', 2, [0]), ('P', 2, [1])])
    (title,) = tag_names(path, 5)
    log, out = result(tmp_path, monkeypatch, path, retype=[{'obj': title, 'type': 'H2'}])
    assert len(automatic(log)) == 1 and heard(out)[4] == ('H2', LABEL + TITLE) and not log['rejected']


def with_bookmarks(pdf):
    with pdf.open_outline() as outline:
        outline.root.append(pikepdf.OutlineItem('Chapter Three: my own words', 1, 'XYZ', top=650))


def test_the_bookmarks_of_the_book_itself_stay(tmp_path, monkeypatch):
    path = chapter(tmp_path, change=with_bookmarks)
    log, out = result(tmp_path, monkeypatch, path)
    assert len(automatic(log)) == 1 and titles(out) == titles(path) == [('Chapter Three: my own words', 650)]


# ------------------------------------------------------------------ labels given back from the hidden lines
def opening(label=LABEL, tag='H2'):
    """A page whose title is read, with the label above it hidden like a running head."""
    text = [T(TEXT, 200), T('A second paragraph of the same page.', 230)]
    return [T(label, 60, tag=None, size=12), T(TITLE, 90, tag=tag, size=18), *text]


PAGES = [[T('Harbors and Boats', 60, tag='H1', size=20), T(TEXT, 200)], opening(), [T(TEXT, 120)]]
REUSED = record((2, LABEL, 'reused'))


@pytest.fixture(scope='module')
def given_back(tmp_path_factory):
    """(the log, the result, the input) of a book whose label came back and was joined, with a clean verify.py."""
    folder = tmp_path_factory.mktemp('late')
    log, out, src = applied(folder, PAGES, REUSED, form=False)
    return log, out, src


def test_a_label_given_back_becomes_the_start_of_its_title(given_back):
    log, out, src = given_back
    (row,) = log[restoreline.LOG]
    assert row['done'] and row['joined'] is False and row['role'] == 'P'
    assert (row['heading_join']['level'], row['heading_join']['reads']) == (2, WHOLE)
    assert log['joined'] == [
        {'page': 2, 'text': LABEL, 'into': TITLE, 'reads': WHOLE, 'auto': True, 'source': 'restored'}
    ]
    was, now = heard(src), heard(out)
    assert now[2] == ('H2', LABEL + TITLE) and now[:2] + now[3:] == was[:2] + was[3:]
    assert restoreline.outcome(row) == ', as the start of the level 2 heading below it'
    ver = json.load(open(f'{out}.verify.json'))
    assert ver['restored_lines'] == {'checked': 1, 'problems': []} and ver['structure_rules']['labels'] == []


def test_its_bookmark_begins_with_the_label_and_leads_to_it(given_back):
    log, out, _src = given_back
    assert log['bookmarks']['built'] and [t for t, _ in titles(out)] == ['Harbors and Boats', WHOLE]
    with pikepdf.open(out) as pdf:
        height = float(pdf.pages[1].mediabox[3])
    top = titles(out)[1][1]
    assert height - 60 <= top <= height - 50  # above the label, not above the title 30 points further down


def without_label(tmp_path, *args, **more):
    """The label came back as a paragraph of its own: nothing is joined."""
    log, out, _src = applied(tmp_path, *args, form=False, **more)
    (row,) = log[restoreline.LOG]
    assert 'joined' not in log and 'heading_join' not in row and row['done']
    assert (row['role'], LABEL) in heard(out)
    assert json.load(open(f'{out}.verify.json'))['restored_lines']['problems'] == []
    return log


def test_a_line_that_a_person_decided_about_is_never_joined(tmp_path):
    for n, role in enumerate(('P', 'H2')):
        folder = tmp_path / str(n)
        folder.mkdir()
        log = without_label(folder, PAGES, record((2, LABEL, 'edge')), choices=[choice(2, LABEL, role)])
        assert labeljoin.LOG not in log


def test_a_label_given_back_that_a_person_keeps_apart(tmp_path):
    log = without_label(tmp_path, PAGES, REUSED, keep_apart=[{'page': 2, 'text': LABEL, 'into': TITLE}])
    assert log[labeljoin.LOG]['kept_apart'][0]['source'] == 'restored'


def spoken(pdf):
    pdf.Root.StructTreeRoot.K[0].K[2].ActualText = pikepdf.String('The Old Harbour')


def test_a_title_that_is_read_by_other_words_takes_no_label_given_back(tmp_path):
    assert reasons(without_label(tmp_path, PAGES, REUSED, change=spoken)) == [labeljoin.SPOKEN]


def test_words_drawn_in_a_form_are_left_alone(tmp_path):
    log, _out, _src = applied(tmp_path, PAGES, REUSED)
    assert 'joined' not in log and reasons(log) == [labeljoin.UNREAD]


def test_an_older_bookmark_tree_is_not_touched_by_a_label_given_back(tmp_path):
    log, out, _src = applied(tmp_path, PAGES, REUSED, form=False, change=with_bookmarks)
    assert len(automatic(log)) == 1 and titles(out) == [('Chapter Three: my own words', 650)]


# ------------------------------------------------------------------ a joined label that is not as the log says
def heading_of(pdf):
    return pdf.Root.StructTreeRoot.K[0].K[2]


def other_level(pdf, _row):
    heading_of(pdf).S = pikepdf.Name.H3


def no_heading(pdf, _row):
    heading_of(pdf).S = pikepdf.Name.P


def label_last(pdf, _row):
    heading = heading_of(pdf)
    heading.K = pikepdf.Array([*list(heading.K)[2:], *list(heading.K)[:2]])


def label_in_disorder(pdf, _row):
    heading = heading_of(pdf)
    heading.K = pikepdf.Array([*reversed(list(heading.K)[:2]), *list(heading.K)[2:]])


def title_word_lost(pdf, _row):
    heading = heading_of(pdf)
    heading.K = pikepdf.Array(list(heading.K)[:-1])


def title_word_twice(pdf, _row):
    heading = heading_of(pdf)
    heading.K = pikepdf.Array([*list(heading.K), list(heading.K)[-1]])


def label_apart(pdf, _row):
    """The label is a paragraph of its own again, although the log says that it is part of the heading."""
    heading, doc = heading_of(pdf), pdf.Root.StructTreeRoot.K[0]
    kids = list(heading.K)
    own = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=heading.Pg, K=pikepdf.Array(kids[:2])
        )
    )
    heading.K = pikepdf.Array(kids[2:])
    doc.K = pikepdf.Array([*list(doc.K)[:2], own, *list(doc.K)[2:]])


def other_words_heard(pdf, _row):
    heading_of(pdf).ActualText = pikepdf.String('Something else')


def more_words_in_the_heading(pdf, _row):
    """The first words of the next paragraph stand in the heading too."""
    heading, after = heading_of(pdf), pdf.Root.StructTreeRoot.K[0].K[3]
    heading.K = pikepdf.Array([*list(heading.K), list(after.K)[0]])
    after.K = pikepdf.Array(list(after.K)[1:])


def record_says_more(_pdf, row):
    row['heading_join']['reads'] += ' and Its Boats'


def record_without_label(_pdf, row):
    row['heading_join']['reads'] = TITLE


def record_of_another_level(_pdf, row):
    row['heading_join']['level'] = 3


def record_damaged(_pdf, row):
    row['heading_join'] = None


def record_of_both(_pdf, row):
    row['joined'] = True


def marked(pdf, old, new):
    page = pdf.pages[1]
    data = page.Contents.read_bytes()
    assert old in data
    page.Contents = pdf.make_stream(data.replace(old, new, 1))


def first_mark(pdf):
    """How the label's first piece of marked content opens."""
    first = list(heading_of(pdf).K)[0]
    return b'/MCID %d ' % (first if isinstance(first, int) else int(first.MCID))


def text_in_the_mark(pdf, _row):
    marked(pdf, first_mark(pdf), b'/ActualText (Wrong) ' + first_mark(pdf))


def text_by_a_name(pdf, _row):
    number = int(first_mark(pdf).split()[1])
    named = pikepdf.Dictionary(MCID=number, ActualText=pikepdf.String('Wrong'))
    pdf.pages[1].Resources.Properties = pikepdf.Dictionary(MC0=named)
    data = pdf.pages[1].Contents.read_bytes()
    found = re.search(rb'<<[^<>]*/MCID %d\s*>>' % number, data)
    marked(pdf, found[0], b'/MC0')


def expansion_in_the_mark(pdf, _row):
    marked(pdf, first_mark(pdf), b'/E (Chapter Three) ' + first_mark(pdf))


def text_around_the_page(pdf, _row):
    data = pdf.pages[1].Contents.read_bytes()
    pdf.pages[1].Contents = pdf.make_stream(b'/Span <</ActualText (Wrong)>> BDC\n' + data + b'\nEMC')


def text_inside_the_run(pdf, _row):
    data = pdf.pages[1].Contents.read_bytes()
    begin = data.index(b'BDC', data.index(first_mark(pdf))) + 3
    end = data.index(b'EMC', begin)
    data = data[:begin] + b' /Span <</ActualText (Wrong)>> BDC ' + data[begin:end] + b' EMC ' + data[end:]
    pdf.pages[1].Contents = pdf.make_stream(data)


def expansion_on_the_heading(pdf, _row):
    heading_of(pdf).E = pikepdf.String('The Third Chapter')


TAMPERED = [
    text_in_the_mark,
    text_by_a_name,
    expansion_in_the_mark,
    text_around_the_page,
    text_inside_the_run,
    expansion_on_the_heading,
    other_level,
    no_heading,
    label_last,
    label_in_disorder,
    title_word_lost,
    title_word_twice,
    label_apart,
    other_words_heard,
    more_words_in_the_heading,
    record_says_more,
    record_without_label,
    record_of_another_level,
    record_damaged,
    record_of_both,
]


@pytest.mark.parametrize('change', TAMPERED, ids=lambda f: f.__name__)
def test_a_joined_label_that_is_not_as_the_log_says_is_reported(tmp_path, given_back, change):
    log, out, _src = given_back
    log, path = json.loads(json.dumps(log)), str(tmp_path / 'changed.pdf')
    shutil.copy(out, path)
    assert restorecheck.misread(path, log) == []
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        change(pdf, log[restoreline.LOG][0])
        pdf.save(path)
    (problem,) = restorecheck.misread(path, log)
    assert (problem['page'], problem['text']) == (2, LABEL) and problem['why']


def the_printed_words(pdf):
    """The label's first piece says in its mark what it prints: a reader hears nothing else."""
    marked(pdf, first_mark(pdf), b'/ActualText (CHAPTER) ' + first_mark(pdf))


def the_title_s_own_reading(pdf):
    """A part of the title has a spoken text of its own, as the language step or a hyphen gives it: the label is not a part of it."""
    last = int(list(heading_of(pdf).K)[-1])
    marked(pdf, b'/MCID %d ' % last, b'/ActualText (Harbour) /MCID %d ' % last)


@pytest.mark.parametrize('change', [the_printed_words, the_title_s_own_reading], ids=lambda f: f.__name__)
def test_a_spoken_text_that_takes_nothing_from_the_label_is_fine(tmp_path, given_back, change):
    log, out, _src = given_back
    path = str(tmp_path / 'changed.pdf')
    shutil.copy(out, path)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        change(pdf)
        pdf.save(path)
    assert restorecheck.misread(path, log) == []


@pytest.mark.parametrize('where', ['in the form', 'around the form', 'the printed words'])
def test_a_line_given_back_in_a_form_is_held_against_its_marks_too(tmp_path, where):
    log, out, _src = applied(tmp_path, PAGES, REUSED)
    assert restorecheck.misread(out, log) == []
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        page = pdf.pages[1]
        if where == 'around the form':
            page.Contents = pdf.make_stream(
                b'/Span <</ActualText (Wrong)>> BDC\n' + page.Contents.read_bytes() + b'\nEMC'
            )
        else:
            label = next(e for e in pdf.Root.StructTreeRoot.K[0].K if '/K' in e and len(heard_of(e, 2)) == 2)
            form, number = label.K[0].Stm, int(label.K[0].MCID)
            word = b'(CHAPTER)' if where == 'the printed words' else b'(Wrong)'
            data = form.read_bytes()
            assert b'/MCID %d ' % number in data
            form.write(data.replace(b'/MCID %d ' % number, b'/ActualText ' + word + b' /MCID %d ' % number, 1))
        pdf.save(out)
    problems = restorecheck.misread(out, log)
    assert [row['text'] for row in problems] == ([] if where == 'the printed words' else [LABEL])


def heard_of(tag, page):
    """The kids of a tag that is given back on this page: "CHAPTER" and "3" are its two pieces."""
    kids = list(tag.K) if isinstance(tag.K, pikepdf.Array) else [tag.K]
    return kids if str(tag.S) == '/P' and all(isinstance(k, pikepdf.Dictionary) and '/Stm' in k for k in kids) else []


@pytest.mark.parametrize(
    'props, joined',
    [(b'/ActualText (Wrong)', False), (b'/E (Chapter Three)', False), (b'/ActualText (CHAPTER 3)', True)],
)
def test_a_label_with_a_spoken_text_in_its_mark_is_joined_only_when_it_says_what_is_printed(
    tmp_path, monkeypatch, props, joined
):
    def change(pdf):
        data = pdf.pages[1].Contents.read_bytes()
        assert b'/MCID 0' in data
        pdf.pages[1].Contents = pdf.make_stream(data.replace(b'/MCID 0', props + b' /MCID 0', 1))

    log, _out = result(tmp_path, monkeypatch, chapter(tmp_path, change=change))
    assert len(automatic(log)) == joined and reasons(log) == ([] if joined else [labeljoin.SPOKEN_LABEL])
