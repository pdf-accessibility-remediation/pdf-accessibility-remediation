---
title: Using the review page
parent: Reviewing the work order
grand_parent: Review and ship
nav_order: 1
---

# Using the review page

This page walks a reviewer through one review on the review page: the steps from the run's stop to the reviewed result, what each part of the page shows, the checks it makes as you go, adding a decision the AI did not make, and the gaps to answer before finishing. Internals are at the end, under [For developers](#for-developers).

## Steps

```bash
cd pipeline
REVIEW=1 bash run_api.sh ../samples/tagged/teika.pdf teika rv1       # intake, audit, the AI's decisions; then it stops
python3 app.py ../runs/teika/rv1                                      # the run page: "Open the review page"; "Finish review" applies
```

Or, all in the terminal:

```bash
python3 review_workorder.py ../runs/teika/rv1 --serve                # the review page, in your browser
bash run_api.sh ../samples/tagged/teika.pdf teika rv1                # same label, without REVIEW=1: apply, verify, report
```

### 1. The run stops

The run keeps the AI's work order and lists its decisions for the review page. Nothing has been applied yet. Its message leads with the app (`Open the run page to review and apply: python3 …/app.py <run>`), then gives the two terminal commands as the fallback.

**From the app:** the run page of a run stopped here says nothing has been applied yet, and offers **Open the review page** (the `--serve` command below, with **Back to the run page** on the review page). After **Finish review** it goes back to the run page, and the app applies the reviewed decisions at once: the second call of `run_api.sh` itself (step 4).

When the apply ends, the run's first report loads by itself, or with **Show the result** when something on the page is in use ([Where focus goes](app-run-page.md#where-focus-goes)); from then on it is a finished run's page. Until the first apply, the run page offers nothing else: no evaluation, downloads or shipping, because there is no result yet.

### 2. Open the review page

`--serve` opens the review page at `http://localhost:8765/`. It runs on this computer only. On WSL, open the printed link in a Windows browser. The terminal must stay open while you review.

Ctrl+C stops it without finishing. Your choices are saved to `review_decisions.json` as you make them (and kept in the browser too), so running the command again carries on where you left off.

### 3. Review the decisions

Enter your name, then go through the cards. A review page opened from the app may start with a name already in the box, the default set on the [Settings page](home-settings.md#batch-size-upload-size-and-reviewer-name); a name saved for this review wins. Each decision has **Approve**, **Change** or **Reject**, and a note. Deferrals and the AI's note to the reviewer have **Seen** only, because nothing applies them. **Add a decision** adds what the AI left out (see [Adding a decision](#adding-a-decision)).

- **Saving is automatic;** there is no Save button (see [Saving](#saving)).
- **Each choice is checked as it is saved,** with the same rules `decide.py` uses on the AI's reply (see [Checks as you go](#checks-as-you-go)). A choice the check doesn't accept is marked on its card, with a message under the field saying what to change. An example is `english` as a language, which is not a language tag. **Finish review** refuses while any choice needs fixing.
- **Session Name** (in the header, prefilled "Session N") and **Session Notes (optional)** (the first section of the column) are for a review that takes several sittings or passes to another person: where you stopped, what to check next. See [Session names and notes](#session-names-and-notes).

**Finish review** opens a dialog first:
- the session's name and notes, for a last edit
- a list of what applies to this review, one line for each fact, with what is left at the top. It says, for example, how many decisions are not reviewed. Finishing records those as *accepted without review*; **Show "Not Reviewed"** lists them instead.
- in the same list, how many word forms under "Languages" are not decided, and whether the Dictionary Language Rule has been confirmed. Neither stops you from finishing; **Show "Languages"** goes there instead.
- the check once more, before anything is applied: each choice that needs fixing, with a link to its card (the link closes the dialog and goes there); choices left out because no card holds them; and any **gaps**, things still missing once the review is applied (see [Gaps](#gaps)). If gaps are open, the dialog asks for a reason for each, or you can go back and add what is missing.

While a choice needs fixing, the dialog's **Finish review** button is turned off. The dialog's text puts the names of buttons, views and sections in quotes, as they appear on screen. **Finish review** in the dialog records the review and stops the server. The button is off and the page says "Finishing the review…" until it is recorded. From the app, the run page then opens; from the terminal, the page says "Review finished. Go back to the terminal to continue the run." If finishing is refused, the page says why and the button is back on. A message about a missing name, a gap or a choice that needs fixing goes as soon as that is solved.

**The header:**
- **Home page** (a house) and **Back to the run page** (a page) right below it (from the app) look like buttons and are links, at the title's left, as on the Accessibility Evaluation page. Their names are spoken and shown on hover. The text on **Back to the run page** also says that the review stays open when you go back.
- **Hide header** (at the header's bottom right, an arrow up) folds the header away for more room; **Show header** (top right, an arrow down) brings it back; from the app, **Home page** and **Back to the run page** stay beside it. Their names are spoken and shown on hover. Each says to screen readers whether the header is shown, and this browser remembers the choice.
- The status line of a review again says where the session started, and "OCR Text: Approved" (the verdict by its choice's name).

### 4. Apply the reviewed work order

Rerun the same command: same label, no `REVIEW=1`. From the app, "Finish review" applies at once: the app starts this same command by itself (#45), and the run page follows it. After the review page's Finish from the terminal, its `next:` line names both the app's run page and this command.

`decide.py` is skipped (no AI request) and the reviewed `workorder.json` is applied. Intake is not run again: the reviewed order is applied to the intake result saved before the stop (`_intake/intake.pdf`, or the original for a tagged PDF), the one the decisions were made on. The original given must be the same file (its sha256 is checked against `_intake/intake.json`), and `apply.py` checks the input against the work order's `source.sha256`.

### Good to know

- **Until the review is finished, rerunning the label is refused,** so a half-reviewed work order never reaches `apply.py`.
- **Batches** (`batch_api.sh`) pass `REVIEW=1` to every PDF (#45). Each stops for review, summary.md lists it as waiting for review, and `RETRY=1` never runs it again.
- **Every run the app starts sets `REVIEW=1`** ([Review is always on in the app](app-run-page.md#review-is-always-on-in-the-app)). From a terminal it stays optional.
- **The first review is kept as session 1** in the run's `reviews/` folder (see [Reviewing again](review-again.md#reviewing-again)).

## Session names and notes

**The name** is in the header, prefilled "Session N". A name that is only "Session N" (in any case or spacing), or empty, is recorded as no name, so the session is shown as "Session N". Otherwise it is shown after the number: "Session 5: Chapters 1–4".

**The notes** (optional, no example text in the box) are the first section of the column, headed **Session Notes (optional)**; the heading is the box's label.

**Session notes** in the header opens the same note in a notepad beside the page:
- It is not modal. Move it by its title bar; resize it from its corner.
- Typing in either box updates both, and it is saved as before.
- **–** shrinks it to a small **Session notes** button at the bottom right, which brings it back.
- × or Escape closes it, and focus goes back to the header's button.

Text boxes on the page grow taller when dragged, never wider than their place.

### Where the name and notes are kept

- In the browser on every key, and in the run by the automatic save, about half a second after each change or at once when you leave its card. The browser's copy is per page address, and the review page's port can change.
- With Finish.

**Continue review** (the same open session) brings them back, editable.

**Reviewing again** from a session (**Review again**, or **Review again from Session N**) shows that session's name and notes read-only, folded under **Record: Notes from Session N**. The new session starts as "Session M" with empty notes. **Start over from the AI's decisions** shows none. **Discarded sessions** keep their name and notes.

### Where they are shown

- Session History on the run page: the name under the session's number, and a **Notes** button
- `review.html`: the current session's line with a **Session notes** button right under it, and a **Notes** button in the session table
- `--sessions` in the terminal

They are not in `review.md`.

**Order:** Session History and the report's **Previous Sessions** list the newest session first. Where a session started reads "Session 1".

**Long names** in those tables stay on one line up to about 40 characters. A longer one wraps at spaces in a column at most about 26em wide; only a single word too long for it breaks. A name is never cut short with "…".

### The notes boxes

**Notes** opens a session's notes, read-only, in a pop-up box beside the page. It is not modal: the page stays usable, and it keeps scrolling while boxes are open (#203).
- There is one box per session, and several can be open at once. Opening one that is already open brings it to the front.
- Drag its title bar to move it, and its corner to resize it. The notes scroll inside it, so reading them never needs either.
- × or Escape closes it; Escape closes the box that has focus.
- Focus goes into the notes when it opens, and back to its own button when it closes.

**Plain text only:** at most 80 characters for the name (one line) and 4,000 for the notes. Control characters and direction overrides are removed. They are shown as typed, never as links or formatting.

## What the page shows

### Decisions applied automatically

A few decisions follow from the PDF itself, so they need no individual review (#227, `lib/autoclear.py`). They stand under **Applied Automatically (N)** at the end of the page, never as cards in the other lists. The header and the Finish dialog say how many there are.

| Decision | Applied automatically only when |
|---|---|
| The title in the window's title bar | the AI's order says so. Every finished PDF has this setting, whatever is chosen |
| A picture marked as decoration | every pixel of it is white, and nothing else is on its page: no text, no other picture, no link and no description |
| A rule that hides page numbers | every line it hides is a page number alone at the edge of its page, counts with the pages, and stands apart from the text. No heading, list, table or picture is near it, and no other decision is about it |
| Page numbers that no rule names | the number is the only one on its page and its line passes the same test. At least 3 other pages have their number in the same place, in the same type size and counting the same way. The page label stored in the PDF shows the same number or, when the PDF has no label for the page, at least 10 pages in that place count the same way. A label that says something else always leaves the number to a person, and so does a PDF that isn't the one the AI's order was made for |

- Each one shows its page, what changes, the evidence, the version of the rule, the status "Applied Automatically" and, as "Review", "No individual review". A page-number rule lists every line it hides.
- **"Decide this yourself"** turns one into a card with a choice of its own. It then has to be decided like any other card, also after "Clear choice", a reload or **Review again**, and when the proof can't be made at one of these starts. Any choice or note on such a card does the same.
- For page numbers that no rule names, "Decide this yourself" brings back their group under ["Page Numbers Still Read Aloud"](#page-numbers-still-read-aloud). Screen readers read these numbers until the group is decided. In a PDF edited by hand, and in a review whose group was decided before, a person decides about all of them.
- What can't be proven stays a card. So does a decision that the check questions, that an addition of the reviewer is about, or that differs between two windows.
- The record never calls these approved or accepted without review. `review.json` lists them under `local_auto` and counts them as `applied_automatically`; `review_decisions.json` keeps the ones a person took over under `auto_out`.
- After the PDF is made, each one is checked. `verify.py` reads the title setting from the finished PDF, and it finds each page number that no rule names again on its page and checks that screen readers skip it (`hidden_numbers` in `verify.json`). It does the same for the lines of a page-number rule, and it finds a skipped picture again and checks that it is still white and alone on its page. A line that a person left for screen readers, one that the check didn't look at, or a check that stopped confirms nothing. Neither does an incomplete check, where a part is missing or the count differs from what it names. When one isn't confirmed, "Work Order Approval" is **Not Approved** and the PDF is not Ready. The report says which one and why (`local_auto_unproven` in `record.json`). Review the PDF again and choose "Decide this yourself" on it.
- The card of the title bar offers "Approve" only: the setting can't be turned off, because accessible PDFs require it.

### Suggested groups

Many decisions of a book are alike: headings printed in one look, words the scan misread the same way, one picture in many places. "Suggested Groups" at the start of "Check First" shows such decisions side by side (#227, `lib/c2groups.py`, `lib/rankgroups.py`). Select the heading to open or close the section. The heading says what is in it: the groups by name, or "Suggested Groups: 7 Groups, 412 Similar Decisions" when there are more than three. Opening it decides nothing. Every card stays below and can be decided one by one, and a choice made in one place shows in the other.

**When it opens by itself:** only with at most three groups and 30 row pictures, and only while nobody has scrolled, typed or decided anything. Once you close it, it stays closed in that browser tab.

| Group | What stands in it | What stays a card of its own |
|---|---|---|
| **Heading Changes** | the changes from one heading level to another of lines that the book prints alike: same font, size, bold or italic, capitals. One level is chosen for all of them. Where the print can't be read (a scan, or a file that doesn't name its fonts), the changes stand ten at a time instead | titles, level 1, parts, chapters and appendixes, a change to or from ordinary text or a caption, a line in more than one font, a level that the PDF's bookmarks or the book's own contents pages contradict, a skipped level, a line that another decision is about |
| **Misread OCR Words** | words read wrongly in one to eight places, ten at a time, each with a picture of every place | words in nine places or more, with a digit, with a reading that differs a lot, not found in as many places as counted, or also part of a longer word |
| **One Picture as a Decoration** | one picture that the AI calls a decoration in several places. All of its places are listed, with the text before, after and beside each, and those where the AI decided otherwise | a picture whose tag also holds text or any other drawing, and a place that doesn't look exactly the same (`lib/picidentity.py`): the pixels, colors and masks, and the size, turn and cut of the picture there. A place that is covered, lies on a layer that can be switched off or can't be read with certainty stays out too |
| **Running Heads** | hiding rules whose every line repeats the same words, with every line | a rule with any other line |
| **Hiding Rules with Every Line Hidden** | hiding rules with nothing left to read: in the finished PDF, every line that they name is hidden, on three pages or more. Only when a finished run is reviewed again, and only for rules that the AI wrote | a rule with a line refused, kept, hidden in part or still read, one that names a heading or a line that may be one, and one with something to check |
| **Phonetic Spellings** | words that the AI is sure belong to no language and that mix Latin with Greek or Cyrillic letters, each with its sentence. "Choose a language" tags them instead | words with only one of the two signs, listed under "Not in This Group" |

- **Selected beforehand** are only rows and groups without a note. A row with a note, such as "Adds a Dot the Scan May Not Show" or "Looks Like a Sentence", is selected on its own, never together with others. A group with a note above it, such as "Different Printed Look" (the level also holds headings printed differently), starts with nothing selected. The note belongs to the level: when another level is chosen, its own note shows and needs a new confirmation.
- **The approval button** covers the rows that are shown and selected, and says how many. It works once every row of the list has been on the screen in full with its pictures. "Show the next rows" moves down by the rows that fit, less one, so no row is skipped. After a list of ten is decided, the next ten follow.
- **"Select rows to reject"** starts with every tick cleared: nothing is selected beforehand for a rejection. Select single rows, "Select all 20" or "Select the ten shown". The button then says what it does, for example "Reject these 20 decorations". A note above the group needs a confirmation here too. Each rejected picture then needs a description on its own card, and a rejected heading change keeps its old level. When the old levels would skip a heading level, the places are named and need a confirmation. **Phonetic Spellings** can't be rejected together: choose a language for them, or decide each word in its own row.
- **Heading groups** show each line as printed, its level before and after, and the headings around it. When the book has more lines printed alike that the AI left as they are, a separate choice adds them. The same lines stay out as in the group itself. When a level would be skipped, the places are named and need a confirmation, which counts for these places only.
- **"Not in This Group (N)"** below a heading group lists the changes of lines printed alike that keep a card of their own, each with its page, its change, its status and why it stays out. Each has its own "Approve", "Reject" and "Clear choice". "Approve" uses the level that the AI chose for that line, never the group's. These lines have no tick, and no button of the group covers them.
- **From a row to its card and back:** "Show its card" on a row leads to the card, and the card says "Also in Suggested Groups" with a link back.
- **"Undo"** takes back what one press approved or rejected. What a person changed by hand since stays. A row that is listed under "Choices That Differ Between Two Windows" stays too, and "Undo" can take it back once that is decided. Each row also has "Approve", "Reject" and "Clear choice" of its own.
- **Both need the name under "Reviewer".** Each press keeps the name of the person who made it. When several people pressed, the report names each of them.
- **When another window changed the list**, nothing is approved, and the page says so. The rows then show the choices as they are.
- **When the app's answer is lost** on the way, the page asks what was saved and shows that. A press is never made twice, and another window's choice is never written over.
- **The server checks every press as a whole** against the PDF, the AI's order and the saved choices, and approves or rejects all of it, or nothing. A choice marked as part of a group counts only when the server recorded that press.
- `review.json` lists the presses under `suggested_groups`: the group, its rows, `action: "reject"` for a rejection, how many were shown, which were left out, the notes confirmed and how many were changed by hand since. The choices themselves are recorded one by one, as those of the cards.

The groups are made when a run stops for its first review, and kept in `reviews/_audit`, so the page has them from the start. **Review again** never makes a person wait for them: the page opens, says that they are being prepared, and adds them when they are ready. Choices made meanwhile stay as they are.

### The sections and their order

A run made from a PDF edited by hand ([Editing the PDF by hand](hand-edits.md)) has two more sections: **Edited by Hand** (a card for each figure the edit touched, with an **Add alt text** button) before the other decisions, and near the end a read-only **Record: Earlier Review** (the decisions of the run it came from, already in the file).

**When only alt texts were changed by hand,** the review opens with these alone, under "Alt Text Changed by the Edit (2)": each figure with its picture, the text before and after the edit, a field, and "Approve this alt text". "Compared and Found the Same (6)" lists what was compared. This needs two proofs, for the edited PDF and for the same PDF after the pipeline's own steps ([how](hand-edits.md)), and every changed text must belong to one known figure. In every other case the full review opens. That is common: the pipeline often repairs more tags in a finished PDF. "Show the full review" is always at the top, with the number of decisions that have no choice yet, and "Show only the changed alt texts" leads back. Each approval is the same choice that the figure's own card makes.

**The order of the sections** (#227) is the same in the side list and on the page. The scanned pages stand right after "OCR Text", and "Suggested Groups" stands above the cards of "Check First". Sections that hold no choice that changes the PDF come last: "Page-Specific Notes" and "Book-Wide Notes" (in the side list under "Notes from the AI"), then "Record: Earlier Review" and "Applied Automatically" (both under "Records"). A section with nothing to choose isn't shown. "Reading Order" keeps its place with the decisions.

**Show** in the header picks a view of the decisions:
- **Check First:** the decisions most worth checking (below). A line at the top counts the cards that stand only under "All Decisions" and still need a choice, by kind, each with a link.
- **All** lists every decision by kind.
- **Not Reviewed** lists what is left.
- **Changed**, **Rejected** and **Approved** list the decisions with that choice. Approved includes the cards marked **Seen**.
- **Added by You** lists your additions.
- **Needs Fixing** lists the cards the check marks (see [Checks as you go](#checks-as-you-go)).
- **Set in a Previous Session**, in a review opened again, lists the choices still as a previous session left them (see [Reviewing again](review-again.md#what-the-page-shows)).

Each view after All shows its count, for example "Changed (4)", updated as you work (#58). A card whose choice you change stays in the view until you pick the view again, so it never disappears while you work on it. An empty view says "Nothing to show here" and why.

Choosing a view keeps the focus on it, and a screen reader says how many cards are shown. This browser remembers the view, as it does **Hide header**.

The views after All list cards only: the **Edited by Hand** and **Record: Earlier Review** sections and the reading-order panel are in Check First and All (Not Reviewed keeps the figures still without alt text). Word forms are listed under **Languages** in every view.

The **side list** links to every section, by topic. The topics stand in bold, with space between them. Beside a section with choices the list says how many are decided ("3/17", which screen readers hear as "3 of 17"), updated as you work. Once all of a section's items are decided, its count turns green with a check mark. The row of the section that the page is at has a blue background, which follows as you scroll; the list itself stays where you left it. Choosing "Leave as it is" or "Seen" counts as decided. Its last part, the **page index**, lists the pages of the "check first" items. On a narrow screen the side list folds away behind a **Sections** button. The side list's scrollbar runs flush from the header's bottom line (the window's top when the header is hidden) to the window's bottom, with its text kept 8 px from the top and 16 px from the bottom inside it.

### Folding decided sections

**"Fold decided sections"** above the first section turns each fully decided section into one line: "Languages (412) · All Decided · Show". Nothing folds by itself.

- A section folds only when every item in it is decided and nothing in it is open: no problem mark, no choice that differs between two windows, no typed words that are not saved, and not the focus. This also counts for choices without a card, such as a hidden line or a group of page numbers.
- It opens again by itself when one of its choices is cleared or gets a problem mark, and when a link or the browser's own search leads into it. "Show" opens it as well.

### Clearing several choices

**"Select choices to clear"** puts a "Select to clear" tick beside every decided card, and beside the decided rows of the suggested groups. Nothing is ticked beforehand. "Clear the choices of 8 rows" then clears the ticked rows that the current view shows.

- Notes stay.
- Decisions applied automatically and choices that differ between two windows get no tick.
- A tick is for the choice it was set on. When the choice changes before the button is pressed, also in another window, the row is left as it is.
- "Undo" brings the choices back, with what belonged to them, except on a row that was decided again since or whose group approval was undone.
- "Clear choice" on a card or row still clears that one item.

### Check these first

These are decisions in categories where a mistake is likely or affects much of the PDF. They are chosen by fixed rules (no AI), grouped in this order, and sorted by page within each group:

1. **H1 and title:** any decision that makes or unmakes an H1, and the document title.
2. **Style-wide mappings:** each `rolemap` entry, most elements first. One entry changes every element of that style.
3. **Heading-level changes:** a `retype` that changes a heading level, or turns a heading into body text or the reverse.
4. **Screen reader exclusions:** artifact text rules and untagged rules, with their pattern and their pages, a range or a list.
5. **Reading order** (see [The reading-order group](review-reading-order.md#the-reading-order-group)).
6. **Page-specific notes:** deferrals with a specific page range, and the AI's note when it names pages ("PDF 4").
7. **Book-wide notes:** deferrals with no pages, or covering more than half the PDF.
8. **Misread OCR words:** the readings of misread words, the most frequent first, because one reading changes every place the word stands (#224).

### The pipeline's own structure checks

Besides the AI's deferrals, the report lists a few problems the pipeline checks by itself on every book, with the same result on
the same PDF (#227; [the checks](work-order.md#the-pipelines-own-structure-checks)). They are counted items, at most nine a
book, under "Deferred by the Pipeline" and on the report page's "To-Do":

- **"Pages with text a screen reader can't reach"**, under the topic **"Tags and Structure"**;
- **"Running heads still read aloud near the top or bottom of the page"**, under **"Page Furniture"** (shown as "Running Heads and
  Page Numbers"). A running head that one of the AI's hiding rules names is listed with that rule instead; when that rule has no
  top or bottom band and hid other lines, as its own row, **"Running heads still read aloud although a hiding rule names them"**.
  A head with a hiding rule's words on pages the rule leaves out is counted in the apply step's own row, **"Running heads still
  read aloud on pages their hiding rule leaves out"**, which names each rule and page. A line that may be the section's own title
  is said to be one there; a line that is probably the title is only listed with the rule, and should stay;
- **"Possible running heads still read aloud"**, under **"Page Furniture"**: lines at the top or bottom of a page that carry its page
  number, or the words of a running head nearby, but can also be a section's own title. A person looks at each page and marks the line
  as decoration only when it is a running head;
- **"Structure to check"**, under **"Tags and Structure"**: in one row, a contents page with no contents tags, contents entries that
  appear to hold several entries, notes tagged as lists, index or bibliography pages without their entry tags, single bibliography entries without a tag, and chapter labels
  read apart from their titles, also where the title's words stand in a `Span` or a link inside its heading;
- **"Numbered equations on at least N pages"**, under **"OCR and Text"**: each equation requires a description written by a person.
  Only equations with a number at the right are found, so a book without this row can still have equations;
- **"Pages that use a math font"**, under **"OCR and Text"**: other pages that probably hold formulas, because they print with a font
  made for math. A page that uses it for a single sign or a bullet requires nothing. Scanned pages have no fonts, so they are never listed here;
- **"Paragraphs that open with a large first letter"**, under **"Tags and Structure"**: pages where the letter was moved to the front
  of its paragraph ([the rule](work-order.md#large-first-letters)). A screen reader can still say it apart from the rest of its
  word, so a person listens to them. A letter that couldn't be moved is named with the reason;
- **"Endnotes built from their printed lines"**, under **"Tags and Structure"**: what is left for a person in the endnotes the pipeline
  tagged, such as a note whose end couldn't be read clearly, notes after the pages the AI named, or text that a chapter's last note took
  in;
- **"Notes marked \* on N pages are not tagged as notes"**, under **"Tags and Structure"**: footnotes marked with a star that are read
  as ordinary text. Footnotes with numbers aren't checked, so a book without this row can still have footnotes that aren't tagged.

They are not decisions to approve here; they are fixed on the PDF, or noted, like the pipeline's other items. When one of
them says the same as another item, about the same pages, the "Deferred" list shows one row that names both sources
([the list](output-files.md#what-it-shows-from-the-top)).

Contents pages and endnotes are built from their printed lines after the decisions are applied, so the previews on this page don't show
the new entries and notes ([contents pages](work-order.md#contents-pages-built-from-their-printed-lines),
[endnotes](work-order.md#endnotes-built-from-their-printed-lines)). The report lists what was built, with the places to compare with the
page.

### The cards

Each card has labeled lines:
- **Page:** "PDF p. 2 (printed i)", or a page range. Where the PDF's label isn't the number the page prints, the printed one is shown, or none ([The printed page number](output-files.md#the-printed-page-number))
- **Decision type**
- the element, for example **Text on the page**
- **What this does:** a plain-language description of the effect, written by the page for each kind of decision, not by the AI
- **Change**, or **Original** and **AI's choice**
- **Result** (a "Spoken text" card, once a result exists: "Review again"): where the executor put that spoken text, in
  plain words (#180): "Applied to “ChaPter 6” only", "A space is added after “Part II”" (when the only change is the
  space between a label and its title), "Not needed: the printed words already read this way", or "Applied to the whole
  heading: the words sit inside a link" (the element named by its role: heading, paragraph, contents entry).
  - The PDF's text is quoted as it reads, with spaces at its gaps.
  - A result from before #180 reads "Applied to all of its text"
- **AI's reason:** the AI's own short `why`

Decoration rules are described in words (**Hides**, **Where on the page**, **Marked as**). **Hides** counts the lines the rule hides, and how many it matches when some of them are read. All of them are [listed on the same card](#all-lines-a-rule-matches). A result from before that list quotes the rule's texts instead, and shows its pattern only when the pattern isn't plain words. For any other kind of decision, **AI's choice** says what the AI's entry holds, with its pages and texts; more than six lines stand in a closed fold, "All Entries". An element without text of its own is named by its page or counted. The entry itself is kept in the run's record. An **AI confidence** below 1 is flagged on any kind of decision. The decision's ID (for example `retype:1154 0`: the kind of decision and the element's object number in the original PDF) is in small print at the bottom.

**Images:** every card with a page shows that page; heading decisions also show the pages either side. A card that names several pages, such as a deferral, shows up to six of them. More stand in a closed fold, "Pages Named (15)", as small pictures, ten at a time. A range over more than half of the PDF names no page in particular and adds no pictures. Alt text shows the figure crop. An OCR word shows the word cut from the scan, the same image the AI read. Page images are made the first time you scroll to them, so there is no limit on how many a PDF can have.

**A page, larger:** a click on any picture opens it on top of the review page, at 200 dots per inch, so small print, handwriting and formulas can be read. With the keyboard, Tab reaches the picture and Enter or the space bar opens it. It opens at the place that was clicked, or at the outlined line. Its size stands above it ("100%"), beside the buttons "−", "+" and "×". "−" and "+" change the size (the keys do too), the arrow keys scroll the page, and "×", the Escape key or a click beside the page goes back to the same place on the review page. Figures and words cut from the scan open the same way. Where only a page's name is shown, the name is a link that opens the page.

**A figure drawn at a low resolution** (under 150 ppi) has an **Image Resolution** line on its alt text card, or on the card for adding its alt text. Write the alt text as usual: replacing the image is a hand edit, done after the review (see [Finding images that need a better copy](hand-edits.md#finding-images-that-need-a-better-copy)).

**An orphan-text card** shows the text no tag owns on its pages: up to six runs per page, from the audit.

**The cover on its picture's card.** When PDF 1 is a [scanned page without OCR text](review-ocr.md#scanned-pages-without-ocr-text) that holds one picture, and the AI wrote an alt text for it, the picture's card has a part "Scanned Page without OCR Text". It shows why the page needs a look, what OCR read, and the alt text in a field. **Keep as a picture and approve the description** there does the same as the button on the page's card under "OCR Text":
- **One press, two choices.** The page is kept as a picture first, and the description is approved only after that. Both cards then show both choices.
- **"Approve", "Change" and "Reject" decide the description only,** never the page. The page's card then shows that description above "Keep as a picture", to read only, and a choice for the page does not change it.
- **Words typed in one of the two fields** appear in the other at once. "Change" takes them over as the new value.
- **"Clear choice"** on either card takes both choices back while they belong together. They no longer do once one of them was decided again, here or in another window, or when the review is opened again in a new session. "Clear choice" then takes back the choice of its own card, and the message says what the page still has. [Clearing several choices](#clearing-several-choices) and the "Undo" of a group never change the choice for the page.
- **While the two are saved,** both cards and "Finish review" are off for a moment. The answer stands on the card where the button was pressed. When another window changed one of the two, nothing is written over it, and the message names the one to check. That holds for the very same choice by the same person too: it is shown first, and the button has to be selected again. When the answer to a press was lost, the next press finishes it, because the page knows its own save by a mark that it made up for that press (`new_mark`). When the app does not answer at the end, the message says that the choices may or may not be saved, and asks for a reload.
- **Without the button,** the part only says what was chosen for the page: when the description was decided on its own, when the page's text is restored, corrected or listed to add by hand, while the description differs between two windows, and after "Finish review".
- **The part is not shown** when the page has more than one picture, or one that the AI marked as decoration.

### Changing a value

The box for a new value appears only when **Change** is selected. Edits are limited to valid values:

- a heading level from a list (H1–H6, P, Span, Caption, Note, Div), with a warning on a style mapping saying how many elements it changes
- alt text, spoken text and OCR readings as text
- the language from a list of named languages (English, English (US), Hawaiian, Japanese, …), or **Other**, which shows a box for a language tag such as `en-AU`. A tag that is not in the list opens under **Other**, kept exactly as it was.
- a table's reading: **Title Rows**, **Header Rows**, **Header Columns** and **Note Rows** from lists, 0–3, and **Group Rows** and **Repeated Header Rows** as row numbers separated by commas (see [row reading](glossary.md)). A value that is not a whole number shows its problem under the field.
- the table's rows, listed on its card with their numbers, so you can count them from 1: the first rows, the last rows, and the rows that hold one thing, at most 14
- a section move's pages as page numbers (the boxes take digits only)

Artifact rules, reading-order decisions other than a section move, and the remaining keys (`sections`, `links` and the like) can only be approved or rejected. To edit a rule's pattern, edit `workorder.json` by hand (see [Without the page](review-again.md#without-the-page)).

**To undo a choice,** click the selected option again, or **Clear choice** at the right end of the row: the decision goes back to not reviewed. Its note stays. A screen reader says which item the button is for ("Clear choice: Alt text: Figure on PDF 2"). **Clear choice** always takes back the choice for one item. **Undo** takes back what one button did for a group.

**When two decisions would each make an H1** (for example the AI's H1 and one you added), both cards are flagged.

### Names on the cards

A card shows no tag numbers and no codes (#227). A figure is named by its page ("Figure on PDF 2"), and a table or list by its page and size:
"Table 13: PDF 128, 4 rows", "List 5: PDF 12, 6 entries". The numbers count the tables (or lists) of the book in the order of the pages. A table is
named the same on its card, in "Add a decision", under "Choices That Differ Between Two Windows" and in the report. In the groups
of tables and lists converted to text, the number is the row's place in its group. The ID of a decision stays in the record (`review_items.json`,
`review.json`) and in the page's `data-id` and `data-aid`.

### Skip to the content

As on the app's other pages, the first Tab reaches "Skip to the content". It leads to the first card, or to a section that stands before the
cards and has something to decide, such as "OCR Text". The next Tab is then on that card (#227).

### Saving

Every change (a decision, a note, the name, the notes) is saved to the run about half a second after it is made, and at once when you leave its card. The browser keeps a copy as a backup. When you open the page, whichever copy is newer is used; a newer browser copy is saved to the run at once.

The header says **All changes saved** or **Saving…**, right of **Finish review**, in a fixed-width space so nothing moves when it changes. It says **All changes saved** from the start, before any change. It is not announced. A failed save is announced, as an alert that says what to do.

**No edit is lost.** One save runs at a time; an edit made while a save is under way is carried by the next save, which sends the whole draft. A draft older than the one already on disk is never written over it. Stop or Ctrl+C while a save is being written waits for it: it is written whole.

**One review open in two windows.** Each save names the saved version it started from. When another window has saved since, its choices are added to this window, with the line "Choices made in another window were added here.", and this window's own changes are kept with them. A choice, a note, an added decision, the session's name and notes, "Accept without the word forms not sent", the Dictionary Language Rule and each word form's exception to it are compared one by one:

- changed in one window only: that change counts;
- changed the same way in both: nothing is said, whoever made the choice and through whichever button;
- changed differently in both: the saved choice stays, and both are listed at the top of the page, under "Choices That Differ Between Two Windows", with "Keep the saved choice" and "Use the choice that is not saved". Making a choice on the item's own card settles it too. The list is saved with the review, so both windows show it, in any browser, and either one can settle it.

**Each window keeps its own name** under "Reviewer". A name typed in one window doesn't replace the other's. The finished session is recorded under the name in the window where "Finish review" was selected.

What the "Undo" of a group approval covers is joined from both windows. It never takes back an item that a person approved on its own, in either window. "Build a draft PDF" is built from the choices of both. "Finish review" stops once when choices from another window were added, with its own save or an earlier one, and names the first five of them, so that they are seen before they are recorded. No window can finish while two windows differ, or while another window is still saving its choices. A person who types there without a pause is waited for as long as the typing lasts, and "Finish review" says so after about 40 seconds. A window that is silent for 30 seconds counts as closed. A window that doesn't change anything shows the other's choices when a person comes back to it, or when it is loaded again. When nothing is new there, nothing is saved or drawn again.

**Leaving the page.** While a change hasn't reached the run yet, closing the tab or leaving the page first shows the browser's leave-page prompt. If you leave anyway, the last edits are sent as the page goes. A browser sends at most 64 KiB that way, so a very large draft (a big PDF fully decided, with long notes) may not be sent then. The browser's own copy still has it, and the review picks it up when opened again in the same browser at the same address.

## Languages

The "Languages" section lists every word form the language step found in another language, one row per form, with
its places and a line of context. One choice covers every place the form occurs (#118, see [Language tags](languages.md)).

It opens with one paragraph, the same on every PDF:

> Words and passages in another language found in the PDF. A screen reader switches to a language's voice for the words
> tagged with it. Decide each word form: the choice applies to every place it appears. Words in Han characters (used in
> Chinese, and as kanji in Japanese and hanja in Korean) alone are decided one by one, because the same characters are
> used in Chinese and Japanese, unless the reading printed beside them (kana, a Hepburn or pinyin reading, hangul) names
> the same language: those can be approved together. Language tags already in the PDF are also decided one by one, so a
> person confirms each of them. For Hawaiian, most screen readers have no Hawaiian voice, so those words are read with
> the default voice; the tag is still required.

- **The header's progress line** counts the language rows too: "0 of 64 cards reviewed · Languages: 0 of 2,336 decided"
  ("Languages" capitalized as the section's name).
- **Folds by language** (for example "Japanese (Romanized)", "Hawaiian"), plus "Left Untagged by the AI" (non-Latin
  text the AI left untagged) and "Existing Language Tags" (the publisher's own tags). A book with Hawaiʻi Creole English
  can have one more, which is optional: ["Described as Pidgin but Left Untagged"](#words-described-as-pidgin).
- **Each row:** the word form on the left with its status under it, and beside them the text block: the AI's answer,
  a line of context, its places and evidence. The bottom line holds the buttons, then "Change Language": "Approve",
  "Leave untagged", "Change Language" (a publisher's tag: "Keep the tag", "Remove the tag", "Change Language"; a form
  the AI left untagged: "Leave untagged", "Change Language").
  - A form whose suggestion was kept from an earlier try, because the last request brought no usable answer for it, says so
    in a grey line: "Suggested in an earlier try. The last request to the AI brought no usable answer for this word form."
    The line stays after a choice, and when the run is reviewed again. "Check the Language of N Word Forms Tagged …", whose
    buttons decide a whole group at once, says how many of its suggestions are from an earlier try and marks each in its list.
  - "Change Language" sits right after the last button, and
    the text block starts at the list's edge. The rows of one fold line up on that edge; it may differ from fold to fold,
    since the buttons differ.
  - A decided row has "Clear choice" at its bottom right. At phone width the row stacks, with no
    sideways scroll.
  - The "Places (N)" fold sits midway between the place line above it and the buttons below it, 8 px
    from each.
  - Every language list on the page ("Change Language", "Language for Selected Places",
    an added form's list, "Add a word form"'s "Choose a language" and the "Document Language" card's list)
    draws its own arrow, 2 px left of where the browser draws one (a native list's arrow can't be moved): the gray arrow
    of the run page's lists (`--arrow`); its text starts where the browser's own list puts it (a 10 px left
    padding).
  - The arrow's middle is about 10 px from the list's right border (`right 3px`, 14 px wide); the browser's own sits
    7.8–8.0 px from it.
  - In forced-colors (high contrast)
    mode the browser's own arrow is kept. A varying form's list, "Language for
    Selected Places", is 16.5 em wide (15 em for the others) so its label shows whole, also at phone width.
- **Place lists** ("Places (N)", a varying form's list, "Add a word form"'s list and an added form's "Change places")
  have "Select all" and "Clear all" at the top, plus a "Show all" / "Show less" button beside "Clear all" when a list has enough places to scroll (expanding the box to its full height and collapsing it back; hidden on short lists).
  - In a fold they tick or untick
    every place, and the status, the saved choice and the Acrobat boxes follow exactly as for ticks made one by one;
    focus stays on the button and the status line says the result.
  - The button bar sits midway: 6 px from the legend line
    ("Places of "…"") and 6 px from the first place (measured at 800 and 375 px, light and dark). The bar scrolls
    with the list, so a long list shows more places.
  - While a fold's places load, "Loading the
    places…" sits between the box's top line and its bottom line: its ink sits 16 px from the top line and 12 px from the bottom one at 1:1 (one pixel
    either way at some scroll positions, measured to the visible lines).
  - "Add a word form"'s list is a
    scrolling box like the folds' (18 em high), taller: 28 em (420 px); tabbing to a place scrolls it into view. Its search shows "Searching the PDF…" above the box, not inside it.
- **The scrollbar** of a place list runs flush from the box's top line to its bottom border: the
  box no longer scrolls itself (its scrollbar started under the legend, about 9 px below the line); a list inside it
  scrolls, reaching up to the line's inner edge, the legend still on the line and drawn over the list.
  - A cover held at
    the list's top, reaching 6 px under the legend, hides places scrolled up there (before, they showed
    beside the legend, on its line). The box keeps its height and the places their place.
  - At phone width a legend that wraps onto two
    lines (a long word form) sits lower than the list's fixed offset assumes, so those boxes keep a gap of about 11 px.
- **A closed "Places (N)" fold**: its text sits 15 px below the top line and 13 px above the bottom one at 1:1.
- **The language lists are as tall as the buttons beside them** (33.75 px; 29.5 px before), with
  their text start and arrow unchanged.
- **The word form in a place's context** is shown in a pill: on a light tint with a thin border
  and rounded ends, not bold (the pill alone marks it; light: text 14.3:1 on the tint, the border 3.7:1 on
  the panel; dark: 13.6:1 and 3.4:1); in forced-colors mode the border stays.
  - It is used in every place list and in each row's own line of context,
    where it replaces the [brackets] the language step put round the place (only the bracketed words that are the form;
    other brackets in the text stay).
  - Punctuation printed against the form ("(Ton'ishō", "Ishinpō,") stays outside the
    pill; a form broken at a line end ("scrip- ture") is one pill; a pill that wraps keeps its rounded ends on each line,
    with no sideways scroll at 375 px.
- **Italics as printed**: a pill is in italics at the places the PDF prints the form in italics and
  upright elsewhere, in every place list and in a row's context line (that place's italics); a row's title (the word
  form above its status) is in italics only when every place is.
  - Each place's italics come from its characters' fonts
    by the finder's own rule (`lib/langcands.italic_font`); a form broken at a line end is italic when both halves are.
  - The rows show at once and their italics follow a moment later (the server reads the PDF's characters for them).
    Screen readers hear no difference: the italics are visual only. On the large Japanese-subject test book 1,543 word forms are italic at every
    place and 39 at some places only ("Ishinpō": 39 of 40).
- **"Clear choice"**, at the bottom right of a row that has a choice, puts the row back as if never decided ("Not
  reviewed"), and the counts update. An undecided row doesn't show it.
- **The status** reads "Not reviewed", "Approved: Chinese · zh", "Tagged: Chinese · zh" (after "Change Language"),
  "Kept: Hawaiian · haw" or "Removed: Hawaiian · haw" (a publisher's tag), or "Left untagged".
- **"Custom tag"**, the last choice in "Change Language", opens a "Language Tag" field for a language the list lacks.
  - "Confirm" (or Enter; "Use This Tag" before) accepts a well-formed BCP 47 tag whose subtags are all registered (a language, then
    optionally a script, a region and variants; `lib/langtag.custom`, checked against the IANA Language Subtag Registry
    kept in `lib/langtag_registry.json`, File-Date 2026-11-18, downloaded from IANA and converted by
    `tools/langtag_registry.py`), written as the pipeline writes its other tags ("EN_gb" → "en-GB", "ms-Latn" → "ms", a
    deprecated "iw" → "he", a deprecated region "en-BU" → "en-MM").
  - Refused (#176): tags with no voice to switch
    to (und, mul, mis, zxx), the scripts Zyyy, Zxxx and Zzzz, private use (qaa–qtz, Qaaa–Qabx, AA, QM–QZ, XA–XZ, ZZ), a
    variant given twice, and a variant whose registered prefix the tag doesn't start with ("ja-Latn-hepburn" is accepted,
    "fr-hepburn" is not).
  - Two more refusals have their own words: a tag that names a group of languages (the
    registry's collections, such as "bih", Bihari languages): "This tag names a group of languages, not one language.
    Choose the language itself."; and a deprecated language, script, region or variant with no replacement ("CS",
    "vaidika"): "This tag is no longer in use." (one with a replacement is replaced: "heploc" → "alalc97").
  - Anything refused is said under the field,
    marked invalid and focused: "This is not a valid language tag. A tag is a language code, sometimes followed by a
    script or region, such as ja-Latn or haw."
  - The row then reads "Tagged: <the language's name> · <the tag>", or the tag alone when it has no name
    here. It is recorded and applied like any other choice (the work order marks it `custom`, which the check accepts for
    a registered tag), and verify and review.md treat it the same.
- **An AI answer that is not used:** when the AI named a language that is not in the pipeline's list, or a group of
  languages, the row says so with the answer ("The AI's answer, nah, is not in the pipeline's list of languages, or names
  a group of languages") instead of "No AI answer". A language that is missing from the list can still be written: choose
  "Custom tag".
- **Dictionary marks** (#141, Latin only; see [Dictionary Marks](languages.md#dictionary-marks)): a row the AI tagged
  Latin whose every word is in the Latin list shows "Also found in a Latin dictionary."; a form the AI left untagged
  inside a whole known Latin phrase becomes a row under "Left Untagged by the AI" and shows "Part of the Latin phrase
  "prima facie", used in English text. Decide whether it should be tagged as Latin." (without "used in English text"
  where the AI's low-confidence guess is Latin). Neither changes the AI's answer,
  the default choice or "Approve all on this page".
- **A form the AI left untagged** says why in plain words: "a name", "part of English", "not a word of a known
  language", "not sure", "it varies", or, for a low-confidence answer (never tagged), "low confidence; its guess:
  Japanese · ja", or "low confidence" when the AI named no language. A reason with no such wording is not shown, and no
  reason shows no parentheses.
  - Every low-confidence answer is a row a person decides, in any script (#176: 127 rows on the 19 reference books, at most 26 in one book); before, only non-Latin ones were.
- **A form the AI found to vary** ("it varies": a name in some places, a word in others; "Kōshin" in a long PDF is a
  person's name on one page and a rite elsewhere) is decided place by place.
  - Under the line "The AI
    was unsure: this word form is a name in some places and a word in others. Select the places to tag.", its row has a
    fold "Places (47, varies)", closed at first like every other "Places" fold (open at
    first before, so opening its language group opened it too); once opened or closed it stays as the person left it
    when the row is redrawn.
  - It lists every place with the words
    around it, the form in a pill (as "Add a word form" lists them), with nothing ticked, under the legend "Places of "…"".
  - Every other row the AI left untagged (under "Left Untagged by the AI": a name, part of English, not sure, not a word
    of a known language, or no answer) starts with no place ticked too; rows the AI tagged, and rows with a suggested tag
    under "Described as Pidgin but Left Untagged", start with all.
  - **On a row that starts unticked, a language chosen (or a "Custom tag" confirmed) with no place
    ticked records nothing:** the row stays "Not reviewed", its fold opens if closed, and "Select the places to tag
    first, or "Select all"." shows beside the list (a status message; focus stays on the list). "Leave untagged" works
    with any ticks. Ticks changed after a choice keep updating it.
  - The row's language list reads "Language for Selected Places": the language goes to the ticked places only, and
    unticked places stay untagged. The status reads "Tagged at 3 of 47 places: Japanese (Romanized) · ja-Latn"; ticking or
    unticking a place afterwards changes it at once.
  - With nothing ticked, the form is left untagged. The choice is kept
    per place (each place's id in the decision); "Build a draft PDF", the Acrobat boxes and the finished PDF tag only
    those places, verify checks them, and review.md says "tagged at 3 of its 47 places, chosen by the reviewer".
- **Every other row has a fold, "Places (N)"**, under the row's place count and page links (which
  stay: the first 8, then "…").
  - Opened, it lists every place of the word form the same way (page, then the words around
    it with the form in a pill; a word broken at a line end is one entry whose two halves are ticked together, and each half
    counts as a place in "Places (N)" and the status, as in review.md, so "Places (40)" may list 39 entries), **all
    ticked** on a row the AI tagged (none on a row it left untagged: above).
  - The places are fetched the first time the fold opens. The PDF's text they come from is read in the
    background when the review page opens (below), so the first fold no longer waits for it.
  - An unticked place stays untagged; the ticked ones get the row's language, the AI's on "Approve" or the
    one chosen in "Change Language". The status reads "Approved at 38 of 40 places: Japanese (Romanized) · ja-Latn" (or
    "Tagged at 2 of 3 places: …" after "Change Language"), and "Left untagged (no place selected)" with none ticked.
  - With
    every place ticked nothing is recorded and nothing changes from before; "Leave untagged" ignores the ticks (and keeps
    none in the decision), and
    "Clear choice" puts the ticks back as they started (all, or none on a row the AI left untagged).
  - The ticks are kept per place in the decision, as for a form that varies, and
    checked the same way on the server (only the form's own places count); "Build a draft PDF", the Acrobat boxes, the
    finished PDF, verify and review.md follow them ("tagged at 38 of its 40 places, chosen by the reviewer", also in the
    group-approval list).
  - Rows for the PDF's own tags ("Keep the tag" / "Remove the tag") have no fold: an unticked place
    there would mean removing the publisher's tag at that one place, which the executor does per word form only.
- **"Added by a Person"** is a fold like the language groups, "Added by a Person: 1 word form (18
  places)", where the added rows were listed before. It opens by itself when a word form is added, and when a "See here"
  link leads to an added row; otherwise it keeps the state the person left it in across redraws.
  - The gap above it (from "Add a word
    form", or from the open add box) and the gap below it (to the first language fold) are the gap between two language
    folds; with no added word form, the button sits that same gap above the first fold.
- **"Add a word form"** (#176), at the top of "Languages", for a word or phrase the AI's list missed; while
  the panel is open the button reads "Hide" (its accessible name "Hide Add a word form").
  - The reviewer types it as the
    PDF prints it under "Word form or phrase, as printed in the PDF" (an exception to Title Case), or pastes it from Acrobat, and selects "Find" (or Enter); "Searching the PDF…" shows in the
    status line while the server looks.
  - Every message under the field has a "×" button named "Dismiss", right beside it,
    in the page's gray and a little smaller (15 px), its target still 28 × 28 px (WCAG 2.5.8 asks 24); a hidden
    message takes no space, so the summary line sits 4 px under the field.
  - Every word of the PDF's text is searched, not only the AI's candidates: words in a row, case and spacing ignored,
    apostrophes (' ’ ‘ ʼ) ignored, marks kept, a word broken by a hyphen at a line end read joined, never across a
    bracket (`review/addform.py`, the finder's own word splitter with `only=`).
    - Apostrophes: "Ton'ishō", "Ton’ishō" and "Tonishō" all find "Ton’ishō", and the form added is recorded
      as the PDF prints it; the ʻokina, U+02BB, is a letter, so "pau" doesn't find "paʻu".
    - The ʻokina: inside a word of Hawaiian shape, ' ’ ‘ ʼ and ʻ that
      start the word or follow a vowel, and come before a vowel, are one mark, the ʻokina, so "Hawai'i" typed on a
      keyboard finds "Hawai‘i" and "Hawaiʻi", and "pau" doesn't find "pa‘u"; a mark after a consonant, or before one, is
      never an ʻokina and is dropped as the line above says, so "Kan'ei" finds "Kanei" and "‘He" finds "He".
    - A word in single quotation marks ("‘aloha’") has them dropped first, so it finds "aloha".
    - Marks kept: a form typed without them, "Tonisho", gets "Found with different letters: "Ton’ishō"".
    - A form in Chinese, Japanese or Korean characters is also found inside a longer run of characters, since that text
      has no spaces between words. A search takes about a second (the large Japanese-subject test book: "Kyoto", 18 places, 1.5 s) once the
      PDF's text is read; see "The places' text, read in the background" below.
  - **Context:** every list of places ("Add a word form", "Places (N)" and a varying form's list) shows 10 words on each
    side of the place (6 before). A word is a piece with at least one
    letter, in any script (Chinese and Japanese characters count); numbers and punctuation between the words are shown
    as printed but not counted, and each side stops at 25 pieces even before 10 words, so an index line of page numbers
    doesn't run on (`review/addform.py` `side`, `CONTEXT_PIECES`). The row's own line of context is unchanged.
  - **Not in the text:** "This word form is not in the PDF's text. Check the spelling, or copy it from the PDF.", with
    "Found with different letters: …" when it matches only with other marks or case. The field stays focused and marked.
  - **Already listed** (any row of the same form, case and spacing ignored, whatever its language): "This word form
    already exists in the language rows. See here" under the field ("here" is named "See the row for <form>" for screen
    readers); "here" opens the row's fold and moves focus to the
    row's decision ("Approve", "Keep the tag").
    - **Already added** by the reviewer: "This word form has already been
      added. See here", where "here" goes to the added row (its "Change Language"); its language or places ("Change
      places", "Save") are changed there. The page doesn't move by itself; the note is said in the status line.
    - A form held back (under "Word Forms Not Sent", never sent to the AI) has no row, so it is searched
      like any other, with "This word form was not sent to the AI: select the places to tag."; it can then be added.
    - A form the filter left out before the AI request (a scientific name, an OCR fragment, a pronunciation respelling,
      a web address or file name; #162, #220) has no row either: it is searched like any other, with a gray line under
      the match saying why, "Not sent to the AI: OCR fragments and stray symbols", and it can be added. These forms have
      no list on the page: their counts and up to 20 of each kind are in `review.md`'s "Excluded before the AI request",
      and the full lists in `record.json` and the run's language files (see [Languages](languages.md)).
    - A form the AI left
      untagged with no row (a name, part of English) is searched like any other, its places listed with "The AI left this
      word form untagged as a name: select the places to tag."; its own untagged places don't count as an overlap.
  - **Otherwise** the places are listed under "Places of "…"" (focus moves to that heading), as a group of boxes, each
    labelled with its page ("PDF 12 (printed x)") and the words around it, with "Select all" and "Clear all"; the first
    200 are listed, with "And N more places, not listed: "Select all" selects them too.".
    - Every place is selected at
      first, except when every word of the form is an English word ("mono", "Kyoto"), or when the AI left it untagged as
      a name ("The AI left this word form untagged as a name: names need no language tag. Select the places to tag, if
      any."): then none is. When no place can be tagged, the places are listed with their reasons and nothing else.
    - Each place shows the words around it, the word form in a pill (bold before); the summary line ("4 places
      in the PDF") takes focus.
  - **A place that can't take a tag** says why in place of its box: "This place can't be tagged: the word is drawn in two
    pieces.", "This page can't take language tags." (a run not in the tag tree, or a page whose text is rewritten from
    OCR), "In a heading with its own spoken text: left untagged." ("In text …" when the text with spoken text is not a
    heading; below), or "Part of "Genji", already listed." ("Holds" or "Overlaps" for the other cases).
    - "listed" is a link to that row, in an orange checked at 4.5:1 in both themes:
      a tag over a listed row's place would cost that row its tag. Only forms a person decides block a place: tagged
      ones and those with a row on the page. A form the AI left untagged with no row (an italic English "Tale of") doesn't
      stop "Tale of Genji".
    - At "Finish review" an addition is checked again against the choices made: one that overlaps a
      form tagged in this review is refused ("overlaps the word form "…", which you tagged"). A place already in another of the reviewer's additions
      can't be selected either ("…, already added."); the check refuses overlaps and duplicates in any case.
  - A language from the same list as "Change Language" (or "Custom tag"), then "Add the word form". The form is listed
    under "Added by a Person": "Japanese (Romanized) · ja-Latn · 3 places", with "Change Language" (its list ends with
    "Custom tag", as the AI rows' does), and "Change places" and "Remove" on one line, until "Finish review".
    - It is saved with the other choices, carried by "Review again", checked again when it is
      applied (every place against a new search, so nothing the search didn't give is tagged), and counted as decided.
    - The executor tags it and verify checks it like any word form; review.md lists it as "added by a person", with the name
      that stood in "Reviewer" when it was added or last changed. No AI
      request is made.
- **A form with no AI answer at all** (#137) says "No AI answer", never that the AI left it untagged, with the reason
  the run recorded: "its reply could not be matched to this word", "the AI named a language that is not in the
  pipeline’s list, or a group of languages", "its answer was not in the expected form", "the reply skipped this word", "the AI’s reply stopped before this word"
  or "its request did not finish". A run made before these reasons were recorded shows "No AI answer" alone.
- **A form decided by the reading rule** (#123: Han characters alone, the characters used in Chinese and as kanji in Japanese and hanja in Korean, with a reading printed beside every place)
  says "The reading printed beside it tags it as Japanese (a fixed rule, not the AI: every place has the reading)". A
  person approves it like the AI's.
- **The reading printed beside the characters**, for a form in Han characters alone that has one outside a
  bibliography, is shown under the text block: 'Reading printed beside it: "fujō" (Japanese)', with ", not the language
  of the tag" when it names another language, both languages when its readings disagree, and "at 1 of 3 places" when
  not every place has it. It is worked out from the text around the characters (`lib/hanreading.py`), never from the AI.
- **The tag written into the PDF** is shown beside a language's name, in gray, in two places only: each row's status
  under the word form ("Tagged: Chinese (Traditional) · zh-Hant", "Approved: …", "Kept: …", "Removed: …") and the
  "Change Language" list ("Chinese (Traditional) · zh-Hant"). Fold headings ("Chinese (Romanized): 110 word forms (241
  places)"), the AI's line ("The AI tags it as Chinese (Romanized) (high confidence)"), the low-confidence guess
  ("low confidence; its guess: Japanese") and the PDF's own tags line show names only.
  - It is the value that becomes the PDF's /Lang, never one worked out from the name. For a tag already in the PDF it is
    what "Keep the tag" leaves: a code tidied to its shortest form, a language's name replaced by its code when its words
    fit ("Hawaiian" → haw), or the value as written when it is left for a person ("Hawaii" on mostly English words) or
    sits in the page's marked content alone.
  - A name's fit is checked on the word form's text; apply.py checks the whole
    tag's text, so the two could differ for a tag that holds more than one run. The OCR language choice, the "Finish
    review" dialog and the run page show names only.
- **Pages.** A language with more than 25 word forms is shown one page of 25 at a time (100
  before).
  - Above and below the rows, numbered page buttons come in fixed blocks of ten (1–10, 11–20, …; the last block may be
    shorter). "<" and ">" open the first page of the previous or next block and show only where there is one; a language of
    ten pages or fewer shows its numbers alone.
  - The page shown is blue, bold and bordered, and `aria-current="page"`. "..."
    opens a "Go to Page" field with "Go" (Enter works too); a number outside 1 to the last page gets a message under the field
    ("Enter a page number from 1 to 48."), never a jump.
  - "Page 45 of 48" stays as a heading above the rows. Every control is
    a button of at least 44 by 44 px, named "Page 12", "Previous pages", "Next pages" and "Go to page" (the arrows and "..."
    have the same words as tooltips).
  - After a page change, focus goes to the "Page N of M" heading, and a polite live region
    says which word forms are shown ("Word forms 4,401 to 4,500 of 4,722 in Pali are shown.").
  - A page is a fixed slice of the
    server's order: decided rows stay where they were. Pages are not kept: every session, a "Review again" included, opens
    each language on page 1, with every decision kept.
- The fold's bar counts the whole language ("4,542 of 4,722 not reviewed"; `language_summary` sends each fold's row ids),
  not only the page shown.
- "Language Tags" on "Ready to Ship?" reads "Approved" once every form is decided.

### The places' text, read in the background

The places of "Places (N)", a varying form's list and "Add a word form" come from the PDF's text: each page's text
(PDFium), the tag tree (pikepdf) and each page's characters (pdfplumber). Before the preload below, a search read all of it at
once, the first time one was made: on the large Japanese-subject test book (323 pages) the first "Places" fold took 13–35 s, the reading of every
page's characters about 9 s of it.

Now (`review/addform.py` `Search.preload`, `review/server.py` `Foreground`):
- **When the review page opens,** the server reads that text in the background: every page's text, one page per hold
  of the page images' lock; then the tag tree; then each page's characters, one page at a time (`lib/plpages.Lazy`).
- **Page images, Acrobat boxes and searches always come first.** Every request to the server, and the boxes worked out
  in the background, hold the server's foreground gate while they work; the preload waits before each page while the
  gate is held, so it delays none of them by more than the page in hand. At the start the boxes are worked out first
  (on that test book about 25 s), then the preload reads (about 10 s).
- **A fold opened before the preload ends** reads only what it lacks: the text of pages not read yet, the tag tree if
  not built, and the characters of the pages its word form is on (16 of 323 for "Shōyūki"), never the whole PDF.
- **While the page is served** Python switches between threads every 0.5 ms, not every 5 ms, so a search's many short
  PDFium and pikepdf calls don't wait behind the boxes' thread (it halved a fold opened while the boxes were being
  worked out; the boxes took as long). `PLACES_PRELOAD=0` turns the preload off (for measuring, or on a machine
  short of memory).
- **What it holds in memory** (kept as is, with no size limit): every page's characters,
  as the first search held them before the preload, now from every open of a review with language rows. On teika (281
  pages, 621,029 characters) the review server's memory grows by about 290 MB and stays there while the page is open
  (about 470 bytes a character), so a PDF of 2 million characters holds about 1 GB.

Measured on copies of the large Japanese-subject test book (`runs/176-line-end-hyphens/round22/preload/`), the time to open "Shōyūki"'s fold
(88 places):

| Fold opened | Before (two runs) | With the preload |
|---|---:|---:|
| Right after the page opens | 35.0 s, 19.4 s | 5.0 s |
| 2 s later, while the boxes are worked out | 33.7 s, 34.2 s | 13.5 s |
| 45 s later (the preload done) | 17.8 s, 13.2 s | 1.1 s |

A page image took 0.01–0.17 s in every run, before and after, also during the preload and during a fold's search.
The machine was busy (load 12–14), so single runs vary; `summary.txt` there has every run.

### Open in Acrobat

Each page in a row's places ("1 place · PDF 58"; a screen reader hears "Open PDF 58 in Acrobat") opens the PDF in Adobe Acrobat (or Acrobat Reader) at that page, and
"Show all word forms in Acrobat", at the top of the section, opens it at the first page that holds a word form (#143).

On a PDF with more boxes than one copy should hold (`ACROBAT_RANGE_BOXES`, 4,000 by default), buttons below it open a
range of pages each ("Show PDF 5–277 in Acrobat"), with the line "The full copy can be slow to open on a large book. A
range of pages opens quicker:" (from a measurement: copies of 500 to 2,000 boxes opened at once or in a
few seconds; 8,461 took about 16 s to load and stayed slow for minutes, every box drawn).

**Quick View**: "Show all word forms in Acrobat (Quick View)", beside "Show all word forms in
Acrobat", opens a review copy with every box **drawn on its page** rather than added as a comment, with the line "Quick
View draws boxes on the pages rather than adding comments, so word forms and languages aren't visible on hover."
- **What it gives:** the whole PDF opens at once, however many boxes it has (5,951 box comments
  kept Acrobat slow for minutes; the drawn copy opened at once). It opens at the first page with boxes, in the same
  colors, and dashed or solid as the boxes' source is (below).
- **What it loses:** the boxes aren't comments, so hovering one shows nothing, Acrobat's "Comments" list is empty, and
  no box is amber (there is no word form opened). To see a word form and its language, open its page link or a range.
- **How it is drawn:** each page's own content is wrapped as it was, then the boxes are drawn after it as page
  decoration (an artifact, outside the tag tree), so the copy's tags and reading order are the PDF's own. The copy is
  marked "(Review Copy, Not for Release)" like the others, and is thrown away the same way.

**While the whole PDF's boxes are prepared** (a first open of the section, a draft just built, or after a change),
"Show all word forms in Acrobat", Quick View and the range buttons are grayed, and selecting them does nothing until the
boxes are ready. They stay in the keyboard order, so a screen reader still finds them (announced as unavailable). The
page links in the rows stay active: each boxes only its own pages.
- **The status line** under the buttons says "Preparing the boxes…", in place of whatever it held: at once when the
  page opens or a draft is ready; after a change, only if the boxes are still being prepared a second later (a rebuild after a change usually takes about half a second, and the line appearing and going moved the
  page).
- **The page asks the server one question at a time** about the boxes, however quickly changes are made.
- **No line says the copy opened:** Acrobat opening it is the answer. The status line keeps its other messages (a copy
  that couldn't be made, Acrobat not found).

Acrobat opens a **review copy** of the whole PDF, marked "(Review Copy, Not for Release)" in its title, with a box
around each language tag: on the page opened and the pages before and after it for a page link, on every page for "Show
all word forms in Acrobat":

| Box | Color | Line |
|---|---|---|
| The word form you opened | amber | thick (2.5 pt) |
| Every other word form | blue | thin (1.25 pt) |
| Not tagged yet | the same colors | dashed |

- **Where the boxes come from,** said in the gray line under the button:
  - after "Build a draft PDF", the draft's own tags, while the choices are the ones it was built from;
  - on "Review again", the tags in the current result;
  - otherwise (a first review, no draft), dashed, since the tags don't exist yet: the places as the review's choices
    stand when last saved: the AI's word forms, without those left untagged with "Leave untagged", in the
    language chosen with "Change Language", and the added word forms.
    - They are worked out again after each change, in
      a fraction of a second: each place's boxes are kept for the PDF (about 10 s on that test book before), and a
      page link boxes only its own pages.
    - "Build a draft PDF" applies all of the choices, added word forms included, and the boxes then come from its tags,
      solid.
- **A box surrounds a tag's content as Acrobat's own tag box does:** each element with its own language, one box per
  line (a word broken across lines gets two). A tag in a regional form of the PDF's own language (en-GB in an en-US
  PDF) gets no box. A tag that is not one of the review's word forms says so in its comment ("tagged by the
  publisher", or "tagged by a fixed rule" for kana and hangul).
- **Each box is a comment:** "Word form: Kokinshū · Language: Japanese (romanized) · PDF 16". Acrobat's "Comments" list
  is then a list of every word form. The boxes don't print and are locked.
- **The check:** when the boxes come from tags, a row whose tag doesn't cover one of its places says so ("2 places where
  the tag does not cover the word: PDF 58, PDF 61"). It is shown only while the row's choice is the one the tags were
  built from: a choice you just changed is not flagged.
  - When such a place is inside text with its own spoken text (a
    heading whose spelling was corrected for screen readers, say), the row says so: a screen reader reads that spoken text
    in place of the words, so the word can't carry a language tag of its own there (for example "Māras" in two chapter
    headings of a long PDF).
- **Places a tag can't reach** (the rule: every number and list about language
  tags matches what the executor tagged in the current result).
  - **Where they come from:** with a result (Review again), the executor's own record: every place it refused, with its
    word form and place id and its reason, nothing guessed and no limit on how many; and the places inside a run a fixed
    rule tags (kana or Hangul), which are tagged there, with the run.
    - The result's tag tree, walked once when the review
      page starts, says whether a place under spoken text is in a heading (H1–H6, or a role mapped to one), and covers a
      row the result never tried (a word form the AI left untagged that a person tags).
  - **Before a result** (the first review of a run stopped before apply), they are predicted from the PDF's structure:
    spoken text it already has and the spoken text the work order will add (the AI's spoken text decisions on headings
    and other elements, so "Māras" in that test book's chapter titles is grayed on the first review), figures, formulas, and
    pages rewritten from OCR.
    - Rotated or vertical text, and where a tag would change how the page looks, are known only
      once the PDF is processed (finding them before the first review is #187 (Review step: find places a language tag
      can't reach before the first review), a later branch). There is no section-wide notice (these
      cases are rare). A result made before this exact record (no `record: 2` in the apply log) is read as before.
  - **On the row:** under its status ("Not reviewed", "Approved: …"), in orange: "1 place can't be tagged" or
    "2 places can't be tagged", on every row with such a place, and on an earlier addition under
    "Added by a Person". A place inside a fixed rule's run is tagged with that run, so it isn't counted there.
  - **Before a result** (#180): the work order's spoken text grays nothing, since it now goes on the
    corrected words only and where it keeps a whole heading is known only after the PDF is processed. After "Review
    again", the places come from the executor's own refusals, as above. A real prediction before the first review is
    #187 (Review step: find places a language tag can't reach before the first review).
  - **In the lists:** the row's "Places", "Change places" and "Add a word form" show such a place with no box to tick,
    in gray, with the executor's reason in plain words: "In a heading with its own spoken text: left untagged.", "A tag
    here would change how the page looks: left untagged.", "Inside a figure, which is read by its alt text: left
    untagged.", and so on. "Select all" leaves it out.
    - "Change places" and "Add a word form" also gray part of a run
      with rotated or vertical characters ("In rotated or vertical text"), which the executor refuses; the row lists know
      that place only from a result, since it needs each page's characters.
  - **The row:** "Places (17 of 19)": the places a tag can reach of the places listed. The status counts only those:
    "Approved at 16 of 17 places".
    - While the row's choice tags the word form it says which place and what to expect:
      "2 places are left untagged: the heading on PDF 141, the heading on PDF 182. The word is inside a heading that has
      its own spoken text, which a screen reader reads instead of the printed words, so a language tag would be ignored.
      In Acrobat these places have no box; the word is read in the language of the text around it."
    - Other reasons are
      named the same way ("A tag here would change how the page looks."), with the pages beside each reason when there
      are several.
    - A place inside a fixed rule's run is said apart: "1 place is tagged with the whole run around it by a
      fixed rule, not as this word form: PDF 9."
    - A place tagged in some of its pieces (a grown place retried word by word)
      is not gray; the note says "1 place is tagged in part: PDF 5 (2 of 3 words). A tag here would change how the page
      looks for the rest."
    - A word broken at a line end, tagged as one word, counts as one place in "Places (N)" and in the
      fold's heading. An earlier addition under "Added by a Person" gets the same note, and counts a
      broken word once in its "N places".
  - **The folds' headings** ("Sanskrit (Romanized): 51 word forms (284 places)") count the rows the fold lists and
    their places, less the places a tag can't reach. They stay fixed while you decide (earlier totals followed each choice): a language change, "Leave untagged" or an untick shows in that row's
    own status ("Approved at 16 of 17 places", "Tagged: Pali (Romanized)"), not in a heading. A fold with no single
    language ("Left Untagged by the AI", the PDF's own tags) shows the places it lists.
  - #180 (Executor: spoken text on a whole heading hides the language of words inside it) would make the spoken-text
    places taggable. A place the copy can't show (a page whose MediaBox doesn't start at 0 0, a number used by two
    streams) is counted under the row.
- **How to confirm a tag** with Acrobat's own box: after "Build a draft PDF", open a page link, select the word at the
  amber box, then in the "Accessibility Tags" panel use the options menu's "Find Tag from Selection". Acrobat selects
  the word's tag and draws its own magenta box over the word, which should cover what the amber box covers. Before a
  draft, the command finds the PDF's existing tag there (usually the paragraph), since no language tag exists yet.
- **A review copy is a throwaway.** Nothing is read back from it: tags or comments changed in Acrobat are never used,
  and they go with the copy. When Acrobat asks whether to save on closing, choose "Don't Save".
- **The PDF itself is never changed.** The copies sit in the review page's own temporary folder (on Windows, a folder
  of their own in the Windows temporary folder). Each new copy removes the older ones, and they all go when the review
  page closes. Windows can't remove a copy Acrobat still has open; the next review page removes it.
- **Close earlier copies as you go.** On PDFs with thousands of word forms, Acrobat slows down when several review
  copies with every box ("Show all word forms in Acrobat") are open: each one's comments keep a processor busy while
  they load (about 35 seconds for 4,000 boxes).
- **Without Acrobat** (or on a computer where it can't be started), the line says so and offers "Open the review copy
  in the browser"; the browser's own PDF viewer shows the boxes too.

### Word forms not sent

When the language step held word forms back (they didn't fit the dollar limits, #159), the section opens with a line
saying how many and why, and the fold "Word Forms Not Sent" lists them by kind (the first 200). They can't be decided
here: they were never sent, so they have no suggestion.

"Accept without the word forms not sent" lets the PDF be Ready
without them: the choice is recorded at "Finish review" with the reviewer's name, and a later "Review again" keeps it
while the same word forms are held back. Until then it is kept in the draft with the count and hash of the forms, so a
reload keeps it; "Undo the acceptance" takes it back.

The line is in the past tense here ("… were not sent to the AI …
They are not tagged"), since the run is over. When every word form was held back, the heading reads "Languages" with no
count. See [Word forms not sent](languages.md#word-forms-not-sent).

### Symbols inside words

Some PDFs draw a letter or a sound mark as a tiny picture inside a word, and a screen reader skips it (#227). The section
"Symbols Inside Words" lists every such symbol that has no text in the PDF, one card for each drawing: its
picture, and every place with its page, the words around it and the printed line, on which the drawing is outlined. A drawing with
more than ten places shows them ten at a time. When the audit doesn't know where a drawing stands, its place has the words only.
The words beside a drawing are the characters stored in the PDF, without their size or height, so raised numbers and small
capitals look like ordinary ones. They come from the audit: a run audited earlier keeps the words it has.

- **Use this text** gives what the person enters to every place of that drawing that has no text yet. No text is suggested.
- **Clear choice** beside a place takes back the text of that place alone, for a place that differs. The field then offers it again.
  Each place with a text is also an ordinary card under "Added by You".
- The buttons below the places cover the whole drawing and say how many places: **Undo the text at 3 places** and **Undo leaving 2 places without text**.
- Two drawings are grouped only when their picture data is identical, so one letter can have more than one row.
- **Leave without text** records for a drawing that its places stay as they are ([Leaving an item as it is](#leaving-an-item-as-it-is)).
- A symbol left without text stays in `review.md` and in "What Needs a Person". Runs whose audit came before this list don't show the section.

### Leaving an item as it is

In six sections nothing changes in the PDF until a person chooses something: "Tables on Scanned Pages", "Pages That Look Like Plain Text",
"Lines That Look Like Headings", "Text Read Late", "Symbols Inside Words" and "Edited by Hand". There, leaving an item as it is is a choice of its own (#227).

| Section | The button | The status afterwards |
|---|---|---|
| Tables on Scanned Pages | "Leave as it is" | Left as ordinary text. |
| Tables on Scanned Pages, a table over several pages | "Not one table" | Not one table: these pages stay as ordinary text. |
| Pages That Look Like Plain Text | "Keep as a picture" | Kept as a picture. |
| Lines That Look Like Headings | "Leave these lines as text", or "… as they are" | Left as text., or Left as they are. |
| Text Read Late | "Leave it where it is" | Left where it is read now. |
| Symbols Inside Words | "Leave without text" | Left without text. |
| Edited by Hand | "Leave without alt text" | Left without alt text. |

- **It counts.** The side list says "3/17": the items with a choice of either kind. An item without a choice says "Not decided yet".
- **It requires a name** under "Reviewer". The name and the day are recorded; the page doesn't show them.
- **It changes nothing in the PDF** and is not an approval. It isn't in the work order, and what it leaves open stays a finding in the report, with "left as ordinary
  text by … on …" beside it.
- **A later review shows it again.** When the item has changed since (another reading of the table, a line more in the group, another PDF after an edit by hand),
  the page asks about it again and says why.
- "Clear choice" takes it back ("Undo" for a group of lines or page numbers). An item holds one choice: choosing the other one replaces it.

### Tables on scanned pages

On a scan, a printed table is read as ordinary text, with no rows or columns. "Tables on Scanned Pages" (#227) offers some of them
to a person, one at a time. A table is built only when the person selects "Build this table" on it. Until then nothing changes, and
no button approves more than one.

- **The Printed Page** is on the left, **What Was Read** on the right. Selecting a cell lights its row, its column and its place on the page. Moving the pointer over a cell does the same. The arrow keys move between cells.
- A click on the picture opens the page large on top of the review page, at 200 dots per inch.
- Compare every word, column name and value with the page. A dashed cell marked "(check)" is doubtful. "Cells to Check" lists these cells under each reason, and selecting one goes to it in the table.
- A number is marked when it is written differently from most others in its column: no decimal point where the others have one, a missing or misplaced comma, a hyphen, colon, gap or letter inside. Columns with fewer than four numbers, year ranges and rows in another unit are left unmarked. Where a column holds a second number in brackets, as in 120 (45%), only the first one is compared. The value itself is never changed.
- **A number without a mark can be wrong too.** A misread digit (37 for 31) looks like any other number, and no mark finds it.
- **A lost minus sign is never marked** (4.2 for -4.2). Compare the sign of every number with the page.
- **Header Rows** and **Header Columns** start at the numbers that were read. Changing one takes an approval back, and the card says so. A choice to leave the table stays.
- **Leave as it is** is a choice too, and counts as one ([Leaving an item as it is](#leaving-an-item-as-it-is)). **Clear choice** takes either choice back.
- **A table over several pages** is offered as one (#227). **The Printed Pages** shows the pages below each other, each with its part of the table, and one approval covers all of them. When the later pages print the header rows again, the number of header rows can't be changed, and the card says why. Those repeated rows are read once. **Not one table** leaves all of its pages as ordinary text. Select it when the pages don't hold one table, or when any part is wrong. How pages are joined: [Tables over several pages](digest.md#tables-over-several-pages).
- **Something printed in an empty cell** gets a note with the row and the column. The OCR didn't read it, so compare that cell with the page.
- A word the OCR misread is not corrected here. A value that is not the one printed in that place is a reason to leave the table.
- One sentence at the head of the section says how many other areas that look like printed tables can't be built on the page. The report lists them under "Deferred", in "Tables and Lists", each with its reason. After the review a person compares each with its page, and tags the real tables in a PDF editor. In a PDF where no table can be built, the section isn't shown.

The rows and columns are worked out from where the words stand, so they can be wrong in ways that look right. Nobody outside the
project has tested yet how often a person misses such an error in this view. Listen to each built table with a screen reader.

### Pages that look like plain text

Some page scans are tagged as one picture although only text is printed on them. "Pages That Look Like Plain Text" (#227)
shows these pages small, twelve at a time, none selected. A selected page stays selected when the list is turned, and the line
above the buttons says how many of the selected pages are on other pages of the list. A click on a page opens it large on top of the review page, where handwriting,
formulas and small drawings can be seen. The person selects the pages that hold only text, one by one, then "Treat selected pages as text",
and confirms once for the pages named there. "Keep selected pages as pictures" records the other choice for them. No button selects all of the pages.
Each page has its own "Keep as a picture" and, once chosen, "Clear choice" ([Leaving an item as it is](#leaving-an-item-as-it-is)).
Pages that hold only text, tables and forms are offered too, although their ruled lines are drawn (#227). Such a page with a table says that, as text,
the table is read as running text until the table is built as well.
A page on which two or more lines look like formulas isn't offered and stays a picture: formulas go to a person. A single or badly
read formula isn't noticed this way, so each page still has to be looked at.

The page looks the same afterwards. Its picture tag is taken out, so it requires no description, and a screen reader reads only its
words. Keep a page as a picture when it holds a drawing, a map, a formula or handwriting: nothing on it but the text will be read.
A description of such a page that the person approved or wrote themself has to be removed first; the AI's goes with the picture.

Both kinds of approval are for exactly what was shown. If the PDF, the picture, the reading or a warning changes, the approval no
longer counts, and the page says so beside that table or page and asks for a new one. Reviewing again keeps the earlier name and date on an
approval that stays the same. `review.md` lists what was built or treated as text, by whom, and what was left. The name is the one in
"Reviewer" when the button is pressed, also when another person finishes the review.

### Headings set by a rule

Two rules of the pipeline work on headings after the AI's decisions: one makes a title that the contents page names a heading, the other
gives a second title (H1) the level of the same kind of heading on its page. "Headings Set by a Rule" (#227) shows these headings in
"Review again", because they exist only once there is a result. Each page has one card: its image on the left, its headings directly
beside it, one under the other, each with what the rule did and its choices. A title whose level the rule could not tell is shown too, as ordinary text.

- **"Not a heading"** makes the line ordinary text again.
- **"Use this level"** gives it the level shown in the list. The list starts at the rule's own level, so one press confirms that level.
- **"Clear choice"** takes the choice back.

The next result has the choice, and the heading is no longer listed under "Deferred". The status on the page says what was chosen and
whether that was in a previous session, never by whom. `review.md` names who decided it and when. Reviewing again keeps the choice, with
the earlier name and date. A heading with no choice stays as the rule made it, and stays listed. The name is the one in "Reviewer" when
the button is pressed, also when another person finishes the review.

A cutout of the page with the line marked stands with each heading. Under it the page says what a choice does to the levels: a skipped
level, a second title (H1), or, after "Not a heading", how many smaller headings then belong to the chapter before. It quotes the
headings it names, with their pages. The check before "Finish review" counts the same headings, because the result keeps a list of all its headings in reading
order. A result made before that list existed has no such messages, and the page says that the levels are checked in the next result.

In a book with more than ten of these headings, lines that look alike (all uppercase, or all starting with a number) are also shown
together, all of them open above the buttons, each with its cutout. "None of these are headings" makes every line of the group without a
choice ordinary text. One press takes that back, but only for the lines that this button changed. A choice made for one line on its own stays.

### Hidden lines to check

A rule that hides running heads or page numbers can also name a line of the text: a chapter's label above its title, a list's title, a
label in a drawing. The pipeline compares every hidden line with the lines hidden on nearby pages and names the ones that look like
neither a running head nor a page number (#227). "Hidden Lines to Check" has one card for each page: the image of the page on the left,
on which the lines are outlined, and the lines directly beside it, each with the reason, its rule (name,
place on the page, pages, how many lines it matches, and, once there is one, the choice for it) and its own choices. A card repeats what it requires from
another card and never sends the reader there. They also come first in the list on the card of their rule (next section). Hidden lines stay on the page. Only
screen readers skip them. The outline spans the page's width, because only the height of a line is recorded.
A card with a list of lines shows no picture of the first page of the rule's range. A card without one (an older run) still does.

- **"Let screen readers read this line"** takes a line out of the rule. The rule still hides its other lines, so no rule has to be rejected
  for the sake of one line. The page says whether the line will be read as text or as a heading.
- **"Let screen readers skip this line"** confirms that a line is a running head or a page number, or hides a line that screen readers
  read now. They read the labels of chapters and parts ("Chapter 10", "PART II") without a choice, and these are shown here so that a
  wrong one can be hidden. When a rule hides only a part of a line, the button names "this part of the line".
- **"Clear choice"** takes the choice back.

Every other line stays hidden until a person decides. A name has to be entered in the "Reviewer" field first: the choice keeps it, with the
day. The next result carries the choices out, and a line with a choice is no longer listed under "Deferred". The status on the page says
what was chosen ("Screen readers read this line as a heading.", "Screen readers skip this line."), and `review.md` names who chose and
when. Reviewing again keeps the choice with the earlier name and date, and a PDF edited by hand brings it back with its page.

A hidden line that isn't named here can be chosen on the card of its rule (next section).

### All lines a rule matches

The comparison can miss a line: a title in a scan with exactly the running head's words, place and size looks like any other running
head. So the card of each rule that hides text lists every line it matches, in "All Lines This Rule Matches (110)" (#227), which is
closed at first. Its first sentence says what screen readers do with these lines, and changes with each choice: "Screen readers skip 102
of them. They read the other 8, because these look like labels of chapters or parts." The row "Hides" gives the same numbers while the
list is closed: "102 of the 110 lines that the rule matches. All 110 are listed below. The 9 lines to check come first."

- **Each line** stands beside the half of its page that holds it, outlined on the picture. A click on the picture opens the whole page.
- **One button** changes what screen readers do with the line. "Let screen readers read this line" takes it out of the rule, which still
  hides the others. The button then says "Let screen readers skip this line", which hides the line again. In "Hidden Lines to Check" a line
  without a choice has both buttons, because "Let screen readers skip this line" records there that a person looked at it.
- **The order:** the lines named under "Hidden Lines to Check" come first, each with its reason. Running heads repeat from page to page, so
  lines whose words, without the page number, don't repeat come next, because they are the most likely to belong to the text. Lines that
  are only a number come last. Ten lines are shown at a time.
- **No line needs a choice here.** The list never holds up "Ready to Ship?", adds nothing to "Deferred", and isn't counted as undecided.
- **A line named under "Hidden Lines to Check"** is one choice, and both places show it. An older run may have no list of every line. Its
  cards then list these lines alone, in "Lines to Check (9)".
- **A running head on a page the rule doesn't cover,** which the pipeline hid because it is the same head, stands on the card of that rule,
  with a line that says so.
- **A line that is not fully tagged** has no button. Screen readers read it only after a tag for it is added to the PDF by hand.
- **When the rule is rejected,** the card says that it hides no lines. The choices made before come back with "Approve".

The additional page numbers (next section) have a list of their own, and no line stands in both.

### Additional page numbers

A rule for page numbers often leaves out some pages, and a screen reader then reads those numbers aloud in the middle of a sentence.
The pipeline compares the numbers at the top and bottom of the pages with the page numbers that were already hidden in the PDF and with
the page labels stored in it (#227; how: "Additional page numbers" under [Work order](work-order.md)). The numbers that fit are shown on
the card of the rule that missed them.

- **What the card shows:** how many numbers, on which pages, what confirms them, and what stands at the other end of these pages. A number
  there is marked, because a page has only one page number. Below are the edges of three pages, the least certain ones. A click
  on one opens the whole page. "All 36 Additional Page Numbers" opens the full list, ten at a time.
- **"Approve"** hides these numbers together with the rule's own. The tick "Also hide the 36 additional page numbers" stands below it.
  Without the tick the rule is approved alone, and a screen reader still reads the additional numbers. The line below the tick says which
  of the two holds.
- **"Reject"** hides none of them. The rule's numbers then stand under "Page Numbers Still Read Aloud" (next section).
- **A list that has changed:** the choice covers exactly the numbers that were shown. When a later review finds other numbers, the tick
  is empty again and the card asks for a new comparison. Screen readers still read a number whose page has changed since, and `review.md` names it.

The choice is stored with the name and the day, and `review.md` names both. Without a review the numbers are hidden with the rule, and
`review.md` says that no person has approved them. A line that a person lets screen readers read is never among these numbers.

### Lines hidden by the automatic tagging

The automatic tagging hides some lines before the AI sees the PDF. Intake gives back those it can prove, and the rest stay hidden
([Intake](intake.md)). Two kinds need a person: a line near the edge of the page that doesn't look like a running head or a page number,
and a line whose words are hidden on other pages too. "Hidden Lines to Check" lists them under "Lines Hidden by the Automatic Tagging",
each with its page, its words and the reason. Lines that intake left hidden for any other reason are never offered.

- **"Restore this line"** has screen readers read the line, as a paragraph or as a heading of level 2 to 6 ("As").
- **"Keep it hidden"** records that a person looked at it. "Clear choice" takes either back.
- Nothing is chosen beforehand, and the review can be finished without a choice. The line then stays hidden.
- Two lines with the same words on the same page can't be told apart, so neither is offered.

Each choice keeps the name of the person who made it and the day (`by`, `on`), also when another person finishes the review or opens it again.
`review_decisions.json` and `review.json` keep the choices under `restore_hidden_lines`. "Finish review" and "Build a draft PDF" pass them to
`apply.py` in the work order.

### Page numbers still read aloud

Some books get no rule for page numbers from the AI, and sometimes a person rejects the rule. "Page Numbers Still Read Aloud (1 Group)"
then offers the numbers that a screen reader still reads (#227). Those that the PDF itself proves are hidden without a choice and stand under
["Applied Automatically"](#decisions-applied-automatically). The others are not hidden until a person decides, and the review can be finished
without a choice.

- **What a group shows:** how many numbers, on which pages, what confirms them, what stands at the other end of these pages, and the edges
  of three pages. "Show All 62 Pages" opens the full list. "Let screen readers read it" beside a page takes that number out
  of the group, and "Still read" then stands there. A page taken out before the group is decided is saved with the draft. When it was taken out in another window, it stays out in both.
- **"Let screen readers skip these 62 page numbers"** hides the group when the review is finished. **"Let screen readers read these 62 page
  numbers"** records that screen readers still read them. "Undo" takes either back ("Clear choice" when the group has a single number).
  The choice is for the numbers that the group showed. When the group has other numbers later, the choice is cleared, and the group is offered again.
- **A group that nothing confirms** has a colored edge and says so. Its numbers may belong to hymns, entries or plates, which a listener
  needs. The page asks a second time and names the pages before it hides them.
- **The numbers of a rule** appear here only while that rule is rejected, with the rule printed above them. A number that two rules hide appears only when
  both are rejected. Until then the card of the rejected rule says which numbers stay hidden, and which rule hides them. When a rule is approved again
  and hides a number that you had decided, that choice is cleared and the rule's card says so. When the book confirms only some of them, the
  others stand in a second group with the caution above. Approving the rule again removes the groups and their choices.
- **A line with the choice "Let screen readers read this line"** is not hidden with its group, whichever choice was made first. "Let screen
  readers skip it with the others" takes that choice back.

A number in a heading, a table or a list isn't offered. Compare the list in `review.md` under
"Possible Page Numbers Still Read as Text", which names every line that is only a number.

### Lines that look like headings

Some books have hundreds of headings that are tagged as ordinary text. "Lines That Look Like Headings" (#227) shows them in groups of
lines that look alike, so that one choice covers them all. The AI doesn't see the groups and decides nothing here.

When there is no group, the section is one line, "None found", with the button **Find similar headings**, which opens the search from a page (#227).
An empty "Languages" is one line in the same way, with **Add a word form**.

A group is offered when it has 10 lines or more in capitals, with a number in front or in italics, all within 2 points of the same size.
At least 80% of them stand alone on their line, they are spread over 8 pages or more, and fewer than 30% have more numbers in them. The number of a
label doesn't count for that ("CHAPTER 10"). Captions,
running heads, map labels, lines in a table and lines of the contents pages are left out (`lib/headgroups.py`).

- **The list** has every line, ten at a time: its picture on the left, its words, its page and a checkbox beside it. Unusual lines come
  first, each with what is unusual: another size, the top of a page, a first letter that text recognition may have damaged, a part or
  chapter label among other headings, a number written in another way than most of the others ("A." among "I.", "II."), a line already
  decided to be ordinary text (often a label in a graph), an author's name right under a chapter's title, the words of a chart or table (the
  months' first letters, figures of an axis beside it, other words on the same line). They are not selected. When more
  than a few are unusual, no line is selected (part labels, words of charts, or lines already decided to be text, count for this only when they are a
  tenth of the group or more, and authors' names never). A line that is a heading already says so. The list stands open
  above the button, so the lines are seen before they are chosen.
- **A heading in the same paragraph as its text** stands after the others, with the first words of the text that follows it, so that it is
  clear where the two are separated. It is never selected beforehand. When it is selected, the heading and the text are separated, and the words stay the same. Such headings that look like no
  offered group have groups of their own, "Headings in the same paragraph as their text". Some can't be separated safely, because the
  heading and its text are stored as one piece. Some stand in a list, a table, a note, a caption, a link, the contents list, the index or a
  bibliography entry, where no heading can stand. Those can't be selected, and each says why. A line whose sentence goes on in the text
  after it, or that is part of a copyright notice, is marked as unusual.
- **"Level"** starts with the level that leaves the fewest skipped levels around the lines, among those they have or that fit under the
  headings above them. Headings of the same look keep theirs, and a group of chapter labels starts at level 2. The check for skipped levels and for a
  second title of the book runs on the result. What it finds stands beside the button at once, in a first review too.
- A selection and a level set before the button is pressed stay in this browser until "Finish review", also when the page is left. They count
  for nothing until the button is pressed.
- **"Make these 437 lines headings (level 3)"** makes the choice. The number and the level follow the selection and the list. A line selected or
  deselected later changes the choice at once, and "Undo this choice for these 437 lines" takes all of it back.
- **"Leave these lines as text"** records that none of them is a heading ("Leave these lines as they are" when some of them are headings already).
  See [Leaving an item as it is](#leaving-an-item-as-it-is).
- **"Find Similar Headings"** starts from one line. Enter a page, and each possible heading on it has the button **"Find lines that look like
  this one"**. It finds the lines that look alike in the whole book, also when they are too few or too close together to be offered.
  A line that is printed like the text can start a group too when it opens with a label and its number ("Lesson 10"). The group then has the
  lines with the same label, and the level that others of the series already have.
- **"Remove this group"** takes away a group that was started this way, with its selection and its choice, so a start from the wrong line
  leaves nothing behind. The group stays away when the page is opened again in this browser. Its lines can be found again. The groups that
  the page offers by itself don't have this button: "Leave these lines as text" settles those.

Nothing changes without a choice. A choice is recorded with the day and the name of the person who pressed the button, also when someone else
finishes the review. Whoever selects or deselects a line later is recorded for that line, and whoever changes the level for all of them. The page shows no
names: they stand in the record and in `review.md`. Reviewing again keeps the choice with its names and days. Each line is recognized by its
words, its height on the page and how often its words stand there. When one of these is different, the choice is listed and not carried out. After a PDF was edited by hand the choice is not
carried over, because the edit may have changed the tags. The same groups are offered again.

A run that finished before this part existed has its lines read when the page is opened. That takes a minute or more for a long book. The rest
of the page can be used in the meantime, and the lines are kept for the next review.

### Chapter labels and their titles

A chapter label such as "CHAPTER 3" often stands on a line of its own above its title. The pipeline joins the two, so screen readers read one heading:
"CHAPTER 3 The Harbor". "Chapter Labels and Their Titles" lists these pairs. No choice is needed, so the list is folded, its count in the side list is only
the number of pairs, and "Finish review" doesn't ask about it.

- "All Labels and Titles (11)" opens the list, ten pairs at a time. Each row has the page and says how the pair is read now.
- **"Keep separate"** leaves the label as a paragraph of its own above the heading, from "Finish review" on. It needs your name.
- **"Clear choice"** takes the choice back, also in a later session.
- **"Join again"** stands beside a pair that was kept separate in the review an edited PDF came from.
- **When the title has changed** since a label was kept separate, that choice no longer applies. The row shows the title as it is now, and names the earlier one.
- The "Finish review" dialog says how many labels will be kept separate or joined again.

A label that was hidden by mistake and is read again is joined later than the others, when the result is built. It is listed when the review is opened again.
[Work order](work-order.md#chapter-labels-joined-automatically) says which labels are joined.

### Headings made ordinary text

The pipeline makes two kinds of headings ordinary text without a decision: a part of the book's title that could not be joined to it, and a running head
that a rule could not hide. "Headings Made Ordinary Text" lists them, so that a real heading among them is noticed. A book without such a line doesn't
have the section. The list is open, but nothing in it has to be decided, and "Finish review" doesn't ask about it.

- Each row has the page, the line, the reason, and the level it had.
- **"Make it a heading again"** gives the line the level chosen in "Level", which starts with the one it had. After that, another level in the list changes the
  choice at once. The choice is recorded like any [added](#adding-a-decision) "Heading or tag change" (`retype`), and the row is its only card.
- **"Clear choice"** takes it back, also in a later session.
- When a finished run is reviewed again, a warning about the heading levels, such as a second level 1, stands beside the choice. A first review has only the
  approximate check of the ["Finish review" dialog](#gaps).
- When the decision behind it is rejected (the join of the title's parts, or the rule), the row says that the line stays a heading.
- A line that the AI gave a level of its own is changed on that decision's card. The row says so.

### Text read late

Some text is read long after the page it is printed on: a publisher's name from the title page after the first chapter, for example. No rule moves
it, so "Text Read Late" (#227) asks where it belongs. The section is there only when the book has such text.

- Each card has the page with the text outlined, its first and last words, and the page after which it is read now.
- The choices are the places between two whole paragraphs of that page: "After the heading “…”", "Before the paragraph “…”". The place where the
  text is printed says so, and is selected beforehand when it is known.
- **"Read the text there"** makes the choice. The text moves whole at "Finish review", and the page looks the same.
- **"Leave it where it is"** records that it stays ([Leaving an item as it is](#leaving-an-item-as-it-is)). "Clear choice" takes either choice back.
- A text with no such place on its page says so, and can only be left.
- A choice counts for what was shown. When the text or its places have changed since, it is taken out, and the card asks again.

[Work order](work-order.md#text-that-a-person-moves) has the rules for what is listed and where a text can go.

### Tables and lists converted to text

A textbook can set its dialogues in hundreds of small tables. The AI then decides for each one that it isn't a real table, and its words
become ordinary paragraphs. "Tables and Lists – Converted to Text" (#227) shows these decisions in groups, so that they can be checked ten at a
time and approved together. In the list at the side it is "Converted to Text", under "Tables and Lists".

A group is made from 5 decisions on: tables with the same number of columns, and all lists as one group. These decisions stand in this
section only: a row is the card of its decision. With fewer than 5, each decision has a card under "All Decisions", in "Lists and Tables"
(`lib/flatgroups.py`).

- **Each row** has the number of the table or list in the book, the same as in the record, so the rows of a group are not numbered 1, 2, 3. It has the page, the number of rows or entries, a picture of the place on the page, and the words beside it in the order in which
  a screen reader will read them. The numbers in the picture are those of the words. All parts are listed, in two columns when there are more
  than 12.
- **What may be a real table or list comes first**, with the reason, and isn't selected: a first column whose entries begin with the same word
  ("Lesson 1", "Lesson 2"), a first row that looks like column names, a column of numbers or of very short entries, a list whose entries are
  numbered one after the other. In the books measured, this found 59 of the 70 tables that the AI kept, and marked 7 of the 1,016 that it
  converted to text. A row without the mark can still be a real table.
- **"Approve these 10 tables as converted to text"** approves the selected rows that were on the screen in full and that have no choice yet. A
  row counts when every part of it, its words and its picture, was in view for about half a second, also when that took several steps. What the
  header, a dialog or the edge of a zoomed page covered doesn't count. The line beside the button says how many of the ten were left out, and "Go
  to the first of them" leads to the place that is missing. Rows looked at on other pages of the list count too, so several pages can be checked
  before the button is pressed once.
- **"Load again"** appears when the words or the picture of a row could not be loaded. The button leaves such a row out.
- **"Keep as a table"** (or "Keep as a list") rejects the AI's decision for one row. "Clear choice" opens a row again, and "Undo the approval
  of these 10 tables" takes back the last press.
- **The note** beside the buttons (below them once the row is decided) is optional and is saved with the decision, as on a card. Above the picture, the row gives the AI's reason
  and what an earlier review said, when there is any.
- **The views** at the top ("Not Reviewed", "Approved", "Rejected", …) show the rows with that choice. A row stays where it is when its choice
  changes, until the view is chosen again. A message about a decision, or a link to it, opens the page of the list that holds its row.

Deselecting a row is no choice. Such a row stays "Not Reviewed" until it is approved or kept. When words are read in the wrong order, neither
choice corrects them: see [fixing the reading order by hand](review-reading-order.md#fixing-the-reading-order-by-hand). The selection and the presses
that can be undone stay in this browser until "Finish review", and a second window of the same browser shows them too. "Undo" leaves a row that was approved on its own as it is, in any window. After the page is
loaded again, a row has to be on the screen once more before the button covers it. When the words of a row can't be shown separately, the row has no checkbox.
The whole page stands there instead, with both choices beside it: "Approve as converted to text" and "Keep as a table".

### What the page leaves to the report

The page shows what a decision requires (#227). What nobody can decide there stands only in the report, on the "To-Do" and "Deferred"
pages and in `review.md`, with every page and its reason: what the audit noticed about the whole PDF (likely printed tables with no
table tag, long lists the AI was shown only in part, headings that look like running heads, tables that look alike but got different
headers), printed tables that can't be built on the page, pages that look like plain text but stay pictures, and words that no
language tag can cover. Where such a finding belongs to a decision, it stands on that decision's card as well: a table treated
differently from others that look like it says so, and names the pages of the others.

What is kept as a record has "Record" in its title and starts closed: "Record: Notes from Session N", "Record: Previous Verdicts" and
"Record: Earlier Review". Nothing has to be decided there.

### Notes on a card

"To Check" on a card says what the audit noticed there (#227): a page scan that holds several photographs under one description,
a page that looks like plain text, a caption that stands after several figures, a table that may carry on the one before it, or
a heading that repeats the line printed at the top of nearby pages.

### OCR words with no reading

On a scanned PDF, the AI is asked to read the words that the OCR may have misread. When no usable reading comes back and the language step then
drops the word as OCR damage, the fold "OCR Words with No Reading" lists it (#227): every word form, with its places, its
pages and the words around it. It also says whether no different reading was given (the OCR may be right, or the print may be
unreadable) or a reading was given but not used. "Tag this word form" opens "Add a word form" with that word filled in. The fold doesn't
change "Ready to Ship?"; the same words are in `review.md`.

### Words described as Pidgin

"Described as Pidgin but Left Untagged" (#227) lists the word forms that the AI's explanation calls Pidgin but that it left
as English ([which words](languages.md#words-described-as-pidgin-but-left-untagged)). It stands right after "Hawaiʻi Creole
English (Pidgin)", or where that fold would stand, is closed at first and shows 25 word forms a page, the clear ones first.

- **A row works like every other row** in "Languages": the AI's explanation, a line of context, "Places (N)", "Approve",
  "Leave untagged", "Change Language" and "Clear choice". Its line reads "The AI left it untagged but describes it as Pidgin.
  Suggested tag: **Hawaiʻi Creole English (Pidgin)**", and a less clear one adds why.
- **"Approve"** writes the suggested tag at every ticked place. All places start ticked, since the AI's explanation is about
  the word form as a whole; the places a reviewer unticks stay English ("Approved at 26 of 27 places: Hawaiʻi Creole English
  (Pidgin) · hwc").
- **"Approve forms the AI names as Pidgin (N)"** approves the undecided clear ones, on every page of the fold, with "Undo
  (N)" beside it. The less clear ones need a choice each. "Approve all on this page" does not appear in this fold.
- **It is optional:** a book can be finished and shipped with rows here undecided. The count beside the button ("31 of 70
  reviewed") covers this fold only. Its rows are not in the section's count, in "Finish review"'s count of what is left, or in
  "Ready to Ship?". A row nobody decided leaves no trace in the PDF or the report.
- The name of the person who approved a word form is kept with it. A later reviewer who adds a note does not replace it.

### Group approval

Each language fold has up to four buttons (#124, #132, #227). The optional Pidgin fold has one of its own instead
([above](#words-described-as-pidgin)). A language code that its own explanations contradict has a box of its own
above the folds (#227: [Language codes in question](languages.md#language-codes-in-question)), and the folds' buttons leave its
word forms out. So does a publisher's tag that is wrong on five or more English word forms: "Check the French Tag on 127 English Word Forms" lists
every one that the AI found to be English with high confidence, with "Remove the French tag (N)" and "Keep the French tag (N)". Nothing changes until a person
chooses. Each of these word forms can also be decided on its own row, and one of medium confidence only there. The record counts the group under `language_review.publisher_tag`.

- **"Undo (N)"** (one per button, kept across a reload) appears right after each group
  approval once it is used, independent of the others, its screen-reader name saying what it undoes ("Undo Approve all
  on this page, 22 word forms").
  - It returns to "Not reviewed" exactly the rows that button's last use approved and that
    still hold that approval: a row changed by hand since keeps the person's choice, rows decided before the button was
    used were never part of it, and the two fold-wide buttons' rows count on every page.
  - Each button's last approval
    (which button, which rows) is saved with the review session like any choice (`bulk_undo` in the session's draft), so a
    reload, a reopened page or a restarted review page keeps every "Undo (N)" with its count; it lasts until that button is
    used again or its Undo is used, and "Finish review" ends it. A draft from before has no record and loads with no Undo.
  - The status line says "22 word forms returned to Not reviewed." and focus goes back to the button. A row whose places you tick or untick by hand after a group approval is yours: Undo keeps it.
- **The "i"** (centred with the last button and the count, its target overlapping only the gaps), a gray circle drawn at 18 px whose click and tap area stays 24 × 24 px
  (WCAG 2.5.8), after the bar's last button, named "About these buttons", opens the "Details" pop-up: one line for each
  button the bar shows, and one for "Undo".
  - It opens when the pointer rests on the "i"
    and stays while the pointer is on the "i" or the pop-up, closing 150 ms after it leaves both (300 ms before); opened by a click, a tap,
    Enter or Space it stays until closed.
  - Its "×" ("Close") or Escape closes it without moving the pointer, and focus goes
    back to the "i". It sits under the "i" (above it when there is no room below), moved sideways to stay whole on the
    screen, also at 375 px; it may cover rows while open.
  - The circle is in the page's gray (6.4:1 light, 6.6:1 dark); the
    pop-up has the panel's background and text (WCAG 1.4.13).
- **"Approve all on this page and show the next"** does the same, saves, and opens the next page with word forms to decide, in this language or the next one. It is there only while
  such a page exists. While a word form on the page still needs a choice of its own, the page stays, the focus goes to the first of them, and a screen reader hears how many there are.
- **"Approve all on this page (N)"** approves the rows on the page shown that the AI tagged with high confidence, never
  words in Han characters alone, and nothing on other pages (it was "Approve All Shown" before pages; a decision keeps
  the stored value `all_shown`, so older drafts still read "(in a group approval)").
  - What each button covers is in the
    bar's "Details" pop-up (below; before, a line under the bar on languages with more than one page). A button
    for a whole language waits for #162 (Language step: decide dictionaries' languages by their entries, and leave catalogs'
    scientific names untagged).
- **"Approve forms with matching readings (N)"** approves every undecided row of the fold, shown or not, that is
  written in Han characters alone and whose reading printed beside the characters names the row's language: kana
  or a Hepburn word (Japanese), real pinyin syllables (Chinese), hangul or a Korean romanization (Korean), or kana in
  the same phrase as the characters (大福もち).
  - The tag must
    be high or medium confidence; a row with no reading, readings of two languages, or a reading of another language is
    never included.
  - A reading in a bibliography is not counted (there it often belongs to the next entry); one in a
    glossary or index is, since the AI's language must match it too. Only rows the AI decided are included: the reading
    stands as a second check on the AI's language.
- **"Approve forms decided by their printed reading (N)"** (#132) approves every undecided row of the fold, shown or not,
  that the reading rule decided (#123): Han characters alone with the same reading printed beside every place, and
  no AI answer behind them. Its name says what stands behind it: only the printed reading. A rule decision can be wrong
  (a Korean name whose romanization looks like pinyin was decided Chinese on a test book), and it stays one click
  away here, so a reviewer who doubts a row decides it on its own first.

Each row approved this way says "Approved: Japanese · ja (in a group approval: matching reading)", "(in a group
approval: printed reading)", "(in a group approval: the AI's explanation)" (the Pidgin fold) or "(in a group approval)".

The server counts a group approval only when the row qualifies for that button, so a draft saved under
other rules, or an edited page, can't approve a row the rules leave out: such a row stays to decide. An earlier "Matching Readings" approval of a row
the reading rule decided no longer counts (it reads "Not reviewed" on "Review again"), and a button the server doesn't
know approves nothing.

The work order
records each one on its form (`group_approval`: the button, the language and the evidence), the review record counts
them by button (`language_review.bulk_by`), and review.md lists them under "Language Tags". The group buttons are turned
off with one line in `review/page.html`: `const LANG_BULK = false;`.

## Checks as you go

Every save also runs the check: the same rules `decide.py` uses on the AI's reply (`lib/workorder_check.py`), on the order your choices make so far. Anything it would drop is shown on the card it belongs to.

- **Under the field.** A message says what is wrong and what to do, for example "Choose a language from the list, or choose Other and type a language tag such as en-US or haw."
- **For screen readers,** the field is marked invalid and the message is tied to it, so it is read when the field has focus. When the card's value is not shown (the choice is **Approve**), the message is tied to the card's choices instead. For a section move, only the page box that is wrong is marked.
- **Not while you type.** A new message waits until you leave the card, or stop typing for about a second, so a half-typed page number is not flagged. Leaving the card (Tab, or a click elsewhere) saves your change at once, so its message shows almost immediately. A problem you fix clears at once.
- **A table reading that doesn't fit the table.** The check tries the table's header rows and columns, with any title, note, group and repeated header rows the AI read, on the table's real cells. When they don't fit, the card says why and names the row as counted on the page, from 1: "Row 1 is read as a title, note or group row but holds more than one thing".
  - Finish review waits until the choice is changed or rejected. A PDF audited before the page kept each table's cells is not tested here; the report lists a table that is refused later.
- **Choices that clash** are a conflict: each card involved shows the message, with links to the others. Examples: two section moves whose pages overlap, a table that is both given headers and flattened, an addition the AI already decided.
- **Choices you didn't make.** The check can flag one of the AI's choices that you never touched (it judges section moves against the full reading order), or a choice carried over from a previous session that is no longer accepted. Its message adds "reject it to continue, or change it". **Reject** is on the card.
- **Alt text on a page scan kept as a picture.** For a figure intake kept because its scan holds more than text, the AI's alt text may not copy the page's own printed text (half of the alt text or more, or one run of 80 characters or more, a run being one unbroken piece of the page's text), or hold Chinese, Japanese or Korean characters the page's text lacks.
  - A shorter quote, such as the caption, is no problem for the check. The card shows it under "To check": "This alt text quotes words printed on the page (marked above), such as a caption, a name or a title: 62 characters, spaces not counted. A screen reader may read them twice. Check that the alt text describes the picture and does not copy lines of the page." The note stands first in that list. It never stops **Finish review**. Selecting **Approve** on the card settles it: the report then says "approved by" and your name, and no longer lists it for a person to check. Without a choice on the card, it stays listed.
  - **The copied words are marked** in "AI's Choice", with a dashed outline and a background. A screen reader says "printed on the page" where a marked part begins and "end of printed words" where it ends.
  - A refused text's message opens with what was found: "More than half of this alt text (69%) repeats words printed on the page (marked above), so it is not written into the PDF" ("About half" up to 51%), "This alt text repeats a passage of 96 characters printed on the page…", or "This alt text holds Chinese, Japanese or Korean characters that the page's OCR text lacks. The AI must not write the book's text…". Then it says what to do, with no further line after it.
  - **Finish review** waits until you choose one of these:
    - **Change**, and take out the marked words. The box starts with the AI's text, and the copied passages stand above it, each with a button, **Remove from the text**, which also takes away the quotation marks or brackets around the passage. Read what is left: a passage taken out of the middle of a sentence can leave half a sentence. Alt text you write or change yourself is always written: the rule limits the AI, not a person. When it still copies half of its length or more, or one run of 80 characters or more, the card says so ("This text still repeats words printed on the page (92%)…"). That never stops **Finish review**. The report notes it as "the AI's text, changed by" and your name, or "written by" and your name when half or more of the AI's words are gone.
    - **Keep this text as my choice**, the button under the message, when the description needs its quoted words. It counts as **Change** with the AI's own words. The card then says "Kept as a Person's Choice: the AI's text." The report says "the AI's text, kept by" and your name, never that you wrote the words. The name is stored when you press the button: a note, or another person who finishes the review, doesn't change it. If you typed a text of your own, the page asks before it replaces it. **Clear choice** takes the choice back, and editing the words makes it an ordinary change.
    - **Reject**, when the image is only printed text.
  - **When a text can't be kept as it is.** The button is left out when more than 80% of the text is copied, or when it holds Chinese, Japanese or Korean characters the page's text lacks. The message says why. The button works on one card at a time and needs your name as the reviewer: without one, the page asks for it and changes nothing.
- **Choices left out.** A choice the check doesn't accept but that no card holds (for example a page number in one of the AI's deferrals) is listed as left out. It is not applied, as before, and it never stops **Finish review**.

**The line beside Finish review** counts what the cards show and the gaps, for example "2 choices need fixing · 1 conflict · 1 gap open". When nothing needs fixing it shows nothing, and
**Show details** is hidden. When every gap that was open in this session is settled, it says "No gaps open", and **Show details** stays, for the list of what was settled. Screen readers announce it only when its words change. It comes with the page, already counted for your saved choices, so the page opens complete ([Page changes](app-run-page.md#page-changes-in-one-step)).

**Show details** beside it opens "What the Check Finds". It lists everything, each with a link to its card (or the **Add** form, for a gap). The window is as high as its list, up to most of the screen; above that the list scrolls, while the title and **Close** stay in view.

- **One row for each drawing** under "Symbols Without Spoken Text", with its count of places and pages ("Drawing 1, no spoken text at 40 places on 12 pages, PDF 5 to 98"). Selecting the row opens the drawing and its printed lines there, with the field for its text: one text for all of its places. The field is there only while the row is open. The same card stands under "Symbols Inside Words".
- **One card for each kind of gap**, with its rule said once ("A book should have a single H1 heading for its title.") and a count, such as "0/7". Every place has a row with its page and what was found: "PDF 1 · 319 characters".
- **A skipped heading level is one place with two headings**, the one before and the one after, in one frame. Each heading has its own link.
- **Up to seven places all show.** Of a longer list the first six show, and **Show 21 more** brings the others. When some of those are settled, the button says how many are still open. **Show less** closes the list again.
- **A settled place stays where it was, in green**, with a check mark and what became of it: "No longer an H1", "The only H1 now", "Rejected" or "Fixed". It no longer counts as open and never holds up **Finish review**. When all places of a card are settled, the card's edge and count are green too. The list goes back to when the review was opened in this browser and is kept when the page is loaded again. **Finish review** ends it. The settled places aren't part of the review's record, which holds the choices themselves.
- **A link closes the window and goes to the card**, also when the card stands on another page of a list or in a closed fold. For a heading that no choice decides yet, it opens the **Add** form with that heading chosen and its page beside it. For one of several H1 headings, the form opens with H2 chosen as the new level.

**Finish review refuses** while any choice needs fixing or conflicts: the dialog's button is off. If a choice changed after the dialog opened, Finish says so and leaves the page as it was. Fix the value, or reject the choice.

## Adding a decision

The cards cover only what the AI decided. **Add a decision** (at the top) is for what it left out. Pick a kind, find the target by text or page, and give a value and an optional note. The addition appears as a card under **Added by You**, where you can change its value or **Remove** it.

In a run made from a PDF edited by hand ([Editing the PDF by hand](hand-edits.md)), the **Edited by Hand** section opens with a summary of the edit, and has a card for each figure it touched. Its **Add alt text** button opens this form.

| Kind | What you can add it for | Value |
|---|---|---|
| Heading or tag change (`retype`) | an element the audit listed (headings, heading candidates, other elements) that the AI did not retype | a level from the list |
| Alt text (`alt`) | a figure with no alt text from the AI, including figures whose images were not sent | text |
| Spoken text (glyph in text) (`actual_text`) | a tiny inline glyph image inside running text (`glyph_in_text`, #125) that has no spoken text yet | the exact printed character(s) |
| Mark as decoration (`decoration`) | a tiny inline image flagged `glyph_in_text` (#125) that is truly a decorative ornament with no meaning; the scan of a whole page whose text may not be usable (#227) | short label (for example `ornament` or `page scan`) |
| Alt text, whole page (`page_figures`) | a whole-page figure with no alt text from the AI | text |
| Table rows and headers (`tables`) | a table the AI neither gave headers nor flattened | title, header and note rows and header columns, 0–3; group and repeated header rows, row numbers |
| Style mapping (`rolemap`) | a text style (mapped to a heading, P, Span and the like) the AI did not map | a level from the list |
| Document (`document`) | the title or language, when the AI did not set it | text, or a language tag |
| OCR words (`ocr_words`) | a word form the audit flagged that the AI gave no reading, including words whose sheet was not sent; the most frequent first, each with how often it stands in the book | the word as printed |
| Section move (`move_section`) | a section read out of its printed place that none of the AI's decisions takes care of and none of its moves covers, while the work order holds fewer than 3 moves | the pages to move and the page to read them before, with a preview |

For example, after changing a half-title (PDF 2) from H1 to P on its card, add a Heading or tag change for the title page (PDF 4) as H1.

- **A target the AI already decided is not in the list:** change it on its card.
- **A figure the AI marked as decoration needs that decision rejected first,** before alt text can be added; the form says so.
- **A page scan the AI marked as decoration on a page whose text may not be usable** (printed sideways or upside down, or read in pieces) is not hidden on the AI's decision alone (#227; see [Work order](work-order.md#page-scans-whose-text-may-not-be-usable)). Its card says why, and "Finish review" asks for it to be settled first: reject the card, then describe the figure or mark it as decoration here. An alt text the AI wrote for such a page carries a note to check that it doesn't copy lines of the page. A review prepared before these notes existed gets all of this when its page opens; the choices already saved are kept.
- **Additions go through the same checks as the AI's decisions,** except for the two rules about images the AI never saw. Those exist so the AI cannot describe a figure it did not see; you see the page. An addition is written in the AI's shape, with `why` "added by <name> in review", and appears in the record as `added`.
- **Only targets the audit listed can be chosen.** Artifact text rules (a pattern over a page range) and the remaining keys (`sections`, `toc` and the like) cannot be added on the page; edit `workorder.json` by hand (see [Without the page](review-again.md#without-the-page)).

## Gaps

In the Finish dialog and at **Finish**, the work order as it would be applied is checked for things that are still missing. Gaps don't block the review: you can add what is missing, or finish and give a reason.

- **H1:** no element would be an H1, or more than one would. The count combines style mappings and single-element retypes. It is approximate, because the audit lists element counts per style; `review.md` has the exact count after the run.
- **Tiny glyph images without spoken text (`glyphs_without_text`, #125):** inline glyph images inside running text that have neither spoken text (`/ActualText`), alt text, nor a reviewer decoration override. Its **Add** link opens the Spoken text (glyph in text) form.
- **Figures without alt text** that are not marked as decoration. A figure past the first request's 100 images gets its alt text from a figure request (see [Files](files.md)). What is left are figures whose figure request did not finish, or every figure past 100 with `FIGURE_PASSES=off` (in an earlier test book that was 443 of 543 figures). The alt texts the figure requests wrote are decisions on the page like any other.
  - The line names the pages, not the objects ("90 figures with no alt text and not marked as decoration, on PDF 26, 27, 34, …"); the object numbers stay in the review record and the logs.
- **Whole-page figures without alt text.**
- **No document title** once the order is applied: neither the order nor the PDF has one (WCAG 2.4.2). Its **Add** link opens the Document form.
- **The PDF keeps its own title:** the AI set none, or its title was rejected. The gap quotes the kept title, to compare with the title page. Its **Add** link opens the Document form, already filled with that title; after a rejection it links to the title's card instead. Setting the title, changed or not, closes the gap and the report's "Title and language set" check.
- **Alt text a reader can't use:** a placeholder ("image", "figure 3", "picture"), a file name ("IMG_2041.jpg"), or the caption beside the figure repeated word for word. "What the Check Finds" says: An alt text should say what the figure shows, not "image", a file name or the caption again. Fixing it with "Change" or choosing "Reject" closes the gap; "Approve" leaves it open. A rejected figure still requires a new alt text, unless it is only decoration. The row of an approved alt text says that it is still open: "Approved — still needs change". A long alt text is not a gap: its card says "To Check" when it has more than 300 characters, and the number of characters stands under the box while it is being changed.
- **Heading levels that skip** (an H2 followed by an H4), in page order, with the order's retypes and style mappings applied. The order within a page is approximate.
- **Header columns that don't fit:** a table with as many header columns as a row has cells, or more, from the audit's first rows and column count. This guess is for a PDF whose table cells were not kept; otherwise the table card shows the exact problem (above).

The line beside **Finish review** counts the open gaps ("1 gap open"). The Finish dialog lists each gap with an **Add** link that closes the dialog and opens the form at the right kind.

At **Finish**, each open gap needs a reason. The reasons are recorded and listed in `review.md`. An explained gap counts as handled, so the review's row stays OK. A hand edit recorded without `--note` gives no reason, so its gaps make the row a CHECK.

## For developers

### Files kept at the review stop

When the run stops, it keeps:
- `workorder.ai.json`: the AI's work order
- `review_items.json`: the decisions listed for the review page
- `timing.json`: the time of each step so far. The second call adds its own, so the record has the whole run's.
- `timing_peak.json`: each step's peak memory in bytes, written by the step itself at exit (`lib/peak.py`, #167), kept and added to the same way. report.py puts it in record.json as `timing_peak_gb`, beside `timing_seconds`, and removes the file.
- `review_stop.json`: what the app's **Apply** needs to run the same second call. That is the original's path, the name and the settings it was run with (`OCR_LANG`, `INTAKE_REUSE`, `INTAKE` and `OUT`). It also keeps what "Ask the AI again" runs with: the models and the dictionary settings. When a model named on such a request finishes something, it replaces the run's first one here. The report removes the file. When its settings can't be read, **Apply** and "Ask the AI again" both refuse and change nothing.
- `trial_lang.json`: the compact language-tag reachability result from the unified trial pass (`lib/langtrial.py`, #187) written by `dry_run()` during `--prepare` so the first review grays out places a tag cannot reach (including pixel-diff refusals and fixed kana/Hangul runs). Removed by `report.py` once a real result is built.

The app's Apply runs the second call in the run's own folder (`RUN_DIR`). It finds the original from `review_stop.json`, or, if that file has moved, by its sha256 in the folder of original PDFs or of uploads.

The **Show** views (#58) are worked out in the page from the choices alone, in one block (`inView`, `viewCounts`) that `tests/test_review_views.py` runs through node. Needs Fixing follows the marks each save's check returns. A reopened session's page data carries `session.start`, each preloaded choice in the page's format (`sessions.preloaded`). A card is listed under Set in a Previous Session while its status, value and note equal it, the same test Finish uses to keep a choice's earlier session. The chosen view is kept in the browser's `review:view`.

Saving uses `POST /keep`, under the server's write lock. One review at a time is enforced by `reviews/.lock`, held from the moment the page opens until the re-apply ends ([The review lock](review-again.md#the-review-lock)).

### Where the review is recorded

- **`review.json`**, folded into `record.json` as `review.workorder`, holds:
  - the reviewer, the date, and `method` (`page` or `hand-edit`)
  - every change: `where`, `id`, `changed` / `removed` / `added`, the AI's value and the reviewer's
  - edits not accepted by the check
  - counts: approved, changed, rejected, seen, accepted without review, added. `applied_automatically` counts the decisions that the PDF itself proves, and `approved_in_group`, `changed_in_group` and `added_in_group` how many of those three counts were made with the button of a suggested group ("40 approved (13 of them in a group)"). A word form's choice is in none of them, like every choice under "Languages"
  - gaps left open with the reviewer's reason (`gaps`)
  - the reviewer's notes (an addition's note is keyed `add:<kind>:<target>`)
  - earlier reviews under `history`

  A decision marked **Change** but left at the AI's value counts as approved.
- **`record.json`** also keeps:
  - the AI's version as `workorder_ai`. `workorder` is what was applied, and carries `reviewed_by`.
  - `review.session`: the session this result comes from
  - `review.sessions`: one line per session (who, when, from where, status, counts, how many choices were carried and from where, how many changed in the session)
  - `review.decisions`: one line per decision (its review status, the session that set it, `inferred`, its note), which `review.html` shows. Reading-order check notes are recorded here too.
- **`reviews/sessions/NNN.json`** holds each session in full: every choice with the AI value it was judged against and the session that set it, additions, what changed since the session's start, the review as `review.json` had it, and the OCR verdict at Finish. `NNN.workorder.json` is the order it applied.
- **`reviews/basis.json`** holds the run id (the page's browser-draft key), the input PDF's path and sha256, the digest's fingerprint and the AI order's sha256. It is written at the first stop for review. When "Ask the AI again" changed the AI's order after that, finishing the first review records the sha256 of the order that was reviewed. A run finished before this was so gets it when it is reviewed again, if `record.json` keeps the same order (`workorder_ai`).
- **Session names and notes** are recorded in `reviews/sessions/NNN.json` (`name`, `notes`, only when set) and `record.json` `review.sessions`. They are not in `review.json` or the work order. They are kept in `review_decisions.json` by the automatic save.

Reading-order check IDs are `reading_order:away:<section>`, `reading_order:jump:<page>`, `reading_order:across` (all pages read across their columns), `reading_order:figures` (approved or rejected, not marked seen) and `reading_order:late`.

### For a front end later

The logic is in `pipeline/review/core.py` and the modules beside it that it gathers (see [review/](files.md#review)), apart from the web layer (`server.py`, `page.html`). A front end can call `core.py` and replace those two files. The contract is two JSON formats:

- **Items** (`review_items.json`, from `core.build_items`): `{id, key, kind, label, page, page_label, pages, before, ai, edit, options, context, priority, images, loc, field}`.
  - `id` is stable for a given AI work order (`retype:1154 0`, `rolemap:H4`, `alt:4081 0`, `document.title`, `artifacts.text_rules:0`, `deferrals:2`, `key:sections`).
  - `edit` is `level`, `text`, `lang`, `table` or null (approve or reject only). A `table` card's value has six fields (`core.table_value`): `header_rows`, `header_cols`, `title_rows`, `note_rows` and the row lists `group_rows`, `repeat_rows`. A list is the work order's (rows from 0); a string is what the reviewer typed, counted from 1, and `core._rows` turns it into the work order's rows, keeping anything that is not a whole number for the check to refuse (#82).
- **Decisions** (`review_decisions.json`, taken by `core.apply_decisions`): `{id: {status: approved | changed | rejected | seen, value?, note?}}`. `value` has the item's `ai` shape. An alt text approved together with PDF 1 also has `cover: true` and `cover_mark`, the `mark` of the page's choice (`/no-text`) that was made with it. The two are a pair only while the page still has that mark. Both keys are for the page alone, and a new session starts without them.
- **Addable targets** (`review_items.json` → `addable`, from `core.addable`): `{kind: [{id, kind, target, label, page, page_label, before, default, edit, options, context, images}]}`. `id` is `add:<kind>:<target>`, for example `add:retype:1155 0`.
- **Additions** (`review_decisions.json` → `additions`, taken by `core.add_entries`): `[{kind, target, value, note?}]`. `value` has the target's `default` shape. `add_entries` returns what it refused, `[{id, why}]`.
- **Problems** (`core.problems(R, ai_wo, items, decisions, additions, adds, reviewer, set_in)`, returned by `/keep`, `/save` and a refused `/finish` as `problems`): `{fields: [{card, why, fix, origin, parts?}], conflicts: [{cards, why, fix, origin}], unplaced: [{where, why, fix}]}`.
  - `why` is the check's reason as recorded, and `fix` what to do in plain words (`core.FIX`). A table reading that doesn't fit its table (#82) comes with a `code` and `row` (from 0) in the dropped entry: `core.fix(why, pages, code, row)` then takes its text from `core.TABLE_FIX` (one for each of `tablegrid.CODES`, with the row counted from 1). `core.check` hands the check each table's cells from `fulltext.json`'s `table_layout`; without it (a PDF pinned before #82) the reading is checked as before.
  - `origin` is `review`, `earlier` or `ai`.
  - `parts` names a move's wrong page boxes (`a`, `b`, `before_page`).
  - `/finish` answers `needs: "invalid"` while `fields` or `conflicts` is non-empty; `unplaced` never blocks it.
  - `core.problems` also returns the gaps, so the check runs once per save.
- **Gaps** (`core.gaps` on the checked order, or `core.preview` for the check and the gaps together): `[{id: h1 | figures_without_alt | page_figures_without_alt | no_title | title_kept | weak_alt | heading_skips | header_cols_refused, what, title, rule, links, add?: {kind, target?}}]`. `what` is a sentence that names the first few places. `links` has every place: `{key, say, text, card?, page?, add?}`, where `key` stays the same from one check to the next, `say` is the row's words, and `text` is the place's words in `what` (empty when it has none). A skipped level has two links with one `key`, each with its `level`, and the second with `mid`, the words between them. The page keeps the places it has seen under the browser draft's key plus `:gaps`. `problems` has `h1`, the key of the heading that is the only H1. The check's answer also has `heads`, `{card: [{say, links}]}`: what the levels around a heading set by a rule become with the choices so far (`lib/headlist.py`). `core.finish` takes the reasons as `gaps_ack: {id: reason}`.
- `review_decisions.json` also holds `saved_at` (the browser's time of the last change, used to pick the newer copy), and `session_name` and `session_notes` when set (`core.session_fields` cleans them and checks the limits).
- `POST /keep` takes the same body as `/save` and only writes `review_decisions.json`; the page sends it when the name or notes lose focus. The server writes one request at a time, and refuses `/keep` and `/save` once Finish has started.
- `/keep`, `/save`, `/draft` and `/finish` also take `base` (the version of `review_decisions.json` the page started from) and `win` (a mark of the window), and answer with the new `base`. When another window has saved since `base`, nothing is written and the answer is `{moved: true, saved, base}` (`/finish`: also `needs: "joined"`); the page joins the two and sends the result. What both decided differently travels as `two_windows` (`{open: [{key, now}]}`: the piece, and the choice that is not saved) and is kept in `review_decisions.json` until it is settled. `/finish` answers `needs: "differences"` while one is open, and `needs: "waiting"` while a window that got `moved` has not sent its choices yet (`JOIN_WAIT`, 30 seconds at most). A draft without `two_windows` has no open difference, and a page that doesn't send the key leaves what is saved. A group approval marks each choice with its button (`bulk`; `list` for tables and lists converted to text); a choice made by hand has no mark, and wins when two windows made the same choice. A request without `base`, from a page opened before this was added, goes by `saved_at` alone.
- The server answers only to itself: the `Host` must be `localhost` or `127.0.0.1` on its port, and a POST must be `application/json` from the page's own origin. Another web page open in the browser cannot submit a review, and cannot show the review page inside a frame of its own: every response says `X-Frame-Options: DENY` and `frame-ancestors 'none'`.
