# Terraform source review

These files document the original infrastructure configuration. They are not
a deployment instruction for the current live instance.

Known drift and limitations:

- main.tf specifies t3.micro; the running application was verified on t3.small.
- The provider hardcodes ap-south-1; aws_region is currently an unused variable.
- The key pair reads ~/.ssh/id_ed25519.pub and requires a local public key.
- most_recent AMI selection can propose replacing the instance in a future plan.
- SSM host management was configured separately and is not fully represented.
- ECR read-only and CloudWatch Agent IAM attachments remain in the original
  template even though the current application uses Docker Hub and local
  monitoring. Their necessity needs a separate IAM review.
- State is local. No remote state backend is configured.

Do not run apply against an empty state or copy these files over the live
configuration. Do not reconcile drift without an approved plan that preserves
the existing instance, EBS, database and volumes.

terraform.tfvars.example contains documentation placeholders. Keep real values
in ignored terraform.tfvars. Never publish state, plans, private keys, credential
files or the .terraform provider cache.

The provider lock file is safe to version: it contains versions and checksums.
Local fmt/validate checks do not authorize a plan, apply, import or state change.
