# Remediation Review: teika.pdf

Result: `teika_remediated.pdf`

281 pages · run December 30, 2026, at 4:00 PM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.241 ($0.0009 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 1.5s · audit 53.8s · reuse saved reply 2.0s · apply 101.8s · verify 24.6s · total 183.7s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- Safety Checks: Not Met (the original leaves 1 object untagged on PDF 5 (printed iv); nothing was damaged)
- Language Tags: Not Done (the language step was turned off)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · NOT MET all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 6 (3 deferred by the AI · 2 deferred by the pipeline · 1 CHECK row) · 1 more says the same as one counted here  
**AI decisions:** 130 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 1,648 · note IDs 410 · pages given tab order 194 · decorative lines marked 47 · link descriptions that were only a URL 9 · empty tags removed 3 · title shown in the window 2 · marked as tagged 1 · figures moved to their page 1 · whole-page figures wrapped 1 · tag-tree index entries 1  
**veraPDF (WCAG 2.2 machine checks):** 9 WCAG rules failing before (3,433 places) → 1 after (1 place) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Untagged content: Not met by the original: 1 untagged object (1 image) on PDF 5 (printed iv). Nothing was damaged. | PDF 5 (printed iv) | [Automated Checks](#automated-checks) |
| 68 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run) | 19 pages, PDF 60 (printed 47) to PDF 247 (printed 234) | [§19](#19-deferred-by-the-pipeline) |
| 2 decisions by the AI were not used: "title page ornament"; "title page ornament" | PDF 4 (printed iii) | [Automated Checks](#automated-checks) |
| Printed text on the copyright page and on three text pages is not tagged, so a screen reader skips it. It ne… | PDF 5 (printed iv), PDF 85 (printed 72), PDF 157 (printed 144), PDF 158 (printed 145) | [§18](#18-deferred-by-the-ai) |
| Check where Tables 1, 2 and 3 are read. They are to be moved together to just before the text of PDF 97 (pri… | PDF 94–97 (printed 81–84) | [§18](#18-deferred-by-the-ai) |
| … and 1 more | | §18 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | **CHECK** | Not met by the original: 1 untagged object (1 image) on PDF 5 (printed iv). Nothing was damaged. |
| Untagged paths: none left | OK | 0 untagged paths · 47 rules, borders and lines marked as decoration by this run |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
| Page-level figure wrap | OK | PDF 1 (printed Cover) wrapped as one Figure |
| Empty tags removed when proven empty | OK | 3 removed |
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
| Headings: no skipped levels | OK | H1 1 · H2 14 · H3 61 · H4 3 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 2 figures, 0 placeholder |
| Every Note has a unique ID | OK | 410 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 36 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 0 rejected · 0 failed · 2 dropped by validation (listed under "Decisions Not Applied") |
| Long lists shown to the AI in full | OK | 4 lines not sent to the AI: the automated checks take them for no headings |
| Nothing deferred by the pipeline | **CHECK** | 1 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map (5 more have none and need none: standard encoding, non-symbolic) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 194 pages with annotations lack /Tabs /S (log: 194 set by this run) |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Teika: The Life and Works of a Medieval Japanese Poet" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | **CHECK** | before: 9 WCAG rules failed (3,433 places) → after: 1 WCAG rule failed (1 place) · 11 of the 107 rules not checked (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | WCAG and PDF/UA rules: 9 fixed · 1 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 2 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 247 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 247 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 9 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Teika: The Life and Works of a Medieval Japanese Poet" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 271 pages measured · 1 page not measured: PDF 1 (printed Cover) is only a picture |

## For a Person to Check

### 1. Pages Wrapped as One Figure (1)

Pages with nothing tagged and nothing marked as decoration that hold a drawing (a full-page map, plate or cover). Each page was wrapped whole in one Figure; nothing on it was changed or removed.

- PDF 1 (printed Cover): read first in the document. Alt text from the AI: "Book cover: Teika: The Life and Works of a Medieval Japanese Poet, by Paul S. Atkins. Below the title, three Japanese maple leaves, one white and two gray, overlap on a black background."

### 2. Text the Original Left Outside the Tags (4 pages)

Text with no tags at all, on pages where nothing else is tagged (often a page added after the book was tagged). The pipeline tagged it as paragraphs, with no AI and no change to the page. Check where each page is read, and whether any line should be a heading.

- PDF 5 (printed iv): 1,347 characters tagged as 26 paragraphs, read after "Honolulu" on PDF 4 (printed iii).
- PDF 85 (printed 72): 1,529 characters tagged as 15 paragraphs, read after "I recognized it." on PDF 84 (printed 71). Made decoration (running head or page number): "72 Chapter Two". Its last paragraph continues on PDF 86 (printed 73) in the publisher's own tags, so it is split at the page break.
- PDF 157 (printed 144): 2,151 characters tagged as 4 paragraphs, read after "…received the king’s charge to go and punish them." on PDF 156 (printed 143). Made decoration (running head or page number): "144 Chapter Four".
- PDF 158 (printed 145): 1,949 characters tagged as 6 paragraphs, read after PDF 157 (printed 144). Its first paragraph continues the paragraph before it. Made decoration (running head or page number): "Spirit of Han, Genius of Yamato 145". Its last paragraph continues on PDF 159 (printed 146) in the publisher's own tags, so it is split at the page break.

### 3. Alt Text Written or Changed by the AI (1)

| Page | Before | After |
|---|---|---|
| PDF 4 (printed iii) | — | University of Hawaiʻi Press logo |

### 4. Headings

**Check the spaces in 2 joined headings.** Some words touch in the PDF, so a screen reader may read two words as one. Listen to each heading marked CHECK below, and add the missing space in the PDF's tags where it is required.

Labels and subtitles read as part of their chapter's title. The heading is shown exactly as its text stands in the PDF:

| Page | Lines joined | Heading in the PDF | Spaces between words |
|---|---|---|---|
| PDF 22 (printed 9) | Chapter One | Chapter One A Documentary Biography | OK |
| PDF 56 (printed 43) | Chapter Two | Chapter TwoThe Bodhidharma Style and the Poetry Contest in Six Hundred Rounds | **CHECK**: no space between "Two" and "The" |
| PDF 101 (printed 88) | Chapter Three | Chapter Three Teika’s Poetics | OK |
| PDF 137 (printed 124) | Chapter Four | Chapter Four Spirit of Han, Genius of Yamato | OK |
| PDF 177 (printed 164) | Chapter Five · A History of Reception | Chapter FiveTeika ­after TeikaA History of Reception | **CHECK**: no space between "Five" and "Teika", "Teika" and "A" |

The pipeline added the missing spaces to 3 joined headings for screen readers. The printed text of those headings did not change.

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 10 (printed ix) | Acknowledgments |
| PDF 23 (printed 10) | Birth, Childhood, and Youth: 1162–1179 |
| PDF 46 (printed 33) | Old Age and Death: 1221–1241 |
| PDF 58 (printed 45) | Defining DARUMA-UTA |
| PDF 80 (printed 67) | Taste and Judgment in Medieval Japanese Poetry |
| PDF 93 (printed 80) | TAIGEN-DOME |
| PDF 114 (printed 101) | Revisiting MAIGETSUSHŌ and TEIKA JITTEI |
| PDF 125 (printed 112) | Teika’s Judgments at SENGOHYAKUBAN UTAAWASE |
| PDF 169 (printed 156) | China in THE TALE OF MATSURA |
| PDF 184 (printed 171) | Another Contemporary View: Kenreimon-in Ukyō no Daibu |
| PDF 185 (printed 172) | Late Kamakura/Nanbokuchō Period (ca. 1250–1400) |

### 5. Elements Retyped by the AI (79)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Teika | TPT | H1 |
| PDF 8 (printed vii) | Contents | FMH | H2 |
| PDF 10 (printed ix) | Acknowl edgments | FMH | H2 |
| PDF 14 (printed 1) | Introduction | CT | H2 |
| PDF 22 (printed 9) | A Documentary Biography | CT | H2 |
| PDF 23 (printed 10) | Birth, Childhood, and Youth: 1162– 1179 | H1 | H3 |
| PDF 26 (printed 13) | Adulthood and Middle Age: 1180–1201 | H1 | H3 |
| PDF 35 (printed 22) | “Early Old Age”: 1200–1220 | H1 | H3 |
| PDF 46 (printed 33) | Old Age and Death: 1221– 1241 | H1 | H3 |
| PDF 52 (printed 39) | Death | H1 | H3 |
| PDF 55 (printed 42) | Conclusion | H1 | H3 |
| PDF 56 (printed 43) | The Bodhidharma Style and the Poetry Contest in Six Hundred Rounds | CT | H2 |
| PDF 58 (printed 45) | Defining DARUMA- UTA | H1 | H3 |
| PDF 60 (printed 47) | MUMYŌSHŌ | H1 | H3 |
| PDF 62 (printed 49) | Inversions and Substitutions | H1 | H3 |
| PDF 66 (printed 53) | WAKA IROHA | H1 | H3 |
| PDF 69 (printed 56) | KINUGASA NAIFU UTA NO NANJI | H1 | H3 |
| PDF 72 (printed 59) | Omuro gojisshu | H1 | H3 |
| PDF 74 (printed 61) | Jien’s Uses of the Bodhidharma Epithet | H1 | H3 |
| PDF 76 (printed 63) | ROPPYAKUBAN UTAAWASE | H1 | H3 |
| PDF 80 (printed 67) | Taste and Judgment in Medieval Japa nese Poetry | H1 | H3 |
| PDF 93 (printed 80) | TAIGEN- DOME | H1 | H3 |
| PDF 96 (printed 83) | Conclusions | H1 | H3 |
| PDF 97 (printed 84) | USHIN and the Later Poetry | H1 | H3 |
| PDF 101 (printed 88) | Teika’s Poetics | CT | H2 |
| PDF 102 (printed 89) | Limits of Teika’s Theoretical Oeuvre | H1 | H3 |
| PDF 102 (printed 89) | I. Texts That May Be Attributed to Teika with Confidence | H1 | H4 |
| PDF 104 (printed 91) | II. Texts Whose Authorship Is Disputed | H1 | H4 |
| PDF 104 (printed 91) | III. Texts That Are Clearly Forgeries | H1 | H4 |
| PDF 105 (printed 92) | KINDAI SHŪKA | H1 | H3 |
| PDF 112 (printed 99) | EIGA NO TAIGAI | H1 | H3 |
| PDF 114 (printed 101) | Revisiting MAIGETSUSHŌ and T EIKA JITTEI | H1 | H3 |
| PDF 118 (printed 105) | KYŌGOKU CHŪNAGON SŌGO | H1 | H3 |
| PDF 120 (printed 107) | KINUGASA NAIFU NO UTA NO NANJI | H1 | H3 |
| PDF 121 (printed 108) | Preface to SHIN CHOKUSEN WAKASHŪ | H1 | H3 |
| PDF 125 (printed 112) | Teika’s Judgments at S ENGOHYAKUBAN UTAAWASE | H1 | H3 |
| PDF 132 (printed 119) | JUNTOKU-IN ON’HYAKUSHU | H1 | H3 |
| PDF 133 (printed 120) | Conclusion | H1 | H3 |
| PDF 137 (printed 124) | Spirit of Han, Genius of Yamato | CT | H2 |
| PDF 140 (printed 127) | China in the MEIGETSUKI | H1 | H3 |
| PDF 153 (printed 140) | The “Crimson Banners” Remark, Revisited | H1 | H3 |
| PDF 163 (printed 150) | China and THE TALE OF MATSURA | H1 | H3 |
| PDF 164 (printed 151) | Plot Summary | H1 | H3 |
| PDF 165 (printed 152) | Framing Devices | H1 | H3 |
| PDF 167 (printed 154) | Historical and Literary Models in the TALE | H1 | H3 |
| PDF 169 (printed 156) | China in T HE TALE OF MATSURA | H1 | H3 |
| PDF 173 (printed 160) | Conclusions | H1 | H3 |
| PDF 177 (printed 164) | Teika after Teika | CT | H2 |
| PDF 178 (printed 165) | Views of Teika and His Works Recorded in His Own Lifetime | H1 | H3 |
| PDF 184 (printed 171) | Another Con temporary View: Kenreimon-in Ukyō no Daibu | H1 | H3 |
| PDF 185 (printed 172) | Late Kamakura/Nanbokuchō Period (ca. 1250– 1400) | H1 | H3 |
| PDF 188 (printed 175) | The USAGI Forgeries | H1 | H3 |
| PDF 191 (printed 178) | CHIKUENSHŌ | H1 | H3 |
| PDF 194 (printed 181) | TSUREZUREGUSA | H1 | H3 |
| PDF 194 (printed 181) | Muromachi Period | H1 | H3 |
| PDF 195 (printed 182) | SHŌTETSU MONOGATARI | H1 | H3 |
| PDF 198 (printed 185) | Renga | H1 | H3 |
| PDF 199 (printed 186) | Shinkei’s SASAMEGOTO (MURMURED CONVERSATIONS) | H1 | H3 |
| PDF 201 (printed 188) | The Death of Sōgi | H1 | H3 |
| PDF 203 (printed 190) | The Noh Play TEIKA | H1 | H3 |
| PDF 207 (printed 194) | Wabi Tea Ceremony | H1 | H3 |
| PDF 209 (printed 196) | Calligraphy | H1 | H3 |
| PDF 211 (printed 198) | Edo Period | H1 | H3 |
| PDF 214 (printed 201) | KOKUGAKU | H1 | H3 |
| PDF 217 (printed 204) | Later SENRYŪ, KYŌKA | H1 | H3 |
| PDF 219 (printed 206) | Meiji and Beyond | H1 | H3 |
| PDF 220 (printed 207) | Conclusions | H1 | H3 |
| PDF 223 (printed 210) | Conclusion | CT | H2 |
| PDF 228 (printed 215) | Notes | BMH | H2 |
| PDF 228 (printed 215) | Introduction | BMH1 | H3 |
| PDF 228 (printed 215) | Chapter One: A Documentary Biography | BMH1 | H3 |
| PDF 233 (printed 220) | Chapter Two: The Bodhidharma Style | BMH1 | H3 |
| PDF 239 (printed 226) | Chapter Three: Teika’s Poetics | BMH1 | H3 |
| PDF 243 (printed 230) | Chapter Four: Spirit of Han | BMH1 | H3 |
| PDF 249 (printed 236) | Chapter Five: Teika after Teika | BMH1 | H3 |
| PDF 258 (printed 245) | Works Cited | BMH | H2 |
| PDF 270 (printed 257) | Index | BMH | H2 |
| PDF 276 (printed 263) | Index of Poems Cited | BMH | H2 |
| PDF 280 (printed 267) | About the Author | ATAH | H2 |

### 6. Lists and Tables

- Header cells marked by the AI on PDF 94 (printed 81): 1 header row(s), 1 header column(s), 10 cells changed to header cells; 1 title row(s) made the caption, 1 note row(s) moved after the table. Check they are the real headers.
- Header cells marked by the AI on PDF 95 (printed 82): 1 header row(s), 1 header column(s), 15 cells changed to header cells; 1 title row(s) made the caption. Check they are the real headers.
- Header cells marked by the AI on PDF 96 (printed 83): 1 header row(s), 1 header column(s), 20 cells changed to header cells; 1 title row(s) made the caption. Check they are the real headers.

Tables kept as tables (3): check header cells and reading order.

- PDF 94 (printed 81): 11 rows × 3 columns, 0 header cells. "Table 1. Frequency of taigen- dome in seasonal poems of the Hachidaishū"
- PDF 95 (printed 82): 14 rows × 5 columns, 0 header cells. "Table 2. Frequency of taigen- dome at Roppyakuban utaawase"
- PDF 96 (printed 83): 19 rows × 5 columns, 0 header cells. "Table 3. Frequency of taigen- dome in Omuro gojisshu"

### 7. Pages the Audit Marked for a Person

This is a record of what the automated checks found. Nothing was changed because of it.

**Lines not sent to the AI:** the automated checks take these lines for no headings: 4 are running heads. These lines at the top or bottom of their page are its page number, carry it, or come back on the pages around it. Each keeps its tag, unless a hiding rule hides the line.

- 38 lines that look like headings, 34 sent to the AI. The other 4 are on PDF 11 (printed x), PDF 15–16 (printed 2–3), PDF 24 (printed 11)

### 8. Text a Screen Reader Could Not Reach (before this run)

4 pages had text outside the tag tree: 0 orphan runs (marked, but no tag owns them) and 154 untagged runs. Running heads and page numbers among them can be hidden as decoration; real content must be added to the tag tree by a person. After this run: 0 untagged characters, 0 orphan runs remain: not met by the original; nothing was damaged.

Pages: PDF 5 (printed iv), PDF 85 (printed 72), PDF 157–158 (printed 144–145)

### 9. Hidden from Screen Readers (artifacts)

- Rule 1, "page number vii": text matching `vii` on PDF 8 (printed vii) (bottom band)
  - Hid 1 line on PDF 8 (printed vii).
- Rule 2, "page numbers at page foot": text matching `\d{1,3}` on PDF 14–270 (printed 1–257) (bottom band)
  - Hid 4 lines on PDF 14 (printed 1), PDF 101 (printed 88), PDF 228 (printed 215), PDF 270 (printed 257).
  - Already hidden before this run on PDF 22 (printed 9), PDF 56 (printed 43), PDF 137 (printed 124), PDF 177 (printed 164), PDF 223 (printed 210), PDF 258 (printed 245) (not counted).
  - Matched nothing on PDF 15–21 (printed 2–8), PDF 23–55 (printed 10–42), PDF 57–100 (printed 44–87), PDF 102–136 (printed 89–123), PDF 138–176 (printed 125–163), PDF 178–222 (printed 165–209), PDF 224–227 (printed 211–214), PDF 229–257 (printed 216–244), PDF 259–269 (printed 246–256) (not counted).
- Rule 3, "running head Acknowledgments": text matching `(x )?Acknowl ?edgments|x` on PDF 11 (printed x) (top band)
  - Hid 1 line on PDF 11 (printed x).
  - Of these, 1 line on PDF 11 (printed x) was hidden whole: the tag that held only that line was removed from the tag tree.
- Rule 4, "running head Introduction": text matching `(\d{1,3} )?Introduction( \d{1,3})?|\d{1,3}` on PDF 15–16 (printed 2–3) (top band)
  - Hid 2 lines on PDF 15–16 (printed 2–3).
  - Of these, 2 lines on PDF 15–16 (printed 2–3) were hidden whole: the tag that held only that line was removed from the tag tree.
- Rule 5, "running head Chapter One": text matching `(10 )?Chapter One|10` on PDF 23 (printed 10) (top band)
  - Hid 1 line on PDF 23 (printed 10).
  - Of these, 1 line on PDF 23 (printed 10) was hidden whole: the tag that held only that line was removed from the tag tree.
- Rule 6, "running head A Documentary Biography": text matching `A Documentary Biography( 11)?|11` on PDF 24 (printed 11) (top band)
  - Hid 1 line on PDF 24 (printed 11).
  - Of these, 1 line on PDF 24 (printed 11) was hidden whole: the tag that held only that line was removed from the tag tree.
- Rule 7, "running head Notes": text matching `(\d{3} )?Notes to Pages \d+ ?[–-] ?\d+( \d{3})?|\d{3}` on PDF 229–256 (printed 216–243) (top band)
  - Hid 28 lines on PDF 229–256 (printed 216–243).
  - Of these, 28 lines on PDF 229–256 (printed 216–243) were hidden whole: the tag that held only that line was removed from the tag tree.
- Rule 8, "running head Index": text matching `(258 )?Index( 259)?|258|259` on PDF 271–272 (printed 258–259) (top band)
  - Hid 2 lines on PDF 271–272 (printed 258–259).
  - Of these, 2 lines on PDF 271–272 (printed 258–259) were hidden whole: the tag that held only that line was removed from the tag tree.
- Rule 9, "running head Index of Poems Cited": text matching `(264 )?Index of Poems Cited( 265)?|264|265` on PDF 277–278 (printed 264–265) (top band)
  - Hid 2 lines on PDF 277–278 (printed 264–265).
  - Of these, 2 lines on PDF 277–278 (printed 264–265) were hidden whole: the tag that held only that line was removed from the tag tree.

### 10. Reading Order Changes

Listen through these spots with a screen reader.

- Move 1: Section on PDF 94 (printed 81) moved to read after the paragraph on PDF 94–95 (printed 81–82), inside the Story on PDF 14–269 (printed 1–256)
- Move 2: Section on PDF 95 (printed 82) moved to read after the paragraph on PDF 95–96 (printed 82–83), inside the Story on PDF 14–269 (printed 1–256)
- Move 3: Section on PDF 96 (printed 83) moved to read after the paragraph on PDF 96–97 (printed 83–84), inside the Story on PDF 14–269 (printed 1–256)
- Figure on PDF 4 (printed iii) moved to read with its page (it read after PDF 11 (printed x); now after PDF 4 (printed iii))

### 11. Untagged Paths (rules, borders, lines)

47 paths drawn outside any tag were marked as decoration: none of them carries text, an image or a link, and none touches untagged text or images.

Strokes directly under text, marked as decoration. An underline can carry meaning (emphasis, a sound in a romanization); if it does here, that meaning must be given another way (e.g. ActualText or a note):

- PDF 132 (printed 119): 8

### 12. Untagged Content (1 object)

Drawn content that is neither tagged nor marked as decoration (content reused on several pages counts once). Not changed by the pipeline; a person decides whether each is real content (tag it) or decoration (artifact it). Pages with the most:

- PDF 5 (printed iv): 1 image

### 13. Spoken Text (ActualText) Checked Against the Print (5 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 10 (printed ix): the text in the PDF reads "Acknowl edgments" → spoken "Acknowledgments". Applied to “Acknowl edgments” only.
- Accepted, PDF 58 (printed 45): the text in the PDF reads "Defining DARUMA- UTA" → spoken "Defining DARUMA-UTA". Applied to “DARUMA- UTA” only.
- Accepted, PDF 80 (printed 67): the text in the PDF reads "Taste and Judgment in Medieval Japa nese Poetry" → spoken "Taste and Judgment in Medieval Japanese Poetry". Applied to “Japa nese” only.
- Accepted, PDF 93 (printed 80): the text in the PDF reads "TAIGEN- DOME" → spoken "TAIGEN-DOME". Applied to “TAIGEN- DOME” only.
- Accepted, PDF 184 (printed 171): the text in the PDF reads "Another Con temporary View: Kenreimon-in Ukyō no Daibu" → spoken "Another Contemporary View: Kenreimon-in Ukyō no Daibu". Applied to “Con temporary” only.

### 14. Text a Running-head or Page-number Rule Matched But Left Visible (8)

A rule for the top or bottom band hides a run only when everything else on that line is matched too. These runs matched the rule but share their line with other text (for example a note number in the first line of body text), so they were left as they are. Such a line is usually part of the text, but it can be a running head that shares its line with a page number. They are listed here and not counted.

- PDF 47 (printed 34): rule 2, "page numbers at page foot" matched "48" on the line "ket for stolen books in Japan in the early thirteenth century.48"
- PDF 51 (printed 38): rule 2, "page numbers at page foot" matched "56" on the line "and that it was not regarded especially highly.56"
- PDF 62 (printed 49): rule 2, "page numbers at page foot" matched "13" on the line "sabite ‘age, decay,’ but it postdates Mumyōshō by two centuries.13 The"
- PDF 72 (printed 59): rule 2, "page numbers at page foot" matched "36" on the line "forded by poetic language, may be accepted here.36 The speaker longs"
- PDF 97 (printed 84): rule 2, "page numbers at page foot" matched "73" on the line "write poems.”73 A few years later, in his treatise Kindai shūka Teika"
- PDF 102 (printed 89): rule 2, "page numbers at page foot" matched "5" on the line "his disciple Fujiwara no Nagatsuna. Written 1229 or later.5"
- PDF 145 (printed 132): rule 2, "page numbers at page foot" matched "18" on the line "Kaneakira (914–987).18 Kaneakira was a prince who took the Mina-"
- PDF 218 (printed 205): rule 2, "page numbers at page foot" matched "113" on the line "of cheap wine.113"

### 15. Links Whose Description Was Only a URL (9)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 233 (printed 220) | http://21dzk.l.u-tokyo.ac.jp/SAT/ | From SAT Daizōkyō Text Database, 2012 edition, (accessed November 19, 2015). |
| PDF 246 (printed 233) | http://ctext.org/shang-shu/speech-at-bi | Adapted from the translation by James Legge published online by the Chinese Text Project, (accessed November 19, 2015). |
| PDF 246 (printed 233) | http://www.nijl.ac.jp | A copy of this five-volume woodblock edition of Sandai wakashū is in the collection of the National Institute of Japanese Literature and may be viewed online (, call no. 12–250–1/5, accessed August 5, 2016). |
| PDF 247 (printed 234) | http://ctext.org/shang-shu/punitive-expedition-of-yin | Adapted from the translation by James Legge published by the Chinese Text Project, (accessed November 19, 2015). |
| PDF 254 (printed 241) | http://hirota-kansyokai.la.coocan.jp/hirotakansyokai/images/11_kenkyu_teika01.pdf | Unpaged. (accessed November 19, 2015). |
| PDF 256 (printed 243) | http://www.meigetsu-hgc.co.jp | From the corporate website (accessed November 19, 2015). |
| PDF 260 (printed 247) | http://ctext.org | Chinese Text Project. |
| PDF 266 (printed 253) | http://hirota-kansyokai.la.coocan.jp/hirotakansyokai/images/11_kenkyu_teika01.pdf | “Nō ‘Teika’ sunken.” From an unpaged pamphlet to accompany a performance of the play Teika by Hirota Yukitoshi, October 5, 2008, Kongō Noh Theatre, Kyoto. |
| PDF 267 (printed 254) | http://21dzk.l.u-tokyo.ac.jp/SAT/ | SAT Daizōkyō Text Database, 2012 edition. |

### 16. Empty Tags (3 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 2 CN, 1 TPCIT

### 17. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Pages are from the first places veraPDF lists for each rule, so a rule may fail on more pages. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 9 rules failing (the AI can act on 5, the pipeline on 4, only a person on 0). After: 1.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.1-3 | 1.3.1 | Content shall be marked as Artifact or tagged as real content e.g. "Content is neither marked as Artifact nor tagged as real content" | the AI (`artifacts`) | 372 | 1 | still failing | PDF 5 (printed iv) |
| ISO 14289-1 7.2-34 | 3.1.1 | Natural language for text in page content shall be determined | the AI (`document`) | 1235 | 0 | fixed | PDF 5 (printed iv), PDF 10 (printed ix), PDF 17 (printed 4), PDF 18 (printed 5), PDF 19 (printed 6), PDF 20 (printed 7), PDF 21 (printed 8), PDF 22 (printed 9), PDF 25 (printed 12), PDF 26 (printed 13), PDF 27 (printed 14), PDF 28 (printed 15), PDF 29 (printed 16), PDF 30 (printed 17), PDF 31 (printed 18), PDF 32 (printed 19), PDF 33 (printed 20), PDF 34 (printed 21), PDF 35 (printed 22), PDF 36 (printed 23), PDF 37 (printed 24), PDF 38 (printed 25), PDF 39 (printed 26), PDF 40 (printed 27), PDF 41 (printed 28), PDF 42 (printed 29), PDF 43 (printed 30), PDF 44 (printed 31), PDF 45 (printed 32), PDF 46 (printed 33), PDF 47 (printed 34), PDF 48 (printed 35), PDF 49 (printed 36), PDF 50 (printed 37), PDF 51 (printed 38), PDF 52 (printed 39), PDF 53 (printed 40), PDF 54 (printed 41), PDF 55 (printed 42), PDF 56 (printed 43), PDF 57 (printed 44), PDF 58 (printed 45), PDF 59 (printed 46), PDF 60 (printed 47), PDF 61 (printed 48), PDF 62 (printed 49), PDF 63 (printed 50), PDF 64 (printed 51), PDF 65 (printed 52), PDF 66 (printed 53), PDF 67 (printed 54), PDF 68 (printed 55), PDF 69 (printed 56), PDF 70 (printed 57), PDF 71 (printed 58), PDF 72 (printed 59), PDF 73 (printed 60), PDF 74 (printed 61), PDF 75 (printed 62), PDF 76 (printed 63), PDF 77 (printed 64), PDF 78 (printed 65), PDF 79 (printed 66), PDF 80 (printed 67), PDF 81 (printed 68), PDF 82 (printed 69), PDF 83 (printed 70), PDF 84 (printed 71), PDF 85 (printed 72), PDF 86 (printed 73), PDF 87 (printed 74), PDF 88 (printed 75), PDF 89 (printed 76), PDF 90 (printed 77), PDF 91 (printed 78), PDF 92 (printed 79), PDF 93 (printed 80), PDF 94 (printed 81), PDF 95 (printed 82), PDF 96 (printed 83), PDF 97 (printed 84), PDF 98 (printed 85), PDF 99 (printed 86), PDF 100 (printed 87), PDF 102 (printed 89), PDF 103 (printed 90), PDF 104 (printed 91), PDF 105 (printed 92), PDF 106 (printed 93), PDF 107 (printed 94), PDF 108 (printed 95), PDF 109 (printed 96), PDF 110 (printed 97), PDF 111 (printed 98), PDF 112 (printed 99), PDF 113 (printed 100), PDF 114 (printed 101) |
| ISO 14289-1 7.18.5-1 | 2.4.4, 4.1.2 | Links shall be tagged according to ISO 32000-1:2008, 14.8.4.4.2, Link Element | the pipeline | 1232 | 0 | fixed | PDF 8 (printed vii), PDF 10 (printed ix), PDF 14 (printed 1), PDF 22 (printed 9), PDF 56 (printed 43), PDF 85 (printed 72), PDF 94 (printed 81), PDF 95 (printed 82), PDF 101 (printed 88), PDF 137 (printed 124), PDF 157 (printed 144), PDF 158 (printed 145), PDF 177 (printed 164), PDF 223 (printed 210), PDF 228 (printed 215), PDF 258 (printed 245), PDF 270 (printed 257), PDF 271 (printed 258) |
| ISO 14289-1 7.2-30 | 3.1.1, 3.1.2 | Natural language for text in ActualText attribute in Span Marked Content shall be determined | the AI (`document`) | 361 | 0 | fixed | PDF 5 (printed iv), PDF 17 (printed 4), PDF 18 (printed 5), PDF 19 (printed 6), PDF 20 (printed 7), PDF 21 (printed 8), PDF 25 (printed 12), PDF 26 (printed 13), PDF 27 (printed 14), PDF 28 (printed 15), PDF 29 (printed 16), PDF 30 (printed 17), PDF 31 (printed 18), PDF 32 (printed 19), PDF 33 (printed 20), PDF 34 (printed 21), PDF 35 (printed 22), PDF 36 (printed 23), PDF 37 (printed 24), PDF 38 (printed 25), PDF 39 (printed 26), PDF 40 (printed 27), PDF 41 (printed 28), PDF 42 (printed 29), PDF 43 (printed 30), PDF 44 (printed 31), PDF 45 (printed 32), PDF 46 (printed 33), PDF 47 (printed 34), PDF 48 (printed 35), PDF 49 (printed 36), PDF 50 (printed 37), PDF 51 (printed 38), PDF 52 (printed 39), PDF 53 (printed 40), PDF 54 (printed 41), PDF 55 (printed 42), PDF 57 (printed 44), PDF 58 (printed 45), PDF 59 (printed 46), PDF 60 (printed 47), PDF 61 (printed 48), PDF 62 (printed 49), PDF 63 (printed 50), PDF 64 (printed 51), PDF 65 (printed 52), PDF 66 (printed 53), PDF 67 (printed 54), PDF 68 (printed 55), PDF 69 (printed 56), PDF 70 (printed 57), PDF 71 (printed 58), PDF 72 (printed 59), PDF 73 (printed 60), PDF 74 (printed 61), PDF 75 (printed 62), PDF 76 (printed 63), PDF 77 (printed 64), PDF 78 (printed 65), PDF 79 (printed 66), PDF 80 (printed 67), PDF 81 (printed 68), PDF 82 (printed 69), PDF 83 (printed 70), PDF 84 (printed 71), PDF 86 (printed 73), PDF 87 (printed 74), PDF 88 (printed 75), PDF 89 (printed 76), PDF 90 (printed 77), PDF 91 (printed 78), PDF 92 (printed 79), PDF 93 (printed 80), PDF 94 (printed 81), PDF 95 (printed 82), PDF 96 (printed 83), PDF 97 (printed 84), PDF 98 (printed 85), PDF 99 (printed 86), PDF 100 (printed 87), PDF 102 (printed 89), PDF 103 (printed 90), PDF 104 (printed 91), PDF 105 (printed 92), PDF 106 (printed 93), PDF 107 (printed 94), PDF 108 (printed 95), PDF 109 (printed 96), PDF 110 (printed 97), PDF 111 (printed 98), PDF 112 (printed 99), PDF 113 (printed 100), PDF 114 (printed 101), PDF 115 (printed 102), PDF 116 (printed 103), PDF 117 (printed 104), PDF 118 (printed 105), PDF 119 (printed 106), PDF 120 (printed 107), PDF 121 (printed 108), PDF 122 (printed 109), PDF 123 (printed 110), PDF 124 (printed 111), PDF 125 (printed 112), PDF 126 (printed 113), PDF 127 (printed 114), PDF 128 (printed 115), PDF 129 (printed 116), PDF 130 (printed 117), PDF 131 (printed 118), PDF 132 (printed 119), PDF 133 (printed 120), PDF 134 (printed 121), PDF 135 (printed 122), PDF 136 (printed 123), PDF 138 (printed 125), PDF 139 (printed 126), PDF 140 (printed 127), PDF 141 (printed 128), PDF 142 (printed 129), PDF 143 (printed 130), PDF 144 (printed 131), PDF 145 (printed 132), PDF 146 (printed 133), PDF 147 (printed 134), PDF 148 (printed 135), PDF 149 (printed 136), PDF 150 (printed 137), PDF 151 (printed 138), PDF 152 (printed 139), PDF 153 (printed 140), PDF 154 (printed 141), PDF 155 (printed 142), PDF 156 (printed 143), PDF 159 (printed 146), PDF 160 (printed 147), PDF 161 (printed 148), PDF 162 (printed 149), PDF 163 (printed 150), PDF 164 (printed 151), PDF 165 (printed 152), PDF 166 (printed 153), PDF 167 (printed 154), PDF 168 (printed 155), PDF 169 (printed 156), PDF 170 (printed 157), PDF 171 (printed 158), PDF 172 (printed 159), PDF 173 (printed 160), PDF 174 (printed 161), PDF 175 (printed 162), PDF 176 (printed 163), PDF 178 (printed 165), PDF 179 (printed 166), PDF 180 (printed 167), PDF 181 (printed 168), PDF 182 (printed 169), PDF 183 (printed 170), PDF 184 (printed 171), PDF 185 (printed 172), PDF 186 (printed 173), PDF 187 (printed 174), PDF 188 (printed 175), PDF 189 (printed 176), PDF 190 (printed 177), PDF 191 (printed 178), PDF 192 (printed 179), PDF 193 (printed 180), PDF 194 (printed 181), PDF 195 (printed 182), PDF 196 (printed 183), PDF 197 (printed 184), PDF 198 (printed 185), PDF 199 (printed 186), PDF 200 (printed 187), PDF 201 (printed 188), PDF 202 (printed 189), PDF 203 (printed 190), PDF 204 (printed 191), PDF 205 (printed 192), PDF 206 (printed 193), PDF 207 (printed 194), PDF 208 (printed 195), PDF 209 (printed 196), PDF 210 (printed 197), PDF 211 (printed 198), PDF 212 (printed 199), PDF 213 (printed 200), PDF 214 (printed 201), PDF 215 (printed 202), PDF 216 (printed 203), PDF 217 (printed 204), PDF 218 (printed 205), PDF 219 (printed 206), PDF 220 (printed 207), PDF 221 (printed 208), PDF 222 (printed 209), PDF 224 (printed 211), PDF 225 (printed 212), PDF 226 (printed 213), PDF 259 (printed 246), PDF 260 (printed 247), PDF 261 (printed 248), PDF 262 (printed 249), PDF 263 (printed 250), PDF 264 (printed 251), PDF 265 (printed 252), PDF 266 (printed 253), PDF 267 (printed 254), PDF 268 (printed 255), PDF 269 (printed 256), PDF 273 (printed 260), PDF 274 (printed 261) |
| ISO 14289-1 7.18.3-1 | 2.4.3 | Every page on which there is an annotation shall contain in its page dictionary the key Tabs, and its value shall be S | the pipeline (194 changed) | 194 | 0 | fixed | PDF 8 (printed vii), PDF 10 (printed ix), PDF 14 (printed 1), PDF 15 (printed 2), PDF 20 (printed 7), PDF 22 (printed 9), PDF 24 (printed 11), PDF 28 (printed 15), PDF 29 (printed 16), PDF 30 (printed 17), PDF 31 (printed 18), PDF 32 (printed 19), PDF 33 (printed 20), PDF 34 (printed 21), PDF 35 (printed 22), PDF 36 (printed 23), PDF 37 (printed 24), PDF 38 (printed 25), PDF 39 (printed 26), PDF 41 (printed 28), PDF 42 (printed 29), PDF 43 (printed 30), PDF 45 (printed 32), PDF 46 (printed 33), PDF 47 (printed 34), PDF 48 (printed 35), PDF 50 (printed 37), PDF 51 (printed 38), PDF 52 (printed 39), PDF 53 (printed 40), PDF 54 (printed 41), PDF 56 (printed 43), PDF 57 (printed 44), PDF 58 (printed 45), PDF 59 (printed 46), PDF 60 (printed 47), PDF 61 (printed 48), PDF 62 (printed 49), PDF 63 (printed 50), PDF 64 (printed 51), PDF 65 (printed 52), PDF 66 (printed 53), PDF 67 (printed 54), PDF 68 (printed 55), PDF 69 (printed 56), PDF 70 (printed 57), PDF 71 (printed 58), PDF 72 (printed 59), PDF 73 (printed 60), PDF 74 (printed 61), PDF 75 (printed 62), PDF 76 (printed 63), PDF 77 (printed 64), PDF 78 (printed 65), PDF 79 (printed 66), PDF 80 (printed 67), PDF 81 (printed 68), PDF 82 (printed 69), PDF 83 (printed 70), PDF 85 (printed 72), PDF 88 (printed 75), PDF 89 (printed 76), PDF 90 (printed 77), PDF 91 (printed 78), PDF 92 (printed 79), PDF 93 (printed 80), PDF 94 (printed 81), PDF 95 (printed 82), PDF 97 (printed 84), PDF 98 (printed 85), PDF 99 (printed 86), PDF 101 (printed 88), PDF 102 (printed 89), PDF 103 (printed 90), PDF 104 (printed 91), PDF 105 (printed 92), PDF 106 (printed 93), PDF 107 (printed 94), PDF 108 (printed 95), PDF 110 (printed 97), PDF 112 (printed 99), PDF 115 (printed 102), PDF 116 (printed 103), PDF 117 (printed 104), PDF 118 (printed 105), PDF 119 (printed 106), PDF 120 (printed 107), PDF 123 (printed 110), PDF 125 (printed 112), PDF 126 (printed 113), PDF 127 (printed 114), PDF 128 (printed 115), PDF 129 (printed 116), PDF 130 (printed 117), PDF 131 (printed 118), PDF 132 (printed 119), PDF 133 (printed 120), PDF 137 (printed 124), PDF 138 (printed 125), PDF 141 (printed 128), PDF 142 (printed 129), PDF 143 (printed 130), PDF 144 (printed 131), PDF 145 (printed 132), PDF 146 (printed 133), PDF 147 (printed 134), PDF 148 (printed 135), PDF 149 (printed 136), PDF 150 (printed 137), PDF 151 (printed 138), PDF 152 (printed 139), PDF 153 (printed 140), PDF 154 (printed 141), PDF 155 (printed 142), PDF 156 (printed 143), PDF 157 (printed 144), PDF 158 (printed 145), PDF 159 (printed 146), PDF 160 (printed 147), PDF 161 (printed 148), PDF 162 (printed 149), PDF 164 (printed 151), PDF 166 (printed 153), PDF 167 (printed 154), PDF 168 (printed 155), PDF 169 (printed 156), PDF 170 (printed 157), PDF 171 (printed 158), PDF 172 (printed 159), PDF 173 (printed 160), PDF 174 (printed 161), PDF 176 (printed 163), PDF 177 (printed 164), PDF 178 (printed 165), PDF 179 (printed 166), PDF 180 (printed 167), PDF 181 (printed 168), PDF 182 (printed 169), PDF 183 (printed 170), PDF 184 (printed 171), PDF 185 (printed 172), PDF 186 (printed 173), PDF 187 (printed 174), PDF 188 (printed 175), PDF 189 (printed 176), PDF 190 (printed 177), PDF 191 (printed 178), PDF 192 (printed 179), PDF 193 (printed 180), PDF 194 (printed 181), PDF 195 (printed 182), PDF 196 (printed 183), PDF 197 (printed 184), PDF 198 (printed 185), PDF 199 (printed 186), PDF 200 (printed 187), PDF 201 (printed 188), PDF 202 (printed 189), PDF 203 (printed 190), PDF 204 (printed 191), PDF 205 (printed 192), PDF 206 (printed 193), PDF 207 (printed 194), PDF 208 (printed 195), PDF 209 (printed 196), PDF 210 (printed 197), PDF 211 (printed 198), PDF 212 (printed 199), PDF 213 (printed 200), PDF 214 (printed 201), PDF 215 (printed 202), PDF 216 (printed 203), PDF 217 (printed 204), PDF 218 (printed 205), PDF 220 (printed 207), PDF 223 (printed 210), PDF 228 (printed 215), PDF 233 (printed 220), PDF 246 (printed 233), PDF 247 (printed 234), PDF 254 (printed 241), PDF 256 (printed 243), PDF 258 (printed 245), PDF 260 (printed 247), PDF 266 (printed 253), PDF 267 (printed 254), PDF 270 (printed 257), PDF 271 (printed 258), PDF 272 (printed 259), PDF 273 (printed 260), PDF 274 (printed 261), PDF 276 (printed 263), PDF 277 (printed 264), PDF 278 (printed 265) |
| ISO 14289-1 7.2-2 | 3.1.2 | Natural language in the Outline entries shall be determined | the AI (`document`) | 36 | 0 | fixed | page: not on this tag |
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.1-10 | 2.4.2 | The document catalog dictionary shall include a ViewerPreferences dictionary containing a DisplayDocTitle key, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.3-1 | 1.1.1 | Figure tags shall include an alternative representation or replacement text that represents the contents marked with the Figure tag as noted in ISO 32000-1:2008, 14.7.2, Table 323 | the AI (`alt`) | 1 | 0 | fixed | PDF 4 (printed iii) |

PDF/UA-only, not required for WCAG (not counted):

- 7.2-33: language of the XMP metadata, not of the content (2 before → 0 after), fixed by the pipeline

### 18. Deferred by the AI

- **Printed text on the copyright page and on three text pages is not tagged, so a screen reader skips it. It needs to be tagged as real content in reading order, with the running heads and page numbers on those pages hidden.**: This includes the copyright and cataloging information and large parts of the body text. It cannot be added to the tags automatically. [PDF 5 (printed iv), PDF 85 (printed 72), PDF 157 (printed 144), PDF 158 (printed 145)]
- **Check where Tables 1, 2 and 3 are read. They are to be moved together to just before the text of PDF 97 (printed 84), so Table 1 and Table 2 may be read later than where they are printed.**: The three tables were tagged apart from the surrounding text. [PDF 94–97 (printed 81–84)]
- **Some words are extracted with a space inside them (for example "Japa nese", "w ere", "h ouse"). Check how a screen reader speaks them. The pages listed are examples, and the problem may occur elsewhere.**: Body text with these breaks may be mispronounced and is harder to search. [PDF 4 (printed iii), PDF 10 (printed ix), PDF 27 (printed 14), PDF 33 (printed 20), PDF 76 (printed 63), PDF 110 (printed 97), PDF 136 (printed 123), PDF 138 (printed 125)]

Reviewer note from the AI: Section headings are printed alike and are all set to level 3. The three numbered text categories (I to III) under "Limits of Teika’s Theoretical Oeuvre" are set to level 4 because of their wording and position. Chapter labels and the Chapter Five subtitle are folded into the chapter titles.

The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. What was not done is listed under "Decisions Not Applied".

### 19. Deferred by the Pipeline

- **68 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)** have no language tag: the language step, which names their language, was not run.

### 20. Decisions Not Applied (2)

Rejected by validation or by the pipeline; nothing was half-applied.

- **Item to hide as decoration: "title page ornament"** on PDF 4 (printed iii): Only a figure drawn as one image can be hidden as decoration.
- **Item to hide as decoration: "title page ornament"** on PDF 4 (printed iii): Only a figure drawn as one image can be hidden as decoration.

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 2 |
| leftover text: untagged text on a page with no tags, tagged as paragraphs | 51 |
| leftover text: running heads and folios made decoration | 3 |
| artifact: "page number vii" | 1 |
| artifact: "running head Acknowledgments" | 2 |
| artifact: "page numbers at page foot" | 4 |
| artifact: "running head Introduction" | 5 |
| artifact: "running head Chapter One" | 2 |
| artifact: "running head A Documentary Biography" | 3 |
| artifact: "running head Notes" | 56 |
| artifact: "running head Index" | 7 |
| artifact: "running head Index of Poems Cited" | 5 |
| document: title | 1 |
| document: /Lang | 1 |
| heading: a label or subtitle joined to its title | 6 |
| retype → H1 | 1 |
| retype → H2 | 14 |
| retype → H3 | 61 |
| retype → H4 | 3 |
| table: header cells marked (work order) | 45 |
| table: caption made from the title rows | 3 |
| table: note row → paragraph after the table | 1 |
| figure: alt text | 1 |
| list: built | 8 |
| contents: TOC entries | 11 |
| contents: TOC built | 1 |
| notes: Note with /ID | 410 |
| links: /Contents set | 1648 |
| links: new Link element created | 31 |
| links: wraps its text | 19 |
| links: placed after shared text | 5 |
| links: note reference wrapped | 7 |
| links: joined existing Link | 1617 |
| links: URL-only description replaced by the sentence around it | 9 |
| links: the same description for the rest of an address on another line | 3 |
| order: section moved | 3 |
| order: figure moved to its page | 1 |
| contents: entry wrapped in Reference | 10 |
| order: empty container removed | 42 |
| figure: whole page wrapped as one Figure | 1 |
| figure: alt text from the work order (page figure) | 1 |
| structure: empty tag removed (proven empty) | 3 |
| artifact: untagged path with no content (rule, border, line) | 47 |
| split words: word joined inside a line (spoken text) | 1688 |
| hyphens: word joined across a line end (spoken text) | 1288 |
| spoken text: placed on the corrected words | 11 |
| heading: missing space added where two of its lines meet (spoken text) | 3 |
| back matter: bibliography entry tagged BibEntry | 225 |
| back matter: index wrapped in Index | 2 |
| tag tree index: entries repaired | 1 |
| tab order: /Tabs /S set on pages with annotations | 194 |

Line-end hyphens (checklist 3.3): 1,288 of 1,427 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 139 are left as printed (44 keep their hyphen; 29 can't be told by the word list or the book; 8 sit at a page or column break, or have something between the halves; 6 have a half cut short by a space inside the word; 52 were refused by a check).

Words split inside a line: 1,688 of 1,706 words drawn with a space inside them (1,668 with a space that the publisher marked, 38 with one that takes no room on the page) are given their whole spelling as spoken text, so a screen reader reads them whole (619 are hyphenated compounds such as "thirty- one", read with the hyphen); 18 are left as printed (3 are covered by a line-end pair or a heading's spoken text; 8 have their pieces under different tags or apart in the content; 1 is untagged or rotated text; 6 were refused by a check). 2,608 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `teika_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `teika_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
