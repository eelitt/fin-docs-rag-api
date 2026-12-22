from dataclasses import dataclass

import pymupdf

from fin_docs_rag.domain.verify import figures_in


class NoTextLayer(Exception):
    """The PDF has no extractable text. v1 does not OCR it."""


@dataclass(frozen=True)
class PdfPage:
    number: int
    text: str


def parse_pdf(data: bytes, on_page=None, *, max_pages=None, max_chars=None) -> list[PdfPage]:
    pages = []
    characters = 0
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass:
            raise ValueError("The PDF is password protected.")
        total = document.page_count
        if max_pages is not None and total > max_pages:
            raise ValueError("The PDF has too many pages.")
        for index, page in enumerate(document, start=1):
            text = _page_text(page)
            characters += len(text)
            if max_chars is not None and characters > max_chars:
                raise ValueError("The PDF has too much extracted text.")
            if text:
                pages.append(PdfPage(number=index, text=text))
            if on_page is not None:
                on_page(index, total)
    if not pages:
        raise NoTextLayer("PDF has no text layer")
    return pages


def _page_text(page: pymupdf.Page) -> str:
    blocks = [block for block in page.get_text("blocks") if block[6] == 0 and block[4].strip()]
    lines = []
    for block in _reading_order(blocks):
        lines.extend(_block_lines(block[4]))
    return "\n".join(lines)


def _block_lines(raw: str) -> list[str]:
    lines = [" ".join(line.split()) for line in raw.replace("\r", "").split("\n") if line.strip()]
    split = _figure_row(lines)
    if split is None:
        return lines
    label = lines[split - 1]
    return lines[: split - 1] + [f"{label} {line}" for line in lines[split:]]


def _figure_row(lines: list[str]) -> int | None:
    if len(lines) < 3:
        return None
    index = len(lines)
    while index > 0 and len(figures_in(lines[index - 1])) == 1:
        index -= 1
    if len(lines) - index < 2 or index == 0:
        return None
    if any(figures_in(line) for line in lines[:index]):
        return None
    return index


def _reading_order(blocks: list[tuple]) -> list[tuple]:
    split = _column_split(blocks)
    if split is None:
        return sorted(blocks, key=lambda block: (block[1], block[0]))
    spanning = []
    left = []
    right = []
    for block in blocks:
        if block[0] < split < block[2]:
            spanning.append(block)
        elif (block[0] + block[2]) / 2 < split:
            left.append(block)
        else:
            right.append(block)
    spanning.sort(key=lambda block: block[1])
    left.sort(key=lambda block: block[1])
    right.sort(key=lambda block: block[1])
    # Above each full-width block, read the left column and then the right column.
    ordered = []
    left_index = 0
    right_index = 0
    for span in spanning + [None]:
        cut = span[1] if span is not None else float("inf")
        while left_index < len(left) and left[left_index][1] < cut:
            ordered.append(left[left_index])
            left_index += 1
        while right_index < len(right) and right[right_index][1] < cut:
            ordered.append(right[right_index])
            right_index += 1
        if span is not None:
            ordered.append(span)
    return ordered


def _column_split(blocks: list[tuple]) -> float | None:
    if len(blocks) < 6:
        return None
    left_edge = min(block[0] for block in blocks)
    right_edge = max(block[2] for block in blocks)
    span = right_edge - left_edge
    if span <= 0:
        return None
    narrow = [block for block in blocks if (block[2] - block[0]) < span * 0.6]
    if len(narrow) < 6:
        return None
    centers = sorted((block[0] + block[2]) / 2 for block in narrow)
    best_gap = 0.0
    split = None
    for earlier, later in zip(centers, centers[1:]):
        gap = later - earlier
        midpoint = (earlier + later) / 2
        if gap < 24:
            continue
        if not (left_edge + span * 0.3 < midpoint < left_edge + span * 0.7):
            continue
        if gap > best_gap:
            best_gap = gap
            split = midpoint
    if split is None:
        return None
    left = sum(1 for center in centers if center < split)
    right = len(centers) - left
    if left < 3 or right < 3:
        return None
    return split
