#!/usr/bin/env python3
"""Select the one active model configuration for the canonical services."""

from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent
CONFIGS = ROOT / "model-configs"
ACTIVE = ROOT / "model.env"

if len(sys.argv) != 2:
    raise SystemExit("usage: switch-model-config.py <config-id>")
config_id = sys.argv[1]
source = CONFIGS / f"{config_id}.env"
if source.parent != CONFIGS or not source.is_file():
    raise SystemExit(f"unknown model configuration: {config_id}")
shutil.copyfile(source, ACTIVE)
print(f"Selected model configuration: {config_id}")
print("Recreate the canonical model devcontainer to apply it.")
