# Does Codex MCP startup depend on release packaging?

**The signed Codex 0.180.0 executable reproduced the symptom even when copied out of the package.** At two seconds, 28 of 300 sessions using the official CLI lacked a terminal event. All 300 sessions using the local rebuild completed. The same observer and two independent server implementations were used across all six layouts.

| Executable | Layout | Incomplete sessions | Missing server events |
|---|---|---:|---:|
| Local | Before stripping | 0/100 | 0 |
| Local | Stripped, standalone | 0/100 | 0 |
| Local | Reconstructed package | 0/100 | 0 |
| Official | Standalone | 10/100 | 12 |
| Official | Copied package | 9/100 | 9 |
| Official | Original installation | 9/100 | 10 |

All 31 missing events corresponded to servers still reported as `starting` in the snapshot. In 27 cases the fixture had flushed its tools/list reply, in three it had flushed its initialize reply and in one it had recorded only process entry. No late terminal event arrived before the snapshot response.

The presence of package resources and helpers was unnecessary for the official executable to exhibit the symptom. Applying the release stripping steps to the local CLI did not reproduce it. These results do not establish that packaging has no effect on timing. They also cannot identify the precise build difference that matters.

<details>
<summary>Results by fixture, 50 sessions per condition</summary>

| Build | Markers | Fixture | Incomplete sessions | Missing events | Median completion (ms) |
|---|---|---|---:|---:|---:|
| installed | off | python | 1/50 | 1 | 89 |
| installed | off | rust | 8/50 | 9 | 80.0 |
| local-package | off | python | 0/50 | 0 | 85.0 |
| local-package | off | rust | 0/50 | 0 | 78.0 |
| official-alone | off | python | 6/50 | 7 | 89.0 |
| official-alone | off | rust | 4/50 | 5 | 79.0 |
| official-copy | off | python | 2/50 | 2 | 90.5 |
| official-copy | off | rust | 7/50 | 7 | 80 |
| raw | off | python | 0/50 | 0 | 87.5 |
| raw | off | rust | 0/50 | 0 | 74.0 |
| stripped | off | python | 0/50 | 0 | 87.5 |
| stripped | off | rust | 0/50 | 0 | 77.0 |

Medians use completed sessions only. Each row covers 1,250 server starts.

</details>

## Longer control with isolated binaries

On trial 11, one Python fixture had flushed the tools/list reply but the isolated official executable still reported `starting` after 13 seconds. The isolated, stripped local executable completed all 100 attempts. The runs stopped at the first incomplete session or after 100 attempts. Keep these [official](data/pipeline-official-long.jsonl.gz) and [local](data/pipeline-local-long.jsonl.gz) results separate from the randomized study.

## What remains open

The [earlier target study](TARGETS.md) used a different Rust compiler and local release profile. Matching the compiler version, ThinLTO and codegen settings here still left a difference between the official and local binaries. The next useful comparison would reproduce the Ubuntu runner's native compiler and linker versions, then change one tool at a time. The precise reason for the stalls remains unknown. See [OpenAI Codex issue #70659](https://github.com/openai/codex/issues/70659) for the original report.

## Provenance

I compared the installed x86-64 Linux musl CLI with the executable extracted from the [official 0.180.0 release](https://github.com/openai/codex/releases/tag/rust-v0.180.0). They were byte-identical. Cosign 3.1.3 verified the detached Sigstore bundle for the executable with the exact release workflow identity and the GitHub Actions OIDC issuer. This check covers the CLI executable. It makes no assertion about the helpers or the local rebuild.

| Artifact | SHA-256 |
|---|---|
| Official tar.gz | `5e71d014a798f154f0bf569f7b3b580b6506ddc3981fadbe8c7947c9bb8ea008` |
| Official Sigstore bundle | `1d407e8ded0f103aec74f9582600ff07ec0a19564d6a8c88c2831772d0417330` |
| Official executable | `046cfe6da4cb02263537141873d63f8a7b457062aabc4a47d99a08c37ccec51b` |

To repeat the check in an empty directory with GitHub CLI, Cosign and a pinned installation, run the following commands.

```sh
asset=codex-x86_64-unknown-linux-musl
gh release download rust-v0.180.0 -R openai/codex \
  -p "$asset.tar.gz" -p "$asset.sigstore"
sha256sum "$asset.tar.gz" "$asset.sigstore"
tar -xzf "$asset.tar.gz" "$asset"
cosign verify-blob --bundle "$asset.sigstore" \
  --certificate-identity 'https://github.com/openai/codex/.github/workflows/rust-release.yml@refs/tags/rust-v0.180.0' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com "$asset"
cmp "$asset" "$(command -v codex)"
```

## Release build

The [primary Cargo job](https://github.com/openai/codex/actions/runs/51204446570/job/158155591026) ran on Ubuntu 24.04. I used the same [source tag](https://github.com/openai/codex/tree/cc8ab2ea5654c15673ca3095fee461c88429a0c3), with no Rust source edits or instrumentation. The [workflow](https://github.com/openai/codex/blob/rust-v0.180.0/.github/workflows/rust-release.yml#L192-L321) builds bwrap, strips it, exports its digest and builds four binaries together. It does not request an explicit Cargo feature list. The [release profile](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/Cargo.toml#L685-L695) uses ThinLTO, four codegen units and line tables.

The local build used Rust 1.99.1 (58cf8f9c3), Zig 0.14.0, the x86_64-unknown-linux-musl target, and the same release profile. The V8 152.2.0 archive and bindings were checked against the tag's pinned release manifest. The [musl release flags](https://github.com/openai/codex/blob/rust-v0.180.0/.github/scripts/install-musl-build-tools.sh#L269-L274) enable address significance tables, safe identical code folding and packed relative relocations. I passed an additional linker flag to suppress the host's interpreter path. The local CLI and official CLI both contain RELR relocations.

The reconstructed binary has a different digest from the official release. The local host, system compiler, native build environment and linker differ. The local build uses LLD 23.1.7 while the official executable reports Ubuntu LLD 18.1.3. I used the previously staged musl tools and pinned V8 source archive override from the [target study](TARGETS.md). I did not import CI secrets, telemetry configuration or the workflow's AWS-LC environment overrides.

## Benchmark design

Each of 50 randomized blocks included every combination of six layouts and two server implementations. Seed 70659 fixes the sequence. The benchmark started an ephemeral Codex app server with 25 optional stdio servers, waited up to two seconds for terminal events and then requested a thread-scoped status snapshot. The configured startup timeout was five seconds. Each session used a fresh temporary home and no model turn.

* **raw** is the local unstripped executable alone.
* **stripped** applies the [Linux symbol separation, stripping and debug-link steps](https://github.com/openai/codex/blob/rust-v0.180.0/.github/scripts/archive-release-symbols-and-strip-binaries.sh#L85-L99) to a copy of raw.
* **local-package** uses those same stripped CLI bytes with the locally built exec server, code mode host and bwrap, plus the official package metadata, path tools and voice resources.
* **official-alone** is the signed CLI copied to an otherwise empty bin directory.
* **official-copy** reconstructs the installed package in a temporary directory from its CLI, two helpers, metadata, resources, path tools and entrypoint symlink.
* **installed** uses the original installed path without modifying it.

All arms use the same observer. The runner checks CLI version and binary identities before starting. The package comparisons change multiple files at once. They cannot on their own identify a responsible helper or establish that a particular file was used.

## Reproduce the measurements

The [compressed observations](data/pipeline.jsonl.gz) can be checked without a build using `python3 study/verify_pipeline.py`. The verifier reconstructs the randomized sequence, checks coverage and timing, and prints the per-fixture table and matched outcomes.

For a fresh run, use Linux x86-64 with Python 3.11+, Rust, GNU binutils and a trusted standalone Codex 0.180.0 installation. Prepare the release dependencies described in the tagged workflow, including the [verified V8 assets](https://github.com/openai/codex/blob/rust-v0.180.0/.github/actions/setup-rusty-v8/action.yml). Use a disposable checkout. The native tool setup in CI assumes Ubuntu. My local build staged the musl and Zig tools in the workspace and set their target-specific environment variables.

Run these commands from codex-rs after setting up the native build environment and verified V8 paths.

```sh
set -eu
target=x86_64-unknown-linux-musl
export RUSTFLAGS="-Cllvm-args=--addrsig -Clink-arg=-fuse-ld=lld -Clink-arg=-Wl,--icf=safe,-z,pack-relative-relocs -Clink-arg=-Wl,--no-dynamic-linker"
export STABLE_GIT_COMMIT="$(git rev-parse HEAD)"
cargo +1.99.1 build --target "$target" --release --bin bwrap
release="${CARGO_TARGET_DIR:-target}/$target/release"
strip --strip-debug --strip-unneeded "$release/bwrap"
export CODEX_BWRAP_SHA256="$(sha256sum "$release/bwrap" | cut -d' ' -f1)"
cargo +1.99.1 build --target "$target" --release --locked \
  --bin codex --bin codex-code-mode-host --bin codex-exec-server --bin codex-responses-api-proxy
```

From the codexbench root, pass the local release directory and the official package directory containing bin/codex. Use a new output path. The runner stages temporary copies, leaves both original binaries intact and requires several GiB of free space.

```sh
cargo build --release --locked
python3 study/pipeline.py /path/to/local/release /path/to/official/package local/repeat.jsonl
python3 study/verify_pipeline.py local/repeat.jsonl
```

Local SHA-256 digests for this experiment were `2ecf8fb9a6b8683a98f0bff89b5547bd81b1999c95d2f0ab5a339adf0b7fbe59` before stripping and `112b2a23e5474d062491ef38c4b2058962ba3759a348d0bb00492685a8e570b0` afterward. Rebuilds can differ.

For the separate long control, place only the official executable in one empty bin directory and a stripped copy of the local CLI in another. From the repository root run `python3 study/confirm.py /path/to/bin local/long.jsonl` for each, with distinct output paths. The Python fixture has 25 servers. The script stops at the first incomplete 13-second session or after 100 trials. This stopping rule tests reproducibility and cannot estimate the stall rate.
