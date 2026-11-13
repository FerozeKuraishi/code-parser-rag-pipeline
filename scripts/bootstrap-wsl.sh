#!/usr/bin/env bash
# Explicit bootstrap only: downloads pinned tools and project dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."
kb_root="$PWD"
kb_tools="$kb_root/.build/tools"
mkdir -p "$kb_tools"

if [[ ! -x "$kb_tools/uv" ]]; then
  kb_uv_version=0.13.7
  kb_uv_asset=uv-x86_64-unknown-linux-gnu.tar.gz
  kb_uv_url="https://releases.astral.sh/github/uv/releases/download/$kb_uv_version"
  curl --fail --location --retry 2 "$kb_uv_url/$kb_uv_asset" -o "$kb_tools/$kb_uv_asset"
  curl --fail --location --retry 2 "$kb_uv_url/$kb_uv_asset.sha256" -o "$kb_tools/uv.sha256"
  (cd "$kb_tools"; sha256sum --check uv.sha256)
  tar -xzf "$kb_tools/$kb_uv_asset" -C "$kb_tools" --strip-components=1
fi

if [[ ! -x "$kb_tools/gitleaks" ]]; then
  kb_leaks_version=8.30.1
  kb_leaks_asset="gitleaks_${kb_leaks_version}_linux_x64.tar.gz"
  kb_leaks_url="https://github.com/gitleaks/gitleaks/releases/download/v$kb_leaks_version"
  curl --fail --location --retry 2 "$kb_leaks_url/$kb_leaks_asset" -o "$kb_tools/$kb_leaks_asset"
  curl --fail --location --retry 2 "$kb_leaks_url/gitleaks_${kb_leaks_version}_checksums.txt" -o "$kb_tools/gitleaks.sha256"
  (cd "$kb_tools"; grep " $kb_leaks_asset$" gitleaks.sha256 | sha256sum --check -)
  tar -xzf "$kb_tools/$kb_leaks_asset" -C "$kb_tools" gitleaks
fi

export UV_CACHE_DIR="$kb_root/.build/uv-cache"
export UV_PYTHON_INSTALL_DIR="$kb_root/.build/python"
export UV_PYTHON_BIN_DIR="$kb_root/.build/tools"
export UV_PROJECT_ENVIRONMENT="${XDG_DATA_HOME:-$HOME/.local/share}/kb-local/venv"
export TIKTOKEN_CACHE_DIR="$kb_root/.build/token-cache"
"$kb_tools/uv" python install 3.12
if [[ -f uv.lock ]]; then
  "$kb_tools/uv" sync --locked
else
  "$kb_tools/uv" sync
fi
"$kb_tools/uv" run kb version
"$kb_tools/gitleaks" version
"$kb_tools/uv" run python scripts/prewarm.py
