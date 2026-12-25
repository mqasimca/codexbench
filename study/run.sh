#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build --locked --release
out=${1:-local}
mkdir -p "$out"
for n in 1 5 10 25 50; do
    code=0
    target/release/codexbench mcp --servers "$n" --iterations 100 --json > "$out/$n.json" || code=$?
    [[ $code == 0 || $code == 2 ]]
done
code=0
target/release/codexbench mcp --servers 5 --iterations 5 --timeout-sec 1 --delay-ms 10000 --json > "$out/timeout.json" || code=$?
[[ $code == 2 ]]
