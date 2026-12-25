"""Adds the hook to an agent's settings, and takes it out again. Everything else in the file stays."""
import json
import os
import shutil
import sys

from . import paths

PACKAGE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(paths.HOME, "hook.py")
HOME = os.path.expanduser("~")
AGENTS = {
    "claude": ("Claude Code", os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(HOME, ".claude"), "settings.json")),
    "codex": ("Codex", os.path.join(os.environ.get("CODEX_HOME") or os.path.join(HOME, ".codex"), "hooks.json")),
    "gemini": ("Gemini CLI", os.path.join(HOME, ".gemini", "settings.json")),
    "antigravity": ("Antigravity", os.path.join(HOME, ".gemini", "config", "hooks.json")),
}


def plain(path):
    """The path in a form that needs no quotes, because every agent quotes commands differently."""
    if os.name == "nt" and " " in path:
        import ctypes
        buffer = ctypes.create_unicode_buffer(1024)
        if ctypes.windll.kernel32.GetShortPathNameW(path, buffer, 1024):
            path = buffer.value
    return path if " " not in path else '"%s"' % path


def handlers(agent):
    """The hooks for one agent, as {event: [groups]}."""
    command = " ".join([plain(sys.executable), "-I", "-S", plain(HOOK), agent])
    if agent == "claude":
        def group(matcher=None, background=False):
            hook = {"type": "command", "command": sys.executable, "args": ["-I", "-S", HOOK, agent], "timeout": 5}
            if background:
                hook["async"] = True
            return [{"matcher": matcher, "hooks": [hook]} if matcher else {"hooks": [hook]}]
        return {"UserPromptSubmit": group(), "PreToolUse": group("*", True), "PostToolUse": group("*", True),
                "PermissionRequest": group("*"), "Stop": group(), "Interrupt": group(), "SessionEnd": group()}
    if agent == "codex":
        return {e: [{"hooks": [{"type": "command", "command": command, "timeout": 3}]}]      # Codex allows 3 seconds for the last two
                for e in ("UserPromptSubmit", "PreToolUse", "PostToolUse", "PermissionRequest", "Stop", "Interrupt", "SessionEnd")}
    if agent == "gemini":
        hook = [{"matcher": "*", "hooks": [{"name": "nudgelight", "type": "command", "command": command, "timeout": 5000}]}]
        return {e: hook for e in ("BeforeAgent", "BeforeTool", "AfterTool", "Notification", "AfterAgent", "SessionEnd")}
    hook = {"type": "command", "command": command, "timeout": 5}
    return {"PreInvocation": [hook], "PreToolUse": [{"matcher": "ask_question", "hooks": [hook]}],
            "PostToolUse": [{"matcher": "*", "hooks": [hook]}], "Stop": [hook]}


def place_hook():
    """Copies the hook to a place that stays when the package is moved or deleted (see hook.py)."""
    os.makedirs(paths.HOME, exist_ok=True)
    for name in ("hook.py", "paths.py"):
        shutil.copyfile(os.path.join(PACKAGE, name), os.path.join(paths.HOME, name))
    with open(os.path.join(paths.HOME, "installed.json"), "w", encoding="utf-8") as f:
        json.dump({"package": PACKAGE}, f)


def ours(entry):
    def even(text):
        return text.replace("\\\\", "/").replace("\\", "/")
    text = even(json.dumps(entry, ensure_ascii=False))
    return "hook.py" in text and ("nudgelight" in text or even(HOOK) in text or even(plain(HOOK)) in text)


def without(settings, agent):
    """The settings with our hooks taken out."""
    settings = json.loads(json.dumps(settings))
    if agent == "antigravity":
        settings.pop("nudgelight", None)
        return settings
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        hooks[event] = [g for g in hooks[event] if not ours(g)]
        if not hooks[event]:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def change(agent, file=None, remove=False):
    """Returns the file it changed. Raises ValueError if the file cannot be read as JSON."""
    file = file or AGENTS[agent][1]
    settings = {}
    if os.path.exists(file):
        with open(file, encoding="utf-8-sig") as f:
            text = f.read()
        try:
            settings = json.loads(text) if text.strip() else {}
        except ValueError:
            raise ValueError("%s is not valid JSON. Nothing was changed." % file)
        if not os.path.exists(file + ".before-nudgelight"):
            shutil.copy2(file, file + ".before-nudgelight")
    elif remove:
        return file
    settings = without(settings, agent)
    if not remove:
        place_hook()
        if agent == "antigravity":
            settings["nudgelight"] = handlers(agent)
        else:
            hooks = settings.setdefault("hooks", {})
            for event, groups in handlers(agent).items():
                hooks.setdefault(event, []).extend(groups)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    part = file + ".part"
    with open(part, "w", encoding="utf-8", newline="\n") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(part, file)
    return file
