"""test_ocr_word_pieces.py: words an OCR layer draws in several pieces, each in its own marked content (#224). A person's correction of a
page and the AI's reading of a word both reach every piece, and a place that can't be followed is said.

    python -m pytest tests/test_ocr_word_pieces.py -q

Synthetic pages (test_cjk_page_readings.cjk_layer with its words cut up), through the real apply.py and verify.py; nothing is sent.
What is tested: lib/opwords on characters and operators; a corrected page in pieces, read back whole; every piece of a changed word in a
span; words side by side with no space character; a correction of spacing alone; a font that is rewritten in place; the AI's readings at
each place, with possessives, note numbers, run-together words, hidden text and text that can't be followed; the language step's words;
review.md, "What Needs a Person" and the word's card.
"""

import json, os, random, re, sys
import pikepdf, pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
sys.path.insert(0, PIPE)
sys.path.insert(0, HERE)
from lib import ocrfix, ocrwords, opwords, pagereads, topics  # noqa: E402
from test_cjk_page_readings import cjk_layer  # noqa: E402
from test_ocr_corrections import bfrange_layer, corrected, form_ops, run, run_texts, tree, word  # noqa: E402


# ------------------------------------------------------------------ the layer
def layer(path, lines, rewritable=False, visible=False):
    """cjk_layer's page, its words given as "nib|bii|na" (each piece its own operator in its own marked content, side by side) and "of~" (no
    space character after it, only the gap). rewritable: a font apply.py writes into (_ocr_font_map), else words go into the hidden font
    (lib/hidfont). visible: the page draws the text, so a changed word gets spoken text instead."""
    flat = [[p for w in line for p in w.strip('~').split('|')] for line in lines]
    (cjk_layer if rewritable else bfrange_layer)(path, lines=flat, spaced=True)
    ends = [e for line in lines for w in line for e in [''] * w.count('|') + ['~' if w.endswith('~') else ' ']]
    n = iter(ends)

    def cut(m):
        e = next(n)
        return (
            m.group(0) if e == ' ' else f'<{m.group(1)[:-4]}> Tj EMC {int(m.group(2)) - (0 if e else 11)} 0 Td'
        )  # the last code is the space

    with pikepdf.open(path, allow_overwriting_input=True) as p:
        xo = next(x for x in p.pages[0].Resources.XObject.values() if x.get('/Subtype') == '/Form')
        body = re.sub(r'<([0-9A-F]+)> Tj EMC (\d+) 0 Td', cut, xo.read_bytes().decode('latin-1'))
        xo.write((body.replace('3 Tr', '0 Tr') if visible else body).encode('latin-1'))
        p.save(path)
    return path


def heard(path):
    """The page as a reader gives it: each run's ActualText, or its own text (once, however many operators draw it). Two neighbours in spans
    are one word unless one has a space."""
    ops, own, out, mcid, act, k = form_ops(path)[0], run_texts(path), [], None, None, 0
    acts = form_ops(path)[1]
    for op, args in ops:
        if op == 'BDC' and 'MCID' in args[1]:
            mcid = int(re.search(r'MCID["\']?: (\d+)', args[1]).group(1))
            act = None
        elif op == 'BDC':
            act = acts[k]
            k += 1
        elif op == 'Tj':
            out.append(act if act is not None else own.pop(mcid, ''))
    return ''.join(out)


LINES_P = [['The', 'qn|ick', 'bro|wn', 'fox'], ['ju|mpd', 'over', 'the', 'la|zy', 'dog.']]
FIXED_P = 'The quick brown fox\njumped over the lazy dog.'


def pieces_run(tmp_path, text, lines=LINES_P, rewritable=False, visible=False, **k):
    layer(str(tmp_path / 'src.pdf'), lines, rewritable, visible)
    return corrected(tmp_path, text=text, **k)


def read_by(path):
    """The page's words as Chrome's engine and pdfplumber give them."""
    import pypdfium2, pdfplumber
    from lib import plumb_fix  # noqa: F401

    pd = pypdfium2.PdfDocument(path)
    a = pd[0].get_textpage().get_text_range().split()
    pd.close()
    with pdfplumber.open(path) as p:
        return a, [w['text'] for w in p.pages[0].extract_words(use_text_flow=True)]


def unharmed(v):
    assert (
        v['pixel_pages_differing'] == []
        and v['text_pages_changed'] == []
        and v['untagged_chars'] == 0
        and v['index']['dangling'] == 0
        and not v.get('ocr_words_joined_or_split')
    )
    assert not any(n for k, n in v['tree'].items() if k not in ('root_children', 'types', 'mcids_in_tree'))


# ------------------------------------------------------------------ lib/opwords
def chars(*runs):
    return [dict(c, mcid=m, mcs='s') for m, t, x in runs for c in word(t, x, 100)]


def test_a_words_letters_are_followed_to_their_operators():
    cs = chars((0, 'nib', 10), (1, 'bii', 28), (2, 'na', 46), (3, 'na', 100))
    ops = [('s', 0, 'nib'), ('s', 1, 'bii'), ('s', 2, 'na '), ('s', 3, 'na')]
    at, bad = opwords.places(cs, ops)
    assert bad == []
    p = opwords.pieces(cs[:8], at)
    assert ''.join(ch for ch, *_ in p) == 'nibbiina' and opwords.runs(p) == [(0, 0, 3), (1, 0, 3), (2, 0, 2)]
    assert opwords.runs(opwords.pieces(cs[8:], at)) == [(3, 0, 2)] and opwords.runs(p[2:5]) == [(0, 2, 3), (1, 0, 2)]
    at, bad = opwords.places(
        chars((0, 'nibbana', 10)), [('s', 0, 'nib'), ('s', 0, 'bana')]
    )  # two operators in one marked run
    assert bad == [] and sorted({k for ps in at.values() for k, _ in ps}) == [0, 1]


def test_a_ligature_is_one_character_and_two_letters():
    cs = chars((0, 'of', 10)) + [dict(word('x', 22, 100)[0], text='fi', mcid=1, mcs='s')] + chars((2, 'ce', 28))
    at, bad = opwords.places(cs, [('s', 0, 'of'), ('s', 1, 'fi'), ('s', 2, 'ce')])
    assert (
        bad == []
        and ''.join(ch for ch, *_ in opwords.pieces(cs, at)) == 'office'
        and opwords.runs(opwords.pieces(cs, at)) == [(0, 0, 2), (1, 0, 2), (2, 0, 2)]
    )


def test_a_run_whose_letters_differ_gives_no_place():
    cs = chars((0, 'nib', 10), (1, 'bana', 28))
    at, bad = opwords.places(cs, [('s', 0, 'nib'), ('s', 1, 'bona')])
    assert bad == [('s', 1)] and opwords.pieces(cs, at) is None and opwords.pieces(cs[:3], at)


def test_the_new_spelling_is_shared_over_the_pieces():
    S = opwords.share_out
    assert (
        S(['nib', 'bii', 'na'], 'nibbāna') == ['nib', 'bā', 'na']
        and S(['qn', 'ick'], 'quick') == ['qu', 'ick']
        and S(['whole'], 'x') == ['x']
    )
    assert S(['a', 'b', 'c'], 'xy') is None  # fewer letters than pieces
    rnd = random.Random(224)
    for _ in range(2000):
        parts = [''.join(rnd.choice('abcde') for _ in range(rnd.randint(1, 4))) for _ in range(rnd.randint(1, 5))]
        new = ''.join(rnd.choice('abcdefā') for _ in range(rnd.randint(1, 14)))
        got = S(parts, new)
        assert got is None and len(new) < len(parts) or (''.join(got) == new and len(got) == len(parts) and all(got)), (
            parts,
            new,
            got,
        )


def test_the_editors_words_and_their_characters_agree():
    cols = word('ab', 10, 100) + word('cd', 10, 120) + word('ef', 300, 100) + word('gh', 300, 120)
    for cs in (cols, word('The', 10, 100) + word('fox', 40, 100), []):
        assert [''.join(c['text'] for c in w) for w in ocrfix.flow_words(cs)] == ocrfix.flow(cs).split()


# ------------------------------------------------------------------ a person's correction
def test_a_correction_reaches_words_drawn_in_pieces(tmp_path):
    src, out, log, v = pieces_run(tmp_path, FIXED_P)
    (r,) = log['ocr_corrections']['pages']
    assert r['attached'] and r['changes'] == [['qnick', 'quick'], ['jumpd', 'jumped']]
    assert heard(src).split() != FIXED_P.split() and heard(out).split() == FIXED_P.split()
    assert form_ops(out)[1] == [] and (r['rewritten'], r['spans']) == (
        2,
        0,
    )  # in the hidden font: "qu" and "mped ", the pieces that changed
    assert read_by(out) == (FIXED_P.split(),) * 2 and log['ocr_text_rewritten'] == {
        '1': [['qn', 'qu'], ['mpd ', 'mped ']]
    }
    unharmed(v)
    assert tree(out) == tree(src) and v['actual_text_spans']['result'] == 0


def test_a_correction_of_visible_text_in_pieces_gets_spoken_text(tmp_path):
    src, out, log, v = pieces_run(tmp_path, FIXED_P, visible=True)
    (r,) = log['ocr_corrections']['pages']
    assert heard(out).split() == FIXED_P.split() and r['spans_why'] == {'visible': 4}
    assert form_ops(out)[1] == ['qu', 'ick ', 'ju', 'mped ']  # every piece of a changed word, and no other word
    unharmed(v)
    assert tree(out) == tree(src) and run_texts(out) == run_texts(src) and v['actual_text_spans']['result'] == 4


@pytest.mark.parametrize('cut', ['jum|pd', 'j|u|m|pd', 'jumpd'])
def test_every_piece_is_wrapped_also_one_that_did_not_change(tmp_path, cut):
    """ISO 32000-1, 14.9.4: neighbours with ActualText are one word only when each has it. The hidden font needs no such thing."""
    src, out, log, v = pieces_run(tmp_path, 'fox jumped over', lines=[['fox', cut, 'over']], visible=True)
    acts = form_ops(out)[1]
    assert len(acts) == cut.count('|') + 1 and ''.join(acts) == 'jumped ' and heard(out) == 'fox jumped over '
    unharmed(v)
    os.remove(src)
    src, out, log, v = pieces_run(tmp_path, 'fox jumped over', lines=[['fox', cut, 'over']])
    assert (
        form_ops(out)[1] == [] and heard(out) == 'fox jumped over ' and read_by(out) == (['fox', 'jumped', 'over'],) * 2
    )
    unharmed(v)


def test_a_piece_two_words_share_brings_in_the_second_words_other_pieces(tmp_path):
    """One piece ends "jumpd" and begins "over": its span makes "over" a word in pieces too, so the rest of "over" gets one."""
    k = {'lines': [['fox', 'ju|mpd ov|er', 'it']]}
    src, out, log, v = pieces_run(tmp_path, 'fox jumped over it', visible=True, **k)
    assert form_ops(out)[1] == ['ju', 'mped ov', 'er '] and heard(out).split() == ['fox', 'jumped', 'over', 'it']
    unharmed(v)
    os.remove(src)
    src, out, log, v = pieces_run(tmp_path, 'fox jumped over it', **k)
    assert form_ops(out)[1] == [] and read_by(out) == (['fox', 'jumped', 'over', 'it'],) * 2
    unharmed(v)


@pytest.mark.parametrize('rewritable', [False, True], ids=['hidden font', 'rewritten'])
def test_a_piece_that_begins_with_its_own_space_keeps_it(tmp_path, rewritable):
    """161r: some OCR layers draw " Period" in one piece. Without its space the corrected word was read as one with the word before it."""
    src, out, log, v = pieces_run(
        tmp_path, 'The Period ends', lines=[['The~', ' Peri0d', 'ends']], rewritable=rewritable
    )
    assert heard(src) == 'The Peri0d ends ' and heard(out) == 'The Period ends '
    unharmed(v)


def test_a_word_changed_one_added_and_one_removed_on_one_page(tmp_path):
    text = 'The quick brown big fox\njumped over the dog.'
    src, out, log, v = pieces_run(tmp_path, text)
    assert heard(out).split() == text.split()
    unharmed(v)


def test_words_side_by_side_without_a_space_character_stay_two_words(tmp_path):
    """Both are corrected and only a gap stands between them: next to each other in spans they would be read as one word."""
    k = {'lines': [['fox', 'ju|mpd~', 'ov|cr~', 'it']]}
    src, out, log, v = pieces_run(tmp_path, 'fox jumped over it', visible=True, **k)
    assert form_ops(out)[1][:3] == ['ju', 'mped ', 'ov'] and 'jumped over' in heard(out)
    unharmed(v)
    os.remove(src)
    src, out, log, v = pieces_run(tmp_path, 'fox jumped over it', **k)
    assert form_ops(out)[1] == [] and read_by(out) == (['fox', 'jumped', 'over', 'it'],) * 2
    unharmed(v)


@pytest.mark.parametrize('rewritable', [False, True], ids=['hidden font', 'rewritten'])
@pytest.mark.parametrize(
    'ocr, text',
    [
        (['the', 'end', 'ofthe', 'day'], 'the end of the day'),
        (['the', 'end', 'o', 'f', 'the', 'day'], 'the end of the day'),
        (['the', 'end', 'of|the', 'day'], 'the end of the day'),
    ],
)
def test_a_correction_of_spacing_alone_changes_the_pdf(tmp_path, rewritable, ocr, text):
    src, out, log, v = pieces_run(tmp_path, text, lines=[ocr], rewritable=rewritable)
    (r,) = log['ocr_corrections']['pages']
    assert r['attached'] and r['changed'] and r['operators'] and heard(out).split() == text.split()
    unharmed(v)


def test_a_font_that_can_be_written_in_keeps_the_rewrite_and_needs_no_span(tmp_path):
    src, out, log, v = pieces_run(tmp_path, FIXED_P, rewritable=True)
    (r,) = log['ocr_corrections']['pages']
    assert (
        form_ops(out)[1] == [] and r['spans'] == 0 and r['rewritten'] == 2
    )  # "qu" and "mped ": the pieces that changed
    assert heard(out).split() == FIXED_P.split() and log['ocr_text_rewritten'] == {
        '1': [['qn', 'qu'], ['mpd ', 'mped ']]
    }
    unharmed(v)


def test_a_page_of_other_text_is_still_refused_with_its_own_reason(tmp_path):
    src, out, log, v = pieces_run(tmp_path, 'A page about rivers and boats.', base='A page about rivrs and boats.')
    (r,) = log['ocr_corrections']['pages']
    assert r['attached'] is False and r['reason'] == 'other_text' and heard(out) == heard(src)
    (d,) = [x for x in log['deferred'] if 'by a person not attached' in x['what']]
    assert (
        d['pages'] == [1] and r['why'] in d['why'] and 'no tagged OCR text' not in d['why']
    )  # only the reason that applies


# ------------------------------------------------------------------ the AI's reading of a word
def words_run(tmp_path, lines, readings, wo=None, rewritable=False, verify=True, counts=None):
    """readings: {form: reading}. -> (src, out, log, {form: its row}, verify.json)"""
    src = layer(str(tmp_path / 'src.pdf'), lines, rewritable)
    w = tmp_path / 'wo.json'
    out = str(tmp_path / 'out.pdf')
    items = [
        {'id': i, 'text': t, 'reads': r, 'count': (counts or {}).get(t, 1)}
        for i, (t, r) in enumerate(readings.items(), 1)
    ]
    w.write_text(json.dumps({'schema': 'workorder/0.2', 'ocr_words': items, **(wo or {})}))
    run('apply.py', src, w, out)
    if verify:
        run('verify.py', src, out)
    log = json.load(open(out + '.log.json', encoding='utf-8'))
    return (
        src,
        out,
        log,
        {x['text']: x for x in (log.get('ocr_words') or {}).get('by_form', [])},
        json.load(open(out + '.verify.json')) if verify else None,
    )


NIB = {'nibbiina': 'nibbāna'}


def test_a_word_is_corrected_at_each_place_however_it_is_drawn(tmp_path):
    src, out, log, by, v = words_run(
        tmp_path, [['nibbiina', 'nib|biina', 'x'], ['ni|bb|ii|na', 'nibbiinas']], NIB, counts={'nibbiina': 3}
    )
    assert (
        by['nibbiina'] == {'text': 'nibbiina', 'reads': 'nibbāna', 'found': 3, 'expected': 3}
        and log['ocr_words']['words_in_pieces'] == 2
    )
    assert heard(out).split() == ['nibbāna', 'nibbāna', 'x', 'nibbāna', 'nibbiinas']  # never inside a longer word
    assert form_ops(out)[1] == [] and read_by(out) == (heard(out).split(),) * 2
    unharmed(v)


def test_a_split_word_in_a_font_that_can_be_written_in(tmp_path):
    src, out, log, by, v = words_run(tmp_path, [['the', 'nib|bii|na', 'text']], NIB, rewritable=True)
    assert by['nibbiina']['found'] == 1 and heard(out) == 'the nibbāna text ' and form_ops(out)[1] == []
    unharmed(v)


def test_punctuation_a_possessive_and_a_note_number_stay(tmp_path):
    src, out, log, by, v = words_run(
        tmp_path, [['(nib|biina)', "nibbii|na's"], ['nibbiina.|11', 'viida).26']], {**NIB, 'viida).26': 'vāda)'}
    )
    assert heard(out).split() == ['(nibbāna)', "nibbāna's", 'nibbāna.11', 'vāda).26']
    assert by['nibbiina']['found'] == 3 and by['viida).26']['note'] == 'vāda).26'
    unharmed(v)


def test_a_number_drawn_on_its_own_beside_the_word_stays(tmp_path):
    """A raised tone or note number right beside the word. Letters beside it make another word; digits in the word's own piece are left alone."""
    src, out, log, by, v = words_run(
        tmp_path, [["3|k'e|4", "-k'e|1", "k'|e|2"], ["ta|k'e|4", "3k'e4", "4|x|k'e"]], {"k'e": "k'ê"}
    )
    assert heard(out).split() == ["3k'ê4", "-k'ê1", "k'ê2", "tak'e4", "3k'e4", "4xk'e"] and by["k'e"]['found'] == 3
    unharmed(v)


def test_a_compound_with_numbers_between_its_parts(tmp_path):
    """Each part of "k'e4-ti1" is a word of its own. A number before a letter with no hyphen may be a letter the OCR misread."""
    src, out, log, by, v = words_run(
        tmp_path,
        [["shang|1|-k'e|4", "k'e|4|-ti|1", "k'e|4|-k'e|4"], ["ti|1|k'e", "ti-|k'e", "ti|-k'e|4"]],
        {"k'e": "k'ê"},
    )
    assert (
        heard(out).split() == ["shang1-k'ê4", "k'ê4-ti1", "k'ê4-k'ê4", "ti1k'e", "ti-k'e", "ti-k'e4"]
        and by["k'e"]['found'] == 4
    )
    unharmed(v)


@pytest.mark.parametrize(
    'ocr, reads, want',
    [
        ('kappanii).11', 'kappanā)', 'kappanā).11'),
        ('viida.3', 'vāda.3', 'vāda.3'),
        ('viida,”12', 'vāda', 'vāda,”12'),  # the number the reading left out
        ('va;1', 'vaṇ', 'vaṇ'),
        ('TrifJ1sikii', 'Triṃśikā', 'Triṃśikā'),
        ('Siil).k', 'Sāṅk', 'Sāṅk'),
        ('viida', 'vāda', 'vāda'),  # digits OCR made of letters
        ('Anekajatisalrzsiiral]1', 'Anekajātisaṃsāraṃ', 'Anekajātisaṃsāraṃ'),
        ('gahakiirakal]1', 'gahakārakaṃ', 'gahakārakaṃ'),  # 161r: "ṃ" read as "l]1"
        ('tarhiinal]1', 'taṇhānaṃ', 'taṇhānaṃ'),
        ("sattiina'11", 'sattānaṃ', 'sattānaṃ'),
        ('matii]1', 'matā', 'matā]1'),
        ('matii).1', 'matā', 'matā).1'),
        ('riijadhiinif11).6', 'rājadhāniṃ', 'rājadhāniṃ).6'),  # and the numbers beside them that are notes
        ('catuyiimasal11vara}.14', 'catuyāmasaṃvara', 'catuyāmasaṃvara}.14'),
        ('ajjhagii.)3', 'ajjhagā', 'ajjhagā.)3'),
        ('niimadheyaf11);4', 'nāmadheyaṃ', 'nāmadheyaṃ);4'),
    ],
)
def test_only_a_note_number_is_put_back(ocr, reads, want):
    assert pagereads.with_note(ocr, reads) == want


def test_a_reading_that_only_leaves_out_a_note_number_changes_nothing(tmp_path):
    src, out, log, by, v = words_run(tmp_path, [['the', 'word.11', 'ends']], {'word.11': 'word.'}, verify=False)
    assert 'ocr_words' not in log and heard(out) == heard(src)


def test_a_form_run_together_with_a_common_word_is_corrected_and_listed(tmp_path):
    """ "the" stands alone often enough; "xqz" doesn't, so that word is left alone."""
    lines = [['the'] * 10] * 2 + [['thenib|biina', 'nibbiinaxqz', 'end']]
    src, out, log, by, v = words_run(tmp_path, lines, NIB)
    assert heard(out).split()[-4:] == ['the', 'nibbāna', 'nibbiinaxqz', 'end'] and by['nibbiina']['found'] == 1
    assert log['ocr_words']['run_together'] == [{'page': 1, 'text': 'thenibbiina', 'form': 'nibbiina', 'word': 'the'}]
    unharmed(v)
    src, out, log, by, v = words_run(tmp_path, lines[1:], NIB, verify=False)
    assert 'run_together' not in log['ocr_words']  # 10 times is too few


@pytest.mark.parametrize(
    'ocr, form, reads, common',
    [
        ('aniitman', 'iitman', 'ātman', 'an'),
        ('kaniika', 'kanii', 'kanā', 'ka'),  # real words: only "the", "of" and "and" are split off
        ('thenii', 'nii', 'nā', 'the'),
        ('nibbiinathe', 'nibbiina', 'nibbāna', 'the'),
    ],
)  # a short form, and a form in front
def test_a_word_that_may_be_one_word_stays_whole_and_is_listed(tmp_path, ocr, form, reads, common):
    src, out, log, by, v = words_run(tmp_path, [[common] * 10] * 2 + [[ocr, 'end']], {form: reads})
    assert heard(out) == heard(src) and by[form]['found'] == 0 and 'run_together' not in log['ocr_words']
    unharmed(v)
    assert log['ocr_words']['run_together_left'] == [{'page': 1, 'text': ocr, 'form': form, 'word': common}]


def test_a_joined_word_the_book_has_twice_or_two_forms_fit_stays_whole(tmp_path):
    """The OCR runs two words together by accident: the same join twice is more likely a word. Where two forms fit, neither is sure."""
    src, out, log, by, v = words_run(
        tmp_path, [['the'] * 10] * 2 + [['thenibbiina', 'x', 'thenib|biina']], NIB, verify=False
    )
    assert (
        heard(out) == heard(src) and [g['text'] for g in log['ocr_words']['run_together_left']] == ['thenibbiina'] * 2
    )
    lines = [['the', 'thenib'] * 5] * 4 + [['thenibbiina', 'x']]
    src, out, log, by, v = words_run(tmp_path, lines, {**NIB, 'biina': 'bāna'}, verify=False)
    assert heard(out) == heard(src) and log['ocr_words']['run_together_left'] == [
        {'page': 1, 'text': 'thenibbiina', 'form': 'nibbiina', 'word': 'the'}
    ]


def test_two_words_run_together_that_cannot_be_followed_are_listed(tmp_path):
    """The reading has fewer letters than the form has pieces."""
    src, out, log, by, v = words_run(
        tmp_path, [['the'] * 10] * 2 + [['the|v|i|i|d|a', 'end']], {'viida': 'vāda'}, verify=False
    )
    assert (
        heard(out) == heard(src)
        and 'run_together' not in log['ocr_words']
        and [g['text'] for g in log['ocr_words']['run_together_left']] == ['theviida']
    )


def test_a_place_on_a_line_the_same_run_hides_counts_as_hidden(tmp_path):
    src = layer(str(tmp_path / 'src.pdf'), [['nib|biina', 'one'], ['nibbiina', 'two']])
    with pikepdf.open(src, allow_overwriting_input=True) as p:  # the first line under a P of its own
        doc = p.Root.StructTreeRoot.K[0]
        para = doc.K[0]
        ks = list(para.K)
        els = []
        for part in (ks[:1], ks[1:3], ks[3:]):
            els.append(
                p.make_indirect(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=para.Pg, K=pikepdf.Array(part)
                    )
                )
            )
        doc.K = pikepdf.Array(els)
        arr = p.Root.StructTreeRoot.ParentTree.Nums[1]
        for i in range(len(ks)):
            arr[i] = els[0 if i < 1 else 1 if i < 3 else 2]
        obj = f'{els[2].K[0].MCID}'
        assert obj == '3'
        hide = p.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.StructElem, S=pikepdf.Name.P, P=doc, Pg=para.Pg, K=pikepdf.Array([ks[3]])
            )
        )
        els[2].K = pikepdf.Array(ks[4:])
        doc.K = pikepdf.Array([*els[:2], hide, els[2]])
        arr[3] = hide
        p.save(src)
    with pikepdf.open(src) as p:
        ref = f'{p.Root.StructTreeRoot.K[0].K[2].objgen[0]} 0'
    w = tmp_path / 'wo.json'
    out = str(tmp_path / 'out.pdf')
    w.write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'ocr_words': [{'id': 1, 'text': 'nibbiina', 'reads': 'nibbāna', 'count': 2}],
                'artifacts': {'elements': [{'obj': ref, 'type': 'Pagination', 'label': 'running head'}]},
            }
        )
    )
    run('apply.py', src, w, out)
    log = json.load(open(out + '.log.json'))
    (row,) = log['ocr_words']['by_form']
    assert (row['found'], row['expected'], row['hidden']) == (1, 2, 1) and 'not_placed' not in row
    assert ocrwords.placed_words(row) == 'Corrected in 1 place. 1 place is in text hidden from screen readers.'
    assert not any('OCR word form' in d['what'] for d in log['deferred'])


def test_a_page_reading_counts_for_its_words_and_the_other_words_are_still_corrected(tmp_path):
    """The reading gives the first word its marks and has none for the second: ocr_words respells the second."""
    wo = {'page_readings': [{'page': 1, 'text': 'nibbāna and the text viida'}]}
    src, out, log, by, v = words_run(
        tmp_path, [['nib|biina', 'and', 'the', 'text', 'vi|ida']], {**NIB, 'viida': 'vāda'}, wo=wo
    )
    assert heard(out).split() == ['nibbāna', 'and', 'the', 'text', 'vāda'] and by['viida']['found'] == 1
    assert ocrwords.placed(by['nibbiina']) == (1, 1) and 'not_placed' not in by['nibbiina']
    unharmed(v)


@pytest.mark.parametrize(
    'row, words',
    [
        ({'found': 3, 'expected': 3}, 'Corrected in 3 places.'),
        ({'found': 0, 'in_page_readings': 1}, 'Corrected in 1 place.'),
        ({'found': 0}, 'Not found in the page text.'),
        (
            {'found': 33, 'not_placed': 56, 'not_placed_pages': [12, 40]},
            'Corrected in 33 of 89 places. Not corrected on: PDF 12, PDF 40.',
        ),
        ({'found': 0, 'hidden': 2}, '2 places are in text hidden from screen readers.'),
    ],
)
def test_the_cards_words(row, words):
    assert ocrwords.placed_words(row) == words


def test_a_place_that_cannot_be_followed_is_counted_and_deferred(tmp_path):
    """The reading has fewer letters than the word has pieces, so that place can't be respelled; the other is."""
    src, out, log, by, v = words_run(tmp_path, [['v|i|i|d', 'viid']], {'viid': 'vād'}, counts={'viid': 2})
    assert by['viid'] == {
        'text': 'viid',
        'reads': 'vād',
        'found': 1,
        'expected': 2,
        'not_placed': 1,
        'not_placed_pages': [1],
    }
    assert heard(out).split() == ['viid', 'vād']
    unharmed(v)
    (d,) = [x for x in log['deferred'] if 'OCR word form' in x['what']]
    assert (
        d['what'] == 'OCR word forms not corrected in every place: 1'
        and d['pages'] == [1]
        and 'viid (1 of 2 places)' in d['why']
    )
    assert topics.for_exec(d['what'], strict=True) == 'OCR and Text'


def test_the_executor_refuses_a_reading_that_adds_punctuation(tmp_path):
    """A work order that skipped the check: that word keeps its OCR text, with a reason in the log; the others are respelled."""
    src, out, log, by, v = words_run(
        tmp_path,
        [['coop', 'nib|biina', 'the', 'kappanii).11']],
        {'coop': 'co-op', 'nibbiina': 'nibbāna', 'kappanii).11': 'kappanā)'},
    )
    assert heard(out).split() == ['coop', 'nibbāna', 'the', 'kappanā).11'] and 'coop' not in by
    unharmed(v)
    assert [x for x in log['rejected'] if x['op'].startswith('ocr_words')] == [
        {
            'op': 'ocr_words "coop"',
            'why': 'the reading "co-op" adds a punctuation mark the OCR text does not have: the word keeps its OCR text',
        }
    ]


# ------------------------------------------------------------------ what a person is told
def test_review_md_says_where_each_word_was_corrected_and_where_it_was_not(tmp_path):
    R, A = tmp_path / 'run', tmp_path / 'audit'
    R.mkdir()
    A.mkdir()
    lines = [['the'] * 10] * 2 + [
        ['nib|biina', 'thenibbiina', 'v|i|i|d', 'viid', 'kappanii).11'],
        ['nibbiinathe', 'end', 'nibbiinathe'],
    ]
    src = layer(str(tmp_path / 'src.pdf'), lines)
    wo = R / 'workorder.json'
    items = [('nibbiina', 'nibbāna', 2), ('viid', 'vād', 2), ('kappanii).11', 'kappanā)', 1), ('nowhere', 'nowhēre', 1)]
    wo.write_text(
        json.dumps(
            {
                'schema': 'workorder/0.2',
                'source': {'file': 'src.pdf'},
                'ocr_words': [{'id': i, 'text': t, 'reads': r, 'count': n} for i, (t, r, n) in enumerate(items, 1)],
            }
        )
    )
    run('apply.py', src, wo, R / 'book.pdf')
    run('verify.py', src, R / 'book.pdf')
    run('report.py', R, A, '--keep')
    md = (R / 'review.md').read_text(encoding='utf-8')
    row = next(l for l in md.split('\n') if l.startswith('| OCR words: every printed spelling attached |'))
    assert (
        '**CHECK**' in row
        and '4 misread forms given their printed spelling in 4 places · not corrected in 1 more place: PDF 1 · 1 not found'
        in row
    )
    for s in (
        '| viid | vād | AI | 1 of 2 |',
        '| nibbiina | nibbāna | AI | 2 |',
        '| nowhere | nowhēre | AI | **not found** |',
        '**"viid" was corrected in 1 of 2 places.** A person checks PDF 1.',
        'kappanii).11 → kappanā).11',
        'the OCR ran two words together, "thenibbiina". They now read "the nibbāna". A person checks this against the scan.',
        '"nibbiinathe" (2 places: PDF 1) holds the misread form "nibbiina" beside "the". It may be one word, or two that the OCR ran together, so it was left as it is.',
    ):
        assert s in md, s


def test_the_words_card_shows_its_places(tmp_path):
    from review import core

    done = tmp_path / 'done'
    done.mkdir()
    (done / 'record.json').write_text(
        json.dumps(
            {
                'apply': {
                    'ocr_words': {
                        'by_form': [
                            {
                                'text': 'viid',
                                'reads': 'vād',
                                'found': 1,
                                'expected': 2,
                                'not_placed': 1,
                                'not_placed_pages': [7],
                            }
                        ]
                    }
                }
            }
        )
    )
    items = [{'key': 'ocr_words', 'before': 'viid'}, {'key': 'ocr_words', 'before': 'other'}]
    core.mark_spoken(items, str(tmp_path / 'review'), str(done))
    assert (
        items[0]['context']['placed'] == 'Corrected in 1 of 2 places. Not corrected on: PDF 7.'
        and 'placed' not in items[1]['context']
    )


def test_the_language_step_reads_the_corrections_of_a_page_with_words_in_pieces(tmp_path):
    """One word in pieces ("tem|ple") used to make the page's correction look outdated, so none of its words were read."""
    import langpdf
    from test_ocr_correction_languages import found

    src = langpdf.build_lines(
        str(tmp_path / 'b.pdf'), [[{'text': t} for t in ('The ', 'tem', 'ple ', 'and ', 'mappo ', 'wahine ', 'dog')]]
    )
    base = 'The temple and mappo wahine dog'
    got = found(src, {1: {'text': base.replace('mappo', 'mappō'), 'base': base}})
    assert any(f == 'mappō' for f, *_ in got) and not any(f == 'mappo' for f, *_ in got)
