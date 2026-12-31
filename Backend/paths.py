"""Where the program is, and where its data goes.

Run from source, both are the project folder. Installed with TarangSetup.exe, the program folder is replaced by
every update, so the settings (.env) and the database are kept in %LOCALAPPDATA%\\HeyDude instead.
"""
import os
import sys

INSTALLED = bool(getattr(sys, "frozen", False))  # set by PyInstaller
PROGRAM = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(os.environ["LOCALAPPDATA"], "HeyDude") if INSTALLED else PROGRAM


def prepare():
    """Work from the data folder; the database is opened by its name alone in several places."""
    os.makedirs(DATA, exist_ok=True)
    os.chdir(DATA)
    if INSTALLED:
        # Otherwise programs the assistant opens would look for their DLLs in this app's folder first
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
