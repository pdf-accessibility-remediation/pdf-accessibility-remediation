# Remediation Review: fishers.pdf

Result: `fishers_remediated.pdf`

285 pages · run December 29, 2026, at 12:37 PM · model `anthropic/claude-sonnet-5.6` · work-order prompt v20 (b3362835e7fd0584) · AI cost $0.233 ($0.0008 per page), from the original AI request on December 28, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 2.1s · audit 48.3s · reuse saved reply 1.9s · apply 69.5s · verify 34.1s · total 155.9s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was turned off · 2 words not tagged)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 17 (5 deferred by the AI · 3 deferred by the pipeline · 9 CHECK rows)  
**AI decisions:** 147 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 4,277 · empty tags removed 166 · tag-tree index entries 60 · link descriptions that were only a URL 11 · Document root 1 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 5 WCAG rules failing before (114 places) → 1 after (1 place) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 2 links whose only text is a web address (PDF 5 (printed iv), PDF 158 (printed 133)) | PDF 5 (printed iv), PDF 158 (printed 133) | [§12](#12-links-whose-description-was-only-a-url-13-and-4-addresses-that-look-broken) |
| Links missing text or description: 1 unresolved | see §12 | [§12](#12-links-whose-description-was-only-a-url-13-and-4-addresses-that-look-broken) |
| Nested links (a link inside another link): 11 | see §12 | [§12](#12-links-whose-description-was-only-a-url-13-and-4-addresses-that-look-broken) |
| Work-order decisions not applied: 6 alt texts (not a Figure) · 5 spoken texts (it adds or changes words or punctuation) · 1 other decision (the two do not stand in the same part of the tag tree) | 7 pages, PDF 4 (printed iii) to PDF 175 (printed 150) | [§21](#21-decisions-not-applied-12) |
| Fonts not embedded or missing character maps: 1 not embedded | PDF 4 (printed iii), PDF 126 (printed 101), PDF 213 (printed 188), PDF 244 (printed 219) | [§9](#9-fonts) |
| … and 12 more | | §9, §16, §17, §19, §20 |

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
| Empty tags removed when proven empty | OK | 166 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | OK | all grouped |
| No link whose only text is a URL | **CHECK** | 2: PDF 5 (printed iv), PDF 158 (printed 133) |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | **CHECK** | 1 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | **CHECK** | 11 |
| Headings: no skipped levels | OK | H1 1 · H2 16 · H3 49 · H4 5 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 21 figures, 0 placeholder |
| Every Note has a unique ID | OK | 60 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 16 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 12 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 3 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | **CHECK** | 1 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 67 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | **CHECK** | 7 read-aloud characters with private-use codes (U+F068: 7) on 7 pages |
| Title and language set | OK | "Fishers, Monks and Cadres: Navigating State, Religion and the South China Sea in Central Vietnam" · en |
| veraPDF WCAG 2.2 (machine): no WCAG failures | **CHECK** | before: 5 WCAG rules failed (114 places) → after: 1 WCAG rule failed (1 place) · 11 of the 107 rules not checked · 1 PDF/UA-only rules not counted (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | 5 fixed · 2 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | **CHECK** | 6 of 21 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | **CHECK** | 1 of 279 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 279 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 13 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Fishers, Monks and Cadres: Navigating State, Religion and the South China Sea in Central Vietnam" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 279 pages measured · 2 pages not measured: PDF 1 (printed COVER) is only a picture, PDF 21 (printed xx) is mostly a picture · PDF 23 (printed xxii) is mostly a picture; only its printed text was measured |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (15)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed COVER) | Couverture | Book cover: Fishers, Monks and Cadres: Navigating State, Religion and the South China Sea in Central Vietnam, by Edyta Roszko. The photograph shows a blue fishing boat with people aboard, decorated with balloons, coloured flags, the Vietnamese national flag, a red banner and a framed portrait, with a wooded hill behind. |
| PDF 5 (printed iv) | Illustrations | Creative Commons Attribution-NonCommercial-NoDerivatives (CC BY-NC-ND) license logo |
| PDF 20 (printed xix) | Map of the field sites of Sa Huỳnh and Lý Sơn. | Map of Vietnam and its neighbours showing the two field sites in central Vietnam: Sa Huỳnh (Phổ Thạnh commune) on the coast and Lý Sơn Island just offshore. The Paracel Islands lie to the northeast in the South China Sea. Hanoi, Phnom Penh, China, Hainan, Laos, Thailand and Cambodia are also marked. |
| PDF 21 (printed xx) | Map of the religious sites in Sa Huỳnh in Quảng Ngãi Province in Central Vietnam.\x00 | Map of religious sites in Sa Huỳnh (Phổ Thạnh commune). Villages lie along the railway, road and coast and are marked by main income source: salt-making, fishing, agriculture, or forestry and agriculture. Twelve numbered sacred places and temples, listed in the key, cluster mostly near Thạch By, with a few in the western hills. |
| PDF 22 (printed xxi) | Map of the religious sites in An Hải Commune on Lý Sơn Island.\x00 | Sketch map of religious sites in An Hải Commune, Lý Sơn Island. A volcanic mountain with a crater is surrounded by forest and fields, with East Village and West Village along the southern coast. Seventeen numbered sacred places, listed in the key, lie mainly around the coast and the foot of the mountain. |
| PDF 23 (printed xxii) | Map of the religious sites in An Vĩnh Commune on Lý Sơn Island.\x00 | Sketch map of religious sites in An Vĩnh Commune, Lý Sơn Island, showing pasture, fields, West Village, East Village and the harbour. Twenty-three numbered sacred places, listed in the key, are concentrated in the built areas along the western and southern coasts. |
| PDF 25 (printed xxiv) | Photo of a wooden statue recovered by fishermen from the South China Sea.  | Two men crouch before a garden shrine where a seated wooden statue, sheltered by an umbrella, sits behind a wire-mesh enclosure among potted plants. |
| PDF 53 (printed 28) | View of Sa Huỳnh in Central Vietnam.\x00 | View from a hillside over Sa Huỳnh: fields and a railway on the left, houses along a curving sandy beach, and a headland reaching into the sea. |
| PDF 79 (printed 54) | Photo of an altar in the yard of a house for the Earth Spirit in Sa Huỳnh.\x00 | An altar to the Earth Spirit in a house yard: the empty casing of a television set on a concrete pillar serves as the shrine, with incense sticks and offerings. |
| PDF 105 (printed 80) | Photo of a procession in honour of the village’s founders in An Hải Village in Lý Sơn.\x00 | Men in ceremonial robes and headdresses walk in procession in a temple courtyard in An Hải Village; the leader carries a miniature wooden shrine. |
| PDF 131 (printed 106) | Photo of the head of the fishing community worshipping Quan Âm in Sa Huỳnh.\x00 | Beside the water in Sa Huỳnh, a figure stands in shadow among trees near a white statue of the bodhisattva Quan Âm on a stepped pedestal. |
| PDF 151 (printed 126) | Photo of the Paracel Memorial erected by Quảng Ngãi Province on Lý Sơn Island.\x00 | The Paracel (Hoàng Sa) Memorial on Lý Sơn Island: a large stone monument with three sculpted men, one pointing forward, on a tall plinth in a paved square in front of a temple-roofed building. |
| PDF 154 (printed 129) | Imaginary map of Vietnam’s land and the sea with Lý Sơn in the middle.\x00 | Circular imaginary map showing Vietnam's land and sea, with Lý Sơn Island, marked by a star, at the centre, the Paracel Islands to the northeast and the Spratly Islands to the southeast. |
| PDF 185 (printed 160) | Photo of women on the way to Thiên Y A Na temple in Sa Huỳnh.\x00 | Smiling women carrying flowers and bags walk barefoot or in sandals across a sandbank toward the temple, with a small boat and a harbour of fishing boats behind them. |
| PDF 221 (printed 196) | Photo of monks, cadres and fishers during the ‘Celebration for the Peace of the Paracels and Spratlys’ in Lý Sơn Island.\x00 | During the commemoration ceremony on Lý Sơn, Buddhist monks hand a document to a man in a white shirt who receives it with raised hands, surrounded by other participants, incense vessels and offerings. |

4 of these figures also had the old alt text as their spoken text, and a screen reader would still have said it. It was taken away: PDF 1 (printed COVER), PDF 5 (printed iv), PDF 20 (printed xix), PDF 25 (printed xxiv).

### 2. Alt Text Not Applied (6)

The PDF does not hold these texts. The reasons are under "Decisions Not Applied".

| Page | Alt text now | Not applied |
|---|---|---|
| PDF 8 (printed vii) | Illustrations | The Coastal Society: Historical and Vernacular Geographies … |
| PDF 8 (printed vii) | Illustrations | 2. |
| PDF 8 (printed vii) | Illustrations | Doing and Making Religion in Vietnam … |
| PDF 8 (printed vii) | Illustrations | 4. 5. 6. |
| PDF 8 (printed vii) | Illustrations | 3. |
| PDF 8 (printed vii) | Illustrations | Bibliography … |

### 3. Figures That Kept Their Existing Alt Text (6)

Not changed by the AI. Check they are adequate.

| Page | Alt text |
|---|---|
| PDF 8 (printed vii) | Illustrations |
| PDF 8 (printed vii) | Illustrations |
| PDF 54 (printed 29) | Illustrations |
| PDF 54 (printed 29) | Illustrations |
| PDF 86 (printed 61) | Illustrations |
| PDF 86 (printed 61) | Illustrations |

### 4. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| Artifact | Div | RoleMap (added: the style had no mapping) | 1 |

Labels and subtitles read as part of their chapter's title:

| Page | Text | Heading as read now |
|---|---|---|
| PDF 132 (printed 107) | and Indiscipline among | Discipline, Purification, and Indiscipline among |
| PDF 132 (printed 107) | State Agents, Religious | Discipline, Purification, and Indiscipline among State Agents, Religious |
| PDF 132 (printed 107) | Modernizers, and Fishers | Discipline, Purification, and Indiscipline among State Agents, Religious Modernizers, and Fishers |
| PDF 54 (printed 29) | CHAPTER 1 | CHAPTER 1 The Coastal Society: Historical and Vernacular Geographies |
| PDF 80 (printed 55) | CHAPTER 2 | CHAPTER 2 Doing and Making Religion in Vietnam |
| PDF 106 (printed 81) | CHAPTER 3 | CHAPTER 3 Between Land and Sea: Spatial and Social Boundaries among Fishers and Farmers |
| PDF 152 (printed 127) | CHAPTER 5 | CHAPTER 5 Making the Paracels and Spratlys Vietnamese through Commemoration |
| PDF 186 (printed 161) | CHAPTER 6 | CHAPTER 6 Women and New Gendered Ritual Divisions |

Headings the pipeline made ordinary text. Check that none of them is a heading:

| Page | Text | Was | Reason |
|---|---|---|---|
| PDF 4 (printed iii) | Navigating State, Religion and the South China Sea in Central Vietnam | H1 | a part of the title "FISHERS, MONKS AND CADRES" that could not be joined to it; as a heading it would be read as a second title |

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 132 (printed 107) | Discipline, Purification, and Indiscipline among State Agents, Religious Modernizers, and Fishers |
| page: not on this tag | UNIVERSITY OF HAWAI‘I PRESS |
| page: not on this tag | The Coastal Society: Historical and Vernacular Geographies … |
| page: not on this tag | 2. |
| page: not on this tag | Doing and Making Religion in Vietnam … |
| page: not on this tag | 4. 5. 6. |
| page: not on this tag | 3. |
| page: not on this tag | Bibliography … |

Spoken text not applied (see "Decisions Not Applied"): PDF 56 (printed 31), "Cham and Việt legacies"; PDF 116 (printed 91), "Vạn as ‘guild’ and ‘territorial unit’"; PDF 126 (printed 101), "Growing status of the vạn"; PDF 170 (printed 145), "Ancestors and ghosts of Lý Sơn"; PDF 175 (printed 150), "Local contestations of the Phạm’s female ancestor"

### 5. Elements Retyped by the AI (87)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 8 (printed vii) | Contents | P | H2 |
| PDF 9 (printed viii) | List of Illustrations | P | H2 |
| PDF 9 (printed viii) | Maps | P | H3 |
| PDF 9 (printed viii) | Figures | P | H3 |
| PDF 10 (printed ix) | Acknowledgements | P | H2 |
| PDF 16 (printed xv) | Note on Transliteration and Translation | P | H2 |
| PDF 18 (printed xvii) | Glossary | P | H2 |
| PDF 18 (printed xvii) | ADMINISTRATIVE TERMS | P | H3 |
| PDF 18 (printed xvii) | TERRITORIAL DENOMINATIONS | P | H3 |
| PDF 19 (printed xviii) | TERMS FOR ORGANIZATIONS | P | H3 |
| PDF 20 (printed xix) | Maps | P | H2 |
| PDF 26 (printed 1) | A Triad of Confrontation | P | H2 |
| PDF 31 (printed 6) | Beyond the coastal fringe of central Vietnam | P | H3 |
| PDF 36 (printed 11) | Charting the contours of religion in Vietnam | P | H3 |
| PDF 40 (printed 15) | Navigating a triad of contested categories: state–religion–village | P | H3 |
| PDF 45 (printed 20) | Multi-sited research and methodology | P | H3 |
| PDF 48 (printed 23) | Structure of the book | P | H3 |
| PDF 54 (printed 29) | The Coastal Society: Historical and Vernacular Geographies | P | H2 |
| PDF 56 (printed 31) | Cham and Viê.t legacies | P | H3 |
| PDF 60 (printed 35) | Local mobilities vis-a-vis highlands–lowlands–islands | P | H3 |
| PDF 63 (printed 38) | Post-revolutionary realities and economic liberalization | P | H3 |
| PDF 68 (printed 43) | Shifting administrative boundaries | P | H3 |
| PDF 69 (printed 44) | Sa Huynh – the coast | P | H4 |
| PDF 73 (printed 48) | Lý Sơn – the island | P | H4 |
| PDF 80 (printed 55) | Doing and Making Religion in Vietnam | P | H2 |
| PDF 81 (printed 56) | Institutionalized religion versus beliefs | P | H3 |
| PDF 85 (printed 60) | High modernism versus religion | P | H3 |
| PDF 89 (printed 64) | Religious versus secular | P | H3 |
| PDF 97 (printed 72) | Science, beliefs, and religious superstition | P | H3 |
| PDF 106 (printed 81) | Between Land and Sea: Spatial and Social Boundaries among Fishers and Farmers | P | H2 |
| PDF 111 (printed 86) | The land–sea dichotomy | P | H3 |
| PDF 111 (printed 86) | Inland versus coast | P | H4 |
| PDF 113 (printed 88) | Island versus mainland | P | H4 |
| PDF 115 (printed 90) | Fisher as a relational category | P | H4 |
| PDF 116 (printed 91) | Va.n as ‘guild’ and ‘territorial unit’ | P | H3 |
| PDF 122 (printed 97) | Lang system | P | H3 |
| PDF 125 (printed 100) | Fishers’ retribution during the antisuperstition campaigns | P | H3 |
| PDF 126 (printed 101) | Growing status of the va.n | P | H3 |
| PDF 132 (printed 107) | Discipline, Purification, | P | H2 |
| PDF 134 (printed 109) | Forbidden Hill and Gia’s defence of the Quan Âm statue | P | H3 |
| PDF 140 (printed 115) | Buddhist purifying discipline | P | H3 |
| PDF 149 (printed 124) | Shifting binary oppositions | P | H3 |
| PDF 152 (printed 127) | Making the Paracels and Spratlys Vietnamese through Commemoration | P | H2 |
| PDF 155 (printed 130) | Islanders as guardians of the Paracels and Spratlys | P | H3 |
| PDF 159 (printed 134) | Commemoration and ancestor worship | P | H3 |
| PDF 162 (printed 137) | Local contestations – The competition between lineages | P | H3 |
| PDF 166 (printed 141) | Provincial authorities and their incentives | P | H3 |
| PDF 170 (printed 145) | Ancestors and ghosts of Lý Sοn | P | H3 |
| PDF 175 (printed 150) | Local contestations of the Pha. m’s female ancestor | P | H3 |
| PDF 179 (printed 154) | A local heroine or ghostly spirit? | P | H3 |
| PDF 182 (printed 157) | Conclusion | P | H3 |
| PDF 186 (printed 161) | Women and New Gendered Ritual Divisions | P | H2 |
| PDF 191 (printed 166) | Pre-revolutionary gender divisions in ritual life | P | H3 |
| PDF 195 (printed 170) | Women and religious practices in the coastal society | P | H3 |
| PDF 201 (printed 176) | Women’s interpretation of the spirit world | P | H3 |
| PDF 204 (printed 179) | Negotiating female identity and the quest for divine protection | P | H3 |
| PDF 210 (printed 185) | Quest for authority as a gendered process | P | H3 |
| PDF 215 (printed 190) | Transforming crisis into accomplishment | P | H3 |
| PDF 220 (printed 195) | Conclusion | P | H3 |
| PDF 222 (printed 197) | Shifting Confrontations in the State–Religion–Society Triadic Relationship | P | H2 |
| PDF 223 (printed 198) | The centrality of the maritime periphery | P | H3 |
| PDF 225 (printed 200) | Beyond the religious–secular binary | P | H3 |
| PDF 228 (printed 203) | Blurring the boundaries between religion and politics | P | H3 |
| PDF 231 (printed 206) | Navigating authoritative state and religious semiotic ideologies | P | H3 |
| PDF 240 (printed 215) | Bibliography | P | H2 |
| PDF 240 (printed 215) | Official documents | P | H3 |
| PDF 242 (printed 217) | Unpublished Manuscripts | P | H3 |
| PDF 242 (printed 217) | Published sources cited in Vietnamese | P | H3 |
| PDF 245 (printed 220) | Published Sources cited in Western languages | P | H3 |
| PDF 266 (printed 241) | Index | P | H2 |
| page: not on this tag | (no text) | (no style) | P |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |
| page: not on this tag | (no text) | (no style) | Span |

10 tags that are text now were figures with a text of their own, which a screen reader would have said instead of the printed words. It was taken away: "Illustrations" (PDF 4 (printed iii), PDF 8 (printed vii)); "I" (PDF 26 (printed 1)); "S" (PDF 54 (printed 29)); "T" (PDF 222 (printed 197)).

### 6. Lists and Tables

- Flattened list on PDF 37 (printed 12): "4. See ‘Vietnam to send Buddhist monks to Spratly Islands’, available at , accessed 29 April 2020…" (numbered footnotes, not a list)
- Flattened list on PDF 144 (printed 119): "6. The increasing interaction between overseas Vietnamese and Vietnamese in Vietnam is not limited…" (numbered footnotes, not a list)

### 7. Text a Screen Reader Could Not Reach (before this run)

10 pages had text outside the tag tree: 55 orphan runs (marked, but no tag owns them) and 0 untagged runs. Running heads and page numbers among them can be hidden as decoration; real content must be added to the tag tree by a person. After this run: 0 untagged characters, 0 orphan runs remain.

Pages: PDF 8 (printed vii), PDF 18–19 (printed xvii–xviii), PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184)

### 8. Hidden from Screen Readers (artifacts)

- Rule 1, "page number": text matching `xxii` on PDF 23 (printed xxii) (bottom band)
  - Left visible (1 line, counted under "Deferred by the Pipeline"): PDF 23 (printed xxii) "xxii": the rule matched it, but it was not hidden.

### 9. Fonts

The pipeline changes no other font: it never embeds one, replaces a visible one, or rewrites text. These need a person:

- **Not embedded** (1): Times-Roman. PDF/UA requires embedded fonts (7.21.4.1); a person must embed them with a PDF tool (e.g. Acrobat Preflight) and check that no page changes.

### 10. Orphan Content Added to the Tag Tree (34 paragraphs)

Real content that was marked but in no tag. It is now read after the text it follows on the page. Where that place was not clear, it is read last on its page. Listen to these pages:

- PDF 8 (printed vii) ("contents chapter number"): 1 runs → 1 paragraphs, starting "1."; place not clear
- PDF 18 (printed xvii) ("glossary entries"): 30 runs → 16 paragraphs, starting "và Du Lịch"
- PDF 19 (printed xviii) ("glossary entries"): 8 runs → 3 paragraphs, starting "Giáo Hội Phật Giáo Việt"
- PDF 54 (printed 29) ("footnotes"): 2 runs → 2 paragraphs, starting "In 1909, the French scholar M. Vinet identified jar burials, pottery, and other objects with…"
- PDF 86 (printed 61) ("footnotes"): 4 runs → 2 paragraphs, starting "Scott speaks of any state, not just authoritarian or socialist ones, and his argument thus remains…"
- PDF 94 (printed 69) ("footnotes"): 2 runs → 2 paragraphs, starting "According to the Ministry of Culture, by 1996 a total of 1,860 ‘historical and cultural monuments’…"
- PDF 112 (printed 87) ("footnotes"): 2 runs → 2 paragraphs, starting "In many cases, villages founded by northern migrants in central Vietnam were named after their…"
- PDF 178 (printed 153) ("footnotes"): 2 runs → 2 paragraphs, starting "According to Murray (1987), piracy emerged in the South China Sea only in the late eighteenth…"
- PDF 198 (printed 173) ("footnotes"): 2 runs → 2 paragraphs, starting "For comparative cases, see Wolf (1975), Ahern (1975), Kendall (1985), Yü (2001), and Lhamo (2003)."
- PDF 209 (printed 184) ("footnotes"): 2 runs → 2 paragraphs, starting "For a good discussion of lộc, see Soucy (2012)."

### 11. Spoken Text (ActualText) Checked Against the Print (1 accepted with differences, 5 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 132 (printed 107): the text in the PDF reads "Discipline, Purification, and Indiscipline among State Agents, Religious Modernizers, and Fishers" → spoken "Discipline, Purification, and Indiscipline among State Agents, Religious Modernizers, and Fishers". A space is added after “Discipline, Purification,” and after “and Indiscipline among” and after “State Agents, Religious”.
- **Rejected**, PDF 56 (printed 31): the text in the PDF reads "Cham and Viê.t legacies" → spoken "Cham and Việt legacies"
- **Rejected**, PDF 116 (printed 91): the text in the PDF reads "Va.n as ‘guild’ and ‘territorial unit’" → spoken "Vạn as ‘guild’ and ‘territorial unit’"
- **Rejected**, PDF 126 (printed 101): the text in the PDF reads "Growing status of the va.n" → spoken "Growing status of the vạn"
- **Rejected**, PDF 170 (printed 145): the text in the PDF reads "Ancestors and ghosts of Lý Sοn" → spoken "Ancestors and ghosts of Lý Sơn"
- **Rejected**, PDF 175 (printed 150): the text in the PDF reads "Local contestations of the Pha. m’s female ancestor" → spoken "Local contestations of the Phạm’s female ancestor"

**Check:** 1 of these read otherwise than their spoken text, 0 placed spoken texts do not match their words, and 0 language or spoken-text tags sit inside text with its own spoken text. A person checks these in the tags.

### 12. Links Whose Description Was Only a URL (13, and 4 addresses that look broken)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0 | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 31 (printed 6) | https://en.vietnamplus.vn/ly-son-island-harmed-by-unplanned-building/100317.vnp | See ‘Ly Son Island harmed by unplanned building’, available at, accessed 27 April 2020. |
| PDF 37 (printed 12) | https://www.bbc.com/news/world-asia-17343596 | See ‘Vietnam to send Buddhist monks to Spratly Islands’, available at, accessed 29 April 2020. |
| PDF 37 (printed 12) | https://www.theguardian.com/world/2014/may/23/vietnamese-woman-dies-self-immolation-protest-china | See ‘Vietnamese woman dies in self-immolation protest against China’, available at, accessed 29 April 2020. |
| PDF 40 (printed 15) | https://www.marinelink.com/articles/maritime/navigation-100154 | See ‘Navigation’, accessed 30 April 2020. |
| PDF 101 (printed 76) | https://english.vov.vn/society/buddhist-sangha-proposes-eliminating-votive-paper-burning-at-pagodas-369342.vov | In 2018 Vietnamese Buddhist Sangha issued an official document categorizing the burning of votive paper as superstition (available at, last accessed 23 July 2018). |
| PDF 102 (printed 77) | http://www.thuvienphapluat.vn/archive/Phap-lenh/Ordinance-No-21-2004-PL-UBTVQH11-of-June-29-2004-on-beliefs-and-religions-vb76132t14.aspx | See also Ordinance of the Standing Committee of the National Assembly No.21/2004/Pl-UBTVQH11 of June 2004 Regarding Religious Beliefs and Religious Organizations (available at, last accessed 4 June 2018). |
| PDF 152 (printed 127) | http://vovworld.vn/en-US/current-affairs/china-has-no-reason-when-citing-the-1958-diplomatic-note-250365 | See ‘China has no reason when citing the 1958 Diplomatic Note’, accessed 12 September 2018. |
| PDF 152 (printed 127) | http://www.bbc.co.uk/vietnamese/vietnam/story/2008/09/080917_luuvanloi_inv.shtml | For a defence of Ph m Văn Đồng by Lưu Văn Lợi, a retired Vietnamese diplomat, see, accessed 22 February 2018. |
| PDF 158 (printed 133) | https://en.vietnam.com/news/article/ly-son-island-of-history-and-economy.html | **still the URL: the sentence around the URL only gives a date; a person must write the description** |
| PDF 167 (printed 142) | http://www.iseas.edu.sg/viewpoint/mr22mar10.pdf | China claims over 80 per cent of the South China Sea; see for example Michael Richardson, ‘Territorial Claims in South China: LNG deal with KL shows Beijing may be easing off ’, Strait Times, 22 March 2010, accessed 26 August 2010. |
| PDF 244 (printed 219) | http://www.archives.gov.vn/cong_bo_gioi_thien_tl/mlnews.2006=9-18.75735954401 | Nguyễn Thị Kim Bình. ‘Đời sống làng xã tỉnh Quảng Ngãi qua các bản hương ước’ [Village Life of Quảng Ngãi Province through the ‘Convention’], access on 18 September 2006. |
| PDF 256 (printed 231) | https://doi.org/10.1017/trn.2016.3 | TRaNS: Trans-Regional and -National Studies of Southeast Asia, Available on CJO DOI |

Link addresses that look broken (listed, not changed):

- PDF 100 (printed 75): `http:1987).10`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken
- PDF 103 (printed 78): `http:minh).13`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken
- PDF 214 (printed 189): `http:Trˆˆi).13`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken
- PDF 244 (printed 219): `http:Vietnam].Hà`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken

### 13. Empty Tags (166 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 62 Link, 54 TOCI, 19 P, 18 TOCI_Page, 4 Sect, 3 Index, 2 TOC, 2 Div, 2 Part
- 3 unused index entries that named removed tags were cleared (page: not on this tag)
- Empty Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag) removed (no content under them)

### 14. Tag-tree Index Entries Cleared (7)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed.

- ParentTree, PDF 8 (printed vii): MCID 21 (TOCI_Page), MCID 23 (TOCI_Title), MCID 24 (TOCI_Page), MCID 26 (TOCI_Title), MCID 27 (TOCI_Page), MCID 29 (TOCI_Title), MCID 30 (TOCI_Page)

### 15. Structure Left for a Person

- PDF 5 (printed iv): a link's description is only its URL (https://creativecommons.org/licenses/by-nc-nd/4.0)
- PDF 158 (printed 133): a link's description is only its URL (https://en.vietnam.com/news/article/ly-son-island-of-history-and-economy.)

### 16. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 5 rules failing (the AI can act on 2, the pipeline on 2, only a person on 1). After: 1.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.2-27 | 1.3.1 | TOC element may contain only TOC, TOCI and Caption elements e.g. "TOC element contains H2,H3,P,P,H3 element(s) instead of TOC, TOCI or Caption" | a person | 3 | 1 | still failing | PDF 8 (printed vii) |
| ISO 14289-1 7.1-3 | 1.3.1 | Content shall be marked as Artifact or tagged as real content | the AI (`artifacts`) | 100 | 0 | fixed | PDF 8 (printed vii), PDF 18 (printed xvii), PDF 19 (printed xviii), PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184) |
| ISO 14289-1 7.2-19 | 1.3.1 | L element may contain only L, LI and Caption elements | the pipeline (14 changed) | 7 | 0 | fixed | PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184) |
| ISO 14289-1 7.18.5-1 | 2.4.4, 4.1.2 | Links shall be tagged according to ISO 32000-1:2008, 14.8.4.4.2, Link Element | the pipeline | 3 | 0 | fixed | PDF 21 (printed xx), PDF 284 (printed 259) |
| ISO 14289-1 7.1-5 | 1.3.1, 4.1.2 | All non-standard structure types shall be mapped to the nearest functionally equivalent standard type, as defined in ISO 32000-1:2008, 14.8.4, in the role map dictionary of the structure tree root. This mapping may be indirect; within the role map a non-standard type can map directly to another non-standard type, but eventually the mapping shall terminate at a standard type | the AI (`rolemap`) | 1 | 0 | fixed | PDF 4 (printed iii) |

PDF/UA-only, not required for WCAG (not counted):

- 7.21.4.1-1: font program embedding (text stays readable through its Unicode mapping) (1 before → 1 after, PDF 4 (printed iii)), still failing
- 7.9-1: Note ID (verify.py checks it separately) (60 before → 0 after, PDF 31 (printed 6), PDF 36 (printed 11), PDF 40 (printed 15), PDF 44 (printed 19), PDF 46 (printed 21), PDF 49 (printed 24), PDF 54 (printed 29), PDF 60 (printed 35), PDF 61 (printed 36), PDF 64 (printed 39), PDF 67 (printed 42), PDF 70 (printed 45), PDF 73 (printed 48), PDF 81 (printed 56), PDF 84 (printed 59), PDF 86 (printed 61), PDF 87 (printed 62), PDF 94 (printed 69), PDF 98 (printed 73), PDF 99 (printed 74), PDF 100 (printed 75), PDF 101 (printed 76), PDF 102 (printed 77), PDF 108 (printed 83), PDF 109 (printed 84), PDF 112 (printed 87), PDF 114 (printed 89), PDF 115 (printed 90), PDF 123 (printed 98), PDF 127 (printed 102), PDF 137 (printed 112), PDF 139 (printed 114), PDF 140 (printed 115), PDF 142 (printed 117), PDF 143 (printed 118), PDF 145 (printed 120), PDF 152 (printed 127), PDF 158 (printed 133), PDF 165 (printed 140), PDF 167 (printed 142), PDF 172 (printed 147), PDF 178 (printed 153), PDF 180 (printed 155), PDF 192 (printed 167), PDF 196 (printed 171), PDF 197 (printed 172), PDF 198 (printed 173), PDF 203 (printed 178), PDF 204 (printed 179), PDF 205 (printed 180), PDF 206 (printed 181), PDF 209 (printed 184), PDF 214 (printed 189)), fixed by the pipeline

### 17. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.1.1 PDF 8 (printed vii): alt text "Illustrations": the same alt text on 6 figures
- 1.1.1 PDF 8 (printed vii): alt text "Illustrations": the same alt text on 6 figures
- 1.1.1 PDF 54 (printed 29): alt text "Illustrations": the same alt text on 6 figures
- 1.1.1 PDF 54 (printed 29): alt text "Illustrations": the same alt text on 6 figures
- 1.1.1 PDF 86 (printed 61): alt text "Illustrations": the same alt text on 6 figures
- 1.1.1 PDF 86 (printed 61): alt text "Illustrations": the same alt text on 6 figures
- 1.3.2 the reading order jumps back up the same column on 1 page. Listen through them with a screen reader (or the PAC screen-reader preview): PDF 8 (printed vii) (2 jumps)

### 18. Text Contrast

Low-contrast text is hard to read for people with low vision. Each text style is listed once, with the lowest contrast first. WCAG 2.1 AA requires at least 4.5 to 1, or 3 to 1 for large text (18 pt, or 14 pt in bold). The pipeline does not change the colors of a published book, so this list is for information and does not affect "Ready to Ship?"

**Not Measured**

- Text inside pictures and in form fields is not measured. PDF 1 (printed COVER) is only a picture. PDF 21 (printed xx) is mostly a picture. PDF 23 (printed xxii) is mostly a picture; only its printed text was measured.
- 4 letters are covered, cut off or fully transparent and cannot be seen.

### 19. Deferred by the AI

- **Check the reading order of the text newly added to the document structure: a chapter number on the contents page, glossary terms and definitions, and footnotes. Confirm that each glossary term is read with its definition and that footnotes are read in number order.**: This text was not part of the document structure and has been added as separate paragraphs. [PDF 8 (printed vii), PDF 18 (printed xvii), PDF 19 (printed xviii), PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184)]
- **Some contents-page text and small items inside footnotes are tagged as figures with the replacement text "Illustrations". Check that a screen reader speaks the printed words and correct any that still say "Illustrations".**: The printed content of several of these items could not be determined, so they have not all been corrected. [PDF 8 (printed vii), PDF 54 (printed 29), PDF 86 (printed 61)]
- **Check that the new descriptions of the cover, licence logo, map and statue photograph are what a screen reader speaks, and remove any older replacement text such as "Couverture" or "Illustrations".**: These pictures carry replacement text from the original file that can override the description. [PDF 1 (printed COVER), PDF 5 (printed iv), PDF 20 (printed xix), PDF 25 (printed xxiv)]
- **Some Vietnamese letters with diacritics are missing or extract wrongly in the text (for example names that show a gap where a letter with a dot below is printed). Check the text behind these pages and others with Vietnamese words.**: The font encoding gives a screen reader wrong or missing characters; only some headings could be given corrected spoken text. [PDF 56 (printed 31), PDF 70 (printed 45), PDF 113 (printed 88), PDF 116 (printed 91), PDF 126 (printed 101), PDF 144 (printed 119), PDF 170 (printed 145), PDF 175 (printed 150), PDF 243 (printed 218)]
- **The chapter, introduction and conclusion labels above the titles remain separate lines of text. Consider combining each with its title heading.**: The labels could not be singled out for combining. [PDF 26 (printed 1), PDF 54 (printed 29), PDF 80 (printed 55), PDF 106 (printed 81), PDF 132 (printed 107), PDF 152 (printed 127), PDF 186 (printed 161), PDF 222 (printed 197)]

Reviewer note from the AI: Contents text and the publisher name that were tagged as figures have been retagged as text, with spoken text set to the printed words. Drop capitals tagged as figures have been retagged as inline text. Please check the headings where corrected Vietnamese spoken text was supplied.

### 20. Deferred by the Pipeline

- running foot "page number" (rule 1) left visible on PDF 23 (printed xxii): the rule matched it, but it was not hidden (1 line)
- link on a page with no tagged text (PDF 21 (printed xx)): tied to tagged text on PDF 20 (printed xix)
- Structure to check: contents entries that appear to hold several entries (1 on PDF 8 (printed vii)); index pages not tagged as an index (PDF 270–283 (printed 245–258)); bibliography entries without a tag (13 on PDF 242 (printed 217), PDF 246 (printed 221), PDF 247 (printed 222), PDF 252 (printed 227), PDF 254 (printed 229), PDF 258 (printed 233), PDF 259 (printed 234), PDF 260 (printed 235), PDF 261 (printed 236), PDF 264 (printed 239), the first starting "UBND Tỉnh Quảng Ngãi and Sở văn Hoá Thôn", in 2 pieces); chapter labels read apart from their titles (1: PDF 132 (printed 107)): the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF

### 21. Decisions Not Applied (12)

Rejected by validation or by the pipeline; nothing was half-applied.

| What | Why | Count |
|---|---|---:|
| alt | not a Figure | 6 |
| join | the two do not stand in the same part of the tag tree | 1 |
| actual_text | the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Cham and Viê.t legacies", the spoken text "Cham and Việt legacies" | 1 |
| actual_text | the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Va.n as ‘guild’ and ‘territorial unit’", the spoken text "Vạn as ‘guild’ and ‘territorial unit’" | 1 |
| actual_text | the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Growing status of the va.n", the spoken text "Growing status of the vạn" | 1 |
| actual_text | the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Ancestors and ghosts of Lý Sοn", the spoken text "Ancestors and ghosts of Lý Sơn" | 1 |
| actual_text | the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Local contestations of the Pha. m’s female ancestor", the spoken text "Local contestations of the Phạm’s female ancestor" | 1 |

Each one:

- **join 9979 0 into 9977 0**: the two do not stand in the same part of the tag tree
- **actual_text 11514 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Cham and Viê.t legacies", the spoken text "Cham and Việt legacies"
- **actual_text 11712 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Va.n as ‘guild’ and ‘territorial unit’", the spoken text "Vạn as ‘guild’ and ‘territorial unit’"
- **actual_text 11748 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Growing status of the va.n", the spoken text "Growing status of the vạn"
- **actual_text 11880 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Ancestors and ghosts of Lý Sοn", the spoken text "Ancestors and ghosts of Lý Sơn"
- **actual_text 11896 0**: the spoken text adds or changes words or punctuation (sponsor rule 1): the text in the PDF reads "Local contestations of the Pha. m’s female ancestor", the spoken text "Local contestations of the Phạm’s female ancestor"
- **alt 12957 0**: not a Figure
- **alt 12948 0**: not a Figure
- **alt 12949 0**: not a Figure
- **alt 12939 0**: not a Figure
- **alt 12926 0**: not a Figure
- **alt 12919 0**: not a Figure

### 22. Language Tags

Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.

**Words not tagged (2):** each is printed as one word, but the PDF stores its letters in separate places, so no language tag can cover it. They may be in another language; the list gives their pages.
"Hưng" (PDF 80 (printed 55)) · "Huỳnh" (PDF 200 (printed 175))

## What Was Changed

| Change | Count |
|---|---:|
| document: Document root created | 1 |
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| document: empty AcroForm removed | 1 |
| orphans: adopted as paragraphs ("contents chapter number") | 1 |
| orphans: adopted as paragraphs ("glossary entries") | 19 |
| orphans: adopted as paragraphs ("footnotes") | 14 |
| role map: style with no mapping mapped | 1 |
| heading: a part of the title that could not be joined to it made ordinary text | 1 |
| heading: a label or subtitle joined to its title | 3 |
| heading: a chapter label joined to its title automatically | 5 |
| heading: spoken text not needed | 1 |
| heading: ActualText | 6 |
| retype → H2 | 16 |
| retype → H3 | 49 |
| retype → H4 | 5 |
| retype → P | 1 |
| retype → Span | 16 |
| figure made text: its old alt or spoken text taken away | 10 |
| flatten: false list → paragraphs | 2 |
| figure: alt text | 15 |
| figure: old alt text taken out of its spoken text | 4 |
| links: /Contents set | 4277 |
| links: joined existing Link | 4273 |
| links: new Link element created | 3 |
| links: placed after shared text | 1 |
| links: wraps its text | 1 |
| links: placed beside nearest text | 1 |
| links: already tied to a Link inside the document | 1 |
| links: references to off-page annotations removed | 3 |
| links: URL-only description replaced by the sentence around it | 11 |
| links: the same description for the rest of an address on another line | 11 |
| notes: unique /ID added | 60 |
| structure: empty tag removed (proven empty) | 166 |
| structure: unused index entries of removed empty tags cleared | 3 |
| hyphens: word joined across a line end (spoken text) | 699 |
| spoken text: placed on the corrected words | 3 |
| back matter: bibliography entry tagged BibEntry | 304 |
| back matter: index wrapped in Index | 1 |
| list: tag that stood directly in it given a list item | 14 |
| links: named by their own contents entry | 22 |
| tag tree index: entries repaired | 53 |
| tag tree index: entries pointing outside the tree cleared (ParentTree) | 7 |

Line-end hyphens (checklist 3.3): 699 of 783 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 84 are left as printed (34 keep their hyphen; 12 can't be told by the word list or the book; 13 sit at a page or column break, or have something between the halves; 25 were refused by a check).

## Accessibility Evaluation

A person evaluates this version of `fishers_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `fishers_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
