#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.build/tools:$PATH"
export UV_CACHE_DIR="$PWD/.build/uv-cache"
export UV_PYTHON_INSTALL_DIR="$PWD/.build/python"
export UV_PYTHON_BIN_DIR="$PWD/.build/tools"
export UV_PROJECT_ENVIRONMENT="${XDG_DATA_HOME:-$HOME/.local/share}/kb-local/venv"
export TIKTOKEN_CACHE_DIR="$PWD/.build/token-cache"
# No bootstrap/network resolution during ordinary commands.
kb_extras=()
if [[ -f .build/reranker-ready ]]; then
  kb_extras=(--extra rerank)
fi
exec .build/tools/uv run --locked --offline "${kb_extras[@]}" "$@"
