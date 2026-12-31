"""verarules.py: which rules of the pinned veraPDF profile really ran, and when two results can be compared.

The profile (verapdf/WCAG-2-2-Machine.xml) has 107 rules. A rule names the kind of object it checks, and veraPDF makes no
check for a name it doesn't know, but counts the rule as passed. 39 of the rules named such objects ("SA…").
On 2026-12-24 (#227) 28 of them, ADDED, were given the names veraPDF knows, as in its own PDF/UA-1 profile. The other 11
have no counterpart, so they still make no check. vera.py writes them into each result as `rules_not_run`; a result
without that key was made with the earlier profile, where all 39 didn't run.

Standard library only: the app, the report and vera.py read it.
"""

import re
from typing import Any

TOTAL = 107
# tables, lists, contents and headings built from the wrong tags
ADDED = frozenset(
    [f'7.2-{n}' for n in (*range(3, 15), 16, *range(17, 21), 26, 27, 28, *range(36, 41))]
    + ['7.4.4-1', '7.4.4-2', '7.4.4-3']
)
CANT_RUN = (
    '1.3.1-1',
    '1.3.1-2',
    '1.4.3-1',
    '1.4.4-1',
    '1.4.10-1',
    '2.4.9-1',
    '4.1.2-16',
    '4.1.2-17',
    '4.1.2-18',
    '4.1.2-19',
    '4.1.2-29',
)
CONTRAST = '1.4.3-1'
# these pass in every PDF that names its main language, whatever its tags: a fault means that the PDF names none (the profile's own tests)
NO_LANGUAGE = frozenset(f'7.2-{n}' for n in (2, *range(21, 26), *range(30, 35)))


def ran(v):
    return isinstance(v, dict) and 'not_run' not in v and v.get('rules') is not None


def comparable(before, after):
    """Both results exist and were made with the same profile. A fault found by one profile only says nothing about the PDF."""
    return ran(before) and ran(after) and before.get('profile_sha256') == after.get('profile_sha256')


def why_not(before, after):
    """Why the two aren't compared, in plain words, or None when they are."""
    if comparable(before, after):
        return None
    if ran(before) and ran(after):
        return 'the original was checked with a different set of rules and could not be checked again'
    return 'veraPDF did not run on both files'


def not_run(v):
    """The profile's rules that made no check in this result."""
    if not ran(v):
        return []
    ids = v.get('rules_not_run')
    return (
        list(ids)
        if ids is not None
        else sorted([*CANT_RUN, *ADDED], key=lambda r: [int(x) for x in r.replace('-', '.').split('.')])
    )


def not_checked(v, contrast=False):
    """The line shown beside a result: how many rules it says nothing about. contrast: this version has its own contrast check."""
    ids = not_run(v)
    if not ids:
        return None
    s = f'{len(ids)} of the {TOTAL} rules were not checked, because veraPDF could not run them.'
    return s + (
        (' Low contrast is one of them and has its own check.' if contrast else ' Low contrast is one of them.')
        if CONTRAST in ids
        else ''
    )


def batch_note(counts):
    """The same for a batch, one line under its table. counts: each finished book's number of rules that made no check (None or 0: nothing to say)."""
    ns = sorted({n for n in counts if n})
    if not ns:
        return None
    return (
        f'{ns[0]} of the {TOTAL} rules were not checked in any book'
        if len(ns) == 1
        else f'Between {ns[0]} and {ns[-1]} of the {TOTAL} rules were not checked, depending on the book'
    ) + ', because veraPDF could not run them.'


def own_note(n, counts):
    """What a book's own row of a batch says: how many rules made no check for it, when the batch's books differ in that. n: its number; counts: every book's."""
    return f'{n} rules not checked' if n and len({c for c in counts if c}) > 1 else ''


ONE_EACH = re.compile(
    r'^(?:6\.2-1|7\.1-(?:4|8|9|10|11)|7\.10-\d|7\.15-1|7\.16-1|7\.21\.3\.\d-\d|7\.21\.4\.1-1|7\.21\.6-\d)$'
)  # one check for the whole PDF, or for a font: not a place in the text


def many(rule):
    """A rule's failed checks in words: "22 places"; "1 check" where the rule looks at the whole PDF or at a font."""
    n = rule['failed']
    return f'{n:,} {"check" if ONE_EACH.match(rule["id"]) else "place"}{"" if n == 1 else "s"}'


def about(rule: dict[str, Any]) -> str:
    """What a rule is about, for the report: rules.json's words without the name of the script that checks the same thing, which tells staff
    nothing. The AI's digest and the record keep them as they are."""
    return str(rule['why']).replace(' (verify.py checks it separately)', '')


def once_note(*results):
    """Beside a total of places: said only when a fault of the whole PDF or of a font is in one of the totals."""
    return (
        'A fault of the whole PDF or of a font counts once.'
        if any(ONE_EACH.match(r['id']) for v in results if ran(v) for r in v['rules'] if r.get('scope') == 'wcag')
        else ''
    )


def given(record):
    """Where the faults of the result before are, in words: a book that intake tagged has the pipeline's own tags there, not the original's."""
    r = record or {}
    f = str(((r.get('document') or {}).get('pipeline_input') or {}).get('file') or '')
    if '_intake' in f:
        return "there before the AI's decisions"
    # most edited PDFs have no copy in _handedit/ of their own, so no pipeline_input: the record of the edit, or the input's role, says it
    return (
        'in the edited PDF'
        if '_handedit' in f
        or r.get('hand_edit')
        or ((r.get('verify') or {}).get('input') or {}).get('role') == 'handedit'
        else 'in the original'
    )


def in_original(rule, before, where='in the original'):
    """How many of a rule's faults the pipeline found and how many it made, in words. before: the rules by id; where: given().
    Tags move, but pages don't: a page that fails now and passed before is named, when the pages of every fault of before are known."""
    if rule['id'] in NO_LANGUAGE:
        return 'the PDF names no main language'  # no fault of the pipeline's: bookmarks or spoken text it adds only make the gap count
    x = before.get(rule['id']) or {}
    b, a = x.get('failed') or 0, rule['failed']
    if not b:
        return 'made by the pipeline'
    ps = (
        [p for p in dict.fromkeys(rule.get('pages') or []) if isinstance(p, int) and p not in x['pages']]
        if x.get('pages') and b <= (x.get('shown') or 0)
        else []
    )
    on = f'PDF {", ".join(map(str, ps[:5]))}' + (
        f' and {len(ps) - 5} more page{"" if len(ps) == 6 else "s"}' if len(ps) > 5 else ''
    )
    return (
        (f'{b:,} already {where}' + (f', none of them on {on}' if ps else ''))
        if b < a
        else f'already {where}' + (f', but not on {on}' if ps else '')
    )
