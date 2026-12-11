"""Tests for tabstudio.song_model: invariants, serialization, atomic persistence."""

import dataclasses
import json
from pathlib import Path

import pytest
from tabstudio import song_model
from tabstudio.song_model import (
    ALLOWED_DUR16,
    TUNINGS,
    Audio,
    Beat,
    BeatMap,
    Event,
    Measure,
    Note,
    Song,
    SongFormatError,
    SongMeta,
    Tuning,
    UnsupportedFormatVersionError,
    from_dict,
    load_song,
    save_song,
    to_dict,
    validate,
)


def _note(string: int, fret: int, midi: int, palm_mute: bool = False) -> Note:
    return Note(
        string=string,
        fret=fret,
        midi=midi,
        t_onset=0.21,
        confidence=0.8,
        palm_mute=palm_mute,
    )


def _valid_song() -> Song:
    beats = tuple(Beat(t=0.5 * i, downbeat=i % 4 == 0, extrapolated=False) for i in range(8))
    beats += (Beat(t=4.5, downbeat=False, extrapolated=True),)
    measure0 = Measure(
        index=0,
        start_beat=0,
        events=(
            Event(pos16=0, dur16=4, chord_name="E5", notes=(_note(6, 0, 40), _note(5, 2, 47))),
            Event(pos16=4, dur16=4, chord_name=None, notes=()),
            Event(pos16=8, dur16=8, chord_name="C", notes=(_note(4, 2, 52), _note(1, 0, 64))),
        ),
    )
    measure1 = Measure(
        index=1,
        start_beat=4,
        events=(
            Event(pos16=0, dur16=12, chord_name=None, notes=()),
            Event(pos16=12, dur16=4, chord_name="G", notes=(_note(3, 0, 55),)),
        ),
    )
    return Song(
        format_version=1,
        pipeline_version="0.1.0",
        song_id="3fa9c2e17b0d4a55",
        meta=SongMeta(
            title="Test Song",
            artist="Tester",
            duration_sec=4.0,
            source_filename="song.mp3",
            created_at="2026-12-11T10:00:00Z",
        ),
        tuning=Tuning(name="standard", midi=(64, 59, 55, 50, 45, 40)),
        audio=Audio(
            sample_rate=44100,
            stems=(
                ("guitar", "stems/guitar.flac"),
                ("vocals", "stems/vocals.flac"),
                ("bass", "stems/bass.flac"),
                ("drums", "stems/drums.flac"),
                ("rest", "stems/rest.flac"),
                ("click", "stems/click.flac"),
            ),
        ),
        time_signature=(4, 4),
        beat_map=BeatMap(tempo_bpm_median=118.6, beats=beats),
        measures=(measure0, measure1),
    )


def _with_events(song: Song, measure_index: int, events: tuple[Event, ...]) -> Song:
    measures = list(song.measures)
    measures[measure_index] = dataclasses.replace(measures[measure_index], events=events)
    return dataclasses.replace(song, measures=tuple(measures))


def _with_event0_notes(song: Song, notes: tuple[Note, ...]) -> Song:
    first = dataclasses.replace(song.measures[0].events[0], notes=notes)
    return _with_events(song, 0, (first,) + song.measures[0].events[1:])


def _with_beats(song: Song, beats: tuple[Beat, ...]) -> Song:
    return dataclasses.replace(song, beat_map=dataclasses.replace(song.beat_map, beats=beats))


def _assert_problem(problems: list[str], needle: str) -> None:
    assert problems, "expected validate() to report a problem"
    assert any(needle in problem for problem in problems), problems


def test_valid_song_has_no_problems() -> None:
    assert validate(_valid_song()) == []


def test_to_dict_has_v1_layout() -> None:
    data = to_dict(_valid_song())
    assert data["format_version"] == 1
    assert data["tuning"] == {"name": "standard", "midi": [64, 59, 55, 50, 45, 40]}
    assert data["audio"]["stems"]["click"] == "stems/click.flac"
    assert data["time_signature"] == [4, 4]
    assert data["measures"][1]["events"][0]["notes"] == []


def test_dict_round_trip_is_equal() -> None:
    song = _valid_song()
    assert from_dict(json.loads(json.dumps(to_dict(song)))) == song


def test_json_round_trip_is_identical() -> None:
    first = json.dumps(to_dict(_valid_song()), indent=2, ensure_ascii=False)
    second = json.dumps(to_dict(from_dict(json.loads(first))), indent=2, ensure_ascii=False)
    assert first == second


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    song = _valid_song()
    path = tmp_path / "song.json"
    save_song(song, path)
    loaded = load_song(path)
    assert loaded == song
    first_bytes = path.read_bytes()
    save_song(loaded, path)
    assert path.read_bytes() == first_bytes
    assert first_bytes.endswith(b"\n")


def test_load_rejects_format_version_2(tmp_path: Path) -> None:
    data = to_dict(_valid_song())
    data["format_version"] = 2
    path = tmp_path / "song.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    before = sorted(p.name for p in tmp_path.iterdir())
    with pytest.raises(UnsupportedFormatVersionError):
        load_song(path)
    assert issubclass(UnsupportedFormatVersionError, ValueError)
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    assert json.loads(path.read_text(encoding="utf-8")) == data


def test_from_dict_reports_missing_key() -> None:
    data = to_dict(_valid_song())
    del data["tuning"]
    with pytest.raises(SongFormatError, match="missing key 'tuning'"):
        from_dict(data)


def test_save_leaves_only_target_on_success(tmp_path: Path) -> None:
    save_song(_valid_song(), tmp_path / "song.json")
    assert [p.name for p in tmp_path.iterdir()] == ["song.json"]


def test_save_failure_keeps_previous_file_and_removes_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "song.json"
    path.write_text("OLD", encoding="utf-8")

    def failing_replace(src: str, dst: str) -> None:
        raise OSError("simulated crash")

    monkeypatch.setattr(song_model.os, "replace", failing_replace)
    with pytest.raises(OSError, match="simulated crash"):
        save_song(_valid_song(), path)
    assert path.read_text(encoding="utf-8") == "OLD"
    assert [p.name for p in tmp_path.iterdir()] == ["song.json"]


def test_save_failure_creates_no_target_and_no_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "song.json"

    def failing_replace(src: str, dst: str) -> None:
        raise OSError("simulated crash")

    monkeypatch.setattr(song_model.os, "replace", failing_replace)
    with pytest.raises(OSError, match="simulated crash"):
        save_song(_valid_song(), path)
    assert not path.exists()
    assert list(tmp_path.iterdir()) == []


def test_tunings_are_exact() -> None:
    assert TUNINGS == {
        "standard": (64, 59, 55, 50, 45, 40),
        "eb": (63, 58, 54, 49, 44, 39),
        "dropd": (64, 59, 55, 50, 45, 38),
    }


def test_allowed_dur16_is_exact() -> None:
    assert ALLOWED_DUR16 == {1, 2, 3, 4, 6, 8, 12, 16}


def test_dataclasses_are_frozen() -> None:
    song = _valid_song()
    with pytest.raises(dataclasses.FrozenInstanceError):
        song.song_id = "changed"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        song.meta.title = "changed"  # type: ignore[misc]
    assert isinstance(song.measures, tuple)
    assert isinstance(song.measures[0].events, tuple)


# Invariant 1: strings 1..6, tuning.midi has 6 entries, named tunings match TUNINGS.


@pytest.mark.parametrize("string", [0, 7])
def test_inv1_note_string_out_of_range(string: int) -> None:
    song = _with_event0_notes(_valid_song(), (_note(string, 0, 40),))
    _assert_problem(validate(song), "outside 1..6")


def test_inv1_tuning_midi_wrong_length() -> None:
    song = dataclasses.replace(_valid_song(), tuning=Tuning("custom", (64, 59, 55, 50, 45)))
    _assert_problem(validate(song), "must have 6 entries")


def test_inv1_named_tuning_midi_mismatch() -> None:
    song = dataclasses.replace(_valid_song(), tuning=Tuning("standard", (64, 59, 55, 50, 45, 41)))
    _assert_problem(validate(song), "does not match TUNINGS")


# Invariant 2: beats strictly increasing; real beats inside [0, duration_sec].


def test_inv2_beats_not_strictly_increasing() -> None:
    beats = list(_valid_song().beat_map.beats)
    beats[3] = dataclasses.replace(beats[3], t=0.9)
    _assert_problem(validate(_with_beats(_valid_song(), tuple(beats))), "not strictly after")


def test_inv2_real_beat_after_duration() -> None:
    beats = list(_valid_song().beat_map.beats)
    beats[8] = dataclasses.replace(beats[8], extrapolated=False)
    _assert_problem(validate(_with_beats(_valid_song(), tuple(beats))), "outside")


def test_inv2_real_beat_before_zero() -> None:
    beats = list(_valid_song().beat_map.beats)
    beats[0] = dataclasses.replace(beats[0], t=-0.5)
    _assert_problem(validate(_with_beats(_valid_song(), tuple(beats))), "outside")


# Invariant 3: measure index consecutive from 0, start_beat = index * beats_per_bar, beats exist.


def test_inv3_measure_index_not_consecutive() -> None:
    song = _valid_song()
    measures = (song.measures[0], dataclasses.replace(song.measures[1], index=5))
    _assert_problem(validate(dataclasses.replace(song, measures=measures)), "index is 5")


def test_inv3_wrong_start_beat() -> None:
    song = _valid_song()
    measures = (song.measures[0], dataclasses.replace(song.measures[1], start_beat=3))
    _assert_problem(
        validate(dataclasses.replace(song, measures=measures)), "start_beat is 3, expected 4"
    )


def test_inv3_measure_beyond_beat_map() -> None:
    song = _with_beats(_valid_song(), _valid_song().beat_map.beats[:7])
    _assert_problem(validate(song), "beat_map has only 7 beats")


# Invariant 4: time signature is [4,4] or [3,4].


def test_inv4_bad_time_signature() -> None:
    song = dataclasses.replace(_valid_song(), time_signature=(6, 8))
    _assert_problem(validate(song), "time_signature must be")


@pytest.mark.parametrize("time_signature", [(), (4,)])
def test_inv4_malformed_time_signature_does_not_crash(time_signature: tuple[int, ...]) -> None:
    song = dataclasses.replace(_valid_song(), time_signature=time_signature)  # type: ignore[arg-type]
    problems = validate(song)
    assert problems == [f"time_signature must be [4, 4] or [3, 4], got {list(time_signature)}"]


# Invariant 5: events sorted, contiguous, non-overlapping, summing to the bar, dur16 allowed.


def test_inv5_unsorted_events() -> None:
    e0, e1, e2 = _valid_song().measures[0].events
    song = _with_events(_valid_song(), 0, (e0, e2, e1))
    _assert_problem(validate(song), "not sorted by pos16")


def test_inv5_overlapping_events() -> None:
    e0, e1, e2 = _valid_song().measures[0].events
    song = _with_events(_valid_song(), 0, (e0, dataclasses.replace(e1, pos16=2), e2))
    _assert_problem(validate(song), "overlaps the previous event")


def test_inv5_gap_between_events() -> None:
    e0, _, e2 = _valid_song().measures[0].events
    song = _with_events(_valid_song(), 0, (e0, e2))
    _assert_problem(validate(song), "leaves a gap of 4 sixteenths")


def test_inv5_wrong_sum_of_dur16() -> None:
    e0, e1, e2 = _valid_song().measures[0].events
    song = _with_events(_valid_song(), 0, (e0, e1, dataclasses.replace(e2, dur16=4)))
    _assert_problem(validate(song), "sum to 12, expected 16")


def test_inv5_disallowed_dur16() -> None:
    e0, e1, e2 = _valid_song().measures[0].events
    song = _with_events(_valid_song(), 0, (e0, e1, dataclasses.replace(e2, dur16=5)))
    _assert_problem(validate(song), "dur16 5, which is not allowed")


# Invariant 6: no event may extend past the bar end.


def test_inv6_event_past_bar_end() -> None:
    song = _valid_song()
    last = dataclasses.replace(song.measures[1].events[1], pos16=12, dur16=8)
    measure1 = dataclasses.replace(song.measures[1], events=(song.measures[1].events[0], last))
    song = dataclasses.replace(song, measures=(song.measures[0], measure1))
    _assert_problem(validate(song), "extends past the bar end (20 > 16 sixteenths)")


# Invariant 7: one note per string, midi = open string + fret, fret 0..24, palm_mute False.


def test_inv7_duplicate_string_in_event() -> None:
    song = _with_event0_notes(_valid_song(), (_note(6, 0, 40), _note(6, 0, 40)))
    _assert_problem(validate(song), "duplicate string 6")


def test_inv7_midi_mismatch() -> None:
    song = _with_event0_notes(_valid_song(), (_note(6, 0, 41),))
    _assert_problem(validate(song), "has midi 41, expected 40")


def test_inv7_fret_above_24() -> None:
    song = _with_event0_notes(_valid_song(), (_note(6, 25, 65),))
    _assert_problem(validate(song), "has fret 25, which is outside 0..24")


def test_inv7_fret_negative() -> None:
    song = _with_event0_notes(_valid_song(), (_note(6, -1, 39),))
    _assert_problem(validate(song), "has fret -1, which is outside 0..24")


def test_inv7_palm_mute_true() -> None:
    song = _with_event0_notes(_valid_song(), (_note(6, 0, 40, palm_mute=True),))
    _assert_problem(validate(song), "sets palm_mute, which must be False")
