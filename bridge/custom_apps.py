"""This fork's own apps (anthonyg72/couch-tv, not upstream).

Two apps that are not on JustWatch, each driven to playback over ADB:

- Stremio (com.stremio.one): "play <film or show>" opens the title by its IMDb id
  (stremio:///detail/movie/<imdb>/<imdb>, or .../series/<imdb>/<imdb>:<season>:<episode>), waits for
  the add-ons' stream list, picks a stream and presses OK, then checks the media session says PLAYING.
- Seasons4U (com.android.s4u), a sideloaded sports app with no deep links: "play the Eagles game"
  opens it, goes to Slate, filters to NFL, moves focus to the game's card with the D-pad (touch taps do
  nothing in it), opens it, presses WATCH and checks its player screen came up.

Hooks: apps.py adds APPS to its list; server.py sets S to itself and calls before_find() and
after_find() at the top of play(). Each returns None to leave play() to do what it always does.

Settings, all optional, in config.json:
  "custom": {
    "stremio": {"mode": "always",            # always: Stremio first for every film and show, unless
                                              #   another app is named; fallback: only when no app on
                                              #   the TV has it; named: only "on Stremio"
                "quality": ["4k", "1080p"],   # preferred, in order; else the add-on's own order
                "addon": "Torrentio RD"},     # one add-on's tab only
    "seasons4u": {"feed": "US IP"}            # a feed other than the one the game page selects
  }
"""
import asyncio
import logging
import re
import xml.etree.ElementTree as ET

import config

S = None  # the server module (set by server.py, like agentic.S)
log = logging.getLogger("custom_apps")

STREMIO = "com.stremio.one"
S4U = "com.android.s4u"
S4U_PLAYER = "com.android.s4u/.PlayerActivity"

APPS = [
    {"id": "stremio", "name": "Stremio", "package": STREMIO, "colour": "#7B5BF5",
     "jw": [], "deeplink": "app"},
    {"id": "seasons4u", "name": "Seasons4U", "package": S4U, "colour": "#F0AD4E",
     "jw": [], "deeplink": "app"},
]


def settings(name):
    custom = config.CONFIG.get("custom") if isinstance(config.CONFIG, dict) else None
    out = (custom or {}).get(name)
    return out if isinstance(out, dict) else {}


# ---------- reading the screen ----------
UI_DUMP = ("uiautomator dump /sdcard/couch-ui.xml >/dev/null 2>&1; cat /sdcard/couch-ui.xml; "
           "rm /sdcard/couch-ui.xml")
BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


def parse_screen(xml):
    """(texts, boxes): every text on screen with its box, and every focusable box with the texts
    inside it. Texts belong to a box by position, because Compose apps (Seasons4U) put the labels
    beside the focusable view in the tree, not under it."""
    start, end = xml.find("<hierarchy"), xml.rfind("</hierarchy>")
    if start < 0 or end < 0:
        raise RuntimeError("could not read the screen")
    texts, boxes = [], []
    for n in ET.fromstring(xml[start:end + 12]).iter("node"):
        a = n.attrib
        m = BOUNDS.match(a.get("bounds", ""))
        if not m:
            continue
        box = tuple(map(int, m.groups()))
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        label = (a.get("text") or a.get("content-desc") or "").strip()
        if label:
            texts.append({"label": label, "box": box})
        if a.get("focusable") == "true":
            boxes.append({"box": box, "focused": a.get("focused") == "true",
                          "id": a.get("resource-id", "").split("/")[-1], "texts": []})
    for b in boxes:
        x1, y1, x2, y2 = b["box"]
        for t in texts:
            cx, cy = centre(t["box"])
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                b["texts"].append(t["label"])
    return texts, boxes


def centre(box):
    return (box[0] + box[2]) // 2, (box[1] + box[3]) // 2


def inside(inner, outer):
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


def joined(b):
    return " / ".join(b["texts"])


async def screen():
    return parse_screen(await S.tv.adb("shell", UI_DUMP, timeout=20))


async def press(*keys, gap=0.35):
    for k in keys:
        await S.tv.adb("shell", f"input keyevent KEYCODE_{k}", timeout=8)
        await asyncio.sleep(gap)


async def top_activity():
    out = await S.tv.adb("shell", "dumpsys activity activities", timeout=8)
    m = re.search(r"topResumedActivity=ActivityRecord\{\S+ u0 (\S+)", out)
    return m.group(1) if m else ""


def step_towards(cur, target, boxes=()):
    """(key, presses): the D-pad key that moves focus from box cur towards box target, and how many
    presses it should take, counting the focusable boxes in between (a screen read costs about 3 s
    on a Google TV Streamer, a key press 0.1 s, so the walk reads once per run of presses)."""
    (cx, cy), (tx, ty) = centre(cur), centre(target)
    others = [b for b in boxes if b != cur and b != target]
    if target[1] >= cur[3] or target[3] <= cur[1]:   # not on the same row
        lo, hi = sorted((cy, ty))
        rows = set()
        for b in others:
            by = centre(b)[1]
            if lo < by < hi and not (b[1] < cur[3] and b[3] > cur[1]) and not (b[1] < target[3] and b[3] > target[1]):
                rows.add(min(rows, key=lambda r: abs(r - by)) if any(abs(r - by) < 40 for r in rows) else by)
        return ("DPAD_DOWN" if ty > cy else "DPAD_UP"), len(rows) + 1
    lo, hi = sorted((cx, tx))
    between = [b for b in others if lo < centre(b)[0] < hi and b[1] < cur[3] and b[3] > cur[1]]
    return ("DPAD_RIGHT" if tx > cx else "DPAD_LEFT"), len(between) + 1


async def focus_on(match, scroll="DPAD_DOWN", max_steps=30, max_scrolls=8):
    """Move focus with the D-pad to the smallest focusable box whose text satisfies match(text), the
    box's labels joined with " / " (a game card has each team as its own label).
    When nothing on screen matches, press `scroll` (None: give up) and look again.
    Returns that box, focused, or None."""
    scrolls = stuck = 0
    last_seen = last_box = last_key = None
    for _ in range(max_steps):
        texts, boxes = await screen()
        hits = sorted((b for b in boxes if b["texts"] and match(joined(b))), key=lambda b: area(b["box"]))
        focused = next((b for b in boxes if b["focused"]), None)
        if hits and focused and focused["texts"] and match(joined(focused)) and area(focused["box"]) <= area(hits[0]["box"]) * 1.5:
            return focused
        if not hits:
            log.debug("focus: no match on screen (%d boxes), scroll %s", len(boxes), scroll)
            seen = [t["label"] for t in texts]
            if not scroll or scrolls >= max_scrolls or seen == last_seen:
                return None   # nothing to scroll to, or the last scroll moved nothing
            last_seen = seen
            scrolls += 1
            await press(scroll, gap=0.8)
            continue
        if not focused:
            await press("DPAD_DOWN", gap=0.6)   # nothing has focus yet: wake the focus up
            continue
        # Only boxes that hold no other box: a list's container is focusable too on some apps.
        leaves = [b["box"] for b in boxes if not any(o is not b and o["box"] != b["box"] and inside(o["box"], b["box"]) for o in boxes)]
        key, n = step_towards(focused["box"], hits[0]["box"], leaves)
        if last_key and focused["box"] == last_box:
            # The last press did not move focus: try the other axis.
            stuck += 1
            if stuck >= 3:
                return None
            if key == last_key:
                key = {"DPAD_LEFT": "DPAD_UP", "DPAD_RIGHT": "DPAD_DOWN",
                       "DPAD_UP": "DPAD_LEFT", "DPAD_DOWN": "DPAD_RIGHT"}[last_key]
            n = 1
        else:
            stuck = 0
        last_box, last_key = focused["box"], key
        log.debug("focus %s %r -> %r: %s x%d", focused["box"], joined(focused)[:30], joined(hits[0])[:30], key, n)
        await press(*[key] * min(n, 8), gap=0.3)
        await asyncio.sleep(0.4)   # let the focus and any scrolling settle before the next read
    return None


# One flow at a time: two runs pressing keys on the TV at once fight each other (a Keep watching card
# pressed twice started Iron Man twice at the same moment, 26 Dec 2026). A repeat of the same request
# within RECENT_S gets the first run's answer instead of starting the film again.
RECENT_S = 30
_lock = None
_recent = {}


async def once(key, run):
    global _lock
    if _lock is None:
        _lock = asyncio.Lock()
    async with _lock:
        loop = asyncio.get_running_loop()
        hit = _recent.get(key)
        if hit and loop.time() - hit[0] < RECENT_S:
            log.info("%s: asked again within %d s, not started again", key[0], RECENT_S)
            return dict(hit[1])
        out = await run()
        if out:
            _recent.clear()
            _recent[key] = (loop.time(), out)
        return out


def ready(who=None):
    """ADB is up on an Android TV (the only way these flows can see and press anything), and the
    person is not a kid: Stremio's add-ons and a sports app are a grown-up's choice."""
    if S is None or S.tv.kind != "android" or S._adb_lost():
        return False
    kids = getattr(S, "kids", None)
    return not (who and kids and kids.is_kid(who))


def result(app, title, method, note, started, best=None):
    out = {"title": title, "year": (best or {}).get("year"), "type": (best or {}).get("type", "sport"),
           "poster": (best or {}).get("poster"), "backdrop": (best or {}).get("backdrop"),
           "service": app["id"], "app": {"id": app["id"], "name": app["name"], "package": app["package"]},
           "method": method, "note": note, "started": started}
    return out


# ---------- Stremio ----------
QUALITY = re.compile(r"\b(4k|2160p|1440p|1080p|720p|576p|480p|360p|uhd|hdr|sd)\b", re.I)


async def uptime_ms():
    out = await S.tv.adb("shell", "cat /proc/uptime", timeout=8)
    return int(float(out.split()[0]) * 1000)


# Players Stremio can hand a stream to (its Settings, Player): the media session is theirs then.
EXTERNAL_PLAYERS = ("net.gtvbox.videoplayer",   # Vimu
                    "org.videolan.vlc", "is.xyz.mpv", "com.brouken.player",
                    "com.mxtech.videoplayer.ad", "com.mxtech.videoplayer.pro")


def stremio_players():
    extra = settings("stremio").get("players") or []
    return (STREMIO, *EXTERNAL_PLAYERS, *[p for p in extra if isinstance(p, str)])


def session_playing_since(dump, packages):
    """When one of these packages' media sessions last turned PLAYING (the TV's uptime in ms), or
    None. Stremio sets its position only when the state changes, so the server's
    wait_until_playing (the position has to move) never sees it play; the time of the change is
    what tells. An app can keep more than one session (Vimu keeps the last film's, paused)."""
    if isinstance(packages, str):
        packages = (packages,)
    best = None
    for pkg in packages:
        for m in re.finditer(rf"package={re.escape(pkg)}\n", dump):
            st = re.search(r"state=PlaybackState \{state=(\w+)\(\d+\).*?updated=(\d+)", dump[m.end():m.end() + 4000])
            if st and st.group(1) == "PLAYING":
                best = max(best or 0, int(st.group(2)))
    return best


async def playing_since(pkg, since_ms, timeout=30):
    """True once a media session of pkg (one package or several) turned PLAYING after since_ms
    (an uptime from uptime_ms), or one of them is in front with its session PLAYING (a player that
    was already playing takes the new stream without a state change)."""
    packages = (pkg,) if isinstance(pkg, str) else tuple(pkg)
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        await asyncio.sleep(1.5)
        try:
            dump = await S.tv.adb("shell", "dumpsys media_session", timeout=8)
            at = session_playing_since(dump, packages)
            if at is not None and at >= since_ms:
                return True
            front = (await top_activity()).split("/")[0]
            if front in packages and front != STREMIO and session_playing_since(dump, front) is not None:
                return True
        except Exception:
            continue
    return False


def stremio_link(best, season=None, episode=None):
    imdb = (best or {}).get("imdb") or ""
    if not re.fullmatch(r"tt\d+", imdb):
        return None
    if best.get("type") == "tv":
        if season and episode:
            return f"stremio:///detail/series/{imdb}/{imdb}:{int(season)}:{int(episode)}"
        return f"stremio:///detail/series/{imdb}"
    return f"stremio:///detail/movie/{imdb}/{imdb}"


def stream_cards(boxes):
    """The stream rows on a Stremio title page: focusable boxes that hold no other focusable box (the
    page itself is focusable too and holds every stream's text), smaller than half the screen, with a
    quality or an add-on tag ("[RD+] Torrentio")."""
    def leaf(b):
        return not any(o is not b and o["box"] != b["box"] and inside(o["box"], b["box"]) for o in boxes)
    return [b for b in boxes if b["texts"] and not b["id"].startswith("meta_detail_btn")
            and area(b["box"]) < 1920 * 1080 // 2 and leaf(b)
            and any(QUALITY.search(t) or t.startswith("[") for t in b["texts"])]


def pick_stream(cards, quality=None):
    """The card to play: the first in the add-on's own order, unless a preferred quality is set.
    A cached debrid stream ("[RD+]", "[AD+]", ...) beats one that would have to download first."""
    if not cards:
        return None

    def cached(c):
        tag = re.match(r"\[([^\]]*)\]", joined(c))
        return tag is None or "+" in tag.group(1)

    pool = [c for c in cards if cached(c)] or cards
    for q in quality or []:
        q = str(q).lower()
        for c in pool:
            if re.search(rf"\b{re.escape(q)}\b", joined(c).lower()):
                return c
    return pool[0]


async def stremio_play(best, season, episode, who):
    app = APPS[0]
    link = stremio_link(best, season, episode)
    if not link:
        return None
    cfg = settings("stremio")
    await S.tv.start_intent(link, STREMIO, cold=False)
    if not await S.tv.wait_for_app({STREMIO}, timeout=10):
        return None
    title = best["title"]
    if best.get("type") == "tv" and not (season and episode):
        note = f"Opened {title} in Stremio. Pick the episode on the TV."
        return S.finish_play(best, app, "deeplink", note, season, episode, who) | {"started": False}

    if cfg.get("addon"):
        if await focus_on(lambda t: t.strip().lower() == str(cfg["addon"]).lower(), scroll=None, max_steps=8):
            await press("DPAD_CENTER", gap=1.0)
    cards = []
    for _ in range(20):   # the add-ons answer in a few seconds
        try:
            _, boxes = await screen()
        except Exception:
            boxes = []
        cards = stream_cards(boxes)
        if cards:
            break
        await asyncio.sleep(1.5)
    card = pick_stream(cards, cfg.get("quality"))
    if not card:
        note = f"Opened {title} in Stremio, but no streams came up. Pick one on the TV."
        return S.finish_play(best, app, "deeplink", note, season, episode, who) | {"started": False}
    want = card["texts"][-1]
    if not card["focused"]:
        await focus_on(lambda t: want in t, scroll=None, max_steps=10)
    since = await uptime_ms()
    await press("DPAD_CENTER")
    started = await playing_since(stremio_players(), since, timeout=30)
    log.info("stremio: %s, stream %r, %s", title, joined(card)[:80], "playing" if started else "not playing")
    note = (f"{title} is playing in Stremio." if started
            else f"Stremio is open on {title}, but it has not started. Pick a stream on the TV.")
    return S.finish_play(best, app, "deeplink", note, season, episode, who) | {"started": started}


async def after_find(best, season=None, episode=None, service=None, who=None):
    """play() found the title on JustWatch: play it in Stremio when this fork says so."""
    if service not in (None, "stremio") or not ready(who) or S.is_installed(APPS[0]) is False:
        return None
    mode = settings("stremio").get("mode", "always")
    if service is None:
        if mode == "named":
            return None
        if mode == "fallback" and any(
                S.apps.BY_ID.get(p["service"]) and p["playable"] and S.is_installed(S.apps.BY_ID[p["service"]]) is not False
                for p in best["providers"]):
            return None
    try:
        key = ("stremio", best.get("imdb"), season, episode)
        return await once(key, lambda: stremio_play(best, season, episode, who))
    except Exception as e:
        log.warning("stremio failed, back to the usual way: %s %s", type(e).__name__, e)
        return None


# ---------- Seasons4U ----------
# nickname: (full name, the city if only one team has it, other words people say)
NFL = {
    "cardinals": ("Arizona Cardinals", "arizona", []), "falcons": ("Atlanta Falcons", "atlanta", []),
    "ravens": ("Baltimore Ravens", "baltimore", []), "bills": ("Buffalo Bills", "buffalo", []),
    "panthers": ("Carolina Panthers", "carolina", []), "bears": ("Chicago Bears", "chicago", []),
    "bengals": ("Cincinnati Bengals", "cincinnati", []), "browns": ("Cleveland Browns", "cleveland", []),
    "cowboys": ("Dallas Cowboys", "dallas", []), "broncos": ("Denver Broncos", "denver", []),
    "lions": ("Detroit Lions", "detroit", []), "packers": ("Green Bay Packers", "green bay", []),
    "texans": ("Houston Texans", "houston", []), "colts": ("Indianapolis Colts", "indianapolis", []),
    "jaguars": ("Jacksonville Jaguars", "jacksonville", ["jags"]),
    "chiefs": ("Kansas City Chiefs", "kansas city", []), "raiders": ("Las Vegas Raiders", "las vegas", []),
    "chargers": ("Los Angeles Chargers", None, ["bolts"]), "rams": ("Los Angeles Rams", None, []),
    "dolphins": ("Miami Dolphins", "miami", ["fins"]), "vikings": ("Minnesota Vikings", "minnesota", []),
    "patriots": ("New England Patriots", "new england", ["pats"]),
    "saints": ("New Orleans Saints", "new orleans", []), "giants": ("New York Giants", None, []),
    "jets": ("New York Jets", None, []), "eagles": ("Philadelphia Eagles", "philadelphia", ["philly"]),
    "steelers": ("Pittsburgh Steelers", "pittsburgh", []), "49ers": ("San Francisco 49ers", "san francisco", ["niners"]),
    "seahawks": ("Seattle Seahawks", "seattle", []), "buccaneers": ("Tampa Bay Buccaneers", "tampa bay", ["bucs"]),
    "titans": ("Tennessee Titans", "tennessee", []), "commanders": ("Washington Commanders", "washington", []),
}
FILLER = {"the", "a", "game", "games", "nfl", "football", "match", "vs", "v", "versus", "at", "and", "play",
          "watch", "put", "on", "live", "tonight", "today", "now", "seasons4u", "s4u", "in", "s"}


def teams_in(text):
    """The NFL teams a request names, and whether it names nothing else (a request for a game)."""
    words = re.sub(r"[^a-z0-9@ ]+", " ", (text or "").lower().replace("'", "")).replace("@", " ").split()
    found, used = [], set()
    for nick, (full, city, also) in NFL.items():
        names = [nick, *also, *([city] if city else [])]
        for name in names:
            parts = name.split()
            for i in range(len(words) - len(parts) + 1):
                if words[i:i + len(parts)] == parts:
                    if nick not in found:
                        found.append(nick)
                    used.update(range(i, i + len(parts)))
    rest = [w for i, w in enumerate(words) if i not in used and w not in FILLER]
    return found, not rest


def team_match(nick):
    full = NFL[nick][0]
    return re.compile(rf"\b({re.escape(nick)}|{re.escape(full)})\b", re.I)


def is_game_page(texts):
    labels = {t["label"].strip().upper() for t in texts}
    return "WATCH" in labels or "FEEDS" in labels


async def s4u_play(nicks, title, who):
    app = APPS[1]
    if (await top_activity()).startswith(S4U_PLAYER):
        await press("BACK", gap=1.5)
    await S.tv.launch_package(S4U)
    if not await S.tv.wait_for_app({S4U}, timeout=10):
        return None
    await asyncio.sleep(2.5)
    if not nicks:
        return result(app, "Seasons4U", "app", "Opened Seasons4U.", False)
    wanted = [team_match(n) for n in nicks]
    names = " and ".join(NFL[n][0] for n in nicks)

    def is_game(t):
        return all(w.search(t) for w in wanted)

    texts, _ = await screen()
    if is_game_page(texts):   # it reopens on the last game seen
        if not any(is_game(t["label"]) for t in texts):
            await press("BACK", gap=1.5)
            texts, _ = await screen()
    if not is_game_page(texts) and await focus_on(is_game, scroll=None, max_steps=8):
        await press("DPAD_CENTER", gap=2.5)   # the game's card was already on screen
        texts, _ = await screen()
    if not is_game_page(texts):
        if not await focus_on(lambda t: t.strip() == "Slate", scroll="DPAD_UP", max_steps=15):
            return result(app, names, "app", "Opened Seasons4U, but could not find its Slate tab.", False)
        await press("DPAD_CENTER", gap=2.0)
        if await focus_on(lambda t: t.strip().upper() == "NFL", scroll=None, max_steps=6):
            await press("DPAD_CENTER", gap=2.0)
        card = await focus_on(lambda t: is_game(t), scroll="DPAD_DOWN", max_steps=30)
        if not card:
            return result(app, names, "app", f"Opened Seasons4U, but found no game for the {names} on its Slate.", False)
        await press("DPAD_CENTER", gap=2.5)
        texts, _ = await screen()
    shown = next((t["label"] for t in texts if is_game(t["label"])), names)
    feed = settings("seasons4u").get("feed")
    if feed and await focus_on(lambda t: t.strip().lower() == str(feed).lower(), scroll=None, max_steps=10):
        await press("DPAD_CENTER", gap=1.0)
    if not await focus_on(lambda t: t.strip().upper() == "WATCH", scroll=None, max_steps=10):
        return result(app, shown, "app", f"Opened {shown} in Seasons4U. It has no Watch button yet (not started?).", False)
    await press("DPAD_CENTER")
    started = False
    for _ in range(20):
        await asyncio.sleep(1)
        if (await top_activity()).startswith(S4U_PLAYER):
            started = True
            break
    log.info("seasons4u: %s, %s", shown, "playing" if started else "player did not come up")
    note = f"{shown} is on in Seasons4U." if started else f"Opened {shown} in Seasons4U. Press Watch on the TV."
    return result(app, shown, "deeplink", note, started)


async def before_find(title, season=None, episode=None, service=None, who=None):
    """play() before it looks the title up: a request for an NFL game goes to Seasons4U."""
    if service not in (None, "seasons4u"):
        return None
    nicks, only_teams = teams_in(title)
    if service is None and not (nicks and only_teams):
        return None
    if not ready(who) or S.is_installed(APPS[1]) is False:
        return None
    try:
        return await once(("seasons4u", tuple(nicks)), lambda: s4u_play(nicks, title, who))
    except Exception as e:
        log.warning("seasons4u failed: %s %s", type(e).__name__, e)
        if service == "seasons4u":
            raise
        return None
