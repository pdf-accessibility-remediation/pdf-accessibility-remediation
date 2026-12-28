# Remediation Review: fishers.pdf

Result: `fishers_remediated.pdf`

285 pages · run December 27, 2026, at 10:05 AM · model `anthropic/claude-sonnet-5.5` · work-order prompt v17 (64354f59ddd8a805) · AI cost $0.253 ($0.0009 per page), from the original AI request on December 14, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.5s · audit 34.4s · reuse saved reply 0.2s · apply 33.4s · verify 25.1s · total 93.6s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was not run · 2 words not tagged)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 20 (9 deferred by the AI · 3 deferred by the pipeline · 8 CHECK rows)  
**AI decisions:** 110 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 4,277 · empty tags removed 166 · tag-tree index entries 60 · link descriptions that were only a URL 11 · Document root 1 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 5 WCAG rules failing before (114 places) → 2 after (8 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 1 link whose only text is a web address (PDF 5 (printed iv)) | PDF 5 (printed iv) | [§11](#11-links-whose-description-was-only-a-url-12-and-4-addresses-that-look-broken) |
| Links missing text or description: 1 unresolved | see §11 | [§11](#11-links-whose-description-was-only-a-url-12-and-4-addresses-that-look-broken) |
| Nested links (a link inside another link): 11 | see §11 | [§11](#11-links-whose-description-was-only-a-url-12-and-4-addresses-that-look-broken) |
| Fonts not embedded or missing character maps: 1 not embedded | PDF 4 (printed iii), PDF 126 (printed 101), PDF 213 (printed 188), PDF 244 (printed 219) | [§8](#8-fonts) |
| Private-use characters in the text layer: 7 read-aloud characters with private-use codes (U+F068: 7) on 7 pages | 7 pages, PDF 76 (printed 51) to PDF 236 (printed 211) | [§8](#8-fonts) |
| … and 15 more | | §15, §16, §18, §19 |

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
| No link whose only text is a URL | **CHECK** | 1: PDF 5 (printed iv) |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | OK | Document 1 |
| Every link tied to its text and described | **CHECK** | 1 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | **CHECK** | 11 |
| Headings: no skipped levels | OK | H1 1 · H2 18 · H3 40 · H4 5 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 25 figures, 0 placeholder |
| Every Note has a unique ID | OK | 60 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 16 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 3 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | **CHECK** | 1 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 67 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | **CHECK** | 7 read-aloud characters with private-use codes (U+F068: 7) on 7 pages |
| Title and language set | OK | "Fishers, Monks and Cadres: Navigating State, Religion and the South China Sea in Central Vietnam" · en-GB |
| veraPDF WCAG 2.2 (machine): no WCAG failures | **CHECK** | before: 5 WCAG rules failed (114 places) → after: 2 WCAG rules failed (8 places) · 11 of the 107 rules not checked · 1 PDF/UA-only rules not counted (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | 4 fixed · 3 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 25 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | **CHECK** | 1 of 279 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 279 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 7 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Fishers, Monks and Cadres: Navigating State, Religion and the South China Sea in Central Vietnam" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 279 pages measured · 2 pages not measured: PDF 1 (printed COVER) is only a picture, PDF 21 (printed xx) is mostly a picture · PDF 23 (printed xxii) is mostly a picture; only its printed text was measured |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (15)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed COVER) | Couverture | Cover: photograph of a blue fishing boat in a harbour in central Vietnam, decorated with flags, balloons and a red banner, with a framed portrait on its bow and a hill behind. The title reads Fishers, Monks and Cadres: Navigating State, Religion and the South China Sea in Central Vietnam, by Edyta Roszko. |
| PDF 5 (printed iv) | Illustrations | Creative Commons Attribution-NonCommercial-NoDerivatives (CC BY-NC-ND) licence logo |
| PDF 20 (printed xix) | Map of the field sites of Sa Huỳnh and Lý Sơn. | Map of the field sites of Sa Huỳnh and Lý Sơn. The central Vietnamese coast is shown with Sa Huỳnh (Phổ Thạnh commune) on the mainland and Lý Sơn Island just offshore, the Paracel Islands further east in the South China Sea, Hainan and China to the north, and Laos, Thailand, Cambodia, Hanoi and Phnom Penh to the west and south. |
| PDF 21 (printed xx) | Map of the religious sites in Sa Huỳnh in Quảng Ngãi Province in Central Vietnam.\x00 | Map of the religious sites in Sa Huỳnh (Phổ Thạnh commune), Quảng Ngãi Province, Central Vietnam. Villages are shaded by main income source (salt-making, fishing, agriculture, forestry), with the railway, road and province border. Long description: twelve numbered sacred places are listed in a legend, including Thanh Minh temple, Thổ Kỳ shrine, Whale Spirit temples, the Quan Âm statue, Thiên Ya Na temple and Từ Phước pagoda. Most lie close to the coast around Thạch By and La Vân, with the South China Sea to the east. |
| PDF 22 (printed xxi) | Map of the religious sites in An Hải Commune on Lý Sơn Island.\x00 | Non-scaled sketch map of religious sites in An Hải Commune on Lý Sơn Island. The map shows fields, forest, a volcanic mountain with crater, beaches, built-up areas, and the East and West Villages along the southern shore, next to An Vĩnh Commune. Long description: seventeen numbered sacred places are listed in a legend, including the Seafaring Deity temple, Hang pagoda, Thiên Y A Na temple, Whale Spirit temple, the cemetery, the đình and Tam Toà palace. |
| PDF 23 (printed xxii) | Map of the religious sites in An Vĩnh Commune on Lý Sơn Island.\x00 | Non-scaled sketch map of religious sites in An Vĩnh Commune on Lý Sơn Island. The map shows pasture, fields, beaches, built-up areas, a street, the harbour and the West and East Villages, next to An Hải Commune. Long description: twenty-three numbered sacred places are listed in a legend, including Đùn pagoda, Ông Bà temple, Âm Linh Tự temple, Whale Spirit temples, Thiên Y Na temple, the Village Founders shrine, Lady Roi temple and the đình. |
| PDF 25 (printed xxiv) | Photo of a wooden statue recovered by fishermen from the South China Sea.  | Black-and-white photograph of a small wooden statue standing behind a chain-link fence under a plaid umbrella among potted plants, with two men crouching nearby. The statue was recovered by fishermen from the South China Sea. |
| PDF 53 (printed 28) | View of Sa Huỳnh in Central Vietnam.\x00 | Black-and-white view from a hillside over Sa Huỳnh: farmland and the coastal village beside a curving beach, with a headland and the sea beyond. |
| PDF 79 (printed 54) | Photo of an altar in the yard of a house for the Earth Spirit in Sa Huỳnh.\x00 | Black-and-white photograph of a concrete pillar by a roadside topped with a small altar made from an old television casing, holding incense and offerings, with a garden and trees behind. It is an altar in the yard of a house for the Earth Spirit in Sa Huỳnh. |
| PDF 105 (printed 80) | Photo of a procession in honour of the village’s founders in An Hải Village in Lý Sơn.\x00 | Black-and-white photograph of men in dark traditional robes and headdresses carrying a small shrine in a procession in front of a temple building during a ceremony honouring the village's founders, An Hải Village, Lý Sơn. |
| PDF 131 (printed 106) | Photo of the head of the fishing community worshipping Quan Âm in Sa Huỳnh.\x00 | Black-and-white photograph of a white statue of the bodhisattva Quan Âm on a stepped platform beside the water in Sa Huỳnh, framed by trees and a stone balustrade. The head of the fishing community worships here. |
| PDF 151 (printed 126) | Photo of the Paracel Memorial erected by Quảng Ngãi Province on Lý Sơn Island.\x00 | Black-and-white photograph of the Paracel (Hoàng Sa) Memorial on Lý Sơn Island: a large stone monument with sculpted figures of soldiers and fishers, standing in a paved courtyard in front of a temple-style building. |
| PDF 154 (printed 129) | Imaginary map of Vietnam’s land and the sea with Lý Sơn in the middle.\x00 | Imaginary map in a circle showing Vietnam's land mass as a dark silhouette on the left, with Lý Sơn Island marked by a star on the coast in the middle and the Paracel Islands and Spratly Islands as small dots in the sea to the east and south-east. |
| PDF 185 (printed 160) | Photo of women on the way to Thiên Y A Na temple in Sa Huỳnh.\x00 | Black-and-white photograph of four women walking across a sandy beach, one carrying flowers and another a bag, with fishing boats moored behind them. They are on the way to the Thiên Y A Na temple in Sa Huỳnh. |
| PDF 221 (printed 196) | Photo of monks, cadres and fishers during the ‘Celebration for the Peace of the Paracels and Spratlys’ in Lý Sơn Island.\x00 | Black-and-white photograph of monks in robes and local officials and fishers gathered around an altar with offerings during the Celebration for the Peace of the Paracels and Spratlys on Lý Sơn Island. One man hands a paper to a monk while others look on. |

4 of these figures also had the old alt text as their spoken text, and a screen reader would still have said it. It was taken away: PDF 1 (printed COVER), PDF 5 (printed iv), PDF 20 (printed xix), PDF 25 (printed xxiv).

### 2. Figures Without Alt Text (7)

Each of these figures requires alt text, or a mark as decoration.

| Page | Decision |
|---|---|
| PDF 10 (printed ix) | No decision was made |
| PDF 16 (printed xv) | No decision was made |
| PDF 80 (printed 55) | No decision was made |
| PDF 106 (printed 81) | No decision was made |
| PDF 132 (printed 107) | No decision was made |
| PDF 152 (printed 127) | No decision was made |
| PDF 186 (printed 161) | No decision was made |

### 3. Figures That Kept Their Existing Alt Text (3)

Not changed by the AI. Check they are adequate.

| Page | Alt text |
|---|---|
| PDF 26 (printed 1) | I |
| PDF 54 (printed 29) | S |
| PDF 222 (printed 197) | T |

### 4. Headings

Heading levels by style (as applied):

| Style | Level | How | Elements |
|---|---|---|---:|
| Artifact | Div | RoleMap (added: the style had no mapping) | 1 |

### 5. Elements Retyped by the AI (77)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 4 (printed iii) | Navigating State, Religion and the South China Sea in Central Vietnam | H1 | P |
| PDF 8 (printed vii) | Contents | P | H2 |
| PDF 10 (printed ix) | Acknowledgements | P | H2 |
| PDF 16 (printed xv) | Note on Transliteration and Translation | P | H2 |
| PDF 18 (printed xvii) | Glossary | P | H2 |
| PDF 18 (printed xvii) | ADMINISTRATIVE TERMS | P | H3 |
| PDF 18 (printed xvii) | TERRITORIAL DENOMINATIONS | P | H3 |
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
| PDF 126 (printed 101) | Growing status of the va.n | P | H3 |
| PDF 132 (printed 107) | Discipline, Purification, | P | H2 |
| PDF 132 (printed 107) | and Indiscipline among | P | H2 |
| PDF 132 (printed 107) | State Agents, Religious | P | H2 |
| PDF 132 (printed 107) | Modernizers, and Fishers | P | H2 |
| PDF 134 (printed 109) | Forbidden Hill and Gia’s defence of the Quan Âm statue | P | H3 |
| PDF 140 (printed 115) | Buddhist purifying discipline | P | H3 |
| PDF 149 (printed 124) | Shifting binary oppositions | P | H3 |
| PDF 152 (printed 127) | Making the Paracels and Spratlys Vietnamese through Commemoration | P | H2 |
| PDF 155 (printed 130) | Islanders as guardians of the Paracels and Spratlys | P | H3 |
| PDF 159 (printed 134) | Commemoration and ancestor worship | P | H3 |
| PDF 162 (printed 137) | Local contestations – The competition between lineages | P | H3 |
| PDF 166 (printed 141) | Provincial authorities and their incentives | P | H3 |
| PDF 175 (printed 150) | Local contestations of the Pha. m’s female ancestor | P | H3 |
| PDF 186 (printed 161) | Women and New Gendered Ritual Divisions | P | H2 |
| PDF 191 (printed 166) | Pre-revolutionary gender divisions in ritual life | P | H3 |
| PDF 195 (printed 170) | Women and religious practices in the coastal society | P | H3 |
| PDF 201 (printed 176) | Women’s interpretation of the spirit world | P | H3 |
| PDF 204 (printed 179) | Negotiating female identity and the quest for divine protection | P | H3 |
| PDF 210 (printed 185) | Quest for authority as a gendered process | P | H3 |
| PDF 215 (printed 190) | Transforming crisis into accomplishment | P | H3 |
| PDF 220 (printed 195) | Conclusion | P | H3 |
| PDF 222 (printed 197) | Shifting Confrontations in the State–Religion–Society Triadic Relationship | P | H2 |
| PDF 225 (printed 200) | Beyond the religious–secular binary | P | H3 |
| PDF 228 (printed 203) | Blurring the boundaries between religion and politics | P | H3 |
| PDF 231 (printed 206) | Navigating authoritative state and religious semiotic ideologies | P | H3 |
| PDF 240 (printed 215) | Bibliography | P | H2 |
| PDF 240 (printed 215) | Official documents | P | H3 |
| PDF 242 (printed 217) | Unpublished Manuscripts | P | H3 |
| PDF 242 (printed 217) | Published sources cited in Vietnamese | P | H3 |
| PDF 266 (printed 241) | Index | P | H2 |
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

13 tags that are text now were figures with a text of their own, which a screen reader would have said instead of the printed words. It was taken away: "Illustrations" (PDF 4 (printed iii), PDF 8 (printed vii), PDF 54 (printed 29), PDF 86 (printed 61)).

### 6. Text a Screen Reader Could Not Reach (before this run)

10 pages had text outside the tag tree: 55 orphan runs (marked, but no tag owns them) and 0 untagged runs. Running heads and page numbers among them can be hidden as decoration; real content must be added to the tag tree by a person. After this run: 0 untagged characters, 0 orphan runs remain.

Pages: PDF 8 (printed vii), PDF 18–19 (printed xvii–xviii), PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184)

### 7. Reading Order Changes

Listen through these spots with a screen reader.

- Cover figure moved to the start of the document

### 8. Fonts

The pipeline changes no other font: it never embeds one, replaces a visible one, or rewrites text. These need a person:

- **Not embedded** (1): Times-Roman. PDF/UA requires embedded fonts (7.21.4.1); a person must embed them with a PDF tool (e.g. Acrobat Preflight) and check that no page changes.

### 9. Orphan Content Added to the Tag Tree (34 paragraphs)

Real content that was marked but in no tag. It is now read after the text it follows on the page. Where that place was not clear, it is read last on its page. Listen to these pages:

- PDF 8 (printed vii) ("contents entry number"): 1 runs → 1 paragraphs, starting "1."; place not clear
- PDF 18 (printed xvii) ("glossary terms and definitions"): 30 runs → 16 paragraphs, starting "và Du Lịch"
- PDF 19 (printed xviii) ("glossary terms and definitions"): 8 runs → 3 paragraphs, starting "Giáo Hội Phật Giáo Việt"
- PDF 54 (printed 29) ("footnotes"): 2 runs → 2 paragraphs, starting "In 1909, the French scholar M. Vinet identified jar burials, pottery, and other objects with…"
- PDF 86 (printed 61) ("footnotes"): 4 runs → 2 paragraphs, starting "Scott speaks of any state, not just authoritarian or socialist ones, and his argument thus remains…"
- PDF 94 (printed 69) ("footnotes"): 2 runs → 2 paragraphs, starting "According to the Ministry of Culture, by 1996 a total of 1,860 ‘historical and cultural monuments’…"
- PDF 112 (printed 87) ("footnotes"): 2 runs → 2 paragraphs, starting "In many cases, villages founded by northern migrants in central Vietnam were named after their…"
- PDF 178 (printed 153) ("footnotes"): 2 runs → 2 paragraphs, starting "According to Murray (1987), piracy emerged in the South China Sea only in the late eighteenth…"
- PDF 198 (printed 173) ("footnotes"): 2 runs → 2 paragraphs, starting "For comparative cases, see Wolf (1975), Ahern (1975), Kendall (1985), Yü (2001), and Lhamo (2003)."
- PDF 209 (printed 184) ("footnotes"): 2 runs → 2 paragraphs, starting "For a good discussion of lộc, see Soucy (2012)."

### 10. Possible Page Numbers Still Read as Text (1)

These lines hold only a number and stand where page numbers usually stand, at the top or bottom of the page, but screen readers still read them as text. Not every one is a page number: a chapter number, a catalogue number or a table value can look the same. A person looks at each page and hides the ones that are page numbers. Nothing was hidden because of this list. They are counted once for the book, under "Deferred by the Pipeline".

- **1 equal to the page's printed label, probably page numbers**:
  - PDF 23 (printed xxii): "xxii" (page label "xxii")

### 11. Links Whose Description Was Only a URL (12, and 4 addresses that look broken)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0 | **still the URL: the sentence around the URL only points to it; a person must write the description** |
| PDF 31 (printed 6) | https://en.vietnamplus.vn/ly-son-island-harmed-by-unplanned-building/100317.vnp | See ‘Ly Son Island harmed by unplanned building’, available at, accessed 27 April 2020. |
| PDF 37 (printed 12) | https://www.bbc.com/news/world-asia-17343596 | See ‘Vietnam to send Buddhist monks to Spratly Islands’, available at, accessed 29 April 2020. |
| PDF 37 (printed 12) | https://www.theguardian.com/world/2014/may/23/vietnamese-woman-dies-self-immolation-protest-china | See ‘Vietnamese woman dies in self-immolation protest against China’, available at, accessed 29 April 2020. |
| PDF 40 (printed 15) | https://www.marinelink.com/articles/maritime/navigation-100154 | See ‘Navigation’, accessed 30 April 2020. |
| PDF 102 (printed 77) | http://www.thuvienphapluat.vn/archive/Phap-lenh/Ordinance-No-21-2004-PL-UBTVQH11-of-June-29-2004-on-beliefs-and-religions-vb76132t14.aspx | See also Ordinance of the Standing Committee of the National Assembly No.21/2004/Pl-UBTVQH11 of June 2004 Regarding Religious Beliefs and Religious Organizations (available at, last accessed 4 June 2018). |
| PDF 152 (printed 127) | http://vovworld.vn/en-US/current-affairs/china-has-no-reason-when-citing-the-1958-diplomatic-note-250365 | See ‘China has no reason when citing the 1958 Diplomatic Note’, accessed 12 September 2018. |
| PDF 152 (printed 127) | http://www.bbc.co.uk/vietnamese/vietnam/story/2008/09/080917_luuvanloi_inv.shtml | For a defence of Ph m Văn Đồng by Lưu Văn Lợi, a retired Vietnamese diplomat, see, accessed 22 February 2018. |
| PDF 158 (printed 133) | https://en.vietnam.com/news/article/ly-son-island-of-history-and-economy.html | See, accessed 12 September 2018. |
| PDF 167 (printed 142) | http://www.iseas.edu.sg/viewpoint/mr22mar10.pdf | China claims over 80 per cent of the South China Sea; see for example Michael Richardson, ‘Territorial Claims in South China: LNG deal with KL shows Beijing may be easing off ’, Strait Times, 22 March 2010, ac-cessed 26 August 2010. |
| PDF 244 (printed 219) | http://www.archives.gov.vn/cong_bo_gioi_thien_tl/mlnews.2006=9-18.75735954401 | Nguyễn Thị Kim Bình. ‘Đời sống làng xã tỉnh Quảng Ngãi qua các bản hương ước’ [Village Life of Quảng Ngãi Province through the ‘Convention’], access on 18 September 2006. |
| PDF 256 (printed 231) | https://doi.org/10.1017/trn.2016.3 | TRaNS: Trans-Regional and -National Studies of Southeast Asia, Available on CJO DOI |

Link addresses that look broken (listed, not changed):

- PDF 100 (printed 75): `http:1987).10`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken
- PDF 103 (printed 78): `http:minh).13`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken
- PDF 214 (printed 189): `http:Trˆˆi).13`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken
- PDF 244 (printed 219): `http:Vietnam].Hà`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken

### 12. Empty Tags (166 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 62 Link, 54 TOCI, 19 P, 18 TOCI_Page, 4 Sect, 3 Index, 2 TOC, 2 Div, 2 Part
- 3 unused index entries that named removed tags were cleared (page: not on this tag)
- Empty Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), Link (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI_Page (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag), TOCI (page: not on this tag) removed (no content under them)

### 13. Tag-tree Index Entries Cleared (7)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed.

- ParentTree, PDF 8 (printed vii): MCID 21 (TOCI_Page), MCID 23 (TOCI_Title), MCID 24 (TOCI_Page), MCID 26 (TOCI_Title), MCID 27 (TOCI_Page), MCID 29 (TOCI_Title), MCID 30 (TOCI_Page)

### 14. Structure Left for a Person

- PDF 5 (printed iv): a link's description is only its URL (https://creativecommons.org/licenses/by-nc-nd/4.0)

### 15. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 5 rules failing (the AI can act on 2, the pipeline on 1, only a person on 2). After: 2.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.2-19 | 1.3.1 | L element may contain only L, LI and Caption elements e.g. "L element contains P,P element(s) instead of L, LI or Caption" | a person | 7 | 7 | still failing | PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184) |
| ISO 14289-1 7.2-27 | 1.3.1 | TOC element may contain only TOC, TOCI and Caption elements e.g. "TOC element contains P,P,P,P,P element(s) instead of TOC, TOCI or Caption" | a person | 3 | 1 | still failing | PDF 8 (printed vii) |
| ISO 14289-1 7.1-3 | 1.3.1 | Content shall be marked as Artifact or tagged as real content | the AI (`artifacts`) | 100 | 0 | fixed | PDF 8 (printed vii), PDF 18 (printed xvii), PDF 19 (printed xviii), PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184) |
| ISO 14289-1 7.18.5-1 | 2.4.4, 4.1.2 | Links shall be tagged according to ISO 32000-1:2008, 14.8.4.4.2, Link Element | the pipeline | 3 | 0 | fixed | PDF 21 (printed xx), PDF 284 (printed 259) |
| ISO 14289-1 7.1-5 | 1.3.1, 4.1.2 | All non-standard structure types shall be mapped to the nearest functionally equivalent standard type, as defined in ISO 32000-1:2008, 14.8.4, in the role map dictionary of the structure tree root. This mapping may be indirect; within the role map a non-standard type can map directly to another non-standard type, but eventually the mapping shall terminate at a standard type | the AI (`rolemap`) | 1 | 0 | fixed | PDF 4 (printed iii) |

PDF/UA-only, not required for WCAG (not counted):

- 7.21.4.1-1: font program embedding (text stays readable through its Unicode mapping) (1 before → 1 after, PDF 4 (printed iii)), still failing
- 7.9-1: Note ID (verify.py checks it separately) (60 before → 0 after, PDF 31 (printed 6), PDF 36 (printed 11), PDF 40 (printed 15), PDF 44 (printed 19), PDF 46 (printed 21), PDF 49 (printed 24), PDF 54 (printed 29), PDF 60 (printed 35), PDF 61 (printed 36), PDF 64 (printed 39), PDF 67 (printed 42), PDF 70 (printed 45), PDF 73 (printed 48), PDF 81 (printed 56), PDF 84 (printed 59), PDF 86 (printed 61), PDF 87 (printed 62), PDF 94 (printed 69), PDF 98 (printed 73), PDF 99 (printed 74), PDF 100 (printed 75), PDF 101 (printed 76), PDF 102 (printed 77), PDF 108 (printed 83), PDF 109 (printed 84), PDF 112 (printed 87), PDF 114 (printed 89), PDF 115 (printed 90), PDF 123 (printed 98), PDF 127 (printed 102), PDF 137 (printed 112), PDF 139 (printed 114), PDF 140 (printed 115), PDF 142 (printed 117), PDF 143 (printed 118), PDF 145 (printed 120), PDF 152 (printed 127), PDF 158 (printed 133), PDF 165 (printed 140), PDF 167 (printed 142), PDF 172 (printed 147), PDF 178 (printed 153), PDF 180 (printed 155), PDF 192 (printed 167), PDF 196 (printed 171), PDF 197 (printed 172), PDF 198 (printed 173), PDF 203 (printed 178), PDF 204 (printed 179), PDF 205 (printed 180), PDF 206 (printed 181), PDF 209 (printed 184), PDF 214 (printed 189)), fixed by the pipeline

### 16. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 the reading order jumps back up the same column on 1 page. Listen through them with a screen reader (or the PAC screen-reader preview): PDF 8 (printed vii) (2 jumps)

### 17. Text Contrast

Low-contrast text is hard to read for people with low vision. Each text style is listed once, with the lowest contrast first. WCAG 2.1 AA requires at least 4.5 to 1, or 3 to 1 for large text (18 pt, or 14 pt in bold). The pipeline does not change the colors of a published book, so this list is for information and does not affect "Ready to Ship?"

**Not Measured**

- Text inside pictures and in form fields is not measured. PDF 1 (printed COVER) is only a picture. PDF 21 (printed xx) is mostly a picture. PDF 23 (printed xxii) is mostly a picture; only its printed text was measured.
- 4 letters are covered, cut off or fully transparent and cannot be seen.

### 18. Deferred by the AI

- **Glossary entries (terms and their English meanings) were untagged and have been added as plain paragraphs in drawing order.**: Terms and definitions come from several columns and may not pair up correctly; the reading order needs a check. [PDF 18 (printed xvii), PDF 19 (printed xviii)]
- **Footnote text and one contents number that were outside the tags were added as plain paragraphs after the last block on each page.**: Their position among the notes and entries, and the empty note lists on these pages, need checking. [PDF 8 (printed vii), PDF 54 (printed 29), PDF 86 (printed 61), PDF 94 (printed 69), PDF 112 (printed 87), PDF 178 (printed 153), PDF 198 (printed 173), PDF 209 (printed 184)]
- **Items tagged as figures that actually hold text (publisher name, contents entries, note text) were changed to ordinary text tags.**: They carried a placeholder description ('Illustrations'). Confirm they now read as their own printed text. [PDF 4 (printed iii), PDF 8 (printed vii), PDF 54 (printed 29), PDF 86 (printed 61)]
- **Chapter 4's title is split over four separate lines, and each chapter's 'CHAPTER n' label is a separate paragraph from its title.**: The split lines should be joined into one heading and each chapter label combined with its title. [PDF 54 (printed 29), PDF 80 (printed 55), PDF 106 (printed 81), PDF 132 (printed 107), PDF 152 (printed 127), PDF 186 (printed 161)]
- **Some sub-headings may still be ordinary paragraphs, not headings: List of Illustrations, Maps and Figures in it, Terms for Organizations, 'Fishers' retribution during the antisuperstition campaigns', 'Ancestors and ghosts of Lý Sơn', 'A local heroine or ghostly spirit?', Conclusion, 'The centrality of the maritime periphery' and 'Published Sources cited in Western languages'.**: These lines were not flagged as heading candidates and need a person to confirm heading level. [PDF 9 (printed viii), PDF 19 (printed xviii), PDF 125 (printed 100), PDF 170 (printed 145), PDF 179 (printed 154), PDF 182 (printed 157), PDF 223 (printed 198), PDF 245 (printed 220)]
- **Contents entries with long titles are split into pieces (for example the entries for Chapter 3, the Conclusion and several illustrations) and their numbers are separate pieces.**: A person should check each contents entry reads as one item with its page number. The pipeline's check also found 1 contents entry that appears to hold several entries, on PDF 8. [PDF 8 (printed vii), PDF 9 (printed viii)]
- **Large initial letters at chapter and section openings are tagged as separate figures from the rest of the first word.**: The first word is read as two pieces, such as 'T' and 'his'. [PDF 10 (printed ix), PDF 16 (printed xv), PDF 26 (printed 1), PDF 54 (printed 29), PDF 80 (printed 55), PDF 106 (printed 81), PDF 132 (printed 107), PDF 152 (printed 127), PDF 186 (printed 161), PDF 222 (printed 197)]
- **Vietnamese words have lost diacritics or letters in the text layer (for example 'Th nh', 'Ph m', 'Đ i Nam', 'Lý ˛ Sοn', 'Hương ưóc').**: The text extraction is poor on these pages and cannot be corrected here; a person should review and correct the text layer or fonts. [PDF 18 (printed xvii), PDF 45 (printed 20), PDF 88 (printed 63), PDF 144 (printed 119), PDF 151 (printed 126), PDF 153 (printed 128), PDF 170 (printed 145), PDF 185 (printed 160), PDF 218 (printed 193), PDF 219 (printed 194), PDF 240 (printed 215), PDF 241 (printed 216), PDF 242 (printed 217), PDF 243 (printed 218), PDF 244 (printed 219), PDF 257 (printed 232)]
- **Index entries from two columns are merged into single text lines, so entries from the left and right columns are interleaved.**: The index reads in the wrong order for a screen reader and needs restructuring by a person. In the finished PDF, the pipeline's check found 18 of these pages printed in columns and read down one column, then the next, and found no columns on the others. [PDF 267–285 (printed 242–260)]

Reviewer note from the AI: The tagger gave almost all headings as plain paragraphs. Headings were set per element from size and weight: book title H1; front matter, chapter, bibliography and index titles H2; bold 14 pt subheads H3; bold 11 pt run-in subheads H4. The title-page subtitle was demoted to a paragraph so only one H1 remains. Document language was changed from fr-FR to en-GB (British spelling in the text), and Vietnamese passages are left to the language step. Placeholder or null-character alt text on figures was replaced from the images. The cover figure is moved to the start of the Document. The empty Artifact tag on the title page is mapped to Div and any empty containers are removed.

### 19. Deferred by the Pipeline

- link on a page with no tagged text (PDF 21 (printed xx)): tied to tagged text on PDF 20 (printed xix)
- Possible page numbers still read as text: 1 line on 1 page: 1 equal to the page's printed label, probably page numbers. Each is listed with its page under "Possible Page Numbers Still Read as Text"; not every one is a page number
- Structure to check: index pages not tagged as an index (PDF 270–283 (printed 245–258)); bibliography entries without a tag (13 on PDF 242 (printed 217), PDF 246 (printed 221), PDF 247 (printed 222), PDF 252 (printed 227), PDF 254 (printed 229), PDF 258 (printed 233), PDF 259 (printed 234), PDF 260 (printed 235), PDF 261 (printed 236), PDF 264 (printed 239), the first starting "UBND Tỉnh Quảng Ngãi and Sở văn Hoá Thôn", in 2 pieces); chapter labels read apart from their titles (6: PDF 54 (printed 29), PDF 80 (printed 55), PDF 106 (printed 81), PDF 132 (printed 107), PDF 152 (printed 127), PDF 186 (printed 161)): the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF

### 20. Language Tags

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
| orphans: adopted as paragraphs ("contents entry number") | 1 |
| orphans: adopted as paragraphs ("glossary terms and definitions") | 19 |
| orphans: adopted as paragraphs ("footnotes") | 14 |
| role map: style with no mapping mapped | 1 |
| retype → P | 1 |
| retype → H2 | 18 |
| retype → H3 | 40 |
| retype → H4 | 5 |
| retype → Span | 13 |
| figure made text: its old alt or spoken text taken away | 13 |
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
| notes: unique /ID added | 60 |
| structure: empty tag removed (proven empty) | 166 |
| structure: unused index entries of removed empty tags cleared | 3 |
| hyphens: word joined across a line end (spoken text) | 699 |
| back matter: bibliography entry tagged BibEntry | 304 |
| back matter: index wrapped in Index | 1 |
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
