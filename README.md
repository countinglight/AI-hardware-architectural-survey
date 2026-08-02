# AI-hardware-architectural-survey
Survey research paper on trends and state of AI accelerator hardware 

## Build the complete paper PDF

The PDF build assembles the Preface, Chapters 1-12, Appendices A-G, and the
consolidated References in canonical order. It renders Markdown, tables,
figures, and TeX math through Pandoc and Chrome/Edge, then adds page numbers.

Requirements:

- Python 3.10 or newer
- [Pandoc](https://pandoc.org/installing.html)
- Google Chrome, Chromium, or Microsoft Edge
- Python packages in `requirements-pdf.txt`

Install the Python dependencies and build:

```powershell
python -m pip install -r requirements-pdf.txt
python scripts/build_paper_pdf.py
```

The default output is:

```text
output/pdf/ai-hardware-architectural-survey.pdf
```

Useful options:

```powershell
# Validate source files, image links, Pandoc, and the browser without building
python scripts/build_paper_pdf.py --check-only

# Set author metadata, choose A4, and preserve the self-contained HTML
python scripts/build_paper_pdf.py --author "Author Name" --paper-size a4 --keep-html

# Select explicit tool locations when auto-detection is insufficient
python scripts/build_paper_pdf.py --pandoc C:\path\pandoc.exe --browser C:\path\chrome.exe
```

Run `python scripts/build_paper_pdf.py --help` for all options. Generated
files under `output/` and temporary build files under `tmp/` are ignored by
Git; Markdown remains the canonical manuscript source.
