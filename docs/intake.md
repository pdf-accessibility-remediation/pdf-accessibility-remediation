---
title: Intake
parent: How it works
nav_order: 1
---

# Intake: untagged PDFs

This page explains how the pipeline prepares a PDF that has no tags, before the audit: OCR for pages without text, then automatic tagging, with a check after each step. It is for anyone who runs untagged PDFs or changes intake. Calibration figures, thresholds and record fields are at the end, under [For developers](#for-developers).

`intake.py` runs first in every run (`INTAKE=off` turns it off). A tagged PDF is left alone ("none (already tagged)"). For an untagged one, everything is local: no AI writes or changes any text, and the original is never written to.

## What intake does

1. **Triage:** each page is classed as text, image only, an existing OCR layer, or blank, and checked for problems a screen reader would meet.
2. **Text-layer test:** sample pages are read by OCR and compared with the PDF's own text, to see whether that text can be trusted.
3. **Language:** pages to be OCR'd are checked for Chinese, Japanese or Korean text, which needs its own OCR language.
4. **OCR:** pages with no text get invisible OCR text. Pages with text are left as they are.
5. **Auto-tag:** OpenDataLoader adds a tag tree.
6. **Checks:** after each step, intake confirms the pages look the same and the text is unchanged. A failed check stops the PDF.

The result, `_intake/intake.pdf`, is what the rest of the run works on. Intake's own checks compare it with the original, and `verify.py` compares the remediated PDF with it.

**When intake stops a PDF,** it goes to a reviewer, with the reason in intake's record. That happens when:
- the text layer is unusable (unless `FORCE_OCR=1`; see [Step 4](#4-ocr))
- pages to be OCR'd hold Chinese, Japanese or Korean text, and `OCR_LANG` names no CJK language
- a safety check fails
- the PDF is locked with a password, is protected (it opens, but its settings restrict how it may be used), or is PDF 2.0
- the PDF is a draft built with **Build a draft PDF** on the review page, or a copy of one: the original PDF has to be added instead

A rerun with the same settings reuses an earlier intake. `FROM=` reruns copy the earlier PDF's intake, so a saved reply still fits the same file. When that intake was made before intake looked for hidden lines ([Step 5](#5-auto-tag)), the search is made once and what it finds is listed. The PDF stays as it is, because the saved reply was written for it.

## Which PDFs count as tagged

A tag tree counts only when it has at least one element that carries text structure: P, H1–H6, lists, tables, Span, Note, Link, Caption and the like, after the RoleMap. A tree with only grouping elements (Document, Part, Sect, Div, Art), or only Figure tags, is a **placeholder**. In the sponsors' 148 PDFs, 25 of the 59 "tagged" ones had one: Acrobat Distiller/APL 8.0 PDFs with one Part per page, and Prince PDFs with Figure tags only.

**Page-figure trees (#122).** Some scans are "tagged" with one Figure per page and a handful of paragraphs: the tree says nothing about the text, whose OCR layer is outside it (often marked as an artifact). Element kinds can't tell these apart, since they do have a few text elements (some also /Part and /H5), so coverage decides. A tree counts as a placeholder when:
- **page-sized Figures** (a Figure whose content draws an image over 85% of the visible page, directly or inside a form) are on **half its pages or more**, and
- its text elements reach **10% of its pages or fewer**.

This was set on the sponsors' collection. Its 18 such trees have page-sized Figures on 99.2–99.9% of pages and text on 0–0.8%. Every real tree checked (samples/tagged/, the tagged reference PDFs, the tagged PDFs among the sponsors' 148: 50 in all) has page-sized Figures on 0–4.2% and text on 89–99%.

`intake.md` says in a plain line why the tree was set aside ("tag tree with one figure per page and 6 text elements…"), and the tree's element counts and any publisher alt text are recorded; the auto-tagger then tags the text of those few elements again. The check after auto-tagging ("a tag tree exists") does not apply this rule, since the tagger's own tree of a picture book is one figure per page.

Intake removes a placeholder tree from its working copy only, and handles the PDF as untagged. The original is unchanged, and a check confirms pages and text did not change.

Publisher alt text found in a placeholder tree is recorded, but not yet carried into `intake.pdf` or passed to the AI; a CHECK says so.

MarkInfo does not decide it: 12 of the 148 have full trees with MarkInfo missing or Marked false, as do some regression PDFs (moralfoods, teika), and they stay "already tagged". An earlier "skipped" intake is reused only if the tree still counts as real (`FROM=` reruns always reuse).

## 1. Triage

Every page is classed:
- **visible text**
- **image only:** no text, and images covering at least 25% of the visible page area together. That is a scan, or a picture page such as a Part opener.
- **an existing invisible OCR layer**
- **blank**

**Empty text objects.** A page whose text operators draw no character (an empty text object over a scan, as in two ScholarSpace downloads) is classed by its images alone, so a scan is OCR'd. Before OCR, intake removes those empty text objects from its working copy, because OCRmyPDF passes over any page with a text object, even an empty one. A check confirms nothing visible or in the text changed. The pages are listed as a note.

During triage, every text page is also checked for:
- **Private-use characters:** legacy fonts use private-use codes for, for example, U+F730–F739 old-style digits and U+F761–F77A small capitals. A screen reader may read them as nothing or nonsense. Their count, pages and code ranges are recorded; more than 100 is a CHECK.
- **Text outside the visible page area:** characters that lie outside the CropBox (a printer's slug in the margin, for example) are invisible on screen and in print, but read by a screen reader unless marked as artifacts. Their count and pages are recorded and flagged.
- **Word breaks** (below)
- **Two printed pages on one PDF page** (below)

### Word breaks

For every text page, PDFium tells real space characters from spaces it makes up from gaps between letters. A PDF where most word breaks are gaps only gets a note with the share of pages. Prince and TeX PDFs are typically over 90%, Distiller PDFs near 0%.

A gap is **narrow** when it is under 19% of the type size: a text extractor may then run the words together. The PDF is judged as a whole. When narrow breaks average **10 or more per text page**, it is a **CHECK** listing the 20 worst pages; below that, a note with the rate. Detection only: nothing is changed.

### Two printed pages on one PDF page

A page that, as displayed, is landscape, with a gutter in the middle and ink on both sides, is a **spread**. A landscape page of the same size next to one counts too, because a chapter end leaves a half blank. Pages are never split. A CHECK lists them.

Single landscape pages and rotated portrait tables are filtered out (#130):
- A landscape page in a portrait PDF whose displayed width and height match the PDF's median portrait height and width within 8% is a rotated single portrait page (for example a sideways table), not a spread.
- An unrotated horizontal-text landscape page with a continuous text line spanning the middle gutter is a single page (vertical-font CJK spreads are not checked with this horizontal line test).
- When no two-up printed page-number pairs are confirmed in the PDF, a multi-page landscape PDF with consecutive single-page +1 page numbering, 15% or more (and at least 3) spanning-line landscape text pages, or under 60% gutter consistency across landscape text pages is treated as a single-page landscape PDF rather than a spread PDF.

When the top or bottom band of each half shows a pair of page numbers that differ by one, and a neighbouring spread's pair is 2 higher or lower, both are kept. The page is then cited as "PDF 3 (printed 210–211)" in intake.md and review.md, and a range reads "printed 208–209 to 218–219". Years in the running heads, which do not rise, are not taken this way, and numbers are never guessed.

## 2. Is the text layer usable?

Up to 20 pages with text, spread through the PDF, plus up to 4 that look suspicious (private-use characters, very long run-together words), are drawn at 300 dpi and read by Tesseract. The OCR text is compared with the page's own text layer.

- **Page score:** how much of the text differs, as a character error rate. A page whose text is right but read in a different order is not counted as wrong; it shows as "usable (reading order differs)".
- **PDF score:** the median of the page scores. 5% or less: **usable**. Over 15%: **unusable**. In between: **doubtful**: the PDF goes on, with a CHECK. Fewer than 5 pages scored: "not enough pages scored", a CHECK.

**Pages that are not scored** are listed as "not scored" with the reason, and left out of the median. Each is replaced by the nearest scorable page, so up to 20 pages are scored. A page is not scored when:
- images cover 25% or more of it together
- it has fewer than 300 characters in the text layer
- it has 20+ CJK characters (or 10%+ of its letters) when the OCR language has no CJK pack
- **math:** OCR reads ∨ ∧ ≥ ∈ as v a > e
- **diacritics OCR did not read:** the text layer has many more marked letters than OCR read, and without the marks the page scores usable (pinyin tone marks with `eng`, for example)

The last two are listed, never passed: as a note on born-digital text (the OCR missed the marks), and as a CHECK on an existing OCR layer (the layer itself may lack them). A text layer that lacks marks the print has still scores badly.

**Unusable, but born-digital or math.** When the producer writes text (pdfTeX, XeTeX, LuaTeX, Prince, Microsoft Word, Adobe PDF Library, InDesign), or the PDF has math, an unusable verdict stops the PDF for a reviewer without suggesting `FORCE_OCR=1`: OCR may simply not read the text. The doubtful message says the same.

**Flags:**
- sample pages that are unusable although the PDF is not
- doubtful sample pages, as one CHECK listing them
- pages with clearly fewer word breaks than the printed page ("words run together")

### An existing OCR layer on scanned pages

The test above can't score an existing OCR layer, because its pages are images. On a scanned PDF with a digital cover it would have only the cover to look at. So when every digital page is one of the first two pages, the test below speaks for the PDF, and the "Text layer" line in `intake.json` says what it showed (#227; `text_test.scope`):

| The test below found | What is said |
|---|---|
| The layer matches a second machine reading on 5 or more sample pages | A note, not a CHECK. It says that no person has read the text, since two machines can make the same mistake |
| The layer matches, on fewer than 5 pages | A CHECK: compare a few pages by eye |
| A doubtful or unusable layer, or no page scored | Only that test's own CHECK, with its pages |

A PDF with digital text anywhere else keeps the CHECK "not enough pages scored" for that text. None of this changes "Ready to Ship?", which reads only the test below.

Up to 10 of the scanned pages (spread through the PDF, past the front matter) are read again by a *different* Tesseract model for the layer's script: a script model, since the PDF's own language pack tends to share the layer's errors (see [Script models](setup.md#script-models)).

- **Median error over 15%:** a CHECK "OCR layer". 5–15%: the worse pages are listed.
- **No page scored at all** (for example, no script model installed): a CHECK "OCR layer not checked".
- **Diacritics:** on pages whose letters agree, when the script model reads many marked vowels and the layer has almost none, it is a CHECK "OCR layer: diacritics". Such a page is judged on its letters.
- **Diacritics on single sample pages (#227):** when the sample pages as a whole have too few marks for that CHECK, a page that lacks them on its own is still named, if 3 or more of its marked vowels stand in ordinary words (small letters, capitals, or one capital first). Math read as letters rarely passes this. The report lists the pages under "OCR Text to Check" as "Marks That the OCR Text May Lack", with the note that other pages were not compared. The OCR text is not flagged for it: no new OCR is suggested, and "Ready to Ship?" asks for nothing more. Recorded as `ocr_layer_test.marks_on_pages`, and each page's count of marks in ordinary words as `marks_in_words`.
  - **An intake from before this check** saved how many marked vowels each reading holds, but not how many of them stand in ordinary words. Its row comes from those counts alone (5 or more in the new reading, and under 10% as many in the OCR text), so it can name a page without need. Pages that use a [math font](work-order.md#the-pipelines-own-structure-checks) are left out.
- Latin pages with 10 or more math symbols are not scored.
- **Pages printed sideways (#227):** a table or figure set sideways on an upright page was often read as if it were upright. Its hidden text is then single letters and digits in no order, and a screen reader speaks it that way (`lib/sideways.py`).
  - Intake looks at pages with at least 40 pieces of Latin text, more than 60% of them one or two letters long, whose text holds fewer than 20 different words of the PDF's other pages. Up to 60 such pages are looked at; any others are listed.
  - Each is read four ways (turned by 0, 90, 180 and 270 degrees), in a layout mode that doesn't turn the page by itself. A direction counts only when it gives at least 10 different words of the PDF and 3 times as many as the next one.
  - A clear sideways direction is a CHECK "OCR layer: pages printed sideways". With no clear direction, a page that only leans sideways, or an upright page whose text doesn't read, it is a CHECK "OCR layer: text in pieces".
  - **The text is left as it is.** Reading such a table again gives text that looks right and can hold a wrong number, so nothing is replaced. A person types or checks the text, or describes the page. Recorded as `ocr_layer_test.sideways`.
  - Text that intake's own OCR adds or replaces gets the same check afterwards ("New OCR text: …", recorded as `ocr.sideways`).
  - **Pages with little or no text:** a sideways page can also have come out of OCR nearly empty. So a scanned page is read the same four ways when it holds fewer than 20 different words of the PDF's other pages and at least 0.5% of it is ink. It is listed only when a sideways direction is clear, as a CHECK "OCR layer: sideways pages with little text" (`little_text` in the record). An upright page or an unclear one, such as a map or a photograph, adds nothing. Scanned pages with no text layer are looked at after intake's own OCR, or straight away with `OCR=off`.
  - Up to 100 pages with little text are looked at in one PDF, beside the 60 above. Any others are a CHECK "OCR layer: direction not checked" (`little_text_not_looked_at`). A page with 40 or more letters of another script, such as Japanese, is left out, since only English words are read.
  - A sideways page that the first OCR turned correctly is not listed when its text holds 20 or more of those words.

- **Chinese, Japanese or Korean missing (#121, #227):** when the layer is in Latin letters, CJK packs read five groups of pages, and no page twice:
  - up to 3 of the sample page images.
  - up to 3 more pages where back matter usually stands, at about 90%, 92% and 94% of the PDF's length (`lib/layersample.py`), for a glossary or a bibliography after the last sample page.
  - up to 8 pages whose scan looks like a picture (more ink outside the layer's text than the line in [Whole-page scans](#5-auto-tag)), spread through the PDF. A CJK page under a Latin layer looks like a picture, since its glyphs lie outside the layer's boxes, and the 3 sample pages may miss a PDF with CJK on only some pages.
  - **glossary pages:** pages that open or close with a heading such as "Glossary", "List of Characters", "Romanization" or "Chinese Names", with the page before and the two after. Characters that the OCR dropped leave a page of plain Latin text, so the samples above can miss such a glossary. At most 48 pages are read: past that, those with the most printed marks that the layer has no text for (a running head can carry the word on every page).
  - **pages with many unread marks:** pages of text with at least 7 character-sized marks outside the layer's text, and at least 3 times the PDF's usual number. Up to 6 in the last third of the PDF, then 4 more anywhere. Only a strong reading counts here. A weak one is recorded (`marks_weak`) and not reported, since on the test books these were sideways tables, maps and English notes.
  - **pages next to a page found:** once a page is confirmed, the two pages before and after it are read too, and so on outward from each new one found, so the stop names the whole glossary or bibliography and "Keep" covers all of it. Here a weaker reading is enough, since the book has stopped already: 7 different characters or 10 clear ones, when they are 60% of those read. A "possible" page next to the run is named too, but the run doesn't continue from it. Up to 60 pages; past that, the message names where to look. A PDF with nothing found reads no page more.
  - Each page read costs 1–20 seconds (a dense Chinese page about 17), so this is still a sample: a PDF with a few characters on a page that none of the groups includes is missed. The glossary and unread-marks groups are in `lib/cjkpages.py`.
  - **several weak pages together:** 4 or more "possible" pages (below) and no strong one stop the book too. A book that prints handwritten characters a few at a time has only such pages. The stop and the app then say that the pages *may* show such text, that the signal is weak on each page, and why this many count (`cjk_on_images` `signal`: `weak`, `weak_pages`, `weak_together`). Several hits on one page count once, and weak readings from the unread-marks group don't count. **The limit of 4 was set on one book,** so treat it as provisional.
  - With no Chinese, Japanese or Korean pack installed, nothing can be read: a CHECK "OCR layer: CJK not checked" says so. When only some are installed, it names the missing ones.
- **What counts as a CJK page (#154, #120):** on charts, word grids, halftones, accented Latin scans and handwriting, the CJK packs can misread small specks, rules or lone characters as CJK. One unified TSV rule (`cjk_probe_tsv()` and `cjk_page_strong()`, at 300 dpi) separates real CJK from noise for both pre-OCR scans and existing OCR layers.
  - A token counts as **clean CJK** only when it is pure CJK (no mixed ASCII letters/digits, excluding repetitive punctuation/marks such as `・` and `ー`), at least 14 px tall, not a thin rule (aspect ratio at most 2.5), and confidence 80% or higher.
  - A page counts as **strong CJK** (stopping the run) when its clean CJK characters have median confidence at least 75% across all CJK tokens (`conf >= 60`), at least 6 clean CJK letters sitting on lines holding 2+ CJK letters, and either:
    - 10 or more distinct clean CJK letters with a distinct-to-total ratio of at least 0.50 (or 20+ distinct clean CJK letters at any ratio), or
    - 12 or more distinct and 40 or more clean CJK letters in all, 30 of them on lines of 2+ CJK letters, at median confidence 85%+ (covering repetitive CJK drills and short synthetic scans).
- **Two-tier OCR-layer check (#154):** on an existing Latin OCR layer, **strong CJK** pages stop the run with "OCR layer: CJK missing" (`cjk_on_images`), as before. Borderline pages that still reach the older low-confidence floor (10 or more CJK characters at 60%+, with 20 or more different, or 10 or more different that are 60%+ of those read: `cjk_page()`) without meeting `cjk_page_strong()` do **not** stop the run, unless there are 4 or more (`CJK_POSSIBLE_STOP`): they are recorded under `ocr_layer_test.cjk_possible` with a non-blocking CHECK "OCR layer: possible CJK" (which does not flip "OCR Text Approval" in `glance.ocr_layer_flagged()`).

With diacritics missing, the run continues: the layer is never replaced unless a reviewer asks for it (next section), since it may be the library's record; intake suggests reading the pages again (`reocr_suggested` in `intake.json`), and the app asks.

With **CJK missing, the run stops** ("OCR layer: CJK missing", a CHECK; status stopped): otherwise those pages would reach the AI as pictures of text. All the groups are read in full, so every page the check finds is listed in one stop and one "Keep" covers them all. With `REOCR=1`, only the 3 sample pages are read, stopping at the first hit. With `REOCR_PAGES`, the pages that keep their text get the full check again, so a page it finds there stops the run with a new question.

Each page found is recorded with its counts (`cjk_on_images`: characters read, different ones, which sample found it, and the script read: `cjk_script`, kana or hangul when it is at least 20% of the page's clean CJK letters and at least 10 of them, else han; `SCRIPT_SHARE`, `SCRIPT_MIN`; and `script_counts`, the clean Chinese characters, kana and Hangul themselves, since "han" can stand beside a few kana), and its image is written beside intake.json (`cjk_page_N.png`, 60 dpi, up to 8 pages) for the run page.

The run page (or a batch PDF's row on the batch page) asks "Language of the Scanned Pages", showing each page found with its image, counts, and detected script. The AI's suggestion is preselected only when that script doesn't contradict it, and either answer needs a name and a confirm ([The home page](home-runs.md#language-of-the-scanned-pages)); the app's server refuses an answer whose request doesn't say the person confirmed, and with no Chinese, Japanese or Korean language installed only "Keep the existing OCR text" is offered (any other language is refused). On the batch page a PDF's answer and the batch's Spend never run at once. The choices are:
- the Chinese, Japanese and Korean languages, which read pages again in that language: "Only these pages" or "The whole PDF" ([Which pages are read again](#which-pages-are-read-again))
- **"Keep the existing OCR text"**, for pages that hold no such text: the check misreads maps and charts (2 of 35 PDFs in a rerun stopped on a map and on a chart with rotated English labels, and no count separates those from real short CJK pages).

Keep needs the reviewer's name, as a language does (recorded as `reocr_choice` in intake.json: answer, pages, by, when). Keep writes `_intake/cjk_keep.json` (the pages, the name, the date and the check's counts) and gets the estimate again with `KEEP_CJK_PAGES` naming the pages. Intake then leaves those pages out of the check (both samples are drawn as before, then the kept pages skipped, so no other page is read in their place). It records them as `ocr_layer_test.cjk_kept` with a note ("OCR layer: CJK kept", not a CHECK). review.md shows a "CJK text not in the layer" row (CHECK): "kept by a person on PDF N (name, date): N CJK characters read, N different".

Keeping is not an approval of the OCR text: a PDF with kept pages always needs "OCR Text Approval", and the review page's "OCR Text" section lists the kept pages, who kept them and when, with what the check read on each.

A kept page always keeps its whole-page scan as a Figure, whatever its ink, marked for the AI with the reason "kept by a person"; its alt text is checked as any kept page scan's is. A kept page goes to the AI as a picture, and any CJK text on it is not in the text layer.

Every later job of the run carries `KEEP_CJK_PAGES` (the next estimate, "Try again", "Start remediation"), so the intake it was estimated on is reused. From the terminal: `KEEP_CJK_PAGES=35,41 bash run_api.sh …` (no name is recorded then; review.md says so). It takes a comma list of pages that the last CJK stop recorded in the same run folder named, or that were kept before. Any other value (a range such as 35-41, a page outside the PDF or one the stop never named) stops the PDF with a message saying which pages it named.

In a batch:
- A batch's PDF is asked on its row of the batch page: the answer goes into the batch's `ocr_langs.tsv` (a language with `REOCR=1` or the pages to read again, and the kept pages), which `batch_api.sh` reads per PDF.
- The PDF's folder in the batch (`runs/batches/<label>/<name>`) holds the stop, so the check reads it there. From the terminal, one PDF of a batch runs again with `RUN_DIR` naming its folder (the same command in a new run folder stops with "no CJK stop is recorded in this run folder").
- Set for the whole batch, `batch_api.sh` refuses `KEEP_CJK_PAGES` and `REOCR_PAGES`, since they would apply to every PDF.

**This stop is unchanged by CJK OCR:** #119 is built, and its AI readings come after intake (see [CJK OCR](cjk-ocr.md)).

### Reading an existing OCR layer again (re-OCR)

`REOCR=1` with `OCR_LANG` (in the app: a language chosen under "Language of the Scanned Pages") reads the pages that have an existing OCR layer again, with OCRmyPDF's redo mode: the old invisible text is removed and a new reading takes its place. The page images stay exactly as they are. It differs from `FORCE_OCR=1`, which redraws every page as a new image and replaces any text; the two can't be combined. `REOCR_PAGES=35-37,41` with `OCR_LANG` does the same for only those pages.

#### Which pages are read again

Reading again can repair a glossary and damage the rest: a reading for Chinese, Japanese or Korean often turns a small note number into punctuation ("word.32" into "word.?*"). So the question at the CJK stop offers two ways (#227):

| In the app | Setting | Pages read again |
|---|---|---|
| "Only these pages" | `REOCR_PAGES=35-37,41` | The pages the check found, one page on each side of each, and any sample page whose text is unusable. The person can add or remove pages |
| "The whole PDF" | `REOCR=1` | Every page with an existing OCR layer |

- **Only scanned pages.** Both ways also read image-only pages, which OCR reads anyway. A page with visible text, such as a generated cover, is never read again: redo would add OCR text over it. Naming one in `REOCR_PAGES` stops the PDF.
- **One page on each side,** since a list often runs on: on 22 test books that took in 6 of 17 pages the check had missed. The other 11 weren't next to a page found, so the list is no promise that the rest is complete.
- **Only the whole PDF is offered** when the layer test finds the existing text doubtful or unusable throughout. The question says so.
- **Kept pages keep their text** either way (`KEEP_CJK_PAGES`). A page the check found that the person takes out of the list is recorded as kept, and the confirmation says so. A page in both settings stops the PDF.
- **Never by silence.** `REOCR_PAGES` together with `REOCR=1` or `FORCE_OCR=1`, or without `OCR_LANG`, stops the PDF. The app refuses an answer that doesn't say which of the two ways it means.
- **A saved intake is used again only for the same choice of pages.** With `INTAKE_REUSE=1`, another choice stops the run and leaves the saved intake as it is.

#### What the new reading is checked for

Both ways compare each page read again with its old text. Chosen pages are also each compared with what the check reads on the page image. When a whole PDF is read again and more than 12 pages go to OCR, that second comparison covers the pages the check found, the pages next to them and a sample, and `reread.compared` and `reread.unchecked` say how many. The result is `reread` in `intake.json` (`lib/reread.py`), and every page listed is a CHECK:

- **"OCR text read again: note numbers lost"**: from a single lost or changed number on, with the page and the number ("12", "8 → 3"). Both texts are lined up word by word. A number after a space inside a sentence ("Drawer 15", "in March, 12 boats") is not taken for a note. A number whose word came back differently can't be compared, and is counted as such.
- **"OCR text read again: not repaired"**: the new text holds fewer than 60% of the characters that the check read there. It applies where the check read at least 6 clearly, 6 of them different (a page of long dashes comes back as the same few characters). A single kana between Latin letters isn't counted: it is usually a letter with a macron, such as ō, in romanized Japanese. The text is still missing, and the page needs a person. The check itself reads only part of small glossary print, so a page can lack characters without being listed.
- **"OCR text read again: characters to compare"**: the new text holds 10 or more such characters where the check read few, or only a few different ones. They may be misread print.

These are suspicions from a comparison, not verified errors, and the printed page is never changed. A page that isn't listed is not thereby correct: enough characters are no proof of the right ones. `reread.unchecked` says how many scanned pages were not read again and may still lack characters.

`reread.scripts` counts the characters of the **new** text, page by page: Chinese characters (`han`), `kana` and `hangul`. It has an entry only for pages that were compared with their image; zeros mean that the new text holds none, and a missing entry means not known. `reread.saw` holds the same counts as the check read them on the page image, before the new reading. They are also in `script_counts` (in `ocr_layer_test.cjk_on_images` when the PDF stopped, and in `cjk_probe` for pages without text), and `not_repaired[page].seen` is their sum over all fairly clear characters.

#### How it is done

- **The check:** every page must look exactly as before, pixel for pixel at 40 dpi (the same check as for added OCR text), and text may change only on the pages read again. Anything else stops the PDF.
- **On record:** the old layer's text, page by page, in `_intake/old_ocr_layer.json.gz`, its sha256 per page in `intake.json` (`reocr`), with the producer and the layer test's scores, so a reviewer can compare what was replaced.
- **Approval:** the new text is OCR text intake added, so "OCR Text Approval" is required before the PDF can be ready to ship.
  - A page that comes back with less than half the characters the old layer had (any old text, white space left out, a CJK character counted as one character) is a CHECK, "OCR text read again: little or no text".
  - Latin and CJK characters are counted together, not apart: counted apart, Latin noise replaced by Korean flagged 68 of 405 pages of a correctly read Korean PDF; counted together, none. A page whose Latin text is replaced by as many CJK characters is therefore not flagged.
  - There is no noise floor: a page whose old layer held only a character or two (a printed page number, a speck read as a letter) and whose new reading is empty is flagged too. That is a CHECK on a near-empty page, not a missed one; such flags are to be counted when the collection runs.
- **Languages:** Tesseract has no Hawaiian pack. The Māori pack (`mri+eng`, "Hawaiian or Māori and English" in the app) reads kahakō; the ʻokina comes out as a left quotation mark (U+2018) or an apostrophe, not U+02BB. Chinese, Japanese and Korean are read with their packs, but how accurately is not known until a reader checks; pinyin tone marks are lost. Scanned CJK pages are read again by the AI after intake: see [CJK OCR](cjk-ocr.md).
- **Time:** on an 8-core Mac, about 0.4–0.7 s per page for Latin or Korean pages, and about 3 s per page for a dense Chinese dictionary (about 74 minutes for 1,521 pages). Other machines were not measured.
- Some lines can read worse than the old layer did (on one test page, exercise labels such as "2. a." came out as other letters): that is why the approval is required.

A flagged layer (doubtful, unusable, missing diacritics, or missing CJK the page images show), or one the test could not check ("OCR layer not checked"), makes OCR text approval part of "Ready to ship". An unknown layer is not "not needed". The same goes for OCR text intake added. The row "OCR text reviewed by a person" stays CHECK until the review page's OCR Text section (or `review_ocr.py`) records "approved" for every page that requires it.

## 3. Language

OCR uses `eng` unless `OCR_LANG` says otherwise. The scripts found in the text layer, and by Tesseract on image-only pages, are recorded. They choose language packs only for the text-layer test's sample pages, never the OCR language.

### Chinese, Japanese or Korean on pages to be OCR'd

Before OCR, every planned page is read once with the Chinese, Japanese and Korean packs. When pages hold CJK text, the PDF **stops** unless `OCR_LANG` names a CJK language, for Chinese, Japanese and Korean alike. The language is never guessed: Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) with no kana are never guessed as Chinese or Japanese.

With a CJK language set, the pages carry a CHECK "CJK OCR: needs a person", because CJK OCR is often wrong, and multi-column CJK lists may be read across the columns. (The same words also mark, later in review.md, the CJK pages whose AI reading is a draft: see [CJK OCR](cjk-ocr.md).)

When no CJK is found, every page is still read, so a CJK glossary in an English scan is not missed. With more than 12 pages to OCR, the check is shortened:
- **without a CJK pack in `OCR_LANG`,** it stops at the first CJK page, since the PDF stops either way. The message says how many pages were checked.
- **with one,** 8 pages spread through the PDF are read, and a full run lists the CJK pages from the OCR text itself.

**Up to six pages at a time** (#220, #227): intake's own Tesseract checks (this one, the script detection, the text-layer test and the check of an existing OCR layer's sample pages) read up to 6 pages at once, each Tesseract on one thread (`OMP_THREAD_LIMIT=1`). They read the same as one at a time: every page's result, and the intake record, are byte-identical. The answers still come in page order, so a check stops at the same page and counts the same pages; pages read ahead past a stop are finished and dropped. While one page takes long, the ones after it go on, up to 18 pages ahead. When another PDF needs places too, only 6 are, so little is read that a stop makes unnecessary. For an existing OCR layer, the pages of the four searches for CJK text (the sample pages, the pages that look like pictures, the glossaries and the pages with many unread marks) go into one queue, each page once.

The six are places that all PDFs processed on the computer at the same time share, whether the app, a batch or the terminal started them. A PDF that runs alone uses all of them; several take turns, so a short PDF never waits behind all the pages of a long one, and there are never more than six at work. A computer with fewer than 8 cores has fewer places (three quarters of its cores). A place is a file lock that the system frees when its process ends, so a run that was stopped never blocks the others. When the folder for these locks can't be used, the pages are worked on without the shared limit, with the same result, and the log says so once per step. `TESSERACT_JOBS=1` asks for one at a time (see [Options](options.md#untagged-pdfs-intake)). OCRmyPDF, which writes new OCR text, manages its own pages and doesn't take these places. The helpers for other page work take them too (see [Page work in several processes](#page-work-in-several-processes)).

### Vertical text

Vertical CJK reads poorly with the horizontal packs. So on pages where horizontal probing finds at least 3 distinct clean CJK letters, or 5 CJK characters at 60%+, without already confirming strong horizontal CJK, up to 3 of those pages are read again with the installed `_vert` packs. A vertical trial counts as CJK only when it passes `cjk_page_strong()` with median confidence 85% or higher (filtering out English-scan vertical noise). In some typefaces a vertical page reads as nothing at all with the horizontal packs. So when no page shows strong CJK, up to 3 pages where those packs read 20 letters or fewer, in any script, although at least 1% of the page is ink, get the same vertical trial. Both samples are spaced evenly from the first such page to the last. Each page counts only for itself: a page that reads as vertical CJK says nothing about the others, and the message names the weak pages that stay unsure.

When the `_vert` packs read clearly more clean CJK on most trial pages, the stop message suggests adding the `_vert` pack (for example `OCR_LANG=jpn_vert+jpn+eng`). With an `OCR_LANG` that has none, a CHECK says so.

**When `FORCE_OCR=1` replaces an unusable text layer,** the pages are not read with the CJK packs before OCR, and the PDF does not stop for its language. Instead, CJK text found in the text layer or by Tesseract's script detection on image-only pages is a CHECK "OCR language" when the language OCR uses has no CJK pack. It lists the pages to be OCR'd in `--plan-only`, and the pages that got OCR text in a full run. The scripts found are always recorded, and a language with no installed pack is flagged. With a usable text layer, `FORCE_OCR=1` changes nothing: only image-only pages are OCR'd, and they are read with the CJK packs first, as above.

## 4. OCR

OCRmyPDF 17 OCRs only pages with no text. Pages with text are copied untouched; images are not recompressed, and the file is not converted to PDF/A.

- **Low-resolution scans:** scans under 300 dpi are read enlarged (the page image itself is unchanged), and flagged. In `--plan-only` this is a note, since the run itself flags only the pages that keep OCR text.
- **Pictures, not text:** an image-only page whose OCR text is not text-like gets no OCR text. It is a picture (a cover, a Part opener), and goes to the figure step for alt text. The test: fewer than 15 words, or fewer than 60% of its tokens are words.
  - **What OCR read there is kept (#227).** Before the text is taken off such a page, `_intake/no_text_kept.pdf` keeps the page's invisible text without its image, and `no_text_kept.json` keeps the words, their places and the number of text pieces. The text is not in `intake.pdf`. When these files can't be written, intake goes on: `ocr.no_text_kept` in `intake.json` has the words and the reason (`failed`), and the text can't be put back.
  - **A person decides about each of these pages:** the picture is all there is, the text belongs in the PDF, or the text has to be added by hand. Until then "OCR Text Approval" stays open ([Scanned pages without OCR text](review-ocr.md#scanned-pages-without-ocr-text)).
- **Unmapped characters:** characters the OCR font could not map are counted.
- **Junk check:** on each page that keeps OCR text, tokens with symbols (# @ ® & …), capital clusters with no vowel ("MBH"), or letters mixed with digits are counted. 5% or more of 30+ tokens is a CHECK "OCR text looks like junk".

### An unusable text layer

When the text layer is unusable, the PDF **stops**, flagged, unless `FORCE_OCR=1` is set. Then every page is OCR'd anew: each page becomes an image, with new invisible OCR text, and the publisher's text layer is replaced, which review.md marks as a CHECK.

**`FORCE_OCR=1` is unverified.** In testing, the after-OCR check stopped every PDF it was tried on (see [Forced OCR in testing](#forced-ocr-in-testing)). Until this is resolved, a PDF with an unusable text layer goes to a reviewer.

## 5. Auto-tag

OpenDataLoader (local mode) adds a tag tree: headings, paragraphs, lists, tables, figures, captions and links. Running heads and page numbers become artifacts. When there is OCR text, the invisible OCR text is tagged too.

**Whole-page scans.** The tagger tags each scanned page's image as a Figure, covering the whole page. A Figure that is only that image is then marked as decoration: it is the page itself, not a figure. This happens:
- on pages with an existing OCR layer (#128), and on pages intake OCR'd itself, only when the page is a page of text.
  - The page is measured: rendered at 100 dpi, with the OCR text's boxes masked out (where the text stands as seen, on a turned page too), how much ink is left (gray below 200, so thin lines of a drawing count). A page of plain text leaves almost none. A photo, a plate, a map or a drawing leaves a lot.
  - When 1% of the page or less is ink outside the text, the scan becomes decoration; above that, it stays a figure, for the AI or a reviewer to describe.
  - Earlier, every page intake OCR'd lost its scan figure, so a plate with a caption long enough to keep its OCR text was decorated.
  - **A page whose text may not be usable keeps its scan as a figure (#227),** whatever its ink: a page printed sideways or upside down, or one whose text is in pieces (see [Pages printed sideways](#an-existing-ocr-layer-on-scanned-pages)). There the picture may be the only usable copy of the page, so the AI or a reviewer describes it, and the executor doesn't hide it on the AI's decision alone (see [Work order](work-order.md#page-scans-whose-text-may-not-be-usable)).
    - A page whose text is mostly numbers, such as a table, is left out: it holds at least 150 pieces of text, and at least 70% of them are numbers, which read well, so its scan becomes decoration like that of any page of text.
    - The record gives these pages a reason of their own (`kept_text_unusable` in `page_scans`, `scan_images_kept_text_unusable` in `ocr`), beside the pages kept because the image holds more than text.
    - A run that reuses an earlier intake keeps that intake's result until intake runs again.

**The 1% line is interim: no line separates the pages.** 96 existing-layer pages from 21 PDFs were labelled by eye from contact sheets before they were measured (`runs/127-intake-cover-figures/labels/`, local only):

| Label | Pages | Ink outside the text |
|---|---|---|
| text | 55 | 0–4.95% (26 over 1%: text in boxes or ruled tables, kanji stroke-order boxes, Japanese with ruby, a title page in a ruled frame, and CJK pages under a Latin layer, which the CJK stop above takes instead) |
| picture | 24 (photo plates, maps, botanical line drawings, a manuscript, a letter card) | 2.69% and up |
| mixed (text with a map, a diagram, a drawing or photos) | 17 | 0.58% and up (3 under 1%: a captioned tree diagram at 0.58%, chapter-opening art at 0.74%, a title-page drawing at 0.88%) |

So both errors happen at any line. A page of text kept as a figure goes to the AI as a picture; a picture decorated is lost without a word, so it never gets alt text.

The first error costs too. The page's text is read twice when the AI's alt text repeats it, because screen readers still read the OCR text beside the Figure. The AI would also be writing the PDF's text, which the AI never does. And on a page whose CJK text a person kept out of the layer ("Keep the existing OCR text"), alt text would be the only copy of that text.

So the digest marks each kept page scan (`kept_by_picture_test`, with the measure), and the prompts ask for a description of the picture, never the page's text. Copied text is counted in runs of 20 or more characters that the page's OCR text also has (white space removed; letter case, and the form of quotation marks and accents, ignored). The executor refuses alt text on a kept page scan when:
- half of it or more is copied, or one copied run is 80 characters or more (a transcription), or
- it holds 6 or more Chinese, Japanese or Korean characters the OCR text lacks.

A run is one contiguous piece of the page's text: two short quotes that stand side by side in the alt text are two runs, even when together they reach 80 characters.

The Figure is then left without alt text and listed for a reviewer in review.md ("Alt Text Refused on Page Scans Kept as Pictures").

A shorter copy is written: a description that quotes words the page prints, such as its caption, a name or a title. Such alt text is listed in review.md ("AI Alt Text That Quotes the Page's Printed Text", with its longest quote and, when it quotes more than once, how many characters it copies in all) and its review card says to check it, because a screen reader may read those words twice; the card names how many characters are quoted. Before this rule (December 2026), any 20 copied characters were refused; on 30 scanned books that refused 391 alt texts, of which 386 were descriptions quoting their caption, and none was a transcription of the page. Rerun under this rule (the same saved AI replies), 377 were written and listed to check and 14 still refused; veraPDF's figure rule (7.3-1) then fails only on those 14. The limit for one run was 50 characters at first and is 80 since 24 December 2026 (#227): of the 48 alt texts refused on 107 PDFs, none was a transcription, and 33 were descriptions with one quote of 50 to 69 characters, which are now written and listed. The other 15 have half or more copied and are still refused. A transcription alone is refused at any length from 20 characters, because all of it is copied; one of 50 to 79 characters inside a longer description is written, and its card and review.md name it. The rule is one function, `alt_verdict` in `lib/keptscans.py`, for the executor and the review page. A reviewer's own addition or change on the review page is never refused. When it still copies as much as a refused text, it is written with a note on its card and in review.md.

A reviewer can also keep a refused text as it is, one figure at a time, with "Keep this text as my choice" on its card, unless more than 80% of it is copied or it holds characters the page's text lacks ([Checks as you go](review-page.md#checks-as-you-go)). It is written and stays in the same list as a note, "the AI's text, kept by" and the reviewer's name, with the share copied. All 15 of the texts still refused above could be kept this way.

At 1%, 3 of the 41 picture and mixed pages are decorated (one an informative diagram) and 26 of the 55 text pages are kept; at 2%, 5 picture and mixed pages were decorated and 14 text pages kept. On the cost sample's 33 PDFs, 1% keeps about 620 more page scans than 2% did, and 0.5% about 630 more than 1%. The 12 pages intake OCR'd itself separate cleanly (text 0.01–0.14%, pictures 20.8% and up), but almost all the text pages come from one PDF and none is mixed, so that is thin evidence.

A small photo in a page of text gets no figure of its own until region detection exists. The scan image may be drawn directly in the page or inside a form (the sponsors' scans wrap each page in one); a form another page also uses, or one nested more than 3 deep, is left as tagged and listed ("Page scans not checked").

Pages kept as figures are a note in `intake.md` ("Page scans kept as figures"). The pages kept because their text may not be usable have a note of their own ("Page scans kept, text may not be usable") and are not counted among those whose image holds more than text. In review.md, the intake section names the pages whose scan became decoration, and the pages intake OCR'd whose scan kept its figure.

**Spreads.** The tagger's own reading order mixes the two halves of a spread. On spread pages only, intake reorders the tagger's elements by half:
- the right half first when the text is vertical CJK, with its columns from right to left
- otherwise the left half first, keeping the tagger's order within a half

Only the tree order changes: no page's appearance or text. The CHECK says what was done, not what was planned. In vertical text the body columns run right to left by position, and running heads, page numbers, ruby and stray OCR fragments go where their position falls.

**Column pages of a scanned book (#227).** The auto-tagger finds the columns of a page by the empty strip between them. On a scanned page the page image fills that strip, so the tagger reads straight across both columns. After auto-tagging, intake looks at the tags of the scanned pages. When a page printed in columns is read across them:
1. a temporary copy of the PDF is made without the page images. Only images that cover the page are left out; every other picture and all text stay
2. the copy is auto-tagged, with the same limits as the first time
3. page by page, the PDF's own tags take the order found in the copy: down one column, then the next. Each tag is found in the copy by its page, text and place, and keeps the type it had. Where the copy's order cuts both columns at a blank line they share, the parts of each column are put together again. A column that goes on under a picture is put together too, but only when the picture's caption comes next, text follows it, and text of the other column stands beside the picture. Otherwise the caption may open a new story lower on the page, and the parts stay as the copy has them. When the left column opens with a picture, text at the top of the right column is read with the right column. A single line above or below the text of all the columns (a page number, a short note, the title of a table that follows) belongs to no column and keeps the place the copy gave it

Three things are allowed for when the tags are compared:
- **a running head inside a column's first tag:** the page's top line, when clear space parts it from the text below, doesn't count toward the width of a tag that also holds text below it
- **a glossary or an index:** entries in alphabetical order down the columns are a list, not a table, also when an entry's second line, set in from the edge, has a tag of its own
- **a letter drawn twice for bold:** two tags with the same text in exactly the same place are taken in turn

The new order is used only when the page is then read across its columns less than before. Only the tree order changes. The pages, the text, the set of tags and their index are compared before the new order is used, and the first order stays when anything differs.

A page is left as the tagger read it when:
- a printed table that has no table tags spans its columns (reading it column by column would take its rows apart)
- its text is printed sideways or in vertical lines, or was recognized only in small pieces
- the copy's tags are not exactly the same, two tags can't be told apart, or a tag runs over from another page
- the copy's order is no better

`intake.md` lists the pages put in order as a note ("Column pages put in order") and every page left alone, or only partly put in order, as a CHECK ("Column pages to check") with the reason. A second auto-tagging that fails never stops the PDF: the first order stays and the pages are listed. Spread pages have their own order (above) and are left out here.

Later steps can put such a page right. `verify.py` looks at the order again in the finished PDF, and `review.md` then moves a page from "Column pages to check" to a note, "Column pages put right later", when nothing is left to doubt:
- the page's columns are found, and no text comes late, goes back to an earlier column or jumps back up inside one
- its text isn't printed sideways, and no tag reads straight across two columns, also when one column stands a little lower than the other
- at most a fifth of its tagged text is in notes, captions, figures or tables, which this check leaves out

A page listed for a table without table tags, or for sideways text or text recognized in small pieces, always stays listed. `intake.md` is never changed.

Every PDF with scanned pages gets the first look at its tags. The copy is made and tagged only when a scanned page is read across its columns. The whole step then took about half a minute to under 3 minutes on nine test books of 149 to 481 pages (several running at once), about a third of it for the second auto-tagging.

**Lines of the text hidden by mistake (#227).** The auto-tagger marks a line as decoration when it takes it for a running head or a page number: similar words at the same height on pages near each other. A screen reader then skips it. A photo credit printed under the pictures of two facing pages, or the labels of a map, can be taken for one too. After auto-tagging, intake looks at every line that was hidden this way:
- lines in the top and bottom margins stay hidden, and so do running heads and page numbers just inside them: lines at a height where lines are hidden on five or more pages (within 4 pt) that also have a number at one end, or the same words hidden on three or more pages. The height alone isn't enough, because map labels and photo credits can share one too. A page where the same words are printed much smaller (the line is at least 1.5 times as large) doesn't count, because the title of a part is repeated in the running heads of its pages. A line the PDF itself marked as decoration before tagging stays so too
- one or two other hidden lines on a page are given their tags back. A line that directly follows a paragraph or a caption, at the same left edge, goes on in its tag. Any other line becomes a paragraph of its own after the text above it. When nothing else on the page is read aloud, as with the title of a part on a page of its own, the line is read between the page before and the page after. It stays hidden and is listed when a paragraph goes on across its page or no page with text stands before or after it
- more than two on a page may be the labels of a map or a diagram. They stay hidden, and the page is listed
- a label with a number of its own ("APPENDIX 1", "CHAPTER 2") ends in a number like a running head, but the number isn't the page's. It is given its tag back, wherever it stands, when it is at least 1.5 times as large as the running heads, and listed when another running head stands more than a line nearer the edge. It stays hidden as a running head when its number rises with the page numbers on three or more pages (when no other hidden line has page numbers to compare with: on a quarter of the pages, and it is listed when it is fewer), or, for a larger one, when the very same line is hidden on three or more pages or a page number stands beside it

A line stays hidden and is listed when it may still be a running head (a number at one end, the same words hidden on three or more pages, or the height at which running heads stand on five or more other pages), is too short, isn't printed upright or can't be seen on the page, or when its place in the reading order isn't clear. A line at the height of running heads with a hidden page number beside it is a running head, so it stays hidden and isn't listed. A line passed over because of its place at the top or bottom of the page is listed when it looks like no running head: it directly follows the text of the page (the last line of a table or a caption), stands more than a line below another running head, or is at least 1.5 times as large as the running heads. A single letter, usually a stray mark, is only recorded in `intake.json`.

The result is used only when it passes every check: the pages look the same, the text is the same, all other text keeps its reading order and its tags, each restored line is read in one piece at the expected place, and the tag-tree index leads to it. If a check fails, the earlier file stays and the lines are listed. `intake.md` names the restored lines in a note ("Hidden lines read aloud again") and the others in a CHECK ("Hidden lines to check").

The report lists the ones that may be text in one row on the "Deferred" list, "Lines hidden by the automatic tagging that may be part of the text", with each line's words and page. A page with more than two of them (labels in a map or a picture, or the page's own text) is named by its number of lines. Lines of one or two letters stay in the note, since most are stray marks. The row is no requirement for "Ready to Ship?". A result whose intake ran before this search was added, or before it covered lines near the edges of the page, may lack the row or some of its lines, so run intake again before that book is shipped.

**Spoken text the tagger drops.** Some PDFs mark how a piece of text is spoken with "ActualText". The sponsors' generated cover pages use it for small capitals: the cover's font gives its small capitals the lowercase letters, so the true capitals carry ActualText ("N" where the glyph reads "n"). Some PDFs use it to keep a line-end hyphen from being spoken (a soft hyphen, or a zero-width space).

OpenDataLoader replaces each such span with its own tag and the ActualText is lost: one reader then hears "Japanese now" instead of "Japanese Now", and intake's text check stopped about half of the sponsors' PDFs on their cover for this reason.

Intake puts those spans back, around exactly the glyphs they covered, inside the tagger's own tags. A span it can't place safely is left out and listed as a CHECK ("Spoken text not restored"):
- when the text around it no longer matches the original byte for byte
- when the text is shown with the `'` or `"` operators
- when a span would end inside one of the tagger's text pieces or cross its tags
- when it sits in a form nested too deeply
- when the tagger dropped a span with no text inside it, around an image or a drawing (a letter such as ā drawn as a tiny picture, with ActualText giving its spoken form): it can't be placed by its text.

After the restore, a whole-file check compares every page's spoken-text values with the original's: any value missing (however it was lost) is listed in the same CHECK, and recorded in `checks.actualtext_restored.values_lost`. Restored spans are a note in `intake.md` ("Spoken text restored"), with the values put back (for example "17 × soft hyphen (U+00AD), 3 × zero width space (U+200B)").

**Placeholder alt text.** OpenDataLoader writes alt text on every Figure ("image 12") and every Link ("Annotation"). A screen reader would say those words instead of describing the figure or reading the link's own text, and veraPDF's alt-text rule passes on them.

Intake removes alt text that is exactly one of those two forms; any other alt, such as a link's web address, is kept. The count is a note in `intake.md`. The figures then count as having no alt text: the AI writes it for those it is sent, and the rest are listed for a reviewer (in an earlier test book, 443 of 543). verify's "Figures: none with empty or placeholder alt" row also counts alt such as "image 12" as a placeholder.

**References to nothing (#168).** OpenDataLoader also leaves references in the tag tree that point at text not drawn where they say. A screen reader that follows such a reference finds nothing. On the PDFs measured (54, of which 20 draw their text inside a form), three kinds came up:
- a reference to the page's own text for a run that is really drawn inside the page's form (and that another tag already names)
- a reference to a run that is really on the page before (an earlier test book: 23,334)
- on every PDF whose text is in a form, one Figure per blank page pointing into a shared page image the tagger had already marked as decoration.

Intake removes them right after the page-scan step (`lib/strays.py`), with the index entry each one had, and removes a tag left with nothing in it (unless it carries alt text, spoken text, an expansion or an ID, or something else refers to it). The removal is a note in `intake.md` ("Stray tag-tree references removed").

A reference is kept, and listed as a CHECK ("Stray tag-tree references kept"), when it might be the only pointer to some text: when a run with that number, drawn on its page's form or within two pages, is named by no tag, or when a page or form near it can't be read. apply.py runs the same repair on every PDF, so intakes made before it, and a publisher's tree with the same fault, are repaired too.

**Drawings kept once and shown on several pages (#227).** A PDF can keep a drawing, such as a map used at both ends of a book, only once. The auto-tagger tags the text in it on every page that shows it, so the same text has two tags or more, and a screen reader can read it twice or on the wrong page. After auto-tagging, intake gives every such page but the first its own copy, and the page's tags point to that copy (`lib/formcopies.py`).

- Only a drawing with text that is tagged on more than one page is copied. A copy adds the size of the drawing itself (in the one book it was found in, 2 copies: 3.4 KB of drawing and 6 KB of file in all). Fonts and images stay shared.
- The changed pages are compared first, in appearance and text. If any differs, the drawing stays shared, and the text named by two tags is listed for a person as before.
- It is a note in `intake.md` ("Shared drawing copied"), and only for new intakes: the text of an older one stays as it was tagged.

## 6. Checks

A failed check stops the PDF, with the reason in intake's record:
- **After OCR:** every page looks exactly as before, and only the planned pages gained text. With forced OCR, pages may differ only by anti-aliasing.
- **After auto-tagging:** every page looks the same, and its text is unchanged. A page whose text holds exactly the same characters in a different order passes as "reordered": the tagger re-sequenced text runs. The moved fragments are listed, and the tag tree sets the reading order.
- **Read differently, drawn the same:** the text check reads with PDFium, which merges a letter drawn twice on top of itself and drops some noise characters depending on how text runs are split. When the tagger splits runs, PDFium can read a few characters differently although nothing drawn changed. Such a page passes only when all three hold:
  - (a) it draws exactly the same (every drawing operator through the page and its forms, with the tags left out and split runs joined; numbers to four decimals; each font compared by its program, widths, encoding and Unicode map, not by its name);
  - (b) its ActualText values are the same, in order;
  - (c) a second reader, pdfplumber, which has no merging rules, reads the same text.

  The appearance check still applies to the page. Each page is listed in `intake.json` with what PDFium reads differently, symbols and letters or digits counted apart, and is a note in `intake.md`.
- A tag tree exists.
- Bookmarks, links and page labels are all still there.

How much text the tag tree reaches is recorded.

**Checks on every PDF** (verify.py, tagged or not): characters a screen reader reaches that have no Unicode value (`(cid:N)`, U+FFFD, control codes), and characters with private-use codes, with their code ranges. Each is a CHECK when above 0.

## In review.md

- An "Intake:" line under the header.
- Check rows for:
  - the text-layer test
  - an existing OCR layer ("Existing OCR layer agrees with a fresh OCR reading": CHECK when doubtful, unusable or diacritics are missing)
  - spreads ("One printed page per PDF page": CHECK, with how many pages were reordered)
  - word breaks
  - the OCR, with any low-resolution, language, unmapped-character or left empty-text issue
  - **"OCR text reviewed by a person"**, which stays CHECK until someone records "approved", on the review page's OCR Text section or with `review_ocr.py`. A verdict can also be "sent to a language reader": see [Sign-off](review-finish.md#sign-off-when-a-pdf-is-ready-to-ship).
- An "Intake: OCR and auto-tagging" section with the per-page text-layer scores (a page that was not scored shows why, and which page replaced it), the OCR'd pages, and every flag.

## Asking for the OCR language

The app asks for the language of scanned pages only when it matters ([The home page](home-runs.md#language-of-the-scanned-pages); #45, part 1 of #37). `python3 intake.py <pdf> <out_dir> --languages` runs only the page triage and the script detection of step 3, and writes `<out_dir>/languages.json`. It does no text-layer test, no CJK check and no OCR, so it takes seconds.

**The language matters (asked):**
- Japanese kana (suggests `jpn+eng`)
- Korean Hangul (`kor+eng`)
- Vietnamese letters (`vie+eng`)
- Han characters with no kana, or more than one CJK script: nothing suggested locally, never guessed (the app can ask the AI for a suggestion: [The AI language check](#the-ai-language-check))
- another script, such as Cyrillic or Greek. A math PDF's Greek doesn't count, and IPA and other Latin extensions count as Latin.
- a scanned page with text whose script couldn't be told

With a Latin text layer, English is preselected for the last two.

**It doesn't (no question; the run goes on as before, OCR'd as English):**
- the Latin script only
- no text to read on the sampled scanned pages, such as a cover or a picture. This is kept apart from "Latin".

A weak "Japanese" reading counts as Han characters: asked, with nothing preselected, because Japanese and Chinese are never guessed from a weak reading. Kana in the text layer still suggests Japanese.

**A lone stray reading is set aside** (`STRAY_MAJORITY_MIN`, 4). A script read on only one sampled scan doesn't count when the most-read script has at least 4 readable pages and either the majority is Latin and the stray is another non-CJK script (a "Cyrillic" reading among 11 Latin pages), or the majority is Han characters and the stray is kana or Hangul (one "Korean" reading on a Chinese book, which used to preselect Korean). A CJK reading among Latin pages always counts: a few pages of Chinese, Japanese or Korean in an English book are what the question is for, and intake's CJK check reads every page anyway. A script read on two or more pages, or any reading when the majority has fewer than 4 pages, also counts. The pages set aside are listed in `languages.json` (`evidence.stray_readings`); `scan_scripts` keeps every reading. The full intake's own choices (its test packs and the CJK CHECK) keep every reading too.

**Latin-script scans are OCR'd as English.** On a scan the app sees only the script, not the language, so a Hawaiian, Ilokano or Bikol scan is read with `eng`, as before this question existed. Lost ʻokina or kahakō are then caught at "OCR Text Approval" (a person reads the OCR text). The catalogue language (part 2 of #37, intake: suggest the OCR language) is the later fix.

`run_api.sh` runs it when `ASK_LANG=1` and no `OCR_LANG` is set. It stops with exit 4 only when pages need OCR and their language matters, so the app can ask it. The full intake's CJK check still runs afterwards, as above, and still stops a PDF whose pages to OCR hold CJK text.

### The AI language check

"Suggest language with AI" on the run page (#211 (Intake: suggest OCR language with a small vision-AI check when local detection cannot tell Chinese from Japanese)) is `suggest_ocr_lang.py`, run by the app in two jobs: a free `--dry-run` estimate, then the paid request through Spend. It sends nothing when the PDF was replaced or its costs can't be read, which it checks at its start and right before the request. It is offered whenever "Language of the Scanned Pages" shows with nothing preselected on a single run: the language question (Han-only, mixed or another script), intake's CJK stop, and the re-OCR stop.

- **Pages:** up to 4, in one request. First spread evenly over the pages the local check flagged (the sampled scans Tesseract read as Chinese, Japanese or Korean; the CJK stop's pages; the pages whose images show CJK the OCR text lacks), then topped up from evenly spaced interior scanned pages (up to 3 left out at each end), never a sampled page read as holding no text. Each is drawn at 150 DPI with its long side at most 1,500 px, saved as `_intake/ai_lang_pages/p<N>.jpg`.
  - **More CJK pages first.** A Chinese, Japanese or Korean question with fewer than 4 flagged pages looks for more before topping up, since intake's CJK stop ends at its first CJK page. It reads pages with the stop's own probe (the CJK packs at 300 DPI, the same strong-page test): first the flagged pages' neighbours (±1, ±2), then the last 10% of the pages to OCR (glossaries, character lists), then the rest spread through the book, never a page the stop already read. It ends at 4 CJK pages, 24 pages read or 90 seconds (`lib/ocrlang.py` `SEARCH_PROBES`, `SEARCH_SECONDS`); the page under way finishes first. Measured on 48 CJK books, one at a time on an idle machine (handoff 07 §4): 42 books searched; 38 of them read pages (the other 4 had nothing left to read), taking 35 seconds and 6 pages at the median (29 seconds and 5 pages counting all 42), at most 15 pages, and 8 ended at the 90 seconds (up to 101 seconds with the last page); the pages sent held CJK text on 88% of the places that could, against 48% without the search. The estimate's job line reads "looking for pages with Chinese, Japanese or Korean text" meanwhile. The search is saved in `_intake/ai_lang_cjk_search.json` (the PDF's sha256, the settings, each page read and its counts, the pages found, the seconds) and reused by the paid request and by a second estimate for the same PDF; Spend's fingerprint covers the pages it found. Without Tesseract's CJK packs it is skipped, and `OCR_LANG_SEARCH=off` turns it off.
- **Model:** `anthropic/claude-sonnet-5.6` (`OCR_LANG_AI_MODEL`; Claude models only), since 2026-12-24. On the 72 books and pages of calibration c below it was asked three times. The first two runs are complete, and every answer was right or rightly none. The credit ran out in the third after 16 more right answers, so 56 were never given. An answer Sonnet 5.5 gave before the switch is kept, and its record still names 5.5. The calibrations below were made with Sonnet 5.5, the default before it, which had 213 of 216 right or rightly none and none wrong. First calibrated on 28 CJK books with hand-picked pages (handoff/209-index-bib-and-211-ai-lang/03: 27 right, 1 none). Calibration b (handoff 05) used the production page selection, each set twice:
  - **CJK books, every language offered:** 3 to 5 of 28 wrong in a run, mostly English on books whose CJK text is a glossary or a few glosses. This is why CJK questions offer the CJK packs only.
  - **CJK books, CJK packs only:** no English answer; 1 to 2 wrong CJK packs in a run (Traditional Chinese for a book that mixes Chinese and Japanese, and for one whose few characters mix both forms; in both the 4 pages sent held CJK text on 1 page only). The answer is a suggestion: a person still chooses.
  - **Non-CJK scans and test pages** (a Korean newspaper the script check read as Arabic, Hawaiian, Samoan, Carolinian, Chuukese, English, and test pages in Vietnamese, Tagalog, French, German, Spanish, Hawaiian, Russian and Thai): no wrong answer; none for Russian and Thai, which are not among the app's OCR choices.
  - **Calibration c** (handoff 07, after the CJK page search and the stray-reading rule), each book three times, scored against answers settled from the pages before any request: no wrong answer in 216. On 48 CJK books (calibration b's 28 and 20 more), 43 got a right pack in every run and 5 got none: 4 where none is acceptable (Chinese and Japanese mixed, or no East Asian characters on the pages) and one whose footnotes mix Traditional, Simplified and a Japanese title. On 24 scans with no CJK text or only pictures, every answer was right or none, and one changed between runs (English or Hawaiian or Māori, on a Samoan and English scan: both acceptable).
- **Languages and prompt, by question** (`lib/ocrlang.py` `scope`):
  - **Chinese, Japanese or Korean text:** intake's CJK stop, the re-OCR stop, and a language question whose scans showed Han characters with no kana or Hangul, or kana and Hangul both. The AI may answer only with the installed CJK packs (Chinese (Traditional), Chinese (Simplified), Japanese, Japanese (vertical text), Korean, each with English) or none, with `prompts/ocr_lang_cjk_v1.md` (the wording calibrated in handoff 03: none when the pages hold no East Asian characters). Every CJK pack includes English, so a book that is mostly English loses nothing; an answer of English or another non-CJK language is read as none, with a note.
  - **Another script, or none told:** every installed OCR choice or none, with `prompts/ocr_lang_v1.md` (it also looks at the letters and marks of Latin-script languages).
  - Both prompts never pick between Chinese and Japanese on a few characters the two share, and answer none for substantial passages in two CJK languages. The person's list on the page is the same in both cases; only the AI's choices narrow. Which prompt answered (file and hash) and the languages it was offered are kept in `_intake/ai_lang_suggestion.json` and in `record.json`'s `ocr_lang_ai`.
- **Answer:** strictly one of the codes offered, or none. Another code, a reply not in the form asked for, or an empty reply is read as none, with a note. A reply with no answer says which on the page, with nothing selected: the AI declined (refusal wording, or the finish reason `content_filter`: "This can happen when a page looks like copyrighted text"), returned no answer (an empty reply), or gave an answer that couldn't be read; the record keeps which (`no_answer`) and the reply's first 300 characters (`raw_head`), never shown on the page.
- **Cost:** worst case from the model's prices and the images' sizes, held to `OCR_LANG_MAX_USD` (default $0.10), to the PDF's limit and to the credit, also for a second try. Spend's fingerprint covers the PDF, the pages and their images, the model, the prompt and the languages, so a check that changed since its estimate is refused. An estimate made with another model or prompt than today's is not shown: the page offers "Suggest language with AI" again, for a new one.
- **Files:** `_intake/ai_lang_cjk_search.json` (the CJK page search, when one ran), `_intake/ai_lang_estimate.json` (the estimate) and `_intake/ai_lang_suggestion.json` (the answer, its reason, pages, model, prompt hash and cost), kept with the intake. The cost counts toward `BOOK_MAX_USD` (`lib/costs.py` `book_spent`), and appears in `record.json` (`ocr_lang_ai`, and in `cost_total_usd`) and review.md's run-start cost line.

## Not done yet

- OpenDataLoader's hybrid mode: a second, Docling-based server, which may handle complex tables better: cells that span rows or columns, and tables inside tables.
- Deskewing and despeckling degraded scans.
- Re-reading OCR lines the engine is unsure of, at a higher resolution.
- Flagging PDFs that hold personal information.
- PDF 2.0 files. They are stopped for a reviewer: see [Not supported yet: PDF 2.0](troubleshooting.md#not-supported-yet-pdf-20).
- Measuring the accuracy of the OCR itself (character and word error rates). This needs hand-corrected reference text; the first candidate is `9780824882402.pdf`, PDF pages 381–386.

veraPDF checking is done: see [Verification with veraPDF](verapdf.md).

## For developers

Calibration figures below come from the team's local test books (`samples/candidates/`, not in the repository) and books used for testing before the current samples. They are not named here.

To see what intake would do to a folder of PDFs without changing anything:

```bash
for f in ../samples/untagged/*.pdf; do python3 intake.py "$f" "/tmp/intake-plan/$(basename "$f" .pdf)" --plan-only; done
```

**Thresholds** (5% / 15%, 15 words / 60%, the 25% image and 300-character rules, 5 pages, 100 private-use characters) are named constants at the top of `intake.py`, and recorded in every `intake.json` (`settings.thresholds`). They are starting points to tune on real scores.

### Placeholder trees

`intake.json` `tag_tree` records the elements, MarkInfo, and every Figure's alt text with its page, MCIDs and image box. Alt text is recorded as:
- `placeholder`: alt whose whole text, trimmed and in any case, says nothing: "Decorative element" as Prince writes it, "image", "image N", "figure", "figure N", "graphic", "picture", "photo", "untitled"
- `publisher`: anything else, such as "Photo of …"

### Triage details

- A page counts as empty only when pdfplumber also finds no character on it: PDFium misses most of Acrobat's hidden vertical OCR text. Empty-text pages are listed in `triage.empty_text_pages`; their removal is checked as `checks.empty_text_removed`.
- Private-use characters are recorded as `private_use`; text outside the page area as `outside_page_area`; word breaks as `word_breaks`; spreads as `spreads`, with printed page numbers in `spreads.printed`.
- **Word-break gap:** under 19% of the type size (font size × text matrix), measured between advance widths, which is what a text extractor uses. The cut was calibrated on two Acrobat copies: on an earlier test book's PDF 86, Acrobat ran words together at 14.9–18.3% ("concernedwithChinese", "theWestern", "theWest"), and on 9798880703272 PDF 9 it spaced 19.8% correctly.
- **Spread test:** landscape as displayed (after its /Rotate) means width at least 1.15 × height. The gutter must fall in the middle 40–60% of the width, with 25% or more of the ink on each side. Calibrated on two test books: 17 of 19 pages and 10 of 10, with no false alarm in 178 other books.

### Text-layer test details

- **Sampling:** in a PDF with 40 or more text pages, samples are not taken from the first 5% of them (at least 6 pages), because front matter such as the copyright page is set in small type that OCR reads poorly.
- **Normalising:** quotes, dashes, case, spacing and line-end hyphens. CJK characters and underscores (which OCR never reads as fill-in rules) are left out. Only text inside the visible page area (CropBox) is compared.
- **Sample languages:** `eng`, plus the packs the text layer calls for: kana `jpn`, hangul `kor`, 50 or more Vietnamese letters `vie` (`language.score_lang`).
- **Page score:** the lower of the in-order character error rate and the any-order one (the same characters in any order). Both raw rates are recorded per page (`cer_in_order`, `cer_any_order`); `cer` is the page score. The PDF score is `median_cer`.
- **Not-scored rules:** fewer than 300 characters is counted after normalising. Math means a math font (CMMI, CMSY, CMEX, MSAM, MSBM, Symbol, MT Extra, "Math" …) and 10 or more math symbols or Greek letters in the text layer (20 or more without a math font). Diacritics not read means 20 or more marked letters in the text layer, 1.5 times as many as OCR read. How many pages in the whole PDF fall under each reason is recorded (`unscorable_in_book`).

### OCR-layer test details

- Script models used: `script/Latin`, `script/Japanese_vert+script/Japanese`, `script/Hangul…`, `script/HanS…+script/HanT…`.
- The layer is read with pdfplumber when PDFium sees under half its characters (Acrobat's hidden vertical OCR text).
- **Diacritics rule:** on pages whose error without the marks is 15% or less, the script model reads 5 or more marked vowels a page on average and the layer has under 10% as many. One test book lost ŏ/ŭ as o/u: 82 marked vowels read on 10 pages, 0 in the layer.
- Recorded as `ocr_layer_test`. Calibrated on five test books: a starting point. Math scans score badly (21% and 27% on two of them), because their OCR'd math is junk letters, not math symbols.

### Language details

- Tesseract's script names "Korean" and "Hangul", "Japanese", "Han" are read alike.
- **CJK threshold:** a page holds CJK text when it passes the strong rule above (`cjk_page_strong()`); the older floor (`cjk_page()`) only gives the non-blocking "possible CJK" CHECK. The constants and their calibration (#121, #154, #120) are beside `CJK_PROBE_MIN` in `lib/intake_text.py`.
- **Speed:** with more than 12 pages to OCR, this takes 18–60 s a page on a newspaper scan, hence the shortened check. On an earlier 54-page test PDF, plan-only: about 20 minutes before, now 38 s without `OCR_LANG` and 5 minutes with `kor+eng`. The full run's CJK list also shows in intake.md's "CJK on pages to be OCR'd" row.
- **History:** before 2026-10-24, a Japanese scan went on with `eng+jpn` chosen by intake, which on vertical text gave junk.
- **Vertical trial:** pages with a weak horizontal signal (3 or more distinct clean CJK letters, or 5 or more CJK characters at 60%+) that are not already strong are retried, up to 3 spaced evenly through the PDF, the first and the last among them; a page counts, by itself, when the `_vert` reading passes the strong rule at median confidence 85%+. The `_vert` packs read at most 3 of these pages in all: those, then the CJK pages with most CJK as a trial. The suggestion needs 1.5 times the confident CJK characters on most trial pages. Recorded as `cjk_probe.vertical_trial`. When no page is strong either way, up to 3 pages with ink on at least 1% of them and 20 letters or fewer read (`QUIET_READ`, `QUIET_INK`, `QUIET_SAMPLE`) are tried as well. Every page tried counts toward "most", also one where the `_vert` packs read nothing (when only pages with a strong horizontal reading show CJK, those pages count). `better` lists the pages that read better vertically, and `vertical_pages` the same pages when they are most of them, else none: only `vertical_pages` changes the reading order of two-page spreads. When they are not most of them, the message names the pages that only the `_vert` packs read. `possible_pages` lists the weak pages that stay unsure.

### OCR details

- The command: OCRmyPDF 17 with `--mode skip --pages <image-only pages> --output-type pdf --optimize 0 --oversample 300`. Forced OCR uses `--mode force`.
- **OCRmyPDF's check of the PDF it wrote** (#227): OCRmyPDF ends by reading its whole PDF once more, on one core. Intake lets it write to `-` (standard output), which leaves that check out, and runs the same check (OCRmyPDF's own `check_pdf`, in the Python that its script names) on a copy beside the next steps. No PDF is handed on before the check has passed. When it finds an error, the PDF stops with "OCRmyPDF failed", and `intake.json` holds the check's words in the OCR step. When the check can't be started this way, for example because the installed `ocrmypdf` is not a Python script, OCRmyPDF writes the file and checks it itself. When that shows only after the OCR (no room for the copy, or no new process), OCRmyPDF runs once more, and the log says so.
- **Not text-like:** fewer than 15 word-like tokens, or under 60% of its tokens.
- **Junk calibration:** clean OCR 0%; an earlier test book's Chinese glossary pages 3.8–10.9% with `chi_tra+eng`.

#### Forced OCR in testing

On synthetic test files, OCRmyPDF redrew each page at 400 dpi: as a 1-bit black-and-white image when the page held only black text, and as an 8-bit RGB image when it held a grey or color picture. Either way, 0.31–0.39% of each softened page differed, and the after-OCR check (limit 0.3%) stopped the PDF.

### Auto-tag details

- OpenDataLoader runs with `--format tagged-pdf`, in local mode, with no hybrid server. Its hidden-text filter is turned off when there is OCR text.
- **Spreads:** the tagger's own order is xycut, its default; it has no per-half option. On one test book it switched between halves 7–90 times a page before reordering, and once after. Vertical CJK is recognised from an Identity-V font such as Acrobat's HiddenVertOCR, the vertical-text trial, or a `_vert` pack in `OCR_LANG`.
- **Spreads, recorded:** per page, the switches between halves before and after, and whether the order changed, are recorded (`checks.spreads_reordered`), with the pages left in the tagger's order and why: a tag tree that is not one flat list under Document, or fewer than 2 elements on the page.
- **Column pages, recorded:** `column_order` in `intake.json` (`lib/colorder.py`, #227):
  - `pages_looked_at`, `candidates` (the pages read across their columns), `moved`, and `left`: each page left alone or only partly in order, with a short reason (`colorder.WHY` holds the words `intake.md` prints)
  - `page_images_left_out`: on how many pages of the copy an image was left out
  - `autotag`: the second auto-tagging's seconds, slot, wait and error
  - `check`: what was compared before the new order was used (`pixels_differ`, `text_differs`, `page_count`, `same_tags`)
  - `seconds`, `seconds_first_look`, and `error` when a step failed
- **Hidden lines, recorded:** `hidden_lines` in `intake.json` (`lib/hiddenlines.py`, #227):
  - `restored`: each line's page, text, tag, and whether it went on in a tag that was there (`joined`)
  - `left`: each line that stays hidden, with a short reason (`hiddenlines.WHY` holds the words `intake.md` prints), and `crowded`: the pages with more than two such lines, with their number
  - `to_check`: what the report's row on the "Deferred" list is made from. `lines` holds the page and words of each line that may be text (three letters or more, or two numbers or more, such as a table's row of years; not a line with a page number at one end, a line at the height of the running heads on other pages, or "(continued)" alone), and `many` holds the number of such lines on each page with more than two. Reports of a record made before `to_check` was kept read the words from intake's PDF
  - `decoration_in_the_original`: pages with lines the PDF itself marked as decoration
  - `reused`: true when the lines were looked for in an earlier intake used again. Nothing is given back then: a line that intake would have given back stands in `left` with the reason `reused`
  - `check`: what was compared before the result was used (`pixels_differ`, `text_differs`, `page_count`, `tags`), `seconds`, and `error` when a step failed
- **Column pages, the table test:** a page whose tags stand in rows across the columns is taken for a printed table, unless it is alphabetical down its printed columns (a glossary or an index). `lib/scantables.py`'s likely tables count too, when one spans two or more columns.
- On that test book's PDF 3, the running head of printed page 210 is the 14th element of its half.
- **Placeholder alt removed:** `checks.placeholder_alt_removed` in `intake.json`.
- **Shared drawings:** `checks.form_copies` in `intake.json`: `pages` (that got a copy), `forms`, `copies`, `bytes` (added), `left` (page and why), `used` (false when a page differed: `differs` names it).
- **References to nothing:** `checks.strays` in `intake.json` (`lib/strays.py`): `removed` (page_kids, stm_kids, slots_cleared, elements), `kept` and `kept_listed` (page, MCID, tag, why), `pages`, `skipped` (kids it could not judge: no page, an unreadable stream, an `/MCR` with `/StmOwn`).
  - What a stream draws is read from its own content, named property lists resolved; a stream that can't be parsed judges nothing. A reference into a form is judged by the form's own content.
  - apply.py records the same in `log['strays']`. verify.py counts what is left (`tree.kids_not_drawn`, `tree.runs_named_twice`, and `tree.kids_not_judged` for references it could not check because a page or form could not be read) on the "Tag tree consistent" row, each only when above 0. For text named by two tags inside a form, the row gives every page that draws the form.
  - Text that two tags name is listed near the top of "What Needs a Person", second after a newly failing veraPDF rule, where a reviewer decides in Acrobat which tag keeps it (it never blocks Ready).
- **Spoken text restored:** `checks.actualtext_restored` (spans, pages, values, misfits with the page, the content stream and why), done by `lib/tagfix.py` `restore`. Only `/ActualText` is restored for now (`RESTORE_KEYS`); another property would be one more entry there. Each span is placed by its glyph offset inside its own content stream (the page, or a form by its name path), so a run the tagger split is still found. A stream is restored all or nothing.
- **Read differently:** `checks.after_autotag.read_differently`, one entry per page: the characters PDFium reads differently, how many are letters or digits and how many symbols, and the changes.
  - The drawing check is `lib/tagfix.py` `same_drawing`; a form nested deeper than 3, or a tiling pattern that shows text or draws a form, makes the page fail it, never pass, and makes the spoken-text restore leave the page as tagged. Any other tiling pattern is compared by its own operators (paths and colours), matrix, box and steps.
  - Not compared: shadings, the pixels of images, and annotation appearance streams; the appearance check (pixels) covers those. The restore checks the text's bytes only; where the text is drawn is the appearance check's job, which runs on every page after it.
- **Memory (#129):** at most 2 auto-taggers run at once on the machine, across every job and batch; a third waits, and `intake.json` records the wait.
  - The slots are file locks in one folder per user: `~/Library/Caches/pdfrem/tagger-slots` on macOS and `~/.cache/pdfrem/tagger-slots` elsewhere, or `INTAKE_TAGGER_LOCKS`. Not the temporary folder, which differs between a job, a launchd job and `env -i`, so taggers started from any of them share the same two slots.
  - Each runs with `JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=40` added after any options already set, so a user's own `-Xmx` wins. A PDF over 1,000 pages runs alone (it takes both places, and waits for them) with 50%.
  - On the 16 GB test machine, a 1,467-page book ran out of Java's default (25%); two long books at 40% each finished but pushed 7.3 GB more into swap; one at a time, at 40% or 50%, passed. Tested on a 16 GB machine only.
  - When Java runs out of memory, intake stops with a plain message (the app's card: "This book is too long for the tagging tool's memory"); the error is read from the tool's own output, where Java writes it.
  - **A tagger that outlives its intake:** the locks are released by the system when intake's process ends, even when it is killed, but the Java tagger is a separate process that can go on running (when intake itself is killed directly; the app's own "Stop" ends both). So while the tagger runs, its process number and name are written in the slot's lock file, and a slot whose recorded tagger is still running counts as busy.
  - The process is written within about a tenth of a second of its start (a watcher checks every 0.1 s until it has one, then once a second), so a kill after that leaves the slot busy; a kill within that first tenth of a second still leaves it free while the tagger runs. A check that fails (for example `pgrep` missing) is logged once and the watcher goes on. OCRmyPDF's check, which can run beside the tagger, is passed over.
  - While a PDF waits, the log says why each time it changes, naming a tagger left running by its process number and name ("slot 1: a tagger left running by an intake that ended: process 4211 (java)"); a reused process number whose program is also named `java` keeps the slot busy until that program ends.
  - Not built: also treating any running tagger `java` as busy, without the lock file. With two slots, counting such processes against the slots would need each one tied to a slot, and treating every one as busy would let only one tagger run at a time.
  - **Waiting is not in order:** a PDF waiting for a slot is not served first come, first served. A long PDF needs both slots free at once, so it can wait behind a stream of short PDFs for longer than its own tagging takes. It holds the slots only while the tagger runs (minutes), not for the rest of its processing. The run page says so for a PDF over 1,000 pages: "This is a long book (1,467 pages). Processing can take over an hour.", and a batch row says "(long book)".
  - **A tagger killed by the system** (for example when memory runs out at the system level rather than inside Java) ends without Java's out-of-memory message, so it shows the general card "Text recognition or tagging failed", not the memory card.

### Check details

After auto-tagging, "looks the same" allows a tolerance of 0.05% of a softened 72-dpi page, for sub-pixel glyph shifts where the tagger splits a text run. A page over it gets a second look at 300 dpi, and passes when no quarter-inch tile has more than 50 changed pixels, which a missing character exceeds. The moved fragments of a "reordered" page are listed in `intake.json` and review.md.

The OCR verdict is recorded in `record.json` → `intake.review.ocr_text_approved`: verdict, reviewer, date, reason, pages. The review page's OCR Text section writes the same record, through the same code.

### Page work in several processes

Reading every page of a long PDF is most of the time of the local steps, and the programs that read it (PDFium and pdfplumber) can't work on two pages at once in one process. So `lib/pagework.py` starts helper processes that each open the file and work on a few pages at a time (#227). The results are the same and come back in page order. These parts use it:

| Step | What is spread over the pages |
|---|---|
| Intake | The comparison of the PDF before and after OCR and tagging, the marks that an OCR layer left out, the test whether a page image is a page of text, the second reading of pages in columns, and the search for lines hidden by mistake |
| Audit, apply | The characters and pictures of every page |
| Verify | Whether every page looks the same, and its text before and after |

- **How many:** a helper takes one of the six places above, so there are never more than six at work on the computer, whatever runs at the same time. It gives its place back after about 10 seconds when somebody waits for one.
- **Short PDFs** (fewer than 40 pages) are read by the step itself, since starting helpers takes as long as they save.
- **When a helper fails,** or hasn't answered after 10 minutes, the step works on its pages again and the log says so. An error that a page itself causes stops the step with the same message as before.
- **When a run is stopped,** its helpers end with it.
- **Memory:** a helper needs about 0.1 to 0.4 GB. `PAGE_HELPERS=1` reads with no helpers, for a computer that is short of memory (see [Options](options.md#running-and-reviewing)).

### The language question

`--languages` uses one function, `scripts_seen()`, also used by the full intake. It reads the text layer's scripts, and Tesseract's script detection on scanned pages (#91): `min(12, 5 + scan_pages // 25)` pages with readable text.

It skips up to 3 front and 3 back scanned pages when pages remain to spare, spreads replacement picks across the PDF when a sampled page has no readable text, and caps total attempts at twice the target so an all-picture PDF stops quickly. Low-confidence unreadable readings are still listed in `languages.json`'s `scan_pages` (counted as "no text to read"), but never counted into the scripts returned to full intake.

`languages.json` records:
- whether pages need OCR, how many, and whether their language matters (`ask`)
- what was found (`found`: `latin`, `none`, …) and a suggested OCR language
- the evidence: the text layer's letters by script, and each sampled scanned page's reading.

`intake.json` is not touched, and its reuse check is unchanged.

- **Another script** counts at 50 letters or more and 5% of the text layer's letters.
- **A scanned page has text** when Tesseract's orientation confidence is 4.0 or more (`OSD_TEXT_CONF`). Calibrated on 14 sampled pages of 7 test books: text pages 4.7–20; covers, pictures and Part openers 0.08–3.4, some of them read as "Cyrillic" or "Devanagari".
- **A CJK script reading** (Korean, Japanese, Han) counts from 1.5 (`OSD_CJK_CONF`). A low-resolution Korean newspaper scan read "Korean" at 1.9; with the old threshold it wasn't asked, and its estimate ran 3.5 minutes to intake's CJK stop before the question came. None of the calibration pages under 4.0 read as a CJK script.
- **A weak "Japanese" reading** is one under 4.0. Tesseract's script confidence is not used: it doesn't tell text from pictures.
- When no sampled scan gives any orientation reading (blank pages, or Tesseract's `osd.traineddata` missing), the log says so in one line ("Tesseract gave no orientation reading on any of the N sampled scans"), since every page then counts as "no text".
