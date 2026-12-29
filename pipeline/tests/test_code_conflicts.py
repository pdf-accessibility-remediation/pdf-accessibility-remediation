"""test_code_conflicts.py: #227 part 3. A language code that the AI's own explanations contradict, found per code and never
changed without a person: the check, the review page's group decision, the record and review.md. Synthetic; no network.

    python -m pytest tests/test_code_conflicts.py -q
"""

import json, os, subprocess, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
from test_review_group_approval import DIGEST, run_api  # noqa: E402
from review import core  # noqa: E402
from lib import langtag, workorder_check  # noqa: E402


def form(word, lang, evidence, **more):
    return {
        'key': f'unknown|{word}',
        'form': word,
        'group': 'unknown',
        'class': ['unknown'],
        'lang': lang,
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 1,
        'evidence': evidence,
        **more,
    }


WRONG = [
    form('yiraka', 'aly', "italic Anindilyakwa word glossed 'didjeridu'"),
    form('emeba', 'aly', 'italic Anindilyakwa word for songs'),
    form('alawudawarra', 'aly', 'Anindilyakwa term for spiritual power'),
]


def wo(forms):
    return {
        'language_parts': {
            'version': 2,
            'forms': [dict(f) for f in forms],
            'parts': [[1 + i % 3, i, 0, 1, i] for i in range(len(forms))],
        }
    }


def test_a_code_is_questioned_only_when_the_group_contradicts_it():
    (c,) = langtag.code_conflicts(WRONG)
    assert (c['lang'], c['name'], c['says'], c['says_name'], c['forms'], c['named'], c['of']) == (
        'aly',
        'Alyawarr',
        'aoi',
        'Anindilyakwa',
        [0, 1, 2],
        3,
        3,
    )
    assert not langtag.code_conflicts(
        [*WRONG, form('x', 'aly', 'an Alyawarr word')]
    )  # one explanation names the code's own language
    assert not langtag.code_conflicts(
        [*WRONG[:1], form('a', 'aly', 'italic word'), form('b', 'aly', 'italic word')]
    )  # under half
    assert (
        langtag.code_conflicts([*WRONG[:2], form('a', 'aly', 'italic word'), form('b', 'aly', 'italic word')])[0][
            'named'
        ]
        == 2
    )  # half
    assert not langtag.code_conflicts([form('道', 'zh', 'English gloss follows')])  # a gloss is not another language
    assert not langtag.code_conflicts([form('Maori', 'mi', 'a Maori word')])  # an accent is no difference
    assert not langtag.code_conflicts([form('dila', 'bcl', 'a Bikol word')])  # Central Bikol is a Bikol
    assert not langtag.code_conflicts(
        [form('kami', 'ja-Latn', 'a Japanese word beside its Chinese origin')]
    )  # its own name is there too


def test_one_word_form_is_never_enough_and_two_are():
    """114 and 114s: cov30r's three warnings were each a code with one word form (a contextual mention of Filipino, twice, and a
    Japanese gloss that follows a word); none fires now. A true contradiction of two word forms still fires, and so does the
    26-form case of the reference books."""
    assert langtag.CONFLICT_MIN_FORMS == 2
    assert not langtag.code_conflicts(WRONG[:1])  # one form
    assert not langtag.code_conflicts(
        [form('bayanihan', 'tl', 'a word the Filipino workers used for helping each other')]
    )
    assert not langtag.code_conflicts(
        [form('pasyon', 'sa-Latn', 'a romanized Sanskrit term; a Japanese gloss follows it')]
    )
    (c,) = langtag.code_conflicts(WRONG[:2])  # a true 2-form contradiction
    assert (c['lang'], c['says'], c['named'], c['of'], c['forms']) == ('aly', 'aoi', 2, 2, [0, 1])
    many = [form(f'w{i}', 'aly', f'Anindilyakwa word number {i}') for i in range(26)]
    (c,) = langtag.code_conflicts(many)
    assert (c['lang'], c['says'], c['named'], c['of']) == ('aly', 'aoi', 26, 26)


def test_filipino_and_tagalog_are_one_language():
    """114: an explanation calling a word tagged Tagalog "Filipino" (or the reverse) names the code's own language."""
    tl = [form(f'salita{i}', 'tl', 'a Filipino term for a village gathering') for i in range(4)]
    fil = [form(f'salita{i}', 'fil', 'a Tagalog word for rice') for i in range(4)]
    assert not langtag.code_conflicts(tl) and not langtag.code_conflicts(fil)
    (c,) = langtag.code_conflicts(
        [form(f'salita{i}', 'tl', 'a Cebuano word for rice') for i in range(4)]
    )  # another language still counts
    assert (c['lang'], c['says']) == ('tl', 'ceb')


def test_hawaiian_pidgin_and_hawaiian_creole_name_the_creole_not_hawaiian():
    """#227 (274): the explanations of words tagged Hawaiʻi Creole English call it "Hawaiian Pidgin" as often as by its own name."""
    for says in ('a Hawaiian Pidgin word for food', 'Hawaiian Creole for brother', 'Hawaiʻi Creole English word'):
        assert not langtag.code_conflicts([form(f'word{i}', 'hwc', says) for i in range(4)]), says
    (c,) = langtag.code_conflicts(
        [form(f'word{i}', 'hwc', 'a Hawaiian word for a feast') for i in range(4)]
    )  # plain Hawaiian still counts
    assert (c['lang'], c['name'], c['says']) == ('hwc', 'Hawaiʻi Creole English (Pidgin)', 'haw')
    assert not langtag.code_conflicts([form(f'word{i}', 'haw', 'a Hawaiian word') for i in range(4)])


def test_another_pidgin_or_creole_does_not_name_hawaiis():
    """#227 (274): "pidgin" and "creole" alone are no name of Hawaiʻi Creole English when the explanation names another language."""
    for says in ('Tok Pisin, a creole of Papua New Guinea', 'Tok Pisin word (Melanesian Pidgin)'):
        (c,) = langtag.code_conflicts([form(f'w{i}', 'hwc', says) for i in range(4)])
        assert (c['says'], c['named'], c['of']) == ('tpi', 4, 4), says
    (c,) = langtag.code_conflicts(
        [*(form(f'w{i}', 'hwc', 'a Tok Pisin word') for i in range(3)), form('x', 'hwc', 'Melanesian Pidgin')]
    )
    assert (c['says'], c['named'], c['of']) == ('tpi', 3, 4)
    for says in (
        'Melanesian pidgin pronoun',
        'Chinese pidgin English form of "catch"',
        'Jamaican creole form',
    ):  # says nothing about the code
        assert not langtag.code_conflicts([form(f'w{i}', 'hwc', says) for i in range(4)]), says
        assert (
            langtag.code_conflicts(
                [*(form(f'w{i}', 'hwc', 'a Tok Pisin word') for i in range(3)), form('x', 'hwc', says)]
            )[0]['says']
            == 'tpi'
        ), says
    for says in (
        'a Pidgin word',
        "pidgin spelling of English 'there'",
        'Hawaii pidgin English expression',
        'local creole spelling of "brother"',
        'Pidgin word that came from Hawaiian',
    ):  # still its own name
        assert not langtag.code_conflicts([form(f'w{i}', 'hwc', says) for i in range(4)]), says


@pytest.mark.parametrize(
    'says',
    [
        'Nigerian Pidgin',
        'Solomon Islands Pidgin',
        'Solomons pidgin',
        'Vanuatu pidgin',
        'Cameroon Pidgin English',
        'Torres Strait Creole',
        'Torres Strait Islander creole',
        'Papua New Guinea pidgin',
        'Jamaican Creole',
        'China Coast pidgin',
        'Chinese-speaker pidgin',
        'Canton pidgin English',
        'Bêche-de-mer',
        'Tahitian pidgin',
        'the pidgin of Papua New Guinea',
        'pidgin used in the Solomon Islands',
        'the creole of Jamaica',
        'Norfolk Island creole',
        'Sierra Leone creole',
        'Virgin Islands Creole',
        'New Caledonia pidgin',
        'Haiti creole',
        'Trinidad creole',
        'Dutch creole',
        'the creole of St. Lucia',
        'pidgin spoken in West Africa',
        'Pijin, a creole',
        'Kriol, the creole',
        'Krio (creole)',
        'Papiamentu creole',
    ],
)
def test_the_pidgins_of_other_places_are_known_by_name(says):
    """290: by the ending of the name alone ("Nigerian"), a name such as "Vanuatu" or "Torres Strait" was taken for Hawaiʻi's."""
    assert langtag.HWC not in langtag._says_hwc(langtag._plain(f'{says} spelling of "there"'), []), says


@pytest.mark.parametrize(
    'says',
    [
        "Hawaiʻi's local pidgin",
        'Hawaii pidgin',
        'Hawaiian plantation pidgin',
        'an pidgin form',
        'more than pidgin',
        'local pidgin',
        'the woman, pidgin',
        'a Pidgin word of Chinese origin',
        'a pidgin of Hawaiian and English',
        'plantation pidgin',
        'English-based creole',
        'Honolulu pidgin',
    ],
)
def test_these_words_before_pidgin_name_no_other_place(says):
    assert langtag.HWC in langtag._says_hwc(langtag._plain(f'{says} for "there"'), []), says


def test_words_explained_as_hawaiian_pidgin_are_questioned_under_hawaiian():
    (c,) = langtag.code_conflicts([form(f'w{i}', 'haw', 'a Hawaiian Pidgin word') for i in range(3)])
    assert (c['says'], c['says_name']) == ('hwc', 'Hawaiʻi Creole English (Pidgin)')
    assert not langtag.code_conflicts([form('w', 'haw', 'a Hawaiian Pidgin word'), form('x', 'haw', 'a Hawaiian word')])


def test_a_word_with_hawaiian_marks_called_pidgin_is_not_approved_with_the_page():
    fs = [
        form('fadda', 'hwc', 'a Pidgin word'),
        form('ʻāina', 'hwc', 'a Pidgin word', **{'class': ['hawaiian']}),
        form('ʻohana', 'haw', 'a Hawaiian word', **{'class': ['hawaiian']}),
    ]
    assert [bool((it.get('context') or {}).get('bulk')) for it in page_items(fs)[1]] == [True, False, True]
    fs = [
        form(w, 'hwc', 'a Pidgin word', **{'class': c})
        for w, c in (
            ('kine', ['hawaiian']),
            ('da kine', ['unknown', 'hawaiian']),
            ('wen', ['unknown']),  # 290: the class also stands
            ('Hawai‘i', ['hawaiian']),
            ('mālama da land', ['marks']),
            ('pahaʻe', ['marks']),
        )
    ]  # for the shape alone
    assert [bool((it.get('context') or {}).get('bulk')) for it in page_items(fs)[1]] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]


def test_forms_a_person_or_a_rule_decided_are_not_questioned():
    for more in (
        {'decided': 'tagged'},
        {'decided': 'changed'},
        {'rule': 'reading'},
        {'current': 'aly'},
        {'custom': True},
        {'tag': False},
    ):
        assert not langtag.code_conflicts([{**f, **more} for f in WRONG]), more
    assert langtag.code_conflicts([{**WRONG[0], 'decided': 'tagged'}, *WRONG[1:]])[0]['forms'] == [
        1,
        2,
    ]  # the undecided ones still are
    assert not langtag.code_conflicts(
        [{**WRONG[0], 'decided': 'tagged'}, {**WRONG[1], 'decided': 'tagged'}, WRONG[2]]
    )  # one left: under the minimum


def page_items(forms):
    w = wo(forms)
    return w, core.build_items(w, DIGEST)


def test_the_review_page_gets_every_form_and_no_other_button_approves_them():
    w, items = page_items([*WRONG, form('mappō', 'ja-Latn', 'Japanese')])
    s = core.language_summary(items)
    (c,) = s['code_conflicts']
    assert (
        [r['form'] for r in c['rows']] == ['yiraka', 'emeba', 'alawudawarra']
        and c['rows'][0]['pages'] == [1]
        and c['rows'][0]['evidence'] == WRONG[0]['evidence']
    )
    assert {g['group']: g['bulk'] for g in s['groups']} == {'Alyawarr': 0, 'Japanese (Romanized)': 1}
    ids = [r['id'] for r in c['rows']]
    for d in (
        {'status': 'approved', 'bulk': 'all_shown'},
        {'status': 'changed', 'value': 'ja', 'bulk': 'code_conflict'},
        {'status': 'changed', 'value': 'aoi', 'bulk': 'all_shown'},
    ):
        out = core.apply_decisions(w, items, {i: d for i in ids})['language_parts']['forms']
        assert not any(f.get('decided') for f in out) and [f['lang'] for f in out[:3]] == ['aly'] * 3, d
    assert not core.language_summary(core.build_items(wo([form('mappō', 'ja-Latn', 'Japanese')]), DIGEST))[
        'code_conflicts'
    ]


@pytest.mark.parametrize('k', [0, 1, 2, 3])
def test_the_group_box_says_which_suggestions_are_from_an_earlier_try(tmp_path, k):
    """F12: the box decides a whole group in one click, so it says how many of its suggestions are from an earlier try, and marks each."""
    from test_dates import js_runner, js_file_cmd

    if js_runner() is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    _, items = page_items(WRONG)
    keys = [f['key'] for f in WRONG]
    s = core.language_summary(items, {*keys[:k], 'unknown|another form'})
    assert [bool(r.get('older')) for r in s['code_conflicts'][0]['rows']] == [i < k for i in range(3)]
    with open(os.path.join(os.path.dirname(core.__file__), 'page.html'), encoding='utf-8') as f:
        page = f.read()
    i = page.index('function langConflicts() {')
    fn = page[i : page.index('\n}\n', i) + 3]
    code = (
        'const esc = x => String(x), fmtN = x => String(x), finished = false, CONFLICT_OPEN = new Set(), conflictLeft = c => c.rows, conflictSet = c => [], langConflictTitle = c => "T", '
        f'CONFLICTS = () => ({json.dumps(s["code_conflicts"])});\n{fn}\n(typeof print === "function" ? print : console.log)(langConflicts());'
    )
    r = subprocess.run(js_file_cmd(code, tmp_path), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    said = {
        0: '',
        1: '1 of them was suggested in an earlier try. The last request to the AI brought no usable answer for it.',
        2: '2 of them were suggested in an earlier try. The last request to the AI brought no usable answer for them.',
        3: 'All of them were suggested in an earlier try. The last request to the AI brought no usable answer for them.',
    }[k]
    assert (
        r.stdout.count(' · Suggested in an earlier try</span>') == k
        and r.stdout.count('The last request to the AI') == bool(k)
        and f'<p class="lang-meta">{said}</p>' in r.stdout + '<p class="lang-meta"></p>'
    )


def test_the_group_decision_keeps_what_the_ai_proposed_and_what_the_person_chose_apart():
    w, items = page_items(WRONG)
    ids = [r['id'] for r in core.code_conflicts(items)[0]['rows']]
    dec = {i: {'status': 'changed', 'value': 'aoi', 'bulk': 'code_conflict'} for i in ids}
    out = core.apply_decisions(w, items, dec)
    f = out['language_parts']['forms']
    assert {(x['lang'], x['decided']) for x in f} == {('aoi', 'changed')} and [
        x['lang'] for x in w['language_parts']['forms']
    ] == ['aly'] * 3
    assert f[0]['group_approval'] == {
        'button': 'code_conflict',
        'lang': 'aoi',
        'from': 'aly',
        'evidence': '3 of 3 explanations name Anindilyakwa',
    }
    assert not workorder_check.check_language_parts(out, 3) and f[0]['group_approval']
    lr = core.language_review(items, dec)
    assert (
        lr['changed'] == 3
        and lr['code_conflict'] == {'changed': 3, 'kept': 0}
        and lr['not_reviewed'] == 0
        and 'code_conflict' not in lr['bulk_by']
    )
    keep = {i: {'status': 'approved', 'bulk': 'code_conflict'} for i in ids}
    f = core.apply_decisions(w, items, keep)['language_parts']['forms']
    assert {(x['lang'], x['decided'], x['group_approval']['from']) for x in f} == {
        ('aly', 'tagged', 'aly')
    } and not langtag.code_conflicts(f)
    one = {
        ids[0]: {'status': 'changed', 'value': 'ja'},
        **{i: dec[i] for i in ids[1:]},
    }  # a form decided on its own keeps its own choice
    f = core.apply_decisions(w, items, one)['language_parts']['forms']
    assert [x['lang'] for x in f] == ['ja', 'aoi', 'aoi'] and 'group_approval' not in f[0]


def test_the_report_asks_until_a_person_decides(tmp_path):
    words = [f['form'] for f in WRONG]
    langpdf.build(
        str(tmp_path / 'book.pdf'),
        [
            {'tag': 'H1', 'text': 'Chapter One'},
            {'text': f'They play the {words[0]} and sing {words[1]} with {words[2]} today.'},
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
    from lib import plpages, langcands, langreq
    import pikepdf

    with pikepdf.open(tmp_path / 'book.pdf') as pdf:
        found = langreq.forms(
            langcands.book(plpages.Pages(str(tmp_path / 'book.pdf')), doc_lang='en', pdf=pdf)['places']
        )
    keys = {f['form']: f'{f["group"]}|{f["form"]}' for f in found}
    have = [x for x in words if x in keys]
    assert len(have) >= 2, keys
    (tmp_path / 'book.language.json').write_text(
        json.dumps(
            {
                'schema': 'language-run/1',
                'decisions': {
                    keys[x]: {
                        'lang': 'aly',
                        'confidence': 'high',
                        'why': 'language',
                        'evidence': 'italic Anindilyakwa word',
                    }
                    for x in have
                },
            }
        )
    )
    R = tmp_path / 'run'
    run_api(tmp_path, R, REVIEW='1', LANG_REPLY=str(tmp_path / 'book.language.json'))
    ai = json.loads((R / 'workorder.ai.json').read_text())
    items = json.loads((R / 'review_items.json').read_text())['items']
    import shutil

    shutil.copytree(R, tmp_path / 'other')
    ids = [r['id'] for r in core.code_conflicts(items)[0]['rows']]
    assert len(ids) == len(have)

    def finish(folder, dec):
        core.finish(
            str(folder),
            ai,
            core.apply_decisions(ai, items, dec),
            'Kim',
            '2026-12-18',
            'page',
            decisions=dec,
            items=items,
            gap_default='synthetic test book',
        )
        run_api(tmp_path, folder)
        return json.loads((folder / 'record.json').read_text()), (folder / 'review.md').read_text()

    rec, md = finish(R, {})  # finished with the group left undecided
    row = "Language codes agree with the AI's explanations"
    assert f'| {row} | **CHECK** | {len(have)} word forms tagged Alyawarr whose explanations name Anindilyakwa' in md
    assert all(f'- "{x}" · PDF 1' in md for x in have)
    (i,) = [
        x for x in rec['glance']['issues'] if x['text'].startswith("Language codes the AI's explanations contradict: ")
    ]
    assert i['pages'] == [1] and i['topic'] == 'Languages' and i['where']['title'] == 'Language Tags'
    assert set(rec['apply']['language_parts']['by_language']) == {'aly'}  # today's tags stay
    rec, md = finish(
        tmp_path / 'other', {i: {'status': 'changed', 'value': 'aoi', 'bulk': 'code_conflict'} for i in ids}
    )
    assert row not in md and not any(x['text'].startswith('Language codes') for x in rec['glance']['issues'])
    assert (
        f'**Language decided by a person for {len(have)} word forms together:** the AI tagged them Alyawarr; changed to Anindilyakwa.'
        in md
    )
    assert set(rec['apply']['language_parts']['by_language']) == {'aoi'}
