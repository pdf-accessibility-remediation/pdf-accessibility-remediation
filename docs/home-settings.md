---
title: Settings
parent: The app (browser)
grand_parent: Review and ship
nav_order: 6
---

# Settings

This page is for library staff who look after the app's limits: what the AI may cost, how many runs go at once, how large a batch or an upload may be, and the name the review page starts with. The switch for [dark mode](#dark-mode) is here too. Each value is changed on the app's **Settings** page, opened with the **Settings** button at the top of the home page. Internals are at the end, under [For developers](#for-developers).

## How a change works

A change is saved as soon as you leave its box (or press Enter), and the page says "Saved" beside it. Nothing needs restarting. The new value counts from the next run, estimate or batch. Anything already running keeps the settings it started with: a batch that was started with a $250 limit keeps that limit, even if the limit is lowered while it runs.

A value outside its range is refused. The reason appears under the box, for example "Enter a whole number from 1 to 8.", and is read out by a screen reader. The box keeps what you typed, so you can correct it.

Anyone using the app can change these settings. The app has no logins yet.

## Dark mode

The button at the right of the page's title switches the app between light and dark. It is only on the Settings page, and its choice counts on every page. It shows a sun in light mode and a moon in dark mode, and pointing at it says what a click does ("Switch to dark mode"). The page changes at once. A screen reader hears a switch named "Dark mode", on or off.

- **It counts for the whole app:** the home page, batches, runs, reports, the evaluation and the review page. Other pages of the app open in the same browser change too. A review page that is already open changes when you come back to it. Nothing typed there is lost.
- **It is kept** after the app or the browser is closed. It is one choice for this copy of the app, not one for each person.
- **Before the first use** the app follows the computer's own light or dark setting, and the button shows which one that is. **Reset to defaults** doesn't change the light or dark choice.
- Printed pages stay light, whatever is chosen here. A report opened as a file, outside the app, follows the computer.

If the choice can't be saved, the page goes back to how it was and says "The light or dark choice was not saved." with the reason, under the title.

## Spending limits

The app compares every estimate with these limits, in US dollars. "Start remediation" is offered only when the estimate fits.

| Setting | Default | Allowed |
|---|---|---|
| Per AI Request | $2 | above $0, at most $20 |
| Language Suggestions | $25 | above $0, at most $250 |
| AI Reading of Scanned Pages | $25 | above $0, at most $250 |
| Per PDF | $50 | above $0, at most $500 |
| Per Batch | $250 | above $0, at most $2,500 |

These are the app's own checks. The firm ceiling is the credit limit set on the app's OpenRouter key, which the key's owner sets on OpenRouter. The page says so beside the limits.

A batch over its limit can start after the limit is raised: raise **Per Batch** on this page, then go back to the batch page: it checks the batch against the new limit each time it is shown.

## Runs at the same time

| Setting | Default | Allowed | What it counts |
|---|---|---|---|
| Single Runs | 3 | 1 to 8 | Single runs going at once. A batch always runs on its own. Each run's language step sends at most 96 ÷ this number of requests at once, never fewer than 16 (32 at the default 3; 16 from 6 runs), so runs that send more than 16 each send at most 96 together. When the app was started with `AI_PARALLEL` set and `LANGUAGE_PARALLEL` not, `AI_PARALLEL` replaces this rule, as before #220 |
| A Batch's Estimates | 10 | 1 to 16 | PDFs of a batch estimated at once. The estimate is free |
| A Batch's AI Step | 10 | 1 to 16 | PDFs of a started batch worked on at once. This is the paid step. Each PDF's language step sends at most 96 ÷ this number of requests at once, never fewer than 16 (16 at the default 10, as before #220). When the app was started with `AI_PARALLEL` set and `LANGUAGE_PARALLEL` not, `AI_PARALLEL` replaces this rule, as before #220 |

The page shows this computer's cores and memory. When an allowed number is higher than the cores, a hint says it may slow the computer down while scans are read. The hint is advice only: the value is still saved. A number outside the allowed range gets only its refusal, not the hint.

## Batch size, upload size and reviewer name

- **Most PDFs in a Batch** (default 50, from 2 to 200): a batch with more PDFs is refused when it is made. A batch saved for later is checked again at "Get the estimates".
- **Largest PDF to Upload (MB)** (default 1024, from 1 to 4096): a larger PDF is refused, whether it is uploaded on the home page or brought back as an edited PDF.
- **Default Reviewer Name** (empty by default, at most 80 characters): the name the review page's Reviewer box starts with. A name the reviewer has already typed for that review wins. The reviewer can change it on the review page.

## AI credit

The page shows the credit left on the app's OpenRouter key, from the last check. When OpenRouter doesn't give the account's balance, the figure is the key's limit alone, and the page says so ("Up to …"). **Check credit again** reads it now and shows the time of the check. Checking is free and sends nothing from any PDF. The key itself is never shown and can't be changed here.

## Reset to defaults and the record of changes

Under **Default Settings**, **Reset to defaults** puts every value back as the app was set up, after you confirm ("Reset Every Setting to Its Default?"). The result is shown beside the button: how many settings changed, that every setting already had its default value, or why it failed. The light or dark choice stays as it is. "Changes Made Here" scrolls sideways in its own box on a narrow window. "Changes Made Here", at the bottom of the page, lists the latest 20 changes: the date, the setting, and its old and new values. A reset is listed too, one line for each setting it changed. Switching dark mode is not listed.

## For developers

- The page is `webapp/prefs.py` (`GET /settings`) with `webapp/settings.js`. It saves with `POST /api/settings` (`{key, value}`: 200, or 400 `{key, error}` with the reason) and `POST /api/settings/reset`. Both are refused unless they come from the app's own pages, like every other POST.
- The keys, ranges and the one check are in `webapp/config.py`: `EDITABLE`, `RANGES`, `check_value`. The dollar limits' defaults and ceilings stay in `lib/costs.py` (`DEFAULT_LIMITS`, `LIMIT_CEILINGS`).
- What the page saves goes to `runs/.app/settings-chosen.json`, under `runs/.app/settings.lock`. `config.load()` reads it as the last layer, for these keys only. A file that can't be read, or that holds a value outside its range, is ignored as a whole. The app still starts, and the page says the files' values are in use. A value set back to the files' value is removed from the file, so it follows the files again.
- Each change is appended to `runs/.app/settings-log.json` as `{setting, old, new, date}` (a reset adds `reset: true`).
- A change is applied by replacing the key in the app's settings dictionary, which the dispatcher and every page read when they next need it. A job's limits are copied into its environment when the job is made, so a running job keeps its own.
- These keys are left out of the settings fingerprint, so a second `python3 app.py` with different values still finds the running app.
- The settings files are checked as before (a whole number above 0, or a dollar amount within its ceiling). The page's narrower ranges apply only to what the page saves.
- `batch_estimate_jobs` takes `batch_jobs` when a settings file doesn't set it.
- The default reviewer name reaches the review page as `review_workorder.py --reviewer-default=NAME`, added when the app makes the review job.
- **Dark mode:** the button is drawn by `webapp/home.py` (`theme_btn`) and run by `webapp/settings.js`.
  - `POST /api/settings/theme` (`{theme}`: `light`, `dark`, or null for the computer's setting) writes `runs/.app/settings-theme.json`. It has its own file because a key the settings file doesn't know makes an older version of the app ignore the whole file, spending limits included. `POST /api/settings/reset` doesn't touch it.
  - `review/theme.py` reads the file each time a page is served and puts the choice on the page's `<html>` (`data-theme`), so the first frame already has the right colors, at any port. The review page's server is told where the file is by `APP_THEME_FILE`. A review page started by hand in a terminal follows the computer.
  - An open review page is at its own port, so the copy in the browser's storage doesn't reach it. It asks its own server (`GET /look`) each time its window or tab gets the focus back.
  - `review/palette.css` has the dark colors twice, for the computer's setting and for `data-theme="dark"`; `evaluation.css` and `panel.css` do the same for their own. A test fails when the two differ.
  - `webapp/theme.js` is in the head of every page of the app. It keeps a copy of the choice in the browser's `localStorage` only to tell other open pages; the app's answer always wins when a page loads.
- Tests: `tests/test_webapp_settings.py`, and `tests/test_webapp_theme.py` for dark mode.
