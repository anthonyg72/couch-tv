# This fork

`anthonyg72/couch-tv` is a fork of [Seagey/couch-tv](https://github.com/Seagey/couch-tv).

- `main` is an exact copy of upstream's `main`. Never commit to it.
- `custom` is `main` plus this fork's own changes. Keep them small and in their own files
  (this `fork/` folder, `bridge/custom_apps.py`, `bridge/fork_*.py`, `tv-home/web/fork-home.js`), so
  rebasing onto upstream rarely conflicts.

Remotes: `upstream` = Seagey/couch-tv, `origin` = this fork.

## What this fork adds

Playback, in `bridge/custom_apps.py` (tests: `tests/test_custom_apps.py`). Both flows need the bridge's
ADB link to an Android TV, and step aside for kid profiles.

- **Stremio** (`com.stremio.one`): "play <film or show>" opens it in Stremio by its IMDb id
  (`stremio:///detail/movie/<id>/<id>`, or `.../series/<id>/<id>:<season>:<episode>`), waits for the
  add-ons' streams, prefers a cached debrid stream (`[RD+]`), presses OK and checks the media session
  turned PLAYING. A show with no episode named opens its page. About 8 to 10 s on a Google TV Streamer.
- **Seasons4U** (`com.android.s4u`, no deep links): "play the Eagles game", "Texans vs Eagles" or just
  "Eagles" opens it and moves to the game with the D-pad (touch taps do nothing in it): the card if it
  is on screen, else Slate, NFL, the game's card; then WATCH, checked by its player screen coming up.
  About 10 to 15 s, up to about 45 s when it has to walk the whole Slate.

The home's look:

- **Look lab** (`bridge/fork_look.py`, `fork_look.html`, tests `tests/test_fork_look.py`): the TV home's
  look settings (look, scenes, clock, glass, icon style, dock, Keep watching...) as tap chips on one
  phone page, `http://<bridge>:5400/look`. A tap changes that Home setting in the bridge's copy (through
  the bridge's own `clean_settings`), and the TV home takes it at its next phone inbox ask and redraws,
  in a second or two while the page is open, when it is on the home screen (not inside Home settings).
  It uses the phone remote's key from the same browser. Also on it: scenes on or off and in order, your
  photos, the video background, and the Night dock's wide banners or square icons (Home setting
  `dock_banners`: the TV home reads it, but upstream's `clean_settings` drops it, so `fork_look.py` lets
  it through, with this fork's own keys, in `FORK_KEYS`).
- **App pictures** (`bridge/fork_art.py`, tests `tests/test_fork_art.py`), on the Look lab page: pick a
  picture on the phone for any app and it becomes that app's banner (640x360) and icon (512x512), never
  stretched: a picture near the right shape is cut to fill, anything else sits whole over a blurred copy
  of itself (or dark grey, for a logo with see-through edges). They go to the home app's
  `files/custom/{banners,icons}/<package>.png` over ADB, which the home already shows instead of the
  app's own (MainActivity, `CustomArt`), and the bridge keeps a copy in `bridge/data/fork-art/` to send
  again (after an uninstall, say). The home restarts to show them, only when it is the screen in front.
- **Background follows the card** (`tv-home/web/fork-home.js`, test `tests/test_fork_home.js`): in the
  Night look, the focused Keep watching card's picture fades in over the scene, darkened toward the
  rows, as the Classic look already does. Off until the Look lab's "Background follows the card"
  switch is on (Home setting `fork_backdrop`, which `fork_look.py` lets through `clean_settings`).
- **Night banner dock** (`home.dock_banners`): one row that slides sideways with the focus instead of
  wrapping onto a second row (`tv-home/web/app.js`, `scrollDock`).
- **Speed** (`tv-home/web/fork-home.js`, measured on the Streamer): endless animations (the waveform
  behind the dock, the scrolling Now playing title and its equaliser, the focused tile's sway) kept 2 of
  the TV's 4 cores busy at idle and made every frame late (93 ms). They are off, any other endless one
  freezes after 4 s without a key, and the background-follows-card layer uses no CSS filters. With Lighter
  home on (this household's setting) idle is about 5% and a press draws in about 12 ms.
- **Now playing that is not playing** (`bridge/fork_music.py`): Vimu leaves its session PLAYING after
  you go home. A "playing" card is dropped once `dumpsys audio` shows no player started on two reads in a row.
- **More apps lists every installed app**: upstream hides Google Play Games and Google TV everywhere
  (`HIDDEN` in `tv-home/web/app.js`); this fork keeps only the home screens and Moonlight out.
- **Home key on Google TVs**: the TV app's `FireWatch.kt` catches Home on Google-made TVs too (see TV
  app builds below).

This household's `config.json` also turns on two upstream options: `home.dock_banners` (wide app
pictures in the Night dock) and `home.watch_next_with_bridge` (the apps' own Continue watching rows,
Stremio's included, join Keep watching; the newer card wins).

Upstream files touched, kept to a few marked lines so a sync rarely conflicts: `bridge/apps.py` (adds
the apps), `bridge/server.py` (wires `custom_apps` and `fork_look`, calls `custom_apps` at the top of
`play()`, adds the Look lab routes), `tv-home/web/app.js` (the banner dock row, one `ForkHome.focus`
line in `paintFocus`, the `HIDDEN` list), `tv-home/web/index.html` (loads `fork-home.js`), and the TV app's `FireWatch.kt`
with its test.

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

## Deploys

`fork/sync-upstream.sh` ends with `fork/auto-deploy.sh` (as committed in origin/custom), so every daily sync
also updates the server: it skips a commit the server already runs (`.fork-rev`, written by `fork/deploy.sh`),
runs the fork's tests in a throwaway worktree (a failure deploys nothing), deploys, checks the bridge and its
fork routes answer (or deploys the previous commit back), and then the TV: asleep, the home app is stopped so
it starts on the new page; on the home screen, it restarts and must be quiet at idle (a NOTE if not); an app in
front is left alone, and the home reloads itself later (`/api/fork/version`, `fork-home.js`). NOTE lines also
say when upstream changed the TV app (a rebuild by hand, below) or added endless animations. The TV's address
is in `~/.config/couch-tv/fork.env` (`TV_ADB=<address>:5555`), never in the repo. `SKIP_DEPLOY=1` turns it off;
`fork/auto-deploy.sh [commit]` runs it by hand.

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
