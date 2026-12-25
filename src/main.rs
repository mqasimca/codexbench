mod probe;
mod server;
use anyhow::Result;
use clap::{Args, Parser, Subcommand};
use serde::Serialize;
use std::{collections::BTreeMap, process::ExitCode};

#[derive(Parser)]
#[command(version, about)]
struct Cli {
    #[command(subcommand)]
    command: Action,
}
#[derive(Subcommand)]
enum Action {
    /// Measure startup in fresh Codex homes without submitting a prompt
    Mcp(Settings),
    #[command(hide = true)]
    Fixture { delay_ms: u64 },
}
#[derive(Clone, Copy, clap::ValueEnum, Serialize)]
#[serde(rename_all = "lowercase")]
enum Fixture {
    Rust,
    Python,
}

#[derive(Args, Serialize)]
struct Settings {
    /// Synthetic stdio implementation. Python requires python3 on PATH.
    #[arg(long, value_enum, default_value = "rust")]
    fixture: Fixture,
    #[arg(long,default_value_t=5,value_parser=clap::value_parser!(u32).range(1..=50))]
    servers: u32,
    #[arg(long,default_value_t=3,value_parser=clap::value_parser!(u32).range(1..=1000))]
    iterations: u32,
    /// Delay bench0's initialize response only
    #[arg(long,default_value_t=0,value_parser=clap::value_parser!(u64).range(0..=60000))]
    delay_ms: u64,
    #[arg(long,default_value_t=5,value_parser=clap::value_parser!(u64).range(1..=60))]
    timeout_sec: u64,
    /// Collect optional markers from a locally instrumented Codex build
    #[arg(long)]
    internal_trace: bool,
    /// Also query thread runtime status after fully observed runs
    #[arg(long)]
    snapshot: bool,
    /// Override the observer deadline independently of the MCP timeout
    #[arg(long,value_parser=clap::value_parser!(u64).range(500..=180000))]
    deadline_ms: Option<u64>,
    #[arg(long)]
    #[serde(skip)]
    json: bool,
}
#[derive(Serialize)]
struct Server {
    launches: u64,
    stages: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    internal: Option<String>,
    starting_seen: bool,
    runtime: Option<String>,
    late_terminal: bool,
    status: String,
    observed_ms: Option<u64>,
    duration_ms: Option<u64>,
}
#[derive(Serialize)]
struct Sample {
    codex: String,
    thread_ms: u64,
    complete_ms: Option<u64>,
    servers: BTreeMap<String, Server>,
}
#[derive(Serialize, Debug, PartialEq)]
struct Stats {
    p50: u64,
    p95: u64,
    p99: u64,
}
fn stats(mut values: Vec<u64>) -> Option<Stats> {
    if values.is_empty() {
        return None;
    }
    values.sort_unstable();
    let rank = |p: usize| values[(values.len() * p).div_ceil(100) - 1];
    Some(Stats {
        p50: rank(50),
        p95: rank(95),
        p99: rank(99),
    })
}
#[derive(Serialize)]
struct Report {
    schema_version: u8,
    os: &'static str,
    arch: &'static str,
    settings: Settings,
    unsuccessful_servers: usize,
    complete_ms: Option<Stats>,
    first_ready_ms: Option<Stats>,
    samples: Vec<Sample>,
}
fn main() -> Result<ExitCode> {
    let opts = match Cli::parse().command {
        Action::Fixture { delay_ms } => {
            server::serve(delay_ms)?;
            return Ok(ExitCode::SUCCESS);
        }
        Action::Mcp(opts) => opts,
    };
    let samples = (0..opts.iterations)
        .map(|_| probe::run(&opts))
        .collect::<Result<Vec<_>>>()?;
    let unsuccessful_servers = samples
        .iter()
        .flat_map(|s| s.servers.values())
        .filter(|s| s.status != "ready")
        .count();
    let report = Report {
        schema_version: 2,
        os: std::env::consts::OS,
        arch: std::env::consts::ARCH,
        complete_ms: stats(samples.iter().filter_map(|s| s.complete_ms).collect()),
        first_ready_ms: stats(
            samples
                .iter()
                .filter_map(|s| {
                    s.servers
                        .values()
                        .filter(|v| v.status == "ready")
                        .filter_map(|v| v.observed_ms)
                        .min()
                })
                .collect(),
        ),
        settings: opts,
        unsuccessful_servers,
        samples,
    };
    if report.settings.json {
        println!("{}", serde_json::to_string_pretty(&report)?)
    } else {
        for (i, s) in report.samples.iter().enumerate() {
            println!(
                "Run {} | Codex {} | thread {} ms | complete {} | {}/{} ready",
                i + 1,
                s.codex,
                s.thread_ms,
                s.complete_ms
                    .map_or_else(|| "incomplete".to_owned(), |v| format!("{v} ms")),
                s.servers.values().filter(|v| v.status == "ready").count(),
                report.settings.servers
            );
            for (name, server) in &s.servers {
                if server.status != "ready" {
                    println!(
                        "  {name} {} | stages {} | runtime {} | late terminal {}",
                        server.status,
                        server.stages,
                        server.runtime.as_deref().unwrap_or("unavailable"),
                        server.late_terminal
                    );
                }
            }
        }
        for (name, summary) in [
            ("First ready", report.first_ready_ms),
            ("Complete", report.complete_ms),
        ] {
            if let Some(s) = summary {
                println!("{name} (ms)  p50 {}  p95 {}  p99 {}", s.p50, s.p95, s.p99)
            }
        }
    }
    Ok(if unsuccessful_servers == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(2)
    })
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn nearest_rank() {
        assert_eq!(stats(vec![]), None);
        assert_eq!(
            stats((1..=100).rev().collect()),
            Some(Stats {
                p50: 50,
                p95: 95,
                p99: 99
            })
        );
        assert_eq!(
            stats(vec![7]),
            Some(Stats {
                p50: 7,
                p95: 7,
                p99: 7
            })
        );
    }
}
