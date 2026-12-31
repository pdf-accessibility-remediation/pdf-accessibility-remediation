# Remediation Review: migrant.pdf

Result: `migrant_remediated.pdf`

321 pages · run December 30, 2026, at 5:59 PM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.251 ($0.0008 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 1.2s · audit 109.3s · reuse saved reply 1.8s · apply 187.0s · verify 43.2s · total 342.5s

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
**Needs a person:** 15 (6 deferred by the AI · 2 deferred by the pipeline · 7 CHECK rows)  
**AI decisions:** 107 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 6,486 · note IDs 1,013 · link descriptions that were only a URL 65 · tag-tree index entries 43 · Document root 1 · title shown in the window 1 · figures moved to their page 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 30 figures below 150 pixels per inch (ppi), likely to look blurry: 96 ppi on PDF 11 (printed x); 96 ppi on PDF 12 (printed xi); 96 ppi on PDF 29 (printed 12); 96 ppi on PDF 31 (printed 14); 96 ppi on PDF 34 (printed 17); 96 ppi on PDF 50 (printed 33); 96 ppi on PDF 57 (printed 40); 96 ppi on PDF 72 (printed 55); 96 ppi on PDF 75 (printed 58); 96 ppi on PDF 78 (printed 61); 96 ppi on PDF 88 (printed 71); 96 ppi on PDF 89 (printed 72); 96 ppi on PDF 92 (printed 75); 96 ppi on PDF 108 (printed 91); 96 ppi on PDF 110 (printed 93); 96 ppi on PDF 111 (printed 94); 96 ppi on PDF 121 (printed 104); 96 ppi on PDF 126 (printed 109); 96 ppi on PDF 128 (printed 111); 96 ppi on PDF 135 (printed 118); and 10 more · a person puts in a sharper copy by hand, where one exists | 30 pages, PDF 11 (printed x) to PDF 248 (printed 231) | [Automated Checks](#automated-checks) |
| 4 links whose only text is a web address (PDF 149 (printed 132), PDF 197 (printed 180), PDF 200 (printed 183), PDF 244 (printed 227)) | PDF 149 (printed 132), PDF 197 (printed 180), PDF 200 (printed 183), PDF 244 (printed 227) | [§10](#10-links-whose-description-was-only-a-url-68) |
| Work-order decisions not applied: 1 section move (the place to move this section to was not found) | PDF 1 (printed Cover) | [§19](#19-decisions-not-applied-1) |
| Reading order jumps back up a column (2 jumps) | PDF 211 (printed 194) | [§15](#15-wcag-checks-verapdf-does-not-make) |
| 6 headings repeated in a row: "NOTES" (PDF 26 (printed 9)), "NOTES" (PDF 223 (printed 206)) and 4 more | 6 pages, PDF 26 (printed 9) to PDF 288 (printed 271) | [§15](#15-wcag-checks-verapdf-does-not-make) |
| … and 10 more | | §15, §16, §17, §18 |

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
| Figures: none below 150 ppi | **CHECK** | 30 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 11 (printed x); 96 ppi on PDF 12 (printed xi); 96 ppi on PDF 29 (printed 12); 96 ppi on PDF 31 (printed 14); 96 ppi on PDF 34 (printed 17); 96 ppi on PDF 50 (printed 33); 96 ppi on PDF 57 (printed 40); 96 ppi on PDF 72 (printed 55); 96 ppi on PDF 75 (printed 58); 96 ppi on PDF 78 (printed 61); 96 ppi on PDF 88 (printed 71); 96 ppi on PDF 89 (printed 72); 96 ppi on PDF 92 (printed 75); 96 ppi on PDF 108 (printed 91); 96 ppi on PDF 110 (printed 93); 96 ppi on PDF 111 (printed 94); 96 ppi on PDF 121 (printed 104); 96 ppi on PDF 126 (printed 109); 96 ppi on PDF 128 (printed 111); 96 ppi on PDF 135 (printed 118); and 10 more · a person puts in a sharper copy by hand, where one exists |
| Empty tags removed when proven empty | OK | 0 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | OK | all grouped |
| No link whose only text is a URL | **CHECK** | 4: PDF 149 (printed 132), PDF 197 (printed 180), PDF 200 (printed 183), PDF 244 (printed 227) |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 2 · H3 64 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 35 figures, 0 placeholder |
| Every Note has a unique ID | OK | 1013 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 22 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 1 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 2 deferred, and 1 for PDF/UA only (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 247 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Migrant Ecologies: Environmental Histories of the Pacific World" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked |
| veraPDF: no rule newly failing or failing more often | OK | WCAG and PDF/UA rules: 0 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 35 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | **CHECK** | 1 of 248 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 248 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 2 already in the original, of 27 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Migrant Ecologies: Environmental Histories of the Pacific World" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | **CHECK** | 0 empty · 0 long · 6 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | **CHECK** | 1 text style below the limit on 16 pages |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (34)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | COVER | Book cover: Migrant Ecologies: Environmental Histories of the Pacific World, edited by James Beattie, Ryan Tucker Jones, and Edward Dallam Melillo. A teal title band crosses an artwork of white and muted horizontal panels with small, dark, canoe-like shapes. |
| PDF 5 (printed iv) | Logo | Knowledge Unlatched logo |
| PDF 5 (printed iv) | Creative Commons logo | Creative Commons BY-NC-ND license logo |
| PDF 11 (printed x) | Map of Pacific Ocean | Map of the Pacific World, western half: East and Southeast Asia, Russia's Pacific coast, Australia, New Zealand, Antarctica and the western Pacific island groups, with the North Pacific Ocean and Southern Ocean labeled and a key to country abbreviations. |
| PDF 12 (printed xi) | Map of Pacific Ocean | Map of the Pacific World, eastern half: North, Central and South America, the eastern Pacific islands including Hawaii, French Polynesia and Easter Island, the South Pacific Ocean and Antarctica. A small inset shows the projection and where the map is divided between the two pages. Cartography by Geoffrey Wallace. |
| PDF 29 (printed 12) | Map of Fukushima Radioisotopes and migratory species | Infographic titled “Fukushima radioisotopes can track the routes and rates of migratory species.” Arrows across a Pacific map trace animal migrations from Japan toward North America. Long description: Juvenile bluefin tuna born in 2011 fed in Japanese waters contaminated with cesium-134 from the Dai-ichi nuclear plant, then migrated across the Pacific to feed off the California coast. Bluefin tuna born before the Fukushima disaster did not have elevated cesium-134, but those caught in August 2011 did. Yellowfin tuna, which do not migrate and feed near Japan, did not contain cesium-134. |
| PDF 31 (printed 14) | Energy Distribution Tsunami | NOAA map of maximum wave amplitudes across the Pacific from the Japan (Tohoku) tsunami of March 11, 2011. The highest waves are near Japan, and bands of energy fan eastward and southeastward across the ocean toward the Americas. Contour lines and numbered buoy stations are marked. |
| PDF 34 (printed 17) | Sooty Shearwater Migrations | Satellite-style map of the Pacific with many tracked flight paths of sooty shearwaters. The paths loop from New Zealand east toward South America and north to feeding areas off Japan, Alaska and California, then return south. |
| PDF 50 (printed 33) | Map of Tuna Diaspora | Map of Pacific diasporas. It shows the Polynesian triangle linking Hawaiʻi, Aotearoa and Rapa Nui; sweet potato dispersals from South America; breadfruit encounters; the spread of salmon, furs, sugar and labor between 1786 and 1893; and tuna fisheries, canneries and consumers from about 1954 to 2015. |
| PDF 57 (printed 40) | Photo of shipping container | Tall stacks of shipping containers, marked with names such as Maersk and Cronos, fill a paved port yard, with a hill behind. |
| PDF 72 (printed 55) | Railway Image | Illustration titled “Across the Continent”: a Central Pacific Railroad train runs through snowy Sierra Nevada mountains, emerging from snow sheds, while a crowd waves from beside the track. |
| PDF 75 (printed 58) | Dairy Farm on Aurora Road | Photograph of horse-drawn carts loaded with milk cans lined up outside a wooden dairy building on cleared, rough ground, with a house to the right. |
| PDF 78 (printed 61) | Chew Chong and Family | Studio portrait of Chew Chong, seated at center, with eight family members: a woman, young women, young men and a boy, all in formal dress. |
| PDF 88 (printed 71) | Map of California | Map of California, 1769–1844, showing the territories of Native tribes and the locations of missions, forts (presidios) and towns (pueblos). The missions, forts and towns cluster along the coast from San Diego to north of San Francisco Bay. |
| PDF 89 (printed 72) | Vista del Presidio | Drawing of the Presidio of Monterey: a walled compound of long, low buildings, with ships offshore and people and animals working in the foreground. |
| PDF 92 (printed 75) | Cattle Roundup | Pen and ink drawing of a rodeo: riders drive herds of cattle and sheep past a long mission church with a bell wall. |
| PDF 108 (printed 91) | Stoveboat Smashed | Painting of a whale's tail smashing a whaleboat in two, throwing crew members, oars and gear into the air, with a sailing ship in the distance. |
| PDF 110 (printed 93) | Portrait of Amos Haskins | Framed photographic portrait of Captain Amos Haskins, seated, wearing a dark coat with buttons, a light vest and a high white collar. |
| PDF 111 (printed 94) | Depiction of American whalemen in Japan | Japanese painting of three American whalemen: one in a long dark coat, one holding a telescope, and a Black man raising his hat. Columns of Japanese writing surround them, and part of a ship appears at left. |
| PDF 121 (printed 104) | Cocospalme | Photograph of a coconut palm with long fronds and a heavy cluster of coconuts, in a plantation. |
| PDF 126 (printed 109) | Fruit-Bearing Coconut Tree | Photograph of a man climbing the trunk of a tall fruit-bearing coconut palm, with cut fronds on the ground and other palms around. |
| PDF 128 (printed 111) | Map of DHPG Plantation in Mulifanua | German plantation survey map of Mulifanua in two panels, labeled Le Utu Sao Vaa and Fagalepolu & Fatuosofia, showing large blocks of land divided into numbered planting strips, with a key to types of planting along the coast. |
| PDF 135 (printed 118) | Rongo, the Maori god of kumara | Photograph of a rough stone carved with faces and curved features, representing Rongo, the god of kumara, standing upright on a wooden surface. |
| PDF 138 (printed 121) | Engraving Depicting Confiscation and Destruction of Idol Gods | Engraving of a gathering before mission houses, palms and mountains: Rarotongans lay wrapped idols on the ground before seated European missionaries. It is captioned with Isaiah ii. 18, “And the idols he shall utterly abolish.” |
| PDF 162 (printed 145) | Man with a Horse | Photograph of Edwin Dun standing in a field holding the lead of a saddled dark horse, with farm buildings behind. |
| PDF 164 (printed 147) | Stacks of Lumber | Photograph of stacked logs in front of a large paper mill with tall smoking chimneys. |
| PDF 165 (printed 148) | Ainu Men in Cano | Illustration of three bearded Ainu men fishing from a long canoe, holding long poles, with Japanese writing at right. |
| PDF 193 (printed 176) | Ka Nupepa Kuokoa | Ornate masthead of the Hawaiian-language newspaper Nupepa Kuokoa, dated Honolulu, January 7, 1871. |
| PDF 196 (printed 179) | Growing Kona Coffee | Close view of a picker's weathered hands holding freshly picked coffee cherries above a bucket full of them. |
| PDF 203 (printed 186) | Maunalua 1915 | Photograph from high ground over Maunalua in 1915: a large fishpond separated from the sea by a narrow strip of land, open scrubland with tall poles in the foreground, and ridges beyond. |
| PDF 213 (printed 196) | Endonyms | Map of Maunalua, Oʻahu, showing Hawaiian place names (endonyms) and the landscape as it may have been in the 1920s. It marks valleys, peaks, fishponds, springs, fishing shrines, heiau and coastal places from Niu to Makapuʻu, including the large Keahupuaomaunalua (Kuapā) pond. An inset locates the area at the southeast end of Oʻahu. |
| PDF 221 (printed 204) | Exonyms | Map of the same area today as Hawaii Kai, with exonyms such as Koko Marina, Portlock, China Walls, Toilet Bowl, Sandy Beach, Cockroach Cove and Pele's Chair over a dense street network. An inset locates the area on Oʻahu. |
| PDF 248 (printed 231) | Drawing of two snipes (birds) | Drawing of a Latham's snipe, with streaked and mottled plumage and a long bill, beside an Australian painted snipe with a dark head and breast, white eye ring and white belly, at the water's edge. |
| PDF 316 (printed 299) | Logo | Logo: circular emblem with a zigzag arrow shape |

### 2. Figures That Kept Their Existing Alt Text (1)

Not changed by the AI. Check they are adequate.

| Page | Alt text |
|---|---|
| PDF 3 (printed ii) | Logo |

### 3. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| ENH | H3 | RoleMap | 17 |

Labels and subtitles read as part of their chapter's title. The heading is shown exactly as its text stands in the PDF:

| Page | Lines joined | Heading in the PDF | Spaces between words |
|---|---|---|---|
| PDF 4 (printed iii) | Environmental Histories of the Pacific World | Migrant Ecologies Environmental Histories of the Pacific World | OK |

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 2 (printed i) | MIGRANT ECOLOGIES |
| PDF 4 (printed iii) | Migrant Ecologies Environmental Histories of the Pacific World |
| PDF 317 (printed 300) | Burnt by the Sun: The Koreans of the Russian Far East |
| PDF 317 (printed 300) | At the Edge of the Nation: The Southern Kurils and the Search for Russia’s National Identity |
| PDF 317 (printed 300) | Liminality of the Japanese Empire: Border Crossings from Okinawa to Colonial Taiwan |
| PDF 317 (printed 300) | Land of Plants in Motion: Japanese Botany and the World |
| PDF 317 (printed 300) | Migrant Ecologies: Environmental Histories of the Pacific World |

### 4. Elements Retyped by the AI (50)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Mi grant Ecologies | TPT | H1 |
| PDF 8 (printed vii) | Contents | FMH | H2 |
| PDF 32 (printed 15) | SEABIRDS: SOOTY SHEARWATERS, YOLO, MUTTONBIRDS, TĪTĪ | H1 | H3 |
| PDF 36 (printed 19) | WHALES: GREYS AND BOWHEADS | H1 | H3 |
| PDF 38 (printed 21) | FISH: TUNA | H1 | H3 |
| PDF 42 (printed 25) | CONCLUSION | H1 | H3 |
| PDF 49 (printed 32) | PEOPLE IN DIASPORA | H1 | H3 |
| PDF 51 (printed 34) | A SWEET POTATO DIASPORA | H1 | H3 |
| PDF 52 (printed 35) | A BREADFRUIT DIASPORA | H1 | H3 |
| PDF 53 (printed 36) | A SALMON DIASPORA | H1 | H3 |
| PDF 54 (printed 37) | DIASPORIC STORIES AND IDEAS | H1 | H3 |
| PDF 55 (printed 38) | TWENTY- FIRST- CENTURY DIASPORAS | H1 | H3 |
| PDF 58 (printed 41) | CONCLUSION | H1 | H3 |
| PDF 65 (printed 48) | CREATING “CHINA’S PACIFIC”: TRADE AND ENVIRONMENTAL CHANGE, 1790S–1860S | H1 | H3 |
| PDF 69 (printed 52) | COLONIZATION, GOLDMINING, AND MIGRATION, 1840S–1870S | H1 | H3 |
| PDF 71 (printed 54) | POST- MINING INDUSTRIES, 1870S ONWARD | H1 | H3 |
| PDF 73 (printed 56) | THE FUNGUS KING: CHINESE ENTREPRENEURSHIP AND ENVIRONMENTAL CHANGE IN TARANAKI, NEW ZEALAND… | H1 | H3 |
| PDF 74 (printed 57) | FROM FOREST TO FARMLAND: “CHEW CHONG ESTABLISHES THE FACTORY SYSTEM” | H1 | H3 |
| PDF 77 (printed 60) | “ISLANDS OF LOG LITTERED GRASSLANDS”: ENVIRONMENTAL CHANGE AND THE DAIRY INDUSTRY | H1 | H3 |
| PDF 78 (printed 61) | CONCLUSION | H1 | H3 |
| PDF 86 (printed 69) | COLONIAL DISEASE ECOLOGIES | H1 | H3 |
| PDF 87 (printed 70) | THE 1827–1828 EPIDEMIC | H1 | H3 |
| PDF 90 (printed 73) | THE 1830–1833 MALARIA EPIDEMIC | H1 | H3 |
| PDF 94 (printed 77) | THE 1837–1840 MIRAMONTES SMALLPOX EPIDEMIC | H1 | H3 |
| PDF 95 (printed 78) | THE 1844 SMALLPOX EPIDEMIC | H1 | H3 |
| PDF 97 (printed 80) | CONCLUSION | H1 | H3 |
| PDF 104 (printed 87) | SIGNS OF SENTIMENTALITY | H1 | H3 |
| PDF 106 (printed 89) | THE HUNT PROCEEDS | H1 | H3 |
| PDF 112 (printed 95) | CONCLUSION | H1 | H3 |
| PDF 118 (printed 101) | RELATING LAND AND LANGUAGE | H1 | H3 |
| PDF 119 (printed 102) | PRODUCING FOOD CROPS | H1 | H3 |
| PDF 123 (printed 106) | ENCLOSING LAND, PARTITIONING ISLANDS | H1 | H3 |
| PDF 127 (printed 110) | REORDERING SAMOAN PLANTATIONS | H1 | H3 |
| PDF 130 (printed 113) | CONCLUSION | H1 | H3 |
| PDF 137 (printed 120) | MISSIONARIES INFLUENCE LAND USE | H1 | H3 |
| PDF 142 (printed 125) | THE LAND COURT, 1903–1910 | H1 | H3 |
| PDF 144 (printed 127) | ORANGE REPLANTING SCHEMES AND ENVIRONMENTAL EFFECTS | H1 | H3 |
| PDF 147 (printed 130) | CONCLUSION | H1 | H3 |
| PDF 152 (printed 135) | AINU– WAJIN RELATIONS IN THE EARLY MODERN ERA | H1 | H3 |
| PDF 156 (printed 139) | HOKKAIDO AS TERRA NULLIUS | H1 | H3 |
| PDF 157 (printed 140) | MODERNIZING JAPAN, AMERICAN EXPERTS, AND THE REMAKING OF AINU MOSIR | H1 | H3 |
| PDF 166 (printed 149) | CONCLUSION | H1 | H3 |
| PDF 172 (printed 155) | LIFE ON THE LAGOONS | H1 | H3 |
| PDF 175 (printed 158) | THE MISSIONARY OF SCIENCE | H1 | H3 |
| PDF 177 (printed 160) | CONTESTED CONCLUSIONS | H1 | H3 |
| PDF 179 (printed 162) | ROLE OF TECHNOLOGY | H1 | H3 |
| PDF 181 (printed 164) | CONCLUSION | H1 | H3 |
| PDF 186 (printed 169) | HOW AN ETHIOPIAN BEVERAGE SHAPED LATIN AMER I CA’S GEOGRAPHY | H1 | H3 |
| PDF 188 (printed 171) | COFFEE ARRIVES IN HAWAI‘I IN THE WAKE OF A TRAGEDY | H1 | H3 |
| PDF 316 (printed 299) | Perspectives on the Global Past | H1 | H2 |

### 5. Lists and Tables

- Header cells marked by the AI on PDF 210 (printed 193): 1 header row(s), 1 header column(s), 14 cells changed to header cells; 5 false header cell(s) set back to data. Check they are the real headers.

Tables kept as tables (1): check header cells and reading order.

- PDF 210 (printed 193): 15 rows × 11 columns, 11 header cells. "Endonym (meaning) | | Last | | Traditional Use | | Exonym | | First | | Current Use"

### 6. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 1 (printed Cover) moved to read with its page (it read after PDF 317 (printed 300); now first)

### 7. Spoken Text (ActualText) Checked Against the Print (7 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 2 (printed i): the text in the PDF reads "MI GRANT ECOLOGIES" → spoken "MIGRANT ECOLOGIES". Applied to “MI GRANT” only.
- Accepted, PDF 4 (printed iii): the text in the PDF reads "Mi grant Ecologies Environmental Histories of the Pacific World" → spoken "Migrant Ecologies Environmental Histories of the Pacific World". Applied to “Mi grant Ecologies” only.
- Accepted, PDF 317 (printed 300): the text in the PDF reads "Burnt by the Sun: The Koreans of the Rus sian Far East" → spoken "Burnt by the Sun: The Koreans of the Russian Far East". Applied to “Rus sian” only.
- Accepted, PDF 317 (printed 300): the text in the PDF reads "At the Edge of the Nation: The Southern Kurils and the Search for Rus sia’s National Identity" → spoken "At the Edge of the Nation: The Southern Kurils and the Search for Russia’s National Identity". Applied to “Rus sia’s” only.
- Accepted, PDF 317 (printed 300): the text in the PDF reads "Liminality of the Japa nese Empire: Border Crossings from Okinawa to Colonial Taiwan" → spoken "Liminality of the Japanese Empire: Border Crossings from Okinawa to Colonial Taiwan". Applied to “Japa nese” only.
- Accepted, PDF 317 (printed 300): the text in the PDF reads "Land of Plants in Motion: Japa nese Botany and the World" → spoken "Land of Plants in Motion: Japanese Botany and the World". Applied to “Japa nese” only.
- Accepted, PDF 317 (printed 300): the text in the PDF reads "Mi grant Ecologies: Environmental Histories of the Pacific World" → spoken "Migrant Ecologies: Environmental Histories of the Pacific World". Applied to “Mi grant” only.

### 8. Possible Page Numbers Still Read as Text (1)

These lines hold only a number and stand where page numbers usually stand, at the top or bottom of the page, but screen readers still read them as text. Not every one is a page number: a chapter number, a catalogue number or a table value can look the same. A person looks at each page and hides the ones that are page numbers. Nothing was hidden because of this list. They are counted once for the book, under "Deferred by the Pipeline".

- **1 inside the contents, the index or another structure**:
  - PDF 213 (printed 196): "c"

### 9. Contents Pages Read from Their Printed Lines (0 built, 2 left as they were)

The contents tags on these pages were built from the printed lines, one entry for each title and its page number. The text and the page look the same. An item without a page number can be a heading, such as a part title, or a piece of the entry beside it, such as an author's name or a second line. Compare those items with the page. This list is not counted. A page left as it was that should have contents tags is counted once: under "Deferred by the Pipeline", or in the AI's own item when it names the page.

- PDF 8 (printed vii): left as it was, because no printed line could be read on it
- PDF 9 (printed viii): left as it was, because no printed line could be read on it

### 10. Links Whose Description Was Only a URL (68)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed. Where that sentence only points to the address, gives a date or has no other words, the description is the rest of the same entry in the list or note.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | http://www.knowledgeunlatched.org | More information about the initiative and links to the open-access version can be found at. |
| PDF 5 (printed iv) | https://lccn.loc.gov/2022026302 | Classifcation: LCC GF798.M53 2022 (print) \| LCC GF798 (ebook) \| DDC 304.209164—dc23/eng20220922 LC record available at LC ebook record available at |
| PDF 5 (printed iv) | https://lccn.loc.gov/2022026303 | Classifcation: LCC GF798.M53 2022 (print) \| LCC GF798 (ebook) \| DDC 304.209164—dc23/eng20220922 LC record available at LC ebook record available at |
| PDF 43 (printed 26) | http://oregonstate.edu/ua/ncs/archives/2014/apr/study-finds-only-trace-levels-radiation-fukushima-albacore | See “Study Finds Only Trace Levels of Radiation from Fukushima in Albacore,” (accessed January 14, 2016); see also Daniel J. Madigan, Zofia Baumann, and Nicholas S. Fisher, “Pacific Bluefin Tuna Transport Fukushima-Derived Radionuclides from Japan to California,” Proceedings of the National Academy of Sciences of the United States of America 109, no. 24 (June 12, 2012): 9483–9486. |
| PDF 43 (printed 26) | http://www.gtopp.org | Tagging of Pelagic Predators website, (accessed January 7, 2016). |
| PDF 44 (printed 27) | https://doi.org/10.1098/rsbl.2015.0071 | Jane J. Lee, “A Grey Whale Breaks the Record for Longest Mammal Migration,” National Geographic, April 14, 2015; Bruce Mate et al. “Critically Endangered Western Gray Whales Migrate to the Eastern North Pacific,” Biology Letters 11, no. 4 (April 2015) |
| PDF 46 (printed 29) | http://www.phoenixislands.org | Paul Christopher, “Islands Champion Tuna Ban: Pacific Nations to Restrict Fishing across a Vast Swathe of International Waters,” Nature 468 (2010): 7325; Phoenix Islands Protected Area, (accessed January 10, 2016). |
| PDF 83 (printed 66) | http://www.TeAra.govt.nz/en/biographies/2c17/chew-chong | James Ng, “Chew Chong,” from the Dictionary of New Zealand Biography in Te Ara: The Encyclopedia of New Zealand, updated October 30, 2012 |
| PDF 102 (printed 85) | https://www.oxfordbibliographies.com/view/document/obo-9780199730414/obo-9780199730414-0079.xml | For some major works on the history of disease in the Atlantic World, see David S. Jones, “Disease in the Atlantic World,” Oxford Bibliographies |
| PDF 197 (printed 180) | http://www.coffeereview.com/ | Kona coffees regularly earn scores in the nineties (of a possible 100) from Coffee Review: The World’s Leading Coffee-Buying Guide, (accessed May 5, 2021). |
| PDF 197 (printed 180) | https://www.huladaddy.com/catalog-coffee | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 200 (printed 183) | https://www.greenwellfarms.com/ | **still the URL: the sentence around the URL only gives a date; a person must write the description** |
| PDF 201 (printed 184) | http://konacoffeefest.com/ | The festival’s website is (accessed May 5, 2021). |
| PDF 211 (printed 194) | https://www.papakilodatabase.com/ | Source: Papakilo Database, (accessed March 31, 2021). |
| PDF 223 (printed 206) | http://friendsofmaunaluabay.org/#How-Will-SSMA-Affect-You | Friends of Maunalua Bay, “Special Sanctuary Management Area,” (accessed March 31, 2021). |
| PDF 223 (printed 206) | https://totakeresponsibility.blogspot.com/2012/09/kuapa-pond-keahupuaomaunalua-pond.html | Peter T. Young, “Kuapā Pond (Keahupuaomaunalua Pond),” Blog Post, September 4, 2012 |
| PDF 224 (printed 207) | http://www.koolaupoko-hcc.org/ahupuaa-boundary-marker-project/ | For more information on how this project started and spread to other islands, see “Ahupua‘a Boundary Marker Project—Ko‘olaupoko Hawaiian Civic Club,” Ko‘olaupoko Hawaiian Civic Club, September 14, 2018 |
| PDF 224 (printed 207) | https://www.papakilodatabase.com/pdnupepa/?a=d&d=KNA19060628-01.2.15&e=-------en-200--1001-byDA.rev-txt-txIN%7ctxNU%7ctxTR-hiiaka------- | Hooulumahiehie, “Moolelo Hiiakaikapoli-o-Pele,” Ka Nai Aupuni, June 28, 1906, 2nd ed. sec. 23, p. 4 |
| PDF 224 (printed 207) | http://www.avakonohiki.org/ | Lilikalā Kame‘eleihiwa, “Ancestral Visions of ‘Āina (Land That Feeds),” AVAKonohiki.org (2016) |
| PDF 224 (printed 207) | http://www.maunalua.net/ | Unknown, “Exploring the History of Maunalua,” maunalua.net (2014) |
| PDF 224 (printed 207) | https://www.papakilodatabase.com/pdnupepa/?a=d&d=KHP18620213-01.2.25&srpos=&dliv=none&e=-------en-20--1--txt-txIN%7ctxNU%7ctxTR-%22lele+laniloa%22------- | Unknown, “He Moolelo No Hiiakaikapoliopele,” Ka Hoku o Ka Pakipika, February 13, 1862, 1st ed. sec. 21, p. 4 |
| PDF 225 (printed 208) | https://usace.contentdm.oclc.org/digital/collection/p16021coll6/id/486 | William C. Westmoreland, “Chief’s Annual Report,” 2 Chief’s Annual Report § 17 (1971), pp. 36-5-36-12 |
| PDF 225 (printed 208) | https://www.iwr.usace.army.mil/portals/70/docs/iwrreports/03ps04.pdf | Richard McDonald et al. “Improving the Economic Analysis of Small Boat Harbors” (Washington, DC, 2003), 1 |
| PDF 225 (printed 208) | https://usace.contentdm.oclc.org/digital/collection/p16021coll6/id/486 | Creighton W. Abrams, “Chief’s Annual Report,” 2 Chief’s Annual Report § (1973) |
| PDF 225 (printed 208) | http://hawaiihumpbackwhale.noaa.gov | “Maunalua Bay: A Special Sanctuary Management Area,” (accessed September 2017). |
| PDF 225 (printed 208) | https://www.areavibes.com/honolulu-hi/hawaii+kai/demographics/ | “Hawaii Kai, Honolulu, HI Demographics,” (accessed April 8, 2022). |
| PDF 225 (printed 208) | https://www.hawaiiconservation.org/our-work/community-watershed-snapshot/ | “Community Watershed Snapshot,” Hawaii Conservation Alliance, July 9, 2018 |
| PDF 225 (printed 208) | https://www.malamamaunalua.org/ | “Restore & Conserve Malama Maunalua,” Malama Maunalua (2016) |
| PDF 240 (printed 223) | https://doi.org/10.1641/b570707 | See Mark D. Spalding et al. “Marine Ecoregions of the World: A Bioregionalization of Coastal and Shelf Areas,” BioScience 57, no. 7 (2007): Box 1 |
| PDF 240 (printed 223) | http://www.fishbase.org/trophiceco/EcosysRef.php?ve_code=130&sp= | FishBase.org defines the Peru-Galapagos waters as the area between latitudes 2°N–17°S and longitudes of 95°W–70°W overlapping with the Humboldt Current marine ecosystem (4° S–54°S and 90°W–71°W). |
| PDF 240 (printed 223) | http://www.fishbase.us/TrophicEco/EcosysRef.php?ve_code=237&sp= | FishBase.org defines the Peru-Galapagos waters as the area between latitudes 2°N–17°S and longitudes of 95°W–70°W overlapping with the Humboldt Current marine ecosystem (4° S–54°S and 90°W–71°W). |
| PDF 240 (printed 223) | http://www.seaaroundus.org/eez/152_87.aspx | Sea Around Us Project, “EEZ Waters of Chile,”; “EEZ Waters of Peru,”; and “EEZ Waters of Ecuador,”. |
| PDF 240 (printed 223) | http://www.seaaroundus.org/eez/604.aspx | Sea Around Us Project, “EEZ Waters of Chile,”; “EEZ Waters of Peru,”; and “EEZ Waters of Ecuador,”. |
| PDF 240 (printed 223) | http://www.seaaroundus.org/eez/218.aspx | Sea Around Us Project, “EEZ Waters of Chile,”; “EEZ Waters of Peru,”; and “EEZ Waters of Ecuador,”. |
| PDF 241 (printed 224) | https://www.loc.gov/law/help/us-treaties/bevans/m-ust000003-0026.pdf | See “Convention for the Regulation of Whaling,” League of Nations T.S. No. 880, 49 Stat. 3079, September 24, 1931 |
| PDF 241 (printed 224) | http://www.presidency.ucsb.edu/ws/?pid=12332 | See “Proclamation 2667: Policy of the United States with Respect to the Natural Resources of the Subsoil and Sea Bed of the Continental Shelf,” full text at John T. Woolley and Gerhard Peters, The American Presidency Project, “Proclamation 2668: Policy of the United States with Respect to Coastal Fisheries in Certain Areas of the High Seas,” full text at John T. Woolley and Gerhard Peters, The American Presidency Project |
| PDF 241 (printed 224) | http://www.presidency.ucsb.edu/ws/?pid=12332 | See “Proclamation 2667: Policy of the United States with Respect to the Natural Resources of the Subsoil and Sea Bed of the Continental Shelf,” full text at John T. Woolley and Gerhard Peters, The American Presidency Project, “Proclamation 2668: Policy of the United States with Respect to Coastal Fisheries in Certain Areas of the High Seas,” full text at John T. Woolley and Gerhard Peters, The American Presidency Project |
| PDF 242 (printed 225) | https://treaties.un.org/doc/Publication/UNTS/Volume%201006/v1006.pdf | Gobiernos de Chile, Ecuador, y Perú, Declaración conjunta relativa a los problemas de la pesquería en el Pacífico Sur, 8/18/1952, U.N. treaty no. 14757; Declaración sobre la Zona Marítima, 8/18/1952, U.N. treaty no. 14758 (1976) |
| PDF 242 (printed 225) | https://treaties.un.org/doc/Publication/UNTS/Volume%201006/v1006.pdf | Gobiernos de Chile, Ecuador, y Perú, Organación de la Comisión Permanente de la Conferencia sobre Explotación y Conservación de las Riquezas Marítimas del Pacífico Sur, U.N. treaty no. 14759 (1976) |
| PDF 242 (printed 225) | http://gondolin.ucsd.edu/sio/ceo-sdhsoh/OH_felando.html | August John Felando, interview by Robert G. Wright, San Diego Historical Society Oral History Program, September 9, 1995 |
| PDF 242 (printed 225) | http://www.time.com/time/magazine/article/0,9171,874707,00.html | “Corporations: Tuna Turnaround,” Time, January 18, 1963 |
| PDF 243 (printed 226) | http://www.cpc.noaa.gov/products/analysis_monitoring/ensostuff/ensoyears.shtml | The 1957–58 El Niño event is rated “Strong” according to its Oceanic Niño Index (ONI) value of 1.7 at its peak; see NOAA National Weather Service Climate Prediction Center, Cold and Warm Episodes by Season (1950–2016), (updated November 4, 2015). |
| PDF 243 (printed 226) | https://www.govinfo.gov/content/pkg/STATUTE-80/pdf/STATUTE-80-Pg908.pdf | Act to establish a contiguous fishery zone beyond the territorial sea of the United States, S. 2218, 89th Cong. 2nd Sess. (1966) |
| PDF 244 (printed 227) | http://legcounsel.house.gov/Comps/Fishermen's%20Protective%20Act%20Of%201967.pdf | Fishermen’s Protective Act of 1967, H.R. Rep. No. 625, 90th Cong., 1st Sess. (1967) |
| PDF 244 (printed 227) | https://www.congress.gov/94/statute/STATUTE-90/STATUTE-90-Pg331.pdf | **still the URL: no words around the URL in its sentence; a person must write the description** |
| PDF 244 (printed 227) | http://www.un.org/Depts/los/convention_agreements/texts/unclos/UNCLOS-TOC.htm | United Nations Convention on the Law of the Sea, December 10, 1982 |
| PDF 245 (printed 228) | https://www.un.org/ga/search/view_doc.asp?symbol=A/CONF.164/37&Lang=E | United Nations, Agreement relating to the Conservation and Management of Straddling Fish Stocks and Highly Migratory Fish Stocks, September 8, 1995 |
| PDF 245 (printed 228) | https://www.un.org/Depts/los/reference_files/chronological_lists_of_ratifications.htm#The%20United%20Nations%20Convention%20on%20the%20Law%20of%20the%20Sea | United Nations, “Chronological Lists of Ratifications of, Accessions and Successions to the Convention and the Related Agreements,” updated September 3, 2020 |
| PDF 256 (printed 239) | http://www.environment.gov.au/cgi-bin/sprat/public/publicspecies.pl?taxon_id=863 | “Gallinago hardwickii—Latham’s Snipe, Japanese Snipe,” Department of Environment, Australian Government, (accessed January 13, 2016). |
| PDF 289 (printed 272) | http://www.youtube.com/watch?v=ps8J6a7g_BA | Anna Lowenhaupt Tsing, “A Feminist Approach to the Anthropocene: Earth Stalked by Man,” Helen Pond McIntyre ’48 Lecture, New York, Barnard College, December 18, 2015, (accessed February 26, 2021). |
| PDF 289 (printed 272) | https://wp.me/p16RPC-1gw | For example, Mark Whitehead, Environmental Transformations: A Geography of the Anthropocene (New York: Routledge, 2014); Bruce Braun, Mat Coleman, Mary Thomas, and Kathryn Yusoff, “Grounding the Anthropocene: Sites, Subjects, Struggles in the Bakken Oil Fields: A Report from an Antipode Foundation International Workshop,” Antipode (November 3, 2015), (accessed February 26, 2021). |
| PDF 290 (printed 273) | https://doi.org/10.4226/94/58b65c70bc372 | Melita Keywood, Kathryn Emmerson, and Mark Hibberd, “Climate: Australia’s Emissions in Context,” Australia: State of the Environment 2016, Australian Government Department of the Environment and Energy, Canberra |
| PDF 290 (printed 273) | http://www.sprep.org/attachments/VirLib/New_Caledonia/Lifou_Declaration_2015.pdf | Lifou Declaration: Paris 2015: Save Oceania!, 3rd Oceania 21 Summit, New Caledonia, April 30, 2015, (accessed February 26, 2021). |
| PDF 290 (printed 273) | https://world.350.org/pacificwarriors/the-pacific-warrior-journey/ | “The Pacific Warrior Journey,” The Pacific Climate Warriors, (accessed February 26, 2021). |
| PDF 290 (printed 273) | https://www.abc.net.au/news/2020-12-11/torres-strait-islander-complaint-against-climate-change-inaction/12972926 | Marian Faa, “Torres Strait Islander Complaint against Climate Change Inaction Wins Backing of UN Legal Experts,” ABC Pacific Beat, December 11, 2020, (accessed February 26, 2021). |
| PDF 291 (printed 274) | https://doi.org/10.1126/science.aad2622 | Waters et al. “The Anthropocene Is Functionally and Stratigraphically Distinct from the Holocene,”. |
| PDF 293 (printed 276) | http://forestindustries.eu/de/content/interview-tuvalu-climate-negotiator-ian-fry | Ben Block, “Interview with Tuvalu Climate Negotiator Ian Fry,” Worldwatch Institute, 2013, (accessed February 26, 2021). |
| PDF 293 (printed 276) | https://www.abc.net.au/news/2014-10-13/coal-is-good-for-humanity-pm-tony-abbott-says/5810244 | “Coal ‘Good for Humanity,’ Prime Minister Tony Abbott Says at $3.9b Queensland Mine Opening,” ABC News, October 13, 2014, (accessed February 26, 2021). |
| PDF 293 (printed 276) | http://www.theguardian.com/environment/2013/apr/16/australia-climate-change-refugee-status | Bernard Lagan, “Australia Urged to Prepare for Influx of People Displaced by Climate Change,” Guardian, April 16, 2013, (accessed February 26, 2021). |
| PDF 293 (printed 276) | http://www.bbc.com/news/world-asia-34674374 | Tim McDonald, “The Man Who Would Be the World’s First Climate Change Refugee,” BBC News, November 5, 2015, (accessed February 26, 2021). |
| PDF 294 (printed 277) | https://technosphere-magazine.hkw.de/p/1-The-Phosphorus-Apparatus-czfdPRXcpUj4nxj8aQQ1GZ | See also Zachary Caple and Gregory T. Cushman, “The Phosphorus Apparatus,” Technosphere Magazine (2016) |
| PDF 294 (printed 277) | http://www.psmag.com/books-and-culture/battlefield-earth-can-anyone-stop-man-will-try-just-anything-fix-climate-78957 | Bruce Falconer, “Can Anyone Stop the Man Who Will Try Just about Anything to Put an End to Climate Change?” Pacific Standard (January 16, 2018), (accessed February 26, 2021). |
| PDF 294 (printed 277) | http://www.scientificamerican.com/article/questions-and-answers-with-rogue-geoengineer-carbon-entrepreneur-russ-george/ | David Biello, “Pacific Ocean Hacker Speaks Out,” Scientific American, October 24, 2012, (accessed February 26, 2021); Martin Lukacs, “World’s Biggest Geoengineering Experiment ‘Violates’ UN Rules,” Guardian, October 15, 2012, (accessed 26 February 2021). |
| PDF 294 (printed 277) | http://www.theguardian.com/environment/2012/oct/15/pacific-iron-fertilisation-geoengineering | David Biello, “Pacific Ocean Hacker Speaks Out,” Scientific American, October 24, 2012, (accessed February 26, 2021); Martin Lukacs, “World’s Biggest Geoengineering Experiment ‘Violates’ UN Rules,” Guardian, October 15, 2012, (accessed 26 February 2021). |
| PDF 294 (printed 277) | http://russgeorge.net | Russ George, “Living Outside the Box,” Russ George, 2021, (accessed February 26, 2021). |
| PDF 294 (printed 277) | https://cop23.com.fj/incoming-cop23-president-launches-partnership-days-fiji/ | “Incoming COP23 President Launches Partnership Days in Fiji,” UN Climate Change Conference: COP23, October 16, 2017, (accessed February 26, 2021). |
| PDF 295 (printed 278) | https://www.climatecouncil.org.au/resources/air-quality/ | Climate Council, “Air Quality: What You Need to Know,” Climate Council, January 14, 2020, (accessed February 26, 2021). |
| PDF 295 (printed 278) | https://theconversation.com/1-in-10-children-affected-by-bushfires-is-indigenous-weve-been-ignoring-them-for-too-long-135212 | Bhiamie Williamson, Francis Markham, and Jessica K. Weir, “1 in 10 Children Affected by the Bushfires Is Indigenous: We’ve Been Ignoring Them for Too Long,” The Conversation (Australia), April 2, 2020, (accessed March 1, 2021). |

### 11. Links That Say Their Printed Text Again (6,088)

These links have printed text, but the file gave them the alt text "link object", which a screen reader would have said instead. It was taken away, so the printed text is read: PDF 55–58 (printed 38–41), PDF 64–78 (printed 47–61), PDF 83 (printed 66), PDF 85–87 (printed 68–70), PDF 89–97 (printed 72–80), PDF 102–112 (printed 85–95), PDF 117–125 (printed 100–108), PDF 127–130 (printed 110–113), PDF 134 (printed 117), PDF 136–149 (printed 119–132), PDF 152–167 (printed 135–150), PDF 172–181 (printed 155–164), PDF 185–197 (printed 168–180), PDF 200–209 (printed 183–192), PDF 211–212 (printed 194–195), PDF 214–220 (printed 197–203), PDF 222–254 (printed 205–237), PDF 256 (printed 239), PDF 258–270 (printed 241–253), PDF 274–291 (printed 257–274), PDF 293–295 (printed 276–278), PDF 302–315 (printed 285–298).

### 12. Link Alt Texts Taken Away (148)

A screen reader would have said these alt texts instead of the link's printed words, and each said less than the words do. They were taken away, so the printed words are read. The pages look the same.

- "1" on 140 links: PDF 8–10 (printed vii–ix), PDF 14 (printed xiii), PDF 18–21 (printed 1–4), PDF 23 (printed 6), PDF 28 (printed 11), PDF 30 (printed 13), PDF 32–42 (printed 15–25), PDF 47–49 (printed 30–32), PDF 51–55 (printed 34–38), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 121 (printed 104), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257), PDF 296 (printed 279), PDF 302 (printed 285). It was a number alone, and the link's printed words say more.
- "http" on 6 links: PDF 5 (printed iv), PDF 43–44 (printed 26–27). It was only the start of a web address.
- "www" on 2 links: PDF 43 (printed 26), PDF 46 (printed 29). It was only the start of a web address.

### 13. Tag-tree Index Entries Cleared (43)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed.

- ParentTree, PDF 3 (printed ii): MCID 9 (Artifact)
- ParentTree, PDF 28 (printed 11): MCID 1102 (Artifact)
- ParentTree, PDF 34 (printed 17): MCID 1380 (Artifact)
- ParentTree, PDF 50 (printed 33): MCID 2569 (Artifact)
- ParentTree, PDF 57 (printed 40): MCID 3009 (Artifact)
- ParentTree, PDF 72 (printed 55): MCID 4143 (Artifact)
- ParentTree, PDF 75 (printed 58): MCID 4363 (Artifact)
- ParentTree, PDF 89 (printed 72): MCID 5296 (Artifact)
- ParentTree, PDF 92 (printed 75): MCID 5545 (Artifact)
- ParentTree, PDF 103 (printed 86): MCID 6478 (Artifact)
- ParentTree, PDF 108 (printed 91): MCID 6845 (Artifact)
- ParentTree, PDF 110 (printed 93): MCID 6920 (Artifact)
- ParentTree, PDF 111 (printed 94): MCID 7030 (Artifact)
- ParentTree, PDF 117 (printed 100): MCID 7475 (Artifact)
- ParentTree, PDF 121 (printed 104): MCID 7817 (Artifact)
- ParentTree, PDF 126 (printed 109): MCID 8154 (Artifact)
- ParentTree, PDF 128 (printed 111): MCID 8303 (Artifact)
- ParentTree, PDF 134 (printed 117): MCID 8763 (Artifact)
- ParentTree, PDF 138 (printed 121): MCID 8966 (Artifact)
- ParentTree, PDF 152 (printed 135): MCID 10032 (Artifact)
- ParentTree, PDF 162 (printed 145): MCID 10721 (Artifact)
- ParentTree, PDF 164 (printed 147): MCID 10857 (Artifact)
- ParentTree, PDF 165 (printed 148): MCID 10878 (Artifact)
- ParentTree, PDF 171 (printed 154): MCID 11407 (Artifact)
- ParentTree, PDF 185 (printed 168): MCID 12539 (Artifact)
- ParentTree, PDF 193 (printed 176): MCID 13279 (Artifact)
- ParentTree, PDF 196 (printed 179): MCID 13435 (Artifact)
- ParentTree, PDF 202 (printed 185): MCID 13975 (Artifact)
- ParentTree, PDF 203 (printed 186): MCID 14016 (Artifact)
- ParentTree, PDF 204 (printed 187): MCID 14082 (Artifact), MCID 14083 (Artifact)
- ParentTree, PDF 210 (printed 193): MCID 14770 (Art), MCID 14774 (Artifact), MCID 14775 (Artifact)
- ParentTree, PDF 211 (printed 194): MCID 14735 (Artifact)
- ParentTree, PDF 226 (printed 209): MCID 15706 (Artifact)
- ParentTree, PDF 246 (printed 229): MCID 17352 (Artifact)
- ParentTree, PDF 248 (printed 231): MCID 17472 (Artifact)
- ParentTree, PDF 258 (printed 241): MCID 18312 (Artifact)
- ParentTree, PDF 274 (printed 257): MCID 19549 (Artifact)
- ParentTree, PDF 316 (printed 299): MCID 1 (H1)
- ParentTree, entries not tied to page content (annotations, forms, or keys nothing uses): key 6754 MCID 33085 (Artifact)
- IDTree: "AD221016-1502-22.3.20263-ADBE-000000000616" (H1)

### 14. Structure Left for a Person

- PDF 149 (printed 132): a link's description is only its URL (https://)
- PDF 197 (printed 180): a link's description is only its URL (https://www.huladaddy.com/catalog)
- PDF 200 (printed 183): a link's description is only its URL (www.greenwellfarms.com/)
- PDF 244 (printed 227): a link's description is only its URL (https://www)

### 15. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 the reading order jumps back up the same column on 1 page. Listen through them with a screen reader (or the PAC screen-reader preview): PDF 211 (printed 194) (2 jumps)
- 1.3.2 2 sections read away from their printed place, as in the original (this run did not move them). Listen through each where it is read, or move it to its printed place in "Review again" or in the PDF's tags:
  - PDF 210–211 (printed 193–194): Story "(Continued)", read after PDF 317 (printed 300)
  - PDF 211 (printed 194): Story "Current Use", read after PDF 317 (printed 300)
- 2.4.6 PDF 26 (printed 9): the heading "NOTES" twice in a row
- 2.4.6 PDF 223 (printed 206): the heading "NOTES" twice in a row
- 2.4.6 PDF 239 (printed 222): the heading "NOTES" twice in a row
- 2.4.6 PDF 255 (printed 238): the heading "NOTES" twice in a row
- 2.4.6 PDF 270 (printed 253): the heading "NOTES" twice in a row
- 2.4.6 PDF 288 (printed 271): the heading "NOTES" twice in a row

### 16. Text Contrast

Low-contrast text is hard to read for people with low vision. Each text style is listed once, with the lowest contrast first. WCAG 2.1 AA requires at least 4.5 to 1, or 3 to 1 for large text (18 pt, or 14 pt in bold). The pipeline does not change the colors of a published book, so this list is for information and does not affect "Ready to Ship?"

**Below the Limit**

- Headings and bold text, gray on white: 3.85 to 1, requires 4.5 to 1. For example "INTRODUCTION". PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257).

**Not Measured**

- Text inside pictures and in form fields is not measured. PDF 1 (printed Cover), PDF 11–12 (printed x–xi) are only pictures. PDF 31 (printed 14), PDF 88 (printed 71), PDF 213 (printed 196), PDF 221 (printed 204) are mostly pictures; only their printed text was measured.

### 17. Deferred by the AI

- **Tag the titles of the preface, introduction, chapters, contributor notes and index as level 2 headings, then check the bookmarks. The map title page should be checked for the same.**: These titles could not be identified for tagging. Section headings were set to level 3 to sit beneath them, so the outline is incomplete until they are added. [PDF 10 (printed ix), PDF 14 (printed xiii), PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257), PDF 296 (printed 279), PDF 302 (printed 285)]
- **Structure the contents pages as a table of contents.**: The contents entries could not be identified as separate entries for restructuring. [PDF 8 (printed vii), PDF 9 (printed viii)]
- **Check the reading order of Table 11.1 where it continues onto the second page. The continuation label and repeated column headings should be read with the table or hidden as repeats.**: This material appears to be read separately from the table, after the index. [PDF 210 (printed 193), PDF 211 (printed 194)]
- **Check words that are read with a space inside them, such as “Mi grant”, “Eu ro pean”, “Japa nese” and “eigh teenth”.**: The text layer splits many words, which affects reading aloud and searching. Only the book title and a few series-list titles were given corrected spoken text. [PDF 2–317 (printed i–300)]
- **Confirm which organizations the logos represent. The first logo on the copyright page was described as the Knowledge Unlatched logo, and the logo on the series page still reads only “Logo”.**: No picture of either logo was available to check. [PDF 3 (printed ii), PDF 5 (printed iv)]
- **Check that the coconut palm photograph and its caption are announced separately and correctly.**: The photograph is tagged inside a caption. [PDF 121 (printed 104)]

Reviewer note from the AI: Section headings and the per-chapter NOTES headings are set to level 3. Chapter titles still need level 2 tags. The document language was changed from en-GB to en-US. In Table 11.1, the first row and first column are set as headers.

The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. What was not done is listed under "Deferred by the Pipeline" and "Decisions Not Applied".

### 18. Deferred by the Pipeline

- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it
- Possible page numbers still read as text: 1 line on 1 page: 1 inside the contents, the index or another structure. Each is listed with its page under "Possible Page Numbers Still Read as Text"; not every one is a page number
- Structure to check: contents page not tagged as contents (PDF 8 (printed vii)): the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF

### 19. Decisions Not Applied (1)

Rejected by validation or by the pipeline; nothing was half-applied.

- **Section move** on PDF 1 (printed Cover): the place to move this section to was not found.

### 20. Language Tags

Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.

**Words not tagged (1):** each is printed as one word, but the PDF stores its letters in separate places, so no language tag can cover it. They may be in another language; the list gives their pages.
"Süsserott" (PDF 126 (printed 109))

## What Was Changed

| Change | Count |
|---|---:|
| document: second Document root merged | 1 |
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| document: empty AcroForm removed | 1 |
| heading: RoleMap level | 1 |
| heading: a label or subtitle joined to its title | 1 |
| retype → H1 | 1 |
| retype → H2 | 2 |
| retype → H3 | 47 |
| table: header cells marked (work order) | 14 |
| table: cells wrongly tagged as headers set back to data cells | 5 |
| figure: alt text | 34 |
| list: built | 1 |
| notes: Note with /ID | 1013 |
| links: /Contents set | 6486 |
| links: joined existing Link | 6486 |
| links: URL-only description replaced by the sentence around it | 63 |
| links: URL-only description replaced by the rest of its entry | 2 |
| links: the same description for the rest of an address on another line | 48 |
| order: figure moved to its page | 1 |
| spoken text: placed on the corrected words | 7 |
| split words: word joined inside a line (spoken text) | 2651 |
| hyphens: word joined across a line end (spoken text) | 982 |
| back matter: index wrapped in Index | 1 |
| tag text: the publisher's NUL character at its end removed | 9 |
| link: placeholder alt text taken away | 6088 |
| link: alt text that said less than the printed words taken away | 148 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 42 |
| tag tree index: entries pointing outside the tree removed (IDTree) | 1 |

Line-end hyphens (checklist 3.3): 982 of 1,132 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 150 are left as printed (85 keep their hyphen; 21 can't be told by the word list or the book; 15 sit at a page or column break, or have something between the halves; 19 have a half cut short by a space inside the word; 10 were refused by a check).

Words split inside a line: 2,651 of 2,711 words drawn with a space inside them (2,710 with a space that the publisher marked, 42 of them also with one that takes no room on the page, 1 with only such a space) are given their whole spelling as spoken text, so a screen reader reads them whole (1,017 are hyphenated compounds such as "thirty- one", read with the hyphen); 60 are left as printed (6 are covered by a line-end pair or a heading's spoken text; 35 have their pieces under different tags or apart in the content; 8 are untagged or rotated text; 11 were refused by a check). 3,801 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `migrant_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `migrant_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
