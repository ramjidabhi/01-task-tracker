#!/usr/bin/env python3
"""Universal Monitoring CLI Runner.
Can be executed from:
- The workspace root: python auto_monitoring.py [project] --apply
- Inside any project folder: python auto_monitoring.py --apply
- Apply to all workspace projects: python auto_monitoring.py --all --apply
"""
import sys
from pathlib import Path

cur = Path(__file__).resolve().parent
prom_dirs = [cur / "prom-grafana", cur.parent / "prom-grafana", cur.parent.parent / "prom-grafana", cur]
found = next((d for d in prom_dirs if (d / "monitoring_cli.py").is_file()), None)

if found:
    if str(found) not in sys.path:
        sys.path.insert(0, str(found))
    from monitoring_cli import main
    if __name__ == "__main__":
        main()
else:
    print("Error: Could not locate prom-grafana/monitoring_cli.py")
    sys.exit(1)
