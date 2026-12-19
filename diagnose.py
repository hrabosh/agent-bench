"""Read-only summary of one bench.py attempt. Never executes model output."""

import json
import sys
from pathlib import Path


def summarize(folder):
    result = json.loads((folder / "result.json").read_text())
    print(result["model"], result["status"], result.get("reason", ""))
    status = (folder / "status.txt").read_text().strip()
    print("Git:", status or "unchanged")
    print("Judge log:", (folder / "judge.log").exists())
    for line in (folder / "events.jsonl").read_bytes().splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") in ("error", "turn.failed"):
            print("CLI error:", str(event.get("message") or event.get("error"))[:350])
        if event.get("type") != "item.completed":
            continue
        item = event.get("item", {})
        kind = item.get("type")
        if kind == "agent_message":
            msg = item.get("text", "")
            print("Message chars:", len(msg), "PHP marker:", "<?php" in msg)
        elif kind == "command_execution":
            print(
                "Command:",
                repr(item.get("command", "")[:120]),
                "exit:",
                item.get("exit_code"),
            )
        elif kind == "error":
            print("Warning/error:", repr(item.get("message", "")[:300]))
        elif kind in ("file_change", "tool_call", "mcp_tool_call"):
            print(kind, item.get("tool", ""), item.get("status", ""))
    if (folder / "ollama.txt").exists():
        print((folder / "ollama.txt").read_text())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 diagnose.py runs/<run>/1-event-qwen")
    summarize(Path(sys.argv[1]))
