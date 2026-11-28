"""Intelligent Stack Detection, Architecture Analysis & Port Discovery Engine (v3.0).

Production-grade analyzer supporting:
- Python (Flask, FastAPI, Django, Streamlit)
- Node.js / TypeScript (Express, NestJS, Next.js, Fastify, Koa)
- Java (Spring Boot Maven & Gradle, Actuator detection)
- Go (net/http, Gin, Fiber)
- PHP (Laravel, Vanilla)
- C# (.NET / ASP.NET Core)
- Rust (Actix-web, Axum)
- Ruby (Rails, Sinatra)
- Kotlin (Ktor, Spring Boot)
- Multi-container Docker Compose environments & active container discovery
- Accurate port resolution with .env interpolation and container port inspection
"""

import os
import re
import json
import subprocess
from pathlib import Path
from typing import Dict, Any, Optional, List, Set, Tuple

try:
    import yaml
    HAS_YAML = True
except ImportError:
    HAS_YAML = False

from .colors import warn, log, Colors

BINARY_EXTENSIONS = {
    '.db', '.sqlite', '.sqlite3', '.exe', '.dll', '.so', '.bin',
    '.png', '.jpg', '.jpeg', '.gif', '.ico', '.pdf', '.zip', '.tar',
    '.gz', '.7z', '.iso', '.class', '.jar', '.pyc', '.pyd'
}

DATABASE_SIGNATURES = {
    "mongodb": {
        "name": "MongoDB",
        "keys": ["mongo", "mongoose", "mongodb"],
        "exporter": "prom/mongodb-exporter",
        "exporter_desc": "Bitnami MongoDB Exporter"
    },
    "postgresql": {
        "name": "PostgreSQL",
        "keys": ["postgres", "psycopg", "pgx", "pg_hba", "npgsql", "postgresql"],
        "exporter": "prometheuscommunity/postgres-exporter",
        "exporter_desc": "PostgreSQL Server Exporter"
    },
    "mysql": {
        "name": "MySQL",
        "keys": ["mysql", "pymysql", "mysql2"],
        "exporter": "prom/mysqld-exporter",
        "exporter_desc": "MySQL Server Exporter"
    },
    "mariadb": {
        "name": "MariaDB",
        "keys": ["mariadb"],
        "exporter": "prom/mysqld-exporter",
        "exporter_desc": "MySQL / MariaDB Exporter"
    },
    "redis": {
        "name": "Redis",
        "keys": ["redis", "ioredis", "redis-py", "go-redis"],
        "exporter": "oliver006/redis_exporter",
        "exporter_desc": "Redis Prometheus Exporter"
    },
    "sqlite": {
        "name": "SQLite",
        "keys": ["sqlite", "sqlite3"],
        "exporter": None,
        "exporter_desc": "Embedded (monitored via app metrics)"
    },
    "cassandra": {
        "name": "Cassandra",
        "keys": ["cassandra", "datastax"],
        "exporter": "criteo/cassandra_exporter",
        "exporter_desc": "Cassandra JMX Exporter"
    },
    "dynamodb": {
        "name": "DynamoDB",
        "keys": ["dynamodb", "aws-sdk"],
        "exporter": "prom/cloudwatch-exporter",
        "exporter_desc": "AWS CloudWatch Exporter"
    },
    "neo4j": {
        "name": "Neo4j",
        "keys": ["neo4j"],
        "exporter": None,
        "exporter_desc": "Neo4j Prometheus Endpoint (:2004/metrics)"
    },
    "mssql": {
        "name": "Microsoft SQL Server",
        "keys": ["mssql", "sqlclient", "sqlserver"],
        "exporter": "burnettk/sqlserver_exporter",
        "exporter_desc": "Microsoft SQL Server Exporter"
    },
    "rabbitmq": {
        "name": "RabbitMQ",
        "keys": ["rabbitmq", "amqp", "pika"],
        "exporter": "kbudde/rabbitmq-exporter",
        "exporter_desc": "RabbitMQ Prometheus Exporter"
    }
}

SUBDIRECTORY_CANDIDATES = ["backend", "server", "api", "app", "src", "."]

def safe_read_text(path: Path, max_bytes: int = 500_000) -> str:
    """Safely read text file, ignoring binaries and handling exceptions gracefully."""
    if not path.is_file() or path.suffix.lower() in BINARY_EXTENSIONS:
        return ""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(max_bytes)
    except Exception:
        return ""

def load_env_dict(env_path: Path) -> Dict[str, str]:
    """Parse .env file into key-value pairs."""
    env: Dict[str, str] = {}
    if not env_path.is_file():
        return env
    text = safe_read_text(env_path)
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' in line:
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env

def resolve_env_variable(val_str: str, env_vars: Dict[str, str]) -> str:
    """Resolve ${VAR:-default} or ${VAR} in string using env_vars."""
    def repl(match):
        var_name = match.group(1)
        default_val = match.group(2) if match.group(2) is not None else ""
        return env_vars.get(var_name, default_val)
    return re.sub(r'\$\{([A-Za-z0-9_]+)(?::-([^}]*))?\}', repl, val_str)

def detect_port_from_env(env_path: Path) -> Optional[int]:
    """Parse .env prioritizing BACKEND_PORT over HOST_PORT or generic PORT."""
    env = load_env_dict(env_path)
    for key in ["BACKEND_PORT", "SERVER_PORT", "APP_PORT", "PORT", "HOST_PORT"]:
        if key in env:
            try:
                p = int(env[key])
                if 1000 <= p <= 65535 and p not in (80, 443, 3000, 9090, 8080):
                    return p
            except ValueError:
                continue
    return None

def detect_port_from_docker_inspect(project_dir: Path) -> Optional[Tuple[int, str]]:
    """Query live Docker daemon to see if a container for this project is running and exposed."""
    try:
        res = subprocess.run(
            ["docker", "compose", "ps", "--format", "json"],
            cwd=str(project_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=4
        )
        if res.returncode == 0 and res.stdout.strip():
            output = res.stdout.decode("utf-8", errors="ignore").strip()
            # Docker compose ps can return JSON lines or JSON array
            containers = []
            for line in output.splitlines():
                line = line.strip()
                if line:
                    try:
                        containers.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
            for c in containers:
                svc = c.get("Service", "").lower()
                name = c.get("Name", "")
                publishers = c.get("Publishers") or []
                if svc in ("backend", "api", "server", "web", "app") or any(k in name for k in ("backend", "server", "api")):
                    for pub in publishers:
                        pub_port = pub.get("PublishedPort")
                        if pub_port and 1000 <= pub_port <= 65535 and pub_port not in (80, 443, 3000, 9090, 8080):
                            return int(pub_port), name
    except Exception:
        pass
    return None

def detect_port_from_compose(project_dir: Path, env_vars: Dict[str, str]) -> Optional[int]:
    """Parse docker-compose.yml with full YAML structure and env interpolation."""
    for name in ["docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"]:
        compose_file = project_dir / name
        if not compose_file.is_file():
            continue

        text = safe_read_text(compose_file)
        if not text:
            continue

        # Try structured YAML parsing first
        if HAS_YAML:
            try:
                data = yaml.safe_load(text)
                if isinstance(data, dict) and "services" in data and isinstance(data["services"], dict):
                    # Check backend, api, server, web services first
                    services = data["services"]
                    priority_keys = ["backend", "api", "server", "web", "app"]
                    all_keys = [k for k in priority_keys if k in services] + [k for k in services if k not in priority_keys]

                    for svc_name in all_keys:
                        svc_data = services.get(svc_name)
                        if not isinstance(svc_data, dict):
                            continue
                        ports = svc_data.get("ports", [])
                        if isinstance(ports, list):
                            for p_entry in ports:
                                p_str = str(p_entry)
                                resolved = resolve_env_variable(p_str, env_vars)
                                m = re.search(r'["\']?(\d{4,5}):(\d{2,5})["\']?', resolved)
                                if m:
                                    host_p = int(m.group(1))
                                    if 1000 <= host_p <= 65535 and host_p not in (80, 443, 3000, 9090):
                                        return host_p
            except Exception:
                pass

        # Fallback to regex with env interpolation
        resolved_text = resolve_env_variable(text, env_vars)
        for m in re.finditer(r'["\']?(\d{4,5}):(?:\d{2,5})["\']?', resolved_text):
            val = int(m.group(1))
            if 1000 <= val <= 65535 and val not in (80, 443, 3000, 9090, 8080):
                return val

    return None

def detect_port_from_code(files: List[Path]) -> Optional[int]:
    """Search code files for listen / port variables using regex."""
    patterns = [
        r'server\.port\s*[:=]\s*(\d{4,5})',
        r'Environment\.GetEnvironmentVariable\(["\']PORT["\']\)\s*\?\?\s*["\'](\d{4,5})["\']',
        r'System\.getenv\(["\']PORT["\']\).*?\?:\s*(\d{4,5})',
        r'ENV\[["\']PORT["\']\]\s*\|\|\s*(\d{4,5})',
        r'(?:PORT|port)\s*(?:\|\||\?\?|\?:|=)\s*["\']?(\d{4,5})["\']?',
        r'(?:PORT|port|localhost:)\s*[:=]?\s*["\'`]?(\d{4,5})["\'`]?',
        r'\.(?:listen|Run)\s*\(\s*["\']?:?(\d{4,5})',
        r'ListenAndServe\s*\(\s*["\']?:?(\d{4,5})',
        r'HttpServer\.create\s*\(\s*InetSocketAddress\s*\(\s*(?:[^,\)]*,\s*)?(\d{4,5})',
        r'port\s*=\s*(\d{4,5})',
        r'":(\d{4,5})"'
    ]
    for file_path in files:
        if not file_path or not file_path.is_file():
            continue
        text = safe_read_text(file_path)
        for pat in patterns:
            m = re.search(pat, text)
            if m:
                val = int(m.group(1))
                if 1000 <= val <= 65535 and val not in (80, 443, 3000, 9090):
                    return val
    return None

def find_backend_directory(project_dir: Path) -> Path:
    """Intelligently locate backend directory across standard and monorepo conventions."""
    for sub in ["backend", "server", "api", "app", "src"]:
        p = project_dir / sub
        if p.is_dir():
            # Verify it has code or dependencies
            if (any(p.glob("package.json")) or any(p.glob("*.py")) or any(p.glob("go.mod")) or 
                any(p.glob("pom.xml")) or any(p.glob("composer.json")) or any(p.glob("*.php")) or 
                any(p.glob("**/index.php")) or any(p.glob("Cargo.toml")) or any(p.glob("*.csproj")) or 
                any(p.glob("Gemfile")) or any(p.glob("build.gradle*"))):
                return p
    return project_dir

def detect_database(project_dir: Path, backend_dir: Path) -> Dict[str, Optional[str]]:
    """Scan dependency files, compose files, database scripts, and code for databases."""
    scanned_text = ""
    candidate_files = [
        project_dir / "docker-compose.yml",
        project_dir / "docker-compose.yaml",
        project_dir / ".env",
        project_dir / "README.md",
        backend_dir / "package.json",
        backend_dir / "requirements.txt",
        backend_dir / "go.mod",
        backend_dir / "pom.xml",
        backend_dir / "build.gradle",
        backend_dir / "build.gradle.kts",
        backend_dir / "Cargo.toml",
        backend_dir / "Gemfile",
        backend_dir / "composer.json"
    ]
    candidate_files.extend(list(backend_dir.glob("*.csproj")))
    candidate_files.extend(list(project_dir.glob("database/*")))
    candidate_files.extend(list(project_dir.glob("database/**/*")))

    for f in candidate_files:
        if f.is_file():
            scanned_text += " " + safe_read_text(f).lower()

    has_db_file = any(project_dir.glob("**/*.db")) or any(project_dir.glob("**/*.sqlite"))
    if has_db_file:
        scanned_text += " sqlite"

    for _, db_info in DATABASE_SIGNATURES.items():
        if any(k in scanned_text for k in db_info["keys"]):
            return {
                "name": db_info["name"],
                "exporter": db_info["exporter"],
                "exporter_desc": db_info["exporter_desc"]
            }

    return {"name": "None", "exporter": None, "exporter_desc": None}

def sanitize_short_name(name: str) -> str:
    """Sanitize directory or project name to clean DNS/Prometheus job label."""
    cleaned = re.sub(r'^\d+[-_]', '', name).lower().replace('_', '-')
    cleaned = re.sub(r'[^a-z0-9-]', '-', cleaned)
    cleaned = re.sub(r'-+', '-', cleaned).strip('-')
    if cleaned.isdigit() or not cleaned:
        cleaned = f"app-{cleaned}" if cleaned else "app"
    return cleaned

def detect_project(project_dir: Path, port_override: Optional[int] = None) -> Dict[str, Any]:
    """Fully detect project architecture, language, database, port, and entrypoints with confidence scoring."""
    project_dir = project_dir.resolve()
    name = project_dir.name
    backend_dir = find_backend_directory(project_dir)

    short_name = sanitize_short_name(name)

    env_vars = load_env_dict(project_dir / ".env")
    evidence: List[str] = []
    confidence = "HIGH"

    # Check live Docker container
    live_container_info = detect_port_from_docker_inspect(project_dir)
    container_name = live_container_info[1] if live_container_info else None

    info: Dict[str, Any] = {
        "path": project_dir,
        "name": name,
        "short_name": short_name,
        "backend_dir": backend_dir,
        "language": "Unknown",
        "framework": "Unknown",
        "entry_file": None,
        "dependency_file": None,
        "database": "None",
        "db_exporter": None,
        "db_exporter_desc": None,
        "port": 8000,
        "is_containerized": (project_dir / "docker-compose.yml").is_file() or (project_dir / "Dockerfile").is_file() or bool(live_container_info),
        "container_name": container_name,
        "has_native_metrics": False,
        "health_endpoint": "/api/health",
        "metrics_path": "/metrics",
        "metrics_library": "Native OpenMetrics Exporter",
        "install_command": "None needed (Built-in High Performance Collector)",
        "confidence": confidence,
        "evidence": evidence
    }

    # 1. Detect Database
    db_res = detect_database(project_dir, backend_dir)
    info["database"] = db_res["name"]
    info["db_exporter"] = db_res["exporter"]
    info["db_exporter_desc"] = db_res["exporter_desc"]
    if db_res["name"] != "None":
        evidence.append(f"Database: {db_res['name']}")

    # 2. Detect Language & Framework
    # 2.1 Node.js / TypeScript
    pkg_json = backend_dir / "package.json"
    if pkg_json.is_file():
        pkg = {}
        try:
            with open(pkg_json, "r", encoding="utf-8") as f:
                pkg = json.load(f)
        except Exception:
            pass

        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        is_ts = (backend_dir / "tsconfig.json").exists() or any(backend_dir.glob("src/*.ts")) or any(backend_dir.glob("*.ts"))
        info["language"] = "TypeScript" if is_ts else "Node.js"
        info["dependency_file"] = pkg_json
        info["metrics_library"] = "Built-in V8 Telemetry / prom-client"
        info["install_command"] = "npm install prom-client"
        evidence.append(f"Found package.json (language: {info['language']})")

        if "@nestjs/core" in deps:
            info["framework"] = "NestJS"
        elif "next" in deps:
            info["framework"] = "Next.js"
        elif "express" in deps:
            info["framework"] = "Express.js"
        elif "fastify" in deps:
            info["framework"] = "Fastify"
        elif "koa" in deps:
            info["framework"] = "Koa"
        elif "react" in deps:
            info["framework"] = "React App"
        else:
            info["framework"] = "Standard HTTP"

        if is_ts:
            candidates = list(backend_dir.glob("src/server.ts")) or list(backend_dir.glob("src/main.ts")) or list(backend_dir.glob("src/index.ts")) or list(backend_dir.glob("server.ts")) or list(backend_dir.glob("main.ts"))
            info["entry_file"] = candidates[0] if candidates else backend_dir / "src/server.ts"
        else:
            main_val = pkg.get("main", "server.js")
            candidates = [backend_dir / main_val, backend_dir / "server.js", backend_dir / "index.js", backend_dir / "app.js"]
            info["entry_file"] = next((c for c in candidates if c.is_file()), backend_dir / "server.js")

    # 2.2 Python
    elif (backend_dir / "requirements.txt").is_file() or (backend_dir / "pyproject.toml").is_file() or any(backend_dir.glob("*.py")):
        info["language"] = "Python"
        info["metrics_library"] = "Built-in WSGI/ASGI Exporter / prometheus-client"
        info["install_command"] = "pip install prometheus-client"
        info["dependency_file"] = backend_dir / "requirements.txt" if (backend_dir / "requirements.txt").is_file() else backend_dir / "pyproject.toml"

        req_text = safe_read_text(info["dependency_file"]) if info["dependency_file"] else ""

        # Django check
        if (project_dir / "manage.py").is_file() or "django" in req_text.lower():
            info["framework"] = "Django"
            wsgi = list(project_dir.glob("**/wsgi.py"))
            info["entry_file"] = wsgi[0] if wsgi else (project_dir / "manage.py")
            evidence.append("Detected Django framework")
        else:
            candidates = [backend_dir / "server.py", backend_dir / "app.py", backend_dir / "main.py"]
            info["entry_file"] = next((c for c in candidates if c.is_file()), None)
            if not info["entry_file"]:
                py_files = list(backend_dir.glob("*.py"))
                info["entry_file"] = py_files[0] if py_files else backend_dir / "app.py"

            code = safe_read_text(info["entry_file"])
            if "streamlit" in req_text.lower() or "streamlit" in code.lower():
                info["framework"] = "Streamlit"
            elif re.search(r'\bFastAPI\b', code, re.IGNORECASE) or "fastapi" in req_text.lower():
                info["framework"] = "FastAPI"
            elif re.search(r'\bFlask\b', code, re.IGNORECASE) or "flask" in req_text.lower():
                info["framework"] = "Flask"
            else:
                info["framework"] = "Standard HTTP"

    # 2.3 Go
    elif (backend_dir / "go.mod").is_file() or any(backend_dir.glob("*.go")):
        info["language"] = "Go"
        info["metrics_library"] = "Native Standard Library Telemetry / client_golang"
        info["install_command"] = "Zero external packages (built into monitoring.go)"
        info["dependency_file"] = backend_dir / "go.mod" if (backend_dir / "go.mod").is_file() else None
        info["entry_file"] = backend_dir / "main.go" if (backend_dir / "main.go").is_file() else (list(backend_dir.glob("*.go"))[0] if list(backend_dir.glob("*.go")) else backend_dir / "main.go")

        code = safe_read_text(info["entry_file"])
        if "gin-gonic" in code:
            info["framework"] = "Gin"
        elif "gofiber" in code:
            info["framework"] = "Fiber"
        else:
            info["framework"] = "net/http"
        evidence.append(f"Detected Go with {info['framework']}")

    # 2.4 Kotlin (Gradle KTS / Ktor / Spring)
    elif any(backend_dir.glob("**/*.kt")) or ((backend_dir / "build.gradle.kts").is_file() and "kotlin" in safe_read_text(backend_dir / "build.gradle.kts")):
        info["language"] = "Kotlin"
        info["dependency_file"] = backend_dir / "build.gradle.kts" if (backend_dir / "build.gradle.kts").is_file() else backend_dir / "build.gradle"
        kt_files = list(backend_dir.glob("**/Application.kt")) or list(backend_dir.glob("**/*.kt"))
        info["entry_file"] = kt_files[0] if kt_files else info["dependency_file"]
        bg_text = safe_read_text(info["dependency_file"]) if info["dependency_file"] else ""
        if "ktor" in bg_text.lower():
            info["framework"] = "Ktor"
        elif "spring" in bg_text.lower():
            info["framework"] = "Spring Boot (Kotlin)"
        else:
            info["framework"] = "Kotlin HTTP Server"
        info["metrics_library"] = "Universal Blackbox HTTP Prober"
        info["install_command"] = "Add micrometer-registry-prometheus to build.gradle.kts"
        evidence.append(f"Detected Kotlin backend with {info['framework']}")

    # 2.5 Java (Maven / Gradle)
    elif (backend_dir / "pom.xml").is_file() or (backend_dir / "build.gradle").is_file() or (backend_dir / "build.gradle.kts").is_file():
        info["language"] = "Java"
        info["framework"] = "Spring Boot"
        is_gradle = (backend_dir / "build.gradle").is_file() or (backend_dir / "build.gradle.kts").is_file()
        info["dependency_file"] = (backend_dir / "build.gradle.kts") if (backend_dir / "build.gradle.kts").is_file() else ((backend_dir / "build.gradle") if is_gradle else (backend_dir / "pom.xml"))
        java_files = list(backend_dir.glob("**/Application.java")) or list(backend_dir.glob("**/*Application.java"))
        info["entry_file"] = java_files[0] if java_files else info["dependency_file"]

        # Check if Spring Boot Actuator & Prometheus are already compiled in
        dep_text = safe_read_text(info["dependency_file"])
        has_actuator = "spring-boot-starter-actuator" in dep_text
        has_micrometer = "micrometer-registry-prometheus" in dep_text

        if has_actuator and has_micrometer:
            info["has_native_metrics"] = True
            info["metrics_path"] = "/actuator/prometheus"
            info["metrics_library"] = "Micrometer Prometheus Registry (Active)"
            info["install_command"] = "Already configured in build file"
        else:
            info["has_native_metrics"] = False
            info["metrics_path"] = "/api"
            info["metrics_library"] = "Universal Blackbox HTTP Prober"
            info["install_command"] = "Add spring-boot-starter-actuator + micrometer-registry-prometheus to pom.xml"

        # Discover actual API routes from Spring controllers
        for ctrl_file in backend_dir.glob("**/*Controller.java"):
            ctrl_text = safe_read_text(ctrl_file)
            m = re.search(r'@(?:RequestMapping|GetMapping)\s*\(\s*(?:value\s*=\s*)?["\']([^"\']+)["\']', ctrl_text)
            if m:
                info["health_endpoint"] = m.group(1)
                evidence.append(f"Discovered endpoint {info['health_endpoint']} from {ctrl_file.name}")
                break

        evidence.append(f"Detected Java Spring Boot (native metrics: {info['has_native_metrics']})")

    # 2.5 Rust
    elif (backend_dir / "Cargo.toml").is_file():
        info["language"] = "Rust"
        info["dependency_file"] = backend_dir / "Cargo.toml"
        info["entry_file"] = backend_dir / "src/main.rs"
        cargo_text = safe_read_text(info["dependency_file"])
        if "axum" in cargo_text:
            info["framework"] = "Axum"
        elif "actix-web" in cargo_text:
            info["framework"] = "Actix-web"
        else:
            info["framework"] = "Rust Web Server"
        info["metrics_library"] = "Universal Blackbox HTTP Prober"
        info["install_command"] = "cargo add actix-web-prom"

    # 2.6 PHP
    elif (backend_dir / "composer.json").is_file() or any(backend_dir.glob("**/*.php")):
        info["language"] = "PHP"
        info["dependency_file"] = backend_dir / "composer.json" if (backend_dir / "composer.json").is_file() else None
        candidates = [backend_dir / "public/index.php", backend_dir / "index.php"]
        info["entry_file"] = next((c for c in candidates if c.is_file()), backend_dir / "index.php")
        comp_text = safe_read_text(info["dependency_file"]) if info["dependency_file"] else ""
        if "laravel" in comp_text:
            info["framework"] = "Laravel"
        elif "symfony" in comp_text:
            info["framework"] = "Symfony"
        else:
            info["framework"] = "Vanilla / Apache"
        info["metrics_library"] = "Universal Blackbox HTTP Prober"
        info["install_command"] = "composer require promphp/prometheus_client_php"

        # Discover PHP routes
        routes = []
        for php_f in [info["entry_file"]] + list(backend_dir.glob("**/*.php")):
            if php_f and php_f.is_file():
                txt = safe_read_text(php_f)
                for rm in re.finditer(r"['\"](/api/[a-zA-Z0-9_\-/]+)['\"]", txt):
                    r_path = rm.group(1)
                    if r_path not in routes and not r_path.endswith('/'):
                        routes.append(r_path)
        if routes:
            info["routes"] = routes
            if "/api/health" in routes:
                info["health_endpoint"] = "/api/health"
            elif routes:
                info["health_endpoint"] = routes[0]
            evidence.append(f"Discovered PHP routes: {', '.join(routes[:4])}")

    # 2.7 C# (.NET)
    elif any(backend_dir.glob("*.csproj")):
        info["language"] = "C#"
        info["framework"] = "ASP.NET Core"
        info["dependency_file"] = list(backend_dir.glob("*.csproj"))[0]
        info["entry_file"] = backend_dir / "Program.cs"
        info["metrics_library"] = "Universal Blackbox HTTP Prober"
        info["install_command"] = "dotnet add package prometheus-net.AspNetCore"

    # 2.8 Ruby
    elif (backend_dir / "Gemfile").is_file():
        info["language"] = "Ruby"
        info["dependency_file"] = backend_dir / "Gemfile"
        gem_text = safe_read_text(info["dependency_file"])
        if "rails" in gem_text:
            info["framework"] = "Ruby on Rails"
            info["entry_file"] = backend_dir / "config/environment.rb"
        else:
            info["framework"] = "Sinatra"
            info["entry_file"] = backend_dir / "app.rb"
        info["metrics_library"] = "Universal Blackbox HTTP Prober"
        info["install_command"] = "gem install prometheus-client"


    # Check if entry file already has /metrics route active
    if info["entry_file"] and info["entry_file"].is_file():
        entry_text = safe_read_text(info["entry_file"])
        if "/metrics" in entry_text or "auto-monitoring" in entry_text:
            info["has_native_metrics"] = True
            evidence.append("Found active /metrics in entry file")

    # 3. Port Resolution Pipeline
    # Priority:
    # 1. Explicit CLI Override (--port)
    # 2. Live Running Docker Container inspection (Ground Truth)
    # 3. .env file BACKEND_PORT
    # 4. docker-compose.yml mapped port
    # 5. Code file listen statements
    # 6. Fallback default: 8000
    if port_override:
        info["port"] = port_override
        evidence.append(f"Port {port_override} overridden via CLI flag")
    elif live_container_info:
        info["port"] = live_container_info[0]
        evidence.append(f"Port {info['port']} verified from live Docker container ({container_name})")
    else:
        env_port = detect_port_from_env(project_dir / ".env")
        if env_port:
            info["port"] = env_port
            evidence.append(f"Port {env_port} discovered from .env file")
        else:
            compose_port = detect_port_from_compose(project_dir, env_vars)
            if compose_port:
                info["port"] = compose_port
                evidence.append(f"Port {compose_port} discovered from docker-compose.yml")
            else:
                candidates = [
                    info["entry_file"],
                    project_dir / "README.md",
                    backend_dir / "src/main/resources/application.properties",
                    backend_dir / "src/main/resources/application.yml",
                    backend_dir / "application.properties",
                    backend_dir / "application.yml",
                    project_dir / "frontend/app.js"
                ]
                for cfg in list(backend_dir.glob("**/application.properties")) + list(backend_dir.glob("**/application.yml")):
                    if cfg.is_file() and cfg not in candidates:
                        candidates.append(cfg)
                code_port = detect_port_from_code([c for c in candidates if c])
                if code_port:
                    info["port"] = code_port
                    evidence.append(f"Port {code_port} extracted from application code")
                else:
                    info["port"] = 8000
                    info["confidence"] = "LOW"
                    evidence.append("Defaulted to 8000 (no explicit port found)")

    # 4. Determine Recommended Scrape Mode
    # If app has native metrics: Scrape via Prometheus directly (/metrics or /actuator/prometheus)
    # If app has no metrics library: Use Universal Blackbox Exporter HTTP Prober
    if info["has_native_metrics"]:
        info["scrape_mode"] = "native"
    else:
        info["scrape_mode"] = "blackbox"

    return info
