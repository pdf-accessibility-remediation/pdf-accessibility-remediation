# Remediation Review: globalasias.pdf

Result: `globalasias_remediated.pdf`

393 pages · run December 30, 2026, at 6:40 AM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.306 ($0.0008 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 2.0s · audit 92.5s · reuse saved reply 1.8s · apply 128.6s · verify 46.2s · total 271.1s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was turned off · 1 word not tagged)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 6 (2 deferred by the AI · 1 deferred by the pipeline · 3 CHECK rows)  
**AI decisions:** 197 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 4,247 · tag-tree index entries 242 · links given a name 177 · link descriptions that were only a URL 129 · note IDs 57 · Document root 1 · title shown in the window 1 · figures moved to their page 1 · empty tags removed 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 20 figures below 150 pixels per inch (ppi), likely to look blurry: 96 ppi on PDF 25 (printed 10); 96 ppi on PDF 42 (printed 27); 96 ppi on PDF 67 (printed 52); 96 ppi on PDF 72 (printed 57); 96 ppi on PDF 74 (printed 59); 96 ppi on PDF 86 (printed 71); 96 ppi on PDF 88 (printed 73); 96 ppi on PDF 119 (printed 104); 96 ppi on PDF 138 (printed 123); 96 ppi on PDF 177 (printed 162); 96 ppi on PDF 178 (printed 163); 96 ppi on PDF 241 (printed 226); 96 ppi on PDF 297 (printed 282); 3 figures at 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 318 (printed 303); 96 ppi on PDF 334 (printed 319); 2 figures at 96 ppi on PDF 336 (printed 321) · a person puts in a sharper copy by hand, where one exists | 17 pages, PDF 25 (printed 10) to PDF 336 (printed 321) | [Automated Checks](#automated-checks) |
| 3 links whose only text is a web address (PDF 5 (printed iv), PDF 296 (printed 281), PDF 360 (printed 345)) | PDF 5 (printed iv), PDF 296 (printed 281), PDF 360 (printed 345) | [§7](#7-links-whose-description-was-only-a-url-132) |
| Work-order decisions not applied: 7 spoken texts (it adds or changes words or punctuation) | 7 pages, PDF 27 (printed 12) to PDF 297 (printed 282) | [§16](#16-decisions-not-applied-7) |
| 35 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run) | 18 pages, PDF 52 (printed 37) to PDF 363 (printed 348) | [§15](#15-deferred-by-the-pipeline) |
| The sideways caption of the map of Afro-Asian connections is extracted backwards and as scattered letters, s… | PDF 318 (printed 303) | [§14](#14-deferred-by-the-ai) |
| … and 1 more | | §14 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | OK | 0 untagged characters · 0 untagged objects |
| Untagged paths: none left | OK | 0 untagged paths |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
| Page-level figure wrap | OK | no page with only an untagged drawing |
| Figures: none below 150 ppi | **CHECK** | 20 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 25 (printed 10); 96 ppi on PDF 42 (printed 27); 96 ppi on PDF 67 (printed 52); 96 ppi on PDF 72 (printed 57); 96 ppi on PDF 74 (printed 59); 96 ppi on PDF 86 (printed 71); 96 ppi on PDF 88 (printed 73); 96 ppi on PDF 119 (printed 104); 96 ppi on PDF 138 (printed 123); 96 ppi on PDF 177 (printed 162); 96 ppi on PDF 178 (printed 163); 96 ppi on PDF 241 (printed 226); 96 ppi on PDF 297 (printed 282); 3 figures at 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 318 (printed 303); 96 ppi on PDF 334 (printed 319); 2 figures at 96 ppi on PDF 336 (printed 321) · a person puts in a sharper copy by hand, where one exists |
| Empty tags removed when proven empty | OK | 1 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | OK | all grouped |
| No link whose only text is a URL | **CHECK** | 3: PDF 5 (printed iv), PDF 296 (printed 281), PDF 360 (printed 345); 16 more named by their web address, listed under "Links Given a Name" |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 17 · H3 27 · H4 59 · H5 44 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 22 figures, 0 placeholder |
| Every Note has a unique ID | OK | 57 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 84 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 7 rejected · 0 failed (listed under "Decisions Not Applied") |
| Language tags hold their words | OK | 12 tags checked · 0 not matching their words or language · 32 of the PDF's own tags say another language in their text |
| Nothing deferred by the pipeline | **CHECK** | 2 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 187 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Global Asias: Tactics & Theories" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked · 1 PDF/UA-only rules not counted |
| veraPDF: no rule newly failing or failing more often | OK | WCAG and PDF/UA rules: 0 fixed · 1 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 22 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 372 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 372 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 22 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Global Asias: Tactics & Theories" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 380 pages measured · 1 page not measured: PDF 1 (printed Cover) is only a picture · PDF 72 (printed 57), PDF 119 (printed 104), PDF 313 (printed 298) and 1 more page are mostly pictures; only their printed text was measured |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (21)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | Global Asias: Tactics & Theories, edited by Tina Chen and Charlotte Eubanks. Cover image shows a Mattang navigation chart, a stick chart made by a Marshallese creator. The chart is in the shape of a square, with interwoven sticks in both straight and curved lines. | Cover of Global Asias: Tactics & Theories, edited by Tina Chen and Charlotte Eubanks. A Marshallese mattang navigation chart, a square lattice of straight and curved sticks, appears on a black field above the title, framed by blue and green bands with curved and vertical lines. |
| PDF 5 (printed iv) | Logo | Creative Commons BY-NC-ND (Attribution, NonCommercial, NoDerivatives) license logo |
| PDF 25 (printed 10) | black text on white background, detailing time zones, and daily shedule for conference | Timeline of the volume's collaboration across time zones GMT+8, GMT+1, GMT, GMT-5, GMT-6 and GMT-8, with tangled lines above a looping path through eight stages. Long description: Summer 2021, Make Craft: conceptualize project, set keywords, recruit senior colleagues, engineer application process and support for junior colleagues, sign preliminary contract with press. December 2021, Embarking: assemble teams, set up process and infrastructure for collaboration, talk with potential funders, hold first general team meeting, set up spring conversations. January 2022, Waypoint: Sounding: keyword team meetings, explore conditions of relation and nonalignment, generate research questions animating collective exploration of keyword. February 2022, Waypoint: Bearing: keyword team meetings, work through research questions, conceptualize group's research forum contribution, continue acts of suspension. March 2022, Waypoint: Deviation: keyword team meetings, begin imagining what sorts of pedagogical materials animate and are animated by the team's research forum, experiment with form. April 2022, Drifting/Drafting: keyword team meetings, draft research forum materials and upload to shared digital archive, discuss relations, elisions and collisions. June 2022, Parallax: attend hybrid week-long Summer Institute with all team members, share and workshop drafts of research forum, craft pedagogical materials, engage across field and disciplinary differences. Fall 2022, Voyaging: submit final drafts of research forums and pedagogical materials, edit and revise, secure support for continued engagement and collaboration, complete final draft and submit to press. |
| PDF 42 (printed 27) | long banner with white background and random patches of black, purple, brown, and red runnning its length | Rirkrit Tiravanija's print, three long horizontal bands layering map-like drawings and text fragments. The top band has wandering black routes and shapes; the middle band has four large maze-like line patterns in black and red; the bottom band is densely collaged in black, gray and pale purple. |
| PDF 67 (printed 52) | Spilhaus World Ocean Map based on the Spilhause projection world oceans form a singular, contiguous and connected body of water | Spilhaus World Ocean Map showing the oceans as one connected body of water, with the Pacific, Atlantic, Southern and Arctic oceans and the continents around its edges. Annotated places: US South, Palestine, Kochi, Việt Nam, Guåhan, South Korea, Tokyo, Hawai‘i, Alaska, British Columbia and Tulare County. |
| PDF 72 (printed 57) | flyer format for meeting notes, green, blue, and white text on grey background | Team Transits meeting notes in green, blue and white text on a dark gray background. Long description: Meeting 2: Feb 22 at noon PT (3pm ET). Zoom link: https://ucla.zoom.us/j/94559786834. The task: to figure out what pedagogical resources the team wants to develop. Questions and conversations: use transits as a form to understand syllabi and courses; disrupt existing conventions. Openness and points of accessibility. Transit as architecture of the syllabus; personal or idiosyncratic understanding of transit, how a student moves through the course: juxtaposition of readings (Indian Ocean and transpacific circuits, for example); transits at the level of exercises, assignments, student projects; transit at the level of the content and the level of form. Collaborative project? Share maps between students? What is the value of deconstructing a syllabus? What are we hoping to disrupt? Linearity. Singularity: try to push for multiplicity. Imposed, rigid structure: try to push for agency, contingency, convergence. What does it look like? Some student choice in readings, particularly for a second half of the syllabus. Visual language in the syllabus; syllabus as a map? Spatial understanding of the readings; disrupt assumed temporal logic, chronology. Mapping exercises: how readings, time periods, archives and objects relate and change in relation to one another. Study the circulation of culture, ethnographic mapping of cultural contacts. Syllabus and readings may be fixed, but also place-based contingency. Studio sketchbook or journal: introspective self-reflection as a transit. Juxtaposition in syllabus and curation of readings. Multiple syllabi: one for the department, one for students. Transits at multiple levels: exercise, course, department curriculum. A deconstructed syllabus may be better for upper division than intro courses; consider class size and student composition. Podcast exercise, for example for Critical Refugee Studies, with transits between episodes. Concrete examples of individual exercises. Course: guiding principles for syllabus construction, presentation and limitations, and practice-based courses. Program: cluster of courses within and across departments. |
| PDF 74 (printed 59) | definition of transire in black and white text | Etymology of “transit”, headed Interlude. Long description: Latin trans (across, beyond) plus ire (to go) gives Latin transire (cross over, go over, pass over, pass away), then Latin transitus (going over, a passage), then the noun transit (mid-15th century: the act of passing across or through). The verb transit, with its pronunciation, has two senses. 1, to be in motion: transplant, transgress, transfer (to move or transfer); translate, transpose, transect (to change sequence); transfuse, transpire (to change form); transmigrate, transmute, transmogrify (to transform or change shape entirely). 2, to be motionless: transfix (to be still with shock, horror, or awe). |
| PDF 86 (printed 71) | Confederate flags juxtaposed with South Vietnamese flags at the January 6 insurrection. | Rioters on scaffolding in front of the US Capitol on January 6, 2021, hold a huge American flag and many other flags, including a Confederate battle flag beside a yellow South Vietnamese flag with red stripes. |
| PDF 88 (printed 73) | white and purple sheets of paper with text hanging on wires in wooden room | Art installation of white sheets hung in rows from wires below a wooden ceiling, several with purple blocks, printed with scattered letters in English and Vietnamese that spell phrases such as “we are still here”. |
| PDF 119 (printed 104) | Illustration of adult man in red shirt and short pants smiling at woman in purple gown on a white background with floral design border. | Hand-painted manuscript page headed “Naturales. Tagalos.” showing a barefoot man in a red tunic and short trousers with a red headband, gold chains and a dagger, facing a barefoot woman in a long maroon and purple dress with gold jewelry. A border of flowers, birds and animals surrounds them. |
| PDF 138 (printed 123) | Middle aged woman in blue suit stands behind next to middle aged man behind a second podium against a background of text  | Apology ceremony: a woman in a gray suit at one podium and an older man in Indigenous dress with a headdress speaking at another. Behind them, large Chinese characters read 真相 2016 和解 (truth, 2016, reconciliation) over a backdrop filled with the names of Indigenous peoples. |
| PDF 177 (printed 162) | Black text on white background in two columns. One column in Japanese script, one in English. On second page same design, one column in English the other in Arabic. Final column beneath these in English. | Lee Chonghwa's text in two parallel columns, English and Japanese. Long description of the English column: Murmurs as Political Thought (or, A Political Theory of Murmurs): In Search of Ways to See the Sorrow and Things Hidden. Lee Chonghwa. Bē/Boat. Things that we don't know. Things that we cannot know. Things that you have to take in rather than consume. From the outside, we can interpret it however we like. But, from the moment we enter the frame. We cannot refuse an interpretation. Because the frame is where we live. To talk about those things, we need to find words that cannot be consumed, words that are tied to the choices we make in our way of life … So that we don't forget the question of whether we can live after talking and after listening … But by not making them, how can we preserve the testimonies, histories, and symbolisms born out of memory? These are the many “Tales of Bē/the Boat.” The Korean word “bē” simultaneously means a person's stomach and the Japanese word “boat” … In fact, my body, which refuses all things that can be named, gives itself up to that “bē,” to that boat. Through these stories, I hope that my life can overlap with yours … Nation-state • Ethnos/Race • Man • Woman. The Japanese column, headed つぶやきの政治思想 by 李静和, gives the same text in Japanese. |
| PDF 178 (printed 163) | Black text on white background in two columns. One column in Japanese script, one in English. On second page same design, one column in English the other in Arabic. Final column beneath these in English. | Two texts: Mahmoud Darwish's poem in English and Arabic columns, and Don Mee Choi's prose piece in English below. Long description of the English: The Passport. Mahmoud Darwish. They don't recognize me in the shadows That suck my color in this passport. To them my wound is a showroom For a tourist who passionately collects pictures. They don't recognize me. Don't leave The palm of my hand without a sun Because the trees Know me … The spinning mills of rain know me. Don't leave me mummified like the moon! The birds follow The palm of my hand to the distance airport And all the wheat fields, All the prisons, All the pale sepulchers, All the barbed boundaries, All the waving handkerchiefs, All the dark eyes All the eyes Are with me, but the masters, Drop them from this passport! Mirror Words. Don Mee Choi. Mirror words come out of my thoughts about translation. Translation is a mode=Translation is an anti-neocolonial mode. I obsess about “order words that are given in our society.” In 1945, it took less than thirty minutes for order words to be carried out, to divide the country I was born in, along the 38th parallel north. Order words compel division, war, and obedience around the world. But other words are possible. Translation is an anti-neocolonial mode can create other words. I call mine mirror words. Mirror words are meant to compel disobedience, resistance. Mirror words defy neocolonial borders, blockades. Mirror words flutter along borders and are often in flight across oceans, even galaxies. Mirror words are homesick. Mirror words are halo. Mirror words are orphaned words. Now look at your words in a mirror. Translate, translate! Did you? Do it again, do it! |
| PDF 241 (printed 226) | Black text on white background split into columns on left and right side of page. Divided by dotted black line running down the middle of the page. | A poem laid out in two columns divided by a dotted line, with vertical dots marking gaps. Long description: Left: “No language is old—or young—beyond English. So what of a common tongue beyond English? I know some words for war, all of them sharp, but the sharpest one is jung—beyond English!” Right: “Heartbroken, I tottered out ‘into the windless snow,’ Snowflakes on my lips, silence stung beyond English.” Signed “Beyond English”, Agha Shahid Ali (1949–2001). |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map titled The Kashmir region from a Chinese perspective. Aksai Chin and the Shaksgam Valley are shaded as part of China; the Line of Control separates Pakistan-administered from Indian-administered Kashmir; the Siachen Glacier is marked. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map titled The Kashmir region from a Pakistani perspective. Gilgit-Baltistan and Azad Jammu and Kashmir are shaded as part of Pakistan; the area beyond the Line of Control is hatched and labeled Indian illegally occupied Jammu and Kashmir, with its eastern frontier undefined. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map titled The Kashmir region from an Indian perspective. The whole region, including the union territories of Jammu and Kashmir and of Ladakh with Aksai Chin, is shaded as part of the Indian Union; a Line of Actual Control, the Siachen Glacier and Daulat Beg Oldie are marked. |
| PDF 318 (printed 303) | Map of the world showing Afro-Asian connections, with multiple lines indicating individuals who traveled to attend conferences.  | World map, turned sideways on the page, of Afro-Asian connections. Many red, green and yellow lines link places around the world to the conferences people traveled to attend: the Asian-African Conference, Asian Socialist Conference, Asian Women's Conference, Afro-Asian Writers' Conference, Afro-Asian People's Solidarity Organisation Conference, Second Afro-Asian People's Solidarity Organisation Conference and All-Africa People's Conference. |
| PDF 334 (printed 319) | A brick building at night illuminated by neon lights. Beside the entrace a neon sign reads "Pizza Hut." | Night view of a traditional Chinese gateway with a tiled roof, red lanterns and a lit wooden signboard, beside a glowing white neon Pizza Hut sign. |
| PDF 336 (printed 321) | A busy intesection with numerous cars and pedestrians crossing at a crosswalk in the foreground, a city scape in the background. | Busy intersection in Flushing, Queens, with crowds on the crosswalks, cars turning, and storefronts with signs in English and Chinese behind. |
| PDF 336 (printed 321) | Beige brick building with three signs, one on top of the other, reading "Goon's 1 Stop", "Grocery and Sunderies", "Thank You Come Again." | Tan brick storefront under a blue sky with signs reading “Goon's 1 Stop”, “Grocery and Sundries”, “Thank You Come Again” and “Goon's Package Store”. |

### 2. Figures That Kept Their Existing Alt Text (1)

Not changed by the AI. Check they are adequate.

| Page | Alt text |
|---|---|
| PDF 297 (printed 282) | A blue orb with yellow flecks and an orange orb rest against a grey background, bordered in yellow. |

### 3. Headings

**Check the spaces in 1 joined heading.** Some words touch in the PDF, so a screen reader may read two words as one. Listen to each heading marked CHECK below, and add the missing space in the PDF's tags where it is required.

Labels and subtitles read as part of their chapter's title. The heading is shown exactly as its text stands in the PDF:

| Page | Lines joined | Heading in the PDF | Spaces between words |
|---|---|---|---|
| PDF 4 (printed iii) | Tactics & Theories | Global AsiasTactics & Theories | **CHECK**: no space between "Asias" and "Tactics" |

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 22 (printed 7) | Ecology |
| PDF 79 (printed 64) | Transiting De-carceral Geographies |
| PDF 96 (printed 81) | Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific Alexander Murphy |
| PDF 147 (printed 132) | Indigenous, Everyone? Jenny Chio |
| PDF 183 (printed 168) | Offshoring Disciplinarity: Asia–Latin America as Method Junyoung Verónica Kim |
| PDF 189 (printed 174) | Disorientations: Un/Knowing from an Area Studied Naveen Minai |
| PDF 233 (printed 218) | Module 6: Asia–Latin America as Method Junyoung Verónica Kim |
| PDF 252 (printed 237) | Malaysian Literature in English, Global Anglophone Literature? Imagining (a) Race out of English Fiona Lee |
| PDF 298 (printed 283) | CONVERGENCE 5 A/Geography Unsettling the Geographical Imagination of Global Asias |

Spoken text not applied (see "Decisions Not Applied"): PDF 27 (printed 12), "Interleaf—Vortex: Global Asias, Where to Begin"; PDF 28 (printed 13), "Editors’ Introduction Acts of Suspension"; PDF 67 (printed 52), "Interleaf—Oceanic Transits"; PDF 119 (printed 104), "Interleaf–“Naturales tagalos”"; PDF 177 (printed 162), "Interleaf—Reorientations"; PDF 241 (printed 226), "Interleaf—“Beyond English”"; PDF 297 (printed 282), "Interleaf—New Roots/New Routes"

### 4. Elements Retyped by the AI (10)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 37 (printed 22) | Concept 1: Relational Nonalignment | H3 | H4 |
| PDF 39 (printed 24) | Concept 2: Structural Dissonance | H3 | H4 |
| PDF 40 (printed 25) | Concept 3: Imaginable Ageography | H3 | H4 |
| PDF 103 (printed 88) | Conclusion | H5 | H4 |
| PDF 117 (printed 102) | Notes to Convergence 1 | H5 | H3 |
| PDF 153 (printed 138) | Conclusion | H5 | H4 |
| PDF 175 (printed 160) | Notes to Convergence 2 | H5 | H3 |
| PDF 240 (printed 225) | Conclusion Junyoung Verónica Kim, Naveen Minai, and Youngoh Jung | H5 | H4 |
| PDF 295 (printed 280) | Notes to Convergence 4 | H5 | H3 |
| PDF 360 (printed 345) | Notes to Convergence 5 | H5 | H3 |

### 5. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 1 (printed Cover) moved to read with its page (it read after PDF 386 (printed 371); now first)

### 6. Spoken Text (ActualText) Checked Against the Print (9 accepted with differences, 7 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 22 (printed 7): the text in the PDF reads "Ecol ogy" → spoken "Ecology". Applied to “Ecol ogy” only.
- Accepted, PDF 79 (printed 64): the text in the PDF reads "Transiting De- carceral Geographies" → spoken "Transiting De-carceral Geographies". Applied to “De- carceral” only.
- Accepted, PDF 96 (printed 81): the text in the PDF reads "Tokyo by Way of Tulare County: Jazz P erformance in the Transwar Pacific Alexander Murphy" → spoken "Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific Alexander Murphy". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 147 (printed 132): the text in the PDF reads "Indigenous, Every one? Jenny Chio" → spoken "Indigenous, Everyone? Jenny Chio". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 183 (printed 168): the text in the PDF reads "Offshoring Disciplinarity: Asia– Latin Amer i ca as Method Junyoung Verónica Kim" → spoken "Offshoring Disciplinarity: Asia–Latin America as Method Junyoung Verónica Kim". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 189 (printed 174): the text in the PDF reads "Disorientations: Un/ Knowing from an Area Studied Naveen Minai" → spoken "Disorientations: Un/Knowing from an Area Studied Naveen Minai". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 233 (printed 218): the text in the PDF reads "Module 6: Asia– Latin Amer i ca as Method Junyoung Verónica Kim" → spoken "Module 6: Asia–Latin America as Method Junyoung Verónica Kim". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 252 (printed 237): the text in the PDF reads "Malaysian Lit er a ture in English, Global Anglophone Lit er a ture? Imagining (a) Race out of…" → spoken "Malaysian Literature in English, Global Anglophone Literature? Imagining (a) Race out of English Fiona Lee". Applied to the whole heading: the words sit inside a link.
- Accepted, PDF 298 (printed 283): the text in the PDF reads "CONVERGENCE 5 A/Geography Unsettling the Geo graph i cal Imagination of Global Asias" → spoken "CONVERGENCE 5 A/Geography Unsettling the Geographical Imagination of Global Asias". Applied to the whole heading: the words sit inside a link.
- **Rejected**, PDF 27 (printed 12): the text in the PDF reads "Interleaf—­Vortex: Global Asias, Where to Begin" → spoken "Interleaf—Vortex: Global Asias, Where to Begin"
- **Rejected**, PDF 28 (printed 13): the text in the PDF reads "Editors’­Introduction Acts of Suspension" → spoken "Editors’ Introduction Acts of Suspension"
- **Rejected**, PDF 67 (printed 52): the text in the PDF reads "Interleaf—O­ceanic­Transits" → spoken "Interleaf—Oceanic Transits"
- **Rejected**, PDF 119 (printed 104): the text in the PDF reads "Interleaf–­“Naturales­tagalos”" → spoken "Interleaf–“Naturales tagalos”"
- **Rejected**, PDF 177 (printed 162): the text in the PDF reads "Interleaf—­Reorientations" → spoken "Interleaf—Reorientations"
- **Rejected**, PDF 241 (printed 226): the text in the PDF reads "Interleaf—­“Beyond­­English”" → spoken "Interleaf—“Beyond English”"
- **Rejected**, PDF 297 (printed 282): the text in the PDF reads "Interleaf—New ­ ­Roots/New­Routes" → spoken "Interleaf—New Roots/New Routes"

### 7. Links Whose Description Was Only a URL (132)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed. Where that sentence only points to the address, gives a date or has no other words, the description is the rest of the same entry in the list or note.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | https://lccn.loc.gov/2024017605 | LC record available at |
| PDF 5 (printed iv) | https://lccn.loc.gov/2024017606 | LC ebook record available at |
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0/ | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 64 (printed 49) | https://doi.org/10.1093/acrefore/9780190201098.013.782 | “(The) Transpacific Turns.” Oxford Research Encyclopedias, January 30, 2020. |
| PDF 64 (printed 49) | https://doi.org/10.1017/S0021911821001595 | “Global Asias: Method, Architecture, Praxis.” Journal of Asian Studies 80, no. 4 (November): 997–1009. |
| PDF 105 (printed 90) | https://newmaterialism.eu/almanac/v/vibration.html | “Vibration.” New Materialism, March 30, 2018. |
| PDF 107 (printed 92) | http://decolonizationconversation.blogspot.com/ | The Decolonization Conversation. |
| PDF 107 (printed 92) | https://www.theguardian.com/music/2022/jan/12/how-japan-created-its-own-jazz | Nguyen, Dean Van. 2022. “‘Society Was Volatile. That Spirit Was in Our Music’: How Japan Created Its Own Jazz.” Guardian, January 12, 2022. |
| PDF 107 (printed 92) | https://www.washingtonpost.com/outlook/2021/01/14/south-vietnam-flag-capitol-riot/ | Nguyen, Viet Thanh. 2021. “There’s a Reason the South Vietnamese Flag Flew during the Capitol Riot.” Washington Post, January 14, 2021. |
| PDF 108 (printed 93) | http://www.lambdaliterary.org/interviews/08/26/monique-truong/ | Lamba Literary, August 26, 2010. |
| PDF 117 (printed 102) | https://www.congress.gov/bill/117th-congress/house-bill/3525/text | H.R. 3525, 117th Cong. |
| PDF 117 (printed 102) | https://www.knowledge.ca/program/british-columbia-untold-history?gclid=Cj0KCQjw1OmoBhDXARIsAAAYGSFWyTG-f6hFAJwRlxSTsfDD0X7ah5LG9i2GS_6D1OKuFK3TtTd0Aq0aAjrrEALw_wcB | Documentary. |
| PDF 117 (printed 102) | https://asianamericanedu.org/about.html | The Asian American Education Studies Project. |
| PDF 153 (printed 138) | https://doi.org/10.1215/9781478022268 | Durham, NC: Duke University Press. |
| PDF 154 (printed 139) | https://www.chicagomanualofstyle.org/qanda/data/faq/topics/Capitalization/faq0106.html | Chicago Manual of Style online. |
| PDF 154 (printed 139) | https://www2.gov.bc.ca/gov/content/governments/services-for-government/service-experience-digital-delivery/web-content-development-guides/web-style-guide/writing-guide-for-indigenous-content/capitalization-and-formatting-of-indigenous-terms?keyword=capitalization-and-formatting-of-indigenous-terms | “Capitalization and Formatting of Indigenous Terms.” 2023. Government of British Columbia website. |
| PDF 154 (printed 139) | https://doi.org/10.2307/3773847 | “Politicizing Tradition: The Identity of Indigenous Inhabitants in Hong Kong.” Ethnology 37, no. 1:39–54. |
| PDF 154 (printed 139) | https://www.taipeitimes.com/News/taiwan/archives/2022/06/19/2003780132 | Taipei Times, June 19, 2022. |
| PDF 155 (printed 140) | https://www.nine.com.tw/index.aspx | Formosan Aboriginal Cultural Village. 2022. |
| PDF 155 (printed 140) | https://doi.org/10.1111/j.1548-1360.2010.01060.x | “The Emergence of Indigeneity: Public Intellectuals and an Indigenous Space in Southwest China.” Cultural Anthropology 25, no. 2:301–333. |
| PDF 155 (printed 140) | https://doi.org/10.3390/h5030054 | “China’s Indigenous Peoples? How Global Environmentalism Unintentionally Smuggled the Notion of Indigeneity into China.” Humanities 5, no. 3:1–17. |
| PDF 155 (printed 140) | https://www.eastwestcenter.org/sites/default/files/private/ps061.pdf | “Is China’s Indigenous Innovation Strategy Compatible with Globalization?” Honolulu, HI: East-West Center Policy Studies. |
| PDF 155 (printed 140) | https://lhakardiaries.com/2017/12/27/are-tibetans-indigenous/ | “Are Tibetans Indigenous?” Lhakar Diaries, December 27, 2017. |
| PDF 156 (printed 141) | https://www.theatlantic.com/international/archive/2019/10/hong-kong-protests-edward-leung/601015/ | “Meet the Spiritual Leader of the Hong Kong Protests.” Atlantic, October 30, 2019. |
| PDF 156 (printed 141) | https://doi.org/10.1080/09555803.2021.2018020 | “Nonencounters ‘In the Wake’: Re-inscribing a Black Transpacific in Tanin no kao and La Muerte de Artemio Cruz.” Japan Forum, 1–22, online. |
| PDF 156 (printed 141) | https://doi.org/10.1086/597667 | “Indigeneity: Global and Local.” Current Anthropology 50, no. 3:303–333. |
| PDF 156 (printed 141) | https://english.president.gov.tw/NEWS/4950 | “President Tsai Apologizes to Indigenous Peoples on Behalf of Government.” Office of the President, Republic of China (Taiwan), August 1, 2016. |
| PDF 157 (printed 142) | https://doi.org/10.1007/978-3-030-58685-0_6 | Cham: Springer International Publishing. |
| PDF 157 (printed 142) | https://doi.org/10.1007/s10745-020-00207-8 | “Naturalized Violence: Affective Politics of China’s ‘Ecological Civilization’ in Xinjiang.” Human Ecology 49, no. 1:1–10. |
| PDF 157 (printed 142) | https://www.niemanlab.org/2020/06/ap-style-is-now-to-capitalize-black-and-indigenous/ | Scire, Sarah. 2020. “AP Style Is Now to Capitalize Black (and Indigenous).” Neiman Lab, June 22, 2020. |
| PDF 158 (printed 143) | https://www.un.org/development/desa/Indigenouspeoples/wp-content/uploads/sites/19/2018/11/UNDRIP_E_web.pdf | “61/295 United Nations Declaration on the Rights of Indigenous Peoples.” Accessed September 13, 2023. |
| PDF 158 (printed 143) | https://www.un.org/en/fight-racism/vulnerable-groups/indigenous-peoples | “Indigenous Peoples: Respect NOT Dehumanization.” |
| PDF 158 (printed 143) | https://www.un.org/esa/socdev/unpfii/documents/5session_factsheet1.pdf | “Who Are Indigenous Peoples?” |
| PDF 163 (printed 148) | https://parlinfo.aph.gov.au/parlInfo/download/library/prspub/EBG86/upload_binary/ebg865.pdf;fileType=application/pdf | Gardiner-Garden, John. 2003. “Defining Aboriginality in Australia.” Current Issues Brief No. 10 2002–03. Information and Research Services: Department of the Parliamentary Library. Canberra, Australia. |
| PDF 166 (printed 151) | https://ngaitahu.iwi.nz/ngai-tahu/the-settlement/settlement-offer/the-crowns-apology/ | “The Crown’s Apology [to the Ngāi Tahu].” November 29, 1998. Te Rūnanga o Ngai Tāhu. |
| PDF 166 (printed 151) | https://www.indigenous.gov.au/reconciliation/apology-australias-indigenous-peoples | “Apology to Australia’s Indigenous Peoples.” February 13, 2008. |
| PDF 166 (printed 151) | https://nzhistory.govt.nz/politics/treaty/read-the-treaty/english-text | Treaty of Waitangi/Te Tiriti o Waitangi. February 6, 1840. “Read the Treaty.” Ministry for Culture and Heritage. |
| PDF 167 (printed 152) | https://www.un.org/development/desa/Indigenouspeoples/wp-content/uploads/sites/19/2018/11/UNDRIP_E_web.pdf | “61/295 United Nations Declaration on the Rights of Indigenous Peoples.” Accessed September 13, 2023. |
| PDF 168 (printed 153) | https://vimeo.com/308809004 | Video, 58:58. |
| PDF 170 (printed 155) | http://alisitelengut.com/ | Telegut, Alisi. 2023. Alisi Telegut personal website. |
| PDF 171 (printed 156) | https://www.youtube.com/watch?v=ZfpTHOhExGI | Lhaze/Lance, dir. 2010. Yak Dung. Digital video, color, 49:09. |
| PDF 172 (printed 157) | https://www.youtube.com/watch?v=QtT-hJBZlUY | Spoken word, 6:36. |
| PDF 174 (printed 159) | https://www.youtube.com/watch?v=oa6fQtbEzcU | Mijit, Mukaddas, dir. 2022. A Poem about Exile. Digital video, color, 5:38. |
| PDF 209 (printed 194) | https://aeon.co/essays/is-global-history-still-possible-or-has-it-had-its-moment | “What Is Global History Now?” Aeon, March 2, 2017. |
| PDF 209 (printed 194) | https://doi.org/10.1215/01642472-2820496 | “It’s Not about Anything.” Social Text 32, no. 4 (121): 125– 134. |
| PDF 210 (printed 195) | https://doi.org/10.1215/-12-2-1 | “Venus in Two Acts.” Small Axe 12, no. 2:1–14. |
| PDF 210 (printed 195) | https://www.koreaexpose.com/halmeoni/ | Korea Exposé. |
| PDF 210 (printed 195) | https://muse.jhu.edu/pub/23/article/807189 | “Asia–Latin America as Method: The Global South Project and the Dislocation of the West.” Verge: Studies in Global Asias 3, no. 2 (Fall): 97–117. |
| PDF 211 (printed 196) | https://doi.org/10.1353/jaas.2022.0007 | “Cha Hak Kyung or Teresa Cha? The Linguistic Capital of Asian American Studies and the Transpacific Reception of Dictée.” Journal of Asian American Studies 25, no. 1 (February): 31–61. |
| PDF 211 (printed 196) | https://www.muse.jhu.edu/article/613186 | “On Being Area-Studied: A Litany of Complaint.” GLQ 22, no. 2 (April): 183–189. |
| PDF 211 (printed 196) | https://doi.org/10.1215/01636545-2703742 | Special issue, Radical History Review 120 (Fall): 94–107. |
| PDF 211 (printed 196) | https://doi.org/10.1017/S0021911821001583 | “Afterword: Transnational Asian Studies—toward More Inclusive Theory and Practice.” Journal of Asian Studies 80, no. 4 (November): 1033–1044. |
| PDF 212 (printed 197) | https://www.jstor.org/stable/10.5749/vergstudglobasia.5.2.0015 | “Forgettable Wars, Forgetful Diasporas.” Verge: Studies in Global Asias 5, no. 2 (Fall): 1–33. |
| PDF 217 (printed 202) | https://www.ottomanhistorypodcast.com/2019/11/jewish-life-after-empire.html | Podcast, Soundcloud audio, 39:01. |
| PDF 217 (printed 202) | https://www.ottomanhistorypodcast.com/2018/03/argentine-mahjar.html | Podcast, Soundcloud audio, 30:27. |
| PDF 218 (printed 203) | https://www.ottomanhistorypodcast.com/2019/03/survivor-objects.html | Podcast, Soundcloud audio, 48:44. |
| PDF 218 (printed 203) | https://positionspolitics.org/indigeneity-diaspora-and-the-violent-business-of-atavism/ | “Indigeneity, Diaspora, and the Violent Business of Atavism.” Episteme 8 (May). |
| PDF 219 (printed 204) | http://www.scielo.org.za/scielo.php?script=sci_arttext&pid=S0259-01902020000100006 | “The Brown Photo-Album: An Archive of Feminist Futurity.” Kronos: Southern African Histories 46, no. 1 (November): 95–128. |
| PDF 219 (printed 204) | https://doi.org/10.1215/07990537-6985666 | “Albums of Inclusion: The Photographic Poetics of Caribbean Chinese Visual Kinship.” Small Axe 22, no. 2 (56): 35–56. |
| PDF 219 (printed 204) | https://doi.org/10.1080/0740770X.2020.1791384 | “Chop Suey Surplus: Chinese Food, Sex, and the Political Economy of Afro-Asia.” Women & Performance 30, no. 1:20–47. |
| PDF 219 (printed 204) | https://doi.org/10.1215/01636545-2703742 | Special issue, Radical History Review 120 (Fall): 94–107. |
| PDF 220 (printed 205) | https://doi.org/10.1080/23277408.2018.1462934 | “Migritude’s Decolonial Lessons.” Eastern African Literary and Cultural Studies 4, nos. 3–4:221–243. |
| PDF 220 (printed 205) | https://www.barrelhousemag.com/onlinelit/palvashay-sethi-barri-ammi | “Barri Ammi.” Barrelhouse, June 10, 2019. |
| PDF 221 (printed 206) | https://doi.org/10.2979/meridians.13.1.129 | “Glorientalization: Specters of Asia and Feminized Cyborg Workers in the US–Mexico Borderlands.” Meridians: Feminism, Race, Transnationalism 13, no. 1:129–156. |
| PDF 222 (printed 207) | https://doi.org/10.1215/02705346-2008-013 | Chun, Wendy Hui Kyong. 2009.“Race and/as Technology; or, How to Do Things to Race.” Camera Obscura 24, no. 1 (70): 7–35. |
| PDF 222 (printed 207) | https://doi.org/10.1080/00447471.2019.1617625 | “‘Guano in Their Destiny’: Race, Geology, and a Philosophy of Indenture.” Amerasia Journal 45, no. 1:27–49. |
| PDF 225 (printed 210) | http://www.jstor.org/stable/43302998 | “Introduction: Curiosities of Middle East Studies in Queer Times.” International Journal of Middle East Studies 45, no. 2 (May): 331–335. |
| PDF 226 (printed 211) | http://www.jstor.org/stable/43303003 | “Queering Citizenship, Queering Middle East Studies.” International Journal of Middle East Studies 45, no. 2 (May): 350–352. |
| PDF 226 (printed 211) | https://doi.org/10.36583/kohl/5-1-5 | “Yaariyan, Baithak, Gupshup: Queer Feminist Formations and the Global South.” Kohl 5, no. 1 (Spring): 31–44. |
| PDF 231 (printed 216) | https://www.nytimes.com/2018/12/26/podcasts/the-daily/korean-war-north-south-family-reunion.html | Podcast, 22:50. |
| PDF 231 (printed 216) | https://vimeo.com/31083172?embedded=true&source=video_title&owner=820511 | “Christina Sun Kim.” A Selby Film, 10 min. |
| PDF 231 (printed 216) | https://doi.org/10.1080/00940798.2022.2026197 | “From ‘Best’ to Situational and Relational: Notes towards a Decolonizing Praxis.” Oral History Review 49, no. 1:1–26. |
| PDF 231 (printed 216) | https://www.nbcnews.com/news/us-news/native-american-language-preservation-rcna31396 | Then He Tried to Sell It Back to Them.” NBCNews, June 3, 2022. |
| PDF 231 (printed 216) | https://radicalsoundslatinamerica.com/2020/11/24/decolonial-listening-sonorous-bodies-and-the-urban-unconscious-in-mexico-city/ | “Decolonial Listening: Sonorous Bodies and the Urban Unconscious in Mexico City.” Border-Listening/Escucha-Liminal 1:155–169. |
| PDF 231 (printed 216) | https://sfonline.barnard.edu/ps/printacv.htm | “AIDS Activism and the Oral History Archive.” Scholar and Feminist Online 2, no. 1 (Summer). |
| PDF 232 (printed 217) | https://www.radicalhistoryreview.org/abusablepast/teaching-race-and-oral-history-in-san-diego-during-covid-19-rethinking-community-storytelling-and-labor/ | “Teaching ‘Race and Oral History in San Diego’ during COVID-19: Rethinking Community, Storytelling, and Labor.” Abusable Past, September 30, 2020. |
| PDF 232 (printed 217) | https://cuny.manifoldapp.org/read/untitled-1102e586-8f09-4b60-835f-78634ad473dd/section/1d79368a-1467-42b4-810c-6d8457f31b45 | New York: Center for Humanities at the Graduate Center of City University of New York. |
| PDF 232 (printed 217) | https://doi.org/10.1215/-12-2-1 | “Venus in Two Acts.” Small Axe 12, no. 2:1–14. |
| PDF 232 (printed 217) | https://doi.org/10.1017/S0021911821001583 | “Afterword: Transnational Asian Studies—Toward More Inclusive Theory and Practice.” Journal of Asian Studies 80, no. 4 (November): 1033–1044. |
| PDF 232 (printed 217) | https://doi.org/10.1093/ohr/ohz004 | “Good Intentions: Grappling with Legacies of Conflict and Distrust Surrounding a Native American Oral History Project One Generation Later.” Oral History Review 46, no. 1:104–133. |
| PDF 233 (printed 218) | https://doi.org/10.17763/haer.79.3.n0016675661t3n15 | “Suspending Damage: Letter to Communities.” Harvard Educational Review 79, no. 3:409–428. |
| PDF 233 (printed 218) | https://jps.library.utoronto.ca/index.php/des/article/view/18630 | “Decolonization Is Not a Metaphor.” Decolonization: Indigeneity, Education & Society 1, no. 1:1–40. |
| PDF 233 (printed 218) | https://doi.org/10.1093/ohr/ohy099 | “Unexpected Trauma in Oral Interviewing.” Oral History Review 46, no. 1:134–141. |
| PDF 233 (printed 218) | https://www.jstor.org/stable/10.5749/vergstudglobasia.5.2.0015 | “Forgettable Wars, Forgetful Diasporas.” Verge: Studies in Global Asias 5, no. 2 (Fall): 1–33. |
| PDF 234 (printed 219) | https://www.michaelvincekim.com/aenikkaeng | Photo series. |
| PDF 235 (printed 220) | https://asapjournal.com/tag/unstable-identities-in-search-of-home/ | “Unstable Identities in Search of Home.” Cluster, ASAP Journal (June 28, 2021). |
| PDF 235 (printed 220) | https://www.jstor.org/stable/41478251 | “Chinatowns and Borderlands: Inter-Asian Encounters in the Diaspora.” Modern Asian Studies 46, no. 2 (March): 425–451. |
| PDF 235 (printed 220) | https://doi.org/10.1353/jaas.2022.0007 | “Cha Hak Kyung or Teresa Cha? The Linguistic Capital of Asian American Studies and the Transpacific Reception of Dictée.” Journal of Asian American Studies 25, no. 1 (February): 31–61. |
| PDF 236 (printed 221) | https://doi.org/10.1353/jaas.2020.0034 | “Racial Transmittances: Hemispheric Viralities of Anti-Asian Racism and Resistance in Mexico.” Journal of Asian American Studies 23, no. 3 (October): 441–457. |
| PDF 271 (printed 256) | https://post45.org/2019/02/introduction-forms-of-the-global-anglophone/ | Special issue, Post45 (February 22). |
| PDF 271 (printed 256) | https://www.westsidestory.com/somewhere | “Somewhere.” West Side Story. |
| PDF 275 (printed 260) | https://criticalasianstudies.org/commentary/2021/11/20/commentary-tharaphi-than-why-does-area-studies-need-decolonization | “Why Does Area Studies Need Decolonization?” Critical Asian Studies Commentary, November 20, 2021. |
| PDF 294 (printed 279) | https://docs.google.com/document/d/1LAsfnDb3p6aB2_0BSxoEHT-I4hE4LUy5NGOrrVOPhZI/edit | Announcement of “Hybrid Hallucinations: A Virtual Workshop on the Theory and Practice of Japanese Literary Translation for Heritage Speakers and People of Color.” Accessed September 8, 2022. |
| PDF 296 (printed 281) | https://tinyurl.com/4s3ec3a9 | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 339 (printed 324) | https://politicalandlegalanthro.org/2020/07/30/which-kashmir-pakistan-wala-ya-india-konsa-kashmir-pakistans-or-indias/ | Association for Political and Legal Anthropology, July 30, 2020. |
| PDF 340 (printed 325) | https://theculturetrip.com/asia/china/articles/han-bing-s-walking-the-cabbage-photographic-series/ | “Cabbage Man: Han Bing’s ‘Walking the Cabbage’ Art Project.” Culture Trip, August 13, 2021. |
| PDF 341 (printed 326) | https://nasher.duke.edu/exhibitions/defining-lines-cartography-age-empire/ | Defining Lines: Cartography in the Age of Empire. n.d. Nasher Museum of Art at Duke University. |
| PDF 342 (printed 327) | https://www.huffpost.com/entry/pro-palestine-ads-on-metronorth-platform-henry-clifford-anti-defamation-league_n_1671557 | “Pro-Palestine Ads on MetroNorth Platforms Cause Controversy in New York City.” |
| PDF 342 (printed 327) | https://raiot.in/azadi-when-it-travels-memoirs-of-a-slogan/ | “Azadi—Memoirs of a Slogan.” RAIOT: Challenging the Consensus. |
| PDF 342 (printed 327) | http://www.kashmirlit.org/reclaiming-kasheer-through-zalgur/ | “Reclaiming Kasheer through Zalgur.” Kashmir Lit: An Online Journal of Kashmiri and Diasporic Writing (Summer). |
| PDF 343 (printed 328) | https://www.thenews.com.pk/latest/695952-pakistan-rolls-out-new-map-includes-indian-occupied-kashmir | “Pakistan Unveils New Political Map Including Indian- Occupied Kashmir.” News International, August 4, 2020. |
| PDF 343 (printed 328) | https://www.vice.com/en/article/7bd5wy/we-spoke-to-the-kashmiri-artist-who-walks-vegetables | “The Performance Artist Protesting a Decades-Long War by Walking a Cabbage.” Vice, April 13, 2016. |
| PDF 343 (printed 328) | https://www.npr.org/2010/06/01/127348258/artist-tattoos-indelible-iraq-memorial-into-his-skin | “Artist Tattoos Indelible Iraq Memorial into His Skin.” NPR, June 1, 2010. |
| PDF 343 (printed 328) | https://vimeo.com/148158228 | Video clip, 1:27. |
| PDF 343 (printed 328) | https://oxfordre.com/anthropology/view/10.1093/acrefore/9780190854584.001.0001/acrefore-9780190854584-e-145 | Saraf, Aditi. 2020. “Frontiers.” In Oxford Research Encyclopedia of Anthropology. |
| PDF 344 (printed 329) | https://www.aljazeera.com/gallery/2014/8/31/in-pictures-kashmirs-parkour-generation | “In Pictures: Kashmir’s Parkour Generation.” Al-Jazeera, August 31, 2014 |
| PDF 344 (printed 329) | https://www.theguardian.com/world/2014/apr/02/google-maps-gets-africa-wrong | “Why Google Maps Gets Africa Wrong.” Guardian, April 2, 2014. |
| PDF 347 (printed 332) | https://www.youtube.com/watch?v=PFRCRi2xpzo | Video clip, 3:04. |
| PDF 347 (printed 332) | https://www.trtworld.com/magazine/dropping-bars-slaying-stereotypes-the-rise-of-kashmiri-female-rappers-55904 | “Dropping Bars, Slaying Stereotypes: The Rise of Kashmiri Female Rappers.” TRT World, March 29, 2022. |
| PDF 347 (printed 332) | https://www.trtworld.com/magazine/political-hip-hop-awakens-in-kashmir-45750 | “Political Hip-Hop Awakens Kashmir.” TRT World, April 9, 2021. |
| PDF 348 (printed 333) | https://www.voanews.com/a/episode_reviving-conscious-hip-hop-indian-administered-kashmir-4754651/6117763.html | Video clip, 3:14. |
| PDF 348 (printed 333) | https://www.csmonitor.com/World/Asia-South-Central/2022/0428/Underground-but-undeterred-Why-Kashmir-s-rappers-sing-in-secret | “Underground, but Undeterred: Why Kashmiri Rappers Sing in Secret.” Christian Science Monitor, April 28, 2022. |
| PDF 348 (printed 333) | https://thekashmirwalla.com/koshur-hip-hop-inside-an-underground-cypher-in-kashmir/ | “Koshur Hip-Hop: Inside an ‘Underground’ Cypher in Kashmir.” Kashmirwala, November 1, 2021. |
| PDF 348 (printed 333) | https://www.asmancollective.org/rise-performance-photos | Asman Collective (Archive). |
| PDF 348 (printed 333) | https://camp-album.com/about/ | Camp Album Project. |
| PDF 348 (printed 333) | https://supchina.com/2020/05/05/preserving-uyghur-art-and-culture-amid-cultural-genocide/ | “Preserving Uyghur Art and Culture amid Cultural Genocide.” SupChina, May 5, 2020. |
| PDF 348 (printed 333) | https://xinjiang.sppga.ubc.ca/teaching/visual-materials/peasant-paintings/ | “Peasant Paintings.” |
| PDF 348 (printed 333) | https://xinjiang.sppga.ubc.ca/teaching/visual-materials/visual-storytelling/ | “Visual Storytelling.” |
| PDF 349 (printed 334) | https://theconversation.com/how-to-be-an-ally-with-kashmir-war-stories-from-the-kitchen-121801 | “How to Be an Ally with Kashmir: War Stories from the Kitchen.” The Conversation, August 18, 2019. |
| PDF 349 (printed 334) | https://www.himalmag.com/ways-of-eating-mini-series-food-in-southasia-2022/ | “Ways of Eating: A Mini-Series on Food in Southasia.” Himal Southasian, February 21, 2022. |
| PDF 349 (printed 334) | https://interactive.aljazeera.com/aje/2018/commuting-through-israeli-checkpoints/index.html | “Checkpoints: A Photo Essay by Activestills.” Al- Jazeera. |
| PDF 349 (printed 334) | https://www.btselem.org/freedom_of_movement/checkpoints_and_forbidden_roads | “List of Military Checkpoints in the West Bank and Gaza Strip.” |
| PDF 350 (printed 335) | https://apdpkashmir.com/ | Association of Parents of Disappeared Persons (APDP). |
| PDF 350 (printed 335) | https://apdpkashmir.com/the-dear-disappeared-2018-iffat-fatima/ | Documentary, 47:14. |
| PDF 360 (printed 345) | https://vimeo.com/148158228 | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 360 (printed 345) | https://fristartmuseum.org/exhibition/ancestral-modern-australian-aboriginal-art-from-the-kaplan-levi-collection/ | See the exhibition’s web page: Ancestral Modern: Australian Aboriginal Art from the Kaplan & Levi Collection, Frist Art Museum. 2017 |
| PDF 360 (printed 345) | https://www.youtube.com/watch?v=xA4B4TRA_fA | YouTube video, 1:45 |
| PDF 360 (printed 345) | https://www.facebook.com/kfreerun?ref=br_rs | See Kashmir Freerunning and Parkour Family—KFPF Facebook page, Kashmir Freerunning and Parkour Family—KFPF, “Sunday Parkour,” October 25, 2020, Facebook, Peerzada Adil Iqbal Shah, “Parkour and Numaish. |
| PDF 361 (printed 346) | https://www.facebook.com/watch/?v=4582053378533702 | See Kashmir Freerunning and Parkour Family—KFPF Facebook page, Kashmir Freerunning and Parkour Family—KFPF, “Sunday Parkour,” October 25, 2020, Facebook, Peerzada Adil Iqbal Shah, “Parkour and Numaish. |
| PDF 361 (printed 346) | https://www.facebook.com/1247955452/videos/727622354861292 | A New Experiment,” Facebook, September 14, 2021, Peerzada Adil Iqbal Shah, “Major missing.” Facebook, June 7, 2021. |
| PDF 361 (printed 346) | https://www.facebook.com/1247955452/videos/10218318597096803/ | A New Experiment,” Facebook, September 14, 2021, Peerzada Adil Iqbal Shah, “Major missing.” Facebook, June 7, 2021. |
| PDF 361 (printed 346) | https://www.facebook.com/KashmirBicycleMovement/ | See Kashmir Bicycle Movement Facebook page |

### 8. Links That Say Their Printed Text Again (3,842)

These links have printed text, but the file gave them the alt text "link object", which a screen reader would have said instead. It was taken away, so the printed text is read: PDF 24 (printed 9), PDF 31 (printed 16), PDF 33–34 (printed 18–19), PDF 36 (printed 21), PDF 38 (printed 23), PDF 40–41 (printed 25–26), PDF 51 (printed 36), PDF 64 (printed 49), PDF 71 (printed 56), PDF 85 (printed 70), PDF 87 (printed 72), PDF 89 (printed 74), PDF 105 (printed 90), PDF 107–108 (printed 92–93), PDF 114 (printed 99), PDF 117 (printed 102), PDF 124 (printed 109), PDF 129–133 (printed 114–118), PDF 137–138 (printed 122–123), PDF 140 (printed 125), PDF 146 (printed 131), PDF 148 (printed 133), PDF 151 (printed 136), PDF 153–158 (printed 138–143), PDF 161 (printed 146), PDF 163 (printed 148), PDF 166–168 (printed 151–153), PDF 170–172 (printed 155–157), PDF 174 (printed 159), PDF 209–212 (printed 194–197), PDF 217–222 (printed 202–207), PDF 225–226 (printed 210–211), PDF 231–236 (printed 216–221), PDF 249 (printed 234), PDF 254 (printed 239), PDF 256–258 (printed 241–243), PDF 261–263 (printed 246–248), PDF 267 (printed 252), PDF 271 (printed 256), PDF 275 (printed 260), PDF 289 (printed 274), PDF 293–294 (printed 278–279), PDF 296 (printed 281), PDF 299 (printed 284), PDF 309–310 (printed 294–295), PDF 312 (printed 297), PDF 315–317 (printed 300–302), PDF 325 (printed 310), PDF 327–328 (printed 312–313), PDF 334–335 (printed 319–320), PDF 338–345 (printed 323–330), PDF 347–350 (printed 332–335), PDF 360–361 (printed 345–346), PDF 368–386 (printed 353–371).

### 9. Links Given a Name (177)

The file gives each of these links only the alt text "link object", which a screen reader would say. Where printed words stood beside a link, they are now part of it, so they are read once, as the link. Another link is named by its web address, its description or the alt text of the picture in it. The pages look the same.

- PDF 5 (printed iv): "https://lccn.loc.gov/2024017605"; "https://lccn.loc.gov/2024017606"; "https://creativecommons.org/licenses/by-nc-nd/4.0/." (from its description)
- PDF 8 (printed vii): "Acknowledgments xi"; "Waymarks: A Reader’s Guide—Charlotte Eubanks and Tina Chen 1"; "Interleaf—Vortex: Global Asias, Where to Begin"; "Editors’ Introduction: Acts of Suspension—Tina Chen and Charlotte Eubanks 13"; "Interleaf—Oceanic Transits"; "Convergence 1 | TRANSITS 53 Theorizing Transits: Im/Mobility, Im/Materiality, Im/Permanence"; "Research Forum 54"; "Transborder Relational Geographies—Desirée Valadares 58"; "Archipelagos of Transit—Evyn Lê Espiritu Gandhi 66"; "Transient Oceanic Spaces and African Spectral Histories—Neelima Jeychandran 74"; "Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific—Alexander Murphy 81"; "Works Cited 89"; "Pedagogy Forum 94"; "Exercises 95"
- PDF 9 (printed viii): "Syllabus 96"; "Transits as Methodology for Academic Dialogues and Programming 99"; "Works Cited 101"; "Interleaf—“Naturales tagalos”"; "Convergence 2 | INDIGENEITY 105 Articulating Indigeneity in Global Asias: Identity, Epistemology…"; "Research Forum 106"; "“Indigenous”: Reflections on a Term 109"; "Indigeneity and/as Method—Erin Suzuki 113"; "Indigenous Methods for Global Asias—Kyle Shernuk 120"; "Locating Indigeneity in the Graveyard of Empires—Diego Javier Luis 127"; "Indigenous, Everyone?—Jenny Chio 132"; "Works Cited 138"; "Pedagogy Forum 145"; "Guiding Questions for Indigeneity and Global Asias 146"; "Keyword: Colonialism 146"; "Keywords: Nation and Empire 149"; "Keywords: Race and Ethnicity 152"; "Keyword: Methodologies 154"; "Keyword: Environmental Stewardship 156"; "Keyword: Mobilities 157"; "Interleaf—Reorientations"; "Convergence 3 | EPISTEMOLOGY 164 Knowing from the Flesh: Disobedience, Epistemologies, and…"; "Research Forum 165"; "Disorientations: Un/ Knowing from an Area Studied—Naveen Minai 174"; "Offshoring Disciplinarity: Asia–Latin America as Method—Junyoung Verónica Kim, page 168" (from its description)
- PDF 10 (printed ix): "Decomposing Global Asias—Carla Nappi 188"; "Works Cited 194"; "Pedagogy Forum 198"; "Pedagogies of Rebellion—Junyoung Verónica Kim and Naveen Minai 198"; "Module 1: Diaspora as Method—Naveen Minai 201"; "Module 2: Infrastructures as Method—Junyoung Verónica Kim 205"; "Module 3: Queer/ing as Method—Naveen Minai 209"; "Module 4: Intimacies as Method—Junyoung Verónica Kim 212"; "Module 5: Critical Listening as Method—Youngoh Jung 215"; "Module 6: Asia–Latin America as Method—Junyoung Verónica Kim 218"; "Module 7: Translation as Method—Carla Nappi 221"; "Works Cited 225"; "Interleaf—“Beyond English”"; "Convergence 4 | LANGUAGE 227 Out of English"; "Research Forum 228"; "Language as Such in Global Asias Inquiry: Searching for a Space out of English—Jerry Won Lee 231"; "Works Cited 256"; "Pedagogy Forum 261"; "Language Stories—Fiona Lee 261"; "Languaging a Global Asias Syllabus—Jerry Won Lee 266"; "Language for Community Translation Workshops—Andrew Way Leong 271"; "Works Cited 278"; "Listening to Murmurs and Silences in Living, Breathing Archives— Youngoh Jung, page 181" (from its description); "Malaysian Literature in English, Global Anglophone Literature? Imagining (a) Race out of…" (from its description); "The Buried Promise of Community Languages: There’s a Place out of English—Andrew Way Leong, page 246" (from its description)
- PDF 11 (printed x): "Interleaf—New Roots / New Routes"; "Convergence 5 | A/GEOGRAPHY 283 Unsettling the Geographical Imagination of Global Asias"; "Research Forum 284"; "A&Q: Answers and Questions 285"; "Speculative A/Geographies of Kashmir—Omer Aijazi 309"; "A/Geographies of Decolonization—Jini Kim Watson 314"; "Works Cited 324"; "Pedagogy Forum 330"; "Unit 2: City 335"; "Unit 3: Mapping 341"; "Contributors 347"; "Index 353"; "Autobiographical Reflection on Global Asias–A/Geography— Shaolu Yu, page 318" (from its description); "Unit 1: Borderland, page 330" (from its description)
- PDF 12 (printed xi): "Acknowledgments"
- PDF 16 (printed 1): "Waymarks A Reader’s Guide Charlotte Eubanks and Tina Chen" (from its description)
- PDF 27 (printed 12): "Interleaf—Vortex: Global Asias, Where to Begin"
- PDF 28 (printed 13): "Editors’ Introduction Acts of Suspension Tina Chen and Charlotte Eubanks" (from its description)
- PDF 67 (printed 52): "Interleaf—Oceanic Transits"
- PDF 68 (printed 53): "CONVERGENCE 1 Transits Theorizing Transits Im/Mobility, Im/Materiality, Im/Permanence"
- PDF 69 (printed 54): "Research Forum"
- PDF 73 (printed 58): "Transborder Relational Geographies Desirée Valadares"
- PDF 81 (printed 66): "Archipelagos of Transit Evyn Lê Espiritu Gandhi"
- PDF 89 (printed 74): "Transient Oceanic Spaces and African Spectral Histories Neelima Jeychandran"
- PDF 96 (printed 81): "Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific Alexander Murphy" (from its description)
- PDF 104 (printed 89): "Works Cited"
- PDF 109 (printed 94): "Pedagogy Forum"
- PDF 110 (printed 95): "Exercises"
- PDF 111 (printed 96): "Syllabus"
- PDF 114 (printed 99): "Transits as Methodology for Academic Dialogues and Programming"
- PDF 116 (printed 101): "Works Cited"
- PDF 119 (printed 104): "Interleaf–“Naturales tagalos”"
- PDF 120 (printed 105): "CONVERGENCE 2 Indigeneity Articulating Indigeneity in Global Asias: Identity, Epistemology, and…"
- PDF 121 (printed 106): "Research Forum"
- PDF 124 (printed 109): "“Indigenous”: Reflections on a Term"
- PDF 128 (printed 113): "Indigeneity and/as Method Erin Suzuki"
- PDF 135 (printed 120): "Indigenous Methods for Global Asias Kyle Shernuk"
- PDF 142 (printed 127): "Locating Indigeneity in the Graveyard of Empires Diego Javier Luis"
- PDF 147 (printed 132): "Indigenous, Everyone? Jenny Chio" (from its description)
- PDF 153 (printed 138): "Works Cited"
- PDF 160 (printed 145): "Pedagogy Forum"
- PDF 161 (printed 146): "Guiding Questions for Indigeneity and Global Asias"; "Keyword: Colonialism"
- PDF 164 (printed 149): "Keywords: Nation and Empire"
- PDF 166 (printed 151): "“The Crown’s Apology [to the Ngāi Tahu].” November 29, 1998. Te Rūnanga o Ngai Tāhu." (from its description); "“Apology to Australia’s Indigenous Peoples.” February 13, 2008." (from its description); "https://english.president.gov.tw/NEWS/4950" (its web address)
- PDF 167 (printed 152): "Keywords: Race and Ethnicity"
- PDF 169 (printed 154): "Keyword: Methodologies"
- PDF 171 (printed 156): "Keyword: Environmental Stewardship"
- PDF 172 (printed 157): "Keyword: Mobilities"
- PDF 177 (printed 162): "Interleaf—Reorientations"
- PDF 179 (printed 164): "CONVERGENCE 3 Epistemology Knowing from the Flesh: Disobedience, Epistemologies, and Disciplines"
- PDF 180 (printed 165): "Research Forum"
- PDF 183 (printed 168): "Offshoring Disciplinarity: Asia–Latin America as Method Junyoung Verónica Kim" (from its description)
- PDF 189 (printed 174): "Disorientations: Un/Knowing from an Area Studied Naveen Minai" (from its description)
- PDF 196 (printed 181): "Listening to Murmurs and Silences in Living, Breathing Archives Youngoh Jung"
- PDF 203 (printed 188): "Decomposing Global Asias Carla Nappi"
- PDF 209 (printed 194): "Works Cited"
- PDF 213 (printed 198): "Pedagogy Forum"; "Pedagogies of Rebellion Junyoung Verónica Kim and Naveen Minai"
- PDF 216 (printed 201): "Module 1: Diaspora as Method Naveen Minai"
- PDF 220 (printed 205): "Module 2: Infrastructures as Method Junyoung Verónica Kim"
- PDF 224 (printed 209): "Module 3: Queer/ing as Method Naveen Minai"
- PDF 227 (printed 212): "Module 4: Intimacies as Method Junyoung Verónica Kim"
- PDF 230 (printed 215): "Module 5: Critical Listening as Method Youngoh Jung"
- PDF 233 (printed 218): "Module 6: Asia–Latin America as Method Junyoung Verónica Kim" (from its description)
- PDF 236 (printed 221): "Module 7: Translation as Method Carla Nappi"
- PDF 240 (printed 225): "Works Cited"
- PDF 241 (printed 226): "Interleaf—“Beyond English”"
- PDF 242 (printed 227): "CONVERGENCE 4 Language Out of English"
- PDF 243 (printed 228): "Research Forum"
- PDF 246 (printed 231): "Language as Such in Global Asias Inquiry Searching for a Space out of English Jerry Won Lee"
- PDF 252 (printed 237): "Malaysian Literature in English, Global Anglophone Literature? Imagining (a) Race out of English…" (from its description)
- PDF 261 (printed 246): "The Buried Promise of Community Languages There’s a Place out of English Andrew Way Leong"
- PDF 271 (printed 256): "Works Cited"
- PDF 276 (printed 261): "Pedagogy Forum"; "Language Stories Fiona Lee"
- PDF 281 (printed 266): "Languaging a Global Asias Syllabus Jerry Won Lee"
- PDF 286 (printed 271): "Language for Community Translation Workshops Andrew Way Leong"
- PDF 293 (printed 278): "Works Cited"
- PDF 297 (printed 282): "Interleaf—New Roots/New Routes"
- PDF 298 (printed 283): "CONVERGENCE 5 A/Geography Unsettling the Geographical Imagination of Global Asias" (from its description)
- PDF 299 (printed 284): "Research Forum"
- PDF 300 (printed 285): "A&Q: Answers and Questions"
- PDF 318 (printed 303): "https://afroasian.mediaplaygrounds.co.uk/" (its web address)
- PDF 324 (printed 309): "Speculative A/Geographies of Kashmir Omer Aijazi"
- PDF 329 (printed 314): "A/Geographies of Decolonization Jini Kim Watson"
- PDF 333 (printed 318): "Autobiographical Reflection on Global Asias—A/Geography Shaolu Yu"
- PDF 339 (printed 324): "Works Cited"
- PDF 345 (printed 330): "Pedagogy Forum"; "Unit 1: Borderland"; "https://www.thisamericanlife.org/664/the-room-of-requirement/act-one-5" (its web address)
- PDF 346 (printed 331): "https://doi.org/10.1093/acrefore/9780190854584.013.145" (its web address); "https://doi.org/10.1093/acrefore/9780190854584.013.145" (its web address); "https://www.antiatlas-journal.net/01-border-art-and-the-borders-of-art/" (its web address); "https://vimeo.com/64225987" (its web address); "https://www.jadaliyya.com/Details/29851" (its web address)
- PDF 347 (printed 332): "https://www.thefreelibrary.com/Defunt+railway+reflects+a+country+divided.-a0342683205" (its web address)
- PDF 350 (printed 335): "Unit 2: City"; "https://apdpkashmir.com/" (its web address)
- PDF 356 (printed 341): "Unit 3: Mapping"
- PDF 357 (printed 342): "https://www.sutori.com/en/item/kangnido-map-1402-europeans-were-not-the-only-ones-to-make-maps-in-fa…" (its web address); "https://www.sutori.com/en/item/kangnido-map-1402-europeans-were-not-the-only-ones-to-make-maps-in-fa…" (its web address); "https://apjjf.org/-James-Orr/2692/article.html" (its web address); "https://artsandculture.google.com/asset/four-large-cities-in-the-world-map-of-the-world-unknown-japa…" (its web address)
- PDF 359 (printed 344): "https://digital.library.cornell.edu/catalog/ss:3293857" (its web address); "https://fordschool.umich.edu/news/2021/anti-asian-hate-poverty-solutions-supports-u-m-chronicle-loca…" (its web address)
- PDF 362 (printed 347): "Contributors"
- PDF 368 (printed 353): "Index"

### 10. Empty Tags (1 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 1 IX

### 11. Tag-tree Index Entries Cleared (242)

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

### 12. Structure Left for a Person

- PDF 5 (printed iv): a link's description is only its URL (https://creativecommons.org/licenses/by-nc-nd/4.0/.)
- PDF 296 (printed 281): a link's description is only its URL (https://tinyurl.com/4s3ec3a9)
- PDF 360 (printed 345): a link's description is only its URL (https://vimeo.com/148158228)

### 13. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 0 rules failing (the AI can act on 0, the pipeline on 0, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

PDF/UA-only, not required for WCAG (not counted):

- 7.21.5-1: glyph width consistency (2 before → 2 after, PDF 25 (printed 10), PDF 74 (printed 59)), still failing

### 14. Deferred by the AI

- **The sideways caption of the map of Afro-Asian connections is extracted backwards and as scattered letters, so a screen reader would read it as nonsense. Its spoken text needs to be corrected from the printed caption.**: The caption's printed wording cannot be reliably recovered from the garbled text. [PDF 318 (printed 303)]
- **The poems and texts on these pages are pictures of text. The English is transcribed in the figure descriptions and should be proofread. The Japanese (with a Korean word) and Arabic versions are not transcribed.**: Text in these languages needs a reader of each language to transcribe it accurately from the images. [PDF 177 (printed 162), PDF 178 (printed 163)]

Reviewer note from the AI: Please spot-check the long descriptions transcribed from images of text (PDF 25, 72, 74, 177, 178, 241). The three concept headings in the introduction were nested one level under Fluid Relation. Chapter endnote headings were raised to section level. The book subtitle was joined to the title heading.

The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. What was not done is listed under "Deferred by the Pipeline" and "Decisions Not Applied".

### 15. Deferred by the Pipeline

- **35 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)** have no language tag: the language step, which names their language, was not run.
- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it

### 16. Decisions Not Applied (7)

Rejected by validation or by the pipeline; nothing was half-applied.

- **actual_text 16328 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Interleaf—­Vortex: Global Asias, Where to Begin", the spoken text "Interleaf—Vortex: Global Asias, Where to Begin"
- **actual_text 18548 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Editors’­Introduction Acts of Suspension", the spoken text "Editors’ Introduction Acts of Suspension"
- **actual_text 16322 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Interleaf—O­ceanic­Transits", the spoken text "Interleaf—Oceanic Transits"
- **actual_text 18516 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Interleaf–­“Naturales­tagalos”", the spoken text "Interleaf–“Naturales tagalos”"
- **actual_text 17685 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Interleaf—­Reorientations", the spoken text "Interleaf—Reorientations"
- **actual_text 16459 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Interleaf—­“Beyond­­English”", the spoken text "Interleaf—“Beyond English”"
- **actual_text 14996 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Interleaf—New ­ ­Roots/New­Routes", the spoken text "Interleaf—New Roots/New Routes"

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
| heading: a label or subtitle joined to its title | 1 |
| heading: ActualText | 7 |
| retype → H4 | 6 |
| retype → H3 | 4 |
| figure: alt text | 21 |
| notes: Note with /ID | 57 |
| language: ja on existing Span | 10 |
| language: ko on existing Span | 2 |
| links: /Contents set | 4247 |
| links: joined existing Link | 4172 |
| links: already tied to a Link inside the document | 75 |
| links: URL-only description replaced by the sentence around it | 116 |
| links: URL-only description replaced by the rest of its entry | 13 |
| links: the same description for the rest of an address on another line | 116 |
| order: figure moved to its page | 1 |
| structure: empty tag removed (proven empty) | 1 |
| split words: word joined inside a line (spoken text) | 2492 |
| hyphens: word joined across a line end (spoken text) | 1793 |
| spoken text: placed on the corrected words | 2 |
| language: /Lang spelling tidied | 32 |
| back matter: bibliography entry tagged BibEntry | 671 |
| back matter: index wrapped in Index | 1 |
| tag text: the publisher's NUL character at its end removed | 1 |
| link: placeholder alt text taken away | 3842 |
| link: given a name | 177 |
| links: named by their own contents entry | 34 |
| links: given the spacing of their heading | 1 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 242 |

Line-end hyphens (checklist 3.3): 1,793 of 2,017 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 224 are left as printed (73 keep their hyphen; 56 can't be told by the word list or the book; 4 sit at a page or column break, or have something between the halves; 18 have a half cut short by a space inside the word; 73 were refused by a check).

Words split inside a line: 2,492 of 2,527 words drawn with a space inside them (2,430 with a space that the publisher marked, 141 of them also with one that takes no room on the page, 97 with only such a space) are given their whole spelling as spoken text, so a screen reader reads them whole (878 are hyphenated compounds such as "thirty- one", read with the hyphen); 35 are left as printed (20 are covered by a line-end pair or a heading's spoken text; 7 sit inside a link or a tag with its own spoken or alt text; 2 have their pieces under different tags or apart in the content; 2 are untagged or rotated text; 4 were refused by a check). 4,535 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `globalasias_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `globalasias_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

- PAC 2026: WCAG Check: PAC 2026's WCAG check on this version of the PDF. Anything it fails that the report does not list is a gap in the automated checks.
- Title and Language: The title shown in the window is the book's title, and the document language is the book's main language.
- Spot-Check of Pages: A few pages compared with the original in PAC's structure preview: headings, lists, tables and figures as printed.
- Color Alone: No information is given by color alone (WCAG 1.4.1).
- Contrast: Text has enough contrast with its background, including over images and colored areas (WCAG 1.4.3; PAC's contrast checker).
- Images of Text: No images of text where real text could be used; on scanned pages the OCR text stands in (WCAG 1.4.5).
- What Needs a Person: Every item the report lists under "Deferred" was looked at.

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
