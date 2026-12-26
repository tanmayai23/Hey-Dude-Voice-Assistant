"""The listening box: a small window that floats over every app and never takes the keyboard focus.

It runs in its own thread, which also owns the global keyboard shortcut. Other threads only call
open, show, close, set_typing, follow, watch_level and set_shortcut.
"""
import ctypes
import math
import queue
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")

WIDTH = 480          # all sizes are in pixels at 100% display scaling
MARGIN = 26          # room for the shadow
ORB = 54
LINE = 25
MAX_LINES = 4
WM_WAKE = 0x8001     # something is waiting in _jobs
HOTKEY_ID = 1
SPARE_SHORTCUTS = ("Ctrl+Alt+D", "Ctrl+Alt+J", "Ctrl+Alt+H", "Alt+Shift+D")  # tried when the chosen one is taken

_jobs = queue.Queue()
_box = None          # the Box, once its thread is ready
_open = False
_typing = False
_level = 0.0         # microphone level, 0 to 1


# ---------- For the rest of the app ----------

def start(on_shortcut, on_close, on_answer):
    threading.Thread(target=_run, args=(on_shortcut, on_close, on_answer), daemon=True).start()


def is_open():
    return _open


def is_typing():
    return _typing


def open():
    global _open, _typing
    _open, _typing = True, False
    show("listen")


def close(after=0.0):
    """Hide the box after some seconds; None gives time to read what it shows."""
    global _open, _typing
    _open = _typing = False
    _do(lambda box: box.hide(after))


def show(state, text=""):
    """state: listen, think, reply or ask."""
    if _open:
        _do(lambda box: box.show(state, text))


def set_typing(on):
    """Switch between doing what you say and typing it."""
    global _typing
    _typing = on and _open
    show("listen")


def follow(function, *args):
    """Mirror what the main window is told, while the box is open."""
    if not _open:
        return
    if function == "setListening":
        show("listen")
    elif function == "receiveRecognitionResult":
        show("think", args[0])
    elif function == "showActivity":
        show("work", args[0])
    elif function in ("showGeminiResponse", "showConfirm"):
        show("reply" if function == "showGeminiResponse" else "ask", args[0])
    elif function == "hideConfirm":
        show("think")
    elif function == "closeSiriWave":
        close(after=None)


def watch_level(source):
    """Measure loudness as the microphone is read, to move the orb."""
    import audioop
    read = source.stream.read

    def measured(size):
        global _level
        data = read(size)
        loud = min(1.0, audioop.rms(data, source.SAMPLE_WIDTH) / 5000)
        _level = max(loud, _level * 0.75)
        return data
    source.stream.read = measured


def set_shortcut(keys):
    """Use another shortcut now. Returns an error message, or "" if it worked."""
    if not parse_shortcut(keys):
        return "Use two of Ctrl, Alt and Shift with a letter, a number, Space or F1 to F12. For example Ctrl+Alt+D."
    if not _box:
        return "The listening box is not running. Restart the app and try again."
    done, result = threading.Event(), []

    def change(box):
        result.append(box.register(keys))
        done.set()
    _do(change)
    done.wait(3)
    return "" if result and result[0] else f"Another app already uses {keys}. Try a different one."


def parse_shortcut(keys):
    """"Ctrl+Alt+D" -> (modifier bits, key code), or None if it is not usable."""
    *mods, key = [part.strip().upper() for part in str(keys or "").split("+")]
    bits = {"ALT": 1, "CTRL": 2, "SHIFT": 4}
    if any(m not in bits for m in mods) or len(set(mods)) < 2:  # Ctrl+C and the like must keep working
        return None
    if len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key)
    elif key == "SPACE":
        code = 0x20
    elif key[:1] == "F" and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        code = 0x6F + int(key[1:])
    else:
        return None
    return sum(bits[m] for m in set(mods)), code


def _do(job):
    if _box:
        _jobs.put(job)
        user32.PostMessageW(_box.hwnd, WM_WAKE, 0, 0)


# ---------- Drawing ----------

class Painter:
    def __init__(self, scale):
        import numpy as np
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
        self.np, self.Image, self.ImageDraw, self.ImageFilter, self.ImageFont = np, Image, ImageDraw, ImageFilter, ImageFont
        self.scale = scale
        self.fonts = {}
        size = self.px(ORB)
        axis = (np.arange(size) + 0.5) / size * 2 - 1
        self.x, self.y = np.meshgrid(axis, axis)
        self.r = np.sqrt(self.x ** 2 + self.y ** 2)

    def px(self, value):
        return round(value * self.scale)

    def font(self, size, name="segoeui.ttf"):
        key = (size, name)
        if key not in self.fonts:
            for candidate in (name, "segmdl2.ttf" if name == "SegoeIcons.ttf" else "segoeui.ttf"):
                try:
                    self.fonts[key] = self.ImageFont.truetype(candidate, self.px(size))
                    break
                except OSError:
                    continue
        return self.fonts[key]

    def text_font(self, text, size, bold=False):
        hindi = any("\u0900" <= c <= "\u097f" for c in text)
        return self.font(size, "Nirmala.ttc" if hindi else "seguisb.ttf" if bold else "segoeui.ttf")

    def wrap(self, text, font, width, most):
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if font.getlength(trial) <= width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        lines.append(line)
        if len(lines) > most:
            lines = lines[:most]
            lines[-1] = lines[-1].rstrip(" .,") + "…"
        return lines

    def panel(self, state, label, text, typing):
        """Everything except the orb. Returns the image and the clickable areas."""
        px, width = self.px, WIDTH
        font = self.text_font(text, 17, bold=True)
        lines = self.wrap(text, font, px(width - 92 - 88), 12 if state == "ask" else MAX_LINES)  # show all of what you agree to
        height = max(92, 46 + LINE * len(lines) + 18) + (50 if state == "ask" else 0)
        full = (px(width + 2 * MARGIN), px(height + 2 * MARGIN))
        box = (px(MARGIN), px(MARGIN), px(MARGIN + width), px(MARGIN + height))

        shadow = self.Image.new("L", full, 0)
        self.ImageDraw.Draw(shadow).rounded_rectangle((box[0], box[1] + px(6), box[2], box[3] + px(6)), px(26), fill=150)
        image = self.Image.new("RGBA", full, (0, 0, 0, 0))
        image.putalpha(shadow.filter(self.ImageFilter.GaussianBlur(px(10))))
        big = self.Image.new("L", (full[0] * 3, full[1] * 3), 0)  # drawn large, then shrunk, for smooth corners
        self.ImageDraw.Draw(big).rounded_rectangle([v * 3 for v in box], px(26) * 3, fill=255)
        mask = big.resize(full, self.Image.LANCZOS)
        image.paste((74, 70, 84, 255), (0, 0), mask)
        big.paste(0, (0, 0, *big.size))
        self.ImageDraw.Draw(big).rounded_rectangle([box[0] * 3 + 4, box[1] * 3 + 4, box[2] * 3 - 4, box[3] * 3 - 4], px(26) * 3 - 4, fill=255)
        image.paste((20, 19, 26, 255), (0, 0), big.resize(full, self.Image.LANCZOS))

        draw = self.ImageDraw.Draw(image)

        def at(x, y):
            return px(MARGIN + x), px(MARGIN + y)
        draw.rounded_rectangle((*at(width / 2 - 18, 7), *at(width / 2 + 18, 11)), px(2), fill=(92, 88, 104, 255))
        small = self.text_font(label, 13)
        while small.getlength(label) > px(width - 92 - 96):
            label = label.rstrip("…”")[:-1].rstrip() + "…”"
        draw.text(at(92, 20), label, font=small, fill=(168, 164, 182, 255))
        for i, line in enumerate(lines):
            draw.text(at(92, 40 + LINE * i), line, font=font, fill=(255, 255, 255, 255))

        areas = {}

        def button(name, x, y, w, h, fill):
            layer = self.Image.new("L", (px(w) * 3, px(h) * 3), 0)
            self.ImageDraw.Draw(layer).rounded_rectangle((0, 0, px(w) * 3 - 1, px(h) * 3 - 1), px(h) * 3 // 2, fill=255)
            image.paste(fill, at(x, y), layer.resize((px(w), px(h)), self.Image.LANCZOS))
            areas[name] = (*at(x, y), *at(x + w, y + h))
            return at(x + w / 2, y + h / 2)
        icons = "SegoeIcons.ttf"
        spot = button("typing", width - 84, 22, 32, 32, (255, 51, 85, 255) if typing else (44, 42, 54, 255))
        draw.text(spot, "\ue765", font=self.font(15, icons), fill=(255, 255, 255, 255), anchor="mm")
        spot = button("close", width - 46, 22, 32, 32, (44, 42, 54, 255))
        draw.text(spot, "\ue711", font=self.font(12, icons), fill=(210, 207, 220, 255), anchor="mm")
        if state == "ask":
            y = height - 52
            for name, words, x, fill in (("no", "No", 92, (52, 50, 64, 255)), ("yes", "Yes", 190, (255, 51, 85, 255))):
                spot = button(name, x, y, 88, 36, fill)
                draw.text(spot, words, font=self.font(15, "seguisb.ttf"), fill=(255, 255, 255, 255), anchor="mm")
        return image, areas

    def orb(self, t, level, busy):
        """The same red, gold and blue ball as the main screen."""
        np, x, y, r = self.np, self.x, self.y, self.r
        radius = 0.74 + 0.05 * math.sin(t * 2) + 0.2 * level
        warp = np.sin(x * 2.3 + t * 1.1) + np.sin(y * 2.7 - t * 0.9 + x * 1.4)
        a = 0.5 + 0.5 * np.sin(warp * 1.5 + x * 1.8 + t * 0.7)
        b = 0.5 + 0.5 * np.sin(warp * 1.2 - y * 2.2 - t * 0.8 + 2)
        red, gold, blue = (np.array(c, dtype=float) for c in ((255, 45, 79), (255, 165, 62), (72, 84, 255)))
        colour = red * (1 - a[..., None]) + blue * a[..., None]
        colour = colour * (1 - 0.8 * b[..., None] ** 3) + gold * 0.8 * b[..., None] ** 3
        depth = np.sqrt(np.clip(1 - (r / radius) ** 2, 0, 1))
        shine = np.exp(-((x + 0.25) ** 2 + (y + 0.32) ** 2) * 14) * 110
        rim = (1 - depth) ** 3 * 70
        colour = colour * (0.62 + 0.5 * depth)[..., None] + (shine + rim)[..., None]
        size = self.px(ORB)
        alpha = np.clip((radius - r) * size / 2 + 0.5, 0, 1)
        glow = np.exp(-np.clip(r - radius, 0, None) * 9) * np.clip((1 - r) * 6, 0, 1) * (0.35 + 0.4 * level + 0.2 * busy)
        alpha = np.maximum(alpha, glow)
        out = np.dstack([np.clip(colour, 0, 255), alpha * 255]).astype("uint8")
        return self.Image.fromarray(out, "RGBA")


# ---------- The window ----------

class _Blend(ctypes.Structure):
    _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]


class _BitmapInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD),
                ("bits", wintypes.WORD), ("compression", wintypes.DWORD), ("image", wintypes.DWORD), ("xppm", wintypes.LONG),
                ("yppm", wintypes.LONG), ("used", wintypes.DWORD), ("important", wintypes.DWORD), ("colours", wintypes.DWORD * 3)]


def _types(function, result, *args):
    function.restype, function.argtypes = result, args


H = ctypes.c_void_p
_types(user32.PostMessageW, wintypes.BOOL, H, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t)
_types(user32.GetDC, H, H)
_types(user32.ReleaseDC, ctypes.c_int, H, H)
_types(user32.UpdateLayeredWindow, wintypes.BOOL, H, H, H, H, H, H, wintypes.DWORD, H, wintypes.DWORD)
_types(user32.SetTimer, ctypes.c_size_t, H, ctypes.c_size_t, wintypes.UINT, H)
_types(user32.KillTimer, wintypes.BOOL, H, ctypes.c_size_t)
_types(user32.RegisterHotKey, wintypes.BOOL, H, ctypes.c_int, wintypes.UINT, wintypes.UINT)
_types(user32.UnregisterHotKey, wintypes.BOOL, H, ctypes.c_int)
_types(gdi32.CreateCompatibleDC, H, H)
_types(gdi32.CreateDIBSection, H, H, H, wintypes.UINT, H, H, wintypes.DWORD)
_types(gdi32.SelectObject, H, H, H)
_types(gdi32.DeleteObject, wintypes.BOOL, H)
_types(gdi32.DeleteDC, wintypes.BOOL, H)


class Box:
    def __init__(self, on_shortcut, on_close, on_answer):
        import win32api
        import win32con as c
        import win32gui
        self.gui, self.api, self.c = win32gui, win32api, c
        self.callbacks = {"shortcut": on_shortcut, "close": on_close, "answer": on_answer}
        self.state, self.text, self.heard = "listen", "", ""
        self.visible = False
        self.alpha = 0.0          # 0 hidden, 1 shown; moves towards the target
        self.target = 0.0
        self.hide_at = 0.0
        self.position = None      # where the user dragged it
        self.drag = None
        self.keys = None
        self.painter = self.still = None
        self.level = 0.0

        window = win32gui.WNDCLASS()
        window.lpszClassName = "HeyDudeListeningBox"
        window.hInstance = win32api.GetModuleHandle(None)
        window.hCursor = win32gui.LoadCursor(0, c.IDC_ARROW)
        window.lpfnWndProc = {
            WM_WAKE: self.on_wake, c.WM_TIMER: self.on_timer, c.WM_HOTKEY: self.on_hotkey,
            c.WM_LBUTTONDOWN: self.on_down, c.WM_MOUSEMOVE: self.on_move, c.WM_LBUTTONUP: self.on_up,
            c.WM_MOUSEACTIVATE: lambda *_: c.MA_NOACTIVATE,
        }
        win32gui.RegisterClass(window)
        style = c.WS_EX_LAYERED | c.WS_EX_TOPMOST | c.WS_EX_TOOLWINDOW | c.WS_EX_NOACTIVATE
        self.hwnd = win32gui.CreateWindowEx(style, window.lpszClassName, "Hey Dude listening", c.WS_POPUP,
                                            0, 0, 1, 1, 0, 0, window.hInstance, None)

    # --- the shortcut ---
    def register(self, keys):
        """Switch to a shortcut; if it is taken, keep the old one."""
        user32.UnregisterHotKey(self.hwnd, HOTKEY_ID)
        modifiers, code = parse_shortcut(keys)
        if user32.RegisterHotKey(self.hwnd, HOTKEY_ID, modifiers | 0x4000, code):  # 0x4000: no repeats while held
            self.keys = keys
            return True
        if self.keys:
            modifiers, code = parse_shortcut(self.keys)
            user32.RegisterHotKey(self.hwnd, HOTKEY_ID, modifiers | 0x4000, code)
        return False

    def on_hotkey(self, *_):
        self.call("shortcut")
        return 0

    def call(self, name, *args):
        threading.Thread(target=self.callbacks[name], args=args, daemon=True).start()

    # --- state ---
    def on_wake(self, *_):
        while True:
            try:
                job = _jobs.get_nowait()
            except queue.Empty:
                return 0
            job(self)

    def show(self, state, text):
        if not self.visible:
            self.visible = True
            self.place()
            self.alpha = 0.0
            self.gui.ShowWindow(self.hwnd, self.c.SW_SHOWNOACTIVATE)
            user32.SetTimer(self.hwnd, 1, 33, None)
        self.target, self.hide_at = 1.0, 0.0
        if state == "listen" and not text and self.state == "reply":
            text = self.text  # keep the answer readable while waiting for a follow-up
        elif state == "reply":
            from Backend import voice
            text = voice.clean(text)
        if state == "think" and text:
            self.heard = " ".join(text.split())
        self.state, self.text = state, " ".join(str(text).split())
        self.still = None

    def hide(self, after):
        if self.visible:
            if after is None:
                after = 3.5 if self.state == "reply" else 0.3
            self.hide_at = time.monotonic() + after

    def place(self):
        """At the top middle of the screen you are working on."""
        monitor = self.api.MonitorFromWindow(self.gui.GetForegroundWindow(), self.c.MONITOR_DEFAULTTOPRIMARY)
        left, top, right, _ = self.api.GetMonitorInfo(monitor)["Work"]
        dpi = wintypes.UINT(96)
        try:
            ctypes.windll.shcore.GetDpiForMonitor(H(int(monitor)), 0, ctypes.byref(dpi), ctypes.byref(wintypes.UINT()))
        except OSError:
            pass
        scale = dpi.value / 96
        if not self.painter or self.painter.scale != scale:
            self.painter = Painter(scale)
        if self.position and not user32.MonitorFromPoint(wintypes.POINT(self.position[0] + 60, self.position[1] + 60), 0):
            self.position = None  # that screen was unplugged
        if not self.position:
            self.home = (left + right) // 2 - self.painter.px(WIDTH / 2 + MARGIN), top - self.painter.px(MARGIN - 14)

    def words(self):
        """(small label, main text) for the current state."""
        from Backend import store
        name = store.assistant_name()
        if self.state == "listen" and _typing:
            return "Voice typing. Say “stop typing” to finish", self.text or "Speak now…"
        return {
            "listen": ("Listening…", self.text) if self.text else (name, "Listening…"),
            "think": (f"“{self.heard}”" if self.heard else name, "Thinking…"),
            "work": (f"“{self.heard}”" if self.heard else name, f"{self.text[:1].upper()}{self.text[1:]}…"),
            "reply": (f"{name} is speaking", self.text),
            "ask": ("Your permission", self.text),
        }[self.state]

    # --- drawing ---
    def on_timer(self, *_):
        now = time.monotonic()
        if self.hide_at and now >= self.hide_at:
            self.target = 0.0
        self.alpha += (self.target - self.alpha) * 0.3
        if self.target == 0 and self.alpha < 0.03:
            user32.KillTimer(self.hwnd, 1)
            self.gui.ShowWindow(self.hwnd, self.c.SW_HIDE)
            self.visible, self.hide_at = False, 0.0
            return 0
        self.paint(now)
        return 0

    def render(self, now):
        global _level
        if self.still is None:
            self.still, self.areas = self.painter.panel(self.state, *self.words(), _typing)
        _level *= 0.93
        wanted = _level if self.state == "listen" else 0.0
        self.level += (wanted - self.level) * 0.4
        busy = self.state in ("think", "work")
        image = self.still.copy()
        orb = self.painter.orb(now * (3.2 if busy else 1.4), self.level, busy)
        corner = self.painter.px(MARGIN + 20)
        image.alpha_composite(orb, (corner, corner - self.painter.px(1)))
        return image

    def paint(self, now):
        np = self.painter.np
        image = self.render(now)
        width, height = image.size
        pixels = np.asarray(image).astype("uint16")
        alpha = pixels[..., 3:4]
        bgra = np.concatenate([pixels[..., 2::-1] * alpha // 255, alpha], axis=2).astype("uint8")

        x, y = self.position or self.home
        y -= round((1 - self.alpha) * self.painter.px(24))
        info = _BitmapInfo(40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateDIBSection(memory, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(memory, bitmap)
        ctypes.memmove(bits, bgra.tobytes(), width * height * 4)
        blend = _Blend(0, 0, max(0, min(255, round(self.alpha * 255))), 1)
        user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(width, height)),
                                   memory, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(blend), 2)
        gdi32.SelectObject(memory, old)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)

    # --- the mouse ---
    def on_down(self, hwnd, message, wparam, lparam):
        x, y = self.gui.GetCursorPos()
        left, top, *_ = self.gui.GetWindowRect(self.hwnd)
        for name, (x1, y1, x2, y2) in self.areas.items():
            if x1 <= x - left <= x2 and y1 <= y - top <= y2:
                self.click(name)
                return 0
        self.drag = (x - left, y - top)
        self.gui.SetCapture(self.hwnd)
        return 0

    def click(self, name):
        if name == "close":
            close()
            self.call("close")
        elif name == "typing":
            set_typing(not _typing)
        else:
            self.call("answer", name == "yes")

    def on_move(self, *_):
        if self.drag:
            x, y = self.gui.GetCursorPos()
            self.position = x - self.drag[0], y - self.drag[1]
        return 0

    def on_up(self, *_):
        if self.drag:
            self.drag = None
            self.gui.ReleaseCapture()
        return 0


def _run(on_shortcut, on_close, on_answer):
    global _box
    from Backend import store
    try:
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # sharp on scaled displays
        box = Box(on_shortcut, on_close, on_answer)
        wanted = store.shortcut()
        if any(box.register(keys) for keys in (wanted, *SPARE_SHORTCUTS) if parse_shortcut(keys)):
            if box.keys != wanted:
                print(f"⚠️  Another app uses {wanted}, so the shortcut is now {box.keys}.")
                store.save_setting("shortcut", box.keys)
            print(f"⌨️  Press {box.keys} in any app to talk")
        else:
            print(f"⚠️  Another app uses {wanted}. Choose a different shortcut in Settings, Profile, Assistant.")
        _box = box
        box.gui.PumpMessages()
    except Exception as e:
        print(f"⚠️  The listening box could not start: {type(e).__name__}: {e}")
