"""Infrastructure, Prometheus, and Grafana Management Engine (v3.0).

Features:
- Dual-mode scraping: Native OpenMetrics (/metrics) & Synthetic Blackbox HTTP probing (/probe)
- Dynamic Prometheus discovery with local stack priority & zero hardcoded project paths
- Fast HTTP POST /-/reload lifecycle API calls with dynamic container fallback
- Safe structured PyYAML manipulation preserving configuration integrity
- Non-destructive manifest-based rollback (.monitoring-manifest.json)
- Idempotent target registration & removal
"""

import os
import sys
import json
import shutil
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
from typing import Dict, Any, List, Optional

try:
    import yaml
    HAS_YAML = True
except ImportError:
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyyaml", "--quiet"])
        import yaml
        HAS_YAML = True
    except Exception:
        HAS_YAML = False

from .colors import log, success, warn, error, Colors

def get_central_prometheus_paths(base_dir: Path) -> List[Path]:
    """Find all active central prometheus.yml files with local stack priority."""
    found: List[Path] = []

    # Priority 1: Explicit PROMETHEUS_CONFIG environment variable
    env_prom = os.getenv("PROMETHEUS_CONFIG")
    if env_prom:
        p = Path(env_prom).resolve()
        if p.is_file() and p not in found:
            found.append(p)

    # Priority 2: Current directory and base_dir local stacks
    local_candidates = [
        base_dir / "prometheus" / "prometheus.yml",
        base_dir / "prom-grafana" / "prometheus" / "prometheus.yml",
        base_dir.parent / "prom-grafana" / "prometheus" / "prometheus.yml",
        Path.cwd() / "prometheus" / "prometheus.yml",
        Path.cwd() / "prom-grafana" / "prometheus" / "prometheus.yml"
    ]
    for c in local_candidates:
        if c.is_file() and c.resolve() not in [f.resolve() for f in found]:
            found.append(c.resolve())

    # Priority 3: Dynamic search in sibling directories (generic, no hardcoded project names)
    search_roots = [base_dir, Path.cwd(), base_dir.parent]
    for root in search_roots:
        if not root.is_dir():
            continue
        try:
            for child in root.iterdir():
                if child.is_dir() and not child.name.startswith('.'):
                    candidate = child / "prometheus" / "prometheus.yml"
                    if candidate.is_file() and candidate.resolve() not in [f.resolve() for f in found]:
                        found.append(candidate.resolve())
        except (PermissionError, OSError):
            continue

    return found

def reload_prometheus_lifecycle(port: int = 9090) -> bool:
    """Reload Prometheus configuration dynamically via HTTP POST /-/reload."""
    url = f"http://localhost:{port}/-/reload"
    try:
        req = urllib.request.Request(url, data=b"", method="POST")
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status == 200:
                log("Reloaded Prometheus configuration instantly via /-/reload", Colors.GREEN, "⚡")
                return True
    except (urllib.error.URLError, TimeoutError, OSError):
        pass

    # Fallback to docker container restart if lifecycle endpoint unreachable
    for c_name in ["universal-prometheus", "cyber-viper-prometheus"]:
        try:
            res = subprocess.run(
                ["docker", "restart", c_name],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=8
            )
            if res.returncode == 0:
                log(f"Restarted container '{c_name}' to apply targets", Colors.GREEN, "🔄")
                return True
        except (subprocess.SubprocessError, FileNotFoundError):
            continue

    return False

def _ensure_blackbox_job(scrape_configs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ensure blackbox-http scrape job exists in scrape_configs."""
    bb_job = next((j for j in scrape_configs if isinstance(j, dict) and j.get('job_name') == 'blackbox-http'), None)
    if not bb_job:
        bb_job = {
            'job_name': 'blackbox-http',
            'metrics_path': '/probe',
            'params': {'module': ['http_2xx']},
            'static_configs': [],
            'relabel_configs': [
                {'source_labels': ['__address__'], 'target_label': '__param_target'},
                {'source_labels': ['__param_target'], 'target_label': 'instance'},
                {'target_label': '__address__', 'replacement': 'blackbox-exporter:9115'}
            ]
        }
        scrape_configs.append(bb_job)
    return bb_job

def register_prometheus_safe(info: Dict[str, Any], base_dir: Path, dry_run: bool = False) -> bool:
    """Safely register project into central prometheus.yml using structured PyYAML.
    
    Supports both Native Metrics and Synthetic Blackbox Probing.
    """
    prom_files = get_central_prometheus_paths(base_dir)
    if not prom_files:
        warn("No central prometheus.yml located. Set PROMETHEUS_CONFIG to specify path.")
        return False

    port = info.get("port", 8080)
    job_name = info.get("short_name", info.get("name", "app"))
    scrape_mode = info.get("scrape_mode", "native")
    health_endpoint = info.get("health_endpoint", "/api/health")
    if not health_endpoint.startswith("/"):
        health_endpoint = "/" + health_endpoint

    target_host = f"host.docker.internal:{port}"
    probe_url = f"http://host.docker.internal:{port}{health_endpoint}"
    metrics_path = '/actuator/prometheus' if info.get('language') == 'Java' else '/metrics'

    if dry_run:
        log(f"[DRY-RUN] Would register '{job_name}' (mode: {scrape_mode}, port: {port}) in {len(prom_files)} prometheus.yml file(s)", Colors.CYAN)
        return True

    success_count = 0
    for prom_file in prom_files:
        try:
            content = prom_file.read_text(encoding="utf-8")
        except (PermissionError, FileNotFoundError) as e:
            warn(f"Cannot read {prom_file}: {e}")
            continue

        # 1. ALWAYS sync with File-Based Service Discovery (zero external dependencies, uses standard json)
        targets_dir = prom_file.parent / "targets"
        probes_dir = prom_file.parent / "probes"
        file_sd_written = False

        if targets_dir.is_dir():
            native_target_file = targets_dir / f"{job_name}.json"
            if info.get('has_native_metrics') or info.get('scrape_mode') == 'native':
                native_sd_data = [
                    {
                        "targets": [target_host],
                        "labels": {
                            "app": job_name,
                            "job": job_name,
                            "language": info.get('language', 'unknown').lower(),
                            "database": str(info.get('database', 'none')).split()[0].lower()
                        }
                    }
                ]
                native_target_file.write_text(json.dumps(native_sd_data, indent=2), encoding="utf-8")
                file_sd_written = True
            elif native_target_file.exists():
                try:
                    native_target_file.unlink()
                except OSError:
                    pass

        if probes_dir.is_dir():
            probe_target_file = probes_dir / f"{job_name}.json"
            probe_sd_data = [
                {
                    "targets": [probe_url],
                    "labels": {
                        "app": job_name,
                        "job": job_name
                    }
                }
            ]
            probe_target_file.write_text(json.dumps(probe_sd_data, indent=2), encoding="utf-8")
            file_sd_written = True

        # 2. Update prometheus.yml (via PyYAML if available, or zero-dependency regex fallback)
        if HAS_YAML:
            try:
                data = yaml.safe_load(content) or {}
                if not isinstance(data, dict):
                    data = {}

                scrape_configs = data.setdefault('scrape_configs', [])
                if not isinstance(scrape_configs, list):
                    scrape_configs = []
                    data['scrape_configs'] = scrape_configs

                # Native metrics scrape job (only if application exposes native /metrics or actuator)
                existing_native = next((j for j in scrape_configs if isinstance(j, dict) and j.get('job_name') == job_name), None)
                if info.get('has_native_metrics') or info.get('scrape_mode') == 'native':
                    native_job_data = {
                        'job_name': job_name,
                        'scrape_interval': '10s',
                        'metrics_path': metrics_path,
                        'static_configs': [
                            {
                                'targets': [target_host],
                                'labels': {
                                    'app': job_name,
                                    'language': info.get('language', 'unknown').lower(),
                                    'database': str(info.get('database', 'none')).split()[0].lower()
                                }
                            }
                        ]
                    }
                    if existing_native:
                        existing_native['static_configs'] = native_job_data['static_configs']
                        existing_native['metrics_path'] = metrics_path
                    else:
                        scrape_configs.append(native_job_data)
                elif existing_native:
                    scrape_configs.remove(existing_native)

                # Blackbox HTTP probe registration (always register or update probe target)
                bb_job = _ensure_blackbox_job(scrape_configs)
                bb_statics = bb_job.setdefault('static_configs', [])
                if not isinstance(bb_statics, list):
                    bb_statics = []
                    bb_job['static_configs'] = bb_statics

                existing_probe = next(
                    (sc for sc in bb_statics if isinstance(sc, dict) and
                     (sc.get('labels', {}).get('app') == job_name or sc.get('labels', {}).get('job') == job_name)),
                    None
                )
                probe_entry = {
                    'targets': [probe_url],
                    'labels': {
                        'app': job_name,
                        'job': job_name
                    }
                }
                if existing_probe:
                    existing_probe['targets'] = [probe_url]
                    existing_probe['labels'] = probe_entry['labels']
                else:
                    bb_statics.append(probe_entry)

                # Backup before writing
                prom_bak = prom_file.with_suffix(prom_file.suffix + ".bak")
                if not prom_bak.exists():
                    shutil.copy2(prom_file, prom_bak)

                with open(prom_file, "w", encoding="utf-8") as f:
                    yaml.dump(data, f, default_flow_style=False, sort_keys=False)

                log(f"Configured Prometheus targets for '{job_name}' (Native + Blackbox + File SD) in {prom_file.name}", Colors.GREEN, "✓")
                success_count += 1
            except Exception as e:
                warn(f"Failed to update {prom_file.name} via PyYAML: {e}")
                if file_sd_written:
                    success_count += 1
        else:
            # Zero-dependency Fallback: text / regex replacement
            try:
                import re
                new_content = content
                # 1. Update Blackbox probe target if entry exists for this app
                bb_regex = rf"(targets:\s*\n\s*-\s*)(https?://[^\s\n]+)(\s*\n\s*labels:[\s\S]*?app:\s*{re.escape(job_name)}\b)"
                if re.search(bb_regex, new_content):
                    new_content = re.sub(bb_regex, rf"\g<1>{probe_url}\g<3>", new_content)
                elif "job_name: blackbox-http" in new_content:
                    new_entry = f"  - targets:\n    - {probe_url}\n    labels:\n      app: {job_name}\n      job: {job_name}\n"
                    new_content = re.sub(r"(job_name:\s*blackbox-http[\s\S]*?static_configs:\s*\n)", rf"\g<1>{new_entry}", new_content, count=1)

                # 2. Update Native job target if exists
                if info.get('has_native_metrics') or info.get('scrape_mode') == 'native':
                    native_regex = rf"(job_name:\s*{re.escape(job_name)}[\s\S]*?targets:\s*\n\s*-\s*)([^\s\n]+)"
                    if re.search(native_regex, new_content):
                        new_content = re.sub(native_regex, rf"\g<1>{target_host}", new_content)

                if new_content != content:
                    prom_bak = prom_file.with_suffix(prom_file.suffix + ".bak")
                    if not prom_bak.exists():
                        shutil.copy2(prom_file, prom_bak)
                    prom_file.write_text(new_content, encoding="utf-8")
                    log(f"Configured Prometheus targets for '{job_name}' via regex fallback in {prom_file.name}", Colors.GREEN, "✓")
                    success_count += 1
                elif file_sd_written:
                    log(f"Configured Prometheus dynamic File SD for '{job_name}' in {prom_file.parent.name}/probes", Colors.GREEN, "✓")
                    success_count += 1
            except Exception as e:
                warn(f"Fallback update error for {prom_file.name}: {e}")
                if file_sd_written:
                    success_count += 1

    reload_prometheus_lifecycle()
    return success_count > 0

def unregister_prometheus_safe(info: Dict[str, Any], base_dir: Path, dry_run: bool = False) -> bool:
    """Safely remove a project's scrape targets from prometheus.yml and File SD."""
    prom_files = get_central_prometheus_paths(base_dir)
    job_name = info.get("short_name", info.get("name", "app"))

    if dry_run:
        log(f"[DRY-RUN] Would remove job '{job_name}' from {len(prom_files)} prometheus.yml file(s)", Colors.CYAN)
        return True

    for prom_file in prom_files:
        try:
            # 1. Unconditionally remove from file_sd directories
            targets_dir = prom_file.parent / "targets"
            probes_dir = prom_file.parent / "probes"
            for d in [targets_dir, probes_dir]:
                if d.is_dir():
                    tf = d / f"{job_name}.json"
                    if tf.is_file():
                        try:
                            tf.unlink()
                        except Exception:
                            pass

            content = prom_file.read_text(encoding="utf-8")
            if HAS_YAML:
                data = yaml.safe_load(content)
                if isinstance(data, dict) and 'scrape_configs' in data and isinstance(data['scrape_configs'], list):
                    scrape_configs = data['scrape_configs']
                    # Remove native job
                    scrape_configs = [j for j in scrape_configs if not (isinstance(j, dict) and j.get('job_name') == job_name)]

                    # Remove blackbox target entry
                    bb_job = next((j for j in scrape_configs if isinstance(j, dict) and j.get('job_name') == 'blackbox-http'), None)
                    if bb_job and isinstance(bb_job.get('static_configs'), list):
                        bb_job['static_configs'] = [
                            sc for sc in bb_job['static_configs']
                            if not (isinstance(sc, dict) and (sc.get('labels', {}).get('app') == job_name or sc.get('labels', {}).get('job') == job_name))
                        ]

                    data['scrape_configs'] = scrape_configs
                    with open(prom_file, "w", encoding="utf-8") as f:
                        yaml.dump(data, f, default_flow_style=False, sort_keys=False)
            else:
                # Regex removal fallback
                import re
                new_content = content
                bb_entry_regex = rf"\s*-\s*targets:\s*\n\s*-\s*https?://[^\s\n]+\s*\n\s*labels:\s*\n\s*app:\s*{re.escape(job_name)}\s*\n\s*job:\s*{re.escape(job_name)}"
                new_content = re.sub(bb_entry_regex, "", new_content)
                native_job_regex = rf"- job_name:\s*{re.escape(job_name)}[\s\S]*?(?=\n- job_name|\Z)"
                new_content = re.sub(native_job_regex, "", new_content)
                if new_content != content:
                    prom_file.write_text(new_content, encoding="utf-8")

            success(f"Removed '{job_name}' from {prom_file.name} and dynamic discovery")
        except Exception as e:
            warn(f"Could not remove from {prom_file.name}: {e}")

    reload_prometheus_lifecycle()
    return True

def base_dir_find_dashboard(start_dir: Path) -> Optional[Path]:
    """Find the master universal-app-dashboard.json across directories."""
    candidates = [
        start_dir / "prom-grafana/grafana/provisioning/dashboards/universal-app-dashboard.json",
        start_dir.parent / "prom-grafana/grafana/provisioning/dashboards/universal-app-dashboard.json",
        start_dir / "grafana/provisioning/dashboards/universal-app-dashboard.json",
        start_dir.parent / "grafana/provisioning/dashboards/universal-app-dashboard.json"
    ]
    for p in candidates:
        if p.is_file():
            return p.resolve()
    return None

def generate_bundle(info: Dict[str, Any], output_dir: Path, dry_run: bool = False):
    """Generate standalone project monitoring/ bundle with explicit manifest."""
    bundle_dir = output_dir / "monitoring"

    if dry_run:
        log(f"[DRY-RUN] Would generate standalone monitoring/ bundle in {info['name']}/", Colors.CYAN)
        return

    os.makedirs(bundle_dir / "prometheus", exist_ok=True)
    os.makedirs(bundle_dir / "grafana/provisioning/datasources", exist_ok=True)
    os.makedirs(bundle_dir / "grafana/provisioning/dashboards", exist_ok=True)

    manifest_files: List[str] = [
        "prometheus/prometheus.yml",
        "grafana/provisioning/datasources/datasource.yml",
        "grafana/provisioning/dashboards/dashboard.yml"
    ]

    metrics_path = '/actuator/prometheus' if info.get('language') == 'Java' else '/metrics'
    short_name = info.get('short_name', 'app')
    port = info.get('port', 8080)
    lang = info.get('language', 'unknown').lower()

    prom_yml = f"""global:
  scrape_interval: 10s

scrape_configs:
  - job_name: 'prometheus'
    static_configs:
      - targets: ['localhost:9090']

  - job_name: '{short_name}'
    metrics_path: '{metrics_path}'
    static_configs:
      - targets: ['backend:{port}']
        labels:
          app: '{short_name}'
          language: '{lang}'
"""
    (bundle_dir / "prometheus/prometheus.yml").write_text(prom_yml, encoding="utf-8")

    ds_yml = """apiVersion: 1
datasources:
  - name: Prometheus
    uid: prometheus
    type: prometheus
    access: proxy
    url: http://prometheus:9090
    isDefault: true
    editable: true
"""
    (bundle_dir / "grafana/provisioning/datasources/datasource.yml").write_text(ds_yml, encoding="utf-8")

    dash_yml = f"""apiVersion: 1
providers:
  - name: '{short_name}'
    orgId: 1
    folder: ''
    type: file
    disableDeletion: false
    updateIntervalSeconds: 10
    options:
      path: /etc/grafana/provisioning/dashboards
"""
    (bundle_dir / "grafana/provisioning/dashboards/dashboard.yml").write_text(dash_yml, encoding="utf-8")

    # Master dashboard placement in provisioning/dashboards/
    master_dash = base_dir_find_dashboard(output_dir)
    if master_dash and master_dash.is_file():
        target_dash = bundle_dir / "grafana/provisioning/dashboards/universal-app-dashboard.json"
        shutil.copy2(master_dash, target_dash)
        manifest_files.append("grafana/provisioning/dashboards/universal-app-dashboard.json")

    manifest_data = {
        "generator": "Universal Monitoring Engine v3.0",
        "project": info.get("name", "app"),
        "files": manifest_files
    }
    (bundle_dir / ".monitoring-manifest.json").write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")
    success(f"Generated standalone monitoring/ bundle with manifest in {info.get('name', 'project')}/")

def revert_bundle(info: Dict[str, Any], dry_run: bool = False) -> bool:
    """Safely remove only files recorded in .monitoring-manifest.json."""
    project_path = info.get("path")
    if not project_path:
        return False
    mon = Path(project_path) / "monitoring"
    if not mon.is_dir():
        return False

    manifest_file = mon / ".monitoring-manifest.json"
    if not manifest_file.is_file():
        log("No .monitoring-manifest.json found; skipping folder removal to protect user files.", Colors.YELLOW, "🛡️")
        return False

    try:
        manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
        created_files = manifest_data.get("files", [])
    except Exception:
        created_files = []

    if dry_run:
        log(f"[DRY-RUN] Would remove {len(created_files)} tool-generated files from monitoring/", Colors.CYAN)
        return True

    # Delete recorded files only
    for rel_path in created_files:
        f = mon / rel_path
        if f.is_file():
            try:
                f.unlink()
            except Exception:
                pass

    try:
        manifest_file.unlink()
    except Exception:
        pass

    # Clean up empty directories bottom-up
    for root, dirs, files in os.walk(str(mon), topdown=False):
        p = Path(root)
        if p != mon:
            try:
                if not any(p.iterdir()):
                    p.rmdir()
            except Exception:
                pass

    if mon.is_dir() and not any(mon.iterdir()):
        try:
            mon.rmdir()
            success("Removed empty monitoring/ folder")
        except Exception:
            pass
    else:
        log("Preserved custom user files inside monitoring/ directory", Colors.GREEN, "✓")

    return True

def configure_alert_webhook(webhook_url: str, base_dir: Path) -> bool:
    """Configure Discord, Slack, or generic webhook in Alertmanager."""
    alertmanager_candidates = [
        base_dir / "prometheus" / "alertmanager.yml",
        base_dir / "prom-grafana" / "prometheus" / "alertmanager.yml",
        base_dir.parent / "prom-grafana" / "prometheus" / "alertmanager.yml",
        Path.cwd() / "prometheus" / "alertmanager.yml",
        Path.cwd() / "prom-grafana" / "prometheus" / "alertmanager.yml"
    ]
    am_file = next((f for f in alertmanager_candidates if f.is_file()), None)
    if not am_file:
        warn("No alertmanager.yml file located.")
        return False

    config = {
        "global": {
            "resolve_timeout": "5m"
        },
        "route": {
            "group_by": ["alertname", "app"],
            "group_wait": "10s",
            "group_interval": "10s",
            "repeat_interval": "1h",
            "receiver": "default-receiver"
        },
        "receivers": [
            {
                "name": "default-receiver",
                "webhook_configs": [
                    {
                        "url": webhook_url,
                        "send_resolved": True
                    }
                ]
            }
        ]
    }

    try:
        with open(am_file, "w", encoding="utf-8") as f:
            yaml.dump(config, f, default_flow_style=False, sort_keys=False)
        success(f"Configured Alertmanager webhook ({webhook_url[:35]}...) in {am_file.name}")

        # Reload Alertmanager
        url = "http://localhost:9093/-/reload"
        try:
            req = urllib.request.Request(url, data=b"", method="POST")
            with urllib.request.urlopen(req, timeout=3) as resp:
                if resp.status == 200:
                    log("Reloaded Alertmanager instantly via /-/reload", Colors.GREEN, "⚡")
                    return True
        except Exception:
            pass
        return True
    except Exception as e:
        error(f"Failed to update {am_file.name}: {e}")
        return False

