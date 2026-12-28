# Remediation Review: romanization-ocr.pdf

Result: `romanization-ocr_remediated.pdf`

49 pages · run December 28, 2026, at 6:19 AM · model `anthropic/claude-sonnet-5.6` · work-order prompt v20 (b3362835e7fd0584) · AI cost $0.310 ($0.0063 per page), from the original AI request on December 28, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: 1 picture page without OCR text · auto-tagged · text layer: not enough pages scored · OCR layer doubtful · OCR layer lacks diacritics · tagged by OpenDataLoader 2.5.12 · the pipeline worked on `_intake/intake.pdf`; the original was not changed

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.3s · audit 14.5s · reuse saved reply 0.4s · apply 6.4s · verify 6.0s · total 27.6s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- OCR Text Approval: Not Reviewed (the existing OCR layer is doubtful (about 12 in 100 characters differ) and missing diacritics); PDF 4 has no OCR text and still needs a decision
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was turned off)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 42 (9 deferred by the AI · 26 deferred by the pipeline · 7 CHECK rows)  
**AI decisions:** 176 in the work order, applied without review by a person  
**Fixed automatically (no AI):** one-item lists turned into paragraphs 41 · bookmarks built 23 · empty tags removed 9 · title shown in the window 2 · OCR fonts given defined glyphs 2 · marked as tagged 1  
**veraPDF (WCAG 2.2 machine checks):** 4 WCAG rules failing before (67 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| OCR text not reviewed | see §1 | [§1](#1-intake-ocr-and-auto-tagging) |
| Headings skip a level: H2 to H4 on PDF 14 (printed 5) | PDF 14 (printed 5) | [§3](#3-headings) |
| Work-order decisions not applied: 1 text to hide as a running head, page number or other decoration (the tag holds more than that one piece of text) · 1 spoken text (it adds or changes words or punctuation) | PDF 22 (printed 13) | [§18](#18-decisions-not-applied-2) |
| Printed tables with no table tag: 1 likely printed table with no table tag (PDF 21 (printed 12)) · 14 areas tabular in part, unclear (PDF 12–13 (printed 3–4), PDF 20 (printed 11), PDF 22–23 (printed 13–14), PDF 25–26 (printed 16–17), PDF 33 (printed 24), PDF 38 (printed 29), PDF 41–42 (printed 32–33), PDF 47 (printed 38), PDF 49 (printed 40)) · 15 have to be tagged by hand | 14 pages, PDF 12 (printed 3) to PDF 49 (printed 40) | [§6](#6-pages-the-audit-marked-for-a-person) |
| Fonts not embedded or missing character maps: 8 not embedded · 8 without a character-to-text map | 48 pages, PDF 1 to PDF 49 (printed 40) | [§10](#10-fonts) |
| … and 37 more | | §1, §16, §17 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | OK | 0 untagged characters · 0 untagged objects |
| Untagged paths: none left | OK | 0 untagged paths |
| Invisible OCR text: every glyph defined | OK | HiddenHorzOCR: blank glyphs added for 12 glyph references on 2 pages (replay: no page changed) |
| OCR words: every printed spelling attached | OK | 10 misread forms given their printed spelling in 12 places |
| Page-level figure wrap | OK | no page with only an untagged drawing |
| Empty tags removed when proven empty | OK | 9 removed |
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
| Headings: no skipped levels | **CHECK** | H1 1 · H2 5 · H3 10 · H4 7 · skipped: H2 to H4 on PDF 14 (printed 5) |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 4 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 23 bookmarks (built from 23 heading tags) |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 2 rejected · 0 failed (listed under "Decisions Not Applied") |
| Printed tables have table tags | **CHECK** | 1 likely printed table with no table tag (PDF 21 (printed 12)) · 14 areas tabular in part, unclear (PDF 12–13 (printed 3–4), PDF 20 (printed 11), PDF 22–23 (printed 13–14), PDF 25–26 (printed 16–17), PDF 33 (printed 24), PDF 38 (printed 29), PDF 41–42 (printed 32–33), PDF 47 (printed 38), PDF 49 (printed 40)) · 15 have to be tagged by hand |
| Nothing deferred by the pipeline | **CHECK** | 26 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | **CHECK** | 8 not embedded · 8 without a character-to-text map |
| Text layer agrees with OCR of the page (checklist 1.2) | **CHECK** | not enough pages scored |
| Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1) | **CHECK** | doubtful: about 12 in 100 characters differ on a typical page (9 sample pages); pages where more than 5 in 100 differ: PDF 26 (printed 17), PDF 35 (printed 26), PDF 39 (printed 30), PDF 44 (printed 35), PDF 49 (printed 40); diacritics missing from the layer (222 marked vowels read, 0 in the layer: PDF 12 (printed 3), PDF 17 (printed 8), PDF 21 (printed 12), PDF 30 (printed 21), PDF 35 (printed 26), PDF 39 (printed 30)) |
| Words separated in the text layer (checklist 3.4) | OK | yes on every sample page |
| OCR text added where pages had none (checklist 3.1) | OK | no image-only page held text |
| OCR text reviewed by a person | **CHECK** | the existing OCR layer is doubtful (about 12 in 100 characters differ) and missing diacritics: not reviewed (checklist rule 2; record a verdict on the review page's OCR Text section). All 222 accented letters a fresh OCR reading found on 6 of the 10 sample pages are missing from the OCR text (PDF 12, PDF 17, PDF 21, PDF 30, PDF 35, PDF 39): the spoken text drops their tone marks and accents there, and most likely on the other pages. Correct the text before approving it (the AI can be asked to read these pages whole; see the OCR documentation).; PDF 4 has no OCR text and still needs a decision |
| Auto-tagging kept every page as it was | OK | appearance and text unchanged on all 49 pages (OCR'd pages: text added) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 0 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Chinese Romanization Self-Study Guide: Comparison of Yale and Pinyin Romanizations; Comparison of Pinyin and Wade-Giles Romanizations" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 4 WCAG rules failed (67 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | 4 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 4 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 48 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 48 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 67 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Chinese Romanization Self-Study Guide: Comparison of Yale and Pinyin Romanizations; Comparison of Pinyin and Wade-Giles Romanizations" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | Not Checked | most of this book is scanned or pictures; black and gray scanned text is not measured |

## For a Person to Check

### 1. Intake: OCR and Auto-tagging

The original had no tags. Local tools prepared it before the model saw it; no model wrote or changed any text. Pages: 48 ocr-layer, 1 image-only.

Text-layer test (checklist 1.2): each sample page was OCR'd at 300 dpi and compared with its text layer.

| Page | Character error | Verdict |
|---|---:|---|
| PDF 8 (printed vii) | — | not scored: images cover 100% of the page |
| PDF 10 (printed 1) | — | not scored: images cover 100% of the page |
| PDF 12 (printed 3) | — | not scored: images cover 100% of the page |
| PDF 14 (printed 5) | — | not scored: images cover 100% of the page |
| PDF 16 (printed 7) | — | not scored: images cover 100% of the page |
| PDF 18 (printed 9) | — | not scored: images cover 100% of the page |
| PDF 20 (printed 11) | — | not scored: images cover 100% of the page |
| PDF 23 (printed 14) | — | not scored: images cover 100% of the page |
| PDF 25 (printed 16) | — | not scored: images cover 100% of the page |
| PDF 27 (printed 18) | — | not scored: images cover 100% of the page |
| PDF 29 (printed 20) | — | not scored: images cover 100% of the page |
| PDF 31 (printed 22) | — | not scored: images cover 100% of the page |
| PDF 33 (printed 24) | — | not scored: images cover 100% of the page |
| PDF 36 (printed 27) | — | not scored: images cover 100% of the page |
| PDF 38 (printed 29) | — | not scored: images cover 100% of the page |
| PDF 40 (printed 31) | — | not scored: images cover 100% of the page |
| PDF 42 (printed 33) | — | not scored: images cover 100% of the page |
| PDF 44 (printed 35) | — | not scored: images cover 100% of the page |
| PDF 46 (printed 37) | — | not scored: images cover 100% of the page |
| PDF 49 (printed 40) | — | not scored: images cover 100% of the page |

- Scanned pages without OCR text, not decided yet: PDF 4. A person compares each with its image on the review page's OCR Text section.
- **Narrow word gaps**: 0.2 narrow word breaks per text page on average (11 in all): gaps narrower than 19% of the type size with no space character (checklist 3.4), where readers such as Acrobat may run words together (e.g. "concernedwithChinese" on bringing PDF 86). Below 10 per page: a note
- **Text layer**: only 0 sample pages could be scored (fewer than 5): the text layer was not tested enough; a person should compare a few pages by eye
- **OCR layer**: the existing OCR layer on the scanned pages and a fresh reading by a different OCR model disagree (median character error 12% on 9 sample pages; worst first): a person compares these pages with the page image. The layer is kept as it is (it may be the library's record) (PDF 26 (printed 17), PDF 35 (printed 26), PDF 39 (printed 30), PDF 44 (printed 35), PDF 49 (printed 40))
- **OCR layer: diacritics**: the page images show diacritics the existing OCR layer lacks (222 marked vowels read on 6 sample pages, 0 in the layer: e.g. ŏ/ŭ lost as o/u). The OCR model reads the marks only roughly, so a person compares the pages; the layer is not changed (PDF 12 (printed 3), PDF 17 (printed 8), PDF 21 (printed 12), PDF 30 (printed 21), PDF 35 (printed 26), PDF 39 (printed 30))
- **Image pages with no text**: image-only pages where OCR found no readable text: left as pictures for the figure step (alt text). Check none is a page of text (PDF 4)
- **Placeholder alt text removed**: the auto-tagger wrote alt text that says nothing (53 figures "image N", 0 links "Annotation"); it was removed, so those figures count as having no alt text (the AI or a person writes it) and each link is read by its own text

### 2. Alt Text Written or Changed by the AI (4)

| Page | Before | After |
|---|---|---|
| PDF 1 | — | University of Hawaiʻi Press logo |
| PDF 6 | — | University of Hawaiʻi Press logo |
| PDF 40 (printed 31) | — | hao⁴-ma³-erh |
| PDF 40 (printed 31) | — | shêng¹-êrh |

### 3. Headings

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 1 | UNIVERSITY of |

Spoken text not applied (see "Decisions Not Applied"): PDF 22 (printed 13), "IV. OVERALL REVIEW EXERCISES‡"

### 4. Elements Retyped by the AI (28)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 2 | Chinese Romanization Self-Study Guide | H2 | P |
| PDF 5 | DENNIS K. YEE | H3 | P |
| PDF 6 | PRESS | H1 | P |
| PDF 6 | OPEN ACCESS | H2 | P |
| PDF 7 (printed vi) | Contents | H1 | H2 |
| PDF 7 (printed vi) | I. Summary of Pinyin Romanization 18 | H2 | P |
| PDF 7 (printed vi) | II. Comparison of Pinyin and Wade-Giles Romanizations 19 | H2 | P |
| PDF 9 (printed viii) | Preface | H1 | H2 |
| PDF 10 (printed 1) | COMPARISON OF YALE AND PINYIN ROMANIZATIONS | H3 | P |
| PDF 11 (printed 2) | II. COMPARISON OF YR AND PY | H1 | H3 |
| PDF 14 (printed 5) | B. Comparison of Initials | H3 | H4 |
| PDF 14 (printed 5) | rem rem | H1 | P |
| PDF 21 (printed 12) | III. IDENTICAL SPELLINGS, DIFFERENT PRONUNCIATIONS | H1 | H3 |
| PDF 22 (printed 13) | IV. OVERALL REVIEW EXERCISES:t: | H2 | H3 |
| PDF 23 (printed 14) | V. ANSWERS TO EXERCISES | H1 | H3 |
| PDF 27 (printed 18) | Comparison of Pinyin and Wade-Giles Romanizations | H1 | H2 |
| PDF 27 (printed 18) | COMPARISON OF PINYIN AND WADE-GILES ROMANIZATIONS | H2 | P |
| PDF 27 (printed 18) | I. SUMMARY OF PINYIN ROMANIZATION | H2 | H3 |
| PDF 27 (printed 18) | A. Tones | H3 | H4 |
| PDF 27 (printed 18) | B. Initials. | H1 | H4 |
| PDF 28 (printed 19) | II. COMPARISON OF PY AND WG | H1 | H3 |
| PDF 32 (printed 23) | s s | H3 | P |
| PDF 32 (printed 23) | e | H3 | P |
| PDF 40 (printed 31) | F. Differences within Wade-Giles System of Romanization | P | H4 |
| PDF 40 (printed 31) | F. Differences Within WG System . Some sources, such as Mathews' Chinese-English Dictionary, use a… | H3 | P |
| PDF 41 (printed 32) | III. IDENTICAL SPELLINGS, DIFFERENT PRONUNCIATIONS | H1 | H3 |
| PDF 43 (printed 34) | IV. OVERALL REVIEW EXERCISES§ | H2 | H3 |
| PDF 45 (printed 36) | V. ANSWERS TO EXERCISES | H1 | H3 |

### 5. Lists and Tables

- Flattened list on PDF 7 (printed vi): "1 1 1 1 2 2 2 / 2 5 7" (column of contents page numbers, not a list)
- Flattened list on PDF 11 (printed 2): "A. Identical Features" (subsection heading, not a list)
- Flattened list on PDF 28 (printed 19): "A. Identical Features" (subsection heading, not a list)
- Flattened list on PDF 30 (printed 21): "B. Comparison of Tones" (subsection heading, not a list)
- Flattened list on PDF 33 (printed 24): "D. Comparison of Finals" (subsection heading, not a list)
- Flattened list on PDF 12 (printed 3): "m a ai ba pa ma bai pai mai f fa d t / n" (syllable table rows)
- Flattened list on PDF 12 (printed 3): "g k / h" (syllable table rows)
- Flattened list on PDF 13 (printed 4): "r ran rang / s sa sai san sang e ei en eng b bei ben beng p pei pen peng m me mei men meng f fei fen…" (syllable table rows)
- Flattened list on PDF 13 (printed 4): "r re ren reng / s se sen seng" (syllable table rows)
- Flattened list on PDF 14 (printed 5): "g gou k kou / h hou sh shou" (syllable table rows)
- Flattened list on PDF 14 (printed 5): "r rou / s sou" (syllable table rows)
- Flattened list on PDF 41 (printed 32): "pan tan kan chan pang tang kang chang / pao tao kao chao te ke che" (syllable columns)
- Flattened list on PDF 29 (printed 20): "m / n 1 f h sh" (table cell contents, not a list)
- Flattened list on PDF 29 (printed 20): "m / n 1 f h sh" (table cell contents, not a list)
- Flattened list on PDF 29 (printed 20): "m / n 1" (table cell contents, not a list)
- Header cells marked by the AI on PDF 29 (printed 20): 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.
- Header cells marked by the AI on PDF 29 (printed 20): 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.
- Header cells marked by the AI on PDF 29 (printed 20): 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.
- Header cells marked by the AI on PDF 29 (printed 20): 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.

Tables kept as tables (4): check header cells and reading order.

- PDF 29 (printed 20): 2 rows × 2 columns, 2 header cells. "| a ai an ang ao"
- PDF 29 (printed 20): 2 rows × 2 columns, 2 header cells. "| e ei en eng OU"
- PDF 29 (printed 20): 2 rows × 2 columns, 2 header cells. "| ua uai uang"
- PDF 29 (printed 20): 2 rows × 2 columns, 2 header cells. "| ia iang iao in ing iu"

### 6. Pages the Audit Marked for a Person

This is a record of what the automated checks found. Nothing was changed because of it.

**Printed tables with no table tag:** their words stand in rows and columns on the scan, but a screen reader reads them as ordinary text. Read from positions only: compare each with its page. The real tables are to be tagged by hand after the review: each line gives the reason.

- PDF 12 (printed 3): tabular in part, unclear, about 12 rows × 5 columns (5 columns, 12 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 13 (printed 4): tabular in part, unclear, about 23 rows × 5 columns (5 columns, 23 rows, short cells, most cells filled); may carry on from PDF 12 (printed 3) (the same columns, no title of its own). Can't be built on the review page: the direction of its print was not checked
- PDF 20 (printed 11): tabular in part, unclear, about 8 rows × 3 columns (3 columns, 8 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 20 (printed 11): tabular in part, unclear, about 10 rows × 4 columns (4 columns, 10 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 21 (printed 12): likely a table, about 14 rows × 6 columns (1 column of numbers, 6 columns, 14 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 22 (printed 13): tabular in part, unclear, about 14 rows × 3 columns (3 columns, 14 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 23 (printed 14): tabular in part, unclear, about 15 rows × 3 columns (3 columns, 15 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 25 (printed 16): tabular in part, unclear, about 24 rows × 5 columns (5 columns, 24 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 26 (printed 17): tabular in part, unclear, about 28 rows × 6 columns (6 columns, 28 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 33 (printed 24): tabular in part, unclear, about 15 rows × 5 columns (5 columns, 15 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 38 (printed 29): tabular in part, unclear, about 6 rows × 3 columns (3 columns, 6 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 41 (printed 32): tabular in part, unclear, about 8 rows × 4 columns (4 columns, 8 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 42 (printed 33): tabular in part, unclear, about 10 rows × 5 columns (5 columns, 10 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 47 (printed 38): tabular in part, unclear, about 24 rows × 6 columns (6 columns, 24 rows, short cells, most cells filled). Can't be built on the review page: the direction of its print was not checked
- PDF 49 (printed 40): tabular in part, unclear, about 14 rows × 3 columns (1 column of numbers, 3 columns, 14 rows, most cells filled). Can't be built on the review page: the direction of its print was not checked

### 7. Scanned Book: The Text Layer Comes from OCR

49 of 49 pages are full-page images. Screen readers read the OCR text, which may contain recognition errors (suspect-token rate 52.5 per 1,000). Spot-check these pages against the scan: PDF 13 (printed 4), PDF 14 (printed 5), PDF 15 (printed 6), PDF 19 (printed 10), PDF 32 (printed 23), PDF 39 (printed 30), PDF 47 (printed 38), PDF 48 (printed 39). Misread words the AI could read from the scan are listed under "OCR Words Given Their Printed Spelling"; other errors stay. Corrections to the text itself are an editorial decision.

### 8. OCR Words Given Their Printed Spelling (10 forms, 12 places)

The OCR misread these words, mostly letters with diacritics (ā or ū read as "ii"). The AI read them from crops of the scan. The OCR text itself now has the printed spelling, so screen readers, copying and search all give it. Check each reading against the scan on its first page.

| OCR text | Printed | Read by | Places | First pages |
|---|---|---|---:|---|
| HAWAI'I | HAWAIʻI | AI | 2 | PDF 1, PDF 6 |
| syiin | syūn | AI | 2 | PDF 18 (printed 9), PDF 22 (printed 13) |
| Hawai'i | Hawaiʻi | AI | 1 | PDF 6 |
| syiing | syūng | AI | 1 | PDF 18 (printed 9) |
| iian | üan | AI | 1 | PDF 28 (printed 19) |
| iie | üe | AI | 1 | PDF 28 (printed 19) |
| iin | ün | AI | 1 | PDF 28 (printed 19) |
| h'i | bǐ | AI | 1 | PDF 46 (printed 37) |
| m'i | mǐ | AI | 1 | PDF 46 (printed 37) |
| liiyezi | lǜyèzi | AI | 1 | PDF 48 (printed 39) |

- 30 suspect forms were checked by the AI. 20 were given no different reading (the OCR may be right, or the print may be unreadable) and left as the OCR read them.
- 20 forms have no reading, the most frequent first: "Hawaii" (4 places, first: PDF 3, PDF 5, PDF 6); "k'o" (3 places: PDF 34 (printed 25), PDF 40 (printed 31), PDF 47 (printed 38)); "k'e" (3 places, first: PDF 39 (printed 30), PDF 40 (printed 31)); "k'uei" (2 places: PDF 35 (printed 26), PDF 46 (printed 37)); "k'ou" (2 places: PDF 40 (printed 31), PDF 48 (printed 39)); "k'ai" (2 places: PDF 44 (printed 35), PDF 48 (printed 39)); "p'iao" (2 places: PDF 45 (printed 36), PDF 48 (printed 39)); "YR:wo" (1 place: PDF 19 (printed 10)); "YR:yu" (1 place: PDF 19 (printed 10)); "YR:ye" (1 place: PDF 19 (printed 10)); and 10 more. A person can add a reading on the review page.
- PDF 3: "Hawaii", number 1 of this word on the page, was read from its own crop, as "Hawaii". Left as the OCR read it.
- PDF 5: "Hawaii", number 1 of this word on the page, was read from its own crop, as "Hawaii". Left as the OCR read it.
- PDF 6: "Hawaii", number 1 of this word on the page, was read from its own crop, as "Hawaii". Left as the OCR read it.
- PDF 9 (printed viii): "Hawaii", number 1 of this word on the page, was read from its own crop, as "Hawaii". Left as the OCR read it.

### 9. Hidden from Screen Readers (artifacts)

- 49 decorative elements ("blank picture", "page scan") on PDF 1, PDF 2, PDF 3, PDF 4, PDF 5, PDF 6, PDF 7 (printed vi), PDF 8 (printed vii), PDF 9 (printed viii), PDF 10 (printed 1), PDF 11 (printed 2), PDF 12 (printed 3), PDF 13 (printed 4), PDF 14 (printed 5), PDF 15 (printed 6), PDF 16 (printed 7), PDF 17 (printed 8), PDF 18 (printed 9), PDF 19 (printed 10), PDF 20 (printed 11), PDF 21 (printed 12), PDF 22 (printed 13), PDF 23 (printed 14), PDF 24 (printed 15), PDF 25 (printed 16), PDF 26 (printed 17), PDF 27 (printed 18), PDF 28 (printed 19), PDF 29 (printed 20), PDF 30 (printed 21), PDF 31 (printed 22), PDF 32 (printed 23), PDF 33 (printed 24), PDF 34 (printed 25), PDF 35 (printed 26), PDF 36 (printed 27), PDF 37 (printed 28), PDF 38 (printed 29), PDF 39 (printed 30), PDF 40 (printed 31), PDF 41 (printed 32), PDF 42 (printed 33), PDF 43 (printed 34), PDF 44 (printed 35), PDF 45 (printed 36), PDF 46 (printed 37), PDF 47 (printed 38), PDF 48 (printed 39), PDF 49 (printed 40)
- Rule 1, "running head, book title": text matching `\d* ?Chinese Romanization Self-Study Guide ?\d*` on PDF 12–48 (printed 3–39)
- Rule 2, "running head, Yale and Pinyin": text matching `\d* ?Comparison of Yale and Pinyin Romanizations ?\d*` on PDF 11–25 (printed 2–16)
- Rule 3, "running head, Pinyin and Wade-Giles": text matching `\d* ?Comparison of Pinyin and Wade-Giles Romanizations ?\d*` on PDF 29–49 (printed 20–40)
- Rule 4, "running head, contents": text matching `Contents` on PDF 8 (printed vii)
- Rule 5, "page number": text matching `vi` on PDF 7 (printed vi)
- Rule 6, "page number": text matching `vii` on PDF 8 (printed vii)
- Rule 7, "page number": text matching `viii` on PDF 9 (printed viii)
- Rule 8, "page number": text matching `1` on PDF 10 (printed 1)
- Rule 9, "page number": text matching `2` on PDF 11 (printed 2)
- Rule 10, "page number": text matching `3` on PDF 12 (printed 3)
- Rule 11, "page number": text matching `4` on PDF 13 (printed 4)
- Rule 12, "page number": text matching `5` on PDF 14 (printed 5)
- Rule 13, "page number": text matching `6` on PDF 15 (printed 6)
- Rule 14, "page number": text matching `7` on PDF 16 (printed 7)
- Rule 15, "page number": text matching `8` on PDF 17 (printed 8)
- Rule 16, "page number": text matching `9` on PDF 18 (printed 9)
- Rule 17, "page number": text matching `10` on PDF 19 (printed 10)
- Rule 18, "page number": text matching `11` on PDF 20 (printed 11)
- Rule 19, "page number": text matching `12` on PDF 21 (printed 12)
- Rule 20, "page number": text matching `13` on PDF 22 (printed 13)
- Rule 21, "page number": text matching `14` on PDF 23 (printed 14)
- Rule 22, "page number": text matching `15` on PDF 24 (printed 15)
- Rule 23, "page number": text matching `16` on PDF 25 (printed 16)
- Rule 24, "page number": text matching `17` on PDF 26 (printed 17)
- Rule 25, "page number": text matching `18` on PDF 27 (printed 18)
- Rule 26, "page number": text matching `19` on PDF 28 (printed 19)
- Rule 27, "page number": text matching `20` on PDF 29 (printed 20)
- Rule 28, "page number": text matching `21` on PDF 30 (printed 21)
- Rule 29, "page number": text matching `22` on PDF 31 (printed 22)
- Rule 30, "page number": text matching `23` on PDF 32 (printed 23)
- Rule 31, "page number": text matching `24` on PDF 33 (printed 24)
- Rule 32, "page number": text matching `25` on PDF 34 (printed 25)
- Rule 33, "page number": text matching `26` on PDF 35 (printed 26)
- Rule 34, "page number": text matching `27` on PDF 36 (printed 27)
- Rule 35, "page number": text matching `28` on PDF 37 (printed 28)
- Rule 36, "page number": text matching `29` on PDF 38 (printed 29)
- Rule 37, "page number": text matching `30` on PDF 39 (printed 30)
- Rule 38, "page number": text matching `31` on PDF 40 (printed 31)
- Rule 39, "page number": text matching `32` on PDF 41 (printed 32)
- Rule 40, "page number": text matching `33` on PDF 42 (printed 33)
- Rule 41, "page number": text matching `34` on PDF 43 (printed 34)
- Rule 42, "page number": text matching `35` on PDF 44 (printed 35)
- Rule 43, "page number": text matching `36` on PDF 45 (printed 36)
- Rule 44, "page number": text matching `37` on PDF 46 (printed 37)
- Rule 45, "page number": text matching `38` on PDF 47 (printed 38)
- Rule 46, "page number": text matching `39` on PDF 48 (printed 39)
- Rule 47, "page number": text matching `40` on PDF 49 (printed 40)
- Hidden lines that look like neither a running head nor a page number (counted under "Deferred by the Pipeline"). Compare each line with the page. If it belongs to the text, select "Let screen readers read this line" beside it in "Review again". If it doesn't, select "Let screen readers skip this line", and it is no longer listed (3):
  - PDF 8 (printed vii) "Contents"
  - PDF 11 (printed 2) "2.The following initials are the same:", hidden in part: "2"
  - PDF 22 (printed 13) "13.lau sung lyan tye gwar jwo", hidden in part: "13"

### 10. Fonts

- **HiddenHorzOCR** (fixed by the pipeline): the invisible OCR layer of the scanned pages used a font whose program held only `.notdef`. Its program was swapped for a blank one in which every character is a defined, empty glyph of the same width (2 font objects, 12 glyph references on 2 pages). Same character codes, same ToUnicode map, same widths, still invisible; a replay of 2 pages showed none looking different and no text changed. The fix does not make the OCR text accurate: recognition errors stay, so spot-check the OCR text against the scan.

The pipeline changes no other font: it never embeds one, replaces a visible one, or rewrites text. These need a person:

- **Not embedded** (8): Helvetica, Helvetica-Bold, Helvetica-BoldOblique, Helvetica-Oblique, Times-Bold, Times-BoldItalic, Times-Italic, Times-Roman. PDF/UA requires embedded fonts (7.21.4.1); a person must embed them with a PDF tool (e.g. Acrobat Preflight) and check that no page changes.
- **No ToUnicode map** (8): Helvetica, Helvetica-Bold, Helvetica-BoldOblique, Helvetica-Oblique, Times-Bold, Times-BoldItalic, Times-Italic, Times-Roman. Text in these fonts may not be read correctly; a map can only be added where every character code's meaning is certain.

### 11. Spoken Text (ActualText) Checked Against the Print (0 accepted with differences, 1 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- **Rejected**, PDF 22 (printed 13): the text in the PDF reads "IV. OVERALL REVIEW EXERCISES:t:" → spoken "IV. OVERALL REVIEW EXERCISES‡"

### 12. Contents Pages Read from Their Printed Lines (1 built, 1 left as they were)

The contents tags on these pages were built from the printed lines, one entry for each title and its page number. The text and the page look the same. An item without a page number can be a heading, such as a part title, or a piece of the entry beside it, such as an author's name or a second line. Compare those items with the page. This list is not counted. A page left as it was that should have contents tags is counted once: under "Deferred by the Pipeline", or in the AI's own item when it names the page.

- PDF 8 (printed vii): 4 entries built, each with a page number that could be read
- PDF 7 (printed vi): left as it was, because a tag there has spoken text or alt text

### 13. One-item Lists Turned Into Paragraphs by Rule (41)

A list with one item whose label is not a list marker (the auto-tagger took a paragraph's first word or a year for a label) was made one paragraph, label and text together. Listen to a few; a real one-item list can be kept with `keep_lists`.

In 3 of them, the item also held tags of its own, such as a list of chapters. The label and the text before those tags became a paragraph; the tags follow it, in the same order and unchanged.

- PDF 13 (printed 4): label "m": "m min ming mou"
- PDF 13 (printed 4): label "f": "f fou"
- PDF 14 (printed 5): label "t": "t ting tou"
- PDF 14 (printed 5): label "n": "n nin ning nou lin ling lou"
- PDF 15 (printed 6): label "Exercise 4A.": "Exercise 4A. Give PY equivalents for the following YR syllables: a b c d e f"
- PDF 16 (printed 7): label "Exercise 5": "Exercise 5B. PY: ao mao dao kao shao YR:"
- PDF 16 (printed 7): label "Exercise 6": "Exercise 6A. YR: gung nung dzung jung chung PY:"
- PDF 17 (printed 8): label "Exercise 9A": "Exercise 9A."
- PDF 18 (printed 9): label "Exercise 9B": "Exercise 9B. PY: jia qian xiang qiao xie jiong YR:"
- PDF 18 (printed 9): label "Exercise 1": "Exercise 1 lA. YR: ywe jywe syiin jywan chyun lywe PY: - --"
- PDF 18 (printed 9): label "Exercise 1": "Exercise 1 lB. PY: XU nue lil jun quan que qu YR:"
- PDF 20 (printed 11): label "Exercise 12": "Exercise 12. Review of Finals Comparison."
- PDF 20 (printed 11): label "Exercise 12A.": "Exercise 12A. Give the PY equivalents for the following YR syl-lables:"
- PDF 21 (printed 12): label "Exercise 12B.": "Exercise 12B. Give the YR equivalents for the following PY syl-lables:"
- PDF 22 (printed 13): label "Exercise 13": "Exercise 13B. Rewrite the following, PY to YR: a b c d e f"
- PDF 23 (printed 14): label "Exercise 2": "Exercise 2B. YR: ja che shou reng jou chang shai ran"
- PDF 24 (printed 15): label "Exercise 9": "Exercise 9A."
- PDF 25 (printed 16): label "Exercise 9": "Exercise 9B. YR: jya chyan syang chyau sye jyung"
- PDF 25 (printed 16): label "Exercise 1 0": "Exercise 1 0A. PY: qiu diu jiu niu"
- PDF 25 (printed 16): label "Exercise 1": "Exercise 1 lA. PY: yue jue xun juan qun Hie lil"
- PDF 25 (printed 16): label "Exercise 1": "Exercise 1 lB. YR: syu nywe lyujyun chywan chywe chyu"
- PDF 31 (printed 22): label "Exercise 4A": "Exercise 4A. PY: zang cou"
- PDF 32 (printed 23): label "Exercise 4B": "Exercise 4B."
- PDF 32 (printed 23): label "5": "5. Comparative Table of PY and WG Initials. PY: b p m f"
- PDF 32 (printed 23): label "Exercise 5": "Exercise 5. Review of Initials Comparison."
- PDF 33 (printed 24): label "Exercise 5": "Exercise 5B. Rewrite the following WG syllables into PY equiva-lents."
- PDF 34 (printed 25): label "Exercise 6": "Exercise 6A. PY: ge e sheng ren le ke meng WG:" (what it held follows it)
- PDF 36 (printed 27): label "Exercise 1": "Exercise 1 lA. PY: mie tie qie nie WG:"
- PDF 36 (printed 27): label "Exercise 1": "Exercise 1 lB."
- PDF 39 (printed 30): label "Exercise 14": "Exercise 14. Review of Finals Comparison. Exercise 14A. Rewrite the following PY syllables into WG"
- PDF 39 (printed 30): label "Exercise 14": "Exercise 14B. Rewrite the following WG syllables into PY equiv alents."
- PDF 40 (printed 31): label "Exercise 15": "Exercise 15A. PY: chang ger pibaor xiaoshuor fengr WG:"
- PDF 40 (printed 31): label "Exercise 15": "Exercise 15B. WG: hsiao3 t'u4-erh PY:"
- PDF 42 (printed 33): label "Exercise 16": "Exercise 16A. Rewrite the following PY syllables into WG equiv-alents."
- PDF 42 (printed 33): label "Exercise 16": "Exercise 16B. Rewrite the following WG syllables into PY equiv-alents."
- PDF 43 (printed 34): label "Exercise 1 7": "Exercise 1 7 A. Rewrite the following PY combinations into WG equivalents."
- PDF 44 (printed 35): label "Exercise 1 7": "Exercise 1 7B. Rewrite the following WG words and combina tions into PY equivalents."
- PDF 45 (printed 36): label "Exercise 2": "Exercise 2A. chiang1 ch'iu2 hsia4 chin3 ch'iao4 hsing1" (what it held follows it)
- PDF 46 (printed 37): label "Exercise 6": "Exercise 6A. ke1 04 sheng1 jen4 le k'o3 meng4" (what it held follows it)
- PDF 47 (printed 38): label "Exercise 15A": "Exercise 15A. ch'ang4 ke1-erh p'i2-pao1-erh"
- PDF 48 (printed 39): label "Exercise 15B": "Exercise 15B. xiao tur haomar kour shengr"

### 14. Empty Tags (9 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 9 P
- 9 of them were empty parts of tables or lists the work order flattened (e.g. cells whose content had been hidden as decoration)

### 15. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 4 rules failing (the AI can act on 1, the pipeline on 3, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.3-1 | 1.1.1 | Figure tags shall include an alternative representation or replacement text that represents the contents marked with the Figure tag as noted in ISO 32000-1:2008, 14.7.2, Table 323 | the AI (`alt`) | 53 | 0 | fixed | PDF 1, PDF 2, PDF 3, PDF 4, PDF 5, PDF 6, PDF 7 (printed vi), PDF 8 (printed vii), PDF 9 (printed viii), PDF 10 (printed 1), PDF 11 (printed 2), PDF 12 (printed 3), PDF 13 (printed 4), PDF 14 (printed 5), PDF 15 (printed 6), PDF 16 (printed 7), PDF 17 (printed 8), PDF 18 (printed 9), PDF 19 (printed 10), PDF 20 (printed 11), PDF 21 (printed 12), PDF 22 (printed 13), PDF 23 (printed 14), PDF 24 (printed 15), PDF 25 (printed 16), PDF 26 (printed 17), PDF 27 (printed 18), PDF 28 (printed 19), PDF 29 (printed 20), PDF 30 (printed 21), PDF 31 (printed 22), PDF 32 (printed 23), PDF 33 (printed 24), PDF 34 (printed 25), PDF 35 (printed 26), PDF 36 (printed 27), PDF 37 (printed 28), PDF 38 (printed 29), PDF 39 (printed 30), PDF 40 (printed 31), PDF 41 (printed 32), PDF 42 (printed 33), PDF 43 (printed 34), PDF 44 (printed 35), PDF 45 (printed 36), PDF 46 (printed 37), PDF 47 (printed 38), PDF 48 (printed 39), PDF 49 (printed 40) |
| ISO 14289-1 7.21.8-1 | 1.3.1 | A PDF/UA compliant document shall not contain a reference to the .notdef glyph from any of the text showing operators, regardless of text rendering mode, in any content stream | the pipeline | 12 | 0 | fixed | PDF 6, PDF 40 (printed 31) |
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.1-10 | 2.4.2 | The document catalog dictionary shall include a ViewerPreferences dictionary containing a DisplayDocTitle key, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |

### 16. Deferred by the AI

- **Check the text layer against the page images. Tone marks, umlauts, raised tone numbers, apostrophes and syllables are often misread in the romanization examples and exercises.**: The page images are hidden from screen readers, so only the recognized text is read. Errors change the meaning in a guide to romanization. [PDF 10–49 (printed 1–40)]
- **Check the forms printed as k’e and k’ê.**: The same recognized form appears to stand for both spellings, so it was not corrected as a group. [PDF 34 (printed 25), PDF 40 (printed 31)]
- **A Chinese character printed within the paragraph on the independent er and r-suffix needs to be checked and given a correct text reading.**: The character is likely to be missing or garbled in the recognized text. [PDF 40 (printed 31)]
- **Stray characters recognized from the funder and license logos are read as text on the copyright page.**: The logo artwork was interpreted as letters and symbols. [PDF 6]
- **Subsection headings are tagged as list items or paragraphs, such as Finals, Terminal r-suffix, Identical Features, Comparison of Tones, Comparison of Initials and Comparison of Finals. They should be tagged as headings one level below their section.**: They are not tagged as separate headings, or are joined with the text that follows, so they are missing from heading navigation. [PDF 11 (printed 2), PDF 16 (printed 7), PDF 28 (printed 19), PDF 30 (printed 21), PDF 33 (printed 24)]
- **The contents pages need a proper contents structure, with each entry matched to its page number.**: Entries are a mix of lists and paragraphs, and some page numbers are separated from their entries. The pipeline's check found the same: no contents tags on PDF 7 (printed vi). The pipeline has since tagged PDF 8 as a table of contents, with 4 entries built from the printed lines. [PDF 7 (printed vi), PDF 8 (printed vii)]
- **The four syllable tables need to be rebuilt with one cell for each syllable and checked for correct headers.**: Whole rows and columns of syllables are merged into single cells, so headers cannot be matched to individual syllables. [PDF 29 (printed 20)]
- **Check the lists in the exercises and examples. Items, answer rows and running text may be grouped or numbered wrongly.**: The page layout uses columns and numbered rows that were not reliably recognized as lists. [PDF 10–49 (printed 1–40)]
- **Footnotes are read as ordinary paragraphs and are not linked to their markers.**: The footnotes are not tagged as notes. [PDF 12 (printed 3), PDF 22 (printed 13), PDF 28 (printed 19), PDF 34 (printed 25), PDF 37 (printed 28), PDF 43 (printed 34)]

Reviewer note from the AI: Full-page scans, including the cover and the blank page, are hidden because the text layer carries their content. Running heads and printed page numbers are hidden. Two small images on PDF 40 (printed 31) show romanized words and were given those words as alt text. Check that they are not read twice.

### 17. Deferred by the Pipeline

- running head "book title" was not hidden on PDF 12–48 (printed 3–39): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "Yale and Pinyin" was not hidden on PDF 11–25 (printed 2–16): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "Pinyin and Wade-Giles" was not hidden on PDF 29–49 (printed 20–40): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 12 (printed 3): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 13 (printed 4): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 15 (printed 6): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 18 (printed 9): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 19 (printed 10): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 20 (printed 11): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 21 (printed 12): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 23 (printed 14): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 24 (printed 15): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 25 (printed 16): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 37 (printed 28): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 38 (printed 29): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 39 (printed 30): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 41 (printed 32): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 42 (printed 33): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 43 (printed 34): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 44 (printed 35): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 45 (printed 36): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 46 (printed 37): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 48 (printed 39): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 49 (printed 40): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- Lines hidden by the AI's rules that may be part of the text: 3 lines on 3 pages: PDF 8 (printed vii) "Contents"; PDF 11 (printed 2) "2"; PDF 22 (printed 13) "13". Each was hidden as a running head or page number, but its number doesn't follow the page numbers on the pages around it, or its words don't look like a running head of the pages around it. Compare each line with the page. If it belongs to the text, select "Let screen readers read this line" beside it in "Review again". If it doesn't, select "Let screen readers skip this line", and it is no longer listed.
- Notes marked * on 1 page are not tagged as notes: PDF 28 (printed 19): a screen reader reads each one as ordinary text, wherever it stands on the page. Tag each as a note, after the words it belongs to

### 18. Decisions Not Applied (2)

Rejected by validation or by the pipeline; nothing was half-applied.

- **artifact page number (926, 0)**: element is not a single marked-content run
- **actual_text 262 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "IV. OVERALL REVIEW EXERCISES:t:", the spoken text "IV. OVERALL REVIEW EXERCISES‡"

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 2 |
| artifact: "page scan" | 48 |
| artifact: "blank picture" | 1 |
| artifact: "page number" | 23 |
| artifact: "running head, contents" | 1 |
| document: title | 1 |
| document: /Lang | 1 |
| document: empty AcroForm removed | 1 |
| OCR words: printed spelling written into the OCR text | 12 |
| retype → P | 12 |
| retype → H2 | 3 |
| retype → H3 | 9 |
| retype → H4 | 4 |
| one-item list → paragraph (rule) | 38 |
| one-item list → paragraph and what it holds (rule) | 3 |
| flatten: false list → paragraphs | 15 |
| table: header cells marked (work order) | 4 |
| table: cells wrongly tagged as headers set back to data cells | 4 |
| figure: alt text | 4 |
| heading: ActualText | 1 |
| structure: empty tag removed (proven empty) | 9 |
| bookmarks: built from heading tags | 23 |
| contents: entries built from the printed lines | 4 |
| fonts: invisible OCR-layer font given defined blank glyphs | 2 |

Line-end hyphens (checklist 3.3): 0 of 6 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 6 are left as printed (1 sits at a page or column break, or has something between the halves; 5 are in OCR text).

## Accessibility Evaluation

A person evaluates this version of `romanization-ocr_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `romanization-ocr_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
