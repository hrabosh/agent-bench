"""One-shot PHP generation with local Ollama. Same Docker judge as bench.py."""

import argparse
import http.client
import json
import re
import statistics
import time
import uuid

import bench

MODELS = {
    "4b": "qwen35-bench-8k:latest",
    "7b": "qwen2.5-coder:7b",
    "14b": "qwen2.5-coder:14b",
    "27b": "hf.co/bottlecapai/ThinkingCap-Qwen3.6-27B-GGUF:Q4_K_M",
}
ROOT = bench.ROOT


def api(endpoint, data=None, timeout=15):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        conn.request(
            "GET" if data is None else "POST",
            "/api/" + endpoint,
            None if data is None else json.dumps(data),
            {"Content-Type": "application/json"},
        )
        resp = conn.getresponse()
        raw = resp.read(4_000_000)
        if resp.status != 200:
            raise OSError(f"{endpoint}: HTTP {resp.status} {raw[:500]!r}")
        result = json.loads(raw)
        if "error" in result:
            raise OSError(result["error"])
        return result
    finally:
        conn.close()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def prompt(task):
    src = ROOT / "tasks" / task
    start = src / "start.php"
    initial = (
        start.read_text() if start.exists() else "<?php\ndeclare(strict_types=1);\n"
    )
    return (
        "Return the complete solution.php only. PHP 8.3, global namespace. "
        "Begin with <?php followed by declare(strict_types=1);. No dependencies, "
        "no output, no markdown or explanations. The harness writes and tests the file.\n"
        + (src / "task.md").read_text()
        + "\nInitial solution.php:\n"
        + initial
        + "\nPublic smoke.php (do not include it):\n"
        + (src / "smoke.php").read_text()
    )


def extract(text):
    text = text.strip()
    match = re.fullmatch(r"```(?:php)?\s*\n(.*?)\n```", text, re.IGNORECASE | re.DOTALL)
    if match:
        text = match[1].strip()
    if not text.startswith("<?php") or "```" in text or len(text.encode()) > 100000:
        return None
    return (text + "\n").encode()


def generate(row, folder, args, image):
    task = row["task"]
    body = {
        "model": row["model"],
        "stream": False,
        "keep_alive": "10m",
        "messages": [{"role": "user", "content": prompt(task)}],
        "options": {
            "temperature": 0,
            "num_ctx": args.context,
            "num_predict": args.tokens,
        },
    }
    if args.think != "default" and "thinking" in row["capabilities"]:
        body["think"] = args.think == "on"
    save(folder / "request.json", body)
    start = time.monotonic()
    try:
        result = api("chat", body, args.timeout)
    finally:
        row["seconds"] = round(time.monotonic() - start, 3)
    for k in [
        "eval_count",
        "eval_duration",
        "prompt_eval_count",
        "prompt_eval_duration",
        "load_duration",
        "done_reason",
    ]:
        row[k] = result.get(k)
    if row["eval_duration"] and row["eval_count"]:
        row["tokens_s"] = round(row["eval_count"] * 1e9 / row["eval_duration"], 2)
    row["load_s"] = round((row["load_duration"] or 0) / 1e9, 3)
    answer = result["message"]["content"]
    (folder / "answer.txt").write_text(answer)
    code = extract(answer)
    if code:
        (folder / "solution.php").write_bytes(code)
    loaded = next(
        (m for m in api("ps")["models"] if m.get("digest") == row["digest"]), {}
    )
    for k in ("context_length", "size", "size_vram"):
        row[k] = loaded.get(k)
    if not result.get("done"):
        return "infra", "incomplete API response"
    if row["done_reason"] == "length":
        return "length", "output limit"
    if not code:
        return "format", "missing standalone PHP file"
    status, log = bench.grade(task, code, image)
    (folder / "judge.log").write_text(log)
    return status, log[-400:] if status != "pass" else ""


def report(rows, dest):
    lines = [
        "|Model|Task|Run|Status|Seconds|Load s|Tokens/s|Context|VRAM MiB|",
        "|---|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        vram = r.get("size_vram")
        fields = [
            r["key"],
            r["task"],
            r["run"],
            r["status"],
            r.get("seconds"),
            r.get("load_s"),
            r.get("tokens_s"),
            r.get("context_length"),
            round(vram / 1048576) if vram is not None else None,
        ]
        lines.append("|" + "|".join("-" if x is None else str(x) for x in fields) + "|")
    lines += [
        "",
        "|Model|Pass / attempted|Infra|Median response s|",
        "|---|---:|---:|---:|",
    ]
    for key in dict.fromkeys(r["key"] for r in rows):
        group = [r for r in rows if r["key"] == key]
        statuses = [r["status"] for r in group]
        times = [r["seconds"] for r in group if r["status"] not in ("infra", "timeout")]
        med = round(statistics.median(times), 2) if times else "-"
        lines.append(
            f"|{key}|{statuses.count('pass')} / {len(group)}|{statuses.count('infra')}|{med}|"
        )
    (dest / "report.md").write_text("\n".join(lines) + "\n")
    save(dest / "results.json", rows)


def run(args):
    tags = {m["name"]: m for m in api("tags")["models"]}
    selected = {k: MODELS[k] for k in args.models}
    for model in selected.values():
        if (
            model not in tags
            or tags[model].get("remote_host")
            or tags[model].get("remote_model")
        ):
            raise SystemExit(
                f"Expected locally installed model: {model}. Check ollama.exe list"
            )
    image = bench.output(
        "docker", "image", "inspect", "--format", "{{.Id}}", bench.IMAGE
    )
    if bench.output("git", "status", "--porcelain", cwd=ROOT):
        raise SystemExit("Use a clean checkout")
    dest = (
        ROOT
        / "runs"
        / ("local-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    )
    dest.mkdir(parents=True)
    print(dest, flush=True)
    save(
        dest / "settings.json",
        {
            "args": vars(args),
            "image": image,
            "models": selected,
            "ollama": api("version"),
            "revision": bench.output("git", "rev-parse", "HEAD", cwd=ROOT),
        },
    )
    rows = []
    for key, model in selected.items():
        try:
            for i in range(1, args.repeats + 1):
                for task in args.tasks:
                    name = f"{key}-{task}-{i}"
                    folder = dest / name
                    folder.mkdir()
                    row = {
                        "key": key,
                        "model": model,
                        "digest": tags[model]["digest"],
                        "task": task,
                        "run": i,
                    }
                    print(name, flush=True)
                    try:
                        meta = api("show", {"model": model}, 60)
                        if meta.get("remote_host") or meta.get("remote_model"):
                            raise OSError("Remote model refused")
                        row["capabilities"] = meta.get("capabilities", [])
                        row["status"], row["detail"] = generate(
                            row, folder, args, image
                        )
                    except TimeoutError:
                        row.update(status="timeout", detail="Ollama timeout")
                    except (
                        OSError,
                        ValueError,
                        KeyError,
                        http.client.HTTPException,
                    ) as exc:
                        row.update(status="infra", detail=str(exc))
                    save(folder / "result.json", row)
                    rows.append(row)
                    report(rows, dest)
                    print(
                        row["status"],
                        row.get("seconds"),
                        row["detail"][:180],
                        flush=True,
                    )
                    if row.get("context_length") != args.context:
                        print(
                            "WARNING: actual context not confirmed, inspect result.json"
                        )
                    if row["status"] in ("timeout", "infra"):
                        raise SystemExit("Stopped. See " + str(folder / "result.json"))
        finally:
            try:
                api("generate", {"model": model, "keep_alive": 0, "stream": False}, 30)
            except (OSError, ValueError, http.client.HTTPException) as exc:
                print("Unload warning:", exc)
    print((dest / "report.md").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", choices=MODELS, nargs="+", default=list(MODELS))
    parser.add_argument("--tasks", choices=bench.TASKS, nargs="+", default=["event"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--context", type=int, default=8192)
    parser.add_argument("--tokens", type=int, default=3072)
    parser.add_argument("--think", choices=["default", "off", "on"], default="off")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    if (
        min(args.context, args.tokens, args.repeats, args.timeout) < 1
        or args.tokens >= args.context
    ):
        parser.error("Positive limits required, tokens must be below context")
    if len(set(args.tasks)) != len(args.tasks) or len(set(args.models)) != len(
        args.models
    ):
        parser.error("Use --repeats for repetitions")
    run(args)


if __name__ == "__main__":
    main()
