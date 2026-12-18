from __future__ import annotations

from rebind.core.models import RebindError


def parse_page_ranges(spec: str, total_pages: int) -> list[int]:
    """Parse 1-based page range spec ('1-3, 5, 8-end') into 0-based indices."""
    if total_pages < 1:
        raise RebindError("INVALID_RANGE", "Document has no pages.")

    text = spec.strip()
    if not text:
        raise RebindError(
            "INVALID_RANGE",
            "Page range cannot be empty.",
            hint="Example: 1-3, 5, 8-end",
        )

    seen: set[int] = set()
    indices: list[int] = []

    for raw_token in text.split(","):
        token = raw_token.strip().lower()
        if not token:
            raise RebindError("INVALID_RANGE", f"Invalid page range: '{spec}'.")

        if "-" in token:
            parts = token.split("-")
            if len(parts) != 2:
                raise RebindError(
                    "INVALID_RANGE",
                    f"Invalid page range token: '{raw_token.strip()}'.",
                )
            start_s, end_s = parts[0].strip(), parts[1].strip()
            if not start_s:
                raise RebindError("INVALID_RANGE", f"Missing start page in '{raw_token.strip()}'.")
            start = _parse_page_number(start_s, total_pages)
            end = total_pages if end_s in ("", "end") else _parse_page_number(end_s, total_pages)
            if start > end:
                raise RebindError(
                    "INVALID_RANGE",
                    f"Start page {start} is greater than end page {end} in '{raw_token.strip()}'.",
                )
            for page_num in range(start, end + 1):
                idx = page_num - 1
                if idx not in seen:
                    seen.add(idx)
                    indices.append(idx)
        else:
            page_num = _parse_page_number(token, total_pages)
            idx = page_num - 1
            if idx not in seen:
                seen.add(idx)
                indices.append(idx)

    return indices


def _parse_page_number(token: str, total_pages: int) -> int:
    if token == "end":
        return total_pages
    if not token.isdigit():
        raise RebindError("INVALID_RANGE", f"'{token}' is not a valid page number.")
    value = int(token)
    if value < 1 or value > total_pages:
        unit = "page" if total_pages == 1 else "pages"
        raise RebindError(
            "INVALID_RANGE",
            f"Page {value} is out of range (document has {total_pages} {unit}).",
        )
    return value
