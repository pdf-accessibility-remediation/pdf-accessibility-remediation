"""test_every_send.py: right before each AI request that costs money, the PDF is still the approved one and every cost of its batch can be read
(lib/sendcheck.py arm, lib/aisend.py post): the first request, one sent again, an additional one, a longer one, and those of each worker.

Here a file breaks while a request is out, and no other request may follow. The scripts run in this process against a stand-in for the AI service,
or as run_api.sh starts them against tests/fakeor. No network, no key, no cost.

    python -m pytest tests/test_every_send.py -q
"""

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/
sys.path.insert(0, HERE)
import handedit_check  # noqa: E402
import langpdf  # noqa: E402
import suggest_ocr_lang  # noqa: E402
import test_ai_retry as SCRIPT  # noqa: E402
import test_hecheck as HAND  # noqa: E402
import test_name_languages as LANGUAGE  # noqa: E402
import test_ocr_lang_suggest as SUGGEST  # noqa: E402
import test_page_costs as PAGES  # noqa: E402
from lib import aisend, aistatus, costread, costs, hecheck, requestbudget, resumepass, sendcheck  # noqa: E402
from test_before_sending import calls_of, sha  # noqa: E402
from test_damaged_details import put  # noqa: E402
from test_decide_allowance import Resp, live, stop  # noqa: E402
from test_figure_requests_run import book, figures_pdf  # noqa: E402,F401  (book: a fixture)
from test_headcover import first_three, heads_audit  # noqa: E402
from test_hecheck import waiting  # noqa: E402,F401  (a fixture)
from test_more_requests import answers, table_audit  # noqa: E402
from test_saved_reply_only import go, paid_run, stopped  # noqa: E402,F401  (paid_run, stopped: fixtures)
from test_saved_reply_pdf import NEEDS_JAVA, untagged  # noqa: E402

SIBLING = '{"usage": {"cost_usd": 1.25}}'
EARLIER = [
    {'cost_usd': None, 'worst_usd': 0.02, 'why': 'no reply in time'}
]  # a charge of an earlier try that nobody knows


def unavailable(usual):
    return urllib.error.HTTPError('u', 503, 'down', {}, io.BytesIO(b'{"error": {"message": "down"}}'))


def busy(usual):  # it costs nothing
    return urllib.error.HTTPError('u', 429, 'wait', {}, io.BytesIO(b'{"error": {"message": "wait"}}'))


def cut_off(usual):
    usual['choices'][0]['finish_reason'] = 'length'
    return usual


def unreadable(usual):
    usual['choices'][0]['message']['content'] = 'no decisions here'
    return usual


class Batch:
    """A folder of a batch, beside that of another PDF. The replies in turn: each a function from the usual one; then the usual ones."""

    def __init__(self, top, monkeypatch, replies, act=None):
        self.top, self.patch, self.replies, self.act = top, monkeypatch, list(replies), act
        self.R = top / 'batches' / 'bx' / 'one'
        self.two = self.R.with_name('two') / 'run.json'
        put(str(self.two.parent), 'run.json', SIBLING)
        self.pdf = top / 'approved.pdf'
        self.posts = 0
        self.lock = threading.Lock()
        monkeypatch.setattr(time, 'sleep', lambda seconds: None)

    def begin(self):
        """The folder as a start finds it: an earlier try is in it."""
        put(str(self.R), 'attempts.json', json.dumps(EARLIER))

    def answer(self, usual):
        with self.lock:
            self.posts += 1
            number = self.posts
        out = self.replies[number - 1](usual) if number <= len(self.replies) else usual
        if number == len(self.replies) and self.act:
            self.act(self)
        return out

    def approved(self, audit):
        """What run_api.sh gives a step: the PDF and its SHA-256, which its audit names too."""
        self.pdf.write_bytes(b'%PDF-1.7 the approved one')
        digest = os.path.join(str(audit), 'digest.json')
        kept = json.load(open(digest, encoding='utf-8')) if os.path.exists(digest) else {}
        put(
            str(audit),
            'digest.json',
            json.dumps(kept | {'source': {**kept.get('source', {}), 'sha256': sha(self.pdf)}}),
        )
        self.patch.setenv('APPROVED_PDF', str(self.pdf))
        self.patch.setenv('APPROVED_PDF_SHA256', sha(self.pdf))


# ------------------------------------------------------------------ the senders
def by_decide(batch, audit, reply):
    batch.approved(audit)
    code = live(audit, batch.R, batch.patch, reply=lambda body, n: batch.answer(reply(body, n)))[1]
    return code


def work_order(batch, request):
    return by_decide(
        batch, heads_audit(request.getfixturevalue('book'), batch.top, heads=[]), lambda body, n: stop(body)
    )


def figures(batch, request):
    batch.patch.setenv('AI_PARALLEL', '1')
    return by_decide(batch, request.getfixturevalue('book')[1], lambda body, n: stop(body))


def headings(batch, request):
    return by_decide(batch, heads_audit(request.getfixturevalue('book'), batch.top), answers(first_three))


def additional(batch, request):
    return by_decide(batch, table_audit(request.getfixturevalue('book'), batch.top, 150), answers())


def pages(batch, request, count=2, workers=1):
    usual = PAGES.fake
    batch.patch.setenv('AI_PARALLEL', str(workers))
    batch.patch.setattr(
        PAGES, 'fake', lambda calls, reply, **more: usual(calls, lambda b, n: batch.answer(reply(b, n)), **more)
    )
    audit = PAGES.audit_with_pages(batch.top, n=count)
    batch.approved(audit)
    PAGES.read(audit, batch.R, batch.patch)
    batch.patch.setattr(PAGES, 'fake', usual)
    return PAGES.LAST['exit']


def languages(batch, request):
    batch.patch.setenv('LANGUAGE_PARALLEL', '1')
    batch.patch.setenv('AI_PARALLEL', '1')
    words = SCRIPT.words(170)
    text = [{'font': 'F3', 'text': ' and '.join(words[i : i + 5])} for i in range(0, len(words), 5)]
    build = langpdf.build
    batch.patch.setattr(langpdf, 'build', lambda path, runs: build(path, runs, step=20))
    src, audit, run_folder = LANGUAGE.folders(batch.top, text)
    batch.patch.setattr(langpdf, 'build', build)
    shutil.copytree(run_folder, batch.R, dirs_exist_ok=True)
    batch.approved(audit)
    usual = LANGUAGE.answer_all()
    LANGUAGE.run(src, audit, batch.R, batch.patch, reply=lambda body, n: batch.answer(usual(body, n)))
    return LANGUAGE.LAST['exit']


def by_script(batch, script, args, text):
    """The two scripts that send one request by themselves."""

    def get(url, key=None):
        if url.endswith('/models'):
            prices = {'prompt': '3e-6', 'completion': '15e-6'}
            return {'data': [{'id': SUGGEST.MODEL, 'architecture': {'input_modalities': ['image']}, 'pricing': prices}]}
        return {'data': {'limit_remaining': 100, 'total_credits': 100, 'total_usage': 0}}

    def urlopen(request, timeout=None):
        out = batch.answer(HAND.ok(text)['resp'])
        if isinstance(out, Exception):
            raise out
        return Resp(out)

    batch.patch.setattr(script, 'get', get)
    batch.patch.setattr(urllib.request, 'urlopen', urlopen)
    batch.patch.setattr(time, 'sleep', lambda seconds: None)
    batch.patch.setenv('OPENROUTER_API_KEY', 'test-not-a-key')
    batch.patch.setenv('AUTO', '1')
    try:
        script.main(args)
    except SystemExit as refused:
        return refused.code
    return None


def hand_edit(batch, request, asks=False):
    shutil.copytree(request.getfixturevalue('waiting'), batch.R, dirs_exist_ok=True)
    args = [str(batch.R), '--model', SUGGEST.MODEL]
    if asks:
        obj = HAND.checked(str(batch.R))
        batch.before = json.loads((batch.R / hecheck.SAVED).read_text())
        args += ['--asks', hecheck.save_asks(str(batch.R), [{'kind': 'alt', 'target': obj}])]
    batch.pdf = Path(hecheck.edited_copy(str(batch.R)))
    return by_script(batch, handedit_check, args, HAND.fenced({}))


def reviewers_requests(batch, request):
    return hand_edit(batch, request, asks=True)


def ocr_language(batch, request):
    batch.patch.setenv('OCR_LANG_SEARCH', 'off')
    run_folder, pdf = SUGGEST.first_run(batch.top)
    shutil.copytree(run_folder, batch.R, dirs_exist_ok=True)
    batch.pdf = Path(pdf)
    args = [str(batch.R), '--pdf', str(pdf), '--kind', 'first', '--choices', 'eng,jpn+eng', '--max-usd', '1']
    return by_script(batch, suggest_ocr_lang, args, json.dumps({'lang': 'jpn+eng', 'reason': 'kana'}))


def usual(reply):
    return reply


def half(reply):
    """The first half of the decisions, then cut off."""
    choice = reply['choices'][0]
    decisions = json.loads(choice['message']['content'])['decisions']
    choice['message']['content'] = json.dumps({'decisions': decisions[: len(decisions) // 2]})[:-2] + ', {"id": '
    choice['finish_reason'] = 'length'
    return reply


# the sender, what comes back up to the moment the file breaks, and how many requests go out when nothing breaks
CASES = {
    'the work order sent again': (work_order, [unavailable], 2),
    'the figures': (figures, [usual], 2),
    'the figures sent again': (figures, [usual, busy], 3),
    'the figures sent again, charge not known': (figures, [usual, unavailable], 3),
    'the figures with more room': (figures, [usual, cut_off], 3),
    'the headings': (headings, [usual], 2),
    'what did not fit': (additional, [usual], 2),
    'the next page': (pages, [usual], 2),
    'a page sent again': (pages, [unavailable], 3),
    'a page with more room': (pages, [cut_off], 3),
    'the next languages': (languages, [usual], 2),
    'languages sent again': (languages, [unavailable], 3),
    'unreadable languages sent again': (languages, [unreadable], 3),
    'languages cut off': (languages, [half], 3),
    'a hand edit sent again': (hand_edit, [unavailable], 2),
    'requests of a reviewer sent again': (reviewers_requests, [unavailable], 2),
    'the OCR language sent again': (ocr_language, [unavailable], 2),
}


def money(batch):
    """(spent, not known) in the folder. The two scripts that send one request count both in the first."""
    return costs.actual(str(batch.R))['usd'], requestbudget.not_known(str(batch.R))


def in_flight(batch):
    """What the folder says is still out."""
    found = []
    for source in costread.SOURCES:
        path = batch.R / source.file
        found += re.findall(r'"in_flight"', path.read_text()) if path.exists() else []
    return found


BREAKS = {
    'a cost': (lambda batch: batch.two.write_text('{'), 'The saved cost record of "two" is damaged'),
    'the PDF': (lambda batch: batch.pdf.write_bytes(b'%PDF-1.7 another'), 'changed after'),
}


@pytest.mark.parametrize('what', BREAKS)
@pytest.mark.parametrize('case', CASES)
def test_nothing_is_sent_once_a_file_breaks(tmp_path, monkeypatch, request, capsys, case, what):
    sender, replies, usually = CASES[case]
    act, said = BREAKS[what]
    whole, broken = (
        Batch(tmp_path / name, monkeypatch, replies, then) for name, then in (('whole', None), ('broken', act))
    )
    for batch in (whole, broken):
        batch.begin()
    sender(whole, request)
    assert whole.posts == usually and aisend.HELD not in (whole.R / 'attempts.json').read_text()
    capsys.readouterr()

    sender(broken, request)
    out = capsys.readouterr().out
    assert broken.posts == len(replies)
    assert out.count(sendcheck.NO_MORE) == 1 and said in out and 'Nothing was sent' not in out

    # what was paid stays, with the worst case of a request whose charge isn't known. Those that never went out reserve nothing, so the only
    # difference is what they would have cost
    assert in_flight(broken) == []
    left_out = (usually - len(replies)) * (0.004 if sender is languages else 0.01)
    assert sum(money(broken)) == pytest.approx(sum(money(whole)) - left_out)
    assert money(broken)[1] == pytest.approx(money(whole)[1]) and money(broken)[1] >= 0.02
    if what == 'the PDF':
        assert not costs.batch_unreadable(str(broken.R.parent))


@pytest.mark.parametrize('sender', [work_order, pages, languages, hand_edit, reviewers_requests, ocr_language])
def test_a_file_that_breaks_right_before_the_first_request(tmp_path, monkeypatch, request, capsys, sender):
    """After the script asked for the first time, and before its first request asks. Nothing went out, so nothing more counts than before."""
    batch = Batch(tmp_path, monkeypatch, [])
    batch.begin()
    batch.two.write_text('{')
    monkeypatch.setattr(sendcheck.Gate, 'first', lambda gate: None)
    code = sender(batch, request)
    assert batch.posts == 0 and capsys.readouterr().out.count(sendcheck.NO_MORE) == 1
    assert json.loads((batch.R / 'attempts.json').read_text()) == EARLIER and in_flight(batch) == []
    if sender is reviewers_requests:
        assert json.loads((batch.R / hecheck.SAVED).read_text()) == batch.before
        assert money(batch) == (pytest.approx(batch.before['cost_usd']), pytest.approx(0.02))
    else:
        assert money(batch) == (0, pytest.approx(0.02))
    if sender in (work_order, hand_edit, reviewers_requests):  # nothing to go on with
        assert 'the AI request was not sent: a saved cost record is damaged' in code
    if sender is work_order:
        run = json.loads((batch.R / 'run.json').read_text())
        assert 'charge_not_known' not in run and 'error' not in run and not (batch.R / 'response.json').exists()


def test_the_answers_that_came_are_kept(tmp_path, monkeypatch, request):
    act = BREAKS['a cost'][0]
    batch = Batch(tmp_path / 'figures', monkeypatch, [usual], act)
    assert figures(batch, request) is None  # the first answer is applied, and the rest is left to a person
    order, run = (json.loads((batch.R / name).read_text()) for name in ('workorder.json', 'run.json'))
    assert len(order['alt']) == 100 and order['deferrals'] and run['usage']['cost_usd'] == 0.01

    batch = Batch(tmp_path / 'pages', monkeypatch, [usual], act)
    pages(batch, request)
    first, second = json.loads((batch.R / 'page_reads_run.json').read_text())['pages']
    assert first['text'] and first['finish'] == 'stop' and first['cost_usd'] == 0.01
    assert second['error']['code'] == aisend.HELD and not second.get('worst_usd')

    batch = Batch(tmp_path / 'languages', monkeypatch, [usual], act)
    languages(batch, request)
    record = json.loads((batch.R / 'language_run.json').read_text())
    assert len(record['decisions']) == 150 and record['cost_usd'] == 0.004 and record['not_decided'] == 20
    assert aistatus.language_unfinished(record)

    batch = Batch(tmp_path / 'asks', monkeypatch, [unavailable], act)
    reviewers_requests(batch, request)
    assert json.loads((batch.R / hecheck.SAVED).read_text())['reply'] == batch.before['reply']


def test_every_worker_asks(tmp_path, monkeypatch, request, capsys):
    """Three requests are out when the file breaks. All three answers count, and none of the workers sends another."""
    batch = Batch(tmp_path, monkeypatch, [])
    out_together = threading.Barrier(3, action=lambda: batch.two.write_text('{'))

    def answer(reply):
        with batch.lock:
            batch.posts += 1
        out_together.wait(60)
        return reply

    batch.answer = answer
    pages(batch, request, count=9, workers=3)
    rows = json.loads((batch.R / 'page_reads_run.json').read_text())['pages']
    assert batch.posts == 3 and len([row for row in rows if row.get('text')]) == 3 and len(rows) == 9
    assert money(batch) == (pytest.approx(0.03), 0) and in_flight(batch) == []
    assert capsys.readouterr().out.count(sendcheck.NO_MORE) == 1


# ------------------------------------------------------------------ the gate
@pytest.fixture
def gate(tmp_path):
    R = tmp_path / 'batches' / 'bx' / 'one'
    put(str(R), 'run.json', SIBLING)
    put(str(R.with_name('two')), 'run.json', SIBLING)
    pdf = tmp_path / 'a.pdf'
    pdf.write_bytes(b'%PDF-1.7 a')
    looked = []

    def changed():
        looked.append(1)
        return (
            None
            if pdf.read_bytes() == b'%PDF-1.7 a'
            else 'a.pdf changed after it was approved. Nothing was sent for it. x'
        )

    return sendcheck.Gate(str(R), changed, (str(pdf),)), R, pdf, looked


def test_a_request_without_a_gate_is_an_error(monkeypatch):
    monkeypatch.setattr(aisend, '_gate', None)
    monkeypatch.setattr(urllib.request, 'urlopen', lambda *args, **more: pytest.fail('it was sent'))
    with pytest.raises(RuntimeError, match='no AI request may go out'):
        aisend.openrouter('test-not-a-key', 5)({'messages': []})


def test_the_pdf_is_read_again_only_when_its_file_looks_another(gate):
    ask, _, pdf, looked = gate
    assert ask.first() is None and [ask() for _ in range(5)] == [None] * 5 and len(looked) == 1
    was = pdf.stat()
    os.utime(pdf, ns=(was.st_atime_ns, was.st_mtime_ns + 10**9))
    assert ask() is None and ask() is None and len(looked) == 2  # the same bytes
    other = pdf.with_name('b.pdf')
    other.write_bytes(b'%PDF-1.7 b')  # as long, with the same time
    os.utime(other, ns=(was.st_atime_ns, was.st_mtime_ns + 10**9))
    os.replace(other, pdf)
    assert ask() == 'not sent: the PDF or the request changed after it was approved' and len(looked) == 3


def test_no_stays_no(gate, monkeypatch):
    """The requests that wait behind the first refusal end at once, and don't wait for the file again."""
    ask, R, _, _ = gate
    waits = []
    monkeypatch.setattr(sendcheck.time, 'sleep', waits.append)
    put(str(R.with_name('two')), 'run.json', '{')
    assert ask() and len(waits) == sendcheck.TRIES - 1
    put(str(R.with_name('two')), 'run.json', SIBLING)
    assert ask() and len(waits) == sendcheck.TRIES - 1


def test_a_pdf_added_or_damaged_later_is_seen(gate, monkeypatch):
    ask, R, _, _ = gate
    monkeypatch.setattr(sendcheck.time, 'sleep', lambda seconds: None)
    assert ask() is None
    put(str(R.with_name('three')), 'run.json', SIBLING)
    assert ask() is None
    put(str(R.with_name('three')), 'page_reads_run.json', '{')
    assert ask()


def test_the_costs_of_the_pdf_itself_count(gate, monkeypatch):
    ask, R, _, _ = gate
    monkeypatch.setattr(sendcheck.time, 'sleep', lambda seconds: None)
    put(str(R), 'attempts.json', '[{"cost_usd": -1}]')
    assert 'damaged' in ask.first() and ask()


# ------------------------------------------------------------------ a PDF of the batch that is being worked on is never a damaged one
def test_a_pdf_being_written_is_never_damaged(gate, monkeypatch):
    """Another process writes the costs of its PDF as fast as it can, with resumepass.write_atomic like every step. No look may find a half of one: a
    gate that only came through because it looks again would wait here."""
    ask, R, _, _ = gate
    two = R.with_name('two')
    code = (
        'import json, sys\n'
        'from lib import resumepass\n'
        'n = 0\n'
        'while True:\n'
        '    n += 1\n'
        '    for name, key in (("run.json", "passes"), ("page_reads_run.json", "pages"), ("language_run.json", "requests")):\n'
        '        rows = [{"cost_usd": 0.01, "x": "y" * 40}] * (n % 300)\n'
        '        rest = {"cost_usd": round(0.01 * len(rows), 2)} if key != "passes" else {}\n'
        '        resumepass.write_atomic(sys.argv[1] + "/" + name, json.dumps({key: rows, **rest}))\n'
        '    print(n, flush=True)\n'
    )
    writer = subprocess.Popen([sys.executable, '-c', code, str(two)], cwd=HERE, stdout=subprocess.PIPE, text=True)
    monkeypatch.setattr(sendcheck.time, 'sleep', lambda seconds: pytest.fail('a file was found half written'))
    try:
        assert writer.stdout.readline()
        end = time.monotonic() + 4
        looks = 0
        while time.monotonic() < end:
            assert not costs.batch_unreadable(str(R.parent)) and ask() is None
            looks += 1
        assert looks > 50 and writer.poll() is None
    finally:
        writer.kill()
        writer.communicate()


def test_no_run_looks_damaged_while_it_works(tmp_path):
    """The costs are read again and again, without a second look, while run_api.sh sends its requests and finishes the PDF."""
    src = SCRIPT.book(tmp_path)
    R = tmp_path / 'batches' / 'bx' / 'one'
    env = {**SCRIPT.fake_env(tmp_path, fail_language=[1]), 'RUN_DIR': str(R), 'AUTO': '1', 'PAGE_READS': 'off'}
    script = subprocess.Popen(
        ['bash', 'run_api.sh', src, 'book', 'r1'], cwd=HERE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    said = []
    reader = threading.Thread(target=lambda: said.append(script.stdout.read()))
    reader.start()
    bad, seen = [], set()
    while script.poll() is None:
        if costs.batch_unreadable(str(R.parent)):
            bad.append(sorted(path.name for path in R.iterdir()))
        seen.update(name for name in ('run.json', 'language_run.json', 'record.json') if (R / name).exists())
    reader.join()
    assert script.returncode == 0 and calls_of(tmp_path) == ['workorder', *['language'] * 3], said[0][-3000:]
    assert not bad and len(seen) == 3


WRITES = {name for source in costread.SOURCES if (name := os.path.basename(source.file))} | {costread.RECORD}


def test_every_file_with_costs_is_written_whole():
    """Through resumepass.write_atomic or a file of another name that takes its place, never straight into it."""
    named = '|'.join(rf"'{re.escape(name)}'" for name in sorted(WRITES))
    found = []
    for path in scripts():
        if path.parent.name == 'tools':
            continue  # they write folders of their own
        for call in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(call, ast.Call):
                text = ast.unparse(call)
                name = getattr(call.func, 'attr', getattr(call.func, 'id', ''))
                writes = (
                    name == 'open'
                    and re.search(r"'(?:w|a|w\+)'", text)
                    or name == 'write_text'
                    and '.write_text' in text
                )
                if writes and re.search(rf'{named}|\brun_path\b|\bout_path\b', text):
                    found.append(f'{path.relative_to(HERE)}:{call.lineno}: {text[:120]}')
    assert not found, found


# ------------------------------------------------------------------ whoever sends goes through the gate
def scripts():
    """The scripts of the pipeline and the app, without the tests."""
    return sorted(
        path
        for path in Path(HERE).rglob('*.py')
        if not {'tests', '.venv', 'node_modules', '__pycache__'} & set(path.relative_to(HERE).parts)
    )


OPENS = {
    ('lib/aisend.py', 'post'),  # the one place where a paid request goes out
    # the list of models, the credit, and whether this app runs already: they cost nothing
    ('app.py', 'ping'),
    ('decide.py', ''),  # --check-key
    ('decide.py', 'available_credit'),
    ('decide.py', 'get'),
    ('handedit_check.py', 'get'),
    ('name_languages.py', 'get'),
    ('read_pages.py', 'get'),
    ('suggest_ocr_lang.py', 'get'),
    ('verify_model.py', 'fetch_catalog'),
    ('webapp/credit.py', 'check'),
}
OWN_LIMITS = {  # the developers' tools
    'verify_model.py',
    'tools/cap_sweep.py',
    'tools/cjk_ocr_test.py',
    'tools/ladder.py',
    'tools/lang_test.py',
    'tools/probe_cap.py',
}


def found_in(path):
    """[(what, the function it is in)] of a script: 'opens' a connection, 'data' (a request with a body), 'chat' (the address), 'free' (own_limits)."""
    found = []

    def look(node, where):
        for child in ast.iter_child_nodes(node):
            inside = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else where
            if isinstance(child, (ast.Name, ast.Attribute)):
                name = child.id if isinstance(child, ast.Name) else child.attr
                if name in ('urlopen', 'build_opener', 'HTTPSConnection', 'HTTPConnection', 'create_connection'):
                    found.append(('opens', inside))
                if name == 'own_limits':
                    found.append(('free', inside))
                if name == '_gate' or name == 'arm' and getattr(getattr(child, 'value', None), 'id', '') != 'sendcheck':
                    found.append(('arms', inside))
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                names = [alias.name for alias in child.names] + [getattr(child, 'module', None) or '']
                if {name.split('.')[0] for name in names} & {
                    'requests',
                    'httpx',
                    'aiohttp',
                    'openai',
                    'anthropic',
                    'urllib3',
                }:
                    found.append(('opens', inside))
            if isinstance(child, ast.Call) and getattr(child.func, 'attr', getattr(child.func, 'id', '')) == 'Request':
                if len(child.args) > 1 or any(word.arg in ('data', 'method') for word in child.keywords):
                    found.append(('data', inside))
            if isinstance(child, ast.Constant) and isinstance(child.value, str) and 'openrouter.ai' in child.value:
                if 'chat/completions' in child.value:
                    found.append(('chat', inside))
            look(child, inside)

    look(ast.parse(path.read_text(encoding='utf-8')), '')
    return found


def test_a_new_sender_has_to_go_through_the_gate():
    opens = set()
    for path in scripts():
        name = path.relative_to(HERE).as_posix()
        for what, where in found_in(path):
            if what == 'free':
                assert name in OWN_LIMITS or name == 'lib/aisend.py', name
            elif what == 'arms':
                assert name in ('lib/aisend.py', 'lib/sendcheck.py'), f'{name}, {where}: set it up with sendcheck.arm()'
            elif name.startswith('tools/') and name in OWN_LIMITS:
                continue
            elif what == 'opens':
                opens.add((name, where))
            elif what in ('data', 'chat'):
                assert (name, where) == ('lib/aisend.py', 'chat_request'), (
                    f'{name}, {where}: send it with aisend.post()'
                )
    assert opens == OPENS, 'a request that costs money goes through aisend.post(); a free one belongs in the list above'
    for path in Path(HERE).rglob('*.sh'):
        if '.venv' not in path.parts and path.parent.name != 'verapdf':  # veraPDF's installer downloads it
            opened = r'\b(?:curl|wget|urlopen|urllib\.request|http\.client|aisend\.(?:arm|own_limits|_gate))\b'
            assert not re.search(opened, path.read_text(encoding='utf-8')), path


# ------------------------------------------------------------------ the scripts, as run_api.sh and a person start them
def test_a_run_goes_on_without_the_suggestions_that_were_not_sent(tmp_path):
    """The file breaks while the first language request is out, which then fails: it isn't sent again, nor is the second one."""
    src = SCRIPT.book(tmp_path)
    R = tmp_path / 'batches' / 'bx' / 'one'
    two = R.with_name('two') / 'run.json'
    put(str(two.parent), 'run.json', SIBLING)
    fake = {'fail_language': [1], 'meanwhile': {'kind': 'language', 'n': 1, 'write': str(two), 'text': '{'}}
    done, _, calls = SCRIPT.run(tmp_path, src, fake=fake, RUN_DIR=str(R), REVIEW='1', AUTO='1', PAGE_READS='off')
    said = done.stdout + done.stderr
    assert done.returncode == 0 and [call['kind'] for call in calls] == ['workorder', 'language'], said[-3000:]
    assert said.count(sendcheck.NO_MORE) == 1 and 'The saved cost record of "two" is damaged' in said
    assert 'some AI suggestions are missing' in said and aistatus.status(str(R))['held'] and 'Traceback' not in said
    assert (R / 'workorder.ai.json').exists() and in_flight_of(R) == 0

    put(str(two.parent), 'run.json', SIBLING)  # the file is put back
    done, _, calls = SCRIPT.run(tmp_path, src, RUN_DIR=str(R), AI_RETRY='1', AUTO='1', PAGE_READS='off')
    assert done.returncode == 0 and [call['kind'] for call in calls] == ['language'] * 2, done.stdout[-3000:]
    assert not aistatus.status(str(R))['held']


def test_a_review_is_held_for_figures_that_were_not_sent(tmp_path):
    """The file breaks while the first request of a PDF with many figures is out: its answer is used, and the review says that figures are missing."""
    R = tmp_path / 'batches' / 'bx' / 'one'
    two = R.with_name('two') / 'run.json'
    put(str(two.parent), 'run.json', SIBLING)
    fake = {'meanwhile': {'kind': 'workorder', 'n': 1, 'write': str(two), 'text': '{'}}
    more = {'RUN_DIR': str(R), 'REVIEW': '1', 'AUTO': '1', 'PAGE_READS': 'off', 'LANG_TAGS': 'off'}
    done, _, calls = SCRIPT.run(tmp_path, str(figures_pdf(tmp_path / 'figs.pdf')), fake=fake, **more)
    said = done.stdout + done.stderr
    assert done.returncode == 0 and len(calls) == 1 and said.count(sendcheck.NO_MORE) == 1, said[-3000:]
    status = aistatus.status(str(R))
    assert status['held'] and status['figures']['count'] == 1 and (R / 'workorder.ai.json').exists()


@NEEDS_JAVA
@pytest.mark.parametrize('named', [True, False], ids=['with its SHA-256', 'by its path alone'])
def test_the_copy_made_for_an_untagged_pdf_can_be_asked_about_again(tmp_path, named):
    """The AI reads the copy that intake prepared, and the PDF of the start is another file."""
    src = untagged(tmp_path)
    R = tmp_path / 'batches' / 'bx' / 'one'
    more = {'RUN_DIR': str(R), 'AUTO': '1', 'PAGE_READS': 'off', 'INTAKE': None, 'REVIEW': '1'}
    kinds = []
    for fake, extra in (({'fail_language': [1, 2]}, {}), ({}, {'AI_RETRY': '1', 'REVIEW': None})):
        env = {**SCRIPT.fake_env(tmp_path, **fake), **more, **extra}
        done = subprocess.run(
            ['bash', 'run_api.sh', src, 'book', 'r1', *([f'--pdf-sha256={sha(src)}'] if named else [])],
            cwd=HERE,
            env={key: value for key, value in env.items() if value is not None},
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0 and sendcheck.NO_MORE not in done.stdout, (done.stdout + done.stderr)[-3000:]
        kinds.append(calls_of(tmp_path))
    assert kinds == [['workorder', 'language', 'language'], ['language']] and not aistatus.status(str(R))['held']


def in_flight_of(R):
    return sum(
        '"in_flight"' in (R / source.file).read_text() for source in costread.SOURCES if (R / source.file).exists()
    )


STEPS = {'decide.py': 'workorder', 'read_pages.py': 'page', 'name_languages.py': 'language'}


@pytest.fixture
def estimated(tmp_path):
    """(the PDF, the run folder in a batch, the environment) of a PDF that has its estimate, ready for each step to be started by hand."""
    from PIL import Image

    src = SCRIPT.book(tmp_path, n=16)
    R = tmp_path / 'batches' / 'bx' / 'one'
    done, _, _ = SCRIPT.run(tmp_path, src, ESTIMATE='1', AUTO='1', RUN_DIR=str(R), PAGE_READS='off')
    assert done.returncode == 0, done.stdout[-3000:]
    audit = R / '_audit'
    (audit / 'page_reads').mkdir(exist_ok=True)
    Image.new('RGB', (200, 260), 'white').save(audit / 'page_reads' / 'p1.png')
    (audit / 'page_reads.json').write_text(json.dumps({'pages': [{'page': 1, 'image': 'page_reads/p1.png'}]}))
    (R / 'workorder.json').write_text('{"document": {"lang": "en"}}')
    put(str(R.with_name('two')), 'run.json', SIBLING)
    return src, R, {**SCRIPT.fake_env(tmp_path), 'AUTO': '1'}


def by_hand(estimated, script, *more, audit=None):
    src, R, env = estimated
    args = [
        sys.executable,
        script,
        str(audit or R / '_audit'),
        str(R),
        *(['--pdf', src] if script == 'name_languages.py' else []),
    ]
    done = subprocess.run([*args, *more], cwd=HERE, env=env, capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize('script', STEPS)
def test_a_step_started_by_hand_asks_too(estimated, tmp_path, script):
    src, R, _ = estimated
    two = R.with_name('two')
    put(str(two), 'run.json', '{')
    before = {path: path.read_bytes() for path in R.glob('*.json')}
    code, said = by_hand(estimated, script)
    assert code != 0 and calls_of(tmp_path) == [] and 'Traceback' not in said, said
    assert 'refused before any AI request: The saved cost record of "two" is damaged' in said
    assert {path: path.read_bytes() for path in before} == before
    code, said = by_hand(estimated, script, '--dry-run')
    assert code == 0 and calls_of(tmp_path) == [], said  # an estimate costs nothing
    put(str(two), 'run.json', SIBLING)
    code, said = by_hand(estimated, script)
    assert code == 0 and calls_of(tmp_path) == [STEPS[script]], said


def test_the_language_step_started_by_hand_compares_the_pdf_it_is_given(estimated, tmp_path):
    src, _, _ = estimated
    with open(src, 'ab') as file:
        file.write(b'\n% another')
    code, said = by_hand(estimated, 'name_languages.py')
    assert code != 0 and calls_of(tmp_path) == [] and 'book.pdf changed after it was approved' in said, said


@pytest.mark.parametrize('own', [None, 'another'], ids=['none in the run folder', 'an older one in the run folder'])
def test_a_step_started_by_hand_goes_by_the_audit_it_is_given(estimated, tmp_path, own):
    src, R, _ = estimated
    audit = (R / '_audit').rename(tmp_path / 'audit')
    if own:
        put(str(R / '_audit'), 'digest.json', json.dumps({'source': {'sha256': '0' * 64}}))
    sent = []
    for script, kind in STEPS.items():
        code, said = by_hand(estimated, script, audit=audit)
        sent.append(kind)
        assert code == 0 and calls_of(tmp_path) == sent, said


def test_a_step_with_an_audit_of_another_pdf_sends_nothing(estimated, tmp_path):
    src, R, _ = estimated
    audit = tmp_path / 'audit'
    shutil.copytree(R / '_audit', audit)
    digest = json.loads((audit / 'digest.json').read_text())
    (audit / 'digest.json').write_text(json.dumps(digest | {'source': {**digest['source'], 'sha256': '0' * 64}}))
    code, said = by_hand(estimated, 'name_languages.py', audit=audit)
    assert code != 0 and calls_of(tmp_path) == [] and 'book.pdf changed after it was approved' in said, said


# ------------------------------------------------------------------ what sends nothing has no such check in its way
@pytest.mark.parametrize('how', ['estimate', 'free finish', 'its own saved reply elsewhere', 'an earlier batch'])
def test_what_sends_nothing_goes_on_beside_a_damaged_pdf(stopped, tmp_path, how):  # noqa: F811
    src, R = stopped
    put(str(R.with_name('two')), 'run.json', '{')
    if how == 'free finish':
        done, calls, _ = go(tmp_path, src, R, REVIEW='1', SAVED_REPLY_ONLY='1')
    elif how == 'estimate':
        done, calls, _ = go(tmp_path, src, R.with_name('three'), ESTIMATE='1')
    else:
        reply = R / 'response.json'
        done, calls, _ = go(tmp_path, src, R.with_name('three'), REPLY=str(reply), LANG_TAGS='off', PAGE_READS='off')
    assert done.returncode == 0 and calls == '', (done.stdout + done.stderr)[-3000:]
    assert sendcheck.NO_MORE not in done.stdout


def test_a_step_with_nothing_left_to_send_ends_well(estimated, tmp_path):
    """Its answers are all there: a damaged file of another PDF is no reason to stop."""
    _, R, _ = estimated
    for script in ('read_pages.py', 'name_languages.py'):
        code, said = by_hand(estimated, script)
        assert code == 0, said
    sent = calls_of(tmp_path)
    put(str(R.with_name('two')), 'run.json', '{')
    for script in ('read_pages.py', 'name_languages.py'):
        code, said = by_hand(estimated, script)
        assert code == 0 and calls_of(tmp_path) == sent, said
