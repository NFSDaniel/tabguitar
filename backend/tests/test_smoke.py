"""Smoke test: the package imports and exposes a semantic version."""

import re

import tabstudio


def test_version_format() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", tabstudio.__version__)
