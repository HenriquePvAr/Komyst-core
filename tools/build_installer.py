"""Invoke Inno Setup with the canonical build version."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

# Running this file by path ("python tools/build_installer.py", the obvious way and
# the one the docs show) puts tools/ on sys.path instead of the repository root, so
# the import below failed before argparse ever ran. Only "python -m tools.build_installer"
# worked, which is not a difference a build command should depend on.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from komyst.runtime.version import BUILD_VERSION  # noqa: E402 - needs the path above


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iscc", default="ISCC.exe")
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--script", type=Path, default=Path("packaging/Komyst.iss"))
    args = parser.parse_args()
    command = [args.iscc, f"/DProductVersion={BUILD_VERSION}", f"/DBundleRoot={args.bundle_root}", f"/DOutputDir={args.output_dir}", str(args.script)]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
