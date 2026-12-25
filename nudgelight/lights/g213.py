"""Logitech G213, directly over HID++. G HUB is not needed. Uses the hidapi package.

The G213 has five wide zones and cannot light single keys, so the whole keyboard has
one color.
"""
import time

from ..states import light, rgb

ZONES = 5


class G213:
    name = "Logitech G213"

    def __init__(self, colors):
        self.colors, self.device, self.feature = colors, None, 0x0C
        self.last, self.synced = [None] * ZONES, 0.0

    def connect(self):
        try:
            import hid
        except ImportError:
            return False
        try:
            for info in hid.enumerate(0x046D, 0xC336):
                if info["usage_page"] == 0xFF43 and info["usage"] == 0x602:
                    device = hid.device()
                    device.open_path(info["path"])
                    self.device = device
                    reply = self._request([0x11, 0xFF, 0x00, 0x0A, 0x80, 0x70])      # where is the color feature?
                    if reply and reply[2] == 0x00 and reply[4]:
                        self.feature = reply[4]
                    return True
        except OSError:
            self.close()
        return False

    def _request(self, data):
        data = bytes(data) + bytes(20 - len(data))
        if self.device.write(data) < 0:
            raise OSError("the keyboard did not take the command")
        end = time.perf_counter() + 0.25
        while time.perf_counter() < end:
            reply = self.device.read(20, 60)
            if reply and reply[0] == 0x11 and reply[2] in (data[2], 0xFF):
                return bytes(reply)
        return None

    def _write(self, colors):
        now = time.perf_counter()
        if now - self.synced > 3:      # take the lights back if other software changed them
            self.last, self.synced = [None] * ZONES, now
        for zone, color in enumerate(colors):
            if self.last[zone] != color:
                self._request([0x11, 0xFF, self.feature, 0x3A, zone + 1, 0x01, *color, 0x02])
                self.last[zone] = color

    def show(self, sessions, t):
        self._write([light(sessions, t, self.colors)] * ZONES)

    def rest(self):      # the G213 cannot tell which color it had
        self.last = [None] * ZONES
        self._write([rgb(self.colors["rest"])] * ZONES)

    def close(self):
        if self.device:
            self.device.close()
        self.device = None
