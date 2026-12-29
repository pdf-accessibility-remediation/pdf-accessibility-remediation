"""review/choices.py: what a person's choice on a card means: its status, the group button it came from, who made it and in which session.

_status(it, d)            approved, changed, rejected, seen or accepted_unreviewed, as the record counts it
group_ok(it, d)           whether a row qualifies for the group button its approval came from
still_earlier(...)        the choices a reopened review still holds as an earlier session made them
carried_start(items)      the approval of an earlier version of the PDF that still holds
"""

from collections.abc import Collection
from typing import Any

from lib import autoclear, c2groups
from review.basics import LANG_KIND


def alt_quote_choice(it: dict, d: dict | None) -> str | None:
    """#227: 'kept' for a choice made with "Keep this text as my choice" (the AI's own words, on a card that offers it), 'approved' for
    the AI's quoting alt text approved on its own card, else None. A group approval, or no decision, is neither."""
    d = d or {}
    q = (it.get('context') or {}).get('quote') if it.get('key') == 'alt' else None
    if not q or d.get('bulk'):
        return None
    if d.get('status') == 'changed' and d.get('kept') is True and d.get('value') == it['ai']:
        return 'kept' if q.get('keep') is True else None
    return 'approved' if q.get('kind') == 'check' and _status(it, d) == 'approved' else None


def still_earlier(session: dict | None, decisions: dict[str, dict]) -> dict[str, dict]:
    """#227: {card id: {by, session, on}} of the choices a reopened review still holds as an earlier session made them, a note added since or not
    (sessions.finish_session's test), so a choice that is only carried on keeps the name of the person who made it ('' when that session's
    record can't be read), the session and its date. session: the page's session block."""
    s = session or {}
    start = s.get('start') or {}
    out = {}
    for k, v in (s.get('set_in') or {}).items():
        if k not in start or not same_choice(start[k], decisions.get(k) or {}, note=False):
            continue
        sid = str(start[k].get('by_in') or v)
        out[k] = {
            'by': press_name(start[k]) or (s.get('set_by') or {}).get(sid) or '',
            'session': sid,
            'on': (s.get('set_on') or {}).get(sid) or '',
        }
    return out


def press_name(d: dict | None) -> str:
    """The name stored with the press of a choice on an alt text's card (#227, `by`), '' without one."""
    by = (d or {}).get('by')
    return by.strip() if isinstance(by, str) else ''


QUOTE_SHOWN = '2026-12-20'  # #227: from this day the card of an alt text names the words it copies


def quote_seen(was: dict | None) -> bool:
    """Whether an approval was made with the copied words named on its card: not one of an earlier session (was: still_earlier()'s entry) from
    before that day, or whose date can't be read. Such an alt text stays one to check."""
    return not was or was['on'][:10] >= QUOTE_SHOWN


def quotes_unseen(items: list[dict], session: dict | None) -> list[str]:
    """The ids of the cards whose approval, carried on from an earlier session, counts for nothing yet (quote_seen()), for a line on the card."""
    start = (session or {}).get('start') or {}
    was = still_earlier(session, start)
    return [
        it['id']
        for it in items
        if it['id'] in was and alt_quote_choice(it, start[it['id']]) == 'approved' and not quote_seen(was[it['id']])
    ]


MISSING = object()


def same_choice(a: dict, b: dict, note: bool = True) -> bool:
    """The same choice: status, value, note (unless left out), a word form's ticked places, whether the AI's text was kept, which figures stay, and who made it in which session
    (the review page's sameChoice). A new press without a name is not the press of someone who can't be named, so a missing name differs from an empty one."""
    return all(
        a.get(x) == b.get(x)
        for x in ('status', 'value', 'places', 'kept', 'stay', CARRIED) + (('note',) if note else ())
    ) and all(a.get(x, MISSING) == b.get(x, MISSING) for x in ('by', 'by_in'))


CARRIED = 'carried'  # on a choice: the approval of an earlier run that still holds (approved_before())


def approved_before(it: dict) -> dict | None:
    """{title, reviewer, date, session, run} when this is the title card of a PDF edited by hand and lib/carryover.py title_part() proved that the title a
    person approved for the earlier version is still the only one in the file (run.json carry.title); else None. Read from the run's own record, never
    from what a page sends."""
    b = (it.get('context') or {}).get('approved_before') if it.get('id') == 'document.title' else None
    return (
        b if isinstance(b, dict) and b.get('title') == it.get('ai') and str(b.get('reviewer') or '').strip() else None
    )


def is_carried(it: dict, d: dict | None) -> bool:
    return (
        bool(approved_before(it))
        and (d or {}).get(CARRIED) is True
        and d.get('status') == 'approved'
        and d.get('value') in (None, it.get('ai'))
    )


def carried_start(items: list[dict]) -> dict[str, dict]:
    """The choices a first review of such a PDF starts with: the approval that is still good."""
    return {it['id']: {'status': 'approved', CARRIED: True} for it in items if approved_before(it)}


def carried_verified(decisions: dict[str, dict], items: list[dict]) -> dict[str, dict]:
    """A page's choices, where the mark of a carried approval counts only on the card it was proved for."""
    by = {it['id']: it for it in items if approved_before(it)}
    return {
        k: {x: v for x, v in d.items() if x != CARRIED}
        if isinstance(d, dict) and CARRIED in d and not (k in by and is_carried(by[k], d))
        else d
        for k, d in decisions.items()
    }


def carried_approvals(items: list[dict] | None, decisions: dict[str, dict] | None) -> list[dict]:
    """For review.json: the approvals kept from the earlier version, with the name and the day of the person who gave them."""
    return [
        {'id': it['id'], 'label': it.get('label'), **approved_before(it)}
        for it in items or []
        if is_carried(it, (decisions or {}).get(it['id']))
    ]


# ---- #124: group approval. Three buttons per language fold: "Approve all on this page" (`bulk`: one language, high confidence,
#      not Han characters alone, not a publisher's tag, not tagged differently in different places), "Approve
#      forms with matching readings" (`reading_bulk`: rows the AI decided whose printed reading agrees) and, #132
#      (reading-rule follow-up), "Approve forms decided by their printed reading" (`rule_bulk`: rows the reading rule decided,
#      with no AI answer behind them). The page marks each decision it makes with its button (`bulk`: one of GROUP_BUTTONS;
#      true in a draft saved before #124 is 'all_shown'); the server counts it only when the row qualifies for that button,
#      so no group approval reaches a row the rules leave out, and any other value is refused (review 02, L4).
#      #227: 'code_conflict' decides a group whose code its explanations contradict (langtag.code_conflicts): the language
#      they name ("changed" to it), or the AI's code kept ("approved"). The only group button that can change a language.
#      #227 (291): 'pidgin' (`pidgin_bulk`) approves the words of the optional fold that the AI's explanation plainly calls Pidgin.
GROUP_BUTTONS = ('all_shown', 'readings', 'printed_reading')
# each button's row flag; a press in "Suggested Groups" (c2groups.MARK) is checked by the server as it is made
GROUP_KEYS = {
    'all_shown': 'bulk',
    'readings': 'reading_bulk',
    'printed_reading': 'rule_bulk',
    'code_conflict': 'code_conflict',
    'pidgin': 'pidgin_bulk',
    'publisher_tag': 'publisher_tag',
}


def group_button(d: dict | None) -> Any:
    """The group-approval button a decision came from: one of GROUP_BUTTONS, 'all_shown' for true (a draft saved before
    #124), the value as given for anything else (group_ok refuses it), or None (a single decision)."""
    b = (d or {}).get('bulk')
    if b is True:
        return 'all_shown'
    return b if b else None


def group_ok(it: dict, d: dict | None) -> bool:
    """True when the decision is not a group approval, or the row qualifies for the button it came from (each button
    mapped to its own row flag, review 02 L4; an unknown button qualifies nothing). #227 (291): a suggested tag is approved
    only by name, so an approval that doesn't say which language counts for nothing."""
    sug = (it.get('context') or {}).get('suggest')
    if sug and (d or {}).get('status') == 'approved' and d.get('value') != sug:
        return False
    b = group_button(d)
    if b is None:
        return True
    if b == c2groups.MARK:
        # the server keeps the mark only with its own record of the press (c2groups.verified_rows)
        return bool(d.get('press'))
    flag = (it.get('context') or {}).get(GROUP_KEYS.get(b))
    if d.get('status') == 'changed' and (b != 'code_conflict' or not flag or d.get('value') != flag['says']):
        return False  # #227
    return b in GROUP_KEYS and bool(flag)


def group_evidence(f: dict, button: str) -> str:
    """What a group approval rested on, as recorded on its form (#124): the reading printed beside the characters, or the
    AI's answer at high confidence."""
    if button in ('readings', 'printed_reading'):
        rd = f.get('reading') or {}
        if not rd.get('text') and button == 'printed_reading':
            return str(f.get('evidence') or 'the reading printed beside it')[:160]
        return f'the reading printed beside it: {rd.get("text") or ""}'.strip()[:160]
    if button == 'pidgin':
        return ("the AI's explanation" + (f': {f["evidence"]}' if f.get('evidence') else ''))[:160]
    return ('the AI at high confidence' + (f': {f["evidence"]}' if f.get('evidence') else ''))[:160]


def unreviewed(
    items: list[dict],
    decisions: dict[str, dict],
    dict_state: dict | None = None,
    ai_wo: dict | None = None,
    auto: Collection[str] = (),
) -> list[str]:
    """auto: the cards applied automatically (autoclear.current()), which nobody has to decide."""
    out = [
        it['id']
        for it in items
        if it['id'] not in auto
        and not (it.get('context') or {}).get('suggest')  # #227 (291): the optional fold holds nothing back
        and (
            not (decisions.get(it['id']) or {}).get('status')
            # #124: a group approval it doesn't qualify for
            or (it.get('kind') == LANG_KIND and not group_ok(it, decisions.get(it['id'])))
        )
    ]
    dr = ((ai_wo or {}).get('language_parts') or {}).get('dictionary_rule') if isinstance(ai_wo, dict) else None
    if isinstance(dr, dict):
        ds = dict_state if isinstance(dict_state, dict) else {}
        if not (ds.get('confirmed') or ds.get('declined')):
            out.append('dictionary_rule')
    return out


def _status(it, d, auto=()):
    """auto: the cards applied automatically: a status of their own, never an approval and never "accepted without review"."""
    if it.get('id') in auto and not (d or {}).get('status'):
        return autoclear.COUNT
    st = (d or {}).get('status') or 'accepted_unreviewed'
    if it.get('kind') == LANG_KIND and not group_ok(it, d):
        return 'accepted_unreviewed'  # #124: a group approval the row doesn't qualify for
    if st == 'changed' and it.get('key') == 'alt' and d.get('kept') is True:
        return 'changed'  # #227: "Keep this text as my choice"
    if st == 'changed' and (d.get('value') == it['ai'] or not it['edit']):
        return 'approved'  # "changed" to the AI's own value
    return st
