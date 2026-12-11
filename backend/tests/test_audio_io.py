"""Tests for tabstudio.audio_io: decoding, canonical FLAC output, atomic writes, song ids."""

import re
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from tabstudio import audio_io
from tabstudio.audio_io import (
    CANONICAL_SR,
    AudioError,
    DecodeError,
    TooLongError,
    UnsupportedFormatError,
    decode_to_canonical,
    file_song_id,
    read_audio,
    write_flac,
)


def _sine(sr: int, seconds: float, freq: float = 440.0, amp: float = 0.5) -> np.ndarray:
    t = np.arange(round(sr * seconds)) / sr
    return (amp * np.sin(2.0 * np.pi * freq * t)).astype(np.float64)


def _assert_no_leftovers(dst: Path) -> None:
    assert not dst.exists()
    assert not dst.with_name(dst.name + ".tmp").exists()


def test_mono_48k_wav_becomes_stereo_44k_flac_pcm24(tmp_path: Path) -> None:
    src = tmp_path / "mono48.wav"
    sf.write(str(src), _sine(48000, 1.5), 48000, subtype="PCM_16")
    dst = tmp_path / "library" / "abc" / "audio" / "mix.flac"

    info = decode_to_canonical(src, dst)

    out_info = sf.info(str(dst))
    assert out_info.format == "FLAC"
    assert out_info.subtype == "PCM_24"
    assert out_info.samplerate == CANONICAL_SR
    assert out_info.channels == 2
    source_duration = sf.info(str(src)).duration
    assert abs(out_info.duration - source_duration) < 1e-3
    assert abs(info.duration_sec - source_duration) < 1e-3
    assert info.source_sample_rate == 48000
    assert info.source_channels == 1
    assert info.channels == 2
    assert info.sample_rate == CANONICAL_SR

    samples, sr = sf.read(str(dst), dtype="float64", always_2d=True)
    assert sr == CANONICAL_SR
    assert np.array_equal(samples[:, 0], samples[:, 1])
    assert not dst.with_name(dst.name + ".tmp").exists()


def test_mp3_with_unicode_paths_decodes(tmp_path: Path) -> None:
    src_dir = tmp_path / "Ștefan ăîâ"
    src_dir.mkdir()
    src = src_dir / "piesă 1.mp3"
    sf.write(str(src), np.stack([_sine(44100, 1.0)] * 2, axis=1), 44100, format="MP3")
    dst = tmp_path / "ieșire cu spații" / "mix.flac"

    info = decode_to_canonical(src, dst)

    out_info = sf.info(str(dst))
    assert out_info.subtype == "PCM_24"
    assert out_info.samplerate == CANONICAL_SR
    assert out_info.channels == 2
    assert abs(info.duration_sec - 1.0) < 0.1


def test_file_longer_than_limit_raises_and_leaves_nothing(tmp_path: Path) -> None:
    src = tmp_path / "long.wav"
    sf.write(str(src), _sine(44100, 3.0), 44100, subtype="PCM_16")
    dst = tmp_path / "out" / "mix.flac"

    with pytest.raises(TooLongError):
        decode_to_canonical(src, dst, max_duration_sec=2)

    _assert_no_leftovers(dst)


def test_random_bytes_with_audio_extension_raise_decode_error(tmp_path: Path) -> None:
    src = tmp_path / "x.wav"
    src.write_bytes(np.random.default_rng(0).bytes(4096))
    dst = tmp_path / "out" / "mix.flac"

    with pytest.raises(DecodeError):
        decode_to_canonical(src, dst)

    _assert_no_leftovers(dst)


def test_garbage_mp3_raises_decode_error(tmp_path: Path) -> None:
    valid = tmp_path / "valid.mp3"
    sf.write(str(valid), _sine(44100, 1.0), 44100, format="MP3")
    garbage = tmp_path / "truncated.mp3"
    garbage.write_bytes(valid.read_bytes()[:64] + np.random.default_rng(1).bytes(256))
    dst = tmp_path / "out" / "mix.flac"

    with pytest.raises(DecodeError):
        decode_to_canonical(garbage, dst)

    _assert_no_leftovers(dst)


def test_unknown_container_raises_unsupported_format(tmp_path: Path) -> None:
    src = tmp_path / "notes.txt"
    src.write_bytes(b"this is not audio at all")
    dst = tmp_path / "out" / "mix.flac"

    with pytest.raises(UnsupportedFormatError):
        decode_to_canonical(src, dst)

    _assert_no_leftovers(dst)


def test_file_song_id_depends_on_content_not_name(tmp_path: Path) -> None:
    first = tmp_path / "a" / "song.bin"
    first.parent.mkdir()
    first.write_bytes(b"same content" * 1000)
    copy = tmp_path / "b" / "renamed copy.bin"
    copy.parent.mkdir()
    copy.write_bytes(b"same content" * 1000)
    different = tmp_path / "c.bin"
    different.write_bytes(b"other content" * 1000)

    song_id = file_song_id(first)

    assert len(song_id) == 16
    assert re.fullmatch(r"[0-9a-f]{16}", song_id)
    assert file_song_id(first) == song_id
    assert file_song_id(copy) == song_id
    assert file_song_id(different) != song_id


def test_six_channel_wav_downmixes_to_stereo_by_channel_parity(tmp_path: Path) -> None:
    src = tmp_path / "surround.wav"
    frames = np.ones((4410, 6), dtype=np.float64)
    frames[:, 1::2] = -1.0
    sf.write(str(src), frames, CANONICAL_SR, subtype="FLOAT")
    dst = tmp_path / "out" / "mix.flac"

    info = decode_to_canonical(src, dst)

    assert info.source_channels == 6
    samples, sr = sf.read(str(dst), dtype="float32", always_2d=True)
    assert sr == CANONICAL_SR
    assert samples.shape == (4410, 2)
    assert np.allclose(samples[:, 0], 1.0, atol=1e-5, rtol=0)
    assert np.allclose(samples[:, 1], -1.0, atol=1e-5, rtol=0)


def test_six_channel_resampled_downmix_stays_within_bounds(tmp_path: Path) -> None:
    src = tmp_path / "surround_48k.wav"
    t = np.arange(24000) / 48000
    square = np.sign(np.sin(2.0 * np.pi * 220.0 * t))
    frames = np.repeat(square[:, np.newaxis], 6, axis=1)
    sf.write(str(src), frames, 48000, subtype="FLOAT")
    dst = tmp_path / "out" / "mix.flac"

    decode_to_canonical(src, dst)

    samples, sr = sf.read(str(dst), dtype="float32", always_2d=True)
    assert sr == CANONICAL_SR
    assert samples.shape[1] == 2
    assert np.all(np.isfinite(samples))
    assert float(np.max(np.abs(samples))) <= 1.0


def test_failed_write_leaves_no_tmp_and_no_dst(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "ok.wav"
    sf.write(str(src), _sine(44100, 0.5), 44100, subtype="PCM_16")
    dst = tmp_path / "out" / "mix.flac"

    def failing_write(file: str, data: np.ndarray, samplerate: int, **kwargs: object) -> None:
        Path(file).write_bytes(b"partial")
        raise OSError("simulated disk failure")

    monkeypatch.setattr(audio_io.sf, "write", failing_write)

    with pytest.raises(OSError, match="simulated disk failure"):
        decode_to_canonical(src, dst)

    _assert_no_leftovers(dst)


def test_read_audio_returns_float32_stereo(tmp_path: Path) -> None:
    src = tmp_path / "mono.wav"
    sf.write(str(src), _sine(22050, 0.5), 22050, subtype="PCM_16")

    data, sr = read_audio(src)

    assert data.dtype == np.float32
    assert data.shape == (11025, 2)
    assert sr == 22050
    assert np.array_equal(data[:, 0], data[:, 1])


def test_write_flac_then_read_audio_round_trip(tmp_path: Path) -> None:
    rng = np.random.default_rng(2)
    original = (rng.uniform(-0.9, 0.9, size=(5000, 2))).astype(np.float32)
    dst = tmp_path / "nested" / "dir" / "mix.flac"

    write_flac(dst, original, CANONICAL_SR)
    restored, sr = read_audio(dst)

    assert sr == CANONICAL_SR
    assert restored.dtype == np.float32
    assert restored.shape == (5000, 2)
    assert float(np.max(np.abs(restored - original))) < 1e-6
    assert sf.info(str(dst)).subtype == "PCM_24"


def test_write_flac_accepts_mono_and_mono_column(tmp_path: Path) -> None:
    mono = (np.ones(100) * 0.25).astype(np.float32)
    write_flac(tmp_path / "flat.flac", mono, CANONICAL_SR)
    write_flac(tmp_path / "column.flac", mono[:, np.newaxis], CANONICAL_SR)

    assert sf.info(str(tmp_path / "flat.flac")).channels == 1
    assert sf.info(str(tmp_path / "column.flac")).channels == 1


def test_write_flac_rejects_bad_shape(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_flac(tmp_path / "bad.flac", np.zeros((10, 3), dtype=np.float32), CANONICAL_SR)


def test_missing_source_raises_file_not_found(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.wav"
    dst = tmp_path / "out" / "mix.flac"

    with pytest.raises(FileNotFoundError):
        decode_to_canonical(missing, dst)
    with pytest.raises(FileNotFoundError):
        read_audio(missing)

    _assert_no_leftovers(dst)


def test_audio_errors_share_a_base_class() -> None:
    assert issubclass(UnsupportedFormatError, AudioError)
    assert issubclass(TooLongError, AudioError)
    assert issubclass(DecodeError, AudioError)
