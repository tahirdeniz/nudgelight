"""Where Nudgelight keeps its few files, and how the light and the hooks find each other."""
import os
import socket

HOME = os.environ.get("NUDGELIGHT_HOME") or os.path.join(os.path.expanduser("~"), ".nudgelight")
STATES = os.path.join(HOME, "states")        # one small file per agent session
SETTINGS = os.path.join(HOME, "settings.json")
STOP = os.path.join(HOME, "stop")
LOG = os.path.join(HOME, "light.log")
PORT = int(os.environ.get("NUDGELIGHT_PORT") or 47213)


def claim():
    """The running light holds a local port, so that there is only ever one. None if it is taken."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", PORT))
        return s
    except OSError:
        s.close()
        return None


def running():
    s = claim()
    if s:
        s.close()
    return s is None
