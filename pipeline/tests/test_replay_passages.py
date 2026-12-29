"""test_replay_passages.py: a saved Hawaiian page reading used again when the part of the page it is for may have changed (#227;
lib/replay.py scope, checklist 3.1; docs/batch-runs.md).

    python -m pytest tests/test_replay_passages.py -q

Made-up words and pictures, no model. exact: another part of the page is refused before anything is applied, by its page number.
compare: the reading may serve today's part of the same picture only, the change is said, and what the reading was first made for
goes on to the next saved bundle. Nothing known about the part is never called the same, and never makes it wider."""

import json, os
import pytest
from PIL import Image
import name_languages as N
from lib import pagereads as G, replay as RP
import test_haw_wiring as W
import test_pagereads as P
import test_replay as T

load, dump = T.load, T.dump
OCR = [w for line in W.LINES for w in line]
LINE, SHORT, LATE = G.passage_record(OCR, 4, 9), G.passage_record(OCR, 4, 6), G.passage_record(OCR, 10, 12)
WHOLE = None
ALL = [1, 5, 9, 11, 12]  # the OCR words a whole-page reading changes
no_inherited_settings = T.no_inherited_settings


def listing(A, passages, page=2):
    """The audit's list as it would be when this page is chosen whole (None), for these passages, or not at all ('gone')."""
    d = load(A / 'page_reads.json')
    if passages == 'gone':
        d['pages'] = [x for x in d['pages'] if x['page'] != page]
    for x in d['pages']:
        if x['page'] == page:
            x.pop('passages', None)
            if passages is not None:
                x['passages'] = passages
    dump(A / 'page_reads.json', d)


class Book:
    """A finished run whose page 2 was read for `then`, sealed and exported, and the audit of today."""

    def __init__(self, t, monkeypatch, then, how='sealed'):
        self.monkeypatch = monkeypatch
        self.t, self.src, self.A, self.n = t, t / 'a.pdf', T.audit(t / 'audit'), 0
        self.src.write_bytes(b'pdf a')
        listing(self.A, then)
        self.rec = T.record(self.A, self.src)
        for x in [*self.rec['workorder']['page_readings'], *self.rec['page_reads']['pages']]:
            if x['page'] == 2 and then is not None:
                x['passages'] = then
        for x in self.rec['workorder']['page_readings']:
            if x['page'] == 2:
                x['text'] = W.TEXT
        self.rec['saved_steps'] = RP.seal(self.rec, self.A)
        if how == 'before scopes':  # older than the pixel hash's version too
            self.rec['saved_steps']['selection'].pop('scopes')
            self.rec['saved_steps'].pop('pixel_version')
        if how == 'no seal':
            self.rec.pop('saved_steps')
        self.reply = t / 'a.txt'
        RP.export(self.rec, self.reply)
        self.first = load(f'{self.reply}.meta.json')['saved_steps']

    def use(self, mode):
        """What run_api.sh does with the saved reply, in a fresh run folder -> the plan."""
        for k in (
            'REPLAY_MODE',
            'REPLAY_REQUIRED',
            'LANG_REPLY',
            'PAGES_REPLY',
            'PAGE_READS',
            'LANG_TAGS',
            *RP.OPTIONS,
        ):
            self.monkeypatch.delenv(k, raising=False)
        self.n += 1
        self.R = self.t / f'run{self.n}'
        self.R.mkdir()
        dump(self.R / 'workorder.json', {})
        self.monkeypatch.setenv('REPLAY_MODE', mode)
        for k, v in RP.settings(str(self.reply), self.src, self.R):
            if v:
                self.monkeypatch.setenv(k, v)
        RP.verify(str(self.reply), self.src, self.A, self.R)
        RP.restore_pages(os.environ['PAGES_REPLY'], self.R)
        return RP.plan(self.R)

    def refused(self, mode, *says):
        with pytest.raises(ValueError) as e:
            self.use(mode)
        assert all(s in str(e.value) for s in says), str(e.value)
        assert (
            load(self.R / 'workorder.json') == {} and not (self.R / 'page_reads_run.json').exists()
        )  # nothing was applied

    def item(self):
        return next((x for x in load(self.R / 'workorder.json').get('page_readings') or [] if x['page'] == 2), None)

    def changed(self):
        return sorted(G.word_changes(OCR, self.item())[0]) if self.item() else None

    def export_again(self):
        """The record of that replay, exported: the next generation's bundle."""
        pr = load(self.R / 'page_reads_run.json')
        rec = {
            **self.rec,
            'workorder': load(self.R / 'workorder.json'),
            'page_reads': {**pr, 'pages': [{k: v for k, v in x.items() if k != 'text'} for x in pr['pages']]},
        }
        rec['saved_steps'] = RP.seal(rec, self.A, RP.plan(self.R))
        self.reply = self.t / f'again{self.n}.txt'
        RP.export(rec, self.reply)
        return load(f'{self.reply}.meta.json')['saved_steps']


@pytest.fixture
def made(tmp_path, monkeypatch):
    return lambda then, how='sealed': Book(tmp_path, monkeypatch, then, how)


CASES = [
    ('whole page to a passage', WHOLE, [LINE], [5, 9], 'the whole page and is now for 1 passage'),
    ('passage to the whole page', [LINE], WHOLE, ALL, '1 passage and is now for the whole page'),
    ('a shorter passage', [LINE], [SHORT], [5], 'other words of the page'),
    ('another passage', [LINE], [LATE], [11, 12], 'other words of the page'),
    ('one more passage', [LINE], [LINE, LATE], [5, 9, 11, 12], '1 passage and is now for 2 passages'),
]
EACH = pytest.mark.parametrize('then, now, words, says', [c[1:] for c in CASES], ids=[c[0] for c in CASES])


@pytest.mark.parametrize('mode', ['exact', 'compare'])
@pytest.mark.parametrize(
    'part, words',
    [(WHOLE, ALL), ([LINE], [5, 9]), ([SHORT, LATE], [5, 11, 12])],
    ids=['whole', 'a passage', 'two passages'],
)
def test_the_same_part_is_used_as_it_was(made, mode, part, words):
    b = made(part)
    p = b.use(mode)
    assert 'hale' not in json.dumps(b.first) and 'aina' not in json.dumps(b.first)  # the seal holds hashes, no text
    assert (
        p['pages']['2']['status'] == 'same'
        and b.changed() == words
        and b.item().get('passages') == part
        and not RP.counts(p)
    )


@EACH
def test_exact_refuses_another_part_by_its_page_and_applies_nothing(made, then, now, words, says):
    b = made(then)
    listing(b.A, now)
    b.refused('exact', 'PDF 2: the reading was for', says, 'REPLAY_MODE=compare')


@EACH
def test_compare_uses_the_reading_for_todays_words_only_and_says_so(made, then, now, words, says):
    b = made(then)
    listing(b.A, now)
    p = b.use('compare')
    assert p['pages']['2']['status'] == 'rescoped' and b.changed() == words and b.item().get('passages') == now
    told = ' '.join(RP.words(p))
    assert (
        'PDF 2 (for' in told
        and 'another part of their page' in told
        and 'Nothing the AI was shown has changed' not in told
    )
    heard = N.spoken_of(load(b.R / 'workorder.json'), None)['pages'][
        2
    ]  # the language step hears the words apply.py writes
    assert sorted(G.word_changes(OCR, heard)[0]) == words


def test_a_page_no_longer_chosen_is_refused_or_left_out(made):
    b = made([LINE])
    listing(b.A, 'gone')
    b.refused('exact', 'page selection')
    assert b.use('compare')['pages']['2']['status'] == 'unmatched' and b.item() is None


def test_a_changed_picture_is_never_used_whatever_the_part(made):
    b = made([LINE])
    T.picture(b.A / 'page_reads/2.png', 'orange')
    listing(b.A, [SHORT])
    b.refused('exact', 'REPLAY_MODE=compare')
    assert b.use('compare')['pages']['2']['status'] == 'skipped' and b.item() is None


@pytest.mark.parametrize('then', [WHOLE, [LINE]], ids=['whole page', 'passage'])
def test_a_page_picture_saved_another_way_keeps_its_reading(made, then):
    b = made(then)
    page = b.A / 'page_reads/2.png'
    T.saved_another_way(page)
    for mode in ('exact', 'compare'):
        assert b.use(mode)['pages']['2']['status'] == 'same'
        assert b.changed() == (ALL if then is WHOLE else [5, 9])
    T.one_pixel(page)
    b.refused('exact', 'page selection')
    assert b.use('compare')['pages']['2']['status'] == 'skipped' and b.item() is None


@pytest.mark.parametrize('then', [WHOLE, [LINE]], ids=['whole page', 'passage'])
def test_an_older_seal_needs_the_page_pictures_own_bytes(made, then):
    b = made(then, 'before scopes')
    assert b.use('exact')['pages']['2']['status'] == 'unbound' and b.item()
    T.saved_another_way(b.A / 'page_reads/2.png')
    b.refused('exact', 'page selection')
    assert b.use('compare')['pages']['2']['status'] == 'skipped' and b.item() is None


def test_two_pages_with_one_picture_keep_their_own_parts(made, tmp_path):
    """The same picture on pages 2 and 3, each read for other words: a part is bound to its page, never to its picture."""
    b = made([LINE])
    d = load(b.A / 'page_reads.json')
    d['pages'].insert(1, {'page': 3, 'kind': 'haw', 'image': 'page_reads/2.png', 'passages': [LATE]})
    dump(b.A / 'page_reads.json', d)
    rec = T.record(b.A, b.src, pages=(2, 3, 5))
    for x in [*rec['workorder']['page_readings'], *rec['page_reads']['pages']]:
        if x['page'] in (2, 3):
            x['passages'] = [LINE] if x['page'] == 2 else [LATE]
    rec['saved_steps'] = RP.seal(rec, b.A)
    RP.export(rec, b.reply)
    assert {u['status'] for u in b.use('exact')['pages'].values()} == {'same'}
    listing(b.A, [LATE])
    listing(b.A, [LINE], page=3)
    b.refused('exact', 'PDF 2: the reading', 'PDF 3: the reading')


# ------------------------------------------------------------------ what isn't on record
def test_a_seal_from_before_scopes_is_unbound_and_never_same(made, capsys):
    b = made([LINE], 'before scopes')
    p = b.use('exact')
    assert (
        p['pages']['2']['status'] == 'unbound'
        and b.changed() == [5, 9]
        and '1 without a record of which part' in capsys.readouterr().out
    )
    assert (
        'scopes' not in b.export_again()['selection'] and b.use('exact')['pages']['2']['status'] == 'unbound'
    )  # a replay of it claims no more


@pytest.mark.parametrize('how', ['before scopes', 'no seal'])
def test_a_passage_without_a_record_is_never_made_wider_or_moved(made, how):
    for now in (WHOLE, [LATE]):
        b = made([LINE], how) if now is WHOLE else b
        listing(b.A, now)
        b.refused('exact', 'PDF 2', 'not on record')
        assert b.use('compare')['pages']['2']['status'] == 'skipped' and b.item() is None


def test_an_older_whole_page_reading_is_used_for_todays_passage_only(made):
    b = made(WHOLE, 'no seal')
    assert b.use('exact')['pages']['2']['status'] == 'unbound' and b.changed() == ALL  # an older control still works
    listing(b.A, [LINE])
    b.refused('exact', 'PDF 2: for the whole page then, 1 passage now')
    assert b.use('compare')['pages']['2']['status'] == 'rescoped' and b.changed() == [5, 9]


@pytest.mark.parametrize(
    'bad', [[], None, 'x', [{}], [{'text': ' ', 'before': '', 'after': ''}], [{'text': 'na'}], [LINE, 4]], ids=repr
)
def test_a_damaged_part_is_never_used(made, bad):
    b = made([LINE])
    d = load(b.A / 'page_reads.json')
    d['pages'][0]['passages'] = bad
    dump(b.A / 'page_reads.json', d)
    b.refused('exact', "PDF 2: the reading was for 1 passage and is now for a part that isn't recorded")
    assert b.use('compare')['pages']['2']['status'] == 'skipped' and b.item() is None


def test_a_row_that_disagrees_with_its_seal_is_never_used(made):
    b = made([LINE])
    b.rec['page_reads']['pages'][0]['passages'] = [LATE]
    b.rec['saved_steps'] = RP.seal(b.rec, b.A)
    RP.export(b.rec, b.reply)
    b.refused('exact', 'PDF 2', 'missing or damaged')
    assert b.use('compare')['pages']['2']['status'] == 'skipped' and b.item() is None


# ------------------------------------------------------------------ generations
def test_generations_keep_what_the_reading_was_first_made_for(made):
    b = made(WHOLE)
    start = b.first['selection']
    listing(b.A, [LINE])
    for _ in range(3):
        p = b.use('compare')
        assert p['pages']['2'] == {
            'status': 'rescoped',
            'scope': {'passages': [LINE]},
            'why': 'for the whole page then, 1 passage now',
        } and b.changed() == [5, 9]
        assert b.export_again()['selection'] == start and 'passages' not in load(f'{b.reply}.pages.json')['pages'][0]
    b.refused('exact', 'PDF 2: the reading was for the whole page')  # never upgraded to today's part
    listing(b.A, WHOLE)
    assert b.use('exact')['pages']['2']['status'] == 'same' and b.changed() == ALL  # and whole again, it is exact again


def test_a_reading_left_out_once_comes_back_with_its_part(made):
    b = made([LINE])
    kept = (b.A / 'page_reads/2.png').read_bytes()
    T.picture(b.A / 'page_reads/2.png', 'orange')
    b.use('compare')
    assert b.item() is None
    b.export_again()
    (b.A / 'page_reads/2.png').write_bytes(kept)
    assert b.use('exact')['pages']['2']['status'] == 'same' and b.changed() == [5, 9]


# ------------------------------------------------------------------ lines printed twice, and ties in the reading
def test_a_line_printed_twice_is_changed_where_todays_passage_is_or_nowhere(made):
    words = 'ke aina one ke aina two'.split()
    read = {'text': 'ke ʻāina one ke ʻāina two'}
    for passage, want in ((G.passage_record(words, 3, 4), [4]), ({'text': 'ke aina', 'before': '', 'after': ''}, [])):
        b = made(WHOLE) if want else b
        listing(b.A, [passage])
        b.use('compare')
        item = {**read, 'passages': b.item()['passages']}
        assert (
            sorted(G.word_changes(words, item)[0]) == want
        )  # no words around it to tell the two apart: nothing changes


def test_a_tie_in_the_reading_leaves_the_word(made):
    words = 'a na b'.split()
    b = made(WHOLE)
    listing(b.A, [G.passage_record(words, 0, 2)])
    b.use('compare')
    changes, n, _ = G.word_changes(words, {'text': 'a nā nā b', 'passages': b.item()['passages']})
    assert not changes


# ------------------------------------------------------------------ a review stop, and the words written into the PDF
def test_a_part_changed_between_a_review_stop_and_its_resume_is_refused(made):
    b = made([LINE])
    b.use('exact')
    dump(b.R / 'run.json', {'response_from': 'a.txt'})
    dump(b.R / 'workorder.ai.json', load(b.R / 'workorder.json'))
    RP.stop(b.R, b.A, b.src, b.src)
    RP.resume(b.R, b.A, b.src, b.src)
    listing(b.A, [SHORT])
    with pytest.raises(ValueError, match='changed since review stop'):
        RP.resume(b.R, b.A, b.src, b.src)
    listing(b.A, [LINE])
    d = load(b.R / 'run.json')
    d['saved_stop'] = RP.snapshot(b.R, b.A, b.src, b.src, older=True)
    dump(b.R / 'run.json', d)
    RP.resume(b.R, b.A, b.src, b.src)  # a stop made before scopes were recorded goes on


@pytest.mark.parametrize(
    'then, now, spoken',
    [
        (WHOLE, [LINE], ['nā', 'ʻāina']),
        ([LINE], WHOLE, ['nā', 'nā', 'ʻāina', 'ʻāina ', 'nā']),
        ([LINE], [LATE], ['ʻāina ', 'nā']),
    ],  # side by side: a space between (#224)
    ids=['whole to passage', 'passage to whole', 'another passage'],
)
def test_the_pdf_holds_the_marks_of_todays_words_only(made, tmp_path, then, now, spoken):
    b = made(then)
    listing(b.A, now)
    b.use('compare')
    src = P.hawaiian_pdf(str(tmp_path / 'p.pdf'), False, W.drawn())
    wo, out = tmp_path / 'wo.json', tmp_path / 'out.pdf'
    dump(wo, {'schema': 'workorder/0.2', 'page_readings': [{**b.item(), 'page': 1}]})
    P.run('apply.py', src, wo, out)
    P.run('verify.py', src, out)
    assert P.spans(out) == spoken
    v = load(f'{out}.verify.json')
    assert not v.get('pixel_pages_differing') and not v.get('text_pages_changed')


def test_a_whole_run_of_the_pipeline(tmp_path, monkeypatch):
    """run_api.sh from saved answers (its FROM= path): a changed part stops exact before the work order; a comparison writes today's words
    and says so in review.md and the record; that record, exported again, is still for the first part."""
    src = tmp_path / 'book.pdf'
    P.hawaiian_pdf(str(src), False, W.drawn())
    A = tmp_path / 'audit'
    T.subprocess.run(
        [T.sys.executable, 'audit.py', str(src), str(A)], cwd=T.HERE, env=T.env(), check=True, capture_output=True
    )
    (A / 'page_reads').mkdir(exist_ok=True)
    Image.new('RGB', (8, 6), 'green').save(A / 'page_reads/1.png')
    then = {'page': 1, 'kind': 'haw', 'image': 'page_reads/1.png'}
    today = {'rule': 'normal', 'pages': [then]}
    dump(A / 'page_reads.json', today)
    h = RP.sha(src)
    digest = RP.sha(A / 'page_reads/1.png')[:16]
    rec = {
        'raw_reply': '```json\n{"alt": []}\n```',
        'document': {'file': 'book.pdf', 'sha256': h},
        'run': {'model': 'anthropic/claude-sonnet-5.5', 'temperature': 0, 'source': {'sha256': h}},
        'workorder': {'page_readings': [{'page': 1, 'kind': 'haw', 'text': W.TEXT}]},
        'validation_dropped': [],
        'ai_outcome': {'pages': {'why': 'done'}},
        'page_reads': {
            'pages': [{'page': 1, 'kind': 'haw', 'finish': 'stop', 'image_sha256': digest}],
            'input_sha256': h,
            'cost_usd': 0.1,
        },
    }
    rec['saved_steps'] = RP.seal(rec, A)
    RP.export(rec, tmp_path / 'reply.txt')
    (tmp_path / 'witness').mkdir()
    (tmp_path / 'witness/sitecustomize.py').write_text(T.WITNESS)
    book = (tmp_path, src, A, [])
    r = T.run(book, tmp_path / 'same', REPLY=tmp_path / 'reply.txt')
    assert r.returncode == 0, r.stdout + r.stderr
    assert P.spans(next((tmp_path / 'same').glob('*remediated.pdf'))) == ['nā', 'nā', 'ʻāina', 'ʻāina ', 'nā']
    today['pages'] = [{**then, 'passages': [LINE]}]
    dump(A / 'page_reads.json', today)
    r = T.run(book, tmp_path / 'stop', REPLY=tmp_path / 'reply.txt')
    assert r.returncode and 'PDF 1: the reading was for the whole page and is now for 1 passage' in r.stdout + r.stderr
    assert not (tmp_path / 'stop/workorder.json').exists() and not list((tmp_path / 'stop').glob('*remediated.pdf'))
    R = tmp_path / 'compare'
    r = T.run(book, R, REPLY=tmp_path / 'reply.txt', REPLAY_MODE='compare')
    assert r.returncode == 0, r.stdout + r.stderr
    done = load(R / 'record.json')
    assert (
        P.spans(next(R.glob('*remediated.pdf'))) == ['nā', 'ʻāina']
        and done['replay']['pages']['1']['status'] == 'rescoped'
    )
    assert 'PDF 1 (for the whole page then, 1 passage now)' in (R / 'review.md').read_text(encoding='utf-8')
    RP.export(done, tmp_path / 'next.txt')
    assert 'passages' not in load(tmp_path / 'next.txt.pages.json')['pages'][0]
    assert load(tmp_path / 'next.txt.meta.json')['saved_steps']['selection'] == rec['saved_steps']['selection']
