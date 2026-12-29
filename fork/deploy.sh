#!/usr/bin/env bash
# Build and (re)start the couch-tv bridge on the Unraid server from the committed HEAD, then check it.
#   fork/deploy.sh
#   HOST=unraid fork/deploy.sh   (the default)
#
# Host networking: the TV and the phone remote reach the bridge on the home network at port 5400
# (the TV is not on the tailnet), and it finds and wakes the TV there. Never forward that port.
# A pairing key in config.json guards it.
#
# Kept on the server in $DATA (mode 700, owned by 99:100), never in the repo:
#   config.json            the settings (bridge.pairing_key among them)
#   data/                  TV pairing keys, adbkey, watch history (COUCH_DATA)
#   home/                  HOME for Claude Code
#   secrets/claude-token   from `claude setup-token`, read by fork/entrypoint.sh
set -euo pipefail

HOST=${HOST:-unraid}
SRC=/mnt/user/appdata/couch-tv-source
DATA=/mnt/user/appdata/couch-tv
IMAGE=couch-tv:local
NAME=couch-tv
PORT=${PORT:-5400}

cd "$(git rev-parse --show-toplevel)"
if ! git diff --quiet HEAD; then
  echo "warning: uncommitted changes are NOT deployed (deploying $(git rev-parse --short HEAD))" >&2
fi

git archive --format=tar HEAD | ssh "$HOST" "rm -rf $SRC && mkdir -p $SRC && tar -x -C $SRC"
# the commit, inside the image too: /api/fork/version answers it, the TV home reloads when it changes, and
# fork/auto-deploy.sh skips a commit the server already runs
git rev-parse HEAD | ssh "$HOST" "cat > $SRC/.fork-rev"

ssh "$HOST" bash -s <<REMOTE
set -euo pipefail
mkdir -p $DATA/data $DATA/home $DATA/secrets
chown -R 99:100 $DATA
chmod 700 $DATA $DATA/secrets
[ -f $DATA/config.json ] || { echo "error: $DATA/config.json is missing" >&2; exit 1; }
docker build -q -f $SRC/fork/Dockerfile -t $IMAGE $SRC
docker rm -f $NAME >/dev/null 2>&1 || true
docker run -d --name $NAME --restart always --network host \
  -e TZ=America/Los_Angeles \
  -v $DATA:/data \
  $IMAGE >/dev/null
for i in \$(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1:$PORT/api/health; then echo "couch-tv is up on port $PORT"; exit 0; fi
  sleep 2
done
echo "error: couch-tv did not answer on port $PORT; last log lines:" >&2
docker logs --tail 30 $NAME >&2
exit 1
REMOTE
