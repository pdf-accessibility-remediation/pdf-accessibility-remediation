"""test_pidgin_left.py: #227 (291). Words the AI's explanation calls Pidgin but that it left as English: an optional fold in
"Languages" where a person reviews them like every other word form. Synthetic words and books; no network.

    python -m pytest tests/test_pidgin_left.py -q
"""

import collections, json, os, subprocess, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from test_review_group_approval import DIGEST, HERE, run_api  # noqa: E402
from review import core, sessions as S  # noqa: E402
from lib import glance, langreq, langtag, workorder_check  # noqa: E402

FOLD, HWC = 'Described as Pidgin but Left Untagged', 'Hawaiʻi Creole English (Pidgin)'


def left(word, evidence, why='english', places=1, **more):
    return {
        'key': f'unknown|{word}',
        'form': word,
        'group': 'unknown',
        'class': ['unknown'],
        'lang': None,
        'confidence': 'high',
        'why': why,
        'tag': False,
        'places': places,
        'evidence': evidence,
        **more,
    }


def tagged(word, lang, evidence='', **more):
    return {**left(word, evidence, 'language'), 'lang': lang, 'tag': True, **more}


CLEAR = [
    left('bruddah', "pidgin spelling of English 'brother'", places=3),
    left('wen', 'Pidgin slang form of "went"'),
    left('dea', 'Hawaiian pidgin pronunciation of "there"'),
]
LESS = [left('kine', 'pidgin word for "kind"'), left('stay', "pidgin spelling of English 'is'", why='varies', places=2)]
OUT = [
    left('dispela', 'Tok Pisin spelling of "this"'),
    left('savvy', 'Chinese pidgin English form of "know"'),
    left('neopidgin', 'pidgin form named by linguists'),
    left('gonna', 'casual spelling of "going to"'),
    left('ohana', 'a name', why='name'),
]
FRENCH = [tagged(w, 'fr', 'a French word') for w in ('maison', 'jardin', 'soleil', 'chemin', 'oiseau')]
SENT = {f['key']: f'He said {f["form"]} to them.' for f in [*CLEAR, *LESS, *OUT]}


def wo(forms):
    parts = [[1 + k % 3, i, 4 * k, 4 * k + 2, i] for i, f in enumerate(forms) for k in range(f['places'])]
    return {'language_parts': {'version': 2, 'forms': [dict(f) for f in forms], 'parts': parts}}


def built(forms, contexts=SENT):
    w = wo(forms)
    items = core.build_items(w, DIGEST, contexts=contexts)
    return w, items, {it['label']: it for it in items if it['kind'] == core.LANG_KIND}


def fold(items):
    return next((g for g in core.language_summary(items)['groups'] if g['group'] == FOLD), None)


def applied(w, items, dec, who='Kim', earlier=None):
    out = core.apply_decisions(w, items, dec, who, earlier)
    return out, {f['form']: f for f in out['language_parts']['forms']}


YES = {'status': 'approved', 'value': 'hwc'}
ALL = [*FRENCH, *CLEAR, *LESS, *OUT]


# ------------------------------------------------------------------ which words
def test_three_kinds_of_words():
    got = langtag.pidgin_left(ALL, SENT)
    assert {ALL[i]['form']: v['clear'] for i, v in got.items()} == {
        'bruddah': True,
        'wen': True,
        'dea': True,
        'kine': False,
        'stay': True,
    }
    assert got[[f['form'] for f in ALL].index('kine')]['why'] == 'kind'


@pytest.mark.parametrize(
    'sentence, why',
    [
        ('The word came from Tok Pisin.', 'sentence'),
        ('A pidgin of Tahiti, the Tahitian pidgin, had it.', 'maybe'),
        (None, 'unread'),
    ],
)
def test_a_word_is_less_clear_when_its_sentence_names_another_pidgin_or_is_not_there(sentence, why):
    f = CLEAR[0]
    (got,) = langtag.pidgin_left([f], {f['key']: sentence} if sentence else {}).values()
    assert not got['clear'] and langtag.PIDGIN_WHY[got['why']] and got['why'] == ('sentence' if why == 'maybe' else why)


def test_a_book_about_another_peoples_pidgin_offers_nothing():
    here = left('sampela', 'pidgin spelling of "some"')
    assert langtag.pidgin_left([here], {here['key']: 'x'})
    assert not langtag.pidgin_left(
        [
            here,
            tagged('wantok', 'tpi', 'pidgin word for a friend'),
            tagged('bigman', 'tpi', 'pidgin word for a leader'),
        ],
        {here['key']: 'x'},
    )
    assert not langtag.pidgin_left(
        [here, *(left(w, 'Melanesian pidgin word') for w in ('aa', 'bb'))], {here['key']: 'x'}
    )


def test_words_with_a_row_of_their_own_are_not_listed_twice():
    w, items, by = built([*CLEAR, *LESS])  # nothing tagged: every form is under "Left Untagged by the AI"
    assert fold(items) is None and [g['group'] for g in core.language_summary(items)['groups']] == [core.LANG_UNTAGGED]
    asked = left('sistah', 'pidgin spelling of "sister"', person=True)  # a person decides it already
    w, items, by = built([*FRENCH, asked])
    assert fold(items) is None and lang(by['sistah']) == core.LANG_UNTAGGED


def lang(it):
    return core.lang_group(it)


def test_no_such_word_no_fold():
    w, items, by = built([*FRENCH, *OUT])
    assert fold(items) is None and set(by) == {f['form'] for f in FRENCH}


# ------------------------------------------------------------------ the fold
def test_the_fold_lists_the_clear_words_first_and_stands_after_pidgins_own():
    w, items, by = built(
        [
            tagged('howzit', 'hwc', 'Pidgin greeting'),
            tagged('aloha', 'haw', 'a Hawaiian word'),
            tagged('zut', 'fr'),
            LESS[0],
            *CLEAR,
            LESS[1],
            *OUT,
        ]
    )
    s = core.language_summary(items)
    g = fold(items)
    assert [x['group'] for x in s['groups']] == ['French', 'Hawaiian', HWC, FOLD]
    assert (g['count'], g['places'], g['code'], g['optional'], g['bulk']) == (5, 8, 'hwc', True, 0) and s['total'] == 3
    rows = core.language_rows(items, FOLD)['rows']
    assert [r['form'] for r in rows] == ['bruddah', 'wen', 'dea', 'stay', 'kine'] and g['pidgin_ids'] == [
        r['id'] for r in rows[:4]
    ]
    assert all((r['suggest'], r['suggest_name'], r.get('ai')) == ('hwc', HWC, None) for r in rows)
    assert not rows[0].get('pidgin_why') and rows[-1]['pidgin_why'].startswith('The explanation does not clearly')


def test_the_lists_of_required_words_and_the_other_rows_stay_the_same():
    w = wo(ALL)
    assert langreq.to_decide(w['language_parts']['forms']) == [0, 1, 2, 3, 4]
    plain, items, by = built([*FRENCH, *OUT])
    more, items2, by2 = built(ALL)
    for f in FRENCH:
        assert {k: v for k, v in by[f['form']]['context'].items()} == {
            k: v for k, v in by2[f['form']]['context'].items()
        }


# ------------------------------------------------------------------ choices
def test_approve_leave_change_and_clear():
    w, items, by = built(ALL)
    ids = {k: it['id'] for k, it in by.items()}
    before = json.dumps(core.apply_decisions(w, items, {}))
    assert json.loads(before) == w  # nothing decided: nothing written
    out, f = applied(
        w,
        items,
        {
            ids['bruddah']: YES,
            ids['wen']: {'status': 'rejected'},
            ids['dea']: {'status': 'changed', 'value': 'haw'},
            ids['kine']: {},
        },
    )
    b = f['bruddah']
    assert (b['lang'], b['tag'], b['decided'], b['suggested']) == (
        'hwc',
        True,
        'tagged',
        {'lang': 'hwc', 'from': 'explanation', 'by': 'Kim'},
    ) and 'picked' not in b
    assert (f['wen']['tag'], f['wen']['decided'], f['wen']['lang']) == (False, 'untagged', None)
    assert (f['dea']['lang'], f['dea']['tag'], f['dea']['decided']) == ('haw', True, 'changed')
    assert f['kine'] == dict(LESS[0])  # "Clear choice": as the AI left it
    assert collections.Counter(
        p['form'] for p in langreq.expand(out['language_parts']) if p['form'] not in {x['form'] for x in FRENCH}
    ) == {'bruddah': 3, 'dea': 1}
    n = [x['form'] for x in out['language_parts']['forms']]
    assert not workorder_check.check_language_parts(out, 3) and [x['form'] for x in out['language_parts']['forms']] == n


@pytest.mark.parametrize('word', ['bruddah', 'stay'])
def test_one_place_unticked(word):
    w, items, by = built(ALL)
    it = by[word]
    i = it['loc'][2]
    ps = [langreq.row_id(p, s) for p, s, k in langreq.rows(w['language_parts']) if k == i]
    out, f = applied(w, items, {it['id']: {**YES, 'places': ps[1:]}})
    assert (
        f[word]['picked'] == sorted(ps[1:])
        and sum(p['form'] == word for p in langreq.expand(out['language_parts'])) == len(ps) - 1
    )
    out, f = applied(w, items, {it['id']: {**YES, 'places': []}})
    assert (f[word]['tag'], f[word]['decided']) == (False, 'untagged')
    out, f = applied(w, items, {it['id']: YES})
    assert 'picked' not in f[word] and sum(p['form'] == word for p in langreq.expand(out['language_parts'])) == len(ps)


def test_the_group_button_reaches_the_clear_words_only():
    w, items, by = built(ALL)
    dec = {by[k]['id']: {**YES, 'bulk': 'pidgin'} for k in ('bruddah', 'wen', 'dea', 'kine')}
    out, f = applied(w, items, dec)
    assert {k for k, x in f.items() if x.get('suggested')} == {'bruddah', 'wen', 'dea'} and f['kine'] == dict(LESS[0])
    assert f['bruddah']['group_approval'] == {
        'button': 'pidgin',
        'lang': 'hwc',
        'evidence': "the AI's explanation: pidgin spelling of English 'brother'",
    }
    assert (
        not workorder_check.check_language_parts(out, 3)
        and f['bruddah']['group_approval']
        and f['bruddah']['suggested']
    )


@pytest.mark.parametrize(
    'bad',
    [
        {'status': 'approved'},
        {'status': 'approved', 'value': 'haw'},
        {**YES, 'bulk': 'all_shown'},
        {**YES, 'bulk': 'readings'},
    ],
)
def test_the_server_refuses_an_approval_that_does_not_name_the_suggested_tag(bad):
    w, items, by = built(ALL)
    out, f = applied(w, items, {by['bruddah']['id']: bad})
    assert f['bruddah'] == dict(CLEAR[0])


def test_a_request_by_hand_for_a_word_that_does_not_qualify_changes_nothing():
    w, items, by = built(ALL)
    like = by['bruddah']['id']
    forged = {like.replace('bruddah', x['form']): YES for x in OUT} | {f'language:{i}': YES for i in range(len(ALL))}
    assert not set(forged) & {it['id'] for it in items} and core.apply_decisions(w, items, forged) == w


def test_the_ai_cannot_write_the_choice():
    fake = {**CLEAR[0], 'suggested': {'lang': 'hwc', 'from': 'explanation', 'by': 'Kim'}}
    w, items, by = built([*FRENCH, fake])
    out, f = applied(w, items, {})
    assert 'suggested' not in f['bruddah'] and not f['bruddah']['tag']
    for junk in ('yes', {'lang': 5}, {'by': 'Kim'}):
        o = wo([*FRENCH, {**CLEAR[0], 'suggested': junk}])
        assert workorder_check.check_language_parts(o, 3) and 'suggested' not in o['language_parts']['forms'][-1]


def test_a_second_reviewer_keeps_the_first_ones_name():
    w, items, by = built(ALL)
    a, b = by['bruddah']['id'], by['wen']['id']
    out, f = applied(w, items, {a: YES, b: YES}, 'Lee', {a: {'by': 'Kim', 'session': '001', 'on': '2026-12-24'}})
    assert (f['bruddah']['suggested']['by'], f['wen']['suggested']['by']) == ('Kim', 'Lee')


# ------------------------------------------------------------------ nothing waits for them
def test_five_french_words_left_say_five_whatever_the_fold_holds():
    w, items, by = built(ALL)
    dec = {by[k]['id']: YES for k in ('bruddah', 'wen', 'dea')}
    assert len(core.unreviewed(items, dec)) == 5 and core.language_summary(items)['total'] == 5
    lr = core.language_review(items, dec)
    assert (lr['forms'], lr['not_reviewed'], lr['approved'], lr['pidgin']) == (5, 5, 0, {'approved': 3})
    dec.update({by[f['form']]['id']: {'status': 'approved'} for f in FRENCH})
    lr = core.language_review(items, dec)
    assert (lr['forms'], lr['not_reviewed'], lr['approved'], lr['bulk']) == (5, 0, 5, 0) and not core.unreviewed(
        items, dec
    )
    assert not core.unreviewed(
        items, {by[f['form']]['id']: {'status': 'approved'} for f in FRENCH}
    )  # and none of the fold decided


def test_ready_counts_the_required_words_only():
    w, items, by = built(ALL)
    for dec, ok in (
        ({by['bruddah']['id']: YES}, False),
        ({by[f['form']]['id']: {'status': 'approved'} for f in FRENCH}, True),
        (
            {
                **{by[f['form']]['id']: {'status': 'approved'} for f in FRENCH},
                by['bruddah']['id']: YES,
                by['kine']['id']: {'status': 'rejected'},
            },
            True,
        ),
    ):
        out, _ = applied(w, items, dec)
        assert len(langreq.required(out['language_parts']['forms'])) == 5
        lr = core.language_review(items, dec)
        assert (lr['not_reviewed'] == 0) is ok and lr['forms'] == 5
        got = glance._language_line(
            {'workorder': out, 'language_review': {**lr, 'reviewer': 'Kim', 'date': '2026-12-25'}}
        )
        assert got[0] is ok and (ok or got[1].startswith('Not Reviewed (5 word forms'))
    assert glance.n_forms(out) == 5 and glance._language_line({'workorder': out})[1].startswith(
        'Not Reviewed (5 word forms'
    )


# ------------------------------------------------------------------ sessions
def test_a_review_prepared_before_the_fold_existed_gets_it_once():
    w = wo(ALL)
    old = [it for it in core.build_items(w, DIGEST) if not it['context'].get('suggest')]
    data = {'items': old}
    n = len(old)
    assert core.add_suggested(data, w, DIGEST, SENT) and len(data['items']) == n + 5 and data['items'][:n] == old[:n]
    assert not core.add_suggested(data, w, DIGEST, SENT) and len(data['items']) == n + 5
    assert not core.add_suggested({'items': []}, {'retype': []}, DIGEST, SENT)


@pytest.mark.parametrize('word', ['maison', 'bruddah'])
def test_review_again_opens_with_the_ticked_places(tmp_path, word):
    """The places a person ticked stay with the choice from session to session: without them, "Review again" tagged every place again."""
    from test_review_sessions import run_folder

    R, rec, _, dg = run_folder(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    os.makedirs(p['sessions'], exist_ok=True)
    forms = [{**FRENCH[0], 'places': 3}, *FRENCH[1:], *CLEAR]
    w, items, by = built(forms)
    it = by[word]
    ps = [langreq.row_id(a, b) for a, b, k in langreq.rows(w['language_parts']) if k == it['loc'][2]]
    dec = {it['id']: {**(YES if word == 'bruddah' else {'status': 'approved'}), 'places': ps[1:]}}

    def session(sid, start, now):
        S.save(p['items'], {'items': items})
        S.save(p['draft'], {'reviewer': 'Kim', 'decisions': now, 'additions': []})
        o = core.apply_decisions(w, items, now, 'Kim')
        S.save(os.path.join(p['dir'], 'workorder.json'), o)
        S.save(
            os.path.join(p['dir'], 'review.json'),
            {'reviewer': 'Kim', 'date': '2026-12-25', 'method': 'page', 'changes': []},
        )
        return o, S.finish_session(
            R, {'id': sid, 'from': None, 'status': 'open', 'start': start, 'start_additions': []}, rec
        )

    first, s1 = session('001', {}, dec)
    start, missed = S.carry(items, s1['decisions'])
    assert not missed
    again = S.page_decisions(start)
    assert again == dec
    second, s2 = session('002', start, again)
    assert second == first and s2['since_start'] == [] and s2['decisions'][it['id']]['set_in'] == '001'
    _, s3 = session('003', start, {it['id']: {k: v for k, v in dec[it['id']].items() if k != 'places'}})
    assert [x['id'] for x in s3['since_start']] == [it['id']] and s3['decisions'][it['id']]['set_in'] == '003'


@pytest.mark.parametrize('word', ['bruddah', FRENCH[0]['form']])
def test_review_again_restores_the_ticks_of_a_session_finished_before_they_were_kept(word):
    """291r: such a session's record lacks the places, its reviewed order still has them."""
    forms = [{**FRENCH[0], 'places': 3}, *FRENCH[1:], *CLEAR]
    w, items, by = built(forms)
    it = by[word]
    ps = [langreq.row_id(a, b) for a, b, k in langreq.rows(w['language_parts']) if k == it['loc'][2]]
    yes = YES if word == 'bruddah' else {'status': 'approved'}
    old = {it['id']: yes}
    for ticked in (ps[1:], []):
        o = core.apply_decisions(w, items, {it['id']: {**yes, 'places': ticked}}, 'Kim')
        got = S.ticked_before(items, old, o)
        if ticked or it.get('ai'):
            assert got == {it['id']: sorted(ticked)}
        assert core.apply_decisions(w, items, {it['id']: {**yes, 'places': got.get(it['id'], [])}}, 'Kim') == o
    assert (
        S.ticked_before(items, old, core.apply_decisions(w, items, old, 'Kim')) == {}
    )  # every place: nothing to restore
    assert (
        S.ticked_before(items, {it['id']: {**yes, 'places': ps[:1]}}, o) == {}
        and S.ticked_before(items, old, None) == {}
    )  # kept with the choice, or no order


def test_a_later_place_that_names_another_pidgin_makes_a_word_less_clear(tmp_path, monkeypatch):
    """291r: the language step keeps the words around a form's first place only."""
    import pypdfium2 as pdfium

    f = left('wen', "pidgin spelling of English 'went'", places=2)
    w = wo([f, *FRENCH])
    pages = ['He wen go home.', 'In Jamaican Creole the forms are wen and ben.']

    class Doc:
        def __init__(self, p):
            pass

        def __getitem__(self, n):
            return (
                self
                if n >= len(pages)
                else type('Page', (), {'get_textpage': lambda s: s, 'get_text_range': lambda s: pages[n]})()
            )

        def close(self):
            pass

    monkeypatch.setattr(pdfium, 'PdfDocument', Doc)
    (tmp_path / 'b.pdf').write_bytes(b'x')
    monkeypatch.setattr(core, 'language_contexts', lambda R: {f['key']: 'He [wen] go home.'})
    see = lambda: langtag.pidgin_left(
        [f], core.pidgin_contexts(str(tmp_path), str(tmp_path / 'b.pdf'), w['language_parts'])
    )[0]
    assert see() == {'clear': False, 'why': 'sentence'}
    pages[1] = 'They wen eat.'
    assert see()['clear']
    assert core.pidgin_contexts(str(tmp_path), None, w['language_parts']) == {f['key']: 'He [wen] go home.'}


def test_undecided_suggestions_are_in_no_list_of_choices():
    w, items, by = built(ALL)
    dec = {by['bruddah']['id']: YES, by['maison']['id']: {'status': 'approved'}}
    ids = {x['id'] for x in S.decision_list(items, dec)}
    assert by['bruddah']['id'] in ids and by['wen']['id'] not in ids and by['jardin']['id'] in ids


# ------------------------------------------------------------------ the page
def page(js, folder):
    from test_dates import js_runner, js_file_cmd

    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    with open(os.path.join(HERE, 'review', 'page.html'), encoding='utf-8') as f:
        src = f.read()

    def chunk(a, b):
        i = src.index(a)
        return src[i : src.index(b, i)]

    def func(f):  # a function on one line, or down to the line that closes it
        lines = src[src.index(f'function {f}(') :].split('\n')
        return lines[0] if not lines[1].startswith('  ') else '\n'.join(lines[: lines.index('}') + 1])

    fns = [
        'langStatusHtml',
        'langVaries',
        'langUnticked',
        'langOwn',
        'langRowHtml',
        'langCode',
        'fmtN',
        'langDecided',
        'langLeft',
        'langBar',
        'langUndoIds',
        'langUndoLeft',
        'langUndoSet',
        'langUndoBtn',
        'langFold',
        'rowLang',
        'langSet',
        'langSyncPlaces',
        'langReadingLeft',
        'langRuleLeft',
        'langPidginLeft',
        'langInfo',
        'langNeedsTicks',
    ]
    code = (
        'const state = {decisions: {}, bulk_undo: {}}, LANG_BULK = true, VARIES = {}, VTICK = {}, langRows = {}, langPage = {}, CUSTOM_NAMES = {}, finished = false;\n'
        'const dec = id => state.decisions[id] || (state.decisions[id] = {});\n'
        + chunk('const esc = ', '\n')
        + '\n'
        + js['before']
        + '\n'
        + 'const langPages = g => 1, langIdx = g => 0, langPager = () => "", infoPop = (id, t, lines) => lines.join("|"), langGroupPlaces = g => g.places + " places", langBulkable = g => [];\n'
        + 'const langReading = r => "", langCantLine = () => "", italicHtml = x => esc(x), langUntagged = r => "", langPtag = r => r.places, langTickedN = (r, p) => p.length;\n'
        + 'const acroLink = p => "PDF " + p, langDict = r => "", boldIn = x => esc(x), langVariesHtml = r => "", langPFoldHtml = r => "", langUntagNote = r => "", acroFlag = r => "";\n'
        + chunk('const LANG_BULK_NAMES', '\n')
        + '\n'
        + chunk('const LANG_BULK_KEYS', '\n')
        + '\n'
        + '\n'.join(func(f) for f in fns)
        + '\n'
        + js['run']
        + '\n(typeof print === "function" ? print : console.log)(JSON.stringify(out));'
    )
    r = subprocess.run(js_file_cmd(code, folder), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout)


def test_the_rows_the_button_and_the_counts_on_the_page(tmp_path):
    w, items, by = built(ALL)
    s = core.language_summary(items)
    rows = core.language_rows(items, FOLD)['rows']
    ids = [r['id'] for r in rows]
    before = f'const DATA = {{languages: {json.dumps(s)}}}, LANGS = DATA.languages; langRows[{json.dumps(FOLD)}] = {json.dumps(rows)};'
    out = page(
        {
            'before': before,
            'run': f"""
const g = LANGS.groups.find(x => x.optional), R = langRows[g.group], out = {{}};
out.fold = langFold(g); out.row = langRowHtml(R[0]); out.less = langRowHtml(R[4]); out.none = rowLang(R[0]); out.left0 = langLeft();
langSet(R[1].id, 'rejected');                                                    // one by hand before the button
let press = [...langPidginLeft(g)]; for (const id of press) langSet(id, 'approved', g.code, 'pidgin'); langUndoSet(g.group, 'pidgin', press);
out.pressed = press; out.bar = langBar(g); out.status = langStatusHtml(R[0], state.decisions[R[0].id]); out.lang = rowLang(R[0]); out.left1 = langLeft(); out.decided = langDecided();
langSet(R[0].id, 'approved', R[0].suggest); state.decisions[R[0].id].places = ['a', 'b'];      // one of them by hand after it, with a place unticked
out.places = langStatusHtml(R[0], state.decisions[R[0].id]); out.undo = langUndoLeft(g.group, 'pidgin'); out.sel = langRowHtml(R[0]);
langSet(R[2].id, 'changed', 'haw'); out.changed = langStatusHtml(R[2], state.decisions[R[2].id]); out.dec = state.decisions;""",
        },
        tmp_path,
    )
    assert (
        f'<summary>{FOLD}: 5 word forms (8 places)</summary>' in out['fold']
        and 'They stay English unless a person approves the tag.</p>' in out['fold']
        and '<details data-group' in out['fold']
        and ' open' not in out['fold'].split('>')[0]
    )
    assert (
        'Approve forms the AI names as Pidgin (4)' in out['fold']
        and '>0 of 5 reviewed<' in out['fold']
        and 'Optional' not in out['fold']
        and 'Approve all on this page' not in out['fold']
        and 'not reviewed<' not in out['fold']
    )
    assert (
        f'The AI left it untagged but describes it as Pidgin. Suggested tag: <b>{HWC}</b>' in out['row']
        and '>Approve<' in out['row']
        and '>Leave untagged<' in out['row']
    )
    assert (
        'The explanation does not clearly call the word a Pidgin spelling or form.' in out['less']
        and 'does not clearly' not in out['row']
        and out['none'] is None
    )
    assert (
        out['pressed'] == [ids[0], ids[2], ids[3]]
        and 'Undo (3)' in out['bar']
        and '>4 of 5 reviewed<' in out['bar']
        and 'Pidgin (0)' in out['bar']
    )
    assert (
        out['status'].startswith(f'Approved: {HWC}')
        and 'hwc' in out['status']
        and "the AI's explanation" in out['status'].replace('&#39;', "'")
        and out['lang'] == 'hwc'
    )
    assert (out['left0'], out['left1'], out['decided']) == (5, 5, 0)  # five French words still wait
    assert out['places'].startswith(f'Approved at 2 of 3 places: {HWC}') and out['undo'] == [ids[2], ids[3]]
    assert ' selected>' not in out['sel'] and out['changed'].startswith('Tagged: Hawaiian')
    f = applied(w, items, out['dec'])[1]
    assert (f['stay']['lang'], f['wen']['decided'], f['dea']['lang']) == ('hwc', 'untagged', 'haw')


# ------------------------------------------------------------------ a small book, from the review to the tags and the report
def test_from_the_review_to_the_tags_and_the_report(tmp_path):
    langpdf.build(
        str(tmp_path / 'book.pdf'),
        [
            {'tag': 'H1', 'text': 'Chapter One'},
            {'text': 'They wrote of the jardin and the oiseau in spring.'},
            {'text': 'My bruddah said you stay coming fo da kaukau. My bruddah laughed at dea.'},
            {'text': 'The bruddah and the sistah went home.'},
        ],
    )
    (tmp_path / 'reply.txt').write_text(
        json.dumps(
            {
                'model': 'm',
                'choices': [
                    {
                        'message': {
                            'content': json.dumps({'document': {'lang': 'en', 'title': 'Synthetic language test'}})
                        },
                        'finish_reason': 'stop',
                    }
                ],
                'usage': {'prompt_tokens': 1000, 'completion_tokens': 100, 'cost': 0.3},
            }
        )
    )
    from lib import plpages, langcands
    import pikepdf

    with pikepdf.open(tmp_path / 'book.pdf') as pdf:
        found = langreq.forms(
            langcands.book(plpages.Pages(str(tmp_path / 'book.pdf')), doc_lang='en', pdf=pdf)['places']
        )
    keys = {f['form']: f'{f["group"]}|{f["form"]}' for f in found}
    assert {'jardin', 'bruddah', 'sistah'} <= set(keys), keys
    said = {
        k: {
            'lang': None,
            'confidence': 'high',
            'why': 'english',
            'evidence': f'pidgin spelling of an English word ({w})',
        }
        for w, k in keys.items()
    }
    said.update(
        {
            keys[w]: {'lang': 'fr', 'confidence': 'high', 'why': 'language', 'evidence': 'a French word'}
            for w in ('jardin', 'oiseau')
            if w in keys
        }
    )
    (tmp_path / 'book.language.json').write_text(json.dumps({'schema': 'language-run/1', 'decisions': said}))
    R = tmp_path / 'run'
    run_api(tmp_path, R, REVIEW='1', LANG_REPLY=str(tmp_path / 'book.language.json'))
    ai = json.loads((R / 'workorder.ai.json').read_text())
    items = json.loads((R / 'review_items.json').read_text())['items']
    g = fold(items)
    by = {it['label']: it for it in items if it['kind'] == core.LANG_KIND}
    assert g and by['bruddah']['id'] in g['ids'] and by['sistah']['id'] in g['pidgin_ids'], g
    import shutil

    shutil.copytree(R, tmp_path / 'none')
    french = {by[w]['id']: {'status': 'approved'} for w in ('jardin', 'oiseau') if w in by}

    def finish(folder, dec):
        core.finish(
            str(folder),
            ai,
            core.apply_decisions(ai, items, dec, 'Kim'),
            'Kim',
            '2026-12-25',
            'page',
            decisions=dec,
            items=items,
            gap_default='synthetic test book',
        )
        run_api(tmp_path, folder)
        return json.loads((folder / 'record.json').read_text()), (folder / 'review.md').read_text()

    rec, md = finish(tmp_path / 'none', french)
    assert (
        set(rec['apply']['language_parts']['by_language']) == {'fr'}
        and 'as Pidgin' not in md
        and rec['language_review']['not_reviewed'] == 0
        and 'pidgin' not in rec['language_review']
    )
    ship = lambda r: next(x for x in r['glance']['ship'] if x['what'] == 'Language tags')
    assert ship(rec)['ok'] is True
    rec2, md = finish(R, {**french, **{by[w]['id']: {**YES, 'bulk': 'pidgin'} for w in ('bruddah', 'sistah')}})
    assert (
        rec2['apply']['language_parts']['by_language']['hwc'] == 4
        and ship(rec2)['ok'] is True
        and ship(rec2)['text'] == ship(rec)['text']
    )
    assert (
        '**2 word forms tagged as Pidgin by Kim:** the AI left them untagged, but its explanation describes them as Pidgin.'
        in md
    )
    assert (
        f'- "bruddah": {HWC} (suggested from the AI\'s explanation) · 3 places' in md
        and '(group approval)' not in md
        and 'Approved in a group approval' not in md
    )
    out = next(R.glob('*_remediated.pdf'))

    def spans(pdf):
        got = []

        def walk(e):
            if isinstance(e, pikepdf.Array):
                [walk(x) for x in e]
            elif isinstance(e, pikepdf.Dictionary) and '/S' in e:
                if str(e.get('/Lang', '')) == 'hwc':
                    got.append(e)
                if '/K' in e:
                    walk(e.K)

        walk(pdf.Root.StructTreeRoot.K)
        return got

    from pdfminer.high_level import extract_text

    with pikepdf.open(out) as pdf:
        assert len(spans(pdf)) == 4
    assert extract_text(str(out)).split() == extract_text(str(tmp_path / 'book.pdf')).split()
