"""test_gaptext.py: where gap_text() puts word breaks in characters that carry no space characters.

python -m pytest tests/test_gaptext.py -q
"""

import re
from lib import gaptext


def ch(text, x0, width=5, bottom=10, size=10, **kw):
    """One pdfplumber-style character on a horizontal line."""
    return dict(text=text, x0=x0, x1=x0 + width, top=bottom - size, bottom=bottom, size=size, **kw)


def run(text, start=0, gap=0, width=5, **kw):
    """The characters of text set one after another with the same gap."""
    return [ch(t, start + i * (width + gap), width, **kw) for i, t in enumerate(text)]


def test_wide_gap_is_a_space():
    chars = run('as') + run('well', start=14)  # 4pt gap at 10pt type: wider than GAP_EM, letters touch
    assert gaptext.gap_text(chars) == 'as well'


def test_no_gap_no_space():
    assert gaptext.gap_text(run('aswell')) == 'aswell'


def test_letter_spaced_line_stays_one_word():
    assert gaptext.gap_text(run('PREFACE', gap=2)) == 'PREFACE'  # every gap alike: letter spacing, not word breaks


def test_letter_spaced_line_with_kerning_stays_one_word():
    chars = run('PRE', gap=2) + run('FACE', start=3 * 7 + 1, gap=2)  # one 3pt gap among 2pt ones: under 2.5 x typical
    assert gaptext.gap_text(chars) == 'PREFACE'


def test_letter_spaced_line_keeps_its_wider_word_gap():
    chars = run('FISHING', gap=2) + run('MAUI', start=7 * 7 + 6, gap=2)  # 8pt between the words, 2.5 x 2pt = 5pt
    assert gaptext.gap_text(chars) == 'FISHING MAUI'


def test_gap_filled_by_another_glyph_is_not_a_space():
    text = [ch('u', 0, pg=1), ch('n', 5, pg=1), ch('a', 14, pg=1), ch('d', 19, pg=1)]  # a 4pt hole between n and a
    accent = ch('á', 10, width=4, pg=1)  # drawn in another font, outside this text
    page = text + [accent]
    assert gaptext.gap_text(text, page_chars=lambda pg: page) == 'unad'
    assert gaptext.gap_text(text) == 'un ad'  # without the page's characters the hole reads as a break


def test_new_line_is_a_space():
    assert gaptext.gap_text(run('end') + run('next', bottom=25)) == 'end next'


def test_no_space_after_a_line_end_hyphen():
    assert gaptext.gap_text(run('com-') + run('puter', bottom=25)) == 'com-puter'


def stacked(text, gap=0, size=10):
    """Glyphs set one under another (vertical text not flagged as rotated)."""
    return [
        dict(text=t, x0=0, x1=size, top=i * (size + gap), bottom=i * (size + gap) + size, size=size)
        for i, t in enumerate(text)
    ]


def test_vertical_text_touching_is_one_word():
    assert gaptext.gap_text(stacked('縦書き')) == '縦書き'


def test_vertical_text_wide_gap_is_a_space():
    chars = stacked('縦書きの') + [
        dict(text='文', x0=0, x1=10, top=48, bottom=58, size=10)
    ]  # 8pt gap below the fourth glyph
    assert gaptext.gap_text(chars) == '縦書きの 文'


def test_empty():
    assert gaptext.gap_text([]) == ''


def test_loosen_matches_with_or_without_spaces():
    rx = re.compile(gaptext.loosen(r'as well\s+as'))
    assert rx.fullmatch('aswellas') and rx.fullmatch('as well as')


def reads(regex, *lines):
    """Which lines a running-head rule reads, each tried as printed and without its spaces, as apply.py tries them."""
    rxs = gaptext.rule_patterns(regex)
    return [any(r.fullmatch(f) for r in rxs for f in (t, re.sub(r'\s+', '', t))) for t in lines]


def test_a_line_without_spaces_does_not_slip_past_an_exclusion():
    """187c item 1: "(?!PART ONE)" was written for spaced text and the PDF draws none."""
    for rx in (
        r'(?!PART ONE)[A-Z ]+ \d+',
        r'(?!PART\s+ONE)[A-Z ]+ \d+',
        r'(?!PART\ ONE)[A-Z ]+ \d+',
        r'(?!PART\s{1,3}ONE)[A-Z ]+ \d+',
        r'(?!PART (?:ONE|TWO))[A-Z ]+ \d+',
        r'(?!CODA|PART ONE)[A-Z ]+ \d+',
        r'(?i)(?!part one)[a-z ]+ \d+',
    ):
        assert reads(rx, 'PART ONE 3', 'PARTONE 3', 'WAR AND PEACE 12', 'WARANDPEACE12') == [
            False,
            False,
            True,
            True,
        ], rx
    assert reads(r'(?!.*\s\d+\s*$)[A-Z ]+', 'WAR AND PEACE') == [True]


def test_a_space_at_the_edge_of_an_exclusion_stays_as_written():
    """188r C1: "(?!A )" is about the word "A", never about "Asia", and "(?! )" must not refuse every line."""
    assert reads(r'(?!I )[A-Z ]+ \d+', 'INDEX 12') == [True]
    assert reads(r'(?!A |THE )[A-Z][A-Za-z ]+ \d+', 'Asia 12', 'THESIS 12') == [True, True]
    assert reads(r'(?!A )[A-Z][A-Za-z ]+ \d+', 'Asia 12') == [True] and not any(
        r.fullmatch('A War 12') for r in gaptext.rule_patterns(r'(?!A )[A-Z][A-Za-z ]+ \d+')
    )
    for rx in (r'(?!X| AND)[A-Z ]+ \d+', r'(?!^ AND)[A-Z ]+ \d+', r'(?!(?: AND|X))[A-Z ]+ \d+'):
        assert reads(rx, 'ANDES 12') == [True], rx  # 192r F3
    assert reads(r'(?!PART\s)[A-Z ]+ \d+', 'PARTISANS OF WAR 12') == [True]
    for rx in (r'(?! )[A-Z ]+\d+', r'(?!\s)[A-Z ]+ \d+', r'(?!\s*X)[A-Z ]+ \d+'):
        assert reads(rx, 'WAR AND PEACE 12') == [True], rx
    assert [p.pattern for p in gaptext.rule_patterns(r'(?!X[A-Z .]Y)WAR')] == [
        r'(?!X[A-Z .]Y)WAR'
    ] * 2  # a class is one character, not words


def test_a_look_behind_and_a_form_that_does_not_compile():
    """188r C1: a look-behind has a fixed length, so it stays as written; "\\s{1,3}" has no form with optional spaces."""
    assert reads(r'[A-Z ]+(?<!PART ONE) \d+', 'WAR AND PEACE 12', 'WARANDPEACE12') == [True, True]
    assert reads(r'(?<=^)[A-Z ]+(?<!\s)\d+', 'WAR12') == [True]
    (one,) = gaptext.rule_patterns(r'(?!X)[A-Z]+\s{1,3}\d+')
    assert one.fullmatch('WAR 12')
    for bad in ('(', '(?!A B', '[A-Z'):
        try:
            gaptext.rule_patterns(bad)
        except re.error:
            continue
        raise AssertionError(bad)


def test_excluded():
    """Only an exclusion keeps the rule from the line: "PAR T ON E" reads as "PART ONE" without its spaces."""
    ex = lambda rx, *lines: [gaptext.excluded(rx, [t]) for t in lines]
    assert ex(r'(?!PART ONE)[A-Z ]+(?: \d+)?', 'PART ONE', 'PARTONE', 'PAR T ON E', 'WAR AND PEACE 12', 'part one') == [
        True,
        True,
        True,
        False,
        False,
    ]
    assert ex(r'(?!A |THE )[A-Za-z ]+ \d+', 'THE WAR 3', 'THESIS 3', 'Asia 3') == [True, False, False]
    assert ex(r'(?!X(?:Y|Z))[A-Z]+', 'XY', 'XA') == [True, False] and ex(r'[A-Z ]+', 'PART ONE', 'x') == [False, False]
    assert gaptext.excluded(r'(?!PART ONE)[A-Z ]+', ['PAR T ONE', 'WAR']) and ex(
        r'(?i)(?!part one)[a-z ]+', 'PART ONE'
    ) == [True]


def test_no_other_place_compiles_a_running_head_rule():
    """apply.py, the running-head rows and the review page must read a rule the same way. Two places test a rule as written on purpose."""
    import ast, pathlib

    def reads_a_rule(tree):
        """Does a call hand a rule's 'regex' to re, or call loosen()?"""
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call):
                continue
            name = ast.unparse(call.func)
            if name.split('.')[-1] == 'loosen':
                return True
            if name in ('re.compile', 're.search', 're.fullmatch', 're.match'):
                given = [n for a in [*call.args, *call.keywords] for n in ast.walk(a)]
                if any(isinstance(n, ast.Constant) and n.value == 'regex' for n in given):
                    return True
        return False

    pipe = pathlib.Path(gaptext.__file__).parent.parent
    files = [*pipe.glob('*.py'), *(pipe / 'lib').glob('*.py'), *(pipe / 'review').glob('*.py')]
    assert {f.name for f in files if reads_a_rule(ast.parse(f.read_text(encoding='utf-8')))} == {
        'gaptext.py',
        'auditrows.py',
        'workorder_check.py',
    }


# ---- an accent drawn as a mark of its own, with no width, over the middle of its letter (blind QA row 50: "hæ̀ w")
def mark(text, over, at=0.5, **kw):
    return ch(text, over['x0'] + at * (over['x1'] - over['x0']), width=0, **kw)


def accented(marks='\u0300', gap=0, then='w', at=0.5, wide=10):
    """h, a wide æ with marks over it, then the next characters gap points after the æ."""
    ae = ch('æ', 5, width=wide)
    return [ch('h', 0), ae, *(mark(m, ae, at) for m in marks), *run(then, start=5 + wide + gap)]


def test_no_space_after_a_zero_width_accent_inside_a_word():
    assert gaptext.gap_text(accented()) == 'hæ\u0300w'  # 5 points from the mark, none from the letter
    assert gaptext.gap_text(accented('\u0304\u0300')) == 'hæ\u0304\u0300w'  # stacked
    assert gaptext.gap_text(accented(then='')) == 'hæ\u0300'


def test_a_real_space_after_an_accented_letter_stays():
    assert (
        gaptext.gap_text(accented(gap=3)) == 'hæ\u0300 w'
        and gaptext.gap_text(accented('\u0304\u0300', gap=3)) == 'hæ\u0304\u0300 w'
    )
    ae = ch('æ', 5, width=10)
    assert (
        gaptext.gap_text([ch('h', 0), ae, mark('\u0300', ae), ch(' ', 15), ch('w', 18)]) == 'hæ\u0300 w'
    )  # a space of its own


def test_what_is_not_such_an_accent_is_read_as_before():
    assert gaptext.gap_text(accented(then='2')) == 'hæ\u0300 2'  # a number after it
    ae = ch('æ', 5, width=10)
    assert (
        gaptext.gap_text([ch('h', 0), ae, ch('\u0300', 8, width=2), ch('w', 15)]) == 'hæ\u0300 w'
    )  # a mark with a width
    assert (
        gaptext.gap_text(run('aloh') + [ch('æ', 20), ch('\u0300', 29, width=0), ch('w', 33)]) == 'alohæ \u0300 w'
    )  # it stands beside the letter, not over it
    assert (
        gaptext.gap_text(run('1902') + [ch('5', 20, width=10), ch('\u0300', 25, width=0), ch('w', 30)])
        == '19025\u0300 w'
    )  # no letter under it


def test_the_hole_after_an_accented_letter_may_still_be_another_glyph():
    cs = [dict(c, pg=1) for c in accented(gap=4)]
    assert gaptext.gap_text(cs, page_chars=lambda pg: cs + [ch('i', 15, width=4, pg=1)]) == 'hæ\u0300w'
