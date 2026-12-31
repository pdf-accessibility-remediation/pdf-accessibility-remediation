# Remediation Review: ko-essay.pdf

Result: `ko-essay_remediated.pdf`

2 pages · run December 30, 2026, at 6:01 PM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.049 ($0.024 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.6s · audit 2.7s · reuse saved reply 1.6s · language tags: saved decisions 0.5s · apply 0.8s · verify 3.2s · total 9.4s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Reviewed (2 word forms to decide on the review page)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 2 (0 deferred by the AI · 2 deferred by the pipeline · 1 CHECK row) · 1 finding has more than one source and is counted under each · 1 more says the same as one counted here  
**AI decisions:** 9 in the work order · 2 word forms under "Languages", applied without review by a person  
**Fixed automatically (no AI):** bookmarks built 4 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Work-order decisions not applied: 3 texts to hide as running heads, page numbers or other decoration (the tag holds more than that one piece of text) | PDF 2 | [§6](#6-decisions-not-applied-3) |
| Chinese, Japanese or Korean text mixed with Latin letters in one passage | PDF 1 | [§5](#5-deferred-by-the-pipeline) |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | OK | 0 untagged characters · 0 untagged objects |
| Untagged paths: none left | OK | 0 untagged paths |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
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
| Headings: no skipped levels | OK | H1 1 · H2 3 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 0 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 4 bookmarks (built from 4 heading tags) |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 3 rejected · 0 failed (listed under "Decisions Not Applied") |
| Language tags hold their words | OK | 3 tags checked · 0 not matching their words or language |
| Nothing deferred by the pipeline | **CHECK** | 2 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 0 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "한지 이야기" · ko |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked |
| veraPDF: no rule newly failing or failing more often | OK | WCAG and PDF/UA rules: 1 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 0 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 2 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 2 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | no sections to compare: the tag tree has none |
| Title is not a file name or placeholder (2.4.2) | OK | "한지 이야기" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 2 pages measured |

## For a Person to Check

### 1. Lists and Tables

- Header cells marked by the AI on PDF 1: 1 header row(s), 1 header column(s), 3 cells changed to header cells. Check they are the real headers.

Tables kept as tables (1): check header cells and reading order.

- PDF 1: 4 rows × 3 columns, 3 header cells. "나라 나라 | 이름 이름 | 주원료 주원료"

### 2. Hidden from Screen Readers (artifacts)

- Rule 1, "repeated table header": text matching `나라|이름|주원료` on PDF 2 (top band)
  - Left visible (1 line, counted under "Deferred by the Pipeline"): PDF 2 "나라 이름 주원료": the line is split across tags (the element that holds the line also holds text off the line; the line does not stand apart from the text).

### 3. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 0 rules failing (the AI can act on 0, the pipeline on 0, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

PDF/UA-only, not required for WCAG (not counted):

- 7.1-8: XMP metadata stream (WCAG technique PDF18 uses the Info dictionary Title) (1 before → 0 after), fixed by the pipeline

### 4. Deferred by the AI


Reviewer note from the AI: The table runs from PDF 1 onto PDF 2, and its column-name row is printed again at the top of PDF 2. The header cells hold both printings, so each column name would be read twice. The rule for PDF 2 hides only the repeated printing. Please check that each column name is now read once. The existing heading levels, list and table caption are correct and were kept.

The pipeline could not apply this rule on PDF 2, so the text may still be read twice.

The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. What was not done is listed under "Deferred by the Pipeline" and "Decisions Not Applied".

### 5. Deferred by the Pipeline

- "repeated table header" (rule 1) left visible on PDF 2: the line is split across tags (the element that holds the line also holds text off the line; the line does not stand apart from the text) (1 line)
- CJK mixed with Latin in one run (PDF 1)

### 6. Decisions Not Applied (3)

Rejected by validation or by the pipeline; nothing was half-applied.

- **Text to hide as a running head, page number or other decoration: "repeated table header"** on PDF 2, the text "나라 나라": the tag holds more than that one piece of text.
- **Text to hide as a running head, page number or other decoration: "repeated table header"** on PDF 2, the text "이름 이름": the tag holds more than that one piece of text.
- **Text to hide as a running head, page number or other decoration: "repeated table header"** on PDF 2, the text "주원료 주원료": the tag holds more than that one piece of text.

### 7. Language Tags

Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.

| Language | Word forms | Places |
|---|---:|---:|
| English | 2 | 2 |

Runs of kana tagged Japanese by the fixed rule: 1

**Tagged (2 word forms):**

- "mulberry paper": English · 1 place tagged · PDF 1
- "conservation": English · 1 place tagged · PDF 1

## What Was Changed

| Change | Count |
|---|---:|
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| table: header cells marked (work order) | 3 |
| language: ja Span | 1 |
| bookmarks: built from heading tags | 4 |
| language: en Span (part of a run) | 2 |

## Accessibility Evaluation

A person evaluates this version of `ko-essay_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `ko-essay_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
