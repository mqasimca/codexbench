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
    let bin = std::env::current_exe()?;
    let bin = serde_json::to_string(bin.to_str().context("non-UTF8 executable path")?)?;
    let mut config = String::from(
        "[features]\nplugins=false\n[analytics]\nenabled=false\n[feedback]\nenabled=false\n",
    );
    let mut servers = BTreeMap::new();
    for i in 0..opts.servers {
        let delay = if i == 0 { opts.delay_ms } else { 0 };
        let name = format!("bench{i}");
        let counter = home.path().join(&name);
        std::fs::write(&counter, "")?;
        let counter = serde_json::to_string(&counter)?;
        servers.insert(name.clone(), None);
        config += &format!(
            "[mcp_servers.{name}]\ncommand={bin}\nenv={{CODEXBENCH_COUNTER={counter}}}\nargs=[\"fixture\",\"{delay}\"]\nstartup_timeout_sec={}\n",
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
    let deadline = Duration::from_secs(opts.timeout_sec * 2 + 3);
    let mut thread_ms = None;
    let mut version: Option<String> = None;
    loop {
        let (elapsed, line) = match rx.recv_timeout(deadline.saturating_sub(start.elapsed())) {
            Ok(item) if item.0 <= deadline => item,
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                bail!("Codex exited before startup completed")
            }
            _ => {
                let mut results = BTreeMap::new();
                for (name, state) in servers {
                    let launches = std::fs::metadata(home.path().join(&name))?.len();
                    results.insert(
                        name,
                        state.unwrap_or(Server {
                            status: "missing".into(),
                            launches,
                            observed_ms: None,
                            duration_ms: None,
                        }),
                    );
                }
                return Ok(Sample {
                    codex: version.context("Codex initialize deadline exceeded")?,
                    thread_ms: thread_ms.context("thread/start deadline exceeded")?,
                    complete_ms: None,
                    servers: results,
                });
            }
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
        } else if msg["method"] == "mcpServer/startupStatus/updated" {
            let p = &msg["params"];
            let Some(name) = p["name"].as_str() else {
                continue;
            };
            let Some(slot) = servers.get_mut(name) else {
                continue;
            };
            let status = match p["status"].as_str() {
                Some("starting") => continue,
                Some(s @ ("ready" | "failed" | "cancelled")) => s,
                _ => bail!("unknown server state"),
            };
            slot.get_or_insert(Server {
                status: status.to_owned(),
                launches: std::fs::metadata(home.path().join(name))?.len(),
                observed_ms: Some(ms),
                duration_ms: p["durationMs"].as_u64(),
            });
        }
        if let Some(thread_ms) = thread_ms
            && servers.values().all(Option::is_some)
        {
            return Ok(Sample {
                codex: version.context("missing handshake")?,
                thread_ms,
                complete_ms: Some(ms),
                servers: servers
                    .into_iter()
                    .filter_map(|(k, v)| Some((k, v?)))
                    .collect(),
            });
        }
    }
}
