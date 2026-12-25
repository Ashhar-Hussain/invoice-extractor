"""Words with positions -> rows, read left to right, top to bottom.

OCR gives every word with its box. Photos of receipts are often a little tilted, so
words of one printed line do not share one y value. We estimate the tilt from the
top edges of the words (when the OCR gives four corners) and compare words after
removing it. Two words are on the same row when their centres are closer than half
a typical word height.
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Tuple


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    slope: Optional[float] = None  # top-edge slope dy/dx, when the OCR gives four corners

    @classmethod
    def from_quad(cls, text: str, quad: Sequence[Tuple[float, float]]) -> "Word":
        """quad: four (x, y) corners, starting top-left and going clockwise."""
        xs = [p[0] for p in quad]
        ys = [p[1] for p in quad]
        (tlx, tly), (trx, try_) = quad[0], quad[1]
        slope = (try_ - tly) / (trx - tlx) if trx - tlx > 0 else None
        return cls(text, min(xs), min(ys), max(xs), max(ys), slope)

    @property
    def height(self) -> float:
        return max(1.0, self.y1 - self.y0)

    @property
    def width(self) -> float:
        return max(1.0, self.x1 - self.x0)


def words_from_line(text: str, x0: float, y0: float, x1: float, y1: float) -> List[Word]:
    """Split one OCR text line with its box into words, spreading the box by character position.

    Some OCR engines return whole lines ("TOTAL: 9.00") rather than words; the
    reader works on words, so each word gets the part of the box its characters span.
    """
    out: List[Word] = []
    n = max(1, len(text))
    for m in re.finditer(r"\S+", text):
        a = x0 + (x1 - x0) * m.start() / n
        b = x0 + (x1 - x0) * m.end() / n
        out.append(Word(m.group(0), a, y0, b, y1))
    return out


@dataclass
class Row:
    words: List[Word] = field(default_factory=list)
    cy: float = 0.0  # centre after removing the tilt

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def x0(self) -> float:
        return min(w.x0 for w in self.words)

    @property
    def x1(self) -> float:
        return max(w.x1 for w in self.words)


def estimate_slope(words: Iterable[Word]) -> float:
    """Median top-edge slope of words at least twice as wide as tall (0 if unknown)."""
    s = [w.slope for w in words if w.slope is not None and w.width >= 2 * w.height]
    if len(s) < 3:
        return 0.0
    m = statistics.median(s)
    return m if abs(m) < 0.2 else 0.0  # more than about 11 degrees: do not trust it


def group_rows(words: Sequence[Word], slope: Optional[float] = None) -> List[Row]:
    """Group words into rows, top to bottom, each row's words left to right."""
    words = [w for w in words if w.text.strip()]
    if not words:
        return []
    if slope is None:
        slope = estimate_slope(words)
    h = statistics.median(w.height for w in words)

    def centre(w: Word) -> float:
        return (w.y0 + w.y1) / 2 - slope * (w.x0 + w.x1) / 2

    rows: List[Row] = []
    for w in sorted(words, key=centre):
        c = centre(w)
        if rows and abs(c - rows[-1].cy) <= 0.5 * h:
            r = rows[-1]
            r.words.append(w)
            r.cy = sum(centre(x) for x in r.words) / len(r.words)
        else:
            rows.append(Row([w], c))
    for r in rows:
        r.words.sort(key=lambda w: w.x0)
    # two printed lines can share a centre band when one word is much taller than the
    # rest; split a row where its words overlap horizontally, which never happens in a line
    out: List[Row] = []
    for r in rows:
        line: List[Word] = []
        extra: List[Word] = []
        for w in r.words:
            if line and w.x0 < line[-1].x1 - 0.5 * min(w.width, line[-1].width):
                extra.append(w)
            else:
                line.append(w)
        out.append(Row(line, r.cy))
        if extra:
            out.append(Row(sorted(extra, key=lambda w: w.x0), r.cy + 0.01))
    out.sort(key=lambda r: r.cy)
    return out
