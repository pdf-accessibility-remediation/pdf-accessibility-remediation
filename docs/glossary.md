---
title: Glossary
nav_order: 6
---

# Glossary

These are the words the other pages use without explaining them each time. Each entry links to the page that covers it in full.

**ActualText.** Text stored in the PDF that a screen reader speaks instead of the printed characters, for example a word whose characters don't read correctly. The pipeline only accepts one that matches the print apart from spacing, letter case and line-end hyphens. See [Work order](work-order.md).

**The AI.** The large language model that reads the summary of a PDF and writes the work order. It is Claude by default, reached through OpenRouter; any OpenRouter model that takes images can be used. The pages say "model" only when choosing one. See [Models](models.md).

**AI check of a hand edit.** One small, optional AI request after a PDF edited by hand comes back: it drafts alt text for the figures the edit touched, says whether each changed page reads as a correction or as damage, and says whether each changed reading order follows the print and each changed table is read with its headers. Every answer is a suggestion a reviewer approves or changes. See [Asking the AI to check the edit](hand-edits.md#asking-the-ai-to-check-the-edit).

**Alt text (alternative text).** A short description of a figure that a screen reader speaks in place of the image. The AI drafts it, and a reviewer checks it. See [Reviewing the work order](review-step.md).

**Artifact.** In a PDF, content marked as decoration (running heads, page numbers, rules, blank-page marks) so a screen reader skips it. See [Work order](work-order.md).

**Ask the AI for More.** After the AI check of a hand edit has finished, the run page lets the reviewer ask the AI again about particular figures (alt text, or alt text with a long description, with a hint of up to 300 characters) and changed pages (read again from a sharper picture). Only the asked items are sent, and the answers are added to the saved check. See [Asking the AI for more](hand-edits.md#asking-the-ai-for-more).

**Audit.** The step (`audit.py`) that reads the PDF, writes the digest, crops the figures and runs veraPDF on the original. It costs nothing.

**Batch.** Several PDFs run together with one command or from the app's home page, with one summary. See [Batch runs](batch-runs.md).

**Batch page.** The app's page for one batch (`/batch/<label>/`): its state, its costs, Start remediation for every PDF, and the batch dashboard. See [Batches](home-batches.md#the-batch-page).

**Carried decision.** An earlier run's decision that is brought onto a PDF edited by hand. From the remediated result the decisions are already in the file. From an edited original they are matched to the PDF by what they are about (the same picture, text or place), shown as cards in Check First, and the ones that match nothing are listed. See [Starting from the original](hand-edits.md#starting-from-the-original).

**CHECK.** A line in the report that needs a reviewer's attention before the PDF ships, for example a newly failing rule or OCR text that may be wrong. See [Output files](output-files.md).

**CJK.** Chinese, Japanese and Korean, whose scripts share Han characters. Tesseract's OCR of CJK pages misreads and drops characters, so the AI reads those pages again. See [CJK OCR](cjk-ocr.md).

**Digest.** The short summary of a PDF that the audit writes and the AI reads: its tags, headings, figures, reading order and the veraPDF failures the AI can act on. See [Files](files.md).

**Expected Cost and Max Estimated Cost.** Before an AI request, the pipeline shows what it usually costs (Expected Cost, from past requests of the same kind) and the most it could cost (Max Estimated Cost, which the dollar limits are checked against). See [What a run may cost](options.md#what-a-run-may-cost).

**Figure request.** A follow-up AI request for a PDF with more than 100 images: the first request sees 100 of them, and the rest go in additional requests of their own. See [Figure requests](work-order.md#figure-requests).

**Hand edit.** A change made to the PDF itself in Acrobat, then brought back into the pipeline as a new run. See [Editing the PDF by hand](hand-edits.md).

**Intake.** The first step for an untagged PDF (`intake.py`): OCR where pages have no text, then automatic tagging. Local tools only, no AI request. See [Intake](intake.md).

**Language step.** The paid step after the work order (`name_languages.py`) in which the AI names the language of words and passages not in the document's language, so they get a language tag and a screen reader switches voice. A reviewer approves the tags under Languages. See [Language tags](languages.md).

**Low-resolution figure.** A figure whose image is printed at under 150 pixels per inch (ppi), so it is likely to look blurry when printed or zoomed. The audit lists them, and the report flags them for a person to replace by hand. See [Finding images that need a better copy](hand-edits.md#finding-images-that-need-a-better-copy).

**Newly failing rule.** A veraPDF rule that passed on the original and fails on the result. It may be a problem the remediation caused, so the report flags it. See [Verification with veraPDF](verapdf.md).

**OCR layer.** The invisible text laid over a scanned page so it can be searched and read aloud. It comes from optical character recognition, so it can contain misread words. See [OCR words](ocr-words.md).

**Page alignment.** Working out which page of the earlier PDF each page of an edited PDF is, by comparing the text and pictures of each page. Decisions tied to a page are moved with it, and a page found only by its place comes back as a card to check. See [Editing the PDF by hand](hand-edits.md#when-pages-were-added-or-removed).

**Page reading.** The AI's reading of a whole scanned page that is mostly Hawaiian or holds CJK text (`read_pages.py`, paid). Its words are written into the page's hidden OCR text where they match it; the page image never changes, and a reader of the language checks it. An approved CJK reading that doesn't match the OCR text is attached as spoken text over it. See [Page readings](options.md#page-readings) and [CJK OCR](cjk-ocr.md).

**Ready to Ship?** The line at the top of the report's Overview that says whether the PDF can be released, or what is still open. See [Accessibility evaluation and release](release.md).

**Rebuilt tags.** After a hand edit, tags most of which match nothing in the file the edit was made from, as when Acrobat's Autotag tags the whole PDF again. The review then says so once, instead of listing each change. See [Editing the PDF by hand](hand-edits.md).

**Remediation.** Making a PDF accessible: adding or correcting its tags, alt text, language, reading order and the like.

**Reviewer.** The person who checks the AI's decisions and the report before a PDF ships, usually library staff. See [Reviewing the work order](review-step.md).

**Role.** The type of a tag in the tag tree (paragraph, list item, caption, heading), which a screen reader announces. A hand edit can give a tag another role in Acrobat's Tags panel. See [Tags and reading order that changed](hand-edits.md#tags-and-reading-order-that-changed).

**Role map.** A table inside a PDF that says which standard role each custom tag name stands for, so a tag named "Subhead" can be read as a heading. The comparison of a hand edit reads roles through it, so a rename that changes nothing is not listed.

**Row reading.** How a table's rows are used: title rows become the table's caption, note rows move after the table, header rows and columns head the data cells, group rows (such as "Moiety 1") head the rows below them, and repeated header rows head a new section of the table. The AI reads each table this way, and the review page can change it with the fields Title Rows, Header Rows, Header Columns, Note Rows, Group Rows and Repeated Header Rows. See [The review page](review-page.md).

**Run.** One PDF taken through the pipeline once. Its results go to `runs/<short name>/<run label>/`. See [Running](running.md).

**Run label.** The name of one run of a PDF, such as `api-run1`. A label that already holds a finished run can't be used again; rerunning an unfinished one resumes it. It defaults to a timestamp.

**Run page.** The app's page for one run (`/run/<run>/`): its progress, its report, and the buttons for the next step, such as Start remediation, Open the review page or Complete evaluation. See [The app](app.md).

**Saved reply.** The AI's answer from an earlier run, used again so the work order can be applied with no new cost (`REPLY=` for one run, `FROM=` for a batch). See [Options](options.md).

**Short name.** The name that groups a PDF's runs, such as `nktest` in `runs/nktest/api-run1/`.

**Spoken text.** What a screen reader says for a piece of text, when it differs from the printed characters. It is stored as ActualText.

**Tags (tag tree).** The structure inside a PDF that tells a screen reader what each part is (heading, paragraph, list, table, figure) and in what order to read it. A tagged PDF has one; an untagged PDF goes through intake first.

**Trash.** Where runs, batches and uploaded PDFs go when moved out of the way in the app. Nothing in it is deleted, and **Recover** returns it. See [Move to Trash](home-workspace.md#move-to-trash).

**veraPDF.** The open-source checker that tests a PDF against the WCAG 2.2 and PDF/UA rules a machine can check. See [Verification with veraPDF](verapdf.md).

**Work order.** The JSON list of decisions the AI returns for one PDF, which `apply.py` carries out. See [Work order](work-order.md).
