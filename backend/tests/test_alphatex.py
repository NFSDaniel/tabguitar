"""Tests for tabstudio.alphatex: golden output, beat counts, durations and escaping."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest
from tabstudio.alphatex import _duration_token, to_alphatex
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

GOLDEN = Path(__file__).parent / "golden" / "alphatex_fixture_excerpt.alphatex"

# First four bars of spikes/sync/public/fixture/song.alphatex, in the same notation.
FIXTURE_BARS = (
    "0.6.8 0.6.8 3.6.8 0.6.8 5.6.8 0.6.8 7.6.8 5.6.8 |",
    "(0.6 2.5).8 0.6.8 3.6.8 0.6.8 5.6.8 0.6.8 7.6.8 5.6.8 |",
    "0.6.8 0.6.8 3.6.8 0.6.8 (5.6 7.5).8 0.6.8 7.6.8 5.6.8 |",
    "0.6.8 0.6.8 3.6.8 r.8 5.6.8 0.6.8 7.6.4",
)
_FIXTURE_TOKEN = re.compile(r"^(?:\(([^)]*)\)|(\d+)\.(\d+)|r)\.(\d+)$")
_BEAT_TOKEN = re.compile(r"(\([^)]*\)|\d+\.\d+|r)\.(\d+)(\{d\})?")


def _note(string: int, fret: int) -> Note:
    return Note(
        string=string,
        fret=fret,
        midi=TUNINGS["standard"][string - 1] + fret,
        t_onset=0.0,
        confidence=0.9,
        palm_mute=False,
    )


def _song(
    bars: list[list[Event]],
    *,
    title: str = "Test",
    artist: str = "Test",
    tempo: float = 100.0,
) -> Song:
    return Song(
        format_version=1,
        pipeline_version="0.1.0",
        song_id="0" * 16,
        meta=SongMeta(
            title=title,
            artist=artist,
            duration_sec=10.0,
            source_filename="source.wav",
            created_at="2026-12-11T10:00:00Z",
        ),
        tuning=Tuning(name="standard", midi=TUNINGS["standard"]),
        audio=Audio(sample_rate=44100, stems=()),
        time_signature=(4, 4),
        beat_map=BeatMap(tempo_bpm_median=tempo, beats=()),
        measures=tuple(
            Measure(index=i, start_beat=i * 4, events=tuple(events))
            for i, events in enumerate(bars)
        ),
    )


def _events_from_fixture_line(line: str) -> list[Event]:
    """Turn one fixture bar into events, with pos16 running from 0 within the bar."""
    events: list[Event] = []
    pos16 = 0
    for token in re.findall(r"\([^)]*\)\.\d+|\S+", line.removesuffix(" |")):
        match = _FIXTURE_TOKEN.match(token)
        assert match is not None, f"unexpected fixture token {token!r}"
        chord, fret, string, dur = match.groups()
        dur16 = 16 // int(dur)
        if chord is not None:
            notes = tuple(
                _note(int(s), int(f)) for f, s in (pair.split(".") for pair in chord.split())
            )
        elif fret is not None:
            notes = (_note(int(string), int(fret)),)
        else:
            notes = ()
        events.append(Event(pos16=pos16, dur16=dur16, chord_name=None, notes=notes))
        pos16 += dur16
    return events


def _count_beats(alphatex: str) -> int:
    """Count alphaTex beats: one per token after the header, chords and rests included."""
    body = alphatex.split(".\n", 1)[1]
    return len(_BEAT_TOKEN.findall(body))


def test_golden_fixture_excerpt() -> None:
    bars = [_events_from_fixture_line(line) for line in FIXTURE_BARS]
    song = _song(bars, title="TabStudio sync fixture", artist="Synthetic", tempo=100.0)
    assert to_alphatex(song) == GOLDEN.read_text(encoding="utf-8")


def test_beat_count_equals_event_count() -> None:
    bars = [
        [
            Event(0, 12, None, (_note(6, 0),)),
            Event(12, 3, None, (_note(5, 2), _note(4, 2))),
            Event(15, 1, None, ()),
        ],
        [Event(0, 16, None, ())],
        [
            Event(0, 8, None, (_note(1, 5),)),
            Event(8, 6, None, ()),
            Event(14, 2, None, (_note(2, 3),)),
        ],
    ]
    song = _song(bars)
    total_events = sum(len(events) for events in bars)
    assert _count_beats(to_alphatex(song)) == total_events == 7


def test_every_allowed_duration_has_a_token() -> None:
    expected = {
        1: "16",
        2: "8",
        3: "8{d}",
        4: "4",
        6: "4{d}",
        8: "2",
        12: "2{d}",
        16: "1",
    }
    for dur16, token in expected.items():
        assert _duration_token(dur16) == token


def test_unknown_duration_is_rejected() -> None:
    with pytest.raises(ValueError):
        _duration_token(5)


def test_header_has_tempo_rounded_and_tuning_names() -> None:
    text = to_alphatex(_song([[Event(0, 16, None, ())]], tempo=118.6))
    lines = text.splitlines()
    assert lines[0] == '\\title "Test"'
    assert lines[1] == '\\artist "Test"'
    assert lines[2] == "\\tempo 119"
    assert lines[3] == "\\tuning e4 b3 g3 d3 a2 e2"
    assert lines[4] == "."


def test_title_and_artist_quotes_and_backslashes_are_escaped() -> None:
    song = _song(
        [[Event(0, 16, None, ())]],
        title='Say "hi" \\ bye',
        artist='Trupa "X"',
    )
    lines = to_alphatex(song).splitlines()
    assert lines[0] == '\\title "Say \\"hi\\" \\\\ bye"'
    assert lines[1] == '\\artist "Trupa \\"X\\""'


def test_diacritics_are_kept_and_normalised_to_nfc() -> None:
    # Decomposed input (base letter + combining mark) must come out precomposed.
    decomposed = "Căntec şi ţ"
    artist = "Ștefan țarăn"
    song = _song([[Event(0, 16, None, ())]], title=decomposed, artist=artist)
    lines = to_alphatex(song).splitlines()
    assert lines[0] == '\\title "Căntec şi ţ"'
    assert lines[1] == f'\\artist "{artist}"'


def test_tuning_names_for_drop_tuning_with_sharps() -> None:
    song = replace(
        _song([[Event(0, 16, None, ())]]),
        tuning=Tuning(name="custom", midi=(64, 59, 54, 49, 44, 39)),
    )
    lines = to_alphatex(song).splitlines()
    assert lines[3] == "\\tuning e4 b3 f#3 c#3 g#2 d#2"


def test_newline_and_tab_in_title_become_single_spaces() -> None:
    song = _song([[Event(0, 16, None, ())]], title="Linia 1\nLinia\t2")
    lines = to_alphatex(song).splitlines()
    assert lines[0] == '\\title "Linia 1 Linia 2"'


def test_empty_song_has_header_only() -> None:
    assert to_alphatex(_song([])) == (
        '\\title "Test"\n\\artist "Test"\n\\tempo 100\n\\tuning e4 b3 g3 d3 a2 e2\n.\n'
    )
