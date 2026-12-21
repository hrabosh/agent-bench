"""Sequential, local-only MoE pilot for Debian WSL and llama.cpp."""
import argparse
import contextlib
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import selectors
import shutil
import signal
import socket
import subprocess as sp
import sys
import time
from types import SimpleNamespace

import bench
import llama
import local

ROOT = bench.ROOT
GIB = 1024**3
MODELS = {
    "gpt-oss-20b": dict(
        repo="ggml-org/gpt-oss-20b-GGUF",
        rev="41e8a94d15d62070b36cf4553a0250717ecf46b8",
        file="gpt-oss-20b-MXFP4.gguf", size=12109566624,
        sha="27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901",
        sample=(1.0, 1.0, 0, 1.0),
    ),
    "qwen3-coder-30b-a3b": dict(
        repo="unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
        rev="4877907cc6ba9d6451a834bedb6087cf706dbb33",
        file="Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf", size=18556689568,
        sha="fadc3e5f8d42bf7e894a785b05082e47daee4df26680389817e2093056f088ad",
        sample=(0.7, 0.8, 20, 1.05),
    ),
}


def log(*msg):
    print(time.strftime("%H:%M:%S"), *msg, flush=True)


def valid(path, spec):
    if not path.is_file() or path.stat().st_size != spec["size"]:
        return False
    log("Checking SHA-256", path.name)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for buf in iter(lambda: stream.read(4 * 1024**2), b""):
            digest.update(buf)
    return digest.hexdigest() == spec["sha"]


def download(directory, spec):
    path = directory / spec["file"]
    part = directory / (path.name + ".bench.part")
    if path.exists():
        if not valid(path, spec):
            raise ValueError(f"Existing file differs, left untouched: {path}")
        return path
    url = f"https://huggingface.co/{spec['repo']}/resolve/{spec['rev']}/{path.name}"
    for attempt in range(1, 5):
        offset = part.stat().st_size if part.exists() else 0
        if offset < spec["size"]:
            if shutil.disk_usage(directory).free < spec["size"] - offset + 10 * GIB:
                raise RuntimeError("Insufficient SSD space including 10 GiB reserve")
            log("Downloading", path.name, "attempt", attempt, "from byte", offset)
            code = sp.call(["curl", "-q", "-fSL", "--progress-bar" if sys.stderr.isatty() else "-sS",
                            "--proto", "=https",
                            "--connect-timeout", "30", "--speed-limit", "1024",
                            "--speed-time", "180", "--max-time", "7200",
                            "-C", "-", "-o", str(part), url])
            if code and code != 33:
                log("curl exit", code, "(partial file retained)")
                time.sleep(5 * attempt)
                continue
        if valid(part, spec):
            part.replace(path)
            return path
        if part.exists():
            log("Bad partial transfer, refreshing only the temporary file")
            part.unlink()
    raise RuntimeError(f"Download or checksum failed: {path}")


# The Windows power request belongs to this process only. No power plan changes.
KEEP_AWAKE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -Name Power -Namespace AgentBench -MemberDefinition '
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint flags);'
if ([AgentBench.Power]::SetThreadExecutionState([uint32]2147483649) -eq 0) { exit 1 }
try {
  [Console]::WriteLine('AWAKE')
  [Console]::Out.Flush()
  [void][Console]::ReadLine()
} finally {
  [void][AgentBench.Power]::SetThreadExecutionState([uint32]2147483648)
}
"""


@contextlib.contextmanager
def awake(enabled):
    if not enabled:
        yield
        return
    with sp.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", KEEP_AWAKE],
                  cwd="/mnt/c", stdin=sp.PIPE, stdout=sp.PIPE) as ps:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(ps.stdout, selectors.EVENT_READ)
                if not selector.select(25) or ps.stdout.readline().strip() != b"AWAKE":
                    raise RuntimeError("Cannot inhibit sleep. Disable idle sleep manually and omit --awake.")
            log("Windows idle sleep guard active")
            yield
        finally:
            ps.stdin.close()
            try:
                ps.wait(5)
            except sp.TimeoutExpired:
                ps.kill()


@contextlib.contextmanager
def server(binary, model, path, output, timeout):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    key = secrets.token_hex(24)
    flags = ["-m", str(path), "-ngl", "0", "-t", "6", "-b", "256", "-ub", "128",
             "-c", "8192", "-np", "1", "--jinja", "--no-webui", "--alias", model,
             "--host", "127.0.0.1", "--port", str(port)]
    if model == "gpt-oss-20b":
        flags += ["--reasoning-effort", "medium"]
    local.save(output / "launch.json", [str(binary), *flags])
    start = time.monotonic()
    env = dict(os.environ, LLAMA_API_KEY=key)
    with (output / "server.log").open("a") as out, sp.Popen(
        [str(binary), *flags], stdin=sp.DEVNULL, stdout=out, stderr=sp.STDOUT, env=env
    ) as proc:
        try:
            while True:
                if proc.poll() is not None:
                    raise RuntimeError(f"Server exited ({proc.returncode}), see {output}/server.log")
                if time.monotonic() - start > timeout:
                    raise RuntimeError("Model load timeout")
                try:
                    if llama.api(port, "/health", timeout=4, token=key).get("status") == "ok":
                        break
                except (OSError, http.client.HTTPException):
                    pass
                time.sleep(2)
            models = llama.api(port, "/v1/models", token=key)
            if model not in [m["id"] for m in models["data"]]:
                raise RuntimeError("Wrong server model")
            props = llama.api(port, "/props", token=key)
            ctx = (props.get("default_generation_settings") or {}).get("n_ctx")
            if ctx not in (8192, None) or props.get("total_slots") not in (1, None):
                raise RuntimeError("Unexpected server context or parallelism")
            elapsed = round(time.monotonic() - start, 2)
            local.save(output / "server.json", dict(startup_s=elapsed, context=ctx,
                       build=props.get("build_info"), model=models["data"][0]["id"]))
            log(model, "ready in", elapsed, "s, reported context", ctx)
            yield port, key, ctx
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(15)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def diagnose(folder, task, image):
    # Secondary metric only. Keep the primary result and unmodified answer.
    answer = (folder / "answer.txt").read_text()
    if answer.count("<?php") != 1:
        return "-"
    code = local.extract(answer[answer.index("<?php"):])
    if not code:
        return "-"
    (folder / "extracted.php").write_bytes(code)
    status, detail = bench.grade(task, code, image)
    (folder / "extracted.log").write_text(detail)
    return status


def summary(dest, rows):
    lines = ["| Model | Task | Status | Prefix removed | Seconds | Tokens/s |",
             "|---|---|---|---|---:|---:|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(k) if row.get(k) is not None else "-")
            for k in ("model", "task", "status", "extracted", "seconds", "tokens_s")) + " |")
    for model in MODELS:
        group = [row for row in rows if row["model"] == model]
        score = sum(r["status"] == "pass" for r in group)
        infra = sum(r["status"] in ("infra", "skipped") for r in group)
        seconds = sum(r.get("seconds", 0) for r in group)
        lines.append(f"\n{model} — {score} pass, {len(group)}/{len(bench.TASKS)} recorded, "
                     f"{infra} infra/skipped, {seconds:.1f} s requests")
    (dest / "report.md").write_text("\n".join(lines) + "\n")
    local.save(dest / "results.json", rows)


def run_model(name, spec, opts, image, dest, rows):
    output = dest / name
    output.mkdir()
    temp, p, k, repeat = spec["sample"]
    args = SimpleNamespace(model=name, temperature=temp, top_p=p, top_k=k, min_p=0,
                           presence_penalty=0, repeat_penalty=repeat, seed=42,
                           tokens=4096, timeout=opts.timeout)
    with contextlib.ExitStack() as stack:
        path = download(opts.models_dir, spec)
        conn = None
        for task in bench.TASKS:
            if conn is None:
                conn = stack.enter_context(server(opts.server, name, path, output, 900))
            args.port, key, ctx = conn
            folder = output / task
            folder.mkdir()
            row = dict(model=name, task=task, run=1, context_length=ctx)
            log(name, task)
            try:
                row["status"], row["detail"] = llama.generate(row, folder, args, image, token=key)
                if row["status"] == "format" and row.get("done_reason") == "stop":
                    row["extracted"] = diagnose(folder, task, image)
            except TimeoutError:
                row.update(status="timeout", detail="Request timeout")
            except Exception as exc:
                row.update(status="infra", detail=repr(exc))
            rows.append(row)
            local.save(folder / "result.json", row)
            summary(dest, rows)
            log(name, task, row["status"], row.get("seconds"), row["detail"][:200])
            if row["status"] in ("infra", "timeout"):
                stack.close()
                conn = None


def run(opts, dest, image):
    rows = []
    for name, spec in MODELS.items():
        try:
            run_model(name, spec, opts, image, dest, rows)
        except Exception as exc:
            log(name, "incomplete:", repr(exc))
            for task in bench.TASKS:
                if not any(r["model"] == name and r["task"] == task for r in rows):
                    rows.append(dict(model=name, task=task, status="skipped", detail=repr(exc)))
            summary(dest, rows)
    print((dest / "report.md").read_text())
    return int(any(r["status"] in ("infra", "skipped", "timeout") for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models-dir", type=Path, default=Path("/mnt/c/LLM-models"))
    parser.add_argument("--server", type=Path, default=Path.home() /
                        ".local/opt/llama.cpp-b13504/llama-b13504/llama-server")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--awake", action="store_true", help="Request Windows stay awake for this run")
    opts = parser.parse_args()
    if opts.timeout < 1:
        parser.error("timeout must be positive")
    os.umask(0o077)
    runs = ROOT / "runs"
    runs.mkdir(exist_ok=True)
    opts.models_dir.mkdir(parents=True, exist_ok=True)
    with (runs / ".overnight.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another overnight benchmark is running")
        for binary in ("docker", "curl", str(opts.server)):
            if not shutil.which(binary):
                raise SystemExit(f"Missing executable: {binary}")
        if bench.output("git", "status", "--porcelain", cwd=ROOT):
            raise SystemExit("Use a clean checkout")
        if sp.call(["docker", "info"], stdout=sp.DEVNULL):
            raise SystemExit("Start Docker Desktop (Debian WSL integration)")
        inspect = ["docker", "image", "inspect", "--format", "{{.Id}}", bench.IMAGE]
        if sp.call(inspect, stdout=sp.DEVNULL, stderr=sp.DEVNULL):
            sp.run(["docker", "pull", bench.IMAGE], check=True, timeout=900)
        image = bench.output(*inspect)
        if not image.startswith("sha256:"):
            raise SystemExit("Missing Docker image ID")
        status, detail = bench.grade("event", (ROOT/"tasks/event/reference.php").read_bytes(), image)
        if status != "pass":
            raise SystemExit("Docker preflight failed: " + detail)
        log("Docker OK. Free SSD GiB:", round(shutil.disk_usage(opts.models_dir).free / GIB, 1))
        dest = runs / ("night-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3))
        dest.mkdir()
        log(dest)
        local.save(dest/"settings.json", dict(image=image, revision=bench.output(
            "git", "rev-parse", "HEAD", cwd=ROOT), models=MODELS, timeout=opts.timeout))
        if opts.awake and not shutil.which("powershell.exe"):
            raise SystemExit("No powershell.exe. Disable idle sleep manually and omit --awake.")
        with awake(opts.awake):
            status = run(opts, dest, image)
        log("Report:", dest / "report.md")
        return status


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    sys.exit(main())
