"""This fork's Look lab: the TV home's look settings on one phone page, at /look on the bridge.

Each tap changes one Home setting in the bridge's copy. The TV home notices at its next phone inbox ask
(every second while this page is in use, phonepage.FAST_MS) and starts the home again with it, so the
change shows on the TV in a second or two without opening Home settings with the remote.

Nothing new is stored: the value goes through the bridge's own clean_settings, the same check a TV's own
save goes through, and is refused if that drops it. Only the keys in GROUPS can be changed here.
"""
import os
import re
import secrets
import time

from aiohttp import web

S = None   # bridge/server.py, set there

# (group, [(key, label, [(value, label), ...]), ...]). Values as the TV home writes them (tv-home/web/app.js, lookRows).
ON_OFF = [(True, "On"), (False, "Off")]
GROUPS = [
    ("Look", [
        ("look", "Look", [("night", "Night"), ("oled", "OLED"), ("classic", "Classic"), ("loop", "Loop")]),
        ("lighter", "Lighter home (for slow TVs)", ON_OFF),
        ("christmas_look", "Christmas look", ON_OFF),
    ]),
    ("Scenes", [
        ("scene_seconds", "Each scene stays", [(n, f"{n} s") for n in (10, 15, 20, 30, 45, 60, 120)]),
        ("sun_sync", "Scenes follow the sun", ON_OFF),
        ("idle_photo_seconds", "Hide rows when idle", [(0, "Off")] + [(n, f"{n} s") for n in (5, 10, 15, 30, 60)]),
        ("hi_res", "4K pictures", [("auto", "Auto"), ("always", "Always"), ("off", "Off")]),
    ]),
    ("Clock", [
        ("show_clock", "Clock", ON_OFF),
        ("clock", "Clock type", [("12h", "12 hour"), ("24h", "24 hour")]),
        ("clock_seconds", "Seconds", ON_OFF),
        ("clock_style", "Clock glass", [("frosted", "Frosted"), ("liquid", "Liquid")]),
    ]),
    ("Glass", [
        ("glass", "Glass panels", [("on", "On"), ("lite", "No blur"), ("off", "Off")]),
        ("glass_amount", "How clear", [(n, str(n)) for n in range(1, 6)]),
        ("moving_tiles", "Moving tiles", ON_OFF),
    ]),
    ("App icons", [
        ("icon_set", "Icon style", [(v, v.capitalize()) for v in ("builtin", "line", "solid", "duotone", "tile", "glass", "playful", "mac")]),
        ("glass_icons", "Glass app icons", ON_OFF),
        ("glass_focus", "Focused app (glass icons)", [("colour", "Its colours"), ("glass", "Stays glass")]),
        ("dock", "Dock (Night look)", [("mac", "Mac wave"), ("classic", "Classic")]),
        ("dock_banners", "App tiles (Night look)", [(True, "Wide banners"), (False, "Square icons")]),   # app.js reads it; fork_look keeps it
        ("dock_glass", "Mac dock glass", [("liquid", "Liquid"), ("frosted", "Frosted")]),
    ]),
    ("Keep watching", [
        ("keep_watching", "Keep watching row", ON_OFF),
        ("keep_watching_style", "Shown as", [("card", "Cards"), ("poster", "Posters")]),
        ("shelf_follows_app", "Follows the app you're on", ON_OFF),
        ("input_tile", "Inputs tile first", ON_OFF),
        ("start_focus", "Home starts on", [("people", "People"), ("keep_watching", "Keep watching"), ("apps", "Apps")]),
        ("fork_backdrop", "Background follows the card (Night)", ON_OFF),   # this fork's, tv-home/web/fork-home.js
    ]),
    ("Other", [
        ("nav_sound", "Click sound", [("system", "TV's own"), ("soft", "Soft"), ("off", "Off")]),
        ("gear_menu", "Gear menu", [("full", "Full"), ("short", "Short")]),
    ]),
]
KEYS = {k: [v for v, _ in opts] for _, rows in GROUPS for k, _, opts in rows}
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fork_look.html")


def schema():
    return [{"name": g, "rows": [{"key": k, "label": lab, "options": [{"value": v, "label": l} for v, l in opts]}
                                 for k, lab, opts in rows]} for g, rows in GROUPS]


def apply(settings, key, value, clean):
    """settings with key set to value (or taken out with value None, so the TV's default applies again).
    None when the key is not one of ours or the value is not one the TV home writes."""
    if key not in KEYS or (value is not None and value not in KEYS[key]):
        return None
    if value is not None and type(value) is not type(KEYS[key][KEYS[key].index(value)]):
        return None   # True is not 1
    s = dict(settings)
    if value is None:
        s.pop(key, None)
    else:
        s[key] = value
    out = clean(s)
    if value is not None and out.get(key) != value:
        return None   # the bridge's own check refused it
    return out


def _pick(v, allowed, fallback):
    return v if v in allowed and type(v) is type(fallback) else fallback


def defaults(home, settings):
    """What the TV home shows for each key nobody has set: config.json's home section, else the app's own
    value (tv-home/web/app.js, readConfig). ({key: value}, {key: note}) - a note where it is the TV's call."""
    h = home or {}
    glass = _pick(h.get("glass"), ("on", "lite"), "off")
    d = {
        "look": _pick(h.get("look"), ("night", "oled", "classic", "loop"), "night"),
        "christmas_look": h.get("christmas_look") is True,
        "scene_seconds": _pick(h.get("scene_seconds"), KEYS["scene_seconds"], 20),
        "sun_sync": bool(h.get("sun_sync")),
        "idle_photo_seconds": _pick(h.get("idle_photo_seconds"), KEYS["idle_photo_seconds"], 0),
        "hi_res": "always" if h.get("hi_res") == "always" else "off" if h.get("hi_res") in (False, "off") else "auto",
        "show_clock": h.get("show_clock") is not False,
        "clock_seconds": h.get("clock_seconds") is True,
        "clock_style": "liquid" if h.get("clock_style") == "liquid" else "frosted",
        "glass": glass,
        "glass_amount": _pick(h.get("glass_amount"), KEYS["glass_amount"], 3),
        "moving_tiles": h["moving_tiles"] if isinstance(h.get("moving_tiles"), bool) else (settings.get("glass") or glass) != "lite",
        "icon_set": _pick(h.get("icon_set"), KEYS["icon_set"], "builtin"),
        "glass_icons": h.get("glass_icons") is True,
        "glass_focus": "glass" if h.get("glass_focus") == "glass" else "colour",
        "dock": "mac" if h.get("dock") == "mac" else "classic",
        "dock_banners": h.get("dock_banners") is True,
        "dock_glass": "liquid" if h.get("dock_glass") == "liquid" else "frosted",
        "keep_watching": h.get("keep_watching") is not False,
        "keep_watching_style": "poster" if h.get("keep_watching_style") == "poster" else "card",
        "shelf_follows_app": h.get("shelf_follows_app") is True,
        "input_tile": h.get("input_tile") is True,
        "start_focus": _pick(h.get("start_focus"), KEYS["start_focus"], "keep_watching"),
        "fork_backdrop": False,
        "nav_sound": _pick(h.get("nav_sound"), KEYS["nav_sound"], "system"),
        "gear_menu": "short" if h.get("gear_menu") == "short" else "full",
    }
    notes = {}
    if isinstance(h.get("lighter"), bool):
        d["lighter"] = h["lighter"]
    else:
        notes["lighter"] = "Default: the TV decides (it turns this on by itself on a slow TV)"
    if h.get("clock") in ("12h", "24h"):
        d["clock"] = h["clock"]
    else:
        notes["clock"] = "Default: follows the TV's own clock setting"
    return d, notes


BUILT_IN = [("night", "Night"), ("golden", "Golden hour"), ("water", "Waterline"), ("fog", "Fog"), ("dawn", "Rainforest dawn")]
_MINE_ID = re.compile(r"[a-z0-9]{1,24}")
_URL = re.compile(r"https?://\S+")


def _photos(settings):
    return [p for p in (settings.get("photos") or []) if isinstance(p, dict) and p.get("id") and (p.get("file") or p.get("url"))]


def scenes(home, settings):
    """The scenes that take turns, in order, as the TV home works them out (app.js sceneState): Home
    settings' scene_order and scenes_off when set, else home.scenes from config.json with the other
    built-in ones off. Your own scenes (home.my_scenes) and photos are on unless switched off."""
    builtin = [i for i, _ in BUILT_IN]
    names = dict(BUILT_IN)
    mine = []
    for m in (home or {}).get("my_scenes") or []:
        mid = m.get("id") if isinstance(m, dict) else None
        if isinstance(mid, str) and _MINE_ID.fullmatch(mid) and mid not in builtin + ["own", "mine"] + mine:
            mine.append(mid)
            names[mid] = (m.get("name") or "")[:40] if isinstance(m.get("name"), str) and m.get("name") else f"Your scene {len(mine)}"
    photos = _photos(settings)
    for n, p in enumerate(photos, 1):
        names["p-" + p["id"]] = f"Your photo {n}"
    ids = builtin + mine + ["p-" + p["id"] for p in photos]
    if isinstance(settings.get("scene_order"), list):
        order = [i for i in dict.fromkeys(settings["scene_order"]) if i in ids]
        order += [i for i in ids if i not in order]
        off = [i for i in (settings.get("scenes_off") or []) if i in ids]
    else:
        lib = builtin + mine
        pick = [i for i in dict.fromkeys((home or {}).get("scenes") or []) if i in lib] or builtin
        order = pick + [i for i in ids if i not in pick]
        off = [i for i in builtin if i not in pick]
    return [{"id": i, "label": names[i], "on": i not in off,
             "kind": "photo" if i.startswith("p-") else "mine" if i in mine else "builtin"} for i in order]


def _state():
    now = S.home_settings()["settings"]
    d, notes = defaults(S.config.HOME, now)
    url = now["video_url"] if "video_url" in now else (S.config.HOME.get("video_url") or "")
    return {"groups": schema(), "values": {k: now[k] for k in KEYS if k in now}, "defaults": d, "notes": notes,
            "scenes": scenes(S.config.HOME, now),
            "photos": [{"id": p["id"], **({"file": p["file"]} if p.get("file") else {"url": p["url"]})} for p in _photos(now)],
            "max_photos": S.MAX_PHOTOS,
            "video": {"url": url, "on": bool(url) and (now["video"] if isinstance(now.get("video"), bool) else True)}}


def set_scenes(home, settings, order, off):
    """settings with this scene order and these switched off; None if an id is unknown or none would be left on."""
    have = [x["id"] for x in scenes(home, settings)]
    if not isinstance(order, list) or not isinstance(off, list) or sorted(order) != sorted(have) or len(set(order)) != len(order):
        return None
    if any(i not in have for i in off) or len(set(off)) >= len(have):
        return None
    s = dict(settings)
    s["scene_order"], s["scenes_off"] = list(order), list(dict.fromkeys(off))
    return s


def set_video(settings, url=None, on=None):
    """settings with a new video link ("" takes it off) and/or the video switched on or off; None if refused."""
    s = dict(settings)
    if url is not None:
        url = url.strip() if isinstance(url, str) else None
        if url is None or (url and (not _URL.fullmatch(url) or len(url) > 2000)):
            return None
        s["video_url"] = url
        s["video"] = bool(url)
    if on is not None:
        if not isinstance(on, bool):
            return None
        s["video"] = on
    return s


def add_photo_url(settings, url, limit):
    url = url.strip() if isinstance(url, str) else ""
    photos = _photos(settings)
    if not _URL.fullmatch(url) or len(url) > 2000 or len(photos) >= limit:
        return None
    s = dict(settings)
    s["photos"] = list(settings.get("photos") or []) + [{"id": format(int(time.time() * 1000), "x")[-8:] + secrets.token_hex(2), "url": url}]
    return s


async def _save(s, what):
    if s is None:
        raise S.ApiError(400, f"not a {what} the TV takes")
    S._write_settings(S.clean_settings(s))
    S.phonepage.phone_used(S._current.get())
    return S.ok(**_state())


async def h_scenes(request):
    data = await S.body(request)
    return await _save(set_scenes(S.config.HOME, S.home_settings()["settings"], data.get("order"), data.get("off")), "scene list")


async def h_video(request):
    data = await S.body(request)
    return await _save(set_video(S.home_settings()["settings"], data.get("url"), data.get("on")), "video link")


async def h_photo_url(request):
    data = await S.body(request)
    return await _save(add_photo_url(S.home_settings()["settings"], data.get("url"), S.MAX_PHOTOS), "photo address")


async def h_page(request):
    return web.FileResponse(PAGE, headers={"Cache-Control": "no-store"})


async def h_get(request):
    S.phonepage.phone_used(S._current.get())   # the TV asks every second for the next 2 minutes
    return S.ok(**_state())


async def h_set(request):
    data = await S.body(request)
    key = data.get("key")
    s = apply(S.home_settings()["settings"], key, data.get("value"), S.clean_settings)
    if s is None:
        raise S.ApiError(400, "not a Look lab setting or value")
    S._write_settings(s)
    S.phonepage.phone_used(S._current.get())
    return S.ok(**_state())


# Home settings keys the TV home reads that the bridge's clean_settings does not keep: this fork's own, and
# dock_banners (app.js reads ST.dock_banners, but only config.json's home.dock_banners reaches it upstream). It is
# wrapped once to let these through too (in the shape the TV reads them), or the next save would drop them.
FORK_KEYS = {"fork_backdrop": bool, "dock_banners": bool}


def keep_fork_keys(clean):
    if getattr(clean, "fork", False):
        return clean

    def wrapped(s):
        out = clean(s)
        if isinstance(s, dict):
            for k, kind in FORK_KEYS.items():
                if type(s.get(k)) is kind:
                    out[k] = s[k]
        return out
    wrapped.fork = True
    wrapped.__wrapped__ = clean
    wrapped.__doc__ = clean.__doc__
    return wrapped


REV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".fork-rev")


def deployed_rev():
    """The commit fork/deploy.sh put on this server ("" when run some other way)."""
    try:
        with open(REV_FILE) as f:
            rev = f.read().strip()
        return rev if re.fullmatch(r"[0-9a-f]{7,40}", rev) else ""
    except OSError:
        return ""


async def h_version(request):
    """What the TV home compares to reload itself after a deploy (tv-home/web/fork-home.js)."""
    return web.json_response({"ok": True, "rev": deployed_rev()}, headers={"Cache-Control": "no-store"})


def routes(r):
    S.clean_settings = keep_fork_keys(S.clean_settings)   # server.py calls it by its global name
    import fork_music   # a PLAYING session with no sound on the TV is not playing (bridge/fork_music.py)
    fork_music.S = S
    S.music_now = fork_music.wrap(S.music_now)   # h_music calls it by its global name
    S.OPEN_PATHS.add("/api/fork/version")   # the commit only (a public repo): the TV home asks it with no key
    r.add_get("/api/fork/version", h_version)
    import fork_art   # app pictures (bridge/fork_art.py), on the same page
    fork_art.S = S
    fork_art.routes(r)
    r.add_get("/look", h_page)
    r.add_get("/api/fork/look", h_get)
    r.add_post("/api/fork/look", h_set)
    r.add_post("/api/fork/look/scenes", h_scenes)
    r.add_post("/api/fork/look/video", h_video)
    r.add_post("/api/fork/look/photo-url", h_photo_url)
