"""The review page's Languages section, its whole script run on a small document (pagerun.py): an answer that comes late changes nothing, the
places ticked under "Add a word form" stay as the person left them, a group's Undo counts what it can still undo, and the focus stays on the
button that was pressed."""

import itertools
import json

import pagerun
import pytest
from review import core

LONG = 'Kaʻōnohi "o" <ka> lā & ' + 'humuhumunukunukuāpuaʻa ' * 5 + 'end'
FORMS = [('sensei', 'ja-Latn'), ('kimono', 'ja-Latn'), (LONG, 'ja-Latn'), ('aloha', 'haw'), ('Kalena', None)]


def row(form, ai):
    return {
        'id': f'language:single|{form}',
        'kind': core.LANG_KIND,
        'key': 'language_parts',
        'label': form,
        'ai': ai,
        'context': {
            'form_key': f'single|{form}',
            'places': 3,
            'page_list': [1, 2, 3],
            'bulk': bool(ai),
            'confidence': 'high',
            **({'lang_name': 'Japanese (Romanized)' if ai == 'ja-Latn' else 'Hawaiian'} if ai else {'why': 'name'}),
        },
    }


@pytest.fixture(scope='module')
def book(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('REVIEW_DRYRUN', 'off')
        patch.setenv('VERAPDF', 'off')
        page, data = pagerun.served(tmp_path_factory.mktemp('book'))
    items = [row(*f) for f in FORMS]
    langs = {**data['languages'], **core.language_summary(items)}
    rows = {g['group']: core.language_rows(items, g['group']) for g in langs['groups']}
    adds = [
        {'kind': 'language_form', 'target': t, 'value': {'lang': 'haw', 'places': ['1:0-3'], 'count': 1}, 'by': 'Kim'}
        for t in ('mele', 'hula', 'lei')
    ]
    data = {**data, 'languages': langs, 'items': [], 'saved': {'reviewer': 'Kim', 'additions': adds}}
    return page, data, rows


START = """
const ROWS = %s, PLACES = [1, 2, 3].map(n => ({ id: n + ':0-4', page: n, context: ['a', 'word', 'b'], text: 'word', ok: true })), SERVER = /server/;
page.answers['/languages.json'] = (b, url) => [200, ROWS[new URL(url, 'http://x').searchParams.get('group')]];
page.answers['/lang-places'] = () => [200, { places: PLACES }];
page.answers['/keep'] = page.answers['/draft'] = () => [200, { base: 'v0' }];
for (const p of ['/lang-find', '/lang-tag', '/save', '/dict-search', '/ocr-misreads.json', '/dict-sample']) page.held.add(p);
const asked = p => page.asked[p] || [], last = p => asked(p).at(-1), found = more => [200, { state: 'found', form: page.need('#langAddField').value, total: 3 + (more || 0), ok: 3 + (more || 0), more: more || 0, places: PLACES }];
const q = s => '"' + CSS.escape(s) + '"', langRow = f => '#lang-' + CSS.escape('language:single|' + f), addRow = f => '#card-' + CSS.escape('add:language_form:' + f);
const openAll = async () => { for (const d of document.querySelectorAll('#languages details[data-group]')) if (!d.open) page.click(d.querySelector('summary')); await page.wait(4); };
const openAdd = () => { if (page.need('#langAddBox').hidden) page.click('#langAddOpen'); };
const find = async (word, ...answer) => { openAdd(); page.type('#langAddField', word); page.click('#langAddFind'); if (answer.length) { if ((answer[1] || {}).state === 'found') answer[1].form = word; last('/lang-find').answer(...answer); await page.wait(2); } };
const boxes = () => document.querySelectorAll('#langAddResult input[data-pid]').map(x => x.checked ? 1 : 0).join('');
const tidy = v => JSON.stringify(v, (k, x) => k === 'saved_at' ? undefined : x);
const shot = () => tidy([langBox.innerHTML, langBox.querySelectorAll('input, select').map(x => [x.value, x.checked]), page.focus(), state, CUSTOM_NAMES, LADD, page.text('#saveAlert'), page.text('#progress')]);
"""


@pytest.fixture
def ran(book, tmp_path):
    page, data, rows = book

    def go(steps, change=None):
        return pagerun.run(tmp_path, page, {**data, **(change or {})}, START % json.dumps(rows) + steps)

    return go


# ------------------------------------------------------------------ the places ticked under "Add a word form"
def test_the_ticked_places_and_select_all_survive_every_redraw(ran):
    """Every way to tick them, then every way the section is drawn again: the same boxes, and "Select all" still means every place only where it stands.
    None ticked is a choice like any other."""
    out = ran("""
    const first = '#ladd-0', ways = {
      untouched: [() => {}, '111', false], none: [() => page.click('[data-ladd=none]'), '000', false], all: [() => page.click('[data-ladd=all]'), '111', true],
      one_off: [() => page.tick(first), '011', false], off_and_on: [() => { page.tick(first); page.tick(first); }, '111', false],
      all_but_one: [() => { page.click('[data-ladd=all]'); page.tick(first); }, '011', false], only_one: [() => { page.click('[data-ladd=none]'); page.tick(first); }, '100', false],
      each_by_hand: [() => { page.click('[data-ladd=none]'); ['#ladd-0', '#ladd-1', '#ladd-2'].forEach(page.tick); }, '111', false] };
    const custom = async () => { page.choose('#langAddLang', '__custom'); page.type('#langAddTag', 'pau'); page.click('[data-ladd=customuse]'); last('/lang-tag').answer(200, { tag: 'pau', name: 'Palauan' }); await page.wait(2); };
    const redraws = { section: () => renderLanguages(), other_window: () => { state.additions = JSON.parse(JSON.stringify(state.additions)); twDraw([]); }, custom,
      other_removed: () => page.at(addRow('lei')) && page.click(addRow('lei') + ' [data-ladd=remove]'), other_edited: () => page.choose(addRow('hula') + ' [data-ladd=rowlang]', 'ja') };
    const wrong = []; let n = 0;
    for (const [w, [act, want, all]] of Object.entries(ways)) for (const [r, draw] of Object.entries(redraws)) for (const more of [0, 47]) {
      state.additions = JSON.parse(JSON.stringify(DATA.saved.additions)); renderLanguages(); await find('pono' + ++n, ...found(more)); page.need('#langAddedFold').open = true; act();
      const before = [boxes(), LADD.all, LADD.picked === null]; await draw(); await draw();
      const after = [boxes(), LADD.all, LADD.picked === null];
      if (tidy(before) !== tidy([want, all, w === 'untouched']) || tidy(after) !== tidy(before)) wrong.push([w, r, more, before, after]);
      if (r === 'section') {                             // what is added: every place only while "Select all" stands past a cut list
        page.choose('#langAddLang', 'haw'); page.click('[data-ladd=save]'); const a = state.additions.at(-1), one = want.split('1').length - 1;
        if (!one) { if (a.target.startsWith('pono')) wrong.push([w, 'added with none']); }
        else if (a.target !== 'pono' + n || !!a.value.all !== (all && !!more) || a.value.count !== (all && more ? 50 : one)) wrong.push([w, r, more, a]);
      }
    }
    return [wrong, n];""")
    assert out == [[], 80]


def test_a_new_search_or_a_changed_word_lets_nothing_of_the_last_one_be_added(ran):
    """The panel after a search with results, then each other outcome, or a letter typed: no place, no "Add the word form", also after a redraw."""
    out = ran("""
    const ends = { blank: ['   '], duplicate: ['mele'], failed: ['kai', 500, { error: 'No.' }], held: ['kai', 200, { state: 'held' }], listed: ['kai', 200, { state: 'listed', form: 'kai' }],
      missing: ['kai', 200, { state: 'not_found' }], waiting: ['kai'], offline: ['kai'] };
    const wrong = [];
    for (const [k, [word, ...answer]] of Object.entries(ends)) {
      await find('pono', ...found()); page.click('[data-ladd=none]'); page.choose('#langAddLang', 'haw');
      await find(word, ...answer); if (k === 'offline') { last('/lang-find').fail(); await page.wait(2); }
      for (const draw of [() => {}, renderLanguages]) { draw(); if (page.at('[data-ladd=save]') || boxes() || (LADD.res && LADD.res.state === 'found') || LADD.picked || LADD.lang || LADD.all) wrong.push([k, LADD]); }
    }
    await find('pono', ...found()); page.type('#langAddField', 'pon'); const typed = [!!page.at('[data-ladd=save]'), LADD.res, page.need('#langAddField').value]; renderLanguages();
    await find('pono', ...found()); page.click('#langAddOpen'); renderLanguages();
    return [wrong, typed, page.need('#langAddField').value, page.need('#langAddBox').hidden];""")
    assert out == [[], [False, None, 'pon'], 'pono', True]


# ------------------------------------------------------------------ answers that come late
ASK = """
const TAG = [200, { tag: 'pau', name: 'Palauan' }], waits = {
  find: { path: '/lang-find', ask: () => find('pono'), field: '#langAddField', good: () => found(), text: ['pono', 'pon'] },
  panel_tag: { path: '/lang-tag', ask: async () => { await find('pono', ...found()); page.choose('#langAddLang', '__custom'); page.type('#langAddTag', 'pau'); page.click('[data-ladd=customuse]'); }, field: '#langAddTag', good: () => TAG,
    text: ['pau', 'pa'], list: ['#langAddLang', 'haw'] },
  added_tag: { path: '/lang-tag', ask: async () => { page.choose(addRow('mele') + ' select', '__custom'); page.type(addRow('mele') + ' input', 'pau'); page.click(addRow('mele') + ' [data-ladd=rowtaguse]'); }, field: addRow('mele') + ' input',
    good: () => TAG, text: ['pau', 'pa'], list: [addRow('mele') + ' select', 'ja'] },
  row_tag: { path: '/lang-tag', ask: async () => { page.choose(langRow('sensei') + ' select', '__custom'); page.type(langRow('sensei') + ' .lang-custom input', 'pau'); page.click(langRow('sensei') + ' [data-lang=customuse]'); },
    field: langRow('sensei') + ' .lang-custom input', good: () => TAG, text: ['pau', 'pa'], list: [langRow('sensei') + ' select', 'ja'] },
};
const finish = () => page.click('#finish'), refused = async () => { finish(); last('/save').answer(500, {}); await page.wait(3); page.need('#finishDialog').close(); await page.wait(3); };
const W = waits[KIND], ends = { good: W.good(), refused: [400, { error: 'Not a tag of a language.' }], offline: null };
const reply = async (r, end) => { if (ends[end]) r.answer(...ends[end]); else r.fail(); await page.wait(3); };
await openAll(); page.need('#langAddedFold').open = true; await page.wait();
"""
KINDS = ['find', 'panel_tag', 'added_tag', 'row_tag']
CHANGES = {
    'typed_and_back': 'page.type(W.field, W.text[1]); page.type(W.field, W.text[0]);',
    'typed': 'page.type(W.field, W.text[1]);',
    'drawn_again': 'renderLanguages(); await page.wait(2);',
    'other_window': 'state = JSON.parse(JSON.stringify(state)); twDraw([]); await page.wait(2);',
    'finish_under_way': 'finish(); await page.wait(2);',
    'finish_refused': 'await refused();',
    'finished': 'finished = true;',
    'another_choice': "page.type(W.field, W.text[0]); page.need(W.list[0]).value = ''; page.choose(...W.list); await page.wait(2);",
    'removed_and_added': "const a = state.additions[0]; page.click(addRow('mele') + ' [data-ladd=remove]'); state.additions.unshift(a); renderLanguages(); await page.wait(2);",
    'decided': "page.click(langRow('sensei') + ' [data-lang=drop]');",
    'decided_and_back': "page.click(langRow('sensei') + ' [data-lang=drop]'); page.click(langRow('sensei') + ' [data-lang=clear]');",
}
ONLY = {
    'another_choice': KINDS[1:],
    'removed_and_added': ['added_tag'],
    'decided': ['row_tag'],
    'decided_and_back': ['row_tag'],
}


@pytest.mark.parametrize('kind', KINDS)
def test_an_answer_counts_when_nothing_changed_meanwhile(ran, kind):
    good, bad, offline = [
        ran(
            f'const KIND = {json.dumps(kind)};'
            + ASK
            + f"""await W.ask(); const before = shot(); await reply(last(W.path), {json.dumps(end)}); const d = state.decisions['language:single|sensei'];
    return [shot() !== before, page.focus(), (LADD || {{}}).lang, state.additions[0].value.lang, d ? d.value : null, boxes(), langBox.querySelectorAll('.field-err').filter(x => !x.hidden).map(x => x.textContent)];"""
        )
        for end in ('good', 'refused', 'offline')
    ]
    assert good[0] and bad[0] and offline[0] and not good[-1] and len(bad[-1]) == len(offline[-1]) == 1
    assert 'Not a tag of a language.' in bad[-1][0] and "can't reach its server" in offline[-1][0]
    want = {
        'find': ('langAddH', None, 'haw', None, '111'),
        'panel_tag': ('langAddLang', 'pau', 'haw', None, '111'),
        'added_tag': ('select rowlang add:language_form:mele', None, 'pau', None, ''),
        'row_tag': ('select change language:single|sensei', None, 'haw', 'pau', ''),
    }[kind]
    assert tuple(good[1:6]) == want


@pytest.mark.parametrize(
    'kind, change', [(k, c) for k, c in itertools.product(KINDS, CHANGES) if k in ONLY.get(c, KINDS)]
)
def test_a_late_answer_changes_nothing(ran, kind, change):
    """Good news, a refusal and a lost connection alike: the page, the choices, the focus and the messages are as they were before it came."""
    out = ran(
        f'const KIND = {json.dumps(kind)};'
        + ASK
        + f"""const wrong = [];
    for (const end of ['good', 'refused', 'offline']) {{
      if (finished || finishing) {{ finished = finishing = false; }} state.decisions = {{}}; state.additions = JSON.parse(JSON.stringify(DATA.saved.additions)); LADD = null; renderLanguages(); await openAll();
      await W.ask(); const r = last(W.path); await (async () => {{ {CHANGES[change]} }})(); const before = shot(); await reply(r, end);
      const after = shot(); if (after !== before) {{ let i = 0; while (after[i] === before[i]) i++; wrong.push([end, before.slice(i - 80, i + 160), after.slice(i - 80, i + 160)]); }}
      if ({json.dumps(change)} === 'finish_under_way') {{ last('/save').answer(500, {{}}); await page.wait(3); page.need('#finishDialog').close(); await page.wait(3); }}
    }}
    return [wrong, asked(W.path).length];"""
    )
    assert out[0] == [] and out[1] >= 3


@pytest.mark.parametrize('kind', KINDS)
@pytest.mark.parametrize('order', ['old first', 'new first'])
def test_only_the_last_request_of_a_field_is_answered(ran, kind, order):
    """Pressed twice for the same words: the first answer does nothing, whichever comes first, and the second one counts."""
    out = ran(
        f'const KIND = {json.dumps(kind)};'
        + ASK
        + f"""await W.ask(); const button = {{ find: '#langAddFind', panel_tag: '[data-ladd=customuse]', added_tag: addRow('mele') + ' [data-ladd=rowtaguse]', row_tag: langRow('sensei') + ' [data-lang=customuse]' }}[KIND];
    const old = last(W.path); page.click(button); const nu = last(W.path); if (old === nu) return 'one request';
    const old_ = async () => {{ const b = shot(); await reply(old, 'refused'); return b === shot(); }}, nu_ = async () => {{ const b = shot(); await reply(nu, 'good'); return b !== shot(); }};
    return {'[await old_(), await nu_()]' if order == 'old first' else '[await nu_(), await old_()]'};"""
    )
    assert out == [True, True]


def test_rows_wait_for_their_own_answers(ran):
    """Two tags asked for at once, answered in the other order, while a third is typed: each row gets its own, and the typing and the focus stay."""
    out = ran("""await openAll(); page.need('#langAddedFold').open = true;
    const ask = (at, tag, ok) => { page.choose(at + ' select', '__custom'); page.type(at + ' .lang-custom input', tag); page.click(at + ' ' + ok); return last('/lang-tag'); };
    const a = ask(addRow('mele'), 'pau', '[data-ladd=rowtaguse]'), b = ask(addRow('hula'), 'chk', '[data-ladd=rowtaguse]'), c = ask(langRow('sensei'), 'yap', '[data-lang=customuse]'), d = ask(langRow('kimono'), 'pon', '[data-lang=customuse]');
    page.choose(addRow('lei') + ' select', '__custom'); page.type(addRow('lei') + ' input', 'ga'); const typing = document.activeElement;
    for (const r of [d, b, c, a]) { r.answer(200, { tag: r.body.tag, name: 'N' }); await page.wait(2); }
    return [state.additions.map(x => x.value.lang), ['sensei', 'kimono'].map(f => state.decisions['language:single|' + f].value), document.activeElement === typing, typing.isConnected, typing.value, page.need('#langAddedFold').open];""")
    assert out == [['pau', 'chk', 'haw'], ['yap', 'pon'], True, True, 'ga', True]


@pytest.mark.parametrize('end', ['r.answer(400, { error: "Not a tag." })', 'r.fail()'])
def test_a_refusal_never_takes_the_field_a_person_is_typing_in(ran, end):
    """A tag refused or lost in two rows and in the panel, and each way a search can end: said, and shown at its own field, while the typing goes on elsewhere."""
    out = ran(
        """await openAll(); page.need('#langAddedFold').open = true; const seen = [], mine = () => page.need(addRow('lei') + ' input');
    const typing = () => { page.choose(addRow('lei') + ' select', '__custom'); page.type(mine(), 'ga'); }, kept = w => { if (document.activeElement !== mine() || mine().value !== 'ga') seen.push([w, page.focus(), mine().value]); };
    const ask = (at, ok) => { page.choose(at + ' select', '__custom'); page.type(at + ' .lang-custom input', 'pau'); page.click(at + ' ' + ok); return last('/lang-tag'); }, end = async r => { END; await page.wait(3); };
    const errs = at => page.need(at).querySelectorAll('.field-err').filter(x => !x.hidden).length;
    const a = ask(addRow('mele'), '[data-ladd=rowtaguse]'), b = ask(langRow('sensei'), '[data-lang=customuse]'); typing(); await end(b); kept('row'); await end(a); kept('added');
    const shown = [errs(addRow('mele')), errs(langRow('sensei')), !!page.text('#langLive')];
    await find('pono', ...found()); page.choose('#langAddLang', '__custom'); page.type('#langAddTag', 'pau'); page.click('[data-ladd=customuse]'); typing(); await end(last('/lang-tag')); kept('panel'); shown.push(errs('#langAddResult'));
    const c = ask(langRow('Kalena'), '[data-lang=customuse]'); typing(); c.answer(200, { tag: 'pau', name: 'Palauan' }); await page.wait(3); kept('no place ticked');
    LANGS.held_back = { count: 1, sentence: 'x', forms: ['kai'], by_kind: [] }; renderLanguages(); await page.wait(2);
    for (const s of ['empty', 'not_found', 'held', 'listed', 'found']) { await find('kai'); typing(); last('/lang-find').answer(...(s === 'found' ? found() : [200, { state: s, form: 'kai' }])); await page.wait(3); kept(s); if (!page.text('#langAddStatus') && !page.text('#langAddErr') && !page.text('#langAddH')) seen.push([s, 'nothing said']); }
    await find('kai'); typing(); await end(last('/lang-find')); kept('search'); shown.push(page.need('#langAddErr').hidden);
    return [seen, shown];""".replace('END', end)
    )
    assert out == [[], [1, 1, True, 1, False]]


def test_the_places_of_an_added_word_form_open_for_the_last_press_only(ran):
    out = ran("""page.need('#langAddedFold').open = true; const b = () => page.need(addRow('mele') + ' [data-ladd=rowplaces]'), box = () => page.need(addRow('mele') + ' .lang-row-places');
    page.click(b()); const one = last('/lang-find'); page.click(b()); const two = last('/lang-find'); one.answer(500, {}); await page.wait(2); const first = box().hidden; two.answer(...found()); await page.wait(2);
    const shown = [box().hidden, page.focus()]; page.tick(box().querySelectorAll('input')[1]); page.click(addRow('mele') + ' [data-ladd=rsave]'); const saved = state.additions[0].value;
    const after = [page.focus(), page.text('#langAddedFold > summary')];
    page.click(b()); const three = last('/lang-find'); page.choose(addRow('mele') + ' select', 'ja'); three.answer(...found()); await page.wait(2);
    return [first, shown, saved.places, saved.count, after, box().hidden];""")
    assert out == [
        True,
        [False, 'lrp-0'],
        ['2:0-4'],
        1,
        ['button rowplaces add:language_form:mele', 'Added by a Person: 3 word forms (3 places)'],
        True,
    ]


# ------------------------------------------------------------------ the lists that are only read
RULE = {
    'lang': 'haw',
    'scope': 'entries',
    'forms': 900,
    'places': 1000,
    'overrides': {'single|a': {'action': 'untag'}, 'single|b': {'action': 'untag'}},
    'sample': [{'form': 'aa', 'places': 1}],
}


def with_rule(book):
    langs = {**book[1]['languages'], 'dictionary_rule': RULE}
    return {
        'languages': {
            **langs,
            'ocr_misreads': {'total': 60, 'rows': [{'form': f'm{i}', 'places': 1} for i in range(60)]},
        }
    }


def test_a_dictionary_search_shows_its_own_words_only(ran, book):
    out = ran(
        """const look = async (w, ...a) => { page.need('#dictOverrideFold').open = true; page.type('#dictSearchField', w); page.click('[data-dict=search]'); return last('/dict-search'); }, rows = w => [200, { rows: [{ form: w, key: 'single|' + w, places: 1 }], total: 1 }];
    const shown = () => page.text('#dictSearchResults li strong'), one = await look('aa'), two = await look('bb'); two.answer(...rows('bb')); await page.wait(2); const nu = shown(); one.answer(...rows('aa')); await page.wait(2);
    const kept = [nu, shown(), page.need('#dictSearchField').value, page.focus()];
    const three = await look('cc'), empty = shown(); page.type('#dictSearchField', 'ccc'); three.answer(...rows('cc')); await page.wait(2); const typed = [empty, shown(), page.need('#dictSearchField').value];
    const four = await look('dd'); finishing = false; page.click('#finish'); four.answer(...rows('dd')); await page.wait(2); return [kept, typed, shown()];""",
        with_rule(book),
    )
    assert out == [['bb', 'bb', 'bb', 'dictSearchField'], [None, None, 'ccc'], None]


def test_the_rule_and_the_lists_stay_usable_when_finish_is_refused(ran, book):
    """The rule's own tag is dropped; the pagers show the page they had and can be used again."""
    out = ran(
        """page.choose('#dictRuleLang', '__custom'); page.type('#dictRuleCustomTag', 'pau'); page.click('[data-dict=customuse]'); const t = last('/lang-tag');
    page.need('#dictSampleFold').open = page.need('#langMisreadsFold').open = true; await page.wait();
    page.click('#finish'); const tagRow = shot(); t.answer(200, { tag: 'pau', name: 'Palauan' }); await page.wait(2); const same = shot() === tagRow; last('/save').answer(500, {}); await page.wait(3); page.need('#finishDialog').close(); await page.wait(3);
    page.click('[data-misread-page]'); page.click('[data-dict=more-sample]'); const m = last('/ocr-misreads.json'), s = last('/dict-sample'); page.click('#finish'); m.fail(); s.answer(200, { sample: [{ form: 'late', places: 1 }] }); await page.wait(3);
    const after = [page.text('#langMisreads .lang-meta'), page.need('[data-misread-page]').disabled, page.need('[data-dict=more-sample]').disabled, page.text('.dict-rule-sample strong'), /could not be loaded/.test(document.body.textContent)];
    last('/save').answer(500, {}); await page.wait(3); page.need('#finishDialog').close(); await page.wait(3); finished = true; renderLanguages();
    page.click('[data-misread-page]'); last('/ocr-misreads.json').answer(200, { rows: [{ form: 'second', places: 1 }] }); await page.wait(3); return [same, after, page.text('.misread-list strong')];""",
        with_rule(book),
    )
    assert out == [True, ['Page 1 of 3', False, False, 'aa', False], 'second']


def test_the_dictionary_rules_controls_keep_the_focus(ran, book):
    out = ran(
        """page.need('#dictOverrideFold').open = true; await page.wait(); const f = [];
    page.click('[data-dict=confirm]'); f.push(page.focus()); page.click('[data-dict=decline]'); f.push(page.focus()); page.choose('#dictRuleLang', 'ja'); f.push(page.focus());
    page.click('[data-dict="rm-ov"][data-form="single|a"]'); f.push(document.activeElement.localName); return [f, Object.keys(state.dictionary_rule.overrides)];""",
        with_rule(book),
    )
    assert out == [['button confirm', 'button decline', 'dictRuleLang', 'summary'], ['single|b']]


# ------------------------------------------------------------------ a group's Undo
def test_undo_counts_one_less_for_each_row_whose_places_are_changed(ran):
    """Only the bar is drawn again: the box ticked, its row, the open "Places" and the group stay the same elements. At none the button goes."""
    out = ran("""await openAll(); const group = () => page.need(langRow('sensei')).closest('details[data-group]'); page.click(group().querySelector('[data-lang=bulk]'));
    const fold = group(), undo = () => page.text(fold.querySelector('.lang-undo')), bar = () => fold.querySelector('.lang-bar'), seen = [undo()], same = [];
    for (const f of ROWS[fold.dataset.group].rows.map(r => r.form)) {
      const row = page.need(langRow(f)); page.click(row.querySelector('details summary')); await page.wait(3); const old = bar(), box = row.querySelectorAll('input[data-lang=vplace]')[1];
      page.tick(box); seen.push(undo()); same.push(document.activeElement === box && page.at(langRow(f)) === row && row.querySelector('details').open && fold.isConnected && fold.open && bar() !== old);
      const now = bar(); page.tick(box); same.push(bar() === now); seen.push(undo());      // ticked again: no longer the group's, so nothing to draw
    }
    return [seen, same.every(Boolean), Object.values(state.decisions).map(d => [d.status, d.bulk ?? null])];""")
    assert out[0] == ['Undo (3)', 'Undo (2)', 'Undo (2)', 'Undo (1)', 'Undo (1)', None, None]
    assert out[1] and out[2] == [['approved', None]] * 3


def test_select_all_and_clear_all_of_a_row_count_in_undo_only_when_they_change_it(ran):
    out = ran("""await openAll(); page.click(langBox.querySelectorAll('[data-lang=bulk]').find(b => b.closest('details').contains(page.at(langRow('sensei'))))); const undo = () => page.text(page.need(langRow('sensei')).closest('details[data-group]').querySelector('.lang-undo'));
    page.click(langRow('sensei') + ' details summary'); await page.wait(3); page.click(langRow('sensei') + ' [data-lang=vall]'); const same = undo(); page.click(langRow('sensei') + ' [data-lang=vnone]');
    const cleared = [undo(), page.focus()]; page.click(page.need(langRow('sensei')).closest('details[data-group]').querySelector('.lang-undo')); return [same, cleared, Object.keys(state.decisions)];""")
    assert out == [
        'Undo (3)',
        ['Undo (2)', 'button vnone language:single|sensei'],
        ['language:single|sensei'],
    ]


def test_a_saved_choice_kept_over_another_windows_leaves_the_undo_right(ran):
    out = ran("""await openAll(); page.click(langBox.querySelectorAll('[data-lang=bulk]').find(b => b.closest('details').contains(page.at(langRow('sensei'))))); const undo = () => page.text(page.need(langRow('sensei')).closest('details[data-group]').querySelector('.lang-undo'));
    const key = 'decision:language:single|sensei', open = { key, now: { status: 'rejected' } }; state.two_windows = { open: [open] }; const before = undo(); twDecide([open], false); await page.wait(4); return [before, undo()];""")
    assert out == ['Undo (3)', 'Undo (2)']


# ------------------------------------------------------------------ the focus, and the buttons' names
def test_each_button_of_a_row_keeps_the_focus_and_names_its_word_form(ran):
    """After every press, in every order: the same button, or the row's first when "Clear choice" went with the choice. The name starts with what the button shows."""
    forms = [f for f, _ in FORMS]
    out = ran(
        f"""await openAll(); const wrong = [], FORMS = {json.dumps(forms)}, id = f => langRow(f), act = (f, a) => page.at(id(f) + ' button[data-lang="' + a + '"]');
    for (const f of FORMS) for (const acts of [['keep', 'drop', 'keep', 'clear'], ['drop', 'clear', 'keep', 'keep', 'clear'], ['drop', 'keep', 'drop', 'drop']]) for (const a of f === 'Kalena' ? ['keep', 'clear', 'keep', 'keep'] : acts) {{
      const b = act(f, a); if (!b) {{ wrong.push([f, a, 'no button']); continue; }} page.click(b); const now = document.activeElement;
      if (now !== act(f, a === 'clear' ? 'keep' : a) || !now.isConnected) wrong.push([f, a, page.focus()]);
      for (const x of page.need(id(f)).querySelectorAll('.lang-btns button, [data-lang=customuse]')) {{ const n = x.getAttribute('aria-label'); if (n && !(n.startsWith(x.textContent) && n.endsWith(f)) || !n && x.dataset.lang !== 'clear') wrong.push([f, x.outerHTML]); }}
    }}
    const named = document.querySelectorAll('.lang-added button').filter(b => b.dataset.ladd !== 'remove').map(b => [b.textContent, b.getAttribute('aria-label')]);
    return [wrong, named.slice(0, 2)];"""
    )
    assert out == [[], [['Change places', 'Change places: mele'], ['Confirm', 'Confirm: mele']]]


def test_boxes_prepared_meanwhile_leave_the_row_in_use_alone(ran):
    """The answer about the boxes draws its rows again: the focus goes back to the same control, and a row with an open tag field is not drawn."""
    out = ran("""await openAll(); const f = { pages: [1], count: 1, lang: 'ja-Latn' }; page.answers['/boxes'] = () => [200, { state: 'ready', ranges: [], flags: { 'single|sensei': f, 'single|kimono': f, 'single|aloha': f } }];
    page.choose(langRow('kimono') + ' select', '__custom'); page.type(langRow('kimono') + ' .lang-custom input', 'pa'); const typed = page.at(langRow('kimono') + ' .lang-custom input');
    page.click(langRow('sensei') + ' [data-lang=drop]'); const old = page.at(langRow('sensei')); boxInFlight = false; await boxesLoad('choice'); await page.wait(2);
    const first = [page.at(langRow('sensei')) !== old, page.focus(), typed.isConnected, typed.value], wrong = []; page.click(langRow('sensei') + ' details summary'); await page.wait(3);
    page.need(langRow('sensei') + ' [data-pexpand]').hidden = false; const all = () => page.need(langRow('sensei')).querySelectorAll('button, select, summary, input').filter(x => x.canFocus), n = all().length;
    for (let i = 0; i < n; i++) {
      const x = all()[i]; if (!x) continue; const what = e => [e.localName, e.id, e.textContent, { ...e.dataset }]; x.focus(); const was = tidy(what(x)); await boxesLoad('choice'); await page.wait(2); const a = document.activeElement;
      if (x.isConnected || (a !== document.body && tidy(what(a)) !== was) || (a === document.body && !('pexpand' in x.dataset))) wrong.push([was, page.focus()]);
    }
    return [first, wrong, n > 9];""")
    assert out == [[True, 'button drop language:single|sensei', True, 'pa'], [], True]


def test_the_pagers_leave_the_rest_of_the_section_and_the_scroll_alone(ran, book):
    """A tag being typed and one being checked elsewhere stay, through the misreads' pages, another sample and a search. "Next" keeps the focus unless the person has gone on."""
    out = ran(
        """await openAll(); page.need('#langAddedFold').open = page.need('#dictSampleFold').open = page.need('#langMisreadsFold').open = page.need('#dictOverrideFold').open = true; await page.wait(2);
    page.choose(addRow('mele') + ' select', '__custom'); page.type(addRow('mele') + ' input', 'pau'); page.click(addRow('mele') + ' [data-ladd=rowtaguse]'); const t = last('/lang-tag');
    page.choose(addRow('lei') + ' select', '__custom'); page.type(addRow('lei') + ' input', 'ga'); const mine = document.activeElement, f = [], word = i => page.text(page.need('#langMisreads').querySelectorAll('.misread-list strong')[i]);
    const go = async (s, path, body) => { page.click(s); const r = last(path); await page.wait(); r.answer(200, body); await page.wait(3); };
    await go('[data-misread-page]', '/ocr-misreads.json', { rows: [{ form: 'p2', places: 1 }] }); f.push(document.activeElement.textContent, word(0));
    await go(page.need('#langMisreads').querySelectorAll('[data-misread-page]').find(b => b.textContent === 'Next'), '/ocr-misreads.json', { rows: [{ form: 'p3', places: 1 }] }); f.push(document.activeElement.textContent, word(0));
    await go('[data-dict=more-sample]', '/dict-sample', { sample: [{ form: 'zz', places: 1 }] }); f.push(page.focus(), page.text('.dict-rule-sample strong'));
    page.type('#dictSearchField', 'aa'); await go('[data-dict=search]', '/dict-search', { rows: [{ form: 'aa', key: 'single|aa', places: 1 }] }); f.push(page.focus());
    page.click('[data-misread-page]'); window.scrollY = scrollY = 700; mine.focus(); last('/ocr-misreads.json').answer(200, { rows: [] }); await page.wait(3); f.push(document.activeElement === mine, mine.value, page.scrolled);
    t.answer(200, { tag: 'pau', name: 'Palauan' }); await page.wait(2); return [f, state.additions[0].value.lang, document.activeElement === mine];""",
        with_rule(book),
    )
    assert out == [
        ['Next', 'p2', 'Previous', 'p3', 'button more-sample', 'zz', 'dictSearchField', True, 'ga', 700],
        'pau',
        True,
    ]
