# Remediation Review: migrant.pdf

Result: `migrant_remediated.pdf`

321 pages · run December 14, 2026, at 1:38 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v15 (2c6e84762aa863a6) · AI cost $0.279 ($0.0009 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 3.1s · audit 41.3s · reuse saved reply 1.5s · apply 92.2s · verify 75.4s · total 213.5s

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
**Needs a person:** 12 (8 deferred by the AI · 0 deferred by the executor · 4 CHECK rows)  
**AI decisions:** 56 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 6,486 · note IDs 1,013 · tag-tree index entries 43 · figures moved to their page 20 · link descriptions that were only a URL 5 · Document root 1 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 checks) → 0 after (0 checks) · 0 newly failing

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Figures: none below 150 ppi: 30 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 11 (printed x); 96 ppi on PDF 12 (printed xi); 96 ppi on PDF 29 (printed 12); 96 ppi on PDF 31 (printed 14); 96 ppi on PDF 34 (printed 17); 96 ppi on PDF 50 (printed 33); 96 ppi on PDF 57 (printed 40); 96 ppi on PDF 72 (printed 55); 96 ppi on PDF 75 (printed 58); 96 ppi on PDF 78 (printed 61); 96 ppi on PDF 88 (printed 71); 96 ppi on PDF 89 (printed 72); 96 ppi on PDF 92 (printed 75); 96 ppi on PDF 108 (printed 91); 96 ppi on PDF 110 (printed 93); 96 ppi on PDF 111 (printed 94); 96 ppi on PDF 121 (printed 104); 96 ppi on PDF 126 (printed 109); 96 ppi on PDF 128 (printed 111); 96 ppi on PDF 135 (printed 118); and 10 more · a person puts in a sharper copy by hand, where one exists | 20 pages, PDF 11 (printed x) to PDF 135 (printed 118) | [Automated Checks](#automated-checks) |
| Every caption grouped with its figure: PDF 31 (printed 14) (caption inside Div), PDF 121 (printed 104) (caption inside Div), PDF 126 (printed 109) (caption inside Div), PDF 126 (printed 109) (caption inside Div), PDF 126 (printed 109) (caption inside Div), PDF 213 (printed 196) (caption inside Div), PDF 221 (printed 204) (caption inside Div) | 5 pages, PDF 31 (printed 14) to PDF 221 (printed 204) | [§9](#9-structure-left-for-a-person) |
| Reading order jumps back up a column (7 jumps) | PDF 210 (printed 193), PDF 211 (printed 194) | [§10](#10-wcag-checks-verapdf-does-not-make) |
| Headings: none empty, very long or repeated in a row (2.4.6): 0 empty · 0 long · 6 repeated | see §10 | [§10](#10-wcag-checks-verapdf-does-not-make) |
| Chapter titles, the Preface title, "About the Contributors" and "Index" are not found as heading elements. C… | 19 pages, PDF 14 (printed xiii) to PDF 302 (printed 285) | [§11](#11-deferred-by-the-ai) |
| … and 7 more | | §11 |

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
| Figures: none below 150 ppi | **CHECK** | 30 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 11 (printed x); 96 ppi on PDF 12 (printed xi); 96 ppi on PDF 29 (printed 12); 96 ppi on PDF 31 (printed 14); 96 ppi on PDF 34 (printed 17); 96 ppi on PDF 50 (printed 33); 96 ppi on PDF 57 (printed 40); 96 ppi on PDF 72 (printed 55); 96 ppi on PDF 75 (printed 58); 96 ppi on PDF 78 (printed 61); 96 ppi on PDF 88 (printed 71); 96 ppi on PDF 89 (printed 72); 96 ppi on PDF 92 (printed 75); 96 ppi on PDF 108 (printed 91); 96 ppi on PDF 110 (printed 93); 96 ppi on PDF 111 (printed 94); 96 ppi on PDF 121 (printed 104); 96 ppi on PDF 126 (printed 109); 96 ppi on PDF 128 (printed 111); 96 ppi on PDF 135 (printed 118); and 10 more · a person puts in a sharper copy by hand, where one exists |
| Empty tags removed when proven empty | OK | 0 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | **CHECK** | PDF 31 (printed 14) (caption inside Div), PDF 121 (printed 104) (caption inside Div), PDF 126 (printed 109) (caption inside Div), PDF 126 (printed 109) (caption inside Div), PDF 126 (printed 109) (caption inside Div), PDF 213 (printed 196) (caption inside Div), PDF 221 (printed 204) (caption inside Div) |
| No link whose only text is a URL | OK | none |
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
| Executor applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions not applied") |
| Nothing deferred by the executor | **CHECK** | 1 deferred (listed under "Deferred by the executor") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without ToUnicode |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 247 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Migrant Ecologies: Environmental Histories of the Pacific World" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 checks) → after: 0 WCAG rules failed (0 checks) |
| veraPDF: no rule newly failing or failing more often | OK | 0 fixed · 0 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 35 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | **CHECK** | 2 of 248 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 3 already in the original, of 62 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Migrant Ecologies: Environmental Histories of the Pacific World" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | **CHECK** | 0 empty · 0 long · 6 repeated |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (35)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | COVER\x00 | Book cover of Migrant Ecologies: Environmental Histories of the Pacific World, edited by James Beattie, Ryan Tucker Jones, and Edward Dallam Melillo. A pale panel on the left holds a few small dark, curved boat-like shapes. A strip of muted painted landscape panels runs down the right edge. A teal band across the middle carries the title, subtitle and editors' names. |
| PDF 3 (printed ii) | Logo | Perspectives on the Global Past series logo |
| PDF 5 (printed iv) | Logo\x00 | Knowledge Unlatched logo |
| PDF 5 (printed iv) | Creative Commons logo\x00 | Creative Commons Attribution-NonCommercial-NoDerivatives (CC BY-NC-ND) license logo |
| PDF 11 (printed x) | Map of Pacific Ocean | Map of the Pacific World, western half, by Geoffrey Wallace. A globe-style view centered on the Pacific shows Russia, China, Japan, Southeast Asia, Indonesia, Australia, New Zealand and island groups such as Micronesia, Melanesia and Samoa. The map has latitude and longitude lines and an abbreviation key for Caribbean and Latin American countries. It continues on the facing page. |
| PDF 12 (printed xi) | Map of Pacific Ocean | Map of the Pacific World, eastern half, by Geoffrey Wallace. It shows Alaska, Canada, the United States, Mexico, Central America and South America, plus Hawaiʻi, French Polynesia, the Galápagos, Easter Island, Pitcairn, the South Pacific and Southern oceans and Antarctica. A small inset world map shows the map projection. |
| PDF 29 (printed 12) | Map of Fukushima Radioisotopes and migratory species | Infographic map of the North Pacific titled “Fukushima radioisotopes can track the routes and rates of migratory species.” Arrows show juvenile bluefin tuna born in 2011 feeding in Japanese waters contaminated with cesium-134 from the Dai-ichi nuclear plant, then migrating across the Pacific to the California coast. Bluefin born before the disaster did not have elevated cesium-134. Yellowfin tuna, which do not migrate and feed near Japan, did not contain it. |
| PDF 31 (printed 14) | Energy Distribution Tsunami | NOAA map of the Pacific showing maximum wave amplitudes of the Japan (Tohoku) tsunami of March 11, 2011. Energy radiates outward from Japan, mostly east and southeast across the ocean toward the Americas, Hawaiʻi and Pago Pago. Triangle markers show monitoring stations, and a color scale gives wave height in centimeters. |
| PDF 34 (printed 17) | Sooty Shearwater Migrations | Map of the Pacific Ocean overlaid with the white tracks of three sooty shearwaters. The birds fly in great loops between New Zealand and the North Pacific (Japan, the Aleutians, Alaska and California), passing near South America on the way. |
| PDF 50 (printed 33) | Map of Tuna Diaspora | Map of Pacific Ocean diasporas. Lines and symbols mark Polynesian triangles and outposts (c. 1000–1500 C.E.), sweet potato dispersals before 1700, breadfruit encounters (1789–1889), the spread of salmon, furs, sugar and labor between the Northwest Coast, Hawaiʻi, San Francisco and Guangzhou (1786–1893), and global tuna fisheries, canneries and consumers (1954–2015). Places labeled include Hawaiʻi, Rapa Nui, Aotearoa, Samoa, Fiji, Tonga, Pago Pago and Tahiti. |
| PDF 57 (printed 40) | Photo of shipping container | Black-and-white photograph of shipping containers stacked several high on a quay at Pago Pago Harbor, American Samoa, with a green hill behind. |
| PDF 72 (printed 55) | Railway Image | Nineteenth-century engraving titled “Across the Continent: The snow sheds on the Central Pacific Railroad in the Sierra Nevada Mountains.” A steam train emerges from a snow shed and tunnel in a forested mountain valley while workers in the foreground wave their hats. |
| PDF 75 (printed 58) | Dairy Farm on Aurora Road | Historic photograph of a rural dairy factory in New Zealand. Horse-drawn carts loaded with milk cans stand beside a long wooden building on cleared, rough ground, with another building and a few people in the background. |
| PDF 78 (printed 61) | Chew Chong and Family | Formal studio portrait, c. 1903, of Chew Chong seated at the center with members of his family. Eight people in late-nineteenth-century dress pose against a painted backdrop. |
| PDF 88 (printed 71) | Map of California | Map of California from Oregon to Mexico showing missions, forts (presidios) and towns (pueblos) between 1769 and 1844. Labeled Native tribal territories such as Pomo, Miwok, Yokuts, Chumash and Tongva (Gabrielino) are shown across the state, with a scale bar and north arrow. |
| PDF 89 (printed 72) | Vista del Presidio | Drawing by José Cardero (1791–1792) of the Presidio of Monterey: a walled compound of low buildings on a plain, with small figures working in the fields in the foreground and ships on the sea beyond. |
| PDF 92 (printed 75) | Cattle Roundup | Pen and ink drawing by Emanuel Wyttenbach of a rodeo in front of a California mission. A mounted vaquero drives sheep in the foreground while cattle and horsemen stampede past the long mission building with its bell gable. |
| PDF 108 (printed 91) | Stoveboat Smashed | Painting by Charles Sidney Raleigh (1877) of a whale's tail smashing a whaleboat. Oars and men are flung into the air above rough seas, with a sailing ship in the distance. |
| PDF 110 (printed 93) | Portrait of Amos Haskins | Nineteenth-century daguerreotype portrait of Captain Amos Haskins, a Wampanoag man, wearing a dark jacket and white cravat with his hands in his pockets, in an ornate frame. |
| PDF 111 (printed 94) | Depiction of American whalemen in Japan | Japanese scroll painting by Usui Shozo of three American whalemen in Japan. One holds a telescope, one raises his hat and one stands with his hand on his hip, beside the rigging of a ship. Columns of Japanese text surround them. |
| PDF 121 (printed 104) | Cocospalme | Black-and-white photograph from 1900 looking up at a coconut palm, with a cluster of nuts below the spreading fronds. |
| PDF 126 (printed 109) | Fruit-Bearing Coconut Tree | Black-and-white photograph of a fruit-bearing coconut palm (Cocos nucifera) in Samoa, c. 1900. A man climbs the trunk, cut fronds lie on the ground, and other palms stand behind. |
| PDF 128 (printed 111) | Map of DHPG Plantation in Mulifanua | Historic map of the DHPG plantation at Mulifanua, Samoa, 1900, showing two sheets (Le Utu Sao Vaa, and Fagalepolu and Fatuosofia). The land is divided into long, numbered plots, with shaded areas and a legend at the top. |
| PDF 135 (printed 118) | Rongo, the Maori god of kumara | Black-and-white photograph of a rough carved stone said to represent Rongo, the Māori god of kumara and cultivated plants. A face with spiral-patterned eyes is carved into the stone, which rests on a wooden surface. |
| PDF 138 (printed 121) | Engraving Depicting Confiscation and Destruction of Idol Gods | Engraving of missionaries seated before a mission house on Rarotonga as islanders carry out and lay down wooden idols. Palm trees and mountains rise behind. The caption beneath reads “And the idols he shall utterly abolish.”—Isaiah ii. 18. |
| PDF 162 (printed 145) | Man with a Horse | Photograph of Edwin Dun in riding clothes standing in a field and holding the bridle of a saddled dark horse imported from the United States, in Hokkaido in 1878. |
| PDF 164 (printed 147) | Stacks of Lumber | Photograph of the Ōji paper manufacturing company in Tomakomai in the 1900s. Large factory buildings and two smokestacks stand behind stacks of cut logs in the foreground. |
| PDF 165 (printed 148) | Ainu Men in Cano | Early modern ink painting of three Ainu men paddling a wooden canoe with fish in it, with a line of Japanese inscription at the right. |
| PDF 193 (printed 176) | Ka Nupepa Kuokoa | Masthead of the Hawaiian-language newspaper Ka Nupepa Kuokoa, Honolulu, January 7, 1871 (Buke X, Helu 1), in ornate decorative lettering with an ornamental border and a banner reading “Ke Kilohana Pookela no ka Lahui Hawaii.” |
| PDF 196 (printed 179) | Growing Kona Coffee | Close-up photograph of a farmer's cupped hands holding freshly picked Kona coffee cherries above a bucket full of more cherries. |
| PDF 203 (printed 186) | Maunalua 1915 | Black-and-white photograph taken in 1915 from the slope of Kohelepelepe, looking over the Maunalua landscape. A broad shallow bay lies between dry ridges, with utility poles in the foreground. |
| PDF 213 (printed 196) | Endonyms | Map of the endonyms of Maunalua, Oʻahu, and a theoretical landscape of the area. A shaded relief map of the coast from Makapuʻu to Keawaiʻili marks Hawaiian place names, valleys, springs, fishing ponds, fishing shrines (koʻa), heiau and wetlands. An inset map of Oʻahu shows the mapped area. |
| PDF 221 (printed 204) | Exonyms | Map of the exonyms of Hawaiʻi Kai and the current landscape. A shaded relief map of the coast shows English-language names such as Koko Marina, Koko Head, Koko Crater, Sandy Beach, Cockroach Cove, Toilet Bowl, Witches Brew, China Walls and Spitting Caves. An inset map of Oʻahu shows the mapped area. |
| PDF 248 (printed 231) | Drawing of two snipes (birds) | Nineteenth-century lithograph of two long-billed wading birds standing near reeds at the water's edge: a Latham's snipe on the left and an Australian painted snipe on the right. |
| PDF 316 (printed 299) | Logo | Perspectives on the Global Past series logo |

### 2. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| TPT | H1 | RoleMap | 1 |
| FMH | H2 | RoleMap | 1 |
| ENH | H3 | RoleMap | 17 |
| H1 | H3 | retype (standard tag) | 48 |

Merged: `TPST` into the prev `TPT`

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 4 (printed iii) | Migrant Ecologies Environmental Histories of the Pacific World |

### 3. Elements Retyped by the AI (1)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 316 (printed 299) | Perspectives on the Global Past | H1 | H2 |

### 4. Lists and Tables

- Header cells marked by the AI on PDF 210 (printed 193): 1 header row(s), 0 header column(s), 0 cells changed to header cells; 5 false header cell(s) set back to data. Check they are the real headers.

Tables kept as tables (1): check header cells and reading order.

- PDF 210 (printed 193): 15 rows × 11 columns, 11 header cells. "Endonym (meaning) | | Last | | Traditional Use | | Exonym | | First | | Current Use"

### 5. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 29 (printed 12) moved to read with its page (it read after PDF 50 (printed 33); now after PDF 28 (printed 11))
- Figure on PDF 50 (printed 33) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 51 (printed 34))
- Figure on PDF 57 (printed 40) moved to read with its page (it read after PDF 72 (printed 55); now after PDF 58 (printed 41))
- Figure on PDF 72 (printed 55) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 72 (printed 55))
- Figure on PDF 75 (printed 58) moved to read with its page (it read after PDF 89 (printed 72); now after PDF 76 (printed 59))
- Figure on PDF 78 (printed 61) moved to read with its page (it read after PDF 89 (printed 72); now after PDF 79 (printed 62))
- Figure on PDF 88 (printed 71) moved to read with its page (it read after PDF 108 (printed 91); now after PDF 87 (printed 70))
- Figure on PDF 89 (printed 72) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 89 (printed 72))
- Figure on PDF 92 (printed 75) moved to read with its page (it read after PDF 108 (printed 91); now after PDF 93 (printed 76))
- Figure on PDF 108 (printed 91) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 109 (printed 92))
- Figure on PDF 111 (printed 94) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 111 (printed 94))
- Figure on PDF 128 (printed 111) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 129 (printed 112))
- Figure on PDF 135 (printed 118) moved to read with its page (it read after PDF 193 (printed 176); now after PDF 134 (printed 117))
- Figure on PDF 138 (printed 121) moved to read with its page (it read after PDF 193 (printed 176); now after PDF 139 (printed 122))
- Figure on PDF 162 (printed 145) moved to read with its page (it read after PDF 193 (printed 176); now after PDF 163 (printed 146))
- Figure on PDF 164 (printed 147) moved to read with its page (it read after PDF 193 (printed 176); now after PDF 165 (printed 148))
- Figure on PDF 165 (printed 148) moved to read with its page (it read after PDF 193 (printed 176); now after PDF 166 (printed 149))
- Figure on PDF 193 (printed 176) moved to read with its page (it read after PDF 317 (printed 300); now after PDF 194 (printed 177))
- Figure on PDF 196 (printed 179) moved to read with its page (it read after PDF 300 (printed 283); now after PDF 197 (printed 180))
- Figure on PDF 203 (printed 186) moved to read with its page (it read after PDF 300 (printed 283); now after PDF 204 (printed 187))

### 6. Spoken Text (ActualText) Checked Against the Print (1 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 4 (printed iii): printed "Mi grant Ecologies Environmental Histories of the Pacific World" → spoken "Migrant Ecologies Environmental Histories of the Pacific World". Applied to “Mi grant Ecologies” only.

### 7. Links Whose Description Was Only a URL (5)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | http://www.knowledgeunlatched.org | More information about the initiative and links to the open-access version can be found at. |
| PDF 5 (printed iv) | https://lccn.loc.gov/2022026302 | Classifcation: LCC GF798.M53 2022 (print) | LCC GF798 (ebook) | DDC 304.209164—dc23/eng20220922 LC record available at LC ebook record available at An electronic version of this book is freely available, thanks to the support of libraries working with Knowledge Unlatched. |
| PDF 5 (printed iv) | https://lccn.loc.gov/2022026303 | Classifcation: LCC GF798.M53 2022 (print) | LCC GF798 (ebook) | DDC 304.209164—dc23/eng20220922 LC record available at LC ebook record available at An electronic version of this book is freely available, thanks to the support of libraries working with Knowledge Unlatched. |
| PDF 44 (printed 27) | https://doi.org/10.1098/rsbl.2015.0071 | Lee, “A Grey Whale Breaks the Rec ord for Longest Mammal Migration,” National Geographic, April 14, 2015; Bruce Mate et al. “Critically Endangered Western Gray Whales Migrate to the Eastern North Pacific,” Biology Letters 11, no. 4 (April 2015),25. |
| PDF 240 (printed 223) | https://doi.org/10.1641/b570707 | Spalding et al. “Marine Ecoregions of the World: A Bioregionalization of Coastal and Shelf Areas,” BioScience 57, no. 7 (2007): Box 1,10. |

### 8. Tag-tree Index Entries Cleared (43)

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

### 9. Structure Left for a Person

- PDF 31 (printed 14): a caption is not grouped with a figure (it sits inside Div)
- PDF 121 (printed 104): a caption is not grouped with a figure (it sits inside Div)
- PDF 126 (printed 109): a caption is not grouped with a figure (it sits inside Div)
- PDF 126 (printed 109): a caption is not grouped with a figure (it sits inside Div)
- PDF 126 (printed 109): a caption is not grouped with a figure (it sits inside Div)
- PDF 213 (printed 196): a caption is not grouped with a figure (it sits inside Div)
- PDF 221 (printed 204): a caption is not grouped with a figure (it sits inside Div)

### 10. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 the reading order jumps back up the same column on 2 pages. Listen through them with a screen reader (or the PAC screen-reader preview): PDF 210 (printed 193) (3 jumps), PDF 211 (printed 194) (4 jumps)
- 1.3.2 3 sections read away from their printed place, as in the original (this run did not move them). Listen through each where it is read, or move it with move_section:
  - PDF 1 (printed Cover): Article, read after PDF 316 (printed 299)
  - PDF 210–211 (printed 193–194): Story "(Continued)", read after PDF 317 (printed 300)
  - PDF 211 (printed 194): Story "Current Use", read after PDF 317 (printed 300)
- 2.4.6 PDF 26 (printed 9): the heading "NOTES" twice in a row
- 2.4.6 PDF 223 (printed 206): the heading "NOTES" twice in a row
- 2.4.6 PDF 239 (printed 222): the heading "NOTES" twice in a row
- 2.4.6 PDF 255 (printed 238): the heading "NOTES" twice in a row
- 2.4.6 PDF 270 (printed 253): the heading "NOTES" twice in a row
- 2.4.6 PDF 288 (printed 271): the heading "NOTES" twice in a row

### 11. Deferred by the AI

- **Chapter titles, the Preface title, "About the Contributors" and "Index" are not found as heading elements. Chapter-opening pages begin with a drop-cap letter and no chapter-title element appears in the digest.**: A person must find or tag each chapter title as H2. Sections are then H3, a level that already fits. I did not guess at elements that aren't in the digest. [PDF 14 (printed xiii), PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257), PDF 297 (printed 280), PDF 302 (printed 285)]
- **The Contents entries on PDF 8–9 (printed vii–viii) are Link elements, with the entry text and page number inside the link. They are not tagged as TOC/TOCI.**: Wrapping Link elements as TOC items is not safe from the digest alone. A person should tag the Contents list. [PDF 8 (printed vii), PDF 9 (printed viii)]
- **Drop caps. The first letter of many chapter-opening paragraphs is missing from the text (e.g. "ompared to the Indian Ocean…", "n 1994, a young environmental historian…"). The letter seems to be a separate Span.**: Reading order and the first word are wrong for a screen reader. I cannot rebuild the text from the digest. [PDF 14 (printed xiii), PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257)]
- **Stray spaces inside words throughout the text ("Mi grant Ecologies", "Rus sia", "c entury", "Eu rope", "pro cess"). The title-page title is fixed with ActualText.**: Screen readers may spell these words out. Fixing them needs the text layer or font encoding to be checked. [PDF 4 (printed iii), PDF 18 (printed 1), PDF 19 (printed 2), PDF 317 (printed 300)]
- **The index text is garbled. Page numbers are separate runs and sometimes missing or out of order ("activism, anti-war, , – 245249252"). IXA entries run together.**: The index cannot be made reliable without checking the page-number runs against the printed index. [PDF 302 (printed 285), PDF 315 (printed 298)]
- **Table 11.1 spans PDF 210–211. It has 11 columns with many empty cells. Its continuation content ("(Continued)", "Current Use", "First") sits in separate Art and Story containers outside the table. The title (TT) and notes (TSN) are plain paragraphs.**: I set one header row. A person should check that the continuation is part of the same table and that the reading order is right. [PDF 210 (printed 193), PDF 211 (printed 194)]
- **The reading order lists the page 210–211 table continuation containers after the index, and the cover figure last in the tree.**: I am not sure how these containers are nested, so I made no move_section. A person should check the order in Acrobat. [PDF 1 (printed Cover), PDF 210 (printed 193), PDF 211 (printed 194)]
- **Logo alt text on PDF 5 (printed iv, obj 1692 0) is a guess. It has no attached image, and I inferred the Knowledge Unlatched logo from the text beside it.**: A person should confirm which logo is printed there. [PDF 5 (printed iv)]

Reviewer note from the AI: Heading scheme. The title (TPT) is H1 and the Contents heading is H2. Section headings (style H1) and the NOTES headings (ENH) are H3, so chapter titles, once tagged, should be H2. The series heading on PDF 316 (printed 299) is retyped to H2. The title and subtitle are merged, with ActualText fixing the stray space in "Mi grant". The four-item numbered list on PDF 158 (printed 141) is tagged as a list. Many figure alt texts were replaced because the publisher's were one- to three-word labels, and the NUL characters in three alts were removed. PDF 7, 13, 17, 301 and 318–321 have no tagged text. They appear to be blank, but I could not confirm that. The "THE", "AND" and "ariki" repeated lines are heading fragments or words, not running heads, so I made no artifact rules.

### 12. Deferred by the Executor

- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it

### 13. Language Tags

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
| heading: RoleMap level | 3 |
| heading: merged into prev | 1 |
| heading: standard tag H1 → H3 (retyped) | 48 |
| retype → H2 | 1 |
| table: header cells marked (work order) | 0 |
| table: cells wrongly tagged as headers set back to data cells | 5 |
| figure: alt text | 35 |
| figure: caption tied (figure moved out of its paragraph) | 35 |
| list: built | 1 |
| notes: Note with /ID | 1013 |
| links: /Contents set | 6486 |
| links: joined existing Link | 6486 |
| links: URL-only description replaced by the sentence around it | 5 |
| order: figure moved to its page | 20 |
| split words: word joined inside a line (spoken text) | 2640 |
| spoken text: placed on the corrected words | 1 |
| hyphens: word joined across a line end (spoken text) | 981 |
| back matter: index wrapped in Index | 1 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 42 |
| tag tree index: entries pointing outside the tree removed (IDTree) | 1 |

Line-end hyphens (checklist 3.3): 981 of 1,132 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 151 are left as printed (85 keep their hyphen; 21 can't be told by the word list or the book; 15 sit at a page or column break, or have something between the halves; 19 have a half cut short by a space inside the word; 11 were refused by a check).

Words split inside a line: 2,640 of 2,710 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole (1,006 are hyphenated compounds such as "thirty- one", read with the hyphen); 70 are left as printed (6 are covered by a line-end pair or a heading's spoken text; 14 sit inside a link or a tag with its own spoken or alt text; 37 have their pieces under different tags or apart in the content; 8 are untagged or rotated text; 5 were refused by a check). 3,801 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `migrant_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. A Fail is recorded with its note and does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `migrant_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
