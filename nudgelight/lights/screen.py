"""A thin strip of light along the top edge of the screen, for macOS and Linux without RGB lights."""
from ..states import light

HEIGHT = 5


class Screen:
    name = "Strip on the screen"

    def __init__(self, colors):
        self.colors, self.window = colors, None

    def connect(self):
        try:
            import tkinter
            self.window = w = tkinter.Tk()
        except Exception:      # no tkinter, or no screen
            return False
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.geometry("%dx%d+0+0" % (w.winfo_screenwidth(), HEIGHT))
        self.shown = False
        return True

    def show(self, sessions, t):
        if not self.shown:
            self.window.deiconify()
            self.shown = True
        self.window.configure(bg="#%02x%02x%02x" % light(sessions, t, self.colors))
        self.window.update()

    def rest(self):
        self.window.withdraw()
        self.window.update()
        self.shown = False

    def close(self):
        if self.window:
            self.window.destroy()
        self.window = None
