#!/bin/bash
# Fork auto-deploy: put a commit (default origin/custom) on the server, with checks. fork/sync-upstream.sh
# runs it after every sync; by hand: fork/auto-deploy.sh [commit]
#   1. nothing to do when the server already runs it (.fork-rev, written by fork/deploy.sh)
#   2. the fork's tests, in a throwaway worktree at that commit: a failure deploys nothing
#   3. fork/deploy.sh from that worktree, then the bridge must answer and have this fork's routes;
#      if not, the commit it ran before is deployed again
#   4. the TV: asleep, the home app is stopped (it starts on the new page when the TV wakes); on the home
#      screen, the home restarts and must not be busy at idle (the endless animations of 26 Dec 2026);
#      an app in front is left alone (the home reloads itself later, tv-home/web/fork-home.js)
# Exit 0: deployed, or nothing to do. Exit 4: not deployed, or put back; the reason is printed.
# Lines starting with NOTE: are worth passing on even on exit 0.
#
# The TV's address is in $FORK_ENV (default ~/.config/couch-tv/fork.env, TV_ADB=<address>:5555), never in
# the repo. Without it, or without build/android-sdk's adb, the TV step is skipped.

# Run from a temp copy, so a deploy that changes this file cannot change it under bash.
if [ -z "${FORK_DEPLOY_COPY:-}" ]; then
  t=$(mktemp)
  cp "$0" "$t"
  FORK_DEPLOY_COPY=1 exec bash "$t" "$@"
fi

set -uo pipefail
REPO=${REPO:-/projects/couch-tv}
HOST=${HOST:-unraid}
SRC=/mnt/user/appdata/couch-tv-source
FORK_ENV=${FORK_ENV:-$HOME/.config/couch-tv/fork.env}
[ -f "$FORK_ENV" ] && . "$FORK_ENV"
ADB="$REPO/build/android-sdk/platform-tools/adb"
HOME_APP=app.couchtv.launcher
BUSY_PCT=${BUSY_PCT:-40}   # the home's idle CPU (app + web renderer) above this after a deploy: a NOTE
cd "$REPO" || { echo "deploy: no repo at $REPO"; exit 4; }

wts=()
cleanup() { for w in "${wts[@]}"; do git worktree remove --force "$w" >/dev/null 2>&1; rm -rf "$w"; done; rm -f "$0"; }
trap cleanup EXIT
worktree() {   # a throwaway checkout of commit $1; prints its path
  local w; w=$(mktemp -d)
  git worktree add -q --detach "$w" "$1" >/dev/null 2>&1 || { rm -rf "$w"; return 1; }
  wts+=("$w"); echo "$w"
}

rev=$(git rev-parse -q --verify "${1:-origin/custom}^{commit}") || { echo "deploy: no commit ${1:-origin/custom}"; exit 4; }
short=$(git rev-parse --short "$rev")
was=$(ssh -o ConnectTimeout=10 "$HOST" "cat $SRC/.fork-rev 2>/dev/null" | tr -dc '0-9a-f')
if [ "$was" = "$rev" ]; then echo "deploy: the server already runs $short"; exit 0; fi
git cat-file -e "${was:-x}^{commit}" 2>/dev/null || was=""

# 2. tests
wt=$(worktree "$rev") || { echo "deploy: could not check out $short; nothing deployed"; exit 4; }
py="$REPO/.venv/bin/python"
if ! out=$(cd "$wt" && "$py" -m unittest tests.test_fork_look tests.test_fork_art tests.test_fork_music tests.test_custom_apps 2>&1 \
           && node tests/test_fork_home.js 2>&1 && node --check tv-home/web/app.js 2>&1); then
  echo "deploy: the fork's tests failed at $short, so nothing was deployed (the server keeps ${was:0:8}):"
  echo "$out" | grep -E "^(FAIL|ERROR)|Error|assert|^Ran" | head -15
  exit 4
fi

# 3. deploy, check, put back
fork_ok() {   # the bridge answers and has this fork's routes (the Look lab answers with the pairing key)
  ssh "$HOST" 'docker exec -i couch-tv /venv/bin/python -' <<'PY' 2>/dev/null | grep -q '^ok$'
import json, urllib.request
k = (json.load(open("/data/config.json")).get("bridge") or {}).get("pairing_key") or ""
for p in ("/api/health", "/api/fork/look", "/api/fork/version"):
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:5400" + p, headers={"X-API-Key": k}), timeout=20).read()
print("ok")
PY
}
if ! dep=$(cd "$wt" && bash fork/deploy.sh 2>&1) || ! fork_ok; then
  echo "deploy: $short did not come up properly:"
  echo "$dep" | grep -v '^sha256:' | tail -8
  if [ -n "$was" ] && back=$(worktree "$was") && (cd "$back" && bash fork/deploy.sh >/dev/null 2>&1) && fork_ok; then
    echo "deploy: put the previous version (${was:0:8}) back; it is running."
  else
    echo "NOTE: the previous version could not be put back either; couch-tv may be down. Check: docker logs couch-tv on the server."
  fi
  exit 4
fi
n=""
# A rebase rewrites the fork's own commits: --cherry-pick leaves out those whose change is unchanged.
[ -n "$was" ] && n=" ($(git rev-list --count --cherry-pick --right-only --no-merges "$was...$rev" 2>/dev/null || echo "?") new commits)"
echo "deploy: the server runs $short now${n:+, was ${was:0:8}$n}"

# what changed that a person should know
if [ -n "$was" ]; then
  if ! git diff --quiet "$was" "$rev" -- tv-home/android; then
    # The subjects let a reader tell a change for this TV from one for another (many are Fire TV only).
    why=$(git log --cherry-pick --right-only --no-merges --format='%s' "$was...$rev" -- tv-home/android | head -5 | paste -sd '|')
    echo "NOTE: upstream changed the TV app (tv-home/android); it needs a rebuild and reinstall by hand (fork/README.md, TV app builds), unless none of it is for a Google TV. Changes: ${why:-?}"
  fi
  added=$(git diff "$was" "$rev" -- tv-home/web | grep -E '^\+[^+].*infinite' | grep -v 'iteration-count: *1' | head -5)
  [ -n "$added" ] && echo "NOTE: upstream added endless animations to the home; they freeze after 4 s idle but run while the remote is used. Lines: $(echo "$added" | sed 's/^+ *//' | cut -c1-90 | paste -sd '|')"
fi

# 4. the TV
if [ -z "${TV_ADB:-}" ] || [ ! -x "$ADB" ]; then echo "deploy: no TV check (no TV_ADB in $FORK_ENV or no adb)"; exit 0; fi
tv() { timeout 25 "$ADB" -s "$TV_ADB" shell "$@" 2>/dev/null; }
timeout 15 "$ADB" connect "$TV_ADB" >/dev/null 2>&1
wake=$(tv 'dumpsys power | grep -m1 mWakefulness=')
front=$(tv 'dumpsys activity activities | grep -m1 topResumedActivity' | sed -n 's/.* u0 \([^/ ]*\)\/.*/\1/p')
if [ -z "$wake" ]; then
  echo "deploy: the TV did not answer; its home loads the new page by itself once it is on"
elif ! echo "$wake" | grep -q Awake; then
  tv "am force-stop $HOME_APP" >/dev/null
  echo "deploy: the TV is asleep; its home starts on the new page when it wakes"
elif [ "$front" != "$HOME_APP" ]; then
  echo "deploy: ${front:-an app} is on the TV, so its home was left alone (it reloads itself once it is back on screen)"
else
  tv "am start -n $HOME_APP/.MainActivity --ez restart true" >/dev/null
  sleep 25
  pct=$(tv 'top -b -n 2 -d 4 -m 30' | awk '/^ *[0-9]+ /' | tail -30 \
        | awk -v app="$HOME_APP" '$NF ~ app || $NF ~ /sandboxed_process/ {s += $9} END {printf "%d", s}')
  if [ -n "$pct" ] && [ "$pct" -gt "$BUSY_PCT" ]; then
    echo "NOTE: after the deploy the TV home uses ${pct}% CPU with nobody touching it (about 4% is normal). Something on it animates without end; the home may feel slow."
  else
    echo "deploy: the TV home restarted on the new page and is quiet at idle (${pct:-?}% CPU)"
  fi
fi
exit 0
