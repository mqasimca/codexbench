# When Codex says an MCP server is still starting

Across 400 fresh sessions, 16 of 15,000 synthetic servers lacked a terminal notification by two seconds. **All 16 had emitted a starting event and still appeared as starting in the thread's runtime snapshot.** That distinction matters for clients waiting for a readiness signal.

## Randomized comparison

Each of 100 blocks shuffled the four version and server-count combinations using seed 2718. The runs were sequential on one Linux x86-64 host. Each server had a five-second configuration timeout. The shorter two-second observer window deliberately samples early stalls. The longer follow-up below tests persistence.

| Codex | Servers | Runs | Incomplete | Missing | Starting | List sent | Late | Failed/cancelled | Ready | Connected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.179.0 | 25 | 100 | 5 | 6 | 6 | 6 | 0 | 0 | 2494 | 2494 |
| 0.179.0 | 50 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 5000 | 5000 |
| 0.180.0 | 25 | 100 | 8 | 10 | 10 | 7 | 0 | 0 | 2490 | 2490 |
| 0.180.0 | 50 | 100 | 0 | 0 | 0 | 0 | 0 | 0 | 5000 | 5000 |

Incomplete counts sessions. Missing counts servers without a terminal event. Starting, List sent and Late describe those missing servers at snapshot, before snapshot and during reconciliation respectively. Connected counts ready servers confirmed by the snapshot.

Thirteen affected fixtures had flushed their tool list. Three had flushed the initialize reply without recording an initialized notification. No late terminal event arrived before the snapshot response. This narrows the investigation to startup progress and state reporting. A completed write cannot prove the client consumed the response.

The two versions both exhibited the symptom. Five versus eight incomplete sessions does not establish a regression. All 200 runs at 50 servers completed. A server-count threshold cannot be inferred.

## Independent reader with a longer deadline

A [Python asyncio reader](observe.py) launched Codex directly, bypassing the Rust app-server reader. It used the same Rust fixtures and host, with 25 servers and a 13-second window. It stopped at the first incomplete session per version, so these trials cannot estimate frequency.

| Codex | First incomplete trial | Missing servers | Fixture evidence | Runtime |
|---|---:|---:|---|---|
| 0.179.0 | 14 | 2 | Both flushed tools/list | Both starting |
| 0.180.0 | 2 | 2 | Both flushed tools/list | Both starting |

A Rust reader defect alone cannot explain both reproductions. Shared fixture behavior, host scheduling, transport behavior and Codex internals remain possible contributors. To isolate the cause, instrument receipt of the response and the subsequent state transition inside Codex, then repeat with a separate MCP implementation.

## Reproduce and audit

Use Python 3.11 or newer, stable Rust and two directories containing executables named codex. Run from the repository root. Replace the example paths with the installed bin directories. The comparison creates a new output file and refuses to overwrite one.

```sh
cargo build --release --locked
python3 study/compare.py /path/to/179/bin /path/to/180/bin
python3 study/audit.py local/comparison.jsonl
python3 study/observe.py /path/to/179/bin/codex
python3 study/observe.py /path/to/180/bin/codex
```

Run `python3 study/audit.py` without arguments to verify block order, coverage, launch counts and outcomes from the [compressed randomized measurements](data/comparison.jsonl.gz). The [independent reader results](data/observer.jsonl) contain only the final incomplete trials and attempt counts. The original [startup study](README.md) used a different deadline and instrumentation.
