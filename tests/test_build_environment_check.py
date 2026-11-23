"""The build-environment guard: a bundle only holds what the builder has installed."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import check_build_env as guard  # noqa: E402


def _manifest(tmp_path: Path, body: str, name: str = "req.txt") -> Path:
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return path


def test_requirements_follow_includes_and_drop_comments(tmp_path):
    _manifest(tmp_path, "beta-only==1.0  # pinned\n\n# comment\n", "child.txt")
    parent = _manifest(tmp_path, "-r child.txt\nalpha==2.0\nbare\n")
    assert guard.read_requirements(parent) == [("beta-only", "1.0"), ("alpha", "2.0"), ("bare", "")]


def test_platform_marker_decides_whether_a_requirement_applies(tmp_path):
    other = "linux" if sys.platform == "win32" else "win32"
    manifest = _manifest(tmp_path, f'here==1.0; sys_platform == "{sys.platform}"\n'
                                   f'elsewhere==2.0; sys_platform == "{other}"\n')
    assert guard.read_requirements(manifest) == [("here", "1.0")]


def test_spec_excludes_are_read_from_the_spec_itself():
    excluded = guard.spec_excludes(ROOT / "packaging" / "komyst.spec")
    # accelerate only accelerates torch/transformers; all three stay out together.
    assert {"torch", "transformers", "accelerate", "paddle"} <= excluded


def test_declared_but_missing_package_is_fatal(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "installed_versions", lambda: {})
    manifest = _manifest(tmp_path, "pywebview==6.2.1\n")
    fatal, ignorable = guard.audit(manifest, tmp_path / "absent.spec")
    assert any("pywebview" in message for message in fatal)
    assert ignorable == []


def test_missing_package_the_spec_excludes_is_only_a_note(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "installed_versions", lambda: {})
    monkeypatch.setattr(guard, "spec_excludes", lambda _path: {"torch"})
    manifest = _manifest(tmp_path, "torch==2.15.0\n")
    fatal, ignorable = guard.audit(manifest, tmp_path / "spec")
    assert fatal == []
    assert any("torch" in message for message in ignorable)


def test_version_that_does_not_match_the_pin_is_fatal(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "installed_versions", lambda: {"cryptography": "49.0.0"})
    manifest = _manifest(tmp_path, "cryptography==50.0.0\n")
    fatal, _ = guard.audit(manifest, tmp_path / "spec")
    assert any("50.0.0" in message and "49.0.0" in message for message in fatal)


def test_two_distributions_sharing_one_import_package_are_fatal(tmp_path, monkeypatch):
    """Both opencv wheels install into cv2/, so site-packages already holds a mix."""
    monkeypatch.setattr(
        guard, "installed_versions",
        lambda: {"opencv-python": "5.0.0.93", "opencv-contrib-python": "4.10.0.84"},
    )
    fatal, _ = guard.audit(_manifest(tmp_path, "\n"), tmp_path / "spec")
    assert any("cv2/" in message for message in fatal)


def test_one_opencv_distribution_alone_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setattr(guard, "installed_versions", lambda: {"opencv-python": "5.0.0.93"})
    fatal, _ = guard.audit(_manifest(tmp_path, "\n"), tmp_path / "spec")
    assert fatal == []


@pytest.mark.parametrize("argv_exit", [0, 1])
def test_main_reports_the_outcome_through_its_exit_code(tmp_path, monkeypatch, argv_exit):
    monkeypatch.setattr(
        guard, "installed_versions",
        lambda: {} if argv_exit else {"alpha": "1.0"},
    )
    manifest = _manifest(tmp_path, "alpha==1.0\n")
    assert guard.main(["--requirements", str(manifest), "--spec", str(tmp_path / "spec")]) == argv_exit


def test_build_installer_imports_when_run_by_path():
    """"python tools/build_installer.py" put tools/ on sys.path, not the root."""
    import subprocess

    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "build_installer.py"), "--help"],
        capture_output=True, text=True, cwd=str(ROOT), timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "--bundle-root" in result.stdout
