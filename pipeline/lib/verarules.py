"""verarules.py: which rules of the pinned veraPDF profile really ran, and when two results can be compared.

The profile (verapdf/WCAG-2-2-Machine.xml) has 107 rules. A rule names the kind of object it checks, and veraPDF makes no
check for a name it doesn't know, but counts the rule as passed. 39 of the rules named such objects ("SA…").
On 2026-12-24 (#227) 28 of them, ADDED, were given the names veraPDF knows, as in its own PDF/UA-1 profile. The other 11
have no counterpart, so they still make no check. vera.py writes them into each result as `rules_not_run`; a result
without that key was made with the earlier profile, where all 39 didn't run.

Standard library only: the app, the report and vera.py read it.
"""
TOTAL = 107
# tables, lists, contents and headings built from the wrong tags
ADDED = frozenset([f'7.2-{n}' for n in (*range(3, 15), 16, *range(17, 21), 26, 27, 28, *range(36, 41))] + ['7.4.4-1', '7.4.4-2', '7.4.4-3'])
CANT_RUN = ('1.3.1-1', '1.3.1-2', '1.4.3-1', '1.4.4-1', '1.4.10-1', '2.4.9-1', '4.1.2-16', '4.1.2-17', '4.1.2-18', '4.1.2-19', '4.1.2-29')
CONTRAST = '1.4.3-1'

def ran(v): return isinstance(v, dict) and 'not_run' not in v and v.get('rules') is not None

def comparable(before, after):
    """Both results exist and were made with the same profile. A fault found by one profile only says nothing about the PDF."""
    return ran(before) and ran(after) and before.get('profile_sha256') == after.get('profile_sha256')

def why_not(before, after):
    """Why the two aren't compared, in plain words, or None when they are."""
    if comparable(before, after): return None
    if ran(before) and ran(after): return 'the original was checked with a different set of rules and could not be checked again'
    return 'veraPDF did not run on both files'

def not_run(v):
    """The profile's rules that made no check in this result."""
    if not ran(v): return []
    ids = v.get('rules_not_run')
    return list(ids) if ids is not None else sorted([*CANT_RUN, *ADDED], key=lambda r: [int(x) for x in r.replace('-', '.').split('.')])

def not_checked(v, contrast=False):
    """The line shown beside a result: how many rules it says nothing about. contrast: this version has its own contrast check."""
    ids = not_run(v)
    if not ids: return None
    s = f'{len(ids)} of the {TOTAL} rules were not checked, because veraPDF could not run them.'
    return s + ((' Low contrast is one of them and has its own check.' if contrast else ' Low contrast is one of them.') if CONTRAST in ids else '')

def batch_note(counts):
    """The same for a batch, one line under its table. counts: each finished book's number of rules that made no check (None or 0: nothing to say)."""
    ns = sorted({n for n in counts if n})
    if not ns: return None
    return (f'{ns[0]} of the {TOTAL} rules were not checked in any book' if len(ns) == 1 else f'Between {ns[0]} and {ns[-1]} of the {TOTAL} rules were not checked, depending on the book') + \
        ', because veraPDF could not run them.'

def in_original(rule, before):
    """How many of a rule's failed checks the original already had, in words. before: the original's rules by id."""
    b, a = (before.get(rule['id']) or {}).get('failed') or 0, rule['failed']
    return 'none in the original' if not b else 'already in the original' if b >= a else f'{b:,} in the original'
