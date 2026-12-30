"""Page numbers that no rule of the AI hides and that the PDF itself proves (#227): an offer of their own, applied automatically, listed with its evidence
and given back with "Decide this yourself" (lib/provennumbers.py, lib/morenumbers.py, lib/autoclear.py). The last part takes a made-up book through the
review server's Finish, apply.py, verify.py and report.py, and once more through "Review Again". No model, no veraPDF, no book content.

    python -m pytest tests/test_proven_numbers.py -q
"""

import json
import os
import re
import sys

import pikepdf
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import autoclear, glance, morenumbers as M, provennumbers, restoreline
from ports import serving
from review import core, server, sessions as S
from scanbook import Book, sha
from test_band_rules import apply
from test_hidden_lines_list import drawn
from test_page_numbers_added import numbered, spoken
from test_review_draft import FINISH, call

PROVEN = [p for p in range(4, 20) if p != 9]
OPEN = 9  # printed larger than the other numbers: a person decides
CARD = f'add:{M.KIND}:{M.PROVEN}'
LEFT = f'add:{M.KIND}:sure'
LINE = 'A Winter Harbor'
DAY = '2026-12-27'


# ------------------------------------------------------------------ made-up offers
def number(page, group='sure', **more):
    return {'page': page, 'text': str(page + 40), 'edge': 'bottom', 'at': 750.0, 'group': group, **more}


def proof():
    return {'version': autoclear.VERSION, 'evidence': ['It counts.']}


def trial(proven=(12, 13), left=(20,), unsure=()):
    offered = (
        [number(p, proven=True) for p in proven] + [number(p) for p in left] + [number(p, 'unsure') for p in unsure]
    )
    return {'offered': offered, 'added': [], 'proof': proof()}


def offers(said):
    return {t['target']: t for t in M.addable(said, {}, {})}


def automatic(ids=(CARD,), **order):
    """The order with what is applied automatically now."""
    M.add_proven(order, M.addable(trial(), {}, {}), ids)
    return order


def test_the_proven_numbers_are_an_offer_of_their_own():
    got = offers(trial(unsure=(25,)))
    assert {k: [n['page'] for n in t['offer']['numbers']] for k, t in got.items()} == {
        M.PROVEN: [12, 13],
        'sure': [20],
        'unsure': [25],
    }
    row = provennumbers.cards(got.values())[CARD]
    assert (
        row['rule'] == autoclear.OPTIONAL
        and row['pages'] == [12, 13]
        and row['adds'] == [CARD]
        and row['evidence'] == ['It counts.']
    )
    assert list(provennumbers.cards(got.values())) == [CARD] and provennumbers.cards(None) == {}


def test_an_offer_with_the_proof_of_another_version_is_a_group_to_decide():
    said = {**trial(), 'proof': {'version': autoclear.VERSION + 1, 'evidence': []}}
    assert provennumbers.cards(M.addable(said, {}, {})) == {}


def test_the_automatic_entry_names_no_person_and_is_no_decision():
    alt = [{'obj': '9 0', 'alt': 'A box'}]
    order = automatic(alt=alt)
    (entry,) = order[M.KEY]
    assert M.automatic(entry) and not entry.get('by') and [n['page'] for n in entry['numbers']] == [12, 13]
    assert M.faulty(entry) == '' and M.faulty({**entry, 'auto': 'yes'}) == M.NOBODY == M.faulty(
        {**entry, 'choice': 'leave'}
    )
    assert (
        M.without_auto(order) == {'alt': alt}
        and glance.n_decisions(order) == 1
        and core.diff({'alt': alt}, order) == []
    )
    assert automatic(ids=()) == {}


def test_only_an_offer_with_its_proof_is_hidden_without_a_person():
    order, dropped = automatic(), []
    M.check_orders(order, M.addable(trial(), {}, {}), lambda *a: dropped.append(a))
    assert len(order[M.KEY]) == 1 and dropped == []
    said = {key: value for key, value in trial().items() if key != 'proof'}
    M.check_orders(order, M.addable(said, {}, {}), lambda *a: dropped.append(a))
    assert not order.get(M.KEY) and [why for *_, why in dropped] == [M.UNKNOWN]


def test_an_automatic_choice_is_not_taken_to_an_edited_pdf():
    mine = {'id': 'n1', 'choice': 'hide', 'numbers': [M.spec(number(20))], 'by': 'Kim', 'on': DAY}
    kept, lost = M.carry([mine, *automatic()[M.KEY]], lambda p: (p, 'text', None))
    assert [e.get('by') for e in kept] == ['Kim'] and not lost


def test_the_finished_pdf_is_held_against_the_record():
    row = {**provennumbers.cards(M.addable(trial(), {}, {}))[CARD], 'id': CARD}
    log = {'page_numbers': {'added': [number(12)], 'by_rule': [number(13)]}}
    assert autoclear.reconcile([row], log, {}) == []
    for less in ({'page_numbers': {'added': [number(12)]}}, {}, None):
        ((card, why),) = autoclear.reconcile([row], less, {})
        assert card == CARD and 'still read' in why


@pytest.mark.parametrize(
    'found, why',
    [
        ({'checked': 2, 'problems': []}, ''),
        ({'checked': 2, 'problems': [{**number(12), 'state': 'read'}]}, '1 of its lines is still read'),
        (
            {'checked': 2, 'problems': [{**number(12), 'state': 'lost'}, {**number(13), 'state': 'lost'}]},
            '2 of its lines are not found in the finished PDF',
        ),
        (
            {'checked': 2, 'problems': [{**number(12), 'state': 'read'}, {**number(13), 'state': 'lost'}]},
            '1 of its lines is still read and 1 of its lines is not found in the finished PDF',
        ),
        ({'checked': 2, 'problems': [{**number(20), 'state': 'read'}]}, ''),  # another number than those of the record
        (
            {'checked': 0, 'problems': [], 'error': 'x'},
            'unknown: its lines could not be looked for in the finished PDF',
        ),
    ],
)
def test_the_finished_pdf_counts_whatever_the_log_says(found, why):
    row = {**provennumbers.cards(M.addable(trial(), {}, {}))[CARD], 'id': CARD}
    log = {'page_numbers': {'added': [number(12), number(13)]}}
    assert autoclear.reconcile([row], log, {'hidden_numbers': found}) == ([(CARD, why)] if why else [])


def test_a_choice_marks_the_offer_as_taken_over_for_good():
    rows = provennumbers.cards(M.addable(trial(), {}, {}))
    assert (
        autoclear.draft({}, rows, {}, [{'kind': M.KIND, 'target': M.PROVEN, 'value': {}}])
        == {CARD: True}
        == autoclear.draft({CARD: True}, rows)
    )
    assert autoclear.draft({}, rows, {}, [{'kind': M.KIND, 'target': 'sure', 'value': {}}]) == {}


@pytest.mark.parametrize('who, why', [({'auto': True}, M.AUTO_CHANGED), ({'by': 'Kim', 'on': DAY}, M.CHANGED)])
def test_a_number_that_is_gone_is_not_said_to_be_approved_unless_it_was(tmp_path, monkeypatch, who, why):
    entry = {
        'id': f'n{M.PROVEN}',
        'rule': 0,
        'choice': 'hide',
        'numbers': [{'page': 12, 'text': '999', 'edge': 'bottom', 'at': 38.0}],
        **who,
    }
    log, _ = apply(tmp_path, numbered(tmp_path), [], monkeypatch, page_numbers=[entry], reviewed_by='Kim')
    (left,) = log['page_numbers']['left']
    assert left['why'] == why and ('approved' in why) == ('by' in who)


# ------------------------------------------------------------------ the page
def test_the_page_lists_the_numbers_as_automatic_and_gives_their_group_back(tmp_path, monkeypatch):
    offered = M.addable(trial(), {}, {})
    say = (
        '(() => { const seen = () => [pnShown().map(t => t.target), els["auto-applied"].hidden, els["auto-applied"].innerHTML, els["page-numbers"].innerHTML, els.autoLine.textContent];'
        f' const first = seen(); state.auto_out = {{ "{CARD}": true }}; persist(); render(); const taken = seen(); return [first, taken, addById["{CARD}"] !== undefined]; }})()'
    )
    first, taken, known = drawn(
        tmp_path, monkeypatch, say=say, addable={M.KIND: offered}, auto=provennumbers.cards(offered), check=None
    )
    assert (
        known
        and first[0] == ['sure']
        and first[1] is False
        and 'Page Numbers without a Rule' in first[2]
        and '>Decide this yourself</button>' in first[2]
    )
    assert first[4] == '1 applied automatically'
    assert taken[0] == [M.PROVEN, 'sure'] and taken[1] is True and '52' in taken[3] and '53' in taken[3]


# ------------------------------------------------------------------ the whole way
class Numbered(Book):
    """A made-up tagged book: a page number at the foot of every page, read aloud on 16 pages, and one line that intake left hidden."""

    def __init__(self, root):
        self.R = os.path.join(str(root), 'run')
        self.pdf = os.path.join(self.R, '_intake', 'intake.pdf')
        os.makedirs(os.path.dirname(self.pdf))
        made = numbered(root, dict.fromkeys(range(4, 20), 'P'))
        with pikepdf.open(made) as pdf:
            page = pdf.pages[OPEN - 1]
            page.Contents = pdf.make_stream(
                page.Contents.read_bytes().replace(b'/F1 10 Tf 290 30', b'/F1 16 Tf 290 30')
            )
            pdf.pages[2].contents_add(
                f'/Artifact <</Type /Pagination>> BDC BT /F1 14 Tf 72 700 Td ({LINE}) Tj ET EMC'.encode()
            )
            pdf.save(self.pdf, deterministic_id=True)
        result = {'pdf': 'intake.pdf', 'sha256': sha(self.pdf)}
        hidden = {'restored': [], 'left': [{'page': 3, 'text': LINE, 'why': 'edge'}], 'crowded': {}}
        core.save(
            self.ij,
            {
                'status': 'done',
                'original': {'file': 'book.pdf', 'sha256': 'a' * 64, 'pages': 30},
                'settings': {},
                'tools': {},
                'result': result,
                'flags': [],
                'review': {},
                'hidden_lines': hidden,
                'summary': 'tagged',
            },
        )
        self.run('audit.py', self.pdf, os.path.join(self.R, '_audit'), '--role=intake')
        core.save(
            os.path.join(self.R, 'workorder.ai.json'),
            {
                'schema': 'workorder/0.2',
                'source': {'file': 'intake.pdf', 'sha256': sha(self.pdf)},
                'decided_by': 'invented',
            },
        )
        core.save(
            os.path.join(self.R, 'run.json'),
            {'model': 'none', 'digest_sha256': sha(os.path.join(self.R, '_audit', 'digest.json'))[:16]},
        )
        S.first_basis(self.R, self.pdf)
        core.prepare(self.R, self.pdf)

    def finish(self, folder):
        """Finish as the page sends it to the review server, which writes review.json and the reviewed work order."""
        t = serving(lambda port: server.serve(folder, DAY, port, open_browser=False, run_dir=self.R))
        self.page = json.loads(re.search(r'const DATA = (\{.*?\});\n', call(t.port, '/')[1].decode(), re.S).group(1))
        gaps = dict.fromkeys(('h1', 'figures_without_alt', 'no_title', 'weak_alt', 'title_kept'), 'later')
        status, said, _ = call(
            t.port,
            '/finish',
            {**FINISH, 'decisions': {}, 'additions': [], 'gaps_ack': gaps, 'accept_unreviewed': True, **self.sent},
        )
        t.join(10)
        assert status == 200 and json.loads(said).get('finished'), said
        return core.load(os.path.join(folder, 'review.json')), core.load(os.path.join(folder, 'workorder.json'))

    def seen(self):
        """(the pages whose number is still read aloud, whether the hidden line is read aloud)."""
        with pikepdf.open(self.pdf_out) as pdf:
            first = [str(k.S) for k in pdf.Root.StructTreeRoot.K[0].K]
        return [p for p in range(4, 20) if 0 in spoken(self.pdf_out, p)], 'H2' in str(first)

    def md(self):
        with open(os.path.join(self.R, 'review.md'), encoding='utf-8') as f:
            return f.read()


@pytest.fixture(scope='module')
def finished(tmp_path_factory):
    """The first review, finished without any choice, applied and reported."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv('VERAPDF', 'off')
        patch.delenv('REVIEW_DRYRUN', raising=False)
        b = Numbered(tmp_path_factory.mktemp('numbers'))
        b.sent = {}
        b.first()
        yield b


def test_finish_hides_what_is_proven_and_leaves_the_rest_to_a_person(finished):
    b = finished
    assert [t['target'] for t in b.page['addable'][M.KIND]] == [M.PROVEN, 'sure'] and b.page['auto'][CARD][
        'pages'
    ] == PROVEN
    assert b.seen() == ([OPEN], False)
    review = b.rec['review']['workorder']
    assert (
        [x['id'] for x in autoclear.of(review)] == [CARD]
        and autoclear.count(review) == 1
        and not autoclear.unproven(review)
    )
    ship = b.rec['glance']['ship'][0]
    assert ship['ok'], ship
    md = b.md()
    assert (
        f'{len(PROVEN)} page numbers hidden automatically, without an individual review' in md
        and '**Applied Automatically (1).**' in md
    )
    assert f'{len(PROVEN)} page numbers hidden, approved by' not in md
    assert (
        f'1 page number still read aloud: offered under "Page Numbers Still Read Aloud" in "Review again", not hidden, on PDF {OPEN}.'
        in md
    )


def test_verify_looks_at_the_numbers_in_the_finished_pdf_itself(finished):
    b = finished
    log = b.rec['apply']
    looked = b.rec['verify']['hidden_numbers']
    assert (looked['checked'], looked['problems']) == (len(PROVEN), [])
    assert sorted(page for page, _edge, _text in looked['covered']) == sorted(PROVEN)

    def states(path, log):
        with pikepdf.open(path) as pdf:
            return {x['page']: x['state'] for x in autoclear.check_numbers(pdf, path, log)['problems']}

    assert states(b.pdf_out, log) == {}
    assert states(b.pdf, log) == dict.fromkeys(PROVEN, 'read')  # the same log beside a PDF that still reads them
    rows = [{**x, 'text': '999'} if x['page'] == 12 else x for x in log['page_numbers']['added']]
    assert states(b.pdf_out, {'page_numbers': {'added': rows}}) == {12: 'lost'}
    assert states(b.pdf_out, {'page_numbers': {'added': [{**rows[0], 'edge': 'top'}]}}) == {rows[0]['page']: 'lost'}
    with pikepdf.open(b.pdf_out) as pdf:
        assert autoclear.check_numbers(pdf, b.pdf_out, {}) is None is autoclear.check_numbers(pdf, b.pdf_out, None)


def test_only_this_pdf_and_an_undecided_group_are_divided(finished):
    b = finished
    kept = S.P(b.R)  # where report.py and the first "Review Again" put them
    ran, digest = (core.load(os.path.join(kept['audit'], name)) for name in ('dryrun.json', 'digest.json'))
    ai = core.load(kept['ai'])

    def pages(ai=ai, path=b.pdf, additions=(), **more):
        return {
            t['target']: [n['page'] for n in t['offer']['numbers']]
            for t in core.number_offers(ran, ai, digest, path, additions, **more)
        }

    whole = {'sure': [*range(4, 20)]}
    assert pages() == {M.PROVEN: PROVEN, 'sure': [OPEN]}
    assert pages(edited=True) == whole  # a PDF edited by hand: a person decides about each number
    assert pages(ai={**ai, 'source': {'sha256': '0' * 64}}) == whole == pages(path=None) == pages(path='no such file')
    (before,) = M.addable(ran['page_numbers'], ai, {})
    choice = {'kind': M.KIND, 'target': 'sure', 'value': {'choice': 'leave', 'except': [], 'sha': before['sha']}}
    assert pages(additions=[choice]) == whole  # chosen in an earlier review, when it was one group: it stays one
    assert pages(additions=[{**choice, 'value': {**choice['value'], 'sha': 'x'}}]) == pages()


def test_a_pdf_that_changed_after_the_offer_was_marked_proves_nothing(finished):
    b = finished
    kept = S.P(b.R)
    ran, digest = (core.load(os.path.join(kept['audit'], name)) for name in ('dryrun.json', 'digest.json'))
    ai = core.load(kept['ai'])
    data = {
        'items': [],
        'pdf': b.pdf,
        'reading_order': {'dryrun': ran},
        'addable': {M.KIND: core.number_offers(ran, ai, digest, b.pdf)},
    }
    assert CARD in core.auto_rows(kept['dir'], data, ai, digest)
    wrong = {'source': {'sha256': '0' * 64}}
    assert CARD not in core.auto_rows(kept['dir'], data, {**ai, **wrong}, digest)
    assert CARD not in core.auto_rows(
        kept['dir'], data, ai, {**digest, 'source': {**digest['source'], **wrong['source']}}
    )
    assert CARD not in core.auto_rows(kept['dir'], data, {k: v for k, v in ai.items() if k != 'source'}, digest)


def test_review_again_keeps_it_automatic_and_decide_this_yourself_brings_it_back(finished):
    """Three reviews of the same run: nothing chosen; the group taken over and left open, with the hidden line restored; the group hidden by a person."""
    b = finished
    b.again()
    assert b.page['auto'][CARD]['pages'] == PROVEN and b.seen() == ([OPEN], False)
    row = {'id': restoreline.row_id(3, LINE), 'page': 3, 'text': LINE, 'action': 'restore', 'role': 'H2'}
    b.sent = {autoclear.OUT: {CARD: True}, restoreline.KEY: [row]}
    b.again()
    assert b.seen() == ([*range(4, 20)], True)
    review = b.rec['review']['workorder']
    assert autoclear.of(review) == [] and 'hidden automatically' not in b.md()
    (done,) = b.rec['apply'][restoreline.LOG]
    assert done['done'] and done['role'] == 'H2' and done['reviewer'] == 'Kim'
    assert f'- PDF 3 "{LINE}", as a level 2 heading' in b.md()
    verify = b.rec['verify']
    assert (
        verify['pixel_pages_differing'] == []
        and verify['text_pages_changed'] == []
        and verify['index']['dangling'] == 0
    )
    (group,) = [t for t in b.page['addable'][M.KIND] if t['target'] == M.PROVEN]
    b.sent = {
        'additions': [
            {'kind': M.KIND, 'target': M.PROVEN, 'value': {'choice': 'hide', 'except': [0], 'sha': group['sha']}}
        ],
        restoreline.KEY: [row],
    }
    b.again()
    assert b.seen() == ([PROVEN[0], OPEN], True) and autoclear.of(b.rec['review']['workorder']) == []
    assert f'{len(PROVEN) - 1} page numbers hidden, approved by Kim' in b.md()
