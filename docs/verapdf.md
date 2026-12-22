---
title: Verification with veraPDF
parent: How it works
nav_order: 6
---

# Verification with veraPDF

This page explains how the pipeline checks a PDF against WCAG: which veraPDF rules count, who fixes each kind of failure, the checks veraPDF can't make, and where PAC 2026 comes in.

The goal is WCAG 2.2 AA. [veraPDF](https://verapdf.org/) checks the original (in `audit.py`) and the result (in `verify.py`) with its **WCAG 2.2 machine** profile, pinned in `pipeline/verapdf/WCAG-2-2-Machine.xml` (from veraPDF-validation-profiles branch `rel/1.30`). That profile holds every machine-checkable PDF/UA-1 rule and a few WCAG-only ones (contrast, small text, link descriptions, redundant tags). veraPDF's CLI has no flavour for it, so it is passed with `-p`.

Not every PDF/UA rule matters for WCAG. `pipeline/verapdf/rules.json` sorts every rule in the profile:

- **wcag**: a failure fails a success criterion (listed per rule). Counted in review.md.
- **ua_only**: a PDF/UA requirement with no success criterion behind it (XMP metadata and dc:title, Note IDs, font program embedding, widths and encodings, optional content, embedded files, XFA, print-production annotations). Listed apart and not counted.

A rule veraPDF reports that is not in `rules.json` counts as WCAG and is named as unclassified in review.md, so someone adds it. After updating the profile, re-check that every rule is listed.

## Who fixes each rule

`vera.py` keeps one entry per failed rule, not one per failure (a scanned PDF can fail 70,000 checks): the rule, what it checks, how many checks failed, its pages, five examples with their object and PDF page, and who can fix it:

| Who fixes | Rules | How it is used |
|---|---|---|
| the pipeline | flags, `DisplayDocTitle`, links tied and described, tab order, note IDs, the OCR layer's undefined glyphs, role-map loops (7.1-6), standard tags remapped (7.1-7), malformed `/Lang` spelling (7.2-29) | not sent to the AI: the executor fixes these whatever the work order says, and review.md says how many it changed |
| the AI | figure alt text, heading levels, natural language, untagged content, role mapping (including styles with no mapping), document title, table headers (7.5-x), broken table, list and contents structure | sent to the AI in the digest (`pdfua_check`) as rule, count, example objects, the work-order `key` that fixes it and `objs` (up to 20 tags it failed on) |
| a person | fonts, Formula alt, Figure bounding boxes, media alt text, the PDF/UA claim | not sent; listed in `review.md` as known gaps |

Which rules belong to whom, and which work-order key fixes each AI rule, is set in `pipeline/vera.py` (`EXECUTOR`, `KEY`, `PERSON`). The AI must address every rule it is sent with its key, or defer it naming the rule (the work-order prompt's step 9, since v8).

**Targeting from the original's results.** The audit uses veraPDF's findings to make the flagged tags reachable: a Figure with no alt and no image of its own (a vector logo or drawing) gets a crop of its whole page (`image_is_whole_page`), so the AI can see it; a table whose cells veraPDF flags is marked with `pdfua_rules` (and kept even past the 100-table cap).

## Executor fixes

**Executor fixes for veraPDF rules** run on every PDF (after the work order, before the index rebuild) and change no page's look or text. Each records what it changed under `rule_fixes` in the apply log, shown in review.md's "Who fixes" column:

| Rule | Fix |
|---|---|
| 7.1-6 | A RoleMap chain that loops is cut where it closes (that style → P) and listed for a reviewer |
| 7.1-7 | A standard tag remapped in the RoleMap (for example `Caption → P`): its elements are retyped to what the RoleMap made them, and the entry removed |
| 7.2-29 | `/Lang` spelling tidied (`en_US` → `en-US`, case, spaces; `lib/langtag.py`); an empty `/Lang` on a tag removed; a language name written as a tag replaced by its code (see below the table); three-letter codes shortened where a two-letter one exists (`jpn-Latn` → `ja-Latn`); anything else listed |
| 7.5-1/2 | A header cell (TH) with no direction gets one where the table makes it plain: a row of only TH → Column, a row whose only TH is its first cell → Row; others are listed |
| 7.20-2 | A graphic reused in several places that holds nothing tagged loses its unused claim on the tag-tree index (see [Tag-tree index cleanup](work-order.md#tag-tree-index-cleanup) for every condition). This one runs just after the index cleanup |

**A pass on 7.20-2 doesn't prove that no text is tagged twice.** The rule fails a form XObject that is drawn more than once and claims a place in the index (`/StructParents`), whatever it holds. Text inside a reused form that two tags name passes the rule when the form makes no such claim. `verify.py` finds that text itself and reports it on the "Tag tree consistent" row as "named by two tags", with every page that draws it.

**A language name written as a tag** (`Hawaiian`, `Chinese`) is replaced by its code (`haw`, `zh`) and listed in review.md's "Language Tags" section. It is left as written, and listed for a reviewer, when its words look like another language: `Hungarian` on a Hawaiian name, `Japanese` on Latin script, `Hawaii` on mostly English words. A Polynesian language's name, such as `Tongan` or `Māori`, is never ruled out for Hawaiian-shaped words.

The work order's `tables` key (`op_tables`) marks the header rows and columns the AI names in a real table as TH with their Scope; spans that cross the header edge are rejected for a reviewer. `rolemap` may add a mapping for a style the source never mapped (7.1-5).

## Before and after

veraPDF runs once per step, in the background while the step's own checks run. The audit's run is the "before" (`verapdf.json`, plus its `pdfua_check` view in the digest). It is printed with the audit, so a file that already passes (or fails thousands of checks) shows up before anything is spent. Verify's run is the "after".

review.md gets two rows (no WCAG failures after; no rule newly failing or failing more often) and a "veraPDF" section with each failed rule's before and after counts, who fixes it, its status (newly failing, failing more often, still failing, fixed) and pages. `record.json` keeps both summaries under `verapdf`; `summary.md` shows each PDF's failing rules before → after.

## WCAG checks veraPDF does not make

These checks are in `verify.py` (`wcag` in `record.json`), each a row in review.md and listed under "WCAG checks veraPDF does not make". They find things to look at, not proven failures:

| SC | Check |
|---|---|
| 1.1.1 | Alt text that looks like a file name, has no letters or digits, or is the same on 3+ figures |
| 1.3.1 | A table with content and no header cell (TH) |
| 1.3.2 | Pages where the tagged text, in tag-tree order, jumps back up the same column 2+ times (notes, figures and captions skipped). Going from the foot of one column to the top of the next is no jump |
| 1.3.2 | Pages printed in columns whose text is read across the columns: text of one column comes after text of the column to its right (tables, and text printed sideways or in vertical lines, are left out) |
| 1.3.2 | Sections (and Divs) read away from their printed place among their sibling sections (see [Sections read out of place](#sections-read-out-of-place)) |
| 2.4.2 | A title that looks like a file name or placeholder |
| 2.4.4 | Link text like "click here" or "more" |
| 2.4.6 | Headings with no text, over 200 characters, or the same twice in a row |

The executor sets `/Tabs /S` on every page with annotations (WCAG 2.4.3), so tab order follows the tag tree.

### Sections read out of place

The 1.3.2 section check flags sections outside the longest run of sibling sections that reads in page order, by pages covered. A Div around a figure or note is skipped. A tag tree with no sections has nothing to compare. The rule is in `lib/readorder.py`, shared with the review page.

The same check runs on the original, and each flag is marked:
- **new:** this run caused it
- **moved again:** out of place in the original too, but now read somewhere else (its section, or its nearest earlier sibling that still holds content, changed)
- **already in the original**

The row is CHECK for new and moved-again ones.

Small sections (one or two pages) read more than 5 pages after their page, after a longer sibling that covers them, are listed below it without failing it. In one earlier sample, 57 figure sections were read after their part.

When an audit is reused and has no `verapdf.json` yet, `run_api.sh` runs veraPDF on the file the audit was made from (the intake result, if intake ran), and `decide.py` builds `pdfua_check` from it.

## PAC 2026

**PAC 2026** ([pac.pdf-accessibility.org](https://pac.pdf-accessibility.org/en), Windows, no command line) is part of the accessibility evaluation, the final check by a person ([The accessibility evaluation](evaluation.md)). A WCAG rule newly failing after the run is a finding, not a safety check: it is often one that only became checkable after tagging.

review.md ends with what to run and the criteria no automated check covers (alt-text accuracy, meaningful order, color, contrast over images, images of text, descriptive headings, language of parts). A PAC failure not listed in review.md is a gap in the automated checks: open an issue.
