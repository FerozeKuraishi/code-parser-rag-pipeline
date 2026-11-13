#!/usr/bin/env bash
# Explicit optional dependency and model download, never called by retrieval.
set -euo pipefail
cd "$(dirname "$0")/.."
export UV_CACHE_DIR="$PWD/.build/uv-cache"
export UV_PYTHON_INSTALL_DIR="$PWD/.build/python"
export UV_PYTHON_BIN_DIR="$PWD/.build/tools"
export UV_PROJECT_ENVIRONMENT="${XDG_DATA_HOME:-$HOME/.local/share}/kb-local/venv"
.build/tools/uv sync --locked --extra rerank
.build/tools/uv run --locked --extra rerank python scripts/bootstrap-reranker.py
touch .build/reranker-ready
