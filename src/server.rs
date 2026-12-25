use anyhow::Result;
use serde_json::{Value, json};
use std::{
    io::{self, BufRead, Write},
    os::fd::AsFd,
    time::Duration,
};

pub fn serve(delay_ms: u64) -> Result<()> {
    if let Some(path) = std::env::var_os("CODEXBENCH_COUNTER") {
        std::fs::OpenOptions::new()
            .append(true)
            .open(path)?
            .write_all(b"+")?;
    }
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let msg: Value = serde_json::from_str(&line?)?;
        let Some(id) = msg.get("id") else { continue };
        let result = match msg["method"].as_str() {
            Some("initialize") => {
                if delay_ms > 0 {
                    // Codex can put stdio children in a separate process group.
                    // Exit immediately on pipe closure even during a long delay.
                    use nix::poll::{PollFd, PollFlags, PollTimeout, poll};
                    let input = io::stdin();
                    let mut fds = [PollFd::new(input.as_fd(), PollFlags::empty())];
                    if poll(
                        &mut fds,
                        PollTimeout::try_from(Duration::from_millis(delay_ms))?,
                    )? > 0
                    {
                        return Ok(());
                    }
                }
                json!({"protocolVersion":msg["params"]["protocolVersion"],"capabilities":{"tools":{}},"serverInfo":{"name":"fixture","version":"1.0.0"}})
            }
            Some("tools/list") => {
                json!({"tools":[{"name":"ping","description":"Synthetic health check","inputSchema":{"type":"object","properties":{}}}]})
            }
            Some("tools/call") => json!({"content":[{"type":"text","text":"pong"}]}),
            Some("ping") => json!({}),
            _ => {
                writeln!(
                    out,
                    "{}",
                    json!({"jsonrpc":"2.0","id":id,"error":{"code":-32601,"message":"Unknown method"}})
                )?;
                out.flush()?;
                continue;
            }
        };
        writeln!(out, "{}", json!({"jsonrpc":"2.0","id":id,"result":result}))?;
        out.flush()?;
    }
    Ok(())
}
