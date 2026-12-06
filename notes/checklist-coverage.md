# Checklist coverage

This table tracks which steps of the sponsor's PDF remediation checklist the pipeline handles. The checklist itself is the sponsor's document and is not in the repository; the step numbers and names below are its own. It is for the team and the sponsor. The published docs in `docs/` describe what the pipeline does in plain words and don't cite checklist numbers, so this is the one place the numbers are kept.

The pipeline remediates the PDF itself: it doesn't build a separate document model or write HTML, so the checklist's HTML and document-model steps are marked "Not yet".

**Status:**
- **Done:** the pipeline does this step.
- **Partly:** it does some of the step, as the note says.
- **Not yet:** not built.

The first version was built on 2026-11-11 from the checklist numbers the docs cited before #22; every row was checked against the code on 2026-12-06 (#202). Update a row in the same PR as the change that moves it.

| # | Step | Status | Where it is handled |
|---|---|---|---|
| 1.1 | Flag documents containing personal information | Not yet | The app doesn't ask yet ([The app](../docs/app.md)) |
| 1.2 | Check whether the existing text layer is usable | Done | Intake's text-layer test and OCR-layer check ([Intake](../docs/intake.md)) |
| 2.1 | Rasterise each page | Done | OCRmyPDF, in intake |
| 2.2 | Deskew, despeckle, threshold | Not yet | [Intake](../docs/intake.md), "Not done yet" |
| 3.1 | Detect and read text lines (OCR) | Done | OCRmyPDF and Tesseract, in intake. The AI reads whole scanned pages that are mostly Hawaiian or hold CJK text, attached as spoken text (`read_pages.py`, `lib/cjkocr.py`, #119; [CJK OCR](../docs/cjk-ocr.md)). A reviewer can correct a page's text beside its image, attached as spoken text (#210, #215, [The OCR text](../docs/review-ocr.md#correcting-a-pages-text)): to confirm with the sponsor that a person's correction meets this step's human-review rule |
| 3.2 | Re-read low-confidence lines at higher resolution | Not yet | Not by line confidence ([Intake](../docs/intake.md), "Not done yet"). Close to it: the AI re-reads whole Hawaiian and CJK pages (`read_pages.py`), and after a hand edit a reviewer can ask for a page to be read again from a sharper picture (#179) |
| 3.3 | Rejoin words hyphenated at line ends | Done | The executor joins each word broken at a line end with a spoken text over both halves (#176, [Words broken by a hyphen at a line end](../docs/work-order.md#words-broken-by-a-hyphen-at-a-line-end)). Close to it, not a checklist step: a word the publisher split with a marked space inside a line is joined the same way (#177, [Words split by a marked space inside a line](../docs/work-order.md#words-split-by-a-marked-space-inside-a-line)) |
| 3.4 | Restore missing spaces after punctuation | Done | Intake's word-break check |
| 3.5 | Detect superscript citation markers | Partly | A note number that links to its note is tagged as a reference to it, and the AI's note styles become Note tags (`apply.py`). Superscript markers without a link are not found |
| 3.6 | Map characters the output font lacks | Done | Intake's private-use characters; font-map corrections in `apply.py`; `verify.py` checks ([Work order](../docs/work-order.md)) |
| 3.7 | Detect document language | Done | Intake's OCR language; the document language in the work order; words and passages in other languages from the language step (`name_languages.py`, #118, [Language tags](../docs/languages.md)) |
| 4.1 | Find column gutter and column edges | Partly | Intake finds two printed pages on one PDF page |
| 4.2 | Mark running heads and page numbers by position | Done | Auto-tagger; band rules in `apply.py` ([Work order](../docs/work-order.md)) |
| 4.3 | Confirm running heads by repetition across pages | Done | The audit lists text at page tops and bottoms that repeats on 3 or more pages (`audit.py`); the AI's text rules hide it, applied in `apply.py` |
| 4.4 | Measure ink weight and type size per line | Partly | The audit gives each heading and heading-like line its type size and bold share (bold read from the font name, not the ink), against the body size. Not every line |
| 5.1 | Find figures the PDF declares as images | Done | Audit figure crops; intake marks a whole-page scan image as decoration |
| 5.2 | Find figures from non-text ink | Partly | Whole untagged pages that hold a drawing become page figures (`audit.py`). Drawings on tagged pages are not found |
| 5.3 | Reject ruled boxes and borders as figures | Done | The executor marks untagged rules, borders and boxes as decoration (`apply.py` `fix_paths`); the AI can mark a Figure tag as decoration |
| 5.4 | Absorb chart labels into their figure | Done | The AI's in-figure rule hides a chart's labels when they lie inside a Figure whose alt text covers them; refused otherwise (`apply.py`) |
| 5.5 | Attach captions | Done | The AI names the caption style (`captions`); the executor ties each caption to its figure (`apply.py` `tie_caption`) |
| 5.6 | Detect tables | Partly | Auto-tagger (OpenDataLoader, local mode); hybrid mode not yet. The AI's reading of each table is tried on its real cells before it is applied (`lib/workorder_check.py`, #82) |
| 5.7 | Build table rows, columns, cells | Partly | As 5.6 |
| 5.8 | Handle spanning and nested cells | Partly | Spanning cells get their headers by id (`lib/tablegrid.py`, #82); a table inside a table not yet |
| 5.9 | Decide header rows and columns | Done | The AI's table headers, applied through `lib/tablegrid.py` and checked on the real cells (#82) |
| 5.10 | Identify asides, sidebars, adverts | Not yet | Not found; the AI cannot tag an aside |
| 5.11 | Declare regions detection misses | Partly | Whole-page figures (`page_figures`) and the AI retyping a tag to Figure. Other missed regions are deferred to a person |
| 6.1 | Split pages into full-width and multi-column bands | Partly | Intake reorders spreads by half |
| 6.2 | Order blocks within each band | Partly | As 6.1 |
| 6.3 | Detect side-by-side blocks within a column | Not yet | The auto-tagger's blocks are used as found |
| 6.4 | Flag pages whose order is ambiguous | Done | The audit flags sections read out of their printed place (`lib/readorder.py`); after a hand edit, pages whose order changed go to the AI's check (`handedit_check.py`, #103) |
| 6.5 | Resolve order on flagged pages | Done | The AI's section moves (`move_section`), and its reading-order check after a hand edit (#103), both checked by the reviewer |
| 7.1 | Identify the document title | Done | Title in the work order |
| 7.2 | Detect headings | Partly | Auto-tagger for untagged PDFs; the AI retypes tags |
| 7.3 | Merge headings wrapped over two lines | Partly | The AI's style merges (`merges`) fold a label or a second line into its heading; by style, not one heading at a time |
| 7.4 | Assign heading levels | Done | The AI's heading levels in the work order |
| 7.5 | Detect lists and list items | Partly | Auto-tagger; list rule (`lib/listrule.py`) |
| 7.6 | Join lines into paragraphs | Partly | Auto-tagger only |
| 7.7 | Correct roles the steps above got wrong | Done | Review page ([Reviewing the work order](../docs/review-step.md)); hand edits |
| 8.1 | Decide decorative vs informative | Done | The AI's decoration decisions |
| 8.2 | Draft alt text and long description | Done | The AI's alt text; intake removes the auto-tagger's placeholder alt text; after a hand edit, the AI's alt text for changed figures (`handedit_check.py`, #100, #179) |
| 8.3 | Review and approve each description | Done | Review page; release evaluation ([Accessibility evaluation and release](../docs/release.md)) |
| 9.1 | Assemble one document model | Not yet | The pipeline edits the PDF directly |
| 9.2 | Record provenance and review status per element | Partly | `record.json` keeps the AI's work order, the model and the prompt (`ai_call`) and who reviewed it (`review.workorder.reviewer`) |
| 9.3 | Check every human correction still attaches to an element | Done | Earlier decisions are matched to elements again after a hand edit (`lib/carryover.py`, `lib/pagemap.py`, #105, #195); those that no longer attach are listed for the reviewer |
| 10.1 | Emit semantic HTML | Not yet | |
| 10.2 | Export figure images alongside the HTML | Not yet | |
| 10.3 | Rebuild PDF pages as image artifacts | Done | OCRmyPDF, for scanned pages |
| 10.4 | Add an invisible text layer with a Unicode-mapped font | Done | OCRmyPDF, for scanned pages |
| 10.5 | Build the PDF structure tree and tags | Done | Auto-tagger in intake; placeholder tag trees are retagged |
| 10.6 | Set title and language metadata | Done | Work order (PDF only) |
| 10.7 | Reflowable tagged PDF | Not yet | |
| 10.8 | DOCX or EPUB output | Not yet | |
| 11.1 | Score text against a hand-corrected reference | Not yet | [Intake](../docs/intake.md), "Not done yet" |
| 11.2 | Run automated checkers | Partly | veraPDF on every run ([Verification with veraPDF](../docs/verapdf.md)); PAC in the release evaluation; no HTML, so no axe-core |
| 11.3 | Screen-reader task test with real users | Not yet | The release evaluation is a staff check ([Accessibility evaluation and release](../docs/release.md)) |
| 11.4 | Time the whole job vs remediating by hand | Partly | Each run's time is recorded (`timing_seconds` in `record.json`); no comparison with remediating by hand |
| 11.5 | Track cost and runtime | Done | Cost per page in batch summaries; cost and timing in `record.json` |
| 11.6 | Process many documents in one run | Done | [Batch runs](../docs/batch-runs.md) |

The three AI rules:

1. **The AI never writes the document's text.** The AI's spoken text (ActualText) must match the print, or it is refused ([Work order](../docs/work-order.md)). The AI's readings of scanned pages are attached only as spoken text, never as the page's text: CJK pages that don't match the OCR well enough wait for a reader's approval ([CJK OCR](../docs/cjk-ocr.md)), a person's correction of a page takes the place of the AI's reading, and a PDF can't be Ready to Ship until its OCR text is approved ([The OCR text](../docs/review-ocr.md)).
2. **A person reviews AI output before it ships.** Done: the review step and the release evaluation. `record.json` stores the model and the prompt (`ai_call`) and the reviewer (`review.workorder.reviewer`); the page readings, the language step and the hand-edit check each keep their own run file.
3. **Documents with personal information never go to a cloud API.** Not yet: depends on 1.1. Every request asks the provider not to keep the data (`data_collection: deny`), which is not the same thing.
