"""Draws docs/hero.svg, the moving picture at the top of the README. The colors are the ones the program uses."""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from nudgelight.states import BREATH, COLORS, LOWEST  # noqa: E402

LENGTH = 18.0
A, B, C, ASK, DONE, MANY = (0, 2.2), (2.2, 4.4), (4.4, 6.8), (6.8, 11), (11, 13.4), (13.4, 18)
BLUE, PINK, ORANGE, GREEN = COLORS["claude"], COLORS["codex"], COLORS["waiting"], COLORS["done"]
W, H = 1200, 706
styles, count = [], 0


def pulse(spans, breathing=False, low=LOWEST, rest=0):
    """A CSS class that is visible during `spans`, and the class for people who want no motion."""
    global count
    count += 1
    points, fade = [], 0.22
    for a, b in spans:
        t = a
        while t < b + 1e-6:
            level = low + (1 - low) * (0.5 - 0.5 * math.cos(2 * math.pi * (t + 0.9) / BREATH)) if breathing else 1
            edge = min(1, (t - a) / fade if a > 0 else 1, (b - t) / fade if b < LENGTH else 1)
            points.append((t, max(0, edge) * level))
            t = min(b, t + (fade if t - a < fade or b - t <= 2 * fade else 0.35)) if t < b else b + 1
    points = sorted(set([(0, points[0][1] if points[0][0] == 0 else 0)] + points + [(LENGTH, points[-1][1] if points[-1][0] >= LENGTH - 1e-6 else 0)]))
    frames = "".join("%.2f%%{opacity:%.2f}" % (100 * t / LENGTH, v) for t, v in points)
    styles.append("@keyframes a%d{%s}.a%d{opacity:%s;animation:a%d %gs linear infinite}" % (count, frames, count, rest, count, LENGTH))
    return "a%d" % count


def text(x, y, words, size, fill="#fff", weight=400, anchor="start", extra=""):
    return '<text x="%g" y="%g" font-size="%g" fill="%s" font-weight="%d" text-anchor="%s"%s>%s</text>' % (x, y, size, fill, weight, anchor, extra, words)


# ---------------------------------------------------------------- keyboard
UNIT, LEFT, TOP = 52.4, 94, 334
ROWS = [
    [("esc", 1), (None, 1)] + [("F%d" % i, 1) for i in range(1, 5)] + [(None, .5)] + [("F%d" % i, 1) for i in range(5, 9)] + [(None, .5)] + [("F%d" % i, 1) for i in range(9, 13)],
    [("`", 1)] + [(c, 1) for c in "1234567890-="] + [("", 2), (None, .4)] + [(c, 1) for c in ("num", "/", "*", "-")],
    [("", 1.5)] + [(c, 1) for c in "QWERTYUIOP[]"] + [("\\", 1.5), (None, .4)] + [("n7", 1), ("n8", 1), ("n9", 1), ("+", 1)],
    [("", 1.75)] + [(c, 1) for c in "ASDFGHJKL;'"] + [("", 2.25), (None, .4)] + [("n4", 1), ("n5", 1), ("n6", 1), ("", 1)],
    [("", 2.25)] + [(c, 1) for c in "ZXCVBNM,./"] + [("", 2.75), (None, .4)] + [("n1", 1), ("n2", 1), ("n3", 1), ("", 1)],
    [("", 1.25), ("", 1.25), ("", 1.25), ("", 6.25), ("", 1.25), ("", 1.25), ("", 1.25), ("", 1.25), (None, .4), ("0", 2), (".", 1), ("", 1)],
]


def key(x, y, w):
    h = UNIT - 5
    return "M%g %gh%ga7 7 0 0 1 7 7v%ga7 7 0 0 1 -7 7h%ga7 7 0 0 1 -7 -7v%ga7 7 0 0 1 7 -7z" % (x + 7, y, w - 14, h - 14, -(w - 14), -(h - 14))


shapes, numbers, letters = [], {1: [], 2: [], 3: []}, []
for j, line in enumerate(ROWS):
    x = 0
    for label, width in line:
        if label is not None:
            left, top, wide = LEFT + x * UNIT, TOP + j * UNIT, width * UNIT - 5
            shape, digit = key(left, top, wide), label[1:] if len(label) == 2 and label[0] == "n" else label if j == 1 else ""
            if digit in ("1", "2", "3"):
                numbers[int(digit)].append(shape)
            shapes.append(shape)
            name = label[1:] if len(label) == 2 and label[0] == "n" else label
            if name:
                letters.append(text(left + wide / 2, top + UNIT / 2 + 2.5, name.replace("&", "&amp;").replace("<", "&lt;"), 15 if len(name) < 3 else 12.5, "#e9eefb", 500, "middle"))
        x += width
others = [s for s in shapes if not any(s in n for n in numbers.values())]


def lit(paths, tone, spans, breathing=True, rest=0):
    return '<g class="%s"><path d="%s" fill="%s" fill-opacity=".5"/><path d="%s" fill="none" stroke="%s" stroke-width="2"/></g>' % (
        pulse(spans, breathing, rest=rest), "".join(paths), tone, "".join(paths), tone)


def halo(name, tone, spans, breathing=True, rest=0):
    return ('<radialGradient id="%s"><stop offset="0" stop-color="%s" stop-opacity=".42"/><stop offset="1" stop-color="%s" stop-opacity="0"/></radialGradient>' % (name, tone, tone),
            '<ellipse class="%s" cx="600" cy="500" rx="700" ry="350" fill="url(#%s)"/>' % (pulse(spans, breathing, 0.55, rest), name))


working = [(A[0], C[1])]
halos = [halo("g1", BLUE, working), halo("g2", ORANGE, [ASK]), halo("g3", GREEN, [DONE]), halo("g4", "#c9d4ee", [MANY], False, 1)]
keys = [lit(shapes, BLUE, working), lit(shapes, ORANGE, [ASK]), lit(shapes, GREEN, [DONE]), lit(others, "#aeb9d2", [MANY], False, 1),
        lit(numbers[1], BLUE, [MANY], rest=1), lit(numbers[2], PINK, [MANY], rest=1), lit(numbers[3], ORANGE, [MANY], rest=1)]


# ---------------------------------------------------------------- taskbar
def card(x, title, line, tone, spans, done=None, loud=False, width=306, rest=0):
    y, parts = 222, []
    parts.append('<rect x="%g" y="%g" width="%g" height="60" rx="11" fill="%s" fill-opacity="%s" stroke="%s" stroke-opacity="%s"/>' % (
        x, y, width, tone if loud else "#fff", ".22" if loud else ".075", tone if loud else "#fff", ".5" if loud else ".13"))
    parts.append(text(x + 17, y + 24, title, 17.5, "#fff", 600))
    parts.append(text(x + 17, y + 45, line, 16, tone if loud else "#b9c2d4", 400))
    if done is None:
        parts.append('<rect x="%g" y="%g" width="44" height="4" rx="2" fill="%s"/>' % (x + width / 2 - 22, y + 53, tone))
    else:
        one = (width - 34 - 9) / 4
        for i in range(4):
            parts.append('<rect x="%g" y="%g" width="%g" height="4" rx="1" fill="%s" fill-opacity="%s"%s/>' % (
                x + 17 + i * (one + 3), y + 53, one, tone if i <= done else "#fff", "1" if i <= done else ".16", ' class="%s"' % pulse([(0, LENGTH)], True, 0.25, 1) if i == done else ""))
    return '<g class="%s">%s</g>' % (pulse(spans, rest=rest), "".join(parts))


X1, X2, X3, TITLE = 94, 412, 730, "Fix the login page"
cards = [card(X1, TITLE, "Reads login.py", BLUE, [A], 0), card(X1, TITLE, "Repairs the form", BLUE, [B], 1), card(X1, TITLE, "Runs the tests", BLUE, [C], 2),
         card(X1, TITLE, "Update the old links too?", ORANGE, [ASK], loud=True), card(X1, TITLE, "All 24 tests pass.", GREEN, [DONE], loud=True),
         card(X1, TITLE, "Writes the notes", BLUE, [MANY], 3, rest=1), card(X2, "Shop texts", "Translates the size table", PINK, [MANY], rest=1),
         card(X3, "New logo", "Round or square?", ORANGE, [MANY], loud=True, rest=1)]

# ---------------------------------------------------------------- words
says = [("Claude is working.", BLUE, working, 0), ("Claude needs you.", ORANGE, [ASK], 0), ("Done.", GREEN, [DONE], 0), ("Three agents, one needs you.", "#fff", [MANY], 1)]
words = ['<g class="%s">%s</g>' % (pulse(spans, rest=rest), text(1106, 104, line, 31, tone, 600, "end")) for line, tone, spans, rest in says]

svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" role="img" aria-labelledby="t d" font-family="'Segoe UI Variable Display','Segoe UI',system-ui,-apple-system,'Helvetica Neue',sans-serif">
<title id="t">Nudgelight</title>
<desc id="d">A keyboard and a taskbar. While Claude works, the keyboard is blue and a card names each step. When Claude has a question, both turn orange and the card shows the question. When it is done, both turn green. With three agents, the keys 1, 2 and 3 have their own colors.</desc>
<style>%s
@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>
<defs>%s<clipPath id="c"><rect width="%d" height="%d" rx="22"/></clipPath></defs>
<g clip-path="url(#c)"><rect width="%d" height="%d" fill="#0b0e15"/>
%s
%s%s
%s
<rect y="208" width="%d" height="88" fill="#1a2030"/><rect y="208" width="%d" height="1" fill="#fff" fill-opacity=".08"/>
%s
%s%s
<path d="%s" fill="#161b27"/>
%s
%s</g></svg>
'''
out = svg % (W, H, "\n".join(styles), "".join(g for g, _ in halos), W, H, W, H, "".join(e for _, e in halos),
             text(94, 104, "Nudgelight", 50, "#fff", 700), text(94, 146, "Your keyboard shows what your AI agents are doing.", 22, "#a9b3c8"), "".join(words), W, W,
             "".join(cards), text(1106, 247, "09:41", 16, "#dfe5f1", 400, "end"), text(1106, 269, "Friday", 16, "#dfe5f1", 400, "end"), "".join(shapes), "".join(keys), "".join(letters))
file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hero.svg")
with open(file, "w", encoding="utf-8", newline="\n") as f:
    f.write(out)
print(file, len(out) // 1024, "KB")
