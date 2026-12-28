"""Installs Tarang for the current Windows user: desktop icon, Start menu entry and an entry in Installed apps.

    python install.py              install, or repair after moving the folder
    python install.py --uninstall  remove those entries (this folder and your data stay)

The icon runs the app from this folder, so there is one copy of the code and settings.
"""
import os
import sys
import winreg

import win32api
import win32con
from win32com.client import Dispatch

NAME = "Tarang"
OLD_NAME = "Hey Dude"  # what the app and its icons were called before
ROOT = os.path.dirname(os.path.abspath(__file__))
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\HeyDude"
PYTHONW = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")  # Python without the black window
ICON = os.path.join(ROOT, "Frontend", "bars.ico")


def shortcuts(name=NAME):
    folders = Dispatch("WScript.Shell").SpecialFolders
    return [os.path.join(folders(place), name + ".lnk") for place in ("Desktop", "Programs")]


def remove_old_icons():
    """Icons made under the old name, if they start this app."""
    for path in shortcuts(OLD_NAME):
        if os.path.exists(path) and "run.py" in Dispatch("WScript.Shell").CreateShortcut(path).Arguments:
            os.remove(path)


def install():
    for path in (PYTHONW, ICON):
        if not os.path.exists(path):
            sys.exit(f"Missing file: {path}")
    for path in shortcuts():
        link = Dispatch("WScript.Shell").CreateShortcut(path)
        link.TargetPath = PYTHONW
        link.Arguments = f'"{os.path.join(ROOT, "run.py")}"'
        link.WorkingDirectory = ROOT
        link.IconLocation = ICON + ",0"
        link.Description = "Your voice assistant"
        link.Save()
        print("Created", path)
    remove_old_icons()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        for name, value in {
            "DisplayName": NAME, "DisplayVersion": "2.0.0", "Publisher": "Tarang",
            "DisplayIcon": ICON, "InstallLocation": ROOT,
            "UninstallString": f'"{PYTHONW}" "{os.path.abspath(__file__)}" --uninstall',
        }.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    print(f"{NAME} is installed. Open it from the desktop icon or the Start menu.")


def uninstall():
    remove_old_icons()
    for path in shortcuts():
        if os.path.exists(path):
            os.remove(path)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "HeyDude")  # starting with Windows
    except OSError:
        pass
    message = f"{NAME} was removed from Windows.\n\nYour data and the program files are still in:\n{ROOT}"
    if sys.stdout:
        print(message)
    else:  # started from Installed apps
        win32api.MessageBox(0, message, NAME, win32con.MB_ICONINFORMATION)


if __name__ == "__main__":
    uninstall() if "--uninstall" in sys.argv else install()
