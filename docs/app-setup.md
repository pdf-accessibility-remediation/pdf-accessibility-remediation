---
title: Setup, settings and security
parent: The app (browser)
grand_parent: Review and ship
nav_order: 7
---

# Setup, settings and security

This page is for whoever installs and runs the app: what it needs, its settings and limits, how it keeps other pages and programs out, and how Move to Trash works. Internals are at the end, under [For developers](#for-developers).

## Setup

The app needs what the pipeline needs ([Setup](setup.md)). At start it checks every item at the same time and prints each as ready or missing, with the command that fixes it. The first start after an update of the pipeline takes a few seconds longer when there are many runs, because their rows on the home page are worked out again ([how](home-workspace.md#where-the-app-keeps-names-and-the-home-list)). The run page shows a **Setup** warning only when a tool is missing.

- **Required** (the app does not start without them): the Python libraries, veraPDF (its version line, for example `veraPDF 1.30.3`) and Java.
- **Untagged PDFs only** (a warning): OCRmyPDF, Tesseract and its language packs.
- **The API key is not checked at start.** It must be in a `.env` file ([Setup](setup.md), step 3), not only exported in the shell. The app gives its commands a clean environment and drops an exported `OPENROUTER_API_KEY`. The app never reads `.env`; `decide.py` reads it itself.

## Settings

Settings come from one place, read in this order (later wins):

1. `pipeline/webapp/settings.json`: committed, neutral defaults.
2. `pipeline/webapp/settings.local.json`: this machine's own values. It is git-ignored; create it by hand.
3. `--config FILE`: a file of your own, for example for tests. It may not be either of the two files above.
4. An exported `VERAPDF` (the launcher's path), which wins over every file.
5. The [Settings page](home-settings.md) (#87), for the limits, the counts, the batch and upload sizes and the default reviewer name only. What it saves wins over the files. **Reset to defaults** on that page goes back to the files' values.

| Key | Default | What it sets |
|---|---|---|
| `host` | `127.0.0.1` | Where the app listens. Only `127.0.0.1` is accepted: the app has no logins, so it is not reachable from other computers |
| `port` | `8760` | The app's port. The review pages use 8765–8784, as from the terminal |
| `runs`, `samples`, `uploads` | `../runs`, `../samples`, `../uploads` | The folders, relative to `pipeline/` (or absolute). See [The folders](#the-folders) |
| `jobs` | `../runs/.app` | The job files, their logs, and the app's own small files |
| `max_jobs` | `3` | How many single runs go at once. Open review pages do not count until they apply. A batch runs alone, and so does a single run of a PDF over 1,000 pages |
| `batch_jobs` | `10` | How many PDFs of a started batch are in progress at once (batch_api.sh's `JOBS`). Subject to change once the hardware limits are measured |
| `batch_estimate_jobs` | `batch_jobs` | How many PDFs of a batch are estimated at once. When it is not set, it takes `batch_jobs`, as before the two were separate settings |
| `max_books_per_batch` | `50` | The most PDFs "New Batch" accepts. batch_api.sh in a terminal has no cap |
| `upload_max_mb` | `1024` | The largest PDF "Upload a PDF" and **Bring back an edited PDF** accept, in MB |
| `limits` | not set | The dollar limits (see [The limits](#the-limits)) |
| `reviewer_default` | empty | The name the review page's Reviewer box starts with, when no name was saved |
| `tools.VERAPDF` | empty | The veraPDF launcher. Empty: `verapdf` on the PATH |
| `tools.path_prepend` | `[]` | Folders put first on the PATH the app's commands get, for example Java's |

### The folders

`uploads` holds the PDFs added with "Upload a PDF" and not used yet ([The home page](home-runs.md#upload-a-pdf)). A run started from the app moves its PDF into its own `source/` folder. Edited copies uploaded with **Bring back an edited PDF** go to its `.edited/` folder, which is never listed as PDFs.

`samples` is never listed; it is only searched by sha256 for the original of a run made before runs kept their own PDF. Every job writes into `runs` (the app passes it as `RUNS_DIR`).

### The limits

`limits` sets, in dollars, what the estimates are compared with and the most a "Start remediation" may bind. The defaults are `DEFAULT_LIMITS` in `lib/costs.py`, one place for the app and the terminal (set from the collection's estimates, #155):

| Key | Default | Most accepted | The terminal's variable |
|---|---|---|---|
| `per_call_usd` | $2 | $20 | `MAX_USD` (one AI request) |
| `language_usd` | $25 | $250 | `LANGUAGE_MAX_USD` (the language step) |
| `page_reads_usd` | $25 | $250 | `PAGE_READS_MAX_USD` (the page readings) |
| `per_book_usd` | $50 | $500 | `BOOK_MAX_USD` (a PDF, every step together) |
| `per_batch_usd` | $250 | $2,500 | `BATCH_MAX_USD` (a batch, with what it has spent) |

The most accepted is `LIMIT_CEILINGS` in `lib/costs.py`, ten times each default: a value above it, 0 or less, or an unknown key stops the app at start with the reason. An estimate's dry runs get `language_usd`, `page_reads_usd` and `per_book_usd` as `LANGUAGE_MAX_USD`, `PAGE_READS_MAX_USD` and `BOOK_MAX_USD` (the language step fills to the room left in the per-PDF limit), so a raised limit counts from the next "Get a new estimate".

When an estimate is over a limit, the page names the limit, what the PDF or batch could cost, and the amount the limit must be at least (the worst case rounded up to the next dollar), and says it can be raised on the [Settings page](home-settings.md).

A value here or in `settings.local.json` overrides them, and the [Settings page](home-settings.md) overrides both while the app runs. See [What a run may cost](options.md#what-a-run-may-cost).

"Check credit again" keeps the last credit read for 10 minutes in `runs/.app/credit.json`: dollars, whether they are the key's limit alone, and the reason a read failed, never the key.

### Jobs that share a limit

A batch's "Start remediation" and each "Ask the AI again" in it share the batch limit. Every paid job of the app shares the credit. So a paid job starts only when this adds up to no more than the limit: what the batch has spent, charges that aren't known (at the most they could be), what each other waiting or running paid job may still spend, and the most this one could cost (`webapp/sharedmoney.py`). For the credit it is the same, with the last credit read in place of the limit.

- **When it is looked at:** before the button is shown, when it is selected, and when the job's turn comes, with the limits and the costs as they are then. The last two happen under the jobs' lock, so two clicks at the same moment never both pass. At its turn the last credit read counts only when it is less than ten minutes old and no other job was charged since. Each step of the job reads the credit itself before it sends.
- **Nothing is stored that could stay behind.** The amounts are worked out each time from the job files and the costs. A job that has ended, whatever way, holds nothing.
- **Nothing counts twice.** A running job counts as its approved maximum and what its folder had cost when it started (`spent_at_start` in the job file), or as what its folder has cost by now when that is more. `credit.json` keeps what the running jobs had spent when the credit was read (`sent`), and which jobs had ended in that same second (`over`), so a charge that the figure already has isn't taken off again. When another job was charged after the last read, a click reads the credit again. When a job ends during that read, the jobs and the credit are read once more. If one ends during that read too, and the credit might not be enough, nothing is started, and the page says to select the button again. When the credit can't be read, the last figure counts, with each running job at its maximum. When a job has ended since that figure, nothing is started, and the page says why the credit couldn't be read.
- **At its turn,** the older waiting jobs and the running ones come first. A job that no longer fits ends, nothing is sent, and its page says what to do.
- **A damaged job file:** a job that may be running counts, whatever can't be read in its file, unless the file still says that the job is free. When its approved amount can't be read, it holds the other paid jobs that share a limit with it back until it has ended. When its file doesn't say which batch it is in, or says two different things, it holds every paid job back until then.
- **A job file that something else than the app changed:** each job file has a `checksum` of everything in it, written again with every change the app makes. When it doesn't match, nothing in the file is trusted: the job never starts, and one that is running holds every paid job back until it has ended. It isn't marked as sound again. A job file from an earlier version of the app has no checksum and works as before.

### Java that is not on PATH

Put its `bin` folder in `path_prepend` in `settings.local.json`. For example, with Homebrew's openjdk@21 and veraPDF installed in your home folder:

```json
{
 "tools": {"VERAPDF": "~/verapdf/verapdf", "path_prepend": ["/opt/homebrew/opt/openjdk@21/bin"]}
}
```

On Linux or WSL, Java is usually on PATH already. If it is not, use the folder `which java` would show (for example `/usr/lib/jvm/java-17-openjdk-amd64/bin`).

### veraPDF is never off in the app

`VERAPDF=off` is refused from any source: a settings file, `--config`, or the shell. The start check passes only with a veraPDF version line; the command line's `VERAPDF=off` (which `vera.py --check` accepts) does not count. No setting skips the check.

The app's own tests do not weaken this: they unset `VERAPDF` and give, through `--config`, a small script that answers `--version` as veraPDF does.

## Security

- **Only `127.0.0.1`.** No logins, no access from other computers. The settings keep the host and the folders in one place for a shared machine later.
- **Only the app's own pages can act:** every request must name the app as its host, and every button's request must be JSON from the app's own pages.
- **No framing:** every response of the app, and of the review page, says it may not be shown inside another page (`X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`). So another site cannot frame a run page and trick a click on a button.
- **Scripts:** a run page (and any report page the app serves) runs only the app's own scripts, the app's own one-line calls to them (a fixed set of nine, see [Page changes in one step](app-run-page.md#page-changes-in-one-step)) and the page's one other inline script (the report's), each inline script identified by its sha256 when it is served.
  - A `javascript:` link in a report's text, or any other script, does not run (and report_html.py no longer makes such a link live in the first place: only "#…", http:, https: and relative paths).
  - review.html on disk is unchanged; opened as a file it has no such policy, and no buttons.
- **Files:** only the files the run's pages need are served, and nothing outside the runs folder (never `.env`).

## Acrobat

The review page's "Open in Acrobat" links (#143, see [The review page](review-page.md#open-in-acrobat)) start Adobe
Acrobat or Acrobat Reader on this computer:
- **macOS:** with `open -b com.adobe.Acrobat.Pro`, then `com.adobe.Reader`; the review copy opens at its page by
  itself, so macOS asks for no permission.
- **Windows (the app under WSL):** `Acrobat.exe` or `AcroRd32.exe`, found in the registry's App Paths through `reg.exe`
  (both registry views, the machine's and the user's), started through WSL with `/A "page=N"`. WSL is recognized by
  `WSL_DISTRO_NAME` or "microsoft" in `/proc/version`. The copy is written to the Windows temporary folder.
- **Linux, or WSL without Windows interop:** no Acrobat is started; the page offers the copy in the browser.
- **Windows-side clean-up:** each review page's copies sit in a folder of their own in the Windows temporary folder, named
  with its process number, and a later review page removes the folders whose review page has stopped. A review page in
  another WSL distribution can't see that number, so it may take another distribution's open review page for stopped
  and remove its copies: run the app's review pages from one WSL distribution.

## Limits

- **The review page is still review/server.py,** on its own port. The app starts it and sends the browser there.
- **One review at a time per run, wherever it was started:** the app, a review page opened from a terminal, `--pin` and the part of `run_api.sh` that applies the decisions take the same lock ([The review lock](review-again.md#the-review-lock)). Intake and the AI request, before that part, don't take it: a second start of the same unfinished run in a terminal is stopped only once the first has reached the apply.

## Move to Trash

**Move to Trash** never deletes anything, and **Recover** in the home page's Trash view, or **Undo** right after a move, brings an item back (#96). How to use them, what each confirmation says, when a move is refused and what Recover restores are in [Finding your way](home-workspace.md#move-to-trash). This section is for whoever looks after the app: where the items go, and what to do when the app can't put one back.

**Where things go:** the macOS Trash (`~/.Trash`), moved there whole by renaming, never copied then deleted. When the Trash is on another disk than the app's folders, the move is refused. Names in the Trash:
- a single run: `<short name> - <run label>`, for example `ilokano - First-pass-March`
- a whole batch: `batch - <label>`
- one PDF of a batch: `batch - <label> - <short name>`, with its files from the batch folder in `_batch-files/` inside it
- an added PDF: its own file name, with its note from "Upload a PDF" (`<name>.json`) beside it

A name already in the Trash gets " 2", " 3"…, before a PDF's ".pdf": "ilokano 2.pdf", with its note "ilokano 2.json".

**Finder's own Put Back** doesn't know items the app moved, because Finder only remembers its own moves. Use the app's **Recover**.

**Uploading the PDF again also works,** for a PDF emptied from the Trash: **Choose PDFs** on the home page. The app finds it by its sha256, so its runs can "Review again" again, and a run that was waiting for "Start remediation" (or "Get a new estimate") goes on with the copy, its estimate unchanged. A different file name is fine: the copy's sha256 is read again before it is used, and the result is named after the copy's file name.

**Putting one back by hand** (for whoever looks after the app, not offered on its pages), only when the Trash view can't: PDFs taken from a batch before #96 (the log doesn't hold the lines the move took out of the batch's records). Open the Trash in Finder and drag the item back to the folder the move log names under `from`:
- a run back into `runs/<short name>/` under its label
- a batch into `runs/batches/` under its label
- an added PDF into the uploads folder (`uploads/` at the repository root) under its file name

The app finds a folder or PDF dragged back at once: a run is listed again, and a PDF's runs can "Review again" again. Its plain name doesn't come back by itself (the log keeps it), and a batch's PDF dragged back is not on the batch's list of PDFs again.

**Only what the home page lists can be moved:** a run folder (never `runs/.app` or another folder whose name starts with "."), a batch folder, a PDF in the uploads folder.

## For developers

### Move to Trash internals

- **The record of every move:** `runs/.app/trash-log.json` holds what, from which folder, to which name in the Trash, and when; for a PDF, its sha256 and the runs made from it. A run's or batch's plain name moves from `run-names.json` into it. Since #96 each entry also has:
  - `move`: the move's id, shared by the entries of one partial batch move, or of one move of several PDFs from the PDF list (one entry per PDF). **Recover** and **Undo** name a move by it. An entry from before has none; the view gives it `log-<index>`, its place in the log, which never changes because the log is only added to.
  - `ino`: the item's inode in the Trash. **Recover** checks it, so an item emptied from the Trash is never confused with a later one given its name. An older entry has none; then a later move logging the same name in the Trash tells the same thing.
  - a PDF taken from a batch: `books`, its lines in the batch's records before the move (`batches.book_lines`: the list of PDFs, the record's entry and its OCR language, ocr_langs.tsv, each with its place), and the PDF's name
  - a whole batch: `books` (the PDFs' names), `saved`, and `given_back` (where a saved batch's PDFs went in the upload list)
- **A move is whole, or it isn't made.** When a rename, the log or a batch's record can't be written (a full disk), what moved comes back and every file is as it was; the page says "The files couldn't be moved to the Trash because the disk is full. Nothing was moved." and a next step. The reason is named only when it is known (`lib/plainerrors.py`); the technical text goes to the app's log (`webapp/allornone.py`). What a batch's PDFs have cost is written into its `trashed.json` before their folders move. That entry isn't counted while the same folder (`ino`) is still in the batch, so the cost is counted once whether the move ends or not.
- **When a move can be neither finished nor undone,** the page says "…, and the move couldn't be undone." and names what isn't in its place. In the Trash and not in the log, it isn't in the Trash view: put it back by hand (above). Its cost goes on counting in its batch, and a cost that can't be read goes on stopping the batch.
- **Recover** (`trash.put_back`, `/api/trash/put-back`: the button said "Put Back" before 2026-12-23) appends `{"what": "put-back", "move": <id>, …}`. A recovered move leaves the Trash view, and `moved_pdf` no longer reports its PDF as moved.
- **Recover's checks,** made again under the lock: the item is in the Trash under its logged name and is the same item; its old place is free and inside the app's current folders; no job uses its name (a batch's queued summary job doesn't count); a PDF's sha256 is the logged one and no upload has the same content; a batch's PDFs wait for their batch; a saved batch's PDFs are all in the upload list. A PDF taken from a batch before #96 is refused (no `books`).
- **Recover's steps:** An error in the first four renames back into the Trash whatever moved, with the batch's records as they were, and gives a saved batch's PDFs back to the upload list. The steps:
  - a saved batch's PDFs taken out of the upload list as New Batch took them (moved, or copied when an older run still reads the upload) and given their own file names again, in its folder while that is still in the Trash: a large PDF can take time to read or copy
  - each item renamed back (a batch's PDF also gets its files back from `_batch-files/`, which goes); from here until the entry in the log, or until the undoing is done, the jobs' lock is held
  - a partial move's lines back in their places (`batches.restore_books`), and its entries out of `trashed.json` (removed when empty)
  - the entry in the log
  - the plain name restored, unless a name was set meanwhile; a batch's summary job; linked runs' pages drawn again; the home page's cache refreshed
- The run's job files stay in `runs/.app/jobs/`. The home page lists folders, so nothing shows for a moved run.
- **Locks:** `runs/.app/trash.lock` is held around every move and every Recover, not only the log's writes (#96), so a move and a Recover never interleave; it is re-entrant in a thread and the first in the order. Then a batch record's lock, the names lock and the uploads lock, and each run's record lock, taken once, in path order. Last is the jobs' lock (`dispatch.lock`), from the last check until the move or the Recover is in the log, or undone, so no job starts on files that may still go back. No PDF is read or copied under it. A job asked for meanwhile waits, then finds that the folder has gone and is refused ("This PDF's files are no longer in their place."). "Remove from batch" works the same way.
- A partial batch move rewrites the app's list of PDFs (`runs/.app/batches/<label>.books.txt`) and record, so "Get new estimates for the unfinished PDFs" or a `RETRY=1` never sends a PDF that is in the Trash. Any estimate of the batch is stale from then on, because its fingerprint covers the PDFs it was made for.

Opened as a file, `review.html` has had no terminal command since 2026-10-29; the command is in [Reviewing the work order](review-step.md).
