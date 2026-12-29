"""lib/resumepass.py: a paid run that stopped partway goes on from the answers it had received (issue #227, row 19).

While a run sends its later requests, decide.py records in run.json what each request asks and which answer came (new_record). When the run
stops, run_api.sh calls lib/replies.py keep_stopped(), which comes here: the costs go into attempts.json, once each (save_ledger), and the
answers into stopped-1.txt with its .passes.json and .meta.json (keep). The next start asks stopped_answers() which of them it can use.

An answer is used again only when all of this holds:
- its request is the same: model, settings, instructions, data, images, and the examples taken from earlier answers (request_sha256);
- it is about the same PDF and the same figures, tables, lines or words;
- its own text and the kept files are unchanged (SHA-256);
- its cost is in attempts.json, as a paid call, with the amount the run recorded.

The plan is compared before anything is estimated. A later request holds examples from the first answer, so the request as it would really
be sent can only be compared once that answer has been read: changed_requests(), still before anything is sent.

Each request of a stopped run is in one of four states:
    complete     its answer is there
    exhausted    it was answered twice and neither answer could be used (cut off, empty or unreadable): not asked a third time
    unknown      it was sent and no answer came, so its charge is not known: asked again, and counted at its worst case
    pending      it was never sent, refused, or answered only once in a way that can't be used: asked again
"""

import datetime
import hashlib
import json
import os
import uuid
from typing import Any

FORMAT = 'resume/1'
COMPLETE, EXHAUSTED, PENDING, UNKNOWN = 'complete', 'exhausted', 'pending', 'unknown'
SETTLED = (COMPLETE, EXHAUSTED)  # not sent again
FIRST = '1'  # the work order request; every other one is a later request
CENT_PART = 1e-6  # two sums of the same recorded costs may differ by less than this
IN_FLIGHT = 'in flight when the run stopped; any charge is not known'


class Refused(ValueError):
    """The kept answers can't be used. Its text says why, for the person who runs the PDF."""


# ------------------------------------------------------------------ files and hashes
def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def request_sha256(body: dict[str, Any]) -> str:
    """One request, whole: model, settings, instructions, data and images."""
    return text_sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def write_atomic(path: str, text: str) -> None:
    """The file is either the old one or the whole new one, also when the computer stops halfway."""
    part = path + '.part'
    with open(part, 'w', encoding='utf-8') as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())
    os.replace(part, path)


def _read_text(path: str) -> str:
    with open(path, encoding='utf-8', newline='') as file:
        return file.read()


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1)


def _side_rows(side: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{request: its row} of a passes.json: the figure requests and the additional ones."""
    more = (side.get('more') or {}).get('requests') or []
    return {str(row['pass']): row for row in [*side['passes'], *more]}


# ------------------------------------------------------------------ what a run records while it is sending
def request_body(model: str, temperature: Any, messages: list[Any], max_tokens: int) -> dict[str, Any]:
    """A request as it is sent. temperature: a number, or the words that say why none is sent."""
    body = {
        'model': model,
        'messages': messages,
        'max_tokens': max_tokens,
        'usage': {'include': True},
        'provider': {'data_collection': 'deny'},
    }
    if isinstance(temperature, (int, float)):
        body['temperature'] = temperature
    return body


def target_sigs(request: dict[str, Any]) -> list[Any]:
    """What a later request is about: the signature of each of its figures, tables, lines or words."""
    from lib import figpasses, morepasses

    kind = request.get('kind')
    return [morepasses.sig(kind, item) if kind else figpasses.sig(item) for item in request['items']]


def planned(first_body: dict[str, Any], requests: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """{request: its plan and targets} of a start, before anything is sent. A later request is planned without the examples, which come from
    the first answer. The test-only overlap probe has no plan: its figures are chosen after the first answer."""
    from lib import figpasses

    plan = {FIRST: {'plan': request_sha256(first_body), 'targets': None}}
    for request in requests:
        if request.get('msgs'):
            body = {**first_body, 'messages': request['msgs'], 'max_tokens': request['max_tokens']}
            plan[request['pass']] = {
                'plan': request_sha256(body),
                'targets': figpasses.fingerprint(target_sigs(request)),
            }
    return plan


def new_record(
    source_sha256: str, plan: dict[str, dict[str, Any]], first_reply: str, back: dict[str, Any] | None = None
) -> dict[str, Any]:
    """run.resume: what this run asks, and which answers it has. back: what it goes on from; those requests keep the record they had."""
    requests = {number: {**row, 'body': None, 'after': None, 'reply_sha256': None} for number, row in plan.items()}
    requests[FIRST].update(body=plan[FIRST]['plan'], reply_sha256=text_sha256(first_reply))
    for number, row in (back or {}).get('requests', {}).items():
        requests[number] = {**row, 'kept_in': back['from']}
    return {'format': FORMAT, 'id': uuid.uuid4().hex, 'source': source_sha256, 'requests': requests}


def note_sent(run: dict[str, Any], request: dict[str, Any]) -> None:
    """The request as it goes out now, examples included, and the request that gave it further examples."""
    row = run['resume']['requests'].get(request['pass'])
    if row is not None:
        row.update(body=request_sha256(request['body']), after=request.get('after'))


def note_answer(run: dict[str, Any], number: str, reply: str | None) -> None:
    row = run['resume']['requests'].get(number)
    if row is not None:
        row['reply_sha256'] = text_sha256(reply or '')


# ------------------------------------------------------------------ the costs of a stopped run: attempts.json
def _flights(run: dict[str, Any]) -> list[dict[str, Any]]:
    """The requests that were being sent when the run stopped."""
    passes = run.get('figure_passes') or {}
    return [*(passes.get('in_flight') or []), *(passes.get('stopped_in_flight') or [])]


def _finish_reason(entry: dict[str, Any]) -> str | None:
    calls = entry.get('calls') or [{}]
    if any(call.get('finish_reason') == 'length' for call in calls):
        return 'length'
    return entry.get('finish_reason') or calls[-1].get('finish_reason')


def attempt_rows(run: dict[str, Any], logged: str) -> list[dict[str, Any]]:
    """The rows attempts.json holds for a run that stopped while it was sending, in the form run_api.sh's log_attempt gives them. Each has
    an id of its own, which stays the same however often the run is logged."""
    number, rows = run['resume']['id'], []
    common = {'started': run.get('started')}
    for entry in run.get('passes') or []:
        unknown = [call['worst_usd'] for call in entry.get('calls') or [] if call.get('worst_usd')]
        rows.append(
            {
                'id': f'{number}#{entry["pass"]}',
                **common,
                'pass': entry['pass'],
                'cost_usd': (entry.get('usage') or {}).get('cost_usd') or 0,
                'finish_reason': _finish_reason(entry),
                'usage': entry.get('usage'),
                **({'worst_usd': round(sum(unknown), 4)} if unknown else {}),
                'stopped': True,
                'logged': logged,
            }
        )
    for flight in _flights(run):
        if flight.get(
            'paid_usd'
        ):  # paid for already (a cut-off or an unreadable answer), with its second try on the way
            rows.append(
                {
                    'id': f'{number}#{flight["pass"]}#paid',
                    **common,
                    'pass': flight['pass'],
                    'cost_usd': flight['paid_usd'],
                    'finish_reason': 'length' if flight.get('cut_off') else 'stop',
                    'stopped': True,
                    'logged': logged,
                }
            )
        rows.append(
            {
                'id': f'{number}#{flight["pass"]}#open',
                **common,
                'pass': flight['pass'],
                'cost_usd': None,
                'worst_usd': flight.get('worst_usd'),
                'stopped': True,
                'note': IN_FLIGHT,
                'logged': logged,
            }
        )
    return rows


def _same_row(row: dict[str, Any]) -> tuple[Any, ...]:
    """What a row without an id is recognized by."""
    return tuple(row.get(key) for key in ('started', 'pass', 'cost_usd', 'worst_usd', 'finish_reason', 'note'))


def merged_ledger(rows: list[dict[str, Any]], expected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """rows with each expected row in it once. run_api.sh adds this run's rows without an id, and adds them again when it was stopped before
    it could clean up. Rows of other runs stay as they are: one that has an id is never taken for this run's."""
    wanted = {_same_row(row): row for row in expected}
    done, out = {row.get('id') for row in rows}, []
    for row in rows:
        mine = None if row.get('id') else wanted.get(_same_row(row))
        if mine is None:
            out.append(row)
        elif mine['id'] not in done:
            done.add(mine['id'])
            out.append({**row, 'id': mine['id']})
    return out + [row for row in expected if row['id'] not in done]


def _same_amount(one: Any, other: Any) -> bool:
    """None (not known) is another amount than 0."""
    if one is None or other is None:
        return one is other
    return isinstance(one, (int, float)) and isinstance(other, (int, float)) and abs(one - other) <= CENT_PART


def check_logged(rows: list[dict[str, Any]], expected: list[dict[str, Any]], run_id: str) -> None:
    """The rows this run already has in attempts.json (it was logged, then stopped before the cleanup) are the run's own charges, once each.
    ValueError when one says something else than run.json: nothing may be archived or removed on the word of either."""
    right, met = {row['id']: row for row in expected}, set()
    for row in rows:
        number = str(row.get('id') or '')
        if not number.startswith(run_id + '#'):
            continue
        want = right.get(number)
        if want is None or number in met:
            raise ValueError(
                f'attempts.json has a charge of this run, for request {row.get("pass")}, that run.json does not have'
            )
        met.add(number)
        if str(row.get('pass')) != str(want['pass']) or not all(
            _same_amount(row.get(key), want.get(key)) for key in ('cost_usd', 'worst_usd')
        ):
            raise ValueError(f'attempts.json and run.json give different costs for request {want["pass"]}')


def save_ledger(folder: str, run: dict[str, Any]) -> list[dict[str, Any]]:
    """attempts.json with every charge of this run in it once, written whole and read back. ValueError when a charge that is in it already isn't
    the one the run recorded."""
    path = os.path.join(folder, 'attempts.json')
    rows = json.loads(_read_text(path)) if os.path.exists(path) else []
    expected = attempt_rows(run, datetime.datetime.now().isoformat(timespec='seconds'))
    check_logged(rows, expected, run['resume']['id'])
    whole = merged_ledger(rows, expected)
    if whole != rows:
        write_atomic(path, _dump(whole))
    if json.loads(_read_text(path)) != whole:
        raise ValueError('attempts.json does not hold what was written')
    return whole


# ------------------------------------------------------------------ keeping a stopped run's answers
def request_state(entry: dict[str, Any] | None, flying: bool) -> str:
    """complete, exhausted, unknown or pending (above). entry: the request's row in run.passes, there once it is finished."""
    if flying:
        return UNKNOWN
    if entry is None:
        return PENDING
    if entry.get('outcome') == 'done' or str(entry['pass']) == FIRST:
        return COMPLETE
    calls = entry.get('calls') or []
    if any(call.get('worst_usd') for call in calls):
        return UNKNOWN
    answered = [call for call in calls if 'finish_reason' in call]
    return EXHAUSTED if len(answered) > 1 else PENDING


def _kept_requests(
    run: dict[str, Any], replies: dict[str, str], ledger: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Each request's record with its state, the ids of its rows in attempts.json, and what they add up to."""
    entries = {str(entry['pass']): entry for entry in run.get('passes') or []}
    flying = {str(flight['pass']) for flight in _flights(run)}
    own, out = run['resume']['id'] + '#', {}
    for number, row in run['resume']['requests'].items():
        row = dict(row)
        if not row.pop('kept_in', None):  # an answer this run used again keeps the state and the costs it had
            paid = [
                line for line in ledger if str(line.get('id') or '').startswith(own) and str(line['pass']) == number
            ]
            row.update(
                state=request_state(entries.get(number), number in flying),
                attempts=[line['id'] for line in paid],
                cost_usd=round(sum(line.get('cost_usd') or 0 for line in paid), 6),
                worst_usd=round(sum(line.get('worst_usd') or 0 for line in paid), 6),
            )
        out[number] = row
    return _as_arrived(out, replies)


def _as_arrived(requests: dict[str, dict[str, Any]], replies: dict[str, str]) -> dict[str, dict[str, Any]]:
    """The requests, with each one that has another answer now than the one that arrived (reply_sha256) asked again."""
    return {
        number: {**row, 'state': PENDING, 'why': 'its answer is not the one that arrived'}
        if row['state'] in SETTLED and row['reply_sha256'] != text_sha256(replies.get(number) or '')
        else row
        for number, row in requests.items()
    }


def _replies(first: str, side: dict[str, Any]) -> dict[str, str]:
    return {FIRST: first, **{number: row.get('reply') or '' for number, row in _side_rows(side).items()}}


def _file_for(folder: str, run_id: str) -> str:
    """stopped-N.txt: the first number that is free, or the one this run has already (it was stopped again before the cleanup)."""
    number = 1
    while os.path.exists(os.path.join(folder, f'stopped-{number}.txt')):
        try:
            if (
                json.loads(_read_text(os.path.join(folder, f'stopped-{number}.txt.meta.json')))['resume']['run']
                == run_id
            ):
                break
        except (OSError, ValueError, KeyError, TypeError):
            pass  # it doesn't say which run it is from: it stays, and the next number is tried
        number += 1
    return f'stopped-{number}.txt'


def keep(
    folder: str,
    run: dict[str, Any],
    ledger: list[dict[str, Any]],
    meta: dict[str, Any],
    first: str,
    side: dict[str, Any],
) -> str:
    """The answers of a stopped run, safely in the folder. ledger: what save_ledger() returned. Returns the name of the file with the first
    answer, which is written last: without it the others don't count. An OSError or ValueError means that they are not safe: nothing may be
    removed then."""
    replies = _replies(first, side)
    side_text, name = _dump(side), _file_for(folder, run['resume']['id'])
    resume = {
        'format': FORMAT,
        'run': run['resume']['id'],
        'source': run['resume']['source'],
        'requests': _kept_requests(run, replies, ledger),
        'files': {'first': text_sha256(first), 'later': text_sha256(side_text)},
    }
    path = os.path.join(folder, name)
    for file, text in (
        (path + '.passes.json', side_text),
        (path + '.meta.json', _dump({**meta, 'resume': resume})),
        (path, first),
    ):
        write_atomic(file, text)
    if _archive(folder, name)[0]['resume'] != resume:
        raise ValueError(f'{name} does not hold what was written')
    return name


# ------------------------------------------------------------------ going on from them
def _archive(folder: str, name: str) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """(meta, first answer, later answers) of stopped-N.txt. Refused when a file is another one than was kept."""
    path = os.path.join(folder, name)
    first, side_text = _read_text(path), _read_text(path + '.passes.json')
    meta = json.loads(_read_text(path + '.meta.json'))
    resume = meta.get('resume')
    if resume is not None and resume.get('files') != {'first': text_sha256(first), 'later': text_sha256(side_text)}:
        raise Refused(
            'its files were changed after they were kept'
        )  # also when their SHA-256 are missing: nothing shows then what was kept
    return meta, first, json.loads(side_text)


def paid_for(requests: dict[str, dict[str, Any]], ledger: list[dict[str, Any]]) -> bool:
    """Every call of these requests stands in attempts.json once, as a paid call and not as a free reuse, with the amounts that were recorded."""
    by_id: dict[str, list[dict[str, Any]]] = {}
    for line in ledger:
        by_id.setdefault(str(line.get('id') or ''), []).append(line)
    for row in requests.values():
        found = [by_id.get(number, []) for number in row['attempts']]
        if row['state'] in SETTLED and not found or any(len(lines) != 1 for lines in found):
            return False
        lines = [line for (line,) in found]
        if any((line.get('usage') or {}).get('reused') for line in lines):
            return False
        for key in ('cost_usd', 'worst_usd'):
            if abs(sum(line.get(key) or 0 for line in lines) - row[key]) > CENT_PART:
                return False
    return True


def _why_not(
    meta: dict[str, Any],
    run: dict[str, Any],
    plan: dict[str, dict[str, Any]],
    source: str,
    ledger: list[dict[str, Any]],
) -> str | None:
    """Why none of a stopped run's answers can be used, or None."""
    resume = meta['resume']
    first = resume['requests'][FIRST]
    if not paid_for(resume['requests'], ledger):
        return 'their cost is not on record in this folder'
    if first['state'] != COMPLETE:
        return 'the first answer is not the one that arrived'
    if meta.get('model') != run.get('model'):
        return 'another AI model is chosen now'
    if meta.get('temperature') != run.get('temperature'):
        return 'the temperature setting is another one now'
    if resume['source'] != source:
        return 'the PDF changed since'
    if first['plan'] != plan[FIRST]['plan']:
        return "the PDF's data, the settings or the instructions to the AI changed since"
    return None


def _matched(requests: dict[str, dict[str, Any]], plan: dict[str, dict[str, Any]]) -> dict[str, str]:
    """{today's request: the stopped run's request that asked the same}. A request with examples from another later request counts only with it."""
    asked = {
        (row['plan'], row['targets']): number
        for number, row in requests.items()
        if number != FIRST and row['state'] in SETTLED
    }
    same = {
        number: asked[key]
        for number, row in plan.items()
        if (key := (row['plan'], row['targets'])) in asked and number != FIRST
    }
    used = set(same.values())
    return {number: old for number, old in same.items() if requests[old].get('after') in (None, *used)}


def _back(
    name: str, meta: dict[str, Any], first: str, side: dict[str, Any], plan: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    requests, rows = meta['resume']['requests'], _side_rows(side)
    same = _matched(requests, plan)
    today = {old: number for number, old in same.items()}
    kept = {FIRST: requests[FIRST]}
    for number, old in same.items():
        kept[number] = {**requests[old], 'after': today.get(requests[old].get('after'))}
    lost = {
        number: row.get('why') or 'what the AI would be asked changed since'
        for number, row in requests.items()
        if number not in {FIRST, *today} and (row['state'] in SETTLED or row.get('why'))
    }
    return {
        'from': name,
        'started': (meta.get('original_call') or {}).get('date'),
        'first': first,
        'finish_reason': meta.get('finish_reason'),
        'requests': kept,
        'answers': {number: rows[old] for number, old in same.items()},
        'lost': lost,
        'complete': [number for number, row in kept.items() if row['state'] == COMPLETE],
        'exhausted': [number for number, row in kept.items() if row['state'] == EXHAUSTED],
        'unknown': sum(row['state'] == UNKNOWN for row in requests.values()),
        'cost_usd': round(sum(row['cost_usd'] for row in kept.values()), 6),
    }


def stopped_answers(
    folder: str, run: dict[str, Any], plan: dict[str, dict[str, Any]], source: str
) -> tuple[dict[str, Any] | None, str | None]:
    """What this start can go on from: (the newest stopped run in the folder that fits, why a newer one doesn't), either of them None. run: the
    new run's record (its model and temperature); plan: planned(); source: the SHA-256 of the PDF. Answers kept before this record existed
    are for REPLY= only."""
    why, number = None, 1
    while os.path.exists(os.path.join(folder, f'stopped-{number}.txt')):
        number += 1
    for name in (f'stopped-{n}.txt' for n in range(number - 1, 0, -1)):
        try:
            meta, first, side = _archive(folder, name)
            if (meta.get('resume') or {}).get('format') != FORMAT:
                continue
            meta['resume']['requests'] = _as_arrived(meta['resume']['requests'], _replies(first, side))
            path = os.path.join(folder, 'attempts.json')
            ledger = json.loads(_read_text(path)) if os.path.exists(path) else []
            no = _why_not(meta, run, plan, source, ledger)
            if not no:
                return _back(name, meta, first, side, plan), why
        except Refused as refused:
            no = str(refused)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            no = 'its files could not be read'
        why = why or no
    return None, why


def result_from(request: dict[str, Any], row: dict[str, Any], name: str) -> dict[str, Any]:
    """A kept answer as figpasses.one() gives a new one: no call of this start, and no cost."""
    from lib import figpasses

    done = row['outcome'] == 'done'
    return {
        'pass': request['pass'],
        **({'kind': request['kind']} if request.get('kind') else {}),
        'items': request['items'],
        'calls': [],
        'usage': reused_usage(name),
        'outcome': row['outcome'],
        'reason': row.get('reason'),
        'reply_text': row.get('reply'),
        'saved': row,
        **({'reply': figpasses.parse(row['reply'])} if done else {}),
    }


def reused_usage(name: str) -> dict[str, Any]:
    return {'cost_usd': 0, 'reused': name}


def changed_requests(back: dict[str, Any], bodies: dict[str, dict[str, Any]]) -> list[str]:
    """The requests whose kept answer was written for another request than the one this start would send. bodies: {request: what it would send}."""
    return [
        number
        for number, row in back['requests'].items()
        if number in bodies and row['body'] != request_sha256(bodies[number])
    ]


def ask_again(folder: str, back: dict[str, Any], numbers: list[str]) -> None:
    """Marks these requests in the kept files, so that the next estimate counts them and the next start sends them."""
    path = os.path.join(folder, back['from'] + '.meta.json')
    meta = json.loads(_read_text(path))
    bodies = {back['requests'][number]['body'] for number in numbers}
    for row in meta['resume']['requests'].values():
        if row['body'] in bodies:
            row.update(state=PENDING, why='it would be asked with other examples now')
    write_atomic(path, _dump(meta))


# ------------------------------------------------------------------ what a person is told
def _plural(number: int, one: str, many: str) -> str:
    return one if number == 1 else many


def summary(back: dict[str, Any], sent: list[str]) -> dict[str, Any]:
    """run.resumed. cost_usd: what the answers used again had cost."""
    return {
        'from': back['from'],
        'started': back['started'],
        'cost_usd': back['cost_usd'],
        'answers': back['complete'],
        'not_asked_again': back['exhausted'],
        'sent': sent,
    }


def going_on_words(back: dict[str, Any], sent: int) -> str:
    """The line before the estimate: the answers used again, the requests not asked a third time, and those that are sent, each counted."""
    used, tried, total = len(back['complete']), len(back['exhausted']), len(back['requests']) + sent
    words = (
        f'going on from the stopped run: {used} of its {total} answers {_plural(used, "is", "are")} used again at no cost ({back["from"]}), and '
        + (
            f'only the {sent} missing request{_plural(sent, " is", "s are")} sent'
            if sent
            else 'nothing is left to send'
        )
    )
    if tried:
        words += (
            f'. {tried} request{_plural(tried, " was", "s were")} asked twice with no usable answer: '
            f'{_plural(tried, "it is", "they are")} not asked again, and a person decides what {_plural(tried, "it was", "they were")} about'
        )
    if back['unknown'] and sent:
        words += (
            f'. {back["unknown"]} request{_plural(back["unknown"], "", "s")} got no answer when the run stopped: the charge is not known, '
            'so the limits count the most it could be'
        )
    return words


def refused_plan(back: dict[str, Any] | None, why: str | None, sent: list[str]) -> dict[str, Any] | None:
    """run.resume_refused: kept answers that this start would pay for again, or None. A start sends nothing until an estimate has shown the same."""
    if not why and not (back and back['lost']):
        return None
    return {'why': why, 'lost': back['lost'] if back else {}, 'from': back['from'] if back else None, 'sent': sent}


def refused_words(refused: dict[str, Any]) -> str:
    """The line before the estimate."""
    if refused['from'] is None:
        return f"the answers kept from the stopped run can't be used again, because {refused['why']}: every request is sent again"
    lost = len(refused['lost'])
    if lost:
        return (
            f"{lost} answer{_plural(lost, '', 's')} kept from the stopped run can't be used again, because "
            f'{" and ".join(sorted(set(refused["lost"].values())))}: {_plural(lost, "it is", "they are")} asked for again'
        )
    return f"the newest answers kept in this folder can't be used, because {refused['why']}: older ones are used ({refused['from']})"


def stop_words(sent: int, worst_usd: float, claude: bool) -> str:
    """Why a start sends nothing yet: it would pay again for something no estimate has shown."""
    most = f'up to ${worst_usd:.2f}' if claude else f'about ${worst_usd:.2f}'
    return (
        f"nothing was sent: answers kept from the stopped run can't be used again (see above), so this start would send {sent} "
        f'request{_plural(sent, "", "s")}, which could cost {most}. This is the new estimate. To go on with it, run the same command again'
    )
