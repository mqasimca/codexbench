#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
cargo fmt --check
cargo clippy --all-targets --locked -- -D warnings
cargo test --locked -- --include-ignored
bash -n study/run.sh
python3 study/verify.py
python3 study/audit.py
python3 study/verify_sweep.py
python3 study/test_optimization.py
python3 study/verify_optimization.py
python3 study/verify_targets.py
python3 study/verify_pipeline.py
