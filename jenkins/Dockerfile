
FROM docker:cli AS docker-cli

FROM jenkins/jenkins:lts-jdk21

USER root

# Install Docker CLI
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker

# Install Docker Compose plugin
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose

USER jenkins
