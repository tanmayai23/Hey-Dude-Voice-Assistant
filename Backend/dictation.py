"""Voice typing: puts what you say into whichever window you are using."""
import ctypes
import re
import time
from ctypes import wintypes

START = re.compile(r"(?:type|dictate|dictation|voice typing|typing mode|(?:start|turn on) (?:voice )?(?:typing|dictation)"
                   r"|typing (?:start|chalu|shuru)(?: ?(?:karo|kar do))?)", re.I)
TYPE_THIS = re.compile(r"(?:type|likho|likh do) (.+)", re.I | re.S)
STOP = re.compile(r"(?:stop|done|bas|(?:stop|done|finish|end) (?:voice )?(?:typing|dictation)|typing (?:off|stop|band)(?: ?(?:karo|kar do))?)", re.I)
NEW_LINE = re.compile(r"(?:new|next|nayi|nai) (?:line|paragraph)", re.I)
NEXT_FIELD = re.compile(r"(?:next|agla|agli) (?:field|box|question)", re.I)
LAST_FIELD = re.compile(r"(?:previous|last|pichla) (?:field|box|question)", re.I)
UNDO = re.compile(r"(?:delete|undo|scratch|remove) that|(?:ye |yeh )?hata ?do", re.I)
MARKS = [(re.compile(rf"\s*\b{words}\b", re.I), mark) for words, mark in (
    ("full stop", "."), ("comma", ","), ("question mark", "?"), ("exclamation mark", "!"))]


def wants_typing(text):
    """(True, words) for "type hello", (True, "") for "start typing", else (False, "")."""
    text = text.strip().rstrip(".")
    if START.fullmatch(text):
        return True, ""
    match = TYPE_THIS.fullmatch(text)
    return (True, match[1]) if match else (False, "")


# ---------- Pressing keys ----------

VK_BACK, VK_TAB, VK_RETURN, VK_SHIFT = 0x08, 0x09, 0x0D, 0x10
KEY_UP, UNICODE = 0x2, 0x4


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("key", _Key), ("size", ctypes.c_byte * 32)]  # as large as the biggest Windows input type


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def _send(keys):
    events = (_Input * len(keys))()
    for event, (vk, scan, flags) in zip(events, keys):
        event.type = 1
        event.u.key = _Key(vk, scan, flags, 0, 0)
    ctypes.windll.user32.SendInput(len(keys), events, ctypes.sizeof(_Input))


def write(text):
    """Type any text, in any language, without touching the clipboard."""
    units = text.encode("utf-16-le")
    for i in range(0, len(units), 2):
        code = int.from_bytes(units[i:i + 2], "little")
        _send([(0, code, UNICODE), (0, code, UNICODE | KEY_UP)])
        time.sleep(0.004)  # some apps drop letters that arrive all at once


def press(vk, times=1, shift=False):
    for _ in range(times):
        keys = [(vk, 0, 0), (vk, 0, KEY_UP)]
        _send([(VK_SHIFT, 0, 0), *keys, (VK_SHIFT, 0, KEY_UP)] if shift else keys)
        time.sleep(0.004)


def _window():
    return ctypes.windll.user32.GetForegroundWindow()


class Typist:
    """Types phrase by phrase, taking care of spaces and capital letters."""

    def __init__(self):
        self.fresh = True      # at the start of a field, line or sentence
        self.spaced = True     # no space needed before the next words
        self.last = None       # (what was typed, fresh and spaced before it, the window it went to)

    def type(self, words):
        words = words.strip()
        for pattern, mark in MARKS:
            words = pattern.sub(mark, words)
        words = re.sub(r"([.?!] )(\w)", lambda m: m[1] + m[2].upper(), words)
        if not words:
            return
        before = (self.fresh, self.spaced)
        if self.fresh:
            words = words[0].upper() + words[1:]
        if not self.spaced and words[0] not in ".,?!":
            words = " " + words
        write(words)
        self.last = (words, *before, _window())
        self.fresh, self.spaced = words[-1] in ".?!", False

    def hear(self, text):
        """Type the text or follow a typing command. Returns False when asked to stop."""
        said = text.strip().rstrip(".")
        if STOP.fullmatch(said):
            return False
        if NEW_LINE.fullmatch(said):
            press(VK_RETURN, shift=True)  # a plain Enter would send the message in chat apps
        elif NEXT_FIELD.fullmatch(said):
            press(VK_TAB)
        elif LAST_FIELD.fullmatch(said):
            press(VK_TAB, shift=True)
        elif UNDO.fullmatch(said):
            if self.last and self.last[3] == _window():  # never delete in another window
                typed, self.fresh, self.spaced, _ = self.last
                press(VK_BACK, len(typed))
                self.last = None
            return True
        else:
            self.type(text)
            return True
        self.fresh = self.spaced = True
        self.last = None
        return True
