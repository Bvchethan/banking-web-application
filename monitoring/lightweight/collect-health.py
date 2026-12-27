"""Run once per minute on the Docker host; export state without customer data."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.request
import urllib.error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lines = []
    names = ["banking-backend", "banking-mysql", "banking-frontend"]
    try:
        result = subprocess.run(
            ["docker", "inspect", *names], capture_output=True, text=True, timeout=10
        )
        containers = {c["Name"].lstrip("/"): c for c in json.loads(result.stdout or "[]")}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        containers = {}
    lines.append(f"novabank_docker_inspection_success {int(len(containers) == len(names))}")
    for name in names:
        state = containers.get(name, {}).get("State", {})
        running = bool(state.get("Running"))
        healthy = state.get("Health", {}).get("Status") == "healthy"
        lines.append(f'novabank_container_running{{container="{name}"}} {int(running)}')
        if name == "banking-mysql":
            lines.append(f"novabank_mysql_healthy {int(running and healthy)}")

    # Bridge address is inspected afresh so backend recreation is handled.
    backend = containers.get("banking-backend", {})
    addresses = backend.get("NetworkSettings", {}).get("Networks", {}).values()
    address = next((n["IPAddress"] for n in addresses if n.get("IPAddress")), None)
    status, health = 0, False
    if address:
        try:
            with urllib.request.urlopen(
                f"http://{address}:8080/actuator/health", timeout=5
            ) as response:
                status = response.status
                health = status == 200 and json.load(response).get("status") == "UP"
        except urllib.error.HTTPError as error:
            status = error.code
        except (OSError, ValueError):
            pass
    lines += [
        f"novabank_application_healthy {int(health)}",
        f"novabank_health_http_status {status}",
        f"novabank_health_collection_timestamp_seconds {time.time():.0f}",
    ]
    args.output.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write("\n".join(lines) + "\n")
            out.flush()
            os.fchmod(out.fileno(), 0o644)
            os.fsync(out.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, args.output)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
