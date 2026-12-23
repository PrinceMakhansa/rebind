---
name: rebind
description: Use the local `rebind` CLI directly for reading, inspecting, and converting PDF, Word (.docx/.doc), and image files instead of writing ad-hoc Python scripts. Trigger whenever the user asks to read or extract text/Markdown from a PDF or Word document, convert PDF to Word, Word to PDF, merge PDFs, split or extract PDF pages, compress a PDF, rotate PDF pages, turn images (PNG/JPG/WEBP) into a PDF, render PDF pages to images, or inspect a PDF's page count or encryption status.
---

# Rebind — Local Document CLI for Agents

Use `rebind` directly instead of writing throwaway `pypdf`/`python-docx`/`pdf2image` scripts or installing one-off libraries.

## Rules

1. **Always pass `--json`** so stdout is strict, machine-readable JSON (`ok`, `outputs`, `input_bytes`, `output_bytes`, `duration_ms`, `warnings`, or `code`/`message`/`hint` on error).
2. **Never guess filenames** — Rebind never overwrites existing files and may auto-suffix ` (2)`. Always read exact output paths from the `outputs` array in the JSON response.
3. **Inspect first when unsure** — run `rebind inspect <files...> --json` before splitting/rotating/converting unknown PDFs to check `exists`, `encrypted`, and `page_count`.
4. **If `rebind` is not on `PATH`**, run it via `uvx --from git+https://github.com/PrinceMakhansa/rebind.git rebind ...` or ask the user to install it globally with `uv tool install git+https://github.com/PrinceMakhansa/rebind.git`.

## Command Reference

```bash
# Inspect page count, size, kind, and encryption
rebind inspect file.pdf other.pdf --json

# Read / extract text or Markdown from PDF or Word (.docx)
rebind text report.pdf --pages "1-3" --json
rebind text report.pdf --format markdown --json
rebind text proposal.docx --format markdown --out notes.md --json

# PDF -> Word (.docx)  (default engine: fast/pdf2docx; use auto or word for complex layouts on Windows)
rebind pdf2docx report.pdf --engine fast --json
rebind pdf2docx report.pdf --engine auto --out ./out --json

# Word (.docx/.doc) -> PDF  (Microsoft Word COM on Windows, LibreOffice fallback)
rebind docx2pdf proposal.docx --json
rebind docx2pdf a.docx b.docx --out ./out --json

# Merge PDFs (in order)
rebind merge part1.pdf part2.pdf --out merged.pdf --json

# Split / extract pages (1-based ranges: "1-3, 5, 8-end") or burst every page
rebind split book.pdf --pages "1-3, 5, 8-end" --json
rebind split book.pdf --burst --out ./pages --json

# Compress PDF (presets: light, balanced, max)
rebind compress scan.pdf --preset balanced --json

# Rotate PDF pages clockwise (90, 180, 270; optional --pages)
rebind rotate slides.pdf --angle 90 --pages "2-4" --json

# Images (PNG/JPG/WEBP) -> PDF (page-size: fit or a4; EXIF auto-oriented)
rebind img2pdf page1.png page2.webp --page-size a4 --out album.pdf --json

# PDF -> Images (format: png or jpg; dpi: 72..600; optional --pages)
rebind pdf2img deck.pdf --format png --dpi 150 --pages "1-3" --json
```

## Response Schema

**Success (exit `0`):**
```json
{
  "ok": true,
  "operation": "compress",
  "outputs": ["D:\\docs\\scan_compressed.pdf"],
  "input_bytes": 4200000,
  "output_bytes": 890000,
  "duration_ms": 310,
  "warnings": []
}
```

**Text extraction success (`rebind text`, exit `0`):**
```json
{
  "ok": true,
  "operation": "text",
  "source": "D:\\docs\\report.pdf",
  "kind": "pdf",
  "format": "text",
  "page_count": 3,
  "extracted_pages": [1, 2],
  "char_count": 1420,
  "duration_ms": 14,
  "warnings": [],
  "text": "...",
  "pages": [{"page": 1, "text": "..."}, {"page": 2, "text": "..."}]
}
```
*(When `--out` is passed, `outputs` and `output_bytes` are returned instead of inline `text`/`pages`.)*

**Error (exit `1`):**
```json
{
  "ok": false,
  "code": "PDF_ENCRYPTED",
  "message": "'locked.pdf' is password-protected and cannot be processed.",
  "hint": "Remove the PDF password first."
}
```

Common error codes: `INVALID_INPUT`, `INVALID_OPTION`, `INVALID_RANGE`, `INVALID_OUTPUT`, `PDF_ENCRYPTED`, `ENGINE_UNAVAILABLE`, `WORD_COM_ERROR`, `CONVERSION_FAILED`.
