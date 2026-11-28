# 🚀 Universal Prometheus & Grafana Monitoring Hub (`prom-grafana` v3.0)

A production-grade, self-contained **Observability, Metrics, and Alerting Suite** built for multi-language projects across DevOps workspaces.

---

## 📁 Directory Architecture

```
prom-grafana/
├── docker-compose.yml              # Prometheus (:9090), Grafana (:3000), Blackbox (:9115), Alertmanager (:9093), cAdvisor (:8080)
├── requirements.txt                # pyyaml>=6.0
├── start-monitoring.bat            # 1-Click Windows launcher (docker compose up -d)
├── stop-monitoring.bat             # 1-Click Windows stopper (docker compose down)
├── monitoring_cli.py               # Production CLI & Automation Engine (v3.0)
├── run_tests.py                    # Automated Test Runner (18 Unit & Integration tests)
├── monitoring_core/                # Modular Engine
│   ├── detector.py                 # Stack, compose port, AST signatures, and database detector
│   ├── telemetry_templates.py      # Standalone monitoring.js / monitoring.py / monitoring.go with Histograms
│   ├── injector.py                 # Safe Python AST validation & boundary marker hooks
│   ├── infra.py                    # Structured PyYAML, /-/reload API, and Blackbox Exporter integration
│   └── colors.py                   # ANSI terminal styling
├── tests/                          # Automated Pytest / Unittest Suite
│   ├── test_detector.py            # Language, framework, port, and compose tests
│   ├── test_injector.py            # Python AST, Node, Go injection & idempotency tests
│   ├── test_infra.py               # YAML registration, blackbox probing, and manifest tests
│   ├── test_telemetry.py           # OpenMetrics histogram and metric syntax tests
│   └── test_e2e.py                 # Full lifecycle end-to-end simulation
├── prometheus/
│   ├── prometheus.yml              # Scrape targets with lifecycle, native metrics & blackbox-http
│   ├── alert_rules.yml             # ServiceDown, HighHttpErrorRate, HighLatencyP95, HighMemoryUsage
│   └── alertmanager.yml            # Alert routing & notification policies
└── grafana/
    └── provisioning/
        ├── datasources/
        │   └── datasource.yml      # Explicit uid: prometheus (Default)
        └── dashboards/
            ├── dashboard.yml       # Auto-provisions dashboards at root level (folder: '')
            ├── universal-app-dashboard.json  # Multi-App Golden Signals (timeseries/stat)
            └── nodejs-dashboard.json         # Modernized Node.js V8 Runtime Telemetry
```

---

## ⚡ Quick Start & CLI Capabilities

### 1. Launch Observability Stack
```bash
# Windows
start-monitoring.bat

# Linux / WSL
docker compose up -d
```
* **Grafana**: [http://localhost:3000](http://localhost:3000) (Login: `admin` / `admin`)
* **Prometheus Targets**: [http://localhost:9090/targets](http://localhost:9090/targets)
* **Blackbox Exporter**: [http://localhost:9115](http://localhost:9115)
* **Alertmanager**: [http://localhost:9093](http://localhost:9093)

---

### 2. Comprehensive CLI Commands

| Command | Action |
|---|---|
| `python monitoring_cli.py [dir]` | Detects project stack, framework, port, and recommends configuration |
| `python monitoring_cli.py [dir] --apply` | Injects telemetry, registers Prometheus scrape target, and provisions bundle |
| `python monitoring_cli.py [dir] --simulate-traffic` | Generates concurrent simulated client traffic to warm Grafana dashboards |
| `python monitoring_cli.py [dir] --verify` | Queries live metrics endpoint, Prometheus `/api/v1/targets`, and Grafana health |
| `python monitoring_cli.py --diagnose` | Audits port bindings (9090, 3000, 9115, etc.) and active Docker containers |
| `python monitoring_cli.py --ci` | Executes automated CI/CD Quality Gate (18 unit tests + stack audit) |
| `python monitoring_cli.py --set-webhook <URL>` | Configures Discord, Slack, or generic webhook in Alertmanager |
| `python monitoring_cli.py [dir] --dry-run` | Previews changes without touching any files on disk |
| `python monitoring_cli.py [dir] --revert` | Restores original source code from backup, unregisters target, cleans bundle |
| `python monitoring_cli.py --all --workspace .. --apply` | Automatically monitors all valid workspace projects |
| `python run_tests.py` | Executes complete test suite (18 unit & integration tests) |

---

## 🛠️ Key Architectural Pillars (v3.0)

### 1. Dual-Mode Universal Observability
- **Native OpenMetrics Telemetry**: For Python, Node.js, and Go, in-app telemetry exports process CPU, resident memory, and HTTP latency histograms.
- **Universal CNCF Blackbox Probing**: For pre-compiled languages or applications without in-app metrics (Java Spring Boot, PHP, Rust, C#, etc.), the CNCF Blackbox Exporter (`prom/blackbox-exporter:v0.25.0`) performs sub-second HTTP probes (`/probe?module=http_2xx`), providing 100% universal Golden Signals (availability `probe_success`, HTTP latency `probe_duration_seconds`, HTTP status codes) without touching project source code.

### 2. Safe Python AST Injection & Pre-Write Validation
- Uses Python's standard `ast` module to locate application instantiation nodes (`Flask`, `FastAPI`).
- Performs pre-write abstract syntax tree parsing (`ast.parse`) on modified code before touching disks. If syntax or indentation checks fail, the operation aborts immediately, guaranteeing zero broken code files.

### 3. Idempotent Target Management & Fast Lifecycle Reload
- Safe structured PyYAML manipulation prevents duplicate scrape jobs or probe entries.
- Configuration updates are applied instantly in sub-second time via Prometheus's HTTP POST `/-/reload` lifecycle endpoint.

### 4. Non-Destructive Manifest-Based Rollback
- Every generated file is tracked in `.monitoring-manifest.json`.
- Running `--revert` or `--rollback` restores the original source file from backup and deletes only tool-generated files, preserving custom user code.

### 5. Verified Multi-Project Test Suite
- Includes 18 automated unit and integration tests covering language detection, Docker Compose port discovery, syntax validation, PyYAML manipulation, and end-to-end lifecycle simulation.
