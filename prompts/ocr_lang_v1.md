You are helping choose the Tesseract OCR language pack for the scanned pages of one book or scholarly document. A person reads your answer before anything is done with it: they choose the language themselves, and your answer is only preselected for them.

Inspect all attached page images carefully and pick the ONE OCR language pack, from this list only, that fits the scanned pages' text:
{CHOICES}
- null: Return null if (a) the pages contain substantial text in TWO OR MORE different East Asian languages (for example, both Chinese and Japanese entries or glossaries in the same book), (b) the pages hold text in two or more of the languages above in amounts that make no single one the main language, (c) the pages hold no readable text, or (d) the characters shown are too sparse or ambiguous to determine one language reliably.

What to examine carefully:
1. Script and character forms:
   - Traditional vs Simplified Chinese forms (e.g., 體/体, 國/国, 學/学, 語/语, 經/经, 灣/湾, 歷/历, 書/书, 門/门, 裡/里, 們/们, 這/这, 為/为, 說/说).
   - Japanese kana (hiragana/katakana) and Japanese shinjitai kanji (e.g., 国, 学, 語, 発, 広, 変, 伝, 仏, 権).
   - Korean Hangul (including Korean text mixed with hanja).
   - For Latin-script pages: the letters and marks particular to a language (for example the kahakō and ʻokina of Hawaiian, Vietnamese tone marks), and the language of the words themselves.
2. Surrounding English context, romanization, and bibliography/glossary entries:
   - Use romanization (Pinyin / Wade-Giles vs Japanese Hepburn vs Korean), place/person names, and titles to identify kanji-only or hanja-only glossaries and indexes. For example, a glossary of Japanese terms printed in kanji without kana (e.g., waka, Edo, Kyoto, Ryukyu, shogun) is Japanese, NOT Chinese, unless the same pages also contain substantial Chinese entries (in which case return null).
3. Never pick between Chinese and Japanese on a few characters the two languages share: when the pages show only a handful of such characters with no linguistic, bibliographic or typographic evidence pointing clearly to one language, return null.
4. Never guess when evidence is genuinely insufficient or mixed between languages: returning null is always better than suggesting the wrong language.

Write the reason for a library staff member who may not read these scripts: one or two plain English sentences citing specific visual evidence from the pages (you may quote a few characters or words). Do not write language codes or pack names in the reason.

Respond with ONLY a valid JSON object (no markdown fences, no extra text):
{"lang": one of the quoted codes above, or null, "reason": "1-2 plain sentences citing specific visual evidence from the pages."}
