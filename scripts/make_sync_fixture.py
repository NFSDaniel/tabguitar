"""Generate the synthetic sync fixture used by the spikes/sync experiment.

Writes into ``spikes/sync/public/fixture/``:

- ``guitar.flac`` and ``drums.flac``: stereo 44.1 kHz 24-bit FLAC stems,
- ``beats.json``: the ground-truth beat grid,
- ``song.alphatex``: the matching guitar tablature.

The output is deterministic and overwrites previous files. Run from the repo root:

    python -m uv run --project backend python scripts/make_sync_fixture.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend" / "tests"))

from support.synth import render

OUTPUT_DIR = REPO_ROOT / "spikes" / "sync" / "public" / "fixture"
SAMPLE_RATE = 44100
TARGET_DURATION_SEC = 180.0
START_BPM = 100.0
END_BPM = 130.0
BEATS_PER_BAR = 4
SIXTEENTHS_PER_BAR = 16
DISTORTION = 3.0
FORMAT_VERSION = 1
MAX_FRET = 12
MAX_RIFF_MIDI = 55

# Thickest string first, as (alphaTex string number, open-string MIDI pitch).
# alphaTex numbers strings 1 (high e) to 6 (low E).
STRINGS_THICKEST_FIRST: tuple[tuple[int, int], ...] = (
    (6, 40),
    (5, 45),
    (4, 50),
    (3, 55),
    (2, 59),
    (1, 64),
)

# Sixteenth-note count -> alphaTex duration value (whole, half, quarter, eighth, sixteenth).
ALPHATEX_DURATION: dict[int, int] = {16: 1, 8: 2, 4: 4, 2: 8, 1: 16}
GAP_DURATIONS: tuple[int, ...] = (16, 8, 4, 2, 1)

# Eighth-note riffs in E minor on the low strings, one MIDI pitch per eighth note.
RIFFS: tuple[tuple[int, ...], ...] = (
    (40, 40, 43, 40, 45, 40, 47, 45),
    (40, 40, 43, 40, 45, 47, 50, 47),
    (40, 43, 45, 47, 52, 50, 47, 45),
    (40, 40, 52, 40, 47, 45, 43, 40),
)

# Bar position inside a 4-bar phrase -> eighth index that receives a power-chord fifth.
CHORD_SLOTS: dict[int, int] = {1: 0, 2: 4}

NoteSpec = tuple[int, int, int, int]  # (bar, pos16, dur16, midi)


def _ramp_bpm(total_beats: int) -> np.ndarray:
    """Return the per-beat tempo of the linear ramp, matching ``synth._beat_grid``."""
    return np.linspace(START_BPM, END_BPM, total_beats)


def _ramp_duration(total_beats: int) -> float:
    """Return the total duration in seconds of the linear tempo ramp."""
    return float(np.sum(60.0 / _ramp_bpm(total_beats)))


def choose_n_bars() -> int:
    """Return the smallest bar count whose ramped duration reaches the target."""
    n_bars = 1
    while _ramp_duration(n_bars * BEATS_PER_BAR) < TARGET_DURATION_SEC:
        n_bars += 1
    return n_bars


def build_notes(n_bars: int) -> list[NoteSpec]:
    """Return the deterministic riff as (bar, pos16, dur16, midi) tuples."""
    notes: list[NoteSpec] = []
    for bar in range(n_bars):
        riff = RIFFS[(bar // 4) % len(RIFFS)]
        phrase_bar = bar % 4
        events: list[tuple[int, int, int]] = []
        for k, midi in enumerate(riff):
            if phrase_bar == 3 and k in (3, 7):
                continue
            if phrase_bar == 3 and k == 6:
                events.append((12, 4, midi))
            else:
                events.append((2 * k, 2, midi))
        chord_k = CHORD_SLOTS.get(phrase_bar)
        if chord_k is not None and riff[chord_k] + 7 <= MAX_RIFF_MIDI:
            events.append((2 * chord_k, 2, riff[chord_k] + 7))
        notes.extend((bar, pos, dur, midi) for pos, dur, midi in events)
    return notes


def _locate(midi: int, used_strings: set[int]) -> tuple[int, int]:
    """Return (string number, fret) for a pitch, using the thickest free string first."""
    for string_no, open_midi in STRINGS_THICKEST_FIRST:
        fret = midi - open_midi
        if string_no not in used_strings and 0 <= fret <= MAX_FRET:
            return string_no, fret
    raise ValueError(f"MIDI {midi} is not playable in standard tuning")


def _alphatex_event(midis: list[int], dur16: int) -> str:
    """Return one alphaTex beat for a single note or a chord."""
    used: set[int] = set()
    parts: list[str] = []
    for midi in sorted(midis):
        string_no, fret = _locate(midi, used)
        used.add(string_no)
        parts.append(f"{fret}.{string_no}")
    duration = ALPHATEX_DURATION[dur16]
    if len(parts) == 1:
        return f"{parts[0]}.{duration}"
    return f"({' '.join(parts)}).{duration}"


def _split_gap(start: int, length: int) -> list[int]:
    """Cover a silent span with the largest aligned rest durations (in sixteenths)."""
    parts: list[int] = []
    pos = start
    end = start + length
    while pos < end:
        remaining = end - pos
        for dur16 in GAP_DURATIONS:
            if dur16 <= remaining and pos % dur16 == 0:
                parts.append(dur16)
                pos += dur16
                break
    return parts


def _alphatex_bar(slot: dict[int, tuple[int, list[int]]]) -> str:
    """Return the alphaTex beats of one bar, filling every gap with rests."""
    tokens: list[str] = []
    cursor = 0
    for pos in sorted(slot):
        dur16, midis = slot[pos]
        if pos < cursor or pos + dur16 > SIXTEENTHS_PER_BAR:
            raise ValueError(f"note at sixteenth {pos} overlaps or leaves its bar")
        tokens.extend(f"r.{ALPHATEX_DURATION[g]}" for g in _split_gap(cursor, pos - cursor))
        tokens.append(_alphatex_event(midis, dur16))
        cursor = pos + dur16
    tokens.extend(
        f"r.{ALPHATEX_DURATION[g]}" for g in _split_gap(cursor, SIXTEENTHS_PER_BAR - cursor)
    )
    return " ".join(tokens)


def _render_alphatex(n_bars: int, notes: list[NoteSpec]) -> str:
    """Return the full alphaTex document for the given notes."""
    slots: list[dict[int, tuple[int, list[int]]]] = [{} for _ in range(n_bars)]
    for bar, pos, dur16, midi in notes:
        slot = slots[bar]
        if pos not in slot:
            slot[pos] = (dur16, [midi])
            continue
        existing_dur, midis = slot[pos]
        if existing_dur != dur16:
            raise ValueError(f"bar {bar}: notes at sixteenth {pos} have different durations")
        midis.append(midi)
    header = [
        '\\title "TabStudio sync fixture"',
        '\\artist "Synthetic"',
        f"\\tempo {int(START_BPM)}",
        "\\tuning e4 b3 g3 d3 a2 e2",
        ".",
    ]
    bars = [_alphatex_bar(slot) for slot in slots]
    return "\n".join(header) + "\n" + " |\n".join(bars) + "\n"


def _beats_payload(truth: dict[str, Any], total_beats: int) -> dict[str, Any]:
    """Return the beats.json document built from the ground-truth beat grid."""
    downbeats = {round(float(t), 6) for t in truth["downbeats"]}
    beats: list[dict[str, Any]] = []
    previous = -1.0
    for raw in truth["beats"]:
        t = round(float(raw), 6)
        if t <= previous:
            raise ValueError(f"beat times are not strictly increasing at {t}")
        previous = t
        beats.append({"t": t, "downbeat": t in downbeats, "extrapolated": False})
    return {
        "format_version": FORMAT_VERSION,
        "duration_sec": round(float(truth["duration_sec"]), 6),
        "time_signature": [4, 4],
        "tempo_bpm_median": float(np.median(_ramp_bpm(total_beats))),
        "beats": beats,
    }


def _write_flac(path: Path, mono: np.ndarray) -> None:
    """Write a mono signal as a stereo 24-bit FLAC file."""
    stereo = np.column_stack([mono, mono]).astype(np.float32)
    sf.write(str(path), stereo, SAMPLE_RATE, subtype="PCM_24", format="FLAC")


def _write_text(path: Path, text: str) -> None:
    """Write a UTF-8 text file with LF line endings."""
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main() -> int:
    """Render the fixture into OUTPUT_DIR and print a one-line summary."""
    n_bars = choose_n_bars()
    total_beats = n_bars * BEATS_PER_BAR
    notes = build_notes(n_bars)
    spec: dict[str, Any] = {
        "start_bpm": START_BPM,
        "end_bpm": END_BPM,
        "beats_per_bar": BEATS_PER_BAR,
        "pickup_beats": 0,
        "n_bars": n_bars,
        "notes": notes,
        "distortion": DISTORTION,
    }
    stems, truth = render(spec, SAMPLE_RATE)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    _write_flac(OUTPUT_DIR / "guitar.flac", stems["guitar"])
    _write_flac(OUTPUT_DIR / "drums.flac", stems["drums"])
    beats_json = json.dumps(_beats_payload(truth, total_beats), indent=2) + "\n"
    _write_text(OUTPUT_DIR / "beats.json", beats_json)
    _write_text(OUTPUT_DIR / "song.alphatex", _render_alphatex(n_bars, notes))

    print(
        f"Sync fixture: {truth['duration_sec']:.2f} s, {n_bars} bars, "
        f"{len(notes)} notes, written to {OUTPUT_DIR}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
