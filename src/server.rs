use anyhow::Result;
use serde_json::{Value, json};
use std::{
    io::{self, BufRead, Write},
    os::fd::AsFd,
    time::Duration,
};

pub fn serve(delay_ms: u64) -> Result<()> {
    let mut trace = std::env::var_os("CODEXBENCH_COUNTER")
        .map(|path| std::fs::OpenOptions::new().append(true).open(path))
        .transpose()?;
    let mut mark = |stage: u8| -> io::Result<()> {
        if let Some(file) = trace.as_mut() {
            file.write_all(&[stage])?;
        }
        Ok(())
    };
    mark(b'+')?;
    let mut out = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let msg: Value = serde_json::from_str(&line?)?;
        let method = msg["method"].as_str();
        match method {
            Some("server/discover") => mark(b'D')?,
            Some("initialize") => mark(b'I')?,
            Some("notifications/initialized") => mark(b'N')?,
            Some("tools/list") => mark(b'L')?,
            _ => {}
        }
        let Some(id) = msg.get("id") else { continue };
        let result = match method {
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
        match method {
            Some("initialize") => mark(b'i')?,
            Some("tools/list") => mark(b'l')?,
            _ => {}
        }
    }
    Ok(())
}
