# codexbench

Measure how long Codex takes to report MCP servers ready, and what happens when one server stalls. This independent Rust CLI starts the real Codex app server with synthetic local stdio tools.

[Release pipeline study](study/PIPELINE.md) · [GNU and musl study](study/TARGETS.md) · [Optimization study](study/OPTIMIZATION.md) · [Fixture study](study/SWEEP.md) · [Version comparison](study/COMPARISON.md) · [Startup study](study/README.md) · [Measurements](study/data) · [Releases](https://github.com/mqasimca/codexbench/releases)

## Run a benchmark

Tested on Linux x86-64 with Codex CLI 0.179.0 and 0.180.0. Put `codex` on PATH. For a source build, use current stable Rust and Cargo.

```sh
cargo build --release --locked
target/release/codexbench mcp --servers 5 --iterations 10
target/release/codexbench mcp --servers 25 --iterations 10 --json > report.json
```

To use the Linux release, download both assets from the same release, run `sha256sum -c SHA256SUMS`, then `tar -xzf codexbench-linux-x86_64.tar.gz` and `./codexbench --help`. The binary requires glibc 2.39 or newer.

### Compare server implementations

The default fixture is Rust. Use `--fixture python` for the independent Python control. Python 3 must be available on PATH. The benchmark writes the embedded server to a temporary directory and launches it in isolated mode with no third-party packages.

```sh
target/release/codexbench mcp --fixture python --servers 25 --iterations 5 --snapshot --json > python.json
```

Use `--internal-trace` only with the [instrumented local build](study/INSTRUMENTATION.md). It adds an optional `internal` trace to server records in schema v2. The stock binary does not emit markers. The [fixture study](study/SWEEP.md) compares both builds and reports CPU time and peak resident memory.

### Delay one server

```sh
target/release/codexbench mcp --servers 5 --iterations 1 --delay-ms 10000 --timeout-sec 1 --json
```

Only bench0 delays its initialize response. Expect exit 2 if it times out. Inspect the other servers to see whether they became ready independently. Each launch increments a temporary counter, including Codex retries.

## Investigate a missing event

In [400 randomized sessions](study/COMPARISON.md), Codex still reported `starting` for all 16 servers missing a terminal event. A separate Python reader reproduced the stall on both versions.

```sh
target/release/codexbench mcp --servers 25 --iterations 10 --deadline-ms 2000 --snapshot --json > trace.json
jq '.samples[].servers | to_entries[] | select(.value.status=="missing")' trace.json
```

Schema v2 adds a per-server `stages` trace. Each `+` marks process entry, `D` discovery, `I` an initialize request, `i` its flushed response, `N` the initialized notification, `L` a tools/list request and `l` its flushed response. A flush does not establish receipt. The trace is read after the observation window and before any status request.

`starting_seen` records an initial event. Incomplete runs automatically request a thread-scoped status snapshot. Add `--snapshot` to query complete runs too. `runtime` reports the returned state, null for no row or no response, and unknown for an unrecognized state. The query has its own three-second limit. `late_terminal` records a missing server's terminal event observed during reconciliation. Late events never change the original outcome.

## Interpret the results

Each run starts a fresh process, sends initialize and thread/start, and listens for [MCP startup events](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/app-server/README.md#mcp-server-startup). Times are integer milliseconds from immediately before process launch unless stated otherwise.

| JSON field | Meaning |
|---|---|
| thread_ms | The thread/start response arrived |
| first_ready_ms | Percentiles of the first ready event in runs with at least one ready server |
| complete_ms | Time until both the thread response and all terminal server events arrived, including failures. Null for incomplete runs. The summary uses completed runs only |
| observed_ms | When the client read this terminal event |
| duration_ms | Codex's own measurement for this server, nullable |
| launches | Number of fixture processes that entered the server code when the trace was read |
| unsuccessful_servers | Total failed, cancelled or missing server outcomes |

The default observation deadline is twice the configured startup timeout plus three seconds. A missing event means the observer did not receive a terminal status by then. The server may still have started. Percentiles use nearest rank. With fewer than 100 samples p99 is the maximum.

Exit 0 means all servers reported ready. Exit 2 with a schema v2 JSON report means at least one server did not report ready. Argument errors can also return 2 without a report. Exit 1 indicates a harness or protocol error.

## Scope and privacy

The harness creates a temporary working directory and Codex home per iteration. It clears inherited environment variables except PATH, sets temporary homes and disables managed config, plugins, analytics and feedback in the test configuration. It submits no model turn. It does not enforce network isolation. Use a trusted Codex executable and PATH.

Reports contain benchmark settings, OS family, architecture, Codex version, synthetic names, timings, states and counts. Raw RPC messages, stderr and user configuration stay out of reports.

A ready notification does not establish tool-call latency, model quality or whether a tool was used. This version measures fresh process startup only. OS caches may be warm.

## Verify locally

Run `./check.sh` with Rust, rustfmt, Clippy, Python 3 and Codex installed. It includes a live timeout test. Use `cargo test --locked` for tests without Codex. See the [study](study/README.md) for the complete experiment.
