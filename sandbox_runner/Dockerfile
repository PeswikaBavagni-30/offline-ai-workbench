# Sandbox runner: executes untrusted Python / JavaScript / Java code.
# Built from the repository root:  docker build -f sandbox_runner/Dockerfile .
FROM python:3.12-slim

ARG JUNIT_VERSION=1.11.4
ARG JUNIT_SHA1=44650aaff63a4dbb63cb0bf0f3725a4eb9406da1

# Language runtimes + JUnit (checksum-verified). curl is removed afterwards.
RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs default-jdk-headless curl ca-certificates \
 && mkdir -p /opt/junit \
 && curl -fsSLo /opt/junit/junit-platform-console-standalone.jar \
      "https://repo1.maven.org/maven2/org/junit/platform/junit-platform-console-standalone/${JUNIT_VERSION}/junit-platform-console-standalone-${JUNIT_VERSION}.jar" \
 && echo "${JUNIT_SHA1}  /opt/junit/junit-platform-console-standalone.jar" | sha1sum -c - \
 && apt-get purge -y curl && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "pytest>=8.0" "pytest-cov>=5.0"

WORKDIR /srv
# Only the small, dependency-free modules the executor needs.
COPY backend/__init__.py backend/config.py backend/languages.py backend/sandbox.py backend/executor.py ./backend/
COPY sandbox_runner/__init__.py sandbox_runner/server.py ./sandbox_runner/

RUN groupadd -g 10002 sandbox && useradd -u 10002 -g sandbox -M -s /usr/sbin/nologin sandbox
USER sandbox

ENV PYTHONPATH=/srv \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TMPDIR=/tmp \
    SANDBOX_CONTAINER=1 \
    JUNIT_JAR=/opt/junit/junit-platform-console-standalone.jar \
    SANDBOX_PORT=8080

EXPOSE 8080
CMD ["python", "-m", "sandbox_runner.server"]
