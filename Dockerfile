FROM python:3.12-slim

ARG APP_UID=1000
ARG APP_GID=1000

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    REPO_DIR=/data/repo \
    GIT_SSH_COMMAND="ssh -i /run/secrets/github_deploy_key -o IdentitiesOnly=yes -o UserKnownHostsFile=/etc/ssh/ssh_known_hosts -o StrictHostKeyChecking=yes"

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends git openssh-client \
    && rm -rf /var/lib/apt/lists/*

RUN printf 'flipbook:x:%s:%s:Flipbook app:/tmp:/usr/sbin/nologin\n' "$APP_UID" "$APP_GID" >> /etc/passwd \
    && printf 'flipbook:x:%s:\n' "$APP_GID" >> /etc/group

COPY requirements.txt .
RUN pip install --no-cache-dir --retries 5 --timeout 120 -r requirements.txt

COPY . .

EXPOSE 9876

CMD ["waitress-serve", "--listen=0.0.0.0:9876", "wsgi:app"]
