"""The icon by the clock: the assistant keeps listening while its window is closed, and this shows that it does.

Click it to open the window; right-click it to pause the wake word, start with Windows, or quit.
"""
import os
import threading

from Backend import desktop, store, wake_word

ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Frontend", "bars.ico")
WM_TRAY = 0x8002
OPEN, WAKE, STARTUP, QUIT = 1, 2, 3, 4
_tray = None


def start(on_quit):
    threading.Thread(target=_run, args=(on_quit,), daemon=True).start()


def notify(title, text):
    """A Windows notification from the icon."""
    if _tray:
        _tray.show(title, text)


class Tray:
    def __init__(self, on_quit):
        import win32api
        import win32con as c
        import win32gui
        self.gui, self.c, self.on_quit = win32gui, c, on_quit
        window = win32gui.WNDCLASS()
        window.lpszClassName = "HeyDudeTray"
        window.hInstance = win32api.GetModuleHandle(None)
        window.lpfnWndProc = {WM_TRAY: self.on_mouse, c.WM_COMMAND: self.on_choice,
                              win32gui.RegisterWindowMessage("TaskbarCreated"): self.add}  # Explorer restarted
        win32gui.RegisterClass(window)
        self.hwnd = win32gui.CreateWindow(window.lpszClassName, "Hey Dude", 0, 0, 0, 0, 0, 0, 0, window.hInstance, None)
        self.icon = win32gui.LoadImage(0, ICON, c.IMAGE_ICON, 0, 0, c.LR_LOADFROMFILE | c.LR_DEFAULTSIZE)
        self.add()

    def data(self, *extra):
        flags = self.gui.NIF_ICON | self.gui.NIF_MESSAGE | self.gui.NIF_TIP | (self.gui.NIF_INFO if extra else 0)
        return (self.hwnd, 0, flags, WM_TRAY, self.icon, store.assistant_name()[:60], *extra)

    def add(self, *_):
        try:
            self.gui.Shell_NotifyIcon(self.gui.NIM_ADD, self.data())
        except self.gui.error:
            pass  # there is no taskbar yet; TaskbarCreated tells when there is
        return 0

    def show(self, title, text):
        try:
            self.gui.Shell_NotifyIcon(self.gui.NIM_MODIFY, self.data(text, 10, title, self.gui.NIIF_INFO))
        except self.gui.error:
            pass

    def on_mouse(self, hwnd, message, wparam, lparam):
        if lparam == self.c.WM_LBUTTONUP:
            threading.Thread(target=desktop.show_window, daemon=True).start()
        elif lparam == self.c.WM_RBUTTONUP:
            self.menu()
        return 0

    def items(self):
        """(id, label, ticked)"""
        listening = [(WAKE, f"Listen for “Hey {store.call_name().title()}”", wake_word.enabled())]
        return [(OPEN, "Open", False), *(listening if wake_word.allowed() else []),
                (STARTUP, "Start with Windows", desktop.starts_with_windows()), (QUIT, "Quit", False)]

    def menu(self):
        menu = self.gui.CreatePopupMenu()
        for item, label, ticked in self.items():
            self.gui.AppendMenu(menu, self.c.MF_STRING | (self.c.MF_CHECKED if ticked else 0), item, label)
        self.gui.SetForegroundWindow(self.hwnd)  # otherwise the menu stays open when you click elsewhere
        self.gui.TrackPopupMenu(menu, self.c.TPM_RIGHTBUTTON, *self.gui.GetCursorPos(), 0, self.hwnd, None)
        self.gui.PostMessage(self.hwnd, self.c.WM_NULL, 0, 0)
        self.gui.DestroyMenu(menu)

    def on_choice(self, hwnd, message, wparam, lparam):
        choice = wparam & 0xFFFF
        if choice == OPEN:
            threading.Thread(target=desktop.show_window, daemon=True).start()
        elif choice == WAKE:
            store.save_setting("wake", "off" if wake_word.enabled() else "on")
        elif choice == STARTUP:
            desktop.start_with_windows(not desktop.starts_with_windows())
        elif choice == QUIT:
            self.gui.Shell_NotifyIcon(self.gui.NIM_DELETE, (self.hwnd, 0))
            self.on_quit()
        return 0


def _run(on_quit):
    global _tray
    try:
        _tray = Tray(on_quit)
        _tray.gui.PumpMessages()
    except Exception as e:
        print(f"⚠️  The icon by the clock could not start: {type(e).__name__}: {e}")
