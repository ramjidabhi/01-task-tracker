"""End-to-End Simulation Tests for Universal Monitoring Suite."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from monitoring_core.detector import detect_project
from monitoring_core.injector import inject_code, revert_code
from monitoring_core.infra import register_prometheus_safe, unregister_prometheus_safe, generate_bundle, revert_bundle

class TestE2EWorkflow(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)

        # Create mock central prometheus.yml
        self.prom_dir = self.base_path / "prometheus"
        self.prom_dir.mkdir()
        self.prom_file = self.prom_dir / "prometheus.yml"
        self.prom_file.write_text("global:\n  scrape_interval: 10s\nscrape_configs:\n  - job_name: prometheus\n    static_configs:\n      - targets: ['localhost:9090']\n")
        os.environ["PROMETHEUS_CONFIG"] = str(self.prom_file)

    def tearDown(self):
        os.environ.pop("PROMETHEUS_CONFIG", None)
        self.temp_dir.cleanup()

    def test_full_lifecycle_flask_app(self):
        proj = self.base_path / "01-sample-flask-app"
        proj.mkdir()
        (proj / "requirements.txt").write_text("flask==2.3.0\nsqlite3\n")
        entry_file = proj / "app.py"
        entry_file.write_text("""from flask import Flask

app = Flask(__name__)

@app.route('/api/items')
def items():
    return {'items': []}

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
""")

        # 1. Detection Phase
        info = detect_project(proj)
        self.assertEqual(info["language"], "Python")
        self.assertEqual(info["framework"], "Flask")
        self.assertEqual(info["port"], 5000)
        self.assertEqual(info["short_name"], "sample-flask-app")

        # 2. Application Phase
        injected = inject_code(info)
        self.assertTrue(injected)
        self.assertTrue((proj / "monitoring.py").is_file())
        self.assertIn("# BEGIN auto-monitoring", entry_file.read_text())

        registered = register_prometheus_safe(info, self.base_path)
        self.assertTrue(registered)
        prom_text = self.prom_file.read_text()
        self.assertIn("sample-flask-app", prom_text)

        generate_bundle(info, proj)
        self.assertTrue((proj / "monitoring").is_dir())
        self.assertTrue((proj / "monitoring/.monitoring-manifest.json").is_file())

        # 3. Rollback Phase
        reverted_code = revert_code(info)
        self.assertTrue(reverted_code)
        self.assertFalse((proj / "monitoring.py").exists())
        self.assertNotIn("# BEGIN auto-monitoring", entry_file.read_text())

        unregistered = unregister_prometheus_safe(info, self.base_path)
        self.assertTrue(unregistered)
        self.assertNotIn("sample-flask-app", self.prom_file.read_text())

        reverted_bundle = revert_bundle(info)
        self.assertTrue(reverted_bundle)
        self.assertFalse((proj / "monitoring").exists())

if __name__ == "__main__":
    unittest.main()
