"""#177 (Executor: join words split by a space inside a line for screen readers): words a publisher draws with a marked
space inside them (a space glyph under spoken text U+00AD, often each piece in a text object of its own) get one Span
over their pieces with the joined word as spoken text (apply.py op_split_words, plan_split_word; verify.py's
split_words section). Tiny made-up pages (tests/hyphenpdf.py), no book content, veraPDF off."""
import os, sys, json
import pikepdf
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hyphenpdf  # noqa: E402
from test_hyphens import apply_verify, spans  # noqa: E402
from test_heading_spoken import lang_rows  # noqa: E402

SOFT = ['/Span <</ActualText <FEFF00AD>>> BDC', '( ) Tj', 'EMC']   # U+00AD in UTF-16, as publishers write it
SOFT_BACK = ['/Span <</ActualText <FEFF00AD>>> BDC', '[( ) 278] TJ', 'EMC']   # inside one text object: the next letter drawn over the space
JAPA = {'objects': [(0, ['(The Japa) Tj']), (45.87, SOFT), (45.87, ['(nese poets wrote.) Tj'])]}   # "Japa" ends at 45.87 pt
TAIL = ['NL', {'text': 'Plain words follow here.'}]


def check(log, ver, joined, words=None):
    sw, vs = log.get('split_words') or {}, ver.get('split_words') or {}
    assert sw.get('joined', 0) == joined and vs.get('joined', 0) == joined and vs.get('all_match', True), (sw, vs)
    if words is not None: assert vs.get('words') == words
    assert ver.get('spoken_text', {}).get('under_spoken_text', 0) == 0


def test_word_drawn_across_text_objects(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'a.pdf'), [JAPA] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    assert len(spans(out)[0][2]) == 3                   # "Japa", the marked space, "nese": one piece per text object
    check(log, ver, 1, words=1)


def test_several_marked_spaces_in_one_word(tmp_path):
    word = {'objects': [(0, ['(pre) Tj']), (15.9, SOFT), (15.9, ['(de) Tj']), (28.13, SOFT), (28.13, ['(ces) Tj']), (45.25, SOFT), (45.25, ['(sor here.) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'b.pdf'), [word] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['predecessor']
    check(log, ver, 1)


def test_marked_space_inside_one_text_object(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'c.pdf'), [{'raw': ['(World Chris) Tj', *SOFT_BACK, '(tian ity today.) Tj']}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Christian']
    check(log, ver, 1)


def test_marked_space_at_a_word_start_is_not_a_split_word(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'd.pdf'), [{'raw': ['(The ) Tj', *SOFT, '(family here.) Tj']}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and 'split_words' not in log


def test_word_across_two_runs(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'e.pdf'), [{'objects': [(0, ['(The Japa) Tj'])]}, {'objects': [(45.87, SOFT), (45.87, ['(nese poets.) Tj'])]}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    check(log, ver, 1)


def test_word_inside_a_form(tmp_path):
    src = hyphenpdf.build(str(tmp_path / 'f.pdf'), [JAPA] + TAIL, form=True)
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japanese']
    check(log, ver, 1)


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
    src = hyphenpdf.build(str(tmp_path / 'h.pdf'), [JAPA] + TAIL)
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_SPLITWORDS': 'off'})
    assert spans(out) == [] and 'split_words' not in log


def test_heading_spoken_text_takes_the_word_first(tmp_path):
    """A split word inside a corrected heading is the heading's group (#180), not a second Span."""
    src = hyphenpdf.build(str(tmp_path / 'i.pdf'), [dict(JAPA, parent='H')] + TAIL, parents={'H': {'S': 'H2', 'in': None}})
    with pikepdf.open(src) as pdf:
        h = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and str(o.get('/S')) == '/H2')
    out, log, ver = apply_verify(tmp_path, src, {'actual_text': [{'obj': f'{h.objgen[0]} {h.objgen[1]}', 'text': 'The Japanese poets wrote.'}]})
    assert [s[0] for s in spans(out)] == ['Japanese']
    assert log['spoken_text']['narrowed'] == 1 and dict(log['split_words']['refused']) == {"a heading's spoken text covers the word": 1}


def test_a_failing_split_word_does_not_cost_a_line_end_pair(tmp_path):
    """globalasias PDF 256: a split word and a line-end pair in one unit; the split word's cut is refused, so it is taken
    out first and the pair is still joined."""
    word = {'objects': [(0, ['(The Japa) Tj']), (45.87, SOFT), (45.87, ['(nese council inaugu-) Tj'])]}
    src = hyphenpdf.build(str(tmp_path / 'j.pdf'), [word, 'NL', {'text': 'rated a hall.'}] + TAIL)
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_TEST_PAIR_FAIL': 'Japanese'})
    assert [s[0] for s in spans(out)] == ['inaugurated']
    assert log['hyphens']['joined'] == 1 and log['split_words']['joined'] == 0 and sum(log['split_words']['refused'].values()) == 1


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
        for o in _objs(pdf, lambda o: str(o.get('/ActualText', '')) == 'Japanese'): o.ActualText = pikepdf.String('Japanes')
    def removed(pdf):
        for o in _objs(pdf, lambda o: str(o.get('/ActualText', '')) == 'Japanese'): del o['/ActualText']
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
                o.S = pikepdf.Name('/Caption'); break
        pdf.save(src)
    out, log, ver = apply_verify(tmp_path, src)
    assert log['split_words']['written'][0]['parent_type'] == 'P'
    assert ver['split_words']['all_match'] and ver['split_words']['mismatches'] == 0
