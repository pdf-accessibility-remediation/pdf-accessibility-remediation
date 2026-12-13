# Remediation Review: teika.pdf

Result: `teika_remediated.pdf`

281 pages · run December 13, 2026, at 9:11 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v13 (98a77acfd96e478e) · AI cost $0.236 ($0.0008 per page), from the original AI request on December 2, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.7s · audit 28.5s · reuse saved reply 1.7s · apply 45.6s · verify 48.0s · total 124.5s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- Safety Checks: Not Met (the original leaves 1 object untagged on PDF 5 (printed iv); nothing was damaged)
- Language Tags: Not Done (the language step was not run)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · NOT MET all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 15 (6 deferred by the AI · 6 deferred by the executor · 3 CHECK rows)  
**AI decisions:** 58 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 1,648 · note IDs 411 · pages given tab order 194 · decorative lines marked 47 · title shown in the window 2 · marked as tagged 1 · whole-page figures wrapped 1 · empty tags removed 1 · tag-tree index entries 1  
**veraPDF (WCAG 2.2 machine checks):** 9 WCAG rules failing before (3,433 checks) → 1 after (1 check) · 0 newly failing

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| All content tagged or marked as decoration: Not met by the original: 0 untagged characters · 1 untagged object (1 image) on PDF 5 (printed iv). Nothing was damaged. | PDF 5 (printed iv) | [Automated Checks](#automated-checks) |
| Executor applied every decision: 28 rejected · 0 failed (listed under "Decisions not applied") | see §18 | [§18](#18-decisions-not-applied-32) |
| Content neither tagged nor marked as decoration (veraPDF 7.1-3, 1 check) | PDF 5 (printed iv) | [§14](#14-verapdf-wcag-22-machine-profile-before-and-after) |
| 68 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run) | 19 pages, PDF 60 (printed 47) to PDF 247 (printed 234) | [§17](#17-deferred-by-the-executor) |
| text rule "running head Acknowledgments" matched no text on PDF 11 (printed x) | see §17 | [§17](#17-deferred-by-the-executor) |
| … and 10 more | | §16, §17 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a person to check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | **CHECK** | Not met by the original: 0 untagged characters · 1 untagged object (1 image) on PDF 5 (printed iv). Nothing was damaged. |
| Untagged paths: none left | OK | 0 untagged paths · 47 rules, borders and lines marked as decoration by this run |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
| Page-level figure wrap | OK | PDF 1 (printed Cover) wrapped as one Figure |
| Empty tags removed when proven empty | OK | 1 removed |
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
| Every Note has a unique ID | OK | 411 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 36 bookmarks |
| Model reply held one work order | OK | one |
| Executor applied every decision | **CHECK** | 28 rejected · 0 failed (listed under "Decisions not applied") |
| Nothing deferred by the executor | **CHECK** | 6 deferred (listed under "Deferred by the executor") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without ToUnicode (5 more have none and need none: standard encoding, non-symbolic) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 194 pages with annotations lack /Tabs /S (log: 194 set by this run) |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Teika: The Life and Works of a Medieval Japanese Poet" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | **CHECK** | before: 9 WCAG rules failed (3433 checks) → after: 1 WCAG rule failed (1 checks) (listed under "veraPDF") |
| veraPDF: no rule newly failing or failing more often | OK | 9 fixed · 1 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 2 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 271 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 9 already in the original, of 46 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Teika: The Life and Works of a Medieval Japanese Poet" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |

## For a Person to Check

### 1. Pages Wrapped as One Figure (1)

Pages with nothing tagged and nothing marked as decoration that hold a drawing (a full-page map, plate or cover). Each page was wrapped whole in one Figure; nothing on it was changed or removed.

- PDF 1 (printed Cover): read first in the document. Alt text from the AI: "Front cover of Teika: The Life and Works of a Medieval Japanese Poet by Paul S. Atkins. Three maple leaves, two gray and one white in the foreground, lie on a black background. The title TEIKA is in large white capitals at the top, the subtitle is in gold below it, and the author's name is in gold at the bottom."

### 2. Text the Original Left Outside the Tags (4 pages)

Text with no tags at all, on pages where nothing else is tagged (often a page added after the book was tagged). The pipeline tagged it as paragraphs, with no AI and no change to the page. Check where each page is read, and whether any line should be a heading.

- PDF 5 (printed iv): 1,347 characters tagged as 26 paragraphs, read after "Honolulu" on PDF 4 (printed iii).
- PDF 85 (printed 72): 1,529 characters tagged as 15 paragraphs, read after "I recognized it." on PDF 84 (printed 71). Made decoration (running head or page number): "72 Chapter Two". Its last paragraph continues on PDF 86 (printed 73) in the publisher's own tags, so it is split at the page break.
- PDF 157 (printed 144): 2,151 characters tagged as 4 paragraphs, read after "…received the king’s charge to go and punish them." on PDF 156 (printed 143). Made decoration (running head or page number): "144 Chapter Four".
- PDF 158 (printed 145): 1,949 characters tagged as 6 paragraphs, read after PDF 157 (printed 144). Its first paragraph continues the paragraph before it. Made decoration (running head or page number): "Spirit of Han, Genius of Yamato 145". Its last paragraph continues on PDF 159 (printed 146) in the publisher's own tags, so it is split at the page break.

### 3. Alt Text Written or Changed by the AI (1)

| Page | Before | After |
|---|---|---|
| PDF 4 (printed iii) | — | University of Hawai‘i Press logo |

### 4. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| CT | H2 | RoleMap | 7 |
| FMH | H2 | RoleMap | 2 |
| BMH | H2 | RoleMap | 4 |
| BMH1 | H3 | RoleMap | 6 |
| ATAH | H2 | RoleMap | 1 |
| H1 | H3 | retype (standard tag) | 58 |

Merged: `CN` into the next `CT`; `CST` into the prev `CT`

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 10 (printed ix) | Acknowledgments |
| PDF 22 (printed 9) | Chapter One A Documentary Biography |
| PDF 56 (printed 43) | Chapter Two The Bodhidharma Style and the Poetry Contest in Six Hundred Rounds |
| PDF 80 (printed 67) | Taste and Judgment in Medieval Japanese Poetry |
| PDF 101 (printed 88) | Chapter Three Teika’s Poetics |
| PDF 114 (printed 101) | Revisiting Maigetsushō and Teika jittei |
| PDF 125 (printed 112) | Teika’s Judgments at Sengohyakuban utaawase |
| PDF 137 (printed 124) | Chapter Four Spirit of Han, Genius of Yamato |
| PDF 169 (printed 156) | China in The Tale of Matsura |
| PDF 177 (printed 164) | Chapter Five Teika after Teika A History of Reception |
| PDF 184 (printed 171) | Another Contemporary View: Kenreimon-in Ukyō no Daibu |

### 5. Elements Retyped by the AI (4)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Teika | TPT | H1 |
| PDF 102 (printed 89) | I. Texts That May Be Attributed to Teika with Confidence | H1 | H4 |
| PDF 104 (printed 91) | II. Texts Whose Authorship Is Disputed | H1 | H4 |
| PDF 104 (printed 91) | III. Texts That Are Clearly Forgeries | H1 | H4 |

### 6. Lists and Tables

- Header cells marked by the AI on PDF 94 (printed 81): 1 header row(s), 0 header column(s), 2 cells changed to header cells; 1 title row(s) made the caption, 1 note row(s) moved after the table. Check they are the real headers.
- Header cells marked by the AI on PDF 95 (printed 82): 1 header row(s), 0 header column(s), 3 cells changed to header cells; 1 title row(s) made the caption. Check they are the real headers.
- Header cells marked by the AI on PDF 96 (printed 83): 1 header row(s), 0 header column(s), 3 cells changed to header cells; 1 title row(s) made the caption. Check they are the real headers.

Tables kept as tables (3): check header cells and reading order.

- PDF 94 (printed 81): 11 rows × 3 columns, 0 header cells. "Table 1. Frequency of taigen- dome in seasonal poems of the Hachidaishū"
- PDF 95 (printed 82): 14 rows × 5 columns, 0 header cells. "Table 2. Frequency of taigen- dome at Roppyakuban utaawase"
- PDF 96 (printed 83): 19 rows × 5 columns, 0 header cells. "Table 3. Frequency of taigen- dome in Omuro gojisshu"

### 7. Text a Screen Reader Could Not Reach (before this run)

4 pages had text outside the tag tree: 0 orphan runs (marked, but no tag owns them) and 154 untagged runs. Running heads and page numbers among them can be hidden as decoration; real content must be added to the tag tree by a person. After this run: 0 untagged characters, 0 orphan runs remain: not met by the original; nothing was damaged.

Pages: PDF 5 (printed iv), PDF 85 (printed 72), PDF 157–158 (printed 144–145)

### 8. Hidden from Screen Readers (artifacts)

- "running head Acknowledgments": text matching `(x )?Acknowl edgments( x)?` on PDF 11 (printed x)
- "running head Introduction": text matching `(\d+ )?Introduction( \d+)?` on PDF 15–16 (printed 2–3)
- "running head Chapter One": text matching `(\d+ )?(Chapter One|A Documentary Biography)( \d+)?` on PDF 23–24 (printed 10–11)
- "running head Notes": text matching `(\d+ )?Notes to Pages \d+–\d+( \d+)?` on PDF 229–256 (printed 216–243)
- "page number in Notes heads": text matching `\d+` on PDF 229–256 (printed 216–243)
- "running head Index": text matching `(\d+ )?Index( \d+)?` on PDF 271–272 (printed 258–259)
- "running head Index of Poems Cited": text matching `(\d+ )?Index of Poems Cited( \d+)?` on PDF 277–278 (printed 264–265)
- "folio vii": text matching `vii` on PDF 8 (printed vii)
- "folio 1": text matching `1` on PDF 14 (printed 1)
- "folio 88": text matching `88` on PDF 101 (printed 88)
- "folio 215": text matching `215` on PDF 228 (printed 215)
- "folio 257": text matching `257` on PDF 270 (printed 257)

### 9. Untagged Paths (rules, borders, lines)

47 paths drawn outside any tag were marked as decoration: none of them carries text, an image or a link, and none touches untagged text or images.

Strokes directly under text, marked as decoration. An underline can carry meaning (emphasis, a sound in a romanization); if it does here, that meaning must be given another way (e.g. ActualText or a note):

- PDF 132 (printed 119): 8

### 10. Untagged Content (1 object)

Drawn content that is neither tagged nor marked as decoration (content reused on several pages counts once). Not changed by the pipeline; a person decides whether each is real content (tag it) or decoration (artifact it). Pages with the most:

- PDF 5 (printed iv): 1 image

### 11. Spoken Text (ActualText) Checked Against the Print (11 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 10 (printed ix): printed "Acknowl edgments" → spoken "Acknowledgments". Applied to “Acknowl edgments” only.
- Accepted, PDF 22 (printed 9): printed "Chapter One A Documentary Biography" → spoken "Chapter One A Documentary Biography". A space is added after “Chapter One”.
- Accepted, PDF 56 (printed 43): printed "Chapter Two The Bodhidharma Style and the Poetry Contest in Six Hundred Rounds" → spoken "Chapter Two The Bodhidharma Style and the Poetry Contest in Six Hundred Rounds". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 80 (printed 67): printed "Taste and Judgment in Medieval Japa nese Poetry" → spoken "Taste and Judgment in Medieval Japanese Poetry". Applied to “Japa nese” only.
- Accepted, PDF 101 (printed 88): printed "Chapter Three Teika’s Poetics" → spoken "Chapter Three Teika’s Poetics". A space is added after “Chapter Three”.
- Accepted, PDF 114 (printed 101): printed "Revisiting MAIGETSUSHŌ and T EIKA JITTEI" → spoken "Revisiting Maigetsushō and Teika jittei". Applied to “MAIGETSUSHŌ” and “T EIKA JITTEI” only.
- Accepted, PDF 125 (printed 112): printed "Teika’s Judgments at S ENGOHYAKUBAN UTAAWASE" → spoken "Teika’s Judgments at Sengohyakuban utaawase". Applied to “S ENGOHYAKUBAN UTAAWASE” only.
- Accepted, PDF 137 (printed 124): printed "Chapter Four Spirit of Han, Genius of Yamato" → spoken "Chapter Four Spirit of Han, Genius of Yamato". A space is added after “Chapter Four”.
- Accepted, PDF 169 (printed 156): printed "China in T HE TALE OF MATSURA" → spoken "China in The Tale of Matsura". Applied to “T HE TALE OF MATSURA” only.
- Accepted, PDF 177 (printed 164): printed "Chapter Five Teika after Teika A History of Reception" → spoken "Chapter Five Teika after Teika A History of Reception". A space is added after “Chapter Five” and after “Teika after Teika”.
- Accepted, PDF 184 (printed 171): printed "Another Con temporary View: Kenreimon-in Ukyō no Daibu" → spoken "Another Contemporary View: Kenreimon-in Ukyō no Daibu". Applied to “Con temporary” only.

### 12. Text a Running-head or Page-number Rule Matched But Left Visible (9)

A rule for the top or bottom band hides a run only when everything else on that line is matched too. These runs matched the rule but share their line with other text (for example a note number in the first line of body text), so they were left as they are.

- PDF 11 (printed x): rule "running head Acknowledgments" matched "Acknowl edgments" on the line "x Acknowl edgments"
- PDF 15 (printed 2): rule "running head Introduction" matched "Introduction" on the line "2 Introduction"
- PDF 16 (printed 3): rule "running head Introduction" matched "Introduction" on the line "Introduction 3"
- PDF 23 (printed 10): rule "running head Chapter One" matched "Chapter One" on the line "10 Chapter One"
- PDF 24 (printed 11): rule "running head Chapter One" matched "A Documentary Biography" on the line "A Documentary Biography 11"
- PDF 271 (printed 258): rule "running head Index" matched "Index" on the line "258 Index"
- PDF 272 (printed 259): rule "running head Index" matched "Index" on the line "Index 259"
- PDF 277 (printed 264): rule "running head Index of Poems Cited" matched "Index of Poems Cited" on the line "264 Index of Poems Cited"
- PDF 278 (printed 265): rule "running head Index of Poems Cited" matched "Index of Poems Cited" on the line "Index of Poems Cited 265"

### 13. Empty Tags (1 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText, E or ID, and nothing in the file refers to it except its parent. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 1 TPCIT

### 14. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (7da399cf5baa). Counts are failed checks; pages are from the first checks veraPDF lists for each rule, so a rule may fail on more pages. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means this run broke something the original passed. Before: 9 rules failing (the AI can act on 5, the pipeline on 4, only a person on 0). After: 1.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.1-3 | 1.3.1 | Content shall be marked as Artifact or tagged as real content e.g. "Content is neither marked as Artifact nor tagged as real content" | the AI (`artifacts`) | 372 | 1 | still failing | PDF 5 (printed iv) |
| ISO 14289-1 7.2-34 | 3.1.1 | Natural language for text in page content shall be determined | the AI (`document`) | 1235 | 0 | fixed | PDF 5 (printed iv) |
| ISO 14289-1 7.18.5-1 | 2.4.4, 4.1.2 | Links shall be tagged according to ISO 32000-1:2008, 14.8.4.4.2, Link Element | the pipeline | 1232 | 0 | fixed | PDF 8 (printed vii), PDF 10 (printed ix), PDF 14 (printed 1), PDF 22 (printed 9), PDF 56 (printed 43), PDF 85 (printed 72), PDF 94 (printed 81), PDF 95 (printed 82) |
| ISO 14289-1 7.2-30 | 3.1.1, 3.1.2 | Natural language for text in ActualText attribute in Span Marked Content shall be determined | the AI (`document`) | 361 | 0 | fixed | PDF 5 (printed iv), PDF 17 (printed 4) |
| ISO 14289-1 7.18.3-1 | 2.4.3 | Every page on which there is an annotation shall contain in its page dictionary the key Tabs, and its value shall be S | the pipeline (194 changed) | 194 | 0 | fixed | PDF 8 (printed vii), PDF 10 (printed ix), PDF 14 (printed 1), PDF 15 (printed 2), PDF 20 (printed 7), PDF 22 (printed 9), PDF 24 (printed 11), PDF 28 (printed 15), PDF 29 (printed 16), PDF 30 (printed 17), PDF 31 (printed 18), PDF 32 (printed 19), PDF 33 (printed 20), PDF 34 (printed 21), PDF 35 (printed 22), PDF 36 (printed 23), PDF 37 (printed 24), PDF 38 (printed 25), PDF 39 (printed 26), PDF 41 (printed 28) |
| ISO 14289-1 7.2-2 | 3.1.2 | Natural language in the Outline entries shall be determined | the AI (`document`) | 36 | 0 | fixed | page: not on this tag |
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.1-10 | 2.4.2 | The document catalog dictionary shall include a ViewerPreferences dictionary containing a DisplayDocTitle key, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.3-1 | 1.1.1 | Figure tags shall include an alternative representation or replacement text that represents the contents marked with the Figure tag as noted in ISO 32000-1:2008, 14.7.2, Table 323 | the AI (`alt`) | 1 | 0 | fixed | PDF 4 (printed iii) |

### 15. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 31 small sections are read more than 5 pages after their printed page, after a longer section that covers them. Not a failure (long stories overlap in InDesign books), but a screen reader hears them far from where they are printed: PDF 94 (printed 81) read after PDF 269 (printed 256); PDF 95 (printed 82) read after PDF 269 (printed 256); PDF 96 (printed 83) read after PDF 269 (printed 256); PDF 229 (printed 216) read after PDF 269 (printed 256); PDF 230 (printed 217) read after PDF 269 (printed 256); PDF 231 (printed 218) read after PDF 269 (printed 256); PDF 232 (printed 219) read after PDF 269 (printed 256); PDF 233 (printed 220) read after PDF 269 (printed 256); PDF 234 (printed 221) read after PDF 269 (printed 256); PDF 235 (printed 222) read after PDF 269 (printed 256); PDF 236 (printed 223) read after PDF 269 (printed 256); PDF 237 (printed 224) read after PDF 269 (printed 256) and 19 more
- 1.3.2 9 sections read away from their printed place, as in the original (this run did not move them). Listen through each where it is read, or move it with move_section:
  - PDF 11 (printed x): Story "x Acknowledgments", read before PDF 2 (printed i)
  - PDF 15 (printed 2): Story "2 Introduction", read between PDF 12 (printed xi) and PDF 14 (printed 1)
  - PDF 16 (printed 3): Story "Introduction 3", read between PDF 12 (printed xi) and PDF 14 (printed 1)
  - PDF 23 (printed 10): Story "10 Chapter One", read between PDF 12 (printed xi) and PDF 14 (printed 1)
  - PDF 24 (printed 11): Story "A Documentary Biography 11", read between PDF 12 (printed xi) and PDF 14 (printed 1)
  - PDF 271 (printed 258): Story "258 Index", read between PDF 256 (printed 243) and PDF 270 (printed 257)
  - PDF 272 (printed 259): Story "Index 259", read between PDF 256 (printed 243) and PDF 270 (printed 257)
  - PDF 277 (printed 264): Story "264 Index of Poems Cited", read between PDF 256 (printed 243) and PDF 270 (printed 257)
  - PDF 278 (printed 265): Story "Index of Poems Cited 265", read between PDF 256 (printed 243) and PDF 270 (printed 257)

### 16. Deferred by the AI

- **Untagged body text: whole pages of real content (running heads, poems and prose) are neither tagged nor artifacts**: Real content cannot be hidden as an artifact and the work order cannot tag it. A person must tag these pages (veraPDF 7.1-3). [PDF 85 (printed 72), PDF 157 (printed 144), PDF 158 (printed 145)]
- **Heading levels of the former H1-style section headings**: All were mapped to H3, because the digest shows no clear size or weight difference between sections and subsections. Small-caps headings (e.g. MUMYŌSHŌ, WAKA IROHA, KINDAI SHŪKA, TSUREZUREGUSA) may be subsections (H4) of the headings before them. A person should check the outline. [PDF 60 (printed 47), PDF 66 (printed 53), PDF 69 (printed 56), PDF 76 (printed 63), PDF 93 (printed 80), PDF 105 (printed 92), PDF 112 (printed 99), PDF 114 (printed 101), PDF 118 (printed 105), PDF 120 (printed 107), PDF 121 (printed 108), PDF 125 (printed 112), PDF 132 (printed 119), PDF 163 (printed 150), PDF 169 (printed 156), PDF 191 (printed 178), PDF 194 (printed 181), PDF 195 (printed 182), PDF 199 (printed 186), PDF 214 (printed 201), PDF 217 (printed 204)]
- **Numbered lists in styles NLF/NL/NLL (tagged as paragraphs)**: The first and last list items do not pair up (6 NLF against 5 NLL) and some lists have two levels (I./A./1.), so they were not converted to lists. [PDF 20 (printed 7), PDF 21 (printed 8), PDF 102 (printed 89), PDF 104 (printed 91), PDF 188 (printed 175), PDF 189 (printed 176)]
- **Index text layer**: Page numbers in the index entries are garbled or out of order in the extracted text (e.g. 'calligraphy, , , –, , –, 38164196972012069 242'). The text layer needs a person to check it, and ActualText was not attempted. [PDF 270 (printed 257), PDF 271 (printed 258), PDF 272 (printed 259), PDF 273 (printed 260), PDF 274 (printed 261), PDF 275 (printed 262), PDF 276 (printed 263), PDF 277 (printed 264), PDF 278 (printed 265)]
- **Text layer quality**: The suspect-token rate is raised on some pages (e.g. 4, 244, 261, 262, 265, 267, 268, 269), and extraction splits words (e.g. 'Japa nese'). The text was not changed; only a few headings got ActualText. [PDF 4 (printed iii), PDF 244 (printed 231), PDF 261 (printed 248), PDF 262 (printed 249), PDF 265 (printed 252), PDF 267 (printed 254), PDF 268 (printed 255), PDF 269 (printed 256)]
- **Reading order of tables 1–3 (moved by move_section)**: The tables were moved from the end of the reading order to just after their page's text. A person should check where on the page each table belongs relative to the body text. [PDF 94 (printed 81), PDF 95 (printed 82), PDF 96 (printed 83)]

Reviewer note from the AI: The book is tagged by InDesign with custom styles all mapped to P, so styles were mapped to heading levels in the rolemap: CT (chapter title) H2, with 'Chapter N' labels (CN) merged into it and the Chapter Five subtitle (CST) merged into its title; FMH and BMH H2; BMH1 (notes chapter heads) H3; the existing H1 style (in-chapter sections) H3; the title-page 'Teika' (TPT) H1. Running heads and folios are hidden by text rules, and the executor reports any rule that matches nothing. The three tables are headed by one header row, with a title row, and a note row for Table 1. The cover (PDF 1) and the copyright page (PDF 5, printed iv) are handled as page_figures. CJK and other language runs are left to the language step. The bulleted list on PDF 77 (printed 64) keeps its printed bullets, so numbering is None to avoid doubling them.

### 17. Deferred by the Executor

- **68 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)** have no language tag: the language step, which names their language, was not run.
- text rule "running head Acknowledgments" matched no text on PDF 11 (printed x): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- text rule "running head Introduction" matched no text on PDF 15–16 (printed 2–3): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- text rule "running head Chapter One" matched no text on PDF 23–24 (printed 10–11): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- text rule "running head Index" matched no text on PDF 271–272 (printed 258–259): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)
- text rule "running head Index of Poems Cited" matched no text on PDF 277–278 (printed 264–265): nothing was hidden by this rule; check its pattern against the page (spacing, split runs)

### 18. Decisions Not Applied (32)

Rejected by validation or by the executor; nothing was half-applied.

| What | Why | Count |
|---|---|---:|
| artifact running head Notes | element is not a single marked-content run | 28 |
| move_section | the audit finds no section read out of place in these pages or where it lands | 3 |
| page_figures | not a page listed in page_figures | 1 |

Each one:

- {"op": "artifact running head Notes (5344, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5342, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5340, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5338, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5336, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5334, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5332, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5330, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5328, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5326, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5324, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5322, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5320, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5318, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5316, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5314, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5312, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5310, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5308, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5306, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5304, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5302, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5300, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5298, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5296, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5294, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5292, 0)", "why": "element is not a single marked-content run"}
- {"op": "artifact running head Notes (5290, 0)", "why": "element is not a single marked-content run"}
- {"where": "page_figures", "item": {"page": 5, "alt": "Copyright page. © 2017 University of Hawai‘i Press, all rights reserved, printed in the United States of America. Library of Congress Cataloging-in-Publication Data for Teika: the life and works of a medieval Japanese poet by Paul S. Atkins, Honolulu: University of Hawai‘i Press, 2017; includes bibliographical references and index; hardcover ISBN 9780824858506; LCCN 2016032550; subjects: Fujiwara, Sadaie, 1162–1241, and Poets, Japanese, 1185–1600, Biography. The Open Access edition is licensed under Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0): digital editions may be freely downloaded and shared for non-commercial purposes with credit to the author; commercial uses and derivative works require permission from the publisher (https://creativecommons.org/licenses/by-nc-nd/4.0/). The license does not apply to separately copyrighted material. OA PDF ISBN 9798880702541; OA EPUB ISBN 9798880702558. The Open Access edition was funded by the National Endowment for the Humanities Fellowships Open Book Program. University of Hawai‘i Press books are printed on acid-free paper and meet the guidelines for permanence and durability of the Council on Library Resources."}, "why": "not a page listed in page_figures"}
- {"where": "move_section", "item": {"pages": [94, 94], "before_page": 95, "why": "Table 1 sits in its own Story after the main story (pp14-269) in the reading order; return it to printed page 81"}, "why": "the audit finds no section read out of place in these pages or where it lands"}
- {"where": "move_section", "item": {"pages": [95, 95], "before_page": 96, "why": "Table 2 sits in its own Story at the end of the reading order; return it to its page"}, "why": "the audit finds no section read out of place in these pages or where it lands"}
- {"where": "move_section", "item": {"pages": [96, 96], "before_page": 97, "why": "Table 3 sits in its own Story at the end of the reading order; return it to its page"}, "why": "the audit finds no section read out of place in these pages or where it lands"}

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| document: DisplayDocTitle | 2 |
| leftover text: untagged text on a page with no tags, tagged as paragraphs | 51 |
| leftover text: running heads and folios made decoration | 3 |
| artifact: "folio vii" | 1 |
| artifact: "folio 1" | 1 |
| artifact: "folio 88" | 1 |
| artifact: "folio 215" | 1 |
| artifact: "page number in Notes heads" | 28 |
| artifact: "folio 257" | 1 |
| document: title | 1 |
| document: /Lang | 1 |
| document: empty AcroForm removed | 1 |
| heading: RoleMap level | 5 |
| heading: merged into next | 7 |
| heading: merged into prev | 1 |
| heading: standard tag H1 → H3 (retyped) | 58 |
| retype → H1 | 1 |
| retype → H4 | 3 |
| table: header cells marked (work order) | 8 |
| table: caption made from the title rows | 3 |
| table: note row → paragraph after the table | 1 |
| figure: alt text | 1 |
| list: built | 2 |
| contents: TOC entries | 11 |
| contents: TOC built | 1 |
| notes: Note with /ID | 411 |
| links: /Contents set | 1648 |
| links: new Link element created | 31 |
| links: wraps its text | 19 |
| links: placed after shared text | 5 |
| links: note reference wrapped | 7 |
| links: joined existing Link | 1617 |
| heading: ActualText | 1 |
| contents: entry wrapped in Reference | 10 |
| order: empty container removed | 5 |
| figure: whole page wrapped as one Figure | 1 |
| figure: alt text from the work order (page figure) | 1 |
| structure: empty tag removed (proven empty) | 1 |
| artifact: untagged path with no content (rule, border, line) | 47 |
| split words: word joined inside a line (spoken text) | 1653 |
| hyphens: word joined across a line end (spoken text) | 1288 |
| spoken text: placed on the corrected words | 12 |
| back matter: bibliography entry tagged BibEntry | 225 |
| back matter: index wrapped in Index | 2 |
| tag tree index: entries repaired | 1 |
| tab order: /Tabs /S set on pages with annotations | 194 |

Line-end hyphens (checklist 3.3): 1,288 of 1,427 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 139 are left as printed (44 keep their hyphen; 29 can't be told by the word list or the book; 8 sit at a page or column break, or have something between the halves; 6 have a half cut short by a space inside the word; 52 were refused by a check).

Words split inside a line: 1,653 of 1,668 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole (621 are hyphenated compounds such as "thirty- one", read with the hyphen); 15 are left as printed (3 are covered by a line-end pair or a heading's spoken text; 8 have their pieces under different tags or apart in the content; 4 were refused by a check). 2,608 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `teika_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. A Fail is recorded with its note and does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `teika_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
