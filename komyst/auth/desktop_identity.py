"""Per-installation Ed25519 identity protected by Windows DPAPI.

The private key is generated once, kept under the user's local application data,
and never serialized in plaintext.  Non-Windows hosts fail closed instead of
silently weakening the protection contract.

Linux (branch ``muse`` only, opt-in): when the environment variable
``KOMYST_LINUX_IDENTITY_BACKEND=file`` is set, the key is stored under
``$XDG_DATA_HOME/Komyst`` (or ``~/.local/share/Komyst``) with filesystem
permissions ``0600`` and no OS-level encryption (envelope magic ``YSID2``).
That is deliberately weaker than DPAPI — the key is protected only by file
permissions — and is intended for development and testing on Linux, not as a
production security claim.  Without the opt-in, Linux still fails closed with
``dpapi_unavailable``.  The Windows/DPAPI path (``YSID1``) is unchanged.
"""
from __future__ import annotations

import base64
import hashlib
import os
import struct
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization


MAGIC = b"YSID1"
MAGIC_LINUX = b"YSID2"

# Opt-in only: enables the file-backed Linux identity backend described above.
LINUX_FILE_BACKEND_ENV = "KOMYST_LINUX_IDENTITY_BACKEND"
LINUX_FILE_BACKEND_VALUE = "file"


def _linux_file_backend_enabled() -> bool:
    return os.environ.get(LINUX_FILE_BACKEND_ENV, "").strip() == LINUX_FILE_BACKEND_VALUE


def _root() -> Path:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA", "").strip()
        if not base:
            raise RuntimeError("local_appdata_unavailable")
        path = Path(base) / "Komyst"
    else:
        base = os.environ.get("XDG_DATA_HOME", "").strip() or str(Path.home() / ".local" / "share")
        path = Path(base) / "Komyst"
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    return path


def _protect(data: bytes) -> bytes:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = ctypes.create_string_buffer(data)
        inp = Blob(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_char)))
        out = Blob()
        if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(inp), "Komyst install identity", None, None, None, 0, ctypes.byref(out)):
            raise RuntimeError("dpapi_protect_failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)
    if _linux_file_backend_enabled():
        # No OS-level encryption on Linux: the caller stores the key with the
        # YSID2 envelope and 0600 permissions. Opt-in only (see module docstring).
        return data
    raise RuntimeError("dpapi_unavailable")


def _unprotect(data: bytes) -> bytes:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = ctypes.create_string_buffer(data)
        inp = Blob(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_char)))
        out = Blob()
        if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(inp), None, None, None, None, 0, ctypes.byref(out)):
            raise RuntimeError("dpapi_unprotect_failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out.pbData)
    if _linux_file_backend_enabled():
        return data
    raise RuntimeError("dpapi_unavailable")


def _envelope_magic() -> bytes:
    """Magic for newly written identities: DPAPI on Windows, YSID2 on Linux opt-in."""
    if os.name == "nt":
        return MAGIC
    if _linux_file_backend_enabled():
        return MAGIC_LINUX
    raise RuntimeError("dpapi_unavailable")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


class InstallIdentity:
    def __init__(self, path: Path | None = None):
        self.path = path or (_root() / "device-identity.bin")
        self._private: Ed25519PrivateKey | None = None

    def _load(self) -> Ed25519PrivateKey | None:
        if not self.path.exists():
            return None
        envelope = self.path.read_bytes()
        if len(envelope) < len(MAGIC) + 4:
            raise RuntimeError("identity_envelope_corrupt")
        magic = envelope[: len(MAGIC)]
        if magic == MAGIC:
            protected = envelope[len(MAGIC) + 4:]
            size = struct.unpack("!I", envelope[len(MAGIC):len(MAGIC) + 4])[0]
            if size != len(protected) or not protected:
                raise RuntimeError("identity_envelope_corrupt")
            raw = _unprotect(protected)
        elif magic == MAGIC_LINUX:
            # A YSID2 envelope only opens with the Linux opt-in enabled, so an
            # unprotected key file is never read silently by accident.
            if not _linux_file_backend_enabled():
                raise RuntimeError("dpapi_unavailable")
            size = struct.unpack("!I", envelope[len(MAGIC_LINUX):len(MAGIC_LINUX) + 4])[0]
            raw = envelope[len(MAGIC_LINUX) + 4:]
            if size != len(raw) or not raw:
                raise RuntimeError("identity_envelope_corrupt")
        else:
            raise RuntimeError("identity_envelope_corrupt")
        key = serialization.load_der_private_key(raw, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise RuntimeError("identity_key_invalid")
        return key

    def ensure(self) -> Ed25519PrivateKey:
        if self._private is not None:
            return self._private
        key = self._load()
        if key is None:
            key = Ed25519PrivateKey.generate()
            raw = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
            protected = _protect(raw)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_bytes(_envelope_magic() + struct.pack("!I", len(protected)) + protected)
            if os.name != "nt":
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
            os.replace(tmp, self.path)
            if os.name != "nt":
                try:
                    os.chmod(self.path, 0o600)
                except OSError:
                    pass
        self._private = key
        return key

    def public_key(self) -> str:
        raw = self.ensure().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return _b64(raw)

    def device_id(self) -> str:
        raw = base64.urlsafe_b64decode(self.public_key() + "==")
        return "ys-" + hashlib.sha256(raw).hexdigest()[:32]

    def sign(self, message: str) -> str:
        return _b64(self.ensure().sign(str(message).encode("utf-8")))
