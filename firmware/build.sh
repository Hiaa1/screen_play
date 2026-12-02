#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "$(uname -s)" != "Linux" || "$(uname -m)" != "x86_64" ]]; then
  echo "[build] 请在 Linux x86_64（例如 Ubuntu 24.04）环境下运行本脚本原生编译。" >&2
  exit 1
fi

cd "$SCRIPT_DIR"
chmod +x ./tc32_linux/bin/* || true
make clean
make

ls -lh "$SCRIPT_DIR/ATC_Paper.bin"
