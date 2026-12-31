"""webapp/logs.py: what the app reads from a job's log. These are the lines the command-line tools already print; the
tests pin each one against its source (tests/test_webapp_panel.py), so a wording change breaks a test, not the page.

    review page: http://localhost:8765/       review/server.py, when the review page is up (the URL the panel opens)
    review recorded: …                        review_workorder.py, after Finish (--serve and --reopen)
    ▶ <step>  /  ✓ <step>: 12.3s              run_api.sh's stage() and review/sessions.py's _run(): a step starts / ends
    done: session 4 is the current result …   review_workorder.py, after a re-apply
    session 4 stays open: …                   review_workorder.py, after Ctrl+C on the review page
    refused: …                                review_workorder.py, any refusal (sessions.Refused)
"""

import re

URL = re.compile(r'^review page: (http://localhost:\d+/)\s*$', re.M)
RECORDED = 'review recorded: '
START = re.compile(r'^▶ (.+?)\s*$')
END = re.compile(r'^\s*✓ (.+?): ([0-9.]+s|\d+m [0-9.]+s)\s*$')
DONE = re.compile(r'^done: (.+? is the current result) in ', re.M)
STAYS_OPEN = re.compile(r'^(session \d+) stays open: ', re.M)
SAVED = re.compile(
    r'^saved: (.+? is the current result) in ', re.M
)  # 85a N2: an interrupted save completed, nothing else to apply
REFUSED = re.compile(r'^refused: (.+)$', re.M)


def review_url(text):
    m = URL.search(text)
    return m.group(1) if m else None


def steps(text):
    """[{label, state: done | running, time}] in order. A ▶ line with no ✓ before the next ▶ is a note: done, no time."""
    out = []
    for line in text.splitlines():
        m = START.match(line)
        if m:
            if out and out[-1]['state'] == 'running':
                out[-1]['state'] = 'done'
            out.append({'label': m.group(1), 'state': 'running', 'time': None})
            continue
        m = END.match(line)
        if m:
            hit = next((s for s in reversed(out) if s['label'] == m.group(1)), None)
            if hit:
                hit.update(state='done', time=m.group(2))
            else:
                out.append({'label': m.group(1), 'state': 'done', 'time': m.group(2)})
    return out


PLAIN = {
    'apply': 'applying the decisions',  # also a run with no review (review 25, Note 1)
    'verify': 'checking the result',
    'report': 'writing the report',
    'intake': 'reading and tagging the PDF',
    'audit': 'auditing the PDF',
    'cost estimate': 'estimating the cost',
    'reuse saved reply': 'reading the saved reply',
    'finishing from the saved reply': 'reading the saved reply',  # SAVED_REPLY_ONLY=1
    # every other stage label run_api.sh and review/sessions.py write (Patrick's dakine test, 2026-11-14)
    'OCR language check': 'checking the OCR language',
    'cjk page search': 'looking for pages with Chinese, Japanese or Korean text',  # #211 (review 06 M3): suggest_ocr_lang.py
    'veraPDF on the original': 'checking the original with veraPDF',
    'veraPDF on the original again': 'checking the original with veraPDF again',  # #227: its set of rules has changed
    'no AI call': 'no AI request (a person decides)',
    'page readings via OpenRouter': 'sending pages to the AI for reading',
    'language tags via OpenRouter': 'sending language tags to the AI',
    'review': 'preparing the review page',
    "the previous attempt's reply was complete but could not be read": 'reading the saved reply again',
    'the work order was reviewed by a person': 'starting from the reviewed decisions',
    'every AI request of the previous attempt finished (a later step failed)': 'reusing the finished AI answers',
    "the previous attempt's reply was complete (a later step failed)": 'reusing the finished AI answer',
    'the previous attempt was stopped while its figure requests were being sent': 'resuming the figure requests',
    'the previous attempt was stopped while its additional requests were being sent': 'starting the AI requests again',  # #227: lib/morepasses.py
    'previous attempt logged': 'starting a new AI request after the previous one',
    'the previous AI request got no usable reply': 'making a new AI request (the previous one got no usable reply)',  # #227: its worst case counts
    'the saved reply still cannot be read': 'making a new AI request (the saved reply could not be read)',  # review 08 R1's test
    # #151: run_api.sh's AI_RETRY=1 line ("… (the work order is not decided again)": the note is left out)
    'asking the AI again for the unfinished page readings': 'asking the AI again for the unfinished page readings',
    'asking the AI again for the unfinished language suggestions': 'asking the AI again for the unfinished language suggestions',
}
EDIT_STEPS = (
    (re.compile(r'(?:^|[ /])run_api\.sh |: the edited PDF is already in place'), 'preparing the edited PDF'),
    (
        re.compile(r'^comparing the edited PDF with the file it was made from'),
        'comparing the edited PDF with the file it was made from',
    ),
    (re.compile(r'^AI check of the hand edit'), 'asking the AI to check the edit'),
)
SAVED_LANG = re.compile(r'^language tags: (?:saved decisions|this run\'s own decisions)')  # a replay: no request
FIGURES = re.compile(
    r'^figure request (\d+)(?: of (\d+))?$'
)  # older logs, one line per send: pass 2 is figure request 1
MORE_DONE = re.compile(
    r'^additional requests: (\d+) of (\d+) done$'
)  # #227: what didn't fit into the first request (lib/morepasses.py)
FIGURES_DONE = re.compile(
    r'^figure requests: (\d+) of (\d+) done$'
)  # #135 (parallel requests): one line as sending starts and
# one as each request finishes, counting requests (not passes)
NUMBERED = re.compile(r'^(\d+)[a-z]?/(\d+) ')  # 3/5, and 3b/5 or 3c/5 (the optional steps)

AI_STEP = re.compile(r'^(\S+) via OpenRouter$')
RETRY = 'retry: '  # run_api.sh's AI_RETRY=1 stage labels: "${RETRY:+retry: }…" (#151)


def plain(label):
    """A step's label in plain words: "apply (no model)" → "applying the decisions"; others without their notes
    (a step run_api.sh did not run again reads as the step itself: P13). The AI step names the model the run itself used
    (run_api.sh writes it in the label) by its display name: "3/5 anthropic/claude-sonnet-5.5 via OpenRouter" →
    "sending to the AI (Claude Sonnet 5.5)" (V2, Patrick 2026-11-07)."""
    bare = re.sub(r'\s*\((?:no model|local, no model|no cost)\)', '', NUMBERED.sub('', label)).strip()
    if bare.startswith(RETRY):
        return plain(bare[len(RETRY) :])  # #151: "Ask the AI again"'s stages ("retry: page readings via OpenRouter")
    for rx, words in EDIT_STEPS:  # handedit.py's own lines hold folder paths and a command (blind QA #22)
        if rx.search(label):
            return words
    if SAVED_LANG.match(bare):
        return 'using the saved language tags (no AI request)'  # review 25, Low 1
    d = FIGURES_DONE.match(bare)  # read on the whole label: its count is after the colon (review 02 M4)
    if d:
        return f'sending figures to the AI ({d.group(1)} of {d.group(2)} done)'
    if d := MORE_DONE.match(bare):
        return f'sending the rest of the book to the AI ({d.group(1)} of {d.group(2)} done)'
    core = bare.split(':')[0].strip()
    f = FIGURES.match(core)
    if f:  # "figure request 3 of 4" (passes) → "request 2 of 3" (figure requests)
        n = int(f.group(1)) - 1
        return (
            f'sending figures to the AI (request {n} of {int(f.group(2)) - 1})'
            if f.group(2)
            else f'sending figures to the AI (request {n})'
        )
    m = AI_STEP.match(core)
    if m:
        from .runs import model_words

        return f'sending to the AI ({model_words(m.group(1))})'
    if core in PLAIN:
        return PLAIN[core]
    return PLAIN.get(
        re.sub(r'\s*\(.*\)\s*$', '', core), core
    )  # P13: a reused step reads as the step itself; a note in parentheses left out


def _figure_line(label):
    """Is this ▶ line a figure request's or an additional one's progress ("figure requests: 2 of 4 done", or an older log's "figure request 3 of 4")?"""
    return bool(
        FIGURES_DONE.match(label.strip())
        or MORE_DONE.match(label.strip())
        or FIGURES.match(label.split(':')[0].strip())
    )


STEPS_OF = {'apply': 3, 'review': 3}  # a re-apply's steps: apply, verify, report (review/sessions.py reapply)


def now_step(kind, steps):
    """The step running now, as {words, n, total} ("checking the result", 2 of 3), or None."""
    run = [i for i, s in enumerate(steps) if s['state'] == 'running']
    if kind == 'pin' and not steps:
        return {'words': 're-auditing the run to pin it (free)', 'n': 1, 'total': 1}
    if not run:
        return None
    i = run[-1]
    m = NUMBERED.match(steps[i]['label'])
    if not m and _figure_line(
        steps[i]['label']
    ):  # a figure request line (review 13 L1): the count of the numbered step it
        m = next((m_ for m_ in (NUMBERED.match(s['label']) for s in reversed(steps[:i])) if m_), None)  # belongs to
    if m:
        return {'words': plain(steps[i]['label']), 'n': int(m.group(1)) + 1, 'total': int(m.group(2)) + 1}
    return {'words': plain(steps[i]['label']), 'n': i + 1, 'total': max(STEPS_OF.get(kind, len(steps)), len(steps))}


def outcome(text):
    """The tool's own last word: a refusal, the re-apply's done line, a completed interrupted save, a session left open; else None."""
    for rx, fmt in ((REFUSED, 'refused: {}'), (DONE, 'done: {}'), (SAVED, 'saved: {}'), (STAYS_OPEN, '{} stays open')):
        ms = list(rx.finditer(text))
        if ms:
            return fmt.format(ms[-1].group(1).strip())
    return None


def tail(text, n=15):
    """The last n non-empty lines (the page shows the whole log under "details")."""
    lines = [l for l in text.rstrip('\n').splitlines() if l.strip()]
    return lines[-n:]
