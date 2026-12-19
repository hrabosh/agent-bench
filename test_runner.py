"""Offline plumbing test. Substitutes model responses, never calls a model."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bench


class Pilot(unittest.TestCase):
    def test_paired_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["judge.php", "tasks"]:
                (root / name).symlink_to(bench.ROOT / name)
            for name in ["ollama", "codex", "docker"]:
                tool = root / name
                tool.write_text("""#!/bin/sh
case "$1" in
run)
    while [ "$1" != "mock" ]; do shift; done
    shift; exec "$@";;
exec)
    if [ "$SLOW" = yes ]; then sleep 10; fi
    if [ "$FAIL" = yes ]; then exit 2; fi
    for t in "$FIXTURES"/*; do
        if cmp -s task.md "$t/task.md"; then cp "$t/reference.php" solution.php; fi
    done
    echo '{"type":"turn.completed","usage":{"output_tokens":4}}';;
*) echo mock;;
esac
""")
                tool.chmod(0o755)
            bench.output("git", "init", "-q", cwd=root)
            (root / ".gitignore").write_text("runs/\n")
            bench.output("git", "add", ".", cwd=root)
            bench.output(
                "git",
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "Baseline",
                cwd=root,
            )
            with (
                patch.dict(
                    os.environ,
                    PATH=tmp + ":" + os.environ["PATH"],
                    FIXTURES=str(root / "tasks"),
                ),
                patch.object(bench, "ROOT", root),
                patch("sys.argv", ["bench", "run", "--openai", "mock"]),
                patch("builtins.print"),
            ):
                bench.main()
                run = next((root / "runs").iterdir())
                rows = [json.loads(p.read_text()) for p in run.glob("*/result.json")]
                self.assertEqual(len(rows), 30)
                self.assertTrue(all(r["status"] == "pass" for r in rows))
                for task in bench.TASKS:
                    self.assertEqual(
                        len({r["tree"] for r in rows if r["task"] == task}), 1
                    )
                self.assertIn("15 / 15", (run / "report.md").read_text())
                from argparse import Namespace

                args = Namespace(openai="mock", timeout=1)
                for flag, want in [("SLOW", "timeout"), ("FAIL", "infra")]:
                    with patch.dict(os.environ, {flag: "yes"}):
                        self.assertEqual(
                            bench.attempt(args, "event", "openai", root / flag, None)[
                                "status"
                            ],
                            want,
                        )


if __name__ == "__main__":
    unittest.main()
