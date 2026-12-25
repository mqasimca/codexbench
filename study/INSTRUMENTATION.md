# Trace the Codex MCP startup path locally

The Rust benchmark runs either the built-in Rust server or a separate [Python server](../src/fixture.py). Python uses isolated mode and its standard library. Both deliberately return method-not-found for server/discover, then answer initialize and tools/list through the legacy handshake. They share their wire behavior, filesystem, host and observer. Python startup changes scheduling, so a difference between them cannot identify a language-specific defect.

## Build the diagnostic client

Use Linux, Python 3.11+, stable Rust, Git and the build dependencies for [Codex 0.180.0](https://github.com/openai/codex/tree/rust-v0.180.0). From the codexbench repository root, use a fresh disposable checkout. The helper edits three Rust files only in the checkout supplied to it. It checks the tag and working tree before editing.

```sh
cargo build --release --locked
git clone --depth 1 --branch rust-v0.180.0 https://github.com/openai/codex.git local/upstream
python3 study/instrument.py local/upstream
(
  cd local/upstream/codex-rs
  CARGO_NET_GIT_FETCH_WITH_CLI=true CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0 \
    cargo +stable build -j 18 -p codex-cli --bin codex
)
```

The experiment used commit `cc8ab2ea5654c15673ca3095fee461c88429a0c3`. To avoid fetching the entire V8 source history, the study build used a local Git archive of the pinned rusty_v8 revision `90a65f887a0c0f048f3784afbcb320b373c8a2e0` as a Cargo path override. The lockfile changes were the V8 source location and workspace version stamps. The CLI build did not compile V8. The local linker selected an incompatible library directory on this host. The final link used `cargo +stable rustc --locked -j 18 -p codex-cli --bin codex -- -C link-arg=/usr/lib/libssl.so.4 -C link-arg=/usr/lib/libcrypto.so.4` with the same profile settings. Those library paths are host specific. Use a lower job count on smaller hosts.

## Read markers

```sh
PATH="$PWD/local/upstream/codex-rs/target/debug:$PATH" \
  target/release/codexbench mcp --servers 25 --iterations 1 --fixture python \
  --internal-trace --snapshot --json
```

Each fixture has its own marker file in the temporary home. The instrumented client appends one byte at each boundary. These are separate from the fixture's own `stages` field. Both traces are read before the status snapshot. No thread IDs or RPC bodies are written to the report.

| internal | Location in the diagnostic client |
|---|---|
| W | Startup worker is about to await the managed client |
| I | About to call initialize |
| i | Initialize returned, before propagating errors |
| L | About to build the tool discovery future |
| l | Tool catalog available after the discovery branch |
| M | Managed client constructed |
| E | About to emit a terminal startup event |

A missing next marker bounds the observed progress. It cannot distinguish a stalled future from an error return, cancellation, scheduling delay or missed write. Marker writes themselves can change timing. The diagnostic client is a development build, while the stock binary is optimized.

## Repeat the sweep

Use a directory containing the stock 0.180.0 executable for the first argument. The runner refuses to overwrite its JSONL output. Each build runs ten blocks. Each block shuffles 42 cases, pairing each integer server count from 15 through 35 with both fixtures. Both builds use the same sequence and seed 31415.

```sh
python3 study/sweep.py /path/to/stock/bin local/stock.jsonl
python3 study/sweep.py local/upstream/codex-rs/target/debug local/traced.jsonl --internal
```

The two-second observation window begins just before spawning Codex. Each server has a five-second configured startup timeout. A missing outcome at two seconds is an observation deadline, not proof of a permanent hang. The subsequent thread status query has a separate three-second budget.

Resource measurements come from Linux wait4 on the benchmark process. CPU includes charged user and system time for the runner and reaped children through cleanup. Maximum RSS is a single-process high-water mark. Concurrent process memory is not summed. The measurements describe the full run, including the status query, and cannot attribute costs to a particular Codex function.

## Longer observation window

Before running the full verifier, collect both long control files. Each script stops at the first incomplete trial or at 100 trials. The fixed 25-server Python control uses the original 13-second observer deadline. The stopping rule makes it a reproduction attempt only. Do not combine these counts with the randomized sweep.

```sh
python3 study/confirm.py /path/to/stock/bin local/stock-long.jsonl
python3 study/confirm.py local/upstream/codex-rs/target/debug local/traced-long.jsonl --internal
```

## Marker-write control

Run the same development executable without `--internal` to leave marker writes disabled. The first five randomized blocks match the first five traced blocks. Run this control before verifying the entire dataset.

```sh
python3 study/sweep.py local/upstream/codex-rs/target/debug local/untraced.jsonl --blocks 5
python3 study/verify_sweep.py local
```
