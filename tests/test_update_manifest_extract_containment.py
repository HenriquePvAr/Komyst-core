"""Zip-slip containment in update_manifest.extract_package uses a real path test, not a string prefix."""

import test_support._test_bootstrap as _test_bootstrap  # noqa: F401

import zipfile

import pytest

from komyst.runtime import update_manifest


def _make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return path


def test_normal_entry_is_extracted(tmp_path):
    package = _make_zip(tmp_path / "pkg.zip", [("sub/ok.txt", "ok")])
    dest = tmp_path / "dest"

    update_manifest.extract_package(package, dest)

    assert (dest / "sub" / "ok.txt").read_text() == "ok"


def test_sibling_dir_sharing_root_name_prefix_is_rejected(tmp_path, monkeypatch):
    # The archive-name check already blocks "..", so bypass it to exercise the resolved-path
    # containment check (defence in depth) directly: "../dest-evil" starts with "dest" as text.
    package = _make_zip(tmp_path / "pkg.zip", [("evil.txt", "pwned")])
    monkeypatch.setattr(update_manifest, "_reject_unsafe_entry", lambda info: "../dest-evil/evil.txt")
    dest = tmp_path / "dest"

    with pytest.raises(update_manifest.UnsafeArchive):
        update_manifest.extract_package(package, dest)

    assert not (tmp_path / "dest-evil" / "evil.txt").exists()
