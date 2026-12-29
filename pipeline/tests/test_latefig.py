"""test_latefig.py: #227, figures and tables read far from their page go back to it (lib/latefig.py; apply.py's figure step).

    python -m pytest tests/test_latefig.py -q

Made-up PDFs, no model. Every book here is a long story of text and, read after it, the figures that stand on its pages.
"""

import os, sys, json, pathlib, subprocess
import pikepdf, pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import latefig as lf, workorder_check as wc  # noqa: E402

N = pikepdf.Name


def book(path, tree, pages=12):
    """tree: [(tag, page, text)] for a tag with content, [(tag, [...])] for one with tags in it. A Figure's text is not drawn."""
    pdf = pikepdf.new()
    body = [[] for _ in range(pages)]
    owners = [[] for _ in range(pages)]
    font = pikepdf.Dictionary(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
    for n in range(pages):
        pdf.pages.append(
            pikepdf.Page(
                pikepdf.Dictionary(
                    Type=N.Page,
                    MediaBox=[0, 0, 432, 576],
                    StructParents=n,
                    Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                )
            )
        )
    root = pdf.make_indirect(
        pikepdf.Dictionary(Type=N.StructTreeRoot, RoleMap=pikepdf.Dictionary(TX=N.P, QU=N.P, TI=N.P))
    )

    def add(node, par):
        el = pdf.make_indirect(pikepdf.Dictionary(Type=N.StructElem, S=N('/' + node[0]), P=par))
        if isinstance(node[1], list):
            el.K = pikepdf.Array([add(k, el) for k in node[1]])
            return el
        p, text = node[1] - 1, node[2]
        m = len(owners[p])
        owners[p].append(el)
        el.Pg = pdf.pages[p].obj
        el.K = m
        y = 540 - 24 * m
        if node[0] == 'Figure':
            el.Alt = pikepdf.String(text)
            draw = f'0 0 1 rg {node[3] if len(node) > 3 else 30} {y} 40 16 re f'
        else:
            draw = (
                f'BT /F1 7 Tf {node[3] if len(node) > 3 else 30} {y} Td '
                + ' 0 -9 Td '.join(f'({t}) Tj' for t in text.split('|'))
                + ' ET'
            )
        body[p].append(f'/{node[0]} <</MCID {m}>> BDC {draw} EMC')
        return el

    doc = add(('Document', tree), root)
    root.K = doc
    nums = pikepdf.Array()
    for n in range(pages):
        if not owners[n]:
            body[n].append('/Artifact BMC 0 0 1 rg 10 10 4 4 re f EMC')
        pdf.pages[n].obj.Contents = pikepdf.Stream(pdf, '\n'.join(body[n]).encode('latin-1'))
        nums.append(n)
        nums.append(pikepdf.Array(owners[n]))
    root.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=nums))
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = pikepdf.Dictionary(Marked=True)
    pdf.Root.Lang = pikepdf.String('en')
    pdf.save(path, deterministic_id=True)
    return path


def reads(path):
    """The finished book in reading order: one word per tag with content, its page and its first word ("3:Third")."""
    out = []
    with pikepdf.open(path) as pdf:
        px = {p.obj.objgen: i for i, p in enumerate(pdf.pages, 1)}
        streams = [bytes(p.obj.Contents.read_bytes()).decode('latin-1') for p in pdf.pages]

        def walk(n):
            k = n.get('/K')
            ks = list(k) if isinstance(k, pikepdf.Array) else [k]
            for x in ks:
                if isinstance(x, pikepdf.Dictionary):
                    walk(x)
                elif x is not None:
                    p = px[n.Pg.objgen]
                    line = streams[p - 1].split(f'/MCID {int(x)}>>', 1)[-1].split('EMC')[0]
                    out.append(
                        f'{p}:' + ('fig' if str(n.S) == '/Figure' else line.split('(')[1].split()[0].rstrip('.):'))
                    )

        walk(
            pdf.Root.StructTreeRoot.K
            if isinstance(pdf.Root.StructTreeRoot.K, pikepdf.Dictionary)
            else pdf.Root.StructTreeRoot.K[0]
        )
    return out


def fix(tmp_path, tree, wo=None, check=False):
    src = book(tmp_path / 'in.pdf', tree)
    w = tmp_path / 'wo.json'
    w.write_text(json.dumps({'schema': 'workorder/0.1', **(wo or {})}))
    out = tmp_path / 'out.pdf'
    env = dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1')
    for cmd in [['apply.py', src, w, out]] + ([['verify.py', src, out]] if check else []):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, cmd[0])] + [str(c) for c in cmd[1:]],
            cwd=PIPE,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    return reads(out), json.loads(pathlib.Path(str(out) + '.log.json').read_text(encoding='utf-8')), src, out


WORDS = ['First', 'Second', 'Third', 'Fourth', 'Fifth', 'Sixth', 'Seventh', 'Eighth', 'Ninth']


def story(**say):
    """Nine pages, one whole paragraph each; say: p3='…' puts another text on a page."""
    return (
        'Story',
        [
            ('P', i, say.get(f'p{i}', f'{w} page of the story, told in one whole sentence.'))
            for i, w in enumerate(WORDS, 1)
        ],
    )


def fig(p, cap=None):
    return ('Sect', [('Figure', p, 'A box')] + ([('Caption', p, cap)] if cap else []))


def test_a_late_figure_and_its_caption_go_back_to_their_page(tmp_path):
    got, log, src, out = fix(tmp_path, [story(), fig(3, 'Figure 1. A box.')], check=True)
    assert got[:6] == ['1:First', '2:Second', '3:Third', '3:fig', '3:Figure', '4:Fourth'] and len(got) == 11
    assert [(m['page'], m['was_after_page'], m['now_after_page']) for m in log['figure_moves']] == [(3, 9, 3)]
    v = json.loads(pathlib.Path(str(out) + '.verify.json').read_text(encoding='utf-8'))
    assert not v['wcag']['section_order'].get('late')


def test_never_inside_a_paragraph_that_runs_onto_the_next_page(tmp_path):
    """Its second half is a tag of its own, on the next page: the figure is read after that half, not before it."""
    got, log, *_ = fix(
        tmp_path,
        [
            story(
                p3='Third page of the story, which goes on over the page and', p4='and ends here, on the page after it.'
            ),
            fig(3, 'Figure 1. A box.'),
        ],
    )
    assert got[2:6] == ['3:Third', '4:and', '3:fig', '3:Figure']


def test_no_place_between_two_whole_paragraphs_leaves_it_and_says_so(tmp_path):
    tree = [
        story(
            p3='Third page, whose sentence goes on over the page and',
            p4='and on over the next page too, without any stop and',
            p5='and on',
            p6='and on to its end.',
        ),
        fig(3),
    ]
    got, log, *_ = fix(tmp_path, tree)
    assert got[-1] == '3:fig' and not log.get('figure_moves')
    assert [(x['page'], x['after_page'], x['why']) for x in log['figures_left']] == [
        (3, 9, 'no place between two whole paragraphs at its page')
    ]


def test_two_figures_of_one_page_keep_their_order(tmp_path):
    got, *_ = fix(tmp_path, [story(), fig(3, 'Figure 1. A box.'), fig(3, 'Map 2. Another box.'), fig(4)])
    assert got[2:9] == ['3:Third', '3:fig', '3:Figure', '3:fig', '3:Map', '4:Fourth', '4:fig']


def test_a_figure_with_no_caption_goes_back_alone(tmp_path):
    got, *_ = fix(tmp_path, [story(), fig(5)])
    assert got[4:7] == ['5:Fifth', '5:fig', '6:Sixth']


def test_a_caption_in_a_section_of_its_own_comes_along(tmp_path):
    got, log, *_ = fix(tmp_path, [story(), fig(5), ('Sect', [('Caption', 5, 'Figure 1. A box.')])])
    assert got[4:8] == ['5:Fifth', '5:fig', '5:Figure', '6:Sixth'] and log['figure_moves'][0]['caption'] is True


def table(*pages):
    return (
        'Sect',
        [('P', pages[0], 'Table 1. Boxes by year.'), ('Table', [('TR', [('TD', p, f'Cell{p}')]) for p in pages])],
    )


def test_a_table_over_two_pages_goes_back_whole(tmp_path):
    got, log, *_ = fix(tmp_path, [story(), table(4, 5)])
    assert (
        got[3:8] == ['4:Fourth', '4:Table', '4:Cell4', '5:Cell5', '5:Fifth'] and log['figure_moves'][0]['table'] is True
    )


def test_a_table_over_three_pages_is_left_to_the_section_checks(tmp_path):
    got, log, *_ = fix(tmp_path, [story(), table(4, 5, 6)])
    assert got[-4:] == ['4:Table', '4:Cell4', '5:Cell5', '6:Cell6'] and not log.get('figure_moves')


@pytest.mark.parametrize(
    'late',
    [
        ('Sect', [('H1', 10, 'Notes'), ('P', 10, '1. A note on the third page.'), ('P', 11, '2. Another note.')]),
        ('Sect', [('P', 4, 'A sidebar printed on this page, read when the chapter is over.')]),
        ('Sect', [('Figure', 4, 'A box'), ('P', 4, 'A paragraph about something else, which is no caption at all.')]),
    ],
    ids=['endnotes', 'sidebar', 'figure_with_other_text'],
)
def test_other_text_stays_where_it_is(tmp_path, late):
    tree = [story(), late]
    before = reads(book(tmp_path / 'same.pdf', tree))
    got, log, *_ = fix(tmp_path, tree)
    assert got == before and not log.get('figure_moves')


def test_a_cover_read_last_is_read_first(tmp_path):
    """No text stands on or before its page. With text on page 1 no section reaches, the figure stays and is listed."""
    text = [('P', p, f'Page{p} of the story, one whole sentence.') for p in range(3, 10)]
    got, log, *_ = fix(tmp_path, [('Story', text), fig(2), fig(1)])
    assert (
        got[:3] == ['1:fig', '2:fig', '3:Page3']
        and len(got) == 9
        and [(m['page'], m['first']) for m in log['figure_moves']] == [(2, True), (1, True)]
    )
    got, log, *_ = fix(tmp_path, [('Story', [('P', 1, 'Title')]), ('Story', text), fig(2)])
    assert got[-1] == '2:fig' and [x['why'] for x in log['figures_left']] == ['no section of text covers its page']


def test_a_figure_in_its_place_or_a_page_late_stays(tmp_path):
    tree = [
        (
            'Story',
            [
                ('P', 1, 'First page, whole.'),
                ('Figure', 2, 'A box'),
                ('P', 2, 'Second page, whole.'),
                ('P', 3, 'Third page, whole.'),
                ('Figure', 2, 'Another'),
                ('P', 4, 'Fourth page, whole.'),
            ],
        )
    ]
    before = reads(book(tmp_path / 'same.pdf', tree))
    got, log, *_ = fix(tmp_path, tree)
    assert got == before and not log.get('figure_moves') and not log.get('figures_left')


def test_not_between_two_endnotes(tmp_path):
    """The chapter's notes begin on the figure's page: it is read after the chapter's last paragraph, before their heading."""
    body = [('TX', p, f'Page{p} of the story.') for p in range(1, 6)] + [
        ('TX', 6, 'Sixth page, the last of the text.'),
        ('H2', 6, 'Notes'),
        ('QU', 6, 'One, a note.'),
        ('QU', 6, 'Two, a note.'),
        ('QU', 7, 'Three, a note.'),
        ('QU', 7, 'Four, a note.'),
        ('QU', 8, 'Five, a note.'),
    ]
    got, *_ = fix(tmp_path, [('Story', body), fig(6)])
    assert got[5:10] == ['6:Sixth', '6:fig', '6:Notes', '6:One,', '6:Two,']


def test_not_inside_a_quotation_of_several_paragraphs(tmp_path):
    """QU is the quotation's style, TX the book's: the figure of page 3 is read once the quotation is over, at the latest on page 4."""
    body = [
        ('TX', 1, 'First page of the story.'),
        ('TX', 2, 'Second page of the story.'),
        ('TX', 3, 'Third page, where a letter is quoted:'),
        ('QU', 4, 'Dear all, this is the letter.'),
        ('QU', 4, 'More of the letter.'),
        ('QU', 4, 'Regards to you, the end of the letter.'),
        ('TX', 4, 'Back to the story.'),
    ] + [('TX', p, f'Page{p} of the story.') for p in range(5, 10)]
    got, *_ = fix(tmp_path, [('Story', body), fig(3)])
    assert got[2:8] == ['3:Third', '4:Dear', '4:More', '4:Regards', '3:fig', '4:Back']
    body[6:8] = [
        ('QU', 4, 'And more of it.'),
        ('QU', 5, 'And its end.'),
    ]  # it goes on past page 4: between two of its paragraphs
    got, *_ = fix(tmp_path, [('Story', body), fig(3)])
    assert got[2:6] == ['3:Third', '4:Dear', '3:fig', '4:More']


def test_a_publishers_logo_goes_back_to_the_title_page(tmp_path):
    front = [('TI', 2, 'A Book About Boxes'), ('TI', 2, 'Honolulu'), ('TX', 3, 'All rights are reserved.')]
    got, *_ = fix(tmp_path, [('Story', front + [('TX', p, f'Page{p} of the story.') for p in range(4, 10)]), fig(2)])
    assert got[:4] == ['2:A', '2:Honolulu', '2:fig', '3:All']
    front[2] = ('TI', 3, 'And its other line')  # a poem: a line of the same style may go on
    got, *_ = fix(tmp_path, [('Story', front + [('TX', p, f'Page{p} of the story.') for p in range(4, 10)]), fig(2)])
    assert got[-1] == '2:fig'


def test_a_title_page_that_ends_in_a_long_line_keeps_its_drawing(tmp_path):
    """Its last line is longer than a heading's and has no full stop: whole all the same, no running text stands on that page."""
    front = [
        ('TI', 2, 'A Book About Boxes'),
        ('TI', 2, 'Edited by the First Editor and the Second Editor'),
        ('TX', 3, 'All rights are reserved'),
        ('TX', 3, 'Names: Editor, First, editor.'),
    ]
    story = [('TX', p, f'Page{p} of the story.') for p in range(4, 10)]
    got, *_ = fix(tmp_path, [('Story', front + story), fig(2)])
    assert got[:4] == ['2:A', '2:Edited', '2:fig', '3:All']
    front[1] = (
        'TI',
        2,
        'Edited by the First Editor and the Second Editor,',
    )  # it goes on: after the page's text, as any sentence
    got, *_ = fix(tmp_path, [('Story', front + story), fig(2)])
    assert got[2:4] != ['2:fig', '3:All']


def test_a_logo_is_read_before_the_copyright_page_not_after_it(tmp_path):
    """Neither the title page nor the copyright page is running text, and a heading follows the second: the title page's own end counts."""
    front = [
        ('TI', 2, 'A Book About Boxes'),
        ('TI', 2, 'Honolulu'),
        ('QU', 3, 'All rights are reserved.'),
        ('QU', 3, 'Printed by a printer.'),
        ('H2', 4, 'Contents'),
    ]
    got, *_ = fix(tmp_path, [('Story', front + [('TX', p, f'Page{p} of the story.') for p in range(4, 10)]), fig(2)])
    assert got[:4] == ['2:A', '2:Honolulu', '2:fig', '3:All']


def test_the_first_paragraph_under_a_heading_is_running_text(tmp_path):
    """TI is the style of a paragraph under a heading, and of the one after a quotation: a figure is read between two of them."""
    body = [
        x
        for p in (1, 2, 5)
        for x in (('H2', p, f'Heading{p}'), ('TI', p, f'Under{p} the heading.'), ('TX', p, f'Text{p} of the story.'))
    ]
    body[6:6] = [('TI', 3, 'Third page, whole.'), ('TI', 4, 'Fourth page, whole.'), ('TX', 4, 'And more of it.')]
    got, *_ = fix(tmp_path, [('Story', body + [('TX', p, f'Page{p} of the story.') for p in range(6, 10)]), fig(3)])
    assert got[6:9] == ['3:Third', '3:fig', '4:Fourth']


def test_a_style_the_ai_made_a_heading_counts_as_one(tmp_path):
    """TI is a paragraph in the file's role map and a heading in the work order: the appendix has nothing but a table, and the notes follow it."""
    body = [('TX', p, f'Page{p} of the story.') for p in range(1, 5)] + [
        ('TI', 6, 'Appendix'),
        ('TI', 9, 'Notes'),
        ('QU', 9, '1. The first note.'),
        ('QU', 10, '2. The second note.'),
    ]
    tree = [('Story', body), ('Sect', [('P', 11, 'Index of names.')]), fig(6)]
    assert fix(tmp_path, tree)[0][-1] == '6:fig'
    got, log, *_ = fix(tmp_path, tree, wo={'rolemap': {'TI': 'H2'}})
    assert got[4:7] == ['6:Appendix', '6:fig', '9:Notes'] and not log.get('figures_left')


# a caption or a note under it, in a section of its own that is read elsewhere
def alone(p, *texts):
    return ('Sect', [('P', p, t) for t in texts])


FAR = ('Sect', [('P', 9, 'Ninth page again, a paragraph in a section of its own.')])


def test_a_late_note_goes_under_the_one_figure_of_its_page(tmp_path):
    tree = [story(), fig(3, 'Figure 1. A box.'), FAR, alone(3, 'Note: The shaded areas are shown in gray.')]
    got, log, src, out = fix(tmp_path, tree, check=True)
    assert got[2:7] == ['3:Third', '3:fig', '3:Figure', '3:Note', '4:Fourth']
    assert [(m['page'], m['was_after_page'], m.get('alone')) for m in log['figure_moves']] == [
        (3, 9, None),
        (3, 9, True),
    ]
    v = json.loads(pathlib.Path(str(out) + '.verify.json').read_text(encoding='utf-8'))
    assert not v['wcag']['section_order'].get('late')


def test_a_late_caption_and_its_source_line_keep_their_order(tmp_path):
    got, *_ = fix(tmp_path, [story(), fig(3), FAR, alone(3, 'Figure 1. A box.'), FAR, alone(3, 'Source: The author.')])
    assert got[2:7] == ['3:Third', '3:fig', '3:Figure', '3:Source', '4:Fourth']


@pytest.mark.parametrize(
    'others, text',
    [
        ([fig(3, 'Figure 1. A box.'), fig(3, 'Figure 2. A box.')], 'Note: The shaded areas are gray.'),
        ([], 'Note: The shaded areas are gray.'),
        ([fig(3, 'Figure 1. A box.')], 'Notes on the text begin here, in a paragraph.'),
    ],
    ids=['two_figures', 'no_figure', 'not_a_note'],
)
def test_a_late_text_stays_when_it_is_not_clearly_one_figures(tmp_path, others, text):
    got, *_ = fix(tmp_path, [story()] + others + [FAR, alone(3, text)])
    assert got[-1].startswith('3:Note')


# moves the AI asks for
def test_an_asked_move_lands_between_paragraphs_even_with_the_figure_step_off(tmp_path):
    tree = [
        story(
            p4='Fourth page of the story, which goes on over the page and', p5='and ends here, on the page after it.'
        ),
        table(4),
    ]
    got, log, *_ = fix(tmp_path, tree, {'move_section': {'pages': [4, 4], 'before_page': 5}, 'fix_figure_order': False})
    assert got[3:7] == ['4:Fourth', '5:and', '4:Table', '4:Cell4'] and log['section_moves'][0]['pages'] == [4, 4]


def test_an_asked_move_of_a_sidebar_goes_by_its_page_too(tmp_path):
    """Asked to go before page 5, which begins in the middle of a sentence: it is read after that sentence, or stays when there is no such place."""
    side = ('Sect', [('P', 4, 'A sidebar printed on this page.')])
    tree = [
        story(
            p4='Fourth page of the story, which goes on over the page and', p5='and ends here, on the page after it.'
        ),
        side,
    ]
    got, log, *_ = fix(tmp_path, tree, {'move_section': {'pages': [4, 4], 'before_page': 5}})
    assert got[3:6] == ['4:Fourth', '5:and', '4:A'] and not log['rejected']
    tree = [
        story(
            p4='Fourth page of the story, which goes on over the page and',
            p5='and on over the next page too, without any stop and',
            p6='and on',
            p7='and on to its end.',
        ),
        side,
    ]
    got, log, *_ = fix(tmp_path, tree, {'move_section': {'pages': [4, 4], 'before_page': 5}})
    assert got[-1] == '4:A' and [(x['op'], x['why']) for x in log['rejected']] == [
        ('move_section', 'no place between two whole paragraphs at its page')
    ]
    got, log, *_ = fix(tmp_path, [story(), side], {'move_section': {'pages': [4, 4], 'before_page': 5}})
    assert got[3:6] == ['4:Fourth', '4:A', '5:Fifth'] and not log['rejected']


ORDER = [
    'Part pp1-300 depth1: Book',
    'Sect pp1-269 depth2: Text',
    'Sect pp94-94 depth2: Table 1',
    'Sect pp95-95 depth2: Table 2',
    'Sect pp96-96 depth2: Table 3',
    'Sect pp270-300 depth2: Index',
]


def dropped(moves, lines=ORDER):
    wo = {'move_section': moves}
    d = {
        'source': {'pages': 300},
        'elements': [],
        'figures': [],
        'headings': [],
        'styles': [],
        'ocr_words': [],
        'tables': [],
        'lists': [],
        'reading_order': lines,
    }
    return [x['why'] for x in wc.check(wo, d, set(), set())], [m['pages'] for m in wo.get('move_section') or []]


def test_the_check_accepts_the_sections_the_pipeline_lists_as_late():
    assert dropped([{'pages': [p, p], 'before_page': p + 1} for p in (94, 95, 96)]) == (
        [],
        [[94, 94], [95, 95], [96, 96]],
    )


@pytest.mark.parametrize(
    'pages, before',
    [([94, 94], 150), ([94, 94], 3), ([94, 95], 97), ([120, 120], 121)],
    ids=['far', 'backwards', 'not_one_section', 'no_such_section'],
)
def test_the_check_refuses_every_other_move(pages, before):
    why, kept = dropped([{'pages': pages, 'before_page': before}])
    assert why and not kept


# the rule itself
def test_how_a_text_ends_and_begins():
    assert all(
        lf.ends(t)
        for t in (
            'A stop.',
            'He said, “Go!”',
            'A note.12',
            '終わり。',
            'समाप्त।',
            'انتهى۔',
            'in World War I.',
            'made in the U.S.',
        )
    ) and not any(lf.ends(t) for t in ('as follows:', 'and then', 'A comma,'))
    assert (
        lf.runs_on('“and so on') and not lf.runs_on('And so on') and not lf.runs_on('12') and not lf.runs_on('終わり')
    )

    assert not any(
        lf.ends(t) for t in ('a certain Dr.', 'as in vol.', 'see pp.', 'the writer J.', 'the writer J. R.')
    ) and lf.ends('It is the second no.')


def test_what_a_caption_begins_with():
    assert [
        lf.label(t)
        for t in ('Figure 8.1. A box', 'Tables 3 and 4', 'TABLE 2 Boxes', 'Map 1 (continued)', 'Table 3 continued')
    ] == ['Figure 8.1', 'Tables 3 and 4', 'TABLE 2', 'Map 1', 'Table 3']
    assert not any(
        lf.label(t)
        for t in ('Table 3 shows the boxes', 'Figures of speech', 'Figure 2 is a box', 'Tables 3 and 4 show the same')
    )


def test_kinds():
    assert (
        lf.kind('P', lambda: 'Figure 3. A box') == 'cap'
        and lf.kind('P', lambda: 'b') == 'cap'
        and lf.kind('P', lambda: 'Figures of speech are common.') == 'text'
    )
    assert (
        lf.kind('Sect', str, ['fig', 'cap']) == 'fig'
        and lf.kind('Sect', str, ['cap']) == 'cap'
        and lf.kind('Sect', str, ['fig', 'text']) == 'text'
    )


def test_the_note_on_a_refused_move():
    d = [
        {'what': 'The three data tables were moved back', 'why': 'x', 'pages': [94, 95, 96]},
        {'what': 'Alt text is unsure', 'why': 'y', 'pages': [94]},
    ]
    assert lf.unmoved(d, [[94, 94], [95, 95]], {94: 269, 95: 269}) == {
        0: 'The moves were not made: PDF 94 and 95 are still read after PDF 269, far from where they are printed.'
    }
    assert (
        lf.unmoved(d, [[94, 94]], {94: 269})[0].startswith('The move was not made: PDF 94 is still read after PDF 269')
        and lf.unmoved(d, [[94, 94]], {}) == {}
    )


# a place that looks like the end of a paragraph and isn't
@pytest.mark.parametrize(
    'end, begin',
    [
        (
            'The letter was addressed to the head of the society, a certain Dr.',
            'Smith, who never replied to it, and who died in the year after that.',
        ),
        (
            'The story was told for the first time by the old and well known writer J.',
            'Smith, who never told it again, and who died in the year after that.',
        ),
    ],
    ids=['abbreviation', 'initial'],
)
def test_not_after_an_abbreviation_at_the_end_of_a_page(tmp_path, end, begin):
    got, *_ = fix(tmp_path, [story(p3=end, p4=begin), fig(3)])
    assert got[2:5] == ['3:' + end.split()[0], '4:Smith,', '3:fig']


def test_not_inside_a_list_item_that_goes_on_on_the_next_page(tmp_path):
    """The next page's list begins with the rest of the item, or with a new one."""

    def lst(p, *items):
        return ('L', [('LI', [('LBody', p, t)]) for t in items])

    def tree(rest):
        return [
            (
                'Story',
                [
                    ('P', 1, 'First page, whole.'),
                    ('P', 2, 'Second page, whole.'),
                    lst(3, '1. Boats.', '2. Nets, and all of the other things that were'),
                    lst(4, rest, '4. Ropes.'),
                    lst(5, '5. Sails.'),
                ]
                + [('P', p, f'Page{p} of the story, whole.') for p in range(6, 10)],
            ),
            fig(3),
        ]

    assert fix(tmp_path, tree('Used in the bay.'))[0][2:8] == ['3:1', '3:2', '4:Used', '4:4', '3:fig', '5:5']
    assert fix(tmp_path, tree('3. Oars.'))[0][2:6] == ['3:1', '3:2', '3:fig', '4:3']


def quoted(x, *late, more=()):
    """TX all the way: only the place of the lines says what is quoted. Two paragraphs or verses at x, then the story again."""
    return [
        (
            'Story',
            [('TX', p, f'Page{p} of the story,|told in|three lines.') for p in (1, 2)]
            + [('TX', 3, 'Third page of the story,|where another|is quoted.')]
            + [('TX', p, t, x) for p, t in late]
            + [('TX', p, f'Back{p} to the story,|told in|three lines.') for p in range(max(p for p, _ in late), 10)],
        ),
        fig(3),
    ]


def test_not_between_two_paragraphs_of_a_quotation_known_by_its_left_edge(tmp_path):
    tree = quoted(60, (3, 'Dear all, this|is the letter.'), (4, 'More of|the letter.'))
    got, *_ = fix(tmp_path, tree)
    assert got[2:7] == ['3:Third', '3:Dear', '4:More', '3:fig', '4:Back4']
    tree = quoted(
        30, (3, 'Dear all, this|is the letter.'), (4, 'More of|the letter.')
    )  # at the page's normal edge: two paragraphs of the story
    assert fix(tmp_path, tree)[0][2:6] == ['3:Third', '3:Dear', '3:fig', '4:More']


@pytest.mark.parametrize(
    'beside',
    ['Figure 7 Boxes,|of wood,|on a table.', 'Copyright line,|one more,|and a third.'],
    ids=['a caption', 'words off the page'],
)
def test_a_page_of_text_is_no_quotation_because_of_what_stands_beside_it(tmp_path, beside):
    """The text begins at 200 on every page. To the left of it stand a caption, or words that no one sees."""
    side = [(3, 30), (4, 30)] if beside.startswith('Figure') else [(3, -90), (4, -90)]
    tree = [
        ('Story', [('TX', p, f'Page{p} of the story,|told in|three lines.', 200) for p in range(1, 10)]),
        fig(3),
    ] + [('Sect', [('P', p, beside, x)]) for p, x in side]
    assert [x for x in fix(tmp_path, tree)[0] if x != '3:Figure'][2:5] == [
        '3:Page3',
        '3:fig',
        '4:Page4',
    ]  # a caption of its page goes along


def test_a_narrow_column_of_text_beside_a_picture_is_no_quotation(tmp_path):
    """Pages 3 and 4 have their text far to the right, beside a picture; the pages around them begin at the usual place."""
    tree = [
        (
            'Story',
            [
                ('TX', p, f'Page{p} of the story,|told in|three lines.', 200 if p in (3, 4) else 30)
                for p in range(1, 10)
            ],
        ),
        fig(3),
    ]
    assert fix(tmp_path, tree)[0][2:5] == ['3:Page3', '3:fig', '4:Page4']


def test_a_long_quotation_leaves_the_figure_on_its_page(tmp_path):
    """It goes on past the next page: the figure is read before it, after the last paragraph of the figure's page."""
    got, *_ = fix(
        tmp_path,
        quoted(
            60,
            (3, 'Dear all, this|is the letter.'),
            (4, 'More of|the letter.'),
            (4, 'And more|of it.'),
            (5, 'And its|end.'),
        ),
    )
    assert got[2:5] == ['3:Third', '3:fig', '3:Dear']


def test_never_between_two_lines_of_a_poem(tmp_path):
    got, *_ = fix(
        tmp_path,
        quoted(60, (3, 'The sea was still.'), (3, 'The moon came up.'), (4, 'We all went home.'), (4, 'And we slept.')),
    )
    assert got[2:8] == ['3:Third', '3:The', '3:The', '4:We', '4:And', '3:fig']
    poem = [('TX', 3, 'The sea was still.', 60), ('TX', 3, 'The moon came up.', 60)] + [
        ('TX', p, 'And so it went.', 60) for p in (4, 4, 4, 5, 5, 5)
    ]  # the page has nothing else, and it goes on
    tree = [
        (
            'Story',
            [('TX', p, f'Page{p} of the story,|told in|three lines.') for p in (1, 2)]
            + poem
            + [('TX', p, f'Back{p} to the story,|told in|three lines.') for p in range(5, 10)],
        ),
        fig(3),
    ]
    got, log, *_ = fix(tmp_path, tree)
    assert got[-1] == '3:fig' and [x['why'] for x in log['figures_left']] == [
        'no place between two whole paragraphs at its page'
    ]


def test_a_sentence_about_a_table_is_no_caption(tmp_path):
    """ "Table 3 shows …" in a section of its own, beside a late figure of the same page: it isn't taken along."""
    tree = [story(), fig(3), ('Sect', [('P', 3, 'Table 3 shows how many boxes there were.')])]
    assert fix(tmp_path, tree)[0][-2:] == ['9:Ninth', '3:Table']
    tree[2] = ('Sect', [('P', 3, 'Table 3 Boxes by year')])
    assert fix(tmp_path, tree)[0][2:5] == ['3:Third', '3:fig', '3:Table']


@pytest.mark.parametrize('far', [False, True], ids=['under_the_figure', 'an_ornament_at_the_foot'])
def test_a_note_follows_only_a_figure_printed_beside_it(tmp_path, far):
    """A note in an index, with an ornament on its page: the two belong to nothing in common."""
    ornament = [('P', 3, 'Third page, a line.')] * 6 if far else []
    tree = [
        (
            'Story',
            [('P', 1, 'First page, whole.'), ('P', 2, 'Second page, whole.'), ('Figure', 3, 'An ornament')]
            + ornament
            + [('P', p, f'Page{p}, whole.') for p in range(4, 10)],
        ),
        FAR,
        alone(3, 'Note: The numbers in italics are pages.'),
    ]
    got, *_ = fix(tmp_path, tree)
    assert (got[-1] == '3:Note') is far


# what a person left where it was
def test_a_person_leaves_one_figure_and_the_others_move(tmp_path):
    tree = [story(), fig(3, 'Figure 1. A box.'), fig(5, 'Figure 2. A box.'), fig(7)]
    got, log, *_ = fix(tmp_path, tree)
    rows = log['figure_moves']
    assert (
        [(m['page'], m['name'], m['under']) for m in rows]
        == [(3, 'Figure 1', None), (5, 'Figure 2', None), (7, None, None)]
        and rows[1]['after'].startswith('Fifth page')
        and rows[1]['before'].startswith('Sixth page')
    )
    got, log, *_ = fix(
        tmp_path, tree, {'figures_stay': [{'obj': rows[1]['obj'], 'page': 5, 'by': 'Kim', 'session': 2}]}
    )
    assert got == [
        '1:First',
        '2:Second',
        '3:Third',
        '3:fig',
        '3:Figure',
        '4:Fourth',
        '5:Fifth',
        '6:Sixth',
        '7:Seventh',
        '7:fig',
        '8:Eighth',
        '9:Ninth',
        '5:fig',
        '5:Figure',
    ]
    assert [m['page'] for m in log['figure_moves']] == [3, 7] and log['figures_kept'] == [
        {'page': 5, 'label': '5', 'after_page': 9, 'name': 'Figure 2', 'by': 'Kim', 'session': 2}
    ]


def test_the_report_names_who_left_a_figure(tmp_path):
    src = book(tmp_path / 'book.pdf', [story(), fig(3, 'Figure 1. A box.'), fig(5, 'Figure 2. A box.')])
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    env = dict(os.environ, VERAPDF='off')

    def run(*args):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, args[0]), *map(str, args[1:])],
            cwd=PIPE,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert r.returncode == 0, r.stderr[-3000:]

    wo = {'source': {'file': 'book.pdf'}}
    w = R / 'workorder.json'
    w.write_text(json.dumps(wo))
    run('audit.py', src, A)
    run('apply.py', src, w, R / 'book.pdf')
    obj = json.loads((R / 'book.pdf.log.json').read_text())['figure_moves'][1]['obj']
    w.write_text(json.dumps({**wo, 'figures_stay': [{'obj': obj, 'page': 5, 'by': 'Kim', 'session': 2}]}))
    run('apply.py', src, w, R / 'book.pdf')
    run('verify.py', src, R / 'book.pdf')
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    (said,) = [x for x in md.splitlines() if x.startswith('- Figure 2 on')]
    assert (
        'was left where it was by Kim in Session 2: it is read after PDF 9' in said
        and '- Figure on PDF 3 moved to read with its page' in md
    )


def test_only_a_person_leaves_a_figure():
    wo = {'figures_stay': [{'obj': '9 0', 'page': 4, 'by': 'the AI'}]}
    d = {
        'source': {'pages': 300},
        'elements': [],
        'figures': [],
        'headings': [],
        'styles': [],
        'ocr_words': [],
        'tables': [],
        'lists': [],
        'reading_order': ORDER,
    }
    assert wc.check(wo, d, set(), set()) and 'figures_stay' not in wo


@pytest.mark.parametrize('stays', [False, True], ids=['moved', 'left_by_a_person'])
@pytest.mark.parametrize('own_section', [True, False], ids=['own_section', 'free_standing'])
def test_a_table_goes_back_with_the_heading_that_left_it(tmp_path, own_section, stays):
    """A table's caption the AI made a heading, and a line under it made a paragraph, are read beside the table: they move with it."""
    t = (
        'Table',
        [
            ('Caption', 3, 'Table 2. Boxes by year.'),
            ('TR', [('TD', 3, 'Cell')]),
            ('Caption', 3, 'Thousands of boxes, counted once in every year.'),
        ],
    )
    tree = [story(), ('Sect', [t]) if own_section else t]
    with pikepdf.open(book(tmp_path / 'look.pdf', tree)) as pdf:
        caps = [
            f'{o.objgen[0]} 0' for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Caption'
        ]
    wo = {'retype': [{'obj': caps[0], 'type': 'H3'}, {'obj': caps[1], 'type': 'P'}]}
    back = ['3:Table', '3:Cell', '3:Thousands']
    got, log, *_ = fix(tmp_path, tree, wo)
    (row,) = log['figure_moves']
    assert len(log['table_kids']['moved']) == 2 and got[2:7] == ['3:Third', *back, '4:Fourth'] and len(got) == 12
    assert (row['page'], row['was_after_page'], row['now_after_page'], row['name'], row['under']) == (
        3,
        9,
        3,
        'Table 2',
        None,
    )
    if stays:
        got, log, *_ = fix(
            tmp_path, tree, {**wo, 'figures_stay': [{'obj': row['obj'], 'page': 3, 'by': 'Kim', 'session': 1}]}
        )
        assert (
            got[-4:] == ['9:Ninth', *back]
            and not log.get('figure_moves')
            and log['figures_kept'][0]['name'] == 'Table 2'
        )


def test_a_figure_to_leave_that_is_not_there_is_said(tmp_path):
    got, log, *_ = fix(
        tmp_path, [story(), fig(3)], {'figures_stay': [{'obj': '999 0', 'page': 4, 'by': 'Kim', 'session': 1}]}
    )
    assert got[2:4] == ['3:Third', '3:fig'] and [(x['op'], x['why']) for x in log['rejected']] == [
        ('figures_stay PDF 4', 'the figure to leave where it is was not found')
    ]


# captions and figures read one after another
@pytest.mark.parametrize('cap', ['Caption', 'P'])
def test_a_caption_beside_a_figure_in_the_story_goes_with_it(tmp_path, cap):
    tree = [
        (
            'Story',
            story()[1]
            + [('Figure', 3, 'A'), (cap, 3, 'Figure 1. A box.'), ('Figure', 5, 'B'), (cap, 5, 'Figure 2. A box.')],
        )
    ]
    got, log, *_ = fix(tmp_path, tree)
    assert got == [
        '1:First',
        '2:Second',
        '3:Third',
        '3:fig',
        '3:Figure',
        '4:Fourth',
        '5:Fifth',
        '5:fig',
        '5:Figure',
        '6:Sixth',
        '7:Seventh',
        '8:Eighth',
        '9:Ninth',
    ] and [m['name'] for m in log['figure_moves']] == ['Figure 1', 'Figure 2']


def test_a_figure_beside_text_that_is_no_caption_stays(tmp_path):
    got, log, *_ = fix(
        tmp_path, [('Story', story()[1] + [('Figure', 3, 'A'), ('P', 3, 'A line of the text, no caption at all.')])]
    )
    assert got[-2:] == ['3:fig', '3:A'] and log['figures_left'][0]['why'] == 'it stands beside other text of its page'


def test_two_figures_then_their_two_captions(tmp_path):
    got, *_ = fix(
        tmp_path,
        [
            story(),
            fig(3),
            fig(3),
            ('Sect', [('Caption', 3, 'Figure 1. A box.')]),
            ('Sect', [('Caption', 3, 'Map 2. A box.')]),
        ],
    )
    assert got[2:8] == ['3:Third', '3:fig', '3:Figure', '3:fig', '3:Map', '4:Fourth']


def test_a_figure_that_stays_keeps_its_own_caption(tmp_path):
    tree = [
        story(),
        fig(3),
        ('Sect', [('Caption', 3, 'Figure 1. A box.')]),
        fig(3),
        ('Sect', [('Caption', 3, 'Map 2. A box.')]),
    ]
    _, log, *_ = fix(tmp_path, tree)
    first = log['figure_moves'][0]
    got, *_ = fix(tmp_path, tree, {'figures_stay': [{'obj': first['obj'], 'page': 3, 'by': 'Kim', 'session': 1}]})
    assert got[2:6] == ['3:Third', '3:fig', '3:Map', '4:Fourth'] and got[-2:] == ['3:fig', '3:Figure']


def test_pairs():
    f, c, n = 'fig', 'cap', 'note'
    assert (
        lf.pairs([f, c, f, c]) == {1: 0, 3: 2}
        and lf.pairs([c, f, c, f]) == {0: 1, 2: 3}
        and lf.pairs([f, f, c, c]) == {2: 0, 3: 1}
    )
    assert (
        lf.pairs([f, f, c]) == {2: 1}
        and lf.pairs([c, f, f]) == {0: 1}
        and lf.pairs([f, c, n]) == {1: 0, 2: 0}
        and lf.pairs([c, c]) == {} == lf.pairs([])
    )


# after a review only what its page showed is moved
from review import core  # noqa: E402


def reviewed(tmp_path, tree, ai, decisions, additions=(), old=False):
    """The trial run with the AI's order, the cards, the person's decisions, and the book as it is then made. old: a review prepared before the moves were named."""
    _, log, *_ = fix(tmp_path, tree, ai)
    dr = core.trial_result(log, 1, None)
    if old:
        dr.pop('figures_named')
        dr['figure_moves'] = [{k: v for k, v in m.items() if k != 'obj'} for m in dr['figure_moves']]
    ro = {'dryrun': dr}
    items = core.build_items(ai, {'source': {'pages': 12}}, [], ro)
    data = {'items': items, 'reading_order': ro}
    wo = core.apply_decisions(ai, items, decisions, 'Kim')
    core.add_entries(
        wo,
        [dict(a) for a in additions],
        {
            'move_section': [
                {'id': f'add:move_section:{a["target"]}', 'kind': 'move_section', 'target': a['target']}
                for a in additions
            ]
        },
        'Kim',
    )
    figures = core.figure_review(data, decisions, list(additions), 'Kim')
    assert core.diff(wo, {**wo, 'figure_review': figures}) == []
    got, log, *_ = fix(tmp_path, tree, {**wo, **({'figure_review': figures} if figures else {})})
    return got, log, figures, items


TABLE = ('Sect', [('Table', [('TR', [('TD', 3, 'Cell')])])])
to = lambda n: {'move_section': {'pages': [3, 3], 'before_page': n}}


def test_a_rejected_move_is_not_made_by_the_figure_step(tmp_path):
    got, log, figures, items = reviewed(tmp_path, [story(), TABLE], to(4), {'move_section': {'status': 'rejected'}})
    assert not any(i['id'] == 'reading_order:figures' for i in items) and figures == {
        'shown': [],
        'refused': [{'pages': [3, 3], 'by': 'Kim'}],
    }
    assert got[-1] == '3:Cell' and not log.get('figure_moves')
    (row,) = log['figures_left']
    assert (row['page'], row['after_page'], row['why'], row['by']) == (3, 9, 'its move was rejected', 'Kim')


def test_an_approved_move_to_a_wrong_page_goes_to_its_own_place(tmp_path):
    """The card says so: the trial run names the place (own_place). Also the one press in "Review again" after a rejection."""
    got, log, figures, items = reviewed(tmp_path, [story(), TABLE], to(8), {'move_section': {'status': 'approved'}})
    made = next(i for i in items if i['id'] == 'move_section')['context']['trial']['made']
    assert (
        got[2:4] == ['3:Third', '3:Cell']
        and (made['own_place'], made['after_page'], made['before_page']) == (True, 3, 4)
        and not log.get('figures_left')
        and 'placed' not in figures
    )


def test_a_page_a_person_chooses_is_followed(tmp_path):
    change = lambda n: {'move_section': {'status': 'changed', 'value': {'pages': [3, 3], 'before_page': n}}}
    got, log, figures, _ = reviewed(tmp_path, [story(), TABLE], to(4), change(8))
    assert (
        figures['placed'] == [{'pages': [3, 3], 'before_page': 8}]
        and got[6:9] == ['7:Seventh', '3:Cell', '8:Eighth']
        and not log.get('figure_moves')
        and not log.get('figures_left')
    )
    got, *_ = reviewed(tmp_path, [story(), TABLE], to(8), change(8))
    assert got[6:9] == ['7:Seventh', '3:Cell', '8:Eighth']  # "Change" with the AI's page left in the box
    cut = [
        story(
            p7='Seventh page of the story, which goes on over the page and', p8='and ends here, on the page after it.'
        ),
        TABLE,
    ]
    got, log, *_ = reviewed(tmp_path, cut, to(4), change(8))
    assert got[7:10] == ['8:and', '3:Cell', '9:Ninth']  # the next place between two paragraphs
    cut = [
        story(
            p7='Seventh page, which goes on over the page and',
            p8='and on, over the page after it, to',
            p9='the end of the story here.',
        ),
        TABLE,
    ]
    got, log, *_ = reviewed(tmp_path, cut, to(4), change(8))
    assert (
        got[-1] == '3:Cell'
        and [x['why'] for x in log['rejected']] == ['it would land inside a sentence']
        and log['figures_left'][0]['why'] == 'it could not be moved to the place that a person chose'
    )


@pytest.mark.parametrize('page, after', [(8, '7:Seventh'), (4, '3:Third')])
def test_a_move_a_person_adds_is_followed(tmp_path, page, after):
    got, log, figures, _ = reviewed(
        tmp_path,
        [story(), TABLE],
        {},
        {},
        [{'kind': 'move_section', 'target': '9 0', 'value': {'pages': [3, 3], 'before_page': page}}],
    )
    assert got[got.index('3:Cell') - 1] == after and figures['placed'] and not log.get('figure_moves')


def test_the_moves_on_the_card_are_made_after_a_review(tmp_path):
    got, log, figures, _ = reviewed(
        tmp_path,
        [story(), fig(3, 'Figure 1. A box.'), fig(5)],
        {},
        {'reading_order:figures': {'status': 'approved', 'stay': []}},
    )
    assert [s['page'] for s in figures['shown']] == [3, 5] == [m['page'] for m in log['figure_moves']] and not log.get(
        'figures_left'
    )


def test_a_move_the_page_did_not_list_is_named(tmp_path):
    tree = [story(), fig(3), fig(5)]
    _, log, *_ = fix(tmp_path, tree)
    a, b = log['figure_moves']
    got, log, *_ = fix(tmp_path, tree, {'figure_review': {'shown': [{'obj': a['obj'], 'page': 3}]}})
    assert (
        [m['page'] for m in log['figure_moves']] == [3]
        and got[-1] == '5:fig'
        and log['figures_left'][0]['why'].startswith('the review page did not list it')
    )
    got, log, *_ = fix(
        tmp_path, tree, {'figure_review': {'shown': [{'obj': '998 0', 'page': 3}, {'obj': b['obj'], 'page': 5}]}}
    )
    assert len(log['figure_moves']) == 2  # its tag has another number now


def test_a_figure_of_a_chapters_last_pages_read_after_a_later_chapter_is_named(tmp_path):
    """286r: its chapter's own text ends on its page or the one before, so nothing of its section is read too early. It stays, and the report's list names it."""
    late = ('Story', [('P', p, f'Page{p} of the next chapter, one whole sentence.') for p in range(6, 12)])
    first = ('Story', [('P', p, f'Page{p} of the story, one whole sentence.') for p in range(1, 6)])
    for p in (4, 5):
        tree = [first, late, fig(p)]
        before = reads(book(tmp_path / 'same.pdf', tree))
        got, log, *_ = fix(tmp_path, tree)
        (row,) = log['figures_left']
        assert (
            got == before
            and not log.get('figure_moves')
            and (row['page'], row['after_page']) == (p, 11)
            and row['why'].startswith('the text of its chapter ends near its page')
        )
    got, log, *_ = fix(tmp_path, [first, fig(5), late])
    assert not log.get('figures_left')  # read where its chapter ends: nothing to say


def test_an_older_review_and_a_run_without_one_move_every_figure(tmp_path):
    got, log, figures, _ = reviewed(tmp_path, [story(), fig(3), fig(5)], {}, {}, old=True)
    assert figures == {} and [m['page'] for m in log['figure_moves']] == [3, 5] == [
        m['page'] for m in fix(tmp_path, [story(), fig(3), fig(5)])[1]['figure_moves']
    ]
    _, log, figures, _ = reviewed(tmp_path, [story(), TABLE], to(4), {'move_section': {'status': 'rejected'}}, old=True)
    assert (
        'shown' not in figures
        and not log.get('figure_moves')
        and log['figures_left'][0]['why'] == 'its move was rejected'
    )  # a rejection holds there too


def test_the_report_names_the_moves_the_review_kept_back(tmp_path):
    tree = [story(), TABLE, fig(5, 'Figure 2. A box.')]
    src = book(tmp_path / 'book.pdf', tree)
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    env = dict(os.environ, VERAPDF='off')

    def run(*args):
        r = subprocess.run(
            [sys.executable, os.path.join(PIPE, args[0]), *map(str, args[1:])],
            cwd=PIPE,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert r.returncode == 0, r.stderr[-3000:]

    w = R / 'workorder.json'
    w.write_text(
        json.dumps(
            {
                'source': {'file': 'book.pdf'},
                'figure_review': {'shown': [], 'refused': [{'pages': [3, 3], 'by': 'Kim', 'session': '002'}]},
            }
        )
    )
    run('audit.py', src, A)
    run('apply.py', src, w, R / 'book.pdf')
    run('verify.py', src, R / 'book.pdf')
    run('report.py', R, A, '--keep')
    said = [x for x in (R / 'review.md').read_text(encoding='utf-8').splitlines() if 'was left where it is read' in x]
    assert (
        len(said) == 2
        and 'on PDF 3 was left where it is read, after PDF 9: its move was rejected by Kim in Session 2' in said[0]
    )
    assert said[1].startswith('- Figure 2 on PDF 5 ') and said[1].endswith(
        'the review page did not list it, because another decision changed it'
    )


def test_only_the_review_page_says_what_was_reviewed():
    wo = {'figure_review': {'shown': []}}
    d = {
        'source': {'pages': 300},
        'elements': [],
        'figures': [],
        'headings': [],
        'styles': [],
        'ocr_words': [],
        'tables': [],
        'lists': [],
        'reading_order': ORDER,
    }
    assert wc.check(wo, d, set(), set()) and 'figure_review' not in wo


def test_a_choice_of_an_earlier_session_keeps_its_name():
    d = {'move_section': {'status': 'rejected', 'by': 'Pat'}}
    it = {'id': 'move_section', 'key': 'move_section', 'ai': {'pages': [3, 3], 'before_page': 4}}
    data = {'items': [it], 'session': {'start': d, 'set_in': {'move_section': '002'}}}
    (got,) = core.figure_review(data, {'move_section': {**d['move_section'], 'note': 'a plate'}}, [], 'Lee')['refused']
    assert (got['by'], got['session']) == ('Pat', '002')
