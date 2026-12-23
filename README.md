# <img src="src/rebind/ui/assets/rebind.svg" width="28" height="28" align="absmiddle" alt="Rebind logo" /> Rebind

A fast, local document conversion utility for Windows.

No uploads or file size caps — trigger conversions from Windows File Explorer's right-click menu, a minimal desktop drop-zone window, the command line, or directly from AI coding agents.

## Features

- **PDF ↔ Word (`.docx`)** — Fast pure-Python conversion (`pdf2docx`) plus optional high-fidelity Microsoft Word COM mode. Word → PDF uses Microsoft Word COM natively with automatic LibreOffice (`soffice`) fallback.
- **PDF utilities** — Merge (ordered), split (extract page ranges or burst every page), compress (`light`, `balanced`, `max`), and rotate (`90°`, `180°`, `270°`, full or partial page range).
- **Images ↔ PDF** — Combine `PNG`, `JPG`, and `WEBP` (with EXIF auto-orientation and alpha flattening) into PDF (`fit` or `A4`), or render PDF pages to `PNG`/`JPG`.
- **Agent-ready CLI** — Universal `--json` output, `rebind inspect` metadata checks, and `rebind text` PDF/DOCX text & Markdown extraction, plus a bundled `SKILL.md` so AI agents read and convert documents directly instead of writing throwaway scripts.
- **Safe by default** — Source files are never modified. Outputs write atomically next to source files with automatic ` (2)` suffixing if a file already exists.

## Requirements

- Windows 10/11 (core CLI & `PyMuPDF`/`Pillow`/`pdf2docx` work cross-platform; Explorer context menu and Microsoft Word COM are Windows-only)
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/)
- For `.docx` → `.pdf`: Microsoft Word **or** LibreOffice (`soffice`) installed locally

## Installation

### Global CLI (recommended for daily use & AI agents)

```powershell
uv tool install git+https://github.com/PrinceMakhansa/rebind.git
```

Once installed, `rebind` is available from any terminal or agent session.

### From source (development)

```powershell
git clone https://github.com/PrinceMakhansa/rebind.git
cd rebind
uv sync
```

## Usage

### Desktop Drop-Zone UI

```powershell
rebind
```

Drop one or more files onto the window (or click **Choose files**). Rebind detects the file types and presents only the relevant actions.

### Windows Explorer Right-Click Menu

Register per-user `HKCU` context menus (no Administrator / UAC prompt required):

```powershell
rebind install-menu
```

Remove them at any time:

```powershell
rebind uninstall-menu
```

> **Windows 11 note:** Classic per-user registry submenus appear under **Show more options** (`Shift + Right-Click`). On Windows 10 they appear directly in the right-click menu.

Right-click menu actions run silently via `pythonw.exe` (no console window flash) and show a Windows toast notification when complete.

### CLI

Add `--json` before or after any subcommand for structured JSON output.

```powershell
# Inspect page count, size, and encryption
rebind inspect report.pdf --json

# Extract text or Markdown from PDF or Word (.docx)
rebind text report.pdf --pages "1-3" --format markdown [--out notes.md]
rebind text proposal.docx --json

# PDF <-> Word
rebind pdf2docx report.pdf [--engine fast|word|auto] [--out DIR]
rebind docx2pdf proposal.docx [--out DIR]

# PDF utilities
rebind merge a.pdf b.pdf c.pdf [--out combined.pdf]
rebind split book.pdf --pages "1-3, 5, 8-end"
rebind split book.pdf --burst
rebind compress scan.pdf --preset balanced
rebind rotate slides.pdf --angle 90 [--pages "2-4"]

# Images <-> PDF
rebind img2pdf page1.png page2.webp --page-size a4
rebind pdf2img deck.pdf --format png --dpi 150 [--pages "1-3"]

# Open desktop UI preloaded with files
rebind open report.pdf
```

*(If running from a local clone without `uv tool install`, prefix commands with `uv run`.)*

## For AI Agents

This repository ships an Agent Skill at [`skills/rebind/SKILL.md`](skills/rebind/SKILL.md) compatible with Claude Code, Cursor, Codex, Antigravity, and OpenCode.

Install the skill directly from GitHub:

```bash
npx skills add PrinceMakhansa/rebind
```

With the skill installed and `rebind` on `PATH`, agents automatically inspect and convert documents via `rebind <command> --json` instead of writing ad-hoc Python scripts:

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

## Configuration

Settings are stored at `%APPDATA%\rebind\config.json` and can be edited from the **Settings** dialog in the desktop UI:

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
