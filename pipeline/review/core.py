"""review/core.py: the review step's logic, with no web server and no HTML (a later front end can call it directly).

    ro    = reading_order(digest, fulltext, wo)      # the original's reading order, for the page's reading-order list
    items = build_items(wo, digest, ro['entries'], ro)   # every decision in the work order, with its context and priority group,
                                                      # and the reading order's findings no decision answers (seen only)
    adds  = addable(wo, digest)                       # what a person can add that the AI did not decide (an H1, an alt, …)
    wo2   = apply_decisions(ai_wo, items, decisions)  # a person's approve / change / reject applied to a copy of the AI's order
    refused = add_entries(wo2, additions, adds, reviewer)   # the person's own decisions added to it
    dropped, gaps = preview(R, wo2)                   # what the check would drop, and what is still missing (no H1, figures without alt)
    probs, gaps = problems(R, ai_wo, items, decisions, additions, adds)   # the same check, each problem on the card it belongs to
    changes = diff(ai_wo, wo2)                        # what the person changed, item by item
    finish(R, ai_wo, wo2, reviewer, date, method, …)  # checks the order again, writes review.json and the reviewed workorder.json
    draft_pdf(R, pdf, ai_wo, wo2, out, …)            # the same check, then apply.py into out (a draft: nothing in R is written)

The formats a front end needs (also in docs/review-page.md):
  item:      {id, key, kind, label, page, page_label, pages, before, ai, edit, options, context, priority, images}
  addable:   {kind: [{id, kind, target, label, page, page_label, before, default, edit, options, context, images}]}
  decisions: {id: {status: approved | changed | rejected | seen, value?, note?}}
  additions: [{kind, target, value, note?, by?}]
  reading order: {entries: [lib/readorder.py entries], flagged: [{i, first, last, prev, next, hidden_by?, hidden_by_rules?}],
                 late: [{i, first, last, after, hidden_by?, hidden_by_rules?}],
                 flat, detail, page_jumps, read_across}

This file holds the steps that work on a run's folder: the trial run and the draft (apply.py), the page's data (prepare), the check and
finish. The rest is in the files beside it, and every name of theirs can be read from here (core.build_items):
  basics.py      reading and saving JSON, and small values the others share
  choices.py     what a saved choice is: its status, a group approval, an approval carried over from an earlier version
  order.py       the reading order, section moves and the figure step
  items.py       the cards
  addable.py     what a person can add
  madetext.py    the headings that the pipeline made ordinary text, each of which a person can make a heading again
  edited.py      a PDF edited by hand and brought back
  langrows.py    the "Languages" section's rows; langplaces.py: where their word forms stand; dictrule.py: the dictionary rule
  decisions.py   a person's choices and additions, put into the work order
  gaps.py        what is still missing, and what the person changed
  problems.py    the check's verdict, on the cards
A file beside this one that calls a function here (or one the tests replace here) reads it as core.<name> when it runs, not when it is imported.
"""

import collections, copy, datetime, functools, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata
from collections.abc import Callable, Collection, Iterable
from typing import Any

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import (  # noqa: E402
    auditrows,
    autoclear,
    c2groups,
    figuresleft,
    headgroups,
    keeplines,
    keptscans,
    labeljoin,
    latetext,
    morenumbers,
    plainerrors,
    plainwhy,
    prepinput,
    provennumbers,
    readorder,
    ruleheads,
    settings,
    workorder_check,
)
from review import approvals, leftasis, madetext, restorelines  # noqa: E402
from review.addable import addable, suggest_before  # noqa: E402, F401
from review.basics import LANG_KIND, _int, _rows, load, save, sha256_file, table_value  # noqa: E402, F401
from review.choices import (  # noqa: E402, F401
    CARRIED,
    GROUP_BUTTONS,
    GROUP_KEYS,
    MISSING,
    QUOTE_SHOWN,
    _status,
    alt_quote_choice,
    approved_before,
    carried_approvals,
    carried_start,
    carried_verified,
    group_button,
    group_evidence,
    group_ok,
    is_carried,
    press_name,
    quote_seen,
    quotes_unseen,
    same_choice,
    still_earlier,
    unreviewed,
)
from review.decisions import (  # noqa: E402, F401
    BULK_ACTS,
    SEEN_ONLY,
    _ws,
    add_entries,
    add_form,
    ai_mark,
    apply_decisions,
    bulk_undo_record,
    two_windows_record,
)
from review.dictrule import (  # noqa: E402, F401
    EXCLUDED_KINDS,
    _fulltext_snippet,
    _rebuilt_for_run,
    apply_dictionary_rule,
    candidate_contexts,
    dict_rule_record,
    dictionary_rule_info,
    dictionary_sample,
    dictionary_search,
    excluded_forms_all,
    excluded_index,
    language_filter_info,
    ocr_misreads_page,
)
from review.edited import (  # noqa: E402, F401
    ALT_APPLIED,
    CARRY_HOW,
    EARLIER_STATUS,
    _ai_saved,
    _as_applied,
    _short,
    alt_only,
    carried_words,
    carry_marks,
    earlier_review,
    hand_edit,
    hand_edit_ai,
    hand_edit_raw,
    hand_edit_tags,
    hand_edit_targets,
    refresh_ai_check,
)
from review.gaps import (  # noqa: E402, F401
    ALT_LONG,
    FILE_NAME_ALT,
    H1_RULE,
    PLACEHOLDER_ALT,
    _gaps_59,
    _head_place,
    _ident,
    _level,
    _norm_words,
    _place,
    _quoted,
    _skip_links,
    alt_problem,
    diff,
    gaps,
    heads_of,
)
from review.items import (  # noqa: E402, F401
    ADD_KINDS,
    ALT_QUOTES_NOTE,
    ALT_QUOTES_START,
    GROUPS,
    HEADING,
    LEVELS,
    MAPPABLE,
    MOST_FIRST,
    MOVES_CONTENT,
    ONLY_COPY,
    PAGE_PNG,
    PAGE_REF,
    READING,
    TAG_MIN,
    _index,
    alike_notes,
    alt_quote_notes,
    block_names,
    build_items,
    figure_notes,
    heading_notes,
    label_says,
    label_scan_tables,
    low_ppi,
    order,
    page_images,
    pages_to_render,
    publisher_tags,
    reading_match,
    rule_match,
    table_notes,
    unreadable_note,
    unreadable_scan_notes,
    unreadable_scans,
    unreadable_scans_again,
    with_caption_places,
)
from review.langplaces import (  # noqa: E402, F401
    VARIES_LINE,
    add_correction_rows,
    added_totals,
    correction_forms,
    correction_items,
    corrections_now,
    drop_correction_rows,
    lang_untaggable,
    mark_correction_untaggable,
    mark_spoken,
    mark_untaggable,
    released_keys,
    rewritten_pages,
    varies_places,
    word_form_search,
    word_form_view,
)
from review.langrows import (  # noqa: E402, F401
    FOUND_IN,
    LANG_CORRECTED,
    LANG_EXISTING,
    LANG_PAGE,
    LANG_PIDGIN,
    LANG_UNTAGGED,
    NEAR,
    add_suggested,
    code_conflicts,
    current_words,
    form_italics,
    held_back_info,
    lang_group,
    lang_written,
    language_contexts,
    language_older,
    language_refused,
    language_review,
    language_rows,
    language_summary,
    no_reading_info,
    pidgin_contexts,
    record_info,
)
from review.order import (  # noqa: E402, F401
    LATE_LISTED,
    _order_findings,
    _preview,
    _under,
    after_rules,
    chain_previews,
    decide_figures,
    figure_review,
    figure_rows,
    figures_card,
    figures_that_stay,
    move_preview,
    move_previews,
    move_specs,
    reading_order,
    reading_order_for,
    removed_ids,
    run_rules,
    whole,
)
from review.problems import (  # noqa: E402, F401
    ALT_CJK_FIX,
    ALT_KEEP,
    CONFLICT,
    FIX,
    TABLE_FIX,
    _key,
    alt_copies_fix,
    alt_repeats,
    card_of,
    fix,
    languages,
    problems,
)


# ------------------------------------------------------------------ session names and notes (plain text a person types)
NAME_MAX, NOTES_MAX = 80, 4000  # in code points; the page's maxlength (UTF-16 units) is the stricter
# direction overrides (U+202A–202E, U+2066–2069): they can make a name read differently elsewhere
BIDI = re.compile(f'[{chr(0x202A)}-{chr(0x202E)}{chr(0x2066)}-{chr(0x2069)}]')


def clean_text(s: Any, one_line: bool = False) -> str:
    """A person's text as kept: CRLF as LF, no control characters but newline and tab, no direction overrides (ZWJ and
    ZWNJ stay: some scripts need them); one_line: every run of white space as one space."""
    s = BIDI.sub('', str(s or '').replace('\r\n', '\n').replace('\r', '\n'))
    s = ''.join(c for c in s if c in '\n\t' or unicodedata.category(c) != 'Cc')
    return ' '.join(s.split()) if one_line else s.strip()


def session_fields(body: dict, sid: str) -> tuple[str | None, str | None]:
    """(name, notes) from the page's session_name / session_notes, cleaned; a name that is only "Session N" (up to case and
    spacing) or empty is no name. Raises ValueError over the limits."""
    name = clean_text(body.get('session_name'), one_line=True)
    notes = clean_text(body.get('session_notes'))
    if len(name) > NAME_MAX:
        raise ValueError(f'The session name is {len(name)} characters long; at most {NAME_MAX}.')
    if len(notes) > NOTES_MAX:
        raise ValueError(f'The session notes are {len(notes):,} characters long; at most {NOTES_MAX:,}.')
    if name.lower() in ('', f'session {int(sid)}' if str(sid).isdigit() else ''):
        name = ''
    return name or None, notes or None


# ------------------------------------------------------------------ the trial run of apply.py
# apply.py's check mode (APPLY_TREE_CHECK=1) prints it when its kept tag-tree index is wrong
TREE_STALE_MARK = 'TREE INDEX STALE:'
NOT_BUILT = "The draft couldn't be built"


class TreeIndexStale(RuntimeError):
    """apply.py stopped in its check mode (#93 Part 3, C2). Not an OSError, ValueError or SubprocessError, so dry_run() and
    the draft don't turn it into a soft "the trial run stopped": in tests it fails loudly (review 12 M3). One place does
    catch it: the draft's build thread in review/server.py (its `except Exception`, about line 427) reports a stop there as a
    failed draft ("The draft couldn't be built.", with the error's name in the job's log). The stop is still written to APPLY_TREE_STALE_LOG, and
    tests/conftest.py fails the test and, at the end, the whole session on any line in it: that log is the backstop
    (review 14 L3)."""


def run_apply(
    pdf: str,
    wo: dict,
    out: str,
    timeout: float = 1800,
    env: dict[str, str] | None = None,
    low: bool = False,
    on_start: Callable[[subprocess.Popen], Any] | None = None,
    trial: str | None = None,
    role: str | None = None,
) -> tuple[int, dict | None]:
    """apply.py on pdf with the work order wo (a dict, written beside out), into out. Returns (exit code, out's log, or
    None when it wrote none). low: at a lower priority (nice 10, where there is nice), so the review page stays quick
    while it runs. on_start(process): the caller keeps the process, to stop it. A run past timeout is killed, and
    subprocess.TimeoutExpired raised. trial: 'moves' or 'lang' (#220, dry_run() only): apply.py stops once the trial's
    result is final, writes its log and no PDF. role: what pdf is to its run (lib/inputrole.py, #223 H2): the trial run and
    the draft pass it as the run's own apply does, so the leftover-text step runs in them exactly when it runs there."""
    path = os.path.join(os.path.dirname(out), 'workorder.json')
    save(path, wo)
    cmd = (
        [sys.executable, os.path.join(HERE, 'apply.py'), pdf, path, out]
        + ([f'--trial={trial}'] if trial else [])
        + ([f'--role={role}'] if role else [])
    )
    if low and shutil.which('nice'):
        cmd = ['nice', '-n', '10'] + cmd
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    if on_start:
        on_start(p)
    try:
        so, se = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        raise
    if settings.is_one('APPLY_TREE_CHECK', env) and TREE_STALE_MARK in (so or '') + (se or ''):
        raise TreeIndexStale(next(l for l in ((so or '') + '\n' + (se or '')).splitlines() if TREE_STALE_MARK in l))
    return p.returncode, load(out + '.log.json')


# set by the tests only, never in production (#93 C2; #118 review 06 M6, review 08 L1; #150 H3)
TREE_CHECK_ENV = settings.APPLY_TEST_ONLY
# every variable apply.py and lib/ read (a test keeps this list whole)
DRYRUN_ENV = settings.DRYRUN_ENV
DRYRUN_PKGS = ('pikepdf', 'pdfplumber', 'pypdfium2', 'pillow', 'fonttools')  # as apply.py's _versions()


def dryrun_code() -> list[str]:
    """The files whose code makes the trial run's result: apply.py, every lib/*.py, and this module's dry_run,
    section_moves, trial_order and trial_result. More than strictly needed, on purpose: too much costs a trial run, too little a wrong preview."""
    return [os.path.join(HERE, 'apply.py')] + sorted(
        os.path.join(HERE, 'lib', n) for n in os.listdir(os.path.join(HERE, 'lib')) if n.endswith('.py')
    )


def dryrun_key(pdf: str, wo: dict) -> dict[str, Any]:
    """What a trial run's result depends on: the PDF, the order given to apply.py, the code, the Python and packages it runs
    with, Tesseract (apply.py's digit check), the variables it reads, and the scanned pages whose OCR text a person asked for: apply.py puts it back before it
    reads the PDF (lib/prepinput.py), and takes the decisions from the intake.json beside it, as here. Only what it uses: a page kept as a picture, or the
    name and the day of a decision, change nothing there. A saved result is reused only while all match."""
    import hashlib, inspect
    from importlib.metadata import version

    h = hashlib.sha256()
    for f in dryrun_code():
        h.update(os.path.basename(f).encode() + b'\0')
        h.update(open(f, 'rb').read())
        h.update(b'\0')
    for f in (dry_run, section_moves, trial_order, trial_result):
        h.update(inspect.getsource(f).encode())  # #93: the result's builders
    vs = {
        'python': sys.version.split()[0],
        # round 36: the interpreter itself, so .venv/bin/python and .venv/bin/python3 (one interpreter, two names) match
        # and a kept result is reused either way
        'executable': os.path.realpath(sys.executable),
    }
    for pkg in DRYRUN_PKGS:
        try:
            vs[pkg] = version(pkg)
        except Exception:
            vs[pkg] = 'not installed'
    try:
        r = subprocess.run(['tesseract', '--version'], capture_output=True, text=True, timeout=30)
        vs['tesseract'] = ((r.stdout or r.stderr).splitlines() or ['no version given'])[0]
    except (OSError, subprocess.SubprocessError):
        vs['tesseract'] = 'not installed'
    asked = {
        str(p): [d.get('picture'), d.get('heading')]
        for p, d in sorted(prepinput.chosen(keptscans._record(pdf)).items())
    }
    return {
        'pdf_sha256': sha256_file(pdf),
        'workorder_sha256': sha_json(wo),
        'no_text_pages': asked,
        'code_sha256': h.hexdigest(),
        'versions': vs,
        'env': {k: settings.get(k) for k in DRYRUN_ENV},
    }


def sha_json(obj: Any) -> str:
    import hashlib

    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def dry_run(R: str, pdf: str) -> dict[str, Any]:
    """A trial run of apply.py with the AI's order (R/workorder.ai.json) on a temporary copy, for what the executor does on
    its own: the figures fix_figure_order moves back to their page (worked out with it on, even when the AI turned it off,
    so the card can show what turning it on or off changes); and what became of each of the AI's section moves
    (section_moves: [{made: where apply.py put it} or {refused: why}], in order; section_move: the first, or None when
    there is none). No model, nothing kept but the result: {figure_moves: [{page, label, was_after_page, now_after_page}],
    section_moves, section_move, seconds, key, made}, or {figure_moves: None, why}.
    The result saved in R/_audit/dryrun.json is returned as it is when its key (dryrun_key) still matches: nothing it
    depends on has changed. It is a trial run's, or (#93) the run's own apply's, kept by keep_trial(). A result that failed or was skipped has no key, so it is never reused (issue #52).
    REVIEW_DRYRUN=off skips it; REVIEW_DRYRUN=fresh runs it even when a saved result matches."""
    if settings.get('REVIEW_DRYRUN') == 'off':
        return {'figure_moves': None, 'why': 'skipped: REVIEW_DRYRUN=off'}
    from lib import langtrial

    t, tmp = time.time(), None
    try:
        ai = load(os.path.join(R, 'workorder.ai.json'))
        wo = trial_order(ai)
        has_result = any(
            os.path.isfile(os.path.join(d, 'record.json'))
            for d in (R, os.path.dirname(os.path.normpath(R)), os.path.dirname(os.path.dirname(os.path.normpath(R))))
        )
        need_lang = langtrial.has_forms(ai) and not has_result
        try:
            key = dryrun_key(pdf, wo)
        except OSError:
            key = None  # e.g. the PDF is gone: run as before (apply.py says why), keep no key
        try:
            old = load(os.path.join(R, '_audit', 'dryrun.json'))
        except ValueError:
            old = None  # a cut-short or hand-edited file: run it again
        if (
            key
            and settings.get('REVIEW_DRYRUN') != 'fresh'
            and isinstance(old, dict)
            and old.get('key') == key
            and isinstance(old.get('figure_moves'), list)
            and (not need_lang or langtrial.valid(R, pdf, ai))
        ):
            print(
                f'  figure moves and section moves: the apply.py result made {old.get("made") or "earlier"} is reused '
                '(nothing it depends on has changed)',
                flush=True,
            )
            return old
        print(
            '  working out the figure moves and the section move: a trial run of apply.py on a copy (no model)…',
            flush=True,
        )
        tmp = tempfile.mkdtemp(prefix='dryrun-')
        run_wo, trial_lp = langtrial.trial_workorder(ai, wo) if need_lang else (wo, None)
        # #220: apply.py stops once what this result reads is final: after the figure step, or, with the language trial,
        # once the language step's entry is final (before fix_backmatter). A failure past that point shows at "Finish
        # review" (docs/options.md). The choice stays here, in a function dryrun_key() hashes.
        from lib import inputrole

        role = inputrole.of_run(R, pdf)  # #223: as the run's own apply has it; the key's pdf sha fixes it
        code, log = run_apply(
            pdf, run_wo, os.path.join(tmp, 'out.pdf'), trial='lang' if trial_lp is not None else 'moves', role=role
        )
        if code != 0 or log is None:
            print(f'note: the trial run of apply.py stopped (exit {code})', file=sys.stderr, flush=True)
            return {'figure_moves': None, 'why': 'the trial run on a copy stopped with an error'}
        res = trial_result(log, round(time.time() - t, 1), key)
        if trial_lp is not None:
            langtrial.save_trial(R, pdf, ai, trial_lp, log, res['seconds'])
        print(f'  figure moves: {len(res["figure_moves"])} ({res["seconds"]}s)', flush=True)
        return res
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        plainerrors.note('the trial run of apply.py could not run', e)
        return {'figure_moves': None, 'why': f"the trial run on a copy couldn't be made{plainerrors.because(e)}"}
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def trial_order(ai: dict | None) -> dict:
    """The order the trial run gives apply.py: the AI's own, with the figure step on even when the AI turned it off (the
    card shows what turning it on or off changes). Its source is part of dryrun_key()."""
    return {k: v for k, v in (ai or {}).items() if not (k == 'fix_figure_order' and v is False)}


def trial_result(log: dict, seconds: float | None, key: dict) -> dict[str, Any]:
    """The saved result of a trial run, from an apply.py log: one builder for dry_run() and keep_trial() (review 02 M2), so a
    kept result has exactly a trial run's form. Its source is part of dryrun_key()."""
    sm = section_moves(log)
    labels = labeljoin.shown(log, labeljoin.TAG)  # those of a hidden line given back come after the trial run stops
    return {
        'figure_moves': log.get('figure_moves') or [],
        'figures_named': True,  # #227: this trial names every figure it moves (figure_review)
        'seconds': seconds,
        'section_moves': sm,
        'section_move': sm[0] if sm else None,
        # #227: the OCR words the AI's page readings replace, for the review page's list before an approval (review/ocr.py replaced_list)
        'page_readings': [x for x in log.get('page_readings') or [] if isinstance(x, dict) and x.get('kind') == 'cjk'],
        # #227: hidden lines that may be part of the text, for lib/keeplines.py
        'hidden_odd': log.get('hidden_odd') or [],
        # #227 (296): every line that a rule hides, None when the run didn't get that far
        'hidden_lines': log.get('hidden_lines'),
        # #227: the page numbers a rule missed and the book confirms, for lib/morenumbers.py
        'page_numbers': log.get('page_numbers') or {},
        # #227: text read far after its page, with the places a person can choose, for lib/latetext.py
        latetext.LOG: log.get(latetext.LOG) or [],
        # the chapter labels joined to their titles without a decision, for lib/labeljoin.py
        **({labeljoin.LOG: labels} if any(labels.values()) else {}),
        # the headings made ordinary text without a decision, for review/madetext.py
        **({madetext.KEY: log[madetext.KEY]} if log.get(madetext.KEY) else {}),
        # pages whose label isn't the number they print, for the review page's words
        **({'label_says': log['label_says']} if log.get('label_says') else {}),
        **(
            {'key': key, 'made': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}
            if key
            else {}
        ),
    }


def save_key(pdf: str, wo_path: str, out: str) -> None:
    """run_api.sh, just before its apply (#93): the trial-run key of the order it is about to apply, for keep_trial() to
    check after the apply. Never fails the run: any error prints one plain line, and nothing is kept for that run."""
    try:
        if os.path.exists(out):
            os.remove(out)
        save(out, dryrun_key(pdf, trial_order(load(wo_path))))
    except Exception as e:
        print(
            f'note: the figure moves of this apply will not be kept for a later review ({type(e).__name__})', flush=True
        )


KEEP_WORDS = 'figure moves and section moves'


def keep_trial(R: str, A: str, pdf_name: str, inp: str, from_record: bool = False) -> str:
    """#93 Part 2: a run that applied the AI's own order keeps its apply's figure and section moves as the trial run's
    result (A/dryrun.json, in dry_run()'s form, under the key run_api.sh worked out before the apply), so the first
    "Review again" reuses them through dry_run()'s check instead of running apply.py again. The apply and the trial run are
    the same apply.py on the same PDF and order, so they find the same moves. Nothing is kept, and the line says why, when
    any of these holds: A is not the run's own _audit (a re-apply's report runs with reviews/_audit: review 02 M3); a
    reviewed run or a re-apply (another order was applied); the AI turned the figure step off (the key leaves that out on
    purpose: the trial run has it on); no key from before the apply, or no apply log; anything the key covers changed
    during the run; the order Review again will rebuild from the record is not the one applied. Returns the job log's line
    (never "refused: " or "done: ", which the app reads as a job's outcome)."""
    no = lambda why: f'{KEEP_WORDS} not kept for a later review: {why}'
    if os.path.abspath(A) != os.path.abspath(os.path.join(R, '_audit')):
        return no("not the run's own audit folder")
    if from_record or os.path.exists(os.path.join(R, 'review_session.json')):
        return no('a re-apply')
    if os.path.exists(os.path.join(R, 'review.json')):
        return no('the order applied was reviewed')
    kp = os.path.join(A, 'dryrun.key.json')
    try:
        before, wo, log = (
            load(kp),
            load(os.path.join(R, 'workorder.json')),
            load(os.path.join(R, pdf_name + '.log.json')),
        )
        rec = load(os.path.join(R, 'record.json'))
    except ValueError:
        return no('a file could not be read')
    if not isinstance(before, dict):
        return no('no key from before the apply')
    if not isinstance(wo, dict) or not isinstance(log, dict) or not isinstance(rec, dict):
        return no('no work order, apply log or record')
    if wo.get('fix_figure_order') is False or log.get('figure_order_off'):
        return no('the AI turned the figure step off for this book')
    if log.get('figure_moves') is not None and not isinstance(log.get('figure_moves'), list):
        return no('the apply log has no figure moves')
    key = dryrun_key(inp, trial_order(wo))
    if key != before:
        return no('something the trial run depends on changed during the run')
    from review import sessions as RS

    ai = RS.ai_order(rec)
    if ai is None or sha_json(trial_order(ai)) != key['workorder_sha256']:
        return no("the record's order is not the one applied")
    t = load(os.path.join(R, 'timing.json')) or {}
    res = trial_result(log, t.get('4/5 apply (no model)'), key)
    save(os.path.join(A, 'dryrun.json'), res)
    n, m = len(res['figure_moves']), len(res['section_moves'])
    return f'{KEEP_WORDS} kept for a later review ({n} figure move{"" if n == 1 else "s"}, {m} section move{"" if m == 1 else "s"})'


def section_moves(log: dict) -> list[dict]:
    """What became of each section move in an apply.py log, in order: [{made: where it went} or {refused: why, in plain words}]."""
    whys = [x.get('why') for x in log.get('rejected') or [] if isinstance(x, dict) and x.get('op') == 'move_section']
    return [
        {'made': m} if m else {'refused': plainwhy.refused(whys.pop(0) if whys else None)}
        for m in log.get('section_moves') or []
    ]


# ------------------------------------------------------------------ the draft PDF
def draft_pdf(
    R: str,
    pdf: str | None,
    ai_wo: dict[str, Any],
    wo: dict[str, Any],
    out: str,
    items: list | None = None,
    decisions: dict | None = None,
    additions: dict | None = None,
    on_start: Any = None,
    corrections: str | None = None,
    checked: Any = (),
    figures: dict | None = None,
    restored: list[dict] | None = None,
) -> dict[str, Any]:
    """The review page's Build a draft PDF: wo (the draft's order, as /save builds it) through the same check Finish uses,
    then apply.py into out, marked as a draft (APPLY_DRAFT=1). Nothing in R is written. Returns {dropped (how many entries
    the check left out: the page lists them from problems(), worded as on the cards), moves ([{card, made | refused}], in
    the executor's order), rejected (apply.py's other refusals), failed, corrections ([{page, reason}]: the corrections of the
    OCR text it could not attach, #224), held ({page: fingerprint} of those in it), whole (the pages whose approved whole-page reading is in it),
    seconds, bytes}. Raises ValueError, in the page's words, when it cannot be built; out is then removed.
    corrections: the run's _intake/intake.json, whose corrections of the OCR text (#210) the draft carries as Finish would.
    checked: the approved AI readings of draft pages (review/ocr.py cjk_checked), likewise (#227). figures: figure_review()'s answer.
    restored: the choices for the lines that intake left hidden (restorelines.draft())."""
    t = time.time()
    want = (ai_wo.get('source') or {}).get('sha256')
    if not os.path.isfile(pdf or ''):
        raise ValueError("The book's PDF is no longer where the review started, so a draft cannot be built.")
    if want and sha256_file(pdf) != want:
        raise ValueError("The book's PDF has changed since the review started, so a draft cannot be built.")
    wo = copy.deepcopy(wo)
    dropped = check(R, wo)
    if figures:
        wo['figure_review'] = figures
    if restored:
        wo[restorelines.KEY] = restored
    for f in (out, out + '.log.json'):
        if os.path.exists(f):
            os.remove(f)
    try:
        from lib import inputrole

        code, log = run_apply(
            pdf,
            wo,
            out,
            role=inputrole.of_run(R, pdf),
            env={
                **os.environ,
                'APPLY_DRAFT': '1',
                'APPLY_CJK_CHECKED': ','.join(checked),
                **({'APPLY_OCR_CORRECTIONS': corrections} if corrections else {}),
            },
            low=True,
            on_start=on_start,
        )
    except (OSError, subprocess.SubprocessError) as e:
        code, log, err = None, None, e
    else:
        err = None
    if code != 0 or log is None or not os.path.isfile(out):
        for f in (out, out + '.log.json'):
            if os.path.exists(f):
                os.remove(f)
        if code is not None and code < 0:
            raise ValueError('The draft was stopped before it was built.')
        if err:
            raise ValueError(plainerrors.failed(NOT_BUILT, err))
        print(f'note: {NOT_BUILT}: apply.py stopped (exit {code})', file=sys.stderr, flush=True)
        raise ValueError(f'{NOT_BUILT}. {plainerrors.again()}')
    # each move apply.py was given, back to its card: the reviewed moves in the executor's order, as the check left them
    specs = move_specs(items, decisions or {}, additions)
    moves = []
    for m, r in zip(readorder.moves(wo), section_moves(log)):
        key = ([_int(p) for p in m.get('pages') or []], _int(m.get('before_page')))
        hit = next((x for x in specs if (x[1], x[2]) == key), None)
        if hit:
            specs.remove(hit)
        moves.append({'card': hit[0] if hit else None, **r})
    rejected = [x for x in log.get('rejected') or [] if isinstance(x, dict) and x.get('op') != 'move_section']
    left = [
        {'page': x.get('page'), 'reason': x.get('reason'), 'word': x.get('word')}
        for x in (log.get('ocr_corrections') or {}).get('pages') or []
        if not x.get('attached')
    ]
    read = [x.get('page') for x in log.get('page_readings') or [] if isinstance(x, dict) and x.get('checked_draft')]
    return {
        'dropped': len(dropped),
        'moves': moves,
        'rejected': rejected,
        'failed': log.get('failed') or [],
        'corrections': left,
        'held': {
            x['page']: x.get('text_sha256')
            for x in (log.get('ocr_corrections') or {}).get('pages') or []
            if x.get('attached')
        },
        'whole': read,
        'seconds': round(time.time() - t, 1),
        'bytes': os.path.getsize(out),
    }


# ------------------------------------------------------------------ the page's data
def render_pages(
    pdf: str, pages: Iterable[int], out_dir: str, scale: float = 1.0, name: str = 'page', longest: int | None = None
) -> None:
    """longest: the most pixels a side may have, so a very large page is drawn at a smaller scale."""
    import pypdfium2 as pdfium
    from lib import pdfium_fix  # noqa: F401

    os.makedirs(out_dir, exist_ok=True)
    doc = pdfium.PdfDocument(pdf)
    try:
        for p in pages:
            path = os.path.join(out_dir, f'{name}_{p:03d}.png')
            if os.path.exists(path):
                continue
            pg = doc[p - 1]
            # final round: closed here, not by the garbage collector in another thread beside the review server's other
            # pdfium use
            bm = pg.render(scale=min(scale, longest / max(pg.get_size())) if longest else scale)
            try:
                bm.to_pil().save(path)
            finally:
                bm.close()
                pg.close()
    finally:
        doc.close()


def group_lines(R: str) -> Any:
    """The lines the audit kept for "Lines That Look Like Headings" (lib/headgroups.py), or None: a run finished before they were kept."""
    return load(os.path.join(R, '_audit', headgroups.FILE))


def group_basis(ai: dict, digest: dict, rec: dict | None = None, was: dict | None = None) -> dict[str, Any]:
    """What lib/headgroups.py reads the lines' levels from: the AI's decisions with those of the session a review starts from (was, its order) in
    their place, the finished result's log and the pages' labels. A line of a group chosen there shows the level it had before that choice."""
    mine = headgroups.retypes(was)
    wo = (
        ai
        if not was
        else {
            **was,
            'retype': [
                *(was.get('retype') or []),
                *(r for r in (ai or {}).get('retype') or [] if isinstance(r, dict) and r.get('obj') in mine),
            ],
        }
    )
    return {'wo': wo, 'ap': (rec or {}).get('apply'), 'labels': _index(digest or {})[0]}


def group_lines_file(
    R: str,
    pdf: str | None,
    want: str | None,
    folder: str,
    on_start: Callable[[subprocess.Popen], Any] | None = None,
) -> bool:
    """The audit's file of lines for a run that was finished before the audit kept it: audit.py writes only this file, into folder, and it then joins
    _audit. want: the sha256 of the PDF the decisions were made on. Returns whether it is there; nothing else in the run changes."""
    if not os.path.isfile(pdf or '') or want and sha256_file(pdf) != want:
        return False
    cmd = [sys.executable, os.path.join(HERE, 'audit.py'), pdf, folder]
    if shutil.which('nice'):
        cmd = ['nice', '-n', '10'] + cmd
    p = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, 'AUDIT_ONLY': 'lines', 'AUDIT_AGAIN': '1', 'VERAPDF': 'off'},
    )
    if on_start:
        on_start(p)
    made = os.path.join(folder, headgroups.FILE)
    if p.wait() != 0 or load(made) is None:
        return False
    at = os.path.join(R, '_audit', headgroups.FILE)
    shutil.copyfile(made, at + '.part')
    os.replace(at + '.part', at)
    return True


def number_offers(
    trial: dict, ai: dict, digest: dict, pdf: str | None, additions: Any = (), edited: bool = False
) -> list[dict]:
    """The page numbers that no rule hides, or that a rule missed (lib/morenumbers.py), in groups. Those that the PDF itself proves are an offer of their
    own, which is applied automatically (lib/provennumbers.py); in a PDF edited by hand a person decides about each. additions: the choices saved so far."""
    said = trial.get('page_numbers') if edited else provennumbers.marked(trial, additions, pdf, digest, ai)
    return morenumbers.addable(said, ai, _index(digest)[0])


def prepare(R: str, pdf: str) -> dict[str, Any]:
    """Write review_items.json, and render the pages of the first group so the page opens with them. Runs when run_api.sh
    stops for review. Every other page image is rendered by the server as the reviewer scrolls to it."""
    ai = load(os.path.join(R, 'workorder.ai.json'))
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    if ai is None or digest is None:
        sys.exit(f'{R} has no workorder.ai.json or _audit/digest.json: run run_api.sh with REVIEW=1 first')
    digest = with_caption_places(R, digest)
    save(os.path.join(R, '_audit', 'dryrun.json'), dry_run(R, pdf))
    ro = reading_order_for(os.path.join(R, '_audit'), digest, ai)
    says = label_says(R)  # from the trial run just saved
    items = build_items(
        ai, digest, ro['entries'], ro, contexts=pidgin_contexts(R, pdf, ai.get('language_parts')), printed=says
    )
    alt_quote_notes(R, items, digest)  # 102c: AI alt text that quotes the page's printed text, to check
    scans = unreadable_scans(pdf, digest)
    unreadable_scan_notes(items, scans)  # #227
    run = (
        load(os.path.join(R, 'run.json'))
        or (load(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')) or {}).get('run')
        or {}
    )
    # #105: cards carried onto an edited original are Check First, so their pages are rendered up front
    carry_marks(items, {}, run.get('carry'))
    pages_to_render(items, digest['source']['pages'])
    first = sorted({int(PAGE_PNG.search(x).group(1)) for it in items if it['priority'] == 1 for x in it['images']})
    render_pages(pdf, first, os.path.join(R, 'review_pages'))
    found = approvals.load(R)  # #227: tables on scans and text pages a person may approve
    data = {
        'book': digest['source'].get('file'),
        'run': os.path.basename(os.path.normpath(R)),
        'pages': digest['source']['pages'],
        'pdf': os.path.abspath(pdf),
        'groups': GROUPS,
        'levels': LEVELS,
        'add_kinds': ADD_KINDS,
        'items': items,
        'addable': {
            **addable(ai, digest, ro, scans, says),
            **approvals.addable(found),
            headgroups.KIND: headgroups.addable(group_lines(R), ai, labels=_index(digest)[0]),
        },
        'reading_order': ro,
        'not_offered': {'tables': found['by_hand'], 'text_pages': found['kept']},  # #227
    }
    label_scan_tables(data['addable'].get('scan_table') or [])
    trial = (ro or {}).get('dryrun') or {}
    # #227: whether every line that a rule hides is known
    data['hidden_lines'] = isinstance(trial.get('hidden_lines'), list)
    # the lines that the hiding rules hide in the trial run, and those they name
    data['addable'][keeplines.KIND] = keeplines.addable(
        keeplines.offers([trial.get('hidden_odd')], ai, trial.get('hidden_lines')), _index(digest)[0], ai
    )
    raw = hand_edit_raw(R)
    saved = load(os.path.join(R, 'review_decisions.json')) or {}
    data['addable'][morenumbers.KIND] = number_offers(trial, ai, digest, pdf, saved.get('additions'), bool(raw))
    # #227: text read far after the page it is printed on
    data['addable'][latetext.KIND] = latetext.addable(latetext.rows(trial))
    # the chapter labels joined to their titles automatically, each of which a person can keep separate
    data['addable'][labeljoin.KIND] = labeljoin.addable(
        labeljoin.offers(trial.get(labeljoin.LOG), ai), _index(digest)[0], ai
    )
    madetext.show(data, digest, ai)
    he = hand_edit(R, raw)
    if he:  # a PDF edited by hand: one-click alt text for what the edit touched
        he['targets'] = hand_edit_targets(he, data['addable'])
        # the earlier run's page-based decisions carried only so apply.py keeps its link descriptions (decide.py --no-model):
        # no card and nothing to review; they stay in the order and are applied as written
        carried = [k for k in run.get('carried_from_parent') or [] if k in ai]
        he['carried'] = [{'key': k, 'what': carried_words(k, ai[k])} for k in carried]
        items[:] = [it for it in items if it['id'] not in {f'key:{k}' for k in carried}]
        carry_marks(items, he, run.get('carry'))  # #105: decisions matched by content onto an edited original, as cards
        figuresleft.add_note(items, raw, digest, pdf)
        he['earlier'] = earlier_review(raw)  # the decisions it came from, for reference only
        # a check card that comes back shows the note it had (it is still marked anew)
        if he['earlier'] and he['parent_pages_same']:
            prev = {x['id']: x for x in he['earlier']['items'] if x.get('note')}
            for it in items:
                x = prev.get(it['id'])
                if x and it.get('key') == 'reading_order':
                    it['context']['earlier_note'] = x['note']
                    it['context']['earlier_status'] = x['status']
        by_id = {it['id']: it for its in data['addable'].values() for it in its}
        for t in he['targets']:
            it = by_id.get(f'add:{t["kind"]}:{t["target"]}')
            if t['suggest'] and it:
                it['default'] = t['suggest']
                it['context']['suggested_from_before_edit'] = True
        data['hand_edit'] = he
        hand_edit_ai(R, data)  # the AI's check, when it was made (#100)
    save(os.path.join(R, 'review_items.json'), data)
    # read now, so that the page opens at once; sessions.open_session() does it for a finished run
    if not os.path.isfile(os.path.join(os.path.dirname(os.path.normpath(R)), 'record.json')):
        from review import ahead

        auto_rows(R, data, ai, digest)
        ahead.ready(R)
    return data


def auto_rows(R: str, data: dict, ai: dict, digest: dict, run_dir: str | None = None) -> dict[str, dict]:
    """The cards that the PDF itself proves (lib/autoclear.py evidence()), {card: row}, kept in R/_audit; {} for a PDF edited by hand, whose cards a person
    looks at one by one. run_dir: the finished run a review starts from again."""
    if (data or {}).get('hand_edit'):
        return {}
    adds = [
        t
        for k, ts in (data.get('addable') or {}).items()
        if k not in (headgroups.KIND, ruleheads.KIND, labeljoin.KIND)
        for t in ts or []
    ]
    last = (
        load(os.path.join(run_dir, 'record.json'))
        if run_dir and os.path.realpath(run_dir) != os.path.realpath(R)
        else None
    )
    try:
        rows = autoclear.kept(
            os.path.join(R, '_audit'),
            [it for it in data['items'] if it.get('kind') != LANG_KIND],
            digest,
            ai,
            (data.get('reading_order') or {}).get('dryrun') or {},
            data.get('pdf'),
            adds,
            _index(digest)[0],
            last,
        )
        numbers = provennumbers.cards(adds)
        # the offer was marked for the PDF that lay here then
        if numbers and not autoclear.source_fits(data.get('pdf'), digest, ai):
            numbers = {}
        return {**rows, **numbers}
    except Exception:  # nothing is proven: every card waits for a person
        return {}


def finished_result(R: str) -> dict[str, Any] | None:
    """The finished PDF of the run that the review in R belongs to, with the hiding rules it was made with and those that its record has something
    against, for lib/c2groups.py. None when the run has no result yet."""
    for folder in dict.fromkeys((os.path.normpath(R), os.path.dirname(os.path.normpath(R)))):
        record = load(os.path.join(folder, 'record.json'))
        if not isinstance(record, dict):
            continue
        document = record.get('document') or {}
        if not document.get('output') or not document.get('output_sha256'):
            return None
        return {
            'path': os.path.join(folder, document['output']),
            'sha256': document['output_sha256'],
            'rules': ((record.get('workorder') or {}).get('artifacts') or {}).get('text_rules') or [],
            'conflicts': c2groups.rule_conflicts(record.get('apply')),
        }
    return None


def suggested_job(R: str, data: dict, ai: dict, digest: dict, auto: Collection[str] = ()) -> dict[str, Any]:
    """What lib/c2groups.py kept() needs for "Suggested Groups". auto: the cards that are applied automatically, which stand in no group."""
    return {
        'folder': os.path.join(R, '_audit'),
        'path': data.get('pdf'),
        'items': [it for it in data['items'] if not (it.get('context') or {}).get('suggest')],
        'digest': digest,
        'ai': ai,
        'trial': (data.get('reading_order') or {}).get('dryrun') or {},
        'contexts': language_contexts(R) or language_contexts(os.path.dirname(os.path.normpath(R))),
        'lines': group_lines(R),
        'addable': [t['target'] for t in (data.get('addable') or {}).get('retype') or []],
        'taken': sorted(auto),
        'finished': finished_result(R),
    }


def symbols_info(R: str, run_dir: str | None = None) -> Any:
    """#227: the symbols drawn inside words with no text in the file, grouped by drawing (lib/auditrows.py), for the page's "Symbols Inside
    Words"; None when there are none, or when the run was audited before the audit kept them."""
    for d in (
        os.path.join(R, '_audit'),
        os.path.join(R, 'reviews', '_audit'),
        os.path.join(run_dir or R, 'reviews', '_audit'),
    ):
        dg, full = load(os.path.join(d, 'digest.json')), load(os.path.join(d, 'fulltext.json'))
        if dg and full:
            return auditrows.symbols(full, dg) or None
    return None


# ------------------------------------------------------------------ the check, and Finish
def _offered(R, kind):
    """What this review offered a person of one kind (review_items.json), or None."""
    return ((load(os.path.join(R, 'review_items.json')) or {}).get('addable') or {}).get(kind)


def _check_person(R, w, drop):
    """#227: what only a person decides, against what this review offered."""
    if w.keys() & approvals.KEYS.keys():
        approvals.check_orders(w, approvals.load(R), drop)
    if ruleheads.KEY in w:
        ruleheads.check_orders(w, _offered(R, ruleheads.KIND), drop)
    if keeplines.KEY in w:
        keeplines.check_orders(w, _offered(R, keeplines.KIND), drop)
    if labeljoin.KEY in w:
        labeljoin.check_orders(w, _offered(R, labeljoin.KIND), drop)
    if morenumbers.KEY in w:
        morenumbers.check_orders(w, _offered(R, morenumbers.KIND), drop)
    if latetext.KEY in w:
        latetext.check_orders(w, [t.get('offer') for t in _offered(R, latetext.KIND) or []], drop)
    if headgroups.KEY in w:
        headgroups.check_orders(w, group_lines(R), drop)


def check(R: str, wo: dict) -> list[dict]:
    """The decide.py checks on a reviewed order. The rules about images the model never saw (alt text for a figure
    over --max-images, a reading of an OCR word whose sheet was not sent) are for the model, not for a person, who
    sees the page: they are off here. The AI's own unseen decisions were already dropped by decide.py."""
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    ft = load(os.path.join(R, '_audit', 'fulltext.json')) or {}
    return workorder_check.check(
        wo,
        digest,
        set(),
        {w['id'] for key in ('ocr_words', 'ocr_places') for w in digest.get(key) or []},
        # the order the page's findings use; each table's cells (#82)
        ft.get('reading_order'),
        ft.get('table_layout'),
        person=functools.partial(_check_person, R),
        as_typed=True,
    )


def preview(R: str, wo: dict) -> tuple[list[dict], list[dict]]:
    """What the check would drop from wo, and the gaps left after it, without changing wo."""
    wo = copy.deepcopy(wo)
    dropped = check(R, wo)
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    return dropped, gaps(wo, digest, heads=heads_of(R, wo, digest))


def finish(
    R: str,
    ai_wo: dict,
    wo: dict,
    reviewer: str,
    date: str,
    method: str,
    decisions: dict[str, dict] | None = None,
    items: list[dict] | None = None,
    note: str | None = None,
    additions: list[dict] | None = None,
    gaps_ack: dict[str, str] | None = None,
    gap_default: str | None = None,
    held_back: dict | None = None,
    accept_held_back: bool = False,
    figures: dict | None = None,
    left: Any = None,
    auto: Any = None,
    groups: Any = None,
    restored: list[dict] | None = None,
) -> dict[str, Any]:
    """gaps_ack: {gap id: the reviewer's reason for leaving it open}; gap_default: the reason for any gap not in it. figures: figure_review()'s answer (#227).
    left: what the person chose to leave as it is (leftasis.record()): for the record and the report, never in the work order.
    auto: the decisions applied automatically (autoclear.records()): counted and listed on their own, beside those of the person.
    groups: the presses in "Suggested Groups" (c2groups.records()): each of their rows is a choice of its own in `counts`, and `approved_in_group`, `changed_in_group`,
    `rejected_in_group` and `added_in_group` say how many of those counts came from there.
    restored: what the person chose for the lines that intake left hidden (restorelines.draft()): for the record, and for apply.py in the work order."""
    if not (reviewer or '').strip():
        raise ValueError('a reviewer name is needed')
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date or ''):
        raise ValueError('the date must be YYYY-MM-DD')
    if (wo.get('source') or {}).get('sha256') != (ai_wo.get('source') or {}).get('sha256'):
        raise ValueError('source.sha256 differs from the AI\'s work order: leave "source" as it was')
    dropped = check(R, wo)
    open_gaps = []
    digest = load(os.path.join(R, '_audit', 'digest.json'))
    for g in gaps(wo, digest, ai_wo, heads_of(R, wo, digest)):
        reason = str((gaps_ack or {}).get(g['id']) or gap_default or '').strip()
        if not reason:
            raise ValueError(f'say why this is left open, or add what is missing: {g["what"]}')
        open_gaps.append({'id': g['id'], 'what': g['what'], 'reason': reason})
    decisions = decisions or {}
    # the work order's own cards only: the Languages section's word forms are counted in language_review, and the Language
    # Tags line owns them (review 08, M2)
    mine = {x['id'] for x in auto or []}
    counted = [it for it in items or [] if it.get('kind') != LANG_KIND]
    statuses = [_status(it, decisions.get(it['id']), mine) for it in counted]
    counts = (
        {s: statuses.count(s) for s in ('approved', 'changed', 'rejected', 'seen', 'accepted_unreviewed')}
        if items
        else None
    )
    if counts is not None and mine:  # with the page numbers that no rule names: they have no card
        counts[autoclear.COUNT] = statuses.count(autoclear.COUNT) + len(mine - {it['id'] for it in counted})
    if counts is not None and additions:
        counts['added'] = len(additions)
    if counts is not None and groups:
        pressed = {r['id'] for e in groups for r in e.get('rows') or []}
        got = collections.Counter(s for it, s in zip(counted, statuses) if it['id'] in pressed)
        got['added'] = sum(len(e.get('more') or []) for e in groups)
        counts.update({f'{k}_in_group': got[k] for k in ('approved', 'changed', 'rejected', 'added') if got[k]})
    notes = {k: d['note'] for k, d in decisions.items() if (d or {}).get('note')}
    notes.update({f'add:{a["kind"]}:{a["target"]}': a['note'] for a in additions or [] if a.get('note')})
    changes = diff(ai_wo, wo)
    appr = approvals.record(wo, approvals.load(R), left)  # #227: the tables and pages offered, approved and left alone
    lang = _language_record(wo, reviewer, date, decisions, items, additions, held_back, accept_held_back)
    v = {
        'reviewer': reviewer.strip(),
        'date': date,
        'recorded': datetime.datetime.now().isoformat(timespec='seconds'),
        'method': method,
        **({'language': {**lang, 'reviewer': reviewer.strip(), 'date': date}} if lang else {}),
        'changes': changes,
        'dropped_on_check': dropped,
        **({'approvals': appr} if appr else {}),
        **({leftasis.KEY: left} if left else {}),
        **({autoclear.KEY: auto} if auto else {}),
        **({c2groups.KEY: groups} if groups else {}),
        **({restorelines.KEY: restored} if restored else {}),
        **({'carried_approvals': kept_} if (kept_ := carried_approvals(items, decisions)) else {}),
        **({'counts': counts} if counts else {}),
        **({'gaps': open_gaps} if open_gaps else {}),
        **({'notes': notes} if notes else {}),
        **({'note': note} if note else {}),
    }
    # #151 (review 23 L3): "Review without the missing suggestions", kept in every session
    ov = load(os.path.join(R, 'ai_override.json'))
    if isinstance(ov, dict) and ov.get('by'):
        v['ai_override'] = ov
    old = load(os.path.join(R, 'review.json'))
    if old:
        v['history'] = old.pop('history', []) + [old]
    if figures:
        wo['figure_review'] = figures
    if restored:  # after check(): these come from a person, never from the AI
        wo[restorelines.KEY] = restorelines.ordered(restored, v['reviewer'], v.get('date'))
    wo['reviewed_by'] = f'{v["reviewer"]} on {date}'
    save(os.path.join(R, 'workorder.json'), wo)
    save(os.path.join(R, 'review.json'), v)
    return v


# the counts of a review with no language rows, when something else belongs in its language record
NO_FORMS = {'forms': 0, 'approved': 0, 'changed': 0, 'rejected': 0, 'not_reviewed': 0}


def _language_record(wo, reviewer, date, decisions, items, additions, held_back, accept_held_back):
    """review.json's `language`: language_review()'s counts with the added word forms, the acceptance of those not sent and the
    dictionary rule; None when there is nothing to say."""
    lang = language_review(items, decisions) if items else None
    added_forms = sum(1 for a in additions or [] if isinstance(a, dict) and a.get('kind') == 'language_form')
    if added_forms:  # "Add a word form" (#176 round 08, item 13): decided by the person who added it
        lang = {**(lang or NO_FORMS), 'added': added_forms}
    if held_back:  # #159: word forms not sent; accepted now by this reviewer, or earlier for the same forms
        acc = (
            {'by': reviewer.strip(), 'date': date, 'count': held_back['count'], 'sha': held_back.get('sha')}
            if accept_held_back
            else held_back.get('accepted')
        )
        if acc:
            lang = {**(lang or NO_FORMS), 'held_back_accepted': acc}
    rule = wo['language_parts'].get('dictionary_rule') if isinstance(wo.get('language_parts'), dict) else None
    if isinstance(rule, dict):  # #162 (H3): always write review['language'] even when 0 AI rows (e.g., DR-42)
        lang = {
            **(lang or NO_FORMS),
            'dictionary_rule': {
                'status': 'confirmed'
                if rule.get('confirmed')
                else 'declined'
                if rule.get('declined')
                else 'unconfirmed',
                'lang': rule.get('lang'),
                'scope': rule.get('scope'),
                'forms': rule.get('forms', 0),
                'places': rule.get('places', 0),
                'overrides': rule.get('overrides', 0),
                'sample_shown': rule.get('sample_shown'),
                'by': rule.get('by') or reviewer.strip(),
                'date': rule.get('date') or date,
            },
        }
    return lang
