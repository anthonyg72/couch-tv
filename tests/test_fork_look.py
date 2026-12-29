"""This fork's Look lab (bridge/fork_look.py): every value it offers passes the bridge's own check."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import server  # noqa: E402
import fork_look  # noqa: E402

CLEAN = fork_look.keep_fork_keys(server.clean_settings)   # as the running bridge has it (fork_look.routes)


class LookLab(unittest.TestCase):
    def test_every_offered_value_is_kept_by_clean_settings(self):
        for key, values in fork_look.KEYS.items():
            for v in values:
                out = fork_look.apply({}, key, v, CLEAN)
                self.assertIsNotNone(out, f"{key}={v!r} refused")
                self.assertEqual(out[key], v)

    def test_other_settings_are_kept(self):
        out = fork_look.apply({"clock": "24h", "look": "night"}, "look", "oled", server.clean_settings)
        self.assertEqual(out, {"clock": "24h", "look": "oled"})

    def test_default_takes_the_key_out(self):
        out = fork_look.apply({"clock": "24h", "look": "night"}, "look", None, server.clean_settings)
        self.assertEqual(out, {"clock": "24h"})

    def test_refused(self):
        self.assertIsNone(fork_look.apply({}, "place", {"lat": 1, "lon": 1}, server.clean_settings))   # not ours
        self.assertIsNone(fork_look.apply({}, "look", "neon", server.clean_settings))
        self.assertIsNone(fork_look.apply({}, "glass_amount", True, server.clean_settings))   # True is not 1
        self.assertIsNone(fork_look.apply({}, "lighter", 1, server.clean_settings))

    def test_defaults_are_offered_values(self):
        d, notes = fork_look.defaults({}, {})
        for k, v in d.items():
            self.assertIn(v, fork_look.KEYS[k], k)
        self.assertEqual(set(d) | set(notes), set(fork_look.KEYS))
        self.assertEqual((d["look"], d["glass_amount"], d["start_focus"], d["moving_tiles"]), ("night", 3, "keep_watching", True))

    def test_defaults_follow_config_json(self):
        d, notes = fork_look.defaults({"clock": "12h", "glass": "lite", "scene_seconds": 30, "lighter": False, "dock_banners": True}, {})
        self.assertEqual((d["clock"], d["glass"], d["scene_seconds"], d["lighter"], d["moving_tiles"]), ("12h", "lite", 30, False, False))
        self.assertIs(d["dock_banners"], True)
        self.assertEqual(notes, {})

    def test_scenes_from_config_then_photos(self):
        st = {"photos": [{"id": "a1", "file": "bridgeab.jpg"}]}
        got = fork_look.scenes({"scenes": ["fog", "night"]}, st)
        self.assertEqual([x["id"] for x in got], ["fog", "night", "golden", "water", "dawn", "p-a1"])
        self.assertEqual([x["on"] for x in got], [True, True, False, False, False, True])
        self.assertEqual(got[-1]["label"], "Your photo 1")

    def test_scenes_from_home_settings(self):
        st = {"scene_order": ["dawn", "gone", "night"], "scenes_off": ["night", "gone"], "photos": [{"id": "b", "url": "https://x/y.jpg"}]}
        got = fork_look.scenes({}, st)
        self.assertEqual([x["id"] for x in got], ["dawn", "night", "golden", "water", "fog", "p-b"])
        self.assertEqual([x["id"] for x in got if not x["on"]], ["night"])

    def test_set_scenes(self):
        order = ["dawn", "night", "golden", "water", "fog"]
        out = fork_look.set_scenes({}, {}, order, ["fog"])
        self.assertEqual(server.clean_settings(out), {"scene_order": order, "scenes_off": ["fog"]})
        self.assertIsNone(fork_look.set_scenes({}, {}, order[:-1], []))           # one missing
        self.assertIsNone(fork_look.set_scenes({}, {}, order, ["nope"]))          # unknown
        self.assertIsNone(fork_look.set_scenes({}, {}, order, order))             # none left on

    def test_video(self):
        out = server.clean_settings(fork_look.set_video({}, url=" https://x/clip.mp4 "))
        self.assertEqual(out, {"video_url": "https://x/clip.mp4", "video": True})
        self.assertEqual(server.clean_settings(fork_look.set_video(out, on=False))["video"], False)
        self.assertEqual(server.clean_settings(fork_look.set_video(out, url="")), {"video_url": "", "video": False})
        self.assertIsNone(fork_look.set_video({}, url="ftp://x"))
        self.assertIsNone(fork_look.set_video({}, on="yes"))

    def test_photo_url(self):
        out = server.clean_settings(fork_look.add_photo_url({}, "https://x/a.jpg", 50))
        self.assertEqual(out["photos"][0]["url"], "https://x/a.jpg")
        self.assertIsNone(fork_look.add_photo_url({}, "javascript:alert(1)", 50))
        self.assertIsNone(fork_look.add_photo_url(out, "https://x/b.jpg", 1))   # full

    def test_fork_keys_survive_the_bridges_check(self):
        upstream = getattr(server.clean_settings, "__wrapped__", server.clean_settings)
        self.assertEqual(upstream({"fork_backdrop": True}), {})   # why the wrap is needed
        self.assertEqual(CLEAN({"fork_backdrop": True, "look": "night"}), {"fork_backdrop": True, "look": "night"})
        self.assertEqual(CLEAN({"fork_backdrop": "yes"}), {})   # only the shape the TV writes
        self.assertEqual(CLEAN({"dock_banners": False}), {"dock_banners": False})
        self.assertIs(fork_look.keep_fork_keys(CLEAN), CLEAN)   # wrapped once, however often the routes are built
        self.assertEqual(fork_look.apply({"look": "night"}, "fork_backdrop", True, CLEAN), {"look": "night", "fork_backdrop": True})
        self.assertEqual(fork_look.apply({"fork_backdrop": True}, "fork_backdrop", None, CLEAN), {})

    def test_deployed_rev(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("ab030785c0ffee\n")
        with patch.object(fork_look, "REV_FILE", f.name):
            self.assertEqual(fork_look.deployed_rev(), "ab030785c0ffee")
        with open(f.name, "w") as g:
            g.write("<script>")
        with patch.object(fork_look, "REV_FILE", f.name):
            self.assertEqual(fork_look.deployed_rev(), "")   # only a commit id
        with patch.object(fork_look, "REV_FILE", f.name + ".gone"):
            self.assertEqual(fork_look.deployed_rev(), "")
        os.remove(f.name)

    def test_routes_are_before_the_remote_catch_all(self):
        paths = [r.resource.get_info().get("path") or r.resource.get_info().get("formatter")
                 for r in server.make_app().router.routes() if r.resource is not None]
        self.assertLess(paths.index("/look"), paths.index("/{path}"))
        self.assertLess(paths.index("/api/fork/version"), paths.index("/{path}"))
        self.assertIn("/api/fork/version", server.OPEN_PATHS)   # the TV home asks it with no key
        self.assertTrue(getattr(server.clean_settings, "fork", False), "the app's settings check keeps the fork's keys")
        self.assertEqual(server.h_settings_set.__globals__["clean_settings"]({"fork_backdrop": False}), {"fork_backdrop": False})


if __name__ == "__main__":
    unittest.main()
