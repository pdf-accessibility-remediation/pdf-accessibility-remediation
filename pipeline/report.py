"""report.py: the last step. Folds a run's working files into what people keep.

    python report.py RUN_DIR AUDIT_DIR [--keep] [--pdf=NAME.pdf]

The remediated PDF is found by its apply log (<name>.pdf.log.json) in RUN_DIR; --pdf names it
when there could be more than one.

Reads the working files that audit.py, decide.py, apply.py and verify.py left behind and writes:

    review.md        for the human reviewer: what the AI decided, what to check, what was deferred
    record.json      everything vital in one machine-readable file (run, work order, apply and
                     verify results, Claude's raw reply). `apply.py` accepts it as a work order.

Then it deletes the working files (request.json, response.json, reply.txt, run.json,
validation.json, workorder.json, the apply log, the verify JSON; after a REVIEW=1 run also workorder.ai.json,
review.json, review_items.json, review_decisions.json and review_pages/, whose content is in record.json) and the AUDIT_DIR
(digest and figure crops, which are copies of book pages). --keep leaves them all in place.
It only runs after a complete run, so a failed run keeps its working files for debugging.
Every run keeps its digest, fulltext.json and OCR word sheets (not the figure crops) in reviews/_audit/, with
reviews/basis.json, so it can be reviewed again later (review_workorder.py --reopen; review/sessions.py). After a REVIEW=1
run the review is kept as session 001 in reviews/sessions/ and the AI's order as reviews/workorder.ai.json.

    --input=PATH         the pipeline input (run_api.sh passes it): recorded in reviews/basis.json
    --from-record=PATH   a re-apply (review_workorder.py): run, validation, reply, attempts and veraPDF "before" come from
                         that record.json instead of the working files, so the AI call's model, prompt and cost carry over
    --vera-before=FILE   a re-apply: veraPDF on the original, made again because its set of rules has changed (review/sessions.py)
    --intake=DIR         where the run's _intake/ is (a re-apply works in reviews/work/)
    --lang-tags=on|off   the language step's switch (run_api.sh LANG_TAGS): "off" is recorded as turned off
"""

import sys, os, re, json, shutil, datetime, collections, itertools
from lib.sections import line, pdfua, nolink, excerpt, in_cell, to_sections, render_md, VERSION as SECTIONS_VERSION
from lib.glance import WCAG_NAMES
from lib.workorder_check import pages_named
from lib import glance as G0
from lib import handedit as handedit_  # what a person changed in the PDF itself
from lib import (
    autoclear,
    blankpics,
    c2groups,
)  # #227 (wave C2): what was applied automatically, and what was approved in a group
from lib import dates as DT
from lib import cjkocr  # #227: the numbers said about OCR lines that run across columns
from lib import readorder
from lib import colorder
from lib import pagemap
from lib import tagdiff
from lib import origin
from lib import scripts
from lib import costs
from lib import contrast as contrast_
from lib import verarules
from lib.lowres import LOW_PPI
from lib import langresult as langresult_
from lib import headcover, samewords
from lib import captionlevels  # #227: the captions whose level the pipeline set, as the finished PDF has them
from lib import captionplaces  # #227: the page of a caption that the digest names only with its table or list
from lib import spokenwords as spokenwords_
from lib import ocrwords as ocrwords_
from lib import okinaplaces
from lib import pagereads as pagereads_
from lib import structrows  # 124b: the structure checks' counted items
from lib import contents  # #227: why a contents page was not built, in words
from lib import notelines  # #227: the same for the endnotes
from lib import plainwhy  # #227: why saved readings were not used, in words
from lib import (
    reportoutcomes,
)  # why pages were not read by the AI, and where a line that a rule missed is likely still read
from lib import tagnuls  # an old alt text without the NUL characters at its end
from lib import topics  # 124b: a band rule's label as staff read it
from lib import hyphenlines  # words broken at a line end or split inside a line, in words
from lib import headgroups  # #227: who made lines that look alike headings, in words
from lib import ruleheads  # #227: what a person decided for a rule's heading, in words
from lib import hiddenlines  # #227: printed lines the auto-tagger hid like running heads
from lib import restoreline  # #227: those of them that apply.py gave back
from lib import linkalts  # #227: the alt texts taken from links that say less than their print
from lib import morenumbers  # #227: the page numbers the AI's rule missed and the book confirms
from lib import keptscans  # #227: which page scans intake kept because the page's text is not usable
from lib import (
    latetext as latetext_,
)  # #227: text that a person moved, and what is read between it and its new neighbour
from lib import prepinput  # #227, B1.1: the OCR text put back on a scanned page
from lib import pagenums  # the number to cite for a page whose label is not the one it prints
from lib import (
    morepasses,
    tablegroups,
)  # #227: additional requests for what the first one doesn't hold, and tables that look alike

args = [a for a in sys.argv[1:] if not a.startswith('--')]
KEEP = '--keep' in sys.argv
R, A = args[0], args[1]

PROMPT_KINDS = {'workorder': 'work-order prompt', 'figures': 'figure prompt', 'language': 'language prompt'}


def prompt_words(f):
    """A prompt as a person reads it (round 18 of #176: no file names in review.md): "workorder_v12.md" is "work-order prompt
    v12"; a name of another form is shown without its extension."""
    m = re.match(r'([a-z]+)_v(\d+)\.md$', os.path.basename(str(f)))
    return (
        f'{PROMPT_KINDS.get(m.group(1), m.group(1) + " prompt")} v{m.group(2)}'
        if m
        else 'prompt ' + os.path.splitext(os.path.basename(str(f)))[0]
    )


def opt(name):
    return next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith(f'--{name}=')), None)


PDF, INPUT, FROM_RECORD, INTAKE_DIR = opt('pdf'), opt('input'), opt('from-record'), opt('intake')
if not PDF:
    found = sorted(f[: -len('.log.json')] for f in os.listdir(R) if f.lower().endswith('.pdf.log.json'))
    if len(found) != 1:
        sys.exit(f'expected one remediated PDF with an apply log in {R}, found {len(found)}: pass --pdf=NAME.pdf')
    PDF = found[0]


def load(name, base=R, default=None):
    p = os.path.join(base, name)
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else default


run = load('run.json', default={})
wo = load('workorder.json', default={})
val = load('validation.json', default={'dropped': []})
prev = json.load(open(FROM_RECORD, encoding='utf-8')) if FROM_RECORD else None  # a re-apply: the AI call's own record
log = load(PDF + '.log.json', default={})
ver = load(PDF + '.verify.json', default={})
AQ_OPEN = [
    x for x in log.get('alt_quotes_page_text') or [] if not x.get('decision')
]  # #227: those no person kept or approved on their own card
lang_log = log.get('language_parts') or {}
ver_lang = ver.get('language') or {}  # #118: the language step's tags
lang_refused = sum((lang_log.get('refused') or {}).values())
from lib import langtag as _langtag


def no_reading_():
    """#227: the word forms lost to a reading that never came (record language_status.no_reading), or {}."""
    return (
        (record.get('language_status') or {}).get('no_reading')
        if isinstance(record.get('language_status'), dict)
        else None
    ) or {}


code_conflicts_ = _langtag.code_conflicts(
    ((wo or {}).get('language_parts') or {}).get('forms')
)  # #227: codes their explanations contradict
LANG_REFUSED_SHOWN = 20  # refused language-tag places listed in review.md under each reason; the rest are in the record
NO_ANSWER_WORDS = {
    'echo': 'the reply could not be matched to',  # #137
    'tag': "the AI named a language that is not in the pipeline's list, or a group of languages, for",  # #227
    'invalid': 'the answer was not in the expected form for',
    'not_answered': 'the reply skipped',
    'cut_off': "the AI's reply stopped before",
    'failed': 'the request did not finish for',
    'unreadable': 'the reply could not be read for',
}  # #151 (review 22 M3)


def forms_named(fs, most=3):
    """Round 18 (Patrick read "matched to the word 1" as a word form "1"; 1 was the count): the word forms themselves,
    quoted: 'the word form "Enchin washō"', 'the word forms "a", "b", "c" and 4 more'."""
    q = [f'"{f}"' for f in fs[:most]]
    more = len(fs) - len(q)
    if len(fs) == 1:
        return f'the word form {q[0]}'
    return 'the word forms ' + (', '.join(q) + f' and {more:,} more' if more else ', '.join(q[:-1]) + ' and ' + q[-1])


digest = load('digest.json', base=A, default={})
fulltext = (
    load('fulltext.json', base=A, default={}) or {}
)  # the whole texts the digest shortens (local only, never sent)
vera_before = load('verapdf.json', base=A, default=None)  # veraPDF on the original, from the audit
reply = (
    open(os.path.join(R, 'reply.txt'), encoding='utf-8').read()
    if os.path.exists(os.path.join(R, 'reply.txt'))
    else None
)
passes = load('passes.json')  # the figure requests' answers and split (issue #63), when there were any
timing = load('timing.json', default=None)
timing_peak = load('timing_peak.json', default=None)  # #167: each step's peak memory in bytes (lib/peak.py, run_api.sh)
attempts = load('attempts.json', default=[])
if prev is not None:
    run, val, reply, attempts = (
        prev.get('run') or {},
        {'dropped': prev.get('validation_dropped') or []},
        prev.get('raw_reply'),
        prev.get('earlier_attempts') or [],
    )
    passes = prev.get('raw_reply_passes')
    vera_before = (prev.get('verapdf') or {}).get('before')
    again = load(opt('vera-before'), base='') if opt('vera-before') else None
    if verarules.ran(again):
        vera_before = again
rv = load('review.json')  # a person's review of the work order before it was applied (REVIEW=1)
ri = load('review_items.json') if rv else None  # what the review page showed, e.g. its move_section preview
# gaps the reviewer left open with no reason given (a hand edit without --note); an explained gap counts as handled
if rv and autoclear.of(
    rv
):  # wave C2: what was applied automatically, held against the finished PDF once, here; glance.py reads the answer
    rv.pop(autoclear.OPEN, None)
    _byid = {r['id']: r for r in autoclear.of(rv)}
    _open = [
        {'id': k, 'why': why, 'label': _byid[k].get('label'), 'page': _byid[k].get('page')}
        for k, why in autoclear.reconcile(autoclear.of(rv), log, ver, wo)
    ]
    if _open:
        rv[autoclear.OPEN] = _open
rv_unexplained = [
    g for g in (rv or {}).get('gaps') or [] if str(g.get('reason') or '').startswith('hand edit: no reason asked for')
]
# a PDF edited by hand and brought back (handedit.py import): its link to the run it came from; a re-apply keeps the record's
he = (prev.get('hand_edit') if prev is not None else None) or load(
    'hand_edit.json', base=os.path.join(os.path.dirname(INTAKE_DIR) if INTAKE_DIR else R, '_handedit')
)
if he and not he.get(
    'ai_check'
):  # the AI's check of the hand edit (#100): kept in the record, with its cost and answers
    from lib import hecheck

    _ck = hecheck.summary(hecheck.saved(os.path.join(os.path.dirname(INTAKE_DIR) if INTAKE_DIR else R)))
    if _ck:
        he = dict(he, ai_check=_ck)
from lib import hecheck as _hc

cost_check = _hc.total((he or {}).get('ai_check'))  # a re-apply repeats it from the earlier record, once
# "Suggest language with AI" (#211): the AI's check of the scanned pages' language, paid in this folder before intake's OCR;
# kept in the record with its cost (a re-apply repeats it from the earlier record, once). Only this folder's own _intake/
# counts: a reused intake from elsewhere brings no money of its own.
from lib import ocrlang as _ol

ocr_lang_ai = (prev.get('ocr_lang_ai') if prev is not None else None) or _ol.summary(_ol.saved(R))
cost_ocr_lang = _ol.total(ocr_lang_ai)
wo_ai = (
    load('workorder.ai.json') if rv else None
)  # the AI's version: kept in record.json for every reviewed run          # earlier paid calls in this folder whose reply couldn't be used
cost_this = costs._run_paid(run)  # each charge as it was: run.usage is rounded up
cost_earlier = sum(a.get('cost_usd') or 0 for a in attempts)
# whole-page AI readings of Hawaiian pages (read_pages.py, issue #49): their own paid step; a re-apply has them in the earlier record
pr_run = load('page_reads_run.json') or ((prev or {}).get('page_reads') if prev is not None else None)
# a re-apply repeats the whole sum from the earlier record, so these stay in it, once
cost_pages = costs._page_money(pr_run)[0]
pr_listed = (load('page_reads.json', base=A) or {}).get('pages') or []
# the language step (name_languages.py, #118): its own paid step; a saved reply from elsewhere costs nothing here
lr_run = load('language_run.json') or ((prev or {}).get('language_run') if prev is not None else None)
cost_lang = costs._language_money(lr_run)[0]  # with what an earlier attempt here paid (#135)
# both with what a request that never finished had paid when its second try went out, as every limit counts it (lib/costs.py)
# charges not known (#135 (parallel requests)): requests in flight when a step was interrupted, or with no reply in time;
# kept apart from the money above, at their worst case (review 02 M2)
cost_unknown = round(costs.not_known(lr_run) + costs.not_known(pr_run, 'pages'), 6)
n_unknown = sum(
    1
    for r_ in (lr_run, pr_run)
    if isinstance(r_, dict)
    for x in list(r_.get('in_flight') or [])
    + list(r_.get('stopped_in_flight') or [])
    + list(r_.get('requests' if r_ is lr_run else 'pages') or [])
    if isinstance(x, dict) and x.get('worst_usd')
)
# #151 (App: hold the review when AI requests did not finish): how each AI step ended (ai_outcome.json, lib/aistatus.py)
# and a person's choice to review without what was missing (ai_override.json); a re-apply keeps the earlier record's
from lib import aistatus as _aistatus

ai_out = _aistatus.outcomes(R) or ((prev or {}).get('ai_outcome') if prev is not None else None) or {}
ai_override = load(_aistatus.OVERRIDE) or ((prev or {}).get('ai_override') if prev is not None else None)


def language_status():
    """What became of the language step (#118, round 18), for the Language Tags line (lib/glance.py language_line):
    {candidates: the word forms the audit found for it, state: decided | off | left_out_book | left_out_cap | held_back |
    forms_changed | pages_changed | declined | failed | not_run}. Worked out here, before the working files go; a re-report keeps the earlier record's."""
    if (
        prev is not None
        and (prev or {}).get('language_status')
        and not os.path.exists(os.path.join(R, 'language_estimate.json'))
        and not load('language_run.json')
    ):
        return prev['language_status']
    lc = load('lang_candidates.json', base=A)
    n = None  # None: not counted, which the line reads as "Not Done (not checked)"
    if isinstance(lc, dict):  # the audit always writes it: missing, the count can't be made
        try:
            from lib import langreq

            n = len(langreq.forms(lc.get('places') or []))
        except Exception:
            n = None
    if n == 0:  # the PDF's own language tags are candidates too (review 19, L3)
        try:
            import pikepdf
            from lib import langcands, plpages

            src = opt('input')
            if not src or not os.path.exists(src):
                n = None
            else:
                with pikepdf.open(src) as pdf:
                    n = len(
                        langcands.existing(
                            pdf, plpages.Pages(src), lc.get('document_lang') or str(pdf.Root.get('/Lang', '') or '')
                        )
                    )
        except Exception:
            n = None
    est = load('language_estimate.json') or {}
    ref = (est.get('refused') or {}).get('why') if isinstance(est.get('refused'), dict) else None
    if ref is None and (ai_out.get('language') or {}).get('why') in (
        'book',
        'cap',
    ):  # #151: kept after run_api.sh removed the estimate
        ref = ai_out['language']['why']
    if (wo.get('language_parts') or {}).get('forms') or (wo.get('language_parts') or {}).get('parts'):
        state = 'decided'
    elif opt('lang-tags') == 'off' and not lr_run:
        state = 'off'
    elif ref == 'book':
        state = 'left_out_book'
    elif ref == 'cap':
        state = 'left_out_cap'
    elif lr_run and lr_run.get('held_back_count') and not lr_run.get('requests'):
        state = 'held_back'  # #159: every form held back, none sent
    elif (ai_out.get('language') or {}).get('why') in G0.LANG_HELD:
        state = ai_out['language']['why']  # held for a new estimate, or its estimate not accepted
    elif (
        lr_run
        and (
            ((lr_run.get('excluded') or {}).get('total') or 0) or ((lr_run.get('ocr_misreads') or {}).get('count') or 0)
        )
        and not lr_run.get('requests')
    ):
        state = 'decided'  # #162: every form excluded/misread locally
    elif lr_run:
        state = 'failed'  # it started (its run file exists) and decided nothing
    else:
        state = 'not_run'
    out = {'candidates': n, 'state': state}
    hb = held_back_of(lr_run)
    if hb:
        out['held_back'] = hb  # #159: only when forms were held back (records below the limit stay as they were)
    up = unplaced_of(lc)
    if up:
        out['unplaced'] = up  # #161 addition 3: words the finder could not place (none: no key, as before)
    note = ((lc or {}).get('reading') or {}).get('note') if isinstance(lc, dict) else None
    if note:
        out['reading_note'] = note  # a terminal run with LANG_FINDER_RULES (review 02 L2): said in review.md
    prev_st = (prev or {}).get('language_status') if isinstance((prev or {}).get('language_status'), dict) else {}
    excl_ = (lr_run or {}).get('excluded') if isinstance(lr_run, dict) else prev_st.get('excluded')
    if isinstance(excl_, dict) and excl_.get('total'):
        out['excluded'] = {
            k: excl_[k]
            for k in ('total', 'catalog_mode', 'strict_scientific', 'respelling_delim', 'by_kind', 'samples')
            if k in excl_
        }
    mis_ = (lr_run or {}).get('ocr_misreads') if isinstance(lr_run, dict) else prev_st.get('ocr_misreads')
    if isinstance(mis_, dict) and mis_.get('count'):
        out['ocr_misreads'] = {'count': mis_['count'], 'forms': list(mis_.get('forms') or [])[:50]}
    nr_ = (lr_run or {}).get('no_reading') if isinstance(lr_run, dict) else prev_st.get('no_reading')
    if isinstance(nr_, dict) and nr_.get('count'):
        out['no_reading'] = nr_  # #227: every form, none cut
    return out


def unplaced_of(lc):
    """#161 addition 3 (review 04 M1): the words the finder read whole across marked-content runs but could place under no
    one tag (lang_candidates.json `unplaced`: their whole spelling a candidate), with their reasons (codes, for the record)
    and up to 200 forms with their pages. The executor's own late refusals stay in its refused list. None when there are none."""
    rows = (lc or {}).get('unplaced') if isinstance(lc, dict) else None
    if not rows:
        return None
    by_form, why = collections.OrderedDict(), collections.Counter()
    for u in rows:
        by_form.setdefault(u.get('form'), set()).add(u.get('page'))
        why[u.get('reason') or 'other'] += 1
    return {
        'count': len(rows),
        'by_reason': dict(why.most_common()),
        'forms': [
            {'form': f, 'pages': sorted(p for p in ps if isinstance(p, int))} for f, ps in list(by_form.items())[:200]
        ],
    }


def held_back_of(lr):
    """#159: what the language step held back, from its record (the first report; a re-report keeps the earlier record's
    language_status): {count, by_kind, forms (the first 200), sha, why, limit}, or None."""
    if not isinstance(lr, dict) or not lr.get('held_back_count'):
        return None
    return {
        'count': lr['held_back_count'],
        'by_kind': lr.get('held_back_by_kind') or {},
        'forms': list(lr.get('held_back') or [])[:200],
        'sha': lr.get('held_back_sha'),
        'why': lr.get('held_back_why') or 'forms',
        **({'limit': lr['held_back_limit']} if lr.get('held_back_limit') else {}),
    }


for need, name in ((wo, 'workorder.json'), (log, PDF + '.log.json'), (ver, PDF + '.verify.json')):
    if not need:
        sys.exit(f'{name} missing in {R}: run the whole pipeline first (nothing was deleted)')
# 70c B-report: lines that hold only a number where page numbers stand, still read as text (verify.py, lib/pagenums.py): one
# counted executor item per book, every page in its group. A line a band rule already counts as left visible is that rule's
# (named here, not counted twice); a band rule that matched nothing on the page is named beside it
PN_LINES, PN_RULES, PN_CHAPTERS = [], {}, []
if (ver.get('page_numbers') or {}).get('lines') and not any(
    str(d.get('what', '')).startswith('Possible page numbers still read as text: ') for d in log.get('deferred') or []
):
    from lib import pagenums as _pagenums

    _left = {
        (x['page'], re.sub(r'\s+', '', x['text'])): b['rule'] for b in log.get('band_rules') or [] for x in b['left']
    }
    _asked = {
        (x['page'], re.sub(r'\s+', '', str(x['text'])), x['edge']): x.get('by')
        for x in (log.get('page_numbers') or {}).get('offered') or []
    }  # 288: a person's to hide or to leave
    for x in ver['page_numbers']['lines']:
        if _asked.get((x['page'], x['text'], x['zone'])):
            continue  # a person chose to let screen readers read it: listed with their choice, not to check again
        r_ = _left.get((x['page'], x['text']))
        if r_ is not None:
            PN_RULES.setdefault(r_, []).append(x['page'])
            continue
        x = dict(
            x,
            rules=sorted(
                b['rule']
                for b in log.get('band_rules') or []
                if b['band'] == x['zone'] and x['page'] in b['nothing'] and x['page'] in pages_named(b['pages'])
            ),
        )
        PN_LINES.append(x)
    PN_CHAPTERS = _pagenums.chapters([x for x in PN_LINES if x['group'] == 'mismatch'])  # listed apart, not counted
    PN_LINES = [x for x in PN_LINES if not any(x is c for c in PN_CHAPTERS)]
    if PN_LINES:
        _by = collections.OrderedDict((g, [x for x in PN_LINES if x['group'] == g]) for g in _pagenums.GROUPS)
        _ps = sorted({x['page'] for x in PN_LINES})
        log.setdefault('deferred', []).append(
            {
                'what': f'Possible page numbers still read as text: {len(PN_LINES)} line{"" if len(PN_LINES) == 1 else "s"} on {len(_ps)} page{"" if len(_ps) == 1 else "s"}',
                'why': '; '.join(f'{len(v)} {_pagenums.WORDS[g]}' for g, v in _by.items() if v)
                + '. Each is listed with its page under "Possible Page Numbers Still Read as Text"; not every one is a page number'
                + (
                    f'. {_n} of them can be hidden under "{morenumbers.PLACE}" in "Review again"'
                    if (_n := sum((x['page'], x['text'], x['zone']) in _asked for x in PN_LINES))
                    else ''
                ),
                'pages': _ps,
                'page_numbers': True,
            }
        )

figs = {f['obj']: f for f in digest.get('figures', [])}
elems = {
    e['obj']: e
    for e in [
        *digest.get('not_shown_lines', []),
        *(digest.get('headings_not_shown') or fulltext.get('headings_not_shown') or []),
        *digest.get('elements', []),
        *digest.get('headings', []),
        *digest.get('heading_candidates', []),
    ]
}  # #227: a saved answer may name a line not shown now
lists_ = {
    x['obj']: x
    for x in [*(digest.get('lists_not_shown') or fulltext.get('lists_not_shown') or []), *digest.get('lists', [])]
}  # #227: a saved answer may name a list not shown now
tables_ = {x['obj']: x for x in tablegroups.all_tables(digest)}
src = digest.get('source', run.get('source', {}))
intake = load(
    'intake.json', base=INTAKE_DIR or os.path.join(R, '_intake')
)  # intake.py: OCR and auto-tagging of an untagged original
if intake and he:  # #224: an edited copy made before it took its OCR approval over
    from review import editedocr

    intake = editedocr.take_over(
        os.path.dirname(os.path.abspath(FROM_RECORD))
        if FROM_RECORD
        else os.path.dirname(INTAKE_DIR)
        if INTAKE_DIR
        else R,
        intake,
        prev,
    )
if intake and isinstance(
    intake.get('hidden_lines'), dict
):  # #227: a row on the "Deferred" list; a record made before intake kept it is completed from intake's PDF
    try:
        intake['hidden_lines']['to_check'] = hiddenlines.recorded(
            intake['hidden_lines'], os.path.join(INTAKE_DIR or os.path.join(R, '_intake'), 'intake.pdf')
        )
    except Exception as e_:
        print(
            f"WARNING: the hidden lines of the earlier intake could not be read again ({type(e_).__name__}); intake's own note lists them"
        )
    _hidden_now = restoreline.still_listed(
        intake['hidden_lines'], log
    )  # the record keeps intake's full list; what is still to check is without the lines given back
    if 'to_check' in _hidden_now:
        intake['hidden_lines']['to_check'] = _hidden_now['to_check']
else:
    _hidden_now = {}
in_src = dict(src)  # the file the pipeline worked on (the intake result, when there is one)
if intake and (intake.get('result') or {}).get('pdf'):
    src = {**src, 'file': intake['original']['file'], 'sha256': intake['original']['sha256']}
elif he and he.get('input'):  # the edited file with its stale alt text removed (_handedit/input.pdf)
    src = {**src, 'file': he['edited']['file'], 'sha256': he['edited']['sha256']}
han = log.get('han_only', [])
han_left = G0.han_open(han, wo)  # review 19 M1
han_shown = han if han_left is None else han_left  # the runs the line and "What Needs a Person" count
# the review's sessions (reviews/sessions/): a re-apply brings them in review_session.json; after a first review
# (REVIEW=1) session 001 is recorded here, before the working files are tidied
rv_session = load('review_session.json')
if rv and rv_session is None and not KEEP:
    from review import sessions as RS

    rv_session = RS.first_session(R, A, PDF)


def page_figure_line(w, alt, pg):
    """review.md's line for one page wrapped as one Figure (apply.py fix_page_figures' log entry w, the work order's alt):
    where it is read, how much printed text is read only through the alt text (#223, review 02 D2), and the alt text."""
    n = w.get('printed_chars') or 0
    return (
        f'- {pg(w["page"])}: '
        + ('read first in the document. ' if w['after'] == 'start of the document' else f'read after {w["after"]}. ')
        + (
            f'{n:,} printed {"character" if n == 1 else "characters"} on this page {"is" if n == 1 else "are"} read only through the alt text. '
            if n
            else ''
        )
        + (f'Alt text from the AI: "{alt}"' if alt else f'**{pg(w["page"])} is a figure wrap. Write the alt text.**')
    )


LEFTOVER_LISTED = 30


def move_words(sm):
    """Where a moved section is read now, in words: "before PDF 97, after PDF 95". A paragraph that begins on the page before and ends on the page
    the next text begins on names that page twice ("before PDF 95, after PDF 95"): then its own pages say where."""
    a, z, b = sm.get('after_first'), sm.get('after_page'), sm['before_page']
    if z and a and a < z == b:
        return f'after the paragraph on {pgr(a, z)}'
    return f'before {pg(b)}' + (f', after {pg(z)}' if z else '')


def leftover_lines(lft, pg):
    """review.md's lines for apply.py's leftover-text step (#223, review 02 M5): one per page it tagged, with where it is
    read, the lines made decoration, the paragraphs joined or split at a page break, and larger type; one per page it left,
    with the reason."""
    tagged, left = lft.get('tagged') or [], lft.get('left') or []
    # 07: the step's own sentence only when it tagged a page; pearl's six named pages read "tagged it" over a list of
    # pages it did not tag
    L = [
        (
            'Text with no tags at all, on pages where nothing else is tagged (often a page added after the book was tagged). '
            + (
                'The pipeline tagged it as paragraphs, with no AI and no change to the page. Check where each page is read, and '
                'whether any line should be a heading.' + (' A page it did not tag gives the reason.' if left else '')
                if tagged
                else 'The pipeline tagged none of it: each page gives the reason.'
            )
        ),
        '',
    ]
    for r in tagged:
        n = r.get('paragraphs') or 0
        s = (
            f'- {pg(r["page"])}: {r.get("chars", 0):,} characters tagged as {n} {"paragraph" if n == 1 else "paragraphs"}, '
            + (
                'read first in the document.'
                if r.get('after') == 'start of the document'
                else f'read after {r.get("after")}.'
            )
        )
        if r.get('joined_previous'):
            s += ' Its first paragraph continues the paragraph before it.'
        if r.get('decoration'):
            s += ' Made decoration (running head or page number): ' + '; '.join(f'"{t}"' for t in r['decoration']) + '.'
        if r.get('band_paragraphs'):
            s += (
                ' Kept as a paragraph of its own at the top or bottom of the page: '
                + '; '.join(f'"{t}"' for t in r['band_paragraphs'])
                + '.'
            )
        if r.get('continues_on'):
            s += (
                f" Its last paragraph continues on {pg(r['continues_on'])} in the publisher's own tags, "
                'so it is split at the page break.'
            )
        if r.get('larger_type'):
            s += ' **Some lines are in larger type: heading levels on this page were not decided.**'
        L.append(s)
    for r in left[:LEFTOVER_LISTED]:  # a page the work order's rules name is theirs (review 04 N4): not left untagged
        L.append(
            f"- {pg(r['page'])}: not tagged by this step: the work order's rules for untagged text name this page, and decide it."
            if r.get('named')
            else f'- {pg(r["page"])}: **left untagged**: {r["why"]}.'
        )
    if len(left) > LEFTOVER_LISTED:
        L.append(f'- {len(left) - LEFTOVER_LISTED:,} more pages left untagged (the record lists them).')
    return L


# ------------------------------------------------------------------ record.json
if intake:  # #227: an approval of the OCR text holds for the text it was given for; this PDF may hold other text
    from review import ocrcover

    _settle = lambda it: ocrcover.settle(
        it,
        wo,
        os.path.join(R, PDF),
        os.path.dirname(os.path.abspath(FROM_RECORD)) if FROM_RECORD else R,
        digest=digest,
        session=(rv_session or {}).get('session'),
        log=log,
    )
    _settle(intake)
    if not FROM_RECORD:  # a re-apply: when its result is put in place (review/sessions.py promote)
        if not INTAKE_DIR:
            ocrcover.store(R, intake, _settle)
        intake.pop(ocrcover.SEEN, None)
record = {
    'schema': 'record/0.1',
    'written': datetime.datetime.now().isoformat(timespec='seconds'),
    'document': {
        'file': src.get('file'),
        'output': PDF,
        'sha256': src.get('sha256'),
        'pages': src.get('pages'),
        'before': digest.get('document'),
        **(
            {
                'pipeline_input': {
                    'file': '_intake/intake.pdf'
                    if intake and (intake.get('result') or {}).get('pdf')
                    else '_handedit/input.pdf',
                    'sha256': in_src.get('sha256'),
                }
            }
            if src != in_src
            else {}
        ),
    },
    'intake': intake,
    **({'hand_edit': he} if he else {}),
    'run': run,
    'workorder': wo,
    'validation_dropped': val.get('dropped', []),
    **(
        {
            'low_resolution': {
                'figures': len(digest['low_resolution']),
                'pages': sorted({x['page'] for x in digest['low_resolution']}),
            }
        }
        if digest.get('low_resolution')
        else {}
    ),  # the row below names the first 20 figures only
    'apply': {
        'applied': log.get('applied'),
        'rejected': log.get('rejected'),
        'failed': log.get('failed'),
        'deferred': log.get('deferred'),
        'han_only_runs': len(han),
        'han_only_open': None
        if han_left is None
        else len(han_left),  # review 19 M1: None: the language step was not run
        'han_only_pages': sorted({h['page'] for h in han_shown if isinstance(h.get('page'), int)}),
        'empty_notes_removed': log.get('empty_notes_removed', []),
        'ocr_words': log.get('ocr_words'),
        **({'page_readings': log['page_readings']} if log.get('page_readings') else {}),
        **({'ocr_corrections': log['ocr_corrections']} if log.get('ocr_corrections') else {}),  # #210: a person's
        **{
            k: log[k]
            for k in (
                'restored_text',
                'tables_from_scans',
                'text_pages',
                'cjk_checked',
                'rule_headings',
                'hidden_odd',
                'lines_kept',
                'rules_kept',
                'rules_already_hidden',
                'drawing_lines',
                'page_numbers',
                'heading_groups',
                'text_moves',
                'made_text',
                'joined_headings',
                captionlevels.LOG,
                captionlevels.OTHER_TYPES,
                restoreline.LOG,
            )
            if log.get(k)
        },  # #227: what a person approved, done or refused
        **(
            {'link_alts': log['link_alts']} if log.get('link_alts') else {}
        ),  # each alt text taken from a link: page, text, reason
        **(
            {'leftover_text': log['leftover_text']}
            if (log.get('leftover_text') or {}).get('tagged') or (log.get('leftover_text') or {}).get('left')
            else {}
        ),  # #223
        **(
            {'offpage': log['offpage']}
            if any((log.get('offpage') or {}).get(k) for k in ('artifacted', 'left', 'rejected', 'already'))
            else {}
        ),
        **(
            {'list_rule': log['list_rule']}
            if any((log.get('list_rule') or {}).get(k) for k in ('flattened', 'opened', 'kept', 'skipped'))
            else {}
        ),
        **({'missed_h1': log['missed_h1']} if log.get('missed_h1') else {}),  # 212b L3
        **(
            {'drop_caps': log['drop_caps']}
            if any((log.get('drop_caps') or {}).get(k) for k in ('moved', 'left'))
            else {}
        ),  # #227
        **({'actual_text_checked': log['actual_text_checked']} if log.get('actual_text_checked') else {}),
        **(
            {
                'spoken_text': {
                    k: v for k, v in log['spoken_text'].items() if k != 'written'
                }  # #180: each item's outcome
                | {
                    'items': [
                        {k: v for k, v in x.items() if k != 'keys'} for x in log['spoken_text'].get('items') or []
                    ],
                    'written': len(log['spoken_text'].get('written') or []),
                }
            }
            if log.get('spoken_text')
            else {}
        ),
        **({'alt_refused_copied_text': log['alt_refused_copied_text']} if log.get('alt_refused_copied_text') else {}),
        **({'alt_quotes_page_text': log['alt_quotes_page_text']} if log.get('alt_quotes_page_text') else {}),  # 102c
        **(
            {'artifact_refused_glyph_in_text': log['artifact_refused_glyph_in_text']}
            if log.get('artifact_refused_glyph_in_text')
            else {}
        ),
        **(
            {'artifact_refused_unreadable_page': log['artifact_refused_unreadable_page']}
            if log.get('artifact_refused_unreadable_page')
            else {}
        ),  # #227
        **(
            {'section_move': log['section_move']} if log.get('section_move') else {}
        ),  # where move_section put the section
        **(
            {'section_moves': log['section_moves']} if len(log.get('section_moves') or []) > 1 else {}
        ),  # each, when there are several
        **({'figure_order_off': True} if log.get('figure_order_off') else {}),  # fix_figure_order: false for this book
        **(
            {'font_maps': log['font_maps']}
            if (log.get('font_maps') or {}).get('fonts') or (log.get('font_maps') or {}).get('skipped')
            else {}
        ),
        'tabs_set': log.get('tabs_set'),
        **({'text_rule_guard': log['text_rule_guard']} if log.get('text_rule_guard') else {}),
        **({'band_rules': log['band_rules']} if log.get('band_rules') else {}),  # 70c A-report: each band rule's result
        **(
            {'heads_added': log['heads_added']} if log.get('heads_added') else {}
        ),  # #227: running heads on pages no rule covers
        **({'text_rules_refused': log['text_rules_refused']} if log.get('text_rules_refused') else {}),
        **(
            {'band_lines_closed': log['band_lines_closed']} if log.get('band_lines_closed') else {}
        ),  # 70c A-executor: lines hidden whole
        **(
            {'band_lines_released': log['band_lines_released']} if log.get('band_lines_released') else {}
        ),  # 147b: lines taken out of a shared tag
        **(
            {
                'language_parts': {
                    k: v for k, v in log['language_parts'].items() if k != 'spans'
                }  # #118: counts, refusals, the render check;
                | {
                    'spans': len(
                        log['language_parts'].get('spans') or []
                    ),  # each Span is in the PDF and checked by verify.py
                    'by_language': dict(
                        collections.Counter(x['lang'] for x in log['language_parts'].get('spans') or [])
                    ),
                    'rule_spans': langresult_.rule_spans(
                        log['language_parts'].get('spans')
                    ),  # review 25 D: the fixed rule's runs by language
                    'hyphen_joined': [
                        {'key': x['key'], 'pids': x['pids']}
                        for x in log['language_parts'].get('spans') or []  # review 27 B
                        if x.get('hyphen') and x.get('key') and len(x.get('pids') or []) > 1
                    ],
                }
            }
            if log.get('language_parts')
            else {}
        ),
        **(
            {
                'split_words': {
                    k: v for k, v in log['split_words'].items() if k not in ('written', 'left_examples')
                }  # #177: counts and reasons
                | {'written': len(log['split_words'].get('written') or [])}
            }
            if log.get('split_words')
            else {}
        ),
        **(
            {'backmatter': log['backmatter']} if log.get('backmatter') else {}
        ),  # #209: sections tagged, refusals with their reasons
        **(
            {'contents': log['contents']} if any((log.get('contents') or {}).values()) else {}
        ),  # #227: contents pages built from their printed lines, and those left as they were
        **(
            {'contents_heads': log['contents_heads']} if log.get('contents_heads') else {}
        ),  # #227: headings made from the contents page's titles
        **(
            {'headings': log['headings']} if log.get('headings') else {}
        ),  # #227: in reading order, for the review page's check of the levels
        **(
            {'note_lines': log['note_lines']} if log.get('note_lines') else {}
        ),  # #227: endnotes built from their printed lines, or why they were left
        **(
            {
                'hyphens': {
                    k: v for k, v in log['hyphens'].items() if k != 'written'
                }  # #176: counts and reasons, and every word joined
                | {
                    'written': [
                        {
                            'page': x['page'],
                            'text': x['text'],
                            'spoken': x['spoken'],
                            **({'lang': x['lang']} if x.get('lang') else {}),
                            **({'case': x['case']} if x.get('case') else {}),
                        }
                        for x in log['hyphens'].get('written') or []
                    ]
                }
            }
            if (log.get('hyphens') or {}).get('line_end') or (log.get('hyphens') or {}).get('off')
            else {}
        ),
        **(
            {'scan_hyphens': log['scan_hyphens']} if any((log.get('scan_hyphens') or {}).values()) else {}
        ),  # every soft hyphen marked on a scanned page, with its place: verify.scan_hyphens names those that are wrong
    },
    'verify': {k: v for k, v in ver.items() if k != 'verapdf'},
    'verapdf': {'before': vera_before, 'after': ver.get('verapdf')},
    'timing_seconds': timing,
    **({'timing_peak_gb': {k: round(v / 2**30, 2) for k, v in timing_peak.items()}} if timing_peak else {}),
    'raw_reply': reply,
    **({'raw_reply_passes': passes} if passes else {}),
    'environment': log.get('environment'),
    'earlier_attempts': attempts,
    'cost_total_usd': round(  # every place of the charges; past twelve there is only what adding floats leaves behind
        cost_this + cost_earlier + cost_pages + cost_lang + cost_check + cost_ocr_lang, 12
    ),
    **({'ocr_lang_ai': ocr_lang_ai} if ocr_lang_ai else {}),
    **(
        {
            'language_run': {
                k: v for k, v in lr_run.items() if k not in ('requests', 'language_parts', 'contexts')
            }  # the parts are in workorder.language_parts
            | {
                'requests': [
                    {k: v for k, v in x.items() if k not in ('text', 'keys', 'ids', 'id_marks')}
                    for x in lr_run.get('requests') or []
                ]
            }
        }
        if lr_run
        else {}
    ),
    **(
        {
            'page_reads': {k: v for k, v in pr_run.items() if k != 'pages'}
            | {'pages': [{k: v for k, v in x.items() if k != 'text'} for x in pr_run.get('pages') or []]}
        }
        if pr_run
        else {}
    ),
    **({'review': {'workorder': rv, **(rv_session or {})}} if rv else {}),
    **(
        {'language_review': rv['language']} if rv and rv.get('language') else {}
    ),  # #118: the Languages section's decisions (lib/glance.py)
    'language_status': language_status(),  # round 18: Not Applicable only without candidates
    **({'ai_outcome': ai_out} if ai_out else {}),  # #151: how the AI steps ended
    **(
        {'ai_override': ai_override} if isinstance(ai_override, dict) and ai_override.get('by') else {}
    ),  # #151: reviewed without what was missing
    **({'workorder_ai': wo_ai} if rv and wo_ai is not None else {}),
}
# the AI call behind the work order (sponsor checklist 11.5): a reused reply carries the original call's cost, model, prompt
# and date, kept in run.original_call so a later re-apply still has it; this run's own spending stays cost_total_usd
_oc = origin.of_record(record)
if _oc and run.get('response_from') and not run.get('original_call'):
    run['original_call'] = _oc
record['ai_call'] = origin.summary(record)
from lib import replay, replies

rp = replay.plan(R) if prev is None else prev.get('replay') or {}  # how the saved answers were used (a replay only)
if prev is None:
    record['saved_steps'] = replay.seal(record, A, rp)
elif prev.get('saved_steps'):
    record['saved_steps'] = dict(prev['saved_steps'], evidence=replay.evidence(record))
(run.get('figure_passes') or {}).pop('contexts', None)  # kept in the seal
if rp:
    record['replay'] = {k: v for k, v in rp.items() if k != 'sealed'}
# the remediated PDF's own sha256 (a re-apply hashes its new file here, never copies the old record's): every manual
# check and shipment (release/, lib/release.py) counts only for the file with that hash. release/ is the run folder's: the
# re-apply's own (--from-record's folder), else this one.
from lib import release as REL

record['document']['output_sha256'] = REL.sha_file(os.path.join(R, PDF))
record['document']['output_sha256_from'] = 'report'
RUN_DIR = os.path.dirname(os.path.abspath(FROM_RECORD)) if FROM_RECORD else R
REL_DATA = REL.load(RUN_DIR, record)
record['manual_checks'], record['release'] = REL.mirror(REL_DATA, record['document']['output_sha256'])
json.dump(record, open(os.path.join(R, 'record.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ------------------------------------------------------------------ review.md
# Every page is cited by its PDF page (what the checker, Acrobat and the executor count), with the printed label from
# the remediated PDF's own page-label table beside it only when there is one and it differs: "PDF 16 (printed 3)".
try:
    import pikepdf as _pk

    with _pk.open(os.path.join(R, PDF)) as _p:
        PLAB = {i + 1: str(pg_.label) for i, pg_ in enumerate(_p.pages)}
except Exception:
    PLAB = {}
PLAB = pagenums.cited(
    PLAB, ver
)  # a page that prints another number than its label says is cited by its print ("PDF 10 (printed ix)")
PLAB = G0.with_spread_labels(
    PLAB, intake
)  # a spread (two printed pages per PDF page): "210–211" where the PDF has no label
NO_PAGE = 'page: not on this tag'  # a missing page is never printed as "unknown" (the record keeps null)


def pg(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return NO_PAGE
    lab = PLAB.get(n, '')
    return f'PDF {n}' + (f' (printed {lab})' if lab and lab != str(n) else '')


def pgr(a, b):
    if a == b:
        return pg(a)
    la, lb = PLAB.get(int(a), ''), PLAB.get(int(b), '')
    return f'PDF {a}–{b}' + (
        (f' (printed {la} to {lb})' if '–' in la + lb else f' (printed {la}–{lb})')
        if la and lb and (la != str(a) or lb != str(b))
        else ''
    )


def pgs(ns):
    return ', '.join(
        [pg(n) for n in sorted({n for n in ns if n is not None}, key=int)]
        + ([NO_PAGE] if any(n is None for n in ns) else [])
    )


CONTROLS = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')  # not a tab or a line break, which are spaces in a table


def show_controls(text: object) -> str:
    """The text with a mark such as "[control U+0007]" for each control character: nothing prints one, and a program may show or speak it anyhow.
    Before anything that takes white space together, since Python counts some of them as white space."""
    return CONTROLS.sub(lambda m: f'[control U+{ord(m[0]):04X}]', str(text or ''))


def exact_cell(text: object) -> str:
    """All of a text of the PDF for a cell of a table, with its "|" and its control characters; only a link is taken apart, as in cell()."""
    return in_cell(re.sub(r'\s+', ' ', show_controls(text)).strip()).replace('](', '] (')


def cell(t, n=400):
    return (
        excerpt(show_controls(t), n=n).replace('|', '/').replace('](', '] (')
    )  # a book's or a person's text in a table: '|' would end the cell, '](' make a link


def nc(v):
    return 'not counted' if v is None else v  # a count the verify file left empty


# 124b: the pipeline's own checks of problems the AI reports only sometimes (verify.py, lib/structrows.py): counted executor
# items, at most ten a book (unreachable text; running heads no band rule names; lines that may be running heads; running heads a
# rule without a band names, 140r L1; numbered equations, 181c; math fonts; large first letters, from apply.py's log; what is left of the endnotes built from their
# printed lines; notes marked *; "Structure to check"). A running head a
# band rule names joins that rule's result (70c A-report) as "still read", never a second item
HEADS_ONCE = samewords.still_read(digest.get('repeated_lines') or [], log)
if HEADS_ONCE and not any(str(d.get('what', '')).startswith(samewords.ONCE) for d in log.get('deferred') or []):
    log.setdefault('deferred', []).append(samewords.once_deferral(HEADS_ONCE, pg))
    record['apply']['deferred'] = log['deferred']
HEADS_LEFT = []
if 'headings_left' in run:  # the AI was asked to name every heading
    _open = headcover.still_open(digest, wo, run['headings_left'], log)
    HEADS_LEFT = [
        elems[h['obj']]
        for h in [*(digest.get('headings') or []), *(digest.get('headings_not_shown') or [])]
        if h['obj'] in _open and h['obj'] in elems
    ]
if HEADS_LEFT and not any(
    str(d.get('what', '')).startswith(headcover.LEFT) for d in log.get('deferred') or []
):  # a person's review may have named some since
    log.setdefault('deferred', []).append(headcover.deferral(HEADS_LEFT, pg))
    record['apply']['deferred'] = log['deferred']
SR_BY_RULE = {}
SR_SAID = structrows.contents_said(
    ver.get('structure_rules'), wo.get('deferrals')
)  # contents pages an AI deferral names too: its row says so
SR_ITEMS = structrows.contents_said(
    ver.get('structure_rules'), wo.get('deferrals'), 'items'
)  # the same for contents items that hold several entries (#227)
SR_MATH = structrows.math_said(
    ver.get('structure_rules'), wo.get('deferrals')
)  # and for pages with numbered equations or a math font an AI deferral about math names
if ver.get('structure_rules') and not any(
    str(d.get('what', '')).startswith(structrows.PREFIXES) for d in log.get('deferred') or []
):
    _tr = (wo.get('artifacts') or {}).get(
        'text_rules'
    ) or []  # 135c: an any-band rule's own "was not hidden" item counts its heads
    _any = frozenset(
        n
        for d in log.get('deferred') or []
        for n in d.get('rules') or [d.get('rule')]
        if isinstance(n, int) and 0 < n <= len(_tr) and (_tr[n - 1].get('band') or 'any') == 'any'
    )
    _kept = [
        {'band': x['edge'], 'titles': [x]}
        for x in (log.get('lines_kept') or []) + (log.get('hidden_odd') or [])
        if x.get('edge') and (x.get('kept') or x.get('found') and x.get('choice') == 'keep')
    ]
    _kept += [
        {
            'band': z,
            'titles': (log.get('drawing_lines') or [])
            + [
                x
                for b in log.get('band_rules') or []
                if b['band'] == z
                for x in b.get('kept') or []
                if x['by'] == 'drawing'
            ],
        }
        for z in ('top', 'bottom')
    ]  # #227 (296r): read here too, with the drawing that is kept on another page
    _br = (log.get('band_rules') or []) + _kept  # 287: a line kept on purpose isn't a running head that is still read
    _sr_rows, SR_BY_RULE = structrows.rows(
        ver['structure_rules'],
        _tr,
        _br,
        pg,
        pgr,
        _any,
        SR_SAID,
        SR_ITEMS,
        SR_MATH,
        log.get('drop_caps'),
        structrows.reference_pages(wo.get('sections'), log.get('backmatter')),
        structrows.possible_heads(
            ver['structure_rules'], digest.get('repeated_lines') if digest.get('repeated_lines_format') else None, _br
        ),
        (log.get('backmatter') or {}).get('untagged_entries') or (),
    )
    if _sr_rows:
        log.setdefault('deferred', []).extend(_sr_rows)
        record['apply']['deferred'] = log['deferred']
    _guard = {(g.get('index'), g.get('page')) for g in log.get('text_rule_guard') or []}
    for _b in log.get('band_rules') or []:
        _sr = SR_BY_RULE.get(_b['rule'])
        if not _sr or _b.get('still_read'):
            continue  # once: a second report of the same log adds nothing
        for _x in _sr:  # 137b: the rule's area is verify's (lib/bands.py), so why it stayed is named
            _x['why'] = (
                'the line guard kept it: body text shares its tag'
                if (_b['rule'], _x['page']) in _guard
                else 'the rule names it, but it was not matched on this page'
            )
        _b['still_read'] = _sr
        _ps = sorted({x['page'] for x in _sr})
        _near = f'still read near the {"top" if _b["band"] == "top" else "bottom"} of the page on {structrows.first_pages(_ps, pg)}, although the rule names it'
        _own = next((d for d in log.get('deferred') or [] if d.get('rule') == _b['rule']), None)
        if _own:  # the rule's own item (70c): the same row, its pages widened
            _own['pages'] = sorted(set(_own.get('pages') or []) | set(_ps))
            _own['why'] = (_own.get('why') or '') + f'; also {_near}'
        else:
            _lbl = topics.clean_rh_label(_b['label']) or _b['label']
            _kind = 'head' if _b['band'] == 'top' else 'foot'
            _whys = collections.Counter(x['why'] for x in _sr)
            log.setdefault('deferred', []).append(
                {
                    'what': f'running {_kind} "{_lbl}" (rule {_b["rule"]}) {_near}',
                    'pages': _ps,
                    'rule': _b['rule'],
                    'why': '; '.join(f'{w} ({n} line{"" if n == 1 else "s"})' for w, n in _whys.most_common())
                    + '; check them on the page and mark them as decoration',
                }
            )
            record['apply']['deferred'] = log['deferred']
record['apply']['rows_answer'] = (
    True  # 212b L4: this report compares the AI's deferrals with the rows above; an older one didn't (lib/glance.py)
)
SR_DONE = structrows.answered(
    ver.get('structure_rules'), wo.get('deferrals'), log
)  # AI deferrals the pipeline answers in full: listed, not counted (#227)
PAGE_NOTES = structrows.page_notes(
    ver.get('structure_rules'), wo.get('deferrals'), PLAB, log
)  # what the pipeline found or did on an AI deferral's pages
from lib import latefig as LF_, readorder as RO0_

_mv_no = [
    x['item'].get('pages')
    for x in val.get('dropped') or []
    if x.get('where') == 'move_section' and isinstance(x.get('item'), dict)
] + [m.get('pages') for m, sm in zip(RO0_.moves(wo), log.get('section_moves') or []) if sm is None]
for _i, _t in LF_.unmoved(
    wo.get('deferrals'),
    [p for p in _mv_no if isinstance(p, list) and len(p) == 2 and all(isinstance(x, int) for x in p)],
    {x['page']: x['after'] for x in (((ver.get('wcag') or {}).get('section_order') or {}).get('late') or [])},
).items():
    PAGE_NOTES[_i] = f'{PAGE_NOTES[_i]} {_t}' if _i in PAGE_NOTES else _t


def hand_edit_tags(he):
    """The "Edited by hand" lines for the tag changes (lib/tagdiff.py, #101). A hand edit imported before tags were
    compared has no tags_compared: nothing is said, since nothing was looked at."""
    if 'tags_compared' not in he:
        return []
    if not he['tags_compared']:
        return [
            '',
            line(
                f'- Tags were not compared: {he.get("tags_why") or "the tags could not be read"}.', key='hand_edit:tags'
            ),
        ]
    if he.get('tags_rebuilt'):
        return [
            '',
            line(
                '- **CHECK: the tags were rebuilt in the edit**: most of them match no tag in the file it was made from (as after '
                "Acrobat's Autotag), so they are not listed one by one. Check the reading order, headings and tables of the whole PDF.",
                key='hand_edit:tags_rebuilt',
            ),
        ]

    def total(k):
        return he.get(f'{k}_total') or len(he.get(k) or [])

    def more(k):
        return f' (the first {len(he[k])} of {total(k)})' if he.get(f'{k}_total') else ''

    out = []
    op = he.get('order_pages') or []
    if op:
        out += [
            '',
            line(
                f'- **CHECK: the reading order changed on {pgs([x["page"] for x in op])}**{more("order_pages")}: '
                + ('a tag is' if sum(x.get('moved') or 0 for x in op) == 1 else 'tags are')
                + ' now read at another place. '
                'Listen to these pages in order and compare them with the print.',
                key='hand_edit:order',
                pages=[x['page'] for x in op],
            ),
            '',
            '| Page | Tags read at a new place | First of them |',
            '|---|---|---|',
        ]
        out += [
            f'| {pg(x.get("page"))} | {x.get("moved") or 0} | "{in_cell(excerpt(x.get("text"), n=80)) or "no text"}" |'
            for x in op
        ]
    tb = he.get('tables') or []
    if tb:
        out += [
            '',
            line(
                f'- **CHECK: {total("tables")} table{"s" if total("tables") != 1 else ""} changed in the edit**{more("tables")}: '
                'check that each data cell is still read with its headers.',
                key='hand_edit:tables',
                pages=[x['page'] for x in tb],
            ),
            '',
            '| Page | Change | Rows before → after | Header cells before → after | Cells with a new scope | Cells changed or added |',
            '|---|---|---|---|---|---|',
        ]
        for x in tb:
            if x.get('change') == 'structure':
                r, h = x.get('rows') or [0, 0], x.get('header_cells') or [0, 0]
                out.append(
                    f'| {pg(x.get("page"))} | structure | {r[0]} → {r[1]} | {h[0]} → {h[1]} | {x.get("scope_changed", 0)} | {x.get("cells_changed", 0)} |'
                )
            else:
                out.append(
                    f'| {pg(x.get("page"))} | table {"tagged" if x.get("change") == "added" else "no longer tagged as a table"} | '
                    f'{x.get("rows", 0)} rows | not compared | not compared | not compared |'
                )
    hd = he.get('headings') or []
    if hd:
        out += [
            '',
            line(
                f'- {total("headings")} heading change{"s" if total("headings") != 1 else ""} in the edit{more("headings")}, '
                f"on {pgs([x['page'] for x in hd])}: check that the heading levels still follow the PDF's outline.",
                key='hand_edit:headings',
                pages=[x['page'] for x in hd],
            ),
            '',
            '| Page | Heading | Change |',
            '|---|---|---|',
        ]
        out += [
            f'| {pg(x.get("page"))} | "{in_cell(excerpt(x.get("text"), n=80)) or "no text"}" | '
            + (
                {
                    'level': f'{x.get("before")} → {x.get("after")}',
                    'added': f'made a heading ({x.get("level")})',
                    'removed': f'no longer a heading (was {x.get("level")})',
                }.get(x.get('change'), 'changed')
            )
            + ' |'
            for x in hd
        ]
    tr = he.get('tags_removed') or []
    if tr:
        out += [
            '',
            line(
                f'- **CHECK: {total("tags_removed")} tag{"s" if total("tags_removed") != 1 else ""} removed in the edit**{more("tags_removed")}, '
                f'on {pgs([x["page"] for x in tr])}: the text is still on the page but screen readers skip it. Tag it again in Acrobat, '
                'or check that it is meant to be decoration.',
                key='hand_edit:tags_removed',
                pages=[x['page'] for x in tr],
            ),
            '',
            '| Page | Tag it had | Text | Now |',
            '|---|---|---|---|',
        ]
        out += [
            f'| {pg(x.get("page"))} | {x.get("role") or "not recorded"} | "{in_cell(excerpt(x.get("text"), n=80))}" | '
            + ('marked as decoration' if x.get('now') == 'artifact' else 'in no tag')
            + ' |'
            for x in tr
        ]
    rl = he.get('roles') or []
    if rl:
        out += [
            '',
            line(
                f'- **CHECK: {total("roles")} tag{"s" if total("roles") != 1 else ""} given another role in the edit**{more("roles")}, '
                f'on {pgs([x["page"] for x in rl])}: a screen reader now announces each as its new role. Check that the new role fits the print.',
                key='hand_edit:roles',
                pages=[x['page'] for x in rl],
            ),
            '',
            '| Page | Text | Role before | Role after |',
            '|---|---|---|---|',
        ]
        out += [
            f'| {pg(x.get("page"))} | "{in_cell(excerpt(x.get("text"), n=80)) or "no text"}" | {tagdiff.role_words(x.get("before"))} | {tagdiff.role_words(x.get("after"))} |'
            for x in rl
        ]
    ls = he.get('lists') or []
    if ls:
        out += [
            '',
            line(
                f'- **CHECK: {total("lists")} list{"s" if total("lists") != 1 else ""} with items merged or split in the edit**{more("lists")}, '
                f'on {pgs([x["page"] for x in ls])}: a screen reader announces the items and their count differently. Check that each item is still one item of the list.',
                key='hand_edit:lists',
                pages=[x['page'] for x in ls],
            ),
            '',
            '| Page | First changed item | Items before → after |',
            '|---|---|---|',
        ]
        out += [
            f'| {pg(x.get("page"))} | "{in_cell(excerpt(x.get("text"), n=80)) or "no text"}" | {(x.get("items") or [0, 0])[0]} → {(x.get("items") or [0, 0])[1]} |'
            for x in ls
        ]
    return out


def xl(build, **kw):
    """A line built by build(X), where X(text) is an excerpt of book text (about 100 characters, at a word boundary);
    each excerpt's whole text goes with the line, for review.html's \"show full text\". In a table row it stays in its cell."""
    f = []
    in_row = build(str).startswith('|')
    return line(build(lambda t: in_cell(excerpt(t, f)) if in_row else excerpt(t, f)), full=f, **kw)


def page_ranges(ns):
    """Every page, as collapsed ranges where they exist (\"PDF 12–40 (printed 3–31), PDF 52\")."""
    ps = sorted({int(n) for n in ns if n is not None})
    runs = []
    for n in ps:
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ', '.join(pgr(a, b) for a, b in runs)


reportoutcomes.pages_to_look_first(log, ver, wo, page_ranges)


def pages_in_log() -> dict[str, int]:
    """{tag: its page} from apply.py's log, which finds the page of a tag that names none from the tags around it and inside it."""
    checked = log.get('actual_text_checked') or {}
    rows = [
        *((log.get('spoken_text') or {}).get('items') or []),
        *(checked.get('accepted_different') or []),
        *(checked.get('rejected') or []),
    ]
    found = {str(row.get('obj')): row.get('page') for row in rows}
    for row in log.get('rejected') or []:
        if named := re.fullmatch(r'\w+ (\d+ \d+)', str(row.get('op'))):
            found.setdefault(named.group(1), row.get('page'))
    return {obj: page for obj, page in found.items() if page}


LOG_PAGES = pages_in_log()


def tag_page(obj: str) -> int | None:
    return elems.get(obj, {}).get('page') or LOG_PAGES.get(obj) or figs.get(obj, {}).get('page')


def few_spaces(intake: dict | None) -> bool:
    """Whether the book's text layer, as intake counted it, marks fewer than one word break in ten with a space character. False when it wasn't
    counted: a PDF that came with tags has no intake."""
    counted = (intake or {}).get('word_breaks') or {}
    spaces, gaps = counted.get('space_characters') or 0, counted.get('gaps_only') or 0
    return spaces * 9 < gaps


def joined_headings(log: dict, intake: dict | None = None) -> list[str]:
    """The headings that a label or a subtitle was joined to, each once, with the text that the finished PDF has. A log from before apply.py read
    that text (`joined_headings`) names the lines and their titles only."""
    joined, rows = log.get('joined') or [], log.get('joined_headings')
    if not joined or rows == []:
        return []
    if rows is None:
        return [
            "Labels and subtitles joined to their chapter's title. How each heading reads now was not recorded:",
            '',
            '| Page | Text | Joined to |',
            '|---|---|---|',
            *(f'| {pg(row.get("page"))} | {exact_cell(row["text"])} | {exact_cell(row["into"])} |' for row in joined),
            '',
        ]
    few = few_spaces(intake)
    # a page that was read by OCR since has a new text, which the count is not about
    read_since = set(((intake or {}).get('ocr') or {}).get('pages_with_ocr_text') or [])

    def whole(row: dict) -> bool:
        return few and row.get('page') not in read_since

    def check(row: dict) -> str:
        named = [f'"{exact_cell(a)}" and "{exact_cell(b)}"' for a, b in row['touching']]
        more = f', and in {len(named) - 5} more places' if len(named) > 5 else ''
        places = ', '.join(named[:5]) + more
        if whole(row):
            return (
                f'**CHECK** the whole heading. Its lines meet at {places}' if named else 'A space where its lines meet'
            )
        return f'**CHECK**: no space between {places}' if named else 'OK'

    out = [
        "Labels and subtitles read as part of their chapter's title. The heading is shown exactly as its text stands in the PDF:",
        '',
        '| Page | Lines joined | Heading in the PDF | Spaces between words |',
        '|---|---|---|---|',
        *(
            f'| {pg(row.get("page"))} | {exact_cell(" · ".join(row["lines"]))} | {exact_cell(row["text"])} | {check(row)} |'
            for row in rows
        ),
        '',
    ]
    touching = [whole(row) for row in rows if row['touching']]
    if count := touching.count(False):
        out[:0] = [
            f'**Check the spaces in {count} joined heading{"" if count == 1 else "s"}.** Some words touch in the PDF, so a screen reader may read two words as one. '
            "Listen to each heading marked CHECK below, and add the missing space in the PDF's tags where it is required.",
            '',
        ]
    if count := touching.count(True):
        out[:0] = [
            f"**Check how {count} joined heading{' reads' if count == 1 else 's read'} aloud.** Words in this book's text layer rarely have spaces between them; "
            'check how the whole heading reads aloud. One space added where its lines meet may not be enough.',
            '',
        ]
    return out


def orphan_runs(count: int | None) -> str:
    return f'{nc(count)} orphan run{"" if count == 1 else "s"}'


def on_pg(n):
    return f'on {pg(n)}' if n is not None else f'({NO_PAGE})'


def by_page(items, key=lambda x: x.get('page')):
    return sorted(items, key=lambda x: (key(x) is None, key(x) or 0))


t = ver.get('tree', {})
hd = ver.get('headings', {})
fg = ver.get('figures', {})
doc = ver.get('doc', {})


def ok(cond):
    return 'OK' if cond else '**CHECK**'


nt = ver.get('notes') or {}
bm = ver.get('bookmarks') or {}
uo = ver.get('untagged_objects') or {}
fo = ver.get('fonts') or {}
ocr_unread = sorted(
    {x['font'] for x in fo.get('unreadable') or [] if 'OCR' in x['font'] or 'GlyphLess' in x['font']}
    | {x['font'] for x in (log.get('ocr_fonts') or {}).get('left') or [] if 'could not be read' in x.get('why', '')}
)
pl = log.get('paths') or {}
n_paths = ver.get('untagged_paths', (uo.get('by_kind') or {}).get('path', 0))
pfw = log.get('page_figures') or {}
vpf = {x['page']: x for x in ver.get('page_figures') or []}
pfw_wrapped = pfw.get('wrapped') or []
pfw_left = pfw.get('left') or []
pfw_noalt = [w for w in pfw_wrapped if not vpf.get(w['page'], {}).get('alt', w.get('alt'))]
pfw_bad = [p for p, x in vpf.items() if x.get('figures') != 1 or x.get('untagged_left')]
low_res = sorted(
    digest.get('low_resolution') or [], key=lambda x: (x['page'], x['ppi'])
)  # issue #97: the audit's list, for a person
LOW_RES_LISTED = 20
stc = ver.get('structure')
idx = ver.get('index')
et = log.get('empty_tags') or {}
et_lost = [h for h in et.get('headings') or [] if not h.get('found')]
rb = run.get('reply_blocks')
# veraPDF, WCAG 2.2 machine profile: before (original) and after (result). Only rules in WCAG scope count toward WCAG;
# every failed rule (PDF/UA-only too) is compared: fixed, still failing, newly failing, or failing more often.
v_before, v_after = vera_before, ver.get('verapdf')


def v_ran(v):
    return bool(v) and 'not_run' not in v


def v_wcag(v):
    return {r['id']: r for r in v['rules'] if r['scope'] == 'wcag'} if v_ran(v) else {}


def v_all(v):
    return {r['id']: r for r in v['rules']} if v_ran(v) else {}


v_both = verarules.comparable(v_before, v_after)  # never two results made with different sets of rules (#227)
v_apart = v_ran(v_before) and v_ran(v_after) and not v_both


def v_state(v, when):
    if v is None:
        return f'{when}: not recorded (made before veraPDF was added to the pipeline)'
    if 'not_run' in v:
        return f'{when}: {v["not_run"]}'
    t_ = v['totals']
    return (
        f'{when}: {t_["wcag_failed_rules"]} WCAG rule{"" if t_["wcag_failed_rules"] == 1 else "s"} failed ({t_["wcag_failed_checks"]:,} place{"" if t_["wcag_failed_checks"] == 1 else "s"})'
        + (', with a different set of rules' if v_apart and v is v_before else '')
    )


VB, VA = v_all(v_before), v_all(v_after)
v_fixed = [k for k in VB if k not in VA] if v_both else []
v_new = [k for k in VA if k not in VB] if v_both else []
v_worse = [k for k in VA if k in VB and VA[k]['failed'] > VB[k]['failed']] if v_both else []
v_still = [k for k in VA if k in VB] if v_both else []


def v_status(k):
    return (
        '**newly failing**'
        if k in v_new
        else '**failing more often**'
        if k in v_worse
        else 'still failing'
        if k in v_still
        else 'fixed'
        if k in v_fixed
        else ''
    )


wc = ver.get('wcag')
con = contrast_.of(record)  # text contrast (verify.py, lib/contrast.py); None for a run made before the check
so = (wc or {}).get('section_order')  # sections read away from their printed place (verify.py, lib/readorder.py)
ra = ((wc or {}).get('reading_order') or {}).get(
    'read_across'
)  # pages in columns read straight across them; None: a run made before this check
prd = log.get('page_readings') or []  # apply.py: each page read by the AI, words paired and changed
# #95: the pages read and paid for (page_reads_run.json, or the earlier record's), and the listed pages never read
#      (an earlier record keeps each page without its text: there a page that finished ("stop") counts as read)
# #119: CJK pages (kind cjk) have their own row; the Hawaiian row counts Hawaiian pages only, as before
_is_cjk = lambda x: isinstance(x, dict) and x.get('kind') == 'cjk'
prd_cjk = [x for x in prd if _is_cjk(x)]
prd = [x for x in prd if not _is_cjk(x)]
pr_listed_cjk = [p for p in pr_listed if _is_cjk(p)]
pr_listed = [p for p in pr_listed if isinstance(p, dict) and not _is_cjk(p)]
_pr_pages = (pr_run or {}).get('pages') or []
pr_read = {
    x.get('page')
    for x in _pr_pages
    if not _is_cjk(x) and x.get('finish') == 'stop' and ((x.get('text') or '').strip() if 'text' in x else True)
}


def for_passage(x):
    return 'in_passages' in x or 'passages_refused' in x  # #227: read for a passage, the rest of the page left alone


pr_pass = [x for x in prd if for_passage(x)]
pr_unread = sorted({p.get('page') for p in pr_listed if isinstance(p, dict)} - pr_read - {x.get('page') for x in prd})
cjk_read = {x.get('page') for x in _pr_pages if _is_cjk(x) and x.get('finish') == 'stop'}
cjk_refused = sorted(x.get('page') for x in _pr_pages if _is_cjk(x) and x.get('finish') == 'refused')
cjk_applied = [x for x in prd_cjk if not x.get('draft')]
cjk_drafts = sorted(x['page'] for x in prd_cjk if x.get('draft'))
cjk_part = [
    x for x in cjk_applied if x.get('unplaced')
]  # #227: attached, but part of the reading is nowhere in the page's text (an older record doesn't say)
cjk_unread = sorted(
    {p.get('page') for p in pr_listed_cjk} - cjk_read - {x.get('page') for x in prd_cjk} - set(cjk_refused)
)
ow = log.get('ocr_words') or {}
ow_forms = ow.get('by_form') or []
ow_missing = [x for x in ow_forms if not any(x.get(k) for k in ('found', *ocrwords_.MET))]
ow_single = okinaplaces.full_single(ow)  # places corrected one by one: never part of a form's own count
ow_single_words = f' and {ow_single} place{"" if ow_single == 1 else "s"} read one by one' if ow_single else ''
ow_short = [
    x for x in ow_forms if x.get('not_placed')
]  # #224: corrected in only some of its places, or in none the pipeline can follow
ocx = (log.get('ocr_corrections') or {}).get('pages') or []  # #210: pages a person corrected on the review page
ocx_on = [x for x in ocx if x.get('attached')]
ocx_off = [x for x in ocx if not x.get('attached')]


def _by(xs):
    return '; '.join(
        f'{pgs([x["page"] for x in g])} by {w} on {DT.day(d)}'
        for (w, d), g in itertools.groupby(
            sorted(xs, key=lambda x: (str(x.get('reviewer')), str(x.get('date')), x['page'])),
            key=lambda x: (x.get('reviewer'), x.get('date')),
        )
    )


for d_ in (
    log.get('deferred') or []
):  # #227: apply.py didn't meet these words, so the audit's list says where they were read
    if re.match(r'\d+ OCR word forms? with a reading', str(d_.get('what') or '')) and 'pages' not in d_:
        mine_ = [w for w in digest.get('ocr_words') or [] if w.get('text') in {x['text'] for x in ow_missing}]
        if any(w.get('pages') for w in mine_):
            d_['pages'] = sorted({p for w in mine_ for p in w.get('pages') or []})
SPAN_WHY = {
    'visible': 'where the page itself shows that text',
    'font': "where the PDF doesn't say which letter is which",
    'draft': 'in an AI reading a person approved',
}


def spans_why(xs):
    """Why some words got spoken text, each reason with its count (apply.py spans_why, #224); '' for a record that doesn't say."""
    c = collections.Counter()
    for x in xs:
        c.update(x.get('spans_why') or {})
    return ', '.join(f'{c[k]} {w}' for k, w in SPAN_WHY.items() if c.get(k))


def spans_note(xs):
    """The sentence on the OCR text pieces that got spoken text; '' when every one was rewritten."""
    k = sum(x.get('spans') or 0 for x in xs)
    w = spans_why(xs)
    return (
        (
            f'{k} OCR text piece{" keeps its" if k == 1 else "s keep their"} OCR text underneath and got spoken text (ActualText) instead'
            + (f': {w}' if w else '')
            + '. Search finds the OCR text there, and some reading programs ignore spoken text. '
        )
        if k
        else ''
    )


ow_run = run.get('ocr_words') or {}
# a reused reply written for another OCR-word list (decide.py: list changed, or no fingerprint): none of today's forms was read by it
ow_stale = bool(run.get('response_from')) and ow_run.get('reply_check') not in (None, 'same list')
ow_stale_why = (
    plainwhy.old_list(ow_run.get('reply_check_why') or '') or 'the word list it was written for could not be checked'
)


def no_text_lines():
    """B1.1: the scanned pages that intake left without text: what a person decided about each, and the text put back."""
    from lib import ocrpages as OP

    out, back = [], log.get('restored_text') or {}

    def item(ps, words, key):
        out.append(line(f'- {words}', key=key, pages=sorted(ps)))

    if ps := OP.undecided(intake):
        item(
            ps,
            f"Scanned pages without OCR text, not decided yet: {pgs(ps)}. A person compares each with its image on the review page's OCR Text section.",
            'intake:no-text',
        )
    for d, ps in OP.together((d, {p}) for p, d in OP.decisions(intake).items() if d['choice'] == OP.PICTURE):
        item(
            ps,
            f'Scanned pages marked as picture only by {nolink(d.get("reviewer") or "a person")} on {DT.day(d.get("date"))}: {pgs(sorted(ps))}.',
            f'intake:picture-only:{min(ps)}',
        )
    if ps := OP.with_choice(intake, OP.REPAIR):
        item(ps, f'Text to add by hand, because OCR could not read it: {pgs(ps)}.', 'intake:add-by-hand')
    for r in back.get('pages') or []:
        level = str(r.get('read_as') or 'P')
        n_ = r.get('paragraphs') or 0
        many = (r.get('words') or 0) >= prepinput.PLAIN_WORDS
        how = (
            f'read as one heading (level {level[1:]})'
            if level != 'P'
            else 'tagged as plain paragraphs'
            if many
            else f'read as {n_} paragraph{"" if n_ == 1 else "s"}'
        )
        item(
            [r['page']],
            f'OCR text put back on {pg(r["page"])}, as {nolink(r.get("reviewer") or "a person")} asked: {r.get("words")} words, {how}'
            + (
                '. Headings, lists and tables on this page are not marked: compare its order with the page.'
                if many and level == 'P'
                else '.'
            )
            + (
                ' The page image is marked as decoration.'
                if any(x.get('page') == r['page'] for x in (log.get('text_pages') or {}).get('as_text') or [])
                else ''
            ),
            f'intake:restored:{r["page"]}',
        )
    for x in back.get('refused') or []:
        item(
            [x['page']],
            f'The OCR text of {pg(x["page"])} was asked for and could not be put back: {x["why"]}.',
            f'intake:not-restored:{x["page"]}',
        )
    return out


def ocr_approval_rows():
    """A person's approval of the OCR text: what intake added, or an existing layer that its test flagged; an edited copy's row too (#224)."""
    row = G0.approval_row(intake, record)
    return [(G0.OCR_ROW, ok(row[0]), row[1])] if row else []


def intake_rows():
    tt = intake.get('text_test') or {}
    o = intake.get('ocr') or {}
    fl = intake.get('flags') or []
    sc, ol_v = (
        tt.get('scope') or {},
        (intake.get('ocr_layer_test') or {}).get('verdict'),
    )  # #227: which pages hold the book's text
    ns = len([r for r in tt.get('pages', []) if 'cer' in r])
    v, med = tt.get('verdict'), tt.get('median_cer')

    def fpages(what):
        return sorted({p for f in fl if f['what'] == what for p in f.get('pages') or []})

    rows = [
        (
            'Text layer agrees with OCR of the page (checklist 1.2)',
            ok(v in ('usable', 'not tested')),
            {
                'usable': f'usable: {G0.differ_words(med)} on a typical page ({ns} sample page{"s" if ns != 1 else ""})'
                if med is not None
                else 'usable',
                'not tested': "no page had a text layer: every page was OCR'd",
                'doubtful': f'doubtful: {G0.differ_words(med)} on a typical page (5 to 15 is doubtful): compare a few pages by eye'
                if med is not None
                else 'doubtful',
                'unusable': f'unusable ({G0.differ_words(med)} on a typical page): FORCE_OCR=1 replaced it with OCR text over page images'
                if med is not None
                else 'unusable',
                'not scored': 'not scored (too little text, or mostly CJK, on the sample pages)',
            }.get(v, v or 'not tested'),
        )
    ]
    if (
        sc.get('body') == 'scanned' and v == 'not enough pages scored'
    ):  # #227: the digital-text test saw at most a cover; the next row answers for the book
        front = (
            f'. The digital page{"s" if len(sc["front"]) > 1 else ""} in front ({pgs(sc["front"])}) {"were" if len(sc["front"]) > 1 else "was"} not tested'
            if sc.get('front') and not tt.get('scored')
            else ''
        )
        few = ol_v == 'usable' and (sc.get('body_scored') or 0) < 5
        rows = [
            (
                'Text layer agrees with OCR of the page (checklist 1.2)',
                ok(not few),
                (
                    f'only {sc.get("body_scored") or 0} scanned sample page{"" if sc.get("body_scored") == 1 else "s"} could be compared: a person should compare a few pages by eye'
                    if few
                    else "not tested on its own: the PDF's text is on scanned pages (next row)"
                )
                + front,
            )
        ]
    ol = intake.get('ocr_layer_test')
    if ol:  # an existing OCR layer on scanned pages, read again by a different model
        d, med_o = ol.get('diacritics'), ol.get('median_cer')
        bad = sorted(r['page'] for r in ol.get('pages') or [] if r.get('cer') is not None and r['cer'] > 0.05)
        txt = (
            {
                'usable': 'closely matches a second machine reading' if sc else 'usable',
                'doubtful': 'doubtful',
                'unusable': 'unusable',
            }.get(ol.get('verdict'), 'not checked: no sample page could be scored')
            + (
                f': {G0.differ_words(med_o)} on a typical page ({ol.get("scored")} sample pages)'
                if med_o is not None
                else ''
            )
            + ('. No person has read it' if sc and ol.get('verdict') == 'usable' else '')
            + (f'; pages where more than 5 in 100 differ: {pgs(bad)}' if bad and ol.get('verdict') != 'usable' else '')
            + (
                f'; diacritics missing from the layer ({d["marked_vowels_ocr"]} marked vowels read, {d["marked_vowels_layer"]} in the layer: '
                f'{pgs(d.get("pages") or [])})'
                if d
                else ''
            )
        )
        rows.append(
            (
                'Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1)',
                ok(ol.get('verdict') == 'usable' and not d),
                txt,
            )
        )
        ck = ol.get('cjk_kept')
        if ck and ck.get('pages'):  # review 06 H1: kept at intake's CJK stop (KEEP_CJK_PAGES): not an OCR approval

            def cnt_(p_):
                c_ = (ck.get('counts') or {}).get(str(p_)) or {}
                return (
                    f'{pgs([p_])}: {c_["cjk_characters"]} CJK characters read'
                    + (f', {c_["cjk_distinct"]} different' if c_.get('cjk_distinct') is not None else '')
                    if c_.get('cjk_characters') is not None
                    else pgs([p_])
                )

            who = (
                f'{str(ck["by"]).replace("|", "/")}, {DT.day(ck.get("at"))}'
                if ck.get('by')
                else DT.day(ck.get('at'))
                if ck.get('at')
                else 'kept from the command line, no name recorded'
            )
            rows.append(
                (
                    'CJK text not in the layer (checklist 3.7)',
                    'CHECK',
                    f'kept by a person on {pgs(ck["pages"])} ({who}): '
                    + '; '.join(cnt_(p_) for p_ in ck['pages'])
                    + '. These pages go to the AI as pictures; any Chinese, Japanese or Korean text '
                    'on them is not in the text layer',
                )
            )
    rc = intake.get('reocr_choice') or {}
    if rc.get('answer') and rc['answer'] != 'keep':  # review 08 C5: chosen at intake's CJK stop in the app
        from review.ocr import choice_name

        who = f', chosen by {str(rc["by"]).replace("|", "/")}' if rc.get('by') else ', chosen at the stop'
        rows.append(
            (
                "Language chosen at intake's CJK stop (checklist 3.7)",
                'OK',
                f'{choice_name(rc["answer"]) or rc["answer"]}{who}'
                + (f' on {DT.day(rc.get("when"))}' if rc.get('when') else '')
                + (
                    f' after the check read CJK characters the layer lacked on {pgs(rc["stop_pages"])}'
                    if rc.get('stop_pages')
                    else ''
                )
                + f": {len(rc.get('pages') or [])} pages with OCR text read again in it (the old text kept in intake's records)",
            )
        )
    sp = intake.get('spreads')
    if sp:  # two printed pages per PDF page: read half by half after auto-tagging
        rr = ((intake.get('checks') or {}).get('spreads_reordered') or {}).get('pages') or {}
        moved = [
            int(p) for p, v in rr.items() if v.get('reordered', v.get('switches_before') != v.get('switches_after'))
        ]
        rows.append(
            (
                'One printed page per PDF page (checklist 4.1, 6.1–6.4)',
                ok(False),
                f'{len(sp["pages"])} PDF pages hold two printed pages ({pgs(sp["pages"])}); tag tree reordered half by half, '
                f'{sp.get("order", "left half first")}, on {len(moved)} of them'
                + ("; the rest kept the tagger's order" if len(moved) < len(sp['pages']) else ''),
            )
        )
    runs = fpages('Words run together')
    if o.get('mode') == 'force':
        rows.append(
            (
                'Words separated in the text layer (checklist 3.4)',
                'OK',
                'the original text layer was replaced by OCR text',
            )
        )
    else:
        rows.append(
            (
                'Words separated in the text layer (checklist 3.4)',
                ok(not runs),
                'yes on every sample page' if not runs else 'fewer word breaks than the printed page on ' + pgs(runs),
            )
        )
    if o:
        n = len(o.get('pages_with_ocr_text') or [])
        issues = [
            x
            for x in (
                'Low-resolution scans',
                'OCR language',
                'OCR characters not mapped',
                'OCR',
                'CJK OCR: needs a person',
                'OCR text looks like junk',
                'Empty text objects left',
            )
            if any(f['what'] == x for f in fl)
        ]
        rows.append(
            (
                'OCR text added where pages had none (checklist 3.1)',
                ok(not issues),
                (
                    f'{n} page{"s" if n != 1 else ""} ({o.get("mode")} mode, Tesseract {intake["tools"].get("tesseract")}, '
                    f'{(intake.get("language") or {}).get("ocr_lang")})'
                    if n
                    else 'no image-only page held text'
                )
                + ('; ' + '; '.join(issues) + ' (see "Intake: OCR and Auto-tagging")' if issues else ''),
            )
        )
    rows += ocr_approval_rows()
    rows.append(
        (
            'Auto-tagging kept every page as it was',
            'OK',
            f'appearance and text unchanged on all {intake["original"].get("pages")} pages'
            + (" (OCR'd pages: text added)" if o else ''),
        )
    )
    return rows


ofp = log.get('offpage') or {}
fpr = (
    run.get('figure_passes') or {}
)  # figure requests past the first (issue #63): absent on single-request runs, 0 with additional requests alone
mpr = run.get('more_passes') or {}  # additional requests for what the first one had no room for (#227)
UST, UWHY = G0.untagged_state(record)  # #223 A4: whose untagged content it is (lib/glance.py untagged_state)
UWHO = 'the edited PDF' if (ver.get('input') or {}).get('role') == 'handedit' else 'the original'


def untagged_detail(counts):
    """The row's detail: what is untagged, opened by whose it is, ending with whether anything was damaged."""
    where = pgs([p for p, _ in uo.get('top_pages') or [] if isinstance(p, int)])
    if UST == 'input':  # review 06 R6: a count that is zero is left out here only
        counts = ' · '.join(x for x in counts.split(' · ') if not re.match(r'0 ', x))
        return f'Not met by {UWHO}: {counts}' + (f' on {where}' if where else '') + '. Nothing was damaged.'
    if UST == 'not checked':
        return f'Not checked: {counts}. {UWHY[0].upper() + UWHY[1:]}.'
    if UST == 'failed':
        return f'Failed: {counts}' + (f' on {where}' if where else '') + f' ({UWHY}).'
    return counts


def places_wrong_words(verified: dict) -> str:
    """For the row about the text: the OCR words that verify.py found corrected at another place than the one that was read."""
    wrong = (verified.get('ocr_places') or {}).get('wrong') or []
    if not wrong:
        return ''
    return f'; {len(wrong)} OCR word{"" if len(wrong) == 1 else "s"} not corrected where the scan was read: {pgs([x["page"] for x in wrong])}'


def places_not_told_words(verified: dict) -> str:
    """The OCR words read one by one whose place verify.py could not compare with the finished PDF: they are no failure, and no proof either."""
    left = (verified.get('ocr_places') or {}).get('not_told') or []
    if not left:
        return ''
    return (
        f'{len(left)} word{"" if len(left) == 1 else "s"} read one by one could not be found again in the finished PDF, so a person compares '
        f'{"it" if len(left) == 1 else "them"} with the scan: {pgs([x["page"] for x in left])}'
    )


from lib import auditrows, intakerows, tablereview, textpages

t_kept = auditrows.title_kept(wo, wo_ai, doc.get('title'))
from review import leftasis

left_as_is = (rv or {}).get(
    leftasis.KEY
) or []  # #227: what a person chose to leave as it is; it stays a finding, with the name and the day beside it
left_by = lambda kinds, **k: leftasis.who(left_as_is, kinds, DT.day, **k)
old_answer = replay.comparing(rp) and not (
    rp.get('lineage') == 'sealed' and not rp.get('changes')
)  # what the AI was shown then isn't known to be today's selection
audit_rows = auditrows.findings(
    digest,
    wo,
    log,
    page_ranges,
    fulltext,
    ((intake or {}).get('hidden_lines') or {}).get('to_check'),
    {**run, 'answer_saved': old_answer},
    left_by,
    load(tablereview.FILE, base=A, default=None),
    load(textpages.FILE, base=A, default=None),
)  # #227: what the audit marked for a person
from review import altapplied

alt_edit = (
    altapplied.finished(he, os.path.join(R, PDF), rv) if he and rv and prev is None else None
)  # an edit of alt texts only: the finished PDF beside the one it was made from
text_rows = (
    intakerows.findings(intake, page_ranges, (ver.get('structure_rules') or {}).get('math_fonts') or ())
    if intake and intake.get('status') == 'done'
    else []
)  # #227: what intake found about the OCR text
checks = [
    (
        'Every page looks the same as the original',
        ok(ver.get('pixel_pages_differing') == []),
        f'{len(ver["pixel_pages_differing"])} pages differ'
        if ver.get('pixel_pages_differing') is not None
        else 'not checked',
    ),
    (
        'Published text unchanged',
        ok(ver.get('text_pages_changed') == []),
        f'{len(ver["text_pages_changed"])} pages changed' + places_wrong_words(ver)
        if ver.get('text_pages_changed') is not None
        else 'not checked',
    ),
    *(
        [
            (
                'Text moved by a person is read where it was put',
                ok(len(_tm['problems']) == 0 and _tm['checked'] == len(log.get('text_moves') or [])),
                f'{_tm["checked"]:,} checked' + (''.join(f' · {pg(x["page"])}: {x["why"]}' for x in _tm['problems'])),
            )
        ]
        if (_tm := ver.get('text_moves'))
        else []
    ),  # #227 (row 14)
    *(
        [
            (
                'Only alt texts differ from the PDF that was edited',
                ok(alt_edit['same']),
                'compared with the finished PDF'
                if alt_edit['same']
                else f'more differs, so review this PDF in full: {"; ".join(alt_edit["reasons"][:3])}',
            )
        ]
        if alt_edit
        else []
    ),
    *(
        [
            (
                'Hidden lines read aloud again are read at their place',
                ok(None if _hl.get('error') else len(_hl['problems']) == 0),
                f'not checked ({_hl["error"]})'
                if _hl.get('error')
                else f'{_hl["checked"]:,} checked'
                + ''.join(f' · {pg(x["page"])}: {x["why"]}' for x in _hl['problems']),
            )
        ]
        if (_hl := ver.get('restored_lines'))
        else []
    ),
    (
        'All content tagged or marked as decoration',
        ok(UST == 'ok'),
        untagged_detail(
            f'{ver["untagged_chars"] if ver.get("untagged_chars") is not None else "not counted"} untagged characters · {uo["total"] if uo.get("total") is not None else "not counted"} untagged object{"" if uo.get("total") == 1 else "s"}'
            + (
                ' ('
                + ', '.join(
                    f'{v} {k}{"s" if v != 1 and k in ("image", "path") else ""}'
                    for k, v in (uo.get('by_kind') or {}).items()
                )
                + ')'
                if uo.get('total')
                else ''
            )  # "2 images", never "2 image"
            + (
                f' · {ver_lang["not_in_tree"]:,} language tag{"" if ver_lang["not_in_tree"] == 1 else "s"} not in the tag tree'
                if ver_lang.get('not_in_tree')
                else ''
            )
        ),
    ),
    (
        'Untagged paths: none left',
        ok(n_paths == 0),
        f'{n_paths} untagged paths'
        + (
            f' · {pl["artifacted"]} rules, borders and lines marked as decoration by this run'
            if pl.get('artifacted')
            else ''
        )
        + (
            '; left: ' + '; '.join(f'{c} {w.split(":")[0]}' for w, c in (pl.get('left') or {}).items())
            if pl.get('left')
            else ''
        ),
    ),
    (
        'Invisible OCR text: every glyph defined',
        ok(
            not fo.get('ocr_overlay_undefined')
            and not ocr_unread
            and not any(x.get('render_modes') and set(x['render_modes']) == {'3'} for x in fo.get('only_notdef') or [])
        ),
        '; '.join(
            f'{x["font"]}: {x["glyph_references"]} undefined glyph references on {x["pages"]} pages'
            for x in fo.get('ocr_overlay_undefined') or []
        )
        or ('; '.join(f'{x}: its font program could not be read, so it was not checked' for x in ocr_unread))
        or (
            '; '.join(
                f'{x["font"]}: blank glyphs added for {x["glyph_references"]} glyph references on {x["pages"]} pages (replay: no page changed)'
                for x in (log.get('ocr_fonts') or {}).get('replaced') or []
            )
            or 'no undefined glyphs in invisible text'
        ),
    ),
    *(
        [
            (
                'OCR words: every printed spelling attached',
                ok(False),
                (
                    "the saved reply's readings were not used"
                    if ow_run.get('reply_readings_dropped')
                    else 'the saved reply gave no readings'
                )
                + f': {ow_stale_why}; {nc(ow_run.get("sent"))} suspect forms not read by the AI',
            )
        ]
        if ow_stale and (ow_forms or digest.get('ocr_words'))
        else [
            (
                'OCR words: every printed spelling attached',
                ok(
                    not ow_missing
                    and not ow_short
                    and not ow.get('no_mark')
                    and not ow_run.get('not_sent')
                    and not digest.get('ocr_words_not_sent')
                ),
                f'{len(ow_forms)} misread forms given their printed spelling in {okinaplaces.full(ow)} places{ow_single_words}'
                + ocrwords_.left_words(ow, pgs)  # #224
                + (f' · {len(ow_missing)} not found in the page text' if ow_missing else '')
                + (
                    f' · {ow_run["not_sent"] + digest.get("ocr_words_not_sent", 0)} suspect forms not read by the AI'
                    if ow_run.get('not_sent') or digest.get('ocr_words_not_sent')
                    else ''
                ),
            )
        ]
        if ow_forms or digest.get('ocr_words')
        else []
    ),
    *(
        [
            (
                'OCR words: none joined or split by a rewrite',
                ok(False),  # #224: verify's own count of the words
                '; '.join(
                    f'{pg(x["page"])}: '
                    + ', '.join(
                        f'"{a}" is now read as "{b}"'.replace('|', '/').replace('](', '] (') for a, b in x['words'][:5]
                    )
                    + (f' and {len(x["words"]) - 5} more' if len(x['words']) > 5 else '')
                    for x in ver['ocr_words_joined_or_split']
                ),
            )
        ]
        if ver.get('ocr_words_joined_or_split')
        else []
    ),
    *(
        [('OCR words: each corrected where the scan was read', ok(False), places_not_told_words(ver))]
        if places_not_told_words(ver)
        else []
    ),  # #227 (row 47)
    *(
        [
            (
                'Page readings: a person who reads Hawaiian checked each page read by the AI',
                ok(False),
                (
                    f'{len(prd)} of {len(pr_listed)} {"pages with Hawaiian text" if pr_pass and len(pr_listed) != 1 else pagereads_.listed_noun(pr_listed)} read by the AI, {sum(x.get("changed") or 0 for x in prd)} words given their printed spelling: '
                    f'check {pgs([x["page"] for x in prd])} against the scan'
                    + (
                        f" · {len(pr_pass)} of them read for a passage in Hawaiian: only the passage's words were changed ({pgs([x['page'] for x in pr_pass])})"
                        if pr_pass
                        else ''
                    )
                    if prd
                    else f'{len(pr_read)} of {len(pr_listed)} {pagereads_.listed_noun(pr_listed)} {"was read and paid for, but its reading was" if len(pr_read) == 1 else "were read and paid for, but their readings were"} not applied: see the run log'
                    if pr_read
                    else pagereads_.unread_words(
                        pr_listed, pgs, reportoutcomes.not_read(pr_listed, run, ai_out, pr_run)
                    )
                )
                + (
                    f' · read and paid for but not applied: {pgs(sorted(pr_read - {x["page"] for x in prd}))} (see the run log)'
                    if prd and pr_read - {x['page'] for x in prd}
                    else ''
                )
                + (
                    f' · not read by the AI: {pgs(pr_unread)}; a person checks them against the scan'
                    if (prd or pr_read) and pr_unread
                    else ''
                )
                + G0.confirmed_by(
                    intake,
                    {p for p in ({x['page'] for x in prd} | {x.get('page') for x in pr_listed}) if isinstance(p, int)},
                ),
            )
        ]  # the tick a person gave on the review page
        if pr_listed or prd
        else []
    ),
    *(
        [
            (
                'CJK page readings: a person who reads the language checked each page read by the AI',
                ok(False),  # #119
                (
                    f'{len(cjk_applied)} of {len(pr_listed_cjk)} scanned CJK pages read by the AI, {sum(x.get("changed") or 0 for x in cjk_applied)} OCR words given the '
                    f'printed text: check {pgs([x["page"] for x in cjk_applied])} against the scan'
                    if cjk_applied
                    else f'{len(pr_listed_cjk)} scanned page{" holds" if len(pr_listed_cjk) == 1 else "s hold"} Chinese, Japanese or Korean text ({pgs([x["page"] for x in pr_listed_cjk if isinstance(x, dict) and isinstance(x.get("page"), int)])}); '
                    + (
                        'none was attached'
                        if prd_cjk
                        else ('it was' if len(pr_listed_cjk) == 1 else 'they were')
                        + f' not read by the AI ({reportoutcomes.not_read(pr_listed_cjk, run, ai_out, pr_run)})'
                    )
                )
                + (
                    f" · CJK OCR: needs a person: {pgs(cjk_drafts)} (the reading did not match the OCR's lines, so it was not attached: "
                    f'a draft for a person who reads the language)'
                    if cjk_drafts
                    else ''
                )
                + (
                    " · part of the AI's reading could not be placed in the OCR text, so a screen reader doesn't read it: "
                    + '; '.join(
                        f'{pg(x["page"])}, {x["unplaced"]} of {x["reading_chars"]} Chinese, Japanese or Korean characters'
                        + (
                            ' (nothing from this reading was attached)'
                            if not x.get('changed') and x['unplaced'] == x['reading_chars']
                            else ''
                        )
                        for x in cjk_part
                    )
                    if cjk_part
                    else ''
                )
                + (f' · the model refused to read {pgs(cjk_refused)}: not used' if cjk_refused else '')
                + (f' · not read by the AI: {pgs(cjk_unread)}' if (prd_cjk or cjk_read) and cjk_unread else ''),
            )
        ]
        if pr_listed_cjk or prd_cjk
        else []
    ),
    *(
        [
            (
                'OCR text corrected by a person',
                ok(not ocx_off),  # #210
                (
                    f'{len(ocx_on)} page{"" if len(ocx_on) == 1 else "s"} corrected beside the page image and written into the OCR text, '
                    f'{sum(x.get("changed") or 0 for x in ocx_on)} OCR text pieces given the corrected words ({_by(ocx_on)})'
                    + (lambda n_sp, w: f', {n_sp} of them as spoken text' + (f' ({w})' if w else '') if n_sp else '')(
                        sum(x.get('spans') or 0 for x in ocx_on), spans_why(ocx_on)
                    )  # #215, #224
                    + (
                        lambda pp: f", the AI's readings kept on the words the reviewer left as they were: {pgs(pp)}"
                        if pp
                        else ''
                    )([x['page'] for x in ocx_on if x.get('ai_kept')])  # #224
                    + (
                        lambda ws: f', {len(ws)} word{"" if len(ws) == 1 else "s"} set back to what the OCR read'
                        if ws
                        else ''
                    )([w for x in ocx_on for w in x.get('kept_ocr') or []])
                    + (
                        lambda n_g: f', {n_g} word{"" if n_g == 1 else "s"} the OCR missed written in the gap it left, where '
                        f'{"it is" if n_g == 1 else "they are"} printed'
                        if n_g
                        else ''
                    )(sum(len(str(w[1]).split()) for x in ocx_on for w in x.get('missed_words') or []))  # #215 part 1
                    + (
                        lambda pp: f', words the OCR missed with no gap for them written with the word before (a search highlights that '
                        f'word): {pgs(pp)}'
                        if pp
                        else ''
                    )([x['page'] for x in ocx_on if x.get('missed_off_print')])
                    + '; the page image is unchanged'
                    if ocx_on
                    else 'no correction was attached'
                )
                + (
                    ' · not attached: '
                    + '; '.join(
                        f'{pgs([x["page"] for x in ocx_off if x.get("why") == w])} ({w})'
                        for w in dict.fromkeys(x.get('why') for x in ocx_off)
                    )
                    + ": the page's card on the review page says what to do"
                    if ocx_off
                    else ''
                )  # #224: each page its own reason
                + (
                    f" · the AI's reading of {pgs(log['ocr_corrections']['page_readings_not_attached'])} was not attached: the person's text replaces it"
                    if (log.get('ocr_corrections') or {}).get('page_readings_not_attached')
                    else ''
                ),
            )
        ]
        if ocx
        else []
    ),
    *(
        [
            (
                'Figure requests: every figure seen by the AI',
                ok(not fpr.get('failed') and not fpr.get('stale')),
                f'{nc(fpr.get("figures"))} figures past the first request, in {nc(fpr.get("requests"))} figure requests'
                + (
                    ' · did not finish: ' + '; '.join(f'request {k} ({v})' for k, v in fpr['failed'].items())
                    if fpr.get('failed')
                    else ''
                )
                + (
                    ' · saved answers written for a different figure list: request ' + ', '.join(fpr['stale'])
                    if fpr.get('stale')
                    else ''
                )
                + (' · a person writes the alt text of those figures' if fpr.get('failed') or fpr.get('stale') else ''),
            )
        ]
        if fpr.get('requests') != 0 and fpr
        else []
    ),
    *(
        [
            (
                'Additional requests: what did not fit into the first one',
                ok(not mpr.get('failed') and not mpr.get('stale')),  # #227: lib/morepasses.py
                ', '.join(f'{v:,} {morepasses.NAMES.get(k, k)}' for k, v in (mpr.get('items') or {}).items())
                + f' in {nc(mpr.get("requests"))} additional request{"" if mpr.get("requests") == 1 else "s"}'
                + (
                    ' · no usable answer: ' + '; '.join(f'request {x["pass"]} ({x["reason"]})' for x in mpr['failed'])
                    if mpr.get('failed')
                    else ''
                )
                + (
                    ' · saved answers written for something that has changed since: request ' + ', '.join(mpr['stale'])
                    if mpr.get('stale')
                    else ''
                )
                + (' · a person decides those' if mpr.get('failed') or mpr.get('stale') else ''),
            )
        ]
        if mpr
        else []
    ),
    (
        'Page-level figure wrap',
        ok(not pfw_noalt and not pfw_left and not pfw_bad),
        (
            pgs([w['page'] for w in pfw_wrapped]) + ' wrapped as one Figure'
            if pfw_wrapped
            else 'no page with only an untagged drawing'
        )
        + (
            ' · no alt text yet: '
            + '; '.join(f'{pg(w["page"])} is a figure wrap. Write the alt text.' for w in pfw_noalt)
            if pfw_noalt
            else ''
        )
        + (' · not wrapped: ' + '; '.join(f'{pg(x["page"])} ({x["why"]})' for x in pfw_left) if pfw_left else '')
        + (f' · check failed on {pgs(pfw_bad)}' if pfw_bad else ''),
    ),
    *(
        [
            (
                f'Figures: none below {LOW_PPI} ppi',
                ok(False),
                f'{len(low_res)} figure{"s" if len(low_res) != 1 else ""} below {LOW_PPI} ppi, likely to look blurry: '
                + (
                    lambda items_: '; '.join(
                        f'{cnt_} figures at {ppi_} ppi on {pg(p_)}' if cnt_ > 1 else f'{ppi_} ppi on {pg(p_)}'
                        for (ppi_, p_), cnt_ in collections.Counter((x['ppi'], x['page']) for x in items_).items()
                    )
                )(low_res[:LOW_RES_LISTED])
                + (f'; and {len(low_res) - LOW_RES_LISTED} more' if len(low_res) > LOW_RES_LISTED else '')
                + ' · a person puts in a sharper copy by hand, where one exists',
            )
        ]
        if low_res
        else []
    ),
    (
        'Empty tags removed when proven empty',
        ok(not et.get('kept') and not et_lost),
        f'{len(et.get("removed") or [])} removed'
        + (f' ({len(et["tables_removed"])} whole empty tables)' if et.get('tables_removed') else '')
        + (
            f' · {len(et["kept"])} kept: something refers to them or they carry an attribute'
            + (
                f' ({pgs([x["page"] for x in et["kept"] if isinstance(x.get("page"), int)])})'
                if any(isinstance(x.get('page'), int) for x in et['kept'])
                else ' (listed under "Empty Tags")'
            )
            if et.get('kept')
            else ''
        )
        + (f' · {len(et_lost)} empty heading(s) with no heading text on their page' if et_lost else '')
        if et
        else 'not run',
    ),
    (
        'Tag-tree index points only into the tree',
        ok(idx is not None and idx['dangling'] == 0),
        (
            f'{idx["dangling"]} dangling entries'
            + (
                ' ('
                + ', '.join(
                    f'{d["index"]} ' + (f'key {d["key"]}' if 'key' in d else f'"{d.get("id")}"')
                    for d in idx['dangling_examples']
                )
                + ')'
                if idx['dangling']
                else ''
            )
            + f' · {idx["stale_entries"]} stale entries (marked content no longer drawn)'
        )
        if idx
        else 'not checked',
    ),
    (
        'No empty tables',
        ok(stc is not None and not stc.get('empty_tables')),
        (pgs([x['page'] for x in stc['empty_tables']]) if stc.get('empty_tables') else 'none')
        if stc
        else 'not checked',
    ),
    (
        'No empty tags',
        ok(stc is not None and stc['empty_tags'] == 0),
        f'{stc["empty_tags"]} empty tag'
        + ('s' if stc['empty_tags'] != 1 else '')
        + (
            ' ('
            + pgs([e['page'] for e in stc['empty_tag_examples']])
            + (' …' if stc['empty_tags'] > len(stc['empty_tag_examples']) else '')
            + ')'
            if stc['empty_tags']
            else ''
        )
        if stc
        else 'not checked',
    ),
    (
        'No paragraph holding only figures',
        ok(stc is not None and not stc['paragraphs_holding_only_figures']),
        (
            ', '.join(
                f'{pg(x["page"])} ({x["figures"]} figure{"" if x["figures"] == 1 else "s"} in {x["tag"]})'
                for x in by_page(stc['paragraphs_holding_only_figures'])
            )
            or 'none'
        )
        if stc
        else 'not checked',
    ),
    (
        'Every caption grouped with its figure',
        ok(stc is not None and not stc['captions_not_grouped']),
        (
            ', '.join(
                f'{pg(p_)}: {cnt_} captions' if cnt_ > 1 else f'{pg(p_)}'
                for p_, cnt_ in collections.Counter(x['page'] for x in by_page(stc['captions_not_grouped'])).items()
            )
            or 'all grouped'
        )
        if stc
        else 'not checked',
    ),
    (
        'No link whose only text is a URL',
        ok(stc is not None and not stc['links_url_only']),
        (
            f'{len(stc["links_url_only"])}: ' + pgs([x['page'] for x in stc['links_url_only']])
            if stc['links_url_only']
            else 'none'
        )
        + (
            f'; {n_} more named by {"its" if n_ == 1 else "their"} web address, listed under "Links Given a Name"'
            if (n_ := sum(x['from'] == 'address' for x in log.get('links_named') or []))
            else ''
        )
        if stc
        else 'not checked',
    ),
    (
        'Tag tree consistent',
        ok(
            t.get('parenttree_missing') == 0
            and t.get('parenttree_mismatched') == 0
            and not t.get('kids_not_drawn')
            and not t.get('runs_named_twice')
        ),
        f'{nc(t.get("parenttree_missing"))} missing · {nc(t.get("parenttree_mismatched"))} mismatched'  # #168: shown only when found
        + (
            f' · {t["kids_not_drawn"]} reference{"s" if t["kids_not_drawn"] != 1 else ""} to text not drawn there ({pgs(t.get("kids_not_drawn_pages") or [])})'
            if t.get('kids_not_drawn')
            else ''
        )
        + (
            f' · {t["runs_named_twice"]} text run{"s" if t["runs_named_twice"] != 1 else ""} named by two tags ({pgs(t.get("runs_named_twice_pages") or [])})'
            if t.get('runs_named_twice')
            else ''
        )
        + (
            f' · {t["kids_not_judged"]} reference{"s" if t["kids_not_judged"] != 1 else ""} not checked (a page or form that could not be read)'
            if t.get('kids_not_judged')
            else ''
        ),
    ),
    (
        'All marked text reachable from the tag tree',
        ok(t.get('content_mcids_not_in_tree') == 0),
        orphan_runs(t.get('content_mcids_not_in_tree')),
    ),
    (
        'One Document root',
        ok({k.lstrip('/'): v for k, v in (t.get('root_children') or {}).items()} == {'Document': 1}),
        ', '.join(f'{k.lstrip("/")} {v}' for k, v in (t.get('root_children') or {}).items()),
    ),
    (
        'Every link tied to its text and described',
        ok(
            t.get('annotations_unresolved') == 0
            and t.get('annotations_without_Contents') == 0
            and t.get('stale_OBJRs') == 0
        ),
        f'{nc(t.get("annotations_unresolved"))} unresolved · {nc(t.get("annotations_without_Contents"))} without description · {nc(t.get("stale_OBJRs"))} pointing to no annotation',
    ),
    ('No link nested inside another', ok(t.get('nested_Link_in_Link') == 0), str(t.get('nested_Link_in_Link'))),
    (
        'Headings: no skipped levels',
        ok(not hd.get('skipped_levels')),
        ' · '.join(f'{k} {v}' for k, v in sorted((hd.get('counts') or {}).items()))
        + (
            ' · skipped: '
            + ', '.join(
                f'H{a} to H{b}' + (f' on {pg(p)}' if isinstance(p, int) else '')
                for (a, b), p in zip(
                    hd['skipped_levels'], (hd.get('skipped_level_pages') or []) + [None] * len(hd['skipped_levels'])
                )
            )
            if hd.get('skipped_levels')
            else ''
        ),
    ),
    (
        'Headings: exactly one H1 (the title)',
        ok((hd.get('counts') or {}).get('H1') == 1),
        f'{(hd.get("counts") or {}).get("H1", 0)} H1 (several H1s usually mean parts or chapters were not demoted)'
        + (
            f': {structrows.first_pages([p for p in hd["h1_pages"] if p], pg)}'
            if len(hd.get('h1_pages') or []) > 1 and any(hd['h1_pages'])
            else ''
        ),
    ),
    (
        'Figures: none with empty or placeholder alt',
        ok(fg.get('generic_or_empty') == 0),
        f'{nc(fg.get("count"))} figures, {nc(fg.get("generic_or_empty"))} placeholder',
    ),
    *(
        [
            (
                'Figures: no AI alt text on a page scan quotes the printed page',
                ok(False),  # 102c: only in a book that has one
                f'{len(AQ_OPEN)} alt text{"" if len(AQ_OPEN) == 1 else "s"} '
                f'quote{"s" if len(AQ_OPEN) == 1 else ""} words the page prints '
                '(listed under "AI Alt Text That Quotes the Page\'s Printed Text")',
            )
        ]
        if AQ_OPEN
        else []
    ),
    (
        'Every Note has a unique ID',
        ok(not nt or (nt.get('without_ID') == 0 and nt.get('duplicate_ID') == 0 and nt.get('not_in_IDTree') == 0)),
        f'{nt.get("count", 0)} notes · {nt.get("without_ID", 0)} without ID · {nt.get("duplicate_ID", 0)} duplicate · {nt.get("not_in_IDTree", 0)} not in the ID tree'
        + (
            f' · {len(log.get("empty_notes_removed") or [])} empty Note tags removed'
            if log.get('empty_notes_removed')
            else ''
        ),
    ),
    (
        'Bookmarks present (documents over 9 pages)',
        ok(bm.get('pages', 0) <= 9 or bm.get('items', 0) > 0),
        (f'{bm["items"]} bookmarks' if bm.get('items') is not None else 'bookmarks: not counted')
        + (
            f' (built from {log["bookmarks"]["items"]} heading tags)'
            if (log.get('bookmarks') or {}).get('built')
            else ''
        ),
    ),
    *(
        [
            (
                'Work order reviewed by a person before it was applied',
                ok(
                    not rv.get('dropped_on_check')
                    and not (rv.get('counts') or {}).get('accepted_unreviewed')
                    and not rv_unexplained
                    and not autoclear.unproven(rv)
                ),
                f'{rv["reviewer"]} on {DT.day(rv["date"])} · {len(rv.get("changes") or [])} changes'
                + (f' · {t_}' if (t_ := G0.counts_text(rv.get('counts'), ' · ')) else '')
                + (f' · {autoclear.unproven_words(rv)}' if autoclear.unproven(rv) else '')
                + (
                    f' · {len(rv["dropped_on_check"])} edits not accepted by the check'
                    if rv.get('dropped_on_check')
                    else ''
                )
                + (
                    f' · {len(rv["gaps"])} gap{"s" if len(rv["gaps"]) != 1 else ""} left open'
                    + (
                        f', {len(rv_unexplained)} without a reason'
                        if rv_unexplained
                        else ', with a reason'
                        if len(rv['gaps']) == 1
                        else ', with reasons'
                    )
                    if rv.get('gaps')
                    else ''
                )
                + ' (see "Work Order Reviewed by a Person")',
            )
        ]
        if rv
        else []
    ),
    (
        'Model reply held one work order',
        ok(not rb),
        f'{rb["count"]} work orders; the last one (the model\'s final answer) was used, as written (see "The model\'s reply held {rb["count"]} work orders")'
        if rb
        else 'one',
    ),
    (
        'The pipeline applied every decision',
        ok(not log.get('rejected') and not log.get('failed') and not val.get('dropped') and not lang_refused),
        (
            f'{lang_refused} language tag{"" if lang_refused == 1 else "s"} not placed (listed under "Language Tags")'
            if lang_refused and not log.get('rejected') and not log.get('failed') and not val.get('dropped')
            else f'{len(log.get("rejected") or [])} rejected · {len(log.get("failed") or [])} failed'
            + (f' · {len(val["dropped"])} dropped by validation' if val.get('dropped') else '')
            + ' (listed under "Decisions Not Applied")'
            + (
                f' · {lang_refused} language tag{"" if lang_refused == 1 else "s"} not placed (listed under "Language Tags")'
                if lang_refused
                else ''
            )
        ),
    ),
    *(
        [
            (
                'Language tags hold their words',
                ok(ver_lang.get('all_match', True)),
                (lambda n: f'{n:,} tag{"" if n == 1 else "s"} checked')(
                    ver_lang.get('spans_written', 0) + (ver_lang.get('haw_elements') or 0)
                )
                + (
                    f' ({ver_lang["haw_elements"]:,} Hawaiian line{"" if ver_lang["haw_elements"] == 1 else "s"} on pages read by the AI)'
                    if ver_lang.get('haw_elements')
                    else ''
                )
                + f' · {ver_lang.get("mismatches", 0)} not matching their words or language'
                + (
                    f" · {ver_lang.get('publisher_conflicts')} of the PDF's own tags say another language in their text"
                    if ver_lang.get('publisher_conflicts')
                    else ''
                ),
            )
        ]
        if ver_lang.get('spans_written') or ver_lang.get('haw_elements')
        else []
    ),
    *(
        [
            (
                'Soft hyphens on scanned pages: each one at its line end',
                ok(ver['scan_hyphens'].get('all_match')),
                hyphenlines.scan_detail(ver['scan_hyphens'], pgs),
            )
        ]
        if hyphenlines.scan_checked(ver)
        else []
    ),
    *(
        [
            (
                "Language codes agree with the AI's explanations",
                ok(False),  # #227: decided as a group on the review page
                ' · '.join(
                    f'{len(c["forms"])} word forms tagged {c["name"]} whose explanations name {c["says_name"]}'
                    for c in code_conflicts_
                )
                + ': a person decides the language (see "Language Tags")',
            )
        ]
        if code_conflicts_
        else []
    ),
    *(
        [
            (
                'OCR words sent for a reading were read',
                ok(False),  # #227
                f'{no_reading_()["count"]:,} word form{"" if no_reading_()["count"] == 1 else "s"} left out of the language check: '
                + (
                    f'the AI gave no usable reading for {no_reading_()["no_reading"]:,} of the {no_reading_()["asked"]:,} words sent'
                    if no_reading_().get('left_out') is None
                    else ' and '.join(
                        f'{no_reading_()[k_]:,} {w_}'
                        for k_, w_ in (
                            ('left_out', 'with no different reading given'),
                            ('refused', 'with a reading that was not used'),
                        )
                        if no_reading_()[k_]
                    )
                )
                + ' (see "Language Tags")',
            )
        ]
        if no_reading_()
        else []
    ),
    *[
        (f_['name'], ok(f_.get('fine')), f_['detail']) for f_ in text_rows + audit_rows
    ],  # #227: lib/intakerows.py, lib/auditrows.py
    (
        G0.LEFT_ROW,
        ok(not log.get('deferred'))
        if not any(d.get('scope') == 'pdfua' for d in log.get('deferred') or [])
        # review.html: WCAG deferrals only
        else line(
            pdfua(ok(not log.get('deferred')), ok(not [d for d in log['deferred'] if d.get('scope') != 'pdfua']))
        ),
        f'{len(log.get("deferred") or [])} deferred (listed under "{G0.LEFT_NAME}")'
        if not any(d.get('scope') == 'pdfua' for d in log.get('deferred') or [])
        else line(
            pdfua(
                f'{len(log.get("deferred") or [])} deferred (listed under "{G0.LEFT_NAME}")',
                f'{sum(1 for d in log["deferred"] if d.get("scope") != "pdfua")} deferred'
                + (
                    f' (listed under "{G0.LEFT_NAME}")'
                    if any(d.get('scope') != 'pdfua' for d in log['deferred'])
                    else ''
                ),
            )
        ),
    ),
    (
        'Fonts: every glyph defined (no .notdef)',
        ok(not fo.get('only_notdef')),
        '; '.join(
            f'{x["font"]}: {x["glyph_references"]} undefined glyph references on {x["pages"]} pages'
            for x in fo.get('only_notdef') or []
        )
        or 'none found',
    ),
    (
        'Fonts: every embedded font program could be read',
        ok(not fo.get('unreadable')),
        (
            '; '.join(f'{x["font"]} ({x["pages"]} pages)' for x in fo.get('unreadable'))
            + ': not checked, so their glyphs may be undefined'
        )
        if fo.get('unreadable')
        else 'all read',
    ),
    (
        'Fonts: embedded and mapped to Unicode',
        ok(not fo.get('not_embedded') and not fo.get('no_ToUnicode')),
        f'{len(fo.get("not_embedded") or [])} not embedded · {len(fo.get("no_ToUnicode") or [])} without a character-to-text map'
        + (
            f' ({len(fo["no_ToUnicode_not_needed"])} more have none and need none: standard encoding, non-symbolic)'
            if fo.get('no_ToUnicode_not_needed')
            else ''
        ),
    ),
    *(intake_rows() if intake and intake.get('status') == 'done' else ocr_approval_rows() if intake else []),
    *(
        [
            (
                'Text outside the visible page area marked as decoration',
                ok(not ofp.get('left') and not ofp.get('rejected') and not ver.get('offpage_chars_read_aloud')),
                f'{sum(a["chars"] for a in ofp.get("artifacted") or [])} characters on {len(ofp.get("artifacted") or [])} pages marked as decoration'
                + (f' · {len(ofp["left"])} left as they are' if ofp.get('left') else '')
                + (f' · {len(ofp["rejected"])} pages not changed' if ofp.get('rejected') else '')
                + f' · {nc(ver.get("offpage_chars_read_aloud"))} characters outside the page still read aloud'
                + ' (see "Text Outside the Visible Page Area")',
            )
        ]
        if ofp.get('artifacted') or ofp.get('left') or ofp.get('rejected') or ver.get('offpage_chars_read_aloud')
        else []
    ),
    (
        'Tab order follows the tag structure on pages with links or other annotations',
        ok((ver.get('tabs_missing') or {}).get('count') == 0),
        f'{nc((ver.get("tabs_missing") or {}).get("count"))} of {nc((ver.get("tabs_missing") or {}).get("pages_with_annotations"))} pages with annotations lack /Tabs /S'
        + (f' (log: {log["tabs_set"]} set by this run)' if log.get('tabs_set') else ''),
    ),
    (
        'Characters with no Unicode value (checklist 3.6)',
        ok((ver.get('no_unicode_chars') or {}).get('count') == 0),
        f'{nc((ver.get("no_unicode_chars") or {}).get("count"))} read-aloud characters with no Unicode value'
        + (f' on {pgs(ver["no_unicode_chars"]["pages"])}' if (ver.get('no_unicode_chars') or {}).get('count') else ''),
    ),
    (
        'Private-use characters (checklist 3.6)',
        ok((ver.get('private_use_chars') or {}).get('count') == 0),
        f'{nc((ver.get("private_use_chars") or {}).get("count"))} read-aloud characters with private-use codes'
        + (
            ' ('
            + ', '.join(f'{r["range"]}: {r["count"]}' for r in ver['private_use_chars']['ranges'])
            + f') on {len(ver["private_use_chars"]["pages"])} page{"" if len(ver["private_use_chars"]["pages"]) == 1 else "s"}'
            if (ver.get('private_use_chars') or {}).get('count')
            else ''
        ),
    ),
    (
        'Title and language set',
        ok(bool(doc.get('title')) and bool(doc.get('lang')) and not t_kept),
        (f'"{doc["title"]}"' if doc.get('title') else 'title not set')
        + (f' ({t_kept})' if t_kept else '')
        + ' · '
        + (doc.get('lang') or 'language not set'),
    ),
    (
        'veraPDF WCAG 2.2 (machine): no WCAG failures',
        ok(v_ran(v_after) and not v_wcag(v_after)),
        line(
            v_state(v_before, 'before') + ' → ' + v_state(v_after, 'after'),
            f' · {len(verarules.not_run(v_after))} of the {verarules.TOTAL} rules not checked'
            if verarules.not_run(v_after)
            else '',
            pdfua(
                f' · {v_after["totals"]["ua_only_failed_rules"]} PDF/UA-only rules not counted'
                if v_ran(v_after) and v_after['totals']['ua_only_failed_rules']
                else ''
            ),
            ' (listed under "veraPDF (WCAG 2.2 machine profile), Before and After")'
            if v_wcag(v_before) or v_wcag(v_after)
            else '',
        ),
    ),
    (
        'veraPDF: no rule newly failing or failing more often',
        ok(v_both and not v_new and not v_worse),
        (
            f'WCAG and PDF/UA rules: {len(v_fixed)} fixed · {len(v_still)} still failing · {len(v_new)} newly failing'
            + (f' · {len(v_worse)} failing more often' if v_worse else '')
            + (' (' + ', '.join(v_new + v_worse) + ')' if v_new or v_worse else '')
        )
        if v_both
        else f'not compared: {verarules.why_not(v_before, v_after)}',
    ),
    (
        'Alt text: none like a file name or repeated on many figures (1.1.1)',
        ok(wc is not None and not wc['alt_text']['flagged']),
        f'{wc["alt_text"]["flagged"]} of {wc["alt_text"]["figures"]} figures flagged' if wc else 'not checked',
    ),
    (
        'Tables: every table has header cells (1.3.1)',
        ok(wc is not None and not wc['tables_without_header']),
        (pgs([x['page'] for x in wc['tables_without_header']]) or 'none without') if wc else 'not checked',
    ),
    (
        'Reading order: no page jumps back up a column (1.3.2)',
        ok(wc is not None and not wc['reading_order']['flagged_count']),
        f'{wc["reading_order"]["flagged_count"]} of {wc["reading_order"]["pages_checked"]} pages flagged'
        if wc
        else 'not checked',
    ),
    (
        'Reading order: no page in columns is read across them (1.3.2)',
        ok(ra is not None and not ra),  # #227
        f'{len(ra)} of {wc["reading_order"]["pages_checked"]} pages flagged'
        if ra is not None
        else 'not checked: run made before this check'
        if wc
        else 'not checked',
    ),
    (
        'Reading order: no section moved away from its printed place by this run (1.3.2)',
        ok(so is not None and not so['new_count']),
        (
            'no sections to compare: the tag tree has none'
            if so['flat']
            else f'{so["new_count"]} new'
            + (
                f' (of them {m} moved again)'
                if (m := sum(1 for x in so['flagged'] if x.get('state') == 'moved'))
                else ''
            )
            + f' · {len(so["flagged"]) - so["new_count"]} already in the original, of {so["containers"]} sections and blocks'
        )
        if so
        else 'not checked: run made before this check'
        if wc
        else 'not checked',
    ),
    (
        'Title is not a file name or placeholder (2.4.2)',
        ok(wc is not None and not wc['title_generic']),
        (f'"{doc["title"]}"' if doc.get('title') else 'title not set') if wc else 'not checked',
    ),
    (
        'Link text: none like "click here" (2.4.4)',
        ok(wc is not None and not wc['links_generic']),
        f'{len(wc["links_generic"])} generic' if wc else 'not checked',
    ),
    (
        'Headings: none empty, very long or repeated in a row (2.4.6)',
        ok(wc is not None and not any(wc['headings'][k] for k in ('empty', 'long', 'repeated'))),
        ' · '.join(f'{len(wc["headings"][k])} {k}' for k in ('empty', 'long', 'repeated')) if wc else 'not checked',
    ),
    (contrast_.ROW, *(ok(False) if x == 'CHECK' else x for x in contrast_.row(con, page_ranges))),
]
# #227: a failing row whose every cause is an item of its own under "Deferred by the Pipeline" says where it is counted (lib/glance.py)
_LEFT = [d.get('what') for d in log.get('deferred') or [] if d.get('scope') != 'pdfua']
checks = [
    (a, b, f'{c} · {G0.COUNTED_BELOW}') if b != 'OK' and G0.counted_below(a, str(c), _LEFT) else (a, b, c)
    for a, b, c in checks
]
BY_AI = 'in this run' if run.get('no_model') else 'by the AI'  # decide.py --no-model: every decision is a person's
u = run.get('usage') or {}
ai = record['ai_call']
mp = run.get('original_call') or run  # a reused reply: the model and prompt of the call that wrote it
a_stop = [a for a in attempts if a.get('stopped')]
a_bad = [a for a in attempts if not a.get('stopped')]


def fig_block():
    """The figure requests (issue #63): how the figures were split, what each later request saw, and how each went."""
    sp = passes or {}
    ps = sp.get('passes') or []
    n1 = len((sp.get('first') or {}).get('objs') or [])
    out = [
        line(
            f'Figure requests: {n1 + sum(len(p["objs"]) for p in ps)} images in {1 + len(ps)} requests '
            f'({n1} with the work order, then {", ".join(str(len(p["objs"])) for p in ps)}). Each figure request saw its figures with '
            "their captions, the lines of their pages, the book's title, language, scan quality and section headings, and "
            'alt texts from the first request as style examples, not the rest of the book'
            + (
                f' ({prompt_words(fpr["prompt_file"])} ({fpr.get("prompt_sha256") or "hash not recorded"}); the first request was told in a note, '
                f'{(fpr.get("note") or {}).get("version") or "version not recorded"})'
                if fpr.get('prompt_file')
                else ''
            )
            + '.',
            entry=False,
        ),
        '',
    ]
    for p in ps:
        c = p.get('call') or {}
        cu = c.get('usage') or {}
        out.append(
            line(
                f'- Request {p["pass"]}: {len(p["objs"])} figures · '
                + (
                    'answered'
                    if p.get('outcome') == 'done'
                    and p['pass'] not in (fpr.get('stale') or [])
                    and p['pass'] not in (fpr.get('failed') or {})
                    else 'saved answers written for a different figure list, not used'
                    if p['pass'] in (fpr.get('stale') or [])
                    else f'answered, but {fpr["failed"][p["pass"]]}: a person writes their alt text'
                    if p.get('outcome') == 'done'
                    else f'did not finish ({p.get("reason") or "no reason recorded"}): a person writes their alt text'
                )
                + (f' · ${cu["cost_usd"]:.3f}' if cu.get('cost_usd') is not None else '')
                + (f' · {c["seconds"]}s' if c.get('seconds') else '')
                + (
                    ' · after one retry with room for a longer answer'
                    if c.get('doubled')
                    else ' · after one retry'
                    if c.get('retry')
                    else ''
                ),
                entry=False,
            )
        )
    for p in run.get('passes') or []:
        if p.get('pass') == 'probe':
            out.append(
                line(
                    f'- Overlap probe (test only): {p.get("images")} figures the first request answered were sent again; '
                    'the answers are kept in `record.json` (`run.passes`, `overlap`) and not used'
                    + (
                        f' · ${(p.get("usage") or {})["cost_usd"]:.3f}'
                        if (p.get('usage') or {}).get('cost_usd') is not None
                        else ''
                    ),
                    entry=False,
                )
            )
    return out + ['']


def more_block():
    """The additional requests (#227, lib/morepasses.py): what they asked about, how each went, and how many tables have a decision of their own."""
    qs, t = ((passes or {}).get('more') or {}).get('requests') or [], mpr.get('tables') or {}
    out = [
        line(
            f'Additional requests: {len(qs)}, for what the first request had no room for'
            + (
                f' ({prompt_words(mpr["prompt_file"])}, with note {mpr.get("note") or "not recorded"})'
                if mpr.get('prompt_file')
                else ''
            )
            + (
                f'. Of the {t["total"]:,} tables of the PDF, {t["decided"]:,} have a decision by the AI, {t["deferred"]:,} it deferred, {t["refused"]:,} have one that does not fit the table and was not used, and {t["undecided"]:,} have none: "Deferred" lists them'
                if t.get('total') and 'tables' in (mpr.get('items') or {})
                else ''
            )
            + '.',
            entry=False,
        ),
        '',
    ]
    bad = {x['pass']: x['reason'] for x in mpr.get('failed') or []}
    for q in qs:
        c = q.get('call') or {}
        cu = c.get('usage') or {}
        out.append(
            line(
                f'- Request {q["pass"]}: {len(q["objs"]):,} {morepasses.NAMES.get(q["kind"], q["kind"])} · '
                + (
                    (
                        f'answered, but {bad[q["pass"]]}'
                        if q.get('outcome') == 'done'
                        else f'did not finish ({bad[q["pass"]]})'
                    )
                    + ': a person decides them'
                    if q['pass'] in bad
                    else 'part of the saved answer was written for something that has changed since, and is not used'
                    if q['pass'] in (mpr.get('stale') or [])
                    else 'answered'
                )
                + (f' · ${cu["cost_usd"]:.3f}' if cu.get('cost_usd') is not None else '')
                + (f' · {c["seconds"]}s' if c.get('seconds') else '')
                + (
                    ' · after one retry with room for a longer answer'
                    if c.get('doubled')
                    else ' · after one retry'
                    if c.get('retry')
                    else ''
                ),
                entry=False,
            )
        )
    return out + ['']


L = [
    f'# Remediation Review: {src.get("file") or "file name not recorded"}',
    '',
    f'Result: `{PDF}`',
    '',
    f'{nc(src.get("pages"))} pages · run {DT.when(run.get("started"), "start time not recorded")} · '
    + (
        f'{run["no_model"]} · '
        if run.get('no_model')
        # decide.py --no-model: a PDF edited by hand
        else (f'model `{mp["model"]}`' if mp.get('model') else 'model not recorded')
        + ' · '
        + (
            f'{prompt_words(mp["prompt_file"])} ({mp.get("prompt_sha256") or "hash not recorded"})'
            if mp.get('prompt_file')
            else 'prompt not recorded'
        )
        + ' · '
    )
    + (
        (
            'AI cost $0 for the work order'
            + (f"; the AI's check of the hand edit cost ${cost_check:.3f}" if cost_check else '')
        )
        if run.get('no_model')
        else f'AI cost {origin.words(ai)[0]} · this run: no new AI request'
        + (' for the work order' if cost_ocr_lang else '')
        if run.get('response_from')
        else f'AI cost {origin.words(ai)[0]}'
        if ai.get('cost_usd') is not None
        else 'cost: AI request did not finish'
    )
    + ' · '
    + (
        'no tokens for the work order'
        if run.get('no_model') and cost_check
        else 'no tokens'
        if run.get('no_model')
        else f'{u["prompt_tokens"]} in / {u["completion_tokens"]} out tokens'
        if u.get('prompt_tokens') is not None and u.get('completion_tokens') is not None
        else 'tokens: saved reply reused, not counted'
        if run.get('response_from')
        else 'tokens: AI request did not finish'
    )
    + (
        f' · plus ${sum(a.get("cost_usd") or 0 for a in a_bad):.3f} for {len(a_bad)} previous AI request(s) whose reply was cut off or unusable'
        if a_bad
        else ''
    )
    + reportoutcomes.earlier_requests(a_stop)
    + (
        f' · up to ${cost_unknown:.3f} more for {n_unknown} AI request(s) of the language step or the page readings whose charge is not known '
        '(in flight when the step was interrupted, no reply in time, or a reply that broke off or could not be read)'
        if cost_unknown
        else ''
    )
    + (f' (total ${cost_this + cost_earlier:.3f})' if attempts else '')
    + (
        f" · the AI's check of the scanned pages' language (before OCR): ${cost_ocr_lang:.3f}"
        + (
            ' (in the AI cost above)'
            if not run.get('response_from') and not run.get('no_model') and ai.get('cost_usd') is not None
            else ''
        )
        if cost_ocr_lang
        else ''
    ),
    '',
    *(
        [' '.join(replay.words(rp)), ''] if replay.words(rp) else []
    ),  # REPLAY_MODE=compare: never read as an exact replay
    *([x for w in replies.source_words(run) for x in (w, '')]),  # #227: a saved work order that names no PDF
    *(fig_block() if fpr.get('requests') != 0 and fpr else []),
    *(more_block() if mpr else []),
    *(
        [
            f'Intake: {intake.get("summary")}'
            + (
                f' · tagged by OpenDataLoader {intake["tools"].get("opendataloader_pdf")}'
                if intake.get('status') == 'done'
                else ''
            )
            + (
                ' · the pipeline worked on `_intake/intake.pdf`; the original was not changed'
                if (intake.get('result') or {}).get('pdf')
                else ''
            ),
            '',
        ]
        if intake
        else []
    ),
    *(
        [('Libraries: ' + ' · '.join(f'{k} {v}' for k, v in log['environment'].items() if k != 'executable')), '']
        if log.get('environment')
        else []
    ),
    *(
        [
            (
                'Time: '
                + ' · '.join(f'{k.split(" ", 1)[1].split(" (")[0]} {v}s' for k, v in timing.items())
                + f' · total {round(sum(timing.values()), 1)}s'
            ),
            '',
        ]
        if timing
        else []
    ),
    'Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.',
    '',
    '## Automated checks',
    '',
    '| Check | Result | Detail |',
    '|---|---|---|',
]


def _parts(v):
    return [tuple(x) for x in v.parts] if getattr(v, 'parts', None) else [v]


L += [line(f'| {a} | ', *_parts(b), ' | ', *_parts(c), ' |', key=f'check:{a}') for a, b, c in checks]

L += ['', '## For a person to check', '']
n = 0
if intake and intake.get('status') == 'done':
    n += 1
    o = intake.get('ocr') or {}
    tt = intake.get('text_test') or {}
    L += [
        f'### {n}. Intake: OCR and auto-tagging',
        '',
        'The original had no tags. Local tools prepared it before the model saw it; no model wrote or changed any text. '
        f'Pages: {", ".join(f"{v} {k}" for k, v in (intake.get("triage") or {}).get("counts", {}).items())}.',
        '',
    ]
    if tt.get('pages'):
        L += [
            "Text-layer test (checklist 1.2): each sample page was OCR'd at 300 dpi and compared with its text layer.",
            '',
            '| Page | Character error | Verdict |',
            '|---|---:|---|',
        ]
        L += [
            f'| {pg(r["page"])} | '
            + (f'{r["cer"]:.1%}' if 'cer' in r else '—')
            + f' | {r["verdict"]}'
            + (f': {in_cell(r["reason"])}' if r.get('reason') else '')
            + (f' (replaced by {pg(r["replaced_by"])})' if r.get('replaced_by') is not None else '')
            + ' |'
            for r in tt['pages']
        ] + ['']
    if o.get('pages_with_ocr_text'):
        L += [
            line(
                f'- OCR text added ({o.get("mode")} mode) on '
                + pgs(o['pages_with_ocr_text'])
                + '. It is machine output: compare it with the page image before it ships.',
                key='intake:ocr',
                pages=o['pages_with_ocr_text'],
            )
        ]
    L += no_text_lines()
    for r in ((intake.get('checks') or {}).get('after_autotag') or {}).get('reordered') or []:
        L += [
            f'- Text reordered by auto-tagging on {pg(r["page"])} (same characters, different extraction order; the tag tree sets the reading order). '
            'Moved: ' + '; '.join(f'"{x}"' for x in r['moved'])
        ]
    if o.get('scan_images_marked_decoration'):
        L += [
            '- The whole-page scan image on '
            + pgs(o['scan_images_marked_decoration'])
            + ' is marked as decoration: it is the page itself, not a figure (checklist 5.1).'
        ]
    ps_, own_ = (
        intake.get('page_scans') or {},
        keptscans.kept_for_text(intake),
    )  # own_ (#227): kept because the page's text is not usable; intake's own note says so
    if kept_ := [
        int(k) for k in o.get('scan_images_kept_as_figure') or {} if int(k) not in own_
    ]:  # review 04, decision 4: pages intake OCR'd whose image holds more than text
        L += [
            '- The whole-page scan image on '
            + pgs(kept_)
            + ' kept its figure: OCR text was added to the page, but the image holds more than text (a picture, a plate, a map or a drawing).'
        ]
    if ps_.get('marked_decoration'):  # #128: pages with an existing OCR layer
        more_ = sum(int(k) not in own_ for k in ps_.get('kept_as_figure') or {})
        L += [
            '- On pages with an existing OCR layer, the whole-page scan image on '
            + pgs(ps_['marked_decoration'])
            + ' is marked as decoration: '
            'it is the page itself, not a figure (checklist 5.1).'
            + (f' {more_} such pages kept their figure: their image holds more than text.' if more_ else '')
        ]
    said_ = intakerows.said(intake)  # #227: listed page by page under "OCR Text to Check", so not twice
    fine_ = ((wc or {}).get('reading_order') or {}).get(
        'in_order'
    )  # #227: pages in columns that verify.py found in order since
    for f in hiddenlines.notes([x for x in colorder.notes(intake, fine_) if x not in said_], _hidden_now):
        L.append(
            line(
                f'- **{f["what"]}**: ',
                nolink(f['why']),
                f' ({pgs(f["pages"])})' if f.get('pages') else '',
                pages=f.get('pages'),
            )
        )  # why: general text
    L.append('')
if he:  # handedit.py import: what the person changed, and what it needs now
    n += 1
    par = he.get('parent') or {}
    fc = he.get('figures_changed') or []
    L += [
        f'### {n}. Edited by hand',
        '',
        line(
            f'{he.get("by") or "The person (name not given)"} edited the '
            + ('remediated result' if he.get('base') == 'output' else 'original')
            + f' of run `{"/".join(os.path.normpath(par["run"]).split(os.sep)[-2:]) if par.get("run") else "run not recorded"}` by hand on {DT.day(he.get("when"))} and brought it back'
            + (
                (
                    ' for review, with no AI request for the work order'
                    if he.get('ai_check')
                    else ' for review, with no AI call'
                )
                if he.get('to') == 'review'
                else ' through the whole pipeline'
            )
            + '. ',
            'Note: ',
            nolink(he.get('note') or 'no note given'),
            key='hand_edit',
        ),
        '',
        f'- File before the edit: sha256 `{he.get("base_sha256") or "not recorded"}`; after: `{(he.get("edited") or {}).get("sha256") or "not recorded"}`. '
        'Neither file was changed by this run.',
    ]
    if run.get('carried_from_parent'):
        L += [
            "- Carried from that run's work order, "
            + (
                'moved to the pages the edit gave them'
                if pagemap.words((run.get('carry') or {}).get('pages'))
                else 'since the pages are the same'
            )
            + ': '
            + ' and '.join(
                {
                    'sections': 'which pages are contents, notes and index',
                    'links': 'its fixes to contents link text',
                    'keep_lines': 'its choices for hidden lines',
                    'page_numbers': 'its choices for additional page numbers',
                }.get(k, f'`{k}`')
                for k in run['carried_from_parent']
            )
            + ' (applied without a review card: nothing to decide). Its other decisions are already in the file.'
        ]
    cy = run.get('carry') or {}  # #105: matched by content onto an edited original
    if cy.get('why'):
        L += [f'- No earlier decision was carried onto this PDF: {cy["why"]}.']
    elif cy.get('items') is not None and (cy['items'] or cy.get('keys') or cy.get('not_carried')):
        done = {d.get('id'): d.get('status') for d in ((rv_session or {}).get('decisions') or [])}
        mine = [i for i in cy['items']] + [i for i in done if i.split(':')[0] in (cy.get('keys') or [])]
        seen = sum(1 for i in set(mine) if done.get(i) in ('approved', 'changed', 'rejected', 'seen'))
        L += [
            f"- Carried from that run's work order by matching what each decision is about (the same picture, text or place), not its object number: "
            f'{len(set(mine))} decision{"s" if len(set(mine)) != 1 else ""} came back as review cards, of which {seen} {"was" if seen == 1 else "were"} reviewed.'
            + (
                f' {len(cy["not_carried"])} did not match and were left to the reviewer: '
                + '; '.join(
                    f'{excerpt(x.get("label") or "a decision", n=50)}'
                    + (f' ({pg(x["page"])})' if x.get('page') else '')
                    + f', {x.get("why") or "no reason recorded"}'
                    + (f' (chosen by {x["by"]})' if x.get('by') else '')
                    for x in cy['not_carried'][:12]
                )
                + ('; and more' if len(cy['not_carried']) > 12 else '')
                + '.'
                if cy.get('not_carried')
                else ''
            )
        ]
    if not cy.get('why') and pagemap.words(cy.get('pages')):  # #195: the edit added or removed pages
        L += [
            f'- The edit changed the pages: {pagemap.words(cy["pages"])}. Decisions tied to a page were moved with their pages; one whose page the edit took out is listed as not matched.'
        ]
    who_ = (rv or {}).get('reviewer') or 'the reviewer'

    def drafted(it):
        """An alt text the AI drafted (hand_edit.ai_check) and the reviewer approved or changed, in words; '' for any other."""
        return {
            'approved': f' (drafted by the AI, approved by {who_})',
            'changed': f' (drafted by the AI, changed by {who_})',
        }.get(it.get('ai_draft'), '')

    def not_written(f, word):
        at = f.get('page')
        k_, w_ = left_by(('alt', 'page_figures'), page=at)
        # a row knows its page, not its figure: it is said to be left only when every figure of the page is (one choice covers a whole-page figure)
        of = max(
            sum(1 for x in fc + (he.get('figures_lost') or []) if x.get('page') == at),
            sum(1 for t in ((ri or {}).get('hand_edit') or {}).get('targets') or [] if t.get('page') == at),
        )
        if k_ >= of or left_by(('page_figures',), page=at)[0]:
            return f'**none written**: left without alt text {w_}'
        return f'**{word}**' + (f' ({k_} of {of} figures on this page left without alt text {w_})' if k_ else '')

    if fc:
        new_alt = collections.defaultdict(list)
        for it in wo.get('alt') or []:
            if (figs.get(it.get('obj')) or {}).get('page'):
                new_alt[figs[it['obj']]['page']].append(it)
        L += [
            f'- {len(fc)} figure{"s hold" if len(fc) != 1 else " holds"} a new image, so the alt text written for the old one was removed before this run:',
            '',
            '| Page | Alt text removed | Alt text on that page in this run |',
            '|---|---|---|',
        ]
        L += [
            f'| {pg(f.get("page"))} | '
            + (f'"{in_cell(excerpt(f["alt"], n=120))}"' if f.get('alt') else 'none')
            + ' | '
            + (
                '; '.join(
                    f'"{in_cell(excerpt(a.get("alt"), n=120))}"{drafted(a)}' for a in new_alt.get(f.get('page'), [])
                )
                or not_written(f, 'none written: write it')
            )
            + ' |'
            for f in fc
        ]
    if ar_ := handedit_.alt_rows(he):
        L += [
            '',
            line(
                f'- **{len(ar_)} alt text{"s" if len(ar_) != 1 else ""} changed in the edit**: compare each with its picture.',
                key='hand_edit:alt',
                pages=[r['page'] for r in ar_],
            ),
            '',
            '| Page | Alt text before | Alt text now |',
            '|---|---|---|',
        ]
        L += [
            line(
                f'| {pg(r["page"])} | ',
                nolink('; '.join(f'"{cell(t)}"' if t != handedit_.NO_ALT else t for t in r['before'])),
                ' | ',
                nolink(
                    '; '.join(f'"{cell(t)}"' if t not in (handedit_.NO_ALT, handedit_.GONE) else t for t in r['after'])
                ),
                (f'. {r["note"]}' if r['note'] else '') + ' |',
                entry=False,
                pages=[r['page']],
            )
            for r in ar_
        ]
    fl = he.get('figures_lost') or []
    if fl:  # Acrobat's Edit PDF can rewrite a page nobody touched and drop its tags
        on_page = collections.defaultdict(list)
        for it in wo.get('alt') or []:
            if (figs.get(it.get('obj')) or {}).get('page'):
                on_page[figs[it['obj']]['page']].append(it)
        for it in wo.get('page_figures') or []:
            on_page[it.get('page')].append(it)
        L += [
            '',
            line(
                f'- **{len(fl)} figure{"s" if len(fl) != 1 else ""} lost {"their tags" if len(fl) != 1 else "its tag"} in the edit**: the image is now untagged. '
                'A page left with no tags gets whole-page alt text on the review page; otherwise re-tag it in Acrobat, or check it is meant to be decoration.',
                key='hand_edit:figures_lost',
                pages=[f.get('page') for f in fl],
            ),
            '',
            '| Page | Alt text it had | Alt text on that page in this run |',
            '|---|---|---|',
        ]
        L += [
            f'| {pg(f.get("page"))} | '
            + (f'"{in_cell(excerpt(f["alt"], n=120))}"' if f.get('alt') else 'none')
            + ' | '
            + (
                '; '.join(
                    f'"{in_cell(excerpt(a.get("alt"), n=120))}"{drafted(a)}'
                    for a in on_page.get(f.get('page'), [])
                    if a.get('alt')
                )
                or not_written(f, 'none written')
            )
            + ' |'
            for f in fl
        ]
    if he.get('outside_figures'):
        L += [
            '',
            f'- New images that no figure holds, on {pgs([x["page"] for x in he["outside_figures"]])}: check whether each needs to be a figure or decoration.',
        ]
    tp = he.get('text_pages') or []
    same, diff = [x['page'] for x in tp if x.get('heard_same')], [x['page'] for x in tp if not x.get('heard_same')]
    if same:
        L += [
            '',
            line(
                f'- Text changed on {pgs(same)}: only the spaces between words, so it reads the same with spaces from the gaps '
                '(Acrobat can drop space characters on pages it rewrites).',
                key='hand_edit:text_spaces',
                pages=same,
            ),
        ]
    if diff:
        L += [
            '',
            line(
                f'- **CHECK: the text reads differently after the edit on {pgs(diff)}.** Compare these pages with the run it came from '
                'and with the print.',
                key='hand_edit:text_changed',
                pages=diff,
            ),
        ]
    L += hand_edit_tags(he)  # #101: reading order, tables, headings, tags removed
    ck = he.get('ai_check')
    if ck:  # #100: what the AI was asked, what it said, and who decided
        from lib import hecheck

        L += [
            '',
            line(
                f'- **The AI checked the edit before the review** ({hecheck.words(ck)}; model `{ck.get("model") or "not recorded"}` · prompt '
                f'`{ck.get("prompt_file") or "not recorded"}` ({ck.get("prompt_sha256") or "hash not recorded"}) · ${_hc.total(ck):.3f}). '
                'Its answers were suggestions on the review page: a person approved or changed each alt text, and nothing was applied without that review.',
                key='hand_edit:ai_check',
                entry=False,
            ),
        ]
        tv = (ck.get('kept') or {}).get('text_pages') or []
        if tv:
            L += ['', '| Page | What the AI said about the changed text | Why |', '|---|---|---|']
            L += [
                f'| {pg(t["page"])} | {({"correction": "a correction", "damage": "damage", "unsure": "not sure"}).get(t["verdict"], t["verdict"])} | {in_cell(excerpt(t["why"], n=160))} |'
                for t in tv
            ]
            L += ['', 'These readings are suggestions: compare each page with the print.']
        elif ck.get('outcome') != 'done':
            L += ['', f'- The AI check gave no suggestions: {hecheck.words(ck)}.']
        for d in hecheck.answers(ck)[
            'deferrals'
        ]:  # what the AI could not decide: information, nothing was applied for it
            L += [
                '',
                f'- The AI left this to a person: **{excerpt(d["what"], n=120)}**'
                + (f' ({pgs(d["pages"])})' if d['pages'] else '')
                + (f': {excerpt(d["why"], n=240)}' if d['why'] else '')
                + '.',
            ]
    if (he.get('pages') or [None, None])[0] != (he.get('pages') or [None, None])[1]:
        L += ['', f'- Pages: {he["pages"][0]} before the edit, {he["pages"][1]} after.']
    L.append('')
if rv:

    def _same_pdf(c):
        """A change to `language` that leaves the PDF as it was: apply.py's op_language tags kana on every book, "ja" when the
        order gives no kana_runs, so removing "ja" removes nothing from the PDF."""
        if c['where'] not in ('language', 'language.kana_runs'):
            return False

        def effect(v):
            v = {'kana_runs': v} if c['where'] == 'language.kana_runs' else v if isinstance(v, dict) else {}
            return scripts.action('kana', 'か', doc.get('lang') or '', v.get('kana_runs')), v.get('runs') or []

        return effect(c.get('ai')) == effect(c.get('person'))

    _rows = {d.get('id'): d for d in (rv_session or {}).get('decisions') or []}

    def change_name(c):
        """A changed decision as its card names it ("Heading change: Introduction"); the names in the work order are in record.json."""
        from review import core as RC

        w, i = c['where'], re.sub(r'^obj ', '', str(c.get('id') or ''))
        d = _rows.get(f'{w}:{i}') or _rows.get(w) or _rows.get(f'key:{w}')
        if d:
            return cell(
                f'{d.get("kind")}: {d.get("label")}'
                + (f' (PDF {d["page"]})' if d.get('page') and 'PDF' not in str(d.get('label')) else ''),
                n=140,
            )
        f = figs.get(i) if w == 'alt' else None
        k = w.split('.')[0]
        return RC.ADD_KINDS.get(k, k[:1].upper() + k[1:].replace('_', ' ')) + (
            f' ({pg(f["page"])})'
            if f and f.get('page')
            else f' ({pg(c["person"]["page"])})'
            if isinstance(c.get('person'), dict) and isinstance(c['person'].get('page'), int)
            else ''
        )

    def _v(x):
        return in_cell(
            json.dumps(x, ensure_ascii=False)
            if isinstance(x, (dict, list))
            else f'"{x}"'
            if isinstance(x, str)
            else str(x)
        )

    n += 1
    L += [
        f'### {n}. Work order reviewed by a person',
        '',
        (
            f'{rv["reviewer"]} made the work order on {DT.day(rv["date"])} ({rv.get("method")}); there was no AI call, so every decision is theirs'
            + (', except an approval kept from the earlier version (below).' if rv.get('carried_approvals') else '.')
            if run.get('no_model')
            else f"{rv['reviewer']} reviewed the AI's work order on {DT.day(rv['date'])}, before it was applied ({rv.get('method')}). "
            "The result is what was applied; the AI's version is kept in the run's record."
        ),
        '',
    ]
    if rv_session:
        sid, ss = rv_session['session'], {x['id']: x for x in rv_session.get('sessions') or []}
        me = ss.get(sid) or {}
        frm = me.get('from')
        start = (
            ('an empty work order (no AI call)' if run.get('no_model') else "the AI's decisions")
            if frm in ('ai', None)
            else 'the recorded summary of a previous review'
            if frm == 'summary'
            else f'session {int(frm)}' + (' (summary only)' if (ss.get(frm) or {}).get('summary_only') else '')
        )
        L += [
            f'This result comes from review session {int(sid)}, started from {start}'
            + (
                f': {me["carried"]} choices carried from it, {me.get("since_start", 0)} changed in this session'
                if me.get('carried')
                else ''
            )
            + (
                f'; {me["not_carried"]} previous choices did not carry (their decision is not the same)'
                if me.get('not_carried')
                else ''
            )
            + '. Every session and every previous result is kept with the run; "Review again" on the run page reviews it again.',
            '',
        ]
    if rv.get('changes'):
        L += ['| Decision | Change | AI | Person |', '|---|---|---|---|']
        L += [
            f'| {change_name(c)} | {c["change"]}{" (the PDF is the same)" if _same_pdf(c) else ""} | '
            + (_v(c['ai']) if 'ai' in c else '—')
            + ' | '
            + ((c['person'] if c['change'] == 'kept' else _v(c['person'])) if 'person' in c else '—')
            + ' |'
            for c in rv['changes']
        ]
        if any(_same_pdf(c) for c in rv['changes']):
            L += [
                '',
                'The change to "Language" made no difference to the PDF: kana (hiragana and katakana) is used only in Japanese, so the pipeline '
                'reads it as Japanese with or without this instruction.',
            ]
    else:
        L.append('No changes: every decision was kept as the AI wrote it.')
    from review import approvals as AP  # #227: tables on scans and text pages a person approved, and those left alone

    if rv.get('approvals'):
        L += [''] + AP.said(rv['approvals'], log, page_ranges, DT.day)
    if (rv.get('counts') or {}).get('accepted_unreviewed'):
        L += ['', f'**{rv["counts"]["accepted_unreviewed"]} decisions were accepted without being reviewed.**']
    for x in rv.get('carried_approvals') or []:  # an edited PDF: whose approval it still is
        L += [
            '',
            line(
                'The document title "',
                nolink(cell(x.get('title'))),
                f'" was approved by {x["reviewer"]} on {DT.day(x.get("date"))}, for the earlier version'
                + (
                    f' (Session {int(x["session"])} of run `{x["run"]}`)'
                    if str(x.get('session') or '').isdigit() and x.get('run')
                    else ''
                )
                + '. The edited PDF still has this title, so that approval is kept.',
                key='carried:title',
            ),
        ]
    if autoclear.of(rv):  # wave C2: one by one, never among what a person approved
        _no = collections.defaultdict(list)
        for x in autoclear.unproven(rv):
            _no[x['id']].append(x['why'])
        L += [
            '',
            f'**Applied Automatically ({autoclear.count(rv)}).** The PDF itself proves each of these, so no person was asked. No individual review.',
            '',
            '| Decision | Page | Before → After | Evidence | Review |',
            '|---|---|---|---|---|',
        ]
        L += [
            line(
                '| ',
                nolink(cell(r.get('label') or autoclear.NAMES.get(r.get('rule')) or 'Decision')),
                f' | {(page_ranges(r["pages"]) if r.get("pages") else pg(r["page"]) if r.get("page") else "Whole PDF")} | {cell(r.get("was"))} → {cell(r.get("now"))} | ',
                nolink(cell(' '.join(r.get('evidence') or []))),
                ' | No individual review'
                + (
                    f'. **Not confirmed in the finished PDF: {cell("; ".join(_no[r["id"]]))}**'
                    if r['id'] in _no
                    else ''
                )
                + ' |',
                key=f'auto:{r["id"]}',
                pages=r.get('pages') or ([r['page']] if r.get('page') else []),
            )
            for r in autoclear.of(rv)
        ]
    _pressed = {'approve': [], 'reject': []}  # wave C2: these are counted above; here is how they were made
    for _press in c2groups.of(rv):  # a press without an `action` is an approval
        _pressed['reject' if _press.get('action') == 'reject' else 'approve'].append(_press)
    for _action, _word, _among in (('approve', 'Approved', 'approvals'), ('reject', 'Rejected', 'rejections')):
        if not _pressed[_action]:
            continue
        _d = {d.get('id'): d for d in (rv_session or {}).get('decisions') or []}
        _n = sum(len(e.get('rows') or []) + len(e.get('more') or []) for e in _pressed[_action])
        _who = c2groups.people(_pressed[_action], rv['reviewer'])
        L += [
            '',
            f'**{_word} in a Group ({_n}).** {" and ".join(_who)} {_word.lower()} these together, in "Suggested Groups", after they were shown side by side. They are among the {_among} counted above.',
            '',
            '| Group | Decisions | Pages |',
            '|---|---|---|',
        ]
        for e in _pressed[_action]:
            ids = [r['id'] for r in e.get('rows') or []] + [f'add:retype:{o}' for o in e.get('more') or []]
            ds_ = [_d.get(i) or {} for i in ids]
            names = [excerpt(d['label'], n=60) for d in ds_ if d.get('label')]
            _by = f' ({c2groups.people([e], rv["reviewer"])[0]})' if len(_who) > 1 else ''
            L.append(
                line(
                    f'| {cell((e.get("name") or "Suggested Group") + _by)} | {len(ids)}' + (': ' if names else ''),
                    nolink('; '.join(cell(t) for t in names)),
                    f' | {pgs([d["page"] for d in ds_ if d.get("page")]) or "—"} |',
                    key=f'group:{e.get("id")}',
                    pages=[d['page'] for d in ds_ if d.get('page')],
                )
            )
    if rv.get('dropped_on_check'):
        L += ['', 'Edits not accepted by the check (not applied):', ''] + [
            f'- {d["where"]}: {d["why"]} ({_v(d["item"])})' for d in rv['dropped_on_check']
        ]
    if rv.get('gaps'):
        L += ['', 'Gaps the reviewer left open, with their reason:', ''] + [
            f'- {g["what"]} Reason: {g["reason"]}' for g in rv['gaps']
        ]
    if rv.get('notes') or rv.get('note'):
        from review import sessions as RS  # each note named by its card (its id after it, for record.json)

        L += (
            ['', 'Reviewer notes:', '']
            + ([f'- {rv["note"]}'] if rv.get('note') else [])
            + [
                f'- {lab}: {t}' if lab else f'- `{k}`: {t}'
                for lab, k, t in RS.note_rows(rv, (rv_session or {}).get('decisions'), (ri or {}).get('items'))
            ]
        )
    L.append('')
if rb:
    n += 1
    L += [
        f"### {n}. The model's reply held {rb['count']} work orders",
        '',
        f"The reply held {rb['count']} JSON work orders. The last one, the model's final answer, was used exactly as written; "
        'nothing was merged and no earlier one was used. The full reply is in `record.json` (`raw_reply`).',
        '',
    ]
    if rb.get('model_text_before_last'):
        L += (
            ['What the model wrote before the last one:', '']
            + ['> ' + x for x in rb['model_text_before_last'].splitlines()]
            + ['']
        )
    if rb.get('keys_changed_from_previous') is not None:
        L += [
            'Parts that differ from the one before: '
            + (', '.join(f'`{k}`' for k in rb['keys_changed_from_previous']) or 'none')
            + '. '
            'Compare them in `raw_reply` if the change matters.',
            '',
        ]
if pfw_wrapped or pfw_left:
    n += 1
    L += [
        f'### {n}. Pages wrapped as one Figure ({len(pfw_wrapped)})',
        '',
        'Pages with nothing tagged and nothing marked as decoration that hold a drawing (a full-page map, plate or cover). '
        'Each page was wrapped whole in one Figure; nothing on it was changed or removed.',
        '',
    ]
    for w in by_page(pfw_wrapped):
        a = next((x.get('alt') for x in wo.get('page_figures') or [] if int(x.get('page', -1)) == w['page']), None)
        L.append(page_figure_line(w, a, pg))
    for x in by_page(pfw_left):
        L.append(f'- {pg(x["page"])}: not wrapped, left as it is ({x["why"]}).')
    L.append('')
lft = log.get('leftover_text') or {}
if lft.get('tagged') or lft.get('left'):
    n_lt = len(lft.get('tagged') or []) + len(lft.get('left') or [])
    n += 1
    L += [f'### {n}. Text the original left outside the tags ({n_lt} page{"" if n_lt == 1 else "s"})', '']
    L += leftover_lines(lft, pg) + ['']
alts = wo.get('alt', [])
refused = {str(x.get('op')) for x in log.get('rejected') or []}
alt_set = [a for a in alts if f'alt {a["obj"]}' not in refused]
if any(
    x.get('op') == 'alt' for x in log.get('failed') or []
):  # the step stopped with an error: the texts are written in the order's own order
    alt_set = alt_set[: (log.get('applied') or {}).get('figure: alt text', 0)]
alt_not = [a for a in alts if a not in alt_set]
if alt_set:
    n += 1
    L += [
        f'### {n}. Alt text written or changed {BY_AI} ({len(alt_set)})',
        '',
        '| Page | Before | After |',
        '|---|---|---|',
    ]
    for a in by_page(alt_set, key=lambda a: figs.get(a['obj'], {}).get('page')):
        f = figs.get(a['obj'], {})
        L.append(f'| {pg(f.get("page"))} | {in_cell(tagnuls.shown(f.get("alt")) or "—")} | {in_cell(a["alt"])} |')
    L.append('')
    own = (
        []
        if run.get('no_model')
        else [a for a in alt_set if a.get('changed_by') or str(a.get('why') or '').startswith('added by ')]
    )
    if own:  # the heading names the AI: a person's words are not the AI's
        ps = sorted({figs.get(a['obj'], {}).get('page') for a in own} - {None})
        L += [
            f'A person wrote or changed {len(own)} of these texts'
            + (f': {", ".join(pg(p) for p in ps)}.' if ps else '.'),
            '',
        ]
    if asp := log.get('alt_speech'):  # #227
        L += [
            f'{len(asp)} of these figures also had the old alt text as {"its" if len(asp) == 1 else "their"} spoken text, and a screen reader would still have said it. '
            f'It was taken away: {pgs({x["page"] for x in asp})}.',
            '',
        ]
if alt_not:
    n += 1
    L += [
        f'### {n}. Alt text not applied ({len(alt_not)})',
        '',
        'The PDF does not hold these texts. The reasons are under "Decisions Not Applied".',
        '',
        '| Page | Alt text now | Not applied |',
        '|---|---|---|',
    ]
    for a in by_page(alt_not, key=lambda a: figs.get(a['obj'], {}).get('page')):
        f = figs.get(a['obj'], {})
        L.append(f'| {pg(f.get("page"))} | {in_cell(tagnuls.shown(f.get("alt")) or "—")} | {in_cell(a["alt"])} |')
    L.append('')
fig_hidden = {e['obj']: e.get('label', 'element') for e in wo.get('artifacts', {}).get('elements', [])}
fig_unhid = {
    o
    for o, label in fig_hidden.items()  # marked as decoration, and refused: apply.py's two ways of naming it
    if refused & {f'artifact {o}', f'artifact {label} ({o.replace(" ", ", ")})'}
}
kept = [f for o, f in figs.items() if o not in {a['obj'] for a in alts} and (o not in fig_hidden or o in fig_unhid)]
bare = [f for f in kept if not (f.get('alt') or '').strip()]
fsp = log.get('figure_speech') or []  # #227: figures that are text now, without what they said as figures


def figures_made_text(xs):
    said = {}
    for x in by_page(xs):
        said.setdefault(
            tuple(dict.fromkeys(t for t in (' '.join((x.get(k) or '').split()) for k in ('alt', 'spoken')) if t)), []
        ).append(x['page'])
    one = len(xs) == 1
    return (
        f'{len(xs)} {"tag that is text now was a figure" if one else "tags that are text now were figures"} with a text of {"its" if one else "their"} own, '
        'which a screen reader would have said instead of the printed words. It was taken away: '
        + '; '.join(
            (' and '.join(f'"{t}"' for t in ts) or 'an empty text') + f' ({pgs(ps)})' for ts, ps in said.items()
        )
        + '.'
    )


no_figure = {x['obj'] for x in fsp} | {
    it['obj'] for it in wo.get('retype') or [] if it.get('type') != 'Figure' and f'retype {it["obj"]}' not in refused
}
kept = [f for f in kept if (f.get('alt') or '').strip() and f['obj'] not in no_figure]
kept_edited = [f for f in kept if he and handedit_.edited_alt(he, f.get('page'), f.get('alt'))]
kept = [f for f in kept if f not in kept_edited]  # what the person wrote in the edit is under "Edited by hand"
fig_done = {
    it['obj']
    for k_ in ('retype', 'actual_text')
    for it in wo.get(k_) or []  # no figure any more, or it has spoken text
    if it.get('type') != 'Figure' and f'{k_} {it["obj"]}' not in refused
}
bare = [f for f in bare if f['obj'] not in fig_done]
if bare:
    fig_def, glyph_def = structrows.figures_deferred(
        wo.get('deferrals'), [f.get('page') for f in bare if f.get('glyph_in_text')]
    )

    def bare_line(f):
        said = (
            'Marked as decoration by the AI, not applied (see "Decisions Not Applied")'
            if f['obj'] in fig_unhid
            else 'Deferred to a person by the AI (see "Deferred by the AI")'
            if f.get('page') in fig_def or f.get('glyph_in_text') and glyph_def
            else 'No decision was made'
        )
        k_, who_ = left_by(('alt', 'actual_text'), targets=(f['obj'],))
        if k_:
            said = f'Left without alt text {who_}'
        return f'| {pg(f.get("page"))} | {said}{". A tiny image inside a line of text" if f.get("glyph_in_text") else ""} |'

    n += 1
    L += [
        f'### {n}. Figures without alt text ({len(bare)})',
        '',
        'Each of these figures requires alt text, or a mark as decoration.'
        + (
            ' A tiny image inside a line of text may be a printed character: it then requires spoken text (ActualText) instead.'
            if any(f.get('glyph_in_text') for f in bare)
            else ''
        ),
        '',
        '| Page | Decision |',
        '|---|---|',
    ]
    L += [bare_line(f) for f in by_page(bare)] + ['']
if kept:
    n += 1
    L += [
        f'### {n}. Figures that kept their existing alt text ({len(kept)})',
        '',
        f'Not changed {BY_AI}. Check they are adequate.'
        + (
            f' {len(kept_edited)} more {"was" if len(kept_edited) == 1 else "were"} written in the hand edit: see "Edited by Hand".'
            if kept_edited
            else ''
        ),
        '',
        '| Page | Alt text |',
        '|---|---|',
    ]
    L += [f'| {pg(f.get("page"))} | {in_cell(tagnuls.shown(f.get("alt")) or "—")} |' for f in by_page(kept)]
    L.append('')
ats = wo.get('actual_text', [])
if ats or wo.get('rolemap') or log.get('joined') or log.get('made_text'):
    n += 1
    L += [f'### {n}. Headings', '']
    if wo.get('rolemap'):
        cnt = {s['style']: s['count'] for s in digest.get('styles', [])}
        done = log.get('rolemap')
        if done is None:  # a log from before the executor recorded this: drop what it refused
            refused = {
                r['op'].split(' ', 1)[1] for r in log.get('rejected') or [] if r.get('op', '').startswith('rolemap ')
            }
            done = {
                k: {'to': v, 'how': 'RoleMap', 'elements': cnt.get(k, 'not counted')}
                for k, v in wo['rolemap'].items()
                if k not in refused
            }
        L += ['Heading levels by style (as applied):', '', '| Style | Level | How | Elements |', '|---|---|---|---:|']
        L += [
            f'| {in_cell(k)} | {d["to"]} | {d["how"]} | {d["elements"] if d.get("elements") is not None else "not counted"} |'
            for k, d in done.items()
        ]
        not_done = [k for k in wo['rolemap'] if k not in done]
        if not_done:
            L += [
                '',
                'Not applied (see "Decisions Not Applied"): '
                + ', '.join(f'`{k}` → {wo["rolemap"][k]}' for k in not_done),
            ]
        L.append('')
    if wo.get('merges'):
        L += [
            'Merged: '
            + '; '.join(f'`{m["style"]}` into the {m["direction"]} `{"/".join(m["with"])}`' for m in wo['merges']),
            '',
        ]
    L += joined_headings(log, intake)
    if log.get('made_text'):
        L += [
            'Headings the pipeline made ordinary text. Check that none of them is a heading:',
            '',
            '| Page | Text | Was | Reason |',
            '|---|---|---|---|',
        ]
        L += [
            f'| {pg(m.get("page"))} | {cell(m["text"])} | {m["was"]} | {cell(plainwhy.made_text(m))} |'
            for m in log['made_text']
        ] + ['']
    if ats:
        no_ = {
            str(x.get('op')) for k_ in ('rejected', 'failed') for x in log.get(k_) or []
        }  # each refused one by its object, or the whole step stopped by an error
        sp_ = (log.get('spoken_text') or {}).get('items') or []
        tried_ = {x['obj'] for x in sp_} if 'actual_text' in no_ else set()
        corr_ = {
            x['obj'] for x in sp_ if x.get('outcome') == 'removed'
        }  # #215: its words were corrected by a person; not under "Decisions Not Applied"
        unneeded_ = {x['obj'] for x in sp_ if x.get('outcome') == 'not_needed'}
        ats_ = [
            (
                tag_page(a['obj']),
                a,
                'corrected'
                if a['obj'] in corr_
                else 'not needed'
                if a['obj'] in unneeded_
                else 'refused'
                if f'actual_text {a["obj"]}' in no_ or 'actual_text' in no_ and a['obj'] not in tried_
                else 'set',
            )
            for a in ats
        ]
        set_, not_, left_, same_ = (
            [(p_, a) for p_, a, how_ in by_page(ats_, key=lambda x: x[0]) if how_ == h_]
            for h_ in ('set', 'refused', 'corrected', 'not needed')
        )
        if set_:
            L += (
                ['Spoken text set by the AI (should match what is printed):', '', '| Page | Text |', '|---|---|']
                + [f'| {pg(p_)} | {in_cell(a["text"])} |' for p_, a in set_]
                + ['']
            )
        if not_:
            L += [
                'Spoken text not applied (see "Decisions Not Applied"): '
                + '; '.join(f'{pg(p_)}, "{a["text"]}"' for p_, a in not_),
                '',
            ]
        if left_:
            L += [
                'Spoken text left out because a person corrected its words: '
                + '; '.join(f'{pg(p_)}, "{a["text"]}"' for p_, a in left_),
                '',
            ]
        if same_:
            L += [
                'Spoken text left out because the words already read this way: '
                + '; '.join(f'{pg(p_)}, "{a["text"]}"' for p_, a in same_),
                '',
            ]
        if gone_ := [x for x in sp_ if 'removed_text' in x]:
            L += [
                'Earlier spoken text removed from these tags, because it said something else than the text that is read now. Check that nothing is missing:',
                '',
                '| Page | Removed | Read now |',
                '|---|---|---|',
            ]
            L += [
                f'| {pg(x.get("page"))} | {cell(tagnuls.shown(x["removed_text"])) or "(empty)"} | {cell(x["spoken"])} |'
                for x in by_page(gone_)
            ] + ['']
rt = wo.get('retype', [])
types_ = captionlevels.final_types(rt, log)
at_ = {**captionplaces.found(digest, fulltext, log), **elems}  # the digest doesn't list every caption by itself
had_type = [r for r in rt if at_.get(r['obj'], {}).get('style') == types_[str(r['obj'])]]  # nothing changed
rt_changed = [r for r in rt if r not in had_type]
if rt:
    n += 1
    L += [f'### {n}. Elements retyped {BY_AI} ({len(rt_changed)})', '']
if rt_changed:
    L += [
        'Check each one is (or is not) a heading as decided.',
        '',
        '| Page | Text | Before | After |',
        '|---|---|---|---|',
    ]
    for r in by_page(rt_changed, key=lambda r: at_.get(r['obj'], {}).get('page') or tag_page(r['obj'])):
        e = at_.get(r['obj'], {})
        t_ = (fulltext.get('elements') or {}).get(r['obj']) or e.get('text')
        L.append(
            xl(
                lambda X: f'| {pg(e.get("page") or tag_page(r["obj"]))} | {X(t_) if t_ else "(no text)"} | {e.get("level") or e.get("style") or ("Figure" if r["obj"] in figs else "(no style)")} | {types_[str(r["obj"])]} |'
            )
        )
    L.append('')
if rt:
    if had_type:
        L += [
            f'{len(had_type)} more {"was" if len(had_type) == 1 else "were"} named with the type {"it" if len(had_type) == 1 else "they"} already had, '
            'so nothing changed there.',
            '',
        ]
    if same_ := captionlevels.still_set(
        mpr.get('caption_levels') or [], rt, log
    ):  # without a caption that a person gave another level since
        L += [
            'The AI gave these captions another level. The pipeline set the level that most headings with the same words have:',
            '',
        ]
        L += [
            xl(
                lambda X,
                x=x: f'- {pg(x["page"])}: "{X(x["text"])}", {x["was"]} from the AI, now {x["now"]} like at least {x["same"]} other headings',
                pages=[x['page']],
            )
            for x in by_page(same_, key=lambda x: x['page'])
        ] + ['']
if fsp:
    L += [figures_made_text(fsp), '']
if tk := (log.get('table_kids') or {}).get('moved'):  # #227: a caption that became another type leaves its table
    n += 1
    L += [
        f'### {n}. Tags moved out of a table ({len(tk)})',
        '',
        'Each was directly inside a table, and is no longer its caption. '
        'It is now read just before the table or just after it, as it stands on the page.',
        '',
        '| Page | Text | Type | Read |',
        '|---|---|---|---|',
    ]
    L += [
        xl(
            lambda X: f'| {pg(x["page"])} | {X(x["text"]) if x.get("text") else "(no text)"} | {x["type"]} | {x["side"]} the table |'
        )
        for x in by_page(tk, key=lambda x: x['page'])
    ] + ['']
if fc := log.get('flattened_captions'):
    n += 1
    L += [
        f'### {n}. Captions of lists and tables taken apart ({len(fc)})',
        '',
        'Each was the caption of a list or a table that is now plain paragraphs, and nothing gave it '
        'another tag, so it is a paragraph too. If one heads the text below it, a person can make it a heading on the review page.',
        '',
        '| Page | Text |',
        '|---|---|',
    ]
    L += [
        xl(lambda X, x=x: f'| {pg(x["page"])} | {X(x["text"]) if x.get("text") else "(no text)"} |')
        for x in by_page(fc, key=lambda x: x['page'])
    ] + ['']
# #227: headings from a rule are not in the work order, so the first review didn't show them. "Review again" does (lib/ruleheads.py),
# and a heading that a person decided there leaves the open list
_rh = log.get('rule_headings') or {}
RH_WHERE = 'These are not decisions of the AI. "Review again" shows them with their pages, under "Headings Set by a Rule", where a person confirms or changes the level, or selects "Not a heading".'


def rh_decided(step):
    done, left = ([x for x in _rh.get(k) or [] if x.get('step') == step] for k in ('done', 'left'))
    out = []
    if done:
        out += ['Decided by a person:', '']
        out += [
            xl(
                lambda X: f'- {pg(x["page"])}: "{X(x["text"])}" {ruleheads.became(x)} ({x["by"]}, {x["on"]})',
                pages=[x['page']],
            )
            for x in done
        ] + ['']
    if left:
        out += ['Decided by a person, but not applied:', '']
        out += [xl(lambda X: f'- {pg(x["page"])}: "{X(x["text"])}": {x["why"]}', pages=[x['page']]) for x in left] + [
            ''
        ]
    return out


mh, mh_ = log.get('missed_h1') or [], rh_decided('missed_h1')
if mh or mh_:  # 212b L3
    n += 1
    L += [f'### {n}. Second top-level headings given a level by rule ({len(mh)}{" to check" if mh_ else ""})', '']
    if mh:
        L += [
            'Each was still tagged as a title (H1). It now has the level that the AI gave to a heading of the same kind (tag, font and size) on the same page. '
            f'Check the level. {RH_WHERE}',
            '',
        ]
        L += [
            xl(
                lambda X: f'- {pg(x["page"])}: "{X(x["text"])}" is now {x["to"]}, like "{X(x["like"])}"',
                pages=[x['page']],
                **({} if i_ else {'key': 'rule:missed_h1'}),
            )
            for i_, x in enumerate(mh)
        ] + ['']
    L += mh_
_ch, ch_ = log.get('contents_heads') or {}, rh_decided('contents_heads')
if _ch.get('made') or _ch.get('level') or ch_:
    n += 1
    L += [
        f'### {n}. Headings added from the contents page ({len(_ch.get("made") or [])}{" to check" if ch_ else ""})',
        '',
    ]
    if _ch.get('made'):
        L += [
            'The contents page names each of these titles and its page. The line there was tagged as a paragraph, and was made a heading by the pipeline, '
            f'for a person to check. Check that each is a heading and that its level is right. {RH_WHERE}',
            '',
        ]
        L += [
            xl(
                lambda X: f'- {pg(x["page"])}: "{X(x["text"])}" is now {x["to"]}',
                pages=[x['page']],
                **({} if i_ else {'key': 'rule:contents_heads'}),
            )
            for i_, x in enumerate(_ch['made'])
        ] + ['']
    if _ch.get('level'):
        L += [
            'These titles were found on their pages too, but were left as paragraphs, because their level could not be told. Check whether each requires a heading tag. '
            '"Review again" shows them in the same place, where a person sets the level.',
            '',
        ]
        L += [
            xl(
                lambda X: f'- {pg(x["page"])}: "{X(x["text"])}"',
                pages=[x['page']],
                **({} if i_ or _ch.get('made') else {'key': 'rule:contents_heads'}),
            )
            for i_, x in enumerate(_ch['level'])
        ] + ['']
    L += ch_
_hg = log.get('heading_groups') or {}  # #227 (283): lines that a person made headings, many in one step
if _hg.get('done') or _hg.get('left'):
    k_ = sum(len(g['lines']) for g in _hg.get('done') or [])
    n += 1
    L += [
        f'### {n}. Lines made headings by a person ({k_:,})',
        '',
        'These lines look alike, and the AI did not decide on them. A person made them headings in one step, under "Lines That Look Like Headings" on the review page. '
        'record.json lists every line.',
        '',
    ]
    if s_ := sum(bool(x.get('cut')) for g in _hg.get('done') or [] for x in g['lines']):
        L += [
            f'{s_:,} of them stood in the same paragraph as {"its" if s_ == 1 else "their"} text. Each now has a heading tag of its own before the paragraph. The words are the same.',
            '',
        ]
    for g in _hg.get('done') or []:
        a_, z_, m_ = g['lines'][0], g['lines'][-1], g.get('kept_as_text') or 0
        L.append(
            xl(
                lambda X: f'- {len(g["lines"]):,} {"line" if a_ is z_ else "lines"} at level {g["level"][1:]}, '
                + (
                    f'"{X(a_["text"])}" on {pg(a_["page"])}'
                    if a_ is z_
                    else f'from "{X(a_["text"])}" on {pg(a_["page"])} to "{X(z_["text"])}" on {pg(z_["page"])}'
                )
                + f'. Decided by {headgroups.people(g, DT.day)}.'
                + (
                    f' {m_:,} {"line of the group was" if m_ == 1 else "lines of the group were"} left as before.'
                    if m_
                    else ''
                ),
                pages=sorted({x['page'] for x in g['lines']}),
            )
        )
    L.append('')
    if _hg.get('left'):
        L += ['Decided by a person, but not applied:', '']
        L += [
            xl(lambda X: f'- {pg(x["page"])}: "{X(x["text"])}": {x["why"]}', pages=[x['page']]) for x in _hg['left']
        ] + ['']
_hl = [x for x in left_as_is if x['kind'] == headgroups.KIND]
if _hl:  # #227 (327): and those a person looked at and left as they are
    k_ = sum(x.get('lines') or 0 for x in _hl)
    n += 1
    L += [
        f'### {n}. Lines that look like headings, left as they are ({k_:,})',
        '',
        'These lines look alike, and the AI did not decide on them. A person chose to leave them as they are. Nothing was changed.',
        '',
    ]
    L += [
        line(
            f'- {x.get("lines") or 0:,} {"line" if x.get("lines") == 1 else "lines"} on {page_ranges(x.get("pages") or [x.get("page")])}: {"left as they are" if x.get("headings") else "left as text"} by {x["by"]} on {DT.day(x["on"])}.',
            key=f'left:heads:{i}',
            pages=x.get('pages') or [],
        )
        for i, x in enumerate(_hl)
    ] + ['']
no_ = {str(b.get('op')) for b in log.get('rejected') or []}
fl = [
    f for f in wo.get('flatten', []) if f'flatten {f["obj"]}' not in no_
]  # a refused one is under "Decisions not applied"
flat_ = {f['obj'] for f in fl}
kept_tables = [t for o, t in tables_.items() if o not in flat_]
if fl or kept_tables:
    n += 1
    L += [f'### {n}. Lists and tables', '']
    for f in fl:
        x = lists_.get(f['obj']) or tables_.get(f['obj']) or {}
        kind = 'list' if f['obj'] in lists_ else 'table'
        t_ = ' / '.join(
            (fulltext.get('lists' if kind == 'list' else 'tables') or {}).get(f['obj'])
            or x.get('first_items')
            or x.get('first_rows')
            or []
        )
        L.append(
            xl(
                lambda X: f'- Flattened {kind} {on_pg(x.get("page"))}'
                + (f': "{X(t_)}"' if t_ else '')
                + (f' ({f["why"]})' if f.get('why') else '')
            )
        )
    for x in log.get('tables') or []:
        more = [
            f'{x[k]} {name}'
            for k, name in (
                ('title_rows', 'title row(s) made the caption'),
                ('note_rows', 'note row(s) moved after the table'),
                ('cells_to_TD', 'false header cell(s) set back to data'),
                ('cells_with_headers', 'data cell(s) tied to their headers by ID'),
            )
            if x.get(k)
        ]
        if x.get('kept_header_rows'):
            more.append(
                f'{len(x["kept_header_rows"])} of them kept by rule: column names printed again at the top of a page'
            )
        more += [
            f'{len(x[k])} {name}'
            for k, name in (('group_rows', 'group row(s)'), ('repeat_rows', 'repeated header row(s)'))
            if x.get(k)
        ]
        L.append(
            f'- Header cells marked by the AI {on_pg(x.get("page"))}: {x["header_rows"]} header row(s), {x["header_cols"]} header column(s), '
            f'{x["cells_to_TH"]} cells changed to header cells'
            + (f'; {", ".join(more)}' if more else '')
            + '. Check they are the real headers.'
        )
    if kept_tables:
        L += ['', f'Tables kept as tables ({len(kept_tables)}): check header cells and reading order.', '']
        first_ = lambda t: ((fulltext.get('tables') or {}).get(t['obj']) or t.get('first_rows') or [''])[0]
        L += [
            xl(
                lambda X: f'- {pg(t.get("page"))}: {t["rows"]} rows × {t["cols"]} columns, {t["header_cells"]} header cells.'
                + (f' "{X(first_(t))}"' if first_(t) else '')
            )
            for t in by_page(kept_tables)
        ]
    L.append('')
for rows_, src_, pre_, lead_ in (
    (text_rows, intakerows, 'intake-text', intakerows.LEAD),
    (
        audit_rows,
        auditrows,
        'audit',
        'This is a record of what the automated checks found. Nothing was changed because of it.',
    ),
):
    if not rows_:
        continue  # #227: likelihoods, every page listed
    n += 1
    L += [f'### {n}. {src_.SECTION}', '', lead_, '']
    for f_ in rows_:
        L += [f'**{f_["title"]}:** {f_["intro"]}', '']
        L += [
            line(f'- {t_}', key=f'{pre_}:{src_.NAMES.index(f_["name"])}:{i}', pages=sorted({p for p in ps_ if p}))
            for i, (t_, ps_) in enumerate(f_['lines'])
        ] + ['']
tq = digest.get('text_quality', {})
if tq.get('producer_says_ocr') or (tq.get('pages_with_full_page_image', 0) > 0.5 * (src.get('pages') or 1)):
    n += 1
    L += [
        f'### {n}. Scanned book: the text layer comes from OCR',
        '',
        f'{nc(tq.get("pages_with_full_page_image"))} of {nc(src.get("pages"))} pages are full-page images. Screen readers read the OCR text, '
        f'which may contain recognition errors (suspect-token rate {nc(tq.get("suspect_tokens_per_1000"))} per 1,000). '
        f'Spot-check these pages against the scan: {pgs(tq.get("worst_pages", []))}. '
        + (
            'Misread words the AI could read from the scan are listed under "OCR Words Given Their Printed Spelling"; other errors stay. '
            if ow_forms
            else ''
        )
        + 'Corrections to the text itself are an editorial decision.',
        '',
    ]
dw = {w['text']: w for w in digest.get('ocr_words') or []}
ow_rewritten = bool(
    (log.get('ocr_text_rewritten') if isinstance(log, dict) else None)
)  # #49: the OCR text itself was rewritten
ow_spans = bool(hyphenlines.other_spoken_texts(ver)) if isinstance(ver, dict) else False
ow_ai = (
    {
        w_.get('text'): x.get('reads')
        for x in (wo_ai or {}).get('ocr_words') or []
        if isinstance(x, dict)  # #224: the AI's own readings, in a reviewed run
        for w_ in digest.get('ocr_words') or []
        if w_.get('id') == x.get('id')
    }
    if isinstance(wo_ai, dict)
    else None
)


def ow_by(x):
    return (
        'AI'
        if ow_ai is None or ow_ai.get(x['text']) == x['reads']
        else 'AI, changed by a person'
        if x['text'] in ow_ai
        else 'Added by a person'
    )


if ow_forms or digest.get('ocr_words'):
    n += 1
    checked = ow_run.get('sent', len(dw))
    L += [
        f'### {n}. OCR words given their printed spelling ({len(ow_forms)} forms, {okinaplaces.full(ow)} places{ow_single_words})',
        '',
        'The OCR misread these words, mostly letters with diacritics (ā or ū read as "ii"). The AI read them from crops of the scan'
        + (
            ', and a person changed or added some of the readings in review'
            if any(ow_by(x) != 'AI' for x in ow_forms)
            else ''
        )
        + '. '
        + (
            'The OCR text itself now has the printed spelling, so screen readers, copying and search all give it. '
            + spans_note([ow])
            if ow.get('rewritten')
            else "The OCR text itself now has the printed spelling (where the OCR layer is OCRmyPDF's), so screen readers, copying and search all give it"
            + (
                '; elsewhere it is given as ActualText, which Preview and other PDFKit readers ignore'
                if ow_spans
                else ''
            )
            + '. '
            if ow_rewritten and 'rewritten' not in ow
            # a record from before #224
            else 'Screen readers now speak the printed spelling, and copying gives it (ActualText); the OCR text underneath is unchanged, '
            'so a text search still finds the OCR spelling. Apps that ignore ActualText (Preview and other PDFKit readers, some checkers) '
            'still show the OCR spelling. '
        )
        + 'Check each reading against the scan on its first page.',
        '',
    ]
    if ow_forms:
        L += ['| OCR text | Printed | Read by | Places | First pages |', '|---|---|---|---:|---|']
        L += [
            f'| {in_cell(x["text"])} | {in_cell(x["reads"])} | {ow_by(x)} | {okinaplaces.table_cell(x, ow)}'
            + f' | {pgs(dw.get(x["text"], {}).get("pages") or [])} |'
            for x in sorted(ow_forms, key=lambda x: -(x.get('found') or 0))
        ]
        L.append('')
    if ow_stale:  # the reply was written for another list: say what it read, not today's count
        rr, dropped_n = ow_run.get('reply_read'), ow_run.get('reply_readings_dropped')
        L.append(
            line(
                (
                    f'- The saved reply read {rr} suspect forms (the word list when it was written)'
                    if rr is not None
                    else '- The saved reply was written for an earlier word list (its size was not recorded)'
                )
                + (f' and gave {dropped_n} readings' if dropped_n else ' and gave no readings')
                + f'; {checked} are listed now. '
                + (
                    f'Its readings were not used: {ow_stale_why}. '
                    if dropped_n
                    else f'{ow_stale_why[:1].upper()}{ow_stale_why[1:]}. '
                )
                + f"None of today's {checked} forms counts as read by the AI: a person checks them against the scan, or a new AI request reads them.",
                entry=False,
            )
        )
    else:
        ow_refused = (
            ocrwords_.refused(val.get('dropped'), digest.get('ocr_words')) or {}
        )  # #227: a reading given, not used
        ref_, many_ = len(ow_refused), sum(why == ocrwords_.REFUSED[ocrwords_.TOO_MANY] for why in ow_refused.values())
        no_ = max(0, checked - len(ow_forms if ow_ai is None else ow_ai) - ref_)
        L.append(
            line(
                f'- {checked} suspect forms were checked by the AI. {no_} {"was" if no_ == 1 else "were"} given no different reading ({ocrwords_.LEFT_OUT}) and left as the OCR read {"it" if no_ == 1 else "them"}.'
                + (
                    f' {ref_ - many_} {"was" if ref_ - many_ == 1 else "were"} given a reading that was not used, because it did not fit the OCR text.'
                    if ref_ > many_
                    else ''
                )
                + (
                    f' {many_} {"was" if many_ == 1 else "were"} given one reading that was not used, because there are too many places to read one by one (below).'
                    if many_
                    else ''
                ),
                entry=False,
            )
        )
        ow_none = [
            w_ for w_ in digest.get('ocr_words') or [] if w_['text'] not in {x['text'] for x in ow_forms}
        ]  # #224: the ones a person looks at first
        if ow_none:
            top_ = sorted(ow_none, key=lambda w_: -(w_.get('count') or 0))[:10]
            L.append(
                line(
                    f'- {len(ow_none)} form{" has" if len(ow_none) == 1 else "s have"} no reading'
                    + (', the most frequent first: ' if len(ow_none) > 1 else ': ')
                    + '; '.join(
                        f'"{w_["text"]}" ({w_["count"]} place{"" if w_["count"] == 1 else "s"}{", first" if w_["count"] > len(w_.get("pages") or []) else ""}: {pgs(w_.get("pages") or [])})'
                        if w_.get('count')
                        else f'"{w_["text"]}"'
                        for w_ in top_
                    )
                    + (f'; and {len(ow_none) - len(top_)} more' if len(ow_none) > len(top_) else '')
                    + '. A person can add a reading on the review page.',
                    pages=sorted({p for w_ in top_ for p in w_.get('pages') or []}),
                    entry=False,
                )
            )
    form_says = {x['text']: x['reads'] for x in ow_forms}
    for x in ow.get('by_place') or []:  # one place of a form; one that was corrected as its form is only counted, above
        if said := okinaplaces.place_line(x, form_says.get(x['text']), ocrwords_.PLACE_SAYS):
            L.append(line(f'- {pg(x["page"])}: {said}', pages=[x['page']], entry=False))
    one_each = {w_['text']: w_.get('pages') or [] for w_ in digest.get('ocr_words') or []}
    for x in digest.get('ocr_forms_one_reading') or []:
        says_ = (
            'has one reading for the whole book'
            if x['text'] in form_says
            else 'keeps its OCR spelling, because it has too many places to read one by one'
        )
        L.append(
            line(
                f'- "{x["text"]}" ({x["count"]} places) {says_}. The scan may print it with an ʻokina in one place and without in another. '
                f'A person compares its places with the scan, first on {pgs(one_each.get(x["text"]) or [])}.',
                pages=one_each.get(x['text']) or [],
                entry=False,
            )
        )
    own_ = ow_run.get('places') or {}
    if (
        own_.get('listed')
        and not own_.get('sent')
        and not own_.get('in_additional_requests')
        and not run.get('response_from')
    ):
        L.append(
            line(
                f'- {own_["listed"]} places of words with "awaii" were to be read one by one, but their crops did not fit into the request. '
                'Each keeps its OCR spelling until a person reads it.',
                entry=False,
            )
        )
    for x in ow_short:  # #224: each shortfall by name, with the pages left
        done, tot = ocrwords_.placed(x, ow)
        ps = x.get('not_placed_pages') or []
        L.append(
            line(
                f'- **"{x["text"]}" was corrected in {done} of {tot} places.** A person checks {pgs(ps)}.',
                pages=ps,
                entry=False,
            )
        )
    if ow_missing:
        L.append(
            line(
                f"- **{len(ow_missing)} forms with a reading were not found in the page text** (drawn in a way the pipeline can't follow): "
                + ', '.join(x['text'] for x in ow_missing)
                + '. A person checks these.',
                entry=False,
            )
        )
    hid = [x for x in ow_forms if x.get('hidden')]
    if hid:
        L.append(
            line(
                '- On running heads and other text hidden from screen readers, left as they are: '
                + ', '.join(f'{x["text"]} ({x["hidden"]} place{"" if x["hidden"] == 1 else "s"})' for x in hid)
                + '.',
                entry=False,
            )
        )
    kept = [x for x in ow_forms if x.get('note')]
    if kept:
        L.append(
            line(
                "- The AI's reading left out the note number on these words; the OCR's number was kept: "
                + ', '.join(f'{x["text"]} → {x["note"]}' for x in kept)
                + '.',
                entry=False,
            )
        )
    says = {x['text']: x.get('note') or x.get('reads') for x in ow_forms}
    for g in ow.get('run_together') or []:
        pair = (
            [says.get(g['form'], g['form']), g['word']]
            if g['text'].startswith(g['form'])
            else [g['word'], says.get(g['form'], g['form'])]
        )  # a log from before 161r may hold the form first
        L.append(
            line(
                f'- {pg(g["page"])}: the OCR ran two words together, "{g["text"]}". They now read "{" ".join(pair)}". A person checks this against the scan.',
                pages=[g['page']],
                entry=False,
            )
        )
    left = {}  # 161r: one line per word, since a real word ("aniitman") looks the same as two run together
    for g in ow.get('run_together_left') or []:
        left.setdefault((g['text'], g['form'], g['word']), []).append(g['page'])
    for (t_, f_, w_), ps in left.items():
        L.append(
            line(
                f'- "{t_}" ({len(ps)} place{"" if len(ps) == 1 else "s"}: {pgs(ps)}) holds the misread form "{f_}" beside "{w_}". It may be one word, or two that the OCR ran together, '
                'so it was left as it is. A person checks it against the scan.',
                pages=sorted(set(ps)),
                entry=False,
            )
        )
    unread = (ow_run.get('not_sent') or 0) + (digest.get('ocr_words_not_sent') or 0)
    if unread:
        L.append(
            line(
                f"- **{unread} suspect forms were not read by the AI** (over the image limit, or past the audit's cap). A person checks them against the scan.",
                entry=False,
            )
        )
    L.append('')
more_words = (
    lambda x: f', and {x["changed"] - 6} more'
    if (x.get('changed') or 0) > 6 and len(x.get('changes') or []) > 6
    else ''
)  # #227: an example list says what it leaves out
if prd:
    n += 1
    L += [
        f'### {n}. Pages read by the AI ({len(prd)} pages, {sum(x.get("changed") or 0 for x in prd)} words)',
        '',
        'Tesseract has no Hawaiian model, so the OCR of these pages lost the ʻokina and kahakō. The AI transcribed each page image exactly as printed, '
        + (
            'and each OCR word was rewritten to its reading at its own place: na and nā are each right where the page prints them. '
            'The page image is unchanged; screen readers, copying and search now give the printed spelling. '
            + spans_note(prd)
            if sum(x.get('rewritten') or 0 for x in prd)
            else 'and each OCR word was given its reading at its own place (ActualText): na and nā are each right where the page prints them. '
            'The OCR text underneath and the page are unchanged. '
        )
        + 'Readings too different from the OCR word to be a misreading of it, and words '
        'the OCR split or joined, were left as the OCR read them. **AI text is a draft: a person who reads Hawaiian checks each page against the scan.**',
        '',
        *(
            [
                f"{len(pr_pass)} page{'s were' if len(pr_pass) != 1 else ' was'} read for a passage in Hawaiian. Only the passage's words were changed: "
                + '; '.join(
                    f'{pg(x["page"])}'
                    + (f' ({x["outside_kept"]} other words left as the OCR read them)' if x.get('outside_kept') else '')
                    + (
                        ' (the passage was not found again, so nothing was changed)'
                        if x.get('passages_refused') and not x.get('changed')
                        else ''
                    )
                    for x in pr_pass
                )
                + '.',
                '',
            ]
            if pr_pass
            else []
        ),
        '| Page | Words changed | Left as OCR read them | Examples (OCR → reading) |',
        '|---|---:|---:|---|',
    ]
    L += [
        f'| {pg(x["page"])} | {x.get("changed", 0)} | {(x.get("too_different") or 0) + (x.get("unpaired") or 0)} | '
        + ', '.join(f'{a} → {b}' for a, b in (x.get('changes') or [])[:6])
        + more_words(x)
        + ' |'
        for x in prd
    ]
    L.append('')
if prd_cjk:  # #119: the lines the AI read on CJK pages, and the drafts left for a person
    n += 1
    L += [
        f'### {n}. CJK pages read by the AI ({len(cjk_applied)} pages, {sum(x.get("changed") or 0 for x in cjk_applied)} OCR words)',
        '',
        'Tesseract misreads and drops Chinese, Japanese and Korean characters, most of all in vertical text, Hanja and small print. The AI '
        "transcribed each page image exactly as printed; its lines were matched to the OCR's lines in order, and each matched line's reading "
        "was written into the line's OCR words at their own place. The page image is unchanged; screen readers, copying and search now give "
        'the printed text. '
        + spans_note(cjk_applied)
        + "Lines the reading did not match keep the OCR's text. A page whose lines mostly did not match (a map, a newspaper, "
        'lines the OCR missed) is left as it was: its reading is a draft for a person. **AI text is a draft: a person who reads the language '
        'checks each page against the scan.**',
        '',
    ]
    counted = any('unplaced' in x for x in prd_cjk)  # #227

    def not_placed(x):
        if 'unplaced' not in x:
            return 'not counted'
        cut = lambda t: excerpt(t).replace('|', '/').replace('](', '] (')
        return f'{x["unplaced"]} of {x["reading_chars"]}' + (
            ': '
            + ', '.join(cut(y['chars']) for y in x['unplaced_lines'][:6])
            + (' …' if len(x['unplaced_lines']) > 6 else '')
            if x.get('unplaced_lines') and not x.get('draft')
            else ''
        )

    if counted:
        L += [
            "\"Characters not in the page's text\" counts the Chinese, Japanese and Korean characters of the AI's reading that the finished page doesn't hold: "
            'a line the OCR has no line for, or characters that would have replaced something other than Chinese, Japanese or Korean. They are not attached.',
            '',
        ]
    L += [
        '| Page | Lines matched | OCR words changed | '
        + ("Characters not in the page's text | " if counted else '')
        + 'Examples (OCR → reading) |',
        '|---|---:|---:|' + ('---|' if counted else '') + '---|',
    ]
    L += [
        f'| {pg(x["page"])} | '
        + (
            f'{x.get("matched", 0)} of {x.get("lines", 0)}'
            + (
                ' (approved by a person, but not attached: OCR found no words on the page)'
                if x.get('not_attached')
                else ' (draft for a person: not attached)'
                if x.get('draft')
                else ' (draft approved by a reader on the OCR approval: attached as spoken text)'
                if x.get('checked_draft')
                else ''
            )
        )
        + f' | {x.get("changed", 0)} | '
        + (not_placed(x) + ' | ' if counted else '')
        + in_cell(', '.join(f'{excerpt(a)} → {excerpt(b)}' for a, b in (x.get('changes') or [])[:6]))
        + more_words(x)
        + ' |'
        for x in prd_cjk
    ]
    L.append('')
    from review import ocr as RO

    gone = RO.cjk_removed(
        {'apply': {'page_readings': prd_cjk}, 'workorder': {'page_readings': wo.get('page_readings') or []}}
    )  # #227: the same list as the review page's
    across, n_across = gone, cjkocr.across_counts(gone)
    gone = [r for r in gone if r['words']]
    cell = lambda t: excerpt(t).replace('|', '/').replace('](', '] (')
    if gone:
        look = [(r, [w for w in r['words'] if w['name']]) for r in gone]
        look = [(r, ws) for r, ws in look if ws]
        n_look = sum(len(ws) for _, ws in look)
        total = sum(r['total'] for r in gone)
        lost = total - sum(len(r['words']) for r in gone)
        L += [
            f"**OCR words no longer read: {total}.** The AI's readings stand in their place. "
            + (
                f'{n_look} of them may be printed (a name, a number or a sign the AI left out): compare these with the page first. '
                if n_look
                else 'None of them looks like a printed name, number or sign. '
            )
            + 'Every word is listed page by page in the "OCR Words No Longer Read" part of the review page\'s "OCR Text" section.'
            + (
                f' {lost} of them are not in the list: this result was made before the full list was kept.'
                if lost
                else ''
            ),
            '',
        ]
        if look:
            why = {
                'replaced': 'replaced',
                'blanked': 'taken out',
                'furigana': 'reading aid above a line',
                'draft': 'under an approved reading of the whole page',
            }
            L += (
                ['| Page | OCR words that may be printed (read instead) |', '|---|---|']
                + [
                    f'| {pg(r["page"])} | '
                    + ', '.join(
                        f'{cell(w["word"])} ({cell(w["by"]) if w["by"] and w["why"] != "draft" else why.get(w["why"], w["why"])})'
                        for w in ws[:20]
                    )
                    + (f', and {len(ws) - 20} more' if len(ws) > 20 else '')
                    + ' |'
                    for r, ws in look
                ]
                + ['']
            )
    if n_across:  # #227: OCR lines that run across columns, the least alike parts named here
        look = [(r, [p for p in r.get('parts') or [] if p['first']]) for r in across]
        look = [(r, ps) for r, ps in look if ps]
        on = n_across['pages']
        L += [
            f"**OCR lines that run across columns: {n_across['all']} entr{'y' if n_across['all'] == 1 else 'ies'} to compare with the page.** On these pages the OCR read two separate texts as one line. Parts of lines matched to their own line of the AI's reading: {n_across['parts']}. "
            f"OCR words that stayed, because the AI's text for them could not be placed: {n_across['stayed']}. A similar line can be read in place of one the AI left out, the AI can have misread a character, and a word that stayed can hold stray characters or be read twice. "
            + (
                f'In {n_across["first"]} of the parts the OCR and the AI differ most: compare these with the page first. '
                if n_across['first']
                else ''
            )
            + 'The list shows where to look, not which character is wrong. '
            + f'Every one is listed for {", ".join(map(pg, on[:20]))}{f" and {len(on) - 20} more pages" if len(on) > 20 else ""} in the "Lines That Run Across Columns" part of the review page\'s "OCR Text" section.',
            '',
        ]
        if look:
            L += (
                ['| Page | Parts of lines to compare first (read instead) |', '|---|---|']
                + [
                    f'| {pg(r["page"])} | '
                    + ', '.join(f'{cell(p["ocr"])} ({cell(p["by"]) or "nothing"})' for p in ps[:20])
                    + (f', and {len(ps) - 20} more' if len(ps) > 20 else '')
                    + ' |'
                    for r, ps in look
                ]
                + ['']
            )
if ocx_on:  # #210: each page a person corrected, and what changed
    n += 1
    L += [
        f'### {n}. OCR text corrected by a person ({len(ocx_on)} page{"" if len(ocx_on) == 1 else "s"})',
        '',
        "A reviewer typed these pages' text as the scan prints it, beside the page image on the review page. "
        + (
            "The corrected words are written into the page's hidden OCR text, so screen readers, copying and search give the person's words. "
            if any(x.get('rewritten') for x in ocx_on)
            else ''
        )
        + spans_note(ocx_on)
        + (
            'On '
            + pgs([x['page'] for x in ocx_on if x.get('ai_kept')])
            + " the AI's readings stay on the words the reviewer left as they were. "
            if any(x.get('ai_kept') for x in ocx_on)
            else ''
        )
        + 'The page image and the tags are unchanged.',
        '',
        '| Page | Corrected by | OCR text pieces changed | Examples (OCR → corrected) |',
        '|---|---|---:|---|',
    ]
    cellx = (
        lambda t: excerpt(t).replace('|', '/').replace('](', '] (')
    )  # OCR text and typed words: '|' would end the cell, '](' make a link
    L += [
        f'| {pg(x["page"])} | {x.get("reviewer")} on {DT.day(x.get("date"))} | {x.get("changed", 0)} | '
        + ', '.join(f'{cellx(a)} → {cellx(b) if b else "(not read)"}' for a, b in (x.get('changes') or [])[:6])
        + more_words(x)
        + ' |'
        for x in ocx_on
    ]
    L.append('')
uc = digest.get('unowned_content', []) + digest.get('unowned_not_shown', [])
if uc:
    n += 1
    tot = digest.get('unowned_content_totals', {})
    L += [
        f'### {n}. Text a screen reader could not reach (before this run)',
        '',
        f'{len(uc)} page{"" if len(uc) == 1 else "s"} had text outside the tag tree: {orphan_runs(tot.get("orphan", 0))} '
        f'(marked, but no tag owns {"it" if tot.get("orphan") == 1 else "them"}) and '
        f'{tot.get("untagged", 0)} untagged run{"" if tot.get("untagged") == 1 else "s"}. Running heads and page numbers among them can be hidden as decoration; real content '
        f'must be added to the tag tree by a person. After this run: {nc(ver.get("untagged_chars"))} untagged characters, '
        f'{orphan_runs(t.get("content_mcids_not_in_tree"))} remain{"s" if t.get("content_mcids_not_in_tree") == 1 else ""}'
        + {
            'input': f': not met by {UWHO}; nothing was damaged.',
            'failed': f': failed ({UWHY}).',
            'not checked': f': not checked ({UWHY}).',
        }.get(UST, '.'),
        '',
        line(
            'Pages: ' + page_ranges([x['page'] if isinstance(x, dict) else int(x.split('|')[0]) for x in uc]),
            pages=[x['page'] if isinstance(x, dict) else int(x.split('|')[0]) for x in uc],
        ),
        '',
    ]
art = wo.get('artifacts', {})
if (
    art.get('elements') or art.get('text_rules') or art.get('untagged') or (log.get('page_numbers') or {}).get('added')
):  # #227: page numbers can be hidden without any rule
    n += 1
    L += [f'### {n}. Hidden from screen readers (artifacts)', '']
    if art.get('elements'):
        art_labels = ', '.join(
            sorted({chr(34) + str(e.get('label') or '(no label given)') + chr(34) for e in art['elements']})
        )  # the AI's own labels, quoted
        L.append(
            f'- {len(art["elements"])} decorative elements ({art_labels}) on '
            + pgs([figs.get(e['obj'], {}).get('page') for e in art['elements']])
        )
        if by_pipeline := [e for e in art['elements'] if e.get(blankpics.FOUND_BY) == blankpics.PIPELINE]:
            L.append(
                f'- {len(by_pipeline)} of them the AI did not name. The pipeline found every pixel of these pictures white: '
                + pgs([figs.get(e['obj'], {}).get('page') for e in by_pipeline])
            )
    br_ = {b['rule']: b for b in log.get('band_rules') or []}  # 70c A-report: what each top or bottom band rule did
    for i_, r in enumerate(art.get('text_rules', []), 1):
        L.append(
            f'- Rule {i_}, "{r.get("label") or "(no label given)"}": '
            + (
                f'text matching `{r["regex"]}`'
                if r.get('regex')
                else f'every {"orphan " if r.get("orphans") else ""}run in the {r.get("band") or "any"} band'
            )
            + f' on {pgr(*r["pages"]) if len(r["pages"]) == 2 else pgs(r["pages"])}'
            + (f' ({r["band"]} band)' if r.get('band') in ('top', 'bottom') else '')
        )
        for x in log.get('rules_kept') or [] if r.get('band') not in ('top', 'bottom') else []:  # 249r: it did match
            if x['rule'] == i_:
                L.append(
                    f'  - Hid nothing: screen readers read its only lines, on {page_ranges(x["pages"])}, because {"the work order makes them headings" if x.get("made") else "a person chose that"}.'
                )
        if r.get('band') not in ('top', 'bottom'):
            dp_ = sorted({x['page'] for x in log.get('drawing_lines') or [] if x['rule'] == i_})
            if dp_:
                L.append(
                    f'  - Screen readers read its lines on {page_ranges(dp_)}, because the same drawing puts them on another page, where they are read too (not counted).'
                )
            continue
        b_ = br_.get(i_)
        if b_ is None:
            L.append("  - Asked; the result isn't recorded in this older run.")
            continue
        hid_, alr_ = [int(p) for p in b_['hidden']], [int(p) for p in b_['already']]
        if hid_:
            L.append(
                f'  - Hid {sum(b_["hidden"].values())} line{"" if sum(b_["hidden"].values()) == 1 else "s"} on {page_ranges(hid_)}.'
            )
        cl_ = [x for x in log.get('band_lines_closed') or [] if i_ in x['rules']]  # 70c A-executor
        if cl_:
            L.append(
                f'  - Of these, {len(cl_)} line{"" if len(cl_) == 1 else "s"} on {page_ranges(sorted({x["page"] for x in cl_}))} '
                f'{"was" if len(cl_) == 1 else "were"} hidden whole: the tag that held only that line was removed from the tag tree.'
            )
        rl_ = [
            x for x in log.get('band_lines_released') or [] if i_ in x['rules']
        ]  # 147b: the tag stays, so never "hidden whole"
        if rl_:
            L.append(
                f'  - Of these, {len(rl_)} line{"" if len(rl_) == 1 else "s"} on {page_ranges(sorted({x["page"] for x in rl_}))} '
                f'{"was" if len(rl_) == 1 else "were"} taken out of a tag shared with other text. Only the line left the tag; '
                'a tag left with no text was removed.'
            )
        rg_ = [x for x in rl_ if x.get('heading_removed')]  # 154r F4: no heading is left to check
        if rg_:
            L.append(
                f'  - {len(rg_)} of the lines taken out of a shared tag {"was" if len(rg_) == 1 else "were"} in a heading that held only '
                'running heads or page numbers, so the heading was removed too (not counted): '
                + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in rg_)
                + '.'
            )
        rh_ = [
            x for x in rl_ if x.get('heading') and not x.get('heading_removed')
        ]  # 149r: each one named, none cut off
        if rh_:
            L.append(
                f'  - {len(rh_)} of the lines taken out of a shared tag {"was" if len(rh_) == 1 else "were"} part of a heading '
                '(not counted; check on the page that the heading kept all its words): '
                + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in rh_)
                + '.'
            )
        if alr_:
            L.append(f'  - Already hidden before this run on {page_ranges(alr_)} (not counted).')
        for st_, say_, also_ in (
            ('hidden', 'Hid its part of', ''),
            ('withdrawn', 'Kept its part of', ' visible, with the whole line,'),
        ):
            pt_ = [x for x in b_.get('part') or [] if x['state'] == st_]
            if not pt_:
                continue
            ors_ = sorted({r_ for x in pt_ for r_ in x['rules']})
            L.append(
                f'  - {say_} {len(pt_)} line{"" if len(pt_) == 1 else "s"}{also_} on {page_ranges(sorted({x["page"] for x in pt_}))}; '
                f'the rest of {"the line" if len(pt_) == 1 else "each line"} stays visible under {"rule" if len(ors_) == 1 else "rules"} '
                + ', '.join(str(r_) for r_ in ors_)
                + ', which matched it and could not hide it (counted there).'
            )
        if b_['left']:
            L.append(
                f'  - Left visible ({len(b_["left"])} line{"" if len(b_["left"]) == 1 else "s"}, counted under "{G0.LEFT_NAME}"): '
                + '; '.join(f'{pg(x["page"])} "{x["text"]}": {x["why"]}' for x in b_['left'][:12])
                + ('; …' if len(b_['left']) > 12 else '')
                + '.'
            )
        zn_ = b_.get('zone') or []  # 137b: hidden only as the page's first (last) line in the wider area
        if zn_:
            L.append(
                f"  - Of the lines hidden, {len(zn_)} {'was' if len(zn_) == 1 else 'were'} reached only as the page's "
                f'{"first" if b_["band"] == "top" else "last"} line, set {"lower" if b_["band"] == "top" else "higher"} than the '
                f'usual {"top" if b_["band"] == "top" else "bottom"} band (not counted; check them on the page): '
                + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in zn_[:12])
                + ('; …' if len(zn_) > 12 else '')
                + '.'
            )
        md_ = [
            x for x in b_.get('titles') or [] if x.get('made')
        ]  # #227 (320): two decisions about one line: the heading keeps its text
        if md_:
            L.append(
                f'  - {len(md_)} line{" was" if len(md_) == 1 else "s were"} not hidden, because the work order makes {"it a heading" if len(md_) == 1 else "them headings"} '
                '(not counted): ' + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in md_) + '.'
            )
        ti_ = [
            x for x in b_.get('titles') or [] if not x.get('made')
        ]  # #227: far larger type than the rule's other lines and the text
        if ti_:
            L.append(
                f'  - {len(ti_)} line{"" if len(ti_) == 1 else "s"} kept visible: set in much larger type than the running heads and the text, so '
                + (
                    "it is probably the section's title and should stay"
                    if len(ti_) == 1
                    else 'they are probably section titles and should stay'
                )
                + ' (not counted): '
                + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in ti_[:12])
                + ('; …' if len(ti_) > 12 else '')
                + '.'
            )
        for t_ in (
            None,
            'unclear',
            'likely',
        ):  # #227: the same words on pages the rule leaves out; a section's own title is said to be one
            ou_ = [x for x in b_.get('outside') or [] if x.get('title') == t_]
            if ou_:
                L.append(
                    f"  - {len(ou_)} line{'' if len(ou_) == 1 else 's'} outside the rule's pages with the same words, still read "
                    + {
                        None: f'(counted under "{G0.LEFT_NAME}"): ',
                        'unclear': f'and may be the section\'s title (counted under "{G0.LEFT_NAME}"; check on the page): ',
                        'likely': "and probably the section's title, so it should stay (not counted): "
                        if len(ou_) == 1
                        else 'and probably section titles, so they should stay (not counted): ',
                    }[t_]
                    + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in ou_[:12])
                    + ('; …' if len(ou_) > 12 else '')
                    + '.'
                )
        if b_.get('still_read'):  # 124b: lines it names that are still read, with why (137b: the same area as verify's)
            L.append(
                f'  - Still read near the {"top" if b_["band"] == "top" else "bottom"} of the page, although the rule names them '
                f'({len(b_["still_read"])} line{"" if len(b_["still_read"]) == 1 else "s"}, counted under "{G0.LEFT_NAME}"): '
                + '; '.join(
                    f'{pg(x["page"])} "{x["text"]}"' + (f': {x["why"]}' if x.get('why') else '')
                    for x in b_['still_read'][:12]
                )
                + ('; …' if len(b_['still_read']) > 12 else '')
                + '.'
            )
        dr_ = [
            x for x in b_.get('kept') or [] if x['by'] == 'drawing'
        ]  # #227 (296r): read here too, because its drawing is kept on another page
        if dr_:
            L.append(
                f'  - Screen readers read {len(dr_)} line{"" if len(dr_) == 1 else "s"} on {page_ranges(sorted({x["page"] for x in dr_}))}, because the same drawing puts '
                + (
                    'it on another page, where it is read too'
                    if len(dr_) == 1
                    else 'them on another page, where they are read too'
                )
                + ' (not counted).'
            )
        kp_ = [x for x in b_.get('kept') or [] if x['by'] != 'drawing']  # 287: named again below, each with its page
        if kp_:
            by_ = {x['by'] for x in kp_}
            many_ = len(kp_) > 1
            on_ = f'on {page_ranges(sorted({x["page"] for x in kp_}))}'
            L.append(
                '  - '
                + (
                    f'Hid nothing: screen readers read its only line{"s" if many_ else ""}, {on_},'
                    if not (hid_ or alr_ or b_.get('part') or dr_)
                    else f'Screen readers read {len(kp_)} line{"s" if many_ else ""} {on_},'
                )
                + ' because '
                + {
                    ('person',): 'a person chose that',
                    ('label',): 'they are labels of chapters or parts'
                    if many_
                    else 'it is the label of a chapter or part',
                }.get(tuple(by_), 'a person chose that or they are labels of chapters or parts')
                + ' (listed below).'
            )
        if not (hid_ or alr_ or b_['left'] or b_.get('part') or ti_ or md_ or kp_ or dr_):
            L.append(
                '  - Matched nothing in its band'
                + (
                    f'; other text stands visible in its band on {page_ranges(b_["visible_in_band"])} (counted under "{G0.LEFT_NAME}").'
                    if b_['visible_in_band']
                    else '; no text stands visible there (not counted).'
                )
            )
        elif b_['nothing'] and len(b_['nothing']) < len(pages_named(b_['pages'])):
            L.append(f'  - Matched nothing on {page_ranges(b_["nothing"])} (not counted).')
    od_ = log.get('hidden_odd') or []
    lk_ = [x for x in log.get('lines_kept') or [] if x.get('found')]  # 287: every line named, none cut off
    as_ = lambda x: 'a heading' if x.get('as') == 'heading' else 'text'
    for on_, say_ in (
        (
            False,
            f'Hidden lines that look like neither a running head nor a page number (counted under "{G0.LEFT_NAME}"). Compare each line with the page. If it belongs to the text, select "Let screen readers read this line" beside it in "Review again". If it doesn\'t, select "Let screen readers skip this line", and it is no longer listed',
        ),
        (
            True,
            'Labels of chapters or parts that a hiding rule names. The pipeline did not hide them. If one is a running head, select "Let screen readers skip this line" beside it in "Review again"',
        ),
    ):
        xs_ = [x for x in od_ if bool(x.get('kept')) == on_]
        if xs_:
            L += [f'- {say_} ({len(xs_)}):'] + [
                xl(
                    lambda X: f'  - {pg(x["page"])} "{X(x["text"])}"'
                    + (f', hidden in part: "{X(x["part"])}"' if x.get('part') else '')
                    + (' (not tagged)' if x.get('untagged') else ''),
                    pages=[x['page']],
                )
                for x in xs_
            ]
    for on_, say_ in (
        ('keep', 'Lines that a hiding rule names, and that a person chose to let screen readers read'),
        ('hide', 'Lines that a person chose to hide'),
    ):
        xs_ = [x for x in lk_ if x['choice'] == on_]
        if xs_:
            L += [f'- {say_} ({len(xs_)}):'] + [
                xl(
                    lambda X: f'  - {pg(x["page"])} "{X(x["text"])}"'
                    + (
                        f', read as {as_(x)}'
                        if on_ == 'keep'
                        else ', but screen readers read it: no hiding rule names it any more'
                        if x.get('read')
                        else ''
                    )
                    + f' ({x["by"]}, {x["on"]})',
                    pages=[x['page']],
                )
                for x in xs_
            ]
    L += [
        f'- {t_}' for t_ in morenumbers.report(log.get('page_numbers') or {}, pg, page_ranges)
    ]  # 288: each with its page
    ha_ = [
        x for x in log.get('heads_added') or [] if not x.get('read')
    ]  # #227: hidden after the review, so every line is named, none cut off
    if ha_:
        L.append(
            f'- Running heads on pages no rule covers: {len(ha_)} more line{" was" if len(ha_) == 1 else "s were"} hidden by the pipeline. '
            "The work order doesn't ask for this, so the review page didn't show it. Each line requires a look on its page:"
        )
    for why_, say_ in (
        ('number', "Same words and height as a running head that a rule hides, with the page's own number"),
        (
            'before',
            'Same words, size and height as a running head hidden on a page shortly before, without a page number',
        ),
        (
            'repeats',
            'No rule in the work order names these words. They stand at the height and size of the hidden running heads and repeat on a page nearby',
        ),
    ):
        xs_ = [x for x in ha_ if x['why'] == why_]
        if xs_:
            L.append(f'  - {say_} ({len(xs_)}): ' + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in xs_) + '.')
    hh_ = [x for x in ha_ if x.get('heading')]
    if hh_:
        L.append(
            f'  - {len(hh_)} of these lines {"was" if len(hh_) == 1 else "were"} part of a heading (check on the page that the heading kept all its words): '
            + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in hh_)
            + '.'
        )
    hr_ = [x for x in log.get('heads_added') or [] if x.get('read')]
    if hr_:
        L.append(
            f'- Running heads on pages no rule covers, still read because hiding {"it" if len(hr_) == 1 else "them"} could touch other text ({len(hr_)}): '
            + '; '.join(f'{pg(x["page"])} "{x["text"]}"' for x in hr_)
            + '.'
        )
    for r in art.get('untagged', []):
        L.append(
            f'- "{r.get("label") or "(no label given)"}": untagged text '
            + (f'matching `{r["regex"]}`' if r.get('regex') else 'inside Figures')
            + f' on {pgr(r["pages"][0], r["pages"][1])}'
        )
    L.append('')
moves = []
from lib import readorder as RO_

mlist = RO_.moves(wo)  # the moves as applied, in order; where apply.py put each (None: refused)
sms = log.get('section_moves') or ([log['section_move']] if log.get('section_move') else [])
pvs = [next((it.get('context') or {} for it in (ri or {}).get('items') or [] if it.get('id') == 'move_section'), {})]
if ri and mlist:  # the moves as reviewed (changed, or added): the same previews, in order, with the reviewed text rules
    from review import core as RC

    es_ = (ri.get('reading_order') or {}).get('entries')
    pvs = [
        p or q
        for p, q in zip(
            RC.chain_previews(es_, [(m.get('pages'), m.get('before_page')) for m in mlist], RC.removed_ids(es_, wo)),
            pvs + [{}] * len(mlist),
        )
    ]
for k, m in enumerate(mlist):
    sm, pv = sms[k] if k < len(sms) else None, pvs[k] if k < len(pvs) else {}
    tag = f'Move {k + 1}: ' if len(mlist) > 1 else ''
    if sm:
        moves.append(
            f'{tag}Section on {pgr(*sm["pages"])} moved to read '
            + move_words(sm)
            + f', inside the {sm["host"]} on {pgr(*sm["host_pages"])}'
        )
        if pv.get('moved_pages') and (pv['moved_pages'] != sm['pages'] or pv.get('host_pages') != sm['host_pages']):
            moves.append(
                f"{tag}The pipeline matched differently from the review page's preview, which moved {pgr(*pv['moved_pages'])} into the "
                f'{pv.get("host")} on {pgr(*pv["host_pages"])}: earlier steps changed the tag tree. Listen through both places'
            )
    elif pv.get('candidates') == 1 and pv.get('host_found'):
        moves.append(
            f"{tag}The section move was not made, though the review page's preview expected it to work: earlier steps changed the tag tree "
            '(the reason is under "Decisions Not Applied")'
        )
if log.get('figure_order_off'):
    by_ = 'in review' if rv and (wo_ai or {}).get('fix_figure_order') is not False else 'by the AI'
    if fs_ := LF_.stays(wo):
        by_ = keptscans.signed(
            '', fs_[0].get('by'), fs_[0].get('session')
        ).strip()  # #227: every figure left by a person, who is named
    moves.append(
        f'Figures were not moved back to their page: the figure-order step was turned off for this book ({by_}). Figures read pages away from their page stay there'
    )
if (log.get('applied') or {}).get('order: figure moved to its page') and not log.get('figure_moves'):
    moves.append(f'{log["applied"]["order: figure moved to its page"]} figure(s) moved to read on their printed page')
if wo.get('move_to_document_start'):
    moves.append('Cover figure moved to the start of the document')
for fm in by_page(log.get('figure_moves') or []):
    moves.append(
        f'{"Table" if fm.get("table") else "Caption or note of the figure" if fm.get("alone") else "Figure"} on {pg(fm["page"])} moved to read with its page (it read after {pg(fm["was_after_page"])}; now {"first" if fm.get("first") else "after " + pg(fm["now_after_page"])})'
        + (
            '. No place between two whole paragraphs was found near its page: check the words before and after it'
            if fm.get('as_before')
            else ''
        )
    )
for fm in by_page(log.get('figures_kept') or []):
    moves.append(
        f'{fm.get("name") or "Figure or table"} on {pg(fm["page"])} was {keptscans.signed("left where it was", fm.get("by"), fm.get("session"))}: it is read after {pg(fm["after_page"])}'
    )
for fm in by_page(
    [x for x in log.get('figures_left') or [] if x.get('reviewed') or x['after_page'] - x['page'] > RO_.LATE_PAGES]
):  # reviewed: a move that the figure step didn't make because of the review
    moves.append(
        f'{fm.get("name") or "Figure or table"} on {pg(fm["page"])} was left where it is read, after {pg(fm["after_page"])}: {keptscans.signed(fm["why"], fm.get("by"), fm.get("session")) if fm.get("refused") else fm["why"]}'
    )
_mv = by_page(log.get('text_moves') or [])  # #227 (row 14): text read far after its page, which a person gave a place
if _mv:
    bad_ = {(x['page'], x['text']): x['why'] for x in (ver.get('text_moves') or {}).get('problems') or []}
    n += 1
    L += [
        f'### {n}. Text moved by a person ({len(_mv):,})',
        '',
        'Each of these texts was read far from the page it is printed on. A person chose where it is read instead. The words and the look of the page are the same. '
        'Listen through each place with a screen reader.',
        '',
    ]

    def mv_(m, X):
        to = m['next_to']
        said = (
            f'It is now read {m["side"]} '
            + (f'"{X(to["text"])}"' if to.get('text') else 'the figure or table')
            + (f' on {pg(to["page"])}' if to.get('page') != m['page'] else '')
        )
        if m.get('between'):
            said += f', with {latetext_.between_words(m["between"])} read in between'
        return (
            f'- "{X(m["text"])}" on {pg(m["page"])} was read '
            + (f'after {pg(m["was_after_page"])}' if m.get('was_after_page') else 'first')
            + f'. {said}'
            + ('' if said.endswith(('."', '?"', '!"')) else '.')
            + f' {keptscans.signed("Moved", m.get("by"), m.get("session"))}'
            + (f' on {DT.day(m["on"])}' if m.get('on') else '')
            + '.'
            + (f' **Check this place:** {bad_[(m["page"], m["text"])]}.' if (m['page'], m['text']) in bad_ else '')
        )

    L += [xl(lambda X: mv_(m, X), pages=[m['page']]) for m in _mv] + ['']
_back = log.get(restoreline.LOG) or []  # #227: lines that intake left hidden


_back_bad = {
    (x['page'], x['text']): x['why'] for x in (ver.get('restored_lines') or {}).get('problems') or []
}  # what verify.py found about them


def _back_line(row, X):
    page = f'{pg(row["page"])} ' if isinstance(row.get('page'), int) else ''
    day = f' on {DT.day(row["on"])}' if row.get('on') else ''
    by = f' (chosen by {row["reviewer"]}{day})' if row.get('reviewer') else ''
    check = _back_bad.get((row.get('page'), row.get('text')))
    return f'- {page}"{X(str(row.get("text") or "a line with no text"))}"{restoreline.outcome(row)}{by}.' + (
        f' **Check this line:** {check}.' if check else ''
    )


if _back:
    n += 1
    L += [
        f'### {n}. Hidden lines read aloud again ({sum(bool(r.get("done")) for r in _back):,} of {len(_back):,})',
        '',
        'The words and the look of each page are the same. Only what a screen reader reads changed.',
        '',
    ]
    for said_back, rows_back in restoreline.groups(_back):
        L += [f'{said_back} ({len(rows_back):,}):', '']
        L += [
            xl(lambda X, row=row: _back_line(row, X), pages=[row['page']] if isinstance(row.get('page'), int) else None)
            for row in rows_back
        ] + ['']
if moves:
    n += 1
    L += (
        [f'### {n}. Reading order changes', '', 'Listen through these spots with a screen reader.', '']
        + [f'- {m}' for m in moves]
        + ['']
    )
fx = fo.get('only_notdef') or []
ocr = log.get('ocr_fonts') or {}
if fx or fo.get('not_embedded') or fo.get('no_ToUnicode') or ocr.get('replaced') or ocr.get('left'):
    n += 1
    L += [f'### {n}. Fonts', '']
    for x in ocr.get('replaced') or []:
        L.append(
            f'- **{x["font"]}** (fixed by the pipeline): the invisible OCR layer of the scanned pages used a font whose program held only '
            f'`.notdef`. Its program was swapped for a blank one in which every character is a defined, empty glyph of the same width '
            f'({x["font_objects"]} font objects, {x["glyph_references"]} glyph references on {x["pages"]} pages). Same character codes, same '
            f'ToUnicode map, same widths, still invisible; a replay of {x["pages_replayed"]} pages showed none looking different and no text '
            'changed. The fix does not make the OCR text accurate: recognition errors stay, so spot-check the OCR text against the scan.'
        )
    for x in ocr.get('left') or []:
        L.append(
            f'- **{x["font"]}** (OCR layer, not changed'
            + (f', {x["font_objects"]} font objects' if x.get('font_objects', 1) > 1 else '')
            + f'): {x["why"]}.'
        )
    if fx or fo.get('not_embedded') or fo.get('no_ToUnicode'):
        L += ([''] if L[-1] else []) + [
            'The pipeline changes no other font: it never embeds one, replaces a visible one, or rewrites text. These need a person:',
            '',
        ]
    for x in fx:
        hidden = set(x.get('render_modes') or {}) == {'3'}
        L += [
            line(
                f'- **{x["font"]}**: its embedded font program holds only the `.notdef` glyph, so every one of its {x["glyph_references"]} '
                f'glyph references ({x["text_operators"]} text operators on {x["pages"]} pages, from {pgs(x["first_pages"])} …) '
                f'is an undefined character',
                pdfua(' (ISO 14289-1 7.21.8, PDF/UA)'),
                '. '
                + (
                    'It has a ToUnicode map, so the text is extracted and read aloud; adding or changing a map cannot define a glyph, '
                    'so no map was added. '
                    if x.get('has_ToUnicode')
                    else 'It has no ToUnicode map either. '
                )
                + (
                    'Its text is invisible (render mode 3): it is the hidden OCR layer laid over words recognized in a scanned image. '
                    if hidden
                    else ''
                )
                + 'A person must regenerate that text with a font that contains the glyphs (re-run OCR, or replace the font in Acrobat '
                'or another PDF tool), then re-check with PAC. Both change the file, so they are outside this pipeline.',
                pages=x['first_pages'],
            )
        ]
    if fo.get('not_embedded'):
        L.append(
            line(
                f'- **Not embedded** ({len(fo["not_embedded"])}): {", ".join(fo["not_embedded"])}. ',
                pdfua('PDF/UA requires embedded fonts (7.21.4.1); a', 'A'),
                ' person must embed them with a PDF tool (e.g. Acrobat Preflight) and check that no page changes.',
                key='fonts:not_embedded',
            )
        )
    if fo.get('no_ToUnicode'):
        L.append(
            line(
                f'- **No ToUnicode map** ({len(fo["no_ToUnicode"])}): {", ".join(fo["no_ToUnicode"])}. Text in these fonts may not be read correctly; '
                "a map can only be added where every character code's meaning is certain.",
                key='fonts:no_tounicode',
            )
        )
    L.append('')
if pl.get('artifacted') or pl.get('left'):
    n += 1
    L += [
        f'### {n}. Untagged paths (rules, borders, lines)',
        '',
        f'{pl.get("artifacted", 0)} paths drawn outside any tag were marked as decoration'
        + (f' ({pl["in_forms"]} of them inside shared form XObjects, each edited once)' if pl.get('in_forms') else '')
        + ': none of them carries text, an image or a link, and none touches untagged text or images.',
        '',
    ]
    if pl.get('underlines'):
        L += [
            'Strokes directly under text, marked as decoration. An underline can carry meaning (emphasis, a sound in a romanization); '
            'if it does here, that meaning must be given another way (e.g. ActualText or a note):',
            '',
        ]
        L += [f'- {pg(u["page"])}: {u["count"]}' for u in by_page(pl['underlines'])] + ['']
    if pl.get('left'):
        L += ['Left as they are:', '']
        L += [
            f'- {c} paths: {w}'
            + (f' ({pgs((pl.get("left_pages") or {}).get(w, []))})' if (pl.get('left_pages') or {}).get(w) else '')
            for w, c in pl['left'].items()
        ] + ['']
if uo.get('total'):
    n += 1
    L += [
        f'### {n}. Untagged content ({uo["total"]} object{"" if uo["total"] == 1 else "s"})',
        '',
        'Drawn content that is neither tagged nor marked as decoration (content reused on several pages counts once). Not changed by the pipeline; '
        'a person decides whether each is real content (tag it) or decoration (artifact it). Pages with the most:',
        '',
    ]
    L += [f'- {pg(p)}: ' + ', '.join(f'{v} {k}' for k, v in c.items()) for p, c in uo.get('top_pages') or []] + ['']
ad = log.get('adopted') or []
if ad:
    n += 1
    L += [
        f'### {n}. Orphan content added to the tag tree ({sum(a["paragraphs"] for a in ad)} paragraphs)',
        '',
        'Real content that was marked but in no tag. It is now read after the text it follows on the page. Where that place was not clear, it is read last on its page. '
        'Listen to these pages:',
        '',
    ]
    L += [
        xl(
            lambda X: f'- {pg(a["page"])} ("{a["label"]}"): {a["runs"]} runs → {a["paragraphs"]} paragraphs, starting "{X(a["first"])}"'
            + (
                ''
                if not a.get('unclear')
                else '; place not clear' + ('' if a['unclear'] == a['paragraphs'] else f' for {a["unclear"]} of them')
            )
        )
        for a in by_page(ad)
    ] + ['']
if ofp.get('artifacted') or ofp.get('left') or ofp.get('rejected') or ofp.get('already'):
    art = ofp.get('artifacted') or []
    n += 1
    L += [
        f'### {n}. Text outside the visible page area ({sum(a["chars"] for a in art)} characters marked as decoration)',
        '',
        "Text that lies entirely outside the page's visible area (CropBox) is seen by nobody on screen or in print but is read "
        'by a screen reader, so it is marked as decoration (artifact). No text or drawing was changed.',
        '',
    ]
    small = [a for a in art if len(a.get('lines') or []) <= 1]
    if small:
        ex = next((a['lines'][0] for a in small if a.get('lines')), '')
        L += [
            xl(
                lambda X: f'- {len(small)} pages with a short off-page line (a printer\'s slug or similar), e.g. "{X(ex)}": {pgs([a["page"] for a in small])}'
            )
        ]
    for a in by_page([a for a in art if len(a.get('lines') or []) > 1]):
        L += [
            f'- {pg(a["page"])}: {a["chars"]} characters, for example a cover spread cropped to the front cover. '
            "Whoever writes this page's alt text should know what the hidden part says:",
            '',
        ]
        L += [xl(lambda X: f'  > {X(x)}') for x in a['lines']] + ['']
    for a in by_page(ofp.get('already') or []):
        L += [
            f'- {pg(a["page"])}: {a["chars"]} characters outside the visible area were already marked as decoration (by the '
            'auto-tagger or the source file), for example a cover spread cropped to the front cover. Whoever writes this '
            "page's alt text should know what the hidden part says:",
            '',
        ]
        L += [xl(lambda X: f'  > {X(x)}') for x in a['lines']] + ['']
    for x in by_page(ofp.get('left') or []):
        L.append(xl(lambda X: f'- **Left as it is** on {pg(x["page"])}: {x["why"]}: "{X(x["text"])}"'))
    for x in by_page(ofp.get('rejected') or []):
        L.append(f'- **Page not changed** {pg(x["page"])}: {x["why"]}')
    L.append('')
atc = log.get('actual_text_checked') or {}
if atc.get('accepted_different') or atc.get('rejected'):
    n += 1
    L += [
        f'### {n}. Spoken text (ActualText) checked against the print ({len(atc.get("accepted_different") or [])} accepted with differences, '
        f'{len(atc.get("rejected") or [])} rejected)',
        '',
        'A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). '
        'Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.',
        '',
    ]

    def only_spacing(x: dict) -> bool:
        """The two texts look the same here, where a line break of the print shows as a space: only a space in the PDF's own text differs."""
        shown, spoken = (str(x.get(k) or '').split() for k in ('printed', 'spoken'))
        return shown == spoken and ''.join(str(x.get('raw') or x['printed']).split()) == ''.join(spoken)

    L += [
        xl(
            lambda X: f'- Accepted, {pg(x["page"])}: only the spacing changes in "{X(x["spoken"])}". {spokenwords_.placed_words(x)}.'
            if only_spacing(x)
            else f'- Accepted, {pg(x["page"])}: the text in the PDF reads "{X(x["printed"])}" → spoken "{x["spoken"]}". {spokenwords_.placed_words(x)}.'
        )
        for x in by_page(atc.get('accepted_different') or [])
    ]  # #180: where it went
    L += [
        xl(
            lambda X: f'- **Rejected**, {pg(x["page"])}: the text in the PDF reads "{X(x["printed"])}" → spoken "{x["spoken"]}"'
        )
        for x in by_page(atc.get('rejected') or [])
    ] + ['']
    _vs = ver.get('spoken_text') if isinstance(ver, dict) else None
    if _vs and not _vs.get('all_match'):  # #180: verify's reading of each item, and Spans under spoken text (must be 0)
        L += [
            f'**Check:** {_vs.get("reads_otherwise", 0)} of these read otherwise than their spoken text, {_vs.get("span_mismatches", 0)} placed '
            f'spoken texts do not match their words, and {_vs.get("under_spoken_text", 0)} language or spoken-text tags sit inside text with its own '
            'spoken text. A person checks these in the tags.',
            '',
        ]
if _marks := hyphenlines.scan_check(n + 1, ver, pg, told=bool(atc.get('accepted_different') or atc.get('rejected'))):
    n += 1
    L += _marks
arc = log.get('alt_refused_copied_text') or []
if arc:  # review 06 H2: a kept page scan's alt text that copied the page's text
    n += 1
    L += [
        f'### {n}. Alt text refused on page scans kept as pictures ({len(arc)})',
        '',
        'These whole-page scans were kept as figures because the image holds more than text (a plate, a map, a photo page). '
        "Their alt text transcribed the page's OCR text (half of it or more copied, or one copied run of 80 characters or more), "
        "or held Chinese, Japanese or Korean text the OCR text lacks, so it was not written (the AI must not write the book's "
        'text; sponsor rule 1). Each figure is left without alt text: a person writes it, or marks the figure as decoration '
        'when the image is only text.',
        '',
    ]
    L += [
        xl(lambda X: f'- **Refused**, {pg(x["page"])}, Figure {x["obj"]}: {x["why"]}; the alt text was "{X(x["alt"])}"')
        for x in by_page(arc)
    ] + ['']
AQ_DONE = [x for x in log.get('alt_quotes_page_text') or [] if x.get('decision')]


def most_copied(rows):
    return sorted(
        by_page(rows), key=lambda x: -(x.get('copied') or 0)
    )  # #227: the alt texts with the most copied characters first


def aq_done():
    """The lines on alt texts of kept page scans that a person kept, approved, changed or wrote and that repeat words of the page: a note (#227)."""
    fixed = {
        x['page'] for x in ocx_on + prd + cjk_applied
    }  # the copies are counted in the page's text as it was before these corrections

    def who(x):
        how, by, ses = x['decision'], x.get('by'), x.get('session')
        return (
            ("the AI's text, " if how in ('kept', 'changed') else '') + keptscans.signed(how, by, ses)
            if how != 'person'
            else 'written or changed by ' + (by or 'a person')
        )

    rows = most_copied(AQ_DONE)
    return (
        [
            'A person decided on '
            + ('this one' if len(rows) == 1 else 'these')
            + ', so nothing is left to check.'
            + (
                ' "Kept" means that the alt text copied too much of the page to be written by itself, and a person chose to keep it as it is.'
                if any(x['decision'] == 'kept' for x in rows)
                else ''
            ),
            '',
        ]
        + [
            xl(
                lambda X: f'- {pg(x["page"])}, Figure {x["obj"]}: {who(x)}; '
                + (x.get('repeats') or f'{x.get("share")} of it repeats words printed on the page')
                + (" (counted in the page's text before its corrections)" if x['page'] in fixed else '')
                + f'; the alt text is "{X(x["alt"])}"'
            )
            for x in rows
        ]
        + ['']
    )


if AQ_OPEN:  # 102c: written, but it quotes words the page prints
    n += 1
    L += [
        f"### {n}. AI alt text that quotes the page's printed text ({len(AQ_OPEN)}"
        + (f' to check, {len(AQ_DONE)} decided by a person)' if AQ_DONE else ')'),
        '',
        'These whole-page scans were kept as figures because the image holds more than text (a plate, a map, a photo page). '
        'Their alt text was written: it describes the picture and quotes words that the page prints, such as a '
        "caption, a name or a title. A screen reader may read those words twice, once in the alt text and once in the page's "
        'text. A person checks that the alt text describes the picture and does not copy lines of the page.'
        + (
            ' The alt text with the most copied words comes first.'
            if len(AQ_OPEN) > 1 and any(x.get('copied') for x in AQ_OPEN)
            else ''
        ),
        '',
    ]
    L += [
        xl(lambda X: f'- **Check**, {pg(x["page"])}, Figure {x["obj"]}: {x["why"]}; the alt text is "{X(x["alt"])}"')
        for x in most_copied(AQ_OPEN)
    ] + ['']
    if AQ_DONE:
        L += aq_done()
arg = log.get('artifact_refused_glyph_in_text') or []
if arg:  # #125: tiny glyph images inside running text refused as AI decoration
    n += 1
    L += [
        f'### {n}. Tiny glyph images inside running text refused as decoration ({len(arg)})',
        '',
        'These tiny images sit inline inside running text (for example a printed character, diacritic or symbol drawn as a bitmap). '
        'The AI marked them as decoration, which would drop characters from the text, so the pipeline left them as figures for a person '
        'to give spoken text (ActualText) in review, or to mark as decoration if an item is truly an ornament.',
        '',
    ]
    L += [
        f'- **Refused**, {pg(x["page"])}, Figure {x["obj"]}: AI label "{x.get("label") or "glyph"}"'
        for x in by_page(arg)
    ] + ['']
aru = log.get('artifact_refused_unreadable_page') or []
if aru:  # #227: page scans whose page has no usable text
    n += 1
    L += [
        f"### {n}. Page scans not hidden, because the page's text may not be usable ({len(aru)})",
        '',
        "The AI marked these whole-page pictures as decoration. A screen reader then has only the page's hidden text, which is missing, in no order "
        'or in pieces on these pages, so each picture was left as a figure. A person looks at the page, then describes the figure or marks it as decoration.',
        '',
    ]
    L += [f'- **Not hidden**, {pg(x["page"])}, Figure {x["obj"]}: {x["why"]}' for x in by_page(aru)] + ['']
if PN_LINES:  # 70c B-report: every page, by group (counted once, under "Deferred by the Pipeline")
    from lib import pagenums as _pagenums

    n += 1
    L += [
        f'### {n}. Possible page numbers still read as text ({len(PN_LINES)})',
        '',
        'These lines hold only a number and stand where page numbers usually stand, at the top or bottom of the page, but '
        'screen readers still read them as text. Not every one is a page number: a chapter number, a catalogue number or a '
        'table value can look the same. A person looks at each page and hides the ones that are page numbers. Nothing was '
        f'hidden because of this list. They are counted once for the book, under "{G0.LEFT_NAME}".',
        '',
    ]
    for g in _pagenums.GROUPS:
        xs = [x for x in PN_LINES if x['group'] == g]
        if not xs:
            continue
        L.append(f'- **{len(xs)} {_pagenums.WORDS[g]}**:')
        L += [
            f'  - {pg(x["page"])}: "{x["text"]}"'
            + (f' (page label "{x["label"]}")' if x.get('label') and g in ('mismatch', 'probable') else '')
            + (f', {x["edges"]}' if g == 'outside' else '')
            + (
                f'; the band rule{"" if len(x["rules"]) == 1 else "s"} {", ".join(str(r_) for r_ in x["rules"])} matched nothing on this page'
                if x.get('rules')
                else ''
            )
            for x in xs
        ]
    if PN_RULES:
        L.append(
            '- Also counted under a band rule that matched them but left them visible: '
            + '; '.join(f'rule {r_} on {page_ranges(ps_)}' for r_, ps_ in sorted(PN_RULES.items()))
            + '.'
        )
    L.append('')
if PN_CHAPTERS:
    n += 1
    L += [
        f'### {n}. Probably chapter numbers ({len(PN_CHAPTERS)})',
        '',
        'These lines hold only a number and stand where page numbers usually stand, but together they count up from chapter to '
        "chapter, several pages apart, so they are probably the chapters' own numbers. They are read aloud, as chapter numbers "
        'should be, and are not counted.',
        '',
    ]
    L += [
        f'- {pg(x["page"])}: "{x["text"]}"' + (f' (page label "{x["label"]}")' if x.get('label') else '')
        for x in PN_CHAPTERS
    ] + ['']
_close = structrows.close(
    ver.get('structure_rules'), (wo.get('artifacts') or {}).get('text_rules')
)  # listed, not counted
if _close:
    n += 1
    L += [
        f'### {n}. Repeated last lines that are probably text ({len(_close)})',
        '',
        'These lines end at least four pages with the same words, but they stand as close to the text as its other lines do, and '
        'not in one place. They are probably part of the text (for example the name that closes a letter), not running feet, so '
        'they are listed here and not counted.',
        '',
    ]
    L += [xl(lambda X: f'- {pg(x["page"])}: "{X(x["text"])}"') for x in by_page(_close)] + ['']
if _tl := log.get('toc_lists'):  # #227: no word moves, so nobody has to act on it
    n += 1
    L += [
        f'### {n}. Contents entries that were list items',
        '',
        line(
            f'On {pgs(_tl)}, the contents entries were tagged as items of a list. They are now tagged as a contents list, with the same words in the same order. '
            'These pages are named for information and are not counted.',
            pages=_tl,
        ),
        '',
    ]
_ct = (
    log.get('contents') or {}
)  # #227: a person can find the wrong ones (191r's C6): an item without a page number is a heading, or an entry read wrongly
if _ct.get('built') or _ct.get('refused'):
    n += 1
    L += [
        f'### {n}. Contents pages read from their printed lines ({len(_ct.get("built") or [])} built, {len(_ct.get("refused") or [])} left as they were)',
        '',
        'The contents tags on these pages were built from the printed lines, one entry for each title and its page number. The text and the '
        'page look the same. An item without a page number can be a heading, such as a part title, or a piece of the entry beside '
        "it, such as an author's name or a second line. Compare those items with the page. "
        + (
            'A line joined with the entry above it by a narrow margin can be a group title of its own. '
            if any(x.get('near') for x in _ct.get('built') or [])
            else ''
        )
        + 'This list is not counted. A page left as it was '
        f'that should have contents tags is counted once: under "{G0.LEFT_NAME}", or in the AI\'s own item when it names the page.',
        '',
    ]
    for x in by_page(_ct.get('built') or []):
        L.append(
            line(
                f'- {pg(x["page"])}: {x["entries"]} {"entry" if x["entries"] == 1 else "entries"} built'
                + ('' if x['no_number'] or x['unread'] else ', each with a page number that could be read'),
                pages=[x['page']],
            )
        )
        for k_, w_ in (('no_number', 'Without a page number'), ('unread', 'With a page number that could not be read')):
            if x[k_]:
                L.append(
                    xl(
                        lambda X: f'  - {w_} ({len(x[k_])}): ' + ', '.join(f'"{X(t_)}"' for t_ in x[k_]),
                        pages=[x['page']],
                    )
                )
        if x.get('near'):
            L.append(
                xl(
                    lambda X: f'  - Joined with the entry above by a narrow margin ({len(x["near"])}): '
                    + ', '.join(f'"{X(t_["line"])}" in "{X(t_["with"])}"' for t_ in x['near']),
                    pages=[x['page']],
                )
            )
    L += [
        line(
            f'- {pg(x["page"])}: left as it was, because {contents.SAID.get(x["why"], "it could not be read clearly")}'
            + (
                ' (the AI did not name this page as contents; it stands between two that it did)'
                if x.get('between')
                else ''
            ),
            pages=[x['page']],
        )
        for x in by_page(_ct.get('refused') or [])
    ] + ['']
_en = log.get('note_lines') or {}  # #227: what was built, and each place a person can compare with the page
if _en.get('pages') and not _en.get('off'):
    _enp = (ver.get('note_lines') or {}).get('problems') or []
    _enu = _en.get('unsure') or []
    _ena = _en.get('after')
    n += 1
    L += [
        f'### {n}. Endnotes read from their printed lines ({_en["notes"]} built)',
        '',
        *(
            [
                "On the pages the AI named as the book's notes, each printed note was read from its lines and given one note tag. The text and "
                "the page look the same. The number in the book's text is not linked to its note. This list is not counted: what is left for a "
                f'person is counted once, under "{G0.LEFT_NAME}".'
            ]
            if _en['notes']
            else [
                "On the pages the AI named as the book's notes, the printed notes were read from their lines, but no note tags were made. Nothing there was changed. "
                'This list is not counted.'
            ]
        ),
        '',
    ]
    if _en.get('refused'):
        L.append(
            line(
                f'- {pgr(*_en["pages"])}: left as they were, because {notelines.SAID.get(_en["refused"]["why"], "they could not be read clearly")}',
                pages=[_en['pages'][0]],
            )
        )
    elif _en['notes']:
        _eno = structrows.notes_on(
            ver.get('note_lines') or _en
        )  # where the notes stand: the AI's range can begin pages before them
        L.append(
            line(
                f'- {pgr(_eno[0], _eno[-1])}: {_en["notes"]} notes built'
                + (
                    ''
                    if _en.get('headed')
                    else '. No "Notes" heading was found where they begin: check on the page that these are the book\'s notes'
                ),
                pages=[_eno[0]],
            )
        )
        L += [
            xl(
                lambda X: f'- {pg(x["page"])}: left as ordinary text, because where the note begins or ends could not be read clearly'
                + (' (it runs on past the last page the AI named)' if x.get('runs_on') else '')
                + f': "{X(x.get("whole") or x["starts"])}"',
                pages=[x['page']],
            )
            for x in by_page(_enu)
        ]
        L += [
            line(
                f'- {pg(p_)}: text on this page comes before the first note in the tag order, although it is printed after it. Any notes on the page were not tagged',
                pages=[p_],
            )
            for p_ in _en.get('tagged_early') or []
        ]
        if _en.get('read_on'):  # past the AI's range: the pages a person has not seen named anywhere
            _ero = _en['read_on']
            L.append(
                line(
                    f'- {pgr(*_ero["pages"])}: {_ero["notes"]} of these notes begin after {pg(_en["named"][1])}, the last page the AI named. The numbers went on there, so they '
                    "were tagged too. Check on these pages that they are the book's notes",
                    pages=[_ero['pages'][0]],
                )
            )
        elif _en.get('named') and _en.get('stopped'):
            L.append(
                xl(
                    lambda X: f'- {pg(_en["stopped"]["page"])}: the notes were taken to end here, before the last page the AI named, because {notelines.REACH_SAID[_en["stopped"]["why"]]}: '
                    f'"{X(_en["stopped"]["text"])}"',
                    pages=[_en['stopped']['page']],
                )
            )
        if _ena:
            L.append(
                line(
                    f'- {pgr(*_ena["pages"])}: {"at least " if _ena.get("more") else ""}{_ena["notes"]} more numbered {"note follows" if _ena["notes"] == 1 else "notes follow"} '
                    f'after {"the last note tagged here" if _en.get("named") else "the pages the AI named"}, not tagged as {"a note" if _ena["notes"] == 1 else "notes"}',
                    pages=[_ena['pages'][0]],
                )
            )
        L += [
            line(
                f'- {pg(x["page"])}: the check of the finished PDF found a place to compare with the page: {x["why"]}',
                pages=[x['page']] if x.get('page') else [],
            )
            for x in by_page(_enp)
        ]
    L.append('')
_enc = _en if _en.get('chapters') else _en.get('chapter_notes') or {}  # alone, or beside the pages the AI named
_ens = [
    x for x in _enc.get('sections') or [] if x['notes'] or x.get('read')
]  # the notes at the chapters' ends; a "Notes" line with no notes read under it is only in the record
if _ens:
    _enr = {x['pages'][0]: x['problems'] for x in (ver.get('note_lines') or {}).get('chapters') or []}
    n += 1
    L += [
        f'### {n}. Endnotes at the ends of chapters read from their printed lines ({_enc["notes"]} built)',
        '',
        *(
            [
                ("Outside the pages the AI named as the book's notes: under" if _en.get('chapter_notes') else 'Under')
                + ' each "Notes" heading at the end of a chapter, each printed note was read from its lines and given one note tag. The text and '
                "the page look the same. The number in the book's text is not linked to its note. This list is not counted: what is left for a "
                f'person is counted once, under "{G0.LEFT_NAME}".'
            ]
            if _enc['notes']
            else [
                'Under a "Notes" heading at the end of a chapter, the printed notes were read from their lines, but no note tags were made. Nothing there was changed. '
                'This list is not counted.'
            ]
        ),
        '',
    ]
    for x in _ens:
        if not x['notes']:
            L.append(
                line(
                    f'- {pgr(*x["pages"])}: left as they were, because {notelines.SAID.get(x["refused"]["why"], "they could not be read clearly")}',
                    pages=[x['pages'][0]],
                )
            )
            continue
        L.append(
            line(
                f'- {pgr(*x["pages"])}: {x["notes"]} {"note" if x["notes"] == 1 else "notes"} built',
                pages=[x['pages'][0]],
            )
        )
        L += [
            xl(
                lambda X: f'  - {pg(u["page"])}: left as ordinary text, because '
                + (
                    'it may be another note, its number misread'
                    if u.get('maybe')
                    else 'where the note begins or ends could not be read clearly'
                )
                + f': "{X(u.get("whole") or u["starts"])}"',
                pages=[u['page']],
            )
            for u in by_page(x.get('unsure') or [])
        ]
        if x.get('goes_on'):
            L.append(
                line(
                    f'  - {page_ranges(x["goes_on"])}: the count of notes goes on here, after the heading where these were taken to end. Those notes were not tagged',
                    pages=x['goes_on'][:1],
                )
            )
        if x.get('last_note'):
            L.append(
                xl(
                    lambda X: f'  - {pg(x["last_note"]["also_page"])}: the last note took in text that had a tag of its own. Check on the page that it belongs to the note: "{X(x["last_note"]["also"])}"',
                    pages=[x['last_note']['also_page']],
                )
            )
        L += [
            line(
                f'  - {pg(p_)}: text on this page comes before the first note in the tag order, although it is printed after it. Any notes on the page were not tagged',
                pages=[p_],
            )
            for p_ in x.get('tagged_early') or []
        ]
        L += [
            line(
                f'  - {pg(u["page"])}: the check of the finished PDF found a place to compare with the page: {u["why"]}',
                pages=[u['page']] if u.get('page') else [],
            )
            for u in by_page(_enr.get(x['pages'][0]) or [])
        ]
    L.append('')
tg = {}  # one row per line, whatever number of runs OCR drew its number in
for x in by_page(log.get('text_rule_guard') or []):
    tg.setdefault((x['page'], x.get('index'), x['rule'], x['line']), []).append(x['text'])
if tg:
    n += 1
    L += [
        f'### {n}. Text a running-head or page-number rule matched but left visible ({len(tg)})',
        '',
        'A rule for the top or bottom band hides a run only when everything else on that line is matched too. These runs matched '
        'the rule but share their line with other text (for example a note number in the first line of body text), so they were '
        'left as they are. Such a line is usually part of the text, but it can be a running head that shares its line with a page '
        'number. They are listed here and not counted.',
        '',
    ]
    L += [
        xl(
            lambda X: f'- {pg(p_)}: rule '
            + (f'{i_}, ' if i_ else '')
            + f'"{r_}" matched '
            + ', '.join(f'"{X(t_)}"' for t_ in ts_)
            + f' on the line "{X(ln_)}"'
        )
        for (p_, i_, r_, ln_), ts_ in tg.items()
    ]
    L.append('')
fm = log.get('font_maps') or {}
if fm.get('fonts') or fm.get('skipped'):
    n += 1
    L += [f'### {n}. Font maps corrected (checklist 3.6)', '']
    if fm.get('skipped'):
        L += [f'- {fm["skipped"]}']
    L += [
        'Characters the font mapped to the wrong Unicode value now read as the printed glyph: private-use digits as 0–9, a three-em '
        "dash glyph as three em dashes. Each glyph was confirmed by rendering it alone; only the font's map changed, never the page.",
        '',
    ]
    L += [
        f'- {x["font"]}: {x["passed"]} of {x["checked"]} confirmed and corrected'
        + (f', {len(x["failed"])} not changed' if x['failed'] else '')
        + (' (' + ', '.join(f'code {c} → "{t}"' for c, t in x['fixed'].items()) + ')' if x['fixed'] else '')
        for x in fm.get('fonts') or []
    ]
    L += [
        f'- **For a person:** {x["font"]} code {x["code"]} (glyph {x["glyph"]}): the name says {x["expected"]}, rendering read "{x["read"]}" '
        f'({x.get("confidence", "")}%); left as {x["mapped_to"]}'
        for x in fm.get('review') or []
    ] + ['']
lr = log.get('list_rule') or {}
if lr.get('flattened') or lr.get('opened') or lr.get('kept') or lr.get('skipped'):
    fl, op = lr.get('flattened') or [], lr.get('opened') or []
    opened_ = {x['obj'] for x in op}
    n += 1
    L += [
        f'### {n}. One-item lists turned into paragraphs by rule ({len(fl) + len(op)})',
        '',
        "A list with one item whose label is not a list marker (the auto-tagger took a paragraph's first word or a year for a label) "
        'was made one paragraph, label and text together. Listen to a few; a real one-item list can be kept with `keep_lists`.',
        '',
    ]
    if op:
        L += [
            f'In {"one" if len(op) == 1 else len(op)} of them, the item also held tags of its own, such as a list of chapters. The label and the text before those '
            'tags became a paragraph; the tags follow it, in the same order and unchanged.',
            '',
        ]
    L += [
        xl(
            lambda X: f'- {pg(x["page"])}: label "{x["label"]}": "{X(x.get("text", ""))}"'
            + (' (what it held follows it)' if x['obj'] in opened_ else '')
        )
        for x in by_page(fl + op)
    ]
    L += [f'- Kept as a list (work order): {pg(x["page"])} "{x["label"]}"' for x in by_page(lr.get('kept') or [])]
    L += [
        line(f'- Not changed: {pg(x["page"])} "{x["label"]}": {x["why"]}', entry=False)
        for x in by_page(lr.get('skipped') or [])
    ] + ['']
dc = log.get('drop_caps') or {}
if dc.get('moved') or dc.get('left'):
    n += 1
    L += [
        f'### {n}. Large first letters joined to their paragraphs by rule ({len(dc.get("moved") or [])})',
        '',
        "A paragraph's large first letter stood in a tag of its own."
        + (
            ' It was moved to the front of its paragraph; the text and the page are '
            'unchanged. A screen reader can still say the letter apart from the rest of the word, so listen to them.'
            if dc.get('moved')
            else ''
        ),
        '',
    ]
    L += [f'- {pg(x["page"])}: "{x["letter"]}" before "{x["word"]}"' for x in by_page(dc.get('moved') or [])]
    L += [
        f'- Not changed: {pg(x["page"])} "{x["letter"]}" before "{x["word"]}": {x["why"]}'
        for x in by_page(dc.get('left') or [])
    ] + ['']
ua = log.get('untagged_artifacts') or []
if ua:
    n += 1
    L += [f'### {n}. Untagged text marked as decoration ({sum(a["chars"] for a in ua)} characters)', '']
    L += [f'- {pg(a["page"])}: "{a["label"]}" ({a["chars"]} characters)' for a in by_page(ua)] + ['']
ld = log.get('link_descriptions') or []
la = log.get('link_addresses_suspect') or []
if ld or la:
    n += 1
    L += [
        f'### {n}. Links whose description was only a URL ({len(ld)}'
        + (
            f', and {len(la)} address{"" if len(la) == 1 else "es"} that look{"s" if len(la) == 1 else ""} broken'
            if la
            else ''
        )
        + ')',
        '',
        "The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. "
        'No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.'
        + (
            ' Where that sentence only points to the address, gives a date or has no other words, the description is the rest of the same entry in the list or note.'
            if any(x.get('how') == 'entry' for x in ld)
            else ''
        )
        + (
            " A link to a Creative Commons licence says the licence's name, as the page prints it, both in its description and in the alt text of its tag."
            if any(x.get('how') == 'licence' for x in ld)
            else ''
        ),
        '',
    ]
    if ld:
        L += ['| Page | URL | Description now |', '|---|---|---|']
        L += [
            f'| {pg(x["page"])} | {in_cell(x["url"])} | '
            + in_cell(x.get('description') or f'**still the URL: {x.get("why") or "(no reason recorded)"}**')
            + ' |'
            for x in by_page(ld)
        ] + ['']
    if la:
        L += ['Link addresses that look broken (listed, not changed):', '']
        L += [f'- {pg(x["page"])}: `{x["uri"]}`: {x["why"]}' for x in by_page(la)] + ['']
lp_ = log.get('link_placeholders')
if lp_:
    one = lp_['count'] == 1
    n += 1
    L += [
        f'### {n}. Links that say their printed text again ({lp_["count"]:,})',
        '',
        f'{"This link has" if one else "These links have"} printed text, but the file gave {"it" if one else "them"} the alt text "link object", which a screen reader '
        f'would have said instead. It was taken away, so the printed text is read'
        + (f': {page_ranges(lp_["pages"])}' if lp_['pages'] else '')
        + '.',
        '',
    ]


def link_alt_line(group: dict) -> str:
    """One removed alt text, with every page it stood on (lib/linkalts.py together())."""
    where = page_ranges(group['pages'])
    if not where:
        where = f'the page{" is" if group["count"] == 1 else "s are"} not known'
    elif group['no_page']:
        where += f', and {group["no_page"]:,} whose page is not known'
    links = f'{group["count"]:,} link{"" if group["count"] == 1 else "s"}'
    return xl(
        lambda quoted: f'- "{quoted(group["alt"])}" on {links}: {where}. {group["reason"]}'.rstrip(),
        pages=group['pages'],
    )


la_ = log.get('link_alts') or []
if la_:  # done by the pipeline: nothing here waits for a person
    n += 1
    L += [
        f'### {n}. Link Alt Texts Taken Away ({len(la_):,})',
        '',
        "A screen reader would have said these alt texts instead of the link's printed words, and each said less than the words do. "
        'They were taken away, so the printed words are read. The pages look the same.',
        '',
    ]
    L += [link_alt_line(group) for group in linkalts.together(la_)] + ['']
ln_, lu_ = log.get('links_named') or [], log.get('links_unnamed') or []
if ln_ or lu_:
    HOW_NAMED = {
        'words': '',
        'target': ' (from its description)',
        'address': ' (its web address)',
        'picture': 'the alt text of its picture',
    }
    n += 1
    L += [
        f'### {n}. Links Given a Name ({len(ln_):,})' if ln_ else f'### {n}. Links Without a Name ({len(lu_):,})',
        '',
        'The file gives each of these links only the alt text "link object", which a screen reader would say. '
        + (
            'Where printed words stood beside a link, they are now part of it, so they are read once, as the link. '
            'Another link is named by its web address, its description or the alt text of the picture in it. The pages look the same.'
            if ln_
            else ''
        ),
        '',
    ]
    for p_, xs in itertools.groupby(by_page(ln_), key=lambda x: x.get('page')):
        L.append(
            xl(
                lambda X, p_=p_, xs=list(xs): f'- {pg(p_)}: '
                + '; '.join((f'"{X(x["name"])}"' if x.get('name') else '') + HOW_NAMED[x['from']] for x in xs)
            )
        )
    L += [f'- {pg(x["page"])}: This link has no name, because its target could not be read.' for x in by_page(lu_)] + [
        ''
    ]
if et.get('removed') or et.get('kept'):
    n += 1
    rm_ = et.get('removed') or []
    L += [
        f'### {n}. Empty tags ({len(rm_)} removed, {len(et.get("kept") or [])} kept)',
        '',
        'A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing '
        'in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.',
        '',
    ]
    if rm_:
        by_t = collections.Counter(x['tag'] for x in rm_)
        L.append('- Removed: ' + ', '.join(f'{c} {t}' for t, c in by_t.most_common()))
        fl = [x for x in rm_ if x.get('from_flatten')]
        if fl:
            L.append(
                f'- {len(fl)} of them were empty parts of tables or lists the work order flattened (e.g. cells whose content had been hidden as decoration)'
            )
        for x in by_page([t for t in et.get('tables_removed') or [] if t.get('page') is not None]):
            L.append(f'- {pg(x["page"])}: a whole empty table ({x["parts"]} parts)')
        nopg = collections.Counter(t['parts'] for t in et.get('tables_removed') or [] if t.get('page') is None)
        for parts, c in sorted(nopg.items()):  # e.g. a junk grid drawn by one shared form on many pages: no single page
            L.append(
                f'- {"a whole empty table" if c == 1 else f"{c} whole empty tables"} ({parts} parts{" each" if c > 1 else ""}), {NO_PAGE}'
            )
        if ie := et.get('index_entries') or []:
            L.append(
                f'- {len(ie)} unused index {"entry" if len(ie) == 1 else "entries"} that named {"a removed tag was" if len(ie) == 1 else "removed tags were"} cleared ({pgs([x["page"] for x in ie])})'
            )
    for h in by_page(et.get('headings') or []):
        L.append(
            f'- {pg(h["page"])}: an empty {h["tag"]} heading tag was removed. '
            + (
                f'Title tagged elsewhere on the page: "{h["found"]}."'
                if h.get('found')
                else '**No heading text on this page: the title may be lost. Check the page.**'
            )
        )
    nt_ = by_page(et.get('notable') or [])
    if nt_:
        L.append(
            '- Empty ' + ', '.join(f'{x["tag"]} {on_pg(x["page"])}' for x in nt_) + ' removed (no content under them)'
        )
    for k in by_page(et.get('kept') or []):
        L.append(f'- **Kept, empty: {k["tag"]} {on_pg(k["page"])}**, because ' + '; '.join(k['why']) + '.')
    L.append('')
ic = log.get('index_cleanup') or {}
if ic.get('parenttree') or ic.get('idtree'):
    n += 1
    L += [
        f'### {n}. Tag-tree index entries cleared ({len(ic.get("parenttree") or []) + len(ic.get("idtree") or [])})',
        '',
        'Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). '
        'Nothing reads such a tag; no page, text or reachable tag changed.',
        '',
    ]
    pt_ = ic.get('parenttree') or []
    if pt_:
        on_pages = [x for x in pt_ if x.get('page')]
        other = [x for x in pt_ if not x.get('page')]
        by_pg = collections.defaultdict(list)
        for x in on_pages:
            by_pg[x['page']].append(x)
        L += [
            line(
                f'- ParentTree, {pg(p)}: ' + ', '.join(f'MCID {x["mcid"]} ({x["tag"]})' for x in xs), n_entries=len(xs)
            )
            for p, xs in sorted(by_pg.items())
        ]
        if other:
            L.append(
                line(
                    '- ParentTree, entries not tied to page content (annotations, forms, or keys nothing uses): '
                    + ', '.join(
                        f'key {x["key"]}' + (f' MCID {x["mcid"]}' if 'mcid' in x else '') + f' ({x["tag"]})'
                        for x in other
                    ),
                    n_entries=len(other),
                )
            )
    if ic.get('idtree'):
        L.append(
            line(
                '- IDTree: ' + ', '.join(f'"{x["id"]}" ({x["tag"]})' for x in ic['idtree']), n_entries=len(ic['idtree'])
            )
        )
    L.append('')
fk = log.get('form_keys_removed') or []
if fk:
    n += 1
    L += [
        f'### {n}. Reused graphics that claimed a place in the tag tree ({len(fk)})',
        '',
        'Each is drawn in several places and holds nothing tagged. Its unused entry in the tag-tree index was removed; no page, text or tag changed.',
        '',
    ]
    L += [f'- {pgs(x["pages"])}: one graphic, drawn {x["draws"]} times' for x in fk] + ['']
hr = log.get('empty_holders_removed') or []
cg = log.get('captions_grouped') or []
if hr or cg:
    n += 1
    L += [f'### {n}. Figure holders', '']
    L += [
        xl(
            lambda X: f'- {pg(x["page"])}: caption grouped with the {x["figures"]} figures in the holder just above it: "{X(x["caption"])}"'
        )
        for x in cg
    ]
    L += [
        f'- {pg(x["page"])}: empty figure-holder paragraph ({x["tag"]}) removed after its figure moved out (proven empty)'
        for x in hr
    ]
    L.append('')
if stc and (
    stc['empty_tags'] or stc['paragraphs_holding_only_figures'] or stc['captions_not_grouped'] or stc['links_url_only']
):
    n += 1
    L += [f'### {n}. Structure left for a person', '']
    if stc['empty_tags']:
        L.append(
            f'- {stc["empty_tags"]} empty tag{"" if stc["empty_tags"] == 1 else "s"}: '
            + ', '.join(f'{e["tag"]} {on_pg(e["page"])}' for e in by_page(stc['empty_tag_examples']))
        )
    L += [
        f'- {pg(x["page"])}: a {x["tag"]} paragraph holds only {x["figures"]} figure(s)'
        for x in stc['paragraphs_holding_only_figures']
    ]
    L += [
        f'- {pg(x["page"])}: a caption is not grouped with a figure (it sits inside {x["parent"]})'
        for x in stc['captions_not_grouped']
    ]
    L += [f"- {pg(x['page'])}: a link's description is only its URL ({x['contents']})" for x in stc['links_url_only']]
    L.append('')
cp = log.get('captions_paired') or []
if cp:
    n += 1
    L += [
        f'### {n}. Captions paired by position ({len(cp)})',
        '',
        'Pages with several figures: each caption was tied to the figure right next to it. Check the pairs.',
        '',
    ]
    L += [xl(lambda X: f'- {pg(c["page"])}: "{X(c["caption"])}"') for c in by_page(cp)] + ['']
vw_afterefore, vw_after = v_wcag(v_before), v_wcag(v_after)
v_ua = [r for r in v_after['rules'] if r['scope'] != 'wcag'] if v_ran(v_after) else []
v_ua_before = {r['id']: r for r in v_before['rules'] if r['scope'] != 'wcag'} if v_ran(v_before) else {}
v_ua_fixed = [r for rid, r in v_ua_before.items() if v_both and rid not in {x['id'] for x in v_ua}]
if vw_afterefore or vw_after or v_ua or v_ua_fixed or (v_after and not v_ran(v_after)):
    WHO = {'executor': 'the pipeline', 'model': 'the AI', 'person': 'a person'}
    RF = log.get('rule_fixes') or {}

    def who_split():  # one sentence from the "Who fixes" column: WCAG rules failing before, by who can act; after
        if not v_ran(v_before):
            before = 'Before: veraPDF did not run on the original.'
        else:
            grp = collections.Counter(r.get('who') for r in vw_afterefore.values())
            other = sum(v for k, v in grp.items() if k not in ('model', 'executor', 'person'))
            nb = len(vw_afterefore)
            before = (
                f'Before{" (a different set of rules)" if v_apart else ""}: {nb} rule{"" if nb == 1 else "s"} failing (the AI can act on {grp["model"]}, the pipeline on {grp["executor"]}, '
                f'only a person on {grp["person"]}' + (f', {other} not classified' if other else '') + ').'
            )
        return before + (
            f' After: {len(vw_after)}.' if v_ran(v_after) else ' After: veraPDF did not run on the result.'
        )

    def who_cell(rid, r):  # who can fix it, and what the pipeline changed for it in this run
        w = WHO.get(r.get('who'), 'not recorded') + (
            f' (`{r["key"]}`)' if r.get('who') == 'model' and r.get('key') else ''
        )
        n_ = (RF.get(rid) or RF.get({'7.5-2': '7.5-1'}.get(rid, '')) or {}).get('changed')
        w += f'; the pipeline changed {n_}' if n_ and r.get('who') != 'executor' else f' ({n_} changed)' if n_ else ''
        if (
            r.get('who') == 'executor' and rid in verarules.ADDED and rid in vw_after
        ):  # 7.2-19: a list the step can't read clearly is left whole
            w += '; a person for those that are left'
        return w

    n += 1
    L += [
        f'### {n}. veraPDF (WCAG 2.2 machine profile), before and after',
        '',
        (
            f'{v_after["tool"]}, profile "{v_after["profile"]}" ({v_after["profile_sha256"]}). '
            if v_ran(v_after)
            else v_state(v_after, 'After') + '. '
        )
        + 'Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. '
        + (
            'Pages are from the first places veraPDF lists for each rule, so a rule may fail on more pages. '
            if any(r['failed'] > (r.get('shown') or 0) for v in (v_before, v_after) if v_ran(v) for r in v['rules'])
            else ''
        ),
        # the intro is one line: rebuild it with its PDF/UA sentence as a PDF/UA part
    ]
    L[-1] = line(
        L[-1],
        pdfua('Rules that only PDF/UA requires are listed apart and do not count. '),
        '"Who fixes" is who can act on the rule: the pipeline by itself, '
        'the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. '
        + who_split(),
    )
    L.append('')
    if v_apart:
        L += [
            'The two results are not compared: '
            + verarules.why_not(v_before, v_after)
            + '. A rule failing now may have failed in the original too.',
            '',
        ]
    if verarules.not_run(v_after):
        L += [f'{verarules.not_checked(v_after, con is not None)} Rules: {", ".join(verarules.not_run(v_after))}.', '']
    if vw_afterefore or vw_after:
        L += [
            '| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |',
            '|---|---|---|---|---:|---:|---|---|',
        ]
        for rid in sorted(
            set(vw_afterefore) | set(vw_after),
            key=lambda r: (
                r not in vw_after,
                -(vw_after.get(r) or vw_afterefore.get(r))['failed'],
                [int(x) for x in re.findall(r'\d+', r)],
            ),
        ):  # ties: by rule number, so runs compare
            r = vw_after.get(rid) or vw_afterefore[rid]
            before = (
                vw_afterefore[rid]['failed']
                if rid in vw_afterefore
                else ('not run' if not v_ran(v_before) else 'not checked' if rid in verarules.not_run(v_before) else 0)
            )
            desc = r['description'].replace('|', '/')
            L.append(
                line(
                    '| ',
                    pdfua(f'{r["spec"]} '),
                    f'{rid}{" (unclassified)" if r["unclassified"] else ""} | {", ".join(r["wcag"]) or "not mapped"} | ',
                    pdfua(desc, WCAG_NAMES[rid]) if rid in WCAG_NAMES else desc,
                    f'{" e.g. " + chr(34) + r["example"].replace("|", "/") + chr(34) if r.get("example") and rid in vw_after else ""} | {who_cell(rid, r)} | {before} | {vw_after[rid]["failed"] if rid in vw_after else (0 if v_ran(v_after) else "not run")} | {v_status(rid)} | '
                    + (pgs(r['pages']) if r['pages'] else NO_PAGE)
                    + ' |',
                    key=f'vera:{rid}',
                    pages=r['pages'],
                )
            )
        L.append('')
    made_, nolang_ = ([k for k in v_new if (k in verarules.NO_LANGUAGE) == w] for w in (False, True))
    if made_:
        L += [f'**Newly failing: {", ".join(made_)}.** The pipeline made these faults. Look at them first.', '']
    if nolang_:
        L += [
            f'**Newly failing: {", ".join(nolang_)}.** The PDF names no main language. Set it under "Document" in "Review again".',
            '',
        ]
    nokey = sorted(
        {rid for rid, r in {**vw_afterefore, **vw_after}.items() if r.get('who') == 'model' and not r.get('key')}
    )
    if nokey:
        L += [
            f'The AI was told about these rules but had no way to fix them in its work order: {", ".join(nokey)}.',
            '',
        ]
    if v_ran(v_after) and v_after['totals']['unclassified']:
        L += [
            line(
                'Not yet classified as WCAG',
                pdfua(' or PDF/UA-only'),
                f' (counted as WCAG until they are classified): {", ".join(v_after["totals"]["unclassified"])}.',
            ),
            '',
        ]
    if v_ua or v_ua_fixed:
        L += [line('PDF/UA-only, not required for WCAG (not counted):', scope='pdfua'), line('', scope='pdfua')]
        for r in v_ua:
            bef_u = v_ua_before.get(r['id'])
            cnt_u = (
                f'{bef_u["failed"]} before → {r["failed"]} after'
                if v_both and bef_u
                else f'0 before → {r["failed"]} after'
                if v_both
                else verarules.many(r)
            )
            L.append(
                line(
                    f'- {r["id"]}: {r["why"]} ({cnt_u}'
                    + (f', {pgs(r["pages"])}' if r['pages'] else '')
                    + ')'
                    + (f', {v_status(r["id"])}' if v_status(r['id']) else ''),
                    scope='pdfua',
                )
            )
        for r in v_ua_fixed:
            L.append(
                line(
                    f'- {r["id"]}: {r["why"]} ({r["failed"]} before → 0 after'
                    + (f', {pgs(r["pages"])}' if r['pages'] else '')
                    + '), fixed by the pipeline',
                    scope='pdfua',
                )
            )
        L.append('')
if wc and (
    wc['alt_text']['flagged']
    or wc['tables_without_header']
    or wc['reading_order']['flagged_count']
    or ra
    or (so and (so['flagged'] or so.get('late')))
    or wc['title_generic']
    or wc['links_generic']
    or any(wc['headings'][k] for k in ('empty', 'long', 'repeated'))
):
    n += 1
    L += [
        f'### {n}. WCAG checks veraPDF does not make',
        '',
        'Each item is something to look at, not a proven failure.',
        '',
    ]
    L += [
        line(f'- 1.1.1 {pg(x["page"])}: alt text "{x["alt"]}": {x["why"]}', key='wcag:1.1.1', pages=[x['page']])
        for x in by_page(wc['alt_text']['examples'])
    ]
    L += [
        line(
            f'- 1.3.1 {pg(x["page"])}: a table with no header cells (TH). Mark the header row or column, or flatten it if it is not a real table.',
            key='wcag:1.3.1',
            pages=[x['page']],
        )
        for x in by_page(wc['tables_without_header'])
    ]
    if wc['reading_order']['flagged_count']:
        L.append(
            line(
                f'- 1.3.2 the reading order jumps back up the same column on {wc["reading_order"]["flagged_count"]} page{"" if wc["reading_order"]["flagged_count"] == 1 else "s"}. Listen through them with a screen reader '
                '(or the PAC screen-reader preview): '
                + ', '.join(
                    f'{pg(x["page"])} ({x["jumps_up"]} jumps)' for x in by_page(wc['reading_order']['flagged'])
                ),
                key='wcag:1.3.2',
                pages=[x['page'] for x in wc['reading_order']['flagged']],
            )
        )
    if ra:
        L.append(
            line(
                f'- 1.3.2 the text is read across the columns on {len(ra)} page{"" if len(ra) == 1 else "s"}: text of one column comes after text of the column to its right. '
                "Put the columns in order in Acrobat's Tags panel, first column first: "
                + ', '.join(pg(x['page']) for x in by_page(ra)),
                key='wcag:1.3.2-across',
                pages=[x['page'] for x in ra],
            )
        )
    late = (so or {}).get('late') or []
    if late:
        nf = sum(1 for x in late if x['figure'])
        L.append(
            line(
                f'- 1.3.2 {len(late)} small section{"" if len(late) == 1 else "s"} '
                + ('is' if len(late) == 1 else 'are')
                + f' read more than {readorder.LATE_PAGES} pages after {"its" if len(late) == 1 else "their"} printed page, after a longer section that covers {"it" if len(late) == 1 else "them"}'
                + (f' ({nf} holding figures)' if nf else '')
                + '. Not a failure (long stories overlap in InDesign books), but a screen reader '
                'hears them far from where they are printed: '
                + '; '.join(f'{pg(x["page"])} read after {pg(x["after"])}' for x in by_page(late)[:12])
                + (f' and {len(late) - 12} more' if len(late) > 12 else ''),
                key='wcag:1.3.2-late',
                pages=[x['page'] for x in late],
            )
        )
    WHY = {
        'new': 'a change this run made',
        'moved': 'out of place in the original too, but this run moved {it}',
        'original': 'as in the original (this run did not move {it})',
    }
    for state in ('new', 'moved', 'original'):
        fs = [x for x in (so or {}).get('flagged') or [] if x.get('state', 'new' if x['new'] else 'original') == state]
        if not fs:
            continue
        one = len(fs) == 1
        tail = '' if state == 'new' else '-' + state
        L.append(
            line(
                f'- 1.3.2 {len(fs)} section{"" if one else "s"} read away from {"its" if one else "their"} printed place, '
                + WHY[state].format(it='it' if one else 'them')
                + '. Listen through each where it is read, or move it with move_section:',
                key='wcag:1.3.2-sections' + tail,
                pages=[x['page'] for x in fs],
            )
        )
        L += [
            xl(
                lambda X: f'  - {pgr(x["page"], x["last"])}: {x["style"]}'
                + (f' "{X(x["text"])}"' if x.get('text') else '')
                + f', {readorder.where(x, pg)}',
                key='wcag:1.3.2-sections' + tail,
                pages=[x['page']],
            )
            for x in by_page(fs)
        ]
    if wc['title_generic']:
        L.append(
            line(
                f'- 2.4.2 the title "{doc.get("title")}" looks like a file name or a placeholder. Use the book\'s real title.',
                key='wcag:2.4.2',
            )
        )
    L += [
        xl(
            lambda X: f'- 2.4.4 {pg(x["page"])}: link text "{X(x["text"])}" does not say where the link goes',
            key='wcag:2.4.4',
            pages=[x['page']],
        )
        for x in by_page(wc['links_generic'])
    ]
    L += [
        line(f'- 2.4.6 {pg(x["page"])}: a heading with no text', key='wcag:2.4.6', pages=[x['page']])
        for x in by_page(wc['headings']['empty'])
    ]
    L += [
        xl(
            lambda X: f'- 2.4.6 {pg(x["page"])}: a {x["chars"]}-character heading ("{X(x["text"])}"): probably body text tagged as a heading',
            key='wcag:2.4.6',
            pages=[x['page']],
        )
        for x in by_page(wc['headings']['long'])
    ]
    L += [
        xl(
            lambda X: f'- 2.4.6 {pg(x["page"])}: the heading "{X(x["text"])}" twice in a row',
            key='wcag:2.4.6',
            pages=[x['page']],
        )
        for x in by_page(wc['headings']['repeated'])
    ]
    L.append('')
if contrast_.has_section(con):
    n += 1
    L += [f'### {n}. {contrast_.SECTION}', ''] + contrast_.section(con, page_ranges, line)
d_ai = wo.get('deferrals', [])
d_ex = [d for d in log.get('deferred', []) if d.get('what') != 'Han-only runs (ja vs zh)']
bad = log.get('rejected', []) + log.get('failed', []) + val.get('dropped', [])
if d_ai or wo.get('notes_for_reviewer'):
    n += 1
    L += [f'### {n}. Deferred by the AI', '']

    def _ai_def_pgs(d):
        ps_ = [p for p in d.get('pages') or [] if isinstance(p, int) and not isinstance(p, bool)]
        pr_ = d.get('page_range')
        valid_pr = (
            isinstance(pr_, list)
            and len(pr_) == 2
            and all(isinstance(p, int) and not isinstance(p, bool) and p > 0 for p in pr_)
            and pr_[0] <= pr_[1]
        )
        parts_ = []
        if valid_pr:
            parts_.append(pgr(pr_[0], pr_[1]))
            extra = [p for p in ps_ if not (pr_[0] <= p <= pr_[1])]
            if extra:
                parts_.append(pgs(extra))
            all_ps = sorted(set(ps_) | (set(range(pr_[0], pr_[1] + 1)) if pr_[1] - pr_[0] <= 2000 else set()))
        else:
            if ps_:
                parts_.append(pgs(ps_))
            all_ps = ps_
        return (f' [{"; ".join(parts_)}]' if parts_ else ''), all_ps

    for i, d in enumerate(d_ai):
        tag_p, all_p = _ai_def_pgs(d)
        L.append(
            line(
                f'- **{d.get("what") or "(not described)"}**: {d.get("why") or "(no reason given)"}'
                + (
                    f" The pipeline's check found the same: no contents tags on {structrows.first_pages(SR_SAID[i], pg)}."
                    if i in SR_SAID
                    else ''
                )
                + (f' {PAGE_NOTES[i]}' if i in PAGE_NOTES else '')
                + tag_p,
                key=f'{"answered" if i in SR_DONE else "ai"}:{i}',
                pages=all_p,
            )
        )
    if wo.get('notes_for_reviewer'):
        L += ['', f'Reviewer note from the AI: {wo["notes_for_reviewer"]}']
        undone = [f'"{name}"' for name, rows in ((G0.LEFT_NAME, d_ex), ('Decisions Not Applied', bad)) if rows]
        if undone:
            L += [
                '',
                'The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. '
                f'What was not done is listed under {" and ".join(undone)}.',
            ]
    L.append('')
if han_shown or d_ex:
    n += 1
    L += [f'### {n}. {G0.LEFT_TITLE}', '']
    if han_shown:
        L.append(
            line(
                f'- **{G0.han_words(len(han_shown), explain=True)}** '  # round 34: explained here too (the overview may not list it)
                + G0.han_need(len(han_shown), han_left is not None, md=True),  # review 19 M1
                key='exec:han',
                pages=[h['page'] for h in han_shown],
            )
        )
    L += [
        line(
            f'- {d.get("what") or "(not described)"}'
            + (f' ({pg(d["page"])})' if 'page' in d else '')
            + (f': {d["why"]}' if 'why' in d else ''),
            key=f'exec:{d.get("what") or "not described"}',
            pages=[d.get('page')],
            scope=d.get('scope'),
        )
        for d in d_ex
    ]
    L.append('')
if bad:
    n += 1
    L += [
        f'### {n}. Decisions not applied ({len(bad)})',
        '',
        'Rejected by validation or by the pipeline; nothing was half-applied.',
        '',
    ]
    import re as _re

    grp = collections.Counter(
        (
            _re.sub(
                r'[\d(][\d, )]*',
                '#',
                _re.sub(
                    r'PDF \d+(?:–\d+)?(?: \(printed [^)]*\))?',
                    'PDF',
                    str(b.get('op') or b.get('where') or '(no operation recorded)'),
                ),
            ).split(' #')[0],
            b.get('why') or b.get('error') or '(no reason recorded)',
        )
        for b in bad
    )
    if len(bad) > 10:
        L += (
            ['| What | Why | Count |', '|---|---|---:|']
            + [line(f'| {o} | {w.replace("|", "/")} | {c} |', entry=False) for (o, w), c in grp.most_common()]
            + ['', 'Each one:', '']
        )

    def built_(b):  # #227: the AI's contents entry was refused, and its pages have contents tags all the same
        it = b.get('item')
        ps = it.get('pages') if b.get('where') == 'toc' and isinstance(it, dict) else None
        if not isinstance(ps, list) or not ps or not all(isinstance(p_, int) for p_ in ps):
            return ''
        ps = list(range(ps[0], ps[1] + 1)) if len(ps) == 2 else sorted(set(ps))
        if not ps or not {x['page'] for x in (log.get('contents') or {}).get('built') or []}.issuperset(ps):
            return ''
        return f'. The contents on {page_ranges(ps)} were built from their printed lines'

    def said_(b):  # review 108r L5: each one as text, not as JSON
        what = str(b.get('op') or b.get('where') or '(no operation recorded)')
        it = b.get('item')
        if isinstance(it, dict):
            what += (
                ' ('
                + ', '.join(
                    f'{k}: {json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v}'[:120]
                    for k, v in it.items()
                )
                + ')'
            )
        elif it is not None:
            what += f' ({str(it)[:120]})'
        return f'- **{what}**: {b.get("why") or b.get("error") or "(no reason recorded)"}{built_(b)}'

    L += [said_(b) for b in bad]
    L.append('')
lp_ = (wo or {}).get('language_parts') or {}
from lib import langreq as langreq_

haw_el_ = (log.get('haw_elements') or {}).get(
    'elements'
) or []  # review 08, H2: whole lines tagged Hawaiian on pages read by the AI
_hb = (
    (record.get('language_status') or {}).get('held_back') if isinstance(record.get('language_status'), dict) else None
)  # #159
_unp = (
    (record.get('language_status') or {}).get('unplaced') if isinstance(record.get('language_status'), dict) else None
)  # #161
_rnote = (
    (record.get('language_status') or {}).get('reading_note')
    if isinstance(record.get('language_status'), dict)
    else None
)
_excl = (
    (record.get('language_status') or {}).get('excluded') if isinstance(record.get('language_status'), dict) else None
)  # #162
_mis = (
    (record.get('language_status') or {}).get('ocr_misreads')
    if isinstance(record.get('language_status'), dict)
    else None
)  # #162
_dr = lp_.get('dictionary_rule') if isinstance(lp_.get('dictionary_rule'), dict) else None  # #162
if (
    langreq_.has_forms(lp_)
    or lang_log
    or haw_el_
    or (isinstance(ai_override, dict) and ai_override.get('by'))
    or _hb
    or _unp
    or _rnote
    or _excl
    or _mis
    or _dr
    or no_reading_()
):  # #118 (#151, #159, #161, #162)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lib import langtag as LT, hanreading as HR_

    forms_ = lp_.get('forms') or []
    pages_of_ = collections.defaultdict(set)
    for pg_, _segs_, fi_ in langreq_.rows(lp_):
        if langreq_.picked_ok(lp_['forms'][fi_], pg_, _segs_):
            pages_of_[fi_].add(pg_)  # round 18: a varying form's chosen places only
    tagged_ = [(i, f) for i, f in enumerate(forms_) if f.get('tag') and f.get('lang')]
    person_ = [
        (i, f)
        for i, f in enumerate(forms_)
        if not f.get('tag') and f.get('person') and f.get('decided') not in ('untagged', 'remove', 'kept')
    ]
    exempt_ = collections.Counter(
        f.get('why') for f in forms_ if not f.get('tag') and not f.get('person') and f.get('rule') != 'dictionary'
    )
    n += 1
    L += [
        f'### {n}. Language Tags',
        '',
        "Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). "
        'Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.',
        '',
    ]
    if _dr:  # #162 (L1): book-level dictionary language rule summary
        _dl = LT.name(_dr.get('lang')) or _dr.get('lang') or 'no language chosen'
        _scope_w = 'Headwords only' if _dr.get('scope') == 'headwords' else 'All entries and examples'
        _ov_n = sum(1 for f in forms_ if f.get('rule') == 'dictionary' and f.get('dict_override'))
        _ov_s = f' ({_ov_n:,} override{"" if _ov_n == 1 else "s"} recorded)' if _ov_n else ''
        if _dr.get('declined'):
            _dr_st = (
                f'declined by {_dr.get("by") or "the reviewer"}'
                + (f' on {DT.day(_dr.get("date"))}' if _dr.get('date') else '')
                + '; these word forms are left untagged.'
            )
        elif _dr.get('confirmed'):
            _smp_n = _dr.get('sample_shown') or 30
            _dr_st = (
                f'assigned {_dl} by the book-level dictionary rule, confirmed by {_dr.get("by") or "the reviewer"}'
                + (f' on {DT.day(_dr.get("date"))}' if _dr.get('date') else '')
                + f' after inspecting a {_smp_n}-form sample{_ov_s}.'
            )
        else:
            _dr_st = f'not confirmed yet on the review page (suggested language: {_dl}); these word forms are left untagged until confirmed.'
        L += [
            line(
                f'**Dictionary language rule ({_dr.get("forms", 0):,} word form{"" if _dr.get("forms") == 1 else "s"}, '
                f'{_dr.get("places", 0):,} place{"" if _dr.get("places") == 1 else "s"}):** {_scope_w} — {_dr_st}',
                entry=False,
            ),
            '',
        ]
    if _excl and _excl.get('total'):  # #162 (L1): local exclusions before AI
        L += [
            line(
                f'**Excluded before the AI request ({_excl["total"]:,} word form{"" if _excl["total"] == 1 else "s"}):** '
                'left untagged locally without an AI request.',
                entry=False,
            )
        ]
        for _ek, _ec in (_excl.get('by_kind') or {}).items():
            _es = (_excl.get('samples') or {}).get(_ek) or []
            _ex_txt = ' · '.join(f'"{excerpt(x["form"])}"' for x in _es[:20])
            L += [
                line(
                    f'- {reportoutcomes.EXCLUDED.get(_ek, _ek)} ({_ec:,} word form{"" if _ec == 1 else "s"})'
                    + (f': {_ex_txt}' if _ex_txt else ''),
                    entry=False,
                )
            ]
        L.append('')
    _nr = no_reading_()
    from lib import langfilter as _langfilter

    if _nr:  # #227: every form with its pages, none left out
        L += [
            f'**OCR words with no reading ({_nr["count"]:,} word form{"" if _nr["count"] == 1 else "s"}):** {_langfilter.no_reading_said(_nr)} '
            'These word forms keep the OCR spelling and were not checked for a language tag. Compare each with the page; "Add a word form" on the review page tags one that is in another language.',
            '',
        ]
        L += [
            line(
                f'- "{excerpt(x["form"])}" · {", ".join(pg(p) for p in x.get("pages") or [])}'
                + (f' · {x["places"]} places' if x.get('places', 1) > 1 else '')
                + (f' · a reading was given but not used: {x["refused"]}' if x.get('refused') else ''),
                key=f'lang:no-reading:{x["form"]}',
                pages=x.get('pages') or [],
            )
            for x in _nr['forms']
        ]
        L.append('')
    if _mis and _mis.get('count'):  # #162 (L1): suspected OCR misreads (listed for a person)
        L += [
            line(
                f'**Suspected OCR misreads ({_mis["count"]:,} word form{"" if _mis["count"] == 1 else "s"}, not sent to the AI):** '
                'words with unusual letter patterns or mid-word capitals that look like English OCR misreading accents or macrons. '
                'They are not tagged and were not sent to the AI; inspect the list on the review page or use "Add a word form" if a valid word appears here.',
                entry=False,
            )
        ]
        _mf = _mis.get('forms') or []
        if _mf:
            L += [
                line(
                    ('The first 50: ' if _mis['count'] > len(_mf) else '')
                    + ' · '.join(
                        f'"{excerpt(u["form"])}"'
                        + (f' ({", ".join(pg(p) for p in (u.get("pages") or [])[:3])})' if u.get('pages') else '')
                        for u in _mf[:50]
                    )
                    + (
                        f' · and {_mis["count"] - len(_mf):,} more in the run record'
                        if _mis['count'] > len(_mf)
                        else ''
                    ),
                    entry=False,
                )
            ]
        L.append('')
    if _hb:  # #159: word forms the limits held back, never sent and never tagged
        from lib import langreq as _LQ, glance as _G

        _acc = ((record.get('language_review') or {}).get('held_back_accepted')) or {}
        L += [
            line(
                f'**Word forms not sent ({_hb["count"]:,}):** {_G.held_back_reason(_hb)}; they are not tagged. '
                + ' · '.join(f'{_LQ.KIND_WORDS.get(k, k)} {n:,}' for k, n in (_hb.get('by_kind') or {}).items())
                + (
                    f'. Accepted by {_acc["by"]} on {DT.day(_acc.get("date"))}.'
                    if _acc.get('by') and _acc.get('count') == _hb['count'] and _acc.get('sha') == _hb.get('sha')
                    else '.'
                ),
                entry=False,
            )
        ]
        if _hb.get('forms'):
            L += [
                line(
                    ('The first 200: ' if _hb['count'] > len(_hb['forms']) else '')
                    + ' · '.join(f'"{f}"' for f in _hb['forms']),
                    entry=False,
                )
            ]
        L.append('')
    if _unp:  # #161 addition 3 (review 02 M9, review 04 L2): never sent, never tagged
        L += [
            line(
                f'**Words not tagged ({_unp["count"]:,}):** each is printed as one word, but the PDF stores its letters in separate '
                'places, so no language tag can cover it. They may be in another language; the list gives their pages.',
                entry=False,
            )
        ]
        _uf = _unp.get('forms') or []
        if _uf:
            L += [
                line(
                    ('The first 200: ' if len(_uf) >= 200 and _unp['count'] > len(_uf) else '')
                    + ' · '.join(
                        f'"{excerpt(u["form"])}" ({", ".join(pg(p) for p in u["pages"][:3])}{" …" if len(u["pages"]) > 3 else ""})'
                        for u in _uf
                    ),
                    entry=False,
                )
            ]
        L.append('')
    if _rnote:  # review 02 L2: never reads like a default run
        L += [
            line(
                f'**Read with testing settings:** the words were found with {_rnote}, not the default rules.',
                entry=False,
            ),
            '',
        ]
    if isinstance(ai_override, dict) and ai_override.get(
        'by'
    ):  # #151: the person chose to review without what was missing
        L += [
            line(
                f'**Reviewed without missing AI suggestions:** {ai_override["by"]} on {DT.day(ai_override.get("date"))}'
                + (f' ({"; ".join(ai_override["missing"])})' if ai_override.get('missing') else ''),
                entry=False,
            ),
            '',
        ]
    _old = _aistatus.older_used(lr_run)  # #227: the last request brought nothing for these: an earlier answer stays
    if _old:
        _by = collections.Counter(
            (e.get('model') or 'model not recorded', e.get('prompt_sha256') == lr_run.get('prompt_sha256'))
            for e in _old.values()
        )
        _fm = {f.get('key'): f.get('form') for f in forms_}
        _of = [_fm.get(k) or k.split('|')[1] for k in _old][:200]
        L += [
            line(
                f'**Suggestions from an earlier try ({len(_old):,} word form{"" if len(_old) == 1 else "s"}):** the last request to the AI brought no suggestion for '
                f'{"it" if len(_old) == 1 else "them"}, so the one from an earlier try was kept. '
                + ' · '.join(
                    f'{"Made" if i == 0 else "made"} by `{m}`{"" if same else " with earlier instructions"}'
                    + (f' ({c:,})' if len(_by) > 1 else '')
                    for i, ((m, same), c) in enumerate(_by.most_common())
                )
                + '.',
                entry=False,
            ),
            line(
                ('The first 200: ' if len(_old) > 200 else '') + ' · '.join(f'"{excerpt(x)}"' for x in _of), entry=False
            ),
            '',
        ]
    res_ = langresult_.read(lp_, lang_log)  # review 25: what the executor tagged, per word form (exact

    def _res(i, f):
        return res_['forms'].get(f.get('key') or f'form{i}') if res_['exact'] else None  #   from a record that says so)

    def _tagged_n(i, f):
        e = _res(i, f)
        if e is not None:
            return len(e['tagged'])
        return (
            len(f['picked']) if isinstance(f.get('picked'), list) else f.get('places') or 0
        )  # review 21 L2: chosen places only

    tagged_ok_ = (
        [(i, f) for i, f in tagged_ if _tagged_n(i, f) > 0] if res_['exact'] else tagged_
    )  # a form with nothing tagged is not "Tagged"
    by_lang = collections.Counter()
    for i, f in tagged_ok_:
        by_lang[f['lang']] += _tagged_n(i, f)
    if by_lang:
        L += (
            ['| Language | Word forms | Places |', '|---|---:|---:|']
            + [
                line(f'| {LT.name(k) or k} | {sum(1 for _, f in tagged_ok_ if f["lang"] == k)} | {v} |', entry=False)
                for k, v in by_lang.most_common()
            ]
            + ['']
        )
    _rs = res_['rule_spans'] if res_['exact'] else {}
    if _rs:  # review 25 D: the fixed rule's own runs, not word forms
        L += [
            line(
                f'Runs of {({"kana": "kana", "hangul": "Hangul"}).get(sc, sc)} tagged {LT.name(lg) or lg} by the fixed rule: {n:,}',
                entry=False,
            )
            for lg, by in sorted(_rs.items(), key=lambda x: -sum(x[1].values()))
            for sc, n in sorted(by.items(), key=lambda x: -x[1])
        ] + ['']
    if exempt_:
        L += [
            line(
                'Left untagged by the AI: '
                + ' · '.join(
                    f'{c} {({"name": "names", "english": "part of English", "indeterminate": "not words of a known language", "unsure": "not sure", "varies": "mixed"}).get(w, w or "no answer")}'
                    for w, c in exempt_.most_common()
                )
                + ' (Latin script: no decision needed).',
                entry=False,
            ),
            '',
        ]
    noans_ = collections.Counter(
        f.get('no_answer') for f in forms_ if f.get('no_answer') in NO_ANSWER_WORDS
    )  # #137: no AI answer, by reason
    if noans_:
        L += [
            line(
                f'**No AI answer ({sum(noans_.values())} word form{"" if sum(noans_.values()) == 1 else "s"}):** '
                + ' · '.join(
                    f'{NO_ANSWER_WORDS[k]} {forms_named([f.get("form") or "" for f in forms_ if f.get("no_answer") == k])}'
                    for k, c in noans_.most_common()
                )
                + '. A person decides each of these with no suggestion from the AI.',
                entry=False,
            ),
            '',
        ]
    if person_:
        L += [f'**Not tagged, for a person to decide ({len(person_)}):**', '']
        L += [
            line(
                f'- "{excerpt(f.get("form"))}"'
                + (f' (the PDF tags it "{f["current"]}")' if f.get('current') else '')
                + f' · {", ".join(pg(p) for p in sorted(pages_of_.get(i) or [])[:6])}',
                key=f'lang:person:{f.get("key")}',
                pages=sorted(pages_of_.get(i) or [])[:6],
            )
            for i, f in person_
        ]
        L.append('')
    for c_ in code_conflicts_:  # #227: every form with its pages, none left out
        L += [
            f"**Check the language of {len(c_['forms'])} word forms tagged {c_['name']}:** the AI's own explanations name {c_['says_name']} "
            f'({c_["named"]} of {c_["of"]}) and none names {c_["name"]}. The tags stay as the AI gave them until a person decides. '
            f'"Languages" on the review page changes the whole group at once.',
            '',
        ]
        L += [
            line(
                f'- "{excerpt(forms_[i].get("form"))}" · {", ".join(pg(p) for p in sorted(pages_of_.get(i) or []))}'
                + (f' · evidence: {excerpt(forms_[i]["evidence"])}' if forms_[i].get('evidence') else ''),
                key=f'lang:code:{c_["lang"]}:{forms_[i].get("key")}',
                pages=sorted(pages_of_.get(i) or []),
            )
            for i in c_['forms']
        ]
        L.append('')
    grp_code_ = [
        (i, f)
        for i, f in enumerate(forms_)
        if isinstance(f.get('group_approval'), dict) and f['group_approval'].get('button') == 'code_conflict'
    ]
    for (a_, b_), c in collections.Counter(
        (f['group_approval'].get('from'), f['group_approval'].get('lang')) for _, f in grp_code_
    ).items():
        fs_ = [
            (i, f)
            for i, f in grp_code_
            if (f['group_approval'].get('from'), f['group_approval'].get('lang')) == (a_, b_)
        ]
        L += [
            f'**Language decided by a person for {c} word forms together:** '
            + (
                f'the AI tagged them {LT.name(a_) or a_}; changed to {LT.name(b_) or b_}.'
                if a_ != b_
                else f"the AI's {LT.name(a_) or a_} is kept."
            )
            + f' {str(fs_[0][1]["group_approval"].get("evidence") or "").strip()}.',
            '',
        ]
    if lang_refused:
        L += [
            f"**Not placed by the pipeline ({lang_refused}):** the page and its text stay as they were; the words are read in the book's language.",
            '',
        ]
        places_ = [x for x in lang_log.get('refused_places') or [] if isinstance(x, dict)]
        for w, c in sorted((lang_log.get('refused') or {}).items(), key=lambda x: -x[1]):
            ps_ = by_page(
                [x for x in places_ if x.get('why') == w]
            )  # each place under its reason, as the record keeps it
            if w == langreq_.SPOKEN_WHY and ps_:  # round 40 (Patrick): which place, and what to expect
                try:
                    from lib import langboxes as _LB

                    _hd = _LB.spoken_roles(os.path.join(R, PDF), {(x.get('page'), x.get('mcid')) for x in ps_})
                except Exception:
                    _hd = {}
                _n = sum(1 for x in ps_ if _hd.get((x.get('page'), x.get('mcid'))))
                _where = 'a heading' if _n == len(ps_) else 'a heading or other text' if _n else 'text'
                L.append(
                    line(
                        f'- {c} place{"s are" if c != 1 else " is"} left untagged: '
                        + ', '.join(
                            ('the heading on ' if _hd.get((x.get('page'), x.get('mcid'))) else '') + pg(x.get('page'))
                            for x in ps_
                        )
                        + ('' if len(ps_) == c else f', and {c - len(ps_)} more')
                        + f'. The word is inside {_where} that has its own spoken text, which a '
                        'screen reader reads instead of the printed words, so a language tag would be ignored; the word is read in the language of the '
                        'text around it.',
                        entry=False,
                    )
                )
            else:
                L.append(
                    line(f'- {langresult_.WHY_WORDS.get(w, w)}: {c}', entry=False)
                )  # #223: the review page's words; the record keeps apply.py's
            shown_ = ps_[:LANG_REFUSED_SHOWN]
            L += [
                xl(
                    lambda X, x=x: '  - '
                    + (f'"{X(x["text"])}"' if (x.get('text') or '').strip() else 'a run whose words were not recorded')
                    + (f' ({LT.name(x["lang"]) or x["lang"]})' if x.get('lang') else '')
                    + f' · {pg(x.get("page"))}',
                    key=f'lang:refused:{x.get("page")}:{x.get("mcid")}:{i}',
                    pages=[x.get('page')],
                )
                for i, x in enumerate(shown_)
            ]
            more_, listed_ = c - len(shown_), len(ps_) - len(shown_)
            if more_ > 0:
                L.append(
                    line(
                        f'  - and {more_} more'
                        + (
                            ", listed in the run's record"
                            if listed_ == more_
                            else f"; the run's record lists {listed_} of them (it keeps the first 200 places)"
                            if listed_
                            else " (the run's record keeps only the first 200 places)"
                        ),
                        entry=False,
                    )
                )
        L.append('')
    nc_, nn_ = lang_log.get('names_converted') or [], lang_log.get('names_not_converted') or []  # review 08, M4
    if nc_:
        L += [
            f"**The PDF's language names, written as language codes ({sum(c['count'] for c in nc_):,} tags):** a language's name is not a "
            'language tag, so each is replaced by the code it names. Check that the words are in that language.',
            '',
        ]
        L += [
            line(
                f'- "{c["value"].strip()}" → {c["code"]} ({LT.name(c["code"]) or c["code"]}): {c["count"]:,} tag{"" if c["count"] == 1 else "s"}'
                + (' · e.g. ' + ', '.join(f'"{excerpt(x)}"' for x in c['samples'][:3]) if c.get('samples') else '')
                + (f' · {", ".join(pg(p) for p in sorted(c["pages"])[:4])}' if c.get('pages') else ''),
                key=f'lang:name:{c["value"].strip()}',
                pages=sorted(c.get('pages') or [])[:4],
            )
            for c in nc_
        ]
        L.append('')
    if nn_:
        L += [
            f'**Language names left for a person ({len(nn_)}):** the words under them look like another language, so they stay as written.',
            '',
        ]
        L += [
            line(
                f'- "{x["value"].strip()}" ({LT.name(x["code"]) or x["code"]}) on "{excerpt(x.get("text"))}": {x["why"]}'
                + (f' · {pg(x["page"])}' if x.get('page') else ''),
                key=f'lang:name-left:{x["value"].strip()}:{i}',
                pages=[x['page']] if x.get('page') else None,
            )
            for i, x in enumerate(nn_)
        ]
        L.append('')
    if haw_el_:
        L += [
            f'**Tagged Hawaiian by a fixed rule on pages read by the AI ({len(haw_el_)}):** whole lines and paragraphs whose words are '
            'Hawaiian in shape; the person who reads Hawaiian checks them with each page.',
            '',
        ]
        L += [
            line(
                f'- "{excerpt(e.get("text"))}" · {pg(e.get("page"))}',
                key=f'lang:haw:{e.get("page")}:{i}',
                pages=[e.get('page')],
            )
            for i, e in enumerate(haw_el_)
        ]
        L.append('')
    rule_ = [
        f for _, f in tagged_ if f.get('rule') == HR_.RULE and f.get('decided') != 'changed'
    ]  # #123 (H2): reading rule only, never dictionary rule
    grp_ = [
        (i, f)
        for i, f in tagged_
        if isinstance(f.get('group_approval'), dict)
        and f['group_approval'].get('button') not in ('code_conflict', 'pidgin')
    ]  # #124: approved with a group-approval button
    if rule_:
        L += [
            line(
                f'Decided by the reading printed beside the characters at every place, not by the AI: {len(rule_)} word form'
                f'{"" if len(rule_) == 1 else "s"} in Han characters ('
                + ', '.join(
                    f'{LT.name(k) or k} {v}' for k, v in collections.Counter(f['lang'] for f in rule_).most_common()
                )
                + "); a person decides each on the review page, like the AI's.",
                entry=False,
            ),
            '',
        ]
    if grp_:
        by_btn = collections.Counter(f['group_approval'].get('button') for _, f in grp_)
        L += [
            f'**Approved in a group approval ({len(grp_)} word forms):** '
            + ' · '.join(
                f'{ {"all_shown": "Approve all on this page", "readings": "Approve forms with matching readings", "printed_reading": "Approve forms decided by their printed reading"}.get(b, b) }: {c}'
                for b, c in by_btn.most_common()
            ),
            '',
        ]
        L += [
            line(
                f'- "{excerpt(f.get("form"))}": {LT.name(f["group_approval"].get("lang") or f["lang"]) or f["lang"]}'
                f' · {({"all_shown": "Approve all on this page", "readings": "Matching Readings", "printed_reading": "Printed Reading"}).get(f["group_approval"].get("button"), "group approval")}'
                f' · {excerpt(f["group_approval"].get("evidence") or "")}'
                + (
                    f' · tagged at {len(f["picked"])} of its {f.get("places") or 0} places, chosen by the reviewer'
                    if isinstance(f.get('picked'), list)
                    else ''
                )  # round 21
                + f' · {", ".join(pg(p) for p in sorted(pages_of_.get(i) or [])[:4])}',
                key=f'lang:group:{f.get("key")}',
                pages=sorted(pages_of_.get(i) or [])[:4],
            )
            for i, f in grp_
        ]
        L.append('')

    def _done(i, f):  # review 25 D: the places tagged, the rest apart
        e = _res(i, f)
        if e is None:
            return (
                (
                    f' · tagged at {len(f["picked"])} of its {f.get("places") or 0} places, chosen by the reviewer'
                    if isinstance(f.get('picked'), list)  # round 18
                    else f' · {f.get("places") or 0} place{"" if f.get("places") == 1 else "s"}'
                ),
                sorted(pages_of_.get(i) or [])[:4],
            )
        n, left, rule = len(e['tagged']), len(e['refused']), len(e['rule'])
        words = (
            f' · tagged at {n} of its {(f.get("places") or 0) - len(e["joined"])} places, chosen by the reviewer'
            if isinstance(f.get('picked'), list)
            else f' · {n} place{"" if n == 1 else "s"} tagged'
        )
        pt = list(e['part'].values())  # review 27 A: a place #172 split, some pieces refused
        if pt:
            words += (
                f' ({len(pt)} in part: '
                + ', '.join(f'{x["tagged"]} of {x["of"]} words' for x in pt[:3])
                + (' …' if len(pt) > 3 else '')
                + ')'
            )
        words += (f', {left} left untagged' if left else '') + (
            f', {rule} inside runs the fixed rule tags' if rule else ''
        )
        return words, sorted({e['pages'][p] for p in e['tagged']})[:4]

    tagged_listed_ = [
        (i, f) for i, f in tagged_ok_ if not (f.get('rule') == 'dictionary' and not f.get('dict_override'))
    ]  # #162 (H2): omit non-overridden dictionary-rule forms from per-form bullets
    sugg_ = collections.defaultdict(list)  # #227 (291): the Pidgin fold's approvals, one line per person
    for _, f in tagged_listed_:
        if langreq_.suggested(f) and f.get('decided') != 'changed':
            sugg_[f['suggested'].get('by') or ''].append(f)
    for who_, fs_ in sorted(sugg_.items()):
        L += [
            line(
                f'**{len(fs_)} word form{"" if len(fs_) == 1 else "s"} tagged as Pidgin{f" by {who_}" if who_ else " by a person"}:** the AI left '
                f'{"it" if len(fs_) == 1 else "them"} untagged, but its explanation describes {"it" if len(fs_) == 1 else "them"} as Pidgin. '
                f'The tag was suggested from that explanation and approved on the review page.',
                entry=False,
            ),
            '',
        ]
    if tagged_listed_:
        L += [f'**Tagged ({len(tagged_listed_)} word forms):**', '']
        L += [
            line(
                f'- "{excerpt(f.get("form"))}": {LT.name(f["lang"]) or f["lang"]}'
                + (' (changed by the reviewer)' if f.get('decided') == 'changed' else '')
                + (
                    (
                        ' (added by a person'
                        + (f', {(f.get("added") or {})["by"]}' if (f.get('added') or {}).get('by') else '')
                        + ')'
                    )
                    if f.get('decided') == 'added'
                    else ''
                )  # #176 round 08 item 13
                + (
                    ' (by the reading printed beside it)'
                    if f.get('rule') == HR_.RULE and f.get('decided') != 'changed'
                    else ''
                )
                + (
                    ' (override of the dictionary rule)'
                    if f.get('rule') == 'dictionary' and f.get('dict_override')
                    else ''
                )
                + (
                    " (suggested from the AI's explanation)"
                    if langreq_.suggested(f) and f.get('decided') != 'changed'
                    else ''
                )  # #227 (291)
                + (
                    ' (group approval)'
                    if isinstance(f.get('group_approval'), dict)
                    and f['group_approval'].get('button') != 'pidgin'
                    and f.get('decided') != 'changed'
                    else ''
                )
                + _done(i, f)[0]
                + f' · {", ".join(pg(p) for p in _done(i, f)[1])}',
                key=f'lang:{f.get("key")}',
                pages=_done(i, f)[1],
            )
            for i, f in tagged_listed_
        ]
        L.append('')
if n == 0:
    L.append('Nothing flagged.')

L += ['## What was changed', '', '| Change | Count |', '|---|---:|'] + [
    f'| {k} | {v} |' for k, v in (log.get('applied') or {}).items()
]
# #176 (line-end hyphens, checklist 3.3), those marked on scanned pages, and #177 (words split inside a line)
L += hyphenlines.hyphen_line(log.get('hyphens') or {}, ver.get('hyphens') or {}, ver.get('scan_hyphens') or {})
L += hyphenlines.split_line(log.get('split_words') or {}, ver.get('split_words') or {})
if AQ_DONE and not AQ_OPEN:  # #227: nothing to check any more, so not among the numbered sections
    L += [
        '',
        f"## Alt text that repeats the page's printed text, decided by a person ({len(AQ_DONE)})",
        '',
        'These whole-page scans were kept as figures because the image holds more than text (a plate, a map, a photo page). '
        'Their alt text was written, and repeats words that the page prints. A screen reader may read those words twice, once in '
        "the alt text and once in the page's text.",
        '',
    ] + aq_done()[:-1]
L += [''] + REL.section_md(
    REL_DATA, record['document']['output_sha256'], PDF
)  # results in full once any is recorded (a reapply: this run's own)


# A list line with no page puts the page wording at the end ("- what, page: not on this tag"), never first, and identical
# lines of that kind are written once with a count. Lines that have a page are left exactly as they are.
def _tidy_no_page(lines):
    out, head = [], f'- {NO_PAGE}'
    for l in lines:
        if l.startswith(head + ': ') or l.startswith(head + ' ('):
            rest = l[len(head) :]
            label, rest = (
                (rest[2 : rest.index('):')] + ': ', rest[rest.index('):') + 3 :])
                if rest.startswith(' (') and '):' in rest
                else ('', rest[2:])
            )
            end = '.' if rest.endswith('.') else ''
            l = f'- {label}{rest[:-1] if end else rest}, {NO_PAGE}{end}'
        if l.endswith(NO_PAGE) or l.endswith(NO_PAGE + '.'):
            if out and (out[-1] == l or out[-1].startswith(l + ' (×')):
                prev = out.pop()
                n = int(prev[len(l) + 3 : -1]) if prev != l else 1
                l = f'{l} (×{n + 1})'
        out.append(l)
    return out


L = _tidy_no_page(L)
# Headings in Title Case (CLAUDE.md's capitalization rule, applied to review.md from 2026-11; the "# Remediation Review:"
# line is written so above, since it holds the file name). Anchors and section keys are lower case, so they don't change.
from lib.titles import title_case as _tc
from lib.sections import Line as _Line


def _title_heading(l):
    m = re.match(r'^(##+ )(\d+\. )?(.+)$', l)
    if not m:
        return l
    t = m.group(1) + (m.group(2) or '') + _tc(m.group(3))
    if type(l) is str or t == l:
        return t if type(l) is str else l
    out = _Line(t)
    for k in ('key', 'pages', 'scope', 'parts', 'full', 'entry', 'n_entries'):
        if getattr(l, k, None) is not None:
            setattr(out, k, getattr(l, k))
    return out


L = [_title_heading(l) for l in L]
# review.md as data: sections of items (record.json `sections`); review.md and review.html are both drawn from them.
# "Overview" is computed once from them (lib/glance.py), kept in record.json, and placed before the evidence line.
from lib import glance as G

record['glance'] = G.glance(
    record, None, PLAB, [h['page'] for h in han_shown], sections=to_sections(L), release=REL_DATA
)
at = next((k for k, l in enumerate(L) if l.startswith('Automated checks are evidence, not legal sign-off')), len(L))
L[at:at] = G.glance_md(record['glance'])
record['sections_version'] = SECTIONS_VERSION
record['sections'] = to_sections(L)
json.dump(record, open(os.path.join(R, 'record.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
md = '\n'.join(render_md(record['sections'])) + '\n'
open(os.path.join(R, 'review.md'), 'w', encoding='utf-8').write(md)
try:
    import report_html

    report_html.review_html(R, record, md, PLAB)
except Exception as e:
    print(f'note: review.html not written ({type(e).__name__}: {e})')
if he and (he.get('parent') or {}).get('run') and not FROM_RECORD:  # a hand-edited copy's first finish: the run it came
    try:  # from lists it as finished (#98); a re-apply changes nothing there
        import report_html

        report_html.refresh_page(he['parent']['run'])
    except Exception as e:
        print(f"note: the parent run's review.html not rebuilt ({type(e).__name__}: {e})")

# ------------------------------------------------------------------ the apply's moves, kept for the first Review again (#93)
# A run that applied the AI's own order has, in its apply log, what Review again's trial run would find: kept as
# _audit/dryrun.json (review/core.py keep_trial says why when it isn't), which the tidy below copies into reviews/_audit.
try:
    from review import core as RC

    print(
        RC.keep_trial(R, A, PDF, INPUT or os.path.join(R, '_intake', 'intake.pdf'), from_record=FROM_RECORD is not None)
    )
except Exception as e:
    print(f'figure moves and section moves not kept for a later review: {type(e).__name__}')

# ------------------------------------------------------------------ tidy
if lr_run and lr_run.get(
    'contexts'
):  # the words around each language form (#118): for a later review, beside the digest
    os.makedirs(os.path.join(R, 'reviews', '_audit'), exist_ok=True)
    json.dump(
        lr_run['contexts'],
        open(os.path.join(R, 'reviews', '_audit', 'language_contexts.json'), 'w', encoding='utf-8'),
        ensure_ascii=False,
    )
if lr_run and any(
    lr_run.get(k) for k in ('excluded', 'ocr_misreads', 'dictionary_rule')
):  # #162 (M4): kept for Review again (--reopen)
    os.makedirs(os.path.join(R, 'reviews', '_audit'), exist_ok=True)
    _lf = {k: lr_run[k] for k in ('excluded', 'ocr_misreads') if lr_run.get(k)}
    if isinstance(lr_run.get('dictionary_rule'), dict) and lr_run['dictionary_rule'].get('sample'):
        _lf['dictionary_sample'] = lr_run['dictionary_rule']['sample']
    with open(os.path.join(R, 'reviews', '_audit', 'language_filter.json'), 'w', encoding='utf-8') as _lff:
        json.dump(_lf, _lff, ensure_ascii=False)
if not KEEP:
    from review import sessions as RS  # the digest, fulltext and OCR word sheets stay, for a later review

    if rv:
        RS.keep_first(R, A)
    if os.path.exists(os.path.join(A, 'digest.json')):
        RS.keep_audit(R, A, wo_ai if rv and wo_ai is not None else wo, INPUT)
    for name in (
        'request.json',
        'response.json',
        'reply.txt',
        'run.json',
        'validation.json',
        'workorder.json',
        'passes.json',
        PDF + '.log.json',
        PDF + '.verify.json',
        'verify.txt',
        'error.txt',
        'timing.json',
        'timing_peak.json',
        'attempts.json',
        'workorder.ai.json',
        'review.json',
        'review_items.json',
        'review_decisions.json',
        'review_stop.json',
        'trial_lang.json',
        'page_reads_run.json',
        'language_run.json',
        'language_estimate.json',
        _aistatus.NAME,
        replay.PLAN,
        'language_retry_estimate.json',
        'page_reads_retry_estimate.json',
        os.path.join('_intake', 'reocr_stop_answer.json'),
    ):
        p = os.path.join(R, name)
        if os.path.exists(p):
            os.remove(p)
    if os.path.isdir(A) and os.path.exists(os.path.join(A, 'digest.json')):
        shutil.rmtree(A)
    if os.path.isdir(os.path.join(R, 'review_pages')):
        shutil.rmtree(os.path.join(R, 'review_pages'))  # page images: copies of book pages
print(
    f'review: {os.path.join(R, "review.md")} · record: {os.path.join(R, "record.json")}'
    + ('' if KEEP else ' · working files removed')
)
