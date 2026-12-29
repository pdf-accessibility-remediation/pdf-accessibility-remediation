---
title: Verification with veraPDF
parent: How it works
nav_order: 6
---

# Verification with veraPDF

This page explains how the pipeline checks a PDF against WCAG: which veraPDF rules count, who fixes each kind of failure, the checks veraPDF can't make, and where PAC 2026 comes in.

The goal is WCAG 2.1 AA. [veraPDF](https://verapdf.org/) checks the original (in `audit.py`) and the result (in `verify.py`) with its **WCAG 2.2 machine** profile, pinned in `pipeline/verapdf/WCAG-2-2-Machine.xml` (from veraPDF-validation-profiles branch `rel/1.30`). It holds 107 rules, of which 96 run (see [Rules that can't run](#rules-that-cant-run)). veraPDF's CLI has no flavour for the WCAG 2.2 machine profile, so the profile file is passed with `-p`.

Not every PDF/UA rule matters for WCAG. `pipeline/verapdf/rules.json` sorts every rule in the profile:

- **wcag**: a failure fails a success criterion (listed per rule). Counted in review.md.
- **ua_only**: a PDF/UA requirement with no success criterion behind it (XMP metadata and dc:title, Note IDs, font program embedding, widths and encodings, optional content, embedded files, XFA, print-production annotations). Listed apart and not counted.

A rule veraPDF reports that is not in `rules.json` counts as WCAG and is named as unclassified in review.md, so someone adds it. After updating the profile, re-check that every rule is listed.

## Rules that can't run

A rule names the kind of object it checks. veraPDF makes no check for a name it doesn't know, and still counts the rule as passed. The published WCAG 2.2 machine profile has 39 rules that name such objects:

- **28 rules** about tables, lists, contents and headings built from the wrong tags (7.2-3 to 14, 16 to 20, 26 to 28 and 36 to 40, and 7.4.4-1 to 3). In the pinned file they have the object names and tests of veraPDF's own PDF/UA-1 profile, so they run. Until 2026-12-24 they didn't.
- **11 rules** have no counterpart that veraPDF 1.30 can check: 1.3.1-1, 1.3.1-2, 1.4.3-1 (contrast), 1.4.4-1 (small text), 1.4.10-1, 2.4.9-1, 4.1.2-16 to 19 and 4.1.2-29. A pass says nothing about them. Contrast has its own check (see [Text contrast](#text-contrast)).

Every result lists the rules that didn't run (`rules_not_run`), and the reports say how many there are beside the veraPDF result: 11, or 39 in a report made with the earlier rules. The rule numbers are under "Rules Not Checked" there. A batch says it once, under its table (summary.md, summary.html and the app's batch page). When the numbers differ from book to book, each book's own row says its number too ("39 rules not checked"). `lib/verarules.py` holds both lists. `tests/test_vera_rules.py` fails when a pinned rule names an object the installed veraPDF doesn't know and isn't on the list of 11, so run it after updating the profile or veraPDF.

## Who fixes each rule

`vera.py` keeps one entry per failed rule, not one per failure (a scanned PDF can fail 70,000 checks): the rule, what it checks, how many checks failed, the pages of the first 500 of them, five examples with their object and PDF page, and who can fix it:

| Who fixes | Rules | How it is used |
|---|---|---|
| the pipeline | flags, `DisplayDocTitle`, links tied and described, tab order, note IDs, the OCR layer's undefined glyphs, role-map loops (7.1-6), standard tags remapped (7.1-7), malformed `/Lang` spelling (7.2-29), paragraphs and other tags directly in a list (7.2-19) | not sent to the AI: the executor fixes these whatever the work order says, and review.md says how many it changed. A list that isn't clear (7.2-19) is left for a person |
| the AI | figure alt text, heading levels, natural language, untagged content, role mapping (including styles with no mapping), document title, table headers (7.5-x), tables whose cells overlap or whose rows don't match (7.2-15, 7.2-41 to 43) | sent to the AI in the digest (`pdfua_check`) as rule, count, example objects, the work-order `key` that fixes it and `objs` (up to 20 tags it failed on) |
| a person | fonts, Formula alt, Figure bounding boxes, media alt text, the PDF/UA claim, and the 28 rules about tables, lists, contents and headings built from the wrong tags, except 7.2-19 | not sent; listed in `review.md` as known gaps |

Which rules belong to whom, and which work-order key fixes each AI rule, is set in `pipeline/vera.py` (`EXECUTOR`, `KEY`, `PERSON`). The AI must address every rule it is sent with its key, or defer it naming the rule (the work-order prompt's step 9, since v8).

The 28 rules are left out of the digest entirely, its totals included, so the AI is sent the same request as before they ran. The one repair its work order has for them, `flatten`, takes a table or list apart, which loses a structure that is mostly right.

**Targeting from the original's results.** The audit uses veraPDF's findings to make the flagged tags reachable: a Figure with no alt and no image of its own (a vector logo or drawing) gets a crop of its whole page (`image_is_whole_page`), so the AI can see it; a table whose cells veraPDF flags is marked with `pdfua_rules` (and kept even past the 100-table cap).

## Executor fixes

**Executor fixes for veraPDF rules** run on every PDF (after the work order, before the index rebuild) and change no page's look or text. Each records what it changed under `rule_fixes` in the apply log, shown in review.md's "Who fixes" column:

| Rule | Fix |
|---|---|
| 7.1-6 | A RoleMap chain that loops is cut where it closes (that style → P) and listed for a reviewer |
| 7.1-7 | A standard tag remapped in the RoleMap (for example `Caption → P`): its elements are retyped to what the RoleMap made them, and the entry removed. A style that led there through such a tag is mapped to what it was in the end. That holds for the file's own tags and styles. A decision about a heading or a retyped tag in the work order is final. This comes before the heading levels are checked and the bookmarks are built. A table's first or last child stays a Caption, because a table has no place for a paragraph (7.2-3) |
| 7.2-29 | `/Lang` spelling tidied (`en_US` → `en-US`, case, spaces; `lib/langtag.py`); an empty `/Lang` on a tag removed; a language name written as a tag replaced by its code (see below the table); three-letter codes shortened where a two-letter one exists (`jpn-Latn` → `ja-Latn`); anything else listed |
| 7.5-1/2 | A header cell (TH) with no direction gets one where the table makes it plain: a row of only TH → Column, a row whose only TH is its first cell → Row; others are listed |
| 7.20-2 | A graphic reused in several places that holds nothing tagged loses its unused claim on the tag-tree index (see [Tag-tree index cleanup](work-order.md#tag-tree-index-cleanup) for every condition). This one runs just after the index cleanup |

**A table that a retype would break (7.2-3)** is kept right by the executor: a caption the AI makes a heading leaves its table (see [Tags that leave a table](work-order.md#tags-that-leave-a-table)). Only what the pipeline itself changed is moved. A tag that was already wrong in the original stays where it is, and is listed for a reviewer.

**A list whose items become contents entries (7.2-17 to 7.2-20, 7.2-26 to 7.2-28)** is kept right the same way: the contents list takes the list's place, whole or between its parts (see [Contents entries that stand in a list](work-order.md#contents-entries-that-stand-in-a-list)).

**A list that holds a paragraph or another tag directly (7.2-19)** is put right near the end of the run, after every step that changes lists: each such tag gets a list item (LI) and its body (LBody), in the same place and order, and a label and the text right after it share one item (`lib/listkids.py`). Items, inner lists, a caption at the top and a group that holds items stay as they are. A list is left whole, for a person, when a part of it isn't clear: a label without text after it, text after a labelled text that may go on with it, a table row or contents entry, or a tag that stands in two places. veraPDF still names such a list, and `lists_left` in the log gives its page. No text or reading order changes. It is logged as a fixed rule and under "What was changed".

**A pass on 7.20-2 doesn't prove that no text is tagged twice.** The rule fails a form XObject that is drawn more than once and claims a place in the index (`/StructParents`), whatever it holds. Text inside a reused form that two tags name passes the rule when the form makes no such claim. `verify.py` finds that text itself and reports it on the "Tag tree consistent" row as "named by two tags", with every page that draws it.

**A language name written as a tag** (`Hawaiian`, `Chinese`) is replaced by its code (`haw`, `zh`) and listed in review.md's "Language Tags" section. It is left as written, and listed for a reviewer, when its words look like another language: `Hungarian` on a Hawaiian name, `Japanese` on Latin script, `Hawaii` on mostly English words. A Polynesian language's name, such as `Tongan` or `Māori`, is never ruled out for Hawaiian-shaped words.

The work order's `tables` key (`op_tables`) marks the header rows and columns the AI names in a real table as TH with their Scope; spans that cross the header edge are rejected for a reviewer. `rolemap` may add a mapping for a style the source never mapped (7.1-5).

## Before and after

veraPDF runs once per step, in the background while the step's own checks run. The audit's run is the "before" (`verapdf.json`, plus its `pdfua_check` view in the digest). It is printed with the audit, so a file that already passes (or fails thousands of checks) shows up before anything is spent. Verify's run is the "after".

review.md gets two rows (no WCAG failures after; no rule newly failing or failing more often) and a "veraPDF" section with each failed rule's before and after counts, who fixes it, its status (newly failing, failing more often, still failing, fixed) and pages. `record.json` keeps both summaries under `verapdf`; `summary.md` shows each PDF's failing rules before → after.

Each failing rule is one item under "Deferred", with the number of places where it fails, their pages, and how many of those places the pipeline found: "(7 places, already in the original)", "(9 places, 4 already in the original)" or "(22 places, made by the pipeline)". A rule that looks at the whole PDF or at a font says "checks" instead. Such a fault counts once in the totals, and the veraPDF card on the report page says so when there is one. For a book that intake tagged, the tags of before are the pipeline's own, so it reads "already there before the AI's decisions", and for an edited PDF "already in the edited PDF". Eleven rules (7.2-2, 7.2-21 to 7.2-25 and 7.2-30 to 7.2-34) fail only when the PDF names no main language. They read "(41 places, the PDF names no main language)" and say to set it under "Document" in "Review again". The comparison is by number, and a page that fails now and passed before is named too: "(7 places, already in the original, but not on PDF 9)". The pages are those of each rule's first 500 faults (20 in results made before 2026-12-24). No page is named as new when a rule failed more often than that. A book with numbered and unnumbered headings fails two rules (7.4.4-2 and 7.4.4-3) for one fault. "Deferred" lists it once, with the pages of the unnumbered headings; the "veraPDF" section keeps both.

**Two results are compared only when they were made with the same rules.** Each result keeps the profile's hash (`profile_sha256`). When a saved "before" has another hash than today's profile, veraPDF runs again on the same input, and the new result is saved, so this happens once per book:

- `run_api.sh` does it when it reuses an audit (`vera.py --renew`).
- "Review again" does it before the report is written (`review/sessions.py`).

When the input can't be checked again, for example because the file is gone, the report says so and compares nothing. The rules failing now are still listed, without "newly failing".

## WCAG checks veraPDF does not make

These checks are in `verify.py` (`verify.wcag` in `record.json`), each a row in review.md and listed under "WCAG checks veraPDF does not make". Contrast is in `verify.contrast` and has its own section, "Text Contrast". They find things to look at, not proven failures:

| SC | Check |
|---|---|
| 1.1.1 | Alt text that looks like a file name, has no letters or digits, or is the same on 3+ figures |
| 1.3.1 | A table with content and no header cell (TH) |
| 1.3.2 | Pages where the tagged text, in tag-tree order, jumps back up the same column 2+ times (notes, figures and captions skipped). Going from the foot of one column to the top of the next is no jump |
| 1.3.2 | Pages printed in columns whose text is read across the columns: text of one column comes after text of the column to its right (tables, and text printed sideways or in vertical lines, are left out) |
| 1.3.2 | Sections (and Divs) read away from their printed place among their sibling sections (see [Sections read out of place](#sections-read-out-of-place)) |
| 1.4.3 | Text below the contrast limit (see [Text contrast](#text-contrast)) |
| 2.4.2 | A title that looks like a file name or placeholder |
| 2.4.4 | Link text like "click here" or "more" |
| 2.4.6 | Headings with no text, over 200 characters, or the same twice in a row |

The executor sets `/Tabs /S` on every page with annotations (WCAG 2.4.3), so tab order follows the tag tree.

### Sections read out of place

The 1.3.2 section check flags sections outside the longest run of sibling sections that reads in page order, by pages covered. A Div around a figure or note is skipped. A tag tree with no sections has nothing to compare. The rule is in `lib/readorder.py`, shared with the review page.

It also flags a section read after another one that skips its pages (#227): the pages before and after it are in one section, read first, and the section printed between them comes later. In one reference book the index was read before the notes printed in front of it, and nothing had flagged that. The section must have at least 3 pages, and the one read first must hold at least 3 more pages after the ones it skips, so a picture page or a table set between two pages of a chapter is not flagged. The row says "read after PDF 323, not between PDF 252 and PDF 283 where it is printed".

The same check runs on the original, and each flag is marked:
- **new:** this run caused it
- **moved again:** out of place in the original too, but now read somewhere else (its section, or its nearest earlier sibling that still holds content, changed)
- **already in the original**

The row is CHECK for new and moved-again ones.

Small sections (one or two pages) read more than 5 pages after their page, after a longer sibling that covers them, are listed below it without failing it. In one earlier sample, 57 figure sections were read after their part.

When an audit is reused and has no `verapdf.json` yet, `run_api.sh` runs veraPDF on the file the audit was made from (the intake result, if intake ran), and `decide.py` builds `pdfua_check` from it.

### Text contrast

WCAG 2.1 AA (1.4.3) requires at least 4.5 to 1 between text and its background, or 3 to 1 for large text (18 pt, or 14 pt in bold). The check runs on every finished PDF, beside veraPDF, in its own process. It uses PDFium and numpy, and sends nothing. `lib/contrast_measure.py` measures; `lib/contrast.py` groups the results and holds the words the report shows.

**Drawn text.** Each page is rendered twice, as it is and with its text switched off (in memory only). What changes is the ink of the letters, and what stays is the background beside them: a tint, a picture, a gradient or a see-through layer. Each letter is compared with every part of its own background. The tags are not used, so a wrong tag cannot hide text.

**Scanned text.** Only colored words are measured, on the page image, at the positions of the OCR text. OCR gives no true size, weight or color, so these limits keep noise out of the list:

- The ink must be clearly colored, and the paper light and nearly neutral (its color channels at most 40 apart). A map or chart label on a colored panel is not measured.
- A word needs 3 letters, or 2 characters in Chinese, Japanese or Korean.
- A word is listed as below the limit only when it is more than 0.2 under it. Closer words are listed as unclear.

**The result** is one of these:

| Row in "Automated Checks" | When |
|---|---|
| OK | Nothing was found, and at least 90% of the pages with content were measured. Pages not measured are named with the reason |
| CHECK | Text below the limit was found, or the contrast is unclear (the background varies too much, or a scanned word is close to the limit), or a page could not be read by the check. "Most of this book was not measured" is added under 90% |
| CHECK, "not checked: …" | The check did not finish, or was turned off |
| Not Checked | Most of the book is scanned or pictures, there is no text to measure, or the version was made before this check. It is not green, and it does not count under "Needs a person" |

A page counts as measured when it has at least as many visible letters as hidden ones, and at least 50 of them when pictures cover half of the page or more. Hidden letters are invisible OCR text, and text covered by something else, such as OCR text under the page picture. One printed line on a scanned page is therefore not enough. Measured pages that are mostly pictures are named, because only their printed text was measured.

**What the report shows.** The "Text Contrast" section lists each text style once, with its colors, lowest ratio, required ratio, an example and all its pages. "Deferred" has one item at most, which links to the section. In "Pages", only pages with unclear contrast and pages the check could not read are marked. Two things are counted but not listed: marks such as "|" between links, and stray letters. A stray is one or two letters that differ from the rest of their word, with no space between them. A mark beside them, such as a bracket, counts as part of their word only when their contrast is unclear: a pale "of" before a dark comma is listed. Digits, such as note numbers, and Chinese, Japanese and Korean characters are never strays, and strays on more than two pages are listed like other text. "Not Measured" also gives the number of covered letters. The evaluation page shows the result beside "Contrast (1.4.3)", and the person still decides.

**Not covered.** An OK row is not proof that every word has enough contrast. These are not measured:

- text inside pictures
- text in form fields
- black and gray scanned text, and scanned text on gray or colored panels
- scanned words that are missing from the OCR text

The scan rules were set on a sample of 65 scanned books. It cannot show everything the check misses: a look at 48 of its pages found colored headings missing from the OCR text in 2 books. It also held no colored headings in Chinese, Japanese or Korean, so the 2-character limit is tested only on made-up pages.

**Nothing is recolored,** and the result never affects "Ready to Ship?". The colors belong to the published book. In a trial on a copy of one book, recoloring changed 285 of 329 pages and still left 993 of 3,414 letters below the limit.

**Settings:** `CONTRAST_TIMEOUT` (whole seconds) limits the check, and `CONTRAST=off` skips it. The default limit is 900 seconds, or 2 seconds per page in a book of over 450 pages. It also applies when the setting is not a whole number above 0, such as `15m`. Verification finishes in both cases, and the row says why there is no result.

## PAC 2026

**PAC 2026** ([pac.pdf-accessibility.org](https://pac.pdf-accessibility.org/en), Windows, no command line) is part of the accessibility evaluation, the final check by a person ([The accessibility evaluation](evaluation.md)). A WCAG rule newly failing after the run is a finding, not a safety check: it is often one that only became checkable after tagging.

review.md ends with what to run and the criteria no automated check covers (alt-text accuracy, meaningful order, color alone, contrast where the automated check could not measure it, images of text, descriptive headings, language of parts). A PAC failure not listed in review.md is a gap in the automated checks: open an issue.
