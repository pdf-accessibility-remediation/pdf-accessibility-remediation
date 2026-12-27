---
title: Reviewing the work order
parent: Review and ship
nav_order: 2
has_children: true
has_toc: false
---

# Reviewing the work order before it is applied

With `REVIEW=1`, a run stops after the AI's decisions and before `apply.py`. A reviewer then checks the work order, approving, changing or rejecting each decision, and the run goes on with the reviewed version. Without `REVIEW=1`, runs work as before.

The review is for decisions where a wrong answer still passes every automated check. For example, one of the earlier sample books had its half-title (PDF 2) tagged as P under prompt v7 and as H1 under v8. Both versions pass "exactly one H1"; only a person looking at the pages can tell which is right.

This part of the docs has one page for each task:

- [Using the review page](review-page.md): one review from start to finish, each part of the page, the checks it makes as you go, and the gaps to answer.
- [Draft PDF and sign-off](review-finish.md): a draft of the PDF before finishing, when a PDF is ready to ship, what the report says, and the page's limits.
- [Reviewing again](review-again.md): review a finished run again, or edit the work order without the page.
- [Reading order on the review page](review-reading-order.md): the reading-order group, section moves, and fixing the order by hand.
- [The OCR text](review-ocr.md): approve the text that OCR added, or not.

## Missing AI suggestions

A run can stop for review with some of its AI suggestions missing (#151): a page reading or a language request that failed or was cut short, a step left out because it could cost more than its limit, a refusal for the credit left, or a step that stopped partway. Each step records how it ended in the run folder's `ai_outcome.json`. While anything is missing, the review is held: the app shows why on the run page, and `review_workorder.py <run> --serve` (or `--reviewer`) refuses with the same reasons.

There are two ways on:

- **Ask the AI again** (the app's "Ask the AI again", or `AI_RETRY=1 bash run_api.sh <original.pdf> <name> <label>`): sends only what did not finish, at the cost shown before anything is sent, then stops for review again. Unfinished page readings go first. New readings change some of the words the language step reads, so the language suggestions are estimated again afterward and sent by the next request. A step left out for its cost can't be asked again this way. In the terminal, `LANGUAGE_MODEL=` (language suggestions), `MODEL=` (page readings) or `PAGE_READS_CJK_MODEL=` (readings of Chinese, Japanese and Korean pages) in front of the command names another model for that request. The finished page readings and language suggestions are kept, whichever model made them, and only what is missing goes to the new model. Once something finishes with the new model, later requests keep to it. Finished page readings also stay when the instructions for reading pages have changed since; only a page whose image changed is read again. To have everything answered by the other model, or the pages read with the new instructions, start a new run.
- **Review without them** (the app's "Review without the missing suggestions", or `review_workorder.py <run> --override "Your Name" --serve`): the review opens; the name, the date and what was missing are recorded in `ai_override.json`, kept in every later review session and listed in review.md under "Language Tags". Word forms whose last request brought no suggestion keep the one from an earlier try, if there was one; review.md lists them there too, with the model that made it.

A run that stopped for review before this check existed has no `ai_outcome.json`: it is held only when its own request records show a request that did not finish.
