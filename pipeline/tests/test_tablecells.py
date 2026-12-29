"""test_tablecells.py: what a table cell is made of (lib/tablecells.py, #82). The one rule apply.py's op_tables and audit.py's
table layout (fulltext.json) both use, so the review page's check and the executor agree. Synthetic tags; no PDF is read.

    python -m pytest tests/test_tablecells.py -q

What is tested: which cells count as empty (text, ActualText, Alt, a Figure or Formula below, a link), the spans, what decides
whether a row can leave its table, and that apply.py and audit.py each call this one rule and keep none of their own.
"""

import ast, re, pikepdf
import pipesrc
from lib import tablecells as T

N = pikepdf.Name


def el(style, kids=None, **kw):
    d = pikepdf.Dictionary(Type=N('/StructElem'), S=N('/' + style), **kw)
    if kids is not None:
        d['/K'] = pikepdf.Array(kids)
    return d


def kids(n):
    k = n.get('/K')
    return [] if k is None else (list(k) if isinstance(k, pikepdf.Array) else [k])


def style(n):
    return str(n.get('/S', '')).lstrip('/')


def empty(cell, text=''):
    return T.cell_empty(cell, lambda c: text, kids, style)


def test_a_cell_with_nothing_in_it_is_empty():
    assert empty(el('TD', [])) and empty(el('TD', [el('Span', [])])) and empty(el('TD'), '   ')


def test_text_actualtext_alt_a_figure_a_formula_or_a_link_make_a_cell_not_empty():
    assert not empty(el('TD', []), 'x')
    assert not empty(el('TD', [], ActualText=pikepdf.String('x')))
    assert not empty(el('TD', [], Alt=pikepdf.String('x')))
    assert not empty(el('TD', [el('Span', [el('Span', [], ActualText=pikepdf.String('x'))])]))  # deep in the cell
    assert not empty(el('TD', [el('Span', [el('Span', [], Alt=pikepdf.String('x'))])]))
    assert not empty(el('TD', [el('Figure', [])])) and not empty(el('TD', [el('Formula', [])]))
    assert not empty(el('TD', [pikepdf.Dictionary(Type=N('/OBJR'))]))


def test_the_role_map_is_used_for_figures_and_formulas():
    cell = el('TD', [el('Pic', [])])
    assert T.cell_empty(cell, lambda c: '', kids, lambda k: {'Pic': 'Figure'}.get(style(k), style(k))) is False
    assert empty(cell)  # without the mapping Pic is just a tag


def test_spans_default_to_one_and_bad_values_too():
    def cell(**attrs):
        return el('TD', [], A=pikepdf.Dictionary(O=N('/Table'), **attrs))

    assert (T.span(cell(ColSpan=3), '/ColSpan'), T.span(cell(RowSpan=2), '/RowSpan')) == (3, 2)
    assert T.span(el('TD', []), '/ColSpan') == 1 and T.span(cell(ColSpan=0), '/ColSpan') == 1
    assert T.span(cell(ColSpan=pikepdf.String('x')), '/ColSpan') == 1
    other = el(
        'TD',
        [],
        A=pikepdf.Array([pikepdf.Dictionary(O=N('/Layout'), ColSpan=9), pikepdf.Dictionary(O=N('/Table'), ColSpan=2)]),
    )
    assert T.span(other, '/ColSpan') == 2  # only the /Table attributes count


def test_row_facts():
    def facts(row, page=None):
        return T.row_facts(row, [c for c in kids(row) if style(c) in ('TD', 'TH')], kids, lambda c: page)

    bare = el('TR', [el('TD', [3]), el('TD', [])])  # a cell holding a bare MCID
    assert facts(bare, page=2) == {'other': False, 'link': False, 'nopage': False}
    assert facts(bare) == {'other': False, 'link': False, 'nopage': True}  # no page in the tag tree to read it on
    assert facts(el('TR', [el('TD', []), el('Span', [])]))['other']  # a row holding something besides cells
    assert facts(el('TR', [el('TD', [pikepdf.Dictionary(Type=N('/OBJR'))])]))['link']
    assert facts(el('TR', [el('TD', [pikepdf.Dictionary(Type=N('/MCR'), MCID=1)])]))[
        'nopage'
    ]  # content, no page to find it on
    assert not facts(el('TR', [el('TD', [pikepdf.Dictionary(Type=N('/MCR'), MCID=1, Pg=pikepdf.Dictionary())])]))[
        'nopage'
    ]  # has its own /Pg
    assert not facts(el('TR', [el('TD', [pikepdf.Dictionary(Type=N('/MCR'), MCID=1, Stm=pikepdf.Dictionary())])]))[
        'nopage'
    ]  # form text: apply.py's own check
    assert not facts(el('TR', [el('TD', [el('Span', [])])]))['nopage']  # no content of its own: nothing to lose


def test_apply_and_audit_use_this_rule_and_keep_none_of_their_own():
    for call in ('tablecells.cell_empty(', 'tablecells.row_facts('):
        assert pipesrc.holding(call, 'audit.py') == ['audit.py'], call
        steps = [name for name in pipesrc.holding(call, 'apply.py', 'lib') if name != 'lib/tablecells.py']
        assert len(steps) == 1, (call, steps)  # apply.py's table step, wherever it stands
    # the test itself lives only in lib/tablecells.py (unparse: one line for each statement, whatever the layout)
    own = [
        name
        for name, text in pipesrc.MODULES.items()
        if re.search(r'/ActualText.\s+in\s+k\b', text)
        and "'/ActualText' in k or '/Alt' in k" in ast.unparse(pipesrc.parsed(text))
    ]
    assert own == ['lib/tablecells.py']
