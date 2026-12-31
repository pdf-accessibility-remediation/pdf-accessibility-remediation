# Remediation Review: northkorea.pdf

Result: `northkorea_remediated.pdf`

239 pages · run December 30, 2026, at 7:56 PM · model `anthropic/claude-sonnet-5.6` · work-order prompt v21 (708c76b1c913bb01) · AI cost $0.124 ($0.0005 per page), from the original AI request on December 30, 2026 · this run: no new AI request · tokens: saved reply reused, not counted

Intake: none (already tagged)

Libraries: python 3.13.9 · pikepdf 10.5.1 · pdfplumber 0.11.9 · pypdfium2 5.7.1 · pillow 13.0.0 · fonttools 4.62.1

Time: intake 1.2s · audit 32.8s · reuse saved reply 1.6s · apply 33.5s · verify 50.0s · total 119.1s

## Overview

[Open the dashboard](review.html)

**Status:** Not Ready

**Ready to ship?**
- Work Order Approval: Not Approved (applied without a review)
- ✓ OCR Text Approval: Not Applicable
- ✓ Safety Checks: Passed
- Language Tags: Not Done (the language step was turned off)
- Accessibility Evaluation: Not Completed

**Safety checks:** OK ✔ pages look the same · OK ✔ text unchanged · OK ✔ all content tagged or decoration · OK ✔ tag-tree index points into the tree · OK ✔ every font readable  
**Needs a person:** 10 (2 deferred by the AI · 1 deferred by the pipeline · 7 CHECK rows)  
**AI decisions:** 72 in the work order, applied without review by a person  
**Fixed automatically (no AI):** tag-tree index entries 1,994 · links tied and described 1,963 · link descriptions that were only a URL 26 · empty tags removed 13 · title shown in the window 1  
**veraPDF (WCAG 2.2 machine checks):** 0 WCAG rules failing before (0 places) → 0 after (0 places) · 0 newly failing · 11 rules not checked

Automated checks are evidence, not sign-off.

| Top issues | Pages | Where |
|---|---|---|
| 1 empty tag kept (13 removed): something refers to it, or it carries settings of its own (listed under "Empty Tags") | see §7 | [§7](#7-empty-tags-13-removed-1-kept) |
| Captions not grouped with their figure: PDF 75 (printed 62): 2 captions | PDF 75 (printed 62) | [§9](#9-structure-left-for-a-person) |
| 2 links whose only text is a web address (PDF 213 (printed 200)) | PDF 213 (printed 200) | [§6](#6-links-whose-description-was-only-a-url-28) |
| Elements outside the document's main container: 773 elements sitting at the top level | see Automated Checks | [Automated Checks](#automated-checks) |
| Work-order decisions not applied: 1 section move (2 sections were found on the pages the move names, so the right one is not certain) | PDF 5 (printed iv) | [§14](#14-decisions-not-applied-1) |
| … and 5 more | | §4, §11, §12, §13 |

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
| Empty tags removed when proven empty | **CHECK** | 13 removed · 1 kept: something refers to them or they carry an attribute (listed under "Empty Tags") |
| Tag-tree index points only into the tree | OK | 0 dangling entries · 0 stale entries (marked content no longer drawn) |
| No empty tables | OK | none |
| No empty tags | OK | 0 empty tags |
| No paragraph holding only figures | OK | none |
| Every caption grouped with its figure | **CHECK** | PDF 75 (printed 62): 2 captions |
| No link whose only text is a URL | **CHECK** | 2: PDF 213 (printed 200) |
| Tag tree consistent | OK | 0 missing · 0 mismatched |
| All marked text reachable from the tag tree | OK | 0 orphan runs |
| One Document root | **CHECK** | Figure 2, P 707, H1 1, H2 10, TOC 1, H3 27, Caption 2, Table 2, L 3, H4 16, Div 1, Sect 1, Document 1 |
| Every link tied to its text and described | OK | 0 unresolved · 0 without description · 0 pointing to no annotation |
| No link nested inside another | OK | 0 |
| Headings: no skipped levels | OK | H1 1 · H2 11 · H3 27 · H4 16 |
| Headings: exactly one H1 (the title) | OK | 1 H1 (several H1s usually mean parts or chapters were not demoted) |
| Figures: none with empty or placeholder alt | OK | 3 figures, 0 placeholder |
| Every Note has a unique ID | OK | 0 notes · 0 without ID · 0 duplicate · 0 not in the ID tree |
| Bookmarks present (documents over 9 pages) | OK | 11 bookmarks |
| Model reply held one work order | OK | one |
| The pipeline applied every decision | **CHECK** | 1 rejected · 0 failed (listed under "Decisions Not Applied") |
| Nothing deferred by the pipeline | **CHECK** | 2 deferred (listed under "Deferred by the Pipeline") |
| Fonts: every glyph defined (no .notdef) | OK | none found |
| Fonts: every embedded font program could be read | OK | all read |
| Fonts: embedded and mapped to Unicode | **CHECK** | 1 not embedded · 0 without a character-to-text map |
| Tab order follows the tag structure on pages with links or other annotations | OK | 0 of 25 pages with annotations lack /Tabs /S |
| Characters with no Unicode value (checklist 3.6) | OK | 0 read-aloud characters with no Unicode value |
| Private-use characters (checklist 3.6) | OK | 0 read-aloud characters with private-use codes |
| Title and language set | OK | "Language and Truth in North Korea" · en-US |
| veraPDF WCAG 2.2 (machine): no WCAG failures | OK | before: 0 WCAG rules failed (0 places) → after: 0 WCAG rules failed (0 places) · 11 of the 107 rules not checked · 1 PDF/UA-only rules not counted |
| veraPDF: no rule newly failing or failing more often | OK | WCAG and PDF/UA rules: 0 fixed · 1 still failing · 0 newly failing |
| Alt text: none like a file name or repeated on many figures (1.1.1) | OK | 0 of 3 figures flagged |
| Tables: every table has header cells (1.3.1) | OK | none without |
| Reading order: no page jumps back up a column (1.3.2) | OK | 0 of 231 pages flagged |
| Reading order: no page in columns is read across them (1.3.2) | OK | 0 of 231 pages flagged |
| Reading order: no section moved away from its printed place by this run (1.3.2) | OK | 0 new · 1 already in the original, of 7 sections and blocks |
| Title is not a file name or placeholder (2.4.2) | OK | "Language and Truth in North Korea" |
| Link text: none like "click here" (2.4.4) | OK | 0 generic |
| Headings: none empty, very long or repeated in a row (2.4.6) | OK | 0 empty · 0 long · 0 repeated |
| Text contrast: none below the WCAG limit (1.4.3) | OK | none found on the 231 pages measured · 8 pages not measured: PDF 1 (printed Cover) is only a picture, PDF 3 (printed ii), PDF 7 (printed vi), PDF 13 (printed xii) and 4 more pages have mostly text that cannot be seen |

## For a Person to Check

### 1. Alt Text Written or Changed by the AI (3)

| Page | Before | After |
|---|---|---|
| PDF 1 (printed Cover) | Cover Page of Language and Truth in North Korea Author: Sonia Ryang | Book cover: Language and Truth in North Korea, by Sonia Ryang. An illustration of a man in a long coat, smiling with one arm raised, stands over a map of North Korea filled with the blue, red and red-star design of the national flag. The beige background carries faint Korean writing. |
| PDF 4 (printed iii) | Logo of University of Hawai‘i Press | University of Hawai‘i Press logo |
| PDF 5 (printed iv) | Creative Commons logo | Creative Commons license badge: CC BY-NC-ND (Attribution, NonCommercial, NoDerivatives) |

### 2. Elements Retyped by the AI (58)

Check each one is (or is not) a heading as decided.

| Page | Text | Before | After |
|---|---|---|---|
| PDF 2 (printed i) | LANGUAGE AND TRUTH IN NORTH KOREA | H1 | P |
| PDF 6 (printed v) | Contents | H1 | H2 |
| PDF 8 (printed vii) | Acknowledgments | H1 | H2 |
| PDF 12 (printed xi) | LANGUAGE AND TRUTH IN NORTH KOREA | H1 | P |
| PDF 14 (printed 1) | INTRODUCTION Truth | H1 | H2 |
| PDF 14 (printed 1) | Overture | H2 | H3 |
| PDF 17 (printed 4) | Dominant Discourse in North Korea | H2 | H3 |
| PDF 21 (printed 8) | Anthropology as Method | H2 | H3 |
| PDF 28 (printed 15) | Language as Formula | H2 | H3 |
| PDF 35 (printed 22) | Outline of Chapters | H2 | H3 |
| PDF 39 (printed 26) | CHAPTER 1 Purge | H1 | H2 |
| PDF 39 (printed 26) | Historical Background | H2 | H3 |
| PDF 43 (printed 30) | Language of the Purge | H2 | H3 |
| PDF 50 (printed 37) | Peers and Reviewers | H2 | H3 |
| PDF 56 (printed 43) | The Demise of Diversity | H2 | H3 |
| PDF 62 (printed 49) | CHAPTER 2 Words | H1 | H2 |
| PDF 62 (printed 49) | Linguistic Reforms | H2 | H3 |
| PDF 68 (printed 55) | The Guidebook | H2 | H3 |
| PDF 75 (printed 62) | Table 1. Hamgyeong dialect | H2 | Caption |
| PDF 75 (printed 62) | Table 2. Pyeongan dialect | H2 | Caption |
| PDF 76 (printed 63) | Juche and the Red Book | H2 | H3 |
| PDF 86 (printed 73) | Linguistic Manual | H2 | H3 |
| PDF 94 (printed 81) | Vocabulary Management | H2 | H3 |
| PDF 100 (printed 87) | Language’s New Role | H2 | H3 |
| PDF 107 (printed 94) | CHAPTER 3 The Chronicle | H1 | H2 |
| PDF 107 (printed 94) | The Question of Truth | H2 | H3 |
| PDF 115 (printed 102) | Good Government of the Details | H2 | H3 |
| PDF 115 (printed 102) | In a Mountain Village | H3 | H4 |
| PDF 117 (printed 104) | Building an Industrial City | H3 | H4 |
| PDF 122 (printed 109) | Parenting Each and Every One | H2 | H3 |
| PDF 122 (printed 109) | A Story of Orphans | H3 | H4 |
| PDF 124 (printed 111) | Veterans’ Stories | H3 | H4 |
| PDF 127 (printed 114) | Stories from the Peripheries | H3 | H4 |
| PDF 133 (printed 120) | Kim Il Sung and Women | H2 | H3 |
| PDF 133 (printed 120) | Giving New Names | H3 | H4 |
| PDF 135 (printed 122) | Mentoring Women | H3 | H4 |
| PDF 140 (printed 127) | Native Truth | H2 | H3 |
| PDF 150 (printed 137) | CHAPTER 4 The Memoirs | H1 | H2 |
| PDF 150 (printed 137) | Locating Authenticity | H2 | H3 |
| PDF 155 (printed 142) | The Native Reader | H2 | H3 |
| PDF 155 (printed 142) | Background | H3 | H4 |
| PDF 160 (printed 147) | Becoming Native | H3 | H4 |
| PDF 164 (printed 151) | All Too Human | H2 | H3 |
| PDF 164 (printed 151) | Life in Exile | H3 | H4 |
| PDF 166 (printed 153) | An Inexperienced Youth | H3 | H4 |
| PDF 170 (printed 157) | Sinophilia | H3 | H4 |
| PDF 173 (printed 160) | Mother | H3 | H4 |
| PDF 176 (printed 163) | Faith and Beliefs | H3 | H4 |
| PDF 178 (printed 165) | Not the Best nor the Only | H3 | H4 |
| PDF 179 (printed 166) | Reviving Abolished Words | H3 | H4 |
| PDF 181 (printed 168) | Rehumanizing Kim Il Sung | H2 | H3 |
| PDF 187 (printed 174) | CONCLUSION Self | H1 | H2 |
| PDF 187 (printed 174) | New Nation, New Truth | H2 | H3 |
| PDF 193 (printed 180) | Self | H2 | H3 |
| PDF 203 (printed 190) | Final Note: The Anthropology of North Korea | H2 | H3 |
| PDF 208 (printed 195) | References | H1 | H2 |
| PDF 228 (printed 215) | Index | H1 | H2 |
| PDF 238 (printed 225) | About the Author | H1 | H2 |

### 3. Lists and Tables

- Flattened list on PDF 216 (printed 203): "1. Pyongyang: Joseon rodongdang chulpansa. ———. 1992b. Hoegorok: Segiwa deobureo (With the Century…" (bibliography lines that begin with a volume number, not a numbered list)
- Header cells marked by the AI on PDF 75 (printed 62): 1 header row(s), 1 header column(s), 15 cells changed to header cells. Check they are the real headers.
- Header cells marked by the AI on PDF 75 (printed 62): 1 header row(s), 1 header column(s), 15 cells changed to header cells. Check they are the real headers.

Tables kept as tables (2): check header cells and reading order.

- PDF 75 (printed 62): 16 rows × 3 columns, 3 header cells. "English | Hamgyeong dialect | Standardized Korean"
- PDF 75 (printed 62): 16 rows × 3 columns, 3 header cells. "English | Pyeongan dialect | Standardized Korean"

### 4. Fonts

The pipeline changes no other font: it never embeds one, replaces a visible one, or rewrites text. These need a person:

- **Not embedded** (1): Times-Roman. PDF/UA requires embedded fonts (7.21.4.1); a person must embed them with a PDF tool (e.g. Acrobat Preflight) and check that no page changes.

### 5. Contents Pages Read from Their Printed Lines (0 built, 1 left as they were)

The contents tags on these pages were built from the printed lines, one entry for each title and its page number. The text and the page look the same. An item without a page number can be a heading, such as a part title, or a piece of the entry beside it, such as an author's name or a second line. Compare those items with the page. This list is not counted. A page left as it was that should have contents tags is counted once: under "Deferred by the Pipeline", or in the AI's own item when it names the page.

- PDF 6 (printed v): left as it was, because no printed line could be read on it

### 6. Links Whose Description Was Only a URL (28)

The description (what a screen reader announces) was set to the book's own sentence around the link, with the URL removed. No words were added and the visible URL is unchanged. Replace any of these with a better description if needed. Where that sentence only points to the address, gives a date or has no other words, the description is the rest of the same entry in the list or note.

| Page | URL | Description now |
|---|---|---|
| PDF 152 (printed 139) | http://www.korea-dpr.info/lib/202.pdf | An English translation of the complete set is available in PDF format on North Korea’s official state website. |
| PDF 208 (printed 195) | https://www.wilsoncenter.org/sites/default/files/NKIDP_WP_1.pdf | Juche and North Korea’s Global Aspirations. Washington, DC: Woodrow Wilson International Center for Scholars. |
| PDF 209 (printed 196) | http://www.tongilnews.com/news/articleView.html?idxno=5927 | Choi Cheok-ho. 2001. “Bungmundan choego pyeongnonganeun Eom Hoseok” [North Korea’s Top Literary Critic Is Eom Hoseok], Tongilnews, April 23, 2001. |
| PDF 210 (printed 197) | https://www.cao.go.jp/cool_japan/english/report_en/pdf/vision2-en.pdf | Editorial Engineering Laboratory. 2018. Nihon-Gatari-Sho: Guidelines for Narrating Japanese Culture. Tokyo: Intellectual Property Strategy Headquarters, The Cabinet Office, The Government of Japan. |
| PDF 210 (printed 197) | https://www.dailynk.com/english/north-korean-history-through-the-l/ | DailyNK. 2014. “North Korean History through the Lens of Soviet Power,” DailyNK, 2014. |
| PDF 213 (printed 200) | https://web.archive.org/web/20031217175315/ | **still the URL: the sentence around the URL only gives a date; a person must write the description** |
| PDF 213 (printed 200) | http://www.iaea.org/Publications/Documents/Infcircs/Others/infcirc457.pdf | **still the URL: the sentence around the URL only gives a date; a person must write the description** |
| PDF 214 (printed 201) | https://jbpress.ismedia.jp/articles/-/59068 | Itō Ken. 2020. “Nihonwa itsukara tanitsuminzokuni nattanoka” [Since When Has Japan Become a Mono-ethnic Nation?” JB Press, March 7, 2020. |
| PDF 214 (printed 201) | https://www.iaea.org/newscenter/focus/dprk/fact-sheet-on-dprk-nuclear-safeguards | “Fact Sheet on DPRK Nuclear Safeguards.” IAEA: International Atomic Energy Agency. |
| PDF 216 (printed 203) | https://www.marxists.org/archive/kim-il-sung/1955/12/28.htm | “On Eliminating Dogmatism and Formalism and Establishing Juche in Ideological Work.” In Kim Il Sung Selected Works, vol. 1, 582–606. |
| PDF 217 (printed 204) | http://www.korea-dpr.info/lib/103.pdf | Kim Jong Il Brief History. 1998. Pyongyang: Foreign Languages Publishing House. |
| PDF 217 (printed 204) | http://weekly.khan.co.kr/khnm.html?mode=view&code=116&artid=19704&pt=nv | Kim Seong-dong. 2009a. “Kapeujakka animyeonseo wolbukhan Yi Tae-jun (sang)” [Yi Tae-jun Who Was Not a KAPF Writer Yet Still Went over to the North— part 1], Weekly Kyeongyang, no. 821. |
| PDF 217 (printed 204) | http://weekly.khan.co.kr/khnm.html?mode=view&code=116&artid=19747&pt=nv | “Kapeujakka animyeonseo wolbukhan Yi Tae-jun (ha)” [Yi Taejun Who Was Not a KAPF Writer Yet Still Went over to the North—part 2], Weekly Kyeongyang, no. 822. |
| PDF 218 (printed 205) | http://www.nukestrat.com/korea/koreahistory.htm | Kristensen, Hans. 2004. “A History of US Nuclear Weapons in South Korea.” The Nuclear Information Project. |
| PDF 218 (printed 205) | https://www.latimes.com/archives/la-xpm-1986-09-27-mn-10375-story.html | Landler, Mark, and Andrew Horvat. 1986. “Nakasone Apologizes to Americans for Remarks,” Los Angeles Times, September 27, 1986. |
| PDF 218 (printed 205) | http://www.koreatimes.co.kr/www/news/nation/2012/06/363_102268.html | “Pak Heon-young, Symbol of Korean Communism,” Korea Times, January 4, 2012. |
| PDF 219 (printed 206) | https://transnationalasia.rice.edu/index.php/ta/article/view/57 | Lee, Alex Jong-Seok, and Sonia Ryang. 2019. “Diaspora and Unification: The Changing Landscape on the Korean Peninsula and a Diasporic Community’s Response—With the Focus on Korean Americans in the Greater Houston Area,” Transnational Asia 3(1). |
| PDF 219 (printed 206) | https://apjjf.org/-Lee-Jae-Bong/3053/article.html | Lee, Jae-Bong. 2009. “US Deployment of Nuclear Weapons in 1950s South Korea and North Korea’s Nuclear Development: Toward Denuclearization of Korean Peninsula,” Japan Focus/Asia-Pacific Journal 7, issue 8, no. 3. |
| PDF 220 (printed 207) | https://apjjf.org/-C.-Douglas-Lummis/2474/article.html | Lummis, Douglas C. 2007. “Ruth Benedict’s Obituary for Japanese Culture.” Japan Focus/Asia-Pacific Journal July 2007, vol. 5, issue 2. |
| PDF 221 (printed 208) | http://www.kwnews.co.kr/nview.asp?s=601&aid=212071800143 | O Jeong-hui. 2012. “Wolbukjakka Yi Tae-jun. Geuneun jasinui soseori yesurigireul somanghaetta” [The Writer Who Crossed to the North, Yi Tae-jun. He Wished His Novels to Be Art], Gangwon ilbo, July 19, 2012. |
| PDF 222 (printed 209) | https://www.nytimes.com/2017/02/22/world/asia/kim-jong-nam-assassination-korea-malaysia.html | Paddock, Richard, and Sang-Hun Choe. 2017. “Kim Jong-nam’s Death: A Geopolitical Whodunit,” New York Times, February 22, 2017. |
| PDF 222 (printed 209) | http://www.reuters.com/article/us-northkorea-defector-kim-clapton-idUSKBN15I132 | Pearson, James. 2017. “Wonderful Tonight: Taking Kim Jong Un’s Brother to a Clapton Concert.” Reuters World News, February 3, 2017. |
| PDF 222 (printed 209) | https://www.wilsoncenter.org/publication/the-1967-purge-the-gapsan-faction-and-establishment-the-monolithic-ideological-system | Person, James. 2013. “The 1967 Purge of the Gapsan Faction and Establishment of the Monolithic Ideological System,” North Korea International Documentation Project e-Dossier No. 15. Washington, DC: Woodrow Wilson International Center for Scholars. |
| PDF 222 (printed 209) | https://www.nytimes.com/2019/02/25/world/asia/korea-japan-diaspora.html | Rich, Motoko. 2019. “Koreans in Japan Embrace the North as the World Shuns It,” New York Times, February 25, 2019. |
| PDF 222 (printed 209) | http://www.apu.ac.jp/iaaps/modules/publication/apw/vol1/no2/content0002.html/ | “To Be or Not to Be—in Japan and Beyond: Summing Up and Sizing Down Koreans in Japan,” Asia Pacific World 1(2): 7–31. |
| PDF 223 (printed 210) | https://apjjf.org/2016/15/Ryang.html | “The Rise and Fall of Chongryun—from Chōsenjin to Zainichi and Beyond,” Japan Focus/Asia-Pacific Journal 14, issue 15, no. 11. |
| PDF 224 (printed 211) | https://www.wilsoncenter.org/sites/default/files/NKIDP_Working _Paper_4_China_and_the_Postwar_Reconstruction_of_North_Korea.pdf | Shen, Zhihua, and Yafeng Xia. 2012. China and the Post-War Reconstruction of North Korea, 1953–1961. Washington, DC: Woodrow Wilson International Center for Scholars. |
| PDF 224 (printed 211) | https://archive.ph/20061009231151/http://vn.vladnews.ru/Arch/2003/ISS345/News/upd10.HTM#selection-447.0%E2%80%93447.14 | “Soviets Groomed Kim Il Sung for Leadership.” 2003. Vladivostok Novosti [Vladivostok News], January 10, 2003. |

### 7. Empty Tags (13 removed, 1 kept)

A tag is removed only when proven empty: nothing under it holds content, it carries no Alt, ActualText or E, and nothing in the file uses it. An ID keeps it only when something names that ID, and an index entry only when something uses that entry. Spoken text that is white space keeps it only where it may separate two words. Table cells are never removed one by one; a table goes only when every part is empty.

- Removed: 13 P
- **Kept, empty: P (page: not on this tag)**, because it carries the spoken text "Library of Congress Cataloging-in-Publication Data". The PDF ties this tag to no page. Find it in the tag tree by the text quoted here.

### 8. Tag-tree Index Entries Cleared (1994)

Entries that pointed at a tag no longer in the tag tree (left by the source file, or by a tag the run removed). Nothing reads such a tag; no page, text or reachable tag changed. No action is required.

- 1,994 entries tied to no page: for links and other annotations, for reused graphics, or used by nothing

### 9. Structure Left for a Person

- PDF 75 (printed 62): a caption is not grouped with a figure (it sits inside root)
- PDF 75 (printed 62): a caption is not grouped with a figure (it sits inside root)
- PDF 213 (printed 200): a link's description is only its URL (https://web.archive.org)
- PDF 213 (printed 200): a link's description is only its URL (http://www.iaea.org/Publications/Documents)

### 10. veraPDF (WCAG 2.2 machine profile), Before and After

veraPDF 1.30.3, profile "WCAG 2.2 machine validation profile" (960b1f6878ff). Counts are places where a rule fails; a fault of the whole PDF or of a font counts once. Rules that only PDF/UA requires are listed apart and do not count. "Who fixes" is who can act on the rule: the pipeline by itself, the AI through the work order, or only a person. **Newly failing** means the pipeline broke something that passed before. Before: 0 rules failing (the AI can act on 0, the pipeline on 0, only a person on 0). After: 0.

11 of the 107 rules were not checked, because veraPDF could not run them. Low contrast is one of them and has its own check. Rules: 1.3.1-1, 1.3.1-2, 1.4.3-1, 1.4.4-1, 1.4.10-1, 2.4.9-1, 4.1.2-16, 4.1.2-17, 4.1.2-18, 4.1.2-19, 4.1.2-29.

PDF/UA-only, not required for WCAG (not counted):

- 7.21.4.1-1: font program embedding (text stays readable through its Unicode mapping) (1 before → 1 after, PDF 119 (printed 106)), still failing

### 11. WCAG Checks veraPDF Does Not Make

Each item is something to look at, not a proven failure.

- 1.3.2 1 section read away from its printed place, as in the original (this run did not move it). Listen through each where it is read, or move it to its printed place in "Review again" or in the PDF's tags:
  - PDF 5 (printed iv): Article "© 2021 University of Hawai‘i Press Library of Congress Control Number: 202094698", read after PDF 236 (printed 223)

### 12. Deferred by the AI

- **Check that the large opening initial is read as part of its word. The extracted text splits it off, as in "W riting" in the Acknowledgments and "S onia" in About the Author.**: A screen reader may announce the first letter separately from the rest of the word. [PDF 8 (printed vii), PDF 238 (printed 225)]
- **Check the bibliography entries on this page. Lines beginning with a volume number had been tagged as a numbered list and are now plain paragraphs, so some entries may be split or run together.**: Entry boundaries may need to be corrected by hand. [PDF 216 (printed 203)]

Reviewer note from the AI: The half titles on PDF 2 and PDF 12 (printed xi) are now paragraphs, leaving the title page as the only H1. The outline is chapters H2, sections H3 and italic subsections H4. The two table titles on PDF 75 (printed 62) are now captions, and the first column of each table is treated as row headers. Please confirm that the copyright page, PDF 5 (printed iv), is read between the title page and the contents.

The AI wrote this note before its decisions were checked and carried out, so it may describe a change that was not made. What was not done is listed under "Deferred by the Pipeline" and "Decisions Not Applied".

### 13. Deferred by the Pipeline

- elements still outside the Document
- Structure to check: index pages not tagged as an index (PDF 228–236 (printed 215–223)); bibliography pages with no entry tags (PDF 208–226 (printed 195–213)): the same result on the same PDF every time; each is structure a person can improve on the review page or in the PDF

### 14. Decisions Not Applied (1)

Rejected by validation or by the pipeline; nothing was half-applied.

- **Section move** on PDF 5 (printed iv): 2 sections were found on the pages the move names, so the right one is not certain.

## What Was Changed

| Change | Count |
|---|---:|
| document: title | 1 |
| document: DisplayDocTitle | 1 |
| document: /Lang | 1 |
| retype → P | 2 |
| retype → H2 | 11 |
| retype → H3 | 27 |
| retype → H4 | 16 |
| retype → Caption | 2 |
| flatten: false list → paragraphs | 1 |
| table: header cells marked (work order) | 30 |
| figure: alt text | 3 |
| links: /Contents set | 1963 |
| links: joined existing Link | 1963 |
| links: URL-only description replaced by the sentence around it | 1 |
| links: URL-only description replaced by the rest of its entry | 25 |
| structure: empty tag removed (proven empty) | 13 |
| hyphens: word joined across a line end (spoken text) | 3 |
| tag text: the publisher's NUL character at its end removed | 10 |
| tag tree index: entries pointing outside the tree cleared | 1994 |

Line-end hyphens (checklist 3.3): 3 of 40 words broken at a line end are given their whole spelling as spoken text, so a screen reader reads them whole; 37 are left as printed (36 keep their hyphen; 1 sits at a page or column break, or has something between the halves).

## Accessibility Evaluation

A person evaluates this version of `northkorea_remediated.pdf` with PAC 2026 and a screen reader, on the app's "Accessibility Evaluation" page. The "Ready to ship?" answer needs both parts. Notes are optional, and a Fail does not hold the book back. Each result is recorded against this version of the PDF (its sha256): after a new apply it no longer counts. The evaluation is a record of what a person found, not a legal certification.

**PAC 2026.** Open `northkorea_remediated.pdf` in PAC 2026 (https://pac.pdf-accessibility.org/en, Windows) and run its WCAG check. Anything it fails that is not listed above is a gap in the automated checks: note it in the issue tracker. Each item is Pass, Fail or Not Applicable, with notes:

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
