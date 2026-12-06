"""Result annotations derived from the released OCR record."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape
from itertools import groupby

from heocr_desktop import render

# A conservative display threshold on the recognizer's 0–100 scale.
LOW_CONFIDENCE = 65


@dataclass(frozen=True)
class Mark:
    text: str
    page: int | None
    box: list[float] | None
    reason: str


def word_spans(line):
    for word in getattr(line, "words", None) or ():
        start, end = word["start"], word["end"]
        if (0 <= start < end <= len(line.text) and line.text[start:end] == word["text"]
                and word["confidence"] < LOW_CONFIDENCE):
            yield start, end


def block_reason(block):
    if "ocr_sign_unsure" in (block.flags or ()):
        return "why_sign"
    mean = (block.ocr or {}).get("mean_confidence")
    if block.source == "ocr" and isinstance(mean, (int, float)) and 0 <= mean < LOW_CONFIDENCE:
        return "why_confidence"
    return None


def marked_block(block):
    return bool(block_reason(block) or any(any(word_spans(line)) for line in block.lines or ()))


class Annotations:
    def __init__(self):
        self.marks: list[Mark] = []

    def link(self, text, block, box, reason):
        index = len(self.marks)
        self.marks.append(Mark(text, block.page, box, reason))
        return (f'<a class="unsure" id="unsure-{index}" href="heocr:unsure?mark={index}" '
                f'role="button" aria-haspopup="dialog">{render.line_breaks(text)}</a>')

    def text(self, block, text):
        reason = block_reason(block)
        cursor = 0
        last = 0
        parts = []
        for line in block.lines or ():
            # Align by complete line, in order. Repairs can make the block and line texts differ.
            pattern = rf"(?<!\S){re.escape(line.text)}(?!\S)"
            match = re.compile(pattern).search(text, cursor) if line.text else None
            if not match:
                continue
            cursor = match.end()
            spans = list(word_spans(line))
            if reason and not spans:
                spans = [(0, len(line.text))]
            for start, end in spans:
                start, end = match.start() + start, match.start() + end
                if start < last:
                    continue
                parts.append(render.line_breaks(text[last:start]))
                parts.append(self.link(text[start:end], block, line.bbox, reason or "why_confidence"))
                last = end
        if parts:
            return "".join(parts) + render.line_breaks(text[last:])
        if reason and text.strip():
            return self.link(text, block, block.bbox, reason)
        return render.line_breaks(text)

    def cell(self, block, cell):
        if render.CELL_WARNINGS.intersection(cell.flags or ()) and cell.text.strip():
            return self.link(cell.text, block, cell.bbox, "why_cell")
        return render.line_breaks(cell.text or "")

    def body(self, doc, blocks):
        # Keep HeOCR's paragraph joins between ordinary blocks. Marked blocks keep their own geometry.
        for marked, group in groupby(blocks, marked_block):
            if marked:
                yield from ((block, False) for block in group)
            else:
                yield from render.view_blocks(doc, list(group))
