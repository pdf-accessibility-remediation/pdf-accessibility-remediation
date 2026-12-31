---
title: Editing the PDF by hand
parent: Review and ship
nav_order: 3
---

# Editing the PDF by hand and bringing it back

Sometimes the PDF itself has to change in ways the work order can't express. Examples: a low-resolution photo that needs a better scan, or a reading-order fix only Acrobat can make (see [Fixing the reading order by hand](review-reading-order.md#fixing-the-reading-order-by-hand)).

Make the change in Acrobat or another tool, on an **exported copy**. Then bring the edited file back with `handedit.py`. It becomes a **new run** of the same PDF, linked to the run it came from. That run is audited, reviewed or decided, applied, verified and reported again, so the edit is checked like any other result.

The original PDF and the run's own result are never changed.

**Every PDF edited outside the pipeline must come back before it ships.** **Mark as shipped** ships a run's own result, and an evaluation counts only for that exact file (see [Each check belongs to one file](evaluation.md#each-check-belongs-to-one-file)). An edited copy that never comes back has no audit, no review and no evaluation, and nothing records what changed in it. A result that nobody edited doesn't need to come back: evaluate and ship it as it is.

## Finding images that need a better copy

The audit measures each figure's image at the size it is printed on the page, in pixels per inch (ppi). A figure below 150 ppi is likely to look blurry when printed or zoomed, so the report gets a **CHECK** row, "Figures: none below 150 ppi", listing each one with its page and ppi. On the review page, that figure's card has an **Image Resolution** line.

Replacing the image is a hand edit: put in a sharper copy, where one exists, and bring the file back as below. The new run's audit measures the image again, so the row goes away once every listed figure is sharp enough. Runs made before this check have no flags, even when reviewed again (see [Older runs](review-again.md#older-runs-and-runs-that-cant-be-reviewed-again)). The check doesn't judge whether a sharper copy exists, or whether a low ppi matters for that image (a small logo, for example).

## Steps

From `pipeline/`:

```bash
# 1. Export the run's result for editing (a copy; logged in the run's hand_edits.json)
python3 handedit.py export ../runs/hawaii3/rv1 --by "Your Name"
#    → ../runs/hawaii3/rv1/exports/hawaii3_remediated_for-editing.pdf   (--to PATH puts it elsewhere)

# 2. Edit that copy in Acrobat and save it.

# 3. Bring it back for review: no AI call, $0
python3 handedit.py import ../runs/hawaii3/rv1 path/to/edited.pdf --by "Your Name" \
    --note "replaced the low-resolution photo on PDF 12" --label rv1-edit
```

**All from the app:** download the current version, edit it, then use **Bring back an edited PDF** on the run page and choose the edited file. It uploads the file and replaces steps 1 and 3 (see [The app](app-run-page.md#the-run-page)). It offers only the review path (no AI call).

**From the app instead of step 1:** **Download the remediated PDF** (under **Available Downloads**) gives the same file for the **current** version. The app logs it under `exports` with `via: "app download"` and no name, because the app has no logins. Never edit a download of an earlier version: `import` compares the edited file with the run's current result, so the changes it reports would be wrong.

**Finish the work order first, and do the hand edit last.** The edited run starts from a file that already holds every earlier decision (see "What a review of an edited PDF shows" below).

Step 3 makes `runs/hawaii3/rv1-edit/` (by default the label is `handedit-<date>-<time>`, which the app shows as "Edited copy, December 26") and stops for review, as `REVIEW=1` does. Then:

1. Open the review page:
   - from the app: `python3 app.py ../runs/hawaii3/rv1-edit`;
   - or from the terminal: `python3 review_workorder.py ../runs/hawaii3/rv1-edit --serve`.
2. Write the alt text the edit needs, then select **Finish review**. The first section, **Edited by Hand**, has a card for each figure the edit touched: its page, what happened, the alt text it had, and an **Add alt text** button that opens the form for that figure. For a figure that lost its tag, the form starts with the alt text it had, as a suggestion to check. Once the alt text is added, the card says so. When a figure is only decoration, **Mark as decoration** hides it from screen readers (offered where the pipeline can do that). **Leave without alt text** records that it stays without a description: a screen reader then announces a figure and says nothing about it, and the report keeps it as open. The section list counts the figures with a choice ("2 of 3").
3. Apply the review: in the app, **Finish review** applies it at once; from the terminal, run the command `handedit.py` printed. The result, `review.md`, `record.json` and the evaluation work as for any run.

**Then evaluate the edited run.** The review lists what the edit changed, and the new audit and veraPDF show what is still wrong in the file. But nothing checks that the edit itself is right: for example, that a new reading order follows the print, or that a re-tagged table reads correctly. That is the job of the [accessibility evaluation](evaluation.md). The optional [AI check](#asking-the-ai-to-check-the-edit) only suggests, and doesn't replace it.

Record PAC 2026 and the Screen-Reader Test again on the edited run, and look closely at the pages you edited. The earlier run's results don't count here, because the edited PDF is a different file. Its evaluation page still shows them, read-only: a line at the top names the Fails they noted, so you check those first, and **Start from these notes** copies their versions, pages and notes into the form (see [On a run made from an edited PDF](evaluation.md#on-a-run-made-from-an-edited-pdf)).

**Never edit the run's own PDF in place.** Its sha256 is what the [accessibility evaluation](evaluation.md#each-check-belongs-to-one-file) counts. An edited result is evaluated and shipped in its own run.

`export` refuses when the run's PDF no longer matches `record.json`, because it was changed in place. So does `import`.

## Before you edit in Acrobat

Acrobat can change pages you never touched:

- **Edit PDF can run text recognition (OCR) by itself** on a page that is one image, such as a cover. It rewrites that page: the image is saved again (in one test, as two images) and the page loses its tags, including the figure's alt text. Turn it off before you start: in Edit PDF, choose **Edit** → **Edit settings** and uncheck **Recognize scanned text**. With it off, a test that replaced one logo changed nothing else.
- **It can drop the space characters between words** on pages it rewrites. The words usually stay apart on the page, so a reader still hears the spaces.

`import` reports both, so nothing goes back unseen (below).

## Back into review, or back into the pipeline

| `--to` | What runs | Cost |
|---|---|---|
| `review` (the default) | Intake (skipped for a tagged file), audit, **no AI call** (`DECIDE=none`: the work order starts empty, and no pages are read with the AI either, `PAGE_READS=off`), the review page, then apply, verify and report. `--ai-check` adds one small request that drafts what the edit touched (see [Asking the AI to check the edit](#asking-the-ai-to-check-the-edit)) | $0 (a few cents with the AI check) |
| `pipeline` | The whole pipeline on the edited file, with a new AI call (`run_api.sh` asks y/N first; `ESTIMATE=1` and `REPLY=` work as usual) | a normal run |

**Review is the usual choice.** The remediated result already holds the earlier run's fixes, so the review needs only what the edit changed.

The empty work order does take two decisions from the run it came from, when the edit kept the number of pages:
- which pages are contents, notes and index (`sections`)
- the fixes to contents link text (`links`)

Both are by page number, so they still fit. `apply.py` redoes every link's description on each run, and without them a contents link would lose its "Chapter title, page 12" description. They are listed in `record.json` `run.carried_from_parent` and in `review.md`'s "Edited by hand" section.

The run also takes over, when the edit left them as they were (#227):
- **The approval of the document title,** when a person approved it in the earlier run and the edited PDF still has that title.
  - The review starts with the card approved, and the card, `review.md` and `review.html` name the person who approved it and the day, never the reviewer of the copy. "Clear choice" makes it a card to decide.
  - The earlier review must be applied, the approval must be its last choice for the title, and the title must be the only one in both files.
  - If any of this can't be shown, the review page asks for a title.
- **The language approval** (see [Language approval](#language-approval)).

No decision by object number is carried from the remediated result, because it already holds them. An edited **original** (`--base original`, below) holds none of the earlier fixes, so there they are carried by what they are about.

Choose `pipeline` when the edit was large, for example new pages, or when you want the AI to decide the whole PDF again.

## Figures whose image changed

`import` compares the edited file with the file it was made from, page by page. Two images count as the same when their image data is byte for byte the same, so a save that renumbers every object changes nothing here.

A figure that now holds a new image keeps the old image's alt text in the edited file. That text describes the old image. So it is removed (with any spoken text, `ActualText`) in a working copy, `_handedit/input.pdf`, which the run works on. The old alt text is never reused for a new image:

- **On the review page**, each such figure is a figure with no alt text. It has a card under **Edited by Hand** and is listed under the gaps (Finish asks about it). The summary at the top of that section says who edited the file, when, their note, and what the edit changed.
- **With `--to pipeline`**, the AI sees those figures with no alt text and writes it.
- **In `review.md`**, the "Edited by hand" section has a table: each figure's page, the alt text removed, and the alt text written on that page in this run. A row with none written says so.

New images that no figure holds are listed too, so you can decide whether each is a figure or decoration. A change in the number of pages is also listed.

## Alt text that changed

`import` also compares the alt text, and any spoken text (`ActualText`), of each figure whose image stayed the same, and `hand_edit.json` lists each change with its page, the text before and the text after (#227). The run page of the edited copy shows them under **Edited Copies**, and the terminal says how many changed. Both say "spoken text" when a figure's alt text stayed the same and only its spoken text changed. The review page doesn't list them yet.

- A figure is paired by its image. When the same image is used several times on a page and it isn't certain which one changed, the page is listed with its alt texts before and after.
- The review page's **Edited by Hand** and the same section of `review.md` and `review.html` show a table of them: page, alt text before, alt text now. A figure whose alt text the edit wrote is not listed under "Figures That Kept Their Existing Alt Text".
- The page is also listed when the same image is now used by more or fewer figures than before.
- An alt text the edit added or removed counts as a change. So does a new figure tag, with its alt text, on an image or a drawing that was already on the page.

## Figures that lost their tag, and text that changed

`import` also compares what it can of the rest of the file:

- **A figure that lost its tag.** If a figure held an image in the exported file and no figure holds it in the edited one, it is listed with the alt text it had. The image is still drawn, but nothing tags it, so a screen reader skips it.
  - A page left with no tags at all becomes a whole-page figure, and the review page asks for its alt text. Its card's **Add alt text** button opens the form with the old alt text already filled in, marked as a suggestion. It is usually right, because the image is the same picture.
  - On a page that still has other tags, re-tag the image in Acrobat, or check that it is meant to be decoration.
- **Text that changed.** Each page whose characters differ is listed:
  - **Read the same:** only space characters went. The page still reads the same with spaces taken from the gaps between words, as the pipeline reads it. `review.md` says so in one line.
  - **Reads differently:** `review.md` marks the pages as a CHECK, and the summary at the top of the review page's Edited by Hand section names them. Compare them with the earlier run and with the print.

## Tags and reading order that changed

`import` also compares the tags of the two files, so edits made in Acrobat's Tags or Order panel are listed too (#101). Tags are matched by what they hold, not by their place in the file, because Acrobat renumbers everything when it saves (only tags with the same text are also told apart by where they are drawn). Six kinds of change are listed in `review.md` and in the summary at the top of the review page's Edited by Hand section:

- **Reading order.** The pages where content is now read at another place in the order: two paragraphs swapped on a page, or a whole section moved after the next one. Tags with the same text (or no text, such as two figures) are told apart by where they are drawn on the page, so a swap of two of them is listed too; a block that only moves a little is not. `review.md` marks them as a CHECK. Listen to those pages in order and compare them with the print.
- **Tables.** A table whose rows, header cells or header scope changed, or a table that was tagged or untagged. `review.md` gives the counts before and after. Check that each data cell is still read with its headers.
- **Headings.** A heading added, removed or given another level, with its text and both levels. Check that the levels still follow the PDF's outline.
- **Tags removed.** Text that a tag held and that is now in no tag, or marked as decoration (an [artifact](glossary.md)). The text is still drawn, but a screen reader skips it. Tag it again in Acrobat, or check that it is meant to be decoration. Text deleted with its tag is listed as text that changed instead.
- **Roles changed.** A tag that holds the same text in both files but is now another type in Acrobat's Tags panel (Properties, Type): a paragraph made a list item, a caption or a span, or a list item made a paragraph (#182).
  - `review.md` gives the page, the text and the role before and after. A screen reader announces the new role, so check that it fits the print.
  - A heading is listed under Headings instead, a table cell under Tables, and a role renamed only through the PDF's role map, or a paragraph whose text a tool wrapped in a span, is not a change.
- **Lists.** A list whose items were merged, split or divided again, with the item count before and after and the first item that differs. Check that each item is still one item of the list.

If most tags match nothing in the file it was made from, as after Acrobat's Autotag, the tags were [rebuilt](glossary.md). `review.md` and the review page say so once, without a long list, and you check the whole PDF. A file with no tags is not compared, and the report says why.

## A PDF that is not a copy of this book

Before anything is made, `import` compares the edited PDF with the file it should have been made from (#227). It matches pages by their text and pictures. Pages with almost no text, such as scans, match when they have the same pictures or look the same. When fewer than half of the pages match, the PDF is probably another book, or another version of it:

- **In the app,** a dialog says "This PDF Does Not Look Like an Edited Copy of This Book" with the number of matching pages. **Cancel** brings nothing back, and the uploaded file is removed. **Bring it back anyway** continues.
- **When the pages can't be compared,** for example because one of them can't be read or the comparison takes too long, the dialog says "This PDF Could Not Be Compared With This Book" and gives the same choices.
- **A PDF that can't be opened at all** is refused, because nothing could be made from it. Save it again from Acrobat, then bring that copy back.
- **In a terminal,** `import` stops with the same reason. Add `--confirm-different` to continue.

`hand_edit.json` records the number of matching pages, and that a person confirmed it. The title and the language approval are not taken over for such a PDF.

## A draft from the review page

A PDF built with **Build a draft PDF** is refused: it is not finished, and it already holds the AI's text. It is known by a mark inside the file, which a normal save in Acrobat is not expected to remove. **A draft that was printed to a new PDF has no mark and no tags, so nothing can tell it from an untagged book.** Always start from the original PDF, or edit the finished one.

## Language approval

An edited copy of the result makes no language request, so its languages would always read "Not Done" (#227). When the review is finished, the earlier version's language approval is kept, under its reviewer's name and date, only if all of these are true:
- every language of the earlier version was reviewed
- every text in the new PDF is read in the same language as before, including a language set on a section or on the whole document
- every spoken text (`ActualText`) is the same. A spoken text that only joins a word printed with a hyphen doesn't count as a change
- the edit added no page and changed no text that a screen reader would read differently

This is checked again each time the copy is reviewed and applied, so the approval ends when a later review changes a language or a spoken text. It also ends when the earlier version is reviewed again, because its result is then another file. Alt text in the document's own language is no part of the language review, so changing it doesn't end the approval.

Otherwise "Language Tags" stays "Not Done", and the book requires a new full run from its original. The terminal says why.

## Asking the AI to check the edit

By default nothing about an edit goes to the AI, so a reviewer writes the alt text for every new image, reads every page whose text changed, and listens to every reading order and table that changed. You can ask the AI for a first draft of the alt text and a first opinion on the rest, with one small request.

It sees only what the import found, each with a picture of the page:
- the figures that hold a new image, and the figures that lost their tag;
- the pages whose text reads differently, with the old and new wording;
- the pages whose reading order changed, with their tags in the new order;
- the tables whose tags changed, with their rows as tagged now.

It never sees the rest of the PDF. An old alt text goes in as context only, and the AI describes the new image.

**It only suggests.** Each draft appears on its card under **Edited by Hand**, marked "Suggested by the AI". You add it as it is, change it first, or write your own. A new image the AI takes for decoration gets a note instead of alt text. Anything the AI could not decide is listed in the summary and in `review.md` as left to you.

For a page whose text changed, the summary says whether the AI reads the change as a correction or as damage, and why.

For a page whose reading order changed, it says whether the page "reads in print order" or "does not follow the print", with a reason such as "jumps from the sidebar into paragraph 2". A section moved to another place is caught too: each of its pages is marked, even when it reads cleanly on its own.

For a table, it says whether each cell is "read with its headers" or the headers look wrong, and why. It judges only the order or the headers the edit left: anything else it notices about the page's tagging is listed in the summary as left to you, not put in its verdict.

These are opinions for you to check by listening to the page, not decisions. Nothing is applied until the review is finished, and `review.md` says which alt texts were "drafted by the AI, approved by" the reviewer.

At most 8 reading-order pages and 8 tables go along, and the check says how many were left to you. Rebuilt tags are not sent page by page, because there is nothing to compare them with.

**How to ask:**
- **In the terminal:** add `--ai-check` to `handedit.py import … --to review`. It shows an estimate, usually a few cents, and asks y/N. `MAX_USD` and `BOOK_MAX_USD` apply, and `ESTIMATE=1` shows the estimate and sends nothing.
- **In the app:** the run page of an edited copy that waits for its review has **Draft with the AI**. Select **Get an estimate**, then **Draft with the AI** with the cost shown. Nothing is sent before that button.
- **Later, for a copy already waiting:** `python3 handedit_check.py <run folder>`, with `--dry-run` for the estimate only.

The answer is saved with the run, so asking again for the same edit costs nothing. A different model, set of figures or set of pages asks the AI again, and so does a check saved before the instructions last changed (#179). A request that fails or comes back unreadable is sent once more, as the other AI steps' requests are.

The request is sent only for what you approved the cost for. When the edited PDF in the run's folder, or your requests, changed while the check waited, nothing is sent or charged, and the run page says what to do next.

Every charge counts toward the PDF's limit, an earlier check's included. A reply that was cut off is paid for but not used: the run page then offers **Get a new estimate** to ask again. A figure whose image can't be found is not sent: the check says so, and its alt text is written by hand.

### Asking the AI for more

When the AI leaves a figure to you, or is unsure of a page, you can ask it again about just that one. After a finished check, the run page offers **Ask the AI for More**: one row for each figure the check sent, with a choice of **Nothing**, **Alt Text** or **Alt Text and Long Description** and a hint field, and a **Read Again** box for each changed page. Figures the AI left to you and pages it was unsure of are ticked.

The hint is one line, up to 300 characters, in your own words, for example "placeholder for a map of Oʻahu" or "under 20 words". The AI treats it as what you want, not as part of the PDF, and it cannot widen what the AI may answer about.

**Alt Text and Long Description** is for a chart, map or diagram: the alt text must end with "Long description: …". **Read Again** sends the page again as a sharper picture, and the AI says whether the change reads as a correction or as damage, and what the picture shows.

Only what you picked is sent, and it never repeats the whole check. Select **Get an estimate**, then **Ask the AI** with the cost shown. Changing a choice or a hint after the estimate hides the button until you get a new estimate.

The answers are added to the saved check: other answers stay, and a figure's "left to you" line goes once it has a draft. The review page's card then shows the new draft as its default, with the AI's concern if it has one. A card the AI still left to you says why and points back to **Ask the AI for More**.

An addition you already made is never changed.

If the AI gives no answer, or a long-description request comes back without "Long description:", the request is listed as not answered and nothing is applied for it. A request that fails or is cut off leaves the earlier answers as they were. Every charge counts toward the PDF's limit.

In the terminal, after a finished check: `python3 handedit_check.py <run folder> --ask 'alt:<figure id>' --hint "under 20 words"`, and `--ask 'alt_long:<figure id>'` or `--ask 'reread:<page>'`. `--hint` belongs to the `--ask` before it. `--asks FILE` reads a list of requests from a JSON file. Add `--dry-run` for the estimate only.

## What a review of an edited PDF shows

The edited PDF already holds every decision of the run it came from: alt text, heading levels, decoration and the rest. The AI isn't asked again, and those decisions aren't shown as cards again. Approving them a second time would apply them twice, for example moving a section that is already in place, or hiding text a rule already hid. So the review page shows:

- **Edited by Hand:** the figures the edit touched (above), each with the AI's draft when you asked for one.
- **A "Still to Review" list** at the top of Edited by Hand, kept up to date as you work. It shows the figures whose alt text is still to be decided ("Alt text to decide: 2 of 3 figures"), the cards under Check First not yet reviewed (by group), and how many other decisions are not yet reviewed. When nothing is left, it says to select **Finish review**.
- **The decisions carried from the earlier run** (which pages are contents, notes and index, and fixes to contents link text) get no card: there is nothing to decide. They keep the contents links' descriptions, which `apply.py` writes again on every run. The summary names them ("Carried from the earlier run, no action needed: contents pages (PDF 6–11)"), and they are applied as written.
- **What today's audit finds anywhere in the PDF.** These are not things the first run missed. Anything it fixed is in the file and doesn't come back. What comes back:
  - findings the pipeline can't fix, such as text that jumps back up a column on one page, or is read across the page's columns;
  - gaps across the whole PDF, such as no H1 or a figure with no alt text.

  When such a check card was marked seen with a note in the earlier review, the card shows that note ("Earlier Note") if the number of pages is unchanged. You still mark it seen yourself.
- **Record: Earlier Review**, at the end of the page, closed and read-only: the earlier run's decisions by kind, each with its page, value, status (approved, changed, applied as the AI wrote it, …) and the reviewer's note. It is there for reference; nothing in it is applied again.

**To change an earlier decision after the edit**, add it in the edited run with **Add a decision**: none of the earlier decisions is decided again there, so each one can be added.

Don't use `--reopen` on the earlier run for this: it rebuilds that run's PDF from the original and its work order, so the hand edit isn't in that result.

### OCR text approvals

When the PDF requires approval of its OCR text, an edited copy of the result requires it too (#224):

- **The pages that require approval** are the earlier run's, with their new page numbers when pages were added or removed. An added page requires approval as well. When the earlier run has no OCR text, or none of its OCR pages is left, an added page requires it only when it is a scan with an OCR layer.
- **An approval stays for each page whose text and picture the edit left alone,** with its name and day. "Not Approved" and "Sent to a Language Reader" stay in the same way.
- **A page whose text the edit changed requires a new approval,** and the review page says so. So does a page whose picture was replaced, one whose tags got other spoken text (Acrobat's "Actual Text"), and one that can't be compared with the earlier one. A picture that the editing program only saved again, smaller or compressed, keeps its approval. One replaced letter in a picture can be too small a change to be noticed: after editing a page's picture yourself, compare that page again.
- **An AI reading or a correction** counts as approved only when its page was approved in the earlier run and the edited PDF holds that text. A correction saved after the last Review again isn't in the PDF that was edited, so its page is open.

An edited copy of an edited copy follows the same rules, and so does a copy that was brought back before they were added. When such an older copy's earlier run is no longer there, its approval can't be checked. The copy says so, and one approval of its pages on the review page closes the requirement. A copy made from **The original PDF** isn't affected when it has no tags: intake looks at its OCR text itself. One that was tagged by hand follows the rules above.

## Seeing the link in review.html and summary.html

Once an edited PDF is brought back, two runs of the same PDF exist. The offline dashboards say which is which, so the wrong one isn't evaluated or shipped by mistake. The app's run page lists the same copies under Edited Copies, in its Run Actions panel. There the dashboard's own notes are hidden, so each copy is listed once; the file keeps them.

- **The earlier run's `review.html`** opens with an **Edited Copies** note, above "Ready to Ship?". It lists each copy brought back from it: who edited it, when, their note, and its state (finished, waiting for its review, not started, or its folder is no longer there). A finished copy links to its own `review.html`.
- **The copy's `review.html`** says "Made from a hand edit of" the earlier run, with a link to that run's dashboard.
- **A batch's `summary.html`** marks a PDF with an edited copy in its Status column ("Edited copy: handedit-… (finished)"). The copy itself is a run of its own, outside the batch folder.
- **The app's batch page** marks the same PDF in its dashboard's Status column. There a finished copy, or one waiting for its review, links to its run page in the app; see [The batch page](home-batches.md#the-batch-page).

The links are relative, so they work when the files are opened directly, and `summary.html`'s links work in the app too. The earlier run's pages are drawn again when the copy is brought back, when its review stops, and when it finishes.

**Move to Trash** in the app draws the linked pages again too, so a copy moved to the Trash reads "its folder is no longer there" on the earlier run's page, and the other way round. The note says the day it was drawn ("as of"): a folder moved or deleted outside the app shows only on the next rebuild (`report_html.py RUN_DIR`).

## Starting from the original

To edit the original instead of the remediated result:

- export it with `export RUN --original --pdf ORIGINAL.pdf`;
- bring it back with `import RUN EDITED.pdf --base original --base-pdf ORIGINAL.pdf …`.

The original is checked against `record.json` (`document.sha256`).

**In the app,** select **Bring back an edited PDF** and, under **Made From**, choose **The original PDF**. The app finds the original itself: the copy it keeps with the run, else a copy in the folder of original PDFs or of uploads. It uses a copy only when it is the file the run was made from.

If no such copy is found, the app says so before anything runs: put a copy in one of those folders and try again. **Edited Copies** on the run page, and the summary on the review page, say which PDF the edit was made from.

An editor's save gives every object another number, so the earlier run's decisions can't be found by number. They are matched to the edited PDF by what each one is about, at no cost and with no AI request:

| Decision about | Matched by |
|---|---|
| A figure (alt text, decoration, moved to the start) | The same picture, by a fingerprint of its image |
| A heading or paragraph (level, spoken text, decoration) | The same text, once in each PDF |
| A table, or a list that is not one | The same cell or item text, else the same place on the same page |

A match must be unique. A repeated text or picture is decided by its page only when that page is found again in the edited PDF as it was, and only one such item is left on it. Decisions by style (heading levels by style, the title, the language) are carried as they are.

What matches comes back as an ordinary card marked "Carried From the Earlier Run", in Check First, because a match is less certain than the AI's own answer. It is applied unless you change or reject it.

### When pages were added or removed

Decisions tied to a page (contents, notes and index pages, running-head rules, whole-page figures, section moves, orphan text) follow the pages. The pipeline works out which earlier page each edited page is by comparing each page's text and pictures, then moves the page numbers with it. A cover page added at the start, for example, moves every later page by one.

- **The page is found again as it was.** The decision is carried to its new page. The contents pages and their link fixes stay applied without a card, as they are when no page moved. Other decisions come back as cards marked with the page they moved from and to.
- **The page is paired only by its place.** Its text or pictures were edited, or the page looks like another that was kept or removed, or a page was added inside the range the decision covers. The decision comes back as a card to check, and the contents pages and their link fixes are no longer applied quietly.
- **The edit removed the page.** The decision is listed with that reason, and you decide it yourself.

A chapter label that was kept separate from its title is looked up by its words as well: the choice is carried only when the same label still stands directly above the same title, once on that page. Otherwise it is listed with the reason, also when no page was added or removed.

The summary says which pages were added or removed. Pages that were moved to another place by the edit are not followed: a moved page is read as removed and added. Of two pages the edit swapped, the one that stays in the longest run of pages in order is followed and the other is listed. An untagged PDF works the same way, with the pages compared between the two intake copies (tested on ilokano with an added page).

What matches nothing, for example a figure whose image you replaced, is listed in the summary with the reason, and you decide it yourself. If the earlier run's files can't be read, nothing is carried and the summary says why. An untagged original works the same way: intake tags the earlier run's file and the edited one, and the decisions are matched between those two. Use `--to pipeline` to have the AI decide the whole PDF again.

## Limits

- **Some tag changes are not listed.** Images, figure tags, text, reading order, tables, headings, removed tags, tag roles and list items are compared. Alt text changed on a figure whose image stayed the same, attributes other than a table cell's scope and spans, and form fields are not.
  A role change on a figure or a table cell is left to the figure and table lists, and how Acrobat nests list items is not checked beyond their text.
- **What is not listed still shows its effect.** The new run's audit, veraPDF and the review show it, and your `--note` says what you changed.
- **Image resolution is measured, not image quality.** The check reads the pixels stored in the PDF. An image that was enlarged before it went into the PDF passes, and heavy compression isn't judged. Scanned PDFs are left out, because intake already flags scans under 300 dpi (see [Intake](intake.md)). So are scanned pages that intake kept as figures (a plate, a map or a photo page), whole-page figures, images under an inch across and drawings that hold no image.
- **The app brings an edited PDF back for review only.** A new AI call (`--to pipeline`) and `--label` are terminal options. The app can start from the result or from the original, and it finds the original itself.
- **Pages are matched by what they hold.** Two identical pages (blank ones, say) cannot be told apart when one of them was removed, and a page whose text was rewritten is paired only when it still reads about the same. A large block of pages that all changed is not guessed. These come back as cards or in the list, never applied quietly.
- **Carrying by content is a best guess.** A decision follows a text or picture, so an edit that changes that text, or a decision about the same words in two places, is left to you. The OCR word readings, page readings and language parts of the earlier run are never carried.
- **Tables on scans and text pages a person approved are never carried** (#227). Each approval holds for the PDF it was given on. They are listed under "Not carried from the earlier run", with their pages: check whether the edited PDF still has them, and approve them again if they are offered.
- **Protected PDFs.** An edited file that is encrypted, with settings that restrict how it may be used, is refused (exit 3). Save it without the protection, then bring it back.
- **PDF 2.0.** An edited file saved as PDF 2.0 is refused (exit 3; see [Not supported yet: PDF 2.0](troubleshooting.md#not-supported-yet-pdf-20)).

## For developers

### Carrying decisions onto an edited original (#105)

`decide.py --no-model` calls `lib/carryover.py` when `hand_edit.json` has `base: original`. `pick_files` takes the earlier run's pipeline input from `reviews/basis.json` (only while its sha256 is the recorded one) and the file the new run's digest was made from.

`carry` matches each object-keyed entry of the parent's `record.json` `workorder` (`alt`, `retype`, `actual_text`, `tables`, `flatten`, `keep_lists`, `artifacts.elements`, `move_to_document_start`) with `handedit.figures` (image sha256) and `tagdiff.walk` (role and text without white space, cell text for tables; each element carries its `obj`).

The order goes through `workorder_check.check()` as usual, and what it drops is added to the not-carried list. `run.json` `carry` holds `items` (card id → how it matched and the page before and after), `keys` (style and page keys carried), `unsure_keys` (`sections` and `links` when a page was paired only by its place), `pages` (the page summary), `not_carried` and, when nothing could be matched, `why`.

`core.carry_marks` turns them into `context.carried_from_parent` and priority 1 on the cards and into the summary's list, and `report.py` words them in `review.md`'s "Edited by hand" section. `tools/handedit_case.py --base original` runs it on hawaii3, and on ilokano, an untagged PDF.

### Page alignment (#195)

`lib/pagemap.py` aligns the pages of the earlier PDF and the edited one. `fingerprints` takes each page's text without white space and its image sha256 values (from `handedit.read`), and `align` runs `difflib.SequenceMatcher` over them in page order. An equal block is `same`, except for a fingerprint repeated a different number of times in the two files, which is `place`.

A replaced block of equal length pairs page by page when the texts read alike (ratio of at least 0.6; pages with no text pair by their picture count); an unequal block pairs each earlier page with the most alike later one, in order, for blocks of at most 400 comparisons. Everything else is `added` or `removed`.

The same page count with every page keeping its number is the identity: every page is `same`, as before.

`shift` and `shift_range` return the new page or range with `same` or `place`, or the reason there is none. A range is `same` only when no page was added or removed inside it and every page is `same`. `shift_rule` moves the pages of a hiding rule: a range as `shift_range` does, and a list page by page. When the edit removed a listed page, the others are kept as `place`; with fewer than three left the rule is not carried, because two numbers would be read as a range (#227).

`lib/figuresleft.py` uses the same map, for an edited original and an edited result, to say on the "Figures and Tables Moved" card which figures a person left where they were read in the earlier version ([Figures the executor moves back](review-reading-order.md#figures-the-executor-moves-back-to-their-page)). `carryover.carry` uses the map for the page keys (`sections`, `toc`, `page_figures`, `adopt_orphans`, `move_section`, `artifacts.text_rules` and `untagged`, and `links`, which follows `sections`) and for the repeat tie-break, which accepts `same` pages only. `decide.py` leaves `sections` and `links` quiet unless they are in `unsure_keys`.

`handedit.changed` compares each edited page with its aligned earlier page, so an added page no longer makes every later figure look changed, and writes `page_map` (`before`, `after`, `added`, `removed`, `place`) to `hand_edit.json`; `core.carry_marks` and `report.py` word it. `--base output` still carries `sections` and `links` only when the page count is the same. `tools/handedit_case.py --base original --insert-page start|middle|end` checks it on hawaii3.

### What is recorded

| Where | What |
|---|---|
| `<new run>/_handedit/<edited file>` | A copy of the file you edited: the new run's source (`record.json` `document.sha256`). Your own file is never written to |
| `<new run>/_handedit/input.pdf` | Only when a figure's alt text was removed: what the run worked on (`document.pipeline_input`). `run_api.sh` uses it when the source PDF is in the run's `_handedit/` folder, comparing the two folders with links resolved. A relative `RUN_DIR` is made absolute first, so it is the same folder however it is written (#144) |
| `<new run>/_handedit/hand_edit.json`, and `record.json` `hand_edit` | The edit's record (see below) |
| `<new run>/_handedit/language_base.json` | The language check's reading of the earlier version, one fingerprint for each page and no text (#227). That version never changes, so it is read only the first time, and each later apply of a long book takes about half as long. A reading of another file, or by another version of the code, is made again |
| `<new run>/_handedit/ai_check.json` | The AI's check of the edit, when it was asked (#100): model, instructions, a fingerprint of what was sent, the reply, the answers cut to what was sent (`kept`), what was dropped, and what it cost (read it with `hecheck.total()`). Reused at no cost when the fingerprint matches |
| `<new run>/_handedit/ai_check_estimate.json` | The check's estimate (`handedit_check.py --dry-run`): what the app's Spend shows |
| `<parent run>/hand_edits.json` | `exports` (who, when, which file, its sha256, where it went) and `children` (each run made from an edit: its folder, who, the note, the edited sha256). The only record `handedit.py` writes in the parent run |
| `<parent run>/review.html`, and its batch's `summary.html` | Drawn again from `hand_edits.json` (`report_html.refresh_page`): after the import, when `run_api.sh` stops for review, and by the copy's `report.py` on its first finish (not on a re-apply). `webapp/trash.py` calls it for every run linked to one it moves. A previous version (`reviews/versions/`) is never drawn again |
| `review.md` and `review.html` | The "Edited by hand" section, and the wording of a run with no AI call (see below). `review.html` also carries the parent and copy notes; `review.md` doesn't change |

**The link's states** come from `lib/editlinks.py`, which both the app (`webapp/runs.py` `hand_edits`) and `report_html.py` read. `copies(R)` gives each child of `hand_edits.json` a state: `removed` (no folder), `finished` (`record.json`), `waiting for its review` (`workorder.ai.json` and no record) or `not started`. The app adds `being prepared` from its own jobs. `parent(R, rec)` reads `record.json` `hand_edit`, or `_handedit/hand_edit.json` before the first record. `editlinks.WORDS` holds each state's wording for both pages; a `run` that isn't a path (a damaged `hand_edits.json`) reads as removed.

**The links** are `os.path.relpath` from the page's folder; a previous version under `reviews/versions/` shows no note. `refresh_page` redraws a page under the run's record lock; a busy run is a note, never a failure.

On the app's run page, `webapp/panel.css` hides the notes (`.edits`, `.linked`) on any page that has the panel (`#pdfrem-panel`), because the panel draws the same list from `runs.hand_edits` (#146). They stay in the page as served and in the file; a previous result's page has no panel and no notes.

In the app, `summary.html` is served at `/batch/<label>/summary.html`, so a copy's `../../<name>/<label>/review.html` lands on `/<name>/<label>/review.html`, which the app redirects to that run's page.

**The app's batch page** gives each dashboard row an `edited` list (`webapp/batches.py` `dashboard`), taken from `runs.hand_edits` with the jobs the request already read, so its states and links match the run page. It is read on every check of the batch, outside the cache of the result columns: that cache is keyed on the PDF's own records, and neither `hand_edits.json` nor the copy's folder is among them (#145). `batch.js` escapes every value it prints.

**The OCR text approval** is worked out by `review/editedocr.py` when intake runs for the copy, and kept in the copy's `_intake/intake.json`: `taken_over` (`run`, `pages` that require approval, `gone` when the earlier run is no longer there), the earlier run's `ocr`, `ocr_layer_test`, `cjk_probe` and `language` with the copy's page numbers, and the verdicts under `review`. A page's text counts as unchanged when every character a reader gets from it, spoken text included, is the same in both results. A copy without `taken_over` is worked out each time it is read, and the blocks are stored with its next verdict or re-apply.

**The title and the language approval** are carried by `lib/carryover.py`. `title_part()` returns the title with `carry.title` (`title`, `reviewer`, `date`, `session`, and `source`: the earlier run and its result's sha256), which `run.json` keeps. `review/edited.py` puts it on the card (`approved_before`), and the first review of the copy starts with that choice, marked `carried`. The mark counts only on the card the run's own record proves, whatever a page sends. `review.json` lists the approval under `carried_approvals` with its reviewer, date, session and run. `language_takeover()` runs between `verify.py` and `report.py`: in `run_api.sh` for the first apply, and in `review_workorder.py` for each "Review again". It removes an approval taken over before, proves it again on the new PDF, and only then writes it. In the work order it leaves only a mark (`language_parts.taken_over_from`), in `workorder.json` and never in `workorder.ai.json`.

**The alt-text-only proof** comes from `lib/altonly.py`: `prove_alt_only(parent_pdf, child_pdf)` reads both PDFs from the root and compares everything a reader can use. That is the content of every page, the tags with all their entries, the index, links, forms, bookmarks, page labels, the title and the settings. It ignores only the alt text of Figure tags, the dates, the file's ID, and how the file is stored (object numbers, compression). A file that is encrypted, damaged or saved as another major PDF version is not proven. An index whose entries are out of order, or that names the wrong first or last entry, isn't proven either: a reader may not find an entry in it. `same` is true only when `reasons` is empty. The proof counts for the two files whose sha256s it names.

**The pipeline's own steps** can change more than the edit did, because they repair and tag what they find. So before the run stops for its review, `review/altapplied.py` applies the work order to the edited PDF once, to a file that is thrown away, and compares that result with the reviewed PDF. The answer is kept in `hand_edit.json` (`alt_only_applied`). The short review opens only when both comparisons find nothing but alt texts, and when every changed text belongs to one known figure: the only one with its picture on that page, read by its alt text. An edit that removes an alt text has the full review. The finished PDF is compared once more, and `review.md` has a row for it.

**`hand_edit.json`** holds:
- `by`, `when`, `note`, `to`, `base` (`output` or `original`) and `base_sha256`
- `parent`: the run, its result and original, with their sha256s
- `edited`: file, sha256, where it was given from; and `input`
- `pages`: before, after
- `pages_matched`: how many pages match the file it was made from, and out of how many; `confirmed_different`: true when a person brought back a PDF that did not match
- `figures_changed`: page and the alt text removed
- `alt_changed`: figures with the same image and another alt text (page, object, `before`, `after`, and `paired_by`: `image`, `order`, or `new` for a new tag on something the page already had), with `spoken_before` and `spoken_after` when its spoken text changed; `alt_unpaired`: pages where it isn't certain which figure changed, with every alt text before and after
- `alt_not_removed`: a figure that could not be found again, left as it was
- `alt_only_proof` (`same`, `reasons`, `checked`, `parent_sha256`, `edited_sha256`): whether nothing but the alt text of figures differs from the reviewed result (see above). Only for a copy of a result (`base: output`) that a person reviewed completely: nothing accepted without review, and no gap left open. `alt_only_applied`: the same after the pipeline's own steps
- `outside_figures`; `images_new`, `images_removed`
- `figures_lost`: page and the alt text the figure had
- `text_pages`: page, characters before and after, `heard_same`
- `tags_compared`: whether the tags were compared (`lib/tagdiff.py`, #101); when false, `tags_why` says why in words. A record made before #101 has neither, and nothing is said about tags
- `order_pages`: page, how many tags are read at a new place (`moved`), the first one's text. Order is compared over the whole PDF: the tags that hold content in both files, keyed by role and text (with white space taken out), are matched in order with `difflib.SequenceMatcher`, and those outside the matched runs moved
- `tables`: page and `change` (`structure`, with `rows`, `header_cells`, `scope_changed` and `cells_changed`; or `added` / `removed`). Tables are paired by their cells' text, then in order on the same page
- `headings`: page, `change` (`added`, `removed`, `level`), text, and `level` or `before` / `after`
- `tags_removed`: page, role, text and `now` (`untagged` or `artifact`): a base tag whose text no tag on that page holds any more, while the text is still drawn there. Figures are left out (`figures_lost`)
- `roles`: page, text (clipped), and the role `before` and `after`, as the tags read after the PDF's role map. Tags are paired by their text; a bare span inside a block tag counts as the block's role
- `lists`: page, `change` (`items`), the item counts `[before, after]` and the first item that differs
- `tags_rebuilt`: true when more than half of at least 20 text tags match nothing; the lists are then empty. Each list keeps at most 200 entries, with `<list>_total` beside it when it was cut

**Low-resolution figures** (#97): `lib/lowres.py` divides each image's stored pixel size (pdfplumber's `srcsize`) by its drawn size in inches, short side with short side, and takes a figure's lowest image of at least 72 pt on its long side, rounded to a whole ppi (an image made at 150 ppi can measure 149.9). Left out: scanned PDFs (`is_scan`), whole-page crops (`image_is_whole_page`) and page scans intake kept as figures (`kept_by_picture_test`, #128).

Figures under `LOW_PPI` (150) go into the digest as `low_resolution: [{obj, page, ppi}]`, with `low_resolution_rule`, both only when a figure is flagged: a PDF with none keeps a digest byte-identical to its earlier audits, so its older runs still pin.

`decide.py` removes both before sending, so the AI never sees them and its request is unchanged. `report.py` writes the CHECK row only when the list has entries (up to 20 figures named), and `review/items.py` puts `low_ppi` on the card of each listed figure.

**The AI check** (#100: `handedit_check.py`, built on `lib/hecheck.py` and the pieces of `lib/figpasses.py`):
- It sends the figures that have a card (`core.hand_edit_targets`, so the cards and the request always agree), each with its crop and its old alt text as context, and, for each page whose text reads differently, the old and new text around the change (at most 4,000 characters each, at most 12 pages) with an image of the page.
  - The instructions are `prompts/handedit_check_v3.md` (v3 added the reviewer's requests, an optional `concern` and a deferral's `obj`; v2 added the reading-order and table parts; v1 and v2 stay as a record). Alt text the parent's result already carries goes in as style examples.
- Reading order and tables (#103): for each page in `order_pages` (at most `ORDER_PAGES`, 8) it sends the page's tags in the new tree order (`lib/tagdiff.py` `page_order`: role, text clipped to 80 characters, `moved`, and `read_after` when a moved tag follows text of another page, so a section moved elsewhere shows even when each page reads as before) and `read_away`, the sections that `lib/readorder.py` (`out_of_order`, `read_late`) reads away from their printed place, with the page's image.
  - For each table in `tables` that changed or was added (at most `TABLES`, 8) it sends the new grid (`tagdiff.grid`: rows numbered from 0 as in the work order's `row_shapes`, `[TH Column] text`, spans, at most 30 rows) and the page.
  - Both are read again from the edited file and the one it started from, so a hand edit whose parent is gone says so and sends neither. A `tables` entry carries `index` (its place among the edited file's tables) since #103; an older record falls back to every table on its page.
- The reply keys are `order_checks` (`print_order`, `jumps`, `unsure`) and `table_checks` (`headers_right`, `headers_wrong`, `unsure`), each `{page, verdict, why}`. They are kept apart from the figure keys (`figpasses.scope` never sees them), a page that was not sent or a verdict of the other kind is dropped, and a page with two tables takes at most two answers. `core.hand_edit_ai` puts them in `he['order_checks']` and `he['table_checks']` for the summary.
- The reply is cut to what was sent (`figpasses.scope`, then the text verdicts), and an empty alt text is dropped. Answers are never work-order decisions: `core.hand_edit_ai` puts each into its card's default and marks it `suggested_by_ai` (a deferral goes to `he['ai_deferrals']`, information only), and `review_items.json` is updated after the check.
- An alt text added as the AI drafted it carries `ai_draft: approved` (or `changed`) in the work order, which `report.py` turns into the wording above. The `why` stays "added by … in review".
- Requests of the reviewer (#179): `hecheck.clean_asks` cleans them against the saved check (`alt`, `alt_long` and `reread`; the figure or page must have been sent, a second request for the same target is refused, the hint is cut to `HINT_CHARS` 300 on one line), and `plan(asks=…)` sends only those figures and pages (a page read again as a sharper picture: `SCALE_SHARP`, `SIDE_SHARP`) with a `REQUESTS FROM THE REVIEWER` block of the cleaned requests, whose fingerprint covers the hints.
  - `scope` keeps `concern` and `reads_as` (one line, at most 300 characters) and a deferral's `obj`, and in ask mode lists what was not answered (a decoration or a deferral for an asked figure, a missing reading, an `alt_long` answer with no "Long description: …", which is dropped).
  - `execute` then calls `_asked`: `merge` puts the new answers into the saved `kept`, a round is appended to `asks` (`{asks, outcome, cost_usd, worst_usd, unanswered, dropped, reply}`, shown by `summary` without the reply), and its charge is added to `earlier_cost_usd`, so `total()` counts it.
  - The check's `fingerprint` and `sent` stay, so the check is still reused at $0. A cut-off, unreadable or failed round leaves `kept` as it was. `answers` adds `concern`, `asked`, `why_deferred` and `unanswered`.
- The request's estimate is its own file, `_handedit/ai_ask_estimate.json` (with the requests, so `costs.handedit_estimate(ask=True)`'s fingerprint covers them), and the app writes the requests to `_handedit/ai_asks.json` for the job (`--asks`). `webapp/spend.py` `authorize('handedit_ask', …)` uses `authorize_handedit_check`: the posted requests must equal the estimate's own, or it answers `CHANGED`; in test mode the reply is `handedit_ask.txt`. The routes are `ai-ask-estimate` and `ai-ask`, the jobs `ai-estimate` and `spend` with `ask: true`, and `runs.asks_view` is what the panel's form reads. The panel keeps its picks in `askDraft`, not the DOM, and shows the button only when `askKey` of the picks equals the estimate's.
- The record: `hand_edit.ai_check` (model, instructions, date, cost, what was sent, `kept`), `ai_call.cost_usd` and `ai_call.hand_edit_check`, and `cost_total_usd`. The run is still `no_model`: the work order was a person's, so "AI Cost" reads "$0.02 (the AI's check of a hand edit; no AI request for the decisions)".
- The limits are the usual ones: `MAX_USD` for the request and `BOOK_MAX_USD` for the PDF, with the credit. The request goes through `lib/aisend.py`, so it has the one retry rule, and a second try needs room in the credit too. `lib/hecheck.py` `total()` is what it has cost: `cost_usd`, plus a charge that is not known at its worst case (`worst_usd`), plus an earlier check's (`earlier_cost_usd`). In the app only a `spend` job sends it (`webapp/spend.py` `authorize_handedit_check`, the routes `ai-estimate` and `ai-check`), bound to the estimate shown.
- What was approved goes with the job: `--pdf-sha256` (the edited copy, which must still be the one that was brought back), `--asks-sha256` (the file of requests) and `--plan` (the estimate's `fingerprint` of what would be sent). `webapp/stillapproved.py` compares the first two when the job's turn comes, and `handedit_check.py` compares all three at its start and the first two again right before the request (`lib/sendcheck.py` `hand_edit`). In the terminal, the copy is compared with the one that was there at the start.

**A run with no AI call** (`--to review`, no AI check):
- The run line says "no AI call", the AI cost is $0, and the sections say "in this run" instead of "by the AI".
- The Overview says "Decisions (no AI call)", and a review "started from an empty work order (no AI call)".
- On the run page and the review page, "the AI's decisions" becomes "the beginning" (**Start over from the beginning**).
- Before its first review, the run page says "The edited PDF is waiting for your review" instead of "The AI's decisions are waiting for your review" (#203).
- `record.json` has `run.no_model` and `ai_call.no_model`, and `cost_total_usd` is 0.
- The run page and the terminal say "AI Cost: none (no AI request: a PDF edited by hand)", and `run_api.sh` doesn't look up the credit left at OpenRouter.
