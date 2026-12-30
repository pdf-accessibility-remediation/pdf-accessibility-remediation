"""apply_scantables.py: the tables of scanned pages that a person approved beside the page, one by one (#227; checklist 5.9, WCAG 1.3.1).

op_tables_from_scans(run, spec)  builds each one from the reading that was approved (lib/tablereview.py; over several pages lib/tablespan.py)

A module of its own, because it needs the step that hides text (lib/apply_hiding.py), which itself needs lib/apply_tables.py.
"""

import sys
from typing import Any

import pikepdf

from lib import apply_hiding, tablereview, tablespan
from lib.apply_forms import form_run_why
from lib.apply_run import PG, ApplyRun, ok
from lib.apply_tables import approval_why, refuse_offer
from lib.apply_text import desc_runs
from lib.apply_tree import reindex


def _spoken_later(run: ApplyRun, runs: set[tuple]) -> bool:
    """Whether a tag that gets its spoken text later (op_spoken_words) holds one of these runs: build() can't see it."""
    return any(
        (p, sk or 0, m) in runs
        for og, P in run._SP_PENDING.items()
        for p, sk, m in desc_runs(run, P['el'], run.eff_pg.get(og))
    )


def _refusal(run: ApplyRun, offer: dict[str, Any], header_rows: Any, header_cols: Any) -> str:
    """Why this table can't be built, or ''. Every check, and no change: what fails after this has left a table half built."""
    if not tablespan.whole(offer):
        return "its pages don't fit together"
    mine = tablespan.runs(offer)
    if _spoken_later(run, mine | tablespan.between(offer)):
        return 'a line of this table was given its own spoken text, which would be lost in the table'
    try:
        if not offer.get('parts'):
            tablereview.build(run.pdf, offer.get('page'), offer, header_rows, header_cols, only_check=True)
            return ''
        tablespan.build(run.pdf, offer, header_rows, header_cols, only_check=True)
    except tablereview.Refused as e:
        return str(e).rstrip('.')
    if any(form and form_run_why(run, (page, form, mcid)) for page, form, mcid in tablespan.again(offer)):
        return 'the column names on a later page could not be marked as decoration'
    return ''


def _hide_again(run: ApplyRun, runs: list[tuple]) -> None:
    """The column names and the title that the later pages of a table print again are decoration: build() has taken their tags already."""
    plan = apply_hiding._Plan({'elements': []})
    plan.released = {}
    layout = pikepdf.Dictionary(Type=pikepdf.Name.Layout)
    label = 'column names or title of a table, printed again on its next page'
    plan.targets = {(page, form or None, mcid): (None, None, layout, label) for page, form, mcid in runs}
    apply_hiding._write_streams(run, plan)
    if len(plan.done) != len(runs):
        raise RuntimeError('what its later pages print again could not be marked as decoration')


def op_tables_from_scans(run: ApplyRun, spec: list[Any]) -> None:
    """Tables a person approved, one by one, beside the scan (lib/tablereview.py). Runs after every step that hides text or gives a word its spoken text
    and before the steps that read paragraphs, lists and headings. _refusal() makes every check before the first change. Whatever fails after it stops
    apply.py before a PDF is saved, so a table is built whole or left as it was."""
    res = run.log['tables_from_scans'] = {'built': [], 'refused': []}
    for it in spec:
        o = it.get('offer') if isinstance(it, dict) else None
        pno = o.get('page') if isinstance(o, dict) else None
        what = f'table approved on {PG(run, pno)}'

        why = approval_why(run, it, tablereview.sha)
        if why:
            refuse_offer(run, res, what, pno, why)
            continue
        reindex(run)
        why = _refusal(run, o, it.get('header_rows'), it.get('header_cols'))
        if why:
            refuse_offer(run, res, what, pno, why)
            continue
        pages = o.get('pages') or [pno]
        had = {g for g, p in run.eff_pg.items() if p in pages}
        run.TREE_V += 1  # build() writes the tag tree itself: the kept index is stale from here,
        try:
            if o.get('parts'):
                r = tablespan.build(run.pdf, o, it.get('header_rows'), it.get('header_cols'))
                _hide_again(run, r.pop('again'))
            else:
                r = tablereview.build(run.pdf, pno, o, it.get('header_rows'), it.get('header_cols'))
        except Exception as e:  # also a Refused: part of the tags may be written, so no PDF is
            sys.exit(
                f'apply.py stopped: the table approved on {PG(run, pno)} could not be built ({type(e).__name__}: {e}). Nothing was written. Take that approval back on the review page and run again.'
            )
        finally:
            run.TREE_V += 1  #   and after it, however it ended
        reindex(run)
        run.IN_TABLE.update(had - run.eff_pg.keys())
        res['built'].append(
            {
                'page': pno,
                'id': o['id'],
                'caption': o.get('caption'),
                'header_rows': it['header_rows'],
                'header_cols': it['header_cols'],
                **r,
                **it['approved'],
            }
        )
        ok(run, 'table built from a scan, approved by a person')
