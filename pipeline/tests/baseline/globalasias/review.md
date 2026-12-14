# Remediation Review: globalasias.pdf

Result: `globalasias_remediated.pdf`

393 pages · run December 14, 2026, at 1:40 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v15 (2c6e84762aa863a6) · AI cost $0.278 ($0.0007 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 1.4s · audit 34.9s · reuse saved reply 1.3s · apply 69.7s · verify 68.1s · total 175.4s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was not run · 1 word not tagged)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 11 (7 deferred by the AI · 1 deferred by the executor · 3 CHECK rows)  
**AI decisions:** 44 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 4,247 · tag-tree index entries 242 · note IDs 57 · link descriptions that were only a URL 18 · figures moved to their page 12 · Document root 1 · title shown in the window 1 · empty tags removed 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 checks) → 0 after (0 checks) · 0 newly failing

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Figures: none below 150 ppi: 20 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 25 (printed 10); 96 ppi on PDF 42 (printed 27); 96 ppi on PDF 67 (printed 52); 96 ppi on PDF 72 (printed 57); 96 ppi on PDF 74 (printed 59); 96 ppi on PDF 86 (printed 71); 96 ppi on PDF 88 (printed 73); 96 ppi on PDF 119 (printed 104); 96 ppi on PDF 138 (printed 123); 96 ppi on PDF 177 (printed 162); 96 ppi on PDF 178 (printed 163); 96 ppi on PDF 241 (printed 226); 96 ppi on PDF 297 (printed 282); 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 318 (printed 303); 96 ppi on PDF 334 (printed 319); 96 ppi on PDF 336 (printed 321); 96 ppi on PDF 336 (printed 321) · a person puts in a sharper copy by hand, where one exists | 17 pages, PDF 25 (printed 10) to PDF 336 (printed 321) | [Automated Checks](#automated-checks) |
| No link whose only text is a URL: 1: PDF 5 (printed iv) | PDF 5 (printed iv) | [§7](#7-links-whose-description-was-only-a-url-19) |
| Executor applied every decision: 1 rejected · 0 failed (listed under "Decisions not applied") | see §16 | [§16](#16-decisions-not-applied-1) |
| 35 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run) | 18 pages, PDF 52 (printed 37) to PDF 363 (printed 348) | [§15](#15-deferred-by-the-executor) |
| The text layer drops ligatures and splits words in justified text. Examples: 'Identifers', 'Classifcation',… | PDF 5 (printed iv), PDF 121 (printed 106), PDF 278 (printed 263) | [§14](#14-deferred-by-the-ai) |
| … and 6 more | | §14 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a person to check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | OK | 0 untagged characters · 0 untagged objects |
| Untagged paths: none left | OK | 0 untagged paths |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
| Page-level figure wrap | OK | no page with only an untagged drawing |
| Figures: none below 150 ppi | **CHECK** | 20 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 25 (printed 10); 96 ppi on PDF 42 (printed 27); 96 ppi on PDF 67 (printed 52); 96 ppi on PDF 72 (printed 57); 96 ppi on PDF 74 (printed 59); 96 ppi on PDF 86 (printed 71); 96 ppi on PDF 88 (printed 73); 96 ppi on PDF 119 (printed 104); 96 ppi on PDF 138 (printed 123); 96 ppi on PDF 177 (printed 162); 96 ppi on PDF 178 (printed 163); 96 ppi on PDF 241 (printed 226); 96 ppi on PDF 297 (printed 282); 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 318 (printed 303); 96 ppi on PDF 334 (printed 319); 96 ppi on PDF 336 (printed 321); 96 ppi on PDF 336 (printed 321) · a person puts in a sharper copy by hand, where one exists |
| Empty tags removed when proven empty | OK | 1 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | OK | all grouped |
| No link whose only text is a URL | **CHECK** | 1: PDF 5 (printed iv) |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 18 · H3 27 · H4 56 · H5 47 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 22 figures, 0 placeholder |
| Every Note has a unique ID | OK | 57 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 84 bookmarks |
| Model reply held one work order | OK | one |
| Executor applied every decision | **CHECK** | 1 rejected · 0 failed (listed under "Decisions not applied") |
| Language tags hold their words | OK | 12 tags checked · 0 not matching their words or language · 32 of the PDF's own tags say another language in their text |
| Nothing deferred by the executor | **CHECK** | 2 deferred (listed under "Deferred by the executor") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without ToUnicode |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 187 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Global Asias: Tactics & Theories" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 checks) → after: 0 WCAG rules failed (0 checks) · 1 PDF/UA-only rules not counted |
| veraPDF: no rule newly failing or failing more often | OK | 0 fixed · 1 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 22 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 372 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 1 already in the original, of 39 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Global Asias: Tactics & Theories" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (21)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | Global Asias: Tactics & Theories, edited by Tina Chen and Charlotte Eubanks. Cover image shows a Mattang navigation chart, a stick chart made by a Marshallese creator. The chart is in the shape of a square, with interwoven sticks in both straight and curved lines.\x00 | Cover of Global Asias: Tactics & Theories, edited by Tina Chen and Charlotte Eubanks. A Marshallese mattang navigation chart of interwoven sticks, in a grid with curved lines, sits on a black background above a blue band that carries the title and editors' names. Blue concentric curves and green stripes fill the right edge. |
| PDF 5 (printed iv) | Logo\x00 | Creative Commons Attribution-NonCommercial-NoDerivatives (CC BY-NC-ND) license logo |
| PDF 25 (printed 10) | black text on white background, detailing time zones, and daily shedule for conference | Timeline titled Waymarks for a Collaborative Journey, running from summer 2021 to fall 2022. Time zones GMT+8, GMT+1, GMT, GMT-5, GMT-6 and GMT-8 sit above wavy lines, and a looping path links colored stages: Make Craft, Embarking, Waypoint: Sounding, Waypoint: Bearing, Waypoint: Deviation, Drifting/Drafting, Parallax and Voyaging. Each stage has a short note on the team's tasks, from assembling teams and holding keyword meetings to drafting research forums and submitting final drafts to the press. |
| PDF 42 (printed 27) | long banner with white background and random patches of black, purple, brown, and red runnning its length | Three horizontal strips of a mixed-media artwork on pale paper, with a purple band running through each. They hold maze-like spirals, red and black grid and labyrinth patterns, map-like line drawings and small black and red marks. |
| PDF 67 (printed 52) | Spilhaus World Ocean Map based on the Spilhause projection world oceans form a singular, contiguous and connected body of water | Spilhaus World Ocean Map: the world's oceans drawn as one continuous blue body of water, with the continents split apart around its edges. Labels include the Atlantic, Pacific, Southern and Arctic Oceans, Asia, Africa, Europe, the Americas, Australia, Antarctica, and places discussed in the chapter such as Kochi, Tokyo, Hawai‘i, Guåhan, Tulare County, Alaska and British Columbia. |
| PDF 72 (printed 57) | flyer format for meeting notes, green, blue, and white text on grey background | Notes from Team TRANSITS Meeting 2 (February 22), as light text on a dark background. Headings ask what questions and conversations the team has about building pedagogical resources, what it hopes to disrupt (linearity, singularity, rigid structure), and what a transits-based syllabus might look like. Bullet points cover student choice, syllabus-as-map, mapping exercises, podcasts and program design. |
| PDF 74 (printed 59) | definition of transire in black and white text | Etymology of 'transit' as a diagram of text. Latin trans (across, beyond) plus ire (to go) gives transire and transitus, then the noun transit, 'the act of passing across or through'. For the verb, it lists words for being in motion (transplant, translate, transfuse, transmigrate) and for being motionless (transfix). |
| PDF 86 (printed 71) | Confederate flags juxtaposed with South Vietnamese flags at the January 6 insurrection. | Scaffolding at the US Capitol on January 6, 2021, draped with a giant American flag. Confederate, South Vietnamese and other flags fly from it, and a crowd gathers below. |
| PDF 88 (printed 73) | white and purple sheets of paper with text hanging on wires in wooden room | Sheets of white and purple printed paper hang on wires inside a wooden-beamed room. They carry fragments of words, including 'We are still here' and Vietnamese phrases. |
| PDF 138 (printed 123) | Middle aged woman in blue suit stands behind next to middle aged man behind a second podium against a background of text  | A woman in a gray jacket and an Indigenous man in a headband and striped shirt stand at separate podiums at the 2016 apology ceremony. Behind them is a backdrop of Indigenous group names with large Chinese characters and the year 2016. |
| PDF 177 (printed 162) | Black text on white background in two columns. One column in Japanese script, one in English. On second page same design, one column in English the other in Arabic. Final column beneath these in English. | Page image of a poem by Lee Chonghwa, 'Murmurs as Political Thought', set in two columns: the English text on the left, the Japanese text on the right. The poem is titled 'Bē/Boat' and ends with the words Nation-state, Ethnos/Race, Man, Woman. |
| PDF 178 (printed 163) | Black text on white background in two columns. One column in Japanese script, one in English. On second page same design, one column in English the other in Arabic. Final column beneath these in English. | Page image with two poems. At the top, 'The Passport' by Mahmoud Darwish appears in English on the left and Arabic on the right. Below it is a prose poem in English, 'Mirror Words' by Don Mee Choi, about translation and disobedient words. |
| PDF 241 (printed 226) | Black text on white background split into columns on left and right side of page. Divided by dotted black line running down the middle of the page. | Two-page spread, divided by a dotted vertical line, with couplets from Agha Shahid Ali's 'Beyond English' set in sparse lines. Each couplet ends with the words 'beyond English'. Small vertical dots mark the gaps between couplets, and the poem's title and the poet's name appear at the lower right. |
| PDF 297 (printed 282) | A blue orb with yellow flecks and an orange orb rest against a grey background, bordered in yellow. | Abstract collage painting: a blue circular shape with yellow flecks and an orange circle sit against a dark blue-grey field, crossed by thin red vertical lines and edged in yellow and purple brushwork. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map of the Kashmir region from a Chinese perspective. China is shaded in brown, including Aksai Chin and the Shaksgam Valley. The Pakistan- and India-administered parts of Kashmir are shown unshaded, divided by the Line of Control and the Siachen Glacier. Afghanistan, Pakistan and India are labeled. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map of the Kashmir region from a Pakistani perspective. Pakistan and the Pakistan-administered areas (Gilgit-Baltistan, Azad Jammu and Kashmir, Khyber Pakhtunkhwa, Punjab) are shaded brown. Indian-administered Kashmir is hatched and labeled as illegally occupied, with the Line of Control and an undefined frontier with China. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map of the Kashmir region from an Indian perspective. The Indian Union is shaded brown and includes the Union territories of Ladakh and Jammu and Kashmir, plus Himachal Pradesh and Punjab. The Line of Actual Control, Siachen Glacier, Daulat Beg Oldie and Aksai Chin are marked, with China, Pakistan and Afghanistan around it. |
| PDF 318 (printed 303) | Map of the world showing Afro-Asian connections, with multiple lines indicating individuals who traveled to attend conferences.  | World map turned sideways, with green, yellow and red lines converging on black dots that mark Afro-Asian conferences: the Asian Women's, Afro-Asian Writers', Asian Socialist, Asian-African, Afro-Asian People's Solidarity Organisation, Second AAPSO and All-Africa People's conferences. The lines trace the journeys of individuals who traveled to attend them. |
| PDF 334 (printed 319) | A brick building at night illuminated by neon lights. Beside the entrace a neon sign reads "Pizza Hut." | A brick building in a Beijing hutong at night, lit by red lanterns and a lit sign with Chinese characters above the doorway. Beside the entrance a neon sign reads 'Pizza Hut'. |
| PDF 336 (printed 321) | A busy intesection with numerous cars and pedestrians crossing at a crosswalk in the foreground, a city scape in the background. | A busy street intersection in Flushing seen from above. Many pedestrians cross at a crosswalk in the foreground, with cars waiting and storefronts with signs in the background. |
| PDF 336 (printed 321) | Beige brick building with three signs, one on top of the other, reading "Goon's 1 Stop", "Grocery and Sunderies", "Thank You Come Again." | A beige brick storefront in Clarksdale, Mississippi, with a sign for Goon's Package Store and a pole sign reading 'Goon's 1 Stop', 'Grocery and Sundries' and 'Thank You Come Again'. Power lines run overhead. |

### 2. Figures That Kept Their Existing Alt Text (1)

Not changed by the AI. Check they are adequate.

| Page | Alt text |
|---|---|
| PDF 119 (printed 104) | Illustration of adult man in red shirt and short pants smiling at woman in purple gown on a white background with floral design border. |

### 3. Headings

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 22 (printed 7) | Ecology |
| PDF 96 (printed 81) | Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific Alexander Murphy |
| PDF 147 (printed 132) | Indigenous, Everyone? Jenny Chio |
| PDF 183 (printed 168) | Offshoring Disciplinarity: Asia–Latin America as Method Junyoung Verónica Kim |
| PDF 233 (printed 218) | Module 6: Asia–Latin America as Method Junyoung Verónica Kim |

### 4. Elements Retyped by the AI (7)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 37 (printed 22) | Concept 1: Relational Nonalignment | H3 | H4 |
| PDF 39 (printed 24) | Concept 2: Structural Dissonance | H3 | H4 |
| PDF 40 (printed 25) | Concept 3: Imaginable Ageography | H3 | H4 |
| PDF 117 (printed 102) | Notes to Convergence 1 | H5 | H3 |
| PDF 175 (printed 160) | Notes to Convergence 2 | H5 | H3 |
| PDF 295 (printed 280) | Notes to Convergence 4 | H5 | H3 |
| PDF 360 (printed 345) | Notes to Convergence 5 | H5 | H3 |

### 5. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 25 (printed 10) moved to read with its page (it read after PDF 27 (printed 12); now after PDF 26 (printed 11))
- Figure on PDF 42 (printed 27) moved to read with its page (it read after PDF 66 (printed 51); now after PDF 42 (printed 27))
- Figure on PDF 72 (printed 57) moved to read with its page (it read after PDF 117 (printed 102); now after PDF 71 (printed 56))
- Figure on PDF 74 (printed 59) moved to read with its page (it read after PDF 117 (printed 102); now after PDF 74 (printed 59))
- Figure on PDF 86 (printed 71) moved to read with its page (it read after PDF 117 (printed 102); now after PDF 86 (printed 71))
- Figure on PDF 88 (printed 73) moved to read with its page (it read after PDF 117 (printed 102); now after PDF 88 (printed 73))
- Figure on PDF 138 (printed 123) moved to read with its page (it read after PDF 176 (printed 161); now after PDF 138 (printed 123))
- Figure on PDF 313 (printed 298) moved to read with its page (it read after PDF 361 (printed 346); now after PDF 313 (printed 298))
- Figure on PDF 318 (printed 303) moved to read with its page (it read after PDF 361 (printed 346); now after PDF 317 (printed 302))
- Figure on PDF 334 (printed 319) moved to read with its page (it read after PDF 361 (printed 346); now after PDF 334 (printed 319))
- Figure on PDF 336 (printed 321) moved to read with its page (it read after PDF 361 (printed 346); now after PDF 335 (printed 320))
- Figure on PDF 336 (printed 321) moved to read with its page (it read after PDF 361 (printed 346); now after PDF 335 (printed 320))

### 6. Spoken Text (ActualText) Checked Against the Print (5 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 22 (printed 7): printed "Ecol ogy" → spoken "Ecology". Applied to “Ecol ogy” only.
- Accepted, PDF 96 (printed 81): printed "Tokyo by Way of Tulare County: Jazz P erformance in the Transwar Pacific Alexander Murphy" → spoken "Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific Alexander Murphy". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 147 (printed 132): printed "Indigenous, Every one? Jenny Chio" → spoken "Indigenous, Everyone? Jenny Chio". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 183 (printed 168): printed "Offshoring Disciplinarity: Asia– Latin Amer i ca as Method Junyoung Verónica Kim" → spoken "Offshoring Disciplinarity: Asia–Latin America as Method Junyoung Verónica Kim". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 233 (printed 218): printed "Module 6: Asia– Latin Amer i ca as Method Junyoung Verónica Kim" → spoken "Module 6: Asia–Latin America as Method Junyoung Verónica Kim". Applied to the whole heading: the words sit inside a link.

### 7. Links Whose Description Was Only a URL (19)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | https://lccn.loc.gov/2024017605 | LC record available at |
| PDF 5 (printed iv) | https://lccn.loc.gov/2024017606 | LC ebook record available at |
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0/ | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 166 (printed 151) | https://ngaitahu.iwi.nz/ngai-tahu/the-settlement/settlement-offer/the-crowns-apology/ | Accessed September 11, 2023. |
| PDF 166 (printed 151) | https://www.indigenous.gov.au/reconciliation/apology-australias-indigenous-peoples | Accessed September 12, 2023. |
| PDF 166 (printed 151) | https://english.president.gov.tw/NEWS/4950 | “President Tsai Apologizes to Indigenous Peoples on Behalf of Government.” Accessed September 12, 2023. |
| PDF 345 (printed 330) | https://www.thisamericanlife.org/664/the-room-of-requirement/act-one-5 | Podcast, 7:00. |
| PDF 346 (printed 331) | https://www.antiatlas-journal.net/01-border-art-and-the-borders-of-art/ | “Border Art and Borders of Art, an Extra-disciplinary Approach.” antiAtlas Journal 1.On the border between art and knowledge, the map is a tool for explorers and world- builders. |
| PDF 346 (printed 331) | https://vimeo.com/64225987 | “Nothing to Declare.” Performance intro. |
| PDF 346 (printed 331) | https://www.jadaliyya.com/Details/29851 | “Nothing to Declare: A Review.” Jadaliyya. |
| PDF 347 (printed 332) | https://www.thefreelibrary.com/Defunt+railway+reflects+a+country+divided.-a0342683205 | F ree Library. |
| PDF 347 (printed 332) | https://www.thefreelibrary.com/Defunt+railway+reflects+a+country+divided.-a0342683205 | F ree Library. |
| PDF 350 (printed 335) | https://apdpkashmir.com/ | On the 10th of each month, families of the disappeared come together under the a egis of APDP to hold a public protest in Srinagar to commemorate the disappearance of their loved ones and to seek answers from the state about the whereabouts of the missing persons” (from APDP, “What We Do,”). |
| PDF 357 (printed 342) | https://www.sutori.com/en/item/kangnido-map-1402-europeans-were-not-the-only-ones-to-make-maps-in-fact-4144 | New York: Penguin Books. |
| PDF 357 (printed 342) | https://www.sutori.com/en/item/kangnido-map-1402-europeans-were-not-the-only-ones-to-make-maps-in-fact-4144 | Made in Kor ea. |
| PDF 357 (printed 342) | https://apjjf.org/-James-Orr/2692/article.html | Made in Japan. |
| PDF 357 (printed 342) | https://artsandculture.google.com/asset/four-large-cities-in-the-world-map-of-the-world-unknown-japanese-painter/NQFF3EzEWIpZyg | Made in Japan. |
| PDF 359 (printed 344) | https://digital.library.cornell.edu/catalog/ss:3293857 | Cornell University Library. |
| PDF 359 (printed 344) | https://fordschool.umich.edu/news/2021/anti-asian-hate-poverty-solutions-supports-u-m-chronicle-location-nature-more-1000 | Map of anti- Asian racism incidents since the COVID-19 pandemic. |

### 8. Empty Tags (1 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText, E or ID, and nothing in the file refers to it except its parent. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 1 IX

### 9. Tag-tree Index Entries Cleared (242)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed.

- ParentTree, PDF 3 (printed ii): MCID 4 (SERTF), MCID 5 (SEREDF), MCID 13 (SERED), MCID 15 (SERAU)
- ParentTree, PDF 4 (printed iii): MCID 25 (TPPUB)
- ParentTree, PDF 8 (printed vii): MCID 80 (Span), MCID 86 (Span), MCID 92 (CCST)
- ParentTree, PDF 9 (printed viii): MCID 111 (CCST), MCID 130 (CCST)
- ParentTree, PDF 10 (printed ix): MCID 164 (CCST)
- ParentTree, PDF 11 (printed x): MCID 182 (CCST), MCID 188 (Span)
- ParentTree, PDF 16 (printed 1): MCID 314 (CST)
- ParentTree, PDF 28 (printed 13): MCID 885 (CST)
- ParentTree, PDF 29 (printed 14): MCID 926 (INT_ATTR), MCID 928 (Span), MCID 929 (INT_QF), MCID 932 (INT_ATTR), MCID 933 (INT_QF), MCID 936 (INT_ATTR), MCID 937 (INT_QF), MCID 938 (INT_ATTR), MCID 940 (Span), MCID 942 (Span), MCID 943 (INT_QF), MCID 944 (INT_ATTR), MCID 946 (Span), MCID 949 (INT_QF), MCID 950 (INT_ATTR), MCID 951 (INT_QF), MCID 952 (INT_ATTR)
- ParentTree, PDF 30 (printed 15): MCID 954 (Span), MCID 958 (Span), MCID 960 (Span), MCID 962 (INT_ATTRL)
- ParentTree, PDF 32 (printed 17): MCID 1066 (Span), MCID 1068 (BL), MCID 1076 (BL), MCID 1081 (Span), MCID 1083 (BL), MCID 1085 (Span), MCID 1087 (BL), MCID 1090 (BL), MCID 1092 (Span), MCID 1098 (Span), MCID 1099 (BLL)
- ParentTree, PDF 68 (printed 53): MCID 3154 (Span), MCID 3155 (CT), MCID 3157 (Span), MCID 3159 (Span), MCID 3160 (CST), MCID 3162 (Span)
- ParentTree, PDF 70 (printed 55): MCID 3240 (Span), MCID 3243 (BL), MCID 3245 (Span), MCID 3248 (BLL)
- ParentTree, PDF 73 (printed 58): MCID 3351 (H2A)
- ParentTree, PDF 80 (printed 65): MCID 3711 (VF), MCID 3712 (V), MCID 3713 (V)
- ParentTree, PDF 81 (printed 66): MCID 3715 (V), MCID 3716 (V), MCID 3717 (VL), MCID 3720 (H2A)
- ParentTree, PDF 88 (printed 73): MCID 4154 (CAP)
- ParentTree, PDF 89 (printed 74): MCID 4162 (VF), MCID 4163 (V), MCID 4165 (V), MCID 4168 (V), MCID 4169 (V), MCID 4170 (VL), MCID 4173 (H2A)
- ParentTree, PDF 95 (printed 80): MCID 4510 (VF), MCID 4511 (V), MCID 4512 (V), MCID 4513 (V), MCID 4516 (V), MCID 4517 (V), MCID 4518 (V), MCID 4519 (V), MCID 4520 (V), MCID 4521 (VL)
- ParentTree, PDF 96 (printed 81): MCID 4524 (Span), MCID 4526 (H2A)
- ParentTree, PDF 109 (printed 94): MCID 5397 (Span), MCID 5403 (Span)
- ParentTree, PDF 112 (printed 97): MCID 5556 (Span), MCID 5557 (Span)
- ParentTree, PDF 120 (printed 105): MCID 5805 (Span), MCID 5806 (CT), MCID 5808 (CST), MCID 5810 (Span)
- ParentTree, PDF 121 (printed 106): MCID 5821 (TEPC), MCID 5829 (TEP2), MCID 5830 (TEPC), MCID 5834 (TEP2), MCID 5836 (TEPC)
- ParentTree, PDF 128 (printed 113): MCID 6237 (H2A)
- ParentTree, PDF 135 (printed 120): MCID 6601 (H2A)
- ParentTree, PDF 140 (printed 125): MCID 6915 (Span)
- ParentTree, PDF 142 (printed 127): MCID 7003 (H2A)
- ParentTree, PDF 147 (printed 132): MCID 7257 (H2A), MCID 7261 (TEPC)
- ParentTree, PDF 161 (printed 146): MCID 8153 (Span), MCID 8157 (Span), MCID 8162 (BL), MCID 8167 (BL), MCID 8170 (Span), MCID 8173 (BL), MCID 8188 (BL), MCID 8190 (P), MCID 8192 (P), MCID 8194 (P), MCID 8197 (P), MCID 8198 (P), MCID 8201 (P), MCID 8202 (P), MCID 8204 (P)
- ParentTree, PDF 179 (printed 164): MCID 9041 (Span), MCID 9042 (CT), MCID 9044 (CST), MCID 9046 (Span)
- ParentTree, PDF 180 (printed 165): MCID 9061 (H2A)
- ParentTree, PDF 183 (printed 168): MCID 9220 (H2A)
- ParentTree, PDF 189 (printed 174): MCID 9601 (H2A)
- ParentTree, PDF 196 (printed 181): MCID 10071 (H2A)
- ParentTree, PDF 197 (printed 182): MCID 10107 (ULF), MCID 10108 (ULL), MCID 10109 (TNI), MCID 10113 (ULF), MCID 10114 (UL), MCID 10115 (UL), MCID 10117 (UL2L), MCID 10118 (TNI), MCID 10120 (ULF), MCID 10126 (ULO), MCID 10127 (P), MCID 10128 (Span), MCID 10132 (Span), MCID 10134 (UL)
- ParentTree, PDF 198 (printed 183): MCID 10138 (UL), MCID 10140 (ULL)
- ParentTree, PDF 203 (printed 188): MCID 10425 (H2A)
- ParentTree, PDF 213 (printed 198): MCID 10977 (H2A), MCID 11006 (BL)
- ParentTree, PDF 214 (printed 199): MCID 11008 (BL), MCID 11009 (BL), MCID 11010 (Artifact), MCID 11011 (BLL)
- ParentTree, PDF 216 (printed 201): MCID 11152 (H2A), MCID 11166 (Span), MCID 11170 (Span), MCID 11173 (Span)
- ParentTree, PDF 217 (printed 202): MCID 11196 (Span)
- ParentTree, PDF 220 (printed 205): MCID 11473 (H2A)
- ParentTree, PDF 221 (printed 206): MCID 11486 (Span), MCID 11489 (Span), MCID 11495 (Span), MCID 11500 (Span)
- ParentTree, PDF 224 (printed 209): MCID 11698 (H2A), MCID 11707 (Span), MCID 11719 (Span), MCID 11726 (Span)
- ParentTree, PDF 227 (printed 212): MCID 11914 (H2A), MCID 11928 (Span), MCID 11930 (Span), MCID 11935 (Span), MCID 11944 (Span)
- ParentTree, PDF 230 (printed 215): MCID 12147 (H2A), MCID 12157 (Span), MCID 12166 (Span)
- ParentTree, PDF 231 (printed 216): MCID 12173 (Span), MCID 12176 (Span), MCID 12178 (Span)
- ParentTree, PDF 233 (printed 218): MCID 12379 (H2A)
- ParentTree, PDF 234 (printed 219): MCID 12393 (Span), MCID 12400 (Span), MCID 12402 (Span), MCID 12407 (Span), MCID 12410 (Span)
- ParentTree, PDF 236 (printed 221): MCID 12648 (H2A)
- ParentTree, PDF 237 (printed 222): MCID 12664 (Span), MCID 12673 (Span), MCID 12684 (Span), MCID 12689 (Span)
- ParentTree, PDF 239 (printed 224): MCID 12820 (Span), MCID 12830 (Span), MCID 12832 (Span)
- ParentTree, PDF 240 (printed 225): MCID 12836 (H2A)
- ParentTree, PDF 242 (printed 227): MCID 12892 (Span), MCID 12893 (CT), MCID 12894 (CST), MCID 12896 (Span)
- ParentTree, PDF 246 (printed 231): MCID 13091 (Span), MCID 13093 (H2A)
- ParentTree, PDF 252 (printed 237): MCID 13442 (H2A)
- ParentTree, PDF 261 (printed 246): MCID 13914 (Span), MCID 13916 (H2A)
- ParentTree, PDF 262 (printed 247): MCID 13990 (Span), MCID 13996 (EXULS), MCID 13999 (EXULS), MCID 14000 (EXULS), MCID 14003 (Span)
- ParentTree, PDF 276 (printed 261): MCID 14933 (H2A)
- ParentTree, PDF 281 (printed 266): MCID 15169 (H2A)
- ParentTree, PDF 286 (printed 271): MCID 15431 (H2A)
- ParentTree, PDF 288 (printed 273): MCID 15574 (Span)
- ParentTree, PDF 292 (printed 277): MCID 15811 (EXL), MCID 15823 (EXL)
- ParentTree, PDF 298 (printed 283): MCID 16132 (Span), MCID 16133 (CT), MCID 16135 (CST), MCID 16137 (Span)
- ParentTree, PDF 313 (printed 298): MCID 16897 (Span)
- ParentTree, PDF 324 (printed 309): MCID 17441 (H2A)
- ParentTree, PDF 329 (printed 314): MCID 17695 (H2A)
- ParentTree, PDF 333 (printed 318): MCID 17954 (H2A), MCID 17959 (TEPC)
- ParentTree, PDF 336 (printed 321): MCID 18083 (Span)
- ParentTree, PDF 346 (printed 331): MCID 18698 (Span), MCID 18750 (LBody), MCID 18764 (LBody), MCID 18765 (LBody)
- ParentTree, PDF 351 (printed 336): MCID 19041 (LBody), MCID 19050 (LBody), MCID 19051 (LBody)
- ParentTree, PDF 354 (printed 339): MCID 19187 (Span)
- ParentTree, PDF 355 (printed 340): MCID 19203 (Span)
- ParentTree, PDF 358 (printed 343): MCID 19386 (BL)
- ParentTree, PDF 359 (printed 344): MCID 19383 (Span)
- ParentTree, entries not tied to page content (annotations, forms, or keys nothing uses): key 152 MCID 5805 (Span), key 152 MCID 5806 (CT), key 152 MCID 5808 (CST), key 152 MCID 5810 (Span), key 434 MCID 12892 (Span), key 434 MCID 12893 (CT), key 434 MCID 12894 (CST), key 434 MCID 12896 (Span), key 514 MCID 16132 (Span), key 514 MCID 16133 (CT), key 514 MCID 16135 (CST)

### 10. Structure Left for a Person

- PDF 5 (printed iv): a link's description is only its URL (https://creativecommons.org/licenses/by-nc-nd/4.0/.)

### 11. Captions Paired by Position (3)

Pages with several figures: each caption was tied to the figure right next to it. Check the pairs.

- PDF 313 (printed 298): "Figure 5.1. Redrawing the Maps in Kashmir. Imperial Cartographies of Kashmir. © Stiftung…"
- PDF 336 (printed 321): "Figure 5.4. Shaolu Yu, Intersection at Main and Roo se velt Ave nues in Flushing, Queens, New York…"
- PDF 336 (printed 321): "Figure 5.5. Shaolu Yu, Goon’s Grocery Store, Clarksdale, Mississippi, 2022. Digital photo graph."

### 12. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (7da399cf5baa). Counts are failed checks; pages are from the first checks veraPDF lists for each rule, so a rule may fail on more pages. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means this run broke something the original passed. Before: 0 rules failing (the AI can act on 0, the pipeline on 0, only a person on 0). After: 0.

PDF/UA-only, not required for WCAG (not counted):

- 7.21.5-1: glyph width consistency (2 checks, PDF 25 (printed 10), PDF 74 (printed 59)), still failing

### 13. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 1 section read away from its printed place, as in the original (this run did not move it). Listen through each where it is read, or move it with move_section:
  - PDF 1 (printed Cover): Article, read after PDF 386 (printed 371)

### 14. Deferred by the AI

- **The text layer drops ligatures and splits words in justified text. Examples: 'Identifers', 'Classifcation', 'sufered', 'dif er ent', 'proj ect', 'pub lished', 'Lit er a ture'.**: The fi/ff ligature glyphs have no Unicode mapping and word spacing is broken, so screen readers and search read wrong text. Fixing it means changing the text layer or fonts, which a person must do. ActualText was only added to a few headings. [PDF 5 (printed iv), PDF 121 (printed 106), PDF 278 (printed 263)]
- **The index (PDF 368–386, printed 353–371) extracts badly: page numbers separate from their entries ('Aboriginal Australians, , , –, , 148 151 155156 300 301'), and the two columns appear to run together in the reading order.**: Entries and number ranges cannot be rebuilt from this digest without changing the text. A person should check the index structure and reading order. [PDF 368 (printed 353), PDF 369 (printed 354), PDF 370 (printed 355), PDF 371 (printed 356), PDF 372 (printed 357), PDF 373 (printed 358), PDF 374 (printed 359), PDF 375 (printed 360), PDF 376 (printed 361), PDF 377 (printed 362), PDF 378 (printed 363), PDF 379 (printed 364), PDF 380 (printed 365), PDF 381 (printed 366), PDF 382 (printed 367), PDF 383 (printed 368), PDF 384 (printed 369), PDF 385 (printed 370), PDF 386 (printed 371)]
- **Pages with no tagged text: PDF 7 (printed vi), 15 (xiv), 103 (88), 367 (352), and PDF 387–393 (printed 372–378).**: They are probably blank pages or unrelated end matter. A person should confirm they hold no real content or images that need tagging. [PDF 7 (printed vi), PDF 15 (printed xiv), PDF 103 (printed 88), PDF 367 (printed 352), PDF 387 (printed 372), PDF 388 (printed 373), PDF 389 (printed 374), PDF 390 (printed 375), PDF 391 (printed 376), PDF 392 (printed 377), PDF 393 (printed 378)]
- **Figures that are images of text: team meeting notes (PDF 72 (printed 57)), the etymology graphic (PDF 74 (printed 59)), poems and prose in English, Japanese and Arabic (PDF 177–178 (printed 162–163)), and the 'Beyond English' poem spread (PDF 241 (printed 226)).**: The alt text summarizes them but cannot carry the full text. A person should decide whether each needs a transcription as a long description. [PDF 72 (printed 57), PDF 74 (printed 59), PDF 177 (printed 162), PDF 178 (printed 163), PDF 241 (printed 226)]
- **The caption of the map on PDF 318 (printed 303) extracts as reversed text ('y la p ia dem . n ia as ro f a//:spt …'), and its page label reads 'y'.**: The caption is rotated and its text layer is reversed. It needs a person to fix it or to give ActualText from the printed caption. [PDF 318 (printed 303)]
- **The 'Vortex: Global Asias, Where to Begin' interleaf on PDF 27 (printed 12) is a graphic of several text columns, tagged as consecutive paragraphs.**: The intended reading order of the columns and repeated phrases cannot be judged from the digest. [PDF 27 (printed 12)]
- **veraPDF reports one failed rule that no work-order key can fix.**: The digest lists no rule for it. A person should read the full veraPDF report.

Reviewer note from the AI: The book is a UH Press InDesign export with well-formed headings. The H2/H3/H4/H5 outline is kept as published. Three 'Concept' headings and four 'Notes to Convergence' headings are retyped so the levels follow the structure. Two Document elements sit at the root, and the cover Article is last in the reading order; move_section puts it first. The existing TOC/TOCI tags are kept. NTX endnote paragraphs become Notes; the notes are scattered across chapters, so no notes_pages range is given. Eight single-item bullet lists (e.g. 'Topic 1' on PDF 347 (printed 332)) are left as lists. The publisher alt text for the cover and the CC logo ended in a stray NUL character and is replaced. Several publisher alt texts that were vague or inaccurate (the timeline on PDF 25, the Kashmir maps, the poem pages) are rewritten from the page images.

### 15. Deferred by the Executor

- **35 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)** have no language tag: the language step, which names their language, was not run.
- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it

### 16. Decisions Not Applied (1)

Rejected by validation or by the executor; nothing was half-applied.

- {"op": "move_section", "why": "1 candidate sections, host found: False"}

### 17. Language Tags

Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.

**Words not tagged (1):** each is printed as one word, but the PDF stores its letters in separate places, so no language tag can cover it. They may be in another language; the list gives their pages.
"Ngô" (PDF 88 (printed 73))

Runs of kana tagged Japanese by the fixed rule: 10
Runs of Hangul tagged Korean by the fixed rule: 2

## What Was Changed

| Change | Count |
|---|---:|
| document: second Document root merged | 1 |
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| heading: ActualText | 4 |
| retype → H4 | 3 |
| retype → H3 | 4 |
| figure: alt text | 21 |
| figure: caption tied (figure moved out of its paragraph) | 17 |
| figure: caption paired by position (several figures on the page) | 3 |
| notes: Note with /ID | 57 |
| language: ja on existing Span | 10 |
| language: ko on existing Span | 2 |
| links: /Contents set | 4247 |
| links: already tied to a Link inside the document | 218 |
| links: joined existing Link | 4029 |
| links: URL-only description replaced by the sentence around it | 18 |
| order: figure moved to its page | 12 |
| structure: empty tag removed (proven empty) | 1 |
| split words: word joined inside a line (spoken text) | 2402 |
| hyphens: word joined across a line end (spoken text) | 1791 |
| spoken text: placed on the corrected words | 1 |
| language: /Lang spelling tidied | 32 |
| back matter: bibliography entry tagged BibEntry | 671 |
| back matter: index wrapped in Index | 1 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 242 |

Line-end hyphens (checklist 3.3): 1,791 of 2,017 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 226 are left as printed (73 keep their hyphen; 56 can't be told by the word list or the book; 4 sit at a page or column break, or have something between the halves; 18 have a half cut short by a space inside the word; 75 were refused by a check).

Words split inside a line: 2,402 of 2,430 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole (879 are hyphenated compounds such as "thirty- one", read with the hyphen); 28 are left as printed (20 are covered by a line-end pair or a heading's spoken text; 2 have their pieces under different tags or apart in the content; 2 are untagged or rotated text; 4 were refused by a check). 4,535 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `globalasias_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. A Fail is recorded with its note and does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `globalasias_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

- PAC 2026: WCAG Check: PAC 2026's WCAG check on this version of the PDF. Anything it fails that the report does not list is a gap in the automated checks.
- Title and Language: The title shown in the window is the book's title, and the document language is the book's main language.
- Spot-Check of Pages: A few pages compared with the original in PAC's structure preview: headings, lists, tables and figures as printed.
- Color Alone: No information is given by color alone (WCAG 1.4.1).
- Contrast: Text over images and colored backgrounds has enough contrast (WCAG 1.4.3; PAC's contrast checker).
- Images of Text: No images of text where real text could be used; on scanned pages the OCR text stands in (WCAG 1.4.5).
- What Needs a Person: Every item the report lists under "For a Person to Check" was looked at.

**Screen-reader test.** Listen with a screen reader and record which one and its version:

- Title Announced: The screen reader announces the book's title when the PDF opens.
- Document Language and Passages in Other Languages: The text is read in the book's language, and passages in another language are pronounced in theirs (WCAG 3.1.1, 3.1.2).
- Heading Navigation: Moving by heading reaches each part and chapter, at the right level (WCAG 1.3.1, 2.4.6).
- Reading Order on Sample Pages: On a few sample pages, the text is read in the order it is meant to be read (WCAG 1.3.2).
- Figure Alt Text: Each figure's alt text is read, is accurate and gives its purpose; decorative images are skipped (WCAG 1.1.1).
- Tables Read with Their Headers: Moving through a table, each cell is read with its row or column header (WCAG 1.3.1).
- Links Say Where They Go: Each link's text, or its description, says where it goes (WCAG 2.4.4).
- Lists: Lists are announced as lists, with their number of items.
- OCR Pages Read Sensibly: Pages whose text comes from OCR are read as words, not as junk characters.
- Formulas: Each formula is read with the description a person wrote, or is marked for one (math goes to a person).
