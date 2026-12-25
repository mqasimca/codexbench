# Does the Linux target explain the MCP startup gaps?

**Both local builds completed all 100 sessions each. The official musl executable had seven incomplete sessions out of 100.** Changing the target from GNU to musl under matched local release settings did not reproduce the symptom on this host.

The local musl build had similar median completion times to the official binary. With Python servers, their medians were 87 and 88 ms respectively. An application that waits for every server can still encounter gaps that a median hides.

## Results at 25 servers per session

| Build | Markers | Fixture | Incomplete sessions | Missing events | Median completion (ms) |
|---|---|---|---:|---:|---:|
| gnu | off | python | 0/50 | 0 | 76.5 |
| gnu | off | rust | 0/50 | 0 | 68.0 |
| musl | off | python | 0/50 | 0 | 87.0 |
| musl | off | rust | 0/50 | 0 | 77.0 |
| stock | off | python | 3/50 | 4 | 88 |
| stock | off | rust | 4/50 | 4 | 79.5 |

The local GNU and musl executables reported every one of their combined 5,000 servers ready. The official binary had eight missing events across seven sessions. All eight servers still showed `starting` in the status snapshot, and no late terminal event arrived before the snapshot response.

Four of those fixtures flushed a tools/list response, two flushed an initialize response and two last recorded server/discover. The fixture trace records writes on the server side. It cannot establish when the client read the responses.

The data leave the underlying cause open. The local musl result shows that a static musl binary with jemalloc can complete this workload. One hundred sessions per build cannot rule out an intermittent issue. A useful next step is to check the official artifact's provenance and reproduce its compiler, release flags and packaging before varying one setting at a time.

## What changed between builds?

Both local executables used the [Codex 0.180.0 tag](https://github.com/openai/codex/tree/cc8ab2ea5654c15673ca3095fee461c88429a0c3), Rust 1.100.1 and the same Cargo release settings. Neither contained the markers from the [optimization study](OPTIMIZATION.md). I checked that every tracked Rust source file matched the tag before measuring. The local build used the same pinned V8 source archive override described in [the build notes](INSTRUMENTATION.md), with the workspace version stamps refreshed in Cargo.lock.

The GNU binary uses dynamic linking and the system allocator. The musl binary uses static linking, and [Codex selects jemalloc on musl](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/codex-rs/cli/src/main.rs#L42-L48). Native libraries also vary by target. These are whole-target comparisons. The official musl executable is a separate control because its build pipeline differs from the local builds.

## Method

Fifty blocks each included GNU, musl and the official Linux x86-64 musl executable, each paired with the Rust and Python fixtures. A seeded shuffle (70659) determined the order within every block. Each of the 300 sessions started a fresh ephemeral thread with 25 optional local stdio servers. No model turn was sent.

The two-second observation deadline begins immediately before app-server launch. Each MCP server has a five-second startup setting. A session counts as incomplete if a terminal notification is missing at the observation deadline. The benchmark then asks for thread-scoped runtime status and tracks late events until the response. A two-second gap alone does not demonstrate a five-second timeout violation.

Median completion times exclude incomplete sessions. For paired counts the verifier matches each GNU session with its musl counterpart in the same block and fixture. The host ran Linux x86-64 with 32 logical CPUs and Python 3.14.10. All measured sessions ran sequentially after compilation.

## Reproduce or verify

Run `python3 study/verify_targets.py` to check the [compressed measurements](data/targets.jsonl.gz) and regenerate the table. The verifier checks the full schedule, fixture selection, settings, server coverage, stage markers and completion times. The Python scripts require Python 3.11 or newer.

For a new measurement, prepare the two targets using the same Codex tag and toolchain. Both local builds used the following overrides to keep compiler resource use manageable.

```sh
export CARGO_PROFILE_RELEASE_DEBUG=0
export CARGO_PROFILE_RELEASE_LTO=false
export CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
export CARGO_INCREMENTAL=0
```

From the Codex codex-rs directory, build each target in its corresponding toolchain environment. Use the same resolved lockfile for both. The target-specific [musl build helper](https://github.com/openai/codex/blob/cc8ab2ea5654c15673ca3095fee461c88429a0c3/.github/scripts/install-musl-build-tools.sh) describes the required native libraries. On this host the musl GCC wrapper, headers and native libraries were staged locally. The musl build used the helper's OpenSSL 3.6.4 and libcap 2.75, with the libcap name generator built by the host compiler. GNU needed explicit system OpenSSL 4 paths. The local musl wrapper supplied an interpreter path for a static executable, so the final link explicitly omitted the interpreter. Adjust these host-specific flags if needed.

```sh
cargo +stable rustc --release --target x86_64-unknown-linux-gnu -p codex-cli --bin codex -- \
  -C link-arg=/usr/lib/libssl.so.4 -C link-arg=/usr/lib/libcrypto.so.4
cargo +stable rustc --release --locked --target x86_64-unknown-linux-musl -p codex-cli --bin codex -- \
  -C link-arg=-Wl,--no-dynamic-linker
```

From the codexbench root, pass the three directories containing executables named codex in the order shown. The runner checks the CLI versions, rejects duplicate binaries, checks the expected ELF interpreter layout with readelf and prints SHA-256 digests. Use a fresh output filename.

```sh
cargo build --locked --release
python3 study/targets.py /path/to/gnu /path/to/musl /path/to/official local/targets.jsonl
python3 study/verify_targets.py local/targets.jsonl
```

## Executable digests

The following SHA-256 values identify the exact executables measured. Local rebuilds can produce different digests.

```text
gnu c5012d8af399d4b9aee7c311650f144b83de9f917bffd295af8541d608a99d6f
musl 6fbc95da9886ef9913ca292f12ae1e4751fbaf349de1de429b6225311dbd999f
stock 046cfe6da4cb02263537141873d63f8a7b457062aabc4a47d99a08c37ccec51b
```
