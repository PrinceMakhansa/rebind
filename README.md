# Ream

A fast, 100% local, ad-free document conversion utility for Windows.

No uploads, no ads, no file size caps — trigger conversions from Windows File Explorer's right-click menu, a minimal desktop drop-zone window, or the command line.

## Features

- **PDF ↔ Word (`.docx`)** — Fast pure-Python conversion (`pdf2docx`) plus optional high-fidelity Microsoft Word COM mode. Word → PDF uses Microsoft Word COM natively with automatic LibreOffice (`soffice`) fallback.
- **PDF utilities** — Merge (ordered), split (extract page ranges or burst every page), compress (`light`, `balanced`, `max`), and rotate (`90°`, `180°`, `270°`, full or partial page range).
- **Images ↔ PDF** — Combine `PNG`, `JPG`, and `WEBP` (with EXIF auto-orientation and alpha flattening) into PDF (`fit` or `A4`), or render PDF pages to `PNG`/`JPG`.
- **Safe by default** — Source files are never modified. Outputs write atomically next to source files with automatic ` (2)` suffixing if a file already exists.

## Requirements

- Windows 10/11 (core CLI & `PyMuPDF`/`Pillow`/`pdf2docx` work cross-platform; Explorer context menu and Microsoft Word COM are Windows-only)
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- For `.docx` → `.pdf`: Microsoft Word **or** LibreOffice (`soffice`) installed locally

## Installation

```powershell
git clone https://github.com/<your-username>/ream.git
cd ream
uv sync
```

## Usage

### Desktop Drop-Zone UI

```powershell
uv run ream
```

Drop one or more files onto the window (or click **Choose files**). Ream detects the file types and presents only the relevant actions.

### Windows Explorer Right-Click Menu

Register per-user `HKCU` context menus (no Administrator / UAC prompt required):

```powershell
uv run ream install-menu
```

Remove them at any time:

```powershell
uv run ream uninstall-menu
```

> **Windows 11 note:** Classic per-user registry submenus appear under **Show more options** (`Shift + Right-Click`). On Windows 10 they appear directly in the right-click menu.

Right-click menu actions run silently via `pythonw.exe` (no console window flash) and show a Windows toast notification when complete.

### CLI

```powershell
# PDF <-> Word
uv run ream pdf2docx report.pdf [--engine fast|word] [--out DIR]
uv run ream docx2pdf proposal.docx [--out DIR]

# PDF utilities
uv run ream merge a.pdf b.pdf c.pdf [--out combined.pdf]
uv run ream split book.pdf --pages "1-3, 5, 8-end"
uv run ream split book.pdf --burst
uv run ream compress scan.pdf --preset balanced
uv run ream rotate slides.pdf --angle 90 [--pages "2-4"]

# Images <-> PDF
uv run ream img2pdf page1.png page2.webp --page-size a4
uv run ream pdf2img deck.pdf --format png --dpi 150 [--pages "1-3"]

# Open desktop UI preloaded with files
uv run ream open report.pdf
```

## Configuration

Settings are stored at `%APPDATA%\ream\config.json` and can be edited from the **Settings** dialog in the desktop UI:

- **PDF to Word engine:** `fast` (`pdf2docx`, default) or `word` (Microsoft Word COM)
- **Output location:** next to source file (default) or a custom folder
- **Explorer context menu:** install / uninstall toggle

## Development

```powershell
uv run pytest -m "not word" -v   # fast suite (no Word launch)
uv run pytest -v                 # full suite including live Word COM smoke test
uv run ruff check src/ tests/
```

## License

[MIT](LICENSE)
