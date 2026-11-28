"""Unit tests for Telemetry Templates and OpenMetrics Formatting."""

import ast
import sys
import unittest
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from monitoring_core.telemetry_templates import (
    get_node_monitoring_file_content,
    get_python_monitoring_file_content,
    get_go_monitoring_file_content
)

class TestTelemetryTemplates(unittest.TestCase):

    def test_python_telemetry_template(self):
        code = get_python_monitoring_file_content("test-service")
        # 1. Must parse cleanly with Python AST
        tree = ast.parse(code)
        self.assertIsNotNone(tree)

        # 2. Key Golden Signals & Histograms must be present
        self.assertIn("process_cpu_seconds_total", code)
        self.assertIn("process_resident_memory_bytes", code)
        self.assertIn("http_requests_total", code)
        self.assertIn("http_request_duration_seconds_bucket", code)
        self.assertIn("http_request_duration_seconds_sum", code)
        self.assertIn("http_request_duration_seconds_count", code)
        self.assertIn("test-service", code)

    def test_node_telemetry_template(self):
        code = get_node_monitoring_file_content("test-node-service")
        self.assertIn("nodejs_eventloop_lag_seconds", code)
        self.assertIn("nodejs_heap_space_size_total_bytes", code)
        self.assertIn("http_requests_total", code)
        self.assertIn("http_request_duration_seconds_bucket", code)
        self.assertIn("test-node-service", code)

    def test_go_telemetry_template(self):
        code = get_go_monitoring_file_content("test-go-service")
        self.assertIn("go_goroutines", code)
        self.assertIn("go_memstats_alloc_bytes", code)
        self.assertIn("http_requests_total", code)
        self.assertIn("http_request_duration_seconds_bucket", code)
        self.assertIn("test-go-service", code)

if __name__ == "__main__":
    unittest.main()
