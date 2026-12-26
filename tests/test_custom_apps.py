"""This fork's Stremio and Seasons4U flows (bridge/custom_apps.py)."""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "bridge"))
import custom_apps as ca  # noqa: E402

# Shapes copied from a real Google TV Streamer (24 Dec 2026), trimmed.
STREMIO_XML = """<?xml version='1.0' ?><hierarchy rotation="0">
<node text="" class="android.widget.FrameLayout" focusable="true" bounds="[0,0][1920,1080]">
<node text="The Shawshank Redemption (1994)" resource-id="com.stremio.one:id/meta_details_label" focusable="false" bounds="[244,220][976,296]"/>
<node text="All" focusable="false" bounds="[264,458][297,493]"/>
<node text="Torrentio RD" focusable="false" bounds="[353,458][518,493]"/>
<node text="" class="android.widget.FrameLayout" focusable="true" focused="true" bounds="[208,551][1000,825]">
  <node text="[RD download] Torrentio&#10;1080p" focusable="false" bounds="[230,639][384,737]"/>
  <node text="Shawshank 1080p BrRip - 1.6GB - YIFY" focusable="false" bounds="[384,637][868,737]"/>
</node>
<node text="" class="android.widget.FrameLayout" focusable="true" focused="false" bounds="[1020,551][1700,825]">
  <node text="[RD+] Torrentio&#10;1080p" focusable="false" bounds="[1020,643][1160,733]"/>
  <node text="Shawshank 1994 REPACK 1080p BluRay x265" focusable="false" bounds="[1160,627][1600,748]"/>
</node>
<node text="" class="android.widget.FrameLayout" focusable="true" focused="false" bounds="[1720,551][1920,825]">
  <node text="[RD+] Torrentio&#10;4k HDR" focusable="false" bounds="[1776,643][1916,733]"/>
</node>
<node text="" resource-id="com.stremio.one:id/meta_detail_btn_trailer" class="android.widget.Button" focusable="true" bounds="[244,924][344,1020]"/>
</node></hierarchy>"""


class Teams(unittest.TestCase):
    def test_game_requests(self):
        self.assertEqual(ca.teams_in("Eagles"), (["eagles"], True))
        self.assertEqual(ca.teams_in("the Eagles game"), (["eagles"], True))
        self.assertEqual(ca.teams_in("Texans @ Eagles"), (["texans", "eagles"], True))
        self.assertEqual(ca.teams_in("Houston Texans vs Philadelphia Eagles"), (["texans", "eagles"], True))
        self.assertEqual(ca.teams_in("put on the Niners game"), (["49ers"], True))
        self.assertEqual(ca.teams_in("Green Bay game tonight"), (["packers"], True))

    def test_not_games(self):
        self.assertEqual(ca.teams_in("History of the Eagles")[1], False)
        self.assertEqual(ca.teams_in("The Philadelphia Story")[1], False)
        self.assertEqual(ca.teams_in("Bluey"), ([], False))
        self.assertEqual(ca.teams_in("New York game"), ([], False))  # two teams there: not a guess

    def test_card_match(self):
        m = ca.team_match("eagles")
        self.assertTrue(m.search("Houston Texans @ Philadelphia Eagles"))
        self.assertTrue(m.search("Texans @ Eagles"))
        self.assertFalse(m.search("Philadelphia Union"))


class Stremio(unittest.TestCase):
    def test_links(self):
        movie = {"imdb": "tt0111161", "type": "movie"}
        show = {"imdb": "tt0903747", "type": "tv"}
        self.assertEqual(ca.stremio_link(movie), "stremio:///detail/movie/tt0111161/tt0111161")
        self.assertEqual(ca.stremio_link(show, 1, 2), "stremio:///detail/series/tt0903747/tt0903747:1:2")
        self.assertEqual(ca.stremio_link(show), "stremio:///detail/series/tt0903747")
        self.assertIsNone(ca.stremio_link({"imdb": "x; rm -rf /", "type": "movie"}))

    def test_cards_and_pick(self):
        _, boxes = ca.parse_screen(STREMIO_XML)
        cards = ca.stream_cards(boxes)
        self.assertEqual(len(cards), 3)   # the trailer button is not a stream
        # A cached stream beats the first one, which would have to download.
        self.assertIn("REPACK", ca.joined(ca.pick_stream(cards)))
        self.assertIn("4k", ca.joined(ca.pick_stream(cards, ["4k", "1080p"])))
        self.assertIn("REPACK", ca.joined(ca.pick_stream(cards, ["720p"])))


class Playing(unittest.TestCase):
    DUMP = """    PlayerMediaSession com.stremio.one/PlayerMediaSession (userId=0)
      package=com.stremio.one
      active=true
      state=PlaybackState {state=PLAYING(3), position=24331, buffered position=0, speed=1.0, updated=90132296, actions=770}
    other com.spotify.tv.android/x (userId=0)
      package=com.spotify.tv.android
      state=PlaybackState {state=PAUSED(2), position=1, buffered position=0, speed=0.0, updated=5, actions=0}
"""

    def test_external_player_and_second_session(self):
        dump = ("      package=net.gtvbox.videoplayer\n      state=PlaybackState {state=PAUSED(2), position=1, updated=100, x}\n"
                "      package=net.gtvbox.videoplayer\n      state=PlaybackState {state=PLAYING(3), position=5, updated=900, x}\n")
        self.assertEqual(ca.session_playing_since(dump, ca.EXTERNAL_PLAYERS), 900)
        self.assertIsNone(ca.session_playing_since(dump, "com.stremio.one"))

    def test_reads_when_it_turned_playing(self):
        self.assertEqual(ca.session_playing_since(self.DUMP, "com.stremio.one"), 90132296)
        self.assertIsNone(ca.session_playing_since(self.DUMP, "com.spotify.tv.android"))   # paused
        self.assertIsNone(ca.session_playing_since(self.DUMP, "com.android.s4u"))


class Kids(unittest.TestCase):
    def test_kid_profiles_are_left_alone(self):
        kids = type("K", (), {"is_kid": staticmethod(lambda who: who == "mia")})
        ca.S = type("S", (), {"tv": type("T", (), {"kind": "android"}), "kids": kids,
                              "_adb_lost": staticmethod(lambda: False)})
        self.assertTrue(ca.ready("dad"))
        self.assertFalse(ca.ready("mia"))
        self.assertIsNone(asyncio.run(ca.before_find("Eagles game", who="mia")))


class Once(unittest.TestCase):
    def test_overlapping_requests_start_once(self):
        ca._lock, ca._recent = None, {}
        starts = []

        async def run():
            starts.append(1)
            await asyncio.sleep(0.05)
            return {"started": True}

        async def both():
            key = ("stremio", "tt0371746", None, None)
            return await asyncio.gather(ca.once(key, run), ca.once(key, run))
        a, b = asyncio.run(both())
        self.assertEqual(len(starts), 1)
        self.assertEqual(a, b)

    def test_another_title_still_starts(self):
        ca._lock, ca._recent = None, {}
        starts = []

        async def run():
            starts.append(1)
            return {"started": True}

        async def two():
            await ca.once(("stremio", "tt1", None, None), run)
            await ca.once(("stremio", "tt2", None, None), run)
        asyncio.run(two())
        self.assertEqual(len(starts), 2)


class FakeTV:
    """A grid of focusable cards the D-pad moves through, drawn as uiautomator XML."""
    kind = "android"

    def __init__(self, rows):
        self.rows, self.r, self.c, self.keys = rows, 0, 0, []

    async def adb(self, *args, timeout=15):
        cmd = " ".join(args)
        if "uiautomator" in cmd:
            nodes = []
            for r, row in enumerate(self.rows):
                for c, label in enumerate(row):
                    x, y = 100 + c * 400, 100 + r * 300
                    f = "true" if (r, c) == (self.r, self.c) else "false"
                    nodes.append(f'<node text="" focusable="true" focused="{f}" bounds="[{x},{y}][{x + 360},{y + 260}]"/>')
                    for i, part in enumerate(label.split("|")):   # "a|b": two labels in one card
                        ty = y + 10 + i * 60
                        nodes.append(f'<node text="{part}" focusable="false" bounds="[{x + 10},{ty}][{x + 300},{ty + 50}]"/>')
            return "<hierarchy>" + "".join(nodes) + "</hierarchy>"
        key = cmd.rsplit("KEYCODE_", 1)[-1]
        self.keys.append(key)
        dr, dc = {"DPAD_UP": (-1, 0), "DPAD_DOWN": (1, 0), "DPAD_LEFT": (0, -1), "DPAD_RIGHT": (0, 1)}.get(key, (0, 0))
        r, c = self.r + dr, self.c + dc
        if 0 <= r < len(self.rows) and 0 <= c < len(self.rows[r]):
            self.r, self.c = r, c
        return ""


class Walker(unittest.TestCase):
    def run_walk(self, rows, match, **kw):
        tv = FakeTV(rows)
        ca.S = type("S", (), {"tv": tv})
        orig_press = ca.press

        async def fast_press(*keys, gap=0):
            await orig_press(*keys, gap=0)
        ca.press = fast_press
        try:
            got = asyncio.run(ca.focus_on(match, **kw))
        finally:
            ca.press = orig_press
        return got, tv

    def test_finds_card_across_rows(self):
        rows = [["Slate", "Guide"], ["NCAAF game", "Houston Texans @ Philadelphia Eagles", "TNA"], ["AEW"]]
        got, tv = self.run_walk(rows, lambda t: "Eagles" in t)
        self.assertIsNotNone(got)
        self.assertEqual((tv.r, tv.c), (1, 1))
        self.assertIn("Eagles", ca.joined(got))

    def test_two_teams_on_separate_labels(self):
        eagles, texans = ca.team_match("eagles"), ca.team_match("texans")
        rows = [["Slate"], ["NFL|Dallas Cowboys|New York Giants", "NFL|Houston Texans|Philadelphia Eagles"]]
        got, tv = self.run_walk(rows, lambda t: eagles.search(t) and texans.search(t))
        self.assertEqual((tv.r, tv.c), (1, 1))

    def test_gives_up_when_missing(self):
        got, _ = self.run_walk([["a", "b"]], lambda t: t == "zzz", scroll=None)
        self.assertIsNone(got)


if __name__ == "__main__":
    unittest.main()
