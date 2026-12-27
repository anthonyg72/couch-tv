"""This fork: a media session that says PLAYING while the TV plays no sound at all is not playing.

Vimu (Stremio's player here) leaves its session PLAYING after you go back to the home, so the home kept a
Now playing card for the film, with its waveform and scrolling title animating forever, which kept the
TV's graphics busy on every frame. server.music_now() trusts the session; this wraps it (fork_look.routes
installs it) and drops a "playing" card once Android's audio service has shown no player started on two
reads in a row (`dumpsys audio`, players in state:started). A song between two tracks, or an app still
buffering, has one quiet read at most, so the card stays.

Spotify's Web API card (source "spotify", music playing on a phone) is left alone: its sound is not on
the TV.
"""
import time

S = None   # bridge/server.py, set by fork_look.routes

QUIET_READS = 2      # reads in a row with no sound before a "playing" card goes
CHECK_EVERY_S = 3    # at most one dumpsys audio per TV this often (music_now() caches 3 s too)

_quiet = {}          # tv id -> {"n": quiet reads in a row, "at": last read, "sound": last answer}


def started_players(out):
    """How many audio players `dumpsys audio | grep -c state:started` counted; None when it said nothing."""
    lines = [l.strip() for l in (out or "").splitlines() if l.strip()]
    try:
        return int(lines[-1]) if lines else None
    except ValueError:
        return None


def decide(item, sound, state):
    """The card to show, given whether the TV is playing any sound (None: could not tell). state is this
    TV's {"n", ...} and is updated."""
    if not item or item.get("state") != "playing" or item.get("source") == "spotify" or sound is None or sound:
        state["n"] = 0
        return item
    state["n"] += 1
    return None if state["n"] >= QUIET_READS else item


def wrap(music_now):
    if getattr(music_now, "fork", False):
        return music_now

    async def wrapped():
        item = await music_now()
        st = _quiet.setdefault(S._current.get(), {"n": 0, "at": 0.0, "sound": None})
        if not item or item.get("state") != "playing" or item.get("source") == "spotify":
            st["n"] = 0
            return item
        if time.time() - st["at"] >= CHECK_EVERY_S:
            st["at"] = time.time()
            try:
                n = started_players(await S.tv.adb("shell", "dumpsys audio | grep -c 'state:started'", timeout=8))
                st["sound"] = None if n is None else n > 0
            except Exception:
                st["sound"] = None   # ADB busy: leave the card as the session says
            return decide(item, st["sound"], st)
        return item if st["n"] < QUIET_READS else None   # between reads: the last decision

    wrapped.fork = True
    wrapped.__wrapped__ = music_now
    return wrapped
