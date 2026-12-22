---
title: The app (browser)
parent: Review and ship
nav_order: 1
has_children: true
has_toc: false
---

# The app: an overview

The app is a small web page that runs on your own computer. With it, library staff can remediate a PDF without a terminal. You upload a PDF, see what the AI request could cost, start the run, review the AI's decisions, then download, evaluate and ship the result. This page describes each of the app's pages and the whole flow in order, with a link to the page that explains each step in detail.

## Start the app

Someone opens a terminal once, in the project's `pipeline` folder, and types:

```bash
python3 app.py                         # opens the home page at http://127.0.0.1:8760/
python3 app.py ../runs/teika/rv1       # or opens one run's page
```

After that, everything is done in the browser and the terminal can be left alone. The app reads everything it shows from the run folders on disk, so stopping and starting it again loses nothing. If a page says "The app is not running", start it again the same way. Setting the app up the first time is described in [Setup, settings and security](app-setup.md).

## The pages

Every page except the home page has a **Home Page** button, at the top or in the page's own bar: a house, the same on every page (#223), whose name "Home Page" is spoken and shown on hover. The table says what each page is for, the one thing a person is usually there to do, and how to get there.

| Page | What it is for | Its main action | How you get there |
|---|---|---|---|
| [Home page](home-workspace.md#the-home-page) | Add PDFs, start runs and batches, find earlier work | **Choose PDFs**, then **New Run** on a PDF | Opens when the app starts |
| [New Run and its estimate](home-runs.md#a-single-run) | Name the run and see the free estimate | **Get the Estimate**, then **Start Remediation** | **New Run** on a PDF on the home page |
| [Batch page](home-batches.md#the-batch-page) | Several PDFs run together, with one dashboard | **Start Remediation** for the whole batch | **New Batch** on the home page, or **Open** under Batches |
| [Run page](app-run-page.md#the-run-page) | One run: its progress, its report and its buttons | Changes with the run's state (below) | **Open** under Single Runs, or **Open** in a batch's dashboard |
| [Review page](review-page.md) | Check the AI's decisions before they are applied | **Finish Review** | **Open the Review Page** on the run page |
| [Edited Copies](app-run-page.md#bring-back-an-edited-pdf) | Bring back a copy you changed in Acrobat | **Bring Back an Edited PDF** | The Edited Copies part of the run page |
| [Accessibility Evaluation page](evaluation.md#the-accessibility-evaluation-page-in-the-app) | Record the PAC 2026 and screen-reader results | **Record the PAC 2026 Results**, then **Record the Screen-Reader Test Results** | **Complete Evaluation** on the run page |
| [Settings](home-settings.md) | Spending limits and the other values staff can change | Change a value (saved when you leave its box) | **Settings** beside the home page's title |
| [Trash](home-workspace.md#putting-things-back) | What was moved to the Trash | **Put Back** | **Trash** in My Workspace on the home page |

### The run page, state by state

The run page's Run Actions panel shows only what can be done now, and one button stands out as the next step:

- **Before the AI request:** **Start Remediation**, under the cost lines. When the run stopped, its card's first button (often **Get a New Estimate** or **Try Again**).
- **Waiting for review:** **Open the Review Page**. For a PDF edited by hand, the optional **Draft with the AI** comes first.
- **Some AI suggestions missing:** **Ask the AI Again**, or **Review Without the Missing Suggestions** when the AI can't be asked again.
- **A finished result:** **Complete Evaluation**, then **Mark as Shipped** once the PDF is ready. **Continue Review** stands out while a review session is open.

The other buttons are grouped under Review, Edited Copies, Session History and Space Used. Messages appear right under the "Run Actions" heading. [The run page](app-run-page.md) describes every button.

### Getting back

- The review page, the OCR text review page and the Accessibility Evaluation page have **Back to the Run Page**, and **Home Page**. On the Accessibility Evaluation page the first is a button with a page on it, beside the house; its name is spoken and shown on hover.
- A PDF in a batch has **Open the Batch Page** before its run starts, and its batch's name in the side list.
- A previous result has **Back to the Current Result**.

## The flow, step by step

1. **Upload.** On the home page, **Choose PDFs** (or drag PDFs onto the page). See [Upload a PDF](home-runs.md#upload-a-pdf).
2. **Estimate.** Select **New Run** on the PDF, name the run, then **Get the Estimate**. It is free: nothing is sent to the AI. See [A single run](home-runs.md#a-single-run), or [Batches](home-batches.md#batches) for several PDFs.
3. **Start Remediation.** On the run page, check the cost lines and select **Start Remediation**. This is the only step on the way that sends the PDF to the AI. See [What "Start Remediation" checks](home-runs.md#what-start-remediation-checks).
4. **Review.** When the run stops for review, select **Open the Review Page** and check the AI's decisions. See [Using the review page](review-page.md).
5. **Finish Review.** **Finish Review** on the review page applies the reviewed decisions at once; the run page follows the apply. See [Draft PDF, sign-off and limits](review-finish.md).
6. **Download.** Under Available Downloads on the run page, **Download the Remediated PDF**. See [Downloads](shipping.md#downloads).
7. **Accessibility Evaluation.** Check the downloaded PDF with PAC 2026 and a screen reader, then select **Complete Evaluation** and record the results. See [The accessibility evaluation](evaluation.md).
8. **Release.** When "Ready to Ship?" says yes, select **Mark as Shipped**. See [Mark as Shipped](shipping.md#mark-as-shipped) and [Accessibility evaluation and release](release.md).

To change something by hand in Acrobat after step 6, see [Editing the PDF by hand](hand-edits.md). To review a finished run again, see [Reviewing again](review-again.md).

## The pages in this part

- [Finding your way](home-workspace.md): the home page's lists, moving around the app, and Move to Trash and Put Back.
- [Upload and single runs](home-runs.md): upload a PDF, get the free estimate and start a run.
- [Batches](home-batches.md): run several PDFs together.
- [The run page](app-run-page.md): the run's buttons, Bring Back an Edited PDF, Session History, and using the pages with a keyboard or screen reader.
- [Jobs and problems](app-jobs.md): how jobs wait their turn, what the pages say when something goes wrong, and stopping and starting the app.
- [Settings](home-settings.md): the spending limits, how many runs go at once, and the other values staff can change.
- [Setup, settings and security](app-setup.md): what the app needs, its settings files and limits, and its security.

## For developers

`app.py` and `pipeline/webapp/` make the app. Each button runs the same command a person would type (`run_api.sh`, `batch_api.sh`, `review_workorder.py … --reopen`, `--apply`, `--pin`) as a job, so the command line keeps working as before and both give the same result. The app adds no pipeline logic. The one exception is the Accessibility Evaluation page, whose forms are recorded in the app's own process through `review/manual.py`, the same code as `manual_checks.py`. Jobs and their records are described in [Jobs and problems](app-jobs.md#for-developers); the endpoints in [The run page](app-run-page.md#endpoints).
