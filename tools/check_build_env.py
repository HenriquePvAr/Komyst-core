"""Refuse to build a bundle from an environment that does not match the manifest.

A frozen bundle contains what the *building* environment has installed, so a
dependency that is declared but absent is silently left out and the product only
fails on the user's machine. Three real failures of one Beta build came from this:

* ``pywebview`` was declared in ``requirements.txt`` and not installed, so the
  packaged app had no window library and exited without a message. Development
  never notices: there the UI opens in a browser and ``webview`` is never imported.
* ``opencv-python`` and ``opencv-contrib-python`` were both installed. They share
  one ``cv2/`` directory, so site-packages already held a mix of the two builds and
  the bundle inherited both sets of binaries. The packaged UI died with an access
  violation before Python could report anything.
* a package the manifest pins to one version was installed at another.

What a package *cannot* do is matter when the spec excludes it from the bundle, so
those are reported and do not fail the check. The exclusion list is read from the
spec itself rather than copied here, so the two cannot drift apart.

    python tools/check_build_env.py                  # the Beta manifest
    python tools/check_build_env.py --requirements requirements.txt
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "requirements" / "requirements-beta.txt"
DEFAULT_SPEC = ROOT / "packaging" / "komyst.spec"

# Distributions that install into one shared import package: having two of them
# means the directory on disk is already a mix, whichever one Python resolves.
SHARED_IMPORT_PACKAGE_GROUPS = {
    "cv2": ("opencv-python", "opencv-contrib-python", "opencv-python-headless"),
}


def normalize(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def read_requirements(path: Path, seen: set[Path] | None = None) -> list[tuple[str, str]]:
    """``(name, pinned_version)`` for every requirement, following ``-r`` includes."""
    seen = seen if seen is not None else set()
    resolved = path.resolve()
    if resolved in seen or not resolved.is_file():
        return []
    seen.add(resolved)
    found: list[tuple[str, str]] = []
    for raw in resolved.read_text(encoding="utf-8").splitlines():
        line = raw.split("#")[0].strip()
        if not line:
            continue
        if line.startswith("-r"):
            found.extend(read_requirements(resolved.parent / line[2:].strip(), seen))
            continue
        if line.startswith("-"):
            continue
        # A marker decides whether the requirement applies to this platform at all.
        expression, _, marker = line.partition(";")
        if marker.strip() and not marker_applies(marker.strip()):
            continue
        match = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*(?:==\s*([^\s]+))?", expression.strip())
        if match:
            found.append((normalize(match.group(1)), (match.group(2) or "").strip()))
    return found


def marker_applies(marker: str) -> bool:
    """Only the platform markers this manifest actually uses; anything else applies."""
    match = re.match(r"^sys_platform\s*(==|!=)\s*[\"']([^\"']+)[\"']$", marker)
    if not match:
        return True
    equal = match.group(1) == "=="
    return (sys.platform == match.group(2)) is equal


def spec_excludes(spec_path: Path) -> set[str]:
    """The spec's ``excludes`` list, read from the spec so it cannot drift from it."""
    if not spec_path.is_file():
        return set()
    try:
        tree = ast.parse(spec_path.read_text(encoding="utf-8"))
    except SyntaxError:
        return set()
    excluded: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.keyword) or node.arg != "excludes":
            continue
        for element in getattr(node.value, "elts", []):
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                excluded.add(normalize(element.value))
            elif isinstance(element, ast.IfExp):  # "x" if cond else "y"
                for branch in (element.body, element.orelse):
                    if isinstance(branch, ast.Constant) and isinstance(branch.value, str):
                        excluded.add(normalize(branch.value))
    return excluded


def installed_versions() -> dict[str, str]:
    import importlib.metadata as metadata

    found: dict[str, str] = {}
    for distribution in metadata.distributions():
        name = (distribution.metadata or {}).get("Name")
        if name:
            found[normalize(name)] = distribution.version
    return found


def audit(manifest: Path, spec: Path) -> tuple[list[str], list[str]]:
    """``(fatal, ignorable)`` findings, each already a human sentence."""
    installed = installed_versions()
    excluded = spec_excludes(spec)
    fatal: list[str] = []
    ignorable: list[str] = []

    for name, pinned in read_requirements(manifest):
        have = installed.get(name)
        if have is None:
            message = f"{name} is declared but not installed"
            # The import name is what the spec excludes; the distribution name is
            # what the manifest pins. For the packages this applies to they match.
            (ignorable if name in excluded else fatal).append(
                message + (" (excluded from the bundle by the spec)" if name in excluded else "")
            )
        elif pinned and have != pinned:
            (ignorable if name in excluded else fatal).append(
                f"{name} is pinned to {pinned} but {have} is installed"
            )

    for package, group in SHARED_IMPORT_PACKAGE_GROUPS.items():
        present = [name for name in group if normalize(name) in installed]
        if len(present) > 1:
            fatal.append(
                f"{' and '.join(present)} are installed together and share one "
                f"{package}/ directory, so its contents are already a mix of both"
            )
    return fatal, ignorable


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--requirements", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC)
    args = parser.parse_args(argv)

    fatal, ignorable = audit(args.requirements, args.spec)
    for message in ignorable:
        print(f"note: {message}")
    for message in fatal:
        print(f"ERROR: {message}")
    if fatal:
        print(
            f"\n{len(fatal)} problem(s): this environment would produce an incomplete "
            f"bundle. Build from an environment installed from {args.requirements}.",
        )
        return 1
    print(f"environment matches {args.requirements}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
