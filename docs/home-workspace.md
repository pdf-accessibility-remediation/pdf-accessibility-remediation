---
title: Finding your way
parent: The app (browser)
grand_parent: Review and ship
nav_order: 1
---

# Finding your way around the app

This page explains the home page's lists of PDFs, runs and batches, how to move between the app's pages, and how to move something to the Trash and recover it. Internals are at the end, under [For developers](#for-developers).

## The home page

The page is titled "PDF Accessibility Remediation", with "Preparing PDFs for WCAG 2.1 AA and ADA Title II" under it. At the right of the title is **Settings**, where [light or dark mode](home-settings.md#dark-mode) is chosen too. The title sits directly on the page's background, with no bar behind it, and scrolls away with the page.

Its sections are full-width cards with a thin outline, as on the run page: 20 px apart, or 12 px on a phone. In light mode a card's title has a thin line under it; in dark mode it has a gray title bar. The main buttons and the selected view are blue. The filters' top lines and the status pills keep their own colors.

- **Upload a PDF:** a drop zone to add PDFs, and the list of PDFs added (see [Upload a PDF](home-runs.md#upload-a-pdf)).
- **Active Work:** shown only while a job runs or waits to start, a review page left open included (the app keeps it ready until **Finish review** or **Stop reviewing**). A line under the heading says so: 'View ongoing processes and open reviews. Select "Open" to return to an item.'
  - Each line has its PDF, its run name, its step ("Remediation: Preparing the review page") or its place in line ("Queued (#2)"), and **Open**, kept current while the page is open. A review page left open says "Session open".
  - A running estimate reads as what it is doing: "Getting the estimate: Auditing the PDF", "Getting a new estimate: …" (#176). Other jobs read "Running: …" after their action.
  - A job that ends is announced; focus never moves by itself. How the list stays current: [For developers](#how-active-work-stays-current).
- **My Workspace:** your single runs and batches, and what was moved to the Trash (below). When a job starts or ends, the rows, their statuses and the filters' counts are drawn again without a reload. Focus, the filter and the search stay; while a menu, a name box or a pop-up is open, or a search is being typed, the redraw waits.

### My Workspace

A switch between **Single Runs** and **Batches**, a search (by PDF or run name; by batch name; by name in the Trash), and a row of filters: **All**, each status group with its count, and last **Trash (N)**. The row is the same on both views and its counts are the shown view's. **Trash (N)** is a filter like the others: under **Single Runs** it lists the single runs and uploaded PDFs moved to the Trash, under **Batches** the batches and the PDFs taken from a batch, and N counts them (the whole Trash of that kind, whatever the search). While it is selected it is the row's current choice and the switch keeps its pressed button: the other switch button shows the other kind's Trash, and a status button leaves the Trash for that view filtered by it. The address is `?group=trash` (with `view=batches` for Batches); an older `?view=trash` opens the Single Runs Trash. The Trash view is under [Recovering from the Trash](#recovering-from-the-trash).

- **A single run's row:** its run name, the PDF's name, "Source PDF: <file name>", its status pill, **Pages**, **Date Created**, **Open** and a "⋯" menu.
- **A batch's row:** its name, its status pill with its state in words beside it ("0 of 2 Ready or Shipped"; "2 of 3 Ready to Review · 1 stopped" when a PDF stopped), Pages (the total of its PDFs; "(1 PDF not counted)" when one has no count), Date Created, **Open** and a "⋯" menu.

There is no AI Cost column: a run's cost is in its run page's header, a batch's on the batch page. Rows come 25 at a time (**Show more runs** / **Show more batches**). Listing a run never changes it.

The switch, a filter (**Trash (N)** too), a search and **Show more** swap the table in place, with no reload and no jump to the top. The address keeps the choice, so refreshing keeps it. Focus stays on the control used, and the new count ("3 batches · In Progress") is announced. Enter in the search box keeps the view shown, and after the table is swapped the caret is at the end of the search text, so typing goes on where it stopped (#93).

### The "⋯" menus

Beside **Open** (on a PDF, beside **New run**), a "⋯" button named "More actions for <name>" opens a menu: **Edit name** and **Move to Trash**.

It is a menu button. Enter, Space or the arrow keys open it; the arrow keys, Home and End move in it; Esc closes it and puts focus back on "⋯"; Tab or a click outside closes it. Opened with the mouse, no item is highlighted; opened with the keyboard, the first item is.

**Edit name** turns the row's name into a text box in place (**Save name** or Enter; **Cancel** or Esc). On a run or a batch it changes the plain name the pages show, never its folder; a batch's PDFs are named by their batch. After a Trash dialog or a name box closes, focus is back on the row's "⋯".

### Status groups

Each row has a pill naming its group in words; color is never the only signal. A batch has its state in small text beside it, a little apart from the pill. A single run has the pill alone, and its exact status is on its run page. Done is Ready or Shipped only, so a Not Ready run never reads as done.

| Pill | Color | A run is in it when |
|---|---|---|
| Not Started | gray | its estimate is ready (or waits for a new one), nothing paid |
| Processing | teal | a job runs for it (an apply after "Finish review" included; an open review or OCR review page stays in Ready to Review until "Finish review" applies it) |
| Queued (#2) | steel blue | its job waits to start. The number is its place in line, and is left out when it has none. The filters count it under Processing |
| Ready to Review | blue | its review or OCR review page waits for a reviewer (open or not), it is held because some AI suggestions are missing, or a Review again session is open |
| In Progress | amber | it waits for its language, was reviewed but not applied, stopped for a reviewer or was stopped, was interrupted (going on costs nothing when the reply is saved), Not Ready, Pending Evaluation |
| Done | green | Ready or Shipped only |
| Failed | red | its last job ended with an error |

A batch is Queued while it waits to start, Processing while it runs, Failed when its job failed, Ready to Review when one of its PDFs is (its state says how many), Done when every PDF is Ready or Shipped, Not Started before "Start remediation", else In Progress.

**Statuses** use one set of words everywhere:
- Not Ready, Pending Evaluation, Ready, Shipped (each followed by "· N issues noted" when it has them)
- Ready to Review, Waiting for a Language
- Estimating, Estimate Ready, Running, Queued (with its place in line, "Queued (#2)", when it has one)
- Stopped: Needs a Person, Failed, Cleared
- Run Details Unavailable: a file of the run (`record.json`, `run.json` or `_intake/intake.json`) is damaged. The row has the folder's name and no cost, and nothing can be started, approved or shipped from that run. Its page says which details are damaged and what is wrong with them. Start a new run of the PDF, which is charged again if it uses the AI. A batch that holds such a PDF can't be sent until the PDF is moved to the Trash

### PDF names

A PDF is named by its Book Name. That is the name a person gave it, else the PDF's own Title with a conservative cleanup, else the file name without ".pdf", with "_" and "-" read as spaces. The cleanup removes a leading "_tag_" such as "_no template_", and a trailing " copy" or " copy 2"; the Title is used only when it still looks like a title (not empty, not "untitled", not a file or program name).

After an upload, each new PDF comes first in the list, highlighted, with its name in a text box to check or change (**Save name** or Enter; **Cancel** or Esc keeps it). No message is shown and the focus isn't moved into a box; screen readers hear "Added "<name>"" or "Added 3 PDFs". When a file wasn't added, is locked with a password or couldn't be read, a message says so and takes the focus (the same words, then each problem). **Edit name** in a row's "⋯" menu opens the same box in place at any time.

Names are the app's own: never written into a run's record.json or review.html, and read each time a page is drawn, so a new name shows everywhere at once. Names are cleaned (no control or direction characters) and escaped.

Under the name, everywhere a PDF is named (the home page, a run page's header, the batch page and its side column), a line reads "Source PDF: <file name>". This is the one file name the pages show: it tells two copies of a PDF apart.

## Moving around the app

**The Home page button.** Every page the app serves except the home page itself has a **Home page** button at the top, after "Skip to the content":
- On a single run's page it is the house left of the PDF's name (#223). The Settings page has it left of its title too.
- On the batch page it is the house left of the batch's name, with **Hide the PDF list** / **Show the PDF list (N)** (a button with three lines on it) right below it.
- On a batch PDF's page, **Home page** is the house left of the name, as on a single run's page, and the list's button
  is on the "Assigned to the batch" line under the facts.
- On the Accessibility Evaluation page, the review page, the OCR-only page and review.md in a page, it is at the title's left, with **Back to the run page** (a button with a page on it) right below it. On the review page and the OCR-only page, both stay at the window's top right beside **Show header** while the header is hidden.
- A previous result's dashboard has it in its own bar, after "Review again from This Session".

"Home page" and "Show/Hide the PDF list" are the same size wherever they sit together.

**The top of a page.** On every page except the review page, the title and its buttons sit directly on the page's background, with no bar behind them, and scroll away with the page. The review page keeps its header in view while you scroll.

**The Settings button.** The home page has a **Settings** button (a gear, its name spoken and shown on hover) at the right of its title. No other page has it. It opens the [Settings page](home-settings.md), where the spending limits, how many runs go at once, the other limits, and light or dark mode are changed.

**Links that act look like buttons.** A link that opens one of the app's pages is drawn as a button; the side list's entries, "Batch: <name>" at its top included, are drawn as list rows. Links inside text (a report's details, "The plain file") are blue and underlined. A button's only hover feedback is a highlight, never an underline. The keyboard's focus ring stays.

### The run page's header

The header is at the top of the page, on its background: the PDF's name, "Source PDF: <file name>", then the run's details in plain words on one line where the width allows.

They start with the run's name, for example "mm · 321 pages · Run on November 6, 2026, at 9:29 PM · AI Model: Claude Sonnet 5.5 · AI Cost: $0.27 (expected $0.31, max estimated $0.67)". Labels are in Title Case. The expected and maximum figures are the ones the run page showed and the person agreed to with "Start remediation" (#176: the app passes them to the run, which records them as `run.shown`), for the whole run: the work order and figure requests, the pages read, and the language step.

A run started before that, or from the terminal, shows the figures worked out from its estimates, the language step's included (before, it was left out, so a long PDF read "AI Cost: $3.51 (expected $0.21, max estimated $0.62)").

The model is named in plain words, never by its id; for a run made from a saved reply, it is the original call's model. The AI Cost reads:
- "AI Cost: none (a saved reply was used)" when no new request was made
- "AI Cost: none (no AI request: a PDF edited by hand)" for a run made from a hand edit and brought back for review (no model is named)
- "AI Cost: not recorded" when the record has no cost
- nothing, before the AI has answered

A PDF in a batch adds "Assigned to the batch "<name>"" under its facts, with the list's button after it; its **Home
page** is the house on the title row. "Batch: <name>" in the side list leads to the batch page.

Run Actions is a card below the header and doesn't repeat the cost. Run Actions, the Accessibility Evaluation and "Ready to Ship?" are 20 px apart (12 px on a phone), and keep a gap from the side list when it is shown. While a job runs, its card has the one spinner, on its status line.

## Move to Trash

**Move to Trash** is in the "⋯" menu of each single run and batch in My Workspace, and of each PDF in the PDF list. For several PDFs of the list, tick them: a trash can button (**Move selected PDFs to Trash**) appears at the right end of the row with **New batch**, and goes when nothing is ticked. It is also on the batch page, for the whole batch (**Move this batch to Trash**) or the PDFs ticked in its dashboard (**Move selected to Trash**), except while the batch is estimating or running. Every label and dialog title says "Move to Trash" ("Move This Run to Trash?"). Every move asks first, naming what goes in plain words.

Each confirmation ends with what happens (#96): "This PDF will be moved to the Trash on this computer. To bring it back, select "Recover" for it under Trash in My Workspace on the home page." (for a run or a batch: "This folder will be moved to …"; for several PDFs ticked in the PDF list or in a batch: "These PDFs …" or "These folders will be moved to … To bring them back, …"). After the move the home page says "Moved to the Trash: <name>." (the PDF's, run's or batch's name; several PDFs as below), with an **Undo** button.

After **Move selected to Trash** moves only some of a batch's PDFs, the batch page says it instead, naming each PDF moved: up to three, then "and N more" ("Moved to the Trash: A, B, C and 2 more."), with **Undo**; the message takes focus, as the home page's does. **Undo** does what **Recover** does for that move (below).

**A run:** its run name and PDF, and "The remediated PDF, its report and its review go with it." It names only what the run has. A run with none of them says "It has no remediated PDF, report or review yet." A shipped run adds "This run was shipped. Its record of what was shipped and who approved it goes with it."

**A batch, or PDFs in it:** each PDF is named. After a partial move:
- The PDFs are out of the batch's list of PDFs, its record and its OCR languages, so nothing sends them again.
- summary.md, summary.html and the page's dashboard are drawn from the PDFs left.
- **Total Cost:** counts those, and a line follows: "1 PDF moved to the Trash (AI cost $0.45)", so the spend is never hidden. summary.md has the same line. When a PDF's cost record is damaged, the line says for how many, and nothing more of the batch is sent.
- Moving every PDF moves the batch.

**An added PDF:** when runs were made from it (by sha256), each is listed under "These runs were made from:" with its date and status, then "These runs keep their remediated PDF, report and downloads." Each run gets a line on what the move changes for it:
- ""Review again" still works: the run kept its own copy" (its intake made one)
- "…the run uses another copy of the PDF" (its review reads a different file with the same content, e.g. in samples/)
- "…another copy of the PDF is in the app's folders" (found by sha256)
- ""Review again" will require this PDF: it can be recovered from Trash in My Workspace on the home page." (a tagged PDF whose review reads this very file: its review record names the original itself)
- ""Review again" already doesn't work for this run: … Moving this PDF doesn't change that" (its own intake copy is missing, or its record doesn't say which PDF it was made from, so recovering the PDF wouldn't help)
- "Applying its reviewed decisions will require this PDF: it can be recovered from …" (waiting for its first apply)
- a run before its result gets no line

Several PDFs ticked in the PDF list are each named with their own runs, and go as one move: one **Undo**, and one row in the Trash. When one of them can't be moved, none is, and the dialog names it.

Those runs stay. A run that needs the PDF says on its page: "The original PDF was moved to the Trash. "Review again" requires it: to continue, recover it from Trash in My Workspace on the home page, or upload the same PDF again with "Choose PDFs"." "Start remediation", refused for a PDF moved to the Trash, says the same, ending "then try again". A PDF uploaded again is found by its content (sha256), under any file name. The samples folder is never offered.

**A move is refused,** and nothing moves, while anything affected is processing, waiting to start or for a new estimate, has a review page open, or sits between "Finish review" and its apply. A PDF is also refused while any job's command names it. When the app is stopped, the dialog says "The app is not running, so nothing can be moved."

### Recovering from the Trash

**Trash (N)**, at the end of My Workspace's filter row, lists what the app moved to the Trash, of the kind the switch shows (Single Runs: runs and uploaded PDFs; Batches: batches and PDFs taken from a batch), newest first, 25 at a time (**Show more from the Trash**). Above the list it says: "The app never deletes anything. What it moves stays in the computer's Trash, and can be recovered, until that Trash is emptied." Each row says:
- what it is: the run's name with its PDF and "Source PDF: <file name>", the batch's name and how many PDFs it held, the PDFs taken from a batch (three named, then "and N more"), or the uploaded PDF's name and file (several moved together: "2 Uploaded PDFs", named the same way)
- where it came from: "Single Runs", "Batches", "The Batch "<name>"" or "The Upload List"
- when it was moved
- **Recover**, or why it can't be recovered

**Recover** asks nothing first, because nothing is lost. It moves the item back where it was, under its old name, and restores what the move changed in the app:
- a run or batch: its name as the pages showed it, and its row in My Workspace
- PDFs taken from a batch: their folders and their files in the batch folder, their lines in the batch's list of PDFs, its record and its OCR languages (each in its old place), and the batch's spend, which counts their folders again instead of the "moved to the Trash" line; summary.md and summary.html are written again
- a batch saved with nothing started: its PDFs, which the move sent back to the upload list, come out of the list into the batch again, each under its own file name
- an uploaded PDF: back in the upload list with its note, so its runs can "Review again" again

Then the home page says "Recovered: <name>." (several PDFs, here or on the batch page after its **Undo**: "Recovered: A, B and C."), and the item leaves the Trash view.

**All or nothing.** Every PDF of a move comes back, or none does: when one can't, the ones already moved go back into the Trash as they were.

**When it can't be recovered,** the row says why instead of offering **Recover**, and nothing changes. **Recover** or **Undo** refused at the last moment opens a dialog with the same words. The reasons:
- "Emptied from the Trash, or taken out of it: it can't be recovered." (it stays listed, so the Trash view still says what happened to it)
- "Emptied from the Trash: another item has its name there now, so it can't be recovered."
- a run, a batch or a PDF of the same name is in its old place now; for an uploaded PDF, another file has its old file name
- "The same PDF is in the upload list already, as "<name>", so this copy stays in the Trash."
- "The file in the Trash has changed since it was moved, so it can't be recovered." (checked when **Recover** is selected)
- a job of the app uses its old name, or its batch is busy (a batch's summary waiting to be written doesn't count)
- PDFs whose batch is in the Trash too: recover the batch first
- a batch saved with nothing started, one of whose PDFs is no longer in the upload list: recover that PDF, or upload it again, first
- PDFs taken from a batch before the app could recover them: whoever looks after the app can put them back by hand

Where the items go, and how whoever looks after the app can put one back by hand: [Setup, settings and security](app-setup.md#move-to-trash).

## Clearing a shipped PDF

After a PDF has shipped and its record ZIP was downloaded, its run page may offer **Clear this PDF's files** to free space. It is optional, never suggested: see [Accessibility evaluation and release](shipping.md#clearing-a-shipped-pdf). It keeps the run's own original PDF (`source/`): a cleared run still holds the full PDF it was made from.

## For developers

### How Active Work stays current

To keep the home page light as the jobs add up (#93), it asks the app only about jobs whose status can still change (waiting, running, waiting for a new estimate, or stopped without finishing while it may still be running) and about the ones it last saw (`/api/jobs?active=1&seen=…`): every 2 seconds while a job runs, else every 5.

Its first answer comes with the page, as a JSON data block (`hm-first`): what that request would return for a page that has seen no job. So the list is drawn on first load with no "Loading…"; later answers are asked for as before.

### Where the app keeps names and the home list

- Display names of runs and batches: `runs/.app/run-names.json`.
- PDF names: `runs/.app/book-names.json`, by sha256, with each earlier name kept.
- The home list's cache: `runs/.app/home-index.json`, by each run's path, the times its records changed and the version of the pipeline that worked the row out. Only the rows whose records changed are read again; after an update of the pipeline every row is worked out again once, when the app starts (#227).

The list is brought up to date by one pass over the runs at a time (#227). A page asked for while a pass is running waits for it, then makes its own quick pass, so what changed meanwhile is on the page; rows from before an update are never shown. A pass that fails holds nothing up: the page works the rows out itself.

After an update, up to four processes work out the rows while the app checks its setup (`webapp/ahead.py`, for 300 rows or more). They write nothing, and the first pass checks each of their rows against the run's files before using it, so a row they didn't finish is worked out as usual. On 2,060 runs, the time from the start command to the first home page went from about 17 s to 3.4 s after an update, and from 1.4 s to 1.3 s otherwise.

A finished run's status in the list is worked out from its record and `release/`, without hashing any PDF; the run page does the full check. Names are applied when the list is read, so a rename keeps the cache. The app refreshes the list in the background whenever a job ends and after a move to the Trash, so a click on **Home page** is served from a ready list.

Before names were applied at read time, a rename threw the whole cache away. On 750 runs and 227 batches, the next home page then took 3.0 s to rebuild, against 0.03 s warm; now it takes 0.05 s after a rename.

The "⋯" menus are menu buttons (`aria-haspopup="menu"`, `aria-expanded`). Buttons keep the keyboard's focus ring with `:focus-visible`. The list's view is kept in the address with `history.replaceState`. The side list's choice is kept in a cookie and local storage, and the page layout is one CSS block in panel.css. Colors come from review/palette.css.

### Test mode

For the app's tests only, three keys are accepted only from `--config`, never from a settings file:
- `test_reply_dir`: "Start remediation" runs `REPLY=<dir>/<short name>.txt INTAKE_REUSE=1` instead of a paid request. A missing reply is refused, never sent instead.
- `test_batch_from`: a batch's "Start remediation" runs `FROM=<label>`, each PDF's saved reply found under `runs/batches/<label>/<short name>/` or `runs/<short name>/<label>/`.
- `trash_dir`: where **Move to Trash** moves things, instead of `~/.Trash`.

Every page then says "Test: saved replies, no AI request". Estimates still ask OpenRouter for prices and credit (free). A batch in test mode skips batch_api.sh's own estimate step and its cap (FROM= does), so only a real batch shows the cap working.

**Saved replies are found by the PDF's file name, not its content.** The short name comes from the file name's stem (`ilokano.pdf` → `ilokano`), so a test PDF must be added through **Upload a PDF** under its original file name. An upload renamed to `ilokano-2.pdf` would look for `ilokano-2.txt`.

A `--config` may also name its own `runs`, `uploads` and `jobs` folders: every job then writes into that runs folder (the app passes `RUNS_DIR`).
