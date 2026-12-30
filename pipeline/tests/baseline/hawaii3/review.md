# Remediation Review: hawaii3.pdf

Result: `hawaii3_remediated.pdf`

301 pages · run December 30, 2026, at 1:53 AM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.278 ($0.0009 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.7s · audit 68.4s · reuse saved reply 1.6s · apply 22.8s · verify 48.1s · total 141.6s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was turned off · 6 words not tagged)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 19 (2 deferred by the AI · 16 deferred by the pipeline · 1 CHECK row)  
**AI decisions:** 228 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 186 · link descriptions that were only a URL 62 · tag-tree index entries 6 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 1 WCAG rule failing before (7 places) → 1 after (1 place) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Text whose language is not a valid language code (1 place, already in the original) | PDF 224 (printed 211) | [§7](#7-verapdf-wcag-22-machine-profile-before-and-after) |
| Language tag "Hawaii" names Hawaiian, but "Tengan" is not spelled with Hawaiian letters: "P. Kāwika Tengan" (2) | PDF 75 (printed 62), PDF 78 (printed 65) | [§9](#9-deferred-by-the-pipeline) |
| Language tag "Hawaii" names Hawaiian, but "Nyéléni" is not spelled with Hawaiian letters: "Nyéléni" (2) | PDF 127 (printed 114) | [§9](#9-deferred-by-the-pipeline) |
| Language tag "Hawaii" names Hawaiian, but "mī-gusui" is not spelled with Hawaiian letters: "“mī-gusui, mimi-gusui, nuchi-gusui.”" | PDF 148 (printed 135) | [§9](#9-deferred-by-the-pipeline) |
| Language tag "Hawaii" names Hawaiian, but "Mī-gusui" is not spelled with Hawaiian letters: "Mī-gusui, mimi-gusui, nuchi-gusui" | PDF 148 (printed 135) | [§9](#9-deferred-by-the-pipeline) |
| … and 14 more | | §8, §9 |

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
| Headings: no skipped levels | OK | H1 1 · H2 10 · H3 65 · H4 112 · H5 8 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 11 figures, 0 placeholder |
| Every Note has a unique ID | OK | 11 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 198 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 24 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 36 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "The Value of Hawaiʻi 3: Hulihia, the Turning" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | **CHECK** | before: 1 WCAG rule failed (7 places) → after: 1 WCAG rule failed (1 place) · 11 of the 107 rules not checked · 1 PDF/UA-only rules not counted (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | 0 fixed · 2 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 11 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 288 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 288 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 179 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "The Value of Hawaiʻi 3: Hulihia, the Turning" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 288 pages measured · 1 page not measured: PDF 1 (printed Cover) is only a picture |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (11)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | Cover: The Value of Hawaiʻi 3: Hulihia, the Turning Edited by Noelani Goodyear-Ka‘ōpua, Craig Howes, Jonathan Kay Kamakawiwo‘ole Osorio, and Aiko Yamashiro | Cover of The Value of Hawaiʻi 3: Hulihia, the Turning, edited by Noelani Goodyear-Kaʻōpua, Craig Howes, Jonathan Kay Kamakawiwoʻole Osorio, and Aiko Yamashiro. A painting shows a large drop shape filled with cracked black lava veined in glowing red and orange, surrounded by swirls of white and green. |
| PDF 5 (printed iv) | CC BY-NC-ND 4.0 | Creative Commons BY-NC-ND license logo |
| PDF 93 (printed 80) | Illustration of different ecosystems from the mountains to the plains, shore, and sea, with human dwellings, agriculture, and aquaculture depicted | Painting of a Hawaiian land division from the mountains to the sea: a stream runs from forested uplands past cultivated fields and irrigated taro patches to a shoreline village of thatched houses, with people swimming and canoes in the ocean. |
| PDF 121 (printed 108) | Word cloud where the words indigenous, agriculture, people, system, family, practices, and Hawaiian are most prominent | Word cloud in which the most prominent words include Indigenous, people, agriculture, system, land, family, food, practices, and Hawaiian. |
| PDF 244 (printed 231) | Map of world showing higher temperatures in more urban areas | World map formed entirely of dots from climate sensors, with denser, darker clusters tracing the extent of urban development around the planet. |
| PDF 245 (printed 232) | Map of Oahu highlighting areas around Schofield barracks, Pearl Harbor, Fort Kamehameha, Fort Armstrong, Fort DeRussey, and Diamond Head | Relief map of Oʻahu with military lands in red: Schofield Barracks, Pearl Harbor, Fort Kamehameha, Fort Armstrong, Fort DeRussy, and Diamond Head. Lines mark the railway gun range, the Diamond Head fire range, and direct lines of sight from Diamond Head. |
| PDF 246 (printed 233) | Graphic image of a row of tanks compared to Aloha Tower, each tank is about two to three times as large as Aloha Tower | Rendering of a long row of giant red Red Hill underground fuel tanks with a matching row of Aloha Towers in front of them for scale; each tank is taller and far bulkier than the tower. |
| PDF 247 (printed 234) | Two maps of Oahu showing high correlation between military training areas and bases and urbanism | Two maps of Oʻahu side by side. One shows territorial-era military training areas and bases; the other shows 2020 state agricultural and urban land use. Much of the present urban land lies where military bases and nearby areas were, especially along the southern shore. |
| PDF 248 (printed 235) | Map of Waikiki’s wetlands, streams, marshes, fields, dams, reefs, and direction of storm water inputs and clean water outputs  | Aerial diagram of a proposal to restore water flow in Waikīkī, showing Mānoa-Pālolo marsh, Waikīkī kalo fields, Kapahulu linear wetland, Ala Wai wetland park, Makiki stream park, Kālia dam, Kālia fens, and an oyster reef. Red arrows show stormwater flowing in; blue arrows show clean water flowing out. |
| PDF 273 (printed 260) | Chart titled Advancing Justice for Kanaka Maoli in One Generation Through Health Policy, a vision statement for health policy to advance equity for Native Hawaiians—and eliminate health disparities—within one generation. Seven steps are described, beginning with “cultural foundation” and ending with “population strengthening,” spanning history through 2030 | Chart titled Ulu Kukui o Kaulike: Advancing Justice for Kānaka Maoli in One Generation Through Health Policy, with seven stages illustrated by a kukui plant growing from sprout to tree to nuts. Long description: A vision statement for health policy to advance equity for Native Hawaiians and eliminate health disparities within one generation. Millennia ago, cultural foundation: improving health from an authentic worldview of Mauli Ola and Kānaka Maoli well-being. 2010–2014, community cohesion: population health goals to eliminate health disparities and inequalities among Native Hawaiians. 2014, equity research and policy analyses: cross-sectoral research based on community needs shapes appropriate health policy solutions. 2015, systems advocacy: harness community cohesion to enact legislation that integrates Native Hawaiian values. 2015–2019, legislative compliance and enforcement: substantive policy change requires ongoing attention for complex health goals to be achieved. 2019, investment for SDOH and disparate populations: meaningful long-term investment by federal, state, and local government is needed to uplift Native Hawaiians. 2020–2030, population strengthening: at the core of social justice for Kānaka Maoli is racial equity and healing. |
| PDF 297 (printed 284) | Illustration of an ahupuaa from the mountains to the sea, with plants, animals, people, and other natural features | Illustrated vision map of a future Hāmākua as an ahupuaʻa from the mountains to the sea, with streams and waterfalls, native trees and gardens, people gathered at stone platforms and a house, birds overhead, and fish and a whale in the ocean. |

### 2. Headings

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 17 (printed 4) | Kūʻokoʻa Independence |
| PDF 96 (printed 83) | An Aloha ʻĀina Economy— Give, Take, Regenerate |
| PDF 100 (printed 87) | Waikīkī as Home and a Place of Learning |
| PDF 125 (printed 112) | Hawaiian Food Sovereignty of the Past: ʻĀina Momona |
| PDF 144 (printed 131) | He Makeʻe ʻŌlelo Hawaiʻi, He Makeʻe Lāhui To Lose Our Language Is to Forget Who We Are |
| PDF 223 (printed 210) | Lessons from Aloha ʻĀina Activism Visioning and Planning for Our Islands and Communities in the Wake of COVID-19 |
| PDF 262 (printed 249) | No Kākou Ke Kuleana The Responsibility Belongs to Us |
| PDF 270 (printed 257) | Ulu Kukui O Kaulike Advancing Justice for Kānaka Maoli in One Generation Through Health Policy |
| PDF 278 (printed 265) | Puʻuhonua o Puʻuhuluhulu University He Kīpuka Aloha ʻĀina no ka ʻImi Naʻauao |
| PDF 288 (printed 275) | Writing in the Path of Our Ancestors Ke Ea Hawaiʻi Student Council |
| PDF 295 (printed 282) | Hāmākua 2120 A Moʻolelo of Abundance from a Future |

### 3. Elements Retyped by the AI (196)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 2 (printed i) | The Value of Hawaiʻi 3 | H1 | P |
| PDF 3 (printed ii) | BIOGRAPHY MONOGRAPHS | H1 | H2 |
| PDF 6 (printed v) | CONTENTS | H1 | H2 |
| PDF 12 (printed xi) | ACKNOWLEDGMENTS | H1 | H2 |
| PDF 14 (printed 1) | A Prayer, Lifting | H1 | H2 |
| PDF 17 (printed 4) | Independence Kūʻokoʻa | H1 | H2 |
| PDF 21 (printed 8) | Works Cited | H2 | H3 |
| PDF 22 (printed 9) | Introduction | H1 | H2 |
| PDF 26 (printed 13) | I Overlapping Emergencies— (Over)Turnings | H1 | H2 |
| PDF 30 (printed 17) | Grounded | H1 | H3 |
| PDF 32 (printed 19) | Catastrophic Failure of the Planet | H1 | H3 |
| PDF 35 (printed 22) | Note | H2 | H4 |
| PDF 35 (printed 22) | Works Cited | H2 | H4 |
| PDF 36 (printed 23) | This Is Just the Beginning Climate Change, Positive Peace, and the “New Normal” | H1 | H3 |
| PDF 36 (printed 23) | Transformation through Peace, Peace through Transformation | H2 | H4 |
| PDF 38 (printed 25) | A Way Forward | H2 | H4 |
| PDF 39 (printed 26) | Note | H2 | H4 |
| PDF 39 (printed 26) | Work Cited | H2 | H4 |
| PDF 40 (printed 27) | The COVID-19 Crisis | H1 | H3 |
| PDF 43 (printed 30) | COVID-19, the Disease that Has Shined a Light on Health Equity | H1 | H3 |
| PDF 46 (printed 33) | Works Cited | H2 | H4 |
| PDF 47 (printed 34) | Local Foods Through Crisis | H1 | H3 |
| PDF 49 (printed 36) | Works Cited | H2 | H4 |
| PDF 51 (printed 38) | Reopening the Hawai‘i Tourism Economy in the Age of COVID-19 | H1 | H3 |
| PDF 54 (printed 41) | Works Cited | H2 | H4 |
| PDF 55 (printed 42) | Of Pandemics and Financial Emergencies Will We Restructure or Transform the University? | H1 | H3 |
| PDF 56 (printed 43) | Proposition One: Any restructuring of the University must not erode undergraduate education, but… | H2 | H4 |
| PDF 57 (printed 44) | Proposition Two: The University is better positioned to work with Hawaiʻi communities when more of… | H2 | H4 |
| PDF 59 (printed 46) | Food Insecurity—An Institutional Response | H1 | H3 |
| PDF 63 (printed 50) | Inu i ka Wai ʻAwaʻawa Drink of the Bitter Waters | H1 | H3 |
| PDF 67 (printed 54) | Political Engagement A New Article of Lived Faith | H1 | H3 |
| PDF 70 (printed 57) | Works Cited | H2 | H4 |
| PDF 71 (printed 58) | This Is Not a Drill Notes on Surviving the End of the World, Again | H1 | H3 |
| PDF 73 (printed 60) | Note | H2 | H4 |
| PDF 74 (printed 61) | Works Cited | H2 | H4 |
| PDF 75 (printed 62) | The Future Is Koa | H1 | H3 |
| PDF 78 (printed 65) | Works Cited | H2 | H4 |
| PDF 79 (printed 66) | Waiʻaleʻale | H1 | H3 |
| PDF 86 (printed 73) | II Resources and Values— Turning to Our Strengths | H1 | H2 |
| PDF 90 (printed 77) | We Da Waiwai | H1 | H3 |
| PDF 92 (printed 79) | Ahupuaʻa Values Should Enlighten Next Generation Investing in Hawaiʻi | H1 | H3 |
| PDF 95 (printed 82) | Works Cited | H2 | H4 |
| PDF 96 (printed 83) | An Aloha Economy— Give, Take, Regenerate ʻĀina | H1 | H3 |
| PDF 98 (printed 85) | Notes | H2 | H4 |
| PDF 99 (printed 86) | Work Cited | H2 | H4 |
| PDF 100 (printed 87) | Hawaiʻi and Tourism Reimagined | H1 | H3 |
| PDF 100 (printed 87) | as Home and a Place of Learning Waikīkī | H2 | H4 |
| PDF 101 (printed 88) | He Lani Ko Luna, He Honua Ko Lalo—Connections Between Heaven and Earth | H2 | H4 |
| PDF 102 (printed 89) | From Huliau to Hulihia—A World Turned Upside Down for the Better | H2 | H4 |
| PDF 103 (printed 90) | Work Cited | H2 | H4 |
| PDF 104 (printed 91) | Ka ʻĀina Moana | H1 | H3 |
| PDF 104 (printed 91) | Noelani | H2 | H4 |
| PDF 104 (printed 91) | Kaʻehukai | H2 | H4 |
| PDF 105 (printed 92) | Noelani | H2 | H4 |
| PDF 106 (printed 93) | Hoʻoʻiʻini | H2 | H4 |
| PDF 108 (printed 95) | From Wai to Waiwai | H1 | H3 |
| PDF 111 (printed 98) | Note | H2 | H4 |
| PDF 111 (printed 98) | Work Cited | H2 | H4 |
| PDF 112 (printed 99) | Renewable Energy—Stop Burning Stuff | H1 | H3 |
| PDF 116 (printed 103) | E Pū Paʻakai Kākou | H1 | H3 |
| PDF 119 (printed 106) | Works Cited | H2 | H4 |
| PDF 120 (printed 107) | The State of Our Starch | H1 | H3 |
| PDF 120 (printed 107) | Crisis and Carbohydrates | H2 | H4 |
| PDF 121 (printed 108) | Growing Indigenous Roots | H2 | H4 |
| PDF 122 (printed 109) | Indigenous Business | H2 | H4 |
| PDF 123 (printed 110) | The Nature of Value | H2 | H4 |
| PDF 123 (printed 110) | Imua | H2 | H4 |
| PDF 124 (printed 111) | Food of Our Future Grows from Seeds of Our Past | H1 | H3 |
| PDF 125 (printed 112) | Hawaiian Food Sovereignty of the Past: Momona ʻĀina | H2 | H4 |
| PDF 125 (printed 112) | Hawaiian Food Sovereignty of the Future | H2 | H4 |
| PDF 126 (printed 113) | Community-based Subsistence Fishing Areas (CBSFA) | H2 | H4 |
| PDF 126 (printed 113) | Loko Iʻa | H2 | H4 |
| PDF 126 (printed 113) | Limu | H2 | H4 |
| PDF 127 (printed 114) | Building Movement Networks for Community Resilience | H2 | H4 |
| PDF 127 (printed 114) | Work Cited | H2 | H4 |
| PDF 128 (printed 115) | Toward a Smaller, Smarter Correctional System for Hawaiʻi | H1 | H3 |
| PDF 130 (printed 117) | Note | H2 | H4 |
| PDF 130 (printed 117) | Works Cited | H2 | H4 |
| PDF 132 (printed 119) | Labor and Social Justice against the Colonial University A Union for Radical Solidarity | H1 | H3 |
| PDF 135 (printed 122) | Works Cited | H2 | H4 |
| PDF 136 (printed 123) | The Sustaining Force of Sports | H1 | H3 |
| PDF 136 (printed 123) | Participation | H2 | H4 |
| PDF 137 (printed 124) | Native Hawaiians and Youth Sports | H2 | H4 |
| PDF 137 (printed 124) | UH Sports | H2 | H4 |
| PDF 138 (printed 125) | Sports Marketing | H2 | H4 |
| PDF 139 (printed 126) | Works Cited | H2 | H4 |
| PDF 140 (printed 127) | The Value of Mele | H1 | H3 |
| PDF 140 (printed 127) | No Ka Haku Mele | H2 | H4 |
| PDF 141 (printed 128) | The Life of Mele in Our Community | H2 | H4 |
| PDF 142 (printed 129) | Start at Home | H2 | H4 |
| PDF 144 (printed 131) | He Makeʻe He Makeʻe To Lose Our Language Is to Forget Who We Are ʻŌlelo Hawaiʻi, Lāhui | H1 | H3 |
| PDF 147 (printed 134) | Works Cited | H2 | H4 |
| PDF 148 (printed 135) | Nuchi-gusui Sustenance and Nourishment for Living | H1 | H3 |
| PDF 152 (printed 139) | III Community Building— Turning Toward Each Other | H1 | H2 |
| PDF 156 (printed 143) | Kumpang Economy | H1 | H3 |
| PDF 158 (printed 145) | Hey! Let’s Get Organized, Hawaiʻi! | H1 | H3 |
| PDF 161 (printed 148) | Note | H2 | H4 |
| PDF 161 (printed 148) | Works Cited | H2 | H4 |
| PDF 162 (printed 149) | Hoʻokuʻikahi Aloha Molokaʻi | H1 | H3 |
| PDF 165 (printed 152) | Works Cited | H2 | H4 |
| PDF 166 (printed 153) | Lessons from Jojo Organizing Side-by-Side with Power, Heart, and Grace | H1 | H3 |
| PDF 166 (printed 153) | Organizing Policy is Health Policy | H2 | H4 |
| PDF 167 (printed 154) | Uncovering Shared Values in Community Organizing | H2 | H4 |
| PDF 167 (printed 154) | Believe that all people have the right and the capacity to lead themselves. | H3 | H5 |
| PDF 168 (printed 155) | Seek to develop meaningful relationships and build trust. | H3 | H5 |
| PDF 168 (printed 155) | Be ready to give grace and be grateful to receive grace. | H3 | H5 |
| PDF 168 (printed 155) | Everyone has a role to play (Jojo’s “Fix your face!”). | H3 | H5 |
| PDF 169 (printed 156) | Works Cited | H2 | H4 |
| PDF 169 (printed 156) | What would Jojo do? | H3 | H5 |
| PDF 170 (printed 157) | Teachers, Public Education, and Civic Leadership | H1 | H3 |
| PDF 172 (printed 159) | Teacher Counter-Public | H2 | H4 |
| PDF 175 (printed 162) | Moving Towards Critical Futures | H2 | H4 |
| PDF 176 (printed 163) | Works Cited | H2 | H4 |
| PDF 177 (printed 164) | Hawaiʻi Needs to Stand Governing on Its Head | H1 | H3 |
| PDF 178 (printed 165) | Localism and Small-Scale Power | H2 | H4 |
| PDF 179 (printed 166) | Why Is Neighborhood So Important and So Underappreciated? | H2 | H4 |
| PDF 180 (printed 167) | Works Cited | H2 | H4 |
| PDF 181 (printed 168) | Civic Engagement—Picking a Fight | H1 | H3 |
| PDF 182 (printed 169) | Honokahua Mau a Mau | H2 | H4 |
| PDF 183 (printed 170) | Establishing a National Archive | H2 | H4 |
| PDF 184 (printed 171) | Molokai ‘Āina Momona | H1 | H3 |
| PDF 187 (printed 174) | Home Is What We Make It | H1 | H3 |
| PDF 190 (printed 177) | Work Cited | H2 | H4 |
| PDF 191 (printed 178) | Reconnecting Spiritual Roots in Our Faith Communities | H1 | H3 |
| PDF 194 (printed 181) | Work Cited | H2 | H4 |
| PDF 195 (printed 182) | We Need to Talk How a Con Con Can Secure Hawai‘i’s Post-COVID Future | H1 | H3 |
| PDF 198 (printed 185) | Works Cited | H2 | H4 |
| PDF 199 (printed 186) | Hawaiʻi Breathes Multilingualism | H1 | H3 |
| PDF 206 (printed 193) | Works Cited | H2 | H4 |
| PDF 207 (printed 194) | Activist Genealogy Visions and Enactments of Solidarity Across Black and Kanaka Maoli Movements | H1 | H3 |
| PDF 210 (printed 197) | Work Cited | H2 | H4 |
| PDF 211 (printed 198) | “If people aren’t locking rocks together, we ain’t got a story” Connecting Stories of Community… | H1 | H3 |
| PDF 215 (printed 202) | Wednesdays with Grandma | H1 | H3 |
| PDF 218 (printed 205) | We Are Art | H1 | H3 |
| PDF 222 (printed 209) | Note | H2 | H4 |
| PDF 222 (printed 209) | Works Cited | H2 | H4 |
| PDF 223 (printed 210) | Lessons from Activism Visioning and Planning for Our Islands and Communities in the Wake of COVID-19… | H1 | H3 |
| PDF 223 (printed 210) | Hulihia | H2 | H4 |
| PDF 224 (printed 211) | Kanaloa Kahoʻolawe | H2 | H4 |
| PDF 224 (printed 211) | Noa Emmett Aluli, MD | H3 | H5 |
| PDF 225 (printed 212) | Pelehonuamea and Wao Kele O Puna | H2 | H4 |
| PDF 225 (printed 212) | Davianna Pōmaikaʻi McGregor | H3 | H5 |
| PDF 226 (printed 213) | Challenging False Dichotomies: Culture vs. Science | H2 | H4 |
| PDF 226 (printed 213) | Rosanna ʻAnolani Alegado | H3 | H5 |
| PDF 228 (printed 215) | Beyond COVID-19 | H2 | H4 |
| PDF 229 (printed 216) | I Ola Nā Akua, I Ola Kākou | H2 | H4 |
| PDF 229 (printed 216) | Works Cited | H2 | H4 |
| PDF 232 (printed 219) | IV Emerging Futures— Turning Anew | H1 | H2 |
| PDF 236 (printed 223) | The Story and Sisterhood Behind the World’s First Feminist Economic Recovery Plan for COVID-19 | H1 | H3 |
| PDF 237 (printed 224) | From a Kanaka Perspective | H2 | H4 |
| PDF 238 (printed 225) | From a Micronesian Perspective | H2 | H4 |
| PDF 239 (printed 226) | Work Cited | H2 | H4 |
| PDF 240 (printed 227) | Air Pollution and the Pandemic How Will COVID-19 Shape Hawai‘i’s Response to Global Climate Change? | H1 | H3 |
| PDF 240 (printed 227) | COVID-19 and GHG emissions | H2 | H4 |
| PDF 241 (printed 228) | Lessons from the 2007–2009 Great Recession | H2 | H4 |
| PDF 242 (printed 229) | So How Can the Dual Crises Be Addressed? | H2 | H4 |
| PDF 243 (printed 230) | Works Cited | H2 | H4 |
| PDF 244 (printed 231) | Our City as Ahupuaʻa For Justice-Advancing Futures | H1 | H3 |
| PDF 245 (printed 232) | Urbanism for Peace, 100 Years Ago | H2 | H4 |
| PDF 245 (printed 232) | Oʻahu, a Giant Military Base | H2 | H4 |
| PDF 247 (printed 234) | The Ahupuaʻa | H2 | H4 |
| PDF 248 (printed 235) | Ahupuaʻa Recovery: The Next 100 Years | H2 | H4 |
| PDF 249 (printed 236) | Works Cited | H2 | H4 |
| PDF 250 (printed 237) | ʻOhana Urbanism | H1 | H3 |
| PDF 250 (printed 237) | COVID has disrupted our experience of urban life | H2 | H4 |
| PDF 250 (printed 237) | Existing problems with urbanism, and ahupuaʻa as a model | H2 | H4 |
| PDF 251 (printed 238) | The idea of ʻohana urbanism | H2 | H4 |
| PDF 252 (printed 239) | Timely innovations and planting the seeds of ʻohana urbanism | H2 | H4 |
| PDF 253 (printed 240) | When building a new urbanism as a community, what questions are important to address together? | H2 | H4 |
| PDF 253 (printed 240) | Works Cited | H2 | H4 |
| PDF 254 (printed 241) | Prisons—Has COVID-19 Offered Hawaiʻi the Road to Redemption? | H1 | H3 |
| PDF 257 (printed 244) | Works Cited | H2 | H4 |
| PDF 258 (printed 245) | Housing and Aloha ʻĀina Beyond Building Our Way Out of the Crisis | H1 | H3 |
| PDF 261 (printed 248) | Work Cited | H2 | H4 |
| PDF 262 (printed 249) | The Responsibility Belongs to Us No Kākou Ke Kuleana | H1 | H3 |
| PDF 265 (printed 252) | Works Cited | H2 | H4 |
| PDF 266 (printed 253) | Technology, Entrepreneurship, and Waiwai | H1 | H3 |
| PDF 266 (printed 253) | Innovate Technology by Grounding it in our own Community Needs and Cultural Wealth | H2 | H4 |
| PDF 267 (printed 254) | Innovate Business Models for Community Wealth | H2 | H4 |
| PDF 269 (printed 256) | Innovate the Ways We Live | H2 | H4 |
| PDF 270 (printed 257) | Advancing Justice for Kānaka Maoli in One Generation Through Health Policy Ulu Kukui O Kaulike | H1 | H3 |
| PDF 270 (printed 257) | Valuing Our Ancestors | H2 | H4 |
| PDF 271 (printed 258) | Applying Our Values to Act | H2 | H4 |
| PDF 272 (printed 259) | Waiwai Ola | H2 | H4 |
| PDF 274 (printed 261) | Shine Your Light Wherever You Go | H1 | H3 |
| PDF 278 (printed 265) | University He Puʻuhonua o Puʻuhuluhulu Kīpuka Aloha ʻĀina no ka ʻImi Naʻauao | H1 | H3 |
| PDF 280 (printed 267) | Work Cited | H2 | H4 |
| PDF 281 (printed 268) | Haumāna | H1 | H3 |
| PDF 284 (printed 271) | Ancient Is Modern—Transforming Public Education for Hawaiians | H1 | H3 |
| PDF 288 (printed 275) | Writing in the Path of Our Ancestors Student Council Ke Ea Hawaiʻi | H1 | H3 |
| PDF 290 (printed 277) | Work Cited | H2 | H4 |
| PDF 291 (printed 278) | The Next Aloha ʻĀina | H1 | H3 |
| PDF 294 (printed 281) | Note | H2 | H4 |
| PDF 295 (printed 282) | of Abundance from a Future Hāmākua 2120 A Moʻolelo | H1 | H3 |
| PDF 298 (printed 285) | Works Cited | H2 | H4 |
| PDF 299 (printed 286) | Dear Reader Making the Value of Hawaiʻi Together | H1 | H3 |

### 4. Spoken Text (ActualText) Checked Against the Print (1 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 96 (printed 83): the text in the PDF reads "An Aloha ʻĀina Economy— Give, Take, Regenerate" → spoken "An Aloha ʻĀina Economy— Give, Take, Regenerate". A space is added after “Economy—”.

### 5. Links Whose Description Was Only a URL (63)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed. A link to a Creative Commons licence says the licence's name, as the page prints it, both in its description and in the alt text of its tag.

| Page | URL | Description now |
|---|---|---|
| PDF 3 (printed ii) | http://blog.hawaii.edu/cbrhawaii/ | For further information about the Center or its publications, contact the Center for Biographical Research, University of Hawai‘i at Mānoa, Honolulu, Hawai‘i 96822 USA; biograph@hawaii.edu |
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0/ | Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0) |
| PDF 31 (printed 18) | https://www.kathyjetnilkijiner.com/a-poem-grounded/ | Originally published on Kathy Jetñil-Kijiner’s website on May 28, 2020, at. |
| PDF 35 (printed 22) | https://www.wri.org/blog/2019/08/17-countries-home-one-quarter-world-population-face-extremely-high-water-stress | “17 Countries, Home to One-Quarter of the World’s Population, Face Extremely High Water Stress.” World Resources Institute, 6 Aug. 2019 |
| PDF 35 (printed 22) | https://www.worldweatherattribution.org/human-contribution-to-the-record-breaking-july-2019-heat-wave-in-western-europe/ | “Human contribution to the record-breaking July 2019 heatwave in Western Europe.” 2 Aug. 2019 |
| PDF 54 (printed 41) | https://www.civilbeat.org/2020/05/the-hotel-tax-should-be-raised-a-lot/ | “The Hotel Tax Should Be Raised — A Lot.” Civil Beat, 17 May 2020 |
| PDF 54 (printed 41) | https://uhero.hawaii.edu/prevention-of-travel-related-reintroduction-of-covid-19-infection-in-the-state-of-hawaii/ | “Prevention of Travel-related Reintroduction of COVID-19 Infection in the State of Hawaii.” UHERO, 9 June 2020 |
| PDF 70 (printed 57) | https://www.americamagazine.org/politics-society/2020/05/01/cardinal-dolan-defends-comments-about-trump-argues-he-has-critics-both | O’Loughlin, Michael J. “Cardinal Dolan Defends Comments About Trump, Argues He Has Critics on Both Sides.” America: The Jesuit Review, 1 May 2020 |
| PDF 70 (printed 57) | https://sojo.net/media/does-faithfulness-require-political-advocacy-conversation-eugene-cho | “Does Faithfulness Require Political Advocacy? A Conversation with Eugene Cho.” The Soul of the Nation with Jim Wallis, Sojourners, 12 May 2020 |
| PDF 73 (printed 60) | https://www.ainaalohafutures.com/ | See ʻĀina Aloha Economic Futures and Building Bridges, Not Walking on Backs: A Feminist Economic Recovery Plan for COVID-19. |
| PDF 73 (printed 60) | https://humanservices.hawaii.gov/wp-content/uploads/2020/04/4.13.20-Final-Cover-D2-Feminist-Economic-Recovery-D1.pdf | See ʻĀina Aloha Economic Futures and Building Bridges, Not Walking on Backs: A Feminist Economic Recovery Plan for COVID-19. |
| PDF 74 (printed 61) | https://hehiale.wordpress.com/2015/04/03/we-live-in-the-future-come-join-us/ | Come Join Us.” Ke Kaupu Hehi Ale, 3 April 2015 |
| PDF 74 (printed 61) | https://health.hawaii.gov/coronavirusdisease2019/ | “Disease Outbreak Control Division \| COVID-19,”. |
| PDF 74 (printed 61) | https://covid19.who.int | “WHO Coronavirus Disease (COVID-19) Dashboard,”. |
| PDF 78 (printed 65) | https://hehiale.wordpress.com/2015/07/06/we-are-not-warriors-we-are-a-grove-of-trees/ | We are a grove of trees.” Ke Kaupu Hehi Ale, 6 July 2015 |
| PDF 78 (printed 65) | https://on.ft.com/2N9x6wn | “The pandemic is a portal.” Financial Times, 3 Apr. 2020 |
| PDF 95 (printed 82) | http://bit.ly/ainaaloha-tool | “AAEF Assessment Tool for Policies, Projects, and Programs.” ʻĀina Aloha Economic Futures |
| PDF 95 (printed 82) | http://files.hawaii.gov/dbedt/op/sustainability/hawaii_2050_plan_final.pdf | Hawaiʻi 2050 Sustainability Task Force, State of Hawaiʻi, Jan. 2008 |
| PDF 95 (printed 82) | https://www.ksbe.edu/assets/site/special_section/land/pdf/NRMP_Flier.pdf | Kamehameha Schools, 2011 |
| PDF 103 (printed 90) | https://www.westhawaiitoday.com/2019/08/12/opinion/my-turn-maunakea-can-be-beacon-for-us-other-count | “My Turn: Maunakea can be beacon for us, other countries.” West Hawaii Today, 12 Aug. 2019 |
| PDF 119 (printed 106) | https://www.ainaalohafutures.com/declaration | “‘Āina Aloha Economic Futures Declaration.” ʻĀina Aloha Economic Futures, 19 May 2020 |
| PDF 119 (printed 106) | https://humanservices.hawaii.gov/wp-content/uploads/2020/04/4.13.20-Final-Cover-D2-Feminist-Economic-Recovery-D1.pdf | Hawaiʻi State Commission on the Status of Women and the Department of Human Services, State of Hawaiʻi, 14 Apr. 2020 |
| PDF 130 (printed 117) | https://dps.hawaii.gov/wp-content/uploads/2019/11/PSD-ANNUAL-REPORT-2019.pdf | State of Hawaii Department of Public Safety, 2019 |
| PDF 130 (printed 117) | https://www.courts.state.hi.us/wp-content/uploads/2018/12/HCR-85_task_force_final_report.pdf | HCR 85 Task Force, Hawaiʻi Judiciary, Dec. 2018 |
| PDF 130 (printed 117) | https://ag.hawaii.gov/cpja/crime-in-hawaii-2017/ | “Crime in Hawaii 2017.” State of Hawaii Crime Prevention and Justice Assistance Division, 11 Jan. 2019 |
| PDF 130 (printed 117) | https://dps.hawaii.gov/wp-content/uploads/2020/02/Pop-Reports-EOM-2020-01-31.pdf | State of Hawaii Department of Public Safety, 31 Jan. 2020 |
| PDF 130 (printed 117) | http://oeqc2.doh.hawaii.gov/EA_EIS_Library/2018-07-08-OA-FEIS-Replacement-of-Oahu-Community-Correctional-Center.pdf | State of Hawaii Department of Accounting and General Services (DAGS), 26 June 2018 |
| PDF 131 (printed 118) | https://www.courts.state.hi.us/wp-content/uploads/2018/12/POST_12-14-18_HCR134TF_REPORT.pdf | Criminal Pretrial Task Force, Hawai‘i State Judiciary, Dec. 2018 |
| PDF 131 (printed 118) | https://www.ncjrs.gov/pdffiles1/digitization/111098ncjrs.pdf | Bureau of Justice Statistics, U.S. Department of Justice, May 1988 |
| PDF 131 (printed 118) | http://www.safetyandjusticechallenge.org/wp-content/uploads/2015/01/incarcerations-front-door-report.pdf | Vera Institute of Justice, Feb. 2015 |
| PDF 131 (printed 118) | https://icis.hawaii.gov/wp-content/uploads/2018/08/Hawaii-Revidivism-2017.pdf | State of Hawaii Interagency Council on Intermediate Sanctions (ICIS), July 2018 |
| PDF 135 (printed 122) | https://hehiale.wordpress.com/2017/02/01/where-will-you-be-why-black-lives-matter-in-the-hawaiian-kingdom/ | “Where will you be? Black Lives Matter in the Hawaiian Kingdom.” Ke Kaupu Hehi Ale, 1 Feb. 2017 |
| PDF 139 (printed 126) | https://www.hawaiitourismauthority.org/media/4052/2019-annual-report-to-the-hawaii-state-legislature.pdf | Hawai‘i Tourism Authority. 2019 Annual Report to the Hawai‘i State Legislature |
| PDF 139 (printed 126) | https://www.hawaiipublicradio.org/post/sports-tourism-hawai-i-2019 | “Sports Tourism in Hawai‘i in 2019.” Hawai‘i Public Radio, 4 Feb. 2019 |
| PDF 161 (printed 148) | https://acluhi.org/sites/default/files/SJ-Blueprint-HI_1.pdf | American Civil Liberties Union, 2019 |
| PDF 161 (printed 148) | https://www.courts.state.hi.us/wp-content/uploads/2018/12/HCR-85_task_force_final_report.pdf | HCR 85 Task Force, Hawaiʻi Judiciary, Dec. 2018 |
| PDF 161 (printed 148) | https://caphawaii.files.wordpress.com/2012/07/disparate-treatment-of-native-hawaiians-in-cj.pdf | Office of Hawaiian Affairs, 2012 |
| PDF 161 (printed 148) | http://kahea.org/issues/environmental-justice/environmental-justice-bill-of-rights | “Environmental Justice Bill of Rights for the People of Waiʻanae.” KAHEA: The Hawaiian- Environmental Alliance |
| PDF 161 (printed 148) | https://hiappleseed.org/blog/ | Hawai‘i Appleseed Center for Law and Economic Justice, 2016– 2020 |
| PDF 161 (printed 148) | https://19of32x2yl33s8o4xza0gf14-wpengine.netdna-ssl.com/wp-content/uploads/2012NHJTF_REPORT_FINAL_0.pdf | Native Hawaiian Justice Task Force, 2012 |
| PDF 165 (printed 152) | https://www.youtube.com/watch?v=oxdGmlBCtSY | “Molokai Sustainability Conference Part 3.” YouTube, uploaded by molokaimatt, 19 Aug. 2009 |
| PDF 165 (printed 152) | https://www.youtube.com/watch?v=EA-P9_YlDLI | “Senator J. Kalani English: Mokulana, sacred floating islands of Hawaii.” YouTube, uploaded by seasteading, 19 June 2017 |
| PDF 176 (printed 163) | https://www.facebook.com/ryan.mandado/posts/10217584061618908 | “Poor instructional design. ” Facebook, 30 June 2020 |
| PDF 176 (printed 163) | https://www.facebook.com/sarah.miliantalaffin/posts/10115414963496449 | “I appreciate the requests. ” Facebook, 2 July 2020 |
| PDF 176 (printed 163) | https://educationpost.org/teachers-must-hold-themselves-accountable-for-dismantling-racial-oppression/ | “Teachers Must Hold Themselves Accountable for Dismantling Racism.” Education Post, 29 May 2020 |
| PDF 180 (printed 167) | https://www.nytimes.com/2018/07/19/opinion/national-politics-localism-populism.html | “The Localist Revolution.” New York Times, 19 July 2018 |
| PDF 180 (printed 167) | https://www.theatlantic.com/magazine/archive/2019/08/raj-chettys-american-dream/592804/ | “Raj Chetty’s American Dream.” The Atlantic, 17 July 2019 |
| PDF 194 (printed 181) | https://onbeing.org/programs/wendell-berry-ellen-davis-the-art-of-being-creatures/ | “Wendell Berry and Ellen Davis: The Art of Being Creatures.” On Being, 10 June 2020 |
| PDF 198 (printed 185) | https://www.documentcloud.org/documents/6476457-HEC-Government-Report-FINAL.html#document/p1 | Hawai‘i Executive Conference, 2 Oct. 2019 |
| PDF 206 (printed 193) | http://boe.hawaii.gov/policies/Pages/Board-Policies.aspx | Hawai‘i State Board of Education |
| PDF 206 (printed 193) | http://www.hawaiipublicschools.org/DOE%20Forms/Advancing%20Education/2030PromisePlan.pdf | Hawai‘i State Department of Education |
| PDF 229 (printed 216) | https://doi.org/10.6084/m9.figshare.11434494.v1 | “A Native Hawaiian-led summary of the current impact of constructing the Thirty Meter Telescope on Maunakea.” figshare, preprint, 5 Jan. 2020 |
| PDF 239 (printed 226) | https://humanservices.hawaii.gov/wp-content/uploads/2020/04/4.13.20-Final-Cover-D2-Feminist-Economic-Recovery-D1.pdf | Hawaiʻi State Commission on the Status of Women, Department of Human Services, State of Hawaiʻi, 14 Apr. 2020 |
| PDF 243 (printed 230) | https://health.hawaii.gov/cab/files/2019/12/2016-Inventory_Final-Report_December2019-1.pdf | Prepared for the State of Hawai‘i Department of Health, 2019 |
| PDF 243 (printed 230) | https://www.bbc.com/news/av/science-environment-52508829/coronavirus-and-climate-change-a-double-crisis | “Coronavirus and Climate Change a ‘Double Crisis.’” BBC News, 6 May 2020 |
| PDF 243 (printed 230) | https://www.nature.com/articles/s41558-020-0797-x | “Temporary Reduction in Daily Global CO2 Emissions During the COVID-19 Forced Confinement.” Nature Climate Change, vol. 10, 2020, pp. 647–53 |
| PDF 243 (printed 230) | https://earthobservatory.nasa.gov/images/146362/airborne-nitrogen-dioxide-plummets-over-china | “Airborne Nitrogen Dioxide Plummets Over China.” Earth Observatory, 2020 |
| PDF 243 (printed 230) | https://www.bizjournals.com/pacific/news/2020/06/29/visitor-arrivals-continue-to-decline.html | “Hawai‘i Visitor Arrivals Drop by Nearly 100% for Second Consecutive Month.” Pacific Business News, 29 June 2020 |
| PDF 243 (printed 230) | https://uhero.hawaii.edu/wp-content/uploads/2019/08/Climate_Change_Overview_Oct20.pdf | “An Overview of U.S. Regional and National Climate Change Mitigation Strategies: Lessons for Hawai‘i.” 25 Aug. 2008 |
| PDF 249 (printed 236) | http://www.ao-projects.com | Sean Connelly (b. 1984, Oʻahu, Hawaiʻi) is an artist-architect based in Honolulu. |
| PDF 257 (printed 244) | http://dps.hawaii.gov/blog/2020/03/17/coronavirus-covid-19-information-and-resources/ | “Coronavirus (Covid-19) Information and Resources.” Department of Public Safety, State of Hawaiʻi, 17 Mar. 2020 |
| PDF 294 (printed 281) | http://www.marimatsudapeaceorchestra.com | Mari Matsuda is a professor at the William S. Richardson School of Law and an artist |
| PDF 298 (printed 285) | https://www.ft.com/content/10d8f5e8-74eb-11ea-95fe-fcd274e920ca | “The pandemic is a portal.” Financial Times, 3 Apr. 2020 |

### 6. Tag-tree Index Entries Cleared (6)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed.

- ParentTree, PDF 11 (printed x): MCID 48 (Link), MCID 49 (Link), MCID 50 (Link)
- ParentTree, entries not tied to page content (annotations, forms, or keys nothing uses): key 2 (Link), key 3 (Link), key 6 (Link)

### 7. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 1 rule failing (the AI can act on 0, the pipeline on 1, only a person on 0). After: 1.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.2-29 | 3.1.1, 3.1.2 | If the Lang entry is present in the document's Catalog dictionary or in a structure element dictionary or property list, its value shall be a language identifier as described in ISO 32000-1:2008, 14.9.2. A language identifier shall be a Language-Tag as defined in RFC 3066, Tags for the Identification of Languages e.g. "Value Hungarian of the Lang entry is not a Language-Tag" | the pipeline (401 changed) | 7 | 1 | still failing | PDF 224 (printed 211) |

PDF/UA-only, not required for WCAG (not counted):

- 7.21.5-1: glyph width consistency (48 before → 48 after, PDF 31 (printed 18), PDF 32 (printed 19), PDF 34 (printed 21), PDF 63 (printed 50), PDF 75 (printed 62), PDF 77 (printed 64), PDF 104 (printed 91), PDF 124 (printed 111), PDF 166 (printed 153), PDF 170 (printed 157), PDF 191 (printed 178), PDF 218 (printed 205), PDF 219 (printed 206), PDF 223 (printed 210), PDF 240 (printed 227), PDF 243 (printed 230), PDF 299 (printed 286), PDF 300 (printed 287)), still failing

### 8. Deferred by the AI

- **On the title page, check that the title and subtitle are read in printed order.**: The tagged text reads the subtitle as "the Turning Hulihia," but it is printed as "Hulihia, the Turning". [PDF 4 (printed iii)]
- **Check that the chapter and section headings on these pages are spoken in printed order, and check the nearby title text for the same problem.**: The tagged text places some words, often Hawaiian ones, out of their printed position. Corrected spoken text was proposed for most of these headings from the contents and page text and should be compared with the page. The long chapter title on PDF 211 (printed 198) also needs its word order checked. [PDF 17 (printed 4), PDF 96 (printed 83), PDF 100 (printed 87), PDF 125 (printed 112), PDF 144 (printed 131), PDF 211 (printed 198), PDF 223 (printed 210), PDF 262 (printed 249), PDF 270 (printed 257), PDF 278 (printed 265), PDF 288 (printed 275), PDF 295 (printed 282)]

Reviewer note from the AI: Headings are nested as book title (H1), parts and front matter (H2), chapters (H3), sections and works cited (H4), and subsections (H5), following the contents and bookmarks. The half title on PDF 2 is now a paragraph. Figure alt text was rewritten, which also removes stray trailing null characters. The line "The future is koa." on PDF 77 was left as body text.

### 9. Deferred by the Pipeline

- the source file already claims PDF/UA conformance: not verified by this pipeline; check it with PAC before relying on it
- Language tag "Hawaii" names Hawaiian, but "Tengan" is not spelled with Hawaiian letters: "P. Kāwika Tengan" (PDF 75 (printed 62)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Tengan" is not spelled with Hawaiian letters: "P. Kāwika Tengan" (PDF 78 (printed 65)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Nyéléni" is not spelled with Hawaiian letters: "Nyéléni" (PDF 127 (printed 114)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Nyéléni" is not spelled with Hawaiian letters: "Nyéléni" (PDF 127 (printed 114)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "mī-gusui" is not spelled with Hawaiian letters: "“mī-gusui, mimi-gusui, nuchi-gusui.”" (PDF 148 (printed 135)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Mī-gusui" is not spelled with Hawaiian letters: "Mī-gusui, mimi-gusui, nuchi-gusui" (PDF 148 (printed 135)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "mimi-gusui" is not spelled with Hawaiian letters: "mimi-gusui." (PDF 150 (printed 137)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "mī-gusui" is not spelled with Hawaiian letters: "mī-gusui" (PDF 150 (printed 137)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "mimi-gusui" is not spelled with Hawaiian letters: "mimi-gusui" (PDF 150 (printed 137)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "nuchi-gusui" is not spelled with Hawaiian letters: "nuchi-gusui" (PDF 150 (printed 137)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Sustʻāinable" is not spelled with Hawaiian letters: "Sustʻāinable" (PDF 163 (printed 150)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Sustʻāinable" is not spelled with Hawaiian letters: "Sustʻāinable" (PDF 164 (printed 151)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Sustʻāinable" is not spelled with Hawaiian letters: "Sustʻāinable" (PDF 164 (printed 151)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Sustʻāinable" is not spelled with Hawaiian letters: "Sustʻāinable" (PDF 165 (printed 152)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Sustʻāinable" is not spelled with Hawaiian letters: "Sustʻāinable" (PDF 165 (printed 152)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Tatiana" is not spelled with Hawaiian letters: "Tatiana Kalaniʻōpua Young" (PDF 187 (printed 174)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Tatiana" is not spelled with Hawaiian letters: "Tatiana Kalaniʻōpua Young" (PDF 190 (printed 177)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but most of its words are English: "Sāmoan," (PDF 207 (printed 194)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "irensia" is not spelled with Hawaiian letters: "I irensia na'lå'la' i espiritu-ta." (PDF 218 (printed 205)): set the right tag (e.g. haw, en), or remove it
- Language tag "Hawaii" names Hawaiian, but "Famalåo'an" is not spelled with Hawaiian letters: "Famalåo'an:" (PDF 221 (printed 208)): set the right tag (e.g. haw, en), or remove it
- 8 more language names whose words look like another language
- Possible running heads on one page only: 1 line: each repeats the words of a heading a few pages before it, and screen readers read it with the text. It may be the running head of a short section, or a line that belongs there. A person looks at each page: PDF 77 (printed 64), bottom: "The future is koa." (the heading is on PDF 75 (printed 62))
- Structure to check: contents entries that appear to hold several entries (3 on PDF 6 (printed v), PDF 10 (printed ix)): the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF

### 10. Language Tags

Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.

**Words not tagged (6):** each is printed as one word, but the PDF stores its letters in separate places, so no language tag can cover it. They may be in another language; the list gives their pages.
"ʻōlelo" (PDF 23 (printed 10)) · "ʻĀina" (PDF 82 (printed 69), PDF 103 (printed 90)) · "ʻAha" (PDF 253 (printed 240)) · "ʻUlu" (PDF 296 (printed 283))

**The PDF's language names, written as language codes (401 tags):** a language's name is not a language tag, so each is replaced by the code it names. Check that the words are in that language.

- "Hawaii" → haw (Hawaiian): 330 tags · e.g. "Noelani Goodyear-Ka‘ōpua,", "Mānoa,", "Goodyear-Ka‘ōpua," · PDF 3 (printed ii), PDF 4 (printed iii), PDF 12 (printed xi), PDF 14 (printed 1)
- "Hawaiian" → haw (Hawaiian): 63 tags · e.g. "Hulihia,", "Kuaʻāina", "ʻāina momona" · PDF 4 (printed iii), PDF 229 (printed 216), PDF 237 (printed 224), PDF 249 (printed 236)
- "Marshallese" → mh (Marshallese): 6 tags · e.g. "Kathy Jetñil-Kijiner", "“Bwebwenato in Lōrro”/“Story about Lōrro", "lōrro" · PDF 30 (printed 17), PDF 31 (printed 18)
- "Hawai" → haw (Hawaiian): 1 tag · e.g. "Ka ʻĀina Moana" · PDF 104 (printed 91)
- "hawaii" → haw (Hawaiian): 1 tag · e.g. "kānaka" · PDF 107 (printed 94)

**Language names left for a person (28):** the words under them look like another language, so they stay as written.

- "Hawaii" (Hawaiian) on "P. Kāwika Tengan": "Tengan" is not spelled with Hawaiian letters · PDF 75 (printed 62)
- "Hawaii" (Hawaiian) on "P. Kāwika Tengan": "Tengan" is not spelled with Hawaiian letters · PDF 78 (printed 65)
- "Hawaii" (Hawaiian) on "Nyéléni": "Nyéléni" is not spelled with Hawaiian letters · PDF 127 (printed 114)
- "Hawaii" (Hawaiian) on "Nyéléni": "Nyéléni" is not spelled with Hawaiian letters · PDF 127 (printed 114)
- "Hawaii" (Hawaiian) on "“mī-gusui, mimi-gusui, nuchi-gusui.”": "mī-gusui" is not spelled with Hawaiian letters · PDF 148 (printed 135)
- "Hawaii" (Hawaiian) on "Mī-gusui, mimi-gusui, nuchi-gusui": "Mī-gusui" is not spelled with Hawaiian letters · PDF 148 (printed 135)
- "Hawaii" (Hawaiian) on "mimi-gusui.": "mimi-gusui" is not spelled with Hawaiian letters · PDF 150 (printed 137)
- "Hawaii" (Hawaiian) on "mī-gusui": "mī-gusui" is not spelled with Hawaiian letters · PDF 150 (printed 137)
- "Hawaii" (Hawaiian) on "mimi-gusui": "mimi-gusui" is not spelled with Hawaiian letters · PDF 150 (printed 137)
- "Hawaii" (Hawaiian) on "nuchi-gusui": "nuchi-gusui" is not spelled with Hawaiian letters · PDF 150 (printed 137)
- "Hawaii" (Hawaiian) on "Sustʻāinable": "Sustʻāinable" is not spelled with Hawaiian letters · PDF 163 (printed 150)
- "Hawaii" (Hawaiian) on "Sustʻāinable": "Sustʻāinable" is not spelled with Hawaiian letters · PDF 164 (printed 151)
- "Hawaii" (Hawaiian) on "Sustʻāinable": "Sustʻāinable" is not spelled with Hawaiian letters · PDF 164 (printed 151)
- "Hawaii" (Hawaiian) on "Sustʻāinable": "Sustʻāinable" is not spelled with Hawaiian letters · PDF 165 (printed 152)
- "Hawaii" (Hawaiian) on "Sustʻāinable": "Sustʻāinable" is not spelled with Hawaiian letters · PDF 165 (printed 152)
- "Hawaii" (Hawaiian) on "Tatiana Kalaniʻōpua Young": "Tatiana" is not spelled with Hawaiian letters · PDF 187 (printed 174)
- "Hawaii" (Hawaiian) on "Tatiana Kalaniʻōpua Young": "Tatiana" is not spelled with Hawaiian letters · PDF 190 (printed 177)
- "Hawaii" (Hawaiian) on "Sāmoan,": most of its words are English · PDF 207 (printed 194)
- "Hawaii" (Hawaiian) on "I irensia na'lå'la' i espiritu-ta.": "irensia" is not spelled with Hawaiian letters · PDF 218 (printed 205)
- "Hawaii" (Hawaiian) on "Famalåo'an:": "Famalåo'an" is not spelled with Hawaiian letters · PDF 221 (printed 208)
- "Hawaii" (Hawaiian) on "famalåo'an": "famalåo'an" is not spelled with Hawaiian letters · PDF 221 (printed 208)
- "Hawaii" (Hawaiian) on "Guåhan": "Guåhan" is not spelled with Hawaiian letters · PDF 222 (printed 209)
- "Hungarian" (Hungarian) on "Noa Emmett Aluli, MD": its words look Hawaiian · PDF 224 (printed 211)
- "Hawaii" (Hawaiian) on "Davianna Pōmaikaʻi McGregor": "Davianna" is not spelled with Hawaiian letters · PDF 225 (printed 212)
- "Hawaiian" (Hawaiian) on "Oʻahu, a Giant Military Base": most of its words are English · PDF 245 (printed 232)
- "Hawaiian" (Hawaiian) on "Benjamin Treviño and Victoria Treviño": "Treviño" is not spelled with Hawaiian letters · PDF 250 (printed 237)
- "Hawaiian" (Hawaiian) on "Ulu Kukui o Kaulike: Kealoha Fox. Kukui art: Lisanne Paikai.": "Lisanne" is not spelled with Hawaiian letters · PDF 273 (printed 260)
- "Hawaiian" (Hawaiian) on "Puʻuhonua o Puʻuhuluhulu en masse": "masse" is not spelled with Hawaiian letters · PDF 279 (printed 266)

## What Was Changed

| Change | Count |
|---|---:|
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| heading: spoken text not needed | 10 |
| retype → P | 1 |
| retype → H2 | 10 |
| retype → H3 | 65 |
| retype → H4 | 112 |
| retype → H5 | 8 |
| figure: alt text | 11 |
| links: /Contents set | 186 |
| links: joined existing Link | 186 |
| links: URL-only description replaced by the sentence around it | 62 |
| links: named by the licence printed beside them | 1 |
| links: the same description for the rest of an address on another line | 50 |
| hyphens: word joined across a line end (spoken text) | 4 |
| spoken text: placed on the corrected words | 1 |
| language: a language name written as /Lang replaced by its code | 401 |
| back matter: bibliography entry tagged BibEntry | 109 |
| tag text: the publisher's NUL character at its end removed | 76 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 6 |

Line-end hyphens (checklist 3.3): 4 of 20 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 16 are left as printed (10 keep their hyphen; 6 can't be told by the word list or the book).

## Accessibility Evaluation

A person evaluates this version of `hawaii3_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `hawaii3_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
