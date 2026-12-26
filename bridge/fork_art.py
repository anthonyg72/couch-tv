"""This fork's app pictures: a picture for any app, chosen on the phone (the Look lab), shown on the TV.

The TV home already shows your own app pictures (docs/TV-HOME.md, "Your own app icons"): a PNG named after
the app's package in custom/icons and custom/banners in the home's own folder on the TV, which
tv-home/tools/app-icons.sh copies there from a computer. This does the same from the phone: the bridge
makes a 16:9 banner and a square icon from one picture, keeps a copy in its data folder (so they can be
sent again after the home is reinstalled), and copies them over its own ADB link.

A picture that is not the shape of the tile is never stretched or cut: it is centred over a blurred, darker
copy of itself (or over a dark grey when it has see-through edges, like a logo).
"""
import asyncio
import io
import os
import re

from aiohttp import web

S = None   # bridge/server.py, set by fork_look.routes

HOME_APP = "app.couchtv.launcher"
TV_DIR = f"/sdcard/Android/data/{HOME_APP}/files/custom"
KINDS = {"banners": (640, 360), "icons": (512, 512)}
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")   # the rule the app keeps (CustomArt.kt)
MAX_UPLOAD = 25 * 1024 * 1024
DARK = (28, 28, 34, 255)


def valid_package(pkg):
    return isinstance(pkg, str) and len(pkg) <= 255 and PACKAGE.fullmatch(pkg) is not None


def _see_through_edges(im):
    """True when the picture's border is partly transparent (a logo cut out): then it goes on dark grey."""
    if im.mode != "RGBA":
        return False
    a = im.getchannel("A")
    w, h = im.size
    edge = [a.getpixel((x, y)) for x in range(0, w, max(1, w // 32)) for y in (0, h - 1)] + \
           [a.getpixel((x, y)) for y in range(0, h, max(1, h // 32)) for x in (0, w - 1)]
    return min(edge) < 250


def fit(im, size):
    """im made exactly size: cut to fill when the shapes are within 12% of each other, else centred whole
    (with a margin) over a blurred, darker copy of itself, or over dark grey for a cut-out logo."""
    from PIL import Image, ImageFilter, ImageOps, ImageEnhance
    W, H = size
    w, h = im.size
    if abs((w / h) / (W / H) - 1) <= 0.12 and not _see_through_edges(im):
        return ImageOps.fit(im.convert("RGBA"), size, Image.LANCZOS)
    if _see_through_edges(im):
        back = Image.new("RGBA", size, DARK)
        margin = 0.86
    else:
        back = ImageOps.fit(im.convert("RGBA"), size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(max(W, H) / 24))
        back = ImageEnhance.Brightness(back).enhance(0.55)
        margin = 0.94
    scale = min(W * margin / w, H * margin / h)
    sharp = im.convert("RGBA").resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    back.alpha_composite(sharp, ((W - sharp.width) // 2, (H - sharp.height) // 2))
    return back


def make_pictures(raw):
    """{kind: PNG bytes} for both kinds from one uploaded picture; ValueError when it is not a picture."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(raw))   # reads the size only
    except Exception:
        raise ValueError("That file is not a picture the server can read (JPEG, PNG or WebP).")
    if im.width < 32 or im.height < 32:
        raise ValueError("That picture is too small.")
    if im.width * im.height > 60_000_000:   # before decoding it: never hold a huge picture in memory
        raise ValueError("That picture is too big.")
    try:
        im.load()
    except Exception:
        raise ValueError("That file is not a picture the server can read (JPEG, PNG or WebP).")
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA")
    out = {}
    for kind, size in KINDS.items():
        b = io.BytesIO()
        fit(im, size).save(b, "PNG", optimize=True)
        out[kind] = b.getvalue()
    return out


# ------------------------------------------------------------------ the server's copy

def _dir(kind):
    d = os.path.join(S.store.DATA, "fork-art", kind)
    os.makedirs(d, exist_ok=True)
    return d


def _path(kind, pkg):
    return os.path.join(_dir(kind), pkg + ".png")


def saved_packages():
    try:
        return sorted(f[:-4] for f in os.listdir(_dir("banners")) if f.endswith(".png") and valid_package(f[:-4]))
    except OSError:
        return []


# ------------------------------------------------------------------ the TV

def _android_tv():
    t = S.TVS[S._current.get()]
    if getattr(t, "kind", "android") != "android" or not hasattr(t, "_dev"):
        raise S.ApiError(400, "App pictures work on Android TVs only.")
    return t


async def _shell(t, cmd, timeout=10):
    return await t.adb("shell", cmd, timeout=timeout)


async def _push(t, data, dest):
    if not await t.adb_connect():
        raise S.ApiError(503, "The server cannot reach the TV over its link right now. Is the TV on?")
    async with t._adb_cmd_lock:
        await asyncio.wait_for(t._dev.push(io.BytesIO(data), dest, transport_timeout_s=20, read_timeout_s=20), 60)


async def home_in_front(t):
    return await t.front_package() == HOME_APP   # the bridge's own check (topResumedActivity), as play() uses


async def restart_home(t):
    await _shell(t, f"am start -n {HOME_APP}/.MainActivity --ez restart true", timeout=10)


async def _restart_if_home(t):
    """Restarts the home so it shows the change, only when it is what is in front (never over an app)."""
    if await home_in_front(t):
        await restart_home(t)
        return True
    return False


async def send(t, pkg):
    """Copies this app's saved pictures to the TV (replacing any older one of another type)."""
    for kind in KINDS:
        p = _path(kind, pkg)
        if not os.path.exists(p):
            continue
        with open(p, "rb") as f:
            data = f.read()
        await _shell(t, f"mkdir -p {TV_DIR}/{kind} && rm -f {TV_DIR}/{kind}/{pkg}.png {TV_DIR}/{kind}/{pkg}.jpg {TV_DIR}/{kind}/{pkg}.webp")
        await _push(t, data, f"{TV_DIR}/{kind}/{pkg}.png")


async def on_tv(t):
    out = await _shell(t, f"ls {TV_DIR}/banners {TV_DIR}/icons 2>/dev/null", timeout=8) or ""
    return {os.path.splitext(x.strip())[0] for x in out.split() if x.strip().endswith((".png", ".jpg", ".webp"))}


# ------------------------------------------------------------------ the phone page's calls

async def _state(t=None):
    apps, line, _saved = S.effective_order()
    names = {a["package"]: a.get("name") or a["package"] for a in apps}
    saved = saved_packages()
    tv_has, reachable = set(), False
    if t is not None:
        try:
            tv_has, reachable = await on_tv(t), True
        except Exception:
            pass
    order = [a["package"] for a in apps]
    listed = order + [p for p in saved if p not in order]
    return {"apps": [{"package": p, "name": names.get(p, p), "dock": i < line if p in order else False,
                      "custom": p in saved, "on_tv": p in tv_has} for i, p in enumerate(listed)],
            "reachable": reachable}


async def h_list(request):
    try:
        t = _android_tv()
    except Exception:
        t = None
    return S.ok(**await _state(t))


_one = [None]   # (loop, lock): one picture decoded at a time, as the bridge's own photo upload does


def _refuse(status, msg):
    """A refused upload closes the connection, so its unread bytes are never taken as the next request."""
    resp = web.json_response({"ok": False, "error": msg}, status=status)
    resp.force_close()
    return resp


async def h_upload(request):
    """The picture itself is the body (up to 25 MB), read in pieces as the bridge's photo upload does
    (request.read() stops at aiohttp's 1 MB), only after the middleware checked the key."""
    pkg = request.query.get("package", "")
    if not valid_package(pkg):
        return _refuse(400, "Not an app package.")
    length = request.content_length
    if not length:
        return _refuse(400, "No picture came through. Try again.")
    if length > MAX_UPLOAD:
        return _refuse(413, "Pick a picture under 25 MB.")
    t = _android_tv()
    raw = bytearray()
    async for chunk in request.content.iter_chunked(64 * 1024):
        raw.extend(chunk)
        if len(raw) > MAX_UPLOAD:
            return _refuse(413, "Pick a picture under 25 MB.")
    loop = asyncio.get_running_loop()
    if _one[0] is None or _one[0][0] is not loop:
        _one[0] = (loop, asyncio.Lock())
    try:
        async with _one[0][1]:
            pics = await loop.run_in_executor(None, make_pictures, bytes(raw))
    except ValueError as e:
        raise S.ApiError(400, str(e))
    for kind, data in pics.items():
        tmp = _path(kind, pkg) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, _path(kind, pkg))
    await send(t, pkg)
    shown = await _restart_if_home(t)
    S.phonepage.phone_used(S._current.get())
    return S.ok(shown=shown, **await _state(t))


async def h_remove(request):
    data = await S.body(request)
    pkg = data.get("package")
    if not valid_package(pkg):
        raise S.ApiError(400, "Not an app package.")
    t = _android_tv()
    for kind in KINDS:
        try:
            os.remove(_path(kind, pkg))
        except OSError:
            pass
    await _shell(t, " ; ".join(f"rm -f {TV_DIR}/{k}/{pkg}.png {TV_DIR}/{k}/{pkg}.jpg {TV_DIR}/{k}/{pkg}.webp" for k in KINDS))
    shown = await _restart_if_home(t)
    return S.ok(shown=shown, **await _state(t))


async def h_resend(request):
    """Sends every saved picture to the TV again (after the home was reinstalled, which empties its folder)."""
    t = _android_tv()
    for pkg in saved_packages():
        await send(t, pkg)
    shown = await _restart_if_home(t)
    return S.ok(shown=shown, **await _state(t))


async def h_restart(request):
    """Restarts the home now (it comes to the front), so new pictures show straight away."""
    t = _android_tv()
    await restart_home(t)
    return S.ok(shown=True)


async def h_image(request):
    pkg, kind = request.query.get("package", ""), request.query.get("kind", "banners")
    if not valid_package(pkg) or kind not in KINDS or not os.path.exists(_path(kind, pkg)):
        raise S.ApiError(404, "no such picture")
    return web.FileResponse(_path(kind, pkg), headers={"Content-Type": "image/png", "Cache-Control": "no-store"})


def _tv_link(handler):
    """A dropped ADB link (RuntimeError, a timeout) answers as the TV being out of reach, not "bridge error"."""
    async def wrapped(request):
        try:
            return await handler(request)
        except (RuntimeError, asyncio.TimeoutError, OSError):
            raise S.ApiError(503, "The server cannot reach the TV over its link right now. Is the TV on?")
    return wrapped


def routes(r):
    S.RAW_POSTS.add("/api/fork/art")   # the picture itself is the body (the middleware wants JSON otherwise)
    r.add_get("/api/fork/art", h_list)
    r.add_post("/api/fork/art", _tv_link(h_upload))
    r.add_post("/api/fork/art/remove", _tv_link(h_remove))
    r.add_post("/api/fork/art/resend", _tv_link(h_resend))
    r.add_post("/api/fork/art/restart", _tv_link(h_restart))
    r.add_get("/api/fork/art/image", h_image)
