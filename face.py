"""The little circle that shows Jarvis is on. Jarvis starts this and closes it.

Reads one mood per line from Jarvis: awake, heard, talking, asleep, deaf.
Writes "click" when clicked and "end" when End Jarvis is chosen. Closes when Jarvis goes away.
"""
import ctypes
import json
import math
import queue
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageDraw, ImageTk

SAVED = Path(__file__).resolve().parent / "face.json"
SIZE, ABOVE = 40, 17                 # the circle, and the room above it for the Z's, in art pixels
CLEAR = (255, 0, 254)                # this color becomes see-through
INK, NAVY, SHINE, BRASS, CREAM = (18, 20, 34), (52, 70, 122), (92, 116, 178), (214, 160, 62), (240, 228, 200)
AMBER, WHITE, RED = (255, 196, 70), (250, 250, 250), (150, 40, 44)
RINGS = {"awake": (24, 92, 48), "heard": (255, 226, 92), "talking": (190, 255, 170), "asleep": (30, 52, 66),
         "deaf": (90, 90, 90)}
Z = ("11111", "00010", "00100", "01000", "11111"), ("111", "010", "111")


def backdrop(mood):
    """The green disc with a ring that shows the mood."""
    im = Image.new("RGB", (SIZE, SIZE), CLEAR)
    d = ImageDraw.Draw(im)
    low = mood == "asleep"
    for inset, color in ((0, INK), (1, RINGS[mood]), (3, (26, 96, 62) if low else (52, 168, 78)),
                         (7, (30, 110, 70) if low else (74, 196, 96))):
        d.ellipse((inset, inset, SIZE - 1 - inset, SIZE - 1 - inset), fill=color)
    return im


def head(eyes="open", mouth=False, lamp=False):
    """The robot butler: 26 wide, 25 high."""
    im = Image.new("RGBA", (26, 25), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((11, 0, 14, 3), fill=INK)                          # antenna and its lamp
    d.rectangle((12, 1, 13, 2), fill=(255, 250, 170) if lamp else RED)
    d.rectangle((12, 4, 13, 5), fill=BRASS)
    for x in (0, 23):                                              # bolts for ears
        d.rectangle((x, 11, x + 2, 17), fill=INK)
        d.rectangle((x + (x == 0), 12, x + 1, 16), fill=BRASS)
    d.rounded_rectangle((2, 5, 23, 24), 4, fill=NAVY, outline=INK)
    d.line((6, 6, 19, 6), fill=SHINE)
    d.rounded_rectangle((4, 9, 21, 22), 2, fill=CREAM, outline=INK)
    for x, slope in ((6, 1), (14, -1)):
        if eyes == "open":
            d.rectangle((x, 12, x + 5, 15), fill=INK)
            d.rectangle((x + 1, 13, x + 4, 15), fill=AMBER)
            d.rectangle((x + 2, 13, x + 3, 14), fill=INK)
            d.line((x, 11 if slope < 0 else 10, x + 5, 10 if slope < 0 else 11), fill=INK)   # unimpressed brows
        else:
            d.point([(x, 14), (x + 5, 14)], fill=INK)
            d.line((x + 1, 15, x + 4, 15), fill=INK)
    if mouth:
        d.rectangle((10, 19, 15, 21), fill=INK)
        d.rectangle((11, 20, 14, 20), fill=RED)
    d.line((8, 18, 17, 18), fill=WHITE)                            # moustache
    d.line((7, 17, 11, 17), fill=WHITE)
    d.line((14, 17, 18, 17), fill=WHITE)
    d.point([(6, 16), (19, 16)], fill=WHITE)
    d.line((8, 19, 17, 19), fill=(178, 170, 160)) if not mouth else None
    return im


def picture(mood, t, scale):
    """One frame, t seconds in."""
    asleep, deaf = mood == "asleep", mood == "deaf"
    im = Image.new("RGB", (SIZE * scale, (SIZE + ABOVE) * scale), CLEAR)
    disc = backdrop(mood).resize((SIZE * scale,) * 2, Image.NEAREST)
    mask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(mask).ellipse((3, 3, SIZE - 4, SIZE - 4), fill=255)
    speed, bob, sway = {"asleep": (0.25, 1.0, 0), "talking": (1.9, 1.8, 0.7), "deaf": (0, 0, 0)}.get(mood, (1.1, 2.0, 1.0))
    turn = 2 * math.pi * speed * t
    # A fighter's idle: sinks quickly, rises slowly, and leans side to side half as often.
    down = (math.sin(turn + 0.5 * math.sin(turn)) + 1) / 2 * 2 * bob
    x = round((7 + sway * math.sin(turn / 2)) * scale)
    y = round((6 + down - bob / 2) * scale)
    face = head("closed" if asleep or (not deaf and t % 4.3 < 0.14) else "open",
                mouth=mood == "talking" and int(t * 7) % 2 == 0, lamp=mood in ("heard", "talking"))
    layer = Image.new("RGBA", disc.size, (0, 0, 0, 0))
    layer.paste(face.resize((26 * scale, 25 * scale), Image.NEAREST), (x, y))
    layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", disc.size, 0), mask.resize(disc.size, Image.NEAREST)))
    disc.paste(layer, (0, 0), layer)
    if deaf:
        gray = disc.convert("L").convert("RGB")
        edge = Image.new("L", (SIZE, SIZE), 0)
        ImageDraw.Draw(edge).ellipse((0, 0, SIZE - 1, SIZE - 1), fill=255)
        disc.paste(gray, (0, 0), edge.resize(disc.size, Image.NEAREST))
    im.paste(disc, (0, ABOVE * scale))
    if asleep:
        d = ImageDraw.Draw(im)
        for n in range(3):                                         # Z's drift up, one after another
            p = (t / 3.6 + n / 3) % 1
            shape = Z[1] if p < 0.4 else Z[0]
            zx = 22 + 9 * p + 1.5 * math.sin(p * 9)
            zy = (ABOVE + 3) * (1 - p) - 1
            for r, row in enumerate(shape):
                for c, on in enumerate(row):
                    if on == "1":
                        a, b = round((zx + c) * scale), round((zy + r) * scale)
                        d.rectangle((a - 1, b - 1, a + scale, b + scale), fill=INK)
            for r, row in enumerate(shape):
                for c, on in enumerate(row):
                    if on == "1":
                        a, b = round((zx + c) * scale), round((zy + r) * scale)
                        d.rectangle((a, b, a + scale - 1, b + scale - 1), fill=WHITE)
    return im


def tell(word):
    try:
        print(word, flush=True)
    except OSError:
        pass


class Circle:
    def __init__(self):
        self.user = ctypes.WinDLL("user32")
        self.kernel = ctypes.WinDLL("kernel32")
        self.kernel.CreateEventW.restype = self.user.GetParent.restype = ctypes.c_void_p
        self.user.MonitorFromPoint.restype = self.user.GetForegroundWindow.restype = ctypes.c_void_p
        self.front = self.user.GetForegroundWindow()       # what the user is typing in
        self.call = ctypes.c_void_p(self.kernel.CreateEventW(None, False, False, "HeyJarvisShow"))
        self.root = r = tk.Tk()
        r.withdraw()
        r.title("Jarvis circle")
        r.overrideredirect(True)
        r.attributes("-topmost", True, "-transparentcolor", "#%02x%02x%02x" % CLEAR)
        self.scale = max(2, round(3 * r.winfo_fpixels("1i") / 96))
        self.w, self.h = SIZE * self.scale, (SIZE + ABOVE) * self.scale
        self.label = tk.Label(r, bd=0, highlightthickness=0, bg="#%02x%02x%02x" % CLEAR)
        self.label.pack()
        self.mood, self.since, self.hidden, self.in_menu, self.grab = "awake", time.time(), False, False, None
        self.lines = queue.Queue()
        self.menu = tk.Menu(r, tearoff=0)
        self.menu.add_command(label="Hide", command=self.hide)
        self.menu.add_command(label="End Jarvis", command=lambda: tell("end"))
        self.label.bind("<ButtonPress-1>", self.press)
        self.label.bind("<B1-Motion>", self.drag)
        self.label.bind("<ButtonRelease-1>", self.release)
        self.label.bind("<ButtonRelease-3>", self.open_menu)
        x, y = self.start_place()
        r.geometry(f"{self.w}x{self.h}+{x}+{y}")
        r.update_idletasks()
        self.window = ctypes.c_void_p(self.user.GetParent(r.winfo_id()) or r.winfo_id())
        style = self.user.GetWindowLongW(self.window, -20)
        self.user.SetWindowLongW(self.window, -20, style | 0x08000000 | 0x80)   # never take the keyboard; no taskbar button
        self.tick()
        self.appear()
        self.stay_on_top()
        threading.Thread(target=self.listen, daemon=True).start()

    def appear(self):
        self.return_keyboard()
        self.root.deiconify()
        self.root.update_idletasks()
        self.return_keyboard()

    def return_keyboard(self):
        """Windows sometimes hands us the keyboard, even a moment late. Give it back to what the user was typing in."""
        now = self.user.GetForegroundWindow()
        if now != self.window.value:
            self.front = now or self.front
        elif self.front and not self.in_menu:
            self.user.SetForegroundWindow(ctypes.c_void_p(self.front))

    def start_place(self):
        """Where it was last time, if that is still on a screen; otherwise the bottom right corner."""
        try:
            p = json.loads(SAVED.read_text(encoding="utf-8"))
            x, y = int(p["x"]), int(p["y"])
            middle = wintypes.POINT(x + self.w // 2, y + self.h - self.w // 2)
            if self.user.MonitorFromPoint(middle, 0):
                return x, y
        except (OSError, ValueError, KeyError, TypeError):
            pass
        area = wintypes.RECT()
        self.user.SystemParametersInfoW(48, 0, ctypes.byref(area), 0)
        return area.right - self.w - 24, area.bottom - self.h - 24

    def listen(self):
        for line in sys.stdin:
            self.lines.put(line.strip())
        self.lines.put("quit")              # Jarvis is gone, so the circle must go too

    def tick(self):
        while not self.lines.empty():
            word = self.lines.get()
            if word == "quit":
                return self.root.destroy()
            if word in RINGS and word != self.mood:
                self.mood, self.since = word, time.time()
        self.return_keyboard()
        if self.kernel.WaitForSingleObject(self.call, 0) == 0:     # the desktop icon was opened again
            self.show()
        if not self.hidden:
            self.image = ImageTk.PhotoImage(picture(self.mood, time.time() - self.since + 0.2, self.scale))
            self.label.configure(image=self.image)
        self.root.after(200 if self.hidden else 100 if self.mood in ("asleep", "deaf") else 60, self.tick)

    def stay_on_top(self):
        if not self.hidden and not self.in_menu:
            self.user.SetWindowPos(self.window, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x13)    # same place and size, no focus
        self.root.after(1000, self.stay_on_top)

    def press(self, e):
        self.grab = [e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y(), False]

    def drag(self, e):
        if self.grab:
            dx, dy = e.x_root - self.grab[0], e.y_root - self.grab[1]
            self.grab[4] = self.grab[4] or abs(dx) + abs(dy) > 5
            if self.grab[4]:
                self.root.geometry(f"+{self.grab[2] + dx}+{self.grab[3] + dy}")

    def release(self, e):
        grab, self.grab = self.grab, None
        if not grab:
            return
        if not grab[4]:
            return tell("click")
        self.root.update_idletasks()
        try:
            SAVED.write_text(json.dumps({"x": self.root.winfo_x(), "y": self.root.winfo_y()}), encoding="utf-8")
        except OSError:
            pass

    def open_menu(self, e):
        self.in_menu = True
        self.user.SetForegroundWindow(self.window)                 # or clicking elsewhere would not close the menu
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()
            self.in_menu = False

    def hide(self):
        self.hidden = True
        self.root.withdraw()

    def show(self):
        self.hidden = False
        self.appear()


if __name__ == "__main__":
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        pass
    Circle().root.mainloop()
