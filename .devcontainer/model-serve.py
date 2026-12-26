#!/usr/bin/env python3
"""Start vLLM only from a verified, host-mounted local checkpoint."""

from pathlib import Path
import os
import sys

MARKER = Path(
    "/models/hub/models--ByteDance-Seed--UI-TARS-1.5-7B/.operator-sha256-verified"
)

if not MARKER.exists():
    print(f"Verified checkpoint marker is missing: {MARKER}", file=sys.stderr)
    sys.exit(1)

command = [
    "vllm",
    "serve",
    "ByteDance-Seed/UI-TARS-1.5-7B",
    "--served-model-name",
    "ui-tars",
    "--host",
    "127.0.0.1",
    "--port",
    "8000",
    "--max-model-len",
    "8192",
    "--max-num-seqs",
    "1",
    "--max-num-batched-tokens",
    "4096",
    "--gpu-memory-utilization",
    "0.50",
    "--enforce-eager",
    "--limit-mm-per-prompt",
    '{"image": 1, "video": 0}',
]
os.execvp(command[0], command)
