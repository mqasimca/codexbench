"""Independent app-server reader. Stop at the first incomplete 13-second trial."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


async def trial(binary, root):
    fixture = json.dumps(str(Path("target/release/codexbench").resolve(strict=True)))
    names = {f"bench{i}" for i in range(25)}
    config = ["[features]", "plugins=false", "[analytics]", "enabled=false", "[feedback]", "enabled=false"]
    for i in range(25):
        name = f"bench{i}"
        trace = root / name
        trace.touch()
        config.extend([f"[mcp_servers.{name}]", f"command={fixture}",
                       f"env={{CODEXBENCH_COUNTER={json.dumps(str(trace))}}}",
                       'args=["fixture","0"]', "startup_timeout_sec=5"])
    (root / "config.toml").write_text("\n".join(config))
    env = dict(PATH=os.environ["PATH"], HOME=str(root), CODEX_HOME=str(root),
               CODEX_APP_SERVER_DISABLE_MANAGED_CONFIG="1")
    now = asyncio.get_running_loop().time
    start = now()
    proc = await asyncio.create_subprocess_exec(
        binary, "app-server", cwd=root, env=env, stdin=-1, stdout=-1,
        stderr=subprocess.DEVNULL, limit=2**22)

    def send(method, params, request=None):
        msg = dict(method=method, params=params)
        if request is not None:
            msg["id"] = request
        proc.stdin.write(json.dumps(msg).encode() + b"\n")

    started, terminal = set(), set()
    thread = None
    try:
        send("initialize", dict(clientInfo=dict(name="codexbench", version="0.2.0"),
                                capabilities=dict(experimentalApi=True)), 1)
        while True:
            try:
                line = await asyncio.wait_for(proc.stdout.readline(), max(0, start+13-now()))
            except asyncio.TimeoutError:
                break
            msg = json.loads(line)
            if "error" in msg:
                raise RuntimeError("app-server request failed")
            if msg.get("id") == 1:
                send("initialized", {})
                send("thread/start", dict(ephemeral=True, approvalPolicy="never", sandbox="read-only"), 2)
            elif msg.get("id") == 2:
                thread = msg["result"]["thread"]["id"]
            elif msg.get("method") == "mcpServer/startupStatus/updated":
                update = msg["params"]
                if update["name"] in names:
                    if update["status"] == "starting":
                        started.add(update["name"])
                    elif update["status"] in ("ready", "failed", "cancelled"):
                        terminal.add(update["name"])
            if thread and terminal == names:
                return {}
        if not thread:
            raise RuntimeError("no thread")
        missing = {n: dict(stages=(root/n).read_text(), starting_seen=n in started,
                           late_terminal=False) for n in sorted(names - terminal)}
        send("mcpServerStatus/list", dict(threadId=thread, limit=100), 3)
        async with asyncio.timeout(5):
            while True:
                msg = json.loads(await proc.stdout.readline())
                if msg.get("id") == 3:
                    for row in msg["result"]["data"]:
                        if row["name"] in missing:
                            missing[row["name"]]["runtime"] = row.get("runtimeStatus")
                    return missing
                if msg.get("method") == "mcpServer/startupStatus/updated":
                    p = msg["params"]
                    if p["name"] in missing and p["status"] in ("ready", "failed", "cancelled"):
                        missing[p["name"]]["late_terminal"] = True
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.communicate(), 2)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()


async def main(binary):
    version = subprocess.check_output([binary, "--version"], text=True).split()[-1]
    for attempt in range(1, 101):
        with tempfile.TemporaryDirectory() as tmp:
            missing = await trial(binary, Path(tmp))
        if missing:
            break
    print(json.dumps(dict(codex=version, attempts=attempt, missing=missing)))


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]).resolve(strict=True)))
