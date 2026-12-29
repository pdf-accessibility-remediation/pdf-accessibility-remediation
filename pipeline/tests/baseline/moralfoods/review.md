# Remediation Review: moralfoods.pdf

Result: `moralfoods_remediated.pdf`

361 pages · run December 28, 2026, at 6:21 AM · model `anthropic/claude-sonnet-5.6` · work-order prompt v20 (b3362835e7fd0584) · AI cost $0.240 ($0.0007 per page), from the original AI request on December 28, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 0.6s · audit 48.2s · reuse saved reply 0.2s · apply 95.2s · verify 41.3s · total 185.5s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- Safety Checks: Not Met (the original leaves 2 objects untagged on PDF 5 (printed iv); nothing was damaged)
- Language Tags: Not Done (the language step was turned off)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · NOT MET all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 6 (4 deferred by the AI · 1 deferred by the pipeline · 1 CHECK row) · 1 more says the same as one counted here  
**AI decisions:** 167 in the work order, applied without review by a person  
**Fixed automatically (no AI):** links tied and described 2,963 · note IDs 838 · decorative lines marked 12 · link descriptions that were only a URL 8 · empty tags removed 8 · figures moved to their page 7 · tag-tree index entries 2 · marked as tagged 1 · title shown in the window 1 · whole-page figures wrapped 1 · pages given tab order 1  
**veraPDF (WCAG 2.2 machine checks):** 4 WCAG rules failing before (3,172 places) → 1 after (2 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| Untagged content: Not met by the original: 2 untagged objects (2 images) on PDF 5 (printed iv). Nothing was damaged. | PDF 5 (printed iv) | [Automated Checks](#automated-checks) |
| 1,020 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean) have no language tag (the language step was not run) | 43 pages, PDF 253 (printed 240) to PDF 343 (printed 330) | [§18](#18-deferred-by-the-pipeline) |
| The copyright page, including the publication and Library of Congress cataloging information, has no tags, s… | PDF 5 (printed iv) | [§17](#17-deferred-by-the-ai) |
| On the last contents page, the entries for Glossary, Bibliography and Index may be read with their page numb… | PDF 8 (printed vii) | [§17](#17-deferred-by-the-ai) |
| Each of these figures also carries replacement text that repeats its caption. A screen reader may speak it i… | 7 pages, PDF 106 (printed 93) to PDF 293 (printed 280) | [§17](#17-deferred-by-the-ai) |
| … and 1 more | | §17 |

Automated checks are evidence, not legal sign-off. Items marked **CHECK**, and everything under "For a Person to Check", need a human.

## Automated Checks

| Check | Result | Detail |
|---|---|---|
| Every page looks the same as the original | OK | 0 pages differ |
| Published text unchanged | OK | 0 pages changed |
| All content tagged or marked as decoration | **CHECK** | Not met by the original: 2 untagged objects (2 images) on PDF 5 (printed iv). Nothing was damaged. |
| Untagged paths: none left | OK | 0 untagged paths · 12 rules, borders and lines marked as decoration by this run |
| Invisible OCR text: every glyph defined | OK | no undefined glyphs in invisible text |
| Page-level figure wrap | OK | PDF 1 (printed COVER) wrapped as one Figure |
| Empty tags removed when proven empty | OK | 8 removed |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 1 stale entries (marked content no longer drawn) |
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
| Headings: no skipped levels | OK | H1 1 · H2 10 · H3 16 · H4 72 · H5 8 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 8 figures, 0 placeholder |
| Every Note has a unique ID | OK | 837 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 27 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | OK | 0 rejected · 0 failed (listed under "Decisions Not Applied") |
| Language tags hold their words | OK | 317 tags checked · 0 not matching their words or language |
| Nothing deferred by the pipeline | **CHECK** | 1 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | OK | 0 not embedded · 0 without a character-to-text map (3 more have none and need none: standard encoding, non-symbolic) |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 238 pages with annotations lack /Tabs /S (log: 1 set by this run) |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Moral Foods: The Construction of Nutrition and Health in Modern Asia" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | **CHECK** | before: 4 WCAG rules failed (3,172 places) → after: 1 WCAG rule failed (2 places) · 11 of the 107 rules not checked (listed under "veraPDF (WCAG 2.2 machine profile), Before and After") |
| veraPDF: no rule newly failing or failing more often | OK | 3 fixed · 1 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 8 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 305 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 305 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 0 already in the original, of 13 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Moral Foods: The Construction of Nutrition and Health in Modern Asia" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 349 pages measured · 1 page not measured: PDF 1 (printed COVER) is only a picture |

## For a Person to Check

### 1. Pages Wrapped as One Figure (1)

Pages with nothing tagged and nothing marked as decoration that hold a drawing (a full-page map, plate or cover). Each page was wrapped whole in one Figure; nothing on it was changed or removed.

- PDF 1 (printed COVER): read first in the document. Alt text from the AI: "Book cover: Moral Foods: The Construction of Nutrition and Health in Modern Asia, edited by Angela Ki Che Leung and Melissa L. Caldwell. Two photographs on a dark background show green ears of rice in a field and a dark bowl of cooked white rice sprinkled with seeds."

### 2. Text the Original Left Outside the Tags (1 page)

Text with no tags at all, on pages where nothing else is tagged (often a page added after the book was tagged). The pipeline tagged it as paragraphs, with no AI and no change to the page. Check where each page is read, and whether any line should be a heading.

- PDF 5 (printed iv): 1,526 characters tagged as 20 paragraphs, read after "University of Hawai‘i Press Honolulu" on PDF 4 (printed iii).

### 3. Alt Text Written or Changed by the AI (7)

| Page | Before | After |
|---|---|---|
| PDF 106 (printed 93) | Map of China in the 1940s showing Japanese-occupied areas. Source: GIS Center, Academia Sinica, Taipei, Taiwan. | Map of China in the 1940s. Japanese-occupied areas, shaded gray, cover much of the north and east, including Rehe, Liaoning, Hebei, Shandong, Shanxi, Jiangsu and Anhui, with smaller pockets along the southeastern coast. Shanghai, on the east coast, lies within the occupied zone. Chongqing, in Sichuan in the southwest, lies in territory under Chinese rule. Korea and Taiwan are marked as Japanese colonies. The map also shows railroads, great walls, lakes, rivers and neighboring territories. |
| PDF 155 (printed 142) | Annual consumption (per capita) of rice, wheat, and barley in South Korea, 1970–2016. Drawn by the author, based on the statistics from “Grain Consumption, per Capita, per Year, 1963–2016,” Korean Statistical Information Service, http://kosis.kr. | Line chart of annual per capita consumption of rice, wheat and barley in South Korea. Long description: Rice starts at 136.4, dips to about 120, recovers to about 135, then declines steadily to 71.2. Wheat starts at 26.1, reaches 30.5 early on, and stays fairly level, ending at 35.0. Barley starts at 37.3, falls sharply through 18.1 and 9.5 to 2.7, and ends at 1.3. A note below the chart reads “*(13.8 in 1965)”. |
| PDF 202 (printed 189) | “Central Market, Hong Kong; Retail Stores, Ground Floor,” 1895. The National Archives of the UK (TNA): Public Record Office (PRO), Kew, Colonial Office Records (CO), Series 1069/446 (28). | Mounted black-and-white photograph lettered “City of Victoria Hong Kong, Central Market 1895” and “Shops, Upper Floor.” A long, empty central aisle runs beneath an open iron-trussed roof, lined on both sides with rows of partitioned stalls and wooden benches. |
| PDF 204 (printed 191) | “Cattle Slaughter House Interior, Hong Kong,” 1894. The National Archives of the UK (TNA): Public Record Office (PRO), Kew, Colonial Office Records (CO), Series 1069/446 (23). | Mounted black-and-white photograph lettered “Cattle Slaughter House (Interior).” An empty hall with a wet floor, timber roof beams and posts, overhead rails with hanging chains, and wheeled winches in the middle of the room. |
| PDF 276 (printed 263) | The Chinese Food Pagoda, 2016. The left side of the pagoda’s second-highest tier represents dairy products. Used with permission from Chinese Nutrition Society, 2016 Dietary Guideline for Chinese (Zhongguo jumin shanshi zhinan 2016) (Beijing: People’s Medical Publishing House, 2016). | Chinese Food Pagoda, 2016, labeled in Chinese: a five-tiered pagoda of foods, narrowing toward the top. From the bottom: grains, tubers and legumes; vegetables and fruits; meat, fish and eggs; dairy products on the left of the second-highest tier, with beans and nuts beside them; and a small top tier with a measuring cup and spoon for seasonings and fats. Beside the pagoda are a running figure, a glass of water and a recommendation of 6,000 steps of activity a day. |
| PDF 286 (printed 273) | The Food Guide Pyramid of the United States Department of Agriculture, 1992. Dairy products are located on the left-hand side of the second-highest tier, just as in the later Chinese food pagoda. Courtesy of the U.S. Department of Agriculture. | United States Department of Agriculture Food Guide Pyramid, a guide to daily food choices. Long description: From the base upward: bread, cereal, rice and pasta group, 6–11 servings; vegetable group, 3–5 servings, and fruit group, 2–4 servings; milk, yogurt and cheese group, 2–3 servings, on the left, and meat, poultry, fish, dry beans, eggs and nuts group, 2–3 servings, on the right; at the tip, fats, oils and sweets, to be used sparingly. A key marks naturally occurring and added fat and added sugars. Text below advises starting with plenty of breads, cereals, rice, pasta, vegetables and fruits, adding two to three servings each from the milk and meat groups, and going easy on the foods in the tip. |
| PDF 293 (printed 280) | 2016 Balanced Diet Plate for Chinese. Used with permission from Chinese Nutrition Society, 2016 Dietary Guideline for Chinese (Zhongguo jumin shanshi zhinan 2016) (Beijing: People’s Medical Publishing House, 2016). | Chinese Balanced Diet Plate, 2016, labeled in Chinese. A round plate is divided by curving lines into four parts: larger sections for grains and tubers and for vegetables, and smaller sections for fish, meat, eggs and soy foods and for fruit. A cup marked “milk” in Chinese stands beside the plate, with chopsticks and a spoon. |

7 of these figures also had the old alt text as their spoken text, and a screen reader would still have said it. It was taken away: PDF 106 (printed 93), PDF 155 (printed 142), PDF 202 (printed 189), PDF 204 (printed 191), PDF 276 (printed 263), PDF 286 (printed 273), PDF 293 (printed 280).

### 4. Headings

Labels and subtitles read as part of their chapter's title:

| Page | Text | Heading as read now |
|---|---|---|
| PDF 4 (printed iii) | THE CONSTRUCTION OF NUTRITION AND HEALTH IN MODERN ASIA | Moral Foods THE CONSTRUCTION OF NUTRITION AND HEALTH IN MODERN ASIA |
| PDF 34 (printed 21) | Part I | Part I GOOD FOODS |
| PDF 122 (printed 109) | Part II | Part II BAD FOODS |
| PDF 212 (printed 199) | Part III | Part III MORAL FOODS |
| PDF 14 (printed 1) | Food and Health: Fortification and Modern Asian State Making | Introduction Food and Health: Fortification and Modern Asian State Making |
| PDF 36 (printed 23) | Rice as Self in Japan and Malaysia | 1 Health, Wealth, and Solidarity Rice as Self in Japan and Malaysia |
| PDF 60 (printed 47) | Soybean Milk and the Fashioning of a Chinese Dairy Alternative | 2 Confronting the Cow Soybean Milk and the Fashioning of a Chinese Dairy Alternative |
| PDF 79 (printed 66) | Motherhood and Breastfeeding in Modern Japan | 3 Moral Responsibility for Nutritional Milk Motherhood and Breastfeeding in Modern Japan |
| PDF 102 (printed 89) | Chinese Nutrition Experiments during World War II | 4 Eating Well for Survival Chinese Nutrition Experiments during World War II |
| PDF 124 (printed 111) | Moral Foods in British India | 5 The Good, the Bad, and the Toxic Moral Foods in British India |
| PDF 143 (printed 130) | Trajectories of Three Grains in Modern South Korea | 6 The Good, the Bad, and the Foreign Trajectories of Three Grains in Modern South Korea |
| PDF 163 (printed 150) | Moralizing Confections in Japan, 1890–1930 | 7 Snacking, Health, Modernity Moralizing Confections in Japan, 1890–1930 |
| PDF 186 (printed 173) | Food and the Medicine of Modern Hygiene in Colonial Hong Kong | 8 Bad Meat Food and the Medicine of Modern Hygiene in Colonial Hong Kong |
| PDF 214 (printed 201) | Changing Perception of Tea’s Effects on the Body | 9 Becoming Healthy Changing Perception of Tea’s Effects on the Body |
| PDF 234 (printed 221) | Two Republican Projects | 10 To Build or to Transform Vegetarian China Two Republican Projects |
| PDF 254 (printed 241) | Changing Perceptions of Foods in Chinese Medicine | 11 From Civilizing Foods for Nourishing Life to a Global Traditional Chinese Medicine Dietetics Changing Perceptions of Foods in Chinese Medicine |
| PDF 275 (printed 262) | Lactose Intolerance and the Rise of Milk Culture in China | 12 Good Food, Bad Bodies Lactose Intolerance and the Rise of Milk Culture in China |

Spoken text set by the AI (should match what is printed):

| Page | Text |
|---|---|
| PDF 6 (printed v) | Acknowledgments ix |

### 5. Elements Retyped by the AI (108)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 2 (printed i) | Moral Foods | H1 | P |
| PDF 6 (printed v) | Contents | H1 | H2 |
| PDF 10 (printed ix) | Acknowledgments | H1 | H2 |
| PDF 12 (printed xi) | Moral Foods | H1 | P |
| PDF 14 (printed 1) | Introduction | H1 | H2 |
| PDF 16 (printed 3) | Healthy Societies and Modern Asian Food Systems | H2 | H3 |
| PDF 19 (printed 6) | The Moralities of Asian Foods | H2 | H3 |
| PDF 23 (printed 10) | Overview and Structure of Book | H2 | H3 |
| PDF 28 (printed 15) | Notes | ENH | H3 |
| PDF 34 (printed 21) | GOOD FOODS | H1 | H2 |
| PDF 36 (printed 23) | 1 Health, Wealth, and Solidarity | H1 | H3 |
| PDF 37 (printed 24) | “Rice as Self” | H2 | H4 |
| PDF 40 (printed 27) | Japan’s Ideology of Rice | H2 | H4 |
| PDF 44 (printed 31) | How Malaysia Became a Rice-Farming Nation | H2 | H4 |
| PDF 51 (printed 38) | Rice in National (or Nationalist) Cuisine | H2 | H4 |
| PDF 55 (printed 42) | The Poison in the Diet? | H2 | H4 |
| PDF 56 (printed 43) | Body Politics | H2 | H4 |
| PDF 57 (printed 44) | Notes | ENH | H4 |
| PDF 60 (printed 47) | 2 Confronting the Cow | H1 | H3 |
| PDF 61 (printed 48) | The Milky Way | H2 | H4 |
| PDF 64 (printed 51) | Milk as Wealth and Power | H2 | H4 |
| PDF 67 (printed 54) | Milk for Growth | H2 | H4 |
| PDF 72 (printed 59) | Soy as the Other Milk | H2 | H4 |
| PDF 74 (printed 61) | Notes | ENH | H4 |
| PDF 79 (printed 66) | 3 Moral Responsibility for Nutritional Milk | H1 | H3 |
| PDF 80 (printed 67) | Wet Nurses and Breastfeeding Practices before the Meiji Period | H2 | H4 |
| PDF 83 (printed 70) | New Meiji Milk Substitutes: Cow, Condensed, and Soy Milks and “Infant Formulas” | H2 | H4 |
| PDF 87 (printed 74) | Construction of Modern Motherhood and the Hierarchy of Milks | H2 | H4 |
| PDF 90 (printed 77) | Mishima Michiyoshi and Duties of a Mother (1889) | H2 | H4 |
| PDF 93 (printed 80) | Breastfeeding and Social Surveys | H2 | H4 |
| PDF 96 (printed 83) | Concluding Thoughts | H2 | H4 |
| PDF 98 (printed 85) | Notes | ENH | H4 |
| PDF 102 (printed 89) | 4 Eating Well for Survival | H1 | H3 |
| PDF 103 (printed 90) | Unsettled Nutritional Studies in Prewar China | H2 | H4 |
| PDF 105 (printed 92) | Nutritional Research for Strong Soldiers in Wartime China | H2 | H4 |
| PDF 107 (printed 94) | The First Survey of Military Diet | H2 | H4 |
| PDF 109 (printed 96) | The “Malnutrition” of American Provisions to Chinese Soldiers | H2 | H4 |
| PDF 111 (printed 98) | Adjustment and Compromise | H2 | H4 |
| PDF 115 (printed 102) | Concluding Remarks | H2 | H4 |
| PDF 116 (printed 103) | Notes | ENH | H4 |
| PDF 122 (printed 109) | BAD FOODS | H1 | H2 |
| PDF 124 (printed 111) | 5 The Good, the Bad, and the Toxic | H1 | H3 |
| PDF 126 (printed 113) | Toxic Foods | H2 | H4 |
| PDF 130 (printed 117) | Rice and Morality | H2 | H4 |
| PDF 138 (printed 125) | Conclusion | H2 | H4 |
| PDF 139 (printed 126) | Notes | ENH | H4 |
| PDF 143 (printed 130) | 6 The Good, the Bad, and the Foreign | H1 | H3 |
| PDF 144 (printed 131) | Rice, Barley, and Wheat in Premodern Korea | H2 | H4 |
| PDF 145 (printed 132) | The Stigmatization of White Rice through Modern Nutritional Science | H2 | H4 |
| PDF 146 (printed 133) | Transplanted Fear of Deficiency Diseases | H2 | H5 |
| PDF 147 (printed 134) | Wartime Austerity and the Mobilization of Nutritional Science | H2 | H5 |
| PDF 149 (printed 136) | The Sudden Abundance of Wheat in Postwar South Korea | H2 | H4 |
| PDF 149 (printed 136) | The PL480 and Influx of American Wheat | H2 | H5 |
| PDF 150 (printed 137) | The Era of Bunsik, with Reluctance and Reservation | H2 | H5 |
| PDF 152 (printed 139) | The “Green Revolution in Korea” and the Unexpected Demise of Barley | H2 | H4 |
| PDF 152 (printed 139) | The Self-Sufficiency of Rice, and Its Cost | H2 | H5 |
| PDF 153 (printed 140) | The Unnoticed and Unworried Decline in Barley Production | H2 | H5 |
| PDF 154 (printed 141) | Wheat as the New “Second Staple” | H2 | H4 |
| PDF 154 (printed 141) | Reinterpretation of Wheat as the Prestigious Western Foodstuff | H2 | H5 |
| PDF 156 (printed 143) | Ambivalence about the Foreignness of Wheat | H2 | H5 |
| PDF 158 (printed 145) | Another Unnoticed Foreign Player | H2 | H4 |
| PDF 158 (printed 145) | “Good Grain” and “Bad Grain”? | H2 | H4 |
| PDF 159 (printed 146) | Notes | ENH | H4 |
| PDF 163 (printed 150) | 7 Snacking, Health, Modernity | H1 | H3 |
| PDF 164 (printed 151) | Constructing “Good” and “Bad” Confections in the 1890s | H2 | H4 |
| PDF 170 (printed 157) | The Moral Responsibility of Providing “Good” Confections in the Early Twentieth Century | H2 | H4 |
| PDF 177 (printed 164) | Manufacturing “Good” Confections, Policing “Bad” Confections in the 1910s and 1920s | H2 | H4 |
| PDF 181 (printed 168) | The Limits of Moralization | H2 | H4 |
| PDF 183 (printed 170) | Notes | ENH | H4 |
| PDF 186 (printed 173) | 8 Bad Meat | H1 | H3 |
| PDF 187 (printed 174) | Tainted Consumables | H2 | H4 |
| PDF 190 (printed 177) | Hygiene and the Regulation of Food | H2 | H4 |
| PDF 193 (printed 180) | Cowboys in the Tropics: The Dairy Farm Company | H2 | H4 |
| PDF 199 (printed 186) | Slaughterhouse and Market | H2 | H4 |
| PDF 204 (printed 191) | Food and Colonial Governance | H2 | H4 |
| PDF 206 (printed 193) | Notes | ENH | H4 |
| PDF 212 (printed 199) | MORAL FOODS | H1 | H2 |
| PDF 214 (printed 201) | 9 Becoming Healthy | H1 | H3 |
| PDF 216 (printed 203) | Traditional Medical Theories in China and Japan | H2 | H4 |
| PDF 221 (printed 208) | Changing Perspectives | H2 | H4 |
| PDF 225 (printed 212) | Importation of Scientific Analysis in China and Japan | H2 | H4 |
| PDF 228 (printed 215) | “Tea Is Healthy” | H2 | H4 |
| PDF 230 (printed 217) | Conclusion | H2 | H4 |
| PDF 231 (printed 218) | Notes | ENH | H4 |
| PDF 234 (printed 221) | 10 To Build or to Transform Vegetarian China | H1 | H3 |
| PDF 236 (printed 223) | Modern Life-Nourishing Vegetarianism | H2 | H4 |
| PDF 240 (printed 227) | Vegetarianism Modern | H2 | H4 |
| PDF 243 (printed 230) | Crippling Protein-Deficient Vegetarianism | H2 | H4 |
| PDF 247 (printed 234) | Abortive Vegetarian Modernity? | H2 | H4 |
| PDF 248 (printed 235) | Notes | ENH | H4 |
| PDF 254 (printed 241) | 11 From Civilizing Foods for Nourishing Life to a Global Traditional Chinese Medicine Dietetics | H1 | H3 |
| PDF 258 (printed 245) | Fei Boxiong: Distilling the Quintessence of Medicine and Dietetics in Late Imperial China | H2 | H4 |
| PDF 261 (printed 248) | Food as Medicine: Fei Boxiong’s Formulas and Style of Medical Practice | H2 | H4 |
| PDF 263 (printed 250) | Medicine as Food: The Materia Medica of Appraised Foods | H2 | H4 |
| PDF 266 (printed 253) | Food, Medicine, and Nourishing of Life | H2 | H4 |
| PDF 268 (printed 255) | Global Chinese Dietetics in the Twenty-First Century | H2 | H4 |
| PDF 270 (printed 257) | Conclusion | H2 | H4 |
| PDF 272 (printed 259) | Notes | ENH | H4 |
| PDF 275 (printed 262) | 12 Good Food, Bad Bodies | H1 | H3 |
| PDF 278 (printed 265) | Milk in Traditional Chinese Cuisine, Medicine, and Dietetics | H2 | H4 |
| PDF 281 (printed 268) | From “Eat What You Are” to “You Are What You Eat”: Milk and Dietary Determinism in Modern Asia | H2 | H4 |
| PDF 283 (printed 270) | The Growth of Milk Consumption and Production in China | H2 | H4 |
| PDF 287 (printed 274) | Making Bodies Bad: The Invention of Lactose Intolerance | H2 | H4 |
| PDF 293 (printed 280) | Notes | ENH | H4 |
| PDF 298 (printed 285) | Glossary | H1 | H2 |
| PDF 306 (printed 293) | Bibliography | H1 | H2 |
| PDF 344 (printed 331) | Contributors | H1 | H2 |
| PDF 348 (printed 335) | Index | H1 | H2 |

### 6. Text a Screen Reader Could Not Reach (before this run)

1 pages had text outside the tag tree: 0 orphan runs (marked, but no tag owns them) and 26 untagged runs. Running heads and page numbers among them can be hidden as decoration; real content must be added to the tag tree by a person. After this run: 0 untagged characters, 0 orphan runs remain: not met by the original; nothing was damaged.

Pages: PDF 5 (printed iv)

### 7. Hidden from Screen Readers (artifacts)

- Rule 1, "running head, contents": text matching `vi ?Contents|vi|Contents` on PDF 7 (printed vi) (top band)
  - Hid 1 line on PDF 7 (printed vi).
- Rule 2, "running head, contents": text matching `Contents ?vii|Contents|vii` on PDF 8 (printed vii) (top band)
  - Hid 1 line on PDF 8 (printed vii).
- Rule 3, "running head, introduction": text matching `2 ?Introduction|2|Introduction` on PDF 15 (printed 2) (top band)
  - Hid 1 line on PDF 15 (printed 2).
- Rule 4, "running head, authors": text matching `Caldwell and Leung ?3|Caldwell and Leung|3` on PDF 16 (printed 3) (top band)
  - Hid 1 line on PDF 16 (printed 3).
- Rule 5, "running head, index": text matching `336 ?Index|336|Index` on PDF 349 (printed 336) (top band)
  - Hid 1 line on PDF 349 (printed 336).
- Rule 6, "running head, index": text matching `Index ?337|Index|337` on PDF 350 (printed 337) (top band)
  - Hid 1 line on PDF 350 (printed 337).
- Rule 7, "page number, front matter": text matching `v` on PDF 6 (printed v) (bottom band)
  - Hid 1 line on PDF 6 (printed v).
- Rule 8, "page numbers": text matching `\d{1,3}` on PDF 14–348 (printed 1–335) (bottom band)
  - Hid 3 lines on PDF 14 (printed 1), PDF 79 (printed 66), PDF 348 (printed 335).
  - Already hidden before this run on PDF 36 (printed 23), PDF 60 (printed 47), PDF 102 (printed 89), PDF 124 (printed 111), PDF 143 (printed 130), PDF 163 (printed 150), PDF 186 (printed 173), PDF 214 (printed 201), PDF 234 (printed 221), PDF 254 (printed 241), PDF 275 (printed 262), PDF 298 (printed 285), PDF 306 (printed 293), PDF 344 (printed 331) (not counted).
  - Matched nothing on PDF 15–35 (printed 2–22), PDF 37–59 (printed 24–46), PDF 61–78 (printed 48–65), PDF 80–101 (printed 67–88), PDF 103–123 (printed 90–110), PDF 125–142 (printed 112–129), PDF 144–162 (printed 131–149), PDF 164–185 (printed 151–172), PDF 187–213 (printed 174–200), PDF 215–233 (printed 202–220), PDF 235–253 (printed 222–240), PDF 255–274 (printed 242–261), PDF 276–297 (printed 263–284), PDF 299–305 (printed 286–292), PDF 307–343 (printed 294–330), PDF 345–347 (printed 332–334) (not counted).

### 8. Reading Order Changes

Listen through these spots with a screen reader.

- Figure on PDF 106 (printed 93) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 107 (printed 94))
- Caption or note of the figure on PDF 106 (printed 93) moved to read with its page (it read after PDF 343 (printed 330); now after PDF 106 (printed 93))
- Figure on PDF 155 (printed 142) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 156 (printed 143))
- Figure on PDF 202 (printed 189) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 202 (printed 189))
- Figure on PDF 204 (printed 191) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 205 (printed 192))
- Figure on PDF 276 (printed 263) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 277 (printed 264))
- Figure on PDF 286 (printed 273) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 286 (printed 273))
- Figure on PDF 293 (printed 280) moved to read with its page (it read after PDF 356 (printed 343); now after PDF 293 (printed 280))

### 9. Untagged Paths (rules, borders, lines)

12 paths drawn outside any tag were marked as decoration: none of them carries text, an image or a link, and none touches untagged text or images.

### 10. Untagged Content (2 objects)

Drawn content that is neither tagged nor marked as decoration (content reused on several pages counts once). Not changed by the pipeline; a person decides whether each is real content (tag it) or decoration (artifact it). Pages with the most:

- PDF 5 (printed iv): 2 image

### 11. Spoken Text (ActualText) Checked Against the Print (1 accepted with differences, 0 rejected)

A spoken text may differ from the printed characters only in spacing, letter case and line-end hyphens (sponsor rule 1). Accepted ones that differ are listed so a person can listen to them; rejected ones added or changed words or punctuation.

- Accepted, PDF 6 (printed v): the text in the PDF reads "Acknowl edgments ix" → spoken "Acknowledgments ix". Applied to “Acknowl edgments” only.

### 12. Text a Running-head or Page-number Rule Matched But Left Visible (6)

A rule for the top or bottom band hides a run only when everything else on that line is matched too. These runs matched the rule but share their line with other text (for example a note number in the first line of body text), so they were left as they are. Such a line is usually part of the text, but it can be a running head that shares its line with a page number. They are listed here and not counted.

- PDF 51 (printed 38): rule 8, "page numbers" matched "48" on the line "in the making. Its trajectory resembles that of France, say, or Spain,48"
- PDF 71 (printed 58): rule 8, "page numbers" matched "55" on the line "infant feeding programs.55"
- PDF 137 (printed 124): rule 8, "page numbers" matched "54" on the line "moral inferiority.54"
- PDF 188 (printed 175): rule 8, "page numbers" matched "12" on the line "linity.12 As the American neurologist George Miller Beard declared in his"
- PDF 195 (printed 182): rule 8, "page numbers" matched "45" on the line "tropical kitchen, were singled out as a particular “abomination.”45"
- PDF 196 (printed 183): rule 8, "page numbers" matched "53" on the line "follow a resumption of ‘salt junk’ and rum.”53"

### 13. Links Whose Description Was Only a URL (9, and 1 address that looks broken)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed. A link to a Creative Commons licence says the licence's name, as the page prints it, both in its description and in the alt text of its tag.

| Page | URL | Description now |
|---|---|---|
| PDF 5 (printed iv) | http://www.knowledgeunlatched.org | More information about the initiative and links to the open-access version can be found at. |
| PDF 5 (printed iv) | https://creativecommons.org/licenses/by-nc-nd/4.0/ | Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0) |
| PDF 101 (printed 88) | http://www.mhlw.go.jp. | Ministry of Health, Labour, and Welfare, accessed April 1, 2017, 4 Eating Well for Survival Chinese Nutrition Experiments during World War IIMichael Shiyung LiuWar has an enormous impact on human health. |
| PDF 231 (printed 218) | http://www.telegraph.co.uk | For example, see Luisa Dillner, “Is Drinking Tea Bad for You?” Guardian, April 1, 2013, “Tea: Is It Good or Bad for You?” Telegraph, June 18, 2010,5. |
| PDF 233 (printed 220) | http://www.cbc.ca | Megan Griffith-Greene, “Pesticide Traces in Some Tea Exceed Allowable Limits,” CBC News, March 8, 2014, 10 To Build or to Transform Vegetarian China Two Republican ProjectsAngela Ki Che LeungMeat avoidance had an important place in Chinese dietary prac-tices, not only as a Buddhist food taboo but also as a popular food ritual.1 It was ambiguous in the dietetic tradition of the literati elite, often called “life-nurturing” (yangsheng) practices, for the maintenance of the individual’s somatic vitality, intellectual acuity, and spiritual fulfilment. |
| PDF 274 (printed 261) | http://www.nobelprize.org | “Youyou Tu—Facts,” Nobelprize.org, accessed December 9, 2015,35. |
| PDF 293 (printed 280) | http://news.xinhuanet.com | Zhao Cheng and Huang Huo, “Wen Jiabao Chongqing kaocha: Rang meige Zhongguoren mei tian he shang yi jin nai,” Xinhua, April 24, 2006,2. |
| PDF 293 (printed 280) | http://www.cnsoc.org | Hexin tuijian ji zhaiyao,” Chinese Nutrition Society, accessed September 26, 2016,3. |
| PDF 343 (printed 330) | http://www.cnsoc.org | Chinese Nutrition Society, accessed September 26, 2016. |

Link addresses that look broken (listed, not changed):

- PDF 101 (printed 88): `http://www.mhlw.go.jp.`: the address ends with punctuation or an unmatched closing bracket from the printed text; probably broken

### 14. Empty Tags (8 removed, 0 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 4 TNI, 3 P, 1 Note
- Empty Note (page: not on this tag) removed (no content under them)

### 15. Tag-tree Index Entries Cleared (1)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed.

- IDTree: "note-0838" (Note)

### 16. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Pages are from the first places veraPDF lists for each rule, so a rule may fail on more pages. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 4 rules failing (the AI can act on 1, the pipeline on 3, only a person on 0). After: 1.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

| Rule | WCAG | What it checks | Who fixes | Before | After | Status | Pages (after, else before) |
|---|---|---|---|---:|---:|---|---|
| ISO 14289-1 7.1-3 | 1.3.1 | Content shall be marked as Artifact or tagged as real content e.g. "Content is neither marked as Artifact nor tagged as real content" | the AI (`artifacts`) | 273 | 2 | still failing | PDF 5 (printed iv) |
| ISO 14289-1 7.18.5-1 | 2.4.4, 4.1.2 | Links shall be tagged according to ISO 32000-1:2008, 14.8.4.4.2, Link Element | the pipeline | 2897 | 0 | fixed | PDF 5 (printed iv), PDF 6 (printed v), PDF 8 (printed vii), PDF 14 (printed 1), PDF 15 (printed 2), PDF 16 (printed 3), PDF 17 (printed 4), PDF 18 (printed 5), PDF 19 (printed 6), PDF 20 (printed 7), PDF 21 (printed 8), PDF 22 (printed 9), PDF 23 (printed 10), PDF 27 (printed 14), PDF 36 (printed 23), PDF 37 (printed 24), PDF 38 (printed 25), PDF 39 (printed 26), PDF 40 (printed 27), PDF 41 (printed 28), PDF 42 (printed 29), PDF 43 (printed 30), PDF 44 (printed 31), PDF 45 (printed 32), PDF 46 (printed 33), PDF 47 (printed 34), PDF 48 (printed 35), PDF 49 (printed 36), PDF 50 (printed 37), PDF 51 (printed 38), PDF 52 (printed 39), PDF 53 (printed 40), PDF 54 (printed 41), PDF 55 (printed 42), PDF 56 (printed 43), PDF 57 (printed 44), PDF 60 (printed 47), PDF 62 (printed 49), PDF 63 (printed 50), PDF 64 (printed 51), PDF 65 (printed 52), PDF 66 (printed 53), PDF 67 (printed 54), PDF 68 (printed 55), PDF 69 (printed 56), PDF 70 (printed 57), PDF 71 (printed 58), PDF 72 (printed 59), PDF 73 (printed 60), PDF 78 (printed 65), PDF 79 (printed 66), PDF 80 (printed 67), PDF 81 (printed 68), PDF 82 (printed 69), PDF 83 (printed 70), PDF 84 (printed 71), PDF 85 (printed 72), PDF 86 (printed 73), PDF 87 (printed 74), PDF 88 (printed 75), PDF 89 (printed 76), PDF 90 (printed 77), PDF 91 (printed 78), PDF 92 (printed 79), PDF 93 (printed 80), PDF 94 (printed 81), PDF 95 (printed 82), PDF 96 (printed 83), PDF 97 (printed 84), PDF 98 (printed 85), PDF 101 (printed 88), PDF 102 (printed 89), PDF 103 (printed 90), PDF 104 (printed 91), PDF 105 (printed 92), PDF 106 (printed 93), PDF 107 (printed 94), PDF 108 (printed 95), PDF 109 (printed 96), PDF 110 (printed 97), PDF 111 (printed 98), PDF 112 (printed 99), PDF 113 (printed 100), PDF 114 (printed 101), PDF 115 (printed 102), PDF 116 (printed 103), PDF 124 (printed 111), PDF 125 (printed 112), PDF 126 (printed 113), PDF 127 (printed 114), PDF 128 (printed 115), PDF 129 (printed 116), PDF 130 (printed 117), PDF 131 (printed 118), PDF 132 (printed 119), PDF 133 (printed 120), PDF 134 (printed 121), PDF 135 (printed 122), PDF 136 (printed 123), PDF 137 (printed 124), PDF 138 (printed 125), PDF 143 (printed 130), PDF 144 (printed 131), PDF 145 (printed 132), PDF 146 (printed 133), PDF 147 (printed 134), PDF 148 (printed 135), PDF 149 (printed 136), PDF 150 (printed 137), PDF 151 (printed 138), PDF 152 (printed 139), PDF 153 (printed 140), PDF 154 (printed 141), PDF 155 (printed 142), PDF 157 (printed 144), PDF 158 (printed 145), PDF 163 (printed 150), PDF 164 (printed 151), PDF 165 (printed 152), PDF 166 (printed 153), PDF 167 (printed 154), PDF 168 (printed 155), PDF 169 (printed 156), PDF 171 (printed 158), PDF 172 (printed 159), PDF 173 (printed 160), PDF 174 (printed 161), PDF 175 (printed 162), PDF 176 (printed 163), PDF 177 (printed 164), PDF 178 (printed 165), PDF 179 (printed 166), PDF 180 (printed 167), PDF 181 (printed 168) |
| ISO 14289-1 6.2-1 | 1.3.1 | The document catalog dictionary shall include a MarkInfo dictionary containing an entry, Marked, whose value shall be true | the pipeline (1 changed) | 1 | 0 | fixed | page: not on this tag |
| ISO 14289-1 7.18.3-1 | 2.4.3 | Every page on which there is an annotation shall contain in its page dictionary the key Tabs, and its value shall be S | the pipeline (1 changed) | 1 | 0 | fixed | PDF 5 (printed iv) |

### 17. Deferred by the AI

- **The copyright page, including the publication and Library of Congress cataloging information, has no tags, so a screen reader may skip it. It needs to be tagged by hand.**: This is real content, so it cannot be hidden as decoration. [PDF 5 (printed iv)]
- **On the last contents page, the entries for Glossary, Bibliography and Index may be read with their page numbers, or parts of them, in the wrong order. The reading of these lines should be checked and corrected.**: The text in the file is stored in a different order from the printed line. [PDF 8 (printed vii)]
- **Each of these figures also carries replacement text that repeats its caption. A screen reader may speak it instead of the figure description, so the replacement text should be removed from the figures.**: The new descriptions may not be heard while the replacement text remains, and the caption may be read twice. [PDF 106 (printed 93), PDF 155 (printed 142), PDF 202 (printed 189), PDF 204 (printed 191), PDF 276 (printed 263), PDF 286 (printed 273), PDF 293 (printed 280)]
- **The large opening initial of each chapter may be read apart from the rest of its word, or out of place. Each chapter opening should be checked with a screen reader.**: The first paragraph of these chapters is stored without its first letter. [PDF 14 (printed 1), PDF 36 (printed 23), PDF 60 (printed 47), PDF 79 (printed 66), PDF 102 (printed 89), PDF 124 (printed 111), PDF 143 (printed 130), PDF 163 (printed 150), PDF 186 (printed 173), PDF 214 (printed 201), PDF 234 (printed 221), PDF 254 (printed 241), PDF 275 (printed 262)]

Reviewer note from the AI: Headings are nested as: book title, then parts and front and back matter, then chapters, sections and subsections. Sections and the Notes heading of the Introduction sit one level higher than those in the numbered chapters. The lettering on the photograph at PDF 202 (printed 189) reads “Shops, Upper Floor”, while the book's caption says “Ground Floor”. The figure description follows the photograph, and the published caption is unchanged, so the editors may wish to know of the difference.

### 18. Deferred by the Pipeline

- **1,020 runs of text only in Han characters (used in Chinese, and as kanji in Japanese and hanja in Korean)** have no language tag: the language step, which names their language, was not run.

### 19. Language Tags

Words and passages in another language get a language tag, so a screen reader switches to that language's voice (WCAG 3.1.2). Tags from the language step are decided by a person; kana and Hangul are tagged by a fixed rule.

Runs of kana tagged Japanese by the fixed rule: 167
Runs of Hangul tagged Korean by the fixed rule: 150

## What Was Changed

| Change | Count |
|---|---:|
| document: marked as tagged | 1 |
| leftover text: untagged text on a page with no tags, tagged as paragraphs | 20 |
| artifact: "page number, front matter" | 1 |
| artifact: "running head, contents" | 5 |
| artifact: "page numbers" | 3 |
| artifact: "running head, introduction" | 2 |
| artifact: "running head, authors" | 3 |
| artifact: "running head, index" | 4 |
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| heading: a label or subtitle joined to its title | 17 |
| retype → P | 2 |
| retype → H2 | 10 |
| retype → H3 | 16 |
| retype → H4 | 72 |
| retype → H5 | 8 |
| figure: alt text | 7 |
| figure: old alt text taken out of its spoken text | 7 |
| figure: caption tied (figure moved out of its paragraph) | 7 |
| contents: TOC entries | 34 |
| contents: TOC built | 1 |
| notes: Note with /ID | 838 |
| language: ja Span | 166 |
| language: ko Span | 150 |
| language: ja on existing Span | 1 |
| links: /Contents set | 2963 |
| links: new Link element created | 2894 |
| links: wraps its text | 856 |
| links: joined existing Link | 69 |
| links: placed after shared text | 2038 |
| links: URL-only description replaced by the sentence around it | 8 |
| links: named by the licence printed beside them | 1 |
| order: figure moved to its page | 7 |
| order: caption moved to its figure | 1 |
| contents: entry wrapped in Reference | 34 |
| order: empty container removed | 10 |
| figure: whole page wrapped as one Figure | 1 |
| figure: alt text from the work order (page figure) | 1 |
| structure: empty tag removed (proven empty) | 8 |
| artifact: untagged path with no content (rule, border, line) | 12 |
| spoken text: placed on the corrected words | 1 |
| hyphens: word joined across a line end (spoken text) | 1556 |
| split words: word joined inside a line (spoken text) | 1 |
| back matter: bibliography entry tagged BibEntry | 664 |
| back matter: index wrapped in Index | 1 |
| links: named by their own contents entry | 40 |
| tag tree index: entries repaired | 1 |
| tag tree index: entries pointing outside the tree removed (IDTree) | 1 |
| tab order: /Tabs /S set on pages with annotations | 1 |

Line-end hyphens (checklist 3.3): 1,556 of 1,656 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 100 are left as printed (61 keep their hyphen; 20 can't be told by the word list or the book; 19 were refused by a check).

Words split inside a line: 1 of 2 words the publisher drew with a marked space inside them are given their whole spelling as spoken text, so a screen reader reads them whole; 1 is left as printed (1 was refused by a check). 6 other marked spaces the publisher drew sit between words (a second space, after a dash or a line-end hyphen) and need no change.

## Accessibility Evaluation

A person evaluates this version of `moralfoods_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `moralfoods_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
