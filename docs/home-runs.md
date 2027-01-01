---
title: Upload and single runs
parent: The app (browser)
grand_parent: Review and ship
nav_order: 2
---

# Uploading a PDF and starting a run

This page is for library staff starting work on one PDF: uploading it, getting the free estimate, choosing the language of scanned pages, and selecting "Start remediation". Internals are at the end, under [For developers](#for-developers).

## Upload a PDF

The drop zone (dashed border, an upload icon) has **Choose PDFs**, "or drag PDFs here", and "A copy goes into the app's folder; the file you choose is not changed." You can add several PDFs at once, chosen or dropped; **Choose PDFs** is the keyboard path.

Each PDF is copied from your computer into the uploads folder (`uploads/` at the repository root, git-ignored), one after the other. The files you choose are only read by your browser; the app never sees their paths. A PDF dropped elsewhere on the page is ignored; it never opens in the tab.

Under the drop zone are the PDFs added this way, each with its pages and size, **New run**, a "⋯" menu (**Edit name**, **Move to Trash**), and a narrow **Select** column to pick PDFs for **New batch** ("Select two or more PDFs first."). While a PDF is ticked, a trash can button at the right end of that row moves the ticked PDFs to the Trash, after asking ([Move to Trash](home-workspace.md#move-to-trash)).

**When a file fails,** it is named after the PDFs that were added ('Added 2 PDFs. Not added: "notes.txt" isn't a PDF.'), with its reason ('"x.pdf": This PDF is already in the list as "…"'). A PDF added but locked with a password, protected or unreadable says so. The PDFs that were added are still shown first.

**One upload at a time.** Files chosen or dropped while an upload is under way are not added, and the page says how many, so they can be added again afterward.

**When the app doesn't confirm a file,** the upload ends there. The page names that file and asks you to look for it on the home page before you add it again, because it may have been added. It also says how many files were not uploaded.

- **The same content already listed** (an added PDF, by sha256) is refused, naming where it is.
- **Never replaced:** a second PDF with the same file name becomes `name-2.pdf`.
- **A PDF locked with a password** is listed as locked, with no **New run**.
- **A protected PDF** opens, but its settings restrict how it may be used. It is listed as protected, with no **New run**, and the row asks for an unprotected copy.
- **A draft PDF** built on the review page is listed as a draft from a review, with no **New run**, and the row asks for the original PDF.

The samples folder is never listed. The app only looks there, by sha256 and read only, for the original of a run made from it, so "Review again" and the first apply of such runs keep working.

### Each run carries its own PDF

The upload list holds only PDFs not used yet.

- **Starting a run** ("Get the estimate") moves the PDF, with its note, into the run's own folder, `runs/<name>/<label>/source/<file name>.pdf`. It leaves the upload list, and every step of that run uses that copy: the estimate's command, "Start remediation", the first apply, the review record and **Review again**. Nothing writes to it, and report.py's clean-up leaves it.
- **When the move can't be made,** the run isn't started and nothing is moved ("The PDF couldn't be moved into the run's folder …").
- **A batch** does the same for each of its PDFs, all or none (`runs/batches/<label>/<name>/source/`).
- **"New run of this PDF"** (a single run's "⋯" menu, and a batch PDF's "⋯" menu on the batch page) copies that run's PDF into the new run: the one time a second copy is made. "New run from the saved reply" gives its new run a copy the same way. It is offered only when that PDF can be found: the run has its own copy, or, for a run made before runs kept one, its original is not in the Trash. When the original was moved to the Trash, **Recover** brings the item back.
- **A run whose estimate fails** keeps its PDF and its page, with **Try again**: a folder holding only its PDF is a run ("Not Started").
- **Moving a run, a batch or a batch's PDFs to the Trash** takes their PDFs with them, and the confirmation says so.
- **The PDF's name** travels with it: names and Titles are kept by sha256.

**Runs made before this change** find their original as before, by sha256 in uploads/ and samples/. When such a run still reads the very upload a new run starts from (its estimate or "Start remediation" waiting, its first apply, an older batch's list of PDFs, or a finished run with no other copy), the new run gets a copy instead, and the upload stays listed. Moving a PDF in the upload list to the Trash lists only runs made before this change.

## A single run

1. **New run** opens a pop-up on the page. When the PDF already has a run, the pop-up says so first ("This PDF already has a run: t1 (Ready to Review). Open it"), so the same book is not paid for twice by accident. The pop-up has one field, **Run Name** (required), and **Get the estimate** and **Cancel**. There is no OCR language and no review choice: every app run stops for review, and the language is asked only when needed (see [The pop-ups](#the-pop-ups)).
2. **Get the estimate** queues a free job: intake, the audit and the cost estimate. It asks OpenRouter for prices and the credit (free calls; no content of the PDF is sent). The browser goes to the run's own page at once, which follows each step.
3. **Language of the Scanned Pages:** when pages need OCR, the estimate stops before any OCR and the run page asks their language (see [below](#language-of-the-scanned-pages)). Otherwise this step doesn't appear.
4. **The estimate card** says "Expected Cost: $0.31", then "Max Estimated Cost: $0.67 · Credit: $22.68", and **Start remediation**. Nothing else is there unless something won't be sent: an optional AI step left out for its cost (see [below](#when-an-optional-ai-step-is-left-out)), or word forms held back. When figure costs are based on the earlier model's results, a line under the cost says so and that the actual cost may be higher. Expected Cost is what to read first; it can also read "Not Available Yet" (see [What a run may cost](options.md#what-a-run-may-cost)).
   - A PDF with more than 100 images needs several AI requests (see [Files](files.md)). The second line then gives the whole PDF's maximum, every request together, and names the parts beyond the first request: "Max Estimated Cost: $3.13 for 6 AI requests, including $1.20 for the extra alt-text requests · Credit: …". Page readings (Hawaiian or CJK pages: "$0.40 for 12 CJK pages to be read by the AI") and the language tags join the same list ("…, including $0.34 for the extra alt-text requests and $1.63 for the language tags"). So do the [additional requests](digest.md#additional-requests) of a long book ("$2.90 for 5 additional requests about the rest of the book").
   - For a detected dictionary or catalog, the estimate card also summarizes suspected OCR misreads (regular books hide that note). The word forms excluded before the AI request have no note on the run page since #220: they are listed in `review.md` and the run's records, and "Add a word form" on the review page says when a form it finds is one of them.
   - When the free language step finds that the PDF looks like a dictionary or a catalog, a caution stands above **Start remediation**: the PDF looks like a reference book, such as a dictionary or catalog. These are not supported at the moment, so they need a lot of manual review, and with several of them it is better to try one on its own first. It blocks nothing and changes no cost or limit. A page layout like a dictionary's is not enough for it: the title, the headings or the word labels must point to one too. A dictionary keeps it when its dictionary settings are turned off.
5. **Start remediation** is the only button that leads to a paid request. It is shown only when the estimate fits the limits and the credit. A screen reader reads both cost lines, and every warning under them, with the button. See [What "Start remediation" checks](#what-start-remediation-checks).
6. **Progress:** the run page shows each step and the step running now. The run always stops after the AI request: every run the app starts stops for review (the terminal's `REVIEW=1` stays optional). The page announces "The AI's decisions are ready for your review" and shows **Open the review page**.
   - Focus moves to that button only when it is still where the page put it after **Start remediation**, and no key or click has happened since. Otherwise the page only announces it. This is the one exception to "focus stays where it is" ([Where focus goes](app-run-page.md#where-focus-goes)).
7. **"Finish review" applies at once.** The review page goes back to the run page, which shows "Applying the reviewed decisions" (or "Queued", with its place in line, while other runs hold the places), then the result: it loads by itself, or with **Show the result** when something on the page is in use. There is no "Apply" button: if the apply can't start or fails, the page says why and offers **Try again**.

The short name (`runs/<name>/`) comes from the PDF's file name, and is unique per PDF: a folder that already holds runs of another file (another sha256) gets "-2", "-3"…

**Personal information.** The app doesn't yet ask whether a PDF holds personal information. Such a PDF should never be sent to a cloud AI service. Until the app asks, a person decides before starting: a PDF with personal information is never sent to the AI service. That check is its own issue.

### The pop-ups

The New Run pop-up is a native dialog. Focus moves into it, Tab stays inside, a heading names it ("New Run"), and **Cancel** or Esc closes it, changes nothing, and gives focus back to the button that opened it. A refusal is shown inside it, under the name field when it is about the name.

"New run of this PDF" opens the same pop-up, which says what it does:
- from a batch's PDF: "This makes a separate single run with its own copy of this PDF. The batch and its run are not changed."
- from a run: "This makes a separate run with its own copy of this PDF. The run it comes from is not changed."

While a pop-up is open (New Run, New Batch, a Trash confirmation), the page behind doesn't scroll, and it is where it was when the pop-up closes. The old `/new` and `/new-batch` addresses go to the home page.

### Language of the Scanned Pages

When the language of scanned pages matters for OCR, the run page asks for it (#37), with its suggestion preselected and the evidence in plain words: "Of the 3 scanned pages checked, 2 look like Japanese; 1 has no text to read (a picture or a cover)". The rules are in [Intake](intake.md).

- Japanese kana → Japanese; Korean (Hangul) → Korean; Vietnamese letters → Vietnamese.
- Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) with no kana, or more than one CJK script: nothing is preselected. The local check never guesses between Japanese and Chinese: a person picks Chinese (Traditional), Chinese (Simplified) or Japanese, or asks the AI for a suggestion first (below).
- Another script, or text whose script couldn't be told: asked, with English preselected when the text layer is Latin.
- **Not asked:** the Latin script only, or no text to read on the scanned pages (a cover, a picture). The run goes on as before, OCR'd as English.

A Hawaiian, Ilokano or Bikol scan is Latin script, so it is read as English too. Lost ʻokina or kahakō are caught at "OCR Text Approval"; the catalogue language (part 2 of #37) is the later fix.

**Suggest language with AI (#211).** When nothing is preselected (Han characters with no kana, mixed scripts, another script, and the two stops below), a single run's page offers "Suggest language with AI". It first works out, free, what the check could cost at most and shows it: "Check 4 scanned pages with AI (up to $…)?", with "Check with AI" and "Cancel". "Check with AI" sends up to four scanned pages, as images, to Claude Sonnet 5.6 in one request (about $0.02 a PDF); the provider is asked not to keep them (`data_collection: deny`). The answer is one of the languages offered, or none:
- **A language:** it is preselected, with the AI's reason, the pages it read, and the verdict line (`, check before selecting "Continue." AI's Verdict: <language>`). Up to four sampled page thumbnails are shown leveled in a row right away (with captions underneath citing `PDF N` or `PDF N (printed page X)` and click-to-zoom). Nothing changes until a person selects "Continue".
- **A language the stop pages contradict** (the two stops below): nothing is preselected; the AI's line says why, ends "Choose the language below.", and is followed by the same verdict's words (` AI's Verdict: <language>`).
- **None:** "The AI check couldn't pick one language from pages …: <the AI's reason>. Choose the main language below." The AI answers none when the pages hold substantial text in two East Asian languages, or too few characters to tell.

The check is asked once per PDF: its answer is kept for that file (its sha256) and shown again instead of a new request. It is not offered in a batch, or when no AI key is set (a note says so). What it cost counts toward the PDF's limit and appears in review.md's cost line.

**Continue** starts the estimate again with that language. English is intake's own default, so the run is exactly what it was before the question existed.

**Read the scanned pages again (#121).** A PDF that already has OCR text is not asked about the language before the estimate. When intake finds that its OCR text lacks marks the page images show, the run page asks once, after the estimate: "This PDF already has OCR text, but it seems to have lost characters that the page images show…", with **Keep the existing OCR text** preselected.

Keeping it continues with the estimate already made. Choosing a language gets a new estimate with the pages read again by OCR; the page images stay exactly as they are, and the new text requires "OCR Text Approval". A PDF in a batch is not asked this yet (from the terminal: `REOCR=1 OCR_LANG=…`).

When the OCR text lacks Chinese, Japanese or Korean characters the page images show, the run stops before the estimate instead: those pages would otherwise reach the AI as pictures of text.

The run page asks "Language of the Scanned Pages" with nothing preselected: "This PDF already has OCR text, but the page images seem to show Chinese, Japanese or Korean text that it lacks. From the pages below, see if they hold such text and choose its language…". Up to four sampled pages appear right away in a leveled row (each clickable to zoom), with captions underneath citing `PDF N` or `PDF N (printed page X)` and what the check read on flagged pages, plus the script the check read by page: "Japanese kana were read on page 35.", "Korean Hangul letters were read on …", or "Only Han characters (…) were read on …, which can be Chinese or Japanese." (a run stopped before this was recorded shows no such line).

**When the signal is weak on every page found,** the question says that the page images *may* show such text, marks each page "a weak signal", and explains the number: "One weak page doesn't stop a run, but this PDF has 4, and 4 or more do."

**"Pages to Read Again" (#227)** stands under the list. It names the pages found and the pages next to them, and offers two ways:
- **Only these pages**, preselected, with the page numbers in a box. Pages can be added or taken out, for example "35-37, 41". A page that isn't read again keeps its existing OCR text and may still lack characters.
- **The whole PDF (N scanned pages)**, for a PDF with such text throughout. Reading a page again can lose its small note numbers, which the question says.

When the existing OCR text is doubtful throughout, only the whole PDF is offered, with the reason. With "Keep the existing OCR text" chosen, the part is off. Pages kept at an earlier stop stay kept either way.

**A language the characters speak against (#227).** When the check read Han characters and no Japanese kana or Hangul on the pages it named, a note appears beside the list while Japanese is chosen, and again in the confirm dialog. Japanese text usually has kana, but a list of names may have none. The note changes no choice, blocks nothing and names no language as the right one. It is absent when any page has kana or Hangul, when the Japanese language pack was missing during the check, and for a run whose intake came before the characters were counted. The same note appears for scans without text when their first check found Han characters and no sign of kana or Hangul. "Use for all waiting PDFs" names the PDFs it applies to after they are answered.

A second note covers the reverse: the check read **kana or Hangul**, and the language chosen doesn't cover them. It appears with Chinese chosen when kana or Hangul were read, and with Japanese chosen when Hangul was read. It names the pages, and says that OCR in that language may lose or misread such characters, which can also be a quotation or misread print. At least 3 such characters on one page are needed: one or two are often misread print. Pages with only one or two each count together when they hold at least 6 in all and at least one for every 4 pages counted. So two kana on each of 20 pages give a note, and a few strays in a long PDF don't. Each page is counted once. When the first check of scans without text finds them in the text of the PDF's other pages, no page is named, and the minimum is the same. A weak reading, or one set aside as a stray page, gives no note.

When several languages are chosen, they are looked at together: a script that one of them covers gives no note. The lists offer one language with English. Others, such as Japanese with Korean, can be set with `OCR_LANG` from the terminal.

**What it doesn't catch: Korean chosen for pages with kana.** The notes only look at a choice of Chinese or Japanese. With Korean chosen, kana on the pages give no note, before or after OCR, although Korean OCR can't read them. Compare the pages with the language chosen. "OCR Text Approval" is still required for the new text.

**After the pages are read again,** the estimate (on the batch page, the PDF's line beside the cost) says when a page the check named was read as Japanese and its new text has Han characters and no kana, or when the new text holds none of the characters the check read, in any language. It also says when the check read kana or Hangul on a page, the language chosen doesn't cover them, and the new text holds fewer of them. That applies to pages without text too, when their stop was answered with a language. The pages are named before anything is spent. The report and the review page's "OCR Text" section repeat it page by page. Only pages that were compared are named. The check counts characters and doesn't read the language: Chinese print read as Japanese can gain a few false kana, and then no note appears.

"Suggest language with AI" is offered here as on any question with nothing preselected. Its answer is preselected unless the script the check read on the stop pages contradicts it: kana read allows only a Japanese answer, Hangul only Korean, and Han only any Chinese or Japanese answer. On a contradiction the AI's line is shown with why ("The AI suggested Chinese (Traditional) and English from page 4 (…), but the check at intake read Japanese kana on page 4, which doesn't fit that answer, so nothing is selected. Choose the language below. AI's Verdict: Chinese (Traditional) and English") and the list stays unselected.

Under the list, each answer explains what it does: choosing a language re-runs OCR on the pages chosen (or on all N pages with OCR text), CJK pages are then read by the AI with their cost shown before anything is spent, and the new text requires "OCR Text Approval"; "Keep the existing OCR text" leaves the current OCR text untouched (for cases where the PDF's text layer is already satisfactory or the flagged pages are false alarms, such as a map or chart). Selecting "Continue" asks first in a confirmation dialog: "Re-run OCR?" ("Read PDF 4-6, 12 again in Japanese and English?", with what happens to the other pages and to a page found that was taken out of the list) or "Keep the Existing OCR Text?" ("Keep the existing OCR text on pages 35 and 41?"). Nothing starts before that confirmation. A language choice is recorded with the date and the pages in `_intake/reocr_stop_answer.json`, and intake copies it into its record as `reocr_choice` when it reads the pages in that language; review.md shows it as "Language chosen at intake's CJK stop" and the review page's "OCR Text" section names it. Keep writes `_intake/cjk_keep.json` (the pages, the date, and the counts), gets a new estimate with those pages left as they are, and is recorded as `reocr_choice` with the answer `keep`; Keep sends each page to the AI as a picture, and review.md lists the kept pages ("CJK text not in the layer"). If the new estimate stops on other pages, the question comes back with them; the pages kept before stay kept.

A PDF in a batch is asked the same question on its row of the batch page, with its pages' images, the notes, and the same confirmation dialog; "Use for all waiting PDFs" skips it, since each stopped PDF requires its own confirmation. A language goes into the batch's `ocr_langs.tsv` row for that PDF with `REOCR=1` or the pages to read again (`REOCR_PAGES`); Keep puts its pages there (`KEEP_CJK_PAGES`); `batch_api.sh` reads them per PDF. The PDF's stopped card ("Stopped: Needs a Person") names the batch page instead of giving commands.

The full intake still checks every page to be OCR'd for Chinese, Japanese or Korean text. When it finds some and the chosen language has no CJK pack, the PDF stops as before, and the same question comes back with that evidence, offering only the CJK languages.

**In a batch,** each waiting PDF has its own row with its list and **Continue**. With two or more waiting, each row also has **Use for all waiting PDFs**, which gives the language chosen on that row to every PDF still waiting.
- A PDF whose question doesn't offer that language keeps its question, and the page names it. (Intake's CJK stop offers only Chinese, Japanese and Korean.)
- Nothing is preselected for a PDF with Han characters alone: the person chose the language.
- The page follows the estimates while you answer. A language chosen but not yet sent stays chosen when the page is drawn again, and the page isn't redrawn while a language list has focus.
- After **Continue**, focus goes to the batch's status heading; no notice repeats it.

### When the credit couldn't be checked

An estimate reads the OpenRouter credit (free: nothing of the PDF is sent). When that read fails, the run or batch page says why, in place of "Start remediation", and offers **Check credit again**:
- the app has no key: whoever looks after the app adds it
- OpenRouter refused the key (HTTP 401 or 403: revoked or replaced): whoever looks after the app checks it
- OpenRouter couldn't be reached: check this computer's connection
- the key bills an AI provider's own account, has no spending limit, and there is no prepaid credit: nothing says how much is left, so whoever looks after the app sets a limit for the key at OpenRouter. (On the command line, `run_api.sh` then shows "Credit: Not Checked" and goes by the dollar limits alone, as for any credit that can't be read)
- any other answer: try again in a moment

OpenRouter gives the account's balance to some keys only. When it gives just the limit of the app's key, the page shows "Credit: Up to $30.35 (the limit of the app's key; the account may hold less)". A key that bills an AI provider's own account (OpenRouter's "bring your own key", BYOK) shows the same once it has billed that account, or when no prepaid OpenRouter credit was ever bought, because its requests aren't paid from the prepaid balance. If the account does hold less, OpenRouter refuses the request (error 402, nothing is charged). The checks below use that figure like any other.

**Check credit again** reads the credit now and keeps it for 10 minutes. When it fits, "Start remediation" comes back. Every check below still applies to it, and the estimate's fingerprint never covers the credit, so nothing else changes.

The advice under a refusal fits its reason: not enough credit says to add credit, a limit says to raise it or use fewer PDFs, and a credit that couldn't be read never says either. The reason stays on the page (it has no ×) while it is why "Start remediation" is missing.

### When an optional AI step is left out

The AI reading of scanned pages and the language tags are optional. One that could cost more than its limit is left out, and the PDF is processed without it. The run page says so in orange under the cost, before anything is paid, and a screen reader reads that line with "Start remediation". The batch page lists each PDF it concerns by name.

For a step over its own limit, the line reads:

> The AI reading of scanned pages is left out of this run: it could cost up to $36.00, more than its limit of $25.00. The PDF is processed without it, and it can't be added to this run later. To include it, raise "AI Reading of Scanned Pages" to at least $36 on the Settings page, then get a new estimate.

- **To include it,** raise what the line names on the [Settings page](home-settings.md#spending-limits), then select **Get a new estimate** beside "Start remediation" (**Get new estimates** on the batch page). It is free. Do this before "Start remediation": a step left out can't be added to the run once its work order is made.
- The line follows the limits as they are now. When the whole PDF wouldn't fit either, it also names "Per PDF", with an amount that covers what was spent, the work order and both optional steps. The other optional step isn't counted when it is too large to be included itself, and when both together need more than the Settings page accepts for "Per PDF", the amount is for the step the line names. The page readings are fitted in first, so when they would leave no room for the language tags even then, the line says that the tags can't be included. When the limits have been raised far enough, it only says to get a new estimate. When the amount is more than the Settings page accepts, it says that instead.
- **A limit raised on the Settings page also applies to later runs,** until it is lowered again.
- **Including the page readings leaves less room under "Per PDF" for the language suggestions,** so some word forms may be held back (not sent and not tagged). The page says so under the cost, before anything is paid (see [Languages](languages.md)). Raising "Per PDF" as well makes the room.

A step that fits its own limit, but not the PDF's together with the work order, is named too. It needs only a higher "Per PDF": the page counts it again as soon as the limit is raised, without a new estimate.

### What "Start remediation" checks

At the click, the app checks:
- that the estimate shown is the estimate on disk. A change is refused: "The estimate changed since it was shown. Look at the new estimate."
- that the model and prompt are still the ones the estimate used, and the model is a Claude model. A change is refused: "The estimate is out of date. Get a new estimate."
- the limits and the credit
- that the PDF is still the one estimated (its sha256)

The request is then sent, bound to the estimate shown: it can't spend more than the Max Estimated Cost on the card. Details are in [For developers](#the-spend-gate).

### Try again, Get a new estimate, Continue

- **Try again** is decided from the run folder. When a complete AI reply is saved, the run goes on with it, free. Language suggestions and page readings that didn't finish are not sent then: the review page's card shows **Ask the AI again** with their cost. Otherwise the app gets a new estimate first, and a new request needs **Start remediation** again. A free rerun that would reach a new request stops before it, and the page says to get a new estimate.
- **When a run stopped during its figure requests,** "Try again" asks for a new estimate first: what it spent is logged and counted toward the PDF's limit.
- **Continue** appears when the estimate found a saved reply: "No AI request is needed".
- **Finish from the saved reply** appears when a cost record of the PDF or its batch is damaged and the AI's reply is saved. It is free and sends nothing. The heading then says "Not Ready to Start", because nothing else can be started from that run (see [When a cost can't be read](files.md#when-a-cost-cant-be-read)).
- **Get a new estimate** appears when the estimate is stale (the app restarted before the paid request started; the card is then headed "Waiting for a New Estimate"), when the run can't be sent under the limits or the credit, and beside "Start remediation" when a step is left out for its own limit (see [above](#when-an-optional-ai-step-is-left-out)).
- **New run from the saved reply** appears on a finished run that can no longer be reviewed, because the pipeline changed since. It makes a new run of the PDF from its saved reply, free, on today's code, stopping for review. It is refused for a cleared PDF.
- **A run made from the terminal** (an estimate-only folder, for example) is listed and opens, but its page offers no "Start remediation", Get a new estimate or Try again: its settings are not known to the app. It says to start a new run of the PDF from the home page.
- **A PDF in a batch** has no "Start remediation" of its own: its page points to the batch page, where the batch is sent. Its page is headed "Batch".

## When a run stops

The card says "Stopped:" with the reason in plain words, or the step and the reason ("Stopped at the AI request: the saved reply doesn't fit this PDF"), one sentence on what it means, and **Next Steps** with the buttons that apply. A closed **Details** is for whoever looks after the app: the step, the exit code, the tool's own error line, the record that holds it, and where the full log is. Tool text and commands appear only there. [Troubleshooting](troubleshooting.md#runs-started-from-the-app) lists every case.

## For developers

### Commands the app runs

- **Get the estimate:** `ESTIMATE=1 ASK_LANG=1 bash run_api.sh <book> <name> <run name>`: intake, the audit and `decide.py --dry-run`.
- **A batch's estimates:** one per PDF, `ESTIMATE=1 ASK_LANG=1 RUN_DIR=runs/batches/<label>/<name> bash run_api.sh …`, exactly batch_api.sh's own estimate step. Before them, the app writes the list of PDFs `runs/.app/batches/<label>.books.txt` (one `<short name> <absolute path>` per line, the path its own copy; names unique in the batch; a path with "#" or "|" is refused) and the batch's record `runs/.app/batches/<label>.json`.
- **A batch's Start remediation:** `AUTO=1 REVIEW=1 JOBS=… BATCH_MAX_USD=<total, rounded up> MAX_USD=<largest book's call> MODEL=… bash batch_api.sh <label> <book list>`. When the batch has run before, the start adds `RETRY=1`, so only the unfinished PDFs are sent.
- **After a batch PDF's apply:** `SUMMARY_ONLY=1 bash batch_api.sh <label>` writes the summary again.
- **Try again with a saved reply:** no `AUTO`, with `REVIEW=1`.

**Batch OCR languages.** A batch PDF's answer is kept in the batch's record (`langs`) and, when it isn't English, in the batch folder's `ocr_langs.tsv`, which batch_api.sh reads to give that PDF its own `OCR_LANG`. English leaves `OCR_LANG` unset. A partial move to the Trash removes the PDFs from the list file, the record and `ocr_langs.tsv`.

**Language detection.** `intake.py --languages` writes `_intake/languages.json`. It does page triage and intake's own script detection: the text layer's scripts and Tesseract's on up to 5 scanned pages. There is no text-layer test and no OCR, so it takes seconds. The catalogue language (part 2 of #37) is not read.

### The spend gate

`webapp/spend.py` is the one gate every "Start remediation" goes through, at the click:
- The estimate fingerprint covers the estimate (without the credit), the request, the digest, the model and the prompt.
- `decide.py`'s model and prompt are read from decide.py's source, never by importing it. decide.py's dollar limits hold for every model, but the app sends only with a Claude model, whose estimates were compared with real bills.

The spend job is then `AUTO=1 MAX_USD=<bound> MODEL=<the estimate's model> REVIEW=1 [OCR_LANG] bash run_api.sh …`. Its settings are copied from the estimate's own job, so intake and the audit are reused. It is marked paid, with the fingerprint in its job file.

**How the limits are bound:**
- `MAX_USD` is the largest request's worst case shown, rounded up to the cent from the stored value plus 0.0001, never above the limit. `run_api.sh` passes it to `decide.py --max-usd`. It binds decide.py's estimate, not the bill; the worst case allows the input 25% over its estimate (billed input has run up to 14.4% over it).
- Every PDF also gets `BOOK_MAX_USD`: its whole worst case plus what previous attempts in the same folder spent, bound the same way and never above the limit per PDF ($50 unless the settings change it). The whole worst case includes the page readings and the language step only when they fit with the work order; one that doesn't is left out of the estimate and the run (see [The limit per PDF](options.md#the-limit-per-pdf)).
- A batch binds `BATCH_MAX_USD` to what it has already spent plus the sum of its PDFs, `MAX_USD` to its largest request, and `BOOK_MAX_USD` to its largest PDF.
- A batch binds each PDF's language step to its own estimate shown (`LANGUAGE_MAX_USD`, rounded up the same way, never above the batch's cap), not to the largest PDF's: a PDF whose estimate held word forms back for the room left in its own limit sends no more in the real run than its estimate showed. `BATCH_MAX_USD` is checked before the batch starts, so each PDF keeping to its own estimate is what keeps the batch within the amount shown.
  - A PDF whose language estimate is missing, unreadable or sends nothing is bound to $0.00: its estimate showed no language cost, so nothing is sent, and word forms found later are held back and hold the review: the batch passes the count of word forms that PDF's estimate held back (`LANG_HELD_SHOWN`, 0 here), and more held back after the work order holds its review (see [Languages](languages.md)).
  - Only a refused estimate keeps the batch's value, since the real run then refuses the step on its own.
- Every Spend also passes the real limits for one thing only, the doubled retry of a figure request cut off (`FIGURE_RETRY_MAX_USD`, `FIGURE_RETRY_BOOK_MAX_USD`; see [What a run may cost](options.md#what-a-run-may-cost)). The first send of every request stays bound to the estimate shown.

**The paid-path rule** (`webapp/jobs.py`, where every job is made): `AUTO` appears only in a spend, batch or ai-retry job that is paid and carries the fingerprint. A paid job is never a follow-on (`then`) of another job. A paid job still queued when the app starts becomes "Waiting for a new estimate"; a new estimate or **Dismiss** ends it, so a restart never leaves a run blocked.

**The credit check** (`webapp/credit.py`) reads the same two OpenRouter endpoints decide.py reads, and keeps the result in `runs/.app/credit.json` for 10 minutes. Both cost lines are tied to the Start remediation button with `aria-describedby`.

### Uploads

The PDF itself is sent, and four checks come first, each required: it is sent as a PDF, by the app's own page (a header only the app's page sets), to the app's own address, and with a stated length within the limit (`upload_max_mb`, 1 GB by default).

- It is written to `uploads/.incoming/<random>.part`, hashed as it arrives, and must start like a PDF (`%PDF-`).
- It gets its final name with a link that fails when the name exists, so it is never replaced. One lock covers the check for the same content and the link.
- Free space is checked first (the size plus 100 MB), and an upload that stalls for 60 s ends.
- A note beside it, `uploads/<name>.json`, keeps the original name, size, sha256, pages, and when it was added.

Moving a PDF into a run's folder is a rename on the same disk. A copy for "New run of this PDF" is written under a temporary name, checked by sha256, then renamed.

### Failure cards

`webapp/failures.py` holds every "Stopped:" case as a table by step, each matched string checked against the tool that prints it.
