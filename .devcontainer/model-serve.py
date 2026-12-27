#!/usr/bin/env python3
"""Start vLLM only from a verified, host-mounted local checkpoint."""

from pathlib import Path
import os
import sys

MODEL_ID = os.environ.get("MODEL_ID", "ByteDance-Seed/UI-TARS-1.5-7B")
SERVED_MODEL = os.environ.get("SERVED_MODEL", "ui-tars")
PORT = os.environ.get("PORT", "8000")
CACHE_ROOT = Path("/models/hub") / f"models--{MODEL_ID.replace('/', '--')}"
MARKER = CACHE_ROOT / ".operator-sha256-verified"

if not MARKER.exists():
    print(f"Verified checkpoint marker is missing: {MARKER}", file=sys.stderr)
    sys.exit(1)

command = [
    "vllm",
    "serve",
    MODEL_ID,
    "--served-model-name",
    SERVED_MODEL,
    "--host",
    "127.0.0.1",
    "--port",
    PORT,
    "--max-model-len",
    "8192",
    "--max-num-seqs",
    "1",
    "--max-num-batched-tokens",
    "4096",
    "--gpu-memory-utilization",
    os.environ.get("GPU_MEMORY_UTILIZATION", "0.50"),
    "--limit-mm-per-prompt",
    '{"image": 1, "video": 0}',
]
if os.environ.get("ENFORCE_EAGER") == "1":
    command.append("--enforce-eager")
os.execvp(command[0], command)
