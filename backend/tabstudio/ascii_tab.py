"""Render a song as an ASCII guitar tab.

Each row of the output has one line per string, highest string first, with the
measure numbers printed above the bars. Every sixteenth note is one column followed
by a dash separator, so adjacent frets never run together (frets 1 and 2 read as
"1-2-"). A two-digit fret widens its column to two characters. Measures are grouped into rows
so that no line is longer than the requested width. ``render_ascii`` is pure: it
does no I/O and does not validate the song beyond what rendering needs.
"""

from __future__ import annotations

from dataclasses import dataclass

from tabstudio.song_model import STRING_COUNT, Measure, Song

__all__ = ["STRING_LABELS", "render_ascii"]

STRING_LABELS: tuple[str, ...] = ("e", "B", "G", "D", "A", "E")
_LABEL_WIDTH = 1
_SUSTAIN = "-"
_SEPARATOR = "-"


@dataclass(frozen=True)
class _Segment:
    """One measure as columns; each column holds one cell per string, all of equal width.

    A cell is the fret text padded with dashes to the column width, followed by the
    separator, so every column has the same length on all six strings.
    """

    number: int
    columns: tuple[tuple[str, ...], ...]

    @property
    def length(self) -> int:
        """Return the number of characters used by the leading bar and all columns."""
        return 1 + sum(len(column[0]) for column in self.columns)

    def cells(self, string_index: int) -> str:
        """Return the bar and all cells of one string for this measure."""
        return "|" + "".join(column[string_index] for column in self.columns)


def render_ascii(song: Song, width: int = 100) -> str:
    """Return the song as ASCII tab text with lines no longer than ``width``.

    Measure numbers are 1-based, so the first measure of the song is shown as 1.
    An empty song renders as an empty string. Raises ValueError if a note lies
    outside its bar or string range, or if ``width`` cannot fit a single measure.
    """
    bar16 = song.time_signature[0] * 4
    segments = [_build_segment(measure, bar16) for measure in song.measures]
    if not segments:
        return ""
    rows = _wrap(segments, width)
    return "\n\n".join(_render_row(row) for row in rows) + "\n"


def _build_segment(measure: Measure, bar16: int) -> _Segment:
    """Place every note of a measure on the sixteenth grid and size its columns."""
    grid = [[_SUSTAIN] * STRING_COUNT for _ in range(bar16)]
    for event in measure.events:
        if not 0 <= event.pos16 < bar16:
            raise ValueError(
                f"measure {measure.index}: event at pos16 {event.pos16} is outside the bar"
            )
        for note in event.notes:
            if not 1 <= note.string <= STRING_COUNT:
                raise ValueError(
                    f"measure {measure.index}: string {note.string} is outside 1..{STRING_COUNT}"
                )
            grid[event.pos16][note.string - 1] = str(note.fret)
    columns: list[tuple[str, ...]] = []
    for cells in grid:
        width = max(1, max(len(cell) for cell in cells))
        columns.append(tuple(cell.ljust(width, _SUSTAIN) + _SEPARATOR for cell in cells))
    return _Segment(number=measure.index + 1, columns=tuple(columns))


def _wrap(segments: list[_Segment], width: int) -> list[list[_Segment]]:
    """Group measures into rows whose rendered lines fit within ``width``."""
    rows: list[list[_Segment]] = []
    current: list[_Segment] = []
    used = _LABEL_WIDTH + 1  # the string label plus the closing bar
    for segment in segments:
        if not current and used + segment.length > width:
            raise ValueError(f"width {width} is too narrow for measure {segment.number}")
        if current and used + segment.length > width:
            rows.append(current)
            current = []
            used = _LABEL_WIDTH + 1
        current.append(segment)
        used += segment.length
    rows.append(current)
    return rows


def _render_row(row: list[_Segment]) -> str:
    """Return the measure-number line followed by one line per string."""
    total = _LABEL_WIDTH + sum(segment.length for segment in row) + 1
    numbers = [" "] * total
    offset = _LABEL_WIDTH
    for segment in row:
        label = str(segment.number)
        numbers[offset : offset + len(label)] = list(label)
        offset += segment.length
    lines = ["".join(numbers).rstrip()]
    for string_index, label in enumerate(STRING_LABELS):
        body = "".join(segment.cells(string_index) for segment in row)
        lines.append(f"{label}{body}|")
    return "\n".join(lines)
