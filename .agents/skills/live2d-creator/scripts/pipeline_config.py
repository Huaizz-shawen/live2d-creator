#!/usr/bin/env python3
"""Shared environment configuration for the Live2D Creator reusable pipeline.

Automatically resolves the workspace root relative to this file and optionally loads
key=value pairs from `<WORKSPACE_ROOT>/.env` (gitignored) when environment variables
are not already set.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

_DEFAULT_ROOT = Path(__file__).resolve().parents[4]


def _load_dotenv(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


_load_dotenv(Path(os.environ.get("LIVE2D_WORKSPACE_ROOT", str(_DEFAULT_ROOT))).resolve() / ".env")

WORKSPACE_ROOT = Path(os.environ.get("LIVE2D_WORKSPACE_ROOT", str(_DEFAULT_ROOT))).resolve()
PSD2LIVE_DIR = Path(os.environ.get("LIVE2D_PSD2LIVE_DIR", str(WORKSPACE_ROOT / "psd2live"))).resolve()
JAVA_HOME = (
    os.environ.get("LIVE2D_JAVA_HOME")
    or os.environ.get("JAVA_HOME")
    or "/opt/homebrew/opt/openjdk@21"
)
FFMPEG_BIN = (
    os.environ.get("LIVE2D_FFMPEG")
    or shutil.which("ffmpeg")
    or ("/opt/homebrew/bin/ffmpeg" if Path("/opt/homebrew/bin/ffmpeg").exists() else "ffmpeg")
)
PYTHON_BIN = os.environ.get("LIVE2D_PYTHON") or sys.executable

# Remote GPU workstation for See-through (SIGGRAPH 2026) layer decomposition
GPU_SSH_HOST = os.environ.get("LIVE2D_GPU_HOST", "your-gpu-host")
GPU_REMOTE_ROOT = os.environ.get("LIVE2D_GPU_REMOTE_DIR", "~/Workspace/live2d-creator")
GPU_CONDA_ENV = os.environ.get("LIVE2D_GPU_CONDA_ENV", "see_through")

# Local headless psd2live MCP defaults (requires >= 32-char alphanumeric/underscore token)
MCP_PORT = int(os.environ.get("LIVE2D_MCP_PORT", "23871"))
MCP_URL = os.environ.get("PSD2LIVE_MCP_URL", f"http://127.0.0.1:{MCP_PORT}/mcp")
MCP_TOKEN = os.environ.get("PSD2LIVE_MCP_TOKEN", "live2d_local_dev_bearer_token_change_me_0001")
