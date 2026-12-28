---
title: Second model check (trial)
parent: For developers
nav_order: 3
---

# Second model check (trial)

This page explains `verify_model.py`: what it asks a second AI model, what it can cost, what it keeps and how to read the result. It is for developers.

The first model makes the decisions of a run. `verify_model.py` asks a model from another company to answer some of them again, without telling it the first answer, and writes down where the two agree. It is a trial that measures whether such a check could save review time. **It changes nothing**: no decision is approved, and the run's folder is only read. The app, `run_api.sh`, `batch_api.sh` and the regression test never start it.

## What it asks about

| Kind | Which decisions | What the second model sees | Not sent |
|---|---|---|---|
| `ocr_reading` | Changed OCR readings that add a mark to a letter, add an ʻokina, change digits, or stand in ten places or more | A 300-dpi picture of the word at every place | The OCR's text and the first reading |
| `heading` | Headings that share a level with lines printed differently, that contradict the bookmarks or the printed contents, that read like a sentence, or that were body text | The part of the page with the line in a blue frame, how it is printed, the headings around it and the other prints in the book | The levels, why the line was picked, and that a line near it was made a heading |
| `han_only` | Sure language answers for words in Chinese characters only, where the first model's explanation names no printed reading | The text around every place | The first language and its explanation |
| `alt_text` | Alt texts the first model wrote | The picture, its caption, the text of its page and the draft | |

The alt text is the only first answer that is sent, because the second model has to check it. It checks four things:

- **supported:** every person, place, work and fact in the text is in the picture, its caption or the page
- **exact:** every number, label, date and quoted word is exact
- **purpose:** the text says what a reader of this book needs the picture for
- **not copied:** it doesn't repeat the caption or the page

On a page with several captions, a picture is sent with the caption printed beside it. Where two captions are about equally near, the one that the audit named stays.

The heading levels follow the work order's own rule: parts, chapters and front and back matter are level 2. The headings are those of the finished result, or of the work order when an older run doesn't list them. Where the run joined a chapter's number or subtitle to its title, by `merges` or by `join`, all of it is framed and asked about once. A heading stays with a person when a line the first model joined to it was not joined in the end, or when a person changed the join.

### What stays with a person

Everything that isn't asked about stays with a person. `excluded` names each decision that was left out, with the reason, and `not_covered` counts the rest. Left out are, among others:

- decisions a person changed, and decisions the pipeline refused, such as an alt text copied from the page
- a word form that was read one place at a time (`ocr_places`), when a place has another reading than the form or kept its OCR text. The second model is asked for one reading of all places. The changed places are counted in `not_covered`
- a word whose places weren't all found, and a heading whose place on the page isn't known, because the second model would have to guess what is meant
- pictures without a known place, blank pictures, math, and letters drawn as pictures
- the headings in the most common print of a level that holds several prints

`unavailable` names a kind that had nothing to choose from: `language_step_off` when the run was made without the language step, and `no_language_answers` when the record has none. That is not the same as 0 words that need a check.

### Which model made the first answer

The script looks up the source of every decision by itself: the work order's model, the model behind each language answer, and the model that read a whole page. A decision isn't sent in these cases:

| Verdict | Why |
|---|---|
| `skipped_same_family` | The second model's own company had a part in the first answer |
| `skipped_mixed_origin` | Models of several companies had a part in it |
| `skipped_unknown_origin` | The record doesn't say for sure which model made it, or which one read its page |

## Run it

Start with a dry run. It builds every request, sends nothing and costs nothing:

```
python3 verify_model.py --run ../runs/book --verify-model google/gemini-3.8-flash --out ../runs/shadow-book --dry-run
```

Without `--dry-run` the same command **costs money**.

| Option | Meaning |
|---|---|
| `--run` | The folder of a finished run |
| `--verify-model` | The OpenRouter id of the second model. It must name one fixed model: `-latest`, `:free` and routers are refused |
| `--out` | A folder of its own for the results. It must be outside the run, and git must ignore it, because it holds text and pictures of the book |
| `--max-usd` | The most this folder may spend in all, over every start. The first start sets it (default $1.20), and later starts keep it |
| `--raise-from` | Allows a higher `--max-usd` later. It must name the limit the folder has now, for example `--raise-from 1.20 --max-usd 2` |
| `--campaign-ledger`, `--campaign-max-usd` | One file and one limit that several folders share, see below |
| `--retry-open` | Sends requests again that got no known reply before. They can be paid twice |
| `--categories` | Some of the four kinds, with commas between them |
| `--pdf` | The PDF the run read, when intake made no `_intake/intake.pdf`. Its SHA-256 is checked |
| `--catalog` | A saved copy of OpenRouter's model list, for a dry run without a connection |

## What it can cost

Before each request, its highest possible cost is written to `spend_ledger.jsonl`. The request is sent only when that amount still fits under `--max-usd`. It counts every byte of text as a token, the most tokens Google documents for a picture, and the whole room for the answer, thinking included. The price is OpenRouter's current one plus a tenth. OpenRouter is told to refuse a dearer provider, and any provider that doesn't support the limit on the answer.

For Gemini 3.8 Flash the amount is doubled (`OWN_ACCOUNT_RATE`). A key that bills your own Google account paid twice OpenRouter's listed price for it in December 2026, and only the reply says which account was billed. "Expected" still uses the listed price, so with such a key Flash can cost up to twice that figure.

When the reply comes, its real cost takes the place of that amount. When the cost isn't known for sure, the whole amount stays counted. That is the case without a reply in time, after most errors, when the reply doesn't say whose account was billed (`is_byok`), and when your own provider account was billed and the reply gives no provider charge, or one of 0. Only errors 400, 401, 403, 404 and 422 free the amount, because OpenRouter gives them before it asks a model.

This has one gap: nothing here can cut off a single reply. If a provider ignored the limit on the answer, that one reply could cost more. The run would then end at once (`a request cost more than its limit`). An API key with a credit limit of its own closes the gap.

### One limit for several books or models

Each folder has its own limit, so four models on five books are 20 limits. To put one limit over all of them, name the same campaign file in every start. Only the very first start also sets the limit:

```
python3 verify_model.py --run ../runs/book --verify-model google/gemini-3.8-flash --out ../runs/shadow-book --max-usd 1.20 --campaign-ledger ../runs/campaign.jsonl --campaign-max-usd 6
```

Leave `--campaign-max-usd` out of all later starts. A mistyped file name is then refused, instead of opening a new campaign with a full limit. The limit can't be raised, and a folder that was started with a campaign can't be started without it. Several starts can run at the same time, because each locks the file before it holds an amount.

Don't move the campaign file while folders use it: they stop, and nothing is sent until it is back. An older copy of a folder doesn't free any money either. It takes over the amounts that the campaign file still holds for it, and it is refused when the campaign file knows costs that it lacks.

### Before you start

The dry run prints two sums. "Highest" is what all requests could cost together without a limit. "Expected" is an estimate, because the length of the answers is not known before the first paid run.

Only Google's models can be sent pictures for now. For other companies the most tokens a picture can take is not recorded in the script, so it refuses. Add the figure to `IMAGE_TOKENS_MOST`, with its source.

## When it stops early

The run ends at the first of these, and `stopped` in the result says which:

| `stopped` | What happened |
|---|---|
| `cap`, `campaign cap` | The next request could pass the limit |
| `timeout` | No reply in time |
| `malformed reply` | The reply can't be used. It must have exactly the keys that were asked for, each once |
| `no provider allowed` | No provider meets the privacy, price and answer settings |
| `another model answered` | The reply names a model other than the exact one asked, such as a `-lite` version |
| `error …` | An error from OpenRouter or the connection |
| `a request cost more than its limit` | The provider charged more than the highest cost worked out before |
| `interrupted` | The start was stopped by hand |

The decisions left are listed under `not_asked`. The exit code is 0 when all is done, 1 when the start was refused, and 2 when it stopped early or a request is still without a known reply.

### Start again

Start the same command again to go on. Saved replies are used again free of charge, and only the missing requests are sent. A request that was sent and got no known reply is **not** sent again, because it may have been paid. It stands under `unresolved`, its amount stays counted, and `--retry-open` sends it once more.

`manifest.json` holds what was fixed at the first paid start: the decisions, the questions, the pictures, the prompts, the models and the settings. When any of it changed, also the choice of `--categories`, the start is refused and names what changed. Use a new folder then. A folder is also refused when its ledger is gone, because nobody can say what was spent, and when a reply that was paid for is gone, because it would be paid again.

## Privacy

Every request carries `data_collection: deny`, without a fallback. OpenRouter then uses only providers that it lists as not collecting the data, for example for training. That is not the same as Zero Data Retention (ZDR). A provider may still keep a request for a limited time, for example to look for abuse. OpenRouter has a separate setting for ZDR, `zdr`, and this script doesn't ask for it.

## What it writes

- `verify_plan.json`: the result of a dry run.
- `verify_shadow.json` (schema `verify_shadow/1`): both models, the SHA-256 of the PDF, the decisions, each question and each picture, every verdict (`agree`, `differ` or `cannot_tell`), the totals, the cost and what was not asked.
- `verify_shadow_summary.md`: the totals in words.
- `manifest.json`: what was fixed at the first paid start.
- `spend_ledger.jsonl` and `replies.jsonl`: the money and the replies.
- `crops/`: the pictures of all requests, also of those that were not sent in the end.

The script writes only to its own files. It refuses a folder that holds anything else, and it never follows a link, so it can't write into a run by mistake.

## How to read the result

An OCR reading counts as `agree` only when the second model wrote exactly the same characters at every place. Books print the ʻokina as `‘` or `ʻ`, which look the same, so many readings differ only in that character. `agree_relaxed` says for each reading whether it matches when the kind of apostrophe and punctuation at the ends don't count. The totals show both numbers.

`flags` counts three kinds of differences apart: headings one level apart (`one_level_apart`), headings with the same level whose words the second model wouldn't join (`grouping_only`), and alt texts that passed all four checks but came with a warning (`passed_with_a_warning`). All of them count as differences.

Agreement is not proof that an answer is right: both models can make the same mistake. To find out what the check is worth, a person says for the items whether the first answer was `right`, `wrong` or `unclear`. `score_shadow()` in `lib/verifier.py` then gives, for each kind:

- **precision**: how often the person agrees when the two models do
- **catch rate**: how many of the first model's mistakes the second model didn't agree with. `catch_rate_weighted` corrects it when only some of the agreements were checked
- **human queue**: how much would still need a person
