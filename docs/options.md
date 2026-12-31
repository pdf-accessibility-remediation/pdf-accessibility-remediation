---
title: Options
parent: Get started
nav_order: 4
---

# Options

These settings change what one run or batch does. Put them before the command, for example `KEEP=1 bash run_api.sh …`. The tables below list them by purpose. After the tables come resuming a run that stopped, what a run may cost, and the settings only developers use.

## Running and reviewing

| Before the command | Effect |
|---|---|
| `AUTO=1` | Sends without the y/N question. The dollar limits and your credit still apply (see [Sending without asking](#sending-without-asking)) |
| `ESTIMATE=1` | Audit and cost estimate only. A later run with the same label reuses the audit |
| `REPLY=path/to/reply.txt` | Reuses a saved AI reply instead of making an AI request (no cost). The file holds the AI's text, the API's response, or a work order as plain JSON (see [Saved replies](batch-runs.md#saved-replies)). A relative path is taken from the folder you run the command in |
| `REPLAY_MODE=compare` | With `REPLY=` or `FROM=`: applies saved AI answers to a PDF whose audit has changed, using only the answers that still fit, and lists the rest. The default, `exact`, stops at any change (see [Exact replays and comparisons](batch-runs.md#exact-replays-and-comparisons)) |
| `REVIEW=1` | Stops after the AI's decisions so a reviewer can approve, change or reject each one before anything is applied. One PDF at a time, not in batches (see [Reviewing the work order](review-step.md)) |
| `SAVED_REPLY_ONLY=1` | Finishes a PDF from its saved AI reply when a cost record is damaged. Nothing is sent (see [Finishing from a saved reply](#finishing-from-a-saved-reply)) |
| `AI_RETRY=1` | A run held at its review stop because AI requests did not finish: asks the AI again for what is missing, then stops for review again (no new work order). The unfinished page readings go first; the language suggestions are estimated again afterward and sent by the next `AI_RETRY=1`. Use the same command as the run, without `REVIEW=1` (see [Missing AI suggestions](review-step.md#missing-ai-suggestions)) |
| `REVIEW_DRYRUN=off` | With `REVIEW=1`: skips the trial run of the apply step at the review stop (see [The trial run at the review stop](#the-trial-run-at-the-review-stop)) |
| `DECIDE=none` | No AI request at all: the work order starts empty and a reviewer fills it in, $0 (see [No AI request](#no-ai-request)) |
| `KEEP=1` | Keeps the working files (digest, figure crops, raw reply, logs) |
| `OUT=name.pdf` | Names the result (default: `<original name>_remediated.pdf`) |
| `RUNS_DIR=/path` | Writes runs somewhere other than `runs/` beside `pipeline/`. A relative path is taken from the folder you run the command in |
| `RUN_DIR=/path` | Names the run folder itself, instead of `runs/<short name>/<run label>`. A relative path is taken from the folder you run the command in |
| `VERAPDF=off` | Runs without veraPDF; review.md says its rows were not run (see [veraPDF settings](#verapdf-settings)) |
| `CONTRAST=off` | Skips the text contrast check; review.md says it was turned off (see [Text contrast](verapdf.md#text-contrast)). `CONTRAST_TIMEOUT` (whole seconds) limits it; the default is 900, or 2 per page in a book of over 450 pages |
| `PAGE_HELPERS=1` | Reads the pages of a long PDF in one process instead of several (#227): slower, with less memory in use and the same result. Another number asks for that many, up to the computer's six places (see [Page work in several processes](intake.md#page-work-in-several-processes)) |

To apply a reviewed work order, rerun the same label without `REVIEW=1`.

## Model and cost

| Before the command | Effect |
|---|---|
| `MODEL=openai/gpt-5` | Any OpenRouter model id for this run or batch (default: `DEFAULT_MODEL` in `decide.py`, `anthropic/claude-sonnet-5.6`; see [Models](models.md)) |
| `MAX_USD=3` | The limit on what one AI request could cost, in dollars (default 2) |
| `BOOK_MAX_USD=60` | The limit on what all of a PDF's requests could cost together (default 50; see [The limit per PDF](#the-limit-per-pdf)) |
| `BATCH_MAX_USD=300` | Batches only: the limit on what the batch has already spent plus what it could still cost (default 250) |
| `PAGE_READS=off` | No page readings: scanned Hawaiian pages, and scanned pages with Chinese, Japanese or Korean text, are not read whole by the AI (see [Page readings](#page-readings)) |
| `PAGE_READS=all` | Page readings for every scanned page with text, not only mostly Hawaiian ones |
| `PAGE_READS_MAX_USD=30` | The limit on what the page readings together could cost, in dollars (default 25) |
| `PAGE_READS_CJK_MODEL=google/gemini-4-carbon` | The model that reads scanned Chinese, Japanese and Korean pages (default `anthropic/claude-sonnet-5.6`, or the model that made the run's last finished CJK reading; finished readings are kept either way; see [CJK OCR](cjk-ocr.md)) |
| `OCR_LANG_AI_MODEL=…` | The model of the app's "Suggest language with AI" (default `anthropic/claude-sonnet-5.6`; Claude models only; see [The AI language check](intake.md#the-ai-language-check)) |
| `OCR_LANG_MAX_USD=0.20` | The limit on what one "Suggest language with AI" check could cost, in dollars (default 0.10). The app's Spend sets it to the estimate shown |
| `OCR_LANG_SEARCH=off` | "Suggest language with AI" skips its CJK page search (a Chinese, Japanese or Korean question with fewer than 4 flagged pages then sends the flagged pages topped up from evenly spaced scanned pages, as before) ([intake.md](intake.md#the-ai-language-check)) |
| `LANG_TAGS=off` | No language step: words and passages in other languages are not sent to the AI (see [Language tags](#language-tags)) |
| `LANGUAGE_MODEL=…` | The model the language step uses (default: `anthropic/claude-sonnet-5.6`, whatever the work order uses, or the model that answered the run's last finished language request; finished requests are kept either way). Google's Gemini 3.8 Flash, 4 Hydrogen, 4 Argon and 4 Neon were scored against Sonnet 5.5 on the language test set (#142): see [Scoring another model](languages.md#scoring-another-model) |
| `LANGUAGE_MAX_USD=30` | The limit on what the language step could cost, in dollars (default 25) |
| `LANG_HELD_SHOWN=12` | Set by the app's Spend and by `batch_api.sh`, not by hand: how many word forms the estimate shown held back. With `AUTO=1`, more held back after the work order holds the review instead of sending (see [Word forms not sent](languages.md#word-forms-not-sent)). Unset in a terminal run, which compares with its own first estimate |
| `LANGUAGE_MAX_FORMS=2000` | An override: send at most this many word forms to the language step. Off by default: the dollar limits alone decide (see [Word forms not sent](languages.md#word-forms-not-sent)) |
| `LANG_FINDER_RULES=-inrun,-cross` | Testing only, in a terminal (the app never sets it): the language finder runs without the named rules, or with only those listed. review.md says "Read with testing settings" (see [Language finder rules](#language-finder-rules)) |
| `ACROBAT_RANGE_BOXES=4000` | The review page's "Show PDF a–b in Acrobat" copies hold up to this many boxes each (#176); a PDF with fewer boxes shows only "Show all word forms in Acrobat" |
| `PLACES_PRELOAD=0` | The review server does not read the PDF's text for the places lists in the background when the page opens (#176; the read now starts whenever "Add a word form" is available, with or without language rows); the first "Places" fold or "Add a word form" search reads what it needs instead. For measuring only |
| `LANG_GROW=off` | The language step tags only the candidate words of a title, not its whole extent. By default (on, since #136) it tags a title's whole extent (romanized words around a candidate, inside quotes or italics, or before a Chinese-character gloss), so the voice switches once (see [Language tags](#language-tags)) |
| `LANG_GROUP=on` | Adjacent single Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) become one word form for the language step and the review page (fewer rows). Off by default |
| `LANG_READING_RULE=off` | Every word form in Han characters goes to the AI, even one with a reading printed beside every place (by default those are decided locally, #123; see [Language tags](#language-tags)) |
| `DICT_SCOPE=…` | Controls the Dictionary Language Rule (#162) on bilingual dictionaries: `entries` (default: covers headwords and example phrases), `headwords` (only layout-detected headwords), or `off` (disable the rule and send all remaining word forms to the AI) |
| `DICT_LANG=…` | Overrides the proposed BCP 47 target language for the Dictionary Language Rule (#162), e.g., `haw`, `mh`, `pau`, `ryu-Latn` |
| `DICT_BRACKETS_AI=1` | When set (`1` / `on`), sends bracketed cognate notes inside dictionary entries to the AI instead of applying the Dictionary Language Rule to them (#162) |
| `LANG_FILTER=off` | Disables `#162`'s local pre-AI filters (scientific names, OCR fragments, respellings, web addresses and file names, suspected OCR misreads, and the Dictionary Language Rule) for testing or comparison. With it on, the excluded word forms are listed in `review.md` and the run's records, not on the review page; "Add a word form" notes one it finds ("Not sent to the AI: …") |
| `LANG_REPLY=…` | A saved language reply (a `language_run.json`) to apply instead of a request; `FROM=` sets it per PDF. A relative path is taken from the folder you run the command in |
| `PAGES_REPLY=…` | Saved page readings (a `page_reads_run.json`, or the regression test's `pages_reply.json`) put into the work order instead of reading the pages, with no request and no cost (#74). Only where the audit lists pages to read. A relative path is taken from the folder you run the command in |
| `AI_PARALLEL=2` | How many AI requests one PDF sends at once, for its figure requests and its page readings (default 16). `AI_PARALLEL=1` sends them one at a time, in order. In a batch it applies to each PDF (see [Batches](#batches)). The language step has its own setting, `LANGUAGE_PARALLEL`; when `AI_PARALLEL` is set and `LANGUAGE_PARALLEL` isn't (an empty value counts as not set), the language step follows `AI_PARALLEL` too, exactly as before #220 (no 96 total, no 16 floor) |
| `LANGUAGE_PARALLEL=16` | How many language-step requests one PDF sends at once (default 32; #220). `LANGUAGE_PARALLEL=1` sends them one at a time, in order. It differs from `AI_PARALLEL` because a language request is long (about 47 s): at 32 a 47-request PDF needs two waves instead of three, about 50 s less, with the same requests. When several PDFs run at once it is lowered toward 96 language requests at once in all, but never below 16 (see [Batches](#batches)). Not set while `AI_PARALLEL` is: `AI_PARALLEL` sets the language step instead |
| `FIGURE_PASSES=off` | No figure requests: figures past the first request's 100 images go to a reviewer (see [Files](files.md)) |

## Untagged PDFs (intake)

| Before the command | Effect |
|---|---|
| `OCR_LANG=jpn+eng` | Tesseract languages for OCR (default `eng`; see [OCR languages](#ocr-languages)) |
| `FORCE_OCR=1` | OCRs every page of a PDF whose text layer is unusable, instead of stopping it. **Unverified** (see [Forcing OCR](#forcing-ocr)) |
| `OCR=off` | No OCR; image-only pages are listed as having no text |
| `INTAKE=off` | No intake step at all: an untagged PDF goes to the audit as it is |
| `REOCR=1` | With `OCR_LANG`: reads pages that already have an OCR layer again, in that language (see [Reading an existing OCR layer again](intake.md#reading-an-existing-ocr-layer-again-re-ocr)) |
| `REOCR_PAGES=35-37,41` | With `OCR_LANG`: reads only these scanned pages again; every other page keeps its existing OCR text. Not together with `REOCR=1`, and not for a whole batch (see [Which pages are read again](intake.md#which-pages-are-read-again)) |
| `KEEP_CJK_PAGES=35,41` | Keeps the existing OCR text on pages a CJK stop listed, so the run goes on (see [An existing OCR layer on scanned pages](intake.md#an-existing-ocr-layer-on-scanned-pages)) |
| `ASK_LANG=1` | With no `OCR_LANG`: a PDF whose pages need OCR in an unknown language stops before intake (exit 4) so the language can be asked; the app sets it (see [Asking for the OCR language](intake.md#asking-for-the-ocr-language)) |
| `TESSERACT_JOBS=1` | Pages intake's own Tesseract checks read at once (default: up to 6, fewer on a computer with fewer than 8 cores; each Tesseract on one thread; #220, #227). All PDFs processed on the computer at the same time share those places, so nothing sets another number for a batch or in the app. See [Chinese, Japanese or Korean on pages to be OCR'd](intake.md#chinese-japanese-or-korean-on-pages-to-be-ocrd) |
| `INTAKE_REUSE=1` | Reuses the run folder's intake result, when it was made from the same original, instead of running intake again; a batch with `FROM=` sets it (see [Replaying a saved reply](review-again.md#replaying-a-saved-reply)) |

## Batches

| Before the command | Effect |
|---|---|
| `JOBS=1` | PDFs run at the same time (default 3). Use 1 after a rate limit (see [When the AI request fails](troubleshooting.md#when-the-ai-request-fails)) |
| `SUMMARY_ONLY=1` | No run and no cost: writes the batch's summary again from its PDF folders (see [Settings the app uses](batch-runs.md#settings-the-app-uses)) |

`AI_PARALLEL` counts per PDF, so a batch can have `AI_PARALLEL` × `JOBS` figure requests or page readings out at once: 48 with the defaults (16 × 3). The default 16 was measured (#135 (parallel requests)): one PDF's 15 language requests took 70 s at 15 (118 s at 8, 852 s one at a time), and almost every PDF has 15 requests or fewer, so at 16 it sends them in one wave.

**Up to 6 PDFs at once at 16 was measured clean:** six PDFs side by side with no cap put 97 requests out at once (and 17 PDFs 79), with no rate limit and no request slower than at 24 in flight; a probe took 200 tiny requests at once. So `JOBS=6` is the most measured at the default.

**The language step goes past 16 per PDF only while the batch stays at or under 96 requests at once** (#220): each PDF sends at most `LANGUAGE_PARALLEL` (32), and at most 96 ÷ `JOBS` (rounded down) or 16, whichever is larger. `JOBS` up to 3 keeps 32 each; `JOBS=4` gives 24, `JOBS=5` 19, and from `JOBS=6` on each PDF sends 16, as before #220 (so `JOBS=10` has up to 160 out at once, as before). The extra above 16 never takes the batch past 96, the level measured clean above. A `LANGUAGE_PARALLEL` below 16 is kept as it is. A batch passes `JOBS` to each PDF as `BOOKS_AT_ONCE`; the app passes its **Single Runs** setting the same way (see [Settings](home-settings.md#runs-at-the-same-time)). Two or more terminal runs started side by side by hand don't know of each other: each takes 32. All of this holds unless `AI_PARALLEL` is set without `LANGUAGE_PARALLEL`: the language step then sends `AI_PARALLEL` per PDF, as before #220, with no 96 total and no 16 floor (so a batch run with `AI_PARALLEL=4` after a rate limit sends 4 per PDF in every step).

A request refused with "too many requests" (429) waits 60 s and is sent once more. If a batch still meets rate limits, rerun it with `JOBS=1` (the batch summary prints the command), or lower `AI_PARALLEL` and `LANGUAGE_PARALLEL`.

`BATCH_MAX_USD` and the other batch settings are explained in [Batch runs](batch-runs.md).

## Details

### Sending without asking

With `AUTO=1`, the request is sent only if each request's Max Estimated Cost is within the $2 limit per AI request, the PDF's total is within the $50 limit per PDF, and both are within your credit. This holds for every model (see [Costs with other models](models.md#costs-with-other-models)).

### When the first request fails

The work-order request is sent once more when the first try brought nothing that can be used (`lib/firstrequest.py`, #227). There are two tries at most.

| The first try | Is it sent again? |
|---|---|
| It never went out | Yes. It cost nothing |
| Too many requests (429) | Yes, after 60 seconds. The refused try cost nothing, unless its reply reports a charge: then the limits must have room for both tries |
| A server error (5xx) | Yes, after 20 seconds, if the limits have room for both tries, because the first may have been charged |
| No reply in time, a reply that broke off, or an answer without a readable work order | Yes, if the limit per PDF has room for both tries and all later requests. The first try may have been charged |
| Refused for another reason: the key, the credit, the data policy, a bad request | No |
| Cut off at its length | No: see [After a cut-off](#after-a-cut-off) |

Max Estimated Cost counts one try, and the estimate says so. When it isn't known what a try cost, it counts toward the PDF's limit at its highest cost. When an error reply reports usage or a cost, that charge is counted, also for a try that OpenRouter refused. The report's cost line names such requests ("brought no usable reply").

In a batch, each PDF's second tries are also held to its part of the batch limit and the credit. Second tries of the page readings and the language tags are also held to the credit, in a batch or not. So are those of the app's "Suggest language with AI" and of the AI's check of a hand edit. These steps count the smaller of what the key's limit and the account's balance leave.

### The limit per PDF

`BOOK_MAX_USD` counts every request for the PDF: the work order, its figure requests, what previous attempts in the same run folder spent, and the app's "Suggest language with AI" check before OCR. The run stops before any request when the total is over the limit, and says the value to set.

The page readings and the language step are optional, and never stop the work order. Each counts toward `BOOK_MAX_USD`
only when it fits together with the work order (the page readings first, then the language step). One that doesn't fit is
left out: the run says so with the value to set, the step refuses itself, and the PDF goes on without it. A step over its
own limit (`PAGE_READS_MAX_USD`, `LANGUAGE_MAX_USD`) is never counted either, and the run says so before it asks to send:

```
  ⚠ The AI reading of scanned pages is left out of this run: it could cost up to $36.00, more than its limit of $25.00. The PDF is processed without it. To include it, raise the limit for this run: PAGE_READS_MAX_USD=36
```

- When the whole PDF wouldn't fit `BOOK_MAX_USD` either, the line names both values. The one for `BOOK_MAX_USD` covers what
  was spent, the work order and every optional step that is on. The line for a step left out by `BOOK_MAX_USD` alone names the
  same amount.
- A step that is off (`PAGE_READS=off`, `LANG_TAGS=off`), or that reads saved decisions (`LANG_REPLY`), says nothing.
- Including the page readings leaves less room in `BOOK_MAX_USD` for the language step, so some word forms may be held back.
  The run says so before it asks (see [Languages](languages.md)).

The app's estimate does the same, and says what it left out under "Max Estimated Cost" (see
[When an optional AI step is left out](home-runs.md#when-an-optional-ai-step-is-left-out)).

### No AI request

`DECIDE=none` makes an empty work order for a reviewer to fill in on the review page (with `REVIEW=1`). It costs nothing and reads no pages. With `ESTIMATE=1` it only says there is nothing to estimate.

`handedit.py import` sets it for a PDF edited by hand and brought back for review (see [Editing the PDF by hand](hand-edits.md)).

`handedit.py import … --ai-check` and `handedit_check.py` ask the AI to check a PDF edited by hand (its figures, text, reading order and tables): one small request, with the usual y/N question, `MAX_USD` and `BOOK_MAX_USD`, and `ESTIMATE=1` for the estimate only (see [Asking the AI to check the edit](hand-edits.md#asking-the-ai-to-check-the-edit)). The model is `--model` or `MODEL=`, else the default of the work order; an `auto:` choice is refused.

After a finished check, `handedit_check.py RUN --ask alt:<figure id> [--hint TEXT]` (also `alt_long:<figure id>` and `reread:<page>`, and `--asks FILE`) sends only the requests you name, with the same y/N question and limits; the answers are added to the saved check (see [Asking the AI for more](hand-edits.md#asking-the-ai-for-more)).

### The trial run at the review stop

At the review stop, the pipeline runs `apply.py` once as a trial. It works out which figures the executor moves, and whether it makes the AI's section move (and, when the AI named word forms, which places a language tag can't reach: [the language trial](languages.md)).

The trial stops once it has what the review page shows (#220): right after the figure step, or, with the language trial, once the language step is done, before the back matter, the ParentTree, the fonts and the save. What it finds is exactly what a whole apply finds, but it takes less time: on a 422-page scanned book with the language trial, about 46 seconds instead of about 5 minutes. It writes no PDF. If the apply would fail after that point (a crash, a save error, running past the 30-minute limit, running out of memory), the trial doesn't see it: the review page shows the moves, and the failure shows when "Finish review" runs the real apply. Every check, and the result "Finish review" makes, are as before. (`apply.py ORIGINAL ORDER OUT --trial=moves|lang` is for the trial run only; `run_api.sh` and drafts never pass it.)

`REVIEW_DRYRUN=off` skips it; the review page then says the figure moves were not worked out. A later review reuses the saved trial run while nothing it depends on has changed. A run applied from the AI's own decisions (no review stop) keeps its apply's result the same way, so its first Review again reuses that (#93). `REVIEW_DRYRUN=fresh` makes it again regardless.

### Page readings

By default (`PAGE_READS=1`), the scanned pages the audit finds mostly Hawaiian, and those whose OCR text holds Chinese, Japanese or Korean (#119, [CJK OCR](cjk-ocr.md)), are read whole by the AI (`read_pages.py`). They have their own estimate and question; `AUTO=1` skips the question. A PDF with no such pages costs nothing. If the readings are refused (over their limit or your credit), the step is skipped and the PDF goes on without them.

No pages are read:
- with a saved reply from elsewhere (`REPLY=…` of another run, or a batch's `FROM=`): the readings saved with that reply
  are applied instead, at no cost; a page the AI never read stays unread and is listed for a reviewer
- with no AI request (`DECIDE=none`)
- in command-line batches, unless you turn it on with `PAGE_READS=1 bash batch_api.sh …`. `BATCH_MAX_USD` then counts it.

**A retry keeps the pages already read (#95).** When a later step fails and the same command runs again (or the app's
"Try again"), the run reuses its own reply, and the pages it already read come back from `page_reads_run.json` at no
cost, with no AI request and no network. When every page was read, the step says so and asks nothing.

Pages an
interruption left unread are read then, under the step's own estimate, limit and credit, as on a first run. The app's
"Try again" runs with `PAGE_READS=off` (it shows no new estimate), and so does a PDF of a batch that goes on from its own reply.
There they are not read. The review then holds, and "Ask the AI again" shows what reading them could cost. Pages read and paid for whose readings were not applied are reported as such, never as "not read".

`PAGE_READS=all` is for an English PDF with Hawaiian words on most pages. The audit lists the pages to read, so a run already audited without it needs a fresh audit. See [OCR words](ocr-words.md#pages-read-whole).

### Language tags

By default (`LANG_TAGS=on`), after the work order and the page readings, `name_languages.py` sends the words and passages
the audit found likely to be in another language (`lang_candidates.json`) to the AI, with about 15 words of context
each, and adds its tags to the work order as `language_parts` (#118; see [Language tags](languages.md)). It has its own model, estimate, limit and question;
`AUTO=1` skips the question. A PDF with no candidates costs nothing. If the step is refused (over its limit or your
credit), the PDF goes on without it.

No request is made:
- with a saved reply (`REPLY=…`, `FROM=`): the saved language decisions are applied by word form instead, at no cost,
  when the earlier run had them (`LANG_REPLY=`); otherwise the step is not run and the record says so
- with no AI request (`DECIDE=none`)
- in command-line batches, unless you turn it on with `LANG_TAGS=on bash batch_api.sh …`. A batch with the step off
  says so when it starts: "Language tags are off for this batch: books with words in other languages will read
  'Language Tags: Not Done' and can't be Ready. Add LANG_TAGS=on to include them." (An `AUTO=1` batch spends without asking, so the step stays off unless
  you turn it on.)

A retry that reuses the run's own reply keeps the tags already paid for. When the step never ran, because the run stopped
before it, the retry sends nothing either. When the run had an estimate, as every run in the app has, its review then holds, and the AI can be
asked for the tags with "Ask the AI again" (`AI_RETRY=1`).

Words in Han characters alone with a reading printed beside every place (kana or a Hepburn word, pinyin, hangul or
a Korean romanization), all naming one language, are decided locally and
never sent (#123; `LANG_READING_RULE=off` sends them too). They are left out of the estimate. A PDF whose word forms
are all decided this way sends nothing: the step runs without asking, and the app runs it with a $0 limit. See
[Language tags](languages.md#chinese-japanese-and-korean).

Two options change what is sent (`language_run.json` records them under `options`):
- Title growth, on by default since #136 (2026-11-20; `LANG_GROW=off` turns it off): a title in another
  language is tagged whole.
  - A capitalized word in the English list joins a title
    only when it looks romanized and is not a common English word or an English name of a people (*Nihon* and *Kamakura*
    join; *China*, *King*, *Japanese* don't; `data/english-common-romanized.txt`).
  - *Shin*, the Japanese title prefix
    ("Shin kokin wakashū"), is off that list (2026-11-21), so it joins. A word with marks (*Hō*, *Dō*) and a dynasty name (*Song*, *Tang*, *Ming*, *Qing* …) may join (it still needs the romanized shape); see [Language tags](languages.md).
  - Since #136 the audit grows titles itself (one pass of the finder per run, and the record's count of word forms
    matches what is sent); the language step finds the words again only when its own setting differs from the audit's.
  - On a joined OCR page a title grows across the runs of its stretch and on across a line break, never past the
    reading's other breaks; on a publisher page it grows into an adjacent run of its tag at a word break, however the page
    is read (see [Language tags](languages.md#running-it)).
  - `LANG_GROW` is a terminal setting: the app can't set it, so the app always grows titles (the code's default).
  - English function words (*of*, *or*, *and*, *the*, *by*, *for*, *with*, *from*, *at*) never join a title, nor does a
    word that joins its neighbour into an English word (an English word the PDF draws in pieces: "Se lections").
  - A spaced " / " between romanized pieces of a verse line doesn't stop a title, when the word beyond it isn't English
    (see [Language tags](languages.md#running-it)).
- `LANG_GROUP=on` (off by default): adjacent single Han characters are one word form.

The italics rule (on by default since 2026-11-21, #136) also adds to what is sent: an italic word of two or more letters
not in the English list is a candidate. Measured on four test books, 46% of the forms it adds were tagged; the names and
English among the rest cost money but add no rows. Across 34 test books it adds a median of $0.23 a PDF at worst (at most $0.94). It has no
setting of its own; `LANG_FINDER_RULES=-italic` turns it off for a measurement (see
[Language tags](languages.md#how-it-works)).

### OCR languages

A scan with Chinese, Japanese or Korean text on pages to be OCR'd stops until `OCR_LANG` names a CJK pack:
- `kor+eng` for Korean
- `jpn+eng` for Japanese
- `chi_tra+eng` or `chi_sim+eng` for Chinese

Han characters with no kana are read in the document's language by OCR; the language step may name them Japanese or Chinese for a reviewer to approve ([Language tags](languages.md)).

For **vertical** Japanese, which the stop message points out, use `jpn_vert+jpn+eng`. With `jpn+eng` alone the OCR text is mostly junk. On one 13-page sample it gave 5% Japanese and left 8 pages without text, against 85% and every page with the `_vert` pack.

Hawaiian has no Tesseract model, so a Hawaiian scan is OCR'd with `eng`. That turns the ʻokina into `‘` and drops or misreads the kahakō (see [OCR words](ocr-words.md#hawaiian)).

### Forcing OCR

When intake's text-layer test says a PDF's text layer is unusable, the PDF stops, flagged for a reviewer. `FORCE_OCR=1` OCRs every page anyway: page images plus new invisible OCR text, replacing the old text.

**Unverified:** in testing, forced OCR stopped at its own after-OCR check on every page (see [Intake](intake.md)).

### veraPDF settings

`VERAPDF=off` runs without veraPDF, and review.md says its rows were not run. `VERAPDF=/path/to/verapdf` uses a launcher that is not on `PATH`. `VERAPDF_TIMEOUT` (whole seconds, default 900) limits each veraPDF run. The default also applies when the setting is not a whole number above 0, such as `15m`.

## If a run stops partway

A run label that already holds a finished run is refused, so earlier results are never overwritten.

**If a run stops partway, rerun the same command** (same label). It picks up where it stopped:

- **The audit** is reused.
- **A reply that was cut off** at the output limit is logged with its cost, then a new request is made that **allows twice as much, automatically**, up to the model's maximum. Nothing needs setting; the new estimate shows what it could cost. A reply already cut off at the model's maximum stops the run, because another attempt would be cut off too.
- **A complete reply, where a later step failed,** is reused with no new charge. What it cost stays this run's: it still counts toward the limits and in every cost shown.
- **A run of several requests that stopped partway** (the work order with its figure or additional requests) goes on from the answers it had received: only the missing requests are sent, and the estimate and the limits count only those. When kept answers can't be used, nothing is sent before an estimate has shown the new cost. What the stopped run paid is counted once. See [files.md](files.md) for the files it keeps and when they are used.
- **A complete reply that couldn't be read as a work order** is read again first, with no new charge (useful after a pipeline fix). Only if it still can't be read is its cost logged and a new request made.

**The saved AI answers are used only for the PDF they were made for.** If the PDF was replaced since, the command is refused and nothing changes: use the run's own PDF, or start a new run. The answers are also used with the OCR and tagging they were made for. To use other OCR settings, start a new run.

**In a batch, a run is also refused while the costs of another PDF of that batch can't be read,** because the batch limit can't be checked then. An estimate and a finish from a saved reply still work, because they send nothing.

**Both are checked again right before every AI request:** that the PDF is still the same file, and that these costs can be read. That includes a request sent again, an additional one, and the steps started by themselves (`decide.py`, `read_pages.py`, `name_languages.py`). When one of them changes while a run is sending, no more requests go out: the terminal says `stopped: no more AI requests are sent.` with the reason, what was paid stays on record, and the answers that arrived are used.

`decide.py` and `read_pages.py` aren't given the PDF when they are started by themselves, and the audit records only its name, so they can't compare it. They send only what the audit in the run folder holds.

The cost of a cut-off reply is listed in `record.json` under `earlier_attempts`, and in the cost line of `review.md`.

### Finishing from a saved reply

When a file with the costs of earlier AI requests is damaged, the same command is refused, because the limits can't be checked (see [When a cost can't be read](files.md#when-a-cost-cant-be-read)). A PDF whose AI reply is saved and whole can still be finished, at no cost: put `SAVED_REPLY_ONLY=1` before the same command.

```bash
SAVED_REPLY_ONLY=1 REVIEW=1 bash run_api.sh ../samples/tagged/teika.pdf teika api-run1
```

For a PDF of a batch, name its folder too: `RUN_DIR=../runs/batches/<label>/<short name>`.

- **No request is sent, whatever the folder holds.** Page readings and language suggestions that were never answered are left for a reviewer.
- **It is checked first.** The PDF must be the one the reply was made for, and the reply must be complete: the AI service recorded that it ended by itself. When the reply is missing, empty, cut off or ended early, or some of the PDF's requests were never answered, the command stops and changes nothing. It also stops for a run that is finished or waiting for its review, and with `REPLY`, `PAGES_REPLY`, `LANG_REPLY`, `ESTIMATE`, `AI_RETRY` or `DECIDE`.
- **The damaged files are kept** under another name before anything is written. If they can't be kept, nothing changes.
- **What the run was charged stays on record.** The saved reply names its cost too. When it names another amount than the run's record, both files are kept, and the cost counts as one that can't be read.
- **One PDF at a time,** not in batches.

## What a run may cost

**The dollar limits are the only limits you set:** $2 per AI request, $25 for the language step, $25 for the page readings, $50 per PDF and $250 per batch. The app and the terminal use the same defaults. The limits per AI request, per PDF and per batch hold for every model.

Before each AI request, the pipeline shows two figures:

- **Expected Cost:** what the run will probably cost. Read it first; it decides nothing.
- **Max Estimated Cost:** the most it could cost. This is the figure checked against the limits and your credit.

### Expected Cost

Expected Cost is learned from the last 80 finished AI requests of the same model and kind: work order, figure request, page reading or language request. Each PDF weighs the same. The terminal also prints the usual range. The figure can't pass the Max Estimated Cost.

It reads **Not Available Yet**:
- until there are 12 past requests from 6 PDFs for that model and kind (today Opus 5.5 and every non-Claude model);
  the run and batch pages add "(not enough past runs to calculate it)"
- after an answer was cut off in that run's folder; the pages add "(an earlier answer was cut off, so it can't be
  calculated)"

Another reason shows no words in parentheses.

**A request larger than any learned from still gets a figure,** and the terminal says so. It rests on few PDFs and tends to read high: in testing, work orders of that size came in at a median of 0.85 of the figure, and figure requests at 0.57.

**Page readings** (see [OCR words](ocr-words.md#pages-read-whole)) have their own history. Until 12 pages from 6 PDFs have been read, a PDF with pages to read shows Not Available Yet, because leaving the pages out would read low. Its Max Estimated Cost includes them either way.

Pages paid for count as the PDF's money at every stage: on the run and batch pages while it waits for review, in its record afterwards, and toward the per-PDF limit on a later attempt. A page read again after a cut-off keeps the first charge in the total; a page reused adds nothing.

### Max Estimated Cost

For a Claude model, Max Estimated Cost is the input estimate × 1.25 at the input price, plus the request's room for a reply at the output price:
- 48,000 output tokens for a work order (more for a PDF with many OCR word forms: 16,000 plus 45 per form sent)
- 32,000 for a figure request
- 32,000 or more for an [additional request](digest.md#additional-requests), by the number of its items

For any other model the input estimate is doubled instead, and the model's price for each request, each image or longer inputs is added ([Costs with other models](models.md#costs-with-other-models)).

It is usually about 2.5 times the bill. If a limit can't afford that room, the run stops before spending: the room is never lowered to fit.

### After a cut-off

- **A work order:** the next attempt allows twice as much (see [If a run stops partway](#if-a-run-stops-partway)). When the model can't write twice as much, a long book's request asks about fewer items, and additional requests about the rest.
- **An additional request:** sent once more like a figure request. If that can't be sent or is cut off again, its items go to a reviewer.
- **A figure request:** sent once more, automatically, with twice the room (64,000 tokens, trimmed to the model's maximum), within your real limits ($2 per AI request and $50 per PDF, not the estimate shown). If that can't be sent or is cut off again, its figures go to a reviewer and are listed on the review page.

This second send can take the bill past the Max Estimated Cost shown, and the cost line then says so:

```
AI Cost: $3.40 ($2.90 + $0.50 to retry an answer that was cut off) · Max Estimated Cost: $3.13, not including the retry
```

Money spent by previous attempts in the folder is shown the same way.

### Batches

**A batch over its limit is refused before anything is sent.** The limit counts what the batch has already spent plus the Max Estimated Cost of the PDFs still to send. "Already spent" means every PDF's folder, whatever its state, and PDFs moved to the Trash.

**A retry may go past the batch limit.** A figure request's retry isn't checked against the batch limit during the run, because PDFs run side by side with no shared reservation. Getting past the limit would need bills near 100% of their ceilings plus a retry; real bills average about 40% of the ceiling.

## For developers

### Settings for development only

| Before the command | Effect |
|---|---|
| `MAX_TOKENS=` | A work order's output room for one run, terminal only. Can go below the normal value, and beats the doubling after a cut-off. Still held to the dollar limits; the app never passes it |
| `FIGURE_MAX_TOKENS=` | The same for figure requests |
| `WORKORDER_PROMPT=…/workorder_vN.md` | This run's work-order prompt instead of `decide.py`'s default, for every `decide.py` call (the estimate's dry runs, the request, a saved reply's reuse). It must be an existing `workorder_vN.md` file, or the run stops at once. For a paired prompt test (#227); a batch sets it per run from `prompts.tsv` ([Batch runs](batch-runs.md)) |
| `FIGURE_RETRY_MAX_USD`, `FIGURE_RETRY_BOOK_MAX_USD` | The real limits for a figure request's doubled retry. The app passes them; in the terminal they default to `MAX_USD` and `BOOK_MAX_USD` |
| `FIGURE_PROBE=20` | Test only, terminal only: also re-sends 20 figures the first request answered, to compare the two answers. Recorded in `record.json` (`run.passes`, `overlap`), never used, counted in the cost |
| `APPLY_DRAFT=1` | Set by the review page's **Build a draft PDF** for its own run of `apply.py`, not by hand: marks the output as a draft (a RemediationDraft document property). See [Checking a draft PDF while you review](review-finish.md#checking-a-draft-pdf-while-you-review) |
| `APPLY_OCR_CORRECTIONS=/path` | Set by `run_api.sh`, Review again and **Build a draft PDF**, not by hand: the run's `_intake/intake.json`, whose corrections of a page's OCR text `apply.py` writes into the page's hidden OCR text. Empty: none. See [Correcting a page's text](review-ocr.md#correcting-a-pages-text) |
| `ALLOW_PDF20=1` | Lets a PDF 2.0 file (or one with namespaced tags) through instead of stopping it. Only for building PDF 2.0 support; never on real work (see [Not supported yet: PDF 2.0](troubleshooting.md#not-supported-yet-pdf-20)) |
| `APPLY_BACKMATTER=off` | `apply.py` leaves bibliography entries and the index untagged (no `BibEntry` or `Index`, #209; see [Bibliography entries and the index](work-order.md#bibliography-entries-and-the-index)). For comparing results only |
| `APPLY_MORE_HEADS=off` | `apply.py` doesn't hide running heads on pages no rule covers; it lists them instead (#227; see "Running heads on pages no rule covers" under [Work order](work-order.md)). For comparing results only |
| `APPLY_MORE_NUMBERS=off` | `apply.py` doesn't hide the page numbers that a page-number rule missed and the book itself confirms (#227; see "Additional page numbers" under [Work order](work-order.md)). For comparing results only |
| `APPLY_CONTENTS=off` | `apply.py` doesn't build contents pages from their printed lines (#227; see [Contents pages built from their printed lines](work-order.md#contents-pages-built-from-their-printed-lines)). For comparing results only |
| `APPLY_CONTENTS_HEADS=off` | `apply.py` doesn't make headings of the titles a contents page names (#227; see [Headings named by the contents page](work-order.md#headings-named-by-the-contents-page)). For comparing results only |
| `APPLY_NOTE_LINES=off` | `apply.py` doesn't build endnotes from their printed lines (#227; see [Endnotes built from their printed lines](work-order.md#endnotes-built-from-their-printed-lines)). For comparing results only |
| `APPLY_NOTES_REACH=off` | `apply.py` builds only the endnotes on the pages the work order names: it doesn't follow the count past them, end it at a bibliography among them, or look for notes at the ends of chapters elsewhere (#227; see [Notes past the range](work-order.md#notes-past-the-range)). For comparing results only |
| `APPLY_CHAPTER_NOTES=off` | `apply.py` doesn't build the notes at the ends of chapters; the range a work order names is still built (#227; see [Endnotes at the ends of chapters](work-order.md#endnotes-at-the-ends-of-chapters)). For comparing results only |
| `COST_HISTORY=/path` | Writes the cost history somewhere other than `runs/.cost-history.jsonl`. A relative path is taken from the folder you run the command in |
| `APPLY_HYPHENS=off`, `APPLY_SPLITWORDS=off` | Turn off joining words broken by a line-end hyphen, or split by a space inside a line, for measuring only. The first also turns off the soft-hyphen marks on scanned pages; the second covers spaces with and without a publisher's mark (see [Words broken by a hyphen at a line end](work-order.md#words-broken-by-a-hyphen-at-a-line-end)) |
| `APPLY_CJK_CHECKED=3:<sha256>,7:<sha256>` | Set by the review page, not by hand: the CJK page readings a reader approved, each by the sha256 of its exact wording, which `apply.py` attaches (see [CJK OCR](cjk-ocr.md)). A page number alone attaches nothing (#227) |
| `INTAKE_TAGGER_LOCKS=/path` | The folder of the locks that let at most 2 auto-taggers run at once (see [Intake](intake.md#auto-tag-details)) |
| `APPLY_TREE_CHECK=1` | Test only: `apply.py`'s check mode, set in the unit tests and the regression test, never in real runs (see [Testing](testing.md)) |
| `DECIDE_SWEEP=/path` | Test only: `decide.py` writes a hash of each whole request there, for `tools/request_sweep.py` |

### Language finder rules

`LANG_FINDER_RULES` ([Model and cost](#model-and-cost)) names the language finder's rules to turn off (`-inrun,-cross`) or the only ones to use:
- `join`: words across runs on OCR pages (#150).
- `inrun` and `cross`: letters set apart from their word (#161).
- `italic` (italic words of 2+ letters not in the English list, #136) is on by default since 2026-11-21. On four test books 46% of the forms it adds were tagged (80%, 65%, 18% and 1% by book); its names and English cost money in the language step but add no rows. `-italic` turns it off.
- #176's five rules are on by default too: `brackets`, `marked`, `italic_english`, `grow_english` and `grow_romanized` (growth takes an italic romanized word on the English list at a title's edge). Each can be turned off the same way.
- #136's two rules that stay off by default can also be named: `looser` (unknown words of 3+ letters, capitalized too) and `continuation` (a hyphenated word whose second part touches the hyphen but is drawn elsewhere).

### Where the limits live

`lib/costs.py` holds the limit defaults in one place (`DEFAULT_LIMITS`), and beside them the most the app's settings accept for each (`LIMIT_CEILINGS`, ten times the default). The app and the terminal read them from there; the app's `webapp/settings.json` no longer lists them (see [Settings](app-setup.md#the-limits)).

### Page readings in the app

The app's estimate prices the page readings. `ESTIMATE=1` writes `page_reads_estimate.json`, which `lib/costs.py` adds to the PDF's Max Estimated Cost, its checks and its fingerprint. Spend then sends the readings with `PAGE_READS_MAX_USD` bound to the estimate shown.

### How Expected Cost is learned

It predicts output tokens from the input estimate, so a price change needs no new history. The usual range is the 5th to 95th percentile of past misses. Its output can't pass the request's room for a reply. `read_pages.py` writes each finished page to the history, kind "page"; a page cut off teaches nothing.

**Where it learns from:**
- `pipeline/lib/cost_seed.json`: committed, numbers only. It holds token counts, two names, a date and a plain label per PDF such as `b07`.
- `runs/.cost-history.jsonl`: local, one line per finished paid request, never committed.

A saved reply (`REPLY=`, `FROM=`), a cut-off call and `decide.py` called on its own add nothing.

To rebuild the seed, run `python3 tools/cost_seed.py`. It reads the work orders and figure requests from each run's record,
and the language step's requests from each `language_run.json` (prompt `language_v3` or later, a cost reported by
OpenRouter; a request copied into another folder counts once).
- `--only language` keeps the seed's other rows as they are
and replaces only the language rows.
- `--skip PATTERN` leaves out run folders whose path matches (the language seed of
2026-11-27 left out the stress runs of the form limits: `--skip '(^|/)s[0-9]{3,5}(/|$|-)'`).
- `--model ID` keeps every other model's rows and replaces this model's with its finished calls in the local file. Use it when
a default model changes, so that a new computer shows an Expected Cost with the new model from the start. It drops that model's rows
that are not in the local file: the seed's page readings of Chinese, Japanese and Korean by Sonnet 5.6 came from a test's own file, so a
rebuild for Sonnet 5.6 needs those lines too (`COST_HISTORY` names the file to read). A test checks that every row of the seed is still there.

An Expected Cost needs 12 calls from 6 PDFs of the same model and kind. For Sonnet 5.6 the seed has enough language requests, work
orders and page readings, but no figure requests. A kind with too few calls on Sonnet 5.6 learns from Sonnet 5.5's as well, at the same
price per token, until it has enough of its own (`EARLIER` in `lib/costhistory.py`). Page readings learn from past readings with the same
instructions when there are enough, since a Hawaiian page's reply is longer than a Chinese one's.

The tool keeps every label it gave, and writes the link from each PDF to its label only to `runs/.cost-book-labels.json`. So a call in both the seed and the local file counts once, and a PDF in both counts as one PDF. On a computer without that file, a seed PDF run again there counts as one more PDF.

### How Expected Cost was tested

`python3 tools/cost_backtest.py` estimates each past request by the rule the app uses, only from requests made before it and never from its own PDF. A request sent again as it was counts once, and each is priced at its own model's price. It is free. The figures below are for a new computer, which has the committed seed alone. With `--ledger PATH` the tool also reports on this computer's own history.

| Requests | With a figure | In the range | Typical error | Billed above the figure |
|---|---|---|---|---|
| Work orders | 99 of 111 | 86% | 16% | 46%, at worst 1.75 times |
| Figure requests | 14 of 39 | 71% | 23% | 2 of 14, at worst 1.08 times |
| Language requests | 312 of 428 | 85% | 12% | 48%, at worst 2.02 times |

Caveats:
- The rule was picked on these same requests.
- The figure can be below the bill. The range shows how far off it usually is, and the dollar limits never use it.
- Work orders larger than any learned from are overpredicted: the median bill was 0.85 times the figure.
- A request's room for its answer is recorded only since #227. For older ones the tool uses today's rule, and says for how many.
- These numbers can't be compared with the ones from before #227 (88% of 235 work orders): that tool counted a request sent ten times as ten.

**Figure requests** (20 with today's prompt, from 14 PDFs, were added to the seed in #227): with only the 19 older ones, none could be estimated from earlier requests. All 39 were made with Sonnet 5.5. For Sonnet 5.6 the estimate borrows them and says so: "Figure costs use earlier model results. The actual cost may be higher than the estimate." How close it is for Sonnet 5.6 is not measured. The note goes away once Sonnet 5.6 has 12 figure requests from 6 PDFs of its own.

**Page readings:** the seed has 45, too few to test. On the scripts' test pages the figure is about $0.014 a page, where the bill was $0.015 on real scans of Chinese, Japanese and Korean and $0.019 on denser pages made to look scanned.

**Whole PDFs**, work order included: the five that could be checked came to $4.39 against $4.60 expected (worked out afterwards, with the minimum lowered for the test). That is about 5% under, ranging from 30% under to 33% over.
