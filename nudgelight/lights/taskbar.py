"""Windows: the sessions in words, in the empty part of the taskbar.

Every session has a card with two short lines: its title, and the current step, the
question that waits for you, or the result. The line at the bottom shows how far the plan
is. Pointing at a card shows everything, a click opens the session. The cards hide while a
program fills the screen.
"""
import ctypes
import math
import os
import time
from ctypes import wintypes

from ..states import BREATH, HURRY, color, mix

WORDS = {
    "en": {"working": "Working", "waiting": "Waits for you", "done": "Finished", "time": "{0}, {1} min", "ago": "{0} {1} min ago",
           "read": "Reads {0}", "edit": "Edits {0}", "write": "Writes {0}", "search": "Searches: {0}", "open": "Opens {0}", "look": "Looks for {0}", "run": "Runs {0}",
           "click": "Click to open the session"},
    "tr": {"working": "Çalışıyor", "waiting": "Seni bekliyor", "done": "Bitti", "time": "{0}, {1} dk", "ago": "{0}, {1} dk önce",
           "read": "Okuyor: {0}", "edit": "Düzenliyor: {0}", "write": "Yazıyor: {0}", "search": "Arıyor: {0}", "open": "Açıyor: {0}", "look": "Bakıyor: {0}", "run": "Çalıştırıyor: {0}",
           "click": "Oturumu açmak için tıkla"},
}
NAMES = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity", "gemini": "Gemini"}
ORDER = ("waiting", "done", "working", "finished")
SHOWN_FOR = 10 * 60          # seconds that a finished session stays in the list
WIDGETS = 190                # room for the weather, at 100 % scaling
NARROW, WIDE, GAP, PAD = 128, 300, 6, 11
PANEL = 330                  # width of the panel above a card
QUIET, LAYERED = 0x80 | 0x8000000, 0x80000      # window styles: not in Alt+Tab and never focused, see-through


def doing(session, words):
    """The current step in words. The plan is better than the single call, because it is short and stays longer."""
    now = next((text for state, text in session.get("plan") or [] if state == "in_progress"), "")
    return now or call(session, words)


def call(session, words):
    step = session.get("step") or {}
    return step.get("text") or (words[step["do"]].format(step.get("what", "")) if step.get("do") in words else "")


def progress(session):
    """(finished steps, all steps), or None without a plan."""
    steps = session.get("plan") or []
    return (sum(state == "completed" for state, _ in steps), len(steps)) if steps else None


def cells(sessions, now, room, words):
    """The most urgent sessions that fit into `room`, in the order of their numbers, and how many did not fit."""
    found = []
    for s in sessions:
        state, minutes = s["state"], int(max(0, now - s.get("since", now)) // 60)
        if state == "idle" and s.get("finished") and now - s["since"] < SHOWN_FOR:
            state = "finished"
        if state not in ORDER:
            continue
        status = words["done" if state == "finished" else state]
        if minutes and state != "done":
            status = words["ago" if state == "finished" else "time"].format(status, minutes)
        line = {"waiting": s.get("line"), "done": s.get("line"), "working": doing(s, words)}.get(state) or status
        name = ", ".join(x for x in (NAMES.get(s["agent"], s["agent"]), s.get("folder")) if x)
        found.append({"session": s, "state": state, "title": s.get("title") or name, "line": line, "status": status})
    fit = max(1, int((room + GAP) // (NARROW + GAP)))
    chosen = sorted(found, key=lambda c: ORDER.index(c["state"]))[:fit]
    return sorted(chosen, key=lambda c: c["session"]["number"] or 99), len(found) - len(chosen)


def share(needs, room):
    """The width of each card. What a short one leaves over goes to the longer ones."""
    widths, left = [0] * len(needs), room
    for done, i in enumerate(sorted(range(len(needs)), key=lambda i: needs[i])):
        widths[i] = int(min(needs[i], left // (len(needs) - done)))
        left -= widths[i]
    return widths


class Taskbar:
    name = "Cards in the taskbar"
    all_sessions = True      # also wants the sessions that have finished

    def __init__(self, colors):
        self.colors, self.window = colors, None

    def connect(self):
        if os.name != "nt":
            return False
        import tkinter
        from tkinter import font
        self.user, self.gdi, self.answers = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), []
        self._types()
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
        except OSError:
            pass
        self.bar = self.user.FindWindowW("Shell_TrayWnd", None)
        if not self.bar:
            return False
        self.before, self.bring = self.user.GetForegroundWindow(), None
        self.scale = (self.user.GetDpiForWindow(self.bar) or 96) / 96
        self.words = WORDS["tr" if ctypes.WinDLL("kernel32").GetUserDefaultUILanguage() & 0x3FF == 0x1F else "en"]
        self.window = w = tkinter.Tk()
        w.withdraw()
        w.overrideredirect(True)
        self.canvas = tkinter.Canvas(w, highlightthickness=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        size = self._px
        self.bold = font.Font(root=w, family="Segoe UI Semibold", size=-size(13))
        self.plain = font.Font(root=w, family="Segoe UI", size=-size(12))
        w.update_idletasks()
        self.handle = self.user.GetParent(w.winfo_id())
        self.user.SetWindowLongPtrW(self.handle, -8, self.bar)      # owned by the taskbar, so it stays in front of it
        w.attributes("-topmost", True)
        self.panel = p = tkinter.Toplevel(w)
        p.withdraw()
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        self.sheet = tkinter.Canvas(p, highlightthickness=0)
        self.sheet.pack(fill="both", expand=True)
        p.update_idletasks()
        self.panel_handle = self.user.GetParent(p.winfo_id())
        self.ours = self.handle, w.winfo_id(), self.canvas.winfo_id()
        for handle in (*self.ours, self.panel_handle, p.winfo_id(), self.sheet.winfo_id()):
            self._refuse_focus(handle)
        self.canvas.bind("<Button-1>", lambda e: self._click(e.x))
        self.place, self.back, self.drawn, self.lines, self.looked, self.visible = None, None, None, [], 0.0, False
        self.pictures, self.cards, self.pointed, self.panel_shows = {}, [], None, None
        return True

    def _types(self):
        u = self.user
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        u.FindWindowW.restype = u.FindWindowExW.restype = u.GetParent.restype = u.GetForegroundWindow.restype = wintypes.HWND
        u.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        u.GetParent.argtypes = u.GetDpiForWindow.argtypes = u.SetForegroundWindow.argtypes = u.IsIconic.argtypes = u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowLongPtrW.argtypes, u.GetWindowLongPtrW.restype = [wintypes.HWND, ctypes.c_int], ctypes.c_ssize_t
        u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        u.CallWindowProcW.argtypes, u.CallWindowProcW.restype = [ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], ctypes.c_ssize_t
        u.GetDC.argtypes, u.GetDC.restype = [wintypes.HWND], wintypes.HDC
        u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        self.gdi.GetPixel.argtypes, self.gdi.GetPixel.restype = [wintypes.HDC, ctypes.c_int, ctypes.c_int], wintypes.DWORD

    def _refuse_focus(self, handle):
        """Answers "do not activate me" when Windows asks on a click. tkinter would take the focus away from whoever is typing."""
        u = self.user
        old = u.GetWindowLongPtrW(handle, -4)

        def answer(window, message, a, b):
            return 3 if message == 0x21 else u.CallWindowProcW(old, window, message, a, b)      # WM_MOUSEACTIVATE, MA_NOACTIVATE
        call = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)(answer)
        self.answers.append((handle, old, call))      # Windows keeps calling it, so it has to stay alive
        u.SetWindowLongPtrW(handle, -4, ctypes.cast(call, ctypes.c_void_p).value)

    def _px(self, n):
        return int(round(n * self.scale))

    # ------------------------------------------------------------ where to draw
    def _rect(self, handle):
        r = wintypes.RECT()
        self.user.GetWindowRect(handle, ctypes.byref(r))
        return r

    def _find_place(self):
        """(left, top, width, height) of the free part, or None if the taskbar is covered."""
        bar = self._rect(self.bar)
        front = self.user.GetForegroundWindow()
        if front and front != self.bar:
            kind = ctypes.create_unicode_buffer(64)
            self.user.GetClassNameW(front, kind, 64)
            r = self._rect(front)
            if kind.value not in ("Progman", "WorkerW") and r.left <= bar.left and r.right >= bar.right and r.top <= 0 and r.bottom >= bar.bottom:
                return None
        start = self.user.FindWindowExW(self.bar, None, "Start", None)
        left_end = self._rect(start).left if start else 0
        if left_end - bar.left > self._px(WIDGETS + NARROW):              # centered icons: between the weather and Start
            left, right = bar.left + self._px(WIDGETS), left_end - self._px(14)
        else:                                                            # icons on the left: next to the clock
            tray = self.user.FindWindowExW(self.bar, None, "TrayNotifyWnd", None)
            right = (self._rect(tray).left if tray else bar.right) - self._px(14)
            left = right - self._px(480)
        return left, bar.top, right - left, bar.bottom - bar.top

    def _look(self):
        """Follows the taskbar and takes its color, so that the letters have clean edges."""
        place = self._find_place()
        if place is None:
            return False
        if place != self.place:
            self.place, self.drawn = place, None
            self.window.geometry("%dx%d+%d+%d" % (place[2], place[3], place[0], place[1]))
        dc = self.user.GetDC(None)
        pixel = self.gdi.GetPixel(dc, place[0] + 2, place[1] + 2)      # above the cards, where we never draw
        self.user.ReleaseDC(None, dc)
        back = (pixel & 255, pixel >> 8 & 255, pixel >> 16 & 255) if pixel != 0xFFFFFFFF else (32, 32, 32)
        if self.back is None or max(abs(a - b) for a, b in zip(back, self.back)) > 6:
            self.back, self.drawn = back, None
            self.pictures.clear()
            self.canvas.configure(bg="#%02x%02x%02x" % back)
            self.window.attributes("-transparentcolor", "#%02x%02x%02x" % back)
        for handle, wanted in ((self.handle, QUIET | LAYERED), (self.panel_handle, QUIET)):
            style = self.user.GetWindowLongPtrW(handle, -20)
            if style & wanted != wanted:      # tkinter resets this when an attribute changes
                self.user.SetWindowLongPtrW(handle, -20, style | wanted)
        return True

    # ------------------------------------------------------------ drawing
    def _shape(self, size, start, end, radius, under, fill, border=None):
        """A picture of a rounded box with soft edges, from `start` to `end` in a picture of `size`. tkinter cannot draw one."""
        key = size, start, end, radius, under, fill, border
        if key not in self.pictures:
            from tkinter import PhotoImage
            w, h = size
            half, tall, border = (end - start) / 2 - radius, h / 2 - radius, border or fill
            middle, rows = (start + end) / 2, []
            for y in range(h):
                b, row = abs(y + 0.5 - h / 2) - tall, []
                for x in range(w):
                    a = abs(x + 0.5 - middle) - half
                    edge = math.hypot(max(a, 0), max(b, 0)) + min(max(a, b), 0) - radius      # below 0 is inside
                    c = mix(mix(under, border, min(1, max(0, 0.5 - edge))), fill, min(1, max(0, -0.5 - edge)) if border != fill else min(1, max(0, 0.5 - edge)))
                    row.append("#%02x%02x%02x" % c)
                rows.append("{" + " ".join(row) + "}")
            picture = PhotoImage(master=self.window, width=w, height=h)
            picture.put(" ".join(rows))
            self.pictures[key] = picture
        return self.pictures[key]

    def _line(self, width, under, c, ink, part, wave):
        """The line at the bottom. With a plan it fills up, and the current step breathes. Without one it is short and moves."""
        h = max(2, self._px(3))
        if part is None:
            short = self._px(32)
            half = short * (0.25 + 0.22 * wave)
            return self._shape((short, h), round(short / 2 - half, 1), round(short / 2 + half, 1), h / 2, under, c)
        done, count = part
        key = "plan", width, under, c, done, count, wave
        if key not in self.pictures:
            from tkinter import PhotoImage
            gap, picture = self._px(2), PhotoImage(master=self.window, width=width, height=h)
            one = (width - gap * (count - 1)) / count
            row = []
            for x in range(width):
                i = min(count - 1, int(x / (one + gap)))
                inside = x - i * (one + gap) < one
                tone = c if i < done else mix(mix(under, ink, 0.16), c, 0.25 + 0.6 * wave) if i == done else mix(under, ink, 0.16)
                row.append("#%02x%02x%02x" % (tone if inside else under))
            picture.put(" ".join(["{" + " ".join(row) + "}"] * h))
            self.pictures[key] = picture
        return self.pictures[key]

    def _short(self, text, font, width):
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _tint(self, c, dark):
        return c if dark else mix(c, (0, 0, 0), 0.35)

    def show(self, sessions, t):
        now = time.monotonic()
        if now - self.looked > 0.5:
            self.looked, free = now, self._look()
            if free != self.visible:
                self.window.deiconify() if free else self.window.withdraw()
                self.visible = free
                if not free:
                    self.pointed = None
                    self._explain()
        if self.visible:
            self._point()
            if len(self.pictures) > 300:      # they hold the pictures on screen too, so draw everything again
                self.pictures.clear()
                self.drawn = None
            found, more = cells(sessions, time.time(), self.place[2] / self.scale, self.words)
            text = [(c["session"]["number"], c["title"], c["line"], c["state"], progress(c["session"])) for c in found], more, self.pointed
            self.dark = sum(self.back) < 390
            if text != self.drawn:
                self._write(found, more)
                self.drawn = text
            self.cards = [(a, b, c) for (a, b, _), c in zip(self.cards, found)]
            for item, width, under, c, part, state, late in self.lines:
                wave = round((0.5 - 0.5 * math.cos(2 * math.pi * t / (HURRY if late else BREATH))) * 16) / 16 if state in ("working", "waiting") else 1
                self.canvas.itemconfigure(item, image=self._line(width, under, c, self.ink, part, wave))
            self._explain()
        self.window.update()
        front = self.user.GetForegroundWindow()
        if self.bring and (front == self.bring[0] or time.monotonic() > self.bring[1]):
            self.bring = None
        if self.bring:
            self.user.SetForegroundWindow(self.bring[0])
        elif front in (self.handle, self.panel_handle):      # tkinter takes the focus on a click. Whoever was typing gets it back.
            if self.before:
                self.user.SetForegroundWindow(self.before)
        elif front:      # nobody is in front for a moment while windows change
            self.before = front

    def _write(self, found, more):
        self.canvas.delete("all")
        self.lines, self.cards = [], []
        px, height, dark = self._px, self.place[3], self.dark
        self.ink = ink = (255, 255, 255) if dark else (0, 0, 0)
        text = lambda c: "#%02x%02x%02x" % c      # noqa: E731
        room = self.place[2]
        if more:
            room -= px(26)
            self.canvas.create_text(self.place[2], height // 2, anchor="e", font=self.bold, fill=text(mix(self.back, ink, 0.6)), text="+%d" % more)
        needs = [max(self.bold.measure(c["title"]), self.plain.measure(c["line"]), px(96)) + 2 * px(PAD) for c in found]
        widths = share([min(n, px(WIDE)) for n in needs], room - px(GAP) * (len(found) - 1))
        x, tall = 0, height - 2 * px(4)
        for i, (c, width) in enumerate(zip(found, widths)):
            state, tint, part = c["state"], self._tint(color(c["session"], self.colors), dark), progress(c["session"])
            loud, hot = state in ("waiting", "done"), 0.05 if self.pointed == i else 0
            if loud:
                fill, border = mix(self.back, tint, 0.2 + hot), mix(self.back, tint, 0.45 + hot)
            else:
                strength = 1 if state == "working" else 0.55
                fill, border = mix(self.back, ink, 0.075 * strength + hot), mix(self.back, ink, 0.11 * strength + hot)
            self.canvas.create_image(x, height // 2, anchor="w", image=self._shape((width, tall), 0, width, px(7), self.back, fill, border))
            space = width - 2 * px(PAD)
            title = mix(self.back, ink, 0.72 if state == "finished" else 1)
            line = mix(tint, ink, 0.15) if loud else mix(self.back, ink, 0.66 if state == "working" else 0.45)
            self.canvas.create_text(x + px(PAD), height // 2 - px(10), anchor="w", font=self.bold, fill=text(title), text=self._short(c["title"], self.bold, space))
            self.canvas.create_text(x + px(PAD), height // 2 + px(6), anchor="w", font=self.plain, fill=text(line), text=self._short(c["line"], self.plain, space))
            if state != "finished":
                if state == "done":
                    part = None
                item = self.canvas.create_image(x + width // 2, height // 2 + tall // 2 - px(1), anchor="s", image=self._line(space, fill, tint, ink, part, 1))
                self.lines.append((item, space, fill, tint, part, state, bool(c["session"].get("late"))))
            self.cards.append((x, x + width, c))
            x += width + px(GAP)

    # ------------------------------------------------------------ pointing and clicking
    def _at(self, x):
        return next((i for i, (a, b, _) in enumerate(self.cards) if x is not None and a <= x < b), None)

    def _point(self):
        """Which card the mouse is on. Asking Windows is more reliable than the events of a window that is never active."""
        spot, left, top, _, height = wintypes.POINT(), *self.place
        self.user.GetCursorPos(ctypes.byref(spot))
        over = top <= spot.y < top + height and self.user.WindowFromPoint(spot) in self.ours
        self.pointed = self._at(spot.x - left) if over and self.visible else None

    def _explain(self):
        """The panel above a card: the whole title, the status, the whole line and the plan."""
        if self.pointed is None or self.pointed >= len(self.cards):
            if self.panel_shows is not None:
                self.panel.withdraw()
                self.panel_shows = None
            return
        left, _, c = self.cards[self.pointed]
        s, words, px = c["session"], self.words, self._px
        line = s.get("line") if c["state"] != "working" else call(s, words)
        content = c["title"], NAMES.get(s["agent"], s["agent"]), c["status"], line, tuple(map(tuple, s.get("plan") or [])), bool(s.get("app") or s.get("window")), left
        if content == self.panel_shows:
            return
        self.panel_shows = content
        dark = self.dark
        back, ink = ((38, 40, 46), (255, 255, 255)) if dark else ((249, 249, 250), (0, 0, 0))
        text = lambda c, amount=1.0: "#%02x%02x%02x" % mix(back, c, amount)      # noqa: E731
        sheet, pad, width, y = self.sheet, px(14), px(PANEL), px(12)
        sheet.delete("all")
        sheet.configure(bg=text(back))
        tint = self._tint(color(s, self.colors), dark) if c["state"] != "finished" else mix(back, ink, 0.6)

        def write(words, font, fill, x=pad, after=3):
            nonlocal y
            item = sheet.create_text(x, y, anchor="nw", font=font, fill=fill, text=words, width=width - pad - x)
            y = sheet.bbox(item)[3] + px(after)
        write(content[0], self.bold, text(ink))
        write("%s: %s" % (content[1], content[2][:1].lower() + content[2][1:] if self.words is WORDS["en"] else content[2]), self.plain, "#%02x%02x%02x" % tint, after=8)
        if line:
            write(line, self.plain, text(ink, 0.88), after=8)
        for state, step in content[4]:
            sign, amount = {"completed": ("✓", 0.5), "in_progress": ("›", 1.0)}.get(state, ("·", 0.62))
            sheet.create_text(pad + px(4), y, anchor="n", font=self.bold, text=sign, fill="#%02x%02x%02x" % tint if state == "in_progress" else text(ink, amount))
            write(step, self.plain, text(ink, amount), x=pad + px(16), after=2)
        if content[4]:
            y += px(6)
        if content[5]:
            write(words["click"], self.plain, text(ink, 0.5), after=0)
        y += px(12)
        x = min(self.place[0] + left, self.window.winfo_screenwidth() - width - px(8))
        self.panel.geometry("%dx%d+%d+%d" % (width, y, max(px(8), x), self.place[1] - y - px(8)))
        self.panel.deiconify()
        try:      # the round corners of Windows 11
            ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(wintypes.HWND(self.panel_handle), 33, ctypes.byref(ctypes.c_int(2)), 4)
        except OSError:
            pass

    def _click(self, x):
        i = self._at(x)
        if i is None:
            return
        session = self.cards[i][2]["session"]
        if session.get("app"):
            os.startfile("claude://code/continue?session=" + session["app"])
        elif session.get("window"):
            self._bring_forward(session["window"])

    def _bring_forward(self, processes):
        """Shows the window, for example the terminal, of the nearest process that has one."""
        windows, kind = {}, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def look(handle, _):
            owner = wintypes.DWORD()
            self.user.GetWindowThreadProcessId(handle, ctypes.byref(owner))
            if owner.value in processes and self.user.IsWindowVisible(handle) and self.user.GetWindowTextLengthW(handle):
                windows.setdefault(owner.value, handle)
            return True
        self.user.EnumWindows(kind(look), 0)
        handle = next((windows[p] for p in processes if p in windows), None)
        if handle:
            if self.user.IsIconic(handle):
                self.user.ShowWindow(handle, 9)
            self.before, self.bring = handle, (handle, time.monotonic() + 0.6)      # show() tries again until it is in front
            self.user.SetForegroundWindow(handle)

    def rest(self):
        if self.window:
            self.window.withdraw()
            self.panel.withdraw()
            self.window.update()
            self.visible = False

    def close(self):
        if self.window:
            for handle, old, _ in self.answers:
                self.user.SetWindowLongPtrW(handle, -4, old)
            self.window.destroy()
        self.window = None
