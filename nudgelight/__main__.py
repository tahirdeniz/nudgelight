"""nudgelight demo | install | uninstall | status | story | stop | run"""
import argparse
import os
import sys

from . import __version__, install, light, paths, states


def main(argv=None):
    p = argparse.ArgumentParser(prog="nudgelight", description="Your lights show what your AI agents are doing.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="show the three states on your lights")
    for name, text in (("install", "connect an agent"), ("uninstall", "disconnect an agent")):
        s = sub.add_parser(name, help=text)
        s.add_argument("agent", choices=sorted(install.AGENTS))
        s.add_argument("--file", help="another settings file, for example the one of a single project")
    sub.add_parser("status", help="show what is going on")
    s = sub.add_parser("story", help="show what your agents did for you, on the screen and on your lights")
    s.add_argument("--days", type=int, default=90)
    sub.add_parser("stop", help="turn the light off until the next install or run")
    sub.add_parser("run", help="run the light now (the agents start it by themselves)")
    a = p.parse_args(argv)

    if a.command == "demo":
        light.demo()
    elif a.command in ("install", "uninstall"):
        try:
            file = install.change(a.agent, a.file, a.command == "uninstall")
        except ValueError as error:
            sys.exit(str(error))
        allow()
        print("%s: %s %s" % (install.AGENTS[a.agent][0], "connected in" if a.command == "install" else "removed from", file))
        if a.command == "install" and a.agent == "codex":
            print("Start Codex and type /hooks once to trust the new hook.")
    elif a.command == "status":
        print("Light: %s" % ("running" if paths.running() else "off"))
        for s in states.sessions():
            print("  %s  %-12s %-8s %s" % (s["number"] or "-", s["agent"], s["state"], s["title"] or s["folder"]))
    elif a.command == "story":
        from . import hook, story
        print("Reading the times in your transcripts...")
        data = story.collect(max(1, a.days))
        if not data:
            sys.exit("There are no transcripts of Claude Code on this computer yet.")
        if not paths.running() and not os.path.exists(paths.STOP):
            hook.start_light()
        print("Your browser shows it now. This window closes by itself when you close the page.")
        story.serve(data, language())
    elif a.command == "stop":
        os.makedirs(paths.HOME, exist_ok=True)
        open(paths.STOP, "w").close()
        print("Stopped.")
    else:
        allow()
        light.run()


def language():
    if os.name == "nt":
        import ctypes
        return "tr" if ctypes.WinDLL("kernel32").GetUserDefaultUILanguage() & 0x3FF == 0x1F else "en"
    return "tr" if os.environ.get("LANG", "").startswith("tr") else "en"


def allow():
    if os.path.exists(paths.STOP):
        os.remove(paths.STOP)


if __name__ == "__main__":
    main()
