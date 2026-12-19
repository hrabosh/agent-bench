import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bench
import local


class LocalTest(unittest.TestCase):
    def test_matrix(self):
        real_grade = bench.grade
        calls = []

        def fake_api(endpoint, data=None, timeout=None):
            if endpoint == "tags":
                return {
                    "models": [
                        {"name": name, "digest": name} for name in local.MODELS.values()
                    ]
                }
            if endpoint == "show":
                return {
                    "capabilities": ["thinking"] if "bench" in data["model"] else []
                }
            if endpoint == "chat":
                calls.append(data)
                task = bench.TASKS[(len(calls) - 1) % 5]
                self.assertIn(
                    (bench.ROOT / "tasks" / task / "task.md").read_text(),
                    data["messages"][0]["content"],
                )
                self.assertNotIn("BENCH_OK", data["messages"][0]["content"])
                ref = (bench.ROOT / "tasks" / task / "reference.php").read_text()
                return {
                    "message": {"content": "```php\n" + ref + "```"},
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 50,
                    "eval_duration": 2_000_000_000,
                    "load_duration": 1000000,
                }
            if endpoint == "ps":
                return {
                    "models": [
                        {
                            "digest": calls[-1]["model"],
                            "size_vram": 1024,
                            "context_length": 8192,
                        }
                    ]
                }
            if endpoint == "generate":
                self.assertEqual(data["keep_alive"], 0)
            return {}

        def fake_grade(task, code, image):
            self.assertEqual(image, "image")
            # Only known, trusted reference fixtures may run on host.
            self.assertEqual(
                code, (bench.ROOT / "tasks" / task / "reference.php").read_bytes()
            )
            return real_grade(task, code, None)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tasks").symlink_to(bench.ROOT / "tasks")
            with (
                patch.object(local, "ROOT", root),
                patch.object(local, "api", fake_api),
                patch.object(bench, "grade", fake_grade),
                patch.object(bench, "output", side_effect=["image", "", "rev"]),
                patch("sys.argv", ["local.py", "--tasks", *bench.TASKS]),
                patch("builtins.print"),
            ):
                local.main()
            rows = json.loads(next((root / "runs").glob("*/results.json")).read_text())
            self.assertEqual(len(rows), 20)
            self.assertTrue(
                all(r["status"] == "pass" and r["tokens_s"] == 25 for r in rows)
            )
            self.assertIs(calls[0]["think"], False)
            self.assertNotIn("think", calls[5])

    def test_failure_types(self):
        from argparse import Namespace

        args = Namespace(context=8192, tokens=3072, think="off", timeout=1)
        for text, reason, want in [
            ("sorry", "stop", "format"),
            ("<?php", "length", "length"),
        ]:
            row = {"model": "m", "task": "retry", "capabilities": [], "digest": "d"}
            with (
                tempfile.TemporaryDirectory() as folder,
                patch.object(
                    local,
                    "api",
                    side_effect=[
                        {
                            "message": {"content": text},
                            "done": True,
                            "done_reason": reason,
                        },
                        {"models": []},
                    ],
                ),
            ):
                self.assertEqual(
                    local.generate(row, Path(folder), args, "img")[0], want
                )


if __name__ == "__main__":
    unittest.main()
