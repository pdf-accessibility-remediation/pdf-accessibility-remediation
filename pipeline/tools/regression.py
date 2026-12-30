"""regression.py: does the pipeline still turn the baseline books into the same result? No model, no cost.

    python3 tools/regression.py [--books hawaii3,northkorea] [--jobs N] [--out DIR] [--keep]
    python3 tools/regression.py --update --reason "why the output changed" [--seed RUNS_BATCH_DIR] [--from-dir DIR]

Each baseline book (tests/baseline/<book>/) holds a saved model reply (reply.txt, with reply.txt.meta.json: the
original model and temperature, and for a scanned book the OCR-word list the reply was written for: fingerprint,
size, list), the review.md it gave, and expect.json: a fingerprint of its record.json (veraPDF
rules before and after, what apply.py did, what the work-order checks dropped, the tag tree verify.py counted).
Each book is run again with run_api.sh REPLY= (the saved reply, so no API call) and compared:
  - expect.json, field by field;
  - review.md, line by line, leaving out "Time:", the run-start line and "Libraries:" (they change on every run or
    with the Python version: tools/compare_runs.py's rule, plus Libraries), and the version number in the veraPDF line
    (whatever veraPDF is installed; its profile hash is still compared);
  - checks that hold whatever the baseline says: veraPDF ran, no more WCAG rules fail after than before, nothing failed
    in apply, no page looks different, no page's text changed, the original is unchanged.
Every run's apply.py runs in its check mode (APPLY_TREE_CHECK=1, #93 Part 3 C2): wherever it would use its kept tag-tree
index it walks again and compares; a stop (the line "TREE INDEX STALE: …" in the run's log) fails the book.
An untagged book's folder also holds _intake/ (intake.json, intake.pdf): the intake result its reply was written for,
reused with INTAKE_REUSE=1, so OCR and auto-tagging (which vary with the Tesseract and OpenDataLoader versions) are not
rerun; tools/intake_cases.py tests intake itself.
A book whose run had the language step's decisions or page readings also holds lang_reply.json and pages_reply.json
(#74), written by --seed from its record.json and replayed with LANG_REPLY= and PAGES_REPLY= (no cost, no network);
a book without them replays with the language step not run, as before.
Exit 0 when every book matches, 1 otherwise. Needs veraPDF (vera.py --check); without it nothing is compared.
--jobs N (default: $JOBS, as for batch_api.sh, else 1) runs N books at once; each needs about 0.5-1.5 GB of memory.

--update reruns the books (or reads finished runs from --from-dir DIR/<book>/, e.g. a CI artifact) and writes their
review.md and expect.json as the new baseline, adding the reason to tests/baseline/UPDATES.md. Use it only when every
difference is one the change meant to make. --seed DIR copies each book's reply from DIR/<book>/record.json first
(DIR is a batch folder such as ../runs/batches/all9-v8, or one run folder such as ../runs/ilokano/base1 for a single
--books entry; an untagged book's _intake/ is copied too): needed once. After a
new prompt version the saved replies are replayed under the prompt they were made with (a note says so) until they are seeded again.
"""

import sys, os, re, json, shutil, hashlib, argparse, datetime, subprocess, tempfile, difflib, time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
PIPE = os.path.dirname(HERE)
ROOT = os.path.dirname(PIPE)
sys.path.insert(0, HERE)
sys.path.insert(1, PIPE)
import compare_runs
from lib import contrast, replay

BASE = os.path.join(PIPE, 'tests', 'baseline')
BOOKS = ['hawaii3', 'northkorea']
IGNORE = [re.compile(r'^Libraries: ')]  # with compare_runs.VOLATILE: Time and the run-start line
VERAPDF_VERSION = re.compile(
    r'^(veraPDF )\d+(?:\.\d+)+'
)  # the installed veraPDF's version (Homebrew's 1.30.3 calls itself 1.30.0):


def same_tool(lines):
    return [VERAPDF_VERSION.sub(r'\1(version)', l) for l in lines]  # compared without it; the profile hash still counts


def prompt_name():
    return re.search(
        r"^PROMPT_NAME = '([^']+)'", open(os.path.join(PIPE, 'decide.py'), encoding='utf-8').read(), re.M
    ).group(1)


def sample(book):
    for d in sorted(os.listdir(os.path.join(ROOT, 'samples'))):
        p = os.path.join(ROOT, 'samples', d, f'{book}.pdf')
        if os.path.exists(p):
            return p
    sys.exit(f'no sample named {book}.pdf under samples/')


def fingerprint(r):
    """The parts of record.json the baseline holds: what changes when the pipeline's result changes, not timing or cost."""

    def vera(v):
        return {'totals': v.get('totals'), 'failed': {x['id']: x.get('failed') for x in v.get('rules') or []}}

    a, v, con = r['apply'], r['verify'], contrast.of(r)
    return {
        'verapdf': {k: vera(r['verapdf'][k]) for k in ('before', 'after')},
        'apply': {
            'applied': a.get('applied'),
            **{k: len(a.get(k) or []) for k in ('rejected', 'failed', 'deferred', 'empty_notes_removed')},
        },
        'validation_dropped': sorted(f'{d.get("where")}: {d.get("why")}' for d in r.get('validation_dropped') or []),
        'verify': {
            'tree_types': v['tree'].get('types'),
            'headings': v['headings'].get('counts'),
            'skipped_levels': v['headings'].get('skipped_levels'),
            'figures': v.get('figures'),
            'structure': {
                k: len(x) if isinstance(x, list) else x
                for k, x in v['structure'].items()
                if not k.endswith('_examples')
            },
            'pixel_pages_differing': v.get('pixel_pages_differing'),
            'text_pages_changed': v.get('text_pages_changed'),
            'untagged_chars': v.get('untagged_chars'),
            'artifact_chars': v.get('artifact_chars'),
            'contrast': {
                'state': contrast.state(con),
                **{k: len(con.get(k) or []) for k in ('below_limit', 'cant_tell')},
            }
            if con
            else None,
        },
    }


def invariants(r, src):
    """What must hold for any good run, whatever the baseline says."""
    bad, vb, va = [], r['verapdf'].get('before') or {}, r['verapdf'].get('after') or {}
    if 'not_run' in va or 'totals' not in va:
        bad.append('veraPDF did not run on the result')
    elif va['totals']['wcag_failed_rules'] > (vb.get('totals') or {}).get('wcag_failed_rules', 0):
        bad.append(
            f'more WCAG rules fail after ({va["totals"]["wcag_failed_rules"]}) than before ({vb["totals"]["wcag_failed_rules"]})'
        )
    if r['apply'].get('failed'):
        bad.append(f'apply.failed: {len(r["apply"]["failed"])} steps')
    if r['verify'].get('pixel_pages_differing'):
        bad.append(f'pages look different: {r["verify"]["pixel_pages_differing"][:10]}')
    if r['verify'].get('text_pages_changed'):
        bad.append(f'page text changed: {r["verify"]["text_pages_changed"][:10]}')
    if r['document']['sha256'] != hashlib.sha256(open(src, 'rb').read()).hexdigest():
        bad.append('the original PDF changed')
    bm = r['verify'].get('backmatter') or {}  # #209 (review 06 L3): a BibEntry or Index out of place, or
    if bm.get('problems'):
        bad.append(f'back matter: {bm["problems"]} tags out of place')  #   counts that differ from
    if bm.get('matches_apply') is False:
        bad.append("back matter: verify counts differ from apply.py's")  #   what apply wrote
    return bad


def diff(a, b, path=''):
    """[(field, baseline value, new value)] where two fingerprints differ."""
    if isinstance(a, dict) and isinstance(b, dict):
        return [
            d
            for k in sorted(set(a) | set(b), key=str)
            for d in diff(a.get(k), b.get(k), f'{path}.{k}' if path else str(k))
        ]
    return [] if a == b else [(path, a, b)]


STALE_MARK = 'TREE INDEX STALE:'  # printed by apply.py's check mode (APPLY_TREE_CHECK=1)


def own_prompt(meta):
    """(the prompt file the baseline's replies were made with, or None for decide.py's own, a note to print). A saved reply is replayed under its own
    prompt, never as an answer to a newer one: what today's prompt changes in the AI's answers shows only after a re-seed."""
    was, now = os.path.basename(meta.get('prompt') or ''), prompt_name()
    if not was or was == now:
        return None, None
    path = os.path.join(ROOT, 'prompts', was)
    if not os.path.isfile(path):
        sys.exit(
            f'the baseline replies were made with {was}, which is not in prompts/, and decide.py uses {now}: re-seed the baseline (a paid run, then --update --seed; see docs/testing.md)'
        )
    return (
        path,
        f'note: the baseline replies were made with {was} and are replayed under it; decide.py now uses {now}, which this test does not cover until a re-seed (docs/testing.md)',
    )


def run_book(book, run_dir, compare=False, prompt=None):
    """run_api.sh on the sample with the saved reply: None when it finished, else why not (with the end of its log).
    compare: REPLAY_MODE=compare, for code that changed what the AI would be shown (lib/replay.py). prompt: own_prompt()'s file.
    Runs in a worker thread with --jobs, so it reports instead of exiting."""
    env = dict(
        os.environ, REPLY=os.path.join(BASE, book, 'reply.txt'), RUN_DIR=run_dir, AUTO='1', APPLY_TREE_CHECK='1'
    )  # always: apply.py checks its kept tag-tree index against a new walk (#93 C2, review 12 M3)
    for k in (
        'REPLY_OVERRIDE',
        'LANG_REPLY',
        'PAGES_REPLY',
        'AI_RETRY',
        'DECIDE',
        'ESTIMATE',
        'REVIEW',
        'REPLAY_REQUIRED',
        'REPLAY_MODE',
        'INTAKE',
        'FROM',
        'PAGE_READS',
        'LANG_TAGS',
        'WORKORDER_PROMPT',
        *replay.OPTIONS,
    ):
        env.pop(k, None)
    if prompt:
        env['WORKORDER_PROMPT'] = prompt
    if compare:
        env['REPLAY_MODE'] = 'compare'
    if not os.path.isfile(env['REPLY'] + '.meta.json'):
        return 'missing baseline metadata'
    if 'saved_steps' in replay.read(env['REPLY'] + '.meta.json'):
        env['REPLAY_REQUIRED'] = '1'
    elif any(os.path.exists(os.path.join(BASE, book, f)) for f in ('lang_reply.json', 'pages_reply.json')):
        return 'optional baseline files require saved step metadata'
    frozen = os.path.join(BASE, book, '_intake')
    if os.path.exists(os.path.join(frozen, 'intake.json')):
        replay.copy_intake(frozen, os.path.join(run_dir, '_intake'))
        env['INTAKE_REUSE'] = '1'
    env['PATH'] = os.path.dirname(sys.executable) + os.pathsep + env.get('PATH', '')  # run_api.sh's python3 is this one
    log = run_dir + '.log'
    with open(log, 'w') as f:
        rc = subprocess.run(
            ['bash', os.path.join(PIPE, 'run_api.sh'), sample(book), book, 'regression'],
            env=env,
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    text = open(log, encoding='utf-8', errors='replace').read()
    if STALE_MARK in text:  # apply.py's check mode stopped: fails the book, whatever else happened
        return (
            '\n'.join(l for l in text.splitlines() if STALE_MARK in l)
            + f'\napply.py stopped in its check mode; log: {log}'
        )
    if rc != 0 or not os.path.exists(os.path.join(run_dir, 'record.json')):
        return ''.join(open(log).readlines()[-30:]) + f'run_api.sh failed (exit {rc}); log: {log}'
    return None


def seed(src_dir, books):
    for b in books:
        p = os.path.join(src_dir, b, 'record.json')
        if not os.path.exists(p) and len(books) == 1:
            p = os.path.join(src_dir, 'record.json')  # a single run folder: runs/<name>/<label>
        if not os.path.exists(p):
            sys.exit(f'--seed: no {p}')
        r = json.load(open(p, encoding='utf-8'))
        if not r.get('raw_reply'):
            sys.exit(f'--seed: {p} holds no raw_reply')
        if replay.comparing(r.get('replay') or {}):
            sys.exit(
                f'--seed: {p} is a comparison of changed code (REPLAY_MODE=compare), never a baseline: seed from the run it replayed'
            )
        os.makedirs(os.path.join(BASE, b), exist_ok=True)
        prompt = os.path.basename(r['run'].get('prompt_file') or '')
        if prompt and prompt != prompt_name():
            sys.exit(f"--seed: {b}'s reply was made with {prompt}, but decide.py uses {prompt_name()}")
        old_in, new_in = os.path.join(os.path.dirname(p), '_intake'), os.path.join(BASE, b, '_intake')
        replay.export(r, os.path.join(BASE, b, 'reply.txt'), baseline=True)
        if os.path.exists(os.path.join(old_in, 'intake.pdf')):
            replay.copy_intake(old_in, new_in)
        elif os.path.isdir(new_in):
            sys.exit(f'--seed: {b} has a stale frozen intake')
        if local := replay.local_paths(os.path.join(BASE, b)):
            sys.exit(
                f"--seed: {b}'s files name a place on this computer and can't be committed: " + '; '.join(local[:5])
            )
        print(f'{b:10} reply seeded from {p}' + (' (with its intake result)' if os.path.exists(new_in) else ''))


def intake_drift(book):
    """A note when the frozen intake was made by another OpenDataLoader than requirements.txt pins: the regression test
    reuses the frozen result, so the newer auto-tagger is not tested here (tools/intake_cases.py --full tests it)."""
    j = os.path.join(BASE, book, '_intake', 'intake.json')
    if not os.path.exists(j):
        return None
    made = (json.load(open(j, encoding='utf-8')).get('tools') or {}).get('opendataloader_pdf')
    pin = re.search(r'^opendataloader-pdf==(\S+)', open(os.path.join(PIPE, 'requirements.txt')).read(), re.M)
    if pin and made != pin.group(1):
        return f'its frozen intake was made with OpenDataLoader {made}, requirements.txt pins {pin.group(1)}: re-seed it (docs/testing.md)'


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--books', help='comma-separated (default: every book in tests/baseline/)')
    ap.add_argument(
        '--out', help='folder for the run folders (kept); default a temporary folder, removed when all match'
    )
    ap.add_argument('--keep', action='store_true', help='keep the run folders')
    ap.add_argument('--update', action='store_true', help='write the new results as the baseline (needs --reason)')
    ap.add_argument('--reason', help='why the output changed: recorded in tests/baseline/UPDATES.md')
    ap.add_argument(
        '--seed',
        metavar='RUNS_BATCH_DIR',
        help="with --update: copy each book's reply from RUNS_BATCH_DIR/<book>/record.json first",
    )
    ap.add_argument(
        '--from-dir',
        metavar='DIR',
        help='with --update: take finished runs from DIR/<book>/ (a CI artifact) instead of running',
    )
    ap.add_argument('--show', type=int, default=5, help='differences to show per book (default 5)')
    ap.add_argument(
        '--compare',
        action='store_true',
        help='for a change to the audit: saved answers are used only where they still fit, and what '
        'changed, was left out or has no answer is listed; a book with any answer left out or missing never counts as matching',
    )
    ap.add_argument(
        '--jobs', type=int, default=int(os.environ.get('JOBS') or 1), help='books run at once (default $JOBS, else 1)'
    )
    a = ap.parse_args()
    if (a.seed or a.from_dir) and not a.update:
        sys.exit('--seed and --from-dir go with --update')
    if a.update and not (a.reason or '').strip():
        sys.exit('--update needs --reason "why the output changed"')
    if a.update and a.compare and a.seed:
        sys.exit('--compare is for saved answers the code has moved on from: a new seed is replayed exactly')
    meta_p = os.path.join(BASE, 'meta.json')
    meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {}
    books = a.books.split(',') if a.books else meta.get('books') or BOOKS
    if a.seed:
        seed(a.seed, books)
        meta['prompt'] = prompt_name()
    prompt, old_prompt = own_prompt(meta)
    if old_prompt:
        print(old_prompt, flush=True)
    missing = [b for b in books if not os.path.exists(os.path.join(BASE, b, 'reply.txt'))]
    if missing:
        sys.exit(f'no saved reply for {", ".join(missing)}: run --update --seed RUNS_BATCH_DIR first')
    py = '.'.join(map(str, sys.version_info[:2]))
    if meta.get('python') and meta['python'] != py and not a.update:
        print(
            f'note: the baseline was made with Python {meta["python"]}, this is {py}: a difference may come from that'
        )
    if not a.from_dir:
        v = subprocess.run([sys.executable, os.path.join(PIPE, 'vera.py'), '--check'], capture_output=True, text=True)
        if v.returncode != 0:
            sys.exit(
                f'veraPDF is needed (vera.py --check: {v.stdout.strip() or v.stderr.strip()}); see docs/verapdf.md'
            )
    out = os.path.abspath(a.out) if a.out else tempfile.mkdtemp(prefix='regression-')
    os.makedirs(out, exist_ok=True)
    same, results, failed = 0, {}, {}
    if not a.from_dir:  # run every book first (in parallel with --jobs), then compare them in order

        def one(b):
            R = os.path.join(out, b)
            if os.path.exists(R):
                shutil.rmtree(R)
            t = time.time()
            err = run_book(b, R, a.compare, prompt)
            return b, err, time.time() - t

        jobs = max(1, min(a.jobs, len(books)))
        print(
            f'running {len(books)} book{"" if len(books) == 1 else "s"} from saved replies (no AI request), {jobs} at a time …',
            flush=True,
        )
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            biggest_first = sorted(
                books, key=lambda b: -os.path.getsize(sample(b))
            )  # the long runs don't end up queued last
            for f in as_completed([pool.submit(one, b) for b in biggest_first]):
                b, err, secs = f.result()
                if err:
                    failed[b] = err
                print(f'{b:10} {"run failed" if err else "done"}, {secs:.0f} s', flush=True)
    for b in books:
        R = os.path.join(a.from_dir, b) if a.from_dir else os.path.join(out, b)
        if b in failed:
            print(f'{b:10} RUN FAILED:')
            print('    ' + failed[b].rstrip().replace('\n', '\n    '))
            continue
        r = json.load(open(os.path.join(R, 'record.json'), encoding='utf-8'))
        results[b] = (R, r)
        drift = intake_drift(b)
        if drift:
            print(f'{b:10} note: {drift}')
        broken = invariants(r, sample(b))
        for x in broken:
            print(f'{b:10} BROKEN: {x}')
        exp_p, md_p = os.path.join(BASE, b, 'expect.json'), os.path.join(BASE, b, 'review.md')
        if not os.path.exists(exp_p) or not os.path.exists(md_p):
            print(f'{b:10} no baseline yet' + ('' if a.update else ': run --update'))
            continue
        d = diff(json.load(open(exp_p, encoding='utf-8')), fingerprint(r))
        x, y = (
            same_tool(compare_runs.kept(md_p, IGNORE)),
            same_tool(compare_runs.kept(os.path.join(R, 'review.md'), IGNORE)),
        )
        rp = r.get('replay') or {}
        told = ' '.join(
            replay.words(rp)
        )  # a comparison's own line in review.md is said here, not counted as a difference
        if told:
            y = [l for l in y if l.strip() != told]
            print(f'{b:10} {told}')
        whole = rp.get('complete', True) is True
        x, y = [l for l in x if l.strip()] if told else x, [l for l in y if l.strip()] if told else y
        md = [
            l
            for l in difflib.unified_diff(x, y, lineterm='', n=0)
            if l[:1] in '+-' and not l.startswith(('+++', '---'))
        ]
        if not d and not md and not broken and whole:
            same += 1
            print(f'{b:10} identical' + (' result, with the saved answers used as a comparison' if told else ''))
            continue
        if not whole:
            print(f'{b:10} NOT A FULL CHECK: some saved answers were left out or missing (above)')
        print(
            f'{b:10} {len(d)} record fields differ, review.md: {sum(1 for l in md if l.startswith("-"))} lines removed, '
            f'{sum(1 for l in md if l.startswith("+"))} added (- baseline / + now)'
        )
        for f, old, new in d[: a.show]:
            print(f'    {f}: {json.dumps(old, ensure_ascii=False)[:150]} → {json.dumps(new, ensure_ascii=False)[:150]}')
        for l in md[: 2 * a.show]:
            print(f'    {l[:200]}')
    n = len(books)
    print(f'{same} of {n} books identical')
    if a.update and failed:
        sys.exit(f'not updated: {", ".join(failed)} did not run (above)')
    if a.update:
        broken_books = [b for b in books if invariants(results[b][1], sample(b))]
        if broken_books:
            sys.exit(
                f'not updated: {", ".join(broken_books)} break checks that must always hold (above); that is a bug, not a new baseline'
            )
        for b in books:
            R, r = results[b]
            shutil.copyfile(os.path.join(R, 'review.md'), os.path.join(BASE, b, 'review.md'))
            json.dump(
                fingerprint(r),
                open(os.path.join(BASE, b, 'expect.json'), 'w', encoding='utf-8'),
                indent=1,
                ensure_ascii=False,
                sort_keys=True,
            )
        meta.update(
            {
                'books': list(dict.fromkeys((meta.get('books') or []) + books)),
                'python': '.'.join(r['environment']['python'].split('.')[:2]) if a.from_dir else py,
                'prompt': meta.get('prompt') or prompt_name(),
            }
        )
        json.dump(meta, open(meta_p, 'w'), indent=1)
        log = os.path.join(BASE, 'UPDATES.md')
        head = (
            ''
            if os.path.exists(log)
            else '# Baseline updates\n\nWhy each regression baseline update was made (newest last). Written by `tools/regression.py --update`.\n'
        )
        open(log, 'a', encoding='utf-8').write(
            f'{head}\n- {datetime.date.today()} · {", ".join(books)} · Python {meta["python"]} · {meta["prompt"]}: {a.reason.strip()}\n'
        )
        print(f'baseline updated: {", ".join(books)} ({os.path.relpath(BASE, ROOT)})')
    if a.out or a.keep or same < n and not a.update:
        print(f'run folders: {out}')
    else:
        shutil.rmtree(out, ignore_errors=True)
    sys.exit(0 if a.update or same == n else 1)


if __name__ == '__main__':
    main()
