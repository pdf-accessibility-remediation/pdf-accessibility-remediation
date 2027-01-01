---
title: Testing
parent: For developers
nav_order: 1
---

# Testing

This page explains the project's tests: what each kind checks, how to run it, when to update the regression baseline, and what CI runs. It ends with the rules for writing these docs. It is for developers.

There are five kinds of tests. None of them makes an AI request, and none costs anything.

| Test | What it checks | Run it (from `pipeline/`) | Time |
|---|---|---|---|
| **Unit tests** | That each small rule in `lib/` does its job, using made-up inputs; plus a few small synthetic PDFs through the real pdfplumber, `audit.py`, `apply.py` and `verify.py` | `bash tools/repotests.sh <test files>` ([more](#run-some-test-files-or-several-at-a-time)) | seconds to a few minutes per file; the whole suite takes over an hour in one process |
| **Regression test** | That whole books still come out the same, using saved AI replies | `python3 tools/regression.py --jobs 3` | about 10 minutes for all twelve books (21 one at a time; `--books northkorea` about 2, ko-essay, ja-tategaki and ko-hanja-scan about 5 seconds each) |
| **Reorder case** | That `move_section` works on a real book's tag tree, from a hand-written reply (one move, or `--moves 2`: two, made in turn) | `python3 tools/reorder_case.py [--moves 2]` | about 3 minutes each |
| **Hand-edit case** | That a real book's result, edited by hand (one figure's image replaced, or with `--case reorder` / `--case table` a section moved or a table header changed) and brought back for review, is applied again safely: the change is found, nothing else changes | `python3 tools/handedit_case.py` | a few minutes |
| **Intake cases** | That intake sorts pages and tag trees correctly, using small synthetic PDFs | `python3 tools/intake_cases.py <out_dir>` | under a minute |

Install the test tools once, in the same virtual environment: `pip install -r requirements-dev.txt` (it includes `requirements.txt` and adds pytest, pytest-xdist and ruff).

## Unit tests

The tests in `pipeline/tests/` call one function at a time with hand-made inputs. The list below names the main ones; every test file opens with a docstring that says what it covers.

- `test_gaptext.py`: where word breaks go in text that has no space characters. This covers a wide gap, letter-spaced type, a gap filled by another glyph, accents drawn as marks of their own, line ends with and without a hyphen, and vertical text.
- `test_listrule.py`: real list markers (`•`, `1.`, `(a)`, `iv)`), and the false one-item list made from a paragraph's first word.
- `test_one_item_lists.py`: the one-item list rule on lists that hold tags of their own (links, lists, tables, figures), through `audit.py` and `apply.py`: the tags it leaves, each reason to leave a list alone, the language that moves to the pieces, and that the audit hides exactly the lists the executor handles.
- `test_dropcaps.py` (#227): a paragraph's large first letter in a tag of its own, through `apply.py`, `verify.py` and `report.py`: the letters that move, the look-alikes and the tags that keep one where it is, the tag tree and its index after the move, the unchanged page, and the row that lists the pages.
- `test_docs_rules.py` (#202): the rules below that a script can check: the pipeline diagram the same in the README and Overview, every page with a parent and listed on its group or parent page, no checklist step numbers, and every link between docs pages landing on a page and a heading.
- `test_report_locations.py`: every row of To-Do, Deferred and the Overview that asks a person for something says on which page, or names a place that can be found. The few rows about the whole book are listed in the test, each with its reason.
- `test_pipesrc_loads.py`: every test that takes single functions out of a file with `pipesrc.load()` also takes the names that they read.
- `test_code_size.py`: no file and no function of the pipeline is longer than its limit, apart from the older ones it names (see [Size limits](#size-limits)).
- `test_langtag.py`: language tags that are tidied (`en_US` → `en-US`), and values that are not tags (`english`).
- `test_workorder_check.py`: one test for each reason the work-order checks drop an item:
  - unknown keys and objects; tag types that are not allowed; bad regexes and page ranges; table header counts and, with the audit's table layout, a table reading that doesn't fit its cells; alt text for an image that was not sent; language tags
  - section moves, one or a list. Dropped, each alone: one where the audit finds nothing out of place in its pages or where it lands (kept when it lands before the flagged one of a swapped pair), a fourth, an overlapping one, and one landing inside another. The full reading order is used when given.
  - the [OCR word](ocr-words.md) readings, including the one-third limit, the quarter cost of OCR junk characters, and added punctuation, from the AI and from "Finish review"
- `test_trim_english.py` (#227, an English "the" or "and" at the edge of a word form): cut only in the listed languages, across
  runs, joined with an equal word form, and the saved answer still found under the longer one, on made-up words.
- `test_pidgin_left.py` (#227, words the AI describes as Pidgin but leaves untagged): which words are offered and which are
  clear, the optional fold on the review page (order, counts, buttons, "Undo", its own JavaScript), what "Finish review"
  writes for each choice, the approvals the server refuses, nothing changed without an approval, "Review again" with the same
  places, and a small made-up book from the review to its tags and report.
- `test_split_words.py` (#177, words split inside a line):
  - a word drawn across text objects, several marked spaces in one
    word, a marked space inside one text object, a marked space at a word start (not joined), a word across two runs, a word
    inside a form XObject, a word the language step tagged whole (its language kept), the step turned off, and a heading's
    spoken text taking the word first
  - hyphenated compounds ("thirty- one" across text objects, "boom- and- bust", "200-
    mile"), a separator hyphen (not joined), the count of marked spaces by pattern (a marked space after a line-end hyphen
    left to the line-end step)
  - verify failing a compound whose spoken text drops the hyphen, and a word at a line end
    not glued to the next line's first word (under two tags, and under one), and a space at the run's edge kept in the
    spoken text.

  `test_report_split_line.py`: review.md's line (compounds, reasons grouped, the other marked spaces, singular counts, words
  with a space of each kind, the step turned off).
- `test_split_word_edges.py`: what each joined word covers in the finished PDF when the next word stands apart without a space
  character, a web address whose link leads somewhere else, and what a link says of a line set tight.
- `test_textmodes.py`: the hidden text of a page (`lib/textmodes.py`), also in a form that takes over the page's text mode.
- `test_linkentry.py`: the entry that names a link whose sentence only points to the address (`lib/linkentry.py`), and each
  shape that proves none and stays with a person.
- `test_compare_tags.py` (#227): the comparison of two results on tiny made-up PDFs: what must differ (a text in the wrong note, a moved text or picture, each value of a tag, spoken text and language in the page's content, the document's language and title, links with and without a tag, bookmarks), what must not, and the `--expect` file
- `test_adopt_orphans.py` (#227): text that no tag owns, on made-up pages: what is read after the text it follows (a footnote after its number), and what stays last on its page because the place isn't clear (columns, a sidebar, a caption whose picture is drawn before it, first or last on the page or in a form, a picture beside it, a tagged mark that draws nothing, text in a form); a footnote's text stays at its number wherever a picture is
- `test_backmatter.py` (#209, bibliography entries and the index): `lib/backmatter.py`'s rules (old-style digits, the
  headings, style runs, a stray index-styled line never joined to the index, chapter-end Works Cited in the front
  pages, the refusals, running heads); then `apply.py` and `verify.py` on made-up PDFs: `P > BibEntry` and
  `LBody > BibEntry`, one `Index` over page containers, an index inside one section, one starting in a section with body
  text (an `Index` in two places), one sharing a list with other text (refused whole), a publisher's own `Index` left as
  it is, entries lined up with the printed ones (hanging indents, split and joined paragraphs, columns, first-line indents
  refused, contributors' notes, a short "Works Cited"), letter headings, the negative controls (a contents line, prose
  under "References", a dictionary), the switch, publisher styles, a running head, a line-end pair and a language tag
  inside an entry kept (their records naming `BibEntry`), and verify catching a `BibEntry` out of place. #220: an
  auto-tagged index asks once per parent whether a kid holds an `Index` tag; check mode reads every kept answer again
  (its count line names how many), on a flat tree, on a tree whose second parent holds an `Index`, and, with check mode
  off, under a parent stored as a direct object. #227: where a long bibliography ends (three paragraphs in a row that don't
  read as entries inside a list that goes on; the next chapter, part, appendix or glossary, also one with references of its
  own; such a title with a closing period, "CHAPTER III."; three paragraphs of prose), introductory prose and a list of names
  left as paragraphs, a page whose lower part is in two columns, an author's name printed over two or more lines joined with its
  works, and a marked note under a column kept as one paragraph while entries led by the same mark, a work listed by its title
  and an indented line with no mark stay entries; a note of prose set in below more space is a paragraph of its own, and the remarks of an
  annotated bibliography stay in their entries.
- `test_blank_page_notes.py` (#227, pages the AI says have no tagged text): each page state, a faint picture, a hidden page number
  painted over (both also through verify.py), a page on the untagged list; the sentence for blank pages, pictures, a printed number
  given for the PDF page (none when two pages carry it, and one sentence when the deferral names both pages), a page range; an older
  record; the deferral still counted.
- `test_toc_item_entries.py` (#227, contents items that hold several entries): two entries in rising order are enough, also with one
  out of order; roman before arabic page numbers; lines that are no entry; an item over two pages; the known false alarm and miss;
  the row, and the AI's deferral about the same pages counted once, back in the row when a person took it out.
- `test_table_kids.py` (#227, tags that leave a table): the side each one is read on (from the page, or from its place among the
  rows), several from one table, a table inside a cell or over several pages; what stays a caption and why; the language, spoken
  text and index entry that go with it; faults the file came with, which are listed and never moved; review.md and the row.
- `test_list_kids.py` (#227, tags that stand directly in a list): paragraphs become its items; a label and
  its body share one item; items, captions, inner lists and a group that holds items stay; a style counts as the tag it stands for;
  a list with an unclear part, or a tag in two places, is left; the tag index is made again only after a change.
- `test_link_alts.py` (#227, alt texts on links that hide the printed words): which go and which stay, that the review page, a trial and the
  finished PDF have one answer ("link object" too), and that nothing is written, or counted, under a link whose alt text stays after all.
- `test_old_spoken_text.py` (#227, what a figure said before a decision): a figure made text with a wrong, a right and no spoken text,
  one tag at a time or a whole style, and by a later step; a drawn initial, alone or before printed letters; characters that can't be
  read; a spoken text the run itself wrote; a new alt text over an equal and over a different spoken text; the alt text "link object"
  on links with printed text, without it, with invisible, hidden or blank text, and beside a real alt text; the lines in review.md,
  only when it happened.
- `test_link_names.py` (#227): links that say only "link object", on made-up pages: the words beside a link go into it (on the page, in a form, two runs, a Span, two lines, a heading, a note number), with their language, joined hyphens and bookmark kept; words that also belong to something else stay outside; names from the description, a picture or the link's web address (every area of it, no row left about the old description, not counted as open work); a contents link without the entry above; targets that can't be read; links left alone; a table built from a scan; a second run; the list in review.md.
- `test_contents_in_lists.py` (#227, contents entries that stand in a list): the whole list, a part of it, lists inside lists,
  captions; the ID, numbering, language, spoken text and references afterwards; links; the list that is refused; the pages named in review.md. Each result is
  checked against the rules on what a list and a contents list may hold.
- `test_rule_lists.py` (#227, a hiding rule with a list of pages): only the listed pages change, which lists are accepted, the pages named in the report, a PDF edited by hand with a listed page gone, and the rule's card on the review page
- `test_contents_lines.py` (#227, contents pages built from their printed lines): what the reader takes and refuses (an index, a
  bibliography, notes, prose with numbers, columns), headings joined to the entry below, misread page numbers; then `apply.py`,
  `verify.py` and `report.py` on made-up PDFs: languages and spoken text on the tags around, the page between two contents pages, a
  page that is also a notes page, an emptied `Div` with an ID, links, the IDTree and the ParentTree. When an AI deferral stops
  counting is in `test_structrows.py`.
- `test_chapter_notes.py` (#227, endnotes at the ends of chapters): where a section begins and ends, what stays exactly as it was (a
  "Notes" line in mid-chapter, a table inside, a count that doesn't begin at 1), the last note with a misread number or other text after
  it, a count that goes on, one number missing from the text, and what review.md and the row for a person say.
- `test_notes_reach.py` (#227, [notes past the range](work-order.md#notes-past-the-range)): each thing that ends the count, a glossary, an appendix, abbreviations,
  a chronology, exercises, a contents or a bibliography right after the last note (its title tagged, untagged or missing, also under a "Notes" running head), a bibliography on the same page
  or inside the range, an index start given too early, an added part that can't be moved, and chapters' notes outside the range.
- `test_notelines.py` (#227, endnotes built from their printed lines): lettered notes, the last note past the end of the range, a later
  line with a note's own number beside a date that only looks like one, misread numbers, the introduction, headings such as "Notes and
  References", how far the last note may run on, each refusal; then `apply.py`, `verify.py` and `report.py` on made-up PDFs: tables,
  lists and entries beside the notes left exactly as they were, a note in two languages, a run that holds the edge of two notes, text
  drawn in a form, containers out of order, a later page tagged before the first note, list items cut anywhere, notes of several
  paragraphs, languages and spoken text, a `Div` a bookmark points at, a publisher's PDF and the switch; what verify.py finds in a
  note split or joined afterwards; the counted row. The row for notes marked with a star is in `test_structrows.py`, with
  what is a sure footnote and what is a table's note, and where a bibliography ends (its own subheadings, the next chapter).
- `test_equations.py` (#227, pages with numbered equations or a math font): which font names count, and a math font on the page, in a reused
  drawing, in decoration and in a described formula; the number at the edge of the page or of a column; what is no equation,
  with the table rows "Total (N = 120) 45.0 (46)" and "≥ 65 years 120 (12.3)"; the known misses and the known false alarm; an
  equation already described left out by verify.py; the row, and the AI's deferral about math counted once; the evaluation's
  "Formulas" item, which can be marked "Not Applicable" without a note.
- `test_visible_area.py` (#227, a page whose crop box cuts more on one side than on the other): at every `/Rotate`, the visible area
  against what PDFium draws, also with the sheet's corner away from 0, 0; verify.py's count of text outside the page, audit.py's
  figure crop and repeated top and bottom lines, and apply.py's off-page step, leftover-text step and top and bottom rules, each
  with a line just inside and one just outside the top and bottom edges. Also the box of a page wrapped as one Figure, a
  bookmark's place, intake's two ink tests, the hand-edit check's place of a drawn figure, and an untagged line inside a picture,
  each at every `/Rotate` and with the sheet's corner away from 0, 0.
- `test_ocr_word_count_once.py` (#227, the OCR words row and the pipeline's item counted once): each cause alone, both, a cause with
  no item, a saved reply not used, and the same total in the Overview, review.md and the report page, also for an older record.
- `test_colorder.py` (#227, scanned pages in columns): `lib/colorder.py`'s decision on made-up pages (moved, or left alone with
  each of its reasons; a table without table tags, a glossary that only looks like one, a figure beside its caption, columns
  cut at a blank line they share, a running head, and a page number, note or table title at the edge of the page that stays
  where it was), then `intake.py`'s step on made-up PDFs with the auto-tagger faked: the
  temporary copy without its page images, the tree order written, the failures that keep the first order, and what `intake.md`
  says. No OCRmyPDF or Java is needed.
- `test_oddlines.py` (#227, hidden lines that may be text): `lib/oddlines.py` on made-up lines (page numbers, misread ones, a book's two numberings, repeated chapter heads, a map's label, chapter labels, a label that lost its space and the ordinary words that start the same way), and `apply.py` on a made-up PDF.
- `test_keeplines.py` (#227, what a person chose for one): the entry's check, the same words twice on a page, a line that is only a number, a rule whose only line was kept, a PDF edited by hand, the AI's answer, the review page's choices with name and day, and the words of the report.
- `test_hidden_lines_list.py` (#227, all lines a rule matches): a title with exactly the running head's words, place and size kept by its button, two alike lines on a page, a line that is not fully tagged, a rule that hides nothing, a second review, a choice whose rule was rejected, a request for a line that wasn't shown, a kept line that two rules fit in an edited copy, and the order of the list.
- `test_card_words.py` (#227, the words of the review page's cards): what each kind of entry holds in words, without a raw entry or an object number on any card, a long entry as a closed list, a pattern of plain words told from a real one, and a value of an earlier run.
- `test_page_number_proof.py` (#227, page numbers the book confirms): `lib/pagenums.py`'s `proof()` on made-up books: a catalogue whose entries look like page numbers, a law book with article numbers, a hymn book, roman pages, page labels, pages set a line or two longer, Chinese, Japanese and Korean counting characters, and each reason a number is left out.
- `test_resume_stopped_run.py`: a paid run that stopped partway goes on from the answers it had received, with a stand-in for the AI: only the missing requests are sent, each the one an undisturbed run sends, the work order is the undisturbed run's, each charge counts once, the limits cover what is left, a second stop, the four states of a request, several requests in flight, a write that fails at each step, a long book whose lists are cut to fit, and each reason the answers can't be used, with nothing sent before an estimate has shown it.
- `test_licence_links.py` (227-deferrals-audit): a link to a Creative Commons licence says the printed name, in its description and its tag, however the page breaks it; other addresses, a second licence on the page, another link to the licence site in any form (no "https://", an archive's copy, a redirect encoded once or more) and incomplete names are left alone; a second run changes nothing.
- `test_label_citations.py` (227-deferrals-audit): a book whose front matter is labelled one ahead, through apply.py, verify.py, the report and the review page: each page is cited by the number it prints or by none, and the PDF's labels and the automatic decisions stay as they were.
- `test_page_numbers_added.py` (#227, page numbers a rule missed): `apply.py` on made-up PDFs. Without a review they are hidden with the rule, after one only those that were approved; a page that changed since, a number in a heading, a PDF edited by hand, the AI's answer, and the words of the report.
- `test_page_numbers_card.py` (#227, the card for them): which numbers are shown first, what "Approve", the tick and "Reject" write, a list that changed, a request for a number that wasn't shown, and two reviews one after the other.
- `test_proven_numbers.py` (#227, page numbers the PDF itself proves): which numbers are hidden automatically and which stay with a person, an entry without a name, "Decide this yourself", and a made-up book taken through Finish, `apply.py`, `verify.py`, the report and three reviews after it, with a hidden line that is read aloud again.
- `test_page_numbers_still_read.py` (#227, page numbers no rule names): `apply.py` offers them in groups and hides nothing. Hiding a group, leaving one number out of it, a group nothing confirms, the numbers of a rejected rule, a number that two rules hide, a request for a number that wasn't offered, a PDF edited by hand, and the words of the report and the page.
- `test_hiddenlines.py` (#227, lines hidden by mistake): `lib/hiddenlines.py` and `intake.py`'s step on made-up tagged PDFs. A
  line put back in its caption's tag or as a paragraph of its own, in a form and on the page itself; running heads that stay
  hidden; numbered labels ("APPENDIX 1") that come back or are listed; each reason a line is listed; an earlier intake used again, whose PDF stays as it is; pages of labels and credits that share a height; decoration of the original; each failed check, which keeps the
  earlier file; and what the report's row names. No OCRmyPDF or Java is needed.
- `test_ocrcheck.py` (#227, OCRmyPDF's check beside the next steps): a made-up `ocrmypdf` whose Python is found or not, a check that passes, fails, or is ended early, an
  intake that is killed or interrupted, and `intake.py`'s stop. No OCRmyPDF or Java is needed.
- `test_ocr_lang_suggest.py` (#211, "Suggest language with AI"): the pages chosen for each question, the 150 DPI images, the
  reply read as one offered code or none, the dry run, the request (`data_collection: deny`, one request, four images), a
  changed plan refused, the estimate's blocks and fingerprint, the cost counted toward the PDF, and the run page before and
  after an answer (the offer, no key, a suggestion preselected, none with its reason, a stale answer never shown, Spend's
  fingerprint, test mode, the CJK stop's languages, never in a batch); each question's languages and prompt (the CJK packs
  only for a question about Chinese, Japanese or Korean text, an English reply there read as none). No request leaves the machine.
- `test_heading_spoken.py` (#180, heading spoken text): `lib/spokenwords.py`'s word differences and missing spaces.
  - Then `apply.py` and `verify.py` on made-up pages: the label run narrowed with the title's foreign word tagged, the bookmark
    title, a spoken text that only adds the label | title space (carried on the label run), "not needed", a link or an alt
    text inside (whole).
  - A corrected word that is a language place (case A), a language place over part of one (refused), a
    marked split word drawn across text objects, a line-end hyphen the finder leaves, an element with no space characters,
    and a late refusal falling back with its title's language tag taken back (verify's count under spoken text stays 0).
  - The review page's helper line. `test_mcsplit.py` also covers a cut across text objects.
- `test_hyphens.py` (#176, line-end hyphens): the break-or-keep rules and rule 1's check; then `apply.py` and `verify.py` on made-up pages (`tests/hyphenpdf.py`):
  - both halves in two runs, in one run, with a publisher's hyphen Span between them, inside a form XObject
  - left as printed (a link, a page break, a half cut short, too far below, spoken text in a half)
  - the hyphen Span's admission (named by a `/Ref`, holding an annotation)
  - the language cases (a place per half, one place, halves tagged whole, a wider place, a place over one half)
  - that a pair never costs a language tag (a failing pair beside a place, a refused pair giving its language back, a page planned again without its pairs, a pair waiting for #172's second pass, a page with only pairs counted in the hyphen record).
- `test_readorder.py`: which sections are read away from their printed place (a small misplaced story is flagged, not the chapter it sits in; a child is never compared with its parent; Divs around figures are skipped; a section printed in pages the one before it skips is flagged, and one under 3 pages is not, #227), the digest's line format read back, and the `move_section` match with one, none or several candidates. The order inside a page (#227): a true jump back up one column is flagged and the step to the next column is not; a page read across its columns is flagged, and a table, sideways text, or a caption beside its figure is not.
- `test_review_dryrun.py`: the review stop's trial run of `apply.py` is reused while nothing it depends on has changed (#52). On a three-page figure PDF, with the real `apply.py`:
  - the same inputs a second time reuse the saved result, and give the same review items
  - a changed work order, PDF, code file or setting `apply.py` reads makes it again, while the AI turning the figure step off alone does not
  - a failed trial run, an older result without a key, a cut-short one and `REVIEW_DRYRUN=fresh` are never reused
  - the copy kept in `reviews/_audit` is reused by Review again
  - every variable `apply.py` or `lib/` reads, directly or through `lib/settings.py`, is part of the key, and a read in `apply.py` whose name the code doesn't show is refused
  - for a run applied from the AI's own decisions (#93): its apply's moves are kept with the key `run_api.sh` worked out before the apply, and the first Review again reuses them and shows the same cards as a fresh trial run.
    - Nothing is kept when the AI turned the figure step off, after a review or a re-apply, when anything in the key changed during the run, with no key or no apply log, when the record's order differs, or into any folder but the run's own `_audit/`.
    - One builder makes the result (its source and `trial_order`'s are in the key), and a whole `run_api.sh` run on a saved reply keeps it, after which a re-apply leaves it byte for byte as it was.
- `test_apply_isolation.py`: two different made-up PDFs applied one after the other in one process give the same PDFs, logs and printed lines as a process of its own gives each; and, in the code, `lib/apply_*.py` keep nothing between runs.
- `test_settings.py`: each function of `lib/settings.py` with a variable that isn't set, is set to nothing, is set, and changes while the program runs; the same from a mapping; and its lists against `review/core.py`'s.
- `test_apply_trial.py` (#220): `apply.py --trial=moves|lang` gives what the review page reads (the figure moves, the section moves made and refused, `trial_lang.json` with a refused place and a fixed-rule span, and with no language entry at all) exactly as a whole apply does, writes no PDF, and in check mode still runs the later steps (a stale index there still stops the run); production stops at the trial point; an unknown argument stops `apply.py`; only `dry_run()` asks for a trial, never `run_api.sh` or the draft.
- `test_apply_reproducible.py` (#220): `apply.py` writes the same bytes for the same input, with no `SOURCE_DATE_EPOCH`: the blank TrueType font of the OCR-font step has fixed `head` dates whatever the clock, and two applies of a synthetic PDF a second apart give the same sha256 (the PDF's `/ID` is made from its content).
- `test_handedit_trial.py`: the kept trial run on PDFs edited by hand (#93 with #62), through the whole loop at no cost (`run_api.sh` with `DECIDE=none`, `handedit.py import`, veraPDF off):
  - an edited copy applied with no review stop (`--to pipeline`'s shape) keeps its apply under its own input (`_handedit/input.pdf`); the first Review again reuses it and shows what a fresh trial run shows; the kept result is never reused for the edited file as saved or for the parent's result
  - a hand edit brought back for review (`--to review`) keeps nothing and says why ("the order applied was reviewed"), and its first Review again shows what a fresh trial run shows
- `test_trash.py`: Move to Trash (#45) and Recover (#96), on a Trash folder of the test's own (`trash_dir`; the app's
  route test sets it before the app starts, since the app reads its settings once):
  - each kind of move (a run, a whole batch, chosen PDFs of a batch with one that had no folder, a batch saved with
    nothing started whose PDFs went back to the upload list, an uploaded PDF, several of them) recovered: the folders and files come back
    byte for byte under their old names, the names shown come back, the batch's records come back in their old places,
    the log records it, and the home page lists the item again
  - each refusal (emptied from the Trash, another item with its name there, the old place taken, a job using the name,
    the same PDF uploaded again, a PDF changed in the Trash, PDFs whose batch is in the Trash, a saved batch's PDF gone
    from the upload list, a partial move logged before #96) says why and changes nothing; an error halfway returns
    everything to the Trash
  - the Trash view newest first, "Undo" in the messages only while the move can be undone, and the route
- `test_webapp_first.py`: each panel's first answer comes with its page (#93):
  - the run page (with and without `review.html`), the batch page and the home page carry exactly what the panel's first request returns, as a JSON data block that is never a script (the page's policy is unchanged) and that no text can end
  - the home page names what was moved to the Trash, and the batch page the PDFs a partial move took (three, then "and N more", escaped)
  - every kind of run page (finished, no dashboard, a PDF in a batch, waiting or pending) loads `panel.js` once, in its head, render-blocking
- `test_webapp_onestep.py`: page changes in one step (#93; [Page changes in one step](app-run-page.md#page-changes-in-one-step)):
  - no fade and nothing kept for it; html and body with the app's background, and a color scheme in every page's head; the gap above "Ready to Ship?" exactly as before the panel's call was added
  - the app's own files named with their version, and kept by the browser only when asked for by it
  - each script that draws a first view is a plain script in the head (never deferred), called right after the elements it fills (Run Actions, the evaluation strip after the "Ready to Ship?" card, a previous result's bar with its first answer, the side list, "This Batch", "Active Work", the line after an upload); every call is defined, and the page's policy allows exactly its calls
  - `test_review_draft.py` checks the review page the same way: its script read in the head and called at the end, the check line it starts from exactly what `/keep` answers for the same choices, a Session Note holding `<!--` and `<script>` that can't end or hide the page's script, and image sizes read page by page (one page pdfium can't read leaves the others theirs). The frame-by-frame check is done in the browser, outside the suite.
- `test_webapp_speed.py`: the app's pages as the jobs and runs add up (#93):
  - a job's place in line, and what it waits for, are the same when the jobs check builds them once for the whole answer as when each job is looked at alone; a newer queued job counts the older ones the answer doesn't show
  - each page (the home page, a batch page and its poll, the jobs check, a batch PDF's page and its side list, a run page with its panel's first answer, and the panel's own `/api/run/<run>`) opens each names file and each job file exactly once; a Title the PDF list writes into the cache reaches the rows drawn after it
  - the home page's lighter check announces exactly what the full list announces (queued → done, running → failed, a dismissed paid job, an interrupted job that finishes, or runs again and finishes, a new waiting paid job), and checks its `seen` ids, leaving out interrupted jobs that can't change any more
  - a batch page or poll asks Tesseract for its languages once at most, and not at all when no PDF asks its language; the batch dashboard never opens a PDF for page labels it doesn't use; a PDF's page in a batch and its side list's check (`?nav=1`) never build the dashboard, while the batch page and its own check do, with the same side list
- `test_report_html_text.py`: `review.html`'s text is data, never script (#93): the page strip's data block escapes `<`, `>` and `&`, so a section title holding `<!--<script>` or `</script>` stays inside it; a link in review.md's text is live only for "#…", http:, https: and relative paths; and no link `inline()` writes is read by a browser with another scheme (`java&#115;cript:`, `javascript&colon;`, a leading space).
- `test_apply_tree_writes.py`: `apply.py` keeps its tag-tree index between steps and walks the tree again only after a write to it (#93; see [apply.py's kept tag-tree index](#applypys-kept-tag-tree-index-and-its-check-mode) below):
  - read from the code of `apply.py` and of every `lib/*.py`: no write of `/K`, `/P`, `/Pg`, `/Type`, `/MCID` or `/Stm` except through `tree_set()` (no attribute or literal-key assignment or `del`, no `.update(` naming one, no `__setattr__`/`__setitem__` called by name, no `setattr`), and `/K` read only through `kids()`; the rule is first shown to refuse each of those forms
  - on a real `apply.py` run (its globals kept): an `/MCID` written through `tree_set()` after a kept walk is seen by the next `reindex()`; one written around it is caught by the check mode, which prints its marker and stops with `TreeIndexStale`; `all_elems()` hands out a copy; and `review/core.py`'s `run_apply()` raises on the marker instead of returning a soft result
- `test_contentops.py`: `verify.py`'s untagged-content loop asks pikepdf only for the operators it acts on (`lib/contentops.py`):
  - the operator names the loop compares against, read from `verify.py`'s own code, must be exactly the filter's list; any other read of the operator in the loop (written the other way round, or through a call) fails the test
  - the filter keeps an inline image as `BI ID EI`, all three (with `BI` alone pikepdf drops everything after the first inline image; without them inline images vanish), and refuses anything else
  - the filtered parse gives the same operators, operands and order as the unfiltered one, on a page with inline images, text and paths and on three broken streams (pikepdf stops silently on those, in both modes)
  - `verify.py`'s second pass (`_mc`, on PDFs whose form XObjects carry their own `/StructParents`, as an auto-tagged OCR layer does) asks only for `BDC` and `Do` (`MC_FILTER`, inline images kept whole, #220): the names `_mc` compares against are read from its code, and the filtered parse gives the same `BDC` and `Do` as a full one on an OCR text layer, a page with inline images and two broken streams
- `test_audit_text_cache.py`: `audit.py` works out each element's text once (#220): its code fills the characters by run before the tree walk and never after, and sets an element's runs and kids in the walk alone; an audit with the uncached text (a copy of `audit.py` in a temporary folder) writes byte-identical files on a synthetic tagged PDF
- `test_text_quality.py`: the figures about badly recognized words are sent to the AI only for a PDF with a sign of OCR, and a page whose words are set apart by gaps is counted by word, and a typeset PDF with some pages of OCR text is judged by those pages (only they are read for it); the original program's name stands beside the one intake wrote (#227)
- `test_langjoin_words.py`: `lib/langjoin.py` builds a page's word list once when nothing between its two readings drops a character, puts in a space or changes a `_join` or `_soft` flag (#220); on the pages of `test_langjoin.py`'s cases the finder's result is the same as when the list is always built twice
- `test_verify_inline.py`: `verify.py` counts an untagged inline image as untagged content, exactly as an image XObject.
  - Built with each in turn: untagged on the page, tagged, decoration, in a form drawn on two pages (counted once), in a form drawn inside tagged content, in a form inside a form, in the second stream of a `/Contents` array, after which text and a path still count.
  - Inside a Type 3 glyph, a tiling pattern or an annotation's appearance it isn't counted (the text or fill that paints it is).
  - End to end with no AI request, review.md's safety-check row and "Untagged Content" section name it, one object in the singular.
- `test_contrast.py`: the text contrast check (#226), on made-up pages with known colors (`tests/contrastpdf.py`):
  - drawn text: the limits by size and weight, tints, gradients, pictures, opacity, forms, turned and cropped pages, and text that cannot be seen; the same result with and without tags, and with and without the shortcut for plain letters
  - scanned pages: a colored heading is found; gray print, panels, yellowed paper and short words are not listed; a very large page is rendered at a lower scale
  - the book's result: pages not measured (OCR text under the page picture too), measured pages that are mostly pictures, pages the check could not read, separators, covered letters and stray letters, and the words of the row, the section and the evaluation page for each
  - what is no stray letter: pale note numbers, short words (also right beside a dark mark), Chinese, Japanese and Korean characters, and strays on more than two pages
  - the process: a crash, the time limit and a wrong setting for it, a full disk, `CONTRAST=off`, and a stop when `verify.py` stops
  - end to end with no AI request: each result through `review.md`, `review.html` and `summary.html`, with equal counts and "Ready to Ship?" unchanged; a version applied after a review; a missing numpy
- `test_evidence.py`: what the automated checks found for each check of the evaluation (`lib/evidence.py`), and the scorecard by area in the report:
  - every one of the 17 checks is answered; no result is never "Passed" or 0; a kind the AI deferred is never "None Found"; nothing is suggested as a result
  - never "None Found": tables or lists turned into paragraphs, a kind that a refused or failed change mentions, and words in another language that could not be tagged
  - no note is ever required; when no words in another language were found, a book with OCR text says that OCR may have misread it
  - the six areas hold each check once; one part recorded, "Not Checked", results from a previous version, and the details without the script and in print
- `test_scorecard.py`: the evaluation page's form and the scorecard on the app's pages:
  - each check is one row under its area, with what was found said with its choices, no result filled in and no letter shortcuts; one part shows first, chosen before the page is sent; "Record Again" folds a completed part's form, and a draft opens it
  - notes from an earlier version, or from the run a hand edit came from, are offered beside their check, never with a result or a name; "Not Applicable" in one step only for "None Found"
  - one copy of the scorecard's script and styles, served by the app and written into `review.html`; a changed script draws the kept report pages again; the run page shows the results in one place
- `test_review_core.py`: the review page's reading-order cards:
  - group 5, their pages, the move preview, and orphan text for their pages only; rejecting them; the reading-order list from `fulltext.json` or from the digest's lines
  - the findings no decision answers: one seen-only card per section out of place that no text rule removes and per page jump, one card for the sections read late (none when rules remove them all), and every rule that removes a section named by its card id and listed on that rule's card. Marking them seen or rejected changes nothing in the work order.
  - a section move added for a section out of place (only when the AI made none, with the suggested page and its preview; a second move refused), the captions decision in group 5, and the Figures and Tables Moved card from a trial run's result
  - the move preview leaves out what the text rules remove: a move onto or of a removed block is refused and names the rule, and the preview on Save follows the reviewed rules, so rejecting the rule brings the block back. The move card carries the trial run's outcome.
  - several moves: one card each (`move_section`, `move_section:1`), each previewed on the order the earlier ones leave. Changing or rejecting one touches only it; an added move goes after the AI's, up to 3.
  - the Figures and Tables Moved card is the `fix_figure_order` decision: 78 moves are all listed, a figure left out goes into `figures_stay` with the person's name, all of them left turns the step off, and a choice from before the rows keeps its meaning (`test_review_views.py`: the ticks, the two buttons and the words of a row)
- `test_move_text.py` (#227): text read far after its page goes where a person puts it, on made-up PDFs: paragraphs next to each other, a section with its table, two texts for one place, a page with nothing else on it, a title page. Every refusal leaves the tags as they were. A figure may stand between, a moved text never keeps a figure from its page, the index never takes one for an entry, and `verify.py` reports a text that is read somewhere else.
- `test_review_page_cards.py` (227-deferrals-audit): the review page's cards for scanned pages without OCR text and for text read late, in the page itself: what each button saves, "Select all on this sheet" and "Undo", a second window's choice, and one intro for heading groups that share it. The decision on a page reaches the trial run, the draft and the finished PDF.
- `test_latefig.py` (#227): figures and tables read far from their page go back between two whole paragraphs of it, on made-up PDFs. Not after "Dr." or an initial, not inside a list item, a quotation or a poem; captions and notes that come along and those that don't; a cover read first; the moves the AI asks for; a figure a person left; the report's words. Each caption stays beside its own figure, with several figures on a page or in one section, and beside a figure that a person left. After a review only the moves listed on the page are made, a rejected move of the AI stays rejected, and a page that a person chose is followed or refused with the reason.
- `test_run_dirs.py`: a relative `RUNS_DIR`, `RUN_DIR`, `REPLY` or `LANG_REPLY` is taken from the folder the command runs in, for `run_api.sh` and `batch_api.sh` (#144). A `LANG_REPLY` read from the wrong folder was skipped with only a note, so the PDF had no language tags. `test_handedit.py` applies a reviewed hand edit with a relative `RUN_DIR` and checks that it works on `_handedit/input.pdf`.
- `test_support.py`: the files the pipeline must refuse (#69), on one-page PDFs the test makes:
  - The support rule on its own: a PDF 2.0 file is refused, including a 1.7 header whose catalog says 2.0. So is a 1.7 file whose tag tree declares namespaces. A plain 1.7 file is accepted, and `ALLOW_PDF20=1` lets both refused files through.
  - The real scripts: `intake.py` stops a PDF locked with a password (exit 3, `stopped`), a damaged one (exit 1, `failed`) and a PDF 2.0 one (exit 3, with its flag). `audit.py` and `apply.py`, run with no intake before them, stop the same files with the same words and write nothing.
  - A protected PDF (it opens, but is encrypted) stops at intake and at the audit of a new run. The audit of "Review again" and `apply.py` take it, so runs made before the check keep working.
  - A draft PDF from a review stops in the same places, and the scan lists it.
  - `run_api.sh` stops a locked PDF before the cost estimate, with and without intake.
  - The damaged file is the first 20 bytes of a PDF. A file cut in half is not enough, because qpdf rebuilds it and it opens.
- `test_sections.py`: `review.md` turned into sections and back gives the same lines, and the WCAG-only view leaves out the PDF/UA-only parts.
- `test_deferred_list.py` (#227, the "Deferred" list): each pair of findings that is one row, and close cases that stay two; a row with two sources under both of them, with its links; what an approval of the OCR text closes, for all pages and for some; the findings that had no row; the plain sentences; the sections' numbers against the total; and an older result, on the page and in review.md
- `test_hawaiian_box.py` (#227, "Pages in Hawaiian" on the review page): what the section shows, the record of the check, taking it back, what ends it, and a book without such pages
- `test_tablegrid.py`: where cells sit with spans counted, who heads what (plain grids, title, note, group and repeated rows, two-level headers, row headers spanning rows, empty cells, false header cells), each reading that is refused, with its code and row, and the rows that can't leave the table (`check_leaving`). `test_tablecells.py` pins what makes a cell empty and a row unable to leave its table, and that `apply.py` and `audit.py` use that one rule (#82).
- `test_pagereads.py`: whole-page readings of Hawaiian pages (#49):
  - which pages are read (the share of longer words with Hawaiian shape)
  - which readings replace an OCR word at its place (marks, a misreading; not a garbled or split word), and each place getting its own reading (na and nā)
  - the work-order check's refusals
  - `apply.py` on a tiny tagged page, with its words on the page or in a form XObject drawn once (OCRmyPDF 17's layer), never in a shared one
- `test_ocr_approval_text.py`: an approval of the OCR text holds for the text it was given for (#227), on an invented scanned book (`scanbook.py`) taken through the review stop, a verdict, "Finish review", apply, report and "Review again": what keeps an approval, what ends it, approvals from before the text was recorded, an interrupted re-apply, and that the PDF is the same either way
- `test_ocr_choices.py`: an AI reading of a whole page reaches the PDF only in the exact wording approved (#227), on the same invented book: wording changed before, after, twice and back, "Use this reading" and "Leave it out", missing, forged and stale choices, approvals from before the wording was recorded, the preview of replaced OCR words and its notice, failed applies and saves, `review_ocr.py` and the review page's server
- `test_ocr_missing.py`: "OCR Text Approval" waits for every chosen AI reading until the PDF holds it (#227), on the same invented books: waiting, taken back, carried to a new run, after a failed apply, on a page where OCR found no words, replaced by a correction, and in a result stored by older code; the "To-Do" step in the report and in the app; a verdict from a page that shows older choices or another list of replaced words, with two windows on one review
- `test_ocr_partial_approval.py`: an approval of the OCR text that names pages is for those pages only (#227), on invented books: which pages require approval, approvals that add up, "Not Approved" and "Sent to a Language Reader" between them, "Approve every page. I compared PDF 6-8.", a correction that ends the approval of its own page only, "I can read …" for the named pages, a one-page book, and an approval recorded before this rule
- `test_ocr_partial_pages.py`: more on an approval of some pages (#227), on the same invented books: which pages require approval, every place that shows the approval compared in three states (one refused, one with a language reader, one changed since), and an approval that comes back when its page holds the approved text again
- `test_handedit_ocr.py`: what an edited copy takes over about the OCR text from the run it came from (#224), on invented books through the real import: nothing approved, some pages, all pages with one page's text changed, "Not Approved" and "Sent to a Language Reader", a page removed and one added, a doubted layer, a copy of a copy, a PDF without OCR text, a correction and an AI reading, the first review's verdict, and a copy brought back before the rule, with its earlier run and without it.
- `test_ocr_pages_field.py`: the "Pages" field of the review page (#227), run as JavaScript: read as the server reads it, the printed page numbers (what the page prints before the PDF's own label), the words of the tick and what clears it, and one line for each part of the current verdict
- `test_ocr_approval_evidence.py`: what an approval of the OCR text rests on when part of it is missing (#227), on the same invented books: an approved result whose record, PDF or session is gone or damaged, before and after the next Finish; approved words and page readings that another run's AI answer doesn't have; the home page's saved list after an update of the pipeline and after a restart; and that no place says "Approved" while the PDF holds text the approval doesn't cover
- `test_ocr_older_approvals.py`: approvals of the OCR text recorded by an earlier version (#227), on the same invented books: the same text stays approved and other text (an AI reading of a page, or one OCR word) is open, the same in the report, "To-Do", the home, run, evaluation and review pages and `manual_checks.py`, before and after the report is written again; a choice that can't be proved is asked for again, before and after Finish, on the page and with `review_ocr.py`; and a correction is removed only by a page that shows that very correction
- `test_ocr_corrections.py`: a reviewer's corrections of a page's OCR text (#210), on synthetic run folders and the OCRmyPDF-shaped layer of `test_cjk_page_readings.py` with Latin words:
  - `lib/ocrfix.py`: the editor's text in drawing order (two columns kept apart, artifacts and untagged characters left out, vertical text), every corrected word given to one OCR word in order (500 random pairs), a stale starting text
  - `review/ocr.py`'s writer: saved, reloaded and shown with the reviewer and the date; replaced and removed with the history kept; record.json's copy for a finished run; each refusal in the page's words, with nothing written
  - `apply.py` and `verify.py`: the changed words are rewritten in the OCR text (#215), as spoken text only on text the page shows; no pixel change, and `verify.py` allows exactly the logged rewrites; next to the same run without the correction, the content differs only by those spans and the tag tree and the log's other steps are the same; a stale correction is left out and deferred; the AI's page reading of a corrected page is not attached
  - review.md's row and section (a `|` typed in a word can't end the table cell), Ready to Ship waiting for a correction the PDF doesn't carry or that could not be attached, Review again naming the intake to `apply.py`, and the page's routes (`/ocr/text`'s drawing-order text, `/ocr-correction`)
- `test_ocr_word_pieces.py`: words an OCR layer draws in several pieces (#224): a reviewer's correction and the AI's reading of a word reach every piece, a correction of spacing alone, note numbers and possessives kept, words run together (split, or left whole and listed), places on hidden text, and each place that can't be corrected counted in `review.md`, on the word's card and in "What Needs a Person".
- `test_ocr_hidden_font.py`: corrections on OCR text made by another program (#224), written in a blank font (`lib/hidfont.py`): each kind of layer (words in pieces, kerned text, several lines in one operator, text across and down the page, two columns read as one line, soft hyphens, a Chinese line in pieces that gets a letter more or less, letters set wide apart, a Latin word down the page, a font with no outlines down the page), the letters' widths, shorter and longer words, missed words, and that the words around them read as before in pdfplumber and Chrome's engine, with `verify.py` finding no other change.
- `test_ocr_correction_start.py`: the correction box starts from the finished PDF's text (#224): the AI's other readings stay, only the reviewer's words are the reviewer's, words set back to the OCR's, a finished PDF that changed while the box was open, a second correction saved from text down the page that the box shows without its line spaces, and first reviews, older corrections and approved whole-page readings, which start from the OCR text.
- `test_ocr_reading_gone.py`: an AI reading rejected after a correction was saved (#224): the OCR's word is back in the PDF and in the box, also beside a word the reviewer typed, in a line without spaces and when the same word stands elsewhere on the page, a reading that still stands is kept, and a page where it isn't clear which word was meant is left out.
- `test_ocr_correction_pdf.py`: the test PDF for screen readers on Windows, `docs/ocr-correction-test.pdf` (#224): it gives each word in the manual's table ([Testing on Windows](review-ocr.md#testing-on-windows)) in pdfplumber, in Chrome's engine and, on a Mac, in Preview's, and `tools/ocr_correction_test.py` makes it again with the same words.
- `test_ocr_testing_note.py`: the note beside "Correct the text" and "Edit the correction", and the help text's list of what is tested (#224).
- `test_ocr_staff_words.py`: what staff read about the OCR text (#224): the line that leads to the words without a reading, the pages the Finish dialog names, an approval that came back, the order of the OCR word cards, who read each word in `review.md`, and differences said in characters.
- `test_page_costs.py`: what page readings cost: paid money counted at every stage and once, the per-PDF limit on a later attempt, a page reused at no cost, the "page" history and "Not Available Yet" until it exists (against a fake OpenRouter).
- `test_synthetic.py`: small PDFs built by the test, for rules no tagged sample reaches. These run the real scripts with `VERAPDF=off`.
  - **Word breaks:** one page sets its words with no space characters, as TeX does (moves between words, or kerning inside one `TJ`). Read through pdfplumber, the words must come out with spaces between them.
  - **The list rule:** one page has a tagged one-item list made from a paragraph's first word ("as …") next to a real list ("1.", "2."). `audit.py` must mark only the first for the rule, and `apply.py` with an empty work order must turn it into a paragraph, or keep it when `keep_lists` names it.
  - **One section move:** a four-page PDF with one section read out of printed order goes through `audit.py`, the review page's preview, `apply.py` with a `move_section`, and `verify.py`. The preview must show the order `apply.py` makes, and verify's section check must mark the original's flag as "already in the original" and a bad move's flag as new.
  - **A section read after the one that skips its pages (#227):** found by the audit and by verify, offered with a move that puts it back where it is printed, and named in review.md with where it is read.
  - **A reviewer's move and the trial run:** the same move added by a reviewer (no AI move) is made the same way. The review stop's trial run of `apply.py` returns the executor's figure moves and what it did with the section move (made, or refused and why), and says why when it cannot run.
  - **Two moves and figure order:** a six-page PDF with two sections out of place gets a list of two moves, made in turn as the chained previews show. A figure read after the last page is moved back unless `fix_figure_order` is false, and the trial run lists it even then.
  - **A table:** a small table goes through the work order with a title, a group row, a source note and a false header cell. It must come out with a Caption, a paragraph after it, data cells tied to headers the IDTree can find, tags the ParentTree still owns, and the same page text.

- Tests for the features added since #22:
  - `test_hecheck.py`, `test_hecheck_app.py`: the AI check of a hand edit and Ask the AI for More (#100, #179), from saved replies; the Spend gate and the app's routes.
  - `test_carryover.py`, `test_pagemap.py`, `test_tagdiff.py`: decisions carried onto an edited original by content (#105), pages matched after an edit (#195), and the tag changes a hand edit made (#101).
  - `test_cjkocr.py`, `test_cjk_probe.py`, `test_hanreading.py`: CJK OCR and page readings matched to the OCR's lines (#119), and Han-only words decided by their printed reading (#123).
  - `test_ocr_correction_heading.py`, `test_ocr_correction_lang.py`, `test_ocr_correction_languages.py`, `test_ocr_correction_reset.py`: a reviewer's correction of the OCR text (#210, #215), its headings, bookmarks and language tags, and the approval it resets.
  - `test_form_steps.py`, `test_form_named.py`, `test_strays.py`, `test_formcopies.py`, `test_tagfix.py`: text drawn inside a form XObject (#166), tag-tree references to text not drawn there (#168), a shared drawing copied for each page tagged through it (#227), and the checks around the auto-tagger (#127).
  - `test_export_cjk_sheet.py`: the tool below, for [a language reader](#a-sheet-for-a-reader-of-chinese-or-japanese).
  - `test_review_workers.py`: the review server's background work (#227): nothing starts once it closes, what is under way ends before its files are removed, and the page's first answer goes out before the work begins.
  - `test_review_views.py`: the review page's Show views (#58). `test_webapp_settings.py`: the Settings page (#87). `test_webapp_theme.py`: the Settings page's switch for light or dark, and its choice on every page. `test_setup_checks.py`: the checks at the app's start, made at the same time and listed in one order. `test_app_start.py`: the home list at the app's start (one pass at a time, a page that waits for it, a run that changes meanwhile, a pass or a process that fails, a refused start). `test_trash.py`: Move to Trash and Recover (#96).
The expected values come from the module docstrings and from [Work order](work-order.md) and [OCR words](ocr-words.md), not from what the code happens to return. A failing unit test means a rule changed. If the change was intended, update the test's expected value in the same PR.

### Run some test files, or several at a time

`tools/repotests.sh` starts the test files you name, and never the whole suite by mistake. While you work on a change, run the files you touched and the ones that import them:

- `bash tools/repotests.sh tests/test_places.py tests/test_costs.py`: these files, one after the other.
- `bash tools/repotests.sh -n 4 --dist loadfile tests/test_ocr*.py`: four files at a time (pytest-xdist). The tests of one file stay together.
- `bash tools/repotests.sh --full -n 4 --dist loadfile tests`: the whole suite.

It first says how many tests in how many files will run. Without a test file it stops, because pytest would then run everything. More than 70 files need `--full`. Its exit code is pytest's own, or 64 when it refused to start.

The other options go to pytest:

- Write an option that takes a value with `=`, for example `--log-cli-level=INFO`. The script knows only the common ones, such as `-k` and `--tb`, and takes any other value for a test file.
- `-m` and `--junitxml` can't be used with `-n`, which runs pytest twice: first the tests that can run side by side, then the ones marked `serial`. For a report, leave `-n` out.

When you write a test, keep it independent of the ones that run at the same time:

- **Ports:** `tests/ports.py` starts a review page on a port the system picks (`serving()`, or port 0 and `printed_port()`, which ends a page that doesn't start within a minute), and gives the app a port no other test uses (`free_port()`). A page that a test starts with `serving()` and leaves open is closed when the test ends (`tests/conftest.py`), so its background work never runs into the next test.
- **Folders and settings:** use `tmp_path` and `monkeypatch`, never the shared temporary folder or `os.environ` itself.
- **Time:** wait for an event, or check the order of events, not the clock. Mark a test that can't do without the clock, or that looks at the whole computer, `@pytest.mark.serial`: with `-n` it runs after the others, alone.

Some tests read the pipeline's code, for example to check that every reason `apply.py` can give has words in the report. They find the code with `tests/pipesrc.py`, in the script or in the module of `lib/` or `review/` where it stands, so a function can move without its test losing sight of it. Use it for a new test of this kind.

`tests/conftest.py` gives the workers one shared folder for page work and the auto-tagger's slots, and collects what each worker found. `test_conftest.py` and `test_repotests.py` test all this.

### Run a PDF or a batch from saved answers, without any cost

`tools/free_replay.sh` starts `run_api.sh` or `batch_api.sh` so that nothing can be paid for:

- `bash tools/free_replay.sh REPLY=<a saved reply> RUN_DIR=<folder> run_api.sh book.pdf book again`: one PDF.
- `bash tools/free_replay.sh FROM=<the label of a finished batch> JOBS=6 batch_api.sh <new label> <folder of PDFs>`: a batch.
- `bash tools/free_replay.sh DECIDE=none run_api.sh book.pdf book empty`: no AI decisions at all.

The settings (see [Options](options.md)) stand before the script's name. It stops with exit code 64, and runs nothing, when neither saved answers nor `DECIDE=none` is given, or for a setting it doesn't take. The OpenRouter key is always "none", whatever the environment or a `.env` file says, and requests to other computers are blocked. A step without a saved answer is therefore left out, and the report says so. No question is asked (`AUTO=1`). `test_free_replay.py` tests all this.

### apply.py's kept tag-tree index and its check mode

For whoever changes `apply.py` (#93). `reindex()` (page, parent and owner of every tag) and `all_elems()` (every tag in order) keep their result and walk the tag tree again only after `TREE_V` has gone up, which `tree_set()` does before every write. So:

- **Write `/K`, `/P`, `/Pg`, `/Type`, `/MCID` and `/Stm` only through `tree_set(n, key, value)`** (or `set_kids()`, which uses it), and read `/K` only through `kids()`. `test_apply_tree_writes.py` fails on any other write of those keys it can read in the code of `apply.py` and every `lib/*.py`. It can't read a write with a computed key (`n[key] = …`) or an `.update(` on an object built elsewhere: those are the check mode's job.
- **The check mode, `APPLY_TREE_CHECK=1`:** wherever a kept result is about to be used, `apply.py` walks the tree again anyway and compares (by object number). On any difference, or a tag stored as a direct object, it prints one line starting with **`TREE INDEX STALE:`** (what differed, and which step used it), and stops with `TreeIndexStale` (a `BaseException`, so no `except Exception` in `apply.py` can swallow it).
  - It returns the kept result, so what runs is the production path. A run made in the check mode says so in its apply log (`"tree_check": true` in `<output>.log.json`; the key is absent otherwise, and never reaches record.json).
- **Where it is on:** always in pytest (`tests/conftest.py` sets it for every test and its child processes, with `APPLY_TREE_STALE_LOG`: any stop fails the test that ran it, and a stop still in the log at the end of the session fails the session, in a pytest-xdist worker too) and in `tools/regression.py`'s runs (a stop in a run's log fails the PDF).
  - `review/core.py`'s `run_apply()` raises `TreeIndexStale` when it sees the marker, so a stop inside a trial run is never turned into "the trial run stopped". The review page's draft build reports one as a failed draft; the log is the backstop there.
  - Production runs never set it: there, a kept index is used as it is.
- If you see the marker: a write reached one of the keys above without `tree_set()`. Route it through `tree_set()`.

## Regression test

`tools/regression.py` runs the books in `pipeline/tests/baseline/` (hawaii3, globalasias, northkorea, fishers, moralfoods, teika, migrant, ilokano, romanization-ocr, ko-essay, ja-tategaki and ko-hanja-scan; sources and licenses in `samples/README.md` in the repository) through the whole pipeline with `run_api.sh` and `REPLY=`, so the saved AI reply is used instead of an AI request. Each book's folder holds:

| File | What it is |
|---|---|
| `reply.txt`, `reply.txt.meta.json` | The saved AI reply, with the model and temperature that produced it, and for a scanned book the OCR-word list the reply was written for (`ocr_words_fingerprint`, `ocr_words_sent`, `ocr_words_list`). This is the run's fixed input (see [Saved replies and OCR words](#saved-replies-and-ocr-words)) |
| `review.md` | The report the last accepted run wrote |
| `_intake/` | Books whose intake did work (ilokano, romanization-ocr, ko-hanja-scan): `intake.json` and `intake.pdf`, the intake result the reply was written for. It is reused (`INTAKE_REUSE=1`, as `FROM=` batches do) instead of rerunning OCR and auto-tagging, whose output varies with the Tesseract and OpenDataLoader versions. A note is printed when `requirements.txt` pins another OpenDataLoader than the one that made it; re-seed then |
| `lang_reply.json`, `pages_reply.json` | Books whose seeding run had them (ko-essay, ja-tategaki; ko-hanja-scan): the language step's decisions and the page readings, from its `record.json` (`--seed`). They are replayed with `LANG_REPLY=` and `PAGES_REPLY=`, so the paid steps after the work order are tested too, with no request. A book without them replays with the language step not run (#74) |
| `expect.json` | A fingerprint of that run's `record.json`: veraPDF rules before and after, what `apply.py` did, what the work-order checks dropped, the tag counts, headings and figures `verify.py` found |

Every run's `apply.py` runs in its check mode (`APPLY_TREE_CHECK=1`, [above](#applypys-kept-tag-tree-index-and-its-check-mode)): a `TREE INDEX STALE:` line in a run's log fails the PDF.

### Saved replies and OCR words

A reply whose OCR-word list does not match today's audit, or has no fingerprint, has its OCR-word readings dropped on replay ([OCR words](ocr-words.md)). Re-seed such a book with a new reply.

### After a change to the audit

A baseline seeded from 2026-12-17 on records what the AI was shown. When `audit.py` changes that on purpose, the normal test stops those books ("what the AI was shown has changed") rather than apply old answers to new questions. To go on testing without paying for a re-seed:

```bash
python3 tools/regression.py --compare --jobs 3
```

Each saved answer that still fits is used, and each book prints what changed, what was left out and what has no answer. A book with anything left out or missing prints `NOT A FULL CHECK` and never counts as identical, even when nothing else differs, so the test exits with 1. When everything was used, the book reads "identical result, with the saved answers used as a comparison". `--update --seed` refuses a comparison as a baseline. Re-seed when the changed evidence is final.

Pictures are compared by their decoded pixels, so a baseline seeded on macOS isn't refused on Linux only because its PNG files have other bytes there. One changed pixel, transparent color or palette color still stops the book, and so does a missing picture. `test_replay.py` and `test_replay_passages.py` test this with PNG files saved again in other bytes on the same computer. The regression jobs in CI are the check on Linux itself. This needs `pixel_version: 2` in the baseline's `reply.txt.meta.json`, which every new run records. Without it, pictures are compared by their files' bytes.

The baselines seeded earlier have no such record (`legacy: true` in `reply.txt.meta.json`, or no `saved_steps`). They run without `--compare`, as before.

### How it compares

Each run is compared with the baseline in three ways:

1. **`expect.json`**, field by field.
2. **`review.md`**, line by line. Three lines are left out: `Time:` and the run-start line, which change on every run, and `Libraries:`, which changes with the Python version. In the veraPDF line, only the version number is left out: it is whatever veraPDF is installed (Homebrew's 1.30.3 calls itself 1.30.0), while the profile hash on the same line is still compared.
3. **Checks that must always hold, whatever the baseline says:**
   - veraPDF ran
   - no more WCAG rules fail after the run than before it
   - nothing failed in `apply.py`
   - no page looks different
   - no page's text changed
   - the original PDF is unchanged

The test prints one line per book (identical, or the fields and lines that differ) and exits with 1 when any book differs. It needs veraPDF (see [Verification with veraPDF](verapdf.md)). Run folders go to a temporary folder, which is kept when something differs; `--out DIR` puts them in `DIR` instead.

### Running books in parallel

`--jobs N` runs N books at once (default: the `JOBS` environment variable, as for `batch_api.sh`, else 1). The biggest books start first, and the report still lists the books in their usual order. A book whose run fails is reported with the end of its log while the others carry on.

Each book needs about 0.5–1.5 GB of memory: with 8 GB, `--jobs 3` peaked at about 5 GB used and took about 10 minutes for the first nine books, against 21 one at a time (ko-essay, ja-tategaki and ko-hanja-scan add seconds). No run can be shorter than the slowest book (migrant, about 4 minutes).

On WSL, check `free -h`; if memory is short, raise `memory=` in `C:\Users\<you>\.wslconfig` and run `wsl --shutdown`. CI does not use `--jobs`: each book is its own job there.

### Python versions

`meta.json` records the books, the prompt and the Python version the baseline was made with (Python 3.14). Another Python version prints a note, because a difference may come from the version and not from the code.

CI runs the regression test on 3.14 only, and the unit tests on both versions [Setup](setup.md) allows (3.13 and 3.14). If a local run on 3.13 shows a difference, run it again on 3.14 before updating the baseline. Run one book with `--books teika`; `--update --books X` adds X to the baseline and keeps the others.

### What it covers, and what it does not

| Book | Adds |
|---|---|
| hawaii3 | alt text, retyped headings (H1–H5), the role map, sections; ʻokina and kahakō; language tags that are not BCP 47 ("Hawaii"), deferred to a reviewer, so veraPDF 7.2-29 still fails |
| globalasias | `language` (Chinese, Japanese and Korean words in an English book), merged headings, ActualText the executor refuses, a cover move refused (no host) |
| northkorea | `tables`, flattened tables, `move_to_document_start`, captions retyped; a file not made by Adobe (Aspose) |
| fishers | `adopt_orphans`, notes, the role map, a wrong document language (fr-FR on an English book), Vietnamese diacritics |
| moralfoods | `language` (CJK runs), `artifacts`, `toc`, `captions`, `links`, `notes`, `fix_figure_order`, page figures, tab order; MarkInfo false |
| teika | `tables` with no header cells, artifacts the executor refuses, `toc`, notes, three section moves the check drops (the audit flags nothing there); no document language |
| migrant | `lists`, a table running over two pages (one Table tag), notes, a cover move refused (no host) |
| romanization-ocr | a scanned book whose OCR layer drops every tone mark (made from an open-access book for this test): the OCR-layer check (doubtful, diacritics missing), `ocr_words` (10 misread forms in 15 places), OCR fonts, OCR text approval |
| ilokano | an untagged book: an OpenDataLoader tag tree, so the one-item list rule (15 lists) and word breaks that rely on gaps |
| ko-essay | a document written in Korean (`ko`, made for this test, #74): Hanja read in the document's language, a Japanese word in kana and English words tagged, two-byte Type0 fonts (Chrome's tagged PDF) |
| ja-tategaki | a document written in Japanese (`ja`) set vertically (made for this test, #74): kanji read in the document's language, furigana (`Ruby`, `RT`), a Korean word and an English word set sideways in a column, tagged |
| ko-hanja-scan | a scanned book in Korean with Hanja (made for this test, #74): intake's Korean OCR (frozen), which reads none of the Hanja, and the CJK page readings (#119) matched to the OCR lines on both pages, 74 OCR words rewritten (Hanja read: 0% → 96%) |

**Covered only in part:** `move_section`. teika's moves are dropped by the work-order check, and the cover moves of globalasias and migrant are refused by the executor, so none is made. The synthetic test above and `tools/reorder_case.py` cover moves that are made.

**Not covered by the regression test:**
- intake itself: frozen here; `tools/intake_cases.py` tests it on synthetic PDFs
- OCR made by intake on a real book: romanization-ocr's layer comes with the file, and ko-hanja-scan is made for the test
- a published book written mainly in Chinese, Japanese or Korean: none could be committed (2026-11-29: ScholarSpace's
  Japanese items carry no Creative Commons license, its Chinese ones are CC BY-NC-ND and untagged, and it has no Korean
  item), so ko-essay, ja-tategaki and ko-hanja-scan are made for the test (`tools/cjk_samples.py`)
- intake's own CJK handling (no CJK pack, the sampled check on 14-page scans, vertical text): intake is frozen here;
  `tools/intake_cases.py` covers it in CI, with every CJK Tesseract pack installed
- the language step's AI answers on the first nine books: their seeding runs kept no language decisions, so they replay
  with the step not run; re-seed one to add them
- math, forms and PDF 2.0

To check all the tagged samples, rerun them from saved replies before and after your change, then compare the two batches with [compare_runs.py](batch-runs.md):

```bash
FROM=v10-open AUTO=1 bash batch_api.sh before ../samples/tagged   # on main
FROM=v10-open AUTO=1 bash batch_api.sh after ../samples/tagged    # on your branch
python3 tools/compare_runs.py before after
```

`compare_runs.py` compares the reports. For the tags in the PDFs, use [compare_tags.py](files.md#toolscompare_tagspy) on the same two folders.

### When to update the baseline

The baseline is never updated automatically. A person updates it on purpose:

```bash
python3 tools/regression.py --update --reason "why the output changed"
```

This reruns the books, writes their `review.md` and `expect.json` as the new baseline, and adds the reason to `tests/baseline/UPDATES.md`. Commit the baseline changes together with the code change, so the reviewer sees both diffs side by side.

**Update** when the regression test fails, every difference is one the PR meant to make, and the always-true checks still pass. For example, a fix in `apply.py` removes a book's last PDF/UA failure. The diff then shows that veraPDF rule gone, one new entry in `apply.applied`, and the matching `review.md` lines, and nothing else.

**Do not update:**
- to make CI pass when you don't understand a difference
- in a PR that was not meant to change any output, such as a refactor
- when an always-true check fails; `--update` refuses then

In the example above, if the diff also showed two headings gone (`verify.tree_types.H2: 7 → 5`), that would be a bug, not a new baseline.

Make one update per PR, with its own reason. Don't fold several unrelated changes into one update.

**After a failed CI run:** each failed regression job uploads its run folder as the `regression-runs-<book>-py<version>` artifact. To adopt it without rerunning, download the artifact and run `python3 tools/regression.py --update --books <book> --from-dir <downloaded folder> --reason "…"` (CI runs it on Python 3.14, the baseline's version).

**After a prompt change:** the saved replies were written for one prompt version (`meta.json` → `prompt`). When `decide.py` uses a new prompt, the test replays them under the prompt they were made with (`WORKORDER_PROMPT`) and prints a note. It still checks everything the code does with an answer, but nothing the new prompt changes in the AI's answers. It stops only when that prompt's file is gone from `prompts/`. A re-seed brings the baseline up to the new prompt:

1. Run the baseline books with the new prompt. This is a paid request, about $2 for the twelve (the `workorder_v13.md` re-seed of 2026-12-02 cost $2.01); ask first. ko-hanja-scan is a single run with `OCR_LANG=kor`. ilokano and romanization-ocr are single runs (`bash run_api.sh ../samples/untagged/ilokano.pdf ilokano <label>`), the others a batch.
2. Run `python3 tools/regression.py --update --seed ../runs/batches/<label> --reason "prompt vN"` for the tagged books, and `--update --books ilokano --seed ../runs/ilokano/<label>` for ilokano (a single run folder; its `_intake/` is copied too), and the same for romanization-ocr.

`--seed` copies each book's `raw_reply` from its `record.json`.

## Keeping a paid run so it can be restored

`report.py` deletes the working files, and a run folder can be lost. To be able to restore a paid run with no new request, keep these, privately, outside `runs/`:

| Keep | Why |
|---|---|
| `record.json` | The AI's raw answers for every step, the AI's decisions and the reviewed ones apart (`workorder_ai`, `workorder`), the seal, the prompts' hashes, model, settings, versions, and every charge with its attempts |
| `_intake/intake.json` and `intake.pdf`, when there is one | The exact file the answers name objects in. OCR and auto-tagging made again can differ |
| The sha256 of the original PDF | The original itself stays where it is, unchanged, and is checked against this |
| The commit ID of the code, and the prompt files' names | Both are in the repository. The commit brings back the code that built the request |
| The exact request, for an experiment whose requests must be repeated word for word | The seal proves that a request is the same but can't rebuild it |
| What the result must hold: counts of tags, languages, alt texts, and pages of unchanged text | A restored PDF is judged on what it holds, not on being the same file: dates inside it differ |

Leave out page pictures, the digest and other files that the original, the intake result and the commit can make again. A reviewer's approval and the release records are kept as history. They are never restored onto a new run.

To restore: export the bundle from `record.json` (`--replay-to`, or `FROM=` with the record in a batch folder), and run it in a new folder with the original PDF.

## A sheet for a reader of Chinese or Japanese

`tools/export_cjk_sheet.py` makes sheets from finished runs, for a person who reads Chinese, Japanese or Korean. It is free and sends nothing. The words are in Chinese characters only, and the AI named their language with high confidence (see [Language tags](languages.md)).

`python3 tools/export_cjk_sheet.py --out ../runs/<folder> --runs <newest runs> --runs <older runs> --originals <folder of PDFs>`

- **`cjk_reader_sheet`:** every such word whose AI explanation names no printed reading.
- **`cjk_rest_sample`:** a random sample of the others (`--sample-rest 100 --seed 42`), by book. Its web page also asks whether the printed text supports the AI's explanation; the CSV can't.
- **`cjk_reader_manifest.json`:** the hashes of the runs and PDFs, the ids of the words and places, and the AI's answers. Send this file only after the reader has saved their own answers for both sheets.

Each sheet is a web page that works offline and a CSV. Neither holds an AI answer.

- **Every place is asked about.** The page shows each place of a word in its sentence, with the word marked, and a choice for that place. "More than one" and "Other" also need the languages in words. The CSV has a row for each place. With `--places 3`, a word shows three places at most. The others are listed as not shown, and the word stays unresolved (`resolved: false`).
- **The AI's answers** come from the manifest, which the reader loads into the page. "Submit and show the AI answer" works only when every place of the word has a complete answer.
- **The first complete answer never changes.** The saved file keeps it for each word, with the reader's name, the time, and whether an AI answer had been opened before it on either sheet in that browser (`blind`). Every later change is in the word's history with a name and a time. The page refuses a saved file whose answers and history don't agree.
- The reader's answers stay in the browser until they are saved to a file.

The sheets hold text of the books, so the tool refuses a folder that git would track. It also stops when a PDF isn't the one the run read, or when a word can't be found at its place.

## Reorder case

`tools/reorder_case.py` covers `move_section` on a real tag tree without an AI reply. It swaps one section with the next under a section host, in a copy of a tagged sample (hawaii3 by default: a chapter on PDF 236–239 among its sibling sections). Then it runs the pipeline with a reply that holds only the `move_section` putting it back.

It checks that:
- the audit flags the pair
- the review page's preview finds one section and its host
- `apply.py` makes the move, and logs the same section and host
- the host's sections read in the book's order again
- the preview's order is the one `apply.py` made
- verify's section check no longer flags the swapped pair, and finds nothing new

The swap is in the file the run starts from. So if the move were not made, verify would count the pair's flag as already in the original, not as new: the first check is what catches that.

`--moves 2` swaps two separate pairs (on hawaii3, PDF 236–239 and PDF 250–253), and puts both back with a reply holding a list of two moves. `apply.py` makes them in turn, and each is checked the same way against the review page's preview, chained as the page works it out.

CI runs it (one move and `--moves 2`) whenever `pipeline/` changes. Run it yourself after a change to `lib/readorder.py`, `op_move_section` or the review page's preview, for a quicker answer.

## Hand-edit case

`tools/handedit_case.py` covers a PDF edited by hand and brought back (`handedit.py`, see [Editing the PDF by hand](hand-edits.md)) on a real book. It runs the book from its saved baseline reply, exports the result, replaces one figure's image in the copy (a solid image of the same size), and brings it back for review with no AI call. Then it writes that figure's alt text by hand (`review_workorder.py --reviewer`) and applies it.

`--base original` edits the original instead and checks that the earlier decisions are carried onto it by content; with `--book ilokano` the original is untagged. With `--insert-page start|middle|end` one page is also added to the edited copy, and the case checks that the decisions tied to a page moved with their pages (#195).

It checks that:
- the import lists only that figure, and removes its alt
- the review's gap names it
- the parent's result and the edited file are unchanged, and `hand_edit` records both sha256s
- `apply.py` fails nothing, and the safety checks pass
- the new alt is in the result, while no other figure lost its alt

`--case reorder` swaps a section in the copy's tag tree, and `--case table [--edit header|scope] --book migrant` makes a table's header cell a data cell (or flips its scope). For both, import must list only that change (the reading order, or that one table), and with `--ai-check` the saved reply's verdict must reach the review page's data and never the work order.

It also prints what `apply.py` changed again on a file that already held the earlier fixes. `--out DIR` names where the runs go, relative to the folder you run the tool in; without it they go to a temporary folder, kept when a check fails. Run it after a change to `handedit.py`, `lib/handedit.py`, or an automatic step in `apply.py`. The unit tests (`tests/test_handedit.py`) do the same on a one-page PDF.

## Intake cases

`tools/intake_cases.py` builds synthetic PDFs with no book content and checks what `intake.py --plan-only` decides for each:

- an empty text object over a scan, an OCR layer, a text page
- placeholder and real tag trees
- existing OCR layers scored against their scan: one that matches, one missing the breves the scan shows (ŏ, ŭ), and one too short to score
- two printed pages side by side (two-up spreads, a vertical-OCR spread, spreads with years in the running heads) and a landscape page with one wide column, which is not a spread
- Japanese, vertical Japanese and Korean scans, and 14-page scans for the sampled CJK check

It also checks that a spread's reading order is reordered and saved, and that a scanned page in two columns is read down the left column, then the right (#227). It prints PASS, FAIL or SKIP per case, a summary line, and exits with 1 on any FAIL.

`--full` also runs the whole intake on the empty-text scan (the empty text object is removed and OCR text added; needs OCRmyPDF 17), on the two placeholder-tree cases (the old tree is set aside and OpenDataLoader makes a real one) and on the two-up spreads (read half by half); auto-tagging needs Java 11 or later. This is what tests intake itself, since the regression test reuses ilokano's frozen intake result.

### Fonts and skipped cases

Several scans are drawn with a font: the Japanese and Korean text, the breves, and the page the full empty-text case OCRs. On macOS that is Arial Unicode, on Linux Noto Sans CJK (`sudo apt install fonts-noto-cjk`); `INTAKE_CASES_FONT=/path/to/font` overrides both, and also sets the font of the Korean unit test in `test_lang.py`, so it must draw Hangul. Without such a font, PIL's default font draws no CJK and no breves, and its text is too small to OCR, so those cases are SKIPped.

The summary line counts skips separately, so a skip is never mistaken for a pass. With `--strict` (as in CI) any skip counts as a failure and the script exits with 1. The CJK cases also need Tesseract's `osd`, `jpn`, `kor`, `chi_sim` and `chi_tra` packs, each with its `_vert` pack. Two OCR-layer cases need the `script/Latin` model (`tesseract-ocr-script-latn`; see [Setup](setup.md)); without it they are SKIPped.

When an OCR-layer case fails, the script prints intake's OCR-layer test under it: the verdict, and each sample page's score or why it was not scored.

## Updating the tests

| Change | Unit tests | Regression | Intake cases |
|---|---|---|---|
| New rule or check in `lib/` | Add tests | Maybe update the baseline | — |
| Changes the output for a baseline book | — | Update the baseline (free) | — |
| New prompt version | The tests that read the current prompt | Runs as before, under the baseline's own prompt; a re-seed (a small paid run) is needed to cover the new one | — |
| Intake change, or a new OpenDataLoader version | — | Re-seed ilokano, romanization-ocr and ko-hanja-scan (small paid runs), since their frozen intake no longer matches | Update or add cases |
| Refactor with no change in behaviour | Must pass unchanged | Must pass unchanged | Must pass unchanged |

Some unit tests look for exact lines in a script's source. When a change or the formatter lays such a line out differently, update the text the test looks for.

## Code format

[Ruff](https://docs.astral.sh/ruff/formatter/) lays out all Python code the same way. Its settings are in `ruff.toml` at the repository's root: lines of up to 120 characters where the code can be wrapped, and single quotes. Its version is pinned in `pipeline/requirements-dev.txt`, because another version can lay out the same code differently.

Before a commit, run this from the repository's root:

```bash
ruff format .            # lays out the files
ruff format --check .    # changes nothing; fails when a file isn't laid out this way (CI runs this)
ruff check .             # changes nothing; fails when a lint rule finds something (CI runs this)
```

Two of Ruff's lint rules are used. Import sorting and the others are not.

- **`F`:** a name that doesn't exist, or an import or variable that nothing uses. An import that is kept for what it does says so on its line: `# noqa: F401` and the reason.
- **`B023`:** a function made inside a loop that reads the loop's variable, which may hold another value by the time the function runs. Pass the value to the function instead.

`ruff.toml` lists the older files that still break `B023`. Take a file off the list when its last case is gone, and don't add one. Tests may import and repeat the name of a pytest fixture, so `F401` and `F811` are off for them.

### Size limits

`test_code_size.py` keeps files and functions short enough to read. It counts every Python file under `pipeline/` except the tests:

| | Limit |
|---|---|
| A file | 2,500 lines |
| A function | 300 lines and 150 statements, with those of the functions inside it |

The test names the older files and functions that are longer. When one of them is within the limits, or gone, the test fails until its name is taken off, so the lists only get shorter. For anything new that is too long, split it instead of adding a name.

`.git-blame-ignore-revs` lists the commits on main that changed only the layout, so that `git blame` can name the commit that wrote a line instead. GitHub reads the file by itself. For your own clone, run this once: `git config blame.ignoreRevsFile .git-blame-ignore-revs`. A pull request that only changes the layout is added after its merge, because its commit on main has no SHA before that.

## In CI

`ci.yml`, `pdf-validation.yml` and `codeql.yml` run on every PR and on every push to main. A new push to a PR stops the run of the one before; a run on main is never stopped. For a branch without a PR, start them by hand under Actions.

- **`ci.yml`:**
  - `unit-tests.yml`, once for Python 3.13 and once for 3.14: compile check, shell syntax, `pip-audit` (once in all) and the unit tests, in two parts side by side with four workers each. `tools/shard_tests.py` works the parts out from the files in `tests/`, so a new test file needs no entry anywhere. A part that fails names the failed tests and prints the command that runs it again; one that hangs is stopped after 45 minutes
  - `validate (Python 3.13)` and `validate (Python 3.14)`: the two checks a PR needs. Each passes only when both parts passed on its version and `format-check` passed
  - `format-check`: installs the pinned ruff and runs `ruff format --check .` and `ruff check .` (see [Code format](#code-format)); a few seconds
  - a job that installs Tesseract with its CJK packs, the `script/Latin` model and `fonts-noto-cjk`, then runs the two unit tests in `test_lang.py` that the unit-test jobs skip (the Korean language stop needs Tesseract and the CJK font, the scan with no text only Tesseract), then the intake cases, then `--full` with Java 17 and OCRmyPDF 17 (installed with pipx). All three steps are blocking, and a skip fails each of them (the intake cases run with `--strict`), so a missing tool fails the job
- **`pdf-validation.yml`, only when `pipeline/`, `prompts/` or `samples/` change:**
  - the existing veraPDF audit of one sample
  - a `regression` job per book on Python 3.14 (12 jobs in parallel, with Java 17 and veraPDF 1.30.3) that runs `tools/regression.py --books <book>`, and uploads the run folders when it fails (`regression-runs-<book>-py<version>`)
  - a `reorder-case` job on Python 3.14 (no Java, no veraPDF) that runs `tools/reorder_case.py` on hawaii3, once with one move and once with `--moves 2` (about 3 minutes each), and uploads both folders when either fails (`reorder-case`)
- **`docs.yml`, on every PR:** `docs-check` (a change to `pipeline/` or `prompts/` needs a change to `docs/`, unless the PR has the `no-docs-needed` label) and `link-check` (lychee over `README.md`, `docs/` and `notes/`, anchors included).
- **`docs-dispatch.yml`, on a push to `docs/` on main:** asks the site repository to build and deploy the docs again.
- **`codeql.yml`** (also weekly) and **`dependency-review.yml`** (every PR): GitHub's code scanning and its check of new dependencies.

## Writing the docs

A pull request that changes `pipeline/` or `prompts/` must also change `docs/`, unless it has the `no-docs-needed` label. The links in `README.md`, `docs/` and `notes/` are checked in CI. The README is a short overview; `docs/` is the full reference, so a fact the two share must say the same thing in both. When they differ, check the code.

When you write or change a page:

- Open it with one to three sentences on what the page is for and who it is for, before the first heading, table or code block.
- Keep paragraphs to about 80 words. Split a long one, or turn a run of facts into a list.
- Keep table cells to about 60 words. Put the rest in a section below the table and link to it from the cell.
- Lead with what a user sees and does. Put internals (`record.json` keys, modules, internal flags, calibration figures) in a `## For developers` section at the end of the page.
- Don't cite internal decision codes (such as R17 or D3) or name people. Link the issue (`#88`) when the history matters.
- Say "the AI" for what writes the work order. Say "model" only when choosing or naming one (`MODEL=`, [Models](models.md)), and "Claude" only for what applies to Claude alone, such as the dollar limits.
- Say "PDF" for what the pipeline works on, and "the original" only to contrast it with the result. Say "book" only in a quoted app label or for the printed publication itself. Say "reviewer" for the person who checks the AI's decisions, and "library staff" when the app's users are meant.
- Quote words the app shows exactly as it shows them (Title Case labels).
- Don't cite the sponsor checklist's step numbers: say what the step does. Record coverage in `notes/checklist-coverage.md` instead.
- Name the open-access sample books in `samples/README.md` freely. Don't name the old non-open-source samples: for a measurement made on one, say "an earlier test book". Published works used as test material may be named under "For developers" when a result needs them (as in [OCR words](ocr-words.md#results-on-test-books)).
- Add a term the pages use without explaining it to the [Glossary](glossary.md).
- Give a new page a `parent:` in its front matter: one of `Get started`, `Review and ship`, `How it works` or `For developers` (#112). Its `nav_order` is a whole number within that group. Add it to the group page's list and to "Where to go next" in [Overview](index.md#where-to-go-next) too. A page without a parent shows at the top level of the sidebar, beside Troubleshooting and Glossary.
- A page can also sit one level lower, under a page in a group, as the parts of [Reviewing the work order](review-step.md) do (#115). Its `parent:` is that page's title and its `grand_parent:` the group, and its `nav_order` is a whole number among its siblings. List it on its parent page only, not on the group page or in "Where to go next". The parent page has `has_children: true` and `has_toc: false`, and opens with its own list of its parts.
- `test_docs_rules.py` checks the diagram, the parents, the group lists, the checklist numbers and the links between pages, so `bash tools/repotests.sh tests/test_docs_rules.py` catches them before CI does.
- Moving a section to another page breaks every `page.md#section` link to it, because the site cannot redirect an anchor. Update the links in the same pull request; the link check follows anchors. A link to the docs site from the code (such as the review page's "How to fix it by hand") is pinned by `test_links_to_the_docs_site_land_on_a_section`.
- The pipeline diagram is a short text diagram in a code block: each step with a few words beside it, and lines of 46 characters or less so it fits a phone screen. The full explanations belong on the docs pages, not in the diagram. It is in both `README.md` and [Overview](index.md#how-it-works): change the two together so they stay identical.
