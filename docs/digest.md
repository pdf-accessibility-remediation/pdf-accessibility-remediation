---
title: What the audit tells the AI
parent: How it works
nav_order: 8
---

# What the audit tells the AI

This page explains the evidence `audit.py` adds to the digest about tables, headings, lists, notes, captions, running heads and page numbers (#227), and what it does when a book has more of them than the digest can show.

The digest is the only thing the AI reads about a book, apart from the images. Anything missing from it can't be decided. Every field below is written only when there is something to say, so a book without it keeps the digest it had.

None of these fields changes the PDF. They are evidence for the AI and for a person.

## Long books: everything is shown when it fits

Nothing is left out because a list is long: headings, likely headings, lists that need a decision, tables, OCR word forms and pages with text outside the tags all reach the AI (#227). What the first request has no room for goes into [additional requests](#additional-requests). The first request always describes the first 100 tables, and any other table that a veraPDF rule names in it. Two limits decide how much of the rest it holds:

- **What the model can write.** Each heading, likely heading and list past the first 400, 200 and 200 adds 60 tokens of room for the answer (`lib/costs.py`), up to what the model can write in one reply.
- **What one request may cost** (`MAX_USD`, see [Options](options.md)). The limit per PDF and the credit shorten nothing: a book whose requests together could pass them is refused before anything is sent, with the value to set.

When the request goes over one of them, `decide.py` leaves out as few items as possible (`lib/digestfit.py`), in this order: bookmarks past 120, pages with text outside the tags past 300, lists inside other lists, likely headings past 200, lists past 200, headings past 400. The digest is written again without them, `cut_to_fit` in it says how many, and the whole one is kept beside it as `digest_whole.json`, until the report is written, so the next attempt starts from all of them. `decide.py` says what it asks about in additional requests, and `run.rows_left_out` in `record.json` keeps the number. After an answer that was cut off, the next attempt gives the answer twice the room. When the model can't write that much, the first request goes back to the numbers above instead, and the rest goes into additional requests.

What a shortened kind shows and says (`lib/digestcover.py`):

- It shows its first fifth, its last third (notes, bibliography, index) and groups of five neighbors spread over the pages between. Likely headings are chosen in their own way (see below). The deepest bookmarks go first.
- `left_out` gives, for each shortened list, the total, the number shown, and the PDF pages whose items are not shown. For heading candidates, `unlikely` counts those that are most likely not headings, by kind. The report and the review page name the same pages. Bookmarks are only evidence, so `bookmarks_format` alone says how many of them are shown and why.
- A one-item list that the executor's rule settles by itself (`flattened_by_rule`) is counted in `lists_format`, not shown.
- A list inside another list carries `inside`, the number of that list, when the AI decides about the outer one too. Flattening the outer list flattens the inner one too. An inner list is never shown without its outer one. When some are left out, `lists_format` gives how many, and `left_out` doesn't count them. A list inside a one-item list that the executor's rule settles or leaves alone is still shown, because it stays a list and is decided by itself.

A list also says what can be seen in its own words (`lib/listrule.py`), so a real list can be told from rows or entries that only look like one:

- `items_are`: `rows of numbers` (likely a printed table's rows), `each opens with a year` (one author's works in a bibliography, or a chronology), or `captions`.
- `section`: `glossary`, `index` or `bibliography`, when the page belongs to one by its heading. Entries of a glossary or an index are a real list, also when one tag holds only two of them.
- `holds_lists`: on a one-item list the rule leaves alone, how many lists stand inside it. Flattening it flattens them with it.

These are facts, not decisions: nothing is changed because of them.

The object numbers of everything not shown are in `not_shown_objects`. That key stays on the machine: it lets `lib/workorder_check.py` accept an answer saved from an earlier digest. Their texts are in `fulltext.json` (`lists_not_shown`, `headings_not_shown`). `lists_inside_not_shown` there counts the lists inside a list that `left_out` leaves out, so review.md and the review page can name them too ("The AI was not shown the other 90, and 169 lists inside them").

### Additional requests

`lib/morepasses.py` puts what the first request doesn't hold into additional ones, sent like the figure requests (see [Files](files.md#figure-images-and-figure-requests)). Each holds one kind of item: up to 200 tables, 700 OCR word forms, or 500 of another kind.

- **What a request gets:** the prompt of the first request, a note that says what to decide, its own items in full, and up to 10 decisions already made for similar items of the book, as examples. For headings and likely headings it also gets the levels given around its pages and the bookmarks of those pages. For tables and lists it gets the heading each page stands under. When one of them has a caption, which may become a heading, these headings have their level after the first answer, and the request also gets the levels given in the book (`levels_given`).
- **Which examples:** for tables, those with the same pattern of empty, number and text cells in the first two rows come first, then those with as many columns. The note says to decide each table from its own rows.
- **When the first answer decides no table,** one additional table request is sent first, the one whose tables are most like the others. Its decisions are the examples for the rest. If it decides none either, the rest goes out without examples.
- **A table that carries on another** (`may_continue`) stays in the same request where possible. Otherwise the earlier table goes along in `earlier_tables`, to read only.
- **What an answer may decide:** only its own items, and only what fits their kind. Each answer is checked against its own list before the answers are joined, and the first answer decides nothing about an item it wasn't shown.
- **What is left to a person:** every table that comes back without a decision of its own is listed once with its page, whatever the AI wrote. A deferral that names none of its request's tables isn't used; for the other kinds, naming the pages is enough. The items of a request that didn't finish are listed too.

Lines that are most likely not headings (`unlikely`, below) are left out on purpose, not for lack of room. They aren't asked about again, and the report still names their pages.

### Headings the answer leaves out

Since `workorder_v20.md` the AI names every heading once: with a new level (`retype`), as right as it is (`headings_kept`), in a `join`, or under its style. An answer that left headings out used to look like one that found them right (#227). Now `lib/headcover.py` compares the checked answer with the list.

- **The answer is checked first,** so a decision that can't be used (a level that doesn't exist) doesn't count as one. A style in `merges` covers a heading only when the tag right before it (`prev`) or right after it (`next`) has a style it can be folded into. The audit records those neighbors in `heading_siblings`, which is never sent.
- **A heading left to a person counts as covered** when a deferral names it in `objs`. The check drops an `obj` that the audit doesn't know, and a heading on another page than the deferral names. A deferral with only the page and the words covers nothing.
- **One more request** asks about the headings left out where the outline has a fault: a level that skips another, a second title, or a line that may be a running head. It holds at most 150. The levels are those after the answer's own decisions, with its joins and merges. When the outline is sound, nothing is asked.
- **It is sent once and never again,** also when it fails or is cut off. It is sent only when it fits into the Max Estimated Cost that was shown before the run, with what the run has spent so far.
- **What is open after that** is listed for a person in `review.md`: "Headings without a decision by the AI", with the page, words and level of the first 20, and the number and pages of the others. Each keeps its level. This includes the headings that were not asked about again, those whose decision `apply.py` could not carry out, and those that only a hiding rule names which then hid nothing. A heading that `apply.py` made ordinary text isn't listed here (see [Running heads that a rule could not hide](work-order.md#running-heads-that-a-rule-could-not-hide)).
- **A saved answer** is used with the answer of that request, and nothing is sent. An answer made with an older prompt was never asked to name every heading, so nothing is listed for it.

### How a heading is printed

`heading_candidates` holds the body-tagged lines of 2 to 90 characters that look like a heading: 1.15 times the text size or more, at least half a point larger and no more than 40 characters long, or in bold without a full stop at the end. A bold line in the size of the text used to be left out over 70 characters, which dropped long subtitles (#227).

Each entry of `headings` and `heading_candidates` says how the line is printed, so the AI can tell two ranks of headings apart when they share a size (#227). `lib/printedlook.py` reads the last three.

| Field | What it holds |
|---|---|
| `size`, `bold` | The type size, and the share set in a bold font |
| `italic` | The share set in an italic font |
| `caps` | The share of its letters that stand in words printed all in capitals. A single letter counts only when the line has no longer word |
| `font` | The font most of the line is set in, without the six letters a PDF puts in front of an embedded font's name |

- **Why:** a book printed its sections in bold and the subsections in bold italics of the same size. With size and bold alone, the AI gave both one level. The prompt now asks for a deeper level for the rank that stands under the other.
- **On a scan** the text recognition guesses the font and sometimes the italics, so another font name alone means nothing there. The prompt and `headings_format` say so.
- **An additional request** gets the same fields, also for the headings around its pages.
- **Saved answers stay usable.** The fields only describe. An answer saved before they existed gives the same PDF.

### Which lines that look like headings are shown

Most lines in a very long list are captions, running heads, page numbers or parts of sentences. With more than 200 lines, `lib/headfilter.py` first judges each line by the PDF's own text and layout. A list of 200 or fewer is not judged, and its digest stays the same.

| Judged as most likely not a heading (`unlikely`) | When |
|---|---|
| `outside` | It stands outside the visible page. |
| `caption` | It opens with "Figure", "Table", "Map" or a similar word and a number. |
| `contents` | It stands on a contents page. The AI gets the whole text of those pages anyway. |
| `page_number` | It is a number at the page's edge, or a number that counts along with the pages. |
| `no_words` | Under half of it is made of whole words, on a page full of such lines, or beside other text, or as a measure ("12 cm"). |
| `running_head` | The same words, whatever their numbers, stand at the same height near the top or bottom of three pages or more. So is a line whose first or last number counts along with the pages at the same height on three pages or more, also when its words change ("Name of the Author 57"). |
| `index` | It is an entry with page numbers near the end of the book. |
| `sentence` | It is a sentence or a part of one. |

**Kept, although they can look like one of these:**

- "Chapter", "Lesson", "Unit", "Part", "Section" or "Book" with a number and nothing else. The number may be in digits, Roman numerals or words. Only a line outside the visible page is left out.
- A line of 1.3 times the text size or more is not taken for a running head, unless a number in it counts along with the pages.
- A short bold line of 1.1 times the text size or more, also when it starts in lowercase.
- Large or bold years and ranges of years, large single letters (an index's A, B, C) and words with a space after each letter.
- Letters of every script count as letters. Chinese, Japanese and Korean lines are judged only by place, caption and contents page.

**All the others are shown, however many there are:**

1. When fewer than 200 lines are left, the places up to 200 go to the unlikely ones, the largest and boldest first.
2. When 200 or more are left, all of them are shown, and no line judged unlikely.
3. When they don't all fit into the request, half of the places go to the largest and half to others from the whole document, never fewer than 200 in all.

**Nothing is lost without a word.** `not_shown_lines` gives the page, the text and, for a line judged unlikely, the reason of each line left out. Like `not_shown_objects`, it stays on the machine. review.md and the review page say how many of the lines not shown are most likely not headings, and on which pages the others are, so a person can check those first. When an earlier answer makes such a line a heading, its card on the review page says what the line looks like. The unlikely lines that fill free places are in `fulltext.json` (`heading_candidates_unlikely_shown`).

The judgment only chooses what the AI sees. It never changes a tag. It reaches a PDF at its next AI request. An earlier answer still applies as it is, also when it names a line that is not shown now.

### Lines at the top or bottom of a page

A heading can be the first line of its page, where running heads and page numbers stand. `lib/topheads.py` judges such a line by its whole printed line and the pages around it, not by its place alone. It judges the lines less than 1.3 times the text size, in books of every length.

| What the line shows | What happens |
|---|---|
| It carries the number of its page, or the same words come back at the same edge of the pages around it | Left out as `running_head` |
| It is a number that fits the page numbers around it | Left out as `page_number` |
| Only one sign speaks for a running head | Shown, with `edge: "top"` or `"bottom"` |
| Its tag holds a running head and other text | Shown, with `edge: "top, after a running head"` |
| None of these signs | Shown like any other line |

- **What can't be told apart:** words that stand at the top of one page only and are in fact a running head, such as the guide words of a dictionary. Each heading the AI makes of such a line has its card on the review page, where a person can reject it.
- **An entry's own number isn't the page's.** "23. Abutilon", "24. Bidens", one to a page, count up like page numbers do. Such a line is shown with its `edge`. Numbers that stand alone on their lines tell which count is the pages'. A number beside words that come back on the pages around still marks a running head.
- **A small heading that comes back is shown too.** "Exercises" on PDF 2, 4 and 6 looks like the left-hand head of an open book. When the pages between carry no line at the edge, or only text, it is shown with its `edge`. So is a numbered entry whose name comes back ("25. Poi", "28. Poi"). Heads that alternate stay left out: the other page has its own head or a page number, the line carries a page number, or it stands on two pages in a row. A long chapter title on the other page counts as its head when it comes back on the pages around it, or when the file hides it already. An ornament that was read as letters ("hn hk io il") has no whole word, so it is never taken for such a heading.
- **What is left out is counted:** `at_page_edge` in `left_out` gives the number. The lines are in `not_shown_lines` with their reason, and `review.md` names their pages.
- **These lines take no other line's place** in a list that is cut to its length.
- **A hiding rule doesn't take the heading away.** When the AI makes such a line a heading and a rule of its own matches the line too, the line isn't hidden. Running heads and page numbers stay hidden, also when they share a tag with the heading and stand apart from it ([Text rules](work-order.md#text-rules)).

### Headings in the body text's own size

Some books print their headings in the size and weight of the text. No test of size or weight finds them. `lib/plainheads.py` adds two kinds of such lines, marked with `plain`:

| `plain` | Which lines |
|---|---|
| `capitals` | The lines of the groups under "Lines That Look Like Headings" on the review page: ten or more lines in one look, in capitals, with a number in front or in italics, each alone on its line, over eight pages or more |
| `label` | "Lesson 12", "Chapter 3" or "Supplementary Lesson 4" in a paragraph of its own, alone or with its title on the next line, when the same word comes back with rising numbers on three pages or more. The numbers 1 and 2 alone are enough. Supplementary ones are a series of their own |

- **These labels stay out:** on a contents page, in a table, a list or a picture, two on one page, right before a list that opens with the next such label, the same label at the same height on pages close together, and a label whose paragraph goes on as a sentence.
- **A label within 70 points of the top of the page or 60 of the bottom stays out too,** because running heads stand there.
- **A person can make a label that stayed out a heading** with "Find lines that look like this one" on the review page, also when it is printed like the text ("Lesson 10"). The search then finds the lines with the same word and a number, alone or with a title. A label on a line of its own that opens the paragraph of its text is found too, and is separated from the text when a person selects it. A label whose number is misread, missing or in another tag isn't found. Make such a line a heading in Acrobat, then use [Bring back an edited PDF](app-run-page.md#bring-back-an-edited-pdf).
- **They take no other line's place.** They are added after the list is chosen, count as shown, and stay when a very long list is cut to what fits into one request.
- **For a person nothing changes.** The groups on the review page are the same.
- A digest without such lines has no `plain`, and stays as it was.

### Lines with the words of a heading

`lib/samewords.py` compares lines with the book's headings (#227). Capitals, punctuation and a page number at either end don't count. A mark such as "(continued)" is never taken for a heading's words.

| Mark | Which lines | Where |
|---|---|---|
| `same_as_heading` | A line alone in its tag, in the size of the text, with exactly the words of a heading elsewhere in the book. `same_as` gives that heading's page and level, `before` and `after` the text around the line. At most 20 a book, those that repeat the highest headings first | `heading_candidates` |
| `one_page` | The outermost line at the top or bottom of a page, with exactly the words of a heading up to 10 pages before it, on one page or two | `repeated_lines` |

- **They take no other line's place,** and lines on contents and index pages, in tables and in lists stay out.
- **A heading that may be a running head** makes no other line a `same_as_heading`.
- **Nothing is hidden because of `one_page`.** Such a line can be a running head, or a heading that comes back. The AI may write a rule for it. `review.md` lists the line for a person unless the log of `apply.py` shows that this very line was hidden. A rule alone is no proof: it may have reached only untagged text with the same words.
- **On three pages or more** the line is an ordinary entry of `repeated_lines`. This also finds running feet whose page numbers are drawn with characters of the font's own, which look like a different line on every page.

### Titles of printed tables

The title of a printed table is often in capitals, like a heading. The audit (`lib/tabletitles.py`) marks such a line with `table_title: "maybe"`, among the headings and among the possible ones, when all of this holds:

- it is in capitals and has four words or more
- it is printed at no more than 1.15 times the size of the book's text: a book's own title and a chapter's heading are larger
- the next line on the page is in capitals too, or opens with "(in", as in "(in tons)"
- that next line isn't a label such as "PART TWO", and doesn't have the same words
- the line isn't marked as a likely running head

Real headings can look the same, for example one printed over two lines. So the line is never left out for it. The AI decides from the words, the page and the lines around it. The mark is explained in the digest only when a line has it.

On a scan, every OCR word is tagged separately, and the auto-tagger often tags the line at the top of each page as a heading. `lib/runheads.py` puts the words back into printed lines and compares the top lines of nearby pages.

- A page number is taken off a line only when at least two nearby pages are numbered in step with it. "Chapter 7" keeps its 7, and so does "Part II".
- A heading marked `running_head: "likely"` is a line that comes back on at least two other pages within 16 pages, at the same height and in the same size. Lines are compared without their spaces, because OCR splits letter-spaced capitals ("T H E  O L D  T O W N") on one page and not on the next. A number must still be the same number. The mark is set only when the heading's own marked text prints that line: the same page, content stream and marked-content number. Other text with the same words gets no mark.
- `"unclear"` means the first page that shows the line, a word that names a section ("Notes", "Index") with no page number beside it, a title that says "continued", a page with almost nothing else on it, or a line with few repeats and no page number.
- Not marked at all: a label alone ("Chapter 7"), a line printed larger or lower than the running heads around it, a line larger than the book's text, and the same words on pages far apart ("Notes" at the end of each chapter).

A marked heading stays in `headings`. Nothing is hidden or retyped because of a mark.

`repeated_lines` lists the running heads themselves. On a scan it used to list single OCR words, which no rule could use. Now `lib/edgelines.py` lists whole printed lines from the top and bottom of the page, inside the area a hiding rule reaches (other books list the tagged pieces near the edges, and have no `repeated_lines_format`):

- `line` is the head without its page number, and `example` is one line as printed. `spellings` gives the forms OCR misread. They count as the same head when at most one letter in ten differs, and never when the line has fewer than ten letters.
- A head needs three nearby pages (within 16 pages of each other), or five when no page number stands on its line. A page number on a line of its own above or below the head is stepped over.
- `pages` gives the PDF pages a rule may use, in ranges. A range is split wherever the same words are the section's own title.
- `title_on` gives those title pages. There the line has no page number although the head usually has one, and it is also larger or in other capitals.
- `unclear` gives the pages where the line may be the title: one of those signs alone, another height when no page number stands on it, the first page of a head that never has a page number, the same words twice on a page, or a line tagged as a heading that isn't marked `likely`. A heading marked `unclear` still counts as a running head when it can't be the title: it carries its page number, at least four more lines stand on the page, it doesn't say "(continued)", and the same words stand at the same edge, or in a heading, within the 16 pages before it. The others are left out of `pages` too, so a rule made from `pages` leaves the line for a person.
- `orphan` counts the lines that no tag owns.
- Every head is listed, the most frequent first, and so is every repeated line of a book that isn't a scan.
- One single word is listed in a book that isn't a scan only when it is part of the outermost line of its page, and that line comes back on three pages or more. Some books draw their text word by word, and the words of the text that begins or ends a page ("the", "Figure") filled the list. A head of one word ("Glossary") stays, and so does each piece of a head that is drawn in pieces. A head whose words change every few pages ("LESSON TWENTY-FOUR") is told by its place: its line is short and set apart from the text, on three pages or more and on at least half of the pages with that word. The titles of lessons at the top of a page look the same, so their pieces stay in the list too. The words left out are in `_audit/repeated_words_not_listed.json` (`lib/repeatwords.py`), which stays on the machine and exists only when there are any.
- Running heads that intake already hid are never listed. They only show that a line still read has been used before, and only at the same edge and with a page number that fits their page.

`probable_running_heads` is a second list on a scan, with its own `probable_running_heads_format`. It gives lines that look like running heads but stand on too few pages to be sure of, such as the head of a two-page essay, or on a page where one sign speaks against it. Each one passes all of these tests:

- The line carries its page number, and the number fits its page.
- At least four more lines of text stand on the page, and the line doesn't say "(continued)".
- The book has sure running heads at the same edge. The line stands within 4 pt of their usual height, in type at most 1.18 times their size.
- The page isn't one where the same words are known to be the title.

The digest asks the AI to write a rule with a confidence of 0.7 and the reason "probable running head", and to write none where the line is the section's own title. The review page marks a confidence below 1, so a person sees the rule before it is applied. The risk is a section title that carries its page number and is no larger than a running head: the AI could hide it. That is why these lines are never mixed with the sure ones, and why nothing is hidden from this list without a rule the AI wrote. A run without the review step applies the rule at once, and `review.md` lists it with the other hiding rules. The two fields are left out when there is nothing to list.

The report lists the lines still read at the end that may be running heads, `unclear` ones included ("Possible running heads still read aloud", [the checks](work-order.md#the-pipelines-own-structure-checks)).

## Page numbers in the tags

`page_number_lines` lists the lines that hold only a number, at the top or bottom of the page, and that a screen reader still reads (`lib/edgelines.py`). The AI used to see them only by chance, in the samples of the page text, so many books kept all their page numbers in the reading.

- `sequences`: numbers that rise with the pages, on at least three pages, with their position, PDF page ranges, count and a pattern for a hiding rule. The ranges are split around every other number the pattern would hide, such as a chapter number in the same place. Roman numbers are matched in capitals and small letters.
- `chapter_numbers`: likely chapter or section numbers. They are not to be hidden.
- `unclear`: numbers that could be either. Some are page numbers.
- Left out: a number inside a note, a table or a contents list, a number far from the usual height, and numbers at the foot that start where the text starts, which may be note numbers. A number inside an ordinary list joins a sequence but never starts one, because the auto-tagger puts some page numbers in lists.

Both lists only inform. A page number or a running head is hidden only by a rule in the work order, which a person approves.

## Printed tables on scanned books

The auto-tagger makes no tables on a scan. `lib/scantables.py` finds the pages where the OCR words stand in rows and columns, and `scan_tables` lists them: page, kind, number of rows and columns, what was seen, and the printed title when there is one.

- `table` is likely a printed table. `unclear` is tabular in part. A page with a printed table title over rows that are too few or too uneven to read is `unclear` too, so it isn't left out in silence.
- An entry points to a place on a page. Two grids with only a heading between them can be one entry, and its numbers of rows and columns are what could be read, not a promise.
- Contents pages, lists of illustrations, indexes, numbered examples, identification keys, columns of prose and pages where the words line up with nothing are left out.
- `continues` names the page before when the page says "continued", repeats the table's number, or opens with the same columns and no title of its own. It is a likelihood, not a link. A line that says only "(continued)" right above such a table or its column names is given as the reason, also when the file hides that line as a page header.

Rows, columns and headers are read from positions alone, so the pipeline never builds a table from them by itself. A person checks each page.

### Tables offered for approval

For some of these tables `lib/tablereview.py` reads the cells too, and the audit writes them to `_audit/table_offers.json` with a picture of each. The picture shows the full width of the page, so that a column the OCR missed can be seen. Its `tables` say which of the digest's `scan_tables` each offer and each refusal is, by an id, so that review.md never mixes up two tables that look alike on one page. When the ids don't fit, or an older run has none and two tables can't be told apart, review.md doesn't say whether those tables can be built. When one of the two was built, it keeps both lines and says so. This file is local: the AI never sees it. An offer is a reading to compare with the page, not a decision. Passing its checks doesn't make it right, and nothing is tagged until a person approves that one table.

A table is offered only when:

- intake recorded that the direction of the page's print was checked, and found nothing wrong with it;
- it stands whole on one page, or can be joined over its pages ([Tables over several pages](#tables-over-several-pages)), and isn't likely to be half of a table over two facing pages;
- a printed line closes it under the last row. When the first look finds none, `lib/tablelines.py` levels the scan by the tilt of the table's own words and looks once more;
- every word in it belongs to exactly one cell, and no word beside or under it is left over;
- no line is drawn between the words of a row, as in a diagram;
- no value or heading stands over several columns or between two of them, except a heading whose reach is shown by a printed line under it;
- the page shows where the title ends and the column names begin, and where the column names end: by a printed line, a wider space or the first row of numbers;
- every column has a name and values, and every row has a name;
- a second check (`lib/tablechecks.py`) finds no header that may hold a row of the table, no words above the columns that are in no cell, no brace that joins two rows, no row name over two lines, and no value between two rows;
- its words can be moved into a table without changing the reading order of the text around them.

All other tables stay in `not_offered` with the page and the reason, for a person to make by hand. The report prints that reason beside the table; the review page says only how many there are. An offer keeps every row, whatever its length, and says what is unsure: lines that were joined, letters in a column of numbers, empty cells, a header read from spacing only. A cell without text in which something is printed gets a sentence of its own, with its row and column.

Numbers written differently from most others in their column are marked too (`odd_numbers()`): a lost decimal point, a missing or misplaced comma, a hyphen, colon, gap or letter inside. The mark compares ways of writing only. It needs at least three other numbers in the column, leaves legitimate mixtures alone (year ranges, zero, rows or values in another unit), and names a column whose numbers show no usual way. The value is never changed, and a wrong digit in the usual form isn't found: on invented scans drawn for this test, about one wrong number in six was left unmarked (26 of 163), and 3 of 2,218 right ones were marked.

An approval holds for one version. `tablereview.sha()` covers the file, page, picture, words, rows, columns, headers and every caution, so any change in them needs a new look. Building moves the words' tags from their paragraphs into cells. The text, the page and the reading order of everything else stay as they are. When one check fails, that table is left exactly as it was.

A page picture that holds only text, tables and forms can be offered as text on the review page ("Treat as Text"), although its ruled lines are ink outside the words. `lib/textclumps.py` leaves the ruled lines out, and what remains must be thin and scattered. A drawing, a chart, a signature or a mark that OCR didn't read stands in clumps, so such a page stays a picture. Nothing of this is in the digest.

### Tables over several pages

A printed table that goes on over the next pages is offered as one table (`lib/tablespan.py`, #227). It is joined only when the pages themselves say so:

- The columns stand in the same places and have the same names, compared cell by cell. Case, units, signs and punctuation count: "Yield (kg)" and "Yield (lb)" are two tables. Only spaces and line breaks don't.
- The first page has a title with a number, such as "Table 3".
- Every later page repeats that number or the whole title, or says "continued". A title with other words names another table. Column names alone are never enough.
- Between the parts stand only notes, page numbers, running heads and the title said again.
- A printed line closes the last part, and every part passes every check of a table on one page.
- It covers at most five pages.

The offer holds the rows of all parts, and the column names once. These fields say how it was put together:

- `pages`: the PDF pages it covers.
- `parts`: one entry for each page. `rows` gives its first row and the row after its last one, counted from 0. `header` and `again` name what the page prints again. Each part has its own picture and that picture's sha256. `between` lists the notes, page numbers and running heads that stand between this part and the next. They keep their tags and are read after the whole table.
- `not_joined`, beside the offers: the tables that looked as if they go on, each with the reason why it isn't offered as one.

An approval covers the pictures of all parts. The table is then built as one Table over all its pages, or not at all. Column names and titles that a later page prints again are marked as decoration, so that they are read once. A table that can't be joined with certainty stays in `not_offered`, because half a table is never built.

## Page breaks in tagged tables

For a table that runs over a page break, `row_shapes` adds the rows around each break (`lib/tablegrid.py`):

- `opens_page`: the first row on a page.
- `repeats_row`: the row says the same, column by column, as one of the table's first rows. These are the column names printed again.
- `continued_title`: one label over the columns, such as the title followed by "continued". It is never a column header.
- `spans`: how many columns each cell covers, in those rows.

The same words in the middle of a page, not tagged as headers, can be ordinary data, so they are not listed.

`may_continue` on a table means that it starts on the page after the table before it, has as many columns, and prints no column names. A table that prints even one of the other's column names in the same column stands on its own, so it isn't marked. For such a table a work order can say `"no_headers": true` with no header rows or columns. Cells wrongly tagged as headers then become data cells, and the link to the earlier table's headers is left to a person.

## The PDF's own bookmarks

When the bookmarks nest (parts with chapters under them, chapters with sections), `bookmarks` lists them as level, title and page. A book whose parts and chapters look alike in print often tells them apart only there and in its contents. When the request has no room for all of them, the deepest levels are left out first, and 120 stay.

The printed contents are shown whole, up to 2,500 characters a page (`front_matter`, "contents page"). A page counts when it opens with "Contents" in any usual form ("Table of Contents", "viii Contents"), and so do the pages after it while most of their lines end with a page number.

## Pages printed in columns

The first line of each page (`page_map`) and the text of the first pages (`front_matter`) are the page's printed lines from the top down. On a page printed in columns, a whole printed line runs two columns together, which looks like text in the wrong order even when the tags are right. There, a line is cut between the columns, and the lines are listed as the tags are read: down one column, then the next (#227). A page whose tags read the right column first still shows it.

- A line above both columns comes first. A page number stays on its line above the columns and on the page's first and last line.
- On a contents page every entry keeps its page number, also when all the numbers are one tag. Contents pages are found from the whole printed lines, as before.
- The rows of a tagged table are not cut. A page printed sideways, or with no columns found, is shown line by line.
- A list of names in two columns, such as a country and its member, is shown one column after the other when it is tagged so.

When intake put scanned pages in column order ([Intake](intake.md)), `columns_put_in_order` tells the model: `in_order` for the pages that a check of the tags found right, `to_check` for the pages whose order is not confirmed.

Bookmarks made by a tool can be wrong, so they are evidence to check against the printed contents, not an answer. Flat bookmarks say nothing about nesting, so they are not sent.

## Empty Note tags

`empty_notes` counts Note tags that hold nothing. A book can carry them while its printed notes are plain paragraphs, so the presence of Note tags doesn't show that the notes are done.

## Captions

The text after a figure used to be cut at 80 characters, often before the fact that names the picture. `lib/captions.py` now gives a caption whole, up to 600 characters. A longer one is marked `cut`.

- A caption is text tagged as one, or text that starts as a printed caption does ("Figure 3.9", "Plate IV", "Map 2").
- It runs on into the next element only when it stops in the middle of a sentence and the next one, on the same page, goes on in lowercase.
- Any other text after a figure stays at 80 characters. It only shows where the figure stands.
- When one tag holds several captions ("Figure 2 (left). … Figure 3 (right). …"), each one keeps up to 600 characters, and `captions` says how many there are. The AI picks the one that fits the picture.
- When up to four figures stand in a row before one caption, each gets it as `later_caption`, with the number of figures between. It may belong to any of them, so it is never given as the figure's own.

## Captions of tables and lists

A table or list with one tag for its caption carries `caption`, with the caption's `obj` and `text` and the `page` that prints it, which can be another page than the first one of the table (#227). When the AI has the table taken apart, the caption can't stay one, so the AI is asked to decide what it is. See [Captions of tables and lists taken apart](work-order.md#captions-of-tables-and-lists-taken-apart).

## Blank pictures

Some books hold pictures that are nothing but white. `lib/blankpics.py` marks a figure `blank` when its picture can be read completely, every pixel is white, and it has no mask, no caption, no text and nothing else drawn in it (#227). The AI gets the entry and no image, and lists it as decoration. Anything short of that proof is sent as before. An earlier answer still applies as it is, also when it described such a picture. Prompts before `workorder_v20.md` say nothing about `blank`, so they still get the image. A saved answer is always read with the pictures that its own prompt was sent.

- **The pictures that were not sent are on record:** `blank_pictures` in `run.json` lists them, with what proved them blank. A saved answer keeps that list.
- **The proof is made again each time.** When a saved answer calls a picture blank and today's audit can't prove it, the picture is not hidden. `review.md` lists it ("1 picture once found blank"), and a person decides, because the AI never saw it. The same holds when a finished work order is applied after a later step failed (`python3 -m lib.blankpics`, called by `run_api.sh`).
- **A blank picture that the AI doesn't name** is marked as decoration by the pipeline. Its card on the review page and `review.md` say that the pipeline found it, so a person can undo it.

## Page scans kept as pictures

On a scanned book, intake keeps a page's scan as a Figure when the page holds more than text. It also keeps the scan of a page of text whose text may not be usable (#227). `text_unusable` in `kept_by_picture_test` then says why: `sideways`, `upside_down` or `pieces`. Only then does `kept_page_scans_format` ask the AI to say what the page shows, or defer it to a person, and never to mark it as decoration. The request about the figures carries the same words when one of its figures has the mark.

Two marks from `lib/scanpics.py` say more about such a page:

- `photographs`: the page holds two or more separate photographs. It gives how many, where each stands ("top left"), and whether anything else is printed there (`other_areas`). The page is still one Figure with one description, so that description has to cover every photograph. Which caption belongs to which photograph is not said, because it can't be told reliably from positions.
- `looks_like_text`: the page has almost no ink outside its lines of text, so it is probably not a picture. Nothing is hidden because of it. The mark is strict: many text pages don't get it, so a page without it may still be text. In its only blind test an earlier version found 3 of 14 text pages and marked none of 45 pictures. The limit used now was set on those same pages, so the mark is advice for a person and never a reason to hide a page without one. The audit also writes the marked pages to `_audit/text_pages.json` (`lib/textpages.py`), so a person can treat them as text together. A page is in that group only when at least 90% of its words can be read by a screen reader already and the direction of its print was checked. The others are named there with the reason.

## Symbols inside running text

Some books draw a letter or a sound symbol as a tiny picture inside a word. A screen reader skips it, and the AI may not supply the text. `glyphs_in_text` in `fulltext.json` gives a person what is needed to do it: each symbol's page, its crop, the text before and after it, and `same_drawing`, which is the same for symbols that are the same picture. It is never sent to the AI.
