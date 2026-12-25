"""The agents call this file when something happens. It notes what the session is doing.

It keeps one short line for the card in the taskbar: the current step, the question that
waits for an answer, or the first sentence of the result. The next line replaces it. What
you write is never saved. It runs on every event, so it only imports what it needs, and it
never lets an error reach the agent.

"nudgelight install" copies this file to ~/.nudgelight and points the agents there. If they
called it in the package and the package was deleted, Python would end with exit code 2, and
for an agent that means "block this".
"""
import json
import os
import re
import sys
import time

BEGAN = time.time()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

WORKING, WAITING, DONE, IDLE = "working", "waiting", "done", "idle"
EVENTS = {
    "UserPromptSubmit": WORKING, "PreToolUse": WORKING, "PostToolUse": WORKING, "PermissionRequest": WAITING,      # Claude Code, Codex
    "BeforeAgent": WORKING, "BeforeTool": WORKING, "AfterTool": WORKING, "Notification": WAITING,                 # Gemini CLI
    "PreInvocation": WORKING,                                                                                     # Antigravity
    "Stop": DONE, "AfterAgent": DONE, "Interrupt": IDLE,
}
QUESTION_TOOLS = ("AskUserQuestion", "ask_question", "request_user_input")
FILES = {"Read": "read", "view_file": "read", "read_file": "read", "Edit": "edit", "NotebookEdit": "edit", "replace_file_content": "edit", "replace": "edit",
         "apply_patch": "edit", "Write": "write", "write_to_file": "write", "write_file": "write"}
END = ("?", "？", "؟")


def short(text, size=160):
    text = re.sub(r"\s+", " ", re.sub(r"[*_`#>]+|\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))).strip()
    return text if len(text) <= size else text[:size - 1].rstrip() + "…"


def last_words(data):
    said = data.get("last_assistant_message") or data.get("prompt_response")
    if said is None and data.get("hookEventName") == "Stop":      # Antigravity only tells where it wrote it down
        try:
            with open(data["transcriptPath"], "rb") as f:
                f.seek(max(0, os.path.getsize(data["transcriptPath"]) - 200_000))
                for line in reversed(f.read().splitlines()):
                    if b'"PLANNER_RESPONSE"' in line:
                        said = json.loads(line).get("content")
                        break
        except (OSError, ValueError, KeyError, TypeError):
            pass
        data["prompt_response"] = said or ""
    return said or ""


def question(text):
    """The question at the very end of a message, or nothing."""
    text = (text or "").rstrip(" \r\n\t*_`)\"'”’»")
    if not text.endswith(END):
        return ""
    return short(re.split(r"(?<=[.!?:…])\s+", text.splitlines()[-1])[-1])


def result(text):
    """The first sentence of a message."""
    for line in (text or "").splitlines():
        line = short(line.lstrip("-•| 0123456789."), 400)
        if len(line) > 2 and not line.startswith("---"):
            return short(re.split(r"(?<=[.!?…])\s+", line)[0])
    return ""


def tool(data):
    call = data.get("toolCall") or {}
    name, given = data.get("tool_name") or call.get("name") or "", data.get("tool_input") or call.get("args") or {}
    return name, given if isinstance(given, dict) else {}


def step(data):
    """What a tool call does, as {"text"} in the words of the agent, or as {"do", "what"}."""
    name, given = tool(data)
    if isinstance(given.get("description"), str) and given["description"].strip():
        return {"text": short(given["description"])}
    file = given.get("file_path") or given.get("notebook_path") or given.get("AbsolutePath") or given.get("TargetFile") or given.get("Path") or given.get("path")
    if name in FILES and isinstance(file, str):
        return {"do": FILES[name], "what": short(re.split(r"[\\/]", file)[-1], 60)}
    for key, do in (("query", "search"), ("url", "open"), ("pattern", "look"), ("command", "run"), ("CommandLine", "run")):
        if isinstance(given.get(key), str) and given[key].strip():
            what = short(outline(given[key]) if do in ("run", "open") else given[key], 60)
            return {"do": do, "what": what} if what else None
    return None


def outline(text):
    """The site of an address, or the program and its command, such as "npm test". The rest may hold a password."""
    site = re.match(r"\w+://(?:[^/@]*@)?([^/:?#]+)", text)
    if site:
        return site.group(1)
    inside = re.match(r"\S*?\b(?:powershell|pwsh|cmd|bash|zsh|sh)(?:\.exe)?[\"']?\s.*?(?:-Command|-l?c|/c)\s+[\"']?(.+)", text, re.I | re.S)
    if inside:
        text = inside.group(1).rstrip("\"' ")
    words = [w for w in text.split() if "=" not in w][:2]      # TOKEN=... comes first in some commands
    program = re.split(r"[\\/]", words[0].strip("\"'"))[-1] if words else ""
    if not re.fullmatch(r"[\w.-]{1,30}", program):
        return ""
    return " ".join([program] + [w for w in words[1:] if re.fullmatch(r"[a-z][a-z-]{1,14}", w)])


def ask(data):
    """What the agent wants to know."""
    name, given = tool(data)
    if name in QUESTION_TOOLS:
        asked = given.get("questions")
        first = asked[0] if isinstance(asked, list) and asked and isinstance(asked[0], dict) else given
        return short(first.get("question") or first.get("Question") or "")
    if data.get("hook_event_name") == "PermissionRequest":
        return short(given.get("description") or outline(given.get("command") or "") or name)
    return short(data.get("message")) or question(last_words(data))


def plan(old, given):
    """The steps of a plan as [[state, text]], after one call of a plan tool. None if this is no plan."""
    listed = given.get("items") or given.get("todos") or given.get("plan")
    if isinstance(listed, list) and listed and all(isinstance(x, dict) for x in listed):
        return [[x.get("status", "pending"), short(x.get("content") or x.get("step"), 80)] for x in listed]
    if not old or not ({"advance", "done", "start"} & set(given)):
        return None
    steps = [list(x) for x in old]
    if given.get("advance"):
        for x in steps:
            if x[0] == "in_progress":
                x[0] = "completed"
        after = next((x for x in steps if x[0] == "pending"), None)
        if after:
            after[0] = "in_progress"
    for i in given.get("done") or []:
        if isinstance(i, int) and 0 < i <= len(steps):
            steps[i - 1][0] = "completed"
    if isinstance(given.get("start"), int) and 0 < given["start"] <= len(steps):
        steps[given["start"] - 1][0] = "in_progress"
    return steps


def read(data):
    """Returns (session, state). The state is None when the session is over."""
    event = data.get("hook_event_name") or data.get("hookEventName")
    session = str(data.get("session_id") or data.get("conversationId") or "")
    state = EVENTS.get(event)
    if data.get("terminationReason") == "USER_CANCELED":
        state = IDLE
    elif state == DONE and question(last_words(data)):
        state = WAITING
    elif event in ("PreToolUse", "BeforeTool") and tool(data)[0] in QUESTION_TOOLS:
        state = WAITING
    return "".join(c for c in session if c.isalnum() or c in "-_")[:100], state


def load(file):
    try:
        with open(file, encoding="utf-8") as f:
            entry = json.load(f)
        return entry if isinstance(entry, dict) else {}
    except (OSError, ValueError):
        return {}


def save(file, entry):
    part = "%s.%d" % (file, os.getpid())
    with open(part, "w", encoding="utf-8") as f:
        json.dump(entry, f, ensure_ascii=False)
    os.replace(part, file)


def remove(*files):
    for file in files:
        if os.path.exists(file):
            os.remove(file)


def free_number():
    """The lowest number from 1 to 9 that no open session has. 0 if all are taken."""
    taken = {load(os.path.join(paths.STATES, name)).get("number") for name in os.listdir(paths.STATES) if name.endswith(".json")}
    return next((n for n in range(1, 10) if n not in taken), 0)


def note(session, state, agent="claude", now=None, **more):
    """Saves the state, and whatever else is known. `more` only replaces what it names."""
    os.makedirs(paths.STATES, exist_ok=True)
    file = os.path.join(paths.STATES, session + ".json")
    old, now = load(file), now or time.time()
    ended = state is None
    if ended:
        # "codex exec" and the like finish and leave at once. Keep those, so that the end can still be seen.
        if old.get("state") != DONE or now - old.get("since", 0) > 30:
            return remove(file, file[:-5] + ".plan")
        state = DONE
    # Hooks run side by side. One that began before the question must not hide it.
    if old.get("state") == WAITING and state == WORKING and old["time"] > now:
        return
    number = old.get("number")
    save(file, {**old, **{k: v for k, v in more.items() if v is not None}, "agent": agent, "number": free_number() if number is None else number, "state": state,
                "time": now, "since": old.get("since", now) if old.get("state") == state else now, "ended": ended})


def note_plan(session, given):
    file = os.path.join(paths.STATES, session + ".plan")
    steps = plan(load(file).get("steps"), given)
    if steps:
        os.makedirs(paths.STATES, exist_ok=True)
        save(file, {"steps": steps})


def unattended():
    """A program runs Claude Code here ("claude -p" or the SDK). Nobody sits in front of it, so it would only be noise."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk") and not os.environ.get("NUDGELIGHT_ALL")


SHELLS = ("cmd", "powershell", "pwsh", "bash", "sh", "python", "pythonw")


def ancestors():
    """The processes above this one as [(id, name)]. One is the agent, one owns the window to show on a click."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("id", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    shot, entry, above = kernel.CreateToolhelp32Snapshot(2, 0), Entry(), {}
    entry.size = ctypes.sizeof(Entry)
    more = kernel.Process32FirstW(shot, ctypes.byref(entry))
    while more:
        above[entry.id] = entry.parent, entry.name
        more = kernel.Process32NextW(shot, ctypes.byref(entry))
    kernel.CloseHandle(shot)
    found, at = [], os.getppid()
    while at and at in above and at not in [p for p, _ in found] and len(found) < 12:
        found.append((at, above[at][1]))
        at = above[at][0]
    return found


def start_light():
    """Starts the light in the background. It goes away by itself when no agent is active."""
    import subprocess
    package = load(os.path.join(paths.HOME, "installed.json")).get("package") or os.path.dirname(os.path.abspath(__file__))
    if not os.path.exists(os.path.join(package, "light.py")):
        return
    python = sys.executable
    options = {}
    if os.name == "nt":
        quiet = os.path.join(os.path.dirname(python), "pythonw.exe")
        python = quiet if os.path.exists(quiet) else python
        options["creationflags"] = 0x00000008 | 0x00000200      # detached, own group
    else:
        options["start_new_session"] = True
    subprocess.Popen([python, "-m", "nudgelight", "run"], cwd=os.path.dirname(package), close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    session, state = read(data)
    if not session or unattended():
        return
    event = data.get("hook_event_name") or data.get("hookEventName")
    file = os.path.join(paths.STATES, session + ".json")
    agent = sys.argv[1] if len(sys.argv) > 1 else "claude"
    more = {"transcript": data.get("transcript_path") or data.get("transcriptPath")}
    if not os.path.exists(file):
        where = os.environ.get("CLAUDE_PROJECT_DIR") or (data.get("workspacePaths") or [data.get("cwd")])[0] or ""
        more["folder"] = os.path.basename(where.rstrip("/\\"))
        if agent != "claude" or not os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"):
            chain = ancestors()
            more["window"] = [p for p, _ in chain]
            more["process"] = next((p for p, name in chain if name.lower().rsplit(".", 1)[0] not in SHELLS), None)
    if agent == "claude" and os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"):
        more["app"] = os.environ["CLAUDE_CODE_HOST_SESSION_ID"]      # the Claude desktop app can open this session
    if event in ("UserPromptSubmit", "BeforeAgent") or (event == "PreInvocation" and data.get("invocationNum") == 0):
        remove(file[:-5] + ".plan")
        more["step"] = more["line"] = ""
    elif state == WAITING:
        more["line"] = ask(data)
    elif state == DONE:
        more["line"] = result(last_words(data))
    elif state == WORKING:
        note_plan(session, tool(data)[1])
        more["step"], more["line"] = step(data), ""
        if event in ("PostToolUse", "AfterTool") and agent == "claude":
            more["step"] = None      # known since PreToolUse
    note(session, state, agent, BEGAN, **more)
    if state and not os.path.exists(paths.STOP) and not paths.running():
        start_light()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("nudgelight:", error, file=sys.stderr)
    print("{}")      # Codex, Gemini CLI and Antigravity expect JSON
