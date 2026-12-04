---
title: The OCR text
parent: Reviewing the work order
grand_parent: Review and ship
nav_order: 5
---

# The OCR text on the review page

When a PDF's text came from OCR, a reviewer approves that text, or not, on the review page, and can correct the text of a page where it differs from the scan. This page explains what the OCR Text section shows, how its verdict is recorded, and how a correction is made and attached. Internals are at the end, under [For developers](#for-developers).

## The OCR text

A PDF whose OCR text needs a reviewer's approval has an **OCR Text** section on the review page, after **Session Notes**. That happens when intake added OCR text, or flagged the PDF's existing OCR layer (doubtful, unusable, missing diacritics, or not checked).

Approving it is part of "Ready to ship?", because a person must approve AI and OCR output before it ships. The text is shown as OCR read it. Where a page's text differs from its image, the reviewer can type the page's text as the scan prints it ([Correcting a page's text](#correcting-a-pages-text)): screen readers then read the person's text, and the OCR text itself and the page image stay as they are. The verdict approves or rejects the text with its corrections.

### What the section shows

**In plain words.** The section is for library staff, so it names no files, codes or tools. The opening lines say what intake did ("During intake, OCR added text to 6 pages, read as Chinese (Traditional) and English. PDF 1 is a picture with no text."), with the languages named from OCR_LANG as on the **I can read …** box. Or they say what the check of the PDF's own OCR text found. Examples in a finding follow "ex.".

**Accent marks the PDF's own OCR text lacks (#71).** When intake found the existing OCR layer missing the accent marks a new
OCR reading sees, a sentence after the opening lines says how many, on how many sample pages, and links to each page
that lacks them (a link opens **Pages** first). For example: "On the 6 sample pages checked during intake, a new OCR
reading found 222 letters with accent marks (ex. ā, ǐ), and the book's OCR text has none of them." With some marks in
the text it says "about 94 of every 100 … are missing (222 found, 14 in the text)". It ends by asking for the text to be
corrected before it is approved, with **Not Approved** or **Sent to a Language Reader** until then. The count is an
estimate: the new reading finds marks only roughly, and only on the sample pages. review.md's "OCR text reviewed by a
person" row says the same. How the text can be corrected: [What OCR words fix, and what they only report](ocr-words.md#what-ocr-words-fix-and-what-they-only-report).

**Each page listed** shows the page image next to its text, as it is in the PDF the run worked on. Pages listed are every page intake added OCR text to, or, for a flagged layer, the pages the layer test scored. Under each are intake's findings for that page:
- words read by OCR
- words and symbols that look like junk ("33 of 374 words and symbols look like junk (9%), ex. TC# ® * MR & #1")
- Chinese, Japanese or Korean characters, text set vertically, two printed pages on one PDF page
- for a flagged layer: how much of its text differs from a new OCR reading, letters with accent marks in each, and words a new OCR reading was sure of that are missing

For a flagged layer, **Show Another Page** shows any other page with the PDF's own OCR text.

**OCR words** on a page are listed with their reading, linked to their card: they are work-order decisions, approved there, not here. The audit keeps only the first 3 pages of each word form, so a page's list can be incomplete.

**The text's language** is marked for screen readers only when OCR_LANG names one language; otherwise the page says why it is not. It is never guessed.

### The verdict

**Current Verdict** heads the section, with **Previous Verdicts** folded right under it. A verdict keeps its choice's name: "Current Verdict: Approved by Kim on 2026-10-31 …", "Not Approved by …". The header's status line says "OCR Text: Approved".

The OCR verdict is not one of the decisions: it is not counted in "N of M reviewed", or in Finish's count of decisions not reviewed.

The choices:
- **Approved** passes this part of "Ready to ship?". For pages in a non-Latin script (CJK, kana or Hangul, or OCR_LANG naming such a language), it needs **I can read …** ticked. That is an ability, not "I have read"; the record keeps "reads …". The language comes from OCR_LANG, or from kana or Hangul, else "the language of these pages".
- **AI Readings Waiting for a Reader** (CJK pages only, [CJK OCR](cjk-ocr.md)): a page whose AI reading matched too few of the OCR's lines is shown with its reading beside its image and a box. Ticked pages are recorded with **Approved** and **I can read …** (refused otherwise), and the next Finish attaches their readings as spoken text.
- **Not Approved** keeps it closed.
- **Sent to a Language Reader** keeps it closed, with an optional **Sent to** (a person or a team). "Ready to ship?" says "no (waiting for a language reader: …)", and What Needs a Person says "OCR text waiting for a language reader". The reader then records Approved or Not Approved.

**Reason** (needed for Approved and Not Approved) and **Pages** (optional, `381-386` or `5, 9-12`) are one line each. A `|` or `](` is refused, because they would break review.md's table or become a link in review.html. The page says each refusal in plain words ("The reason can't contain the character "|". Use another one, such as a comma or a slash.").

**Record Verdict** writes it at once, on its own, and the page stays open. The verdict goes to intake's record, and for a finished run to the report: review.md's "OCR text reviewed by a person" row and Overview, and review.html. Its date is the day it is recorded, not the day the page was opened. "Recorded: …" then says the verdict and the report's "OCR text approved" line.

During a first review (`REVIEW=1`, before the run is applied), only intake's record gets it; the report shows it after the apply. Discarding the session does not undo it.

In the section's grey helper lines, the names of buttons, choices and sections are in semi-bold, without quotes (elsewhere on the pages such names are in quotes). Each radio button is centred on its choice's name.

### Correcting a page's text

**Correct the Text**, under each page's text, opens a box beside the page image, filled with the page's OCR text one printed line to a line, in the order a screen reader meets it. The reviewer changes the words that differ from the image and selects **Save Correction**. **Cancel** closes the box; with changes typed, it asks first. The reviewer's name in the header is needed, as for a verdict.

A saved correction is recorded at once, on its own, like a verdict: who made it and on what day. It is not a verdict, and leaves the verdict as it is. One correction per page: **Edit the Correction** replaces it, and **Remove Correction** takes it back. The earlier ones are kept.

**What a screen reader then reads.** The correction is attached the next time the review is finished (**Finish Review**, or the next Review Again of a run reviewed on the OCR-only page). Each piece of the OCR text whose words the person changed is given the person's words as spoken text (ActualText), so screen readers read the corrected words in its place. Nothing else changes: the OCR text underneath (what is found, selected and copied), its fonts, the page image, the tags, headings, tables, alt text and language tags. The Finish dialog names the pages whose corrections it attaches.

**Which pages are corrected.** A corrected page's heading ends "· Corrected", and the side list marks it **Corrected**. **Corrected Pages**, under **Current Verdict**, links to each, with where its correction stands. Under the page's **Corrected Text** a line says "Corrected by Kim on December 3, 2026." and then one of:
- "Saved. Finish Review attaches it." (or, on the OCR-only page, "It is attached the next time a review of this book is finished.")
- "In the current result: screen readers read this text."

On Review Again, the corrections are there to read, edit or remove.

**Ready to ship?** stays no while a correction is saved but not in the PDF: "corrections of the OCR text not in this PDF yet: PDF 12 (finish a review of this book to attach them)". review.md has an "OCR text corrected by a person" row, and a section with each page, who corrected it and when, and examples of what changed.

**When a correction is not attached.** If a page's OCR text is no longer the text the correction was typed against (the PDF changed underneath it), the correction is left out. review.md's row and the page's **Corrected Text** say so, and "Ready to ship?" says "corrections of the OCR text that could not be attached: PDF 12 (the page's OCR text changed: check it against the scan and correct it again)". Saving it again, against the page's text as it is now, attaches it at the next Finish. A page with no tagged OCR text cannot be corrected.

**AI page readings.** When the AI also read a corrected page (its reading of the page, [CJK OCR](cjk-ocr.md) or [OCR words](ocr-words.md)), the person's text takes the place of the AI's reading on that page, and the box says so. The AI's readings and REOCR stay as they are on the other pages.

**Known limit.** The person's words are spoken text (ActualText) on the OCR words, and the OCR text itself is never changed. Chrome's PDF reader gives the person's words. Acrobat's Read Out Loud, and selecting and copying in Acrobat, skip spoken text placed inside the OCR layer's own marked content and give the OCR text underneath: the same limit #49 found, which is why the AI's page readings rewrite the OCR text where they can.

Whether a correction by a person meets the rule that a person approves OCR output before it ships is for the sponsors to confirm.

### Without a review session

`python3 review_ocr.py <run> --serve` opens the same section alone: the OCR-only page. Use it for runs that cannot be reviewed again, or to record a verdict without opening a session. The app's run page has **Review OCR Text** for it.

Corrections are made here the same way. They wait for the next Review Again of the run, which attaches them; **Ready to ship?** says they are waiting.

On this page, **Finish OCR Review** takes the place of Record Verdict. It records the verdict, closes the page and goes back to the run page, whose report already shows the verdict. From a terminal, the page says so and the terminal prints "closed". **Close Without a Verdict** closes it with none.

`review_ocr.py <run> --verdict … --reviewer …` (with `--reads`, `--to`, and `--cjk-drafts 4,9` for the CJK draft pages approved) records a verdict from the terminal, through the same checks. `review_ocr.py` keeps its own wording for refusals, which names its options (`--reads`). `--date` is refused with `--serve`: a verdict on the page is dated the day it is recorded.

**Stopping:** Ctrl+C (or the app's Stop) while a verdict, an automatic save or a Finish is being written waits until it is written whole. A request that comes after that is refused ("The review page is closing"). This holds from the moment the page starts: a Ctrl+C as it is still starting closes it the same way. A request that stalls (it sends no body) gives up after 30 seconds, so a stop never waits longer than that.

## For developers

### The OCR verdict record

OCR text verdicts are kept in one record, `intake.review.ocr_text_approved`, in `_intake/intake.json` and `record.json`. It holds:
- the verdict (`approved`, `not approved` or `sent to a language reader`), reviewer, date, reason and pages
- when given, `reads` (the languages the reviewer reads) and `to` (who it was sent to)
- `via` (`page` or `review_ocr.py`), `session` (the session open when it was recorded on the page) and `recorded`

The review page's **OCR Text** section writes it, and `review_ocr.py` writes the same record through the same code (see [Intake](intake.md)), via `review/ocr.py`. The latest verdict wins; earlier ones are kept under `history`.

Record Verdict writes `_intake/intake.json` (and intake.md), and for a finished run `record.json`. The OCR section's page images are read with pdfplumber. The OCR-only page's images go to a temporary folder, not the run, and a `reviews/` folder it had to make for its lock is removed when it closes.

### The corrections record (#210)

A page's correction is kept in `intake.review.ocr_corrections` in `_intake/intake.json`, one per page in page order, and copied to `record.json`'s `intake` for a finished run. Each holds:
- `page`, `text` (as typed, each line's end spaces removed, at most 20,000 characters), `text_sha256` (of its words, spaces folded: `lib/ocrfix.sha`), `reviewer`, `date`
- `base`: the page's text as the box showed it, read by the review server (`Text.flow`: `lib/ocrfix.flow` over pdfplumber's tagged, non-artifact characters, in drawing order), never sent by the page
- `via`, `session` and `recorded`, as for a verdict

A replaced correction goes to `ocr_corrections_history` with `replaced`; a removed one with `removed`, `removed_by` and `removed_in`. `review/ocr.py`'s `record_correction` is the one writer, under the same locks as a verdict (`POST /ocr-correction` on the page). It refuses a page outside the section, a missing name, an empty or too long text, a text whose words are the OCR's own, and a page with no tagged text, each in plain words.

**Attaching it.** `apply.py` reads the corrections from the file `APPLY_OCR_CORRECTIONS` names, not from the work order. `run_api.sh`, Review Again (`review/sessions.py reapply`) and the draft PDF pass the run's `_intake/intake.json`. Its `ocr_corrections` step runs before `page_readings`:
- It lines the page's OCR words up with the corrected words (`lib/ocrfix.plan`): words both have stay with their own word, replaced runs share the new words in order, and added words go with the word before.
- It wraps each text operator whose words changed in `/Span <</ActualText (…)>> BDC … EMC` with its share (`_write_fixes`, spans only, never the in-place rewrite of #49).
- A page whose OCR words match `base` less than 60% (`lib/ocrfix.stale`) is left out and deferred.

The log's `ocr_corrections.pages` records each page (`text_sha256`, `base_sha256`, then `attached`, `changed`, `spans`, `changes`, or `why`), and `page_readings_not_attached` the corrected pages whose AI reading was skipped. `report.py` writes the row and section from it. A session's record keeps the corrections it applied (`ocr_corrections`: page, reviewer, date, fingerprint).

**Ready to ship.** `lib/glance.py`'s `corrections_waiting` compares the log with the intake's corrections. A correction whose text (`text_sha256`) or starting text (`base_sha256`) is not in the log is waiting for the next apply; one the log left out with both the same is to be corrected again.

verify.py needs nothing new: ActualText spans change neither the page image nor the extracted text.

**Only one writer at a time:** the page and `review_ocr.py` take the same lock on `_intake/`, so their writes never interleave. For a finished run, `review_ocr.py` is also refused while a review page of the run is open or an apply runs (`reviews/.lock`). During a first review (`REVIEW=1`, no `record.json` yet) only the `_intake/` lock applies.
