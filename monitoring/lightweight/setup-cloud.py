"""Prepare private remote-write configuration. Sends nothing to Grafana Cloud."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlparse


def write(directory, name, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as output:
        temporary = Path(output.name)
        try:
            output.write(data)
            output.flush()
            os.fchmod(output.fileno(), 0o440)
            os.fsync(output.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, directory / name)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path,
                        default=Path.home() / ".config/novabank/metrics")
    parser.add_argument("--environment", choices=["local", "production"], default="local")
    args = parser.parse_args()
    if sys.platform != "linux" or not sys.stdin.isatty():
        parser.error("Run interactively in a WSL/Linux terminal so the token stays hidden.")
    url = input("Grafana Cloud Prometheus remote-write URL: ").strip()
    parsed = urlparse(url)
    if (parsed.scheme != "https" or not parsed.hostname
            or not parsed.hostname.endswith(".grafana.net")
            or parsed.path != "/api/prom/push" or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        parser.error("Use the HTTPS Prometheus remote-write URL from your Grafana Cloud stack.")
    username = input("Hosted metrics instance ID: ").strip()
    if not re.fullmatch(r"[0-9]+", username):
        parser.error("The hosted metrics instance ID must be numeric.")
    token = getpass.getpass("Access policy token with metrics:write (hidden): ").strip()
    if not token or any(c.isspace() for c in token):
        parser.error("Enter a non-empty metrics-write token without whitespace.")
    directory = args.directory.expanduser().resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    base = Path(__file__).with_name("prometheus.yml").read_text()
    base, count = re.subn(
        r"(?m)^    environment: production$",
        f"    environment: {args.environment}", base,
    )
    if count != 1:
        parser.error("Expected exactly one environment label in the metrics template.")
    remote = (
        "\nremote_write:\n"
        f"  - url: {json.dumps(url)}\n"
        "    basic_auth:\n"
        f"      username: {json.dumps(username)}\n"
        "      password_file: /run/secrets/cloud_token\n"
        "    queue_config:\n"
        "      min_shards: 1\n"
        "      max_shards: 1\n"
        "      capacity: 1000\n"
        "      max_samples_per_send: 500\n"
    )
    write(directory, "cloud.yml", base + remote)
    write(directory, "token", token)
    print(f"Private files saved to {directory}. Secret group ID: {(directory / 'token').stat().st_gid}")
    print("No data has been transmitted. Validate with promtool before starting the collector.")


if __name__ == "__main__":
    main()
