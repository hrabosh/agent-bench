"""One-shot PHP benchmark for a running local llama.cpp server (not an agent)."""

import argparse
import http.client
import json
import time
import uuid

import bench
from local import extract, prompt, report, save


def api(port, endpoint, data=None, timeout=15, *, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        conn.request(
            "GET" if data is None else "POST",
            endpoint,
            None if data is None else json.dumps(data),
            headers,
        )
        response = conn.getresponse()
        raw = response.read(16_000_001)
        if response.status != 200:
            raise OSError(f"{endpoint}: HTTP {response.status}: {raw[:500]!r}")
        if len(raw) > 16_000_000:
            raise ValueError("API response too large")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("Expected an API response object")
        if result.get("error"):
            raise OSError(str(result["error"]))
        return result
    finally:
        conn.close()


def generate(row, folder, args, image, *, token=None):
    body = {
        "model": args.model,
        "messages": [{"role": "user", "content": prompt(row["task"])}],
        "temperature": args.temperature,
        "top_p": args.top_p,
        "top_k": args.top_k,
        "min_p": args.min_p,
        "presence_penalty": args.presence_penalty,
        "repeat_penalty": args.repeat_penalty,
        "seed": args.seed + row["run"] - 1,
        "max_tokens": args.tokens,
        "cache_prompt": False,
        "stream": False,
    }
    save(folder / "request.json", body)
    start = time.monotonic()
    try:
        kwargs = {"token": token} if token else {}
        result = api(args.port, "/v1/chat/completions", body, args.timeout, **kwargs)
    finally:
        row["seconds"] = round(time.monotonic() - start, 3)
    save(folder / "response.json", result)
    choice = result["choices"][0]
    message = choice["message"]
    rate = (result.get("timings") or {}).get("predicted_per_second")
    row.update(
        usage=result.get("usage"),
        timings=result.get("timings"),
        response_model=result.get("model"),
        done_reason=choice.get("finish_reason"),
        tokens_s=round(rate, 2) if rate is not None else None,
    )
    answer = message.get("content") or ""
    (folder / "answer.txt").write_text(answer)
    reasoning = message.get("reasoning_content")
    if isinstance(reasoning, str):
        (folder / "reasoning.txt").write_text(reasoning)
    code = extract(answer)
    if code:
        (folder / "solution.php").write_bytes(code)
    if row["done_reason"] == "length":
        return "length", "output limit"
    if row["done_reason"] != "stop":
        return "format", f"unexpected finish: {row['done_reason']}"
    if not code:
        return "format", "missing standalone PHP file"
    status, log = bench.grade(row["task"], code, image)
    (folder / "judge.log").write_text(log)
    return status, log[-400:] if status != "pass" else ""


def run(args):
    if bench.output("git", "status", "--porcelain", cwd=bench.ROOT):
        raise SystemExit("Use a clean checkout")
    image = bench.output("docker", "image", "inspect", "--format", "{{.Id}}", bench.IMAGE)
    api(args.port, "/health")
    models = api(args.port, "/v1/models")
    if args.model not in {model["id"] for model in models["data"]}:
        raise SystemExit("Model alias not found on server; check /v1/models")
    props = api(args.port, "/props")
    context = (props.get("default_generation_settings") or {}).get("n_ctx")
    if context is not None and context != args.context:
        raise SystemExit(f"Server context {context}, expected {args.context}")
    if context is None:
        print("WARNING: server context not confirmed", flush=True)
    if props.get("total_slots") not in (None, 1):
        raise SystemExit("Use a single server slot (-np 1)")
    dest = bench.ROOT / "runs" / (
        "llama-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    )
    dest.mkdir(parents=True)
    print(dest, flush=True)
    save(dest / "settings.json", {
        "backend": "llama.cpp",
        "args": vars(args),
        "image": image,
        "revision": bench.output("git", "rev-parse", "HEAD", cwd=bench.ROOT),
        "models": models,
        "server_properties": props,
    })
    rows = []
    for i in range(1, args.repeats + 1):
        for task in args.tasks:
            folder = dest / f"{task}-{i}"
            folder.mkdir()
            row = {
                "key": args.model,
                "model": args.model,
                "backend": "llama.cpp",
                "task": task,
                "run": i,
                "context_length": context,
            }
            print(folder.name, flush=True)
            try:
                row["status"], row["detail"] = generate(row, folder, args, image)
            except TimeoutError:
                row.update(status="timeout", detail="llama.cpp timeout")
            except (OSError, ValueError, KeyError, IndexError, TypeError,
                    http.client.HTTPException) as exc:
                row.update(status="infra", detail=str(exc))
            save(folder / "result.json", row)
            rows.append(row)
            report(rows, dest)
            print(row["status"], row.get("seconds"), row["detail"][:180], flush=True)
            if row["status"] in ("timeout", "infra"):
                raise SystemExit(f"Stopped. See {folder / 'result.json'}")
    print((dest / "report.md").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="ornith9b", help="Server alias")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--tasks", choices=bench.TASKS, nargs="+", default=bench.TASKS)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--context", type=int, default=8192, help="Expected server context")
    parser.add_argument("--tokens", type=int, default=4096, help="Total completion budget")
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--temperature", type=float, default=0.6)
    parser.add_argument("--top-p", type=float, default=0.95)
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--min-p", type=float, default=0.0)
    parser.add_argument("--presence-penalty", type=float, default=0.0)
    parser.add_argument("--repeat-penalty", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--note", default="", help="Record hardware/server launch settings")
    args = parser.parse_args()
    if (
        min(args.context, args.tokens, args.repeats, args.timeout) < 1
        or args.tokens >= args.context
        or not 1 <= args.port <= 65535
        or len(set(args.tasks)) != len(args.tasks)
    ):
        parser.error("Use positive limits, tokens < context, and unique tasks")
    run(args)


if __name__ == "__main__":
    main()
