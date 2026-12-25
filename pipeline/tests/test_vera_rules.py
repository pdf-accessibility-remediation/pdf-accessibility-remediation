"""test_vera_rules.py: the veraPDF rules that run and the ones that can't (lib/verarules.py, #227), and results made with two
different sets of rules, which are never compared. Made-up PDFs only; no model, nothing sent.

    python -m pytest tests/test_vera_rules.py -q

What is tested: each of the 28 rules finds its fault and a clean file gets nothing extra; every object the profile names exists in the
installed veraPDF; an older result on the original is made again once, by run_api.sh and by "Review Again"; what the report, the app,
the batch summary and the evaluation say when it can't be; what the AI is sent stays the same. The tests marked `installed` need
veraPDF and skip without it; the rest use a stand-in that answers with a prepared report.
"""
import glob, html, json, os, re, shutil, subprocess, sys, zipfile
import pikepdf, pytest
from pikepdf import Array as A, Dictionary as D, Name
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report_html as H, vera  # noqa: E402
from lib import evidence, glance as G, topics, verarules as V  # noqa: E402
from scanbook import Book, S, core, quiet  # noqa: E402
from test_figure_requests_run import env  # noqa: E402
from test_webapp import settings, setup  # noqa: E402,F401  (a fixture)
from webapp import batches as BT  # noqa: E402
import contrastpdf as P  # noqa: E402

VERA = vera.find()[0]
installed = pytest.mark.skipif(not VERA, reason='veraPDF is not installed')
PROFILE = open(vera.PROFILE, encoding='utf-8').read()
OBJECT = {f'{c}-{n}': o for o, c, n in re.findall(r'<rule object="(\w+)".*?clause="([\d.]+)" testNumber="(\d+)"', PROFILE, re.S)}
OLD = '0123456789ab'                                     # the fingerprint of another profile

# ------------------------------------------------------------------ the profile
def test_the_lists_fit_the_profile():
    assert len(OBJECT) == V.TOTAL and len(V.ADDED) == 28 and set(V.ADDED) <= set(OBJECT)
    assert {r for r, o in OBJECT.items() if o.startswith('SA')} == set(V.CANT_RUN)            # and none of the 28 went back to such a name
    for r in V.ADDED: assert vera.RULES[r]['scope'] == 'wcag' and G.SHORT[r] and topics.for_vera(r) != 'Other' and vera.who(r, ['table', 'structure']) == 'person'

@installed
def test_the_installed_verapdf_makes_every_object_the_profile_names():
    """veraPDF takes a name it doesn't know, or never makes, for a rule with nothing to check, and calls the rule passed. So each name has to
    have a class that makes it (GF… or AXL…), except those of CANT_RUN."""
    jar = glob.glob(os.path.join(os.path.dirname(os.path.realpath(VERA)), 'bin', 'cli-*.jar')); assert jar, 'veraPDF\'s program file was not found'
    made = {m[1].lower() for m in (re.search(r'/impl/.*/(?:GF|AXL)(\w+)\.class$', n) for n in zipfile.ZipFile(jar[0]).namelist()) if m}
    made |= {m[1].lower() for m in (re.search(r'/impl/axl/AXL(\w+)\.class$', n) for n in zipfile.ZipFile(jar[0]).namelist()) if m}
    assert {r for r, o in OBJECT.items() if o.lower() not in made} == set(V.CANT_RUN)

# ------------------------------------------------------------------ the 28 faults, one made-up PDF each
T = lambda *k: ('Table', *k)  # noqa: E731
TR = ('TR', 'TD')
CLEAN = [T('Caption', ('THead', ('TR', 'TH')), ('TBody', TR)), ('L', 'Caption', ('LI', 'Lbl', ('LBody', ('L', ('LI', 'LBody'))))),
         ('TOC', 'Caption', 'TOCI', ('TOC', 'TOCI')), 'H1', 'H2', 'P', T(TR, 'Caption')]
BAD = {'7.2-3': [T(TR, 'P')], '7.2-4': [('Sect', TR)], '7.2-5': [('Sect', ('THead', TR))], '7.2-6': [('Sect', ('TBody', TR))],
       '7.2-7': [('Sect', ('TFoot', TR))], '7.2-8': [T(('TBody', 'TH'))], '7.2-9': [T(('TBody', 'TD'))], '7.2-10': [T(('TR', 'TD', 'P'))],
       '7.2-11': [T(('THead', TR), ('THead', TR), ('TBody', TR))], '7.2-12': [T(('TBody', TR), ('TFoot', TR), ('TFoot', TR))],
       '7.2-13': [T(('TFoot', TR))], '7.2-14': [T(('THead', TR), TR)], '7.2-16': [T(TR, 'Caption', TR)], '7.2-17': [('Sect', ('LI', 'LBody'))],
       '7.2-18': [('Sect', 'LBody')], '7.2-19': [('L', ('LI', 'LBody'), 'P')], '7.2-20': [('L', ('LI', 'P'))], '7.2-26': [('Sect', 'TOCI')],
       '7.2-27': [('TOC', 'TOCI', 'P')], '7.2-28': [('TOC', 'TOCI', 'Caption')], '7.2-36': [T(('THead', TR, 'P'), ('TBody', TR))],
       '7.2-37': [T(('TBody', TR, 'P'))], '7.2-38': [T(('TBody', TR), ('TFoot', TR, 'P'))], '7.2-39': [T('Caption', TR, 'Caption')],
       '7.2-40': [('L', ('LI', 'LBody'), 'Caption')], '7.4.4-1': [('Sect', 'H', 'H')], '7.4.4-2': ['H', 'H1'], '7.4.4-3': ['H1', 'H']}

def make(path, tree):
    """One page whose tags are this tree: a name, or (name, kid, …)."""
    pdf = pikepdf.new(); page = pdf.add_blank_page(page_size=(400, 400)); n, parents, body = 0, [], []
    root = pdf.make_indirect(D(Type=Name.StructTreeRoot))
    def build(x, up):
        nonlocal n
        s, kids = (x, ()) if isinstance(x, str) else (x[0], x[1:]); e = pdf.make_indirect(D(Type=Name.StructElem, S=Name('/' + s), P=up, Pg=page.obj))
        if kids: e.K = A([build(k, e) for k in kids])
        else: e.K = n; parents.append(e); body.append(f'/{s} <</MCID {n}>> BDC BT /F1 9 Tf 20 {380 - 10 * n} Td (word {n}) Tj ET EMC'); n += 1
        return e
    doc = pdf.make_indirect(D(Type=Name.StructElem, S=Name.Document, P=root)); doc.K = A([build(x, doc) for x in tree])
    root.K = doc; root.ParentTree = pdf.make_indirect(D(Nums=A([0, A(parents)]))); page.obj.StructParents = 0; page.obj.Contents = pdf.make_stream('\n'.join(body).encode())
    page.obj.Resources = D(Font=D(F1=D(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)))
    pdf.Root.StructTreeRoot = root; pdf.Root.MarkInfo = D(Marked=True); pdf.Root.Lang = 'en'; pdf.save(path); return str(path)

@pytest.fixture(scope='module')
def results(tmp_path_factory):
    """{rule or 'clean': its summary}, all files in one start of veraPDF."""
    d = tmp_path_factory.mktemp('made'); files = [make(d / f'{k}.pdf', t) for k, t in {'clean': CLEAN, **BAD}.items()]
    r = subprocess.run([VERA, '-p', vera.PROFILE, '--format', 'json', '--maxfailuresdisplayed', '20', *files], capture_output=True, timeout=900)
    rep = json.loads(r.stdout)['report']; got = {os.path.basename(j['itemDetails']['name'])[:-4]: j for j in rep['jobs']}; assert set(got) == {'clean', *BAD}
    return {k: vera.summarize({**rep, 'jobs': [j]}, str(d / f'{k}.pdf'), 1) for k, j in got.items()}

@installed
def test_each_fault_is_found_and_the_clean_file_gets_nothing_extra(results):
    failed = {k: {r['id']: r for r in s['rules']} for k, s in results.items()}
    assert set(BAD) == set(V.ADDED) and not set(failed['clean']) & set(V.ADDED)
    for rule in BAD:
        r = failed[rule].get(rule); assert r, f'{rule} was not found'
        assert r['who'] == 'person' and r['key'] is None and r['pages'] == [1] and r['scope'] == 'wcag'
        assert not {x for x in failed[rule] if x not in V.ADDED} - set(failed['clean']) - {'7.2-15', '7.2-41', '7.2-42', '7.2-43', '7.5-1'}, rule

@installed
def test_what_the_ai_is_sent_leaves_the_28_out(results):
    for k, s in results.items():
        sent = vera.pdfua_check(s); assert not {r['rule'] for r in sent['rules']} & set(V.ADDED) and sent['failed_rules'] == len(sent['rules']), k

# ------------------------------------------------------------------ made-up results
def fault(rule, n, pages=(1,)):
    return {'id': rule, 'spec': 'ISO 14289-1', 'description': f'made-up {rule}', 'severity': None, 'failed': n, 'shown': n, 'scope': 'wcag', 'wcag': ['1.3.1'], 'why': None,
            'unclassified': False, 'tags': ['structure'], 'who': 'person', 'key': None, 'objs': [], 'examples': [], 'pages': list(pages), 'example': None}
def result(*faults, sha=None):
    """A summary as vera.py writes it; sha: made with an earlier profile (no list of rules that didn't run)."""
    s = {'tool': 'veraPDF 1.30.3', 'profile': 'p', 'profile_sha256': sha or vera.profile_sha(), 'rules_not_run': list(V.CANT_RUN), 'seconds': 1, 'compliant': not faults, 'passed_rules': 107 - len(faults),
         'failed_rules': len(faults), 'totals': {'wcag_failed_rules': len(faults), 'wcag_failed_checks': sum(f['failed'] for f in faults), 'ua_only_failed_rules': 0,
                                                 'ua_only_failed_checks': 0, 'unclassified': []}, 'rules': list(faults)}
    if sha: del s['rules_not_run']
    return s

def test_two_results_are_compared_only_with_the_same_rules():
    now, old, none = result(fault('7.2-19', 2)), result(sha=OLD), {'not_run': 'not run: VERAPDF=off'}
    assert V.comparable(now, result()) and V.why_not(now, result()) is None and not vera.outdated(now)
    assert not V.comparable(old, now) and 'a different set of rules' in V.why_not(old, now) and vera.outdated(old)
    assert not V.comparable(none, now) and not V.comparable(None, now) and V.why_not(none, now) == V.why_not(None, now) == 'veraPDF did not run on both files'
    assert not vera.outdated(none) and not vera.outdated(None) and not vera.outdated({})

def test_the_rules_not_checked_are_counted():
    assert V.not_checked(result(), True) == '11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check.'
    assert V.not_checked(result(sha=OLD)) == '39 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them.'
    assert len(V.not_run(result(sha=OLD))) == 39 and V.not_checked({'not_run': 'x'}) is None and '96 rules, 11 not checked' in vera.line(result())

def test_a_fault_of_the_original_is_named_as_one():
    f = fault('7.2-19', 7); assert V.in_original(f, {'7.2-19': fault('7.2-19', 7)}) == 'already in the original' == V.in_original(f, {'7.2-19': fault('7.2-19', 9)})
    assert V.in_original(f, {'7.2-19': fault('7.2-19', 3)}) == '3 in the original' and V.in_original(f, {}) == 'none in the original'

def test_the_request_is_the_same_with_and_without_a_fault_of_the_28():
    a, b = result(), result(fault('7.2-19', 7)); assert vera.pdfua_check(a) == vera.pdfua_check(b) and vera.pdfua_check(b)['compliant'] is True
    c, d = result(fault('7.3-1', 1)), result(fault('7.3-1', 1), fault('7.2-3', 2)); assert vera.pdfua_check(c) == vera.pdfua_check(d) and vera.pdfua_check(d)['failed_rules'] == 1

# ------------------------------------------------------------------ a stand-in for veraPDF
def stand_in(d, *faults, broken=False):
    """A program that answers as veraPDF does: every file has these faults ({rule: count}); broken: it writes no report. Each check is a line of calls.txt."""
    ctx = 'root/document[0]/pages[0](4 0 obj PDPage)'
    rs = [{'specification': 'ISO 14289-1:2014', 'clause': r.split('-')[0], 'testNumber': int(r.split('-')[1]), 'status': 'failed', 'description': f'made-up {r}', 'tags': ['structure'],
           'failedChecks': n, 'checks': [{'context': ctx, 'errorMessage': 'made-up'}] * min(n, 20)} for r, n in dict(faults).items()]
    rep = {'report': {'buildInformation': {'releaseDetails': [{'id': 'apps', 'version': '1.30.3'}]},
                      'jobs': [{'processingTime': {'difference': 1000}, 'validationResult': [{'profileName': 'p', 'compliant': not rs, 'jobEndStatus': 'normal',
                                'details': {'passedRules': 107 - len(rs), 'failedRules': len(rs), 'ruleSummaries': rs}}]}]}}
    (d / 'report.json').write_text('' if broken else json.dumps(rep)); p = d / 'verapdf'
    p.write_text(f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo "veraPDF 1.30.3"; exit 0; fi\necho x >> "{d}/calls.txt"\ncat "{d}/report.json"\n'); p.chmod(0o755); return str(p)
def calls(d): return len((d / 'calls.txt').read_text().split()) if (d / 'calls.txt').exists() else 0
def text(*p):
    with open(os.path.join(*map(str, p)), encoding='utf-8') as f: return html.unescape(f.read())
def issues(R): return [i['text'] for i in json.loads(text(R, 'record.json'))['glance']['issues']]
def vera_row(R): return next(l for l in text(R, 'review.md').split('\n') if l.startswith('| veraPDF: no rule newly failing'))

# ------------------------------------------------------------------ run_api.sh: an audit that is used again
def run_api(src, R, tool):
    r = subprocess.run(['bash', 'run_api.sh', str(src), 'book', 'x'], cwd=HERE, env=env(RUN_DIR=R, INTAKE='off', DECIDE='none', LANG_TAGS='off', KEEP=1, VERAPDF=tool), capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]; return r.stdout + r.stderr

@pytest.fixture(scope='module')
def ran(tmp_path_factory):
    """A small tagged book through run_api.sh with the stand-in; both of its results have one of the 28 faults, seven times."""
    d = tmp_path_factory.mktemp('api'); src = P.build(d / 'book.pdf', [P.text('A line of the page')] * 2, True); tool = stand_in(d, ('7.2-19', 7))
    run_api(src, d / 'run', tool); return d, src, tool

def on_audit(ran, name, saved=None):
    """A run that finds the first run's audit in its folder (a stopped run); saved: its veraPDF result on the original. -> (folder, what was printed)"""
    d, src, tool = ran; R = d / name; shutil.copytree(d / 'run' / '_audit', R / '_audit')
    if saved: (R / '_audit' / 'verapdf.json').write_text(json.dumps(saved))
    return R, run_api(src, R, tool)

def test_an_audit_used_again_checks_the_original_again_once(ran):
    d = ran[0]; digest = text(d, 'run', '_audit', 'digest.json'); assert '7.2-19' not in digest          # not told to the AI
    n = calls(d); R, out = on_audit(ran, 'today'); assert 'reusing the audit' in out and 'on the original again' not in out and calls(d) == n + 1    # the result only
    n = calls(d); R, out = on_audit(ran, 'older', result(sha=OLD))
    assert 'veraPDF on the original again (its set of rules has changed)' in out and calls(d) == n + 2   # the original and the result
    new = json.loads(text(R, '_audit', 'verapdf.json')); assert new['profile_sha256'] == vera.profile_sha() and [r['id'] for r in new['rules']] == ['7.2-19'] and text(R, '_audit', 'digest.json') == digest
    assert '0 newly failing' in vera_row(R) and '| OK |' in vera_row(R)
    row, = [i for i in issues(R) if i.startswith(G.SHORT['7.2-19'])]; assert row == f'{G.SHORT["7.2-19"]} (7 checks, already in the original)'   # one row, not seven
    assert json.loads(text(R, 'record.json'))['verapdf']['before'] == new                                # kept with the book: its next use finds today's

def test_an_original_that_cant_be_checked_again_keeps_its_result(ran, tmp_path):
    src = ran[1]; f = tmp_path / 'verapdf.json'; old = json.dumps(result(sha=OLD)); f.write_text(old)
    bad = tmp_path / 'bad'; bad.mkdir(); r = subprocess.run([sys.executable, 'vera.py', '--renew', src, str(f)], cwd=HERE, env=env(VERAPDF=stand_in(bad, broken=True)), capture_output=True, text=True)
    assert r.returncode == 0 and 'the earlier result is kept' in r.stdout and f.read_text() == old       # never replaced by nothing

# ------------------------------------------------------------------ "Review Again"
def book(tmp_path, monkeypatch, tool, before):
    """A reviewed book whose record holds this earlier result on the original, reviewed again with the stand-in."""
    b = Book(tmp_path, [[['one', 'line'], ['two', 'lines']]], {}); b.first(); rec = b.rec; rec['verapdf'] = {'before': before, 'after': before}
    core.save(os.path.join(b.R, 'record.json'), rec); return b
def again(b, monkeypatch, tool, src=None):
    said = []; s = S.open_session(b.R, b.rec, src, None, src is not None, say=quiet); b.finish(b.desk); s = S.finish_session(b.R, s, b.rec)
    monkeypatch.setenv('VERAPDF', tool); S.reapply(b.R, s, say=said.append); return '\n'.join(map(str, said))

def test_review_again_checks_the_original_again_once(tmp_path, monkeypatch):
    d = tmp_path / 'v'; d.mkdir(); tool = stand_in(d, ('7.2-3', 2)); b = book(tmp_path, monkeypatch, tool, result(sha=OLD))
    said = again(b, monkeypatch, tool); assert 'veraPDF on the original again' in said and calls(d) == 2
    v = b.rec['verapdf']; assert v['before']['profile_sha256'] == vera.profile_sha() and [r['id'] for r in v['before']['rules']] == ['7.2-3']
    assert '0 newly failing' in vera_row(b.R) and f'{G.SHORT["7.2-3"]} (2 checks, already in the original)' in issues(b.R)
    assert re.search(r'\*\*veraPDF \(WCAG 2\.2 machine checks\):\*\* .* · 0 newly failing · 11 rules not checked\n', text(b.R, 'review.md'))
    page = text(b.R, 'review.html'); assert '0 newly failing' in page and V.not_checked(v['after'], G.contrast.of(b.rec) is not None) in page
    was = calls(d); assert 'again' not in again(b, monkeypatch, tool) and calls(d) == was + 1            # the result only

def test_review_again_without_a_new_check_compares_nothing(tmp_path, monkeypatch):
    """The original can't be checked again: no fault is called new, and the report says why, in the same words everywhere."""
    d = tmp_path / 'v'; d.mkdir(); tool = stand_in(d, ('7.2-3', 2)); b = book(tmp_path, monkeypatch, tool, result(fault('7.3-1', 1), sha=OLD)); why = V.why_not(result(sha=OLD), result())
    monkeypatch.setattr(S, 'original_again', lambda *a, **k: None); again(b, monkeypatch, tool); rec, md, page = b.rec, text(b.R, 'review.md'), text(b.R, 'review.html')
    assert f'not compared: {why}' in vera_row(b.R) and '**CHECK**' in vera_row(b.R) and '**newly failing**' not in md and 'newly failing: not checked' in page and why in page
    assert f'{G.SHORT["7.2-3"]} (2 checks)' in issues(b.R) and 'newly_failing' not in rec['glance']['verapdf'] and rec['glance']['verapdf']['not_compared'] == why
    assert 'before (a different set of rules)'.lower() in md.lower() and 'original checked with a different set of rules' in md and 'made-up 7.2-3' in md
    assert not re.search(r'\d+ → \d+ failed checks', page) and 'fixed ·' not in vera_row(b.R)
    ev = evidence._vera(rec, rec['glance'])[1]; assert 'in the original' not in ev and '11 of the 107 rules were not checked' in ev

def test_a_failed_check_of_the_original_keeps_the_earlier_result(tmp_path, monkeypatch):
    d = tmp_path / 'v'; d.mkdir(); tool = stand_in(d, broken=True); old = result(sha=OLD); said = []; monkeypatch.setenv('VERAPDF', tool)
    assert S.original_again({'verapdf': {'before': old}}, '/nowhere.pdf', str(tmp_path), {}, said.append) is None and 'could not check the original again' in '\n'.join(said)
    assert S.original_again({'verapdf': {'before': result()}}, '/nowhere.pdf', str(tmp_path), {}, said.append) is None and calls(d) == 1      # today's rules: not asked

# ------------------------------------------------------------------ the batch summary
NOTE = '11 of the 107 rules were not checked in any book, because veraPDF could not run them.'
def test_the_words_of_a_batch():
    assert V.batch_note([11, 11, 0, None]) == NOTE and V.batch_note([]) is None and V.batch_note([0]) is None
    assert V.batch_note([39, 11]) == 'Between 11 and 39 of the 107 rules were not checked, depending on the book, because veraPDF could not run them.'

def test_a_batch_says_once_which_rules_were_not_checked(ran, setup, monkeypatch):
    """summary.md, summary.html and the app's batch page, from a finished book in a batch folder."""
    B = setup / 'runs' / 'batches' / 'bx'; shutil.copytree(ran[0] / 'run', B / 'one'); H.summary_html(str(B)); assert text(B, 'summary.html').count(NOTE) == 1
    e = env(RUNS_DIR=setup / 'runs', VERAPDF=ran[2], SUMMARY_ONLY='1'); r = subprocess.run(['bash', 'batch_api.sh', 'bx'], cwd=HERE, env=e, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and text(B, 'summary.md').count(NOTE) == 1, r.stdout + r.stderr
    st = BT.state(settings(setup), 'bx'); assert st['vera_note'] == NOTE and BT.state(settings(setup), 'bx', with_dashboard=False)['vera_note'] is None
    assert "(s.vera_note ? ' veraPDF: ' + esc(s.vera_note) : '')" in text(HERE, 'webapp', 'batch.js')

def test_the_batch_summary_compares_nothing_across_two_profiles():
    code = text(HERE, 'batch_api.sh'); cell = code[code.index('    if verarules.comparable(vb, va)'):code.index("    dash = f' · [dashboard]")]
    def ua(vb, va): ns = {'verarules': V, 'vb': vb, 'va': va}; exec('if 1:\n' + cell, ns); return ns['ua']
    f = fault('7.2-3', 2); assert ua(result(), result(f)) == '0 → 1 (**1 new**)' and ua(result(sha=OLD), result(f)) == '1 (original not compared)' and ua({}, result(f)) == 'not run'
