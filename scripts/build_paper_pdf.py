#!/usr/bin/env python3
"""Build the complete AI accelerator survey as a single PDF.

The build is intentionally repository-aware: it assembles the Preface,
Chapters 1-12, Appendices A-G, and the consolidated References in canonical
order. Pandoc renders Markdown and TeX math to self-contained HTML, a
Chromium-family browser prints the HTML to PDF, and pypdf/reportlab add page
numbers and validate the result.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Iterable


TITLE = "Survey of Modern AI Compute Accelerator Hardware"

MANUSCRIPT_FILES = (
    "chapters/preface.md",
    "chapters/ch01-historical-context.md",
    "chapters/ch02-workload-characteristics.md",
    "chapters/ch03-fundamental-architectural-principles.md",
    "chapters/ch04-architectural-stressors-and-tradeoffs.md",
    "chapters/ch05-cpus-and-gpus.md",
    "chapters/ch06-domain-specific-accelerators.md",
    "chapters/ch07-enterprise-accelerator-landscape.md",
    "chapters/ch08-client-edge-ai-landscape.md",
    "chapters/ch09-software-ecosystem.md",
    "chapters/ch10-packaging-memory-interconnects-economics.md",
    "chapters/ch11-future-directions.md",
    "chapters/ch12-conclusions.md",
    "appendices/appendix-a-normative-terminology.md",
    "appendices/appendix-b-formal-performance-models.md",
    "appendices/appendix-c-microarchitectural-deep-dives.md",
    "appendices/appendix-d-comparative-product-tables.md",
    "appendices/appendix-e-historical-timeline.md",
    "appendices/appendix-f-annotated-bibliography.md",
    "appendices/appendix-g-economic-primer.md",
    "references/references.md",
)

IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
REMOTE_RE = re.compile(r"^(?:https?|data):", re.IGNORECASE)


class BuildError(RuntimeError):
    """A user-actionable paper build failure."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Assemble the complete manuscript and render one PDF."
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Output PDF path (default: output/pdf/ai-hardware-architectural-survey.pdf)",
    )
    parser.add_argument("--title", default=TITLE, help="PDF title-page title")
    parser.add_argument("--author", default="", help="Optional title-page author")
    parser.add_argument(
        "--date",
        dest="document_date",
        default=date.today().isoformat(),
        help="Title-page date text (default: today in ISO format)",
    )
    parser.add_argument(
        "--paper-size",
        choices=("letter", "a4"),
        default="letter",
        help="Printed page size (default: letter)",
    )
    parser.add_argument("--pandoc", type=Path, help="Explicit Pandoc executable")
    parser.add_argument(
        "--browser",
        type=Path,
        help="Explicit Chrome, Chromium, or Edge executable",
    )
    parser.add_argument(
        "--no-page-numbers",
        action="store_true",
        help="Skip the pypdf/reportlab page-number pass",
    )
    parser.add_argument(
        "--keep-html",
        action="store_true",
        help="Keep the self-contained intermediate HTML beside the PDF",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate manuscript inputs and required tools without building",
    )
    return parser.parse_args()


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def executable_from(value: Path | None, names: Iterable[str]) -> Path | None:
    if value:
        candidate = value.expanduser().resolve()
        return candidate if candidate.is_file() else None
    for name in names:
        found = shutil.which(name)
        if found:
            return Path(found).resolve()
    return None


def find_browser(explicit: Path | None) -> Path | None:
    found = executable_from(
        explicit, ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge")
    )
    if found:
        return found

    environment_candidates = []
    for variable, suffix in (
        ("PROGRAMFILES", "Google/Chrome/Application/chrome.exe"),
        ("PROGRAMFILES(X86)", "Google/Chrome/Application/chrome.exe"),
        ("LOCALAPPDATA", "Google/Chrome/Application/chrome.exe"),
        ("PROGRAMFILES", "Microsoft/Edge/Application/msedge.exe"),
        ("PROGRAMFILES(X86)", "Microsoft/Edge/Application/msedge.exe"),
    ):
        base = os.environ.get(variable)
        if base:
            environment_candidates.append(Path(base) / suffix)

    for candidate in environment_candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def manuscript_paths(root: Path) -> list[Path]:
    paths = [root / relative for relative in MANUSCRIPT_FILES]
    missing = [path.relative_to(root) for path in paths if not path.is_file()]
    if missing:
        rendered = "\n  - ".join(str(path) for path in missing)
        raise BuildError(f"Required manuscript files are missing:\n  - {rendered}")
    return paths


def strip_optional_title_block(text: str) -> str:
    """Avoid nested Pandoc title metadata if a source gains a YAML block later."""
    if not text.startswith("---\n"):
        return text
    end = text.find("\n---\n", 4)
    return text[end + 5 :] if end >= 0 else text


def validate_images(root: Path, paths: Iterable[Path]) -> None:
    missing: list[str] = []
    for source in paths:
        text = source.read_text(encoding="utf-8")
        for raw_target in IMAGE_RE.findall(text):
            target = raw_target.strip().split()[0].strip("<>")
            if REMOTE_RE.match(target) or target.startswith("#"):
                continue
            target_path = (root / target).resolve()
            try:
                target_path.relative_to(root.resolve())
            except ValueError as exc:
                raise BuildError(
                    f"Image reference escapes the repository: {source}: {target}"
                ) from exc
            if not target_path.is_file():
                missing.append(f"{source.relative_to(root)} -> {target}")
    if missing:
        rendered = "\n  - ".join(missing)
        raise BuildError(f"Referenced local images are missing:\n  - {rendered}")


def assemble_markdown(paths: Iterable[Path], destination: Path) -> None:
    sections: list[str] = []
    for index, path in enumerate(paths):
        text = strip_optional_title_block(path.read_text(encoding="utf-8")).strip()
        if index:
            sections.append('\n<div class="manuscript-break"></div>\n')
        sections.append(text)
        sections.append("\n")
    destination.write_text("\n".join(sections), encoding="utf-8", newline="\n")


def write_build_css(base_css: Path, destination: Path, paper_size: str) -> None:
    css = base_css.read_text(encoding="utf-8")
    css += f"\n@page {{ size: {paper_size.upper()}; }}\n"
    destination.write_text(css, encoding="utf-8", newline="\n")


def run_checked(command: list[str], label: str) -> None:
    completed = subprocess.run(
        command,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if completed.returncode:
        output = completed.stdout.strip()
        raise BuildError(f"{label} failed (exit {completed.returncode}):\n{output}")


def render_html(
    pandoc: Path,
    root: Path,
    markdown: Path,
    css: Path,
    html: Path,
    args: argparse.Namespace,
) -> None:
    command = [
        str(pandoc),
        str(markdown),
        "--from=markdown+tex_math_single_backslash+pipe_tables+raw_html+footnotes",
        "--to=html5",
        "--standalone",
        "--toc",
        "--toc-depth=2",
        "--mathml",
        "--embed-resources",
        f"--resource-path={root}",
        f"--css={css}",
        f"--metadata=title:{args.title}",
        f"--metadata=date:{args.document_date}",
        f"--output={html}",
    ]
    if args.author:
        command.append(f"--metadata=author:{args.author}")
    run_checked(command, "Pandoc HTML rendering")


def print_html(browser: Path, html: Path, raw_pdf: Path, profile: Path) -> None:
    command = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--disable-extensions",
        "--no-first-run",
        "--no-default-browser-check",
        "--no-pdf-header-footer",
        f"--user-data-dir={profile}",
        f"--print-to-pdf={raw_pdf}",
        html.resolve().as_uri(),
    ]
    run_checked(command, "Browser PDF printing")
    if not raw_pdf.is_file() or raw_pdf.stat().st_size < 10_000:
        raise BuildError("Browser reported success but did not create a usable PDF")


def add_page_numbers(source: Path, destination: Path, title: str) -> int:
    try:
        from pypdf import PdfReader, PdfWriter
        from reportlab.pdfgen import canvas
    except ImportError as exc:
        raise BuildError(
            "Page numbering requires pypdf and reportlab. "
            "Install requirements-pdf.txt or use --no-page-numbers."
        ) from exc

    reader = PdfReader(str(source))
    writer = PdfWriter()
    metadata = dict(reader.metadata or {})
    metadata.update({"/Title": title, "/Producer": "Pandoc + Chromium + pypdf"})
    writer.add_metadata(metadata)

    for physical_index, page in enumerate(reader.pages):
        if physical_index > 0:
            width = float(page.mediabox.width)
            height = float(page.mediabox.height)
            buffer = BytesIO()
            stamp = canvas.Canvas(buffer, pagesize=(width, height))
            stamp.setFont("Helvetica", 8)
            stamp.setFillColorRGB(0.35, 0.38, 0.42)
            stamp.drawCentredString(width / 2, 20, str(physical_index))
            stamp.save()
            buffer.seek(0)
            overlay = PdfReader(buffer).pages[0]
            page.merge_page(overlay)
        writer.add_page(page)

    with destination.open("wb") as stream:
        writer.write(stream)
    return len(reader.pages)


def validate_pdf(path: Path) -> int:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise BuildError(
            "PDF validation requires pypdf. Install requirements-pdf.txt."
        ) from exc

    reader = PdfReader(str(path))
    page_count = len(reader.pages)
    if page_count < 20:
        raise BuildError(
            f"Generated PDF has only {page_count} pages; the complete manuscript was expected"
        )
    if path.stat().st_size < 100_000:
        raise BuildError("Generated PDF is unexpectedly small")
    for index, page in enumerate(reader.pages):
        if float(page.mediabox.width) <= 0 or float(page.mediabox.height) <= 0:
            raise BuildError(f"Generated PDF page {index + 1} has an invalid page size")
    return page_count


def build(args: argparse.Namespace) -> Path | None:
    root = repo_root()
    sources = manuscript_paths(root)
    validate_images(root, sources)

    pandoc = executable_from(args.pandoc, ("pandoc",))
    browser = find_browser(args.browser)
    problems = []
    if not pandoc:
        problems.append("Pandoc was not found (install it or pass --pandoc)")
    if not browser:
        problems.append("Chrome, Chromium, or Edge was not found (install one or pass --browser)")
    if problems:
        raise BuildError("\n".join(problems))

    if args.check_only:
        print(f"Validated {len(sources)} manuscript files and all local image references.")
        print(f"Pandoc: {pandoc}")
        print(f"Browser: {browser}")
        return None

    output = (
        args.output.expanduser()
        if args.output
        else root / "output/pdf/ai-hardware-architectural-survey.pdf"
    )
    if not output.is_absolute():
        output = (root / output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    temp_root = root / "tmp/pdfs"
    temp_root.mkdir(parents=True, exist_ok=True)
    base_css = root / "scripts/paper.css"
    if not base_css.is_file():
        raise BuildError(f"Build stylesheet is missing: {base_css}")

    with tempfile.TemporaryDirectory(prefix="paper-build-", dir=temp_root) as temp_name:
        work = Path(temp_name)
        combined = work / "complete-paper.md"
        css = work / "paper.css"
        html = work / "complete-paper.html"
        raw_pdf = work / "complete-paper.raw.pdf"
        numbered_pdf = work / "complete-paper.numbered.pdf"
        profile = work / "browser-profile"

        assemble_markdown(sources, combined)
        write_build_css(base_css, css, args.paper_size)
        render_html(pandoc, root, combined, css, html, args)
        print_html(browser, html, raw_pdf, profile)

        if args.no_page_numbers:
            shutil.copy2(raw_pdf, output)
        else:
            add_page_numbers(raw_pdf, numbered_pdf, args.title)
            shutil.copy2(numbered_pdf, output)

        if args.keep_html:
            shutil.copy2(html, output.with_suffix(".html"))

    page_count = validate_pdf(output)
    print(f"Built {output}")
    print(f"Pages: {page_count}")
    print(f"Sources: {len(sources)} manuscript files")
    return output


def main() -> int:
    try:
        build(parse_args())
        return 0
    except BuildError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
