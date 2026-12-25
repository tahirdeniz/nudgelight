"""Every device that OpenRGB controls, through its SDK server (OpenRGB, SDK Server tab, Start Server).

On a keyboard with single key lights, the number keys 1 to 9 show the sessions, in the
top row and on the number pad. Everything else has one color for all sessions.

Speaks version 0 of the protocol, which every OpenRGB release understands.
https://github.com/CalcProgrammer1/OpenRGB/blob/master/Documentation/OpenRGBSDK.md
"""
import os
import re
import socket
import struct

from ..states import active, breathe, color, light, rgb

COUNT, DATA, NAME, UPDATE_LEDS, CUSTOM_MODE, UPDATE_MODE = 0, 1, 50, 1050, 1100, 1101


class Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, kind):
        value = struct.unpack_from("<" + kind, self.data, self.at)[0]
        self.at += struct.calcsize("<" + kind)
        return value

    def skip(self, size):
        self.at += size

    def text(self):
        size = self.take("H")
        self.skip(size)
        return self.data[self.at - size:self.at].split(b"\0")[0].decode("utf-8", "replace")


def parse(data):
    """Reads what we need from a controller: its name, its colors, and the mode it is in."""
    r = Reader(data)
    r.take("I"), r.take("i")
    name = r.text()
    for _ in range(4):          # description, version, serial, location
        r.text()
    modes, active, blocks = r.take("H"), r.take("i"), []
    for _ in range(modes):
        start = r.at
        r.text()
        r.skip(4 * 9)
        r.skip(4 * r.take("H"))
        blocks.append(data[start:r.at])
    for _ in range(r.take("H")):      # zones
        r.text()
        r.skip(4 * 4)
        r.skip(r.take("H"))
    keys = {}
    for led in range(r.take("H")):
        number = re.fullmatch(r"Key: (?:Number Pad )?([1-9])", r.text())
        if number:
            keys[led] = int(number.group(1))
        r.skip(4)
    colors = [r.take("I") for _ in range(r.take("H"))]
    return {"name": name, "colors": colors, "keys": keys, "mode": active, "block": blocks[active] if 0 <= active < len(blocks) else None}


class OpenRGB:
    name = "OpenRGB"

    def __init__(self, colors):
        self.colors, self.socket, self.devices = colors, None, {}
        host, _, port = (os.environ.get("NUDGELIGHT_OPENRGB") or "127.0.0.1:6742").partition(":")
        self.address = host, int(port or 6742)
        self.taken = False

    def _send(self, device, packet, data=b""):
        self.socket.sendall(struct.pack("<4sIII", b"ORGB", device, packet, len(data)) + data)

    def _exactly(self, size):
        data = b""
        while len(data) < size:
            part = self.socket.recv(size - len(data))
            if not part:
                raise OSError("OpenRGB closed the connection")
            data += part
        return data

    def _ask(self, device, packet):
        self._send(device, packet)
        while True:
            magic, _, kind, size = struct.unpack("<4sIII", self._exactly(16))
            data = self._exactly(size)
            if magic != b"ORGB":
                raise OSError("not an OpenRGB server")
            if kind == packet:      # skips notices such as "device list updated"
                return data

    def connect(self):
        try:
            self.socket = socket.create_connection(self.address, timeout=0.5)
            self.socket.settimeout(3)
            self._send(0, NAME, b"Nudgelight\0")
            count = struct.unpack_from("<I", self._ask(0, COUNT))[0]
            self.devices = {i: d for i in range(count) for d in [parse(self._ask(i, DATA))] if d["colors"]}
        except (OSError, struct.error):
            self.close()
            return False
        self.name = "OpenRGB: " + ", ".join(d["name"] for d in self.devices.values())
        return bool(self.devices)

    def _leds(self, device, colors):
        body = struct.pack("<H%dI" % len(colors), len(colors), *colors)
        self._send(device, UPDATE_LEDS, struct.pack("<I", len(body) + 4) + body)

    def _draw(self, device, sessions, t):
        count, now = len(device["colors"]), active(sessions)
        if len(now) < 2 or not device["keys"]:
            return [light(sessions, t, self.colors)] * count
        by_number = {s["number"]: s for s in now}
        out = [rgb(self.colors["rest"])] * count      # the other keys stay readable
        for led, number in device["keys"].items():
            if led < count and number in by_number:
                out[led] = breathe(color(by_number[number], self.colors), t)
        return out

    def show(self, sessions, t):
        if not self.taken:
            for i in self.devices:
                self._send(i, CUSTOM_MODE)
            self.taken = True
        for i, d in self.devices.items():
            self._leds(i, [r | g << 8 | b << 16 for r, g, b in self._draw(d, sessions, t)])

    def rest(self):
        if self.taken:
            for i, d in self.devices.items():
                self._leds(i, d["colors"])
                if d["block"]:
                    self._send(i, UPDATE_MODE, struct.pack("<Ii", len(d["block"]) + 8, d["mode"]) + d["block"])
        self.taken = False

    def close(self):
        if self.socket:
            self.socket.close()
        self.socket = None
