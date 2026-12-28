# Remediation Review: ilokano.pdf

Result: `ilokano_remediated.pdf`

49 pages · run December 27, 2026, at 10:09 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v17 (64354f59ddd8a805) · AI cost $0.100 ($0.0020 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: 1 picture page without OCR text · auto-tagged · tagged by OpenDataLoader 2.5.12 · the pipeline worked on `_intake/intake.pdf`; the original was not changed

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.8s · audit 4.1s · reuse saved reply 0.2s · apply 6.1s · verify 3.7s · total 14.9s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- OCR Text Approval: Not Completed (PDF 1 has no OCR text and still needs a decision)
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was not run)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 7 (4 deferred by the AI · 1 deferred by the pipeline · 2 CHECK rows)  
**AI decisions:** 33 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 17 · one-item lists turned into paragraphs 15 · pages given tab order 3 · title shown in the window 2 · marked as tagged 1 · link descriptions that were only a URL 1  
**veraPDF (WCAG 2.2 machine checks):** 4 WCAG rules failing before (9 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Scanned pages without OCR text need a decision | PDF 1 | [§1](#1-intake-ocr-and-auto-tagging) |
| Lines hidden by the automatic tagging that may be part of the text: 2 pages | PDF 8, PDF 9 | [§5](#5-pages-the-audit-marked-for-a-person) |
| Possible page numbers still read as text: 2 lines on 2 pages | PDF 6, PDF 7 | [§12](#12-deferred-by-the-pipeline) |
| The text layer is badly damaged: letters are replaced by # signs or dropped, and there are many misread word… | PDF 9–49 | [§11](#11-deferred-by-the-ai) |
| Chapter titles and chapter-number lines appear to be read at the wrong place. Pages begin with CHAPTER or wi… | 15 pages, PDF 15 to PDF 49 | [§11](#11-deferred-by-the-ai) |
| … and 2 more | | §11 |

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
| Headings: no skipped levels | OK | H1 1 · H2 13 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 4 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 14 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Running heads: no other printed line hidden like one | **CHECK** | 2 pages |
| Nothing deferred by the pipeline | **CHECK** | 1 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map (1 more have none and need none: standard encoding, non-symbolic) |
| Text layer agrees with OCR of the page (checklist 1.2) | OK | usable: about 3 in 100 characters differ on a typical page (18 sample pages) |
| Words separated in the text layer (checklist 3.4) | OK | yes on every sample page |
| OCR text added where pages had none (checklist 3.1) | OK | no image-only page held text |
| OCR text reviewed by a person | **CHECK** | PDF 1 has no OCR text and still needs a decision (on the review page's OCR Text section) |
| Auto-tagging kept every page as it was | OK | appearance and text unchanged on all 49 pages (OCR'd pages: text added) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 3 pages with annotations lack /Tabs /S (log: 3 set by this run) |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Ilokano Reference Grammar" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 4 WCAG rules failed (9 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | 4 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 4 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 48 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 48 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 64 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Ilokano Reference Grammar" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 48 pages measured · 1 page not measured: PDF 1 is only a picture |

## For a Person to Check

### 1. Intake: OCR and Auto-tagging

The original had no tags. Local tools prepared it before the model saw it; no model wrote or changed any text. Pages: 1 image-only, 48 text.

Text-layer test (checklist 1.2): each sample page was OCR'd at 300 dpi and compared with its text layer.

| Page | Character error | Verdict |
|---|---:|---|
| PDF 8 | 0.8% | usable |
| PDF 10 | 2.4% | usable (reading order differs) |
| PDF 12 | 4.5% | usable (reading order differs) |
| PDF 14 | 1.1% | usable |
| PDF 16 | 2.7% | usable (reading order differs) |
| PDF 18 | 0.4% | usable |
| PDF 20 | 0.0% | usable (reading order differs) |
| PDF 23 | — | not scored: OCR did not read the diacritics (49 marked letters in the text layer, 3 in OCR; 5% with them, 2% without) |
| PDF 25 | 1.3% | usable |
| PDF 27 | 4.1% | usable |
| PDF 29 | 3.2% | usable |
| PDF 31 | 0.9% | usable |
| PDF 33 | — | not scored: only 79 characters in the text layer (replaced by PDF 34) |
| PDF 34 | 3.1% | usable |
| PDF 36 | 3.1% | usable |
| PDF 38 | 4.2% | usable (reading order differs) |
| PDF 40 | 3.9% | usable |
| PDF 42 | 1.8% | usable |
| PDF 44 | 2.6% | usable |
| PDF 46 | — | not scored: OCR did not read the diacritics (28 marked letters in the text layer, 0 in OCR; 6% with them, 2% without) |
| PDF 49 | 4.6% | usable (reading order differs) |

- Scanned pages without OCR text, not decided yet: PDF 1. A person compares each with its image on the review page's OCR Text section.
- **Word breaks rely on gaps**: 92% of text pages (44 of 48) mark most word breaks only by a gap between letters, with no space character (checklist 3.4). A note: readers infer such gaps differently; narrow ones are checked separately
- **Narrow word gaps**: 0.1 narrow word breaks per text page on average (6 in all): gaps narrower than 19% of the type size with no space character (checklist 3.4), where readers such as Acrobat may run words together (e.g. "concernedwithChinese" on bringing PDF 86). Below 10 per page: a note
- **Text layer: diacritics**: on these sample pages OCR read the letters but not the diacritics (tone marks, accents) that the born-digital text layer has, so the page was not scored (the OCR missed them, not the text layer) (PDF 23, PDF 46)
- **Image pages with no text**: image-only pages where OCR found no readable text: left as pictures for the figure step (alt text). Check none is a page of text (PDF 1)
- **Placeholder alt text removed**: the auto-tagger wrote alt text that says nothing (4 figures "image N", 15 links "Annotation"); it was removed, so those figures count as having no alt text (the AI or a person writes it) and each link is read by its own text

### 2. Alt Text Written or Changed by the AI (4)

| Page | Before | After |
|---|---|---|
| PDF 1 | — | Book cover: a tan upper panel with the green HAWAI'I logo of University of Hawai'i Press, above the author name Ernesto Constantino and, on a black panel, the title Ilokano Reference Grammar. |
| PDF 4 | — | University of Hawai'i Press Open Access logo |
| PDF 4 | — | Humanities Open Book Program logo (National Endowment for the Humanities and Andrew W. Mellon Foundation) |
| PDF 4 | — | Creative Commons logo: Attribution-NonCommercial-ShareAlike (CC BY-NC-SA) license icons |

### 3. Elements Retyped by the AI (14)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 5 | Copyright © 1971 by University of Hawaii Press All rights reserved | H2 | P |
| PDF 6 | CONTENTS | H1 | H2 |
| PDF 7 | PREFACE | H1 | H2 |
| PDF 8 | INTRODUCTION | H1 | H2 |
| PDF 9 | PHONOLOGY | H1 | H2 |
| PDF 15 | CHAPTER 3 PARTS OF SPEECH | H1 | H2 |
| PDF 18 | CHAPTER 4 SENTENCE CLASSIFICATION | H1 | H2 |
| PDF 21 | CHAPTER 5 VERBAL SENTENCES | H1 | H2 |
| PDF 31 | CHAPTER 6 NONVERBAL SENTENCES | H1 | H2 |
| PDF 34 | CHAPTER 7 OTHER SIMPLE SENTENCES | H1 | H2 |
| PDF 37 | CHAPTER 8 CAUSATIVE SENTENCES | H1 | H2 |
| PDF 42 | CHAPTER 9 COMPLEX AND COMPOUND SENTENCES | H1 | H2 |
| PDF 44 | CHAPTER 10 NEGATIVE, INTERROGATIVE AND OTHER MODAL SENTENCES | H1 | H2 |
| PDF 47 | CHAPTER 11 OTHER SYNTACTIC CONSTRUCTIONS | H1 | H2 |

### 4. Lists and Tables

- Flattened list on PDF 9: "2.0. Introduction. The minimal phonological units of Ilokano described in this chapter consist of…" (numbered section paragraphs, not a list)
- Flattened list on PDF 14: "2.7. Pitch and intonation. The pitch of a normal Ilokano sen-tence or utterance generally stays on…" (numbered section paragraphs, not a list)
- Flattened list on PDF 15: "3.0. Introduction. Our principal aim in this grammar of Ilokano is to present a simple and…" (numbered section paragraphs, not a list)
- Flattened list on PDF 18: "4.0. Introduction. The sentence is the largest grammatical unit treated in this grammar. We may…" (numbered section paragraphs, not a list)
- Flattened list on PDF 23: "5.1.5. Direction complement. The direction complement refers to the person or thing toward which the…" (numbered section paragraphs, not a list)
- Flattened list on PDF 29: "5.8.2. Temporal sentences. A temporal sentence is an imper-sonal sentence with a temporal verb as…" (numbered section paragraphs, not a list)
- Flattened list on PDF 32: "6.4. Topicless adjectival sentences. Some adjectival sen-tences consist of an adjective without a…" (numbered section paragraphs, not a list)
- Flattened list on PDF 34: "7.0. Introduction. The sentences described in this chapter are the existential, the exclamatory, the…" (numbered section paragraphs, not a list)
- Flattened list on PDF 35: "7.2. Exclamatory sentences. Exclamatory sentences consist of interjections. Some of them express…" (numbered section paragraphs, not a list)
- Flattened list on PDF 43: "9.1.3. Adjectival complex sentences. An adjectival complex sentence is one whose predicate is an…" (numbered section paragraphs, not a list)
- Flattened list on PDF 45: "10.2.2. Suppletive questions. A suppletive question is a sen-tence whose subject is an interrogative…" (numbered section paragraphs, not a list)

### 5. Pages the Audit Marked for a Person

This is a record of what the automated checks found. Nothing was changed because of it.

**Lines hidden by the automatic tagging that may be part of the text:** the auto-tagger marked them as decoration before the AI saw the book, and no decision of the AI hid them. They don't look like running heads or page numbers, so they may be part of the text. Compare each with its page. A line that belongs to the text requires a tag.

- "CHAPTER 1": PDF 8
- "CHAPTER 2": PDF 9

### 6. Possible Page Numbers Still Read as Text (2)

These lines hold only a number and stand where page numbers usually stand, at the top or bottom of the page, but screen readers still read them as text. Not every one is a page number: a chapter number, a catalogue number or a table value can look the same. A person looks at each page and hides the ones that are page numbers. Nothing was hidden because of this list. They are counted once for the book, under "Deferred by the Pipeline".

- **2 in a book with no printed page labels to compare them with**:
  - PDF 6: "v"
  - PDF 7: "vi"

### 7. Contents Pages Read from Their Printed Lines (1 built, 0 left as they were)

The contents tags on these pages were built from the printed lines, one entry for each title and its page number. The text and the page look the same. An item without a page number can be a heading, such as a part title, or a piece of the entry beside it, such as an author's name or a second line. Compare those items with the page. This list is not counted. A page left as it was that should have contents tags is counted once: under "Deferred by the Pipeline", or in the AI's own item when it names the page.

- PDF 6: 12 entries built, each with a page number that could be read

### 8. One-item Lists Turned Into Paragraphs by Rule (15)

A list with one item whose label is not a list marker (the auto-tagger took a paragraph's first word or a year for a label) was made one paragraph, label and text together. Listen to a few; a real one-item list can be kept with `keep_lists`.

- PDF 11: label "2.3.": "2.3. Long consonants. Each of the consonants, except h and"
- PDF 12: label "2.4.": "2.4. Consonant clusters. In Ilokano, two consonants may"
- PDF 12: label "as": "as the first consonant."
- PDF 16: label "3.3.": "3.3. Functions. The members of the parts of speech have"
- PDF 17: label "3.4.": "3.4. Phrases. As we said earlier, the members of the parts of"
- PDF 19: label "4.4.": "4.4. Sentence inversion. As we mentioned above, the normal"
- PDF 20: label "4.5.": "4.5. Verbal and nonverbal sentences. The sentences of"
- PDF 22: label "5.1.3.": "5.1.3. Beneficiary complement. The beneficiary complement"
- PDF 23: label "5.1.4.": "5.1.4. Instrument complement. The instrument complement"
- PDF 31: label "6.2.": "6.2. Topicless nominal sentences. Some nominal sentences"
- PDF 32: label "6.3.": "6.3. Adjectival sentences. The center of the predicate of"
- PDF 46: label "10": "10.3.2. Non-desiderative. The center of the predicate of non-"
- PDF 47: label "11": "11.0. Introduction, The syntactic constructions which are"
- PDF 48: label "11.2.": "11.2. Coordination. A coordination construction consists of"
- PDF 49: label "11.3.": "11.3. Comparison. A structure of comparison consists of an"

### 9. Links Whose Description Was Only a URL (2)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed. A link to a Creative Commons licence says the licence's name, as the page prints it, both in its description and in the alt text of its tag.

| Page | URL | Description now |
|---|---|---|
| PDF 4 | https://creativecommons.org/licenses/by-nc-sa/4.0/ | Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0) |
| PDF 4 | http://www.hawaiiopen.org | Please visit for more Open Access works from University of Hawai‘i Press. |

### 10. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 4 rules failing (the AI can act on 1, the pipeline on 3, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.3-1 | 1.1.1 | Figure tags shall include an alternative representation or replacement text that represents the contents marked with the Figure tag as noted in ISO 32000-1:2008, 14.7.2, Table 323 | the AI (`alt`) | 4 | 0 | fixed | PDF 1, PDF 4 |
| ISO 14289-1 7.18.3-1 | 2.4.3 | Every page on which there is an annotation shall contain in its page dictionary the key Tabs, and its value shall be S | the pipeline (3 changed) | 3 | 0 | fixed | PDF 4, PDF 6, PDF 21 |
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.1-10 | 2.4.2 | The document catalog dictionary shall include a ViewerPreferences dictionary containing a DisplayDocTitle key, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |

### 11. Deferred by the AI

- **The text layer is badly damaged: letters are replaced by # signs or dropped, and there are many misread words, for example in chapter openings and sentence examples.**: The text cannot be corrected without changing the printed words. The pages need a fresh OCR pass or a corrected text layer. [PDF 9–49]
- **Chapter titles and chapter-number lines appear to be read at the wrong place. Pages begin with CHAPTER or with the title words, and the title for some chapters (for example PARTS OF SPEECH, NONVERBAL SENTENCES) is read pages after the page where the chapter starts.**: The reading order of chapter openings needs a person to check the pages and correct it. [PDF 15, PDF 17, PDF 18, PDF 19, PDF 31, PDF 32, PDF 33, PDF 34, PDF 35, PDF 42, PDF 43, PDF 44, PDF 45, PDF 47, PDF 49]
- **The contents entries are tagged as an ordinary list rather than a table of contents. The printed page numbers (for example Preface vi, Introduction 1) do not match the PDF page numbers.**: A person should check the contents structure and its links against the actual page positions. The pipeline has since tagged PDF 6 as a table of contents, with 12 entries built from the printed lines. [PDF 6]
- **Chapters 1 and 2 (Introduction and Phonology) have no CHAPTER number line, unlike the other chapters. Some numbered examples and section paragraphs are tagged as list items of varying lengths.**: A person should check heading consistency and the structure of the numbered examples. [PDF 8, PDF 9, PDF 11, PDF 12, PDF 14]

Reviewer note from the AI: The book title is the only H1; the contents, preface, introduction and chapter titles were retyped to H2 one by one. The repeated lines the digest lists are damaged first lines of body text, not running heads, so none were hidden. Single-item lists of section paragraphs are flattened by the executor. Numbered example lists and the (a)(b) definition lists are kept as real lists. Passages in Ilokano are left to the language step.

### 12. Deferred by the Pipeline

- Possible page numbers still read as text: 2 lines on 2 pages: 2 in a book with no printed page labels to compare them with. Each is listed with its page under "Possible Page Numbers Still Read as Text"; not every one is a page number

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 2 |
| document: title | 1 |
| document: /Lang | 1 |
| retype → P | 1 |
| retype → H2 | 13 |
| one-item list → paragraph (rule) | 15 |
| flatten: false list → paragraphs | 11 |
| figure: alt text | 4 |
| links: /Contents set | 17 |
| links: joined existing Link | 17 |
| links: named by the licence printed beside them | 1 |
| links: URL-only description replaced by the sentence around it | 1 |
| hyphens: word joined across a line end (spoken text) | 147 |
| contents: entries built from the printed lines | 12 |
| tab order: /Tabs /S set on pages with annotations | 3 |

Line-end hyphens (checklist 3.3): 147 of 183 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 36 are left as printed (11 keep their hyphen; 2 can't be told by the word list or the book; 6 sit at a page or column break, or have something between the halves; 2 have a half cut short by a space inside the word; 15 were refused by a check).

## Accessibility Evaluation

A person evaluates this version of `ilokano_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `ilokano_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
