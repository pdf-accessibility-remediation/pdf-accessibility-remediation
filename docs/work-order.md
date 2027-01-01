---
title: Work order
parent: How it works
nav_order: 4
---

# Work order

The work order is the JSON list of decisions the AI returns for one PDF. This page explains what the AI decides, what the executor (`apply.py`) does by itself on every PDF, how it carries out the AI's decisions, and the rules every work order follows. It is a reference for anyone who reads `review.md` closely or changes the executor.

## What the AI decides

- **Title and language.**
- **Headings:** heading levels (by style, or element by element when the tagger's headings are generic), merges, and spoken heading text.
- **Figures:** alt text, and which figures are decorative (including full-page scan images).
- **Alt text for whole pages** the executor wraps as Figures (`page_figures`), from an image of the page in the digest: for a map, its name and main regions.
- **Decoration:** running heads and page numbers to hide, including ones marked but outside the tag tree. Untagged blank-page notices, and untagged labels inside a Figure whose alt text covers them, are marked as decoration (`artifacts.untagged`, all or nothing per page).
- **Structure by style:** lists, contents, notes and captions. Contents entries by a list of styles and the contents pages. The AI decides which paragraph styles become Notes; IDs are always handled by the executor.
- **False lists and tables** to flatten into paragraphs.
- **Orphan runs** that are real content (notes, bibliography), added to the tag tree (`adopt_orphans`). A text is read after the tagged text
  drawn just before it when the page confirms that place (`lib/orphans.py`): it starts on the same printed line, at most about one type size
  to the right (a footnote's text after its number), or directly under it. Nothing tagged may stand between them or beside it, and nothing the
  page prints above it may be read after it. A tagged picture or drawing counts too, wherever it is drawn: a caption is never placed before the
  picture printed above it. Where the place of a tagged mark can't be told (it draws nothing), no text is placed under another on that page; a
  footnote's text still goes to its number. No place is taken in a contents page, table, index, picture or list (a note in a list is fine), after a
  tagged picture, before a text whose line it opens ("2." and its item), inside a paragraph, or on a page with tagged text in a form object. Everything
  else is read last on its page, as drawn, and `review.md` says "place not clear".
- **Reading-order moves.**

- **Tables:** which rows and columns are headers, and how the rows are read (see [Tables](#tables)).
- **Misread OCR words** in a scanned PDF (`ocr_words`, see [OCR words](ocr-words.md)).
- **Empty containers** to remove (`remove_empty_containers`), and a note to the reviewer (`notes_for_reviewer`), which `review.md` quotes as the AI's note and which is not a decision.

Tables whose headers it can't tell, untagged real content, and OCR errors it wasn't asked about go to a reviewer.

Three keys come from other steps, never from this AI request: `language_parts` from the language step ([Language tags](languages.md)), `page_readings` from the page readings ([OCR words](ocr-words.md) and [CJK OCR](cjk-ocr.md)), and `schema`, the work order's format. A publisher's style mapped to a standard role is `rolemap`.

## What the executor always does by itself

These steps are mechanical, so they never wait for the AI.

### Structure

- Makes sure there is exactly one Document root. Auto-Tag output often has none; some exports have two.
- Sets the "tagged" flag, and shows the title in the window.
- Rebuilds the tag-tree index (ParentTree) from the tree, where entries are missing or wrong.
- Gives every Note tag a unique ID, and lists it in the ID tree. A Note tag is removed only when it is proven empty, by the rules for every empty tag (below). Turning note paragraphs into Notes stays the AI's decision.
- Reports any PDF/UA claim the source already makes. It never adds one.

### Links and tab order

- Ties every link annotation to its text and gives it a description, creating Link tags where the tagger left none.
- Removes references to annotations that sit on no page, or that the file no longer has. Every other annotation keeps its tag: a form field, a drawn line or a comment is not a link, and its reference stays, as does one to a picture or a reused drawing. `verify.py` counts by the same rule.
- Defers links on text missing from the tag tree to a reviewer.
- Sets `/Tabs /S` on every page with links or other annotations, so the keyboard and a screen reader move through them in tag order (WCAG 2.4.3, PDF/UA 7.18.3). verify.py counts pages still without it.

**Links whose description is only a URL** get the PDF's own sentence around the link, with the URL (and any other URL in it) removed: no words added, and the visible URL unchanged. A URL that is removed ends no sentence, and neither does the period after an initial ("John T. Woolley", "Ā. Smith") (`lib/linksentence.py`). Words quoted inside running text end one with their closing mark (`shows “no such areas.” U.S. Office, …`), and so does a quotation in front of "See" and a name. A quoted title in a reference doesn't, also when it begins with a small letter (`Ito, Ann, “e-Government in Asia.” Journal of Tides`). In a caption, the whole caption is used. When no words are left, the link is listed for a reviewer. So is a link whose URL ended its sentence when the words left only point to it: the sentence ends on "see", "at", "visit", "from", "via", "here", "on" or a colon, and every word in it only points or fills in ("For details, see …", "More information is available online at …"). So is a request that doesn't say what it is about ("Read more at …", "To learn more, visit …"). Its description stays as it was, with the reason "the sentence around the URL only points to it". The same goes for a sentence that says no more than a date ("See (accessed May 5, 2021).", "Accessed October 3, 2023."), with the reason "the sentence around the URL only gives a date". A word that says where the link goes keeps the sentence as the description, however it ends: "LC record available at", "To view a copy of this license, visit", a journal's name before "DOI:". A link address that looks broken (an unmatched closing bracket) is listed, not changed.

- A word that a line end cuts is whole in the description once the hyphen step has joined it ("Janu-" | "ary" says "January").
- An address on two lines is one address: both link areas say the same sentence, and `review.md` lists it once.
- A sentence never goes on past the next note, heading, caption, list, table or section.
- A sentence like "The full worksheet is available at" is listed for a reviewer, and so is the date of an update ("Updated February 24, 2023.").
- Where the sentence only points to the address, gives a date or has no other words, the entry before it can name the link, also one without printed words in its own tag: "Ito, Ann. 2004. “A History of Tides.” The Harbor Project. Online: `https://…` (retrieved February 22, 2019)." says "Ito, Ann. 2004. “A History of Tides.” The Harbor Project." (`lib/linkentry.py`). Only when all of this holds; any other such link stays listed for a reviewer:
  - The entry is one tag of the PDF, at most 300 characters long, and holds one address only. All web links in it lead to one place: `/A` and `/a` are two.
  - It has one date of publication as a sentence of its own ("2004."), with an author or a title beside it. Or it is a numbered note that ends with the place and the year ("(London: Macmillan, 1869)").
  - Nothing in it shows a second work: no second author, title in quotation marks, note number or year of another work, and nothing but a place after its publisher. Every quotation mark and bracket that closes in it was opened in it.
  - The words right before the address say that this is the work itself ("Online:", "Text available at") or give the day it was read. "See", "For details, see" and "Read more at" can lead to something else.
  - These signs come from the punctuation and the wording alone. Two works in one tag that show none of them ("Ito, Ann. 2004. Tides. More Waves.") look like one, so `review.md` lists every name given this way.
- A description that holds only the address and the day it was read ("`https://…` (accessed May 16, 2018).") counts as one that is only a URL, here and in the check of the finished PDF. A description that is the end of the entry with the address ("Harbor Press. Online: `https://…`") gets a name in the same way.

**A link to a Creative Commons licence** whose description is only the address says the licence's name as its page prints it, such as "Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0)", in its description and in the alt text of its Link tag (`lib/licencelinks.py`). Only when all of this holds:
- the address is exactly `https://creativecommons.org/licenses/<code>/4.0/` (no http, "legalcode", "deed", language or other version)
- the paragraph around the link prints the full name, the version and the code together (with the paragraph before it, when the link's own starts in the middle of a sentence)
- nothing on the page names or links to another licence
- the tag has no alt text, or only the address or "link object"

No word is added ("License" is said only where it is printed), and the address, the visible text and the order stay as they are. Any other such link stays listed for a reviewer.

**A link in a contents entry** says that entry and its page, such as "The North Shore, page 12" (#227, `lib/linknames.py`). The area of a link is often taller than its line, so the words under it can come from the line above, with that line's page number. The entry's own tag (`TOCI`) has the right words in order. A word that the executor joined there is read once, whole. They are used only when all of this holds:
- the entry's words end in one page number (not "5, 7" or "12–14")
- no other page number of the book stands between its words, because the tag then seems to hold two entries. A number that belongs to a title ("Chapter 2 The Mission") doesn't count
- the link leads to the page that prints this number
- all links of the entry lead to that page, and each stands in one entry only

Words of the entry's own that the link already said before it stay ("Chapter Two", printed above the title). A web link, an entry that holds another entry's link, and every entry that doesn't prove its page keep the description they had. So does a link whose description came with the PDF, also one a person wrote, unless it says nothing or names another page. The log lists each change under `links_by_entry`, and the entries that seem to hold two under `links_entries_unclear`.

### Language of Chinese, Japanese and Korean runs

The executor tags CJK runs with their language where it differs from the document's (WCAG 3.1.2; `lib/scripts.py`):
- hangul runs: `ko`
- kana runs: the work order's `kana_runs` (`ja` when it gives none)

So a `language` decision of only `kana_runs: ja` gives the same PDF approved or rejected. Its card on the review page says so, and when it was rejected, review.md lists it as "removed (the PDF is the same)".

A run in the document's own language needs no tag: Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) in a Chinese, Japanese or Korean document (Japanese kanji, Korean hanja), hangul in a Korean one, kana in a Japanese one.

Other language tags come from the language step, not the work order (from `workorder_v11.md`; see [Language tags](languages.md)). Han-only runs the AI leaves untagged and runs mixing CJK with Latin letters are listed for a reviewer in review.md, under "Deferred by the Pipeline"; Han-only runs are decided on the review page's "Languages" section.

### Text outside the visible page

The executor marks text lying entirely outside the visible page area (CropBox) as an artifact: a printer's slug in the margin, or the back cover and spine of a cover spread cropped to the front.

- A line counts only as a whole, so a line that starts on the page and runs past its edge is real content, and is left (and listed).
- Off-page text inside a shared form XObject is left too.
- Before a page is changed, its text operators are matched one for one with the characters the reader found. Any mismatch leaves the page as it was.

review.md lists what was marked. For a page with much hidden text (a cropped cover, even when the auto-tagger already marked it), it lists every hidden line for whoever writes that page's alt text.

### Font maps

The executor corrects font maps:
- Characters a font maps to private-use codes that are really digits become 0–9: Adobe old-style U+F730–F739, and Minion lining U+F639–F641/U+F6DC.
- A glyph named `threeemdash` with no map entry becomes three em dashes.

**Each glyph is confirmed by rendering it.** A digit must read as that digit in context ("2?2", "3?3", two exact readings), and agree with the digit its glyph name states. The dash must be one bar at least 2.5 em wide. There is one decision per font across all its copies: corrected when at least one copy confirms it, and contradictions are at most a quarter of the confirmations.

Only the font's ToUnicode map changes, so pages look the same; verify.py compares text after the same corrections. Glyphs not confirmed are listed in review.md for a reviewer. This needs Tesseract; without it, the step is skipped with a note (tagged-only users need nothing new).

### The invisible OCR layer's font

The executor gives the invisible OCR layer of scanned pages defined glyphs, when:
- its font is HiddenHorzOCR, HiddenVertOCR or GlyphLessFont
- every use of it is invisible (render mode 3)
- its embedded program holds only `.notdef`

The font program is swapped for a blank TrueType one: each character a defined, empty glyph of the same width. The character codes, ToUnicode map, widths and render mode stay the same. The swap is kept only if a replay of those pages shows none looking different and no text changed. It does not correct OCR errors, and it never touches a visible font. The blank font carries a fixed date, not the time it was made, so the same input gives the same file (#220).

### Spoken text

The executor checks every spoken text (ActualText) against the printed characters, because the AI may describe or restructure the PDF but never write its text. It may differ only in spacing, letter case and line-end hyphens (kept or dropped). Added or changed words or punctuation are rejected. review.md lists every accepted spoken text that differs from the print, and every rejected one.

**Where an accepted spoken text goes** (#180, Executor: spoken text on a whole heading hides the language of words inside
it). A screen reader reads an element's spoken text in place of its words, so a spoken text on a whole heading would hide
the language of any word inside it. The executor puts it only on the words that differ from the print (`lib/spokenwords.py`,
`op_actual_text` in `lib/apply_speech.py`, `op_spoken_words` and `spoken_finish` in `lib/apply_spoken.py`):
- a word differs when the spoken text changes its letter case ("ChaPter" → "Chapter"), drops its line-end hyphen, or joins
  it to the next word ("Japa nese" → "Japanese"); adjacent differing words share one Span with their spoken text;
- a space the spoken text adds where the print has none (the label and title a merge joins: "ChaPter 6" | "Demons") is
  kept, in the spoken text of a whole run beside it ("Chapter 6 "), or of the word next to it when that run holds a word
  in another language. An element whose characters hold no space at all (an OCR layer) is
  read from its gaps, as its body text is;
- each such Span is written in the language step's late pass. A corrected word that is itself a language place gets one
  Span with both its spoken text and its language; a language place over part of a corrected word is refused ("inside a
  word given its spoken text"), and a line-end pair inside one gives way to the work order's spelling;
- links: a Link inside the heading that holds its words (a chapter title linking back to the contents) is narrowed like
  any other text: the Span goes inside the Link, before the Link's annotation reference, which stays in the Link. A group
  with words inside and outside a Link becomes one Span on each side, cut at a word boundary. The groups are planned after
  the executor ties link annotations to their text (`op_links`), so a link it builds is planned for too;
- the outcome per item is recorded: "narrowed", "not needed" (the characters already read as the spoken text), or "whole"
  with its reason, when the element keeps today's spoken text on all of it:
  - it sits inside a link, holds a link's annotation directly, or holds a link with no words of its own (an empty
    link, such as "link object": today's spoken text hides it, and narrowing would let a reader announce it);
  - holds a picture or anything with its own alt text; runs across pages; sits on a page rewritten from OCR;
  - or a Span could not be placed for any reason at any stage.

  A whole fallback takes back the language tags, pairs and split words placed under the element, each listed with
  today's reason, so the records count exactly what was tagged;
- an older spoken text that the publisher's file already had on the element is removed when it says something else, also
  when no new one is needed. A reader would still speak it instead of the printed words;
- bookmark titles built from headings take the accepted spoken text, whatever the outcome.

`verify.py`'s `spoken_text` section reads each element back in tree order (a tag's spoken text where it has one, the
printed characters elsewhere, white space collapsed) and compares it with the accepted spoken text. It reads the
characters pdfplumber reads, so spoken text set inside the page content (a publisher's U+00AD spans, OCR-word spans) is
not part of that reading.

It also checks every placed Span and counts the language, pair and spoken-text tags that sit
under another element's spoken or alt text, which must be 0. That count is made only on PDFs whose work order has
spoken text: the line-end pairs' and split words' own checks cover the other PDFs.

### Words broken by a hyphen at a line end

A screen reader reads a word broken at a line end ("anthol-" | "ogy") as two words, even where the publisher gave the
hyphen a silent spoken text. The executor gives each such word one Span over both halves, with the joined word as its
spoken text ("anthology"), on every PDF (`op_hyphens` in `lib/apply_spoken.py`, `lib/hyphens.py`). The spoken
text differs from the print only by the line-end hyphen, and no AI decides it, so it still matches the print and no
reviewer's approval is needed.

- **Which hyphens:** a real line end (nothing to the hyphen's right on its line within one em, nothing to the left of the
  next word on its line within one em), and the second half is the first word of the next line in the hyphen's column:
  more than half an em and at most 2 em below, starting within 3 em of the hyphen line's start, nothing drawn between. A
  picture that lies behind both lines, reaching past them on every side (a page's scan, a tinted panel), isn't between them.
- **Break, or a hyphen the word keeps:** a number keeps the hyphen ("1960-70"), and so does a capitalized second half
  ("Anglo-Saxon"). Then the PDF's own spellings decide (the word printed whole elsewhere: break; printed with a hyphen
  inside a line: keep; both: the more frequent), then the English word list. Neither: left as printed.
- **A half may be drawn in several runs** ("Dic" "-" | "t" "é" "e"), as an accented letter or a ligature often is (#227). All runs of the word, the
  hyphen's own included, number at most six, and those between the first and the last hold nothing but the word. It is left as printed when other
  text, another tag, a link, spoken text or a language of its own stands in or between them.
- **An affix the book cites** ("the prefix ma-", "ma-, then the verb") keeps its hyphen at a line end too, and isn't joined to the next word: "ma-" |
  "in the infinitive" is not "main" (`lib/affixes.py`, #227). Two signs have to agree: the affix stands by itself with its hyphen inside a line (the next word within 1 em) at
  two places or more, and a small word such as "in", "and" or "is" follows. Before any other word it is joined as before, since the same letters
  also begin whole words ("ma-" | "jor").
- **The Span:** each half is split off its line's run (`lib/mcsplit.py`), and the Span holds the first half, the hyphen
  (or the publisher's own hyphen Span, which keeps its spoken text) and the second half. It is written in the language
  step's late pass, beside the language tags, with the same render check (each edited page drawn once before and once
  after all its edits, and the whole page compared).
- **Time:** the step added about half to apply's time on the 19 reference books (one 67.7 → 105.3 s,
  the Chinese-architecture test book 38.5 → 70.7 s). Most of it was not the render check:
  - each split scanned its page's instructions from the first one (now once per page, carried from split to split:
    `split_run`'s `state`);
  - and the same large /K arrays were read again and again (now kept until the next write to the tag tree, in this
    step and the language late pass only; `APPLY_TREE_CHECK=1` compares every kept answer with a new read).

  The output is the same object for object.
- **With a language tag:** a tag exactly over the word moves onto the Span (and a word whose halves were each tagged
  whole keeps those tags inside it); a wider tag holds the Span; a tag over one half only leaves the word as printed. A
  word is never left without a language tag it would have had: a Span that can't be written gives its tag back.
- **Left as printed, and counted:** page and column breaks, something drawn between the halves, a half inside a link
  (except in a link whose alt text is a producer's scrap and goes: its words are read, so they are joined; see
  [Links that say "link object"](#links-that-say-link-object)),
  halves under different tags, invisible OCR text (asked before the text's runs, so that a scan's words are counted under
  their real reason; [their hyphens are marked later](#broken-words-on-scanned-pages)), visible text printed over a page picture, a half cut short by a space inside the word ("per-"
  "for mance"), a half whose text has its own spoken text, a publisher's hyphen drawn in a text object of its own inside
  the line, and the words the word list and the PDF can't tell.
- review.md gives one line after "What was changed": how many words were joined, and why the others are left.
  `verify.py` checks every Span (its spoken text, its runs, its place) and counts the words left, before and after. `APPLY_HYPHENS=off` turns the step off (measurement only).

### Broken words on scanned pages

In a scanned page's hidden OCR text, the hyphen of a word broken at a line end is replaced by a soft hyphen (U+00AD). It says that the
hyphen is there only because the line ends. Every other character stays. This is the last step before the PDF is saved
(`lib/apply_scanhyphens.py`).

The soft hyphen is drawn in a small hidden font named HiddenLineEnd (`lib/lineendfont.py`). It draws nothing, and it has the width, the
ascent and the descent of the hyphen it replaces, so nothing around it moves. The font also keeps which hyphen the page prints.

- **Which words:** the ones the rules above would join, in invisible text over a picture of the page. The second line may stand as far
  below as the lines of a double-spaced page do, in running text only.
- **Only the ordinary hyphen (U+002D) is replaced.** A word broken with another hyphen character stays as it is.
- **Nothing else changes:** not the other text, the tags or the picture of the page. Each page is read again after the change, and one whose
  characters or positions differ in any other way gets its old content back.
- **It is no correction of the OCR text.** It is never listed as one, and an approval of the OCR text still holds. That is true only for the
  exact file in which `verify.py` found every one of these characters right.
- **Older results** have a mark with a spoken text around the hyphen instead (`/Span <</ActualText <FEFF00AD>>>`). They are still read and checked.
- **Left as printed, with the reason:** halves that aren't read one after the other, a heading and a paragraph, a link, a tag with its
  own spoken text, rotated text, a web address, and text in a form that is drawn more than once.
- `verify.py` finds every one of these hyphens again in the finished PDF: one soft hyphen, hidden, in a font built as it should be, at its line end, between the two halves that the log
  names, and the very hyphen that the log names. Each record has the hyphen's number in its marked content (`char`) and its place on
  the page (`at`), so one that moved to the same word on another line is a problem too. A problem is listed under "Marks for Broken Words" and fails the row "Soft hyphens on scanned pages: each one at its line end"
  in "Automated Checks".
- The line on line-end hyphens in `review.md` counts these words by themselves: they are neither joined nor left as printed. It says
  what is in the PDF, not how a screen reader says it: no listening test has been done yet.

### Words split by a marked space inside a line

Some publishers draw a space glyph inside a word ("Japa nese", "pre de ces sor") and mark it with silent spoken text (a
span with spoken text U+00AD), often each piece and the space in a text object of its own. NVDA was heard reading such
words in pieces (#177). The executor gives each such word one Span over its pieces with the joined word as its spoken
text ("Japanese"), on every PDF (`op_split_words` in `lib/apply_spoken.py`): it differs from print only in spacing,
so no reviewer's approval is needed.
- A word to join: a stretch of characters between real (unmarked) white space that holds a marked space with a letter on
  each side, on one line and less than 0.15 em apart (the publisher draws the next letter over the space).
  - A marked space after a real space (the start of a word), at a line change, in a table cell or across a real gap
    is two words, not one. A word also stops at a line change when there's no space character between the lines (a
    paragraph's last word and the next line's first).
  - When the Span takes in a whole run that has a space just outside the word, the spoken text keeps that space
    (" Acknowledgments" after a page number), as a heading's spoken text does, so the word doesn't run into its
    neighbour.
- A space without a mark is inside a word too when it takes no room on the page ("specifi c", `lib/noroomwords.py`). All of this has to
  hold: the letters beside it stand less than 0.045 em apart, and at most 0.045 em further apart than the word's other letters do. The
  line's other spaces are wide ones, so two words on a line set tight ("See also") stay two. A capital after a small letter ("and Japan")
  begins a word, unless it stands no further away than the word's other letters do (0.005 em). `review.md` says how many of the words had
  such a space, and how many had one of each kind.
  - Two words in small letters with less than 0.045 em between them, on a line whose other spaces are wide, look the same as one word:
    nothing on the page tells them apart.
  - A word also ends where the next one stands 0.12 em or more further on, or is drawn further back, without a space character (another
    column, a page number). One publisher's program puts the room of each justified space after the first letter of the next word
    ("E nglish"). That ends no word when the room is the first letter's alone and at least two other words beside it, with different
    first letters, show the same. The room is the first letter's alone when it is at least twice the room after the second letter, and at
    least twice the middle room between the other letters of the whole run of text: on a letter-spaced line every letter has it, also where
    a kern makes one gap narrow. The other words' room has to be at least twice the middle room of this word's own letters and of their own
    letters too, because a line can be letter-spaced in one part only. A letter that may be a word itself ("a", "I", "C") needs words that
    begin with a consonant among them. After one letter that stands apart in any other way nothing proves where the word begins, and it is
    left as printed. On a line that has this pattern, a word of one letter whose space character is missing can still look like a first
    letter. Very short letter-spaced words ("by,", "my.") have too few inner letters to measure their own spacing, so on a line that is
    otherwise not letter-spaced they can still pass as this pattern: a theoretical limit, not seen in a book.
  - Hidden text isn't looked at: the places of its characters are the OCR program's guess. A form takes over the text mode of the page
    that draws it (`lib/textmodes.py`), so its text can be hidden without a mode of its own.
  - A piece of a printed web address under a link is joined only when the link's own address bears it out (`linknames.leads_there()`):
    - The printed address has to name the link's site, whole, and then the same way on it, up to the end of a part. An address without
      http counts the same, whatever its site ends in (`example.design`); only a "www." may be missing in print.
      `https://example.org/licence` is borne out by `/licence`, `/licence/old` and `/licence?from=book` on that site, and not by
      `/licences` or by another site. After a question mark a line can also end inside a long code of letters and digits.
    - The address is put together from what the page prints before and after the piece, and compared then: a line can end inside the site
      (`https://exam`, `ple.org/a`). A space inside the site is read over only beside a dot ("www . example . org") or a hyphen
      (`https://another- example.design` is `another-example.design`). "another example.design" is a word and an address, and the full stop
      that ends a sentence joins nothing. After a question mark a space is read over where the link's address goes on with the next word and
      that word looks like a piece of an address ("%7ctx NU%7ctxTR").
    - Where the page goes on with the address, on the same line or the next, all of that has to be the same, up to the end of its last
      word: `/licence-old` bears out "licence" only before "-old", and "licence-" only before "old", never before "-older" or "new". A
      full stop, comma or bracket behind the address is not part of it. A slash that stands apart behind the address goes on with it on the
      same line too, and is compared together with its word, whether they touch or not: neither `/licence/old` nor `/licence/` bears out
      "licence" before "/new" or "/ new". A slash printed at the end of the address itself ("licence/ new") ends a part there, and a word
      behind it on the same line counts as the sentence going on, unless the link's address goes on with a longer word that begins with that
      one: `/licence/` and `/licence/old` bear out "licence/" before " old", and `/licence/older` doesn't. A next line that begins with "-",
      "/" or another sign of an address before a word ("+older") where the link's address has ended is refused too. One that begins with a
      plain word there counts as the sentence going on.
    - A piece from a later line ("licence", "index.php/a", or "example.design/a" under a line that ends in `https://another-`) is compared
      together with the address that the page prints before it. Where none is printed there, only a piece that begins with a sign of an
      address ("/", "-", "?", "#", "&", "=", "%", "_") can be joined: it has to stand somewhere behind the link's site, up to the end of a
      part.
    - Where no link covers the address, there is nothing to compare it with, and it is joined like any other word.
- A hyphenated compound drawn with a marked space after its hyphen ("thirty- one", "boom- and- bust", "200- mile") is
  joined the same way and keeps its hyphen ("thirty-one"). A letter or digit must sit right before the hyphen and after
  the space, on one line: a hyphen with a space before it ("study - finds") separates two words, and a marked space after
  a hyphen at a line end is left to the line-end step above.
- Found in the page's content and in forms the page draws once; a word in a form drawn more than once, or a stream whose
  characters don't line up with its content, is left as printed and counted.
- The Span is cut once per text object (`lib/mcsplit.py`'s crossing cuts) and written in the language step's late pass
  like a line-end pair, with the same language cases: a word the language step tagged whole keeps its language on the
  joined Span. A word a line-end pair or a heading's spoken text (#180) already covers is left to them.
  - When a run's split is refused at one place, only the word or pair whose own place it was is taken out.
  - When a page would draw differently, its split words are tried out first, then its pairs with the split words put
    back, and only then both.
- A word in a link is joined when the link says nothing of its own, since its printed words are what is read. When a link gets an alt text
  later, or a word's text moves to another tag, only that word is taken out: the page's other words are still joined.
- A word that can't be joined (untagged, rotated, on a page rewritten from OCR, under spoken or alt text, in a link with a name, its
  pieces under different tags, a language tag over part of it, or refused at the late pass) is left as printed and
  counted by reason. `verify.py`'s `split_words` section checks every Span and counts the words found, joined and left,
  and the hyphenated compounds among them.
- Every marked space is also counted by what sits either side of it: inside a word, after a compound's hyphen, beside a
  real space (a second space between two words), after a line-end hyphen, after a dash or other punctuation, apart (a
  real gap or a line change), over printed text, or in content whose characters can't be lined up with the page. On the
  test PDFs only about two in five marked spaces are inside a word or a compound: the rest sit between words and need no
  change.
- review.md has one line: "Words split inside a line: N of M words … are given their whole spelling as spoken text",
  with the hyphenated compounds among them, the words left by reason, and how many other marked spaces sit between words.
  `APPLY_SPLITWORDS=off` turns the step off (the final listen's control file); review.md then says the step was off.
- Without this step, NVDA (in 64-bit Acrobat Reader) read the publisher's marking whole on some words and in pieces on
  others, in one paragraph, though every word was marked the same way. So the marking alone can't be relied on. With the
  step, a listen heard the words whole (#177 has the details).
- Cost, measured before the build on the most-marked test books (`runs/180-heading-spoken-text/m177/`): about 9.5% more apply
  time on one (2,221 words) and 5.5% on another, since nearly every such page is already checked for line-end
  pairs.

### Bibliography entries and the index

A book's bibliography entries are tagged `BibEntry` and its index is grouped in one `Index` (#209 (Executor: recognize Index
and Bibliography structure by shape and tag Index / BibEntry); checklist 7.x structure), on every book, by `apply.py`
`fix_backmatter()` with `lib/backmatter.py`. No AI decides it, and no text or page changes: only tags are added.
- **Where they go:** a `BibEntry` inside each entry's `P` (or `LBody`), holding what the entry held (`P > BibEntry`,
  `L > LI > LBody > BibEntry`); an `Index` under the section, page container or Document that holds the index, around its
  heading, letter headings and entries (`Index > H1 + P …`, or `Index > Art, Art …` when each page is its own container).
  An index that begins inside a section also holding the last chapter or the bibliography gets its `Index` there, around
  its own part only, and a second one around the containers after it (no more than four places; the other text stays
  where it is, outside). A part the publisher already tagged `Index` is left as it is, never nested.
  Both forms passed veraPDF's WCAG and PDF/UA-1 profiles on a test file (handoff/209-index-bib-and-211-ai-lang/01 §1.2).
- **Found two ways.** By the publisher's style names mapped to `P` (`BIB`, `BIBUL`, `dev_pbib`; `IX`, `IXA`, `index`,
  `dev_p.index`), confirmed by the entries' shape; chapter-end "Works Cited" sections count too. Otherwise by a heading
  ("Bibliography", "References", "Works Cited", "Index", "Index to Loanwords", …) and the shape of what follows it: a
  bibliography needs at least 4 entries, 35% of them with a year (old-style figures in the Private Use Area read as digits),
  a repeat-author dash or a publisher, and entries 800 characters long at most (median); a shorter one counts only under a
  heading that reads exactly "Works Cited", "References" or "Bibliography", with every entry a citation that lines up (a
  chapter's two or three works cited); an index needs at least 8 entries,
  30% of them with page numbers or "See", 160 characters long at most (mean). A number after a text's code in brackets
  ("(C1) 345, (H2) 12.3") counts as a page number (#227); the code must hold a letter, so "12 (10) 345" doesn't.
- **Refused, nothing tagged in that section:** an index heading in the first 15% of pages, or any heading on the work
  order's contents pages (a contents line such as "Index: Tools to Use xv"; a chapter-end "Works Cited" early in the book
  still counts), too few entries, too little of the shape, prose-length paragraphs
  under "References", entries that don't line up with the printed ones (below), an index that shares a container other
  than a section with other text, or an entry whose content can't move. Each refusal
  is listed with its reason in `record.json`'s `apply.backmatter.refused`. An entry with spoken or alternate text, or with
  fewer than 3 letters (a lone year or page number the auto-tagger cut off), is left as it is.
- Headings are read with spaces from gaps, and with spaces optional ("IndextoLoanwords" when each word is its own run). A
  paragraph or heading tag that reads like a heading with a page number beside it ("336 Works Cited", "422 Index" tagged
  `H1` by an auto-tagger) is a running head: never a heading and never an entry, so it neither splits the section nor gets
  a `BibEntry`.
- **Running heads an auto-tagger split in two.** On scanned books the auto-tagger may keep each page's running head as a
  heading ("INDEX") and its page number as a heading of its own ("1737"). Inside a section, the section's own heading
  repeated on a later page continues the section (also shortened: "Bibliography" over a "Selected Bibliography"; and when
  the section is refused, those repeats never start a section of their own), and a heading that holds only numbers (a page number, OCR'd "18 13", or
  page references "459,480-485") never ends one; inside an index, neither does an entry tagged as a heading ("ambigua, 8,
  811": a comma, then a number at the end), nor a short heading with a number at the top of a page, above its entries,
  when the index goes on below it (an OCR'd running head such as "ln~x 418"), nor any other heading when the index's own
  heading repeats by the end of the next page with entries holding page references on the way (a main entry such as
  "Tree" tagged as a heading). That repeat may also be a running head with its page number ("102 INDEX") atop the
  heading's page or the next, though such running heads are otherwise left out. So one printed index is one `Index`, not one per page (a 511-page book of the
  #209 testing ground: 80 before, 1 now). A chapter-end "Works Cited" repeated after the next chapter is still its own
  section: that chapter's title ends the first one, and a chapter number left at its end is not kept in it. A
  bibliography's heading repeated continues it only at the top of the page right after its last entry; and a
  bibliography ends before three entries in a row that don't read as part of a list (`cites_like`), unless the list goes
  on after them: at least half of the next 12 paragraphs read as its entries (with fewer than 6 left to look at, it
  ends) (#227: a long list with a few unusual entries was cut short there). Two things always end it, whatever follows: the title of the next part
  of the book ("Chapter 3 …", "Part II", "Appendix", "Glossary": `closes_list`; with a closing period only when it is the label and its number alone,
  "CHAPTER III.", and the paragraph before it ends its sentence), so the next chapter's own references
  are never taken into this list, and three full paragraphs of prose in a row. One or two full paragraphs of prose
  inside the list (an introduction to one of its parts), and paragraphs that only list people (three names or
  more, with nothing else up to the next subheading), stay paragraphs: they are left out of the `BibEntry` tags and of the rebuild below, and recorded (`left_out`, with the
  page, the opening text and `prose` or `names`). A paragraph that sets a year as a citation does is no such prose: between marks, in a range, or after its place and a
  colon ("Honolulu, 1902.", "1933-1968", "(Hilo: 1933)", #227). An entry reads as
  one when it opens as an entry does: its author, a name in Unicode letters (with an optional ʻokina or particle such as
  "de", "von", "al-") then an initial or a given name ("Smith, J.", "ʻĪʻī, John Papa.", "Ōta, Kenji.", "de Certeau,
  Michel.", "Hawaii State Archives, Honolulu."; never "However, the …" or "Thus, Hawaii was …"), two names ("Smith and
  Jones,"), an author in East Asian order with CJK characters ("Wang Guowei 王國維. 1920.", "王國維. 1920."), a corporate
  author ending in a period before a year ("United States Department of Agriculture. 1950."), a repeated author's dash,
  a work led by its year, a year alone, or a list label; or when it is a short piece
  of one (200 characters at most: an auto-tagger's turnover line, "Honolulu: University of Hawaiʻi Press.", or a
  journal's volume and pages such as "22:249-270": an OCR layer may put a work's year, title and pages in paragraphs of
  their own) with a year, a publisher or a citation's words, or a longer merged paragraph (up to 1,200 characters: an
  auto-tagger's paragraph joining a turnover line with the next entries) carrying publisher or journal structure
  (`CITE` or `VOL_PAGES`), with no in-text citation ("Linnekin (1990: 45)",
  "(Merry 2000: 112)") and no prose verb ("was annexed"). A bare year or citation's words inside running prose never count, so an
  author-date book's next chapter, whose paragraphs cite sources, does not keep the list going. A paragraph that reads
  as the next chapter's title ends the list at once: "Chapter 3 …", "Part II", or a short line with no closing period,
  balanced parentheses and a title ending that opens no entry and is followed by a paragraph that reads as prose (an in-text citation, a prose verb, or a
  paragraph over 200 characters that does not open as an entry; a subheading inside the list such as "Hawaiian-Language
  Sources" or "Primary Sources" has entries after it, not prose). So when an auto-tagger leaves the next chapter's title a paragraph, that
  chapter's body is never taken into the list above it. Inside a bibliography, a heading that is part of its entries never ends it: an
  author's name with initials, also after the page's running head ("Frey, R.", "Cresson, E.T., Jr.", "Bibliography 705
  Basden, E. B."), or a piece of a citation ("833: 1-2.").
- **Section ends checked on the surveyor's testing ground (tg209b, seven faults).** A running head with its page number
  and a period first ("352. Index") is a running head too, so it doesn't split the index. Inside an index, a heading that
  holds only page references with a note number ("435 (n. 36)", an entry's last line) never ends it. An OCR'd index heading one letter off
  ("Indi ex", "lndex": five or six letters, one edit from "index", with no digits and hardly anything else) is the
  index's heading, and repeats of it continue the section; a turnover line of page references that holds the word
  ("442, 444; index, 342, 387") is not. An index named with a qualifier ("Systematic Index", "Name and Subject Index": a qualifier from a fixed list, so
  "Consumer Price Index" is none) is found like any other. Inside a bibliography, a heading at the top of a page that reads as the book's running head with its
  page number ("444 Harbor Light and …") doesn't end the list when citations led by an author follow it. A
  colophon or "Production Notes" whose title an OCR layer prefixed with a stray digit or ornament ("0 Production Notes")
  still ends an index. A heading between an index's own heading and its first entry, on the same page, with entries
  below that read as index entries, is a credit line or subtitle ("PREPARED BY …" tagged `H2` under an "Index" set as a
  paragraph), never the index's end.
- **Where the back matter ends.** A title of what follows it ends a section, as a heading of any level or as a short
  paragraph at the top of its page: "About the Author(s)", "Contributors" ("Notes on Contributors"), "Colophon",
  "Production Note", "Other Books in the Series", or a publisher's series list ("… Monograph Series"). Without it, an index at the end of a book
  took in the author's note and the series list after it. Inside an index such a title ends it only when no page
  references follow on the rest of its page (or, at a page's end, in the first five entries of the next): an index entry
  such as "… Reprint Series" or "Contributors" at the top of a page is an entry, not the index's end. A heading-like line that ends on a small word ("Index of all
  Grants Issued by the", the first line of a title in an index of titles) is not a heading, so it never starts a second
  index.
- **Entries must line up with the printed ones.** A bibliography's hanging indent shows where each entry begins: a line at
  the column's left margin starts one, an indented line continues it (with two indent steps, as in an author-date list,
  both continue it; a list item's label is read with its body, so a number on the margin starts the item). Each
  paragraph is checked against that: it must
  begin at the margin, hold no additional line at the margin, and the next paragraph must begin at the margin too. Only such
  paragraphs get a `BibEntry`, so none ever holds part of an entry, or the end of one and the start of the next. An entry over 1,200 characters is read as
  prose and gets none. In an author-date list an author's works are one entry, so there the longest work is measured, not the whole
  block, when every line that starts a work begins with a year and every work reads as a citation; otherwise the whole block is. When fewer
  than 90% line up (common on auto-tagged intakes, whose paragraphs follow the lines rather than the entries), the whole
  section is refused (`entries_not_aligned`, with the counts). Trailing paragraphs that don't hang, or that read as a
  contributor's note ("… is a professor of …", "Name, PhD, …"), are left out of the section; when that leaves fewer than
  four entries of what were four or more citations (a numbered list whose items don't hang; a paragraph left out counts
  as a citation only when it opens with an author and a comma, or the repeated author's dash, so contributors' notes
  never do), the section is refused (`entries_not_aligned`), not taken as a short one. A bibliography set with its
  first lines indented, or with no indent at all, can't be read this way and is refused. A short line between two
  entries with no digit and no closing period, after an entry that ends with a period ("Published Sources cited in
  Western languages"), is a subheading, whatever its indent: it is left out of the check, never wrapped, and the entry
  above it counts as complete.
- **Entries rebuilt from the lines.** When the paragraphs don't follow the printed entries (a bibliography refused
  `entries_not_aligned`, or an index whose paragraphs each hold many entries: an auto-tagger's), the section's lines are
  read from its characters, column by column (a strip of 8 points or more between two columns that no character covers, or that only a running head or page number crosses: at most one line, or 3% of the page's, the page's top and foot lines (a heading over both columns, a page number under them) not counted; a line set across the gutter stays one line, in the column where it starts; a part of a page set in two columns under a part over the full width is read one column at a time too, #227): a
  bibliography entry starts at a line on its column's margin and runs through the lines indented under it; an index
  main entry starts on the margin, a subentry one indent step in, and turnover lines a further step (with a single
  step, an indented line after one that ends on a page reference is a subentry, else a turnover). A scanned page column
  set at a slant (its left edges drifting down the page) is measured along its slope: the slope, up to 3 points per 100,
  that brings at least 3 more of its lines onto one margin than the column as it is. Each printed entry
  then becomes one paragraph of its own (main entries and subentries alike, all under the one `Index`), at the place of
  the paragraph it starts in, with the marked content moved, never changed (a run, annotation or tag with no page of its
  own, moved under a paragraph set on another page, is given its page); a paragraph left empty is removed, and the
  section is tagged as any other. A short line between entries with no closing period is a subheading: a paragraph of
  its own, never wrapped. A line at the very top or foot of a page that reads, spaces left out, as the running head's words ("INDEX", "604 SUBJECT INDEX") or as a page number alone, kept as text inside the section, is a paragraph of its own too, never part of an entry; an entry carried over the page goes on past it, and an index entry's next subentry below it starts its own paragraph (#227). A note under a column of a hanging-indent bibliography ("* An asterisk marks …") is one paragraph of its own too, all its lines together: its first line opens with a mark (*, †, ‡, or • as OCR reads some) and is indented, its other lines stand on the margin, and it is set below more space than its own lines have. An entry led by the same mark starts on the margin and stays an entry, and lines that name a publisher or a journal are never such a note (#227). A note without a mark, all its lines set in, is a paragraph of its own when it reads as prose, comes after a finished entry and stands below clearly more space than the entries' lines have. Each further paragraph under it has to read as prose too: a publisher's line with its date there is an entry of its own. In a list where such remarks belong to the entries (an annotated bibliography), they stay in them. A note at the very top of a column, where no space above it can be measured, and one in an author-date list stay with the entry above. An author-date list (the author on the margin, each work one step in and led by its year, its
  turnovers a step further) is read as one entry per author, each work staying with its author as printed (an author's name printed over two or more lines on the margin is one author, #227); there the
  12-line limit applies to each work. In a hanging-indent list whose repeated author's works sit a step further in than
  the turnovers, their dash drawn as a rule or not read by the OCR, a line there that opens with a year ("(1956),",
  "1969d.", "trans. (1967)") starts an entry and counts as lined up; so does an indented line that opens with the lost
  dash's period ('. "The Dynamics of …"', at any step; an ellipsis doesn't count). Two underscores count as the repeated author's dash only
  before a period, a comma or a colon ("__ .", #227), since two underscores alone can be a blank to fill in. In a hanging-indent list with two indent steps
  where more lines sit at the second (the turnovers, with a list set less deeply in elsewhere in the section), the
  second step is the turnovers': its lines line up and continue their entry, year-led or not. When the authors' names are tagged as headings, a line left of the years' column
  is an author's name, a paragraph of its own, never wrapped, and each work (its year's line and the lines under it) is
  an entry. A page whose content order goes back up the page (an OCR layer written column by column), or goes back to a column after a later one (a layer that alternates between the columns a few lines at a time), is read top to
  bottom, and a line's runs left to right (`visual_pages` in the record); a rebuilt entry's runs are held in that printed order, so a year the layer wrote after its line's text leads its entry, and the entries that start on such a page stand in its printed order, the left column's before the right one's (#227). A label the auto-tagger left in a list item with no body is read as text like any paragraph. In a numbered list ("(1)", "12.") only a numbered line starts an entry, so turnovers
  set flush left stay with theirs. A list the auto-tagger made inside the section (years as labels, items cutting across
  the entries) is taken apart into the rebuilt paragraphs, with any list nested in it, and its emptied list, item, label
  and body tags removed, only when every item lies inside the section (or after its last paragraph: those entries are
  then taken in, and must be in the section planned again; an item set apart as prose or names is read with the others, since it may be a piece of an entry, and
  what still reads so once its lines are together stays a plain paragraph, recorded in `left_out`; a note whose lines stand on the entries' margin is put together again, never cut at them, #227), the items hold only labels and bodies, nothing in it carries
  spoken text, alt text, an ID a table's header cells name, or a second language, and every part of it moves (else the section stays as it was, the
  reason recorded: `list_items`, `list_shape`, `list_spoken_text`, `list_languages`, `list_outside_section`,
  `list_cannot_move`). A list the work order flattened (its list and item tags made `Div`, its labels `Span`) is read
  as the list it was and taken apart the same way, so a label's text moves with its entry; one that doesn't qualify
  is rebuilt paragraph by paragraph, as before, and refuses nothing. Before anything is written: every run that moves and is drawn inside a form must have a form whose tag-tree index entry can be set (a form drawn from one place, with `/StructParents`), as every other move checks (else `stm_refusal`, nothing moved); at least 90% of the lines must sit on the margin or an indent
  step, an entry read longer than 12 lines (45 in an index, where a run-in entry may fill a column; its lines misread) keeps its old paragraphs and counts against the 10% below,
  and the book is planned again with the rebuilt paragraphs in place, which must
  then take the section (the same count, signal and length tests as any section; a rebuilt paragraph counts as lined up,
  since the read placed it) and tag every rebuilt entry (in a bibliography: give each a `BibEntry`; a work named by its title alone just above the first citation, "Atlas of the Islands.", is one too when it was read from the lines, closes with a period and holds no prose, #227). Two exceptions: a
  paragraph after the section's last entry that reads as a contributor's note stays a plain paragraph, and a few entries
  the re-plan leaves untagged (a year alone, a subheading read as an entry) stay plain paragraphs too, counted with the
  entries not moved under the same 10% and recorded (`not_tagged`, `not_tagged_entries` with why). An entry whose run also holds part of
  another entry keeps its old paragraph, with that other entry; past 10% of the entries, nothing is written. What was
  rebuilt is listed in `record.json`'s `apply.backmatter.rebuilt` (paragraphs before, entries after, lines, the share that
  fit, entries not moved, lists taken apart, `layout: author-date`); a rebuild tried and refused adds `rebuild` (its reason) to the section's refusal; `section_cut` lists the first entries left untagged (a section written lists all of them, `not_tagged_entries`), each with why: `outside_section`, `too_short` (under 3 letters), `too_long` (over 1,200 characters), `before_first_citation` or `not_lined_up`.
  `APPLY_BACKMATTER_REBUILD=off` leaves the paragraphs as they are. `verify.py` reads each rebuilt section again from
  the result's own characters and tag tree (the page's own content and every form XObject's, as most collection books
  and OCRmyPDF's layer draw their text in one), from the first entry tag to the last: every printed entry must sit wholly in
  one entry tag, no tag may hold two, and no run may be held twice. apply's record is not taken on trust: it lists every
  entry not moved (`cannot_move_entries`) and every entry the re-plan left untagged (`not_tagged_entries`), each with
  its page and opening text, and each entry verify finds in no entry tag must match one of them by page and opening
  text; no more than 10% of the entries verify reads may be loose; and an entry tag whose runs give no characters, or
  a section whose entry tags give no printed entry at all, is a problem (a reading blind spot). Each failure is a
  back-matter problem. A record written before those lists is checked by count only.
- It runs after every Span is written (language tags, line-end pairs, split words, spoken text), so those stay inside the
  entry, now under its `BibEntry`. `verify.py`'s `backmatter` section counts the `BibEntry` and `Index` tags and checks
  where each sits (for information: not one of the five safety checks); it compares its counts with apply's only when the
  original held no `BibEntry` or `Index` tags of its own. `APPLY_BACKMATTER=off` turns the step off.

### Contents pages built from their printed lines

The work order's `toc` turns whole tags into contents entries. An auto-tagger often puts many printed entries into one list item or
paragraph, so those tags can't become one entry each. The executor therefore reads each contents page from its printed lines and
builds the tags again (`lib/contents.py`, `fix_contents()`, #227). It runs just before the bibliography step.

- **Which pages:** those the work order names (`toc_pages`, `toc.pages`). A page left out between two of them is built too, when its
  page numbers carry on from the page before to the page after.
- **How an entry is read:** a printed line ends (on some pages, starts) with its page number. A title over several lines, and an
  author's name under it, go with the entry. A line without a page number is an item of its own, such as a part title. When a page has
  at least 5 of those and at least 80% of them each stand above exactly one entry (a country above its author), each joins the entry
  below it. When titles there have a number of their own ("12. …"), such a line joins the entry below only when it clearly stands nearer
  to it than to the entry above. Otherwise it stays an item of its own, listed for a person.
  - A name in small type goes with the title above it when at least half of the page's entries have such a line and it clearly stands nearer to that
    title than to the next one. On a page where that can't be told, two names of the same size and place before it settle it,
    unless it stands as near to the next title (it may be a group's title). A single small line between two entries, such as a group's
    title, stays an item of its own.
  - A line joined to the entry above by a narrow margin (the white space above it is more than 85% of the space below) is marked, and
    review.md lists it with its entry: a group's title could stand there. This holds for small type and for lines of the entry's size.
  - A page number printed a few points higher or lower than its title belongs to that title.
  - Two printed lines can stand so close that their heights overlap in the scan's text. They are read as two lines when letters of one stand
    over letters of the other and their heights differ by at least a quarter of a line. Below that, it is one line drawn twice for bold.
  - "CHAPTER 3 …" (also appendix, lesson or unit) without a page number goes on in the next line when that line has one and stands clearly
    nearer than the line above. This applies only on a page with at least 3 such labels, most of them with one page number each.
  - A second line that opens with one initial ("… by Ann" and "B. Hill 12") goes on from a title with a number of its own when that
    title fills its line. With other lettered lines before the next numbered title, or "II." after "I.", the letters are parts and stay apart.
  - A part's title in mixed case ("Part Two: …") never goes on into a line in capitals.
  - On a page where the numbers come first, many of them may rise by one (one-page poems): it is read as contents when no line ends in a
    number and at least 3 steps, and a fifth of them, aren't one. A numbered list isn't.
  - A name that opens with two or three initials ("A. B. Marsh") goes with the title above it when at least 2 names higher on the page
    start at the same place. With one initial it can't be told from a lettered group title ("B. History"), so it stays an item of its own
    unless its title has a label or number of its own.
  - A line above two entries in lower case, each with its page number and both set in from it, is a group's title. When it ends in an
    open word or a comma ("Letters from the islands of"), it goes on in the next line.
  - A part's or chapter's title in capitals is recognized also when OCR misread its number ("PART n" for "PART II").
- **What is written:** `TOC > TOCI > Reference`. The marked content is moved into the new tags and never changed, so the text and the
  page look the same. A language on the old tags is kept, and a `Link` moves whole. No link is added. Contents that go on from one page to
  the next share one `TOC` when nothing stands between them. An entry printed over a page break gives two items.
- **Reading order in an entry:** printed order, with the page number after the whole title when the title goes on in the next line. A
  number moves whole or not at all: when its first digit shares a piece of text with the title, it is read where its line ends. An
  author's name under the title is read before the number too, and `verify.py` doesn't count that step back up as a reading-order jump.
- **Left alone:** a publisher's own `TOC`, and a `TOC` the `toc` operation made when each of its items holds one entry.
- **Refused, and left as it was,** when any of these holds:
  - the page is in the index or the notes, or its own heading names an index, a bibliography or notes
  - its entries stand side by side, or read as an index, a bibliography, notes or running text
  - two of its printed lines overlap, and a line would still hold words of both
  - fewer than 3 entries have a page number (2 on a page that goes on from a built one), or fewer than half of the items do
  - too many page numbers can't be read, or they go back too often
  - a tag there, or one around it, has its own spoken text (`/ActualText`, `/Alt` or `/E`)
  - an entry is in two languages, or would move under a tag with another language
  - a tag also holds a table, a figure, or text of a page that isn't built, or one piece of text holds parts of two entries
  - a bookmark, a destination or another tag points at a tag that would go
  - the text is drawn inside a form and can't move
  - the work order names more than 25 pages, or in a book of 20 pages or more, over 10 pages and more than a quarter of the book

A list of names with rising amounts has the same shape as a contents page and can't be told apart. That is why only the pages above are
read.

review.md lists every page under "Contents Pages Read from Their Printed Lines": the entries built, each item without a page number,
each page number that couldn't be read, each line joined to the entry above by a narrow margin, and the reason for each page left as it was. A person can find a wrongly read entry there. The
list isn't counted. A refused page that should have contents tags is counted once, under "Structure to check" or in the AI's own item.

`verify.py` reads each built page again from the finished PDF: each entry must stand in one item, and each item must hold one entry
(`structure_rules.built`). It uses the same reader, so this shows the tags were written as planned, not that the reading is right. The
check for items that hold several entries (below) reads the built pages in its own way.

`APPLY_CONTENTS=off` turns the step off. The review page's previews are made before this step, so they don't show it.

### Headings named by the contents page

A typewritten book sets its headings in the size and weight of its text. The auto-tagger makes them paragraphs, and the AI is given no
line to choose. The contents page still names each heading and its page. In a book tagged at intake, the executor uses the entries it
just built to find them (`lib/contentsheads.py`, `fix_contents_heads()`, #227). A publisher's own tags are never changed by this step.

- **Which line:** a paragraph of at most 200 characters that is the entry's title, on the page that the entry's number points to. A number
  or label may stand before the title ("III. The Tides"), but no other words. An OCR slip in a title of 8 letters or more is allowed;
  its digits must agree.
- **Never the title of a table, figure or map:** every entry under a title such as "List of Tables", "Figures" or "Maps and Illustrations" is
  left out, on that page and the pages after it, until a page opens with "Contents" again, or "Contents" stands further down a page and the
  page numbers start again below it. On a contents page that also names chapters, such a line counts as a list's title only when the page
  numbers start again below it. A "Contents" at the top of a page, also under the page's own number, is a running head when the page before
  had one too, and doesn't end the list.
  **Known gaps:** chapters that follow a list on the same page with no title such as "Contents" between them get no heading, because nothing
  on the page tells them from the list's entries. Chapters below a page's first line such as "Maps 245" get none either, because such a line
  is always read as a list's title. An entry that opens with a word such as "Table",
  "Figure" or "Map" is left out anywhere, and so is a line numbered like a caption ("Table 4", "Figure C-3", "Table II"). A chapter with a
  title such as "Table Manners" therefore gets no heading from this step. One that is a heading already stays one.
- **Which page:** at least 3 titles must agree on how far the printed page numbers stand from the PDF's, and no other distance may have as
  many. Otherwise nothing is changed. Only entries with an Arabic page number are looked for.
- **A title without a page number** (a part's title) counts only when it stands directly above the title of the entry after it, with nothing
  between them. Anywhere else it could be a table's title.
- **Never a running head:** a line that opens its page is left when a page up to 4 away opens with the same words, or when at least 8 hidden
  running heads stand at its height.
- **The level:** that of the entries beside it that are headings already. Otherwise an entry at the left edge gets the level most such
  entries have (H2 when none has one), and an entry set in from the left edge gets one level below the entry it belongs to. Numbered parts under a title
  without a page number belong to that title. Edges are compared within one contents page.
- **Numbered entries:** entries of one series (I, II, III …) start at one place, that of the one furthest left. When the numerals are lined up on
  the right, "I." is printed further in than "VIII.", but it is a chapter like the others.
- **When the place doesn't tell the level**, the title stays a paragraph and is listed: every entry of a contents page with centered titles, a
  misread numeral that starts among the others, and an entry without a number (such as "Bibliography") that comes after the last chapter and
  starts in line with the chapters' titles, unless earlier chapters have entries there too.
- **Never a new H1, and never a skipped level.** When the level can't be told, the title stays a paragraph and is listed.
- **What the AI or a person decided stands:** a tag whose type the work order sets, by itself or by its style; a change a person turned down;
  and a paragraph inside a list, a table, a quotation or a note, or with spoken text of its own. A list the work order took apart
  (`flatten`) was judged to be no list, so its line can still become a heading.

Bookmarks the executor made from the headings are made again with the new ones. A file's own bookmarks stay as they are.

review.md names every added heading, with its page and level, under "Headings Added from the Contents Page", for a person to check. The titles left as paragraphs because of their level are listed there too. (`contents_heads` in the log and
the record: `made`, `level`, `already` for the entries that have a heading, and `offset`.) `APPLY_CONTENTS_HEADS=off` turns the step off.

The step runs after the work order, so the first review doesn't show these headings. "Deferred" gives them one row per book, and
"Review again" shows each with its page, under ["Headings Set by a Rule"](review-page.md#headings-set-by-a-rule). A person's choice there goes into the
work order's `rule_headings` (`id`, `step`, `obj` when the tag comes from the file, `page`, `text`, `at`, `type` P or H1 to H6, `by`,
`on`). The executor carries it out after this step and after the one for
[second top-level headings](#second-top-level-headings), so the levels the rules give to other headings don't change. The heading then leaves
`made` or `level` and stands in the log's `rule_headings` (`done`). A choice about a heading that the rule didn't add this time changes nothing and is
listed with its reason (`left`). When the tag's number has changed, a choice goes to a heading only when its page and its words are the same,
and, where the same words stand more than once, its place on the page. The log's `headings` lists every heading of the result in reading
order (`page`, `text`, `level`, and for a rule's own `row` and `rule`). The AI can't give `rule_headings`: they are dropped from its answer.

### Lines a person makes headings

"Lines That Look Like Headings" on the review page (#227) lets a person make a whole group of lines headings in one step. The choice goes
into the work order's `heading_groups`, one entry per group: `id`, `level` (H1 to H6), `lines` and `left`, the lines of the group that
the person did not choose. Every line has `obj`, `page`, `text`, `y` (its height on the page), `of` (how often its words stand on that page), and the name and the day of the
person who decided it (`by`, `on`). A heading in the same paragraph as its text also has `cut: "between"`; its `obj` is the paragraph's.

The executor changes the type of each line's tag after `retype` and before the headings added by rule, so those rules see the new
headings. It changes nothing else: no text, no page and no order. A line whose tag is gone by then, whose words, height or
number on the page are not those of the line that was chosen, or that stands in a table that a person approved, is left as it is and listed with its reason.

**A heading in the same paragraph as its text** gets a tag of its own, directly before the paragraph. The first of the paragraph's parts move
into it (runs of text, and tags such as Span or Link whole), with the paragraph's language. The paragraph keeps its number and the rest. The
executor tests at that moment, after merged paragraphs and corrections, that these parts still are the first ones and hold the same
printed words at the same height, and that text follows. It refuses, and lists the line with its reason, when:
- the paragraph stands in a table, a list, a note, the contents list, a caption, a link, a bibliography entry or the index
- spoken text covers the heading and the text together, or another decision gave the paragraph another tag
- the text is drawn in a form object whose index entry can't be changed

Later steps see the new heading: the levels, the bookmarks, the notes and the bibliography. The list of headings (`headings` in the log) names it
by the paragraph's number, so that a later review finds it.

The log and the record have `heading_groups` (`done`, with what each line was before when it was a
heading, and `left`). review.md names the number of lines, the level, the first and the last line, and who decided.

A level that the AI gave to such a line gives way to the person's. A level that a person gave on a card, or under "Headings Set by a Rule",
does not: the page asks for one of the two to be taken back. The AI can't give `heading_groups`: they are dropped from its answer.

### Endnotes built from their printed lines

An auto-tagger has no tag for a note. It gives a scanned book's endnotes as lists whose items cut across the printed notes, or as
paragraphs, so the work order's `notes` finds no note style to retype. The executor therefore reads the notes from their printed lines
and gives each one a `Note` tag (`lib/notelines.py`, `fix_note_lines()`, #227). It runs after the contents pages and before the
bibliography step.

- **Which pages:** the range the work order names (`sections.notes_pages`), only in a PDF that intake tagged. A publisher's own tags
  are left to `notes`. A page already built as contents is left out. The executor then [follows the count past the range](#notes-past-the-range), and looks for
  [the notes at the ends of chapters](#endnotes-at-the-ends-of-chapters) on the other pages, or on all of them when there is no range.
- **How a note is read:** a printed line opens with the note's number, one more than the last or 1 again for a new chapter, where the
  page's other note numbers stand. "9a." after note 9 is a note of its own. A number OCR misread ("I." for 1) is recognized as the one
  expected; the text stays as it is.
- **The last note** is read past the last page of notes, up to 12 pages, so that it isn't cut off. Numbered notes that start after it
  and could not be built are counted for a person and not tagged.
- **What is written:** one `Note` for each printed note, with a `P` inside for each paragraph when it has several. Each gets a unique
  ID. The marked content is moved whole and never changed, so the text and the page look the same. A language on the old tags is
  kept. Subheadings and other lines stay outside the notes, as paragraphs. The note number in the book's text isn't linked to its note.
- **What isn't touched:** a list or paragraph that holds no line of a built note keeps its tags. The range can be too wide, so tables,
  lists and entries before the first note or after the last one also keep their order. Only what is printed among the notes, such as a
  subheading, is put in printed order with them.
- **Left as ordinary text:** a note whose beginning or end can't be read clearly. Examples are a number missing after it, a later line
  that opens with its own number, or a piece of text it shares with the note beside it. So is a note whose parts are in different
  languages, whether its own tags say so or the ones around them (a container for each page).
- **Refused, and left as it was,** when any of these holds:
  - there are fewer than 5 numbered notes, or more than 10% of the notes can't be told apart
  - other text stands before the first note (up to 12 lines under a "Notes" heading are taken as an introduction), or makes up more
    than a quarter of the lines from there on
  - the pages already have `Note` tags
  - a paragraph or list there has its own spoken text (`/ActualText`, `/Alt` or `/E`); spoken text on words inside a note moves with it
  - a list there is in two languages, also holds text of a page after the range, or can't be taken apart
  - the tags stand in different parts of the document
  - a bookmark, a destination or another tag points at a tag that would go. A list after the notes that says it goes on from one of
    their lists (`/ContinuedFrom`) doesn't count: that attribute is taken off it
  - the text is drawn in a way that can't be moved safely

review.md lists the section under "Endnotes Read from Their Printed Lines": how many notes were built, each one left as ordinary text
with its first words, the numbered notes after the range, each place `verify.py` could not confirm, or the reason nothing was built.
It also lists a page in the range that is printed after the first note but has text tagged before it (`tagged_early`). The step reads
pages in tag order, so it takes that page as standing before the notes: any notes on it stay as they were, and nothing is moved.
The pages it gives are those the built notes start on, since the work order's range can begin pages before them. The list isn't
counted. What is left for a person is counted once, in the row
["Endnotes built from their printed lines"](#the-pipelines-own-structure-checks). One reason for that row is that no "Notes" heading was
found. "Notes and References", "References and Notes", "Notes and Sources" and "Chapter Notes" count as one.

A note left as text is named by the first 80 characters of the paragraph it stands in (`whole` in `unsure`), so that a next chapter's
title in the same paragraph can be seen in the report. `starts` holds the first characters of the note's own first line.

`verify.py` reads the notes again from the finished PDF: each printed note must stand in one `Note`, and each `Note` must hold one
printed note (`note_lines`). It uses the same reader, so this shows the tags were written as planned, not that the reading is right. A
second count doesn't depend on the run of the numbers: a page where at least 3 more lines open with a number than notes start is listed.

#### Notes past the range

The range the AI names can end a few pages early, or take in the bibliography that follows (`_nl_reach()` in `lib/apply_notes.py`, `reach()` in
`lib/notelines.py`, #227). The named pages are read first, as above. Then the count is followed line by line, with no limit on pages:

- **It goes on** while each number is one more than the last. A count that starts again at 1 goes on only under a chapter's name
  ("Chapter 2", a title from the contents page, or a level 1 or 2 heading that stands once in the book). On a page with "Notes" as its
  running head it also goes on under another title or none, when what follows stands, looks and cites like the notes: a numbered list
  that begins there is no note. The start of the index the AI gave is no limit, since it can be too early.
- **It ends** at a bibliography's or an index's heading, at the title of an appendix, a glossary, a list of abbreviations or a chronology, at any other heading, at text that belongs to no note, a count that starts again under
  no such name, a page whose numbers stand or look different from the notes before, or more than a page without a note. Without any title it ends at five or more numbered pieces that cite nothing, when at least 80% of the notes do, or that open
  with an author's name as a bibliography's entries do, when at most 20% of the notes do. What the last note took in after a gap is not its own. The notes can end in the
  middle of a page. A note there that runs on over more than two more pages ends it too: it is a list that opens with a number.
- **Inside the named range** only a bibliography's or an index's heading ends the notes, and not when a chapter's notes from 1 follow it there. Other headings and new
  counts are common among a book's notes, so they end nothing on the pages the AI named.
- **Nothing is lost:** the longer reading is used only when all the checks above hold for it, every note the named pages gave alone is still built, and at
  most 10% of the added notes stay ordinary text. Otherwise the notes up to the last chapter's end before it are tried, and then the named
  pages alone. The notes left are counted for a person, with their pages.
- **Links** in the added notes, and links that lead to them, are described like those of the named pages ("Note 17: back to the reference in the
  text"; `read_on.links` counts them).
- **What is said:** review.md names the added pages, for a person to check that they hold the book's notes, or the heading the
  notes were taken to end at. `apply.note_lines` holds the AI's range (`named`), the pages used (`pages`), what was added (`read_on`),
  and where and why the notes end (`stopped`).

**A line a person kept readable** ([`keep_lines`](#text-rules)) between two lines of one note is no part of the note, in the range and at the ends of
chapters: the note is joined without it, and the line keeps a tag of its own right after the note. `verify.py` reads the notes
the same way. It passes over such a line only when the whole printed line has the words and the height of the person's choice, shares its text runs with
nothing else and is in no note. Any other text between two parts of a note is still listed as "a printed note split over two tags".

What this doesn't do: a numbered list that stands under a chapter's name, in the place and size of the notes, looks like that chapter's notes and
is tagged as such; its pages are among those review.md names. `APPLY_NOTES_REACH=off` turns this part off, with the search for notes at the ends of chapters outside the range.

`APPLY_NOTE_LINES=off` turns the whole step off. The review page's previews are made before this step, so they don't show it.

### Endnotes at the ends of chapters

Some books print each chapter's notes at the end of that chapter, so there is no one range for the work order to name. The
executor looks for these sections itself, on every page outside the range the work order names, if any, in a PDF that intake tagged (`_nl_chapters()` in
`lib/apply_notes.py`, `chapter_end()` in `lib/notelines.py`, #227). The reading, the tags written and the reasons for leaving a note or refusing
a section are those of the step above, with these differences.

- **Where a section begins:** at a line, tagged as a heading or a paragraph of its own, that reads only "Notes", "Endnotes", "Notes to
  Chapter 3", "Notes and References" or the like. A table's "Note: …" isn't one. Contents and index pages are left out,
  and so are the pages of the range. Notes that run on into that range are left as they were and listed.
- **Where it ends:** at the next heading, a title such as "Bibliography", or the end of the book. The heading that ends it must be a
  chapter's: level 1 or 2, a back-matter title, one with "Chapter 2", "Part Two" or "Appendix C" printed above it, or one that itself
  opens with "Chapter" or "Appendix" and a number or letter. A label that was [joined to the heading automatically](#chapter-labels-joined-automatically)
  counts as one printed above it, so "Part Two" does too, but a subheading of its own such as "Part 1: Methods" doesn't. Such a line doesn't count when it also stands, in the same or other capitals, on another page that was read
  (from the "Notes" heading to at least two pages past the end): it is then a running head. A label printed on two lines, "PART" above
  "II", is the same label as "PART II" there. A chapter title that got no heading tag also
  counts when the chapter's number stands alone at the top of the page over a title in capitals, unless the text under it opens with a
  small letter: the last note then goes on there, under a running head. Any other smaller heading means the notes may stand in the middle
  of a chapter, and the section is left as it was.
- **What doesn't end it:** "Notes" repeated at the top of a later page, and a subheading with the count going on right below it.
- **The count** must begin at 1. The "Notes" heading and a count from 1 tell the notes from an ordinary list, so one note is enough.
- **Text around the notes:** text between the heading and note 1 stays a paragraph, whatever its length. More than 200 characters after the
  last note, or a table before the next heading, refuses the section.
- **Notes that can't be told apart:** 10% of a section's notes, as above, but one is always allowed in 5 notes or more, and two in 12 or
  more. A number missing from the text counts as two: its own note, and the note above that holds its lines.
- **"(2)" at the start of a line,** away from where the numbers stand, is a point inside a note. When most of the section's notes are
  numbered in parentheses or brackets, it may be the next note: the note above can't then be told apart, and when that is the section's
  last note, the section is left as it was and listed.
- **The last note:** no next number shows where it ends, so three things are listed for a person: a short mark that may be the next note's
  number, misread ("II." for 11), which then stays ordinary text; text the last note took in that had a tag of its own; and the pages
  where the count goes on after the heading that ended the section. "n." where note 11 comes is read as 11, but not in "n. d.", "n. p."
  or "n. s.". `verify.py` looks for such a mark in the finished tags by itself, without the numbers the build read.

review.md lists each section under "Endnotes At the Ends of Chapters Read from Their Printed Lines", with its pages. A refused section is
listed there only when numbered notes from 1 were read in it: a textbook's "Notes" line over ordinary text is in `record.json` alone
(`apply.note_lines.sections`), and so is a section left because it may not stand at a chapter's end. The row for a person and the
sentence beside an AI deferral name only the pages the notes stand on, never the chapters between them. An AI deferral gets that
sentence when a page it names is one of them. It still counts.

What this doesn't do:

- A subsection in mid-chapter that was wrongly tagged as a level 2 heading looks like the next chapter, so a short numbered list under
  "Notes" just before it is built as notes. So is a list under "Notes" at the very end of a book.
- A running head such as "Chapter 1" above a smaller heading can't be told from a chapter's own label when it stands on only one of the
  pages read. Nor can a smaller heading in mid-chapter that names the chapter ("Chapter 2 Exercises"). A list under "Notes" just before
  either is then built as notes.
- A numbered section in mid-chapter ("3" over "RESULTS AND DISCUSSION" at the top of a page) with no heading tag looks like a chapter title
  with no heading tag. A list under "Notes" just before it is then built as notes too.
- A short closing line after the last note, such as an acknowledgment or an address, with nothing printed to set it apart, goes into the
  last note. It is listed when it had a tag of its own; when it shared one with the note, nothing shows it.
- A section whose first number isn't read as 1 is left as it was and isn't listed in review.md.
- A running head stays in a chapter's last note when it shares one tag with the end of the note or with the page number.
- The end of a chapter's last note, on the next page under a running head, is still cut off when it opens with a capital letter, or when
  the running head is split over two tags.
- Three kinds of section are left as they were, which is the safe side:
  - the next chapter's title has no heading tag, and its first line opens with a small letter because its large first capital was lost
  - a real "Appendix C" above a level 3 heading also repeats as a running head. Only `record.json` says so
  - notes numbered "(1)", when the last number may be the next note's. review.md mentions a section of eight such notes, but not one of six

`APPLY_CHAPTER_NOTES=off` turns off only this part.

### Text rules

- **The pages of a rule** (#227): two numbers are a first and a last page. Three or more, in rising order, are the pages themselves, and the rule works on those only. Before, the check dropped a rule with such a list, and its running heads or page numbers were read aloud. The AI writes a list when it names the pages it saw the line on.
  - Every guard below holds on each listed page as it does in a range.
  - A list for the top of the page can still lead to lines hidden on other pages, as a range can: the step for pages no rule covers (below) looks for the same running head there. The report names each such line.
  - A number that stands alone in the rule's band can be hidden even in large type, such as a chapter number, when the rule's pattern takes it. This is the same for a range. The review page shows the rule before it is applied, and review.md lists what it hid.
- **Matching ignores spacing:** a pattern fits the text as stored, with spaces normalised, or with spaces from gaps (`lib/gaptext.py`). Every space in a pattern is optional, so patterns written against spaceless or spaced text both match. In an exclusion ("(?!PART ONE)"), the spaces between its words are optional too, so a title the rule leaves out isn't hidden when the PDF draws it without spaces ("PARTONE"), and when it draws it in pieces that would each fit the pattern ("PAR", "T", "ONE"). A space at the exclusion's start or end stays as written: "(?!A )" is about the word "A", never about "Asia" (#227).
- **A decision on a tag the rules hid** (#227, 137b): hiding a line whose tag holds nothing else takes the tag out of the tag tree. A later retype or flatten of that tag in the work order (an auto-tagged heading that was a running head, made a paragraph) is then moot: it is counted as done ("retype: not needed, its text is hidden as page furniture"), never as a rejected decision. A retype is counted as applied only when it was written.
- **The band a rule reaches** (`lib/bands.py`, #227, 137b): a top-band rule reaches a line that starts within 70 pt of the top of the visible page (CropBox), or the page's first printed line when it starts within the top 15% of the visible height; a bottom-band rule, a line that starts within 60 pt of the bottom, or the page's last printed line within the bottom 12%. Scanned books set their running heads lower than 70 pt (71–83 pt on the books measured), so the first-line part is what reaches them. A run counts as part of the first (last) line when it starts within 4 pt of it: on a skewed scan, one end of a running head can sit 2 to almost 4 pt lower than the other. The first and last lines count every glyph, decoration included: a page number already hidden above a chapter title keeps the title out of reach. The same area, with the same 4 pt, is used by the orphan-run check, the "other text in the band" of a rule that hid nothing, verify.py's list of matched lines still read aloud and the structure checks below. The page-number report uses the area too, but keeps a narrower 2 pt for a lone number, so that a letter of a sideways caption beside the first line isn't listed as a page number. The leftover-text step (below) keeps its own fixed 70 pt and 60 pt zones.
- **A top- or bottom-band rule** (running heads, page numbers) hides a run only when everything else on that line is matched by a band rule too, or is already decoration. A superscript note number in the first line of body text can match a page-number pattern, but the body text beside it does not, so it stays visible. review.md lists such lines, one row per line. Such a line is usually part of the text, but it can be a running head that shares its line with a page number. They are listed and not counted.
- **A matched run whose tag also holds text outside the band** (#227, 172r): such a tag can't be hidden whole, so it says nothing about the other words on the line. The line is a running head or a page number, and stays counted when it can't be hidden, when either holds:
  - it stands apart from the text (over 1.1 times the page's usual line step), unless the matched run is a raised number near a letter (within 3 em), or is a number while band rules matched numbers on at least 2 of the 16 pages around it and none on this line goes on them (a table's "TABLE 8", a row of totals);
  - a number on it that isn't raised goes on the page numbers around it: on at least 2 of the 8 pages before and the 8 after, a band rule matched a number the same distance from its page's place in the file.

  Any other such line is a body line with a note number or another number on it, listed and not counted. A running head whose page number OCR misread can be among them: when no rule takes its words, the structure checks below still find it if it comes back on enough pages. OCR can draw each digit in a run of its own; the digits side by side are read as one number.
- **What each band rule did** (#227, 70c): each top or bottom band rule gets one result, keyed by its 1-based number in the order's text rules (`band_rules` in the apply log and the record), judged page by page from the evidence once every rule is planned and before any page changes:
  - **hidden:** every run of a line the rule's pattern matches is hidden (by this rule, or by another band rule whose line this one matches too);
  - **already hidden:** a line the pattern matches was decoration in this run's input already: noted, not counted;
  - **its part:** the rule hid its own runs of a line (a page number) whose other runs another band rule matched and could not hide (the head's words in a tag that holds the number too): noted under this rule, and the line is counted once, under the other rule;
  - **left visible:** the pattern matches a whole line, or a run of a line, that isn't hidden, with the reason (no element owns the run, the run is claimed by several elements, its tag holds other text and the line can't be taken out of it (the reason follows, see below), the line is split across tags, the text is drawn inside a form that can't be changed, its spacing differs from the pattern). Counted: one executor item per rule, "running head "…" (rule N) left visible on PDF …" ("running foot" for the bottom band);
  - **matched nothing:** a page where the rule met no line. A rule that matched nothing anywhere is counted ("… (rule N) hid nothing on PDF …") only while other text stands visible in its band there; an empty band, or lines that were all hidden already, make it a note;
  - **outside its pages** (#227, 169d): lines the rule's pattern matches on pages its range leaves out, still read aloud (`outside` in the result, only when there are any). They are the lines that the step for pages no rule covers (below) didn't hide; listing one hides nothing and changes no range. A line is listed when every run on it is read, no other rule takes it on its own page, it stands within 4 pt of the usual height of the lines the rule hid, and it has the words of one of them. The letters may differ by at most 10%, for an OCR slip, in a head of 10 letters or more; a number that isn't the page's own must be the same. A rule that hid nothing is compared by height with the lines the other rules hid in its band. A line two rules match is listed once, with the rule whose pages are nearest. A pattern that matches any words, or a line that is only a number, is left out. A line that stays visible because a page-number rule matched only its number (above) is listed too, unless that number is a raised note number: the running-head rule stopped too early there.

    A section's own title often has the running head's words in the same place, so each line is checked for four signs of a title (`lib/bandlines.py`): it lacks the page number the hidden lines carry, its type is larger (over 1.18 times), its capitals differ, or, where the hidden lines carry no page number, the head isn't on the 16 pages before it. With a missing page number and one more sign it is probably the title: listed under the rule, not counted. With any other sign it may be the title, and says so. A line that stays visible although a page-number rule matched its number may be the title too when no number on it fits the running heads' page numbers ("3 The Old Town", a chapter's number). One counted item per book names the rules and pages: "Running heads still read aloud on pages their hiding rule leaves out: rule N ("…", PDF …) on PDF …", or "Lines to check on pages a hiding rule leaves out" when every line may be a title.

  review.md's "Hidden from Screen Readers" section lists every rule with its result. A rule that hid lines on most pages still names its left-visible pages. Lines a rule hid only as the page's first (last) line, outside the fixed 70 pt (60 pt), are listed under the rule with their pages and text, for a person to check (`zone` in the result; not counted). An older run's record has no such result: its rules read "Asked; the result isn't recorded in this older run". The AI's own deferrals are unchanged by any of this. `any`-band rules keep their earlier reporting.
- **A section's title in larger type isn't hidden** (#227, 187c): a title often has the running head's own words and place, so the rule's pattern takes it too. A line is kept visible, whole, when the letters the rule matched on it are over 1.3 times the usual size of the rule's other lines and over 1.2 times the usual size of the text left on its page (a page that holds nothing else is compared with the book's usual text size). In the books measured, an ordinary running head reaches 1.23 times and the smallest title 1.4 times. A rule that matches only one line, a line with fewer than 3 matched letters (a page number), a rule for runs no tag owns, and a line that is an ordinary one for another rule are not judged. Lines with the same words and about the same large size on three or more pages, each at most four pages after the last, are the larger running heads of one part of the book, not titles, and are hidden like the rest. Their numbers must be the same too, apart from one that moves with the pages as a page number does: "Lesson 1" and "Lesson 2" a few pages apart are two titles, and so are "Appendix A" and "Appendix B". The kept title is listed once, under its rule ("kept visible: set in much larger type …", `titles` in the result), and isn't counted.
- **A line that the work order makes a heading isn't hidden** (#227, 320): when a hiding rule matches a line whose tag another entry of the order retypes to a heading, the heading keeps its text, also when its words stand in a tag inside it (`P > Span`). This doesn't hold for a line that is a running head or a page number by the test of `lib/topheads.py` ([Lines at the top or bottom of a page](digest.md#lines-at-the-top-or-bottom-of-a-page)): it is hidden, and so is a running head that shares the heading's tag and stands apart from it. A tag that was a heading before counts when the order gives it a heading level of its own; a heading the order doesn't name is hidden by the rule. The line is listed under its rule ("not hidden, because the work order makes it a heading", `titles` with `made` in the result) and isn't counted.
- **Lines hidden by the AI's rules that may be part of the text** (#227, 287): `lib/oddlines.py` compares the lines the band rules (and the next step) hide with each other and names a line that fits neither as a page number nor as a running head:
  - **a number** that isn't the page's own (its page label, or the count that numbers on nearby pages show at the same height), allowing for digits that OCR misread;
  - **words** that don't come back at that place on a page nearby. A label such as "Chapter 11" counts as repeated only where its own number comes back;
  - **a heading** in a PDF that its publisher tagged, unless the same words are hidden as a heading on two other pages. In a PDF that intake tagged this sign isn't used, since the auto-tagger makes headings of many running heads.

  A chapter's or part's label with its own number ("Chapter 10", "PART II") that stands alone on its line, and whose number doesn't come back there, isn't hidden unless a person chooses that. A label whose space was lost in the text ("PARTI") could also be a name, so it counts only when another page has a label of the same kind in the same place, with a number that fits the order of the pages. Every other named line stays hidden until a person decides. Both kinds are one row each in review.md and on the "Deferred" list, and "Review again" shows them under ["Hidden Lines to Check"](review-page.md#hidden-lines-to-check). In the log and the record, `hidden_odd` holds them: `page`, `text`, `edge`, `at` (the height on the page), `why` (`number`, `words` or `heading`), `rule`, `as` (how the line is read when it is kept: `text` or `heading`), `kept` for a label, and `part` when only a part of the line was hidden.
- **`keep_lines`:** a person's choices about such lines, or about any other line a rule hides (each is on the rule's card, under ["All Lines This Rule Matches"](review-page.md#all-lines-a-rule-matches)), in the work order: `id`, `page`, `text` (the whole line), `edge`, `at`, `choice` (`keep` or `hide`), `by`, `on`. The line has to stand at that height with those words, so a second line with the same words on the page isn't touched. A kept line gets the tag it had, except that a line that is only a number becomes a paragraph, never a heading. A faulty entry is refused and logged and the others are carried out. `lines_kept` in the log and the record says what each entry did (`read`: a line chosen to be hidden that no rule names any more, so it is still read aloud), and `rules_kept` names a rule that hid nothing because its only lines were kept. When one drawing puts a kept line on other pages too, the line is read on those pages as well: they are listed under the rule (`drawing_lines` in the log and the record), not as lines that could not be hidden. The AI can't give `keep_lines`: they are dropped from its answer. A PDF edited by hand brings the entries back with their pages, and one whose page is gone is listed. There, a line kept earlier also stands on the card of the rule that names its words, when the rule's pages leave its page out, so that the choice can be changed. When two rules fit the line, it gets neither's card: the choice stays, under "Hidden Lines to Check" (`lib/ruleowners.py`).
- **Additional page numbers** (#227, 288): a page-number rule of the AI often leaves out some pages. `lib/pagenums.py` (`proof()`) then finds the page numbers that the book itself confirms, and `apply.py` hides them with the rule. The comparison reads the PDF as it comes in, before any rule has hidden a line, so the AI's own hiding never confirms a number. A number counts only when it stands alone on the first or last line of its page, in no list, table, note or other structure, and is the only number of its page there. The same place has to hold a page number on pages nearby. Then one of these has to confirm it:
  - **hidden numbers:** at least 3 page numbers that were already hidden in the PDF, within 12 pages, count the same (the printed number less the PDF page). A number beside a word such as "Art.", "Psalm" or "Chapter" confirms nothing, neither the count nor the PDF's page labels, and neither does one beside a Chinese, Japanese or Korean counting character ("第 12", "12 章", "제 3 조"); one beside the word for page ("12 頁") is a page number;
  - **the page label:** the PDF's own label of the page is this number, and at least 3 hidden page numbers agree with the labels;
  - **the place:** the number follows its neighbors, stands at the height and in the type size of at least 3 numbers confirmed by the first two, and its run of numbers reaches 2 such pages.

  At least 3 other page numbers have to stand at the number's height: hidden ones or, for a number that the first two ways confirm, others confirmed by them. On a page set up to 3 lines longer than the others, a number that the hidden ones confirm may stand that much nearer the edge, in their type size and on one of their side margins. So the "1" over the title of the first chapter isn't hidden. A number that still stands in a heading tag, or whose tag can't be closed, isn't hidden either. When no page-number rule is in the work order, nothing is hidden this way: the numbers are only offered.
- **Page numbers no rule names** (#227, 288): when the AI wrote no rule for page numbers, or a person rejected it, the same comparison still runs. What it finds is one row of `offered` for each number, with a `group`, and screen readers still read it until a person hides it under ["Page Numbers Still Read Aloud"](review-page.md#page-numbers-still-read-aloud). At a review, those of `sure` that the PDF itself proves are hidden automatically. `sure`: the book confirms the number, in the ways above. The roman numbers before the first hidden arabic ones, at their height, belong to it too. `unsure`: nothing in the book confirms the number, but it follows its neighbors, with at least 3 others at its height and no second number that fits the page. Such numbers may be those of hymns, entries or plates.
- **`page_numbers`:** a person's choice about these numbers, in the work order: `id`, `rule` (the number of the rule in the AI's order), `choice` (`hide` or `leave`), `numbers` (each `page`, `text`, `edge`, `at`), `by`, `on`. For a group no rule names, `rule` is 0, and `left` holds the numbers of it that the person took out, so that screen readers still read them. An entry with `auto` and without `by` holds the numbers that the PDF itself proves. The review page writes it ([Decisions applied automatically](review-page.md#decisions-applied-automatically)), no person chose it, and a PDF edited by hand doesn't bring it along. With a reviewed work order only the numbers in `page_numbers` entries, approved by a person or automatic, are hidden, and each has to stand at its place with its text still. A work order nobody reviewed hides every confirmed number, and the report says that no person approved them. The AI can't give `page_numbers`: they are dropped from its answer. A PDF edited by hand brings them along, with their pages. On the [review page](review-page.md) the choice stands on the rule's card. In the log and the record, `page_numbers` holds `added`, `offered` (confirmed and not hidden), `left` (approved and not hidden, with the reason), `by_rule` (hidden by the rule itself) and `rules` (what confirmed each rule's numbers; `r2` and `r2u`: the confirmed and the other numbers of rule 2, offered when it is rejected). A number that several hiding rules name has all of them in `rules`, beside `rule`, the one that hides it (the last of them): rejecting one of them leaves it hidden by the others. `rule_specs` says what these rules are (`regex`, `band` and `pages` by number). The offers for the review page carry both (`rules` with each number, `rule_specs` with the offer). The page itself doesn't read them yet: when the rule in `rule` is rejected, it offers the number although another rule still hides it. The check of the work order, when a review is saved and when it is finished, takes such a number out of the choice as long as any of its rules is still in the order, and keeps the others. A row with `rejected` belongs to such a rule. A hidden number that nothing in the book confirms is counted as "page number approved by a person". `APPLY_MORE_NUMBERS=off` leaves the step out.
- **Running heads on pages no rule covers** (#227, 224b): when the AI can't tell where a running head changes, it can leave pages between two rules. `apply.py` hides a line at the top of such a page in three cases (`more_heads()` in `lib/bandlines.py`):
  - **the page's own number:** the words of a running head that a rule hides, within 4 pt of its usual height, with the page's own printed number at either end. A line set as a title is (over 1.3 times the hidden heads' size and over 1.2 times the page's text) stays;
  - **a head shortly before:** the same words without a number, when that head is hidden on one of the 4 pages before. The line must have the same capitals, be no larger (1.18 times), and stand over at least 4 lines of text;
  - **no rule names the words:** a line at the height and size of at least 8 hidden running heads, which also comes back within 8 pages with the same words. Either it has the page's own number, or one of the lines it repeats has its own number and one of them is on an earlier page. In the second case the lines must have the same capitals, and the line must stand over at least 4 lines of text, since it could be a title.

  The page's own number is read from the distance between printed and PDF page numbers that most hidden heads show (at least 3), and an OCR misreading of its digits is allowed for. It is never enough alone, and a number after "Chapter", "Part", "Lesson", "Table" or "Appendix" isn't read as the page's. A line isn't hidden when the work order (the AI's or a person's version) makes its tag a heading or a caption, when a rule's exclusion leaves it out, or when it fits a rule the person took away in the review. A running head that the file hid already counts only when a rule hides the same words elsewhere. When a person reviewed the work order and the AI's own version (`workorder.ai.json`) isn't beside it, no line is added. Each line is then hidden with all the checks of a rule of its own.

  These lines aren't in the work order, so the review page can't show them. review.md names every one, with its page, text and case, under "Hidden from Screen Readers" (`heads_added` in the log and the record: page, text, `why`, `read` when it couldn't be hidden, `heading` when it was taken out of a heading). They aren't counted.

  Limits: a chapter that opens with a plain title in the running heads' own words, size, capitals and height ("NOTES", within 4 pages of a hidden "NOTES") is hidden too, unless the work order makes it a heading. A line whose number OCR read as another number, with no other sign, isn't hidden. `APPLY_MORE_HEADS=off` leaves the step out.
- **A band line is hidden whole or not at all** (#227, 70c): once every band rule is planned, and before any page changes, each line a rule targets in part, or matched whole but couldn't take because the line is split across tags or its tag also holds other text, is closed to one element when every check holds:
  - the element is the lowest one whose runs are exactly the line's runs, counting whitespace runs whose glyphs stand on the line (translation's running heads hold a single space run between the words and the number);
  - every run is owned by that one element in the tag tree and in its index (the page's entry in the ParentTree, or the form's own), and a run drawn inside a form is in a form that can be changed ("Text drawn inside a form", below);
  - the element and everything inside it are plain text (`P`, `Span`, `NonStruct`, `Private` after the role map), with no contents, list, table, note, link or similar above it;
  - no `/Alt`, `/ActualText` or `/E` on it, above it, inside it, or in any run's marks; no object reference inside it; nothing else in the PDF points to it or into it (a bookmark, a `/Ref`, an annotation), and no table's `/Headers` names its `/ID`. An `/ID` by itself is no reference (InDesign gives every tag one): its IDTree entry is removed with the tag by the index cleanup at the end of the run.

  The element and everything inside it then leave the tag tree and the ParentTree, and the whole line becomes decoration (`band_lines_closed` in the log and the record). Each run is hidden under the rule that matched it (a page number under the page-number rule, the words under the head's rule); review.md says under each rule how many of its lines were hidden whole. Removing a tag that held only a running head can lower the counts in the reading-order rows (fewer pages and sections to check), since that tag no longer takes part. When no tag holds the line alone, the next step may take the line out of its tag. Otherwise every target on the line is withdrawn: nothing of the line is hidden, and it is counted under its rule with the reason, once (a rule whose own target was withdrawn only notes it, when another rule matched the rest of the line and could not hide it). A line whose every run is a target, but part of whose text no band rule matched (a tag holding a page number and the body words beside it), is a body line: it isn't hidden, and it is listed with the line guard's runs. Nothing outside the lines the rules already matched is reached.
- **A band line in a tag that also holds other text** (#227, 147b): on scanned books the auto-tagger often puts a running head in the same tag as the paragraph or heading under it. The line's runs are then taken out of that tag and become decoration, and the tag keeps its other text. This happens only when every check holds:
  - band rules matched every run of the line, and one rule reads the whole line, or two read its left and right parts (a head and its page number); a row of several numbers is refused;
  - the line stands apart from the text: the gap to the next line is over 1.1 times the page's usual line step;
  - in each tag it leaves, the line is the first text on the page (top band) or the last (bottom band), and no run on it goes on past it;
  - each of those tags is plain text or a heading (`P`, `Span`, `NonStruct`, `Private`, `H`, `H1`–`H6` after the role map), with no contents, list, table, note, link or similar above it, and no `/Alt`, `/ActualText` or `/E` on it or above it;
  - the tag tree and its index agree on the one owner of each run, and a form that draws the line can be changed;
  - **a line in a heading** looks like the running heads of other pages: on at least 3 other pages, a line that band rules matched whole has the same type size (within 25%) and stands at the same height (within 12 pt). Matched lines that are in a heading tag themselves don't count. A chapter title that repeats the running head's words, or a chapter number, so stays in its heading;
  - **a lone number** fits the page numbers around it: on at least 2 of the 8 pages before and the 8 after, a matched line in either band starts or ends with a number the same distance from its page's place in the file. Dashes around it ("- 46 -") don't count. So a year that ends a paragraph at the top of a page isn't hidden.

  A tag left with no text by this is removed whole, under the same conditions as a line hidden whole (nothing points to it, and so on); when it can't be removed, the line isn't hidden. A refused line is listed under its rule with the reason and counted once. The reason says "its tag holds other text too" when one tag owns the whole line, and "the line is split across tags" when several do. A line that is hidden in the end is never listed under "Decisions Not Applied". Each line taken out is in `band_lines_released` in the log and the record (page, rules, text, band, the tags it left, its number of runs, `heading` when one of those tags is a heading or inside one, and `heading_removed` when every such heading held only running heads or page numbers and went with them); a line is in this list or in `band_lines_closed`, never in both. review.md says under each rule how many lines were taken out of a shared tag and on which pages, and names every one that was part of a heading, with its page and text, for a person to check. The headings that were removed are named apart, since no words are left in them to check. None of these are counted.

### Possible page numbers still read as text

After the run, verify.py reads the finished PDF for lines that hold only a number (arabic, or roman) where page numbers stand and are still read as text (`lib/pagenums.py`, #227, 70c). A line counts inside the area band rules reach (above: the top 70 pt or bottom 60 pt by the glyph top, or the page's first line in the top 15% or last line in the bottom 12%, here within 2 pt of that line), and just outside it only when number lines stand at the same height, within 1 pt, on 3 or more other pages. Each is put in the first group that applies, judged on the final tag tree:
- inside the contents, the index or another structure (a list, a table, a note, a link);
- an unclear numeral (a roman numeral in mixed letter case, "Xl");
- just outside the area hiding rules reach, with both glyph edges;
- in the book's page sequence near the top or bottom of the page (the top or bottom line inside the area band rules reach), where the height test doesn't reach: a number whose value minus its PDF page number equals the book's most common such offset, agreed by at least 3 numbers (arabic and roman apart). OCR'd pages, whose numbers drift in height, give most of these (#227, 124b);
- in a book with no printed page labels (`/PageLabels`) to compare it with;
- different from the page's printed label;
- equal to the page's printed label: probably a page number.

A line whose characters mix digits and letters (an OCR misreading such as "I34") is no bare number and isn't listed. Nothing is hidden because of this report: a chapter number, a catalogue number or a table value can look the same. review.md lists every page by group under "Possible Page Numbers Still Read as Text", and the book gets one counted executor item, "Possible page numbers still read as text: N lines on M pages", whatever the count. A line a band rule already counts as left visible stays that rule's item (named in the list, not counted twice), and a band rule that matched nothing on a listed page is named beside it.

Chapter numbers printed where page numbers stand are listed apart, under "Probably Chapter Numbers", and aren't counted. Only the numbers that differ from the page's printed label are looked at, and only a clear sequence counts as chapters: numbers of one kind (arabic or roman) that start at 3 or lower, rise by 1 or 2 from each to the next, stand at least 3 PDF pages apart for each step, and are at least 4. Page numbers rise on every page, so they can't form one. An "I" or "II" is also tried as 1 or 11, since OCR reads them that way.

### The pipeline's own structure checks

After the run, verify.py also checks the finished PDF, on every book and the same way every time, for problems the AI's deferrals
mention only on some runs (`lib/structrows.py`, #227, 124b). A character counts as read when an element in the tag tree owns it
and it is no decoration. Nothing is changed because of these checks; report.py turns them, with the large first letters below, into at most nine counted items a book
under "Deferred by the Pipeline":

- **"Pages with text a screen reader can't reach"** (topic "Tags and Structure"): a page with printed ink where nothing is read and
  no figure, formula or table stands. Blank pages are left out: only pages with nothing read are rendered (pypdfium2) to tell
  blank from ink. Pages verify already lists as untagged are left to that list.
- **"Running heads still read aloud near the top or bottom of the page"** (topic "Page Furniture"): the top line or the bottom
  line inside the area band rules reach (above) that is read, isn't a heading or a link, and repeats as the top or bottom line of
  at least 4 pages, when no band text rule names it. A repeated bottom line counts only when it is clearly a running foot: on at
  least 4 pages it stands apart from the text (farther below the line above it than 1.1 times the page's usual line step), or on
  at least 4 pages it has its left edge, centre or right edge in one place (within 3 pt). A page where the line stands apart
  counts on its own too. Other repeated last lines, such as the name that closes a writer's letters, are listed under "Repeated
  Last Lines That Are Probably Text" and aren't counted. A real running foot can land in that list: one printed as close to the
  text as its other lines, with fewer than 4 repeats in one place. A line a hiding rule names is never moved there. A line listed as outside a hiding rule's pages (above) is counted with that item, or is probably a section's title, so it isn't counted here. Repeats are compared without the page number at either end and without
  spaces, so "46 BOMBS FALL", "BOMBS FALL 47" and a letter-spaced "B O M B S FALL" are one head. A line a band rule names goes to
  that rule's own result instead (above), as "still read near the top of the page …, although the rule names it", with why it
  stayed (the line guard kept it, since body text shares its tag; or the rule's pattern didn't match it on that page), in the same
  counted row as the rule's other lines. A rule names a line when its pattern matches the whole line with spaces optional, as the
  executor matches it. A text rule without a top or bottom band that hid nothing has its own counted item ("running head "…" was
  not hidden on PDF …"); a line it names is counted there, not again in this row (135c). Rules with one label, such as a "page
  number" rule for each page, share one item that names all their pages and the rules' numbers (`lib/rulemisses.py`). The item starts with the pages where the finished PDF likely still has the line (`likely_read`), so that they are
  checked first, and calls its other pages uncertain. One that hid some of its lines but not
  these gets its own counted row, "Running heads still read aloud although a hiding rule names them: rule N …" (140r L1). A line that holds only a page number is the page-number report's (below), never this row's; the page
  numbers this check finds in the book's page sequence join that report as one more group, so a book keeps one page-number item.
- **"Possible running heads still read aloud"** (topic "Page Furniture"), one row a book (#227): lines the row above can't count as
  running heads, but that may be ones. Nothing is hidden because of it. Listed are:

  - a top or bottom line with at least 4 letters and, at either end, the page's own number in the book's page sequence. Its words can
    stand on that one page only (a chapter of two pages), or be tagged as a heading;
  - on a scan, a page whose line the digest calls `unclear` ([The digest](digest.md)), and the first and last page of each range the
    digest gives a running head, while the page's first or last line is still read.

  - **Left out:** a line another item or a hiding rule's result already names, a line the digest gives as the section's title, a chapter
    label ("Chapter 5"), a contents entry, a last line as close to the text as the lines above it, and a 1 on page 1.
  - **Misses:** a head on fewer than 4 pages whose page number was lost or misread by OCR, unless the digest calls it `unclear`.
- **"Structure to check"** (topic "Tags and Structure"), one row for: a contents page with no contents tags (TOC/TOCI); contents
  entries that appear to hold several entries (below); the pages of a notes section tagged as lists with no Note; index pages with no Index element and bibliography pages with no entry tags
  (BibEntry); bibliography entries without a tag on the other pages, from `apply.py`'s record (`apply.backmatter.untagged_entries`: page and
  opening words, and `pieces` when the entry stands in several paragraphs); and chapter labels ("Chapter 3", "Part II") read as a paragraph just above their heading. A section runs from its
  heading to the next heading of another kind, or to a page that opens with another heading. Section names of several words
  ("Table of Contents", "Selected Bibliography", "Notes to Chapter 4") are recognized.

  A bibliography ends at a heading of a higher level than its own, wherever it stands on the page (#227). At a heading of its own
  level it ends only when the lines under it don't read as references, so "Primary Sources" and "Secondary Sources" stay inside. A
  line reads as a reference when it opens with a name turned round ("Doe, Jane") or a dash for the same author. A line with a year
  counts half, because running text has years too, and not at all when the year is part of a phrase ("in 1950") or of a citation in
  running text ("(Doe 1950)"). A share of 15% is enough. A page of contributors or credits also ends it.

  Some parts of a bibliography list sources without a year. A heading of the list's own level stays inside when it has a usual name for
  such a part ("Archives", "Newspapers Consulted", "A. Manuscripts"), or when a later heading of the same level, within five pages, has
  references under it. That search stops at a heading of a higher level and at the heading of a section of its own, such as another
  chapter's "References", "Further Reading" or "Literature".

  A contents page that the AI also left to a person isn't counted a second time. It is left out of this row when a deferral under
  "Headings and Contents" opens with the contents pages and names that page, and the deferral's own row then says "The
  pipeline's check found the same: no contents tags on …". Pages are compared one by one, so a page the AI missed stays here.
  Only the deferrals in the work order as it was applied count: when a person took the deferral out, the page is back in this row.

  **Contents entries that appear to hold several entries** (#227). An auto-tagger often puts many printed entries into one contents
  item (TOCI), so a screen reader reads them as one. The check reads each item's printed lines from top to bottom. A line is an
  entry when it has words and ends with a page number, arabic or roman. A chapter label alone ("Chapter 3"), the "Contents"
  heading and a number more than 50 past the PDF's page count (a year) are no entries. A number after "Volume", "Vol." or "No."
  never counts as a page number. After an everyday word such as "Part", "Book" or "Map" it counts unless it breaks the rising
  order of the page numbers around it. An l, I or O beside a digit is read as 1 or 0 ("l2"). **Two entries with page numbers in rising
  order, or equal, are enough to list an item,** also when another of its lines breaks the order. The row gives how many items
  there are and the pages they start on.

  - **A false alarm:** a title over two lines whose first line ends in another small number ("Apollo 13 / and the Letters 45") is
    listed.
  - **A miss:** an item whose page numbers were recognized as letters only.
  - **Counted once:** the same comparison with the AI's deferrals applies, page by page. A deferral about the contents pages keeps
    its own row, which then says "The pipeline's check also found … contents entries that appear to hold several entries, on …". A
    deferral about something else on the page, such as its recognized text, changes nothing.

  **An AI deferral about contents pages that were built since** (#227, [the step](#contents-pages-built-from-their-printed-lines)). Its
  row then says "The pipeline has since tagged PDF 6–7 as a table of contents, with 24 entries built from the printed lines." The number
  counts entries with a page number, as "Contents Pages Read from Their Printed Lines" does, so a part title isn't one. The row stops
  counting only when all of these hold:

  - every page it names was built
  - every item on those pages has a page number that could be read
  - no item appears to hold several entries, and verify.py found no problem
  - its words raise nothing else, such as misread text, links, headings, page labels or page numbers that don't match

  Any doubt keeps it counting. One that stops counting stays in the report in the AI's own words, with the note, and the Overview says
  how many there are ("1 more deferred by the AI and since answered by the pipeline, not counted").

- **"Numbered equations on at least N pages"** (topic "OCR and Text"), one row a book (#227, `lib/equations.py`). Math goes to a
  person: each equation requires a description written by a person, and nothing is described or transcribed here. A page is listed
  when a printed line holds a relation sign (=, <, ≥, ∈ and the like) and a number in parentheses, "(3)", "(2.4)" or "(A7)", that
  stands apart at the right edge of the page or of its column. A sign inside a count in brackets, "(N = 120)" or "[n = 12; p < .05]",
  isn't one, and neither is a sign that opens a row's name before a figure, so the table rows "Total (N = 120) 45.0 (46)" and
  "≥ 65 years 120 (12.3)" aren't listed. A row such as "r = .45 45.0 (46)" can't be told from an equation and is listed. An equation
  on a Formula tag that already has alt text or spoken text is left out.

  - **An empty result is no proof that a book has no equations.** Five of six open math samples give 0 pages. The check misses
    equations with no number or with the number at the left, a relation sign or number that the text layer lost, and a number
    printed on another line than its equation. "At least" in the row says so.
  - **Counted once:** when an AI deferral mentions equations, formulas or math and names the page, the page stays with that
    deferral, which then says "The pipeline's check also found numbered equations on …".
  - **"Pages that use a math font: N"**, a second row a book, lists the other pages that print with a font made for math, by the
    font's name: TeX's (CMMI, CMSY, MSBM), MathType's (MT Extra, Euclid Symbol) or one with "Math" in it (Cambria Math). Fonts in reused drawings count,
    and decoration doesn't. A page can use one for a single sign or a bullet. Plain Symbol isn't counted, because books print bullets
    and Greek letters with it. A page whose math characters all stand in Formula tags with alt text is left out. It
    finds the pages of the four open math samples that have such fonts (361 of 387), and none of the scanned ones: a scan has no fonts.
    Recorded as `verify.structure_rules.math_fonts`.
  - The accessibility evaluation's "Formulas" item gives the number of pages, and "Not Applicable" then requires a note
    ([the rules](evaluation.md#the-rules-for-each-item)).

  Every check but this one reads a line with spaces from the gaps between its glyphs (`lib/gaptext.py`, as the executor reads a line), since
  most PDFs draw no space glyphs (#227, 137b).
- **"Paragraphs that open with a large first letter"** (topic "Tags and Structure"), one row a book (#227): the pages where the
  executor moved such a letter to the front of its paragraph, for a person to listen to, and those where it left the letter in a
  tag of its own, with the reason ([the rule](#large-first-letters)). This row comes from the executor's log, not from verify.py.
- **"Endnotes built from their printed lines"** (topic "Tags and Structure"), one row a book (#227,
  [the step](#endnotes-built-from-their-printed-lines)), only when something is left for a person: no "Notes" heading was found where
  the notes begin, a note was left as ordinary text, verify.py could not confirm a place, text on a later page is tagged before the
  first note, or more numbered notes follow the last note tagged. An AI deferral about how those pages' notes are tagged then says
  "The pipeline has since tagged 83 notes on PDF 280–289, built from the printed lines." It still counts, since it can ask for more
  than the tags. In a book with [notes at the ends of chapters](#endnotes-at-the-ends-of-chapters), the row also counts what is listed
  about a chapter's last note, and the sentence reads "The pipeline has since tagged 90 notes at the ends of 2 chapters, built from the
  printed lines. Of the pages this item names, they stand on PDF 60."
  A book with both has a row for each.
- **"Notes marked \* on N pages are not tagged as notes"** (topic "Tags and Structure"), one row a book (#227), when at least 5 pages
  have one, or on fewer pages when it is sure (below). A page is listed when a line in its lower 60% opens with \*, \*\* or \*\*\*, stands apart from the line above it, isn't
  the page's last line, has at least three words after the mark, and is in no `Note`. Contents, notes, index and bibliography pages
  are left out.

  - **Listed on any number of pages:** a page where the note is a footnote for sure, however close it stands to the line above and also
    when it is one line long. A word above it carries a star, no larger type stands under it, and the page's text ends at its foot. A
    table's note isn't one: a star in a tagged table, or in a line set in columns, doesn't count.
  - **Misses:** a page with fewer than 10 lines, a note whose star OCR lost or misread, and, on fewer than 5 pages, a note whose word
    lost its star.
  - **Numbered footnotes have no row:** they can't be told reliably from numbered lists. A book without the row can still have
    footnotes that aren't tagged.

**Pages the AI says have no tagged text** (#227). The AI sees no page image, so it often leaves blank pages to a person as "pages
with no tagged text" or "no text is tagged on these pages" ("not tagged as a heading" and "not tagged with its language" are another matter). verify.py now records what stands on every page (`structure_rules.page_state`): tagged text, text no tag
holds, a figure, formula or table, print held by another tag or by none, only text hidden from screen readers, or nothing. The
report adds what it found after the AI's own words, for example "The pipeline's check found almost no ink on these pages, so they
are probably blank" or "PDF 23 holds a picture and no tagged text". When the AI gave a page's printed number for its place in the
PDF, the note says so, if exactly one other page carries that number and has no tagged text.

- **The deferral still counts,** also when every page looks blank. The check compares pixels: print fainter than light grey (200 of
  255) covering under 0.1% of the page, or standing in the outer 5% of the page, reads as blank to it.
- A page with a figure, formula or table is never called blank, however faint it is printed.
- A run verified before this check has no page states and gets no note.

**AI deferrals about something the pipeline has since done, or lists itself** (#227). The AI answers before the pipeline's own steps
run, so the same problem could be listed twice. The report adds a sentence after the AI's own words. The first two kinds stop counting
only when nothing else is left in them, as the contents pages above do. Any doubt keeps them counting.

- **Large first letters read apart from their word:** "The pipeline has since joined the large first letter to its paragraph on
  PDF …." It stops counting when that was done on every page it names, no letter was left apart there, and its words raise nothing
  else, such as titles, captions or misread text. The pages stay listed for a person to listen to in the pipeline's own row.
- **Running heads left visible:** "The pipeline's own check lists these pages too and asks for the same decision, so this item is
  listed here and not counted." It stops counting when the pipeline's rows for running heads list every page it names. When it
  mentions page numbers too, the line listed on each page must carry one, or the page must be in the row for page numbers.
- **A bibliography or an index:** "The pipeline has since tagged 365 bibliography entries on PDF …, built from the printed lines."
  The number is of entries that got their tag; those left without one are in "Structure to check". It still counts, since it can ask
  for more than the tags.
- A run reported before this comparison keeps its count and its sentences.

Each row names its first pages and a count. verify.json keeps the findings (`structure_rules`), and the record keeps the rows
(`structure_rule` on each).

### Lists

A one-item list whose label is not a list marker becomes one paragraph: auto-taggers sometimes take a paragraph's first word ("as", "at", a year) for a list label. A marker is a bullet on its own, or a number, letter or roman numeral followed by "." or ")", or in parentheses (`lib/listrule.py`).

When the item also holds tags of its own after that text (a list of chapters under "Part I", more paragraphs, a table), the label and the text before them become a paragraph and the tags follow it, in the same order and unchanged (#227). A `/Lang` on a tag that goes is written on the pieces.

The rule leaves the list as it is, for the AI and a person, when:

- the label holds a block, or a link or another inline tag holds one (a list, a paragraph)
- text follows a block
- a tag that would go has its own spoken text (`/ActualText`, `/Alt` or `/E`)
- the label and the text are in different languages
- blocks follow the text, and the label comes after the text or the parent tag can't hold a group (a list right inside a list or a paragraph)
- the label is a number whose period stands in the text ("3", then ". Smith …"), so it is likely a real numbered note or entry. A number on a page with a tagged picture is a caption's number, and the caption becomes a paragraph. When blocks follow the text, a letter counts as well as a number
- the text is drawn inside a form and can't move (see "Moving" under "Text drawn inside a form")

The audit and the executor ask the same function (`listrule.plan`). The digest marks the lists the rule handles `flattened_by_rule` and shows the others. The AI can keep one as a list with `keep_lists`, and a `flatten` of a list that is already a paragraph is logged as already done. A `flatten` of a list that holds blocks, or of a list around it, comes first: everything inside is flattened, except an inner list that `keep_lists` names and `flatten` doesn't: that one stays a list among the paragraphs, also with a table or groups between the two, and when the digest had no room to show it. A list that both name is flattened, and its `keep_lists` entry is refused. An inner list is not flattened by itself when the list around it would have no item left, or when it stands between that list's items instead of inside one: it stays a list, and the refusal says to flatten the outer list instead. review.md lists every list changed, and each one left alone with its reason.

### Large first letters

A chapter often opens with a large first letter (a drop capital). Auto-taggers sometimes put it in a paragraph of its own, next to the rest of its word or earlier in the reading order, so a screen reader says "T" and later "his …". On every book, the executor moves the letter to the front of its paragraph and removes the emptied tag (`lib/dropcaps.py`, #227). The text, the fonts and the page stay the same. It needs no AI and no work-order key.

A letter is moved only when all of these hold:

- it is the only text of a `P`, at least 2.2 times the size of the page's text
- exactly one tag starts beside its top right corner, in ordinary type, and it is a `P`
- the letter and that paragraph's first word make a known word: an English word, or one the book itself uses more than once
- that first word is all small letters or all capitals: "T" before "his" or "HIS", never before "He". Capitals must go on in small letters further down, so a heading in capitals isn't taken for a paragraph
- neither tag stands in a table, a list, a note or a figure

The letter stays where it is, and is listed with the reason, when either tag, or a tag around or inside it, has its own spoken text (`/ActualText`, `/Alt` or `/E`), when the marks in the page content give the letter or the first word spoken text, when either tag has its own language or stands in text of another language, when the letter and the first word are marked in different languages (`en-US` and `en` count as the same), when the letter's tag has an `/ID`, or when the text is drawn inside a form and can't move.

After the move a screen reader can still say the letter apart from the rest of its word, since the PDF draws them apart. The pages are therefore listed for a person to listen to, under "Paragraphs that open with a large first letter" ([the item](#the-pipelines-own-structure-checks)). A letter that doesn't meet the conditions above stays in its own tag and isn't listed.

### Bookmarks

When the file has headings and no bookmarks at all, the executor builds bookmarks from the heading tags: nested by level, with the title from the heading's ActualText or its text, and the heading's page as the target. When a later step adds, removes or changes a heading, they are built again, so they match the finished headings. An existing bookmark tree is never touched. A bookmark opens the page just above its heading, also on a turned page (`/Rotate`) and on a sheet whose corner isn't at 0, 0.

### Decorative paths

Untagged vector paths (rules, borders, lines) are marked as decoration when nothing ties them to content:
- the path is not inside marked content that carries properties (ActualText, optional content)
- it is not painted with a pattern
- it does not overlap a link or other annotation
- it does not touch untagged text or untagged images on its page

A path that touches them is part of an untagged drawing (a map, a chart), and is left for a reviewer to tag as a Figure. A path inside a shared form XObject is changed only if it qualifies everywhere the form is drawn, and the form is edited once. Strokes sitting directly under text are listed in the review, because an underline can carry meaning.

### Whole-page figures

A page is wrapped whole in one Figure when:
- nothing on it is tagged or marked as decoration
- it has no links or other annotations
- it has no hidden text layer (text in render mode 3, such as OCR)
- it draws at least one image or path: a full-page map, plate or cover

Text in render mode 7 (a clipping shape, such as textured map labels) counts as drawn. Nothing on the page is changed or removed.

The Figure gets a bounding box (in the PDF's own coordinates, on a turned page too), and goes in reading order after the block holding the last tagged content before the page (a paragraph that runs across the page comes first), or first in the Document when nothing comes before it (a cover).

Its alt text comes only from the work order (`page_figures`). Without one, the Figure has none, and `review.md` says "Page N is a figure wrap. Write the alt text." A page that fails the guard is left as it is, and listed with the reason.

**A page of text is never a figure** (#223 A2, `lib/pagefig.py`): a page is a drawing only when its text lies inside its
images and painted shapes, and no shape larger than half the page counts (a background or a frame around the text is not
a drawing). A `page_figures` entry for a page of text is rejected ("N of N printed characters lie outside the drawing: a
page of text, not a figure"). A wrapped page that has printed text gets "N printed characters on this page are read only
through the alt text." in review.md.

### Text the original left outside the tags

Some publishers' PDFs leave whole pages of text untagged (a preface page, a page added late). The executor's first step
(#223 A3, `op_leftover_text`, always run) tags that text as paragraphs, without the AI:
- **Only on the original PDF** (the input's role is `original`); on intake's result, a hand-edited PDF or a run with no
  role it does nothing and says why. The role comes from run_api.sh, a session's re-apply and the review page's trial
  run alike.
- **Which pages:** a page with untagged, visible text and nothing tagged. Pages the work order's untagged-text rules name
  are left, and listed with that reason; drawings go to whole-page figures.
- **Left and listed** when part of the page is tagged, its text is in a form or under a hidden OCR layer or a clipping
  path, its drawing and its characters don't line up, or the publisher's own marked spans can't go whole inside one
  paragraph. The publisher's spans that carry only spoken text (ActualText) or a language go inside the new paragraph,
  their spoken text kept byte for byte; nested spans, or spans that cross a text object or fall in two paragraphs, leave
  the page.
- **Running heads and page numbers** (lib/bands.py): a line in the top 70 pt or bottom 60 pt of the page is decided in
  three steps.
  1. **Match:** its text without the folio is a decoration line two pages away, or it is the folio alone: decoration,
     whatever its distance from the text.
  2. **The nearby text block** (the tagged pages around it): a line inside the block is body text. A line wholly above
     or below the block, standing more than half a line's spacing from a text line inside it, is a band line.
  3. **The gap**, when no tagged page nearby gives a block, or the page's text doesn't sit in it: a band line when it
     stands more than a line's spacing (or two type sizes) from the nearest text line.

  A head or folio is always the outermost line of its zone. A band line that isn't matched (steps 2 and 3) stays text,
  as its own paragraph, never joined. Only a line outside the zones, or one step 2 put inside the block, may join a
  paragraph across pages.
- **Its place in the reading order:** where the last tagged page before it meets the first tagged page after it, at a
  boundary between two blocks. When that place isn't clear, nothing is tagged and the page is listed. A paragraph that
  runs on from the page before, or into the next tagged page, is joined or noted ("continues on").
- **Recorded:** `apply.leftover_text = {role, tagged: [...], left: [{page, why}, ...]}` (a page the work order's
  untagged-text rules name also has `named: true`), and review.md's section "Text
  the Original Left Outside the Tags (N pages)", one line per page. Larger type is flagged ("heading levels on this page
  were not decided"): no headings are made.

### Page scans kept as pictures

In a scanned PDF, intake keeps a whole-page scan as a Figure when its image holds more than text (a plate, a map, a photo page; see [Intake](intake.md)), and the digest marks it `kept_by_picture_test`.

Alt text for such a Figure must describe the picture: the executor refuses alt text that copies the page's OCR text (half of it or more, or one run of 80 characters or more, counting runs of 20 or more characters with white space removed, and letter case and the form of quotation marks and accents ignored; a run is one contiguous piece of the page's text, so two short quotes side by side in the alt are two runs), or holds 6 or more Chinese, Japanese or Korean characters the OCR text lacks. A refused Figure is left without alt text (the executor never writes alt text of its own), the refusal is in the log (`alt_refused_copied_text`) and review.md lists it under "Alt Text Refused on Page Scans Kept as Pictures". A shorter copy (a quoted caption, name or title) is written, logged (`alt_quotes_page_text`) and listed under "AI Alt Text That Quotes the Page's Printed Text" for a person to check, with the longest quote and, when there are more, how many characters are copied in all.

- **Only the page scan itself is checked:** a Figure whose images cover 80% or more of the visible page, measured as the audit measures it (images only, rounded to 0.1%: the audit's test for the figure it marks), not another figure on the same page, and not a Figure whose text spreads over the page around a small image.
- **A reviewer's own alt text** in a reviewed work order (`reviewed_by` set, with `changed_by` or an "added by … in review" reason; `decide.py` strips any such fields from AI replies) is always written. When it still copies half or more, or a run of 80 characters or more, it is noted in review.md, whatever its share (#227): "the AI's text, changed by" and the name, or "written by" when half or more of the AI's words are gone.
- **The AI's text, kept or approved by a person** (#227): the review page adds `quote_decision` to the entry, with `how` (`kept` for "Keep this text as my choice", `approved` for a quoting text approved on its own card; `changed` or `written` for a person's text), `by` (who made the choice), `session` when it was made in an earlier one, and the sha256 of the text. The executor takes it only from a reviewed work order and only for that same text. A kept text with more than 80% copied, or with characters the page lacks, is refused all the same. A kept or approved entry never gets `changed_by`, since the words are the AI's. `alt_quotes_page_text` in the log then carries `decision`, `by`, `session` and `repeats` (what it copies, in words), and review.md lists the text as a note instead of a **Check**. `copied` is the number of copied characters: the texts with the most come first. When no text is left to check, the notes move to the end of review.md, without a section number. `decide.py` strips the field from AI replies, and it is not carried over to a PDF edited by hand.
- **The review page runs the same check first** and shows it on the figure's card before "Finish review".

### Page scans whose text may not be usable

On some scanned pages the picture is the only usable copy of the page: a table printed sideways or upside down that was read as if upright, or a page whose text was read in pieces (`lib/sideways.py`, recorded by intake; see [Intake](intake.md#an-existing-ocr-layer-on-scanned-pages)). Hiding that picture as decoration leaves a screen reader with letters in no order. The executor doesn't do that on the AI's decision alone (#227):

- **Refused:** a decoration decision about a page scan (a Figure whose images cover 80% or more of the visible page, as above) on such a page. The figure stays a figure without alt text, for a person. It is logged (`artifact_refused_unreadable_page`) and listed in review.md under "Page Scans Not Hidden, Because the Page's Text May Not Be Usable", with the reason.
- **Not refused:** any other figure on the page, and a page whose text is mostly numbers, such as a table. Such a page also counts as "in pieces" for intake, since it holds few words, but its numbers read well: it holds at least 150 pieces of text, and at least 70% of them are numbers (`sideways.number_table`). A chart, with numbers along its axes, holds fewer.
- **A person can still hide it.** Approving the AI's decision as it stands is not enough, as with the tiny glyph images below. The reviewer rejects it, then marks the figure as decoration under "Add a Decision" (`reviewed_by` set, with an "added by … in review" reason).
- **Intake keeps these scans too.** It leaves them as figures from the start, so the AI is shown the page and told why (see [Intake](intake.md#5-auto-tag)). Before #227 intake marked most of them as decoration itself, and neither the AI nor a reviewer was asked.
- **Only intake's record of this very file counts** (`intake.json` beside `intake.pdf`, with the same sha256). A tagged PDF, which has no intake record, is not affected.
- **Limit:** the check for copied text above compares alt text with the page's own text, so on these pages it can't find a copy. The figure's review card asks the reviewer to look for one.

### What review.md lists about alt text

Each figure is listed by what the finished PDF holds, not by what the AI proposed:
- **"Alt Text Written or Changed by the AI":** only the texts that were written. A line under the table counts the ones a person wrote or changed, with their pages. A text the executor refused, or did not
  reach because its step stopped with an error, is listed under **"Alt Text Not Applied"**, beside the alt text the
  figure has now.
- **"Figures Without Alt Text":** figures that have none and were not hidden as decoration. Each line says whether the AI
  deferred the figure to a person (a deferral about figures names its page), its mark as decoration was refused, or no
  decision was made. The tiny images inside lines of text are deferred together, so one deferral about them stands for
  all of them. A tag that is no longer a figure, or that has spoken text (ActualText), is not listed.
- **"Figures That Kept Their Existing Alt Text":** only figures that have one.

A publisher's tool often writes the same words as alt text and as spoken text (ActualText), and a screen reader says the spoken text first. So when a figure gets a new alt text, an old spoken text that was the same as the old alt text is taken away (#227). A line under the table counts these figures and names their pages. Any other spoken text stays, and so does one of one or two characters: that is usually a drawn first letter, and the word would lose it.

### Tiny glyph images inside running text

When a publisher exports a rare character, diacritic or symbol as a tiny bitmap inside a line of running text (at most 18 pt on both axes, on the same line within 40 pt of visible characters; `lib/glyphtext.py`), `audit.py` marks the Figure `glyph_in_text` and records any existing `/ActualText`. Such a Figure is never decorative: under `workorder_v13.md` and `figures_v3.md`, the AI defers all `glyph_in_text` figures together for the reviewer instead of marking them as decoration or inventing text.

The executor (`apply.py`):

- refuses AI decoration of a `glyph_in_text` Figure (recorded in `artifact_refused_glyph_in_text` and listed in `review.md`);
- accepts `/ActualText` on a `glyph_in_text` Figure only when entered in a reviewed work order (`reviewed_by` plus `changed_by` or an "added by … in review" reason);
- and allows a reviewer to override to decoration if an item is truly an inline ornament.

`verify.py` accepts a non-empty `/ActualText` on a Figure as addressing it and checks both `/Alt` and `/ActualText` for NUL bytes.

### NUL characters at the end of a text

Some publishers' files end the text of a tag with a NUL character (U+0000), as in "figure 1.1" and a NUL. It isn't printed and says nothing, but a program that reads the text may show or speak something for it. On every PDF, the NUL characters at the very end of an alt text, a spoken text, an expansion or a tag's title are taken away (`lib/tagnuls.py`, #227). A space before them, a NUL inside the text and every other character stay.

The step runs again after the names of links are written, since a name can be taken from such a text. The log counts the texts ("the publisher's NUL character at its end removed"). `review.md` and the review page show the old alt texts without these characters too.

### Links that say "link object"

Some publishing programs give every link the alt text "link object". A screen reader then says those two words instead of the printed text, such as each page number in an index (#227). On every PDF, this alt text is taken away from a link that has readable printed text: at least one letter, digit or note mark such as "*". `review.md` gives the number and the pages, only when it happened.

Three other alt texts are taken away the same way, because a producer left them there and they say less than the words the link prints (`lib/linkalts.py`):

- **A number alone that the link doesn't print** ("1" on a chapter's name). With the NUL character some producers put after it, it also goes when the print has that number among other words.
- **The start of an address alone** ("http", "https", "www", "ftp" or "mailto").
- **The link's own web address, when the link prints that address and other words too.** The alt text must be the address the link leads to, letter for letter, and every area of the link must lead there. The printed address must be the same one: hyphens count everywhere, and capital letters count after the host's name ("/File" is another page than "/file"). Only a hyphen where a printed line ends and the next one begins may be the page's own.

Every other alt text of a link stays as it is: a name or description in words ("University Library" on "University Library - new window", "Figure 1" on "Figure 1, enlarged view"), another address than the link's own, the address on a link that prints only the address, and any alt text of a link without readable print or with a spoken text of its own. It also stays on a tag that can't be told from another: one stored inside its parent, or one in two places of the tag tree. "link object" follows the same rules, with two differences: it also goes when the link has a spoken text of its own that says something, because that text is read; and where it stays, the link gets a name as described below, so that nobody hears "link object" if the link's target can be read. What the link says without the alt text counts a spoken text or an alt text inside it, as a screen reader does. `review.md` gives their number under "What was changed" and lists them under "Link Alt Texts Taken Away": each text once, with its number of links, its pages and the reason. `link_alts` in the log and the record holds each one with its page, text and reason (`number`, `scheme`, `address`).

Until these alt texts go, at the end of the run, the other steps already treat the link's words as read. So inside such a link a word split by a marked space or broken at a line's end is joined, and a foreign word is tagged. The review page asks the same question of the PDF, so it offers those words too. `apply.py` asks once more just before the language tags are written. If a link has another name by then, such as a licence's printed name, nothing is written under it, the words are counted as left as printed, and the language places are listed as refused with their reason.

A link without such text (none, spaces, invisible characters, a lone dot or dash, text hidden as a page number, or a blank spoken text over it) gets a name of its own:

1. **Its printed words, when they stand right beside it.** Some files keep the words of a contents entry or a heading next to the link and leave only the clickable area inside it. Those words are put into the link, in the same order, and the tag index names the link for them. All of this must hold:
   - the link holds nothing but its area;
   - the words are whole runs beside it in the same tag, or a Span around one such run (a space between two of them goes along);
   - at least 90% of each run's letters lie in the link's area, and no other letters do;
   - no other link lies over them, and neither they nor a tag above them has a spoken text or alt text.

   This runs before the language step (`link_text` in `STEPS`), so language tags, line-end hyphens and split words are planned with the words already in the link. A note number that leads to the notes also gets a Reference tag around its link.
2. **The alt text of the picture in it**, when that has one: the placeholder is taken away, so the picture's own text is read.
3. **Its web address**, when it leads to one and its description doesn't hold that address as it is. The words under the areas of such a link are often parts of other lines or of a broken address. Each of its areas gets the address as its description too. These links aren't counted by the check "No link whose only text is a URL": its row says how many there are.
4. **Its description** (`/Contents`, see [Links and tab order](#links-and-tab-order)), such as "Go to page 12" or "Note 17", so that the name and the description agree. In a contents page, words of the entry above are left out when the description ends with the whole entry (`TOCI`) that the link stands in.
5. **Nothing, when its target can't be read:** a named place that doesn't exist, a page outside the book, a script or a file, or two areas that lead to different places. The link stays as it was.

Steps 2 to 5 run at the end, when every tag is final. `review.md` lists each link under "Links Given a Name" with its page and its name, and each link of the last kind with "This link has no name, because its target could not be read." (`links_named` and `links_unnamed` in the log). A second run finds no such link. It describes a web link named by its address from the printed words again, as it does any link with a name; the name stays.

### Captions and figure order

- **A caption is grouped with the element just before it** when that element holds nothing but figures, on the caption's page and above it. The element becomes a Div, whether or not the work order names a wrapper style. A paragraph left behind when a figure moves out to join its caption is removed only when proven empty (the same proof as Note shells).
- **Every figure or table that is read more than a page away goes back to its own page in reading order** (`fix_figure_order`), unless the work order turns it off for the PDF with `"fix_figure_order": false` (for a plates section the text refers to by number, say). Each move is listed in `review.md`, and so is a PDF where the step was turned off, by the AI or by a person.

The rule for the place (`lib/latefig.py`, #227):

- **The section.** The figure goes into the one section of text that covers its page and runs over three pages or more. When none or more than one does, the figure stays where it is and the log names the reason (`figures_left`). A figure from the last two pages of a chapter that is read after a later chapter begins, where the chapter's own text ends before the figure, is recorded there too, with that reason.
- **Between two whole paragraphs.** The last paragraph that begins on or before the figure's page is tried first, then up to two blocks after it, no later than the next page. A paragraph is whole when it ends with a closing mark (`.`, `?`, `。`, `।`, `؟`, `۔` and others) and the next one doesn't begin with a small letter. An abbreviation ("Dr.") or a single initial ("J.") at the end does not count as an ending. In a list, the place must come before a new item.
- **Not inside a quotation or a poem.** Two paragraphs in a style other than the running text's, or two that begin at the same place to the right of the page's normal left edge, are taken as one quotation. Only the page's text says where that edge is, not a caption beside it or a running head. The next place is tried, then the page's earlier text. A place inside a quotation is used only when there is no other, and never one between two lines of a poem.
- **What comes along.** The caption beside the figure, and a "Note:" or "Source:" line when it is printed directly above or below the figure. A sentence such as "Table 3 shows …" is not a caption: a small letter follows the number.
- **Which caption belongs to which figure.** When several figures and captions are read one after another, each caption goes with the figure beside it: figure, caption, figure, caption, or two figures and then their two captions. A figure that stays keeps its caption. A caption directly in the story goes with a figure that stands there alone.
- **A cover** is read first when no text stands on or before its page.
- **A section the AI moves** (`move_section`) lands by the same rule when it is a small section read late, whatever page the AI named. The review page's card names the place. When there is no place between two whole paragraphs, the move is refused and `review.md` says so.
- **A page a person chooses** for such a section is followed: the first place between two whole paragraphs from there on, no later than the next page. When there is none, the section stays and `review.md` says so.

**`figures_stay`** holds the figures a person left where they are, written by the review page: `obj`, `page`, `name`, `by` and, for a choice from an earlier session, `session`. The step skips them (`figures_kept` in the log). The AI can't give this key: it is dropped from its answer.

**`figure_review`** holds what the review showed and decided about figures and tables read late, written when the review is finished or a draft is built. The AI can't give this key either:

- `shown`: the moves listed on the page. The step makes no others. `review.md` names each figure that stays for this reason ("the review page did not list it, because another decision changed it").
- `refused`: the pages of the AI's section moves that a person rejected. The figure step leaves these figures alone too, and `review.md` names the person.
- `placed`: the section moves whose page a person chose. They keep that place.

A run without a review has no such key, and every figure the rule finds a place for is moved. A review prepared before the rows existed has no `shown`.

### Text that a person moves

Some text is read long after the page it is printed on: a publisher's name from the title page after the first chapter, a line about the index after its last page. No rule moves such a text by itself. A person can give it a place (#227, `lib/latetext.py`), and `apply.py` puts it there.

**What is offered.** `apply.py` lists these texts in its log under `late_texts`, in every run. The review page takes them from the trial run's result (`dryrun.json`) and shows them under ["Text Read Late"](review-page.md#text-read-late):

- A text is listed when it is read more than 5 pages after its own page. The text that reads in page order is the measure. Captions and notes are never listed, and neither is a late stretch over more than 4 pages: that is a section, for the section move.
- Tags that stand next to each other are one offer, with one offer for each printed page. When all of a section is late, a table in it included, the offer is the section.
- Each offer has `id`, `page`, `label`, `after_page`, `text` and `ends` (its first and last words), `paragraphs`, `tags`, `box`, `places` and `suggested`.
- The places are those between two whole paragraphs of the text's own page: `id`, `side` (`before` or `after`), `page`, `kind`, `words` and `next_to`. On a page with nothing else on it, there is one place, between the pages before and after it.
- `suggested` is the place where the text is printed. It is empty when that isn't clear.
- The offers are the same whatever a person has chosen already.

**`move_text`** holds the choices, one entry for each text: `id`, `page`, `text`, `tags`, `to` (`side` and `next_to`), `by`, `on` and, for a choice from an earlier session, `session`. The AI can't give this key: it is dropped from its answer.

**How a tag is found again.** A tag that came with the PDF is known by its number, and must still hold the same words at the same height of the same page. A tag that the pipeline made gets a new number in each run, so its type, words and place must fit exactly one tag.

**The step** runs after `move_section` and before `fix_figure_order`. The text moves whole and in its own order; two texts for one place keep the order in which they were read. It keeps its page and its language when it had them from its old section. A move is refused, with the reason under "Decisions Not Applied" and the tags left as they were, when:

- the text or its new neighbour is gone or has changed;
- either one is inside a list, a table, a note or a figure;
- the text would be read inside a sentence;
- the place is in the text itself, or beside another text that moves too.

**Afterwards:**

- The figure step places the figures of that page as if the moved text weren't there. A figure may be read between the text and its neighbour. The report then says what is read in between: figures, tables, captions and other moved text.
- The back matter step never takes a moved text for an entry of a bibliography or an index.
- `verify.py` finds each moved text in the finished PDF, after every other step, and checks that it is in one piece and still read next to the same text (`text_moves` in `verify.json`). `review.md` lists the moves under "Text Moved by a Person" (`text_moves` in the log) and says so when one is not in its place.

### Hidden lines that are read aloud again

The automatic tagging sometimes hides a line of the text like a running head. `intake.py` gives most of them back and lists the others in `intake.json` (`hidden_lines.left`, see [Intake](intake.md#5-auto-tag)). Near the end of `apply.py`, `lib/restoreline.py` gives back two kinds of listed line (#227):

- **Lines from an earlier intake used again** (reason `reused`). Intake would have given them back, but the PDF of that earlier intake had to stay as it was. They come back without a person's choice, unless a hiding rule of the work order names them.
- **Lines a person chose.** Only two reasons can be chosen: `edge` (near the edge of the page, but not like a running head or a page number) and `words` (the same words are hidden on other pages too).

**`restore_hidden_lines`** holds the choices, one entry for each line: `id` (`hl:<page>:<the first 8 characters of the sha1 of the text>`), `page`, `text`, `action` (`restore` or `keep_hidden`) and `role` (`P`, or `H2` to `H6`). The AI can't give this key: it is dropped from its answer.

**How a line comes back.** It is first tried on a copy. The line must be found once on its page and be visible there. The look of the page, all other text, the reading order and the tag-tree index must stay the same. Then the same change is made in the PDF, where every tag keeps its object number, and checked again. A line that fails a check on the copy stays hidden; the others still come back. If the PDF itself fails after it was changed, `apply.py` stops and writes no result, so a partly changed PDF is never delivered. A page without any tag has no entry in the tag-tree index. It gets one when a person chose a line on it and a line there passes every check. On a page where no person chose a line, a line from an earlier intake stays hidden, as intake itself leaves it.

**Part of a paragraph.** A line read as a paragraph that goes on from the paragraph above it becomes part of that paragraph. It never becomes part of a note, or of a tag that is read by other words than its own (`ActualText` or an alt text), where nobody would hear it. There it gets a tag of its own, or stays hidden when that tag has no clear place.

**A heading level** always gives the line a tag of its own. A level that would skip one becomes a paragraph, and `review.md` says so. When a line became a heading, bookmarks that the pipeline made are made again. Bookmarks that came with the PDF are never changed.

The log lists every line under `restored_hidden_lines`, with `done`, `joined`, `role` and, for one that stays hidden, `why`. `review.md` lists them under "Hidden Lines Read Aloud Again", with the person who chose a line and the day.

**The finished PDF is checked too.** `verify.py` finds each of these lines again by its page, its words and its place (`lib/restorecheck.py`), and checks that it is read once, by the kind of tag that the log names, and in its printed words: other words can come from the tag or from a mark in the page's content (`/ActualText`, `/Alt`, `/E`). The result is a row of `review.md`, and a line that isn't read so has "Check this line" beside it.

## How it carries out the AI's decisions

- **A RoleMap entry for a standard tag** (for example the publisher style literally named `H1` → `H3`) cannot be written into the RoleMap, so it is carried out as a retype of every element with that tag. The review lists it as "retype (standard tag)" with the element count.
- **Text rules** (running heads, page numbers) match the run's text with spacing normalized (double spaces, leading and trailing spaces). A running head split into several runs is hidden as a whole when all its runs sit in the rule's band. A rule without a band looks at each run by itself, so a head that OCR drew in several runs is read as one printed line there: it is hidden when it is the page's first line (last, for a footer rule) and the pages around it show that it is a running head. Otherwise it stays and is listed ("it may be a heading"). A rule that matches nothing is reported, not silently dropped.
- **Decoration drawn by a shared Form XObject** (for example a junk text grid repeated on many pages) is hidden inside the form when a text rule matches every run in it, and its tags leave the tree.
- **Captions** on a page with several figures are tied to the figure right next to them: above or below, at most 40 pt, overlapping horizontally. Two equally close figures, or a caption inside a figure's area (a panel letter such as "a"), stay with the reviewer. Position-paired captions are listed in the review.
- **Figures that become text**, **Labels and subtitles read with their title**, **Tags that leave a table**, **Captions of tables and lists taken apart**, **Contents entries that stand in a list** and **Tables** (below).
- **`headings_kept`** names headings that are right as they are. Nothing is carried out for it: it tells a heading that was looked at from one that was left out (see [Headings the answer leaves out](digest.md#headings-the-answer-leaves-out)).

### Labels and subtitles read with their title

A chapter's label ("CHAPTER 3"), title and subtitle are often three tags, so a screen reader announces one chapter two or three times. `join` names a line and the heading it belongs to: `{"obj": "…", "into": "…"}` (#227). The line's text moves into the heading's tag, which keeps its level, and the empty tag goes. `merges` does the same for whole styles.

- **The words are read as printed,** from the top down and from left to right. No printed text changes, and the bookmark of the heading says the whole title. A PDF that has bookmarks of its own keeps them.
- **Both stand together:** on one page, in the same part of the tag tree, with nothing read between them but other lines that go into the same title.
- **A title of several lines** can have a paragraph for each line. A line then joins the title past the paragraphs that joined it before, but only when all of them are printed as one title: at least 1.15 times the size of the book's text, in one font and size, evenly and closely spaced, each line under the one before it, and at most 40 words together. Centered and indented lines count as under each other when at least half of the shorter line is; a line in another column isn't. The lines before a line that doesn't fit are still joined. Otherwise a paragraph is never stepped over, so the text of the chapter can't follow its title or subtitle into the heading.
- **Never in a table or a list,** at any depth.
- **No level is skipped because of it.** An H4 subtitle with an H5 below it stays when the title is an H2. The levels are those after the other decisions of the same work order, and the line's own level is also the one it had before: when the same order makes that H4 a paragraph and joins it, both decisions are refused. This also holds when the H4 becomes a paragraph through its style (`rolemap`), and when the join is refused for another reason. The other tags of that style still change.
- **The line takes the level of its title** when the work order gives the title a level (`retype`, `rolemap` or `headings_kept`) and the line none. When chapters become H3 inside their parts, a label or subtitle that the auto-tagger made an H1 or H2 is still read as part of its title.
- **Otherwise a line never goes into a heading below it.** An H2 label isn't read as part of an H3 title when the work order gives the label that H2, or gives neither of them a level.
- **The only H1 of a book never disappears into a lower heading.** An H1 doesn't count as one that stays when it is itself joined to another heading, or when the same work order makes it a contents entry, a note or a list item.
- **A book has no second title because of a refused pair.** When an H1 can't join another H1, for example because it stands in another part of the tag tree, it becomes a paragraph: the AI said that it is part of that title. The title stays the H1. The line keeps its level when the work order or a person gives it that level by name, when a heading after it would skip a level, or when the pair itself is faulty. It stays a paragraph when the same order gives every `P` another type (`rolemap`): that is meant for the book's own paragraphs. `review.md` lists it under "Headings the pipeline made ordinary text", and the refused pair under "Decisions Not Applied".
- **The line must read like part of a title.** A paragraph counts only as a chapter label ("CHAPTER 3") or, printed after the title, as a subtitle: at most 15 words and 120 characters, not several sentences, and no period, comma, semicolon or colon at the end. Whatever its tag, a line is refused when it is a byline ("by …", "Photos by …", "As told to …", "— Ann Example"), several sentences, more than 40 words, or a number alone after the title. A name alone looks like a subtitle, so check the pair's card on the review page.
- **Bookmarks of the PDF keep their place.** When one points at the tag of a line that was joined, it points at the heading instead.
- **What stays as it is:** a line in another language than its heading, one with a spoken text, a link or an ID of its own, one that holds tables or other blocks, and a line named for two headings.
- **A pair that doesn't fit is refused** and listed with the reason. Those carried out are in `review.md` under "Labels and subtitles read as part of their chapter's title", and each has a card on the review page.

### Chapter labels joined automatically

A chapter label that stands alone in a paragraph directly above its title is joined to it without a decision of the AI (`lib/labeljoin.py`): "CHAPTER 3" and "The Harbor" are read as one heading, "CHAPTER 3 The Harbor". The rules above apply here too. In addition, a pair is joined only when all of this holds:

- **The label is only a label:** a word such as Chapter, Part or Appendix with its number or letter, and nothing else in the paragraph.
- **The title is a heading with words of its own,** and doesn't begin with a label already.
- **The title doesn't name a section that later steps look for,** such as "Bibliography", "Index", "Notes" or "About the Author". They know it by these words alone, so "Appendix B" above "Bibliography" stays a paragraph, and the entries below still get their tags.
- **The label is printed as the line above the title,** in the same column, close to it, and with no text between them.
- **It is no running head:** no other page has the same label among its first lines, whether it is printed on one line or on two ("PART" above "II").
- **Nothing else was decided about the two:** the work order names neither of them, except for the title's level, and none of its hiding rules takes the label.
- **Both are ordinary text of a chapter:** neither stands in a table, a list, a note, a contents entry or a picture, or on a page of the contents, the notes or the index. The label is no link, neither has a spoken text of its own, no tag inside the label, at any depth, has an `/ActualText`, `/Alt` or `/E`, and no such mark in the page's content gives the label other words.

What a tag is follows from the whole way through the role map, with this order's changes in it: a style can lead to another style and only then to a heading or a paragraph. When that way goes in a circle, for one of the two or for a tag around or inside them, the pair is left alone. A bookmark made from the joined heading keeps the space between "CHAPTER" and "3" when the label is printed on two lines.

The steps that look up a heading by its words, such as those for the contents page, the endnotes and the bibliography, read the title without its joined label: an entry or a line in the notes that says "Harbor" still finds "Chapter 2 Harbor".

The log's `joined` marks these pairs with `auto`. `label_joins` lists the pairs that were left alone, with the reason. A label that was hidden by mistake and is read again ([Hidden lines that are read aloud again](#hidden-lines-that-are-read-aloud-again)) is joined in the same way.

**`keep_apart`** holds the pairs that a person kept separate on the review page ([Chapter labels and their titles](review-page.md#chapter-labels-and-their-titles)): `page`, `text` (the label), `into` (the title), `by` and `on`. The label then stays a paragraph above its heading. The AI can't give this key: it is dropped from its answer.

- **A choice holds for one pair only:** this label above this title. When the entry names another title, it is rejected (`rejected` in the log, `keep_apart`), the pair is joined, and the review page says that an earlier choice named another title.
- **A PDF edited by hand** keeps a choice only when exactly one such pair stands on the page it moved to. When the title was changed, the label is gone, or the pair stands there more than once, the choice is listed as not carried, with that reason.

### Spaces in joined headings

The printed lines of a joined heading often have no space character between them, so a screen reader can read "OneA" where the page shows "Chapter One" above "A Documentary Biography". The pipeline adds the missing space without a decision of the AI (`lib/apply_joinspace.py`). The word beside the gap gets a Span whose spoken text is the same characters and one space ("One "). The page and its text don't change.

- **Only where two printed lines meet.** Words that touch on one line are left for a person.
- **All places of a heading or none.** When something speaks against one place, the whole heading stays as it is.
- **Never on the whole heading:** that would hide the languages, links and joined words inside it. A word with a language tag or a spoken text of its own isn't used, and no line-end hyphen gives way to a space.
- **A publisher's own mark on the printed spaces is no obstacle** when its spoken text is only white space or control characters, such as a tab and U+0007. The mark stays as it is. A mark with any other sign, also an invisible one such as a soft hyphen, leaves the heading for a person.
- **Only in a PDF whose text layer marks its word breaks with spaces.** When fewer than one in ten has one, or that can't be counted, a single added space wouldn't be enough. A heading with no space in it at all is left for the same reason.
- **Left as it is, too:** a heading on more than one page, one whose text is drawn by a form inside the page, one that already has a spoken text or a description, one with a picture or an empty link inside, rotated text, and a gap whose signs don't show whether a space belongs there.

A heading gets all of its spaces or none. If an error stops the write partway, the tags, their index and the records go back to what they were, and the heading is left for a person. If they can't go back, `apply.py` stops without writing a PDF.

`verify.py` reads each of these spoken texts again in the finished PDF. The log's `join_spaces` holds how many headings got their spaces and why the others didn't. `review.md` gives the number, and lists every joined heading in which words still touch with **CHECK**. `review.html` has a link to that list under "Ready to Ship?": "Listen to 3 joined headings".

### Running heads that a rule could not hide

On a scan the auto-tagger can tag a running head as a heading. When the AI writes a rule to hide it and the rule hides nothing, the line would stay a heading and break the outline (#227). It becomes a paragraph instead (`lib/unhiddenheads.py`), only when all of this is true:

- **The rule is for a header or footer,** covers the page, and hid nothing. Its pattern takes the whole line, and doesn't take just any line. A rule for the top or bottom of the page counts only for a line that stands there.
- **The audit's own test calls the line a likely running head** (`running_head` "likely" in the digest). That test runs on scans only. It marks a heading only when the heading's own marked text prints the repeated line. The heading must also be the page's top line itself: a title further down with the same words stays a heading.
- **Nothing names the line itself:** it isn't in `headings_kept`, `retype` or `join`, and no person kept it or gave it a level.
- **The outline doesn't need it:** it isn't the book's only H1, and no heading after it would skip a level. This is judged after `merges`, which can fold the book's other H1 into a lower heading.

The line stays a paragraph when the same order gives every `P` another type (`rolemap`).

The line is still read aloud, so "running head … was not hidden" stays in the list for a person. The entry names the pages where the line is likely still read first. `review.md` also lists the line under "Headings the pipeline made ordinary text", with the rule's number.

**A rule with nothing left to hide** is not on that list. When the line that a rule names was marked as decoration in the PDF already, on every page of the rule, screen readers skip it and nobody has to check the rule. It is recorded in the log's `rules_already_hidden` (the rule's number, its label and its pages). When one of these pages has no such line, or still has text that fits the rule and is read, the rule stays on the list. Such a rule still counts as one that hid nothing, so the test above looks at its running heads too.

### Figures that become text

Some files tag printed text as a figure with a description such as "Illustrations". When a decision gives such a tag a text type (one tag, or all tags of a style), a screen reader would still say the description and never the printed words (#227). So the description goes with the type:

- **The alt text is taken away.** A spoken text (ActualText) is taken away too, unless it is what is printed there: only spacing, letter case and line-end hyphens may differ. A spoken text that this run wrote stays.
- **Where the page can't replace the words, both stay as they are:** no character is printed there, such as an initial that is drawn; at least half of the characters can't be read; or the words are what is printed plus a drawn first letter ("Hello", with the "H" as a picture).
- **A figure that a later step makes text,** such as a caption, is treated the same way.
- **review.md says what was taken away,** with the pages, under "Elements Retyped by the AI" (after "Headings" when the whole style was changed). If such a tag also held a picture, its old description can be read there.

### Tags that leave a table

A table may hold only rows, row groups and one caption at its start or end. When a decision turns a table's caption (or a tag of the publisher's own style) into another type, such as a heading, a paragraph or a note, the tag moves out of the table, with its text, its links and its place in the index.

- **The page decides the side.** Text above the table's rows goes just before the table, text below them just after it. That counts only when the text stands in the table's own column, and no row of the table stands on a page before it (for before) or after it (for after): a line in the next column, or a "continued" line on the second page, would otherwise be read in the wrong place. When the page can't tell, the tag's place among the table's rows does: first goes before, last goes after.
- **What can't be placed stays a caption.** That is a tag between two rows whose place on the page doesn't tell the side either, a tag in a table with a spoken text of its own, and a row or row group given another type. The tag keeps the type it had, and the decision is listed for a reviewer with the reason.
- **Every moved tag is listed** in review.md's "Tags Moved Out of a Table", with its page, its text, its new type and where it is read now.
- **Faults of the original are not moved.** A tag that was already wrong in the table is listed for a reviewer, one item per page.

### Captions of tables and lists taken apart

When a table or list is taken apart (`flatten`), its caption has nothing left to belong to (#227).

- **The AI decides what it is,** with a `retype` in the same work order: a heading when it names the text that follows, otherwise a paragraph. No other type is accepted.
- **The request that decides the table decides its caption.** When a table is decided in an [additional request](digest.md#additional-requests), what the first answer or a request about headings says about its caption is dropped, also when the caption is listed among their `elements`. `validation.json` lists it.
- **The same words get the same level.** An additional request sees only its own tables, so several of them gave the caption "DRILLS" several levels, while the book has "DRILLS" as an H5 in a hundred other places. After all answers are joined, such a caption gets the level that most headings with exactly its words have (`lib/captionlevels.py`). At least two other headings must have these words, and more than half of them that level. Otherwise the caption keeps the level it was given. It also keeps that level when the other one would skip a level, or skip more, at the heading before or after it. The digest gives the pages of a table and not the caption's place among the headings there, so the new level must fit next to every heading that can be its neighbor. Of a list it gives the first page only, and headings can stand inside a list, so the caption of a list keeps its level unless the digest lists it among its `elements` with a page of its own. Where the tags aren't read in the order of the pages, the caption keeps its level too. Other captions don't count, a caption that became a paragraph stays one, and this comes before a person's review. `run.json` lists the captions in `more_passes.caption_levels`.
- **The finished tag tree has the last word on that level.** Only the tree shows which headings are read before and after the caption, once lines were joined, hidden or made contents entries. Such a `retype` therefore keeps the AI's level beside its own (`"type": "H5", "ai_level": "H2"`). `apply.py` compares both with the headings beside the caption, before it builds the bookmarks and again after the last step that changes a tag. When the new level skips more levels than the AI's, the caption gets the AI's level back. The log's `caption_levels` lists those that `kept` the new level and those that were `reverted`, and `review.md` names only the captions that have the new level in the finished PDF. A person who approves or changes the level on the review page takes `ai_level` off the entry, so a person's choice is never taken back. The AI can't set `ai_level`: `decide.py` removes it from every answer. An order without it is carried out as it is.
- **The page of the caption is its own.** The digest gives only the first page of a list, and a caption can stand pages later. The audit keeps each caption's page, words and style in `fulltext.json` (`captions`, never sent), and the card, its page images and `review.md` use them (`lib/captionplaces.py`). For an older audit the page comes from the finished PDF's headings.
- **Without a decision it becomes a paragraph,** and `review.md` lists it under "Captions of lists and tables taken apart".
- **A table that stays keeps its caption.** A decision about the caption of a table or list that isn't taken apart is dropped by the check, and the same holds when `apply.py` refuses to take the table apart. This also holds when the digest lists the caption among its `elements`. In an answer to a prompt before v20 such a caption can still be decided, because that prompt didn't say which table it belongs to.
- **Its style can't be mapped either.** While any such caption stays, a `rolemap` or `notes.styles` entry for its style is dropped, because it would take the caption out of its table. When the digest doesn't say which style the caption has, this holds for every style that maps to `Caption`. The other captions of that style can still be decided one by one with `retype`. `captions`, `toc` and `lists` with that style pass over such a caption: it is not tied to a figure and becomes no entry of a list.
- **A list that can't be taken apart keeps the captions of the lists inside it too,** except those of a list that is taken apart by its own name.

### Captions of hidden decorative pictures

Some publishers tag a small icon as a figure and the line beside it as its caption. Once the icon is hidden as decoration, that line is a caption of nothing. The pipeline makes it a paragraph without a decision of the AI (`lib/apply_captions.py`). Only the tag's type changes.

This happens only when all of this holds:

- The caption's group in the original holds pictures and this one caption, on one page, and nothing else.
- The work order or a person names each of these pictures as decoration, and each was hidden whole.
- No decision names the caption, and it isn't numbered ("Figure 3").
- In the finished PDF, the caption still stands alone in its group.

`review.md` lists these captions in their own section, "Caption text beside hidden decorative pictures", and a line under "Ready to Ship?" in `review.html` gives their number and pages. Nobody has to act on them unless one starts a section. A person then sets its heading level in the PDF's tags.

### Contents entries that stand in a list

An auto-tagger often makes a contents page a list, and the AI then names the list's items (`LI`) as the contents entries. A list can't hold contents entries, so the contents list takes the list's place (#227):

- **Every item is an entry:** the list itself becomes the contents list. Its ID, language, spoken text and whatever points at it stay with it. Its list numbering goes, and the printed numbers stay in the text.
- **Only some items are entries:** the list is divided, and the contents list stands between its two parts, in the same reading order. The second part keeps the list's numbering style and language. The ID stays on the first part that remains.
- **A caption** right before the entries goes with them.
- **Lists inside lists:** a list of entries inside an entry becomes a contents list inside that entry.
- **An item's label and body:** the label stays, and the body's text goes straight into the entry. A body with a language, an ID or a spoken text of its own stays as a plain tag (`Span` or `Div`).
- **Refused:** dividing a list that has one spoken text for all of it. The list stays as it was, and the decision is listed for a reviewer.
- **The pages are named** in review.md's "Contents Entries That Were List Items". No word moves, so nothing has to be done there.

A contents page whose printed lines can be read is then [built again from them](#contents-pages-built-from-their-printed-lines), as before.

### Tables

The work order (`tables`, worked out in `lib/tablegrid.py`) reads a table's rows as title, header, group, repeated header or note rows, and its left columns as headers.

**Title and note rows:**
- Title rows become the table's one Caption: two title lines, such as "Table 3" and a subtitle, make one Caption, not two. A table that already has a Caption keeps it, and its title rows are not taken out (the reading is rejected for a reviewer).
- Note rows become a paragraph right after the table. A note cell's paragraphs move out as they are, and any loose text beside them becomes a paragraph of its own, so no paragraph ends up inside another.
- A title or note cell's spoken text (ActualText), alt text or language stays with its own text, on a Span; on a Div when the cell holds paragraphs, since a Span can't.

**Header cells:**
- Header cells become TH with a Scope. A TH the reading doesn't name goes back to TD, and an empty cell never heads anything.
- **Column names printed again** at the top of a later page stay headers even when the reading doesn't name that row (#227). The same words in the middle of a page stay data, and the report lists the row for a person.
- **A table that prints no column names** (`no_headers: true`, with no header rows or columns) has every cell read as data, so a first row the tagger took for headers is set back (#227). The report lists it, since it may carry on the table before it. A reading with neither headers nor that mark is still refused.
- A cell that names a header which leaves the table, or which the reading turns into a data cell, stops naming it.
- Where a Scope can't say it (section rows, two levels of column header, a row header spanning rows), each data cell lists its headers by ID.

**A reading that doesn't fit the table** is rejected for a reviewer, and the table stays as it was. That includes:
- a cell that spans down into a title or note row ("a cell in row 12 spans into the note row")
- a group or repeated row number that is not in the table
- a title or note row whose text has no page in the tag tree
- a title or note row that holds a link, or something other than cells
- a table that already has a caption, when the reading names title rows
- header rows that leave no data rows, or header columns wider than a data row

The review page runs the same test when a table's choice is made or changed, so the reviewer sees the problem on the card before Finish review, not in the report afterwards. The AI's own readings that don't fit are dropped by the same test and listed as not accepted. The PDF is tested again when the work order is applied, which also catches what the page can't know: text in a form that can't move, or a PDF audited before the page kept each table's cells ([Review again](review-again.md)).

One rejected table never stops the others. Spans are counted when placing cells.

The digest shows the AI up to 14 rows of each table: always the top 4 and the bottom 2 (where a source note sits), then the rows holding one thing (a title, a group label) in order. Tables split across pages into separate Table tags are not joined: no sample has one, so it could not be tested.

## Checks and cleanup

### Fonts

Fonts are checked; the only font change is the invisible OCR layer's (above). `verify.py` lists:
- fonts that are not embedded
- fonts with no ToUnicode map
- fonts whose embedded program holds only the `.notdef` glyph: every character drawn with them is undefined (PDF/UA 7.21.8)

`review.md` explains each one and what the reviewer must do, and has a row for undefined glyphs in invisible OCR text. A font program that cannot be read is a CHECK ("every embedded font program could be read"), never a pass: unread means unchecked.

A missing ToUnicode map is not flagged for a simple, non-symbolic font whose encoding is WinAnsi, MacRoman or MacExpert with no `/Differences`, because its characters are fixed by that encoding. It is flagged when the encoding is missing, custom, or has `/Differences`. This needs `fonttools` (in `requirements.txt`).

### Untagged content

`verify.py` counts every text, path and image that is neither tagged nor an artifact (a form XObject once, as checkers do; an image drawn inline in the content stream counts as an image, as an image XObject does: before #93, inline images were never counted). `review.md` lists the pages with the most, with a separate row for untagged paths.

- Untagged text is marked as decoration only in the two `artifacts.untagged` cases.
- Untagged paths only by the path rule above.
- Untagged images never.

**Whose untagged content it is** (#223 A1 and A4): verify also compares the result with its input (`verify.input`: its
role, `original`, `intake` or `handedit`, and its sha256; run_api.sh passes `--role`) and records:
- `verify.untagged_input`: the input's own untagged characters by page (`chars`, `char_pages`, every page), and its
  untagged objects on the pages where the result has any (`objects_on_pages_read`, `object_pages`: only those pages are
  read, to keep verify fast);
- `verify.untagged_added`: what the run itself left untagged that the input had tagged (characters, objects, and marked
  runs no element owns), with its pages.

The safety check "All content tagged or marked as decoration" is then:
- **OK** when nothing is untagged;
- **Not Met** when the run added nothing untagged and the rest is the input's own (an original's or a hand-edited
  PDF's): a person tags it or marks it as decoration in Acrobat and brings the PDF back;
- **Not Checked** for a run made before this comparison;
- **Failed** otherwise: the run added untagged content, the count is missing, the input is not the file the record names,
  a language tag is outside the tree, or intake's own tagged result has anything untagged.

A page with no tags at all that holds a drawing is wrapped as a Figure (above), never hidden.

### Empty tags

Empty tags are removed when proven empty, whether the source or the run emptied them: nothing under the tag holds content, it carries no Alt, ActualText or E, and nothing in the file uses it.

- The pass repeats until nothing changes: removing a child can empty its parent (a flattened grid unwinds paragraph → row → table).
- Table cells and rows are never removed one by one; a table goes only when every part of it is empty.
- A tag kept only because something uses it (a ParentTree entry in use, a named ID, a /Ref, a bookmark), or because it carries spoken text, alt text or an expansion, is a CHECK naming the reason.
- An ID keeps an empty tag only when something names that ID: an attribute of a tag (a cell's `/Headers`, one ID or several; a list's `/ContinuedFrom`), the class map, or a structure destination. The ID index alone doesn't keep it: when the tag goes, its index entry goes too (below).
- A ParentTree entry keeps an empty tag only when something uses it. An entry is unused when no object the file still reaches gives its key (`/StructParent` or `/StructParents`; a link that is on no page, and that nothing refers to any more, is dropped when the file is saved), or when every page and form that gives the key was read and none draws that marked content, a form drawn there without a key of its own included. An unused entry is cleared together with its tag, and counted in `review.md`. When that can't be told (the content can't be read or is damaged, or a property list is missing), the entry counts as in use.
- Spoken text (ActualText) that is empty, or only white space such as a line break, doesn't keep an empty tag. One exception: when the text before and after the tag, in the order of the tags, stands in one paragraph with no space between that is heard, white space stays, so that its removal never joins two words. It also stays when that can't be told.
- On the cells and rows of an empty table, any ID, any ParentTree entry and any spoken text still counts.
- Each removed empty heading is tested: if no other heading on its page has text, `review.md` says the title may be lost.
- Empty captions, figures, links and list items are listed.

The pass runs before bookmarks are built.

### Text drawn inside a form

Most collection PDFs draw their text inside a form XObject (741 of 764): the page's own content only draws the form, and the tag tree points into it with `/MCR … /Stm`. The executor reads and moves that text as it does the page's own (#166):

- **Each character knows which stream drew it.** The page reader records, for every character, whether its marked content is the page's own or which form's (`lib/plumb_fix.py`), so a page run and a form run with the same number are never mixed. A marked-content sequence that names its properties (`/P /MC0 BDC`) is read too.
  - Inside a form XObject the same holds: a form's runs are found by searching its bytes for `/MCID`, as before.
  - A form whose bytes show a named property list is read operator by operator through its own resources, so its words are placed, its running heads can be hidden and its runs are tagged like any other form's (`lib/tagfix.form_mcids`; the executor's text splits in `lib/mcsplit.py` take the stream's resources too).
- **Reading:** a heading, a table cell, a list label, a link's text and the text of any tag are read from their form runs, so tables get header cells, headings get bookmarks, and links are tied to their own text.
- **Moving:** a run that moves to another tag (a merge, the contents list, the one-item list rule, a table's title or note rows, a second Document root folded into the first, a link) takes its entry in the form's own index with it. The move is refused, with its reason, when the form has no tag entry or is drawn in several places ("the text is drawn inside a form used in more than one place").
- **Text rules:** a running head or page number inside a form becomes decoration inside that form when the form is drawn once, directly from its page, outside the page's own marked content, and has no spoken text of its own; otherwise the match is refused with its reason and is not counted as matched. The line guard reads every stream's characters on the line.
- **The index repair** also fixes the form's own index, for a form drawn once.
- **verify.py** reads a heading inside a form as text, and checks reading order on form runs.

### References to nothing

On every PDF, the executor first removes references in the tag tree that point at text not drawn where they say (#168), as intake does after the auto-tagger. See [Intake](intake.md#5-auto-tag).

### A reviewer's corrections of the OCR text

When a reviewer corrected a page's OCR text (#210), the executor writes the corrected words into the hidden OCR text (#215), whichever program made it (#224), or gives them as spoken text where the letters can't be followed to what draws them. A page whose OCR text changed since the correction is deferred. See [Correcting a page's text](review-ocr.md#correcting-a-pages-text).

### Tag-tree index cleanup

This runs last. A ParentTree entry that points at a tag no longer in the tree is cleared: the entry becomes null, and its key stays. An IDTree entry that points at such a tag, or at nothing, is removed.

These come from the source file, or from tags the run removed (for example running heads that carried IDs). Nothing on a page, no text and no reachable tag changes. `review.md` lists every entry cleared.

Then a graphic reused in several places loses a claim on the index that it doesn't use (`/StructParents` on its form XObject; veraPDF rule 7.20-2). The claim is removed only when all of these are proven, and is left alone otherwise:
- the form is drawn more than once, counted from the pages' content, forms inside forms and inherited resources included
- neither it nor any form inside it gives a marked-content ID, inline or through a named property list
- its index entry is empty or missing, and no other object uses the same key
- no tag points at the form

`review.md` lists each one with its pages, under "Reused graphics that claimed a place in the tag tree". See [veraPDF](verapdf.md#executor-fixes) for what a pass on the rule doesn't show.

### Second top-level headings

An auto-tagger can tag several headings on a page as titles (H1), and the AI's list of level changes sometimes misses one of them. In a
PDF that intake tagged, the executor gives such a heading the level the AI gave to the others of its kind (#227). It does so only when
all of these hold:

- the PDF would otherwise have more than one H1. The first one, in reading order, is never changed
- the AI gave another heading on the same page a level from H2 to H6. That heading had the same tag, and has the same font and size
  (within 3%)
- every such heading on the page got the same level
- the AI's decisions don't name the heading. When a person changed or turned down the AI's level for it, it stays as the person left it

Each one is listed in review.md under "Second top-level headings given a level by rule", in one row per book under "Deferred", and in
"Review again" under ["Headings Set by a Rule"](review-page.md#headings-set-by-a-rule), where a person confirms or changes the level. An H1 that is still
one too many stays, and the check "Headings: exactly one H1 (the title)" names the pages.

### Structure checks

`verify.py` and `review.md` check for:
- empty tags (an empty table cell is not counted)
- a paragraph holding nothing but figures
- a caption not grouped with a figure
- a link whose description is only a URL, except one that said "link object" and was [named by its address](#links-that-say-link-object)
- a table whose every cell is empty
- a tag-tree index entry (ParentTree or IDTree) that points at a tag no longer in the tree (dangling). Stale entries (marked content no longer drawn) are counted beside it.

### What the executor never does

The executor never recolors text, rewrites words (apart from OCR-word readings, page readings and the reviewer's corrections of the OCR text, see [OCR words](ocr-words.md) and [CJK OCR](cjk-ocr.md)), invents MathML, creates form fields, replaces figures, or rewrites the alt text the work order supplies. Contrast, OCR quality, forms, math, reflow and color-only meaning stay with the reviewer. `verify.py` lists low-contrast text for the reviewer (see [Text contrast](verapdf.md#text-contrast)).

## How the report writes pages and missing values

### Page references

Page references in `review.md` use the PDF page as the key, because the checker, Acrobat and the executor all count the file: `PDF 16 (printed 3)`.

- The printed label comes from the remediated PDF's own page-label table, and appears only when there is one and it differs. A non-numeric label counts too: `PDF 1 (printed Cover)`. A PDF with no labels shows the PDF page alone.
- Ranges: `PDF 7–234 (printed 1–221)`.
- **A tag with no page of its own:** if it holds a figure or other content, it takes the page of the figure inside it, else of the first content inside it. If it is empty (a kept empty tag, for example), it takes its parent tag's page: one step up, never a Sect that only stores the page it starts on. If that is missing too, the review says `page: not on this tag`.

The executor's own sentences, rejections and deferral reasons use the same form; `record.json` and the logs keep plain PDF page integers. The AI's sentences are quoted as written, never rewritten. The prompt asks it to cite pages the same way, and a deferral's optional `pages` field is shown in the standard form beside its sentence.

### No bare "unknown"

`review.md` and `summary.md` never print "unknown", "?" or "None"; a missing value says why:

| Missing | Shown as |
|---|---|
| a header cost or token count | "AI request did not finish" |
| the cost, for a reused saved reply (`REPLY=`, `FROM=`, a review's re-apply) | the original AI request's cost: "AI cost $0.256 ($0.0006 per page), from the original AI request on October 26, 2026 · this run: no new AI request", or "AI cost not recorded" when no original cost is kept anywhere; tokens: "saved reply reused, not counted" |
| a run start time, model or prompt | "not recorded" |
| a count the verify file or the log left empty | "not counted" |
| heading text or style | "(no text)" / "(no style)" |
| an artifact label the AI did not give | "(no label given)" |
| a rejection's reason | "(no reason recorded)" |
| title or language | "not set" |

`record.json` and the logs keep a missing value as `null`. Quoted text (the PDF's own words, the AI's sentences) is printed as written, question marks included.

## Work order rules

- **Elements are referenced by object number in the original file** (`"18592 0"`). That works because `apply.py` changes everything in memory and saves once.
- **`source.sha256` must match the input file,** or `apply.py` refuses to run.
- **Each operation checks its target first.** One that doesn't fit is **rejected and logged**, never half-applied.
- **Targets are whitelisted.** Work-order text is only ever data: never executed, never written into page content.
- **A value of the wrong kind** (a list where a name belongs, text where a list belongs) costs only its own entry, never the whole answer (#227): it is dropped with the note "a value of the wrong kind" and the other entries go on. A whole field of the wrong kind is dropped the same way. A field that is `null` counts as left out, without a note.
- **Values worse than doing nothing are dropped** by the check (`lib/workorder_check.py`), from the AI's order and on the review page's card alike (#59):
  - an empty `document.title` ("empty title"): an empty /Title fails WCAG 2.4.2 and PDF/UA;
  - `actual_text` with empty text ("empty spoken text"): the passage would read as silence;
  - a page range whose first page is after its last ("the first page is after the last"), in `move_section`, `artifacts.text_rules`, `artifacts.untagged`, `adopt_orphans`, `toc.pages` and `sections.notes_pages`;
  - pages that are neither a range nor, in `artifacts.text_rules` alone, a list of three or more pages in rising order, each in the book and named once ("bad page range"). One page is written `[8, 8]`;
  - a `toc` that would reach past the contents pages (#227), dropped whole:
    - its `pages` is anything but a first and a last page in the book, in order ("bad page range"): one page is written `[8, 8]`, and `[8]`, `[]` or `null` is refused, not repaired. Before, only `pages` was dropped, and the styles then matched the whole book;
    - it has no `pages`, and `item_styles` or `item_prefix` names a standard tag such as `P` or `LI` ("standard tag style in toc requires a pages range"). A publisher's own contents styles may still leave `pages` out;
    - it isn't an object, its `item_styles` isn't a list, or its `item_prefix` isn't text ("not a contents entry"). An entry of `item_styles` that isn't a name is dropped alone ("unknown styles");
  - a `move_section` whose `before_page` is inside its own pages ("it lands inside its own pages");
  - `alt` for a figure the same order marks as decoration in `artifacts.elements` ("the same order marks this figure as decoration").
- **`apply.py` checks `toc` again** (#227), whatever the order's source, and refuses it whole before it changes a tag. The contents pages then keep the tags they had, and the refusal is listed for a person. It refuses:
  - a bad `pages` range, or a standard tag with no `pages`, as above;
  - entries on more than 25 pages;
  - in a book of 20 pages or more, entries on more than 10 pages and more than a quarter of the book;
  - with no `pages`, more than 200 entries.

  The longest real contents measured covers 9 pages and 85 entries. These limits stop a contents that takes in the whole book, not a page range that is a few pages too wide.

### Deferral topics (`workorder_v14.md` and later)

Each entry in `deferrals` carries a `"topic"`, one of ten fixed names (`lib/topics.py`). On the report page, `"Page Furniture"` displays as **Running Heads and Page Numbers** (`lib/topics.py::DISPLAY`), while the stored topic string and work order keep `"Page Furniture"`. What each topic holds (under its shown name):

- **OCR and Text:** text layer quality, OCR, fonts, Unicode, split drop caps, garbled index text.
- **Languages:** language tags, passages in another language, Han-only runs.
- **Headings and Contents:** heading levels, split or repeated headings, bookmarks, contents pages and contents structure.
- **Tables and Lists:** tables, lists, bibliography, index structure.
- **Reading Order:** reading order, columns, sections out of order, tab order.
- **Figures and Alt Text:** figures, alt text, low-resolution images, captions, full-page scans.
- **Links:** links, destinations, link descriptions, nested links.
- **Running Heads and Page Numbers** (`"Page Furniture"`): running heads, page numbers, off-page text.
- **Tags and Structure:** empty tags, untagged content, pages with no tagged text, notes and endnotes (including note nesting and note links), elements outside the document's main container, Form XObjects, tag nesting.
- **Checks:** veraPDF as a whole, document metadata, a digest cut short (a deferral about one veraPDF rule takes that rule's area, matching `lib/topics.py`'s `VERA_RULES`).

- `lib/workorder_check.py` normalizes case and extra whitespace to the list's spelling.
- A missing or unknown `topic` never drops the deferral: its topic is set to `"Other"`. On replies made with `workorder_v14.md` or later, a drop note (`deferrals.topic`: "not one of the topics") is logged under "Decisions Not Applied"; older replies (such as `FROM=` reruns of `workorder_v8.md` or `workorder_v13.md` replies) land in `"Other"` silently so their `review.md` does not change.
- Figure requests (`figures_v5.md`) do not ask for `topic`: `lib/figpasses.py` stamps `"Figures and Alt Text"` on their deferrals when merging. `decide.py`'s own deferrals stamp `"OCR and Text"` (unsent OCR word sheets) and `"Figures and Alt Text"` (unsent figures).
- From `workorder_v17.md` and `figures_v5.md`, a deferral names its pages either in `"pages"` (every individual PDF page) or, for a continuous stretch, in `"page_range": [first, last]` (checked by `lib/workorder_check.py` and rendered as `PDF first–last`, with printed labels where present). Older work orders with `"pages"` only are read as they are.
- Automated checks, veraPDF rules and executor deferrals are mapped in `lib/topics.py` by identifier (row name, rule ID, or deferral key), never by keyword guessing.

### Figure requests

A figure request's answer (a PDF with more than 100 images, see [Files](files.md)) may hold only `alt`, `page_figures`, `artifacts.elements` and `deferrals`, each for the figures that request was sent. Anything else is dropped: "a figure request may only decide alt text, decoration and deferrals for its figures", or "not one of the figures sent in figure request K".

The first request's `alt`, `artifacts.elements`, `retype` and `actual_text` for a figure a figure request was sent are dropped ("decided in figure request K, which saw the image"). Its structural decisions (`captions`, `move_to_document_start`, `fix_figure_order`, `artifacts.untagged`) stay. The answers are merged into one work order before the other checks.

An [additional request](digest.md#additional-requests) (#227) is held to its own items in the same way: one for tables may hold only `tables`, `flatten`, `deferrals` and, for a table it takes apart, a `retype` of its caption, for the tables it was sent. One for headings may also hold `join` for its own lines, when the prompt is v20 or later. Its deferrals name their items in one more field, `objs`, which is removed after the check.

Figure requests go out up to `AI_PARALLEL` at a time (default 16). An interruption (Ctrl+C in a terminal run) sends nothing more and waits for nothing already sent; the requests already sent count at their worst case. When the per-PDF limit has room for only some retries, which request is sent again depends on which asks first; with `AI_PARALLEL=1` it is the order of the requests. See [Sending](files.md#sending).

### A work order a reviewer changed

A reviewed work order (`REVIEW=1`) goes through the same checks as the AI's (`lib/workorder_check.py`) before it is applied, and carries `reviewed_by` ("Name on YYYY-MM-DD"). The AI's version is kept in `record.json` as `workorder_ai`.

The reviewer can also add entries the AI left out: a retype, alt text, table headers, a style mapping, the title or language, an OCR reading. They are written in the AI's shape, with `why` "added by <name> in review". The two rules about images the AI never saw (alt text past `--max-images`, readings of OCR words whose sheet was not sent) do not apply to a reviewer's entries. See [Reviewing the work order](review-step.md), which also describes the review's item and decision formats for a later front end.

### Section moves

`move_section` is one move `{"pages": [a, b], "before_page": c}` (prompt v8), or a list of up to 3 (v9). They are made in the order listed, each matched on the tag tree the earlier ones left, so a later move sees an earlier one's result. Each one the executor refuses is logged on its own (`move 2 (PDF a–b): …`). `review.md` gives one line per move made (`Move 1: Section on …`).

The section goes inside one that holds pages both before the moved ones and from `before_page` on. When several do, one with a part that starts exactly on `before_page` comes first (#227), so a section put back in pages another one skips goes inside that one.

The check drops, each with its reason:
- **a move where the audit finds no section read out of place** inside its pages or at the page it lands before. Of two swapped sections, either may be the one flagged. The reason reads "the audit finds no section read out of place in these pages or where it lands". Under v9 the AI asked for such moves in two earlier samples, and they only re-nested a section or left it where it was.
- a move past the third
- a move whose pages overlap another's
- a move that lands inside another's pages

It judges by the audit's full reading order (`fulltext.json`), or by the digest's lines for an audit made before that was kept. With neither, moves are not judged this way. The digest's lines give a section's first and last page only, so a section whose pages another one skips (#227) is known from the full order alone, in an audit made since that was added.

### One work order per reply

The AI sometimes writes a work order, then a correction ("This is the intended entry set:") and a second, complete one. Then the **last** block is used, exactly as written: it is the AI's final answer, nothing is merged, and an earlier block is never used in its place. If the last block can't be read, the run stops, even when an earlier one could be.

`review.md` marks it as a CHECK ("Model reply held one work order"), and quotes what the AI wrote before the last block. `record.json` keeps the full reply (`raw_reply`) and `run.reply_blocks`.

## Background

Before any API spending, a replay test confirmed that `apply.py` reproduces, exactly, a result made earlier by hand in a Claude Cowork session, from a written-down version of that session's decisions.
