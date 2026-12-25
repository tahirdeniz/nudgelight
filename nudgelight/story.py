"""nudgelight story: what your agents did for you, as a picture, and as light on your keyboard.

Reads only times from the transcripts that Claude Code keeps on this computer: when you
wrote, when Claude worked, and when it asked you something. No text and no names are kept.
The page is served on this computer only, to the browser that this command opens.
"""
import glob
import json
import math
import os
import re
import secrets
import statistics
import threading
import time
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import paths
from .states import BREATH

HUMAN, WORK, ASK, QUESTION = "human", "work", "ask", "question"      # question: the last words end with "?"
BREAK = 15 * 60          # a longer silence is not work
LONGEST_WAIT = 60 * 60   # one wait counts for an hour at most, because nights are not waiting
STEP = 5                 # minutes
PLAY = 40                # seconds for one day
REPLAY = os.path.join(paths.HOME, "replay.json")
STAMP = re.compile(rb'"timestamp":"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z"')


def read(file):
    """[(time, what)] of one transcript. Looks at the edges of each line, because lines can be huge."""
    events = []
    with open(file, "rb", buffering=1 << 20) as f:
        for line in f:
            head, tail = line[:300], line[-3000:]
            by_claude = b'"type":"assistant"' in head or b'"type":"assistant"' in tail
            if not by_claude and b'"type":"user"' not in head and b'"type":"user"' not in tail:
                continue
            stamp = STAMP.findall(tail) or STAMP.findall(head)
            if not stamp or b'"isSidechain":true' in head or b'"isSidechain":true' in tail:
                continue
            at = datetime.fromisoformat(stamp[-1].decode()[:23].ljust(23, "0") + "+00:00").timestamp() if b"." in stamp[-1] else \
                datetime.fromisoformat(stamp[-1].decode() + "+00:00").timestamp()
            what = WORK
            if not by_claude:
                what = HUMAN if b'"origin":{"kind":"human"' in tail else WORK
            elif len(line) < 400_000:
                try:
                    content = json.loads(line)["message"]["content"]
                except (ValueError, KeyError, TypeError):
                    content = []
                for part in content if isinstance(content, list) else []:
                    if part.get("type") == "tool_use" and part.get("name") == "AskUserQuestion":
                        what = ASK
                    elif part.get("type") == "text" and part.get("text", "").rstrip(" \n*_`)\"'").endswith("?"):
                        what = QUESTION
            events.append((at, what))
    return events


def without_copies(sessions):
    """A forked session repeats the old events. Each one counts once."""
    seen, out = set(), []
    for events in sorted((sorted(s) for s in sessions if s), key=lambda s: s[0][0]):
        fresh = [e for e in events if e not in seen]
        seen.update(fresh)
        if any(what == HUMAN for _, what in fresh):
            out.append(fresh)
    return out


def intervals(events):
    """(work, waits) of one session, as lists of (start, end)."""
    work, waits, start, last, asked, ended_with_question = [], [], None, None, None, False
    for at, what in events:
        if what == HUMAN:
            if start is not None and asked is None:
                work.append((start, last))
            if asked is not None:
                waits.append((asked, at))
            elif ended_with_question:
                waits.append((last, at))
            start, asked, ended_with_question = at, None, False
        elif start is not None:
            if asked is not None:
                waits.append((asked, at))
                start, asked = at, None
            elif at - last > BREAK:
                work.append((start, last))
                start = at
            if what == ASK:
                work.append((start, at))
                asked = at
            ended_with_question = what == QUESTION
        last = at
    if start is not None and asked is None:
        work.append((start, last))
    return [x for x in work if x[1] > x[0]], [x for x in waits if x[1] > x[0]]


def picture(sessions, days):
    """Everything the page needs. Days are rows of five-minute steps."""
    work, waits = [], []
    for events in sessions:
        a, b = intervals(events)
        work += a
        waits += b
    if not work:
        return None
    last = datetime.fromtimestamp(max(b for _, b in work)).date()
    first = max(datetime.fromtimestamp(min(a for a, _ in work)).date(), last - timedelta(days=days - 1))
    count = (last - first).days + 1
    begin = [datetime.combine(first + timedelta(days=i), datetime.min.time()).timestamp() for i in range(count + 1)]
    work, waits = [x for x in work if x[1] > begin[0]], [x for x in waits if x[1] > begin[0]]
    short = [(a, min(b, a + LONGEST_WAIT)) for a, b in waits]
    size = 24 * 60 // STEP

    def rows(spans):
        out = [[0.0] * size for _ in range(count)]
        for a, b in spans:
            for day in range(count):
                x, y = max(a, begin[day]), min(b, begin[day + 1])
                if y <= x:
                    continue
                x, y = (x - begin[day]) / 60 / STEP, (y - begin[day]) / 60 / STEP
                for i in range(int(x), min(size, math.ceil(y))):
                    out[day][i] += min(y, i + 1) - max(x, i)
        return [[round(v, 2) for v in row] for row in out]

    changes, now, peak = sorted([(a, 1) for a, _ in work] + [(b, -1) for _, b in work]), 0, 0
    for _, change in changes:
        now += change
        peak = max(peak, now)
    hours = lambda spans: sum(b - a for a, b in spans) / 3600      # noqa: E731
    return {
        "first": first.isoformat(), "step": STEP, "work": rows(work), "wait": rows(short),
        "asked": [sum(begin[i] <= a < begin[i + 1] for a, _ in waits) for i in range(count)],
        "worked_hours": round(hours(work), 1), "waited_hours": round(hours(short), 1), "questions": len(waits),
        "median_minutes": round(statistics.median(b - a for a, b in waits) / 60, 1) if waits else 0, "peak": peak,
        "messages": sum(what == HUMAN and at >= begin[0] for s in sessions for at, what in s),
    }


def collect(days=90):
    folder = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"), "projects")
    since = time.time() - days * 86400
    files = [f for f in glob.glob(os.path.join(folder, "*", "*.jsonl")) if os.path.getmtime(f) > since]
    files.sort(key=os.path.getsize, reverse=True)
    if not files:
        return None
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(min(10, os.cpu_count() or 2)) as pool:
        return picture(without_copies(pool.map(read, files)), days)


# ---------------------------------------------------------------- on the keyboard
def start_replay(data, day):
    os.makedirs(paths.HOME, exist_ok=True)
    part = REPLAY + ".part"
    with open(part, "w", encoding="utf-8") as f:
        json.dump({"begin": time.time(), "work": data["work"][day], "wait": data["wait"][day]}, f)
    os.replace(part, REPLAY)


def stop_replay():
    if os.path.exists(REPLAY):
        os.remove(REPLAY)


def moment(replay, now):
    """(sessions, t) for the lights at this moment of a replay, or None when it is over."""
    at = (now - replay["begin"]) / PLAY
    if not 0 <= at < 1:
        return None
    i = int(at * len(replay["work"]))
    if replay["wait"][i] > 0.15:
        return [{"number": 1, "agent": "claude", "state": "waiting"}], BREATH / 2
    if replay["work"][i] > 0.05:      # the more sessions, the brighter
        strength = min(1, replay["work"][i] / 3)
        return [{"number": 1, "agent": "claude", "state": "working"}], math.acos(1 - 2 * strength) / (2 * math.pi) * BREATH
    return [], 0


# ---------------------------------------------------------------- in the browser
def page(data, language):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "story.html"), encoding="utf-8") as f:
        html = f.read()
    return html.replace("/*DATA*/null", json.dumps(data).replace("<", "\\u003c")).replace("{{lang}}", language)


def serve(data, language, opened=webbrowser.open, patience=20):
    """Serves the page until its tab is closed. The secret in the address keeps other websites out."""
    secret, html = secrets.token_urlsafe(16), page(data, language).encode()
    seen = [time.time() + 60]

    class Handler(BaseHTTPRequestHandler):
        def answer(self, code, body=b"", kind="text/plain"):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.answer(200, html, "text/html") if self.path == "/%s/" % secret else self.answer(404)

        def do_POST(self):
            what = self.path.split("/")
            if len(what) < 3 or what[1] != secret:
                return self.answer(404)
            seen[0] = time.time()
            if what[2] == "play" and len(what) == 4 and what[3].isdigit() and int(what[3]) < len(data["work"]):
                start_replay(data, int(what[3]))
            elif what[2] == "stop":
                stop_replay()
            self.answer(204)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = "http://127.0.0.1:%d/%s/" % (server.server_address[1], secret)
    opened(address)
    try:
        while time.time() - seen[0] < patience:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    server.shutdown()
    server.server_close()
    stop_replay()
