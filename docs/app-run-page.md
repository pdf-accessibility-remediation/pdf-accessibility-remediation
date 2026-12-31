---
title: The run page
parent: The app (browser)
grand_parent: Review and ship
nav_order: 4
---

# The run page

The run page shows one run's dashboard with the buttons that review it again, apply a session and bring back a PDF edited by hand. This page explains those buttons, how the page behaves while a review is open, and how the pages work with a keyboard and a screen reader. Internals are at the end, under [For developers](#for-developers).

## The run page

`http://127.0.0.1:8760/run/<run>/` is the run's `review.html` with a **Run Actions** panel at the top. The panel is added when the app serves the page; the file on disk is not changed. Opened as a file, `review.html` is the same report as before.

**The look:** every section is a card with a thin outline and rounded corners, 20 px apart (12 px on a phone). In light
mode a card's title has a thin line under it; in dark mode it has a gray title bar. The main button of a
part is filled in blue, and the others are outlined. Links are blue too. The other colors are kept for meaning:
green for done, amber for what waits on a person, red for what failed. The page follows the computer's light or dark
setting, or the choice made on the Settings page ([Dark mode](home-settings.md#dark-mode)). Buttons, links and fields show a 3 px blue outline when the keyboard reaches them. The page before a run has a
result (waiting, running, stopped) looks the same.

**The header** (#223 (Report page: make the page cleaner and easier to read)) sits directly on the page's background, with no bar behind it, and scrolls
away with the page: the **Home page** button (a house; its
name is spoken and shown on hover), the PDF's display name, and under them its facts, each with a small label: **Source
PDF**, **Run Name**, **Pages**, **Run Date**, **AI Model** and **AI Cost** (the cost only: the estimate is under
"Record" → "Run Record", beside the cost). The facts follow the run while the page is open: **AI Cost** rises as requests
end, with no reload. A PDF in a batch has the house on its title row too, and "Assigned to the
batch …" under the facts, with **Show the PDF list (N)** (or **Hide the PDF list**) beside it: a button with three lines
on it, its name spoken and shown on hover. A long book's note is there too.

**The top row:** **Run Actions** and the **Accessibility Evaluation** box side by side, above "Ready to Ship?". Under
900 px wide they stack, **Run Actions** first. A page with no "Ready to Ship?" card has the evaluation box at the end of
**Run Actions**. The evaluation box's warning (for example, a finished session not yet applied) has an **×** button
named "Dismiss this message": it hides the warning for this visit and moves focus to **Complete evaluation**; the
warning comes back when the page is loaded again.

**The evaluation box** (11, Patrick) holds, in this order:
- its own message line, under the heading, with the same look, **×** and focus as **Run Actions**' (the **×** moves
  focus to the box's heading). "Mark as shipped" sends its messages here ("Marked as shipped: Shipment 2.");
- **Complete evaluation**, always the filled (main) button. It says **View or update evaluation** once both parts are recorded for this version;
- **Available Downloads**;
- **Mark as shipped** and "Records that this version was reviewed and shipped.", or the line saying why it isn't
  offered ("This version was shipped on …").

The results, who recorded them and the shipments are only in the scorecard in the report below
([In the report](evaluation.md#in-the-report)), so the page never shows them twice.

A report made before the scorecard, which the app cannot draw with the current code, has no scorecard. Its page leaves out
that report's own "Accessibility Evaluation" section, and the box shows the results instead: one line per part ("PAC
2026: Completed by Kim on November 1, 2026") with **View full results** beside it, and the shipments.
`review.html` on disk and in the record ZIP keep the section.

**The report follows the box.** When results are recorded in another tab, or the version is marked as shipped, the box
changes at its next check (within about 5 seconds), and so do "Ready to Ship?", "To-Do" and the scorecard, with no reload. Only
those three are exchanged: filters, open sections and your place on the page stay. A newer version of the PDF is never
brought in this way; **Show the new result** loads it.

**"To-Do" in the app:** each step of the report's "To-Do" names the button the page shows for it ("Select "Apply
Session 2" under "Run Actions"."). A step whose button isn't shown at that moment (a job running, a lock, a cleared run)
keeps the report file's own sentence. "Apply Session N" is named only under that label, never as "Try again".
The "Work Order Approval" step has the button itself (**Review again from Session 1**, **Continue review** or **Apply
Session 2**), which does the same as the one under "Run Actions".

**On paper,** the run page prints the report without "Run Actions", the evaluation box, the filters and their buttons.

**"Deferred" filters:** above the findings table are a source filter ("Show"), a "Search Deferred" box, and a row of category buttons ("All (N)" plus the ten categories, with "(0)" when empty, and "Other (N)" only when findings land there). All three filters work together (ANDed); repeating executor findings fold into one row with a "Show the N" fold that opens automatically when a search matches only inside the hidden lines.

The panel shows, in this order (#203):
- **Messages,** right under the "Run Actions" heading, so an answer to a button appears in the same place every time.
- **The current result:** "Current Result: Session N". "Ready to ship?" is not repeated in the panel: the report's own card, right below, says it.
- **The run's jobs** (see [The run's jobs](#the-runs-jobs)).
- **Review:** the review buttons (below).
- **Edited Copies:** **Bring back an edited PDF** and the copies made from this run (see [Bring back an edited PDF](#bring-back-an-edited-pdf)).
- **Session History,** newest first (see [Session History](#session-history)).
- **Space Used:** **Clean up space** and **Clear this PDF's files**, when they apply (see [Downloads, shipping and clearing](shipping.md#clean-up-space)).

A group with nothing to offer is left out. A PDF in a batch links to the batch's page (`/batch/<label>/`). Only the next step stands out as the main button: **Continue review** while a session is open, otherwise **Complete evaluation** in the evaluation box (11, Patrick: always filled there; **Mark as shipped** is a plain button under the downloads). The whole flow, from upload to release, is in [The app](app.md#the-flow-step-by-step).

**The report page is always the current one** (#223): the run page, and a previous result's page, are built by the app from that run's own `record.json` and `review.md` with the current code, not read from the `review.html` stored in the run. So an older run shows the page as it is now (its "Safety Checks" may then read "Not Checked": it was made before that check compared the result with its input). Nothing is written into the run folder: the built page is kept in the app's own folder (`runs/.app/pages/`) and built again only when the record, `review.md`, the stored `review.html`, the evaluation's or the review sessions' files, or the report code change. It takes the run's record lock when the run already has one, as the other rebuilds do; when the run is busy, or when the current code can't draw it (a record without `sections`, from before that format), the stored `review.html` is shown, with a note in the app's log (`runs/.app/server.log`), never an error on the page. A run with neither (no `review.html`, and a record the current code can't draw) gets a page with the panel, the `review.md` link, and a line saying it has no dashboard.

### The review buttons

| Button | Runs (from `pipeline/`) |
|---|---|
| **Review again from Session N** (the latest finished session; **Continue review** when a session is open) | `review_workorder.py <run> --reopen` |
| **Start over from the AI's decisions** | `… --reopen --from ai` |
| **Review again from Session N** (in **Session History**) | `… --reopen --from N` |
| **Apply Session N** (only while the newest session is finished and not applied) | `… --apply` |

- **Starting over or going back with a session open** asks first. The dialog names the open session, and says its choices stay in Session History. OK adds `--discard-open`: the open session is marked abandoned, never deleted.
- **"Review again from Session N" starts a new session** preloaded with session N's choices. Nothing is rolled back: the current result changes only when that new session is finished and applied, and every previous result stays in `reviews/versions/`.
- **A run never pinned** is first checked again, free (`--pin`), as a job of its own: "Processing: Getting the Run Ready to Review Again". The review follows when it succeeds.
- **Buttons that would be refused are not shown** (#203). When the original PDF was moved to the Trash and the review needs it, the panel says so and shows no **Review again** or **Start over** until it is recovered. The same holds when the run can no longer be reviewed and **New run from the saved reply** is offered instead. A PDF whose files were cleared, or are being cleared, shows no review buttons at all.
- **The run's original PDF.** When the command needs it (a tagged PDF never pinned, or a basis whose path no longer holds the file), the app finds it by its sha256 in `samples/` (read only) and passes `--pdf`. If no copy is there, the click is refused, naming the file and its sha256.

**Discard Session N** (next to **Continue review**, while a session is open) asks first: "Discard Session N?" / "Its choices are kept in "Session History" as abandoned; the current result (session M) doesn't change." It runs `review_workorder.py <run> --discard-open`, which marks the session abandoned (nothing is deleted), and the panel goes back to **Review again from Session M**. It is refused while the session's review page is open (select **Stop reviewing** first) or past Finish.

### AI Suggestions Missing

A run can stop for its review with some AI suggestions missing (#151): a page reading or a language request that did not finish, a step left out because it could cost more than its limit, or a refusal for the credit left. Its review can't start yet, and the run page shows "AI Suggestions Missing" with one part per missing step ("Language Suggestions Not Finished", "Page Readings Not Made", …), in plain words, with the tool's own words only under "Details". The home and batch pages label such a run "AI Suggestions Missing".

- **"Ask the AI again"** sends only what did not finish, after a Spend check against the cost shown on the card ("This uses AI credit: Expected Cost: … · Max Estimated Cost: …"). It runs as a job and stops for review again.
  - Unfinished page readings go first; the language suggestions are then estimated again, since the readings change some of the words, and sent by a second "Ask the AI again".
  - It isn't offered for a step left out for its cost, or in test mode. For a PDF of a batch, the cost must also fit what is left of the batch's limit.
  - When the retry would hold word forms back (the room left in the PDF's limit is smaller now, every request is sent again, or prices rose), the card says so with the same sentence and advice as the cost line of a new run, before anything is spent.
  - When every language request is sent again although some had finished, the card says why: the instructions for language suggestions have changed, or the words to ask about, or the text around them, have changed. Another AI model is no reason: finished requests are kept, whichever model answered them.
  - A language suggestion from an earlier try stays until a new one arrives for the same word form. The card then says how many do ("150 word forms keep the suggestion from an earlier try."); they still count as missing, and are sent again.
  - A finished page reading isn't sent again, also when the instructions for reading pages have changed since. Only a page whose image changed is read again.
  - When the language step found more word forms after the work order than its estimate showed, so that more would be held back than the cost line said, the run sends none of them and holds with "Language Suggestions Not Finished: More word forms were found after the estimate."; "Ask the AI again" then shows the new estimate and its warning (see [Languages](languages.md)).
- **"Get a new estimate"** works the cost out again, free (prices and credit may have moved since the stop), under the limits in Settings as they are now. A step left out for its cost stays left out for this run: a limit raised in Settings applies to new runs, and this run offers only "Review without the missing suggestions" for it.
  - Finished page readings are kept, whichever AI model made them, and the missing pages go to the model of the last finished one. The app sends only to Claude: when that model is another one, the missing pages go to the default model.
  - For the language suggestions it counts only the requests that did not finish, and goes on with the AI model of the last one that did, a retry made from the terminal included. The app sends only to Claude: when that model is another one, the finished requests are kept, and the estimate for the rest is for the default model.
- **"Review without the missing suggestions"** asks for a name and lets the review start without them. The name, the date and what was missing are kept with every later review session and listed in review.md.

See [Missing AI suggestions](review-step.md#missing-ai-suggestions) for the same in the terminal.

### Review OCR text

**Review OCR text** appears only when the PDF's OCR text needs approval: OCR text added by intake, or a flagged existing OCR layer. Beside the button is the current verdict alone: "OCR Text: Approved", "OCR Text: Not Approved", "OCR Text: Sent to a Language Reader" or "OCR Text: Not Reviewed". An approval that doesn't cover all the text in the PDF shows as "Not Reviewed" too.

It runs `review_ocr.py <run> --serve`: the OCR-only review page, with each page's image and text, intake's findings and the verdict form (see [The OCR text](review-ocr.md#the-ocr-text)). It needs no session, so it works on runs that cannot be reviewed again. While it is open, the job card has **Open the OCR text review page** and **Close without a verdict**.

Beside the button, the latest verdict is named ("OCR Text: Approved"). When a person chose an AI reading of a whole page that the PDF doesn't hold, the line adds "A chosen AI reading is not in this PDF: see "To-Do"."; when the PDF holds text that was changed after the approval, or an AI reading no one confirmed, it reads "OCR Text: Not Reviewed. This PDF holds text that the approval does not cover: see "To-Do"." "To-Do" names the pages and what to do ([A chosen reading is held to](review-ocr.md#the-verdict)).

**See the replaced OCR words** appears beside it when OCR words were replaced after the approval was given: the approval came before the AI's readings were attached, and the words they replaced weren't shown then, or the list turned out different. The approval's own line in "Ready to Ship?" says how many. The button opens the same page at its list of those words, and the job card has the same link while a review page is open. The approval stands. A new verdict takes the button and the sentence away.

**Finish OCR review** on that page records the verdict, closes it, and comes back to the run page with the updated report already shown: focus on the result's heading, and the verdict announced. The outcome line says what was recorded: "closed (19:37); OCR verdict recorded: not approved (Lee, 19:36)".

The work-order review page has the same section, where **Record verdict** records it and the page stays open. A verdict recorded on either page changes the run's report at once. A run page left open then says **OCR Verdict Recorded** with **Show the updated report**; it never reloads by itself.

### Bring back an edited PDF

**Bring back an edited PDF**, under Edited Copies, brings back a copy of the result that a person changed in Acrobat, as a new run that stops for review (see [Editing the PDF by hand](hand-edits.md)):

1. Download the current version with **Download the remediated PDF**. Each such download is logged as an export of the run (with no name: the app has no logins).
2. Edit it in Acrobat with text recognition off (Edit, then Edit settings, uncheck **Recognize scanned text**).
3. Select **Bring back an edited PDF**, choose the edited file (**Edited PDF**), and fill in **Edited By** and **What You Changed**. Under **Made From**, keep **The remediated PDF** for a copy of the result, or choose **The original PDF** for an edit of the original. **Bring back** uploads the file, showing "Uploading… N%". Cancel or Escape stops the upload.

An edit of the original is checked against the file the run was made from, which the app finds itself; if it can't, it says so before anything runs. The earlier decisions are carried onto it by what they are about (see [Starting from the original](hand-edits.md#starting-from-the-original)).

The new run is made beside this one, with no AI call ($0), and this run is not changed. The job's card then has **Open the edited run**, where the new run waits for **Open the review page** like any run stopped for review. **Finish review** applies it at once.

It is refused, with the reason in the dialog, when:
- the file is not a PDF, or is larger than `upload_max_mb`
- this PDF's working files were cleared (**Clear this PDF's files**): there is no result to compare it with (the button is not shown then, nor while a job runs or a review page is open)
- it is the same file as the result
- the run's own PDF was changed after the run made it, or is missing (the button is not shown in either case, #203)
- a name or note is missing, or longer than one line of 200 characters

When most pages don't match this book, the dialog asks before it continues (see [A PDF that is not a copy of this book](hand-edits.md#a-pdf-that-is-not-a-copy-of-this-book)).

The full pipeline with a new AI call is not offered here, because a job cannot answer the cost question. Use `handedit.py import … --to pipeline` in a terminal.

**Edited Copies** lists the runs made from edited copies of this one: which PDF the edit was made from (the result or the original), who, when, the note, and its state:
- **finished** or **waiting for its review**, with **Open**
- **being prepared:** its job is running
- **not started:** brought back but never run (`handedit.py import --no-run`, or a job that failed or was stopped), with **Start this copy**, which runs the same import again. A copy brought back for the full pipeline says to start it in a terminal, because it is a paid call.
- **removed**

A run made from an edited copy says which run it came from, with **Open run <label>**. When the edit changed the alt text of a figure whose image stayed the same, the page lists each one before and after (see [Alt text that changed](hand-edits.md#alt-text-that-changed)).

### Draft with the AI

An edited copy that waits for its review can ask the AI, before the review starts, for a first draft of the alt text and an opinion on the changed text, reading order and tables (see [Asking the AI to check the edit](hand-edits.md#asking-the-ai-to-check-the-edit)). **Draft with the AI** on its run page works in two steps:

1. **Get an estimate** is free. It shows the **Max Estimated Cost**, usually a few cents, and how many figures, changed pages, reading-order pages and tables would be sent.
2. **Draft with the AI** sends the one request, with the cost shown on the button. It is refused when the estimate changed since it was shown, or when it is over the limits or the credit.

**Draft with the AI** comes before **Open the review page** on the page, since it is meant to be asked first, but it is optional: **Open the review page** stays the main button, and the AI buttons are plain. Their job cards read "Processing: Draft with the AI" and "Processing: Ask the AI for More".

The drafts appear on the review page's cards as suggestions. Nothing is applied without the review. Once the check has run, the card shows what it did and what it cost.

After a finished check the card also offers **Ask the AI for More**: a choice of **Nothing**, **Alt Text** or **Alt Text and Long Description** with a hint for each figure, and **Read Again** for each changed page. It has the same two steps, **Get an estimate** and **Ask the AI**, and the second button shows only while your choices match the estimate; a line under the buttons says what to do when it is hidden (see [Asking the AI for more](hand-edits.md#asking-the-ai-for-more)).

The dashboard has its own notes for these links, for a reader who opens `review.html` as a file. The run page hides them, because the panel already shows the same list with its buttons (see [Editing the PDF by hand](hand-edits.md#seeing-the-link-in-reviewhtml-and-summaryhtml)).

### While a review page is open

The job says "Session open", with no spinner: it waits on a person, not the machine. **Open the review page** and **Stop reviewing (the session stays open)** replace the buttons. This holds after the app restarts, and after the review tab was closed without Finish: the review page is still running until Stop.

Stop is the terminal's Ctrl+C. Afterwards the panel says "The review page is closed. Session N stays open. Select "Continue review" to pick up where you left off." It is refused once Finish has been accepted, because the review is then being recorded and applied.

On a run's first review (before its first apply), the button is **Stop reviewing (your choices are saved)**. Afterwards the panel says "The review page is closed. Your choices so far are saved: select "Open the review page" to pick up where you left off."

On the review page, **Build a draft PDF** makes a PDF of the choices so far, to check in Acrobat or with a screen reader without finishing. The run page doesn't list it, and it is removed when the review page closes (see [Checking a draft PDF while you review](review-finish.md#checking-a-draft-pdf-while-you-review)).

### The run's jobs

The jobs have no heading of their own:

- **Cards** for jobs that are running or waiting, and for failed or interrupted jobs that no later job of the run has succeeded after.
  - A card's heading is the action in Title Case ("Review again from Session 4"). A job that processes the PDF reads "Processing: …" ("Processing: Cost Estimate", "Processing: AI Request", "Processing: Applying the Reviewed Decisions", "Processing: Draft with the AI", "Processing: Batch"). A card has no heading of its own when it would only repeat the section heading right above it ("Applying the Reviewed Decisions"): the section heading names the card, and focus goes to the status line.
  - Its status line says what came of it, in sentence case ("Done: Session 5 applied (Kim, 21:04)").
  - While a job runs, one line under its steps says "You can leave this page while processing continues in the background."
- **Every other job,** the last finished one included, folded under **Previous Jobs (N)**, one line each in sentence case and in the action's own words: "Review again from Session 4 → Session 5 applied (Kim, 21:04)", "Get the estimate → Ready (1:19 AM)", "AI Remediation → Ready for review (1:24 AM)". Nothing drops off.
- **Decisions an apply could not carry out** are said in **Run Actions** after the apply, until the page shows the report that lists them.

A session is "Session N" and the OCR button "Review OCR text" in every job line, also for jobs recorded before that rule (the line is formatted when shown): "Review OCR text → closed (10:24); no verdict recorded".

**A running job** says its step in words, with a small spinner: "Running: checking the result (2 of 3)". Its list of steps shows the finished ones with their times ("Applying the decisions: done, 15.0s"), and the current one by name only. The spinner is decorative: screen readers skip it, and it stands still when the system asks for reduced motion.

**A failed or interrupted job** says why in plain words. One line says where the job's full output is saved, for whoever looks after the app. The page shows no log lines and no commands.

### Session History

Session History lists every session, newest first: its name under its number, who, when, where it started ("Session 1", or the AI's decisions), changes from the AI, and what changed in that session. Each has an **Open** button to its previous result (a screen reader names it "Open the previous result (Session N)"), and a **Notes** button that opens its notes in a pop-up box (one box per session, several at once). An open session shows its name and notes as last saved. See [Session names and notes](review-page.md#session-names-and-notes).

### Review is always on in the app

Every run the app starts, single or in a batch, stops after the AI's decisions for review. That covers "Start remediation", "Try again", "New run from the saved reply" and batches, whatever an older job file says. From a terminal, `REVIEW=1` stays optional.

**The OCR language** is asked only when it matters ([The home page](home-runs.md#language-of-the-scanned-pages)). At intake's stop for Chinese, Japanese or Korean text the existing OCR text lacks, both answers need "Your Name" and a confirm, and each says under the list what it does (which pages are read again: only those listed, or the whole PDF, the page readings that follow, the approval). Scans in the Latin script, or with no text to read, are OCR'd as English, as before. That includes a Hawaiian, Ilokano or Bikol scan; lost ʻokina or kahakō are caught at "OCR Text Approval", and the catalogue language (part 2 of #37) is the later fix.

**Before the first review.** A run stopped before its first review gets a page with **Open the review page** ("Ready to Review"); `python3 app.py <run>` opens it too. Until the first apply, only that page, its state and those buttons answer for the run: no evaluation, downloads or files. See [Review step](review-page.md#steps).

**When the run was interrupted before its review page was prepared,** **Open the review page** prepares it first: the same local step as the run's own, with no AI request and no cost. The job's card says "Preparing the review page. This usually takes less than a minute." If that fails, the card says why, and the button is there again. While a job of the run may still be working, the button says so and starts nothing.

**"Finish review" applies at once.** When the review page closes with its review written, the app starts the apply once, in the run's own folder, with the original PDF looked up at that moment. The run page shows "Applying the reviewed decisions", or "Queued", with its place in line, while other runs hold the places. For a PDF in a batch, the apply writes the batch's summary again after it.

There is no **Apply** button. When the apply can't start (the original PDF is gone, for example) or fails, the page says why, with **Try again**. While a Try again is waiting or running, the page shows it applying; if it fails too, the page shows its own reason (the page follows the newest apply). A review finished before this change, never applied, still offers **Apply the reviewed decisions**.

**"Try again" after a failed apply is offered only for the newest session.** A session whose apply failed stays finished, and the panel offers **Apply Session N** for it. If a later session is then reviewed and applied, the earlier one is never offered again: applying it would replace the newer result with older decisions.

### The flow

**Review again** → the review page opens by itself → **Finish review** → the run page, showing apply, verify and report with their times → when they end, "New result ready" and a **Show the new result** button, which loads it. A finished run's page never reloads by itself; only a run's first result loads by itself (see [Where focus goes](#where-focus-goes)).

The app starts the apply right after **Finish review**, so the page doesn't say that the session is waiting to be applied. That warning, in **Run Actions** and in the evaluation box, is for a session that stays finished and not applied (its apply failed or was stopped). While an apply runs, the evaluation box says "A new version is being made. Record results once it is ready."

The review page also has **Back to the run page**, which leaves the review open. It checks each choice as it is saved, and refuses **Finish review** while one needs fixing (see [Checks as you go](review-page.md#checks-as-you-go)). So a choice the check doesn't accept is fixed on the review page, not dropped at apply.

**The same from a terminal** (not shown on the page), from `pipeline/`: `python3 review_workorder.py <run folder> --reopen [--from N|ai]`, `--sessions`, `--apply` (see [Reviewing again](review-again.md)).

### Every page has a way back

The browser's Back button is never the only way back:
- `/run/<run>/review.html` (which the "replaced by" note in a previous result's file links to) goes to the run page.
- **A previous result** (`reviews/versions/<id>/review.html`) shows a bar: "You're viewing a previous result (session N)", with **Back to the current result**, **Review again from This Session** (for the result applied without review, **Start over from the AI's decisions**) and **Home page**, in that order. The button starts the review and goes to the run page, which follows it. While a job for the run is running or waiting, a sentence saying so takes the button's place. The file's own "replaced by" note is hidden in the app (the bar says it); it stays in the file.
- **review.md** opens inside a page with **Home page** and **Back to the run page**, and links under its title: **The plain file** and, for a previous result, its dashboard.
- On the Accessibility Evaluation page, the review page, the OCR text review page and review.md's page, **Home page** is at the title's left, with **Back to the run page** right below it.
- **Home page** is the same house button everywhere the app shows it (#223): 34 px, its name "Home page" spoken and shown on hover.
- **Back to the run page** is a button of the same size with a page on it, its name spoken and shown on hover, on those same pages. The "Download Not Available" page shows it in words.
- **A PDF** opens in the browser's own viewer; its tab or Back button returns.

### Wording on the pages

**Plain words.** The pages name no folders, files or command-line options. The one command a person may need is starting the app again: when the app is not running, the page says to open a terminal in the project's pipeline folder and type `python3 app.py`.

One exception to "no file names": wherever a PDF is named, "Source PDF: <file name>" follows its display name ([The home page](home-workspace.md#the-home-page)).

**Capitalization** on the panel, the review page and `review.html` (not `review.md`):
- Headings, card and dialog titles, fold toggles and table column headers are in Title Case ("Review of the AI's Decisions", "Current Result: Session 5", **Previous Jobs**). Buttons, links and ticks are written like a sentence, and names in them keep their capitals ("Finish review", "Move to Trash").
- Articles, conjunctions and short prepositions (a, an, the, and, or, of, to, in, on, for, by, from, with) stay lowercase unless first or last.
- Words in parentheses are left as written, so a qualifier stays lowercase ("Pages (optional)", "veraPDF (WCAG rules)"), and a session there is named "Session N" ("Continue review (Session 4, open)", "Stop reviewing (the session stays open)").
- Messages, explanations, status lines and list items are in sentence case.

**Messages that name a button, view or section** put the name in quotes, as it appears on screen: 'press "Continue review" to carry on'.

## Accessibility of the panel

The panel follows WCAG 2.1 AA, the project's standard:

- **Keyboard:** every action is a real button or link, works by keyboard, and shows a visible focus.
- **Status:** always said in words, never by color alone. A failed job's card says "Failed".
- **Messages** (for example "Session 9 is discarded: …" or "The review page is closed. …") have a **×** button named "Dismiss message"; the × itself is hidden from screen readers. Dismissing moves focus to the **Run Actions** heading. A message that something went well also goes at your next action on the page (a button, a link, a field), never on a timer. An error stays until its × or until the action is tried again, and a message with **Undo** stays while it can be used. A message has a neutral outline; an error has a red one, and the same button.
- **Announcements:** one polite live region, and only for a step change, a job's start, "the review page is ready", and a job's end. It never reads out log lines.
- **Status words:** a review closed with **Stop reviewing** ends as "Done: Session N left open", with the time.
- **The panel's place:** it comes after the report's own heading and before its content, so the page's h1 comes first.

### In-page links and focus outlines

In-page links move focus, so a screen reader's cursor follows. A run page has two skip links (#203): "Skip to Run Actions" focuses the panel's heading, and "Skip to the content" focuses the page's `<main>`, the report. The panel sits before `<main>`, so the second alone would pass every button. The report's Details links, its page map, and the review page's side list focus their target.

Headings, sections and messages focused this way show no outline: a heading or message the page moves focus to never does. The row a Details link lands on in the report keeps a thin outline (2 px, blue), so a sighted reader sees where it landed. Tab focus on buttons, links and fields always shows an outline. The page map is unchanged.

### Where focus goes

Focus moves only after your own action:
- after a click: to the new job's heading, or to the refusal message
- after an upload: to the first new PDF's name box, or to the message when a file failed
- a pop-up (New Run, New Batch) takes focus into it, and gives it back to its opener when it closes
- after a "⋯" menu's dialog or name box closes: back to that "⋯"
- after Finish: to the apply's heading on the run page
- after **Show the new result**: to "Current Result"

When a job ends in the background, it is announced ("New result ready" when an apply has made one), and focus stays where it is.

One exception: when a run started with **Start remediation** stops for review, focus moves to **Open the review page**, but only when it is still where the page put it after the click, and no key or click has happened since ([The home page](home-runs.md#a-single-run)).

**Going on by itself:** only two things do.
- **The review page** after your own **Review again**, and only within 30 seconds of the click while you have not pressed a key or clicked since. Otherwise it says the page is ready and shows **Open the review page**.
- **A run's first result,** when the page was following the run and shows only its progress. It never loads while a dialog or notes box is open, text is selected, or you are in a field or have changed one: the page then shows **Show the result**. Focus goes to the result's heading.

A new version of a finished run never replaces the page you are reading: **Show the new result** loads it.

The panel checks the run every second while a job runs or a review is open (every 5 s otherwise), and is redrawn only when what it shows changed. So a review page saving its draft never replaces the buttons under the mouse, or a text selection.

**Its first answer comes with the page** (#93): a JSON data block (`pp-first`: what `/api/run/<run>` and `/api/setup` return), so **Run Actions** and the evaluation strip are drawn on first load with no "Loading…", and the page is drawn in one step ([Page changes in one step](#page-changes-in-one-step)). The page and its panel read the names files and the job files once together, and so does each later `/api/run/<run>` answer.

## Page changes in one step

When you click to another page, the page you are on stays on screen, unchanged, while the app answers; then the new page replaces it complete, in one step (#93). There is no fade, no blank or white frame, no part of the page drawn after the rest, and no "Loading…" during a page change. This holds for every page the app serves (home, run, batch, evaluation, a previous result, review.md, the batch dashboard), the review page, the links between them, a saved batch's address (its pop-up opens with the page, filled), and the browser's back and forward.

How:

- **Every part of a first view is drawn while the page is read.** The scripts that draw (`panel.js`, `batch.js`, `shared.js`, `home.js`, `manual.js`) are plain scripts in the page's head, so they are read before anything of the page can be shown, and they only define.
  - The page then calls each one right after the elements it fills: **Run Actions** after its place, the evaluation box after it in the top row, a previous result's bar, the batch side list (open or closed, at its scroll place), **This Batch**, **Active Work**, the line after an upload, and the evaluation page's parts (the one shown first is chosen there, so the page never changes part after it appears).
  - Each draws from the page's own first answer (a JSON data block), never from a request made after the page shows. These calls are the only inline scripts the app adds; the page's content policy allows exactly them, by their hashes, beside a report's own script.
- **The app's own files are kept by the browser.** Each page names them with their version (`?v=`, the file's hash), and a file asked for by its version is kept, so these scripts never wait on the network after the first page. Pages and the app's answers are never kept (`no-store`).
- **No frame is white.** html and body have the app's background, and every page names its color schemes in its head, so a browser that draws the page's canvas before its stylesheets uses the dark one in dark mode.
- **The review page** (its own server) reads its whole script, with its data, in its head, and draws itself from a call at the end of the page.
  - The line beside **Finish review** (the check of your saved choices), the draft line and the first OCR pages' text come with the page (the text and the images' sizes are worked out as the review page's server starts, so opening the page doesn't wait for them).
  - The page images are the one exception: each is shown when the browser has it (the first time a page image is asked for, it is rendered from the PDF), in a box already the image's size, so nothing moves.
- **Back and forward:** the browser may show the page you left from its own memory (the back/forward cache), as it was; the page then brings itself up to date at its next check, as it does while you read it. Otherwise it is asked for again, and drawn in one step like any other page.

## For developers

### Endpoints

- **`/run/<run>/download?what=pdf|record&v=current|<version>`** gives a version's remediated PDF or record ZIP, named by its state. The version must be one of the run's own ([Accessibility evaluation and release](shipping.md#downloads)).
- **`POST /api/run/<run>/ship`** is "Mark as shipped" (`{by, note, shown_sha256}`; refused unless the gate is open), through `review/manual.py` `ship()`. Nothing in `release/shipped/` is served; the accessibility statement was dropped (see [Accessibility evaluation and release](evaluation.md#the-accessibility-statement-dropped)).
- **`POST /api/run/<run>/withdraw`** is **Withdraw this shipment** (`{n, by, reason}`; refused without a name and a reason), through `review/manual.py` `withdraw()`.
- **`POST /api/run/<run>/remove-older-pdfs`** is "Clean up space" (`{by, chosen: [{id, sha256}]}`: the versions selected, each with the hash shown; refused when none is selected or one changed), through `review/prune.py` in the app's process.
- **`POST /api/run/<run>/upload`** takes the edited PDF's own bytes (`Content-Type: application/pdf`, `X-Pdfrem-Upload: 1` as "Upload a PDF" sends, its name percent-encoded in `X-File-Name`, at most `upload_max_mb`; it must start with `%PDF-`). It is streamed into `uploads/.edited/`, and answers `{file, sha256, size}`. An upload that stops partway leaves nothing.
- **`POST /api/run/<run>/bring-back`** is **Bring back an edited PDF** (`{file, by, note, base}`: a file name from `uploads/.edited/`'s own listing, never a path; `base` is `output` (the default) or `original`, and the app finds the original by its sha256 and passes it as `--base-pdf`; or `{resume: label}`, **Start this copy** for an edited copy never run), queued as a job. It answers 409 with the reason before anything runs. A PDF that does not look like a copy of this book, or that can't be compared with it, gets 409 with `needs: "confirm"` and the question's heading (`title`), and the same request with `confirmed: true` continues. `{file, discard: true}` removes an upload that is not brought back; it stays when a job names it, and the page asks only for a file this upload added (`new` in the upload's answer).
- **`POST /api/run/<run>/ai-estimate`** and **`POST /api/run/<run>/ai-check`** (`{fingerprint}`) are **Get an estimate** and **Draft with the AI** for an edited copy waiting for its review: a free `handedit_check.py --dry-run` job, then a `spend` job of its own through `webapp/spend.py` (`authorize_handedit_check`), bound to the estimate shown. Both answer 409 with the reason for any other run.
- **`POST /api/run/<run>/ai-ask-estimate`** (`{asks}`) and **`POST /api/run/<run>/ai-ask`** (`{fingerprint, asks}`) are **Get an estimate** and **Ask the AI** under **Ask the AI for More**, offered after a finished check ([Asking the AI for more](hand-edits.md#asking-the-ai-for-more)): a free `handedit_check.py --asks … --dry-run` job, then a `spend` job of its own, bound to the estimate and to the requests it was made for. A changed request after the estimate answers 409.
- **`/run/<run>/checks`** is the Accessibility Evaluation page ([The accessibility evaluation](evaluation.md)). `/run/<run>/checks/` (with a slash) redirects to it, so the page's return after "Record" (relative to its own address) never lands elsewhere. `GET /api/run/<run>/checks` is its data, and `POST /api/run/<run>/checks/draft` and `/checks/record` its saves (JSON from the app's own pages only, as every POST).
- **`POST /api/run/<run>/ai-retry`** is "Ask the AI again" (`{fingerprint}` of the estimate shown), queued as a paid job of kind `ai-retry` after the Spend check (`spend.authorize(kind='retry')`): `AI_RETRY=1 AUTO=1 bash run_api.sh` in the run's folder, with the settings `review_stop.json` kept and the part's limit bound to the cost shown. **`POST /api/run/<run>/ai-retry-estimate`** is "Get a new estimate" (a free job of kind `ai-retry-estimate`), and **`POST /api/run/<run>/review-without`** (`{by}`) is "Review without the missing suggestions" (`lib/aistatus.py` `set_override`). All three answer only for a run waiting for its review (#151).
- Every POST's `Content-Length` must be digits and at most 65,536 bytes, checked before reading (411 or 413 otherwise).
- `/run/<run>/ocr` goes to the run page: OCR text is approved on the review page, or on the OCR-only page (**Review OCR text**), both on the review server. An address with nothing behind it shows a "Page Not Found" page with a link to the home page (#224).
