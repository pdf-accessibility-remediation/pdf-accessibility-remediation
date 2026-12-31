---
title: Batch runs
parent: Get started
nav_order: 3
---

# Batch runs

A batch runs a folder (or a list) of PDFs with one command and writes one summary. Batches can also be started from the app's home page, with a cost estimate before any paid request and a page that follows every PDF: see [The home page](home-batches.md#batches). The commands below are what the app runs.

```bash
AUTO=1 bash batch_api.sh batch1                                         # every PDF under samples (all subfolders)
AUTO=1 bash batch_api.sh batch1 ../samples/tagged                    # one folder
AUTO=1 bash batch_api.sh batch1 ../samples/tagged ../samples/untagged # several folders
AUTO=1 bash batch_api.sh batch1 ../books.txt                            # a list, to choose names yourself
```

`batch_api.sh` refuses to start without `AUTO=1`, because it makes AI requests without asking (`SUMMARY_ONLY=1`, which sends nothing, starts too).

The language step is off in a batch unless you add `LANG_TAGS=on` (see [Language tags](languages.md)). A batch with it
off says so when it starts: "Language tags are off for this batch: books with words in other languages will read 'Language Tags:
Not Done' and can't be Ready. Add LANG_TAGS=on to include them." Batches started from the app turn it on from their estimate.

### Names a batch can't use

- **A tab, a line break or another invisible character** in a file name, folder name or short name stops the batch before it starts. The message shows where the character is. Rename the file or folder, then start again. In a list, a tab at the start or the end of a line belongs to no name and is ignored.
- **`#` and `|` in a list** have a meaning of their own: `#` starts a comment, and `|` comes before the result's name. A path with one of them can't be used in a list. Give the folder instead of a list, or rename the file. From a folder, both work.

A PDF uploaded in the app gets a name that a batch can use: these characters are left out, or replaced with `_`. When the app's own folder has such a name, the app can't make a batch. It says so, and each PDF can be started as a run of its own.

## Where the results go

Everything a batch makes goes in one folder:

```
runs/batches/batch1/
├── summary.md
├── teika/
│   ├── Teika_remediated.pdf
│   ├── review.md
│   └── record.json
└── fishers/ …
```

When you point at folders, the names are:

- **Each PDF's folder:** a folder holding one PDF gives its folder name (`books/teika/x.pdf` → `batches/batch1/teika/`). A folder holding several gives each file's name without `.pdf`.
- **The result:** always the original file name with `_remediated` added (`x.pdf` → `x_remediated.pdf`).

## A list of PDFs

A list sets each PDF's folder name, and optionally the result's name after a `|`:

```
# <short-name> <path to pdf> [| <result name>]
hawaii3     samples/tagged/hawaii3.pdf | The Value of Hawaii 3.pdf
teika       samples/tagged/teika.pdf
```

Relative paths count from the list file's folder. Short names must be unique across the batch.

## What a batch does

A batch works in three steps: estimate, run, summary.

### 1. Estimate (no AI request)

The batch runs intake for untagged PDFs (OCR and auto-tagging; free), audits every PDF and adds up what it could cost. A PDF with more than 100 images counts every one of its requests; its row says "in N requests" (see [Files](files.md)). Each PDF is also held to its own limit (`BOOK_MAX_USD`, $50) when it runs.

It stops before any AI request if:
- what the batch has already spent plus the total is over `BATCH_MAX_USD` (default $250, from `lib/costs.py`), or
- the total is over your credit.

The audits are kept, so a rerun with a higher limit reuses them.

A batch start that is refused leaves the batch's lists, agreed amounts and summary as they were. Estimates made before a limit is found to be too low are kept. `JOBS` must be a whole number from 1, and `BATCH_MAX_USD` a number of dollars such as 0.5.

**What each PDF's Max Estimated Cost holds** (and so the batch total, the limit check and the credit check):
- the work order with its figure requests and additional requests, at the worst case of their estimate;
- with `PAGE_READS` on, the AI readings of scanned pages, at their estimate's worst case;
- with `LANG_TAGS=on`, the language step, at the bound that PDF's language step is then held to: its worst case rounded up,
  never above `LANGUAGE_MAX_USD` (default $25). Step 2 passes the same number to that PDF as its `LANGUAGE_MAX_USD`. Its row
  ends "language tags up to $X". An estimate refused for its cost, or one with nothing to send, adds nothing. (Before this,
  the language step was left out: one 30-PDF batch showed $26.85 when it could spend up to about $63.)

A line under the PDF's row names each of these two steps that is left out for its cost, with the limit to raise (see
[The limit per PDF](options.md#the-limit-per-pdf)). A step that is off for the batch says nothing.

It doesn't hold what runs later and is checked on its own: a `RETRY=1` send counts what the batch spent before it.

The limit and the credit check hold for every model (see [Costs with other models](models.md#costs-with-other-models)). The estimate ends with these lines:

```
  book1                        Expected Cost: $0.31 (usually $0.22–$0.43) · Max Estimated Cost: $0.67  (75,927 input tokens, 25 images)
  book2                        Expected Cost: $1.54 (usually $1.04–$2.22) · Max Estimated Cost: $3.13  (418,351 input tokens, 543 images in 6 requests)
  Expected Cost: $1.85 for 2 PDFs
  Max Estimated Cost: $3.80 for 2 PDFs (7 AI requests) · Batch Limit: $250.00 · Credit: $11.46
If the first AI request of a PDF fails, it can be sent once more. A second try can cost more than this estimate, but never more than the limit per PDF (BOOK_MAX_USD).
```

The last line is about a failed request: see [When the first request fails](options.md#when-the-first-request-fails). In a batch, each PDF's second tries are also held to its part of the batch limit and the credit, so a batch with little room to spare sends fewer of them.

A charge that isn't known counts toward the batch limit at the most it could be, never as money spent. That happens when a reply never came, broke off or didn't name its cost, and after a server error (5xx).

In the app, several "Ask the AI again" requests in one batch share its limit. While one waits or runs, the most it was approved for is held back from the others. One that doesn't fit beside them isn't started: the page names the amount held and says to wait until the others have finished ([Jobs that share a limit](app-setup.md#jobs-that-share-a-limit)).

A PDF with no figure yet reads "Expected Cost: Not Available Yet" on its row. The total then says how many PDFs it covers: "$0.31 for 1 of 2 PDFs (Not Available Yet for 1 PDF)".

When figure costs are based on the earlier model's results, the total ends with "Figure costs use earlier model results. The actual cost may be higher than the estimate."

There is no range on the batch's total: the rule tried for one held on about 95% of the earlier PDFs and 80% of the later ones. Each PDF's row keeps its own range.

### 2. Run

The batch runs every PDF through the full pipeline, `JOBS` at a time (default 3; each PDF needs about 0.5–1.5 GB of memory). Each line also gives that PDF's cost and the running total:

```
· AI Cost: $0.31 · Total Cost: $1.20 so far (expected $4.10, max estimated $8.80)
```

A failed PDF doesn't stop the others.

A PDF **flagged at intake** is not sent to the AI. That happens, for example, when its text layer failed the OCR comparison and `FORCE_OCR=1` was not set, when it needs a password or is protected, or when it is a draft PDF from a review. summary.md shows "flagged at intake" with the reason, and `<book>/_intake/intake.json` has the measurements.

### 3. Summary

The batch prints the batch start time, model and prompt file, then a table with one row per PDF:

- book and status
- intake: what intake did, for example "OCR 6 pages · auto-tagged" or "none (already tagged)"
- pages
- AI cost: what this batch spent on the PDF, every AI step together (the decisions, page readings, language tags, the
  scanned pages' language and the check of a hand edit), as the app's pages count it
- the AI request's cost per page: the original call's for a reused reply, "not recorded" when none is kept
- time
- checks flagged
- veraPDF's failing WCAG rules before → after ("new" marks rules the result fails and the original passed)
- result, with a link to the PDF's `review.html`

Then come the total cost, the AI requests' cost per page over the PDFs whose cost is known, and the credit you have left. All of it is saved as `summary.md`.

A failed PDF's status says why: `reply cut off at 48,000 tokens`, `OpenRouter 429, model rate-limited (nothing charged)`, or OpenRouter's error code and message. Its log is kept beside the summary (`<name>.log`) only if that PDF failed; `KEEP=1` keeps every log and working file.

`summary.md` is written however the batch is started: no folder, one folder, several folders or a list. It is also written when a batch stops early or is interrupted; PDFs that did not run show as "not finished", and the terminal says where it stopped.

The summary's AI cost includes calls whose reply was cut off, because they are paid for, each counted once. Credit left is OpenRouter's balance. When the key can only read its own limit, the line says "up to" and why, as the account may hold less. When OpenRouter hasn't caught up with the batch's calls yet, it is the credit before the batch minus what the batch spent.

## Finishing a batch that failed partway

A label that already holds a batch is refused, unless you add `RETRY=1`. Then only the PDFs without a finished result run again, and `summary.md` is rewritten for the whole batch. If every PDF has already finished, nothing runs and `summary.md` is simply rewritten: a free way to make a missing summary again. Give the same folders or list as the first time.

When PDFs fail, the summary prints the exact command to use. It repeats the batch's `MODEL=` and `FROM=`, and adds `JOBS=1` (with a note to wait a few minutes) if the model was rate-limited. A PDF whose reply was cut off needs nothing extra: its next attempt allows twice as much by itself. The limit also counts what the batch spent before the `RETRY`.

```bash
# a reply was cut off
RETRY=1 AUTO=1 bash batch_api.sh t-run2 ../samples/tagged
# a non-default model was rate-limited (429): wait, then one PDF at a time, same model
RETRY=1 JOBS=1 MODEL=openai/gpt-6.1-sol AUTO=1 bash batch_api.sh t-sol ../samples/tagged
```

Copy the printed command rather than retyping it: a `RETRY=1` without the original `MODEL=` would finish the PDFs with the default model.

## Rerunning from saved replies (no cost)

`FROM=<earlier-label>` reruns a batch from the AI replies saved in earlier `record.json` files: no AI requests and no cost. Use it to apply pipeline fixes to past decisions.

It looks for each PDF in the batch `runs/batches/<label>/<name>/` first, then in the single run `runs/<name>/<label>/`, so the folder names must match the earlier run.

Each PDF's saved answers travel together: the work order, the answers of its figure requests and additional requests, its page readings and its language decisions. The rerun also takes over the settings those answers were asked with (`LANG_TAGS`, `PAGE_READS` and the language options), so a setting left in your terminal can't change what is replayed. A reviewer's changes, approvals and release records are never carried over: a rerun of a reviewed PDF starts from the AI's own decisions, and needs its own review.

### Saved replies

The file given to `REPLY=` comes in one of three forms. Each is known by what it says it is (`lib/replies.py`):

| Form | Known by |
|---|---|
| The AI's text (`reply.txt`) | Not JSON as a whole: the work order stands in a ```` ```json ```` block |
| The API's response (`response.json`) | `choices` |
| A work order as plain JSON (`workorder.json` or `workorder.ai.json` of a run that stopped, or the `workorder` of a finished run's `record.json`, saved as a file of its own) | Its own `schema`, `workorder/…` |

All three go through the same checks, and what doesn't fit the PDF is left out and listed. No request is made. For a plain work order:
- **Who decided it** comes from a record beside the file, else from its own `decided_by`. With neither, `review.md` says that the model and the prompt are not recorded. Today's settings are never named in their place. `run.saved_form` is `work order`.
- **The PDF it was made for** is checked when the file names one, in `source.sha256`: another PDF's work order is refused. A file that names none is accepted, since older ones don't, and is never treated as checked. `run.saved_source` is then `not named` (otherwise `this PDF`), `review.md` and the dashboard say it, and the `source` of the run's own work order carries `named_by_saved_file: false` (`record.json`'s `workorder`, and `workorder.json` while the run isn't finished), so using that work order again gives the same result.
- **Page readings and language tags** in it are left out and listed: later steps added them, and they have saved files of their own (`PAGES_REPLY=`, `LANG_REPLY=`).

The run stops, with the reason and before anything is decided, when the file holds an error from OpenRouter, names neither `choices` nor a work order's `schema`, names both, gives a key twice, was made for another PDF, or holds a person's review decisions (use that run's `workorder.ai.json`).

### Exact replays and comparisons

`REPLAY_MODE` decides what happens when the PDF's audit is no longer the one the AI answered, usually because the code changed:

| | `exact` (the default) | `REPLAY_MODE=compare` |
|---|---|---|
| Use it for | Restoring a run, or showing that a change left the decisions alone | Seeing what changed code does, without paying for new answers |
| Anything the AI was shown has changed | Stops, and names what differs | Goes on, and lists it |
| A saved answer that no longer fits | Stops | Is left out, with the reason |
| Something new that the AI was never asked about | Stops | Is listed as having no answer |
| Another original, another intake result, or an altered or missing file | Stops | Stops |
| AI requests | None | None |

**Some books need `REPLAY_MODE=compare` for an older answer** (#227). What the AI is shown changed for them, so an `exact` replay of an answer saved before that stops:

- A book that draws its text word by word no longer has the words of its text in `repeated_lines`.
- A line that may be the title of a printed table has a mark (`table_title`), on scans too.
- A line at the edge of a page that may be a heading can be listed with its `edge` mark, where it was left out before.

A comparison names each of these as a difference, and still judges every saved decision on its own.

**A changed intake is refused in both modes.** When a PDF goes through intake (OCR and automatic tagging), the AI answers about the file intake made, and it names every heading, list and picture by that file's own object numbers. Intake made again, or by changed code, gives a file with other numbers: an old answer could then land on the wrong element and still look valid. To see what a change to intake does, compare the new text layer, tags and page images with the pages themselves, which needs no AI. Then run that PDF again for a new answer. A comparison is for a changed audit or changed later steps on the same intake result.

A damaged or cut record stops the batch, names the file, and makes nothing.

A comparison judges each saved answer separately:

- **Same:** the AI was shown the same thing, so the answer is used.
- **Frozen:** the picture or the word's places are the same, but the text around them has changed. The earlier answer is used, and listed, because the AI did not see today's wording. The work order's answer to the document as a whole is frozen in this way whenever any part of the digest changed.
- **Skipped:** the picture, page or places themselves have changed. The answer is not used.
- **Unmatched:** what the AI answered about is no longer there.
- **Uncovered:** it is there now, but the AI was never asked about it.
- **Unbound:** the saved run kept no record of what the AI was shown, so it can't be compared.
- **Rescoped:** a Hawaiian page reading whose picture is the same, but which is now for another part of the page (the whole page or some of its passages). The AI always reads the whole picture, so the reading is used, for the words today's audit names and no others, and `review.md` names the page. An exact replay stops instead and names the page. A reading made for a passage is left out when the saved run doesn't say which passage it was.

In both modes, figure crops, word sheets and page pictures are compared by their decoded pixels, not by the bytes of their PNG files. Another computer, or another version of Pillow or zlib, can write the same picture in other bytes, and an exact replay still accepts it. A picture with a single changed pixel is another picture, also when only its transparency or a palette color changed: `exact` stops, and `compare` leaves its answer out. When the evidence is incomplete:

- **An older record, without `pixel_version: 2`:** its pixel hashes left out transparency and palette colors, so every picture is matched by its file's bytes instead, in both modes. The same picture written by another computer, or by another version of Pillow or zlib, then no longer matches: `exact` stops, and `compare` leaves its answer out.
- **No pixel hash on record:** a page picture is matched by its file's bytes too. This is so for every page reading saved without a record of what the AI was shown.
- **A picture's file is missing, now or when the answers were saved:** it never counts as the same. `exact` stops, and `compare` leaves out that picture's answer alone. The exception is a page picture that was already missing when its reading was saved: both modes stop, `compare` with "wrong or unbound page image", even if the file is there again later.
- **A page reading that names no picture, saved without a record of what the AI was shown:** nothing shows which picture was read. `exact` stops, and `compare` leaves the reading out.
- **A page chosen for reading that is not recorded in full:** the saved reply is damaged, and both modes stop.

The same picture is not enough to call an answer the same: the caption, the heading above it and, for a later figure request, the style examples taken from the first answer are part of the question.

`review.md` says "Comparison of changed code, not an exact replay", and `record.json` holds the full list under [`replay`](output-files.md#recordjson). A comparison with anything skipped, unmatched or uncovered is marked incomplete. It can't be used to seed the regression test. Its own saved reply still holds the original answers and what the AI was first shown, so rerunning a rerun never makes an old answer look newer.

```bash
FROM=<earlier-label> REPLAY_MODE=compare AUTO=1 bash batch_api.sh <new-label> <same folders>
```

Saved replies from before 2026-12-17, and replies written by hand, have no record of what the AI was shown. They are used as before, and the run says which kind it was: `legacy` or `manual`.

## Settings the app uses

These are set by the app's batches (#45). With none of them set, `batch_api.sh` behaves as described above.

- **`REVIEW=1`:** every PDF stops after the AI's decisions for review. summary.md lists it as **waiting for review** (never failed), and `RETRY=1` never runs it again ("waiting for review, skipped"). The app's "Finish review" applies that PDF (`run_api.sh`'s second call in its folder) and then writes the summary again.
- **`ocr_langs.tsv`** in the batch folder gives each PDF its own OCR language, one line each: `<short name> <TAB> <OCR_LANG>`, optionally followed by `<TAB> <REOCR> <TAB> <KEEP_CJK_PAGES> <TAB> <REOCR_PAGES>` ("1" or "-", then two page lists or "-"; "-" also stands for an empty language), the answers at intake's CJK stop (review 08 C6, #227). A row with fewer columns is read as before. The app writes it from "Language of the Scanned Pages". A PDF not listed uses `OCR_LANG`.
- **`prompts.tsv`** in the batch folder gives a run its own work-order prompt, one line each: `<short name> <TAB> <prompt file>` (a bare name such as `workorder_v21.md` is taken from `prompts/`; any other `workorder_vN.md` file may be given by its path). It is for a paired prompt test (#227, 130b): the same PDF listed several times under different short names, each with its prompt, in one batch under one `BATCH_MAX_USD`. It is passed to `run_api.sh` as `WORKORDER_PROMPT`. Before any estimate the batch stops if a line names a run that isn't in the batch or a file that isn't a `workorder_vN.md` prompt, or if a run of the batch has no line: once a batch has `prompts.tsv`, every run names its prompt there, and none takes the default unseen. A batch without `prompts.tsv` uses `decide.py`'s default prompt (or `WORKORDER_PROMPT`).
- **`--list-sha256=<sha256>`** is the fingerprint of the list of PDFs a person approved in the app. When the list has changed since, the batch stops before it makes or sends anything.
- **`--pdfs-sha256=<sha256>`** is the fingerprint of the PDFs a person approved. When one was replaced since, the batch starts nothing. Each PDF is checked again right before it is sent.
- **`ASK_LANG=1`** is passed to `run_api.sh`. A PDF with pages to OCR and no OCR language stops before intake (exit 4), is listed as **needs a language**, and is not sent.
- **`SUMMARY_ONLY=1 bash batch_api.sh <label>`** writes summary.md and summary.html again from the batch's PDF folders, with no run and no cost ("Credit left: not checked"). The app runs it after a PDF is applied or moved to the Trash. When the batch folder has `trashed.json` (PDFs moved to the Trash from the app), summary.md adds "N PDFs moved to the Trash (AI cost $X)", then "counted above" for a batch run with an agreed estimate, or "not counted above" for one without (a `FROM=` rerun, for example).

## For developers: checking a code change

To check that a code change left every `review.md` as it was, rerun the same PDFs with `FROM=` before and after the change, then compare the two labels:

```bash
python3 tools/compare_runs.py <label-before> <label-after>
```

It prints one line per PDF (identical, or how many lines were removed and added, and the first difference), and exits with 1 when any PDF differs. Only the "Time:" line and the run-start line are left out of the comparison.
