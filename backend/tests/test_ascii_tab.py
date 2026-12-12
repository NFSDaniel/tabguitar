"""Tests for tabstudio.ascii_tab: golden output, two-digit frets, rests, wrapping, empty song."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from tabstudio.ascii_tab import render_ascii
from tabstudio.song_model import (
    TUNINGS,
    Audio,
    BeatMap,
    Event,
    Measure,
    Note,
    Song,
    SongMeta,
    Tuning,
)

GOLDEN = Path(__file__).parent / "golden" / "ascii_tab_small.txt"
LABELS = ("e", "B", "G", "D", "A", "E")


def _note(string: int, fret: int) -> Note:
    return Note(
        string=string,
        fret=fret,
        midi=TUNINGS["standard"][string - 1] + fret,
        t_onset=0.0,
        confidence=0.9,
        palm_mute=False,
    )


def _event(pos16: int, dur16: int, *notes: Note) -> Event:
    return Event(pos16=pos16, dur16=dur16, chord_name=None, notes=tuple(notes))


def _rest(pos16: int, dur16: int) -> Event:
    return _event(pos16, dur16)


def _measure(index: int, *events: Event) -> Measure:
    return Measure(index=index, start_beat=index * 4, events=tuple(events))


def _song(*measures: Measure) -> Song:
    return Song(
        format_version=1,
        pipeline_version="0.1.0",
        song_id="0123456789abcdef",
        meta=SongMeta(
            title="Test",
            artist="Test",
            duration_sec=10.0,
            source_filename="test.wav",
            created_at="2026-12-12T10:00:00Z",
        ),
        tuning=Tuning(name="standard", midi=TUNINGS["standard"]),
        audio=Audio(sample_rate=44100, stems=()),
        time_signature=(4, 4),
        beat_map=BeatMap(tempo_bpm_median=120.0, beats=()),
        measures=tuple(measures),
    )


def _small_song() -> Song:
    """Two measures: a power chord, a short run, a rest, and a bar of single notes."""
    return _song(
        _measure(
            0,
            _event(0, 4, _note(6, 0), _note(5, 2)),
            _event(4, 4, _note(4, 2)),
            _rest(8, 8),
        ),
        _measure(
            1,
            _event(0, 2, _note(1, 3)),
            _event(2, 2, _note(1, 5)),
            _event(4, 4, _note(2, 1)),
            _event(8, 4, _note(3, 0)),
            _rest(12, 4),
        ),
    )


def test_small_song_matches_golden_file() -> None:
    assert render_ascii(_small_song()) == GOLDEN.read_text(encoding="utf-8")


def test_two_digit_fret_widens_its_column() -> None:
    song = _song(_measure(0, _event(0, 16, _note(6, 12), _note(1, 0))))

    lines = render_ascii(song).splitlines()

    assert lines == [
        " 1",
        "e|0--" + "--" * 15 + "|",
        "B|" + "-" * 33 + "|",
        "G|" + "-" * 33 + "|",
        "D|" + "-" * 33 + "|",
        "A|" + "-" * 33 + "|",
        "E|12-" + "--" * 15 + "|",
    ]


def test_adjacent_single_digit_frets_stay_separated() -> None:
    song = _song(_measure(0, _event(0, 1, _note(1, 1)), _event(1, 1, _note(1, 2)), _rest(2, 14)))

    lines = render_ascii(song).splitlines()

    assert lines[1].startswith("e|1-2-")
    assert "12" not in lines[1]


def test_rest_is_drawn_as_dashes_on_every_string() -> None:
    song = _song(_measure(0, _rest(0, 16)))

    lines = render_ascii(song).splitlines()

    assert lines[1:] == [f"{label}|{'--' * 16}|" for label in LABELS]


def test_rows_wrap_to_width_and_number_their_measures() -> None:
    song = _song(*(_measure(i, _rest(0, 16)) for i in range(6)))

    text = render_ascii(song, width=100)
    rows = text.rstrip("\n").split("\n\n")

    # Each measure is 33 characters wide, so two measures fit in 100 characters.
    assert len(rows) == 3
    for line in text.splitlines():
        assert len(line) <= 100
    for row_index, row in enumerate(rows):
        numbers = row.splitlines()[0]
        assert numbers[1] == str(2 * row_index + 1)
        assert numbers[1 + 33] == str(2 * row_index + 2)


def test_width_too_narrow_for_one_measure_raises() -> None:
    song = _song(_measure(0, _rest(0, 16)))

    with pytest.raises(ValueError, match="too narrow"):
        render_ascii(song, width=34)
    assert render_ascii(song, width=35).count("\n") == 7


def test_row_exactly_at_width_is_not_wrapped() -> None:
    song = _song(_measure(0, _rest(0, 16)), _measure(1, _rest(0, 16)))

    single = render_ascii(song, width=68)
    assert "\n\n" not in single
    string_lines = single.splitlines()[1:]
    assert len(string_lines) == 6
    assert all(len(line) == 68 for line in string_lines)

    assert render_ascii(song, width=67).count("\n\n") == 1


def test_event_outside_bar_raises() -> None:
    for pos16 in (16, -1):
        song = _song(_measure(0, _event(pos16, 1, _note(1, 0))))
        with pytest.raises(ValueError, match="outside the bar"):
            render_ascii(song)


def test_string_out_of_range_raises() -> None:
    for string in (7, 0):
        note = replace(_note(1, 0), string=string)
        song = _song(_measure(0, _event(0, 16, note)))
        with pytest.raises(ValueError, match="outside 1..6"):
            render_ascii(song)


def test_empty_song_renders_as_empty_string() -> None:
    assert render_ascii(_song()) == ""
