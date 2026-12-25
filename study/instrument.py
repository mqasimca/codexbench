"""Insert opt-in stage markers in a clean, disposable Codex 0.180.0 checkout."""
from pathlib import Path
import subprocess
import sys

root = Path(sys.argv[1]).resolve(strict=True)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


if git("rev-parse", "HEAD") != git("rev-parse", "rust-v0.180.0^{commit}") or git("status", "--porcelain"):
    sys.exit("Requires a clean worktree at rust-v0.180.0")

src = root / "codex-rs/codex-mcp/src"
lib = src / "lib.rs"
manager = src / "connection_manager.rs"
client = src / "rmcp_client.rs"
edits = {p: p.read_text() for p in (lib, manager, client)}
edits[lib] += r'''
// The runner supplies a private temporary directory. Record no RPC payloads.
fn bench_stage(name: &str, stage: u8) {
    use std::io::Write;
    let Some(dir) = std::env::var_os("CODEXBENCH_TRACE") else { return };
    let Some(n) = name.strip_prefix("bench").and_then(|s| s.parse::<u32>().ok()) else { return };
    if let Ok(mut out) = std::fs::OpenOptions::new().append(true)
        .open(std::path::PathBuf::from(dir).join(format!("bench{n}"))) {
        let _ = out.write_all(&[stage]);
    }
}
'''


def before(path, anchor, stage):
    if edits[path].count(anchor) != 1:
        sys.exit("Unexpected source layout")
    indent = anchor[:len(anchor) - len(anchor.lstrip())]
    edits[path] = edits[path].replace(anchor, indent + f"crate::bench_stage(&server_name, b'{stage}');\n" + anchor)


before(manager, "                let mut outcome = async_managed_client.client().await;", "W")
before(client, "    let initialize_result = client\n        .initialize(params", "I")
before(client, "    let initialize_result = initialize_result.map_err(StartupOutcomeError::from)?;", "i")
before(client, "    let list = list_tools_for_client_uncached(", "L")
before(client, "    if let (Some(cache_context), Some(mut fetch_ticket))", "l")
before(client, "    Ok(managed)\n}", "M")
before(manager, "                    let duration_ms = initial_measurement", "E")
for file, source in edits.items():
    file.write_text(source)
