---
title: Models
parent: Get started
nav_order: 5
---

# Models

The AI that writes the work order is Claude Sonnet by default, reached through OpenRouter. The language step has its own model setting, `LANGUAGE_MODEL` (default `anthropic/claude-sonnet-5.6`, set in `name_languages.py`; `MODEL=` doesn't change it, and a run with finished language requests sends the rest to the model that answered them; see [Language tags](languages.md)); Haiku 5.5 was measured for it and not adopted (one confident wrong answer in 569 test items). This page explains how to choose another model, what that changes about costs, and why no request has a temperature setting.

## Which model each AI step uses

| AI step | Default model | Setting |
|---|---|---|
| Work order (alt text, table headers, headings and the other decisions) and figure requests | Claude Sonnet 5.6 | `MODEL` |
| Page readings, scanned pages not in Chinese, Japanese or Korean | the work order's | `MODEL` |
| Page readings, scanned Chinese, Japanese and Korean pages | Claude Sonnet 5.6 | `PAGE_READS_CJK_MODEL` |
| Language step | Claude Sonnet 5.6 | `LANGUAGE_MODEL` |
| "Suggest language with AI" (the language of a scan) | Claude Sonnet 5.6 | `OCR_LANG_AI_MODEL` |
| Check of a PDF edited by hand | the work order's | `MODEL` |

## Choosing the model

The default is one line near the top of `decide.py`: `DEFAULT_MODEL = 'anthropic/claude-sonnet-5.6'`. Change it to any id from https://openrouter.ai/models. For one run or one batch, put `MODEL=` in front instead:

```bash
# default model (DEFAULT_MODEL in decide.py), with the y/N question
bash run_api.sh ../samples/tagged/northkorea.pdf northkorea api-run3
# another model for one PDF, no question
MODEL=openai/gpt-5 AUTO=1 bash run_api.sh ../samples/tagged/northkorea.pdf northkorea gpt-run1
# the cost estimate only, to see what a model would cost (free)
MODEL=google/gemini-3.8-flash ESTIMATE=1 bash run_api.sh ../samples/tagged/northkorea.pdf northkorea gem-run1
# the same PDFs with two models, to compare
AUTO=1 bash batch_api.sh t-sonnet ../samples/tagged
MODEL=anthropic/claude-opus-5.5 AUTO=1 bash batch_api.sh t-opus ../samples/tagged
# finish the PDFs a batch couldn't (keep the same MODEL as the first try; the summary prints this command)
RETRY=1 MODEL=openai/gpt-5 AUTO=1 bash batch_api.sh t-gpt ../samples/tagged
# the model was rate-limited (429): wait a few minutes, then one PDF at a time
RETRY=1 JOBS=1 MODEL=openai/gpt-6.1-sol AUTO=1 bash batch_api.sh t-sol ../samples/tagged
# re-apply saved replies for free; each keeps the model that wrote it, so no MODEL= needed
FROM=t-opus AUTO=1 bash batch_api.sh t-opus-rerun ../samples/tagged
```

Ids that exist on OpenRouter and take images: `anthropic/claude-sonnet-5.6`, `anthropic/claude-sonnet-5.5`, `anthropic/claude-opus-5.5`, `google/gemini-3.8-flash`, `openai/gpt-5`.

Before anything is sent, `decide.py` looks the model up on OpenRouter and refuses it if:

- the id is not on OpenRouter
- it cannot take images (the figure crops are part of every request)
- it can't write as long an answer as the request needs
- the request (input estimate + its room for a reply) does not fit its context window
- OpenRouter lists no price for it, or none that is fixed, so that no limit could be checked

## Costs with other models

The dollar limits and the credit check hold for every model (`lib/requestbudget.py`, #227). The app itself sends only with Claude models.

The cost estimate uses Claude's token math, which was compared with real bills. Other models count text and images in their own way, so three things are different for them:

- **More room:** the input is counted twice, instead of 1.25 times, and a price for each request, each image or longer inputs is added. This is a margin that nobody has measured yet.
- **A highest price:** each request tells OpenRouter the highest price that it may be charged, so no dearer provider gets it.
- **No Expected Cost at first:** it appears once the model has 12 finished calls from 6 PDFs.

The OpenRouter bill, shown in the review and the summary, is the real cost. Before sending, the terminal prints lines like these:

```
Expected Cost: Not Available Yet (1 past request of this kind, from 1 PDF; needs 12 from 6)
Max Estimated Cost: $0.39 · Limits: $2.00 per AI request, $50.00 per PDF · Credit: $11.46
AUTO=1: sending without asking (still refused over the $2.00 limit per AI request, the $50.00 limit per PDF, or your credit)
```

## Where the model is recorded

The model is named in `review.md` (top line), `record.json` (`run.model`), the batch header and the top of `summary.md`, with the batch start time and the prompt file. `FROM=` and `REPLY=` re-runs keep the model that wrote the saved reply.

If no provider of a model accepts the "don't keep or train on the data" setting, OpenRouter refuses the request before anything is charged, and `decide.py` says so.

## Temperature

No AI step sends a temperature: each model uses its own default. Many models reject the setting or ask for it to be left alone, and OpenRouter's list names none for the default model, Claude Sonnet 5.6. There is nothing to set for a new model.

Until December 2026, some requests had temperature `0`: those of page readings and "Suggest language with AI", and those of other steps to models that take the setting. This is what happens with runs from that time:

- **A saved reply used again** (`FROM=`, `REPLY=`) works as before, and nothing is sent. The new record keeps the original run's `run.temperature` as it is: a number, or `"omitted: …"` with the reason. New runs don't write this field, because they send none. The oldest records don't have it either, but those runs were sent with temperature `0`.
- **A run that stopped partway** goes on from its answers if its requests had no temperature, as with the default model. If they had one, today's requests are different ones. The kept answers are then not used, and nothing is sent before an estimate has shown the new cost.
- **A folder of the [second model check](verify-model.md)** whose questions had a temperature is refused. Use a new folder.

## Settings recorded in each run

- `data_collection: deny`: OpenRouter routes only to providers that don't keep or train on the data
- at most 48,000 output tokens: more for a PDF with many OCR word forms, and twice as much after a cut-off
- a 30-minute wait for the reply
- the output tokens split into reasoning and visible (`run.usage.reasoning_tokens`, `visible_tokens`), when OpenRouter reports the split
- the dollar limits in [What a run may cost](options.md#what-a-run-may-cost)
