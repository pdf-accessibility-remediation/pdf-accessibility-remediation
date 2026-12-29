"""verify.py on a PDF with tags stored inside their parent, instead of as objects of their own: it reads them, says so, and never stops."""

import ast
import json
import os

import pikepdf
import pytest

from test_hyphens import PIPE, run
from test_table_kids import E, elems, make


def store_inline(path, names):
    """Rewrites the book so that the named tags stand inside their parents as plain dictionaries, the deepest first."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for name in names:
            par, at = next(
                (p, i)
                for p in elems(pdf.Root.StructTreeRoot)
                for i, k in enumerate(p.get('/K') or [])
                if isinstance(k, pikepdf.Dictionary) and k.get('/T') == name
            )
            kids = list(par.K)
            kids[at] = pikepdf.Dictionary(dict(kids[at].items()))
            par.K = pikepdf.Array(kids)
        pdf.save(path)


def verified(path):
    run('verify.py', path, path)
    return json.load(open(path + '.verify.json'))


@pytest.mark.parametrize(
    'names',
    [['inside'], ['inside', 'one'], ['row a'], ['cap']],
    ids=['a span', 'two levels', 'a table row', 'a caption'],
)
def test_a_tag_stored_inside_its_parent_does_not_stop_the_check(tmp_path, names):
    src = str(tmp_path / 'b.pdf')
    make(
        src,
        [
            E('P', 'one', E('Span', 'inside', at=(1, 100, 72))),
            E(
                'Table',
                'grid',
                E('Caption', 'cap', at=(1, 130, 72)),
                E('TR', 'row a', E('TD', 'cell', at=(1, 150, 72))),
            ),
            E('H2', 'last', at=(2, 100, 72)),
        ],
    )
    plain = verified(src)
    assert 'tags_stored_inline' not in plain['tree']
    store_inline(src, names)
    got = verified(src)
    assert got['tree']['tags_stored_inline'] == len(names)
    assert (
        got['tree']['types'] == plain['tree']['types']
        and got['tree']['mcids_in_tree'] == plain['tree']['mcids_in_tree']
    )
    assert got['tree']['content_mcids_not_in_tree'] == 0


def test_the_index_entry_of_such_a_tag_is_still_reported(tmp_path):
    """No index entry can lead to a tag without a number of its own, so the check must not call the index good."""
    src = str(tmp_path / 'b.pdf')
    make(src, [E('P', 'one', E('Span', 'inside', at=(1, 100, 72)))])
    store_inline(src, ['inside'])
    got = verified(src)
    assert got['tree']['parenttree_mismatched'] == 1 and got['index']['dangling'] == 1


def test_a_tag_tree_that_leads_back_to_itself_ends(tmp_path):
    """A damaged tree: a tag names the tag above it as its kid. The step that gives stored tags a number of their own must not walk it forever."""
    src = str(tmp_path / 'b.pdf')
    make(src, [E('P', 'one', E('Span', 'inside', at=(1, 100, 72))), E('P', 'two', at=(1, 130, 72))])
    with pikepdf.open(src) as pdf:
        above, below = (
            next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/T') == name)
            for name in ('one', 'inside')
        )
        kids = below.K if isinstance(below.K, pikepdf.Array) else [below.K]
        below.K = pikepdf.Array([*kids, above, pikepdf.Dictionary(S=pikepdf.Name.Span, K=pikepdf.Array([]))])
        assert numbered(pdf) == 1 and numbered(pdf) == 0


def numbered(pdf):
    """number_inline_tags() of verify.py, which is a script: only this function is taken from it."""
    tree = ast.parse(open(os.path.join(PIPE, 'verify.py'), encoding='utf-8').read())
    code = ast.Module(
        [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'number_inline_tags'], []
    )
    names = {'pikepdf': pikepdf}
    exec(compile(code, 'verify.py', 'exec'), names)
    return names['number_inline_tags'](pdf, pdf.Root.StructTreeRoot)
