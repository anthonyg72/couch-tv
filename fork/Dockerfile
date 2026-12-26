# The couch-tv bridge for this fork, with Claude Code for the assistant (fork/deploy.sh builds it).
# Unlike examples/docker/, the code is baked into the image (built from the committed custom branch),
# the phone remote is built here, it runs as nobody:users (99:100, like the server's other apps), and
# everything it keeps lives in /data, which deploy.sh mounts from /mnt/user/appdata/couch-tv.
FROM node:22-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# The assistant runs `claude -p` on the owner's Claude plan (a token from `claude setup-token`).
ARG CLAUDE_CODE_VERSION=2.1.348
RUN npm install -g --no-audit --no-fund "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
 && npm cache clean --force

COPY bridge/requirements.txt /tmp/requirements.txt
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

COPY remote/package.json remote/package-lock.json /app/remote/
RUN cd /app/remote && npm ci --no-audit --no-fund
COPY . /app
RUN cd /app/remote && npm run build && rm -rf node_modules

COPY fork/entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh

ENV HOME=/data/home \
    COUCH_CONFIG=/data/config.json \
    COUCH_DATA=/data/data \
    ADB_KEY=/data/data/adbkey \
    CLAUDE_BIN=/usr/local/bin/claude \
    DISABLE_AUTOUPDATER=1 \
    PYTHONUNBUFFERED=1
USER 99:100
WORKDIR /app
ENTRYPOINT ["/entrypoint.sh"]
