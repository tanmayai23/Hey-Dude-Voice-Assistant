"""Laptop health: live numbers for the dock, high-usage alerts and a safe clean-up."""
import ctypes
import os
import tempfile
import threading
import time

import psutil

OLD_DAYS = 2             # temp files touched more recently may still be in use
RAM_LIMIT, CPU_LIMIT = 85, 90
CHECK_SECONDS = 60
QUIET_SECONDS = 15 * 60  # at most one RAM/CPU alert in this time

SYSTEM_PROCESSES = {"system", "system idle process", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe",
                    "svchost.exe", "explorer.exe", "dwm.exe", "wininit.exe", "smss.exe", "registry", "memcompression"}

_cleaning = threading.Lock()


def stats():
    battery = psutil.sensors_battery()
    return {"ok": True, "ram": round(psutil.virtual_memory().percent), "cpu": round(psutil.cpu_percent()),
            "battery": round(battery.percent) if battery else None,
            "plugged": bool(battery and battery.power_plugged)}


def top_apps(count=5):
    """[{name, rss_mb}] of the apps using most memory, with all processes of an app added up."""
    totals = {}
    for process in psutil.process_iter(["name", "memory_info"]):
        name, memory = process.info["name"] or "", process.info["memory_info"]
        if memory and name.lower() not in SYSTEM_PROCESSES:
            totals[name] = totals.get(name, 0) + memory.rss
    biggest = sorted(totals.items(), key=lambda item: item[1], reverse=True)[:count]
    return [{"name": name.removesuffix(".exe"), "rss_mb": round(size / 2**20)} for name, size in biggest]


def delete_old_temp_files(folders=None):
    """Delete temp files untouched for OLD_DAYS. Files in use are skipped. Returns (count, bytes)."""
    if folders is None:
        folders = [tempfile.gettempdir(), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Temp")]
    folders = {os.path.normcase(os.path.realpath(f)) for f in folders if os.path.isabs(f) and os.path.isdir(f)}
    limit = time.time() - OLD_DAYS * 86400
    count = size = 0
    for root in folders:
        for folder, _, files in os.walk(root):  # does not follow links out of the folder
            for name in files:
                path = os.path.join(folder, name)
                try:
                    info = os.lstat(path)
                    # creation time matters too: unpacked files keep their old modified time
                    if max(info.st_mtime, info.st_ctime) < limit:
                        os.remove(path)
                        count, size = count + 1, size + info.st_size
                except OSError:
                    pass
    return count, size


def release_memory():
    """Ask Windows to move idle memory of ordinary apps out of RAM. Nothing is closed."""
    kernel32 = ctypes.WinDLL("kernel32")
    psapi = ctypes.WinDLL("psapi")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = psapi.EmptyWorkingSet.argtypes = [ctypes.c_void_p]
    for process in psutil.process_iter(["pid", "name"]):
        if (process.info["name"] or "").lower() in SYSTEM_PROCESSES or process.info["pid"] in (0, 4):
            continue
        handle = kernel32.OpenProcess(0x0500, False, process.info["pid"])  # set quota + query
        if handle:
            psapi.EmptyWorkingSet(handle)
            kernel32.CloseHandle(handle)


def clean_up():
    if not _cleaning.acquire(blocking=False):
        return "Clean-up is already running."
    try:
        before = psutil.virtual_memory().available
        count, size = delete_old_temp_files()
        release_memory()
        freed = max(0, psutil.virtual_memory().available - before)
        return (f"Saaf ho gaya boss: {freed / 2**30:.1f} GB RAM freed and "
                f"{count} old temp files ({round(size / 2**20)} MB) deleted.")
    finally:
        _cleaning.release()


def watch(alert):
    """Call alert({...}) when RAM or CPU stays high, or the battery gets low."""
    battery_warned = 101
    quiet_until = 0
    while True:
        try:
            now = stats()
            if now["plugged"] or now["battery"] is None:
                battery_warned = 101
            else:
                for level in (10, 20):
                    if now["battery"] <= level < battery_warned:
                        alert({"type": "battery", "value": now["battery"]})
                        battery_warned = level
                        break
            if time.time() > quiet_until and (now["ram"] > RAM_LIMIT or now["cpu"] > CPU_LIMIT):
                samples = []
                for _ in range(6):  # a short spike is not worth a message
                    time.sleep(5)
                    samples.append(stats())
                for kind, limit in (("ram", RAM_LIMIT), ("cpu", CPU_LIMIT)):
                    if sum(s[kind] > limit for s in samples) >= 4:
                        alert({"type": kind, "value": samples[-1][kind], "top": top_apps(3)})
                        quiet_until = time.time() + QUIET_SECONDS
                        break
        except Exception as e:
            print(f"⚠️  System monitor: {e}")
        time.sleep(CHECK_SECONDS)
