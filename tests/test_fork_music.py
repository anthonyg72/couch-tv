"""This fork's Now playing check (bridge/fork_music.py): a session that says PLAYING while the TV plays no
sound at all (Vimu after you go home) loses its card after two quiet reads; Spotify on a phone keeps it."""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bridge"))
import fork_music  # noqa: E402

FILM = {"title": "Movie.2160p.mkv", "state": "playing", "app": {"package": "net.gtvbox.videoplayer"}}


class FakeVar:
    def get(self):
        return "living-room"


class FakeTV:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    async def adb(self, *args, timeout=None):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


class FakeS:
    def __init__(self, tv):
        self.tv, self._current = tv, FakeVar()


class Music(unittest.TestCase):
    def setUp(self):
        fork_music._quiet.clear()

    def test_counting_started_players(self):
        self.assertEqual(fork_music.started_players("0\n"), 0)
        self.assertEqual(fork_music.started_players("2"), 2)
        self.assertIsNone(fork_music.started_players(""))
        self.assertIsNone(fork_music.started_players("error: closed"))

    def test_two_quiet_reads_drop_a_playing_card(self):
        st = {"n": 0}
        self.assertIs(fork_music.decide(FILM, False, st), FILM)   # one quiet read: between two songs
        self.assertIsNone(fork_music.decide(FILM, False, st))
        self.assertIs(fork_music.decide(FILM, True, st), FILM)    # sound again: back
        self.assertEqual(st["n"], 0)

    def test_left_alone(self):
        st = {"n": 5}
        paused = dict(FILM, state="paused")
        phone = dict(FILM, source="spotify")
        self.assertIs(fork_music.decide(paused, False, st), paused)
        self.assertIs(fork_music.decide(phone, False, {"n": 5}), phone)
        self.assertIs(fork_music.decide(FILM, None, {"n": 5}), FILM)   # could not tell
        self.assertIsNone(fork_music.decide(None, False, st))

    def test_wrapped_music_now(self):
        tv = FakeTV(["0", "0", "1"])
        fork_music.S = FakeS(tv)
        fork_music.CHECK_EVERY_S = 0

        async def music_now():
            return FILM
        mn = fork_music.wrap(music_now)
        self.assertIs(fork_music.wrap(mn), mn)   # wrapped once
        got = [asyncio.run(mn()) for _ in range(3)]
        self.assertEqual(got, [FILM, None, FILM])
        self.assertEqual(tv.calls, 3)

    def test_adb_trouble_keeps_the_card(self):
        fork_music.S = FakeS(FakeTV([RuntimeError("busy"), RuntimeError("busy")]))
        fork_music.CHECK_EVERY_S = 0

        async def music_now():
            return FILM
        mn = fork_music.wrap(music_now)
        self.assertEqual([asyncio.run(mn()) for _ in range(2)], [FILM, FILM])


if __name__ == "__main__":
    unittest.main()
