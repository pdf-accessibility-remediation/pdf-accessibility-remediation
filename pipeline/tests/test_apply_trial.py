"""test_apply_trial.py: #220, apply.py's trial mode for the review page's trial run (`--trial=moves|lang`).

    python -m pytest tests/test_apply_trial.py -q

The trial stops once what dry_run() reads is final (moves: after the figure step; lang: once the language step's entry is
final, before fix_backmatter), writes its log there and no PDF, and exits 0. What dry_run() keeps from it (trial_result,
trial_lang.json) must equal a full apply's, on figure moves, section moves made and refused, a language order with a
refused place and a fixed-rule span, and a language order whose entry is dropped (nothing tagged). Production (check
mode off) stops there; check mode (APPLY_TREE_CHECK=1, the tests) still runs the later steps and a throwaway save, with
the log the one written at the stop, and a stale index there still stops the run. Only dry_run() passes --trial.
No model; veraPDF is off.
"""

import ast, os, sys, json, hashlib, inspect, pathlib, subprocess
import pytest

PIPE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PIPE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_synthetic import figure_pdf, sections_pdf  # noqa: E402
from test_lang_trial import _make_sample  # noqa: E402
from review import core  # noqa: E402
from lib import langtrial  # noqa: E402
import langpdf, pipesrc  # noqa: E402

# A test-only way to make a step past the stop find a stale index: the step's first call runs apply.py's own _stale(),
# as a kept index that differs would (no hook in apply.py itself). The step has its run as its first argument, or, while it
# stands in apply.py, among that file's globals
TRACE = r"""
import sys, runpy
at = sys.argv[1]; sys.argv = sys.argv[2:]
def tr(frame, event, arg):
    if event == 'call' and frame.f_code.co_name == at:
        run = frame.f_locals.get('run') or frame.f_globals.get('run')
        if run is not None:
            from lib import apply_run
            apply_run._stale(run, 'test: a stale index in ' + at)
    return None
sys.settrace(tr)
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def apply(src, wo, out, trial=None, check=True, stale_at=None, env=None):
    """apply.py on src with the order wo (a dict): (the finished process, its log or None)."""
    wp = out + '.wo.json'
    pathlib.Path(wp).write_text(json.dumps(wo))
    args = [str(src), wp, out] + ([f'--trial={trial}'] if trial else [])
    e = dict(os.environ, VERAPDF='off', APPLY_TREE_CHECK='1' if check else '', **(env or {}))
    for k in set(core.DRYRUN_ENV) - set(core.TREE_CHECK_ENV):
        e.pop(k, None)
    if stale_at:
        e.pop('APPLY_TREE_STALE_LOG', None)  # this stop is the test's own: never in the session's ledger (conftest)
    cmd = [sys.executable] + (['-c', TRACE, stale_at] if stale_at else []) + [os.path.join(PIPE, 'apply.py')] + args
    r = subprocess.run(cmd, cwd=PIPE, env=e, capture_output=True, text=True, timeout=600)
    return r, (
        json.loads(pathlib.Path(out + '.log.json').read_text(encoding='utf-8'))
        if os.path.exists(out + '.log.json')
        else None
    )


def same_trial(tmp_path, src, wo, mode, check, env=None):
    """A full apply and a trial of the same order: the trial wrote no PDF, its log says so, and what dry_run() keeps is the
    same. Returns (full log, trial log)."""
    r0, full = apply(src, wo, str(tmp_path / 'full.pdf'), check=check, env=env)
    r1, tri = apply(src, wo, str(tmp_path / 'trial.pdf'), trial=mode, check=check, env=env)
    assert r0.returncode == 0 and r1.returncode == 0, r0.stderr[-2000:] + r1.stderr[-2000:]
    assert (tmp_path / 'full.pdf').is_file() and not (tmp_path / 'trial.pdf').exists()
    assert tri['trial'] == mode and 'trial' not in full
    assert core.trial_result(tri, 0, None) == core.trial_result(full, 0, None)
    assert 'rejected:' in r0.stdout and 'rejected:' not in r1.stdout  # the end's lines: never reached by a trial
    if check:
        assert f'trial ({mode}): check mode ran the later steps and the save' in r1.stdout, r1.stdout[-2000:]
    else:
        assert f'trial ({mode}): stopped once' in r1.stdout and 'check mode' not in r1.stdout, r1.stdout[-2000:]
    return full, tri


def trial_lang_bytes(tmp_path, name, pdf, ai, lp, log):
    d = tmp_path / name
    d.mkdir()
    return pathlib.Path(langtrial.save_trial(str(d), pdf, ai, lp, log, 0)).read_bytes()


CHECK = pytest.mark.parametrize('check', [True, False], ids=['check', 'production'])


@CHECK
def test_a_figure_move_is_the_same_in_a_trial(tmp_path, check):
    src = figure_pdf(tmp_path / 'book.pdf')
    sha = hashlib.sha256(pathlib.Path(src).read_bytes()).hexdigest()
    wo = core.trial_order(
        {
            'schema': 'workorder/0.1',
            'source': {'sha256': sha},
            'alt': [{'obj': '16 0', 'alt': 'A blue box'}],
            'fix_figure_order': False,
        }
    )
    full, tri = same_trial(tmp_path, src, wo, 'moves', check)
    assert len(full['figure_moves']) == 1


@CHECK
@pytest.mark.parametrize('before_page', [3, 99], ids=['made', 'refused'])
def test_a_section_move_made_or_refused_is_the_same_in_a_trial(tmp_path, check, before_page):
    src = sections_pdf(tmp_path / 'sections.pdf')
    full, tri = same_trial(
        tmp_path,
        src,
        {'schema': 'workorder/0.1', 'move_section': {'pages': [2, 2], 'before_page': before_page}},
        'moves',
        check,
    )
    (sm,) = core.section_moves(full)
    assert ('made' if before_page == 3 else 'refused') in sm, sm
    if before_page == 99:
        assert (
            sm['refused'] == 'the place to move this section to was not found'
        )  # without the log's own "move 1 (PDF 2-2): "


def test_two_section_moves_refused_for_one_reason_stay_two(tmp_path):
    """208r condition 1: core.section_moves pairs the refusals with the moves by their order, so none is left out."""
    src = sections_pdf(tmp_path / 'sections.pdf')
    r, log = apply(
        src,
        {'schema': 'workorder/0.1', 'move_section': [{'pages': [2, 2], 'before_page': 99}] * 2},
        str(tmp_path / 'out.pdf'),
    )
    assert r.returncode == 0, r.stderr[-2000:]
    assert [x['op'] for x in log['rejected']] == ['move_section'] * 2
    assert len(core.section_moves(log)) == 2 and all('refused' in x for x in core.section_moves(log))


@CHECK
def test_the_language_trial_is_the_same_in_a_trial(tmp_path, check):
    """A refused place (a pixel difference on one run), a fixed-rule kana span and its held places, spoken text."""
    R, pdf, ai = _make_sample(tmp_path)
    run_wo, lp = langtrial.trial_workorder(ai, core.trial_order(ai))
    full, tri = same_trial(tmp_path, pdf, run_wo, 'lang', check, env={'APPLY_TEST_PIXEL_FAIL_RUN': '1:1'})
    a = trial_lang_bytes(tmp_path, 'a', pdf, ai, lp, full)
    assert a == trial_lang_bytes(tmp_path, 'b', pdf, ai, lp, tri)
    c = json.loads(a)['apply_language_parts']
    assert (
        c['refused_places']
        and c['rule_spans']
        and any(s.get('source') == 'rule' for s in full['language_parts']['spans'])
    ), c


@CHECK
def test_a_language_order_that_tags_nothing_drops_the_entry_in_a_trial_too(tmp_path, check):
    src = langpdf.build(str(tmp_path / 'l.pdf'), [{'text': 'A plain English line of text.'}])
    ai = {
        'document': {'lang': 'en'},
        'language_parts': {
            'version': 3,
            'forms': [{'key': 'unk|nowhere', 'form': 'nowhere', 'tag': True, 'lang': 'fr'}],
            'parts': [],
        },
    }
    run_wo, lp = langtrial.trial_workorder(ai, core.trial_order(ai))
    full, tri = same_trial(tmp_path, src, run_wo, 'lang', check)
    assert 'language_parts' not in full and 'language_parts' not in tri
    assert trial_lang_bytes(tmp_path, 'a', src, ai, lp, full) == trial_lang_bytes(tmp_path, 'b', src, ai, lp, tri)


@pytest.mark.parametrize('mode, at', [('moves', 'fix_language_parts'), ('lang', 'fix_tabs')])
def test_a_stale_index_past_the_stop_still_stops_a_checked_trial(tmp_path, mode, at):
    """Check mode runs the steps a production trial skips, each checked as before: a stale index there stops the run (the
    marker line run_apply() raises on), and the log on disk is the one written at the stop."""
    src = figure_pdf(tmp_path / 'book.pdf')
    r, log = apply(src, {'schema': 'workorder/0.1'}, str(tmp_path / 'trial.pdf'), trial=mode, stale_at=at)
    assert r.returncode != 0 and f'TREE INDEX STALE: test: a stale index in {at}' in r.stderr, r.stderr[-2000:]
    assert log['trial'] == mode and not (tmp_path / 'trial.pdf').exists()
    r, log = apply(src, {'schema': 'workorder/0.1'}, str(tmp_path / 'prod.pdf'), trial=mode, check=False, stale_at=at)
    assert r.returncode == 0 and log['trial'] == mode  # production never runs that step


@pytest.mark.parametrize('extra', [['--trial=both'], ['--trial'], ['moves'], ['--trial=moves', '--trial=lang']])
def test_an_unknown_argument_stops_apply_before_anything(tmp_path, extra):
    src = figure_pdf(tmp_path / 'book.pdf')
    wp = tmp_path / 'wo.json'
    wp.write_text('{}')
    out = tmp_path / 'out.pdf'
    r = subprocess.run(
        [sys.executable, os.path.join(PIPE, 'apply.py'), str(src), str(wp), str(out)] + extra,
        cwd=PIPE,
        capture_output=True,
        text=True,
        env=dict(os.environ, VERAPDF='off'),
    )
    assert (
        r.returncode != 0
        and 'unknown argument' in r.stderr
        and not out.exists()
        and not os.path.exists(str(out) + '.log.json')
    )


def test_run_apply_passes_the_trial_and_only_dry_run_asks_for_one(tmp_path, monkeypatch):
    src = figure_pdf(tmp_path / 'book.pdf')
    (tmp_path / 'o').mkdir()
    code, log = core.run_apply(str(src), {'schema': 'workorder/0.1'}, str(tmp_path / 'o' / 'out.pdf'), trial='moves')
    assert code == 0 and log['trial'] == 'moves' and not (tmp_path / 'o' / 'out.pdf').exists()
    # dry_run: lang when the language trial is built, moves otherwise
    seen = []
    monkeypatch.setattr(
        core, 'run_apply', lambda p, wo, out, **k: (seen.append(k.get('trial')), (0, {'figure_moves': []}))[1]
    )
    monkeypatch.setenv('REVIEW_DRYRUN', 'fresh')
    R = tmp_path / 'run'
    R.mkdir()
    core.save(str(R / 'workorder.ai.json'), {'schema': 'workorder/0.1'})
    core.dry_run(str(R), str(src))
    (tmp_path / 'lang').mkdir()
    LR, lpdf, _ = _make_sample(tmp_path / 'lang')
    core.dry_run(LR, lpdf)
    assert seen == ['moves', 'lang']


def test_only_dry_run_asks_for_a_trial_in_the_source():
    # the real apply (run_api.sh, batch_api.sh) and the draft never stop early
    for f in ('run_api.sh', 'batch_api.sh'):
        text = pathlib.Path(PIPE, f).read_text(encoding='utf-8')
        assert '--trial' not in text, f
    assert 'trial' not in inspect.getsource(core.draft_pdf)
    trees = [pipesrc.parsed(text) for text in pipesrc.MODULES.values() if 'run_apply' in text]
    made = [n for tree in trees for n in ast.walk(tree) if isinstance(n, ast.Call)]
    calls = [ast.unparse(n) for n in made if ast.unparse(n.func).endswith('run_apply')]
    want = "run_apply(pdf, run_wo, os.path.join(tmp, 'out.pdf'), trial='lang' if trial_lp is not None else 'moves', role=role)"
    # the trial run, the draft, and the alt text of an edited copy (review/altapplied.py)
    assert len(calls) == 3 and [c for c in calls if 'trial=' in c] == [want], calls
    # what comes back is taken in this order: the exit code, then the log
    taken = [ast.dump(n) for n in ast.walk(ast.parse(inspect.getsource(core.dry_run))) if isinstance(n, ast.Assign)]
    assert ast.dump(ast.parse(f'code, log = {want}').body[0]) in taken
    assert "trial='lang' if trial_lp is not None else 'moves'" in inspect.getsource(
        core.dry_run
    )  # the choice is hashed into dryrun_key()
