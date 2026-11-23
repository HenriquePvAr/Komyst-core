"""The OCR cache key must survive a runtime that has no .py files on disk.

A frozen bundle keeps its modules inside the archive. Hashing the OCR source to
fingerprint the cache therefore raised FileNotFoundError on every packaged run,
right after the download stage: the chapter downloaded and nothing else happened.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from komyst.pipeline import pipeline_cache  # noqa: E402
from komyst.runtime.version import BUILD_VERSION  # noqa: E402


def test_checkout_fingerprints_the_ocr_source_file():
    value = pipeline_cache._ocr_engine_fingerprint()
    assert re.fullmatch(r"[0-9a-f]{64}", value), value


def test_missing_source_falls_back_to_the_build_identity(monkeypatch):
    def explode(_path, **_kwargs):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(pipeline_cache, "file_sha256", explode)
    assert pipeline_cache._ocr_engine_fingerprint() == f"build:{BUILD_VERSION}"


def test_cache_key_is_computable_without_the_source(monkeypatch):
    """The packaged crash was here: ocr_cache_key could not be built at all."""
    def explode(_path, **_kwargs):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(pipeline_cache, "file_sha256", explode)
    key = pipeline_cache.ocr_cache_key("a" * 64, "ru")
    assert isinstance(key, str) and key


def test_fingerprint_still_separates_two_builds(monkeypatch):
    def explode(_path, **_kwargs):
        raise FileNotFoundError(2, "No such file or directory")

    monkeypatch.setattr(pipeline_cache, "file_sha256", explode)
    first = pipeline_cache.ocr_cache_key("a" * 64, "ru")
    monkeypatch.setattr(pipeline_cache, "_ocr_engine_fingerprint", lambda: "build:9.9.9")
    assert pipeline_cache.ocr_cache_key("a" * 64, "ru") != first


@pytest.mark.parametrize("error", [FileNotFoundError, PermissionError, IsADirectoryError])
def test_any_os_error_reading_the_source_is_survivable(monkeypatch, error):
    def explode(_path, **_kwargs):
        raise error(2, "unreadable")

    monkeypatch.setattr(pipeline_cache, "file_sha256", explode)
    assert pipeline_cache._ocr_engine_fingerprint().startswith("build:")
