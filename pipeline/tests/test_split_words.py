"""#177 (Executor: join words split by a space inside a line for screen readers): words a publisher draws with a marked
space inside them (a space glyph under spoken text U+00AD, often each piece in a text object of its own) get one Span
over their pieces with the joined word as spoken text (apply.py op_split_words, plan_split_word; verify.py's
split_words section). Tiny made-up pages (tests/hyphenpdf.py), no book content, veraPDF off."""

import os, sys, json
import pikepdf
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hyphenpdf  # noqa: E402
from lib import langboxes  # noqa: E402
from test_hyphens import apply_verify, spans  # noqa: E402
from test_heading_spoken import lang_rows  # noqa: E402

SOFT = ['/Span <</ActualText <FEFF00AD>>> BDC', '( ) Tj', 'EMC']  # U+00AD in UTF-16, as publishers write it
SOFT_BACK = [
    '/Span <</ActualText <FEFF00AD>>> BDC',
    '[( ) 278] TJ',
    'EMC',
]  # inside one text object: the next letter drawn over the space
JAPA = {
    'objects': [(0, ['(The Japa) Tj']), (45.87, SOFT), (45.87, ['(nese poets wrote.) Tj'])]
}  # "Japa" ends at 45.87 pt
TAIL = ['NL', {'text': 'Plain words follow here.'}]


def check(log, ver, joined, words=None):
    sw, vs = log.get('split_words') or {}, ver.get('split_words') or {}
    assert sw.get('joined', 0) == joined and vs.get('joined', 0) == joined and vs.get('all_match', True), (sw, vs)
    if words is not None:
        assert vs.get('words') == words
    assert ver.get('spoken_text', {}).get('under_spoken_text', 0) == 0


def test_word_drawn_across_text_objects(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [JAPA] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    assert len(spans(out)[0][2]) == 3  # "Japa", the marked space, "nese": one piece per text object
    check(log, ver, 1, words=1)


def test_several_marked_spaces_in_one_word(tmp_path):
    word = {
        'objects': [
            (0, ['(pre) Tj']),
            (15.9, SOFT),
            (15.9, ['(de) Tj']),
            (28.13, SOFT),
            (28.13, ['(ces) Tj']),
            (45.25, SOFT),
            (45.25, ['(sor here.) Tj']),
        ]
    }
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), [word] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['predecessor']
    check(log, ver, 1)


def test_marked_space_inside_one_text_object(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'c.pdf'), [{'raw': ['(World Chris) Tj', *SOFT_BACK, '(tian ity today.) Tj']}] + TAIL
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Christian']
    check(log, ver, 1)


def test_marked_space_at_a_word_start_is_not_a_split_word(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'd.pdf'), [{'raw': ['(The ) Tj', *SOFT, '(family here.) Tj']}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and 'split_words' not in log


def test_word_across_two_runs(tmp_path):
    src = hyphenpdf.build(
        str(tmp_path / 'e.pdf'),
        [{'objects': [(0, ['(The Japa) Tj'])]}, {'objects': [(45.87, SOFT), (45.87, ['(nese poets.) Tj'])]}] + TAIL,
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    check(log, ver, 1)


def test_word_inside_a_form(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'f.pdf'), [JAPA] + TAIL, form=True)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    check(log, ver, 1)


def in_a_link(tmp_path, alt):
    """JAPA in a tag inside a link with this alt text."""
    src = hyphenpdf.build(
        str(tmp_path / 'l.pdf'),
        [{**JAPA, 'parent': 'T'}] + TAIL,
        parents={'L': {'S': 'Link', 'in': None}, 'T': {'S': 'P', 'in': 'L'}},
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        doc = pdf.Root.StructTreeRoot.K
        doc = doc[0] if isinstance(doc, pikepdf.Array) else doc
        ln = next(k for k in doc.K if k.S == '/Link')
        if alt is not None:
            ln.Alt = pikepdf.String(alt)
        pdf.save(src)
    return src


def link_alt(path):
    with pikepdf.open(path) as pdf:
        return [
            str(o.get('/Alt', '')) for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Link'
        ]


@pytest.mark.parametrize(
    'alt,joined,left',
    [('link object', 1, None), ('1\0', 1, None), ('The poets, page 7', 0, 'spoken_owner'), (None, 1, None)],
)
def test_a_link_whose_words_are_read_has_them_joined(tmp_path, alt, joined, left):
    """304r: the alt text goes at the end of the run, so the words are read, as in a link without one. Any other alt text hides them."""
    out, log, ver = apply_verify(tmp_path, in_a_link(tmp_path, alt))
    check(log, ver, joined, words=1)
    assert (
        [s[0] for s in spans(out)] == ['Japanese'] * joined
        and link_alt(out) == ['' if joined or alt is None else alt]
        and (log['split_words'].get('left') or {}) == ({left: 1} if left else {})
    )


@pytest.mark.parametrize(
    'parents',
    [{'L': {'S': 'Link', 'in': 'P0'}}, {'L': {'S': 'Link', 'in': 'P0'}, 'T': {'S': 'Span', 'in': 'L'}}],
    ids=['the link', 'a tag inside it'],
)
@pytest.mark.parametrize(
    'alt,joined,left',
    [('link object', 1, None), ('1\0', 1, None), ('The hall, page 7', 0, 'spoken_owner'), (None, 0, 'link')],
)
def test_a_link_whose_alt_text_goes_has_its_line_end_words_joined(tmp_path, parents, alt, joined, left):
    """The same for a word broken at a line's end: with the alt text gone, a reader would say it in two pieces."""
    at = 'T' if 'T' in parents else 'L'
    src = hyphenpdf.build(
        str(tmp_path / 'e.pdf'),
        [{'text': 'See the inaugu-', 'parent': at}, 'NL', {'text': 'rated hall.', 'parent': at}],
        parents=parents,
    )
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        ln = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Link')
        if alt is not None:
            ln.Alt = pikepdf.String(alt)
        pdf.save(src)
    out, log, ver = apply_verify(tmp_path, src)
    assert (
        [s[0] for s in spans(out)] == ['inaugurated'] * joined
        and link_alt(out) == ['' if joined or alt is None else alt]
        and (log['hyphens'].get('left') or {}) == ({left: 1} if left else {})
    )
    assert ver['hyphens']['joined'] == joined and not ver['hyphens'].get('problems'), ver['hyphens']


@pytest.mark.parametrize('alt,tagged', [('link object', True), ('1\0', True), ('The poets, page 7', False)])
def test_a_foreign_word_in_such_a_link_gets_its_language(tmp_path, alt, tagged):
    src = in_a_link(tmp_path, alt)
    out, log, ver = apply_verify(tmp_path, src, {'language_parts': lang_rows([[1, 0, 14, 18, 0]], 'poets')})
    with pikepdf.open(out) as pdf:
        langs = [
            str(o.Lang)
            for o in pdf.objects
            if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Span' and '/Lang' in o
        ]
    assert langs == ['ja-Latn'] * tagged and (langboxes.untaggable_runs(src) == {}) is tagged


def test_word_tagged_whole_by_the_language_step_keeps_its_language(tmp_path):
    """Case A: a word that is its own run, tagged whole with a language: the joined word's Span carries the language."""
    word = {'objects': [(0, ['(Koki) Tj']), (21.4, SOFT), (21.4, ['(nshu) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'g.pdf'), [{'text': 'The '}, word, {'text': ' poems.'}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src, {'language_parts': lang_rows([[1, 1, 0, 8, 0]], 'Kokinshu')})
    sp = [s for s in spans(out) if s[0] == 'Kokinshu']
    assert sp and sp[0][1] == 'ja-Latn'
    check(log, ver, 1)
    assert ver['language']['all_match']


def test_switch_off(tmp_path):
    """The listen's control file: nothing joined, and the entry says only that the step was off (review.md's line)."""
    src = hyphenpdf.build(str(tmp_path / 'h.pdf'), [JAPA] + TAIL)
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_SPLITWORDS': 'off'})
    assert spans(out) == [] and log['split_words'] == {'off': True} and ver['split_words']['off']


def test_heading_spoken_text_takes_the_word_first(tmp_path):
    """A split word inside a corrected heading is the heading's group (#180), not a second Span."""
    src = hyphenpdf.build(
        str(tmp_path / 'i.pdf'), [dict(JAPA, parent='H')] + TAIL, parents={'H': {'S': 'H2', 'in': None}}
    )
    with pikepdf.open(src) as pdf:
        h = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/H2')
    out, log, ver = apply_verify(
        tmp_path, src, {'actual_text': [{'obj': f'{h.objgen[0]} {h.objgen[1]}', 'text': 'The Japanese poets wrote.'}]}
    )
    assert [s[0] for s in spans(out)] == ['Japanese']
    assert log['spoken_text']['narrowed'] == 1 and dict(log['split_words']['refused']) == {
        "a heading's spoken text covers the word": 1
    }


def test_a_failing_split_word_does_not_cost_a_line_end_pair(tmp_path):
    """globalasias PDF 256: a split word and a line-end pair in one unit; the split word's cut is refused, so it is taken
    out first and the pair is still joined."""
    word = {'objects': [(0, ['(The Japa) Tj']), (45.87, SOFT), (45.87, ['(nese council inaugu-) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'j.pdf'), [word, 'NL', {'text': 'rated a hall.'}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_TEST_PAIR_FAIL': 'Japanese'})
    assert [s[0] for s in spans(out)] == ['inaugurated']
    assert (
        log['hyphens']['joined'] == 1
        and log['split_words']['joined'] == 0
        and sum(log['split_words']['refused'].values()) == 1
    )


def test_a_marked_space_between_two_words_is_not_joined(tmp_path):
    """Review 04 M4: a marked space whose letters sit a real gap apart ("Poems of" | "the court.", 2.5 pt at 11 pt), or on
    another line, separates two words: not joined."""
    gap = {'objects': [(0, ['(Poems of) Tj']), (45.85, SOFT), (48.35, ['(the court.) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'k.pdf'), [gap] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and 'split_words' not in log


def test_a_failing_line_end_pair_does_not_cost_the_split_word_beside_it(tmp_path):
    """Review 04 M5: a run holding a split word ("Japa|nese") and a line-end pair whose second half is drawn across two
    text objects (its own cut is refused): the pair alone is taken out, the split word is joined."""
    line1 = {'objects': [(0, ['(The Japa) Tj']), (45.87, SOFT), (45.87, ['(nese poets were conti-) Tj'])]}
    line2 = {'objects': [(0, ['(nu) Tj']), (11.12, ['(ing their work here.) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'm5.pdf'), [line1, 'NL', line2] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    assert log['split_words']['joined'] == 1 and log['hyphens']['joined'] == 0


def test_verify_catches_a_tampered_split_word(tmp_path):
    """Review 04 M6: a split word's Span changed or stripped of its spoken text fails verify's split_words check."""
    from test_heading_spoken import _tampered, _objs

    src = hyphenpdf.build(str(tmp_path / 't.pdf'), [JAPA] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)

    def other(pdf):
        for o in _objs(pdf, lambda o: str(o.get('/ActualText', '')) == 'Japanese'):
            o.ActualText = pikepdf.String('Japanes')

    def removed(pdf):
        for o in _objs(pdf, lambda o: str(o.get('/ActualText', '')) == 'Japanese'):
            del o['/ActualText']

    for name, fn in (('other', other), ('removed', removed)):
        v = _tampered(tmp_path, src, out, name, fn)['split_words']
        assert v['mismatches'] == 1 and not v['all_match'], (name, v)


def test_split_word_in_remapped_standard_tag_matches_verify(tmp_path):
    """sands PDF 148: fix_standard_remaps (7.1-7, Caption → P) runs after fix_language_parts; it updates parent_type on
    split_words/hyphens/spoken_text written records too, so verify finds the Span under its retyped parent."""
    src = hyphenpdf.build(str(tmp_path / 'rm.pdf'), [JAPA] + TAIL)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        st = pdf.Root.StructTreeRoot
        st.RoleMap = pikepdf.Dictionary({'/Caption': pikepdf.Name('/P')})
        for o in pdf.objects:
            if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/P':
                o.S = pikepdf.Name('/Caption')
                break
        pdf.save(src)
    out, log, ver = apply_verify(tmp_path, src)
    assert log['split_words']['written'][0]['parent_type'] == 'P'
    assert ver['split_words']['all_match'] and ver['split_words']['mismatches'] == 0


# ------------------------------------------------------------------ hyphenated compounds and the count by pattern
def width(t):
    """Helvetica 11 pt width of t in points (where hyphenpdf's next text object starts)."""
    from pdfminer.fontmetrics import FONT_METRICS

    return round(sum(FONT_METRICS['Helvetica'][1][c] for c in t) * 11 / 1000, 2)


def test_hyphen_compound_across_text_objects(tmp_path):
    """teika PDF 16: "thirty- one" (a marked space after the hyphen, each piece in a text object of its own) is read
    "thirty-one", its hyphen kept: only the spacing differs from print (sponsor rule 1)."""
    x = width('The thirty-')
    word = {'objects': [(0, ['(The thirty-) Tj']), (x, SOFT), (x, ['(one poems.) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'hc.pdf'), [word] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['thirty-one']
    check(log, ver, 1, words=1)
    assert log['split_words']['found_compounds'] == 1 and ver['split_words']['compounds'] == 1
    assert log['split_words']['marks'] == {'after_hyphen': 1}


def test_several_hyphens_in_one_compound(tmp_path):
    """migrant: "boom- and- bust" is one word with two marked spaces, one Span."""
    src = hyphenpdf.build(
        str(tmp_path / 'hb.pdf'),
        [{'raw': ['(A boom-) Tj', *SOFT_BACK, '(and-) Tj', *SOFT_BACK, '(bust cycle.) Tj']}] + TAIL,
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['boom-and-bust']
    check(log, ver, 1, words=1)
    assert ver['split_words']['compounds'] == 1


def test_digit_before_hyphen(tmp_path):
    """migrant: "200- mile" is read "200-mile"."""
    src = hyphenpdf.build(str(tmp_path / 'hd.pdf'), [{'raw': ['(A 200-) Tj', *SOFT_BACK, '(mile zone.) Tj']}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['200-mile']
    check(log, ver, 1)


def test_separator_hyphen_is_not_joined(tmp_path):
    """migrant: "study - finds" (a space before the hyphen) is a separator between words, not a compound."""
    src = hyphenpdf.build(
        str(tmp_path / 'hs.pdf'), [{'raw': ['(A study -) Tj', *SOFT_BACK, '(finds more.) Tj']}] + TAIL
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and 'split_words' not in log


def test_marks_counted_by_pattern(tmp_path):
    """The checklist's count of each pattern: every marked space on the page is counted by what sits either side, the
    joined ones and the ones between words; a marked space after a line-end hyphen is left to the line-end step."""
    page = [
        {
            'raw': [
                '(The Japa) Tj',
                *SOFT_BACK,
                '(nese and the ) Tj',
                *SOFT,
                '(thirty-) Tj',
                *SOFT_BACK,
                '(one poems on large-) Tj',
                *SOFT,
            ]
        },
        'NL',
        {'text': 'scale screens.'},
    ] + TAIL
    src = hyphenpdf.build(str(tmp_path / 'hm.pdf'), page)
    out, log, ver = apply_verify(tmp_path, src)
    assert sorted(r['spoken'] for r in log['split_words']['written']) == ['Japanese', 'thirty-one']
    assert log['split_words']['marks'] == {
        'inside_word': 1,
        'after_hyphen': 1,
        'beside_space': 1,
        'after_line_end_hyphen': 1,
    }
    assert ver['split_words']['marks'] == log['split_words']['marks'] and ver['split_words']['compounds'] == 1


def test_verify_catches_a_tampered_compound(tmp_path):
    """A compound's Span whose spoken text drops the hyphen ("thirtyone") changes a word: verify's check fails it."""
    from test_heading_spoken import _tampered, _objs

    src = hyphenpdf.build(
        str(tmp_path / 'ht.pdf'), [{'raw': ['(The thirty-) Tj', *SOFT_BACK, '(one poems.) Tj']}] + TAIL
    )
    out, log, ver = apply_verify(tmp_path, src)

    def dropped(pdf):
        for o in _objs(pdf, lambda o: str(o.get('/ActualText', '')) == 'thirty-one'):
            o.ActualText = pikepdf.String('thirtyone')

    v = _tampered(tmp_path, src, out, 'dropped', dropped)['split_words']
    assert v['mismatches'] == 1 and not v['all_match'] and v['compounds'] == 0, v


# ------------------------------------------------------------------ a word never crosses a line (teika PDF 11, the final listen)
def test_word_at_a_paragraph_end_is_not_glued_to_the_next_line(tmp_path):
    """teika PDF 11: "and Lit er a ture." ends a paragraph and "At Montana …" starts the next, with no space character
    between the lines. The finder read "Lit er a ture.At" as one word, found its pieces under two tags and left it as
    printed, and NVDA read it in pieces. The word stops at the line change and is joined."""
    word = {'raw': ['(and Lit) Tj', *SOFT_BACK, '(er) Tj', *SOFT_BACK, '(a) Tj', *SOFT_BACK, '(ture.) Tj']}
    src = hyphenpdf.build(
        str(tmp_path / 'pe.pdf'),
        [word, 'NL', {'text': 'At Montana State.', 'parent': 'P1'}] + TAIL,
        parents={'P1': {'S': 'P', 'in': None}},
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Literature.']
    check(log, ver, 1, words=1)


def test_word_at_a_line_end_inside_one_paragraph_is_not_glued_to_the_next_line(tmp_path):
    """The same lines under one tag: the next line's first word is not taken into the joined word ("Literature.At")."""
    word = {'raw': ['(and Lit) Tj', *SOFT_BACK, '(er) Tj', *SOFT_BACK, '(a) Tj', *SOFT_BACK, '(ture.) Tj']}
    src = hyphenpdf.build(str(tmp_path / 'pl.pdf'), [word, 'NL', {'text': 'At Montana State.'}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Literature.']
    check(log, ver, 1, words=1)


# ------------------------------------------------------------------ room after a first letter: a justified space, or a word of one letter
# 0.06 of the type size after every letter; a space drawn back by 398 takes no room there
TRACKED = ['0.66 Tc'], ['0 Tc']


@pytest.mark.parametrize(
    'raw, joined, left',
    [
        (['[(We saw a) -278 (cat, a) -278 (dog and a) -278 (specifi ) 278 (c bird.)] TJ'], [], 'specifi c'),
        (['[(We saw a) -4000 (cat, a) -4000 (dog and a) -278 (specifi ) 278 (c bird.)] TJ'], [], 'specifi c'),
        ([*TRACKED[0], '[(The poets wrote specifi ) 398 (c) -80 (Other words here.)] TJ', *TRACKED[1]], ['specifi c'], None),
        ([*TRACKED[0], '[(The poets wrote a) -80 (specifi ) 398 (c words here.)] TJ', *TRACKED[1]], [], 'specifi c'),
        # "by," and "my." with the comma and the full stop kerned back by 0.07
        (
            [*TRACKED[0], '[(The by) 70 (, my) 70 (. vitamin C) -80 (specifi ) 398 (c words here.)] TJ', *TRACKED[1]],
            [],
            'specifi c',
        ),
        ([*TRACKED[0], '[(The by) 40 (, my) 40 (. t) -80 (specifi ) 398 (c words here.)] TJ', *TRACKED[1]], [], 'specifi c'),
        # the rooms of translation PDF 19
        (
            ['[(The A) -173 (ndes c) -155 (ame s) -157 (o near w) -179 (ith E) -159 (n ) 278 (glish, here.)] TJ'],
            ['En glish,'],
            None,
        ),
    ],
    ids=[
        'a cat, a dog', 'four times the type size', 'letter-spaced', 'letter-spaced, a before it', 'letter-spaced and kerned, C before it',
        'letter-spaced and kerned, t before it', 'a justified line',
    ],
)  # fmt: skip
def test_a_word_of_one_letter_is_not_joined_to_the_next_word(tmp_path, raw, joined, left):
    """No space character stands after the letter. Only a line that proves that its justified spaces are drawn there makes it a first letter."""
    src = hyphenpdf.build(str(tmp_path / 'fl.pdf'), [{'raw': raw}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    split = log['split_words']
    assert [rec['text'] for rec in split['written']] == joined
    assert [s[0] for s in spans(out)] == [text.replace(' ', '') for text in joined]
    assert (split.get('left') or {}) == ({'letter_spacing': 1} if left else {})
    assert [row['word'] for row in split['left_examples']] == ([left] if left else [])
    check(log, ver, len(joined), words=len(joined))


def test_a_space_at_the_run_edge_stays_in_the_spoken_text(tmp_path):
    """teika PDF 11's running head: the folio "x" in its own run, then the run " Acknowl edgments", which starts with a space.
    The joined word's Span takes in the whole run, so its spoken text keeps that space (" Acknowledgments"): without it
    a screen reader reads "xAcknowledgments". Likewise a space at the run's end."""
    src = hyphenpdf.build(
        str(tmp_path / 'ed.pdf'), [{'text': 'x'}, {'raw': ['( Acknowl) Tj', *SOFT_BACK, '(edgments) Tj']}] + TAIL
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == [' Acknowledgments']
    check(log, ver, 1)
    src = hyphenpdf.build(
        str(tmp_path / 'et.pdf'), [{'raw': ['(Japa) Tj', *SOFT_BACK, '(nese ) Tj']}, {'text': 'poets wrote.'}] + TAIL
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese ']
    check(log, ver, 1)
