# Remediation Review: migrant.pdf

Result: `migrant_remediated.pdf`

321 pages · run December 14, 2026, at 4:52 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v16 (ce77f5e441d919e4) · AI cost $0.243 ($0.0008 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 29.6s · audit 143.4s · reuse saved reply 1.6s · apply 258.9s · verify 215.6s · total 649.1s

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
**Needs a person:** 9 (5 deferred by the AI · 0 deferred by the executor · 4 CHECK rows)  
**AI decisions:** 55 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 6,486 · note IDs 1,013 · tag-tree index entries 43 · figures moved to their page 20 · link descriptions that were only a URL 5 · Document root 1 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 checks) → 0 after (0 checks) · 0 newly failing

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 30 figures below 150 ppi, likely to look blurry: 96 ppi on PDF 11 (printed x); 96 ppi on PDF 12 (printed xi); 96 ppi on PDF 29 (printed 12); 96 ppi on PDF 31 (printed 14); 96 ppi on PDF 34 (printed 17); 96 ppi on PDF 50 (printed 33); 96 ppi on PDF 57 (printed 40); 96 ppi on PDF 72 (printed 55); 96 ppi on PDF 75 (printed 58); 96 ppi on PDF 78 (printed 61); 96 ppi on PDF 88 (printed 71); 96 ppi on PDF 89 (printed 72); 96 ppi on PDF 92 (printed 75); 96 ppi on PDF 108 (printed 91); 96 ppi on PDF 110 (printed 93); 96 ppi on PDF 111 (printed 94); 96 ppi on PDF 121 (printed 104); 96 ppi on PDF 126 (printed 109); 96 ppi on PDF 128 (printed 111); 96 ppi on PDF 135 (printed 118); and 10 more· a person puts in a sharper copy by hand, where one exists | 20 pages, PDF 11 (printed x) to PDF 135 (printed 118) | [Automated Checks](#automated-checks) |
| Captions not grouped with their figure: PDF 31 (printed 14), PDF 121 (printed 104), PDF 126 (printed 109): 3 captions, PDF 213 (printed 196), PDF 221 (printed 204) | 5 pages, PDF 31 (printed 14) to PDF 221 (printed 204) | [§9](#9-structure-left-for-a-person) |
| Reading order jumps back up a column (7 jumps) | PDF 210 (printed 193), PDF 211 (printed 194) | [§10](#10-wcag-checks-verapdf-does-not-make) |
| 6 headings repeated in a row: "NOTES" (PDF 26 (printed 9)), "NOTES" (PDF 223 (printed 206)) and 4 more | 6 pages, PDF 26 (printed 9) to PDF 288 (printed 271) | [§10](#10-wcag-checks-verapdf-does-not-make) |
| Chapter and part titles do not appear as headings in the tag structure. Only the section headings inside cha… | 19 pages, PDF 14 (printed xiii) to PDF 302 (printed 285) | [§11](#11-deferred-by-the-ai) |
| … and 4 more | | §11 |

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
| Every caption grouped with its figure | **CHECK** | PDF 31 (printed 14), PDF 121 (printed 104), PDF 126 (printed 109): 3 captions, PDF 213 (printed 196), PDF 221 (printed 204) |
| No link whose only text is a URL | OK | none |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 65 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 35 figures, 0 placeholder |
| Every Note has a unique ID | OK | 1013 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 22 bookmarks |
| Model reply held one work order | OK | one |
| Executor applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions not applied") |
| Nothing deferred by the executor | **CHECK** | 1 deferred (listed under "Deferred by the executor") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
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
| PDF 1 (printed Cover) | COVER\x00 | Book cover of Migrant Ecologies: Environmental Histories of the Pacific World, edited by James Beattie, Ryan Tucker Jones and Edward Dallam Melillo. The title appears on a teal band across an abstract image of pale panels with small dark curved marks and a landscape panel at the right. |
| PDF 3 (printed ii) | Logo | Perspectives on the Global Past series logo |
| PDF 5 (printed iv) | Logo\x00 | Open access logo |
| PDF 5 (printed iv) | Creative Commons logo\x00 | Creative Commons logo: Attribution, NonCommercial, NoDerivatives (CC BY-NC-ND) |
| PDF 11 (printed x) | Map of Pacific Ocean | Left half of a map of the Pacific World, centered on the western and central Pacific. It shows Russia, Mongolia, China, Japan, the Philippines, Indonesia, Australia, New Zealand and island groups such as Micronesia, Fiji, Samoa and Tonga. A key lists country abbreviations used on the map. |
| PDF 12 (printed xi) | Map of Pacific Ocean | Right half of a map of the Pacific World, covering the eastern Pacific and the Americas. It shows Alaska, Canada, the United States, Mexico, Central America, the Caribbean and South America, plus Hawai‘i, French Polynesia, the Galápagos Islands and Easter Island. A small inset shows the map projection. Cartography by Geoffrey Wallace. |
| PDF 29 (printed 12) | Map of Fukushima Radioisotopes and migratory species | Infographic map of the North Pacific, printed sideways, titled 'Fukushima radioisotopes can track the routes and rates of migratory species.' Arrows show juvenile bluefin tuna born in 2011 in Japanese waters contaminated with cesium-134 from the Dai-ichi nuclear plant, then migrating across the Pacific to feed off the California coast. Bluefin born before the disaster had no elevated cesium-134, and yellowfin tuna, which do not migrate from Japan, did not contain it. Silhouettes of a seabird, a turtle and a shark are also shown. |
| PDF 31 (printed 14) | Energy Distribution Tsunami | Map of the Pacific Ocean, printed sideways, showing maximum wave amplitudes from the Tohoku (Japan) tsunami of March 11, 2011, from a NOAA forecast. Energy radiates from Japan across the ocean in beams toward the Americas, Hawai‘i and the South Pacific. Triangles mark measuring stations. |
| PDF 34 (printed 17) | Sooty Shearwater Migrations | Map of the Pacific Ocean with many white tracks showing the migrations of three twenty-first-century sooty shearwaters. The tracks loop between New Zealand in the south and the North Pacific near Japan, Alaska and California. |
| PDF 50 (printed 33) | Map of Tuna Diaspora | Map of the Pacific Ocean showing diasporas. Triangles mark Polynesian outposts around Hawai‘i, Rapa Nui and Aotearoa (New Zealand). A dotted line shows sweet potato dispersal from South America. Breadfruit encounters are marked, and arrows show the spread of salmon, furs, sugar and labor from the Northwest Coast, Hawai‘i, San Francisco and Guangzhou. Fisheries, canneries and consumers of tuna appear in places such as Pago Pago, Samoa, Fiji, Niue and Tonga. |
| PDF 57 (printed 40) | Photo of shipping container | Photograph of stacked shipping containers, some marked Maersk and Cronos, on a paved yard at Pago Pago Harbor, American Samoa, with a green hill behind. |
| PDF 72 (printed 55) | Railway Image | Illustration titled 'Across the Continent', showing a train on the Central Pacific Railroad in the snowy Sierra Nevada mountains, with a snow shed at left and workers cheering beside the track. |
| PDF 75 (printed 58) | Dairy Farm on Aurora Road | Historic photograph of a wooden dairy factory in a cleared landscape, with horse-drawn carts loaded with milk cans in front and several people near a cottage at right. |
| PDF 78 (printed 61) | Chew Chong and Family | Studio portrait of Chew Chong, an elderly man seated in the center, surrounded by his wife, children and grandchildren, c. 1903. |
| PDF 88 (printed 71) | Map of California | Map of California, with parts of Oregon, Nevada, Arizona and Mexico, showing Spanish missions, forts (presidios) and towns (pueblos) between 1769 and 1844. Native tribal territories are labeled, such as Chumash, Miwok, Pomo, Yokuts and Shasta. |
| PDF 89 (printed 72) | Vista del Presidio | Drawing of the Spanish presidio at Monterey, California, in 1791–1792: a walled fort with low buildings on a plain, with people working in the foreground and ships in the bay behind. |
| PDF 92 (printed 75) | Cattle Roundup | Pen-and-ink drawing of a rodeo in front of a long mission building with a bell gable. A mounted man rounds up a herd of cattle and sheep in the foreground. |
| PDF 108 (printed 91) | Stoveboat Smashed | Painting by Charles Sidney Raleigh (1877) of a whale's tail striking two whaleboats, throwing the oars and crew into the air. A sailing ship is in the distance. |
| PDF 110 (printed 93) | Portrait of Amos Haskins | Mid-nineteenth-century daguerreotype portrait of Captain Amos Haskins, a Wampanoag man, in a dark jacket and white cravat, shown half-length in an ornate frame. |
| PDF 111 (printed 94) | Depiction of American whalemen in Japan | Japanese scroll painting by Usui Shozo of three American whalemen in hats and coats standing side by side, with a ship at left and columns of Japanese writing around them. |
| PDF 121 (printed 104) | Cocospalme | Black-and-white photograph looking up at a coconut palm with a cluster of nuts below its crown, from 1900. |
| PDF 126 (printed 109) | Fruit-Bearing Coconut Tree | Historic photograph of a fruit-bearing coconut palm in Samoa, with a man climbing the trunk and fallen fronds at its base. |
| PDF 128 (printed 111) | Map of DHPG Plantation in Mulifanua | Historic map of the German trading company's plantation at Mulifanua, Samoa (1900). It shows long rectangular plots in two sections, 'Le Utu Sao Vaa' and 'Fagalepolu & Fatuosofia', with a legend of land categories. |
| PDF 135 (printed 118) | Rongo, the Maori god of kumara | Photograph of a carved stone head with spiral eyes and a mouth, representing Rongo, the Māori god of kumara and cultivated plants. |
| PDF 138 (printed 121) | Engraving Depicting Confiscation and Destruction of Idol Gods | Engraving of a ceremony in front of a mission house among palm trees and mountains. Islanders and missionaries gather around idol gods laid out on the ground, with a caption quoting Isaiah 2:18. |
| PDF 162 (printed 145) | Man with a Horse | Photograph of Edwin Dun in riding clothes holding a saddled dark horse imported from the United States, in a field with farm buildings behind, Hokkaido, 1878. |
| PDF 164 (printed 147) | Stacks of Lumber | Photograph of the Ōji paper manufacturing company at Tomakomai in the 1900s: factory buildings with tall smokestacks behind large stacks of cut logs. |
| PDF 165 (printed 148) | Ainu Men in Cano | Early modern ink painting of three Ainu men paddling a wooden canoe on a river, with a column of Japanese text at the right. |
| PDF 193 (printed 176) | Ka Nupepa Kuokoa | Masthead of the Hawaiian-language newspaper Ka Nupepa Kuokoa, Honolulu, January 7, 1871, with ornate lettering and the subtitle 'Ke Kilohana Pookela no ka Lahui Hawaii'. |
| PDF 196 (printed 179) | Growing Kona Coffee | Photograph of a woman's hands holding a small handful of red Kona coffee cherries over a bucket filled with more cherries. |
| PDF 203 (printed 186) | Maunalua 1915 | Photograph taken in 1915 from the hill Kohelepelepe, looking over the Maunalua area of O‘ahu: a broad bay with tall poles in the dry foreground. |
| PDF 213 (printed 196) | Endonyms | Map of Maunalua, O‘ahu, printed sideways, showing Hawaiian place names (endonyms) over shaded terrain. It marks valleys, fishing shrines, springs, fishing ponds, heiau, topographical and cultural features and wetlands. An inset locates the mapped area on O‘ahu. |
| PDF 221 (printed 204) | Exonyms | Map of Hawai‘i Kai, O‘ahu, printed sideways, showing English-language place names (exonyms) such as Koko Head, Koko Marina, Sandy Beach, Toilet Bowl, Witches Brew, Spitting Caves and China Walls. An inset locates the mapped area on O‘ahu. |
| PDF 248 (printed 231) | Drawing of two snipes (birds) | Hand-colored illustration of two birds standing by water and reeds: a Latham's snipe at left and an Australian painted snipe at right. |
| PDF 316 (printed 299) | Logo | Perspectives on the Global Past series logo |

### 2. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| FMH | H2 | RoleMap | 1 |
| ENH | H2 | RoleMap | 17 |
| H1 | H2 | retype (standard tag) | 48 |

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 2 (printed i) | Migrant Ecologies |
| PDF 4 (printed iii) | Migrant Ecologies |

### 3. Elements Retyped by the AI (2)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Mi grant Ecologies | TPT | H1 |
| PDF 316 (printed 299) | Perspectives on the Global Past | H1 | P |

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

### 6. Spoken Text (ActualText) Checked Against the Print (2 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 2 (printed i): printed "MI GRANT ECOLOGIES" → spoken "Migrant Ecologies". Applied to “MI GRANT ECOLOGIES” only.
- Accepted, PDF 4 (printed iii): printed "Mi grant Ecologies" → spoken "Migrant Ecologies". Applied to “Mi grant” only.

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

- **Chapter and part titles do not appear as headings in the tag structure. Only the section headings inside chapters, the 'Notes' headings and 'Contents' are tagged as headings.**: A person should tag each chapter title (introduction, chapters 1–15, preface, about the contributors, index) as a second-level heading. The in-chapter section headings are currently second level and would then drop to third level. [PDF 14 (printed xiii), PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257), PDF 296 (printed 279), PDF 302 (printed 285)]
- **Contents entries on the contents pages are tagged as links, not as a contents list.**: The entry structure was not clear enough to convert safely. A person should check the contents structure and its page links. [PDF 8 (printed vii), PDF 9 (printed viii)]
- **Chapter openings use large initial capitals that are split from the first word, so the text reads 'ompared', 'n 1994', 'he above' and similar.**: The first letter is a separate piece of text, so screen readers will say the first words wrongly. [PDF 14 (printed xiii), PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257)]
- **Index entries are garbled: page numbers have separated from their terms, leaving stray commas and dashes ('activism, anti-war, , – 245249252').**: The index text layer needs to be repaired by a person so each term is read with its page numbers. [PDF 302 (printed 285), PDF 315 (printed 298)]
- **Table 11.1 runs over two pages. The '(Continued)' heading, the repeated column heads and some cells are tagged as separate pieces that the reading order places after the index.**: A person must check that the continuation on the second page is read as part of the same table, and that the empty spacer columns do not confuse the cell structure. [PDF 210 (printed 193), PDF 211 (printed 194)]

Reviewer note from the AI: The publisher's H1 style is used for in-chapter section headings, so it is mapped to level 2 to avoid skipping levels. The book title on the title page is the only H1. If chapter titles are later tagged as level 2, change this style to level 3. The repeated-lines hits (THE, AND, ariki) are words in headings, not running heads, so nothing was made an artifact. There are no unowned-content or machine-check findings to act on. Alt text containing stray NUL characters was replaced. The pages with the series logo and the open-access logos have their alt text written from the surrounding text. The text of the first logo on the copyright page could not be checked, since no image was supplied. The language was changed from en-GB to en-US because the book uses American spelling.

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
| heading: RoleMap level | 2 |
| heading: standard tag H1 → H2 (retyped) | 48 |
| retype → H1 | 1 |
| retype → P | 1 |
| table: header cells marked (work order) | 0 |
| table: cells wrongly tagged as headers set back to data cells | 5 |
| figure: alt text | 35 |
| figure: caption tied (figure moved out of its paragraph) | 35 |
| notes: Note with /ID | 1013 |
| links: /Contents set | 6486 |
| links: joined existing Link | 6486 |
| links: URL-only description replaced by the sentence around it | 5 |
| order: figure moved to its page | 20 |
| spoken text: placed on the corrected words | 2 |
| hyphens: word joined across a line end (spoken text) | 981 |
| split words: word joined inside a line (spoken text) | 2639 |
| back matter: index wrapped in Index | 1 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 42 |
| tag tree index: entries pointing outside the tree removed (IDTree) | 1 |

Line-end hyphens (checklist 3.3): 981 of 1,132 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 151 are left as printed (85 keep their hyphen; 21 can't be told by the word list or the book; 15 sit at a page or column break, or have something between the halves; 19 have a half cut short by a space inside the word; 11 were refused by a check).

Words split inside a line: 2,639 of 2,710 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole (1,006 are hyphenated compounds such as "thirty- one", read with the hyphen); 71 are left as printed (6 are covered by a line-end pair or a heading's spoken text; 14 sit inside a link or a tag with its own spoken or alt text; 37 have their pieces under different tags or apart in the content; 8 are untagged or rotated text; 6 were refused by a check). 3,801 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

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
