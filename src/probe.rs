use crate::{Sample, Server, Settings};
use anyhow::{Context, Result, bail, ensure};
use nix::{
    sys::signal::{Signal, killpg},
    unistd::Pid,
};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    io::{BufRead, BufReader, Write},
    os::unix::process::CommandExt,
    process::{Child, Command, Stdio},
    sync::mpsc,
    thread,
    time::{Duration, Instant},
};

struct Session(Child);
impl Drop for Session {
    fn drop(&mut self) {
        // Close stdin for normal shutdown, then reap any stuck process group.
        drop(self.0.stdin.take());
        let pid = Pid::from_raw(self.0.id() as i32);
        for _ in 0..20 {
            if matches!(self.0.try_wait(), Ok(Some(_))) {
                return;
            }
            thread::sleep(Duration::from_millis(10));
        }
        let _ = killpg(pid, Signal::SIGKILL);
        let _ = self.0.wait();
    }
}

pub fn run(opts: &Settings) -> Result<Sample> {
    let home = tempfile::tempdir()?;
    let (bin, args) = match opts.fixture {
        crate::Fixture::Rust => (std::env::current_exe()?, vec!["fixture".to_owned()]),
        crate::Fixture::Python => {
            let script = home.path().join("control.py");
            std::fs::write(&script, include_bytes!("fixture.py"))?;
            let python = std::env::split_paths(&std::env::var_os("PATH").context("missing PATH")?)
                .map(|p| p.join("python3"))
                .find(|p| p.is_absolute() && p.is_file())
                .context("python3 required for Python fixture")?;
            (
                python,
                vec![
                    "-I".into(),
                    "-S".into(),
                    script.to_str().context("non-UTF8 script path")?.to_owned(),
                ],
            )
        }
    };
    let bin = serde_json::to_string(bin.to_str().context("non-UTF8 executable path")?)?;
    let mut config = String::from(
        "[features]\nplugins=false\n[analytics]\nenabled=false\n[feedback]\nenabled=false\n",
    );
    let trace = home.path().join("internal");
    if opts.internal_trace {
        std::fs::create_dir(&trace)?;
    }
    let mut servers = BTreeMap::new();
    for i in 0..opts.servers {
        let delay = if i == 0 { opts.delay_ms } else { 0 };
        let mut command_args = args.clone();
        command_args.push(delay.to_string());
        let command_args = serde_json::to_string(&command_args)?;
        let name = format!("bench{i}");
        if opts.internal_trace {
            std::fs::write(trace.join(&name), "")?;
        }
        let counter = home.path().join(&name);
        std::fs::write(&counter, "")?;
        let counter = serde_json::to_string(&counter)?;
        servers.insert(
            name.clone(),
            Server {
                launches: 0,
                stages: String::new(),
                internal: None,
                runtime: None,
                starting_seen: false,
                late_terminal: false,
                status: "missing".into(),
                observed_ms: None,
                duration_ms: None,
            },
        );
        config += &format!(
            "[mcp_servers.{name}]\ncommand={bin}\nenv={{CODEXBENCH_COUNTER={counter}}}\nargs={command_args}\nstartup_timeout_sec={}\n",
            opts.timeout_sec
        );
    }
    std::fs::write(home.path().join("config.toml"), config)?;
    let start = Instant::now();
    let mut session = Session(
        Command::new("codex")
            .arg("app-server")
            .current_dir(home.path())
            .env_clear()
            .env("PATH", std::env::var_os("PATH").context("missing PATH")?)
            .envs(opts.internal_trace.then_some(("CODEXBENCH_TRACE", &trace)))
            .env("HOME", home.path())
            .env("CODEX_HOME", home.path())
            .env("CODEX_APP_SERVER_DISABLE_MANAGED_CONFIG", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .process_group(0)
            .spawn()
            .context("cannot launch codex app-server")?,
    );
    let stdin = session.0.stdin.as_mut().context("missing stdin")?;
    let stdout = session.0.stdout.take().context("missing stdout")?;
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || {
        for line in BufReader::new(stdout).lines() {
            if tx.send((start.elapsed(), line)).is_err() {
                break;
            }
        }
    });
    writeln!(
        stdin,
        "{}",
        json!({"id":1,"method":"initialize","params":{"clientInfo":{"name":"codexbench","version":env!("CARGO_PKG_VERSION")},"capabilities":{"experimentalApi":true}}})
    )?;
    let deadline = opts
        .deadline_ms
        .map(Duration::from_millis)
        .unwrap_or(Duration::from_secs(opts.timeout_sec * 2 + 3));
    let mut thread_id = None;
    let mut thread_ms = None;
    let mut version: Option<String> = None;
    let mut late = None;
    let complete_ms = loop {
        let (elapsed, line) = match rx.recv_timeout(deadline.saturating_sub(start.elapsed())) {
            Ok(item) if item.0 <= deadline => item,
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                bail!("Codex exited before startup completed")
            }
            Ok((_, line)) => {
                late = Some(line?);
                break None;
            }
            Err(mpsc::RecvTimeoutError::Timeout) => break None,
        };
        let msg: Value = serde_json::from_str(&line?)?;
        ensure!(
            msg.get("error").is_none(),
            "Codex RPC error (code {})",
            msg["error"]["code"]
        );
        let ms = elapsed.as_millis() as u64;
        if msg["id"] == 1 {
            let agent = msg["result"]["userAgent"]
                .as_str()
                .context("missing userAgent")?;
            let v = agent
                .split_whitespace()
                .next()
                .and_then(|s| s.split_once('/'))
                .context("missing version")?
                .1;
            ensure!(
                v.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b".-+".contains(&b)),
                "unexpected version"
            );
            version = Some(v.to_string());
            writeln!(stdin, "{}", json!({"method":"initialized"}))?;
            writeln!(
                stdin,
                "{}",
                json!({"id":2,"method":"thread/start","params":{"ephemeral":true,"approvalPolicy":"never","sandbox":"read-only"}})
            )?;
        } else if msg["id"] == 2 {
            thread_ms = Some(ms);
            thread_id = msg["result"]["thread"]["id"].as_str().map(str::to_owned);
        } else if msg["method"] == "mcpServer/startupStatus/updated" {
            let p = &msg["params"];
            let Some(name) = p["name"].as_str() else {
                continue;
            };
            let Some(slot) = servers.get_mut(name) else {
                continue;
            };
            let status = match p["status"].as_str() {
                Some("starting") => {
                    slot.starting_seen = true;
                    continue;
                }
                Some(s @ ("ready" | "failed" | "cancelled")) => s,
                _ => bail!("unknown server state"),
            };
            if slot.observed_ms.is_none() {
                slot.status = status.to_owned();
                slot.observed_ms = Some(ms);
                slot.duration_ms = p["durationMs"].as_u64();
            }
        }
        if thread_ms.is_some() && servers.values().all(|s| s.observed_ms.is_some()) {
            break Some(ms);
        }
    };
    let mut sample = Sample {
        codex: version.context("Codex initialize deadline exceeded")?,
        thread_ms: thread_ms.context("thread/start deadline exceeded")?,
        complete_ms,
        servers,
    };
    // Freeze fixture evidence before the snapshot can trigger additional discovery.
    for (name, server) in &mut sample.servers {
        if opts.internal_trace {
            let stages = std::fs::read_to_string(trace.join(name))?;
            ensure!(
                stages.chars().all(|c| "WIiLlME".contains(c)),
                "unexpected internal trace"
            );
            server.internal = Some(stages);
        }
        server.stages = std::fs::read_to_string(home.path().join(name))?;
        server.launches = server.stages.matches('+').count() as u64;
    }
    if opts.internal_trace {
        ensure!(
            sample
                .servers
                .values()
                .any(|s| s.internal.as_ref().is_some_and(|trace| !trace.is_empty())),
            "no internal markers received. Use an instrumented Codex build for --internal-trace"
        );
    }
    if (complete_ms.is_none() || opts.snapshot)
        && let Some(id) = thread_id
    {
        if let Some(line) = late {
            observe_late(&mut sample, &serde_json::from_str(&line)?);
        }
        writeln!(
            stdin,
            "{}",
            json!({"id":3,"method":"mcpServerStatus/list","params":{"threadId":id,"limit":100}})
        )?;
        let end = Instant::now() + Duration::from_secs(3);
        while Instant::now() < end {
            let Ok((_, line)) = rx.recv_timeout(end.saturating_duration_since(Instant::now()))
            else {
                break;
            };
            let msg: Value = serde_json::from_str(&line?)?;
            if msg["id"] == 3 {
                if let Some(rows) = msg["result"]["data"].as_array() {
                    for row in rows {
                        if let Some(server) =
                            row["name"].as_str().and_then(|n| sample.servers.get_mut(n))
                        {
                            server.runtime = match row["runtimeStatus"].as_str() {
                                Some(
                                    s @ ("connected"
                                    | "failed"
                                    | "notStarted"
                                    | "starting"
                                    | "cancelled"
                                    | "authenticationRequired"
                                    | "disabled"),
                                ) => Some(s.to_owned()),
                                _ => Some("unknown".into()),
                            };
                        }
                    }
                }
                break;
            }
            observe_late(&mut sample, &msg);
        }
    }
    Ok(sample)
}

fn observe_late(sample: &mut Sample, msg: &Value) {
    let p = &msg["params"];
    if msg["method"] == "mcpServer/startupStatus/updated"
        && matches!(p["status"].as_str(), Some("failed" | "cancelled" | "ready"))
        && let Some(server) = p["name"].as_str().and_then(|n| sample.servers.get_mut(n))
        && server.observed_ms.is_none()
    {
        server.late_terminal = true;
    }
}
