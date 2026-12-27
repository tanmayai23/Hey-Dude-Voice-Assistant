"""What the app needs to behave like an installed program: no console, one copy at a time, its own window."""
import os
import sys

import win32api
import win32con
import win32event
import win32gui
import winerror

URL = "http://localhost:8006"
TITLE = "Hey Dude"
TITLE_END = " · Personal Intelligence"  # the window title is the assistant's name and this
_mutex = None


def quiet_output():
    """Without a console, messages go to a log file that starts fresh each time."""
    if sys.stdout is None or sys.stderr is None:
        folder = os.path.join(os.environ["LOCALAPPDATA"], "HeyDude")
        os.makedirs(folder, exist_ok=True)
        sys.stdout = sys.stderr = open(os.path.join(folder, "HeyDude.log"), "w", encoding="utf-8", buffering=1)


def first_copy():
    """False when the app is already running. Windows frees the lock when the app ends, even after a crash."""
    global _mutex
    _mutex = win32event.CreateMutex(None, False, "Local\\HeyDudeVoiceAssistant")
    return win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS


def open_window():
    os.startfile("msedge.exe", arguments=f'--app="{URL}"')  # unlike os.system, no black window flashes


def windows():
    """The app's own open windows."""
    found = []

    def look(hwnd, _):
        if (win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "Chrome_WidgetWin_1"
                and win32gui.GetWindowText(hwnd).endswith(TITLE_END)):
            found.append(hwnd)
    win32gui.EnumWindows(look, None)
    return found


def show_window():
    """Bring the running app's window forward, or open one if there is none."""
    found = windows()
    if not found:
        return open_window()
    if win32gui.IsIconic(found[0]):
        win32gui.ShowWindow(found[0], win32con.SW_RESTORE)
    try:
        win32gui.SetForegroundWindow(found[0])
    except win32gui.error:
        pass  # Windows does not always allow it; the taskbar button flashes instead


def tell(message):
    win32api.MessageBox(0, message, TITLE, win32con.MB_ICONWARNING | win32con.MB_SETFOREGROUND)


def ask(message):
    return win32api.MessageBox(0, message, TITLE, win32con.MB_YESNO | win32con.MB_ICONQUESTION
                               | win32con.MB_SETFOREGROUND) == win32con.IDYES
