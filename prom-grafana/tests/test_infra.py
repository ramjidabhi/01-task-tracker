"""Unit tests for Infrastructure & Prometheus Automation Engine (v3.0)."""

import os
import sys
import yaml
import tempfile
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from monitoring_core.infra import (
    register_prometheus_safe,
    unregister_prometheus_safe,
    generate_bundle,
    revert_bundle
)

class TestInfra(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)
        self.prom_dir = self.base_path / "prometheus"
        self.prom_dir.mkdir()
        self.prom_file = self.prom_dir / "prometheus.yml"

        # Baseline prometheus.yml
        initial_yaml = """global:
  scrape_interval: 15s

scrape_configs:
  - job_name: prometheus
    static_configs:
      - targets: ['localhost:9090']
"""
        self.prom_file.write_text(initial_yaml)
        os.environ["PROMETHEUS_CONFIG"] = str(self.prom_file)

    def tearDown(self):
        os.environ.pop("PROMETHEUS_CONFIG", None)
        self.temp_dir.cleanup()

    def test_register_and_unregister_targets(self):
        info = {
            "name": "02-test-node-app",
            "short_name": "test-node-app",
            "language": "Node.js",
            "database": "MongoDB",
            "port": 5002,
            "scrape_mode": "native",
            "health_endpoint": "/api/health"
        }

        # 1. Register target
        res = register_prometheus_safe(info, self.base_path)
        self.assertTrue(res)

        data = yaml.safe_load(self.prom_file.read_text())
        jobs = [j["job_name"] for j in data["scrape_configs"]]
        self.assertIn("test-node-app", jobs)
        self.assertIn("blackbox-http", jobs)

        # Check blackbox targets
        bb_job = next(j for j in data["scrape_configs"] if j["job_name"] == "blackbox-http")
        targets = [sc["targets"][0] for sc in bb_job["static_configs"]]
        self.assertIn("http://host.docker.internal:5002/api/health", targets)

        # 2. Idempotency (Registering again must NOT duplicate)
        res_repeat = register_prometheus_safe(info, self.base_path)
        self.assertTrue(res_repeat)

        data_repeat = yaml.safe_load(self.prom_file.read_text())
        node_jobs = [j for j in data_repeat["scrape_configs"] if j["job_name"] == "test-node-app"]
        self.assertEqual(len(node_jobs), 1)

        bb_job_repeat = next(j for j in data_repeat["scrape_configs"] if j["job_name"] == "blackbox-http")
        bb_targets = [sc["targets"][0] for sc in bb_job_repeat["static_configs"] if "5002" in sc["targets"][0]]
        self.assertEqual(len(bb_targets), 1)

        # 3. Unregister target
        unreg_res = unregister_prometheus_safe(info, self.base_path)
        self.assertTrue(unreg_res)

        data_unreg = yaml.safe_load(self.prom_file.read_text())
        jobs_unreg = [j["job_name"] for j in data_unreg["scrape_configs"]]
        self.assertNotIn("test-node-app", jobs_unreg)

        bb_job_unreg = next((j for j in data_unreg["scrape_configs"] if j["job_name"] == "blackbox-http"), None)
        if bb_job_unreg:
            unreg_bb_targets = [sc["targets"][0] for sc in bb_job_unreg.get("static_configs", []) if "5002" in sc["targets"][0]]
            self.assertEqual(len(unreg_bb_targets), 0)

    def test_bundle_generation_and_revert(self):
        proj_dir = self.base_path / "my-project"
        proj_dir.mkdir()
        info = {
            "name": "my-project",
            "short_name": "my-project",
            "path": proj_dir,
            "port": 8080,
            "language": "Go"
        }

        # 1. Generate bundle
        generate_bundle(info, proj_dir)
        mon_dir = proj_dir / "monitoring"
        self.assertTrue(mon_dir.is_dir())
        self.assertTrue((mon_dir / "prometheus/prometheus.yml").is_file())
        self.assertTrue((mon_dir / ".monitoring-manifest.json").is_file())

        # 2. Revert bundle
        revert_res = revert_bundle(info)
        self.assertTrue(revert_res)
        self.assertFalse(mon_dir.exists())

if __name__ == "__main__":
    unittest.main()
