"""#227 (wave C2): "Suggested Groups". What may stand in a group, and the server's checks of a press: every one refuses the whole press."""

import copy, unicodedata
import pytest
from lib import c2groups as c2, rankgroups


def row(i, **k):
    return {
        'id': f'ocr_words:{i}',
        'page': i + 1,
        'ocr': f'w{i}',
        'reads': f'v{i}',
        'count': 1,
        'note': None,
        'places': [{'page': i + 1, 'shot': f'w{i}-0.png'}],
        'sig': f's{i}',
        **k,
    }


def group(rows, kind=c2.WORDS, ten=True, notes=(), **k):
    g = {'id': 'g', 'kind': kind, 'ten': ten, 'notes': list(notes), 'rows': rows, **k}
    return {**g, 'token': c2.token(g)}


def words(n=12, **notes):
    return {
        'groups': [group([row(i, **({'note': c2.DOT} if i in notes.get('noted', ()) else {})) for i in range(n)])],
        'outline': [],
    }


def ask(got, saved, batch=0, on=None, **k):
    """What the page sends for the rows of a batch that nobody has decided, all of them seen."""
    g = got['groups'][0]
    ds = saved.get('decisions') or {}
    rows = g['rows'][batch * 10 : batch * 10 + 10] if g['ten'] else g['rows']
    return {
        'reviewer': 'Kim',
        'group': g['id'],
        'token': g['token'],
        'batch': batch,
        'rows': [
            {
                'id': r['id'],
                'sig': r['sig'],
                'on': on is None or r['id'] in on,
                'seen': True,
                'pictures': len(c2.pictures(r)),
                'by_hand': False,
                'was': ds.get(r['id']) or {},
            }
            for r in rows
            if not (ds.get(r['id']) or {}).get('status')
        ],
        **k,
    }


def refused(got, saved, req, code='check'):
    was = copy.deepcopy(saved)
    with pytest.raises(c2.Refused) as e:
        c2.press(got, saved, req)
    assert e.value.code == code and saved == was, e.value
    return str(e.value)


def test_a_press_decides_its_ten_rows_and_keeps_who_said_what():
    got, saved = words(), {'decisions': {'ocr_words:3': {'note': 'look'}, 'ocr_words:4': {'status': 'rejected'}}}
    new, e = c2.press(got, saved, ask(got, saved, on={'ocr_words:0', 'ocr_words:3'}), now='T')
    assert new['decisions'] == {
        'ocr_words:0': {'status': 'approved', 'bulk': 'suggested', 'press': e['id']},
        'ocr_words:3': {'note': 'look', 'status': 'approved', 'bulk': 'suggested', 'press': e['id']},
        'ocr_words:4': {'status': 'rejected'},
    }
    assert e['shown'] == 9 and 'ocr_words:1' in e['left_out'] and len(e['left_out']) == 7 and new[c2.PRESSES] == [e]
    assert e['by'] == 'Kim' and all(
        'by' not in d for d in new['decisions'].values()
    )  # the press has the name, not each choice


@pytest.mark.parametrize('name', [None, '', '  \n'])
def test_a_press_without_a_name_is_refused(name):
    got, saved = words(), {'decisions': {}}
    assert refused(got, saved, {**ask(got, saved), 'reviewer': name}, 'name') == c2.NO_NAME
    with pytest.raises(c2.Refused):
        c2.acting({'reviewer': name})
    assert c2.acting({'reviewer': '  Kim  Lee '}) == 'Kim Lee'


def test_1_only_the_rows_of_the_batch_each_once_and_none_that_is_decided():
    got, saved = words(), {'decisions': {}}
    r = ask(got, saved)
    refused(got, saved, {**r, 'rows': r['rows'] + [r['rows'][0]]}, 'stale')
    refused(got, saved, {**r, 'rows': r['rows'] + [{**r['rows'][0], 'id': 'ocr_words:99'}]}, 'stale')
    refused(got, saved, {**r, 'rows': r['rows'][:9]}, 'stale')  # one that was shown is missing
    refused(got, saved, {**r, 'rows': r['rows'] + ask(got, saved, 1)['rows'][:1]}, 'stale')  # eleven
    for b in (-1, 2, True, '0', None):
        refused(got, saved, {**r, 'batch': b}, 'stale')
    refused(got, {'decisions': {'ocr_words:0': {'status': 'approved'}}}, r, 'stale')
    assert refused(got, saved, {**r, 'token': 'x'}, 'stale') == c2.STALE


def test_2_a_row_with_a_note_goes_only_with_a_tick_by_hand():
    got, saved = words(noted=(2,)), {'decisions': {}}
    r = ask(got, saved)
    refused(got, saved, r)
    r['rows'][2]['on'] = False
    c2.press(got, saved, r)
    r['rows'][2].update(on=True, by_hand=True)
    assert c2.press(got, saved, r)[1]['by_hand'] == ['ocr_words:2']


def test_3_the_same_target_and_number_of_places():
    got, saved = words(), {'decisions': {}}
    r = ask(got, saved)
    r['rows'][1]['sig'] = 'other'
    refused(got, saved, r, 'stale')


def test_4_every_row_seen_and_every_picture_there():
    got, saved = words(), {'decisions': {}}
    r = ask(got, saved)
    r['rows'][9].update(on=False, seen=False)
    assert refused(got, saved, r) == c2.NOT_SEEN  # also one that was left out
    r = ask(got, saved)
    r['rows'][5]['pictures'] = 0
    assert refused(got, saved, r) == c2.NO_PICTURE
    for no in (True, 1.0, '1', None):  # a number of pictures, nothing that only equals one
        r = ask(got, saved)
        assert r['rows'][5]['pictures'] == 1
        r['rows'][5]['pictures'] = no
        assert refused(got, saved, r) == c2.NO_PICTURE, no
    r = ask(got, saved, on=set())
    assert refused(got, saved, r) == c2.NONE


def test_5_what_another_window_changed_since_refuses_the_press():
    got, saved = words(), {'decisions': {}}
    r = ask(got, saved)
    refused(got, {'decisions': {'ocr_words:1': {'note': 'new'}}}, r, 'stale')
    for k in ('decision:ocr_words:1', 'note:ocr_words:1', 'auto:ocr_words:1'):
        refused(got, {'decisions': {}, 'two_windows': {'open': [{'key': k}]}}, r, 'stale')
    c2.press(
        got, {'decisions': {}, 'two_windows': {'open': [{'key': 'decision:ocr_words:11'}]}}, r
    )  # a difference about a row that isn't here


def test_7_undo_takes_back_the_rows_of_that_press_only_and_none_decided_by_hand():
    got, saved = words(), {'decisions': {'ocr_words:3': {'note': 'look'}}}
    one, e = c2.press(got, saved, ask(got, saved))
    two, f = c2.press(got, one, ask(got, one, 1))
    two['decisions']['ocr_words:0'] = {'status': 'rejected'}
    back, gone, stay = c2.undo(two, e['id'])
    assert (
        stay == 1
        and len(gone) == 9
        and back['decisions']
        == {
            'ocr_words:0': {'status': 'rejected'},
            'ocr_words:3': {'note': 'look'},
            **{
                f'ocr_words:{i}': one_
                for i, one_ in ((10, two['decisions']['ocr_words:10']), (11, two['decisions']['ocr_words:11']))
            },
        }
    )
    assert back[c2.PRESSES] == [f]
    with pytest.raises(c2.Refused):
        c2.undo(back, e['id'])
    two['two_windows'] = {'open': [{'key': 'decision:ocr_words:1'}]}
    assert c2.undo(two, e['id'])[2] == 2


@pytest.mark.parametrize('action', ['approve', 'reject'])
def test_a_row_that_undo_leaves_for_two_windows_is_still_a_choice(action):
    """Row 0 was decided by hand since, and two windows differ about row 1: both keep their choice, and the press goes on standing behind row 1 alone."""
    got, saved = words(), {'decisions': {}}
    new, e = c2.press(got, saved, reject(got, saved) if action == 'reject' else ask(got, saved))
    new['decisions']['ocr_words:0'] = {'status': 'changed', 'value': 'x'}
    kept = new['decisions']['ocr_words:1']
    new['two_windows'] = {'open': [{'key': 'decision:ocr_words:1'}]}
    back, gone, stay = c2.undo(new, e['id'])
    assert (len(gone), stay, c2.waiting(back, e['id'])) == (8, 2, 1)
    assert back['decisions'] == {'ocr_words:0': {'status': 'changed', 'value': 'x'}, 'ocr_words:1': kept}
    assert c2.verified_rows(back['decisions'], [], back[c2.PRESSES]) == (
        back['decisions'],
        [],
    )  # the next draft doesn't lose it
    (left,) = c2.records(back[c2.PRESSES], back['decisions'])
    assert [r['id'] for r in left['rows']] == ['ocr_words:1'] and left['by'] == 'Kim' and left['by_hand_since'] == 0
    del back['two_windows']  # decided: the rest of the press can be undone now
    done, gone, stay = c2.undo(back, e['id'])
    assert gone == ['ocr_words:1'] and stay == 0 and done[c2.PRESSES] == [] and c2.waiting(done, e['id']) == 0


def test_a_further_heading_that_two_windows_differ_about_stays_with_its_press():
    got, saved = heads(more=['6 0']), {'decisions': {}, 'additions': []}
    asked = ask(got, saved, level='H3', more=[{'obj': '6 0', 'sig': '6 0', 'seen': True, 'pictures': 1}])
    new, e = c2.press(got, saved, asked)
    new['two_windows'] = {'open': [{'key': 'added:add:retype:6 0'}]}
    back, gone, stay = c2.undo(new, e['id'])
    assert back['additions'] == new['additions'] and back['decisions'] == {} and (len(gone), stay) == (3, 1)
    assert back[c2.PRESSES] == [{**e, 'rows': [], 'more': ['6 0']}]
    assert c2.verified_rows({}, back['additions'], back[c2.PRESSES]) == ({}, new['additions'])


def test_the_people_of_the_presses_are_named_once():
    assert c2.people([{'by': 'Kim'}, {'by': 'Lee'}, {'by': 'Kim'}, {}], 'Ann') == ['Kim', 'Lee', 'Ann']


def test_a_mark_that_no_press_stands_behind_is_no_choice():
    got, saved = words(), {'decisions': {}}
    new, e = c2.press(got, saved, ask(got, saved))
    ds = new['decisions']
    ps = new[c2.PRESSES]
    assert c2.verified_rows(ds, [], ps) == (ds, [])
    assert c2.verified_rows(
        {'ocr_words:11': {'status': 'approved', 'bulk': 'suggested', 'press': e['id'], 'note': 'n'}}, [], ps
    )[0] == {'ocr_words:11': {'note': 'n'}}
    assert c2.verified_rows({'ocr_words:11': {'status': 'approved', 'bulk': 'suggested'}}, [], ps)[0] == {}
    assert c2.verified_rows({**ds, 'ocr_words:0': {**ds['ocr_words:0'], 'status': 'rejected'}}, [], ps)[0][
        'ocr_words:0'
    ] == {'status': 'rejected'}  # changed since: the person's own
    assert c2.verified_rows(
        {}, [{'kind': 'retype', 'target': '1 0', 'value': 'H2', 'bulk': 'suggested', 'press': e['id']}], ps
    )[1] == [{'kind': 'retype', 'target': '1 0', 'value': 'H2'}]
    left = {k: v for k, v in ds.items() if k != 'ocr_words:0'}
    r = c2.records(ps, left)
    assert (
        [len(x['rows']) for x in r] == [9]
        and r[0]['by_hand_since'] == 1
        and r[0]['name'] == 'Misread OCR Words'
        and c2.count({c2.KEY: r}) == 9
    )
    assert c2.records(ps, {}) == [] and c2.of(None) == []


# ------------------------------------------------------------------ "Reject the selected"
def reject(got, saved, **k):
    """ask(), as the page sends a rejection: each row that is on was selected by a person."""
    req = ask(got, saved, action='reject', **k)
    for r in req['rows']:
        r['selected'] = r['on']
    return req


def test_a_rejection_takes_only_rows_that_a_person_selected():
    got, saved = words(noted=(2,)), {'decisions': {'ocr_words:3': {'note': 'look'}}}
    on = {'ocr_words:0', 'ocr_words:3'}
    assert refused(got, saved, ask(got, saved, action='reject', on=on)) == c2.PICK  # the default ticks are no selection
    new, e = c2.press(got, saved, reject(got, saved, on=on), now='T')
    mark = {'status': 'rejected', 'bulk': 'suggested', 'press': e['id']}
    assert (
        new['decisions'] == {'ocr_words:0': mark, 'ocr_words:3': {'note': 'look', **mark}}
        and e['action'] == 'reject'
        and c2.rejects(e)
    )
    assert (
        refused(got, saved, reject(got, saved, on={'ocr_words:2'})) == c2.BY_HAND
    )  # a row with a note goes by its own tick
    r = reject(got, saved, on={'ocr_words:2'})
    r['rows'][2]['by_hand'] = True
    assert c2.press(got, saved, r)[1]['by_hand'] == ['ocr_words:2']
    assert refused(got, saved, reject(got, saved, on=set())) == c2.NONE
    for bad in (None, '', 'Reject', 'remove', True, 1):
        refused(got, saved, {**reject(got, saved), 'action': bad}, 'stale')
    r = reject(got, saved, on=on)
    r['rows'][9]['seen'] = False
    assert refused(got, saved, r) == c2.NOT_SEEN
    r = reject(got, saved, on=on)
    r['rows'][0]['pictures'] = 0
    assert refused(got, saved, r) == c2.NO_PICTURE
    refused(got, {'decisions': {'ocr_words:1': {'note': 'new'}}}, reject(got, saved, on=on), 'stale')
    refused(
        got, {**saved, 'two_windows': {'open': [{'key': 'decision:ocr_words:0'}]}}, reject(got, saved, on=on), 'stale'
    )


def test_the_notes_are_confirmed_before_a_rejection_too():
    note = {'key': 'caption', 'title': c2.CAPTION, 'say': ''}
    g = group([row(i) for i in range(3)], c2.PICTURE, False, [note], rest=[])
    got, saved = {'groups': [g], 'outline': []}, {'decisions': {}}
    assert refused(got, saved, reject(got, saved)) == c2.CONFIRM
    assert c2.press(got, saved, reject(got, saved, confirmed=['caption']))[1]['confirmed'] == [c2.CAPTION]


def test_spellings_are_not_rejected_together():
    got, saved = {'groups': [group([row(i) for i in range(3)], c2.SPELLING, False)], 'outline': []}, {'decisions': {}}
    assert refused(got, saved, reject(got, saved)) == c2.NO_REJECT


def test_undo_the_next_session_and_the_record_know_a_rejection():
    got, saved = words(), {'decisions': {}}
    one, e = c2.press(got, saved, reject(got, saved))
    two, f = c2.press(got, one, ask(got, one, 1))
    assert c2.verified_rows(two['decisions'], [], two[c2.PRESSES]) == (two['decisions'], [])
    held = c2.held(two[c2.PRESSES], two['decisions'])
    assert [x.get('action') for x in held] == ['reject', None]
    rv = {c2.KEY: c2.records(two[c2.PRESSES], two['decisions'])}
    assert [c2.count(x) for x in (c2.approved_of(rv), c2.rejected_of(rv), rv)] == [2, 10, 12] and c2.approved_of(
        None
    ) == []
    two['decisions']['ocr_words:0'] = {'status': 'approved'}  # decided by hand since: it stays
    back, gone, stay = c2.undo(two, e['id'])
    assert (
        (len(gone), stay) == (9, 1)
        and back['decisions']
        == {
            'ocr_words:0': {'status': 'approved'},
            'ocr_words:10': two['decisions']['ocr_words:10'],
            'ocr_words:11': two['decisions']['ocr_words:11'],
        }
        and back[c2.PRESSES] == [f]
    )


def test_rejected_headings_have_their_old_level_again_and_a_skip_is_confirmed():
    got, saved = heads(), {'decisions': {}}
    assert refused(got, saved, reject(got, saved), 'skips')  # the H4 "d" then follows an H2
    new, e = c2.press(got, saved, reject(got, saved, skips=['6 0']))
    assert {d['status'] for d in new['decisions'].values()} == {'rejected'} and 'level' not in e and 'more' not in e
    for k in ({'level': 'H3'}, {'more': [{'obj': '6 0'}]}, {'lang': 'fr'}):
        refused(got, saved, reject(got, saved, **k), 'stale')
    out, g = got['outline'], got['groups'][0]
    out[2]['was'] = g['rows'][0]['was'] = 'P'
    out[3].update(was='H4', now='H4')
    g = group([g['rows'][0], g['rows'][2]], c2.HEADINGS, False, level='H3', look='Serif 12', more=[])
    got = {'groups': [g], 'outline': out}
    with pytest.raises(c2.Refused) as x:
        c2.press(
            got, saved, reject(got, saved, on={'retype:3 0'})
        )  # without the H3 "a", the H4 "b" stands right under an H2
    assert (
        x.value.code == 'skips'
        and [p['obj'] for p in x.value.more['places']] == ['4 0']
        and 'rejecting these lines would skip a heading level in 1 place.' in str(x.value)
    )
    assert c2.press(got, saved, reject(got, saved, on={'retype:3 0'}, skips=['4 0']))[1]['confirmed'] == [
        rankgroups.SKIPS
    ]


# ------------------------------------------------------------------ headings
def heads(notes=(), more=()):
    out = [
        ('1 0', 1, 'Book', 'H1', 'H1'),
        ('2 0', 2, 'One', 'H2', 'H2'),
        ('3 0', 3, 'a', 'H2', 'H3'),
        ('4 0', 4, 'b', 'H2', 'H3'),
        ('5 0', 5, 'c', 'H2', 'H3'),
        ('6 0', 6, 'd', 'H4', 'H4'),
    ]
    outline = [dict(zip(('obj', 'page', 'text', 'was', 'now'), x)) for x in out]
    rows = [
        {'id': f'retype:{x["obj"]}', **x, 'note': None, 'shot': f'h{x["page"]}.png', 'sig': x['obj']}
        for x in outline[2:5]
    ]
    return {
        'groups': [
            group(
                rows,
                c2.HEADINGS,
                False,
                notes,
                level='H3',
                look='Serif 12',
                more=[{'obj': m, 'page': 6, 'text': 'd', 'was': 'H4', 'shot': 'h6.png', 'sig': m} for m in more],
            )
        ],
        'outline': outline,
    }


def test_headings_of_one_look_take_one_level():
    got, saved = heads(more=['6 0']), {'decisions': {}, 'additions': []}
    new, e = c2.press(got, saved, ask(got, saved, level='H3'))
    assert (
        [d['status'] for d in new['decisions'].values()] == ['approved'] * 3
        and e['level'] == 'H3'
        and new['additions'] == []
    )
    new, e = c2.press(got, saved, ask(got, saved, level='H4', skips=['3 0']))
    assert (
        all(d['status'] == 'changed' and d['value'] == 'H4' for d in new['decisions'].values())
        and rankgroups.SKIPS in e['confirmed']
    )
    r = ask(got, saved, level='H3', more=[{'obj': '6 0', 'sig': '6 0', 'seen': True, 'pictures': 1}])
    new, e = c2.press(got, saved, r)
    assert new['additions'] == [
        {'kind': 'retype', 'target': '6 0', 'value': 'H3', 'bulk': 'suggested', 'press': e['id']}
    ] and e['more'] == ['6 0']
    assert c2.verified_rows(new['decisions'], new['additions'], new[c2.PRESSES]) == (new['decisions'], new['additions'])
    back, gone, stay = c2.undo(new, e['id'])
    assert back['additions'] == [] and back['decisions'] == {} and 'add:retype:6 0' in gone and stay == 0
    refused(got, {**saved, 'additions': [{'kind': 'retype', 'target': '6 0', 'value': 'H2'}]}, r, 'stale')
    for bad in ({'seen': False}, {'pictures': 0}):
        refused(got, saved, {**r, 'more': [{**r['more'][0], **bad}]})
    for bad in ('H1', 'H7', '', None, 'P'):
        refused(got, saved, ask(got, saved, level=bad))


def test_a_skipped_level_is_confirmed_for_the_places_shown_only():
    got, saved = heads(), {'decisions': {}}
    r = ask(got, saved, level='H4')
    with pytest.raises(c2.Refused) as e:
        c2.press(got, saved, r)
    assert (
        e.value.code == 'skips'
        and e.value.more['places'][0]['obj'] == '3 0'
        and e.value.more['places'][0]['level'] == 'H4'
    )
    assert [p['obj'] for p in e.value.more['places']] == ['3 0'] and c2.press(got, saved, {**r, 'skips': ['3 0']})[1][
        'confirmed'
    ] == [rankgroups.SKIPS]
    now = {'decisions': {'retype:3 0': {'status': 'rejected'}}}
    assert refused(got, now, ask(got, now, level='H4', skips=['3 0']), 'skips')  # now "b" is the one that skips


def test_the_notes_of_the_level_that_was_chosen():
    got, saved = heads(), {'decisions': {}}
    g = got['groups'][0]
    note = {'key': 'sharedH4', 'title': 'Different Printed Look', 'say': ''}
    g['levels'] = {'H3': [], 'H4': [note]}
    c2.press(got, saved, ask(got, saved, level='H3'))
    r = ask(got, saved, level='H4', skips=['3 0'])
    assert refused(got, saved, r) == c2.BY_HAND
    for x in r['rows']:
        x['selected'] = True
    assert (
        refused(got, saved, {**r, 'confirmed': ['sharedH3']}) == c2.CONFIRM
        and 'Different Printed Look' in c2.press(got, saved, {**r, 'confirmed': ['sharedH4']})[1]['confirmed']
    )


def test_a_row_with_a_note_of_its_own_is_never_selected_with_the_others():
    for ten in (False, True):
        got, saved = heads([{'key': 'look', 'title': 'Printed Look Not Readable', 'say': ''}]), {'decisions': {}}
        g = got['groups'][0]
        g['ten'] = ten
        g['rows'][0]['note'] = 'Printed Look Not Readable'
        g['rows'][1]['note'] = 'Looks Like a Sentence'
        r = ask(got, saved, level='H3', confirmed=['look'])
        for x in r['rows']:
            x['selected'] = True
        assert refused(got, saved, r) == c2.BY_HAND
        r['rows'][1]['by_hand'] = True
        e = c2.press(got, saved, r)[1]
        assert e['by_hand'] == ['retype:4 0'] and e['selected'] == ['retype:3 0', 'retype:5 0']


def test_more_lines_with_a_note_are_ticked_by_hand():
    got, saved = heads(more=['6 0']), {'decisions': {}}
    got['groups'][0]['more'][0]['note'] = 'Looks Like a Sentence'
    x = {'obj': '6 0', 'sig': '6 0', 'seen': True, 'pictures': 1}
    assert refused(got, saved, ask(got, saved, level='H3', more=[x])) == c2.BY_HAND and c2.press(
        got, saved, ask(got, saved, level='H3', more=[{**x, 'by_hand': True}])
    )[1]['more'] == ['6 0']


def test_every_other_part_of_the_order_keeps_its_lines_out():
    """A heading that is split from its text, moved, merged or described: whatever name the order gives that part."""
    ai = {
        'retype': [{'obj': '1 0', 'type': 'H3'}],
        'split_headings': [{'obj': '2 0', 'end': 12}],
        'move_text': [{'obj': '3 0', 'before': '4 0'}],
        'merges': [{'objs': ['5 0', '6 0']}],
        'artifacts': {'elements': [{'obj': '7 0'}], 'untagged': [{'obj': '8 0'}]},
        'language_parts': {'forms': [{'obj': '9 0'}]},
    }
    assert c2.named(ai) == {'2 0', '3 0', '4 0', '5 0', '6 0', '8 0'} and c2.named(None) == set()


def test_notes_on_a_whole_look_are_confirmed_first_and_ticked_by_hand():
    got, saved = heads([{'key': 'look', 'title': 'Different Printed Look', 'say': '…'}]), {'decisions': {}}
    r = ask(got, saved, level='H3')
    assert refused(got, saved, {**r, 'confirmed': ['look']}) == c2.BY_HAND
    for x in r['rows']:
        x['by_hand'] = True
    assert refused(got, saved, r) == c2.CONFIRM
    assert c2.press(got, saved, {**r, 'confirmed': ['look']})[1]['confirmed'] == ['Different Printed Look']


# ------------------------------------------------------------------ what may stand in a group
def test_a_dot_the_scan_may_not_show_however_it_is_written():
    for a, b in (
        ('samsara', 'saṃsara'),
        ('samsara', unicodedata.normalize('NFD', 'saṃsara')),
        ('Nirvana', 'Nirvaṇa'),
        ('MANI', 'MAṆI'),
        ('samsiira', 'saṃsāra'),
    ):
        assert c2.adds_dot(a, b), (a, b)
    for a, b in (
        ('saṃsara', 'saṃsāra'),
        ('nibbiina', 'nibbāna'),
        (unicodedata.normalize('NFD', 'maṇi'), 'maṇī'),
        ('atman', 'ātman'),
        ('atta', 'aṭṭa'),
    ):
        assert not c2.adds_dot(a, b), (a, b)


def word(a, b, n=1):
    return {
        'id': f'ocr_words:{a}',
        'key': 'ocr_words',
        'before': a,
        'ai': b,
        'context': {'count': n, 'word': 'x.png', 'word_id': a},
    }


def test_which_ocr_words_stay_cards_of_their_own():
    alone = lambda *a: bool(c2.word_alone(word(*a)))
    assert not alone('nibbiina', 'nibbāna', 8) and alone('nibbiina', 'nibbāna', 9) and alone('nibbiina', 'nibbāna', 0)
    assert (
        alone('l0ve', 'love')
        and alone('love', '1ove')
        and alone('abc', 'wholly')
        and alone('ofthe', 'of the')
        and alone('same', 'same')
    )
    assert c2.word_alone({**word('a1b', 'x'), 'context': {'count': 1}})
    why = {}
    its = [word('aaab', 'aaāb'), word('bbbc', 'bbḃc'), word('cccd', 'ccċd', 2), word('ddde', 'ddḋe')]
    at = {k: [(1, [0, 0, 1, 1])] for k in ('aaab', 'bbbc', 'cccd', 'ddde')}
    g = c2.word_groups(its, at, {'ddde'}, why)[0]
    assert (
        [r['ocr'] for r in g['rows']] == ['aaab', 'bbbc']
        and 'not the ones counted' in why['ocr_words:cccd']
        and 'longer word' in why['ocr_words:ddde']
    )
    assert c2.word_groups(its[:1] * 2, at, set(), {}) == []  # two readings of one form


def rule(k, notes=()):
    return {
        'id': f'artifacts.text_rules:{k}',
        'key': 'artifacts',
        'loc': ['artifacts', 'text_rules', k],
        'ai': {'band': 'top'},
        'context': {'notes': list(notes)},
    }


def hid(card, page, text, **k):
    return {'card': card, 'page': page, 'text': text, 'as': 'text', 'edge': 'top', **k}


def test_running_heads_group_only_when_every_line_repeats_the_same_words():
    lines = [
        hid(1, 3, '12 The Book'),
        hid(1, 5, 'The Book 14'),
        hid(2, 7, 'The Book xiv'),
        hid(3, 9, 'The Book 20'),
        hid(3, 11, 'The Books 22'),
        hid(4, 13, '24'),
    ]
    why = {}
    (g,) = c2.running_groups(
        [rule(k) for k in range(5)],
        {'hidden_lines': lines, 'hidden_odd': [{'page': 7, 'edge': 'top', 'text': 'The Book xiv'}]},
        (),
        why,
    )
    assert (
        g['words'] == 'The Book'
        and [r['id'][-1] for r in g['rows']] == ['0', '1']
        and [r['note'] for r in g['rows']] == [None, c2.UNSURE]
        and g['rows'][1]['lines'][0]['odd']
    )
    assert [len(r['lines']) for r in g['rows']] == [2, 1] and set(why) == {
        f'artifacts.text_rules:{k}' for k in (2, 3, 4)
    }
    assert (
        c2.running_groups(
            [rule(0), rule(1)], {'hidden_lines': [hid(1, 3, 'The Book'), hid(2, 5, 'The Book', part=True)]}, (), {}
        )
        == []
    )


def form(t, why='indeterminate', conf='high', **k):
    return {
        'id': f'language:{t}',
        'key': 'language_parts',
        'ai': None,
        'label': t,
        'page': 1,
        'context': {'why': why, 'confidence': conf, 'places': 1, 'page_list': [1], 'form_key': t, **k},
    }


def test_phonetic_spellings_need_the_answer_and_two_alphabets():
    its = [form(t) for t in ('tisέmbə', 'bάθε', 'aŋӓ')] + [
        form('eŋuwə', 'english'),
        form('ӓrriba', conf='medium'),
        form('θ'),
        form('real'),
    ]
    ctx = {i['label']: f'a [{i["label"]}] b' for i in its}
    (g,) = c2.spelling_groups(its, ctx, {})
    assert [r['form'] for r in g['rows']] == ['tisέmbə', 'bάθε', 'aŋӓ'] and {x['form'] for x in g['left']} == {
        'ӓrriba',
        'θ',
        'real',
    }
    assert c2.spelling_groups(its[:3], {}, {}) == []  # no words around them to judge by


def test_real_words_with_such_letters_never_group():
    """Anindilyakwa forms of `translation`, with the Cyrillic letter that its PDF has for "ä": they look like phonetic spelling, and the AI named their
    language. With no language named they would still need the AI's sure "belongs to none"."""
    real = (
        'Ŋarrӓnugwa',
        'Nuŋwӓnigba laŋwa warga',
        'Neŋgӓŋ girraja ayaugwa agina yine maginama nuŋgulaŋwa manja',
        'nӓnelarrgama Nänugwänigba',
    )
    ctx = {t: 'x' for t in real}
    assert (
        all(map(c2._mixed, real))
        and c2.spelling_groups([{**form(t, 'language'), 'ai': 'aoi'} for t in real], ctx, {}) == []
    )
    for why, sure in (('language', 'high'), ('candidates', 'high'), (None, 'high'), ('indeterminate', 'medium')):
        assert c2.spelling_groups([form(t, why, sure) for t in real], ctx, {}) == [], (why, sure)
