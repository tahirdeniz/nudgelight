"""The lights Nudgelight can use. Each one has the same four methods:

    connect()          True if the light is there
    show(sessions, t)  draw one frame
    rest()             give the light back the way it was
    close()

A light with all_sessions = True also gets the sessions that are not active.
"""
from .g213 import G213
from .openrgb import OpenRGB
from .screen import Screen
from .taskbar import Taskbar

ALL = {"g213": G213, "openrgb": OpenRGB, "screen": Screen, "taskbar": Taskbar}


def connect(wanted, colors):
    """'auto' takes every keyboard and RGB device it finds, and the taskbar. The strip is for when there is nothing."""
    names = ["g213", "openrgb", "taskbar"] if wanted == "auto" else [n.strip() for n in str(wanted).split(",")]
    found = []
    for name in names:
        if name in ALL:
            light = ALL[name](colors)
            if light.connect():
                found.append(light)
    if not found and wanted == "auto":
        light = Screen(colors)
        if light.connect():
            found.append(light)
    return found
