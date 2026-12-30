---
title: OCR words
parent: How it works
nav_order: 2
---

# OCR words in scanned PDFs

OCR engines read letters they don't know as look-alikes. In romanized Pali, Sanskrit and Japanese this is constant: ā and ū become "ii" (*nibbāna* → `nibbiina`, *rūpa* → `riipa`), ṇḍ becomes `t;l¢`, ü becomes "ii" (`Miiller`). A screen reader then says the wrong word, and copying gives it.

This page explains how the pipeline finds such misread words in a scanned PDF, has the AI read them from the page image, and corrects the hidden OCR text, and what a reviewer checks. It also covers Hawaiian, where pages can be read whole. Internals and test results are at the end, under [For developers](#for-developers).

## How misread words are fixed

1. **The audit lists suspect words.** In a scanned PDF (the producer says OCR, or most pages are full-page images), `audit.py` lists every distinct word form that looks misread, most frequent first, with no limit on how many. A form looks misread when it has `ii` inside a word, `;` `¢` `£` between letters, or a quote mark standing for an ʻokina (see [Hawaiian](#hawaiian)). Words whose only such mark is the ʻokina they begin with come after the others.
2. **The AI reads them from the scan.** Each form is cropped once from the page image, and placed on numbered **word sheets** sent with the work-order request. The AI returns the word exactly as printed, for the forms whose letters differ. Forms the OCR read correctly (`Hawaii`) are left out.
3. **Unlikely readings are dropped.** A reading that isn't one word, is the same as the OCR text, adds punctuation the OCR text doesn't have, or is too different from it to be a misreading is not used.
4. **Each place the form appears gets the printed spelling**, also where the OCR program drew the word in several pieces. The hidden OCR text is rewritten where it can be (see [Rewriting the OCR text](#rewriting-the-ocr-text)), so search, copying and every screen reader get the printed spelling. The page image is unchanged. Places on running heads and other text hidden from screen readers are left as they are.
5. **A reviewer checks.** `review.md` lists every respelled form with its first pages, to check against the scan. A form that could not be corrected in every place is listed with the pages that are left ("corrected in 33 of 89 places"), in `review.md`, on the word's card on the review page, and in "What Needs a Person". With `REVIEW=1`, the reviewer can also add readings on the review page.

**Cost:** about 1,400 input tokens per sheet (31 words), and about 37 output tokens per word, reasoning included. One earlier test book (648 forms, 21 sheets) cost $0.51 in all, against $0.19–0.24 for PDFs with no OCR words.

**When sheets don't fit.** Word sheets share the first request's 100 images and 20 MB with the figure images (see [Files](files.md)). When the figures and sheets together don't fit, the sheets are reserved first and the figures that don't fit go to figure requests, so every sheet is read.

When the sheets alone don't fit into the first request (its 100 images, its size, or what it may cost, `MAX_USD`), the rest go to additional requests of up to 700 forms each (#227, see [Files](files.md)). The most frequent forms stay in the first request. If such a request fails twice, the words on its sheets are not read by the AI, and a deferral and `review.md` list them for a reviewer.

## What OCR words fix, and what they only report

`ocr_words` fixes **look-alike junk**: a word whose marked letters the OCR read as other characters (`nibbiina`,
`t;l¢`, `Hawai‘i`). The junk makes the word a suspect, and one reading suits every place the form appears.

It doesn't fix **dropped marks**: a word that only lost its accents (`chī` → `chi`, `Māui` → `Maui`) looks like an ordinary
word, so it is never picked (`ocrwords.suspect`). On purpose: one reading is applied to every place of a form, and `chi`
can be chī, chí, chǐ or chì.

Those are **reported** instead (#71). When intake's test of an existing OCR layer finds the page images showing accent
marks the layer lacks (`ocr_layer_test.diacritics`), review.md's "OCR text reviewed by a person" row and the review
page's OCR Text section say how many are missing, and on how many of the sample pages (romanization-ocr: all 222 found on the 6
sample pages). The reviewer corrects the text before approving it:

- **Have the AI read the pages whole** ([below](#pages-read-whole)): a reading per place, so each `chi` gets its own
  marks. By default only mostly-Hawaiian pages are read; `PAGE_READS=all` reads every scanned page with text, paid (about
  3–4 cents a dense page). The app's runs never use `PAGE_READS=all`. Not yet measured on tone-marked romanization.
- **Or record Not Approved**, or **Sent to a Language Reader**, until the text is corrected another way, such as by hand
  ([Editing the PDF by hand](hand-edits.md)).

## Hawaiian

Tesseract has no Hawaiian model, so intake OCRs a Hawaiian scan with `eng`. On clean type it turned every ʻokina (U+02BB) into `‘` (U+2018), and lost every kahakō: dropped (`Kalākaua` → `Kalakaua`, `Māui` → `Maui`) or misread (`ʻōlelo` → `‘dlelo`, `ʻāina` → `‘Gina`). Older OCR layers (Acrobat 8) show the same.

- **An ʻokina read as a quote mark** inside a word of Hawaiian shape is a suspect, so the AI reads it from the scan. Hawaiian shape means only Hawaiian letters, ending in a vowel: `Hawai‘i`, `Moloka‘i`, `Lili‘uokalani`. English words with an apostrophe are not suspects (`don't`, `O'Brien`): they have letters Hawaiian doesn't, or end in a consonant. The readings filter keeps a reading that only adds an ʻokina or kahakō.
- **An ʻokina at the start of a word** (`'Ohana`, `‘Ulu`) looks like an opening quotation mark, so the word is listed only when all of this holds:
  - The mark stands right before the first letter, the word has Hawaiian shape, and it begins with a vowel.
  - Its first part is not in the English word list: `'one` and `'One-sided` stay as they are. So does a Hawaiian word that is spelled like an English one (`'Ape`).
  - No closing single quotation mark ends the word or one of the next 5 words on its line: `'aloha'` and `'Alana Kealoha'` are quotations. The mark of a possessive (`Keola's`) closes nothing.
  - These words come after all the others in the list, so the others keep their numbers. The picture shows the first place with the mark. `count` covers every place of the word, with and without the mark.
- **An ʻokina at the start of a reading is written only over a mark.** It takes the place of the quote mark in front of the word (`'Olena` → `ʻOlena`). Where the OCR text has no mark there, no ʻokina is added, and the rest of the reading is written: with the reading `ʻOʻopu`, a place that the OCR read `O'opu` becomes `Oʻopu`. The same holds for possessives, words with a note number, words read place by place, and readings that a person typed.
  - The page may still print an ʻokina that the OCR dropped. "What Needs a Person" lists these places with their pages ("OCR word forms not corrected in every place, where the ʻokina at the start was left out"), and the word's card counts them. A person can add the ʻokina with "Correct the text" on that page.
  - Each place is counted once, by what became of it. A place that got the rest of the reading is "corrected except for the ʻokina" (`aina` read as `ʻāina` becomes `āina`). A place where nothing else differs is "without the ʻokina" (`Olena` read as `ʻOlena` stays). Only a place with the whole reading counts as given its printed spelling.
  - The reason is said too: the OCR text has no mark there, or the mark there opens a quotation and was kept.
  - A word that was listed for the mark in front of it keeps that mark where it opens a quotation.
- **One character for the ʻokina.** A reading with `‘`, `’`, `'` or a backquote where Hawaiian has an ʻokina is taken with `ʻ` (U+02BB), so search finds every place (#227). Possessives and contractions keep their apostrophe (`Hawaiʻi's`, `don't`), and the saved answer itself is never changed.
  - A quote mark in front of the first letter counts only when the OCR text has a mark at every place of the word. In `‘Oʻahu is an island’` it is a quotation mark, so it is left out of the reading, and `validation.json` says so.
  - A spelling that a person typed on the review page stays as typed.
- **Forms printed in two ways are read place by place** (#227). A book can print `Hawaii` in an old title and `Hawaiʻi` in its own text, and the OCR writes both `Hawaii`. For every form with "awaii" in it, the AI also gets a crop of each place, with `of` (the form), its page and which one on the page it is. A place's reading holds for that place alone, and the form's reading for the places that are not listed.
  - **A place without a usable reading keeps its OCR text,** also when its form has a reading: the print may spell it another way there. This holds when the AI left the place out, when its answer didn't fit the word, and when its picture was not sent. The work order says why (`unread`), and `review.md` lists these places for a person ("OCR words left with their OCR spelling in single places").
  - **A place that can't be found again** gets no reading, and no other word on that page with the same text gets the form's reading, because it may be that place. `review.md` names the page.
  - At most 60 places a book. A form that would go past that keeps its OCR text everywhere, because the AI saw only its first place. `review.md` names it with the AI's reading ("OCR words left with their OCR spelling, because they have too many places to read one by one"). A person can still give it one reading on the review page. A shorter form that would be read inside it (`Hawaii` in `Hawaii's`) gets no form reading either. In an answer to a prompt before v20, such a form keeps its one reading.
  - The places come after the list of forms, whose numbers don't change, so an earlier answer still applies as it is.
  - Their crops go into the first request, after those of the forms. When the book's figures need a later request anyway, some more figures move there to make room. No request is added for the places alone: without room, each keeps its OCR text, and `review.md` says so.
  - On a page that is also [read whole](#pages-read-whole), the page's reading stands. Where it left the OCR's word as it was, the place's own reading is written. When the two readings differ, or can't be compared, `review.md` names the place for a person ("OCR words that the AI read in two ways").
  - A saved answer is used again only for the same places: the same form, page, number on the page and position. When one has moved, or their pictures have changed, the readings of the places aren't used, and `validation.json` says why.
  - `review.md` counts the corrected places apart from those of the forms. It lists each place that reads otherwise than its form with its page, which one on the page it is, and what became of it.
  - The review page has a card for each place that reads otherwise than its form or has no reading. A place with the same reading has none: it follows what a person decides about the form.
  - `verify.py` compares what a screen reader hears at each logged place with what the log says, whether the OCR text was rewritten or only spoken text was added. A page where the correction stands at another word than the one that was read counts as a page whose text changed. `ocr_places` in `verify.json` gives the number of logged places (`logged`), those that differ (`wrong`) and those that can't be told (`not_told`). The last ones get a row for a person in `review.md`: "OCR words: each corrected where the scan was read".
- **A dropped kahakō is not an OCR word.** It leaves a normal-looking word, and in Hawaiian the same letters can be two words (`na` / `nā`, `ʻaina` meal / `ʻāina` land). One reading is applied to every occurrence of a form, so it would be wrong wherever the other word is printed. Pages that are mostly Hawaiian can instead be [read whole](#pages-read-whole), which gives a reading per place.
- **Older orthography** (19th-century texts with neither mark) prints no ʻokina or kahakō, so the AI finds nothing to change there.

A born-digital Hawaiian text layer keeps both marks: one test book had 10,097 ʻokina as U+02BB, and 7,234 kahakō.

**Words with no reading** (#227). When the AI gives no usable reading of a word it was sent, the word keeps the OCR's spelling.
Either no different reading was given (the OCR may be right, or the print may be unreadable: the AI leaves out both), or a reading was
given but not used, because it differs too much from the OCR text. `review.md` counts the two apart.
`review.md` says how many forms have none and names the ten most frequent, with their places and first pages (#224). On the
review page, "Show them" in the OCR Text section opens **Add a Decision** on all of them, the most frequent first, each with
how often it stands in the book, so a person can add the readings that matter most. If the language step then leaves it out as OCR damage, it is listed for a person: see [OCR words with no reading](languages.md#dictionaries-catalogs-and-floras-162).

## Pages read whole

Scanned pages with Chinese, Japanese or Korean text are read whole by the same step, with their own prompt and model, and matched to the OCR's lines: see [CJK OCR](cjk-ocr.md).

On a page that is mostly Hawaiian, the word sheets can't fix most errors: the ʻokina is dropped as often as it becomes a quote mark, and a dropped kahakō leaves a normal word. In one 93-page Hawaiian book, rendered and OCR'd with intake's settings (`eng`), none of the 14,417 words with an ʻokina or kahakō came out right. 62% of all its words share their letters with a differently marked word (`ʻo` / `o`, `ʻia` / `ia`, `no` / `nō`). So such pages are read whole.

It is on by default in `run_api.sh`; `PAGE_READS=off` turns it off. In the app, the estimate includes it and Spend sends it. Command-line batches leave it off unless `PAGE_READS=1`.

1. **Which pages.** `audit.py` lists the scanned pages where at least half the words of 4+ letters have Hawaiian shape. Short words such as *he* and *no* have it in English too.
   - Hawaiian-language PDFs have nearly every page listed; English PDFs about Hawaiʻi, with a few names a page, have none (*hawaii3*: 1 of 279 pages over half). The work-order request never sees this list.
   - Other Pacific languages pass the shape test too (Māori, Marquesan, Rapa Nui), so a page is left out when 10% or more of its words (2+ letters) are outside the English list and use a letter Hawaiian lacks (*te*, *whare*, *fiefia*; marks are folded first, so a kahakō read as *ä* counts as *a*).
   - On a real Hawaiian scan (*No ka Hooulu Ana i ke Kalo*, 1911, OCR'd by intake) such words are 0.4–3.9% of each page (OCR misreadings such as *rnaikai*); in other Pacific languages they are 22–70%.
   - Hawaiian text full of loanwords spelled with such letters (*Iesu Kristo*, *Sabati*) is ruled out too, at both levels: the safe direction, since those lines and pages simply keep the document's language.
2. **The reading.** `read_pages.py` sends each page image in its own request, asking for a transcription exactly as printed: the ʻokina as U+02BB, a kahakō only where the page prints one, and never a modern spelling the page doesn't show.
   - It prints the Expected Cost and the Max Estimated Cost (a dense page cost about 3–4 cents with Sonnet 5.5), refuses over `PAGE_READS_MAX_USD` (default 25) or the credit, and asks first unless `AUTO=1`. What it costs counts as this PDF's money (see [What a run may cost](options.md#what-a-run-may-cost)).
   - A page read before in this run from the same page image is kept at no cost, whichever model read it and also when the prompt has changed since. A changed page image is read again, and so is a page now listed as CJK that wasn't before (or the reverse). Only the rest is sent: to the model named (`MODEL=`, or `PAGE_READS_CJK_MODEL=` for CJK pages), else to the one that read the last finished page. With two models, each page's entry names its own, and the record names both (`model` and `earlier_models`); it does the same with an earlier prompt (`prompt_sha256` and `earlier_prompts`). To have every page read by the other model, or with the new prompt, start a new run.
   - Pages are read up to `AI_PARALLEL` at a time (default 16; `AI_PARALLEL=1` one after another, in order; see [Options](options.md#model-and-cost)), and kept in page order (#135 (parallel requests)).
   - A page that fails (an error from OpenRouter, no connection, no reply in time, a reply that breaks off or can't be read) is sent once more, 60 s after "too many requests" (429) and 20 s after anything else. No reply in time, one that breaks off or can't be read, or a server error (5xx) may have been charged: it counts at its worst case toward the limits, never as money spent. No connection, or a request that OpenRouter refused (an error code such as 402 or 429), counts as free, unless the error reply reports usage or a cost: that charge is counted.
   - A reply cut off at the output limit (8,000 tokens) is sent once more with twice the room (16,000, never past the model's own output limit; with no more room to give, it isn't sent again).
   - Each retry is sent only when its worst case fits the page readings' limit (`PAGE_READS_MAX_USD`), the PDF's (`BOOK_MAX_USD`, with what the PDF has spent) and the credit, checked and reserved in one step; otherwise the record says which limit had no room. A page is never charged more than twice.
   - `page_reads_run.json` (a working file; `record.json` keeps its summary as `page_reads`) keeps one finished entry per page, so the work order never gets a page twice: its last reply, when it was sent and finished (`sent_at`, `finished_at`), `cost_usd` with both calls' costs, and `cut_off_retry` when it was sent with twice the room. A reply still cut off is not used, and the page is listed for the reviewer.
   - **An interruption** (Ctrl+C in a terminal run of `run_api.sh`, `batch_api.sh` or `read_pages.py`, or an error while pages are out) sends nothing more: no waiting page starts, and the step does not wait for the pages already sent. Those may still be charged. Each is kept under `stopped_in_flight` at its worst case, since its charge isn't known, and counts toward the PDF's limit, never as money spent. For a page stopped during its second try, what the first try cost is known (`paid_usd`): it counts as money spent, beside the second try's worst case. So an interruption can cost what the pages already sent cost, at most their worst cases. review.md's run line names any such worst case apart from the cost.
3. **Each place.** `apply.py` pairs the page's OCR words with the reading's words in order. An OCR word whose reading differs only by its marks (ʻokina, kahakō) gets the reading at that place. A word the OCR split or joined, or garbled too far, stays as the OCR read it. The word's OCR text is then rewritten to the reading; the page image is unchanged. The rules are in [Pairing a page with its reading](#pairing-a-page-with-its-reading).
4. **A reviewer checks.** The report lists every page read, with its changes, and a CHECK row. AI text is a draft until a reviewer who reads Hawaiian has compared each page with the scan (a decision by the sponsor, #49). The review page shows each reading as a card, and a finished book's review has a place to record that comparison: [Pages in Hawaiian](review-ocr.md#pages-in-hawaiian).

On 5 pages of one Hawaiian book, the readings got 1,256 of 1,258 words with marks right (one ʻokina missed; `hoʻi no` read as one word), and added no mark to any of the 2,547 words without one that it paired. On a page printed without ʻokina or kahakō, the reading added none, and kept the printed `ma'u`. Pages in older spelling need no date rule: the reading follows the print. Results on more test books are under [Results on test books](#results-on-test-books).

## Rewriting the OCR text

The project leads agreed that the hidden OCR text may be rewritten where it is misspelled (#49). The word's own hidden text is rewritten, whichever program made the OCR layer (#224): in an OCRmyPDF layer with its own font, in any other with a blank font that carries the new letters and draws nothing. Search, copying, selection and screen readers that read the PDF's text then get the printed spelling. A reviewer's correction of a page's OCR text ([OCR text review](review-ocr.md), #215) is written the same way, with the same checks, and a page whose OCR text changed since the correction is deferred; a word the OCR missed is written into the gap OCR left for it on the line, where there is one. Chrome's reader (PDFium), macOS Preview and Adobe Acrobat on macOS are tested; NVDA, JAWS and Adobe Acrobat on Windows are not yet tested ([Tested so far](review-ocr.md#tested-so-far)).

Text the page shows, and the few places whose letters can't be followed to what draws them, are wrapped in ActualText instead. Chrome reads ActualText, but it isn't reliable over an OCR layer:
- Acrobat's Read Out Loud skipped, and its selection jumped over, every word wrapped this way on an OCRmyPDF page (#49). On another program's layer, where the OCR had drawn a word in two pieces, at most its last sound was heard (#224).
- Apple's PDFKit ignores ActualText, so Preview, and VoiceOver reading a PDF in Preview, give the OCR spelling.

That is why the OCR text itself is rewritten where it can be.

One ActualText over OCR text is of another kind: the soft hyphen on the hyphen of a word broken at a line end ([Broken words on scanned pages](work-order.md#broken-words-on-scanned-pages)). It is on the hyphen alone, never on a word, and no OCR text is changed by it, so an approval of the OCR text still holds. How screen readers treat it on a scanned page hasn't been tested yet.

The page image is unchanged, so `verify.py`'s pixel check holds, and its text check allows exactly the logged rewrites. On the four rendered test books, every changed word was rewritten, the pages render the same, veraPDF passes, and word positions move by under 2 points at a word's end.

## For developers

### Finding the words

- The rules are in `lib/ocrwords.py`. Words are split where a reader hears a break: at a space character, and also at a gap between glyphs (the rule `gaptext.py` uses for the digest), since some OCR layers draw each word apart with no space character between them.
- Word sheets are PNG, sent at full size: a macron is a few pixels. They go in the first request after the figure images. The AI returns `ocr_words`: the id and the word exactly as printed.
- About 11 of the 37 output tokens per word are the reading itself; the output limit allows 45.
- With `FIGURE_PASSES=off`, sheets that have no room beside the figures go to additional requests, which that setting doesn't turn off.

### The readings filter

`decide.py` drops a reading that isn't one word, is the same as the OCR text, or is too different from it. After removing diacritics, the edits from the OCR text to the reading may not pass a third of the reading's length, or 2 edits for a short word (`lib/workorder_check.py`, which `decide.py` and the review page both use). Changing or dropping a character OCR produces from unknown letters (`i l 1 J ; : t f z` …) counts a quarter.

**A reading can't add punctuation** (#224). A reading with more punctuation marks than the OCR word has marks is dropped: `viida` read as `vada.`, `coop` as `co-op`, `dont` as `don't`. The same check (`ocrwords.added_marks`) runs on the AI's reply, on what a person types on the word's card, on [pages read whole](#pages-read-whole), and once more in `apply.py`.

- One mark may stand for another: an apostrophe or a dash of another kind, or a printed mark where the OCR has junk (`;`, `¢`).
- An ʻokina is a letter: `ʻ` (U+02BB) anywhere, and `‘` (U+2018) before a vowel. `'` and `’` always count as marks. Romanization's `ʼ ʾ ʿ` and combining marks are letters too. An OCR apostrophe that an ʻokina took the place of makes no room for another mark: `Koke'e` read as `Kōkeʻe.` is dropped.
- A mark the page prints and the OCR missed is added with "Correct the text" on that page (see [Correcting a page's text](review-ocr.md#correcting-a-pages-text)), where a person types what the page shows. This check doesn't apply there.
- **Limits:** one mark can still replace another (`a;b` read as `a.b`), and `‘` before a vowel can also be an opening quotation mark. The word's card shows both spellings to the reviewer.

On an earlier test book (a scanned book on Buddhism), this kept all 593 readings and let through 12 of 570 deliberately mismatched pairs. So the review's table is still checked by the reviewer.

### Reused replies and fingerprints

The AI answers by id, and an id is a word's place in the audit's list. When a saved reply is reused (`REPLY=`, `FROM=`, the regression test) and the audit now lists different words (because the detection rules changed), the same ids name other words.

So `decide.py` records a fingerprint of the list it sent (`run.ocr_words.fingerprint`), and, from 2026-10-27, the list itself (`run.ocr_words.list`, id → form). `FROM=` and `tools/regression.py --seed` carry the fingerprint, the number of forms and the list with the saved reply. A run that itself reused a reply passes on what it was given, never the list it was replayed against.

The readings of a reused reply are used only when its fingerprint matches today's list. Otherwise they are dropped instead of applied to the wrong words:
- They are recorded in `validation_dropped`, and explained in review.md's OCR-words sentence and its CHECK row.
- They are not filed as a deferral by the AI (the AI did not defer them), so "Needs a person" counts this once, as the row. A new AI request reads the words. (Forms that were read but not found or not corrected in every place count once too, as the pipeline's items: see [What "needs a person" counts](output-files.md#what-needs-a-person-counts).)
- That covers a different fingerprint, a different number of forms, and a reply saved before fingerprints existed, whose ids cannot be checked at all. That last case used to be applied as "not checked": a replay of one test book's 2026-10-20 reply after the detection changes put 21 readings on the wrong words.

`review.md` then says how many forms the reply read (the list when it was written), not how many the audit lists now. Its "OCR words" row is a CHECK, whether the reply's readings were dropped or it gave none. The fields are listed under [Output files](output-files.md). After a change to the detection rules, re-seed the regression baseline of a scanned PDF with a new reply.

### How the text is rewritten

`apply.py` (`_write_fixes` in `lib/apply_ocrwrite.py`) rewrites a word when it is invisible OCR text (render mode 3) shown by one `Tj` in a font of the shape OCRmyPDF writes: Type0, `Identity-H`, a ToUnicode of single codes, a `CIDToGIDMap` stream.

- A character the font has no code for (ā, ʻ) gets a new code, a ToUnicode entry, the width of its letter without the mark, and a real glyph (that letter's). Never `.notdef`, which PDF/UA forbids even in invisible text.
- The word's horizontal scaling (`Tz`) is set so it keeps its old width, then set back.
- Anywhere else, the text is wrapped in `/Span <</ActualText (…)>> BDC … EMC`.

The log lists each rewrite (`ocr_text_rewritten`, per page `[old, new]`) and, beside it, the run each was written in (`ocr_text_rewritten_at`, per page `[stream, MCID]` in the same order: the stream is `null` for the page's own content, else the form XObject's object number). `verify.py` passes a page with rewrites only when its whole text, in content order and with every space kept, is the original's with each logged rewrite made once, in its own run (`ocr_text_rewritten` in `verify.json`; anything else is in `text_pages_changed`). A run split by a language tag or a rebuilt index, or a page number made an artifact, changes no text, so such a page still passes; a space added or taken out, a run moved, or a rewrite made in another run than the logged one does not. A log written before `ocr_text_rewritten_at` existed (no places) is matched by text only, in any order, each rewrite once and every space kept: run by run when the page's runs are unchanged, else over the page's whole text (two steps on one page could log their rewrites out of drawing order).

**Words that ran together or came apart.** That comparison is by characters, and many OCR layers part their words by moving the pen, with no space character. So on each page with a rewrite, verify.py also reads the words of the source and of the result, in the PDF engine Chrome uses and by the gaps between pdfplumber's characters (`lib/wordgaps.py`). A place where a logged change left another number of words than it says is listed in `verify.ocr_words_joined_or_split`, and review.md gets the row "OCR words: none joined or split by a rewrite" with the words before and after. It is a finding for a person, never a safety check: a word that a heading prints letter by letter can be counted differently by two readers.

OCRmyPDF 17 draws each page's OCR layer in a form XObject. It is followed when only that page draws it; `ocr_words` follows it the same way.

### Which places a reading reaches

`apply.py` splits each page into words as the audit does (`lib/ocrwords.words`; a [typed correction](review-ocr.md#correcting-a-pages-text) uses the editor's words, `lib/ocrfix.flow_words`), and follows each word's characters to the operators that draw them (`lib/opwords.py`, #224 (OCR text correction)). A word drawn by one operator or by five is compared whole, on every page.

- **A word in pieces.** Some OCR programs draw one printed word as several pieces, each in its own marked content. The new spelling is shared over the pieces. When any piece needs ActualText, **every** piece of the word gets it, changed or not: ISO 32000-1, 14.9.4, reads neighboring pieces as one word only when each has it. Two corrected words side by side with no space character between them get one, so they aren't read as one word.
- **Around the word.** Punctuation, brackets and a possessive *'s* around the form stay as they are. The form is never changed inside a longer word.
- **Words run together.** A form can stand at the start or end of a longer word whose rest is a word the PDF has at least 20 times. That may be two words the OCR ran together (`thenibbiina`) or one real word (`aniitman` is *anātman*, not "an ātman"). `apply.py` corrects it and adds the missing space only when the word in front is "the", "of" or "and", the form has 5 letters or more, no other form fits, and the joined word stands in the PDF once. Every other one stays as it is. `review.md` lists both kinds for a person. A word listed only for the ʻokina in front of it (`'Ulu`) is never looked for inside a longer word: its letters alone look like the start or end of ordinary words.
- **Note numbers.** When the AI's reading leaves out the note number at the word's end (`kappanii).11` read as *kappanā)*), the OCR's number is kept. A number counts as one after closing punctuation (a comma, period, bracket or quote mark). After a square bracket or a quote mark, or with the number right after another closing bracket, the word before it must also end in the reading's last letter (`ii` may stand for *ā* or *ū*): the OCR reads *ṃ* as `l]1`, so `gahakiirakal]1` is just *gahakārakaṃ*. A digit the OCR made of a letter (`va;1` for *vaṇ*) is still replaced.
- **Numbers beside the word.** A raised tone or note number drawn as its own piece right beside the word (`3`, `k'e`, `4`) stays as it is, and the word is corrected. In a compound with such numbers between its parts (`k'e`, `4`, `-ti`, `1`), each part is compared as a word of its own.
- **Not corrected:** a piece whose text can't be matched with the page's characters, or a reading with fewer letters than the word has pieces.

The log's `ocr_words.by_form` counts each form's places: `found` (corrected), `in_page_readings`, `hidden`, `not_placed` with `not_placed_pages`, `no_mark` (the ʻokina at the start of the reading was left out, because the OCR text has no mark for it; where the rest of the reading changed the word, the place counts in `found` too), and `note` when a note number was kept. The log's own `ocr_words.no_mark` gives the places and pages of all forms without that mark, also of words that were read one by one. `ocr_words.okina_left_out` tells the places of the forms apart: `text`, `page`, `places`, `how` (`partial`: the rest of the reading was written, or `unchanged`) and `why` (`no_mark`, or `quotation`: the mark there opens one). A `by_place` row without its first ʻokina has its `how` under the same name: its `reads` is what was written, and `crop_reads` the whole reading of its crop, which `review.md` quotes. `verify.py` compares the raw counts with the PDF; the report and the card count from `lib/okinaplaces.py`. `expected` is the audit's own count. The audit doesn't count possessives or words with a note number, so `found` can be higher. `words_in_pieces` counts the corrected words drawn in pieces, `run_together` lists the words that were run together and are now two, and `run_together_left` those that may be and stay as they are. `single_places` and `unread_places` count the places of the form that were read one by one, with a reading and without one. `by_place` lists each of them with its `outcome`: `placed`, `kept` (the OCR's word is right there), `no_reading`, `in_page_reading` (the page's reading says the same), `page_differs` (it says something else), `person`, `hidden`, `not_placed` or `not_found`. A `placed` one also has `runs` (where it was written, as `[stream, MCID]`).

### Listing the pages

`lib/pagereads.py` lists the pages, in `_audit/page_reads.json`, with a page image (long side 1,568 px) in `page_reads/`. The listing is not in the digest. `read_pages.py` uses `prompts/page_reading_v1.md`, and adds the readings to the work order as `page_readings` (`[{page, text, kind}]`, kind `cjk` for a [CJK](cjk-ocr.md) page).

**A passage of Hawaiian on a page of another language (#227).** A chant, a song or a letter quoted on an English page never makes up half of the page's words, so the rule above passes over it. Such a page is listed too, with its `passages`, when its lines read as running Hawaiian:

- two lines or more that follow each other, or one line of 7 words or more
- at least 80% of the words have Hawaiian shape, and the small words that hold sentences together are there (*ka*, *ke*, *o*, *i*, *ua*), three of them at least
- not a list: an index, numbered catalog entries, place names with map references, words in alphabetical order, or words respelled for their sound
- not another Pacific language: the lines around it are read for letters Hawaiian lacks and for the small words of Tahitian, Māori, Samoan and Tongan

When no page was read (turned off, declined, refused over the limit or the credit, or the step ended with an error), `review.md` names the two kinds apart: "2 scanned pages look mostly Hawaiian" and "1 scanned page holds a passage in Hawaiian".

The 50% limit for a whole page stays as it was. Single Hawaiian words and names inside English are still not read.

**Hawaiian and English on the same line.** A song printed beside its translation, or a lesson, has no running lines of Hawaiian, so no passage is found, and a reading would have to change half of each line. Such a page is not read. Intake lists it instead ("Hawaiian beside English", a CHECK; `hawaiian_beside_english` in `intake.json`): a person who reads Hawaiian compares its ʻokina and kahakō with the page. It takes 6 or more lines that open with Hawaiian words and go on in English. On the saved text of 487 scanned books (134,282 pages) it lists 30 pages. A few words quoted in an English sentence, or a refrain of two short lines, are still missed without a notice.

**How well it chooses pages:** on new pages of the same test books, about 39 of 53 passages chosen were running Hawaiian (about 74%). The others were lists and titles, such as Hawaiian titles in a bibliography. A wrong choice costs one page reading and changes nothing that isn't in the reading. Passages mixed line by line with English are missed at times. These numbers are about choosing the pages, not about how accurately the AI then reads them, which hasn't been measured on such pages.

### Pairing a page with its reading

`apply.py` pairs the page's OCR words with the reading's words in order, by their letters without marks. The words are the page's own, followed letter by letter to the operators that draw them, also on a page whose OCR text has soft hyphens (#224: until then such a page was read operator by operator, and a word drawn in pieces mostly kept its OCR text).

- **Marks only:** an OCR word whose reading differs only by its marks gets the reading at that place, whatever its length.
- **Longer words:** its letters may differ too, when both words have 4+ letters, by a misreading an `ocr_words` reading would also be allowed (`p6haku` → *pōhaku*, `hallow` → *shallows* at a curled page edge).
- **Shorter words:** only where the OCR has junk and the word gets no longer (`0` → *o*, `1a` → *lā*, `nd` → *nō*). On a hard page (two columns, a photographed magazine), a short OCR word could otherwise be paired with the wrong word (`a` → *sea*, `to` → *of*).
- **A word-initial ʻokina read as a quote mark** (`‘o`, `‘aina`): the reading's ʻ takes the quote mark's place, so a screen reader hears *ʻo*, never `‘ʻo` (`ocr_words` does the same). A real quotation mark before the word stays. Here a dropped ʻokina is added too (`ocr_words` never adds one), since the page's reading has each place's own spelling.

The AI sometimes writes every ʻokina on a page as a quote mark (once in 9 pages, all 169 on that page). A reading with no ʻokina at all and 5 or more quote marks inside Hawaiian-shaped words has them made ʻ (`okina_slip` in the log). A page that prints an apostrophe once or twice keeps it.

**On a page listed for a passage, only the passage can change.** The whole page is sent and read, since the AI reads a line better with its page around it. `apply.py` finds the passage again by its own words and the 8 words on each side, and then:

- a change the reading proposes outside the passage is refused and counted (`outside_kept`)
- a passage that isn't on the page, stands there twice with the same neighbors, or is mostly missing from the reading is refused whole (`passages_refused`)
- a word that could be paired with two places in the reading (a repeated line) keeps its OCR text (`ties`)

An `ocr_words` form met only on pages read whole counts as handled there, not as "not found".

### Results on test books

The born-digital Hawaiian book above is *Makalei a Stone* (93 pages). The page printed without marks is from *No ka hooulu*. Through the whole pipeline (intake, the work order, `PAGE_READS=1`, apply):

| Book | Pages read | Words with ʻokina or kahakō spoken right | Page readings cost |
|---|---:|---|---:|
| *Makalei a Stone*, 10-page excerpt (rendered, OCR'd by intake) | 9 | 0 → 2,084 of 2,125 (98%) | $0.26 |
| *04_1perreira* (Hawaiian, another typeface; rendered, OCR'd with `eng`) | 15 of 21 | 0 → 2,339 of 2,437 (96%) | $0.41 |
| *Na Kai Looloolo…* (a photographed magazine, English with Hawaiian words; `PAGE_READS=all`) | 9 of 13 | no known text: 131 ʻokina and kahakō added and 85 lost letters restored, checked by eye on one page | $0.24 |
| *He moʻolelo kaʻao no Punia* (Hale Kuamoʻo 1994, Ulukau; 12 pages rendered, OCR'd by intake) | 6 of 12 | 0 → 944 of 975 (97%) | $0.12 |
| *Ka moʻolelo o Keahiakahoe* (Hale Kuamoʻo 2000, Ulukau; 16 pages rendered, OCR'd by intake) | 5 of 16 | 0 → 210 of 215 (98%) | $0.04 |
| *Ka moolelo o Heneri Opukahaia* (1867, a real scan from Internet Archive, printed without marks; 10 pages, OCR'd with `eng`) | 9 of 10 | no mark added that the page does not print. Two printed accents, *màlaila* and *Nohò*, were kept; the printed apostrophe (`ko'u`) was read as ʻ on most pages | $0.14 |

*Makalei*, *perreira*, *Punia* and *Keahiakahoe* are renderings of born-digital books, so their true text is known. The two Ulukau books store it in a legacy Hawaiian font encoding (`ä` for ā and `ÿ` for ʻ), mapped back for the truth. *Na Kai* and *Heneri* are real scans.

Intake stopped the rendered *perreira* and the *Heneri* scan for CJK text they do not have (its script test), so they were OCR'd with OCRmyPDF (`eng`) first.

On *Punia* and *Keahiakahoe*, intake kept OCR text on only half the text pages. The others fell under its text-like test (60% of tokens words of 2+ letters), since Hawaiian has many one-letter words (*o, i, a, e*), and were left as pictures with no text, so they could not be read.
