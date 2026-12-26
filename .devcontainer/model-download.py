#!/usr/bin/env python3
"""Resume and verify UI-TARS in the host-mounted Hugging Face cache."""

from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys

MODEL_ID = "ByteDance-Seed/UI-TARS-1.5-7B"
CACHE_ROOT = Path("/models/hub/models--ByteDance-Seed--UI-TARS-1.5-7B")
MARKER = CACHE_ROOT / ".operator-sha256-verified"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(8 * 1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def weight_links() -> tuple[Path, ...]:
    return tuple(sorted(CACHE_ROOT.glob("snapshots/*/model-*.safetensors")))


def remove_corrupt_shards() -> int:
    removed = 0
    for link in weight_links():
        target = link.resolve(strict=False)
        expected = target.name
        if len(expected) != 64 or not target.exists() or digest(target) != expected:
            print(f"Removing corrupt cached shard: {link.name}", flush=True)
            if target.exists():
                target.unlink()
            if link.exists() or link.is_symlink():
                link.unlink()
            lock = CACHE_ROOT.parent / ".locks" / CACHE_ROOT.name / f"{expected}.lock"
            if lock.exists():
                lock.unlink()
            removed += 1
    return removed


def verify_checkpoint() -> None:
    links = weight_links()
    if len(links) != 7:
        raise RuntimeError(f"expected 7 model shards, found {len(links)}")
    for index, link in enumerate(links, start=1):
        target = link.resolve(strict=True)
        if digest(target) != target.name:
            raise RuntimeError(f"checkpoint integrity failed for {link.name}")
        print(f"Verified shard {index}/7: {link.name}", flush=True)


def main() -> int:
    if MARKER.exists():
        print(f"Checkpoint already verified in host cache: {CACHE_ROOT}", flush=True)
        return 0

    removed = remove_corrupt_shards()
    print(
        f"Resuming {MODEL_ID} into host cache {CACHE_ROOT} "
        f"({removed} corrupt shards removed)",
        flush=True,
    )
    subprocess.run(["hf", "download", MODEL_ID], check=True)
    verify_checkpoint()
    MARKER.write_text("verified\n", encoding="utf-8")
    print(f"Checkpoint verified: {MARKER}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        print(f"Checkpoint acquisition failed: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(1)
