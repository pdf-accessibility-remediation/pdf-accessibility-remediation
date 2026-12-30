"""test_carryover.py: an earlier run's decisions carried onto a PDF edited by hand, by content (#105): lib/carryover.py.

    python -m pytest tests/test_carryover.py -q

Tiny hand-made PDFs (tests/test_tagdiff.py, tests/test_handedit.py), the edited one saved with its objects renumbered. No book
content; nothing is sent anywhere.
"""

import pytest
from lib import carryover
from test_tagdiff import page_pdf, BLOCKS, TABLE
from test_handedit import figures_pdf


def sides(tmp_path, base_kw=None, edited_kw=None, builder=page_pdf):
    b = carryover.read(builder(tmp_path / 'b.pdf', **(base_kw or {})))
    e = carryover.read(
        builder(tmp_path / 'e.pdf', **{'shuffle' if builder is figures_pdf else 'renumber': True, **(edited_kw or {})})
    )
    return b, e


def obj_of(side, role=None, text=None, fig=None):
    if fig is not None:
        return list(side['figs'])[fig]['obj'] if isinstance(side['figs'], list) else None
    return next(
        e['obj'] for e in side['els'] if e['role'] == role and (text is None or text in e['own'] or text in e['text'])
    )


def test_a_text_element_is_found_again_after_its_object_numbers_changed(tmp_path):
    b, e = sides(tmp_path)
    ob, oe = obj_of(b, 'H2', 'river'), obj_of(e, 'H2', 'river')
    assert ob != oe
    wo, c = carryover.carry({'retype': [{'obj': ob, 'type': 'H3'}], 'rolemap': {'X': 'H3'}}, b, e)
    assert wo['retype'] == [{'obj': oe, 'type': 'H3'}] and wo['rolemap'] == {'X': 'H3'}
    assert c['items'][f'retype:{oe}']['how'] == 'text' and c['not_carried'] == []


def test_a_figure_is_found_by_its_image_and_a_changed_image_is_left_to_a_person(tmp_path):
    b, e = sides(tmp_path, edited_kw={'colors': (b'\x00\xff\x00', b'\xff\x00\x00')}, builder=figures_pdf)
    blue, red = b['figs'][0], b['figs'][1]
    # #227: a text a person kept or approved for its quote was decided for the other PDF's page, so the mark stays behind
    wo, c = carryover.carry(
        {
            'alt': [
                {'obj': blue['obj'], 'alt': 'blue'},
                {'obj': red['obj'], 'alt': 'red', 'quote_decision': {'how': 'kept', 'by': 'Kim'}},
            ]
        },
        b,
        e,
    )
    new_red = next(f['obj'] for f in e['figs'] if f['shas'] == red['shas'])
    assert wo['alt'] == [{'obj': new_red, 'alt': 'red'}] and c['items'][f'alt:{new_red}']['how'] == 'image'
    assert [n['obj'] for n in c['not_carried']] == [blue['obj']] and 'image' in c['not_carried'][0]['why']


def test_a_repeated_text_is_not_guessed(tmp_path):
    blocks = BLOCKS + [('P', 'The second paragraph follows it.')]
    b, e = sides(tmp_path, {'blocks': blocks}, {'blocks': blocks})
    wo, c = carryover.carry({'retype': [{'obj': obj_of(b, 'P', 'second'), 'type': 'H3'}]}, b, e)
    assert 'retype' not in wo and 'more than once' in c['not_carried'][0]['why']


def test_a_repeated_text_is_decided_by_its_page_only_when_the_pages_are_the_same(tmp_path):
    # the same text twice on one page: still two candidates on that page, so never carried even with the same page count
    blocks = BLOCKS + [('P', 'The second paragraph follows it.')]
    b, e = sides(tmp_path, {'blocks': blocks}, {'blocks': blocks})
    wo, c = carryover.carry({'retype': [{'obj': obj_of(b, 'P', 'second'), 'type': 'H3'}]}, b, e)
    assert 'retype' not in wo


def test_an_element_whose_text_was_edited_is_not_carried(tmp_path):
    b, e = sides(tmp_path, edited_kw={'blocks': [BLOCKS[0], ('P', 'A different opening sentence.')] + BLOCKS[2:]})
    wo, c = carryover.carry({'actual_text': [{'obj': obj_of(b, 'P', 'first'), 'text': 'x'}]}, b, e)
    assert 'actual_text' not in wo and 'reads the same' in c['not_carried'][0]['why']


def test_a_table_is_found_by_its_cells_and_by_its_place_when_a_cell_changed(tmp_path):
    b, e = sides(tmp_path, {'table': TABLE}, {'table': TABLE})
    wo, c = carryover.carry({'tables': [{'obj': obj_of(b, 'Table'), 'header_rows': 1}]}, b, e)
    assert wo['tables'][0]['obj'] == obj_of(e, 'Table') and c['items'][f'tables:{obj_of(e, "Table")}']['how'] == 'text'
    other = [row[:] for row in TABLE]
    other[2] = [('TD', '1991', ''), ('TD', '99', '')]
    (tmp_path / 'x').mkdir()
    b, e = sides(tmp_path / 'x', {'table': TABLE}, {'table': other})
    wo, c = carryover.carry({'tables': [{'obj': obj_of(b, 'Table'), 'header_rows': 1}]}, b, e)
    assert c['items'][f'tables:{obj_of(e, "Table")}']['how'] == 'position'


def book_pdf(path, texts, renumber=False):
    """One page per text, each holding one tagged paragraph (a repeated text is a repeated paragraph on its page). A page can also be a list of
    (tag, text), drawn from the top down; a text with the tag Artifact is hidden from screen readers."""
    import pikepdf

    N = pikepdf.Name
    pdf = pikepdf.new()
    if renumber:
        pdf.Root.Fillers = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(Filler=True)) for _ in range(7)])
    font = pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    pages = [[('P', t)] if isinstance(t, str) else t for t in texts]
    for n, blocks in enumerate(pages):
        content, tagged = '', 0
        for i, (tag, t) in enumerate(blocks):
            mark = '/Artifact BMC' if tag == 'Artifact' else f'/{tag} <</MCID {tagged}>> BDC'
            tagged += tag != 'Artifact'
            content += f'{mark} BT /F1 11 Tf 72 {500 - 20 * i} Td ({t}) Tj ET EMC\n'
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=N.Page,
                    MediaBox=[0, 0, 432, 576],
                    StructParents=n,
                    Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                    Contents=pikepdf.Stream(pdf, content.encode('latin-1')),
                )
            )
        )
    root = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructTreeRoot))
    doc = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N.Document, P=root))
    nums, kids = pikepdf.Array(), []
    for n, blocks in enumerate(pages):
        tags = [
            pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + tag), P=doc, Pg=pdf.pages[n].obj, K=k))
            for k, tag in enumerate(tag for tag, _t in blocks if tag != 'Artifact')
        ]
        kids += tags
        nums.append(n)
        nums.append(pikepdf.Array(tags))
    doc.K = pikepdf.Array(kids)
    root.K = doc
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=nums))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path)
    return str(path)


BOOK = [
    'The title page',
    'Contents of the book',
    'Chapter one opens here',
    'Notes to the chapter',
    'Chapter two opens here',
    'Notes to the chapter',
    'An index of names',
]


def book_sides(tmp_path, edited, book=BOOK):
    return (
        carryover.read(book_pdf(tmp_path / 'b.pdf', book)),
        carryover.read(book_pdf(tmp_path / 'e.pdf', edited, renumber=True)),
    )


PAGE_WO = {
    'sections': {'toc_pages': [2], 'notes_pages': [4, 6], 'index_from': 7},
    'links': {'toc_text_fixes': [['a', 'b']]},
    'toc': {'item_styles': ['P'], 'pages': [2, 2]},
    'page_figures': [{'page': 1, 'alt': 'the cover'}],
    'adopt_orphans': [{'label': 'notes', 'pages': [4, 4]}],
    'move_section': [{'pages': [3, 4], 'before_page': 5, 'why': 'x'}],
    'artifacts': {
        'text_rules': [{'label': 'running head', 'pages': [3, 6]}],
        'untagged': [{'label': 'blank', 'pages': [1, 1]}],
    },
}


def test_page_based_keys_do_not_move_when_every_page_is_where_it_was(tmp_path):
    b, e = book_sides(tmp_path, BOOK)
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert (
        wo['sections'] == PAGE_WO['sections']
        and wo['artifacts'] == PAGE_WO['artifacts']
        and wo['page_figures'] == PAGE_WO['page_figures']
    )
    assert {'sections', 'links', 'toc', 'page_figures', 'adopt_orphans', 'move_section', 'artifacts'} <= set(c['keys'])
    assert c['unsure_keys'] == [] and c['not_carried'] == [] and c['items'] == {} and c['pages']['added'] == []


def test_a_choice_for_a_rule_s_heading_is_listed_with_its_title_level_and_name(tmp_path):
    b, e = book_sides(tmp_path, BOOK)
    wo, c = carryover.carry(
        {
            'rule_headings': [
                {'page': 4, 'text': 'Notes', 'type': 'P', 'by': 'Pat'},
                {'page': 6, 'text': 'Boats', 'type': 'H3', 'by': 'Kim'},
                {'page': 7},
            ]
        },
        b,
        e,
    )
    said = [(x['page'], x['label'], x['why'].split(' in the earlier')[0]) for x in c['not_carried']]
    assert 'rule_headings' not in wo and said == [
        (4, 'heading “Notes”', 'a person chose not a heading for it'),
        (6, 'heading “Boats”', 'a person chose level 3 (H3) for it'),
        (7, 'a choice for a heading set by a rule', 'a person chose its level for it'),
    ]
    assert [x.get('by') for x in c['not_carried']] == [
        'Pat',
        'Kim',
        None,
    ]  # for review.md: the review page names no person


def test_a_figure_a_person_left_is_listed_with_its_page_and_name(tmp_path):
    b, e = book_sides(tmp_path, BOOK)
    wo, c = carryover.carry(
        {'figures_stay': [{'obj': '9 0', 'page': 4, 'by': 'Kim'}, 'x'], 'figure_review': {'shown': []}}, b, e
    )
    assert not {'figures_stay', 'figure_review'} & set(wo) and [
        (x['page'], x['label'], x.get('by')) for x in c['not_carried']
    ] == [
        (4, 'a figure or table left where it is read', 'Kim'),
        (None, 'a figure or table left where it is read', None),
    ]
    assert 'Kim' not in c['not_carried'][0]['why']


def test_a_figure_that_was_left_is_told_by_name_and_never_taken_over(tmp_path):
    """The same book, a changed page, a page put in front: the choice is named with its page of the earlier version, once for each figure."""
    order = {
        'figures_stay': [
            {'obj': '9 0', 'page': 4, 'name': 'Figure 2', 'by': 'Kim'},
            {'obj': '11 0', 'page': 4, 'name': 'Figure 2', 'by': 'Kim'},
            {'obj': '12 0', 'page': 6, 'by': 'Kim'},
        ]
    }
    edits = (BOOK, [*BOOK[:3], 'Other notes', *BOOK[4:]], ['A new page', *BOOK])
    for number, edited in enumerate(edits):
        folder = tmp_path / str(number)
        folder.mkdir()
        wo, record = carryover.carry(order, *book_sides(folder, edited))
        assert 'figures_stay' not in wo and 'figures_stay' not in record['keys'] and record['items'] == {}
        told = [(x['page'], x['label']) for x in record['not_carried'] if x['key'] == 'figures_stay']
        assert told == [
            (4, 'Figure 2, left where it is read'),
            (4, 'Figure 2, left where it is read'),
            (6, 'a figure or table left where it is read'),
        ]


def test_a_cover_page_added_shifts_every_page_key_by_one_and_keeps_sections_and_links_quiet(tmp_path):
    b, e = book_sides(tmp_path, ['A new cover'] + BOOK)
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert wo['sections'] == {'toc_pages': [3], 'notes_pages': [5, 7], 'index_from': 8} and wo['toc']['pages'] == [3, 3]
    assert wo['page_figures'] == [{'page': 2, 'alt': 'the cover'}] and wo['adopt_orphans'][0]['pages'] == [5, 5]
    assert wo['move_section'] == [{'pages': [4, 5], 'before_page': 6, 'why': 'x'}] and wo['links'] == PAGE_WO['links']
    assert wo['artifacts']['text_rules'][0]['pages'] == [4, 7] and wo['artifacts']['untagged'][0]['pages'] == [2, 2]
    assert c['unsure_keys'] == [] and c['not_carried'] == [] and c['pages']['added'] == [1]
    assert c['items']['page_figures:2'] == {'how': 'page', 'page_before': 1, 'page': 2}
    assert c['items']['artifacts.text_rules:0'] == {'how': 'page', 'page_before': 3, 'page': 4}


def test_a_page_added_in_the_middle_only_moves_what_comes_after_it(tmp_path):
    b, e = book_sides(tmp_path, BOOK[:3] + ['A page added by hand'] + BOOK[3:])
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert (
        wo['sections']['toc_pages'] == [2]
        and wo['sections']['notes_pages'] == [5, 7]
        and wo['page_figures'][0]['page'] == 1
    )
    assert 'page_figures:1' not in c['items']  # it did not move: no card of its own
    assert wo['artifacts']['text_rules'][0]['pages'] == [3, 7]  # a page inside the range: a card to check
    assert c['items']['artifacts.text_rules:0']['how'] == 'page_place'
    assert (
        wo['sections']['index_from'] == 8 and c['unsure_keys'] == []
    )  # the new page is before the index and outside the contents: sure


def test_a_page_added_at_the_end_after_the_index_makes_the_contents_pages_a_card(tmp_path):
    b, e = book_sides(tmp_path, BOOK + ['A page added at the end'])
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert wo['sections']['index_from'] == 7 and wo['sections']['toc_pages'] == [2]
    assert c['unsure_keys'] == ['links', 'sections']  # the index runs to the end, so a page after it may be inside it


def test_a_removed_page_is_listed_and_the_pages_after_it_shift_back(tmp_path):
    b, e = book_sides(tmp_path, BOOK[:1] + BOOK[2:])  # the contents page is gone
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert (
        'toc_pages' not in wo['sections']
        and wo['sections']['notes_pages'] == [3, 5]
        and wo['sections']['index_from'] == 6
    )
    assert 'sections' in c['unsure_keys'] and 'toc' not in wo
    why = {(n['key'], n['label']): n['why'] for n in c['not_carried']}
    assert (
        why[('sections', 'contents pages')] == 'the edit removed its page'
        and why[('toc', 'contents entries')] == 'the edit removed a page at the end of its range'
    )


def test_a_removed_page_takes_its_whole_page_figure_and_orphans_with_it(tmp_path):
    b, e = book_sides(tmp_path, BOOK[1:])
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert 'page_figures' not in wo and 'untagged' not in wo['artifacts']
    assert {(n['key'], n['why']) for n in c['not_carried']} >= {
        ('page_figures', 'the edit removed its page'),
        ('artifacts', 'the edit removed a page at the end of its range'),
    }
    assert [n for n in c['not_carried'] if n['key'] == 'page_figures'][0]['label'] == 'whole page 1 as one figure'


def test_a_page_with_edited_text_is_paired_by_its_place_and_comes_back_as_a_card(tmp_path):
    edited = ['A new cover'] + BOOK[:1] + ['Contents of this book, reworded'] + BOOK[2:]
    b, e = book_sides(tmp_path, edited)
    wo, c = carryover.carry(PAGE_WO, b, e)
    assert wo['sections']['toc_pages'] == [3] and c['unsure_keys'] == ['links', 'sections']
    assert c['pages']['place'] == [3] and c['pages']['added'] == [1]


def test_a_repeated_text_is_settled_by_the_page_the_edit_gave_it(tmp_path):
    b, e = book_sides(tmp_path, ['A new cover'] + BOOK)
    second = [x for x in b['els'] if x['own'] == 'Notes to the chapter'][1]
    wo, c = carryover.carry({'retype': [{'obj': second['obj'], 'type': 'H3'}]}, b, e)
    new = [x for x in e['els'] if x['own'] == 'Notes to the chapter'][1]
    assert wo['retype'] == [{'obj': new['obj'], 'type': 'H3'}] and c['items'][f'retype:{new["obj"]}'] == {
        'how': 'text',
        'page_before': 6,
        'page': 7,
    }


def test_a_repeated_text_is_not_settled_on_a_page_found_only_by_its_place(tmp_path):
    # the page the second "Notes" is on was reworded, so its page is only paired by place: the repeat stays a person's call
    edited = ['A new cover'] + BOOK[:5] + ['Notes to the chapter, and more'] + BOOK[6:]
    b, e = book_sides(tmp_path, edited)
    first = [x for x in b['els'] if x['own'] == 'Notes to the chapter'][0]
    wo, c = carryover.carry({'retype': [{'obj': first['obj'], 'type': 'H3'}]}, b, e)
    assert (
        'retype' not in wo
        and 'nothing in the edited PDF reads the same' in c['not_carried'][0]['why']
        or 'more than once' in c['not_carried'][0]['why']
    )


def test_a_figure_repeated_on_two_pages_is_settled_by_its_page_after_a_page_was_added(tmp_path):
    from test_handedit import figures_pdf

    b, e = (
        carryover.read(figures_pdf(tmp_path / 'b.pdf')),
        carryover.read(figures_pdf(tmp_path / 'e.pdf', shuffle=True)),
    )
    wo, c = carryover.carry({'alt': [{'obj': b['figs'][0]['obj'], 'alt': 'x'}]}, b, e)
    assert len(wo['alt']) == 1 and c['items'][f'alt:{wo["alt"][0]["obj"]}']['how'] == 'image'


def test_the_pages_the_carry_looked_at_are_in_its_record(tmp_path):
    b, e = book_sides(tmp_path, ['A new cover'] + BOOK)
    c = carryover.carry({}, b, e)[1]
    assert c['pages'] == {'before': 7, 'after': 8, 'added': [1], 'removed': [], 'place': []}


def test_the_ocr_and_language_readings_and_the_notes_are_never_carried(tmp_path):
    b, e = sides(tmp_path)
    wo, c = carryover.carry(
        {
            'ocr_words': {'1': 'x'},
            'page_readings': [1],
            'language_parts': [1],
            'deferrals': [1],
            'notes_for_reviewer': 'n',
            'document': {'title': 'T'},
        },
        b,
        e,
    )
    assert wo == {'document': {'title': 'T'}}


def test_two_decisions_on_tags_that_match_the_same_tag_keep_none(tmp_path):
    b, e = sides(tmp_path, {'table': TABLE}, {'table': TABLE})
    t = obj_of(b, 'Table')
    wo, c = carryover.carry({'tables': [{'obj': t, 'header_rows': 1}, {'obj': t, 'header_rows': 0}]}, b, e)
    assert len(wo['tables']) == 1 and 'same tag' in c['not_carried'][0]['why']


def test_what_the_checks_drop_is_listed_in_words(tmp_path):
    info = {'items': {'alt:9 0': {}}, 'keys': [], 'not_carried': []}
    carryover.apply_dropped(info, [{'where': 'alt', 'item': {'obj': '9 0', 'alt': 'x'}, 'why': 'unknown obj'}])
    assert info['items'] == {} and 'unknown obj' in info['not_carried'][0]['why'] and info['not_carried'][0]['label']


def test_the_files_are_picked_by_their_recorded_sha256(tmp_path):
    import json, hashlib, os

    P, C = tmp_path / 'p', tmp_path / 'c'
    (P / 'reviews').mkdir(parents=True)
    (C / '_handedit').mkdir(parents=True)
    base = page_pdf(tmp_path / 'base.pdf')
    child = page_pdf(C / '_handedit' / 'input.pdf', renumber=True)
    sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
    (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': sha(base)}}))
    assert carryover.pick_files(str(P), str(C), {'source': {'sha256': sha(child)}}) == (base, child, None)
    assert carryover.pick_files(str(P), str(C), {'source': {'sha256': 'x'}})[2]
    (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': 'changed'}}))
    assert 'no longer' in carryover.pick_files(str(P), str(C), {'source': {'sha256': sha(child)}})[2]


def test_decide_no_model_carries_by_content_only_for_an_edited_original(tmp_path):
    """decide.py --no-model end to end: the figure's alt follows its image to a new object number; the changed image is listed."""
    import json, hashlib, subprocess, sys, os
    from test_handedit import PIPE

    sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()
    base = figures_pdf(tmp_path / 'orig.pdf')
    R = tmp_path / 'child'
    (R / '_handedit').mkdir(parents=True)
    child = figures_pdf(R / '_handedit' / 'input.pdf', colors=(b'\x00\xff\x00', b'\xff\x00\x00'), shuffle=True)
    b, e = carryover.read(base), carryover.read(child)
    blue, red = b['figs']
    new_red = next(f['obj'] for f in e['figs'] if f['shas'] == red['shas'])
    P = tmp_path / 'parent'
    (P / 'reviews').mkdir(parents=True)
    (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': sha(base)}}))
    (P / 'record.json').write_text(
        json.dumps(
            {
                'workorder': {
                    'alt': [{'obj': blue['obj'], 'alt': 'blue'}, {'obj': red['obj'], 'alt': 'red'}],
                    'sections': {'toc_pages': [1]},
                }
            }
        )
    )
    (R / '_handedit' / 'hand_edit.json').write_text(
        json.dumps({'parent': {'run': str(P)}, 'pages': [1, 1], 'base': 'original'})
    )
    A = tmp_path / 'audit'
    A.mkdir()
    (A / 'digest.json').write_text(
        json.dumps(
            {
                'source': {'file': 'e.pdf', 'sha256': sha(child), 'pages': 1},
                'elements': [],
                'styles': [],
                'figures': [{'obj': f['obj'], 'page': 1} for f in e['figs']],
            }
        )
    )
    r = subprocess.run(
        [sys.executable, 'decide.py', str(A), str(R), '--no-model'], cwd=PIPE, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr
    wo, run = json.load(open(R / 'workorder.json')), json.load(open(R / 'run.json'))
    assert wo['alt'] == [{'obj': new_red, 'alt': 'red'}] and wo['sections'] == {'toc_pages': [1]}
    assert run['carried_from_parent'] == ['sections'] and run['carry']['items'] == {
        f'alt:{new_red}': {'how': 'image', 'page_before': 1, 'page': 1}
    }
    assert [n['obj'] for n in run['carry']['not_carried']] == [blue['obj']] and run['carry']['keys'] == []
    # the same edit brought back on the remediated result carries no object-based decision (their numbers are in the file already)
    h = json.load(open(R / '_handedit' / 'hand_edit.json'))
    h['base'] = 'output'
    (R / '_handedit' / 'hand_edit.json').write_text(json.dumps(h))
    os.remove(R / 'workorder.json')
    assert (
        subprocess.run(
            [sys.executable, 'decide.py', str(A), str(R), '--no-model'], cwd=PIPE, capture_output=True
        ).returncode
        == 0
    )
    wo, run = json.load(open(R / 'workorder.json')), json.load(open(R / 'run.json'))
    assert 'alt' not in wo and 'carry' not in run


def test_decide_no_model_moves_the_contents_pages_after_a_page_was_added(tmp_path):
    """decide.py --no-model end to end with a cover page added: sections shift and stay quiet; with the contents page reworded they are a card."""
    import json, hashlib, subprocess, sys
    from test_handedit import PIPE

    sha = lambda p: hashlib.sha256(open(p, 'rb').read()).hexdigest()

    def go(name, edited):
        R = tmp_path / name
        (R / '_handedit').mkdir(parents=True)
        base = book_pdf(tmp_path / f'{name}-orig.pdf', BOOK)
        child = book_pdf(R / '_handedit' / 'input.pdf', edited, renumber=True)
        P = tmp_path / f'{name}-parent'
        (P / 'reviews').mkdir(parents=True)
        (P / 'reviews' / 'basis.json').write_text(json.dumps({'input': {'path': base, 'sha256': sha(base)}}))
        (P / 'record.json').write_text(
            json.dumps(
                {
                    'workorder': {
                        'sections': {'toc_pages': [2], 'index_from': 7},
                        'links': {'toc_text_fixes': [['a', 'b']]},
                        'page_figures': [{'page': 1, 'alt': 'the cover'}],
                    }
                }
            )
        )
        (R / '_handedit' / 'hand_edit.json').write_text(
            json.dumps({'parent': {'run': str(P)}, 'pages': [len(BOOK), len(edited)], 'base': 'original'})
        )
        A = tmp_path / f'{name}-audit'
        A.mkdir()
        (A / 'digest.json').write_text(
            json.dumps(
                {
                    'source': {'file': 'e.pdf', 'sha256': sha(child), 'pages': len(edited)},
                    'elements': [],
                    'styles': [],
                    'figures': [],
                }
            )
        )
        r = subprocess.run(
            [sys.executable, 'decide.py', str(A), str(R), '--no-model'], cwd=PIPE, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
        return json.load(open(R / 'workorder.json')), json.load(open(R / 'run.json'))

    wo, run = go('sure', ['A new cover'] + BOOK)
    assert wo['sections'] == {'toc_pages': [3], 'index_from': 8} and sorted(run['carried_from_parent']) == [
        'links',
        'sections',
    ]
    assert run['carry']['pages']['added'] == [1] and run['carry']['unsure_keys'] == []
    wo, run = go('doubtful', ['A new cover'] + BOOK[:1] + ['Contents of this book, reworded'] + BOOK[2:])
    assert wo['sections']['toc_pages'] == [3] and 'carried_from_parent' not in run
    assert (
        run['carry']['unsure_keys'] == ['links', 'sections']
        and run['carry']['items']['key:sections']['how'] == 'page_place'
    )


def test_of_two_pages_the_edit_swapped_one_is_followed_and_the_other_is_listed(tmp_path):
    """The in-order matching keeps one of two swapped pages (here the contents page, found again as it was on page 3); the page it
    pushed out of the run (chapter one) is read as removed and added, so its decision is listed, not carried (no pairing of leftovers)."""
    b, e = book_sides(tmp_path, [BOOK[0], BOOK[2], BOOK[1]] + BOOK[3:])
    wo, c = carryover.carry(
        {'toc': {'item_styles': ['P'], 'pages': [2, 2]}, 'page_figures': [{'page': 3, 'alt': 'chapter one plate'}]},
        b,
        e,
    )
    assert wo['toc']['pages'] == [3, 3] and 'page_figures' not in wo
    assert [(n['key'], n['why']) for n in c['not_carried']] == [('page_figures', 'the edit removed its page')]


def test_an_approval_on_a_scan_is_listed_and_never_carried(tmp_path):
    """#227: it was given for one PDF, so on an edited one a person is told, page by page, and decides again."""
    b, e = sides(tmp_path)
    wo, c = carryover.carry(
        {
            'tables_from_scans': [{'id': 't-3-1', 'page': 3, 'approved': {'by': 'Ana Reyes'}}],
            'text_pages': [{'obj': '9 0', 'page': 5}],
        },
        b,
        e,
    )
    assert wo == {} and [(x['key'], x['page'], x['label']) for x in c['not_carried']] == [
        ('tables_from_scans', 3, 'a table approved on a scanned page'),
        ('text_pages', 5, 'a scanned page treated as text'),
    ]
    assert all('earlier version of this PDF only' in x['why'] for x in c['not_carried'])


# ------------------------------------------------------------------ the language approval of an edited result (blind QA #13)
WORDS = [('H1', 'A Short History'), ('P', 'aloha kakou'), ('P', 'The second paragraph follows it.'), ('P', 'mahalo')]


def tagged(path, langs, blocks=WORDS, renumber=False):
    """page_pdf with /Lang on the paragraphs of langs ({text: language})."""
    import pikepdf

    page_pdf(str(path) + '.0', blocks=blocks, renumber=renumber)
    with pikepdf.open(str(path) + '.0') as pdf:
        for (_role, text), el in zip(blocks, pdf.Root.StructTreeRoot.K.K):
            if text in langs:
                el.Lang = pikepdf.String(langs[text])
        pdf.save(path)
    return str(path)


HAW = {'aloha kakou': 'haw', 'mahalo': 'haw'}


def language_case(tmp_path, langs=HAW, blocks=WORDS, he=None, lr=None, review=None):
    """An earlier version whose two tags Kim reviewed, and the finished review of its edited copy: (run folder, its PDF)."""
    import json

    P, R = tmp_path / 'rv1', tmp_path / 'rv1-edit'
    (R / '_handedit').mkdir(parents=True)
    P.mkdir()
    base = tagged(P / 'out.pdf', HAW)
    out = tagged(R / 'out.pdf', langs, blocks, renumber=True)
    sha = carryover._sha(base)
    form = lambda w: {'form': w, 'tag': 'haw', 'cls': ['italic'], 'n': 1, 'pages': [1]}
    parts = {'version': 2, 'forms': [form(w) for w in HAW], 'parts': []}
    json.dump(
        {
            'document': {'output': 'out.pdf', 'output_sha256': sha},
            'workorder': {'language_parts': parts},
            'language_status': {'candidates': 2},
            'language_review': {
                'forms': [{'form': w, 'status': 'approved'} for w in HAW],
                'not_reviewed': 0,
                'reviewer': 'Kim',
                'date': '2026-12-20',
                **(lr or {}),
            },
        },
        open(P / 'record.json', 'w'),
    )
    json.dump(
        {
            'base': 'output',
            'base_sha256': sha,
            'parent': {'run': str(P)},
            'pages_matched': [1, 1],
            'text_pages': [],
            'page_map': {'before': 1, 'after': 1, 'added': [], 'removed': [], 'place': []},
            **(he or {}),
        },
        open(R / '_handedit' / 'hand_edit.json', 'w'),
    )
    json.dump({'reviewer': 'Lee', 'date': '2026-12-26', **(review or {})}, open(R / 'review.json', 'w'))
    for n in ('workorder.json', 'workorder.ai.json'):
        json.dump({'alt': []}, open(R / n, 'w'))
    return str(R), out


def written(R):
    import json, os

    return {n: json.load(open(os.path.join(R, n))) for n in ('review.json', 'workorder.json', 'workorder.ai.json')}


def test_the_language_approval_of_the_earlier_version_is_kept_when_no_language_tag_changed(tmp_path):
    from lib import glance

    R, out = language_case(tmp_path)
    assert 'taken over from rv1 (Kim)' in carryover.language_takeover(R, out)
    now = written(R)
    lr = now['review.json']['language']
    assert (
        lr['reviewer'] == 'Kim'
        and lr['date'] == '2026-12-20'
        and lr['taken_over_from']['run'] == 'rv1'
        and now['review.json']['reviewer'] == 'Lee'
    )
    assert (
        now['workorder.json']['language_parts']['forms'] == [] and 'language_parts' not in now['workorder.ai.json']
    )  # a later review starts without it
    ok, text = glance.language_line(
        {'workorder': now['workorder.json'], 'language_status': {'candidates': 2}, 'language_review': lr}
    )
    assert ok and 'Kim' in text
    assert (
        'taken over from rv1 (Kim)' in carryover.language_takeover(R, out) and written(R) == now
    )  # a second time is proved again, to the same end


def test_the_earlier_version_is_read_once_and_the_answer_stays_the_same(tmp_path, monkeypatch):
    """Fable R1 (#227): both PDFs were read in full at every apply; the earlier one never changes, so what was read of it is kept by its hash."""
    import json, os, pikepdf

    R, out = language_case(tmp_path)
    real, read = carryover.language_tags, []
    monkeypatch.setattr(
        carryover, 'language_tags', lambda p: read.append(os.path.basename(os.path.dirname(p))) or real(p)
    )
    said = carryover.language_takeover(R, out)
    assert read == ['rv1', 'rv1-edit'] and 'taken over from' in said
    kept = os.path.join(R, '_handedit', carryover.BASE_MARKS)
    first = open(kept).read()
    assert not any(w in first for w in ('aloha', 'mahalo', 'Kim'))  # hashes only
    assert carryover.language_takeover(R, out) == said and read[2:] == ['rv1-edit'] and open(kept).read() == first
    struct(
        out, lambda pdf, doc: doc.K[1].__setattr__('Lang', pikepdf.String('tl'))
    )  # the new version is read anew each time
    assert 'not taken over' in carryover.language_takeover(R, out) and read[3:] == ['rv1-edit']


@pytest.mark.parametrize(
    'spoil',
    [
        lambda d: d.update(pdf_sha256='0' * 64),
        lambda d: d.update(reader='0' * 64),
        lambda d: d.update(pages={}),
        lambda d: d.pop('language'),
        None,
    ],
)
def test_a_kept_reading_of_another_file_or_reader_is_made_again(tmp_path, monkeypatch, spoil):
    import json, os

    R, out = language_case(tmp_path)
    assert 'taken over from' in carryover.language_takeover(R, out)
    p = os.path.join(R, '_handedit', carryover.BASE_MARKS)
    good = open(p).read()
    d = json.loads(good)
    spoil and spoil(d)
    with open(p, 'w') as f:
        f.write(json.dumps(d) if spoil else good[:40])
    real, read = carryover.language_tags, []
    monkeypatch.setattr(carryover, 'language_tags', lambda x: read.append(x) or real(x))
    assert 'taken over from' in carryover.language_takeover(R, out) and len(read) == 2 and open(p).read() == good


def struct(out, change):
    """The PDF with its tag tree changed in place: change(pdf, the tag above every paragraph)."""
    import pikepdf

    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        change(pdf, pdf.Root.StructTreeRoot.K)
        pdf.save(out)


def section_in_french(pdf, doc):
    import pikepdf

    kids = list(doc.K)
    sect = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.StructElem,
            S=pikepdf.Name.Sect,
            P=doc,
            Lang=pikepdf.String('fr'),
            K=pikepdf.Array(kids[2:3]),
        )
    )
    kids[2].P = sect
    doc.K = pikepdf.Array(kids[:2] + [sect] + kids[3:])


def put(n, key, value):
    import pikepdf

    return lambda pdf, doc: doc.K[n].__setitem__(key, pikepdf.String(value))


@pytest.mark.parametrize(
    'change',
    [
        lambda pdf, doc: doc.__setitem__(
            '/Lang', __import__('pikepdf').String('fr')
        ),  # on the tag above every paragraph
        section_in_french,  # on a new section around an English paragraph
        lambda pdf, doc: pdf.Root.__setitem__('/Lang', __import__('pikepdf').String('fr')),  # the document's own
        put(1, '/ActualText', 'bonjour tout le monde'),
        put(2, '/ActualText', 'bonjour'),  # spoken in place of a tagged, and of an untagged, text
        put(1, '/Alt', 'bonjour'),
        put(1, '/E', 'bonjour'),
        put(3, '/Lang', 'not a tag'),
        put(3, '/Lang', ''),
    ],
)
def test_a_language_above_the_text_or_a_spoken_text_ends_the_carried_approval(tmp_path, change):
    R, out = language_case(tmp_path)
    assert 'taken over from' in carryover.language_takeover(R, out)
    struct(out, change)
    said = carryover.language_takeover(R, out)
    now = written(R)  # proved again on the changed PDF: no longer
    assert 'not taken over' in said and 'not the same' in said, said
    assert 'language' not in now['review.json'] and not any(
        'language_parts' in now[n] for n in ('workorder.json', 'workorder.ai.json')
    )
    struct(out, lambda pdf, doc: None)
    assert 'not taken over' in carryover.language_takeover(R, out)


def test_a_section_that_says_the_language_its_text_already_has_changes_nothing(tmp_path):
    import pikepdf

    R, out = language_case(tmp_path)
    struct(out, lambda pdf, doc: doc.__setitem__('/Lang', pikepdf.String('en')))
    assert 'taken over from' in carryover.language_takeover(R, out)


def marked(path, inner):
    """One paragraph whose content holds a mark of its own (inner: its property list), or none."""
    import pikepdf

    page_pdf(str(path), blocks=[('P', 'aloha kakou')])
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        s = pdf.pages[0].Contents.read_bytes()
        a, b = s.index(b'BT'), s.index(b'ET') + 2
        if inner:
            pdf.pages[0].Contents = pdf.make_stream(s[:a] + b'/Span ' + inner + b' BDC ' + s[a:b] + b' EMC' + s[b:])
        pdf.save(path)
    return str(path)


@pytest.mark.parametrize(
    'inner', [b'<</Lang (fr)>>', b'<</ActualText (bonjour)>>', b'<</E (bonjour)>>', b'<</Alt (bonjour)>>']
)
def test_a_mark_inside_a_paragraph_counts_too(tmp_path, inner):
    pm = {'before': 1, 'after': 1, 'removed': []}
    a, b = marked(tmp_path / 'a.pdf', None), marked(tmp_path / 'b.pdf', inner)
    assert (
        carryover.same_language_tags(a, a, pm)
        and carryover.same_language_tags(b, b, pm)
        and not carryover.same_language_tags(a, b, pm)
    )


def test_a_word_joined_over_its_hyphen_is_no_change_and_another_word_is(tmp_path):
    """apply.py writes such spoken texts itself, and may write more of them when it works on the edited copy."""
    import pikepdf

    pm = {'before': 1, 'after': 1, 'removed': []}
    words = [('P', 'aloha ka-kou')]
    a = page_pdf(tmp_path / 'a.pdf', blocks=words)
    for n, (inner, same) in enumerate(
        [
            (b'<</ActualText (aloha kakou)>>', True),
            (b'<</ActualText (aloha kokou)>>', False),
            (b'<</ActualText ()>>', False),
        ]
    ):
        b = str(tmp_path / f'{n}.pdf')
        page_pdf(b, blocks=words)
        with pikepdf.open(b, allow_overwriting_input=True) as pdf:
            s = pdf.pages[0].Contents.read_bytes()
            i, j = s.index(b'BT'), s.index(b'ET') + 2
            pdf.pages[0].Contents = pdf.make_stream(s[:i] + b'/Span ' + inner + b' BDC ' + s[i:j] + b' EMC' + s[j:])
            pdf.save(b)
        assert carryover.same_language_tags(str(a), b, pm) is same, inner
        t = str(tmp_path / f't{n}.pdf')
        with pikepdf.open(a) as pdf:
            pdf.Root.StructTreeRoot.K.K[0].ActualText = pikepdf.String(inner[15:-3].decode())
            pdf.save(t)
        assert carryover.same_language_tags(str(a), t, pm) is same, inner


def test_a_spoken_text_on_a_space_or_on_a_picture_counts(tmp_path):
    import pikepdf

    pm = {'before': 1, 'after': 1, 'removed': []}
    a = str(page_pdf(tmp_path / 'a.pdf', blocks=[('P', 'aloha kakou')]))
    soft = b' /Span <</ActualText <FEFF00AD>>> BDC BT /F1 11 Tf 72 40 Td (-) Tj ET EMC'
    hyphen = b' BT /F1 11 Tf 72 40 Td (-) Tj ET'  # the hyphen of a broken word, said by nobody
    two = []
    for n, tail in enumerate((soft, hyphen)):
        two.append(str(tmp_path / f'h{n}.pdf'))
        with pikepdf.open(a) as pdf:
            pdf.pages[0].Contents = pdf.make_stream(pdf.pages[0].Contents.read_bytes() + tail)
            pdf.save(two[n])
    assert carryover.same_language_tags(*two, pm)
    for n, tail in enumerate(
        (
            b' /Span <</ActualText (bonjour)>> BDC BT /F1 11 Tf 72 40 Td ( ) Tj ET EMC',
            b' /Span <</ActualText (bonjour)>> BDC 9 9 9 9 re f EMC',
        )
    ):
        b = str(tmp_path / f'{n}.pdf')
        with pikepdf.open(a) as pdf:
            pdf.pages[0].Contents = pdf.make_stream(pdf.pages[0].Contents.read_bytes() + tail)
            pdf.save(b)
        assert not carryover.same_language_tags(a, b, pm)


def test_a_comparison_that_fails_takes_the_old_approval_back(tmp_path, monkeypatch):
    R, out = language_case(tmp_path)
    assert 'taken over from' in carryover.language_takeover(R, out)
    monkeypatch.setattr(carryover, 'language_tags', lambda p: 1 / 0)
    said = carryover.language_takeover(R, out)
    assert 'could not be compared' in said and 'language' not in written(R)['review.json']


@pytest.mark.parametrize('change, kept', [(None, True), (put(1, '/Lang', 'mi'), False)])
def test_review_again_proves_the_carried_language_approval_on_the_new_pdf(tmp_path, monkeypatch, change, kept):
    """The real steps: an edited copy applied and reported, "Review again", and the page's own apply of that review (review_workorder.apply_now)."""
    import json, os, shutil, types, scanbook, review_workorder
    from review import sessions as S
    from lib import glance

    _, edited = language_case(tmp_path / 'case')
    monkeypatch.setenv('VERAPDF', 'off')
    monkeypatch.setattr(scanbook, 'layer', lambda path, pages: shutil.copy(edited, path))
    b = scanbook.Book(tmp_path / 'child', [1], {}, lang='eng')
    shutil.copytree(tmp_path / 'case' / 'rv1-edit' / '_handedit', os.path.join(b.R, '_handedit'))
    b.finish(b.R)
    wo = os.path.join(b.R, 'workorder.json')
    b.run('apply.py', b.pdf, wo, b.pdf_out)
    b.run('verify.py', b.pdf, b.pdf_out)
    assert 'taken over from rv1 (Kim)' in carryover.language_takeover(b.R, b.pdf_out)
    b.run('report.py', b.R, os.path.join(b.R, '_audit'), f'--pdf={b.out}', f'--input={b.pdf}')
    line = lambda: glance.language_line(b.rec)
    assert line()[0] and 'Kim' in line()[1]
    if change:  # the review changed a language: the new PDF differs
        real = S._run

        def run(args, say, what, **k):
            t = real(args, say, what, **k)
            if args[0] == 'apply.py':
                struct(args[3], change)
            return t

        monkeypatch.setattr(S, '_run', run)
    for _ in range(2):  # as often as it is reviewed again
        s = S.open_session(b.R, b.rec, None, None, False, say=scanbook.quiet)
        b.finish(b.desk)
        s = S.finish_session(b.R, s, b.rec)
        review_workorder.apply_now(b.R, s, types.SimpleNamespace(pdf=None))
        assert b.rec['review']['session'] == s['id'] and line()[0] is kept, line()
        assert ('Kim' in line()[1]) if kept else line()[1].startswith('Not Done'), line()


@pytest.mark.parametrize(
    'kw, why',
    [
        ({'langs': {**HAW, 'mahalo': 'mi'}}, 'not the same'),  # another language
        ({'langs': {'mahalo': 'haw'}}, 'not the same'),  # a tag gone
        ({'langs': {**HAW, 'The second paragraph follows it.': 'fr'}}, 'not the same'),  # a tag more
        (
            {'blocks': WORDS[:3] + [('P', 'mahalo nui')], 'langs': {'aloha kakou': 'haw', 'mahalo nui': 'haw'}},
            'not the same',
        ),
        ({'he': {'text_pages': [{'page': 1, 'heard_same': False}]}}, 'changed text'),
        ({'he': {'page_map': {'before': 1, 'after': 2, 'added': [2], 'removed': []}}}, 'changed text'),
        ({'he': {'confirmed_different': True}}, 'not edited from the earlier result'),
        ({'he': {'pages_matched': None}}, 'not edited from the earlier result'),  # brought back before the check
        ({'he': {'base': 'original'}}, 'not edited from the earlier result'),
        ({'he': {'base_sha256': '0' * 64}}, 'no longer the file'),
        ({'lr': {'not_reviewed': 1}}, 'were not reviewed'),
        ({'review': {'language': {'forms': []}}}, 'decisions of its own'),
        ({'review': {'reviewer': ''}}, 'not a reviewed copy'),
    ],
)
def test_the_language_approval_is_not_kept_when_anything_it_rests_on_differs(tmp_path, kw, why):
    R, out = language_case(tmp_path, **kw)
    before = written(R)
    said = carryover.language_takeover(R, out)
    assert 'not taken over' in said and why in said, said
    assert written(R) == before


def test_language_tags_follow_their_pages_when_a_page_was_removed(tmp_path, monkeypatch):
    fr, haw = ([('fr', None, None, 'x')], {}), ([('haw', None, None, 'aloha')], {})
    en = ([('', None, None, 'a')], {})
    tags = {'b': ('en', {1: fr, 2: en, 3: haw}), 'c': ('en', {1: en, 2: haw})}
    monkeypatch.setattr(carryover, 'language_tags', lambda p: tags[p])
    assert carryover.same_language_tags('b', 'c', {'before': 3, 'after': 2, 'removed': [1]})
    assert not carryover.same_language_tags('b', 'c', {'before': 3, 'after': 2, 'removed': [2]})
    assert not carryover.same_language_tags(
        'b', 'c', {'before': 2, 'after': 2, 'removed': []}
    )  # a map that doesn't know the page


def with_texts(path, texts, blocks=WORDS):
    """page_pdf whose tags have these texts: {the tag's number: {key: text}}."""
    import pikepdf

    page_pdf(str(path) + '.0', blocks=blocks)
    with pikepdf.open(str(path) + '.0') as pdf:
        for number, entries in texts.items():
            for key, text in entries.items():
                pdf.Root.StructTreeRoot.K.K[number][key] = pikepdf.String(text)
        pdf.save(path)
    return str(path)


def test_a_nul_that_the_publisher_left_at_the_end_of_a_text_is_no_change(tmp_path):
    """The earlier result can still have it; apply.py takes it off the edited copy."""
    same = {'before': 1, 'after': 1, 'removed': []}
    now = {1: {'/ActualText': 'aloha kakou', '/E': 'aloha'}, 2: {'/Alt': 'The second'}}
    old = {n: {key: text + '\0' for key, text in entries.items()} for n, entries in now.items()}
    a, b = with_texts(tmp_path / 'a.pdf', old), with_texts(tmp_path / 'b.pdf', now)
    assert carryover.same_language_tags(a, b, same) and carryover.same_language_tags(b, a, same)
    for n, key in ((1, '/ActualText'), (1, '/E'), (2, '/Alt')):
        for text in ('something else', now[n][key].replace('o', 'o\0', 1)):
            changed = {**now, n: {**now[n], key: text}}
            c = with_texts(tmp_path / 'c.pdf', changed)
            assert not carryover.same_language_tags(a, c, same), (key, text)
