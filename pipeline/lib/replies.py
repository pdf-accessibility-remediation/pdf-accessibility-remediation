"""lib/replies.py: the figure requests' saved answers beside a saved reply (issue #63; handoff/alt-text-passes 03 §5).

A reply saved for reuse (batch_api.sh FROM=, tools/regression.py --seed, review_workorder.py --replay-to) is reply.txt
(the first request's text, as always) with reply.txt.meta.json. A run that made figure requests also needs its
figure requests' answers and the split they were written for: reply.txt.passes.json (format figure-passes/1), and the
meta's `figure_passes` ({requests, fingerprint}), so a replay that finds the meta but not the file refuses instead of
reading the reply as an older single one. Each caller keeps writing its own meta in its own format; this only adds.

    meta_keys(rec)              {'figure_passes': {...}} for the meta, or {} (a single-request run: nothing changes)
    write(rec, reply_path)      writes <reply_path>.passes.json when the run made figure requests; returns meta_keys(rec)
    read(raw, sha256)           what a saved file given to decide.py holds (#227): (an answer in the API's shape, its form)
    keep_stopped(folder, run)   a run that stopped partway: its answers so far as stopped-1.txt with the two files above
                                (lib/resumepass.py: the next start goes on from them, and only the missing requests are sent)

A saved file comes in one of three forms, told apart by what it says it is, never by what it lacks: an API response (`choices`), a
work order saved as plain JSON (its own `schema`, "workorder/…"), or the AI's text as written. Anything else is refused, with the
reason, and nothing is guessed. A plain work order is the same decisions without the text around them, so every later check is the
same. An error from OpenRouter is never read as decisions, in any form.
"""

import copy, json, os, re, sys
from typing import Any

from lib import resumepass

ORDER = re.compile(r'workorder/\d+(\.\d+)*')
LATER = {
    'page_readings': 'page readings',
    'language_parts': 'language tags',
}  # added to a work order by later steps, each with its own saved file


def _once(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise LookupError(next(k for i, (k, _) in enumerate(pairs) if k in dict(pairs[:i])))
    return d


def _error(d):
    e = d['error']
    e = e if isinstance(e, dict) else {'message': e}
    code = f' {e["code"]}' if e.get('code') else ''
    return f'the saved file holds an error from OpenRouter, not an AI reply{code}: {str(e.get("message") or "no message")[:300]}'


def read(raw, sha256, own=False):
    """({'choices': […], …}, 'response' | 'work order' | 'text'). ValueError with the reason when the file is none of them, or two at once.
    own: this folder's own paid response, read again after a later step failed. It was accepted once, so only the first error check applies."""
    try:
        d = json.loads(raw.removeprefix('\ufeff'))
    except ValueError:
        return {'choices': [{'message': {'content': raw}}]}, 'text'
    if not isinstance(d, dict):
        raise ValueError('the saved file is JSON, but neither an API response nor a work order')
    kind = d.get('schema')
    order = isinstance(kind, str) and ORDER.fullmatch(kind)
    if d.get('error') and 'choices' not in d:
        raise ValueError(_error(d))
    if 'choices' in d and 'schema' in d:
        raise ValueError('the saved file says it is both an API response (choices) and a work order (schema)')
    if 'choices' in d:
        try:
            first = d['choices'][0]
            first['message'].get('content')
        except (AttributeError, IndexError, KeyError, TypeError):
            raise ValueError('the saved API response holds no message')
        bad = d if d.get('error') else first
        if bad.get('error') and not own:
            raise ValueError(_error(bad))
        return d, 'response'
    if not order:
        raise ValueError(
            f'the saved file is {kind!r}, not a work order'
            + (
                '. A record.json holds its reply as "raw_reply": use FROM= for that run'
                if str(kind).startswith('record/')
                else ''
            )
            if kind
            else 'the saved file is JSON, but it is neither an API response (no choices) nor a work order (no schema "workorder/…")'
        )
    if 'error' in d:
        raise ValueError('the saved file says it is a work order and holds an error')
    try:
        d = json.loads(raw.removeprefix('\ufeff'), object_pairs_hook=_once)
    except LookupError as e:
        raise ValueError(f'the saved work order gives "{e.args[0]}" twice, so it isn\'t clear which one counts')
    src = d.get('source')
    if isinstance(src, dict) and src.get('sha256') not in (None, sha256):
        raise ValueError(
            'the saved work order was made for another PDF, or for this one before its OCR or tagging changed'
        )
    from lib import glyphtext

    plain = copy.deepcopy(d)
    glyphtext.strip_ai_provenance(plain)
    if plain != {k: v for k, v in d.items() if k != 'reviewed_by' or v}:
        raise ValueError(
            "the saved work order holds a person's review decisions. A replay uses the AI's own answer: the workorder.ai.json of that run, or its saved reply"
        )
    return {'choices': [{'message': {'content': raw.removeprefix('\ufeff')}}]}, 'work order'


WROTE = re.compile(r'(\S+) via OpenRouter · prompt (\S+\.md) \((\w{6,64}|hash not recorded)\)')


def named_call(words):
    """The call a work order's own "decided_by" names, in original_call's shape, or None. Its cost and date aren't in it."""
    m = WROTE.match(words if isinstance(words, str) else '')
    return m and {
        'cost_usd': None,
        'model': m[1],
        'prompt_file': m[2],
        'prompt_sha256': None if ' ' in m[3] else m[3],
        'date': None,
    }


NAMED, NOT_NAMED = 'this PDF', 'not named'  # run.saved_source


def names_pdf(wo):
    """Whether a plain work order itself says which PDF it was made for. read() has refused another PDF's by then. A work order that decide.py filled the PDF into says so, so using it again doesn't turn it into one that was checked."""
    src = wo.get('source')
    return isinstance(src, dict) and src.get('sha256') is not None and src.get('named_by_saved_file') is not False


def source_words(run):
    """For review.md: nothing, or that the saved work order's PDF is not known."""
    return (
        [
            "The saved work order doesn't say which PDF it was made for, so that could not be checked. Its decisions were used for this PDF."
        ]
        if run.get('saved_source') == NOT_NAMED
        else []
    )


def later_parts(wo):
    """Takes the later steps' results out of a plain work order. → rows for the list of what was left out."""
    return [
        {
            'where': k,
            'item': f'the {name} in the saved work order',
            'why': f'added by a later step of the earlier run, which saves them in a file of its own ({var}=)',
        }
        for (k, name), var in zip(LATER.items(), ('PAGES_REPLY', 'LANG_REPLY'))
        if wo.pop(k, None)
    ]


def meta_keys(rec):
    fp = (rec.get('run') or {}).get('figure_passes') or {}
    if not rec.get('raw_reply_passes') or not fp.get('fingerprint'):
        return {}
    return {'figure_passes': {'requests': fp.get('requests'), 'fingerprint': fp['fingerprint']}}


def write(rec, reply_path):
    keys = meta_keys(rec)
    if keys:
        with open(reply_path + '.passes.json', 'w', encoding='utf-8') as f:
            json.dump(rec['raw_reply_passes'], f, ensure_ascii=False, indent=1)
    return keys


def _stopped_meta(run: dict[str, Any], side: dict[str, Any]) -> dict[str, Any]:
    """The .meta.json of a stopped run's answers, with what REPLY= reads in any saved reply's."""
    from lib import blankpics, digestfit, figpasses, ocrwords

    cost = figpasses.add_usage(run.get('usage'), run.get('resumed')).get('cost_usd')
    call = {
        'cost_usd': cost,
        'model': run.get('model'),
        'prompt_file': run.get('prompt_file'),
        'prompt_sha256': run.get('prompt_sha256'),
        'date': run.get('started'),
    }
    for key in ('prompt_file', 'prompt_sha256'):
        if value := (run.get('figure_passes') or {}).get(key):
            call[f'figure_{key}'] = value
    keys = ('model', 'temperature', *(('finish_reason',) if run.get('resume') else ()))
    return {
        **{key: run[key] for key in keys if key in run},
        **ocrwords.carried(run),
        **digestfit.carried(run),
        **blankpics.carried(run),
        'figure_passes': {'requests': len(side['passes']), 'fingerprint': figpasses.side_fingerprint(side)},
        'original_call': call,
    }


def _keep_for_reply(folder: str, meta: dict[str, Any], first: str, side: dict[str, Any]) -> str:
    """The answers of a run from before 2026-12-27, which didn't record its requests: REPLY= can use them, the next start can't."""
    number = 1
    while os.path.exists(os.path.join(folder, f'stopped-{number}.txt')):
        number += 1
    path = os.path.join(folder, f'stopped-{number}.txt')
    for name, text in (
        (path + '.passes.json', json.dumps(side, ensure_ascii=False, indent=1)),
        (path + '.meta.json', json.dumps(meta, ensure_ascii=False, indent=1)),
        (path, first),
    ):
        resumepass.write_atomic(name, text)
    return os.path.basename(path)


def keep_stopped(folder: str, run: dict[str, Any]) -> str | None:
    """A run stopped while its later requests were being sent (run_api.sh, before it cleans up): the answers that had arrived stay in the folder
    as a saved reply of their own. The next start goes on from them (lib/resumepass.py), and REPLY= can use them at no cost. Returns the file's
    name, or None when a run from before 2026-12-27 has nothing to use. For a newer run the program ends instead when its costs or answers can't
    be saved, so that run_api.sh removes nothing."""
    try:
        ledger = resumepass.save_ledger(folder, run) if run.get('resume') else []
        with open(os.path.join(folder, 'passes.json'), encoding='utf-8') as file:
            side = json.load(file)
        with open(os.path.join(folder, 'reply.txt'), encoding='utf-8', newline='') as file:
            first = file.read()
        meta = _stopped_meta(run, side)
        if run.get('resume'):
            return resumepass.keep(folder, run, ledger, meta, first, side)
        rows = side['passes'] + (side.get('more') or {}).get('requests', [])
        return _keep_for_reply(folder, meta, first, side) if any(row.get('outcome') == 'done' for row in rows) else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        if run.get('resume'):
            sys.exit(
                f'the answers and costs of the stopped run could not be saved ({type(error).__name__}: {error}), so nothing was removed and nothing is sent. '
                f'Run the same command again. If this message comes again, look at passes.json and attempts.json in {folder}'
            )
        return None
