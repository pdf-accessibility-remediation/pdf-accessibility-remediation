"""The caption of a small picture that was hidden as decoration becomes a paragraph (lib/apply_captions.py): when it does, and everything that keeps it a
caption. Made-up books only.

    python -m pytest tests/test_decorative_captions.py -q
"""

import ast
import itertools
import json
import os

import pikepdf
from lib import plumb_fix  # noqa: F401  before pdfplumber opens a file
import pdfplumber
import pytest
from test_band_rules import apply
from test_hyphens import run

from lib import apply_captions
from lib.apply_captions import is_loose_caption

A, D, N, S = pikepdf.Array, pikepdf.Dictionary, pikepdf.Name, pikepdf.String
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORDS = "Reader's Roadmap: Where Are We?"
GROUP = ('Sect', [('Figure', 'icon'), ('Caption', WORDS)])


def tags_of(el):
    """A tag and every tag under it, in reading order."""
    yield el
    for kid in el.K if isinstance(el.get('/K'), A) else []:
        if isinstance(kid, D) and '/S' in kid:
            yield from tags_of(kid)


class Book:
    """A book of one text page for each list of tags. A tag is (its type, its content[, its own entries]); the content is text, "icon" (a small image),
    "drawing" (lines, no image) or a list of tags."""

    def __init__(self, path, *pages, roles=None):
        self.pdf, self.path = pikepdf.new(), str(path)
        self.names = []  # [(type, object number, its text)] of every tag, in reading order
        self.image = self.pdf.make_stream(bytes(range(192)), Type=N.XObject, Subtype=N.Image, Width=8, Height=8)
        self.image.ColorSpace, self.image.BitsPerComponent = N.DeviceRGB, 8
        self.font = self.pdf.make_indirect(
            D(Type=N.Font, Subtype=N.Type1, BaseFont=N.Helvetica, Encoding=N.WinAnsiEncoding)
        )
        self.tree = self.pdf.make_indirect(D(Type=N.StructTreeRoot))
        self.doc = self.pdf.make_indirect(D(Type=N.StructElem, S=N.Document, P=self.tree))
        kids, nums = [], []
        for number, tags in enumerate(pages):
            self.page = self.pdf.add_blank_page(page_size=(612, 792))
            self.page.obj.Resources = D(Font=D(F1=self.font), XObject=D(Im0=self.image))
            self.page.obj.StructParents = number
            self.ops, self.owners, self.y = [], [], 740
            for spec in [
                ('P', f'The boats of page {number + 1} came back late.'),
                *tags,
                ('P', 'The market was closed by then.'),
            ]:
                kids.append(self.tag(spec, self.doc))
            self.page.obj.Contents = self.pdf.make_stream('\n'.join(self.ops).encode('latin-1'))
            nums += [number, self.pdf.make_indirect(A(self.owners))]
        self.doc.K, self.tree.K = A(kids), A([self.doc])
        self.tree.ParentTree, self.tree.ParentTreeNextKey = D(Nums=A(nums)), len(pages)
        if roles:
            self.tree.RoleMap = D({f'/{style}': N(f'/{kind}') for style, kind in roles.items()})
        self.pdf.Root.StructTreeRoot, self.pdf.Root.MarkInfo = self.tree, D(Marked=True)
        self.pdf.Root.Lang, self.pdf.docinfo['/Title'] = S('en'), 'The Old Harbor'
        self.pdf.save(self.path)
        self.pdf.close()
        with pikepdf.open(self.path) as pdf:  # the tags have other object numbers there
            numbers = [
                f'{el.objgen[0]} {el.objgen[1]}' for el in tags_of(pdf.Root.StructTreeRoot.K[0]) if el.S != N.Document
            ]
        self.names = [(kind, name, content) for (kind, content), name in zip(self.names, numbers, strict=True)]

    def tag(self, spec, parent):
        kind, content, more = (*spec, {})[:3]
        el = self.pdf.make_indirect(D(Type=N.StructElem, S=N(f'/{kind}'), P=parent, Pg=self.page.obj))
        for key, value in more.items():
            el[f'/{key}'] = S(value)
        self.names.append((kind, content))
        if isinstance(content, list):
            el.K = A([self.tag(part, el) if isinstance(part, tuple) else self.mark(part, el) for part in content])
        else:
            el.K = A([self.mark(content, el)])
        return el

    def mark(self, content, el):
        mcid = len(self.owners)
        self.owners.append(el)
        self.y -= 24
        if content == 'icon':
            body = f'q 16 0 0 16 40 {self.y} cm /Im0 Do Q'
        elif content == 'drawing':
            body = f'q 40 {self.y} 16 16 re f Q'
        else:
            body = f'BT /F1 10 Tf 72 {self.y} Td ({content}) Tj ET'
        self.ops.append(f'/{str(el.S)[1:]} <</MCID {mcid}>> BDC\n{body}\nEMC')
        return mcid

    def of(self, kind):
        """The object numbers of every tag of this type."""
        return [name for type_, name, _content in self.names if type_ == kind]


def hide(*names):
    return [{'obj': name, 'type': 'Layout', 'label': 'signpost icon'} for name in names]


def done(tmp_path, monkeypatch, book, elements, name='out', **order):
    monkeypatch.setenv('APPLY_TREE_CHECK', '1')
    log, out = apply(tmp_path, book.path, [], monkeypatch, name=name, elements=elements, **order)
    assert not log['failed'], log['failed']
    return log, str(out)


def types(path):
    """{the text of a piece of marked content: the type of the tag it is in}."""
    out = {}
    with pikepdf.open(path) as pdf, pdfplumber.open(path) as book:
        texts = {}
        for page, chars in zip(pdf.pages, (page.chars for page in book.pages)):
            for char in chars:
                key = page.obj.objgen, char['mcid']
                texts[key] = texts.get(key, '') + char['text']
        for el in tags_of(pdf.Root.StructTreeRoot.K[0]):
            for kid in el.K if '/K' in el else []:
                if isinstance(kid, int) and (el.Pg.objgen, kid) in texts:
                    out[texts[el.Pg.objgen, kid]] = str(el.S)[1:]
    return out


def stays(tmp_path, monkeypatch, book, elements, words=WORDS, kind='Caption', **order):
    log, out = done(tmp_path, monkeypatch, book, elements, **order)
    assert types(out)[words] == kind and apply_captions.LOG not in log and apply_captions.LINE not in log['applied']
    return log, out


# ------------------------------------------------------------------ what is changed
def test_the_caption_of_a_hidden_icon_becomes_a_paragraph(tmp_path, monkeypatch):
    book = Book(tmp_path / 'b.pdf', [], [GROUP])
    (icon,), (caption,) = book.of('Figure'), book.of('Caption')
    log, out = done(tmp_path, monkeypatch, book, hide(icon))
    assert log[apply_captions.LOG] == [
        {'obj': caption, 'page': 2, 'figures': [icon], 'text': WORDS, 'label': 'signpost icon'}
    ]
    assert log['applied'][apply_captions.LINE] == 1 and types(out)[WORDS] == 'P'
    run('verify.py', book.path, out)
    ver = json.load(open(f'{out}.verify.json', encoding='utf-8'))
    assert (
        ver['structure']['captions_not_grouped'] == []
        and ver['pixel_pages_differing'] == []
        and ver['text_pages_changed'] == []
    )


def test_only_the_type_changes(tmp_path, monkeypatch):
    """The same run without the step: every tag has the same entries, content and place."""
    book = Book(tmp_path / 'b.pdf', [GROUP])
    _log, out = done(tmp_path, monkeypatch, book, hide(*book.of('Figure')))
    with monkeypatch.context() as patch:
        patch.setattr(apply_captions, 'demote_captions', lambda _run: None)
        _log, was = done(tmp_path, patch, book, hide(*book.of('Figure')), name='was')
    with pikepdf.open(was) as a, pikepdf.open(out) as b:
        assert len(a.objects) == len(b.objects)
        changed = [(x, y) for x, y in zip(a.objects, b.objects) if x.unparse(resolved=True) != y.unparse(resolved=True)]
        ((x, y),) = changed
        assert (str(x.S), str(y.S)) == ('/Caption', '/P')
        y.S = N.Caption
        assert x.unparse(resolved=True) == y.unparse(resolved=True)
        contents = [[page.Contents.read_bytes() for page in pdf.pages] for pdf in (a, b)]
        assert contents[0] == contents[1]


def test_several_groups_and_two_icons_of_one_caption(tmp_path, monkeypatch):
    two = ('Div', [('Figure', 'icon'), ('Caption', 'Both icons'), ('Figure', 'icon')])
    book = Book(tmp_path / 'b.pdf', [GROUP, two], [('Sect', [('Caption', 'After it'), ('Figure', 'icon')])])
    icons = book.of('Figure')
    log, out = done(tmp_path, monkeypatch, book, hide(*reversed(icons)))
    rows = [(row['page'], row['text'], row['figures']) for row in log[apply_captions.LOG]]
    assert rows == [(1, WORDS, icons[:1]), (1, 'Both icons', icons[1:3]), (2, 'After it', icons[3:])]
    assert {types(out)[words] for words in (WORDS, 'Both icons', 'After it')} == {'P'}


def test_a_second_run_changes_nothing_more(tmp_path, monkeypatch):
    book = Book(tmp_path / 'b.pdf', [GROUP])
    _log, out = done(tmp_path, monkeypatch, book, hide(*book.of('Figure')))
    book.path = out
    log, again = done(tmp_path, monkeypatch, book, [], name='again')
    assert apply_captions.LOG not in log and types(again) == types(out)


def test_two_runs_give_the_same_file(tmp_path, monkeypatch):
    book = Book(tmp_path / 'b.pdf', [GROUP])
    files = [done(tmp_path, monkeypatch, book, hide(*book.of('Figure')), name=name)[1] for name in ('one', 'two')]
    assert open(files[0], 'rb').read() == open(files[1], 'rb').read()


# ------------------------------------------------------------------ what stays a caption
def test_a_picture_that_is_kept_keeps_its_caption(tmp_path, monkeypatch):
    stays(tmp_path, monkeypatch, Book(tmp_path / 'b.pdf', [GROUP]), [])


def test_one_of_two_pictures_is_kept(tmp_path, monkeypatch):
    book = Book(tmp_path / 'b.pdf', [('Sect', [('Figure', 'icon'), ('Caption', WORDS), ('Figure', 'icon')])])
    stays(tmp_path, monkeypatch, book, hide(book.of('Figure')[0]))


def test_an_icon_between_two_captions(tmp_path, monkeypatch):
    book = Book(tmp_path / 'b.pdf', [('Sect', [('Caption', 'A ship'), ('Figure', 'icon'), ('Caption', WORDS)])])
    _log, out = stays(tmp_path, monkeypatch, book, hide(*book.of('Figure')))
    assert types(out)['A ship'] == 'Caption'


@pytest.mark.parametrize(
    'words',
    [
        'Figure 1. The harbor',
        'FIGURE 2.3',
        'Fig. 4 The pier',
        'Table 2: Boats',
        'Map 3',
        'Plate IV. The old pier',
        'Chart 5',
        'Photo 6',
        'Figure A-1 The bay',
        'Fig. No. 7',
    ],
)
def test_a_numbered_caption(tmp_path, monkeypatch, words):
    """Beside a hidden picture such a caption means that something else is wrong."""
    book = Book(tmp_path / 'b.pdf', [('Sect', [('Figure', 'icon'), ('Caption', words)])])
    stays(tmp_path, monkeypatch, book, hide(*book.of('Figure')), words)


@pytest.mark.parametrize(
    'words', ['Figures of speech', 'Map of the bay', 'Table manners', 'Photo by the author', '1 of 3']
)
def test_a_word_alone_is_no_number(words):
    assert not apply_captions.NUMBERED.match(words)


@pytest.mark.parametrize(
    'group',
    [
        ('Sect', [('Figure', 'icon'), ('Caption', WORDS), ('P', 'More of the text')]),
        ('Sect', [('Figure', 'icon'), ('P', 'More of the text'), ('Caption', WORDS)]),
        ('Sect', ['Loose words', ('Figure', 'icon'), ('Caption', WORDS)]),
        ('Sect', [('Figure', 'drawing'), ('Caption', WORDS)]),
        ('Sect', [('Figure', [('Figure', 'icon')]), ('Caption', WORDS)]),
        ('Table', [('TR', [('TD', [('Div', [('Figure', 'icon'), ('Caption', WORDS)])])])]),
        ('L', [('LI', [('LBody', [('Div', [('Figure', 'icon'), ('Caption', WORDS)])])])]),
        ('Figure', [('Figure', 'icon'), ('Caption', WORDS)]),
        ('P', [('Figure', 'icon'), ('Caption', WORDS)]),
        ('Sect', [('Figure', 'icon'), ('Caption', WORDS, {'ActualText': 'Where we are'})]),
        ('Sect', [('Figure', 'icon'), ('Caption', WORDS)], {'Alt': 'A signpost'}),
    ],
    ids=[
        'a paragraph after it',
        'a paragraph between',
        'text of the group',
        'a drawing',
        'a picture in a picture',
        'in a table',
        'in a list',
        'in a picture',
        'in a paragraph',
        'a spoken text',
        'alt text of the group',
    ],
)
def test_a_group_of_another_shape(tmp_path, monkeypatch, group):
    book = Book(tmp_path / 'b.pdf', [group])
    log, _out = done(tmp_path, monkeypatch, book, hide(book.of('Figure')[-1]))
    assert apply_captions.LOG not in log and apply_captions.LINE not in log['applied']


def test_right_under_the_document(tmp_path, monkeypatch):
    """virtual, Figure 330: the caption beside it stands among everything else of the book."""
    book = Book(tmp_path / 'b.pdf', [('Figure', 'icon'), ('Caption', WORDS)])
    stays(tmp_path, monkeypatch, book, hide(*book.of('Figure')))


def test_a_style_of_the_publisher(tmp_path, monkeypatch):
    """The caption's style leads to Caption by the role map of the file. Only this tag's own type changes, not what the style means."""
    legend = ('Sect', [('Figure', 'icon'), ('Legend', WORDS)])
    book = Book(tmp_path / 'b.pdf', [legend, ('Legend', 'Another legend')], roles={'Legend': 'Caption'})
    log, out = done(tmp_path, monkeypatch, book, hide(*book.of('Figure')))
    assert [row['obj'] for row in log[apply_captions.LOG]] == book.of('Legend')[:1]
    assert (types(out)[WORDS], types(out)['Another legend']) == ('P', 'Legend')
    with pikepdf.open(out) as pdf:
        assert pdf.Root.StructTreeRoot.RoleMap['/Legend'] == N.Caption


# ------------------------------------------------------------------ decisions and later steps
def test_a_caption_that_a_decision_made(tmp_path, monkeypatch):
    """northkorea: the work order made these captions of paragraphs. They were none in the input."""
    book = Book(tmp_path / 'b.pdf', [('Sect', [('Figure', 'icon'), ('P', WORDS)])])
    text = next(name for kind, name, content in book.names if content == WORDS)
    log, _out = done(tmp_path, monkeypatch, book, hide(*book.of('Figure')), retype=[{'obj': text, 'type': 'Caption'}])
    assert apply_captions.LOG not in log


def test_a_caption_that_a_decision_names(tmp_path, monkeypatch):
    book = Book(tmp_path / 'b.pdf', [GROUP])
    (caption,) = book.of('Caption')
    log, _out = done(
        tmp_path, monkeypatch, book, hide(*book.of('Figure')), retype=[{'obj': caption, 'type': 'Caption'}]
    )
    assert apply_captions.LOG not in log


def test_a_picture_that_could_not_be_hidden(tmp_path, monkeypatch):
    """Its number is of another tag, or its hiding was refused: the caption has its picture."""
    book = Book(tmp_path / 'b.pdf', [GROUP])
    log, _out = stays(tmp_path, monkeypatch, book, hide(book.of('Sect')[0]))
    assert log['rejected']


@pytest.mark.parametrize('lost', ['no record of it', 'it came back', 'only a part of it'])
def test_a_picture_that_is_not_gone_in_the_end(tmp_path, monkeypatch, lost):
    real = apply_captions.demote_captions

    def later(run_):
        (group,) = run_.CAPTION_GROUPS
        (icon,) = group.figures
        if lost == 'no record of it':
            run_.HIDDEN_RUNS.clear()
        elif lost == 'it came back':
            run_.owner[next(iter(group.figures[icon]))[::2]] = run_.DOC
            monkeypatch.setattr(apply_captions, 'reindex', lambda _run: None)
        else:
            group.figures[icon].add((1, None, 99))
        real(run_)

    monkeypatch.setattr(apply_captions, 'demote_captions', later)
    book = Book(tmp_path / 'b.pdf', [GROUP])
    monkeypatch.setenv('APPLY_TREE_CHECK', '0')
    log, _out = apply(tmp_path, book.path, [], monkeypatch, elements=hide(*book.of('Figure')))
    assert apply_captions.LOG not in log and apply_captions.LINE not in log['applied']


def test_a_tag_that_moved_into_the_group(tmp_path, monkeypatch):
    """A later step puts a picture, or anything else, beside the caption: it may be the caption of that."""
    from lib import apply_tree

    real = apply_captions.demote_captions

    def later(run_):
        (group,) = run_.CAPTION_GROUPS
        parent = run_.pdf.get_object(group.parent)
        first = apply_tree.kids(run_, run_.DOC)[0]
        apply_tree.detach(run_, first)
        apply_tree.set_kids(run_, parent, [first, *apply_tree.kids(run_, parent)])
        apply_tree.tree_set(run_, first, '/P', parent)
        real(run_)

    monkeypatch.setattr(apply_captions, 'demote_captions', later)
    book = Book(tmp_path / 'b.pdf', [GROUP])
    stays(tmp_path, monkeypatch, book, hide(*book.of('Figure')))


def test_a_caption_that_a_later_step_took_up_again_is_not_listed(tmp_path, monkeypatch):
    real = apply_captions.settle_captions

    def later(run_):
        for row in run_.log[apply_captions.LOG]:
            run_.pdf.get_object(tuple(map(int, row['obj'].split()))).S = N.Caption
        real(run_)

    monkeypatch.setattr(apply_captions, 'settle_captions', later)
    book = Book(tmp_path / 'b.pdf', [GROUP])
    stays(tmp_path, monkeypatch, book, hide(*book.of('Figure')))


# ------------------------------------------------------------------ the rule that verify.py counts by
def test_the_rule_is_the_one_of_verify():
    """verify.py's own condition, taken out of its source, gives the same answer for every type a caption can stand in and beside."""
    source = open(os.path.join(PIPE, 'verify.py'), encoding='utf-8').read()
    found = [
        node.test
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.If) and ast.unparse(node.body[0]).startswith('cap_loose.append')
    ]
    (rule,) = found
    if 'is_loose_caption' in ast.unparse(rule):
        return  # it asks this very function
    code = compile(ast.Expression(rule), 'verify.py', 'eval')
    kinds = ['Figure', 'Table', 'Formula', 'L', 'TOC', 'Sect', 'Div', 'P', 'Document', 'Caption', 'root']
    for parent, size in itertools.product(kinds, range(3)):
        for beside in itertools.combinations(kinds, size):
            siblings = ['Caption', *beside]
            assert is_loose_caption(parent, siblings) is eval(code, {'pt_': parent, 'sib': siblings}), (
                parent,
                siblings,
            )
