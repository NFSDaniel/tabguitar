"""Tests for the stage cache: keys, done markers, invalidation and atomic writes."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from tabstudio.stages import StageStore, stage_key

KEY = "a" * 64
OTHER_KEY = "b" * 64


def _make_output(store: StageStore, name: str) -> Path:
    """Create a real output file inside the song folder and return its path."""
    path = store.song_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"audio")
    return path


def _marker(store: StageStore, stage: str) -> Path:
    return store.song_dir / "stages" / f"{stage}.done.json"


# --- stage_key ---------------------------------------------------------------


def test_same_inputs_give_same_key() -> None:
    first = stage_key("separate", 1, {"model": "x", "shifts": 2}, ["up1"])
    second = stage_key("separate", 1, {"model": "x", "shifts": 2}, ["up1"])
    assert first == second


def test_key_is_64_lowercase_hex_chars() -> None:
    key = stage_key("separate", 1, {}, [])
    assert len(key) == 64
    assert all(char in "0123456789abcdef" for char in key)


def test_key_ignores_params_insertion_order() -> None:
    forward = stage_key("beats", 2, {"a": 1, "b": [1, 2], "c": "x"}, ["u"])
    backward = stage_key("beats", 2, {"c": "x", "b": [1, 2], "a": 1}, ["u"])
    assert forward == backward


@pytest.mark.parametrize(
    "changed",
    [
        ("stage", ("other", 1, {"a": 1}, ["u"])),
        ("version", ("beats", 2, {"a": 1}, ["u"])),
        ("param value", ("beats", 1, {"a": 2}, ["u"])),
        ("param added", ("beats", 1, {"a": 1, "b": 0}, ["u"])),
        ("upstream value", ("beats", 1, {"a": 1}, ["v"])),
        ("upstream added", ("beats", 1, {"a": 1}, ["u", "v"])),
        ("upstream order", ("beats", 1, {"a": 1}, ["v", "u"])),
    ],
)
def test_key_changes_when_any_input_changes(changed: tuple[str, tuple]) -> None:
    base = stage_key("beats", 1, {"a": 1}, ["u"])
    _, args = changed
    assert stage_key(*args) != base


def test_upstream_order_is_part_of_key() -> None:
    assert stage_key("s", 1, {}, ["a", "b"]) != stage_key("s", 1, {}, ["b", "a"])


# --- is_done and markers -----------------------------------------------------


def test_is_done_false_without_marker(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    assert store.is_done("separate", KEY) is False


def test_is_done_true_after_mark_done(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    _make_output(store, "stems/vocals.flac")
    store.mark_done("separate", KEY, ["stems/vocals.flac"])
    assert store.is_done("separate", KEY) is True


def test_is_done_false_for_different_key(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    _make_output(store, "out.flac")
    store.mark_done("separate", KEY, ["out.flac"])
    assert store.is_done("separate", OTHER_KEY) is False


def test_marker_has_exact_keys_and_matching_key(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    _make_output(store, "out.flac")
    store.mark_done("separate", KEY, ["out.flac"])
    marker = json.loads(_marker(store, "separate").read_text(encoding="utf-8"))
    assert set(marker) == {"key", "outputs", "created_at"}
    assert marker["key"] == KEY
    assert marker["outputs"] == ["out.flac"]
    assert isinstance(marker["created_at"], str)


def test_mark_done_stores_absolute_output_as_relative_posix(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    output = _make_output(store, "stems/drums.flac")
    store.mark_done("separate", KEY, [output])
    marker = json.loads(_marker(store, "separate").read_text(encoding="utf-8"))
    assert marker["outputs"] == ["stems/drums.flac"]
    assert store.is_done("separate", KEY) is True


def test_deleting_output_makes_is_done_false(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    output = _make_output(store, "out.flac")
    store.mark_done("separate", KEY, ["out.flac"])
    output.unlink()
    assert store.is_done("separate", KEY) is False


def test_leftover_tmp_does_not_satisfy_missing_output(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    output = _make_output(store, "x.flac")
    store.mark_done("separate", KEY, ["x.flac"])
    output.unlink()
    (store.song_dir / "x.flac.tmp").write_bytes(b"partial")
    assert store.is_done("separate", KEY) is False


def test_leftover_tmp_does_not_break_is_done(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    _make_output(store, "x.flac")
    store.mark_done("separate", KEY, ["x.flac"])
    (store.song_dir / "x.flac.tmp").write_bytes(b"partial")
    (store.song_dir / "stages" / "separate.done.json.tmp").write_bytes(b"{")
    assert store.is_done("separate", KEY) is True


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '"text"',
        f'{{"key": "{KEY}"}}',
        f'{{"key": "{KEY}", "outputs": "x.flac"}}',
        f'{{"key": "{KEY}", "outputs": [3]}}',
    ],
)
def test_corrupt_marker_is_not_done(tmp_path: Path, content: str) -> None:
    store = StageStore(tmp_path)
    _make_output(store, "x.flac")
    marker = _marker(store, "separate")
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(content, encoding="utf-8")
    assert store.is_done("separate", KEY) is False


def test_exception_mid_stage_leaves_no_marker(tmp_path: Path) -> None:
    store = StageStore(tmp_path)

    def failing_stage() -> None:
        store.atomic_write_bytes("stems/vocals.flac", b"first output")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        failing_stage()

    assert store.is_done("separate", KEY) is False
    assert not _marker(store, "separate").exists()


def test_failed_atomic_write_leaves_no_tmp_and_no_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = StageStore(tmp_path)

    def broken_replace(src: str, dst: str) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", broken_replace)
    target = tmp_path / "out" / "x.flac"
    with pytest.raises(OSError, match="replace failed"):
        store.atomic_write_bytes(target, b"data")

    assert not target.exists()
    assert not target.with_name("x.flac.tmp").exists()


def test_invalidate_removes_marker(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    _make_output(store, "out.flac")
    store.mark_done("separate", KEY, ["out.flac"])
    store.invalidate("separate")
    assert not _marker(store, "separate").exists()
    assert store.is_done("separate", KEY) is False


def test_invalidate_unknown_stage_does_not_raise(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    store.invalidate("never_run")
    assert store.is_done("never_run", KEY) is False


def test_mark_done_raises_on_missing_output_and_writes_no_marker(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    with pytest.raises(ValueError):
        store.mark_done("separate", KEY, ["missing.flac"])
    assert not _marker(store, "separate").exists()


def test_mark_done_raises_on_output_outside_song_dir(tmp_path: Path) -> None:
    song = tmp_path / "song"
    store = StageStore(song)
    outside = tmp_path / "elsewhere.flac"
    outside.write_bytes(b"audio")
    with pytest.raises(ValueError):
        store.mark_done("separate", KEY, [outside])
    with pytest.raises(ValueError):
        store.mark_done("separate", KEY, ["../elsewhere.flac"])
    assert not _marker(store, "separate").exists()


# --- atomic_write_json and atomic_write_bytes --------------------------------


def test_atomic_write_json_round_trips_and_creates_parents(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    payload = {"b": [1, 2], "a": {"name": "Ţară"}}
    written = store.atomic_write_json("deep/nested/data.json", payload)
    assert written == tmp_path / "deep" / "nested" / "data.json"
    text = written.read_text(encoding="utf-8")
    assert json.loads(text) == payload
    assert text.endswith("\n")
    assert text.index('"a"') < text.index('"b"')
    assert not written.with_name("data.json.tmp").exists()


def test_atomic_write_json_overwrites_existing_file(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    store.atomic_write_json("data.json", {"v": 1})
    store.atomic_write_json("data.json", {"v": 2})
    assert json.loads((tmp_path / "data.json").read_text(encoding="utf-8")) == {"v": 2}
    assert not (tmp_path / "data.json.tmp").exists()


def test_atomic_write_bytes_overwrites_existing_file(tmp_path: Path) -> None:
    store = StageStore(tmp_path)
    store.atomic_write_bytes("blob.bin", b"old")
    returned = store.atomic_write_bytes(tmp_path / "blob.bin", b"new")
    assert returned == tmp_path / "blob.bin"
    assert (tmp_path / "blob.bin").read_bytes() == b"new"


def test_key_is_stable_for_non_ascii_params() -> None:
    """Non-ASCII values hash deterministically and differ from other values."""
    key = stage_key("separate", 1, {"model": "chitară-ș"}, [])
    assert key == stage_key("separate", 1, {"model": "chitară-ș"}, [])
    assert key != stage_key("separate", 1, {"model": "chitara-s"}, [])
