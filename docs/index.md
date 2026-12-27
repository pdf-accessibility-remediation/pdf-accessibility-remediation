---
title: Overview
nav_order: 1
---

# PDF Accessibility Remediation Pipeline

These pages explain how to set up and run the pipeline, review its results and ship an accessible PDF. Start with [Setup](setup.md) and [Running](running.md). Words the pages use without explaining them are in the [Glossary](glossary.md).

The pipeline helps make PDF books accessible. The AI (Claude by default, through OpenRouter) reads a short summary of a tagged PDF and returns a **work order**: a JSON list of decisions such as heading levels, alternative text, decorative content to hide (artifacts), the document language and reading-order fixes. The code carries out those decisions on a copy, checks the result and writes a report for a reviewer. The original PDF is never changed.

Three steps can cost money: the AI's work order (`decide.py`); a reading by the AI of each scanned page that is mostly in Hawaiian or holds Chinese, Japanese or Korean text (`read_pages.py`); and the language step, where the AI names the language of words and passages not in the document's language (`name_languages.py`). Each shows an estimate and asks before anything is sent. After a hand edit, the AI's check of the changes (`handedit_check.py`) is a fourth, run only when you ask for it. See [What a run may cost](options.md#what-a-run-may-cost).

## How it works

```
original.pdf
   ↓
intake.py*      OCR and tagging
   ↓
audit.py        a summary for the AI
   ↓
decide.py       the AI's work order (paid)
   ↓
read_pages.py   reads scanned Hawaiian and
                CJK pages (paid)
   ↓
name_languages.py
                tags other languages (paid)
   ↓
review step     a reviewer checks (optional)
   ↓
apply.py        makes the fixes on a copy
   ↓
verify.py       checks the result
   ↓
report.py       the PDF and the reports

* untagged PDFs only

After a hand edit, handedit_check.py can ask
the AI to check the changes (paid, optional).
```

**Untagged PDFs** first go through `intake.py`. It uses local tools to add text by OCR where pages have none, then tags the PDF automatically, with checks after each step. Intake makes no AI request. See [Intake: untagged PDFs](intake.md).

**Tagged PDFs** skip intake and go straight to the audit.

The pipeline checks the PDF with veraPDF's WCAG 2.2 machine profile, which includes the PDF/UA-1 rules, twice: on the original during the audit, and on the result during verification. The report sorts every failed rule into fixed, still failing or newly failing. A newly failing rule may be a problem the remediation caused, so it is flagged for review. See [Verification with veraPDF](verapdf.md).

**Not supported yet: PDF 2.0.** A PDF 2.0 file, or one whose tags declare namespaces, is stopped before any paid request or change and goes to a reviewer. See [Not supported yet: PDF 2.0](troubleshooting.md#not-supported-yet-pdf-20).

## Where to go next

The sidebar groups these pages the same way.

**[Get started](get-started.md)**
- [Setup](setup.md): install Python, veraPDF and the intake tools, and add your OpenRouter key.
- [Running](running.md): run one PDF from the terminal, step by step.
- [Batch runs](batch-runs.md): run a folder of PDFs.
- [Options](options.md): every setting you can put before the command, and what a run may cost.
- [Models](models.md): choose which AI model to use.

**[Review and ship](review-and-ship.md)**
- [The app](app.md): an overview of the browser app, its pages and the whole flow, from upload to release.
- [Reviewing the work order](review-step.md): check the AI's decisions before they are applied.
- [Editing the PDF by hand](hand-edits.md): fix something in Acrobat and bring the PDF back.
- [Accessibility evaluation and release](release.md): what "ready to ship" means and how a PDF is released.

**[How it works](how-it-works.md)**
- [Intake](intake.md), [OCR words](ocr-words.md), [CJK OCR](cjk-ocr.md), [Work order](work-order.md), [Language tags](languages.md) and [Verification with veraPDF](verapdf.md): how each part works.
- [Output files](output-files.md): what a run leaves behind.
- [What the audit tells the AI](digest.md): the evidence about tables, headings, lists, notes and pictures.

**Help**
- [Troubleshooting](troubleshooting.md): what an error means and what to do.
- [Glossary](glossary.md): the terms these pages use.

**[For developers](developers.md)**
- [Testing](testing.md): the unit tests, the regression test and the checks in CI.
- [Files](files.md): what each script and module does.

## License

The pipeline's code, prompts and these pages are released under the MIT License. The sample PDFs are not covered: each keeps its own open-access license. The license and the list of sample licenses are in the [source repository](https://github.com/pdf-accessibility-remediation/pdf-accessibility-remediation).
