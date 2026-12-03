# Remediation Review: romanization-ocr.pdf

Result: `romanization-ocr_remediated.pdf`

49 pages · run December 2, 2026, at 10:48 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v13 (98a77acfd96e478e) · AI cost $0.283 ($0.0058 per page), from the original AI request on December 2, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: 1 picture page without OCR text · auto-tagged · text layer: not enough pages scored · OCR layer doubtful · OCR layer lacks diacritics · tagged by OpenDataLoader 2.5.12 · the pipeline worked on `_intake/intake.pdf`; the original was not changed

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.1s · audit 10.9s · reuse saved reply 1.7s · apply 14.0s · verify 11.2s · total 37.9s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- OCR Text Approval: Not Reviewed (the existing OCR layer is doubtful (12% character error) and missing diacritics)
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was not run)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 16 (7 deferred by the AI · 3 deferred by the executor · 6 CHECK rows)  
**AI decisions:** 119 in the work order, applied without review by a person  
**Fixed automatically (no AI):** one-item lists turned into paragraphs 38 · bookmarks built 24 · empty tags removed 9 · title shown in the window 2 · OCR fonts given defined glyphs 2 · marked as tagged 1  
**veraPDF (WCAG 2.2 machine checks):** 4 WCAG rules failing before (67 checks) → 0 after (0 checks) · 0 newly failing

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| OCR text not yet reviewed | see §1 | [§1](#1-intake-ocr-and-auto-tagging) |
| Fonts: embedded and mapped to Unicode: 8 not embedded · 8 without ToUnicode | see §8 | [§8](#8-fonts) |
| Text layer agrees with OCR of the page (checklist 1.2): not enough pages scored | see §1 | [§1](#1-intake-ocr-and-auto-tagging) |
| Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1): doubtful: median character error 11.7% on 9 sample pages; pages over 5%: PDF 26, PDF 35, PDF 39, PDF 44, PDF 49; diacritics missing from the layer (222 marked vowels read, 0 in the layer: PDF 12, PDF 17, PDF 21, PDF 30, PDF 35, PDF 39) | 9 pages, PDF 12 to PDF 49 | [§1](#1-intake-ocr-and-auto-tagging) |
| Reading order jumps back up a column (9 jumps) | PDF 12, PDF 29, PDF 31 | [§12](#12-wcag-checks-verapdf-does-not-make) |
| … and 11 more | | §12, §13, §14 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a person to check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | OK | 0 untagged characters · 0 untagged objects |
| Untagged paths: none left | OK | 0 untagged paths |
| Invisible OCR text: every glyph defined | OK | HiddenHorzOCR: blank glyphs added for 12 glyph references on 2 pages (replay: no page changed) |
| OCR words: every printed spelling attached | OK | 10 misread forms given their printed spelling in 15 places |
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
| Headings: no skipped levels | OK | H1 1 · H2 4 · H3 12 · H4 7 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 4 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 24 bookmarks (built from 24 heading tags) |
| Model reply held one work order | OK | one |
| Executor applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions not applied") |
| Nothing deferred by the executor | **CHECK** | 3 deferred (listed under "Deferred by the executor") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | **CHECK** | 8 not embedded · 8 without ToUnicode |
| Text layer agrees with OCR of the page (checklist 1.2) | **CHECK** | not enough pages scored |
| Existing OCR layer agrees with a fresh OCR reading (checklist 1.2, 3.1) | **CHECK** | doubtful: median character error 11.7% on 9 sample pages; pages over 5%: PDF 26, PDF 35, PDF 39, PDF 44, PDF 49; diacritics missing from the layer (222 marked vowels read, 0 in the layer: PDF 12, PDF 17, PDF 21, PDF 30, PDF 35, PDF 39) |
| Words separated in the text layer (checklist 3.4) | OK | yes on every sample page |
| OCR text added where pages had none (checklist 3.1) | OK | no image-only page held text |
| OCR text reviewed by a person | **CHECK** | the existing OCR layer is doubtful (12% character error) and missing diacritics: not yet reviewed (checklist rule 2; record a verdict on the review page's OCR Text section). All 222 accented letters a fresh OCR reading found on 6 sample pages are missing from the OCR text (PDF 12, PDF 17, PDF 21, PDF 30, PDF 35, PDF 39): the spoken text drops their tone marks and accents there, and most likely on the other pages. Correct the text before approving it (the AI can be asked to read these pages whole; see the OCR documentation). |
| Auto-tagging kept every page as it was | OK | appearance and text unchanged on all 49 pages (OCR'd pages: text added) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 0 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Chinese Romanization Self-Study Guide: Comparison of Yale and Pinyin Romanizations; Comparison of Pinyin and Wade-Giles Romanizations" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 4 WCAG rules failed (67 checks) → after: 0 WCAG rules failed (0 checks) (listed under "veraPDF") |
| veraPDF: no rule newly failing or failing more often | OK | 4 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 4 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | **CHECK** | 3 of 48 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 53 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Chinese Romanization Self-Study Guide: Comparison of Yale and Pinyin Romanizations; Comparison of Pinyin and Wade-Giles Romanizations" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | **CHECK** | 0 empty · 0 long · 2 repeated |

## For a Person to Check

### 1. Intake: OCR and Auto-tagging

The original had no tags. Local tools prepared it before the model saw it; no model wrote or changed any text. Pages: 48 ocr-layer, 1 image-only.

Text-layer test (checklist 1.2): each sample page was OCR'd at 300 dpi and compared with its text layer.

| Page | Character error | Verdict |
|---|---:|---|
| PDF 8 | — | not scored: images cover 100% of the page |
| PDF 10 | — | not scored: images cover 100% of the page |
| PDF 12 | — | not scored: images cover 100% of the page |
| PDF 14 | — | not scored: images cover 100% of the page |
| PDF 16 | — | not scored: images cover 100% of the page |
| PDF 18 | — | not scored: images cover 100% of the page |
| PDF 20 | — | not scored: images cover 100% of the page |
| PDF 23 | — | not scored: images cover 100% of the page |
| PDF 25 | — | not scored: images cover 100% of the page |
| PDF 27 | — | not scored: images cover 100% of the page |
| PDF 29 | — | not scored: images cover 100% of the page |
| PDF 31 | — | not scored: images cover 100% of the page |
| PDF 33 | — | not scored: images cover 100% of the page |
| PDF 36 | — | not scored: images cover 100% of the page |
| PDF 38 | — | not scored: images cover 100% of the page |
| PDF 40 | — | not scored: images cover 100% of the page |
| PDF 42 | — | not scored: images cover 100% of the page |
| PDF 44 | — | not scored: images cover 100% of the page |
| PDF 46 | — | not scored: images cover 100% of the page |
| PDF 49 | — | not scored: images cover 100% of the page |

- **Narrow word gaps**: 0.2 narrow word breaks per text page on average (11 in all): gaps narrower than 19% of the type size with no space character (checklist 3.4), where readers such as Acrobat may run words together (e.g. "concernedwithChinese" on bringing PDF 86). Below 10 per page: a note
- **Text layer**: only 0 sample pages could be scored (fewer than 5): the text layer was not tested enough; a person should compare a few pages by eye
- **OCR layer**: the existing OCR layer on the scanned pages and a fresh reading by a different OCR model disagree (median character error 12% on 9 sample pages; worst first): a person compares these pages with the page image. The layer is kept as it is (it may be the library's record) (PDF 26, PDF 35, PDF 39, PDF 44, PDF 49)
- **OCR layer: diacritics**: the page images show diacritics the existing OCR layer lacks (222 marked vowels read on 6 sample pages, 0 in the layer: e.g. ŏ/ŭ lost as o/u). The OCR model reads the marks only roughly, so a person compares the pages; the layer is not changed (PDF 12, PDF 17, PDF 21, PDF 30, PDF 35, PDF 39)
- **Image pages with no text**: image-only pages where OCR found no readable text: left as pictures for the figure step (alt text). Check none is a page of text (PDF 4)
- **Placeholder alt text removed**: the auto-tagger wrote alt text that says nothing (53 figures "image N", 0 links "Annotation"); it was removed, so those figures count as having no alt text (the AI or a person writes it) and each link is read by its own text

### 2. Alt Text Written or Changed by the AI (4)

| Page | Before | After |
|---|---|---|
| PDF 1 | — | University of Hawaiʻi Press logo |
| PDF 6 | — | University of Hawaiʻi Press logo |
| PDF 40 | — | hao4-ma3-erh (Wade-Giles syllables with tone numbers 4 and 3, with the -erh suffix) |
| PDF 40 | — | shêng1-êrh (Wade-Giles syllable with tone number 1 and the -êrh suffix) |

### 3. Elements Retyped by the AI (29)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 2 | Chinese Romanization Self-Study Guide | H2 | P |
| PDF 5 | DENNIS K. YEE | H3 | P |
| PDF 6 | PRESS | H1 | P |
| PDF 6 | OPEN ACCESS | H2 | P |
| PDF 7 | Contents | H1 | H2 |
| PDF 7 | I. Summary of Pinyin Romanization 18 | H2 | P |
| PDF 7 | II. Comparison of Pinyin and Wade-Giles Romanizations 19 | H2 | P |
| PDF 9 | Preface | H1 | H2 |
| PDF 11 | II. COMPARISON OF YR AND PY | H1 | H3 |
| PDF 13 | Comparison of Yale and Pinyin Romanizations | H2 | P |
| PDF 14 | B. Comparison of Initials | H3 | H4 |
| PDF 14 | rem rem | H1 | P |
| PDF 21 | III. IDENTICAL SPELLINGS, DIFFERENT PRONUNCIATIONS | H1 | H3 |
| PDF 22 | IV. OVERALL REVIEW EXERCISES:t: | H2 | H3 |
| PDF 23 | V. ANSWERS TO EXERCISES | H1 | H3 |
| PDF 27 | Comparison of Pinyin and Wade-Giles Romanizations | H1 | H2 |
| PDF 27 | COMPARISON OF PINYIN AND WADE-GILES ROMANIZATIONS | H2 | H3 |
| PDF 27 | I. SUMMARY OF PINYIN ROMANIZATION | H2 | H3 |
| PDF 27 | A. Tones | H3 | H4 |
| PDF 27 | B. Initials. | H1 | H4 |
| PDF 28 | II. COMPARISON OF PY AND WG | H1 | H3 |
| PDF 30 | 21 | H2 | P |
| PDF 32 | s s | H3 | P |
| PDF 32 | e | H3 | P |
| PDF 40 | F. Differences within Wade-Giles System of Romanization | P | H4 |
| PDF 40 | F. Differences Within WG System . Some sources, such as Mathews' Chinese-English Dictionary, use a… | H3 | P |
| PDF 41 | III. IDENTICAL SPELLINGS, DIFFERENT PRONUNCIATIONS | H1 | H3 |
| PDF 43 | IV. OVERALL REVIEW EXERCISES§ | H2 | H3 |
| PDF 45 | V. ANSWERS TO EXERCISES | H1 | H3 |

### 4. Lists and Tables

- Flattened list on PDF 7: "1 1 1 1 2 2 2 / 2 5 7" (page-number column of contents, not a list)
- Flattened list on PDF 7: "1 1 1 2 2 / 2" (page-number column of contents, not a list)
- Flattened list on PDF 7: "1 1 2 / 2" (page-number column of contents, not a list)
- Flattened list on PDF 7: "1 / 2" (page-number column of contents, not a list)
- Flattened list on PDF 12: "m a ai ba pa ma bai pai mai f fa d t / n" (syllable table fragment, not a list)
- Flattened list on PDF 12: "g k / h" (syllable table fragment, not a list)
- Flattened list on PDF 13: "r ran rang / s sa sai san sang e ei en eng b bei ben beng p pei pen peng m me mei men meng f fei fen…" (syllable table fragment, not a list)
- Flattened list on PDF 13: "f fei fen feng d de dei deng t te teng n ne nei nen neng le lei Ieng / g ge gei gen geng k ke kei…" (syllable table fragment, not a list)
- Flattened list on PDF 13: "r re ren reng / s se sen seng" (syllable table fragment, not a list)
- Flattened list on PDF 14: "g gou k kou / h hou sh shou" (syllable table fragment, not a list)
- Flattened list on PDF 14: "r rou / s sou" (syllable table fragment, not a list)
- Flattened list on PDF 29: "m / n 1 f h sh" (table cell fragment, not a list)
- Flattened list on PDF 29: "m / n 1 f h sh" (table cell fragment, not a list)
- Flattened list on PDF 29: "m / n 1" (table cell fragment, not a list)
- Header cells marked by the AI on PDF 29: 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.
- Header cells marked by the AI on PDF 29: 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.
- Header cells marked by the AI on PDF 29: 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.
- Header cells marked by the AI on PDF 29: 1 header row(s), 1 header column(s), 1 cells changed to header cells; 1 false header cell(s) set back to data. Check they are the real headers.

Tables kept as tables (4): check header cells and reading order.

- PDF 29: 2 rows × 2 columns, 2 header cells. "| a ai an ang ao"
- PDF 29: 2 rows × 2 columns, 2 header cells. "| e ei en eng OU"
- PDF 29: 2 rows × 2 columns, 2 header cells. "| ua uai uang"
- PDF 29: 2 rows × 2 columns, 2 header cells. "| ia iang iao in ing iu"

### 5. Scanned Book: The Text Layer Comes from OCR

49 of 49 pages are full-page images. Screen readers read the OCR text, which may contain recognition errors (suspect-token rate 52.5 per 1,000). Spot-check these pages against the scan: PDF 13, PDF 14, PDF 15, PDF 19, PDF 32, PDF 39, PDF 47, PDF 48. Misread words the AI could read from the scan are listed under "OCR words given their printed spelling"; other errors stay. Corrections to the text itself are an editorial decision.

### 6. OCR Words Given Their Printed Spelling (10 forms, 15 places)

The OCR misread these words, mostly letters with diacritics (ā or ū read as "ii"). The AI read each word from a crop of the scan. Screen readers now speak the printed spelling, and copying gives it (ActualText); the OCR text underneath is unchanged, so a text search still finds the OCR spelling. Apps that ignore ActualText (Preview and other PDFKit readers, some checkers) still show the OCR spelling. Check each reading against the scan on its first page.

| OCR text | Printed (AI's reading) | Places | First pages |
|---|---|---:|---|
| k'e | k'ê | 5 | PDF 39, PDF 40 |
| syiin | syūn | 2 | PDF 18, PDF 22 |
| syiing | syūng | 1 | PDF 18 |
| EXERCISES:t | EXERCISES‡ | 1 | PDF 22 |
| iian | üan | 1 | PDF 28 |
| iie | üe | 1 | PDF 28 |
| iin | ün | 1 | PDF 28 |
| h'i | bǐ | 1 | PDF 46 |
| m'i | mǐ | 1 | PDF 46 |
| liiyezi | lǜyèzi | 1 | PDF 48 |

- 30 suspect forms were checked by the AI; 20 were judged correct as the OCR read them, or unreadable (e.g. "Hawaii"), and left alone.

### 7. Hidden from Screen Readers (artifacts)

- 49 decorative elements ("blank page scan", "page scan (cover)", "page scan") on PDF 1, PDF 2, PDF 3, PDF 4, PDF 5, PDF 6, PDF 7, PDF 8, PDF 9, PDF 10, PDF 11, PDF 12, PDF 13, PDF 14, PDF 15, PDF 16, PDF 17, PDF 18, PDF 19, PDF 20, PDF 21, PDF 22, PDF 23, PDF 24, PDF 25, PDF 26, PDF 27, PDF 28, PDF 29, PDF 30, PDF 31, PDF 32, PDF 33, PDF 34, PDF 35, PDF 36, PDF 37, PDF 38, PDF 39, PDF 40, PDF 41, PDF 42, PDF 43, PDF 44, PDF 45, PDF 46, PDF 47, PDF 48, PDF 49
- "running head (Yale/Pinyin part)": text matching `Comparison of Yale and Pinyin Romanizations` on PDF 11–26
- "running head (Pinyin/Wade-Giles part)": text matching `Comparison of Pinyin and Wade-Giles Romanizations` on PDF 28–49
- "running head (book title)": text matching `Chinese Romanization Self-Study Guide` on PDF 12–48

### 8. Fonts

- **HiddenHorzOCR** (fixed by the pipeline): the invisible OCR layer of the scanned pages used a font whose program held only `.notdef`. Its program was swapped for a blank one in which every character is a defined, empty glyph of the same width (2 font objects, 12 glyph references on 2 pages). Same character codes, same ToUnicode map, same widths, still invisible; a replay of 2 pages showed none looking different and no text changed. The fix does not make the OCR text accurate: recognition errors stay, so spot-check the OCR text against the scan.

The pipeline changes no other font: it never embeds one, replaces a visible one, or rewrites text. These need a person:

- **Not embedded** (8): Helvetica, Helvetica-Bold, Helvetica-BoldOblique, Helvetica-Oblique, Times-Bold, Times-BoldItalic, Times-Italic, Times-Roman. PDF/UA requires embedded fonts (7.21.4.1); a person must embed them with a PDF tool (e.g. Acrobat Preflight) and check that no page changes.
- **No ToUnicode map** (8): Helvetica, Helvetica-Bold, Helvetica-BoldOblique, Helvetica-Oblique, Times-Bold, Times-BoldItalic, Times-Italic, Times-Roman. Text in these fonts may not be read correctly; a map can only be added where every character code's meaning is certain.

### 9. One-item Lists Turned Into Paragraphs by Rule (38)

A list with one item whose label is not a list marker (the auto-tagger took a paragraph's first word or a year for a label) was made one paragraph, label and text together. Listen to a few; a real one-item list can be kept with `keep_lists`.

- PDF 13: label "m": "m min ming mou"
- PDF 13: label "f": "f fou"
- PDF 14: label "t": "t ting tou"
- PDF 14: label "n": "n nin ning nou lin ling lou"
- PDF 15: label "Exercise 4A.": "Exercise 4A. Give PY equivalents for the following YR syllables: a b c d e f"
- PDF 16: label "Exercise 5": "Exercise 5B. PY: ao mao dao kao shao YR:"
- PDF 16: label "Exercise 6": "Exercise 6A. YR: gung nung dzung jung chung PY:"
- PDF 17: label "Exercise 9A": "Exercise 9A."
- PDF 18: label "Exercise 9B": "Exercise 9B. PY: jia qian xiang qiao xie jiong YR:"
- PDF 18: label "Exercise 1": "Exercise 1 lA. YR: ywe jywe syiin jywan chyun lywe PY: - --"
- PDF 18: label "Exercise 1": "Exercise 1 lB. PY: XU nue lil jun quan que qu YR:"
- PDF 20: label "Exercise 12": "Exercise 12. Review of Finals Comparison."
- PDF 20: label "Exercise 12A.": "Exercise 12A. Give the PY equivalents for the following YR syl-lables:"
- PDF 21: label "Exercise 12B.": "Exercise 12B. Give the YR equivalents for the following PY syl-lables:"
- PDF 22: label "Exercise 13": "Exercise 13B. Rewrite the following, PY to YR: a b c d e f"
- PDF 23: label "Exercise 2": "Exercise 2B. YR: ja che shou reng jou chang shai ran"
- PDF 24: label "Exercise 9": "Exercise 9A."
- PDF 25: label "Exercise 9": "Exercise 9B. YR: jya chyan syang chyau sye jyung"
- PDF 25: label "Exercise 1 0": "Exercise 1 0A. PY: qiu diu jiu niu"
- PDF 25: label "Exercise 1": "Exercise 1 lA. PY: yue jue xun juan qun Hie lil"
- PDF 25: label "Exercise 1": "Exercise 1 lB. YR: syu nywe lyujyun chywan chywe chyu"
- PDF 31: label "Exercise 4A": "Exercise 4A. PY: zang cou"
- PDF 32: label "Exercise 4B": "Exercise 4B."
- PDF 32: label "5": "5. Comparative Table of PY and WG Initials. PY: b p m f"
- PDF 32: label "Exercise 5": "Exercise 5. Review of Initials Comparison."
- PDF 33: label "Exercise 5": "Exercise 5B. Rewrite the following WG syllables into PY equiva-lents."
- PDF 36: label "Exercise 1": "Exercise 1 lA. PY: mie tie qie nie WG:"
- PDF 36: label "Exercise 1": "Exercise 1 lB."
- PDF 39: label "Exercise 14": "Exercise 14. Review of Finals Comparison. Exercise 14A. Rewrite the following PY syllables into WG"
- PDF 39: label "Exercise 14": "Exercise 14B. Rewrite the following WG syllables into PY equiv alents."
- PDF 40: label "Exercise 15": "Exercise 15A. PY: chang ger pibaor xiaoshuor fengr WG:"
- PDF 40: label "Exercise 15": "Exercise 15B. WG: hsiao3 t'u4-erh PY:"
- PDF 42: label "Exercise 16": "Exercise 16A. Rewrite the following PY syllables into WG equiv-alents."
- PDF 42: label "Exercise 16": "Exercise 16B. Rewrite the following WG syllables into PY equiv-alents."
- PDF 43: label "Exercise 1 7": "Exercise 1 7 A. Rewrite the following PY combinations into WG equivalents."
- PDF 44: label "Exercise 1 7": "Exercise 1 7B. Rewrite the following WG words and combina tions into PY equivalents."
- PDF 47: label "Exercise 15A": "Exercise 15A. ch'ang4 ke1-erh p'i2-pao1-erh"
- PDF 48: label "Exercise 15B": "Exercise 15B. xiao tur haomar kour shengr"
- Not changed: PDF 13 "m": label or body holds tags of its own
- Not changed: PDF 34 "Exercise 6": label or body holds tags of its own
- Not changed: PDF 45 "Exercise 2": label or body holds tags of its own
- Not changed: PDF 46 "Exercise 6": label or body holds tags of its own

### 10. Empty Tags (9 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText, E or ID, and nothing in the file refers to it except its parent. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 9 P
- 9 of them were empty parts of tables or lists the work order flattened (e.g. cells whose content had been hidden as decoration)

### 11. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (7da399cf5baa). Counts are failed checks; pages are from the first checks veraPDF lists for each rule, so a rule may fail on more pages. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means this run broke something the original passed. Before: 4 rules failing (the AI can act on 1, the pipeline on 3, only a person on 0). After: 0.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.3-1 | 1.1.1 | Figure tags shall include an alternative representation or replacement text that represents the contents marked with the Figure tag as noted in ISO 32000-1:2008, 14.7.2, Table 323 | the AI (`alt`) | 53 | 0 | fixed | PDF 1, PDF 2, PDF 3, PDF 4, PDF 5, PDF 6, PDF 7, PDF 8, PDF 9, PDF 10, PDF 11, PDF 12, PDF 13, PDF 14, PDF 15, PDF 16, PDF 17, PDF 18 |
| ISO 14289-1 7.21.8-1 | 1.3.1 | A PDF/UA compliant document shall not contain a reference to the .notdef glyph from any of the text showing operators, regardless of text rendering mode, in any content stream | the pipeline | 12 | 0 | fixed | PDF 6, PDF 40 |
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.1-10 | 2.4.2 | The document catalog dictionary shall include a ViewerPreferences dictionary containing a DisplayDocTitle key, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |

### 12. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 the reading order jumps back up the same column on 3 pages. Listen through them with a screen reader (or the PAC screen-reader preview): PDF 12 (5 jumps), PDF 29 (2 jumps), PDF 31 (2 jumps)
- 2.4.6 PDF 10: the heading "COMPARISON OF YALE AND PINYIN ROMANIZATIONS" twice in a row
- 2.4.6 PDF 27: the heading "COMPARISON OF PINYIN AND WADE-GILES ROMANIZATIONS" twice in a row

### 13. Deferred by the AI

- **Page numbers (printed numbers at the foot of each page) are tagged as text but not artifacted**: They sit about 100 pt above the page bottom, outside the bottom band, and bare numbers cannot be told apart from tone numbers and table cells by a regex. A person should artifact them or check them in Acrobat. [PDF 9, PDF 49]
- **Contents (table of contents) is tagged as nested lists with the headings I., II. as H2 elements and page-number columns as separate lists**: Structure is irregular. A person should confirm the TOC reading order and, if wanted, rebuild it as TOC/TOCI. [PDF 7, PDF 8]
- **Exercise and syllable lists on many pages (e.g. numbered rows of exercise syllables, comparison lists)**: Many are tagged as lists but are really table-like columns of syllables. Only the clearest false lists were flattened. A person should review the rest. [PDF 11, PDF 49]
- **Running head merged into a list item on PDF 16 (printed 16)**: The run 'Chinese Romanization Self-Study Guide 2. ren dzou …' is one run, so the running-head rule does not match it. [PDF 16]
- **Chinese character shown as a small image inside running text on PDF 40 (printed 40, the character erh)**: It is not listed as a figure in the digest, so it cannot be targeted here. A person should check it. [PDF 40]
- **Poor OCR text layer (about 52 suspect tokens per 1000): tone numbers, tone marks and diacritics are often misread, and the heading 'IV. OVERALL REVIEW EXERCISES‡' is garbled ('EXERCISES:t:')**: The text itself cannot be changed here. Only the listed word forms were corrected by ocr_words. Remaining errors need a person or re-OCR. [PDF 10, PDF 49]
- **Document-level reading order of the exercise tables (columns of syllables with blanks) and the alignment tables on PDF 12–14, 19–20, 32 and 37–39**: They are tagged as plain paragraphs or lists, not as tables. A person should decide whether to retag them. [PDF 12, PDF 13, PDF 14, PDF 19, PDF 20, PDF 32, PDF 37, PDF 38, PDF 39]

Reviewer note from the AI: A scanned book in which every page is a full-page image with an OCR text layer. The full-page scan figures were artifacted (Layout) because the text layer carries the content. The cover (PDF 1) and the open-access page (PDF 6) are artifacted as page scans, with the logos given alt text. The heading outline was rebuilt per element: H1 = book title on the cover, H2 = Contents, Preface and the two part titles, H3 = numbered sections (I.–V.), H4 = lettered subsections. The other decision for the reviewer is the running-head artifact rules. They match the exact running-head text with band 'any', because the heads sit about 100 pt below the page top, outside the top band. Check that they matched; if a rule matches nothing it will be reported.

### 14. Deferred by the Executor

- text rule "running head (Yale/Pinyin part)" matched no text on PDF 11–26: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- text rule "running head (Pinyin/Wade-Giles part)" matched no text on PDF 28–49: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- text rule "running head (book title)" matched no text on PDF 12–48: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 2 |
| artifact: "page scan (cover)" | 1 |
| artifact: "page scan" | 47 |
| artifact: "blank page scan" | 1 |
| document: title | 1 |
| document: /Lang | 1 |
| OCR words: printed spelling given as ActualText | 15 |
| retype → P | 12 |
| retype → H2 | 3 |
| retype → H3 | 10 |
| retype → H4 | 4 |
| one-item list → paragraph (rule) | 38 |
| flatten: false list → paragraphs | 10 |
| flatten: nested list/table already flattened with its parent | 4 |
| table: header cells marked (work order) | 4 |
| table: cells wrongly tagged as headers set back to data cells | 4 |
| figure: alt text | 4 |
| structure: empty tag removed (proven empty) | 9 |
| bookmarks: built from heading tags | 24 |
| fonts: invisible OCR-layer font given defined blank glyphs | 2 |

Line-end hyphens (checklist 3.3): 0 of 6 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 6 are left as printed (6 sit at a page or column break, or have something between the halves).

## Accessibility Evaluation

A person evaluates this version of `romanization-ocr_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. A Fail is recorded with its note and does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `romanization-ocr_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

- PAC 2026: WCAG Check: PAC 2026's WCAG check on this version of the PDF. Anything it fails that the report does not list is a gap in the automated checks.
- Title and Language: The title shown in the window is the book's title, and the document language is the book's main language.
- Spot-Check of Pages: A few pages compared with the original in PAC's structure preview: headings, lists, tables and figures as printed.
- Color Alone: No information is given by color alone (WCAG 1.4.1).
- Contrast: Text over images and colored backgrounds has enough contrast (WCAG 1.4.3; PAC's contrast checker).
- Images of Text: No images of text where real text could be used; on scanned pages the OCR text stands in (WCAG 1.4.5).
- What Needs a Person: Every item the report lists under "For a Person to Check" was looked at.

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
