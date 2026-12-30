"""Words drawn with a space inside that takes no room on the page and has no publisher's mark ("specifi c"): told from two words set close
together by the places of the characters alone (lib/noroomwords.py), and joined for screen readers like the marked ones
(lib/apply_spoken.py op_split_words; verify.py's split_words section). Also the split words inside links that say nothing of their own.
Made-up characters and tiny made-up pages (tests/hyphenpdf.py), veraPDF off. The gaps are those measured in real books.

    python -m pytest tests/test_noroomwords.py -q
"""

import json
import os
import re

import pikepdf
import pytest

import hyphenpdf
from lib import apply_spoken, hyphenlines, noroomwords
from test_heading_spoken import _tampered
from test_hyphens import PIPE, apply_verify, run, spans
from test_licence_links import NAME, ND
from test_link_names import add_links, contents, web
from test_split_words import JAPA, SOFT_BACK, TAIL, check, in_a_link

LINE, LETTER = noroomwords.LINE_SPACING, noroomwords.LETTER_SPACING
REAL = 0.25  # the room that a usual space takes, as a part of the type size


# ------------------------------------------------------------------ the rule by itself
def drawn(*parts, letter=0.0, size=10.0, top=100.0, x=50.0):
    """The characters of one line. parts: pieces of text, and between them the room that the space there takes. letter: the room between two
    letters. Every letter is half the type size wide."""
    chars = []

    def add(text, x0, x1):
        chars.append(
            {'text': text, 'x0': x0, 'x1': x1, 'top': top, 'bottom': top + size, 'size': size, 'upright': True}
        )

    for part in parts:
        if isinstance(part, str):
            for at, text in enumerate(part):
                x += letter * size if at else 0
                add(text, x, x + size / 2)
                x += size / 2
        else:
            add(' ', x, x + size / 4)
            x += part * size
    return chars


def said(chars):
    """(The words joined, and those left with the reason), as printed."""
    words = [
        (''.join(c['text'] for c in chars[w.first : w.last + 1]), w.refused) for w in noroomwords.split_words(chars)
    ]
    return [text for text, why in words if why is None], [(text, why) for text, why in words if why]


@pytest.mark.parametrize(
    'parts',
    [
        ('specifi', 0.0, 'c'),
        ('fi', 0.011, 'rst'),
        ('J', 0.031, 'apanese'),
        ('Resist', 0.0, 'ance'),
        ('Per', 0.012, 'for', 0.02, 'mance'),
        ('Japa', 0.043, 'nese'),
        ('Th', 0.01, 'e'),
        ('T', -0.112, 'opping'),
        ('a', 0.01, 'b'),
        ('“Th', 0.01, 'e”,'),
    ],
    ids=lambda parts: ''.join(str(part) if isinstance(part, str) else ' ' for part in parts),
)
def test_a_space_without_room_is_inside_a_word(parts):
    word = ''.join(part if isinstance(part, str) else ' ' for part in parts)
    assert said(drawn('The', REAL, *parts, REAL, 'here')) == ([word], [])


@pytest.mark.parametrize(
    'chars, left',
    [
        # an index line set tight: all its spaces are like these
        (drawn('See', 0.049, 'also', 0.054, 'farming', 0.05, 'and', 0.049, 'fishing'), []),
        (drawn('Gaia', 0.058, 'arrive', REAL, 'there', letter=-0.02), []),
        (drawn('Lang', 0.046, 'system', REAL, 'there', letter=-0.02), []),
        (drawn('Alisi', 0.062, 'Telegut', REAL, 'there'), []),
        # a display font whose letters overlap by a quarter of their size
        (drawn('Duties', 0.028, 'of', REAL, 'there', letter=-0.24), [('Duties of', LETTER)]),
        (drawn('a', 0.028, 'Mother', letter=-0.24), [('a Mother', LETTER)]),
        # one space that may be real makes every narrow one of its line doubtful
        (drawn('Japa', 0.01, 'nese', 0.08, 'poets', REAL, 'wrote'), [('Japa nese', LINE)]),
        (drawn('Japa', 0.01, 'nese'), [('Japa nese', LINE)]),  # a line without a real space
        (drawn('The', REAL, 'a', 0.03, 'b', REAL, 'here'), [('a b', LETTER)]),  # no letters to compare with
        (drawn('The', REAL, 'Per', 0.0, 'for', 0.04, 'mance', REAL, 'x', letter=-0.03), [('Per for mance', LETTER)]),
        (drawn('The', REAL, 'Japa', -2.138, 'nese', REAL, 'here'), []),  # a letter put far back: no word
        (drawn('The', REAL, '19', 0.0, '98', REAL, 'here'), []),
        (drawn('The', REAL, 'end.', 0.0, 'Then', REAL, 'here'), []),
    ],
    ids=[
        'See also farming',
        'Gaia arrive',
        'Lang system',
        'Alisi Telegut',
        'Duties of',
        'a Mother',
        'a doubtful space on the line',
        'no other space on the line',
        'single letters',
        'one of two spaces is doubtful',
        'misplaced letters',
        'digits',
        'after a full stop',
    ],
)
def test_a_space_that_may_be_real_stays(chars, left):
    assert said(chars) == ([], left)


@pytest.mark.parametrize(
    'parts, letter', [(('Gaia', 0.058, 'arrive'), -0.02), (('See', 0.054, 'also', 0.049, 'here'), 0.0)]
)
def test_the_line_and_the_letters_hold_these_apart_without_the_limit(monkeypatch, parts, letter):
    monkeypatch.setattr(noroomwords, 'NO_ROOM_EM', 0.06)
    more = (REAL, 'there') if letter else ()
    assert said(drawn(*parts, *more, letter=letter))[0] == []


def test_a_gap_that_is_a_limit_exactly_is_not_under_it():
    """A space after a closing quotation mark often takes 0.12 of the type size: a real one, whatever the last digit of the sum."""
    chars = drawn('The', 0.12, 'Japa', 0.0, 'nese', 0.12, 'here', size=11.3, x=72.1)
    assert said(chars) == (['Japa nese'], [])


def put(chars, more):
    """These characters, drawn right after those without a space character between them."""
    return [*chars, *more]


@pytest.mark.parametrize(
    'at, more',
    [(3.0, 'Other'), (0.3, 'Other'), (0.12, 'case'), (6.0, '12'), (-30.0, 'Points'), (-2.0, 'and')],
    ids=['another column', 'a wide space', 'the least room', 'a page number', 'drawn further back', 'a little back'],
)
def test_a_word_ends_where_the_next_one_is_placed_apart(at, more):
    """The page shows room there and the file has no space character: only the word itself is joined."""
    line = drawn('The', REAL, 'specifi', 0.0, 'c')
    assert said(put(line, drawn(more, x=line[-1]['x1'] + at * 10))) == (['specifi c'], [])


@pytest.mark.parametrize('back', [-0.1, -0.14])
def test_kerned_letters_do_not_end_a_word(back):
    line = drawn('The', REAL, 'specifi', 0.0, 'c')
    assert said(put(line, drawn('ity', REAL, 'here', x=line[-1]['x1'] + back * 10))) == (['specifi city'], [])


def test_an_accent_drawn_over_its_letter_does_not_end_a_word():
    line = drawn('The', REAL, 'Japa', 0.0, 'n')
    letter = line[-1]
    accent = {**letter, 'text': '\u0304', 'x0': letter['x0'] + 1, 'x1': letter['x1'] - 1}
    after = drawn('ese', REAL, 'here', x=letter['x1'])
    assert said([*line, accent, *after]) == (['Japa n\u0304ese'], [])


def justified(*parts, share=0.2, size=10.0):
    """drawn(), with the room of a justified space after the first letter of each word, as one publisher's program writes it. The piece of a word
    after a space without room gets none."""
    chars, moved = drawn(*parts, size=size), 0.0
    for at, char in enumerate(chars):
        second = at > 2 and not chars[at - 2]['text'].strip() and char['text'].strip()
        if second and chars[at - 1]['x0'] - chars[at - 3]['x1'] >= noroomwords.ROOMY_EM * size:
            moved += share * size
        chars[at] = {**char, 'x0': char['x0'] + moved, 'x1': char['x1'] + moved}
    return chars


def test_room_after_every_first_letter_of_a_line_ends_no_word():
    line = justified('The', REAL, 'poets', REAL, 'wrote', REAL, 'specifi', 0.0, 'city', REAL, 'here')
    assert said(line) == (['specifi city'], [])


def placed(*parts, letter=0.0):
    """One line: pieces of text, the room of a space character between them (a number), and room without a space character ((room,))."""
    chars, x = [], 50.0
    for at, part in enumerate(parts):
        if isinstance(part, tuple):
            x += part[0] * 10
        elif isinstance(part, str):
            chars += drawn(part, letter=letter, x=x)
            x = chars[-1]['x1']
        else:
            chars += drawn('', part, x=x)
            x += part * 10
    return chars


def spelled(text, letter=0.0):
    """placed(), from a text: "_" is a usual space, "~" one without room, and "<0.2>" room without a space character."""
    parts = []
    for piece in re.split(r'(_|~|<[^>]*>)', text):
        if piece:
            parts.append(
                REAL if piece == '_' else 0.0 if piece == '~' else (float(piece[1:-1]),) if piece[0] == '<' else piece
            )
    return placed(*parts, letter=letter)


@pytest.mark.parametrize(
    'line, letter, joined, left',
    [
        ('We_saw_a<0.278>cat,_a<0.278>dog_and_a<0.278>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('We_saw_a<4>cat,_a<4>dog_and_a<0.278>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('We_saw_a<0.278>cat,_I<0.278>ran_and_a<0.278>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('ka_o<0.2>hana,_e<0.2>noho_i<0.2>laila,_a<0.2>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('We_saw_a<0.278>cat,_I<0.278>ran_and_vitamin_C<0.278>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('A_p<0.2>oets,_p<0.2>oems,_p<0.2>lays,_t<0.2>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('A<0.2>Apple_B<0.2>Bear_C<0.2>Cat_D<0.2>Specifi~c_bird', 0.0, [], ['Specifi c']),
        ('A_p<4>oets,_w<4>rote_h<4>ere,_t<0.2>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('A_p<0.2>oets_w<0.2>rote_<3>t<0.2>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('A_p<0.2>oets_w<0.2>rote_h<0.2>ere_a<0.3>specifi~c_bird.', 0.0, [], ['specifi c']),
        ('The_poets_wrote_specifi~c<0.14>Other_words_here.', 0.06, ['specifi c'], []),
        ('The_poets_wrote_specifi~c<0.14>other_words_here.', 0.06, ['specifi c'], []),
        ('The_poets_wrote_a<0.14>specifi~c_words_here.', 0.06, [], ['specifi c']),
        ('The_poets_wrote_t<0.14>specifi~c_words_here.', 0.06, [], ['specifi c']),
        ('A_p<0.2>oets_w<0.2>rote_s<0.2>pecifi~c<0.2>other_h<0.2>ere.', 0.0, ['specifi c'], []),
    ],
    ids=[
        'a cat, a dog', 'four times the type size', 'a and I', 'Hawaiian words', 'vitamin C', 'one first letter only',
        'capitals of a list', 'other columns only', 'words of another column', 'more room than the others', 'letter-spaced, a capital after it',
        'letter-spaced, a small letter after it', 'letter-spaced, a before it', 'letter-spaced, a consonant before it', 'a piece of a word',
    ],
)  # fmt: skip
def test_room_after_one_letter_is_a_word_end_without_proof(line, letter, joined, left):
    """The room after a first letter is a justified space only on a line that proves it. "a cat" without its space character looks the same."""
    assert said(spelled(line, letter)) == (joined, [(text, LETTER) for text in left])


@pytest.mark.parametrize(
    'line, joined',
    [
        # translation PDF 19: "E" and four other words of its line
        ('with_A<0.173>nin,_people_were_c<0.155>on_s<0.157>ome_w<0.179>ith_E<0.159>n~glish,_here', 'En glish,'),
        # its narrowest proof: PDF 78 (two others, "y" one of them), PDF 32 (one of them with a vowel) and PDF 29 (half as wide)
        ('CMS_hoped_that_y<0.127>oung,_E<0.141>n~glish_w<0.124>ould', 'En glish'),
        ('The_logic_s<0.14>ettler_o<0.125>perated_s<0.129>i~mul_with', 'si mul'),
        ('The_s<0.067>trong_o<0.051>ver_l<0.066>and_t<0.091>he_p<0.122>ar~tic_here', 'par tic'),
        ('A_t<0.177>he_w<0.153>ord_‘<0.14>Eu~ro_here', '‘Eu ro'),
        # PDF 70: no other word begins with a consonant, but "p" is no word
        ('the_A<0.182>nin_p<0.147>roj~ect_i<0.179>nclude', 'proj ect'),
    ],
    ids=['PDF 19', 'PDF 78', 'PDF 32', 'PDF 29', 'after a quotation mark', 'PDF 70'],
)
def test_a_first_letter_set_apart_as_on_the_rest_of_its_line_is_part_of_its_word(line, joined):
    assert said(spelled(line)) == ([joined], [])


@pytest.mark.parametrize(
    'line',
    [
        # a number is the room itself, a kern counted in: 0.06 less 0.07 is -0.01
        'The_by<-0.01>,_my<-0.01>._vitamin_C<0.14>specifi~c_words_here.',
        'The_by<-0.01>,_my<-0.01>._t<0.14>specifi~c_words_here.',
        'The_by<0.02>,_my<0.02>._vitamin_C<0.14>specifi~c_words_here.',
        'The_by<-0.01>,_my<-0.01>._a<0.14>specifi~c_words_here.',
        'The_wa<0.02>ve_ry<0.02>e_t<0.14>specifi~c_words_here.',
        'The_try<-0.01>,_way<-0.01>._t<0.14>specifi~c_words_here.',
        'The_A<-0.01>V_T<-0.01>o_wa<-0.01>y_ry<-0.01>e_P<-0.01>a_t<0.14>specifi~c_words_here.',
        'by<-0.01>,_my<-0.01>._t<0.14>specifi~c',
    ],
    ids=[
        'by, my. and vitamin C', 'a small letter', 'kerned less', 'a vowel', 'kerned letters', 'words of three letters', 'AV and To',
        'no other words',
    ],
)  # fmt: skip
def test_a_kern_on_a_letter_spaced_line_proves_no_justified_space(line):
    """Every letter has room after it there. One narrow gap after a word's second letter doesn't make the room before it the first letter's alone."""
    assert said(spelled(line, 0.06)) == ([], [('specifi c', LETTER)])


@pytest.mark.parametrize(
    'kerned',
    ['b<0.06>y<-0.01>,_m<0.06>y<-0.01>.', 'w<0.06>a<-0.01>v<0.06>e_r<0.06>y<-0.01>e'],
    ids=['before a comma', 'letters'],
)
def test_a_kern_proves_nothing_where_only_a_part_of_the_line_is_letter_spaced(kerned):
    """The middle room of the line is that of its other letters, 0."""
    line = f'The_poets_wrote_many_more_{kerned}_t<0.14>s<0.06>p<0.06>e<0.06>c<0.06>i<0.06>f<0.06>i~c_words_here.'
    assert said(spelled(line)) == ([], [('specifi c', LETTER)])


@pytest.mark.parametrize('one_letter', ['t', 'vitamin_C'])
@pytest.mark.parametrize(
    'kerned',
    ['w<0.06>a<-0.01>v<0.06>e_r<0.06>y<-0.01>e', 'w<0.1>a<0.03>v<0.1>e_r<0.1>y<0.03>e'],
    ids=['0.06', '0.10'],
)
def test_a_letter_spaced_word_proves_nothing_for_a_word_that_is_not(kerned, one_letter):
    """The middle room of the line and that of "specifi c" are 0. "wave" shows by its own letters that it is letter-spaced."""
    line = f'The_poets_wrote_many_more_{kerned}_{one_letter}<0.14>specifi~c_words_here.'
    assert said(spelled(line)) == ([], [('specifi c', LETTER)])


def test_a_justified_line_with_a_little_room_between_all_letters_still_proves_it():
    """translation has up to 0.023 between the letters of such a line."""
    line = 'with_A<0.173>nin,_c<0.155>on_s<0.157>ome_w<0.179>ith_E<0.159>n~glish,_here'
    assert said(spelled(line, 0.023)) == (['En glish,'], [])


def test_after_one_letter_that_stands_apart_nothing_proves_where_the_word_begins():
    apart = drawn('The', REAL, 'poets', REAL, 'E')
    line = put(apart, drawn('specifi', 0.0, 'c', REAL, 'here', x=apart[-1]['x1'] + 2.0))
    assert said(line) == ([], [('specifi c', LETTER)])


@pytest.mark.parametrize(
    'room, joined', [(0.0, True), (0.004, True), (0.019, False), (0.04, False)], ids=['none', 'a trace', 'some', 'more']
)
def test_a_capital_after_a_small_letter_begins_a_word_unless_nothing_is_there(room, joined):
    """ "and Japan" in a line of wide spaces, 0.019 of the size apart, is two words."""
    words_, left = said(drawn('The', REAL, 'and', room, 'Japan', REAL, 'here'))
    assert words_ == ['and Japan'] * joined and left == ([] if joined else [('and Japan', LETTER)])


def test_a_word_stops_at_a_line_change_and_at_turned_text():
    chars = drawn('The', REAL, 'Japa') + drawn(0.0, 'nese', REAL, 'poets', top=114.0)
    assert said(chars) == ([], [])
    turned = drawn('The', REAL, 'Japa', 0.0, 'nese', REAL, 'poets')
    for char in turned:
        char['upright'] = False
    assert said(turned) == ([], [])


def test_a_space_that_is_decided_elsewhere_is_left_out():
    chars = drawn('The', REAL, 'Ja', 0.0, 'pa', 0.0, 'nese', REAL, 'poets')
    ((first, last, spaces, _refused),) = noroomwords.split_words(chars)
    assert (first, last, spaces) == (4, 13, (6, 9))
    assert [word.spaces for word in noroomwords.split_words(chars, skip={6})] == [(9,)]


# ------------------------------------------------------------------ in the PDF
def space(room):
    """A space drawn like a publisher's, without a mark: the next letter begins `room` after the last one (Helvetica's space is 0.278 wide)."""
    return f'[( ) {round(278 - room * 1000)}] TJ'


def page(tmp_path, *pieces, **how):
    return hyphenpdf.build(str(tmp_path / 'in.pdf'), [*pieces, *TAIL], **how)


def words(*parts, before=(), after=()):
    """One run that draws these pieces, with space(...) lines between them."""
    return {'raw': [*before, *(part if part.startswith('[') else f'({part}) Tj' for part in parts), *after]}


def test_unmarked_words_are_joined_and_named_in_the_log(tmp_path):
    out, log, ver = apply_verify(
        tmp_path,
        page(
            tmp_path,
            words(
                'The specifi', space(0), 'c J', space(0.03), 'apanese Per', space(0.01), 'for', space(0.02), 'mance.'
            ),
        ),
    )
    assert [s[0] for s in spans(out)] == ['specific', 'Japanese', 'Performance.']
    check(log, ver, 3, words=3)
    split = log['split_words']
    assert split['found'] == split['found_unmarked'] == split['joined_unmarked'] == 3
    assert all(rec['unmarked'] is True for rec in split['written']) and split['marks'] == {} == split['left']


PLAIN = ['0 Tc', '[( t) -140 (specifi ) 278 (c words here.)] TJ']


@pytest.mark.parametrize(
    'raw, joined',
    [
        (['[(wa) 70 (ve ry) 70 (e)] TJ', *PLAIN], []),
        (['[(wa) 70 (ve ry) 70 (e)] TJ', '0 Tc', '[( vitamin C) -140 (specifi ) 278 (c words here.)] TJ'], []),
        (['[(wave rye)] TJ', *PLAIN], []),
        (['[(wa) 70 (ve ry) 70 (e t) -80 (specifi ) 398 (c)] TJ', '0 Tc', '[( words here.)] TJ'], []),
        # the limit that docs/work-order.md names: these words have no other letters that show their spacing
        (['[(by) 70 (, my) 70 (.)] TJ', *PLAIN], ['tspecific']),
    ],
    ids=['t', 'vitamin C', 'without a kern', 'the split word letter-spaced too', 'words too short to tell'],
)
def test_one_letter_beside_letter_spaced_words_in_the_finished_pdf(tmp_path, raw, joined):
    """A part of the line has 0.06 em after each letter, and in two of its words the third one is kerned back by 0.07 em."""
    piece = {'raw': ['[(The poets wrote many more )] TJ', '0.66 Tc', *raw]}
    out, log, ver = apply_verify(tmp_path, page(tmp_path, piece))
    assert [s[0] for s in spans(out)] == joined
    assert log['split_words']['left'] == ({} if joined else {LETTER: 1})
    check(log, ver, len(joined), words=len(joined))


def test_inside_a_form(tmp_path):
    out, log, ver = apply_verify(tmp_path, page(tmp_path, words('The Resist', space(0), 'ance here.'), form=True))
    assert [s[0] for s in spans(out)] == ['Resistance']
    check(log, ver, 1, words=1)


def test_across_two_runs(tmp_path):
    out, log, ver = apply_verify(tmp_path, page(tmp_path, words('The Resist', space(0)), {'text': 'ance here.'}))
    assert [s[0] for s in spans(out)] == ['Resistance']
    check(log, ver, 1, words=1)


@pytest.mark.parametrize(
    'piece, left',
    [
        (words('See', space(0.049), 'also', space(0.054), 'farming', space(0.05), 'here'), None),
        (words('The Gaia', space(0.058), 'arrive here.'), None),
        (words('The Lang', space(0.046), 'system here.'), None),
        # each letter 0.24 of the size over the one before, and "of" 0.028 after "Duties"
        ({'raw': ['-2.64 Tc', '[(Duties ) -230 (of)] TJ', '0 Tc']}, {LETTER: 1}),
        (words('The poets and', space(0.019), 'Japan here.', before=['3 Tr'], after=['0 Tr']), None),
        (words('The specifi', space(0), 'c poets.', before=['3 Tr'], after=['0 Tr']), None),
        (words('The', space(0.08), 'Japa', space(0), 'nese poets wrote.'), {LINE: 1}),
        (words('Resist', space(0), 'ance'), {LINE: 1}),
    ],
    ids=[
        'See also farming', 'Gaia arrive', 'Lang system', 'Duties of', 'hidden text', 'hidden word', 'doubtful line', 'one word',
    ],
)  # fmt: skip
def test_two_words_are_never_joined(tmp_path, piece, left):
    out, log, ver = apply_verify(tmp_path, page(tmp_path, piece))
    assert spans(out) == [] and (log.get('split_words') or {}).get('left') == left
    split = log.get('split_words') or {}
    assert split.get('joined', 0) == split.get('joined_unmarked', 0) == 0
    assert (
        split.get('found', 0) == 0
    )  # a space that may be real makes no word found, and none is looked for in hidden text


def test_text_in_no_tag_is_not_counted(tmp_path):
    piece = {**words('The Resist', space(0), 'ance here.'), 'untagged': True}
    _out, log, _ver = apply_verify(tmp_path, page(tmp_path, piece))
    assert 'split_words' not in log


def test_a_word_whose_space_is_in_no_tag_is_counted_as_left(tmp_path):
    """Its letters are read, but there is no run of its own for the space, so the word stays as it is and the log says why."""
    src = page(
        tmp_path, {'text': 'The Resist'}, {**words(space(0)), 'untagged': True}, {'text': 'ance of the poets here.'}
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert spans(out) == [] and log['split_words']['left'] == {'untagged': 1}
    check(log, ver, 0, words=1)


def test_marked_and_unmarked_words_on_one_page(tmp_path):
    """The same word both ways: the count of the publisher's marks holds the marked one only, and so does each record."""
    src = page(
        tmp_path,
        words('The Chris', space(0), 'tian poets.'),
        'NL',
        {'raw': ['(The Chris) Tj', *SOFT_BACK, '(tian poets.) Tj']},
        'NL',
        {'raw': ['(The Ja) Tj', *SOFT_BACK, '(pa) Tj', space(0), '(nese poets.) Tj']},
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Christian', 'Christian', 'Japanese']
    check(log, ver, 3, words=3)
    assert [rec.get('unmarked') for rec in log['split_words']['written']] == [True, None, True]
    assert log['split_words']['marks'] == {'inside_word': 2} and log['split_words']['found_unmarked'] == 2
    assert log['split_words']['found_both'] == ver['split_words']['words_both'] == 1
    assert (
        '(2 with a space that the publisher marked, 1 of them also with one that takes no room on the page, 1 with only such a space)'
    ) in hyphenlines.split_line(log['split_words'], ver['split_words'])[1]


def test_a_marked_word_is_joined_even_if_the_piece_after_it_can_not_be(tmp_path):
    """Its last piece stands in another tag, so the whole word can't be one Span: the marked part is joined as if the other space were a real one."""
    src = page(
        tmp_path,
        {'raw': ['(The Ja) Tj', *SOFT_BACK, '(pa) Tj', space(0)]},
        {'text': 'nese poets.', 'parent': 'Q'},
        parents={'Q': {'S': 'P', 'in': None}},
    )
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Japa']
    check(log, ver, 1, words=1)
    assert 'found_unmarked' not in log['split_words'] and not log['split_words']['left']


def test_a_book_with_marked_words_only_has_the_same_log_as_before(tmp_path):
    _out, log, _ver = apply_verify(tmp_path, page(tmp_path, JAPA))
    assert set(log['split_words']) == {
        'found', 'found_compounds', 'marks', 'planned', 'joined', 'case_a', 'case_b', 'left', 'refused', 'written',
        'left_examples', 'plan_seconds',
    }  # fmt: skip
    assert 'unmarked' not in log['split_words']['written'][0]


def test_the_switch_turns_off_both_kinds(tmp_path):
    src = page(tmp_path, JAPA, 'NL', words('The Resist', space(0), 'ance here.'))
    out, log, ver = apply_verify(tmp_path, src, env={'APPLY_SPLITWORDS': 'off'})
    assert spans(out) == [] and log['split_words'] == {'off': True} and ver['split_words']['off']


# ------------------------------------------------------------------ inside links
def said_over(path):
    """The joined words that no reader gets, since a tag around them has an alt text or a spoken text of its own. Read from the finished PDF,
    without verify.py's own count."""
    found = []
    with pikepdf.open(path) as pdf:
        for tag in pdf.objects:
            if not (isinstance(tag, pikepdf.Dictionary) and tag.get('/S') == '/Span' and '/ActualText' in tag):
                continue
            above = tag.get('/P')
            while above is not None and '/S' in above:
                if '/Alt' in above or '/ActualText' in above:
                    found.append(str(tag.ActualText))
                    break
                above = above.get('/P')
    return found


def test_a_link_with_its_own_spoken_text_keeps_its_words_as_printed(tmp_path):
    src = in_a_link(tmp_path, None)
    with pikepdf.open(src, allow_overwriting_input=True) as pdf:
        link = next(o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Link')
        link.ActualText = pikepdf.String('The Japanese poets wrote.')
        pdf.save(src)
    out, log, ver = apply_verify(tmp_path, src)
    assert 'Japanese' not in [s[0] for s in spans(out)]
    check(log, ver, 0, words=1)
    assert log['split_words']['left'] == {'spoken_owner': 1}


@pytest.mark.parametrize('alt, joined', [(None, 1), ('The poets, page 7', 0)])
def test_an_unmarked_word_in_a_link(tmp_path, alt, joined):
    src = page(tmp_path, {'text': 'Before the link.'}, 'NL', words('The Resist', space(0), 'ance here.'))
    add_links(src, [{'over': [1], 'to': web('https://example.org/hall'), 'alt': alt, 'words': True}])
    out, log, ver = apply_verify(tmp_path, src)
    assert [s[0] for s in spans(out)] == ['Resistance'] * joined and said_over(out) == []
    check(log, ver, joined, words=1)


def licence_page(tmp_path):
    """The link's printed address has a space without room in it, and op_links gives the link the licence's name. Beside it stand an unmarked word,
    a marked one and a word broken at a line's end."""
    src = hyphenpdf.build(
        str(tmp_path / 'in.pdf'),
        [
            {'text': 'Licensed under Creative Commons Attribution-'},
            'NL',
            {'text': 'NonCommercial-NoDerivatives 4.0 International (CC'},
            'NL',
            {'text': 'BY-NC-ND 4.0). For details, see '},
            words(*ND.partition('licen')[:2], space(0), ND.partition('licen')[2]),
            'NL',
            {**words('The Resist', space(0), 'ance here.'), 'parent': 'Q'},
            'NL',
            {**JAPA, 'parent': 'Q'},
            'NL',
            {'text': 'See the inaugu-', 'parent': 'Q'},
            'NL',
            {'text': 'rated hall.', 'parent': 'Q'},
        ],
        parents={'Q': {'S': 'P', 'in': None}},
    )
    add_links(src, [{'over': [3], 'to': web(ND), 'alt': None, 'says': ND, 'words': True}])
    return src


def test_a_link_that_gets_a_name_costs_no_other_word_of_its_page(tmp_path):
    out, log, ver = apply_verify(tmp_path, licence_page(tmp_path))
    assert contents(out) == [NAME] and said_over(out) == []
    assert sorted(s[0] for s in spans(out)) == ['Japanese', 'Resistance', 'inaugurated']
    check(log, ver, 2, words=3)
    assert log['split_words']['planned'] == 3 and log['split_words']['refused'] == {'inside a link': 1}
    assert log['hyphens']['joined'] == 1 and not log['hyphens']['refused']


NOT_ASKED = """
import runpy, sys
from lib import apply_spoken
apply_spoken._sw_after_links = lambda run: None
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""


MOVED = """
from lib import apply_langsplit
at_its_place = apply_langsplit._phrase_moved
apply_langsplit._phrase_moved = lambda run, ph, pno: (
    apply_langsplit.ENTRY_MOVED if ph.get('spoken') == 'Japanese' else at_its_place(run, ph, pno)
)
"""


@pytest.mark.parametrize(
    'more, joined, refused',
    [
        ('', ['Japanese', 'Resistance', 'inaugurated'], {'inside a link': 1}),
        (MOVED, ['Resistance', 'inaugurated'], {'inside a link': 1, apply_spoken.ENTRY_MOVED: 1}),
    ],
    ids=['a link', 'a link and a moved text'],
)
def test_the_late_pass_takes_out_only_the_word_that_moved(tmp_path, more, joined, refused):
    """Without the question after op_links, as if the link got its name later: nothing is written under it, and the page's other words,
    split inside a line or broken at its end, are joined all the same."""
    src, order, out = licence_page(tmp_path), tmp_path / 'wo.json', str(tmp_path / 'out.pdf')
    order.write_text('{}')
    (tmp_path / 'not_asked.py').write_text(more + NOT_ASKED)
    run(tmp_path / 'not_asked.py', os.path.join(PIPE, 'apply.py'), src, order, out, env={'PYTHONPATH': PIPE})
    run('verify.py', src, out)
    log, ver = (json.loads((tmp_path / f'out.pdf.{name}.json').read_text()) for name in ('log', 'verify'))
    assert contents(out) == [NAME] and not log['failed'] and sorted(s[0] for s in spans(out)) == joined
    assert log['split_words']['refused'] == refused and not log['hyphens']['refused']
    assert said_over(out) == [] and ver['split_words']['all_match'] and ver['split_words']['under_spoken_text'] == 0
    assert ver['pixel_pages_differing'] == ver['text_pages_changed'] == [] and ver['index']['dangling'] == 0


def test_a_tag_that_speaks_for_a_joined_word_fails_the_check(tmp_path):
    """A name given to the link later would be read instead of the word: verify.py says so, in a book with no corrected heading too."""
    src = in_a_link(tmp_path, None)
    out, log, ver = apply_verify(tmp_path, src)
    assert ver['split_words']['all_match'] and ver['split_words']['under_spoken_text'] == 0 and 'spoken_text' not in ver
    joined = ver['split_words']['joined']

    def named(pdf):
        for link in (o for o in pdf.objects if isinstance(o, pikepdf.Dictionary) and o.get('/S') == '/Link'):
            link.Alt = pikepdf.String('A book about poets')

    split = _tampered(tmp_path, src, out, 'named', named)['split_words']
    assert split['under_spoken_text'] == joined == 1 and not split['all_match'] and split['joined'] == 0, split
    assert split['mismatches'] == 0 and split['under_spoken_text_examples'][0]['text'] == 'Japa nese'
