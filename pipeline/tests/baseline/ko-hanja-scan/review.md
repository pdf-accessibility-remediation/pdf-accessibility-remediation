# Remediation Review: ko-hanja-scan.pdf

Result: `ko-hanja-scan_remediated.pdf`

2 pages · run December 30, 2026, at 4:39 AM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.049 ($0.025 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: OCR 2 pages · auto-tagged · tagged by OpenDataLoader 2.5.12 · the pipeline worked on `_intake/intake.pdf`; the original was not changed

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.4s · audit 2.6s · reuse saved reply 1.5s · apply 0.9s · verify 1.5s · total 6.9s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- OCR Text Approval: Not Reviewed (OCR text on PDF 1, PDF 2)
- ✓ Safety Checks: Passed
- ✓ Language Tags: Not Applicable
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 7 (4 deferred by the AI · 2 deferred by the pipeline · 3 CHECK rows) · 2 findings have more than one source and are counted under each · 3 more say the same as one counted here  
**AI decisions:** 4 in the work order, applied without review by a person  
**Fixed automatically (no AI):** marked as tagged 1 · title shown in the window 1 · bookmarks built 1  
**veraPDF (WCAG 2.2 machine checks):** 2 WCAG rules failing before (2 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| OCR text not reviewed | PDF 1, PDF 2 | [§1](#1-intake-ocr-and-auto-tagging) |
| Chinese, Japanese or Korean pages: a person who reads the language has not checked them yet (2 of 2 scanned CJK pages read by the AI, 51 OCR words given the printed text: check PDF 1, PDF 2 against the scan) | PDF 1, PDF 2 | [Automated Checks](#automated-checks) |
| Document title to confirm: "ko-hanja-scan" (kept from the source PDF: the AI set no title, so a person confirms this one against the title page) | PDF 1 | [Automated Checks](#automated-checks) |
| Characters of AI readings not placed (2 pages) | PDF 1, PDF 2 | [§7](#7-deferred-by-the-pipeline) |
| The text layer on PDF 1–2 is badly garbled. The title line is unreadable, spacing is wrong, numbers and word… | PDF 1–2 | [§6](#6-deferred-by-the-ai) |
| … and 2 more | | §6 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | OK | 0 untagged characters · 0 untagged objects |
| Untagged paths: none left | OK | 0 untagged paths |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
| CJK page readings: a person who reads the language checked each page read by the AI | **CHECK** | 2 of 2 scanned CJK pages read by the AI, 51 OCR words given the printed text: check PDF 1, PDF 2 against the scan · part of the AI's reading could not be placed in the OCR text, so a screen reader doesn't read it: PDF 1, 17 of 184 Chinese, Japanese or Korean characters; PDF 2, 25 of 251 Chinese, Japanese or Korean characters |
| Page-level figure wrap | OK | no page with only an untagged drawing |
| Empty tags removed when proven empty | OK | 0 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | OK | all grouped |
| No link whose only text is a URL | OK | none |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 0 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 1 bookmarks (built from 1 heading tags) |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 2 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Text layer agrees with OCR of the page (checklist 1.2) | OK | no page had a text layer: every page was OCR'd |
| Words separated in the text layer (checklist 3.4) | OK | yes on every sample page |
| OCR text added where pages had none (checklist 3.1) | **CHECK** | 2 pages (skip mode, Tesseract 5.5.3, kor); CJK OCR: needs a person; OCR text looks like junk (see "Intake: OCR and Auto-tagging") |
| OCR text reviewed by a person | **CHECK** | machine OCR on 2 pages: not reviewed (checklist rule 2; record a verdict on the review page's OCR Text section) |
| Auto-tagging kept every page as it was | OK | appearance and text unchanged on all 2 pages (OCR'd pages: text added) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 0 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | **CHECK** | "ko-hanja-scan" (kept from the source PDF: the AI set no title, so a person confirms this one against the title page) · ko |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 2 WCAG rules failed (2 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | WCAG and PDF/UA rules: 2 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 0 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 2 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 2 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | no sections to compare: the tag tree has none |
| Title is not a file name or placeholder (2.4.2) | OK | "ko-hanja-scan" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | Not Checked | most of this book is scanned or pictures; black and gray scanned text is not measured |

## For a Person to Check

### 1. Intake: OCR and Auto-tagging

The original had no tags. Local tools prepared it before the model saw it; no model wrote or changed any text. Pages: 2 image-only.

- OCR text added (skip mode) on PDF 1, PDF 2. It is machine output: compare it with the page image before it ships.
- The whole-page scan image on PDF 1, PDF 2 is marked as decoration: it is the page itself, not a figure (checklist 5.1).
- **CJK OCR: needs a person**: these pages hold CJK text, OCR'd with OCR_LANG=kor: CJK OCR is often wrong (on an earlier test book's glossary, many entries were junk) and multi-column CJK lists may be read across the columns; a person checks the text and its reading order (PDF 1, PDF 2)
- **OCR text looks like junk**: on these pages 5% or more of the OCR tokens look like junk (symbols, capital clusters with no vowel, letters mixed with digits), e.g. "\00", "|", "=80#\", "\#", "@": a person compares the text with the page image (PDF 1, PDF 2)

### 2. Elements Retyped by the AI (1)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 1 | 성하지 않는다. 그래서옛졸빠과 ※ 가오늘날까지뿌해질수 | H2 | P |

### 3. Scanned Book: The Text Layer Comes from OCR

2 of 2 pages are full-page images. Screen readers read the OCR text, which may contain recognition errors (suspect-token rate 51.9 per 1,000). Spot-check these pages against the scan: PDF 1, PDF 2. Corrections to the text itself are an editorial decision.

### 4. CJK Pages Read by the AI (2 pages, 51 OCR words)

Tesseract misreads and drops Chinese, Japanese and Korean characters, most of all in vertical text, Hanja and small print. The AI transcribed each page image exactly as printed; its lines were matched to the OCR's lines in order, and each matched line's reading was written into the line's OCR words at their own place. The page image is unchanged; screen readers, copying and search now give the printed text. Lines the reading did not match keep the OCR's text. A page whose lines mostly did not match (a map, a newspaper, lines the OCR missed) is left as it was: its reading is a draft for a person. **AI text is a draft: a person who reads the language checks each page against the scan.**

"Characters not in the page's text" counts the Chinese, Japanese and Korean characters of the AI's reading that the finished page doesn't hold: a line the OCR has no line for, or characters that would have replaced something other than Chinese, Japanese or Korean. They are not attached.

| Page | Lines matched | OCR words changed | Characters not in the page's text | Examples (OCR → reading) |
|---|---:|---:|---|---|
| PDF 1 | 10 of 10 | 28 | 17 of 184: 韓紙, 韓紙, 三國時代技術, 朝代, 造紙署, 文書 | 성 → 傷, 졸 → , 빠 → 書冊, 뿌 → 傳, 탄 → , 무리 → 단단, and 22 more |
| PDF 2 | 12 of 16 | 23 | 25 of 251: 製造過程, 纖維, 過程, 方法, 韓紙, 韓紙 … | 촛 → , 모 → 美術品, 슈 → 保存, 빼 → 理, 싸 → , 삐 → 外國, and 17 more |

**OCR words no longer read: 51.** The AI's readings stand in their place. None of them looks like a printed name, number or sign. Every word is listed page by page in the "OCR Words No Longer Read" part of the review page's "OCR Text" section.

### 5. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 2 rules failing (the AI can act on 0, the pipeline on 2, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.1-10 | 2.4.2 | The document catalog dictionary shall include a ViewerPreferences dictionary containing a DisplayDocTitle key, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |

### 6. Deferred by the AI

- **The text layer on PDF 1–2 is badly garbled. The title line is unreadable, spacing is wrong, numbers and words are broken, and symbols such as ※, @ and # stand where other characters (possibly Chinese characters) are likely printed. The pages need to be re-recognized or corrected against the scan.**: A screen reader would speak wrong or meaningless text, and the correct characters cannot be established from the recognized text. [PDF 1–2]
- **The document title is only a file name (ko-hanja-scan). Enter the title as printed on PDF 1.**: The printed title line was not recognized legibly, so no reliable title could be taken from it. [PDF 1]
- **Check the reading order of the lines in the middle and at the foot of PDF 1 and at the top of PDF 2 against the scan. PDF 2 begins with short, isolated fragments that may be misread characters, marginal matter or decoration.**: The recognized lines appear in pieces, and it cannot be told from the text alone where they belong or whether the fragments are real content. [PDF 1, PDF 2]
- **On PDF 1–2, body text is tagged line by line as separate paragraphs. Join the lines into the paragraphs as printed.**: A screen reader treats each printed line as its own paragraph, which breaks sentences apart. [PDF 1–2]

Reviewer note from the AI: Two-page Korean scan about paper made from paper mulberry bark. The language is already set to Korean. The first heading is kept as the only H1, although its recognized text is garbled. The second heading was a line of body text and is changed to a paragraph.

The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. What was not done is listed under "Deferred by the Pipeline".

### 7. Deferred by the Pipeline

- 2 CJK pages read by the AI: AI text is a draft: a person who reads the language checks each page against the scan before the book ships
- Characters of AI readings not placed (2 pages): part of the AI's reading could not be placed in these pages' OCR text, so a screen reader doesn't read it: PDF 1, 17 of 184 Chinese, Japanese or Korean characters; PDF 2, 25 of 251 Chinese, Japanese or Korean characters

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 1 |
| CJK page readings: printed text written into the OCR text | 51 |
| retype → P | 1 |
| bookmarks: built from heading tags | 1 |

## Accessibility Evaluation

A person evaluates this version of `ko-hanja-scan_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `ko-hanja-scan_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

- PAC 2026: WCAG Check: PAC 2026's WCAG check on this version of the PDF. Anything it fails that the report does not list is a gap in the automated checks.
- Title and Language: The title shown in the window is the book's title, and the document language is the book's main language.
- Spot-Check of Pages: A few pages compared with the original in PAC's structure preview: headings, lists, tables and figures as printed.
- Color Alone: No information is given by color alone (WCAG 1.4.1).
- Contrast: Text has enough contrast with its background, including over images and colored areas (WCAG 1.4.3; PAC's contrast checker).
- Images of Text: No images of text where real text could be used; on scanned pages the OCR text stands in (WCAG 1.4.5).
- What Needs a Person: Every item the report lists under "Deferred" was looked at.

**Screen-reader test.** Listen with a screen reader and record which one and its version:

- Title Announced: The screen reader announces the book's title when the PDF opens.
- Document Language and Passages in Other Languages: The text is read in the book's language, and passages in another language are pronounced in theirs (WCAG 3.1.1, 3.1.2).
- Heading Navigation: Moving by heading reaches each part and chapter, at the right level (WCAG 1.3.1, 2.4.6).
- Reading Order on Sample Pages: On a few sample pages, the text is read in the order it is meant to be read (WCAG 1.3.2).
- Figure Alt Text: Each figure's alt text is read, is accurate and gives its purpose; decorative images are skipped (WCAG 1.1.1).
- Tables Read with Their Headers: Moving through a table, each cell is read with its row or column header (WCAG 1.3.1).
- Links Say Where They Go: Each link's text, or its description, says where it goes (WCAG 2.4.4).
- Lists: Lists are announced as lists, with their number of items.
- OCR Pages Read Sensibly: Pages whose text comes from OCR are read as words, not as junk characters.
- Formulas: Each formula is read with the description a person wrote, or is marked for one (math goes to a person).
