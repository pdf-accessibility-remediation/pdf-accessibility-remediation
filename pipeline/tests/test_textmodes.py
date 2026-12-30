"""Which marked text is drawn invisibly (lib/textmodes.py): the text mode is part of the graphics state, and a form begins with the one in force where it
is drawn. The hidden text of a scan gets no joined words, whichever stream sets its mode (lib/apply_spoken.py). Made-up pages only.

    python -m pytest tests/test_textmodes.py -q
"""

import pikepdf
import pytest

from lib import textmodes
from test_hyphens import apply_verify, spans
from test_noroomwords import page, space, words
from test_split_words import check


def hidden(content, **forms):
    """hidden_runs() of a page with these forms, each a (content, {name: form}) pair. Its streams go by their names, the page's own content by ''."""
    pdf = pikepdf.new()
    names = {None: ''}

    def made(name, spec):
        data, inner = spec
        form = pdf.make_indirect(pdf.make_stream(data, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form))
        form.Resources = resources(inner)
        names[form.objgen] = name
        return form

    def resources(specs):
        return pikepdf.Dictionary(
            XObject=pikepdf.Dictionary({f'/{name}': made(name, spec) for name, spec in specs.items()})
        )

    own = resources(forms)
    found = textmodes.hidden_runs(
        pikepdf.parse_content_stream(pdf.make_stream(content)), own, pikepdf.parse_content_stream
    )
    return {names[stream]: sorted(mcids) for stream, mcids in found.items() if mcids}


def run(mcid, mode=None, shows='(x) Tj'):
    return f'/P <</MCID {mcid}>> BDC BT {"" if mode is None else f"{mode} Tr "}{shows} ET EMC '.encode()


@pytest.mark.parametrize(
    'content, mcids',
    [
        (run(0) + run(1, 3) + run(2), [1, 2]),
        (run(0, 7) + run(1, 0) + run(2, 1), [0]),
        (b'q ' + run(0, 3) + b'Q ' + run(1), [0]),
        (b'3 Tr q 0 Tr ' + run(0) + b'Q ' + run(1), [1]),
        (b'q q 3 Tr Q ' + run(0) + b'Q ' + run(1), []),
        (b'Q 3 Tr ' + run(0), [0]),
        (run(0, 3, '[(x) 20 (y)] TJ') + run(1, 3, "(x) '") + run(2, 3, '0 0 (x) "'), [0, 1, 2]),
        (run(0, 3, ''), []),
        (b'/P <</MCID 0>> BDC /Span BMC BT 3 Tr (x) Tj ET EMC EMC ', [0]),
    ],
    ids=[
        'the mode stays',
        'only 3 and 7',
        'Q ends it',
        'Q brings it back',
        'saved twice',
        'a Q too many',
        'every way to show text',
        'no text',
        'a span without a number inside',
    ],
)
def test_the_mode_of_a_page(content, mcids):
    assert hidden(content) == ({'': mcids} if mcids else {})


@pytest.mark.parametrize('mode', [3, 7])
def test_a_form_begins_with_the_mode_of_its_page(mode):
    before = f'BT {mode} Tr ET '.encode()
    assert hidden(before + b'/A Do', A=(run(0) + run(1, 0), {})) == {'A': [0]}
    assert hidden(b'q ' + before + b'/A Do Q', A=(b'/B Do ', {'B': (run(0), {})})) == {'B': [0]}
    assert hidden(b'q ' + before + b'Q /A Do', A=(run(0), {})) == {}


def test_what_a_form_sets_ends_with_it():
    assert hidden(b'/A Do ' + run(5), A=(run(0, 3), {})) == {'A': [0]}


def test_a_form_that_is_drawn_both_ways_has_hidden_text():
    assert hidden(b'/A Do 3 Tr /A Do', A=(run(0), {})) == {'A': [0]}


def test_text_of_a_form_in_the_mark_around_it():
    assert hidden(b'/P <</MCID 4>> BDC 3 Tr /A Do EMC', A=(b'BT (x) Tj ET', {})) == {'': [4]}


def test_a_form_that_draws_itself_ends():
    pdf = pikepdf.new()
    form = pdf.make_indirect(pdf.make_stream(run(0) + b'/A Do', Subtype=pikepdf.Name.Form))
    form.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(A=form))
    content = pikepdf.parse_content_stream(pdf.make_stream(b'3 Tr /A Do'))
    assert textmodes.hidden_runs(content, form.Resources, pikepdf.parse_content_stream) == {
        None: set(),
        form.objgen: {0},
    }


def test_a_form_that_can_not_be_read_is_left_out():
    pdf = pikepdf.new()
    form = pdf.make_indirect(pdf.make_stream(b'', Subtype=pikepdf.Name.Form))
    content = pikepdf.parse_content_stream(pdf.make_stream(b'/A Do'))
    found = textmodes.hidden_runs(content, pikepdf.Dictionary(XObject=pikepdf.Dictionary(A=form)), lambda _form: None)
    assert found == {None: set()}


# ------------------------------------------------------------------ in a book
@pytest.mark.parametrize('form', [False, True], ids=['on the page', 'in a form'])
@pytest.mark.parametrize('mode, joined', [(3, 0), (7, 0), (0, 1), (1, 1)])
def test_no_word_is_joined_in_the_hidden_text_of_a_scan(tmp_path, mode, joined, form):
    src = page(tmp_path, words('The specifi', space(0), 'c poets.'), form=form)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        pdf.pages[0].contents_add(f'BT {mode} Tr ET\n'.encode(), prepend=True)
        pdf.save(src)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['specific'] * joined
    check(log, ver, joined)
