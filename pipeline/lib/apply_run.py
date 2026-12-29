"""apply_run.py: what one run of apply.py works on and keeps, and how its steps record what they did.

    run = apply_run.start(sys.argv[1:])     the arguments and the work order, checked, and the PDF, open
    ok(run, 'headings: levels set', 3)      a function of lib/apply_*.py takes the run first
    run.bind(kids)                          the same function for code that knows no run: what lib/tablecells.py and others are given

- Whatever changes while a book is worked on is an attribute of the run: the PDF, the log, the tag-tree index, every list a step
  fills. The modules lib/apply_*.py hold functions and constants only, so nothing of one book can reach the next one that is
  applied in the same process (tests/test_apply_isolation.py).
- setup(run) of a module puts there what its steps start from. apply.py calls each in a fixed order, since the log lists its
  entries in that order.
- TREE_V, DOC, CHILD_RULE, _FORM_USES and BM_HDR are set again during a run: read them as run.DOC each time, never through a
  copy in another name. The rest is filled or emptied, never replaced.
- A module imports only from modules below it, never in a circle. The two functions that the lowest modules need from above are
  put on the run by apply.py (run.provide).
"""

import collections, functools, gc, hashlib, json, os, re, sys
from collections.abc import Callable, Collection
from typing import Any

from lib import plumb_fix  # noqa: F401  before plpages reads a page: it patches pdfplumber
from lib import inputrole, plpages, prepinput, settings, support


class ApplyRun:
    """One run of apply.py. Its attributes are named where they are set: start() and the setup() of each lib/apply_*.py."""

    def bind(self, function: Callable[..., Any]) -> Callable[..., Any]:
        """`function` with this run as its first argument, under its own name (a failed step is logged by it)."""
        return functools.update_wrapper(functools.partial(function, self), function, updated=())

    def provide(self, **steps: Any) -> None:
        """Puts on the run what a module needs from one above it, which it can't import."""
        for name, step in steps.items():
            assert not hasattr(self, name), f'{name} is on the run already'
            setattr(self, name, step)


def start(argv: list[str]) -> ApplyRun:
    """The run that these arguments ask for: its work order read and checked, its PDF open, its log begun. Exits when something
    is wrong, before anything is written."""
    run = ApplyRun()
    # #223 (review 02 H2, H3): `--role=original|intake|handedit`, what the input is (lib/inputrole.py), from run_api.sh, a
    # session's re-apply and the review page's trial runs and drafts. The leftover-text step runs only on `original`; without a
    # role it doesn't run. An argument, like the trial's, so nothing left set in a shell can change it.
    run.ROLE, args = inputrole.take(argv, 'apply.py', also=('--trial',))
    # #220: `--trial=moves|lang`, an optional argument given only by review/core.py's dry_run() (never by run_api.sh or
    # the draft): the review page's trial run stops once its log holds what the page reads, writes that log and no PDF, and
    # exits 0. moves: after the figure step; lang: after the language step's entry is final, before fix_backmatter. An
    # argument, not a variable, so nothing left set in a shell can turn a real apply into a trial.
    trial = [a for a in args if a.startswith('--')]
    if len(args) != 3 + len(trial) or len(trial) > 1 or (trial and trial[0] not in ('--trial=moves', '--trial=lang')):
        sys.exit(
            f'apply.py: unknown argument {" ".join(args[3:] if len(args) > 3 else trial)!r} (only --trial=moves or --trial=lang, and --role=…)'
        )
    SRC, run.WO, run.OUT = [a for a in args if not a.startswith('--')]
    run.SRC = SRC
    run.TRIAL = trial[0].split('=', 1)[1] if trial else None
    assert os.path.abspath(SRC) != os.path.abspath(run.OUT), 'refusing to write over the original'
    wo = json.load(open(run.WO, encoding='utf-8'))
    if str(wo.get('schema', '')).startswith('record/'):
        wo = wo['workorder']  # a record.json from report.py works too
    run.wo = wo
    want = wo.get('source', {}).get('sha256')
    if want and hashlib.sha256(open(SRC, 'rb').read()).hexdigest() != want:
        sys.exit('work order was written for a different file (sha256 mismatch)')
    # a draft built during a review is made from the reviewer's choices so far, which are signed only at "Finish review" (#227)
    run.SIGNED = wo if wo.get('reviewed_by') or not settings.is_one('APPLY_DRAFT') else {**wo, 'reviewed_by': 'draft'}

    # #227, B1.1: SRC with the OCR text back on the pages where a person asked for it, before anything reads the input, so that
    # every step sees that text as it sees any other. READ is what the steps open; the work order's sha256, the intake record and
    # an approval's source stay those of SRC. Deleted at exit.
    run.PREPARED = prepinput.prepare(SRC)
    READ = run.READ = run.PREPARED.path if run.PREPARED else SRC
    # locked (3), unreadable (1), PDF 2.0 / namespaced tags (3): nothing written
    run.pdf = support.open_or_stop(READ, 'apply')
    run.pages = list(run.pdf.pages)
    run.pidx = {p.obj.objgen: i + 1 for i, p in enumerate(run.pages)}
    run.labels = {i + 1: p.label for i, p in enumerate(run.pages)}
    # {page: the number it prints, '' for unsure} where the file's label is another one (prove_numbers); for PG only
    run.CITED = {}
    run.st = run.pdf.Root.StructTreeRoot
    run.PL = plpages.Pages(READ)  # chars, image boxes and size only (lib/plpages.py)
    gc.freeze()  # they stay for the whole run: Python needn't look through them again and again for memory to free
    run.RI = RunIndex(run)
    run.log = {
        'applied': collections.Counter(),
        'rejected': [],
        'deferred': [],
        'failed': [],
        'empty_notes_removed': [],
        'rolemap': {},
        'bookmarks': None,
        'rule_fixes': {},
    }
    run.log['environment'] = versions()
    if run.PREPARED:
        run.log['restored_text'] = run.PREPARED.log()
        if run.PREPARED.rows:
            ok(run, 'scanned page: OCR text put back', len(run.PREPARED.rows))
    return run


def versions() -> dict[str, str]:  # recorded in record.json and at the top of review.md
    from importlib.metadata import version

    out = {'python': sys.version.split()[0], 'executable': sys.executable}
    for pkg in ('pikepdf', 'pdfplumber', 'pypdfium2', 'pillow', 'fonttools'):
        try:
            out[pkg] = version(pkg)
        except Exception:
            out[pkg] = '?'
    return out


# ------------------------------------------------------------------ how a page is named
def PG(run: ApplyRun, n: int | None) -> str:
    """A page as people should look it up: the PDF page, with the printed label beside it when it differs.
    (Machine fields in the log stay plain PDF page integers.)"""
    if n is None:
        return 'page: not on this tag'  # wording only: the log keeps null, never an invented page
    lab = str(run.CITED.get(n, run.labels.get(n)) or '')
    return f'PDF {n}' + (f' (printed {lab})' if lab and lab != str(n) else '')


def PGR(run: ApplyRun, a: int, b: int) -> str:
    if a == b:
        return PG(run, a)
    la, lb = (str(run.CITED.get(x, run.labels.get(x)) or '') for x in (a, b))
    return f'PDF {a}–{b}' + (f' (printed {la}–{lb})' if la and lb and (la != str(a) or lb != str(b)) else '')


# ------------------------------------------------------------------ the stop of the check mode
STALE_MARK = 'TREE INDEX STALE:'  # fixed: review/core.py, conftest and regression.py look for it


class TreeIndexStale(BaseException):
    """Something kept about the PDF differs from a new read (APPLY_TREE_CHECK=1, lib/apply_tree.py): no `except Exception` swallows it."""


def _stale(run: ApplyRun, what: str) -> None:
    f = sys._getframe(1)
    while f is not None and f.f_code.co_name in ('_stale', '_check_direct', 'reindex', 'all_elems'):
        f = f.f_back
    file = os.path.basename(f.f_code.co_filename) if f is not None else 'apply.py'
    where = f'{f.f_code.co_name} ({file}:{f.f_lineno})' if f is not None else file
    print(f'{STALE_MARK} {what}, used by {where}', file=sys.stderr, flush=True)
    stops = settings.text('APPLY_TREE_STALE_LOG')  # tests/conftest.py: any stop fails the test session
    if stops:
        with open(stops, 'a', encoding='utf-8') as f_:
            f_.write(f'{STALE_MARK} {what}, used by {where}\n')
    raise TreeIndexStale(f'{what}, used by {where}')


# ------------------------------------------------------------------ the characters of the pages
class RunIndex:
    """#167: a page's characters by MCID, built once per page from PL instead of one scan of the page per run (images, few
    on a page, keep a scan). Each list keeps the page's order (gaptext and the readers depend on it). A step that rewrites a
    character's mcid (op_artifacts, the off-page step, page figures) calls touch(page), and the page is built again from its
    list on next use (review 02 M1). Until #166's readers ask by stream, (page, MCID) is every character with that number,
    page and forms together, as the scans gave (review 02 M2). Check mode (APPLY_TREE_CHECK=1): each answer is compared
    with a fresh scan, and any difference stops the run as a stale tree index does."""

    def __init__(self, run: ApplyRun) -> None:
        self.run = run
        self.c, self.x = {}, {}

    def _build(self, pg: int) -> None:
        cs, xs = collections.defaultdict(list), collections.defaultdict(list)
        for c in self.run.PL.pages[pg - 1].chars:
            if c.get('mcid') is not None:
                cs[c['mcid']].append(c)
                xs[(c.get('mcs'), c['mcid'])].append(c)
        self.c[pg], self.x[pg] = cs, xs

    def chars_at(self, pg: int, sk: int | None, m: int) -> list[dict[str, Any]]:
        """#166 stage B: run m of stream sk on page pg exactly (sk None: the page's own content; else the form's object
        number, lib/plumb_fix's `mcs`), in page order."""
        if pg not in self.x:
            self._build(pg)
        out = list(self.x[pg].get((sk, m), ()))
        if self.run.TREE_CHECK and [id(c) for c in out] != [
            id(c) for c in self.run.PL.pages[pg - 1].chars if c.get('mcid') == m and c.get('mcs') == sk
        ]:
            _stale(self.run, f'the kept character index differs from a new scan (page {pg}, stream {sk}, MCID {m})')
        return out

    def chars(self, pg: int, m: int) -> list[dict[str, Any]]:
        if pg not in self.c:
            self._build(pg)
        out = list(self.c[pg].get(m, ()))
        if self.run.TREE_CHECK and [id(c) for c in out] != [
            id(c) for c in self.run.PL.pages[pg - 1].chars if c.get('mcid') == m
        ]:
            _stale(self.run, f'the kept character index differs from a new scan (page {pg}, MCID {m})')
        return out

    def images(self, pg: int, ms: Collection[int]) -> list[dict[str, Any]]:
        """Images keep a scan of their page (a page has few): the images of runs ms, in page order."""
        return [x for x in self.run.PL.pages[pg - 1].images if x.get('mcid') in ms]

    def chars_in(self, pg: int, ms: Collection[int]) -> list[dict[str, Any]]:
        """The characters of several runs, in the page's order (a merge of the runs' lists by page position)."""
        if pg not in self.c:
            self._build(pg)
        ids = {id(c) for m in ms for c in self.c[pg].get(m, ())}
        if not ids:
            return []
        if len(ms) == 1:
            return self.chars(pg, next(iter(ms)))
        return [c for c in self.run.PL.pages[pg - 1].chars if id(c) in ids]

    def touch(self, pg: int) -> None:
        self.c.pop(pg, None)
        self.x.pop(pg, None)


# ------------------------------------------------------------------ the log
def ok(run: ApplyRun, k: str, n: int = 1) -> None:
    run.log['applied'][k] += n


def reject(run: ApplyRun, op: str, why: str, one_tag: bool = False) -> dict[str, Any]:
    """Records a refusal and returns its record. one_tag: op names one tag, so the same refusal again (two rules, or two runs of
    the tag) is the record already there. Other refusals stay apart: two section moves refused for one reason are two decisions."""
    if one_tag:
        for x in run.log['rejected']:
            if x['op'] == op and x['why'] == why:
                return x
    pg = op_page(run, op)
    run.log['rejected'].append({'op': op, 'why': why, **({'page': pg} if pg else {})})
    return run.log['rejected'][-1]


def op_page(run: ApplyRun, op: str) -> int | None:
    """The PDF page a refused decision is about, for the page a person opens (#227): the one its words name, else the first page of
    the tag they name ("alt 512 0", "artifact running head (512, 0)"), as the tag tree is now. None when neither says."""
    if m := re.match(r'^(?:off-page text|untagged|artifact|lang|figure order|page_figures) PDF (\d+)\b', op):
        return int(m[1])
    m = re.search(r'(?:^| )\(?(\d+),? (\d+)\)?$', op)
    if not m or (og := (int(m[1]), int(m[2]))) not in run.eff_pg:
        return None
    try:
        return min((p for p in run.pages_of(run.pdf.get_object(og), run.eff_pg[og]) if p), default=run.eff_pg[og])
    except Exception:
        return run.eff_pg[og]  # a record must never stop the step that refuses


def rule_fix(run: ApplyRun, rule: str, n: int, example: Any = None) -> None:
    """What the executor changed for a veraPDF rule (review.md: "Who fixes")."""
    if not n:
        return
    r = run.log['rule_fixes'].setdefault(rule, {'changed': 0, 'examples': []})
    r['changed'] += n
    if example and len(r['examples']) < 5:
        r['examples'].append(example)


def guarded(run: ApplyRun, label: str) -> Callable[..., Any]:
    """A decorator: what the function raises is logged as a failure of the step `label`, and it returns None."""

    def deco(fn):
        def guard(*a, **kw):
            try:
                return fn(*a, **kw)
            except Exception as e:
                run.log['failed'].append({'op': label, 'args': str(a)[:120], 'error': f'{type(e).__name__}: {e}'[:300]})

        return guard

    return deco


def guarded_step(label: str) -> Callable[..., Any]:
    """guarded() for a function of a module, which gets the run as its first argument (the log leaves the run out of `args`)."""

    def deco(fn):
        @functools.wraps(fn)
        def guard(run, *a, **kw):
            return guarded(run, label)(functools.partial(fn, run))(*a, **kw)

        return guard

    return deco


def obj(run: ApplyRun, ref: str) -> Any:
    n, g = (int(x) for x in ref.split())
    return run.pdf.get_object((n, g))
