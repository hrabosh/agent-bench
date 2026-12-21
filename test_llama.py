import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bench
import llama


ARGS = argparse.Namespace(
    model="ornith9b", port=8080, tasks=bench.TASKS, repeats=1,
    context=8192, tokens=4096, timeout=1200, temperature=0.6,
    top_p=0.95, top_k=20, min_p=0.0, presence_penalty=0.0,
    repeat_penalty=1.0, seed=42, note="CPU test",
)
CODE = "<?php\ndeclare(strict_types=1);\n"


def completion(content=CODE, finish="stop"):
    return {
        "choices": [{"message": {"content": content, "reasoning_content": "think"},
                     "finish_reason": finish}],
        "usage": {"completion_tokens": 25, "prompt_tokens": 50},
        "timings": {"predicted_per_second": 5.094},
        "model": "ornith9b",
    }


class LlamaTest(unittest.TestCase):
    def test_run_all_tasks(self):
        requests = []

        def fake_api(port, endpoint, data=None, timeout=15):
            self.assertEqual(port, 8080)
            if endpoint == "/health":
                return {"status": "ok"}
            if endpoint == "/v1/models":
                return {"data": [{"id": "ornith9b"}]}
            if endpoint == "/props":
                return {"total_slots": 1, "default_generation_settings": {"n_ctx": 8192}}
            self.assertEqual(endpoint, "/v1/chat/completions")
            requests.append(data)
            return completion()

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bench, "ROOT", Path(tmp)),
            patch.object(bench, "output", side_effect=["", "docker-image-id", "revision"]),
            patch.object(llama, "prompt", side_effect=lambda task: f"task {task}"),
            patch.object(llama, "api", side_effect=fake_api),
            patch.object(bench, "grade", return_value=("pass", "BENCH_OK")) as grade,
            patch("builtins.print"),
        ):
            llama.run(ARGS)
            dest = next((Path(tmp) / "runs").iterdir())
            rows = json.loads((dest / "results.json").read_text())
            self.assertEqual([r["task"] for r in rows], bench.TASKS)
            self.assertTrue(all(r["status"] == "pass" and r["tokens_s"] == 5.09 for r in rows))
            self.assertEqual(len(requests), 5)
            self.assertTrue(all(not r["cache_prompt"] for r in requests))
            self.assertEqual(requests[0]["messages"], [{"role": "user", "content": "task event"}])
            self.assertEqual(requests[0]["max_tokens"], 4096)
            self.assertEqual(requests[0]["seed"], 42)
            self.assertEqual(grade.call_count, 5)
            grade.assert_called_with("webhook", CODE.encode(), "docker-image-id")
            self.assertEqual((dest / "event-1" / "reasoning.txt").read_text(), "think")
            self.assertEqual((dest / "event-1" / "solution.php").read_text(), CODE)
            self.assertTrue((dest / "event-1" / "response.json").exists())

    def test_failure_types(self):
        for content, finish, want in [
            ("", "length", "length"),
            ("sorry", "stop", "format"),
            (CODE, "tool_calls", "format"),
        ]:
            with (
                tempfile.TemporaryDirectory() as tmp,
                patch.object(llama, "api", return_value=completion(content, finish)),
                patch.object(llama, "prompt", return_value="task"),
                patch.object(bench, "grade") as grade,
            ):
                row = {"task": "retry", "run": 1}
                self.assertEqual(llama.generate(row, Path(tmp), ARGS, "docker")[0], want)
                grade.assert_not_called()
                self.assertTrue((Path(tmp) / "response.json").exists())

    def test_context_mismatch(self):
        with (
            patch.object(bench, "output", side_effect=["", "image"]),
            patch.object(llama, "api", side_effect=[
                {"status": "ok"},
                {"data": [{"id": "ornith9b"}]},
                {"default_generation_settings": {"n_ctx": 32768}},
            ]),
        ):
            with self.assertRaisesRegex(SystemExit, "Server context 32768"):
                llama.run(ARGS)


if __name__ == "__main__":
    unittest.main()
