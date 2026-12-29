"""#223 07, Patrick's item 1: the app draws a run's report page from the run's own record.json and review.md with the
current code (webapp/pages.py), keeps it in its own folder, and writes nothing into the run folder."""

import os, json, glob, shutil, hashlib, subprocess
import pytest
from test_untagged_state import make_run, rec
from webapp import pages as PG
from review import core

HERE = os.path.dirname(os.path.abspath(__file__))
OLD = '<!doctype html><html><head><title>old</title></head><body><header class="top"><h1>Review</h1></header><main id="main">OLD PAGE</main></body></html>'


def shas(R):
    out = {}
    for d, _, fs in os.walk(R):
        for f in fs:
            p = os.path.join(d, f)
            with open(p, 'rb') as fh:
                out[os.path.relpath(p, R)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def old_run(tmp_path):
    R = make_run(tmp_path, 'b', rec())
    with open(os.path.join(R, 'review.html'), 'w', encoding='utf-8') as f:
        f.write(OLD)  # the page an older code stored
    J = str(tmp_path / '.app')
    os.makedirs(J)
    return R, J


def h2s(h):
    import re

    return [re.sub(r'<[^>]+>', '', m) for m in re.findall(r'<h2[^>]*>(.*?)</h2>', h.split('<script')[0])]


def test_an_old_run_gets_the_new_page_and_its_folder_is_unchanged(tmp_path):
    R, J = old_run(tmp_path)
    before = shas(R)
    h = PG.page(R, J)
    assert h and 'OLD PAGE' not in h and h2s(h) == ['Ready to Ship?', 'To-Do (3)', 'Deferred (0)', 'Record']
    assert shas(R) == before  # nothing written into the run, not even a lock file
    assert (
        len(glob.glob(os.path.join(J, 'pages', '*.html'))) == 1
        and len(glob.glob(os.path.join(J, 'pages', '*.key'))) == 1
    )
    assert PG.page(R, J) == h and shas(R) == before  # the second request reads the kept page


def test_an_edit_to_the_record_builds_the_page_again(tmp_path):
    R, J = old_run(tmp_path)
    h1 = PG.page(R, J)
    _, html_p, _ = PG.cache_paths(R, J)
    t1 = os.stat(html_p).st_mtime_ns
    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f:
        r = json.load(f)
    r['verify']['untagged_added']['chars'] = 2  # now the run itself left text untagged: Failed
    core.save(os.path.join(R, 'record.json'), r)
    h2 = PG.page(R, J)
    assert h2 != h1 and os.stat(html_p).st_mtime_ns != t1 and 'Safety Checks:</span> Failed</h3>' in h2


def test_a_run_with_no_sections_keeps_its_stored_page_with_a_note(tmp_path):
    R, J = old_run(tmp_path)
    with open(os.path.join(R, 'record.json'), encoding='utf-8') as f:
        r = json.load(f)
    r.pop('sections')
    r.pop('sections_version')
    core.save(os.path.join(R, 'record.json'), r)
    notes = []
    assert PG.page(R, J, notes.append) is None and not glob.glob(os.path.join(J, 'pages', '*.html'))
    assert len(notes) == 1 and 'not built with the current code' in notes[0] and 'the stored page is shown' in notes[0]


def test_a_busy_run_keeps_its_stored_page(tmp_path, monkeypatch):
    R, J = old_run(tmp_path)
    open(os.path.join(R, '.record.lock'), 'a').close()  # a run the app has locked before: the lock is taken
    from lib import runlock

    monkeypatch.setattr(runlock, 'REQUEST_WAIT', 0.2)
    notes = []
    import threading

    got, out = threading.Event(), {}

    def hold():
        with runlock.record_lock(R, 5):
            got.set()
            out['go'] = threading.Event()
            out['go'].wait(5)

    t = threading.Thread(target=hold)
    t.start()
    got.wait(5)
    try:
        assert PG.page(R, J, notes.append) is None and 'busy' in notes[0]
    finally:
        out['go'].set()
        t.join()
    assert PG.page(R, J) is not None  # free again: built


def test_the_app_serves_the_built_page_on_the_run_page_and_a_previous_result():
    with open(os.path.join(HERE, '..', 'webapp', 'server.py'), encoding='utf-8') as f:
        src = f.read()
    assert 't = PG.page(os.path.realpath(R), J, applog) or t' in src and 't = PG.page(d, J, applog) or t' in src


def test_review_md_in_the_app_counts_what_the_page_counts(tmp_path):
    """#227: an older run's review.md keeps its stored numbers on disk; in the app its Overview says today's, as the page does."""
    import re, report_html as H

    R, J = old_run(tmp_path)
    p = os.path.join(R, 'record.json')
    with open(p, encoding='utf-8') as f:
        r = json.load(f)
    now = H.glance_of(R, r)['needs_person']['total']
    text = '# Review\n\n## Overview\n\n**Needs a person:** 99 (0 deferred by the AI)\n\nAutomated checks are evidence, not legal sign-off.\n\n## Automated Checks\n\n| kept |\n'
    r['glance'] = {'schema': 'glance/0.7', 'needs_person': {'total': 99}}
    core.save(p, r)
    before = shas(R)
    t = PG.overview(R, text)
    assert re.search(r'\*\*Needs a person:\*\* (\d+)', t).group(1) == str(now) != '99'
    assert t.count('## Overview') == 1 and t.endswith('## Automated Checks\n\n| kept |\n') and shas(R) == before
    r['glance'] = H.glance_of(R, r)
    core.save(p, r)
    assert PG.overview(R, text) == text  # current already: as it is
    r['glance'] = {}
    r.pop('sections_version')
    core.save(p, r)
    assert PG.overview(R, text) == text  # a record with no sections: as stored
    with open(os.path.join(HERE, '..', 'webapp', 'server.py'), encoding='utf-8') as f:
        assert 'md_page(PG.overview(d, t, applog)' in f.read()


R220 = sorted(glob.glob(os.path.join(HERE, '..', '..', 'runs', 'batches', 'r220fin-a', 'bringing')))


@pytest.mark.skipif(not R220, reason='the r220fin runs are local only (never committed)')
def test_a_copy_of_an_r220fin_run(tmp_path):
    """A cp -c copy of an old run (made before #223): the new order, and every file in its folder unchanged."""
    R = str(tmp_path / 'bringing')
    subprocess.run(['cp', '-c', '-R', R220[0], R], check=True)
    J = str(tmp_path / '.app')
    os.makedirs(J)
    before = shas(R)
    h = PG.page(R, J)
    assert (
        h and h2s(h)[:2] == ['Ready to Ship?', h2s(h)[1]] and h2s(h)[1].startswith('To-Do (') and h2s(h)[-1] == 'Record'
    )
    assert shas(R) == before
    shutil.rmtree(R)
