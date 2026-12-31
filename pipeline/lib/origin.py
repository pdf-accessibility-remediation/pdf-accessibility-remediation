"""lib/origin.py: the AI call behind a run's work order (sponsor checklist 11.5; Patrick, 2026-11-01). The real cost is shown
always: a run that made the call is its own origin; a run that reused a saved reply (FROM=, REPLY=, a review's re-apply)
carries the original call's cost, model, prompt and date, marked as from that call, while its own spending stays $0
(cost_total_usd, unchanged).

    of_record(rec, here=None)  {cost_usd, model, prompt_file, prompt_sha256, date} of the call, or None when none is found
    carried(rec)               what a saved reply takes with it into a later reuse ({'original_call': …} or {})
    summary(rec, here=None)    record.json `ai_call`: the call, its cost per page, and whether this run reused it
    in_run(rec, R, prev)       the same as report.py records it, with `cost_not_all_read` when a part of the PDF's costs can't be read
    words(ai)                  the call in plain words for a person: (cost line, model and instructions line)

A run with no call at all (decide.py --no-model, run.no_model: a PDF edited by hand, brought back for review) is $0 and
says so; it has no model or prompt to show. When the AI checked the hand edit (#100, record `hand_edit.ai_check`), that one call
is its cost: `cost_usd` and `hand_edit_check` {cost_usd, model, prompt_file, prompt_sha256, date}, still `no_model` (the work
order was a person's).

Order: run.original_call (written by decide.py from a reply's meta); then a real call's own fields (cost_total_usd, else
run.usage.cost_usd for records from 2026-10-03); then, for a replay, the reply's meta file and a record beside the reply
whose raw_reply is the same text and which made a real call. A replay's own $0 is never read as the original's cost.
A run that made figure requests (issue #63) counts them all in its cost, and adds `calls`, the figure requests' prompt
and the first request's note (figure_calls), so a replay of a replay still names both prompts.
"""

import glob, html, json, os
from typing import Any
from lib import costread

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # pipeline/: response_from is written relative to it


def _load(p):
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _real(rec):
    """The call this record made itself, or None (a replay, or a record with no cost at all)."""
    run = rec.get('run') or {}
    if run.get('response_from'):
        return None
    total = rec.get('cost_total_usd')
    cost = total if total is not None else ((costread.RUN(run)[0] or {}).get('usage') or {}).get('cost_usd')
    if not costread.is_cost(cost):  # none, or one that can't be read
        return None
    return {
        'cost_usd': cost,
        'model': run.get('model'),
        'prompt_file': run.get('prompt_file'),
        'prompt_sha256': run.get('prompt_sha256'),
        'date': run.get('started'),
        **figure_calls(run),
    }


def figure_calls(run):
    """A run that made figure requests (issue #63): how many requests the cost covers, the figure requests' prompt and the
    note the first request was given; {} for a single request, so its records don't change."""
    fp = run.get('figure_passes') or {}
    if not fp:
        return {}
    more = (run.get('more_passes') or {}).get(
        'requests'
    ) or 0  # additional requests (lib/morepasses.py): the work order's own prompt
    return {
        'calls': len(run.get('passes') or []) or 1 + (fp.get('requests') or 0) + more,
        'figure_prompt_file': fp.get('prompt_file'),
        'figure_prompt_sha256': fp.get('prompt_sha256'),
        'note': fp.get('note'),
    }


def find(response_from, raw_reply, here=None):
    """A replay's original call from where it is kept: the reply's meta file, else a record beside the reply (its own
    folder or one level down) that holds the same reply text and made the call."""
    if not response_from:
        return None
    p = response_from if os.path.isabs(response_from) else os.path.normpath(os.path.join(here or HERE, response_from))
    meta = _load(p + '.meta.json') or {}
    if isinstance(meta.get('original_call'), dict):
        return meta['original_call']
    if not raw_reply:
        return None
    d = os.path.dirname(p)
    for q in [os.path.join(d, 'record.json')] + sorted(glob.glob(os.path.join(d, '*', 'record.json'))):
        r = _load(q)
        if not isinstance(r, dict) or r.get('raw_reply') != raw_reply:
            continue
        got = (r.get('run') or {}).get('original_call') or _real(r)
        if got:
            return got
    return None


def of_record(rec, here=None):
    run = rec.get('run') or {}
    if isinstance(run.get('original_call'), dict):
        return run['original_call']
    return _real(rec) or find(run.get('response_from'), rec.get('raw_reply'), here)


def carried(rec):
    """For a meta file written beside a saved reply (batch_api.sh FROM=, review_workorder.py --replay-to, regression.py
    --seed): the original call, so a replay of a replay still names it."""
    oc = of_record(rec)
    return {'original_call': oc} if oc else {}


def summary(rec, here=None):
    """record.json `ai_call`: the stored one when the record has it, else worked out now (a record made before). A cost that can't be read is not
    recorded: never shown as an amount."""
    if isinstance(rec.get('ai_call'), dict):
        ai = rec['ai_call']
        cost, per_page = ai.get('cost_usd'), ai.get('cost_per_page_usd')
        if cost is not None and not costread.is_cost(cost):
            return {**ai, 'cost_usd': None, 'cost_per_page_usd': None}
        return ai if per_page is None or costread.is_cost(per_page) else {**ai, 'cost_per_page_usd': None}
    if (rec.get('run') or {}).get(
        'no_model'
    ):  # decide.py --no-model (a PDF edited by hand): there was no work-order call
        ck = (rec.get('hand_edit') or {}).get(
            'ai_check'
        )  # #100: the AI's check of the hand edit is the one call it made
        out = {
            'cost_usd': 0,
            'cost_per_page_usd': 0,
            'model': None,
            'prompt_file': None,
            'prompt_sha256': None,
            'date': None,
            'reused': False,
            'no_model': rec['run']['no_model'],
        }
        from lib import hecheck

        if isinstance(ck, dict) and hecheck.total(ck):
            out.update(
                cost_usd=hecheck.total(ck),
                hand_edit_check={
                    **{k: ck.get(k) for k in ('model', 'prompt_file', 'prompt_sha256', 'date')},
                    'cost_usd': hecheck.total(ck),
                },
            )
        return out
    oc = of_record(rec, here) or {}
    pages = (rec.get('document') or {}).get('pages')
    cost = oc.get('cost_usd') if costread.is_cost(oc.get('cost_usd')) else None
    # a replay's run.model is already the reply's own (decide.py takes it from the meta); its prompt_file is today's, never shown
    return {
        'cost_usd': cost,
        'cost_per_page_usd': round(cost / pages, 6) if cost is not None and pages else None,
        'model': oc.get('model') or (rec.get('run') or {}).get('model'),
        'prompt_file': oc.get('prompt_file'),
        'prompt_sha256': oc.get('prompt_sha256'),
        'date': oc.get('date'),
        'reused': bool((rec.get('run') or {}).get('response_from')),
        **{k: oc[k] for k in ('calls', 'figure_prompt_file', 'figure_prompt_sha256', 'note') if oc.get(k) is not None},
    }


def in_run(rec: dict[str, Any], R: str, prev: dict[str, Any] | None = None) -> dict[str, Any]:
    """summary() for the record that report.py writes in run folder R. When a part of what the PDF has cost can't be read, it says so for good:
    nothing in the record alone would. prev: the earlier record, when a review is applied again."""
    ai = summary(rec)
    if costread.unreadable(R) or costread.is_part((prev or {}).get('ai_call')):
        ai = {**ai, 'cost_per_page_usd': None, costread.NOT_ALL: True}
    return ai


def money(x):
    """$0.256, or $0.0006 for an amount under a cent (a cost per page)."""
    return f'${x:.3f}' if x >= 0.01 or x == 0 else f'${x:.4f}'


def cost_cell(cost: float | None, pages: int | None, unread: bool) -> str:
    """The "AI Cost" of one PDF in summary.html, as HTML. unread: a part of what the PDF has cost can't be read."""
    from lib import costs

    if unread:  # what a page costs isn't known then
        return (
            costs.COST_NOT_KNOWN if cost is None else f'{money(cost)}<br><span class="note">{costs.NOT_ALL_READ}</span>'
        )
    if cost is None:
        return 'not recorded'
    return money(cost) + (f'<br><span class="note">{money(cost / pages)} per page</span>' if pages else '')


def part_words(ai: dict[str, Any], cost: str) -> str:
    """The cost words, when a part of what the PDF has cost can't be read: never $0, and an amount is said to be only a part."""
    if not costread.is_part(ai):
        return cost
    from lib import costs

    return f'{cost}, {costs.NOT_ALL_READ}' if ai.get('cost_usd') else costs.COST_NOT_KNOWN


def batch_note(B: str) -> str:
    """summary.html's paragraph about the damaged cost records of a batch, as HTML; '' without any."""
    from lib import costs, damage

    if not costs.batch_unreadable(B):
        return ''
    said = damage.batch_costs(B)
    return f'<p><strong>{html.escape(said.heading)}:</strong> {html.escape(said.meaning)}</p>'


def words(ai):
    """(cost words, model words) for a person. Cost: "$0.256 ($0.0006 per page)", with "from the original call on October 26,
    2026" when this run reused the reply; "not recorded" when no original cost is known; "not known (damaged record)", or an amount "not
    including some charges in a damaged record", when a file of costs is damaged."""
    cost, model = _words(ai)
    return part_words(ai, cost), model


def hand_edit_line(ai: dict[str, Any]) -> str:
    """The cost of a PDF edited by hand, for the top of its report: no AI wrote its work order, but the AI may have checked the edit, and that cost can
    be damaged."""
    check = ai.get('cost_usd')
    said = 'AI cost $0 for the work order' + (f"; the AI's check of the hand edit cost ${check:.3f}" if check else '')
    if not costread.is_part(ai):
        return said
    from lib import costs

    return f'{said}, {costs.NOT_ALL_READ}' if check else f'{said}; other AI cost {costs.COST_NOT_KNOWN}'


def _words(ai):
    from lib import dates as D

    if ai.get('no_model') and ai.get('hand_edit_check'):  # #100
        c = ai['hand_edit_check']
        return (
            f"{money(c['cost_usd'])} for the AI's check of the hand edit; no AI call for the work order",
            f'{c.get("model") or "not recorded"} · Instructions: {(c.get("prompt_file") or "").removesuffix(".md") or "not recorded"} (the check only; '
            + ai['no_model'].removeprefix('no AI call: ')
            + ')',
        )
    if ai.get('no_model'):
        return '$0: no AI call', 'none: ' + ai['no_model'].removeprefix('no AI call: ')
    if ai.get('cost_usd') is None:
        cost = 'not recorded'
    else:
        cost = money(ai['cost_usd']) + (
            f' ({money(ai["cost_per_page_usd"])} per page)' if ai.get('cost_per_page_usd') is not None else ''
        )
        if ai.get('reused'):
            cost += (
                f', from the original AI request on {D.day(ai.get("date"))}'
                if ai.get('date')
                else ', from the original AI request'
            )
        if (ai.get('calls') or 1) > 1:
            cost += f' · {ai["calls"]} AI requests'
    instr = (ai.get('prompt_file') or '').removesuffix('.md') or 'not recorded'
    if ai.get('figure_prompt_file'):
        instr += ' + ' + ai['figure_prompt_file'].removesuffix('.md')
    return cost, f'{ai.get("model") or "not recorded"} · Instructions: {instr}'
