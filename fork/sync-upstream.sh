#!/bin/bash
# Fork sync: bring upstream's changes into this fork.
#   1. fast-forward origin/main to upstream/main (main stays an exact copy of upstream)
#   2. rebase custom onto it in a throwaway worktree, privacy-scan it, push it
#   3. move the local main and custom branches along when that is safe
#
# Exit 0: nothing needs a person (already up to date, or synced cleanly).
# Exit 2: the rebase hit a conflict; nothing was pushed for custom, the conflicting files are listed.
# Exit 3: the privacy scan found something after the rebase; nothing was pushed for custom.
# Exit 1: anything else (network, a main that is not a copy of upstream, ...).
# Exit 4: synced, but the server was not updated (fork/auto-deploy.sh says why; it may have put the old one back).
# Lines starting with NOTE: are worth passing on even on exit 0.
#
# After a clean sync, fork/auto-deploy.sh (as it is in origin/custom) puts origin/custom on the server with its
# checks, unless SKIP_DEPLOY=1.

# Run from a temp copy, so a rebase that changes this file cannot change it under bash.
if [ -z "${FORK_SYNC_COPY:-}" ]; then
  t=$(mktemp)
  cp "$0" "$t"
  FORK_SYNC_COPY=1 exec bash "$t" "$@"
fi
trap 'rm -f "$0"' EXIT

set -uo pipefail
REPO=${REPO:-/projects/couch-tv}
DENYLIST=${DENYLIST:-$HOME/.config/couch-tv/denylist.txt}
export PATH="$HOME/.local/bin:$PATH"   # gitleaks
cd "$REPO" || { echo "no repo at $REPO"; exit 1; }

fail() { echo "FAILED: $*"; exit 1; }

# The server gets origin/custom (fork/auto-deploy.sh as committed there), then this script ends.
deploy_and_exit() {
  [ "${SKIP_DEPLOY:-}" = 1 ] && exit 0
  local d; d=$(mktemp)
  git show origin/custom:fork/auto-deploy.sh > "$d" 2>/dev/null || { rm -f "$d"; echo "NOTE: origin/custom has no fork/auto-deploy.sh; the server was not updated."; exit 0; }
  FORK_DEPLOY_COPY=1 REPO="$REPO" bash "$d" origin/custom
  local rc=$?
  rm -f "$d"
  [ $rc -eq 0 ] && exit 0
  exit 4
}

# Path of the worktree that has branch $1 checked out, if any.
checked_out_at() {
  git worktree list --porcelain | awk -v b="refs/heads/$1" '
    /^worktree /{w=substr($0,10)} $0=="branch " b {print w}'
}

# Move local branch $1 to $2, only if it is at $3 (or does not exist) and any checkout is clean.
move_local() {
  local br=$1 to=$2 was=$3 cur wt
  cur=$(git rev-parse -q --verify "refs/heads/$br") || { git branch -q "$br" "$to"; return; }
  [ "$cur" = "$to" ] && return
  if [ "$cur" != "$was" ] && ! git merge-base --is-ancestor "$cur" "$to"; then
    echo "NOTE: local $br has commits that are not pushed; left alone. Rebase it onto origin/$br yourself."
    return
  fi
  wt=$(checked_out_at "$br")
  if [ -z "$wt" ]; then
    git branch -qf "$br" "$to"
  elif [ -z "$(git -C "$wt" status --porcelain --untracked-files=no)" ]; then
    git -C "$wt" reset -q --keep "$to" || echo "NOTE: could not move the $br checkout at $wt; run: git reset --keep origin/$br"
  else
    echo "NOTE: $wt has uncommitted changes, so local $br was left at its old commit (origin/$br is updated)."
  fi
}

git fetch -q upstream || fail "git fetch upstream"
git fetch -q origin || fail "git fetch origin"

# 1. main
old_main=$(git rev-parse origin/main)
new_main=$(git rev-parse upstream/main)
if [ "$old_main" != "$new_main" ]; then
  git merge-base --is-ancestor "$old_main" "$new_main" \
    || fail "origin/main has commits that are not in upstream/main; main must stay a plain copy of upstream"
  git push -q origin "$new_main:refs/heads/main" || fail "git push origin main"
  echo "main: $(git rev-list --count "$old_main..$new_main") new upstream commits"
fi
move_local main "$new_main" "$old_main"

# 2. custom
old_custom=$(git rev-parse origin/custom)
if git merge-base --is-ancestor "$new_main" "$old_custom"; then
  echo "custom: already on top of main"
  move_local custom "$old_custom" "$old_custom"
  deploy_and_exit
fi

tmp=$(mktemp -d)
cleanup() { git worktree remove --force "$tmp" >/dev/null 2>&1; rm -rf "$tmp"; rm -f "$0"; }
trap cleanup EXIT
git worktree add -q --detach "$tmp" "$old_custom" || fail "git worktree add"

if ! git -C "$tmp" -c user.name="fork sync" -c user.email="fork-sync@localhost" rebase -q "$new_main" >/dev/null 2>&1; then
  echo "CONFLICT rebasing custom onto main ($(git rev-parse --short "$new_main")). Nothing was pushed for custom."
  echo "Stopped at: $(git -C "$tmp" log -1 --format='%h %s' REBASE_HEAD 2>/dev/null)"
  echo "Conflicting files:"
  git -C "$tmp" diff --name-only --diff-filter=U | sed 's/^/  /'
  git -C "$tmp" rebase --abort >/dev/null 2>&1
  exit 2
fi

scan_args=(--no-history)
[ -f "$DENYLIST" ] && scan_args=("$DENYLIST" --no-history)
if ! scan=$(cd "$tmp" && bash scripts/privacy-scan.sh "${scan_args[@]}" 2>&1); then
  echo "PRIVACY SCAN found something after the rebase. Nothing was pushed for custom."
  echo "$scan" | grep -v '^  (.*skipped' | tail -20
  exit 3
fi

new_custom=$(git -C "$tmp" rev-parse HEAD)
git push -q --force-with-lease="custom:$old_custom" origin "$new_custom:refs/heads/custom" \
  || fail "git push origin custom (someone pushed to custom meanwhile?)"
git fetch -q origin
echo "custom: rebased, $(git rev-list --count "$new_main..$new_custom") fork commits on top of main"
move_local custom "$new_custom" "$old_custom"
deploy_and_exit
