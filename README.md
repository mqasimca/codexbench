# codexbench

Measure how long Codex takes to report MCP servers ready, and what happens when one server stalls. This independent Rust CLI starts the real Codex app server with synthetic local stdio tools.

[Startup study](study/README.md) · [Measurements](study/data) · [Releases](https://github.com/mqasimca/codexbench/releases)

## Run a benchmark

Tested on Linux x86-64 with Codex CLI 0.180.0. Put `codex` on PATH. For a source build, use current stable Rust and Cargo.

```sh
cargo build --release --locked
target/release/codexbench mcp --servers 5 --iterations 10
target/release/codexbench mcp --servers 25 --iterations 10 --json > report.json
```

To use the Linux release, download both assets from the same release, run `sha256sum -c SHA256SUMS`, then `tar -xzf codexbench-linux-x86_64.tar.gz` and `./codexbench --help`. The binary requires glibc 2.39 or newer.

### Delay one server

```sh
target/release/codexbench mcp --servers 5 --iterations 1 --delay-ms 10000 --timeout-sec 1 --json
```

Only bench0 delays its initialize response. Expect exit 2 if it times out. Inspect the other servers to see whether they became ready independently. Each launch increments a temporary counter, including Codex retries.

## Interpret the results

Each run starts a fresh process, sends initialize and thread/start, and listens for [MCP startup events](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/app-server/README.md#mcp-server-startup). Times are integer milliseconds from immediately before process launch unless stated otherwise.

| JSON field | Meaning |
|---|---|
| thread_ms | The thread/start response arrived |
| first_ready_ms | Percentiles of the first ready event in runs with at least one ready server |
| complete_ms | Time until both the thread response and all terminal server events arrived, including failures. Null for incomplete runs. The summary uses completed runs only |
| observed_ms | When the client read this terminal event |
| duration_ms | Codex's own measurement for this server, nullable |
| launches | Number of fixture processes that entered the server code by observation time |
| unsuccessful_servers | Total failed, cancelled or missing server outcomes |

The observation deadline is twice the configured startup timeout plus three seconds. A missing event means the observer did not receive a terminal status by then. The server may still have started. Percentiles use nearest rank. With fewer than 100 samples p99 is the maximum.

Exit 0 means all servers reported ready. Exit 2 with a schema v1 JSON report means at least one server did not report ready. Argument errors can also return 2 without a report. Exit 1 indicates a harness or protocol error.

## Scope and privacy

The harness creates a temporary working directory and Codex home per iteration. It clears inherited environment variables except PATH, sets temporary homes and disables managed config, plugins, analytics and feedback in the test configuration. It submits no model turn. It does not enforce network isolation. Use a trusted Codex executable and PATH.

Reports contain benchmark settings, OS family, architecture, Codex version, synthetic names, timings, states and counts. Raw RPC messages, stderr and user configuration stay out of reports.

A ready notification does not establish tool-call latency, model quality or whether a tool was used. This version measures fresh process startup only. OS caches may be warm.

## Verify locally

Run `./check.sh` with Rust, rustfmt, Clippy, Python 3 and Codex installed. It includes a live timeout test. Use `cargo test --locked` for tests without Codex. See the [study](study/README.md) for the complete experiment.
