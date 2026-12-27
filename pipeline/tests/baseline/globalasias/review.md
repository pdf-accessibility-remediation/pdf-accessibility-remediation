# Remediation Review: globalasias.pdf

Result: `globalasias_remediated.pdf`

393 pages · run December 27, 2026, at 10:06 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v17 (64354f59ddd8a805) · AI cost $0.243 ($0.0006 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.7s · audit 36.2s · reuse saved reply 0.5s · apply 69.4s · verify 35.2s · total 142.0s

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
**Needs a person:** 9 (5 deferred by the AI · 2 deferred by the pipeline · 2 CHECK rows)  
**AI decisions:** 33 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 4,247 · tag-tree index entries 242 · links given a name 177 · note IDs 58 · link descriptions that were only a URL 18 · Document root 1 · title shown in the window 1 · figures moved to their page 1 · empty tags removed 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 20 figures below 150 pixels per inch (ppi), likely to look blurry: 96 ppi on PDF 25 (printed 10); 96 ppi on PDF 42 (printed 27); 96 ppi on PDF 67 (printed 52); 96 ppi on PDF 72 (printed 57); 96 ppi on PDF 74 (printed 59); 96 ppi on PDF 86 (printed 71); 96 ppi on PDF 88 (printed 73); 96 ppi on PDF 119 (printed 104); 96 ppi on PDF 138 (printed 123); 96 ppi on PDF 177 (printed 162); 96 ppi on PDF 178 (printed 163); 96 ppi on PDF 241 (printed 226); 96 ppi on PDF 297 (printed 282); 3 figures at 96 ppi on PDF 313 (printed 298); 96 ppi on PDF 318 (printed 303); 96 ppi on PDF 334 (printed 319); 2 figures at 96 ppi on PDF 336 (printed 321) · a person puts in a sharper copy by hand, where one exists | 17 pages, PDF 25 (printed 10) to PDF 336 (printed 321) | [Automated Checks](#automated-checks) |
| 1 link whose only text is a web address (PDF 5 (printed iv)) | PDF 5 (printed iv) | [§5](#5-links-whose-description-was-only-a-url-3) |
| 35 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run) | 18 pages, PDF 52 (printed 37) to PDF 363 (printed 348) | [§13](#13-deferred-by-the-pipeline) |
| Structure to check: chapter labels read apart from their titles (1: PDF 356 (printed 341)) | PDF 356 (printed 341) | [§13](#13-deferred-by-the-pipeline) |
| Index entries have page numbers separated from their terms or missing, and columns that appear to run together | PDF 368–386 (printed 353–371) | [§12](#12-deferred-by-the-ai) |
| … and 4 more | | §12 |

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
| No link whose only text is a URL | **CHECK** | 1: PDF 5 (printed iv); 18 more named by their web address, listed under "Links Given a Name" |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 17 · H3 27 · H4 56 · H5 47 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 22 figures, 0 placeholder |
| Every Note has a unique ID | OK | 58 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 84 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Language tags hold their words | OK | 12 tags checked · 0 not matching their words or language · 32 of the PDF's own tags say another language in their text |
| Nothing deferred by the pipeline | **CHECK** | 3 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 187 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Global Asias: Tactics & Theories" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked · 1 PDF/UA-only rules not counted |
| veraPDF: no rule newly failing or failing more often | OK | 0 fixed · 1 still failing · 0 newly failing |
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

### 1. Alt Text Written or Changed by the AI (13)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | Global Asias: Tactics & Theories, edited by Tina Chen and Charlotte Eubanks. Cover image shows a Mattang navigation chart, a stick chart made by a Marshallese creator. The chart is in the shape of a square, with interwoven sticks in both straight and curved lines.\x00 | Book cover of Global Asias: Tactics & Theories, edited by Tina Chen and Charlotte Eubanks. A Marshallese mattang navigation chart of interwoven straight and curved sticks forms a rectangular lattice on a black ground, with blue and green concentric-line patterns at the right. The title and editors' names appear on a blue band. |
| PDF 5 (printed iv) | Logo\x00 | Creative Commons Attribution-NonCommercial-NoDerivatives (CC BY-NC-ND) license logo |
| PDF 25 (printed 10) | black text on white background, detailing time zones, and daily shedule for conference | Timeline graphic of the volume's collaborative schedule, 'Waymarks for a Collaborative Journey'. Time zones (GMT+8, GMT+1, GMT, GMT-5, GMT-6, GMT-8) run above wavy lines. Below, stages from summer 2021 to fall 2022 follow in order: Make Craft, Embarking, Waypoint: Sounding, Waypoint: Bearing, Waypoint: Deviation, Drifting/Drafting, Parallax and Voyaging. Each stage has a short note on the team's work, from conceptualizing the project to submitting final drafts to the press. |
| PDF 42 (printed 27) | long banner with white background and random patches of black, purple, brown, and red runnning its length | Mixed-media work on three horizontal paper strips. Black ink map-like drawings, a spiral labyrinth, red grid patterns and concentric contour shapes are crossed by a purple band running along each strip. |
| PDF 72 (printed 57) | flyer format for meeting notes, green, blue, and white text on grey background | Screenshot of notes from a team meeting on what pedagogical resources to develop. Bright green and blue headings on a dark grey background read 'Questions and Conversations', 'What Are We Hoping to Disrupt?' and 'What Does It Look Like?'. Bullet points beneath discuss using transits to understand syllabi and courses, and to disrupt existing conventions. |
| PDF 74 (printed 59) | definition of transire in black and white text | Etymology of 'transit' set out as a text diagram. The Latin roots trans (across, beyond) and ire (to go) give transire (cross over, pass away) and transitus (going over, a passage), then English 'transit' (n), the act of passing across or through. The verb 'transit' is listed under 'To be in motion' (transplant, translate, transfuse, transmigrate) and 'To be motionless' (transfix). |
| PDF 177 (printed 162) | Black text on white background in two columns. One column in Japanese script, one in English. On second page same design, one column in English the other in Arabic. Final column beneath these in English. | Page of a bilingual poem with English on the left and Japanese on the right: 'Murmurs as Political Thought (or, A Political Theory of Murmurs)' by Lee Chonghwa. The poem plays on the Korean word 'bē', meaning stomach, and the Japanese word for 'boat', reflecting on things that cannot be consumed and on the stories carried by the boat. It ends with the line 'Nation-state, Ethnos/Race, Man, Woman'. |
| PDF 178 (printed 163) | Black text on white background in two columns. One column in Japanese script, one in English. On second page same design, one column in English the other in Arabic. Final column beneath these in English. | Page with two texts. At top, Mahmoud Darwish's poem 'The Passport' in English with the Arabic original on the right, about not being recognized in a passport photo and about birds, fields, prisons and eyes. Below, Don Mee Choi's short prose piece 'Mirror Words', on translation as an anti-neocolonial mode that creates words which compel disobedience. |
| PDF 241 (printed 226) | Black text on white background split into columns on left and right side of page. Divided by dotted black line running down the middle of the page. | Two-page poem layout divided by a dotted vertical line. Couplets from Agha Shahid Ali's 'Beyond English' sit in the left and right columns, each ending 'beyond English'. Short vertical dots separate the stanzas. The attribution 'Beyond English, Agha Shahid Ali (1949-2001)' is at lower right. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map of the Kashmir region from a Chinese perspective. China's territory, including Aksai Chin and the Shaksgam Valley, is shaded brown. Pakistan-administered and Indian-administered Kashmir are divided by the Line of Control, with Siachen Glacier marked. An inset locates the area within China. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map of the Kashmir region from a Pakistani perspective. Pakistan, Gilgit-Baltistan and Azad Jammu and Kashmir are shaded brown. Indian-administered Kashmir is hatched and labeled 'Indian illegally occupied Jammu and Kashmir'. The Line of Control and Siachen Glacier are marked, with an inset locating the area in Pakistan. |
| PDF 313 (printed 298) | Three maps depict the territory of Kashmir, each showing Kashmir as an extension of either China, Pakistan, or India. | Map of the Kashmir region from an Indian perspective. The Indian Union, including the union territories of Ladakh and Jammu and Kashmir, is shaded brown. Himachal Pradesh, Punjab, Daulat Beg Oldie, Siachen Glacier, Aksai Chin and the Line of Actual Control are labeled, with an inset locating the area in India. |
| PDF 318 (printed 303) | Map of the world showing Afro-Asian connections, with multiple lines indicating individuals who traveled to attend conferences.  | World map turned on its side showing Afro-Asian connections. Green, yellow and red lines of varying thickness converge on black dots marking conferences: the Asian-African Conference, Asian Socialist Conference, Asian Women's Conference, Afro-Asian Writers' Conference, Afro-Asian People's Solidarity Organisation Conference, Second Afro-Asian People's Solidarity Organisation Conference and All-Africa People's Conference. The lines trace the routes of individuals who traveled to attend them. |

### 2. Figures That Kept Their Existing Alt Text (9)

Not changed by the AI. Check they are adequate.

| Page | Alt text |
|---|---|
| PDF 67 (printed 52) | Spilhaus World Ocean Map based on the Spilhause projection world oceans form a singular, contiguous and connected body of water |
| PDF 86 (printed 71) | Confederate flags juxtaposed with South Vietnamese flags at the January 6 insurrection. |
| PDF 88 (printed 73) | white and purple sheets of paper with text hanging on wires in wooden room |
| PDF 119 (printed 104) | Illustration of adult man in red shirt and short pants smiling at woman in purple gown on a white background with floral design border. |
| PDF 138 (printed 123) | Middle aged woman in blue suit stands behind next to middle aged man behind a second podium against a background of text  |
| PDF 297 (printed 282) | A blue orb with yellow flecks and an orange orb rest against a grey background, bordered in yellow. |
| PDF 334 (printed 319) | A brick building at night illuminated by neon lights. Beside the entrace a neon sign reads "Pizza Hut." |
| PDF 336 (printed 321) | A busy intesection with numerous cars and pedestrians crossing at a crosswalk in the foreground, a city scape in the background. |
| PDF 336 (printed 321) | Beige brick building with three signs, one on top of the other, reading "Goon's 1 Stop", "Grocery and Sunderies", "Thank You Come Again." |

### 3. Elements Retyped by the AI (8)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Tactics & Theories | H2 | P |
| PDF 37 (printed 22) | Concept 1: Relational Nonalignment | H3 | H4 |
| PDF 39 (printed 24) | Concept 2: Structural Dissonance | H3 | H4 |
| PDF 40 (printed 25) | Concept 3: Imaginable Ageography | H3 | H4 |
| PDF 117 (printed 102) | Notes to Convergence 1 | H5 | H3 |
| PDF 175 (printed 160) | Notes to Convergence 2 | H5 | H3 |
| PDF 295 (printed 280) | Notes to Convergence 4 | H5 | H3 |
| PDF 360 (printed 345) | Notes to Convergence 5 | H5 | H3 |

### 4. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 1 (printed Cover) moved to read with its page (it read after PDF 386 (printed 371); now first)

### 5. Links Whose Description Was Only a URL (3)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | https://lccn.loc.gov/2024017605 | LC record available at |
| PDF 5 (printed iv) | https://lccn.loc.gov/2024017606 | LC ebook record available at |
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0/ | **still the URL: the sentence around the URL only points to it; a person must write the description** |

### 6. Links That Say Their Printed Text Again (3,842)

These links have printed text, but the file gave them the alt text "link object", which a screen reader would have said instead. It was taken away, so the printed text is read: PDF 24 (printed 9), PDF 31 (printed 16), PDF 33–34 (printed 18–19), PDF 36 (printed 21), PDF 38 (printed 23), PDF 40–41 (printed 25–26), PDF 51 (printed 36), PDF 64 (printed 49), PDF 71 (printed 56), PDF 85 (printed 70), PDF 87 (printed 72), PDF 89 (printed 74), PDF 105 (printed 90), PDF 107–108 (printed 92–93), PDF 114 (printed 99), PDF 117 (printed 102), PDF 124 (printed 109), PDF 129–133 (printed 114–118), PDF 137–138 (printed 122–123), PDF 140 (printed 125), PDF 146 (printed 131), PDF 148 (printed 133), PDF 151 (printed 136), PDF 153–158 (printed 138–143), PDF 161 (printed 146), PDF 163 (printed 148), PDF 166–168 (printed 151–153), PDF 170–172 (printed 155–157), PDF 174 (printed 159), PDF 209–212 (printed 194–197), PDF 217–222 (printed 202–207), PDF 225–226 (printed 210–211), PDF 231–236 (printed 216–221), PDF 249 (printed 234), PDF 254 (printed 239), PDF 256–258 (printed 241–243), PDF 261–263 (printed 246–248), PDF 267 (printed 252), PDF 271 (printed 256), PDF 275 (printed 260), PDF 289 (printed 274), PDF 293–294 (printed 278–279), PDF 296 (printed 281), PDF 299 (printed 284), PDF 309–310 (printed 294–295), PDF 312 (printed 297), PDF 315–317 (printed 300–302), PDF 325 (printed 310), PDF 327–328 (printed 312–313), PDF 334–335 (printed 319–320), PDF 338–345 (printed 323–330), PDF 347–350 (printed 332–335), PDF 360–361 (printed 345–346), PDF 368–386 (printed 353–371).

### 7. Links Given a Name (177)

The file gives each of these links only the alt text "link object", which a screen reader would say. Where printed words stood beside a link, they are now part of it, so they are read once, as the link. Another link is named by its web address, its description or the alt text of the picture in it. The pages look the same.

- PDF 5 (printed iv): "https://lccn.loc.gov/2024017605"; "https://lccn.loc.gov/2024017606"; "https://creativecommons.org/licenses/by-nc-nd/4.0/." (from its description)
- PDF 8 (printed vii): "Acknowledgments xi"; "Waymarks: A Reader’s Guide— Charlotte Eubanks and Tina Chen 1"; "Interleaf— Vortex: Global Asias, Where to Begin"; "Editors’ Introduction: Acts of Suspension— Tina Chen and Charlotte Eubanks 13"; "Interleaf— Oceanic Transits"; "Convergence 1 | TRANSITS 53 Theorizing Transits: Im/Mobility, Im/Materiality, Im/Permanence"; "Research Forum 54"; "Transborder Relational Geographies— Desirée Valadares 58"; "Archipelagos of Transit— Evyn Lê Espiritu Gandhi 66"; "Transient Oceanic Spaces and African Spectral Histories— Neelima Jeychandran 74"; "Tokyo by Way of Tulare County: Jazz Performance in the Transwar Pacific—Alexander Murphy 81"; "Works Cited 89"; "Pedagogy Forum 94"; "Exercises 95"
- PDF 9 (printed viii): "Syllabus 96"; "Transits as Methodology for Academic Dialogues and Programming 99"; "Works Cited 101"; "Interleaf— “Naturales tagalos”"; "Convergence 2 | INDIGENEITY 105 Articulating Indigeneity in Global Asias: Identity, Epistemology…"; "Research Forum 106"; "“Indigenous”: Reflections on a Term 109"; "Indigeneity and/as Method— Erin Suzuki 113"; "Indigenous Methods for Global Asias— Kyle Shernuk 120"; "Locating Indigeneity in the Graveyard of Empires— Diego Javier Luis 127"; "Indigenous, Every one?— Jenny Chio 132"; "Works Cited 138"; "Pedagogy Forum 145"; "Guiding Questions for Indigeneity and Global Asias 146"; "Keyword: Colonialism 146"; "Keywords: Nation and Empire 149"; "Keywords: Race and Ethnicity 152"; "Keyword: Methodologies 154"; "Keyword: Environmental Stewardship 156"; "Keyword: Mobilities 157"; "Interleaf— Reorientations"; "Convergence 3 | EPISTEMOLOGY 164 Knowing from the Flesh: Disobedience, Epistemologies, and…"; "Research Forum 165"; "Disorientations: Un/ Knowing from an Area Studied— Naveen Minai 174"; "Offshoring Disciplinarity: Asia– Latin Amer i ca as Method— Junyoung Verónica Kim, page 168" (from its description)
- PDF 10 (printed ix): "Decomposing Global Asias— Carla Nappi 188"; "Works Cited 194"; "Pedagogy Forum 198"; "Pedagogies of Rebellion— Junyoung Verónica Kim and Naveen Minai 198"; "Module 1: Diaspora as Method— Naveen Minai 201"; "Module 2: Infrastructures as Method— Junyoung Verónica Kim 205"; "Module 3: Queer/ing as Method— Naveen Minai 209"; "Module 4: Intimacies as Method— Junyoung Verónica Kim 212"; "Module 5: Critical Listening as Method— Youngoh Jung 215"; "Module 6: Asia– Latin Amer i ca as Method— Junyoung Verónica Kim 218"; "Module 7: Translation as Method— Carla Nappi 221"; "Works Cited 225"; "Interleaf— “Beyond English”"; "Convergence 4 | LANGUAGE 227 Out of English"; "Research Forum 228"; "Language as Such in Global Asias Inquiry: Searching for a Space out of English—Jerry Won Lee 231"; "Works Cited 256"; "Pedagogy Forum 261"; "Language Stories— Fiona Lee 261"; "Languaging a Global Asias Syllabus— Jerry Won Lee 266"; "Language for Community Translation Workshops— Andrew Way Leong 271"; "Works Cited 278"; "Listening to Murmurs and Silences in Living, Breathing Archives— Youngoh Jung, page 181" (from its description); "Malaysian Literature in English,Global Anglophone Literature? Imagining (a) Race out of English…" (from its description); "The Buried Promise of Community Languages: There’s a Place out of English—Andrew Way Leong, page 246" (from its description)
- PDF 11 (printed x): "Interleaf— New Roots / New Routes"; "Convergence 5 | A/GEOGRAPHY 283 Unsettling the Geo graph i cal Imagination of Global Asias"; "Research Forum 284"; "A&Q: Answers and Questions 285"; "Speculative A/Geographies of Kashmir— Omer Aijazi 309"; "A/Geographies of Decolonization— Jini Kim Watson 314"; "Works Cited 324"; "Pedagogy Forum 330"; "Unit 2: City 335"; "Unit 3: Mapping 341"; "Contributors 347"; "Index 353"; "Autobiographical Reflection on Global Asias– A/Geography— Shaolu Yu, page 318" (from its description); "Unit 1: Borderland, page 330" (from its description)
- PDF 12 (printed xi): "Acknowl­edgments"
- PDF 16 (printed 1): "WaymarksA Reader’s GuideCharlotte Eubanks and Tina Chen" (from its description)
- PDF 27 (printed 12): "Interleaf—­Vortex: Global Asias, Where to Begin"
- PDF 28 (printed 13): "Editors’­IntroductionActs of SuspensionTina Chen and Charlotte Eubanks" (from its description)
- PDF 67 (printed 52): "Interleaf—O­ceanic­Transits"
- PDF 68 (printed 53): "CONVERGENCE 1 Transits Theorizing Transits Im/Mobility, Im/Materiality, Im/Permanence"
- PDF 69 (printed 54): "Research Forum"
- PDF 73 (printed 58): "Transborder Relational Geographies Desirée Valadares"
- PDF 81 (printed 66): "Archipelagos of Transit Evyn Lê Espiritu Gandhi"
- PDF 89 (printed 74): "Transient Oceanic Spaces and African Spectral Histories Neelima Jeychandran"
- PDF 96 (printed 81): "Tokyo by Way of Tulare County: Jazz P erformance in the Transwar Pacific Alexander Murphy"
- PDF 104 (printed 89): "Works Cited"
- PDF 109 (printed 94): "Pedagogy Forum"
- PDF 110 (printed 95): "Exercises"
- PDF 111 (printed 96): "Syllabus"
- PDF 114 (printed 99): "Transits as Methodology for Academic Dialogues and Programming"
- PDF 116 (printed 101): "Works Cited"
- PDF 119 (printed 104): "Interleaf–­“Naturales­tagalos”"
- PDF 120 (printed 105): "CONVERGENCE 2 Indigeneity Articulating Indigeneity in Global Asias: Identity, Epistemology, and…"
- PDF 121 (printed 106): "Research Forum"
- PDF 124 (printed 109): "“Indigenous”: Reflections on a Term"
- PDF 128 (printed 113): "Indigeneity and/as Method Erin Suzuki"
- PDF 135 (printed 120): "Indigenous Methods for Global Asias Kyle Shernuk"
- PDF 142 (printed 127): "Locating Indigeneity in the Graveyard of Empires Diego Javier Luis"
- PDF 147 (printed 132): "Indigenous, Every one? Jenny Chio"
- PDF 153 (printed 138): "Works Cited"
- PDF 160 (printed 145): "Pedagogy Forum"
- PDF 161 (printed 146): "Guiding Questions for Indigeneity and Global Asias"; "Keyword: Colonialism"
- PDF 164 (printed 149): "Keywords: Nation and Empire"
- PDF 166 (printed 151): "https://ngaitahu.iwi.nz/ngai-tahu/the-settlement/settlement-offer/the-crowns-apology/" (its web address); "https://www.indigenous.gov.au/reconciliation/apology-australias-indigenous-peoples" (its web address); "https://english.president.gov.tw/NEWS/4950" (its web address)
- PDF 167 (printed 152): "Keywords: Race and Ethnicity"
- PDF 169 (printed 154): "Keyword: Methodologies"
- PDF 171 (printed 156): "Keyword: Environmental Stewardship"
- PDF 172 (printed 157): "Keyword: Mobilities"
- PDF 177 (printed 162): "Interleaf—­Reorientations"
- PDF 179 (printed 164): "CONVERGENCE 3 Epistemology Knowing from the Flesh: Disobedience, Epistemologies, and Disciplines"
- PDF 180 (printed 165): "Research Forum"
- PDF 183 (printed 168): "Offshoring Disciplinarity: Asia– Latin Amer i ca as Method Junyoung Verónica Kim"
- PDF 189 (printed 174): "Disorientations: Un/ Knowing from an Area Studied Naveen Minai"
- PDF 196 (printed 181): "Listening to Murmurs and Silences in Living, Breathing Archives Youngoh Jung"
- PDF 203 (printed 188): "Decomposing Global Asias Carla Nappi"
- PDF 209 (printed 194): "Works Cited"
- PDF 213 (printed 198): "Pedagogy Forum"; "Pedagogies of Rebellion Junyoung Verónica Kim and Naveen Minai"
- PDF 216 (printed 201): "Module 1: Diaspora as Method Naveen Minai"
- PDF 220 (printed 205): "Module 2: Infrastructures as Method Junyoung Verónica Kim"
- PDF 224 (printed 209): "Module 3: Queer/ing as Method Naveen Minai"
- PDF 227 (printed 212): "Module 4: Intimacies as Method Junyoung Verónica Kim"
- PDF 230 (printed 215): "Module 5: Critical Listening as Method Youngoh Jung"
- PDF 233 (printed 218): "Module 6: Asia– Latin Amer i ca as Method Junyoung Verónica Kim"
- PDF 236 (printed 221): "Module 7: Translation as Method Carla Nappi"
- PDF 240 (printed 225): "Works Cited"
- PDF 241 (printed 226): "Interleaf—­“Beyond­­English”"
- PDF 242 (printed 227): "CONVERGENCE 4 Language Out of English"
- PDF 243 (printed 228): "Research Forum"
- PDF 246 (printed 231): "Language as Such in Global Asias Inquiry Searching for a Space out of English Jerry Won Lee"
- PDF 252 (printed 237): "Malaysian Lit er a ture in English, Global Anglophone Lit er a ture? Imagining (a) Race out of…"
- PDF 261 (printed 246): "The Buried Promise of Community Languages There’s a Place out of English Andrew Way Leong"
- PDF 271 (printed 256): "Works Cited"
- PDF 276 (printed 261): "Pedagogy Forum"; "Language Stories Fiona Lee"
- PDF 281 (printed 266): "Languaging a Global Asias Syllabus Jerry Won Lee"
- PDF 286 (printed 271): "Language for Community Translation Workshops Andrew Way Leong"
- PDF 293 (printed 278): "Works Cited"
- PDF 297 (printed 282): "Interleaf—New ­ ­Roots/New­Routes"
- PDF 298 (printed 283): "CONVERGENCE 5 A/Geography Unsettling the Geo graph i cal Imagination of Global Asias"
- PDF 299 (printed 284): "Research Forum"
- PDF 300 (printed 285): "A&Q: Answers and Questions"
- PDF 318 (printed 303): "https://afroasian.mediaplaygrounds.co.uk/" (its web address)
- PDF 324 (printed 309): "Speculative A/Geographies of Kashmir Omer Aijazi"
- PDF 329 (printed 314): "A/Geographies of Decolonization Jini Kim Watson"
- PDF 333 (printed 318): "Autobiographical Reflection on Global Asias— A/Geography Shaolu Yu"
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

### 8. Empty Tags (1 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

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

### 11. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 0 rules failing (the AI can act on 0, the pipeline on 0, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

PDF/UA-only, not required for WCAG (not counted):

- 7.21.5-1: glyph width consistency (2 before → 2 after, PDF 25 (printed 10), PDF 74 (printed 59)), still failing

### 12. Deferred by the AI

- **Index entries have page numbers separated from their terms or missing, and columns that appear to run together**: The text layer of the index separates many entries from their page numbers (for example 'Aboriginal Australians' followed by stray commas and loose numbers). A screen reader will not read the entries correctly, and a person must check or rebuild the index text. [PDF 368–386 (printed 353–371)]
- **Caption of the world map of Afro-Asian conferences is extracted as reversed, scrambled text**: The caption is printed sideways and its text layer reads backward (the caption text is garbled). A person must correct it so that it reads properly. [PDF 318 (printed 303)]
- **The cover figure sits in a separate second top-level container that is read after the whole book**: The cover image on PDF 1 (printed Cover) belongs to a second document container after the main one. It should come first in reading order, and a person should check the tag tree. [PDF 1 (printed Cover)]
- **Words broken by stray spaces, such as 'sup port', 'proj ect', 'lit er a ture' and 'Ecol ogy'**: Many words in running text and headings are split into pieces in the text layer. A screen reader may read them as separate words. A person should check whether this comes from the layout and fix the text layer. [PDF 12–366 (printed xi–351)]
- **Poems and bilingual texts are set as page images, so their words are available only through the alt text**: The alt text summarizes these poems and texts but does not reproduce them. A person should decide whether full text transcriptions are needed. [PDF 177 (printed 162), PDF 178 (printed 163), PDF 241 (printed 226)]

Reviewer note from the AI: Headings: the title is H1, chapters, front and back matter H2, forums H3, essays H4, sub-sections H5. The three 'Concept' headings in the introduction were lowered to H4 so they sit under 'Fluid Relation'. The 'Notes to Convergence' headings were raised to H3. The title-page subtitle was demoted to a paragraph. Alt text with embedded NUL characters (the Creative Commons logo and the cover) was replaced, and generic alt text was rewritten for several figures, including the three Kashmir maps and the conference map. End notes in styles NTX and NUL are tagged as Notes.

### 13. Deferred by the Pipeline

- **35 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)** have no language tag: the language step, which names their language, was not run.
- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it
- Structure to check: chapter labels read apart from their titles (1: PDF 356 (printed 341)): the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF

### 14. Language Tags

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
| retype → P | 1 |
| retype → H4 | 3 |
| retype → H3 | 4 |
| figure: alt text | 13 |
| notes: Note with /ID | 58 |
| language: ja on existing Span | 10 |
| language: ko on existing Span | 2 |
| links: /Contents set | 4247 |
| links: joined existing Link | 4179 |
| links: already tied to a Link inside the document | 68 |
| links: URL-only description replaced by the sentence around it | 18 |
| order: figure moved to its page | 1 |
| structure: empty tag removed (proven empty) | 1 |
| split words: word joined inside a line (spoken text) | 2403 |
| hyphens: word joined across a line end (spoken text) | 1791 |
| language: /Lang spelling tidied | 32 |
| back matter: bibliography entry tagged BibEntry | 671 |
| back matter: index wrapped in Index | 1 |
| link: placeholder alt text taken away | 3842 |
| link: given a name | 177 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 242 |

Line-end hyphens (checklist 3.3): 1,791 of 2,017 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 226 are left as printed (73 keep their hyphen; 56 can't be told by the word list or the book; 4 sit at a page or column break, or have something between the halves; 18 have a half cut short by a space inside the word; 75 were refused by a check).

Words split inside a line: 2,403 of 2,430 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole (879 are hyphenated compounds such as "thirty- one", read with the hyphen); 27 are left as printed (20 are covered by a line-end pair or a heading's spoken text; 2 have their pieces under different tags or apart in the content; 2 are untagged or rotated text; 3 were refused by a check). 4,535 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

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
