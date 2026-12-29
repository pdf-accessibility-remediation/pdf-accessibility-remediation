---
title: CJK OCR
parent: How it works
nav_order: 3
---

# CJK OCR

Scanned PDFs with Chinese, Japanese or Korean text get their text layer from Tesseract (through OCRmyPDF, in
[intake](intake.md)). Tesseract misreads and drops CJK characters, most of all in vertical text, Hanja inside Korean,
furigana and old print. The OCR text is all a screen reader has, and [language tags](languages.md) can only tag text that
exists. This page covers how those pages are read again by the AI and how the readings are attached (#119), and what
the measurements behind it showed.

## How it works

1. **The audit lists the pages** (`audit.py`, `page_reads.json`): every scanned page whose OCR text holds 20 or more
   Chinese, Japanese or Korean characters, as `kind: cjk`, with a page image 2,000 pixels on its long side.
   Also the pages intake's CJK stop named (and those the AI language check's page search found, when it ran on the same PDF), once the book is read again in a Chinese, Japanese or Korean language (`REOCR=1`), whenever their new OCR text holds any such character (intake.json `reocr.cjk_stop_pages`; `cjk_stop: true` in the list): handwriting the OCR barely reads (Sample T12: 9 to 11 characters a page) is still read by the AI.
2. **The page readings step reads them** (`read_pages.py`, the same paid step as Hawaiian pages, see
   [OCR words](ocr-words.md#pages-read-whole)), with its own prompt (`prompts/page_reading_cjk_v1.md`) and its own model:
   `PAGE_READS_CJK_MODEL`, by default Claude Sonnet 5.6, never the work order's. In a run that already holds finished CJK
   readings, these stay, whichever model made them and also when the prompt has changed since, and only the pages without
   one are sent: to the model the setting names, else to the one that made the last finished reading. So no page is paid
   for twice, unless its page image has changed. The AI transcribes the page exactly as
   printed, one printed line (or vertical column) per line, without furigana. A reply that refuses instead of reading is
   recorded as `refused` and never used. The readings go into the work order as `page_readings` with `kind: "cjk"`.
3. **apply.py matches each reading to the OCR's lines** (`lib/cjkocr.py`):
   - the OCR's lines are its text objects (OCRmyPDF writes each line as one `BT … ET`);
   - the reading's lines are paired with them in order, each pair similar enough (`ACCEPT`); between two paired lines,
     the same number of unpaired lines on both sides (at most 3) are paired by order, so a line Tesseract read as junk
     still gets its reading;
   - each paired line's reading is split over the line's OCR words: one to one when the reading has as many words as
     the line, else by character alignment (a character the OCR dropped goes with its neighbour);
   - each word's hidden text is rewritten in place, at the same width, as for Hawaiian pages
     ([Rewriting the OCR text](ocr-words.md#rewriting-the-ocr-text)); verify.py allows exactly these changes;
   - only words with a CJK character, in the OCR text or in the reading, are rewritten. Every other word keeps its OCR
     text (`latin_kept` counts them): on English pages with a few CJK words, readings straightened printed curly quotes,
     wrote Markdown asterisks for italics, an en dash for a hyphen and a note number for a closing quote, none of it
     printed;
   - inside a CJK word, only its CJK characters may change: the reading is taken only when the word's other characters
     (Latin letters, digits, quotes) are the same on both sides, else the word keeps its OCR text (`cjk_words_kept`,
     with the first 50 listed as OCR word and reading): "“Tang唐”" is not straightened to '"Tang唐"', "首都3" keeps its
     note number, "「Ran」" is not made "「ラン」". The one exception is an OCR word with no CJK at all, whose letters were
     noise for CJK the OCR missed ("MEE" read "博物館과"): its letters may go, its digits and marks stay. For this test CJK
     punctuation and full-width forms, Hangul Jamo and the Ext B+ ideographs count as CJK; they don't count towards
     listing a page for a reading (`cjkocr.CJK`), so a page made of them alone keeps its OCR text;
   - a word that keeps its OCR text isn't also read in the word beside it (`cjkocr.once`, #227). "花園 市 GARDENCITY" read
     "花園市 GARDEN CITY" has as many words by chance: the first word would get 花園市 and 市 would stay, so 市 would be read
     twice. The first word gets 花園. It gives 市 up only when the line is then at least as close to the reading, because a page can
     print a character twice;
   - **two languages printed side by side, or a table**, can come out of the OCR as one line across the columns, while the reading
     holds each column in lines of its own (`cjkocr.side_by_side`, #227). Such an OCR line is paired with one line of the reading, and the
     other column's words would be taken out. Two things prevent it, for paired lines only:
     - **Parts.** The line is cut where a gap of more than 1.5 times the type size stands in it (in vertical text, down the column). A piece, or pieces next to each other,
       takes a line of the reading that would be written nowhere, when the two are alike (`PART_MIN`) and share two characters in a
       row. It doesn't when it is as much like its own line, or more like a line that is already written. An OCR line without a pair
       that is more like the reading's line holds it back: that text is on the page already.
     - **Words that stay.** Words that would lose most of their characters keep their OCR text when the reading has those characters
       in a row in text that is written nowhere: two in a row on a line with such a gap, else four or the whole of a short line
       (columns printed too close together to cut).

     The page's log entry lists the parts as `parts` (OCR line, the reading's line, number of words), their OCR text and the text
     read now as `parts_text` (same order), and the words that stay as `kept_elsewhere` and `kept_elsewhere_list`. A word that stays can hold a character the OCR misread, or be stray marks the OCR took
     for characters that also stand in the reading.

     When the AI leaves a printed line out, a similar line from elsewhere on the page can be read in its place, if the OCR missed that
     one: 第三章 圖書館之將來 is then read as 第四章 圖書館之歷史. `unplaced` doesn't count it. A recovered part can also hold a
     misreading by the AI. Neither can be told from a correct part, so the review page lists every part and every word that stayed under
     "Lines That Run Across Columns" (below), where a reviewer who reads the language can compare them with the page.
4. **Furigana Tesseract read as its own line** (type under 70% of the page's usual size, mostly kana, and not paired with
   the reading, which leaves furigana out) is blanked, so a screen reader doesn't read the word twice. Logged like every
   rewrite.
5. **A page whose lines mostly don't match** (under 70% paired: a map, a newspaper, lines the OCR never found) is left as
   it was. Its reading is a draft for a reviewer who reads the language: review.md marks it "CJK OCR: needs a person" (intake's CHECK of the same name, on pages OCR'd with a CJK pack, is another matter: see [Intake](intake.md)).
6. **A reviewer who reads the language checks each page** against the scan, and approves the OCR text on the OCR approval
   with "I can read …" ([OCR review](review-ocr.md)). review.md lists, per page, the lines matched, the OCR words changed and
   examples, and the "CJK page readings" row stays CHECK.
7. **Draft pages are on the OCR approval too**, under "AI Readings of Whole Pages": each draft's reading beside
   its page image, with "Use this reading" and "Leave it out" ([OCR review](review-ocr.md)).
   - A reading is approved by its exact wording (#227), only with "approved" and "I can read …"; on the command line
     `review_ocr.py --cjk-drafts PAGE:CODE`, with the code from `--list-readings`.
   - The next re-apply (Finish on the review page, `review/sessions.py reapply`, which passes page and sha256 to apply.py as
     `APPLY_CJK_CHECKED`) attaches them **as spoken text** (ActualText), never as a replacement for the OCR text: the
     reading's lines are spread over the OCR's lines in order, each OCR line's first word carrying its share and the
     line's other words a single space.
   - Wording changed after its approval is not attached. The page stays a draft, and review.md lists it under "Changed AI
     readings waiting for approval".
   - A verdict recorded after Finish is attached by the next Review again and Finish. Until the PDF holds a chosen reading,
     "OCR Text Approval" stays open and names the page ([OCR review](review-ocr.md)).
   - A page whose approved wording can't be proved, or whose reading changed or is gone in a later apply, is asked about
     again: "Use this reading" or "Leave it out" with a new verdict (`--cjk-drafts` or `--leave-out` on the command line).
   - On a page where OCR found no words there is nothing to attach a reading to. It can't be chosen, and a choice recorded
     earlier is listed in review.md under "Approved AI readings that could not be attached", with "Leave it out" as the step.
8. **Parts of a reading that were not placed are counted and listed** (#227, `cjkocr.unplaced`). A page can pass step 5 and
   still lose part of its reading: a line the OCR has no line for, characters a word kept out (step 3: "首都3" read "首部"), or
   the second half of a line the AI broke in two, where the OCR misread it. Lines of plain English can also match by chance, so that nothing of the
   reading is attached.
   - Each page's entry in `apply.page_readings` says how many Chinese, Japanese and Korean characters the reading holds
     (`reading_chars`), how many of them the finished page's text doesn't hold (`unplaced`), and in which lines
     (`unplaced_lines`: the line's number from 0, the line, its missing characters; every line, up to 200 in a record made before 2026-12-18). A record made before this has none of
     these keys: its pages were not counted.
   - Each line of the reading is compared with the OCR line it was matched to, so a character that stands somewhere else on
     the page doesn't hide its loss. Text that is on the page in another line, or hidden as decoration (a running head),
     isn't counted as missing. The same goes for characters on an OCR line that was matched to a reading line without any, such as a page
     number.
   - review.md names the pages and counts in the "CJK page readings" row, in the page table and as a deferral ("Characters of AI
     readings not placed"). The review page shows each such reading beside its page image.
   - **The OCR words a reading replaced are all listed** (#227). `changes` holds every pair of OCR word and text read instead, `changed_at` the
     OCR line and the reason of each (`replaced`, `blanked`: nothing took its place, `furigana`, `draft`: under an approved reading of the
     whole page) and `ocr_lines` those lines' OCR text. `review/ocr.py`'s `cjk_removed` makes the list on the review page ("OCR Words No Longer
     Read") from it. Words that may be printed come first (`cjkocr.may_be_printed`: Latin words of three letters or more, marked letters,
     initials, numbers and signs the reading doesn't hold, and Chinese, Japanese or Korean characters taken out with nothing in their place).
     review.md names up to 20 of those a page, and says how many more there are. A record made before 2026-12-18 holds at most 200 words a
     page: the list says how many are missing.
   - **The lines that run across columns are all listed** (#227), beside that list: each part and each word that stayed. A page where no
     word was replaced is listed too. `cjkocr.across` reads them from the log. Parts whose OCR text and the text read now are under 80%
     alike (`COMPARE_FIRST`) come first, the least alike at the top. `cjkocr.across_counts` counts them once, for the review page, for review.md and for the grey
     note on the "CJK page readings" row under "Deferred", so the three can't disagree. The note adds no row and no count. review.md names the parts to compare first.
     A record without `parts_text` opens without its parts; its words that stayed are listed.
   - This is for information. The count changes nothing in the PDF, such a page is no draft, and there is nothing to tick: an
     approval of the OCR text doesn't attach the missing part. A reviewer who reads the language compares the reading with the
     page. A missing character isn't always an error in the PDF: where the OCR was right and the AI wrong, the OCR's text is what stays.

The page image never changes, and nothing is read without the step's own estimate and limit (`PAGE_READS_MAX_USD`) and
the PDF's (`BOOK_MAX_USD`). `PAGE_READS=off` turns the step off for Hawaiian and CJK pages alike.

The limit is checked against the most the readings could cost, about $0.09 a page with Sonnet 5.6, not against what they
probably cost (about $0.019). The default limit of $25 therefore stops the readings of a PDF with more than 274 such pages,
although 300 pages cost about $5.60. To read them, raise "AI Reading of Scanned Pages" in the app's Settings, or
`PAGE_READS_MAX_USD` for one run, before the estimate.

## Measurements

### Sonnet 5.6 and Gemini 3.8 Flash (2026-12-24)

The same prompt and the same page images for both models. The scored pages come from born-digital books made to look
scanned, as in the test set below, so their own text is the answer key.

| Pages | Gemini 3.8 Flash: errors, CER | Sonnet 5.6: errors, CER | 5.6 better on | Gemini better on |
|---|---:|---:|---:|---:|
| 111 fresh pages (decides) | 370, 1.55% | 282, 1.18% | 33 | 1 |
| 55 unseen pages, run 1 | 475, 3.21% | 513, 3.47% | 16 | 1 |
| 55 unseen pages, run 2 | 496, 3.36% | 440, 2.98% | 25 | 1 |
| November's 27 pages, run 1 | 321, 2.16% | 311, 2.09% | 12 | 2 |

Only CJK characters are counted. "Better on" counts the pages where one model has fewer errors than the other.

- **The first rule failed.** It asked for fewer errors in run 1 of the 55 unseen pages, and 5.6 had more. One page decides that
  total: 5.6 read the handwriting in a photograph, which the answer key doesn't hold.
- **A second rule was written before the 111 fresh pages were read,** for pages without large pictures, and 5.6 passed it. 114
  were planned. Three never reached Gemini because the credit ran out, and are left out for both models.
- **Real scans:** on 42 scanned pages without an answer key the two readings differ on 16. Two AI judges, who were not told
  which model wrote which reading, preferred 5.6 on 11 and 13 of them and Gemini on 2 and 1. One judge is a Claude model, as 5.6
  is; the other isn't. No person who reads the languages has checked any of it.
- **Stable:** 5.6 gave the same text in both runs on 79 of 82 pages, Gemini on 45.
- **Gemini's extra errors** are mostly variant characters changed (爲 to 為, 経 to 經) and text dropped or moved.
- **Matched back to the OCR's lines** (what apply.py does), 5.6 is still slightly better: a CER of 10.2% against 10.4% on the
  82 pages and 14.4% against 14.9% on the 111, both far below Tesseract alone (13.3% and 18.6%). Fewer pages are left as
  drafts: 4 against 9, and 5 against 12.
- **Refusals:** none in 320 readings by 5.6. The check for them stays.
- **Cost:** $0.0188 a page, about five times Gemini's, so about $5.60 for a 300-page PDF with CJK on every page.

### The first test (2026-11-22)

**The test set** (`pipeline/tools/cjk_ocr_test.py`): 27 pages.
- 20 born-digital pages made to look scanned (200 dpi, grayscale, slight skew, blur, speckle, JPEG), whose own text is
  the answer key: simplified Chinese (6), traditional Chinese (4), Korean (6), Japanese inside English (4). These pages
  come from books and papers, so they stay local.
- 7 synthetic pages typeset with text written for the test, degraded the same way: vertical Japanese (2), vertical
  traditional Chinese, Japanese with furigana, Japanese only, Korean with Hanja (2). `cjk_ocr_test.py synth` makes them.

Scores count CJK characters only: **read** (answer-key characters found, in order), **invented** (characters that match
nothing in the answer key) and **CER** (edit distance over the answer key's length).

| Approach | Read | Invented | CER | Cost, 27 pages |
|---|---:|---:|---:|---:|
| Tesseract as intake runs it (`<lang>+eng`) | 89.7% | 1.9% | 11.2% | free |
| Free: a second pass on CJK and low-confidence lines, vertical models, furigana dropped | 96.0% | 3.4% | 5.7% | free |
| AI reads the hard lines only (Opus 5.5, Sonnet 5.5, Gemini) | 98.1–98.4% | 1.3–1.6% | 2.5–2.8% | $0.53–$1.61 |
| AI reads whole pages: Gemini 3.8 Flash | 98.5% | 0.6% | 1.8% | $0.10 |
| AI reads whole pages: Gemini 4 Carbon | 98.6% | 0.5% | 1.7% | $0.26 |
| AI reads whole pages: Opus 5.5 | 98.6% | 0.5% | 1.6% | $1.05 |
| **Gemini 3.8 Flash's pages matched back to the OCR's lines** (what apply.py does) | **98.3%** | **1.2%** | **2.5%** | $0.10 |

- **By group**, Tesseract as intake runs it read vertical text 0%, Korean with Hanja 38%, Japanese inside English 78%
  and furigana pages with 20% invented. Gemini 3.8 Flash's matched readings: vertical 100%, Korean with Hanja 100%,
  Japanese inside English 98.6%.
- **Whole pages beat hard lines** for every model tried, more accurate and inventing about a third as much, and cost
  less.
- **Stable:** Gemini 3.8 Flash and Gemini 4 Carbon gave the same scores on three runs each.
- **Sonnet 5.5 refused one page** as copyrighted text, the same page on both runs: whole-page reading needs the refusal
  check (`lib/cjkocr.refused`). Gemini 3.8 Flash became the default then, and Sonnet 5.6 replaced it on 2026-12-24.
- **Answer-key artifacts:** the traditional-Chinese group's remaining CER (about 11% for every method) is a map whose
  labels the answer key orders differently, and a PDF that writes 市 as the look-alike 巿. They are not misreadings.
- **Real old print** (5 scanned pages, checked by eye): on clean horizontal pages Tesseract and the AI agree (98–99%); on
  a vertical Japanese newspaper clipping and a dense Korean newspaper with Hanja, Tesseract's text is noise and the AI's
  reads as printed. A whole real run on a synthetic Korean-with-Hanja scan (intake, then this step) took the output
  PDF's text from 37% to 99.7% read, for $0.003.
- **Cost:** about $0.004 a page with Gemini 3.8 Flash, so about $1.10 for a 300-page PDF with CJK on every page (Sonnet 5.6:
  above).

## What it doesn't do yet

- **Approved drafts in Acrobat:** they are ActualText, as #119 asks. #49 found that Acrobat's Read Out Loud and
  selection can skip an ActualText span inside this layer's marked content, and #224 that Read Out Loud on macOS loses a
  word drawn in several pieces that has one, which is why matched pages are written into the OCR text instead. Not yet
  checked in Acrobat on an approved draft; Chrome's reader reads it, Preview gives the OCR text underneath.
- **A PDF with no OCR approval** (an existing OCR layer intake didn't flag) has no place to approve its drafts: they
  stay drafts.
- **The free local OCR improvements** measured above (a second pass, the furigana filter at intake) are not in intake.
- **Spaces between characters of one word:** where Tesseract split one word into two boxes, the rewritten text keeps a
  space between them. Dropping it was tried and measured: OCRmyPDF's word boxes overlap, and without the space pdfium
  drops the characters whose box overlaps the next word's (宮, 觀 on the test pages). Screen readers read the characters
  the same either way.
- **Vertical pages OCR'd as horizontal:** when intake reads a vertical page without a `_vert` pack, its OCR lines are noise
  and too few match: the page goes to a reviewer as a draft (who can approve the reading, step 7). Intake already
  suggests the `_vert` pack. Changing intake to rerun such pages is left to intake's owner.
- **Short CJK pages can lose their OCR text at intake** (found 2026-11-29, #74): intake keeps an image-only page's OCR
  text only with 15 or more space-separated words (`textlike` in `lib/intake_text.py`), and Tesseract's CJK text has few spaces, so a
  page of Korean or Chinese with a few lines of text is kept as a picture, with nothing for a reading to attach to.
  Left to intake's owner.
- **The interim stop for CJK under an English-only OCR layer** (#119) is unchanged: intake is not changed by this
  work. A suggestion for intake's owner: with this step on, a PDF whose existing OCR layer lacks the CJK the image shows
  could go on to an intake OCR pass and then this step, instead of stopping.

## For developers

- `lib/cjkocr.py`: the score, `align_page`, `split_line`, `is_ruby`, `refused`, and the calibrated thresholds
  (`ACCEPT`, `MATCH_MIN`, `GAP_MAX`).
- `pipeline/tools/cjk_ocr_test.py`: the test set and every measurement above (`synth`, `ocr`, `noruby`, `ai`, `align`,
  `score`). Paid requests are cached by their exact content and logged; `--max-usd` and `--total-usd` cap them.
- Tests: `tests/test_cjkocr.py` (the module), `tests/test_cjk_page_readings.py` (an OCRmyPDF-shaped synthetic layer: the
  audit's listing, read_pages.py with a fake OpenRouter, apply.py and verify.py, and run_api.sh end to end).
- Regression book (#74): ko-hanja-scan, two scanned pages of Korean with Hanja made for the test (`tools/cjk_samples.py`).
  Intake's Korean OCR, frozen, reads none of the Hanja; the saved readings (`pages_reply.json`, replayed with
  `PAGES_REPLY=`) match both pages and rewrite 74 OCR words, taking the Hanja read from 0% to 96%.
