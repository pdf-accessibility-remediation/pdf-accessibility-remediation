"""#227 (wave C2): fewer clicks on the review page for the same decisions: one box for a publisher's tag that is wrong on many English words, a button that
approves a page of word forms and shows the next, and a symbol's text entered in the row that names it. Made-up entries, no book content.

    python -m pytest tests/test_review_fewer_clicks.py -q
"""

import json, os, re, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import langtag, workorder_check  # noqa: E402
from review import core  # noqa: E402
from test_check_gaps import OK, gap, link  # noqa: E402
from test_code_conflicts import DIGEST, form, page_items  # noqa: E402
from test_hidden_lines_list import drawn  # noqa: E402


# ------------------------------------------------------------------ one wrong publisher's tag on many English words
def wrong(word, n=0, cur='fr-FR', conf='high', why='english', **more):
    return {
        **form(word, 'en', 'an English word', confidence=conf),
        'key': f'existing|{word}',
        'group': 'existing',
        'class': ['existing'],
        'current': cur,
        'tag': False,
        'why': why,
        'person': True,
        **more,
    }


MANY = [wrong(f'word{i}') for i in range(6)]
OTHERS = [
    wrong('medium', conf='medium'),
    wrong('mot', why='language', lang='fr'),
    wrong('alone', cur='de'),
    wrong('good', cur='en-GB'),
    form('mappō', 'ja-Latn', 'Japanese'),
]


def test_only_english_words_found_with_high_confidence_under_one_wrong_tag_make_the_group():
    got = core.publisher_tags(MANY + OTHERS)
    assert sorted(got) == list(range(6)) and got[0] == {
        'lang': 'fr-FR',
        'name': langtag.name('fr-FR') or 'fr-FR',
        'of': 6,
    }
    assert (
        core.publisher_tags(MANY[:4] + OTHERS) == {}
        and core.publisher_tags(None) == {}
        and core.publisher_tags([None, *MANY])
        and not core.publisher_tags([{**f, 'tag': True} for f in MANY])
    )


def test_the_group_removes_or_keeps_the_tags_and_says_so_in_the_record():
    w, items = page_items(MANY + OTHERS)
    (box,) = core.language_summary(items)['publisher_tags']
    ids = [r['id'] for r in box['rows']]
    assert len(ids) == 6
    for st, decided, n in (
        ('rejected', 'remove', {'removed': 6, 'kept': 0}),
        ('approved', 'kept', {'removed': 0, 'kept': 6}),
    ):
        dec = {i: {'status': st, 'bulk': 'publisher_tag'} for i in ids}
        out = core.apply_decisions(w, items, dec)
        f = out['language_parts']['forms']
        assert (
            [x.get('decided') for x in f] == [decided] * 6 + [None] * 5
            and not any('group_approval' in x for x in f)
            and not workorder_check.check_language_parts(out, 3)
        )
        lr = core.language_review(items, dec)
        assert lr['publisher_tag'] == n and lr['not_reviewed'] == 5
    one = {
        ids[0]: {'status': 'approved'},
        **{i: {'status': 'rejected', 'bulk': 'publisher_tag'} for i in ids[1:]},
    }  # one of them decided on its own row
    assert [x.get('decided') for x in core.apply_decisions(w, items, one)['language_parts']['forms'][:6]] == [
        'kept'
    ] + ['remove'] * 5


def test_no_other_word_form_and_no_other_choice_can_use_the_group_button():
    w, items = page_items(MANY + OTHERS)
    by = {it['label']: it for it in items}
    for word in ('medium', 'mot', 'alone', 'mappō'):
        assert not core.group_ok(by[word], {'status': 'rejected', 'bulk': 'publisher_tag'}), word
    assert not core.group_ok(
        by['word1'], {'status': 'changed', 'value': 'ja', 'bulk': 'publisher_tag'}
    ) and not core.group_ok(by['word1'], {'status': 'approved', 'bulk': 'all_shown'})
    assert core.group_ok(by['word1'], {'status': 'rejected', 'bulk': 'publisher_tag'}) and core.group_ok(
        by['word1'], {'status': 'changed', 'value': 'ja'}
    )


def languages(items):
    return {**core.language_summary(items), 'page': 3}


def on_page(tmp_path, monkeypatch, say, forms, **more):
    _, items = page_items(forms)
    return drawn(tmp_path, monkeypatch, say=say, items=items, languages=languages(items), check=None, **more)


def test_the_box_lists_every_word_form_and_undo_leaves_one_decided_by_hand(tmp_path, monkeypatch):
    html, again, left = on_page(
        tmp_path,
        monkeypatch,
        '[langConflicts(), (conflictLeft(CONFLICTS()[0]).forEach(id => langSet(id, "rejected", undefined, "publisher_tag")), langSet(CONFLICTS()[0].rows[0].id, "approved"), langConflicts()),'
        ' conflictSet(CONFLICTS()[0]).length]',
        MANY + OTHERS,
    )
    assert (
        html.count('<li>') == 6
        and 'on 6 English Word Forms' in html
        and re.search(r'>Remove the [^<]+ tag \(6\)</button>', html)
        and re.search(r'>Keep the [^<]+ tag \(6\)</button>', html)
        and 'data-conflict-act="undo"' not in html
    )
    assert '>Undo (5)</button>' in again and left == 5 and 'All 6 reviewed' in again


# ------------------------------------------------------------------ approve a page of word forms and show the next
def test_the_second_button_is_there_only_while_a_page_or_a_language_follows(tmp_path, monkeypatch):
    fs = [form(f'wa{i}', 'ja-Latn', 'Japanese') for i in range(4)] + [
        form(f'to{i}', 'ko-Latn', 'Korean') for i in range(2)
    ]
    say = (
        '(() => { const [a, b] = LANGS.groups, out = []; langPage[a.group] = 1; out.push(langNextOf(a)); langPage[a.group] = 2; out.push(langNextOf(a)); out.push(langNextOf(b));'
        ' langRows[a.group] = a.ids.slice(0, 3).map(id => ({ id, bulk: true })); langPage[a.group] = 1; out.push(langBar(a), langBar(b)); a.ids.slice(3).forEach(id => langSet(id, "approved")); out.push(langNextOf(a)); return out; })()'
    )
    first, second, last, bar, end, skips = on_page(tmp_path, monkeypatch, say, fs)
    assert (
        first[1] == 2 and second[0] != first[0] and second[1] == 1 and last is None and skips == second
    )  # a page that is decided already is passed over
    assert '>Approve all on this page and show the next</button>' in bar and 'show the next' not in end


def test_it_moves_on_only_when_the_page_is_decided_and_saved(tmp_path, monkeypatch):
    fs = [
        form(f'wa{i}', 'ja-Latn', 'Japanese', confidence='high' if i != 1 else 'low', tag=i != 1) for i in range(5)
    ] + [form(f'ko{i}', 'ko-Latn', 'Korean') for i in range(4)]
    src = open(os.path.join(os.path.dirname(core.__file__), 'page.html'), encoding='utf-8').read()
    fn = src[src.index('async function langApproveNext(') :]
    fn = fn[: fn.index('\n}\n')]
    assert (
        fn.index('if (at) {') < fn.index('await langSaved()') < fn.index('langGo(to[0], to[1])')
        and 'still needs' in fn
        and "+ ' a decision.'" in fn
    )
    saved = src[src.index('async function langSaved(') :]
    assert (
        "return !dirty && !saving && !document.getElementById('saveAlert').textContent" in saved[: saved.index('\n}\n')]
    )
    n = on_page(
        tmp_path,
        monkeypatch,
        '(() => { const g = LANGS.groups.find(x => x.count === 4 && x.bulk) || LANGS.groups[0]; langPage[g.group] = 1; langRows[g.group] = g.ids.slice(0, 3).map((id, i) => ({ id, bulk: i !== 1, form: "x", pages: [], places: 1 }));'
        ' langApproveNext(g.group); return Object.values(state.decisions).filter(d => d.bulk === "all_shown").length; })()',
        fs,
    )
    assert n == 2  # the row that needs a choice of its own is left


# ------------------------------------------------------------------ a symbol's text, entered in its row
def test_a_symbols_field_stands_only_in_a_row_that_is_open_beside_its_drawing_and_places(tmp_path, monkeypatch):
    spot = lambda n: {'obj': f'{n} 0', 'page': n, 'label': None, 'image': None, 'before': 'a', 'after': 'b'}
    gs = [{'image': 'd1.png', 'places': [spot(1), spot(2)]}]
    adds = {
        'actual_text': [
            {'id': f'add:actual_text:{n} 0', 'kind': 'actual_text', 'target': f'{n} 0', 'page': n} for n in (1, 2)
        ]
    }
    g = gap(
        'glyphs_without_text',
        'Symbols',
        *[link(f'{n} 0', 'No spoken text', n, add={'kind': 'actual_text', 'target': f'{n} 0'}) for n in (1, 2)],
    )
    shut, open_, none = drawn(
        tmp_path,
        monkeypatch,
        say=f'(gotCheck({json.dumps({"problems": OK, "gaps": [g]})}, state.saved_at), [checkBody(), (symOpen.add(0), checkBody()), (symOpen.clear(), checkBody())])',
        items=[],
        check=None,
        symbols=gs,
        addable=adds,
    )
    assert 'data-sym-text' not in shut and 'aria-expanded="false"' in shut and shut == none
    assert (
        'aria-expanded="true"' in open_
        and open_.count('data-sym-text') == 1
        and '_audit/d1.png' in open_
        and open_.count('<mark>▯</mark>') == 2
        and '>Use this text</button>' in open_
        and '>Leave without text</button>' in open_
    )
