"""The part that runs in the background: watches the states and draws them."""
import json
import os
import time

from . import lights, paths, states, story

LEAVE_AFTER = 10 * 60      # seconds without an active session


def log(text):
    try:
        if os.path.exists(paths.LOG) and os.path.getsize(paths.LOG) > 200_000:
            os.remove(paths.LOG)
        with open(paths.LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def run(leave_after=LEAVE_AFTER):
    os.makedirs(paths.STATES, exist_ok=True)
    lock = paths.claim()
    if lock is None:
        return "already running"
    settings = states.load_settings()
    found, looked_for = [], 0.0
    everyone, now_active, checked, active_at, begun = [], [], 0.0, time.perf_counter(), time.perf_counter()
    replay, scene = None, None
    log("started")
    try:
        while not os.path.exists(paths.STOP):
            now = time.perf_counter()
            if now - checked >= 0.2:
                checked = now
                everyone = states.sessions()
                replay = load_replay(replay)
                new = [{k: s[k] for k in ("number", "agent", "state", "late")} for s in states.active(everyone)]
                if new:
                    active_at = now
                elif not replay and now - active_at > leave_after:
                    break
                if new != now_active:
                    log(", ".join("%(number)d %(agent)s %(state)s" % s for s in new) or "rest")
                    now_active = new
                    if not new:
                        found = [x for x in found if wants_all(x) or safely(x.rest)]
            before, scene = scene, replay and story.moment(replay, time.time())
            if (now_active or scene) and not found and now - looked_for > 5:
                looked_for = now
                found = lights.connect(settings["lights"], settings["colors"])
                log("lights: " + (", ".join(x.name for x in found) or "none found"))
            if found:
                if before and not scene and not now_active:
                    found = [x for x in found if wants_all(x) or safely(x.rest)]
                shown = scene or (now_active, now - begun)
                kept = [x for x in found if not (now_active or scene or wants_all(x)) or safely(x.show, *((everyone, now - begun) if wants_all(x) else shown))]
                if len(kept) < len(found):      # unplugged, or OpenRGB was closed
                    for light in found:
                        safely(light.close)
                    kept = []
                found = kept
            time.sleep(0.03 if now_active or scene else 0.2)
    finally:
        for light in found:
            safely(light.rest)
            safely(light.close)
        lock.close()
        log("stopped")
    return "stopped"


def load_replay(old):
    """The day that "nudgelight story" wants to see on the lights, if there is one."""
    try:
        changed = os.path.getmtime(story.REPLAY)
        if old and old["changed"] == changed:
            return old
        with open(story.REPLAY, encoding="utf-8") as f:
            return {**json.load(f), "changed": changed}
    except (OSError, ValueError):
        return None


def wants_all(x):
    return getattr(x, "all_sessions", False)


def safely(call, *args):
    try:
        call(*args)
        return True
    except Exception as error:
        log("%s: %s" % (type(error).__name__, error))
        return False


def demo(seconds=states.BREATH):
    settings = states.load_settings()
    found = lights.connect(settings["lights"], settings["colors"])
    print("Lights:", ", ".join(x.name for x in found) or "none found")
    try:
        def some(*pairs):
            titles = ("Fix the login page", "Write the tests", "New logo")
            return [{"number": i + 1, "agent": a, "state": s, "title": titles[i], "since": time.time()} for i, (a, s) in enumerate(pairs)]
        for text, sessions in (
                ("Claude works", some(("claude", "working"))),
                ("Claude waits for you", some(("claude", "waiting"))),
                ("Claude has finished", some(("claude", "done"))),
                ("three sessions: Claude, Codex and Antigravity work", some(("claude", "working"), ("codex", "working"), ("antigravity", "working"))),
                ("number 2 waits for you, number 3 has finished", some(("claude", "working"), ("codex", "waiting"), ("antigravity", "done")))):
            print(" ", text)
            start = time.perf_counter()
            while found and time.perf_counter() - start < seconds * (3 if len({x["agent"] for x in sessions if x["state"] == "working"}) > 2 else 1):
                for light in found:
                    light.show(sessions, time.perf_counter() - start)
                time.sleep(0.02)
    finally:
        for light in found:
            safely(light.rest)
            safely(light.close)
