"""cost_seed.py: build lib/cost_seed.json, the committed starting history of the expected cost, from past records. Free, read-only
on every run folder; no book content leaves a record.

    python3 tools/cost_seed.py [--runs ../runs] [--out lib/cost_seed.json] [--only language|page] [--model ID] [--skip REGEX]

Each row is one finished paid AI call (kind, model, prompt file, input estimate, billed input, output tokens, images, OCR word
forms, date, book label): numbers, two names, a date and a plain label such as b07. Cut-off calls and replays are left out. A
book is identified by its original PDF's sha256 (from _intake/intake.json, else the record's document); a call with neither is
dropped. The seed holds labels only, so nobody holding a PDF can confirm it was processed: the link from a sha-based id to
its label stays on this computer, in <runs>/.cost-book-labels.json (runs/ is never committed). Rebuilding keeps every label
it already gave. Calls that are also in the local ledger are counted once (lib/costhistory.py rows()).

The language step (#176 item 7/8): each finished request in a run's language_run.json (prompt language_v3 or later, a cost
reported by OpenRouter, finish "stop") is one row of kind `language`, its input estimate counted again from the saved
request as name_languages.py counts it. A request copied into another folder (a copy of a run) is counted once. These calls
are proved by the cost OpenRouter reported in the reply, since only runs made through run_api.sh wrote them to the ledger.
--only language keeps every row the seed already holds and adds the language rows alone; --skip leaves out run folders
whose path under runs/ matches (the stress runs of the form limits, s200 to s31000: --skip '(^|/)s[0-9]{3,5}(/|$|-)').

Page readings (#119's CJK pages and #49's, read_pages.py): each finished reading is one row of kind `page`, taken from the
local ledger itself, where read_pages.py writes it (the ledger is the proof, so no run folder is read). Their book is already the ledger's sha-based id, so it is the labels
file's key as it is (never hashed again). --only page keeps every other row of the seed and replaces the page rows.

One model (#227, when the default model changed): --model ID keeps every other model's rows and replaces this one's with its
calls in the local ledger, of every kind, so a new default has an expected cost on a new computer. No run folder is read.
"""

import os, sys, json, re, hashlib, argparse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from lib import costhistory as H


def _load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return None


def original_sha(d, rec):
    for j in (_load(os.path.join(d, '_intake', 'intake.json')), (rec or {}).get('intake')):
        s = ((j or {}).get('original') or {}).get('sha256') if isinstance(j, dict) else None
        if s:
            return s
    return ((rec or {}).get('document') or {}).get('sha256')


def calls_of(run, sha):
    """The paid, complete calls of one record or run.json, as rows with the sha still on them."""
    if run.get('response_from'):
        return []
    e = run.get('estimate') or {}
    ow = run.get('ocr_words') if isinstance(run.get('ocr_words'), dict) else {}
    base = {'model': run.get('model'), 'date': run.get('started'), 'sha': sha}
    out = []

    def add(kind, prompt, est, images, forms, u, fin):
        if fin == 'length' or not est or not u.get('prompt_tokens') or not u.get('completion_tokens'):
            return
        out.append(
            {
                'kind': kind,
                'model': base['model'],
                'prompt': prompt,
                'input_est': est,
                'input_billed': u['prompt_tokens'],
                'output': u['completion_tokens'],
                'images': images or 0,
                'forms': forms,
                'date': base['date'],
                'sha': sha,
            }
        )

    if run.get('passes'):
        ep = {str(p.get('pass')): p for p in e.get('passes') or []}
        for p in run['passes']:
            k = str(p['pass'])
            if k == 'probe' or (p.get('usage') or {}).get('cost_usd') is None:
                continue
            kind = 'workorder' if k == '1' else 'additional' if p.get('kind') else 'figure'
            prompt = run.get('prompt_file') if kind != 'figure' else (run.get('figure_passes') or {}).get('prompt_file')
            ee = ep.get(k) or {}
            images, forms = (
                ee.get('images') if ee else p.get('images'),
                (ow.get('sent') or 0) if k == '1' else len(p.get('objs') or []) if p.get('kind') == 'ocr_words' else 0,
            )
            calls = [c for c in p.get('calls') or [] if c.get('usage')]
            if calls:  # one row per call that finished, as the ledger keeps them: a cut-off teaches nothing
                for c in calls:
                    if c.get('finish_reason') == 'stop':
                        add(kind, prompt, ee.get('input_tokens'), images, forms, c['usage'], 'stop')
            else:
                add(
                    kind,
                    prompt,
                    ee.get('input_tokens'),
                    images,
                    forms,
                    p['usage'],
                    p.get('finish_reason') or ((p.get('calls') or [{}])[-1]).get('finish_reason'),
                )
    elif (run.get('usage') or {}).get('cost_usd') is not None:
        add(
            'workorder',
            run.get('prompt_file'),
            e.get('input_tokens'),
            e.get('images'),
            ow.get('sent') or 0,
            run['usage'],
            run.get('finish_reason'),
        )
    return out


LANG_PROMPTS = re.compile(r'^language_v(\d+)\.md$')


def language_calls(d, sha):
    """The paid, complete language requests of one run folder (language_run.json), as rows with the sha on them."""
    from lib import langreq

    L = _load(os.path.join(d, 'language_run.json'))
    m = LANG_PROMPTS.match(str((L or {}).get('prompt_file') or ''))
    if not isinstance(L, dict) or not m or int(m.group(1)) < 3:
        return []
    out = []
    for r in L.get('requests') or []:
        if (
            not isinstance(r, dict)
            or r.get('finish') != 'stop'
            or not isinstance(r.get('cost_usd'), (int, float))
            or r['cost_usd'] <= 0
        ):
            continue
        if (
            not r.get('input_tokens')
            or not r.get('output_tokens')
            or not isinstance(r.get('n'), int)
            or r.get('resend_of')
        ):
            continue
        body = _load(os.path.join(d, 'language_requests', f'{r["n"]:03d}.request.json'))
        try:
            req = json.loads(body['messages'][-1]['content'])
            est = langreq.size(req, body['messages'][0]['content'])
        except (TypeError, KeyError, IndexError, ValueError):
            continue
        out.append(
            {
                'kind': 'language',
                'model': r.get('model') or L.get('model'),
                'prompt': L['prompt_file'],
                'input_est': est,
                'input_billed': r['input_tokens'],
                'output': r['output_tokens'],
                'images': 0,
                'forms': len(r.get('ids') or []),
                'date': L.get('started'),
                'sha': sha,
                '_sent': r.get('sent_at'),
                '_proved': True,
            }
        )
    return out


def ledger_calls(ledger, kind=None, model=None):
    """The finished calls in the local ledger of one kind or one model (every paid step writes one line per finished call), as
    rows whose book id is the ledger's own (_bid: already sha-based, never hashed again)."""
    out = []
    try:
        with open(ledger, encoding='utf-8', errors='replace') as f:
            lines = f.readlines()
    except OSError:
        return out
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not H._good(r) or (kind and r['kind'] != kind) or (model and r['model'] != model):
            continue
        m = LANG_PROMPTS.match(str(r.get('prompt') or ''))
        if m and int(m.group(1)) < 3:
            continue  # as language_calls: the older prompts' replies were shorter
        out.append(
            {
                **{k: r.get(k) for k in H.SEED_KEYS if k != 'book'},
                'images': r.get('images') or 0,
                'forms': r.get('forms') or 0,
                'sha': None,
                '_bid': r['book'],
                '_proved': True,
            }
        )
    return out


def collect(runs, skip=None, only=None, model=None):
    rows, seen, dropped, unproved = [], set(), 0, 0
    # A row must be a call this project really paid for: in the committed seed or the real ledger, not only in a folder (a test against a fake service leaves folders too).
    ledger = os.environ.get('COST_HISTORY') or os.path.join(runs, H.LEDGER_NAME)
    known = {H._call_key(r) for r in H.rows(ledger)}
    for d, subs, fs in os.walk(runs) if model is None else ():  # one model's calls come from the ledger alone
        subs[:] = [s for s in subs if s not in ('_audit', '_intake', 'release', 'reviews', '.app')]
        if skip and re.search(skip, os.path.relpath(d, runs).replace(os.sep, '/')):
            subs[:] = []
            continue
        rec = _load(os.path.join(d, 'record.json')) if 'record.json' in fs else None
        run = (rec or {}).get('run') or (_load(os.path.join(d, 'run.json')) if 'run.json' in fs and not rec else None)
        sha = original_sha(d, rec) if isinstance(run, dict) or 'language_run.json' in fs else None
        if not sha and 'language_run.json' in fs:
            sha = ((_load(os.path.join(d, '_audit', 'digest.json')) or {}).get('source') or {}).get('sha256')
        found = (calls_of(run, sha) if isinstance(run, dict) and only in (None, 'workorder') else []) + (
            language_calls(d, sha) if 'language_run.json' in fs and only in (None, 'language') else []
        )
        for c in found:
            k = (
                (c['date'], c['kind'], c['input_est'], c['input_billed'], c['output'], c['model'])
                if c['kind'] != 'language'
                else ('language', c.pop('_sent'), c['input_billed'], c['output'])
            )  # a copied run's requests once
            if k in seen:
                continue
            seen.add(k)
            if not c['sha']:
                dropped += 1
                continue
            if not c.pop('_proved', False) and H._call_key(c) not in known:
                unproved += 1
                continue
            rows.append(c)
    if model or only in (None, 'page'):
        for c in ledger_calls(ledger, only if model else 'page', model):
            k = (c['date'], c['kind'], c['input_est'], c['input_billed'], c['output'], c['model'])
            if k in seen:
                continue
            seen.add(k)
            c.pop('_proved')
            rows.append(c)
    return sorted(rows, key=lambda c: c['date']), dropped, unproved


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--runs', default=os.path.join(os.path.dirname(HERE), 'runs'))
    ap.add_argument('--out', default=H.SEED)
    ap.add_argument(
        '--only', choices=['language', 'page'], default=None, help="keep the seed's rows and add only this kind's rows"
    )
    ap.add_argument(
        '--model',
        default=None,
        help="keep the seed's rows and add only this model's calls, from the local ledger (with --only: one kind of them)",
    )
    ap.add_argument('--skip', default=None, help='leave out run folders whose path under runs/ matches this pattern')
    a = ap.parse_args()
    rows, dropped, unproved = collect(a.runs, a.skip, a.only, a.model)
    if a.model and not rows:
        sys.exit(f'no finished call of {a.model} in the local ledger: the seed is as it was')
    map_path = os.path.join(a.runs, H.LABELS_NAME)
    labels = _load(map_path) or {}
    n = max([int(v[1:]) for v in labels.values()] or [0])
    for c in rows:
        i = (
            c.pop('_bid', None) or hashlib.sha256(c['sha'].encode()).hexdigest()[:16]
        )  # a ledger row's book is already this id
        if i not in labels:
            n += 1
            labels[i] = f'b{n:02d}'
        c['book'] = labels[i]
        del c['sha']
    if a.only or a.model:  # the seed's own rows stay as they are; this kind's (or model's) rows are replaced
        rows = sorted(
            [r for r in H.seed_rows(a.out) if (a.only and r['kind'] != a.only) or (a.model and r['model'] != a.model)]
            + rows,
            key=lambda c: c['date'],
        )
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write(
            '{"format": "cost-seed/1", "rows": [\n'
            + ',\n'.join(
                json.dumps({k: c[k] for k in H.SEED_KEYS}, ensure_ascii=False, separators=(',', ':')) for c in rows
            )
            + '\n]}\n'
        )
    with open(map_path, 'w', encoding='utf-8') as f:
        json.dump(labels, f, indent=1)
    print(
        f'{len(rows)} calls, {len({c["book"] for c in rows})} books, {dropped} dropped (no original PDF on record), {unproved} left out (not in the seed or the ledger)'
    )
    print(f'written: {a.out}\nlabels (local only): {map_path}')


if __name__ == '__main__':
    main()
