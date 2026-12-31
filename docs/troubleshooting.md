---
title: Troubleshooting
nav_order: 5
---

# Troubleshooting

This page explains what an error message means and what to do about it: when the AI request fails, when a run started from the app stops, and when a PDF is a kind the pipeline doesn't support yet.

## When the AI request fails

`decide.py` prints OpenRouter's own message and code, and says whether anything was charged. The error is also saved in `run.json` (and the full reply in `response.json` or `error.txt`), so a batch summary shows the reason in the PDF's row.

OpenRouter sometimes sends an error inside a normal-looking reply (for example a 429); it is caught the same way. Find the message you see in the first column:

| What you see | What it means | What to do |
|---|---|---|
| `OpenRouter error 429 … rate-limited … Nothing was charged` | The model's maker is throttling requests, often when a batch sends several at once | Wait a few minutes. Single run: the same command again. Batch: `RETRY=1 JOBS=1 MODEL=<same model> AUTO=1 bash batch_api.sh <label> <same folders>` (the summary prints it) |
| `reply was cut off at 48,000 output tokens` | The reply ran out of output tokens; it was paid for | The same command again (batches: add `RETRY=1`): the next attempt allows twice as much, and the estimate shows what it could cost. The previous cost stays in the record. If it was already at the model's maximum, choose another model |
| `rejected the temperature setting` (only in the log of an older run) | The model refused the temperature that requests had then; nothing was charged or retried | Run it again: [no temperature is sent now](models.md#temperature) |
| `no provider of <model> accepts our "don't keep or train on the data" setting` | No provider will serve the model under `data_collection: deny`; nothing was sent | Choose another model |
| `OpenRouter error 402` | Not enough credit for the request | Add credit |
| `OpenRouter error 413` | The request was too large | Report it: the figure images are already shrunk to fit |
| `the reply held 2 JSON work orders and the last one … could not be read` / `could not parse a JSON work order` | The reply was paid for but holds no usable work order | Rerun the same command (batches: `RETRY=1`): the saved reply is read again first, then a new request is made if it still can't be used |
| `work order request: …; sending it once more in N s` | The first try brought nothing that can be used, and the request is sent a second time | Nothing: see [When the first request fails](options.md#when-the-first-request-fails) |
| `refusing: …` (before sending) | The model check failed: unknown id, no fixed price, no image input, it can't write as long an answer as the request needs, or the request is too large for its context window | Choose another model; nothing was sent |
| `refusing: this request could cost up to $X, more than the limit of $2.00 per AI request` | One request's Max Estimated Cost passes `MAX_USD` | Run it with the value it names, e.g. `MAX_USD=3`; nothing was sent |
| `refusing before any request: this PDF's N requests could cost up to $X, more than the limit of $50.00 per PDF` | A PDF's requests together, with what previous attempts in the folder spent, pass `BOOK_MAX_USD` (one-request PDFs too) | Run it with the value it names, e.g. `BOOK_MAX_USD=60`; nothing was sent |
| `figure request K: OpenRouter 429; trying once more in 60 s` | A figure request failed without being charged | Nothing: it is sent once more. If it fails again its figures go to a reviewer ("Alt text for N figures") and the run goes on |
| `figure request K: OpenRouter 502; trying once more in 20 s` | The AI service had an error of its own (any 5xx). The request may have been charged, so it counts toward this PDF's limit at the most it could cost | Nothing: it is sent once more if the limit has room for it. If not, or if it fails again, its figures go to a reviewer and the run goes on |
| `figure request K: cut off at 32,000 output tokens; sending it once more with room for 64,000` | A figure request's answer ran out of room | Nothing: it is sent once more with twice the room, if your limits allow. If that can't be sent or is cut off again, its figures go to a reviewer ("Alt text for N figures") and the run goes on |
| `additional request K: …` | The same for an additional request, which asks about what a long book's first request had no room for | Nothing: it is sent once more in the same way. If it fails again, its items are listed for a reviewer and the run goes on |
| `the previous attempt was stopped while its figure requests were being sent` (or `its additional requests`) | A run was interrupted (Ctrl-C, a crash, the machine asleep) while its figure requests were being sent | Nothing: every cost it had is logged (`earlier_attempts`, and review.md's cost line), and after the y/N the run goes on from the answers that had arrived: "going on from the stopped run" says how many are used again, and only the missing requests are sent and paid for. Each request that was in flight is logged at its worst case, its charge unknown. To send nothing more, answer N and run with `REPLY=` and the file it names (`stopped-1.txt`), under a new run name |
| `the answers kept from the stopped run can't be used again, because …` | The PDF, its data, a setting, the instructions to the AI or the model changed since the run stopped, the files it kept were changed, or their cost isn't in `attempts.json` | The estimate covers every request again, and nothing is sent before it was shown. To keep what was paid for, go back to the model and settings of the stopped run, or use `REPLY=` with the kept file |
| `nothing was sent: answers kept from the stopped run can't be used again` | The start would have paid for requests that no estimate had shown | Read the reason and the cost in the log, then run the same command again to go on |
| `the answers and costs of the stopped run could not be saved` | The disk is full, a file in the run folder can't be read or written, or `attempts.json` gives another cost for a request than `run.json` | Nothing was removed or sent. Make room and run the same command again. If the message comes back, look at the two files it names. When it says that the costs differ, compare them with OpenRouter's activity page and correct `attempts.json` |
| `The saved cost record of this PDF is damaged: …` or `The saved cost record of "…" is damaged: …` | A file with the costs of earlier AI requests is damaged, so the limits can't be checked | No additional request was sent. A PDF whose AI reply is saved can be finished at no cost: put `SAVED_REPLY_ONLY=1` before the same command. Otherwise run the PDF under another run name, or the remaining PDFs as a new batch: see [When a cost can't be read](files.md#when-a-cost-cant-be-read) |
| `refusing: this reply was made with N figure requests, and their answers (reply.txt.passes.json) are not beside it` | A replay (`REPLY=`, `FROM=`) of a run with figure requests, without its answers file | Copy `reply.txt.passes.json` from where the reply came (`FROM=` and `--replay-to` write it); a replay never makes a new request |
| `refusing verify: saved replies: what the AI was shown has changed (…)` | A replay (`REPLY=`, `FROM=`) of a PDF whose audit now differs from the one the AI answered, in the parts named | If the code was meant to change them, run it with `REPLAY_MODE=compare` to use the answers that still fit. If not, find out why the audit changed. No request was sent |
| `saved replies: wrong original PDF`, `wrong pipeline input`, `wrong work order`, `missing, extra or switched reply`, `damaged metadata` | A saved reply, or a file beside it, belongs to another PDF or another intake result, or was changed or lost. `REPLAY_MODE=compare` refuses these too | Write the reply again from its run (`FROM=`, `--replay-to`) and use the PDF that run used |
| `saved replies: use a fresh destination, found …` | The run folder already holds another run's results | Use a new run label |
| `OpenRouter error <other code>: <message>` | Any other error from OpenRouter or the provider | Read the message; usually run again later |

A failed request that OpenRouter did charge for is logged with its cost and counted in the record and the summary; a rerun with the same label makes a new request.

## Runs started from the app

A run started from the home page that stops shows a card with the reason in plain words. A folded **Details** under it
holds the step, the exit code, the tool's own line, the record and the log. The cases, by step:

| Step | Cases (the card's headline) | The tool's own words (in Details) |
|---|---|---|
| Starting | the PDF's file can't be found; the app's tools are not set up; the run has already finished; it is waiting for a review; not the same file; a cost limit the run couldn't read | run_api.sh's first lines |
| Intake | locked with a password; protected (it opens, but its settings restrict how it may be used); a draft from a review; a newer format (PDF 2.0, namespaced tags); tags that point to a page removed from the PDF (found by the audit); nothing to tag; the text doesn't match the pages; Chinese, Japanese or Korean text needs its OCR language; can't be opened; a tool is missing; a safety check (a step changed pages); recognition or tagging failed; an error | `_intake/intake.json` `summary` |
| Estimate | the request couldn't be built; the model can't take this PDF; an error | decide.py's line |
| AI request | the connection failed before anything was sent; the cost went over the limit after the estimate (nothing sent); not enough credit; no key; the service refused; busy (429); the service had an error of its own (5xx, charge unknown); the connection was lost during the call (charge unknown); the answer was cut off (its cost kept); the answer couldn't be read; a new AI request is needed (a free rerun that would have called); the PDF, the request or a saved cost record changed between two requests (those sent before are kept with their cost) | decide.py's line, `run.json` `error` |
| Review, apply | the review page couldn't be prepared (**Open the review page** prepares it again, free); decisions made for another file; an error while applying, checking or writing the report | the step's log line |
| Interrupted | stopped before it finished (nothing sent); stopped during the AI request (charge unknown); stopped after the reply (going on is free) | the job file |

"The text doesn't match the pages" offers no button. A reviewer compares the pages, or whoever looks after the app runs
the PDF from the terminal with every page recognized again (`FORCE_OCR=1 OCR_LANG=… bash run_api.sh …`, shown in Details).

**Protected PDFs.** A PDF can open without a password and still be encrypted, with settings that restrict how it
may be used, such as copying, changing or printing (an owner password). Encrypted PDFs are not decrypted, so a new run of one stops before anything is sent, and
the card asks for an unprotected copy from the publisher or the library. The home page lists such a PDF as protected, with
no **New run**. A run that was already made from one goes on: its review, "Review again" and applying the decisions work
as before. A free rerun (`FROM=`) of such a book under a new label is a new run, so it stops too: for a tagged
PDF, `INTAKE=off AUDIT_AGAIN=1` lets it through. An untagged one requires an unprotected copy.

**Draft PDFs.** A draft built with **Build a draft PDF** on the review page is an unchecked result that already holds the
AI's text. Added as a new PDF, it is listed as a draft from a review, with no **New run**, and the row asks for the original
PDF. A run of one stops before anything is sent.

A run from the terminal with `INTAKE=off` skips intake, so `audit.py` is the first step to open the PDF. It stops the
same PDFs with the same words as intake:
- a PDF locked with a password, a protected one, or a draft from a review: exit 3, flagged for a reviewer, printed as `audit: stopped: …`
- a PDF that can't be opened at all, such as a damaged or cut-short file: exit 1, printed as `audit: failed: …`

Nothing is written for the PDF, and the app shows the same card as at intake. `apply.py` does the same when it is run on
such a file.

**Tags that lead back to themselves.** In a damaged PDF, a tag can contain a tag that it stands in itself, so its tag tree has no
end. The audit stops such a PDF before any AI request: exit 3, flagged for a reviewer, printed as `audit: stopped: the tags lead back
to a tag that they stand in, …`. `apply.py` and `verify.py` stop as well when they are run on such a file by themselves. A person must repair the tag
tree, for example in Adobe Acrobat's "Tags" panel, and the repaired PDF is then run as a new one.
All three stop in the same way when an index of the tags (`/ParentTree`, or `/IDTree` for their IDs) leads back to itself: `audit: stopped: the index of the PDF's tags leads back to itself, …`.

### Ending the hold of a damaged job file

**"Job Details Unavailable"** means that a file of a job is damaged, so the app can't tell whether the job is still running. Until that is put right, its PDF, and the batch the PDF is in, can't be started, sent, moved or recovered. A new run of the PDF works meanwhile. Ending the hold takes a person at the computer that runs the app. Nothing on the app's pages does it.

1. **Find the job.** In `pipeline/`, with its Python environment on, this lists the damaged job files that hold something. Each line is a job's id, which is also its file's name without `.json`:

   ```bash
   python3 -c "import sys; from webapp.jobholds import Held; print(*[job for job, _ in Held(sys.argv[1]).rows], sep='\n')" ../runs/.app/jobs
   ```

2. **See whether it is still running.** `ps -A -ww -o command= | grep '[j]obrun.py'` lists the jobs that are, each with its id. If the job is there, wait until it ends: it may be sending AI requests, and its file may be written again.
3. **When it isn't running,** move its `.json` file out of `runs/.app/jobs/` into another folder, for example `runs/.app/jobs-set-aside/`. Don't delete it. Its `.log`, in the same folder, says what the job did.
4. **Reload the page.** The hold is gone, with no restart. If the job was one that sends AI requests (its id ends in `spend`, `batch`, `ai-retry` or `ocr-lang`), compare the PDF's cost with the AI service's activity page before starting it again.

## Not supported yet: PDF 2.0

The pipeline is built for PDF 1.x tagging (PDF/UA-1). Every sample PDF is PDF 1.3–1.7, and the auto-tagger writes PDF 1.x. A PDF 2.0 file is therefore **stopped before any paid request and before any change**, and goes to a reviewer.

A PDF counts as PDF 2.0 when:
- its PDF version is 2.0 or later (the catalog's `/Version` counts when it is later than the header), or
- its tag tree declares namespaces (`/Namespaces` in the structure tree root): PDF 2.0 tagging, even under a 1.7 header.

Intake checks first, tagged or not. It stops the PDF with status `stopped` and exit 3, and `intake.md` / `intake.json` give the reason. A batch shows the PDF as **flagged at intake** and leaves it out of the cost estimate.

**Why it stops instead of running.** veraPDF runs the PDF 1.x WCAG profile, and the audit, executor and checks read only the plain `/RoleMap`. A PDF 2.0 file would be described against the wrong standard, and its correct PDF 2.0 tags could be changed into PDF 1.7 ones. The details are below.

## For developers

### Where the app's failure cards come from

Every case in [Runs started from the app](#runs-started-from-the-app) is a row of `webapp/failures.py`, keyed by step. Each matched string is checked against the tool that prints it (`tests/test_failures.py`).

### How the PDF 2.0 check works

The check is in `lib/support.py`.

- `audit.py` and `apply.py` check again (exit 3) for runs that skip intake (`INTAKE=off`) or reuse an older audit or a saved reply (`FROM=`, `REPLY=`), so no output file is written for such a PDF.
- `tests/test_support.py` checks each of these stops on small PDFs made by the test.
- `scan.py` shows each PDF's support in a **Supported** column, and counts unsupported PDFs in its totals.
- `ALLOW_PDF20=1` lets a PDF through. It is only for building PDF 2.0 support; never use it on real work.

**What would go wrong without the stop.** A copy of an earlier sample book saved as PDF 2.0 gets exactly the PDF/UA-1 result (4 rules), while veraPDF's PDF/UA-2 check (`-f ua2`) fails 8: structure destinations for internal links, `Ref` on contents entries, the Document tag's namespace, the PDF/UA-2 identifier, and others. review.md would describe the PDF against the wrong standard.

Worse, PDF 2.0 types (`FENote`, `Title`, `Aside`, `Em`, `Strong`, `Sub`, `DocumentFragment`) are not standard in PDF 1.7. They can be reported as unmapped (7.1-5) and sent to the AI as `rolemap` decisions. The executor would then retype correct PDF 2.0 tags into PDF 1.7 ones, for example every `FENote` into `Note`, which PDF 2.0 no longer has.

### What full PDF 2.0 support needs

Then remove the guard for PDF 2.0:

1. **veraPDF profile by version:** pin `WCAG-2-2-Machine-PDF20.xml` (veraPDF-validation-profiles `rel/1.30`), and have `vera.start()` choose it for PDF 2.0. Classify its ISO 14289-2 rules in `verapdf/rules.json` (WCAG or PDF/UA-only) and in `vera.py` (`EXECUTOR`, `KEY`, `PERSON`).
2. **Namespace-aware role mapping:** read `/NS` on tags and `/Namespaces` with `RoleMapNS` in `audit.py` (`mapped`, styles), `lib/apply_tree.py` (`mapped`, `RMAP`), `lib/apply_headings.py` (`op_rolemap`), `lib/apply_finish.py` (`fix_standard_remaps`, `fix_rolemap_cycles`) and `verify.py`.
3. **PDF 2.0 types:** treat `FENote`, `Title`, `Aside`, `Em`, `Strong`, `Sub` and `DocumentFragment` as standard, and never map them back to PDF 1.7 types. Teach the prompt (a new version) the PDF 2.0 equivalents for notes, titles and lists.
4. **PDF/UA-2 requirements the executor could meet:** structure destinations for internal links (8.8-2), `Ref` on TOCI (8.2.5.8-1), the Document tag in the PDF 2.0 namespace (8.2.5.2-2), `Lbl`/`LI` rules, and MathML for formulas (associated files).
5. **Test files:** at least one real tagged PDF 2.0 book; there is none in `samples/` yet.
