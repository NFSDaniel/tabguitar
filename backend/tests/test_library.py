"""Tests for tabstudio.library. Every test uses a temporary data directory."""

import dataclasses
import math
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from tabstudio import library, paths, song_model
from tabstudio.song_model import Song


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the data directory at a temporary folder and return it."""
    base = tmp_path / "data"
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(base))
    return base


def _document(
    song_id: str,
    title: str = "Song",
    artist: str = "Artist",
    created_at: str = "2026-12-11T10:00:00Z",
) -> dict[str, Any]:
    """Return a minimal song.json v1 document."""
    return {
        "format_version": 1,
        "pipeline_version": "0.1.0",
        "song_id": song_id,
        "meta": {
            "title": title,
            "artist": artist,
            "duration_sec": 241.3,
            "source_filename": f"{title}.flac",
            "created_at": created_at,
        },
        "tuning": {"name": "standard", "midi": [64, 59, 55, 50, 45, 40]},
        "audio": {
            "sample_rate": 44100,
            "stems": {"guitar": "stems/guitar.flac"},
        },
        "time_signature": [4, 4],
        "beat_map": {"tempo_bpm_median": 118.6, "beats": []},
        "measures": [],
    }


def _song(song_id: str, title: str = "Song", artist: str = "Artist") -> Song:
    """Return a Song built from the minimal document."""
    return song_model.from_dict(_document(song_id, title, artist))


def _write_song_folder(song: Song) -> Path:
    """Create the song folder with a valid song.json and return the folder."""
    folder = paths.song_dir(song.song_id)
    folder.mkdir(parents=True, exist_ok=True)
    song_model.save_song(song, folder / "song.json")
    return folder


def _titles(rows: list[dict[str, Any]]) -> list[str]:
    """Return the titles of ``rows`` in order."""
    return [row["title"] for row in rows]


def test_crud_round_trip(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "First", "Band"))
    row = library.get("aaaa1111")
    assert row is not None
    assert row["title"] == "First"
    assert row["artist"] == "Band"
    assert row["tuning"] == "standard"
    assert row["source_filename"] == "First.flac"
    assert row["duration_sec"] == pytest.approx(241.3)

    assert library.update("aaaa1111", last_position_sec=12.5, last_speed=0.75) is True
    row = library.get("aaaa1111")
    assert row is not None
    assert row["last_position_sec"] == pytest.approx(12.5)
    assert row["last_speed"] == pytest.approx(0.75)

    assert library.delete("aaaa1111") is True
    assert library.get("aaaa1111") is None
    assert library.list_songs() == []


def test_register_again_keeps_playback_state(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "First"))
    library.update("aaaa1111", last_position_sec=30.0)
    library.register(_song("aaaa1111", "Renamed"))
    row = library.get("aaaa1111")
    assert row is not None
    assert row["title"] == "Renamed"
    assert row["last_position_sec"] == pytest.approx(30.0)


def test_list_is_newest_first(data_dir: Path) -> None:
    older = song_model.from_dict(_document("aaaa1111", "Older"))
    newer = song_model.from_dict(_document("bbbb2222", "Newer", created_at="2026-12-12T10:00:00Z"))
    library.register(older)
    library.register(newer)
    assert _titles(library.list_songs()) == ["Newer", "Older"]


def test_search_by_title_and_artist_ignores_case(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "Smoke On The Water", "Deep Purple"))
    library.register(_song("bbbb2222", "Blackbird", "The Beatles"))
    assert _titles(library.list_songs("smoke")) == ["Smoke On The Water"]
    assert _titles(library.list_songs("SMOKE")) == ["Smoke On The Water"]
    assert _titles(library.list_songs("beatles")) == ["Blackbird"]
    assert _titles(library.list_songs("  BEATLES  ")) == ["Blackbird"]
    assert library.list_songs("nothing like this") == []


def test_search_ignores_case_for_non_ascii(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "Über Alles", "Ärzte"))
    assert _titles(library.list_songs("ÜBER")) == ["Über Alles"]
    assert _titles(library.list_songs("ärzte")) == ["Über Alles"]


def test_search_treats_like_wildcards_literally(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "100% Pure", "A"))
    library.register(_song("bbbb2222", "Hello World", "B"))
    library.register(_song("cccc3333", "snake_case", "C"))
    assert _titles(library.list_songs("%")) == ["100% Pure"]
    assert _titles(library.list_songs("_")) == ["snake_case"]
    assert library.list_songs("o_w") == []
    assert library.list_songs("%o") == []


def test_empty_query_returns_everything(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "One"))
    library.register(_song("bbbb2222", "Two"))
    assert len(library.list_songs("")) == 2
    assert len(library.list_songs("   ")) == 2
    assert len(library.list_songs(None)) == 2


def test_rebuild_after_deleting_database(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "First"))
    _write_song_folder(_song("bbbb2222", "Second"))
    assert library.rebuild_index() == 2
    library.update("aaaa1111", last_position_sec=42.0)

    paths.db_path().unlink()
    assert library.rebuild_index() == 2
    assert sorted(_titles(library.list_songs())) == ["First", "Second"]

    row = library.get("aaaa1111")
    assert row is not None
    assert row["last_position_sec"] == pytest.approx(0)
    assert row["last_speed"] == pytest.approx(1)


def test_rebuild_keeps_playback_state_of_indexed_songs(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "First"))
    library.rebuild_index()
    library.update("aaaa1111", last_position_sec=42.0, last_speed=0.5)
    library.rebuild_index()
    row = library.get("aaaa1111")
    assert row is not None
    assert row["last_position_sec"] == pytest.approx(42.0)
    assert row["last_speed"] == pytest.approx(0.5)


def test_rebuild_skips_corrupt_and_invalid_songs(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "Good"))

    corrupt = paths.song_dir("bbbb2222")
    corrupt.mkdir(parents=True)
    (corrupt / "song.json").write_text("{not valid json", encoding="utf-8")

    incomplete = paths.song_dir("cccc3333")
    incomplete.mkdir(parents=True)
    (incomplete / "song.json").write_text('{"format_version": 1}', encoding="utf-8")

    (paths.library_dir() / "dddd4444").mkdir(parents=True)

    assert library.rebuild_index() == 1
    assert _titles(library.list_songs()) == ["Good"]


def test_rebuild_with_no_library_folder_clears_index(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "Stale"))
    assert library.rebuild_index() == 0
    assert library.list_songs() == []


def test_delete_when_folder_is_already_missing(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "Orphan"))
    assert not paths.song_dir("aaaa1111").exists()
    assert library.delete("aaaa1111") is True
    assert library.get("aaaa1111") is None


def test_delete_of_unknown_song_returns_false(data_dir: Path) -> None:
    assert library.delete("aaaa1111") is False


def test_delete_removes_folder(data_dir: Path) -> None:
    folder = _write_song_folder(_song("aaaa1111", "Gone"))
    (folder / "audio").mkdir()
    (folder / "audio" / "mix.flac").write_bytes(b"fake")
    library.register(_song("aaaa1111", "Gone"))

    assert library.delete("aaaa1111") is True
    assert not folder.exists()
    assert library.get("aaaa1111") is None


def test_update_rejects_unknown_fields(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "First"))
    with pytest.raises(ValueError):
        library.update("aaaa1111", duration_sec=5.0)
    with pytest.raises(ValueError):
        library.update("aaaa1111", title="Ok", song_id="zzzz")
    row = library.get("aaaa1111")
    assert row is not None
    assert row["title"] == "First"


def test_update_validates_values(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "First"))
    with pytest.raises(TypeError):
        library.update("aaaa1111", title=3)
    with pytest.raises(ValueError):
        library.update("aaaa1111", title="   ")
    with pytest.raises(ValueError):
        library.update("aaaa1111", last_speed=0)
    with pytest.raises(ValueError):
        library.update("aaaa1111", last_position_sec=-1.0)
    with pytest.raises(TypeError):
        library.update("aaaa1111", last_position_sec=None)


def test_update_of_unknown_song_returns_false(data_dir: Path) -> None:
    assert library.update("aaaa1111", last_speed=0.5) is False


def test_title_update_is_kept_by_rebuild(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "Old"))
    library.rebuild_index()
    assert library.update("aaaa1111", title="New Title") is True

    library.rebuild_index()
    row = library.get("aaaa1111")
    assert row is not None
    assert row["title"] == "New Title"


def test_defaults_for_playback_state(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "First"))
    row = library.get("aaaa1111")
    assert row is not None
    assert row["last_position_sec"] == pytest.approx(0)
    assert row["last_speed"] == pytest.approx(1)


@pytest.mark.parametrize("bad_id", ["../victim", "..", "a/b", "a\\b", "", "has space", "x.y"])
def test_path_traversal_ids_are_rejected(data_dir: Path, tmp_path: Path, bad_id: str) -> None:
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("keep", encoding="utf-8")

    with pytest.raises(ValueError):
        library.delete(bad_id)
    with pytest.raises(ValueError):
        library.get(bad_id)
    with pytest.raises(ValueError):
        library.update(bad_id, last_speed=0.5)
    assert (victim / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_delete_keeps_row_when_folder_removal_fails(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_song_folder(_song("aaaa1111", "Stuck"))
    library.register(_song("aaaa1111", "Stuck"))

    def refuse(path: Path) -> None:
        raise PermissionError(path)

    monkeypatch.setattr(library.shutil, "rmtree", refuse)
    with pytest.raises(PermissionError):
        library.delete("aaaa1111")
    assert library.get("aaaa1111") is not None
    assert paths.song_dir("aaaa1111").is_dir()
    assert not (paths.library_dir() / "aaaa1111.deleting").exists()


def test_delete_is_refused_when_the_folder_cannot_be_renamed(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _write_song_folder(_song("aaaa1111", "Locked"))
    library.register(_song("aaaa1111", "Locked"))

    def refuse(src: str, dst: str) -> None:
        """Fail like a directory with an open file inside."""
        raise PermissionError(f"{src} is in use")

    monkeypatch.setattr(library.os, "rename", refuse)
    with pytest.raises(OSError, match="cannot be renamed"):
        library.delete("aaaa1111")
    assert folder.is_dir()
    assert library.get("aaaa1111") is not None


def test_rebuild_purges_leftover_deleting_folders(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "Kept"))
    leftover = paths.library_dir() / "bbbb2222.deleting"
    leftover.mkdir(parents=True)
    (leftover / "song.json").write_text("{}", encoding="utf-8")

    assert library.rebuild_index() == 1
    assert not leftover.exists()
    assert _titles(library.list_songs()) == ["Kept"]


def test_register_rejects_bad_song_id(data_dir: Path) -> None:
    bad = dataclasses.replace(_song("aaaa1111", "Bad"), song_id="../x")
    with pytest.raises(ValueError):
        library.register(bad)
    assert library.list_songs() == []


def test_artist_update_is_persisted_and_survives_rebuild(data_dir: Path) -> None:
    folder = _write_song_folder(_song("aaaa1111", "Song", "Old Artist"))
    library.rebuild_index()
    assert library.update("aaaa1111", artist="New Artist") is True

    stored = song_model.load_song(folder / "song.json")
    assert stored.meta.artist == "New Artist"

    library.rebuild_index()
    row = library.get("aaaa1111")
    assert row is not None
    assert row["artist"] == "New Artist"


def test_rebuild_skips_song_failing_validation(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "Good"))
    broken = dataclasses.replace(_song("bbbb2222", "Broken"), time_signature=(0, 4))
    _write_song_folder(broken)

    assert library.rebuild_index() == 1
    assert _titles(library.list_songs()) == ["Good"]


def test_rebuild_skips_folder_name_that_differs_from_song_id(data_dir: Path) -> None:
    folder = paths.song_dir("bbbb2222")
    folder.mkdir(parents=True)
    song_model.save_song(_song("aaaa1111", "Misplaced"), folder / "song.json")

    assert library.rebuild_index() == 0
    assert library.list_songs() == []


def test_update_of_unindexed_song_leaves_song_json_untouched(data_dir: Path) -> None:
    folder = _write_song_folder(_song("aaaa1111", "Unindexed"))
    before = (folder / "song.json").read_bytes()

    assert library.update("aaaa1111", title="Changed") is False
    assert (folder / "song.json").read_bytes() == before


def test_numeric_fields_reject_bool_nonfinite_and_oversized(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "First"))
    with pytest.raises(TypeError):
        library.update("aaaa1111", last_speed=True)
    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError):
            library.update("aaaa1111", last_speed=bad)
    with pytest.raises(ValueError):
        library.update("aaaa1111", last_speed=10**400)
    with pytest.raises(ValueError):
        library.update("aaaa1111", last_position_sec=10**30)
    with pytest.raises(ValueError):
        library.update("aaaa1111", last_speed=10**30)


def test_song_json_update_goes_through_save_song(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_song_folder(_song("aaaa1111", "Spy"))
    library.rebuild_index()
    calls: list[Path] = []
    original = song_model.save_song

    def spy(song: Song, path: Path | str) -> None:
        calls.append(Path(path))
        original(song, path)

    monkeypatch.setattr(song_model, "save_song", spy)
    assert library.update("aaaa1111", title="Spied") is True
    assert calls == [paths.song_dir("aaaa1111") / "song.json"]


def test_failed_song_json_write_leaves_file_and_row_intact(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = _write_song_folder(_song("aaaa1111", "Keep"))
    library.rebuild_index()
    before = (folder / "song.json").read_bytes()

    def fail(src: str, dst: str) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(song_model.os, "replace", fail)
    with pytest.raises(OSError):
        library.update("aaaa1111", title="Lost")

    assert (folder / "song.json").read_bytes() == before
    assert not list(folder.glob("*.tmp"))
    row = library.get("aaaa1111")
    assert row is not None
    assert row["title"] == "Keep"


def test_search_with_lone_surrogate_does_not_crash(data_dir: Path) -> None:
    library.register(_song("aaaa1111", "Plain"))
    assert library.list_songs("\ud800") == []
    assert library.list_songs("Pla\udcff") == []
    with pytest.raises(ValueError):
        library.update("aaaa1111", title="Bad\ud800")


def test_concurrent_rebuild_and_update_do_not_fail(data_dir: Path) -> None:
    _write_song_folder(_song("aaaa1111", "Start"))
    library.rebuild_index()
    errors: list[BaseException] = []
    errors_lock = threading.Lock()

    def record(task: Callable[[], object]) -> None:
        try:
            for _ in range(5):
                task()
        except (sqlite3.Error, OSError, TypeError, ValueError) as exc:  # asserted below
            with errors_lock:
                errors.append(exc)

    def update_title(index: int) -> None:
        record(lambda: library.update("aaaa1111", title=f"Title {index}"))

    threads = [threading.Thread(target=record, args=(library.rebuild_index,)) for _ in range(4)]
    threads += [threading.Thread(target=update_title, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert library.get("aaaa1111") is not None


@pytest.mark.parametrize("field", ["title", "artist"])
def test_update_with_lone_surrogate_leaves_row_and_song_json_unchanged(
    data_dir: Path, field: str
) -> None:
    folder = _write_song_folder(_song("aaaa1111", "Stable", "Steady"))
    library.rebuild_index()
    before_json = (folder / "song.json").read_bytes()
    before_row = library.get("aaaa1111")

    with pytest.raises(ValueError):
        library.update("aaaa1111", **{field: "Bad\ud800"})

    assert (folder / "song.json").read_bytes() == before_json
    assert library.get("aaaa1111") == before_row
