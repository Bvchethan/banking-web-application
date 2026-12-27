# NovaBank local monitoring

Monitoring is enabled only on the local Docker environment. The EC2 application
continues to run independently. Grafana Cloud and AWS monitoring rollout are
paused.

The current local stack contains Prometheus, Grafana, cAdvisor and Mailpit.
Spring Boot exports Actuator/Micrometer metrics. Prometheus scrapes the backend,
cAdvisor and itself every 15 seconds. Grafana provisions a 16-panel dashboard
and five Spring Boot rules. Three existing container rules live in the retained
Grafana volume; they are not recreated by these provisioning files.

The five provisioned rules cover backend availability, heap use, API latency,
5xx errors and HikariCP exhaustion. API rules require at least ten requests over
five minutes. The existing Grafana volume and a new empty volume therefore have
different rule counts.

## Local startup

Copy the repository .env.example to .env and supply unique local secrets.
Use the existing Compose project name to retain your existing named volumes.
For the previously verified local project:

    docker compose -p bankingwebapplication build backend frontend
    docker compose -p bankingwebapplication up -d

This starts local services and requires Docker/Linux access for cAdvisor's
privileged host mounts. The reference production Compose file is separate.
Reusing the same Compose project/volumes is important for existing local data.
Do not remove volumes or use compose down -v.

Services:

| Service | Local address |
| --- | --- |
| Grafana | http://localhost:3000 |
| Spring Boot dashboard | http://localhost:3000/d/novabank-spring-boot |
| Prometheus targets | http://localhost:9090/targets |
| Metrics | http://localhost:8081/actuator/prometheus |
| cAdvisor | http://localhost:8084 |
| Mailpit | http://localhost:8025 |

Grafana, Prometheus, cAdvisor and the local MySQL port bind to loopback. The
frontend remains on port 8082. Review port bindings before use on a remote host.

## Gmail SMTP

Mailpit captures email by default. For real local delivery, create a dedicated
Google App Password and run setup-gmail.py interactively inside WSL/Linux.
It uses hidden input and verified STARTTLS on smtp.gmail.com:587.
Settings are stored outside Git under ~/.config/novabank/grafana with private
permissions. Never paste the App Password into chat or an example environment.

After setup, enable the Gmail override:

    docker compose -p bankingwebapplication --env-file .env --env-file "$HOME/.config/novabank/grafana/gmail.env" -f docker-compose.yml -f docker-compose.gmail.yml up -d --no-deps grafana

The base file alone selects Mailpit again. Both firing and recovery emails were
verified locally, and a real Gmail test message was received.
Configure Grafana authentication through its normal local administration
workflow. No Grafana passwords or API tokens are stored in the repository.

## Prepared alternative

lightweight/ contains the separately tested Node Exporter and bounded Prometheus
proposal. It is not started by the root Compose file, and its Cloud token setup
does not deploy anything. It has no active Grafana Cloud connection.
Production activation requires a separate review and explicit approval.
