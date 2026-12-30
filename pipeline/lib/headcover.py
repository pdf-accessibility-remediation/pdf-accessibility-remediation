"""lib/headcover.py: the headings that a work order says nothing about (#227, row 49).

From workorder_v20 on, the AI names every heading once: with a new level (`retype`), as right as it is (`headings_kept`), or under a style (`rolemap`).
What it leaves out where the outline is not sound is asked for once more, in one additional request: a skipped level, a second title, a likely running
head. What is open after that is listed in review.md, also the headings that were not worth a request. An older answer was never asked to name them,
so nothing is listed for it (topics.names_every_heading).

    omitted(digest, wo)          the headings no decision names, in the book's order
    still_open(...)              after apply.py: those of them that are open in the result, for review.md
    outline, read_outline        the headings after the order, and those of them that no rule hides
    ask(digest, wo, left)        those of them to ask about again, at most MOST
    refused(rejected)            the headings whose only decision apply.py could not carry out: they are open too
    deferral(left, page_words)   the entry for review.md about those still open
    hold, release                the request's worst case in attempts.json while its charge is not known

Nothing here reads the API key or opens a connection.
"""

import json
import os
import re
from collections.abc import Callable, Iterable
from typing import Any

from lib import aisend, rankgroups, resumepass, rulemisses, samewords

MOST = 150  # headings one request asks about
LEAST = 10  # fewer are asked about only when no more are left: a smaller request is hardly cheaper
LEFT = 'Headings without a decision by the AI: '
AGAIN = 'headings_again'  # the additional request's name in run.json's more_passes
OTHER_WORDS = 'zq 0 zq, qx'  # no book prints this line: a rule that matches it matches any line
REFUSED = re.compile(
    r'(?P<what>retype|/S|join) (?P<obj>\d+ \d+)\b'
)  # how apply.py's log names a refused decision about one tag
NOT_MERGED = re.compile(r'merge .*\((\d+), (\d+)\)')  # and a tag that `merges` could not fold into its neighbor
TOPIC = 'Headings and Contents'  # the topic of a deferral about a heading's level (lib/topics.py)
QUOTED = re.compile(r'“([^“”]+)”|"([^"]+)"|(?<!\w)‘(.+?)’(?!\w)|(?<!\w)\'(.+?)\'(?!\w)')  # the words between two marks


def _rows(value: Any) -> list[dict[str, Any]]:
    """The entries of a list in an answer. Anything that has another form counts as absent: the check of the work order reports it."""
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def _names(value: Any) -> set[str]:
    return {x for x in value if isinstance(x, str)} if isinstance(value, list) else set()


def _merged(digest: dict[str, Any], wo: dict[str, Any]) -> set[str]:
    """The headings that `merges` folds into the tag next to them: as in apply.py (merge()), the tag right after the heading ("next") or right before
    it, under the same parent, has a style the rule names. A rule for a style says nothing about a heading of that style that stands alone. An audit
    without these neighbors (heading_siblings) proves no merge."""
    beside = digest.get('heading_siblings') or {}
    out = set()
    for heading in [*(digest.get('headings') or []), *(digest.get('headings_not_shown') or [])]:
        before, after = beside.get(heading['obj']) or (None, None)
        for rule in _rows(wo.get('merges')):
            neighbor = after if rule.get('direction') == 'next' else before
            if rule.get('style') == heading.get('style') and neighbor in _names(rule.get('with')):
                out.add(heading['obj'])
    return out


def _styles(wo: dict[str, Any]) -> tuple[set[str], tuple[str, ...]]:
    """(the styles a decision about whole styles names, the openings of the others)."""
    roles = wo.get('rolemap')
    names = set(roles) if isinstance(roles, dict) else set()
    openings = []
    for key, field in (('toc', 'item_styles'), ('notes', 'styles')):
        part = wo.get(key)
        if isinstance(part, dict):
            names |= _names(part.get(field))
    for key, field in (('toc', 'item_prefix'), ('captions', 'style')):
        part = wo.get(key)
        if isinstance(part, dict) and isinstance(part.get(field), str) and part[field]:
            openings.append(part[field])
    return names, tuple(openings)


def _objs(wo: dict[str, Any]) -> set[str]:
    """The tags that a decision names one by one."""
    out = _names(wo.get('headings_kept'))
    for row in _rows(wo.get('retype')):
        out.add(str(row.get('obj')))
    for row in _rows(wo.get('join')):
        out |= {str(row.get('obj')), str(row.get('into'))}
    hidden = wo.get('artifacts')
    if isinstance(hidden, dict):
        out |= {str(row.get('obj')) for row in _rows(hidden.get('elements'))}
    for group in _rows(wo.get('heading_groups')):  # a person's choice for many lines at once
        out |= {str(row.get('obj')) for row in _rows(group.get('lines')) + _rows(group.get('left'))}
    for row in _rows(wo.get('deferrals')):  # left to a person, by obj; the check took out those that can't be meant
        out |= _names(row.get('objs'))
    return out


def _pages(row: dict[str, Any]) -> set[int]:
    """The pages that a deferral names, one by one or as a range."""
    pages, span = row.get('pages'), row.get('page_range')
    out = {page for page in pages if isinstance(page, int)} if isinstance(pages, list) else set()
    if isinstance(span, list) and len(span) == 2 and all(isinstance(page, int) for page in span):
        out |= set(range(span[0], span[1] + 1))
    return out


def _quoted(digest: dict[str, Any], wo: dict[str, Any], more: Iterable[dict[str, Any]]) -> set[str]:
    """The headings that a deferral leaves to a person by page and words, without an obj: 'The level of "Lesson 4" is unclear', PDF 12. Such an entry has
    the topic of headings, and its `what` quotes all of the heading's words. Two headings with the same words on one page can't be told apart, so
    neither is meant: both stay open. A quotation in `why`, or on another topic, says nothing about the heading's level."""
    wanted = set()
    for row in _rows(wo.get('deferrals')):
        if _names(row.get('objs')) or row.get('topic') != TOPIC:
            continue
        said = {samewords.words(next(filter(None, found))) for found in QUOTED.findall(str(row.get('what') or ''))}
        wanted |= {(page, words) for page in _pages(row) for words in said if words}
    if not wanted:
        return set()
    shown = [*(digest.get('headings') or []), *(digest.get('headings_not_shown') or []), *more]
    there: dict[tuple[Any, tuple[str, ...]], set[str]] = {}
    for obj, page, words in {(h['obj'], h.get('page'), samewords.words(str(h.get('text') or ''))) for h in shown}:
        there.setdefault((page, words), set()).add(obj)
    return {obj for place in wanted if len(objs := there.get(place, set())) == 1 for obj in objs}


def _hidden(heading: dict[str, Any], rules: Iterable[dict[str, Any]]) -> bool:
    """Whether a rule is written for this heading's words. One that takes every line of a band names no heading: most headings on its pages stand
    outside the band and are still read."""
    page, text = heading.get('page'), str(heading.get('text') or '')
    if not isinstance(page, int):
        return False
    return any(
        samewords.rule_names(rule, text, page) and not samewords.rule_names(rule, OTHER_WORDS, page) for rule in rules
    )


def omitted(
    digest: dict[str, Any], wo: dict[str, Any], more: Iterable[dict[str, Any]] = (), missed: Iterable[int] = ()
) -> list[dict[str, Any]]:
    """The digest's headings that no decision names: not by themselves, not under their style, and not in a rule that hides their line. more: the headings
    that additional requests showed. missed: the numbers, from 1, of the rules that hid nothing: they name no heading. Only apply.py's log says which
    (rulemisses.missed), so before that step every rule counts."""
    more = list(more)
    objs = _objs(wo) | _merged(digest, wo) | _quoted(digest, wo, more)
    styles, openings = _styles(wo)
    artifacts = wo.get('artifacts')
    written = artifacts.get('text_rules') if isinstance(artifacts, dict) else None
    without = set(missed)
    rules = _rows([rule for n, rule in enumerate(written, 1) if n not in without]) if isinstance(written, list) else []
    out = []
    for h in [*(digest.get('headings') or []), *more]:
        style = str(h.get('style') or '')
        if h['obj'] in objs or style in styles or openings and style.startswith(openings) or _hidden(h, rules):
            continue
        out.append(h)
    return out


def still_open(digest: dict[str, Any], wo: dict[str, Any], left: Iterable[str], log: dict[str, Any]) -> set[str]:
    """The headings without a decision once apply.py is done. left: those the answer didn't name (run.json's headings_left); a person's review may have named
    some since. log: apply.py's. A heading that only a rule names which hid nothing is open too. One that apply.py made ordinary text is no heading now."""
    more = digest.get('headings_not_shown') or []
    unnamed = {h['obj'] for h in omitted(digest, wo, more)}
    unnamed_now = {h['obj'] for h in omitted(digest, wo, more, rulemisses.inactive(log))}
    open_ = (set(left) & unnamed) | (unnamed_now - unnamed) | refused(log.get('rejected') or [], wo, digest)
    return open_ - {row['obj'] for row in log.get('made_text') or []}


def outline(digest: dict[str, Any], wo: dict[str, Any]) -> list[dict[str, Any]]:
    """The headings a reader meets once the order is carried out, [{obj, now, ...}] in the book's order: those that additional requests showed
    too, and none that is folded into another one."""
    whole = {**digest, 'headings': [*(digest.get('headings') or []), *(digest.get('headings_not_shown') or [])]}
    folded = _merged(digest, wo)
    return [x for x in rankgroups.outline(None, whole, wo) if x['now'] and x['obj'] not in folded]


def read_outline(digest: dict[str, Any], wo: dict[str, Any]) -> list[dict[str, Any]]:
    """outline() without the lines that a rule hides by their words, such as a running head tagged as a heading."""
    artifacts = wo.get('artifacts')
    rules = _rows(artifacts.get('text_rules')) if isinstance(artifacts, dict) else []
    return [row for row in outline(digest, wo) if not _hidden(row, rules)]


def unsound(rows: list[dict[str, Any]], left: set[str]) -> set[str]:
    """Of the headings in `left`, those where the outline (outline()) is not sound: a heading that skips a level, or the one before it when that
    is the open one of the two; and every title when the book has several."""
    skipping = rankgroups.skips(rows)
    out = set()
    for before, row in zip([None, *rows], rows):
        if row['obj'] in skipping:
            pair = [row['obj'], *([before['obj']] if before else [])]
            out |= set([obj for obj in pair if obj in left][:1])
    titles = [row['obj'] for row in rows if row['now'] == 'H1']
    return out | (left.intersection(titles) if len(titles) > 1 else set())


def ask(
    digest: dict[str, Any], wo: dict[str, Any], left: list[dict[str, Any]], most: int = MOST
) -> list[dict[str, Any]]:
    """Of the headings left out, those to ask about, in the book's order: where the outline is not sound, and likely running heads. The others
    keep a level that fits, so no request is worth its cost for them. wo: checked, so every value has its form."""
    odd = unsound(outline(digest, wo), {h['obj'] for h in left})
    return [h for h in left if h['obj'] in odd or h.get('running_head')][:most]


def refused(rejected: Iterable[dict[str, Any]], wo: dict[str, Any], digest: dict[str, Any]) -> set[str]:
    """The tags whose decision apply.py could not carry out (its log's `rejected`): a new level, a line that was to be joined, or a heading that was
    to be merged. A line with another decision of its own is not open."""
    ops = [str(x.get('op') or '') for x in rejected]
    found = [m for op in ops if (m := REFUSED.match(op))]
    levels = {m['obj'] for m in found if m['what'] != 'join'}
    named = _names(wo.get('headings_kept')) | {str(row.get('obj')) for row in _rows(wo.get('retype'))}
    alone = {f'{m[1]} {m[2]}' for op in ops if (m := NOT_MERGED.match(op))}
    if alone:
        alone &= {h['obj'] for h in omitted(digest, {**wo, 'merges': []}, digest.get('headings_not_shown') or [])}
    return levels | alone | {m['obj'] for m in found if m['what'] == 'join' and m['obj'] not in named}


def deferral(left: list[dict[str, Any]], page_words: Callable[[Any], str]) -> dict[str, Any]:
    """The entry for review.md: the first headings by name, the others by their number (run.json's headings_left names them all). page_words(page) ->
    "PDF 9 (printed 3)"."""
    shown = samewords.first_named(
        left,
        lambda h: f'{page_words(h.get("page"))}: "{str(h.get("text") or "")[:60]}" ({h.get("level") or h.get("style")})',
        [h.get('page') for h in left],
        page_words,
    )
    return {
        'what': f'{LEFT}{len(left)} heading{"" if len(left) == 1 else "s"}',
        'why': 'the AI was asked to name every heading. It did not name these, or its decision about them could not be carried out, so each keeps its level. '
        f'A person compares the levels with the pages: {shown}',
        'pages': sorted({h['page'] for h in left if isinstance(h.get('page'), int)}),
    }


# ------------------------------------------------------------------ the request's cost while its charge is not known
def _attempts(folder: str) -> tuple[str, list[dict[str, Any]]]:
    path = os.path.join(folder, 'attempts.json')
    if not os.path.exists(path):
        return path, []
    with open(path, encoding='utf-8') as file:
        return path, json.load(file)


def hold(folder: str, started: str, number: str, worst: float) -> None:
    """Before the request goes out: attempts.json counts its worst case, so a run that stops here has it on record. release() takes it away again."""
    path, rows = _attempts(folder)
    rows.append(
        {
            'started': started,
            'pass': number,
            'cost_usd': None,
            'worst_usd': aisend.rounded_up(worst),
            'stopped': True,
            'note': resumepass.IN_FLIGHT,
            'held': AGAIN,
        }
    )
    resumepass.write_atomic(path, json.dumps(rows, indent=1))


def release(folder: str, started: str) -> None:
    """After run.json holds what the request cost."""
    path, rows = _attempts(folder)
    kept = [r for r in rows if not (r.get('held') == AGAIN and r.get('started') == started)]
    if kept:
        resumepass.write_atomic(path, json.dumps(kept, indent=1))
    elif rows:
        os.remove(path)
