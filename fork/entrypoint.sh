#!/bin/sh
# Start the bridge. The Claude token (from `claude setup-token`) is read from a file in /data, never
# from the image or the docker command line, so `docker inspect` does not show it.
set -e
if [ ! -f "$COUCH_CONFIG" ]; then
  echo "couch-tv: $COUCH_CONFIG is missing (fork/README.md, Deploying)"
  sleep 60
  exit 1
fi
mkdir -p "$HOME" "$COUCH_DATA"
if [ -s /data/secrets/claude-token ]; then
  CLAUDE_CODE_OAUTH_TOKEN=$(cat /data/secrets/claude-token)
  export CLAUDE_CODE_OAUTH_TOKEN
fi
exec /venv/bin/python /app/bridge/server.py
