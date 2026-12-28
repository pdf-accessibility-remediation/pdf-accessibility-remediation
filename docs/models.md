---
title: Models
parent: Get started
nav_order: 5
---

# Models

The AI that writes the work order is Claude Sonnet by default, reached through OpenRouter. The language step has its own model setting, `LANGUAGE_MODEL` (default `anthropic/claude-sonnet-5.6`, set in `name_languages.py`; `MODEL=` doesn't change it, and a run with finished language requests sends the rest to the model that answered them; see [Language tags](languages.md)); Haiku 5.5 was measured for it and not adopted (one confident wrong answer in 569 test items). This page explains how to choose another model, what that changes about costs, and which requests carry a temperature setting.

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

## Costs with other models

The cost estimate uses Claude's token math (calibrated on Sonnet bills), so for any non-Claude model it is marked approximate. The dollar limits and the credit check are not applied to it: the estimate is printed and the request is sent.

If your credit is too low, OpenRouter refuses the request (HTTP 402) and nothing is charged. The OpenRouter bill, shown in the review and the summary, is the real cost. An Expected Cost appears for such a model only once it has 12 finished calls from 6 PDFs. Before sending, the terminal prints:

```
Expected Cost: Not Available Yet (1 past request of this kind, from 1 PDF; needs 12 from 6)
Max Estimated Cost: about $0.27, approximate and not a limit: the dollar limits apply to Claude models only. The OpenRouter bill is the real cost
AUTO=1: sending without asking (still refused over the $2.00 limit per AI request, the $50.00 limit per PDF, or your credit)
AUTO=1: sending without asking. The dollar limits apply to Claude models only: the openai/gpt-5 estimate is approximate and not a limit; the OpenRouter bill is the real cost
```

## Where the model is recorded

The model is named in `review.md` (top line), `record.json` (`run.model`), the batch header and the top of `summary.md`, with the batch start time and the prompt file. `FROM=` and `REPLY=` re-runs keep the model that wrote the saved reply.

If no provider of a model accepts the "don't keep or train on the data" setting, OpenRouter refuses the request before anything is charged, and `decide.py` says so.

## Temperature

One line in `lib/models.py`, `TEMPERATURE = 0`, sets it for the work order, the figure requests and the language step. There is no command-line override; changing the number changes every run of these steps that sends a temperature.

These steps send no temperature when the model's maker says to leave it at the default, or the model rejects other values. That is the case when:

- the model id starts with an entry in `OMIT_TEMPERATURE` (in `lib/models.py`): Opus 4.7 and later, OpenAI reasoning models (`openai/o1`, `o3`, `o4`, `gpt-5`), `google/gemini-3` and `google/gemini-4` (every Gemini 3 and Gemini 4 model), and Gemini Helium. Add a line there for any other model
- or OpenRouter lists the model as not accepting a temperature setting

The second is the case for the default model: OpenRouter's list names no temperature setting for Claude Sonnet 5.5 or 5.6. These steps therefore send none to it, and the record says `"omitted: …"`.

The other AI steps don't use that line:

- **Page readings and "Suggest language with AI"** always send temperature `0`, whatever the model. They were tested that way.
- **The check of a PDF edited by hand** never sends one.

Every new run writes `run.temperature` in `record.json`: the number sent, or `"omitted: …"` with the reason. `FROM=` and `REPLY=` re-runs send nothing, so they keep the original run's value, and add none where the original had none. Records written before this setting existed are not changed (those runs were sent with temperature 0).

If a model that is not on the list, and not flagged by OpenRouter, still rejects the setting, the run stops: OpenRouter charges nothing for the refused request, nothing is retried, and the message says to add the model to `OMIT_TEMPERATURE`.

## Settings recorded in each run

- the temperature (`TEMPERATURE`, or omitted as above)
- `data_collection: deny`: OpenRouter routes only to providers that don't keep or train on the data
- at most 48,000 output tokens: more for a PDF with many OCR word forms, and twice as much after a cut-off
- a 30-minute wait for the reply
- the output tokens split into reasoning and visible (`run.usage.reasoning_tokens`, `visible_tokens`), when OpenRouter reports the split
- the dollar limits in [What a run may cost](options.md#what-a-run-may-cost) (Claude models)
