"""#176 round 08 item 13: "Add a Word Form" on the review page's "Languages" section (report 06 §10 with review 07 §2):
the search (review/addform.py, lib/langcands match_phrase), the addition (review/core.add_entries, add_form), the
server's /lang-find, Finish, apply.py and verify, review.md's line, and the page's handling. Synthetic pages
(tests/langpdf.py); no book content."""
import os, sys, json, copy, hashlib, threading, subprocess
import pikepdf
import pytest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import langpdf  # noqa: E402
PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
from review import addform, core, server  # noqa: E402
from lib import langcands  # noqa: E402

K = 'unknown|Genji'
RUNS = [{'text': 'Hello there and the mono of things'}, {'font': 'F3', 'text': 'Moxibustion kyū is old; kyū works.'},
        {'text': 'They read the Tale of Genji and Genji alone.'}]

def pdf(tmp_path, name='book.pdf'): return langpdf.build(str(tmp_path / name), RUNS)

def lp_with_genji():
    """The AI's language_parts: "Genji" (the second, standalone one: run 2, characters 32-36) as a row."""
    f = {'key': K, 'form': 'Genji', 'group': 'unknown', 'class': ['unknown'], 'lang': 'ja-Latn', 'confidence': 'high', 'why': 'language',
         'tag': True, 'places': 1}
    return {'version': 2, 'forms': [f], 'parts': [[1, 2, 32, 36, 0]]}

def search(src, **kw): return addform.Search(src, lp_with_genji(), labels={1: 'iv'}, **kw)


# ------------------------------------------------------------------ the search
def test_every_place_is_found_case_ignored_marks_kept(tmp_path):
    s = search(pdf(tmp_path))
    r = s.find('KYŪ')
    assert r['state'] == 'found' and r['total'] == 2 and r['ok'] == 2 and [p['text'] for p in r['places']] == ['kyū', 'kyū']
    assert r['places'][0]['label'] == 'iv' and 'Moxibustion kyū is old' in r['places'][0]['context']
    n = s.find('kyu')
    assert n['state'] == 'not_found' and n['variants'] == ['kyū']               # "Found with different letters"
    assert s.find('nothing like this')['state'] == 'not_found' and s.find('   ')['state'] == 'empty'

def test_any_word_is_searched_not_only_the_finders_candidates(tmp_path):
    """"Hello" and "things" are English and no candidates; a person may still add them."""
    s = search(pdf(tmp_path))
    assert s.find('the mono of things')['state'] == 'found'
    assert langcands.in_english('Hello') and s.find('hello')['state'] == 'found'

def test_a_form_already_listed_opens_its_row(tmp_path):
    """Review 07 §2.3: any row of the same form, case and spacing ignored, whatever its group."""
    s = addform.Search(pdf(tmp_path), lp_with_genji(), row_of=lambda f: {'id': 'language:' + f['key'], 'group': 'Japanese (Romanized)', 'index': 0})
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
    assert 'const tickAll = !r.english;' in page

def test_a_page_rewritten_from_ocr_is_refused(tmp_path):
    (p,) = search(pdf(tmp_path), rewritten={1}).find('Tale of Genji')['places']
    assert not p['ok'] and p['why'] == 'page'

def test_place_ids_are_the_same_in_a_new_search(tmp_path):
    """The addition names places by id: a later server (a "Review Again") finds the same ids."""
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
    assert core.add_entries(wo, [addition('Tale of Genji', [pid]), addition('kyū', all_=True)], {}, 'Kim', forms=s) == []
    f = wo['language_parts']['forms']
    assert f[1]['form'] == 'Tale of Genji' and f[1]['decided'] == 'added' and f[1]['tag'] and f[1]['added'] == {'by': 'Kim', 'on': '2026-11-27'}
    assert f[2]['places'] == 2 and wo['language_parts']['parts'][1:] == [[1, 2, 14, 26, 1], [1, 1, 12, 14, 2], [1, 1, 24, 26, 2]]
    assert f[0]['tag'] and wo['language_parts']['parts'][0] == [1, 2, 32, 36, 0]                # the listed row untouched

def test_refusals_each_have_a_fix(tmp_path):
    s = search(pdf(tmp_path))
    wo = {'language_parts': lp_with_genji()}
    def why(*adds): return [r['why'] for r in core.add_entries(wo, list(adds), {}, 'Kim', forms=s)]
    whys = [why(addition('Genji', ['x']))[0], why(addition('kyū', []))[0], why(addition('kyū', ['1:9.0-1']))[0],
            why(addition('Genji alone', [s.find('Genji alone')['places'][0]['id']]))[0],
            why(addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']], lang='klingon'))[0],
            why(addition('nothing like this', all_=True))[0], why(addition('Tale', all_=True), addition('Tale', all_=True))[0]]
    assert whys == ['already listed', 'no places chosen', 'a place is no longer in the PDF', "a place can't take a language tag",
                    'not a language tag the PDF can take', 'not in the PDF', 'added twice'], whys
    assert all(w in core.FIX for w in whys + ["the PDF's text can't be searched here", 'overlaps another added word form',
                                                "this run's language tags are in an older form"])
    assert core.add_entries({}, [addition('kyū', all_=True)], {}, 'Kim')[0]['why'] == "the PDF's text can't be searched here"
    assert [x['form'] for x in wo['language_parts']['forms']] == ['Genji', 'Tale']               # only the first "Tale" was added

def test_two_additions_may_not_overlap(tmp_path):
    s = search(pdf(tmp_path))
    a = addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']])
    b = addition('Tale', [s.find('Tale')['places'][0]['id']])
    wo = {}
    assert [r['why'] for r in core.add_entries(wo, [a, b], {}, 'Kim', forms=s)] == ['overlaps another added word form']

def test_a_custom_tag_is_canonical_and_marked(tmp_path):
    s = search(pdf(tmp_path)); wo = {}
    assert core.add_entries(wo, [addition('kyū', all_=True, lang='TLH')], {}, 'Kim', forms=s) == []
    f = wo['language_parts']['forms'][0]
    assert (f['lang'], f.get('custom')) == ('tlh', True)

def test_the_page_keeps_word_form_additions_and_lists_them_apart():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "addById[aid(a)] || (a.kind === 'language_form' && DATA.word_forms_addable)" in page   # never dropped at load (Review Again)
    assert "const cardAdds = () => state.additions.filter(a => a.kind !== 'language_form');" in page
    for t in ('Add a Word Form', 'Find in the PDF', 'Add the Word Form', 'Remove This Word Form', 'Searching the PDF…',
              "document.getElementById('langAddH').focus();", '<legend>Places of "', 'Added by a person: ',
              "This place can\\'t be tagged: the word is drawn in two pieces.", "This page can\\'t take language tags."):
        assert t in page, t

def test_a_reopened_session_copies_word_form_additions():
    """sessions.open_session copies the earlier session's additions as they are (no filter by kind)."""
    import inspect
    from review import sessions as S
    assert "additions = copy.deepcopy(sv.get('additions') or [])" in inspect.getsource(S.open_session)


# ------------------------------------------------------------------ end to end: the server, Finish, apply.py, verify
@pytest.fixture
def R(tmp_path, monkeypatch):
    monkeypatch.setenv('REVIEW_DRYRUN', 'off'); monkeypatch.setenv('VERAPDF', 'off')
    src = pdf(tmp_path)
    R = tmp_path / 'run'; R.mkdir()
    subprocess.run([sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')], check=True, capture_output=True, cwd=PIPE,
                   env=dict(os.environ, VERAPDF='off'))
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    core.save(str(R / 'workorder.ai.json'), {'schema': 'workorder/0.1', 'source': {'sha256': sha}, 'language_parts': lp_with_genji()})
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
        lid = next(it['id'] for it in core.load(str(R / 'review_items.json'))['items'] if it.get('kind') == core.LANG_KIND)
        add = [addition('Tale of Genji', [r['places'][0]['id']])]
        st, b, _ = call(port, '/finish', {'reviewer': 'Kim', 'decisions': {lid: {'status': 'approved'}}, 'additions': add, 'accept_unreviewed': True,
                                          'gaps_ack': {'h1': 'later', 'figures_without_alt': 'later', 'no_title': 'later'}})
        assert st == 200 and json.loads(b).get('finished'), b
    finally: t.join(15)
    wo = core.load(str(R / 'workorder.json')); rv = core.load(str(R / 'review.json'))
    assert [f['form'] for f in wo['language_parts']['forms']] == ['Genji', 'Tale of Genji']
    assert rv['language']['added'] == 1 and rv['language']['not_reviewed'] == 0
    out = tmp_path / 'o.pdf'; p = tmp_path / 'wo.json'; p.write_text(json.dumps(wo))
    subprocess.run([sys.executable, os.path.join(PIPE, 'apply.py'), core.load(str(R / 'review_items.json'))['pdf'], str(p), str(out)],
                   check=True, capture_output=True, cwd=PIPE, env=dict(os.environ, VERAPDF='off'))
    src = core.load(str(R / 'review_items.json'))['pdf']
    subprocess.run([sys.executable, os.path.join(PIPE, 'verify.py'), src, str(out)], check=True, capture_output=True, cwd=PIPE, env=dict(os.environ, VERAPDF='off'))
    log, ver = json.load(open(str(out) + '.log.json')), json.load(open(str(out) + '.verify.json'))
    assert not log['language_parts'].get('refused'), log['language_parts']
    assert ver['language']['all_match'] and ver['language']['spans_written'] == 2, ver['language']   # verify checks the added tag too
    assert ver['pixel_pages_differing'] == [] and ver['text_pages_changed'] == [] and ver['index']['dangling'] == 0
    with pikepdf.open(str(out)) as d:
        langs = sorted(str(o.Lang) for o in d.objects if isinstance(o, pikepdf.Dictionary) and '/S' in o and '/Lang' in o)
    assert langs == ['ja-Latn', 'ja-Latn']                                                  # "Genji" and the added title

def test_a_listed_form_with_no_row_is_searched_like_any_other(tmp_path):
    """A form the AI left untagged (a name, part of English) is listed but has no row: its places are listed as any
    search's (review 07 §2.2 and §2.4 apply), its own untagged rows are no overlap, and the addition is a form of its own."""
    lp = lp_with_genji(); lp['forms'][0].update(tag=False, lang=None, why='name')
    s = addform.Search(pdf(tmp_path), lp, row_of=lambda f: None)
    r = s.find('genji')
    assert r['state'] == 'found' and r['ai_left'] == {'why': 'name', 'form': 'Genji'} and r['total'] == 2 and r['ok'] == 2
    wo = {'language_parts': copy.deepcopy(lp)}
    assert core.add_entries(wo, [addition('genji', all_=True)], {}, 'Kim', forms=s) == []
    f = wo['language_parts']['forms']
    assert [(x['form'], x['tag']) for x in f] == [('Genji', False), ('genji', True)] and f[1]['places'] == 2

def test_characters_are_found_inside_a_longer_run(tmp_path):
    """Chinese, Japanese or Korean text has no spaces: a form in characters is found inside a run (review 07 §2, advisor)."""
    src = langpdf.build(str(tmp_path / 'c.pdf'), [{'text': 'See the term'}, {'font': 'F2', 'text': '地獄極楽'}, {'font': 'F2', 'text': '極楽地獄'}])
    r = addform.Search(src, {}).find('地獄')
    assert r['state'] == 'found' and [p['rows'][0][1:] for p in r['places']] == [[1, 0, 1], [2, 2, 3]]

def test_a_book_whose_only_language_form_is_added_reads_approved(tmp_path, monkeypatch):
    """No AI language forms at all, one word form added: the review records it as decided, and the Language Tags line
    of "Ready to Ship?" reads Approved, not Not Reviewed."""
    from lib import glance
    monkeypatch.setenv('REVIEW_DRYRUN', 'off'); monkeypatch.setenv('VERAPDF', 'off')
    src = pdf(tmp_path)
    R = tmp_path / 'run0'; R.mkdir()
    subprocess.run([sys.executable, os.path.join(PIPE, 'audit.py'), src, str(R / '_audit')], check=True, capture_output=True, cwd=PIPE,
                   env=dict(os.environ, VERAPDF='off'))
    sha = hashlib.sha256(open(src, 'rb').read()).hexdigest()
    ai = {'schema': 'workorder/0.1', 'source': {'sha256': sha}}
    core.save(str(R / 'workorder.ai.json'), ai); core.prepare(str(R), str(src))
    items = core.load(str(R / 'review_items.json'))['items']
    assert not [it for it in items if it.get('kind') == core.LANG_KIND]
    s = addform.Search(src, {}); adds = [addition('Tale of Genji', all_=True)]
    wo = core.apply_decisions(ai, items, {}); assert core.add_entries(wo, adds, {}, 'Kim', forms=s) == []
    v = core.finish(str(R), ai, wo, 'Kim', '2026-11-27', 'page', decisions={}, items=items, additions=adds, gap_default='later')
    assert v['language']['added'] == 1 and v['language']['not_reviewed'] == 0
    ok, text = glance._language_line({'workorder': wo, 'language_review': v['language'], 'language_status': {'state': 'decided', 'candidates': 1}})
    assert ok and text.startswith('Approved (Kim on November 27, 2026'), text


# ------------------------------------------------------------------ round 08b: duplicates (Patrick)
def test_a_place_in_another_addition_cant_be_ticked(tmp_path):
    s = search(pdf(tmp_path))
    other = addition('Tale of Genji', [s.find('Tale of Genji')['places'][0]['id']])
    r = core.word_form_view(s.find('Tale'), [other], s)
    (p,) = r['places']
    assert not p['ok'] and p['why'] == 'part' and p['other'] == 'Tale of Genji' and p['added'] and r['ok'] == 0
    assert s.find('Tale')['places'][0]['ok']                      # the cached search itself is not changed
    assert core.word_form_view(s.find('kyū'), [other], s)['ok'] == 2   # places elsewhere stay free
    assert core.word_form_view(s.find('Tale of Genji'), [other], s)['places'][0]['ok']   # its own addition is no obstacle

def test_the_server_marks_places_in_other_additions(R, monkeypatch):
    from test_review_acrobat import call, start, stop
    port, t, _ = start(R, monkeypatch, 'mac')
    try:
        st, b, _ = call(port, '/lang-find', {'form': 'Tale of Genji'})
        pid = json.loads(b)['places'][0]['id']
        st, b, _ = call(port, '/lang-find', {'form': 'of Genji', 'others': [addition('Tale of Genji', [pid])]})
        (p,) = json.loads(b)['places']
        assert st == 200 and not p['ok'] and p['why'] == 'part' and p['added']
    finally: stop(port, t)

def test_the_page_opens_the_row_of_a_duplicate_with_a_dismissable_message():
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "LADD_DUPE_ROW = 'This word form already exists in the language rows.'" in page
    assert "LADD_DUPE_ADDED = 'This word form has already been added.'" in page
    # the message sits at the top of the row, with the draft notice's dismiss button, and is said in the status line
    assert ('\'<button type="button" class="msg-x draft-x" data-ladd="dismiss" aria-label="Dismiss"><span aria-hidden="true">×</span></button>'
            in page) and 'row.prepend(d);' in page and "const st = document.getElementById('langAddStatus'); if (st) st.textContent = msg;" in page
    # dismissing removes it and focuses the row's first control
    assert "return row.querySelector('.lang-btns button:not([disabled])') ||" in page        # the row's decision first
    assert "if (act === 'dismiss') {" in page and "b.closest('.lang-dupe').remove(); const f = row && langRowFirst(row); if (f) f.focus();" in page
    # a listed form opens its row; an added form opens its addition's row, before any search
    assert "const row = document.getElementById('lang-' + r.id); if (row) langDupe(row, LADD_DUPE_ROW);" in page
    assert "if (mine) { const row = document.getElementById('card-' + aid(mine)); if (row) langDupe(row, LADD_DUPE_ADDED); return; }" in page
    # an added row changes its language and its places in place; other additions' places are sent with each search
    for t in ('data-ladd="rowlang"', 'data-ladd="rowplaces"', 'Save the Places', "others: langOthers(typed)", "(ad ? 'added' : 'listed')"):
        assert t in page, t


# ------------------------------------------------------------------ round 10 (review 09 M1)
def test_an_untagged_ai_form_with_no_row_blocks_no_addition(tmp_path):
    """"Tale of" answered English (no row, nothing tags it) doesn't stop "Tale of Genji" from being added over it."""
    lp = lp_with_genji()
    lp['forms'].append({'key': 'italic_english|Tale of', 'form': 'Tale of', 'group': 'italic_english', 'class': ['italic_english'],
                        'lang': None, 'confidence': 'high', 'why': 'english', 'tag': False, 'places': 1})
    lp['parts'].append([1, 2, 14, 20, 1])                                           # "Tale of" in the title
    s = addform.Search(pdf(tmp_path), lp)
    (p,) = s.find('Tale of Genji')['places']
    assert p['ok'], p
    wo = {'language_parts': copy.deepcopy(lp)}
    assert core.add_entries(wo, [addition('Tale of Genji', [p['id']])], {}, 'Kim', forms=s) == []

def test_a_form_tagged_after_the_search_blocks_the_addition_at_finish(tmp_path):
    """The search's obstacles are fixed when it is made; at Finish the addition meets the work order as decided: an
    overlap with a form the person tagged ("Change Language") is refused, with a fix text."""
    lp = lp_with_genji()
    lp['forms'].append({'key': 'italic_english|Tale of', 'form': 'Tale of', 'group': 'italic_english', 'class': ['italic_english'],
                        'lang': None, 'confidence': 'high', 'why': 'english', 'tag': False, 'places': 1})
    lp['parts'].append([1, 2, 14, 20, 1])
    s = addform.Search(pdf(tmp_path), lp)
    pid = s.find('Tale of Genji')['places'][0]['id']
    wo = {'language_parts': copy.deepcopy(lp)}
    wo['language_parts']['forms'][1].update(tag=True, lang='en-GB', decided='changed')    # as apply_decisions writes a change
    (r,) = core.add_entries(wo, [addition('Tale of Genji', [pid])], {}, 'Kim', forms=s)
    assert r['why'] == 'overlaps the word form "Tale of", which you tagged'
    assert core.fix(r['why'], 10).startswith('A place of this word form overlaps a word form you tagged.')


# ------------------------------------------------------------------ round 10 (review 09 L2)
def test_select_all_then_untick_one_records_the_ids(tmp_path):
    """"Select All" past the 200 listed records every place (all: true) only while it stands; unticking a box afterwards
    (the change handlers clear the flag, in the panel and in "Change Places") records the ids still ticked, so the
    unticked place is never tagged at Finish."""
    import test_dates
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert "if (e.target.matches('#langAddResult input[data-pid]')) { if (LADD) LADD.all = false; return; }" in page
    assert "if (e.target.matches('.lang-row-places input[data-pid]')) { const box = e.target.closest('.lang-row-places'); delete box.dataset.all; return; }" in page
    assert 'const pv = langAddValue(picked, LADD.all, r)' in page and 'langAddValue(picked, !!box.dataset.all, r)' in page
    a = page.index('function langAddValue('); b = page.index('\n}\n', a) + 3
    code = page[a:b] + '''
const r = {more: 47, ok: 244};
const every = new Set(['p1', 'p2', 'p3']);
const afterUntick = new Set(['p1', 'p3']);
const out = [langAddValue(every, true, r), langAddValue(afterUntick, false, r), langAddValue(every, true, {more: 0, ok: 3})];
(typeof print === "function" ? print : console.log)(JSON.stringify(out));'''
    cmd = test_dates.js_file_cmd(code, tmp_path)
    if cmd is None: pytest.skip('no JavaScript engine (node or jsc) runs here')
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [{'all': True, 'count': 244}, {'places': ['p1', 'p3'], 'count': 2},
                                       {'places': ['p1', 'p2', 'p3'], 'count': 3}]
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
    later = addition('Tale', all_=True)                                   # its one place is inside "Tale of Genji"
    wo = {}
    assert [r['why'] for r in core.add_entries(wo, [first, later], {}, 'Kim', forms=s)] == ['no places chosen']
    later2 = addition('kyū', all_=True)                                   # places elsewhere: all of them taken
    wo = {}
    assert core.add_entries(wo, [first, later2], {}, 'Kim', forms=s) == [] and wo['language_parts']['forms'][1]['places'] == 2

def test_a_form_left_untagged_by_the_reviewer_no_longer_blocks(tmp_path):
    """L3: the page sends its language decisions; a form the reviewer leaves untagged releases its places in the search,
    and at Finish (the form not tagged in the work order as decided) the addition is accepted."""
    s = search(pdf(tmp_path))
    (p,) = s.find('Genji alone')['places']
    assert not p['ok'] and p['blockers'] == [K]
    items = [{'id': 'language:' + K, 'kind': core.LANG_KIND, 'ai': 'ja-Latn', 'context': {'form_key': K}}]
    assert core.released_keys(items, {}) == [] and core.released_keys(items, {'language:' + K: {'status': 'rejected'}}) == [K]
    v = core.word_form_view(s.find('Genji alone'), (), s, [K])
    assert v['places'][0]['ok'] and s.find('Genji alone')['places'][0]['ok'] is False      # the cached search is unchanged
    wo = {'language_parts': lp_with_genji()}; wo['language_parts']['forms'][0].update(tag=False, decided='untagged')
    assert core.add_entries(wo, [addition('Genji alone', [p['id']])], {}, 'Kim', forms=s) == []
    wo2 = {'language_parts': lp_with_genji()}                                                # still tagged: refused
    assert core.add_entries(wo2, [addition('Genji alone', [p['id']])], {}, 'Kim', forms=s)[0]['why'] == "a place can't take a language tag"
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert page.count('decisions: langDecs()') == 2

def test_a_form_name_with_a_straight_quote_keeps_its_fix_text():
    """L4."""
    why = 'overlaps the word form "the "Kokin" anthology", which you tagged'
    assert core.fix(why, 10).startswith('A place of this word form overlaps a word form you tagged.')

def test_the_date_of_an_addition_is_the_local_date():
    """L2: the reviewer's own day (getFullYear, getMonth, getDate), never the UTC day of toISOString."""
    page = open(os.path.join(PIPE, 'review', 'page.html'), encoding='utf-8').read()
    assert 'added_on: localDay()' in page and "toISOString().slice(0, 10)" not in page
