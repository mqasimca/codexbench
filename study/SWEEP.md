# Do MCP startup gaps depend on the server implementation?

**Both implementations reproduced the symptom on stock Codex 0.180.0.** In 420 sessions, 26 had at least one missing terminal event at two seconds. All 29 affected servers still appeared as `starting` in the thread's status snapshot. No late terminal event arrived before the snapshot response.

The gaps appeared at every tested size from 15 through 29 when pooling fixtures. The 120 sessions at 30–35 all completed. This is a pattern on one host. It does not establish a cutoff.

## What the servers recorded

On the stock build, 17 affected servers flushed a tools/list reply (9 Rust and 8 Python). Four more flushed an initialize reply. Seven last recorded receipt of server/discover and one recorded only process entry. The traces show that the problem can present at several handshake stages. They cannot establish when Codex consumed the replies.

## Build and fixture comparison

| Codex build | Fixture | Incomplete sessions | Missing events | Median CPU (ms) | Median peak RSS (MiB) |
|---|---|---:|---:|---:|---:|
| Stock | Rust | 16/210 | 18/5,250 | 393.5 | 202.6 |
| Stock | Python | 10/210 | 11/5,250 | 875.3 | 202.4 |
| Traced | Rust | 0/210 | 0/5,250 | 648.2 | 328.4 |
| Traced | Python | 0/210 | 0/5,250 | 1140.2 | 329.3 |

Each row covers 10 runs per size across 21 sizes. An incomplete session lacks at least one terminal notification at two seconds. CPU and RSS include cleanup and status reconciliation. RSS describes the largest individual process.

<details>
<summary>Incomplete sessions by server count, out of 10 per cell</summary>

| Servers | Stock Rust | Stock Python | Traced Rust | Traced Python |
|---:|---:|---:|---:|---:|
| 15 | 1 | 0 | 0 | 0 |
| 16 | 3 | 0 | 0 | 0 |
| 17 | 0 | 2 | 0 | 0 |
| 18 | 0 | 1 | 0 | 0 |
| 19 | 0 | 1 | 0 | 0 |
| 20 | 3 | 0 | 0 | 0 |
| 21 | 1 | 1 | 0 | 0 |
| 22 | 1 | 0 | 0 | 0 |
| 23 | 1 | 2 | 0 | 0 |
| 24 | 1 | 0 | 0 | 0 |
| 25 | 2 | 0 | 0 | 0 |
| 26 | 0 | 1 | 0 | 0 |
| 27 | 1 | 2 | 0 | 0 |
| 28 | 1 | 0 | 0 | 0 |
| 29 | 1 | 0 | 0 | 0 |
| 30 | 0 | 0 | 0 | 0 |
| 31 | 0 | 0 | 0 | 0 |
| 32 | 0 | 0 | 0 | 0 |
| 33 | 0 | 0 | 0 | 0 |
| 34 | 0 | 0 | 0 | 0 |
| 35 | 0 | 0 | 0 | 0 |

</details>

## What the instrumented build showed

All 10,500 traced servers recorded `WIiLlME`, the sequence from waiting for the managed client through construction to the point just before terminal event emission. Every one reported ready. These traces confirm the success path. No stalled trace was available to identify the last pending operation.

With marker writes disabled on the same development binary, another 210 sessions completed without a gap across 5,250 servers. This control repeated the first five blocks. Disabling marker writes alone did not reproduce the stock behavior.

## Did the Python control stay in starting after 13 seconds?

Yes. In a separate 25-server test on stock Codex, trial 10 had one affected fixture. The fixture launched once and flushed its tools/list reply. The thread status query still reported `starting`. The diagnostic build completed 100 trials with no gap. The test stopped at the first incomplete trial or after 100 attempts. These are reproduction attempts, so their counts should be kept separate from the randomized study.

The evidence rules out an explanation unique to the Rust fixture. The exact cause remains unresolved. A useful next experiment would compare optimized builds from the same source and toolchain with tracing alternately enabled and disabled, while preserving the original timeout.

## Reproduce

The [instrumentation guide](INSTRUMENTATION.md) describes the build, marker locations and run commands. The [raw measurements](data) include all randomized trials and the separate long controls. Verify the published data with `python3 study/verify_sweep.py`. The verifier checks block order, counts, settings, stage alphabets and completeness before calculating summaries.

The host ran Linux x86-64 with 32 logical CPUs, Python 3.14.10 and Rust 1.100.1. The stock executable ran first. Both builds used the same sequence of randomized blocks. A preliminary 40-session smoke test during compilation is excluded. The measured runs started after compilation finished.

Both fixtures use the same local transport and protocol fallback. Results cannot rule out their shared behavior, scheduling or a Codex interaction. The development build changes optimization level and adds marker writes, so differences between builds cannot be attributed to a single change.

Related reports include the [original 13-second reproduction](COMPARISON.md) and [OpenAI Codex issue #70659](https://github.com/openai/codex/issues/70659).
