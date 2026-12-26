"""This fork's app pictures (bridge/fork_art.py): one picture makes a banner and an icon, never stretched."""
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import asyncio  # noqa: E402
import json  # noqa: E402
import random  # noqa: E402
import tempfile  # noqa: E402
from unittest.mock import patch  # noqa: E402

os.environ.setdefault("COUCH_DATA", tempfile.mkdtemp(prefix="couchtv-forkart-"))
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import AioHTTPTestCase, TestServer  # noqa: E402
import config  # noqa: E402
import fork_art  # noqa: E402
import server  # noqa: E402
import store  # noqa: E402
from PIL import Image  # noqa: E402

KEY = "test-pairing-key-123456"


def png(w, h, colour=(200, 30, 30, 255), mode="RGBA"):
    b = io.BytesIO()
    Image.new(mode, (w, h), colour if mode == "RGBA" else colour[:3]).save(b, "PNG")
    return b.getvalue()


def opened(data):
    return Image.open(io.BytesIO(data))


class Pictures(unittest.TestCase):
    def test_both_sizes_from_one_picture(self):
        out = fork_art.make_pictures(png(1280, 720))
        self.assertEqual(opened(out["banners"]).size, (640, 360))
        self.assertEqual(opened(out["icons"]).size, (512, 512))

    def test_banner_shaped_picture_fills_the_banner(self):
        im = opened(fork_art.make_pictures(png(1600, 900, mode="RGB"))["banners"]).convert("RGB")
        self.assertEqual(im.getpixel((2, 2)), (200, 30, 30))   # cut to fill: the corner is the picture

    def test_logo_with_see_through_edges_goes_on_dark_grey(self):
        logo = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        logo.paste((250, 200, 0, 255), (100, 100, 300, 300))
        b = io.BytesIO(); logo.save(b, "PNG")
        im = opened(fork_art.make_pictures(b.getvalue())["banners"]).convert("RGB")
        self.assertEqual(im.getpixel((2, 2)), fork_art.DARK[:3])
        self.assertEqual(im.getpixel((320, 180)), (250, 200, 0))   # the logo, whole, in the middle

    def test_square_picture_is_centred_whole_on_a_banner(self):
        sq = Image.new("RGB", (500, 500), (10, 120, 220))
        sq.paste((255, 255, 255), (0, 0, 500, 40))   # a white strip at the top must survive (not cut off)
        b = io.BytesIO(); sq.save(b, "PNG")
        im = opened(fork_art.make_pictures(b.getvalue())["banners"]).convert("RGB")
        top = round(360 * 0.03) + 3                      # inside the 94% margin's top edge
        self.assertGreater(sum(im.getpixel((320, top))), 700)   # the white strip is still on the banner

    def test_not_a_picture(self):
        with self.assertRaises(ValueError):
            fork_art.make_pictures(b"not a picture at all")
        with self.assertRaises(ValueError):
            fork_art.make_pictures(png(10, 10))

    def test_packages(self):
        self.assertTrue(fork_art.valid_package("com.android.s4u"))
        for bad in ("s4u", "com..x", "../etc/passwd", "com.x;rm -rf /", "", None, "a." + "b" * 300):
            self.assertFalse(fork_art.valid_package(bad), bad)



def big_jpeg(w=2400, h=1600):
    """A photo-sized JPEG over 1 MB (noise does not compress), past aiohttp's 1 MB request.read() limit."""
    rnd = random.Random(7)
    im = Image.frombytes("RGB", (w, h), bytes(rnd.getrandbits(8) for _ in range(w * h * 3)))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=95)
    return b.getvalue()


class FakeDev:
    def __init__(self):
        self.pushed = {}

    async def push(self, stream, dest, transport_timeout_s=None, read_timeout_s=None):
        self.pushed[dest] = stream.read()


class FakeTV:
    """Only what fork_art uses of the bridge's Android TV."""
    kind = "android"

    def __init__(self, front):
        self._dev, self._adb_cmd_lock, self.front, self.shell = FakeDev(), asyncio.Lock(), front, []

    async def adb(self, *args, timeout=None):
        self.shell.append(" ".join(args))
        return ""

    async def adb_connect(self):
        return True

    async def front_package(self):
        return self.front


class Upload(AioHTTPTestCase):
    H = {"Authorization": "Bearer " + KEY}

    async def get_application(self):
        self.data = tempfile.mkdtemp(prefix="couchtv-forkart-")
        self.tv = FakeTV("com.stremio.one")
        self._patches = [patch.object(config, "PAIRING_KEY", KEY), patch.object(store, "DATA", self.data),
                         patch.dict(server.TVS, {server._current.get(): self.tv}),
                         patch.object(server, "effective_order", lambda: ([{"package": "com.android.s4u", "name": "Seasons4U"}], 1, True)),
                         patch.object(fork_art, "S", server)]
        for p in self._patches:
            p.start()
        app = web.Application(middlewares=[server.middleware])
        fork_art.routes(app.router)
        return app

    async def get_server(self, app):
        return TestServer(app, host="127.0.0.1")

    def tearDown(self):
        super().tearDown()
        for p in self._patches:
            p.stop()

    async def test_a_photo_over_1_mb_becomes_both_pictures_on_the_tv(self):
        raw = big_jpeg()
        self.assertGreater(len(raw), 1024 * 1024)
        r = await self.client.post("/api/fork/art?package=com.android.s4u", data=raw, headers={**self.H, "Content-Type": "image/jpeg"})
        self.assertEqual(r.status, 200, await r.text())
        j = await r.json()
        self.assertFalse(j["shown"])   # an app is in front: the home is not restarted over it
        self.assertEqual(j["apps"][0]["package"], "com.android.s4u")
        self.assertTrue(j["apps"][0]["custom"])
        dests = sorted(self.tv._dev.pushed)
        self.assertEqual(dests, [fork_art.TV_DIR + "/banners/com.android.s4u.png", fork_art.TV_DIR + "/icons/com.android.s4u.png"])
        self.assertEqual(opened(self.tv._dev.pushed[dests[0]]).size, (640, 360))
        self.assertFalse(any("am start" in c for c in self.tv.shell))
        self.assertTrue(os.path.exists(os.path.join(self.data, "fork-art", "icons", "com.android.s4u.png")))
        r = await self.client.get("/api/fork/art/image?package=com.android.s4u&kind=icons", headers=self.H)
        self.assertEqual((r.status, opened(await r.read()).size), (200, (512, 512)))

    async def test_the_home_in_front_restarts_to_show_it(self):
        self.tv.front = fork_art.HOME_APP
        r = await self.client.post("/api/fork/art?package=com.android.s4u", data=png(800, 450), headers={**self.H, "Content-Type": "image/png"})
        self.assertEqual(r.status, 200)
        self.assertTrue((await r.json())["shown"])
        self.assertTrue(any("am start -n " + fork_art.HOME_APP in c for c in self.tv.shell))

    async def test_refused_without_the_key_or_with_a_bad_package(self):
        r = await self.client.post("/api/fork/art?package=com.android.s4u", data=png(800, 450), headers={"Content-Type": "image/png"})
        self.assertEqual(r.status, 401)
        r = await self.client.post("/api/fork/art?package=x;reboot", data=png(800, 450), headers={**self.H, "Content-Type": "image/png"})
        self.assertEqual(r.status, 400)
        r = await self.client.post("/api/fork/art?package=com.android.s4u", data=b"not a picture" * 10, headers={**self.H, "Content-Type": "image/png"})
        self.assertEqual(r.status, 400)
        self.assertEqual(self.tv._dev.pushed, {})
        self.assertEqual(self.tv.shell, [])

    async def test_remove(self):
        await self.client.post("/api/fork/art?package=com.android.s4u", data=png(800, 450), headers={**self.H, "Content-Type": "image/png"})
        r = await self.client.post("/api/fork/art/remove", data=json.dumps({"package": "com.android.s4u"}),
                                   headers={**self.H, "Content-Type": "application/json"})
        self.assertEqual(r.status, 200)
        self.assertFalse((await r.json())["apps"][0]["custom"])
        self.assertTrue(any(c.startswith("shell rm -f " + fork_art.TV_DIR) for c in self.tv.shell))


if __name__ == "__main__":
    unittest.main()
