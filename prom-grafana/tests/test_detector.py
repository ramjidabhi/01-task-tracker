"""Unit tests for Intelligent Project Detector (v3.0)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Ensure prom-grafana root is first in sys.path
TEST_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TEST_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from monitoring_core.detector import detect_project, sanitize_short_name

class TestDetector(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_path = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_sanitize_short_name(self):
        self.assertEqual(sanitize_short_name("01-expense-tracker-python-sqlite"), "expense-tracker-python-sqlite")
        self.assertEqual(sanitize_short_name("04_inventory_tracker"), "inventory-tracker")
        self.assertEqual(sanitize_short_name("My Super App! (v2)"), "my-super-app-v2")

    def test_detect_node_express(self):
        proj = self.base_path / "mock-node-app"
        proj.mkdir()
        (proj / "package.json").write_text('{"name": "mock-node", "dependencies": {"express": "^4.18.2", "mongodb": "^5.0.0"}}')
        (proj / "server.js").write_text("""
        const express = require('express');
        const app = express();
        const PORT = process.env.PORT || 5002;
        app.listen(PORT, () => console.log('Listening on ' + PORT));
        """)

        info = detect_project(proj)
        self.assertEqual(info["language"], "Node.js")
        self.assertEqual(info["framework"], "Express.js")
        self.assertIn("MongoDB", info["database"])
        self.assertEqual(info["port"], 5002)
        # Uninstrumented app starts in blackbox mode
        self.assertEqual(info["scrape_mode"], "blackbox")

    def test_detect_native_metrics_flag(self):
        proj = self.base_path / "mock-native-app"
        proj.mkdir()
        (proj / "package.json").write_text('{"name": "mock-native", "dependencies": {"express": "^4.18.2"}}')
        (proj / "server.js").write_text("""
        const express = require('express');
        const app = express();
        app.get('/metrics', (req, res) => res.send('up 1'));
        app.listen(3000);
        """)

        info = detect_project(proj)
        self.assertTrue(info["has_native_metrics"])
        self.assertEqual(info["scrape_mode"], "native")

    def test_detect_python_flask(self):
        proj = self.base_path / "mock-python-app"
        proj.mkdir()
        (proj / "requirements.txt").write_text("flask==2.3.0\nsqlite3\n")
        (proj / "app.py").write_text("""
        from flask import Flask
        app = Flask(__name__)
        if __name__ == '__main__':
            app.run(host='0.0.0.0', port=5000)
        """)

        info = detect_project(proj)
        self.assertEqual(info["language"], "Python")
        self.assertEqual(info["framework"], "Flask")
        self.assertIn("SQLite", info["database"])
        self.assertEqual(info["port"], 5000)

    def test_detect_python_fastapi(self):
        proj = self.base_path / "mock-fastapi-app"
        proj.mkdir()
        (proj / "requirements.txt").write_text("fastapi==0.100.0\nuvicorn==0.22.0\npsycopg2-binary\n")
        (proj / "main.py").write_text("""
        from fastapi import FastAPI
        import uvicorn
        app = FastAPI()
        if __name__ == '__main__':
            uvicorn.run(app, host='0.0.0.0', port=8000)
        """)

        info = detect_project(proj)
        self.assertEqual(info["language"], "Python")
        self.assertEqual(info["framework"], "FastAPI")
        self.assertIn("PostgreSQL", info["database"])
        self.assertEqual(info["port"], 8000)

    def test_detect_go_backend(self):
        proj = self.base_path / "mock-go-app"
        proj.mkdir()
        (proj / "go.mod").write_text("module mockgo\n\ngo 1.21\n\nrequire github.com/gin-gonic/gin v1.9.1\n")
        (proj / "main.go").write_text("""
        package main
        import "github.com/gin-gonic/gin"
        func main() {
            r := gin.Default()
            r.Run(":8082")
        }
        """)

        info = detect_project(proj)
        self.assertEqual(info["language"], "Go")
        self.assertEqual(info["framework"], "Gin")
        self.assertEqual(info["port"], 8082)

    def test_detect_spring_boot_maven(self):
        proj = self.base_path / "mock-java-app"
        proj.mkdir()
        (proj / "pom.xml").write_text("""
        <project>
            <dependencies>
                <dependency>
                    <groupId>org.springframework.boot</groupId>
                    <artifactId>spring-boot-starter-web</artifactId>
                </dependency>
                <dependency>
                    <groupId>mysql</groupId>
                    <artifactId>mysql-connector-java</artifactId>
                </dependency>
            </dependencies>
        </project>
        """)
        src_main = proj / "src/main/resources"
        src_main.mkdir(parents=True)
        (src_main / "application.properties").write_text("server.port=8084\n")

        info = detect_project(proj)
        self.assertEqual(info["language"], "Java")
        self.assertEqual(info["framework"], "Spring Boot")
        self.assertIn("MySQL", info["database"])
        self.assertEqual(info["port"], 8084)
        self.assertEqual(info["scrape_mode"], "blackbox")

    def test_detect_docker_compose_env_interpolation(self):
        proj = self.base_path / "mock-compose-app"
        proj.mkdir()
        (proj / ".env").write_text("PORT=8099\n")
        (proj / "docker-compose.yml").write_text("""
        version: '3.8'
        services:
          backend:
            build: .
            ports:
              - "${PORT:-8080}:80"
        """)
        (proj / "app.py").write_text("print('running')")

        info = detect_project(proj)
        self.assertTrue(info["is_containerized"])
        self.assertEqual(info["port"], 8099)

    def test_port_override(self):
        proj = self.base_path / "mock-override-app"
        proj.mkdir()
        (proj / "server.js").write_text("console.log('running on 3000');")

        info = detect_project(proj, port_override=9999)
        self.assertEqual(info["port"], 9999)

if __name__ == "__main__":
    unittest.main()
