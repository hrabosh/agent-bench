"""Reproducible PHP agent pilot. Linux / WSL2, Python 3.10+."""

import argparse
import json
import os
import shutil
import signal
import subprocess as sp
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASKS = ["event", "money", "retry", "report", "webhook"]
IMAGE = "php:8.3-cli"
OLLAMA = (
    "ollama.exe"
    if not shutil.which("ollama") and shutil.which("ollama.exe")
    else "ollama"
)
RULES = """Implement task.md in solution.php only. PHP 8.3, global namespace.
Begin with <?php followed by declare(strict_types=1);. No dependencies, no output.
Use only these files and the provided SQLite connection. Never read outside this project.
Run php smoke.php. Do not edit tests, use network, commit or ask questions.
"""
MUTANTS = {
    "event": ("trim($type)", "$type"),
    "money": ("strcmp($digits, $max) > 0", "false"),
    "retry": ("$attempt > 5", "$attempt > 4"),
    "report": ("i.tenant=c.tenant AND ", ""),
    "webhook": ("if ($db->inTransaction()) $db->rollBack();", ""),
}


def output(*args, cwd=None):
    return sp.check_output(args, cwd=cwd, text=True, timeout=30).strip()


def stage(task, work):
    src = ROOT / "tasks" / task
    for name in ["task.md", "smoke.php"]:
        shutil.copyfile(src / name, work / name)
    (work / "AGENTS.md").write_text(RULES)
    start = src / "start.php"
    (work / "solution.php").write_text(
        start.read_text() if start.exists() else "<?php\ndeclare(strict_types=1);\n"
    )
    output("git", "init", "-q", cwd=work)
    output("git", "add", ".", cwd=work)
    output(
        "git",
        "-c",
        "user.name=Bench",
        "-c",
        "user.email=bench@example.invalid",
        "commit",
        "-qm",
        "Baseline",
        cwd=work,
    )
    return output("git", "rev-parse", "HEAD^{tree}", cwd=work)


def grade(task, code, image):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        work.chmod(0o755)
        (work / "solution.php").write_bytes(code)
        shutil.copyfile(ROOT / "judge.php", work / "judge.php")
        for name in ["smoke.php", "check.php"]:
            shutil.copyfile(ROOT / "tasks" / task / name, work / name)
        for f in work.iterdir():
            f.chmod(0o644)
        name = "bench-" + uuid.uuid4().hex
        prefix = (
            []
            if not image
            else [
                "docker",
                "run",
                "--rm",
                "--name",
                name,
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--user=65534:65534",
                "--memory=256m",
                "--pids-limit=24",
                "--cpus=1",
                "--tmpfs=/tmp:rw,size=16m",
                "-v",
                f"{work}:/app:ro",
                "-w",
                "/app",
                image,
            ]
        )
        logs = []
        for cmd in [
            ["php", "-l", "solution.php"],
            ["php", "smoke.php"],
            ["php", "judge.php"],
        ]:
            try:
                p = sp.run(
                    prefix + cmd,
                    check=False,
                    cwd=work,
                    stdout=sp.PIPE,
                    stderr=sp.STDOUT,
                    timeout=20,
                )
            except sp.TimeoutExpired:
                if image:
                    sp.run(
                        ["docker", "rm", "-f", name], check=False, capture_output=True
                    )
                return "fail", "Test timeout"
            logs.append(p.stdout.decode(errors="replace")[:4000])
            if p.returncode:
                return (
                    "infra" if image and p.returncode in (125, 126, 127) else "fail"
                ), "".join(logs)
        return ("pass" if p.stdout.strip() == b"BENCH_OK" else "fail"), "".join(logs)


def verify(image):
    for task in TASKS:
        ref = (ROOT / "tasks" / task / "reference.php").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            stage(task, Path(tmp))
            initial = (Path(tmp) / "solution.php").read_text()
        for case, code, want in [
            ("reference", ref, "pass"),
            ("starter", initial, "fail"),
            ("mutant", ref.replace(*MUTANTS[task]), "fail"),
        ]:
            got, log = grade(task, code.encode(), image)
            if got != want:
                raise RuntimeError(f"{task} {case}: {got} expected {want}\n{log}")
        print(task, "OK", flush=True)


def attempt(args, task, backend, dest, image):
    dest.mkdir()
    local = backend == "qwen"
    model = args.qwen if local else args.openai
    cmd = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--sandbox",
        "workspace-write",
        "--json",
        "-m",
        model,
        "-c",
        'web_search="disabled"',
    ]
    if local:
        cmd += [
            "--oss",
            "--local-provider",
            "ollama",
            "-c",
            f"model_context_window={args.context}",
        ]
    cmd += ["Read AGENTS.md and task.md. Implement and test the requested change now."]
    row = {
        "task": task,
        "backend": backend,
        "model": model,
        "command": cmd,
        "status": "infra",
    }
    with tempfile.TemporaryDirectory(prefix="php-pilot-") as tmp:
        work = Path(tmp)
        row["tree"] = stage(task, work)
        start = time.monotonic()
        trace = dest / "events.jsonl"
        with trace.open("wb") as out, (dest / "stderr.log").open("wb") as err:
            p = sp.Popen(
                cmd,
                cwd=work,
                stdin=sp.DEVNULL,
                stdout=out,
                stderr=err,
                start_new_session=True,
            )
            try:
                p.wait(timeout=args.timeout)
            except (sp.TimeoutExpired, KeyboardInterrupt) as exc:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
                if isinstance(exc, KeyboardInterrupt):
                    raise
                row["status"] = "timeout"
        row.update(seconds=round(time.monotonic() - start, 2), exit=p.returncode)
        if local:
            (dest / "ollama.txt").write_text(output(OLLAMA, "ps"))
        events = []
        for line in trace.read_bytes().splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
        completed = [e for e in events if e.get("type") == "turn.completed"]
        if completed:
            row["usage"] = completed[-1].get("usage")
        changes = output(
            "git", "status", "--porcelain", "--untracked-files=all", cwd=work
        )
        (dest / "status.txt").write_text(changes)
        file = work / "solution.php"
        valid = (
            file.is_file() and not file.is_symlink() and file.stat().st_size <= 100000
        )
        if valid:
            code = file.read_bytes()
            (dest / "solution.php").write_bytes(code)
            (dest / "change.diff").write_text(
                output("git", "diff", "HEAD", "--", "solution.php", cwd=work) + "\n"
            )
        if p.returncode == 0 and completed:
            if not valid or changes != "M solution.php":
                row["status"] = "fail"
                row["reason"] = "Missing change or scope violation"
            else:
                row["status"], log = grade(task, code, image)
                (dest / "judge.log").write_text(log)
    (dest / "result.json").write_text(json.dumps(row, indent=2))
    return row


def summarize(rows, dest):
    lines = [
        "|Task|Agent|Pass / attempts|Fail|Timeout|Infra|Seconds incl. failures|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for task in TASKS + ["ALL"]:
        for agent in ["qwen", "openai"]:
            group = [
                r for r in rows if r["backend"] == agent and task in ("ALL", r["task"])
            ]
            if not group:
                continue
            states = [r["status"] for r in group]
            values = [states.count(k) for k in ("pass", "fail", "timeout", "infra")]
            lines.append(
                "|{}|{}|{} / {}|{}|{}|{}|{:.1f}|".format(
                    task,
                    agent,
                    values[0],
                    len(group),
                    *values[1:],
                    sum(r["seconds"] for r in group),
                )
            )
    (dest / "report.md").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["verify", "run"])
    parser.add_argument(
        "--native", action="store_true", help="Only for verify with trusted fixtures"
    )
    parser.add_argument(
        "--openai", help="Explicit OpenAI model ID available to your Codex account"
    )
    parser.add_argument("--qwen", default="qwen3.5:4b-q4_K_M")
    parser.add_argument("--context", type=int, default=16384)
    parser.add_argument("--timeout", type=int, default=1200)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--tasks", nargs="+", choices=TASKS, default=TASKS)
    args = parser.parse_args()
    if args.mode == "run" and (not args.openai or args.native):
        parser.error("run requires --openai MODEL and Docker")
    if min(args.timeout, args.context, args.repeats) < 1:
        parser.error("Expected positive limits")
    image = (
        None
        if args.native
        else output("docker", "image", "inspect", "--format", "{{.Id}}", IMAGE)
    )
    if args.mode == "verify":
        verify(image)
        return
    info = {
        "args": vars(args),
        "image": image,
        "codex": output("codex", "--version"),
        "php": output("php", "-v"),
        "ollama": output(OLLAMA, "list"),
        "revision": output("git", "rev-parse", "HEAD", cwd=ROOT),
    }
    output("php", "-r", 'new PDO("sqlite::memory:");')
    output(OLLAMA, "show", args.qwen)
    if output("git", "status", "--porcelain", cwd=ROOT):
        parser.error("Use a clean checkout")
    dest = ROOT / "runs" / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    dest.mkdir(parents=True)
    (dest / "settings.json").write_text(json.dumps(info, indent=2))
    print(dest, flush=True)
    rows = []
    for i in range(args.repeats):
        for j, task in enumerate(args.tasks):
            agents = ["qwen", "openai"]
            if (i + j) % 2:
                agents.reverse()
            for backend in agents:
                name = f"{i + 1}-{task}-{backend}"
                print(name, flush=True)
                row = attempt(args, task, backend, dest / name, image)
                rows.append(row)
                summarize(rows, dest)
                print(row["status"], row["seconds"], flush=True)
                if row["status"] == "infra":
                    raise SystemExit(f"Check {dest / name} before spending more quota.")
    print((dest / "report.md").read_text())


if __name__ == "__main__":
    main()
