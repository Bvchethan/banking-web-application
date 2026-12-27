# NovaBank — Banking Application and DevOps Portfolio

[Open the live application](https://novabanking.duckdns.org) ·
[Sign in](https://novabanking.duckdns.org/login) ·
[Register a demo customer](https://novabanking.duckdns.org/register)

NovaBank is a full-stack demo banking application deployed on AWS EC2 with
Docker Compose, Nginx and HTTPS. It combines customer banking workflows,
role-based administrator access, a Jenkins pipeline and locally verified
monitoring.

New customers intentionally receive **₹5,000 in demo funds** for testing
transfers and transactions. These funds have no real monetary value. This is a
portfolio application with further production hardening tracked below.

The completed stages and their current scope are:

| Stage | Delivered | Status |
| --- | --- | --- |
| Application development | React/Vite frontend, Java 17/Spring Boot backend, REST APIs, MySQL, JPA, JWT and Spring Security | Completed |
| Containerization | Backend and frontend Dockerfiles, MySQL persistence, Compose networking, Nginx routing and restart policies | Completed |
| CI/CD | Jenkins checkout, Maven tests, React build, Docker image creation, Docker Hub publishing and Compose deployment stage | Configured |
| AWS infrastructure | Terraform configuration for EC2, VPC, subnet, Internet Gateway, security groups and IAM; SSM access | Deployed |
| Application deployment | Banking application running on an existing Mumbai EC2 instance using Docker Compose | Verified |
| Domain and HTTPS | DuckDNS domain, Let's Encrypt certificate, HTTP-to-HTTPS redirect and Certbot renewal dry-run | Verified |
| Administrator access | Bootstrap admin creation, BCrypt password storage, ROLE_ADMIN authorization and automatic dashboard redirect | Verified in production |
| Local monitoring | Prometheus, Grafana, cAdvisor, Actuator/Micrometer, dashboard, alert rules and Gmail delivery | Verified locally |
| Lightweight monitoring alternative | Node Exporter, bounded Prometheus, remote-write configuration and Cloud dashboard assets | Prepared and locally tested; deployment paused |

Production runs on a **t3.small with 2 vCPU and 2 GiB RAM** in
`ap-south-1` (Mumbai). The architecture is:

```mermaid
flowchart LR
    browser["Customer / administrator browser"] -->|"HTTPS · DuckDNS domain"| nginx
    subgraph ec2["AWS EC2 · Docker Compose"]
        nginx["Nginx + React static frontend"]
        backend["Spring Boot · Java 17"]
        mysql["MySQL 8.4"]
        volume[("Persistent MySQL volume")]
        nginx -->|"/api/ · internal Docker network"| backend
        backend -->|"JDBC with TLS"| mysql
        mysql --- volume
    end
```

Nginx serves the React application and forwards API requests to the backend.
Axios uses the relative `/api` base URL. Customer and administrator APIs enforce
roles in Spring Security. The frontend also applies route guards.

The repository contains the following application assets:

```text
backend/                  Spring Boot application and Maven tests
frontend/                 React/Vite application and Nginx configuration
database/                 SQL schema, demo data and ER diagram
Jenkinsfile               Build, test, image publishing and deployment pipeline
docker-compose.yml        Local application and monitoring services
```

Additional assets include [Terraform source](terraform/README.md),
[local monitoring setup](monitoring/README.md), `docker-compose.prod.yml` and
`docker-compose.gmail.yml`. Read the [deployment review](docs/deployment-review.md)
before using the production templates; they do not fully represent the live HTTPS
configuration or current Terraform state.

Application features include customer registration and login, account overview,
transaction history, beneficiary management and demo transfers. The administrator
Operations Dashboard currently provides customer totals, transaction totals,
aggregate volume, customer search and a fraud monitoring queue. The backend also
provides administrator transaction-history and search APIs.

Verification has covered:

- Registration, duplicate email/phone rejection and invalid input handling.
- Customer login and the intentional ₹5,000 initial balance.
- Administrator login through the same login page and redirect to `/admin`.
- HTTP 403 responses when a normal customer accesses administrator APIs.
- Customer route guards preventing access to the administrator dashboard.
- Preservation of existing accounts, ownership, balances, beneficiaries and
  transactions during backend deployments.
- A manual MySQL backup with gzip readback, checksum, schema and row-count checks.
  A full restore rehearsal is still pending.

Deployment troubleshooting resolved JDBC authentication with MySQL 8.4 by
requiring TLS, Nginx upstream DNS failures, generated account-number collisions,
outdated container environment settings and a missing HTTPS origin in the CORS
allowlist.

Administrator bootstrap is disabled after successful account creation. The
bootstrap password is absent from the running production backend environment.
Credentials and database backups are private.

The [Jenkins pipeline](Jenkinsfile) builds and tests the backend, builds the
frontend, creates versioned images and publishes them to Docker Hub. Its Compose
deployment stage runs on the Jenkins agent's Docker host. Fully automated
deployment to the AWS instance is a separate pending verification task.

For local development without Compose, use Java 17, Maven, Node.js 22 and
MySQL 8.4. Provide database and JWT settings through your local environment:
`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USERNAME`, `DB_PASSWORD` and
`JWT_SECRET`. Configure MySQL to support the application's required TLS
connection. Keep secrets outside Git.

Start the backend and frontend in separate terminals:

```bash
cd backend
mvn spring-boot:run
```

```bash
cd frontend
npm ci
npm run dev
```

The development frontend is at `http://localhost:5173`; its Vite proxy targets
`http://localhost:8081`. Set `PORT=8081` for the backend when using that proxy,
or align the proxy with your chosen backend port. The Spring Boot default is
8080.

Run the existing backend tests with:

```bash
mvn -f backend/pom.xml test
```

The latest verification completed six Maven tests and isolated end-to-end
registration/login checks against MySQL.

**Monitoring is currently local.** It monitors the local application while
Docker and the computer are running. Production monitoring and Grafana Cloud
onboarding are paused.

```mermaid
flowchart LR
    subgraph local["Local Docker environment"]
        app["Local Spring Boot"] -->|"Actuator / Micrometer"| prometheus["Prometheus"]
        cadvisor["cAdvisor · container metrics"] --> prometheus
        prometheus --> grafana["Grafana · dashboard and alerts"]
    end
    grafana -->|"Authenticated SMTP + STARTTLS"| gmail["Personal Gmail inbox"]
```

The local Spring Boot dashboard has 16 panels for availability, uptime, JVM
memory, CPU, threads, garbage collection, HTTP traffic/errors and HikariCP.
Prometheus collects metrics every 15 seconds.

| Local service | Address |
| --- | --- |
| Banking application | http://localhost:8082 |
| Application health | http://localhost:8081/actuator/health |
| Spring Boot metrics | http://localhost:8081/actuator/prometheus |
| Prometheus targets | http://localhost:9090/targets |
| Grafana dashboard | http://localhost:3000/d/novabank-spring-boot |
| Grafana alert rules | http://localhost:3000/alerting/list |
| cAdvisor | http://localhost:8084 |
| Optional Mailpit test inbox | http://localhost:8025 |

Grafana has eight local alert rules: three existing container rules and five
Spring Boot rules. The five Spring Boot rules cover backend downtime, heap usage
above 85%, mean API latency above one second, API 5xx rates above 5%, and database
pool exhaustion. API latency/error alerts require at least ten requests in five
minutes. Synthetic firing and recovery tests passed.

Real Gmail delivery was verified. The opt-in Gmail Compose override reads an
App Password from a private mounted file outside the repository. The base Compose
configuration uses Mailpit for local email capture. Use the Gmail override when
recreating Grafana to retain real email delivery.

The lightweight alternative was tested locally at approximately 36–39 MiB
combined for Node Exporter and Prometheus across thirteen short samples, with
277 series accepted by a local remote-write receiver. These measurements are
not production peak guarantees. No Cloud stack has been connected.

Remaining work is tracked explicitly:

- Keep monitoring local until production monitoring is separately approved.
- Verify the complete Jenkins-to-EC2 deployment workflow.
- Automate HTTPS certificate renewal; renewal is currently manual.
- Automate DuckDNS updates when the EC2 public IP changes.
- Schedule database backups and conduct a full restore rehearsal.
- Add administrator bank-account totals, per-customer account balances/status,
  account management operations and transaction-history/filter controls.
  These are pending features, not current capabilities.
- Improve incorrect-login HTTP status handling.
- Review unconditional demo customer seeding, startup balance handling and
  production resource/log limits.

The current [ER diagram](database/er-diagram.md), [database schema](database/schema.sql),
[backend dependencies](backend/pom.xml) and [Nginx routing](frontend/nginx.conf)
provide further implementation detail.

