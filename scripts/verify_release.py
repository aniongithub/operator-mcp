"""Verify that an immutable release tag matches package metadata."""

from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

from packaging.version import InvalidVersion, Version


def verify(tag: str, pyproject: Path = Path("pyproject.toml")) -> str:
    match = re.fullmatch(r"v(.+)", tag)
    if match is None:
        raise ValueError("release tag must use the v<PEP440-version> form")
    raw_version = match.group(1)
    try:
        version = Version(raw_version)
    except InvalidVersion as error:
        raise ValueError("release tag does not contain a valid PEP 440 version") from error
    if str(version) != raw_version:
        raise ValueError("release tag version must use canonical PEP 440 spelling")
    metadata = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    package_version = metadata["project"]["version"]
    if package_version != raw_version:
        raise ValueError(
            f"release tag {tag!r} does not match package version {package_version!r}"
        )
    return raw_version


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_release.py v<PEP440-version>")
    try:
        verify(sys.argv[1])
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
