"""What a reopened review says about the finished PDF (review/notices.py): only about the very file that the record describes, on the page and
nowhere in the choices. And the spaces the pipeline adds to spoken text itself, which are never an answer to a card."""

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

import pagerun
import pytest
from lxml import html as lxml_html
from lib import reportlocal
from ports import serving
from review import core, notices, server
from review import sessions as S
from test_band_whole_lines import report
from test_decorative_captions import GROUP, Book, done, hide
from test_final_heading_report import opening
from test_hyphens import run
from test_review_sessions import run_folder, up

TOUCH = [['One', 'Two']]
HEADINGS = [
    {'page': 7, 'lines': ['CHAPTER 1', 'One'], 'text': 'CHAPTER 1One', 'touching': TOUCH},
    {'page': 3, 'lines': ['CHAPTER 2', 'Two'], 'text': 'CHAPTER 2Two', 'touching': TOUCH},
    {'page': 9, 'lines': ['CHAPTER 3', 'Three'], 'text': 'CHAPTER 3 Three', 'touching': []},
]
CAPTIONS = [{'obj': '5 0', 'page': 4, 'text': 'A bird'}]
SECTIONS = [
    {'key': 'headings', 'anchor': 'heading-corrections'},
    {'key': 'decorative-captions', 'anchor': 'captions-now'},
]


def finished(tmp_path, session='001', **changes):
    """A finished run whose record describes the PDF beside it."""
    R, rec, _, _ = run_folder(tmp_path)
    rec['document']['output_sha256'] = S.sha_file(os.path.join(R, 'book_remediated.pdf'))
    rec['review'] = {'session': session}
    rec['apply'] = {'joined_headings': HEADINGS, 'decorative_captions': CAPTIONS}
    rec['sections'] = SECTIONS
    rec.update(changes)
    S.save(os.path.join(R, 'record.json'), rec)
    return R, rec


def said(R, **session):
    data = {'items': [], 'session': {'key': 'abc:002', 'id': '002', 'reopened': True, **session}}
    S.add_names(R, data)
    return data['session'][notices.JOINED], data['session'][notices.CAPTIONS]


def test_the_notices_name_the_result_that_is_there(tmp_path):
    R, rec = finished(tmp_path)
    sha = rec['document']['output_sha256']
    assert said(R) == (
        {'sha256': sha, 'version': 'session 1', 'count': 2, 'pages': [3, 7], 'anchor': 'heading-corrections'},
        {'sha256': sha, 'version': 'session 1', 'count': 1, 'pages': [4], 'anchor': 'captions-now'},
    )


def test_a_first_review_and_ocr_only_say_nothing(tmp_path):
    R, _ = finished(tmp_path)
    assert said(R, reopened=False, first=True) == (None, None)
    only = {'items': []}
    S.add_names(R, only)
    S.read_anew(R, R, only)
    assert 'session' not in only


@pytest.mark.parametrize(
    'sections, joined, captions',
    [
        (SECTIONS, 'heading-corrections', 'captions-now'),
        ([], '', ''),
        (None, '', ''),
        ('damaged', '', ''),
        ([*SECTIONS, *SECTIONS], '', ''),
        ([{'key': 'headings', 'anchor': 'a b#ʻ'}], 'a b#ʻ', ''),
        ([*SECTIONS, SECTIONS[1]], 'heading-corrections', ''),
        ([SECTIONS[0], {'key': 'decorative-captions'}], 'heading-corrections', ''),
        ([None, 'x', {'key': 'decorative-captions', 'anchor': 7}, SECTIONS[1]], '', 'captions-now'),
    ],
)
def test_the_link_goes_to_the_one_section_or_to_the_report(tmp_path, sections, joined, captions):
    R, _ = finished(tmp_path, sections=sections)
    a, b = said(R)
    assert (a['anchor'], b['anchor']) == (joined, captions)


def replaced(R, rec):
    with open(os.path.join(R, 'book_remediated.pdf'), 'wb') as f:
        f.write(b'new result')  # as long as the old one


def swapped_with_its_times(R, rec):
    path = os.path.join(R, 'book_remediated.pdf')
    at = os.stat(path)
    with open(path + '.new', 'wb') as f:
        f.write(b'new result')
    os.utime(path + '.new', ns=(at.st_atime_ns, at.st_mtime_ns))
    os.replace(path + '.new', path)


def other_session(R, rec):
    os.makedirs(S.P(R)['sessions'], exist_ok=True)
    S.save(
        os.path.join(S.P(R)['sessions'], '001.json'),
        {'id': '001', 'status': 'applied', 'version': {'pdf_sha256': 'b' * 64}},
    )
    touch(R, rec)


def touch(R, rec):
    S.save(os.path.join(R, 'record.json'), rec)


def damaged_session(R, rec):
    os.makedirs(S.P(R)['sessions'], exist_ok=True)
    with open(os.path.join(S.P(R)['sessions'], '001.json'), 'w') as f:
        f.write('{"id": "0')
    touch(R, rec)


def record(change):
    def go(R, rec):
        rec = copy.deepcopy(rec)
        change(rec)
        touch(R, rec)

    return go


def raw(text):
    def go(R, rec):
        with open(os.path.join(R, 'record.json'), 'w') as f:
            f.write(text)

    return go


GONE = {
    'replaced': replaced,
    'replaced, same times': swapped_with_its_times,
    'removed': lambda R, rec: os.remove(os.path.join(R, 'book_remediated.pdf')),
    'no record': lambda R, rec: os.remove(os.path.join(R, 'record.json')),
    'cut-off record': raw('{"document": {'),
    'a list for a record': raw('[]'),
    'no sha': record(lambda r: r['document'].pop('output_sha256')),
    'empty sha': record(lambda r: r['document'].update(output_sha256='')),
    'another sha': record(lambda r: r['document'].update(output_sha256='a' * 64)),
    'no output': record(lambda r: r['document'].pop('output')),
    'a path out of the folder': record(lambda r: r['document'].update(output='../run/book_remediated.pdf')),
    'document is text': record(lambda r: r.update(document='x')),
    'another session record': other_session,
    'a damaged session record': damaged_session,
}


@pytest.mark.parametrize('how', GONE)
@pytest.mark.parametrize('seen_before', [False, True])
def test_a_result_that_is_not_the_recorded_one_has_no_notice(tmp_path, how, seen_before):
    """Also when the notices were read, and kept, just before."""
    R, rec = finished(tmp_path)
    data = {'items': [], 'session': {'key': 'abc:002', 'id': '002', 'reopened': True}}
    if seen_before:
        S.read_anew(S.P(R)['dir'], R, data)
        assert data['session'][notices.JOINED] and data['session'][notices.CAPTIONS]
    GONE[how](R, rec)
    S.read_anew(S.P(R)['dir'], R, data)
    assert (data['session'][notices.JOINED], data['session'][notices.CAPTIONS]) == (None, None)


@pytest.mark.parametrize(
    'apply',
    [
        None,
        'x',
        [],
        {},
        {'joined_headings': 'x', 'decorative_captions': {'a': 1}},
        {'joined_headings': [None, 3], 'decorative_captions': [None, 'x', {}]},
    ],
)
def test_a_log_without_such_rows_has_no_notice(tmp_path, apply):
    assert said(finished(tmp_path, apply=apply)[0]) == (None, None)


def test_a_new_result_brings_its_own_notice(tmp_path):
    R, rec = finished(tmp_path)
    assert said(R)[0]['count'] == 2
    replaced(R, rec)
    assert said(R) == (None, None)
    new = copy.deepcopy(rec)
    new['document']['output_sha256'] = S.sha_file(os.path.join(R, 'book_remediated.pdf'))
    new['review'], new['apply'] = {'session': '002'}, {'joined_headings': HEADINGS[:1]}
    touch(R, new)
    joined, captions = said(R)
    assert (joined['version'], joined['count'], joined['sha256'], captions) == (
        'session 2',
        1,
        new['document']['output_sha256'],
        None,
    )


def test_the_sessions_own_record_is_read_each_time(tmp_path, monkeypatch):
    """Only the session's file changes: the record and the PDF stay as they are, and what was read from them stays kept."""
    R, rec = finished(tmp_path)
    own = os.path.join(S.P(R)['sessions'], '001.json')
    os.makedirs(os.path.dirname(own), exist_ok=True)
    files = [os.path.join(R, name) for name in ('record.json', 'book_remediated.pdf')]
    marks = [notices._mark(f) for f in files]
    sha = rec['document']['output_sha256']
    read = []
    real = notices.sha256_file
    monkeypatch.setattr(notices, 'sha256_file', lambda path: (read.append(path), real(path))[1])

    def session(version=None):
        S.save(own, {'id': '001', 'status': 'applied', **({'version': version} if version is not None else {})})

    there = said(R)
    assert there[0] and there[1]
    steps = [
        (lambda: session(), there),
        (lambda: session({'pdf_sha256': 'b' * 64}), (None, None)),
        (lambda: session({'pdf_sha256': sha}), there),
        (lambda: session({'pdf_sha256': ''}), (None, None)),
        (lambda: session({'pdf_sha256': [sha]}), (None, None)),
        (lambda: session('x'), (None, None)),
        (lambda: open(own, 'w').write('{"id": "0'), (None, None)),
        (lambda: session({'pdf_sha256': sha}), there),
        (lambda: os.remove(own), there),
    ]
    for change, want in steps:
        change()
        assert said(R) == want
    assert [notices._mark(f) for f in files] == marks and len(read) == 1  # the PDF itself was read once


def test_a_conflict_seen_first_does_not_stay(tmp_path):
    R, rec = finished(tmp_path)
    sha = rec['document']['output_sha256']
    asked = {'v': ('session 1', 'b' * 64)}
    ask = lambda: notices.now(R, lambda _record: asked['v'])
    assert ask() == notices.none()
    asked['v'] = ('session 1', sha)
    assert ask()[notices.JOINED]['version'] == 'session 1' and ask()[notices.CAPTIONS]
    asked['v'] = ('session 2', None)
    assert {ask()[key]['version'] for key in (notices.JOINED, notices.CAPTIONS)} == {'session 2'}
    asked['v'] = ('session 2', 'b' * 64)
    assert ask() == notices.none()


def test_what_is_kept_is_not_the_callers_to_change(tmp_path):
    R, _ = finished(tmp_path)
    said(R)[0]['count'] = 99
    said(R)[0]['pages'].append(99)
    assert said(R)[0]['count'] == 2 and said(R)[0]['pages'] == [3, 7]


def test_the_open_page_asks_again_at_each_load_and_the_choices_never_hold_a_notice(tmp_path):
    R, rec = finished(tmp_path)
    S.check_basis(R, rec)
    p = S.P(R)
    data = {
        'book': 'book.pdf',
        'run': 'run',
        'pages': 5,
        'pdf': '',
        'groups': core.GROUPS,
        'levels': core.LEVELS,
        'add_kinds': core.ADD_KINDS,
    }
    S.save(
        p['items'], {**data, 'items': [], 'addable': {}, 'session': {'key': 'abc:002', 'id': '002', 'reopened': True}}
    )
    out = {}
    t = serving(lambda port: out.update(v=server.serve(p['dir'], '2026-10-27', port, open_browser=False, run_dir=R)))
    up(t.port)

    def call(path, body=None):
        r = urllib.request.Request(
            f'http://127.0.0.1:{t.port}{path}',
            data=None if body is None else json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'Host': f'127.0.0.1:{t.port}'},
        )
        with urllib.request.urlopen(r) as f:
            return f.read().decode()

    def session():
        return json.loads(re.search(r'const DATA = (\{.*?\});\n', call('/'), re.S).group(1))['session']

    choices = {'reviewer': 'Kim', 'decisions': {}, 'additions': []}
    assert session()[notices.JOINED]['count'] == 2
    with_notice = json.loads(call('/save', choices))
    replaced(R, rec)
    assert session()[notices.JOINED] is session()[notices.CAPTIONS] is None
    without = json.loads(call('/save', choices))
    assert {k: v for k, v in with_notice.items() if k != 'base'} == {k: v for k, v in without.items() if k != 'base'}
    end = {**choices, 'accept_unreviewed': True}
    answer = json.loads(call('/finish', end))
    if answer.get('needs') == 'gaps':
        answer = json.loads(call('/finish', {**end, 'gaps_ack': {g['id']: 'later' for g in answer['gaps']}}))
    assert answer['finished'], answer
    t.join(5)
    assert out['v']
    told = (notices.JOINED, notices.CAPTIONS, rec['document']['output_sha256'][:16])
    written = [f for f in os.listdir(p['dir']) if f.endswith('.json') and f != os.path.basename(p['items'])]
    assert 'review_decisions.json' in written and 'workorder.json' in written
    for name in written:
        with open(os.path.join(p['dir'], name), encoding='utf-8') as f:
            text = f.read()
        assert not [n for n in told if n in text], name


# ------------------------------------------------------------------ from the PDF to the notice, with nothing written by hand in between
def a_joined_heading(tmp_path, monkeypatch):
    """A heading of one word on each line: no space stands anywhere in it, so none is added and a person listens to it."""
    log, out = opening(tmp_path, monkeypatch, ['Preface', 'Boats'])
    return tmp_path / 'book.pdf', log, out


def captions_of_hidden_icons(tmp_path, monkeypatch):
    book = Book(tmp_path / 'book.pdf', [GROUP], [GROUP])
    return book.path, *done(tmp_path, monkeypatch, book, hide(*book.of('Figure')))


@pytest.mark.parametrize(
    'make, key, count, pages, link',
    [
        (a_joined_heading, notices.JOINED, 1, [2], 'Listen to 1 joined heading'),
        (captions_of_hidden_icons, notices.CAPTIONS, 2, [1, 2], 'See the captions'),
    ],
)
def test_the_notice_of_a_real_result_leads_to_its_section(tmp_path, monkeypatch, make, key, count, pages, link):
    """apply.py, verify.py and report.py make the result; the notice reads its record, and its link has a place in that very report."""
    path, log, out = make(tmp_path, monkeypatch)
    run('verify.py', path, out)
    with open(f'{out}.verify.json', encoding='utf-8') as f:
        checks = json.load(f)
    (tmp_path / 'r').mkdir()
    report(tmp_path / 'r', [], log, checks=checks)
    R = tmp_path / 'r' / 'run'
    shutil.copyfile(out, R / 'b.pdf')
    script = os.path.join(os.path.dirname(core.__file__), os.pardir, 'report.py')
    again = [sys.executable, script, str(R), str(tmp_path / 'r' / 'audit'), '--keep']
    subprocess.run(again, check=True, capture_output=True)

    found = dict(zip((notices.JOINED, notices.CAPTIONS), said(str(R)), strict=True))
    note = found.pop(key)
    assert list(found.values()) == [None]
    assert (note['count'], note['pages'], note['sha256']) == (count, pages, S.sha_file(out))
    page = lxml_html.fromstring((R / 'review.html').read_text(encoding='utf-8'))
    (section,) = page.xpath('//*[@id=$id]', id=note['anchor'])
    text = section.text_content()
    assert ('PrefaceBoats' if key == notices.JOINED else GROUP[1][1][1]) in text
    assert [a.get('href') for a in page.xpath('//p[@class="advisory-note"]/a') if a.text_content() == link] == [
        f'#{note["anchor"]}'
    ]


# ------------------------------------------------------------------ the page
@pytest.fixture(scope='module')
def book(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('REVIEW_DRYRUN', 'off')
        patch.setenv('VERAPDF', 'off')
        return pagerun.served(tmp_path_factory.mktemp('book'))


LOOK = """await page.wait(3); const part = id => { const e = document.getElementById(id); return e.hidden ? null : [e.textContent, e.querySelectorAll('a').map(a => a.getAttribute('href')), !!e.querySelector('.fin-note') && !e.querySelector('.fin-note').closest('details'),
  document.getElementById(e.getAttribute('aria-labelledby'))?.textContent]; }; return [part('joined-labels'), part('caption-note'), document.querySelectorAll('nav a').map(a => a.textContent).filter(t => /Joined|Captions of/.test(t)), tw_(state), page.text('#progress')];"""


def look(book, tmp_path, labels=0, after='', **notes):
    page, data = book
    note = {'sha256': 'c' * 64, 'version': 'session 1', 'count': 1, 'pages': [4], 'anchor': 'a b#ʻ'}
    said_ = {
        k: None if v is None else {**note, **v}
        for k, v in {'joined_heading_check': None, 'decorative_caption_note': None, **notes}.items()
    }
    rows = [
        {
            'id': f'add:label_join:{i}',
            'target': f'{i}',
            'label': f'CHAPTER {i}',
            'into': 'A Title',
            'page': i,
            'text': f'CHAPTER {i} A Title',
        }
        for i in range(1, labels + 1)
    ]
    data = {
        **data,
        'session': {'key': 'abc:002', 'id': '002', 'reopened': True, **said_},
        'addable': {**data['addable'], **({'label_join': rows} if rows else {})},
    }
    return pagerun.run(tmp_path, page, data, 'const tw_ = s => JSON.stringify(s);' + after + LOOK)


def test_the_joined_headings_are_named_without_any_label_listed(book, tmp_path):
    joined, captions, links, state, _ = look(book, tmp_path, joined_heading_check={'count': 2, 'pages': [3, 7]})
    assert joined[0].startswith(
        'Joined HeadingsIn the finished PDF for session 1, listen to 2 joined headings. Changes in this review are not in that PDF.'
    )
    assert joined[1:] == [['/result/review.html#a%20b%23%CA%BB'], True, 'Joined Headings']
    assert captions is None and links == ['Joined Headings'] and 'joined_heading' not in state


@pytest.mark.parametrize('count, words', [(1, 'listen to 1 joined heading.'), (14, 'listen to 14 joined headings.')])
def test_the_number_of_joined_headings_is_said_as_people_say_it(book, tmp_path, count, words):
    assert words in look(book, tmp_path, joined_heading_check={'count': count})[0][0]


def test_with_labels_listed_the_notice_stands_above_the_closed_list(book, tmp_path):
    joined = look(book, tmp_path, labels=3, joined_heading_check={'count': 2})[0]
    assert joined[2] and joined[3] == 'Chapter Labels and Their Titles (3)'
    assert joined[0].index('listen to 2 joined headings') < joined[0].index('All Labels and Titles')


@pytest.mark.parametrize(
    'count, words',
    [
        (
            1,
            '1 caption of a hidden decorative picture is now an ordinary paragraph, and screen readers still read it. '
            "No action is required unless it starts a section. In that case, set its heading level in the PDF's tags.",
        ),
        (
            2,
            '2 captions of hidden decorative pictures are now ordinary paragraphs, and screen readers still read them. '
            "No action is required unless one of them starts a section. In that case, set its heading level in the PDF's tags.",
        ),
        (
            1234,
            '1,234 captions of hidden decorative pictures are now ordinary paragraphs, and screen readers still read them. '
            "No action is required unless one of them starts a section. In that case, set its heading level in the PDF's tags.",
        ),
    ],
)  # the report's own message, word for word
def test_captions_of_hidden_pictures_are_only_told(book, tmp_path, count, words):
    joined, captions, links, state, progress = look(
        book, tmp_path, decorative_caption_note={'count': count, 'anchor': 'decorative-captions'}
    )
    assert joined is None and links == ['Captions of Hidden Pictures'] and words == reportlocal.made_ordinary(count)
    assert (
        f'In the finished PDF for session 1, {words} Changes in this review are not in that PDF.On PDF 4.'
        in captions[0]
    )
    assert captions[1:] == [['/result/review.html#decorative-captions'], True, 'Captions of Hidden Pictures']
    assert progress == look(book, tmp_path)[4] and 'caption_note' not in state


def test_no_notice_leaves_no_trace_and_no_path_or_fingerprint_is_shown(book, tmp_path):
    assert look(book, tmp_path)[:3] == [None, None, []]
    both = look(book, tmp_path, joined_heading_check={'anchor': ''}, decorative_caption_note={'version': '<b>x</b>'})
    assert both[0][1] == ['/result/review.html'] and '<b>x</b>' in both[1][0]
    assert 'c' * 8 not in json.dumps(both[:3]) and '/Users/' not in json.dumps(both[:3])


def test_a_notice_without_its_own_section_opens_the_whole_report(book, tmp_path):
    got = look(book, tmp_path, joined_heading_check={'anchor': ''}, decorative_caption_note={'anchor': ''})
    assert got[0][1] == got[1][1] == ['/result/review.html']


def test_after_finish_the_notices_stay_without_their_links(book, tmp_path):
    got = look(
        book,
        tmp_path,
        joined_heading_check={},
        decorative_caption_note={},
        after='finished = true; renderLabelJoins(); renderCaptionNote();',
    )
    assert got[0][1] == got[1][1] == [] and 'listen to 1 joined heading.' in got[0][0]


# ------------------------------------------------------------------ spaces the pipeline adds to spoken text itself
LOCAL = [{'source': 'local'}, {'outcome': 'join_space'}, {'source': 'local', 'outcome': 'join_space'}]


@pytest.mark.parametrize('mark', LOCAL)
@pytest.mark.parametrize('where', ['items', 'accepted_different'])
@pytest.mark.parametrize('first', [False, True])
def test_a_space_the_pipeline_added_is_no_answer_to_a_card(tmp_path, mark, where, first):
    """Alone it says nothing on the card; beside the AI's own spoken text of the same element, the AI's is shown, in either order."""
    own = {
        'obj': '9 0',
        'outcome': 'narrowed',
        'groups': [{'printed': 'ChaPter 6', 'spoken': 'Chapter 6 '}],
        'role': 'heading',
    }
    local = {**own, 'groups': [{'printed': 'One', 'spoken': 'One '}], **mark}
    cards = [{'key': 'actual_text', 'context': {'obj': '9 0', 'placed': 'an older text'}}]
    done = tmp_path / 'done'
    done.mkdir()

    def placed(rows):
        log = (
            {'spoken_text': {'items': rows}}
            if where == 'items'
            else {'actual_text_checked': {'accepted_different': rows}}
        )
        (done / 'record.json').write_text(json.dumps({'apply': log}))
        core.mark_spoken(cards, str(tmp_path / 'review'), str(done))
        return cards[0]['context'].get('placed')

    assert placed([local]) is None
    assert placed([local, own] if first else [own, local]) == 'Applied to “ChaPter 6” only' == placed([own])
