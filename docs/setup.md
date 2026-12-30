---
title: Setup
parent: Get started
nav_order: 1
---

# Setup (once)

Do these steps once on each computer that runs the pipeline. Steps 1 and 3 to 7 are enough for tagged PDFs; step 2 adds the tools for untagged PDFs. Run every command from the `pipeline/` folder unless a step says otherwise.

First get the code: `git clone https://github.com/pdf-accessibility-remediation/pdf-accessibility-remediation.git`. You also need an OpenRouter account with some credit for the paid steps; free checks and saved replies need only the key (step 3).

## 1. Python packages

Create and activate a virtual environment with Python 3.13 or 3.14, then install the requirements:

```bash
cd pipeline
python3.13 -m venv .venv          # or python3.14
source .venv/bin/activate
pip install -r requirements.txt
```

Don't use Python 3.15: pikepdf 10.5.1, which the pipeline pins, has no ready-made Python 3.15 build. CI runs the unit tests on 3.13 and 3.14, and the regression test on 3.14.

pdfplumber must be 0.11.9, because `lib/plumb_fix.py` patches its internals. pikepdf must be 10.5.1 for the speed of its loops (`lib/pikeloops.py`); with another version the results are the same, but every step takes longer. pypdfium2 must be 5.7.1, because `lib/pdfium_fix.py` changes how it closes pages, which prevents a rare crash. numpy is used only by the [text contrast check](verapdf.md#text-contrast). After updating from a version without it, run the install command again: a run or the app does not start while it is missing.

To run the tests as well, install `requirements-dev.txt` instead. It includes `requirements.txt` and adds pytest, pytest-xdist and ruff, which formats the code (see [Testing](testing.md)).

Every run first checks that the required libraries import in the Python that runs the pipeline. If one is missing, it stops before any audit or paid request and prints the install command. Each `record.json` (`environment`) and the top of each `review.md` record the Python and library versions used.

## 2. Tools for untagged PDFs (intake)

Intake needs:
- OCRmyPDF 17, which brings Tesseract and Ghostscript
- the Tesseract language packs
- Java 11 or later, for the auto-tagger

The auto-tagger itself (`opendataloader-pdf`) comes with `requirements.txt`. These tools are checked only when a PDF needs them, so people who only run tagged PDFs, and the GitHub checks, need none of them.

Install OCRmyPDF on its own, not into the pipeline's virtual environment: its pip package needs newer pikepdf and pdfminer versions than this pipeline pins.

**macOS with Homebrew:** `brew install ocrmypdf tesseract-lang`. `tesseract-lang` adds the language packs, including `chi_sim`, `chi_tra`, `jpn` and `kor`. For Java, install any Java 11 or later, for example `brew install --cask temurin` or Homebrew's `openjdk@21`.

**Linux or WSL (Debian, Ubuntu):** these are the commands CI uses.

```bash
sudo apt install tesseract-ocr ghostscript openjdk-17-jre-headless pipx
# language packs for Chinese, Japanese and Korean (the -vert packs read vertical text)
sudo apt install tesseract-ocr-chi-sim tesseract-ocr-chi-sim-vert tesseract-ocr-chi-tra tesseract-ocr-chi-tra-vert \
  tesseract-ocr-jpn tesseract-ocr-jpn-vert tesseract-ocr-kor tesseract-ocr-kor-vert
pipx install ocrmypdf==17.13.0
```

### Script models

Intake tests an existing OCR layer by reading its pages again with Tesseract's **script models**:
- `script/Latin`
- `script/Japanese` and `script/Japanese_vert`
- `script/Hangul` and `script/Hangul_vert`
- `script/HanS` and `script/HanS_vert`
- `script/HanT` and `script/HanT_vert`

On macOS, `tesseract-lang` brings them. On Linux or WSL they are separate packages:

```bash
sudo apt install tesseract-ocr-script-latn tesseract-ocr-script-jpan tesseract-ocr-script-jpan-vert tesseract-ocr-script-hang tesseract-ocr-script-hang-vert tesseract-ocr-script-hans tesseract-ocr-script-hans-vert tesseract-ocr-script-hant tesseract-ocr-script-hant-vert
```

These install without the `script/` folder, so `tesseract --list-langs` shows `Latin`, `Japanese` and so on; intake uses either name. `tesseract --list-langs` shows which are installed.

Without the model for a script, pages in that script can't be scored. A PDF whose existing OCR layer is in that script then gets "OCR layer not checked", and needs its OCR text approved before it is ready to ship. With no script models installed, every PDF with an existing OCR layer does. The CHECK itself is described in [Intake](intake.md).

## 3. The OpenRouter key

Create a key on OpenRouter (openrouter.ai, under Keys) and add credit there. Put `OPENROUTER_API_KEY=…` in a `.env` file in `pipeline/` or any folder above it, such as the repository root. The repository's `.gitignore` already keeps `.env` out of git; never commit the key.

## 4. Check the key (free)

```bash
python3 decide.py --check-key
```

It prints where the key came from (the environment or the `.env` file) and its length, then asks OpenRouter whether the key works. It never prints the key itself, nor the label OpenRouter returns, which is part of the key.

## 5. veraPDF

veraPDF runs the WCAG and PDF/UA checks (see [Verification with veraPDF](verapdf.md)). It is a Java program, not a Python package, so pip can't install it.

It needs Java 11 or later; 17 is recommended. Use `sudo apt install openjdk-17-jre-headless`, or any Java runtime on `PATH`. The auto-tagger's Java works too.

Then, from `pipeline/`:

```bash
bash verapdf/install.sh
```

This installs veraPDF 1.30.3 in `~/.local/opt/verapdf` and prints the line to add to your shell profile: `export VERAPDF=~/.local/opt/verapdf/verapdf`. `python3 vera.py --check` prints the version.

Every run checks veraPDF before any paid request and stops if it is missing. `VERAPDF=off` runs without it, and `review.md` then says its rows were not run.

## 6. Prompts

Nothing to do. The prompts the AI is given ship in `prompts/` beside `pipeline/`, and `decide.py` finds the current one (`workorder_v21.md`, `PROMPT_NAME` in `decide.py`) there. Older versions are kept only as a record. To try a different prompt for one run, pass `--prompt` to `decide.py`.

## 7. PDFs and outputs

The sample PDFs are in `samples/tagged/`, `samples/scanned/` and `samples/untagged/`. They are open-access books, listed with their licenses in [samples/README.md](https://github.com/pdf-accessibility-remediation/pdf-accessibility-remediation/blob/main/samples/README.md), and are never written to.

Your own PDFs can go anywhere; the pipeline never changes the original.

Outputs go beside `pipeline/`:
- single runs: `runs/<name>/<run-label>/`
- batches: `runs/batches/<label>/<name>/`

Set `RUNS_DIR` to put them elsewhere. Keep your own PDFs and `runs/` out of git, particularly when they contain copyrighted material.
