"""Synthetic Traffic Generator & Dashboard Warmer (v3.0).

Simulates realistic, low-overhead HTTP client traffic against local applications
to populate Grafana request rate, status code distribution, and latency percentiles.

Features:
- Multi-endpoint distribution: 70% primary API/health, 20% metrics, 10% 404 simulation
- Real-time terminal progress reporting
- Zero external dependencies (uses standard library threading & urllib)
- Safe timeout handling and error catching
"""

import sys
import time
import random
import threading
import urllib.request
import urllib.error
from typing import Dict, Any, List
from .colors import Colors, log, success, warn, header

def simulate_traffic(
    info: Dict[str, Any],
    duration_sec: int = 15,
    target_rps: int = 10,
    concurrency: int = 2
) -> Dict[str, Any]:
    """Generate concurrent synthetic client traffic against the target application."""
    port = info.get("port", 8080)
    short_name = info.get("short_name", "app")
    base_url = f"http://localhost:{port}"

    health_ep = info.get("health_endpoint", "/api/health")
    if not health_ep.startswith("/"):
        health_ep = "/" + health_ep

    endpoints = [
        (health_ep, 0.70),           # 70% normal application requests
        ("/metrics", 0.20),           # 20% telemetry requests
        ("/api/simulated-404", 0.10)  # 10% 404 errors for realistic status distribution
    ]

    header(f"🚀 SYNTHETIC TRAFFIC SIMULATOR: {short_name} (Port {port})")
    print(f"  Target URL:        {base_url}")
    print(f"  Duration:          {duration_sec} seconds")
    print(f"  Target Throughput: ~{target_rps} requests/second (Concurrency: {concurrency})")
    print(f"  Endpoint Routes:   {health_ep} (70%), /metrics (20%), 404-simulation (10%)")
    print(f"{Colors.DIM}{'-' * 70}{Colors.ENDC}\n")

    stats = {
        "total": 0,
        "status_2xx": 0,
        "status_4xx": 0,
        "status_5xx": 0,
        "errors": 0,
        "latencies": []
    }
    stats_lock = threading.Lock()
    stop_event = threading.Event()

    def worker():
        while not stop_event.is_set():
            # Pick endpoint based on weight
            r = random.random()
            if r < 0.70:
                path = health_ep
            elif r < 0.90:
                path = "/metrics"
            else:
                path = f"/api/simulated-404-{random.randint(1, 99)}"

            url = f"{base_url}{path}"
            t0 = time.time()
            status_code = None

            try:
                req = urllib.request.Request(url, headers={"User-Agent": "UniversalMonitoring-TrafficSim/3.0"})
                with urllib.request.urlopen(req, timeout=3) as resp:
                    status_code = resp.status
            except urllib.error.HTTPError as e:
                status_code = e.code
            except Exception:
                status_code = 0

            latency_ms = (time.time() - t0) * 1000

            with stats_lock:
                stats["total"] += 1
                stats["latencies"].append(latency_ms)
                if status_code and 200 <= status_code < 300:
                    stats["status_2xx"] += 1
                elif status_code and 400 <= status_code < 500:
                    stats["status_4xx"] += 1
                elif status_code and 500 <= status_code < 600:
                    stats["status_5xx"] += 1
                else:
                    stats["errors"] += 1

            # Sleep interval to match target RPS
            sleep_time = (1.0 / max(1, target_rps / concurrency)) * random.uniform(0.7, 1.3)
            time.sleep(max(0.01, sleep_time))

    # Start workers
    threads: List[threading.Thread] = []
    for _ in range(concurrency):
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        threads.append(t)

    # Monitor loop
    start_time = time.time()
    try:
        while time.time() - start_time < duration_sec:
            elapsed = time.time() - start_time
            with stats_lock:
                tot = stats["total"]
                s2 = stats["status_2xx"]
                s4 = stats["status_4xx"]
                lats = stats["latencies"]
                avg_lat = sum(lats) / len(lats) if lats else 0.0

            current_rps = tot / elapsed if elapsed > 0 else 0
            sys.stdout.write(
                f"\r  ⚡ [{elapsed:4.1f}/{duration_sec}s] Sent: {tot:4d} reqs | "
                f"Rate: {current_rps:5.1f} req/s | "
                f"2xx: {Colors.GREEN}{s2}{Colors.ENDC} | "
                f"4xx: {Colors.YELLOW}{s4}{Colors.ENDC} | "
                f"Avg Lat: {avg_lat:5.1f}ms   "
            )
            sys.stdout.flush()
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n  Traffic simulation interrupted by user.")
    finally:
        stop_event.set()
        for t in threads:
            t.join(timeout=1.0)

    total_time = max(0.1, time.time() - start_time)
    lats = stats["latencies"]
    avg_lat = sum(lats) / len(lats) if lats else 0.0
    p95_lat = sorted(lats)[int(len(lats) * 0.95)] if lats else 0.0
    overall_rps = stats["total"] / total_time

    print(f"\n\n{Colors.BOLD}📊 SIMULATION COMPLETE SUMMARY:{Colors.ENDC}")
    print(f"  Total Requests:        {stats['total']}")
    print(f"  Duration:              {total_time:.2f} seconds")
    print(f"  Throughput:            {Colors.GREEN}{overall_rps:.2f} req/s{Colors.ENDC}")
    print(f"  HTTP 2xx (Success):    {Colors.GREEN}{stats['status_2xx']}{Colors.ENDC}")
    print(f"  HTTP 4xx (Simulated):  {Colors.YELLOW}{stats['status_4xx']}{Colors.ENDC}")
    print(f"  HTTP 5xx / Connection: {Colors.RED if stats['status_5xx'] else Colors.DIM}{stats['status_5xx']}{Colors.ENDC}")
    print(f"  Average Latency:       {avg_lat:.2f} ms")
    print(f"  P95 Latency:           {p95_lat:.2f} ms")
    print(f"{Colors.DIM}{'-' * 70}{Colors.ENDC}")
    print(f"  📈 Grafana Dashboard: {Colors.BOLD}http://localhost:3000/d/universal-app-dashboard/universal-multi-app-production-dashboard{Colors.ENDC}")
    print(f"  🎯 Select '{short_name}' in the ($app) dropdown to view live traffic graphs!\n")

    return stats
