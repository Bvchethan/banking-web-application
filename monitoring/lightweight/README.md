# Lightweight NovaBank monitoring

Prepared for t3.small. This alternative is paused. The active monitoring setup
remains local. Production deployment requires explicit approval.

## Components and limits

- Node Exporter: host CPU, RAM, swap, pressure, disk and textfile health metrics.
  Read-only host mounts and host PID namespace, no Docker socket or published
  ports. Limit 64 MiB and 0.15 CPU.
- Prometheus: 60-second scrapes, two targets, filtered metrics, one remote-write
  shard. Limit 192 MiB and 0.25 CPU. Retention six hours / 256 MB of sample blocks.
  WAL and head data are additional: budget at least 1 GiB disk.
- A host Python oneshot every minute inspects Docker state and probes Actuator
  health. It exports status and timestamps, not customer data.
- Grafana Cloud provides private dashboards and remote alert evaluation.

Limits are ceilings, not safety guarantees. Stop rollout if MemAvailable stays
below 250 MiB for 60 seconds, swap activity persists, OOM occurs, application
latency degrades, or health fails. Do not automatically tune banking memory limits.

## Backend metrics

The existing image includes Micrometer. docker-compose.metrics.yml enables
health,prometheus and hides health details. Source application.yml has matching
defaults. Existing security role restrictions are retained.

After approval, merge the override with the LIVE production Compose file.
Preserve its HTTPS mounts and image pin. Recreate only backend with --no-deps,
--no-build and --pull never. Never replace the live Compose file with the local
version, which has different frontend configuration.

The generic exception handler can turn unexposed Actuator paths into HTTP 500.
Changing that general error behavior is outside this fix.
Actuator is outside the frontend /api/ route. Keep backend ports unpublished.

## Private cloud configuration

Select a Grafana Cloud Free stack and obtain its hosted Prometheus remote-write
URL, numeric instance ID and a stack-scoped metrics:write token.
Run setup-cloud.py interactively on the Docker host. It defaults to local labels;
use --environment production only for an approved production rollout.
It stores private config
and token outside Git using hidden input, and sends no network requests.
Never paste tokens into chat.

Provide these variables in a protected environment file outside Git:

    BANKING_NETWORK=banking-app_default
    NOVABANK_TEXTFILE_DIR=/var/lib/novabank-monitoring/textfile
    NOVABANK_CLOUD_CONFIG_FILE=/root/.config/novabank/metrics/cloud.yml
    NOVABANK_CLOUD_TOKEN_FILE=/root/.config/novabank/metrics/token
    NOVABANK_SECRET_GID=0

Paths/group must match the setup user. Prometheus joins the file's supplemental
group to read the mounted config and token. Validate using actual host paths:

    docker compose --env-file /path/to/private.env -p novabank-monitoring -f monitoring/lightweight/compose.yml config --quiet
    docker compose --env-file /path/to/private.env -p novabank-monitoring -f monitoring/lightweight/compose.yml run --rm --no-deps --entrypoint /bin/promtool prometheus check config /run/secrets/cloud_config

## Staged rollout, after approval

1. Verify a MySQL backup; record database and infrastructure fingerprints.
2. Apply only the backend metrics override. Check health, metrics, existing-user
   login, role restrictions and unchanged account balances.
3. Copy collect-health.py to /opt/novabank-monitoring. Create the textfile
   directory and review service/timer paths before installing them. Validate
   failed-check metrics and the freshness timestamp.
4. Start only node-exporter and observe memory/CPU/application health.
5. Start only prometheus, verify targets and remote-write success, and observe
   available RAM, queue behavior and WAL storage.
6. Import dashboard.json into Grafana Cloud, choosing hosted Prometheus.
   Create Grafana-managed rules from alerts.yml expressions, retaining pending
   periods and thresholds. Configure missing monitoring data to alert.
7. Set up a hosted email contact point to your Gmail inbox, attach the rules,
   and test it. Hosted email does not inherit local Gmail SMTP/App Password.
8. Verify the heartbeat detects stale health collection. Simulate outages
   locally; never stop production MySQL to test an alert.

Container metrics report running state. MySQL health uses its existing Docker
healthcheck. Actuator health includes the database connection. Spring HTTP
metrics do not include Nginx-generated 502/504 responses; those require a
separately reviewed log or HTTP probe integration.

## Privacy, retention and rollback

Metrics use an allowlist; application logs and customer records are not shipped.
No host ports are published. Remote write uses HTTPS certificate verification.
Exporter host mounts have security implications and require deployment review.
Newly mounted disks may require exporter recreation.

Monitoring logs rotate at 5 MB x 2. The metrics override prepares backend
rotation at 10 MB x 3 for its already-required recreation. Other banking services
require separate recreation review. Do not change Docker daemon defaults.
Rollback stops only this project's two monitoring containers and health timer,
preserving metrics_data and all banking volumes. Avoid compose down, Docker
pruning and volume removal.

## Cost and remaining verification

No new EC2/EBS allocation is planned. Existing list-price baseline is about
$21.37/month for continuous compute, public IPv4 and 15 GiB gp3.
Grafana Cloud Free advertises 10,000 active series and 14-day metrics retention.
The scrape limits allow at most 3000 retained source samples per scrape, but
verify actual Cloud active series and label churn. Do not auto-upgrade plans.

AWS data transfer and T3 Unlimited CPU credits can add usage charges. Measure
encoded remote-write bytes and sustained CPU before claiming zero added cost.
There is no software licence charge for the collector/exporter.

Grafana Cloud ingestion, account permissions, dashboard import and hosted email
delivery require a real Cloud stack and have not been verified by local tests.
Local WSL/Docker metrics cannot establish EC2 peak usage.

## Local verification

- The cached production image with disposable MySQL reproduced metrics HTTP 500
  under health-only exposure. Health,prometheus returned HTTP 200 and JVM metrics.
- Unauthenticated customer APIs and unexposed env remained HTTP 403.
- Registration, fresh login and the INR 5000 balance passed against test data.
- Six existing Maven tests passed.
- promtool validated the complete scrape config and seven alert expressions.
- Synthetic CPU, RAM, disk, 5xx and low-traffic tests passed.
- Host health fixtures covered healthy, stopped and missing containers.
- Both scrape targets were UP; a local remote-write receiver accepted 277 series.
  This receiver used HTTP on an isolated network with a dummy token. The real
  Cloud setup requires HTTPS and certificate verification.
- Thirteen samples recorded Node Exporter at 7.17–10.61 MiB and Prometheus at
  26.20–30.71 MiB, roughly 36–39 MiB combined. Prometheus CPU ranged from 0.30%
  to 7.44% of one core. These are short WSL measurements, not EC2 peak guarantees.
- This WSL host cannot route directly to Docker engine bridge addresses, so HTTP
  verification used container namespaces. The host health script needs native
  Docker bridge reachability, as expected on the EC2 Linux host.

Sources: https://grafana.com/pricing/ and https://aws.amazon.com/ec2/pricing/on-demand/
