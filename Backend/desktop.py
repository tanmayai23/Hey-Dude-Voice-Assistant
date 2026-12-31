"""What the app needs to behave like an installed program: no console, one copy at a time, its own window."""
import os
import sys
import winreg

import win32api
import win32con
import win32event
import win32gui
import winerror

from Backend import paths

URL = "http://localhost:8006"
TITLE = "Tarang"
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


RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "HeyDude"


def starts_with_windows():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, RUN_NAME)[0])
    except OSError:
        return False


def start_with_windows(on):
    """Start in the background at sign-in, or stop doing so. Returns what is set now."""
    if paths.INSTALLED:
        command = f'"{sys.executable}" --background'
    else:
        python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")  # Python without the black window
        command = f'"{python}" "{os.path.join(paths.PROGRAM, "run.py")}" --background'
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if on:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
            else:
                winreg.DeleteValue(key, RUN_NAME)
    except OSError as e:
        if on:
            print(f"⚠️  Could not set the app to start with Windows: {e}")
    return starts_with_windows()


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
