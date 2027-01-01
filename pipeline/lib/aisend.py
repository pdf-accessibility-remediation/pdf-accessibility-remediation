"""lib/aisend.py: one runner for the AI requests of the three paid steps after the work order (#135, parallel requests):
the figure requests (decide.py, lib/figpasses.py), the language step (name_languages.py) and the page readings
(read_pages.py).

    aisend.cap()                                        AI_PARALLEL: requests in flight at once, per book (default 16; 1 = one at a time):
                                                        the figure requests and the page readings
    aisend.language_cap()                               LANGUAGE_PARALLEL: the language step's requests at once, per book
                                                        (default 32), held so that BOOKS_AT_ONCE books send at most
                                                        LANGUAGE_TOTAL (96) at once in all, never below 16 each;
                                                        AI_PARALLEL, as before, when only it is set
    aisend.books_at_once()                              BOOKS_AT_ONCE: books that may be running at the same time (batch_api.sh
                                                        sets it to JOBS, the app to its "Single Runs" setting; default 1)
    aisend.run(jobs, one, cap, on_done, on_stop)        one(job) for every job, at most `cap` at a time, results in job order
    aisend.Budget(limits, planned)                      the money limits a step's retries are checked against, under one lock
    aisend.credit_left(get, api_key)                    the credit that is left, one more of those limits
    aisend.Record(path, data)                           a step's record: every change under one lock, written atomically
    aisend.call(send, body, key, worst, budget, …)      one request with the one retry rule (language step, page readings)
    aisend.openrouter(api_key, timeout)                 the send function the steps pass in (the caller reads the key)
    aisend.post(request, timeout)                       the one place where a paid request goes out, once the gate lets it (lib/sendcheck.py arm)

The retry rule (one for all three steps, from the figure requests' code): a request that fails (an HTTP error, a network
error, no reply in time, or a reply that can't be read) is sent once more, after a pause (60 s after "too many requests"
(429), 20 s otherwise), and only when the retry's worst case fits the room left under every limit the step names (its own
limit, the per-PDF limit and the credit): checked and reserved in one locked step. What a cut-off reply gets is the step's own rule
(figure requests and page readings: once more with twice the room; the language step: its undecided forms, once).

What a failed request may have cost (one rule, also for the work order's requests, lib/firstrequest.py): nothing when it never went out
(NOT_SENT) or when OpenRouter refused it (free()); what the error itself says; else its charge is not known, and it counts at its worst case.

An interruption (Ctrl+C in a terminal run, or any exception while waiting) starts no queued request and waits for no call
already sent (the workers are daemon threads): run() hands the requests in flight to on_stop, which records them at their
worst case (their charge is not known), and raises the exception again (review 02, H3).
"""

import os, json, math, re, ssl, time, queue, socket, threading, urllib.request, urllib.error
from collections.abc import Callable
from http.client import HTTPException
from typing import Any

from lib import costs

DEFAULT_CAP = (
    16  # set from the cap sweep, the batch test and the ceiling test (handoff/137-language-answers-parallel/14, 16, 18)
)
LANGUAGE_DEFAULT_CAP = 32  # #220 (report 08 §5): 32 beat 16 in two pairs of paid runs, identical requests; the language
#   step's requests are long (about 47 s each), so one wave fewer saves about 50 s on a 47-request book
LANGUAGE_TOTAL = 96  # the language step's requests at once across the books running together: the level measured
#   clean with real language requests (branch 137's report 18: 97 at once, no 429 or failure)
LANGUAGE_FLOOR = (
    DEFAULT_CAP  # a book's language requests at once never fall below main's (16) for the 96 total (#220, report 10)
)
PAUSE = {'429': 60}  # seconds before the one retry, by HTTP status; PAUSE_OTHER otherwise
PAUSE_OTHER = 20


def cap(environ=None):
    """AI_PARALLEL as a whole number of at least 1; DEFAULT_CAP when it is not set or not a number."""
    v = (os.environ if environ is None else environ).get('AI_PARALLEL')
    try:
        n = int(str(v).strip()) if v not in (None, '') else DEFAULT_CAP
    except ValueError:
        n = DEFAULT_CAP
    return max(1, n)


def _whole(v, default):
    try:
        n = int(str(v).strip()) if v not in (None, '') else default
    except ValueError:
        n = default
    return max(1, n)


def _given(v):
    """A setting a person gave: present, and not empty or blank."""
    return v is not None and str(v).strip() != ''


def books_at_once(environ=None):
    """BOOKS_AT_ONCE as a whole number of at least 1 (1 when it is not set or not a number): how many books may be running at
    the same time. batch_api.sh sets it to JOBS; the app sets it to its "Single Runs" setting (max_jobs) when a job starts."""
    return _whole((os.environ if environ is None else environ).get('BOOKS_AT_ONCE'), 1)


def language_cap(environ=None):
    """The language step's requests at once for one book: LANGUAGE_PARALLEL (default 32, at least 1), and never more than
    the larger of LANGUAGE_TOTAL // BOOKS_AT_ONCE and LANGUAGE_FLOOR (16, what each book sent before #220). So up to 3
    books at once get 32 each, 4 to 6 get 24 to 16, and above 6 each gets 16, as before: the total stays at or under 96
    whenever a book gets more than 16, and no book gets fewer than before unless LANGUAGE_PARALLEL asks for fewer.
    One exception (review 11 M2): when AI_PARALLEL is set and LANGUAGE_PARALLEL isn't (an empty value counts as not set),
    the language step follows AI_PARALLEL exactly as before #220, cap(): no 96 total and no 16 floor, so a person who set
    AI_PARALLEL=1 or a lower number after a rate limit still gets it here."""
    e = os.environ if environ is None else environ
    if not _given(e.get('LANGUAGE_PARALLEL')) and _given(e.get('AI_PARALLEL')):
        return cap(e)
    return max(
        1,
        min(
            _whole(e.get('LANGUAGE_PARALLEL'), LANGUAGE_DEFAULT_CAP),
            max(LANGUAGE_FLOOR, LANGUAGE_TOTAL // books_at_once(e)),
        ),
    )


def pause(code):
    return PAUSE.get(str(code or ''), PAUSE_OTHER)


_say = threading.Lock()


def locked(say):
    """say() for lines printed from several workers: one line at a time."""

    def f(*a, **k):
        with _say:
            say(*a, **k)

    return f


# ------------------------------------------------------------------ the runner
def run(jobs, one, cap_, on_done=None, on_stop=None):
    """one(job) for each job, at most cap_ at a time on daemon threads; on_done(job, result) runs in the calling thread as
    each finishes (so the caller's record has one writer for finished requests). Returns the results in job order.
    KeyboardInterrupt or any exception while waiting (or raised by one or on_done): no queued job starts, on_stop(jobs
    started and not finished) is called, and the exception is raised again. With cap_ 1 the jobs run in their order."""
    jobs = list(jobs)
    n = len(jobs)
    results = [None] * n
    if not n:
        return results
    todo, out, lock, stop = queue.Queue(), queue.Queue(), threading.Lock(), threading.Event()
    started, finished = set(), set()
    for i in range(n):
        todo.put(i)

    def worker():
        while True:
            with lock:  # take the next job and mark it started in one step: a stop
                if stop.is_set():
                    return  # after this point sees it in flight
                try:
                    i = todo.get_nowait()
                except queue.Empty:
                    return
                started.add(i)
            try:
                out.put((i, one(jobs[i]), None))
            except BaseException as e:
                stop.set()
                out.put((i, None, e))  # no worker takes another job: the run is stopping

    threads = [threading.Thread(target=worker, daemon=True, name=f'aisend-{k}') for k in range(min(max(1, cap_), n))]
    try:
        for t in threads:
            t.start()  # inside the try: an interruption while they start stops them too
        got = 0
        while got < n:
            try:
                i, r, e = out.get(timeout=0.25)  # a short wait keeps Ctrl+C prompt in the calling thread
            except queue.Empty:
                continue
            got += 1
            with lock:
                finished.add(i)
            if e is not None:
                raise e
            results[i] = r
            if on_done:
                on_done(jobs[i], r)
    except BaseException:
        with lock:
            stop.set()
            flying = [jobs[i] for i in sorted(started - finished)]
        if on_stop:
            on_stop(flying)
        raise
    return results


# ------------------------------------------------------------------ money
class Budget:
    """A step's money limits for its retries (review 02, M1). limits: {name: (cap or None, spent before this step)};
    planned: {request key: worst case reserved and not yet charged}; spent: what this step's calls have cost (a call whose
    charge is not known counts its worst case). Every read and change is under one lock; a reservation leaves `planned`
    and joins `spent` once, when its call comes back (settle)."""

    def __init__(self, limits, planned=None):
        self.limits = dict(limits)
        self.planned = dict(planned or {})
        self.spent = 0.0
        self.lock = threading.Lock()

    def _room(self, name, free=0.0):
        c, base = self.limits[name]
        return None if c is None else c - base - self.spent - (sum(self.planned.values()) - free)

    def room(self, names=None):
        with self.lock:
            rs = [r for r in (self._room(k) for k in (names or self.limits)) if r is not None]
        return min(rs) if rs else None

    def settle(self, key, cost):
        """A call of `key` came back: its reservation is released and its cost (the worst case when not known) is spent."""
        with self.lock:
            self.planned.pop(key, None)
            self.spent += float(cost or 0)

    def release(self, key):
        with self.lock:
            self.planned.pop(key, None)

    def try_reserve(self, key, worst, names=None, call_cap=None):
        """Reserve `worst` for key's next call when every named limit (all by default) has room for it, the key's own
        reservation freed first: (True, None), or (False, the limit's name, or 'call' over call_cap). One locked step."""
        with self.lock:
            if call_cap is not None and worst > call_cap:
                return False, 'call'
            free = self.planned.get(key, 0.0)
            for k in names or self.limits:
                r = self._room(k, free)
                if r is not None and r < worst:
                    return False, k
            self.planned[key] = float(worst)
            return True, None


def credit_left(get: Callable[..., Any], api_key: str) -> float | None:
    """The credit that OpenRouter reports: the smaller of what the key's limit and the account's balance leave, as decide.py and the app
    work it out (costs.credit_left); None when neither is known. get(url, key): the step's own GET.
    A step gives it to its Budget as the limit 'credit', with nothing spent before it: what was charged is off it already. A
    second try then goes out only when the credit has room for it, beside what the step has spent and has still to send."""
    amounts, answers = {}, {}
    for name, amount in (
        ('key', lambda d: d.get('limit_remaining')),
        ('credits', lambda d: d['total_credits'] - d['total_usage']),
    ):
        try:
            answer = get(f'https://openrouter.ai/api/v1/{name}', api_key).get('data', {})
            left = amount(answer)
            answers[name] = answer  # kept without a limit too: it says who is billed
            if left is not None:
                amounts[name] = float(left)
        except (OSError, HTTPException, ValueError, LookupError, TypeError, AttributeError):
            pass  # not answered, or not in this form: the other one still counts
    return costs.credit_left(amounts, answers)


# ------------------------------------------------------------------ records
class Record:
    """A step's record, owned by one lock (review 02, M1): every change goes through change(fn), which runs fn on the dict
    and writes it atomically (a temporary file, then os.replace), so replies arriving together can't cut the file or lose
    a change. The lock is not re-entrant: fn never calls change or read."""

    def __init__(self, path, data):
        self.path, self.data, self.lock, self.closed = path, data, threading.Lock(), False

    def _write(self):
        tmp = f'{self.path}.tmp{os.getpid()}'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def change(self, fn=None):
        with self.lock:
            if self.closed:
                return None  # after an interruption: a call still running changes nothing
            r = fn(self.data) if fn else None
            self._write()
            return r

    def close(self, fn=None):
        """The last change (an interruption's record of what was in flight); every later change is ignored."""
        with self.lock:
            if self.closed:
                return
            if fn:
                fn(self.data)
            self._write()
            self.closed = True

    def read(self, fn):
        with self.lock:
            return fn(self.data)


def stopped(entries, why='in flight when the run was interrupted; any charge is not known'):
    """The in-flight entries a stop leaves: each kept with its worst case, never as money spent."""
    return [{**e, 'stopped': True, 'note': why} for e in entries]


# ------------------------------------------------------------------ what a request cost
# the errors that come before the request itself goes out: no address, no connection, no certificate to trust
NOT_SENT = (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError)
WAIT_OVER = ('408', '499')  # these 4xx say that the wait was over, not that the request was refused


def reported_cost(usage: Any) -> float | None:
    """The cost that a usage names, or None when it names none that can be used."""
    cost = costs.reply_cost(usage)
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        return None
    return cost


def rounded_up(amount: float) -> float:
    """An amount that is not known or still reserved, as a record keeps it: in millionths of a dollar, which is what lib/costs.py and
    lib/requestbudget.py read. Never less than the amount, so none becomes 0; 0 stays 0."""
    kept = round(amount, 6)
    return kept if kept >= amount else round(kept + 1e-6, 6)


def usage_in(body: dict[str, Any]) -> dict[str, Any]:
    """The usage that an error reports: beside it, in it or in its metadata."""
    error = body.get('error') if isinstance(body.get('error'), dict) else {}
    for place in (body, error, error.get('metadata')):
        if isinstance(place, dict) and isinstance(place.get('usage'), dict) and place['usage']:
            return place['usage']
    return {}


def free(code: Any, usage: dict[str, Any]) -> bool:
    """Whether an error that names no cost is a refusal, which costs nothing: a 4xx, and no token counted."""
    refused = re.fullmatch(r'4\d\d', str(code)) and str(code) not in WAIT_OVER
    return bool(refused) and not usage.get('prompt_tokens') and not usage.get('completion_tokens')


# ------------------------------------------------------------------ the one place where a paid request goes out
HELD = (
    'held'  # the code of a request that the gate stopped: it never went out, so it costs nothing and isn't sent again
)


class Held(Exception):
    """The gate stopped the request. Its text says why, in a few words for a record."""


_gate: Callable[[], str | None] | None = None


def arm(gate: Callable[[], str | None] | None) -> None:
    """gate(): None when a request may go out now, else why not. Asked right before each one. Set by lib/sendcheck.py."""
    global _gate
    _gate = gate


def own_limits() -> None:
    """For a developer's tool, which has no approved PDF and no batch: it keeps its own limits."""
    arm(lambda: None)


def chat_request(api_key: str, body: dict[str, Any]) -> urllib.request.Request:
    return urllib.request.Request(
        'https://openrouter.ai/api/v1/chat/completions',
        data=json.dumps(body).encode(),
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'X-Title': 'UH PDF remediation prototype',
        },
    )


def post(request: urllib.request.Request, timeout: float) -> Any:
    """Every paid request of the app and the scripts goes out here, first or sent again, from whichever worker. Without a gate none does."""
    if _gate is None:
        raise RuntimeError('no AI request may go out before lib/sendcheck.py was asked (sendcheck.arm)')
    if why := _gate():
        raise Held(why)
    return urllib.request.urlopen(request, timeout=timeout)


# ------------------------------------------------------------------ one request with the retry rule
def _http_error(error: urllib.error.HTTPError) -> dict[str, Any]:
    """send()'s answer for an error in place of a reply. `usage`: what it says it cost. `broke`: its text broke off, so it says nothing."""
    try:
        text = error.read().decode('utf-8', 'replace')
    except (OSError, HTTPException) as broken:
        return {'resp': None, 'code': error.code, 'message': '', 'broke': type(broken).__name__}
    try:
        body = json.loads(text)
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        return {'resp': None, 'code': error.code, 'message': text[:300]}
    inner = body.get('error')
    message = inner.get('message') if isinstance(inner, dict) else inner
    usage = usage_in(body)
    return {'resp': None, 'code': error.code, 'message': message, **({'usage': usage} if usage else {})}


def openrouter(api_key, timeout):
    """send(body) -> {'resp', 'code', 'message', 'usage', 'timeout', 'broke', 'seconds'}: one POST to OpenRouter's chat completions. code
    'network' or HELD: it never went out. timeout: it was sent, or may have been, and no reply came back."""

    def send(body):
        rq = chat_request(api_key, body)
        t0 = time.time()
        try:
            with post(rq, timeout) as r_:
                return {'resp': json.load(r_), 'seconds': round(time.time() - t0, 1)}
        except Held as e:
            return {'resp': None, 'code': HELD, 'message': str(e), 'seconds': 0}
        except urllib.error.HTTPError as e:
            return {**_http_error(e), 'seconds': round(time.time() - t0, 1)}
        except (OSError, HTTPException, ValueError, RecursionError) as e:
            seconds = round(time.time() - t0, 1)
            reason = getattr(e, 'reason', e)  # urllib wraps what happened before the reply in a URLError
            if isinstance(reason, TimeoutError):
                return {'resp': None, 'timeout': True, 'seconds': seconds}
            if isinstance(reason, NOT_SENT):
                return {'resp': None, 'code': 'network', 'message': str(reason), 'seconds': seconds}
            # the connection broke while the request went out or the reply came in, or the reply isn't JSON: it may have been charged
            broke = type(reason if isinstance(reason, BaseException) else e).__name__
            return {'resp': None, 'timeout': True, 'broke': broke, 'seconds': seconds}

    return send


def failed_reply(resp):
    """A 200 reply that is a failure, never an answer: an error object beside the choices, one inside the first choice,
    or finish_reason "error" (OpenRouter's word for a provider failing mid-reply). Returns {code, message}, or None."""
    if not isinstance(resp, dict) or not resp.get('choices'):
        return None
    ch = resp['choices'][0] if isinstance(resp['choices'][0], dict) else {}
    er = resp.get('error') or ch.get('error')
    if er or ch.get('finish_reason') == 'error':
        er = er if isinstance(er, dict) else {'message': str(er or '')}
        return {
            'code': str(er.get('code') or 'error'),
            'message': str(er.get('message') or 'the AI service reported an error in its reply'),
        }
    return None


def _read_call(out, worst):
    """One call's outcome: {usage, cost, finish, text, error?, worst_usd?} from a send() result."""
    resp = out.get('resp')
    u = (resp or {}).get('usage') or out.get('usage') or usage_in(resp or {})
    c = {
        'seconds': out.get('seconds'),
        'cost': reported_cost(u),
        'input_tokens': u.get('prompt_tokens'),
        'output_tokens': u.get('completion_tokens'),
    }
    if out.get('timeout'):
        why = 'the reply broke off or could not be read' if out.get('broke') else 'no reply in time'
        cause = {'cause': out['broke']} if out.get('broke') else {}
        said = {'code': 'timeout', 'message': f'{why}; any charge is not known', **cause}
        c.update(error=said, worst_usd=rounded_up(worst))
        return c
    if resp is None or not (resp.get('choices') or []) or failed_reply(resp):
        er = failed_reply(resp) or (resp or {}).get('error') or {}
        c['error'] = {
            'code': str(out.get('code') or er.get('code') or '?'),
            'message': str(out.get('message') or er.get('message') or '')[:300],
        }
        code = c['error']['code']
        if c['cost'] is None and code not in ('network', HELD) and (out.get('broke') or not free(code, u)):
            c['worst_usd'] = rounded_up(worst)  # its charge is not known
        return c
    ch = resp['choices'][0]
    text = (ch.get('message') or {}).get('content') or ''
    if isinstance(text, list):
        text = ''.join(p.get('text', '') for p in text)
    c.update(finish=ch.get('finish_reason'), text=text)
    if c['cost'] is None:
        c['worst_usd'] = rounded_up(worst)  # an answer that doesn't say what it cost
    return c


def call(
    send,
    body,
    key,
    worst,
    budget,
    *,
    label,
    say=print,
    sleep=None,
    readable=None,
    names=None,
    on_retry=None,
    retry=True,
):
    """Send body (key: its reservation in budget, reserved before the call by the step's up-front check); once more after a
    failure or an unreadable reply (readable(text) False), after pause(), when budget.try_reserve has room for `worst`
    under every named limit. Each call settles its reservation once: its reported cost, or its worst case when its charge
    is not known (no reply in time, one that broke off or could not be read, a server error or an answer that names no cost). Each call records sent_at and finished_at (epoch seconds). Returns {'calls': [...], 'final': the last call, 'cost_usd': known cost,
    in millionths of a dollar and never less than it was, 'worst_usd': unknown charges at their worst case}. retry=False: one call, never
    sent again (a doubled retry)."""
    from lib import requestbudget  # here, because it imports this file

    sleep = sleep or time.sleep
    calls = []
    known = unknown = 0.0
    for attempt in (1, 2) if retry else (1,):
        t0 = time.time()
        out = send(body)
        t1 = time.time()
        try:
            c = _read_call(out, worst)
        except (
            AttributeError,
            TypeError,
            KeyError,
            IndexError,
        ) as e:  # JSON, but not a reply's form (a list, a text): it counts like one that broke off
            c = _read_call({'timeout': True, 'broke': type(e).__name__, 'seconds': out.get('seconds')}, worst)
        c.update(attempt=attempt, sent_at=round(t0, 3), finished_at=round(t1, 3))  # wall clock (epoch s):
        # comparable across processes, so the requests out at once can be counted over several PDFs run side by side
        if 'worst_usd' in c:  # its charge is not known, however small it could be
            unknown += c['worst_usd']  # as kept, so that the total is the sum of its calls
            budget.settle(key, worst)
        else:
            known += float(c.get('cost') or 0)
            budget.settle(key, c.get('cost'))
        calls.append(c)
        failed = 'error' in c or (
            c.get('finish') != 'length' and readable is not None and not readable(c.get('text') or '')
        )
        held = out.get('code') == HELD
        if held:  # it never went out, so it was sent at no time
            del c['sent_at'], c['finished_at']
        if not failed or attempt == 2 or not retry or held:
            break
        why = (
            (c['error']['message'] or f'OpenRouter {c["error"]["code"]}')
            if 'error' in c
            else 'the reply could not be read'
        )
        ok, no = budget.try_reserve(key, worst, names)
        if not ok:
            c['why'] = f'{why}; not sent again: the {no} limit has no room for it'
            say(f'  {label}: {c["why"]}')
            break
        wait = pause(c.get('error', {}).get('code'))
        c['why'] = f'{why}; sent once more after {wait} s'
        if on_retry:
            on_retry(key, known, unknown + worst)
        say(f'  {label}: {why}; trying once more in {wait} s')
        sleep(wait)
    paid = requestbudget.rounded_up(known)
    return {'calls': calls, 'final': calls[-1], 'cost_usd': paid, 'worst_usd': round(unknown, 6)}
