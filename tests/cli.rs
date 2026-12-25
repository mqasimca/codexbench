use serde_json::{Value, json};
use std::{
    io::Write,
    process::{Command, Stdio},
};
type Result = anyhow::Result<()>;
fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_codexbench"))
}

#[test]
fn rejects_invalid_bounds() -> Result {
    for (flag, value) in [
        ("--iterations", "0"),
        ("--servers", "51"),
        ("--timeout-sec", "0"),
        ("--delay-ms", "60001"),
    ] {
        let out = cli().args(["mcp", flag, value]).output()?;
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
    }
    Ok(())
}

#[test]
fn fixture_protocol() -> Result {
    let mut proc = cli()
        .args(["fixture", "0"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()?;
    let mut input = proc
        .stdin
        .take()
        .ok_or_else(|| anyhow::anyhow!("no pipe"))?;
    for msg in [
        json!({"id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}),
        json!({"method":"notifications/initialized"}),
        json!({"id":2,"method":"tools/list"}),
        json!({"id":3,"method":"unknown"}),
    ] {
        writeln!(input, "{msg}")?;
    }
    drop(input);
    let out = proc.wait_with_output()?;
    assert!(out.status.success());
    let responses = serde_json::Deserializer::from_slice(&out.stdout)
        .into_iter::<Value>()
        .collect::<serde_json::Result<Vec<_>>>()?;
    assert_eq!(responses.len(), 3);
    assert_eq!(responses[0]["result"]["protocolVersion"], "2025-06-18");
    assert_eq!(responses[1]["result"]["tools"][0]["name"], "ping");
    assert_eq!(responses[2]["error"]["code"], -32601);
    Ok(())
}

#[test]
#[ignore = "requires Codex on PATH"]
fn live_isolated_sessions() -> Result {
    for (fixture, delay, expected) in [
        ("rust", "0", 0),
        ("rust", "10000", 2),
        ("python", "0", 0),
        ("python", "10000", 2),
    ] {
        let out = cli()
            .env("CODEX_HOME", "private-canary")
            .args([
                "mcp",
                "--iterations",
                "1",
                "--servers",
                "2",
                "--timeout-sec",
                "1",
                "--fixture",
                fixture,
                "--delay-ms",
                delay,
                "--snapshot",
                "--json",
            ])
            .output()?;
        assert_eq!(
            out.status.code(),
            Some(expected),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        let report = String::from_utf8(out.stdout)?;
        assert!(!report.contains("private-canary"));
        let data: Value = serde_json::from_str(&report)?;
        assert_eq!(data["settings"]["fixture"], fixture);
        let servers = &data["samples"][0]["servers"];
        assert_eq!(servers["bench1"]["status"], "ready");
        assert_eq!(servers["bench1"]["runtime"], "connected");
        assert_eq!(servers["bench1"]["starting_seen"], true);
        assert!(
            servers["bench1"]["stages"]
                .as_str()
                .is_some_and(|s| s.ends_with("IiNLl"))
        );
        assert_eq!(
            servers["bench0"]["status"],
            if expected == 0 { "ready" } else { "failed" }
        );
        assert_eq!(data["unsuccessful_servers"], expected / 2);
        assert!(
            servers["bench0"]["launches"]
                .as_u64()
                .is_some_and(|n| n > 0)
        );
    }
    Ok(())
}

#[test]
fn missing_events_are_censored() -> Result {
    use std::os::unix::fs::PermissionsExt;
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("codex");
    std::fs::write(
        &path,
        r#"#!/bin/sh
printf WIiLlME > "$CODEXBENCH_TRACE/bench0"
printf WIiL > "$CODEXBENCH_TRACE/bench1"
read -r init
echo '{"id":1,"result":{"userAgent":"codexbench/0.0.1"}}'
read -r initialized
read -r start
echo '{"id":2,"result":{"thread":{"id":"private-thread"}}}'
echo '{"method":"mcpServer/startupStatus/updated","params":{"name":"bench1","status":"starting"}}'
echo '{"method":"mcpServer/startupStatus/updated","params":{"name":"bench0","status":"ready"}}'
read -r query
case "$query" in *mcpServerStatus/list*private-thread*) ;; *) exit 1 ;; esac
echo '{"method":"mcpServer/startupStatus/updated","params":{"name":"bench1","status":"ready"}}'
echo '{"id":3,"result":{"data":[{"name":"bench1","runtimeStatus":"connected","tools":{"secret":{}}}]}}'
read -r until_closed
"#,
    )?;
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o700))?;
    let out = cli()
        .env("PATH", dir.path())
        .args([
            "mcp",
            "--iterations",
            "1",
            "--servers",
            "2",
            "--internal-trace",
            "--deadline-ms",
            "500",
            "--json",
        ])
        .output()?;
    assert_eq!(out.status.code(), Some(2));
    let report: Value = serde_json::from_slice(&out.stdout)?;
    assert_eq!(report["unsuccessful_servers"], 1);
    assert_eq!(
        report["samples"][0]["servers"]["bench1"]["status"],
        "missing"
    );
    let missing = &report["samples"][0]["servers"]["bench1"];
    assert_eq!(missing["internal"], "WIiL");
    assert_eq!(missing["starting_seen"], true);
    assert_eq!(missing["late_terminal"], true);
    assert_eq!(missing["runtime"], "connected");
    assert_eq!(report["schema_version"], 2);
    assert!(!report.to_string().contains("private-thread"));
    assert!(!report.to_string().contains("secret"));
    assert!(report["complete_ms"].is_null());
    assert!(report["first_ready_ms"]["p50"].is_number());
    Ok(())
}

#[test]
fn python_control_requires_python() -> Result {
    let dir = tempfile::tempdir()?;
    let out = cli()
        .env("PATH", dir.path())
        .args(["mcp", "--fixture", "python"])
        .output()?;
    assert_eq!(out.status.code(), Some(1));
    assert!(String::from_utf8(out.stderr)?.contains("python3 required"));
    Ok(())
}
