"""Synthetic MCP server for the Python control group. No Rust dependencies."""
import json
import os
import select
import sys

delay = int(sys.argv[1]) / 1000
trace = open(os.environ["CODEXBENCH_COUNTER"], "ab", buffering=0)
trace.write(b"+")
for line in sys.stdin.buffer:
    message = json.loads(line)
    method = message.get("method")
    if method == "notifications/initialized":
        trace.write(b"N")
    if "id" not in message:
        continue
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    after = b""
    if method == "initialize":
        trace.write(b"I")
        if delay:
            pipe = select.poll()
            pipe.register(sys.stdin, select.POLLHUP | select.POLLERR)
            if pipe.poll(round(delay * 1000)):
                break
        reply["result"] = {
            "protocolVersion": message["params"]["protocolVersion"],
            "serverInfo": {"name": "control", "version": "1.0.0"},
            "capabilities": {"tools": {}},
        }
        after = b"i"
    elif method == "tools/list":
        trace.write(b"L")
        reply["result"] = {"tools": [{"name": "ping", "description": "Synthetic health check",
                                      "inputSchema": {"type": "object", "properties": {}}}]}
        after = b"l"
    elif method == "tools/call":
        reply["result"] = {"content": [{"type": "text", "text": "pong"}]}
    elif method == "ping":
        reply["result"] = {}
    else:
        if method == "server/discover":
            trace.write(b"D")
        reply["error"] = {"code": -32601, "message": "Method not found"}
    print(json.dumps(reply), flush=True)
    if after:
        trace.write(after)
