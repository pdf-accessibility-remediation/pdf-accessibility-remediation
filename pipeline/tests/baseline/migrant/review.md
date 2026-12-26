# Remediation Review: migrant.pdf

Result: `migrant_remediated.pdf`

321 pages · run December 26, 2026, at 5:18 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v17 (64354f59ddd8a805) · AI cost $0.251 ($0.0008 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 1.2s · audit 53.4s · reuse saved reply 1.7s · apply 112.8s · verify 39.4s · total 208.5s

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
**Needs a person:** 10 (5 deferred by the AI · 1 deferred by the pipeline · 5 CHECK rows) · 1 finding has more than one source and is counted under each · 1 more says the same as one counted here  
**AI decisions:** 52 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 6,486 · note IDs 1,013 · tag-tree index entries 43 · link descriptions that were only a URL 5 · Document root 1 · title shown in the window 1 · figures moved to their page 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 30 figures below 150 pixels per inch (ppi), likely to look blurry: 96 ppi on PDF 11 (printed x); 96 ppi on PDF 12 (printed xi); 96 ppi on PDF 29 (printed 12); 96 ppi on PDF 31 (printed 14); 96 ppi on PDF 34 (printed 17); 96 ppi on PDF 50 (printed 33); 96 ppi on PDF 57 (printed 40); 96 ppi on PDF 72 (printed 55); 96 ppi on PDF 75 (printed 58); 96 ppi on PDF 78 (printed 61); 96 ppi on PDF 88 (printed 71); 96 ppi on PDF 89 (printed 72); 96 ppi on PDF 92 (printed 75); 96 ppi on PDF 108 (printed 91); 96 ppi on PDF 110 (printed 93); 96 ppi on PDF 111 (printed 94); 96 ppi on PDF 121 (printed 104); 96 ppi on PDF 126 (printed 109); 96 ppi on PDF 128 (printed 111); 96 ppi on PDF 135 (printed 118); and 10 more · a person puts in a sharper copy by hand, where one exists | 30 pages, PDF 11 (printed x) to PDF 248 (printed 231) | [Automated Checks](#automated-checks) |
| Reading order jumps back up a column (2 jumps) | PDF 211 (printed 194) | [§12](#12-wcag-checks-verapdf-does-not-make) |
| 6 headings repeated in a row: "NOTES" (PDF 26 (printed 9)), "NOTES" (PDF 223 (printed 206)) and 4 more | 6 pages, PDF 26 (printed 9) to PDF 288 (printed 271) | [§12](#12-wcag-checks-verapdf-does-not-make) |
| Text below the contrast limit (1 text style) | PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154) and 6 more pages | [§13](#13-text-contrast) |
| Sections read away from their printed place already in the original (2) | PDF 210 (printed 193), PDF 211 (printed 194) | [§12](#12-wcag-checks-verapdf-does-not-make) |
| … and 5 more | | §14, §15 |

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
| No link whose only text is a URL | OK | none |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 66 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 35 figures, 0 placeholder |
| Every Note has a unique ID | OK | 1013 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 22 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 2 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 247 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Migrant Ecologies: Environmental Histories of the Pacific World" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked |
| veraPDF: no rule newly failing or failing more often | OK | 0 fixed · 0 still failing · 0 newly failing |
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

### 1. Alt Text Written or Changed by the AI (35)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | COVER\x00 | Book cover: Migrant Ecologies, Environmental Histories of the Pacific World, edited by James Beattie, Ryan Tucker Jones, and Edward Dallam Melillo. Title and editors appear on a teal band across the middle of a cover of pale panels with small dark boat-like shapes and a landscape painting strip at the right. |
| PDF 3 (printed ii) | Logo | Perspectives on the Global Past series logo. |
| PDF 5 (printed iv) | Logo\x00 | Knowledge Unlatched logo. |
| PDF 5 (printed iv) | Creative Commons logo\x00 | Creative Commons license icons: Attribution, NonCommercial, NoDerivatives (CC BY-NC-ND). |
| PDF 11 (printed x) | Map of Pacific Ocean | Map of the Pacific World, western half: East and Southeast Asia, Russia, Japan, the Philippines, Indonesia, Papua New Guinea, Australia, New Zealand and the island groups of Micronesia, Melanesia and Polynesia, with a latitude and longitude grid and a key of country abbreviations. |
| PDF 12 (printed xi) | Map of Pacific Ocean | Map of the Pacific World, eastern half: Alaska, Canada, the United States, Mexico, Central and South America down to Chile, with Hawai‘i, French Polynesia, the Galápagos and Easter Island, a latitude and longitude grid, and a small inset showing the map projection. |
| PDF 29 (printed 12) | Map of Fukushima Radioisotopes and migratory species | Map of the North Pacific titled 'Fukushima radioisotopes can track the routes and rates of migratory species.' Arrows show juvenile bluefin tuna born in 2011 in Japanese waters contaminated with cesium-134 from the Dai-ichi nuclear plant migrating across the Pacific to the California coast. Bluefin tuna born before the disaster lacked elevated cesium-134, and yellowfin tuna, which do not migrate, did not contain it. |
| PDF 31 (printed 14) | Energy Distribution Tsunami | Map of the Pacific showing the maximum wave amplitudes of the Tohoku tsunami of March 11, 2011. Wave energy radiates from Japan across the whole ocean toward the Americas, Hawai‘i and the South Pacific islands, shaded by height in centimeters, with numbered buoy locations. NOAA Center for Tsunami Research. |
| PDF 34 (printed 17) | Sooty Shearwater Migrations | Map of the Pacific Ocean with white lines tracing the migrations of three sooty shearwaters. The tracks form a huge loop between breeding grounds around New Zealand in the south and feeding areas off Japan, Alaska and California in the north. |
| PDF 50 (printed 33) | Map of Tuna Diaspora | Map of the Pacific Ocean showing diasporas of people, sweet potatoes, breadfruit, salmon and tuna. Triangles mark Polynesian outposts linking Hawai‘i, Rapa Nui and Aotearoa; arrows show the spread of sweet potato, of salmon, furs, sugar and labor around the Northwest Coast, Hawai‘i and China, and breadfruit encounters; symbols mark tuna fisheries, canneries and consumers. |
| PDF 57 (printed 40) | Photo of shipping container | Photograph of shipping containers stacked on the dock at Pago Pago Harbor, American Samoa, with a hill behind. |
| PDF 72 (printed 55) | Railway Image | Engraving titled 'Across the Continent' of a Central Pacific Railroad train emerging from snow sheds in the Sierra Nevada mountains, with workers cheering by the track. |
| PDF 75 (printed 58) | Dairy Farm on Aurora Road | Historic photograph of a dairy factory building in a cleared rural landscape, with horse-drawn carts carrying milk cans and a few people standing nearby. |
| PDF 78 (printed 61) | Chew Chong and Family | Studio photograph of Chew Chong, seated at the center, with his wife, children and grandchildren, c. 1903. |
| PDF 88 (printed 71) | Map of California | Relief map of California showing Spanish missions, forts (presidios) and towns (pueblos) from 1769 to 1844, with the territories of Native peoples such as the Chumash, Miwok, Yokuts and Pomo labeled. |
| PDF 89 (printed 72) | Vista del Presidio | Drawing of the Presidio of Monterey, a walled Spanish fort on open farmland with people at work in the foreground and ships in the bay, 1791–1792. |
| PDF 92 (printed 75) | Cattle Roundup | Pen and ink drawing of a cattle and sheep roundup in front of a California mission, with a mounted vaquero driving the herd. |
| PDF 108 (printed 91) | Stoveboat Smashed | Painting of a whale's tail smashing a whaleboat, throwing the whalemen and their oars into the air above a rough sea, with a ship in the distance. |
| PDF 110 (printed 93) | Portrait of Amos Haskins | Daguerreotype portrait of Captain Amos Haskins, a Wampanoag man, in a jacket and high collar, from the 1850s. |
| PDF 111 (printed 94) | Depiction of American whalemen in Japan | Japanese scroll painting of three American whalemen, one raising his hat and another holding a spyglass, beside a ship, with columns of Japanese text. |
| PDF 121 (printed 104) | Cocospalme | Black-and-white photograph looking up at a coconut palm heavy with nuts, its fronds spreading across the frame, 1900. |
| PDF 126 (printed 109) | Fruit-Bearing Coconut Tree | Photograph of a fruit-bearing coconut palm with a man climbing its trunk, on open ground with other palms behind, c. 1900. |
| PDF 128 (printed 111) | Map of DHPG Plantation in Mulifanua | Map of the German plantation company's holdings at Mulifanua, Samoa, in 1900, showing long narrow plots divided into blocks, with panels labeled Le Utu Sao Vaa and Fagalepolu & Fatuosofia. |
| PDF 135 (printed 118) | Rongo, the Maori god of kumara | Photograph of a carved stone with a face, identified as Rongo, the Māori god of kumara and cultivated plants. |
| PDF 138 (printed 121) | Engraving Depicting Confiscation and Destruction of Idol Gods | Engraving of missionaries seated before a house while islanders bring idols and lay them on the ground to be destroyed, with palms and mountains behind. The caption below quotes Isaiah 2:18. |
| PDF 162 (printed 145) | Man with a Horse | Photograph of Edwin Dun in riding clothes standing beside an imported saddled horse in a field in Hokkaido, 1878. |
| PDF 164 (printed 147) | Stacks of Lumber | Photograph of stacked logs in the foreground and the smokestacks and buildings of the Ōji paper factory in Tomakomai behind, 1900s. |
| PDF 165 (printed 148) | Ainu Men in Cano | Early modern ink painting of three Ainu men paddling a wooden canoe on a river, with a fish catch in the boat and Japanese text at the right. |
| PDF 193 (printed 176) | Ka Nupepa Kuokoa | Masthead of the Hawaiian-language newspaper Ka Nupepa Kuokoa, Honolulu, January 7, 1871, in ornate lettering with a decorative border. |
| PDF 196 (printed 179) | Growing Kona Coffee | Close photograph of a woman's hands holding ripe red Kona coffee cherries over a bucket full of harvested cherries. |
| PDF 203 (printed 186) | Maunalua 1915 | Photograph from 1915 looking down from a hilltop over Maunalua, O‘ahu, to a wide shallow bay, with dry scrub land and tall poles in the foreground. |
| PDF 213 (printed 196) | Endonyms | Map of the Maunalua coast of O‘ahu showing Hawaiian place names (endonyms): valleys, fishing shrines, springs, fishing ponds, heiau, topographical features and other cultural sites, with a scale and an inset of O‘ahu. |
| PDF 221 (printed 204) | Exonyms | Map of the same Maunalua coast showing the later English-language place names (exonyms) of Hawai‘i Kai, such as Koko Head, Koko Marina, Toilet Bowl, Spitting Caves and Hawaii Kai Golf Course, with a scale and an inset of O‘ahu. |
| PDF 248 (printed 231) | Drawing of two snipes (birds) | Lithograph of two shorebirds standing on a muddy shore with reeds behind: a Latham's snipe at left and an Australian painted snipe at right. |
| PDF 316 (printed 299) | Logo | Perspectives on the Global Past series logo. |

### 2. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| ENH | H2 | RoleMap | 17 |
| H1 | H2 | retype (standard tag) | 48 |

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 4 (printed iii) | Migrant Ecologies |

### 3. Elements Retyped by the AI (2)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Mi grant Ecologies | TPT | H1 |
| PDF 8 (printed vii) | Contents | FMH | H2 |

### 4. Lists and Tables

- Header cells marked by the AI on PDF 210 (printed 193): 1 header row(s), 0 header column(s), 0 cells changed to header cells; 5 false header cell(s) set back to data. Check they are the real headers.

Tables kept as tables (1): check header cells and reading order.

- PDF 210 (printed 193): 15 rows × 11 columns, 11 header cells. "Endonym (meaning) | | Last | | Traditional Use | | Exonym | | First | | Current Use"

### 5. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 1 (printed Cover) moved to read with its page (it read after PDF 317 (printed 300); now first)

### 6. Spoken Text (ActualText) Checked Against the Print (1 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 4 (printed iii): the text in the PDF reads "Mi grant Ecologies" → spoken "Migrant Ecologies". Applied to “Mi grant” only.

### 7. Possible Page Numbers Still Read as Text (1)

These lines hold only a number and stand where page numbers usually stand, at the top or bottom of the page, but screen readers still read them as text. Not every one is a page number: a chapter number, a catalogue number or a table value can look the same. A person looks at each page and hides the ones that are page numbers. Nothing was hidden because of this list. They are counted once for the book, under "Deferred by the Pipeline".

- **1 inside the contents, the index or another structure**:
  - PDF 213 (printed 196): "c"

### 8. Contents Pages Read from Their Printed Lines (0 built, 2 left as they were)

The contents tags on these pages were built from the printed lines, one entry for each title and its page number. The text and the page look the same. An item without a page number can be a heading, such as a part title, or a piece of the entry beside it, such as an author's name or a second line. Compare those items with the page. This list is not counted. A page left as it was that should have contents tags is counted once: under "Deferred by the Pipeline", or in the AI's own item when it names the page.

- PDF 8 (printed vii): left as it was, because no printed line could be read on it
- PDF 9 (printed viii): left as it was, because no printed line could be read on it

### 9. Links Whose Description Was Only a URL (5)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | http://www.knowledgeunlatched.org | More information about the initiative and links to the open-access version can be found at. |
| PDF 5 (printed iv) | https://lccn.loc.gov/2022026302 | Classifcation: LCC GF798.M53 2022 (print) | LCC GF798 (ebook) | DDC 304.209164—dc23/eng20220922 LC record available at LC ebook record available at An electronic version of this book is freely available, thanks to the support of libraries working with Knowledge Unlatched. |
| PDF 5 (printed iv) | https://lccn.loc.gov/2022026303 | Classifcation: LCC GF798.M53 2022 (print) | LCC GF798 (ebook) | DDC 304.209164—dc23/eng20220922 LC record available at LC ebook record available at An electronic version of this book is freely available, thanks to the support of libraries working with Knowledge Unlatched. |
| PDF 44 (printed 27) | https://doi.org/10.1098/rsbl.2015.0071 | Lee, “A Grey Whale Breaks the Rec ord for Longest Mammal Migration,” National Geographic, April 14, 2015; Bruce Mate et al. “Critically Endangered Western Gray Whales Migrate to the Eastern North Pacific,” Biology Letters 11, no. 4 (April 2015),25. |
| PDF 240 (printed 223) | https://doi.org/10.1641/b570707 | Spalding et al. “Marine Ecoregions of the World: A Bioregionalization of Coastal and Shelf Areas,” BioScience 57, no. 7 (2007): Box 1,10. |

### 10. Links That Say Their Printed Text Again (6,088)

These links have printed text, but the file gave them the alt text "link object", which a screen reader would have said instead. It was taken away, so the printed text is read: PDF 55–58 (printed 38–41), PDF 64–78 (printed 47–61), PDF 83 (printed 66), PDF 85–87 (printed 68–70), PDF 89–97 (printed 72–80), PDF 102–112 (printed 85–95), PDF 117–125 (printed 100–108), PDF 127–130 (printed 110–113), PDF 134 (printed 117), PDF 136–149 (printed 119–132), PDF 152–167 (printed 135–150), PDF 172–181 (printed 155–164), PDF 185–197 (printed 168–180), PDF 200–209 (printed 183–192), PDF 211–212 (printed 194–195), PDF 214–220 (printed 197–203), PDF 222–254 (printed 205–237), PDF 256 (printed 239), PDF 258–270 (printed 241–253), PDF 274–291 (printed 257–274), PDF 293–295 (printed 276–278), PDF 302–315 (printed 285–298). A link without printed text keeps it.

### 11. Tag-tree Index Entries Cleared (43)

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

### 12. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 the reading order jumps back up the same column on 1 page. Listen through them with a screen reader (or the PAC screen-reader preview): PDF 211 (printed 194) (2 jumps)
- 1.3.2 2 sections read away from their printed place, as in the original (this run did not move them). Listen through each where it is read, or move it with move_section:
  - PDF 210–211 (printed 193–194): Story "(Continued)", read after PDF 317 (printed 300)
  - PDF 211 (printed 194): Story "Current Use", read after PDF 317 (printed 300)
- 2.4.6 PDF 26 (printed 9): the heading "NOTES" twice in a row
- 2.4.6 PDF 223 (printed 206): the heading "NOTES" twice in a row
- 2.4.6 PDF 239 (printed 222): the heading "NOTES" twice in a row
- 2.4.6 PDF 255 (printed 238): the heading "NOTES" twice in a row
- 2.4.6 PDF 270 (printed 253): the heading "NOTES" twice in a row
- 2.4.6 PDF 288 (printed 271): the heading "NOTES" twice in a row

### 13. Text Contrast

Low-contrast text is hard to read for people with low vision. Each text style is listed once, with the lowest contrast first. WCAG 2.1 AA requires at least 4.5 to 1, or 3 to 1 for large text (18 pt, or 14 pt in bold). The pipeline does not change the colors of a published book, so this list is for information and does not affect "Ready to Ship?"

**Below the Limit**

- Headings and bold text, gray on white: 3.85 to 1, requires 4.5 to 1. For example "INTRODUCTION". PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 274 (printed 257).

**Not Measured**

- Text inside pictures and in form fields is not measured. PDF 1 (printed Cover), PDF 11–12 (printed x–xi) are only pictures. PDF 31 (printed 14), PDF 88 (printed 71), PDF 213 (printed 196), PDF 221 (printed 204) are mostly pictures; only their printed text was measured.

### 14. Deferred by the AI

- **Chapter titles do not appear as headings in the tag structure. The chapter opening pages carry only a loose first letter, and no chapter title heading was found.**: The outline currently goes from the book title straight to section headings. A person should check the chapter opening pages and add chapter-title headings. The section headings can then be moved down one level. [PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 275 (printed 258)]
- **The contents pages are not marked up as a contents list; the entries are plain links and paragraphs.**: A person should check the contents structure and make each entry a contents item. The pipeline's check found the same: no contents tags on PDF 8 (printed vii). [PDF 8 (printed vii), PDF 9 (printed viii)]
- **The first letter of each chapter's opening paragraph is separate from the rest of the word (a split drop cap, e.g. 'n 1994' for 'In 1994'). Extra spaces also appear inside many words in the running text (e.g. 'Eu ro pean', 'Rus sia').**: A screen reader will read the broken words. A person should repair the drop caps and word spacing in the source file. [PDF 14 (printed xiii), PDF 18 (printed 1), PDF 28 (printed 11), PDF 47 (printed 30), PDF 64 (printed 47), PDF 85 (printed 68), PDF 103 (printed 86), PDF 117 (printed 100), PDF 134 (printed 117), PDF 152 (printed 135), PDF 171 (printed 154), PDF 185 (printed 168), PDF 202 (printed 185), PDF 226 (printed 209), PDF 246 (printed 229), PDF 258 (printed 241), PDF 275 (printed 258)]
- **Index text is garbled: page numbers are separated from their entries and appear in the wrong order, and some entries run together.**: The index cannot be read reliably in the current text layer. A person should rebuild it from the source file. [PDF 302–315 (printed 285–298)]
- **Table 11.1 continues on the next page, but its repeated column headings ('(Continued)', 'First', 'Current Use') sit in separate elements outside the table. These elements are read after the index.**: A person should check the table continuation and reading order for these two pages. [PDF 210 (printed 193), PDF 211 (printed 194)]

Reviewer note from the AI: Section headings (previously H1) are now H2 under a single H1 book title; chapter titles are untagged (see deferral). 'NOTES' headings are H2. The title-page subtitle stays a plain paragraph. Alt text for the page 5 logo (no image attached) is a best guess (Knowledge Unlatched). No running heads or page numbers were identified as separate tagged lines, so no artifact rules were added. Notes styles (numbered endnotes and unnumbered chapter notes) are mapped to Note elements.

### 15. Deferred by the Pipeline

- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it
- Possible page numbers still read as text: 1 line on 1 page: 1 inside the contents, the index or another structure. Each is listed with its page under "Possible Page Numbers Still Read as Text"; not every one is a page number

### 16. Language Tags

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
| heading: RoleMap level | 1 |
| heading: standard tag H1 → H2 (retyped) | 48 |
| retype → H1 | 1 |
| retype → H2 | 1 |
| table: header cells marked (work order) | 0 |
| table: cells wrongly tagged as headers set back to data cells | 5 |
| figure: alt text | 35 |
| list: built | 1 |
| notes: Note with /ID | 1013 |
| links: /Contents set | 6486 |
| links: joined existing Link | 6486 |
| links: URL-only description replaced by the sentence around it | 5 |
| order: figure moved to its page | 1 |
| split words: word joined inside a line (spoken text) | 2640 |
| spoken text: placed on the corrected words | 1 |
| hyphens: word joined across a line end (spoken text) | 981 |
| back matter: index wrapped in Index | 1 |
| link: placeholder alt text taken away | 6088 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 42 |
| tag tree index: entries pointing outside the tree removed (IDTree) | 1 |

Line-end hyphens (checklist 3.3): 981 of 1,132 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 151 are left as printed (85 keep their hyphen; 21 can't be told by the word list or the book; 15 sit at a page or column break, or have something between the halves; 19 have a half cut short by a space inside the word; 11 were refused by a check).

Words split inside a line: 2,640 of 2,710 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole (1,006 are hyphenated compounds such as "thirty- one", read with the hyphen); 70 are left as printed (6 are covered by a line-end pair or a heading's spoken text; 14 sit inside a link or a tag with its own spoken or alt text; 37 have their pieces under different tags or apart in the content; 8 are untagged or rotated text; 5 were refused by a check). 3,801 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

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
