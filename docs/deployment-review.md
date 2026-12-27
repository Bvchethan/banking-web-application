# Configuration publication review

Publishing these source files does not deploy the application or monitoring.
The full monitoring stack remains local. No AWS apply/deployment workflow is
included.

The repository Jenkinsfile deploys through the Jenkins agent's Docker host.
The inspected Jenkins job uses the local Docker socket and tracks main.
It also polls SCM, so merging application changes can run the local pipeline.
Review that behavior before merging; a skip-CI commit message is not a reliable
Jenkins deployment guard.

## Production Compose

docker-compose.prod.yml pins the previously verified backend CORS image and
frontend image independently. Administrator bootstrap is disabled and no
bootstrap password is passed to the backend. It publishes only the application's
HTTP port; this checked-in reference file does not include the live EC2 HTTPS
certificate mounts or TLS server configuration.

Do not replace the live EC2 Compose/Nginx files with this template. Preserve the
live TLS configuration and existing Compose project name, network and MySQL volume.
Reconcile any future production changes against the live configuration first.

docker-compose.metrics.yml is a prepared backend metrics/logging override.
It is not activated by the base production file, and publishing it does not
enable production monitoring.

## Terraform

See terraform/README.md. The historical source differs from the live t3.small
deployment. State, provider cache and private variables are excluded from Git.
No Terraform plan or apply is authorized by this publication.

## Files kept private

Environment values, Terraform state/backup/plan files, real tfvars, private keys,
SMTP passwords, Grafana/Cloud tokens, database backups and scratch test data are
not part of this change. Example files contain empty fields or documentation
placeholders. Never commit provider downloads or Python caches.
