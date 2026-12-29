"""test_tagdiff.py: the tag changes a hand edit made (#101): lib/tagdiff.py, through lib/handedit.changed().

    python -m pytest tests/test_tagdiff.py -q

Tiny hand-made PDFs: one page of tagged blocks (and a table), built again with one thing changed, as an edit in Acrobat's
Tags or Order panel would leave it, and saved with its objects renumbered. No book content; nothing is sent anywhere.
"""

import pikepdf
from lib import handedit, tagdiff
from test_handedit import figures_pdf
from test_synthetic import sections_pdf

N = pikepdf.Name
BLOCKS = [
    ('H1', 'A Short History'),
    ('P', 'The first paragraph opens the page.'),
    ('P', 'The second paragraph follows it.'),
    ('H2', 'Where the river runs'),
    ('P', 'The last paragraph closes the page.'),
]
TABLE = [
    [('TH', 'Year', 'Column'), ('TH', 'Rain', 'Column')],
    [('TD', '1990', ''), ('TD', '12', '')],
    [('TD', '1991', ''), ('TD', '14', '')],
]


def page_pdf(
    path,
    blocks=BLOCKS,
    order=None,
    untagged=(),
    artifact=(),
    table=None,
    renumber=False,
    rolemap=None,
    wrap=(),
    lists=None,
    nudge=None,
    row_order=None,
):
    """One page drawing blocks top to bottom (and a table under them). order: the block indexes in tag order (default
    as drawn); a block left out of order and not in untagged/artifact keeps its marked content but no tag. untagged: drawn
    with no marked content; artifact: drawn as /Artifact. table: rows of (TH|TD, text, scope). renumber: filler objects
    first, so every object number differs. rolemap: {custom: standard}. wrap: block indexes whose text sits in a Span
    under the tag. lists: lists of item texts, each an L > LI > LBody under the blocks (#182). nudge: {block index: points} the
    block is drawn higher by; row_order: the table's rows in tag order, as drawn otherwise (#183)."""
    pdf = pikepdf.new()
    if renumber:  # kept (a /Fillers array in the catalog), or the save drops them and nothing is renumbered
        pdf.Root.Fillers = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(Filler=True)) for _ in range(7)])
    font = pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    pdf.pages.append(
        pikepdf.Page(
            pikepdf.Dictionary(
                Type=N.Page,
                MediaBox=[0, 0, 432, 576],
                StructParents=0,
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
            )
        )
    )
    pg = pdf.pages[0].obj
    root = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N.Document, P=root))
    draw, owners, y = [], [], 540

    def el(s, parent, **kw):
        return pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=pikepdf.Name('/' + s), P=parent, Pg=pg, **kw))

    def mark(text, how='mc', dy=0):
        nonlocal y
        line = f'BT /F1 11 Tf 72 {y + dy} Td ({text}) Tj ET'
        y -= 18
        if how == 'none':
            draw.append(line + '\n')
            return None
        if how == 'artifact':
            draw.append(f'/Artifact BMC {line} EMC\n')
            return None
        m = len(owners)
        owners.append(None)
        draw.append(f'/Span <</MCID {m}>> BDC {line} EMC\n')
        return m

    tags = {}
    for i, (role, text) in enumerate(blocks):
        m = mark(text, 'none' if i in untagged else 'artifact' if i in artifact else 'mc', (nudge or {}).get(i, 0))
        if m is not None:
            tags[i] = (role, m)
    kids = []
    for i in range(len(blocks)) if order is None else order:
        if i not in tags:
            continue
        role, m = tags[i]
        if i in wrap:
            e = el(role, doc, K=pikepdf.Array())
            sp = el('Span', e, K=m)
            e.K = pikepdf.Array([sp])
            owners[m] = sp
        else:
            e = el(role, doc, K=m)
            owners[m] = e
        kids.append(e)
    for items in lists or []:
        l = el('L', doc, K=pikepdf.Array())
        lis = []
        for text in items:
            li = el('LI', l, K=pikepdf.Array())
            m = mark(text)
            b = el('LBody', li, K=m)
            owners[m] = b
            li.K = pikepdf.Array([b])
            lis.append(li)
        l.K = pikepdf.Array(lis)
        kids.append(l)
    if table:
        t = el('Table', doc, K=pikepdf.Array())
        trs = []
        for row in table:
            tr = el('TR', t, K=pikepdf.Array())
            cells = []
            for tag, text, scope in row:
                a = pikepdf.Dictionary(O=N('/Table'))
                if scope:
                    a.Scope = pikepdf.Name('/' + scope)
                c = el(tag, tr, A=a)
                m = mark(text)
                c.K = m
                owners[m] = c
                cells.append(c)
            tr.K = pikepdf.Array(cells)
            trs.append(tr)
        t.K = pikepdf.Array([trs[i] for i in (row_order or range(len(trs)))])
        kids.append(t)
    doc.K = pikepdf.Array(kids)
    root.K = doc
    if rolemap:
        root.RoleMap = pikepdf.Dictionary({'/' + k: pikepdf.Name('/' + v) for k, v in rolemap.items()})
    root.ParentTree = pdf.make_indirect(
        pikepdf.Dictionary(Nums=[0, pikepdf.Array([o if o is not None else pikepdf.Dictionary() for o in owners])])
    )
    pg.Contents = pikepdf.Stream(pdf, ''.join(draw).encode('latin-1'))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    return str(path)


def tag_changes(tmp_path, base_kw=None, **edited_kw):
    base = page_pdf(tmp_path / 'base.pdf', **(base_kw or {}))
    edited = page_pdf(tmp_path / 'edited.pdf', renumber=True, **edited_kw)
    ch = handedit.changed(base, edited)
    assert ch['tags_compared'] is True
    return ch


def nothing(ch, *but):
    for k in ('order_pages', 'tables', 'headings', 'tags_removed', 'roles', 'lists'):
        if k not in but:
            assert ch[k] == [], (k, ch[k])
    assert 'tags_rebuilt' not in ch


# ---- reading order
def test_two_paragraphs_swapped_on_a_page_are_an_order_change(tmp_path):
    ch = tag_changes(tmp_path, order=[0, 2, 1, 3, 4])
    # of a swapped pair, the one now read first is the one that moved (the rest keep the longest run in order)
    assert ch['order_pages'] == [{'page': 1, 'moved': 1, 'text': 'The second paragraph follows it.'}]
    assert ch['text_pages'] == []  # the drawing is the same: only the tags' order changed
    nothing(ch, 'order_pages')


def test_a_section_moved_to_another_page_lists_its_pages(tmp_path):
    base = sections_pdf(tmp_path / 'base.pdf', order=(1, 2, 3, 4))
    edited = sections_pdf(tmp_path / 'edited.pdf', order=(1, 3, 2, 4))  # each page reads as before; the order does not
    ch = handedit.changed(base, edited)
    assert [p['page'] for p in ch['order_pages']] in ([2], [3]) and ch['order_pages'][0]['moved'] == 1
    nothing(ch, 'order_pages')


def test_the_same_file_saved_again_with_new_object_numbers_has_no_tag_changes(tmp_path):
    nothing(tag_changes(tmp_path, base_kw={'table': TABLE}, table=TABLE))
    ch = handedit.changed(figures_pdf(tmp_path / 'a.pdf'), figures_pdf(tmp_path / 'b.pdf', shuffle=True))
    assert ch['tags_compared'] is True
    nothing(ch)


# ---- tags that hold the same text, or none (#183)
TWINS = [
    ('H1', 'A Short History'),
    ('P', 'The same words twice.'),
    ('P', 'The same words twice.'),
    ('P', 'Something else entirely.'),
]
ANSWERS = [
    [('TH', 'Answer', 'Column')],
    [('TD', 'Yes', '')],
    [('TD', 'No', '')],
    [('TD', 'Yes', '')],
    [('TD', 'No', '')],
]


def test_two_figures_with_no_text_swapped_on_a_page_are_an_order_change(tmp_path):
    ch = handedit.changed(
        figures_pdf(tmp_path / 'a.pdf'), figures_pdf(tmp_path / 'b.pdf', shuffle=True, fig_order=[1, 0])
    )
    assert [(p['page'], p['moved']) for p in ch['order_pages']] == [(1, 1)]
    assert ch['figures'] == [] and ch['figures_lost'] == [] and ch['tags_compared'] is True
    nothing(ch, 'order_pages')


def test_two_figures_drawn_as_vector_art_are_placed_by_their_layout_box(tmp_path):
    a = figures_pdf(tmp_path / 'a.pdf', vector=True)
    ch = handedit.changed(a, figures_pdf(tmp_path / 'b.pdf', shuffle=True, vector=True, fig_order=[1, 0]))
    assert [(p['page'], p['moved']) for p in ch['order_pages']] == [(1, 1)] and ch['new_images'] == []
    nothing(ch, 'order_pages')
    nothing(handedit.changed(a, figures_pdf(tmp_path / 'c.pdf', shuffle=True, vector=True)))  # saved again: nothing
    imgs, chars = handedit.read(a)
    figs = [e for e in tagdiff.walk(a, chars, imgs) if e['role'] == 'Figure']
    assert len(figs) == 2 and figs[0]['at'][1] < figs[1]['at'][1]  # the first is drawn higher up


def test_two_paragraphs_with_the_same_words_swapped_are_an_order_change(tmp_path):
    ch = tag_changes(tmp_path, base_kw={'blocks': TWINS}, blocks=TWINS, order=[0, 2, 1, 3])
    assert [(p['page'], p['moved'], p['text']) for p in ch['order_pages']] == [(1, 1, 'The same words twice.')]
    nothing(ch, 'order_pages')


def test_repeated_table_cells_read_in_a_new_order_are_an_order_change(tmp_path):
    ch = tag_changes(
        tmp_path, base_kw={'table': ANSWERS}, table=ANSWERS, row_order=[0, 3, 2, 1, 4]
    )  # the two Yes rows trade places
    assert ch['order_pages'] and ch['order_pages'][0]['page'] == 1 and ch['tables'] == []
    nothing(ch, 'order_pages')
    nothing(tag_changes(tmp_path, base_kw={'table': ANSWERS}, table=ANSWERS))


def test_a_block_that_only_moves_a_few_points_is_not_a_change_even_among_twins(tmp_path):
    nothing(
        tag_changes(tmp_path, base_kw={'blocks': TWINS}, blocks=TWINS, nudge={1: 3, 3: 2})
    )  # twin and unique block both nudged
    nothing(tag_changes(tmp_path, base_kw={'blocks': TWINS}, blocks=TWINS))  # saved again, new object numbers


def test_twins_are_not_told_apart_when_the_files_hold_a_different_number_of_them(tmp_path):
    ch = tag_changes(tmp_path, base_kw={'blocks': TWINS}, blocks=TWINS + [TWINS[1]], order=[0, 2, 1, 3, 4])
    assert ch['order_pages'] == []  # one was added: matched as before, never guessed from position


def test_page_order_marks_the_swapped_twin_and_figures_are_placed_by_their_image(tmp_path):
    def walked_with(name, **kw):
        path = page_pdf(tmp_path / name, blocks=TWINS, **kw)
        imgs, chars = handedit.read(path)
        return tagdiff.walk(path, chars, imgs)

    base, ed = walked_with('b.pdf'), walked_with('e.pdf', order=[0, 2, 1, 3])
    mv = tagdiff.moved(base, ed)
    tags, _ = tagdiff.page_order(ed, mv, 1)
    assert len(mv) == 1 and sum(1 for t in tags if t.get('moved')) == 1
    path = figures_pdf(tmp_path / 'f.pdf')
    imgs, chars = handedit.read(path)
    figs = [e for e in tagdiff.walk(path, chars, imgs) if e['role'] == 'Figure']
    assert (
        len(figs) == 2 and all(f['at'] for f in figs) and figs[0]['at'][1] < figs[1]['at'][1]
    )  # the first is drawn higher up
    assert all(f['at'] is None for f in tagdiff.walk(path, chars) if f['role'] == 'Figure')  # no images given: no place


# ---- headings
def test_a_heading_given_a_new_level_is_listed_with_both_levels(tmp_path):
    blocks = list(BLOCKS)
    blocks[3] = ('H3', blocks[3][1])
    ch = tag_changes(tmp_path, blocks=blocks)
    assert ch['headings'] == [
        {'page': 1, 'change': 'level', 'text': 'Where the river runs', 'before': 'H2', 'after': 'H3'}
    ]
    nothing(ch, 'headings')


def test_a_heading_added_and_one_removed_are_listed(tmp_path):
    blocks = list(BLOCKS)
    blocks[0] = ('P', blocks[0][1])
    blocks[1] = ('H2', blocks[1][1])
    ch = tag_changes(tmp_path, blocks=blocks)
    assert [(h['change'], h['level'], h['text']) for h in ch['headings']] == [
        ('removed', 'H1', 'A Short History'),
        ('added', 'H2', 'The first paragraph opens the page.'),
    ]


def test_a_heading_read_at_another_place_is_an_order_change_not_a_heading_change(tmp_path):
    ch = tag_changes(tmp_path, order=[0, 1, 2, 4, 3])  # the H2 now read after the paragraph under it (found on hawaii3)
    assert ch['headings'] == [] and ch['order_pages'] and ch['order_pages'][0]['page'] == 1
    blocks = list(BLOCKS)
    blocks[3] = ('H3', blocks[3][1])
    ch = tag_changes(tmp_path, blocks=blocks, order=[0, 1, 2, 4, 3])  # moved and given a new level
    assert [(h['change'], h['before'], h['after']) for h in ch['headings']] == [('level', 'H2', 'H3')]


def test_a_rolemapped_heading_is_read_by_its_standard_level(tmp_path):
    blocks = list(BLOCKS)
    blocks[3] = ('Subhead', blocks[3][1])
    nothing(tag_changes(tmp_path, blocks=blocks, rolemap={'Subhead': 'H2'}))
    ch = tag_changes(tmp_path, blocks=blocks, rolemap={'Subhead': 'H4'})
    assert [(h['before'], h['after']) for h in ch['headings']] == [('H2', 'H4')]


# ---- tables
def test_a_table_header_cell_made_a_data_cell_and_a_changed_scope_are_listed(tmp_path):
    t = [list(r) for r in TABLE]
    t[0][1] = ('TD', 'Rain', '')
    ch = tag_changes(tmp_path, base_kw={'table': TABLE}, table=t)
    assert ch['tables'] == [
        {
            'page': 1,
            'change': 'structure',
            'rows': [3, 3],
            'header_cells': [2, 1],
            'scope_changed': 0,
            'cells_changed': 1,
            'index': 0,
        }
    ]
    t = [list(r) for r in TABLE]
    t[0][0] = ('TH', 'Year', 'Row')
    ch = tag_changes(tmp_path, base_kw={'table': TABLE}, table=t)
    assert ch['tables'] == [
        {
            'page': 1,
            'change': 'structure',
            'rows': [3, 3],
            'header_cells': [2, 2],
            'scope_changed': 1,
            'cells_changed': 0,
            'index': 0,
        }
    ]
    nothing(ch, 'tables')


def test_a_row_taken_out_and_a_table_untagged(tmp_path):
    ch = tag_changes(tmp_path, base_kw={'table': TABLE}, table=TABLE[:2] + [[('TD', '1991', ''), ('TD', '14', '')]])
    nothing(ch)  # the same table, built again: no change
    ch = tag_changes(tmp_path, base_kw={'table': TABLE}, table=None)
    assert [t['change'] for t in ch['tables']] == ['removed']


# ---- tags removed
def test_a_tag_removed_with_its_content_left_untagged_or_artifact_is_listed(tmp_path):
    ch = tag_changes(tmp_path, untagged=(2,), artifact=(4,))
    assert ch['tags_removed'] == [
        {'page': 1, 'role': 'P', 'text': 'The second paragraph follows it.', 'now': 'untagged'},
        {'page': 1, 'role': 'P', 'text': 'The last paragraph closes the page.', 'now': 'artifact'},
    ]
    ch = tag_changes(tmp_path, order=[0, 1, 3, 4])  # marked content whose tag is gone (an orphan MCID)
    assert [(t['text'], t['now']) for t in ch['tags_removed']] == [('The second paragraph follows it.', 'untagged')]
    nothing(ch, 'tags_removed')


def test_text_deleted_with_its_tag_is_a_text_change_not_a_removed_tag(tmp_path):
    ch = tag_changes(tmp_path, blocks=BLOCKS[:4])
    assert ch['tags_removed'] == [] and ch['text_pages'] and ch['order_pages'] == []


def test_a_retagged_paragraph_is_not_a_removed_tag(tmp_path):
    blocks = list(BLOCKS)
    blocks[1] = ('LBody', blocks[1][1])
    ch = tag_changes(tmp_path, blocks=blocks)
    assert ch['tags_removed'] == [] and len(ch['roles']) == 1  # it is a role change instead (#182)


def test_a_lost_figure_is_not_also_a_removed_tag(tmp_path):
    ch = handedit.changed(
        figures_pdf(tmp_path / 'a.pdf'), figures_pdf(tmp_path / 'b.pdf', shuffle=True, untag_first=True)
    )
    assert len(ch['figures_lost']) == 1 and ch['tags_removed'] == []


# ---- roles (#182)
def role_entry(tmp_path, i, role, **kw):
    blocks = list(BLOCKS)
    blocks[i] = (role, blocks[i][1])
    return tag_changes(tmp_path, blocks=blocks, **kw)


def test_a_paragraph_made_a_list_item_a_caption_or_a_span_is_listed_with_both_roles(tmp_path):
    for role in ('LBody', 'Caption', 'Span'):
        ch = role_entry(tmp_path, 1, role)
        assert ch['roles'] == [
            {'page': 1, 'text': 'The first paragraph opens the page.', 'before': 'P', 'after': role}
        ], role
        nothing(ch, 'roles')


def test_a_list_item_made_a_paragraph_is_listed(tmp_path):
    blocks = list(BLOCKS)
    blocks[1] = ('LBody', blocks[1][1])
    ch = tag_changes(tmp_path, base_kw={'blocks': blocks})
    assert [(r['before'], r['after']) for r in ch['roles']] == [('LBody', 'P')]
    nothing(ch, 'roles')


def test_a_rolemapped_role_that_changes_nothing_is_not_listed(tmp_path):
    base = list(BLOCKS)
    base[1] = ('Para', base[1][1])
    nothing(tag_changes(tmp_path, base_kw={'blocks': base, 'rolemap': {'Para': 'P'}}, blocks=BLOCKS))
    ch = tag_changes(
        tmp_path, base_kw={'blocks': base, 'rolemap': {'Para': 'P'}}, blocks=base, rolemap={'Para': 'Caption'}
    )
    assert [(r['before'], r['after']) for r in ch['roles']] == [('P', 'Caption')]


def test_text_wrapped_in_a_span_under_the_same_tag_is_not_a_role_change(tmp_path):
    nothing(tag_changes(tmp_path, wrap=(1, 2)))


def test_a_paragraph_made_a_heading_is_a_heading_change_only(tmp_path):
    ch = role_entry(tmp_path, 1, 'H2')
    assert ch['roles'] == [] and len(ch['headings']) == 1
    nothing(ch, 'headings')


def test_a_retagged_paragraph_that_was_also_moved_is_still_listed(tmp_path):
    ch = role_entry(tmp_path, 1, 'LBody', order=[0, 2, 3, 4, 1])
    assert [(r['before'], r['after']) for r in ch['roles']] == [('P', 'LBody')]


# ---- lists (#182)
ITEMS = [['Apples are red.', 'Pears are green.', 'Plums are purple.']]


def test_list_items_merged_or_split_are_listed_and_an_unchanged_list_is_not(tmp_path):
    nothing(tag_changes(tmp_path, base_kw={'lists': ITEMS}, lists=ITEMS))
    ch = tag_changes(
        tmp_path, base_kw={'lists': ITEMS}, lists=[['Apples are red.', 'Pears are green. Plums are purple.']]
    )
    assert ch['lists'] == [
        {'page': 1, 'change': 'items', 'items': [3, 2], 'text': 'Pears are green. Plums are purple.'}
    ]
    ch = tag_changes(
        tmp_path, base_kw={'lists': ITEMS}, lists=[['Apples are red.', 'Pears are green.', 'Plums', 'are purple.']]
    )
    assert [x['items'] for x in ch['lists']] == [[3, 4]]
    nothing(ch, 'lists')


# ---- what can't be compared, and size
def test_an_untagged_file_says_tags_were_not_compared(tmp_path):
    base = page_pdf(tmp_path / 'base.pdf')
    with pikepdf.open(base) as pdf:
        del pdf.Root['/StructTreeRoot']
        pdf.save(tmp_path / 'bare.pdf')
    ch = handedit.changed(base, str(tmp_path / 'bare.pdf'))
    assert ch['tags_compared'] is False and ch['tags_why'] == 'the edited PDF has no tags' and 'order_pages' not in ch
    assert handedit.changed(str(tmp_path / 'bare.pdf'), base)['tags_why'] == 'the PDF it was made from has no tags'


MANY = [('P', f'Paragraph number {n} of the long page.') for n in range(30)]


def test_rebuilt_tags_are_said_once_not_listed(tmp_path):
    joined = [('P', ' '.join(t for _, t in MANY[i : i + 3])) for i in range(0, 30, 3)]  # Autotag made one tag of three
    ch = tag_changes(tmp_path, base_kw={'blocks': MANY}, blocks=joined)
    assert ch['tags_rebuilt'] is True and all(
        ch[k] == [] for k in ('order_pages', 'tables', 'headings', 'tags_removed', 'roles', 'lists')
    )


def test_lists_are_capped_with_a_total(tmp_path, monkeypatch):
    monkeypatch.setattr(tagdiff, 'CAP', 2)
    ch = tag_changes(tmp_path, base_kw={'blocks': MANY}, blocks=MANY, order=list(range(29, -1, -1)))
    assert len(ch['order_pages']) == 1  # one page: one entry, however many tags moved on it
    blocks = [('H1', t) for _, t in MANY]
    ch = tag_changes(tmp_path, base_kw={'blocks': blocks}, blocks=[('H2', t) for _, t in MANY])
    assert len(ch['headings']) == 2 and ch['headings_total'] == 30
    ch = tag_changes(tmp_path, base_kw={'blocks': MANY}, blocks=[('LBody', t) for _, t in MANY])
    assert len(ch['roles']) == 2 and ch['roles_total'] == 30


# ---- what the AI check reads (#103)
def walked(tmp_path, name, **kw):
    path = page_pdf(tmp_path / name, **kw)
    chars = handedit.read(path)[1]
    return tagdiff.walk(path, chars)


def test_moved_agrees_with_order_and_page_order_marks_only_the_swapped_tags(tmp_path):
    base, ed = walked(tmp_path, 'b.pdf'), walked(tmp_path, 'e.pdf', order=[0, 2, 1, 3, 4])
    mv = tagdiff.moved(base, ed)
    assert len(mv) == 1 and tagdiff.order(base, ed) == [{'page': 1, 'moved': 1, 'text': tagdiff._clip(mv[0]['own'])}]
    tags, left = tagdiff.page_order(ed, mv, 1)
    assert (
        left == 0
        and [t['role'] for t in tags] == ['H1', 'P', 'P', 'H2', 'P']
        and sum(1 for t in tags if t.get('moved')) == 1
    )
    assert tags[1]['text'].startswith('The second') and 'read_after' not in tags[1]


def test_page_order_keeps_the_tags_near_a_moved_one_when_it_must_cut(tmp_path):
    base, ed = walked(tmp_path, 'b.pdf'), walked(tmp_path, 'e.pdf', order=[0, 2, 1, 3, 4])
    tags, left = tagdiff.page_order(ed, tagdiff.moved(base, ed), 1, n=2)
    assert len(tags) == 2 and left == 3 and any(t.get('moved') for t in tags)


def test_a_section_read_away_from_its_printed_place_is_listed_by_its_pages(tmp_path):
    def els(name, order):
        path = sections_pdf(str(tmp_path / name), order)
        return tagdiff.walk(path, handedit.read(path)[1])

    assert tagdiff.read_away(els('a.pdf', (1, 2, 3, 4)), [1, 2, 3, 4]) == {
        1: [],
        2: [],
        3: [],
        4: [],
    }  # in print order: nothing
    ed = els('b.pdf', (1, 3, 2, 4))
    ents = tagdiff.containers(ed)
    assert (
        [e['style'] for e in ents] == ['Part', 'Sect', 'Sect', 'Sect', 'Sect']
        and ents[0]['first'] == 1
        and ents[0]['last'] == 4
    )
    got = tagdiff.read_away(ed, [1, 2, 3, 4])
    flagged = [p for p, v in got.items() if v]
    assert len(flagged) == 1 and flagged[0] in (2, 3)  # one of the swapped pair is read away
    (x,) = got[flagged[0]]
    assert x['tag'] == 'Sect' and x['pages'] == [flagged[0]] * 2 and x['read_between'][0] is not None


def test_a_section_read_after_the_one_that_skips_its_pages_is_listed_with_the_page_before_it(tmp_path):
    """#227: the pages a container skips are read from the edited copy's tags too."""
    path = sections_pdf(str(tmp_path / 'c.pdf'), (1, (2, 3, 7, 8, 9), (4, 5, 6), 10))
    ed = tagdiff.walk(path, handedit.read(path)[1])
    assert [e['ranges'] for e in tagdiff.containers(ed)] == [
        [[1, 10]],
        [[1, 1]],
        [[2, 3], [7, 9]],
        [[4, 6]],
        [[10, 10]],
    ]
    got = tagdiff.read_away(ed, [3, 5, 7])
    assert got[3] == got[7] == [] and [{k: x[k] for k in x if k != 'text'} for x in got[5]] == [
        {'tag': 'Sect', 'pages': [4, 6], 'read_after_page': 9}
    ]


def test_a_table_is_shown_in_the_work_orders_row_format_with_scope_and_its_index(tmp_path):
    t = [list(r) for r in TABLE]
    t[0][1] = ('TD', 'Rain', '')
    base, ed = walked(tmp_path, 'b.pdf', table=TABLE), walked(tmp_path, 'e.pdf', table=t)
    (x,) = tagdiff.tables(base, ed)
    g = tagdiff.grid(ed, x['index'])
    assert g == {
        'page': 1,
        'rows_total': 3,
        'rows': ['0: [TH Column] Year | [TD] Rain', '1: [TD] 1990 | [TD] 12', '2: [TD] 1991 | [TD] 14'],
    }
    assert tagdiff.grid(ed, 5) is None and tagdiff.grid(ed, 0, rows=1)['rows'] == ['0: [TH Column] Year | [TD] Rain']
