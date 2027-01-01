---
title: The accessibility evaluation
parent: Accessibility evaluation and release
grand_parent: Review and ship
nav_order: 1
---

# The accessibility evaluation

Before a remediated PDF ships, a person evaluates it with PAC 2026 and a screen reader and records what they found. This page explains that evaluation, the Accessibility Evaluation page in the app, and how "Ready to ship?" is answered. Internals are at the end, under [For developers](#for-developers).

## The accessibility evaluation

A PDF is ready to ship only after a person has evaluated it by hand (#38). It follows the sponsor's rule that a person reviews AI output before it ships. The evaluation has two parts, recorded for each version of the PDF:

- **PAC 2026:** PAC 2026's WCAG check, plus a few checks that need eyes.
- **The Screen-Reader Test:** a person listens to the PDF with a screen reader.

It is a staff check against a checklist, not yet a task test with real screen-reader users.

**The evaluation is a report, not a gate on its results** (decided 2026-10-31). Both parts must be recorded for the version before it is Ready. A Fail never blocks: it is counted as an issue noted in the status ("Ready · 2 issues noted"). It is kept in the report and, once shipped, in the shipped folder, for a reviewer to fix later. The evaluation is a record of what a person found, not a legal certification.

Both parts are recorded on the app's **Accessibility Evaluation** page (below), or from the terminal with `manual_checks.py`. Any version can be downloaded at any time, ready or not (see [Downloads](shipping.md#downloads)). A Ready version is marked as shipped from the run page (see [Mark as shipped](shipping.md#mark-as-shipped)), which keeps a copy of it with its report.

## The Accessibility Evaluation page (in the app)

**Opening it.** The run page has a box beside **Run Actions**, at the top of the page (#223 (Report page: make the page cleaner and easier to read)), headed **Accessibility Evaluation (PAC 2026 & Screen-Reader Test)**. It has a **Complete evaluation** button, "Mark as shipped" when it is offered, and "Available Downloads". **Complete evaluation** is the run page's main button until the PDF can ship; then **Mark as shipped** is (#203). The results themselves are in the scorecard further down the page (see [In the report](#in-the-report)), so the box does not sum them up. The "Ready to Ship?" card and the report's "To-Do" say each requirement, so the box does not repeat "This version is not ready to ship".

The box also says, in plain words (a warning there can be dismissed for the visit with its **×**):
- the status as it is now, when the report's card was written before a change (a session opened after shipping, or a session finished but not applied)
- while an apply runs: "A new version is being made. Record results once it is ready." (a plain line, not a warning)
- that a version was already shipped
- when the PDF has changed since its report was made. While the PDF on disk is not the one the report describes (a Ready PDF's or a shipped one's), the app shows the card's status in red instead of green on the run page. The same goes for a PDF that is missing from the run's folder or was renamed there: the run page and Home say "Not Ready (the book's remediated PDF is missing)". review.html opened as a file keeps the green until it is next rebuilt.

When the run has no "Ready to Ship?" card, the box goes at the end of the panel.

### The page

The page (`/run/<run>/checks`) has the same heading as the box, "Accessibility Evaluation (PAC 2026 & Screen-Reader Test)". Two buttons with a picture each are at its left, one above the other: "Home page", then "Back to the run page" right below it. Their names are spoken and shown on hover. Under the heading are the facts: "PDF Title" (the remediated PDF's own title, else the original's name without ".pdf"), "Source PDF", "Pages" and "Version" ("Session 6").

The first card is **Overall Status**, with the status beside its heading. It holds:
- the unsatisfied requirements, when the status is Not Ready: "Unsatisfied Requirements: Work Order Approval, OCR Text Approval"
- a help line: 'Every check requires a result; notes are optional. A "Fail" does not hold the book back; it is kept in the report for future reference and additional review.'
- **Available Downloads**

Once anything is recorded, a second card follows, **Recorded Results**: the same scorecard as in the report (see [In the report](#in-the-report)).

### One part at a time

Both parts are in one card. Its title row has two links, **PAC 2026** and **Screen-Reader Test**, which choose the part shown: the one shown has a grey fill, and the name of the other is grey. The bar at the bottom of the window says how far it is. The page opens on the part just recorded, else the first one not completed. Changing the part loses nothing: both are on the page, and both are saved. Both are printed, and both are shown without JavaScript.

### Filling in a part

Each part is a section headed "PAC 2026" or "Screen-Reader Test" (screen readers read the heading; for the eye, the title row says it, except on paper and without JavaScript, where each part shows its own). It holds a form, in this order:
- the part's fields
- the checks, one row each, grouped by area: "Whole Document", "Title and Language", "Structure and Navigation", "Color and Contrast", "Figures and Math", and "Reading Order and OCR" (the same six areas as in the scorecard)
- **Checked By**, beside the Record button: empty at first. No name is ever filled in for you, here or in the run page's dialogs, not even from an unfinished draft.

A row has the check, what the automated checks found ("Passed", "Found", "None Found", "Requires a Person" or "Not Checked", with a sentence), and the choices **Pass**, **Fail** and **Not Applicable** (PAC's WCAG check: Pass or Fail). "Not Checked" means that no automated check looked at it, never that it passed. No result is ever filled in from what the automated checks found.

**A Pass where the automated check says "Requires a Person"** is accepted, with no note required. A line under the choices says that it is recorded as your own check, and "Previous Results", `review.md` and the scorecard of `review.html` say the same (#227).

Two checks read more than one result (#227):
- **Headings** says "Requires a Person" when a heading is empty, very long or repeated in a row, when a level is skipped, when there isn't exactly one heading at the top level (H1), and when the AI left a decision about headings under "Deferred". A decision that is only about the contents page doesn't count, unless it also reports a problem with headings or chapter titles.
- **Reading Order** says "Requires a Person" when the text of a page jumps back up a column or is read straight across the columns, when the order of a page's columns could not be confirmed, and when a section moved away from its printed place. A version made before one of these checks reads as it did then.

**By keyboard:** Tab goes from one check to the next, and the arrow keys change the choice. There are no letter shortcuts, because they would clash with a screen reader's own. A screen reader says what the automated checks found with the check's name.

**Notes** are always optional, and closed until they are wanted: **Add a note** opens one. A note also opens by itself when it already holds text or when **Fail** is chosen, and it may be left empty. **Hide the note** and **Show the note** close and open it again; the text is kept.

**Notes from before** are beside their check: what was noted on a previous version, or in the run a hand edit came from. **Use this note** copies that text into **Notes**, after anything already typed. It never copies the result or the name, and it never cuts a note: when the text would pass 1,000 characters, nothing is added and the page says so.

**What the book does not have:** when no figures, tables, links, lists or OCR text were found for some checks, a line names them ('This book has nothing to check for "Links Say Where They Go", "Lists."') and one button marks them "Not Applicable". The line and the button stay as long as the form is open. The button marks the checks that have no result yet; when all of them have one, it marks those answered otherwise. Once there is nothing left to mark, it is **Undo**, which puts back the result each check had before. The line leaves out a check that failed before on the same version, and one whose findings the report still lists for a person. A check on tables or lists is also left out when some in the original were turned into paragraphs, or when a refused or failed change mentions them. **Links** can be part of the button when no links are tagged and the only mention of them is that the entries of the contents page are not linked; any other mention of links leaves it out (#227). **Formulas** is never part of the button, even when none were found: most equations carry no formula tag and some are missed, so a person marks that check on its own (#227). Nothing marks the rest as "Pass": a person does that, one check at a time.

**The bar at the bottom** of the window says how many checks have a result, how many issues are noted ("4 of 7 Checked · 1 Issue Noted") and whether the changes are saved.

When the pipeline found something, the hint says so ("12 tables, all with header cells."). When it found none, the hint says that too: 'No tables were found in this book, so this check may be marked "Not Applicable."' The same goes for figures, links and lists, and 'No page of this book has OCR text, …'. A PDF that came tagged, with no scanned page and no sign of OCR, gets that last sentence too. If a page is one large image, the hint says that OCR text was not recorded.

**The OCR hint** never says that a book has no OCR text while a scanned page's recognized text was left out, or was put back by a person (#227). It then says "Requires a Person" and names those pages, and "Not Applicable" isn't offered in one step. The scorecard of `review.html` says the same as the form.

**The Formulas hint** is more careful, because most equations carry no formula tag. When there are pages with [numbered equations](work-order.md#the-pipelines-own-structure-checks), it says how many at least, and names the pages: "Requires a Person: The automated check found at least 104 pages with numbered equations. No formulas are tagged." Pages that use a math font are named too: "It also found 12 other pages that use a math font. Such a font usually means formulas." When nothing was found, it reads 'No formulas were detected in this book, but some may have been missed. If the book has none, this check may be marked "Not Applicable."' The scorecard in the report shows the same count.

The help lines keep the WCAG numbers, as PAC's report shows them.

**Saving is automatic,** as on the review page: about a second after each change, one save at a time, with the browser keeping a copy. "All changes saved" / "Saving…" sits in the bar at the bottom, says nothing until your first change, and is not announced. A failed save is shown in a message and announced (not when the page is leaving after a Record). The page tries again every few seconds, and says "Your answers are saved again." when it works. A save sent again because its answer was lost counts as saved.

**A page that is out of date changes nothing.** When the same part was changed, or recorded, in another tab or window, or the PDF changed, this page can neither save nor record. It says so and asks you to reload. The newer answers stay. The two parts are separate: a change to one never makes the other's page out of date.

**What was typed and not saved comes back after a reload.** The page always starts from the saved answers, never from text that the browser puts back into the form by itself. Then it looks at the browser's own copy:

- **The copy comes back by itself, and is saved,** when nothing else changed: the PDF is the same, and the saved answers are the ones the copy was entered from, or exactly the ones that this page had last sent (their reply was lost).
- **The copy is only offered** when the saved answers are different, for example from another tab, or the PDF changed. Choose **Use these answers** or **Discard them**. For an earlier version of the PDF the button is **Use these notes**: it brings back the notes, and each result is chosen again.
- **The copy is dropped** when the same answers are already saved or recorded. Two answers are the same only when the server would store the same text: "PDF 1 2" and "PDF 12" are different.

**A draft never keeps "Checked By"**, on the server or in the browser: it carries no name to the next person. A draft saved before 2026-11-01 has its name dropped when it loads.

**A draft started on a previous version** is not used as answers. **Start from these notes** copies its versions, pages and notes, never its results or "Checked By", as it does for previous results.

### Recording

**Record the PAC 2026 results / Record the screen-reader test results** sends the answers to the same code `manual_checks.py` uses. Problems come back from that code, each shown under its field and in a summary, "Fix These Before Recording", that takes focus; nothing is recorded while one remains. While a part is being recorded, its fields can't be changed, and answers still being saved are waited for first. A problem leaves the summary and its field as soon as it is fixed, and the summary goes with the last one. The summary's **×** closes it.

Recording clears the section's draft, so the answers never come back as a draft. The page stays, with a message (a green left border) saying what changed and what is still needed. With a Fail, it adds "1 issue noted: it is kept in the report for future reference and additional review." There is no **Review again** here: it stays on the run page.

- **A completed part** shows who completed it and when; its results are in the scorecard, under **View full results**. Its form is in a fold, **Record Again**, which opens by itself when an unfinished draft is waiting, also one that only the browser has, and on **Start from these notes**.
- **The results tables** never scroll sideways: Notes wrap, and the Item column keeps its words together.
- **Previous results** are under **Previous Results (N)**, folded and read-only.
- **Refused** while a new version is being made, the PDF has changed, the PDF on disk is not the one the last review produced, or another change is being saved (a page waits at most 5 s). The message says why, before anything is filled in, and drafts are still saved.
- **An hour-long screen-reader test never holds the run's job slot:** these writes are made in the app's own process, not as a job.

### On a run made from an edited PDF

An edit is often made to fix something the evaluation found. So on a run made from a PDF edited by hand (see [Editing the PDF by hand](hand-edits.md)), the page also shows the results recorded in the run the edit came from (#99):
- **A line at the top names that run's Fails,** with their notes, so they are checked first: "The run this edit came from noted 2 issues: PAC 2026: Contrast (grey on grey); … Check these first." The Fails come from that run's latest results on the PDF that was edited. Once the edited run has its own results for a part, that part's Fails drop out of the line, and the line goes when both parts have them.
- **Under Previous Results,** each part that has results there gets a group headed "From the Run This Edit Came From (teika/rv1)", the name the run page and the report show for that run. Each result says which version of that run it was made on, with its session, and it is read-only.
- **Start from these notes** works on them as on any previous result: it copies versions, pages and notes, never the results or "Checked By".

**They never count for the edited run.** They were made on another file, so "Accessibility Evaluation" stays Not Completed until both parts are recorded on the edited PDF itself.

**When that run's results can't be shown,** the page says why once, under the line about Fails, and shows no Previous Results for it:
- its folder is gone
- it has no results
- its results file is damaged in any way: the page says it can't be read, and never shows part of it

A run whose files were cleared after shipping still shows its results, which clearing keeps, with a note saying so. A clearing that has not finished adds no note.

### From the terminal

```bash
cd pipeline
python3 manual_checks.py ../runs/teika/rv1 --show                        # status, "Ready to ship?", the version, every result
python3 manual_checks.py --template pac > pac.json                       # empty results to fill in
python3 manual_checks.py ../runs/teika/rv1 --record pac pac.json         # record it (screen-reader: --record screen-reader FILE)
python3 manual_checks.py ../runs/teika/rv1 --refresh                     # recompute the Overview and review.html (no PDF touched)
```

`--for-sha SHA` records only when the PDF on disk still has that sha256: the version you checked. `--show` prints it.

## What each part asks

Each item is **Pass**, **Fail** or **Not Applicable**, with notes. The list is defined once, in `lib/release.py` (`CHECKLIST`); review.md's "Accessibility Evaluation" section and the app read it from there.

| PAC 2026 | |
|---|---|
| PAC 2026: WCAG Check | Pass or Fail only |
| Title and Language | |
| Spot-Check of Pages | **Pages Checked** (optional: `5, 9-12`) |
| Color Alone (1.4.1), Images of Text (1.4.5) | |
| Contrast (1.4.3) | shows what the automated check found: pages below the limit, none found, or not checked. The person still decides |
| What Needs a Person | every item the report lists was looked at; a Pass adds a green line to the report's "Deferred" section ("Considered during the evaluation") |

| Screen-Reader Test | |
|---|---|
| Screen Reader and Version (required), PDF Reader and Version (optional) | |
| Title Announced; Document Language and Passages in Other Languages; Heading Navigation | |
| Reading Order on Sample Pages | **Pages Checked** (optional) |
| Figure Alt Text; Tables Read with Their Headers; Links Say Where They Go; Lists; OCR Pages Read Sensibly; Formulas | |
| Other Notes (optional) | |

A green contrast row in the report does not cover text inside pictures, or black and gray scanned text (see [Text contrast](verapdf.md#text-contrast)).

**Retired items (2026-10-31):** PAC 2026's PDF/UA check and the PAC Version field are no longer asked. Older records that hold them still load. They are never counted (not toward completeness, not as an issue), and are shown only in that record's full results, labelled "(no longer asked)" (`RETIRED` in `lib/release.py`).

### The rules for each item

- **Every check requires a result,** except the optional ones.
- **Notes are optional** (2026-12-22): also with a Fail, with a Not Applicable on something the pipeline found (such as pages with numbered equations, #227), and with a Pass on an item that failed before. The page still says when an item failed in the last results.
- **Text limits:** names and fields at most 80 characters, item notes 1,000, Other Notes 4,000. Control characters and direction overrides are removed, and `|` and `](` are refused, as on the OCR form.

## Each check belongs to one file

**Every check records the sha256 of the remediated PDF it was made on.** A check counts only for the file with that hash: the hash shown, the hash on disk and the hash in `record.json` (`document.output_sha256`) must be the same. Nothing relies on an apply making new bytes.

**A new version whose file is identical, byte for byte, to an earlier one keeps that file's evaluation and shipment.** Since #220 an apply is reproducible: the same work order on the same source, with the same code, gives the same bytes (a fixed `/ID` and fixed font dates), so the same sha256. Such a version stays Ready (or Shipped, with no "Newer version" line), and the same file is never shipped twice. **Any other re-apply makes the checks out of date:** a changed decision or source, or code that writes the file differently, gives a new file. So do the PAC check after the last review is applied. An OCR verdict does not change the PDF, so it does not make checks out of date.

**A check is refused,** and nothing is written, when:
- the PDF on disk is not the one `record.json` describes
- the PDF changed since the version was shown (`--for-sha`)
- a new version is being made (see [When a new version is being made](#when-a-new-version-is-being-made))
- the record is out of step with the review sessions: an applied session is newer than the session record.json names. No apply leaves this behind; the check is refused rather than filed under the wrong version.

**A PDF edited by hand is evaluated in its own run.** Edit an exported copy and bring it back with `handedit.py import`: it becomes a new run with its own `output_sha256` (see [Editing the PDF by hand](hand-edits.md)). The run it came from keeps its checks, which still count for its own file. The edited run's evaluation page shows them for reference only (see [On a run made from an edited PDF](#on-a-run-made-from-an-edited-pdf)).

**Offline dashboards** (`review.html` opened as a file, `summary.html`) compare the checks with `document.output_sha256` only. They never hash the PDF.

## "Ready to ship?"

The card in review.html (and the run page that shows it) is headed "Ready to Ship?". Its status line carries the answer.
Since #223 (Report page: make the page cleaner and easier to read) the card lists only the requirements already met,
each with a check mark, under a tally; each requirement not met is a step under "To-Do", right below, with its value,
why, and what to do. On a Ready PDF the tally reads "All 5 requirements met" and the list stays open under it (11,
Patrick: no fold), with "The 5 Safety Checks" folded after it. The words say it; the marks are hidden from screen
readers.

```
Ready to Ship?   Status: Pending Evaluation
4 of 5 requirements met
  ✓ Work Order Approval: Approved   ✓ OCR Text Approval: Not Applicable   ✓ Safety Checks: Passed
  ✓ Language Tags: Not Applicable

To-Do (1)
Accessibility Evaluation: Not Completed
  On the final version, record PAC 2026 and the screen-reader test on this book's evaluation page. …
```

review.md's Overview writes every requirement, met or not, under `**Ready to ship?**` and the `**Status:**` line above it. A version is **Ready** when all are satisfied:

1. **Work Order Approval:** the work order was approved on the review page. Otherwise "Not Approved", with why: applied without a review, decisions not reviewed, reviewed by hand edit, or a later session finished but not applied.
2. **OCR Text Approval:** the OCR text was approved, when it needs approval, and the PDF holds the corrections and AI readings a person chose for it, and no text that changed after the approval. It reads "Approved", "Not Approved", "Waiting for a Language Reader", "Not Reviewed", or "Not Applicable". When an approval names only some of the pages, it reads "Not Completed (PDF 1-5 approved by … on …; PDF 6-10 still require approval)" until every page that requires approval has it ([The verdict](review-ocr.md#the-verdict)). Pages refused, or sent to a language reader, are named apart from the pages without a verdict: "Not Approved (PDF 3, by … on …). PDF 1-2, 4-5 approved by … on …". While the PDF holds text that an approval doesn't cover, it reads "Not Reviewed (approved by … on …, but …)", with the pages; an approval of which only an attachment is missing stays "Approved" and names what is missing. Not Applicable means no OCR text was added and the PDF has no flagged OCR layer; a publisher's OCR layer that the test checked and did not flag is "Not Applicable" too.
3. **Safety Checks:** the five damage checks are OK: pages look the same, text unchanged, all content tagged or decoration, the tag-tree index points into the tree, every font readable. It reads "Passed", or "Failed (…)" naming them. A run made before some of these checks existed records fewer: "Not Checked (only 3 of the 5 checks were recorded for this run)". Such a run is never Ready.
   - **Not Met** (#223 A4): what is left untagged is the input's own (the original, or the edited PDF brought back),
     and the run added nothing untagged: "Not Met (the original leaves 1 object untagged on PDF 5 (printed iv);
     nothing was damaged)". A person tags it or marks it as decoration in Acrobat and brings the PDF back; it is never
     Ready until then. The finding needs a person (its pages are yellow in the page strip), not a safety failure.
   - **Not Checked:** a run made before verify compared the result with its input ("Not Checked (this run was made
     before the check compared the result with its input)"); its step under "To-Do" says to run the book again.
   - **Failed** stays for the rest: the run added untagged content, or the count of what it added is missing, or its
     input is not the file the record names (role or sha256), or a language tag sits outside the tree, or intake's own
     result has anything untagged. "Failed" comes first, then "Not Checked", then "Not Met".
4. **Accessibility Evaluation:** both parts are completed for this version of the PDF. A part is completed when its latest results on that file have, for every item the checklist asks, one of that item's own choices. It reads "Completed", "Completed (2 issues noted)", "Not Completed" when neither part is recorded, or "Not Completed (…)" saying what is missing: "Not Completed (Screen-Reader Test not recorded)", a part recorded on a previous version, or one that could not be read in full.

### veraPDF is a finding, not a safety check

Since 2026-10-31, a WCAG rule newly failing or failing more often after the run, or veraPDF not run on both files, is listed first among the requirement items in "What Needs a Person". It comes from review.md's row "veraPDF: no rule newly failing or failing more often", counted once, as that CHECK row. The veraPDF line (under "Record", "Summary") says "N newly failing" in orange, or "newly failing: not checked" when veraPDF did not run on both files.

A newly failing rule is often one that only became checkable after tagging, not damage. One earlier test book went from 9 failing rules to 2, with 7.18.1-1 new. A PDF/UA-only regression stays an ordinary check.

- **"Failing more often" counts failed checks.**
- **A different measure from the regression test's:** regression.py's own invariant compares the *total* number of WCAG rules failing (before and after), while the finding compares rule by rule, so the two can disagree.

## In the report

**review.md** ends with "## Accessibility Evaluation": how to do it, and the checklist. Once a result is recorded, each part's latest results are written in full: a summary line, who and the fields, the Item / Result / Notes table, and Other Notes as a quote. A person's text is escaped, so it reads as typed and no line of it can start a heading or a list.

The section is redrawn on every refresh once anything is recorded, and nothing else in review.md changes. A re-apply's review.md shows the run's previous results ("Completed on a previous version (Session 5) …").

**review.html** shows an "Accessibility Evaluation" section once anything is recorded (nothing before). It starts folded: its heading says the result ("Accessibility Evaluation: 1 Issue Noted") and opens it. It is a scorecard, in this order:
- a sentence that says which parts are completed, and how many of their checks passed, have an issue noted or do not apply
- one line per part: "PAC 2026: Completed by Kim on October 31, 2026", the versions it was checked with, and the **View full results** button, which opens the full results in a pop-up. The page behind waits and does not scroll; Escape and × close the pop-up, and focus returns to the button
- **Issues Noted (N):** the failed checks with their notes, or "No note was added."
- **Condition by Area:** the 17 checks in six areas, with what the automated checks found beside what a person recorded in each part. An area's name opens its checks, each with the automated check's sentence, the result and the note; **Show all details** opens them all, and **Hide all details** closes them
- the other notes and the shipments
- **What This Does Not Tell You:** for example, that "Not Checked" does not mean that a check passed

Every state is said in words and counted, never by color alone. Only a part completed for this version is counted: a part recorded on a previous version is named as such. The automated findings are worked out from the record each time the page is drawn (`lib/evidence.py`) and are never stored with a person's results. In print, the section is open and all details are shown in place. Without the script, its heading still opens it, with all details in place.

The app's run page shows the same scorecard, folded too (see [The run page](app-run-page.md)). The Accessibility Evaluation page shows it as "Recorded Results", always open.

While nothing is recorded, review.md's own section is drawn as a fold at the end (the instructions). Once something is, it is not, so nothing appears twice.

**The "Deferred" section** (the "Needs a Person" card before #223) shows a green line beside its title once this version's PAC 2026 results mark "What Needs a Person" as Pass: "✓ Considered during the evaluation (Kim, November 1, 2026)", with the name and date from that result; its findings stay listed in full (11, Patrick: no fold), with category buttons, source filter and search box above the table. A Pass recorded on a previous version does not count. A Fail's line is amber ("Marked Fail in the evaluation …"). The evaluation page keeps the item's name, "What Needs a Person", and links to "Deferred" in the report. review.md's "Needs a person" line uses the same words in sentence case: "considered during the evaluation (…)" or "marked Fail in the evaluation (…)".

## The accessibility statement (dropped)

The pipeline writes no accessibility statement. Writing one is for the institution that adopts the pipeline, which knows its audience, where the statement goes and who answers for it. Who writes it, and where it goes, is still an open question for the sponsor.

Until then, a shipment's copy has the report (review.html, review.md), the evaluation's results and a read-me. The read-me keeps "Automated checks are evidence, not legal sign-off." and "The evaluation is a record of what a person found, not a legal certification." review.md keeps the second too.

Dropped with it: `lib/disclosure.py`, the statement files written at shipping, the ZIP's copy, review.html's "View the Accessibility Statement" link, the app's route that served it, and the dialog's "Where It Was Published (optional)".

A folder shipped before keeps its `accessibility-statement.*` or `disclosure.*` files on disk, untouched: they are no longer linked, served or zipped. An older review.html that still links one, or shows a shipment's "where:", is drawn without them by the app and in the ZIP (`lib/release.py` `no_statement`; the file on disk is unchanged). A shipment recorded with `where` keeps it in `shipped.json`, never shown.

## Older runs

A run made before 2026-11 keeps its review.md: its old headings and its old "Final check with PAC 2026" section, until something is recorded on it. The section is then replaced by "Accessibility Evaluation". Its Overview and review.html change when something is recorded on it, or with `--refresh`.

Its stored glance (schema `glance/0.3`) is never trusted for "Ready to ship?": it is never Ready until it is recomputed, and every dashboard recomputes it.

## For developers

### Names in the records

In the records and the code, the two parts are still "manual checks": `release/checks.json`, with keys `pac` and `screen_reader`. Drafts are saved in `release/drafts.json`. A draft that could not be cleared after a Record is logged in `runs/.app/server.log`; an auto-save handled after the Record is refused. `record.json`'s glance has `ready`, true exactly when the status is Ready.

### When the PDF is hashed

- From 2026-11, `report.py` hashes the PDF it reports on.
- A run made before that has no `output_sha256`. Its first recorded check takes the hash of the file on disk, marked `output_sha256_from: "first check, <date>"`. Where the current session's record (`reviews/sessions/NNN.json` `version.pdf_sha256`) names a hash, the two must be equal, or the check is refused.

### When a new version is being made

A new version is being made when any of these holds:
- a session newer than the current result is finished and not yet applied: what Apply applies. This covers the whole re-apply, and a failed one.
- `reviews/work/` exists: a re-apply under way
- `reviews/promoting.json` exists: a promotion that did not finish

A finished session that a later one replaced (its apply failed, then a new review was applied) never blocks. One rule, `review/sessions.py` `newer()`, decides this, the app's Apply offer and the "Newer version" line.

**A check whose refresh fails is taken back.** If rewriting the record after a check fails (for example an import error), `release/checks.json` is put back as it was and the error is raised. So a check never stands beside a record that lacks its hash.

### Fail closed

The first three requirements can be satisfied only on a stored glance of schema `glance/0.4`, `glance/0.5` or `glance/0.6`, with all three lines and all five damage checks. All three schemas are written under every current rule; `glance/0.3` predates the rules for a flagged OCR layer, a finished but unapplied session, and the sent-to-a-reader verdict. A stored `glance/0.4`'s sixth check (veraPDF) is dropped on read, and its Safety line worked out again from the five. `glance/0.6` adds a `topic` on each finding in `issues`; dashboards rebuild stored `glance/0.5` glances automatically so older runs get topics without a rerun, and `manual_checks.py --show` omits its "stored glance is older" note for `glance/0.5` runs because `--show` does not display topics.

### The records

```
release/checks.json     {schema: "manual-checks/1", pac: [check …], screen_reader: [check …]}   newest last, nothing deleted
                        check: {id, recorded, by, via, code, pdf: {sha256, file, session, which}, fields,
                                items: {key: {result: pass|fail|na (not_run: an older PDF/UA row), note, evidence_at_save?}}, notes}
                                evidence_at_save: "Requires a Person", on a Pass the automated check could not confirm,
                                or on every Pass when what the check said could not be read
release/shipped.json    [{n, shipped, by, pdf: {sha256, …}, where, note, withdrawn?}]   (written from a later stage)
<run>/.record.lock      the record lock (below)
```

- **The latest results of a part on a file are the ones that count.** Earlier ones stay in the record.
- **`result` is what the person saw,** never rewritten. Only the reading changed on 2026-10-31.
- **`code`** is the git commit the writer ran on. An app started before a `git pull` writes with its old code until it is restarted, and this field shows which code that was.
- **`base_revision`** is a page's mark of what it showed of a part: its recorded checks, its draft and the PDF. Every save and every record from a page sends it back (`review/manual.py`). Under the record lock, a page whose mark is not the current one gets a 409 with `stale: true`, and nothing is written. A check recorded with `manual_checks.py` has no such mark, and leaves a newer draft alone.
- **Reads fail closed:** a missing item, an unknown result or an unknown item (retired ones are known) makes that part "could not be read in full: record it again", never completed. Its Fails still count as issues noted. An `accepted` key (reserved earlier for a "Fail, Accepted with a Note") is no longer needed, and is read by the result alone.
- **`record.json` keeps copies for the archive,** never read back for a decision: `manual_checks` (each part's latest results with their `state`, which is completed, could not be read, or earlier version, shown as "previous version"; and `issues`) and `release`.
- **A run made from an edited PDF reads its parent's `release/checks.json`** (from `hand_edit.parent.run`, `lib/editlinks.py`) in `webapp/manualpage.py` `parent_results`, for the page only. They never join the run's own records (`release.load`), so no status, glance, mirror, `review.md` section or Ship reads them. A version is "the version that was edited" (`hand_edit.base_sha256`), "that run's last version" (`parent.output_sha256`, an edit of the original) or "a previous version of that run", each with its session. `_parent_ok` checks the file's shape first and rejects it whole when any part is not as the readers expect.
- **The `release/` folder stays through every re-apply:** a promotion moves only the result files. A copied run folder carries it too, so a test copy of a checked (or, later, shipped) PDF says so, and holds what the original holds.

**A shipment** adds to `release/shipped.json` `{n, shipped (local time, to the second), by, note, pdf: {sha256, file, session}, folder, issues, checks}`. It is written under the record lock; the PDF is hashed while copied. If the folder can't be completed, `shipped.json` is restored. The gate is `webapp/manualpage.py` `ship_gate`, checked again under the lock. **Clean up space** goes through `review/prune.py`, hashes each PDF again under the locks, and records each removal (version, sha256, size, who, when) in `release/removed.json`.

### The record lock

Every writer of a finished run's `record.json`, `review.md`, `review.html` and `release/` holds `<run>/.record.lock` around its whole read-change-write (`lib/runlock.py`). The writers are: a manual check, an OCR verdict, `mark_pending`, and each stage of a promotion up to and including its re-mirror. The evaluation page takes it in the app's own process, with no job.

- **Waits:** a page's request waits at most 5 s ("Another change to this book is being saved. Try again in a moment."); the command line and jobs wait up to 120 s.
- **Not re-entrant:** no writer calls another, so taking it twice in one thread is a bug and raises.
- **The order:** `reviews/.lock` (never waits) → `_intake/.verdict.lock` → `.record.lock`, never the reverse. `runs/.app/dispatch.lock` is never held together with it.
- **A promotion** re-reads `release/` after it moves the new result in, then rewrites the Overview, review.html and the mirror, so a check recorded during a re-apply is not lost. It releases the lock before it rewrites the replaced version's own page. The locked refresh takes about 0.1 s on a 96 MB PDF (2026-10-31).
- **Readers take no lock;** every file is written whole (a temp file and a rename).
