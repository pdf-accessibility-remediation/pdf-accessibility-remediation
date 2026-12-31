"""review_workorder.py: a person reviews the AI's work order before apply.py uses it. No model, nothing sent.

    REVIEW=1 bash run_api.sh <original.pdf> <name> <label>         # stops after the AI's decisions (runs --prepare itself)
    python3 review_workorder.py <run_dir> --serve [--port 8765]    # the review page: approve, change or reject each decision,
                                                                   # and add what the AI left out (an H1, alt text, …)
    bash run_api.sh <original.pdf> <name> <label>                  # same label: applies the reviewed work order

    python3 review_workorder.py <run_dir> --prepare --pdf <file.pdf>   # review_items.json and page images (run_api.sh does this)
    python3 review_workorder.py <run_dir> --reviewer NAME [--note TEXT] # instead of the page: workorder.json was edited by hand

A finished run can be reviewed again (review/sessions.py keeps every session and every earlier result in reviews/):
    python3 review_workorder.py <run_dir> --reopen [--from 001|ai] [--pdf <original.pdf>] [--no-apply] [--discard-open]
                                    # the page, preloaded with the latest (or the named) session's choices; Finish re-applies
                                    # the reviewed order at once (no AI call): a new remediated PDF, review.md and review.html
    python3 review_workorder.py <run_dir> --sessions     # every session: who, when, from where, what changed, which is current
    python3 review_workorder.py <run_dir> --discard-open # the open session marked abandoned (kept); the current result stays
    python3 review_workorder.py <run_dir> --apply        # re-apply the latest finished session (after --no-apply or a failed apply)
    python3 review_workorder.py <run_dir> --pin [--pdf <original.pdf>]   # once, for runs made before every run kept its digest:
                                    # re-audit, check the digest's fingerprint against the record, keep the digest (free)
    python3 review_workorder.py <run_dir> --replay-to <new run folder>   # a run whose audit is not today's (pin refused):
                                    # copy its _intake/ and saved reply for a new run of the book on today's code (not a review)

--return-to URL (with --serve or --reopen; the app, app.py, passes it): after Finish the review page goes to that page,
and it links back to it. Only http://127.0.0.1:<port>/… or http://localhost:<port>/… is accepted.

The AI's version stays in workorder.ai.json. Either way the reviewed order goes through the same checks as the AI's
(workorder_check.py), and review.json records who reviewed it, when, and every change. report.py folds it into
record.json (review.workorder) and review.md. A later review replaces the earlier one; the earlier one is kept under history.
Gaps left in the reviewed order (no H1, figures without alt) are recorded with the reviewer's reason: on the page the
reviewer gives one; for a hand edit the --note is the reason.
"""

import sys, os, json, argparse, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import peak  # noqa: F401  #167: this step's peak memory, written at exit when run_api.sh asks (PEAK_FILE)
from lib import pdfium_fix  # noqa: F401  #227: PDFium's pages close in the thread that used them
from lib import langrecord
from review import core, prepared, sessions, server  # noqa: E402

RECORD_UNREADABLE = (
    "This book's run record can't be read now: it is missing or damaged. Nothing was changed. The record can only be restored "
    'from a backup, outside the app. Then do the same step again.'
)


def finished(R, a):
    """A finished run: --pin, --sessions, --reopen, --apply."""
    S = sessions
    sys.stdout.reconfigure(line_buffering=True)  # in order with the apply, verify and report steps' own output
    rec = core.load(os.path.join(R, 'record.json'))
    if a.prepare or a.serve or a.reviewer:
        sys.exit(
            f'{R} is a finished run: to review it again, python3 review_workorder.py {os.path.relpath(R)} --reopen'
        )
    try:
        if a.pin:
            with S.Lock(R, 'pin'):  # here, not in S.pin(): --reopen and --apply pin while they hold it
                print(f'{R}: {S.pin(R, a.pdf)}')
            return
        if a.replay_to:
            reply, cmd = S.replay_to(R, a.replay_to)
            print(
                f'written: {os.path.abspath(a.replay_to)}/_intake/ (if this run had one), {reply} and its .meta.json\n'
                f"a new run of the book on today's code (not a review of {R}): from pipeline/, run\n  {cmd}"
            )
            return
        if a.sessions:
            ss = S.sessions(R)
            cur = S.current_id(rec)
            if not ss and not S.never_had_sessions(R, rec):
                print(
                    'no review sessions: the records of the earlier sessions are missing, so --reopen is refused (restore them from a backup)'
                )
            elif not ss:
                print(
                    'no review sessions'
                    + (
                        ' kept (reviewed before sessions were kept: --reopen records it as session 1)'
                        if (rec.get('review') or {}).get('workorder')
                        else ' (never reviewed)'
                    )
                )
            for x in ss:
                r = S.summary_row(x)
                if x.get('status') == 'open':
                    r.update(S.name_notes(core.load(S.P(R)['draft']), x['id']))  # as last saved
                print(
                    f'{x["id"]}{" (current)" if x["id"] == cur else ""}{" " + json.dumps(r["name"], ensure_ascii=False) if r.get("name") else ""}'
                    f'{" (notes)" if r.get("notes") else ""}  {r["status"]:<9} {r["reviewer"] or "-":<12} {r["date"] or "-":<10} '
                    f'from {S.from_label(r["from"])}'
                    + (f' · carried: {r["carried"]} from {S.from_label(r["from"])}' if r.get('carried') else '')
                    + f' · {r["changes"]} change{"s" if r["changes"] != 1 else ""} from the AI'
                    + (f' · {r["since_start"]} set or changed in this session' if r['since_start'] else '')
                    + (
                        ' · summary only'
                        if r['summary_only'] and not r['inferred']
                        else ' · inferred from the summary'
                        if r['inferred']
                        else ''
                    )
                )
            vs = sorted(os.listdir(S.P(R)['versions'])) if os.path.isdir(S.P(R)['versions']) else []
            print(
                f'current result: {S.label(cur)}'
                + (f' · earlier results in reviews/versions/: {", ".join(vs)}' if vs else '')
            )
            return
        if a.discard_open and not a.reopen:  # on its own: the open session marked abandoned, nothing else
            with S.Lock(R, 'discard'):
                ids = S.discard_open(R)
            print(
                f'discarded: {", ".join(S.label(i) for i in ids)} (kept in reviews/sessions/ as abandoned); the current result '
                f'({S.label(S.current_id(rec))}) is unchanged'
            )
            return
        if not (a.reopen or a.apply):
            sys.exit('a finished run: give --reopen, --apply, --sessions, --pin, --replay-to or --discard-open')
        why = S.history_blocked(
            R, rec
        )  # 81a L2: before any promotion is completed, any pin or any lock: nothing written
        if why:
            raise S.Refused(why + (' ' + S.SAVE_WAITING if os.path.exists(S.P(R)['promoting']) else ''))
        with S.Lock(R, 'reopen' if a.reopen else 'apply'):
            try:
                rec_ = core.load(
                    os.path.join(R, 'record.json')
                )  # 85a N1: asked again under the lock, so a record cut between the
            except (OSError, ValueError):
                rec_ = None  #   first check and the lock still refuses before anything is written;
            if not isinstance(rec_, dict):  #   133r L1: the run's own record gone or unreadable is refused too
                raise S.Refused(
                    RECORD_UNREADABLE + (' ' + S.SAVE_WAITING if os.path.exists(S.P(R)['promoting']) else '')
                )
            rec = rec_
            why = S.history_blocked(R, rec)
            if why:
                raise S.Refused(why + (' ' + S.SAVE_WAITING if os.path.exists(S.P(R)['promoting']) else ''))
            saved = False
            if os.path.exists(S.P(R)['promoting']):
                print('completing an interrupted promotion')
                S.promote(R, None, None)
                rec = core.load(os.path.join(R, 'record.json'))
                saved = True
            if a.reopen:
                S.not_cleared(R)
                S.may_reopen(R, rec, a.src, a.discard_open)  # 75b section 4a: refused before the pin writes anything
            if S.basis(R) is None or not os.path.exists(os.path.join(S.P(R)['audit'], 'digest.json')):
                print('this run has no reviews/basis.json yet: pinning it first (free re-audit)')
                print(S.pin(R, a.pdf))
            if a.apply:
                done = [x for x in S.sessions(R) if x.get('status') == 'finished']
                fin = S.newer(R, rec)['finished']  # #227: the app's rule: an older review never replaces a newer result
                if not fin and saved:  # 85a N2: the interrupted save was the work, and it is done
                    print(
                        f'saved: {S.label(S.current_id(rec))} is the current result in {R}; nothing else waits to be applied'
                    )
                    return
                if not fin and done:
                    print(
                        f'nothing to apply: a newer result is already in place ({S.label(S.current_id(rec))}). To use '
                        f'{S.label(done[-1]["id"])} again, open a review from it: --reopen --from {done[-1]["id"]}'
                    )
                    return
                if not fin:
                    sys.exit('no finished session waiting to be applied (see --sessions)')
                return apply_now(R, fin, a)
            s = S.open_session(R, rec, a.src, a.pdf, a.discard_open)
            if s.get('not_carried'):
                print(
                    f'  {len(s["not_carried"])} earlier choices not carried (the decision is not the same): '
                    + ', '.join(x['id'] for x in s['not_carried'][:8])
                )
            n = (s.get('carried') or 0) + len(
                s.get('start_additions') or []
            )  # what a person added counts too, such as the lines that look like headings
            print(
                f'{S.label(s["id"])} from {S.from_label(s["from"])}'
                + (f': {n} choice{"" if n == 1 else "s"} preloaded' if s['from'] != 'ai' else '')
            )
            v = server.serve(
                S.P(R)['dir'],
                a.date,
                a.port,
                open_browser=not a.no_browser,
                files={
                    '/result/review.html': os.path.join(R, 'review.html'),
                    '/result/review.md': os.path.join(R, 'review.md'),
                },
                return_to=a.return_to,
                run_dir=R,
                lock_held=True,  # this process holds reviews/.lock
                reviewer_default=a.reviewer_default,
            )
            if not v:
                print(f'{S.label(s["id"])} stays open: run the same command again to carry on')
                return
            s = S.finish_session(R, s, rec)
            print(
                f'review recorded: {S.label(s["id"])} · {v["reviewer"]} on {v["date"]} · {len(v["changes"])} changes from the AI · '
                f'{len(s["since_start"])} set or changed in this session · {len(v["dropped_on_check"])} dropped by the check'
            )
            if a.no_apply:
                S.mark_pending(R, s)
                print(
                    f'not applied yet (ready to ship says No until it is): python3 review_workorder.py {os.path.relpath(R)} --apply'
                )
                return
            apply_now(R, s, a)
    except S.Refused as e:
        sys.exit(f'refused: {e}')


REPORT_STEP = '▶ report'  # what review/sessions.py reapply says before it runs report.py (tests/test_carryover.py holds it to that)


def language_again(R):
    """The new version in reviews/work/: the earlier version's language approval, proved again on its PDF (lib/carryover.py)."""
    from lib import carryover

    W, rec = sessions.P(R)['work'], core.load(os.path.join(R, 'record.json')) or {}
    sessions.say_(
        '  ' + carryover.language_takeover(W, os.path.join(W, (rec.get('document') or {}).get('output') or ''), home=R)
    )
    return True


def apply_now(R, s, a):
    S = sessions
    if ((core.load(os.path.join(R, 'record.json')) or {}).get('review') or {}).get('pending'):
        S.mark_pending(R, None)  # the current record goes to versions/ as it was
    say = S.say_
    asked = []
    if os.path.exists(
        os.path.join(R, '_handedit', 'hand_edit.json')
    ):  # a copy edited by hand: whether the earlier version's language approval

        def say(text):  # still holds is worked out for this PDF too, as run_api.sh does: once it is
            if str(text) == REPORT_STEP and not asked:
                asked.append(language_again(R))  # made and checked, before its report
            S.say_(text)

    s = S.reapply(R, s, a.pdf, say)
    if say is not S.say_ and not asked:
        print(
            "  note: whether the earlier version's language approval still holds was not worked out, so it is not taken over"
        )
    print(f'done: {S.label(s["id"])} is the current result in {R}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('run_dir')
    ap.add_argument('--prepare', action='store_true', help='write review_items.json and the page images')
    ap.add_argument('--pdf', help='with --prepare: the PDF the pipeline works on (the original, or _intake/intake.pdf)')
    ap.add_argument('--serve', action='store_true', help='open the review page on this computer')
    ap.add_argument(
        '--original',
        metavar='PDF',
        help='with --serve: the PDF that the run was made from. A review page that an interruption left unprepared is prepared first (no model)',
    )
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--no-browser', action='store_true')
    ap.add_argument(
        '--reviewer-default',
        metavar='NAME',
        help='with --serve or --reopen: the name the Reviewer box starts with '
        "when no name was saved (the app's Settings page, #87)",
    )
    ap.add_argument('--reviewer', help='without --serve: record a review of a hand-edited workorder.json')
    ap.add_argument(
        '--override',
        metavar='NAME',
        help='a run held because AI suggestions are missing (#151): review it without them, '
        'recorded under this name ("Review without the missing suggestions")',
    )
    ap.add_argument('--note')
    ap.add_argument('--date', default=datetime.date.today().isoformat())
    ap.add_argument(
        '--reopen', action='store_true', help='a finished run: review it again, with the earlier choices preloaded'
    )
    ap.add_argument(
        '--from',
        dest='src',
        help="with --reopen: the session to start from (001, 002, …), or ai for the AI's decisions",
    )
    ap.add_argument(
        '--no-apply', action='store_true', help='with --reopen: stop after Finish (re-apply later with --apply)'
    )
    ap.add_argument(
        '--discard-open',
        action='store_true',
        help='with --reopen --from: mark an open session abandoned (it is kept); on its own: only that, no new session',
    )
    ap.add_argument(
        '--apply', action='store_true', help='apply the latest finished session, when no newer result is in place'
    )
    ap.add_argument('--sessions', action='store_true', help='list the review sessions of a run')
    ap.add_argument(
        '--pin', action='store_true', help="keep a finished run's digest after checking its fingerprint (free re-audit)"
    )
    ap.add_argument(
        '--replay-to',
        metavar='DIR',
        help='a run that can no longer be reviewed: prepare a new run of the book in DIR '
        'from its intake and saved reply (no AI request), and print the command',
    )
    ap.add_argument(
        '--remove-older-pdfs',
        nargs='*',
        metavar='SESSION',
        help='"Clean up space" for a finished run: alone, list the '
        "previous versions whose PDF may be removed (never the current, the AI's own, an evaluated or a shipped one); with "
        'session numbers (e.g. 3 5) and --yes --by NAME, delete those PDFs only (review/prune.py)',
    )
    ap.add_argument('--yes', action='store_true', help='with --remove-older-pdfs SESSION…: delete, not only list')
    ap.add_argument('--by', help='with --remove-older-pdfs SESSION… --yes: your name, recorded in release/removed.json')
    ap.add_argument(
        '--return-to',
        metavar='URL',
        help='with --serve or --reopen: the page the review page goes to after Finish, and '
        "links back to (the app's run page; http://127.0.0.1:<port>/… or http://localhost:<port>/… only)",
    )
    a = ap.parse_args()
    clash = [
        f
        for f, on in (('--apply', a.apply), ('--pin', a.pin), ('--sessions', a.sessions), ('--replay-to', a.replay_to))
        if on
    ]
    if a.discard_open and clash:  # alone, or with --reopen --from: never silently one of the two
        sys.exit(f'--discard-open goes on its own (or with --reopen --from), not with {", ".join(clash)}')
    if a.return_to:
        try:
            server.check_return_to(a.return_to)
        except ValueError as e:
            sys.exit(f'--return-to: {e}')
    R = os.path.abspath(a.run_dir)
    ai_path = os.path.join(R, 'workorder.ai.json')
    if a.remove_older_pdfs is not None:  # "Clean up space": a list, or the chosen sessions (deleted with --yes)
        if not os.path.exists(os.path.join(R, 'record.json')):
            sys.exit(f'{R} is not a finished run (no record.json)')
        from review import prune

        items = prune.plan(R)
        if not a.remove_older_pdfs:
            for x in items:
                print(f'  {x["label"]}: {x["bytes"] / 1e6:.1f} MB')
            print(
                f'{len(items)} previous version(s) whose PDF may be removed'
                + (
                    ': name the sessions to remove, e.g. --remove-older-pdfs '
                    f'{sessions.sid_n(items[0]["id"])} --yes --by NAME'
                    if items
                    else ''
                )
            )
            if a.yes:
                sys.exit('--yes needs the sessions to remove: nothing is removed unless chosen')
            return
        by_n = {str(sessions.sid_n(x['id'])): x for x in items}
        bad = [n for n in a.remove_older_pdfs if str(n).lstrip('0') not in by_n]
        if bad:
            sys.exit(
                f"not offered (the current, the AI's own, an evaluated or a shipped version, or no such session): {', '.join(bad)}"
            )
        pick = list({by_n[str(n).lstrip('0')]['id']: by_n[str(n).lstrip('0')] for n in a.remove_older_pdfs}.values())
        for x in pick:
            print(f'  {x["label"]}: {x["bytes"] / 1e6:.1f} MB')
        if not a.yes:
            print(f'{len(pick)} PDF(s) chosen (a dry run: add --yes --by NAME to delete them)')
            return
        try:
            done = prune.remove(R, [{'id': x['id'], 'sha256': x['sha256']} for x in pick], a.by or '')
        except sessions.Refused as e:
            sys.exit(f'refused: {e}')
        print(f'removed {len(done)} PDF(s); their records and decisions are kept')
        return
    if os.path.exists(os.path.join(R, 'record.json')):
        return finished(R, a)
    if a.reopen or a.apply or a.sessions or a.pin or a.replay_to:
        sys.exit(f'{R} is not a finished run (no record.json)')
    if not os.path.exists(ai_path):
        sys.exit(f'{R} is not waiting for a review: run run_api.sh with REVIEW=1 first (no workorder.ai.json)')
    if a.serve and a.original and not prepared.ready(R):
        prepared.make(R, a.original)
    ai = core.load(ai_path)
    rerun = (
        f'from the app, "Finish review" applies it by itself (the run page: python3 {os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py")} "{R}")\n'
        f'  or in the terminal: bash run_api.sh <original.pdf> <name> {os.path.basename(R)}   (the same command as before, without REVIEW=1)'
    )

    if a.prepare:
        if not a.pdf or not os.path.isfile(a.pdf):
            sys.exit('--prepare needs --pdf <the PDF the pipeline works on>')
        d = prepared.page(R, a.pdf)
        n = sum(1 for it in d['items'] if it['priority'])
        print(
            f'review ready: {len(d["items"])} decisions, {n} to check first · page images are made as the reviewer scrolls to them'
        )
        return
    # #151 (review 23 L4): a run whose AI steps did not finish is held for the review page and the hand-edit path alike
    from lib import aistatus

    st = aistatus.status(R)
    if st['held'] and (a.serve or a.reviewer) and not a.override:
        sys.exit(
            'this run is held: some AI suggestions are missing.\n  '
            + '\n  '.join(aistatus.lines(st))
            + (
                '\nto ask the AI again: AI_RETRY=1 bash run_api.sh <original.pdf> <name> ' + os.path.basename(R)
                if aistatus.retry_parts(st)
                else ''
            )
            + f'\nto review without them: python3 {os.path.abspath(__file__)} "{R}" --override "Your Name" '
            + ('--serve' if a.serve else '--reviewer NAME')
        )
    if a.override and st['held']:
        d = aistatus.set_override(R, a.override, a.date)
        print(f'recorded: reviewed without the missing AI suggestions, by {d["by"]}')
    if a.serve:
        if not os.path.exists(os.path.join(R, 'review_items.json')):
            sys.exit('no review_items.json: run with --prepare --pdf <file.pdf> first')
        langrecord.refuse(R)
        d = core.load(os.path.join(R, 'review_items.json'))
        if not (d.get('session') or {}).get('key') and os.path.isfile(
            d.get('pdf') or ''
        ):  # prepared before runs had an id
            b = sessions.first_basis(R, d['pdf'])
            d['session'] = {'key': f'{b["run_id"]}:001', 'id': '001', 'first': True, 'name_default': 'Session 1'}
            core.save(os.path.join(R, 'review_items.json'), d)
        v = server.serve(
            R, a.date, a.port, open_browser=not a.no_browser, return_to=a.return_to, reviewer_default=a.reviewer_default
        )
        if v:
            print(
                f'review recorded: {v["reviewer"]} on {v["date"]} · {len(v["changes"])} changes · '
                f'{len(v["dropped_on_check"])} dropped by the check · {len(v.get("gaps") or [])} gaps left open\nnext: {rerun}'
            )
        return
    if not a.reviewer:
        sys.exit('give --serve for the review page, or --reviewer NAME to record a hand-edited workorder.json')
    try:
        wo = json.load(open(os.path.join(R, 'workorder.json'), encoding='utf-8'))
    except json.JSONDecodeError as e:
        sys.exit(f'workorder.json is not valid JSON: line {e.lineno}, column {e.colno}: {e.msg}')
    gap_default = f'hand edit: --note says: {a.note}' if a.note else 'hand edit: no reason asked for'
    try:
        v = core.finish(R, ai, wo, a.reviewer, a.date, 'hand-edit', note=a.note, gap_default=gap_default)
    except ValueError as e:
        sys.exit(str(e))
    for c in v['changes']:
        print(f'  {c["change"]}: {c["where"]}' + (f' [{c["id"]}]' if c.get('id') else ''))
    for d in v['dropped_on_check']:
        print(f'  dropped by the check: {d["where"]}: {d["why"]}')
    for g in v.get('gaps') or []:
        print(f'  warning, left open: {g["what"]}')
    print(
        f'review recorded: {v["reviewer"]} on {v["date"]} · {len(v["changes"])} changes · {len(v["dropped_on_check"])} dropped by the check\nnext: {rerun}'
    )


if __name__ == '__main__':
    main()
