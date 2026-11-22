"""ensure_model fails closed: a catalogue entry without SHA-256 never reaches the network."""

import test_support._test_bootstrap as _test_bootstrap  # noqa: F401

import urllib.request

import pytest

from komyst.ocr import ocr_models


def _forbid_network(monkeypatch):
    def _fail(*args, **kwargs):
        raise AssertionError("urlretrieve must not be called for an unverified model")

    monkeypatch.setattr(urllib.request, "urlretrieve", _fail)


def test_empty_sha_refuses_download_before_network(tmp_path, monkeypatch):
    _forbid_network(monkeypatch)
    monkeypatch.setitem(ocr_models.REC_MODELS, "ja", {**ocr_models.REC_MODELS["ja"], "sha256": ""})
    monkeypatch.setattr(ocr_models, "model_path", lambda lang: tmp_path / f"{lang}.onnx")

    with pytest.raises(RuntimeError, match="japonês") as excinfo:
        ocr_models.ensure_model("ja")

    assert "SHA-256" in str(excinfo.value)
    assert not (tmp_path / "ja.onnx").exists()


def test_existing_local_model_is_returned_without_network(tmp_path, monkeypatch):
    _forbid_network(monkeypatch)
    existing = tmp_path / "ja.onnx"
    existing.write_bytes(b"local")
    monkeypatch.setattr(ocr_models, "model_path", lambda lang: existing)

    assert ocr_models.ensure_model("ja") == existing
