"""#227 (wave C2): one decision for the headings a book prints alike, and what never stands in such a group."""

import re
from lib import rankgroups as rg

BOLD, ITAL, SMALL = ('Serif-Bold', 12), ('Serif-BoldItalic', 11), ('Serif-Bold', 9)


def chars(t, look):
    return [{'text': c, 'fontname': 'ABCDEF+' + look[0], 'size': look[1]} for c in t]


class Book:
    """Headings with their print; a change is a card of the review."""

    def __init__(self, pages=10, images=0):
        self.lines, self.items, self.looks, self.marks, self.wo, self.n = [], [], {}, [], {'retype': []}, 0
        self.dg = {
            'source': {'pages': pages},
            'text_quality': {'pages_with_full_page_image': images},
            'bookmarks': self.marks,
        }

    def add(self, text, was, now=None, look=BOLD, **k):
        self.n += 1
        o = f'{self.n} 0'
        self.lines.append({'obj': o, 'page': self.n, 'text': text, 'level': was, 'style': was, **k})
        self.looks[o] = rg.look(chars(text, look)) if isinstance(look, tuple) else look
        if now and now != was:
            self.wo['retype'].append({'obj': o, 'type': now})
            self.items.append(
                {
                    'id': 'retype:' + o,
                    'key': 'retype',
                    'before': was,
                    'ai': now,
                    'label': text,
                    'page': self.n,
                    'context': {'obj': o},
                }
            )
        return o

    def groups(self, **k):
        self.why = {}
        rows = rg.outline({'lines': self.lines}, self.dg, self.wo)
        return rg.groups(
            self.items, rows, self.looks, self.dg, self.wo, why=self.why, addable={x['obj'] for x in self.lines}, **k
        )


def test_the_changes_of_one_printed_look_are_one_decision():
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    ids = [b.add(f'Rank {i}', 'H2', 'H3', ('Serif-Bold', 12 if i else 12.5)) for i in range(4)]
    (g,) = b.groups()
    assert (
        not g['ten']
        and g['level'] == 'H3'
        and g['notes'] == []
        and [r['obj'] for r in g['rows']] == ids
        and g['look'] == 'bold, 12 points (Serif Bold)'
        and not b.why
    )


def test_another_look_at_the_level_is_said_however_few_lines_have_it():
    """The error of `virtual`: two printed ranks on one level. One line is enough."""
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3') for i in range(4)]
    b.add('Lower rank', 'H3', look=ITAL)
    (g,) = b.groups()
    assert [n['title'] for n in g['notes']] == [
        'Different Printed Look'
    ] and '1 heading that is printed differently: 1 line in bold italic, 11 points' in g['notes'][0]['say']


def test_every_level_a_person_may_choose_has_its_own_note():
    """The AI's level may hold one look only and another level several: the note follows the level chosen."""
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3') for i in range(4)]
    b.add('Deep', 'H4', look=ITAL)
    b.add('Deep', 'H4', look=ITAL)
    (g,) = b.groups()
    assert (
        g['notes'] == g['levels']['H3'] == []
        and list(g['levels']) == ['H2', 'H3', 'H4', 'H5', 'H6']
        and g['levels']['H5'] == []
    )
    assert (
        [n['key'] for n in g['levels']['H4']] == ['sharedH4']
        and 'level 4 also holds 2 headings that are printed differently' in g['levels']['H4'][0]['say']
        and 'level 2 also holds 1' in g['levels']['H2'][0]['say']
    )


def test_the_lines_printed_alike_that_the_ai_left_are_offered_apart():
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3', ITAL) for i in range(3)]
    more = b.add('Also', 'H3', look=ITAL)
    up = b.add('Up', 'H2', look=ITAL)
    (g,) = b.groups()
    assert (
        [x['obj'] for x in g['more']] == [more, up]
        and len(g['rows']) == 3
        and [n['title'] for n in g['notes']] == ['One Printed Look at Two Levels']
        and '1 at level 2' in g['notes'][0]['say']
    )


def test_a_heading_that_shares_its_paragraphs_tag_never_stands_in_a_group():
    """The file of lines names the whole paragraph's tag for it. A level given to that tag would make all of its text a heading."""
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3', ITAL) for i in range(3)]
    b.wo['rolemap'] = {'Run': 'H3'}
    o = b.add('Run in', None, look=ITAL, joined=True, after='and the text of the paragraph')
    b.lines[-1]['style'] = 'Run'
    (g,) = b.groups()
    assert (
        g['more'] == []
        and len(g['rows']) == 3
        and o not in {x['obj'] for x in rg.outline({'lines': b.lines}, b.dg, b.wo)}
    )


def test_what_stays_a_card_of_its_own():
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3') for i in range(3)]
    cases = {
        b.add('Text', 'P', 'H3'): 'no heading',
        b.add('To text', 'H3', 'P'): 'no heading',
        b.add('To caption', 'H3', 'Caption'): 'no heading',
        b.add('Up', 'H2', 'H1'): 'level 1',
        b.add('Down', 'H1', 'H2'): 'level 1',
        b.add('Appendix 2', 'H2', 'H3'): 'appendix',
        b.add('Part One', 'H2', 'H3'): 'appendix',
        b.add('Mixed', 'H2', 'H3', None): 'more than one font',
    }
    noted = b.add('Noted', 'H2', 'H3')
    b.items[-1]['context']['notes'] = ['x']
    cases[noted] = 'something to check'
    named = b.add('Named', 'H2', 'H3')
    cases[named] = 'another decision'
    g = [x for x in b.groups(named={named}) if x['level'] == 'H3']
    assert len(g) == 1 and len(g[0]['rows']) == 3
    for o, say in cases.items():
        assert say in b.why['retype:' + o], (say, b.why.get('retype:' + o))


def test_a_group_names_the_changes_of_its_look_that_stay_out():
    """`virtual`: 17 wrong changes had the look of a group and stood nowhere near it."""
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3', ITAL) for i in range(3)]
    up = b.add('Up', 'H1', 'H3', ITAL)
    text = b.add('Text', 'P', 'H3', ITAL)
    deep = b.add('Deeper', 'H2', 'H4', ITAL)
    b.add('Printed otherwise', 'H1', 'H3', SMALL)
    b.add('Untouched', 'H3', look=ITAL)
    (g,) = b.groups()
    assert [(x['obj'], x['was'], x['now']) for x in g['left']] == [
        (up, 'H1', 'H3'),
        (text, 'P', 'H3'),
        (deep, 'H2', 'H4'),
    ] and g['left'][0]['id'] == 'retype:' + up
    assert [x['why'] for x in g['left']] == [
        'it changes to or from level 1',
        'it becomes a heading, or stops being one',
        'too few lines printed like it change to the same level',
    ]


def test_the_lines_offered_apart_pass_the_same_checks():
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3', ITAL) for i in range(3)]
    ok = b.add('Also', 'H3', look=ITAL)
    long = b.add('This line goes on and on as a sentence does.', 'H3', look=ITAL)
    b.add('Appendix 3', 'H3', look=ITAL)
    named = b.add('Named', 'H3', look=ITAL)
    one = b.add('Was the title', 'H1', look=ITAL)
    g = b.groups(named={named})[0]
    assert [(x['obj'], x['note']) for x in g['more']] == [(ok, None), (long, 'Looks Like a Sentence')]


def test_the_printed_contents_keep_a_heading_alone_that_they_place_elsewhere():
    """Twelve-point entries set in under their chapter; one of the changed headings stands there as a chapter."""
    ch, sub = ('Serif-Bold', 12), ('Serif', 10)
    say = lambda t, l: rg.look(chars(t, l))
    rows = ['Winds of March', 'Tides of June', 'Rain of July', 'Snow of May']
    b = Book(pages=30)
    b.n = 5
    b.add('First Things', 'H2', look=('Serif-Bold', 16))
    objs = [b.add(t, 'H2', 'H3') for t in rows]
    lines = [
        (72, 'First Things 6', say('First', ch)),
        (72, 'Snow of May . . . . 10', say('Snow', ch)),
        *[(90, f'{i}. {t} {7 + i}', say(t, sub)) for i, t in enumerate(rows[:3])],
    ]
    out = rg.outline({'lines': b.lines}, b.dg, b.wo)
    deep = rg.listed(out, {3: lines})
    assert deep == {
        '6 0': 0,
        objs[3]: 0 if len({x[2] for x in lines[:2]}) == 1 else 1,
        **{o: max(deep.values()) for o in objs[:3]},
    }
    (g,) = b.groups(contents=deep)
    assert [r['obj'] for r in g['rows']] == objs[:3] and 'contents pages' in b.why['retype:' + objs[3]]
    assert (
        rg.listed(out, {3: lines + [(72, 'Snow of May 20', None)]}).get(objs[3]) is None and rg.listed(out, {}) == {}
    )  # named twice: it says nothing


def test_entries_set_in_alike_differ_by_their_print():
    b = Book(pages=30)
    b.n = 5
    objs = [
        b.add('Chapter of Winds', 'H2'),
        b.add('On the breeze', 'H3', look=ITAL),
        b.add('On the storm', 'H3', look=ITAL),
    ]
    deep = rg.listed(
        rg.outline({'lines': b.lines}, b.dg, b.wo),
        {2: [(50, 'Chapter of Winds 6', 'A')], 3: [(70, 'On the breeze 7', 'B'), (70, 'On the storm 8', 'B')]},
    )
    assert deep == dict(zip(objs, (0, 1, 1)))


def test_a_skipped_level_and_a_contradicting_bookmark_stay_alone():
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    lost = b.add('Too deep', 'H2', 'H3')
    b.add('One', 'H2', look=('Serif-Bold', 16))
    rows = [b.add(f'Rank {i} here', 'H2', 'H3') for i in range(4)]
    b.marks += [[2, 'One', 3], *[[3, f'Rank {i} here', 4 + i] for i in range(3)], [2, 'Rank 3 here', 7]]
    (g,) = b.groups()
    assert (
        [r['obj'] for r in g['rows']] == rows[:3]
        and 'skips' in b.why['retype:' + lost]
        and 'bookmarks' in b.why['retype:' + rows[3]]
    )


def test_a_line_like_a_sentence_has_a_note():
    b = Book()
    b.add('Title', 'H1', look=('Serif-Bold', 24))
    b.add('One', 'H2', look=('Serif-Bold', 16))
    [b.add(f'Rank {i}', 'H2', 'H3') for i in range(3)]
    b.add('This line goes on and on as a sentence does.', 'H2', 'H3')
    (g,) = b.groups()
    assert [r['note'] for r in g['rows']] == [None] * 3 + ['Looks Like a Sentence']


def test_a_scan_and_a_file_without_font_names_go_ten_at_a_time_with_nothing_selected():
    for b, title in ((Book(images=9), 'Printed Look Estimated from a Scan'), (Book(), 'Printed Look Not Readable')):
        b.add('Title', 'H1')
        b.add('One', 'H2')
        [b.add(f'Rank {i}', 'H2', 'H3') for i in range(12)]
        if not b.dg['text_quality']['pages_with_full_page_image']:
            b.looks = {o: ('F1', False, False, False, 10) for o in b.looks}
        (g,) = b.groups()
        assert (
            g['ten']
            and [n['title'] for n in g['notes']] == [title]
            and all(r['note'] == title for r in g['rows'])
            and len(g['rows']) == 12
        )


def test_a_look_is_one_font_and_one_size():
    assert rg.look(chars('Some words', BOLD)) == ('Serif-Bold', True, False, False, 12)
    assert (
        rg.look(chars('Some', BOLD) + chars('words', ITAL)) is None
        and rg.look(chars('Some', BOLD) + chars('words', ('Serif-Bold', 14))) is None
        and rg.look([]) is None
    )
    assert rg.look(chars('CAPITALS HERE', SMALL))[3] is True
    assert (
        rg._sizes(
            {1: ('F', True, False, False, 10.5), 2: ('F', True, False, False, 11), 3: ('F', True, False, False, 11.5)}
        )[('F', True, False, False, 11.5)][4]
        == 11.5
    )
