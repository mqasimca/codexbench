# Does compiler optimization reproduce the Codex MCP startup stall?

**Increasing Rust optimization from 0 to 3 made startup faster. Both local builds completed all 200 sessions each.** The official Codex 0.180.0 executable had 12 incomplete sessions out of 100 interleaved controls on the same host.

With markers disabled, median completion fell from 128.5 to 67.5 ms for Rust fixtures and from 142 to 78 ms for Python fixtures. In both cases the optimized local binary completed faster at the median than the official binary. The observed speedup alone did not reproduce the symptom.

## Results for 25 servers per session

| Build | Markers | Fixture | Incomplete sessions | Missing events | Median completion (ms) |
|---|---|---|---:|---:|---:|
| opt0 | off | python | 0/50 | 0 | 142.0 |
| opt0 | off | rust | 0/50 | 0 | 128.5 |
| opt0 | on | python | 0/50 | 0 | 139.5 |
| opt0 | on | rust | 0/50 | 0 | 130.0 |
| opt3 | off | python | 0/50 | 0 | 78.0 |
| opt3 | off | rust | 0/50 | 0 | 67.5 |
| opt3 | on | python | 0/50 | 0 | 79.0 |
| opt3 | on | rust | 0/50 | 0 | 68.5 |
| stock | off | python | 2/50 | 2 | 89.0 |
| stock | off | rust | 10/50 | 12 | 77.0 |

Medians include completed sessions only. Incomplete counts sessions with at least one missing terminal event. Each row covers 1,250 server starts.

All 14 missing events occurred on the official executable. The thread snapshot showed all 14 servers still in `starting`. Eleven fixtures had flushed a tools/list response, two had flushed the initialize response and one last recorded server/discover. No late terminal event arrived before the snapshot reply.

Both local builds completed all 100 matched pairs with marker writes enabled and all 100 pairs with writes disabled. All 5,000 traced servers recorded the full [internal marker sequence](INSTRUMENTATION.md). The local binaries therefore provide no stalled trace from which to identify a failing operation.

This study does not establish a root cause. The local variants retained the instrumentation code even with writes disabled. A useful next control would build the same unmodified source twice with the same compiler and release profile, varying only the GNU versus musl target.

## How the comparison works

Each of 50 blocks shuffled ten sessions using seed 70659. Each local build ran the Rust and Python fixtures with markers on and off. Two more sessions ran the same fixtures on the stock executable. This kept the builds interleaved across the experiment. Both local binaries came from the same instrumented 0.180.0 source tree and Cargo lockfile. Their only deliberate compiler setting difference was `CARGO_PROFILE_DEV_OPT_LEVEL`.

Each session started a fresh app server and an ephemeral thread with 25 optional stdio servers. The observer waited two seconds from process launch for all terminal events, then queried the thread runtime. The configured MCP timeout was five seconds. An incomplete session therefore indicates a gap at the two-second observation point. It cannot establish a permanent hang or a violation of the configured timeout.

The host ran Linux x86-64, Python 3.14.10 and Rust 1.100.1. The official executable was a stripped, statically linked musl build. The two local builds used the GNU target, dynamic linking, the dev profile, debug assertions and no incremental compilation. The stock control measures whether the earlier symptom still appears on this host. Other build differences prevent using stock versus local as a single-variable optimization comparison.

## Reproduce

Use the [instrumentation guide](INSTRUMENTATION.md) to prepare a disposable checkout at `rust-v0.180.0` with the startup markers. The experiment used commit `cc8ab2ea5654c15673ca3095fee461c88429a0c3` and the same local V8 source override and linker settings described there. From the codexbench root, build the runner and both Codex variants. If necessary, adjust the host library paths identically for both builds.

```sh
cargo build --release --locked
(
  set -e
  cd local/upstream/codex-rs
  export CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
  for opt in 0 3; do
    mkdir -p "../../opt$opt"
    CARGO_PROFILE_DEV_OPT_LEVEL="$opt" cargo +stable rustc --locked -j 20 \
      -p codex-cli --bin codex -- -C link-arg=/usr/lib/libssl.so.4 -C link-arg=/usr/lib/libcrypto.so.4
    cp target/debug/codex "../../opt$opt/codex"
  done
)
python3 study/optimization.py local/opt0 local/opt3 /path/to/stock/bin local/optimization.jsonl
python3 study/verify_optimization.py local/optimization.jsonl
```

Supply a directory containing the official Codex CLI 0.180.0 executable for the third argument. The runner selects each executable through a private symlink and refuses to overwrite previous measurements. The benchmark sends no model requests.

To check the [published JSONL](data/optimization.jsonl.gz) without building Codex, run `python3 study/verify_optimization.py`. It verifies the randomized sequence, server coverage, settings, outcomes and completion times. It also reports paired counts for each marker setting. Each pair uses the same fixture and block.
