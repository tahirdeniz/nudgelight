"""Which sessions are active, and what they look like."""
import json
import math
import os
import time

from . import paths

ORDER = ("waiting", "done", "working")      # most urgent first
# Not the purest colors: a little of the other two makes a keyboard bright enough to read.
AGENTS = {"claude": "#3c78ff", "codex": "#ff3cb4", "antigravity": "#28ffd2", "gemini": "#a03cff"}      # while working
COLORS = {**AGENTS, "waiting": "#ff5a0a", "done": "#1eff46", "rest": "#ffffff"}
BREATH, FADE = 3.5, 0.6                      # seconds
LATE, HURRY = 3 * 60, 2.2                    # after waiting this long, the breath gets shorter
LOWEST = 0.4                                 # how far a breath goes down; the keys stay readable
DONE_SECONDS = 10
STALE_SECONDS = 45 * 60                      # a session that ended without saying so
ENDED_SECONDS = 10 * 60                      # one that finished and closed


def load_settings():
    settings = {"lights": "auto", "colors": dict(COLORS)}
    try:
        with open(paths.SETTINGS, encoding="utf-8") as f:
            own = json.load(f)
        settings["lights"] = own.get("lights", "auto")
        settings["colors"].update({k: v for k, v in own.get("colors", {}).items() if k in COLORS and rgb(v)})
    except (OSError, ValueError, AttributeError):
        pass
    return settings


def rgb(value):
    value = str(value).lstrip("#")
    try:
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4)) if len(value) == 6 else None
    except ValueError:
        return None


_titles = {}


def title_of(transcript, now):
    """The title that Claude Code gave the session. It repeats it near the end of the transcript."""
    if not transcript:
        return ""
    looked, title = _titles.get(transcript, (0, ""))
    if now - looked > 5:
        try:
            with open(transcript, "rb") as f:
                f.seek(max(0, os.path.getsize(transcript) - 400_000))
                lines = f.read().splitlines()
            for line in reversed(lines):
                if b"itle" in line[:300]:
                    entry = json.loads(line)
                    if entry.get("type") in ("custom-title", "ai-title"):
                        title = str(entry.get("customTitle") or entry.get("aiTitle") or title)
                        break
        except (OSError, ValueError, AttributeError):
            pass
        _titles[transcript] = now, title
    return title


def plan_of(file):
    """The steps of the plan that the session follows, as [[state, text]]."""
    try:
        with open(file, encoding="utf-8") as f:
            return [[str(a), str(b)] for a, b in json.load(f)["steps"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def alive(process):
    """Is this process still running? Some agents leave without saying so."""
    if os.name != "nt":
        try:
            os.kill(process, 0)
        except ProcessLookupError:
            return False
        except OSError:
            pass
        return True
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x100000, False, process)      # SYNCHRONIZE
    if not handle:
        return ctypes.get_last_error() == 5      # it runs, but belongs to someone else
    running = kernel.WaitForSingleObject(handle, 0) != 0
    kernel.CloseHandle(handle)
    return running


def sessions(now=None):
    """All open sessions, ordered by number. Those that have been silent for too long are removed."""
    now, found = now or time.time(), []
    try:
        names = os.listdir(paths.STATES)
    except OSError:
        names = []
    for name in names:
        if not name.endswith(".json"):
            continue
        file = os.path.join(paths.STATES, name)
        try:
            with open(file, encoding="utf-8") as f:
                entry = json.load(f)
            age = now - entry["time"]
            if age > (ENDED_SECONDS if entry.get("ended") else STALE_SECONDS):
                os.remove(file)
                if os.path.exists(file[:-5] + ".plan"):
                    os.remove(file[:-5] + ".plan")
                continue
            state = raw = entry["state"]
            if state in ("working", "waiting") and entry.get("process") and age > 2 and not alive(int(entry["process"])):
                os.remove(file)
                continue
            if state not in ORDER or (state == "done" and now - entry.get("since", entry["time"]) >= DONE_SECONDS):
                state = "idle"
            since = float(entry.get("since") or entry["time"])
            found.append({"number": int(entry.get("number") or 0), "agent": str(entry.get("agent") or "claude"), "state": state,
                          "finished": raw == "done", "since": since, "late": raw == "waiting" and now - since > LATE,
                          "line": str(entry.get("line") or ""), "step": entry.get("step") or None, "plan": plan_of(file[:-5] + ".plan"),
                          "app": str(entry.get("app") or ""), "window": entry.get("window") or [],
                          "title": title_of(entry.get("transcript"), now), "folder": str(entry.get("folder") or "")})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(found, key=lambda s: (s["number"] or 99, s["agent"]))


def active(found):
    return [s for s in found if s["state"] in ORDER]


def urgent(found):
    """The active sessions, most urgent first."""
    return sorted(active(found), key=lambda s: ORDER.index(s["state"]))


# ---------------------------------------------------------------- drawing
def mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def color(session, colors):
    """Working has the color of the agent. Waiting and done look the same for all."""
    key = session["agent"] if session["state"] == "working" else session["state"]
    return rgb(colors.get(key) or colors["claude"])


def breathe(c, t, length=BREATH):
    """The color, a little darker and brighter in turn. It never goes out, because people have to read their keys."""
    level = LOWEST + (1 - LOWEST) * (0.5 - 0.5 * math.cos(2 * math.pi * t / length))
    return tuple(int(round(x * level)) for x in c)


def light(found, t, colors=COLORS):
    """The one color that stands for all sessions at time t.

    If different agents work at the same time, each one gets a breath in its color.
    Without an active session the light is steady.
    """
    now = urgent(found)
    if not now:
        return rgb(colors["rest"])
    if now[0]["state"] != "working":
        return breathe(color(now[0], colors), t, HURRY if any(s.get("late") for s in now) else BREATH)
    agents = list({s["agent"]: color(s, colors) for s in now}.values())
    turn, rest = divmod(t, BREATH)
    here, following = agents[int(turn) % len(agents)], agents[(int(turn) + 1) % len(agents)]
    return breathe(mix(here, following, max(0.0, (rest - BREATH + FADE) / FADE)), t)
