"""Linux file-backed install identity (branch muse).

Hermetic: only tmp_path, no network, no real home directory.  Requires the
opt-in ``KOMYST_LINUX_IDENTITY_BACKEND=file``; without it Linux must still
fail closed exactly like the Windows-only code did.
"""
from __future__ import annotations

import base64
import os
import stat

import pytest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from komyst.auth.desktop_identity import InstallIdentity


@pytest.fixture
def linux_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("KOMYST_LINUX_IDENTITY_BACKEND", "file")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    return tmp_path


def test_linux_identity_round_trip(linux_backend, tmp_path):
    path = tmp_path / "device-identity.bin"
    ident = InstallIdentity(path=path)
    assert path.exists() is False
    first_id = ident.device_id()
    assert first_id.startswith("ys-")
    assert path.exists()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_bytes()[:5] == b"YSID2"

    # A fresh instance reloads the same key: stable device id and signatures.
    again = InstallIdentity(path=path)
    assert again.device_id() == first_id
    sig = ident.sign("hello-linux")
    raw_pub = base64.urlsafe_b64decode(ident.public_key() + "==")
    Ed25519PublicKey.from_public_bytes(raw_pub).verify(
        base64.urlsafe_b64decode(sig + "=="), b"hello-linux"
    )


def test_linux_identity_fails_closed_without_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv("KOMYST_LINUX_IDENTITY_BACKEND", raising=False)
    with pytest.raises(RuntimeError, match="dpapi_unavailable"):
        InstallIdentity(path=tmp_path / "device-identity.bin").ensure()


def test_linux_identity_uses_xdg_data_home(linux_backend):
    ident = InstallIdentity()
    assert str(ident.path).startswith(str(linux_backend / "xdg" / "Komyst"))
    ident.ensure()
    assert ident.path.exists()


def test_linux_identity_rejects_corrupt_envelope(linux_backend, tmp_path):
    path = tmp_path / "device-identity.bin"
    path.write_bytes(b"YSID2" + b"\x00\x00\x00\x05" + b"junk")
    with pytest.raises(RuntimeError):
        InstallIdentity(path=path).ensure()
