# How quickly does Codex report MCP startup?

On one Linux x86-64 host, median time to receive all terminal events rose from **39 ms for one server to 117 ms for 50**. Six runs at 25 servers had incomplete event streams. Those runs matter when deciding whether to gate an application on every ready notification.

## Measurements

Codex CLI 0.180.0, Rust 1.100.1 release build, 32 logical CPUs available. Times are in milliseconds. First is the first ready notification. All includes the thread response and the last expected terminal notification. Non-ready counts individual server outcomes across all runs.

| Servers | Runs | Incomplete | Non-ready servers | First p50 | All p50 | All p95 | All p99 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 100 | 0 | 0 | 39 | 39 | 43 | 44 |
| 5 | 100 | 0 | 0 | 42 | 48 | 54 | 59 |
| 10 | 100 | 0 | 0 | 53 | 53 | 60 | 62 |
| 25 | 100 | 6 | 7 | 77 | 86 | 99 | 109 |
| 50 | 100 | 0 | 0 | 101 | 117 | 128 | 130 |
| timeout | 5 | 0 | 5 | 53 | 2052 | 2066 | 2066 |

## What happened at 25 servers?

Only 94 of 100 sessions reported all 25 terminal events within 13 seconds. The other six lacked seven events in total. All seven affected fixtures recorded one process launch each. A launch alone cannot establish handshake completion.

The 99 ms p95 at 25 servers describes **only the 94 complete runs**. Fewer than 95% completed within the deadline, so the full cohort's p95 cannot be estimated from these observations. No events were missing in the 50-server cohort. These data cannot establish a size threshold or isolate the cause to Codex, the host or the benchmark observer.

A follow-up should randomize cohort order, record handshake milestones and reconcile missing notifications against a separate server status snapshot.

## What happened when one server stalled?

In five more runs, one of five fixtures delayed initialization by 10 seconds with a configured one-second startup timeout. All 20 healthy peers reported ready within 65 ms. The delayed fixture launched twice in each run. Codex reported failure durations of 2,003–2,016 ms.

This is consistent with the [v0.180.0 handshake retry path](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/rmcp-client/src/rmcp_client.rs#L2091-L2142), which can give a legacy retry a fresh timeout. The launch counts do not prove which branch ran. Treat the configured timeout cautiously when setting an end-to-end client deadline.

## Reproduce

From the repository root with Codex CLI 0.180.0 on PATH, run the following commands.

```sh
./study/run.sh local/repeat
python3 study/verify.py local/repeat
```

To check the published data without running Codex, use `python3 study/verify.py`. It reads [six compressed JSON reports](data), checks server coverage and outcome counts, then recomputes nearest-rank percentiles from individual samples. Read one sample with `gzip -dc study/data/25.json.gz | jq '.samples[0]'`.

The script runs cohorts in ascending order, 100 sequential fresh sessions per size with a five-second server timeout, then five delayed sessions. A preliminary run stopped on a missing event. The reported experiment restarted from the first cohort after adding explicit missing-event accounting. Each published cohort includes all iterations of that experiment.

The host also ran other work. CPU scheduling and filesystem caches were uncontrolled. The numbers describe a local synthetic workload with minimal tools and no model requests. They do not predict interactive performance or production server costs.
