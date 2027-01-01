#!/usr/bin/env bash
# Several books at once. Spends money without asking, so it only starts with AUTO=1.
#
#   AUTO=1 bash batch_api.sh <run-label> [folder | books.txt | file.pdf] …
#
#   nothing        every PDF under ../samples (all subfolders)
#   a folder       every PDF in that folder and its subfolders, e.g. ../samples/tagged
#                  (several folders, lists and PDFs can be given together)
#   books.txt      one book per line: <short-name> <path/to/file.pdf> [| <result name>.pdf]
#                  (paths may contain spaces; # starts a comment; relative paths count from the folder books.txt is in)
#   short names    the run folder: a folder holding a single PDF gives its folder name (samples/teika/x.pdf →
#                  teika); a folder holding several gives each file's name without .pdf
#   result name    <original file name>_remediated.pdf, unless a book list line names it after a |
#   --list-sha256=<SHA-256>   the app's batches: run the one book list given only if this is still its fingerprint. A list
#                  that changed after a person approved it starts nothing
#   --pdfs-sha256=<SHA-256>   beside it: the fingerprint of the listed PDFs themselves (lib/booklist.py content_fingerprint). A PDF replaced since
#                  then starts nothing, and each PDF is checked once more right before its own first paid step
#
#   JOBS=3           books processed at the same time (each needs about 0.5–1.5 GB of memory)
#   BATCH_MAX_USD=400 refuse to start if what the batch has spent plus what it could cost is higher (default: lib/costs.py). Every PDF
#                    gets a part of what is left of it and of the credit, and sends a second try only within that part
#   KEEP=1           keep each run's working files and every log
#   MODEL=<id>       any OpenRouter model id for every book in this batch (default: DEFAULT_MODEL in decide.py).
#                    The limits per AI request, per PDF and per batch hold for every model. One without a fixed price is refused
#   RETRY=1          reuse a label that already ran: only the books without a finished result run again (give the
#                    same folders/lists as the first time), then summary.md is rewritten for the whole batch. A reply
#                    that was cut off stays on record with its cost (the next attempt allows twice as much); a complete reply
#                    whose later step failed is reused free
#   FORCE_OCR=1, OCR_LANG=…, OCR=off, INTAKE=off   passed to every book's intake step (see run_api.sh)
#   PAGE_READS=1     read each PDF's scanned, mostly Hawaiian pages whole with the AI (off in a batch unless set; counted in
#                    BATCH_MAX_USD, and each PDF's own PAGE_READS_MAX_USD limit applies, default 25 from lib/costs.py)
#   REVIEW=1         every book stops after the AI's decisions for a person's review (the app's batches, #45 D2): summary.md
#                    lists it as waiting for review, and RETRY=1 never runs it again ("Finish review" in the app applies it)
#   SUMMARY_ONLY=1   no run, no cost: summary.md and summary.html written again from the batch's book folders (the app,
#                    after a book is applied or moved to the Trash); <run-label> only
#   ocr_langs.tsv    in the batch folder, <short name> <TAB> <OCR_LANG> [<TAB> <REOCR> <TAB> <KEEP_CJK_PAGES> [<TAB> <REOCR_PAGES>]] per line ("-" for
#                    none): that book's own OCR language (the app's answers to "Language of the Scanned Pages", #45 D4), and
#                    at intake's CJK stop REOCR=1, the pages read again (#227) or the pages kept (review 08 C6); a book not listed uses OCR_LANG
#   prompts.tsv      in the batch folder, <short name> <TAB> <prompt file> per line (#227, 130b's paired test): that run's own work-order
#                    prompt (a bare name is taken from prompts/), passed to run_api.sh as WORKORDER_PROMPT; one batch, one
#                    BATCH_MAX_USD across every run. Checked before any estimate: an unknown name or file, or a run of the batch
#                    the file does not list, stops the batch
#   ASK_LANG=1       passed to run_api.sh: a book with pages to OCR and no OCR language stops before intake, and is
#                    listed as needing a language (run_api.sh exit 4)
#   FROM=<label>     no AI requests: reuse each book's Claude reply saved in an earlier record.json, from the batch
#                    runs/batches/<label>/<name>/ or the single run runs/<name>/<label>/ (free re-run after
#                    pipeline changes); skips the cost step
#   REPLAY_MODE=compare   with FROM=: the code has changed what the AI would be shown (the audit). Saved answers are used
#                    only where they still fit, and each book's review.md lists what changed, what was left out and what
#                    has no answer. Without it a FROM= rerun stops at such a book (exact: docs/batch-runs.md)
#
# Everything goes in ../runs/batches/<run-label>/: summary.md and one folder per book.
# 1. intake (untagged books: OCR where needed, auto-tag; local, no cost), then audits every book and adds up what it
#    could cost (no model); stops if that exceeds BATCH_MAX_USD or your credit. A book flagged at intake (e.g. an
#    unusable text layer without FORCE_OCR=1) is not sent; summary.md lists it with the reason
# 2. runs every book (AUTO=1 run_api.sh, reusing the audits), JOBS at a time
# 3. prints the summary and saves it as summary.md. A book's log is kept only if that book failed
# summary.md is also written when the batch stops early or is interrupted, and RETRY=1 on a batch whose books have
# all finished just rewrites it (no cost). A missing library stops the batch before any paid call.
set -euo pipefail
unset CDPATH REPLY LANG_REPLY PAGES_REPLY AI_RETRY REPLAY_REQUIRED  # no caller's saved step belongs to every book
if [[ -n ${FROM:-} ]]; then unset DECIDE ESTIMATE; fi
[[ -n ${AUTO:-} || -n ${SUMMARY_ONLY:-} ]] || { echo "batch runs call the API without asking: start with  AUTO=1 bash batch_api.sh <run-label> [folder | books.txt] …"; exit 1; }
[[ -z ${SAVED_REPLY_ONLY:-} ]] || { echo "SAVED_REPLY_ONLY finishes one book from its saved reply: run that book alone (SAVED_REPLY_ONLY=1 RUN_DIR=… bash run_api.sh <the book> <name> <run name>), not a batch"; exit 1; }
[[ -z ${KEEP_CJK_PAGES:-} ]] || { echo "KEEP_CJK_PAGES names pages of one book: run that book alone (KEEP_CJK_PAGES=… bash run_api.sh <the book> <name> <run name>), not a batch"; exit 1; }
[[ -z ${REOCR_PAGES:-} ]] || { echo "REOCR_PAGES names pages of one book: run that book alone (REOCR_PAGES=… OCR_LANG=… bash run_api.sh <the book> <name> <run name>), or list it in ocr_langs.tsv"; exit 1; }
LABEL=${1:?run label used for every book, e.g. batch1}; shift
SOURCES=(); LIST_SHA=; PDFS_SHA=
for arg in "$@"; do
  case $arg in
    --list-sha256=*) LIST_SHA=${arg#--list-sha256=}
      [[ $LIST_SHA =~ ^[0-9a-f]{64}$ ]] || { echo "--list-sha256 is the SHA-256 of the book list: 64 digits and letters a-f"; exit 1; } ;;
    --pdfs-sha256=*) PDFS_SHA=${arg#--pdfs-sha256=}
      [[ $PDFS_SHA =~ ^[0-9a-f]{64}$ ]] || { echo "--pdfs-sha256 is the SHA-256 of the listed PDFs: 64 digits and letters a-f"; exit 1; } ;;
    *) SOURCES+=("$arg") ;;
  esac
done
START_DIR=$(pwd)
abs_path() { python3 -c 'import os,sys; print(os.path.abspath(sys.argv[1]))' "$1"; }   # as in run_api.sh
for v in RUNS_DIR COST_HISTORY; do               # a relative one is taken from where the batch runs (#144)
  [[ -z ${!v:-} ]] || printf -v "$v" '%s' "$(abs_path "${!v}")"
done
cd "$(dirname "$0")"; HERE=$(pwd)
python3 -c 'import pikepdf, pdfplumber, pypdfium2, PIL, fontTools.ttLib, numpy' 2>/dev/null || {   # stop before any audit or paid call
  echo "missing Python libraries in $(command -v python3): from pipeline/, run  python3 -m pip install -r requirements.txt"; exit 1; }
if [[ -z ${SUMMARY_ONLY:-} ]]; then VERA=$(python3 vera.py --check) || {
  echo "$VERA"; echo "veraPDF is needed for the WCAG checks: bash verapdf/install.sh (see README), or run with VERAPDF=off to skip them"; exit 1; }; fi
export RUNS_DIR=${RUNS_DIR:-$(cd .. && pwd)/runs}
JOBS=${JOBS:-3}; MAX=${BATCH_MAX_USD:-$(python3 -c "from lib import costs; print(costs.DEFAULT_LIMITS['per_batch_usd'])")}
# #220: JOBS books run at once, so the language step sends more than 16 at once only within 96 across them (BOOKS_AT_ONCE,
# read by lib/aisend.py language_cap). Set here, whatever the caller's environment says. Tesseract's readings and the page work in
# several processes need no number here: the books share the places of lib/places.py.
export BOOKS_AT_ONCE=$JOBS
export COST_HISTORY=${COST_HISTORY:-$RUNS_DIR/.cost-history.jsonl}
B=$RUNS_DIR/batches/$LABEL
if [[ -n ${SUMMARY_ONLY:-} ]]; then [[ -d $B ]] || { echo "no batch $LABEL in $RUNS_DIR/batches"; exit 1; }
elif [[ -z ${RETRY:-} ]] && { [[ -f $B/summary.md ]] || compgen -G "$B/*/record.json" > /dev/null; }; then
  echo "$B already holds a batch: choose another run label, or add RETRY=1 to rerun only the books that did not finish"; exit 1
fi
[[ $JOBS =~ ^[1-9][0-9]*$ ]] || { echo "JOBS must be a whole number from 1: $JOBS"; exit 1; }
[[ $MAX =~ ^[0-9]+([.][0-9]+)?$ ]] || { echo "BATCH_MAX_USD must be a number of dollars: $MAX"; exit 1; }
now() { python3 -c 'import time; print(f"{time.time():.2f}")'; }
T0=$(now); STARTED=$(date '+%Y-%m-%d %H:%M')
DEFAULT_MODEL=$(python3 -c "import re; print(re.search(r\"^DEFAULT_MODEL = '([^']+)'\", open('decide.py').read(), re.M).group(1))")
export MODEL=${MODEL:-}
export PAGE_READS=${PAGE_READS:-off}   # page readings (#49) are off in a batch unless PAGE_READS=1 or all
export LANG_TAGS=${LANG_TAGS:-off}     # the language step (#118) is off in a batch unless LANG_TAGS=on (a FROM= rerun still applies saved decisions)
if [[ $LANG_TAGS == off || $LANG_TAGS == 0 || $LANG_TAGS == no ]]; then   # Patrick, 2026-11-14: said at the start of every such batch
  echo "Language tags are off for this batch: books with words in other languages will read 'Language Tags: Not Done' and can't be Ready. Add LANG_TAGS=on to include them."
fi

# ---- summary.md: written at the end, when a RETRY finds nothing left to run, and when a batch stops early
SUMMARY_DONE=; RUNNING=; FAILED_AT=
case ${REPLAY_MODE:-exact} in exact|compare) ;; *) echo "REPLAY_MODE is exact or compare, not \"$REPLAY_MODE\""; exit 1 ;; esac
AGAIN="${FROM:+FROM=$FROM }${REPLAY_MODE:+REPLAY_MODE=$REPLAY_MODE }${MODEL:+MODEL=$MODEL }AUTO=1 bash batch_api.sh $LABEL"
if [[ ${#SOURCES[@]} -gt 0 ]]; then AGAIN="$AGAIN$(printf ' %q' "${SOURCES[@]}")"; fi
write_summary() {
  local WALL CREDIT
  WALL=$(python3 -c "print($(now)-$T0)"); CREDIT=
  [[ -n ${SUMMARY_ONLY:-} ]] || CREDIT=$(python3 decide.py --credit 2>/dev/null || true)
python3 - "$LISTS/books.tsv" "$LISTS/todo.tsv" "$B" "$LABEL" "$WALL" "$CREDIT" "$AGAIN" "$STARTED" "${SUMMARY_ONLY:-}" "${SPENT_BEFORE:-}" <<'PY'
import sys, json, os, collections, urllib.parse
from lib import origin, costread, costs, damage, verarules     # the AI call's real cost per page, also for a reused reply (11.5)
books, todo, B, label, wall, credit, again, started, only, before = sys.argv[1:11]; wall = float(wall)
rate_limited = False
def fmt(s): return f'{s:.0f}s' if s < 60 else f'{int(s // 60)}m {s % 60:02.0f}s'
def load(p): return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else None
ran = {l.split('\t')[0] for l in open(todo)}             # books run by this command (the others finished earlier)
L = [f'# Batch {label}', '', '| Book | Status | Intake | Pages | AI cost | AI request $/page | Time | Checks flagged | WCAG rules (veraPDF) | Result |', '|---|---|---|---:|---:|---:|---:|---:|---|---|']
done_pages = 0
def intake_of(R):
    j = load(os.path.join(R, '_intake', 'intake.json')) or {}
    return j, (j.get('summary') or ('not run' if not j else j.get('status') or 'not recorded')).replace('|', '/')
total = wasted = 0.0; lost = False; done = n = 0; starts = []; failed = []; flagged = []; waiting = []; needs_lang = []
call_cost = 0.0; call_pages = 0                       # the AI calls' own cost (the original call's for a reused reply)
models, prompts, runs_at, skipped = collections.Counter(), collections.Counter(), [], {}      # skipped: rules veraPDF could not run, by the book's row
for line in open(books):
    name = line.split('\t')[0]; R = os.path.join(B, name); n += 1; cell = name.replace('|', '\\|')      # a "|" would end the table's cell
    found = costread.read(R); rec = found.record          # without what can't be read of its costs
    run = (rec.get('run') if rec else found.parts['run']) or {}      # not finished: a paid call may still have happened
    paid = costs.actual(R)                                # every AI step's money (lib/costs.py, as the app and the limit count it), cut-off attempts once
    lost = lost or not found.whole; spent = paid['usd']; wasted += paid['earlier_usd']; total += spent
    if not rec and run.get('finish_reason') == 'length' and not (run.get('response_from') and not run.get('own_reply')):
        wasted += (run.get('usage') or {}).get('cost_usd') or 0
    if run.get('model'): models[run['model']] += 1
    if run.get('prompt_file'): prompts[f'`{run["prompt_file"]}` ({run.get("prompt_sha256") or "hash not recorded"})'] += 1
    if run.get('started'): runs_at.append(run['started'])
    if name in ran:                                       # the credit seen before its calls, for the credit line
        c0 = (run.get('estimate') or {}).get('credit_available_usd')
        if c0 is not None: starts.append(c0)
    cost = f'${spent:.3f}' if found.whole else f'at least ${spent:.3f}' if spent else costs.COST_NOT_KNOWN
    ij, intake = intake_of(R)
    if not rec:
        if ij.get('status') == 'stopped':                 # flagged at intake: not sent to the model, nothing spent
            flagged.append(name); L.append(f'| {cell} | **flagged at intake**: {ij.get("summary", "").replace("|", "/")} | stopped | | | | | | |'); continue
        if os.path.exists(os.path.join(R, 'workorder.ai.json')):   # REVIEW=1: stopped for a person's review, never a failure
            waiting.append(name)
            L.append(f'| {cell} | **waiting for review**: nothing applied yet | {intake if ij else ""} | | {cost if spent or not found.whole else ""} | | | | | |'); continue
        if (lambda d: d.get('needs_ocr') and d.get('ask', True))(load(os.path.join(R, '_intake', 'languages.json')) or {}) and not ij:   # ASK_LANG=1: stopped before intake
            needs_lang.append(name); L.append(f'| {cell} | **needs a language**: pages to OCR, no OCR language given | | | | | | | | |'); continue
        failed.append(name)
        if ij.get('status') == 'failed': why = f'**failed at intake**: {(ij.get("summary") or "")[:90].replace("|", "/")}'
        elif run.get('finish_reason') == 'length':
            mt = (run.get('estimate') or {}).get('max_tokens')
            why = f'**failed**: reply cut off at {mt:,} tokens' if mt else '**failed**: reply cut off'
        elif run.get('error'):                            # OpenRouter refused or failed the call
            er = run['error']; code = str(er.get('code'))
            if code == '429': rate_limited = True; why = '**failed**: OpenRouter 429, model rate-limited' + ('' if spent > paid['earlier_usd'] or not found.whole else ' (nothing charged)')
            else: why = f'**failed**: OpenRouter {code}: {(er.get("message") or "")[:70].replace("|", "/")} (see `{cell}.log`)'
        elif not run and not os.path.exists(os.path.join(B, f'{name}.log')): why = '**not finished**: the batch stopped before this book ran'
        else: why = f'**failed**: see `{cell}.log`'
        L.append(f'| {cell} | {why} | {intake if ij else ""} | | {cost if spent or not found.whole else ""} | | | | | |'); continue
    done += 1
    t = sum((rec.get('timing_seconds') or {}).values())
    rv = open(os.path.join(R, 'review.md'), encoding='utf-8').read()
    checks = sum(1 for l in rv.splitlines() if l.startswith('|') and '**CHECK**' in l)
    pages = rec['document']['pages'] or 0; done_pages += pages
    ai = origin.summary(rec)
    if found.whole and ai['cost_usd'] is not None and pages: call_cost += ai['cost_usd']; call_pages += pages      # only a whole cost has one per page
    per_page = 'not known' if not found.whole else origin.money(ai['cost_per_page_usd']) if ai['cost_per_page_usd'] is not None else 'not recorded'
    vb, va = ((rec.get('verapdf') or {}).get(k) or {} for k in ('before', 'after')); skipped[len(L)] = len(verarules.not_run(va))
    if verarules.comparable(vb, va):          # WCAG rules only
        wb, wa = ([r for r in v['rules'] if r.get('scope') == 'wcag'] for v in (vb, va))
        new_ = sum(1 for r in wa if r['id'] not in {x['id'] for x in wb})
        ua = f'{len(wb)} → {len(wa)}' + (f' (**{new_} new**)' if new_ else '')
    elif verarules.ran(vb) and verarules.ran(va): ua = f'{sum(1 for r in va["rules"] if r.get("scope") == "wcag")} (original not compared)'   # two sets of rules
    else: ua = 'not run'
    dash = f' · [dashboard]({urllib.parse.quote(name)}/review.html)' if os.path.exists(os.path.join(R, 'review.html')) else ''
    L.append(f'| {cell} | done | {intake} | {pages} | {cost} | {per_page} | {fmt(t)} | {checks} | {ua} | `{cell}/{(rec["document"].get("output") or "").replace("|", chr(92) + "|")}`{dash} |')
for i, k in skipped.items():                             # on each row when the books differ
    if (own := verarules.own_note(k, skipped.values())): L[i] = f' · {own} | `'.join(L[i].rsplit(' | `', 1))
def each_(c): return ', '.join(f'{k}' + (f' ×{v}' if len(c) > 1 else '') for k, v in c.items()) or 'not recorded'
shown = load(os.path.join(B, '.shown.json'))             # what was agreed before sending (step 1); none on a FROM= rerun
span = sorted({r[:16].replace('T', ' ') for r in runs_at})
L[1:1] = ['', f'Batch started {started}' + (f' (books run from {span[0]} to {span[-1]})' if len(span) > 1 else '')
          + f' · model {", ".join(f"`{k}`" + (f" ×{v}" if len(models) > 1 else "") for k, v in models.items()) or "not recorded"}'
          + f' · prompt {each_(prompts)}', '', '[Open the batch dashboard](summary.html): ready to ship, needs a person and veraPDF per book, sortable']
L += ['', f'{done} of {n} books done' + (f' · {len(flagged)} flagged at intake (not sent)' if flagged else '')
      + (f' · {len(waiting)} waiting for review' if waiting else '') + (f' · {len(needs_lang)} needing a language' if needs_lang else '')
      + (f' · Total Cost: {costs.shown_words(B, shown)}' if shown else f' · AI cost ${total:.3f}' + (f', {costs.NOT_ALL_READ}' if lost else '') + (f' (includes ${wasted:.3f} for replies that were cut off)' if wasted else ''))
      + (f' · AI requests {origin.money(call_cost / call_pages)} per page over {call_pages:,} pages (the original request\'s cost for a reused reply)' if call_pages else '')
      + f' · wall time {fmt(wall)}', '']
# OpenRouter's balance can lag behind new calls, so also work it out: credit seen before the calls minus what they cost
live = float(credit.split()[0]) if credit.strip() else None
up_to, note = ('up to ', f' ({costs.KEY_LIMIT_NOTE})') if costs.KEY_LIMIT_NOTE in credit else ('', '')      # the key's limit alone: the account may hold less
new_spend = costs.batch_spent(B)['usd'] - float(before) if before else 0.0      # what this command spent, on every AI step
worked = max(starts) - new_spend if starts else None
if worked is not None and (live is None or worked < live - 0.005):
    L.append(f'Credit left: {up_to}${worked:.2f}' + ('' if live is None else f' (OpenRouter still shows ${live:.2f}; it catches up within a minute or so)') + note)
elif live is not None: L.append(f'Credit left: {up_to}${live:.2f}{note}')
elif only: L.append('Credit left: not checked (the summary was written again without a run)')
else: L.append('Credit left: could not check (no key, OpenRouter unreachable, or no limit on a key billed to a provider account)')
if (tr := costs.trash_line(B, bool(shown))): L.append(tr)      # PDFs a person moved to the Trash from the app (#45 D8): their spend stays shown
harm = damage.batch_costs(B, terminal=True) if costs.batch_unreadable(B) else None
if harm: L += ['', f'**{harm.heading}:** {harm.text}']
L.append('')
if failed and not harm:                                  # it would be refused
    jobs = 'JOBS=1 ' if rate_limited else ''
    L += [f'To run only the {len(failed)} unfinished book(s) again, from pipeline'
          + (' (wait a few minutes first: the model was rate-limited)' if rate_limited else '') + ':', '', f'    RETRY=1 {jobs}{again}', '']
L += [f'Results are relative to {B}/', '',
      'Checks flagged = rows marked CHECK in each review.md. Open the review.md of any book with flags before running PAC.',
      'WCAG rules = veraPDF\'s WCAG 2.2 machine-check rules failing on the original → on the result; "new" = rules the result fails and the original passed.'
      + (f' {note_}' if (note_ := verarules.batch_note(skipped.values())) else '')]
if flagged:
    L += ['', 'Flagged at intake = stopped before any model call; `<book>/_intake/intake.json` has the measurements. '
          'For an unusable text layer, FORCE_OCR=1 with RETRY=1 OCRs every page instead (page images + OCR text).']
out = os.path.join(B, 'summary.md'); open(out, 'w', encoding='utf-8').write('\n'.join(L) + '\n')
print('\n'.join(L[2:]))
print(f'\nsaved: {out}')
PY
  python3 report_html.py --summary "$B" > /dev/null || echo "note: summary.html not written"
  SUMMARY_DONE=1
}
tidy() {   # the book lists and copied replies were only working files
  [[ -n ${KEEP:-} ]] || rm -f "$B/books.tsv" "$B/todo.tsv" "$B"/*.reply.txt "$B"/*.reply.txt.meta.json "$B"/*.reply.txt.passes.json "$B"/*.language.json "$B"/*.reply.txt.pages.json
}
finish() {
  local rc=$?; trap - EXIT
  if [[ $rc != 0 ]]; then echo; echo "batch stopped (exit $rc)${FAILED_AT:+ at $FAILED_AT}" >&2; fi
  if [[ -n $RUNNING && -z $SUMMARY_DONE ]]; then echo "writing summary.md for what did finish"; write_summary || true; fi
  [[ -z $RUNNING ]] || tidy
  [[ -z $NEW_LISTS ]] || rm -rf "$NEW_LISTS"
  exit $rc
}
# LISTS: where books.tsv, todo.tsv and the replies of a FROM= start are. A folder of this start's own until every check has passed, so that a start
# that is refused leaves the batch's files as they were; then the batch's folder
NEW_LISTS=
trap finish EXIT
LINE_END=$'\n'
trap 'FAILED_AT="line $LINENO: ${BASH_COMMAND%%$LINE_END*}"' ERR   # its first line: a Python part would print all its code after the message
trap 'exit 130' INT TERM
NEW_LISTS=$(mktemp -d "${TMPDIR:-/tmp}/batch-lists.XXXXXX"); LISTS=$NEW_LISTS
keep_lists() {
  mkdir -p "$B"; cp "$NEW_LISTS/books.tsv" "$NEW_LISTS/todo.tsv" "$B/"; LISTS=$B
}

if [[ -n ${SUMMARY_ONLY:-} ]]; then             # no run, no cost: summary.md and summary.html from the book folders (#45)
  KEEP=1
  if [[ -s $B/books.tsv ]]; then cp "$B/books.tsv" "$LISTS/books.tsv"   # an empty one was left by a start that was refused, before 2026-12-31
  else
    for d in "$B"/*/; do
      d=${d%/}; n=$(basename "$d")
      [[ $n != *[$'\t\n\r']* ]] || { echo "note: a folder of this batch isn't in the summary, because its name has a tab or a line break: $(printf '%q' "$n")" >&2; continue; }
      if [[ -f $d/record.json || -f $d/run.json || -f $d/workorder.ai.json || -f $d/_intake/intake.json || -f $d/_intake/languages.json ]]; then printf '%s\t-\t-\t-\n' "$n"; fi
    done > "$LISTS/books.tsv"
  fi
  : > "$LISTS/todo.tsv"
  RUNNING=1; write_summary > /dev/null
  echo "summary written again: $B/summary.md"; exit 0
fi

# ---- the book list → books.tsv (name <TAB> absolute path <TAB> result name, or - for the default <TAB> SHA-256 of the approved file, or -)
python3 - "$START_DIR" "$HERE/../samples" "$LIST_SHA" "$PDFS_SHA" "$B" ${SOURCES[@]+"${SOURCES[@]}"} > "$LISTS/books.tsv" <<'PY'
import sys, os, re
sys.path.insert(0, os.getcwd())
from lib import booklist, sendcheck
start, samples, approved, pdfs, B, sources = sys.argv[1], sys.argv[2], sys.argv[3] or None, sys.argv[4], sys.argv[5], sys.argv[6:] or [sys.argv[2]]
def stem(p): return re.sub(r'[^A-Za-z0-9_-]+', '_', os.path.splitext(os.path.basename(p))[0])
books = []
def from_folder(root):
    for d, subs, files in sorted(os.walk(root)):
        subs.sort()
        pdfs = sorted(f for f in files if f.lower().endswith('.pdf'))
        for f in pdfs:
            name = re.sub(r'[^A-Za-z0-9_-]+', '_', os.path.basename(os.path.normpath(d))) if len(pdfs) == 1 and os.path.normpath(d) != os.path.normpath(root) else stem(f)
            books.append((name, os.path.join(d, f), '-'))
def from_list(lst):
    try: books.extend(booklist.read(lst, approved))
    except ValueError as e: sys.exit(str(e))
if (approved or pdfs) and (len(sources) != 1 or sources[0].lower().endswith('.pdf') or not os.path.isfile(os.path.join(start, sources[0]))):
    sys.exit(f'{"--list-sha256" if approved else "--pdfs-sha256"} goes with one book list: ' + ', '.join(sources))
for src in sources:
    p = src if os.path.isabs(src) else os.path.normpath(os.path.join(start, src))
    if os.path.isdir(p): from_folder(p)
    elif p.lower().endswith('.pdf'): books.append((stem(p), p, '-'))
    elif os.path.isfile(p): from_list(p)
    else: sys.exit(f'not a folder, PDF or book list: {src}')
books = [(n, os.path.abspath(p), o) for n, p, o in books]
try:                                             # each is a field of the lists below, and the run's own language a field of that file
    booklist.usable(books)
    if os.path.exists(ocr := os.path.join(B, 'ocr_langs.tsv')): booklist.ocr_languages(ocr)
except (ValueError, OSError) as e: sys.exit(str(e))
names = [n for n, _, _ in books]
dups = {n for n in names if names.count(n) > 1}
missing = [p for _, p, _ in books if not os.path.isfile(p)]
if dups: sys.exit(f'duplicate short names: {", ".join(sorted(dups))} (use a book list to name them)')
if missing: sys.exit('no such PDF: ' + '; '.join(missing))
if not books: sys.exit('no PDFs found in: ' + ', '.join(sources))
try: shas = sendcheck.approved_pdfs([(n, p) for n, p, _ in books], pdfs, B) if pdfs else ['-'] * len(books)
except (ValueError, OSError) as e: sys.exit(str(e))
for (n, p, o), sha in zip(books, shas): print(f'{n}\t{p}\t{o}\t{sha}')
PY
N=$(wc -l < "$LISTS/books.tsv" | tr -d ' ')
: > "$LISTS/todo.tsv"                              # the books still to run (all of them, unless RETRY=1 finds finished ones)
while IFS=$'\t' read -r name rest; do
  if [[ -f $B/$name/record.json ]]; then echo "  · $name: already finished, skipped"
  elif [[ -f $B/$name/workorder.ai.json ]]; then echo "  · $name: waiting for review, skipped (\"Finish review\" applies it)"   # REVIEW=1: never run again
  else printf '%s\t%s\n' "$name" "$rest" >> "$LISTS/todo.tsv"; fi
done < "$LISTS/books.tsv"
TODO=$(wc -l < "$LISTS/todo.tsv" | tr -d ' ')
if [[ $TODO == 0 ]]; then
  echo "every book in batch $LABEL has already finished: nothing to run; summary.md is rewritten"
  keep_lists; RUNNING=1; echo; echo "summary"; write_summary; exit 0
fi
echo "Batch $LABEL: $TODO of $N books to run, $JOBS at a time, model $( [[ -n ${FROM:-} ]] && echo "as recorded under $FROM" || echo "${MODEL:-$DEFAULT_MODEL}") → $B/"
cut -f1 "$LISTS/todo.tsv" | sed 's/^/  · /'

# run one step for every book, JOBS at a time; each book's output goes to its own log
each() {   # each <step: estimate|run>
  tr '\t' '\0' < "$LISTS/todo.tsv" | tr '\n' '\0' | xargs -0 -n 4 -P "$JOBS" bash -c '
    name=$1; pdf=$2; s=$(date +%s); approved=()
    # four fields, none empty, and the SHA-256 whenever the batch was given one: else a PDF could be sent that nobody approved
    if [[ $# != 4 || -z $name || $pdf != /* || -z $3 ]] || ! [[ $4 =~ ^[0-9a-f]{64}$ || ( $4 == - && -z $PDFS_SHA ) ]]; then
      echo "  ✗ ${name:-?}: not started: its line in the list of this batch is damaged"; exit 255
    fi
    if [[ $3 == - ]]; then unset OUT; else export OUT=$3; fi
    [[ $4 == - ]] || approved=("--pdf-sha256=$4")
    if [[ -f $B/ocr_langs.tsv ]]; then while IFS=$'"'"'\t'"'"' read -r n l r k p; do     # its own OCR language; review 08 C6: REOCR, kept pages; #227: the pages read again
      [[ $n == "$name" ]] || continue
      [[ -n $l && $l != - ]] && export OCR_LANG=$l; [[ $r == 1 ]] && export REOCR=1; [[ -n $k && $k != - ]] && export KEEP_CJK_PAGES=$k
      [[ -n $p && $p != - ]] && export REOCR_PAGES=$p
    done < "$B/ocr_langs.tsv"; fi
    if [[ -f $B/prompts.tsv ]]; then while IFS=$'"'"'\t'"'"' read -r n pf; do      # #227 (130b): the work-order prompt of this run
      [[ $n == "$name" && -n $pf ]] || continue
      [[ $pf == */* ]] || pf=$(cd .. && pwd)/prompts/$pf; export WORKORDER_PROMPT=$pf
    done < "$B/prompts.tsv"; fi
    if [[ $STEP == estimate ]]; then
      log=$B/$name.estimate.log
      RUN_DIR=$B/$name ESTIMATE=1 bash run_api.sh "$pdf" "$name" "$LABEL" ${approved[@]+"${approved[@]}"} > "$log" 2>&1 && rc=0 || rc=$?
      st="FAILED (see $name.estimate.log)"
    else
      unset LANG_REPLY                                 # never from the caller: only this book own saved decisions (review 06, L2)
      log=$B/$name.log
      if [[ -n ${FROM:-} ]]; then export REPLY="$B/$name.reply.txt" INTAKE_REUSE=1 REPLAY_REQUIRED=1
      else
        # this PDF is held to its own part of the batch limit and the credit (step 1), so that all of them together, second tries
        # included, stay within both, however many run at once. Without a part nothing is sent
        most=$(python3 -m lib.requestbudget share "$B" "$name" "${BOOK_MAX_USD:-}" 2>/dev/null) \
          && again=$(python3 -m lib.requestbudget share "$B" "$name" "${FIGURE_RETRY_BOOK_MAX_USD:-$most}" 2>/dev/null) \
          || { echo "not started: its part of the batch limit could not be read ($B/.limits.json)" > "$log"; echo "  ✗ $name: FAILED (see $name.log)"; exit 0; }
        export APP_BOOK_MAX_USD=${APP_BOOK_MAX_USD:-${BOOK_MAX_USD:-$(python3 -m lib.requestbudget default)}}     # for the estimates of a review stop
        export BOOK_MAX_USD=$most FIGURE_RETRY_BOOK_MAX_USD=$again
        # shown as $0.00 in step 1, because it goes on from its own reply: its unread pages are not read now. The review offers them
        [[ -f $B/$name/workorder.json && -f $B/$name/response.json ]] && export PAGE_READS=off
      fi
      # review 31 L4: each PDF language step bound to its own estimate shown, never the largest PDF cap: a PDF the room in
      # its own limit held back at the estimate sends no more than the estimate showed
      own=$(python3 -c "import sys; from lib import costs; print(costs.own_language_bound(*sys.argv[1:3]))" "$B/$name/language_estimate.json" "${LANGUAGE_MAX_USD:-}" 2>/dev/null) || own=0.00
      [[ -n $own ]] && export LANGUAGE_MAX_USD=$own      # review 33 F2: no estimate shown, nothing sent
      # review 33 F1: the word forms the estimate of this PDF showed held back (none shown: 0), for the check after the work order
      export LANG_HELD_SHOWN=$(python3 -m lib.aistatus held-count "$B/$name/language_estimate.json" 2>/dev/null || echo 0)
      RUN_DIR=$B/$name AUTO=1 bash run_api.sh "$pdf" "$name" "$LABEL" ${approved[@]+"${approved[@]}"} > "$log" 2>&1 && rc=0 || rc=$?
      st="FAILED (see $name.log)"
    fi
    if [[ $rc == 0 ]]; then st=ok
    elif [[ $rc == 3 ]]; then st="flagged at intake (see $name/_intake/intake.json)"
    elif [[ $rc == 4 ]]; then st="needs a language: pages to OCR and no OCR language (see $name/_intake/languages.json)"
    elif (( rc > 128 )); then echo "  ✗ $name: interrupted"; exit 255     # Ctrl-C: stop the whole batch, not only this book
    fi
    [[ ( $st == ok || $rc == 3 || $rc == 4 ) && -z ${KEEP:-} ]] && rm -f "$log"
    tail=
    if [[ $STEP == run && -f $B/.shown.json ]]; then tail=$(python3 -c "from lib import costs; import sys; print(costs.progress_words(sys.argv[1], sys.argv[2]))" "$B" "$name" 2>/dev/null || true); fi
    echo "  $( [[ $st == ok ]] && echo ✓ || { [[ $rc == 3 || $rc == 4 ]] && echo ⚑ || echo ✗; } ) $name: $st, $(( $(date +%s) - s ))s$tail"' _
}
FROM=${FROM:-}; KEEP=${KEEP:-}; export B LABEL STEP FROM KEEP PDFS_SHA
if [[ -f $B/prompts.tsv ]]; then                  # #227 (130b): checked before any estimate or request; nothing runs on a mismatch
  python3 - "$LISTS/books.tsv" "$B/prompts.tsv" "$(cd .. && pwd)/prompts" <<'PY' || exit 1
import sys, os, re
names = [l.split('\t')[0] for l in open(sys.argv[1], encoding='utf-8') if l.strip()]; bad = []; listed = set()
for i, l in enumerate(open(sys.argv[2], encoding='utf-8'), 1):
    if not l.strip(): continue
    n, _, pf = l.rstrip('\n').partition('\t'); full = pf if '/' in pf else os.path.join(sys.argv[3], pf); listed.add(n)
    if n not in names: bad.append(f'line {i}: no book named {n!r} in this batch')
    if not re.fullmatch(r'workorder_v\d+\.md', os.path.basename(pf)) or not os.path.isfile(full): bad.append(f'line {i}: not a work-order prompt file: {pf!r}')
missing = [n for n in names if n not in listed]       # 133r L4: with prompts.tsv, every run names its prompt; none takes a default unseen
if missing: bad.append(f'{len(missing)} run{"" if len(missing) == 1 else "s"} of this batch not listed: ' + ', '.join(missing[:8]) + (', …' if len(missing) > 8 else ''))
if bad: sys.exit('stopped: prompts.tsv: ' + '; '.join(bad))
print(f'  prompts.tsv: {sum(1 for l in open(sys.argv[2]) if l.strip())} runs with their own work-order prompt')
PY
fi

if [[ -n ${FROM:-} ]]; then
echo; echo "1/3 reusing the replies saved under run label $FROM (no AI requests, no cost; each record keeps its original model)"
  python3 - "$LISTS/todo.tsv" "$RUNS_DIR" "$FROM" "$B" "$LISTS" <<'PY' || exit 1
import sys, json, os, math
from lib import replay
books, runs, src, B, new = sys.argv[1:6]; bad = []; found = []      # new: the replies wait there until every PDF has one
for line in open(books):
    name = line.split('\t')[0]
    try:
        p, r = next(((q, rec) for q in (os.path.join(runs, 'batches', src, name, 'record.json'), os.path.join(runs, name, src, 'record.json'))
                     if os.path.exists(q) for rec in [replay.saved_record(q)] if rec.get('raw_reply')), (None, None))
    except (ValueError, OSError) as exc:
        sys.exit(f'stopped: {name}: {exc}. Nothing was made. Put back an undamaged copy of that run, or run the PDF again')
    if not p: bad.append(name); continue
    if os.path.exists(os.path.join(os.path.dirname(p), 'release', 'cleared.json')):   # #45: its working files were cleared
        bad.append(f'{name} (cleared after shipping: its saved reply can\'t be reused)'); continue
    try:
        replay.export(r, os.path.join(new, name + '.reply.txt'))
        intakes = os.path.join(os.path.dirname(p), '_intake'), os.path.join(B, name, '_intake')
        replay.intake_to_copy(*intakes); found.append((name, intakes))
    except (ValueError, KeyError, OSError, TypeError) as exc:
        sys.exit(f'stopped: {name}: {replay.reason(exc)}')
if bad: sys.exit(f'stopped: no saved reply under {src} for {", ".join(bad)}')
for name, intakes in found:
    replay.move_reply(name + '.reply.txt', new, B); replay.copy_intake(*intakes)
print('  saved replies found for every book')
PY
  rm -f "$B/.shown.json" "$B/.limits.json"        # .shown.json: kept for summary.md rewrites of a paid batch; a FROM= rerun agreed to no cost
else
# before any PDF's files are written: what this batch has cost must be known (lib/costread.py). A FROM= rerun sends nothing
python3 - "$B" <<'PY' || exit 1
import sys
from lib import costs, damage
B = sys.argv[1]
if costs.batch_unreadable(B): sys.exit(f'stopped: {damage.batch_costs(B, terminal=True).text}')
PY
echo; echo "1/3 audit + cost estimate for every book (no model)"
mkdir -p "$B"
STEP=estimate each
python3 - "$LISTS/todo.tsv" "$RUNS_DIR" "$LABEL" "$MAX" <<'PY' || exit 1
import sys, json, os, math
from lib import costs, costhistory, damage, firstrequest, requestbudget, savedreply
books, runs, label, cap = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
total, credit, rows, bad, capped_n, flagged = 0.0, None, [], [], 0, []; limit_only = False
exp_usd, exp_n, exp_of, exp_seen, requests, earlier = 0.0, 0, 0, False, 0, False
most = {}                                         # what each PDF of this start can cost, without second tries
def expected_words(x):
    if not isinstance(x, dict): return ''
    if x.get('usd') is None: return 'Expected Cost: Not Available Yet · '
    return f'Expected Cost: ${x["usd"]:.2f}' + (f' (usually ${x["low"]:.2f}–${x["high"]:.2f})' if x.get('low') is not None else '') + costhistory.beyond_note(x) + ' · '
for line in open(books):
    name, pdf = line.rstrip('\n').split('\t')[:2]; R = os.path.join(runs, 'batches', label, name)
    if os.path.exists(os.path.join(R, 'workorder.json')) and os.path.exists(os.path.join(R, 'response.json')):
        if (why := savedreply.other_pdf(R, pdf) if os.path.isfile(pdf) else None):       # refused in step 2 too (run_api.sh), and nothing is sent
            rows.append(f'  {name:28} $0.00: not finished, {why}'); most[name] = 0.0; continue
        rows.append(f'  {name:28} $0.00: reuses its previous complete reply'); most[name] = 0.0; continue
    ij = os.path.join(R, '_intake', 'intake.json')
    if os.path.exists(ij) and json.load(open(ij)).get('status') == 'stopped':
        rows.append(f'  {name:28} flagged at intake, not sent: {json.load(open(ij)).get("summary")}'); flagged.append(name); continue
    lj = os.path.join(R, '_intake', 'languages.json')     # ASK_LANG=1: stopped before intake, its OCR language not given
    if not os.path.exists(ij) and os.path.exists(lj) and (lambda d: d.get('needs_ocr') and d.get('ask', True))(json.load(open(lj))):
        rows.append(f'  {name:28} needs a language (pages to OCR), not sent'); flagged.append(name); continue
    p = os.path.join(R, 'run.json')
    if not os.path.exists(p): bad.append(name); continue
    e = json.load(open(p))['estimate']
    # 240: the optional steps left out of this PDF's run, by its limit or their own, said before "Send" (both are off in a batch unless set)
    could_be = requestbudget.exact_worst(e)       # held to the limits; worst_case_total_usd is the figure shown
    out = costs.left_out_lines(R, e.get('spent_before_usd') or 0, could_be, float(os.environ.get('BOOK_MAX_USD') or costs.DEFAULT_LIMITS['per_book_usd']),
                               {'PAGE_READS': 'off', 'LANG_TAGS': 'off', **os.environ})
    pr = costs.page_estimate(R) if os.environ.get('PAGE_READS', 'off') != 'off' else None   # page readings still to come (#49): part of what this PDF could cost
    if pr: could_be += pr['worst_case_usd']; e = {**e, 'requests': (e.get('requests') or 1) + pr['to_read']}
    # 114: the language step too, at the bound its run is held to (costs.own_language_bound, as in step 2): cov30r showed $26.85 for a
    # batch that could spend $63.38. Only with LANG_TAGS on and an estimate that sends something; a refused one is never sent
    lf, le, lb = os.path.join(R, 'language_estimate.json'), None, 0.0
    if os.environ.get('LANG_TAGS', 'off') not in ('off', '0', 'no') and os.path.exists(lf):
        lb = float(costs.own_language_bound(lf, os.environ.get('LANGUAGE_MAX_USD') or None) or 0)
        if lb:
            le = json.load(open(lf, encoding='utf-8'))
            could_be += lb; e = {**e, 'requests': (e.get('requests') or 1) + int(le.get('to_send') or 0)}
    most[name] = requestbudget.rounded_up(could_be); total = requestbudget.rounded_up(total + most[name]); capped_n += 1; requests += e.get('requests') or 1
    e = {**e, 'expected': costhistory.with_language(costhistory.with_pages(e.get('expected'), pr), le)}
    x = e.get('expected'); exp_of += 1
    if isinstance(x, dict): exp_seen = True
    if isinstance(x, dict) and x.get('usd') is not None: exp_usd += x['usd']; exp_n += 1; earlier = earlier or bool(x.get('earlier_model'))
    limit_only = limit_only or bool(e.get('credit_is_key_limit'))
    if e.get('credit_available_usd') is not None: credit = e['credit_available_usd'] if credit is None else min(credit, e['credit_available_usd'])
    size = (f'({e["input_tokens"]:,} input tokens, {e["images"]} images' + (f' in {e["requests"]} requests' if (e.get('requests') or 1) > 1 else '')
            + (f'; language tags up to ${lb:.2f}' if lb else '') + ')')
    rows.append(f'  {name:28} {expected_words(e.get("expected"))}Max Estimated Cost: ${most[name]:.2f}  {size}')
    rows += ['  ' + x for x in out]
print('\n'.join(rows))
B = os.path.join(runs, 'batches', label)
sp, unknown = costs.batch_spent(B), requestbudget.batch_not_known(B)     # unknown: requests that may have been charged, at their worst case
# everything this batch counts already, finished PDFs, those waiting for review and the Trash included, for both checks: the limit here and
# what is left for each PDF's part (below). rounding: how much more the PDFs of this start count for themselves
prior = requestbudget.rounded_up(sp['usd'] + unknown + requestbudget.rounding(B, most))
spent, could = sp['usd'], requestbudget.rounded_up(prior + total)
cr = ' · Credit: Not Checked' if credit is None else f' · Credit: Up to ${credit:.2f} ({costs.KEY_LIMIT_NOTE})' if limit_only else f' · Credit: ${credit:.2f}'
already = (f' · Already Spent in This Batch: ${spent:.2f}' if spent else '') + (f' · Charges Not Known: Up to ${costs.up(unknown):.2f}' if unknown else '')
if capped_n:                                     # at least one book sends something
    if exp_seen:
        print('  Expected Cost: ' + ('Not Available Yet' if not exp_n else f'${exp_usd:.2f} for ' + (f'{exp_of} PDF{"" if exp_of == 1 else "s"}' if exp_n == exp_of else
              f'{exp_n} of {exp_of} PDFs (Not Available Yet for {exp_of - exp_n} PDF{"" if exp_of - exp_n == 1 else "s"})')) + (f'. {costhistory.EARLIER_NOTE}' if earlier else ''))
    print(f'  Max Estimated Cost: ${total:.2f} for {capped_n} PDF{"" if capped_n == 1 else "s"}' + (f' ({requests} AI requests)' if requests > capped_n else '') + f' · Batch Limit: ${cap:.2f}{already}{cr}')
    print(f'  {firstrequest.TWICE_NOTE}')
else: print(f'  Max Estimated Cost: $0.00 (nothing new to send){already}{cr}')
if bad: sys.exit(f'stopped: no estimate for {", ".join(bad)} (see their .estimate.log)')
if flagged:                                      # not run: drop them from the to-do list (summary.md lists them)
    keep = [l for l in open(books) if l.split('\t')[0] not in flagged]
    open(books, 'w').writelines(keep)
    if not keep: sys.exit(f'stopped: every book was flagged at intake or needs a language ({", ".join(flagged)})')
if total and sp.get('unreadable'): sys.exit(f'stopped: {damage.batch_costs(B, terminal=True).text}')
if total and could > cap: sys.exit(f'stopped: this batch could cost up to ${costs.up(could):.2f}' + (f', including ${spent:.2f} already spent' if spent else '')
                                   + (f', including up to ${costs.up(unknown):.2f} for earlier AI requests whose charge is not known' if unknown else '')
                                   + f', more than the limit of ${cap:.2f} per batch. Raise it (BATCH_MAX_USD={math.ceil(could)}) or run fewer PDFs; the audits are kept and will be reused')
if credit is not None and total > credit: sys.exit(f'stopped: this batch could cost up to ${costs.up(total):.2f}, more than the ${credit:.2f} of credit left. Add credit or run fewer PDFs')
requestbudget.write_shares(B, most, min(cap - prior, math.inf if credit is None else credit))     # each PDF's part of both (each(), below)
if capped_n:                                     # what was agreed before sending: the running total and summary.md read it, once
    json.dump({'ceiling_usd': round(total, 4), 'expected_usd': round(exp_usd, 4) if exp_n and exp_n == exp_of else None, 'spent_usd': spent, 'retry_usd': sp['retry_usd']},
              open(os.path.join(runs, 'batches', label, '.shown.json'), 'w'))
PY

fi
echo; echo "2/3 $( [[ -n ${FROM:-} ]] && echo 'saved replies' || echo "${MODEL:-$DEFAULT_MODEL} via OpenRouter"), apply, verify, report: $JOBS books at a time"
SPENT_BEFORE=$(python3 -c "from lib import costs; import sys; print(costs.batch_spent(sys.argv[1])['usd'])" "$B")     # for "Credit left"
keep_lists
RUNNING=1
STEP=run each

echo; echo "3/3 summary"
write_summary

