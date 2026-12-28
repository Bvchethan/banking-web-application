# Jenkins to the existing EC2 instance

Status: prepared locally; production activation and the first real deployment require approval.
Monitoring remains local. No new EC2 instance, instance upgrade, Terraform apply,
SSH access, security-group change or production monitoring service is required.

Local verification passed 32 Node tests (17 existing health checks and 15 new SSM
controller tests) and 17 isolated Python payload tests. The prepared read-only
payload also passed on the actual EC2 instance. The pinned AWS CLI helper and its
stdin-to-private-tmpfs credential transport were tested locally using dummy values.
No production image, Compose file, database or IAM identity was changed by those tests.

The inspected instance is `i-06ef89ca10bd87c7f` in `ap-south-1`. SSM is online.
The live project is `banking-app` in `/home/ec2-user/banking-app`. Its actual files are:

- `docker-compose.prod.yml`
- `docker-compose.https.yml`
- Host-mounted `default.conf`, `certbot/conf` and `certbot/www`

Do not upload the repository's production Compose reference over those live files.
The live HTTPS overrides and host-mounted Nginx configuration are essential.

## Pipeline behavior

Normal builds retain their existing local deployment and local health gate.
`DEPLOY_TO_EC2` defaults to `false`. When explicitly selected, Jenkins waits for a
production approval after local tests and health checks pass. Only then does it
bind the new secret-file credential `aws-ec2-deploy` and run:

```sh
node scripts/deploy-ec2.cjs --image-tag "$BUILD_NUMBER" --apply
```

The controller uses the pinned official AWS CLI Docker image, so the Jenkins
container needs no AWS CLI installation. Credentials pass through stdin into a
private temporary filesystem; no Jenkins home or AWS credential directory is
mounted into the helper. Existing Jenkins credentials are not replaced.

Through SSM `AWS-RunShellScript`, the remote Python payload:

1. Checks the existing project, containers, database health, backend health,
   HTTPS response, redirect, TLS mounts, live credential consistency and disabled
   administrator bootstrap. It stops below 384 MiB available RAM or 2 GiB free disk.
2. Records database data/schema hashes, the MySQL container and mounts, and
   protected configuration/certificate metadata. A host lock prevents overlap.
3. Creates a private MySQL backup and verifies gzip readback and a checksum.
   It saves the original production Compose file and the pre-deployment baseline.
4. Pulls only the two verified app images, resolves their immutable digests and
   validates that the proposed Compose change affects only those two image values.
5. Atomically pins those image digests in the live production Compose file,
   retaining its ownership and permissions. Both live Compose files remain in use.
6. Runs only `up -d --no-build --no-deps backend frontend` for project `banking-app`.
   MySQL is not recreated; no volume or database deletion command exists.
7. Requires three stable probes for the actual image IDs, backend `UP`, HTTPS
   React page and JavaScript bundle, API authorization and HTTP-to-HTTPS redirect.
8. Compares all database data and schema, MySQL identity/mounts, live credentials,
   protected configuration and certificate metadata with the pre-deployment baseline.

Application containers may briefly be unavailable during recreation; this is not
a zero-downtime deployment. No extra application instance is started on the small host.

Any failed backup, uncertain state or unexpected banking-data change stops the
job. Database restoration and image rollback are never attempted automatically.
A failed or timed-out SSM command must be inspected before retrying, because a
controller-side timeout does not prove the remote command has stopped.

## Dedicated AWS access, not yet configured

Jenkins currently has no AWS deployment credential. Do not copy the workstation's
administrator credentials or modify the EC2 instance's working SSM role.

After approval, use a dedicated deployment identity. The reviewed policy template
is [ec2-deploy-policy.example.json](../jenkins/ec2-deploy-policy.example.json).
Replace `REPLACE_WITH_ACCOUNT_ID` before attaching it. It permits sending only
`AWS-RunShellScript` commands to the existing instance, plus regional status/result
reads. It does not permit creating, stopping or terminating EC2 resources, changing
IAM, deleting volumes or administering other instances.

SSM shell commands run with powerful host access. Protect repository write access,
Jenkins build/approval permissions and this credential accordingly. Rotate the
dedicated key or session credential through the normal credential process.

Store the credential in Jenkins as a **Secret file** with ID `aws-ec2-deploy`.
Its AWS shared-credentials INI file must have a `[default]` profile containing the
dedicated access key/secret and, for temporary credentials, the session token.
Create/save/upload the actual file privately, outside Git; never paste it in chat
or commit it. Temporary credentials must remain valid throughout deployment.

## Read-only preflight and local tests

With the dedicated credential bound in Jenkins, this performs inspection only:

```sh
node scripts/deploy-ec2.cjs --image-tag "$BUILD_NUMBER" --check-only
```

For diagnostic use with an already authenticated AWS CLI, render the read-only
SSM request to a private local JSON file, then submit it with `ssm send-command`.
`--render-check-only` cannot render an applying deployment:

```sh
node scripts/deploy-ec2.cjs --image-tag 17 --render-check-only
```

No image is pulled and no production file or container is changed in preflight mode.

Local tests (the Python tests use Linux/WSL temporary fixtures):

```sh
node --test scripts/deploy-ec2.test.cjs scripts/verify-deployment.test.cjs
node scripts/test-ec2-payload.cjs
python3 -B scripts/test_ec2_deploy.py
```

The payload tests also run in Jenkins using a local, network-isolated Python test
container with temporary fixtures. That helper runs as an unprivileged user, has
no Docker socket, credentials, host mounts or AWS access, and starts no real app
or database containers. The AWS CLI helper is used only for an explicitly enabled
production stage, not for routine local monitoring.

## First deployment and recovery approval

Before activation, approve the dedicated AWS identity/credential and reviewed
pipeline publication. Then run a new Jenkins build with `DEPLOY_TO_EC2=true`,
approve its production gate and verify the actual production stage result.
Check login using an existing demo customer without creating new bank records.
Do not call the end-to-end production workflow verified until that real run succeeds.

Backups are under `/home/ec2-user/banking-app/backups/jenkins-BUILD-TIMESTAMP`,
private to root. Keep them private. If recovery is needed, inspect the SSM command
status and data/schema comparisons first. A separately approved app-image rollback
can restore the saved Compose file and recreate only backend/frontend using both
live Compose files. Never restore SQL automatically, recreate MySQL, run Compose
down, or prune/delete volumes as part of recovery.

This workflow is not activated by this local preparation. Monitoring stays local.

AWS references: [Run Command CLI workflow](https://docs.aws.amazon.com/systems-manager/latest/userguide/walkthrough-cli.html),
[IAM action/resource support](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ssm.html),
and [official versioned AWS CLI container](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-docker.html).
