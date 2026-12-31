"""One boundary for saved AI steps (checklist 9.2, 9.3, 11.5).

A record seals the decisions before cleanup. An exported reply's metadata binds
the exact files regenerated from it. Only data crosses this boundary, never
permission to call, approvals or release state.

REPLAY_MODE=exact (the default)  everything the AI was shown must be unchanged, and every decision used then is used now.
REPLAY_MODE=compare              for changed code: the same original and intake, but today's audit may differ. A saved
    answer is used only where it still fits; each changed input, answer left unused and item without an answer is listed.

Both refuse another book, another intake and altered replies, and neither can send an AI request. What happened is kept
in the run folder (PLAN) and in record.json `replay`. A reply saved before seals existed, or written by hand, is used as
before, and the record says that what its AI was shown can't be compared.
"""

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sys
from typing import Any

from lib import aistatus, blankpics, digestfit, figpasses, ocrwords, origin, replayevidence as ev, replies, resumepass

FORMAT = 'saved-steps/1'
PLAN = 'replay_plan.json'
MODES = ('exact', 'compare')
OPTIONS = (
    'LANG_GROW',
    'LANG_GROUP',
    'LANG_FILTER',
    'LANG_READING_RULE',
    'DICT_SCOPE',
    'DICT_LANG',
    'DICT_BRACKETS_AI',
    'LANGUAGE_MAX_FORMS',
)
USE_COMPARE = 'to compare changed code on purpose, use REPLAY_MODE=compare'
UNUSED = ('skipped', 'unmatched')
ROOT = Path(__file__).resolve().parents[2]
FILE_FIELDS = ('response_from', 'from', 'prompt_file', 'figure_prompt_file')  # where a saved reply names a file
LOCAL_PATH = re.compile(r'/tmp/|/Users/|(?<![\w.%-])/(?:private|home|var/folders)/|\b[A-Za-z]:\\+Users\\')


def check(ok, why):
    if not ok:
        raise ValueError('saved replies: ' + why)


def read(path):
    def unique(items):
        result = dict(items)
        check(len(result) == len(items), 'duplicate JSON field')
        return result

    data = Path(path).read_bytes()
    try:
        return json.loads(data, object_pairs_hook=unique)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError(f'{path} is damaged: it is cut short or is not JSON') from None


def saved_record(path):
    """An earlier run's record.json, or a plain refusal when the file can't be what that run wrote."""
    rec = read(path)
    check(
        isinstance(rec, dict) and isinstance(rec.get('run'), dict), f'{path} is damaged: it is not the record of a run'
    )
    return rec


def reason(exc):
    """An error in words: a missing field is named as one."""
    return f'the saved files are incomplete: "{exc.args[0]}" is missing' if isinstance(exc, KeyError) else str(exc)


def write(path, data):
    resumepass.write_atomic(str(path), json.dumps(data, ensure_ascii=False, indent=1))


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def mode():
    value = os.environ.get('REPLAY_MODE') or 'exact'
    check(value in MODES, f'REPLAY_MODE is exact or compare, not "{value}"')
    return value


def scope(row):
    """Which words of its page a Hawaiian reading may change (#227): the whole page, or its passages. A passage is its own OCR words and the
    words around it, the evidence that finds it again (lib/pagereads.locate). None: the row names passages, but not in a form that can be used."""
    if 'passages' not in row:
        return {'whole': True}
    parts = row['passages']
    good = (
        isinstance(parts, list)
        and parts
        and all(
            isinstance(p, dict)
            and all(isinstance(p.get(k), str) for k in ('text', 'before', 'after'))
            and p['text'].strip()
            for p in parts
        )
    )
    return {'passages': [{k: p[k] for k in ('text', 'before', 'after')} for p in parts]} if good else None


def mark(scope_):
    """A scope as the seal holds it, without the book's words: 'whole', one hash for each passage, or None."""
    return None if scope_ is None else [ev.short(p) for p in scope_['passages']] if 'passages' in scope_ else 'whole'


def part(m):
    return (
        "a part that isn't recorded"
        if not m
        else 'the whole page'
        if m == 'whole'
        else f'{len(m)} passage' + 's' * (len(m) > 1)
    )


def pages_listed(audit):
    path = Path(audit) / 'page_reads.json'
    return path, read(path) if path.exists() else {}


def scopes(audit):
    """{page: scope} of today's Hawaiian pages."""
    return {str(p['page']): scope(p) for p in pages_listed(audit)[1].get('pages', []) if p.get('kind', 'haw') == 'haw'}


def selection(audit):
    path, listing = pages_listed(audit)
    return {
        'mode': 'all' if 'PAGE_READS=all' in listing.get('rule', '') else 'normal',
        'targets': [
            [p['page'], p.get('kind', 'haw'), *((sha(image), ev.pixels(image)) if image.is_file() else (None, None))]
            for p in listing.get('pages', [])
            for image in [path.parent / str(p.get('image'))]
        ],
        'scopes': {p: mark(s) for p, s in scopes(audit).items()},
    }


def unscoped(selected):
    """The selection as seals held it before scopes were recorded."""
    return {k: selected.get(k) for k in ('mode', 'targets')}


def checked_targets(targets: Any) -> list[Any]:
    """The pages chosen for reading, each [page, kind, hash of the file, hash of the pixels]. The last may be left out; no other form passes."""
    check(
        isinstance(targets, (list, tuple)) and all(isinstance(t, (list, tuple)) and len(t) in (3, 4) for t in targets),
        'damaged metadata: a page chosen for reading is not recorded in full',
    )
    return list(targets)


def pixels_count(info: dict[str, Any]) -> bool:
    """May the pictures of this seal be compared by their pixels? An older seal's pixel hashes left out a transparent color and the
    palette, and nothing in it says whether a picture had one. It is compared by the bytes of the files, which leave nothing out."""
    return info.get('pixel_version') == ev.PIXEL_VERSION


def same_picture(was: list[Any], now: list[Any], by_pixels: bool = False) -> bool:
    """Do two targets hold the same picture? by_pixels (pixels_count): the pixels decide, since another computer writes the same picture
    in other bytes. Without it, or when one of them has no pixels on record, the file's own hash decides. Two missing pictures are never
    the same: nothing shows what they were."""
    then_pixels, now_pixels = [target[3] if by_pixels and len(target) > 3 else None for target in (was, now)]
    if then_pixels and now_pixels:
        return then_pixels == now_pixels
    return bool(was[2]) and was[2] == now[2]


def same_targets(was: list[Any], now: list[Any], by_pixels: bool = False) -> bool:
    """Are the same pages chosen, in the same order, for the same kind of text and with the same pictures?"""
    was, now = checked_targets(was), checked_targets(now)
    return len(was) == len(now) and all(
        list(a[:2]) == list(b[:2]) and same_picture(a, b, by_pixels) for a, b in zip(was, now)
    )


def part_now(then, now):
    return part(now) if part(then) != part(now) else 'other words of the page'


def moved(then, now):
    """One sentence for each page whose reading is asked for another part of it now. then None: an older seal, nothing to compare."""
    return [
        f'PDF {p}: the reading was for {part(then[p])} and is now for {part_now(then[p], now[p])}'
        for p in now
        if then is not None and p in then and then[p] != now[p]
    ]


def ai_order(rec):
    if rec.get('review') or rec.get('workorder_ai') is not None:
        return rec.get('workorder_ai') or {}
    return rec.get('workorder') or {}


def evidence(rec):
    return fingerprint(
        [
            rec.get('raw_reply'),
            rec.get('raw_reply_passes'),
            ai_order(rec).get('page_readings'),
            rec.get('page_reads'),
            rec.get('language_run'),
            rec.get('ai_outcome'),
            rec.get('validation_dropped'),
        ]
    )


def identity(rec):
    doc = rec.get('document') or {}
    return {
        'source': doc.get('sha256'),
        'input': (rec['run'].get('source') or {}).get('sha256')
        or (doc.get('pipeline_input') or {}).get('sha256')
        or doc.get('sha256'),
    }


def configuration():
    return {
        'options': {k: os.environ.get(k, '') for k in OPTIONS},
        'language_mode': os.environ.get('LANG_TAGS', 'on'),
        'page_mode': os.environ.get('PAGE_READS', '1'),
    }


def dropped_items(items):
    return sorted({ev.short([x.get('where'), x.get('item')]) for x in items or []})


def seal(rec, audit, plan=None):
    """What the decisions were made on. A replay passes on the first run's seal: its own audit is never claimed as
    evidence the AI saw, so a chain of replays is always judged against the original request."""
    body = (plan or {}).get('sealed')
    if plan and not body:
        body = {'legacy': True, 'unbound': plan['lineage'], **(rec['run'].get('decision_settings') or configuration())}
    return {
        **(
            body
            or {
                'pixel_version': ev.PIXEL_VERSION,
                'selection': selection(audit),
                'audit': ev.audit(audit),
                'figure_contexts': (rec['run'].get('figure_passes') or {}).get('contexts') or {},
                'dropped': dropped_items(rec.get('validation_dropped')),
                **(rec['run'].get('decision_settings') or configuration()),
            }
        ),
        **identity(rec),
        'schema': FORMAT,
        'evidence': evidence(rec),
    }


def stop(run, audit, source, src):
    """Freeze the AI side at a review stop. A reviewer may edit the separate final order."""
    path = Path(run) / 'run.json'
    data = read(path)
    data['decision_settings'] = {
        **configuration(),  # the AI's own refused items, before a reviewer's order is checked
        'dropped': dropped_items(ev.load(Path(run) / 'validation.json').get('dropped')),
    }
    if data.get('response_from') and not data.get('own_reply'):
        data['saved_stop'] = snapshot(run, audit, source, src)
    write(path, data)


def snapshot(run, audit, source, src, older=False):
    """older: as a stop was fingerprinted before scopes were recorded."""
    return fingerprint(
        [
            sha(source),
            sha(src),
            unscoped(selection(audit)) if older else selection(audit),
            ev.audit(audit),
            [
                sha(p) if p.is_file() else None
                for name in (
                    'workorder.ai.json',
                    'page_reads_run.json',
                    'language_run.json',
                    'response.json',
                    'passes.json',
                    'ai_outcome.json',
                    PLAN,
                )
                for p in [Path(run) / name]
            ],
        ]
    )


def resume(run, audit, source, src):
    path = Path(run) / 'run.json'
    data = read(path) if path.exists() else {}
    if 'saved_stop' in data:
        check(
            data['saved_stop'] in (snapshot(run, audit, source, src), snapshot(run, audit, source, src, older=True)),
            'saved AI evidence changed since review stop',
        )
    if data.get('decision_settings'):
        print(data['decision_settings']['language_mode'])


# ---------------------------------------------------------------- the plan: what each saved answer is used for
def plan(run):
    path = Path(run) / PLAN
    return read(path) if path.exists() else {}


def comparing(p):
    return p.get('mode') == 'compare'


def update(run, **parts):
    data = plan(run)
    data.update(parts)
    write(Path(run) / PLAN, data)


def scope_unit(row, then, now):
    """A reading whose picture and kind still fit: for which words of the page may it be used? then: the seal's scope of this page, or
    False when the seal holds none (an older one); now: today's. `scope` in the result is the only part restore_pages may use."""
    mine = scope(row)
    if now is None:
        return {'status': 'skipped', 'why': "today's passages of the page are damaged"}
    if then is None or mine is None or (then and then != mark(mine)):
        return {'status': 'skipped', 'why': 'the record of which part of the page was read is missing or damaged'}
    if mine == now:
        return (
            {'status': 'same', 'scope': now}
            if then
            else {'status': 'unbound', 'scope': now, 'why': 'which part of the page it was used for is not on record'}
        )
    if not then and 'passages' in mine:  # nothing proves what it was read for: never wider, never elsewhere
        return {'status': 'skipped', 'why': 'it was for other passages, and what they were is not on record'}
    return {
        'status': 'rescoped',
        'scope': now,
        'why': f'for {part(mark(mine))} then, {part_now(mark(mine), mark(now))} now',
    }


def page_units(
    rows: dict[int, dict[str, Any]],
    saved: list[Any] | None,
    today: list[Any],
    then: dict[str, Any] | None = None,
    now_for: dict[str, Any] | None = None,
    by_pixels: bool = False,
) -> dict[str, dict[str, Any]]:
    """One reading stands for one page picture of one kind. `saved`: the seal's targets, or None for an older reply.
    then: {page: mark} in the seal (None: an older one); now_for: {page: scope} today; by_pixels: pixels_count() of the seal."""
    old = {t[0]: t for t in checked_targets(saved or [])}
    new = {t[0]: t for t in checked_targets(today)}
    units = {}
    for page, row in rows.items():
        now, was = new.get(page), old.get(page)
        digest = row.get('image_sha256') or ''
        if now is None:
            unit = {'status': 'unmatched', 'why': 'the page is no longer selected for reading'}
        elif now[1] != row.get('kind', 'haw'):
            unit = {'status': 'skipped', 'why': 'the page is now read for another kind of text'}
        elif same_picture(was, now, by_pixels) if was else (digest and (now[2] or '').startswith(digest)):
            unit = (
                {'status': 'same'}
                if now[1] == 'cjk'
                else scope_unit(row, False if then is None else then.get(str(page)), (now_for or {}).get(str(page)))
            )
        elif (
            not was and not digest
        ):  # nothing shows which picture was read; a page that failed has no reading to hold back
            unit = {
                'status': 'skipped' if row.get('finish') == 'stop' else 'unbound',
                'why': 'the reading does not name its page picture',
            }
        else:
            unit = {'status': 'skipped', 'why': 'the page picture changed'}
        units[str(page)] = unit
    for page in new:
        if page not in rows:
            units[str(page)] = (
                {'status': 'same', 'why': 'had no reading then'}
                if page in old
                else {'status': 'uncovered', 'why': 'not read by the AI when its answers were saved'}
            )
    return units


def verify(reply: str, src: str | Path, audit: str | Path, run: str | Path) -> None:
    if reply and os.path.realpath(reply) == os.path.realpath(Path(run) / 'response.json'):
        return  # this run's own recovery
    info, how = bundle(reply), mode()
    sealed = bool(info) and not info.get('legacy')
    if info:
        check(sha(src) == info['input'], 'wrong pipeline input')
        check(not sealed or 'audit' in info, 'sealed by an earlier test version: export it again from its record')
    today, changes, pictures = selection(audit), {}, {}
    then = info['selection'].get('scopes') if sealed else None
    by_pixels = sealed and pixels_count(info)
    if sealed:
        now = ev.audit(audit)
        changes = ev.diff(info['audit'], now, by_pixels)
        if info['selection'].get('mode') != today['mode'] or not same_targets(
            info['selection'].get('targets'), today['targets'], by_pixels
        ):
            changes['page selection'] = {'changed': ['all']}
        pictures = ev.images(info['audit'], now, by_pixels)
        parts = moved(then, today['scopes'])
        check(
            how == 'compare' or not (changes or parts),
            'what the AI was shown has changed ('
            + '; '.join([*([ev.brief(changes)] if changes else []), *parts])
            + f'); {USE_COMPARE}',
        )
    units = {}
    if os.environ.get('PAGES_REPLY'):
        pages = read(os.environ['PAGES_REPLY'])
        check(pages.get('input_sha256', sha(src)) == sha(src), 'wrong page input')
        loose = how == 'compare' and not sealed
        validate_pages(pages, info['selection'] if sealed else None if loose else today, bool(info))
        units = page_units(
            page_map(pages['pages']),
            info['selection']['targets'] if sealed else None,
            today['targets'],
            then,
            scopes(audit),
            by_pixels,
        )
        for page, unit in units.items():  # an older reply has no seal to compare: its own rows say what they were for
            check(
                how == 'compare' or unit['status'] in ('same', 'unbound', 'uncovered'),
                f'PDF {page}: {unit.get("why")}; {USE_COMPARE}',
            )
    elif how == 'compare' and sealed:
        units = page_units({}, info['selection']['targets'], today['targets'])
    if os.environ.get('LANG_REPLY'):
        lang = read(os.environ['LANG_REPLY'])
        validate_language(lang)
        check(lang.get('input_sha256', sha(src)) == sha(src), 'wrong language input')
    if reply:
        write(
            Path(run) / PLAN,
            {
                'schema': 'replay-plan/1',
                'mode': how,
                'lineage': 'sealed' if sealed else 'legacy' if info else 'manual',
                'changes': changes,
                'images': {k: v for k, v in pictures.items() if v['status'] != 'same'},
                'pages': units,
                **(
                    {
                        'sealed': {
                            k: v
                            for k, v in info.items()
                            if k not in ('baseline', 'files', 'reply', 'outcomes', 'evidence')
                        }
                    }
                    if sealed
                    else {}
                ),
            },
        )


def unused_images(p, groups):
    """{image key: why} of the pictures a saved answer can't be used for, in these groups."""
    return {k: v['why'] for k, v in (p.get('images') or {}).items() if v['group'] in groups and v['status'] != 'same'}


def decided(run, dropped, contexts, figures):
    """After decide.py checked the saved work order again. contexts: {figure: hash} now; figures: {figure: why} left out."""
    p = plan(run)
    if not p:
        return
    old = p.get('sealed') or {}
    unit = {
        'status': 'same'
        if not p['changes'] and p['lineage'] == 'sealed'
        else 'frozen'
        if p['lineage'] == 'sealed'
        else 'unbound'
    }
    if 'dropped' in old:
        now = {ev.short([x.get('where'), x.get('item')]): x for x in dropped}
        lost = [x for k, x in now.items() if k not in old['dropped']]
        more = [k for k in old['dropped'] if k not in now]
        unit.update(
            not_used=[{'where': x.get('where'), 'target': target(x.get('item')), 'why': x.get('why')} for x in lost],
            accepted_again=len(more),
        )
        check(
            comparing(p) or not (lost or more),
            f'{len(lost)} saved decisions would be refused now and {len(more)} refused then would be used; {USE_COMPARE}',
        )
    was = old.get('figure_contexts') or {}
    changed = sorted(k for k, v in contexts.items() if k in was and was[k] != v and k not in figures)
    check(comparing(p) or not changed, f'the text sent with {len(changed)} figures has changed; {USE_COMPARE}')
    update(
        run,
        workorder=unit,
        figures={
            **{k: {'status': 'skipped', 'why': v} for k, v in figures.items()},
            **{k: {'status': 'frozen', 'why': 'the text sent with the picture changed'} for k in changed},
        },
    )


def target(item):
    if isinstance(item, dict):
        return next(
            (str(item[k]) for k in ('obj', 'page', 'id', 'pattern', 'style') if item.get(k) is not None), 'one decision'
        )
    return str(item)[:40]


def languages(run, bindings, old, used, held=0):
    """After name_languages.py matched the saved answers. bindings, old: {form key: [places, request]} of every form asked,
    now and then (old None: not recorded); used: the keys with a saved answer. Returns {key: why} of the answers left out:
    the word form stands at other places now, so its answer was for other text."""
    p = plan(run)
    if not p:
        return {}
    units, skip = {}, {}
    for key in bindings:
        if old is None:
            if key in used:
                units[key] = {'status': 'unbound'}
        elif key not in old:
            units[key] = {'status': 'uncovered', 'why': 'not asked when the answers were saved'}
        elif key in used and bindings[key][0] != old[key][0]:
            skip[key] = 'the word form stands at other places now'
            units[key] = {'status': 'skipped', 'why': skip[key]}
        elif key in used and bindings[key] != old[key]:
            units[key] = {'status': 'frozen', 'why': 'the text around it changed'}
    for key in old or {}:
        if key not in bindings:
            units[key] = {'status': 'unmatched', 'why': 'no longer asked'}
    bad = {k: v for k, v in units.items() if v['status'] != 'unbound'}
    if p['lineage'] == 'sealed' and not comparing(p):
        check(not bad, f'{len(bad)} word forms are not asked the same way now; {USE_COMPARE}')
    if not comparing(p):
        skip = {}
    update(
        run,
        language={
            'asked': len(bindings),
            'used': len(used) - len(skip),
            'held_back': held,
            'unbound': sum(v['status'] == 'unbound' for v in units.values()),
            'forms': bad,
        },
    )
    return skip


def counts(p):
    """{what: {status: how many}} of everything that isn't the same as when the AI answered."""
    out = {}
    for name, units in (
        ('figures', {**(p.get('images') or {}), **(p.get('figures') or {})}),
        ('pages', p.get('pages') or {}),
        ('word forms', (p.get('language') or {}).get('forms') or {}),
    ):
        row = {}
        for unit in units.values():
            if unit['status'] != 'same':
                row[unit['status']] = row.get(unit['status'], 0) + 1
        if row:
            out[name] = row
    lost = len((p.get('workorder') or {}).get('not_used') or [])
    if lost:
        out['decisions'] = {'skipped': lost}
    return out


def complete(p):
    """Was every saved answer used, and did every item have one?"""
    return all(s in ('frozen', 'unbound', 'rescoped') for row in counts(p).values() for s in row)


def words(p):
    """The comparison in one sentence each, for the terminal and review.md; none for an exact replay."""
    if not comparing(p):
        return []
    names = {
        'skipped': 'left out (the saved answer does not fit)',
        'unmatched': 'answers left unused',
        'uncovered': 'without a saved answer',
        'frozen': "decided from other text than today's",
        'unbound': 'used without a record of what the AI was shown',
        'rescoped': "used for today's part of the page only",
    }
    out = ['Comparison of changed code, not an exact replay: saved AI answers were used where they still fit.']
    if p['lineage'] != 'sealed':
        out.append(
            "These answers were saved without a record of what the AI was shown, so changes in it can't be listed."
        )
    elif not p['changes'] and not counts(p):
        out.append('Nothing the AI was shown has changed.')
    if p['changes']:
        out.append(f'Changed since the AI answered: {ev.brief(p["changes"])}.')
    for what, row in counts(p).items():
        out.append(f'{what.capitalize()}: ' + ', '.join(f'{n} {names[s]}' for s, n in row.items()) + '.')
    other = [f'PDF {k} ({v["why"]})' for k, v in (p.get('pages') or {}).items() if v['status'] == 'rescoped']
    if other:
        out.append(f'Readings used for another part of their page than when they were saved: {", ".join(other)}.')
    return out


def outcomes(reply, run):
    """Restore failures, never authority for a retry, even when no response arrived."""
    original = bundle(reply).get('outcomes', {})
    current = aistatus.outcomes(run) or {'schema': aistatus.SCHEMA}
    for step in aistatus.STEPS:
        old = original.get(step) or {}
        if old.get('why') not in (None, 'saved', 'done', 'not_run'):
            current[step] = old
    current['replayed'] = True
    write(Path(run) / aistatus.NAME, current)
    p = plan(run)
    if p:
        update(run, complete=complete(p))
        for line in words(p):
            print('  ' + line)


# ---------------------------------------------------------------- saving and checking a bundle
def intake_to_copy(src: str | Path, dest: str | Path) -> dict[str, Any] | None:
    """The intake record that copy_intake() would write, or None when that run had no intake. Writes nothing: a ValueError when it doesn't fit."""
    src, dest = Path(src), Path(dest)
    if not (src / 'intake.json').exists():
        check(
            not (dest / 'intake.json').exists() and not (dest / 'intake.pdf').exists(),
            'unexpected intake in destination',
        )
        return None
    data = read(src / 'intake.json')
    data['review'] = {'ocr_text_approved': None}
    check(not (dest / 'intake.pdf').exists() or (src / 'intake.pdf').exists(), 'stale intake PDF')
    return data


def copy_intake(src, dest):
    """Keep the frozen input but never copy a reviewer's sign-off or corrections."""
    data = intake_to_copy(src, dest)
    if data is None:
        return
    src, dest = Path(src), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if (src / 'intake.pdf').exists():
        shutil.copyfile(src / 'intake.pdf', dest / 'intake.pdf')
    write(dest / 'intake.json', data)


def page_map(rows):
    out = {}
    for row in rows:
        p = row['page']
        check(type(p) is int and p > 0 and p not in out, 'invalid or duplicate page')
        check(row.get('kind', 'haw') in ('haw', 'cjk'), 'invalid page kind')
        out[p] = row
    return out


def saved_pages(rec):
    """report.py removes the text from the billing record. Rejoin by page, never position."""
    old = rec.get('page_reads')
    order = ai_order(rec)
    if rec.get('review') and not order:
        check(not (rec.get('workorder') or {}).get('page_readings'), 'reviewed pages lack original AI evidence')
    good = page_map(order.get('page_readings') or [])
    why = ((rec.get('ai_outcome') or {}).get('pages') or {}).get('why')
    if old is None and not good:
        check(why not in ('saved', 'done'), 'missing page step')
        return None
    rows = page_map(old['pages']) if old is not None else {p: dict(x, finish='stop') for p, x in good.items()}
    check(
        set(good) == {p for p, x in rows.items() if x.get('finish') == 'stop'}, 'page outcomes disagree with AI order'
    )
    for p, x in good.items():
        check(rows[p].get('kind', 'haw') == x.get('kind', 'haw'), 'page kind changed')
        check(isinstance(x.get('text'), str) and x['text'].strip(), 'empty successful reading')
        rows[p] = dict(rows[p], text=x['text'])
    for p, x in list(rows.items()):  # a comparison left it out: the first run's own reading goes on
        if x.get('finish') == 'not_used':
            rows[p] = {
                **{k: v for k, v in x.items() if k not in ('unused_text', 'error')},
                'finish': 'stop',
                'text': x['unused_text'],
            }
    for p, x in list(rows.items()):  # a comparison used it for another part of the page: the first run's part goes on
        if 'saved_scope' in x:
            rows[p] = {
                **{k: v for k, v in x.items() if k not in ('saved_scope', 'passages')},
                **{k: v for k, v in (x['saved_scope'] or {'passages': None}).items() if k == 'passages'},
            }
    read_ = sum(x.get('finish') == 'stop' for x in rows.values())
    selected = (rec.get('saved_steps') or {}).get('selection', {}).get('targets', [])
    partial = read_ < max(len(rows), len(selected))
    if partial:
        check(
            old and (len(rows) > read_ or old.get('partial') or why in aistatus.FAILED or old.get('in_flight')),
            'missing page without a recorded failure',
        )
    return {
        **(old or {'schema': 'pages-reply/1'}),
        'pages': list(rows.values()),
        **({'partial': True} if partial else {}),
    }


def paths(reply, baseline=False):
    return {
        'pages': reply.with_name('pages_reply.json') if baseline else Path(str(reply) + '.pages.json'),
        'language': reply.with_name('lang_reply.json') if baseline else Path(str(reply) + '.language.json'),
        'figures': Path(str(reply) + '.passes.json'),
    }


def validate_language(data):
    check(isinstance(data, dict) and isinstance(data.get('decisions'), dict), 'invalid language decisions')
    check(
        all(
            isinstance(x, dict) and 'lang' in x and isinstance(x['lang'], (str, type(None)))
            for x in data['decisions'].values()
        ),
        'malformed language answer',
    )
    check(all(isinstance(x, dict) for x in data.get('requests', [])), 'invalid language requests')


def portable(data: Any) -> Any:
    """A copy for the repository, in which no field names a file by its place on this computer: a file of the repository by its path in it,
    any other by its name alone. The field is never emptied, because it also says that the answers were reused. Nothing else changes."""
    if isinstance(data, list):
        return [portable(x) for x in data]
    if not isinstance(data, dict):
        return data
    return {k: portable_path(v) if k in FILE_FIELDS and isinstance(v, str) else portable(v) for k, v in data.items()}


def portable_path(path: str) -> str:
    if Path(path).is_absolute() and Path(os.path.realpath(path)).is_relative_to(ROOT):
        return Path(os.path.realpath(path)).relative_to(ROOT).as_posix()
    absolute = Path(path).is_absolute() or PureWindowsPath(path).is_absolute()
    return PureWindowsPath(path).name if absolute else path


def local_paths(folder: str | Path) -> list[str]:
    """'file:line: path' of each place on somebody's computer that the text files of this folder name."""
    found = []
    for path in sorted(Path(folder).rglob('*')):
        if path.suffix in ('.json', '.md', '.txt'):
            for number, text in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                found += [
                    f'{path.relative_to(folder)}:{number}: {text[m.start() :][:80]}' for m in LOCAL_PATH.finditer(text)
                ]
    return found


def export(rec, reply, baseline=False):
    """baseline: for tests/baseline/, which is committed, so no place on this computer goes in (portable). The record itself stays as it is."""
    reply = Path(reply)
    run = rec['run']
    check(bool(rec.get('raw_reply')), 'missing work order')
    info = rec.get('saved_steps')
    if info is not None:
        check(info['schema'] == FORMAT and info['evidence'] == evidence(rec), 'decision record changed')
        check(all(info[k] == v for k, v in identity(rec).items()), 'source or intake changed')
    else:
        info = {
            **identity(rec),
            'schema': FORMAT,
            'legacy': True,
            'language_mode': 'off' if (rec.get('language_status') or {}).get('state') == 'off' else 'on',
        }
    pages, lang = saved_pages(rec), rec.get('language_run')
    outcomes = rec.get('ai_outcome') or {}
    if lang is not None:
        check(lang.get('input_sha256', info['input']) == info['input'], 'wrong language input')
        validate_language(lang)
    else:
        check((outcomes.get('language') or {}).get('why') != 'saved', 'missing language step')
    side = rec.get('raw_reply_passes')
    fp = run.get('figure_passes') or {}
    if side is not None or fp or len(run.get('passes') or []) > 1:
        check(
            side
            and fp.get('fingerprint') == figpasses.side_fingerprint(side)
            and len(side['passes']) == fp.get('requests'),
            'missing or inconsistent figure passes',
        )
        for part in [side['first'], *side['passes']]:
            check(figpasses.fingerprint(part['objs']) == part['fingerprint'], 'figure targets changed')
        for part in (side.get('more') or {}).get('requests') or []:
            check(
                figpasses.fingerprint(part['objs']) == part['fingerprint'], 'targets of an additional request changed'
            )
    files = paths(reply, baseline)
    reply.write_text(rec['raw_reply'], encoding='utf-8')
    for key, body in [('pages', pages), ('language', lang), ('figures', side)]:
        if body is not None:
            write(files[key], portable(body) if baseline else body)
        else:
            files[key].unlink(missing_ok=True)
    meta = {
        **{k: run[k] for k in ('model', 'temperature') if k in run},
        **ocrwords.carried(run),
        **digestfit.carried(run),
        **blankpics.carried(run),
        **origin.carried(rec),
        **replies.meta_keys(rec),
    }
    if baseline:
        meta = portable(meta)
    bundle = {
        **info,
        'baseline': baseline,
        'outcomes': outcomes,
        'files': {k: sha(p) for k, p in files.items() if p.exists()},
        'reply': sha(reply),
    }
    meta['saved_steps'] = bundle
    write(str(reply) + '.meta.json', {**meta, 'checksum': fingerprint(meta)})


def move_reply(name: str, src: str | Path, dest: str | Path) -> None:
    """An exported reply with all of its files, from one folder to another. A part of an earlier reply by this name doesn't stay beside it."""
    Path(dest).mkdir(parents=True, exist_ok=True)
    reply = Path(src) / name
    for path in (*paths(reply).values(), Path(f'{reply}.meta.json'), reply):
        if path.exists():
            shutil.move(path, Path(dest) / path.name)
        else:
            (Path(dest) / path.name).unlink(missing_ok=True)


def bundle(reply):
    if not reply:
        return {}
    meta = Path(reply + '.meta.json')
    data = read(meta) if meta.exists() else {}
    info = data.get('saved_steps')
    if info is None:
        check(not os.environ.get('REPLAY_REQUIRED'), 'missing bundle metadata')
        check(
            not any(p.exists() for k, p in paths(Path(reply)).items() if k != 'figures')
            and not (Path(reply + '.passes.json').exists() and not data.get('figure_passes')),
            'sidecar without declaration',
        )
        return {}
    checksum = data.pop('checksum')
    check(info['schema'] == FORMAT and fingerprint(data) == checksum, 'damaged metadata')
    check(sha(reply) == info['reply'], 'wrong work order')
    files = paths(Path(reply), info['baseline'])
    check({k: sha(p) for k, p in files.items() if p.exists()} == info['files'], 'missing, extra or switched reply')
    return info


def settings(reply, source, run):
    info = bundle(reply)
    mode()
    if info:
        check(sha(source) == info['source'], 'wrong original PDF')
        for key, p in paths(Path(reply), info['baseline']).items():
            if key == 'figures':
                continue
            var = 'PAGES_REPLY' if key == 'pages' else 'LANG_REPLY'
            check(
                not os.environ.get(var) or (key in info['files'] and Path(os.environ[var]).resolve() == p.resolve()),
                'conflicting ' + var,
            )
            if key in info['files']:
                yield var, str(p)
        for k, v in {**dict.fromkeys(OPTIONS, ''), **info.get('options', {})}.items():
            check(k in OPTIONS, 'invalid language option')
            yield k, v
        yield (
            'PAGE_READS',
            'all' if (info.get('selection') or {}).get('mode') == 'all' else info.get('page_mode', 'off'),
        )
        yield 'LANG_TAGS', info.get('language_mode', 'on')
    if reply:
        intake = Path(run) / '_intake/intake.json'
        if intake.exists():
            review = read(intake).get('review') or {}
            check(not any(review.values()), 'use an intake copy without review decisions')
        for name in (
            'language_run.json',
            'page_reads_run.json',
            'ai_override.json',
            'release',
            'reviews',
            'review.json',
            'review_decisions.json',
            'workorder.ai.json',
            'passes.json',
            'language_estimate.json',
            'page_reads_estimate.json',
        ):
            p = Path(run) / name
            # an apply that was stopped leaves reviews/ with its lock alone (run_api.sh hold_run): no review was made there
            check(
                not p.exists() or (name == 'reviews' and p.is_dir() and [x.name for x in p.iterdir()] == ['.lock']),
                'use a fresh destination, found ' + name,
            )


def validate_pages(data, selected, bound):
    """The page file against the pages it was read from. selected None: an older reply in a comparison, judged page by
    page afterwards (page_units)."""
    rows = page_map(data['pages'])
    if selected is not None:
        targets = checked_targets(selected['targets'])
        expected = {t[0]: (t[1], t[2]) for t in targets}
        check(len(expected) == len(targets), 'duplicate listed page')
        check(list(rows) == [p for p in expected if p in rows], 'unexpected or out-of-order pages')
        if not bound or not data.get('partial'):
            check(rows and set(rows) == set(expected), 'incomplete page file')
    for p, row in rows.items():
        kind = row.get('kind', 'haw')
        if selected is not None:
            check(expected[p][0] == kind, 'wrong page kind')
            digest, image = row.get('image_sha256'), expected[p][1]
            check(image and ((bound and not digest) or digest in (image, image[:16])), 'wrong or unbound page image')
        config = (data.get('models') or {}).get(kind, data)
        for field, earlier in (('model', 'earlier_models'), ('prompt_sha256', 'earlier_prompts')):
            if not bound or config.get(field):
                known = [
                    config.get(field),
                    *(config.get(earlier) or []),
                ]  # #227: kept readings of another model, or of an earlier prompt
                check(row.get(field) and row[field] in known, 'wrong page ' + field)
        if row.get('finish') == 'stop':
            check(isinstance(row.get('text'), str) and row['text'].strip(), 'empty successful reading')
        else:
            check(bound and data.get('partial') and not row.get('text'), 'unconfirmed partial page')


def restore_pages(src, run):
    data = read(src)
    p = plan(run)
    units = p.get('pages') or {}
    if not comparing(p):
        check(
            all(u['status'] in ('same', 'unbound') for u in units.values()),
            f'a saved page reading no longer fits; {USE_COMPARE}',
        )
    result = {
        k: data[k]
        for k in (
            'model',
            'earlier_models',
            'models',
            'prompt_file',
            'prompt_sha256',
            'earlier_prompts',
            'schema',
            'input_sha256',
            'partial',
        )
        if k in data
    }
    result.update(cost_usd=0, response_from=src, original_cost_usd=data.get('original_cost_usd', data.get('cost_usd')))
    result['pages'] = []
    for x in data['pages']:
        row = {
            k: v
            for k, v in x.items()
            if k in ('page', 'kind', 'finish', 'text', 'model', 'prompt_sha256', 'image_sha256', 'error', 'passages')
        }
        unit = units.get(str(x['page'])) or {}
        if unit.get('status') in UNUSED and row.get('finish') == 'stop':
            row.update(finish='not_used', unused_text=row.pop('text'), error=unit['why'])
        elif 'scope' in unit and unit['scope'] != scope(x):  # today's words only; the first run's part stays beside it
            row = {
                **{k: v for k, v in row.items() if k != 'passages'},
                **{k: v for k, v in unit['scope'].items() if k == 'passages'},
                'saved_scope': scope(x),
            }
        result['pages'].append(row)
    path = Path(run) / 'workorder.json'
    wo = read(path)
    pages = [
        {k: x[k] for k in ('page', 'text', 'kind', 'passages') if k in x}
        for x in result['pages']
        if x.get('finish') == 'stop'
    ]
    if pages:
        wo['page_readings'] = pages
    else:
        wo.pop('page_readings', None)
    write(path, wo)
    write(path.parent / 'page_reads_run.json', result)
    left = sum(x.get('finish') == 'not_used' for x in result['pages'])
    unknown = sum(u['status'] == 'unbound' for u in units.values())
    print(
        f'page readings: {len(pages)} saved (no cost, no AI request)'
        + (f' · {left} left out: they no longer fit' if left else '')
        + (f' · {unknown} without a record of which part of the page they were for' if unknown else '')
    )


def cached(audit):
    """May the audit in this folder be used for the settings of this call? PAGE_READS and LANG_GROW change what it holds."""
    grow = (os.environ.get('LANG_GROW') or 'on').lower() in ('on', '1', 'yes', 'true')
    asked = (ev.load(Path(audit) / 'lang_candidates.json').get('reading') or {}).get('asked')
    return selection(audit)['mode'] == ('all' if os.getenv('PAGE_READS') == 'all' else 'normal') and (
        asked is None or ('grow' in asked) == grow
    )


if __name__ == '__main__':
    command, *args = sys.argv[1:]
    try:
        if command == 'settings':
            for key, value in settings(*args):
                check('\n' not in value and '\r' not in value, 'invalid setting')
                print(f'{key}={value}')
        elif command == 'stop':
            stop(*args)
        elif command == 'resume':
            resume(*args)
        elif command == 'outcomes':
            outcomes(*args)
        elif command == 'verify':
            verify(*args)
        elif command == 'pages':
            restore_pages(*args)
        elif command == 'cache':
            sys.exit(0 if cached(*args) else 1)
        else:
            sys.exit(f'unknown command: {command}')
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        sys.exit(f'refusing {command}: {reason(exc)}')
