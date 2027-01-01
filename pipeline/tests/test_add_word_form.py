"""#176 round 08 item 13: "Add a word form" on the review page's "Languages" section (report 06 §10 with review 07 §2):
the search (review/addform.py, lib/langcands match_phrase), the addition (review/core.add_entries, add_form), the
server's /lang-find, Finish, apply.py and verify, review.md's line, and the page's handling. Synthetic pages
(tests/langpdf.py); no book content."""

import os, re, sys, json, copy, hashlib, threading, subprocess, urllib.parse
import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from review import addform, core, server  # noqa: E402
from lib import langcands  # noqa: E402

K = 'unknown|Genji'
RUNS = [
    {'text': 'Hello there and the mono of things'},
    {'font': 'F3', 'text': 'Moxibustion kyū is old; kyū works.'},
    {'text': 'They read the Tale of Genji and Genji alone.'},
]


def pdf(tmp_path, name='book.pdf'):
    return langpdf.build(str(tmp_path / name), RUNS)


def lp_with_genji():
    """The AI's language_parts: "Genji" (the second, standalone one: run 2, characters 32-36) as a row."""
    f = {
        'key': K,
        'form': 'Genji',
        'group': 'unknown',
        'class': ['unknown'],
        'lang': 'ja-Latn',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 1,
    }
    return {'version': 2, 'forms': [f], 'parts': [[1, 2, 32, 36, 0]]}


def search(src, **kw):
    return addform.Search(src, lp_with_genji(), labels={1: 'iv'}, **kw)


# ------------------------------------------------------------------ the search
def test_every_place_is_found_case_ignored_marks_kept(tmp_path):
    s = search(pdf(tmp_path))
    r = s.find('KYŪ')
    assert (
        r['state'] == 'found'
        and r['total'] == 2
        and r['ok'] == 2
        and [p['text'] for p in r['places']] == ['kyū', 'kyū']
    )
    assert (
        r['places'][0]['label'] == 'iv'
        and r['places'][0]['context'][1] == 'kyū'
        and r['places'][0]['context'][0].endswith('Moxibustion')
    )
    n = s.find('kyu')
    assert n['state'] == 'not_found' and n['variants'] == ['kyū']  # "Found with different letters"
    assert s.find('nothing like this')['state'] == 'not_found' and s.find('   ')['state'] == 'empty'


def test_any_word_is_searched_not_only_the_finders_candidates(tmp_path):
    """ "Hello" and "things" are English and no candidates; a person may still add them."""
    s = search(pdf(tmp_path))
    assert s.find('the mono of things')['state'] == 'found'
    assert langcands.in_english('Hello') and s.find('hello')['state'] == 'found'


def test_a_form_already_listed_opens_its_row(tmp_path):
    """Review 07 §2.3: any row of the same form, case and spacing ignored, whatever its group."""
    s = addform.Search(
        pdf(tmp_path),
        lp_with_genji(),
        row_of=lambda f: {'id': 'language:' + f['key'], 'group': 'Japanese (Romanized)', 'index': 0},
    )
    r = s.find('  genji ')
    assert r['state'] == 'listed' and r['listed'] == 'Genji' and r['row']['id'] == 'language:' + K


def test_a_held_back_form_can_be_added(tmp_path):
    """Review 09 M2: a form held back (never sent to the AI) has no row, so it is searched and can be added, with "This
    word form was not sent to the AI: select the places to tag" (the page's line)."""
    s = search(pdf(tmp_path), held=['Moxibustion'])
    r = s.find('moxibustion')
    assert r['state'] == 'found' and r['ai_left'] == {'held': True, 'form': 'Moxibustion'} and r['ok'] == 1
    wo = {}
    assert core.add_entries(wo, [addition('moxibustion', all_=True)], {}, 'Kim', forms=s) == []
    assert wo['language_parts']['forms'][0]['decided'] == 'added'
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "r.ai_left.held ? ' This word form was not sent to the AI: select the places to tag.'" in page


def test_an_overlapping_place_cant_be_ticked(tmp_path):
    """Review 07 §2.1: the listed row is the second "Genji"; "Genji alone" holds that place, so it can't be ticked, and the
    title "Tale of Genji" (the first "Genji") is free."""
    s = search(pdf(tmp_path))
    r = s.find('Genji alone')
    (p,) = r['places']
    assert not p['ok'] and p['why'] == 'holds' and p['other'] == 'Genji'
    t = s.find('Tale of Genji')
    assert t['places'][0]['ok']


def test_an_english_list_form_starts_unticked(tmp_path):
    s = search(pdf(tmp_path))
    assert s.find('mono')['english'] is True and s.find('Tale of Genji')['english'] is False
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'const tickAll = !r.english && !nameLeft(r);' in page


def test_a_page_rewritten_from_ocr_is_refused(tmp_path):
    (p,) = search(pdf(tmp_path), rewritten={1}).find('Tale of Genji')['places']
    assert not p['ok'] and p['why'] == 'page'


def test_place_ids_are_the_same_in_a_new_search(tmp_path):
    """The addition names places by id: a later server (a "Review again") finds the same ids."""
    src = pdf(tmp_path)
    assert [p['id'] for p in search(src).find('kyū')['places']] == [p['id'] for p in search(src).find('kyū')['places']]


def test_a_phrase_stops_at_a_bracket(tmp_path):
    src = langpdf.build(str(tmp_path / 'b.pdf'), [{'font': 'F3', 'text': 'Treated by moxibustion (kyū) twice.'}])
    assert addform.Search(src, {}).find('moxibustion kyū')['state'] == 'not_found'


# ------------------------------------------------------------------ the addition
def addition(form, places=None, lang='ja-Latn', all_=False):
    v = {'lang': lang, 'count': 1, 'added_on': '2026-11-27'}
    v.update({'all': True} if all_ else {'places': places or []})
    return {'kind': 'language_form', 'target': form, 'value': v}


def test_an_addition_becomes_a_tagged_form_with_its_rows(tmp_path):
    s = search(pdf(tmp_path))
    pid = s.find('Tale of Genji')['places'][0]['id']
    wo = {'language_parts': lp_with_genji()}
    assert (
        core.add_entries(wo, [addition('Tale of Genji', [pid]), addition('kyū', all_=True)], {}, 'Kim', forms=s) == []
    )
    f = wo['language_parts']['forms']
    assert (
        f[1]['form'] == 'Tale of Genji'
        and f[1]['decided'] == 'added'
        and f[1]['tag']
        and f[1]['added'] == {'by': 'Kim', 'on': '2026-11-27'}
    )
    assert f[2]['places'] == 2 and wo['language_parts']['parts'][1:] == [
        [1, 2, 14, 26, 1],
        [1, 1, 12, 14, 2],
        [1, 1, 24, 26, 2],
    ]
    assert f[0]['tag'] and wo['language_parts']['parts'][0] == [1, 2, 32, 36, 0]  # the listed row untouched


def test_the_name_of_an_added_form_is_that_of_the_press(tmp_path):
    s = search(pdf(tmp_path))
    a = addition('kyū', all_=True)

    def who(a, by):
        wo = {'language_parts': lp_with_genji()}
        assert core.add_entries(wo, [a], {}, by, forms=s) == []
        return wo['language_parts']['forms'][1]['added']['by']

    assert who({**a, 'by': 'Kim'}, 'Lee') == 'Kim' and who({**a, 'by': ''}, 'Lee') == who(a, 'Lee') == 'Lee'


def test_the_next_session_keeps_the_name_of_an_added_form(tmp_path):
    import inspect
    from review import sessions as S

    s = search(pdf(tmp_path))
    a = addition('kyū', all_=True)
    for press, name in (
        ({'by': 'Kim'}, 'Kim'),
        ({'by': ''}, 'Lee'),
        ({}, 'Lee'),
    ):  # Lee finished the session it comes from, Noe finishes this one
        adds = [{**a, **press}]
        S.forms_signed(adds, 'Lee')
        wo = {'language_parts': lp_with_genji()}
        assert (
            core.add_entries(wo, adds, {}, 'Noe', forms=s) == []
            and wo['language_parts']['forms'][1]['added']['by'] == name
        )
    assert "forms_signed(additions, sv.get('reviewer'))" in inspect.getsource(S.open_session)


def test_who_changes_an_added_form_signs_it():
    page = page_src()
    assert (
        page.count('langSigned(a, ') == 3
        and 'a.by = state.reviewer.trim();' in page.split('const langSigned = ')[1].split('\n')[0]
    )


def test_refusals_each_have_a_fix(tmp_path):
    s = search(pdf(tmp_path))
    wo = {'language_parts': lp_with_genji()}

    def why(*adds):
        return [r['why'] for r in core.add_entries(wo, list(adds), {}, 'Kim', forms=s)]

    whys = [
        why(addition('Genji', ['x']))[0],
        why(addition('kyū', []))[0],
        why(addition('kyū', ['1:9.0-1']))[0],
        why(addition('Genji alone', [s.find('Genji alone')['places'][0]['id']]))[0],
        why(addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']], lang='klingon'))[0],
        why(addition('nothing like this', all_=True))[0],
        why(addition('Tale', all_=True), addition('Tale', all_=True))[0],
    ]
    assert whys == [
        'already listed',
        'no places chosen',
        'a place is no longer in the PDF',
        "a place can't take a language tag",
        'not a language tag the PDF can take',
        'not in the PDF',
        'added twice',
    ], whys
    assert all(
        w in core.FIX
        for w in whys
        + [
            "the PDF's text can't be searched here",
            'overlaps another added word form',
            "this run's language tags are in an older form",
        ]
    )
    assert (
        core.add_entries({}, [addition('kyū', all_=True)], {}, 'Kim')[0]['why']
        == "the PDF's text can't be searched here"
    )
    assert [x['form'] for x in wo['language_parts']['forms']] == ['Genji', 'Tale']  # only the first "Tale" was added


def test_two_additions_may_not_overlap(tmp_path):
    s = search(pdf(tmp_path))
    a = addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']])
    b = addition('Tale', [s.find('Tale')['places'][0]['id']])
    wo = {}
    assert [r['why'] for r in core.add_entries(wo, [a, b], {}, 'Kim', forms=s)] == ['overlaps another added word form']


def test_a_custom_tag_is_canonical_and_marked(tmp_path):
    s = search(pdf(tmp_path))
    wo = {}
    assert core.add_entries(wo, [addition('kyū', all_=True, lang='TLH')], {}, 'Kim', forms=s) == []
    f = wo['language_parts']['forms'][0]
    assert (f['lang'], f.get('custom')) == ('tlh', True)


def test_the_page_keeps_word_form_additions_and_lists_them_apart():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert (
        "addById[aid(a)] || (a.kind === 'language_form' && DATA.word_forms_addable)" in page
    )  # never dropped at load (Review again)
    assert (
        "const OWN_PLACE = new Set(['language_form', 'scan_table', 'text_page', 'rule_heading', 'keep_line', 'page_numbers', 'heading_group', 'move_text', 'label_join']);"
        in page
        and 'const cardAdds = () => state.additions.filter(a => !OWN_PLACE.has(a.kind) && !madeIds.has(aid(a)));'
        in page
    )  # #227
    for t in (
        'Add a word form',
        '>Find</button>',
        'Add the word form',
        '>Remove</button>',
        'Searching the PDF…',
        "document.getElementById('langAddH').focus();",
        '<legend>Places of "',
        "tc('Added by a person')",
        "This place can\\'t be tagged: the word is drawn in two pieces.",
        "This page can\\'t take language tags.",
    ):
        assert t in page, t


def test_a_reopened_session_copies_word_form_additions():
    """sessions.open_session copies the earlier session's additions as they are (no filter by kind)."""
    import inspect
    from review import sessions as S

    assert "additions = copy.deepcopy(sv.get('additions') or [])" in inspect.getsource(S.open_session)


# ------------------------------------------------------------------ end to end: the server, Finish, apply.py, verify
@pytest.fixture
def R(tmp_path, monkeypatch):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = pdf(tmp_path)
    R = tmp_path / 'run'
    R.mkdir()
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    core.save(
        str(R / 'workorder.ai.json'),
        {'schema': 'workorder/0.1', 'source': {'sha256': sha}, 'language_parts': lp_with_genji()},
    )
    core.prepare(str(R), str(src))
    return R


def test_find_finish_apply_and_verify(R, monkeypatch, tmp_path):
    from test_review_acrobat import call, start

    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/lang-find', {'form': 'Tale of Genji'})
        r = json.loads(b)
        assert st == 200 and r['state'] == 'found' and r['more'] == 0 and 'rows' not in r['places'][0]
        assert call(port, '/lang-find', {'form': 'x' * 201})[0] == 400
        lid = next(
            it['id'] for it in core.load(str(R / 'review_items.json'))['items'] if it.get('kind') == core.LANG_KIND
        )
        add = [addition('Tale of Genji', [r['places'][0]['id']])]
        st, b, _ = call(
            port,
            '/finish',
            {
                'reviewer': 'Kim',
                'decisions': {lid: {'status': 'approved'}},
                'additions': add,
                'accept_unreviewed': True,
                'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later', 'title_kept': 'later'},
            },
        )
        assert st == 200 and json.loads(b).get('finished'), b
    finally:
        t.join(15)
    wo = core.load(str(R / 'workorder.json'))
    rv = core.load(str(R / 'review.json'))
    assert [f['form'] for f in wo['language_parts']['forms']] == ['Genji', 'Tale of Genji']
    assert rv['language']['added'] == 1 and rv['language']['not_reviewed'] == 0
    out = tmp_path / 'o.pdf'
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo))
    subprocess.run(
        [
            sys.executable,
            os.path.join(PIPE, 'apply.py'),
            core.load(str(R / 'review_items.json'))['pdf'],
            str(p),
            str(out),
        ],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    src = core.load(str(R / 'review_items.json'))['pdf']
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), src, str(out)],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    log, ver = json.load(open(str(out) + '.log.json')), json.load(open(str(out) + '.verify.json'))
    assert not log['language_parts'].get('refused'), log['language_parts']
    assert ver['language']['all_match'] and ver['language']['spans_written'] == 2, ver[
        'language'
    ]  # verify checks the added tag too
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and ver['index']['dangling'] == 0
    with pikepdf.open(str(out)) as d:
        langs = sorted(
            str(o.Lang) for o in d.objects if isinstance(o, pikepdf.Dictionary) and '/S' in o and '/Lang' in o
        )
    assert langs == ['ja-Latn', 'ja-Latn']  # "Genji" and the added title


def test_a_listed_form_with_no_row_is_searched_like_any_other(tmp_path):
    """A form the AI left untagged (a name, part of English) is listed but has no row: its places are listed as any
    search's (review 07 §2.2 and §2.4 apply), its own untagged rows are no overlap, and the addition is a form of its own."""
    lp = lp_with_genji()
    lp['forms'][0].update(tag=False, lang=None, why='name')
    s = addform.Search(pdf(tmp_path), lp, row_of=lambda f: None)
    r = s.find('genji')
    assert (
        r['state'] == 'found' and r['ai_left'] == {'why': 'name', 'form': 'Genji'} and r['total'] == 2 and r['ok'] == 2
    )
    wo = {'language_parts': copy.deepcopy(lp)}
    assert core.add_entries(wo, [addition('genji', all_=True)], {}, 'Kim', forms=s) == []
    f = wo['language_parts']['forms']
    assert [(x['form'], x['tag']) for x in f] == [('Genji', False), ('genji', True)] and f[1]['places'] == 2


def test_characters_are_found_inside_a_longer_run(tmp_path):
    """Chinese, Japanese or Korean text has no spaces: a form in characters is found inside a run (review 07 §2, advisor)."""
    src = langpdf.build(
        str(tmp_path / 'c.pdf'),
        [{'text': 'See the term'}, {'font': 'F2', 'text': '地獄極楽'}, {'font': 'F2', 'text': '極楽地獄'}],
    )
    r = addform.Search(src, {}).find('地獄')
    assert r['state'] == 'found' and [p['rows'][0][1:] for p in r['places']] == [[1, 0, 1], [2, 2, 3]]


def test_a_book_whose_only_language_form_is_added_reads_approved(tmp_path, monkeypatch):
    """No AI language forms at all, one word form added: the review records it as decided, and the Language Tags line
    of "Ready to Ship?" reads Approved, not Not Reviewed."""
    from lib import glance

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = pdf(tmp_path)
    R = tmp_path / 'run0'
    R.mkdir()
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    ai = {'schema': 'workorder/0.1', 'source': {'sha256': sha}}
    core.save(str(R / 'workorder.ai.json'), ai)
    core.prepare(str(R), str(src))
    items = core.load(str(R / 'review_items.json'))['items']
    assert not [it for it in items if it.get('kind') == core.LANG_KIND]
    s = addform.Search(src, {})
    adds = [addition('Tale of Genji', all_=True)]
    wo = core.apply_decisions(ai, items, {})
    assert core.add_entries(wo, adds, {}, 'Kim', forms=s) == []
    v = core.finish(
        str(R), ai, wo, 'Kim', '2026-11-27', 'page', decisions={}, items=items, additions=adds, gap_default='later'
    )
    assert v['language']['added'] == 1 and v['language']['not_reviewed'] == 0
    ok, text = glance._language_line(
        {'workorder': wo, 'language_review': v['language'], 'language_status': {'state': 'decided', 'candidates': 1}}
    )
    assert ok and text.startswith('Approved (Kim on November 27, 2026'), text


# ------------------------------------------------------------------ round 08b: duplicates (Patrick)
def test_a_place_in_another_addition_cant_be_ticked(tmp_path):
    s = search(pdf(tmp_path))
    other = addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']])
    r = core.word_form_view(s.find('Tale'), [other], s)
    (p,) = r['places']
    assert not p['ok'] and p['why'] == 'part' and p['other'] == 'Tale of Genji' and p['added'] and r['ok'] == 0
    assert s.find('Tale')['places'][0]['ok']  # the cached search itself is not changed
    assert core.word_form_view(s.find('kyū'), [other], s)['ok'] == 2  # places elsewhere stay free
    assert core.word_form_view(s.find('Tale of Genji'), [other], s)['places'][0][
        'ok'
    ]  # its own addition is no obstacle


def test_the_server_marks_places_in_other_additions(R, monkeypatch):
    from test_review_acrobat import call, start, stop

    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/lang-find', {'form': 'Tale of Genji'})
        pid = json.loads(b)['places'][0]['id']
        st, b, _ = call(port, '/lang-find', {'form': 'of Genji', 'others': [addition('Tale of Genji', [pid])]})
        (p,) = json.loads(b)['places']
        assert st == 200 and not p['ok'] and p['why'] == 'part' and p['added']
    finally:
        stop(port, t)


def test_the_page_notes_a_duplicate_under_the_field_with_a_link_to_its_row():
    """Round 12 (Patrick): a duplicate no longer moves the reader. "This word form already exists in the language rows.
    See here" (or "… has already been added.") sits under the field, with the draft notice's dismiss button, said in the
    status line; "here" opens the row's fold and moves focus to the row."""
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "LADD_DUPE_ROW = 'This word form already exists in the language rows.'" in page
    assert "LADD_DUPE_ADDED = 'This word form has already been added.'" in page
    assert (
        'return langAddErr(esc(LADD_DUPE_ROW) + (b.row ? \' See <a href="#" data-ladd="goto" class="lang-link" aria-label="See the row for \' + esc(b.listed || b.form) + \'" data-go="\' + esc(JSON.stringify(b.row)) + \'">here</a>\' : \'\'), true, true);'
        in page
    )
    assert "if (mine) return langAddErr(esc(LADD_DUPE_ADDED) + ' See '" in page
    assert (
        '<button type="button" class="msg-x" data-ladd="errx" aria-label="Dismiss"><span aria-hidden="true">×</span></button>'
        in page
    )
    assert (
        "if (note) { f.removeAttribute('aria-invalid'); const st = document.getElementById('langAddStatus'); if (st) { st.classList.add('sr-only'); st.textContent"
        in page
    )  # said, not shown twice
    assert (
        'await langGo(g.group, Math.floor(go.index / LANG_PAGE) + 1);' in page
        and 'const f = langRowFirst(row); if (f) f.focus();' in page
    )
    assert 'langDupe(' not in page  # the row is never opened by itself
    for t in ('data-ladd="rowlang"', 'data-ladd="rowplaces"', 'others: langOthers(typed)'):
        assert t in page, t


# ------------------------------------------------------------------ round 10 (review 09 M1)
def test_an_untagged_ai_form_with_no_row_blocks_no_addition(tmp_path):
    """ "Tale of" answered English (no row, nothing tags it) doesn't stop "Tale of Genji" from being added over it."""
    lp = lp_with_genji()
    lp['forms'].append(
        {
            'key': 'italic_english|Tale of',
            'form': 'Tale of',
            'group': 'italic_english',
            'class': ['italic_english'],
            'lang': None,
            'confidence': 'high',
            'why': 'english',
            'tag': False,
            'places': 1,
        }
    )
    lp['parts'].append([1, 2, 14, 20, 1])  # "Tale of" in the title
    s = addform.Search(pdf(tmp_path), lp)
    (p,) = s.find('Tale of Genji')['places']
    assert p['ok'], p
    wo = {'language_parts': copy.deepcopy(lp)}
    assert core.add_entries(wo, [addition('Tale of Genji', [p['id']])], {}, 'Kim', forms=s) == []


def test_a_form_tagged_after_the_search_blocks_the_addition_at_finish(tmp_path):
    """The search's obstacles are fixed when it is made; at Finish the addition meets the work order as decided: an
    overlap with a form the person tagged ("Change Language") is refused, with a fix text."""
    lp = lp_with_genji()
    lp['forms'].append(
        {
            'key': 'italic_english|Tale of',
            'form': 'Tale of',
            'group': 'italic_english',
            'class': ['italic_english'],
            'lang': None,
            'confidence': 'high',
            'why': 'english',
            'tag': False,
            'places': 1,
        }
    )
    lp['parts'].append([1, 2, 14, 20, 1])
    s = addform.Search(pdf(tmp_path), lp)
    pid = s.find('Tale of Genji')['places'][0]['id']
    wo = {'language_parts': copy.deepcopy(lp)}
    wo['language_parts']['forms'][1].update(
        tag=True, lang='en-GB', decided='changed'
    )  # as apply_decisions writes a change
    (r,) = core.add_entries(wo, [addition('Tale of Genji', [pid])], {}, 'Kim', forms=s)
    assert r['why'] == 'overlaps the word form "Tale of", which you tagged'
    assert core.fix(r['why'], 10).startswith('A place of this word form overlaps a word form you tagged.')


# ------------------------------------------------------------------ round 10 (review 09 L2)
def test_select_all_then_untick_one_records_the_ids(tmp_path):
    """ "Select all" past the 200 listed records every place (all: true) only while it stands; unticking a box afterwards
    (the change handlers clear the flag, in the panel and in "Change places") records the ids still ticked, so the
    unticked place is never tagged at Finish."""
    import test_dates

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert (
        "if (e.target.matches('#langAddResult input[data-pid]')) { if (LADD) { LADD.all = false; LADD.picked = langAddPicked(); } return; }"
        in page
    )
    assert "if (e.target.matches('.lang-row-places input[data-pid]'))" in page and 'delete box.dataset.all;' in page
    assert (
        'const pv = langAddValue(picked, LADD.all, r)' in page and 'langAddValue(picked, !!box.dataset.all, r)' in page
    )
    a = page.index('function langAddValue(')
    b = page.index('\n}\n', a) + 3
    code = (
        page[a:b]
        + """
const r = {more: 47, ok: 244};
const every = new Set(['p1', 'p2', 'p3']);
const afterUntick = new Set(['p1', 'p3']);
const out = [langAddValue(every, true, r), langAddValue(afterUntick, false, r), langAddValue(every, true, {more: 0, ok: 3})];
(typeof print === "function" ? print : console.log)(JSON.stringify(out));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [
        {'all': True, 'count': 244, 'total': 244},
        {'places': ['p1', 'p3'], 'count': 2, 'total': 244},
        {'places': ['p1', 'p2', 'p3'], 'count': 3, 'total': 3},
    ]
    # and at Finish an id list takes exactly those places, never the unticked one
    s = search(pdf(tmp_path))
    ids = [p['id'] for p in s.find('kyū')['places']]
    rows, why = addform.chosen(s.find('kyū'), {'places': ids[:1]})
    assert why is None and len(rows) == 1


# ------------------------------------------------------------------ round 12 (review 11, L1-L4)
def test_select_all_leaves_out_places_an_earlier_addition_holds(tmp_path):
    """L1: "all" is resolved without the places the additions before it hold, as the page showed them (not tickable),
    so the later addition is not refused whole."""
    s = search(pdf(tmp_path))
    first = addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']])
    later = addition('Tale', all_=True)  # its one place is inside "Tale of Genji"
    wo = {}
    assert [r['why'] for r in core.add_entries(wo, [first, later], {}, 'Kim', forms=s)] == ['no places chosen']
    later2 = addition('kyū', all_=True)  # places elsewhere: all of them taken
    wo = {}
    assert (
        core.add_entries(wo, [first, later2], {}, 'Kim', forms=s) == []
        and wo['language_parts']['forms'][1]['places'] == 2
    )


def test_a_form_left_untagged_by_the_reviewer_no_longer_blocks(tmp_path):
    """L3: the page sends its language decisions; a form the reviewer leaves untagged releases its places in the search,
    and at Finish (the form not tagged in the work order as decided) the addition is accepted."""
    s = search(pdf(tmp_path))
    (p,) = s.find('Genji alone')['places']
    assert not p['ok'] and p['blockers'] == [K]
    items = [{'id': 'language:' + K, 'kind': core.LANG_KIND, 'ai': 'ja-Latn', 'context': {'form_key': K}}]
    assert core.released_keys(items, {}) == [] and core.released_keys(
        items, {'language:' + K: {'status': 'rejected'}}
    ) == [K]
    v = core.word_form_view(s.find('Genji alone'), (), s, [K])
    assert v['places'][0]['ok'] and s.find('Genji alone')['places'][0]['ok'] is False  # the cached search is unchanged
    wo = {'language_parts': lp_with_genji()}
    wo['language_parts']['forms'][0].update(tag=False, decided='untagged')
    assert core.add_entries(wo, [addition('Genji alone', [p['id']])], {}, 'Kim', forms=s) == []
    wo2 = {'language_parts': lp_with_genji()}  # still tagged: refused
    assert (
        core.add_entries(wo2, [addition('Genji alone', [p['id']])], {}, 'Kim', forms=s)[0]['why']
        == "a place can't take a language tag"
    )
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert page.count('decisions: langDecs()') == 2


def test_a_form_name_with_a_straight_quote_keeps_its_fix_text():
    """L4."""
    why = 'overlaps the word form "the "Kokin" anthology", which you tagged'
    assert core.fix(why, 10).startswith('A place of this word form overlaps a word form you tagged.')


def test_the_date_of_an_addition_is_the_local_date():
    """L2: the reviewer's own day (getFullYear, getMonth, getDate), never the UTC day of toISOString."""
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'added_on: localDay()' in page and 'toISOString().slice(0, 10)' not in page


# ------------------------------------------------------------------ round 12 (Patrick's test, items 1-11)
def page_src():
    return open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()


def test_round12_panel_text():
    """1, 6, 7, 9, 11: the field's label, "Find", "Confirm" (both Custom tag fields), "Hide" while open, the added rows'
    "Remove" and "Save", no "Added by a person: " in their grey line, no results heading."""
    p = page_src()
    assert (
        '<label for="langAddField">Word form or phrase, as printed in the PDF</label>' in p
        and '<button type="button" id="langAddFind">Find</button>' in p
    )  # round 14
    assert (
        p.count('>Confirm</button>') == 4 and 'use this tag</button>' not in p.lower()
    )  # round 14: an added row's Custom tag too; #162: Dictionary Language Rule's Custom tag too
    assert "e.target.textContent = open ? 'Hide' : 'Add a word form';" in p and "ob.textContent = 'Hide';" in p
    assert (
        'aria-label="Remove \' + esc(a.target) + \'">Remove</button>' in p
        and '>Save</button>' in p
        and 'save the places' not in p.lower()
    )
    assert 'are saved: ' not in p and "'Places of \"' + esc(r.form) + '\"</h3>'" not in p
    assert '<p id="langAddH" class="lang-add-sum" tabindex="-1">' in p  # focus lands on the summary line


def test_round12_every_message_under_the_field_has_a_dismiss_button():
    p = page_src()
    a = p.index('function langAddErr(')
    b = p.index('\n}\n', a)
    body = p[a:b]
    assert 'data-ladd="errx" aria-label="Dismiss"><span aria-hidden="true">×</span>' in body
    assert "if (act === 'errx') { langAddErr(null); document.getElementById('langAddField').focus(); return; }" in p
    assert "LADD_EMPTY = 'Type a word form or phrase as the PDF prints it.'" in p


def test_round12_a_name_starts_unticked_with_its_line(tmp_path):
    """3: the AI left the form untagged as a name: nothing ticked, and the line says names need no tag."""
    p = page_src()
    assert "const nameLeft = r => !!(r.ai_left && !r.ai_left.held && r.ai_left.why === 'name');" in p
    assert (
        'The AI left this word form untagged as a name: names need no language tag. Select the places to tag, if any.'
        in p
    )
    lp = lp_with_genji()
    lp['forms'][0].update(tag=False, lang=None, why='name')
    r = addform.Search(pdf(tmp_path), lp, row_of=lambda f: None).find('Genji')
    assert r['ai_left']['why'] == 'name' and r['english'] is False  # the page's nameLeft, not the word list, unticks it


def test_round12_no_taggable_place_hides_the_controls():
    """4: 0 of N can be tagged: no "Select all", "Clear all", "Language" or "Add the word form"; the places still listed."""
    p = page_src()
    assert (
        'const none = !r.ok;' in p
        and '(none ? \'<div class="lang-bar" data-pbar-only hidden><button type="button" data-pexpand aria-expanded="false" hidden>Show all</button></div>\' : \'<div class="lang-bar"><button type="button" data-ladd="all">Select all</button>'
        in p
    )
    assert "(none ? '' :\n    '<p><label for=\"langAddLang\">Language</label>" in p


def test_round12_a_reason_links_to_the_row_that_holds_the_form(tmp_path):
    """5: "Part of "Genji", already listed." with "listed" a link to that row; the orange meets 4.5:1 in both themes."""
    s = addform.Search(
        pdf(tmp_path),
        lp_with_genji(),
        row_of=lambda f: {'id': 'language:' + f['key'], 'group': 'Japanese (Romanized)', 'index': 3},
    )
    (p,) = s.find('Genji alone')['places']
    assert p['why'] == 'holds' and p['other_row'] == {
        'id': 'language:' + K,
        'group': 'Japanese (Romanized)',
        'index': 3,
    }
    page = page_src()
    assert "part: (o, ad, go) => 'Part of \"' + esc(o) + '\", already ' + ladLink(ad, go) + '.'," in page
    assert '.lang-flag a { color: inherit; text-decoration: underline; }' in page

    def lum(h):
        h = h.lstrip('#')
        f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

    def cr(a, b):
        x, y = sorted((lum(a), lum(b)), reverse=True)
        return (x + 0.05) / (y + 0.05)

    assert '--warn: #9a4f0a;' in page and '--warn: #d98c3f;' in page
    assert all(cr('#9a4f0a', bg) >= 4.5 for bg in ('#ffffff', '#f7f7f5', '#fff4d6'))
    assert all(cr('#d98c3f', bg) >= 4.5 for bg in ('#1f1f1e', '#161615', '#3a3220'))


def test_round12_the_form_is_bold_in_contexts():
    """8: in each place's context and in the language rows' context lines (round 26: bold, in a pill)."""
    p = page_src()
    assert (
        'formPill(c[1], p.italic)' in p
        and 'boldIn(r.snippet, r.form, r.italic_first)' in p
        and "return m && m[2] ? esc(m[1]) + '<span class=\"' + c + '\">' + italicHtml(m[2], it) + '</span>' + esc(m[3])"
        in p
    )


# ------------------------------------------------------------------ round 12, item 12: the boxes and the draft
def wait_boxes(port, want=lambda b: True, n=200):
    from test_review_acrobat import call
    import time as _t

    for _ in range(n):
        b = json.loads(call(port, '/boxes')[1])
        if b['state'] == 'ready' and want(b):
            return b
        _t.sleep(0.1)
    raise AssertionError(b)


def test_dashed_boxes_follow_the_choices_and_the_draft_tags_added_forms(R, monkeypatch, tmp_path):
    """Before a draft, the dashed boxes follow the saved choices: a "Leave untagged" form loses its box, an added word
    form gets one; recomputed when the choices change. "Build a draft PDF" applies the added word form (a tagged Span),
    and the boxes then come from the draft's tags (solid)."""
    from test_review_acrobat import call, start, stop

    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        b = wait_boxes(port)
        assert b['source'] == 'input' and b['dashed'] and b['shown'] == {K: 1}  # the AI's "Genji"
        lid = next(
            it['id'] for it in core.load(str(R / 'review_items.json'))['items'] if it.get('kind') == core.LANG_KIND
        )
        pid = json.loads(call(port, '/lang-find', {'form': 'Tale of Genji'})[1])['places'][0]['id']
        body = {
            'reviewer': 'Kim',
            'decisions': {lid: {'status': 'rejected'}},
            'additions': [addition('Tale of Genji', [pid])],
            'saved_at': '2026-11-27T10:00:00Z',
        }
        assert call(port, '/keep', body)[0] == 200
        b = wait_boxes(port, lambda b: 'added|Tale of Genji' in b['shown'])
        assert b['shown'] == {'added|Tale of Genji': 1} and b['dashed']  # "Genji" left untagged: no box
        st, d, _ = call(
            port, '/draft', dict(body, decisions={lid: {'status': 'approved'}}, saved_at='2026-11-27T10:01:00Z')
        )
        assert st == 202
        import time as _t

        for _ in range(600):
            d = json.loads(call(port, '/draft')[1])
            if d['state'] in ('ready', 'failed'):
                break
            _t.sleep(0.2)
        assert d['state'] == 'ready', d
        st, pdfb, _ = call(port, '/draft.pdf')
        out = tmp_path / 'draft.pdf'
        out.write_bytes(pdfb)
        with pikepdf.open(str(out)) as dpdf:
            langs = sorted(
                str(o.Lang) for o in dpdf.objects if isinstance(o, pikepdf.Dictionary) and '/S' in o and '/Lang' in o
            )
        assert langs == ['ja-Latn', 'ja-Latn']  # "Genji" and the added title, tagged
        b = wait_boxes(port, lambda b: b['source'] == 'draft')
        assert not b['dashed'] and b['shown'] == {K: 1, 'added|Tale of Genji': 1} and b['flags'] == {}
    finally:
        stop(port, t)


# ------------------------------------------------------------------ round 14 (review 13, M1 and L1-L3; Patrick's items 1-7)
def test_boxes_are_kept_per_place_so_a_change_reads_no_page_again(tmp_path, monkeypatch):
    """M1: the input's boxes are kept per place (page, segments) for the PDF: a second call, after a change of choices,
    reads characters only for places never boxed before; a page link boxes only its pages."""
    from lib import langboxes as LB

    src = pdf(tmp_path)
    reads = []
    real = LB._chars
    monkeypatch.setattr(LB, '_chars', lambda path, pages: (reads.append(sorted(pages)), real(path, pages))[1])
    places = {K: {'form': 'Genji', 'lang': 'ja-Latn', 'rows': [(1, [(2, 32, 36)])]}}
    rc = {}
    a = LB.from_places(src, places, rects=rc)
    b = LB.from_places(
        src, {**places, 'added|kyū': {'form': 'kyū', 'lang': 'ja-Latn', 'rows': [(1, [(1, 12, 14)])]}}, rects=rc
    )
    c = LB.from_places(src, {K: dict(places[K], lang='zh-Latn')}, rects=rc)  # a language change: nothing read
    assert (
        reads == [[1], [1]]
        and a['pages'][1][0]['rects'] == b['pages'][1][0]['rects']
        and c['pages'][1][0]['lang'] == 'zh-Latn'
    )
    assert LB.from_places(src, places, rects=rc, pages={5})['pages'] == {}  # a page link far away: no box


def test_ranges_hold_up_to_the_setting():
    from review import acrobat as AC

    assert AC.ranges({5: 3000, 6: 900, 7: 200, 9: 4500, 12: 10}, 4000) == [
        [5, 6, 3900],
        [7, 7, 200],
        [9, 9, 4500],
        [12, 12, 10],
    ]
    assert AC.ranges({5: 10, 6: 20}, 4000) is None  # one range: no buttons
    assert AC.RANGE_BOXES == int(os.environ.get('ACROBAT_RANGE_BOXES') or 4000)


def test_a_range_copy_holds_only_its_pages(R, monkeypatch):
    """7: /acrobat {range} writes a copy with boxes on those pages only, as comments, opening at its first page."""
    from test_review_acrobat import call, start, stop
    from review import acrobat as AC

    monkeypatch.setattr(AC, 'RANGE_BOXES', 1)
    port, t, calls = start(R, monkeypatch, 'mac')
    try:
        b = wait_boxes(port)
        assert b['ranges'] is None  # one box: no ranges
        st, body, _ = call(port, '/acrobat', {'range': [1, 1]})
        assert st == 200 and json.loads(body)['page'] == 1
        path = [c[3] for c in calls.calls if c[0] == 'open'][-1]
        with pikepdf.open(path) as d:
            assert [str(a.Contents)[:10] for a in d.pages[0].obj.Annots] == ['Word form:']
        assert (
            call(port, '/acrobat', {'range': [0, 9]})[0] == 400
            and call(port, '/acrobat', {'range': [1, True]})[0] == 400
        )
    finally:
        stop(port, t)


def test_see_here_goes_to_an_unloaded_fold_and_to_an_added_row(tmp_path):
    """L1: langGoTo loads the fold's page that holds the row (index 60 at 25 a page: page 3), then focuses the row's
    decision; for an added row it focuses its first control ("Change Language")."""
    import test_dates

    page = page_src()
    a = page.index('async function langGoTo(go)')
    b = page.index('\n}\n', page.index('function langRowFirst(row)')) + 3
    code = (
        'function langAddedOpen() {}\n'
        + page[a:b]
        + r"""   // round 30: an added row's fold opens (a no-op here)
const calls = [], LANG_PAGE = 25, LANGS = {groups: [{group: 'Japanese (Romanized)'}]}, rows = {};
const btn = name => ({focus() { calls.push('focus ' + name); }, closest() { return null; }, disabled: false});
async function langGo(g, p) { calls.push('go ' + g + ' ' + p); rows['lang-language:x'] = {scrollIntoView() {}, querySelector(s) { return s.startsWith('.lang-btns') ? btn('Approve') : null; }, querySelectorAll() { return []; }}; }
rows['card-add:language_form:kyū'] = {scrollIntoView() {}, querySelector() { return null; }, querySelectorAll() { return [btn('Change Language')]; }};
const document = {getElementById: id => rows[id] || null};
(async () => {
  await langGoTo({group: 'Japanese (Romanized)', id: 'language:x', index: 60});
  await langGoTo({added: 'add:language_form:kyū'});
  (typeof print === "function" ? print : console.log)(JSON.stringify(calls));
})();"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == ['go Japanese (Romanized) 3', 'focus Approve', 'focus Change Language']


def test_round14_panel_items():
    p = page_src()
    assert (
        '<label for="langAddField">Word form or phrase, as printed in the PDF</label>' in p
    )  # 2 (Patrick's exception)
    assert '.lang-msg .msg-x { margin-left: auto; }' not in p  # 1: the × beside the text
    assert "if (open) e.target.setAttribute('aria-label', 'Hide Add a word form');" in p  # L2
    assert p.count('aria-label="See the row for ') == 2  # L3
    assert (
        '\'<option value="__custom">Custom tag</option></select>\'' in p
        and 'data-ladd="rowtaguse">Confirm</button>' in p
    )  # 6
    assert '<span class="lang-acts2"><button type="button" data-ladd="rowplaces"' in p  # 5: one line
    assert '--warn: #9a4f0a;' in p and '--warn: #d98c3f;' in p  # 4
    assert "Show PDF ' + esc(r[0])" in p and 'The full copy can be slow to open on a large book.' in p  # 7


# ------------------------------------------------------------------ round 16 (review 15)
def test_two_threads_box_pages_of_one_kept_dict_without_error(tmp_path):
    """M1: the whole-book worker and a page link use the same kept boxes; the server holds one lock per input around
    every use, so the dict is never filled by two threads at once. Here, many rounds of two threads under that lock."""
    import threading as th
    from lib import langboxes as LB

    src = langpdf.build(str(tmp_path / 'm.pdf'), RUNS * 4)
    places = {
        K: {'form': 'Genji', 'lang': 'ja-Latn', 'rows': [(1, [(2, 32, 36)])]},
        'k2': {'form': 'kyū', 'lang': 'ja-Latn', 'rows': [(1, [(5, 12, 14)])]},
    }
    errors = []
    for _ in range(20):
        rc, lk = {}, th.Lock()

        def work(pages):
            try:
                LB.from_places(src, places, rects=rc, pages=pages, lock=lk)
            except Exception as e:
                errors.append(repr(e))

        ts = [th.Thread(target=work, args=(None,)), th.Thread(target=work, args=({1},))]
        [t.start() for t in ts]
        [t.join() for t in ts]
    assert errors == []
    page = open(os.path.join(PIPE, 'review', 'server.py'), encoding='utf-8').read()
    assert (
        page.count('lock=lk)') == 1
        and re.search(r'with lk:.*\n +known = \{', page)
        and "st_ in ('preparing', 'failed')" in page
    )  # the page link passes it, the whole book's process gets a copy made under it; a failed book too


def test_a_page_link_is_answered_while_a_slow_first_build_runs(R, monkeypatch):
    """review 17 M1: the kept dict's lock is held only while the dict is read or written, not while the whole book's
    characters are read, so a page link during the first build is answered at once."""
    import threading as th
    from test_review_acrobat import call, stop
    import time
    from ports import serving

    go, waited, real = th.Event(), th.Event(), server.BX.apart

    def slow(*a):
        go.wait(60)  # the whole book's boxes (their process) wait; the page link's don't
        waited.set()
        return real(*a)

    monkeypatch.setattr(server.BX, 'apart', slow)
    from review import acrobat as AC
    from test_review_acrobat import Fake

    monkeypatch.setattr(AC, 'RUN', Fake({'open': ''}))
    monkeypatch.setattr(AC, 'platform', lambda: 'mac')
    monkeypatch.setattr(AC, 'POPEN', lambda *a, **k: None)
    t = serving(lambda port: server.serve(str(R), '2026-11-24', port, open_browser=False))
    port = t.port
    try:
        for _ in range(100):
            try:
                if call(port, '/boxes')[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        assert json.loads(call(port, '/boxes')[1])['state'] == 'preparing'
        st, _b, _ = call(port, '/acrobat', {'page': 1, 'form': K})
        assert st == 200 and not waited.is_set()  # answered while the build still waits
    finally:
        go.set()
        stop(port, t)


def test_a_failed_box_build_is_tried_again(R, monkeypatch):
    """L2: a basis that failed once is tried again after FAILED_RETRY seconds (0 here), not kept failed for the server's
    life. L1: one cached result of each kind (input, draft, result), older ones dropped."""
    from test_review_acrobat import call, start, stop

    real, n = server.BX.apart, {'k': 0}

    def flaky(*a, **k):
        n['k'] += 1
        if n['k'] == 1:
            raise RuntimeError('first build fails')
        return real(*a, **k)

    monkeypatch.setattr(server.BX, 'apart', flaky)
    monkeypatch.setattr(server, 'FAILED_RETRY', 0)
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        assert wait_boxes(port)['state'] == 'ready' and n['k'] >= 2  # failed, then built again
    finally:
        stop(port, t)
    src = open(os.path.join(PIPE, 'review', 'server.py'), encoding='utf-8').read()
    flat = ' '.join(src.split())  # whatever the line breaks
    assert "for k in [k for k in bx['cache'] if k[0] == key[0] and k != key]: del bx['cache'][k]" in flat


# ------------------------------------------------------------------ round 16: Quick View (Patrick; review 15 L3)
def _blue_box(path, page=0):
    """The bounding box of the blue box pixels PDFium draws on a page (annotations drawn too), at 2x."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(path)
    img = doc[page].render(scale=2, may_draw_forms=True).to_pil().convert('RGB')
    doc.close()
    w, h = img.size
    px = img.load()
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if b > 120 and r < 80 and 60 < g < 160:
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def _tree(pdf):
    """The tag tree by content (types and marked-content ids, children in order) and the ParentTree's entries as the
    types of the elements they name: object numbers change when a copy is saved."""

    def walk(e, depth=0):
        if isinstance(e, int):
            return ('mcid', int(e))
        if not isinstance(e, pikepdf.Dictionary) or depth > 50:
            return ('?',)
        k = e.get('/K')
        ks = list(k) if isinstance(k, pikepdf.Array) else ([] if k is None else [k])
        return (str(e.get('/S')), tuple(walk(x, depth + 1) for x in ks))

    st = pdf.Root.StructTreeRoot
    nums = list(st.ParentTree.Nums)
    pt = [
        (
            int(nums[i]),
            tuple(
                str(x.get('/S')) if isinstance(x, pikepdf.Dictionary) else None
                for x in (nums[i + 1] if isinstance(nums[i + 1], pikepdf.Array) else [nums[i + 1]])
            ),
        )
        for i in range(0, len(nums), 2)
    ]
    return walk(st), pt


def test_quick_view_draws_boxes_as_artifacts_with_no_comments(tmp_path):
    """The Quick View copy: no box comments; the boxes drawn in /Artifact marked content after the page's own content,
    which is wrapped in q ... Q; the tag tree and its ParentTree unchanged; a rotated page's boxes where the comments'
    boxes are (on its text)."""
    from lib import langboxes as LB

    src = pdf(tmp_path)
    with pikepdf.open(src, allow_overwriting_input=True) as d:
        d.pages[0].obj.Rotate = 90
        d.save(src)
    places = {K: {'form': 'Genji', 'lang': 'ja-Latn', 'rows': [(1, [(2, 32, 36)])]}}
    res = LB.from_places(src, places)
    q, c = str(tmp_path / 'quick.pdf'), str(tmp_path / 'comments.pdf')
    LB.write_drawn(src, q, res, 1, stem='book')
    LB.write_copy(src, c, res, 1, comment=lambda b, p: 'x')
    with pikepdf.open(src) as a, pikepdf.open(q) as b:
        assert '/Annots' not in b.pages[0].obj
        parts = (
            list(b.pages[0].obj.Contents)
            if isinstance(b.pages[0].obj.Contents, pikepdf.Array)
            else [b.pages[0].obj.Contents]
        )
        first, last = parts[0].read_bytes(), parts[-1].read_bytes()
        assert first.startswith(b'q\n') and first.rstrip().endswith(b'Q')
        assert (
            last.startswith(b'/Artifact BMC')
            and last.rstrip().endswith(b'EMC')
            and b're S' in last
            and b'[3 2] 0 d' in last
        )  # dashed: no tags yet
        assert _tree(a) == _tree(b)  # the tag tree and its ParentTree, by content
        assert 'Not for Release' in str(b.docinfo['/Title']) and '/ReviewCopy' in b.docinfo
    drawn, commented = _blue_box(q), _blue_box(c)
    assert drawn and commented and all(abs(x - y) <= 4 for x, y in zip(drawn, commented)), (drawn, commented)


def test_the_server_makes_a_quick_view_copy(R, monkeypatch):
    from test_review_acrobat import call, start, stop

    port, t, calls = start(R, monkeypatch, 'mac')
    try:
        st, body, _ = call(port, '/acrobat', {'quick': True})
        assert st == 200 and json.loads(body)['page'] == 1
        path = [c[3] for c in calls.calls if c[0] == 'open'][-1]
        with pikepdf.open(path) as d:
            assert '/Annots' not in d.pages[0].obj and 'Not for Release' in str(d.docinfo['/Title'])
    finally:
        stop(port, t)


def test_round16_page_items():
    p = page_src()
    assert 'data-lang="acrobat-quick"\' + busy + \'>Show all word forms in Acrobat (Quick View)</button>' in p
    assert (
        "Quick View draws boxes on the pages rather than adding comments, so word forms and languages aren\\'t visible on hover."
        in p
    )
    assert "function acroBusy() { return !!BOXES && BOXES.state === 'preparing'; }" in p
    a = p.index('function acroBlock()')
    blk = p[a : p.index('function rowLang(', a)]
    assert "if (b.getAttribute('aria-disabled') === 'true') return;" in p and ' disabled' not in blk.replace(
        'aria-disabled', ''
    )  # never disabled
    assert "var ACRO_PREP = 'Preparing the boxes…';" in p  # round 18: the line's rule is tested in node
    assert (
        '.lang-acro p.acro-line { margin: 8px 0; }' in p
        and '.acro-ranges { display: flex; flex-wrap: wrap; gap: 6px; margin: 0; }' in p
    )
    # the range buttons stay, greyed, while the boxes are prepared again after a change (/boxes sends no ranges then),
    # and "Preparing the boxes…" is said once, in the status line
    assert (
        "if (BOXES.state === 'preparing' && !(BOXES.ranges || []).length && prev && (prev.ranges || []).length) BOXES.ranges = prev.ranges;"
        in p
    )
    assert "if (b.state === 'preparing') return ACRO_COPY;" in p
    # after a saved choice the page asks for the boxes again, so the buttons grey while they are prepared again
    assert (
        "if (!OCR_ONLY && (LANGS.groups || []).length) boxesLoad('choice');" in p
        and 'if (s === 200 && !OCR_ONLY && LANGS.total)' not in p
    )  # inside the 200 branch (#199)
    assert "boxPoll = setTimeout(() => boxesLoad('poll'), 500);" in p


# ------------------------------------------------------------------ round 18 (review 17, Patrick)
TIMERS = r"""// macOS's jsc shell has setTimeout only: clearTimeout and setInterval made from it (node has its own)
if (typeof clearTimeout === 'undefined') {
  const st = setTimeout, dead = new Set(); let n = 0;
  globalThis.setTimeout = (f, ms) => { const i = ++n; st(() => { if (!dead.has(i)) f(); }, ms || 0); return i; };
  globalThis.clearTimeout = i => { if (i) dead.add(i); };
}
if (typeof setInterval === 'undefined') {
  globalThis.setInterval = (f, ms) => { const h = {on: true}; const tick = () => { if (!h.on) return; f(); setTimeout(tick, ms); }; setTimeout(tick, ms); return h; };
  globalThis.clearInterval = h => { if (h) h.on = false; };
}
"""


def _boxes_js(tmp_path, scenario):
    """Runs the page's boxesLoad, boxesFetch and acroSetBusy in node with a stand-in /boxes and status line."""
    p = page_src()
    a = p.index('function acroBusy()')
    b = p.index('function rowLang(r)')
    c = p.index('// review 17 M2: one /boxes request')
    d = p.index('async function acroOpen(page, form, all, range, quick)')
    code = (
        'var BOXES = null, boxPoll = null;\n'
        + p[a:b]
        + p[c:d]
        + r"""
const t0 = Date.now(), log = [], btns = [0, 1].map(() => ({attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; }}));
const status = {textContent: ''};
const document = {getElementById: id => id === 'langAcroStatus' ? status : null, querySelectorAll: () => btns};
const langRows = {}, langRedrawRow = () => {}, acroHelp = () => '', acroRanges = () => '';
let inFlight = 0, maxInFlight = 0, calls = 0, prepUntil = 0, delay = 50;
async function fetch(u) {
  calls++; inFlight++; maxInFlight = Math.max(maxInFlight, inFlight);
  await new Promise(r => setTimeout(r, delay)); inFlight--;
  const state = Date.now() - t0 < prepUntil ? 'preparing' : 'ready';
  return {status: 200, json: async () => ({state, ranges: []})};
}
let last = null;
const watch = () => { const s = (btns[0].attrs['aria-disabled'] ? 'G' : '-') + '|' + status.textContent; if (s !== last) { log.push([Date.now() - t0, s]); last = s; } };
const iv = setInterval(watch, 20);
const done = () => { clearInterval(iv); (typeof print === 'function' ? print : console.log)(JSON.stringify({log, maxInFlight, calls, text: status.textContent})); };
"""
        + scenario
    )
    import test_dates

    cmd = test_dates.js_file_cmd(TIMERS + code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_a_short_rebuild_after_a_choice_greys_without_the_line(tmp_path):
    """Patrick, round 18: after a choice the buttons grey, but "Preparing the boxes…" shows only if the rebuild is still
    preparing after about a second, so a short rebuild doesn't move the page."""
    r = _boxes_js(tmp_path, "prepUntil = 400; boxesLoad('choice'); setTimeout(done, 1800);")
    assert any(s == 'G|' for _t, s in r['log']) and all('Preparing' not in s for _t, s in r['log']), r
    assert r['log'][-1][1] == '-|'


def test_a_long_rebuild_after_a_choice_shows_the_line_after_a_second(tmp_path):
    """…and a long one shows it after a second, replacing what the status line held (review 17 L1)."""
    r = _boxes_js(
        tmp_path,
        "status.textContent = 'The review copy could not be made.'; prepUntil = 2500; boxesLoad('choice'); setTimeout(done, 3200);",
    )
    first_line = min(t for t, s in r['log'] if s == 'G|Preparing the boxes…')
    assert 950 <= first_line <= 1400, r
    assert any(
        s == 'G|The review copy could not be made.' for _t, s in r['log']
    )  # greyed, the earlier message kept for the first second
    assert r['text'] == '' and r['log'][-1][1] == '-|'


def test_opening_the_page_shows_the_line_at_once(tmp_path):
    r = _boxes_js(tmp_path, 'prepUntil = 1500; boxesLoad(); setTimeout(done, 2200);')
    assert min(t for t, s in r['log'] if s == 'G|Preparing the boxes…') < 300, r


def test_one_boxes_request_at_a_time(tmp_path):
    """review 17 M2: three saves while a slow /boxes request is on its way make one request at a time, and one more after
    it, not a chain each."""
    r = _boxes_js(
        tmp_path,
        "delay = 300; prepUntil = 2000; boxesLoad(); setTimeout(() => { boxesLoad('choice'); boxesLoad('choice'); boxesLoad('choice'); }, 100); setTimeout(done, 2900);",
    )
    assert r['maxInFlight'] == 1, r
    assert r['calls'] <= 7, r  # about 2.6 s / (0.3 s + 0.5 s) ≈ 4 requests, a chain each would be many more


def _save_js(tmp_path, status, body, langs, ocr=False, folds=None):
    """Runs the page's saveNow in node with a stand-in /keep answer (#199): returns the alert, the status line and how many times boxesLoad ran.
    langs: the word forms that require a decision; folds: the folds of the section, one when it has such forms."""
    p = page_src()
    a = p.index('let saveTimer = null, saving = false, dirty = false, saveFailed = false;')
    b = p.index('// Leaving the page while a change')
    code = (
        r"""const els = {saveAlert: {textContent: ''}, saveState: {textContent: ''}};
const document = {getElementById: id => els[id]};
const DATA = {mode: """
        + json.dumps('ocr' if ocr else 'review')
        + r"""}, OCR_ONLY = DATA.mode === 'ocr', LANGS = {total: """
        + str(langs)
        + ', groups: '
        + json.dumps([{'group': 'x'}] * (bool(langs) if folds is None else folds))
        + r""", names: []};
const state = {saved_at: 'x'}; let finished = false, boxes = 0;
const post = async () => ["""
        + json.dumps(status)
        + ', '
        + json.dumps(body)
        + r"""];
const gotCheck = () => {}, refreshMoves = () => {}, ocrLive = () => {}, OCR = null, boxesLoad = () => { boxes++; };
"""
        + p[a:b]
        + r"""
saveNow().then(() => (typeof print === 'function' ? print : console.log)(JSON.stringify({alert: els.saveAlert.textContent, state: els.saveState.textContent, boxes})));
"""
    )
    import test_dates

    cmd = test_dates.js_file_cmd(TIMERS + code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_a_saved_change_shows_no_alert_with_or_without_languages(tmp_path):
    """#199: a 200 answer is quiet and says "All changes saved" on a run with no language section too; boxesLoad runs only with languages."""
    r = _save_js(tmp_path, 200, {}, 0)
    assert r == {'alert': '', 'state': 'All changes saved', 'boxes': 0}, r
    r = _save_js(tmp_path, 200, {}, 3)
    assert r == {'alert': '', 'state': 'All changes saved', 'boxes': 1}, r
    r = _save_js(
        tmp_path, 200, {}, 0, folds=1
    )  # #227: only the fold "Described as Pidgin but Left Untagged", which counts nothing as left
    assert r == {'alert': '', 'state': 'All changes saved', 'boxes': 1}, r


def test_a_save_during_finish_is_quiet_and_a_refused_save_says_why(tmp_path):
    r = _save_js(tmp_path, 409, {}, 3)
    assert r['alert'] == '' and r['boxes'] == 0, r
    r = _save_js(tmp_path, 500, {'error': 'x'}, 0)
    assert 'x' in r['alert'] and r['state'] == 'Not saved', r


def test_round18_page_items():
    p = page_src()
    assert 'Opened in Acrobat' not in p  # Patrick, round 18
    assert (
        "if (!OCR_ONLY && (LANGS.groups || []).length) boxesLoad('choice');" in p
        and 'if (s === 200 && !OCR_ONLY && LANGS.total)' not in p
    )  # inside the 200 branch (#199)


def test_quick_view_closes_marked_content_a_page_leaves_open(tmp_path):
    """review 17 L2: a page whose content ends inside a BDC gets its EMC before the wrap's Q, so the boxes' artifact is at
    depth 0, outside the page's tagged content."""
    from lib import langboxes as LB

    src = pdf(tmp_path)
    with pikepdf.open(src, allow_overwriting_input=True) as d:
        pg = d.pages[0]
        pg.contents_coalesce()
        body = pg.obj.Contents.read_bytes()
        i = body.rindex(b'EMC')
        pg.obj.Contents = d.make_stream(body[:i] + body[i + 3 :])
        d.save(src)  # the last EMC dropped
    res = LB.from_places(src, {K: {'form': 'Genji', 'lang': 'ja-Latn', 'rows': [(1, [(2, 32, 36)])]}})
    q = str(tmp_path / 'quick.pdf')
    LB.write_drawn(src, q, res, 1, stem='book')
    with pikepdf.open(q) as d:
        depth, at_artifact = 0, None
        for ops, op in pikepdf.parse_content_stream(d.pages[0]):
            op = str(op)
            if op == 'BMC' and str(ops[0]) == '/Artifact':
                at_artifact = depth
            if op in ('BMC', 'BDC'):
                depth += 1
            elif op == 'EMC':
                depth -= 1
        assert at_artifact == 0 and depth == 0


# ------------------------------------------------------------------ round 18: a word form that varies, decided place by place
def lp_varies():
    """ "kyū" twice in the second run (characters 12-14 and 24-26), answered "varies" by the AI: left untagged, for a person."""
    lp = lp_with_genji()
    lp['forms'].append(
        {
            'key': 'marks|kyū',
            'form': 'kyū',
            'group': 'marks',
            'class': ['marks'],
            'lang': None,
            'confidence': 'low',
            'why': 'varies',
            'evidence': 'a name in one place',
            'tag': False,
            'person': True,
            'places': 2,
        }
    )
    lp['parts'] += [[1, 1, 12, 14, 1], [1, 1, 24, 26, 1]]
    return lp


def test_langreq_expand_tags_only_the_picked_places():
    from lib import langreq

    lp = lp_varies()
    f = lp['forms'][1]
    f.update(tag=True, lang='ja-Latn', picked=['1:1.24-26'])
    assert [(p['first'], p['form']) for p in langreq.expand(lp) if p['form'] == 'kyū'] == [(24, 'kyū')]
    f.pop('picked')
    assert len([p for p in langreq.expand(lp) if p['form'] == 'kyū']) == 2  # no choice of places: all, as before


def test_a_varying_form_is_tagged_at_the_ticked_places_only(tmp_path, monkeypatch):
    """Patrick, round 18: the row lists its places with their context, nothing ticked; the language applies to the ticked
    places only; recorded per place; apply.py tags only those and verify checks them."""
    from test_review_acrobat import call, start

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = pdf(tmp_path)
    R = tmp_path / 'run'
    R.mkdir()
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    core.save(
        str(R / 'workorder.ai.json'),
        {'schema': 'workorder/0.1', 'source': {'sha256': sha}, 'language_parts': lp_varies()},
    )
    core.prepare(str(R), str(src))
    items = core.load(str(R / 'review_items.json'))['items']
    vid = next(it['id'] for it in items if it.get('kind') == core.LANG_KIND and it['label'] == 'kyū')
    gid = next(it['id'] for it in items if it.get('kind') == core.LANG_KIND and it['label'] == 'Genji')
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/lang-places?id=' + urllib.parse.quote(vid))
        v = json.loads(b)
        assert (
            st == 200 and [p['id'] for p in v['places']] == ['1:1.12-14', '1:1.24-26'] and v['line'] == core.VARIES_LINE
        )
        assert (
            v['places'][1]['context'][1] == 'kyū' and 'works' in v['places'][1]['context'][2]
        )  # the "Add a word form" context
        st, b, _ = call(port, '/lang-places?id=' + urllib.parse.quote(gid))  # round 21: any row's "Places" fold
        assert st == 200 and [p['id'] for p in json.loads(b)['places']] == ['1:2.32-36'] and 'line' not in json.loads(b)
        st, b, _ = call(
            port,
            '/finish',
            {
                'reviewer': 'Kim',
                'decisions': {
                    gid: {'status': 'approved'},
                    vid: {'status': 'changed', 'value': 'ja-Latn', 'places': ['1:1.24-26', 'not:a.place']},
                },
                'additions': [],
                'accept_unreviewed': True,
                'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later', 'title_kept': 'later'},
            },
        )
        assert st == 200 and json.loads(b).get('finished'), b
    finally:
        t.join(15)
    wo = core.load(str(R / 'workorder.json'))
    f = next(x for x in wo['language_parts']['forms'] if x['form'] == 'kyū')
    assert f['tag'] and f['lang'] == 'ja-Latn' and f['picked'] == ['1:1.24-26']  # an id not of its places is dropped
    out = tmp_path / 'o.pdf'
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo))
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src, str(p), str(out)],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), src, str(out)],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    log, ver = json.load(open(str(out) + '.log.json')), json.load(open(str(out) + '.verify.json'))
    spans = [s_ for s_ in log['language_parts']['spans'] if s_.get('text') == 'kyū']
    assert len(spans) == 1 and ver['language']['spans_written'] == 2, log[
        'language_parts'
    ]  # one "kyū" of two, and "Genji"
    assert ver['language']['all_match'], ver['language']


def test_no_place_ticked_leaves_a_varying_form_untagged():
    lp = lp_varies()
    ai = {'language_parts': lp}
    it = {
        'id': 'language:marks|kyū',
        'kind': core.LANG_KIND,
        'key': 'language_parts',
        'loc': ['language_parts', 'forms', 1],
        'context': {},
    }
    wo = core.apply_decisions(ai, [it], {it['id']: {'status': 'changed', 'value': 'ja-Latn', 'places': []}})
    f = wo['language_parts']['forms'][1]
    assert not f['tag'] and f['decided'] == 'untagged' and 'picked' not in f


def test_round18_varies_page_items():
    p = page_src()
    assert (
        'The AI was unsure: this word form is a name in some places and a word in others. Select the places to tag.'
        in p
    )
    assert (
        "fetch('/lang-places?id=' + encodeURIComponent(r.id))" in p
        and 'else if (VTICK[id] || VARIES[id]) d.places = [...langVTicked(id)]; return; }' in p
    )
    assert (
        "'Tagged at ' + fmtN(langTickedN(r, d.places)) + ' of ' + fmtN(langPtag(r))" in p
    )  # review 25: places a tag can reach and "if (st === 'rejected') delete d.places;" in p


# ------------------------------------------------------------------ round 21: every row's "Places (N)" fold
def lp_kyu_tagged():
    """ "kyū" twice, tagged Japanese (romanized) by the AI: an ordinary row (not "varies"), all its places ticked by default."""
    lp = lp_varies()
    f = lp['forms'][1]
    f.update(lang='ja-Latn', confidence='high', why='language', tag=True, person=False)
    return lp


KYU = {
    'id': 'language:marks|kyū',
    'kind': core.LANG_KIND,
    'key': 'language_parts',
    'loc': ['language_parts', 'forms', 1],
    'context': {},
}


def _kyu(decision, lp=None):
    return core.apply_decisions({'language_parts': lp or lp_kyu_tagged()}, [KYU], {KYU['id']: decision})[
        'language_parts'
    ]['forms'][1]


def test_an_unticked_place_of_an_ordinary_row_is_left_untagged():
    """Patrick, round 21: unticking a place in "Places" leaves it untagged, approved (the AI's language) or changed; with all
    ticked nothing is recorded (nothing changes from today); with none ticked the form is left untagged; ids not of the
    form's own places are dropped; "Leave untagged" ignores the ticks."""
    f = _kyu({'status': 'approved', 'places': ['1:1.24-26']})
    assert f['tag'] and f['lang'] == 'ja-Latn' and f['decided'] == 'tagged' and f['picked'] == ['1:1.24-26']
    f = _kyu({'status': 'changed', 'value': 'ain', 'places': ['1:1.12-14', 'not:a.place']})
    assert f['tag'] and f['lang'] == 'ain' and f['decided'] == 'changed' and f['picked'] == ['1:1.12-14']
    for d in (
        {'status': 'approved'},
        {'status': 'approved', 'places': ['1:1.24-26', '1:1.12-14']},
    ):  # all ticked: as before
        f = _kyu(d)
        assert f['tag'] and 'picked' not in f and f['decided'] == 'tagged'
    f = _kyu({'status': 'approved', 'places': []})
    assert not f['tag'] and f['decided'] == 'untagged' and 'picked' not in f
    f = _kyu({'status': 'rejected', 'places': ['1:1.24-26']})
    assert not f['tag'] and f['decided'] == 'untagged' and 'picked' not in f


def test_the_pdfs_own_tag_and_an_untagged_ai_row_ignore_the_ticks():
    """Round 21: a row the PDF already tags has no fold (its places would mean removing a tag place by place: not built), so a
    `places` sent for it changes nothing; an AI row left untagged and approved ("Leave untagged") stays untagged."""
    lp = lp_kyu_tagged()
    lp['forms'][1].update(current='ja-Latn', tag=False, lang=None)
    f = _kyu({'status': 'approved', 'places': ['1:1.24-26']}, lp)
    assert f['decided'] == 'kept' and 'picked' not in f
    lp = lp_kyu_tagged()
    lp['forms'][1].update(tag=False, lang=None, why='name')
    f = _kyu({'status': 'approved', 'places': ['1:1.24-26']}, lp)
    assert not f['tag'] and f['decided'] == 'untagged' and 'picked' not in f


def test_a_broken_word_stays_whole_in_an_ordinary_rows_fold():
    lp = lp_kyu_tagged()
    lp['parts'] = [p for p in lp['parts'] if p[-1] != 1] + [[1, 1, 12, 13, 1], [1, 2, 0, 0, 1], [1, 1, 24, 26, 1]]
    f = _kyu({'status': 'approved', 'places': ['1:1.12-13;1:2.0-0']}, lp)
    assert f['picked'] == ['1:1.12-13', '1:2.0-0']


def test_an_ordinary_row_is_tagged_at_the_ticked_places_only(tmp_path, monkeypatch):
    """Round 21 end to end: the server lists an ordinary row's places (no "varies" line), "Finish review" records the ticks,
    apply.py tags only the ticked place, verify checks it, and the boxes follow it."""
    from test_review_acrobat import call, start

    monkeypatch.setenv('REVIEW_DRYRUN', 'off')
    monkeypatch.setenv('VERAPDF', 'off')
    src = pdf(tmp_path)
    R = tmp_path / 'run'
    R.mkdir()
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    core.save(
        str(R / 'workorder.ai.json'),
        {'schema': 'workorder/0.1', 'source': {'sha256': sha}, 'language_parts': lp_kyu_tagged()},
    )
    core.prepare(str(R), str(src))
    items = core.load(str(R / 'review_items.json'))['items']
    kid = next(it['id'] for it in items if it.get('kind') == core.LANG_KIND and it['label'] == 'kyū')
    gid = next(it['id'] for it in items if it.get('kind') == core.LANG_KIND and it['label'] == 'Genji')
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/lang-places?id=' + urllib.parse.quote(kid))
        v = json.loads(b)
        assert st == 200 and [p['id'] for p in v['places']] == ['1:1.12-14', '1:1.24-26'] and 'line' not in v
        st, b, _ = call(
            port,
            '/finish',
            {
                'reviewer': 'Kim',
                'decisions': {gid: {'status': 'approved'}, kid: {'status': 'approved', 'places': ['1:1.24-26']}},
                'additions': [],
                'accept_unreviewed': True,
                'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later', 'title_kept': 'later'},
            },
        )
        assert st == 200 and json.loads(b).get('finished'), b
    finally:
        t.join(15)
    wo = core.load(str(R / 'workorder.json'))
    f = next(x for x in wo['language_parts']['forms'] if x['form'] == 'kyū')
    assert f['tag'] and f['lang'] == 'ja-Latn' and f['picked'] == ['1:1.24-26']
    out = tmp_path / 'o.pdf'
    p = tmp_path / 'wo.json'
    p.write_text(json.dumps(wo))
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), src, str(p), str(out)],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    subprocess.run(
        [sys.executable, os.path.join(PIPE, 'verify.py'), src, str(out)],
        check=True,
        capture_output=True,
        cwd=PIPE,
        env=dict(os.environ, VERAPDF='off'),
    )
    log, ver = json.load(open(str(out) + '.log.json')), json.load(open(str(out) + '.verify.json'))
    spans = [s_ for s_ in log['language_parts']['spans'] if s_.get('text') == 'kyū']
    assert len(spans) == 1 and ver['language']['spans_written'] == 2, log[
        'language_parts'
    ]  # one "kyū" of two, and "Genji"
    assert ver['language']['all_match'], ver['language']
    from lib import langreq

    assert [(x['first'], x['form']) for x in langreq.expand(wo['language_parts']) if x['form'] == 'kyū'] == [
        (24, 'kyū')
    ]  # boxes and draft read this


def test_round21_places_fold_page_items():
    p = page_src()
    assert (
        "<summary>Places (' + langPlacesN(r) + ')</summary>'" in p
        and 'langPFoldHtml(r) + langUntagNote(r) + acroFlag(r)' in p
    )  # round 40, review 25: the note between them
    assert 'function langPFold(r) { return !langVaries(r) && !r.current && (r.places || 0) > 0; }' in p
    assert 'if (all.every(x => t.has(x))) { delete d.places; return; }' in p  # all ticked: nothing recorded
    assert (
        "return 'Left untagged (no place selected)';" in p
        and "(d.status === 'changed' ? 'Tagged at ' : 'Approved at ')" in p
    )
    assert 'if (!d.open || !d.dataset.group) return;' in p  # a nested fold never loads a language
    assert (
        "if (d.status === 'rejected' || r.current || !(r.ai || r.suggest || d.status === 'changed')) { delete d.places; return; }"
        in p
    )  # review 21 N2


def test_a_broken_words_halves_are_one_entry_ticked_together():
    """Review 19 L2: a varying form placed per half (a word broken at a line end, #140) is one entry in the list, its id
    both rows' ids joined by ";", so a tick takes both halves; the decision's id gives the form both rows."""
    lp = lp_varies()
    lp['parts'] = [p for p in lp['parts'] if p[-1] != 1] + [
        [1, 1, 12, 13, 1],
        [1, 2, 0, 0, 1],
        [1, 1, 24, 26, 1],
    ]  # "ky-" / "ū", then a whole one
    lp['forms'][1]['places'] = 3

    class S:
        labels = {}

        def occurrences(self, form):
            return {
                'state': 'found',
                'places': [
                    {
                        'id': '1:1.12-13;1:2.0-0',
                        'rows': [[1, 1, 12, 13], [1, 2, 0, 0]],
                        'context': ['old;', 'kyū', 'works'],
                        'label': None,
                    },
                    {'id': '1:1.24-26', 'rows': [[1, 1, 24, 26]], 'context': ['is', 'kyū', 'works'], 'label': None},
                ],
            }

    it = {
        'id': 'language:marks|kyū',
        'kind': core.LANG_KIND,
        'key': 'language_parts',
        'loc': ['language_parts', 'forms', 1],
        'context': {'why': 'varies'},
    }
    v = core.varies_places(lp, it, S())
    assert [p['id'] for p in v['places']] == ['1:1.12-13;1:2.0-0', '1:1.24-26'] and v['places'][0]['context'][
        1
    ] == 'kyū'
    wo = core.apply_decisions(
        {'language_parts': lp},
        [it],
        {it['id']: {'status': 'changed', 'value': 'ja-Latn', 'places': ['1:1.12-13;1:2.0-0']}},
    )
    assert wo['language_parts']['forms'][1]['picked'] == ['1:1.12-13', '1:2.0-0']  # both halves, never one


def test_the_search_reads_with_pdfium_only_under_the_servers_lock(tmp_path):
    """Final round (a crash, exit 133, on bikol: the first search opened the PDF with pdfium while the page images were
    rendering): the search's pdfium read waits for the lock the server's page images hold."""
    import time

    src = pdf(tmp_path)
    s = addform.Search(src, lp_with_genji())
    lk = threading.Lock()
    s.pdfium_lock = lk
    done = []
    with lk:
        t = threading.Thread(target=lambda: done.append(s.find('Tale of Genji')['state']))
        t.start()
        time.sleep(0.5)
        assert not done  # held: the search waits
    t.join(30)
    assert done == ['found']
    server_src = open(os.path.join(PIPE, 'review', 'server.py'), encoding='utf-8').read()
    assert "form_search[ 's' ].pdfium_lock = render_lock" in ' '.join(server_src.split())


def test_the_check_keeps_a_person_s_places_and_refuses_a_broken_list():
    """Round 21: `picked` (round 18's varying forms, round 21's Places fold) is a known key, so the review page never says
    the choice is left out; a value that is not a list of place ids is dropped and the form left untagged (never tagged
    at every place by mistake)."""
    from lib import workorder_check

    lp = lp_kyu_tagged()
    lp['forms'][1]['picked'] = ['1:1.24-26']
    dropped = workorder_check.check_language_parts({'language_parts': lp}, 1)
    assert (
        not [d for d in dropped if 'picked' in str(d.get('why'))]
        and lp['forms'][1]['picked'] == ['1:1.24-26']
        and lp['forms'][1]['tag']
    )
    lp = lp_kyu_tagged()
    lp['forms'][1]['picked'] = '1:1.24-26'
    dropped = workorder_check.check_language_parts({'language_parts': lp}, 1)
    assert [d['why'] for d in dropped if d.get('item') == 'kyū'] == ['picked not a list of places']
    assert 'picked' not in lp['forms'][1] and not lp['forms'][1]['tag']


# ------------------------------------------------------------------ round 22: review 21's L1 and L3
def test_a_current_varies_row_changed_with_places_changes_the_language_everywhere():
    """Review 21 L1: a row the PDF already tags, answered "varies" by the AI, changed with `places` posted by hand: the
    publisher's tag is changed per word form only, so the language changes at every place and no `picked` is written."""
    lp = lp_varies()
    lp['forms'][1].update(current='ja')
    wo = core.apply_decisions(
        {'language_parts': lp}, [KYU], {KYU['id']: {'status': 'changed', 'value': 'ja-Latn', 'places': ['1:1.24-26']}}
    )
    f = wo['language_parts']['forms'][1]
    assert f['tag'] and f['lang'] == 'ja-Latn' and f['decided'] == 'changed' and 'picked' not in f
    from lib import langreq

    assert len([p for p in langreq.expand(wo['language_parts']) if p['form'] == 'kyū']) == 2  # both places


def test_the_check_keeps_only_a_forms_own_places_in_picked():
    """Review 21 L3: a hand-edited or replayed `picked` keeps only ids among the form's own rows (a dropped entry when any
    go); an empty list, or one naming none of them, leaves the form untagged with no `picked`."""
    from lib import workorder_check

    lp = lp_kyu_tagged()
    lp['forms'][1]['picked'] = ['1:1.24-26', '9:9.0-1']
    dropped = workorder_check.check_language_parts({'language_parts': lp}, 1)
    assert [d['why'] for d in dropped if d.get('item') == 'kyū'] == ["picked names 1 place(s) not among the form's own"]
    assert lp['forms'][1]['picked'] == ['1:1.24-26'] and lp['forms'][1]['tag']
    for bad in ([], ['9:9.0-1'], ['1:2.32-36']):  # none, a foreign id, another form's place
        lp = lp_kyu_tagged()
        lp['forms'][1]['picked'] = list(bad)
        workorder_check.check_language_parts({'language_parts': lp}, 1)
        assert not lp['forms'][1]['tag'] and 'picked' not in lp['forms'][1], bad


# ------------------------------------------------------------------ round 22, item 10: the places preload
def two_pages(tmp_path):
    return langpdf.build_across_pages(
        str(tmp_path / 'two.pdf'),
        ['Moxibustion and Engishiki works', 'more words'],
        ['nothing of the kind here', 'and so on'],
        [('1', 0)],
        [0, 1],
    )


def test_lazy_pages_read_each_page_when_first_used_as_pages_reads_it(tmp_path):
    """plpages.Lazy gives the same characters as plpages.Pages (with `pg`), a page read only when used, and closes its
    handle once every page is read."""
    from lib import plumb_fix, plpages  # noqa: F401

    src = two_pages(tmp_path)
    full, lazy = plpages.Pages(src), plpages.Lazy(src)
    assert len(lazy.pages) == 2 and lazy.missing() == [1, 2]
    assert lazy.pages[1].chars == full.pages[1].chars and lazy.missing() == [1]
    assert (
        lazy.pages[0].width == full.pages[0].width and lazy.pages[0].vis == full.pages[0].vis and lazy.missing() == []
    )
    assert lazy._pl is None and lazy.pages[0].chars[0]['pg'] == 1


def test_the_preload_reads_everything_and_a_search_after_it_gives_the_same_answer(tmp_path):
    src = two_pages(tmp_path)
    s = addform.Search(src, {})
    assert s.preload() is not None
    assert s._PL.missing() == [] and s._texts and None not in s._texts and s._pdf is not None and s._pdoc is None
    assert s.find('Engishiki') == addform.Search(src, {}).find('Engishiki')


def test_the_preload_waits_while_the_foreground_works_and_a_search_reads_only_what_it_needs(tmp_path):
    """Round 22 (Patrick): page images, Acrobat boxes and searches come first: while the server's gate counts work under way,
    the preload reads nothing; a search then reads only the pages its word is on (here page 1, not page 2); once the gate
    is idle the preload reads the rest. Closing the search stops a waiting preload."""
    import time, sys

    sys.path.insert(0, os.path.join(PIPE, 'review'))
    from review import server

    src = two_pages(tmp_path)
    s = addform.Search(src, {})
    fg = server.Foreground()
    s.fg = fg
    out = []
    with fg:
        t = threading.Thread(target=lambda: out.append(s.preload()))
        t.start()
        time.sleep(0.5)
        assert s._texts is None and not out  # waiting: nothing read
        with fg:
            r = s.find('Engishiki')  # nested, as a request inside the gate
        assert r['state'] == 'found' and r['total'] == 1 and s._PL.missing() == [2]  # the search read page 1 only
        assert not out
    t.join(30)
    assert out and out[0] is not None and s._PL.missing() == []
    s2 = addform.Search(src, {})
    s2.fg = fg
    out2 = []
    with fg:
        t = threading.Thread(target=lambda: out2.append(s2.preload()))
        t.start()
        time.sleep(0.3)
        s2.close()
    t.join(30)
    assert out2 == [None]  # stopped, before reading


def test_the_server_starts_the_preload_and_holds_the_gate_for_its_work():
    src = open(os.path.join(PIPE, 'review', 'server.py'), encoding='utf-8').read()
    flat = ' '.join(src.split())  # whatever the line breaks
    assert "form_search['s'].fg = fg" in src and "try: preload['seconds'] = ( word_search().preload() )" in flat
    assert 'with fg: self.get()' in flat and 'with fg: self.post()' in flat and 'with fg: _boxes_work(src, key)' in flat
    down = src[src.index('def close_down(') :]
    assert (
        down.index('jobs.close()')
        < down.index('stop_preload()')
        < down.index('jobs.join(CLOSE_WAIT)')
        < down.index('shutil.rmtree(draft_dir')
    )
    for end in src.split('close_gate()  ')[-2:]:  # after Ctrl+C, and after Finish
        assert (
            end.index('srv.shutdown()\n')
            < end.index('srv.server_close()')
            < end.index('close_down()')
            < end.index('page_text.close()')
        )
    from review import server

    fg = server.Foreground()
    with fg:
        with fg:
            assert fg.n == 2
    assert fg.n == 0
    fg.wait_idle()
    assert (
        server.SWITCH == 0.0005
        and 'was = sys.getswitchinterval() sys.setswitchinterval(SWITCH)' in flat
        and 'finally: sys.setswitchinterval(was)' in flat
    )


def test_round22_page_items():
    """Round 22 (Patrick): the "varies" list is a fold "Places (N, varies)", open by default, kept as the person left it;
    the "×" of "Add a word form"'s messages in the page's grey, a little smaller, its target still 28 x 28 px; every list of
    places shows 10 words of context on each side."""
    p = page_src()
    assert (
        "'<details class=\"lang-pfold\" data-pv=\"' + esc(r.id) + '\"' + (PVOPEN.has(r.id) ? ' open' : '') + '><summary>Places (' + langPlacesN(r) + ', varies)</summary>'"
        in p
    )
    assert (
        'if (d.dataset.pv) { if (d.open) { PVOPEN.add(d.dataset.pv); syncPlaceExpand(d); } else PVOPEN.delete(d.dataset.pv); return; }'
        in p
    )
    assert (
        '\'<fieldset class="lang-vplaces lang-plist"><legend>Places of "\' + esc(r.form) + \'"</legend>' in p
    )  # the legend unchanged
    assert (
        '.lang-msg .msg-x { color: var(--muted); font-size: 15px; }' in p
        and '.npad-bar button, .msg-x { min-width: 28px; min-height: 28px;' in p
    )
    assert addform.CONTEXT == 10
    assert (
        '#languages details.lang-pfold { margin: 8px 0 2px; }' in p
    )  # item 5: 8px above, 2px + the row's 6px gap below
    assert (
        'select[data-lang=change], select[data-ladd=rowlang], #langAddLang, select[data-act=langpick] { appearance: none; -webkit-appearance: none; padding: 6.125px 24px 6.125px 10px; line-height: 1.3;'
        in p
    )
    assert (
        'background: var(--field) var(--arrow) no-repeat right 3px center / 14px 14px; }' in p
        and p.count('--arrow: url(') == 3
    )  # item 6: light, and dark by the computer's setting and by "Dark mode"
    assert (
        '@media (forced-colors: active) { select[data-lang=change], select[data-ladd=rowlang], #langAddLang, select[data-act=langpick] { appearance: auto;'
        in p
    )


def test_closing_the_search_between_two_text_pages_closes_pdfiums_document_under_the_lock(tmp_path):
    """Round 22 (advisor): a server stopping mid-preload leaves no pdfium document to the garbage collector (closed in
    whatever thread runs, beside a page image: the exit-133 crash the lock is for); close() closes it under the lock."""
    import time
    from review import server

    src = two_pages(tmp_path)
    s = addform.Search(src, {})
    fg = server.Foreground()
    s.fg = fg
    calls = {'n': 0}
    real = s._pause

    def pause():  # the gate goes busy after the first page is read
        calls['n'] += 1
        if calls['n'] == 2:
            fg.__enter__()
        real()

    s._pause = pause
    out = []
    t = threading.Thread(target=lambda: out.append(s.preload()))
    t.start()
    time.sleep(0.5)
    assert s._pdoc is not None and s._texts[0] is not None and s._texts[1] is None  # stopped between pages
    s.close()
    assert s._pdoc is None
    fg.__exit__(None, None, None)
    t.join(30)
    assert out == [None]
    with pytest.raises(RuntimeError):
        s._text_pages()  # never half a book's text after close


# ------------------------------------------------------------------ round 24: review 23's L2 and N5
def test_a_close_at_any_step_of_the_preload_leaves_no_handle_open(tmp_path):
    """Review 23 L2: close() can fall between any two steps of the preload (after a pause, before the tag tree or the
    characters' handle is opened); every later step refuses, so neither pikepdf nor pdfplumber is left open."""
    src = two_pages(tmp_path)
    for k in range(1, 9):
        s = addform.Search(src, {})
        real = s._pause
        n = {'c': 0}

        def pause(s=s, real=real, n=n, k=k):
            real()
            n['c'] += 1
            if n['c'] == k:
                s.close()  # closed just after this pause returned

        s._pause = pause
        out = s.preload()
        if out is None:
            assert s._pdf is None and (s._PL is None or s._PL._pl is None) and s._pdoc is None, k
            with pytest.raises(RuntimeError):
                s._pages()
            with pytest.raises(RuntimeError):
                with s._pk:
                    s._tree()
        else:
            s.close()  # k past the last pause: the preload finished


def test_a_closed_search_ends_the_preloads_wait_at_once(tmp_path):
    """Review 23 L2: a close while the boxes hold the gate ends the waiting preload at once (no wait for the boxes)."""
    import time
    from review import server

    s = addform.Search(two_pages(tmp_path), {})
    fg = server.Foreground()
    s.fg = fg
    out = []
    with fg:
        t = threading.Thread(target=lambda: out.append(s.preload()))
        t.start()
        time.sleep(0.3)
        s.close()
        t.join(2)
        assert not t.is_alive() and out == [None]  # ended while the gate is still held


def test_the_check_drops_picked_on_a_tag_the_pdf_already_has():
    """Review 23 N5: a hand-edited `picked` on a form with `current` (the publisher's tag) is dropped with a note, so the
    language changes at every place, never at some only."""
    from lib import workorder_check

    lp = lp_kyu_tagged()
    lp['forms'][1].update(current='ja', picked=['1:1.24-26'])
    dropped = workorder_check.check_language_parts({'language_parts': lp}, 1)
    assert [d['why'] for d in dropped if d.get('item') == 'kyū'] == [
        'picked on a tag the PDF already has: the language changes at every place'
    ]
    assert 'picked' not in lp['forms'][1] and lp['forms'][1]['tag']


# ------------------------------------------------------------------ round 24 (Patrick): items 6 and 8
def lp_name3():
    """ "kyū" three times, left untagged by the AI as a name: its places start unticked on the page (item 8)."""
    lp = lp_varies()
    f = lp['forms'][1]
    f.update(why='name', confidence='high', lang=None, tag=False, person=False, places=3)
    lp['parts'] = [p for p in lp['parts'] if p[-1] != 1] + [[1, 1, 12, 14, 1], [1, 1, 24, 26, 1], [1, 3, 0, 2, 1]]
    return lp


def test_a_name_row_is_tagged_only_where_the_reviewer_ticks():
    """Item 8: a row the AI left untagged starts with no place ticked. A language chosen with none ticked records nothing
    on the page, so the form stays untagged; after "Select all" the page sends no `places` (every place, no `picked`);
    with two ticked, `picked` holds those two."""
    wo = core.apply_decisions({'language_parts': lp_name3()}, [KYU], {})  # nothing recorded
    f = wo['language_parts']['forms'][1]
    assert not f['tag'] and 'picked' not in f
    f = _kyu({'status': 'changed', 'value': 'ja-Latn'}, lp_name3())  # "Select all", then a language
    assert f['tag'] and f['lang'] == 'ja-Latn' and 'picked' not in f
    from lib import langreq

    assert (
        len(
            [
                p
                for p in langreq.expand(
                    {'version': 2, 'forms': [lp_name3()['forms'][0], f], 'parts': lp_name3()['parts']}
                )
                if p['form'] == 'kyū'
            ]
        )
        == 3
    )
    f = _kyu({'status': 'changed', 'value': 'ja-Latn', 'places': ['1:1.12-14', '1:3.0-2']}, lp_name3())  # two ticked
    assert f['tag'] and f['picked'] == ['1:1.12-14', '1:3.0-2']
    f = _kyu({'status': 'approved', 'places': ['1:1.12-14']}, lp_name3())  # "Leave untagged", any ticks
    assert not f['tag'] and f['decided'] == 'untagged' and 'picked' not in f


def test_round24_page_items():
    p = page_src()
    assert 'function langUnticked(r) { return !r.current && !r.suggest && (langVaries(r) || !r.ai); }' in p
    assert 'const LANG_TICK_FIRST = \'Select the places to tag first, or "Select all".\';' in p
    assert '\'<span class="lang-meta lang-tickmsg" role="status"></span>\'' in p
    assert 'if (langNeedsTicks(id)) { sel.value = langOwnNow(id); return; }' in p  # focus stays on the list
    assert 'if (langNeedsTicks(id)) { if (stay()) f.focus(); return; }' in p  # "Custom tag" too
    assert (
        '\'<div class="lang-bar"><button type="button" data-lang="vall">Select all</button> <button type="button" data-lang="vnone">Clear all</button> \''
        in p
    )
    assert (
        'row.querySelectorAll(\'input[data-lang="vplace"]\').forEach(cb => { cb.checked = on; if (on) t.add(cb.value); else t.delete(cb.value); });'
        in p
    )
    assert 'langTicked(row, r);\n}, true);' in p  # as ticks one by one
    assert (
        'padding: 6.125px 24px 6.125px 10px; line-height: 1.3;' in p
        and '.lang-acts select.lang-vsel { width: 16.5em; }' in p
    )  # review 23 L1
    assert '#languages fieldset > legend + .lang-bar, .lang-pscroll > .lang-bar { margin: 0 0 6px; }' in p  # item 7
    assert '.lang-pscroll { margin-top: calc(1px - 0.725em); padding: 0 8px 4px 0;' in p
    assert (
        "langBox.querySelectorAll('details[open][data-group]')" in p
        and "langBox.querySelectorAll('details[data-group]').forEach(" in p
    )  # one open fold never opens all


# ------------------------------------------------------------------ round 26 (Patrick): context counting
def test_context_counts_words_not_numbers_and_stops_at_25_pieces():
    """Item 4: 10 words on each side are 10 pieces with a letter (any script); numbers and punctuation between them are
    shown as printed but not counted; at most 25 pieces on each side, so an index line of page numbers doesn't run on."""
    s = addform.Search.__new__(addform.Search)
    line = 'the court physicians of the regent wrote Chūyūki, Kashō 1 (1106 ), 9 /21, DNK 6:210. On onmyōji and 陰陽師 too'.split()
    i = line.index('onmyōji')
    before, form, after = s._context({'5': line}, 5, [{'w0': i, 'w1': i}])
    assert form == 'onmyōji' and after == 'and 陰陽師 too'
    assert before == 'court physicians of the regent wrote Chūyūki, Kashō 1 (1106 ), 9 /21, DNK 6:210. On'
    assert (
        sum(1 for x in before.split() if addform.is_word(x)) == 10
        and addform.is_word('陰陽師')
        and not addform.is_word('6:210.')
    )
    index = ['Kōshin'] + [f'{n},' for n in range(1, 80)] + ['see', 'also']
    b, f, a = s._context({'7': index}, 7, [{'w0': 0, 'w1': 0}])
    assert b == '' and f == 'Kōshin' and a.split() == [f'{n},' for n in range(1, 26)]  # 25 pieces, no word reached


def test_round26_page_items():
    """Items 1, 2, 3 and 5: the loading line midway; "Add a word form"'s list a 28em scrolling box; every language list
    with the drawn arrow; the word form in a pill (punctuation outside, a row's [brackets] replaced only round the form)."""
    p = page_src()
    assert (
        '.lang-pscroll > p.lang-loading { margin: 11.375px 0 5.5px; } .lang-pscroll:has(> p.lang-loading)::before { display: none; }'
        in p
        and '\'<p class="lang-meta lang-loading">Loading the places…</p>\'' in p
    )  # round 28
    assert '#langAddResult .lang-pscroll { max-height: calc(28em - 0.725em - 3px); }' in p
    assert (
        'select[data-lang=change], select[data-ladd=rowlang], #langAddLang, select[data-act=langpick] { appearance: none;'
        in p
    )
    assert '.form-pill { color: var(--ink); background: var(--pill-bg); border: 1px solid var(--pill-line);' in p
    assert (
        'box-decoration-break: clone;' in p and '--pill-bg: var(--line); --pill-line: var(--edge);' in p
    )  # both follow the theme
    assert 'for (const m of t.matchAll(/\\[([^\\[\\]]+)\\]/g)) if (fk && pillKey(m[1]) === fk)' in p


# ------------------------------------------------------------------ round 28 (Patrick): apostrophes ignored
def test_the_search_ignores_apostrophes_but_not_the_okina(tmp_path):
    """Item 6: ' ’ ‘ and ʼ are dropped when matching (the key, the page filter, the places), so "Ton'ishō", "Tonishō" and
    "Ton’ishō" all find "Ton’ishō", recorded as printed; "Tonisho" (no macron: marks count in matching) gets "Found with
    different letters: Ton’ishō". The ʻokina is a letter: "pau" doesn't find "paʻu"."""
    src = langpdf.build(
        str(tmp_path / 'apos.pdf'),
        [
            {'font': 'F2', 'text': 'Notes of Ton’ishō and the Ton’ishō end'},
            {'font': 'F2', 'text': 'She wore a paʻu skirt'},
        ],
    )
    s = addform.Search(src, {})
    for typed in ('Ton’ishō', "Ton'ishō", 'Tonishō', 'Ton‘ishō'):
        r = s.find(typed)
        assert r['state'] == 'found' and r['total'] == 2 and r['form'] == 'Ton’ishō', (typed, r)
    r = s.find('Tonisho')
    assert r['state'] == 'not_found' and r['variants'] == ['Ton’ishō']
    assert s.find('paʻu')['state'] == 'found'
    r = s.find('pau')
    assert r['state'] == 'not_found' and r['variants'] == []
    assert addform.key("Ton'ishō") == addform.key('Ton’ishō') != addform.key('Tonisho') and addform.key(
        'paʻu'
    ) != addform.key('pau')
    s2 = addform.Search(
        src,
        {
            'version': 2,
            'forms': [{'key': 'marks|Ton’ishō', 'form': 'Ton’ishō', 'tag': True, 'lang': 'ja-Latn'}],
            'parts': [],
        },
    )
    assert s2.find("Ton'ishō")['state'] == 'listed'  # the row of the same form, any apostrophe
    assert (
        "const normKey = t => String(t || '').normalize('NFC').toLowerCase().replace(/[\\s'\\u2019\\u2018\\u02bc]+/g, '');"
        in page_src()
    )


def test_round28_page_items():
    """Items 1–5: the closed fold's summary centred; the pill not bold; the loading line centred to the lines as seen; a place
    list scrolls inside its box from the top line's inner edge (its legend on the line, over the list); the language lists
    as tall as the buttons beside them."""
    p = page_src()
    assert '#languages details.lang-pfold > summary { padding: 4px 0 5px; }' in p  # round 30: 1px lower
    assert (
        '.form-pill { color: var(--ink); background: var(--pill-bg);' in p
        and 'font-weight: 700' not in p[p.index('.form-pill {') : p.index('.form-pill {') + 200]
    )
    assert '#languages fieldset.lang-plist { padding: 0 0 0 8px; max-height: none; overflow: visible; }' in p
    assert '#languages fieldset.lang-plist > legend { position: relative; z-index: 2; background: var(--panel); }' in p
    assert p.count('class="lang-pscroll"') == 4  # the folds, the "varies" fold, "Add a word form", "Change places"
    assert 'padding: 6.125px 24px 6.125px 10px; line-height: 1.3;' in p


# ------------------------------------------------------------------ round 30 (Patrick): italics as printed
def italic_pdf(tmp_path):
    """ "Genji" once in Helvetica-Oblique (italic) and once in Helvetica; "Kanji" only in italics."""
    return langpdf.build(
        str(tmp_path / 'ital.pdf'),
        [
            {'font': 'F6', 'text': 'the Genji here'},
            {'font': 'F1', 'text': 'and Genji there'},
            {'font': 'F6', 'text': 'only Kanji italic'},
        ],
    )


def lp_italic():
    f = lambda k: {
        'key': k,
        'form': k.split('|')[1],
        'group': 'unknown',
        'class': ['unknown'],
        'lang': 'ja-Latn',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': 2 if 'Genji' in k else 1,
    }
    return {
        'version': 2,
        'forms': [f('unknown|Genji'), f('unknown|Kanji')],
        'parts': [[1, 0, 4, 8, 0], [1, 1, 4, 8, 0], [1, 2, 5, 9, 1]],
    }


def test_italics_as_printed_per_place_and_per_form(tmp_path):
    """Item 3: a form italic at some places and roman at others: each place says so (the lists' pills follow it), the title
    stays upright (not every place italic), the context line follows the first place; a form italic everywhere: the title
    italic. "Add a word form" on the same PDF: the italic occurrence and the roman one apart. One rule: the finder's."""
    from lib import langcands

    src, lp = italic_pdf(tmp_path), lp_italic()
    s = addform.Search(src, lp)
    assert core.form_italics(lp, 'unknown|Genji', s) == {'all': False, 'first': True}
    assert core.form_italics(lp, 'unknown|Kanji', s) == {'all': True, 'first': True}
    assert [p['italic'] for p in addform.Search(src, {}).find('Genji')['places']] == [True, False]  # "Add a word form"
    it = {
        'id': 'language:unknown|Genji',
        'kind': core.LANG_KIND,
        'key': 'language_parts',
        'loc': ['language_parts', 'forms', 0],
        'context': {},
    }
    assert [p.get('italic') for p in core.varies_places(lp, it, s)['places']] == [True, False]  # a row's "Places" fold
    assert (
        langcands.italic_font('ABCDEF+Garamond-Italic')
        and langcands.italic_font('Helvetica-Oblique')
        and not langcands.italic_font('Helvetica')
    )
    items = [
        {
            'id': 'language:' + k,
            'kind': core.LANG_KIND,
            'label': k.split('|')[1],
            'ai': 'ja-Latn',
            'context': {'form_key': k, 'group': 'Japanese (Romanized)'},
        }
        for k in ('unknown|Genji', 'unknown|Kanji')
    ]
    g = core.lang_group(items[0])
    rows = core.language_rows(items, g, italic_of=lambda k: core.form_italics(lp, k, s))['rows']
    assert [(r['form'], r.get('italic_all', False), r.get('italic_first', False)) for r in rows] == [
        ('Genji', False, True),
        ('Kanji', True, True),
    ]


def test_round30_page_items():
    p = page_src()
    assert (
        "const c = 'form-pill' + (it === true ? ' it' : '');" in p
        and 'formPill(c[1], p.italic)' in p
        and 'boldIn(r.snippet, r.form, r.italic_first)' in p
    )
    assert (
        "'<div class=\"lang-left\"><div class=\"lang-form' + (r.italic_all === true ? ' it' : '') + '\" lang=\"'" in p
    )
    assert '.form-pill.it, .lang-form.it { font-style: italic; }' in p
    assert '#languages details.lang-pfold > summary { padding: 4px 0 5px; }' in p  # item 1
    assert (
        "'<details id=\"langAddedFold\"' + (ADDED_OPEN ? ' open' : '') + '><summary>' + esc(tc('Added by a person')) + ': '"
        in p
    )  # item 2
    assert "if (d.id === 'langAddedFold') { ADDED_OPEN = d.open; return; }" in p and 'ADDED_OPEN = true;' in p
    assert 'if (go.added) { langAddedOpen();' in p
    assert (
        ".lang-pscroll::before { content: ''; display: block; position: sticky; top: 0; height: calc(0.725em + 5px);"
        in p
    )  # scrolled places hidden under the legend
    srv = open(os.path.join(PIPE, 'review', 'server.py'), encoding='utf-8').read()
    assert (
        "if ( path == '/lang-italics' and not ocr_only ):" in ' '.join(srv.split())
        and 'async function langItalics(group, seq)' in p
        and 'langItalics(group, seq);' in p
    )


def test_round38_side_list_runs_flush():
    """The side list's box (and so its scrollbar) runs from the header's line to the window's bottom: top var(--top),
    max-height 100vh - var(--top), main's 16px padding cancelled; its text keeps 8px above and 16px below as padding.
    --top is the header's unrounded height. The narrow drawer resets the margin."""
    p = page_src()
    assert (
        'nav { flex: 0 0 232px; padding: 8px 12px 16px 0; margin-top: -16px; scrollbar-gutter: stable; position: sticky; '
        'top: var(--top, 0px); align-self: flex-start; max-height: calc(100vh - var(--top, 0px)); overflow: auto;'
    ) in p
    assert (
        'position: sticky; top: calc(var(--top, 0px) + 8px)' not in p
        and 'max-height: calc(100vh - var(--top, 0px) - 24px)' not in p
    )
    assert 'nav { position: fixed; top: 0; bottom: 0; left: 0; margin-top: 0; align-self: stretch;' in p
    assert (
        "'sticky' ? header : document.querySelector('.navbar')).getBoundingClientRect().height + 'px');" in p
        and "'sticky' ? header.offsetHeight : 0" not in p
    )


def test_round38_gaps_around_added_by_a_person():
    """The gaps above and below "Added by a Person" (and from the button to the first fold when there is none) are the
    language folds' own gap, one custom property, not a number of their own."""
    p = page_src()
    assert '#languages { --lang-fold-gap: 10px; }' in p
    assert 'margin: 0 0 var(--lang-fold-gap); padding: 6px 12px; }' in p  # the folds
    assert (
        '.lang-addblock { margin: .6em 0 var(--lang-fold-gap); }' in p
        and '.lang-addblock { margin: .6em 0 1em; }' not in p
    )
    assert '#languages #langAddedFold { margin-top: var(--lang-fold-gap); }' in p
    assert 'margin: 0 0 10px; padding: 6px 12px; }' not in p


def test_round36_page_items():
    """A: the "i" 1px closer to the last button and 2px closer to the count, centred with them; B: the "varies" fold starts
    closed; C: "Loading the places…" 2px lower than round 28's."""
    p = page_src()
    assert '.lang-iwrap { position: relative; display: inline-flex; align-self: center; margin: 0 -4px 0 -1px; }' in p
    assert 'const PVOPEN = new Set();' in p and 'PVSHUT' not in p
    assert '.lang-pscroll > p.lang-loading { margin: 11.375px 0 5.5px; }' in p
    assert (
        "el.textContent.replace(/ · [Ll]anguages: .*$/, '') + ' · Languages: ' + fmtN(n) + ' of ' + fmtN(LANGS.total) + ' decided'"
        in p
    )  # D


def test_mixed_italic_word_forms_backend_and_js(tmp_path):
    """Mixed-italic multi-word forms: italic+upright, upright+italic, italic+upright+italic render each italic run in
    <em> in the snippet pill (and in the row title when every place shares the same pattern), falling back cleanly when
    places differ or text doesn't align."""
    import test_dates

    src = langpdf.build(
        str(tmp_path / 'mix.pdf'),
        [
            {'font': 'F6', 'text': 'koan '},
            {'font': 'F1', 'text': 'practice here'},
            {'font': 'F6', 'text': 'Koan '},
            {'font': 'F1', 'text': 'practice again'},
            {'font': 'F1', 'text': 'law '},
            {'font': 'F6', 'text': 'facto'},
            {'font': 'F1', 'text': 'law facto plain'},
            {'font': 'F6', 'text': 'foo '},
            {'font': 'F1', 'text': 'bar '},
            {'font': 'F6', 'text': 'baz'},
        ],
    )
    f = lambda k, form, n: {
        'key': k,
        'form': form,
        'group': 'unknown',
        'class': ['unknown'],
        'lang': 'ja-Latn',
        'confidence': 'high',
        'why': 'language',
        'tag': True,
        'places': n,
    }
    lp = {
        'version': 3,
        'forms': [
            f('unknown|koan practice', 'koan practice', 2),
            f('unknown|law facto', 'law facto', 2),
            f('unknown|foo bar baz', 'foo bar baz', 1),
        ],
        'parts': [
            [1, [[0, 0, 3], [1, 0, 7]], 0],
            [1, [[2, 0, 3], [3, 0, 7]], 0],
            [1, [[4, 0, 2], [5, 0, 4]], 1],
            [1, 6, 0, 8, 1],
            [1, [[7, 0, 2], [8, 0, 2], [9, 0, 2]], 2],
        ],
    }
    s = addform.Search(src, lp)
    assert core.form_italics(lp, 'unknown|koan practice', s) == {
        'all': [['koan', True], ['practice', False]],
        'first': [['koan', True], ['practice', False]],
    }
    assert core.form_italics(lp, 'unknown|law facto', s) == {'all': False, 'first': [['law', False], ['facto', True]]}
    assert core.form_italics(lp, 'unknown|foo bar baz', s) == {
        'all': [['foo', True], ['bar', False], ['baz', True]],
        'first': [['foo', True], ['bar', False], ['baz', True]],
    }
    items = [
        {
            'id': 'language:' + x['key'],
            'kind': core.LANG_KIND,
            'label': x['form'],
            'ai': 'ja-Latn',
            'context': {'form_key': x['key'], 'group': 'Japanese (Romanized)'},
        }
        for x in lp['forms']
    ]
    rows = core.language_rows(items, core.lang_group(items[0]), italic_of=lambda k: core.form_italics(lp, k, s))['rows']
    assert rows[0]['italic_all'] == [['koan', True], ['practice', False]] and rows[0]['italic_first'] == [
        ['koan', True],
        ['practice', False],
    ]
    assert 'italic_all' not in rows[1] and rows[1]['italic_first'] == [['law', False], ['facto', True]]
    assert rows[2]['italic_all'] == [['foo', True], ['bar', False], ['baz', True]]
    # addform.find also surfaces mixed patterns on multi-word occurrences
    found = addform.Search(src, {}).find('koan practice')['places']
    assert [p['italic'] for p in found] == [
        [['koan', True], ['practice', False]],
        [['koan', True], ['practice', False]],
    ]

    p = page_src()
    a = p.index('function formPill(')
    b = p.index('\n// Round 18', a)
    esc_a = p.index('const esc = ')
    esc_b = p.index('\n', esc_a) + 1
    code = (
        p[esc_a:esc_b]
        + p[a:b]
        + """
const out = [
  italicHtml('Koan practice', [['koan', true], ['practice', false]]),
  italicHtml('law facto', [['law', false], ['facto', true]]),
  italicHtml('foo bar baz', [['foo', true], ['bar', false], ['baz', true]]),
  italicHtml('de facto law', [['defacto', true], ['law', false]]),
  italicHtml('ko- an practice', [['koan', true], ['practice', false]]),
  italicHtml('mismatch text', [['koan', true], ['practice', false]]),
  formPill('(Koan practice,', [['koan', true], ['practice', false]]),
  formPill('Kanji', true),
  boldIn('the [foo bar baz] here', 'foo bar baz', [['foo', true], ['bar', false], ['baz', true]]),
];
(typeof print === "function" ? print : console.log)(JSON.stringify(out));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [
        '<em>Koan</em> practice',
        'law <em>facto</em>',
        '<em>foo</em> bar <em>baz</em>',
        '<em>de facto</em> law',
        '<em>ko- an</em> practice',
        'mismatch text',
        '(<span class="form-pill"><em>Koan</em> practice</span>,',
        '<span class="form-pill it">Kanji</span>',
        'the <span class="form-pill"><em>foo</em> bar <em>baz</em></span> here',
    ]


def test_added_word_form_total_places_and_scrollable_change_places(tmp_path):
    """Added by a Person shows '<Language> · <code> · <N> of <total> places' when total is stored (falling back to
    '<N> places' on older drafts), and 'Change places' uses the same .lang-plist + .lang-pscroll scrolling box."""
    import test_dates

    p = page_src()
    esc_a = p.index('const esc = ')
    esc_b = p.index('\n', esc_a) + 1
    code = (
        p[esc_a:esc_b]
        + 'const fmtN = x => Number(x || 0).toLocaleString("en-US");\n'
        + 'const langCode = v => v ? " <span class=\\"lang-code\\">· " + esc(v) + "</span>" : "";\n'
        + 'const langNameOf = c => ({en: "English", ja: "Japanese"})[c] || c;\n'
        + 'const langOpts = () => ""; const langCantLine = () => ""; const langUntagNote = () => "";\n'
        + 'const langAddedFold = r => r; const tc = x => x; const aid = a => a.target;\n'
        + 'const pdfPage = (n) => "PDF " + n; const ctxHtml = x => esc(x.text); const placeWhy = () => "";\n'
        + 'const DATA = {word_forms_addable: true}, LANGS = {added_more: {older: {total: 7}}}, finished = false;\n'
        + 'const state = {additions: [\n'
        + '  {kind: "language_form", target: "foo", value: {lang: "en", count: 2, total: 15}},\n'
        + '  {kind: "language_form", target: "bar", value: {lang: "en", count: 1, total: 1}},\n'
        + '  {kind: "language_form", target: "older", value: {lang: "ja", count: 3}},\n'
        + '  {kind: "language_form", target: "old", value: {lang: "ja", count: 3}},\n'
        + ']};\n'
        + 'const langAdds = () => state.additions;\n'
    )
    a1 = p.index('function langAddBlock(')
    b1 = p.index('function langOpts(', a1)
    a2 = p.index('function langRowPlacesHtml(')
    b2 = p.index('function langAddRestore(', a2)
    code += (
        p[a1:b1]
        + p[a2:b2]
        + """
const blk = langAddBlock();
const chg = langRowPlacesHtml(state.additions[0], {places: [{id: '1:0.0-2', page: 1, text: 'foo', ok: true}], more: 0});
(typeof print === "function" ? print : console.log)(JSON.stringify({blk, chg}));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert 'English <span class="lang-code">· en</span> · 2 of 15 places' in out['blk']
    assert 'English <span class="lang-code">· en</span> · 1 of 1 place' in out['blk']
    assert 'Japanese <span class="lang-code">· ja</span> · 3 of 7 places' in out['blk']
    assert 'Japanese <span class="lang-code">· ja</span> · 3 places' in out['blk']
    assert (
        '<fieldset class="lang-plist"><legend>Places of "foo"</legend><div class="lang-pscroll"><div class="lang-bar">'
        in out['chg']
    )
    assert '</div></fieldset>' in out['chg']


def test_added_totals_fills_older_additions_lazily_without_mutating_base():
    """UI Fix 3 + review 02 L2: core.added_totals() skips search factory when no older addition lacks total, copies
    nested dicts from base_more without mutation, excludes target from others, and fills total via addform.Search."""
    from review import core

    called = []

    def factory_fail():
        called.append(True)
        raise AssertionError('search should not be instantiated when every addition already has total')

    base = {'foo': {'joined': 1, 'part': []}}
    saved_ok = {
        'additions': [{'kind': 'language_form', 'target': 'foo', 'value': {'lang': 'ja', 'count': 2, 'total': 5}}]
    }
    out = core.added_totals(saved_ok, [], factory_fail, base)
    assert out == {'foo': {'joined': 1, 'part': []}} and out['foo'] is not base['foo'] and not called

    # Older addition lacking total: factory called lazily, base_more untouched, target excluded from others
    class FakeSearch:
        def __init__(self):
            self.calls = []

        def find(self, form):
            self.calls.append(form)
            if form == 'older':
                return {
                    'state': 'found',
                    'form': 'older',
                    'total': 4,
                    'ok': 4,
                    'places': [
                        {'id': f'1:0.{i}-{i}', 'page': 1, 'ok': True, 'rows': [(1, [(0, i, i)])]} for i in range(4)
                    ],
                }
            if form == 'other':
                return {
                    'state': 'found',
                    'form': 'other',
                    'total': 1,
                    'ok': 1,
                    'places': [{'id': '1:0.0-0', 'page': 1, 'ok': True, 'rows': [(1, [(0, 0, 0)])]}],
                }
            return {'state': 'not_found', 'form': form}

    fs = FakeSearch()
    saved_old = {
        'additions': [
            {
                'kind': 'language_form',
                'target': 'older',
                'value': {'lang': 'ja', 'count': 2, 'places': ['1:0.1-1', '1:0.2-2']},
            },
            {
                'kind': 'language_form',
                'target': 'other',
                'value': {'lang': 'fr', 'count': 1, 'total': 1, 'places': ['1:0.0-0']},
            },
        ]
    }
    base2 = {'older': {'joined': 0, 'part': []}}
    out2 = core.added_totals(saved_old, [], lambda: fs, base2)
    # 4 places of 'older', minus 1 taken by 'other' at 1:0.0-0 -> 3 taggable places
    assert out2['older']['total'] == 3 and 'total' not in base2['older']
    assert 'other' not in out2 and fs.calls == ['older', 'other']


def test_place_lists_show_all_toggle_and_overflow_behavior(tmp_path):
    """UI Fix 4 + review 02 M3 & L3: "Show all" / "Show less" appears beside "Clear all" in all four .lang-pscroll lists
    only when overflowing, resets sticky ::before to static when expanded, hides the empty .lang-bar when none=true and
    short, and restores PEXP expanded state directly on fold redraw."""
    import test_dates

    p = page_src()
    assert (
        '.lang-pscroll[data-expanded="1"], #langAddResult .lang-pscroll[data-expanded="1"] { max-height: none; overflow-y: visible; }'
        in p
    )
    assert '.lang-pscroll[data-expanded="1"]::before { position: static; }' in p  # review 02 M3
    esc_a = p.index('const esc = ')
    esc_b = p.index('\n', esc_a) + 1
    a1 = p.index('const PEXP = ')
    b1 = p.index('async function langVariesLoad(', a1)
    a2 = p.index('function langRowPlacesHtml(')
    b2 = p.index('function langAddRestore(', a2)
    a3 = p.index('function langAddResultHtml(')
    b3 = p.index('const LADD_AI = ', a3)
    code = (
        p[esc_a:esc_b]
        + 'const fmtN = x => Number(x || 0).toLocaleString("en-US");\n'
        + 'const langPFold = () => true; const langVaries = () => true; const langPlacesN = () => 12;\n'
        + 'const PFOPEN = new Set(["r1"]); const VARIES = {r1: {places: [{id: "1:0.0-1", page: 1, context: "a"}]}, r2: {places: [{id: "1:0.0-1", page: 1, context: "a"}]}};\n'
        + 'const langTicks = () => new Set(); const langVariesLoad = () => {}; const untagWhy = () => "";\n'
        + 'const pdfPage = n => "PDF " + n; const ctxHtml = x => esc(x.context || x.text || ""); const placeWhy = () => "";\n'
        + 'const nameLeft = () => false; const LANGS = {names: []}; const langNameOf = c => c; const LADD = {picked: null, lang: null};\n'
        + p[a1:b1]
        + p[a2:b2]
        + p[a3:b3]
        + """
const row1 = {id: "r1", form: "foo"};
const row2 = {id: "r2", form: "bar"};
PEXP.add("r1");
const pfExpanded = langPFoldHtml(row1);
const pvCollapsed = langVariesHtml(row2, {});
const chg = langRowPlacesHtml({target: "foo", value: {places: []}}, {places: [{id: "1:0.0-1", page: 1, text: "foo", ok: true}], more: 0});
const addOk = langAddResultHtml({form: "foo", total: 1, ok: 1, more: 0, places: [{id: "1:0.0-1", page: 1, text: "foo", ok: true}]});
const addNone = langAddResultHtml({form: "foo", total: 1, ok: 0, more: 0, places: [{id: "1:0.0-1", page: 1, text: "foo", ok: false}]});
// Simulate syncPlaceExpand on short, overflowing, expanded, and none-only boxes
function makeBox(scrollH, clientH, expanded, barOnly) {
  const attrs = {"aria-expanded": expanded ? "true" : "false"};
  const bar = barOnly ? {hidden: !expanded} : null;
  const btn = {
    hidden: !expanded,
    textContent: expanded ? "Show less" : "Show all",
    setAttribute(k, v) { attrs[k] = v; },
    getAttribute(k) { return attrs[k]; },
    closest(sel) { return sel === ".lang-bar[data-pbar-only]" ? bar : null; }
  };
  const box = {
    dataset: expanded ? {expanded: "1"} : {},
    scrollHeight: scrollH,
    clientHeight: clientH,
    matches(sel) { return sel === ".lang-pscroll"; },
    querySelector(sel) { return sel === "button[data-pexpand]" ? btn : null; }
  };
  return {box, btn, bar, attrs};
}
const shortB = makeBox(120, 120, false, false); syncPlaceExpand(shortB.box);
const overB = makeBox(400, 180, false, false); syncPlaceExpand(overB.box);
const expB = makeBox(400, 400, true, false); syncPlaceExpand(expB.box);
const noneShort = makeBox(100, 100, false, true); syncPlaceExpand(noneShort.box);
const noneOver = makeBox(400, 180, false, true); syncPlaceExpand(noneOver.box);
(typeof print === "function" ? print : console.log)(JSON.stringify({
  pfExpanded, pvCollapsed, chg, addOk, addNone,
  shortHidden: shortB.btn.hidden,
  overHidden: overB.btn.hidden, overText: overB.btn.textContent, overAria: overB.attrs["aria-expanded"],
  expHidden: expB.btn.hidden, expText: expB.btn.textContent, expAria: expB.attrs["aria-expanded"],
  noneShortBarHidden: noneShort.bar.hidden, noneOverBarHidden: noneOver.bar.hidden,
}));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    # L3: PEXP restores data-expanded="1", visible "Show less", and aria-expanded="true" directly in fold template
    assert '<div class="lang-pscroll" data-expanded="1" id="lv-r1">' in out['pfExpanded']
    assert (
        'Clear all</button> <button type="button" data-pexpand aria-expanded="true">Show less</button></div>'
        in out['pfExpanded']
    )
    assert '<div class="lang-pscroll" id="lv-r2">' in out['pvCollapsed']
    assert (
        'Clear all</button> <button type="button" data-pexpand aria-expanded="false" hidden>Show all</button></div>'
        in out['pvCollapsed']
    )
    assert (
        'Clear all</button> <button type="button" data-pexpand aria-expanded="false" hidden>Show all</button></div>'
        in out['chg']
    )
    assert (
        'Clear all</button> <button type="button" data-pexpand aria-expanded="false" hidden>Show all</button></div>'
        in out['addOk']
    )
    assert (
        '<div class="lang-bar" data-pbar-only hidden><button type="button" data-pexpand aria-expanded="false" hidden>Show all</button></div>'
        in out['addNone']
    )
    assert (
        out['shortHidden'] is True
        and out['overHidden'] is False
        and out['overText'] == 'Show all'
        and out['overAria'] == 'false'
    )
    assert out['expHidden'] is False and out['expText'] == 'Show less' and out['expAria'] == 'true'
    assert out['noneShortBarHidden'] is True and out['noneOverBarHidden'] is False


def test_change_places_updates_row_status_live_and_restores_on_close(tmp_path):
    """Live '<N> of <total> places' in 'Added by a Person' -> 'Change places': ticking/unticking or Select all / Clear
    all updates .lang-status immediately, and closing 'Change places' without Save restores the saved count."""
    import test_dates

    p = page_src()
    assert 'if (st) st.innerHTML = langAddedStatusHtml(a);' in p  # restores saved count on close without Save
    assert 'langRowPlacesStatus(row, a, box);' in p  # updates live on rall/rnone and checkbox change
    esc_a = p.index('const esc = ')
    esc_b = p.index('\n', esc_a) + 1
    a1 = p.index('function langAddedStatusHtml(')
    b1 = p.index('function langOpts(', a1)
    code = (
        p[esc_a:esc_b]
        + 'const fmtN = x => Number(x || 0).toLocaleString("en-US");\n'
        + 'const langCode = v => v ? " <span class=\\"lang-code\\">· " + esc(v) + "</span>" : "";\n'
        + 'const langNameOf = c => ({en: "English", ja: "Japanese"})[c] || c;\n'
        + 'const LANGS = {added_more: {}};\n'
        + p[a1:b1]
        + """
const a = {kind: "language_form", target: "foo", value: {lang: "en", count: 2, total: 5}};
const st = {innerHTML: langAddedStatusHtml(a)};
const cbs = [{checked: true}, {checked: true}, {checked: false}, {checked: false}, {checked: false}];
const box = {dataset: {}, _res: {ok: 5, more: 0}, querySelectorAll(sel) { return sel === "input[data-pid]" ? cbs : []; }};
const row = {querySelector(sel) { return sel === ".lang-status" ? st : null; }};
const initial = st.innerHTML;
cbs[2].checked = true; langRowPlacesStatus(row, a, box); const afterTick = st.innerHTML;
cbs.forEach(x => { x.checked = false; }); langRowPlacesStatus(row, a, box); const afterClear = st.innerHTML;
cbs.forEach(x => { x.checked = true; }); box.dataset.all = "1"; box._res = {ok: 60, more: 10}; langRowPlacesStatus(row, a, box); const afterAllMore = st.innerHTML;
st.innerHTML = langAddedStatusHtml(a); const afterClose = st.innerHTML;
(typeof print === "function" ? print : console.log)(JSON.stringify({initial, afterTick, afterClear, afterAllMore, afterClose}));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out['initial'] == 'English <span class="lang-code">· en</span> · 2 of 5 places'
    assert out['afterTick'] == 'English <span class="lang-code">· en</span> · 3 of 5 places'
    assert out['afterClear'] == 'English <span class="lang-code">· en</span> · 0 of 5 places'
    assert out['afterAllMore'] == 'English <span class="lang-code">· en</span> · 60 of 60 places'
    assert out['afterClose'] == out['initial']


# ------------------------------------------------------------------ #220: a form the filter left out before the AI request
def test_the_search_says_when_a_form_was_left_out_before_the_ai_request(R, monkeypatch):
    """The "Excluded Word Forms" fold is gone (#220); "Add a word form" says why a form it finds was not sent: the
    server's /lang-find names the filter's kind (case and spacing ignored), and a form that wasn't excluded has none.
    The form can still be added (the places are listed as any search's)."""
    from test_review_acrobat import call, start, stop

    excl = {
        'total': 2,
        'by_kind': {'fragments': 1, 'scientific': 1},
        'samples': {'fragments': [{'form': 'kyū', 'pages': [1]}]},
        'forms': {'fragments': [{'form': 'kyū', 'pages': [1]}], 'scientific': [{'form': 'Moxibustion', 'pages': [1]}]},
    }
    (R / '_audit' / 'language_filter.json').write_text(json.dumps({'excluded': excl}), encoding='utf-8')
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        got = {
            f: json.loads(call(port, '/lang-find', {'form': f})[1])
            for f in ('kyū', 'KYŪ', 'moxibustion', 'Tale of Genji')
        }
        assert (
            got['kyū']['excluded'] == got['KYŪ']['excluded'] == 'fragments'
            and got['moxibustion']['excluded'] == 'scientific'
        )
        assert 'excluded' not in got['Tale of Genji']  # not left out: no note
        assert all(v['state'] == 'found' and v['ok'] for v in got.values())  # each can still be added
        assert call(port, '/excluded.json?kind=fragments&start=0')[0] == 404  # the fold's list is gone with it
    finally:
        stop(port, t)


def test_the_search_note_reads_as_the_fold_named_the_kind(tmp_path):
    """The page's line under a match: "Not sent to the AI: <kind>" in sentence case, the kind named as the fold named it,
    and no line for a form that wasn't left out."""
    import test_dates

    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'langExcludedBlock' not in page and 'Excluded Word Forms:' not in page and '/excluded.json' not in page
    a = page.index('const EXCL_LABELS')
    b = page.index('\n', a) + 1
    c = page.index('function langAddResultHtml(r) {')
    d = page.index('\n}\n', c) + 3
    code = (
        page[a:b]
        + page[c:d]
        + r"""
const esc = s => String(s), fmtN = n => String(n), pdfPage = p => 'PDF ' + p, ctxHtml = p => p.id, placeWhy = () => '', nameLeft = () => false;
const LANGS = { names: [] }; let LADD = { picked: null, lang: null }; const langNameOf = x => x;
const r = k => ({ form: 'kyū', total: 1, ok: 1, places: [{ id: 'p1', page: 1, ok: true }], more: 0, ...(k ? { excluded: k } : {}) });
const pick = h => (h.match(/<p class="lang-meta" id="langAddExcl">[^<]*<\/p>/) || [''])[0];
(typeof print === "function" ? print : console.log)(JSON.stringify([pick(langAddResultHtml(r('fragments'))), pick(langAddResultHtml(r('scientific'))),
  pick(langAddResultHtml(r('respellings'))), pick(langAddResultHtml(r('web'))), pick(langAddResultHtml(r(null))),
  langAddResultHtml(r('fragments')).includes('data-ladd="save"')]));"""
    )
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None:
        pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    line = '<p class="lang-meta" id="langAddExcl">Not sent to the AI: {}</p>'.format
    assert json.loads(res.stdout) == [
        line('OCR fragments and stray symbols'),
        line('Scientific names'),
        line('Pronunciation respellings'),
        line('Web addresses and file names'),
        '',
        True,
    ]


def test_a_page_that_cant_be_read_is_closed_under_the_lock(tmp_path):
    """#227 (row 61): after an error the page was left for the garbage collector, which closes it beside another thread's work with PDFium."""
    s = addform.Search(pdf(tmp_path), {})
    did = []

    class Text:
        def get_text_range(self):
            raise ValueError('unreadable')

        def close(self):
            did.append(('text', s.pdfium_lock.locked()))

    class Page:
        def get_textpage(self):
            return Text()

        def close(self):
            did.append(('page', s.pdfium_lock.locked()))

    s._pdoc, s._texts = [Page()], [None]
    with pytest.raises(ValueError):
        s._text_pages()
    assert did == [('text', True), ('page', True)]
