# This fork

`anthonyg72/couch-tv` is a fork of [Seagey/couch-tv](https://github.com/Seagey/couch-tv).

- `main` is an exact copy of upstream's `main`. Never commit to it.
- `custom` is `main` plus this fork's own changes. Keep them small and in their own files
  (this `fork/` folder, `bridge/custom_apps.py`), so rebasing onto upstream rarely conflicts.

Remotes: `upstream` = Seagey/couch-tv, `origin` = this fork.

## Syncing with upstream

`fork/sync-upstream.sh` does it, and a T3 Code scheduled task runs it every day. It speaks up only
when something needs a person (exit code not 0, or a `NOTE:` line).

By hand, the same steps:

```sh
git fetch upstream
git push origin upstream/main:main          # fast-forward the fork's main
git checkout custom && git rebase upstream/main
scripts/privacy-scan.sh ~/.config/couch-tv/denylist.txt --no-history
git push --force-with-lease origin custom
```

On a conflict the script pushes nothing for `custom` and lists the files. Resolve it by hand with
the steps above (`git rebase --continue` after fixing each file).

The privacy denylist lives outside the repo at `~/.config/couch-tv/denylist.txt`. A full-history
scan always reports upstream's own test fixtures (example IPs and emails), so scan with
`--no-history` and the denylist.

## TV app builds

Bridge (Python) changes need no TV app build. If a self-built TV app is ever needed, build it with
`UPDATE_REPO=anthonyg72/couch-tv` (docs/SETUP.md, "Building the app") so the TV looks at this
fork's releases. It is signed with a different key, so the official `app.couchtv.launcher` has to
be uninstalled first, which resets the saved home layout.
