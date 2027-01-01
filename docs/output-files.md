---
title: Output files
parent: How it works
nav_order: 7
---

# What a run leaves in `runs/<name>/<run-label>/`

Each run writes its results to its own folder, beside `pipeline/`. This page lists every file there, who it is for, and what it holds. The remediated PDF, `review.md` and `review.html` are the three most people need; the [For developers](#for-developers) section describes the rest of the record in detail.

## The files

| File | For | What it is |
|---|---|---|
| `<original>_remediated.pdf` | everyone | The result. Run PAC 2026 on this. Named by `OUT` or the list of PDFs if you set one |
| `review.md` | the reviewer | The report: every check and every decision, as text (see [review.md](#reviewmd)) |
| `review.html` | the reviewer | The same report as an offline page: the main view for people (see [review.html](#reviewhtml)) |
| `record.json` | the archive | Everything vital about the run in one file (see [record.json](#recordjson)) |
| `reviews/` | a later review | What is needed to review the run again after code changes (see [The reviews folder](#the-reviews-folder)) |
| `release/` | the archive | The accessibility evaluation's results and each shipment (see [The release folder](#the-release-folder)) |
| `language_requests/` | the pipeline | The language step's requests as sent, local only: not removed with the working files (see [Language tags](languages.md)) |
| `_intake/intake.md` | a reviewer | Every run, tagged or not (unless `INTAKE=off`; a tagged PDF's status is "skipped"): the intake record in plain words (see [Intake files](#intake-files)) |
| `_intake/intake.json` | the archive | Every run, tagged or not (unless `INTAKE=off`): what intake measured and did (see [Intake files](#intake-files)) |
| `_intake/intake.pdf` | the pipeline | Untagged originals only, when intake changed anything: the OCR'd and auto-tagged copy the rest of the run worked on |
| `_intake/` other files | the pipeline | When they apply: `languages.json` (the OCR language question), `cjk_page_N.png` and `cjk_keep.json` (a CJK stop and its Keep), `old_ocr_layer.json.gz` (the layer a re-OCR replaced) |
| `_handedit/` | the archive | A run made from a PDF edited by hand only (see [Hand-edit files](#hand-edit-files)) |
| `hand_edits.json` | the archive | A run whose PDF was exported or edited by hand: each export and each run made from an edit (see [Editing the PDF by hand](hand-edits.md)) |
| `exports/` | a reviewer | `handedit.py export`'s copies, by default: edit these, never the result itself |

**The working files are deleted** once the report is written: the digest, figure crops, raw request and response, logs, the language step's and page readings' run files (`record.json` keeps their summaries as `language_run` and `page_reads`), and with `REVIEW=1` the review's page images, OCR word crops and files. `KEEP=1` keeps them all. They are rebuilt from the original in under a minute, and the crops are copies of the PDF's pages. A run that fails partway keeps its working files, so the failure can be diagnosed.

## review.md

`review.md` is the report as text. It holds:

- the automated checks, including exactly one H1 (with the pages when there are several), bookmarks present, every decision applied, and nothing deferred. A green row is evidence, not proof.
  - "Title and language set" is a CHECK when no title was set and the PDF keeps its own: the AI set none, or a person rejected the AI's. The kept title may be right. A person confirms it by setting it on the review page, the same words included.
- every alt text the AI wrote (before and after), and the ones it left alone
- heading levels and spoken heading text
- what was hidden as decoration
- reading-order moves
- what the AI deferred, and what the pipeline left for a person ("Deferred by the Pipeline"; runs made before 2026-12-24 say "Left for a Person by the Pipeline" or, before 2026-12-21, "Deferred by the executor")
- in a scanned book, the OCR words respelled, each with who read it ("AI", "AI, changed by a person" or "Added by a person"),
  and the forms that have no reading, the most frequent first (#224)
- anything not applied ("Decisions Not Applied"). The same refusal of one tag is listed once, even when two rules asked for it.
  A spoken text that was refused is named under "Spoken text not applied", apart from the ones that were set. One left
  out because a person corrected its words has its own line. When the AI's
  contents entry was refused but the pipeline built those pages' contents from their printed lines, its line says so
- lines for the words joined at a line-end hyphen (with those on scanned pages whose hyphen is marked as a soft hyphen) and the words split inside a line
- "Orphan Content Added to the Tag Tree": per page, how many untagged pieces of real text got a paragraph tag, and how the first begins. The text is
  read after the text it follows on the page. Where the page didn't settle that, it is read last on its page and the line ends with "place not
  clear" (or "place not clear for 1 of them"): listen to those pages first
- "Text the Original Left Outside the Tags (N pages)": one line per page the executor's first step tagged or left, with
  why (see [Text the original left outside the tags](work-order.md#text-the-original-left-outside-the-tags))
- "Pages the Audit Marked for a Person" (#227), when the audit marked something: likely printed tables with no table tag,
  headings that look like running heads, empty Note tags, tables whose column names need a look, page scans that hold
  several photographs under one description, pages of plain text kept as pictures, symbols drawn inside words with no text, what the AI was not shown of a long list,
  tables that look alike (the same first row and number of columns) but got different headers, and printed lines outside the page's edges that intake left hidden like a running head (see [Intake](intake.md#5-auto-tag)). Each is one check row and one item in "What Needs a Person", with every page and reason listed. A printed table says whether it can still be built on the review page, or why not. When the AI's answer is a saved one, the counts of a long list are those of today's checks, and the section says so. They are likely
  findings from where words and pictures stand, and nothing is changed because of them (`lib/auditrows.py`)
- "OCR Text to Check" (#227), when intake marked something in the PDF's own OCR text or in the new OCR text: pages printed
  sideways or upside down (with text in no order, or with little or no text), pages whose text is in pieces, note numbers that may be lost, characters that may still be missing
  (with a note where the language chosen for the reading may not fit the page), kana or Hangul that the language chosen does
  not cover, on pages that had no text,
  pages with Hawaiian beside its English, sample pages whose text may lack printed marks such as ā or ō, and what the checks did not cover (a language pack that is not installed, pages with little text whose direction of print was not checked, pages next to a page read again, pages read again but not compared with their image). Each is one
  check row and one item in "What Needs a Person", with every page and reason listed. Text read again replaces the old text,
  so an old finding about such a page is left out. Intake's own note on the same finding is then not repeated in
  `review.md`; it stays in `intake.json`. Runs whose intake came before a check have no row for it (`lib/intakerows.py`)
- "Reading order: no page in columns is read across them (1.3.2)" (#227): the pages printed in columns where text of one
  column comes after text of the column to its right. record.json's `verify.wcag_checks.reading_order.read_across` holds
  them (`page`, and `blocks`: how many blocks come late). A run made before this check says so.
  Beside it, `in_order` lists the pages in columns whose text is read down one column, then the next, with nothing left to
  doubt, and `in_doubt` the other pages in columns (they may still be right). Intake's "Column pages to check" leaves out the
  pages of `in_order`, and "Column pages put right later" names them (see [Intake](intake.md)); `intake.json` keeps its own list.
  An AI deferral about the reading order gets a sentence beside it ("In the finished PDF, the pipeline's check found …
  printed in columns and read down one column, then the next") when at least one page it names is in `in_order` and none is in
  doubt. The deferral still counts: a person decides
- when they apply: the OCR text a reviewer corrected, the pages the AI read (Hawaiian and CJK), figures at a low resolution, what a hand edit changed and which earlier decisions were carried onto it, and the language tags

It opens with an Overview (see [The Overview](#the-overview)).

## review.html

`review.html` is the main view for people. It sits beside `review.md`, which is the record and links to it. It is one offline file: no internet, no external scripts, and it reads in full without JavaScript. It quotes the PDF's text, like review.md, so it stays under `runs/`.

### What it shows, from the top

A PDF edited by hand and brought back starts with a note above "Ready to Ship?": on the earlier run, its **Edited Copies** and each one's state; on the copy, the run it was made from. Both link to the other's `review.html` (see [Editing the PDF by hand](hand-edits.md#seeing-the-link-in-reviewhtml-and-summaryhtml)).

The page has five parts, in this order (#223 (Report page: make the page cleaner and easier to read)):

1. **"Ready to Ship?"**, with the PDF's status (see ["Ready to ship?"](evaluation.md#ready-to-ship)) beside the
   heading, or under it on a narrow screen: green for Ready and Shipped, amber for Pending Evaluation, red for Not
   Ready and for a PDF that changed after its report was made, and gray for a previous version. It lists only the requirements already met, each with a check mark, under a tally ("3 of 5 requirements met"). On a Ready PDF the
   tally reads "All 5 requirements met" and the list stays open under it, with "The 5 Safety Checks" folded after it.
2. **"To-Do (N)"**: one step per requirement not yet met, the safety checks first. Each step gives the requirement and
   its value ("Safety Checks: Not Met"), the reason in gray, and what to do. The findings that belong to that
   requirement are listed under it, each with a "Details" link that opens the folded section at that very item. The
   intro states how many steps remain and how many findings need a person, naming each place that has any ("3 steps to
   complete before shipping; 10 findings need a person: 1 linked below, 9 under "Deferred"."). When the shipped PDF itself no longer
   meets a requirement, a warning takes the place of the steps' count (see [After shipping](shipping.md#after-shipping)). A failed safety step reads "Failed check: …" (the checks'
   names) and folds "The 5 Safety Checks" under it. Without JavaScript a link lands
   on the section. The steps are worked out when the page is built (lib/todo.py), never stored. Opened as a file, a step
   says where to go ("on this book's run page"); in the app it names the button it shows, and keeps the file's words
   when that button isn't there.
3. **"Accessibility Evaluation"**, once a result is recorded: a scorecard with a summary line per part, the failed checks
   and their notes, "Condition by Area" (what the automated checks found beside what a person recorded), and "View full
   results" in a pop-up (in place, in print). It starts folded (open in print): its heading carries the result
   ("Accessibility Evaluation: 2 Issues Noted") and opens it. The app's run page shows it too
   (see [In the report](evaluation.md#in-the-report)).
4. **"Deferred (N)"**: every other finding, in full, with its category, its source (below the category) and its pages.
   The rows are grouped by category, in the order of the category buttons; within a category, the automated checks come
   before what the AI deferred. (The code and the work order call a category a "topic".)
   A row says what is wrong, where and, unless the finding says it already, what to do, in gray under it. "All Pages" opens
   the whole list of pages when a row names only the first and the last; "and N more" says that more places follow in the details.
   Inside the sentence, a list of more than three pages is given as its number ("compare 48 pages against the scan"): "All Pages" names them, on
   paper too, and "Details" says what was found on each. When a sentence holds more than one list, "All Pages" has a line for
   each, with its own words ("5 areas tabular in part, unclear: …"). `review.md` has no such fold, so its rows keep every page.
   Two findings that say the same thing about the same pages are one row (#227, `lib/samerows.py`). It has a link to each
   ("Details" and, when both would read the same, "More Details").
   The source of a finding is one of five. An "i" beside "Show" explains the ones the PDF has (on hover, a click, a tap or
   from the keyboard; it needs JavaScript, so this list says the same):
   - **Automated Check:** an automated test identified an issue that requires human attention. Tests that could
     not be completed are also listed here.
   - **Deferred by the pipeline:** a repair or decision was left unresolved because it could not be safely carried out without
     human judgment. This includes words or running heads that were not found on their page.
   - **Deferred by the AI:** the AI could not confidently make a decision and provides its reason for deferring.
   - **Ship Condition:** a requirement under "Ready to Ship?" remains incomplete, such as the OCR text review.
   - **Safety:** the remediated PDF contains unintended changes from the source PDF, such as text or a picture that has
     moved, changed or disappeared on a page, or words lost or altered by mistake in the text read by screen readers.

   While the requirement they belong to is open, findings of the last two stand under "To-Do", so this list seldom shows them.
   A row can have two sources, for example "Automated Check" and "Deferred by the AI"; it then counts under each of them,
   so the counts by source can add up to more than the total, and the last line says how many rows do. A PDF whose findings
   have one source shows its name ("Source: Automated Check") in place of the "Show" list.
   Repeating pipeline findings (such as running heads that were not hidden, unmatched orphan rules, unclear header cells, or flagged language tags) group
   into one row that lists up to 5 items directly (with "and N more" linked to the section when there are more); the
   section heading, the "All (N)" button, the category counts, the by-source line and the screen-reader announcement all
   count listed findings, agreeing with `review.md` and `summary.html`. Above the table are a filter by source (whose
   options stay enabled with "(0)" when empty for the chosen category), a "Search" box (always shown; searching a grouped
   row shows its matching items directly and counts only matching items), and a row of category buttons: "All (N)" plus the
   ten categories, always shown with "(0)" when empty, and "Other (N)" shown only when findings land there (for example AI
   deferrals from older work orders):
   - **OCR and Text:** text layer quality, OCR readings, fonts, character mappings, split drop caps, garbled index text.
   - **Languages:** language tags, passages in another language, Han-only runs.
   - **Headings and Contents:** heading levels, split or repeated headings, bookmarks, contents pages and structure.
   - **Tables and Lists:** tables, lists, bibliography, index structure.
   - **Reading Order:** reading order, columns, sections out of order, tab order.
   - **Figures and Alt Text:** figures, alt text, low-resolution images, captions, full-page scans.
   - **Links:** links, destinations, link descriptions, nested links.
   - **Running Heads and Page Numbers** (stored topic name: `Page Furniture`): running heads, page numbers, off-page text.
   - **Tags and Structure:** empty tags, untagged content, pages with no tagged text, notes and endnotes, elements outside the document's main container, Form XObjects, tag nesting.
   - **Checks:** veraPDF as a whole, document metadata, a digest cut short, and review or check-level items.
   All three filters work together (ANDed); one visually hidden polite live region announces the count shown
   (debounced while typing). Its title has a green line beside it once this version's evaluation marks "What Needs a Person" as Pass
   ("Considered during the evaluation"), or an amber one on a Fail. The last line counts the deferred findings by source (and notes any findings
   under "To-Do"). Below the table, "Deferred by the AI and since answered by the pipeline, not
   counted (N)" lists the AI's items about contents pages that were built since, large first letters that were joined since
   and running heads that the pipeline's own rows list too, when nothing else is left in them for a person ([the rule](work-order.md#the-pipelines-own-structure-checks)). record.json keeps them in `glance.answered`,
   and the pages built or left in `apply.contents`. The endnotes built from their printed lines, or why they were left, are in
   `apply.note_lines` ([the step](work-order.md#endnotes-built-from-their-printed-lines)); for notes at the ends of chapters, one entry a
   section in `apply.note_lines.sections`, or in `apply.note_lines.chapter_notes.sections` when the AI also named a range.
5. **"Record"**, five folded rows, each with a one-line summary:
   - **Pages**: the page strip (see [The page strip](#the-page-strip)) and the same as a plain list. A page link
     anywhere on the page opens this row and pins that page.
   - **Summary**: veraPDF before → after (with "N newly failing" in orange, or "newly failing: not checked"), the AI
     decisions, and what was fixed automatically.
   - **Review of the AI's Decisions**: the sessions and who reviewed them.
   - **Details by Section**: every section of review.md, collapsible, in two columns on a wide screen.
   - **Run Record**: run details, costs, and software.

summary.html keeps its bars.

### The page strip

The strip has one cell per page of the PDF, shaded by its most serious issue. It is one Tab stop; the arrow keys move along it, and each page's issues are read out.

- **Preview:** hover or use the arrow keys. A preview has a dotted outline.
- **Pin:** click or press Enter. A pinned page has a solid outline, with a matching swatch before its details. While one is pinned, a preview shows on its own line below it.
- **Unpin:** click the pinned cell, click outside the strip, or press Escape.

"Pinned" and "Preview" are read out to screen readers, and pinning is announced.

Every page reference in the report ("PDF 152 (printed 143)") links to that page in the strip and pins it there. It shows what needs a person on that page and every section that mentions it, each linked to the exact item. A page reference counts only as a whole word: not "veraPDF 1.30.3" or "PDF 2.0".

A link written in review.md's text (`[text](address)`) becomes a link only to "#…", http:, https: or a relative path. Any other kind (javascript:, data:, mailto:, …) stays as the text it was. The strip's data (which sections mention each page) is written so that no text in it can end it early or hide the page's script (<, > and & as \u escapes).

### The printed page number

A page is cited with the printed number beside it when that differs: "PDF 152 (printed 143)". The number comes from the PDF's page labels. In some PDFs a label is wrong: the front matter of one book is labelled one ahead, so the page that prints "ix" has the label "x". `verify.py` therefore reads the number at the top or bottom of every page (`lib/pagenums.py`, `disputed()`):

- **The page prints another number**, and at least 3 pages within 12 pages count the same way at the same edge: the printed number is cited.
- **The page prints no number**, and the nearest page of the same run of labels that prints one contradicts its label: only "PDF 11" is cited. The number is never worked out from other pages.
- **Any other page** keeps its label.

`review.md`, `review.html`, the messages of `apply.py` and the review page use this. The labels in the PDF aren't changed, and nothing that finds pages, or decides about page numbers, uses the corrected ones. `verify.json` lists them in `page_numbers.disputed`, and `apply.py`'s log in `label_says`.

### Sections and their counts

A "Details in Section N" link opens the folded section at the very item, and outlines it until the next click elsewhere (one at a time).

Section badges count real entries only (table rows and list items), not notes such as "Not changed: …". A section title that ends in a count equal to its badge is shown without it in review.html; review.md keeps it.

**Items that need a person** are marked:
- an amber pill on the section with their number, read out as "N need(s) a person"
- an amber dot on each item, read out as "Needs a person". In a list it takes the bullet's place; in a table it comes before the first cell's text.
- a key above the sections: "● needs a person"

These follow the Overview's definition exactly, so the numbers add up to the Overview's count: automated checks marked CHECK (other than "Nothing deferred by the pipeline"), every deferral by the AI, and what the pipeline left, by kind and page. Findings that are one row on the "Deferred" list count once, in the section the row's first link opens; the item in the other section keeps its dot.

The veraPDF section says, in one sentence, how many WCAG rules failed before, by who can act on them (the AI, the pipeline, only a person), and how many after. review.md has it too.

### Colors and layout

- **The look:** each section is a card with a thin outline, and rounded corners. In light mode its title has a thin line under it; in dark mode it has a gray title bar. Links and the keyboard's outline are blue. The other colors are kept for meaning. Every color has words beside it.
- **Amber**, the page strip's "needs a person" color, marks what waits on a person (also "Pending Evaluation" and an evaluation's Fail), what veraPDF newly fails, and warnings: at least 4.5:1 as text and 3:1 as a dot, in light and dark mode.
- **Green** is for a requirement met, Ready and Shipped, and red for Not Ready and a failed safety check.
- **Category tags** in "Deferred" are soft gray pills like the item badges, and so is summary.html's "No". The source under each (Automated Check, Deferred by the pipeline, Deferred by the AI, Ship Condition) is in muted italics.
- **The "Safety" source** (and summary.html's failed safety tag) is in the page strip's red, because a failed safety check means the PDF may have been damaged. It is at least 4.5:1 in light and dark mode.
- **Tables:** status, number, rule-ID, page and header cells don't wrap; other text wraps between words only. On a narrow screen a table scrolls sideways in its box, which is then a Tab stop.
- **Search:** a section with 20 items or more has a search box. It hides the rows and list items without the words typed, and says how many are shown.

### Lists and quoted text

Lists are shown in full in both review.md and review.html. The pages with text a screen reader could not reach are written as collapsed ranges, each end linked in review.html. Only when even the ranges would be very long does it show the first 25 pages and "… and N more".

Quoted text from the PDF is an excerpt of about 100 characters, ending at a word boundary with "…". review.html has a "show full text" button at the end of each: it opens the whole paragraph in a block below the line and becomes "hide full text". Without JavaScript the whole text is simply shown. A section search that matches only the hidden full text opens it. Alt text, the AI's sentences and veraPDF's rule descriptions are never cut.

### WCAG only

review.html reports WCAG only. It leaves out:
- veraPDF's PDF/UA-only rules
- PDF/UA-only notes, such as a file's own claim of PDF/UA conformance, which is then not counted under "Needs a person"
- PDF/UA wording: a WCAG rule whose veraPDF description speaks of PDF/UA is shown by a WCAG name

review.md keeps them all as the record.

## The Overview

`review.md` opens with an "Overview" block (called "At a glance" in runs made before 2026-10-21), and `_intake/intake.md` with its own.

- **Status:** Not Ready, Pending Evaluation, Ready or Shipped. Each is followed by "· N issues noted" when its version's evaluation has Fails. See [The status](release.md#the-status).
- **Ready to ship?** Four requirements: **Work Order Approval**, **OCR Text Approval**, **Safety Checks** and **Accessibility Evaluation** (see [The four requirements](#the-four-requirements)).
- **Safety checks:** pages look the same, text unchanged, all content tagged or decoration, the tag-tree index points into the tree, every font readable. Each reads "OK ✔" or "FAILED ✘", never color alone; "all content tagged or decoration" can also read "NOT MET" (what is untagged is the input's own) or "NOT CHECKED" (a run made before the check compared the result with its input; see [Untagged content](work-order.md#untagged-content)).
- **Needs a person:** the AI's deferrals, plus what the pipeline left, plus CHECK rows (see [What "needs a person" counts](#what-needs-a-person-counts)).
- **AI decisions:** every entry in the work order that came from the AI. What the reviewer added is counted beside it: "3 in the work order · 1 added by the reviewer". Deferrals and the note to the reviewer are not decisions.
  - The language step's word forms are not in this count: they are decided under "Languages" on the review page and counted by the **Language Tags** requirement, and the line adds them after the count ("67 in the work order · 2,190 word forms under "Languages"").
  - The "N changed" figure leaves them out too.
  - The line reads "approved by NAME on DATE" once the review page has approved it. A run reported before this rule keeps its stored count until it is reported again.
- **Fixed automatically (no AI):** the executor's own fixes, by kind: links tied and described, note IDs, tag-tree index entries, standard tags un-remapped, empty tags, decorative lines, tab order, font maps, and others. There is no total, because several touch the same link.
- **Top issues:** safety failures first, then the ship conditions (OCR text, the review), CHECK rows, what the pipeline left and the AI's deferrals. review.md shows five and "… and N more"; the dashboard shows all of them. Each points to its review.md section.

**intake.md's Overview** gives the result, what needs a person, the OCR verdict, and "Is the existing text trustworthy?". That last part says how many sample pages were read by OCR and compared with the PDF's own text, the typical (median) match, the best and worst pages, and the pages over 5% and 15%, with how to read the numbers.

### The four requirements

Each line reads "- ✓ Name: Value (details)" when satisfied, else "- Name: Value (details)". A PDF is ready only when:

1. **Work Order Approval:** the work order was approved on the review page (`REVIEW=1`; see [Sign-off](review-finish.md#sign-off-when-a-pdf-is-ready-to-ship)).
2. **OCR Text Approval:** the OCR text was approved, when intake added OCR text, found the PDF's existing OCR layer doubtful, unusable or missing diacritics, or could not check it because no sample page could be scored. An unknown layer is not "not needed" (decided 2026-10-25). A PDF with no OCR text added and no flagged OCR layer shows "Not Applicable"; that includes a publisher's own OCR layer that the test checked and did not flag. An approval that names pages is for those pages only: the line reads "Not Completed", with the pages that still require approval, until every page that requires it is approved (#227, [The verdict](review-ocr.md#the-verdict)). Pages refused, or sent to a language reader, are named apart from the pages without a verdict. The run page works out this line, and its step under "To-Do", each time it opens, so an earlier run shows what is open now. After an approval the line stays unmet, with the pages, while something a person chose is not in the PDF: a correction, or an AI reading of a whole page that waits for the next "Finish review" or could not be attached (#227). It then still reads "Approved". It reads "Not Reviewed (approved by … on …, but …)" when the PDF holds text the approval doesn't cover: text changed after an approval from an earlier version, a reading no one confirmed, or a page whose approved reading has to be chosen again. review.md's row says the same ("not reviewed: approved by …, but …").
3. **Safety Checks:** the five safety checks are OK.
4. **Accessibility Evaluation:** both parts (PAC 2026 and the screen-reader test) are recorded for this version of the PDF (from 2026-11). A Fail never blocks: it is an issue noted. It reads "Not Completed" when neither part is recorded, and names the part that is missing when one is: "Not Completed (Screen-Reader Test not recorded)".

### What "needs a person" counts

- the AI's deferrals
- what the pipeline left, counted as listed (one per grouped finding, and all Han-only runs count 1)
  - the places whose language tag the pipeline did not place are one row on the "Deferred" list (#227). It counts each
    place, and the Overview says how many of the pipeline's findings they are ("1 deferred by the pipeline, including 1 language tag not placed"). The line above the "Deferred" list of review.html says the same
  - a decision of the AI that was left out or not applied, and pages that are read out of their order or far after their place, each have a row (#227)
  - lines hidden by the AI's rules that may be part of the text are one row (#227): "Lines hidden by the AI's rules that may be part of the text: 3 lines on 3 pages". When every
    such line is the label of a chapter or part, which the pipeline doesn't hide, the row reads "Chapter and part labels that screen readers read" instead (in older results "Chapter and part labels kept readable"). `hidden_odd` in
    the record holds the lines, `lines_kept` what a person chose. `hidden_lines` in the log of `apply.py` holds every line the rules hide, for the lists on the review page, and isn't copied to the record. Lines that intake hid are a row of their own ("Lines hidden by the automatic tagging that may be part of the text")
  - the Han-only item (text only in Han characters, which are used in Chinese and as kanji in Japanese and hanja in Korean, with no language tag) counts the runs still to decide on the review
    page's "Languages" section, or says the language step was not run. Its pages come from record.json's
    `apply.han_only_pages`: a dashboard rebuilt for a run made before that part of #176 shows the item with no pages.
- CHECK rows, leaving out "Nothing deferred by the pipeline" (which only points at that list) and check rows deduplicated into another listed finding (such as "Figures: none with empty or placeholder alt" when veraPDF 7.3-1 is listed, and executor "elements still outside the Document" when "One Document root" is listed)
  - "OCR words: every printed spelling attached" isn't counted when the pipeline's own items list everything it failed for: word forms not found in the page text, or not corrected in every place
    (#227). It stays a failing row and ends in 'listed and counted under "Deferred by the Pipeline"'. When it also failed for forms the AI never read, or a saved reply's readings weren't used, it counts, since nothing else lists those.
  - A row that reads "Not Checked" is not counted: the check could not say anything about this PDF, as for the contrast of a scanned book. Any result other than "OK" and "Not Checked" is counted (`needs_look` in `lib/glance.py`).
  - Text contrast adds one item at most, however many text styles its section lists (see [Text contrast](verapdf.md#text-contrast)).
  - A CHECK row whose work is reading the OCR text against the scan leaves the list once "OCR Text Approval" is approved for every page it names. An approval that names
    some pages closes only the rows whose pages are all among them, and a row on Hawaiian pages needs a person who reads Hawaiian
    ([Pages in Hawaiian](review-ocr.md#pages-in-hawaiian)). The row stays in review.md as CHECK.
- Findings that are one row on the "Deferred" list count once. When some have more than one source, the Overview says so ("2 findings have more than one
  source and are counted under each"), because the counts by source then add up to more than the total.

This gives `review.md`, `summary.html` and `review.html` the same "What Needs a Person" total. For a run made before a change in the counting, see [Older runs](#older-runs).

### When the Overview changes

An OCR text verdict or an evaluation result refreshes all of it, since "Ready to ship?" depends on them. The verdict is recorded on the review page or with `review_ocr.py`; evaluation results on the app's page or with `manual_checks.py`.

### Older runs

- When the way findings are counted changes, as when findings that say the same became one row (#227), the app counts an older run as today: on its report page, on its batch's page and in the "Overview" of its `review.md`. The files on disk keep their numbers until something is recorded for the run, or `manual_checks.py <run> --refresh` is used. "Ready to ship?", the status and the safety checks stay as they were.
- From 2026-11, review.md's headings are in Title Case ("## Automated Checks", "## For a Person to Check", "### 1. Intake: OCR and Auto-tagging"). Runs made before keep theirs, and every reader accepts both. Section anchors are lower case, so links do not change.
- The work-order row says "accepted without review" (the stored count is still `accepted_unreviewed`), and the OCR row names the review page's OCR Text section as well as `review_ocr.py`.
- From 2026-11, "**Ready to ship?**" stands alone, because the status carries the answer. It comes as `**Status:** …` above "**Ready to ship?**", never between it and its lines. Older runs keep "**Ready to ship?** Yes/No".
- Runs made on 2026-10-31 by the branch's first stage also listed "no WCAG rule newly failing (veraPDF)" as a safety check. From 2026-11 that is a finding at the top of the top issues, not a safety check.

## Batch and app files

A batch folder also holds `summary.md` and `summary.html`: one row per PDF (ready to ship, needs a person, AI decisions, safety, veraPDF WCAG rules before → after, cost, pages). Rows are sorted with the most work first, and can be sorted by any column; each PDF's name opens its `review.html`. A PDF with an edited copy says so in its Status column, linked to the copy's dashboard.

To rebuild the dashboards of a finished run or batch:

```bash
python3 report_html.py <run>
python3 report_html.py --summary <batch>
```

The app ([The app](app.md)) keeps its own files in `runs/.app/`, never in a run folder:
- `jobs/<id>.json` and `<id>.log`: each job's command, the environment it was given, its status and times, and its output
- `dispatch.lock`: the queue's lock
- `sha256-cache.json`: sha256s of the PDFs in `samples/`, by path, size and time, for finding a run's original
- `server.log`: errors in the app itself

## For developers

### record.json

`record.json` holds everything vital in one file:

- the source fingerprint, model, prompt version and tokens
- the cost: `cost_total_usd` is what this run spent on the work order, earlier attempts, page readings, the language step and the AI check of a hand edit, $0 for the work order when its reply was paid for elsewhere (`FROM=`, `REPLY=`) or in test mode. What the original request cost, when it is known, is in `ai_call`. A reply this folder paid for and read again keeps its cost.
- the AI request behind the work order (`ai_call`, see below)
- the full work order; what was applied, rejected and deferred; the verification results; and the AI's raw reply
- `review.md`'s content as data (`sections`, with `sections_version: 1`)

**`ai_call`** holds `cost_usd`, `cost_per_page_usd`, `model`, `prompt_file`, `prompt_sha256`, `date` and `reused`; `no_model` for a run with no work-order request, and `hand_edit_check` for a hand-edited run whose only AI request was its check. For a reused reply it is the original call's, also kept as `run.original_call` so a later re-apply still has it. The cost is `null` when none is kept anywhere; see `lib/origin.py`.

**`run.user_sha256`** (#227, 130b) is the first sixteen hex digits of the hash of the whole first work-order request without its system prompt: the digest text, every figure image and OCR word sheet as sent, and the words around them. It is written by a dry run too. Two runs of the same PDF from the same audit have the same `user_sha256` whatever their prompt (`run.prompt_file` and `run.prompt_sha256` tell the prompts apart), so a paired prompt test can check before paying that only the prompt differs.

**Other keys added since #22** (`report.py`):
- `apply.scan_hyphens`: the line-end hyphens replaced by soft hyphens in the hidden text of scanned pages. `written` lists each with its place, the hidden font and the font it had before; `way` is `soft_hyphen_font`, and absent in older records, whose hyphens have a mark instead ([Broken words on scanned pages](work-order.md#broken-words-on-scanned-pages)). `verify.scan_hyphens` is their check. Only when that check finds a problem does it hold `unproven_pages`: the pages whose soft hyphens could not be proven. They count as pages with changed text
- `likely_read`, on an entry of `apply.deferred` about a hiding rule that hid nothing: the pages where the finished PDF likely still has the line
- `apply.hyphens`, `apply.split_words`, `apply.spoken_text`, `apply.ocr_corrections`, `apply.page_readings`, `apply.language_parts`: what each of those steps did, word by word where it matters (complete lists, with no limit, since #227); `verify.hyphens`, `verify.split_words`, `verify.spoken_text` and `verify.ocr_text_rewritten` are their checks
- `apply.join_spaces`: the [spaces added to joined headings](work-order.md#spaces-in-joined-headings). `written` is the number of headings that got theirs; `left` lists each heading in which words still touch (`obj`, `page`, `why`). Each heading that got its spaces is also an entry of `apply.spoken_text.items` with `source: local` and `outcome: join_space`, so it is never counted as a decision of the AI. Absent when no joined heading needed a space
- `apply.decorative_captions`: the [captions of hidden decorative pictures](work-order.md#captions-of-hidden-decorative-pictures) that became paragraphs: `obj`, `page`, `figures` (the hidden pictures), `text`, and `label` (what the decision called the picture). Absent when there are none
- `apply.index_cleanup`: the entries of the tag-tree index that pointed at a tag no longer in the tree and were cleared, each with its number or ID. The reports only say how many there were and on which pages. Absent when there were none
- `apply.empty_tags_kept`: each empty tag that was kept because something still needs it: its type, its page when it has one, and the reason. The reports give the reason in plain words, with the page or the text that finds the tag. Absent when there are none
- `apply.rejected`, `apply.failed` and `validation_dropped`: the decisions that were not used. An entry has its page in `page`, or its pages in `pages`, when the audit or the work order gives one
- `verify.tree`: the tag tree's types and the counts of its faults. Beside a count, `<name>_pages` lists the pages it was found on, each once and in order, 50 at most. `<name>_pages_more` says how many further pages there are, and `<name>_unlocated` how many findings have no known page. Both are absent when they would be 0. Records made before these lists have the counts alone, and the reports then name no page
  - `nested_Link_in_Link_pages`: a link inside another link
  - `annotations_unresolved_pages`: a link area or another annotation that no tag holds, or whose index entry names another tag. `annotations_unresolved_nonlink` says how many of them are not links, such as a drawn line
  - `annotations_without_Contents_pages`: an annotation without a description
  - `content_mcids_not_in_tree_pages`: marked text that no tag reaches
  - `stale_OBJRs_pages`: a tag that names an annotation that no page lists any more. A tag that names a picture or a reused drawing is not counted
  - `parenttree_missing_pages`, `parenttree_mismatched_pages`: marked text whose entry in the tag tree's index is missing, or names another tag
- `verify.contrast` (#226): the text contrast check (`schema` "contrast/1"). `state` is `passes`, `below_limit`, `cant_tell` or `not_measurable`; `below_limit` and `cant_tell` list each text style with its colors, ratio, limit, pages and an example; `pages.not_measurable` lists the pages not measured by reason; `pages.printed_only` lists the measured pages that are mostly pictures; `not_listed` counts separators and stray letters. A check that did not finish holds only `schema` and `not_run` (the reason). Runs made before the check have no such key. `lib/contrast.py` reads it
- `apply.page_numbers` (#227): the page numbers that a page-number rule missed and the book confirms: which were hidden, who approved them, and which were left and why, and the numbers no rule names, each with its `group` ([the keys](work-order.md#text-rules)). `review.md` lists them by page beside the hiding rules
- `run.carry` and `run.carried_from_parent`: the decisions carried onto an edited original (#105, #195), with those not carried and why
- `page_reads`, `language_run`, `language_status`, `language_review`: the page readings and the language step, without the PDF's text. When a retry with another model kept finished page readings, `page_reads.model` is the model of the last request and `page_reads.earlier_models` names the others (for each kind of page in `page_reads.models` when CJK pages were read); each entry in `pages` has its own `model`. `prompt_sha256` and `earlier_prompts` do the same for readings kept from an earlier version of the prompt. `language_run` names the models the same way with its finished requests: `model`, `earlier_models`, and each entry in `requests` with its own `model`. `language_run.older_answers` holds the answers of an earlier try for word forms the last one brought no answer for, each with its model and prompt
- `ai_outcome`, `ai_override`: whether the AI steps finished (#151)
- `timing_seconds`, `timing_peak_gb`, `environment`: time, memory and the versions used

**`saved_steps`** is the seal on the AI's answers (`lib/replay.py`, `lib/replayevidence.py`): the sha256 of the original and of the pipeline input, the settings the AI steps ran with, and short hashes of everything the AI was shown: each entry of the digest, each picture (the file and its pixels; a replay compares the pixels when `pixel_version` is 2, else the file), the pages chosen for reading and which part of each Hawaiian page its reading is for (`selection.scopes`: `whole`, or one hash for each passage), the language candidates and the full text. It holds hashes only, no text from the PDF. `evidence` is the hash of the answers themselves; a record whose answers were edited afterward is refused as a source. A replay passes on the first run's seal, never one of its own. `legacy: true` means the answers were saved without a record of what the AI was shown.

**`replay`** is there for a run made from a saved reply (`REPLY=`, `FROM=`):
- `mode`: `exact` or `compare` ([what they mean](batch-runs.md#exact-replays-and-comparisons))
- `lineage`: `sealed`, `legacy` (saved before seals existed) or `manual` (a reply written by hand)
- `changes`: the parts of the audit that differ, each with what `changed`, is `gone` or is `new`
- `images`, `figures`, `pages`, `language.forms`: every item that isn't the same, with its `status` and `why`
- `workorder`: whether the work order's answer is `same`, `frozen` or `unbound`, with `not_used`: the decisions accepted then and refused now
- `complete`: `false` when an answer was left out, or something has no answer

A page reading that a comparison left out stays in `page_reads` with `finish: not_used` and its text in `unused_text`, so a later rerun still has it. A reading used for another part of its page than when it was saved (`rescoped`) keeps the first part in `saved_scope`, and its `passages` are the ones used in this run.

**`sections`** holds every line of every section as an item: its id, its kind (paragraph, list item, table row), its pages where known, and the parts that only PDF/UA requires. `review.md` and `review.html` are both drawn from it. The whole texts that review.html's "show full text" opens are kept in `sections`, `full`.

`apply.py` accepts `record.json` in place of a work order, to re-apply a run.

**The Overview's numbers** are computed once (`lib/glance.py`; for intake, `intake.py`) and kept in `record.json` as `glance`. Intake's are in `intake.json`, and so in `record.json` under `intake`. That way review.md, review.html and summary.html always agree.

**Refreshing after a verdict.** The OCR verdict goes through `review/ocr.py`, and evaluation results through `review/manual.py`. Each changes the OCR row in `record.json`'s `sections`, recomputes the glance, and draws `review.md` and `review.html` again. For a run made before `sections` existed (no `sections_version`), it edits `review.md`'s text instead, and `report_html.py` reads `review.md` to build the dashboard.

### Reviewed runs in record.json

Reviewed runs only. `review.md` adds a checks row and a "Work Order Reviewed by a Person" section, and `record.json` adds:

- `review.workorder`: who reviewed the work order, when, and every change from the AI's version
- `review.session`: the session this result comes from
- `review.sessions` and `review.decisions`: the sessions, and each decision's review status, including the review page's reading-order checks (`reading_order:*`), marked seen with the reviewer's note
- `review.workorder.approvals`, when tables or text pages on scans were offered (#227): how many, the pages approved with the name and date, and the pages left alone. `apply.tables_from_scans` and `apply.text_pages` say what was then done or refused
- `apply.figure_moves`, `apply.figures_kept` and `apply.figures_left` (#227): the figures and tables that went back to their page, the ones a person left where they are (with the name), and the ones the step left, with why (also a move that a person rejected, and one that was not listed on the review page)
- `review.run_id`: the run's id from `reviews/basis.json`, also the review page's browser-draft key
- `review.run`: the run folder relative to `pipeline/`, for the reopen command
- `workorder_ai`: the AI's version, kept on every reviewed run whether or not the reviewer changed anything (before 2026-10-27, only when something changed)
- `review.pending`: set while a later session is finished but not applied (`session`, `status`, `since`, `reviewer`). Its "Work Order Approval" is then "Not Approved (Session N is finished but not applied)", so the PDF is Not Ready. It goes when that session is applied.

See [Reviewing the work order](review-step.md).

### The reviews folder

Every run keeps `reviews/`, so the run can be reviewed again after code changes:

- `basis.json`: the run id, the input PDF's path and sha256, the digest's fingerprint, and the AI order's sha256
- `heading_list.json`: the current result's headings in reading order, for the check of the levels while it is reviewed again (#227)
- `_audit/`, which holds:
  - `digest.json` (46–355 KB in the 19 test books). When a very long book's request had no room for all of it, this is what was sent, with the headings, lists, likely headings and pages left out named under keys the AI doesn't get (see [Long books](digest.md#long-books-everything-is-shown-when-it-fits)). Its `low_resolution` list (figures under 150 ppi) is for the report and the review page only; the AI never sees it (see [Editing the PDF by hand](hand-edits.md#for-developers))
  - `fulltext.json`: the whole texts review.md quotes, the reading order and each table's cell layout for the review page, local only, 4–186 KB
  - the OCR word sheets of a scanned PDF
  - for some scanned PDFs, `table_offers.json` and `text_pages.json`: tables and text pages a person can approve, local only (see [The digest](digest.md#tables-offered-for-approval)). Runs audited earlier don't have them, and nothing is offered there
  - for a reviewed run, or a run applied from the AI's own decisions with the figure step on (#93), `dryrun.json` (below)
  - `language_contexts.json`: the words around each language form, for the Languages section (see [Language tags](languages.md))
  - for a reviewed run, `lang_untaggable.json`: the places of each language form that can't take a tag, for the Languages section. It is used again while the PDFs, the decisions and the code are the same
  - never the figure crops

**`dryrun.json`** records the text read late (`late_texts`, [Work order](work-order.md#text-that-a-person-moves)) and the figure moves a trial run of `apply.py` found at the review stop (a reviewed run; each with the words before and after its place, for the review page's rows), or that the run's own apply made (a run applied from the AI's own decisions with the figure step on, #93), and what it did with the AI's section move (`section_move`: made, with where, or refused, with why). `page_readings` (#227) holds what the AI's readings of Chinese, Japanese and Korean pages replaced, as in the apply log: the review page's preview of replaced OCR words comes from it ([OCR review](review-ocr.md)). `hidden_odd`, `page_numbers` and `hidden_lines` (#227) are the lines and numbers that the cards of the hiding rules show. It carries the fingerprint of what it depended on (`key`: the input PDF's sha256, the order's, the code's, the package versions and the settings), so a later review reuses it while that still matches.

Reviewed runs also keep:
- `workorder.ai.json`
- `sessions/NNN.json` and `NNN.workorder.json`: each review session and the order it applied
- `versions/<id>/`: each previous result (PDF, record.json, review.md, review.html), never edited except a "replaced by" note on review.html

The top level always holds the current result. See [Reviewing again](review-again.md#reviewing-again).

### The release folder

`release/` is never moved by a re-apply. It holds:

- `checks.json`: the accessibility evaluation's results
- `drafts.json`: the evaluation page's unfinished answers, never counted and never mirrored into record.json
- `removed.json`: the previous versions whose PDF "Clean up space" took (version, sha256, size, who, when)
- `shipped.json` and `shipped/NNN/`: each shipment. That is the PDF copy, review.md and review.html as shipped, the evaluation results, a read-me, and record.json for the archive only (never served or zipped).

See [Accessibility evaluation and release](release.md).

### Intake files

`intake.json` and `intake.md` are written for every run unless `INTAKE=off`, tagged or not: a tagged PDF's intake has the status "skipped". `intake.pdf` is written for untagged originals only, when intake changed anything.

**`_intake/intake.json`** records what intake measured and did: page triage, text-layer test scores, OCR language, OCR pages, tool versions and every check. It also holds:
- `tag_tree` for a placeholder tag tree, with the publisher's alt text it held
- `ocr_layer_test` for an existing OCR layer on scanned pages; its `layer_pages` lists every page that has that layer (#227), the pages an approval is asked for when the layer is flagged
- `spreads` for pages holding two printed pages
- `hidden_lines` for lines of the text that the auto-tagger marked as decoration (see [Intake](intake.md#5-auto-tag))
- `ocr.no_text_kept` for the scanned pages whose OCR text was not kept (#227): the two files below with their hashes, and per page the number of words and text pieces, and how many Chinese, Japanese or Korean characters the check saw (none: the check did not read the page). `failed` and `error` instead of the files: why they could not be written

It is also in `record.json` under `intake`.

**`_intake/intake.md`** is the intake record in plain words: status, pages OCR'd, picture pages, CHECKs and notes with their pages, and the OCR review verdict. It is written for every outcome, also by `intake.py <pdf> <dir>` on its own and by `--plan-only`.

**`_intake/no_text_kept.pdf`** and **`no_text_kept.json`** (#227) hold what OCR read on those pages: the invisible text without the page images, and the words with their places.

**Text that is put back.** `apply.py` and `verify.py` add the text that a person asked for to a temporary copy of `intake.pdf`, read that copy, and delete it at the end (`lib/prepinput.py`). `intake.pdf` itself is never changed. The copy is the same file with the changes after its end, so every tag keeps its number and the work order still fits. Each page with text put back is drawn and compared with the original first; a page that looks different is refused and listed. `log.json`'s `restored_text` names the pages, and `verify.py` checks that all of the text is in the result.

**`_intake/intake.pdf`** is kept so `FROM=` reruns apply saved replies to the very same file.

### Hand-edit files

A run made from a PDF edited by hand (`handedit.py import`) keeps in `_handedit/`:
- a copy of the edited file: the run's source
- `input.pdf`: the same with the old alt text removed from each figure whose image changed. This is what the run worked on.
- `hand_edit.json`: the link to the run it came from, who, when, the note, and both sha256s. It is also in `record.json` as `hand_edit`.
- `ai_check.json`, and `ai_check_estimate.json` before it (for a reviewer's later requests, `ai_asks.json` and `ai_ask_estimate.json`, and one round of `asks` in `ai_check.json` for each): the AI's check of the edit, when it was asked (see [Asking the AI to check the edit](hand-edits.md#asking-the-ai-to-check-the-edit)). Its answers and cost are also in `record.json` as `hand_edit.ai_check`, with what was sent: the figures, and the pages of changed text, reading order and tables.

`hand_edits.json` lists each export (who, when, sha256, where to) and each run made from an edit. See [Editing the PDF by hand](hand-edits.md).

### `record.json` figure requests (PDFs with more than 100 images)

Only when the run made figure requests ("Figure requests" in [Files](files.md)). A single-request run has none of these keys, except where a row says so.

| Field | What it is |
|---|---|
| `run.usage`, `cost_total_usd` | The sum of every request: the first, the figure requests and their retries. With several requests, `run.usage.cost_usd` is rounded up to a millionth of a dollar, so it can be some millionths more than what was charged and never less. `cost_total_usd` adds up the work order's charges as they were, and the other steps' and earlier attempts' amounts as they were saved, which may be rounded up |
| `run.passes` | One entry per request (see [run.passes](#runpasses)) |
| `run.figure_passes` | The figure requests as a whole (see [run.figure_passes](#runfigure_passes)) |
| `run.estimate.passes` | Each request's images, input tokens and worst case. `worst_case_total_usd` is the most they can cost together, rounded up to four decimal places: the "Max Estimated Cost" shown, which a retry after a cut-off doesn't change. `book_cap_usd` is the limit per PDF |
| `run.estimate.worst_case_exact_usd` | In every paid run, also one with a single request. A run that reads its own paid answer again keeps the estimate it was sent with; one that uses a saved answer from elsewhere (`FROM=`, `REPLY=`) has no paid estimate, so this field is absent. It is the same amount in millionths of a dollar, before it is rounded up for `worst_case_total_usd`. The limit per PDF, the batch limit and the credit are checked against this one. An estimate from before this field was kept has only `worst_case_total_usd`, which is then used instead |
| `run.estimate.expected` | A paid run only, with the same exceptions as `worst_case_exact_usd`: the "Expected Cost" shown before sending (`usd`, `low`, `high`, `basis` with `calls` and `books`), or `none` with the reason. Left out of the estimate's fingerprint, like the credit |
| `raw_reply_passes` | The saved form of the figure requests (see [raw_reply_passes](#raw_reply_passes)) |
| `ai_call.calls`, `ai_call.figure_prompt_file` | How many requests the cost covers, and the figure requests' prompt (`lib/origin.py`) |
| `earlier_attempts` entries with `pass` and `stopped` | The requests of a run that was stopped while its figure requests were being sent (see [earlier_attempts](#earlier_attempts)) |
| `run.own_reply` | `true` when the saved reply was this folder's own paid `response.json`, read again (see [run.own_reply](#runown_reply)) |
| `run.saved_form` | `work order` when the saved reply was a work order as plain JSON (see [Saved replies](batch-runs.md#saved-replies)); absent otherwise |
| `run.saved_source` | Only with `run.saved_form`: `this PDF` when that work order named this PDF (`source.sha256`), `not named` when it named none, so nothing could be checked. The record's `workorder.source` then has `named_by_saved_file: false` |

#### run.first_request

Only when the work-order request was sent twice, because the first try brought nothing that can be used ([When the first request fails](options.md#when-the-first-request-fails)). Any run can have it, also one with a single request.
- `attempt`: 2
- `tries`: one entry for each try, with `attempt`, `outcome` (`done`, `reply`, `lost`, `unsent` or `refused`), `seconds`, `why`, the error's `code`, and `cost_usd` or `worst_usd` when it was or may have been charged

The try that isn't the run's reply stands in `earlier_attempts` when it was or may have been charged, so each charge counts once.

#### run.passes

One entry per request:
- `pass`: `"1"`, `"2"`, …, or `"probe"`
- its images, `usage` and `seconds`
- for a figure request: its figures (`objs`: `[obj, page, width, height]`), each call (`calls`: retries included, with its `max_tokens`, the error when there was one, and `doubled` on a retry with twice the room), and `outcome` (`done` or `failed`, with `reason`)

The first request's entry carries the note it was given (`note`: version and hash). The probe's carries `overlap`: each figure's alt text from the first request and from the probe.

#### run.figure_passes

- `requests`, and `figures`: how many went to figure requests
- `prompt_file` and `prompt_sha256` (`figures_v5.md`; `figures_v4.md` in v16 runs, `figures_v3.md` in v13–v15 runs, `figures_v2.md` in v12 runs, `figures_v1.md` before v12), and `note`
- `state`: `calling` while they are sent, `merged` when done
- `fingerprint`: of the saved split
- `cut_off_retries`: each request sent again with twice the room after a cut-off (`pass`, `max_tokens`, `cost_usd`, `outcome`)
- `failed` (`{request: reason}`), or on a replay `stale`: requests whose saved answers were written for a different figure list

With additional requests alone, `run.figure_passes` is there too, with `requests: 0` and `figures: 0`, because its `state` and `in_flight` cover every later request.

#### run.more_passes

Only when the run made [additional requests](digest.md#additional-requests) (#227). Their entries in `run.passes` carry `kind` (`tables`, `lists`, `headings`, `heading_candidates`, `ocr_words` or `unowned_content`).
- `requests`, and `items`: how many of each kind they asked about
- `prompt_file`, `prompt_sha256` and `note`
- `failed`: each request that didn't finish, or whose answer couldn't be used, with its kind, the reason and the number of items; `stale`: on a replay, the requests with items that have changed since
- `tables`: how many tables the book has (`total`), and how many the AI `decided`, `deferred`, answered in a way that doesn't fit the table (`refused`) or left without a decision (`undecided`). The four add up to the total, and every table but the decided ones is listed for a reviewer

- `headings_again`: the one request about headings the answer left out (`pass`, `headings`, `outcome` and, when the AI left some to a person, `deferred`)

`run.ocr_words.in_additional_requests` is the number of word forms they asked about, and `list_additional` names those that were read.

`run.headings_left` holds the object numbers of the headings that no decision names after every request. It is there only when the answer was made with `workorder_v20.md` or later, and is empty when all are named. See [Headings the answer leaves out](digest.md#headings-the-answer-leaves-out).

`run.blank_pictures` lists the white pictures that were not sent to the AI (`pictures`: object number, page, width and height) and the check that proved them (`proof`). See [Blank pictures](digest.md#blank-pictures).

`apply.joined` lists each label or subtitle read with its title (`page`, `text`, `into`, and `reads`: what the heading says then), and `apply.flattened_captions` each caption that became a paragraph with no decision of its own (`obj`, `page`, `text`). `apply.caption_levels` lists the captions whose level the pipeline set: those that `kept` it in the finished PDF (`obj`, `page`, `type`) and those that were `reverted` to the AI's level, because the new one would skip a heading level there (`obj`, `page`, `was`, `now`). `apply.retyped_since` lists each tag with a `retype` that has another type in the finished PDF, because the decision was refused or a later step changed the tag (`obj`, `type`: the decision's, `now`: the PDF's). `review.md` shows the PDF's type under "After".

#### raw_reply_passes

The saved form (format `figure-passes/1`): the first request's figures and sheets, the note, and each figure request's figures, fingerprint, answer and call. Additional requests stand under `more`, each with a fingerprint of every item, so an item that changed counts as not answered. A replay uses it as recorded. `FROM=`, `regression.py --seed` and `--replay-to` write it beside the reply as `reply.txt.passes.json`, with `figure_passes` in the reply's meta.

#### earlier_attempts

For a work-order request that was sent twice: the other try, when it was or may have been charged.

For a run stopped while its figure requests were being sent: each request's cost, and the one in flight with `cost_usd: null`, because its charge is not known.

`worst_usd`, on that entry and on a request with a timed-out call, is the worst case of the charge not known. It counts toward the PDF's limit on the next attempt, never in the cost shown.

When the in-flight call was a retry, what its request had already been charged is a row of its own, with `cost_usd` known and, after a cut-off, `finish_reason: length`. A request with a cut-off among its calls is logged with `finish_reason: length`.

#### run.own_reply

`true` when the saved reply was this folder's own paid `response.json`, read again after a later step failed or after it couldn't be read. It is decided when the reply is read, and stored, so moving or copying the folder doesn't change it. The money counts as this run's everywhere the cost is shown, and the estimate shown before it is kept.

It is absent on `FROM=` reruns, test-mode replies and a reply from another folder, which cost nothing here. review.md stays as for any reused reply.

### `record.json` `run.ocr_words` (scanned PDFs with OCR words)

Only when the audit lists OCR-word forms ([OCR words](ocr-words.md)); other PDFs have just the counts.

| Field | What it is |
|---|---|
| `forms`, `sent`, `sheets`, `not_sent`, `not_found_by_audit` | Today's audit: forms listed, forms whose word sheet was sent, sheets, forms over the image limit, forms past the audit's cap |
| `fingerprint` | A hash of today's list of sent forms (id and form) |
| `list` | That list itself, `{id: form}` (from 2026-10-27), so a later change could re-match a reply's readings by form |
| `reply_fingerprint`, `reply_read`, `reply_list` | A reused reply only (`REPLY=`, `FROM=`, the regression test): the fingerprint, size and list of the word list the reply was written for, as far as they were recorded with it. None for replies made before the fingerprint; `reply_read` comes from the earlier record's `sent` |
| `reply_check` | A reused reply only: `same list` (its readings are used), or `list changed` / `no fingerprint` followed by `: readings dropped` or `: the reply gave no readings` |
| `reply_check_why` | The reason in words, e.g. "the word list changed since (4 forms then, 8 now)"; review.md quotes it |
| `reply_readings_dropped` | How many readings were not used |
