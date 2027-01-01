---
title: Files
parent: For developers
nav_order: 2
---

# Files

This page lists what each script, module and data file in the repository does. It is for developers. The pipeline lives in `pipeline/`; paths below are relative to it, apart from `prompts/`. Run the scripts from `pipeline/`. Modules in `lib/` are only imported by them.

## Pipeline steps

| File | Role |
|---|---|
| `run_api.sh` | Runs the steps below for one PDF, in one command |
| `batch_api.sh` | Several PDFs in parallel, with a batch cost gate and a summary (needs `AUTO=1`) |
| `intake.py` | Untagged originals only: page triage, text-layer test, OCR and auto-tagging, with checks after each step. Local, no AI (see [intake.py](#intakepy)) |
| `audit.py` | Original → digest, the summary the AI reads. No AI (see [audit.py](#auditpy)) |
| `decide.py` | The AI request: estimates cost, checks credit, sends the digest and crops, parses and validates the reply (see [decide.py](#decidepy)) |
| `read_pages.py` | Scanned PDFs: pages that are mostly Hawaiian, and pages with Chinese, Japanese or Korean text (#119, with their own prompt and model, `PAGE_READS_CJK_MODEL`). Sends each such page image to the AI to transcribe as printed. Paid (see [read_pages.py](#read_pagespy)) |
| `name_languages.py` | The language step (#118): the AI names the language of the words and passages the audit found, saved as the work order's `language_parts`. Paid, with its own model (`LANGUAGE_MODEL`) and limit (`LANGUAGE_MAX_USD`). See [Language tags](languages.md) |
| `suggest_ocr_lang.py` | The app's "Suggest language with AI" (#211): up to 4 scanned pages to the AI, which names the OCR language or none. Paid unless `--dry-run` or `--reply` (see [The AI language check](intake.md#the-ai-language-check)) |
| `apply.py` | The executor. Original + work order → `<original>_remediated.pdf`. pikepdf only; checks each target first and rejects what doesn't fit. Keeps its tag-tree index between steps and walks the tree again only after a write through `tree_set()`; `APPLY_TREE_CHECK=1` (tests and `tools/regression.py` only) checks that kept index against a new walk ([Testing](testing.md#applypys-kept-tag-tree-index-and-its-check-mode)) |
| `verify.py` | Checks the result against the original, adds the WCAG checks veraPDF does not make, and runs veraPDF and the text contrast check on the result |
| `verify_model.py` | A trial: asks a second AI model about some of a finished run's decisions and writes only the comparison (see [Second model check](verify-model.md)). **Costs money** without `--dry-run` |
| `report.py` | Writes `review.md`, `record.json` and `review.html`, then removes the working files (see [report.py](#reportpy)) |
| `report_html.py` | The offline dashboards: `review.html` for a run (`report.py` runs it) and, with `--summary <batch>`, `summary.html` for a batch (`batch_api.sh` runs it). Also rebuilds them for any finished run. See [Output files](output-files.md) |
| `vera.py` | Runs veraPDF with the pinned WCAG 2.2 machine profile (which includes the PDF/UA-1 rules), and condenses its report to one entry per failed rule: WCAG or PDF/UA-only, and who can fix it (for the AI, the work-order key). `--check`; or `vera.py FILE.pdf OUT.json` on its own |

### intake.py

A placeholder tag tree with no text structure counts as untagged. OCR is by OCRmyPDF and Tesseract, auto-tagging by OpenDataLoader. `--plan-only` shows what it would do without changing anything. See [Intake](intake.md).

### audit.py

The digest holds styles, listed elements, figures with crops, a page map, the reading order and front matter. In scanned PDFs it adds suspect OCR words on word sheets, and it holds veraPDF's PDF/UA failures.

Positions are measured in the visible page area (CropBox): running-head bands (top 70 pt, bottom 60 pt, or the page's first line in the top 15% and its last line in the bottom 12%: `lib/bands.py`), figure sizes and crops. A figure drawn only outside it gets no crop, and is marked `outside_visible_area`.

The whole texts the digest shortens (elements, first list items, first table rows), and the full reading order of the containers for the review page (with each container's child styles), go to `fulltext.json` beside it. So does each table's layout (`table_layout`: every cell's spans and whether it is empty, whether the table has a Caption, and the rows that can't leave the table), for the review page's test of a table's reading (#82), and the page, words and style of each table's and list's caption (`captions`, #227).

`heading_lines.json` holds every line that could be a heading, with its place and look, for "Lines That Look Like Headings" on the review page (#227). For a heading in the same paragraph as its text it says whether the two can be separated (`cut`: `between`, `order` or `inside`), and the first words of the text (`after`). A line that is printed like the text is in it when it opens with a label such as "Lesson 10" (`by_label`): no group is offered from it, but a person can start one. The file is kept with the digest for a later review and never sent to the AI. `AUDIT_ONLY=lines` writes this file alone.

`repeated_words_not_listed.json` lists the single words near the pages' edges that the audit took for the book's text and left out of `repeated_lines` (#227). No step reads it, and it is written only when there are such words. See [Lines at the top or bottom of a page](digest.md#lines-at-the-top-or-bottom-of-a-page).

The file `fulltext.json` is for review.md, review.html and the review page only: never sent to the AI. It is kept in the run's `reviews/_audit/` with the digest (not the crops), for a later review.

Words and passages that may be in another language go to `lang_candidates.json` beside it (`lib/langcands.py`, #118). Each place is a page, a marked-content run and the first and last character within it, with its text, its classes and the page's words for context. Nothing in it is sent anywhere yet, and it is not in the digest. A word in the offline English list (`pipeline/data/english-words.txt`, SCOWL) is not a candidate on its own. The file is a working file, removed with the audit folder when the report is written.

### decide.py

Options: `--dry-run`, `--response-file`, `--no-model` (no AI request: an empty work order for a reviewer, `DECIDE=none`), `--check-key`, `--credit` (credit left), `--max-images` (default 100), `--model ID`, `--prompt FILE`, `--max-usd`, `--book-max-usd`, `--figure-requests on|off`, `--no-images`. The figure settings for development are in [Options](options.md#settings-for-development-only).

Each request's output room comes from `lib/costs.py`: 48,000 for a work order, or 16,000 plus 45 per OCR word form sent when that is more, plus 60 for each heading past 400 and each likely heading and each list past 200 (#227); 32,000 for a figure request; for an additional request 16,000 plus 160 per table, 45 per OCR word form or 60 per other item, and at least 32,000. The AI's reasoning counts against it.

### read_pages.py

It runs after its own estimate and limit, and adds the readings to the work order as `page_readings`. A page read before is reused at no cost. See [OCR words](ocr-words.md#pages-read-whole).

It is on by default in `run_api.sh` and in the app's runs and batches, where the estimate prices it. `PAGE_READS=off` turns it off. It is off in command-line batches, and in a run with no AI request (`DECIDE=none`).

### report.py

`review.md` comes with its "Overview", and `record.json` with `glance`. It keeps the digest, `fulltext.json` and OCR word sheets in `reviews/`, and records a review as session 1. `--input` (from `run_api.sh`) records the input's path; `--from-record` and `--intake` are for a re-apply.

## Review and the app

| File | Role |
|---|---|
| `review_workorder.py` | The review step (`REVIEW=1`) and reviewing again (see [review_workorder.py](#review_workorderpy)) |
| `lib/aistatus.py` | Whether a run's AI steps finished (#151): `ai_outcome.json` (how the page readings and the language step each ended, written by those steps and `run_api.sh`), the one "finished" rule that both holds the review and decides what `AI_RETRY=1` reuses, and `ai_override.json` (a reviewer's choice to review without what is missing). `python3 -m lib.aistatus held RUN_DIR` says why a run is held |
| `review_ocr.py` | Records a reviewer's verdict on a PDF's OCR text, or opens the OCR-only review page (see [review_ocr.py](#review_ocrpy)) |
| `manual_checks.py` | The accessibility evaluation from the terminal: `--show`, `--record pac\|screen-reader FILE.json [--for-sha SHA]`, `--refresh`, `--template pac\|screen-reader`, `--ship --by NAME [--note TEXT]`, `--withdraw-shipment N --by NAME --reason TEXT`; through `review/manual.py` |
| `handedit.py` | A PDF edited by hand in Acrobat: exports a copy, and brings an edited one back as a new run (see [handedit.py](#handeditpy)) |
| `handedit_check.py` | The AI's check of a PDF edited by hand: drafts for the figures it touched and opinions on the changed text, reading order and tables (see [handedit_check.py](#handedit_checkpy)) |
| `app.py` | The app: one start command, then a run's page in the browser with buttons that run `review_workorder.py`'s own commands as queued jobs. See [The app](app.md) |
| `review/` | The review step's code: `core.py` and the modules beside it (cards, priority groups, decisions, diff, record; no web code), `server.py` (standard-library web server on 127.0.0.1), `page.html` (the page; no external libraries), `palette.css`, `report-page.css`, `scorecard.css` and `scorecard.js` (see [review/](#review)) |
| `review/sessions.py` | The review loop's records, with no server and no HTML (see [review/sessions.py](#reviewsessionspy)) |
| `review/ocrcover.py` | Which text an approval of the OCR text was given for, and whether the finished PDF still holds it (#227, see [The text an approval covers](review-ocr.md#the-text-an-approval-covers)) |
| `review/madetext.py` | The headings that the pipeline made ordinary text, for the review page: the rows, the reasons and the level a person can give back |
| `review/editedocr.py` | What an edited copy takes over about the OCR text from the run it came from (#224, see [OCR text approvals](hand-edits.md#ocr-text-approvals)) |
| `review/ocr.py` | The OCR text verdict: the one writer for the review page and `review_ocr.py` (see [review/ocr.py](#reviewocrpy)) |
| `review/manual.py` | The one writer of the accessibility evaluation's results (see [review/manual.py](#reviewmanualpy)) |
| `review/clear.py` | "Clear this PDF's files" for a shipped PDF: the gate, the PDFs and images it deletes, `release/cleared.json` ([Accessibility evaluation and release](shipping.md#clearing-a-shipped-pdf)) |
| `review/prune.py` | "Clean up space": which previous versions' PDFs can go (never the current version, the AI's own, an evaluated or a shipped one), and their removal under `reviews/.lock` and the record lock, recorded in `release/removed.json`. `review_workorder.py --remove-older-pdfs` is its command line |
| `webapp/` | The app's core parts (see [webapp/](#webapp)) |
| `webapp/home.py`, `webapp/home.js` | The home page ([Finding your way](home-workspace.md#the-home-page)): the PDFs, runs in progress, My Workspace (cached in `runs/.app/home-index.json`; a damaged row is worked out again), the "Upload a PDF" drop zone, the "⋯" menus and Edit name in place, and the app bar on every page but the home page |
| `webapp/ahead.py` | The home list's rows worked out by several processes at the app's start, after an update of the pipeline ([Finding your way](home-workspace.md#where-the-app-keeps-names-and-the-home-list)) |
| `webapp/shared.js` | What the home and batch pages share: the "⋯" menus, Edit name in place, and the New Run and New Batch pop-ups (contents from `GET /api/form`) |
| `webapp/books.py` | The PDF list (the uploads only; samples/ is searched by sha256 for originals, never listed), display names (`runs/.app/books-cache.json`; a damaged entry, or a damaged file, is worked out from the PDF again), Upload a PDF (into `uploads/`, never replacing a file), the OCR language choices |
| `webapp/names.py` | The names people see, the app's only: PDF names (`runs/.app/book-names.json`), plain run and batch names (`runs/.app/run-names.json`), the automatic cleanup of a PDF's Title, and the folder label a plain name becomes |
| `webapp/newrun.py`, `webapp/spend.py` | A single run from the home page (see [webapp/newrun.py and spend.py](#webappnewrunpy-and-spendpy)) |
| `webapp/batches.py`, `webapp/batch.js` | Batches from the home page: the list of PDFs (`runs/.app/batches/<label>.books.txt`) and record, per-PDF estimates, totals, the batch's "Start remediation" (batch_api.sh), the batch page and the side column |
| `webapp/lang.py` | "Language of the Scanned Pages" (#45): the question from `_intake/languages.json` (or intake's CJK stop), its evidence in plain words, and the answer's environment |
| `webapp/trash.py`, `webapp/trash.js` | "Move to Trash" (#45): a run, a batch whole or in part, an added PDF or several; the plans the confirmations show, the refusals, the moves, `runs/.app/trash-log.json`. "Recover" (#96): the home page's Trash view, its reasons, and recovering a move, all or nothing ([The app](app-setup.md#move-to-trash)) |
| `webapp/manualpage.py`, `webapp/manual.js`, `webapp/evaluation.css` | The app's Accessibility Evaluation page (see [webapp/manualpage.py](#webappmanualpagepy)) |
| `webapp/runmeta.py` | A run's own details (`record.json`, `run.json`, `_intake/intake.json`) as the app may use them, whatever the files hold: values for showing a run, and one check that every action goes through first, so nothing starts from a file that can't be read. Also the check that a PDF's kept title, page count and marks go through: an entry of another kind is never used, so a damaged mark can't let a protected PDF start a run |
| `webapp/savedfiles.py` | The same for the files the app keeps itself (jobs, batches, the last credit read) and for the first look at a PDF's language. A value that only describes something is left out when it can't be read. A job whose command or settings can't be read, or whose file no longer matches its checksum, never starts, and a batch whose record can't be read is shown but never sent or written over |
| `webapp/pages.py` | A run's report page as the app shows it, built from that run's own `record.json` and `review.md` with the current code and kept in `runs/.app/pages/`, so an old run gets the new page too |
| `webapp/downloads.py` | A run's versions and their downloads (see [webapp/downloads.py](#webappdownloadspy)) |
| `webapp/batchlist.py` | Whether the PDFs a batch's page shows are the ones `batch_api.sh` would be given: the batch's record and its list must name the same PDFs, each with the content it had when it was added. Everything that starts, sends or writes something of a batch asks it first. At "Start remediation" it reads each PDF to be sent once, and makes the PDFs' fingerprint from that same reading |
| `webapp/stillapproved.py` | Whether the PDFs of a waiting paid job, and the requests about a hand edit, are still the approved ones, asked when its turn comes. When one was replaced, the job ends and nothing is sent. The script asks again right before it sends (`lib/sendcheck.py`) |
| `webapp/firstreview.py` | "Open the review page" on a run's first review: whether another job of the run may still be working, and whether the review job must prepare the page first ([how](app-run-page.md)) |
| `webapp/sharedmoney.py` | What waiting and running paid jobs may still spend, held back from the batch limit and from the credit ([how](app-setup.md#jobs-that-share-a-limit)): the rule, and its words when a job doesn't fit beside the others |
| `webapp/jobholds.py` | The job files that can't be read. Such a job may still be running, so its run, and the batch it is in, are neither moved, restored, started nor sent until the file is put right ([how](troubleshooting.md#ending-the-hold-of-a-damaged-job-file)). When the computer's processes can't be listed, every such job counts as running |
| `webapp/allornone.py` | A change of several of the app's own files that happens whole or not at all, also on a full disk: a move to the Trash with its log, its cost and the batch's records |
| `webapp/savedrun.py` | What a run's page and a batch's page offer while a damaged file keeps their PDFs from being sent: the card with the reason, and "Finish from the saved reply". The button is offered only when the saved answers were made for the file the PDF has now, and that is checked again when it is selected |
| `webapp/credit.py` | The credit the app shows: read as `decide.py` reads it, or why it can't be read |
| `webapp/failures.py` | Why a run stopped, in plain words, as a table by step, with the tool's own words only under "Details" |

### review_workorder.py

- **The review step:** `--prepare --pdf FILE` (run by `run_api.sh`: review items and page images), `--serve` (the review page on localhost), or `--reviewer NAME` after editing `workorder.json` by hand. It writes `review.json` and the reviewed `workorder.json`.
- **On a finished run:** `--reopen [--from N\|ai] [--no-apply] [--discard-open]`, `--discard-open` on its own (the open session marked abandoned), `--sessions`, `--apply`, `--pin [--pdf FILE]`, and `--replay-to DIR` (a run that can no longer be reviewed: its intake and saved reply copied for a new run on today's code).
- `--return-to URL` (with `--serve` or `--reopen`): the page to go to after Finish (the app's run page).

See [Reviewing the work order](review-step.md).

### review_ocr.py

```bash
python3 review_ocr.py <run>/<book> --verdict approved|"not approved"|"sent to a language reader" --reviewer NAME [--reason TEXT] [--pages 381-386 [--every-page]] [--reads LANGUAGE] [--cjk-drafts PAGE:CODE,…] [--leave-out PAGE,…] [--to WHO] [--date YYYY-MM-DD]
python3 review_ocr.py <run>/<book> --list-readings     # the AI's readings of whole pages, each with the code of its wording
```

It goes through `review/ocr.py`, the same code as the review page's OCR Text section. It writes `_intake/intake.json`, `record.json` and the review.md row, and refreshes "Overview" and `review.html`. The row is OK only on "approved". FROM= reruns carry the verdict.

For a finished run, it is refused while a review page of the run is open or an apply runs. `--serve` opens the OCR-only review page.

A page's OCR text is corrected on that page (or on the review page), not from the terminal: **Correct the text** beside the page image. The corrections are kept in `_intake/intake.json` (`review.ocr_corrections`) and written into the OCR text by the next Review again (#215, #224; spoken text only where the letters can't be followed to what draws them). See [Correcting a page's text](review-ocr.md#correcting-a-pages-text).

### handedit.py

- `export RUN [--original --pdf FILE] [--to PATH] [--by NAME]` copies the result (or the original) for editing.
- `import RUN EDITED.pdf --by NAME --note TEXT [--label L] [--to review\|pipeline] [--base output\|original] [--base-pdf FILE] [--no-run] [--ai-check]` makes a new run of it, linked to RUN: no AI call and a review stop by default, or the whole pipeline. `--ai-check` (review path) adds the AI check below.

See [Editing the PDF by hand](hand-edits.md).

### handedit_check.py

`python3 handedit_check.py RUN_DIR [--dry-run] [--reply FILE] [--model ID] [--max-usd N] [--book-max-usd N] [--yes]`. The AI's check of a PDF edited by hand: its estimate, the limits, y/N, one request, and its answers saved in `_handedit/ai_check.json` (see [Asking the AI to check the edit](hand-edits.md#asking-the-ai-to-check-the-edit)). The app also gives `--pdf-sha256`, `--asks-sha256` and `--plan`, so that only what was approved is sent. `--reply` uses a saved answer at no cost. `handedit.py import … --ai-check` runs it for you.

After a finished check, `--ask alt:<figure id> [--hint TEXT]`, `--ask alt_long:<figure id>`, `--ask reread:<page>` and `--asks FILE` send only the requests you name (see [Asking the AI for more](hand-edits.md#asking-the-ai-for-more)).

### review/

`core.py` holds the steps that work on a run's folder: the trial run, the draft PDF, the page's data, the check and "Finish review". The rest of the review's logic is in the modules below, and every name in them can also be read from `core.py`:

| File | Role |
|---|---|
| `review/basics.py` | Reading and saving JSON files, a file's sha256, and the values a person types on a card. It imports nothing from the review |
| `review/choices.py` | What a person's choice on a card means: its status, the group button it came from, who made it and in which session, and an approval carried over from an earlier version |
| `review/order.py` | The original's reading order for the page, its findings as cards, and what a section move would do |
| `review/items.py` | The cards: every decision of the work order, with its context and priority group |
| `review/addable.py` | What a person can add that the AI did not decide (a heading, an alt text, a section move) |
| `review/edited.py` | The review of a PDF that was edited by hand and brought back |
| `review/langrows.py` | The "Languages" section: its groups, their rows, and the counts the record keeps |
| `review/langplaces.py` | Where the word forms of the "Languages" section stand in the PDF, and which places a tag can't reach |
| `review/dictrule.py` | The Dictionary Language Rule, the word forms the language filter left out, and suspected OCR misreads |
| `review/decisions.py` | A person's choices and additions put into the work order, and the page's own records kept with them |
| `review/gaps.py` | What is still missing once the reviewed order is applied, and what the person changed |
| `review/problems.py` | The check's verdict on the reviewed order, each problem on the card it belongs to |

`palette.css` holds the app's one set of colors, light and dark, the look of every scrollbar (a thin rounded thumb, with no track behind it), and the rule that keeps the page behind a modal pop-up from scrolling. The notes boxes are not modal, so the page still scrolls beside them. `report_html.py` inlines it in `review.html` and `summary.html`, and every page of the app loads it. The review page (`page.html`) is one self-contained file, so it keeps its own copy of all of it, word for word; `tests/test_webapp_home.py` fails when the two differ. The app serves a saved report or `summary.html` with today's `palette.css` after the page's own copy, so older files show the current colors; the files on disk are not changed. The dark colors are written twice: for the computer's setting and for the light or dark choice made on the home page.

`theme.py` reads the light or dark choice made on the Settings page and puts it on a page as it is sent. The app and the review page's server both use it.

`report-page.css` is `review.html`'s layout and look.

`scorecard.css` and `scorecard.js` are the evaluation's scorecard and the pop-up boxes for notes and full results. `report_html.py` inlines both in `review.html` (the script inside its one script), and the app's evaluation page loads them as files, so there is one copy. On the run page, `panel.js` calls the script's `PdfremCard` for a scorecard it brings in.

### review/acrobat.py and lib/langboxes.py

#143 (open the PDF in Acrobat at a word form): `lib/langboxes.py` finds the boxes (every element with its own language,
from the tag tree of a draft or the current result, or the recorded places before the tags exist), checks each place
against the language its characters carry, and writes the review copy (Square annotations with their own appearance,
not printing and locked, an `/OpenAction` to the page, the title marked and `/ReviewCopy` in the document
information). `review/acrobat.py` keeps the copies (written one at a time, the newest kept) and starts Acrobat. `review/server.py`
serves `GET /boxes`, `POST /acrobat` and `GET /review-copy/<token>.pdf`. Nothing there writes the run folder.

### review/sessions.py

The basis and its checks, pinning, sessions, carrying choices, a summary-only session for reviews made before sessions were kept, the lock (`Lock`, `take_fd` for `run_api.sh`, `holder` for a page that only asks), and the re-apply and promotion of a new result. See [Reviewing again](review-again.md#reviewing-again).

### review/ocr.py

- the gate's condition
- the checks on a verdict: one line, limits, no `\|` or `](`, pages within the PDF, `reads` for non-Latin pages
- the one writer for the review page and `review_ocr.py`: its locks, and every file written whole
- the review page's OCR Text section: pages, intake's findings, page text

See [The OCR text](review-ocr.md#the-ocr-text).

### review/manual.py

It records PAC 2026 or screen-reader test results under the record lock. It refuses while a new version is being made, or when the PDF on disk is not the one shown and described. It takes a first hash for older runs. See [Downloads and shipping](shipping.md#downloads).

`write_run` is the refresh every writer of a finished run's record shares: release/ mirrored, the glance, review.md's Overview and its Accessibility Evaluation section, and review.html, each file written whole.

### webapp/

- `settings.json`: committed defaults. `settings.local.json` beside it is this machine's, git-ignored.
- `config.py`: the settings, and the clean environment of each job. It also holds the Settings page's keys and ranges (`EDITABLE`, `RANGES`, `check_value`) and reads what that page saved
- `prefs.py` and `settings.js`: the Settings page (#87). It saves to `runs/.app/settings-chosen.json` and logs each change in `runs/.app/settings-log.json`. The light or dark choice is in `runs/.app/settings-theme.json`
- `theme.js`: the light or dark look on every page of the app, and in its other open pages
- `checks.py`: the setup status
- `jobs.py` and `jobrun.py`: the queue on disk, and the process that runs one job
- `server.py`: 127.0.0.1 only; serves the run's own files from a fixed list
- `runs.py`: a run's state, and the commands its buttons start
- `logs.py`: the lines read from the tools' output
- `panel.js` and `panel.css`: the run page's panel
- `run-page.css`: the look of a run's own pages (its report, the page before its result, a previous result), loaded after `panel.css` and by no other page
- `evaluation.css`: the look of the Accessibility Evaluation page, loaded last there and by no other page

### webapp/newrun.py and spend.py

`newrun.py` has New Run's form, the free estimate job, Try again decided from disk, New run from the saved reply, and the "Language of the Scanned Pages" answer.

`spend.py` is the one gate every "Start remediation" goes through: the fingerprint, the model and prompt, the limits, and MAX_USD. Every app run sets REVIEW=1.

### webapp/manualpage.py

Its data and HTML, escaped, with its data in a JSON block with `<`, `>` and `&` escaped. It also holds the display-only hash of the remediated PDF, and the run page's strip after "Ready to Ship?". What the automated checks found comes from `lib/evidence.py`, the areas from `lib/release.py` (`AREAS`), and the scorecard from `report_html.py`. The script (`manual.js`) shows one part at a time, opens the note of a "Fail", counts what is done, and saves drafts and records through `review/manual.py`; every rule is checked again there. See [The accessibility evaluation](evaluation.md).

### webapp/downloads.py

- the version list: only versions whose PDF exists; after clearing, the shipped copies
- the download names
- the files, opened in one moment under the record lock
- the streamed record ZIP and its read-me
- `release/downloads.json`: a complete record ZIP of a live shipment

## Tools and tests

| File | Role |
|---|---|
| `scan.py` | Fast read-only checks on a folder of PDFs, with no OCR and no AI (see [scan.py](#scanpy)) |
| `tools/compare_runs.py` | Are two runs' `review.md` files the same, PDF by PDF? (see [tools/compare_runs.py](#toolscompare_runspy)) |
| `tools/compare_tags.py` | Do two results of the same PDFs carry the same tags, in the same order, on the same content? (see [tools/compare_tags.py](#toolscompare_tagspy)) |
| `tools/intake_cases.py` | Synthetic test PDFs for intake's classification (see [tools/intake_cases.py](#toolsintake_casespy)) |
| `tools/reorder_case.py` | `move_section` on a real book's tag tree (see [tools/reorder_case.py](#toolsreorder_casepy)) |
| `tools/handedit_case.py` | `handedit.py` on a real book (see [tools/handedit_case.py](#toolshandedit_casepy)) |
| `tools/cap_sweep.py` | **Paid unless `--dry-run`.** Sends a run's saved language requests again at a given cap (`--cap`; the language step's is now `LANGUAGE_PARALLEL`, #220), to measure time, rate limits and cost per cap (#135 (parallel requests); see [tools/cap_sweep.py](#toolscap_sweeppy)) |
| `tools/probe_cap.py` | **Paid unless `--dry-run`, a few cents.** How many AI requests OpenRouter takes at once: waves of tiny requests (no book text, 20 output tokens, data collection denied), each wave sent whole (default 50, then 100, then 200), stopping at the first refusal (429) or failure or at its $1 limit, never retrying. Records each request's times, status and cost (#135 (parallel requests)) |
| `tools/ladder.py` | **Paid unless `--dry-run`.** How many language requests can be out at once across several PDFs: runs the real language step (`name_languages.py`) on prepared run folders, a level at a time (#135 (parallel requests); see [tools/ladder.py](#toolsladderpy)) |
| `tools/regression.py` | The regression test: reruns the baseline books (`tests/baseline/`) from their saved replies (no AI request), and compares `record.json` fields and `review.md` with the baseline, plus checks that must always hold. `--update --reason "…"` writes a new baseline; `--seed RUNS_BATCH_DIR` copies the replies after a prompt change. See [Testing](testing.md) |
| `tools/request_sweep.py` | Does `decide.py` build the same request as before, PDF by PDF? `--dry-run` only: free |
| `tools/cjk_samples.py` | Builds the regression test's own Korean and Japanese PDFs (#74). Free |
| `tools/ocr_correction_test.py` | Makes `docs/ocr-correction-test.pdf`, the test page for corrected OCR text (#224; see [Testing on Windows](review-ocr.md#testing-on-windows)). Free |
| `tools/cjk_ocr_test.py` | The CJK OCR test set and its scoring (#119). **Paid** for the steps that send pages to the AI |
| `tools/lang_test.py` | The language step's two-model test (#118). **Paid only with `--send`** |
| `tools/lang_score.py`, `tools/lang_exp.py`, `tools/lang_sheet.py` | Scoring the language step's test replies, scoring its context experiment, and a spot-check sheet for a reader of Japanese or Chinese. Free |
| `tools/dict_measure.py` | A measurement of downloaded dictionaries for the language step (#141); changes nothing in the pipeline |
| `tools/cost_seed.py`, `tools/cost_backtest.py` | Build `lib/cost_seed.json` from past records, and test how good the Expected Cost is on it. Free |
| `tools/free_replay.sh` | Runs a PDF or a batch from saved answers with no key and no way to send anything, so it can't cost anything (see [Testing](testing.md#run-a-pdf-or-a-batch-from-saved-answers-without-any-cost)) |
| `tools/repotests.sh` | Starts the unit test files you name, one after the other or several at a time (`-n 4`), and refuses an empty list (see [Testing](testing.md#run-some-test-files-or-several-at-a-time)) |
| `tools/share_measure.py` | How often the OCR leaves room on a line for a word it missed, and how far a word written there is from its print, on made-up pages and the baseline books' OCR layers (#215). Free |
| `tools/export_cjk_sheet.py` | Sheets for a person who reads Chinese, Japanese or Korean, made from finished runs (see [Testing](testing.md#a-sheet-for-a-reader-of-chinese-or-japanese)). Free, sends nothing |
| `tools/cjk_sheet_page.js` | The script of those sheets' web page |
| `tools/shard_tests.py` | The unit test files of one part of the suite (`1/2`), for CI |
| `tests/` | The unit tests (`bash tools/repotests.sh <test files>`) and `tests/baseline/`: the regression baseline (per book a saved reply, `review.md` and `expect.json`; `meta.json`; `UPDATES.md`, why each update was made). See [Testing](testing.md) |
| `requirements-dev.txt` | `requirements.txt` plus pytest, pytest-xdist and ruff, pinned: `pip install -r requirements-dev.txt` to run the tests, and to format and lint the code |
| `ruff.toml` (repository root) | The settings of `ruff format`, which lays out the Python code, and of `ruff check`, which looks for a few kinds of mistakes in it (see [Testing](testing.md#code-format)) |
| `.git-blame-ignore-revs` (repository root) | The commits that changed only the code's layout, for `git blame` to skip (see [Testing](testing.md#code-format)) |

### scan.py

`python3 scan.py <folder> <out_dir>` checks, per PDF:
- tagged, placeholder tag tree or untagged; MarkInfo; producer
- page triage (pages whose text draws no character are counted by their images)
- private-use characters, text outside the visible page area, and word breaks

Results go to `books/*.json` and `summary.md`.

### tools/compare_runs.py

`python3 tools/compare_runs.py <label-a> <label-b>` compares two batch folders under `runs/batches/`, or a prefix naming several (`s1` → `s1-g1`, `s1-g2`, …). It compares byte for byte, leaving out only the two lines that change on every run ("Time:" and the run-start line). It prints one line per PDF and a total, and exits with 1 when any PDF differs.

It is the acceptance test when `review.md`'s writing code changes: rerun the same PDFs with `FROM=` before and after, then compare. See [Batch runs](batch-runs.md).

### tools/compare_tags.py

`python3 tools/compare_tags.py --old DIR [DIR …] --new DIR [DIR …]` compares the finished PDFs of two sets of runs, PDF by PDF. Where a PDF is in several folders, the first one wins. Two single PDFs work too. Free, and nothing is changed.

Counts can stay equal while a text moves into the wrong note, or is read after another page. So it reads the whole tag tree as one sequence, with every tag that holds each text, and compares:
- which texts, pictures and links are read, in which order, and in which tag
- spoken text and languages written into the page's own content, such as a corrected OCR word, and not on a tag
- each tag's type, heading level, language, spoken text, alt text, expansion, title and `/ID`; a table cell's scope, headers and spans; a table's summary; a list's numbering; placement and box; a link's description and target, also for a link that no tag names
- the document's language and title, and the bookmarks (title, level and page)
- from `record.json`: marked content, untagged and artifact characters, dangling index entries and failing veraPDF rules

`--expect FILE` names the changes that are meant, one a line with tabs between the fields: PDF, what (`+BibEntry`, `-Note`, `moved`, `Link Contents`; `@ 12` at its end for one page), how many, and why. "What" is a difference exactly as it is printed: a text lost and a text gained are two lines, `text gone` and `text added`. A line that matches nothing, or another number, fails, so an old excuse can't hide a loss. `--jobs N` compares N PDFs at a time. `--counts` reads only `record.json`: quick, but it can't see a wrong order. It exits with 1 on any difference that isn't expected.

It is the acceptance test for a change to the tags: run it against the last reference results.

Not compared, because `verify.py` checks them in each result: how the page looks, the tag index (ParentTree) and the index of tag IDs. Also not compared: spoken text over nothing that is drawn, and untagged text turned into decoration when there is no `record.json`.

### tools/intake_cases.py

Synthetic test PDFs, with no book content:
- an empty text object over a scan, an OCR layer, a text page
- placeholder and real tag trees (MarkInfo missing/false/true, Figure-only with alt)
- Japanese, vertical Japanese and Korean scans, with and without `OCR_LANG`

`python3 tools/intake_cases.py <out_dir> [--full] [--strict]` runs `intake.py --plan-only` on each, and prints PASS/FAIL per case and a summary line. The CJK cases SKIP when no CJK font is installed; `INTAKE_CASES_FONT` names one. `--full` also runs the whole intake on the two placeholder-tree cases. `--strict` (used in CI) counts a SKIP as a failure. Local, no AI.

### tools/reorder_case.py

It swaps one section with the next in a copy of a tagged sample (default hawaii3; pages unchanged). It runs `run_api.sh` on it with a hand-written reply holding only a `move_section` that undoes the swap. It checks:
- the audit's flag
- the review page's preview
- apply's move and log
- the restored order
- verify's section check: the swapped pair no longer flagged, nothing new

`python3 tools/reorder_case.py [--book hawaii3] [--moves 2] [--out DIR]`. With `--moves 2`, two pairs are swapped and put back by a list of two moves. It prints PASS/FAIL per check, and exits with 1 on any FAIL. No AI, veraPDF off; about 3 minutes. It also runs in CI (`pdf-validation.yml`, `reorder-case`).

### tools/handedit_case.py

It takes the result of a run from its saved reply, replaces one figure's image in an exported copy, brings it back for review (no AI call), writes its alt by hand, and applies it. It checks the figure found, the hashes, the safety checks and the alt texts, and prints what `apply.py` changed again.

`python3 tools/handedit_case.py [--case image|reorder|table] [--edit header|scope] [--book hawaii3] [--base output|original] [--insert-page start|middle|end] [--out DIR] [--ai-check [--ask]]`. PASS/FAIL per check, exit 1 on any FAIL. Local, no AI, veraPDF off.

- `--insert-page` (#195, with `--base original` and the image case) also adds a page to the edited copy and checks that the decisions follow their pages.
- `--ask` (#179) also checks a deferred figure drafted by a second saved reply.
- `--base original` (#105) edits the original and checks that the earlier decisions are carried onto it by content; `--book ilokano` runs it on an untagged PDF.
- A relative `DIR` is taken from the folder you run the tool in.
- `--case reorder` swaps a section in the copy's tag tree instead, and `--case table` changes a table's header cell (`--edit header` makes it a data cell, `--edit scope` flips its scope); the table case needs a book that has a table, `--book migrant`. They check that import lists only that change.
- With `--ai-check` it also runs the AI check from a saved reply it writes itself (no cost) and checks that the answer is only a suggestion until it is approved.

### tools/cap_sweep.py

**Paid unless `--dry-run`.** It sends a run's saved language requests again (its `record.json`, or `language_run.json` for a language step run alone), byte for byte, at a given cap (`--cap`; the language step's is now `LANGUAGE_PARALLEL`, #220), with the language step's retry rule and limit, to measure time, rate limits and cost per cap (#135 (parallel requests)).
- Each request is checked first against its record entry by sha256 and for data collection denied.
- Several run folders run side by side, one runner each, as a batch's `JOBS` would.
- `--dry-run` sends nothing and prints the expected cost and the worst case per cap and in all.
- It asks before sending (`--yes` skips the question) and never writes over an earlier run's folder.

### tools/ladder.py

**Paid unless `--dry-run`.** How many language requests can be out at once across several PDFs (#135 (parallel requests)). It runs the real language step (`name_languages.py`) on prepared run folders, a level at a time, each level's PDFs started together (each with its own `LANGUAGE_PARALLEL` and limits, raised for the test only through the environment; the PDFs of a level don't share the 96 limit, which is what the tool measures).
- After each level it counts the true peak from the requests' send and finish times, every 429 and failure, and each request's own time.
- It holds back the next level after any 429 or failure, a median request time more than 20% above the reference, or a worst case the credit left can't cover.

## Shared helpers (`lib/`)

| File | Role |
|---|---|
| `lib/tablegrid.py` | Who heads what in a table, from its cells' spans and the work order's reading of its rows; refuses a reading that doesn't fit, with a short code and the row (`Refused`, `CODES`, `check_leaving`). Used by `apply.py` and `lib/workorder_check.py`. No PDF here |
| `lib/tablecells.py` | What a table cell is made of: its spans, whether it is empty, and what keeps a title or note row from leaving its table. One rule, used by `apply.py` and `audit.py` (#82) |
| `lib/scantables.py` | Likely printed tables on a scanned page, from where its words stand, with the reasons (#227). `audit.py` lists them; nothing is tagged. See [What the audit tells the AI](digest.md) |
| `lib/runheads.py` | Which tagged headings look like running heads, by the whole printed line and its repeats on nearby pages (#227). A mark only: no heading is changed by it |
| `lib/ruleheads.py` | The headings that a rule added or changed after the AI's decisions, and what a person chose for each, `rule_headings` in the work order (#227) |
| `lib/printedlook.py` | How a heading is printed (its font, italics and capitals), in the digest beside its size and weight (#227). It only describes |
| `lib/pagefig.py` | Whether a page without tags is a drawing, which may be wrapped whole as one Figure, or a page of real text: one test for `audit.py` and `apply.py` (#223) |
| `lib/inputrole.py` | Which file `apply.py` and `verify.py` work on: the book's own PDF, intake's result, or a copy that a person edited (#223) |
| `lib/bands.py` | Which top and bottom lines are running heads and folios for the leftover-text step (#223), and the one area band text rules reach (`reach()`, #227, 137b): the top 70 pt and bottom 60 pt, or the page's first line in the top 15% and last line in the bottom 12%; shared by apply.py, lib/pagenums.py and lib/structrows.py |
| `lib/bandlines.py` | Whole printed lines at the top and bottom of the page: whether two are the same running head, allowing for OCR slips, and the signs that a line is the section's own title instead (#227). It only compares; nothing is hidden by it. `apply.py` uses it for the lines outside a hiding rule's pages and to keep a title in much larger type visible, `lib/edgelines.py` for the digest |
| `lib/oddlines.py` | Which lines hidden by a rule look like neither a running head nor a page number, and which of them are the label of a chapter or part, which screen readers read (#227). It only compares lines; `apply.py` keeps or hides them |
| `lib/morenumbers.py` | A person's choice about the page numbers a rule missed, or that no rule names, `page_numbers` in the work order: what the review page shows, the check of each entry, whether two entries name the same number, and the lines of the report (#227) |
| `lib/keeplines.py` | What a person chose for such a line, or for any other line a rule hides, `keep_lines` in the work order: which lines the review page offers, the check of each entry, and finding its line on the page, also for `verify.py`, which reads the notes around it (#227) |
| `lib/affixes.py` | Which hyphens at a line's end belong to an affix that the book cites ("ma-"), so that `apply.py` doesn't join it to the next word (#227) |
| `lib/listkids.py` | Tags that stand directly in a list (PDF/UA-1 7.2-19): which of them share a list item, and which lists are left for a person, for `apply.py` (#227) |
| `lib/ruleowners.py` | Which of the work order's hiding rules a line belongs to: all that hide a page number, and the one whose card shows a line a person keeps readable (#227) |
| `lib/linknames.py` | What a link on a contents page says, from the entry it stands in: the entry's words and its page, when the link leads to the page that prints that number (#227). It also puts right the spaces of a name: `readable()` and `without_silent_spaces()` (no space inside a word that the file draws in two pieces, one between two lines), `own_address()` and `address_in()` (none inside the link's own web address) and `spaced_as()` (as in the heading's accepted spoken text). A space goes only when the publisher marked it as not read, or when the letters stand as close there as inside a word: two words on a line set tight stay two. `pieces()` gives the name piece by piece, with the character each comes from; `without_silent_soft_hyphens()` reads a soft hyphen inside a printed line as what the page shows there, `without_soft_hyphens()` makes a word whole that a line end cuts, and `closed()` gives a printed piece of a web address as the address has it. `leads_there()` tells whether a link's address bears out a printed one: the same site and the same way on it, together with what the page prints before and after it. A piece without a site has to follow an address printed before it and is compared together with that one; where none is printed there, it has to begin with a sign that an address goes on with ("/", "-") and stand behind the link's site, up to the end of a part. `only_addresses()` lists for `verify.py` the links that say nothing but an address, or an address and the day it was read, each address once. See [Links and tab order](work-order.md#links-and-tab-order) |
| `lib/linkalts.py` | Which alt texts on links are a producer's scrap that says less than the link's printed words ("link object", a number the link doesn't print, "http" alone, the link's own address beside other words), so that `apply.py` takes them away and `lib/langboxes.py` reads the link's words. For `review.md` it puts those with the same text and reason on one line (#227) |
| `lib/tagnuls.py` | The NUL characters that some publishers' files have at the end of a tag's text: `apply.py` takes them off the alt texts, spoken texts, expansions and titles, and the report and the review page show an old alt text without them (#227). See [NUL characters at the end of a text](work-order.md#nul-characters-at-the-end-of-a-text) |
| `lib/edgelines.py` | What the digest says about the lines at the top and bottom of the page (#227): page numbers a screen reader still reads, in sequences with a pattern for a hiding rule, and on scanned books the running heads as whole printed lines, with the pages where the line may be the section's own title left out. It informs only; nothing is hidden by it. See [What the audit tells the AI](digest.md) |
| `lib/pagenums.py` | Lines that hold only a number where page numbers stand and are still read as text, in groups, for verify.py's report (#227, 70c); and which of them the book itself confirms as page numbers (`proof()`, 288), also on a page set a line or two longer. It only reads: `apply.py` hides them. `disputed()` finds the pages that print another number than their page label says, and `cited()` gives the reports the number to show |
| `lib/licencelinks.py` | The name of a Creative Commons licence, as the page prints it, for a link that says only the licence's address (227-deferrals-audit): the exact addresses, the printed name, and what else on the page rules it out |
| `lib/orphans.py` | Where on its page a text that no tag owns is read (`adopt_orphans`, #227): the drawing order suggests the place, the printed page confirms it or not |
| `lib/structrows.py` | The pipeline's own checks of problems the AI reports only sometimes: text a screen reader can't reach, running heads still read, and the "Structure to check" row (contents, contents items that hold several entries, notes, index, bibliography, chapter labels), for verify.py and report.py (#227, 124b); what is left for a person of the endnotes built from their printed lines, and notes marked with a star; and what stands on each page (tagged text, a picture, nothing), said beside an AI deferral about pages with no tagged text; and which AI deferrals the built contents pages answer. A report only: nothing is changed by it |
| `lib/equations.py` | The pages with numbered equations and the pages that use a math font, for verify.py's report and the evaluation's "Formulas" item (#227). A report only: nothing is described or changed, and equations without a number at the right are missed |
| `lib/digestcover.py` | What the digest shows of a kind that can't be shown whole: entries from the whole book, the total, and the pages left out; and the PDF's own bookmarks when they nest (#227) |
| `lib/digestfit.py` | What a long book's first request leaves out when it doesn't fit the cost or the model: one function gives the digest to send and what is left over (#227). See [What the audit tells the AI](digest.md#long-books-everything-is-shown-when-it-fits) |
| `lib/morepasses.py` | The additional requests for what is left over: how it is split, what each request gets, what its answer may decide, and the tables left to a person (#227). See [Additional requests](digest.md#additional-requests) |
| `lib/tablegroups.py` | Which tables of a book look alike: the examples for an additional request, and the check "Tables that look alike have the same headers" (#227) |
| `lib/headgroups.py` | "Lines That Look Like Headings" (#227): which lines look alike, which groups are offered, the odd lines in them, the level that fits, and a person's choice in the work order |
| `lib/autoclear.py` | "Applied Automatically" (#227): the few decisions the PDF itself proves (the title in the window's title bar, a white picture alone on its page, a rule that hides page numbers only, page numbers that no rule names), their evidence, and the check of the finished PDF against it: every number and every line it looked at (`covered`), the lines that a person left for screen readers (`kept`), and whether each skipped picture is still blank. Each result has its `version`, so that one with a part missing counts as incomplete and not as an older one. `optional_numbers()` finds those that no rule names |
| `lib/provennumbers.py` | The page numbers that no rule hides and that the PDF itself proves (#227): an offer of their own on the review page, applied automatically, with its evidence (see [Decisions applied automatically](review-page.md#decisions-applied-automatically)) |
| `lib/c2groups.py` | "Suggested Groups" (#227): similar decisions a person approves together, the checks of each press, and what the record keeps of it |
| `lib/picidentity.py` | Whether a picture looks exactly the same in several places: its pixels, colors and masks, and how each place draws it (#227). `lib/c2groups.py` groups repeated decorations by it |
| `lib/rankgroups.py` | The heading groups of "Suggested Groups" (#227): one group for each look and level, with the notes that need a closer look, and the outline of the book's headings |
| `lib/flatgroups.py` | "Tables and Lists – Converted to Text" on the review page (#227): which of these decisions are alike, what looks like a real table or list, and the words of each in the order they are read, with their place on the page |
| `lib/headfilter.py` | Which lines that look like headings the digest of a book with more than 200 of them shows: captions, running heads, page numbers and the like go last, and each line left out keeps its reason (#227) |
| `lib/topheads.py` | Which short lines at the top or bottom of a page are running heads or page numbers, and which the AI gets as possible headings (#227). It only judges. See [Lines at the top or bottom of a page](digest.md#lines-at-the-top-or-bottom-of-a-page) |
| `lib/repeatwords.py` | Which repeated single words near a page's edge belong to a running head, and which to the text of a book drawn word by word (#227) |
| `lib/tabletitles.py` | The mark for a line in capitals that may be the title of a printed table (#227). See [Titles of printed tables](digest.md#titles-of-printed-tables) |
| `lib/plainheads.py` | Headings in the size and weight of the body text, for the AI's list: the lines of the groups of `lib/headgroups.py`, and labels such as "Lesson 12" whose numbers rise through the book (#227). See [Headings in the body text's own size](digest.md#headings-in-the-body-texts-own-size) |
| `lib/samewords.py` | Lines that repeat a heading's words (#227): running heads that stand on one page or two, and lines in the size of the text with the words of a heading elsewhere in the book. It only informs. See [Lines with the words of a heading](digest.md#lines-with-the-words-of-a-heading) |
| `lib/headcover.py` | Which headings an answer says nothing about, which of them one more request asks about, and what `review.md` says of those still open (#227). See [Headings the answer leaves out](digest.md#headings-the-answer-leaves-out) |
| `lib/captionlevels.py` | One level for headings with the same words, also where they were the caption of a table or list that is taken apart (#227). See [Captions of tables and lists taken apart](work-order.md#captions-of-tables-and-lists-taken-apart) |
| `lib/captionplaces.py` | The page, words and style of a table's or list's caption, for its card and for `review.md` (#227). The digest gives only the first page of a list |
| `lib/joinheads.py` | Which chapter labels and subtitles can be read as part of their chapter's title, and why another can't (#227). It only plans: `apply.py` moves the text. See [Labels and subtitles read with their title](work-order.md#labels-and-subtitles-read-with-their-title) |
| `lib/labeljoin.py` | Chapter labels that are joined to the title below them without a decision: which wording counts as a label, what speaks against a pair, the choice `keep_apart` in the work order, and its rows on the review page. See [Chapter labels joined automatically](work-order.md#chapter-labels-joined-automatically) |
| `lib/joinedheads.py` | The headings that a label or a subtitle was joined to: the report's lines about them (without invisible control characters, and with a note when a row had one), which ones a person should listen to, where their section begins, and whether the text layer marks few of its word breaks with a space |
| `lib/labelplaces.py` | The chapter labels of a PDF and the words directly below each, so that a choice to keep a pair separate goes with an edited PDF only while that pair stands in it |
| `lib/markspeech.py` | Which words a screen reader is given instead of the printed ones by the marks in a page's content (`/ActualText`, `/Alt`, `/E`). Asked of a chapter label before it is joined, and of a restored line by `verify.py` |
| `lib/rulemisses.py` | The hiding rules that hid nothing: one entry for a person for all rules with one label, with their pages and numbers (#227). A rule whose lines were hidden in the PDF already gets no entry: record.json's `apply.rules_already_hidden` names it. `look_first()` puts the pages first where the finished PDF still has a line that the rule names (`likely_read`) |
| `lib/unhiddenheads.py` | Which running heads, tagged as headings, become ordinary text because the rule for them hid nothing (#227). See [Running heads that a rule could not hide](work-order.md#running-heads-that-a-rule-could-not-hide) |
| `lib/blankpics.py` | Which pictures are proven to be all white, so that the AI gets no image of them (#227). See [Blank pictures](digest.md#blank-pictures) |
| `lib/captions.py` | The whole caption beside a figure, a caption that stands later, and the one caption of a table or a list (#227) |
| `lib/digestrows.py` | Two small facts for the digest's rows (#227): the page that prints a table's or list's caption, and which marked text a heading's tag prints, for `lib/runheads.py` |
| `lib/reportoutcomes.py` | What `review.md` says of steps that ended without a result (#227): why Hawaiian and CJK pages were not read by the AI, requests that brought no usable reply, and the pages to look at first when a hiding rule hid nothing |
| `lib/scanpics.py` | How many separate photographs a page scan holds and where, and whether it looks like a page of plain text (#227) |
| `lib/tablereview.py` | Reads the cells of a printed table on a scan and offers them to a person beside the page (#227). `check()` and `sha()` guard the approval, and `build()` tags an approved table, all or nothing (see [Tables offered for approval](digest.md#tables-offered-for-approval)) |
| `lib/tablelines.py` | A second look for the printed line under a table on a scan, where the first one found none: the line can be tilted, worn or pale (#227) |
| `lib/tablechecks.py` | The checks of a table on a scan before it is offered, one for each kind of wrong reading found so far, and the note on a cell in which something is printed but no text was read (#227) |
| `lib/tablespan.py` | A table on a scan that goes on over the next pages: whether the pages hold one table, the one offer for it, and `build()`, which tags it over all its pages or not at all (#227). See [Tables over several pages](digest.md#tables-over-several-pages) |
| `lib/textpages.py` | Page scans that look like plain text, offered to a person as one group (#227): which pages can be offered, why the others can't, and the second look before a picture is taken out |
| `lib/textclumps.py` | Which page scans hold only text, tables and forms: what is inked beside the words once the ruled lines are left out (#227). `lib/textpages.py` offers them with the pages that look like plain text |
| `lib/workorder_check.py` | The checks every work order goes through before `apply.py`: used by `decide.py` on the AI's reply, and by `review_workorder.py` on a reviewed order |
| `lib/support.py` | Says whether the pipeline supports a PDF: PDF 2.0 and namespaced tags are not supported yet. `intake.py` stops such a PDF for a reviewer; `audit.py` and `apply.py` check again; `scan.py` reports it. A protected PDF (encrypted, but it opens) stops a new run at intake or the audit, never a run that exists already; so does a draft PDF from the review page (its **RemediationDraft** property, #227) |
| `lib/gaptext.py` | Text as a reader hears it: a space where the PDF has a gap but no space character (over 0.10 em and 2.5 × the line's typical gap; not where another tag's glyph fills the gap; after an accent drawn as a mark with no width, measured from the letter under it). Used for the digest and review.md, and for matching text rules; never changes the PDF |
| `lib/settings.py` | Small functions that read an environment variable at the moment they are asked (`is_one`, `not_off`, `numbers`, …), and the list of the variables that change what `apply.py` makes. New code reads its variables through it |
| `lib/peak.py` | Each step's peak memory, written at exit when `run_api.sh` asks (`PEAK_FILE`): the larger of the step's own peak and its largest child process's (the tagger and veraPDF run in Java, as children), to `timing_peak.json`, then record.json's `timing_peak_gb` (#167) |
| `lib/formcopies.py` | A copy of a shared drawing for each page that is tagged through it (#227): used by `intake.py` after auto-tagging |
| `lib/strays.py` | References in the tag tree to text not drawn where they point (#168): one reader of what each page and form draws (named property lists resolved), the repair `intake.py` runs after auto-tagging and `apply.py` runs on every PDF, and the two counts `verify.py` reports. See [Intake](intake.md) |
| `lib/listrule.py` | The one-item list rule: what happens to such a list, or why it is left alone, shared by `audit.py` (marks the lists in the digest) and `apply.py` (applies it) |
| `lib/contents.py` | A contents page read from its printed lines, one entry at a time, and the reasons a page is refused (#227). It only reads: `apply.py` writes the tags, `verify.py` reads the built pages again. See [Contents pages built from their printed lines](work-order.md#contents-pages-built-from-their-printed-lines) |
| `lib/contentsheads.py` | Which paragraphs are titles the contents page names, and the heading level of each when it is certain (#227). It only reads: `apply.py` writes the tags. See [Headings named by the contents page](work-order.md#headings-named-by-the-contents-page) |
| `lib/notelines.py` | Numbered endnotes read from their printed lines, one note at a time, where a chapter's own notes begin and end, and the reasons a section is refused (#227). It only reads: `apply.py` writes the tags, `verify.py` reads the notes again. See [Endnotes built from their printed lines](work-order.md#endnotes-built-from-their-printed-lines) |
| `lib/dropcaps.py` | A paragraph's large first letter that stands in a tag of its own (#227): which letter belongs to which paragraph, from their places, their sizes and the word they make. `apply.py` moves it. See [Large first letters](work-order.md#large-first-letters) |
| `lib/readorder.py` | The reading-order rules: which tags count as sections, which are read away from their printed place, one read after a section that skips its pages included (#227; `verify.py`, the review page and the hand-edit check), and the one `move_section` match `apply.py` uses and the review page previews. Also the digest's one-line form of a section, and the order inside a page: text that jumps back up a column, and pages read across their columns (#227) |
| `lib/latetext.py` | Text that is read far after its page (#227): what counts as such a text, the places a person can choose, how a tag is found again, the choice in the work order, and the check of the finished PDF. `apply.py` makes the move. See [Text that a person moves](work-order.md#text-that-a-person-moves) |
| `lib/latefig.py` | Where a figure or table that is read far from its page goes back into the text (#227): the section, the place between two whole paragraphs, what counts as a caption, and why there is no place. `apply.py` makes the move. See [Captions and figure order](work-order.md#captions-and-figure-order) |
| `lib/colorder.py` | The order of the tags on a scanned page printed in columns (#227): which pages are read across their columns, how the order of a second auto-tagging without the page images is taken over, and why a page is left alone. Called by `intake.py`. See [Intake](intake.md#5-auto-tag) |
| `lib/hiddenlines.py` | Lines of the text that the auto-tagger marked as decoration by mistake (#227): which hidden lines are no running head or page number, how one gets its tag back, the check of the result, and the lines the report lists for a person. Called by `intake.py` and `report.py`. See [Intake](intake.md#5-auto-tag) |
| `lib/restoreline.py` | Lines that intake left hidden, read aloud again at the end of `apply.py` (#227): which ones, the checks, and the words for `review.md`. See [Hidden lines that are read aloud again](work-order.md#hidden-lines-that-are-read-aloud-again) |
| `lib/restorecheck.py` | The same lines, found again in the finished PDF for `verify.py`: is each read once, at its place, by the tag that the log names? (#227) |
| `lib/scripts.py` | Which CJK script a run is in (hangul, kana, Han-only, mixed with Latin), and what language tag it needs against the document's language. Shared by `audit.py` (the digest's `cjk_runs`) and `apply.py` (the language step) |
| `lib/wordsheets.py` | Draws the numbered sheets of OCR word crops for `audit.py` |
| `lib/ocrwords.py` | Which OCR words in a scanned PDF look misread, and where words break (spaces, and gaps by `gaptext.py`'s rule). Used by `audit.py` for the word sheets. See [OCR words](ocr-words.md) |
| `lib/reread.py` | Which scanned pages are offered for a new OCR reading, and what that reading lost (note numbers) or left out (characters the check saw) (#227). Local; it reports them and changes nothing. See [Intake](intake.md#which-pages-are-read-again) |
| `lib/sideways.py` | Which scanned pages are printed sideways and were read as if upright, or have little or no text (#227). Local; it reports them and changes nothing. Its record has one reader (`kinds`), used by the table drafts, the page pictures offered as text and the guard on hiding a page scan (`unreadable`, which leaves out pages whose text is mostly numbers). See [Intake](intake.md#an-existing-ocr-layer-on-scanned-pages) |
| `lib/cjkpages.py` | Which pages of an existing OCR layer intake looks at for dropped Chinese, Japanese or Korean characters: glossary pages, and pages with many marks the layer has no text for (#227). Local. See [Intake](intake.md#an-existing-ocr-layer-on-scanned-pages) |
| `lib/pagereads.py` | Which scanned pages are mostly Hawaiian or hold a passage of it (`audit.py`), and how a page's reading is paired with the OCR words, place by place (`apply.py`). See [OCR words](ocr-words.md#pages-read-whole) |
| `lib/langtag.py` | Checks and tidies a BCP 47 language tag. Used by `apply.py` (`/Lang` spelling) and `decide.py` (the work order's `document.lang`) |
| `lib/langtrial.py` | Pre-review language trial pass (#187): builds the all-forms trial work order for `review/core.py::dry_run()` (which runs `apply.py --trial=lang`, stopping once the language result is final, #220), persists compact `trial_lang.json`, and provides standalone kana/Hangul fixed-rule prediction when `REVIEW_DRYRUN=off` |
| `lib/ocrlang.py` | "Suggest language with AI" (#211): which pages are sent (with the CJK page search for a Chinese, Japanese or Korean question with fewer than 4 flagged pages, saved in `_intake/ai_lang_cjk_search.json`), the prompt, the reply's reading (one offered code or none), and the files it keeps in `_intake/`; `cjk_probe_todo` is the order intake's CJK stop reads its pages in |
| `lib/glyphtext.py` | Detects tiny glyph images inside running text (#125) and provides H1 human-review provenance helpers (`strip_ai_provenance`, `is_person_decision`) |
| `lib/langtag_registry.json` | The IANA Language Subtag Registry's language, script, region and variant subtags (File-Date 2026-11-18, downloaded from iana.org and converted by `tools/langtag_registry.py`: each variant with its Prefix, each deprecated region with its Preferred-Value, each language's Scope): what `langtag.custom` checks a reviewer's "Custom tag" against |
| `tools/langtag_registry.py` | Converts the IANA registry's text file into `lib/langtag_registry.json`; `--changes-since DATE` lists the subtags added or deprecated after a date |
| `review/approvals.py` | The two decisions only a person can make beside the page (#227): building a table from a scan's words, and treating a page picture as text. Loads the offers, records who approved what, and refuses an approval once anything shown has changed |
| `review/leftasis.py` | "Leave it as it is", said by a person in the five sections where nothing changes without a choice (#227): the choices in the draft (`left_as_is`: the item, a hash of what was shown, the name and the day), those that still fit for `review.json` and the next session, and the words beside the report's findings. Never in the work order |
| `review/ahead.py` | What the review page needs, worked out as a run stops for review and kept in the review's `_audit/` (`lang_untaggable.json`, and `suggested_groups.json` through `lib/c2groups.py`), so that the page opens sooner (#227). Anything that can't be worked out ahead is worked out by the page itself |
| `review/boxes.py` | The boxes that Acrobat draws around language tags (`lib/langboxes.py`), worked out in a process of their own, so that a long book doesn't hold up the review page (#227) |
| `review/workers.py` | The server's threads and processes that work in the background (#227). Once the server closes, none starts any more, and those under way are ended and waited for before their files are removed |
| `review/prepared.py` | Whether a first review's files are there and whole, and the local step that makes them when an interruption stopped the run before it could. No model |
| `review/altapplied.py` | For an edit by hand that changed alt texts only: do the pipeline's own steps change more? (#227, see [Editing the PDF by hand](hand-edits.md)) |
| `review/restorelines.py` | "Hidden Lines to Check" on the review page (#227): which lines are offered, and the check of each choice against the run's own record. The line's id, the reasons and the choices come from `lib/restoreline.py` |
| `review/notices.py` | What a reopened review says about the finished PDF: the joined headings to listen to, and the captions of hidden pictures. Read from the record, only while the PDF on disk is the one it describes and the one that the review session recorded; the session's own record is read again each time, also when the rest was kept in memory. A notice links to its section of the report, or to the whole report when there is no single section for it. Never a choice and never counted |
| `review/addform.py` | "Add a word form" on the review page (#176): the search for a typed word or phrase in the PDF's text, the places that can take a tag, and the check of an addition's places |
| `lib/tagnotes.py` | What the report says of the tag-tree index entries that were cleared, by page, and of each empty tag that was kept: why, and how to find it. The identifiers stay in `record.json` |
| `lib/sections.py` | `review.md`'s content as data (see [lib/sections.py](#libsectionspy)) |
| `lib/origin.py` | The AI request behind a run's work order, for the cost per page (see [lib/origin.py](#liboriginpy)) |
| `lib/release.py` | The accessibility evaluation's rules, with no writing (see [lib/release.py](#libreleasepy)) |
| `lib/costs.py` | The money rules in one place (see [lib/costs.py](#libcostspy)) |
| `lib/costread.py` | What a run's files say that its AI requests cost, and whether all of it can be read (see [When a cost can't be read](#when-a-cost-cant-be-read)) |
| `lib/langrecord.py` | What the review page and the report read of the language step's own record (`language_run.json`), and whether a part of it is lost (see [When a cost can't be read](#when-a-cost-cant-be-read)) |
| `lib/savedreply.py` | Whether a PDF can be finished from the AI's reply saved in its run folder, with no request. It also checks which PDF the answers are for, and keeps the recorded charge (see [When a cost can't be read](#when-a-cost-cant-be-read)) |
| `lib/damage.py` | What a person reads about a damaged file, on every page and in the terminal: which file, what is wrong with it, the money, and a next step that works |
| `lib/sendcheck.py` | Checks before a paid step, and again right before every AI request, that the PDF is the approved one (for the check of a hand edit, the edited copy and the requests) and that the costs of the PDF and of its whole batch can be read. `lib/aisend.py` sends no request that didn't pass it |
| `lib/staffwords.py` | The sentences many of the app's messages end with, such as where to report a problem |
| `lib/plainerrors.py` | The plain words for a file that couldn't be read, written or moved: the reason when it is known (the disk is full, no permission, a file in use or missing), and what to do. The technical text goes to the log |
| `lib/booklist.py` | A batch's list of PDFs, read the same way by `batch_api.sh` and by the app, with its fingerprint and the fingerprint of the PDFs. It refuses a name that a list can't hold (see [Batch runs](batch-runs.md#names-a-batch-cant-use)) |
| `lib/costhistory.py` | The Expected Cost, learned from past AI requests (see [lib/costhistory.py](#libcosthistorypy)) |
| `lib/cost_seed.json` | The Expected Cost's committed starting history, numbers only. Built by `tools/cost_seed.py`; `tools/cost_backtest.py` tests the method on it |
| `lib/dates.py` | Dates and times as a person reads them ("October 31, 2026", "4:32 PM"), wherever the app, the dashboards and review.md show one. The same rule is in `webapp/panel.js` and `review/page.html` |
| `lib/headlist.py` | The result's headings in reading order (the record's `apply.headings`, and `reviews/heading_list.json` while a result is reviewed again), and what a person's choices do to their levels (#227) |
| `lib/runlock.py` | The record lock: one writer at a time of a finished run's record.json, review.md, review.html and release/ (`<run>/.record.lock`, flock, not re-entrant, a bounded wait) |
| `lib/todo.py` | The report page's "To-Do" steps, one for each requirement of "Ready to Ship?" that is still open, worked out each time the page is built (#223) |
| `lib/verarules.py` | Which rules of the pinned veraPDF profile really ran, and when two results can be compared (#227) |
| `lib/glance.py` | The "Overview" numbers for a finished run, from `record.json` and `review.md`; shared by `report.py`, `report_html.py` and `review_ocr.py` (see [lib/glance.py](#libglancepy)) |
| `lib/plainwhy.py` | The plain sentences of the "Deferred" list: what each row says is wrong and what to do, worked out from the record. Also which rows an approval of the OCR text, or the check of the Hawaiian pages, closes (#227) |
| `lib/notapplied.py` | "Decisions Not Applied" in plain words: the kind of each decision, what the AI wrote for it, its page and the reason |
| `lib/reportlocal.py` | `review.md`'s lines about what the pipeline did by its own rules: spaces added to joined headings, captions of hidden pictures made ordinary text, and how many places the pipeline deferred |
| `lib/report_helpers.py` | Small wordings that the report's tables share: a whole text in one cell, marks for control characters, a count that was not made |
| `lib/report_html_helpers.py` | Small parts of `review.html`: the notices under "Ready to Ship?", the count of language tags not placed, and the script that empties a section's search before a link leads into it |
| `lib/samerows.py` | The pairs of findings that say the same about the same pages, and are one row on the "Deferred" list with both sources (#227) |
| `review/hawaiian.py` | "Pages in Hawaiian" on the review page: the pages, their finished text, and the record of the check (see [Pages in Hawaiian](review-ocr.md#pages-in-hawaiian)) |
| `lib/plpages.py` | Reads each page once with pdfplumber, and keeps only what `audit.py` and `apply.py` use: characters (with `unread` on a space that the publisher marked as one that isn't read), image boxes, size and the visible area (CropBox). `visible()` works that area out for every step that needs it, `verify.py` included, also on a page cut more on one side than on the other or turned (`/Rotate`). `in_pdf()` and `as_seen()` turn a place on the page as a person sees it into the PDF's own coordinates and back: a Figure's box, a bookmark, and the text boxes intake leaves out when it measures a page's ink |
| `lib/hecheck.py` | The AI's check of a hand edit: what is sent, the reply cut to it, the saved answers and the estimate; built on `lib/figpasses.py` |
| `lib/handedit.py` | What changed in a PDF edited by hand, for `handedit.py import`: the images on each page by their data's sha256, each Figure and the images it holds, the figures whose image is new, and a copy with their old alt text removed |
| `lib/altonly.py` | Whether two PDFs differ in nothing but the alt text of their figures, for a copy edited by hand (#227). See [hand-edits.md](hand-edits.md) |
| `lib/contentops.py` | The content-stream operators `verify.py`'s untagged-content loop acts on, and the filter that asks pikepdf for those only (an inline image named `BI ID EI`, all three); the loop and the filter share this one list; also `MC_FILTER`, `BDC` and `Do` only, for `verify.py`'s marked-content pass over forms with their own `/StructParents` (#220) |
| `lib/spokenwords.py` | Where the work order's spoken text goes (#180): the printed words it changes (letter case, joins, line-end hyphens) and the spaces it adds, read from the characters and the gap text; the plain-words outcome the review page and review.md show. What it records: [lib/spokenwords.py](#libspokenwordspy) |
| `lib/apply_spoken.py` `op_split_words` | Words split by a space inside a line (#177): record.json's `apply.split_words` holds the words found (`found_compounds`: the hyphenated compounds among them; `found_unmarked`: those with a space that has no publisher's mark; `found_both`: those of them that have a marked space too), joined (`joined_unmarked`), and left by reason (`left`, `refused`), how many Spans were written, and every marked space by pattern (`marks`); `verify.split_words` the check of each Span, the count, `compounds`, `marks`, the words that sit inside a tag with a spoken text of its own (`under_spoken_text`, must be 0) and those whose narrow spaces may be real ones (`may_be_real_spaces`, not among the words found). With the step off it holds only `off` |
| `lib/noroomwords.py` | Tells a word that is drawn with a space inside it that takes no room ("specifi c") from two words set close together ("See also"), from the places of the characters alone. Two words in small letters with almost no room between them, on a line of wide spaces, look like one to it. `word_ends()` tells whether a word ends where the next one is placed apart without a space character. After a single letter it does, unless other words beside it prove that the file draws its justified spaces there. `say_which()` notes on each narrow space what its whole line says of it, for a link that has only a part of the line. `says_nothing()` tells whether the publisher marked a space as one that isn't read |
| `lib/apply_scanhyphens.py` | The last step before the save: in the hidden text of scanned pages, replaces the hyphen of a word broken at a line end by a soft hyphen at the same place. Each page it changes is read again. record.json's `apply.scan_hyphens` holds the words found, changed (`marked`), and left by reason, and every soft hyphen with its place and font (`written`). See [Broken words on scanned pages](work-order.md#broken-words-on-scanned-pages) |
| `lib/lineendfont.py` | The hidden font of those soft hyphens (`HiddenLineEnd`): it draws nothing and has the width and height of each hyphen it replaces. Also which printed hyphen each one stands for, so that an approval of the OCR text still holds (#227) |
| `lib/verifyhyphens.py` | `verify.py`'s checks of the joined words and of the soft hyphens on scanned pages. It finds each of those soft hyphens again in the finished PDF (`verify.scan_hyphens`: `verified`, `problems`) and names any other one that came or went |
| `lib/hyphenlines.py` | What `review.md` says about them: the line on line-end hyphens, the line on words split inside a line, the row in "Automated Checks" and the section "Marks for Broken Words" |
| `lib/apply_backmatter.py` and `lib/backmatter.py` | Bibliography entries and the index (#209): `lib/backmatter.py` finds them (publisher styles, or a heading and the entries' shape); `fix_backmatter` in `lib/apply_backmatter.py` adds `BibEntry` and `Index` after every Span is written. record.json's `apply.backmatter` holds the sections tagged, the refusals with their reasons, and per section the paragraphs left out of it as prose or a list of names (`left_out`: page, opening text, why); `verify.backmatter` the count and where each tag sits |
| `lib/hyphens.py` | Words broken by a hyphen at a line end (#176): the finder, break or keep, rule 2's position test, and the check of a spoken text against the print (one copy for `apply.py` and `verify.py`). What it records: [lib/hyphens.py](#libhyphenspy) |
| `lib/evidence.py` | What the automated checks found for each of the evaluation's 17 checks ("Passed", "Found", "None Found", "Requires a Person", "Not Checked", with a sentence), worked out from `record.json` when a page is drawn and never stored. The report's scorecard and the evaluation page read it. Changes nothing |
| `lib/contrast.py` | Text contrast (#226): starts and collects the check for `verify.py`, groups what was measured, and holds every word the report and the evaluation page show about it. Standard library only. See [Text contrast](verapdf.md#text-contrast) |
| `lib/contrast_measure.py` | Measures the contrast of a PDF's drawn text and of the colored words in its scans, with PDFium and numpy. Runs as its own process; `python -m lib.contrast_measure FILE.pdf` prints the result as JSON. Changes nothing |
| `lib/plumb_fix.py` | Fix for pdfplumber's nested marked-content bug. Required; imported before pdfplumber reads a page |
| `lib/pikeloops.py` | Makes pikepdf's loops over a list or an instruction faster (#227): the same items in the same order, without an exception that pikepdf 10.5.1 raises and catches at the end of each. Imported wherever pikepdf is. With another version of pikepdf it changes nothing, and `tests/test_pikeloops.py` fails until that version has been looked at |
| `lib/pdfium_fix.py` | Closes PDFium's pages and documents as soon as nothing uses them, in the thread that used them (#227). pypdfium2 leaves them to Python's clean-up, which could close one while another thread draws a page, and the program could crash. Imported wherever pypdfium2 is; changes no result. Written for pypdfium2 5.7.1: with another version, `tests/test_pdfium_fix.py` fails until that version has been looked at |
| `lib/places.py` | The computer's places for page work (#227): up to six, shared by all PDFs that are processed at the same time. Each page that Tesseract reads for `intake.py`, `apply.py` or `suggest_ocr_lang.py` takes one, in turn, and a program that ends gives its places back by itself. The helpers of `lib/pagework.py` take the same places. See [Intake](intake.md) |
| `lib/pagework.py` | Works on a long PDF's pages in several processes and hands the results back in page order (#227), for `intake.py`, `audit.py`, `apply.py` and `verify.py`. A helper process runs only while it holds one of the places of `lib/places.py`. When one fails, its pages are worked on again by the step itself and the log says so. See [Page work in several processes](intake.md#page-work-in-several-processes) |
| `lib/verifypages.py` | What `verify.py` reads on every page of the original and the result: whether it looks the same, its text, spoken text and what is hidden. One page at a time, so that `lib/pagework.py` can spread the pages. Also the pages that the findings about the tag tree are on, and which references in the tree name an annotation that is gone. Changes nothing |
| `lib/verifier.py` | For `verify_model.py`: picks the decisions, writes the questions without the first answer, judges the replies and scores them |
| `lib/firstrequest.py` | Sends the work-order request, once more when the first try brought nothing usable, counts each charge once, and reads the answer (#227). See [When the first request fails](options.md#when-the-first-request-fails) |
| `lib/requestbudget.py` | What a work-order request can cost at most with any model, from OpenRouter's prices, and whether the dollar limits have room for it (#227). See [Costs with other models](models.md#costs-with-other-models) |
| `lib/aisend.py` | One runner for the AI requests of the paid steps after the work order (#135): figure requests and page readings `AI_PARALLEL` at a time, the language step `LANGUAGE_PARALLEL` at a time (more than 16 only while `BOOKS_AT_ONCE` PDFs stay at or under 96 in all, #220; `AI_PARALLEL` when only it is set) |
| `lib/figpasses.py`, `lib/replies.py` | Alt text for figures past the image limit (#63), and those requests' saved answers beside a saved reply. `lib/replies.py` also tells the forms of a saved reply apart (#227), and keeps the answers of a run that stopped partway |
| `lib/resumepass.py` | A paid run that stopped partway goes on from its answers (#227): what each request asked, which answer came, the state of each request and its cost in `attempts.json`; which answers the next start can use, and what the log says about them |
| `lib/replay.py` | Saved AI answers used again: writes a reply and the files of the steps after it as one bundle, checks it before anything is applied, and records what each answer was used for (`REPLAY_MODE`, see [Batch runs](batch-runs.md#exact-replays-and-comparisons)). Used by `run_api.sh`, `batch_api.sh` `FROM=`, `--replay-to` and `tools/regression.py` |
| `lib/replayevidence.py` | What the AI was shown, as short hashes item by item, and the difference between two audits |
| `lib/applysource.py` | The settings that "Apply" on the run page starts a waiting run with. It refuses when the file that was reviewed can't be proven to be the same (#227) |
| `lib/figuresleft.py` | After an edit by hand: the note that says which figures a person left where they were read in the earlier version (#227). See [Figures the executor moves back](review-reading-order.md#figures-the-executor-moves-back-to-their-page) |
| `lib/carryover.py`, `lib/pagemap.py` | An earlier run's decisions carried onto an edited original by what their targets hold (#105), and which earlier page each edited page is (#195) |
| `lib/tagdiff.py` | What a hand edit changed in the tags (#101): reading order, tables, headings, tags removed |
| `lib/editlinks.py` | The link between a run and the runs made from hand-edited copies of it (#62), for the run page and the dashboards |
| `lib/cjkocr.py` | CJK OCR checks, and the AI's page readings matched to the OCR's lines (#119). Local |
| `lib/hanreading.py` | The reading printed beside words in Chinese characters alone, and what it shows about their language (#123, #124) |
| `lib/langcands.py` | The language step's candidates: words and passages that may be in another language, found locally (#118) |
| `lib/langfilter.py` | Which of those candidates need no question: scientific names, and a dictionary's own language, given once for the book (#162) |
| `lib/dictlayout.py` | Where a dictionary's entries begin, and its columns, for `lib/langfilter.py` (#162) |
| `lib/langjoin.py` | How the candidate finder reads a page's words across marked-content runs (#150, #161) |
| `lib/langreq.py` | The language step's requests and replies: builds them from the candidates and turns the decisions into `language_parts` |
| `lib/langresult.py` | What the executor actually tagged, per word form, so the review page and `review.md` match the result |
| `lib/latinlist.py` | Latin dictionary marks on the review page's Languages rows (#141); they decide nothing |
| `lib/mcsplit.py` | Tags part of a marked-content run by splitting it into new runs (#118) |
| `lib/keptscans.py` | Page scans intake kept as figures (#128), and the guard on their alt text, with a person's decision on a text it refused or listed (#227); the pages whose scan is not hidden on the AI's decision alone, because their text may not be usable (`unreadable`, #227), and those of them that intake kept for that reason (`kept_for_text`) |
| `lib/auditrows.py` | What the audit marked for a person, as check rows and `review.md` lines (#227) |
| `lib/intakenotes.py` | Intake's own notes in words for library staff: the languages of an OCR setting by name, and the notes of older `intake.json` files as they are worded today. Only the pipeline's own phrases change, only in the report; the saved file and quotations stay as they are |
| `lib/intakerows.py` | What intake found about the OCR text that only a person can settle, as check rows, `review.md` lines and "Check Before Approving" on the review page (#227) |
| `lib/lowres.py` | Figures whose images are drawn at a low resolution (#97) |
| `lib/ocrtext.py` | A page's text as a screen reader gets it, read from the PDF with its spoken text: what an approval of the OCR text is compared with (#227). Local |
| `lib/ocrpages.py` | Which pages require an approval of the OCR text, and which have it; and a person's decision about each scanned page without OCR text (#227). `lib/glance.py` writes the words from it |
| `lib/notextflags.py` | Why a scanned page without OCR text has to be looked at by itself (#227): first or last page, named in the contents, a sign of text |
| `lib/prepinput.py` | Keeps the OCR text that intake takes off a page, and puts it back in a temporary copy of the input when a person asked for it (#227); for `intake.py`, `apply.py`, `verify.py` and the review page |
| `lib/ocrfix.py` | A reviewer's correction of a page's OCR text (#210, #215): what the review page and `apply.py` share |
| `lib/ocrgap.py` | Whether the OCR left room on a line for a word that it missed, and where that word can be written (#215) |
| `lib/wordgaps.py` | The words of a page whose OCR text was rewritten, counted before and after, to find words that ran together or came apart (#224) |
| `lib/okinaplaces.py` | The places where the ʻokina that a reading begins with was not written, and how `review.md`, the word's card and the pipeline's own list say so |
| `lib/linksentence.py` | The sentence that a web address stands in, which becomes the name of its link; for `lib/apply_links.py` |
| `lib/linkentry.py` | Whether that sentence only points to the address, gives a date or has no other words, and the rest of the entry that names the link then, where the text has the shape of one entry with one address and no sign of a second work. It reads the punctuation and the wording alone |
| `lib/textmodes.py` | Which marked text of a page is drawn invisibly (the hidden text of a scan), also in a form that takes over the text mode of the page that draws it |
| `lib/hidfont.py` | The blank font a corrected or AI-read word is written in where another program made the OCR layer (#224) |
| `lib/opwords.py` | Which text operators draw each letter of a word, and a new spelling shared over them, for OCR text drawn in pieces (#224) |
| `lib/tagfix.py` | Two checks around intake's auto-tagger (#127), and what a form XObject holds and where it is drawn, for the audit and the executor |
| `lib/fontname.py` | A font's name as text, whatever bytes it holds |
| `lib/titles.py` | Title Case for the labels the app and the dashboards show |

### lib/apply_*.py

`apply.py` runs its steps in order; the steps themselves are in these modules. What one run works on and keeps is a single object, `ApplyRun`, which every step takes first. The modules keep nothing themselves, so nothing of one PDF can reach the next.

| File | Role |
|---|---|
| `lib/apply_run.py` | What one run works on and keeps (`ApplyRun`), how it starts, and how its steps record what they did |
| `lib/apply_tree.py` | Reading and writing the tag tree, and the index kept of it (see [Testing](testing.md#applypys-kept-tag-tree-index-and-its-check-mode)) |
| `lib/apply_text.py` | The characters of runs and tags, and the pages and boxes they stand on |
| `lib/apply_forms.py` | Which stream draws a marked run, the page's own content or a form XObject (#165), and what that stream holds |
| `lib/apply_parts.py` | What a step asks before it moves, retypes or removes a tag, and the small writes that go with it |
| `lib/apply_headings.py` | Heading levels, joined heading lines, and the words that a rule or a person makes a heading |
| `lib/apply_moves.py` | The reading order: sections, texts and figures moved to where they are read |
| `lib/apply_lists.py` | Lists, contents lists and notes, and what only looked like a list |
| `lib/apply_scantables.py` | Tables of scanned pages that a person approved beside the page, on one page or over several |
| `lib/apply_tables.py` | Tables: a table's own children, header cells and their direction, and whether an approval still holds |
| `lib/apply_figures.py` | Alt text and captions, and untagged pages that hold a drawing |
| `lib/apply_captions.py` | The caption of a small picture that was hidden as decoration becomes a paragraph (see [Captions of hidden decorative pictures](work-order.md#captions-of-hidden-decorative-pictures)) |
| `lib/apply_links.py` | Links: their tags, their alt text, and the words that say where they go. `links_by_heading` in the log lists the links that took the spaces of their heading's spoken text. `settle_line_ends()` makes the words whole that a line end cuts in a link's sentence, once the hyphen step has joined them |
| `lib/apply_language.py` | Language tags: which runs get which language, and which places are refused, with the reason |
| `lib/apply_langpass.py`, `lib/apply_langsplit.py` | The late work of the language step: runs that hold a language place or a spoken text are split, each page is drawn again and compared, and only what passed is written |
| `lib/apply_speech.py`, `lib/apply_spoken.py` | The work order's spoken text, narrowed to the words that differ from the print (#180), and words read as one although they are printed in pieces (#176, #177) |
| `lib/apply_joinspace.py` | The missing space where two printed lines of a joined heading meet, as a spoken text on the word beside it (see [Spaces in joined headings](work-order.md#spaces-in-joined-headings)) |
| `lib/apply_ocr.py` | Hidden text of scanned pages: page readings and a person's corrections |
| `lib/apply_ocrwords.py` | Each misread word form that the work order names, given its printed spelling wherever it stands. `no_mark` in the log counts the places where the printed ʻokina was not added, and `okina_left_out` says why and what became of each |
| `lib/apply_ocrlayer.py` | An OCR layer as it stands: its fonts' codes, its words, and the operators that draw each word |
| `lib/apply_ocrwrite.py` | The one writer of corrected text into a scanned page's hidden text |
| `lib/apply_hiding.py` | The hiding step: what the work order's rules name (running heads, page numbers, decoration) is marked as an artifact. `hidden_pictures` in the log says where each hidden picture stands on a page without text (an empty list when there is none), so that `lib/autoclear.py` can look at it in the finished PDF |
| `lib/apply_artifacts.py` | What stands around the hiding step: what it starts from, the page numbers the book confirms, and page pictures hidden in favour of the page's own text |
| `lib/apply_bands.py`, `lib/apply_wholelines.py` | The lines at the top and bottom of a page that a hiding rule names; each is hidden whole or not at all |
| `lib/apply_untagged.py` | Text that no tag holds: outside the visible page, left out by the original, or cut off from the tree |
| `lib/apply_paths.py` | Untagged lines and boxes that carry no content, made decoration |
| `lib/apply_back.py` | A book's paragraphs and lists, read for the steps that build its back matter, contents and notes |
| `lib/apply_backmatter.py` | Bibliography entries and the index |
| `lib/apply_contents.py` | Contents pages written again from their printed lines, and the headings they prove |
| `lib/apply_notes.py` | Numbered endnotes of an auto-tagged book, read from their printed lines |
| `lib/apply_fonts.py` | The PDF's fonts put right, and the check that an edit leaves a page looking the same |
| `lib/apply_finish.py` | What is put right in every file: the root, the title, the role map's loops, empty tags, and children that a table or list may not hold |
| `lib/apply_outline.py` | Bookmarks made from the heading tags when the file has none |
| `lib/apply_index.py` | The index from marked content to tags (ParentTree), made to match the tag tree at the end |

### lib/intake_*.py

| File | Role |
|---|---|
| `lib/intake_text.py` | Comparing and scoring text for `intake.py`: error rates, marks and math symbols, and what a CJK probe read on a page |
| `lib/intake_language.py` | Which scripts a book's pages show, which scanned pages to sample, and the OCR language suggested from them |
| `lib/layersample.py` | Which pages of an existing OCR layer are looked at for Chinese, Japanese or Korean text that the layer lacks, three of them near the end of the book (#227). See [An existing OCR layer](intake.md#an-existing-ocr-layer-on-scanned-pages) |
| `lib/intake_pages.py` | Page geometry: the visible area, two-page spreads, tag coverage, and whether a page looks and reads the same after a step |
| `lib/intake_report.py` | `intake.md`, its overview and the one-line summary, written from `intake.py`'s record |

### lib/sections.py

`report.py` writes `review.md`'s lines as before. A line can carry a key, its pages, and the parts only PDF/UA requires. `to_sections()` turns them into `record.json`'s `sections`, and `render_md()` gives back `review.md` line for line. `review.html` leaves out the PDF/UA-only lines and parts by this field, not by matching phrases.

### lib/origin.py

A reused reply (FROM=, REPLY=, a review's re-apply) carries the original call's cost, model, prompt and date. They come from `run.original_call`, a reply's `.meta.json`, or a record beside the reply with the same reply text. It writes `record.json` `ai_call` with the cost per page, and "not recorded" only when none is kept anywhere.

### lib/release.py

- the checklist, once, for the page, the command line and review.md, with its retired items
- checking results, and which results count for which file (by sha256)
- completeness and issues noted, and the evaluation line
- the status: Not Ready, Pending Evaluation, Ready, Shipped
- review.md's evaluation section

### lib/costs.py

The default dollar limits, each kind's output room, a step's Max Estimated Cost, limits and credit, the fingerprint, and the bounds a "Start remediation" passes on (MAX_USD, BOOK_MAX_USD, BATCH_MAX_USD). Also the actual cost after a run and its one wording, and a batch's totals and what it has spent. `reply_cost` reads what one AI request cost from OpenRouter's reply, for every step: with a key that bills an AI provider's own account (BYOK), OpenRouter's fee and the provider's charge together.

The estimate's `caution` is `"dictionary"` or `"catalog"`, and absent for every other PDF. `caution_of` sets it from what the free language step wrote (`dictionary_hint`, and `catalog_mode` in the count of word forms not sent). A hint whose only sign is the page layout gives no caution, because ordinary prose can have such a layout. The dictionary settings are still offered then, and say that some pages are laid out like a dictionary. The run page and the batch page show it before the AI is paid; no cost, limit or fingerprint reads it.

### When a cost can't be read

A cost that can't be read is never taken for $0 (`lib/costread.py`). It can't be read when its file is there but isn't the JSON it should be, when a value in it is of another kind, or when an amount is not a sum of money (a text, `true`, less than 0). A file that was never there, a run with no request yet and a reused reply are no damage. The files are `run.json`, `attempts.json`, `page_reads_run.json`, `language_run.json`, `_handedit/ai_check.json` and `_intake/ai_lang_suggestion.json`. A finished PDF's `record.json` has the same costs, so it stands for a damaged working file.

A file that contradicts itself can't be read either: a total that is empty or 0 while the same file lists charges (its requests, pages or figure requests), or an answer with tokens and no cost. What the charges add up to is then shown as the part that can be read. The same holds for a `record.json` that has no cost for a step whose own file has one. A request that ended with an error may have tokens and a cost of exactly 0.

- **What is shown:** the part that can be read, then "not including some charges in a damaged record", on the run page, the batch page, in the terminal, in summary.md, in summary.html and in the PDF's own report. When no part of it can be read: "not known (damaged record)". The message says which PDF, and what is wrong as far as the file shows it: empty, incomplete, an amount that isn't valid, or two amounts for the same AI request that don't match (`lib/damage.py`).
- **What stops:** every new estimate and AI request for that PDF, and for the whole batch it is in, because the limits can't be checked. Reviews go on, because they send nothing.
- **When the record of the language step is damaged** (`language_run.json`, `lib/langrecord.py`), the review still opens: the AI's suggestions are in the work order. The "Languages" section says what may be missing: the text around some word forms, and the lists of the word forms that weren't sent, that the AI gave no reading for, or that were left out. The report says it too. The number of word forms that weren't sent then comes from `language_estimate.json`, so the PDF still can't be Ready until a person accepts them. When both files are damaged, nobody can tell whether any were left out, so the review doesn't open, and the page says to start a new run of the PDF.
- **What still works, free:** finishing a PDF whose AI reply is saved and whole. The page then offers **Finish from the saved reply**, for the PDF or for every such PDF of the batch. It runs `run_api.sh` with `SAVED_REPLY_ONLY=1`, which checks the reply again (`lib/savedreply.py`), keeps the damaged files under another name, and sends no request at all (see [Resuming](options.md#finishing-from-a-saved-reply)). The PDF then waits for its review. Its cost stays unknown, in its record too (`ai_call.cost_not_all_read`), and nothing more is sent for it or its batch.
- **Moving the PDF to the Trash is allowed, but doesn't free the batch.** Its entry in the batch folder's `trashed.json` gets `cost_unreadable: true`, and its `cost_usd` is then only the part that could be read. The rest of the batch stays stopped, also after the PDF is recovered.
- **What to do:** select **New run of this PDF** for each PDF that is left, or upload the PDFs again and start a new batch. No file has to be changed for this.

**Damaged files are kept, never written over.** When `trashed.json` can't be read and another PDF is moved, the damaged one is kept beside the new one as `trashed.json.unreadable-<date and time>`. While that file is in the batch folder, the batch stays stopped, even when the new `trashed.json` is whole. Only a person can end that, by working out what the PDFs in the damaged file have cost, adding their entries to `trashed.json`, and then removing the kept file. In the same way, a review that is applied, or a PDF finished from its saved reply, keeps a step's damaged file in the run folder as `<file name>.unreadable-<date and time>`, and the run's cost goes on saying that a part is missing.

### lib/costhistory.py

It learns output tokens from past AI requests: the last 80 per model and kind (work order, figure request, page reading, language request). It adds a PDF's page readings to its figure (`with_pages`). It reads the seed plus the local ledger, with each call and each PDF counted once, and it is the only code that writes the ledger. Two paid calls that started in the same second are two calls. A figure whose figure requests borrow the earlier model's results is marked `earlier_model`, and the estimate says so. See [What a run may cost](options.md#what-a-run-may-cost).

### lib/glance.py

The numbers: status, ready to ship, the five safety checks, the veraPDF finding, needs a person, AI decisions, fixed automatically, veraPDF, and top issues.

### lib/spokenwords.py

record.json's `apply.spoken_text` holds each item's outcome (`narrowed` with its groups, `not_needed`, or `whole` with the reason) and the counts, also copied onto each `apply.actual_text_checked.accepted_different` entry. `verify.spoken_text` holds the reading check, the placed Spans' check and the count of tags under spoken text (must be 0).

### lib/hyphens.py

record.json's `apply.hyphens` holds the counts, the reasons words were left, and every word joined (`written`: page, printed text, spoken text, language and case); `verify.hyphens` holds the check and the count of words left, before and after.

## Prompts and veraPDF data

| File | Role |
|---|---|
| `prompts/workorder_v21.md` | The system prompt: rules and the work-order format (plain-language deferrals, `page_range` for continuous stretches, updated topic hints, no duplicate glyph or stale veraPDF deferrals). It says more exactly than `workorder_v20.md` what three parts of the digest hold: the page of a table's or list's caption, the caption of a list, and which text a `running_head` mark is about. Its hash is recorded in every run (see [Prompt versions](#prompt-versions)) |
| `prompts/figures_v5.md` | The figure requests' system prompt (PDFs with more than 100 images, below): the figure rules of `workorder_v21.md` but the one about blank pictures, which are in no figure request, with plain-language deferrals, `page_range` for stretches, and the single `glyph_in_text` deferral (its deferrals get `"Figures and Alt Text"` in code). Its hash is recorded in `run.figure_passes` |
| `prompts/page_reading_v1.md` | The page readings' prompt (`read_pages.py`): transcribe the page exactly as printed, with ʻokina and kahakō only where the page prints them. Its hash is recorded in `record.json` under `page_reads` |
| `prompts/page_reading_cjk_v1.md` | The CJK page readings' prompt (`read_pages.py`, #119) |
| `prompts/language_v4.md` | The language step's prompt (`name_languages.py`, `lib/langreq.py`) |
| `prompts/handedit_check_v3.md` | The AI check of a hand edit (`lib/hecheck.py`) |
| `prompts/ocr_lang_v1.md` | The prompt of "Suggest language with AI" (`suggest_ocr_lang.py`) for a question about another script, or none told: pick one of the OCR languages listed, or none. Its file and hash are recorded in `_intake/ai_lang_suggestion.json` and `record.json` under `ocr_lang_ai` |
| `prompts/ocr_lang_cjk_v1.md` | The same check's prompt for a question about Chinese, Japanese or Korean text (`lib/ocrlang.py` `scope`): pick one of the CJK packs listed, or none (none when the pages hold no East Asian characters). Recorded the same way |
| `verapdf/` | `WCAG-2-2-Machine.xml` (the pinned profile), `rules.json` (each rule's WCAG success criteria, or why it is PDF/UA-only), `install.sh` |

### Prompt versions

Older prompt versions are kept as a record; v8 and older are no longer used.

- **v20** (with `figures_v5.md`, #227): asks for a decision on every heading, `headings_kept` for those that are right as they are; adds `join`, which reads a chapter's label or subtitle as part of its title; asks for a decision on the caption of a table or list that is taken apart; explains `one_page`, `same_as_heading` and `blank`; asks for the ʻokina as `ʻ` (U+02BB) and for a reading of each single place given with `of`. The rule that chapters are level 2, also inside a part, is unchanged. Older work orders are still read as they are.
- **v19** (with `figures_v5.md`, #227; kept for replaying the answers made with it): says how each heading and heading candidate is printed (`font`, `italic`, `caps` beside `size` and `bold`), and asks for one level per printed look: headings of one size that differ in one of these are usually two ranks, unless their words, their place, the contents page or the bookmarks say otherwise. An italic word inside a heading, or another font name on a scan, makes no rank of its own. The work order's format is unchanged. There is no v18 here: a prompt tested under that name was not adopted.
- **v17** (with `figures_v5.md`, #223; kept for replaying the answers made with it): clarifies `deferrals` page citations so `"pages"` lists every individual PDF page while a continuous stretch uses `"page_range": [first, last]` (updating the deferral example accordingly), and sharpens the no-first-person `"I"` wording. Older work orders are still read as they are.
- **v16** (with `figures_v4.md`, #223): requires plain language in `deferrals` (no digest field names, PDF object numbers, internal tag names or first-person "I"), limits `deferrals` to unresolved problems a person must check or fix (actions already taken go in `notes_for_reviewer`), drops Pass 1's duplicate `glyph_in_text` deferral so figure passes defer them once, aligns `pdfua_check` with `failed_rules` counting only model rules plus `other_failed_rules`, and updates the topic hints (notes/endnotes, blank/untagged pages and elements outside the main container → `Tags and Structure`; split drop caps and garbled index text → `OCR and Text`; `Page Furniture` keeps running heads, page numbers and off-page text).
- **v15** (with `figures_v3.md`, #223): updates the `"Checks"` topic hint so a deferral about one veraPDF rule takes that rule's area (matching `lib/topics.py`'s `VERA_RULES`), keeping `"Checks"` for veraPDF as a whole, document metadata, or a digest cut short.
- **v14** (with `figures_v3.md`, #223): adds `"topic"` on each deferral (one of the ten report-page topics, without splitting or merging deferrals).
- **v13** (with `figures_v3.md`, #125): adds the unified `glyph_in_text` rule — tiny images inside running text (printed letters, diacritics or symbols drawn as bitmaps) are never decorative and must be deferred together for a reviewer rather than artifacted or invented. Work orders from v12 are still read.
- **v12** (with `figures_v2.md`): in a scanned PDF, a whole-page Figure marked `kept_by_picture_test` (a page scan intake kept because its image holds more than text) is described, not artifacted, and its alt text never copies the page's printed text; other page scans are still artifacted. The executor refuses alt text that does (see [Intake](intake.md)). Work orders from v11 are still read.
- **v11** moves language tags out of the work order into the language step (#118).

- **v10** reads a table's rows from the digest's `row_shapes` (`title_rows`, `note_rows`, `group_rows`, `repeat_rows`), and stops counting a title row as a header. Work orders from v9 are still read.
- **v9** (schema `workorder/0.2`) makes `move_section` a list of up to 3 moves, made in order. It lets the AI turn the figure-order step off for a PDF (`fix_figure_order: false`, for figures meant to be read apart from their page). Work orders from v8 (one move) are still read.
- **v8** adds `tables` (header rows and columns of a real table), and lets `rolemap` map a style the source never mapped. It tells the AI the work-order key and tags for each `pdfua_check` rule, and requires every such rule to be fixed or deferred by name (step 9).
- **v7** changes the ActualText wording: spoken text only where printed glyphs read wrongly, equal to the print apart from spacing, case and line-end hyphens, and merges join a label and its title. It adds `ocr_words` (the printed spelling of misread OCR words in scanned PDFs, read from word sheets) and `pdfua_check` (the veraPDF failures the AI can act on).

## Figure images and figure requests

**Figure images** are sent as JPEG (long side 800 px). If a PDF's images together pass 20 MB, they are made smaller step by step, because OpenRouter refuses requests with more than 30 MB of images (HTTP 413). At most 100 images go in one request (Anthropic's limit). What was sent is recorded in `record.json` under `run.images`. Among the earlier test books, one had 543 figures and another 113.

**Figure requests** (#63) are for a PDF with more images than one request takes. The first request is the work order, as always. The figures it cannot take go to **figure requests** after it, up to 100 each. The 543-figure book had 100 with the work order, then 100, 100, 100, 100 and 43.

Each figure request sees:
- its figures: the same images and the same entries as the first request would have shown
- their captions, and the lines of their pages and the pages on either side
- the PDF's title, language and scan quality, so a whole-page scan in a scanned PDF is still marked as decoration
- the heading each figure's page falls under
- the untagged text on those pages
- the veraPDF failures that name those figures
- ten alt texts the first request wrote, as style examples, picked evenly through the PDF from the ones that passed the checks

Its instructions are `prompts/figures_v5.md`: the figure rules of `workorder_v21.md` (with the single `glyph_in_text` deferral; a test keeps the two in step). A figure request may decide only alt text, decoration and deferrals, and only for its own figures; anything else is dropped.

The first request is told, in a note after the digest, which figures another request will answer. Any decision it still makes about them is dropped: each figure has one decision, from the request that saw it. Then the answers are merged into one work order, which goes through the same checks as always.

### When the first request is unchanged

Exactly when it can take every figure and every OCR word sheet, by count and within 20 MB. Then nothing above happens: the same request, the same records.

When it can't, the OCR word sheets are reserved first, the figures fill the rest, and the remaining figures go to figure requests. So a PDF with 90 figures and 21 word sheets (111 images) sends the 21 sheets and 79 figures first, and 11 figures after.

A PDF whose images fit by count but not within 20 MB keeps one request: the figures are made one step smaller so that every sheet goes, and there is no note.

### Sending

**Figure requests go out several at a time:** up to `AI_PARALLEL` at once (default 16, per PDF; see [Options](options.md#model-and-cost)). `AI_PARALLEL=1` sends them one after another, in their order, as before. Their answers are stored in request order, whatever order they come back in. The log prints one line as sending starts and one each time a request finishes ("▶ figure requests: 2 of 4 done"); the app shows it as "sending to the AI: figures, 2 of 4 done".

**An interruption** (Ctrl+C in a terminal run, or an error while the requests are out) sends nothing more: no waiting request starts, and the run does not wait for the requests already sent. Those requests may still be charged. Each one is recorded at its worst case, since its charge isn't known, and the rerun counts it toward the limit per PDF. So an interruption can cost what the requests already sent cost, at most their worst cases.

### Retries

**The wait for a reply** is 30 minutes, and longer when a request may write more than 72,000 tokens (its output limit at 40 tokens per second).

**The first request, the work order,** is not sent again by itself. When it gets no usable reply, the run stops, says why, and says whether it may have been charged. Running the same command again makes a new estimate and a new request.

**One retry:** a figure request that fails without being charged (OpenRouter 429, no connection) is sent once more after a pause: 60 s after a 429, 20 s otherwise. So is one that may have been charged, when the PDF's limit still has room for it: a server error (5xx), a reply that could not be read, no reply in time, or an answer that broke off with the connection. A request that still fails leaves its figures to a reviewer, as one deferral ("Alt text for N figures"), and the run goes on; its cost is recorded.

**After a cut-off:** a reply cut off at its output limit (32,000) is sent once more, automatically and with no pause, with twice the room (64,000, trimmed to the model's maximum). So every image gets its alt text whenever it can. Only that request's `max_tokens` changes; a request not cut off is sent byte for byte as before.
- It must fit the real limits ($2 per AI request, and $50 per PDF with what is spent and what the other requests still planned), not the estimate shown, and the model's maximum and context.
- A request is never charged more than twice, and the doubled call isn't retried.
- If it can't be sent or is cut off again, its figures go to a reviewer as above, and the reason says why.
- A replay uses the final answer, free. The cost line says when a retry was paid for (see [What a run may cost](options.md#what-a-run-may-cost)).

**Additional requests** (#227, see [What the audit tells the AI](digest.md#additional-requests)) are sent in the same way: together with the figure requests, numbered after them, with the same retries and limits. A log line of their own counts them ("▶ additional requests: 2 of 5 done"). When one of them has to be answered before the others, it goes out with the figure requests, and the others follow. `FIGURE_PASSES=off` doesn't turn them off.

### Cost

Every request is built, and its worst case worked out, before the first one is sent. The run stops before spending anything when:
- one request's worst case is over the per-call limit (`MAX_USD`, $2), or
- all of them together, plus what previous attempts in the same run folder spent, are over the limit per PDF (`BOOK_MAX_USD`, $50), or over your credit. Previous attempts are in `attempts.json`; a request whose charge isn't known counts once at its worst case: one in flight when a run stopped, one with no reply in time, one whose reply broke off, could not be read or didn't name its cost, or one that ended in a server error (5xx). This includes the first request, the work order (#227).

It says the estimate, and how to raise the limit for that run. Both limits hold for every model (see [Costs with other models](models.md#costs-with-other-models)). There is no limit on the number of figure requests or additional requests: the per-PDF limit is the limit.

Expected cost: about $0.002–0.003 per figure, plus about $0.05 per request. The 543-figure book cost about $0.9–1.8 for its five figure requests. The worst case allows the input 25% over the estimate (the largest undercount measured is 14.4%), and the full output limit.

### Records, replays and settings

- **Records:** `run.usage` and `cost_total_usd` are the sum of every request. `run.passes` lists each request with its figures, usage, time and outcome; `run.figure_passes` sums them up, and while requests are being sent `run.figure_passes.in_flight` lists each one (`pass`, `worst_usd`, and after a cut-off or an unreadable reply `paid_usd` and `cut_off`), moved to `stopped_in_flight` by an interruption; `raw_reply_passes` holds each figure request's answer and the figures it was written for (see [Output files](output-files.md)). review.md lists the requests under the run line, with a check row "Figure requests: every figure seen by the AI".
- **Replays** (`FROM=`, `REPLY=`, "Review again") use the recorded split, never a new one, and make no call. A saved reply made with figure requests needs its answers file (`reply.txt.passes.json`) beside it; without it, the replay stops. Older single replies replay exactly as before.
- **A run that stops partway:** each answer is saved as it arrives. The next start in the same run folder logs the costs, keeps the answers that had arrived as `stopped-1.txt` (with its `.passes.json` and `.meta.json`), and goes on from them: it sends only the missing requests, and the work order is the one an undisturbed run gives.
  - **An answer is used again** only when its request is the same in every part (model, temperature, room for the answer, instructions, data, images, and the examples taken from earlier answers), it is about the same PDF and the same items, its text and the kept files are unchanged (each answer and both files are compared with their recorded SHA-256; files without that record aren't used), and its cost is in the folder's `attempts.json` as a paid call with the same amount. When the first request changed, none is used. When a later one changed, that one is asked again, and so are those whose examples came from it.
  - **States:** `stopped-1.txt.meta.json` (`resume`) gives each request's state. `complete`: its answer is there. `exhausted`: it was answered twice and neither answer could be used (cut off, empty or unreadable), so it is not asked a third time and its items go to a reviewer. `unknown`: it was sent and no answer came, so its charge is not known. `pending`: it was never sent, was refused, or was answered only once in a way that can't be used. The last two are sent again. The log counts the answers used again, the requests not asked again and the missing ones apart.
  - **Nothing is paid for again unseen:** when kept answers can't be used, the log says why and shows the new estimate, and a start sends nothing until an estimate has shown the same. `run_api.sh` always shows it first. The examples in a later request can only be compared after the estimate, so a difference there ends the start, with the new estimate, before anything is sent.
  - **Each file is written whole or not at all,** the costs first and the answers after them. When one can't be saved, the program ends and removes nothing. The same run logged twice is one set of costs (each row has an `id`) and one `stopped-1.txt`. When `attempts.json` already has a cost of the run and it isn't the one in `run.json`, the program ends the same way.
  - **Costs:** the estimate, the limits per PDF and the credit check cover only the missing requests, and what the stopped run spent counts toward the PDF's limit as before. `run.json`'s `resumed` names the file, the stopped run's start, what the answers used again had cost, those answers, the requests not asked again and the ones sent; in `run.passes` they cost 0 and have `usage.reused`, so no call is counted twice.
  - **To ask everything again**, use a new run name. `REPLY=<run folder>/stopped-1.txt` with a new run name still uses the answers alone, at no cost, and what has no answer is listed for a reviewer. Answers kept before 2026-12-27 can only be used this way.
- **An answer that can't be used** (not in the expected form) counts as failed for its own items, which are listed for a reviewer. The other answers are used.
- **`FIGURE_PASSES=off`** sends one request as before: figures past 100 go to a reviewer, listed in the review under the AI's deferrals.
- **With `REVIEW=1`,** every alt text is a decision on the review page, whichever request wrote it, and every figure left without alt text is a gap at Finish (see [Gaps](review-page.md#gaps)).

## Where records live

**A record is never an image or a PDF.** `_audit/` and `reviews/_audit/` hold what the pipeline extracts from the PDF:
- records: the digest, its full text, dryrun.json, the OCR-word list, all `.json` or `.csv`
- figure crops and page images

Clearing a shipped PDF removes the PDFs and images there, and keeps every `.json`, `.md`, `.html` and `.csv` file ([Accessibility evaluation and release](shipping.md#clearing-a-shipped-pdf)). A new record goes beside record.json, in `reviews/` or in `release/`.

**The app's own files** are in `runs/.app/` (the `jobs` setting):
- `jobs/<id>.json` and `.log`: each job, its environment, its log
- `dispatch.lock`, `server.log`
- `sha256-cache.json`: PDFs' hashes
- `books-cache.json`: titles and page counts
- `home-index.json`: the earlier-runs list
  (these three are only kept to save time: a damaged file or entry is worked out again)
- `book-names.json` and `run-names.json`: names, with `names.lock`
- `batches/<label>.books.txt` and `.json`: a batch made in the app

**`uploads/`** (repository root, git-ignored) holds the PDFs added with **Upload a PDF** and not used yet, each with a `<name>.json` note.

**A run started from the app** keeps its own original in `source/` (`<file name>.pdf` and its note). It is never written to, and kept by report.py's clean-up and by "Clear this PDF's files".

A run's `_intake/languages.json` is intake's `--languages` result. At the CJK stop, `_intake/reocr_stop_answer.json` holds a language chosen in the app (with the name, the date, the pages chosen and the PDF's sha256) and `_intake/cjk_keep.json` a Keep; intake.json's `reocr_choice` records the answer it ran with. A batch folder may hold `ocr_langs.tsv` (each PDF's OCR language and the pages to read again or keep) and `trashed.json` (its PDFs moved to the Trash, with their cost; a PDF put back leaves it, #96). A `trashed.json.unreadable-…` beside it stops the batch (see [When a cost can't be read](#when-a-cost-cant-be-read)).
