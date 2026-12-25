#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export RUSTFLAGS="--remap-path-prefix=$HOME=/build --remap-path-prefix=$PWD=/src"
cargo build --locked --release
mkdir -p local/release
install -m755 target/release/codexbench local/release/codexbench
strip local/release/codexbench
if grep -aqF "$HOME" local/release/codexbench; then
    echo 'Unexpected home path in release binary' >&2
    exit 1
fi
local/release/codexbench --version
local/release/codexbench mcp --servers 2 --iterations 1
tar -C local/release --owner=0 --group=0 --numeric-owner -czf local/codexbench-linux-x86_64.tar.gz codexbench
(cd local && sha256sum codexbench-linux-x86_64.tar.gz > SHA256SUMS)
