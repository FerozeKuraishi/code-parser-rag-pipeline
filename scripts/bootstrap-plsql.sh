#!/usr/bin/env bash
# Generate vendored Python once; normal parsing never downloads or invokes Java.
set -euo pipefail
cd "$(dirname "$0")/.."
kb_runtime="${XDG_DATA_HOME:-$HOME/.local/share}/kb-local/tools"
kb_jre="$kb_runtime/jre-17.0.17"
mkdir -p "$kb_runtime" .build/tools
if [[ ! -x "$kb_jre/bin/java" ]]; then
  kb_archive="$kb_runtime/temurin-jre-17.0.17.tar.gz"
  curl --fail --location --retry 2 'https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.17%2B10/OpenJDK17U-jre_x64_linux_hotspot_17.0.17_10.tar.gz' -o "$kb_archive"
  echo "1c607fb19f153b23a7d62ff980eb55cff1a7d47ce565bbc44d14947c93bd33c9  $kb_archive" | sha256sum --check
  mkdir -p "$kb_jre"
  tar -xzf "$kb_archive" --strip-components=1 -C "$kb_jre"
fi
kb_jar="$PWD/.build/tools/antlr-4.13.2-complete.jar"
if [[ ! -f "$kb_jar" ]]; then
  curl --fail --location --retry 2 'https://repo1.maven.org/maven2/org/antlr/antlr4/4.13.2/antlr4-4.13.2-complete.jar' -o "$kb_jar"
fi
echo "eae2dfa119a64327444672aff63e9ec35a20180dc5b8090b7a6ab85125df4d76  $kb_jar" | sha256sum --check
bash scripts/kb-wsl.sh python scripts/generate-plsql.py --java "$kb_jre/bin/java" --jar "$kb_jar"
