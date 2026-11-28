"""Unit tests for Code Injection and Rollback Engine (v3.0)."""

import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from monitoring_core.injector import (
    inject_code,
    revert_code,
    PYTHON_MARKER_START,
    NODE_MARKER_START,
    GO_MARKER_START
)

class TestInjector(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_python_ast_injection_and_revert(self):
        proj = self.base_path / "mock-py"
        proj.mkdir()
        entry_file = proj / "app.py"
        original_code = """from flask import Flask

app = Flask(__name__)

@app.route('/hello')
def hello():
    return 'world'

if __name__ == '__main__':
    app.run(port=5000)
"""
        entry_file.write_text(original_code)

        info = {
            "name": "mock-py",
            "short_name": "mock-py",
            "language": "Python",
            "entry_file": entry_file,
            "backend_dir": proj
        }

        # 1. First injection
        res = inject_code(info)
        self.assertTrue(res)

        injected_code = entry_file.read_text()
        self.assertIn(PYTHON_MARKER_START, injected_code)
        self.assertTrue((proj / "monitoring.py").is_file())

        # Strict AST parse verification
        tree = ast.parse(injected_code)
        self.assertIsNotNone(tree)

        # 2. Idempotency test (Injecting again must not duplicate)
        res_repeat = inject_code(info)
        self.assertTrue(res_repeat)
        repeat_code = entry_file.read_text()
        self.assertEqual(repeat_code.count(PYTHON_MARKER_START), 1)

        # 3. Rollback test
        revert_res = revert_code(info)
        self.assertTrue(revert_res)
        reverted_code = entry_file.read_text()
        self.assertNotIn(PYTHON_MARKER_START, reverted_code)
        self.assertFalse((proj / "monitoring.py").exists())
        self.assertIn("def hello():", reverted_code)

    def test_node_injection_and_revert(self):
        proj = self.base_path / "mock-node"
        proj.mkdir()
        entry_file = proj / "server.js"
        original_code = """const express = require('express');
const app = express();

app.get('/api/users', (req, res) => res.json([]));

app.listen(3000, () => console.log('Ready'));
"""
        entry_file.write_text(original_code)

        info = {
            "name": "mock-node",
            "short_name": "mock-node",
            "language": "Node.js",
            "entry_file": entry_file,
            "backend_dir": proj
        }

        # 1. Injection
        res = inject_code(info)
        self.assertTrue(res)

        injected_code = entry_file.read_text()
        self.assertIn(NODE_MARKER_START, injected_code)
        self.assertIn("monitoring.telemetryMiddleware", injected_code)
        self.assertTrue((proj / "monitoring.js").is_file())

        # 2. Idempotency
        res_repeat = inject_code(info)
        self.assertTrue(res_repeat)
        self.assertEqual(entry_file.read_text().count(NODE_MARKER_START), 1)

        # 3. Revert
        revert_code(info)
        self.assertNotIn(NODE_MARKER_START, entry_file.read_text())
        self.assertFalse((proj / "monitoring.js").exists())

    def test_go_injection_and_revert(self):
        proj = self.base_path / "mock-go"
        proj.mkdir()
        entry_file = proj / "main.go"
        original_code = """package main

import (
    "log"
    "net/http"
)

func main() {
    http.HandleFunc("/ping", func(w http.ResponseWriter, r *http.Request) {
        w.Write([]byte("pong"))
    })
    log.Fatal(http.ListenAndServe(":8080", nil))
}
"""
        entry_file.write_text(original_code)

        info = {
            "name": "mock-go",
            "short_name": "mock-go",
            "language": "Go",
            "entry_file": entry_file,
            "backend_dir": proj
        }

        # 1. Injection
        res = inject_code(info)
        self.assertTrue(res)

        injected_code = entry_file.read_text()
        self.assertIn(GO_MARKER_START, injected_code)
        self.assertTrue((proj / "monitoring.go").is_file())

        # 2. Idempotency
        inject_code(info)
        self.assertEqual(entry_file.read_text().count(GO_MARKER_START), 1)

        # 3. Revert
        revert_code(info)
        self.assertNotIn(GO_MARKER_START, entry_file.read_text())
        self.assertFalse((proj / "monitoring.go").exists())

if __name__ == "__main__":
    unittest.main()
