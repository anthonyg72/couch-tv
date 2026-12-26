"""This fork's Look lab (bridge/fork_look.py): every value it offers passes the bridge's own check."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bridge"))
import server  # noqa: E402
import fork_look  # noqa: E402


class LookLab(unittest.TestCase):
    def test_every_offered_value_is_kept_by_clean_settings(self):
        for key, values in fork_look.KEYS.items():
            for v in values:
                out = fork_look.apply({}, key, v, server.clean_settings)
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
        d, notes = fork_look.defaults({"clock": "12h", "glass": "lite", "scene_seconds": 30, "lighter": False}, {})
        self.assertEqual((d["clock"], d["glass"], d["scene_seconds"], d["lighter"], d["moving_tiles"]), ("12h", "lite", 30, False, False))
        self.assertEqual(notes, {})

    def test_routes_are_before_the_remote_catch_all(self):
        paths = [r.resource.get_info().get("path") or r.resource.get_info().get("formatter")
                 for r in server.make_app().router.routes() if r.resource is not None]
        self.assertLess(paths.index("/look"), paths.index("/{path}"))


if __name__ == "__main__":
    unittest.main()
