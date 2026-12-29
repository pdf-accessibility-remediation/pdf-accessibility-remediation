---
title: The OCR text
parent: Reviewing the work order
grand_parent: Review and ship
nav_order: 5
---

# The OCR text on the review page

When a PDF's text came from OCR, a reviewer approves that text, or not, on the review page, and can correct the text of a page where it differs from the scan. This page explains what the OCR Text section shows, how its verdict is recorded, and how a correction is made and attached. Internals are at the end, under [For developers](#for-developers).

## The OCR text

A PDF whose OCR text needs a reviewer's approval has an **OCR Text** section on the review page, after **Session Notes**. That happens when intake added OCR text, or flagged the PDF's existing OCR layer (doubtful, unusable, missing diacritics, or not checked).

Approving it is part of "Ready to ship?", because a person must approve AI and OCR output before it ships. The text is shown as OCR read it. Where the finished PDF holds other text, that text is shown first: it is what an approval covers. Where a page's text differs from its image, the reviewer can type the page's text as the scan prints it ([Correcting a page's text](#correcting-a-pages-text)): the corrected words then replace the OCR's in the PDF's text, for search, copying and screen readers, and the page image stays as it is. The verdict approves or rejects the text with its corrections.

### What the section shows

**In plain words.** The section is for library staff, so it names no files, codes or tools. It opens with what to do: "Compare the text with the page image. Where they differ, select **Correct the text**." The fold **How Corrections and Approval Work** holds the rest, and stays open or closed as it was left until the page is reloaded. It says what intake did ("During intake, OCR added text to 6 pages, read as Chinese (Traditional) and English. PDF 1 is a picture with no text."), with the languages named from OCR_LANG as on the **I can read …** box. Or it says what the check of the PDF's existing OCR text found. Examples in a finding follow "ex.".

**Words that look misread and have no reading (#224).** On the review page, a line says how many there are ("89 words that look misread have no reading. Show them"). The link opens **Add a Decision** on those words, the most frequent first, each with how often it stands in the book. The number goes down as readings are added. The OCR-only page doesn't have the line, because decisions aren't made there.

**Accent marks the PDF's existing OCR text lacks (#71).** When intake found the existing OCR layer missing the accent marks a new
OCR scan finds, a sentence under the fold says how many, on how many of the sample pages ("On 9 of the 10 sample pages …"), and
links to each page that lacks them, after "Pages with missing accent marks:" (a link opens **Pages** first). When accent marks were
not compared on some of the sample pages, a last sentence names those pages and the reason: too little text, math on the page,
or an existing OCR text that differs too much from the new OCR scan. A run made before intake saved the reason doesn't have that sentence.

For example: "On the 6 sample pages checked during intake, a new OCR
scan found 222 letters with accent marks (ex. ā, ǐ), and the book's existing OCR text has none of them." With some marks in
the text it says "about 94 of every 100 … are missing (222 found, 14 in the text)".

The sentence ends by asking for the text to be
corrected before it is approved, with **Not Approved** or **Sent to a Language Reader** until then. The count is an
estimate: the new scan finds marks only roughly, and only on the sample pages. review.md's "OCR text reviewed by a
person" row says the same. How the text can be corrected: [What OCR words fix, and what they only report](ocr-words.md#what-ocr-words-fix-and-what-they-only-report).

**Check Before Approving (#227)** stands above the verdict when intake marked pages: printed sideways, text in pieces, note
numbers or characters that may be missing, pages whose new text speaks against the language chosen for the reading, and what the checks did not cover. Each page links to its card, which repeats the
reason. When the OCR text requires no approval, the section isn't shown, and the report lists these pages. The findings
are likely, not certain, and never change what "Ready to Ship?" asks for.

**Each page listed** shows the page image, whole and in its own proportions, next to its text, as it is in the PDF the run worked on. Pages listed are every page intake added OCR text to, every page marked as above, and, for a flagged layer, the pages the layer test scored. Under each are intake's findings for that page:
- words read by OCR
- words and symbols that look like junk ("33 of 374 words and symbols look like junk (9%), ex. TC# ® * MR & #1")
- Chinese, Japanese or Korean characters, text set vertically, two printed pages on one PDF page
- for a flagged layer: how much of the book's existing OCR text differs from a new OCR scan, letters with accent marks in each, and how many of the words confidently recognized by the new scan are missing from the existing text

The percentages can be slightly off from the text the card shows: the check and this page read the same OCR text with two different tools of the pipeline.

**Two texts on one page (#227).** In a finished run, a page whose text in the finished PDF is not the text OCR left shows both: "Text in the Finished PDF" first, then "Text as OCR Read It". An AI reading, a corrected word or a word that is no longer read makes the difference. A correction still starts from the OCR text. Where the two are the same, the page shows one text, "Text in the PDF".

**OCR Words No Longer Read (#227)** lists, page by page, the OCR words that an AI reading of the page replaced. Most are misreadings, but a printed name, number or sign can be among them if the AI left it out.
- A page opens on selection, with its image and the AI's reading beside the words. "May Be Printed" comes first: these are the words to compare with the page. "Other Words" holds the rest.
- Each word shows what is read instead, its line and what happened: the AI's reading took its place, it was taken out and nothing took its place, it was a small reading aid above a line, or it is still in the PDF but is not read aloud because the approved reading of the whole page is read instead.
- Every word is listed. A result made before the full list was kept says how many words are missing from it.
- There is nothing to approve here, and nothing is sent. If a printed word is missing, note the page for a language reader.
- **Before anything is applied** the same list is a preview: "Preview: OCR Words the AI's Readings Would Replace". It comes from the trial run the review already makes, so it costs nothing more. A page whose reading was changed on its card, or that has a correction, isn't in the preview, and is named.
- **When the list wasn't shown before an approval**, or is another one once the readings are attached, a notice stands beside the verdict: "This approval was given before the AI's readings were attached. N OCR words were replaced since." **See the replaced words** opens the list. "Ready to Ship?" and review.md say the same. The approval stands; a new verdict removes the notice. With nothing replaced there is no notice.

**Lines That Run Across Columns (#227)** stands after that list when a page with columns or a table was read by the OCR as one line across two texts. It lists, page by page, every such line on which the AI's reading was matched part by part.
- A page opens on selection, with its image and the AI's reading beside the entries. The lines of the reading that were used are marked.
- "Compare First" holds the parts where the OCR and the AI differ most (under 80% alike). "Other Parts of Lines" stands last and holds the rest ("Parts of Lines" when nothing is under "Compare First"). These are not checked: one wrong character in a long line is listed there, so compare them with the page too. Each part shows the OCR's text, the text a screen reader reads, the AI's line it was matched to, and the whole OCR line. Numbers, signs and Latin letters usually stay as the OCR read them, so they can differ from the AI's line and from the page.
- "OCR Words That Stayed" holds the words that were left as the OCR read them, because the AI's text for them could not be placed.
- Three things can be wrong: the AI left a line out and a similar one is read in its place, the AI misread a character, or a word that stayed holds stray characters or is read twice.
- The list shows where to look, not which character is wrong, and an entry can be correct. There is nothing to approve here, and nothing is sent. If the text is not what the page prints, note the page for a language reader.
- Before anything is applied, the same list is a preview: "Preview: Lines That Run Across Columns". It comes from the same trial run.
- In the report, a grey note on the "CJK page readings" row under "Deferred" says how many entries there are, how many to compare first and on which pages.

**Show Another Page** shows any other page that requires approval ([which ones](#the-verdict)) and, for a flagged layer, any other page with the PDF's existing OCR text. The page takes its place among the others in page order, and stays until the review page is reloaded.

**OCR words** on a page are listed with their reading, linked to their card: they are work-order decisions, approved there, not here. The audit keeps only the first 3 pages of each word form, so a page's list can be incomplete.

**The text's language** is marked for screen readers only when OCR_LANG names one language; otherwise the page says why it is not. It is never guessed.

### The verdict

**Current Verdict** heads the section, with **Record: Previous Verdicts** folded right under it. A verdict keeps its choice's name: "Current Verdict: Approved by Kim on 2026-10-31 …", "Not Approved by …". The header's status line says "OCR Text: Approved". When verdicts name pages, it has a line for each part of the PDF: "PDF 1-5: Approved by Kim on …", "PDF 9: Not Approved by Lee on …: …", "PDF 6-8, 10-16: Not Reviewed" (#227).

The OCR verdict is not one of the decisions: it is not counted in "N of M cards reviewed", or in Finish's count of decisions not reviewed.

The choices:
- **Approved** counts for the pages named, or for every page when "Pages" is empty. This part of "Ready to ship?" passes once every page that requires approval has it. For pages in a non-Latin script (CJK, kana or Hangul, or OCR_LANG naming such a language), it needs **I can read …** ticked. That is an ability, not "I have read"; the record keeps "reads …". The language comes from OCR_LANG, or from kana or Hangul, else "the language of these pages".
- **AI Readings of Whole Pages** (CJK pages only, [CJK OCR](cjk-ocr.md)): a page whose AI reading matched too few of the OCR's lines is shown with its reading beside its image and two choices, with neither chosen beforehand (#227):
  - **Use this reading** approves exactly the wording shown. It goes with **Approved** and **I can read …**, and the next Finish attaches the reading as spoken text.
  - **Leave it out** keeps the reading out of the PDF, or takes it out at the next Finish.
  - A reading that is in the PDF requires one of the two before **Approved** is recorded; the pages without a choice are named. A reading that isn't in the PDF requires none, unless it has to be chosen again (below), and one that no one ever chose never holds up an approval.
  - **A chosen reading is held to.** Once **Use this reading** is recorded, "OCR Text Approval" stays open until the PDF holds that wording, or until the choice is taken back with **Leave it out**. "Ready to Ship?", review.md and a note under the verdict name the pages: "an approved AI reading is not in this PDF yet: PDF 12 (finish a review of this book to attach it)". "To-Do" names the button that attaches it.
  - **A reading that can't be attached** is one for a page on which OCR found no words: there is nothing to attach it to, and another Finish gives the same result. The page says so and offers only **Leave it out**. If such a reading was chosen earlier, "Ready to Ship?" gives the reason, and recording **Leave it out** with **Approved** completes the requirement. A screen reader doesn't read that page's text, so review.md keeps the page on its list for a person.
  - **A reading that has to be chosen again** is one an earlier approval named, when that approval no longer stands for it. Either the approval is from an earlier version that didn't keep the wording and it can't be proved which one it was, or the PDF was made with another reading of the page or with none. "Ready to Ship?" then says "an approved AI reading is not in this PDF: PDF 12 (choose "Use this reading" or "Leave it out" with a new verdict)", and never that the next Finish attaches it. **Approved** requires one choice for that page. Where there is no reading to choose any more, a new verdict is enough, and a correction of the page answers it too.
  - When a reading that is in the PDF is left out, the choice is recorded and the text is not approved yet: the verdict is recorded after the next Finish, on the text without it. "Ready to Ship?" names the pages until then.
  - A reading changed on its card in the open review is an entry of its own, "Changed in This Review". Approving the old wording never approves the new one.
  - On a page with a correction there is nothing to choose: the correction takes the reading's place.
- **Not Approved** keeps it closed.
- **Sent to a Language Reader** keeps it closed, with an optional **Sent to** (a person or a team). "Ready to ship?" says "no (waiting for a language reader: …)", and What Needs a Person says "OCR text waiting for a language reader". The reader then records Approved or Not Approved.

**Reason** (needed for Approved and Not Approved) and **Pages** (optional, `381-386` or `5, 9-12`) are one line each. A `|` or `](` is refused, because they would break review.md's table or become a link in review.html. The page says each refusal in plain words ("The reason can't contain the character "|". Use another one, such as a comma or a slash.").

**A verdict that names pages is for those pages only (#227).** "OCR Text Approval" is met when every page that requires approval has it.
- **The pages that require approval** are the pages whose text OCR added, the pages kept as they are at the check for Chinese, Japanese and Korean text, and the pages with a correction. When the check flagged the PDF's own OCR text, or could not check it, they are all the pages with that text, not only the ones the check looked at. In such a PDF, the pages intake marked for a person (Hawaiian beside English, numbers in tables that can't be trusted, and the like) require it too. A run from an earlier version doesn't hold the list of pages with the PDF's own OCR text, so there the pages that count as text are asked for as well.
- **An empty "Pages" field is for every page.** The line under the field says what a verdict covers while the pages are typed, with the printed numbers where they differ: "This approves PDF 6-8 (printed iv-vi) only. PDF 9-265 will still require approval."
- **A long book** doesn't have to be read page by page. With pages typed, **Approved** shows the choice **Approve every page. I compared PDF 6-8.**, with the pages from the field. It is off until it is ticked, and other pages in the field take the tick away. The record then says "every page, checked on pages 6-8", so it stays visible how much was compared.
- **Approvals add up.** One for PDF 1-5 and one for PDF 6-10 cover PDF 1-10, also when two people gave them. A page belongs to the last verdict that names it.
- **Not Approved** or **Sent to a Language Reader** for some pages takes only those pages out of an earlier approval. For every page, it replaces the approval.
- **An earlier approval is kept only for pages whose text is still the text that was approved.** Where that can't be shown (an approval from an earlier version of the app), its pages require approval again.
- **I can read …** and the choices under **AI Readings of Whole Pages** are asked for the pages the verdict covers.

What is left is named in the same words everywhere: "Not Completed (PDF 1-5 approved by Kim on December 24, 2026; PDF 6-10 still require approval)". Pages with another verdict are said apart from the ones nobody has answered for: "Not Approved (PDF 3, by Lee on …). PDF 1-2, 4-5 approved by Kim on …", or "Waiting for a Language Reader (PDF 5, sent to Ann by Kim on …). PDF 1-4 approved by Kim on …".

**Record verdict** writes it at once, on its own, and the page stays open. The verdict goes to intake's record, and for a finished run to the report: review.md's "OCR text reviewed by a person" row and Overview, and review.html. Its date is the day it is recorded, not the day the page was opened. "Recorded: …" then says the verdict and the report's "OCR text approved" line, until the verdict's form is changed again.

**An approval ends** when a later Finish puts other text into the PDF than was approved. The section then shows no current verdict, says who had approved, on which pages the text differs and why, and the approval moves to **Previous Verdicts** ([The text an approval covers](#the-text-an-approval-covers)). Every page that changes after that is added to the list, until a new verdict. A page that holds the approved text again comes off it ("When the approval comes back", under [Correcting a page's text](#correcting-a-pages-text)).

**An approval from an earlier version** is checked the same way before the next Finish. When the PDF was made after it and a page's text is not what was approved, every page that shows the requirement says so: "Not Reviewed (approved by Kim on December 10, 2026, but this PDF holds text that changed after this approval: PDF 12 (compare this page with the scan, then record a new verdict))", or "… but this PDF holds an AI reading that no one has confirmed: PDF 12". When the text is the same, the approval stays as it is. When the approved result is gone, the reviews made after it are read: a later review that attached another reading, one that started again from before the approved version, or records of the later reviews that are incomplete or don't agree ("… the records of the later reviews of this book are incomplete or don't agree …") keep the requirement open ("… but this PDF may hold text that changed after this approval: PDF 12 (a later review changed the OCR text, and the text this approval was given for is no longer kept to compare with it: …)"). So does a review session whose record can't be read ("… the record of a review session of this book can't be read …"). Only when nothing that is left shows a change does the approval stay, saying that it could not be compared. A change made by the pipeline's own code, with every record of the approved version gone, can't be seen this way.

**A review session's record that can't be read** (cut off or damaged on disk) is never treated as missing and is never written over. The run page names it above the list of sessions. While it is there, "Review again", "Apply", "Discard" and "Clear this PDF's files" are refused in plain words, "Clean up space" isn't offered, and its number is not given to a new session. When it is newer than the current result, "Mark as shipped" is refused too, since it may be a review that waits to be applied. Whoever looks after the app can put the file back from a backup; nothing else changes.

**"Approved" means the text in this PDF.** While the PDF holds text that the approval doesn't cover, the header, **Current Verdict**, the section list and the "Finish Review" dialog say "Not Reviewed", and **Current Verdict** adds "The approval by Kim on December 10, 2026 does not cover all the text in this PDF." **Not Completed** names the pages and what to do. An approval of which only an attachment is missing stays "Approved", with what is still to be attached: the person's decision is as it was.

**A page that shows an older state** can't record a verdict: nothing is recorded, and it asks to be reloaded. That is a page open in another tab or window while a verdict, a choice, a correction or the PDF changed, or while the list of replaced words it shows became another list. The page a person works on keeps itself up to date: after each of its own saves it shows the readings and the list of replaced words as they are then, and the next verdict counts without a reload. If something was recorded in another window meanwhile, the page says so under the verdict.

During a first review (`REVIEW=1`, before the run is applied), only intake's record gets it; the report shows it after the apply. Discarding the session does not undo it.

In the section's gray helper lines, the names of buttons, choices and sections are in semi-bold, without quotes (elsewhere on the pages such names are in quotes). Each radio button is centred on its choice's name.

### Scanned pages without OCR text

Intake keeps no OCR text on a scanned page whose text looks like noise: fewer than 15 words, or fewer than 60% of its tokens are words ([Intake](intake.md#4-ocr)). Most are pictures. Some are title pages, part openers or short pages with real text. A screen reader reads only the picture's description there, so a person decides about each page (#227). "Scanned Pages without OCR Text", above the verdict in the OCR Text section, lists them, and the side list says how many have a decision. Each decision is recorded at once, like a verdict.

**The three answers:**
- **"Keep as a picture":** the page holds no text that has to be read. The description stands for the page.
- **"Restore OCR text":** the page has text. What OCR read is shown on the card, and goes back into the PDF at the next "Finish review", behind the picture. Nothing on the page looks different. The button is there only when the text was saved and can be put back. Two more things are asked, with nothing chosen beforehand, and "Restore this text" records them:
  - **What the picture shows.** "Only this text": the picture is hidden from screen readers, so that nothing is read twice. "More than this text": the picture keeps its description, also when the description repeats some of the text. That repetition is then listed to shorten; a figure is never left without a description.
  - **How it is read:** as paragraphs, or as a heading of a level. A heading takes all the text of the page, so the levels are offered only for a page with at most 15 words, such as a title page.
- **"To add by hand":** the text cannot be put back (OCR read nothing usable, or the text could not be saved when the PDF was prepared; the page says which). The page is listed for a repair outside the app, and stays open.

**The cover and its picture.** When PDF 1 holds one picture and the AI wrote an alt text for it, both questions stand on one card, with the alt text in a field. The first button is then "Keep as a picture and approve the description". The page's choice is recorded first, and the alt text is approved only after that. When one of the two can't be saved, the card says which, keeps the typed words, and the same button tries again. Before it records anything, the page asks the app for the page's current choice: what was saved already isn't recorded twice, and a choice that another person made meanwhile is shown instead of written over. The same button is on the picture's own card, under "Alt Text" ([Using the review page](review-page.md#the-cards)). "Clear choice" takes both back while they belong together; when one of them was decided again since, it takes back the choice of its own card only. A description that was decided on its own card first is shown above "Keep as a picture", to read only. The card doesn't ask for the alt text when the picture is a decoration, or when the page has more than one picture.

**What does not answer.** A verdict with an empty "Pages" field and "Approve every page" cover the pages with OCR text only. An approval of certain pages that names a page without text is not recorded, and the message gives the pages to enter instead. With "Approve every page", the field only says which pages were checked. Each page without text requires a decision of its own.

**Text that is put back requires approval** like any other OCR text. The page joins "Pages" in the same section at once, where its text can be compared and corrected first.

**"Clear choice"** takes a decision back. It is refused, like any other change, when another window changed the decision meanwhile: the page says so, and nothing is recorded until it is loaded again.

**Several pages at once.** Pages where OCR read no text at all, and nothing else points to text, stand on sheets of 20 small pictures. "Select all on this sheet" selects them, single pages can be taken out, and "Keep selected pages as pictures" records them. "Undo" takes back what was kept together on the sheet. The server checks each page again, whatever the browser sends. These stand on cards of their own and have to be looked at one by one, each with its reason:
- the first and the last page of the book
- a page that the contents list or one of the PDF's bookmarks names, the page after it (a bookmark can lead to the page before a part's title), or one that could not be compared with them
- a page where the check for Chinese, Japanese and Korean text saw any character, or that the check did not read
- a page whose description quotes words, or that has no description
- a page on which OCR read any text, or from a run that did not save what OCR read

**Runs from before this check.** Their text was not saved, so it cannot be put back: "Keep as a picture" and "To add by hand" are the answers, or a new run. A PDF that was already Ready or Shipped keeps its status, and "OCR Text Approval" shows a notice that names the pages. One that is evaluated from now on is asked about these pages like any other.

### Correcting a page's text

**Correct the text**, under each page's text, opens a box beside the page image, filled with the page's text one printed line to a line. The reviewer types the words as the page image prints them, keeps the order they have in the box, even where the page shows another, and selects **Save correction**. **Cancel** closes the box; with changes typed, it asks first. The reviewer's name in the header is needed, as for a verdict.

Beside the button, and in the open box, stands the note "Available for use — still in testing" with an "i" after it. The "i" opens "Details" when the pointer rests on it, or when it is selected with a click, a tap or the keyboard; "×" or the Escape key closes it, and what was typed in the box stays. "Details" says:

- where the words go in the PDF, and that the page image stays as it is
- which readers are tested and which are not yet (in full under [Tested so far](#tested-so-far))
- where a word the OCR missed is written
- where words in another language that the correction adds are listed: under "Languages", in "Found in OCR Corrections", as soon as the correction is saved or, from the OCR-only page, when the book's review page is next opened

**What the box starts from (#224).** The box holds the text the finished PDF has now, including the words the AI read from the scan. Only the words the reviewer changes there are recorded as the reviewer's; the AI's other words on the page stay as they are. In a first review, when there is no finished PDF yet, the box holds the draft PDF's text in the same way, as long as the draft was built from the choices as they are saved now ([Checking a draft PDF](review-finish.md#checking-a-draft-pdf-while-you-review)). Three cases start from the page's OCR text as intake left it:
- a first review with no such draft: when the AI read the page, the box advises building a draft PDF first
- a page with an approved AI reading of the whole page ([CJK OCR](cjk-ocr.md))
- a page whose correction was saved that way: it keeps that starting text until the correction is removed and a review is finished without it.

In those cases the reviewer's text takes the place of the AI's readings on that page, and the box says so when the AI read the page. The card of a correction saved that way says how to have the AI's other readings back: remove the correction and make it again, after a new draft PDF or a finished review when that is required for it.

When a correction is edited, the box holds the correction as it stands in the finished PDF now: an AI reading that was rejected or changed since the correction was saved is not in it, and the reviewer's own words are.

In a first review, a box that is open while a draft is built, or while the draft falls behind the choices, keeps the text it started from. When the page's text in the finished PDF changes while the box is open (someone else finished a review), the correction is not saved, and the page says to copy the typed text and reload.

A saved correction is recorded at once, on its own, like a verdict: who made it and on what day. It is not a verdict. One correction per page: **Edit the correction** replaces it, and **Remove correction** takes it back. The earlier ones are kept. A removal counts only for the correction the page shows: when another was saved since, in another window or by someone else, nothing is removed, even if its text is the same, and the page asks to be reloaded. Text that was typed and saved always counts.

**What the PDF then holds.** The correction is attached the next time the review is finished (**Finish review**, or the next Review again of a run reviewed on the OCR-only page). Each OCR word the reviewer changed is rewritten with the reviewer's words in the PDF's hidden text, at the same width, whichever program made the OCR text, so search, selection and copying give the reviewer's words, and so do screen readers that read the PDF's text. A much shorter word leaves the rest of the old word's room empty. A long one, such as a line OCR missed, is pressed into the room of the word it was typed after, and a search highlights that word. The words that were not changed stay as the OCR program wrote them, and the page image never changes.

In the few places where the PDF's text can't be followed letter by letter, the word keeps its OCR text and gets the reviewer's words as spoken text (ActualText) instead ([Where spoken text remains](#where-spoken-text-remains)). A word the OCR program drew in several pieces gets its correction shared over the pieces, or written whole in the first piece where the lengths differ much. A Chinese or Japanese line drawn in several pieces is changed letter by letter: the other letters keep their places, and where a letter is taken out, the ones after it move up. A correction of spacing alone ("ofthe" to "of the") is written too. The Finish dialog names the pages whose corrections it writes. When readings of OCR words were changed in the review, it also names the pages whose text changes with them (the first ten, then how many others), and says that "OCR Text" will require a new approval.

**A word OCR missed.** Where OCR left a gap on the line for a word it did not read (the space the printed word takes), the reviewer's word is written into that gap as hidden text of its own, at the gap's width, so a search finds it where it is printed. Where there is no gap (the word before was misread too, or the OCR set the next word against it, as it does with Chinese, Japanese and Korean characters), the missed word is written with the word before it, and a search highlights that word instead. review.md counts both.

#### Tested so far

- **Chrome's reader (PDFium) and macOS Preview:** corrected words and missed words in their gaps are read in order, found by a search and copied, on OCR text by OCRmyPDF, Adobe Paper Capture 8 to 15, Tesseract, Ghostscript, and in books that name no program, also for words drawn in several pieces.
- **Adobe Acrobat on macOS:** Read Out Loud reads the corrected words, on OCR text by OCRmyPDF and by another program. In the [test PDF](ocr-correction-test.pdf), which has both kinds, it reads the right word on every line except three: on line 10 it gives the printed word "pencil", because Read Out Loud ignores spoken text, and on lines 8 and 18 it is silent, because an English voice doesn't read Japanese. Words drawn in two pieces (lines 2 and 12) are read whole. Search and VoiceOver in Acrobat were tested on OCRmyPDF's text only.
- **NVDA, JAWS and Adobe Acrobat on Windows:** not yet tested. [Testing on Windows](#testing-on-windows) has the test PDF and the steps.
- **Chinese, Japanese and Korean printed down the page:** Chrome's reader and Preview read a corrected line whole and in order. Some OCR programs' own font gives Chrome's reader nothing for such lines. Where the pipeline replaces that font, each letter gets its box, so Chrome's reader reads the lines that were not corrected too. The letters themselves stay the same. Chrome's reader may give whole lines in another order than the page. Screen readers follow the tags. After a longer word is written into such a line, its letters stand closer together than the print. The correction box leaves out the space this can seem to put between two Chinese or Japanese letters, unless the page's own OCR text has one there. A letter taken out leaves its gap in the PDF, which Preview reads as a space: closing it would move the other letters off their picture.

Known limits: a search for part of a corrected word highlights the place only nearly, since the letter widths are those of a common book face, and one for a very long correction only roughly. Preview can read a word slightly out of its place on the line.

**When a correction is edited.** The box shows the reviewer's text again, and it is still compared with the text it started from, so a correction saved again on Review again is never taken for one made against other text.

**The OCR text verdict.** A verdict approves the text as it was. Saving, changing or removing a correction after **Approved** ends the approval of that page, and the other pages keep theirs. A correction on a page the approval doesn't cover ends nothing. While the page waits for its new approval:
- the approval moves to **Previous Verdicts**
- **Current Verdict** says why ("Not Reviewed: approved by Lee on December 1, 2026, then a correction of PDF 12 was saved by Kim on December 3, 2026: the corrected text needs a new approval.")
- "Ready to ship?" stays no until a new verdict covers the page. One that names only this page is enough.

**The words changed since the approval.** When an approval no longer covers a page, for a correction or for any other change of its text, the page's card lists the words that differ, above its text: "**Words Changed since the Approval**. Changed since the approval by Lee on December 1, 2026. Compare these words with the page image first. The page still requires a new approval." Each line says "x is now y", "Added: …" or "Taken out: …". The first 40 changes are listed and the rest are counted. The list compares the text of the approved PDF with the text as the PDF has it, or as the next apply writes it. A reading the approval named is left out, since it was approved. So is a page number, alone on its line, that an apply has hidden since: nobody took it out. A hidden line of words is listed. When the approved text is no longer kept (for example after "Clean up space"), the card says so and asks for the whole page to be compared with the scan. The list only shows where to look first: the verdict is still the person's.

review.md's "OCR text reviewed by a person" row says that the approval ended. Before any approval, a correction leaves the verdict as it is.

**When the approval comes back (#224).** Removing a correction with **Remove correction** puts the approval it ended back in force, when all of this holds:
- the correction was never written into the PDF
- the approval covered the page's text without the correction
- nothing else ended the approval, and no other correction is left that the approval doesn't cover.

The page then says that the verdict is Approved again, and the entry under **Previous Verdicts** keeps what happened: "Ended on December 3, 2026 by a correction of PDF 12, and back in force on December 4, 2026: Kim removed the correction before it was written into the PDF". A page gets its approval back in the same way while another page is refused or sent to a language reader (#227): the approval stands again beside that verdict.

An approval also comes back when the page's text is again the text that was approved (#227): a correction was written into the PDF, then removed, and the next finished review wrote the approved text again. The new PDF is compared with the very PDF the approval was given for, page by page. **Current Verdict** then says "back in force on …: the text is again the text that was approved". In every other case, and whenever the comparison can't be made, the text requires a new approval.

**Headings, bookmarks and language tags on a corrected page.** A heading's bookmark is built from the corrected words. A heading's own spoken text (from the work order) is corrected with it, or left out with the reason when the corrected words can't be found in it; it is never kept with the OCR's spelling.

A language tag on a whole word stays on it, even when the correction makes the word longer (an ʻokina). So does a tag inside a longer run of text, where the corrected word's place in the run is known. Where it isn't, the tag is refused and listed ("Part of a word whose text is rewritten from OCR"), as on pages the AI's reading rewrote.

**Words only the correction holds.** When a correction is saved on the review page, the words in another language that only it holds (a word OCR missed or garbled) appear at once under "Languages", in the fold **Found in OCR Corrections**. After a correction on the OCR-only page, they appear there when the book's review page is next opened. Each row says "Found in the corrected OCR text of PDF 12. No AI suggestion": no AI is asked about them. A reviewer picks the language with **Change Language**, and **Finish review** tags the words decided; a row left undecided is not tagged, and "Language Tags" in "Ready to ship?" reads Not Reviewed until every row is decided. A word form already under "Languages" is not listed again and keeps its decision. Editing or removing the correction updates the fold. **Add a word form** also finds words only a correction holds.

A later run of the language step over the PDF finds the corrected words too: word forms decided before keep their decisions and are not sent again, and a new one is listed as not decided; if the step sends it to the AI, that goes through the step's estimate, limits and confirmation, like any other request. A word OCR missed is written into the word before's text, so it can be tagged only together with that word.

**Which pages are corrected.** A corrected page's heading ends "· Corrected", and the side list marks it **Corrected**. **Corrected Pages**, under **Current Verdict**, links to each, with where its correction stands. Under the page's **Corrected Text** a line says "Corrected by Kim on December 3, 2026." and then one of:
- "Saved. Finish review attaches it." (or, on the OCR-only page, "It is attached the next time a review of this book is finished.")
- "In the current result: search and copied text use these words, and so do screen readers that read the PDF's text (tested in Chrome's reader, macOS Preview and Adobe Acrobat on macOS; NVDA, JAWS and Adobe Acrobat on Windows not yet tested)."

On Review again, the corrections are there to read, edit or remove.

**Ready to ship?** stays no while a correction is saved but not in the PDF: "corrections of the OCR text not in this PDF yet: PDF 12 (finish a review of this book to attach them)". review.md has an "OCR text corrected by a person" row, and a section with each page, who corrected it and when, and examples of what changed.

**When a correction is not attached.** The page's **Corrected Text** says "Not attached", with the reason and what can help:

| Reason | What helps |
|---|---|
| This page's OCR text is not the text the correction was made from (the PDF changed underneath it) | Compare it with the page image, then **Edit the correction** and save it again, or **Remove correction** |
| It changes text that is not OCR text in this PDF, such as a running head or a page number that is hidden from screen readers | **Edit the correction**, put that text back as it was and save the rest again, or **Remove correction** |
| It changes a word that cannot be matched to the OCR text with certainty | **Edit the correction**, put that word back as it was and save the rest again, or **Remove correction** |
| This page has no OCR text a correction can be attached to | **Remove correction**: correcting it again does not help |
| This page's OCR text is stored in a way that does not allow single words to be changed safely | **Remove correction**, and list the page as one to repair outside the app: correcting it again does not help |

For the second and third reason, the page gives the word the correction could not be placed on. Nothing is written on a page whose correction is not attached.

**Corrected Pages** marks the page "not attached: edit or remove it", review.md's row gives each page's own reason, and "Ready to ship?" says "corrections of the OCR text that could not be attached: PDF 12 (each page's card on the review page says why, and what to do)". **Build a draft PDF** names these pages too, before the review is finished ([Checking a draft PDF](review-finish.md#checking-a-draft-pdf-while-you-review)), and a downloaded PDF's READ-ME.txt says which corrections it doesn't have ([Shipping](shipping.md)). A page with no tagged OCR text cannot be corrected.

**AI readings on a corrected page.** When the AI also read the page, word by word ([OCR words](ocr-words.md)) or as a whole ([CJK OCR](cjk-ocr.md)), the box starts from the AI's reading and only the words the reviewer changes are the reviewer's: the AI's other words stay in the PDF. A word the reviewer sets back to what the OCR read stays that way.

When an AI reading is rejected after the correction was saved, its word goes back to what the OCR read, also beside a word the reviewer typed. In a Chinese or Japanese line, only the letters the reviewer changed stay. A reading that was changed instead isn't filled in beside a typed word: the OCR's word stands there, and the reviewer can type the right one in the box. A rejected reading that changed only punctuation, a capital or an ʻokina stays, and so does one that the page's other readings still hold. After a finished review the box shows what the PDF holds, so such words can be changed there.

In the cases listed under "What the box starts from", the reviewer's text takes the place of all the AI's readings on that page. The AI's readings on the other pages stay as they are.

#### Where spoken text remains

A correction is given as spoken text (ActualText), over the unchanged OCR text, only
- on an approved AI reading of a whole page ([CJK OCR](cjk-ocr.md)), which is kept that way on purpose
- on text the page shows (not hidden OCR text), which is never rewritten
- where the letters can't be followed to the place that draws them, such as text drawn backward.

There Chrome's reader gives the new words, but Preview gives the OCR's. In Acrobat on macOS, Read Out Loud lost a word given this way when the OCR had drawn it in several pieces: at most its last sound was heard, neither the new word nor the old one. Hidden words written into the OCR text were read whole. review.md says how many places have spoken text and why, and the apply log counts them per page (`spans`, `spans_why`), apart from the rewritten words (`rewritten`).

Whether a correction by a person meets the rule that a person approves OCR output before it ships is for the sponsors to confirm.

### Pages in Hawaiian

OCR often misreads Hawaiian, so the AI reads those pages ([Hawaiian](ocr-words.md#hawaiian)), and a person who reads Hawaiian compares them with the scan (#227). A finished book with such pages has a **Pages in Hawaiian** section below **OCR Text**, on the review page and on the OCR-only page. It is there also when the book's "OCR Text Approval" is "Not Applicable", as for a publisher's own OCR text that the test did not flag.

- Each page opens on selection, with its image, "The Text in the Finished PDF" and the words the AI changed. A page the check names but the AI did not read says "Not read by the AI".
- **"I can read Hawaiian, and the text of these pages matches the scan"** is optional. It is recorded at once, with the reviewer's name, the date and the text it was given for. Clearing the box takes it back. Both are kept.
- **What it changes:** the rows about these pages leave the "Deferred" list. "Ready to Ship?" stays as it is, and so does the result of the check in review.md, which adds "confirmed by" with the reviewer's name and the date.
- **When it ends:** when a later Finish or a correction changes the text of one of these pages. The section then says who had checked the pages, and asks for the check again.
- **During a first review** (before anything is applied) the section isn't there, because there is no finished text to compare yet. Open the review again after the book is finished.
- An OCR approval that names Hawaiian in **I can read …** closes the same rows, when it covers all of these pages.

### Testing on Windows

NVDA, JAWS and Adobe Acrobat on Windows have not been tested on corrected OCR text yet (#224). This section has what a tester needs: the test PDF, the steps and the list of words. The pipeline itself isn't needed.

**The test PDF:** [ocr-correction-test.pdf](ocr-correction-test.pdf), two pages of made-up text. Each page is a picture of a printed page over hidden OCR text, and on each numbered line the hidden text was corrected to another word. So the word heard is never the word seen: line 1 shows "The word is window here." and should be read "The word is monkey here." Page 1 has OCR text in the shape of another program's, page 2 in the shape of OCRmyPDF's.

**Before the test,** write down the versions: Windows, Acrobat (Reader or Pro), NVDA, JAWS and the voice. Lines 8 and 18 need a Japanese voice. Without one, look at what the speech viewer or the speech history shows for them, and note that.

**NVDA**
1. Open the PDF in Acrobat with NVDA running. If Acrobat asks about reading order, keep the suggested choice.
2. Open NVDA's menu (NVDA+N), then Tools, then Speech Viewer: it shows each word NVDA says.
3. Go to the top (Ctrl+Home) and start reading (NVDA+Down Arrow, or NVDA+A with the laptop keys). Let it read both pages.
4. Go back to the top and read line by line with Down Arrow, then a few of the corrected words letter by letter with Right Arrow.

**JAWS**
1. Open the PDF in Acrobat with JAWS running.
2. Go to the top (Ctrl+Home) and start reading (Insert+Down Arrow, or CapsLock+A with the laptop keys). Let it read both pages.
3. Press Insert+Space, then H, for the speech history: it shows what JAWS said.
4. Go back to the top and read line by line with Down Arrow, then a few of the corrected words letter by letter with Right Arrow.

**Adobe Acrobat, with no screen reader running**
1. Turn on Read Out Loud in the View menu (Shift+Ctrl+Y) and read to the end of the document (Shift+Ctrl+B).
2. Search (Ctrl+F) for each word in the "To Hear" column, and note whether the highlight stands on the printed word.
3. Select a whole numbered line, copy it, and paste it into Notepad.

**What counts as a pass.** Each line is read once, in order, with the word in the "To Hear" column whole and between "is" and "here", and the word in the "Printed" column is not heard. In Acrobat, a search finds the word on its line, and the copied line has it. These are not failures:
- a voice that pronounces a Hawaiian word oddly, or says or skips the ʻokina
- a highlight that is wider or narrower than the printed word. On lines 6 and 16 it covers the word before too
- on line 10, a search or a copy that gives the printed word: only what is heard counts there.

**The words.** Write "pass", or the word that was heard. Lines 6 and 16 are read with the word before too, "blue umbrella" and "old crocodile", because the OCR had left no gap for the missed word. On line 8, note whether "here" is heard as a word of its own.

| Line | What It Tests | Printed | To Hear | NVDA | JAWS | Acrobat |
|---|---|---|---|---|---|---|
| 1 | A corrected word | window | monkey | | | |
| 2 | A corrected word that stays in two pieces | winter | guitar | | | |
| 3 | A much shorter word | refrigerator | cat | | | |
| 4 | A much longer word | tea | photosynthesis | | | |
| 5 | A word the OCR missed, with a gap for it | lemon | elephant | | | |
| 6 | A word the OCR missed, with no gap | lamp | umbrella | | | |
| 7 | A Hawaiian word | island | Hawaiʻi | | | |
| 8 | A Japanese word | 山川 | 日本 | | | |
| 9 | A word the AI read | butter | helicopter | | | |
| 10 | A word that gets spoken text | pencil | volcano | | | |
| 11 | A corrected word | garden | rocket | | | |
| 12 | A corrected word that stays in two pieces | carpet | dragon | | | |
| 13 | A much shorter word | neighborhood | fox | | | |
| 14 | A much longer word | ink | thunderstorm | | | |
| 15 | A word the OCR missed, with a gap for it | spoon | kangaroo | | | |
| 16 | A word the OCR missed, with no gap | ladder | crocodile | | | |
| 17 | A Hawaiian word | flower | ʻohana | | | |
| 18 | A Japanese word | 川山 | 東京 | | | |
| 19 | A word the AI read | pillow | astronaut | | | |

**Where to look when a line fails** (in `pipeline/`):

| Lines | What Writes the Word |
|---|---|
| 1, 3, 4, 7 | `lib/hidfont.py`, the blank font a corrected word is written in when the layer is another program's: its letters, widths and the text each letter stands for |
| 2, 12 | `lib/opwords.py`, which shares a word over the pieces the OCR drew it in |
| 5, 15 | `lib/ocrgap.py`, which finds the gap for a missed word, and `_gap_after` in `lib/apply_ocr.py` |
| 6, 16 | `op_ocr_corrections` in `lib/apply_ocr.py`: the missed word is written with the word before it |
| 8, 18 | `lib/hidfont.py` for line 8. For both, the tag's language (`Lang`) picks the voice |
| 9, 19 | `op_ocr_words` in `lib/apply_ocrwords.py` |
| 10 | Spoken text (ActualText): `_write_fixes` in `lib/apply_ocrwrite.py`. A failure here is the program's own limit: see [Where spoken text remains](#where-spoken-text-remains) |
| 11, 13, 14, 17 | `_write_fixes` in `lib/apply_ocrwrite.py`, which writes in OCRmyPDF's own font |

If only page 1 fails, the cause is likely the blank font. If line 1 passes and line 2 fails, it is the pieces. If the word is heard and the printed word too, the OCR's text is still there: read the page's text with pdfplumber to see it.

**After the test,** put the filled-in table in #224 and update [Tested so far](#tested-so-far), the help text beside "Correct the text" on the review page (`review/page.html`) and `tests/test_ocr_testing_note.py`. `python3 tools/ocr_correction_test.py` makes the PDF again after a change to how corrections are written. `tests/test_ocr_correction_pdf.py` holds the PDF, the tool's list and this table to each other.

### Without a review session

`python3 review_ocr.py <run> --serve` opens the same section alone: the OCR-only page. Use it for runs that cannot be reviewed again, or to record a verdict without opening a session. The app's run page has **Review OCR text** for it.

Corrections are made here the same way. They wait for the next Review again of the run, which attaches them; **Ready to ship?** says they are waiting.

On this page, **Finish OCR review** takes the place of Record verdict. It records the verdict, closes the page and goes back to the run page, whose report already shows the verdict. From a terminal, the page says so and the terminal prints "closed". **Close without a verdict** closes it with none.

`review_ocr.py <run> --verdict … --reviewer …` (with `--reads`, `--to`, `--cjk-drafts` and `--leave-out`) records a verdict from the terminal, through the same checks. `review_ocr.py <run> --list-readings` prints each AI reading of a whole page with the code of its wording; `--cjk-drafts 4:1a2b3c4d5e6f` uses the one with that code (a page number alone is refused), and `--leave-out 9` leaves page 9's out (a reading that isn't in the PDF is left out by its code, `--leave-out 9:…`). After "recorded: approved", a line "not complete yet: …" names each chosen reading the PDF doesn't hold. `review_ocr.py` keeps its own wording for refusals, which names its options (`--reads`). `--date` is refused with `--serve`: a verdict on the page is dated the day it is recorded.

**Stopping:** Ctrl+C (or the app's Stop) while a verdict, an automatic save or a Finish is being written waits until it is written whole. A request that comes after that is refused ("The review page is closing"). This holds from the moment the page starts: a Ctrl+C as it is still starting closes it the same way. A request that stalls (it sends no body) gives up after 30 seconds, so a stop never waits longer than that.

## For developers

### The OCR verdict record

OCR text verdicts are kept in one record, `intake.review.ocr_text_approved`, in `_intake/intake.json` and `record.json`. It holds:
- the verdict (`approved`, `not approved` or `sent to a language reader`), reviewer, date, reason and pages
- when given, `reads` (the languages the reviewer reads) and `to` (who it was sent to)
- `via` (`page` or `review_ocr.py`), `session` (the session open when it was recorded on the page) and `recorded`
- `checked_on` (#227): the pages that were compared, when every page was approved on them; there is no `pages` then
- `earlier` (#227): the parts of earlier verdicts that still stand, newest first, each a verdict record whose `pages` are the ones it still answers. No page is in two parts
- `ended` (#227): what ended the approval of some pages of `earlier` while a verdict other than "approved" was in force: `{event, pages, parts, covers}`. `covers` is the fingerprint of the approval that ended, so that the pages can get it back. Pages that did are an entry of their own, with `returned` (when, by whom or "same text") and without `covers`

`lib/ocrpages.py` answers every question about pages: `required(intake)` (the pages that require approval), `parts(v)` (the verdict and its `earlier`), `approved(v)`, and `left(intake)` (the pages without approval). `lib/glance.py`'s `pages_left` writes the words. A verdict without `earlier` counts for its own pages only: `history` is never added up. `ocrcover.carry` decides at the moment of a new verdict which pages of the earlier parts go along: not the ones the new verdict names, and an approved one only when its text is proved to be the approved text (the same readings, corrections, words and code, or else the text of both PDFs compared page by page). A part with `covers_note` or without `covers` is not carried.

**Scanned pages without OCR text (#227)** have their decisions beside it, in `no_text_pages`: `{page: {choice, picture, heading, reviewer, date, recorded, via, session, sheet, flags, rev}}`.
- `choice` is `picture_only`, `text` or `repair`. `picture` (`only_text` or `more`) and `heading` (1 to 6, or null for paragraphs) belong to `text`.
- A decision that was replaced or taken back goes to `no_text_history`.
- `review/ocr.py`'s `record_no_text` writes them. It refuses a decision for several pages at once when one of them is flagged and was not opened, whatever the page sends. `no_text` gives the pages with their text, flags and decisions; `lib/notextflags.py` finds the flags. The page sends them to `POST /no-text`, each with the `rev` it showed.
- The trial run's key (`core.dryrun_key`) holds the pages whose text was asked for, with `picture` and `heading`: after such a decision the saved trial run is not used again. A page kept as a picture changes nothing there.
- `lib/ocrpages.py`: `undecided(intake)` are the pages without an answer; `required(intake)` includes the pages whose text was asked for.
- `review/manual.py` writes `asks_no_text` on each evaluation result since. A run whose two results lack it, and whose intake saved no text, keeps its status. The field decides this, not a date.

The check of the pages in Hawaiian (`review/hawaiian.py`) is beside it, in `hawaiian_checked`: `reviewer`, `date`, `recorded`, `via`, `session`, and `pages`, each with the fingerprint of the text it was given for. One that ended or was taken back goes to `hawaiian_history`, with `why` and `ended`.

An earlier one under `history` that ended by a correction and came back (#224, `ocrcover.give_back`) has `returned`: `ended` (when it ended), `page` (the correction's), `date` and `reviewer` (who removed the correction, and when). Times are kept in seconds, so a correction saved in the same second as the result was made counts as one the result may hold, and the approval stays ended. Every apply still compares the new PDF with the approved text, so an approval that came back ends again if the text differs.

The review page's **OCR Text** section writes it, and `review_ocr.py` writes the same record through the same code (see [Intake](intake.md)), via `review/ocr.py`. The latest verdict wins; earlier ones are kept under `history`.

Record verdict writes `_intake/intake.json` (and intake.md), and for a finished run `record.json`. The OCR section's page images are read with pdfplumber. The OCR-only page's images go to a temporary folder, not the run, and a `reviews/` folder it had to make for its lock is removed when it closes.

### The text an approval covers

An approval holds for the text it was given for (#227, `review/ocrcover.py`). Each approval keeps `covers`:
- `input`: the sha256 of the PDF intake handed over, whose text was shown
- `result`: the sha256 of the finished PDF, when there was one; left out for an approval given before the first apply
- `code`: a hash of the code that writes OCR text into the PDF
- `readings`, `corrections`, `words`: hashes of the AI readings, the reviewer's corrections and the OCR words the PDF was made from, or, before the first apply, of those decided up to then
- `drafts`: for each page with an approved whole-page reading, the sha256 of each wording approved then (a 16-character hash in an approval from before 2026-12-19)
- `unattached`: the pages whose whole-page reading only waited for a choice then, and no one chose it; left out when there are none
- `replaced`: where the list of replaced OCR words shown at that moment came from (`preview`, `result` or `none`: not shown, as from a terminal) and a hash of each page's list, which also covers the page's lines that run across columns when it has some

**After each apply** `report.py` compares the OCR pages of the new PDF with the PDF the approval was given for (`lib/ocrtext.py`: the text a reader gets, spoken text included; spaces and line-end hyphens don't count). The approval is kept when
- every page's text is the same, or
- a page differs only by what was decided before the approval and attached now, by the same code: an AI reading, a correction, an OCR word, or an approved draft with the same reading.

`covers` is then renewed for the new PDF. Choices about tags, headings, alt text or languages don't change the text, so they end nothing.

**Otherwise the approval ends.** It moves to `history`, `ocr_text_approved` becomes null, and `ocr_text_reset` records `action: "text changed"`, the `pages`, `why` (`changed`, `unknown`: the text it was given for isn't known, `unreadable`: a PDF could not be read, `gone`: an AI reading the approval names has no approval of its wording left, on a first apply as on a later one), the session, and the earlier approval. "Ready to Ship?", review.md, intake.md, the report page and this section say who approved it, that other text was attached since, and on which pages. A new approval is required. "Not approved" and "sent to a language reader" stay as they are.

**Which pages are on the list.** While the approval waits for a new verdict, each later apply, correction or left-out reading adds its pages to `pages`, with an entry under `more`. A page comes off the list in two cases:
- a correction no apply has seen is removed again (`give_back`)
- the PDF just written holds the page's approved text again (`settle`): the same words as in the PDF the approval was given for, the same correction or none, and no AI reading of the page whose approval ended since

When no page is left on it, the approval is in force again. Its entry under `history` has `returned`: `ended`, `pages`, `date` and `why: "same text"`. An approval without `covers`, with `covers_note`, or whose own PDF can't be found or read never comes back. The approval of a page that ended beside another verdict (`ended`) comes back by the same rules, into `earlier`.

**The check itself never changes a PDF.** It runs after the PDF is written. What apply.py attaches is decided by the next record.

**Each approved AI reading has a record of its own**, by page and exact wording: `intake.review.cjk_readings_approved`, `{page: [{sha256, reviewer, date, recorded, reads, via, session}]}`. The sha256 is of the reading's text, character for character (`lib/cjkocr.reading_sha`). `review/sessions.py` passes them to apply.py as `<page>:<sha256>`, and apply.py attaches a draft only when the text it is about to write has that sha256.
- An approval of a reading ends when an apply carries another wording for its page, when a person corrects that page or leaves the reading out, and with a verdict other than "approved". It moves to `cjk_readings_history` with the reason. The same wording coming back later is approved again, or not attached.
- It doesn't end with the verdict on the whole text: a correction on another page leaves it attached.
- `cjk_readings_left_out` holds the wordings left out, with who and when.
- `lib/glance.py`'s `draft_state` compares these with the PDF on disk. An attached reading that no one approved in its wording keeps "OCR Text Approval" open, however it came about. So does an approved wording the PDF doesn't hold: `waiting` when the next apply attaches it, `stuck` (with the reason, `reading_stuck`) when the last apply could not, and `asked` when the approval names the page's reading and no approval of a wording is left (`readings_gone`: not for a page corrected or left out since). An approved wording whose lines match the OCR's now is attached as any other page's reading and counts as held, and a page with a correction is left to the correction. `ocr_open` writes the words for every place that shows them, and `with_release` works the line out again for a result stored by older code (`ocr_line_now`).
- The apply log's `cjk_checked` lists the `<page>:<sha256>` the apply was given. A page's entry in `page_readings` has `not_attached` when its approved wording had no OCR word to carry it, and `other_wording` when another wording than the approved one was on the page. Each has its own line in review.md. With `not_attached` the page's text is what it was, so the approval of the rest stands.
- **What binds a verdict to the page that sent it** (`review/ocr.py`): `recorded_token` is a fingerprint of the finished PDF, its attached readings, the corrections, the verdict or what ended it, and every choice; `state_token` adds the list of replaced words as shown, the pages it doesn't cover, and the wordings there are to choose from. The page sends it as `seen`, and any difference is refused. `POST /keep` answers with `ocr_live`, those parts and their fingerprint read at one moment, when the save was written. `covers.replaced` names a list only for a verdict that sent a matching `seen`; one from a terminal is recorded as given without the list.
- A verdict from before this record named only pages (`cjk_drafts`). The wording is then taken from the result that verdict was given for, when that PDF is kept and matches its record, and only while no later result held another wording. Otherwise the reading has to be chosen again.

**The notice about replaced words** is the verdict's `replaced_since` (`n`, `pages`, `by_page`, `why`), written by the same check after an apply and read through `lib/glance.py`'s `ocr_replaced_notice`. The list is at `#ocr-replaced` on the review page and the OCR-only page.

**An approval that came with another run** (the same intake result, other AI answers) names a PDF that isn't in this run. Its words, page readings and corrections are then looked for in what this run attaches. A page where one of them is missing, or is another one, ends the approval, also when the page reads as the OCR left it. Not counted is a page reading that only waited for a choice then (`covers.unattached`).

**Approvals from before `covers` was kept** are compared with the latest result made before the approval; one given before any result was made is compared with the first one. `results()` lists every result the run had: from the kept versions, the sessions and the current record's list of sessions. A result whose record or PDF is gone or damaged is therefore known to be missing, and an earlier one is never taken for it. What is left of it decides, in this order:

1. its fingerprint (in its record or its session) is the current PDF's: the approval stands
2. its PDF is kept and matches that fingerprint: the text of both PDFs is compared
3. its record, or its session's work order when that matches the session's own fingerprint of it: what was attached to each page is compared. A difference opens the approval. No difference is not proof of the text, so the approval stays with the note below
4. a later result that can be compared: a difference opens the approval
5. the sessions after it (`later()`, review 56b F1), read along the `from` of each session back from the current result (or the record's list of sessions where a session's record is gone):
   - a session's record from the approved result on that can't be read: open (`damaged`), every OCR page
   - a review that started again from before the approved result: open (`restart`), every OCR page
   - a link that can't be trusted (review 60b G1): a session's `from` that is missing, disagrees with its row in the record, isn't a session number, or points at the session itself or a later one; or a session's record whose `version.pdf_sha256` isn't the PDF its result's record (or `release/removed.json`, after "Clean up space") names, or that was made from another AI order: open (`records`), every OCR page. A row without a `from` leaves the record's own link, and a record and row that both say a review started again from the AI's order are a restart
   - the session right after the approved result started from its choices (`start`, or `since_start` put back). With the AI's order (`reviews/workorder.ai.json`, checked against `basis.json`) they give the readings that were approved: a word or page reading that isn't the one the current result's work order attaches opens the approval (`changed`), on its pages; the same readings prove it covered, whatever else is gone on the way. A note, a group button or approving the AI's reading as it stands attaches the same reading and changes nothing. A reading changed and changed back is no change here (a kept PDF in between can still show the change, step 4)
   - otherwise, a result on the way whose session's record is gone (only its row is left, or nothing): open (`records`), every OCR page (round 13). A row, a number or a count of changes proves no reading. So a book with the same text opens too when nothing that is left proves it
   - when those readings aren't known (that session has no start, or the AI's order can't be checked), a later session on the way that changed a reading, from its start or (older records) by `set_in`, opens it (`unknown`), on its pages
6. nothing: the approval stays with the note

A result made in the same second as the approval may have come after it: the result before it is asked about too, and a change from that one opens the approval (`unknown`). A session finished before the approval and applied after it counts as later. A name, a session number, a time or a missing file alone never shows a change. Corrections need no such reading: saving or removing one after the approval ends it at once (#215).

The note is `covers_note`: the section, "Ready to Ship?" and review.md then say that the approved text could not be compared. An approval that came with another run and names no text has it too. A later apply that changes a page ends the approval as `unknown`. The note is never evidence: an approval that has it (also one settled before 2026-12-20 with `covers` and the note) is read again by steps 1 to 6 at every apply and on every page, and a change found there ends it at the next apply, into `history`. Between applies, `current()` shows a possible change as `ocr_text_unsure` (`{pages, why}`: `unknown`, `records`, `restart`, `damaged`, or `error` when it couldn't be worked out), never stored; the line then reads "Not Reviewed (… may hold text that changed after this approval …)".

A session's record that can't be read (cut off, not JSON, another id, a status other than `open`, `finished`, `applied` or `abandoned` (missing or null too: a record reduced to its id is no record of a review), or a known field of another type: `from` text, `version`, `decisions`, `start`, `review` and `basis` objects, `since_start`, `additions`, `start_additions`, `not_carried` and `ocr_corrections` lists, each choice an object; any of these may be absent or null, as in older records. The rule was checked on 2026-12-20 against the 14 real session records in one sample book's runs, and against the shapes the code has written; older real records beyond those weren't read): `sessions.read_all()` returns it apart, `sessions()` and `session()` raise `Damaged` (a `Refused`, and a `ValueError`, so the app's pages show its words), every command that changes a review checks first (`readable_all()`), before anything is written, and `save_session()` never writes over it. `next_id()` gives a number after every one that anything names: the records, their reviewed orders, the kept versions and the record's list of sessions, so the number of a lost session is never given again. A session's number is three ASCII digits (`SID`); `next_id()` refuses past 999, before anything is written, since a 1000th record would be a name no reader takes. Review again without a chosen session is refused while the record of the session that made the current result is missing or incomplete; one chosen by the person still starts, when that session's record is readable and finished or applied, and a missing one is refused before anything is written. `never_had_sessions()` (one test, for `open_session()`, the run page's legacy view and `--sessions`) says whether a run without session records is one reviewed before sessions were kept: only when no reviewed order, kept version or session named in its record (current, listed or pending) shows otherwise. A run whose records are all lost while such traces remain is refused, from any source (`LOST`), and its run page says so (`sessions_lost`); `adopt_summary()` never writes a Session 1 for it. Every check before a review opens is one read-only function, `sessions.may_reopen()`: `open_session()` calls it, the app's `start_review()` calls it before it queues a pin or a review job (a refusal is the request's 409 words, nothing queued), and `review_workorder.py --reopen` calls it before its pin. The panel offers neither "Review again" nor "Start over" while `sessions_lost` or `damaged` is set, and no "Continue review", "Discard" or "Apply" either (an open or finished session can't be continued, discarded or applied then: the damaged line says so), and an interrupted job's card offers no next step. An interrupted promotion (`reviews/promoting.json`) on such a run waits: `history_blocked()` is asked first by `--reopen` and `--apply`, before the promotion is completed, a pin or the review lock, so the marker, `reviews/work/`, the kept versions and the record stay as they are; the app's Apply refuses the same way, the run page says the save waits (`save_waiting`, `SAVE_WAITING`), and "Mark as shipped" stays refused (`PROMOTING`). Once the records are restored, the next `--reopen` or `--apply` completes the promotion once, as for any interrupted one. The history is asked again inside the review lock before the promotion is completed (85a N1), so a record damaged between the first check and the lock still refuses with the marker kept. When `--apply` has only completed the interrupted save and no finished session waits, it ends with `saved: session N is the current result in …` and exit 0 (85a N2); the app's job card reads "Interrupted save finished: Session N is the current result". `newer()` names it as `damaged` when it is newer than the current result, and then no other session is offered for Apply and `review/manual.py being_made()` refuses "Mark as shipped".

Between applies, `ocrcover.py`'s `current(R, rec)` gives the record as such an approval stands now: the wordings it approved, `ocr_text_since` (the pages whose text changed after it), `ocr_text_unsure` (where only a possible change is known), and the note when nothing tells. The reports, "To-Do", the home, run, evaluation and review pages, `manual_checks.py` and `review/manual.py`'s `write_run` all read the record through it. What it works out is never stored, so the original approval stays as it was recorded. It opens PDFs only for an approval without `covers` that is older than the result, once per result in the app; other runs cost nothing more.

A copied review (`FROM=`) carries no approval. The lock order is the reviews folder, then the verdict, then the record: a verdict recorded while a report is being written stands.

### The corrections record (#210)

A page's correction is kept in `intake.review.ocr_corrections` in `_intake/intake.json`, one per page in page order, and copied to `record.json`'s `intake` for a finished run. Each holds:
- `page`, `text` (as typed, each line's end spaces removed, at most 20,000 characters), `text_sha256` (of its words, spaces folded: `lib/ocrfix.sha`), `reviewer`, `date`
- `base`: the page's OCR text as intake left it, read by the review server (`Text.flow`: `lib/ocrfix.flow` over pdfplumber's tagged, non-artifact characters, in drawing order), never sent by the page
- `start` (#224), only when the box started from the finished PDF: that PDF's text (`review/ocr.py`'s `opening()`, `lib/ocrfix.finished`), also read by the server. The page sends back `flow_id`, the fingerprint of the text the box started from, with every save, and the server refuses the save (409) without it or when the text is another one by then. When a corrected page is opened again, `lib/ocrfix.moved` carries `start` and `text` onto the finished PDF's text: each word the reviewer left alone becomes the PDF's word now, where its match is certain (`align`), and the next save keeps both as carried over. A correction without `start` has the older meaning: every word on the page is the reviewer's
- `via`, `session` and `recorded`, as for a verdict
- `rev`: a random value made at each save, so the same text saved again is another correction (#227). The page gets `mark`, a fingerprint of the page, text, reviewer, `recorded` and `rev` (`correction_mark`), and a removal has to send it back. A save sends the mark of the correction its box started from (empty for none), which comes with the page's text; when another window has saved or removed a correction of the page since, the save is refused, the typed text stays in the box, and the message asks the reviewer to copy it before reloading the page. A save with the same words as the saved correction is taken, so one whose answer never came can be pressed again. A save without a mark, from a page opened before this was added, replaces the correction

A replaced correction goes to `ocr_corrections_history` with `replaced`; a removed one with `removed`, `removed_by` and `removed_in`. `review/ocr.py`'s `record_correction` is the one writer, under the same locks as a verdict (`POST /ocr-correction` on the page). It refuses a page outside the section, a missing name, an empty or too long text, a text whose words are the OCR's own, a page with no tagged text, and a removal without the current correction's `mark`, each in plain words.

**Attaching it.** `apply.py` reads the corrections from the file `APPLY_OCR_CORRECTIONS` names, not from the work order. `run_api.sh`, Review again (`review/sessions.py reapply`) and the draft PDF pass the run's `_intake/intake.json`. Its `ocr_corrections` step runs before `page_readings`:
- It carries only what the person changed onto the page's OCR words (`lib/ocrfix.parts_change` / `plan_change`): the editor's starting text (`base`) is lined up with the corrected text, and with the OCR words apply.py meets on the page; words both have stay with their own word, replaced runs share the new words in order, and added words go with the word before. apply.py makes page numbers and running heads artifacts before it writes corrections, so the editor's text can hold words that are no OCR word there (found on a real PDF: a page number was added to the first word of the page). Such a word the person left alone, or took out, changes nothing; a change that falls on one (the page number retyped, or one editor word the OCR read as several, changed) can't be placed, so the page's correction is not attached and is deferred for a person, with its reason.
- With a `start`, that text is lined up with the page's OCR words first (`lib/ocrfix.from_start`), so only what differs from it is the reviewer's. `align` pairs the two texts by how much their words are alike, never by position alone: the finished PDF's text can lack a word the OCR has (a page number hidden from screen readers). A changed word that could belong to another OCR word about as well is not placed, and the page's correction is left out with `not_certain` and the word (`word`). Those characters are kept in `OCR_MINE`, and the AI's steps (`page_readings`, `ocr_words`) write the page's other words.
- #215, #224: it writes each text operator whose words changed with its share, in place (`_write_fixes`). An OCRmyPDF layer's Type0 Identity-H font takes the new codes in its ToUnicode map and CIDToGIDMap. In any other font the changed stretch is written in a blank font of its own (`lib/hidfont.py`, "hidden font": Type0, no outlines, a ToUnicode map with the new letters, one font across the page and one down it; across, each letter is as wide as a common book face has it, in steps of 50/1000 em), with Tz or Tc set so the word keeps its width (a much shorter word's letters are widened by a quarter at most, and the rest of the room stays empty: Preview joins a word of very wide letters to the next one; where the OCR set the letters wide apart, they keep that width without the spacing, and the whole word goes with a changed letter, so it reads as one word; a Latin word or a number in a line printed down the page is laid on its side, as print sets it, and reads as one word, also where the OCR drew it in several pieces: a piece with one letter takes the size of the piece beside it); the stretches before and after it stay in the layer's font (down the page they go into the hidden font too, each letter at its own place, `_hidden_kept`: Chrome's engine reads no text down the page in a font whose font program has no outlines, such as Adobe's hidden font), and Tf, Tc, Tz and Tw are put back. There is no limit on a share's length. Only text the page shows and text whose codes can't be followed are wrapped in `/Span <</ActualText (…)>> BDC … EMC` instead (`spans_why`: `visible`, `font`; an approved whole-page reading: `draft`).
- #215 part 1, words the OCR missed: `lib/ocrfix.parts_change` (and `parts`) gives each share with the words a person added after it (difflib inserts only; `plan` is unchanged). Where the next word on the line places itself (a Td) and leaves a gap between 0.5 and 3 times the missed words' width at the line's own scaling (`lib/ocrgap.gap`: no rotation or skew, known font widths), they are written after the word's Tj as `Td Tz Tj Tz Td` in the same font, inside its marked content, stretched to fill the gap (`_write_fixes` `adds`). Otherwise they stay in the word's share (`missed_off_print` in the log, with the reason per share in `no_gap`). The log's `ocr_text_added` (page → [[word, added]]) lists the additions; each is also in its word's `ocr_text_rewritten` pair.
- Every rewrite is logged in `ocr_text_rewritten` (page → [[old, new]]) with its run in `ocr_text_rewritten_at` (page → [[stream, MCID]]); verify.py allows each at its own run, with every space kept, and nothing else (see [OCR words](ocr-words.md)).
- It runs before `actual_text`, so a heading's spoken text is corrected from the rewritten runs (`corrected_spoken`: its letters lined up with the printed letters, case, spaces, hyphens and ligatures aside) or left out with its reason (`spoken_text` item outcome `removed`). Bookmarks are built from the rewritten text (`elem_text(now=True)`).
- Language places stay on the source characters: a whole-run tag survives a change in length (`count_fits`), and a part tag inside a rewritten run follows `_RUN_MAP`, which says where each source character stands in the run now; without that map it is refused (`language_parts.refused_places`). The same rules hold for #49 page readings and #173 CJK readings.
- A page whose OCR words match `base` less than 60% (`lib/ocrfix.stale`) is left out and deferred, with the reason (`reason`: `no_text`, `other_text`, `not_ocr_text`, `not_certain`, `not_followed`; `CORR_WHY` and `CORR_DO` in `lib/apply_ocr.py`, `LEFT_WHY` and `LEFT_DO` in review/ocr.py for the page).

The log's `ocr_corrections.pages` records each page (`text_sha256`, `base_sha256`, `start_sha256` with a `start`, then `attached`, `changed`, `rewritten`, `spans` and `spans_why`, `ai_kept` (the AI's other readings were kept), `kept_ocr` (words set back to the OCR's spelling), `readings_gone` (the correction's two texts without the AI readings rejected or changed since, when there were any: a rejected reading gives way to the OCR's word, a changed one to the reading of now, also beside a word the reviewer typed, `lib/ocrfix.withdrawn`; the box of a first review takes them from the draft's log. Each place on the page is compared by itself, so the same word elsewhere, or a word that differs only in its ʻokina, doesn't make an old reading look current. When the texts don't show which of two equal words the reviewer kept, the page is left out as `not_certain` with that `word`), `changes` (a word the OCR set letter by letter, "T h e", is one word there), or `reason`, `why` and, with a `start`, the `word` it stopped at). A page reading's entry counts `corrected_by_person`, the words it left to the reviewer: only words the reviewer changed. An AI word left beside a typed one, or the AI's letters in a Chinese or Japanese line where the reviewer changed another letter, stay listed as the AI's (`_left_of`). `page_readings_not_attached` lists the corrected pages whose AI reading was skipped. `report.py` writes the row and section from it. A session's record keeps the corrections it applied (`ocr_corrections`: page, reviewer, date, fingerprint).

**Ready to ship.** `lib/glance.py`'s `corrections_waiting` compares the log with the intake's corrections. A correction whose text (`text_sha256`), OCR text (`base_sha256`) or starting text (`start_sha256`) is not the log's is waiting for the next apply; one the log left out with all three the same could not be attached.

verify.py allows exactly the logged rewrites (`_rewritten`; when a language split added marked content, the page's original text with each logged change made in order) and no other text change; the page image must not change. It also counts the logged additions (`ocr_text_added`: `words`, and `not_in_rewrites`, an addition whose word's pair doesn't carry it).

**The measurements behind the limits (#215, `tools/share_measure.py`, no paid calls).** Three writable OCR layers: a synthetic one, a scan rendered from text and OCR'd by OCRmyPDF 17 (English), and the one regression book whose layer is OCRmyPDF's own shape (a Korean scan). Two other regression books with OCR text have another program's layer; `apply.py` writes corrections there in the hidden font since #224, and this tool doesn't measure them.

| Layer | Missed words knocked out and put back | Placed in a gap | Centre to the print, median / largest |
|---|---|---|---|
| synthetic | 15 | 15 | 0 / 0 pt |
| scan, not beside a word OCR really missed | 14 | 14 | 0.2 / 0.5 pt |
| scan, beside a word OCR really missed | 14 | 13 | 10.7 / 16.2 pt (the gap holds both words) |
| Korean scan | 109 | 95 | 0 / 10.9 pt (no gap 5, too narrow 8, too wide 1) |

The six words OCRmyPDF really missed on the scan were all placed in their gaps, within 0.3 pt along the line. The Korean numbers are better than real use: OCRmyPDF stretches a CJK word to meet the next one when the space is under 2 em, so a real CJK miss usually leaves no gap. Long shares: with a share rewritten into its word's width, the box and the next word never move, and every word read whole at every ratio tried (1.5 to 6); the last letter's end moved on the scan by 1.05 / 1.27 / 1.73 / 1.99 / 2.25 pt at ratios 1.5 / 2 / 3 / 4 / 6. Until #224 a share over 4 times its word's letters got spoken text instead; that limit is gone, because Preview then never got the words.

**The verdict reset.** `record_correction` moves an `approved` verdict to `history`, sets `ocr_text_approved` to null and records `ocr_text_reset` (`date`, `page`, `reviewer`, `action`: saved, edited or removed, and the earlier approval's `reviewer`, `date`, `recorded`), mirrored to `record.json` with review.md's row. `lib/glance.py`'s `ocr_reset_words` gives the plain sentence for Ready to Ship, review.md, report.py and the section (`reset`). The next verdict (`write`) removes `ocr_text_reset`.

**The language step.** `name_languages.py` reads the run's corrections (`corrections_of`: `_intake/intake.json`) and gives them to the finder (`lib/langcands.corrected_words`, spoken `corrected`), which pairs the page's words with the corrected words as `ocrfix.plan` does and reads each word's share; a share of more than one word is one place read as a phrase. A corrected page's AI reading is not read, as apply.py doesn't attach it. With corrections, a live run keeps the decisions of this folder's own run by form key (`carried`) and sends only the new forms; `--reuse` and `--response-file` list new forms as not decided, with no request.

**The review page's rows (#215 part 2).** `review/server.py`'s `correction_rows` runs when the page opens and after each `POST /ocr-correction`: `core.correction_forms` runs the finder on each corrected page with and without the correction and keeps the forms only the correction holds whose key (group|form) is not already in the AI's `language_parts`; `add_correction_rows` appends them to the work order in memory as forms a person decides (`person`, no `lang`, `found_in: correction`, `corrected_pages`), and `drop_correction_rows` takes them out before they are found again. They are not saved on their own: the corrections are, and the rows are found from them again. `lang_group` puts them in "Found in OCR Corrections"; the response carries the new `languages` summary, and the page reloads that fold. `review/addform.Search(corrected=…)` searches each corrected page's text and passes the corrections to the finder (spoken `corrected`).

**Only one writer at a time:** the page and `review_ocr.py` take the same lock on `_intake/`, so their writes never interleave. For a finished run, `review_ocr.py` is also refused while a review page of the run is open or an apply runs (`reviews/.lock`). During a first review (`REVIEW=1`, no `record.json` yet) only the `_intake/` lock applies.
