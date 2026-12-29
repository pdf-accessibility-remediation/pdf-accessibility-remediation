"""test_review_page_cards.py (#227): what the review page adds for scanned pages without OCR text (B1.1), headings in the same paragraph as their text
(F4a) and text read far after its page (F3): the route, the choices in the work order, the trial run behind them, and what the page draws.

    python -m pytest tests/test_review_page_cards.py -q

Invented books only: no OCR, no model.
"""

import inspect, json, os, re, sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_no_text_pages import FULL, TITLE, BODY, Scans, core, O, OP, S
from test_ocr_missing import serve
from test_move_text import SIDE, source, tree
from test_hidden_lines_list import drawn
from lib import carryover, headgroups, latetext as L, prepinput
from review import leftasis, server, sessions


def dry(b):
    return core.dryrun_key(b.pdf, core.trial_order(core.load(os.path.join(b.R, 'workorder.ai.json'))))


# ------------------------------------------------------------------ B1.1: the decisions, the trial run and the gate
def test_a_trial_run_is_used_again_only_while_the_same_text_is_asked_for(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE, TITLE, FULL], [2, 3])
    was = dry(b)
    b.decide([3], 'picture_only', one_by_one=[3])
    assert dry(b) == was  # apply.py does nothing with it
    b.decide([2], 'text', picture='more', heading=None)
    more = dry(b)
    assert more != was and more['no_text_pages'] == {'2': ['more', None]}
    b.decide([2], 'text', picture='only_text', heading=None)
    assert dry(b) != more
    b.decide([2], 'text', picture='only_text', heading=1)
    level = dry(b)
    assert level['no_text_pages'] == {'2': ['only_text', 1]}
    b.decide([2], 'text', picture='only_text', heading=1, reviewer='Lee')
    assert dry(b) == level  # who decided is no part of the result
    O.record_no_text(b.R, {'pages': [2], 'remove': True, 'reviewer': 'Kim'}, via='page')
    assert dry(b) == was
    gone = os.path.join(str(tmp_path), 'intake.pdf')
    core.shutil.copyfile(b.pdf, gone)
    assert core.dryrun_key(gone, {})['no_text_pages'] == {}  # no record beside it


def test_a_decision_reaches_the_trial_run_the_draft_the_result_and_the_gate(tmp_path, capsys):
    """Decide a page: the saved trial is not used again, the next one and the draft have the text, and the gate opens once it is approved."""
    b = Scans(tmp_path, [FULL, TITLE, FULL], [2])
    at = os.path.join(b.R, '_audit', 'dryrun.json')
    first = core.dry_run(b.R, b.pdf)
    core.save(at, first)
    assert first['key'] == dry(b) and core.dry_run(b.R, b.pdf)['made'] == first['made']
    capsys.readouterr()
    core.dry_run(b.R, b.pdf)
    assert 'is reused' in capsys.readouterr().out
    b.decide([2], 'text', picture='only_text', heading=1)
    again = core.dry_run(b.R, b.pdf)
    said = capsys.readouterr().out
    assert 'is reused' not in said and 'a trial run of apply.py on a copy' in said
    assert (
        again['key'] == dry(b)
        and (first['key']['no_text_pages'], again['key']['no_text_pages']) == ({}, {'2': ['only_text', 1]})
        and again['figure_moves'] == []
    )
    log = core.run_apply(
        b.pdf, b.ai, str(tmp_path / 't' / 'out.pdf') if (tmp_path / 't').mkdir() is None else '', trial='moves'
    )[1]
    assert [r['page'] for r in log['restored_text']['pages']] == [2]
    ai, data = (core.load(os.path.join(b.R, n)) for n in ('workorder.ai.json', 'review_items.json'))
    core.draft_pdf(b.R, data['pdf'], ai, ai, str(tmp_path / 'draft.pdf'), items=data['items'])
    import pdfplumber

    with pdfplumber.open(str(tmp_path / 'draft.pdf')) as pl:
        assert 'Harbor' in ''.join(c['text'] for c in pl.pages[1].chars)
    b.first()
    assert b.status()['ship'] is False
    b.verdict(reads=[])
    assert b.status()['ship'] is True
    assert O.section(b.R)['no_text']['pages'][0]['in_pdf'] is True


def test_the_pages_route(tmp_path):
    b = Scans(tmp_path, [FULL, TITLE, TITLE, FULL], [2, 3], blank=(3,), wo={'alt': []})
    t, post = serve(b)
    import http.client

    def text(n):
        return got(f'/ocr/text/{n}.json')

    def got(path):
        c = http.client.HTTPConnection('127.0.0.1', t.port, timeout=60)
        c.request('GET', path, headers={'Host': f'127.0.0.1:{t.port}'})
        r = c.getresponse()
        out = r.status, r.read()
        c.close()
        return out

    mark = lambda n: next(p['mark'] for p in O.section(b.R)['no_text']['pages'] if p['page'] == n)
    assert text(2)[0] == 404
    s, r = post('/no-text', {'pages': [2], 'choice': 'text', 'picture': 'more', 'reviewer': 'Kim', 'marks': {'2': ''}})
    assert s == 400 and 'as a heading, or as a paragraph' in r['error']  # not said is no answer
    s, r = post(
        '/no-text',
        {'pages': [2], 'choice': 'text', 'picture': 'more', 'heading': None, 'reviewer': 'Kim', 'marks': {'2': ''}},
    )
    assert s == 200 and r['recorded'] == {'2': 'text'}, r
    assert (
        r['ocr']['no_text']['undecided'] == [3]
        and 2 in [p['page'] for p in r['ocr']['pages']]
        and text(2)[0] == 200
        and b'Harbor' in text(2)[1]
    )  # its text can be read and corrected at once
    s, r = post(
        '/no-text', {'pages': [2], 'choice': 'picture_only', 'one_by_one': [2], 'reviewer': 'Lee', 'marks': {'2': ''}}
    )
    assert (
        s == 400 and 'Reload the page' in r['error'] and b.intake['review']['no_text_pages']['2']['reviewer'] == 'Kim'
    )  # the other window
    s, r = post('/no-text', {'pages': [2], 'remove': True, 'reviewer': 'Kim', 'marks': {'2': mark(2)}})
    assert s == 200 and r['recorded'] == {'2': None} and text(2)[0] == 404

    def now():
        return json.loads(got('/no-text')[1])['no_text']['pages'][0]

    assert now()['decision'] is None and now()['mark'] == ''  # what the page asks for before it decides the cover

    def keep(who):
        return post(
            '/no-text',
            {'pages': [2], 'choice': 'picture_only', 'one_by_one': [2], 'reviewer': who, 'marks': {'2': mark(2)}},
        )

    s, r = keep('Kim')
    at, were = now(), b.intake['review'][OP.DECISIONS_WERE]
    assert s == 200 and at['decision']['choice'] == 'picture_only'
    s, r = keep('Kim')
    assert (
        s == 200
        and r['recorded'] == {'2': 'picture_only'}
        and now() == at
        and b.intake['review'][OP.DECISIONS_WERE] == were
    )  # sent twice: recorded once
    s, r = keep('Lee')
    assert (
        s == 200 and now()['decision']['reviewer'] == 'Lee' and now()['mark'] != at['mark']
    )  # another person's own choice

    def marked(who, asked):  # the mark that the window made up for its press, so that it knows its own save again
        before = mark(2)
        answer = post(
            '/no-text',
            {
                'pages': [2],
                'choice': 'picture_only',
                'one_by_one': [2],
                'reviewer': who,
                'marks': {'2': before},
                'new_mark': asked,
            },
        )
        return answer[0], before, mark(2)

    assert marked('Kim', '0123456789abcdef')[::2] == (200, '0123456789abcdef')
    assert marked('Kim', 'fedcba9876543210')[2] == '0123456789abcdef'  # the same choice keeps the mark it has
    for asked in ('', 'x' * 16, '0123456789ABCDEF', 7, None, '0123456789abcdef'):
        s, before, after = marked('Lee' if now()['decision']['reviewer'] == 'Kim' else 'Kim', asked)
        assert s == 200 and re.fullmatch('[0-9a-f]{16}', after) and after not in (before, asked), asked
    s, r = post('/no-text', {'pages': [2], 'remove': True, 'reviewer': 'Lee', 'marks': {'2': mark(2)}})
    assert s == 200
    s, r = post('/no-text', {'pages': [2, 3], 'choice': 'picture_only', 'sheet': True, 'reviewer': 'Kim', 'marks': {}})
    assert s == 400 and 'Nothing was recorded.' in r['error'] and OP.undecided(b.intake) == [2, 3]
    s, r = post('/no-text', {'pages': [2], 'choice': 'repair', 'reviewer': ' ', 'marks': {}})
    assert s == 400 and r['error'] == 'Enter your name as the reviewer first.'
    post('/finish', {'reviewer': 'Kim', 'decisions': {}, 'additions': [], 'gap_reasons': {}, 'accept_gaps': True})
    t.join(10)


def test_a_page_without_a_decision_counts_as_ocr_work(tmp_path):
    b = Scans(tmp_path, [TITLE, TITLE], [1, 2])
    b.first()
    assert sessions.ocr_info(b.R, b.rec)['needed'] is True
    b.decide([1, 2], 'picture_only', one_by_one=[1, 2])
    assert sessions.ocr_info(b.R, b.rec) is None


# ------------------------------------------------------------------ what the page draws
def page(n, **k):
    return {
        'page': n,
        'label': None,
        'text': None,
        'words': 0,
        'pieces': 0,
        'saved': False,
        'problem': None,
        'heading_ok': False,
        'in_pdf': False,
        'flags': [],
        'sheet': True,
        'decision': None,
        'mark': '',
        **k,
    }


SHORT = page(
    2, text='Part One', words=2, pieces=2, saved=True, heading_ok=True, sheet=False, flags=['OCR read something on it']
)


def ocr(*pages, older=False):
    return {
        'what': [],
        'pages': [],
        'corrections': [],
        'verdicts': ['approved', 'not approved', 'sent to a language reader'],
        'limits': {'reason': 200, 'to': 200, 'text': 9000},
        'languages': {},
        'showable': [],
        'check': [],
        'history': [],
        'current': None,
        'lang': 'en',
        'no_text': {
            'pages': list(pages),
            'undecided': [p['page'] for p in pages if not p['decision']],
            'by_hand': [],
            'older': older,
        },
    }


def acts(html):
    return re.findall(r'<button[^>]*data-nt="([\w-]+)"', html)


def test_the_card_of_a_page_without_text(tmp_path, monkeypatch):
    done = {
        'choice': 'text',
        'picture': 'only_text',
        'heading': 1,
        'reviewer': 'Kim',
        'date': '2026-12-26',
        'sheet': None,
    }
    two = page(4, sheet=False, flags=['x'], text='a b', saved=False, problem='its text could not be saved')
    drew, form, long, no, had, old = drawn(
        tmp_path,
        monkeypatch,
        items=[],
        ocr=ocr(SHORT, two),
        say=f"""(() => {{ const P = {json.dumps(SHORT)}, was = ntCard(P); ntForm[2] = {{ picture: "", heading: "" }};
        const form = ntCard(P), long = ntCard({{ ...P, heading_ok: false }}); delete ntForm[2]; const t = {json.dumps(two)};
        return [was, form, long, ntCard(t), ntCard({{ ...P, decision: {json.dumps(done)} }}), ntCard({{ ...P, text: null, saved: false }})]; }})()""",
    )
    assert (
        '>PDF 2 · No Text Kept</h4>' in drew
        and 'Part One' in drew
        and 'OCR read something on it.' in drew
        and acts(drew) == ['picture', 'restore', 'repair']
        and 'Heading, level' not in drew
    )
    assert (
        acts(form) == ['picture', 'restore', 'repair', 'save', 'cancel']
        and form.count('Heading, level') == 6
        and 'Only this text' in form
        and 'More than this text' in form
        and ' selected' not in form
        and ' checked' not in form
    )  # nothing is chosen beforehand
    assert (
        'Heading, level' not in long and 'too long for one heading' in long
    )  # heading levels only where one heading can hold the text
    assert (
        acts(no) == ['picture', 'repair'] and "can't be restored: its text could not be saved." in no
    )  # no button that the server would refuse
    assert (
        acts(had)[-1] == 'undo'
        and 'class="clear"' in had
        and 'OCR text restored by Kim' in had
        and 'a heading at level 1' in had
        and 'screen readers skip the picture' in had
        and 'data-nt="restore" aria-pressed="true"' in had
    )
    assert acts(old) == ['picture', 'repair'] and 'The text was not saved.' in old


def test_a_sheet_selects_only_pages_with_no_sign_of_text(tmp_path, monkeypatch):
    many = [page(n) for n in range(3, 28)]
    kept = page(28, decision={'choice': 'picture_only', 'reviewer': 'Kim', 'date': '2026-12-26', 'sheet': True})
    html, sheet2, picked, nav = drawn(
        tmp_path,
        monkeypatch,
        items=[],
        ocr=ocr(SHORT, *many, kept),
        say="""(() => { const html = ntHtml(); ntHere().filter(p => !p.decision).forEach(p => ntPicked.add(p.page)); const n = [...ntPicked]; ntSheet = 2;
        const two = ntHtml(); nav(); return [html, two, n, els.navList.innerHTML]; })()""",
    )
    assert (
        picked == list(range(3, 23))
        and acts(html).count('pick') == 0
        and html.count('data-nt="pick"') == 20
        and 'Sheet 1 of 2' in html
        and 'id="no-text-2"' in html
    )  # PDF 2 is a card, on no sheet
    assert (
        'Select all on this sheet</button>' in html
        and 'Keep selected pages as pictures</button>' in html
        and 'data-nt="undo-sheet"' not in html
    )
    assert (
        'data-nt="undo-sheet" aria-label="Undo: the 1 page of this sheet kept as pictures together">Undo</button>'
        in sheet2
        and 'data-nt="undo" aria-label="Clear choice: PDF 28"' in sheet2
    )
    assert '<a href="#no-text"><span>Pages without Text</span>' in nav and '1 of 27' in nav


def test_an_older_run_says_what_can_still_be_done(tmp_path, monkeypatch):
    html = drawn(
        tmp_path,
        monkeypatch,
        items=[],
        ocr=ocr(page(2, sheet=False, flags=['x'], pieces=4, words=3, text=None), older=True),
        say='ntHtml()',
    )
    assert (
        'was not saved in this run' in html
        and 'start a new run of the PDF' in html
        and acts(html) == ['picture', 'repair']
    )


def test_the_page_sends_what_the_route_reads():
    p = open(os.path.join(os.path.dirname(server.__file__), 'page.html'), encoding='utf-8').read()
    part = p[p.index('// #227 (B1.1): scanned pages') : p.index('// end of the scanned pages without OCR text')]
    assert (
        "fetch('/no-text'" in part
        and 'needName()' in part
        and 'one_by_one: [n]' in part
        and 'sheet: true' in part
        and 'marks: Object.fromEntries' in part
    )
    src = inspect.getsource(server)
    route = src[src.index("self.path == '/no-text'") :][:900]
    assert 'for k in O.NO_TEXT_FIELDS' in route and "'heading'" in route
    assert {'pages', 'choice', 'picture', 'marks', 'one_by_one', 'new_mark'} <= set(O.NO_TEXT_FIELDS)
    assert 'new_mark: own' in p


# ------------------------------------------------------------------ F3: text read late
@pytest.fixture(scope='module')
def late(tmp_path_factory):
    d = tmp_path_factory.mktemp('late')
    src = source(d, tree(('Sect', SIDE)))
    out = {}
    for mode in ('moves', 'lang', None):
        o = d / str(mode)
        o.mkdir()
        code, log = core.run_apply(
            str(src), {'schema': 'workorder/0.2'}, str(o / 'out.pdf'), trial=mode, env={**os.environ, 'VERAPDF': 'off'}
        )
        assert code == 0
        out[mode] = log
    return out


def test_every_kind_of_run_finds_the_late_text(late):
    """A book with foreign word forms has the other kind of trial, and a run that applied the AI's own order keeps its own log for the review."""
    rows = [L.rows(late[m]) for m in ('moves', 'lang', None)]
    assert rows[0] and rows[0] == rows[1] == rows[2]
    res = core.trial_result(late['lang'], 1, None)
    assert L.rows(res) == rows[0]
    (t,) = L.addable(L.rows(res))
    assert (t['kind'], t['page'], t['offer']['suggested']) == ('move_text', 3, 'p2')


def test_a_choice_goes_into_the_order_once_and_only_as_it_was_shown(late):
    (t,) = L.addable(L.rows(late['moves']))
    adds = {L.KIND: [t]}
    add = lambda **v: {
        'kind': 'move_text',
        'target': t['target'],
        'value': {'sha': t['sha'], 'place': 'p2', **v},
        'by': 'Kim',
    }
    wo = {}
    assert (
        core.add_entries(wo, [add()], adds, 'Lee') == []
        and wo[L.KEY][0]['by'] == 'Kim'
        and wo[L.KEY][0]['to']['side'] == 'after'
    )
    said = []
    L.check_orders(wo, [t['offer']], lambda *a: said.append(a))
    assert said == [] and L.KEY in wo
    (d,) = core.diff({}, wo)
    assert d['where'] == L.KEY and d['person'] == {'page': 3, 'tags': 1, 'side': 'after'}  # none of the book's words
    for bad, why in ((add(sha='0' * 16), L.AGAIN), (add(place='p9'), L.UNKNOWN), ({**add(), 'by': ''}, L.NOBODY)):
        wo = {}
        (r,) = core.add_entries(wo, [bad], adds, '')
        assert r['why'] == why and not wo and core.fix(why, 9) != why
    other = {**t['offer'], 'places': t['offer']['places'][::-1]}
    assert L.sha(other) != t['sha']  # "p2" would be another place


def test_leaving_it_is_recorded_and_asked_again_when_it_changes(late):
    (t,) = L.addable(L.rows(late['moves']))
    now = leftasis.offers({L.KIND: [t]})
    left = leftasis.draft({t['id']: {'sha': t['sha'], 'by': 'Kim', 'on': '2026-12-26'}})
    (r,) = leftasis.record(left, now)
    assert (r['kind'], r['page'], r['by']) == ('move_text', 3, 'Kim') and leftasis.record(
        left, {t['id']: {**now[t['id']], 'sha': 'x'}}
    ) == []


def test_the_card_of_a_late_text(late, tmp_path, monkeypatch):
    (t,) = L.addable(L.rows(late['moves']))
    none = {**t, 'id': 'add:move_text:x', 'target': 'x', 'offer': {**t['offer'], 'places': [], 'suggested': None}}
    first, chosen, left, bare, nav, words = drawn(
        tmp_path,
        monkeypatch,
        items=[],
        addable={L.KIND: [t, none]},
        img_sizes={'review_pages/page_003.png': [600, 800]},
        say="""(() => { const [t, n] = LATE, a = ltCard(t);
        state.reviewer = "Kim"; state.additions.push({ kind: "move_text", target: t.target, value: { sha: t.sha, place: "p1" }, by: "Kim" }); const b = ltCard(t), w = approvalsLine().join(" "), two = TW_OWN.move_text({ place: "p1" }, null, t.id);
        leave(t); nav(); return [a, b, ltCard(t), ltCard(n), els.navList.innerHTML, w + " | " + two]; })()""",
    )
    assert (
        'PDF 3 · Text Read Late</h3>' in first
        and first.count('type="radio"') == 2
        and re.search(r'value="p2" checked', first)
        and '(where it is printed)' in first
        and '<i style="left:' in first
        and 'read only after PDF 9' in first
        and 'Not decided yet' in first
        and '>Clear choice<' not in first
    )
    assert (
        'Choice: it is read before the paragraph' in chosen
        and re.search(r'value="p1" checked', chosen)
        and '>Clear choice<' in chosen
        and 'Left where it is read now.' in left
        and 'data-lt="leave" aria-pressed="true"' in left
    )
    assert (
        'data-lt="move"' not in bare
        and 'data-lt="leave"' in bare
        and "can't be moved here" in bare
        and 'Text Read Late' in nav
    )
    assert '1 text read late will be read at the place that was chosen.' in words and words.endswith(
        '| Read before the paragraph “Third page of the story ends here.” on PDF 3'
    )


def test_an_edited_copy_lists_a_moved_text(tmp_path):
    src = inspect.getsource(carryover)
    assert 'parent_wo.get(latetext.KEY)' in src and '"Text Read Late" lists it' in src


# ------------------------------------------------------------------ F4a: a heading in the same paragraph as its text
def line(o, text, **k):
    return {'obj': o, 'page': 4, 'label': None, 'text': text, 'box': [70, 100, 200, 112], 'vis': [0, 0, 600, 800], **k}


def test_a_heading_to_be_separated_is_shown_with_the_text_after_it(tmp_path, monkeypatch):
    rows = [
        line(
            '5 0',
            'RED CANOE',
            joined=True,
            on=False,
            cut='between',
            after='The first canoe was red',
            note=headgroups.SEPARATED,
        ),
        line('6 0', 'BLUE CANOE', joined=True, on=False, cut='inside', after='It was blue', why=headgroups.NOT_SAFE),
    ]
    t = {
        'id': 'add:heading_group:j5-0',
        'kind': 'heading_group',
        'target': 'j5-0',
        'label': 'x',
        'page': 4,
        'options': ['H1', 'H2', 'H3'],
        'sha': 's',
        'offer': {'kind': 'capitals', 'level': 'H2', 'joined': True, 'lines': rows},
    }
    title, card = drawn(
        tmp_path, monkeypatch, items=[], addable={'heading_group': [t]}, say='[hgTitle(HG[0]), hgCard(HG[0])]'
    )
    assert (
        title == '1 Heading in the Same Paragraph as Its Text, PDF 4'
        and card.count('type="checkbox"') == 1
        and ' checked' not in card
        and 'separated from it: “The first canoe was red”' in card
        and 'Text after it: “It was blue”' in card
    )
    assert headgroups.NOT_SAFE.replace("'", '&#39;') in card or headgroups.NOT_SAFE in card
    assert card.count('Select it to separate the two') == 1


def test_a_separated_heading_is_a_new_heading_with_its_own_words(tmp_path):
    """Not the paragraph with another tag: the check of the levels names the heading alone."""
    R = str(tmp_path)
    os.makedirs(os.path.join(R, '_audit'))
    whole = 'RED CANOE The first canoe was red.'
    core.save(
        os.path.join(R, '_audit', headgroups.FILE),
        {
            'pages': 9,
            'lines': [
                {'obj': '3 0', 'page': 1, 'text': 'The Harbor', 'level': 'H1', 'style': 'H1'},
                {
                    'obj': '5 0',
                    'page': 4,
                    'text': 'RED CANOE',
                    'level': None,
                    'style': 'P',
                    'joined': True,
                    'cut': 'between',
                },
            ],
        },
    )
    digest = {'headings': [], 'suspect_paras': [{'obj': '5 0', 'page': 4, 'text': whole, 'style': 'P'}]}
    wo = {
        'heading_groups': [
            {
                'id': 'j5-0',
                'level': 'H3',
                'lines': [
                    {'obj': '5 0', 'page': 4, 'text': 'RED CANOE', 'cut': 'between', 'by': 'Kim', 'on': '2026-12-26'}
                ],
            }
        ]
    }
    assert [(h['level'], h['text']) for h in core.heads_of(R, wo, digest)] == [(1, 'The Harbor'), (3, 'RED CANOE')]
    assert [(h['level'], h['text']) for h in core.heads_of(R, {}, digest) or []] == []
