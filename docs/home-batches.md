---
title: Batches
parent: The app (browser)
grand_parent: Review and ship
nav_order: 3
---

# Batches of PDFs

A batch runs several PDFs together, with one estimate and one "Start remediation". This page explains how to start, save and follow a batch, how many runs go at once, and how runs and batches are named.

## Batches

1. **Select two or more PDFs** on the home page and choose **New batch**. A pop-up like New Run's opens, with **Batch Name** (required), **Get the estimates**, **Save batch for later** and **Cancel**. A batch holds up to 50 PDFs; more is refused: "A batch can hold up to 50 PDFs. Split them into two batches".
2. **Get the estimates** moves each PDF into its own folder in the batch, and queues one free estimate per PDF.
3. **Language of the Scanned Pages:** a PDF whose pages need OCR stops with the same question on its own row of the batch page; the other PDFs go on. The batch can start once every one is answered. A PDF stopped for Chinese, Japanese or Korean text its OCR text lacks is asked there too, with its pages' images, "Your Name" and a confirm ([The home page](home-runs.md#language-of-the-scanned-pages)); "Use for all waiting PDFs" leaves it to its own row.
4. **The batch page** shows the batch's progress and costs under its name, then its state, the PDFs that stopped and need a person (not sent), **Start remediation**, and the batch dashboard (see [The batch page](#the-batch-page)).
5. **Start remediation** sends the batch. It estimates again (intake and audits reused) and refuses on its own when over the limit.
6. **Every PDF stops for review.** The batch page then says how many wait, and each PDF's page offers **Open the review page**, even while the batch still runs. Its "Finish review" applies that PDF and writes the batch's summary again after.
   - A review finished while the batch still runs shows "Queued", with its place in line, until the batch's job ends.
   - Until a PDF is applied, its dashboard row shows its status with the result columns (Needs a Person, AI Decisions, Safety, veraPDF) blank, never 0 or OK.
   - A PDF waiting for review is never sent again.
7. **Get new estimates for the unfinished PDFs** appears when a batch stopped before every PDF was finished, or was refused at its start. It gets new estimates, free, for the PDFs without a result (not those waiting for review). Once each of them has one, the batch is "Ready to Start" again.
   - The page shows the costs of those PDFs only, beside **Already Spent in This Batch** and any **Charges Not Known**, and the next "Start remediation" sends only those. Finished PDFs, and those waiting for review, are never sent or charged again.
   - A PDF that was stopped after its main AI reply was saved goes on from that reply, free. Its language suggestions and page readings that were not made yet are not sent then: its review shows "Ask the AI again" with their cost. The page says so, and when that is so for every PDF left, nothing is sent and no credit is needed. A PDF that was stopped earlier is sent again, and what its earlier requests cost still counts toward the batch limit.
   - When an estimate fails, the page names the PDF. **Get new estimates** tries again. If it fails again, take the PDF out of the batch with **Move selected to Trash**, and the remaining PDFs can be started.

### Saving a batch for later

**Save batch for later** saves the batch with its name and PDFs, and no estimates. The PDFs move into the batch (and leave the upload list), and it is a Not Started batch in My Workspace.

Its **Open** shows the same pop-up on the home page, with the name editable and each PDF with **Remove from batch** (back to the upload list). A PDF the batch took as a copy, because an older run still reads the upload, is removed instead, so the list never shows it twice. **Get the estimates** starts it.

Saving runs nothing, so it never needs text recognition (OCR). A batch with untagged PDFs is saved even where OCRmyPDF or Tesseract is missing, and **Get the estimates** is where it is refused then; the batch stays saved. Until then, **Move to Trash** sends the batch to the Trash and its PDFs back to the upload list (nothing was run), as the confirmation says.

### The batch page

The state is one of: Waiting for a Language, Estimating, Ready to Start, Not Ready to Start, Running, Ready to Review, Applying the Reviewed Decisions, Finished, Stopped, or "Stopped: An Estimate Is Missing". Not Ready to Start means that "Start remediation" would be refused, for example by a cost limit, too little credit or a damaged file. The reason and the next step stand under it. Under Ready to Review, the page says how many PDFs are ready to review. A PDF whose review is finished isn't counted. When every review is finished, the state is Applying the Reviewed Decisions until the PDFs are done, or Stopped when applying them failed. **Start remediation** is the page's main button when the batch is ready. While the batch runs, the page says "You can leave this page; the batch keeps running.", and a PDF whose turn has not come reads "Queued". If the app stops, the page says so once, and the message goes when the app answers again.

The batch's progress and costs are under its name, each with a small label, as a run's facts are on its page:
- **Finished:** "3 of 14 PDFs", always shown
- before the batch is sent: **Expected Cost** ("$4.10 for 14 PDFs"), **Max Estimated Cost** ("$8.80 for 14 PDFs (18 AI requests)"), **Batch Limit**, **Already Spent in This Batch** (when something has been spent), **Charges Not Known** ("Up to $0.45", for earlier AI requests that may have been charged; it counts toward the batch limit, but not as money spent) and **Credit**
- while the estimates come in: **Max Estimated Cost So Far** ("$0.42 for 1 of 4 PDFs") and **Batch Limit**. No cost is shown before the first estimate: never "$0.00".
- once it is sent: **Total Cost**, "$1.20 so far (expected $4.10, max estimated $8.80)". Every PDF's cost counts, also while it waits for review, and so do PDFs moved to the Trash.
- when some of the cost can't be read: the part that can, then "not including some charges in a damaged record"

**When some of the cost can't be read,** the batch can't be started, estimated again or retried, because its limit can't be checked. Moving the PDF to the Trash doesn't change that, because its cost still counts. The page names the PDF, says what is wrong with its cost record, and gives the next step:
- **Finish from the saved reply** appears when the AI's reply for a PDF is saved. It is free, sends nothing, and takes each such PDF to its review.
- For the remaining PDFs, select **New run of this PDF** in the "⋯" menu of each one, or upload them again and start a new batch. A PDF that was already sent to the AI is charged again.

Finished PDFs and reviews are not affected (see [When a cost can't be read](files.md#when-a-cost-cant-be-read)).

**When the details of a job are damaged** ("Job Details Unavailable"), the app can't tell whether the job is still running. The batch is then neither started nor moved. A new run of each PDF works meanwhile. [Troubleshooting](troubleshooting.md#ending-the-hold-of-a-damaged-job-file) says how to end that.

Before the batch is sent, orange lines name each PDF with an optional AI step left out for its cost, word forms held back, or a note about its language. A screen reader reads them with "Start remediation". When a step is left out for its own limit, **Get new estimates** stands beside that button: raise the limit the line names on the Settings page, then select it. It is free, and works out every unfinished PDF again (see [When an optional AI step is left out](home-runs.md#when-an-optional-ai-step-is-left-out)).

A caution there names the PDFs still to be sent that look like reference books, such as dictionaries or catalogs. It says that these are not supported at the moment, and suggests taking them out of the batch with **Move selected to Trash**, then trying one on its own first. With more than eight, **Show all N PDFs** lists every name. It blocks nothing and changes no cost or limit.

The batch dashboard is a card of its own, "Batch Dashboard", under "This Batch": no separate page to open. Each PDF's status is a pill in the same words and colors as [My Workspace's](home-workspace.md#status-groups), with any detail under it. Under the table are **Move selected to Trash** and **Move this batch to Trash**. While the batch is estimating or running they are replaced by a line saying that "Move to Trash" comes back when the batch stops, because a move is refused then (#203).

**The dashboard's rows** each have **Open** and a "⋯" menu side by side, the same menu button as My Workspace's ("More actions for <PDF name>"):
- **Edit name** changes the PDF's display name in place. It is kept by sha256, so it shows on the dashboard, the side list, its run page and any other run of the same file. It is never a file, folder or run name: a batch's PDFs are named by the batch.
- **New run of this PDF** opens New Run's pop-up. It is not offered when the PDF can't be found (see [Each run carries its own PDF](home-runs.md#each-run-carries-its-own-pdf)).

**A PDF edited by hand** and brought back (see [Editing the PDF by hand](hand-edits.md)) shows its copies in its Status column, for example "Edited copy: handedit-… (finished)". A finished copy, or one waiting for its review, links to its run page. Any other copy is named with its state: not started, being prepared, or its folder is no longer there. A PDF with no copy shows nothing extra, and the rows keep their order. The state updates without a reload.

"This Batch" is a card like the others, 20 px from the batch's name and from "Batch Dashboard" (12 px on a phone). Its first answer comes with the page (#93: a JSON data block, `bt-first`, what `/api/batch/<label>` returns), so it is drawn on first load with no "Loading…"; later answers are asked for as before.

### The side list

The side column ("PDFs in This Batch") is on the batch page and on every PDF's page in the batch. It lists each PDF with its display name, "Source PDF:" and its status in words. The page of a PDF that stopped says at which step and why. Its left border shows the PDF's state:

- **gray:** its review isn't opened yet, or it is processing. While processing it also has a small spinning circle at its right edge: a still dot with reduced motion, named "Processing" for a screen reader.
- **steel blue:** Queued
- **blue:** its review is opened, up to Pending Evaluation
- **yellow:** it stopped for a reviewer (its language, for example)
- **green:** Ready or Shipped
- **red:** its last job failed

The list asks for the statuses again as time passes, and at once when the open PDF's own status changes (shipped, for example), so it never waits for a reload.

The current PDF has the darker background and bold text; hovering gives a lighter shade. "Batch: <name>" (the way to the batch page) is styled like the PDFs (no underline, the same hover shade and focus ring), only larger, with "(N PDFs)" smaller under it. Both start where the PDFs' names do, the list starts near the top, and on a wide screen the page's header and cards keep a gap from the list.

**Hide the PDF list** / **Show the PDF list (N)**, a button with three lines on it, closes and opens it: right below **Home page** on the batch page, beside "Assigned to the batch" on a PDF's page. Its name is spoken and shown on hover. The choice is remembered in this browser, and the server lays the page out with it, so moving from PDF to PDF doesn't shift the page. The list keeps its scroll place, set before the page's first frame; pages switch in one step, with no fade ([Page changes in one step](app-run-page.md#page-changes-in-one-step)).

Below 48em (a phone, 320 px included) the list starts closed, in the page's flow, so nothing scrolls sideways. "Skip to the content" skips it.

On a PDF's page the list needs only the PDFs' statuses, so the page and its check of the batch (`/api/batch/<label>?nav=1`) never build the batch dashboard (#93). For a batch made before this month's record format, building it opens every finished PDF to read its page labels, which made the first open of such a PDF's page after the app started take up to two seconds. The batch page itself still builds it.

### Runs at once

- Up to 3 single runs go at once (`max_jobs`).
- A batch's estimates go up to 10 at once (`batch_estimate_jobs`), in their own places.
- A batch runs alone, with up to 10 PDFs in progress inside it (`batch_jobs`).

Each of these numbers can be changed on the [Settings page](home-settings.md).

A queued batch starts only when no run is going, and the runs queued after it wait behind it. So jobs still start oldest first, and none waits forever. A waiting job's card on the run page says "Queued (#2): it starts when the batch "Spring backlist" ends", or only "Queued (#2)" when it waits for its place in line. It reads the same under **Running or Open** on the home page.

One accepted exception: the apply that "Review again" makes runs inside its own review process after "Finish review", so it can run beside a batch.

### Run and batch names

Staff type a plain name. The folder label, used in paths, commands and the address bar, is made from it:
- letters and digits folded to plain ASCII, other characters as "-"
- at most 64 characters
- the date when nothing is left
- "_2", "_3"… when a folder or job already has it

The plain name is kept only by the app and shown on every page; a run made from the terminal shows its label. The home page's search matches both.
