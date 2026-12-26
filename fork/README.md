# This fork

`anthonyg72/couch-tv` is a fork of [Seagey/couch-tv](https://github.com/Seagey/couch-tv).

- `main` is an exact copy of upstream's `main`. Never commit to it.
- `custom` is `main` plus this fork's own changes. Keep them small and in their own files
  (this `fork/` folder, `bridge/custom_apps.py`), so rebasing onto upstream rarely conflicts.

Remotes: `upstream` = Seagey/couch-tv, `origin` = this fork.

## What this fork adds

All in `bridge/custom_apps.py` (tests: `tests/test_custom_apps.py`). The only upstream files touched
are `bridge/apps.py` (one line adds the apps) and `bridge/server.py` (two lines wire the module, four
call it at the top of `play()`). Both flows need the bridge's ADB link to an Android TV, and step
aside for kid profiles.

- **Stremio** (`com.stremio.one`): "play <film or show>" opens it in Stremio by its IMDb id
  (`stremio:///detail/movie/<id>/<id>`, or `.../series/<id>/<id>:<season>:<episode>`), waits for the
  add-ons' streams, prefers a cached debrid stream (`[RD+]`), presses OK and checks the media session
  turned PLAYING. A show with no episode named opens its page. About 8 to 10 s on a Google TV Streamer.
- **Seasons4U** (`com.android.s4u`, no deep links): "play the Eagles game", "Texans vs Eagles" or just
  "Eagles" opens it and moves to the game with the D-pad (touch taps do nothing in it): the card if it
  is on screen, else Slate, NFL, the game's card; then WATCH, checked by its player screen coming up.
  About 10 to 15 s, up to about 45 s when it has to walk the whole Slate.

- **Look lab** (`bridge/fork_look.py`, `fork_look.html`, tests `tests/test_fork_look.py`): the TV home's
  look settings (look, scenes, clock, glass, icon style, dock, Keep watching...) as tap chips on one
  phone page, `http://<bridge>:5400/look`. A tap changes that Home setting in the bridge's copy (through
  the bridge's own `clean_settings`), and the TV home takes it at its next phone inbox ask and redraws,
  in a second or two while the page is open, when it is on the home screen (not inside Home settings).
  It uses the phone remote's key from the same browser. Hooks: two lines and one route line in `bridge/server.py`.

Settings, all optional, in `config.json`:

```json
"custom": {
  "stremio": {"mode": "always", "quality": ["4k", "1080p"], "addon": "Torrentio RD"},
  "seasons4u": {"feed": "US IP"}
}
```

`players`: more packages Stremio may hand streams to (Stremio's Settings, Player). Vimu, VLC, mpv,
MX Player and Just Player are already known; playback is checked in whichever one plays.

`mode`: `always` (default: Stremio first for every film and show unless another app is named),
`fallback` (only when no app on the TV has it) or `named` (only "on Stremio").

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

The TV runs a self-built home app, because this fork changes it: `FireWatch.kt` catches the Home key
on Google-made TVs (the Google TV Streamer opens Google's home by name, so it flashed up before
couch-tv came back). The app is signed with this fork's own key, `~/.config/couch-tv/couchtv-release.keystore`
(alias and password as `build.gradle` expects for `COUCHTV_KEYSTORE`), kept outside the repo. Lose it
and the next install needs an uninstall first. The JDK and Android SDK are in `build/` (git ignores it).

```sh
export JAVA_HOME=$PWD/build/jdk ANDROID_HOME=$PWD/build/android-sdk COUCHTV_KEYSTORE=~/.config/couch-tv/couchtv-release.keystore
tv-home/android/gradlew -p tv-home/android --no-daemon -q testDebugUnitTest clean assembleRelease "-PupdateRepo="
cp tv-home/android/app/build/outputs/apk/release/app-release.apk dist/couch-tv-home-fork.apk
COUCH_CONFIG=<copy of the server's config.json> TV_IP=<tv> APK=dist/couch-tv-home-fork.apk \
  BRIDGE_URL=http://<server>:5400 sh tv-home/tools/apply.sh
```

`-PupdateRepo=` switches the app's own update check off: this fork publishes no releases, and the
official releases are signed with another key, so they could not install over it anyway. After an
upstream sync that changes `tv-home/android/`, build and install again the same way. Bridge (Python)
changes need no TV app build. Going back to the official app means uninstalling this one first,
which resets the settings kept on the TV (the app order and history live in the bridge).
