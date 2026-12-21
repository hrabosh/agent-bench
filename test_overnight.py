import hashlib
import json
from pathlib import Path
import shlex
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import bench
import overnight as night
import route_task as router

FAKE = """#!/usr/bin/env python3
import http.server, json, os, sys
model = sys.argv[sys.argv.index('--alias') + 1]
port = int(sys.argv[sys.argv.index('--port') + 1])
class Handler(http.server.BaseHTTPRequestHandler):
    def send(self, data):
        assert self.headers['Authorization'] == 'Bearer ' + os.environ['LLAMA_API_KEY']
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
    def do_GET(self):
        self.send({'/health':{'status':'ok'}, '/v1/models':{'data':[{'id':model}]},
                   '/props':{'default_generation_settings':{'n_ctx':8192}, 'total_slots':1}}[self.path])
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        task = data['messages'][0]['content']
        assert data['model'] == model and data['max_tokens'] == 4096
        assert data['top_k'] == (0 if model == 'gpt-oss-20b' else 20)
        code = ('intro ' if task == 'money' else '') + '<?php echo 1;'
        self.send({'choices':[{'finish_reason':'length' if task=='retry' else 'stop',
                   'message':{'content':code}}], 'timings':{'predicted_per_second':7.3}})
http.server.HTTPServer(('127.0.0.1',port), Handler).serve_forever()
"""


class OvernightTest(unittest.TestCase):
    def test_servers_and_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            exe = dest / "server"
            exe.write_text(FAKE)
            exe.chmod(0o700)
            opts = SimpleNamespace(server=exe, timeout=5, models_dir=dest)
            with (patch.object(night, "download", return_value=exe),
                  patch.object(night.llama, "prompt", side_effect=lambda t: t),
                  patch.object(bench, "grade", return_value=("pass", "BENCH_OK")) as grade,
                  patch("builtins.print")):
                self.assertEqual(night.run(opts, dest, "docker"), 0)
                self.assertEqual(grade.call_count, 8)
            rows = json.loads((dest/"results.json").read_text())
            self.assertEqual(len(rows), 10)
            for i in [0,5]:
                self.assertEqual(rows[i]["status"], "pass")
                self.assertEqual(rows[i+1]["status"], "format")
                self.assertEqual(rows[i+1]["extracted"], "pass")
                self.assertEqual(rows[i+2]["status"], "length")

    def test_bad_first_model_continues(self):
        with (tempfile.TemporaryDirectory() as tmp, patch("builtins.print"),
              patch.object(night, "download", side_effect=ValueError("test")) as down):
            dest = Path(tmp)
            self.assertEqual(night.run(SimpleNamespace(models_dir=dest, timeout=5),dest,"img"),1)
            self.assertEqual(down.call_count, 2)
            self.assertEqual(len(json.loads((dest/"results.json").read_text())),10)

    def test_checksum_and_partial(self):
        spec = dict(file="data.gguf", size=3, sha=hashlib.sha256(b"abc").hexdigest(),
                    repo="example/only", rev="fixture")
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"):
            root = Path(tmp)
            part = root/"data.gguf.bench.part"
            part.write_bytes(b"abc")
            path = night.download(root, spec)
            self.assertEqual(night.download(root, spec), path)
            self.assertFalse(part.exists())
            path.write_bytes(b"bad")
            with self.assertRaises(ValueError):
                night.download(root, spec)
            self.assertEqual(path.read_bytes(), b"bad")

    def test_route(self):
        task = "Review PHP '$variable' && echo hello"
        with patch.object(router.local, "api") as api:
            args = router.preview(task,"codex",None,"high")
            self.assertIn('model_reasoning_effort="high"',args)
            api.assert_not_called()
            self.assertEqual(shlex.split(shlex.join(args))[-1],task)
            api.side_effect = [{},{"done":True,"message":{"content":'{"agent":"claude","effort":"high"}'}}]
            self.assertEqual(router.preview(task),["claude","--model","sonnet","--effort","high","-p",task])
            api.side_effect = [{},{"done":True,"message":{"content":'{"agent":"shell","effort":"high"}'}}]
            with self.assertRaises(ValueError):
                router.preview(task)


if __name__ == "__main__":
    unittest.main()
