"""webapp/failures.py: why a run stopped, in plain words, and what the person can do (#45, requirement 4; 01 §3.4 as
amended by 03 §9). A table keyed by step (03 §11): each row has its matcher, the source text it matches pinned by a test
against the tool that prints it (tests/test_failures.py), a headline and a meaning in plain words, what the person can
do, and the buttons. A new paid step adds rows, not branches.

    explain(s, R, job) → {code, step, headline, heading (as the card shows it), meaning, todo, next: [estimate | retry | dismiss], details} or None

The headline, meaning and todo never quote a tool's words (03 §9): those, and any command, are only in "Details", for
the app's developers, with the step, the exit code, the tool's own error line, the record that holds it, and where
the full log is. No other log lines. Steps come from run_api.sh's own "▶ N/5 …" lines; intake's stops from
_intake/intake.json (status and summary); the AI call's from run.json (error, finish_reason) and its log line.
"""

import os, re, json
from . import jobs, runmeta as RM
from lib import costread, damage
from lib.staffwords import ADD_CREDIT, CHARGES, PERSISTS, REPORT


def _load(p):
    try:
        return json.load(open(p, encoding='utf-8'))
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------ the context a row looks at
STEP_OF = (
    ('0/5 intake', 'intake'),
    ('1/5 ', 'audit'),
    ('2/5 cost estimate', 'estimate'),
    ('2/5 reuse saved reply', 'call'),
    ('2/5 the earlier', 'call'),
    ('2/5 the previous', 'call'),
    ('3/5 ', 'call'),
    ('review:', 'review'),
    ('4/5 apply', 'apply'),
    ('4/5 verify', 'apply'),
    ('5/5 report', 'apply'),
    ('asking the AI again', 'retry'),
    ('retry: ', 'retry'),
    ('retry: review', 'review'),
)  # #151: "Ask the AI again" (run_api.sh AI_RETRY=1)
STEP_WORDS = {
    'start': 'starting the run',
    'intake': 'reading and tagging the PDF (intake)',
    'audit': 'auditing the PDF',
    'estimate': 'estimating the cost',
    'call': 'the AI request',
    'review': 'preparing the review page',
    'apply': 'applying, checking or writing the report',
    'batch': 'the batch',
    'app': 'the app',
    'retry': 'asking the AI again',
}
# where a run stopped, after "Stopped" or "It stopped" (blind QA #16)
STOPPED_AT = {
    'intake': 'while reading and tagging the PDF',
    'audit': 'while checking the PDF',
    'estimate': 'at the cost estimate',
    'call': 'at the AI request',
    'review': 'while preparing the review page',
    'apply': 'while applying the decisions, checking the result or writing the report',
    'retry': 'while asking the AI again',
}
# lib/replay.py's refusals of a saved reply: `refusing <command>: <why>` (its reason(): "saved replies: …", a damaged file, a missing field)
REPLY_REFUSED = re.compile(
    r'^refusing [a-z-]+: (?:saved replies: |the saved files are incomplete: |.* is damaged: )', re.M
)
REPLY_MISFIT = "the saved reply doesn't fit this PDF"


def stop_step(text):
    """The step a log had reached (a STEP_WORDS key), from its ▶ lines; a refused saved reply is the AI request's."""
    if REPLY_REFUSED.search(text):
        return 'call'
    step = 'start'
    for m in re.finditer(r'^▶ (.+?)\s*$', text, re.M):
        for pre, st in STEP_OF:
            if m.group(1).startswith(pre):
                step = st
    return step


def stop_reason(text, kind=None):
    """A failed job in one sentence, from its log alone: "It stopped at the AI request: the saved reply doesn't fit this PDF." None when the
    log names no step. Where the page has no card of its own for a changed PDF (a hand edit's check, and `kind` ocr-lang), the next step is here too."""
    if refused := refusal(text):
        code, said, steps = refused[0], refused[5], refused[6]
        return (
            f'{said} {steps}'
            if code in ('P7', 'P8', 'P10', 'P11', 'P13e', 'P13q', 'P14')
            or (kind == 'ocr-lang' and code in ('P1', 'P6', 'P13'))
            else said
        )
    at = STOPPED_AT.get(stop_step(text))
    if kind == 'review' and stop_step(text) == 'review':  # review/prepared.py was ended before it could say why
        return f'It stopped {at}. To continue, select "Open the review page" again. {PERSISTS}'
    return (
        None if not at else f'It stopped {at}: {REPLY_MISFIT}.' if REPLY_REFUSED.search(text) else f'It stopped {at}.'
    )


def context(s, R, job, log=None):
    if log:
        text = open(log, encoding='utf-8', errors='replace').read(4 * 1024 * 1024)
    else:
        text = jobs.read_log(s['jobs'], job['id'], 0, 4 * 1024 * 1024)[0] if job else ''
    started = [m.group(1) for m in re.finditer(r'^▶ (.+?)\s*$', text, re.M)]
    step = stop_step(text)
    intake = RM.intake(R)
    run = RM.record(os.path.join(R, 'run.json'))
    env = (job or {}).get('env_set') or {}
    return {
        'job': job or {},
        'text': text,
        'step': step,
        'started': started,
        'intake': intake,
        'run': run,
        'env': env,
        'R': R,
        'log': log,
        'exit': (job or {}).get('exit'),
        'status': (job or {}).get('status'),
    }


def _line(c, pat):
    """The last log line holding pat (a tool's own error line, for "Details")."""
    hits = [l.strip() for l in c['text'].splitlines() if pat in l]
    return hits[-1][:400] if hits else None


def _tb(c):
    """A crash's last line (the exception) and the pipeline file it came from."""
    if 'Traceback (most recent call last)' not in c['text']:
        return None
    tail = c['text'].split('Traceback (most recent call last)')[-1].strip().splitlines()
    files = re.findall(r'File "([^"]+)", line (\d+)', '\n'.join(tail))
    where = next(
        (f'{os.path.basename(f)}:{n}' for f, n in reversed(files) if '/pipeline/' in f or not f.startswith('/')), None
    )
    return (tail[-1].strip()[:300] if tail else 'an error') + (f' ({where})' if where else '')


def _rerun(R):
    from . import newrun

    return newrun.retry_kind(R) == 'rerun'


def has(pat):
    return lambda c: pat in c['text']


def summ(*pats):
    return lambda c: c['intake'].get('status') in ('stopped', 'failed') and any(
        str(c['intake'].get('summary') or '').startswith(p) or p in str(c['intake'].get('summary') or '') for p in pats
    )


def flagged(name):
    return lambda c: c['intake'].get('status') == 'stopped' and any(
        name in str(f.get('what') if isinstance(f, dict) else f) for f in c['intake'].get('flags') or []
    )


def at(step, pred):
    return lambda c: c['step'] == step and pred(c)


REFUSED = r'^(?:refused(?: before any AI request)?|stopped|could not start): '


def ended_with(text, pat):
    """Whether a refusal whose line holds pat ended the run: a step that goes on without the AI's answer prints one too, and the run continues."""
    found = [m for m in re.finditer(REFUSED + r'.*$', text, re.M) if re.search(pat, m.group())]
    rest = text[found[-1].end() :] if found else ''
    return bool(found) and not re.search(r'^▶ |goes on without them', rest, re.M)


def refused_with(pat):
    return lambda c: c['status'] == 'failed' and ended_with(c['text'], pat)


COSTS_DAMAGED = r'The saved cost records? of .* (?:is|are) damaged: '
COSTS_REFUSED = refused_with(COSTS_DAMAGED)

REPORT_IT = f'{REPORT} "Details" says what happened.'

# ------------------------------------------------------------------ the table, in the order rows are tried (first match wins)
# (code, step, matcher, (source file, pinned text) or None, headline, meaning, todo, next buttons, details' command or None)
RETRY_TODO = 'Select "Get a new estimate", then "Ask the AI again", or select "Review without the missing suggestions".'
# the AI's check of a hand edit (webapp/spend.py says the first at the click too)
EDITED_PDF = damage.Message(
    "The edited PDF isn't the one that was brought back.",
    'The edited PDF of this run was changed or moved after it was brought back. Nothing was sent to the AI service.',
    f'To continue, open the run that it was made from, select "Bring back an edited PDF", and choose your edited PDF again. {PERSISTS}',
)
OTHER_REQUEST = damage.Message(
    "The request isn't the one that was approved.",
    'What would be sent to the AI service changed after the cost was approved. Nothing was sent.',
    f'To continue, select "Get a new estimate", then start the request again. {PERSISTS}',
)
# a paid step whose turn came, when it no longer fitted beside the other waiting and running ones (webapp/sharedmoney.py)
OVER_BATCH = r"left within the batch's limit of"
OVER_CREDIT = r'of credit left beside the other jobs'
AMOUNT_UNREAD = r"approved amount.* can't be read"
NOT_ENOUGH = 'The credit left is no longer enough for this step together with the others that are waiting or running. Nothing was sent to the AI service.'
NO_AMOUNT = "The approved amount of an AI request couldn't be read, so the app couldn't check the limits. Nothing was sent to the AI service."


# a file that changed between two requests of a step (lib/sendcheck.py Gate): what was sent before it stays
NO_MORE = r'no more AI requests are sent'
NO_MORE_LINE = ('lib/sendcheck.py', 'stopped: no more AI requests are sent.')
KEPT = 'The AI requests sent before that are kept with their cost, and no more were sent.'
# lib/booklist.py usable(). The app removes these characters from an uploaded file's name (webapp/books.py clean_upload_name)
UNUSABLE_NAME = r"a batch can't use a file name, folder name or short name with"
A_NAME = damage.Message(
    "A PDF has a name that a batch can't use.",
    f'The name of a PDF in this batch, or of its folder, has a tab, a line break or another invisible character. {damage.NOTHING}',
    f"To continue, upload the batch's PDFs again and start a new batch. {damage.CHARGED_AGAIN} {PERSISTS}",
)


def _retry_job(pat):
    return lambda c: c['job'].get('kind') == 'ai-retry' and refused_with(pat)(c)


ROWS = [
    # --- a check that ended the run between two AI requests. Before the checks below, whose words the same line holds
    (
        'P13e',
        'start',
        refused_with(NO_MORE + r'.*the edited PDF (?:changed after|is no longer in its place)'),
        NO_MORE_LINE,
        'The edited PDF changed during this step.',
        f'The edited PDF of this run was changed or moved while the AI was being asked. {KEPT}',
        EDITED_PDF.steps,
        [],
        None,
    ),
    (
        'P13q',
        'start',
        refused_with(NO_MORE + r'.*changed after the cost was approved'),
        NO_MORE_LINE,
        'The request changed during this step.',
        f'What would be sent to the AI service changed while the AI was being asked. {KEPT}',
        OTHER_REQUEST.steps,
        [],
        None,
    ),
    (
        'P13c',
        'start',
        refused_with(NO_MORE + '.*' + COSTS_DAMAGED),
        NO_MORE_LINE,
        "The saved costs couldn't be read.",
        f"A saved cost record was damaged while the AI was being asked, so the cost limits couldn't be checked. {KEPT}",
        f'Select "Get a new estimate". {PERSISTS}',
        ['estimate'],
        None,
    ),
    (
        'P13',
        'start',
        refused_with(NO_MORE),
        NO_MORE_LINE,
        'The PDF changed during this step.',
        f'The file of this PDF was replaced or moved while the AI was being asked. {KEPT}',
        f'To continue, {damage.NEW_RUN} {PERSISTS}',
        [],
        None,
    ),
    # --- a check that ended the run before anything was sent (run_api.sh, batch_api.sh, lib/sendcheck.py, and the app's own right before the start)
    (
        'P14',
        'start',
        refused_with(UNUSABLE_NAME),
        ('lib/booklist.py', "a batch can't use a file name, folder name or short name with"),
        *A_NAME,
        [],
        None,
    ),
    (
        'P1',
        'start',
        refused_with(r'changed after it was approved'),
        ('lib/sendcheck.py', 'changed after it was approved'),
        "The PDF isn't the one that was approved.",
        'The file of this PDF was replaced after the start was approved. Nothing was sent to the AI service for the new file.',
        f'To continue, {damage.NEW_RUN} {PERSISTS}',
        [],
        None,
    ),
    (
        'P7',
        'start',
        refused_with(r'the edited PDF (?:changed after|is no longer in its place)'),
        ('lib/sendcheck.py', 'the edited PDF '),
        *EDITED_PDF,
        [],
        None,
    ),
    (
        'P8',
        'start',
        refused_with(r'changed after the cost was approved'),
        ('lib/sendcheck.py', 'changed after the cost was approved'),
        *OTHER_REQUEST,
        [],
        None,
    ),
    (
        'P6',
        'start',
        refused_with(r': no such PDF: '),
        ('webapp/stillapproved.py', 'no such PDF: '),
        "The PDF's file couldn't be found.",
        'The PDF this run was started from is no longer in its place. Nothing was sent to the AI service.',
        f'To continue, {damage.NEW_RUN} {PERSISTS}',
        [],
        None,
    ),
    (
        'P2',
        'start',
        refused_with(r'answers for one file are never used for another|work order was written for a different file'),
        ('lib/savedreply.py', "The AI's answers for one file are never used for another."),
        "The AI's saved answers are for another file.",
        "This run's PDF isn't the one that the saved answers were made for, or the run doesn't say which one it was. Nothing was sent to the AI service.",
        f'To continue, {damage.NEW_RUN} {PERSISTS}',
        [],
        None,
    ),
    (
        'P3',
        'start',
        refused_with(r"can't be finished from"),
        ('lib/savedreply.py', "so this PDF can't be finished from a saved reply"),
        "This PDF can't be finished from the AI's saved reply.",
        "The saved reply is incomplete or can't be used. Nothing was sent to the AI service.",
        f'To continue, {damage.NEW_RUN} {PERSISTS}',
        [],
        None,
    ),
    (
        'P4',
        'start',
        refused_with(r"can't be kept"),
        ('lib/costread.py', "a damaged file of costs can't be kept under another name"),
        "The PDF's saved cost record couldn't be copied.",
        'The app keeps a copy of a damaged cost record before it goes on. Nothing was sent or changed.',
        f'Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
    (
        'P12',
        'review',
        refused_with(r'the record of the language suggestions is damaged'),
        ('lib/langrecord.py', 'the record of the language suggestions is damaged'),
        "The review page can't be opened.",
        "Both saved records of this PDF's language step are damaged, so the app can't tell whether any word forms were left out. Nothing was changed.",
        f'To continue, {damage.NEW_RUN} {PERSISTS}',
        [],
        None,
    ),
    (
        'P9',
        'retry',
        refused_with(OVER_BATCH),
        ('webapp/sharedmoney.py', "left within the batch's limit of "),
        'The batch limit has no room for this step.',
        "What is left of the batch's limit is less than this step could cost. Nothing was sent to the AI service.",
        'Raise the limit on the Settings page, then select "Ask the AI again". You can also select "Review without the missing suggestions".',
        [],
        None,
    ),
    (
        'P10r',
        'retry',
        _retry_job(OVER_CREDIT),
        ('webapp/sharedmoney.py', 'of credit left beside the other jobs'),
        "There isn't enough credit for this step.",
        NOT_ENOUGH,
        f'{ADD_CREDIT} Then select "Ask the AI again". You can also select "Review without the missing suggestions".',
        [],
        None,
    ),
    (
        'P10',
        'start',
        refused_with(OVER_CREDIT),
        ('webapp/sharedmoney.py', 'of credit left beside the other jobs'),
        "There isn't enough credit for this step.",
        NOT_ENOUGH,
        f'{ADD_CREDIT} Then select "Get a new estimate".',
        ['estimate'],
        None,
    ),
    (
        'P11r',
        'retry',
        _retry_job(AMOUNT_UNREAD),
        ('webapp/sharedmoney.py', "approved amount can't be read"),
        "An approved amount couldn't be read.",
        NO_AMOUNT,
        RETRY_TODO,
        [],
        None,
    ),
    (
        'P11',
        'start',
        refused_with(AMOUNT_UNREAD),
        ('webapp/sharedmoney.py', "approved amount can't be read"),
        "An approved amount couldn't be read.",
        NO_AMOUNT,
        f'Select "Get a new estimate". {PERSISTS}',
        ['estimate'],
        None,
    ),
    (
        'P5r',
        'retry',
        lambda c: str(c['job'].get('kind')).startswith('ai-retry') and COSTS_REFUSED(c),
        ('lib/damage.py', 'The saved cost record of this PDF is damaged: '),
        "The saved costs couldn't be read.",
        "A saved cost record was damaged when this step started, so the cost limits couldn't be checked. Nothing was sent to the AI service.",
        RETRY_TODO,
        [],
        None,
    ),
    (
        'P5',
        'start',
        lambda c: COSTS_REFUSED(c),
        ('lib/damage.py', 'The saved cost record of this PDF is damaged: '),
        "The saved costs couldn't be read.",
        "A saved cost record was damaged when this step started, so the cost limits couldn't be checked. Nothing was sent to the AI service.",
        f'Select "Get a new estimate". {PERSISTS}',
        ['estimate'],
        None,
    ),
    # --- #151: "Ask the AI again" and its estimate, on a run held at its review stop (the card's own buttons, no `next`)
    (
        'R2',
        'retry',
        lambda c: c['job'].get('kind') == 'ai-retry' and c['status'] == 'interrupted',
        None,
        'Asking the AI again stopped before it finished.',
        'The computer restarted or the job was stopped. The suggestions that finished are kept; '
        "it isn't known whether the request in progress was charged.",
        RETRY_TODO,
        [],
        None,
    ),
    (
        'R1',
        'retry',
        lambda c: c['job'].get('kind') == 'ai-retry',
        None,
        'Asking the AI again stopped with an error.',
        'The suggestions that finished are kept. Whether anything was charged is in "Details".',
        RETRY_TODO,
        [],
        None,
    ),
    (
        'R3',
        'retry',
        lambda c: c['job'].get('kind') == 'ai-retry-estimate',
        None,
        "The new estimate couldn't be made.",
        'Nothing was sent to the AI service.',
        f'Select "Get a new estimate" to try again. {PERSISTS}',
        [],
        None,
    ),
    # --- the run was interrupted (job status): what is left is read from disk
    (
        'I3',
        'interrupted',
        lambda c: c['status'] == 'interrupted' and _rerun(c['R']),
        None,  # one source for "costs nothing" (05 M3)
        'The run stopped before it finished.',
        "The computer restarted or the run was stopped. The AI's reply is saved, so continuing costs nothing.",
        'Select "Try again": the saved reply is used again.',
        ['retry'],
        None,
    ),
    (
        'I2',
        'interrupted',
        lambda c: c['status'] == 'interrupted' and c['step'] == 'call',
        None,
        'The run stopped during the AI request.',
        "The computer restarted or the run was stopped while the AI request was being made. It isn't known whether the request was charged.",
        f'{CHARGES} To continue, select "Get a new estimate", then "Start remediation" again.',
        ['estimate'],
        None,
    ),
    (
        'I1',
        'interrupted',
        lambda c: c['status'] == 'interrupted',
        None,
        'The run stopped before it finished.',
        'The computer restarted or the run was stopped before the AI request. Nothing was sent.',
        'Select "Try again": the steps already done are reused.',
        ['retry'],
        None,
    ),
    # --- run_api.sh before the pipeline (log only)
    (
        'B7',
        'start',
        has('MAX_USD must be a number of dollars'),
        ('run_api.sh', '$v must be a number of dollars'),
        "The app sent a cost limit the run couldn't read.",
        'Nothing was sent to the AI service.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'B1',
        'start',
        lambda c: re.search(
            r'^(?!stopped: ).*no such PDF: ', c['text'], re.M
        ),  # not NO_MORE's line, after which a run can go on
        ('run_api.sh', 'no such PDF: '),
        "The book's file couldn't be found.",
        'The PDF this run was started from is no longer where it was. Nothing was sent.',
        'Add the book again from the home page, then start a new run.',
        [],
        None,
    ),
    (
        'B2',
        'start',
        lambda c: 'missing Python libraries' in c['text'] or 'veraPDF is needed for the WCAG checks' in c['text'],
        ('run_api.sh', 'veraPDF is needed for the WCAG checks'),
        "The app's tools are not set up.",
        'A tool every run needs is missing. Nothing was sent.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'B3',
        'start',
        has('already holds a finished run'),
        ('run_api.sh', 'already holds a finished run'),
        'This run has already finished.',
        'Its result is on its run page.',
        'Open the run from the home page.',
        [],
        None,
    ),
    (
        'B4',
        'start',
        has('is waiting for a review. Finish it first'),
        ('run_api.sh', 'is waiting for a review. Finish it first'),
        "The AI's decisions are waiting for a review.",
        'Nothing has been applied yet.',
        'Reload this page: it offers "Open the review page".',
        [],
        None,
    ),
    (
        'S1',
        'call',
        lambda c: bool(REPLY_REFUSED.search(c['text'])),
        ('lib/replay.py', "sys.exit(f'refusing {command}: {reason(exc)}')"),  # blind QA #16
        REPLY_MISFIT[0].upper() + REPLY_MISFIT[1:] + '.',
        'It was made for another PDF, or its files are incomplete or were changed. Nothing was sent to the AI service.',
        'Start a new run of the book from the home page.',
        [],
        None,
    ),
    (
        'B5',
        'intake',
        has("is not the original this run's intake was made from"),
        ('run_api.sh', "is not the original this run's intake was made from"),
        "This isn't the same file the run started with.",
        "The book's file changed since the run started, so the AI's decisions may not fit it.",
        'Start a new run of the book from the home page.',
        [],
        None,
    ),
    # --- intake (_intake/intake.json: status and summary)
    # C1, C1p and C6 also match audit.py's / apply.py's line (lib/support.py open_or_stop, a run with INTAKE=off): C1 and C1p before C2
    (
        'C1',
        'intake',
        lambda c: summ('the PDF needs a password to open')(c)
        or 'stopped: the PDF needs a password to open' in c['text'],
        ('lib/support.py', 'the PDF needs a password to open'),
        'This PDF is locked with a password.',
        "The app can't read a locked PDF. Nothing was sent to the AI service.",
        'Add an unlocked copy from the home page and start a new run with it.',
        [],
        None,
    ),
    (
        'C1p',
        'intake',
        lambda c: summ('the PDF is protected: it opens')(c) or 'stopped: the PDF is protected: it opens' in c['text'],
        ('lib/support.py', 'the PDF is protected: it opens'),
        'This PDF is protected.',
        'It opens, but its settings restrict how it may be used. Nothing was sent to the AI service.',
        'Add an unprotected copy from the publisher or the library on the home page and start a new run with it.',
        [],
        None,
    ),
    (
        'C1d',
        'intake',
        lambda c: summ('the PDF is a draft from a review')(c)
        or 'stopped: the PDF is a draft from a review' in c['text'],
        ('lib/support.py', 'the PDF is a draft from a review'),
        'This PDF is a draft from a review.',
        'It was built to check a review, and it already holds text the AI wrote. Nothing was sent to the AI service.',
        'Add the original PDF on the home page and start a new run with it.',
        [],
        None,
    ),
    (
        'C1t',
        'audit',
        has('stopped: the tags point to a page that is no longer in the PDF'),
        ('lib/support.py', 'the tags point to a page that is no longer in the PDF'),
        "This PDF's tags point to a page that is no longer in it.",
        'A page was removed, but its tags are still there. Nothing was sent to the AI service.',
        'Remove the tags of that page in a PDF editor such as Acrobat, save the PDF, and bring it back or add it again.',
        [],
        None,
    ),
    (
        'C2',
        'intake',
        lambda c: flagged('Not supported yet')(c) or 'audit: stopped: ' in c['text'],
        ('lib/support.py', "print(f'{step}: stopped: {why}'"),
        "This PDF uses a format the app can't fix yet.",
        'It is a PDF 2.0 file, or its tags use a newer scheme. Nothing was sent to the AI service.',
        'A person remediates this book by hand.',
        [],
        None,
    ),
    (
        'C3',
        'intake',
        summ('no page has text or a page image'),
        ('intake.py', 'no page has text or a page image'),
        'No page has text or a page image.',
        'There is nothing on the pages to tag. Nothing was sent to the AI service.',
        'Check that this is the right file.',
        [],
        None,
    ),
    (
        'C4',
        'intake',
        summ('text layer unusable'),
        ('intake.py', 'text layer unusable'),
        "The PDF's text doesn't match what's printed on its pages.",
        'Its hidden text layer is too far from the printed words to use. Nothing was sent to the AI service.',
        'A person compares a few pages with the original and decides. The PDF can also be run outside the app with every page recognized again (the command is in "Details").',
        [],
        'FORCE_OCR=1 OCR_LANG=<language> bash run_api.sh <the book> <name> <run name>',
    ),
    (
        'C5',
        'intake',
        summ('CJK text on pages to be OCR'),
        ('intake.py', "CJK text on pages to be OCR'd"),
        'Pages that need OCR have Chinese, Japanese or Korean text.',
        'The OCR language is never guessed, so the run stopped before reading those pages. Nothing was sent.',
        'Start a new run of the book from the home page and choose its language under "OCR Language".',
        [],
        None,
    ),
    (
        'C5r',
        'intake',
        summ('CJK text the existing OCR text lacks'),
        ('intake.py', 'CJK text the existing OCR text lacks'),  # review 04 H2
        'The OCR text seems to lack Chinese, Japanese or Korean text that the pages show.',
        'Those pages would have been sent to the AI as pictures of text, so the run stopped. Nothing was sent.',
        'A person looks at the pages named in "Details". If they hold such text, they are read again by OCR in its language; if they don\'t (a map, a chart), the existing OCR text can be kept on those pages. Choose under "Language of the Scanned Pages": on the run page of a PDF started from the home page, or on this PDF\'s row of its batch page.',
        [],
        None,
    ),  # review 08 C6: the batch page asks it too, so no commands
    (
        'C5w',
        'intake',
        summ('CJK text the existing OCR text may lack'),
        ('intake.py', 'CJK text the existing OCR text may lack'),  # #227: weak signals only
        'The OCR text may lack Chinese, Japanese or Korean text.',
        'The signal is weak on each page, but several pages have it. If they do hold such text, they would be sent to the AI as pictures of text, so the run stopped. Nothing was sent.',
        'A person looks at the pages named in "Details". If they hold such text, they are read again by OCR in its language; if they don\'t, the existing OCR text can be kept on those pages. Choose under "Language of the Scanned Pages": on the run page of a PDF started from the home page, or on this PDF\'s row of its batch page.',
        [],
        None,
    ),
    (
        'C6',
        'intake',
        lambda c: summ('the PDF could not be opened')(c) or 'failed: the PDF could not be opened' in c['text'],
        ('lib/support.py', 'the PDF could not be opened'),
        "This PDF couldn't be opened.",
        'The file may be damaged. Nothing was sent to the AI service.',
        'Add another copy of the book from the home page.',
        [],
        None,
    ),
    (
        'C7',
        'intake',
        lambda c: summ('is not installed', 'is needed for auto-tagging', 'OCRmyPDF 17 or later is needed')(c),
        ('intake.py', 'OCRmyPDF 17 or later is needed'),
        'A tool the app needs for OCR is missing.',
        "Text recognition or tagging can't run on this computer. Nothing was sent.",
        REPORT_IT,
        [],
        None,
    ),
    (
        'C8',
        'intake',
        lambda c: summ('changed pages', 'changed page', 'changed a page', 'lost ')(c),
        ('intake.py', 'changed pages it should not have'),
        'A safety check stopped the run.',
        'A step would have changed how the pages look or read, so nothing was kept and nothing was sent.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'C9m',
        'intake',
        summ('the auto-tagger ran out of memory'),
        ('intake.py', 'the auto-tagger ran out of memory'),  # #129
        "This book is too long for the tagging tool's memory.",
        'Tagging stopped because the tool ran out of memory on this book. Nothing was sent to the AI service.',
        'Select "Try again" when no other long book is being processed. The tagging tool can also be given more memory outside the app (the setting is in "Details"). '
        + PERSISTS,
        ['retry'],
        'JAVA_TOOL_OPTIONS=-Xmx10g bash run_api.sh <the book> <name> <run name>',
    ),
    (
        'C9',
        'intake',
        summ('OCRmyPDF failed', 'auto-tagging failed', 'auto-tagging produced no tag tree'),
        ('intake.py', 'auto-tagging failed: '),
        'Text recognition or tagging failed.',
        'A tool stopped while reading or tagging the PDF. Nothing was sent to the AI service.',
        f'Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
    (
        'C10',
        'intake',
        lambda c: c['step'] == 'intake' and c['intake'].get('status') not in ('stopped', 'failed', 'done', 'skipped'),
        None,
        'The run stopped with an error while reading the PDF.',
        'Nothing was sent to the AI service.',
        f'Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
    # --- the audit
    (
        'D2',
        'audit',
        has('untagged PDF: this pipeline repairs an existing tag tree'),
        ('audit.py', 'untagged PDF: this pipeline repairs an existing tag tree'),
        'This PDF has no tags to repair.',
        'The run was made without its intake step. Nothing was sent.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'D3',
        'audit',
        lambda c: c['step'] == 'audit',
        None,
        'The run stopped with an error while checking the PDF.',
        'Nothing was sent to the AI service.',
        f'Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
    # --- the estimate (decide.py --dry-run)
    (
        'E1',
        'estimate',
        lambda c: c['step'] == 'estimate' and ('prompt not found' in c['text'] or 'even when reduced' in c['text']),
        ('decide.py', 'even when reduced'),
        "The request to the AI couldn't be built.",
        'Nothing was sent.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'E2m',
        'estimate',
        lambda c: c['step'] in ('estimate', 'call') and 'already cut off at that length' in c['text'],
        ('decide.py', 'the previous attempt was already cut off at that length'),
        "The AI's answer was cut off at the longest length this AI model can write.",
        'Another attempt would be cut off too. Its cost is kept on record.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'E2',
        'estimate',
        lambda c: c['step'] in ('estimate', 'call')
        and re.search(
            r'refusing: (model "|\S+ cannot take images|\S+ writes at most|the request needs about)', c['text']
        ),
        ('decide.py', 'refusing: the request needs about'),
        "The AI model can't take this PDF.",
        'The PDF is too large for the model, or the model is not available. Nothing was sent.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'B6',
        'call',
        lambda c: c['job'].get('kind') in ('rerun', 'replay')
        and not ({'AUTO', 'ESTIMATE', 'REPLY'} & set(c['env']))
        and c['started']
        and c['started'][-1].startswith('2/5 cost estimate'),
        ('run_api.sh', 'stage "2/5 cost estimate (no model)"'),
        'A new AI request is needed.',
        'The saved reply could not be used, so the run stopped before sending anything.',
        'Get a new estimate first, then select "Start remediation".',
        ['estimate'],
        None,
    ),
    (
        'E9',
        'estimate',
        lambda c: c['step'] == 'estimate',
        None,
        'The cost estimate stopped with an error.',
        'Nothing was sent to the AI service.',
        f'Select "Get a new estimate" to try again. {PERSISTS}',
        ['estimate'],
        None,
    ),
    # --- the paid call (decide.py; run.json error, finish_reason)
    (
        'F0',
        'call',
        has('could not reach OpenRouter to look up the model'),
        ('decide.py', 'could not reach OpenRouter to look up the model'),
        'The connection to the AI service failed before anything was sent.',
        'Nothing was charged.',
        'When this computer is online again, select "Get a new estimate", then "Start remediation".',
        ['estimate'],
        None,
    ),
    (
        'F1',
        'call',
        lambda c: re.search(
            r'refusing: (worst-case \$[\d.]+ is over the \$[\d.]+ cap|this (?:call|request) could cost up to \$[\d.]+, more than the limit of)',
            c['text'],
        ),
        ('decide.py', 'refusing: this request could cost up to $'),
        'The cost went over the limit after the estimate, so nothing was sent.',
        'Prices or the request changed since the estimate, and the run kept to the amount you agreed to.',
        'Select "Get a new estimate" to see the new cost.',
        ['estimate'],
        None,
    ),
    (
        'F1b',
        'call',
        lambda c: re.search(
            r'refusing before any (?:call|request): (the worst case of this book|figure request \S+ worst case|this PDF.{0,20} could cost up to|(?:figure|additional) request \S+ could cost up to)',
            c['text'],
        ),
        ('decide.py', 'per PDF. To run it'),
        'The cost went over the limit for this PDF after the estimate, so nothing was sent.',
        'Prices or the request changed since the estimate, and the run kept to the amount you agreed to.',
        'Select "Get a new estimate" to see the new cost.',
        ['estimate'],
        None,
    ),
    (
        'F2',
        'call',
        lambda c: re.search(r'refusing: \$[\d.]+ credit available', c['text']),
        ('decide.py', 'credit available, this run could cost up to'),
        "There isn't enough credit, so nothing was sent.",
        "The AI service's credit is lower than the most this run could cost.",
        f'{ADD_CREDIT} Then select "Get a new estimate".',
        ['estimate'],
        None,
    ),
    (
        'F3',
        'call',
        has('no OPENROUTER_API_KEY'),
        ('decide.py', 'no OPENROUTER_API_KEY: put it in'),
        'The app has no key for the AI service.',
        'Nothing was sent.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'F4',
        'call',
        lambda c: 'accepts our "don\'t keep or train on the data" setting' in c['text']
        or 'rejected the temperature setting' in c['text'],  # in logs from when decide.py sent a temperature
        ('decide.py', 'accepts our "don\'t keep or train on the data" setting'),
        'The AI service refused the request.',
        'Nothing was charged.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'F7s',
        'call',
        lambda c: (c['run'].get('error') or {}).get('code') == 'timeout'
        and ', a server error' in str(c['run']['error'].get('message')),
        ('lib/firstrequest.py', "return f'OpenRouter {code}, a server error'"),
        'The AI service had an error of its own during the request.',
        "It isn't known whether the request was charged. The most it could cost counts toward this PDF's limit.",
        'Wait a few minutes, then select "Get a new estimate" and "Start remediation" again.',
        ['estimate'],
        None,
    ),
    (
        'F7c',
        'call',
        lambda c: (c['run'].get('error') or {}).get('code') == 'timeout',
        ('decide.py', "run['error'] = {'code': 'timeout', 'message': f'{why}; any charge is not known'}"),
        'The connection to the AI service was lost during the request.',
        "It isn't known whether the request was charged. The most it could cost counts toward this PDF's limit.",
        f'{CHARGES} To continue, select "Get a new estimate", then "Start remediation".',
        ['estimate'],
        None,
    ),
    (
        'F7n',
        'call',
        lambda c: (c['run'].get('error') or {}).get('code') == 'network',
        ('decide.py', "run['error'] = {'code': 'network', 'message': str(why)[:500]}"),
        "The app couldn't connect to the AI service.",
        'Nothing was charged.',
        'When this computer is online again, select "Get a new estimate", then "Start remediation".',
        ['estimate'],
        None,
    ),
    (
        'F5a',
        'call',
        lambda c: str((c['run'].get('error') or {}).get('code')) == '429',
        ('decide.py', "if str(code) == '429':"),
        'The AI service is busy.',
        'It asked the app to wait. Whether anything was charged is in "Details".',
        'Wait a few minutes, then select "Get a new estimate" and "Start remediation" again.',
        ['estimate'],
        None,
    ),
    (
        'F5',
        'call',
        lambda c: bool(c['run'].get('error')),
        ('decide.py', "run['error'] = {'code': code, 'message': (message or '')[:500]}"),
        'The AI service refused or failed the request.',
        'Whether anything was charged is in "Details".',
        f'"Details" says what happened. Select "Get a new estimate" to try again. {PERSISTS}',
        ['estimate'],
        None,
    ),
    (
        'F7',
        'call',
        lambda c: c['step'] == 'call'
        and re.search(
            r'URLError|TimeoutError|timed out|ConnectionResetError|RemoteDisconnected|IncompleteRead', c['text']
        ),
        None,  # a later request, or a log from before F7c
        'The connection to the AI service was lost during the request.',
        "It isn't known whether the request was charged.",
        f'{CHARGES} To continue, select "Get a new estimate", then "Start remediation".',
        ['estimate'],
        None,
    ),
    (
        'F8m',
        'call',
        lambda c: c['run'].get('finish_reason') == 'length'
        and (c['run'].get('model_limits') or {}).get('max_completion_tokens')
        and ((c['run'].get('estimate') or {}).get('max_tokens') or 0)
        >= c['run']['model_limits']['max_completion_tokens'],
        ('decide.py', 'Another attempt would be cut off too'),
        "The AI's answer was cut off at the longest length this AI model can write.",
        'Another attempt would be cut off too. Its cost is kept on record.',
        REPORT_IT,
        [],
        None,
    ),
    (
        'F8',
        'call',
        lambda c: c['run'].get('finish_reason') == 'length',
        ('decide.py', 'the reply was cut off at'),
        "The AI's answer was cut off.",
        'It was too long to finish. Its cost is kept on record.',
        'Select "Get a new estimate": the next request allows a longer answer, and the estimate shows what it could cost. Then select "Start remediation".',
        ['estimate'],
        None,
    ),
    (
        'F9',
        'call',
        lambda c: 'could not parse a JSON work order' in c['text']
        or "the last one, the model's final answer, could not be read" in c['text'],
        ('decide.py', 'could not parse a JSON work order from reply.txt'),
        "The AI's answer couldn't be read.",
        'Its cost is kept on record.',
        'Select "Try again": the saved answer is read again first, free; a new request needs a new estimate.',
        ['retry'],
        None,
    ),
    (
        'F99',
        'call',
        lambda c: c['step'] == 'call',
        None,
        'The AI request stopped with an error.',
        'Whether anything was charged is in "Details" if the service reported it.',
        f'"Details" says what happened. Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
    # --- the review stop
    (
        'G1',
        'review',
        lambda c: c['step'] == 'review',
        None,
        "The review page couldn't be prepared.",
        "The AI's reply is saved, so continuing costs nothing.",
        'Select "Try again".',
        ['retry'],
        None,
    ),
    # --- apply, verify, report
    (
        'H1',
        'apply',
        has('work order was written for a different file'),
        ('lib/apply_run.py', 'work order was written for a different file'),
        "The AI's decisions were made for a different file.",
        'Nothing was applied.',
        'Start a new run of the book from the home page.',
        [],
        None,
    ),
    (
        'H2',
        'apply',
        lambda c: c['step'] == 'apply',
        None,
        'The run stopped while applying the decisions, checking the result or writing the report.',
        "The AI's reply is saved, so continuing costs nothing.",
        f'Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
    # --- the app
    (
        'J1',
        'app',
        lambda c: c['exit'] == 127,
        ('webapp/jobrun.py', "log.write(f'could not start: {e}\\n'.encode())"),
        "The app couldn't start this step.",
        'Nothing was sent.',
        f'Select "Try again". {PERSISTS}',
        ['retry'],
        None,
    ),
]


CHECKED = ('P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'P7', 'P8', 'P9', 'P10', 'P11', 'P13e', 'P13q', 'P13c', 'P13', 'P14')


def refusal(text):
    """The row of the check that ended a failed job before an AI request was sent, from its log alone; None when none did. The scripts' own words name
    folders and settings, which stay in the log and under "Details"."""
    c = {'text': text, 'status': 'failed', 'job': {}}
    return next((row for row in ROWS if row[0] in CHECKED and row[2](c)), None)


def _details(s, c, row):
    d = {
        'step': STEP_WORDS.get(c['step'], c['step']),
        'exit': c['exit'],
        'log': c['log'] or (jobs.log_path(s['jobs'], c['job']['id']) if c['job'] else None),
    }
    from . import runs as RN

    if d['log']:
        d['log'] = RN.shown_path(d['log'])
    line = None
    if c['intake'].get('status') in ('stopped', 'failed') and c['step'] in ('intake', 'start'):
        line, d['record'] = c['intake'].get('summary'), os.path.join(os.path.basename(c['R']), '_intake', 'intake.json')
    elif c['run'].get('error'):
        er = c['run']['error']
        line = f'OpenRouter error {er.get("code")}: {er.get("message")}'
        run, whole = costread.RUN(c['run'])
        cost = (run.get('usage') or {}).get('cost_usd')
        line += f' (cost reported: ${cost:.4f})' if cost else ' (no cost reported)' if whole else ''
        d['record'] = os.path.join(os.path.basename(c['R']), 'run.json')
    if not line and row and row[3]:
        line = _line(c, row[3][1].split('{')[0].strip()[:40])
    if not line:
        line = _tb(c) or next(
            (
                l.strip()
                for l in reversed(c['text'].splitlines())
                if l.strip() and not l.startswith(('  ✓', '▶', 'job '))
            ),
            None,
        )
    d['line'] = (line or '')[:400] or None
    if row and row[8]:
        d['command'] = row[8]
    if row and row[0] == 'C5r':
        d['note'] = 'For a run started outside the app, see docs/intake.md.'
    return d


AGAIN = '"Get new estimates for the unfinished PDFs"'  # the batch page's button: shown when a card names it
START_AGAIN = f'To continue, select {AGAIN}, then "Start remediation" again. {PERSISTS}'
NOT_STARTED = 'Batch Not Started'


def of_batch_job(s, job, replaced):
    """The card for a batch that ended before any of its PDFs was started, or None: a file of it had changed, or its costs couldn't be read.
    replaced(): the message for the PDF whose file isn't the batch's own now, or None."""
    if not job or job['status'] != 'failed':
        return None
    text = jobs.read_log(s['jobs'], job['id'], 0, 4 * 1024 * 1024)[0]
    if ended_with(text, r'changed after it was approved|no such PDF: ') or 'no such PDF: ' in text and '▶ ' not in text:
        other = replaced()
        said = 'A PDF of this batch, or its list of PDFs, was changed after the start was approved.'
        return (other or damage.Message(NOT_STARTED, f'{said} {damage.NOTHING}', START_AGAIN)).card()
    if ended_with(text, UNUSABLE_NAME):
        return damage.Message(NOT_STARTED, A_NAME.meaning, A_NAME.steps).card()
    if ended_with(text, COSTS_DAMAGED):
        said = (
            "A saved cost record was damaged when the batch was about to start, so the batch limit couldn't be checked."
        )
        return damage.Message(NOT_STARTED, f'{said} Nothing was sent to the AI service.', START_AGAIN).card()
    if ended_with(text, OVER_BATCH):
        said = "What is left of the batch's limit is less than the batch could cost."
        steps = f'To continue, raise the limit per batch on the Settings page. Then select {AGAIN}, and "Start remediation" again. {PERSISTS}'
        return damage.Message(NOT_STARTED, f'{said} Nothing was sent to the AI service.', steps).card()
    if ended_with(text, OVER_CREDIT):
        steps = f'{ADD_CREDIT} Then select {AGAIN}, and "Start remediation" again.'
        return damage.Message(NOT_STARTED, NOT_ENOUGH.replace('this step', 'this batch'), steps).card()
    if ended_with(text, AMOUNT_UNREAD):
        return damage.Message(NOT_STARTED, NO_AMOUNT, START_AGAIN).card()
    return None


BATCH_TODO = f'Start a new run of this PDF from the home page. {PERSISTS}'


def of_batch(s, R, batch_job=None):
    """The failure of a batch's PDF, from the log batch_api.sh keeps beside its folder (<name>.log, or <name>.estimate.log) when the PDF fails
    (blind QA #10): the PDF has no job of its own, so its page had no reason. None when the PDF got through, and while the batch may still be
    working on it (batch_job: the app's own job of the batch; one made in a terminal is over once summary.md is newer than the log)."""
    if any(os.path.isfile(os.path.join(R, f)) for f in ('record.json', 'workorder.ai.json')):
        return None
    B, name = os.path.split(os.path.normpath(R))
    mt = lambda p: os.path.getmtime(p) if os.path.isfile(p) else 0
    log = max((os.path.join(B, name + x) for x in ('.log', '.estimate.log')), key=mt)
    if not mt(log):
        return None
    if batch_job['status'] in jobs.ACTIVE if batch_job else mt(os.path.join(B, 'summary.md')) < mt(log):
        return None
    out = explain(s, R, {'id': name, 'kind': 'batch', 'run': '', 'status': 'failed', 'exit': None}, log)
    if out.get('next'):
        out.update(todo=BATCH_TODO, next=[])  # its buttons are a run's own: a batch's PDF has none of them
    return out


def explain(s, R, job, log=None):
    """The failure of a run's last job (failed or interrupted), or of intake when the run stopped there, or None. log: read this file instead of
    the job's own (of_batch)."""
    if not job or job.get('status') not in ('failed', 'interrupted'):
        it = RM.intake(R)
        if it.get('status') not in ('stopped', 'failed') or os.path.isfile(os.path.join(R, 'run.json')):
            return None
    c = context(s, R, job, log)
    for row in ROWS:
        try:
            hit = row[2](c)
        except Exception:
            hit = False
        if hit:
            return {
                'code': row[0],
                'step': row[1],
                'headline': row[4].rstrip('.'),
                'meaning': row[5],
                'todo': row[6],
                'next': list(row[7]),
                'heading': f'Stopped {STOPPED_AT["call"]}: {REPLY_MISFIT}'
                if row[0] == 'S1'
                else 'Stopped: ' + row[4].rstrip('.'),
                'details': _details(s, c, row),
            }
    at = STOPPED_AT.get(c['step'])
    return {
        'code': 'X',
        'step': c['step'],
        'headline': 'The run stopped with an error',
        'heading': f'Stopped {at}' if at else 'Stopped: The run stopped with an error before its first step',
        'meaning': None,
        'todo': f'Select "Try again". {PERSISTS}',
        'next': ['retry'],
        'details': _details(s, c, None),
    }
