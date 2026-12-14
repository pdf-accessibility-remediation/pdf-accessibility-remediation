# Remediation Review: romanization-ocr.pdf

Result: `romanization-ocr_remediated.pdf`

49 pages · run December 14, 2026, at 4:50 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v16 (ce77f5e441d919e4) · AI cost $0.295 ($0.0060 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: 1 picture page without OCR text · auto-tagged · text layer: not enough pages scored · OCR layer doubtful · OCR layer lacks diacritics · tagged by OpenDataLoader 2.5.12 · the pipeline worked on `_intake/intake.pdf`; the original was not changed

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.9s · audit 55.6s · reuse saved reply 2.1s · apply 17.0s · verify 31.0s · total 106.6s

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
**Needs a person:** 15 (5 deferred by the AI · 5 deferred by the executor · 5 CHECK rows)  
**AI decisions:** 157 in the work order, applied without review by a person  
**Fixed automatically (no AI):** one-item lists turned into paragraphs 38 · bookmarks built 22 · empty tags removed 9 · title shown in the window 2 · OCR fonts given defined glyphs 2 · marked as tagged 1  
**veraPDF (WCAG 2.2 machine checks):** 4 WCAG rules failing before (67 checks) → 0 after (0 checks) · 0 newly failing

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| OCR text not yet reviewed | see §1 | [§1](#1-intake-ocr-and-auto-tagging) |
| Fonts not embedded or missing character maps: 8 not embedded · 8 without a character-to-text map | see §8 | [§8](#8-fonts) |
| Text layer may not match the scanned page: not enough pages scored | see §1 | [§1](#1-intake-ocr-and-auto-tagging) |
| Existing OCR text layer may not match a fresh OCR reading: doubtful: median character error 11.7% on 9 sample pages; pages over 5%: PDF 26, PDF 35, PDF 39, PDF 44, PDF 49; diacritics missing from the layer (222 marked vowels read, 0 in the layer: PDF 12, PDF 17, PDF 21, PDF 30, PDF 35, PDF 39) | 9 pages, PDF 12 to PDF 49 | [§1](#1-intake-ocr-and-auto-tagging) |
| Reading order jumps back up a column (9 jumps) | PDF 12, PDF 29, PDF 31 | [§12](#12-wcag-checks-verapdf-does-not-make) |
| … and 10 more | | §13, §14 |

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
| Headings: no skipped levels | OK | H1 1 · H2 4 · H3 10 · H4 7 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 4 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 22 bookmarks (built from 22 heading tags) |
| Model reply held one work order | OK | one |
| Executor applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions not applied") |
| Nothing deferred by the executor | **CHECK** | 5 deferred (listed under "Deferred by the executor") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | **CHECK** | 8 not embedded · 8 without a character-to-text map |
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
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 319 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Chinese Romanization Self-Study Guide: Comparison of Yale and Pinyin Romanizations; Comparison of Pinyin and Wade-Giles Romanizations" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |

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
| PDF 40 | — | Wade-Giles example hao4-ma3-erh, with raised tone numbers after each syllable |
| PDF 40 | — | Wade-Giles example shêng1-êrh, with a raised tone number after shêng |

### 3. Elements Retyped by the AI (31)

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
| PDF 10 | Comparison of Yale and Pinyin Romanizations | H2 | H2 |
| PDF 10 | COMPARISON OF YALE AND PINYIN ROMANIZATIONS | H3 | P |
| PDF 11 | II. COMPARISON OF YR AND PY | H1 | H3 |
| PDF 13 | Comparison of Yale and Pinyin Romanizations | H2 | P |
| PDF 14 | B. Comparison of Initials | H3 | H4 |
| PDF 14 | rem rem | H1 | P |
| PDF 21 | III. IDENTICAL SPELLINGS, DIFFERENT PRONUNCIATIONS | H1 | H3 |
| PDF 22 | IV. OVERALL REVIEW EXERCISES:t: | H2 | H3 |
| PDF 23 | V. ANSWERS TO EXERCISES | H1 | H3 |
| PDF 27 | Comparison of Pinyin and Wade-Giles Romanizations | H1 | H2 |
| PDF 27 | COMPARISON OF PINYIN AND WADE-GILES ROMANIZATIONS | H2 | P |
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

- Flattened list on PDF 7: "1 1 1 1 2 2 2 / 2 5 7" (page-number column of the contents, not a list)
- Flattened list on PDF 7: "1 1 1 2 2 / 2" (page-number column of the contents, not a list)
- Flattened list on PDF 7: "1 1 2 / 2" (page-number column of the contents, not a list)
- Flattened list on PDF 7: "1 / 2" (page-number column of the contents, not a list)
- Flattened list on PDF 12: "m a ai ba pa ma bai pai mai f fa d t / n" (syllable table rows, not a list)
- Flattened list on PDF 12: "g k / h" (syllable table rows, not a list)
- Flattened list on PDF 13: "r ran rang / s sa sai san sang e ei en eng b bei ben beng p pei pen peng m me mei men meng f fei fen…" (syllable table rows, not a list)
- Flattened list on PDF 13: "f fei fen feng d de dei deng t te teng n ne nei nen neng le lei Ieng / g ge gei gen geng k ke kei…" (syllable table rows, not a list)
- Flattened list on PDF 13: "r re ren reng / s se sen seng" (syllable table rows, not a list)
- Flattened list on PDF 14: "g gou k kou / h hou sh shou" (syllable table rows, not a list)
- Flattened list on PDF 14: "r rou / s sou" (syllable table rows, not a list)
- Flattened list on PDF 41: "pan tan kan chan pang tang kang chang / pao tao kao chao te ke che" (syllable word list, not a list)
- Flattened list on PDF 29: "m / n 1 f h sh" (table column text, not a list)
- Flattened list on PDF 29: "m / n 1 f h sh" (table column text, not a list)
- Flattened list on PDF 29: "m / n 1" (table column text, not a list)
- Flattened list on PDF 15: "1. chan tsan sai jin jen shen" (exercise row, not a list)
- Flattened list on PDF 16: "Chinese Romanization Self-Study Guide / 2. ren dzou jou jeng shai ran" (exercise rows, not a list)
- Flattened list on PDF 16: "1. jing qin xin ran she / 2. zhai chen shang re zhan" (exercise rows, not a list)
- Flattened list on PDF 20: "1. hau taur chung hung sung / 2. jwan gwang two hwai chwa" (exercise grid, not a list)
- Flattened list on PDF 21: "10. tyan chau chyang nyan kwo / 11. chwo lyaur nye tswo shwan" (exercise grid, not a list)
- Flattened list on PDF 21: "1. ao baa rao tong nong / 2. shuar kuai nuo shuor nuan" (exercise grid, not a list)
- Flattened list on PDF 22: "1. twei sz sywe sau r syiin / 2. tyan syingr tyau swei rung syou" (exercise grid, not a list)
- Flattened list on PDF 23: "1. ao cuo chi b6 baa chong / 2. chuangr ci bian can chui cui" (exercise grid, not a list)
- Flattened list on PDF 24: "1. chan can sai jin zhen shen / 2. ren ZOU zhou zheng shai ran" (exercise grid, not a list)
- Flattened list on PDF 24: "1. jing chin syin ran she chou / 2. jai chen shang re jan chang" (exercise grid, not a list)
- Flattened list on PDF 25: "1. hao ta.or chong hong / 2. zhuan guang tuo huai" (exercise grid, not a list)
- Flattened list on PDF 25: "1. au bau rau tung / 2. shwar kwai nwo shwor" (exercise grid, not a list)
- Flattened list on PDF 26: "1. tui si xue sao ri xun / 2. tian xingr tiao sui rang xiu" (exercise grid, not a list)
- Flattened list on PDF 26: "1. au tswo chr bw6 bau chung / 2. chwangr tsz byan tsan chwei tswei" (exercise grid, not a list)
- Flattened list on PDF 32: "1. bang / 2. jin" (exercise rows, not a list)
- Flattened list on PDF 33: "3. zhou cha.a ran rem cha zhe / 4. ze cou sao za ce san" (exercise rows, not a list)
- Flattened list on PDF 33: "3- cha2 ch'ang4 jen3 jang4 chen1 ch'in2 / 4 - tsei2 tsang1 sai4 tsao3 ts'ai 1 sheng1" (exercise rows, not a list)
- Flattened list on PDF 39: "2. zhui tu'i rui long tong chuo / 3. Ill ji pen ye ceng zhuo" (exercise rows, not a list)
- Flattened list on PDF 39: "2·k'ung1 no4 shuo1 kuei4 ts'ui 1 i3 / 3.yungl mieh4 p'ien2 yul hsiung2 nieh 1" (exercise rows, not a list)
- Flattened list on PDF 40: "5.yenl pi3 chiung3 ch'ieh4 mien3 t1ieh1 / 6·hung2 nung4 shui3 ch'ih1 tzu4 she2" (exercise rows, not a list)
- Flattened list on PDF 42: "1. pa teng chou pu chi / 2. kuai ju ting po juan" (exercise rows, not a list)
- Flattened list on PDF 42: "1. kuo pa chang tai jun / 2. peng chi tui ku che" (exercise rows, not a list)
- Flattened list on PDF 43: "1.Agong chaihuo zhenzhu jixing / 2.Zuoying zu'ichun cuyu waike" (exercise rows, not a list)
- Flattened list on PDF 44: "2·yao4-shih yeh4-tzu yueh4-l iang4 ya3-t'ung4 / 3·ch'a2-pei1 chueh2-te hsueh2-wen k'un1-ming2" (exercise rows, not a list)
- Flattened list on PDF 44: "12·ch'ang2-tuan3 o4-kuo2 i3-wei2 tzu4-ssu 1 / 13·t'ang2-ts'u4 t'ou2-t'eng2 t'uan2-t'i3 ts'ang1-ying2" (exercise rows, not a list)
- Flattened list on PDF 46: "1. baa pen dai te gao / 2. jiang qin xiao zhan chai" (answer rows, not a list)
- Flattened list on PDF 45: "3- chou1 ch'ao3 jan2 jou4 ch'a2 che4 / 4 - tse2 ts'ou4 sao3 tsa2 ts'e4 san1" (answer rows, not a list)
- Flattened list on PDF 45: "6- kou4 hsiang3 chao1 ts'eng2 ping1 k'ao3 / 7- tsou4 t'iao2 chen1 che4 p'ei2 jao3 8• chua1 p'iao4…" (answer rows, not a list)
- Flattened list on PDF 47: "1. 04 k'o3 men2 nen4 leng3 ts'o4 / 2. chui1 t'ui3 jui4 lung2 t'ung1 ch'o1" (answer rows, not a list)
- Flattened list on PDF 47: "6. fo2 liu4 he2 yeh4 szu1 heng2 / 7. k'e3 sung4 shuo1 nung2 hen3 t'eng2 8• teng1 cho1 kuei3 ch'en2…" (answer rows, not a list)
- Flattened list on PDF 47: "1. he ke m6 po suo bo / 2. kong nuo shuo gui cui y'i" (answer rows, not a list)
- Flattened list on PDF 48: "1. p'a t'eng ch'ou p'u ch'ih / 2. k'uai chu t'ing p'o chuan" (answer rows, not a list)
- Flattened list on PDF 48: "1. guo ba zhang dai run / 2. beng ji dui gu zhe" (answer rows, not a list)
- Flattened list on PDF 48: "1. qiangdiao fouding rusheng mill / 2.yaoshi yezi yueliang ya.tong" (answer rows, not a list)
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
| k'e | k’ê | 5 | PDF 39, PDF 40 |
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

- 49 decorative elements ("blank page scan", "cover page scan", "page scan") on PDF 1, PDF 2, PDF 3, PDF 4, PDF 5, PDF 6, PDF 7, PDF 8, PDF 9, PDF 10, PDF 11, PDF 12, PDF 13, PDF 14, PDF 15, PDF 16, PDF 17, PDF 18, PDF 19, PDF 20, PDF 21, PDF 22, PDF 23, PDF 24, PDF 25, PDF 26, PDF 27, PDF 28, PDF 29, PDF 30, PDF 31, PDF 32, PDF 33, PDF 34, PDF 35, PDF 36, PDF 37, PDF 38, PDF 39, PDF 40, PDF 41, PDF 42, PDF 43, PDF 44, PDF 45, PDF 46, PDF 47, PDF 48, PDF 49
- "running head (Yale/Pinyin)": text matching `Comparison of Yale and Pinyin Romanizations` on PDF 11–26
- "running head (Pinyin/Wade-Giles)": text matching `Comparison of Pinyin and Wade-Giles Romanizations` on PDF 29–49
- "running head (book title)": text matching `Chinese Romanization Self-Study Guide` on PDF 12–48
- "running head (Contents)": text matching `Contents` on PDF 8
- "page number": text matching `(\d+|[ivx]+)` on PDF 7–49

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

### 13. Deferred by the AI

- **Poor text layer throughout the book**: The book is page scans with an automatic text layer. Tone marks, diacritics, overlines and exercise blanks in the romanization examples are often misread or lost, and the cover text is split into fragments. Pages 13, 14, 15, 19, 32, 39, 47 and 48 are worst. The text needs proofreading against the scans. [PDF 1, PDF 13, PDF 14, PDF 15, PDF 19, PDF 32, PDF 39, PDF 47, PDF 48]
- **Syllable tables and exercise grids are not real tables or lists**: The syllable charts on PDF 12–14 (printed 12–14) are not tagged as tables. The four tables on PDF 29 (printed 29) have each column's text collapsed into one cell. Many exercise and answer grids are tagged as lists, and not all could be corrected automatically. A person should rebuild these tables and check the remaining lists. [PDF 12, PDF 13, PDF 14, PDF 15, PDF 16, PDF 21, PDF 22, PDF 23, PDF 24, PDF 25, PDF 26, PDF 29]
- **Contents pages are not marked up as a table of contents**: The contents on PDF 7–8 (printed 7–8) is tagged as nested lists with page numbers split into separate lists, so entries and page numbers are not paired. It needs rebuilding as a contents list. [PDF 7, PDF 8]
- **Sub-section headings are not tagged as headings**: Several sub-section titles such as "C. Finals", "D. Terminal r-suffix" and "A. Identical Features" sit inside list items or plain paragraphs rather than heading tags, for example on PDF 11, 28 and 30. Check the heading outline against the printed book. [PDF 10, PDF 11, PDF 14, PDF 16, PDF 27, PDF 28, PDF 30, PDF 33, PDF 40]
- **Images and symbols inside running text on PDF 40**: PDF 40 (printed 31) has a Chinese character printed as an untagged image in the sentence about "-erh", and the two small word images were given short descriptions. A person should check them against the page. [PDF 40]

Reviewer note from the AI: All 49 pages are full-page scans, so each page scan is hidden as a layout artifact and the text layer carries the content. Only the two Hawaiʻi Press logos and the two small word images on PDF 40 received alt text. Generic heading tags were reset to H1 (book title), H2 (part and front-matter titles), H3 (sections I–V) and H4 (lettered subsections). Running heads and page numbers were artifacted by rule. The OCR word readings cover only forms whose crop clearly differed from the OCR text; okina and apostrophe differences in Hawaiʻi were not changed.

### 14. Deferred by the Executor

- running head "running head (Yale/Pinyin)" was not hidden on PDF 11–26: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "running head (Pinyin/Wade-Giles)" was not hidden on PDF 29–49: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "running head (book title)" was not hidden on PDF 12–48: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "running head (Contents)" was not hidden on PDF 8: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- running head "page number" was not hidden on PDF 7–49: nothing was hidden by this rule; check its pattern against the page (spacing, split runs)

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 2 |
| artifact: "cover page scan" | 1 |
| artifact: "page scan" | 47 |
| artifact: "blank page scan" | 1 |
| document: title | 1 |
| document: /Lang | 1 |
| OCR words: printed spelling given as ActualText | 15 |
| retype → P | 14 |
| retype → H2 | 4 |
| retype → H3 | 9 |
| retype → H4 | 4 |
| one-item list → paragraph (rule) | 38 |
| flatten: false list → paragraphs | 45 |
| flatten: nested list/table already flattened with its parent | 4 |
| table: header cells marked (work order) | 4 |
| table: cells wrongly tagged as headers set back to data cells | 4 |
| figure: alt text | 4 |
| structure: empty tag removed (proven empty) | 9 |
| bookmarks: built from heading tags | 22 |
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
