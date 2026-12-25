import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta

HOME = tempfile.mkdtemp(prefix="nudgelight-test-")
os.environ["NUDGELIGHT_HOME"] = HOME
with socket.socket() as free:      # a port of its own, so that several runs do not disturb each other
    free.bind(("127.0.0.1", 0))
    os.environ["NUDGELIGHT_PORT"] = str(free.getsockname()[1])
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from nudgelight import hook, install, light, lights, paths, states, story  # noqa: E402
from nudgelight.lights import openrgb, taskbar  # noqa: E402


def tearDownModule():
    shutil.rmtree(HOME, ignore_errors=True)


class Hook(unittest.TestCase):
    def state(self, **data):
        return hook.read(data)[1]

    def test_claude_and_codex(self):
        for event, want in (("UserPromptSubmit", "working"), ("PostToolUse", "working"), ("PreToolUse", "working"),
                            ("PermissionRequest", "waiting"), ("Interrupt", "idle"), ("SessionEnd", None)):
            self.assertEqual(self.state(session_id="a", hook_event_name=event), want, event)
        self.assertEqual(self.state(session_id="a", hook_event_name="Stop", last_assistant_message="All done."), "done")
        self.assertEqual(self.state(session_id="a", hook_event_name="Stop", last_assistant_message="Shall I publish it?**\n"), "waiting")
        self.assertEqual(self.state(session_id="a", hook_event_name="Stop", last_assistant_message=None), "done")

    def test_gemini(self):
        for event, want in (("BeforeAgent", "working"), ("AfterTool", "working"), ("Notification", "waiting"), ("SessionEnd", None)):
            self.assertEqual(self.state(session_id="a", hook_event_name=event), want, event)
        self.assertEqual(self.state(session_id="a", hook_event_name="AfterAgent", prompt_response="Which one?"), "waiting")
        self.assertEqual(self.state(session_id="a", hook_event_name="AfterAgent", prompt_response="Done"), "done")

    def test_antigravity(self):
        self.assertEqual(hook.read({"conversationId": "c-1", "hookEventName": "PreInvocation"}), ("c-1", "working"))
        self.assertEqual(self.state(conversationId="c", hookEventName="Stop", terminationReason="NO_TOOL_CALL"), "done")
        self.assertEqual(self.state(conversationId="c", hookEventName="Stop", terminationReason="USER_CANCELED"), "idle")

    def test_antigravity_question_comes_from_its_transcript(self):
        file = os.path.join(HOME, "agy.jsonl")
        with open(file, "w", encoding="utf-8") as f:
            for entry in ({"type": "USER_INPUT", "content": "Really?"}, {"type": "PLANNER_RESPONSE", "tool_calls": [{}]}, {"type": "GENERIC", "content": "x"}, {"type": "PLANNER_RESPONSE", "content": "I read it. Shall I go on?"}):
                f.write(json.dumps(entry) + "\n")
        data = {"conversationId": "c", "hookEventName": "Stop", "terminationReason": "NO_TOOL_CALL", "transcriptPath": file}
        self.assertEqual((hook.read(data)[1], hook.ask(data)), ("waiting", "Shall I go on?"))
        self.assertEqual(self.state(conversationId="c", hookEventName="Stop", transcriptPath=file + "x"), "done")
        self.assertEqual(hook.step({"toolCall": {"name": "read_file", "args": {"Path": r"C:\a\b.md"}}}), {"do": "read", "what": "b.md"})

    def test_session_cannot_leave_the_folder(self):
        self.assertEqual(hook.read({"session_id": "../../evil", "hook_event_name": "Stop"})[0], "evil")

    def test_as_the_agents_call_it(self):
        lock = paths.claim()      # pretend that the light runs, so that none is started
        try:
            secret = "my secret prompt"
            data = json.dumps({"session_id": "real", "hook_event_name": "UserPromptSubmit", "prompt": secret})
            for text, code in ((data, 0), ("not json", 0), ("", 0)):
                r = subprocess.run([sys.executable, "-I", "-S", hook.__file__, "codex"], input=text.encode(), capture_output=True, timeout=20,
                                   env={**os.environ, "CLAUDE_CODE_HOST_SESSION_ID": "local_1", "CLAUDE_CODE_ENTRYPOINT": "cli"})
                self.assertEqual((r.returncode, r.stdout.strip()), (code, b"{}"))
        finally:
            lock.close()
        with open(os.path.join(paths.STATES, "real.json"), encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(secret, text)
        self.assertEqual(sorted(set(json.loads(text)) - {"process"}), ["agent", "ended", "folder", "line", "number", "since", "state", "step", "time", "window"])
        self.assertEqual(json.loads(text)["agent"], "codex")


TOP = states.BREATH / 2      # the brightest moment of a breath


def some(*pairs):
    return [{"number": n, "agent": a, "state": st} for n, a, st in pairs]


def clean():
    os.makedirs(paths.STATES, exist_ok=True)
    for name in os.listdir(paths.STATES):
        os.remove(os.path.join(paths.STATES, name))


class Card(unittest.TestCase):
    """What the hook finds to say."""
    setUp = staticmethod(clean)

    def test_steps(self):
        def step(name, **given):
            return hook.step({"tool_name": name, "tool_input": given})
        self.assertEqual(step("Bash", command="npm test", description="Runs the  tests\n"), {"text": "Runs the tests"})
        self.assertEqual(step("Edit", file_path=r"C:\shop\login.py"), {"do": "edit", "what": "login.py"})
        self.assertEqual(step("WebSearch", query="best keys"), {"do": "search", "what": "best keys"})
        self.assertIsNone(step("SomethingElse", a=1))
        self.assertEqual(hook.step({"toolCall": {"name": "run_command", "args": {"CommandLine": "npm test --all"}}}), {"do": "run", "what": "npm test"})

    def test_secrets_stay_out(self):
        for command in ("curl -H 'Authorization: Bearer abc123' https://x.y", "TOKEN=abc123 ./deploy", "mysql -pabc123 shop", "/usr/bin/psql postgres://u:abc123@host/db", "login abc123", "$env:KEY='abc123'; run", "abc123;x"):
            self.assertNotIn("abc123", str(hook.step({"tool_name": "shell", "tool_input": {"command": command}})), command)
            self.assertNotIn("abc123", hook.ask({"hook_event_name": "PermissionRequest", "tool_name": "shell", "tool_input": {"command": command}}), command)
        self.assertEqual(hook.outline("KEY=1 /usr/bin/git push --force"), "git push")
        self.assertEqual([hook.outline(c) for c in ("powershell.exe -NoProfile -Command \"Get-Content a.md\"", "bash -lc 'npm test'", "cmd /c dir")], ["Get-Content", "npm test", "dir"])
        self.assertEqual(hook.step({"tool_name": "WebFetch", "tool_input": {"url": "https://me:abc123@localhost/a?token=abc123"}}), {"do": "open", "what": "localhost"})

    def test_question_and_result(self):
        self.assertEqual(hook.question("It is ready.\n\nAll tests pass. **Shall I publish it?**"), "Shall I publish it?")
        self.assertEqual(hook.question("Is it done? Yes."), "")
        self.assertEqual(hook.result("## Done\n\nThe page works. It is fast."), "Done")
        self.assertEqual(hook.result("**The page works** on [my phone](http://x). It is fast."), "The page works on my phone.")
        self.assertEqual(hook.ask({"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": [{"question": "Which color?"}]}}), "Which color?")
        self.assertEqual(hook.ask({"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": {"command": "rm x", "description": "Delete x"}}), "Delete x")

    def test_plan(self):
        p = hook.plan(None, {"items": [{"content": "One", "status": "in_progress"}, {"content": "Two", "status": "pending"}, {"content": "Three", "status": "pending"}]})
        p = hook.plan(p, {"advance": True})
        self.assertEqual(p, [["completed", "One"], ["in_progress", "Two"], ["pending", "Three"]])
        self.assertEqual([x[0] for x in hook.plan(p, {"done": [2], "start": 3})], ["completed", "completed", "in_progress"])
        self.assertEqual(hook.plan(None, {"todos": [{"content": "A", "status": "completed"}]}), [["completed", "A"]])
        self.assertEqual(hook.plan(None, {"plan": [{"step": "B", "status": "pending"}]}), [["pending", "B"]])
        self.assertIsNone(hook.plan(None, {"advance": True}))
        self.assertIsNone(hook.plan(p, {"command": "ls"}))

    def call(self, event, entry="cli", **data):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_HOST_SESSION_ID"}
        env["CLAUDE_CODE_ENTRYPOINT"] = entry
        data = {"session_id": "s", "hook_event_name": event, "cwd": "/work/shop", **data}
        subprocess.run([sys.executable, "-I", "-S", hook.__file__, "claude"], input=json.dumps(data).encode(), capture_output=True, timeout=20, env=env, check=True)
        return states.sessions()[0] if states.sessions() else None

    def test_a_whole_turn(self):
        lock = paths.claim()
        try:
            self.assertIsNone(self.call("UserPromptSubmit", entry="sdk-cli"), "a program that runs Claude is no session of yours")
            self.call("UserPromptSubmit", prompt="private words")
            s = self.call("PreToolUse", tool_name="update_plan", tool_input={"items": [{"content": "Fix it", "status": "in_progress"}, {"content": "Test it", "status": "pending"}]})
            self.assertEqual((s["state"], s["plan"], s["folder"]), ("working", [["in_progress", "Fix it"], ["pending", "Test it"]], "shop"))
            s = self.call("PreToolUse", tool_name="Bash", tool_input={"command": "x", "description": "Runs the tests"})
            s = self.call("PostToolUse", tool_name="Bash", tool_input={"command": "x", "description": "Something late"})
            self.assertEqual(s["step"], {"text": "Runs the tests"})
            s = self.call("Stop", last_assistant_message="It works. Shall I go on?")
            self.assertEqual((s["state"], s["line"]), ("waiting", "Shall I go on?"))
            s = self.call("UserPromptSubmit", prompt="private words")
            self.assertEqual((s["state"], s["line"], s["plan"]), ("working", "", []), "a new message starts afresh")
            s = self.call("Stop", last_assistant_message="The page works. Have fun.")
            self.assertEqual((s["state"], s["line"]), ("done", "The page works."))
            for name in os.listdir(paths.STATES):
                with open(os.path.join(paths.STATES, name), encoding="utf-8") as f:
                    self.assertNotIn("private", f.read())
        finally:
            lock.close()

    def test_a_late_hook_does_not_hide_a_question(self):
        hook.note("a", "waiting", now=100.0, line="Which one?")
        hook.note("a", "working", now=99.0, line="")
        self.assertEqual([(s["state"], s["line"]) for s in states.sessions(101.0)], [("waiting", "Which one?")])
        hook.note("a", "working", now=105.0, line="")
        self.assertEqual(states.sessions(106.0)[0]["state"], "working")

    def test_a_long_wait_breathes_faster(self):
        hook.note("a", "waiting", now=100.0)
        self.assertEqual([states.sessions(100.0 + s)[0]["late"] for s in (10, states.LATE + 1)], [False, True])
        found = some((1, "claude", "waiting"))
        self.assertEqual(states.light([{**found[0], "late": True}], states.HURRY / 2), states.light(found, TOP))


class States(unittest.TestCase):
    setUp = staticmethod(clean)

    def test_numbers(self):
        def number(session, state="working"):
            hook.note(session, state)
            return hook.load(os.path.join(paths.STATES, session + ".json")).get("number")
        self.assertEqual([number(x) for x in "abc"], [1, 2, 3])
        self.assertEqual(number("b", "waiting"), 2, "an old session keeps its number")
        hook.note("b", None)
        self.assertEqual(number("d"), 2, "a free number is used again")
        self.assertEqual([number("x%d" % i) for i in range(7)], [4, 5, 6, 7, 8, 9, 0], "there are nine numbers")

    def test_old_states_go_away(self):
        now = time.time()
        hook.note("a", "done", now=now - states.DONE_SECONDS - 1)
        hook.note("b", "working", now=now - states.STALE_SECONDS - 1)
        found = states.sessions(now)
        self.assertEqual([s["state"] for s in found], ["idle"])
        self.assertEqual(states.active(found), [])
        self.assertFalse(os.path.exists(os.path.join(paths.STATES, "b.json")))

    def test_an_agent_that_was_closed_waits_no_longer(self):
        agent = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        hook.note("a", "waiting", "antigravity", time.time() - 5, process=agent.pid)
        hook.note("b", "waiting", "antigravity", time.time() - 5, process=os.getpid())
        self.assertEqual(len(states.sessions()), 2)
        agent.communicate(b"\n", timeout=10)
        self.assertEqual([s["number"] for s in states.sessions()], [2])
        hook.note("c", "done", "antigravity", time.time() - 5, process=agent.pid)
        self.assertEqual([s["state"] for s in states.sessions()], ["done", "waiting"], "a result stays")

    def test_broken_file_is_ignored(self):
        with open(os.path.join(paths.STATES, "x.json"), "w") as f:
            f.write("{")
        self.assertEqual(states.sessions(), [])
        hook.note("new", "working")
        self.assertEqual([s["number"] for s in states.sessions()], [1])

    def test_colors(self):
        used = [states.color(x, states.COLORS) for x in some((1, "claude", "working"), (2, "codex", "working"), (3, "antigravity", "working"), (4, "gemini", "working"))]
        self.assertEqual(len(set(used)), 4, "each agent has its own color")
        waiting = [states.color(x, states.COLORS) for x in some((1, "claude", "waiting"), (2, "codex", "waiting"))]
        self.assertEqual(waiting[0], waiting[1])

    def test_never_dark(self):
        """The keys have to be readable at every moment, also between two colors."""
        working = some((1, "claude", "working"), (2, "codex", "working"), (3, "antigravity", "working"), (4, "gemini", "working"), (5, "new-agent", "working"))
        for found in ([], working[:1], working, working + some((6, "claude", "done")), working + some((7, "codex", "waiting"), (0, "claude", "waiting"))):
            for i in range(600):
                c = states.light(found, i * 0.05)
                self.assertTrue(all(type(x) is int and 0 <= x <= 255 for x in c))
                self.assertGreaterEqual(max(c), 255 * states.LOWEST * 0.75)

    def test_breathes_but_white_is_steady(self):
        levels = [max(states.light(some((1, "claude", "working")), i * 0.05)) for i in range(200)]
        self.assertEqual((min(levels), max(levels)), (102, 255))
        self.assertLess(max(abs(a - b) for a, b in zip(levels, levels[1:])), 9, "softly, without a jump")
        self.assertEqual({states.light([], i * 0.05) for i in range(200)}, {(255, 255, 255)})
        self.assertEqual({states.light(some((1, "claude", "idle")), i * 0.05) for i in range(200)}, {(255, 255, 255)})

    def test_most_urgent_wins(self):
        look = lambda *found: states.light(some(*found), TOP)      # noqa: E731
        orange, green = (255, 90, 10), (30, 255, 70)
        self.assertEqual(look((1, "claude", "working"), (2, "codex", "done")), green)
        self.assertEqual(look((1, "claude", "working"), (2, "codex", "done"), (3, "claude", "waiting")), orange)

    def test_agents_take_turns(self):
        found = some((1, "claude", "working"), (2, "codex", "working"))
        self.assertEqual([states.light(found, TOP + i * states.BREATH) for i in range(3)], [(60, 120, 255), (255, 60, 180), (60, 120, 255)])

    def test_settings(self):
        with open(paths.SETTINGS, "w", encoding="utf-8") as f:
            json.dump({"lights": "screen", "colors": {"done": "#112233", "waiting": "nonsense", "other": "#ffffff"}}, f)
        try:
            s = states.load_settings()
            self.assertEqual((s["lights"], s["colors"]["done"], s["colors"]["waiting"]), ("screen", "#112233", states.COLORS["waiting"]))
            self.assertNotIn("other", s["colors"])
        finally:
            os.remove(paths.SETTINGS)


class Words(unittest.TestCase):
    setUp = staticmethod(clean)

    def cells(self, found, room=470, now=1000.0, lang="en"):
        return [(c["session"]["number"], c["title"], c["line"]) for c in taskbar.cells(found, now, room, taskbar.WORDS[lang])[0]]

    def one(self, number, state, since=1000.0, agent="claude", **more):
        return {"number": number, "agent": agent, "state": state, "since": since, **more}

    def test_lines(self):
        found = [self.one(1, "working", title="Login page"), self.one(2, "waiting", 800.0, "codex", folder="shop"), self.one(3, "idle", 700.0, finished=True)]
        self.assertEqual(self.cells(found), [(1, "Login page", "Working"), (2, "Codex, shop", "Waits for you, 3 min"), (3, "Claude", "Finished 5 min ago")])
        self.assertEqual([c[2] for c in self.cells(found, lang="tr")], ["Çalışıyor", "Seni bekliyor, 3 dk", "Bitti, 5 dk önce"])

    def test_the_card_says_what_happens(self):
        plan = [["completed", "Read"], ["in_progress", "Fix the login"], ["pending", "Test"]]
        self.assertEqual(self.cells([self.one(1, "working", step={"text": "Runs the tests"})])[0][2], "Runs the tests")
        self.assertEqual(self.cells([self.one(1, "working", step={"do": "edit", "what": "a.py"})], lang="tr")[0][2], "Düzenliyor: a.py")
        self.assertEqual(self.cells([self.one(1, "working", step={"text": "Runs the tests"}, plan=plan)])[0][2], "Fix the login")
        self.assertEqual(self.cells([self.one(1, "waiting", line="Which color?")])[0][2], "Which color?")
        self.assertEqual(self.cells([self.one(1, "done", line="The page works.")])[0][2], "The page works.")
        self.assertEqual((taskbar.progress({"plan": plan}), taskbar.progress({})), ((1, 3), None))

    def test_what_is_left_out(self):
        self.assertEqual(self.cells([self.one(1, "idle"), self.one(2, "idle", 1000.0 - taskbar.SHOWN_FOR, finished=True)]), [])
        many = [self.one(n, "working") for n in range(1, 6)] + [self.one(6, "waiting")]
        shown = self.cells(many)
        self.assertEqual([c[0] for c in shown], [1, 2, 6], "the one that waits is always shown")
        self.assertEqual(taskbar.cells(many, 1000.0, 470, taskbar.WORDS["en"])[1], 3)
        self.assertEqual(len(self.cells(many, room=50)), 1)

    def test_cards_share_the_room(self):
        self.assertEqual(taskbar.share([100, 120], 400), [100, 120], "no wider than needed")
        self.assertEqual(taskbar.share([200, 80, 200], 380), [150, 80, 150], "the short one gives its rest away")
        self.assertEqual(taskbar.share([], 380), [])

    def test_every_language_is_complete(self):
        for words in taskbar.WORDS.values():
            self.assertEqual(set(words), set(taskbar.WORDS["en"]))

    def test_title_comes_from_the_transcript(self):
        file = os.path.join(HOME, "transcript.jsonl")
        with open(file, "w", encoding="utf-8") as f:
            for entry in ({"type": "ai-title", "aiTitle": "Old"}, {"type": "custom-title", "customTitle": "Yeni başlık"}, {"type": "user", "message": "a title in a message"}):
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        hook.note("a", "working", folder="shop", transcript=file)
        hook.note("b", "working", "codex", folder="shop", transcript=os.path.join(HOME, "missing.jsonl"))
        self.assertEqual([(x["title"], x["folder"]) for x in states.sessions()], [("Yeni başlık", "shop"), ("", "shop")])

    def test_a_session_that_finishes_and_closes_stays_visible(self):
        hook.note("a", "working", "codex", 100.0)
        hook.note("a", "done", "codex", 110.0)
        hook.note("a", None, "codex", 111.0)
        self.assertEqual([(x["state"], x["since"]) for x in states.sessions(115.0)], [("done", 110.0)])
        self.assertEqual([(x["state"], x["finished"]) for x in states.sessions(121.0)], [("idle", True)])
        self.assertEqual(states.sessions(111.0 + states.ENDED_SECONDS + 1), [])
        hook.note("b", "done", now=100.0)
        hook.note("b", None, now=200.0)
        self.assertEqual(states.sessions(200.0), [], "closed later, by hand")

    def test_since_is_kept_while_the_state_stays(self):
        hook.note("a", "working", now=100.0)
        hook.note("a", "working", now=160.0)
        self.assertEqual(states.sessions(170.0)[0]["since"], 100.0)
        hook.note("a", "waiting", now=180.0)
        self.assertEqual(states.sessions(190.0)[0]["since"], 180.0)


H, W, A, Q = story.HUMAN, story.WORK, story.ASK, story.QUESTION


class Story(unittest.TestCase):
    def test_work_and_waits(self):
        events = [(0, H), (10, W), (60, Q), (300, H), (320, W), (400, W), (900, H), (950, W)]
        self.assertEqual(story.intervals(events), ([(0, 60), (300, 400), (900, 950)], [(60, 300)]), "only a question is a wait")
        events = [(0, H), (50, A), (200, W), (260, W)]
        self.assertEqual(story.intervals(events), ([(0, 50), (200, 260)], [(50, 200)]), "a question during the work")
        events = [(0, H), (50, W), (50 + story.BREAK + 1, W), (1000, W)]
        self.assertEqual(story.intervals(events)[0], [(0, 50), (951, 1000)], "a long silence is not work")

    def test_copies_count_once(self):
        first = [(0, H), (10, W), (20, W)]
        fork = first + [(30, H), (40, W)]
        self.assertEqual(story.without_copies([fork, first, first]), [fork])
        self.assertEqual(story.without_copies([first, fork]), [first, [(30, H), (40, W)]])

    def test_picture(self):
        noon = datetime(2026, 3, 10, 12).timestamp()
        night = datetime(2026, 3, 10, 23, 50).timestamp()
        p = story.picture([[(noon, H), (noon + 600, Q), (noon + 600 + 7200, H), (noon + 7900, W)], [(noon, H), (noon + 300, W)], [(night, H), (night + 800, W), (night + 1200, W)]], 90)
        self.assertEqual((p["first"], len(p["work"]), len(p["work"][0])), ("2026-03-10", 2, 288))
        self.assertEqual(p["work"][0][144:147], [2.0, 1.0, 0.0])
        self.assertEqual((sum(p["work"][0][286:]), sum(p["work"][1])), (2.0, 2.0), "midnight is split")
        self.assertEqual((p["questions"], p["waited_hours"], p["median_minutes"], p["peak"], p["messages"]), (1, 1.0, 120.0, 2, 4), "a wait counts for one hour at most")
        self.assertIsNone(story.picture([], 90))

    def test_reads_a_transcript_without_its_words(self):
        file, stamp = os.path.join(HOME, "t.jsonl"), "2026-03-10T09:00:0%d.500Z"
        entries = [{"type": "user", "message": {"content": "secret"}, "origin": {"kind": "human"}, "timestamp": stamp % 0},
                   {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "AskUserQuestion"}]}, "timestamp": stamp % 1},
                   {"type": "user", "message": {"content": [{"type": "tool_result"}]}, "timestamp": stamp % 2},
                   {"type": "assistant", "message": {"content": [{"type": "text", "text": "Shall I?"}]}, "timestamp": stamp % 3},
                   {"type": "assistant", "isSidechain": True, "message": {"content": []}, "timestamp": stamp % 4}, {"type": "mode"}]
        with open(file, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(e, separators=(",", ":")) for e in entries))
        events = story.read(file)
        self.assertEqual([what for _, what in events], [H, A, W, Q])
        self.assertEqual(events[3][0] - events[0][0], 3)

    def test_replay(self):
        r = {"begin": 100.0, "work": [0, 1, 3, 1], "wait": [0, 0, 0, 1]}
        self.assertEqual([[s["state"] for s in story.moment(r, 100 + story.PLAY * (i + 0.5) / 4)[0]] for i in range(4)], [[], ["working"], ["working"], ["waiting"]])
        one, three = (max(states.light(*story.moment(r, 100 + story.PLAY * (i + 0.5) / 4))) for i in (1, 2))
        self.assertLess(one, three, "more sessions, more light")
        self.assertIsNone(story.moment(r, 100 + story.PLAY + 1))

    def test_the_page_is_only_for_its_browser(self):
        data, found = {"work": [[0]], "wait": [[0]], "note": "</script>"}, []
        thread = threading.Thread(target=story.serve, args=(data, "en", found.append, 0.5), daemon=True)
        thread.start()
        while not found:
            time.sleep(0.01)

        def ask(url, method="GET"):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=5) as r:
                    return r.status, r.read().decode()
            except urllib.error.HTTPError as error:
                error.close()
                return error.code, ""
        root = found[0].rsplit("/", 2)[0]
        code, html = ask(found[0])
        self.assertEqual((code, "\\u003c/script>" in html), (200, True))
        self.assertEqual([ask(root + "/")[0], ask(root + "/wrong/")[0], ask(root + "/wrong/play/0", "POST")[0]], [404] * 3)
        self.assertFalse(os.path.exists(story.REPLAY))
        self.assertEqual(ask(found[0] + "play/0", "POST")[0], 204)
        self.assertTrue(os.path.exists(story.REPLAY))
        self.assertEqual(ask(found[0] + "play/7", "POST")[0], 204, "there is no such day")
        thread.join(4)
        self.assertFalse(thread.is_alive(), "ends when the page is closed")
        self.assertFalse(os.path.exists(story.REPLAY))


class Install(unittest.TestCase):
    def test_every_agent_keeps_other_settings(self):
        for agent in install.AGENTS:
            with self.subTest(agent):
                file = os.path.join(HOME, agent, "settings.json")
                mine = {"hooks": [{"type": "command", "command": "my-own-hook"}]}
                before = {"theme": "dark", "own": {"Stop": [mine]}} if agent == "antigravity" else {"theme": "dark", "hooks": {"Stop": [mine], "PreCompact": [mine]}}
                os.makedirs(os.path.dirname(file), exist_ok=True)
                with open(file, "w", encoding="utf-8") as f:
                    json.dump(before, f)
                install.change(agent, file)
                with open(file, encoding="utf-8") as f:
                    once = f.read()
                self.assertIn("my-own-hook", once)
                self.assertIn("hook.py", once)
                install.change(agent, file)
                with open(file, encoding="utf-8") as f:
                    self.assertEqual(f.read(), once, "installing twice changes nothing")
                install.change(agent, file, remove=True)
                with open(file, encoding="utf-8") as f:
                    self.assertEqual(json.load(f), before, "uninstalling brings the file back")

    def test_uninstall_from_a_folder_with_another_name(self):
        file, usual = os.path.join(HOME, "other.json"), install.HOOK
        try:
            for folder in (r"C:/My lights\hook.py", "/home/a/ışık/hook.py"):
                install.HOOK = folder
                for agent in ("claude", "codex", "gemini"):
                    with open(file, "w", encoding="utf-8") as f:
                        json.dump({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python my/hook.py"}]}]}}, f)
                    install.change(agent, file)
                    install.change(agent, file, remove=True)
                    with open(file, encoding="utf-8") as f:
                        self.assertEqual(json.load(f), {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python my/hook.py"}]}]}}, (folder, agent))
        finally:
            install.HOOK = usual

    def test_the_hook_survives_without_the_package(self):
        file = os.path.join(HOME, "gone.json")
        install.change("claude", file)
        with open(file, encoding="utf-8") as f:
            call = json.load(f)["hooks"]["Stop"][0]["hooks"][0]
        self.assertTrue(call["args"][2].startswith(HOME), "the agents call the copy")
        with open(os.path.join(HOME, "installed.json"), "w") as f:
            json.dump({"package": os.path.join(HOME, "deleted")}, f)
        data = json.dumps({"session_id": "gone", "hook_event_name": "UserPromptSubmit"}).encode()
        r = subprocess.run([call["command"], *call["args"]], input=data, capture_output=True, timeout=20)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        self.assertFalse(paths.running())

    def test_broken_settings_are_left_alone(self):
        file = os.path.join(HOME, "broken.json")
        with open(file, "w") as f:
            f.write('{"hooks": ')
        with self.assertRaises(ValueError):
            install.change("claude", file)
        with open(file) as f:
            self.assertEqual(f.read(), '{"hooks": ')

    @staticmethod
    def waits(tool):
        return hook.read({"session_id": "a", "hook_event_name": "PreToolUse", "tool_name": tool})[1]

    def test_only_question_tools_mean_waiting(self):
        self.assertEqual(self.waits("AskUserQuestion"), "waiting")
        self.assertEqual(self.waits("Bash"), "working")
        self.assertTrue(install.handlers("claude")["PreToolUse"][0]["hooks"][0]["async"], "never slows the agent down")
        self.assertEqual(install.handlers("antigravity")["PreToolUse"][0]["matcher"], "ask_question")


def text(s):
    data = s.encode() + b"\0"
    return struct.pack("<H", len(data)) + data


def controller(name, leds, names={}):
    """A controller as the OpenRGB documentation describes it for protocol 0."""
    def mode(n, colors):
        return text(n) + struct.pack("<i8I", 0, 0, 0, 0, 0, 0, 0, 0, 0) + struct.pack("<H", len(colors)) + struct.pack("<%dI" % len(colors), *colors)
    modes = [mode("Direct", []), mode("Rainbow", [1, 2, 3])]
    d = struct.pack("<i", 5) + text(name) + text("a keyboard") + text("1.0") + text("serial") + text("HID: x")
    d += struct.pack("<Hi", len(modes), 1) + b"".join(modes)
    matrix = struct.pack("<II6I", 2, 3, *range(6))
    d += struct.pack("<H", 1) + text("Keyboard") + struct.pack("<iIII", 2, leds, leds, leds) + struct.pack("<H", len(matrix)) + matrix
    d += struct.pack("<H", leds) + b"".join(text(names.get(i, "Key: F%d" % i)) + struct.pack("<I", i) for i in range(leds))
    d += struct.pack("<H", leds) + struct.pack("<%dI" % leds, *range(100, 100 + leds))
    return struct.pack("<I", len(d) + 4) + d, modes[1]


NAMES = {**{9 + n: "Key: %d" % n for n in range(1, 10)}, **{89 + n: "Key: Number Pad %d" % n for n in range(1, 10)}, 30: "Key: 0", 31: "Key: Number Pad 0"}


class FakeOpenRGB(threading.Thread):
    def __init__(self, devices):
        super().__init__(daemon=True)
        self.devices, self.got = devices, []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]

    def run(self):
        with self.server, self.server.accept()[0] as c, c.makefile("rb") as f:
            self.answer(c, f)

    def answer(self, c, f):
        while True:
            head = f.read(16)
            if len(head) < 16:
                return
            magic, device, kind, size = struct.unpack("<4sIII", head)
            data = f.read(size)
            self.got.append((magic, device, kind, data))
            if kind == openrgb.COUNT:
                c.sendall(struct.pack("<4sIII", b"ORGB", 0, 100, 0))      # a notice the client did not ask for
                c.sendall(struct.pack("<4sIIII", b"ORGB", 0, kind, 4, len(self.devices)))
            elif kind == openrgb.DATA:
                c.sendall(struct.pack("<4sIII", b"ORGB", device, kind, len(self.devices[device])) + self.devices[device])


class OpenRGB(unittest.TestCase):
    def test_against_a_server(self):
        keyboard, rainbow = controller("Test Keyboard", 104, NAMES)
        server = FakeOpenRGB([keyboard, controller("No LEDs", 0)[0], controller("Test Mouse", 2)[0]])
        server.start()
        os.environ["NUDGELIGHT_OPENRGB"] = "127.0.0.1:%d" % server.port
        try:
            x = openrgb.OpenRGB(states.COLORS)
            self.assertTrue(x.connect())
            self.assertEqual(x.name, "OpenRGB: Test Keyboard, Test Mouse")
            x.show(some((1, "claude", "done")), TOP)
            x.show(some((1, "claude", "done"), (3, "codex", "waiting")), TOP)
            x.rest()
            x.close()
            server.join(5)
        finally:
            del os.environ["NUDGELIGHT_OPENRGB"]
        self.assertTrue(all(m == b"ORGB" for m, *_ in server.got))
        self.assertEqual([d for _, d, k, _ in server.got if k == openrgb.CUSTOM_MODE], [0, 2], "takes each device over once")
        updates = [(d, data) for _, d, k, data in server.got if k == openrgb.UPDATE_LEDS]
        self.assertEqual([d for d, _ in updates], [0, 2] * 3)
        size, count, first = struct.unpack_from("<IHI", updates[0][1])
        self.assertEqual((size, count, first), (len(updates[0][1]), 104, 0x46FF1E))      # green, as 0x00BBGGRR
        keys = struct.unpack_from("<104I", updates[2][1], 6)
        for start in (9, 89):      # the top row and the number pad
            self.assertEqual([hex(keys[start + n]) for n in range(1, 10)], ["0x46ff1e", "0xffffff", "0xa5aff"] + ["0xffffff"] * 6)
        self.assertEqual((keys[30], keys[50]), (0xFFFFFF, 0xFFFFFF), "all other keys stay readable")
        self.assertEqual(struct.unpack_from("<104I", updates[-2][1], 6), tuple(range(100, 204)), "the old colors come back")
        mode = [data for _, d, k, data in server.got if k == openrgb.UPDATE_MODE and d == 0][0]
        self.assertEqual(mode, struct.pack("<Ii", len(rainbow) + 8, 1) + rainbow, "the old mode comes back")

    def test_no_server(self):
        os.environ["NUDGELIGHT_OPENRGB"] = "127.0.0.1:9"
        try:
            self.assertFalse(openrgb.OpenRGB(states.COLORS).connect())
        finally:
            del os.environ["NUDGELIGHT_OPENRGB"]


class Fake:
    name = "Fake"
    seen = []

    def __init__(self, colors):
        pass

    def connect(self):
        return True

    def show(self, sessions, t):
        now = [(s["number"], s["state"]) for s in sessions]
        if not self.seen or self.seen[-1] != now:
            self.seen.append(now)

    def rest(self):
        self.seen.append("rest")

    def close(self):
        self.seen.append("closed")


class Light(unittest.TestCase):
    def test_plays_a_day_without_any_session(self):
        clean()
        with open(paths.SETTINGS, "w") as f:
            json.dump({"lights": "fake"}, f)
        lights.ALL["fake"], Fake.seen, length = Fake, [], story.PLAY
        story.PLAY = 1.6
        thread = threading.Thread(target=light.run, args=(0.3,), daemon=True)
        try:
            story.start_replay({"work": [[1, 1, 0, 0]], "wait": [[0, 0, 1, 1]]}, 0)
            thread.start()
            time.sleep(2.1)
            self.assertEqual(Fake.seen[:3], [[(1, "working")], [(1, "waiting")], "rest"])
            story.stop_replay()
            thread.join(4)
            self.assertFalse(thread.is_alive())
        finally:
            story.PLAY = length
            story.stop_replay()
            del lights.ALL["fake"]
            os.remove(paths.SETTINGS)

    def test_follows_the_states_and_leaves(self):
        clean()
        with open(paths.SETTINGS, "w") as f:
            json.dump({"lights": "fake"}, f)
        lights.ALL["fake"], Fake.seen = Fake, []
        thread = threading.Thread(target=light.run, args=(1.0,), daemon=True)
        try:
            hook.note("a", "working")
            thread.start()
            time.sleep(0.6)
            self.assertTrue(paths.running())
            self.assertEqual(light.run(), "already running")
            hook.note("b", "waiting", "codex")
            time.sleep(0.5)
            hook.note("a", None)
            hook.note("b", None)
            thread.join(4)
            self.assertFalse(thread.is_alive(), "leaves when no agent is active")
            self.assertEqual(Fake.seen, [[(1, "working")], [(1, "working"), (2, "waiting")], "rest", "rest", "closed"])
            self.assertFalse(paths.running())
        finally:
            del lights.ALL["fake"]
            os.remove(paths.SETTINGS)


if __name__ == "__main__":
    unittest.main()
