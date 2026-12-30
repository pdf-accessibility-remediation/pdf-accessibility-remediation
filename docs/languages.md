---
title: Language tags
parent: How it works
nav_order: 5
---

# Language tags

Words and passages in a language other than the document's get a language tag (`/Lang`), so a screen reader switches
to that language's voice (WCAG 3.1.2, #118). This page covers how the tags are found, decided, applied, checked and
approved.

## How it works

1. **The audit finds candidates** (`lib/langcands.py`, `lang_candidates.json`): words with marks that English does not
   use (kahakō, macrons, ʻokina), runs in another script (Han characters, which are used in Chinese and as kanji in Japanese and hanja in Korean; kana, hangul, Greek, Cyrillic, …) and
   words outside the English word list (SCOWL 2020.12.07). Each printed form is one candidate, with every place it
   occurs. A publisher's own `/Lang` tags are listed too ("existing").
   - **A word that ends in a hyphen is joined with the next word** only when the hyphen is at a real line end (the
     line-end test below), or when the joined word is English (a real break the test misjudges, beside a drop cap or a
     narrow gutter: "prac-" + "tices"). Soft hyphens (`U+00AD`) at a real line end join the same way (#162), while
     staying out of the same-line `continuation` rule. A hyphen inside its line ("homes-abroad", whose second part some PDFs draw
     after the next line's first word) is no join: each part is a word of its own, as an unbroken word is.
   - **Italic words (#136; on by default since 2026-11-21).** An italic word of two or more letters, in Latin script,
     not a number or a URL, and not in the English word list, is a candidate even when it is short or capitalized:
     "gu" in "gu poisoning", "du" in "Ch. du", the first word of a foreign title in a bibliography.
     - **What it gives** (measured 2026-11-21 on four test books, the forms the rule adds: 643): 295 (46%) were tagged
       with a language.
       - By test book: 80% on a test book on Chinese architecture (its terms and titles), 65% on the large
         Japanese-subject test book, 18% on a third (mostly names of people and peoples), 1% on an English-language
         book with italic English titles.
       - No tagged form was English; about 29 were pieces of longer titles tagged one by one, 3 joined two things that
         don't belong together, and 1 had the wrong language, for the reviewer to catch as with any AI decision.
     - **What it costs:** the other forms come back as names (161), English (106) or "not a word" (69). Those are paid
       for in the language step's requests but add no rows to the review page: the reviewer decides only the tagged ones.
       Across 34 test books the rule adds about 5,200 word forms, a median of $0.23 a PDF at worst to send (at most $0.94).
     - `LANG_FINDER_RULES=-italic` turns it off for a measurement (testing only, see [Options](options.md)).
   - **Four more rules (#176, on by default since 2026-11-27).** Each can be turned off for a measurement with
     `LANG_FINDER_RULES` (`-brackets`, `-marked`, `-italic_english`, `-grow_english`, and `-grow_romanized` below).
     - **A bracket ends a phrase** (`brackets`): a parenthesis or other bracket between two words ends a candidate
       phrase, so "moxibustion (kyū)" is two places, "moxibustion" and "kyū".
     - **A marked word is a candidate even when its plain letters are English** (`marked`): a word with romanization
       marks, other accents or an ʻokina whose letters without the marks are on the English list ("hōe", "māras",
       "sūtra", "Hawaiʻi") is a candidate. The AI answers "english" for a loanword in roman type (sūtra, Mahāyāna) and
       gives the language for the rest. A word the list holds with its accent ("café") is English, as before. This
       replaces the rule of 2026-11-12 for marked words; words without marks keep it.
     - **Italic words on the English list are candidates** (`italic_english`, the wide version): the author's italics
       are the signal ("mono", "kami", "qi", "ki", "ja").
       - Such a word never joins a real candidate in a phrase, grows no title and counts toward no passage. An italic
         English title around a foreign word stays in pieces ("Studies of" + "mappoji" + "temples"), so the foreign
         word keeps the place it had.
       - Inside a real candidate's phrase or grown title such a word is a title word, as before ("Shin" of "Shin kokin
         wakashū").
       - These forms go last in the requests, so a dollar limit holds them back first ("italic words in the English
         word list").
     - **Growth crosses an English word between two candidates in one italic run** (`grow_english`): "yoi no sō" is one
       form, while an English word at the run's edge still stops it.
     - **A phrase in roman type crosses a line end too** (with growth on): consecutive candidates such as
       "Taishō Shinshū" / "Daizōkyō" enter the next run of the same element at a clean break, as an italic title does,
       so they are one word form.
       - Never at a phrase end, an opening bracket or quote, half of a word broken at a line end, or a piece of an
         English word the PDF draws apart ("princi" "ples").
       - Measured free on the 19 reference books: 421 phrases joined from 896 places, no character of a place lost
         (`runs/176-line-end-hyphens/round18/measure9/compare-final.txt`). A few joins hold a piece of a word broken
         without a hyphen ("nonmalefi cence"), as the two separate places did before.
     - **Growth takes a romanized word on the English list at a title's edge** (`grow_romanized`, on by
       default): in an italic run, growth takes an italic word of Hepburn or pinyin shape that the English list holds
       but that is no common English word ("chichi", "kami", "mono", "yulan"), and a particle before one ("to Nihon").
       - So "shinkō no chichi" and "Chūgoku igaku koten to Nihon" go out whole, not in pieces. Short English words
         never join as a particle ("Shugendō in Kyushu" stays apart).
       - Measured free on the 19 reference books: 222 of the 258 pieces joined; 299 word forms added and 450 gone
         (about $0.87 at worst to send); no tagged place lost, 216 tagged places part of a longer form now, so asked
         again.
       - It also lets a Hawaiian verse line in italics cross a slash into Hawaiian words the English list holds ("E
         maliu mai oe / i ka leo o ka pule"); English after a slash still never joins.
     - **What they add** (measured free on the 19 reference books, 2026-11-27):
       - 10,579 word forms in all, about $18.81 at worst to send and $11.56 expected; the median worst case is $0.99 a
         PDF, at most $1.91. The italic rule's added forms (9,498) are most of it.
       - Every place the saved answers tagged before keeps a place: 30,383 keep their word form. 456 became part of a
         longer form, mostly a foreign phrase ("saróng búlan", "Zoku honchō ōjōden"). 47 were split, mostly by the
         bracket rule ("moxibustion kyū"). No tagged place was lost, but those 503 places (456 absorbed, 47 split) need a
         new answer, asked in a paid language run or decided by the reviewer: on a rerun from saved answers they show as
         "No AI answer" rows until then.
     - **What they come back as** (a paid test on four test books with language_v4, 2026-11-27, $3.50 for 3,787 forms):
       - Of the italic rule's forms, 259 of about 3,440 came back tagged with a language: qi, kami, mono, saṃsāra,
         Bushidō, sushi, cited words such as *adobe*.
       - Most of the rest are italic English titles and front matter, answered "english"; these add no review rows.
       - Marked words come back tagged (hōe, māras, undō) or as names (Taishō, Śiva), and loanwords in roman type as
         English (Mahāyāna, sūtra).
       - No wrong language was found among the tagged forms.
       - A narrower italic rule (common English words only beside other foreign text) would send about 18% fewer forms
         and miss a few cited loanwords; the wide one is on.
     - **language_v4 against language_v3** (a paid check on six test books, $17.61; a test of the prompt, its answers
       never used as saved answers): of 13,470 forms with a v3 answer, 1,066 came back different.
       - Most go both ways about equally (Central Bikol and Bikol, Javanese with and without "-Latn", Japanese
         organization names as a name or tagged). Italic loanwords now come back tagged, as the Italics rule says
         (vajra, oni, shoji, bunraku).
       - One kind moved one way only: 22 roman-type words that the English list doesn't hold, all tagged by v3, came
         back English, after v4's line "a loanword in roman type is part of English". About half are in a general
         English dictionary (heiau, lomilomi, tokonoma: right by the rule); the other half are not ("wayang kulit" at
         41 places, kamishibai, shibui).
       - That line was dropped: a word is left untagged as English only when a current general English
         dictionary plainly lists it, and when unsure it is tagged (a loanword tagged is acceptable, a word of another
         language left untagged is not).
       - The prompt also names the specific language rather than its macrolanguage when the text supports it (Central
         Bikol bcl, not bik).
     - **A language written as the text "null"**: one reply in a later check of the revised prompt wrote it 43 times. The step
       reads it as no language when the answer's reason leaves the word untagged (english, name, indeterminate); with
       any other reason it stays an unwritable tag, a "No AI answer" row. All 43 read as no language.
   - **A comma or semicolon ends a phrase**: consecutive candidates in one run are one phrase up to a
     word ending in `,` or `;` (with any closing quote or bracket after it), and title growth doesn't step across one
     either, in either direction or over a slash. Lists ("topeng, wayang"), an author and a title ("Saitō, “Hōshasei”"),
     and two titles side by side are separate places; "Winesburg, Ohio" no longer takes in "Ohio".
     - **A period ends one too**, with the same quote rule, unless the word before it is a number ("1."),
       one or two letters ("K.", "St.", "pp.") or initials of one or two letters each ("D.T."). There is no list of
       abbreviations, so "vols." and "Mohd." end a phrase. Two sentences, or a Sanskrit title and the French one after
       it, are separate places. `!` and `?` don't end one: titles carry them ("Kōgai o Nogasuna!").
     - **A colon doesn't end one inside a line:** "Higashikuni nikki: Nihon gekidōki" is one title with its subtitle, in
       one language. **A colon at a line end does end a title,** since growth into the next run stops at any phrase end
       (", . ; : ! ?" or a closing bracket or quote), as before.
     - **Inside quotes a comma doesn't count** (“Hyakunin isshu, Sōgi shō” stays one place): from a word opening with
       “ " « to the first word after it carrying ” " » within ten words. The comma on the closing word itself still
       counts ("Kanada,” Genchi ni Miru" is two), an opening quote with no close nearby is no span, and ’ (as in kan’yō)
       never counts as a quote.
     - A whole-run passage stays one place whatever its punctuation, and the joined reading of OCR pages already breaks
       its stretches at `, ; :` where the run changes; inside a run of several words the rule applies there too.
   - **A word broken by a hyphen at a line end** is checked joined, both without its hyphen ("infor-" + "mation") and
     with it ("long-" + "standing"); English either way, it is no candidate.
     - The form with the hyphen counts only when each half has three or more plain letters and the joined word does
       not have the shape of romanized Japanese or Chinese, so a romanized word split into English-looking syllables
       ("keg-" + "are" for *kegare*) stays a candidate.
     - A broken word the PDF also prints whole somewhere stays a candidate ("bum-" + "bye" where *bumbye* is printed
       whole; `langcands.book` reads the PDF twice, the second time only on the pages concerned). Any whole spelling
       counts, including those inside URLs and bibliography entries.
   - **Both halves of a broken candidate are tagged** when the break is a real line end: the hyphen is the last visible
     character on its line (nothing visible to its right within about one em, its font size) and the second half
     starts its own line (nothing visible to its left within one em).
     - Then, in one run, one place covers both halves; in two runs, the second half is a place of its own with the
       same word form, so one decision tags both lines.
     - A passage (a run most of whose words are candidates) writes a word joined across a line end once in its form
       ("kalémània", never "kalémània kalémània"; #220). Passages written before that fix kept the second half twice:
       the finder keeps that older form beside the new one (`form_was`, on such passages only), so a `FROM=` rerun, or
       a person's "Found in OCR Corrections" decision kept when the same run goes on, still finds its saved answer.
     - Otherwise the hyphen is inside a line ("homes-abroad", "non- Western", whose second part some PDFs draw after
       the next line's first word): the word that follows in the text keeps no tag of the first part's, as before.
   - **Known misses of the hyphen check:** a non-English word broken at a line end whose two halves are both English
     words, that has no romanized Japanese or Chinese shape, and that the PDF never prints whole, is taken for
     English, so that place goes untagged.
     - It happens in any language (Javanese, Indonesian, Hawaiʻi Pidgin, Dutch, …). Javanese *madjoe* broken as
       "mad-" + "joe" was one; it is found now, since its PDF prints *madjoe* whole elsewhere. The Dutch suspended
       hyphen in "taal-, land- en volkenkunde" stays one: *taal* is itself in the English word list.
     - A second pattern: a word hyphenated inside its line whose real continuation the PDF draws elsewhere in the
       text, and whose first part alone is short (under four letters), capitalized without marks, or English, is no
       candidate. Examples: the Anindilyakwa morphemes on an interlinear page ("ki-", "ku-", "na-"), and Hawaiian
       "uka-".
   - **Words and phrases across marked content (#150, #161; `lib/langjoin.py`).** OCR text and auto-tagged text often
     put each word, or each piece of a word, in its own marked-content run. The finder reads a page in *stretches*:
     - **OCR-pattern pages** (most runs hold one word or less: OpenDataLoader's output and OCR layers): runs are joined,
       never split.
       - A stretch ends at a new line, a change of parent element, a gap over twice the page's usual word gap, a word
         ending in `,` `;` `:` `.` `?` or `!`, the first word of a line after a line-end hyphen, an opening quote or
         bracket (not one inside a word, nor before a word of Hawaiian shape: an ʻokina), a note number in its own
         run, and wherever the tag tree keeps the runs apart (not next to each other in their element, or under spoken
         text).
       - A raised note number right after a word, in its own run, ends the word (#227), so the word is read without the
         number. Only a digit whose foot sits higher than the letter before it counts: a small digit on the line
         and a lowered one (CO₂) end nothing, and a unit or a power (m², 10³) gives no new word.
       - Inside a word drawn across runs, the pieces stay one word when one piece holds a single letter or the joined
         letters are English; a letter set apart from its word by a hair (under 0.15 em, or a drop cap) is joined back.
     - **Other pages:** a first or last letter set apart inside one run is joined back. A word cut across two runs is
       read whole when it passes the same word checks; it gets one place across both runs only when one tag can cover
       it (same element, next to each other, no spoken text in the way, one line). A drop cap is read with its word but
       never tagged with it.
     - A place across several runs carries `segments` (each run's first and last character), and the executor tags it
       with one Span over all of it, or not at all (below). Every place records which rule made it (`source`).
     - **Words not tagged.** A word read whole whose letters sit in runs no one tag can cover (different elements, a drop
       cap, spoken text in the way, sideways text) is never sent, and is counted and listed (`unplaced`; see "Words not tagged" below).
     - The audit's `lang_candidates.json` (version 2) records what was applied (`reading`). When the tag tree can't be
       read, no run is joined to another. An audit made before this (version 1) is found again when the step runs, with
       today's reading; its word forms may differ from the first estimate, so the estimate is made again, and if more
       forms would be held back than were shown, the review holds (see "Word forms not sent").
     - `LANG_FINDER_RULES` (testing only, see [Options](options.md)) turns rules off for a measurement; a run that used
       it says so in review.md.
2. **The language step asks the AI** (`name_languages.py`, prompt `prompts/language_v4.md`): each word form with its
   context, each snippet once per request, through OpenRouter with `data_collection: deny`.
   - **The context** (`lib/langreq.py` `CTX`) is 10 words on each side of up to two places per form (a word is a
     piece with a letter or a CJK character; numbers and punctuation ride along without counting). A piece of CJK
     characters with no spaces keeps only the 40 characters nearest the place. Windows that meet on a page are sent
     as one snippet, and each word form lists the numbers of the snippets that hold it.
   - **How the context was chosen:** by paid experiments (2026-11-14, 473 test items, 3 runs per variant) against 5,
     15 and 30 words, 15 space-separated pieces, a sentence each side, and unjoined or unnumbered snippets. Longer
     contexts gave more wrong answers, and so did 5 words. Against 15 pieces, 10 words gave fewer wrong answers where
     the reading beside Han characters was removed and left a few more to the reviewer, at the same cost; the
     differences are small (a few items). Requests of 150 and 50 forms: see [Request size](#request-size).
   - **What is shown and sent:** the review page shows each form's first place exactly as it is sent; rows of runs
     made before this keep the context stored when their language step ran. The AI names a language and a
     confidence, or says it is a name or English. Nothing else of the PDF is sent for this step. There is no check for
     personal information yet, so a PDF that holds some is sent like any other. Requests and replies are kept in
     `language_run.json` (a working file; `record.json` keeps its summary).
   - **Tags the pipeline can name:** a decision's tag must be one the pipeline can name (`lib/langtag.py` `NAMES`);
     a tag outside the table is not used, and its word goes to the reviewer.
     - Every tag the prompt asks for is there (a test checks it), as are romanized Ancient Greek (`grc-Latn`) and Tok
       Pisin (`tpi`), added after the AI gave them with good reason (#137), and Javanese (`jv`) and Anindilyakwa
       (`aoi`), whose words the finder's line-end join gives back (#140).
     - As with every language in the table, a publisher's `/Lang` that names Javanese or Anindilyakwa ("Javanese")
       is now written by the executor as `jv` or `aoi` when its words fit, and the three-letter `jav` is shortened
       to `jv`.
     - The languages the AI named in the 27 reference books' answers (#137, three or more word forms
       each) are in the table too, each checked in the IANA language subtag registry: Central Bikol (`bcl`),
       Balinese (`ban`), Sundanese (`su`), Minangkabau (`min`), Alyawarr (`aly`), Batak Toba (`bbc`), Makasar
       (`mak`), Rarotongan (`rar`), Kashmiri (`ks`), Kazakh (`kk`), and the romanizations `ryu-Latn`, `bo-Latn`,
       `hi-Latn`, `ar-Latn`, `ks-Latn`, `kk-Latn`.
     - So are the 33 languages the AI named in later paid runs (#227), checked the same way, most of them languages of
       the Pacific and Southeast Asia: Tuamotuan (`pmt`), Yapese (`yap`), Hakka Chinese (`hak`), Icelandic
       (`is`), Tamil (`ta`) and others, with nine romanizations (`lo-Latn`, `th-Latn`, `ru-Latn`, `nan-Latn`, …). A
       free rerun with a book's saved language answers (`LANG_REPLY`) uses the ones refused before.
     - Six more came with the unseen test books (#227): Bislama (`bi`), Martu Wangka (`mpj`), Rotuman (`rtm`), Bengali (`bn`,
       `bn-Latn`) and romanized Hebrew (`he-Latn`). A dictionary whose title names Bengali or Hebrew is offered the romanized
       form, as one of Japanese is, since only words in Latin letters go through that rule. A word after "Bislama", "Rotuman" or
       "Bengali" is no longer taken for the second half of a scientific name, so it is sent to the AI.
     - Hawaiʻi Creole English (`hwc`, #227) is the language called Pidgin in Hawaiʻi; staff see "Hawaiʻi Creole English
       (Pidgin)". It was refused until then, and its words were read with the voice of the text around them.
       - **What a listener hears:** few screen readers have a voice for it. Without one, the words are read with a voice the
         reader does have, usually the one in use, so they may sound as they did untagged.
       - The AI gives the tag to some words spelled as Pidgin ("fadda", "bradda") and calls others English ("nevah", "dere").
         Those stay untagged. The ones it explains as Pidgin are offered to the reviewer (next section); any other can be
         tagged with ["Add a word form"](review-page.md#languages).
       - Words of Hawaiian shape under this tag are not questioned, and neither is an explanation that calls it "Hawaiian
         Pidgin". An explanation that names another place's pidgin ("Melanesian Pidgin", "Torres Strait Creole") does not
         count as naming Hawaiʻi's: a book whose words the AI explains as Tok Pisin but tags `hwc` is questioned. The names
         are one list (`OTHER_PIDGINS` in `lib/langtag.py`); a name missing from it is still seen when it ends in "-an" or
         "-ese". Names of their own such as "Pijin", "Kriol" and "Krio" don't count as Hawaiʻi's either.
       - A word with an ʻokina or a kahakō under this tag is not approved with its page: a person approves it by itself, since
         it may be Hawaiian. A word that only looks Hawaiian ("kine") is approved with the page like the others.
       - A title that names Pidgin suggests no language for a dictionary, as before, since other countries have
         languages of that name too.
     - A specific language is written as itself, never as its macrolanguage: Central Bikol is `bcl`, not `bik`. A
       collection code (`btk`, "Batak languages"; `nah`, "Nahuatl languages") is no language and stays refused. The
       review page and review.md then say "the AI named a language that is not in the pipeline's list, or a group of
       languages", and a person can choose the language itself.
     - A `-Latn` the registry calls redundant for that language (its Suppress-Script is Latn: `ms-Latn`, `vi-Latn`,
       `tl-Latn`) is left out, so `ms-Latn` is written `ms`. A romanization keeps it (`ja-Latn`), and so does a
       language with no Suppress-Script: Javanese is also written in its own script, so `jv-Latn` stays as written
       ("Javanese (Latin script)").
     - As with Javanese and Anindilyakwa, a publisher's `/Lang` that names one of these languages ("Central Bikol",
       "Balinese", "Kazakh", …) is now written by the executor as its code when its words fit. A PDF may show both
       "Bikol" and "Central Bikol": a specific language is never mapped to its macrolanguage, so the AI's `bik` and
       `bcl` stay apart.
   - **Each decision echoes its word form,** as a guard against an answer landing on the wrong word.
     - A request shows a form twice: cleaned in its item ("Tenpyō hōji ninen Naishōsen") and as printed where it is
       marked in the text ("Tenpyō hōji ninen: Naishōsen", or one line's half of a word broken at a line end), and
       the AI sometimes copies the printed one.
     - So an echo is used when it matches the item's form with spacing and case ignored, or when its letters and
       digits alone match the item's form or one of its marked texts and no other item's in the same request (#137);
       otherwise it is not used. Each request's marked texts are kept in `language_run.json` (`id_marks`, not in the
       record), so a replay compares them as sent.
     - An answer the check throws away is kept in the record (`language_run.dropped`: the word form, what the answer
       echoed, its tag and confidence, and a `code`: `echo`, `tag`, `invalid`, …; up to 2,000, with
       `dropped_count`).
     - Each word form with no AI decision carries why in its `language_parts` entry (`no_answer`: `echo`, `tag`,
       `invalid`, `not_answered`, `cut_off` or `failed`), which the review page words as "No AI answer (…)" and
       review.md counts in its Language Tags section ("No AI answer (N word forms): …", in plain words).
   - **The prompt.** Phrases English dictionaries list (*a priori*, *ad hoc*) count as English. (language_v3 is
     language_v1 with these two lines from language_v2, adopted after a paid check on the test items, 2026-11-13:
     248 and 249 right against 246 and 232, the same one wrong medium-confidence answer, no reply cut off.)
   - **language_v4** (2026-11-27, #176) adds two rules:
     - an italic word or phrase is tagged even when English dictionaries list it, unless it is a name or plainly
       English (an English title, emphasis), and a loanword in roman type stays English;
     - a word whose marks are the romanization's is in its language even when its plain letters spell an English
       word.
   - It names the class `italic_english`. A new language request on v4 never reuses an answer given on v3, since the
     request's fingerprint includes the prompt. A `FROM=` rerun still applies saved answers by word form, and a form
     that is new or changed has no saved answer: the step's line counts it as "not decided", and the review page
     shows it as a row with no AI answer. When the saved run recorded the places each form was asked at, a rerun also
     checks them: an answer for a form that now stands at other places stops an exact rerun, and is left out of a
     comparison ([Exact replays and comparisons](batch-runs.md#exact-replays-and-comparisons)).
3. **The decisions go into the work order** as `language_parts` (version 2: one row per word form, with its places;
   version 3 when a place spans several runs: such a row is `[page, [[mcid, first, last], …], form]`, every other row as
   in version 2. Only `lib/langreq.py` reads rows by their shape: `rows()` and `has_forms()`).
   The work-order prompt (`workorder_v11.md`, `workorder_v12.md`, and `workorder_v13.md` after them) leaves language tags to this step.
   - **An English "the" or "and" at the edge of a word form is cut** (#227, `lib/langreq.py` `trim_english`): the finder may take
     one in ("the prana"), and the tag would then have it read in the other language.
     - Only when the AI's answer is one of the languages in `TRIM_LANGS` (Spanish and Sanskrit now), where neither is a word. "and"
       is one in Danish and Estonian, for example, so any other language stays as it is until it is added to the list.
     - A shortened word form that equals another one of the same kind and language joins it, so one decision covers both. With
       different languages both stay as they were.
     - The answer is still kept under the word form that was sent, so nothing is asked or paid again. The work order holds the
       shorter one, with the longer ones in its `trimmed`. A person's earlier approval was given for the longer one, so the shorter
       one asks for a new approval.
   - **Finder join boundaries (#189):** `lib/langcands.py::next_run()` requires matching italic state across a run boundary so a roman English candidate never joins an adjacent italicized foreign word, and `lib/langjoin.py::_rule1()` (`strict=True`) treats `langcands.CUT` (brackets, quotes, dashes, slashes) at a run boundary as a word break.
   - **Pre-review reachability trial (#187):** during `review_workorder.py --prepare`, `review/core.py::dry_run()` runs `apply.py` once on a temporary copy with every AI word form enabled (`lib/langtrial.py`), saving a compact `trial_lang.json`; the trial stops once the language step's result is final, before the back matter and the save, and writes no PDF (`--trial=lang`, #220) so the first review grays out places a tag cannot reach (including pixel-diff refusals and fixed kana/Hangul runs) before Finish review. When `REVIEW_DRYRUN=off`, `langtrial.predict_local_rules()` still predicts fixed kana/Hangul runs. `report.py` removes `trial_lang.json` once a real result is built.
4. **The reviewer decides every form** on the review page's "Languages" section (see [Review page](review-page.md#languages)),
   one by one or with a group approval ([Group approval](review-page.md#group-approval), #124).
5. **The executor applies the tags** (`apply.py`; `op_language` in `lib/apply_language.py`): a tagged word gets its own Span with `/Lang`; a whole
   element gets `/Lang` on itself.
   - **A publisher's tag** the reviewer removed is taken off the element and its marked content; one the reviewer
     kept ("Keep the tag") loses only a different `/Lang` in its marked content, so the kept tag is the one read.
   - **A publisher's language name** (`Hawaii`, `Hungarian`) is shown on the review page by the language it names,
     with the value as written. The executor writes its code and lists each conversion in review.md, unless the words
     look like another language (then it stays for the reviewer: see [veraPDF](verapdf.md), 7.2-29).
   - **A tag the executor can't place** (the page would look different, the words sit under an element with its own
     spoken text, …) is left out, and the page and its text stay as they were. review.md's "Not placed by the
     executor (N)" counts these by reason.
   - **A place under an element with its own spoken text** gets a sentence instead of the bare reason:
     "2 places are left untagged: the heading on PDF 141 (printed 125), the heading on PDF 182 (printed 166). The word
     is inside a heading that has its own spoken text, which a screen reader reads instead of the printed words, so a
     language tag would be ignored; the word is read in the language of the text around it."
     - When the element is not a heading: "inside text that has its own spoken text", and the page alone, read from
       the result's tag tree.
     - Since #180 (Executor: spoken text on a whole heading hides the language of words inside it) the work order's
       spoken text goes on the corrected words only ([work order](work-order.md), "Where an accepted spoken text
       goes"), so such places are tagged.
     - The sentence now appears only where a heading keeps its whole spoken text (an empty link, a picture, a Span
       that could not be placed), and a place over part of a corrected word is refused as "inside a word given its
       spoken text".
   - **What was tagged, exactly**: the executor records three things.
     - Every refused place, with no limit, each with its word form's key and place id (`key`, `pid`), or its source
       when no word form asked for it (`rule`: kana or Hangul by the fixed rule, `removal`: a publisher's tag the
       reviewer removed or kept, `explicit`, `other`).
     - The places a fixed rule's run already tags (`local_rule_places`, with the rule's language).
     - Its Spans' source, kept in the record as `rule_spans` (the fixed rule's runs by language and script).
       `lib/langresult.py` reads them for review.md and the review page.
   - **The Language Tags table** counts each word form's places less the refused ones and those inside a fixed rule's
     run; a word form with no place tagged leaves the table and "Tagged".
     - A line under the table gives the fixed rule's runs ("Runs of kana tagged Japanese by the fixed rule: 177").
       With those, the table reconciles with the executor's spans language by language.
     - Each "Tagged" line says what was tagged ("17 places tagged, 2 left untagged", or "… inside runs the fixed rule
       tags") and lists only tagged pages.
     - A record from before these fields is read as before, never with a subtraction it can't back.
   - **Counted per place**: the table counts places, and reconciles with the
     executor's spans counted per place.
     - A place #172 split into pieces (a grown place refused whole and retried word by word) counts once: tagged when
       any piece is tagged, said as "1 in part: 2 of 3 words" on its "Tagged" line when other pieces were refused,
       refused when none is. Each piece's span or refusal records its place (`key`, `pid`) and its index (`piece` of
       `pieces`).
     - A word broken at a line end whose halves are two places and one pair Span counts once: the Span
       records the word form's key and both halves' place ids, kept in the record as `hyphen_joined`.
     - A word form's place inside a run the fixed rule tags is recorded only once that run is tagged; when the run is
       refused or taken back, the place is refused with the run's reason.
     - A refusal names the word (its `text`, from the word form when the place has no text of its own).
   - **Under each reason it lists every place:** the words (an excerpt), the language and the page, as
     `"mono no aware" (Japanese (Romanized)) · PDF 12 (printed 3)`. It shows 20 per reason; the rest are in
     `record.json` (`apply.language_parts.refused_places`, every place). review.html shows the same list,
     nested under each reason, right after the section's opening paragraph.
   - **Each place not placed needs a person** (#223 (Report page: make the page cleaner and easier to read)): it
     counts once in "What Needs a Person" (review.md's Overview says "including N language tags not placed"),
     gets the yellow dot and its page is yellow in the page strip. The report page names them in one row on the
     "Deferred" list (#227), with their pages and a link to "Language Tags", where every place is listed. The
     language finder's own "words not tagged" are another list and are not counted.
   - **A place across several runs** gets one Span over its runs, written in the executor's last step, after every
     check: all its runs under one element, next to each other, none tagged by a fixed rule (kana, hangul), and the
     page looking the same after the splits.
     - If any check fails, the whole place is left out and listed once: no half-tagged phrase, and the `/Lang` in its
       runs' marked content stays as it was. Its runs, and any runs that share one with it, are checked and kept or
       left out together.
     - verify.py checks such a Span exactly: every run's own element is the Span, in reading order, under the element
       the place was in.
   - **Text drawn inside a form XObject** (#165 (tags on text inside a form XObject)): most of the collection's OCR'd
     PDFs, once intake has tagged them, draw each page's text inside one form XObject, and the tag tree points into it
     with `/MCR … /Stm`.
     - A place there is tagged the same way as on page text, whole runs, splits and places across runs alike: the
       form's own content is edited, and its own tag-tree index (`/StructParents` on the form) names the new Span.
     - A page whose form changed is checked by drawing it and by reading its text before and after (the OCR text is
       invisible, so only the reading shows a broken split).
     - The reading is compared with spacing ignored: the PDF library the check uses (pdfium, also the reader in
       Chrome's built-in viewer) may read a space or a line break where a run was split, with no letter added, lost or
       moved. Such a page is kept, and counted in the log (`language_parts.text_whitespace_only`, its pages); whether a
       screen reader says the word in two pieces there is checked by ear in the NVDA listening check.
     - A real difference in the letters leaves the place out: "the page would read differently".
   - **A run keeps its name** (page and MCID); the executor finds the form that draws it, and tags it only when nothing
     about that is in doubt. Otherwise the place is left out with its reason:
     - "the text is drawn inside a form used in more than one place": one edit would change every place the form is drawn;
     - "the text's number is used twice on the page": the page's own content, or a second form, holds the same MCID, so
       the text read under it is two texts at once;
     - "the tag tree names this text twice": a page-level reference and an `/MCR … /Stm` both name it (an auto-tagger's
       tree can, on many pages of a PDF: see #168 (Intake: the auto-tagged tree names some form text as page text));
     - "this text is drawn inside a form XObject, not in the page": only a page-level reference names it;
     - "the form is drawn inside marked content on the page", "the text is drawn inside a nested form", "the form has no
       tag entry", and "the text has its own spoken text" (spoken text in its marks).
   - **A form drawn in several places** (a decorative frame repeated on every page, say) is never edited: the `/Lang`
     in its marks is neither listed for the reviewer nor removed, and its runs are never tagged.
6. **verify.py checks** that every tag holds its words and language. A tag that does not match is a rank-1 finding.
   It works out which runs are drawn inside a form from the file itself, with the executor's conditions, and checks a
   Span there like any other: its element, its runs and their stream, its place, its text, and the marks inside the
   form.

### Chinese, Japanese and Korean

The local rule (`lib/scripts.py`) runs first on every run: hangul is tagged Korean and kana Japanese automatically.
Since #165 (tags on text inside a form XObject) it also reaches text drawn inside a form XObject, so on any OCR'd PDF
whose text sits in forms (most of the collection) kana and hangul are tagged too, whether or not the PDF goes through
the language step.
AI parts in the same language as the local tag are dropped; AI parts in another language are split under it.

Han characters with no kana (Han-only) may be named Japanese or Chinese by the AI; the reviewer approves it before the
PDF ships. Han the AI leaves untagged, which the executor finds when it applies the work order, is listed for the
reviewer under "Deferred by the Pipeline" and in "What Needs a Person" ("2 runs of text in Han characters only need
Japanese or Chinese, in the review page's "Languages" section"). The reviewer chooses the language there, with
"Change Language" or "Add a word form".

**Vertical text (tategaki, #74).** Words are read down a column: a Latin word set sideways in it ("moss" in Japanese
text) is one word, and a candidate like any other (before #74 each of its letters was a word of its own, so it never
was). The executor tags rotated or vertical text in whole pieces only, so a word inside a longer run is named but not
placed: it is listed under "Not placed by the pipeline" for the reviewer. The regression book ja-tategaki keeps both
tested (its replay applies the saved language decisions, `lang_reply.json`).

**Decided by the reading printed beside them (#123).** Before any request, `lib/hanreading.py` decides a Han-only word
form without the AI when every place of it has a reading directly beside it and all of them name the same language:

- **Readings:** kana or a Hepburn word (Japanese), a pinyin word (Chinese), or hangul, a McCune-Reischauer word with
  breves or a Revised Romanization word in a book on Korea (Korean), printed right before the characters (a piece of
  punctuation alone may sit between), or kana or hangul right after them. A romanization after the characters is never
  taken: in a list it is the next entry's. These are the rules the test tools used to make answer keys
  (`tools/lang_test.py` now imports them).
- **A word that introduces the characters is never their reading:** one ending with a colon, semicolon or period. In a
  bibliography that is the publisher's name before a title ("Tokyo: Kōdansha. 自然と文化…", invented), the trap that
  made the issue ask to leave glossary and bibliography lines out. This guard is the pipeline's only; the test tools'
  answer keys were made without it.
- **Glossaries and bibliographies are not left out.** The issue asked for it, but measured (2026-11-15) it cut the forms
  decided on the large Japanese-subject test book from 492 to 318 and on the Ryukyu book from 18 to 0, while every form
  it left out that was checked was right (35 of 35 sampled, and all 18). The guard above catches the real trap.
- **Never in a Chinese, Japanese or Korean document** (its Han-only text is the body's language).
- **What it writes:** the decision (`rule: "reading"`, high confidence, the reading as evidence) goes into
  `language_parts` like the AI's, and into `language_run.json` under `local` (the AI's stay under `decisions`). The
  form is never sent and never counted in the estimate (`language_estimate.json` `local`). The reviewer approves it on
  the review page like the AI's. A saved reply never overrides it.
- **Turn it off** with `LANG_READING_RULE=off`.

Measured 2026-11-15 (free, no AI request; checked by eye where it says so):
- **The large Japanese-subject test book** (2,722 forms, 1,276 of them Han-only): 492 decided (425 Japanese, 67 Chinese), against 494 by the rule without the guard. The step's worst case drops from $4.84 to $3.98 (19 requests to 15). Checked by eye: the 47 Chinese outside the bibliography and index, 40 Japanese, and 35 of the 174 in the bibliography and index; one is wrong (see the known limit).
- **The Ryukyu book** (814 forms, 488 Han-only, its characters all in its character list and bibliographies): 18
  decided, all checked right by eye; the guard refused 16 that the issue's count of 34 had included, publisher names
  read as readings.
- **Moral Foods**: 302 (209 Chinese, 92 Japanese, 1 Korean), most in its glossary; 36 checked, all right. **Teika**: 4 (the guard refuses a Chinese couplet after "the Wakan rōeishū:"). **Global Asias**: 5.
- **Known limit:** a name in another language whose romanization has the shape of pinyin is read as Chinese (one on the
  large test book: a Korean monk's name). The reviewer approves every form, and the row shows the reading.

**Every Han-only form's reading (#124)** is kept with its `language_parts` entry as `reading` (its language, every
language found, the first reading, places with one, places), counted over its places outside bibliographies, with kana
in the same phrase as the characters (大福もち) counted too. The review page's "Approve Characters with Matching
Readings" uses it: see [Review page](review-page.md#group-approval).

Measured 2026-11-15: 370 forms on the large Japanese-subject test book have a
reading of one language this way (361 of them decided by the rule), 90 on moralfoods (73) and 40 on the Ryukyu book (5).
A form the rule decided only from bibliography entries has none, so it is approved on its own row.

### Hawaiian

Most Hawaiian words carry a kahakō or ʻokina and are found by their marks. Names of people and places stay untagged.

On scanned pages read whole by the AI (page readings, `PAGE_READS`), a whole line or element (a paragraph, a list
item, a cell) is tagged `haw` (`haw_elements` in `lib/apply_ocr.py`) when:

- at least 60% of its words, and at least 3, have Hawaiian shape and one of them is not an English word;
- and none of its words is outside the English list with a letter Hawaiian lacks (the letter guard: *te*, *whare*,
  *fiefia* rule out Māori, Tongan, Samoan …; a word the page reading corrected is read as corrected).

These tags come from a fixed rule, not the Languages section: review.md lists each one under "Language Tags" for the
reviewer who reads Hawaiian and checks those pages, and verify.py counts them with the other language tags. See
[OCR words](ocr-words.md#pages-read-whole).

### Dictionaries, catalogs and floras (#162)

Before sending candidates to the AI, `lib/langfilter.py` applies local rules designed for bilingual dictionaries and
natural-history catalogs or floras (no external taxonomy tool or GNfinder dependency):

- **Bilingual dictionaries (Dictionary Language Rule).** When the PDF looks like a single-target-language bilingual
  dictionary (detected from its title/metadata and repeated hanging-margin or bold headwords via `lib/dictlayout.py`),
  candidates that belong to dictionary entries are assigned locally to the proposed target language (`rule: "dictionary"`)
  instead of being sent to the AI.
  - **Two scopes:** `entries` (default: covers headwords, example phrases, and related entry words) and
    `headwords` (covers only headwords detected by layout; other entry text goes to the AI). Choosing `off` sends
    all remaining word forms to the AI.
  - **Exception guards:** clear English runs, other scripts (Han/kana/Hangul/Greek/Cyrillic), and—unless
    `DICT_BRACKETS_AI=0` is overridden—post-part-of-speech bracketed cognate notes (e.g., romanized Japanese or Chinese
    notes inside brackets) stay out of the dictionary rule so they can be classified by the AI.
  - **Pre-spend selector and mandatory confirmation:** on the run page's Estimate card, staff can switch scope, choose
    the target language (shown by language name), toggle "Send bracketed notes to the AI", preview a sample, and update
    the estimate for free before spending. All dictionary-rule word forms start fail-closed (`tag: False`) and are never
    applied until a person inspects a 30-form sample on the review page and selects **Confirm dictionary rule** (with
    optional per-word overrides). Declining the rule leaves dictionary-rule word forms untagged; to classify them word
    by word with the AI instead, start a new run with "Send all word forms to the AI" chosen in the Estimate card, or use
    "Add a word form" for individual words.
  - **Trial run and report:** the pre-review reachability trial (`lib/langtrial.py`) skips non-overridden dictionary-rule
    forms so large dictionaries stay fast, and `review.md` summarizes the Dictionary Language Rule and language totals
    without listing thousands of individual dictionary entries as bullets.

- **Catalogs, floras, and noisy scans (excluded before the AI request):**
  - **Scientific names (group `a`, two-tier pure-Python rule):** strict binomials and taxonomic ranks (`subsp.`, `var.`,
    `f.`, `sp. nov.`, authority citations) are left untagged on any book; broader single-word Latinate genera/epithets
    are excluded only on books with a high density of scientific names. Pacific and Hawaiian proper names and vernacular
    names (group `b`) stay in the AI candidates. A word after the name of a language or a people ("the Hawaiian alii",
    "the Dutch boerenkermis") is no binomial, nor is a romanized word after a language's abbreviation ("J. kekkai"), or
    a pair of romanized words whose first has no Latin ending ("Gufeng wujia") (#220). The language-name rule holds in a
    catalog too, where an etymology cites a word of a language ("from the Greek lithos, stone").
  - **Web addresses and file names (`web`, #220):** a word that is part of a web address or names a file (a domain such as
    `english.vov.vn` or `dl.ndl.go.jp`, a path piece, a query, an e-mail address, `report.pdf`) is listed under its own
    label, before the digit and symbol rules see it. A place counts when its own words are address pieces and an anchor
    (a scheme, `www.`, an e-mail address, a domain, a file name) is among them or among the address pieces next to them
    (up to six on each side). A domain needs a generic ending (`.com`, `.org`, `.edu`, …) or a country ending after two
    or more dots with a label of four letters or a second level such as `go`, `ac` or `co`, so dotted headwords
    (`ka.la.ni`) and OCR words with a dot (`remem.ber`) never count.
  - **Clear OCR fragments and stray symbols (`c1–c4`):** stray punctuation/symbols, digit-mixed OCR junk, and broken
    non-word fragments are excluded before the AI request, while allowing spaces, Unicode hyphens (`U+2010`, `U+2011`),
    and interior middle dots (`U+00B7`) in genuine multi-word phrases and never dropping words merely because they sit
    inside a tagged paragraph. Since #220 each rule is judged word by word, on what the saved runs showed it dropping:
    - *Digits (`c1`):* a form is excluded when one of its words holds digits, unless that word has one of three shapes
      whose letters are not English: a counter after a number (`1150-nen`, `4-kai`, `7-chōme`), a number of one or two
      digits after a word (`Dai-1`), or one digit after a word in lower case that the book also prints alone or with
      another digit (a dictionary's sense number `tomika2` beside `tomika1`, a tone number `yung4`, the old Indonesian
      reduplication `tjerita2`). In an OCR book a counter or numbered word needs letters of Hepburn or pinyin shape
      (`2-rtoma` is a misread); in a catalog (catalog mode) no digit word passes (`smithii1` is a footnoted epithet).
      Years and English (`mid-1950s`, `cobalt-60`, `ikko-1972`) and a digit read for a letter (`Osak6`) stay out. Clean
      non-ASCII marked words with a trailing 1–2 digit footnote number (such as `Onjōji1`) are kept, as before.
    - *Stray symbols (`c2`):* two words joined with no space by a comma, an equals sign, a tilde, a figure or en dash, an
      ellipsis or a single guillemet (`maka-,ma`, `tapa=kapa`, `kalu...mena`) pass when neither word is English
      (`curriculum,Yan`, `water...are` stay out), the form has four letters or more, each side has two (one only for a
      dictionary's part of speech after a comma, `kalo-pai,n`) and a vowel. A tilde passes only where the book prints the
      hyphenated spelling (`lo~chuan` beside `lo-chuan`; in `pani~ads` it is a misread letter). Both words must be printed
      elsewhere in the book on their own (`gover,nment` and a word joined across a line, `maka-,ikafor`, stay out); a
      catalog joins none. `St.-Étienne`'s period
      before a hyphen passes when the word after it is not English.
    - *Impossible letter runs (`c3`):* three identical letters count inside one part of a word (between hyphens and
      apostrophes), so `ka'a'ala`, `ni'i'i` and `koo-olani` pass, and across parts only when every part touched is
      an English word (`small-little`) or a part has no vowel; in a book with no OCR text a vowel's three is a printed
      word (`naaaráman`); a roman numeral in a title (`Kōgai Genron III`) is skipped. A triple inside one part also
      passes in a word the book prints three times or more (a spelling, not a garble), unless it is a roman numeral or
      a word the audit lists as an OCR misread (the book's OCR word sheets: `Prajiiiipiiramitii`). A consonant run longer than the
      book's limit is counted per part, German and Dutch `sch` (and outside OCR books `tch`, `ch`, `sh`, `zh`) as one
      sound (`Tijdschrift`, `Zeitschrift`), and passes when the book's repeated words hold the same run (`tamskrit`);
      in a book with no OCR text that isn't a catalog, a word with a letter outside ASCII (`Lindström`) has no run
      limit, being the publisher's own spelling; in OCR books the run is counted across hyphens, as before (`kdt-phal` stays out); English words and compounds
      (`Witchcraft`, `handscroll`) and catalogs keep the old count.
    - *Line-end halves (`c4`):* the finder marks each word ending in a hyphen (`hy_end`; a real hyphen only, not the
      soft hyphen #177 joins inside a line). A hyphen with a space after it inside its line (a cited affix `maka-`, a
      suspended compound `Nord- und`) is no line-end half. A hyphen that a letter touches (within a tenth of an em) stays
      one, even when the next word in content order is on the same line: the touching letters are the word's own
      continuation, drawn later (`Sigale-gale`) or read as a word of its own (`socio-` `economic`). The mark is read on
      born-digital books only: an OCR text layer's lines put broken words on one line too (`grandpar- ents`), so an OCR
      book keeps the earlier rule. Places from before #220 have no mark and are judged as before. A capitalized second half at a real line end is joined, its hyphen
      kept, only when the book prints that hyphenated spelling inside a line elsewhere (`d’Extrême-` / `Asie` becomes
      `d’Extrême-Asie`); otherwise the halves stay apart, as before (`Tala-` / `Tal.` read across a two-column list).
      On a born-digital book, a form of two words or more that ends in such a half is still sent when every word
      before the half is printed twice or more in the book (a title broken at a line end, `Kalo mana loa pai-`); a
      word printed only once keeps it out. OCR books keep the rule as it was: their split scientific names and lines
      of lost letters hold words printed once.
  - **Pronunciation respellings:** bracketed or parenthesized phonetic respellings immediately following dictionary entry
    words (book-gated to dictionaries that print systematic pronunciation keys) are excluded before the AI request.
  - **Suspected OCR misreads (`c5`, informational fold):** on OCR'd books only (gated on intake's OCR record, text-layer
    test, or audit's scan detector), words with mid-word capitals or unusual letter pairs (three or more unseen bigrams
    relative to the book's own repeated candidate words, requiring at least 500 reference forms; never a word of pinyin
    or Hepburn shape, `qiangzhi`, `ryoogoku`, #220) that look like English
    OCR misreading accents or macrons are held out of the AI request and shown in a separate **Suspected OCR Misreads**
    fold on the review page (informational—never blocks "Ready to Ship?"). Each row offers **Tag this word form** to
    jump straight into **Add a word form** if a word is actually non-English.
  - **OCR words with no reading (#227):** the AI is asked to read misread OCR words from the scan ([OCR words](ocr-words.md)),
    and a reading gives the word its printed spelling. When no usable reading comes back, the word keeps the OCR's spelling and the rules
    above can drop it as OCR damage, so a word in another language can lose its tag only because that answer was incomplete.
    The report and the review page say which of two things happened. **No different reading was given:** the OCR may be right, or the
    print may be unreadable; the AI leaves out both, so its answer can't tell them apart. **A reading was given but not used:** it
    differs too much from the OCR text (or adds a punctuation mark, or isn't one word). A record from before 2026-12-22 says only that no
    usable reading came back.
    Each such word form is listed, with all its pages and none left out: under "Language Tags" in `review.md`, as one item in
    "What Needs a Person", and on the review page as **OCR Words with No Reading**, where **Tag this word form** opens
    "Add a word form". The record keeps the list (`language_status.no_reading`; `left_out` and `refused` count the two kinds, and a
    form with a refused reading says why in its own `refused`). When every word sent was read, nothing is listed.
  - **Where the list is (#220):** the review page has no list of these word forms. They are a record: `review.md`'s
    "Excluded before the AI request" gives the count of each kind with up to 20 forms of each, and the full lists are
    kept in `record.json` (`language_run.excluded.forms`) and `reviews/_audit/language_filter.json` (before the report,
    in `language_run.json` and `language_estimate.json`). On the review page,
    "Add a word form" says why when a person's search finds one of them: a gray line under the match, "Not sent to the
    AI: Scientific names" (or "OCR fragments and stray symbols", "Pronunciation respellings", "Web addresses and file
    names"). The form can be added as any other.
  - **Older runs (#220):** a run made before the full lists were saved kept 20 forms of each kind. For "Add a word
    form"'s note, its lists are found again with today's filter, adding any saved form missing from them; web addresses
    and file names go under OCR fragments, where the filter listed them then. `review.md` lists the run's own saved
    forms, as before.

### What stays untagged

- names of people and places (listed, not decided)
- words in the English list inside English sentences, and dictionary phrases (counted as English)
- titles of works in another language are tagged

## Running it

**Title growth is on by default** (#136): a title in another language is tagged whole, so the voice
switches once, not mid-title. `LANG_GROW=off` turns it off.
- **Verse with slashes:** a spaced " / " between romanized pieces of a verse line ("tamayura no / tsuyu mo namida mo /
  todomarazu") doesn't stop growth.
  - The line is one tag, slashes inside, and a particle before a slash ("no /") is inside it rather than read in English.
  - Growth crosses a slash only when the word beyond it is not on the English list, and never crosses into another run.
  - A slash with no spaces ("and/or", "1/2", "http://"), a double slash, and a slash before a number or an English word
    change nothing.
- **Titles broken at a line end:** when an italic title reaches the end of its run, and the run before or after it
  belongs to the same tag and sits next to it there (each line its own run), growth goes on into it.
  - The title is one tag across both runs, so the voice switches once.
  - It needs a clean break: a word ending a phrase (". , ; : ! ?" or a closing bracket or quote) or a word opening one stops
    it, and so do English words, so two titles one after the other stay two.
  - **On every page reading**: a page read as its runs, an OCR page read in joined stretches, and a
    publisher page read joined (a split word or a dropped letter joined somewhere on it) follow one rule.
    - **On an OCR page** growth crosses only a line break between stretches. The joined reading's other breaks (a wide
      gap, a phrase end, a quote, a note, a structure break) stay breaks.
    - **On a publisher page**, read either way, any run change qualifies, the same line included (a title the publisher
      set as several runs, "Nihon Rettō | Kaizō | Ron"), when the two runs sit next to each other in one tag and meet at
      a word break: a new line, or a space. A run change inside a word on one line ("Griefi" | "ng") is none.
    - **Growth chains line to line,** so a title over three or more lines is one tag from any seed word in it.
    - **A title the reading can't map to the PDF's runs, or whose pieces apply.py couldn't tag as one** (a run that
      comes back after another, other text between the pieces in their runs, or pieces not next to each other in the
      tag tree) is one place per run instead, and its candidates are kept.
    - **A word broken by a line-end hyphen** is one word form tagged in its two pieces. Growth never steps across the
      hyphen, on any page, so a title's words after it are tagged only where they are candidates of their own
      ("Zhong-" ‖ "guo shi": "Zhongguo" in two tags; "shi" alone on an OCR page, untagged on a publisher page).
    - **A broken word that is also a language place** (#176): the executor's line-end hyphen step gives the word one
      Span with the joined word as spoken text. See
      [Work order: words broken by a hyphen at a line end](work-order.md#words-broken-by-a-hyphen-at-a-line-end).
      - Where the language tag covers exactly the word (one place over it, or one per half), the Span carries the
        language and the per-half tags are not written (one tag per word in the record, where there were two).
      - Where each half was tagged as a whole run, those tags move inside the Span whole.
      - A wider tag (a title running across the line) holds the Span; a tag over one half only leaves the word as
        printed.
      - If the Span can't be written, the language places are written as without it, or listed as refused.
    - **A grown title apply.py refuses is tagged piece by piece** (#172).
      - The finder records, for each title over several runs, where growth joined two words ("word") and where one
        word crosses runs ("inside": a split word, a dropped letter). A word broken by a line-end hyphen is two places
        from the start (one per piece), never one place over both runs, so it has no breaks.
      - When apply.py refuses the whole title (its words under different tags, in different content streams, other
        text between them, or the page would look different), it splits the title at its "word" breaks and tags each
        piece as it would have without growth.
      - A piece of one run is tagged by the single-run rules (which still refuse a piece of a run rewritten from OCR,
        rotated text, or spoken text of its own), and a word that crosses runs all or nothing. A run a fixed rule tags
        (kana, hangul) is left to that rule.
      - The record lists each fallback (`language_parts.fallback`: the reason, when, and the pieces).
    - **A place drawn in two text objects** (#227) is tagged whole: the PDF may draw one line of a title in several text
      objects, so the place is cut once in each and one Span holds the pieces in reading order. The one exception is a
      place whose language code is in question (see [Language codes in question](#language-codes-in-question)): it was never
      tagged before, so it waits for a person ("Not placed by the pipeline").
    - **A cut that changes the page is left out alone** (#227). Every place cut out of a run is checked by drawing the page
      before and after. When a run, or a linked group of runs, looks different, its places are tried again from the page's
      original content: each alone, then those that pass together, or one at a time in reading order when together they
      differ. The others are listed as "the page would look different". The check itself is unchanged.
      - A place across several runs is tagged whole or not at all.
      - The order in which the places arrive doesn't change the result.
      - When the place left out could still be tagged word by word (#172) in a run another place would cut, the whole group is
        refused as before, so that second try is never lost.
      - The log counts them (`language_parts.kept_cuts`, `cut_trials`).
    - **A word in a running head or page number the pipeline hid needs no tag** (#227). Its reason says so ("Hidden from screen
      readers …"), apart from a place whose characters really don't line up with the text.
    - **An English month after a title in another language stays out of its tag** (#227). A note such as "…negai,” October 3,
      1932" can reach the language step as one place. Its tag ends before the closing quotation mark or comma when the last
      word is an English month name in its exact English spelling.
      - "May" and "March" are ordinary words and are left out of the rule.
      - A language that spells that month the same way with a capital (German "November") keeps the whole place.
      - The rule covers a place inside one run. The record lists each one (`language_parts.month_ends` in apply.py's log).
    - **A piece whose run holds only punctuation besides it** ("isshu." in its own run) covers that whole run, period and
      all, as a single run's place does, so no split is needed there.
- **What is ours, and what is the reader's:**
  - The tags' correctness is the pipeline's: verify checks each one, and the AI's answers are approved by the reviewer. On the
    test books, 3 of 1,819 grown titles took in an English word.
  - How a screen reader voices a romanized Japanese tag (`ja-Latn`) is the reader's.
- **The Windows listening check** of a title is a note, not a condition.
- **What wasn't measured:** the finder's misses (words in another language that the English word list removes) were not
  measured against a person.

`LANG_GROUP=on` (off by default) makes adjacent single Han characters one word form. See
[Options](options.md#language-tags).

The step is on by default (`LANG_TAGS=on`, see [Options](options.md#language-tags)). It has its own model
(`LANGUAGE_MODEL`, default Sonnet 5.6, whatever model the work order uses) and limit (`LANGUAGE_MAX_USD`). The PDF's limit
(`BOOK_MAX_USD`) is shared by the work order, the page readings and this step (see
[The limit per PDF](options.md#the-limit-per-pdf)).

When some of the requests finished and the rest are sent later, the finished ones are kept, whichever model answered them, and
never paid for again. Only the rest is sent: to the model named (`LANGUAGE_MODEL`), otherwise to the one that answered last,
even if the default has changed since, otherwise to the default (when nothing finished, or when OpenRouter no longer offers
the earlier model). A run can then hold two models' answers. Each request in `language_run.json` names its model, and
`earlier_models` names the others beside `model`. Suggestions kept after a correction of the OCR text have no request in that
record, so `carried_model` names the model that answered last. To have everything answered by another model, start a new run.

All requests are sent again when the prompt has changed. A request whose words, or the text around them, have changed is a
new request, and is sent.

An earlier suggestion for the same word form stays until a new one arrives. When the new request fails, is interrupted, or
brings an answer that can't be used, the word form keeps what the last try that answered said about it, however many tries ago
that was. This changes nothing in what is sent or paid for: the request still counts as not finished, the review is still
held, and "Ask the AI again" sends the word form again. The run page and the terminal say how many word forms keep the
suggestion from an earlier try, and review.md lists them under "Language Tags", with the model that made each suggestion and
whether its instructions were earlier ones. In `language_run.json` they are under `older_answers`; `decisions` holds only
what this try's requests decided, and what is kept after a correction of the OCR text. Both are in the record before the first
request goes out, so stopping the step loses none of them. The word forms that a cut-off reply did finish are kept in the same
way while the rest is asked for again.

Word forms the limits hold back (next section) don't take an earlier suggestion: they are listed as not sent, and are not
tagged. Their earlier suggestions stay in `older_answers`, for the try that sends them.

### Word forms not sent

#159 (Language step: words over the 5,000-form limit are never tagged or shown): the dollar limits alone decide what is
sent. There is no limit on the number of word forms unless `LANGUAGE_MAX_FORMS` is set (an override).

- **The fill.** Word forms go in their usual order (by kind, then by page: words not in the English word list come last),
  in requests of up to 150. Whole requests are sent while the step's worst case fits the smaller of its own limit and the
  room left in the PDF's limit. The work order and the page readings are priced first, so the room is known. Then the
  part of the next request that fits is sent. A request answered before costs nothing and doesn't count.
- **What doesn't fit is held back, never refused.** The step is never refused or left out whole for its own cost. The
  word forms held back are not sent and not tagged.
- **Said before anything is spent.** This is a warning, not a refusal.
  - The terminal prints the count and the reason after the first estimate (before "Send to OpenRouter now?"), again
    just before "Name the languages of these words and passages with the AI now?" (and before the `AUTO=1` line), and
    in a retry before "Ask the AI again for the unfinished language suggestions now?".
  - The app's run page says it beside the cost and on the "Ask the AI again" card, and a batch's estimate lists each
    PDF that holds word forms back with its count and the limit that held them back.
- **The title is priced in advance.** The estimate is made before the work order names the PDF's title and language,
  which every request carries.
  - It prices them at a reserve instead: 300 characters at the rate of Han characters (the costliest), or the PDF's
    own metadata title when that is longer, and 35 characters for the language.
  - The real run then fits the amount shown, and may send a few more word forms than the estimate held back, since a
    real title is shorter. A title longer than the reserve could still hold back the last few forms; the record and
    the review page then say so.
  - The reserve is for the maximum only: the expected figure prices the PDF's own metadata title and
    language, the likeliest stand-in for the AI's, so it matches the figure at sending to within the AI's title's
    extra words.
  - On a long PDF (21 requests) the reserve had added 5,988 input tokens and about $0.11 to the expected figure ($3.94
    at "Get the estimate" against $3.83 at sending); priced with the PDF's own title it is $3.902 against $3.911 for
    the AI's title. The maximum still reads a little higher before the work order ($5.53 against $5.51 there), by
    design.
- **The reviewer's corrections of the OCR text (#215).** The step reads the run's corrections (`_intake/intake.json`,
  saved on the review page's OCR Text section), as apply.py writes them into the OCR text.
  - A word OCR garbled is found with its corrected letters, a word OCR missed with the word it was given to (one
    place, read as a phrase, since a run rewritten from OCR is tagged whole only). A corrected page's AI reading is not
    read, as apply.py doesn't attach it.
  - They are read whenever the step runs over the PDF (not at Finish review or Review again, which apply the reviewed
    work order).
  - With corrections, a live run keeps the decisions of this folder's own run by word form and sends only the new
    forms, through the estimate and limits; `--reuse` or a saved reply sends nothing and lists the new forms as not
    decided. Either way the new forms appear under "Languages" as not decided, and "Language Tags" reads Not
    Reviewed.
  - `--reuse` goes on with the same run, so a person's decisions stay. A saved reply starts another run: it holds the AI's
    decisions only, and the forms a person had decided are listed there as not decided.
  - On the review page, the forms only a correction holds are found as soon as the correction is saved, with no
    request: they are listed under "Found in OCR Corrections" ("No AI suggestion") for a person to decide, and "Add a word
    form" finds them too ([OCR text review](review-ocr.md#correcting-a-pages-text)).
- **More word forms after the estimate hold the review.** The estimate is made before the work order, from the words the
  audit found under the PDF's own language setting. After the work order the step finds its words again, and the set can
  change:
  - the work order names a different language and one of the two is Chinese, Japanese or Korean (in such a document
    every Latin-script word is a candidate, and its own script is not);
  - OCR word readings, page readings or the reviewer's corrections of the OCR text change the text of a scanned PDF;
  - a title longer than the reserve;
  - a run bound to $0.00 (a single run whose estimate showed no language cost, or a batch PDF whose language estimate
    is missing or sends nothing).

  When more word forms would be held back than the estimate showed and nobody is at the keyboard (`AUTO=1`, every app
  job), nothing is sent: the outcome is `forms_changed` ("More word forms were found after the estimate."), the review
  holds, and "Ask the AI again" shows the new estimate with its warning. An interactive terminal asks its question as
  before, after the warning.

  The count shown comes from the caller: the app's Spend passes the run page's count and a batch the count of that
  PDF's own estimate (0 when it had none), as `LANG_HELD_SHOWN`; a terminal run compares with its own first estimate.
- **Shown after the run.** The record keeps them (`language_status.held_back`: the count, the kinds, the first 200 forms,
  a short hash of their keys). The review page's "Languages" section shows a line and the fold "Word Forms Not Sent", and
  review.md lists them under "Language Tags".
- **Ready.** "Language Tags" is not Approved while word forms are held back. "Accept without the word forms not sent" on
  the review page records the reviewer's name with the count and the hash. A later "Review again" keeps the acceptance
  while the same forms are held back; a different set needs a new one.
- **To send more,** raise the limit for that PDF: `LANGUAGE_MAX_USD=…` (or `BOOK_MAX_USD=…` when the PDF's limit is what
  held them back) for the run, or the limits in the app's settings, then a new estimate.

### Language codes in question

The AI names a language code for each word form and explains it in words. In one test book it gave 26 word forms the code for
Alyawarr, while every explanation said Anindilyakwa (#227). A wrong code is read aloud with the wrong voice, and nothing else in
the book shows it.

- **The check** (`langtag.code_conflicts`, local, no model): a code is in question when it covers 2 word forms or more, at
  least half of their explanations name one other language, and none names the code's own.
  - A code with a single word form is never questioned: on 30 books whose language step ran, all 3 codes questioned were single
    word forms whose explanation named a second language for a good reason (a people, a gloss that follows). Two word forms
    that both name another language still are.
  - Filipino and Tagalog count as one language: Filipino is the standard form of Tagalog, so an explanation calling a word
    tagged Tagalog "Filipino" names the code's own language.
  - It is judged per code, never per form: one explanation often names a second language for a good reason. English is never
    counted as the other language, for the same reason.
  - Only the AI's own undecided tags count. A code a person, a fixed rule or the PDF set is left out.
  - On the 19 reference books it lists 1 code of 138, the one above.
- **Nothing is changed silently.** The AI's tags stay in the PDF, as it gave them, until a person decides.
- **On the review page**, "Languages" opens with "Check the Language of N Word Forms Tagged …": what the code says, what the
  explanations say, the word forms, and "Change to …", "Keep …" and "Undo (N)" for the whole group. "Approve all on this page" skips these forms.
  Each form can still be decided on its own row. When suggestions in the group were kept from an earlier try, a grey line says how
  many, and each of those word forms is marked "Suggested in an earlier try" in the list.
- **In review.md**, the check "Language codes agree with the AI's explanations" needs a person, and "Language Tags" lists every
  form with its pages. The record keeps the AI's code, the person's choice and the group button that made it
  (`group_approval`: `code_conflict`).
- **Ready is unchanged:** undecided word forms already keep "Language Tags" at Not Reviewed.

### Words described as Pidgin but left untagged

In a book with Hawaiʻi Creole English, the AI often explains a word as "pidgin spelling of English 'there'" and still leaves
it as English. Asking the AI again would not settle it, since the answer changes from run to run. A person decides instead
(#227): the review page lists these words in a fold of their own, "Described as Pidgin but Left Untagged", right after
"Hawaiʻi Creole English (Pidgin)" (or where that fold would stand), with the tag `hwc` suggested. How the fold works is in
[The review page](review-page.md#words-described-as-pidgin).

- **Which words** (`langtag.pidgin_left`, local, no model): every word form the AI left untagged whose explanation says
  "pidgin" or "creole".
  - **Clear:** the explanation calls the word a "pidgin spelling", "form", "variant", "pronunciation" or "rendering" (also
    "pidgin slang spelling"), and neither the explanation nor the text around any of its places names another people's
    pidgin (the sentence of the first place, and 200 characters on each side of every place). Only these can be approved
    together, without opening their places.
  - **Less clear:** all others. The row says why: the explanation does not clearly call the word a Pidgin spelling or form,
    the text around one of its places names another pidgin, the explanation may name one, or the sentence is not available.
  - **Left out:** the explanation names another people's pidgin (the names are the `OTHER_PIDGINS` list), or the word is the
    term itself ("neopidgin").
  - **A book about another people's pidgin gets no fold:** more than half of its explanations that say "pidgin" name another
    people's, or stand on words tagged as one (Tok Pisin).
  - A word form that already has a row to decide (a name in some places, a tag of the AI's) keeps that one row and is not
    listed twice. In a book where the AI tagged nothing at all, every form is a row under "Left Untagged by the AI", and
    this fold does not appear.
- **It is optional.** The fold is in no count of what is left to review, and it never keeps "Language Tags", "Finish
  review" or Ready waiting. Without an approval, nothing is written: the PDF, the report and the record stay as they were.
- **What is recorded:** the form's `suggested` (the language, `"from": "explanation"` and the name of the person who
  approved it) beside its `decided`, and in review.md under "Language Tags" a line for each reviewer: "31 word forms tagged as
  Pidgin by Kim". The AI's own answer can't set `suggested`: it is removed from a work order before the review.
- Books reviewed before this get the fold when their review page is opened again.

### Words not tagged

#161 (find words split at their first or last letter): a word the finder read whole, whose letters the PDF stores in
runs that no one language tag can cover (different elements, a drop cap, spoken text in the way, sideways text), is
never sent and never tagged. The record keeps the count, the reasons (codes) and the first 200 forms with their pages
(`language_status.unplaced`).

**Sideways text** (#227; code `line`), such as a rotated table heading: most letters of a word printed sideways stand on
a line of their own for the finder, so a word read whole can be cut between its two pieces, often at an ʻokina. Such a
word is listed. Two pieces of several letters each are read as two words, unless together they are an English word.

review.md's Language Tags section says "**Words not tagged (N):** each is printed as one
word, but the PDF stores its letters in separate places, so no language tag can cover it. They may be in another
language; the list gives their pages." The review page doesn't show them, since nothing can be decided about them there.

The count is in the Language Tags line's details ("Approved (… · 12 words not tagged)"). It is not a
condition of Ready. A place the executor refuses late (the page would look different, …) is not
counted here: it is in "Not placed by the pipeline".

**A letter in its own child tag is no longer a reason** (#170). A publisher's export may put one letter of a word (an
accented "ô" drawn in another font) in its own Span inside the paragraph: P [ "… Ky" ‖ Span [ "ô" ] ‖ "nggi …" ]. Such a
word is now an ordinary candidate, sent to the language step and decided on its row in "Languages", and one Span with
the language is written over the whole word, the child moved inside.

The child must be a Span (after the role map)
carrying nothing but its class and an ID nothing refers to (no table header names it), hold only letters, have no
spoken text in or around its marks, and be covered whole by the word; a /Lang in its marks is removed with the
word's. Other shapes (a word split between a list label and its body, a child holding other text or tags) are still
listed here. On the test books this moved one test book's list from 573 words to 8, and another's from 13 to 0.

### Sending, retries and interruptions

#135 (parallel requests):
- **Several requests at once:** up to `LANGUAGE_PARALLEL` (default 32, per PDF; #220), lowered toward 96 in all
  across the PDFs of a batch or the app's single runs, never below 16 (see [Options](options.md#batches)). `AI_PARALLEL` (16) is for the figure
  requests and page readings, and for the language step too when `LANGUAGE_PARALLEL` is not set and `AI_PARALLEL`
  is, exactly as before #220. `LANGUAGE_PARALLEL=1` sends them one after another, in order. The replies are kept in request order, whatever order they
  come back in. The log prints one line per request as it finishes ("request 3 of 15: …, done in 41 s (5 of 15 done)").
- **One retry:** a request that fails (an error from OpenRouter, no connection, no reply in time, a reply that breaks off or isn't JSON, a reply that reports an
  error (`finish_reason` "error", or an error object beside its answer), or a reply with no decisions that can be read) is sent once more, 60 s after "too many requests" (429) and 20 s after anything else. It is
  sent only when its worst case still fits the step's limit (`LANGUAGE_MAX_USD`), the PDF's (`BOOK_MAX_USD`, with
  what the PDF has spent) and the credit; otherwise the record says which limit had no room. A request that still fails leaves its word
  forms to the reviewer ("No AI answer", `failed`). A request that was sent but got no reply in time, one that broke
  off or isn't JSON, or a server error (5xx) may have been charged: it counts at its worst case toward the limits, never as
  money spent. One that never got through (no connection) or that OpenRouter refused (an error code such as 402 or 429)
  counts as free, unless the error reply reports usage or a cost: that charge is counted.
- **A reply cut off, or read only in pieces** (not valid JSON as a whole, its decisions read one by one), keeps every
  decision it finished. The word forms it never reached (no decision, and no refused answer of their own) are sent once
  more, as one smaller request
  (`language_requests/NNNr.request.json`; its entry in `language_run.json` has `resend_of`). That resend is never resent
  itself. Answers the check refused (`echo`, `tag`, `invalid`) are never sent again: the same answer would most likely
  come back, and it would be paid for twice. A rerun with the same prompt keeps the pair, with no new request.
- **An interruption** (Ctrl+C in a terminal run of `run_api.sh`, `batch_api.sh` or `name_languages.py`, or an error
  while requests are out) sends nothing more: no waiting request starts, and the step does not wait for the requests
  already sent. Those may still be charged. Each is kept in `language_run.json` under `stopped_in_flight` at its worst
  case, since its charge isn't known, and counts toward the PDF's limit (never as money spent). For a request stopped during
  its second try, what the first try cost is known (`paid_usd`): it counts as money spent, beside the second try's worst case. So an
  interruption can cost what the requests already sent cost, at most their worst cases. A rerun keeps these, and what an earlier attempt
  paid (`earlier_cost_usd`), even with another model or prompt. review.md's run line names any such worst case apart
  from the cost ("up to $X more for N AI request(s) … whose charge is not known").

| File | What it holds |
|---|---|
| `_audit/lang_candidates.json` | every candidate form and its places (a working file, deleted with the audit after the report) |
| `language_estimate.json` | the expected and worst-case cost, before any request (a working file) |
| `language_run.json` | (a working file; `record.json` keeps it as `language_run`, without the requests' text) model (and `earlier_models`, when kept requests were answered by another), prompt, each request's model, reply, usage, cost, when it was sent and finished (`sent_at`, `finished_at`, clock seconds, comparable across PDFs run side by side), the AI's decisions by form, those of an earlier try (`older_answers`, by form, each with its model and prompt; `used` marks the ones that hold now), the reading rule's (`local`, `reading_rule`); while requests are out, `in_flight` (each one's worst case); after an interruption, `stopped_in_flight` |
| `reviews/_audit/language_contexts.json` | the context lines the review page shows |

## The Ready rule

"Ready to Ship?" lists "Language Tags":
- **Not Applicable** when the word forms for the language step were counted and there were none: the audit's
  candidates (kana and hangul are tagged locally and don't count) and the PDF's own language tags;
- **Not Done (why)** when it found some but the step decided none. This blocks Ready, since the PDF would ship
  without language tags. The reason is one of:
  - "the language step was turned off" (`LANG_TAGS=off`);
  - "the language step was left out: over the limit per PDF";
  - "the language step was left out: over its own limit";
  - "the language step was held: more word forms were found after the estimate" (nothing was sent: the new estimate
    has to be seen first; ask the AI again);
  - "the language step was held: new page readings changed some words" (ask the AI again);
  - "the language step was not started: its estimate was not accepted" (the question in the terminal wasn't answered
    with yes);
  - "the language step did not finish";
  - "the language step was not run".
- **Not Done (not checked)** when the count couldn't be made (the audit's `lang_candidates.json` missing, or an
  error): the line fails closed and blocks Ready.
- **Not Reviewed (N word forms to decide on the review page)** until the reviewer has decided every form;
- **Not Reviewed (N word forms the AI left untagged to confirm on the review page)** when the step ran but the AI
  proposed no tag at all: every form is then a row under "Left Untagged by the AI", for the reviewer to confirm or tag,
  so the line never reads Not Applicable after the step ran. A form inside a whole known Latin phrase that the AI left
  untagged is also a row, and counts here (see [Dictionary Marks](#dictionary-marks));
- **Approved (reviewer on date)** when none is left.
- Words the finder could not place (see "Words not tagged") add "· N words not tagged" to the details of any of these,
  without changing the value. A PDF with no word forms to decide but some words not tagged reads **Not Applicable (no
  word forms to decide · N words not tagged)**: Not Applicable still means there was nothing to decide, and the details
  say what was found.

The record keeps what happened as `language_status` (`candidates`: the word forms found, and `state`). A record made
before this (2026-11-14) has none, and its line reads as it did.

Work orders from before #118 (the work-order prompt's `language` key: kana runs and explicit runs) are approved with the
work order and read "Not Applicable" here. Runs made during #118's stage C (`language_parts` version 1, before the
Languages section existed) have no rows to decide: their "Language Tags" line stays "Not Reviewed". To review such a
PDF, run it again (a fresh run, or a FROM= rerun with LANG_REPLY= of a version 2 language run).

## Request size

A request holds up to 150 word forms of one PDF (`lib/langreq.py` `FORMS_PER_REQUEST`), under that PDF's title.

This was tested on 2026-11-14 against 50 forms a request, on the same first 300 or 150 word forms of three test books
(Chinese in Hawaii, the Ryukyus, a book on Japan), each request under its own PDF's title, 3 runs each: 150 forms gave
no more wrong answers than 50 (2 against 14 over three runs on 46 test items; 0 against 4 counted once per item) and
the same number left for the reviewer, at a lower cost.

An earlier test that mixed PDFs in one request lost each PDF's title, and showed how much the title matters
(Cantonese answers on the book on Chinese in Hawaii).

## Cost

Each request's answer may run to 800 tokens plus 200 for each of its first 20 word forms and 130 for each additional one
(`lib/costs.py allowance`; raised 2026-11-14 after 58 of 1,040 test replies reached the earlier 300 + 100 per form).
Output is billed as used, so this raises only the worst case the estimate shows, not what a PDF costs.

On the large Japanese-subject test book (2,722 forms, 19 requests, 10 words of context) the worst case is about $4.84 (expected about $2.90),
within the language step's default limit ($6 then, $25 since #155); with the work order it is about $5.46, within the default per PDF ($8 then, $50 since #155).

The language step's model is Sonnet 5.6 since 2026-12-24 (see [Sonnet 5.6 against 5.5](#sonnet-56-against-55)). Opus 5.5 was no more accurate
than Sonnet 5.5 on the 473 test items and costs about 2.2 times as much. Sonnet 5.6 and 5.5 have the same price per token and cost about
the same: in paid runs with the current prompt, $0.094 per 100 forms with 5.6 (7,403 forms) and $0.096 with 5.5 (101,414 forms). With Sonnet 5.5, a PDF with 2,800 forms
(the large Japanese-subject test book) cost $2.53; one with 840 forms (ryukyu) $0.78. A PDF with no candidates costs nothing.

## Dictionary Marks

From #141's measurement, the review page's "Languages" rows may show one of two lines. **Both are facts
beside the AI's answer. Neither changes the answer, the default choice or "Approve all on this page"; nothing about them is sent
to the AI.** Latin only: no line appears for any other language.

| Line | Shown when | What the reviewer does |
|---|---|---|
| "Also found in a Latin dictionary." | the AI tagged the form Latin, and every word of it is a Latin form in Whitaker's Words | decides the row as usual; the line is a second source agreeing |
| "Part of the Latin phrase "prima facie", used in English text. Decide whether it should be tagged as Latin." | the AI left the form untagged (English, a name, or no answer), and one of its places sits inside a whole phrase of the list. Where the AI's own low-confidence guess is Latin, the line leaves out "used in English text" | decides: "Leave untagged" (the default) or "Change Language" to Latin |

- **A Latin row the list doesn't hold shows nothing.** These are mostly titles and names; a missing line is not a warning.
- **An untagged phrase is a row:** a phrase form the AI left untagged becomes a row under "Left Untagged by the AI"
  and counts in "Language Tags" until it is decided. When the AI tagged nothing at all, every form is a row anyway.
- **Only phrases whose words the finder already sends can be marked.** "per se", "vice versa", "ad hoc" and "status quo"
  are English-list words, so they are never candidates.
- **Whether a Latin phrase in English text is tagged is the reviewer's call:** WCAG 3.1.2 exempts phrases that have become
  part of the vernacular. The line shows the fact; the reviewer decides.
- **Where it comes from:**
  - The finder (`lib/langcands.book`) records `latin_list` and `latin_phrase` on each place, from the same page words it
    reads; `lib/latinlist.py` does the matching.
  - The language step carries both onto the work order's forms.
  - The review page decides which line to show from them and the AI's answer.
- **The data:**
  - `pipeline/data/latin-whitaker.json`: Whitaker's Words, upstream commit `fb7fb6f`, under its own permissive notice in
    `latin-whitaker.LICENCE`;
  - `pipeline/data/latin-phrases.txt`: 83 phrases. 55 were written for the measurement; 28 were added on 2026-11-21
    ("materia medica", "locus classicus", "summum bonum" and the like).

  See `pipeline/data/README.md` for the sources, checksums and how to build them again.
- **Runs whose audit predates this change** have neither fact, so no line shows.

## Dictionaries measured (#141)

#141 (Language step: test downloaded dictionaries for deciding word forms locally) measured the sponsors' workflow
("Latin Language & Species Name Vocabularies for ADA In-Text Tagging"): a species pass, a Latin phrase pass, a Latin word
pass accepted only inside a multi-word Latin span, a stoplist and a review sheet, plus word lists for the test books' other
languages. **Nothing is adopted: no list decides a word form in the pipeline.** `pipeline/tools/dict_measure.py` runs the
measurement (`build` makes plain word lists from each download; `run` applies the workflow to a set of test books' candidate
forms). The downloads stay outside the repository, one folder per source:

| Source | For | Licence |
|---|---|---|
| LiLa Lemma Bank (`lemmaBank.ttl`, github.com/CIRCSE/LiLa_Lemma-Bank) | Latin lemmas | CC BY-SA 4.0 |
| Whitaker's Words (data files, github.com/mk270/whitakers-words) | Latin stems and endings | free for any use (its LICENCE.txt) |
| Wiktionary via kaikki.org (Latin, Hawaiian, Japanese, Korean, Tagalog) | words, forms, romanizations | CC BY-SA and GFDL |
| Open Multilingual Wordnet 1.4 | Japanese and Chinese written forms (1.4 has no Latin, Hawaiian, Korean or Tagalog wordnet) | per wordnet (both used: free for any use, with the notice) |
| Wikidata lexemes dump | lemmas and forms by language | CC0 |
| GBIF Backbone Taxonomy (backbone.zip, August 2023 release) | genera and species | CC BY 4.0 |
| Catalogue of Life (`latest_dwca.zip`, 2026-11-11 release) | genera and species, a name check beside GBIF | CC BY 4.0 |
| NCBI Taxonomy (`taxdump.tar.gz`) | genera and species (scientific names), a name check beside GBIF | public domain (US government information) |
| Lewis & Short (Perseus Digital Library TEI XML) | Latin headwords (no inflected forms) | CC BY-SA 4.0, crediting the Perseus Digital Library |
| GNfinder 1.3.0 (release binary, sha256 checked against the release) | scientific names in text; run offline, never with verification | MIT |
| LatinCy `la_core_web_lg` 3.9.8 (its own environment) | Latin lemmas | MIT |

**What it found** (2026-11-20; the saved answers of two earlier language runs, and #142's scored test set):
- On a Latin-heavy test book, the workflow decides most Latin forms the way the AI does (934 of 1,294 forms; 25 disagreements,
  each one the dictionary's mistake: French, German and English words).
- On every other test book, the Latin lists take words of other languages as Latin (Hawaiian, romanized Japanese, Bikol,
  Vietnamese, Sanskrit, pieces of split words): 36–42% of the workflow's decisions on the first run's test books disagree with the
  AI, 96% on the second's. (Figures from the second measurement, 2026-11-20, which also stopped words written with letters
  Latin doesn't use, such as IPA respellings, from matching shorter Latin words.)
- The three species checklists agree: Catalogue of Life finds about what GBIF finds, NCBI Taxonomy fewer names. All three
  match Hawaiian, Japanese and Bikol words that are also genus names ("lehua", "hala", "kita").
- On the scored test set every list is wrong more often than the AI on the same items.
- So the dictionaries would add review work rather than save it; the money they could save is about $1 a PDF at most.

## Scoring another model

#142 (compare Google's current models with the one in use): any model OpenRouter lists can be scored on the language
test set (the 250 everyday and 223 harder "masked" items of #118), with the same prompt and requests, and no new code.
Paid: each run is approved first, with its amount.

1. **A folder of its own** under `runs/` with the request set and the items: copy `requests/W10.json` and `items.json`
   from the test folder (`runs/118-language-tagging/ctx15/`: the requests scored at 98.0% with Sonnet 5.5), so the replies
   and the ledger stay in that folder.
2. **Check the model's privacy setting first** (a fraction of a cent; a made-up word, no PDF text):
   `python3 tools/lang_test.py probe DIR --model ID --cap USD --ledger spend.json --prompt ../prompts/language_v3.md`.
   A refusal means no provider serves the model with `data_collection: deny`: don't test it.
3. **One run**:
   `python3 tools/lang_test.py send DIR --model ID --run 1 --set W10 --cap USD --ledger spend.json --prompt ../prompts/language_v3.md`
   (name language_v3 to reproduce #142's scores, or language_v4.md, the step's current prompt, to score today's; the
   tool's own default is the older v1).
   - For a model that reasons, add `--reasoning-effort low` and `--max-tokens 12000`: reasoning counts inside the
     token limit, and a cut-off reply is scored as a miss.
   - The cap is checked before every request, against the same token figure the request carries; a reply with no
     cost reported is counted at its worst case. The ledger records each request's provider, reasoning setting, time
     and finish reason.
4. **Score** (free): `python3 tools/lang_exp.py DIR NAME=MODEL/W10 … --ledger spend.json --md DIR/score.md`. Each
   variant shows right, wrong (at high or medium confidence), untagged or low, cut off, and the same answer in every run,
   with 95% ranges, for the everyday and the masked items apart. More runs narrow the range.

**Results (#142, 2026-11-19; 3 runs each; Sonnet 5.5's saved replies scored again with today's reply check):**

| Model | Everyday items right (wrong) | Harder items right (wrong) | Cost a run | Seconds a request |
|---|---|---|---:|---:|
| Claude Sonnet 5.5 (the default then) | 98.0% (0.8%) | 96.6% (1.8%) | $0.86 | – |
| Gemini 3.8 Flash | 99.1% (0.7%) | 96.6% (3.4%) | $0.22 | 4.8 |
| Gemini 4 Hydrogen | 99.2% (0.8%) | 96.6% (3.1%) | $0.76 | 13.4 |
| Gemini 4 Argon | 97.3% (0.8%) | 96.7% (3.3%) | $0.56 | 11.5 |
| Gemini 4 Neon | 97.7% (0.8%) | 97.5% (2.5%) | $1.63 | 17.0 |

Every Google model was served by Google under `data_collection: deny`, with reasoning at low effort and `max_tokens`
12,000. Two of Flash's everyday answers were cut off (0.3%); no other reply was. The reply check dropped 3 of Flash's 1,419 answers (2 with a language tag the step may not
write) and none of the others'. The Google models answer nearly every item, so on the harder items (Han with no reading
nearby) they are wrong more often than Sonnet, which leaves more of those for the reviewer.

The fixed adoption rule (`tools/lang_exp.py adopt`) picked Gemini 4 Neon: it drops Flash, Hydrogen and Argon on the harder
items, and keeps Neon because Neon leaves no harder item untagged where Sonnet leaves 11 over three runs. Sonnet 5.5 was
kept as the default all the same.

Neon's answer on every item comes at the price of about 5 more wrong tags on
the harder items (17 against 12 over three runs), at about twice the cost ($1.63 a run against $0.86). An untagged item
is left for the reviewer to name, while a wrong tag is put before the reviewer as the answer. Gemini 3.8 Flash matches Sonnet on everyday items at a
quarter of the cost; a change of default would need a paid run on a test book first.

### Sonnet 5.6 against 5.5

**Results (#227, 2026-12-24):** 927 test items (the 473 above and 454 newer ones), one run of each model, both with the current prompt
`language_v4.md`. The table above was scored with `language_v3.md` on the 473 items alone, so its percentages can't be set beside these.

| Model | Everyday items (507): right, wrong, untagged | Harder items (420): right, wrong, untagged | All right | Cost of the run |
|---|---|---|---|---:|
| Claude Sonnet 5.5 (the default until then) | 501, 2, 4 | 404, 11, 5 | 905 (97.6%) | $1.79 |
| Claude Sonnet 5.6 (the default) | 499, 3, 5 | 408, 12, 0 | 907 (97.8%) | $1.86 |

- **On the test items the two are level.** 5.6 leaves fewer items untagged (5 against 9) and gives two more wrong tags (15 against 13).
- **On real books 5.6 was preferred.** On eight test books the two models' answers differed in 100 of 7,370 word forms. Two AI judges looked at
  all 100 without knowing which model gave which answer; where both preferred the same one, it was 5.6 for 32 and 5.5 for 13. The judges are AI models, not people.
- **Cantonese:** one test book prints Cantonese readings, so Cantonese (`yue`) counts as right for its Chinese items, everyday and harder alike. Both
  models are scored that way here. `tools/lang_test.py` builds new test sets with that rule; test sets built earlier stay as they are.
