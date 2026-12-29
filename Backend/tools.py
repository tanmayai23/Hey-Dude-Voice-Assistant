"""Everything Tarang can do on this laptop.

Each @tool is offered to the AI. Anything that messages people, ends the session or runs
unknown programs has a `confirm` text: the agent must get the user's yes first. That check
lives in code (agent.run_tool), so the AI cannot skip it.
"""
import datetime as dt
import difflib
import io
import json
import os
import re
import subprocess
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote, urlparse

import requests

from Backend import monitor, store

TOOLS = {}


class Context:
    """What tools need from the agent during one request."""
    def __init__(self, brain=None, cancelled=lambda: False):
        self.brain = brain
        self.cancelled = cancelled  # tells a long job that the user pressed Stop
        self.task = False  # Task mode: show every step
        self.files = []  # pictures made for the answer
        self.untrusted = False  # True once outside content (web, screen, clipboard) has been read


def tool(description, params=None, optional=(), confirm=None, reads_untrusted=False):
    params = params or {}
    properties = {}
    for name, spec in params.items():
        kind, text = spec[0], spec[1]
        properties[name] = {"type": kind, "description": text}
        if len(spec) > 2:
            properties[name]["enum"] = spec[2]

    def register(fn):
        TOOLS[fn.__name__] = {
            "fn": fn, "confirm": confirm, "reads_untrusted": reads_untrusted,
            "schema": {"name": fn.__name__, "description": description,
                       "parameters": {"type": "object", "properties": properties,
                                      "required": [p for p in params if p not in optional]}}}
        return fn
    return register


def schemas():
    return [t["schema"] for t in TOOLS.values()]


# Small local models get slow and confused with every tool on offer, so they only see
# tools whose words appear in the request. Cloud models always get the full list.
HINTS = {
    "open_app": r"open|launch|start|khol|chalu", "close_app": r"close|quit|exit|band",
    "open_website": r"website|link|url|https?|\.com|\.in\b", "google_in_browser": r"google|search|look up|find out|latest|price",
    "play_youtube": r"play|song|video|gaana|bajao|^(?!.*(?:open|launch|khol)).*youtube", "volume": r"volume|loud|quiet|mute|sound|awaaz",
    "brightness": r"bright|dim|dark", "media": r"pause|resume|next|previous|skip",
    "system_status": r"battery|cpu|memory|\bram\b|disk|storage", "power": r"lock|sleep|shut ?down|restart|reboot",
    "take_screenshot": r"screenshot|capture", "look_at_screen": r"screen|see this|looking at",
    "read_clipboard": r"clipboard|copied", "copy_to_clipboard": r"copy|clipboard|write|draft|email",
    "weather": r"weather|\brain|temperature|\bhot\b|\bcold\b|umbrella|mausam|barish", "news": r"news|headline|khabar",
    "daily_briefing": r"briefing", "remember": r"remember|yaad", "forget": r"forget|bhool",
    "set_reminder": r"remind|timer|alarm", "list_reminders": r"reminders", "cancel_reminder": r"(?:cancel|delete|remove).*(?:remind|timer|alarm)",
    "notes": r"\bnotes?\b|to-?do|list", "find_files": r"file|document|pdf|folder|resume|report",
    "top_memory_apps": r"\bram\b|memory|slow|heavy", "clean_up": r"clean|saaf|cache|free up|temp",
    "download_file": r"download", "write_in_notepad": r"(?=.*notepad).*(?:writ|likh|type|typing|note down|put|save)",
    "create_image": r"draw|(?:make|create|generate).*(?:image|picture|photo|logo|drawing)|tasveer",
    "open_file": r"file|document|pdf|report", "whatsapp": r"whatsapp|message|\btext\b|\btell (?!me\b|us\b|a\b|the\b)|\bcall (?!me\b|it\b)|bolo|bhej",
}


def relevant(query):
    """Schemas of the tools that a request seems to need."""
    return [TOOLS[name]["schema"] for name, words in HINTS.items() if re.search(words, query, re.I)]


# ---------- Apps and websites ----------

_start_apps = None
_start_apps_lock = threading.Lock()


def start_menu_apps():
    """{name: app id} for every app in the Start menu (loaded once)."""
    global _start_apps
    with _start_apps_lock:
        if _start_apps is None:
            script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                      "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                                     timeout=30, creationflags=subprocess.CREATE_NO_WINDOW).stdout
                data = json.loads(out.decode("utf-8", "replace") or "[]")
                data = [data] if isinstance(data, dict) else data
                _start_apps = {a["Name"].lower(): a["AppID"] for a in data}
            except Exception as e:
                print(f"⚠️  Could not list installed apps: {e}")
                return {}
        return _start_apps


NICKNAMES = {"vs code": "visual studio code", "vscode": "visual studio code", "edge": "microsoft edge",
             "explorer": "file explorer", "cmd": "command prompt"}


SITES = {"gmail": "https://mail.google.com", "whatsapp web": "https://web.whatsapp.com", "youtube": "https://www.youtube.com",
         "google": "https://www.google.com", "github": "https://github.com", "linkedin": "https://www.linkedin.com/feed/",
         "instagram": "https://www.instagram.com", "chatgpt": "https://chatgpt.com"}


def best_match(name, names):
    """Exact, then whole-word prefix, then substring, then close spelling."""
    name = name.lower().strip()
    name = NICKNAMES.get(name, name)
    if name in names:
        return name
    for test in (lambda n: n.startswith(name + " "), lambda n: f" {name} " in f" {n} "):
        hits = sorted((n for n in names if test(n)), key=len)
        if hits:
            return hits[0]
    close = difflib.get_close_matches(name, names, n=1, cutoff=0.8)
    return close[0] if close else None


def saved_command(name):
    """A command from the Settings panel: ('app'|'web', target) or None."""
    name = name.lower().strip()
    for kind, sql in (("app", "SELECT path FROM sys_commands WHERE LOWER(name) = ?"),
                      ("web", "SELECT url FROM web_commands WHERE LOWER(name) = ?")):
        found = store.rows(sql, (name,))
        if found:
            return kind, found[0][0]
    return None


@tool("Open an installed app or a well-known website by name, e.g. 'chrome', 'youtube', 'settings'.",
      {"name": ("string", "App or site name")})
def open_app(ctx, name):
    saved = saved_command(name)
    if saved and saved[0] == "web":
        webbrowser.open(saved[1])
        return f"Opened {name}."
    if saved:
        try:
            os.startfile(saved[1])
            return f"Opened {name}."
        except OSError:
            pass  # saved path is out of date; look in the Start menu
    apps = start_menu_apps()
    match = best_match(name, list(apps))
    if match:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + apps[match]])
        return f"Opened {match}."
    site = SITES.get(name.lower().strip())
    if site:
        webbrowser.open(site)
        return f"Opened {name}."
    return f"Nothing called '{name}' is installed or saved."


@tool("Close an app's windows politely; the app can still ask to save work.", {"name": ("string", "App name")})
def close_app(ctx, name):
    import psutil
    import win32con
    import win32gui
    import win32process
    wanted, closed = name.lower().strip(), []
    if not wanted:
        return "Which app?"

    def visit(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if not win32gui.IsWindowVisible(hwnd) or not title or title == "Program Manager":
            return
        try:
            process = psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower()
        except psutil.Error:
            return
        app = title.lower().split(" - ")[-1]
        if process.removesuffix(".exe") == wanted.replace(" ", "") or app == wanted or app.endswith(" " + wanted):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
            closed.append(title)
    win32gui.EnumWindows(visit, None)
    return f"Asked {len(closed)} window(s) of {name} to close." if closed else f"{name} is not open."


@tool("Open a web address in the browser.", {"url": ("string", "Full http(s) address")},
      confirm=lambda ctx, url: f"Open this link? {url}" if ctx.untrusted else None)
def open_website(ctx, url):
    if "://" not in url:
        url = "https://" + url
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return "That is not a valid web address."
    webbrowser.open(url)
    return f"Opened {parts.netloc}."


@tool("Open a Google search results page in the browser.", {"query": ("string", "What to search for")})
def google_in_browser(ctx, query):
    webbrowser.open("https://www.google.com/search?q=" + quote(query))
    return "Opened the search results."


@tool("Play a song or video on YouTube.", {"query": ("string", "Song or video")})
def play_youtube(ctx, query):
    import pywhatkit
    pywhatkit.playonyt(query)
    return f"Playing {query} on YouTube."


# ---------- Laptop controls ----------

@tool("Set, raise, lower, mute or unmute the speaker volume.",
      {"action": ("string", "What to do", ["set", "up", "down", "mute", "unmute"]),
       "level": ("integer", "0-100, only for 'set'")}, optional=("level",))
def volume(ctx, action, level=None):
    import pythoncom
    from pycaw.pycaw import AudioUtilities
    pythoncom.CoInitialize()
    speaker = AudioUtilities.GetSpeakers().EndpointVolume
    if action in ("mute", "unmute"):
        speaker.SetMute(action == "mute", None)
        return "Muted." if action == "mute" else "Unmuted."
    now = round(speaker.GetMasterVolumeLevelScalar() * 100)
    if action == "set" and level is None:
        return f"Volume is {now}%."
    target = int(level) if action == "set" else now + (10 if action == "up" else -10)
    target = max(0, min(100, target))
    speaker.SetMasterVolumeLevelScalar(target / 100, None)
    if target:
        speaker.SetMute(False, None)
    return f"Volume is now {target}%."


@tool("Set, raise or lower the screen brightness.",
      {"action": ("string", "What to do", ["set", "up", "down"]),
       "level": ("integer", "0-100, only for 'set'")}, optional=("level",))
def brightness(ctx, action, level=None):
    import pythoncom
    import screen_brightness_control as sbc
    pythoncom.CoInitialize()
    now = sbc.get_brightness()[0]
    if action == "set" and level is None:
        return f"Brightness is {now}%."
    target = int(level) if action == "set" else now + (15 if action == "up" else -15)
    target = max(5, min(100, target))  # never fully dark
    sbc.set_brightness(target)
    return f"Brightness is now {target}%."


@tool("Control whatever music or video is playing.",
      {"action": ("string", "Media key", ["play_pause", "next", "previous"])})
def media(ctx, action):
    import pyautogui
    pyautogui.press({"play_pause": "playpause", "next": "nexttrack", "previous": "prevtrack"}[action])
    return "Done."


@tool("Battery, CPU, memory and disk status of this laptop.")
def system_status(ctx):
    import psutil
    parts = []
    battery = psutil.sensors_battery()
    if battery:
        parts.append(f"Battery {round(battery.percent)}%, {'charging' if battery.power_plugged else 'on battery'}")
    parts.append(f"CPU {round(psutil.cpu_percent(interval=0.4))}%")
    parts.append(f"memory {round(psutil.virtual_memory().percent)}% used")
    parts.append(f"{psutil.disk_usage(os.environ.get('SystemDrive', 'C:') + os.sep).free // 2**30} GB disk free")
    return ", ".join(parts) + "."


@tool("Which apps are using the most memory (RAM).")
def top_memory_apps(ctx):
    now = monitor.stats()
    apps = ", ".join(f"{a['name']} {a['rss_mb']} MB" for a in monitor.top_apps())
    return f"RAM {now['ram']}% used, CPU {now['cpu']}%. Biggest apps: {apps}."


@tool("Free up memory and delete old temporary files.",
      confirm=lambda ctx: f"Delete temp files older than {monitor.OLD_DAYS} days and free up memory?")
def clean_up(ctx):
    return monitor.clean_up()


@tool("Lock, sleep, restart or shut down the laptop.",
      {"action": ("string", "Power action", ["lock", "sleep", "restart", "shutdown"])},
      confirm=lambda ctx, action: None if action == "lock" else f"{'Shut down' if action == 'shutdown' else action.capitalize()} the laptop now?")
def power(ctx, action):
    if action == "lock":
        import ctypes
        ctypes.windll.user32.LockWorkStation()
        return "Locked."
    if action == "sleep":
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return "Going to sleep."
    subprocess.run(["shutdown", "/r" if action == "restart" else "/s", "/t", "10"], check=True)
    return f"The laptop will {'shut down' if action == 'shutdown' else action} in 10 seconds."


@tool("Save a screenshot to the Pictures folder.")
def take_screenshot(ctx):
    from PIL import ImageGrab
    folder = os.path.join(pictures_folder(), "Tarang")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, dt.datetime.now().strftime("Screenshot %Y-%m-%d %H-%M-%S.png"))
    ImageGrab.grab().save(path)
    return "Screenshot saved in Pictures, Tarang folder."


def pictures_folder():
    from win32com.shell import shell, shellcon
    return shell.SHGetFolderPath(0, shellcon.CSIDL_MYPICTURES, None, 0)


# ---------- Seeing and knowing ----------

@tool("Look at the user's screen and answer a question about it. Only when they refer to what is on screen.",
      {"question": ("string", "What to find out")}, reads_untrusted=True)
def look_at_screen(ctx, question):
    from PIL import ImageGrab
    if not ctx.brain:
        return "This needs an AI engine."
    image = ImageGrab.grab().convert("RGB")
    image.thumbnail((1600, 1600))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=80)
    return ctx.brain.see(question, buffer.getvalue())


@tool("Search the live web for current facts, prices, scores or news.",
      {"query": ("string", "Search query")}, reads_untrusted=True)
def web_search(ctx, query):
    from Backend.brain import AIUnavailable
    try:
        if ctx.brain:
            return ctx.brain.search(query)
    except AIUnavailable as e:
        print(f"🔎 Using news headlines instead: {e}")
    found = [f"{i.findtext('title', '')} ({i.findtext('pubDate', '')[:16]})" for i in _headlines(query)[:10]]
    if not found:
        return "Live search is not available and there are no news headlines about this."
    return "Full search is not available. Recent headlines, which may or may not hold the answer: " + "; ".join(found)


@tool("Create a picture from a description and show it in the chat. Only when the user asks for an image.",
      {"prompt": ("string", "What the picture shows, in detail")})
def create_image(ctx, prompt):
    from Backend import files
    if not ctx.brain:
        return "This needs an AI engine."
    data, extension = ctx.brain.draw(prompt)
    ctx.files.append(files.save(prompt[:40].strip() or "Picture", data, extension))
    return "Here is your picture, boss." if extension != ".svg" else "Here is a drawing I made for you, boss."


@tool("Read text the user has copied. Only when they mention the clipboard or what they copied.",
      reads_untrusted=True)
def read_clipboard(ctx):
    import pyperclip
    return pyperclip.paste()[:6000] or "The clipboard has no text."


@tool("Put text on the clipboard, e.g. an email or code you wrote, so the user can paste it.",
      {"text": ("string", "Text to copy")})
def copy_to_clipboard(ctx, text):
    import pyperclip
    pyperclip.copy(text)
    return "Copied to the clipboard."


WEATHER = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
           51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
           71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "rain showers",
           82: "violent showers", 95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail"}


@tool("Current weather and today's forecast.",
      {"city": ("string", "City; omit for the user's own city")}, optional=("city",))
def weather(ctx, city=""):
    city = (city or store.profile()["city"]).strip()
    if not city:
        return "Which city? You can also save yours in Settings, Profile."
    places = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                          params={"name": city, "count": 1}, timeout=8).json().get("results")
    if not places:
        return f"I could not find a city called {city}."
    place = places[0]
    data = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 1,
        "current": "temperature_2m,apparent_temperature,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max"}).json()
    now, day = data["current"], data["daily"]
    return (f"{place['name']}: {round(now['temperature_2m'])} degrees and {WEATHER.get(now['weather_code'], 'mixed')}, "
            f"feels like {round(now['apparent_temperature'])}. High {round(day['temperature_2m_max'][0])}, "
            f"low {round(day['temperature_2m_min'][0])}, "
            f"{day['precipitation_probability_max'][0] or 0}% chance of rain.")


@tool("Latest news headlines, optionally about a topic.", {"topic": ("string", "Topic")}, optional=("topic",),
      reads_untrusted=True)
def news(ctx, topic=""):
    titles = [i.findtext("title", "").rsplit(" - ", 1)[0] for i in _headlines(topic)[:4]]
    return "Headlines: " + "; ".join(titles) + "." if titles else "No headlines found."


def _headlines(topic):
    base = "https://news.google.com/rss"
    url = f"{base}/search?q={quote(topic)}&" if topic else base + "?"
    feed = requests.get(url + "hl=en-IN&gl=IN&ceid=IN:en", timeout=8)
    feed.raise_for_status()
    return list(ET.fromstring(feed.content).iter("item"))


@tool("Daily briefing: date, weather, battery, reminders and headlines.", reads_untrusted=True)
def daily_briefing(ctx):
    now = dt.datetime.now()
    hello = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"
    name = store.profile()["name"].split(" ")[0]
    parts = [f"{hello}{' ' + name if name else ''}. It's {now:%A, %d %B}, {now:%I:%M %p}."]
    if store.profile()["city"]:
        parts.append(_quietly(weather, ctx))
    parts.append(_quietly(system_status, ctx))
    parts.append(list_reminders(ctx))
    parts.append(_quietly(news, ctx))
    return " ".join(p for p in parts if p)


def _quietly(fn, ctx):
    try:
        return fn(ctx)
    except Exception as e:
        print(f"⚠️  Briefing skipped {fn.__name__}: {e}")
        return ""


# ---------- Memory, notes, reminders ----------

@tool("Permanently remember a fact about the user.", {"fact": ("string", "Short fact, e.g. 'Exam is on 5 May'")},
      confirm=lambda ctx, fact: f"Remember this? {fact}" if ctx.untrusted else None)
def remember(ctx, fact):
    store.add_memory(fact)
    return "I'll remember that."


@tool("Forget remembered facts that contain some text.", {"text": ("string", "Words in the fact")})
def forget(ctx, text):
    gone = store.forget(text)
    return "Forgot: " + "; ".join(gone) if gone else "I had nothing saved about that."


@tool("Set a reminder or timer. Give either minutes from now, or a date and time.",
      {"text": ("string", "What to remind about"),
       "minutes": ("number", "Minutes from now"),
       "at": ("string", "Local time as YYYY-MM-DD HH:MM")}, optional=("minutes", "at"))
def set_reminder(ctx, text, minutes=None, at=None):
    if at:
        try:
            when = dt.datetime.fromisoformat(at)
        except ValueError:
            return "I could not understand that time."
    elif minutes is not None:
        when = dt.datetime.now() + dt.timedelta(minutes=float(minutes))
    else:
        return "When should I remind you?"
    if when.timestamp() <= time.time():
        return "That time has already passed."
    store.add_reminder(text, when.timestamp())
    return f"Reminder set for {spoken_time(when)}: {text}."


def spoken_time(when):
    today = dt.date.today()
    day = {today: "today", today + dt.timedelta(days=1): "tomorrow"}.get(when.date(), f"{when:%d %B}")
    return f"{day} at {when:%I:%M %p}".replace("at 0", "at ")


@tool("List upcoming reminders with their ids.")
def list_reminders(ctx):
    items = [f"#{i} {text}, {spoken_time(dt.datetime.fromtimestamp(due))}" for i, text, due in store.pending_reminders()]
    return "Reminders: " + "; ".join(items) + "." if items else "No reminders."


@tool("Cancel a reminder.", {"id": ("integer", "Reminder id from list_reminders")})
def cancel_reminder(ctx, id):
    return "Cancelled." if store.cancel_reminder(int(id)) else "There is no such reminder."


@tool("Add, list or delete notes and to-dos.",
      {"action": ("string", "What to do", ["add", "list", "delete"]),
       "text": ("string", "Note text, for 'add'"), "id": ("integer", "Note id, for 'delete'")}, optional=("text", "id"))
def notes(ctx, action, text="", id=None):
    if action == "add":
        if not text.strip():
            return "What should the note say?"
        return f"Saved as note #{store.add_note(text)}."
    if action == "delete":
        return "Deleted." if id is not None and store.delete_note(int(id)) else "There is no such note."
    items = [f"#{i} {t}" for i, t in store.notes()]
    return "Notes: " + "; ".join(items) + "." if items else "No notes yet."


# ---------- Files ----------

SAFE_TO_OPEN = {".pdf", ".txt", ".md", ".csv", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".png", ".jpg",
                ".jpeg", ".gif", ".webp", ".mp3", ".wav", ".mp4", ".mkv", ".mov", ".avi"}
SKIP_FOLDERS = {"node_modules", "__pycache__", "venv", "site-packages"}
_found_files = {}


@tool("Find the user's files on Desktop, Documents and Downloads by words in the name.",
      {"words": ("string", "Words from the file name")})
def find_files(ctx, words):
    from win32com.shell import shell, shellcon
    roots = {shell.SHGetFolderPath(0, c, None, 0) for c in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PERSONAL)}
    roots.add(os.path.join(os.path.expanduser("~"), "Downloads"))
    terms, hits, deadline = words.lower().split(), [], time.time() + 6
    if not terms:
        return "Which file?"
    for root in roots:
        for folder, subfolders, files in os.walk(root):
            subfolders[:] = [s for s in subfolders if s not in SKIP_FOLDERS and not s.startswith(".")]
            hits += [os.path.join(folder, f) for f in files if all(t in f.lower() for t in terms)]
            if time.time() > deadline:
                break

    def modified(path):
        try:
            return os.path.getmtime(path)
        except OSError:
            return 0
    hits = sorted(set(hits), key=modified, reverse=True)[:6]
    _found_files.clear()
    _found_files.update({i + 1: path for i, path in enumerate(hits)})
    if not hits:
        return "No matching files."
    return "Newest first: " + "; ".join(
        f"#{i} {os.path.basename(p)} in {os.path.basename(os.path.dirname(p))}" for i, p in _found_files.items())


def _confirm_file(ctx, number):
    path = _found_files.get(int(number))
    if path and os.path.splitext(path)[1].lower() not in SAFE_TO_OPEN:
        return f"{os.path.basename(path)} may run code. Open it?"
    return None


@tool("Open a file from the last find_files result.", {"number": ("integer", "File number")}, confirm=_confirm_file)
def open_file(ctx, number):
    path = _found_files.get(int(number))
    if not path:
        return "Search for the file first."
    os.startfile(path)
    return f"Opened {os.path.basename(path)}."


def _download_name(url):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(unquote(urlparse(url).path))).strip(" .")
    return name or "download"


def _confirm_download(ctx, url):
    name = _download_name(url)
    risky = os.path.splitext(name)[1].lower() not in SAFE_TO_OPEN | {".zip"}
    return f"Download {name} from {urlparse(url).netloc}?" if risky or ctx.untrusted else None


@tool("Download a file from a direct web link into the Downloads folder.",
      {"url": ("string", "Full http(s) link to the file")}, confirm=_confirm_download)
def download_file(ctx, url):
    if urlparse(url).scheme not in ("http", "https"):
        return "That is not a valid download link."
    base, extension = os.path.splitext(os.path.join(os.path.expanduser("~"), "Downloads", _download_name(url)))
    path, number = base + extension, 1
    while os.path.exists(path):  # never replace a file the user already has
        path, number = f"{base} ({number}){extension}", number + 1
    try:
        with requests.get(url, stream=True, timeout=20) as response:
            response.raise_for_status()
            with open(path + ".part", "wb") as file:
                for chunk in response.iter_content(1 << 18):
                    if ctx.cancelled():
                        raise InterruptedError("stopped")
                    file.write(chunk)
        os.rename(path + ".part", path)
    except Exception:
        if os.path.exists(path + ".part"):
            os.remove(path + ".part")
        raise
    return f"Downloaded {os.path.basename(path)} ({os.path.getsize(path) / 2**20:.1f} MB) to Downloads."


@tool("Write text into a new file and open it in Notepad.", {"text": ("string", "Text to write")})
def write_in_notepad(ctx, text):
    from win32com.shell import shell, shellcon
    folder = os.path.join(shell.SHGetFolderPath(0, shellcon.CSIDL_PERSONAL, None, 0), "Tarang")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, dt.datetime.now().strftime("Note %Y-%m-%d %H-%M-%S.txt"))
    with open(path, "w", encoding="utf-8") as file:
        file.write(text)
    subprocess.Popen(["notepad.exe", path])
    return "Written in Notepad, and saved in Documents, Tarang folder."


# ---------- WhatsApp ----------

def find_contacts(name):
    """[(name, number)]: an exact match if there is one, otherwise every partial match."""
    name = name.lower().strip()
    if not name:
        return []
    people = list(dict.fromkeys(store.rows("SELECT name, mobile_no FROM contacts WHERE LOWER(name) LIKE ?", (f"%{name}%",))))
    return [p for p in people if p[0].lower().strip() == name] or people


def _confirm_whatsapp(ctx, contact, action, message=""):
    people = find_contacts(contact)
    if len(people) != 1 or (action == "message" and not message.strip()):
        return None  # the tool will ask for the missing detail and send nothing
    who = f"{people[0][0]} ({people[0][1]})"
    if action == "message":
        return f"Send this WhatsApp message to {who}? \"{message}\""
    return f"Start a WhatsApp {action.replace('_', ' ')} with {who}?"


@tool("Send a WhatsApp message to, or call, one saved contact.",
      {"contact": ("string", "Contact name"),
       "action": ("string", "What to do", ["message", "voice_call", "video_call"]),
       "message": ("string", "Exact message text, for 'message'")}, optional=("message",), confirm=_confirm_whatsapp)
def whatsapp(ctx, contact, action, message=""):
    import pyautogui
    import win32gui
    people = find_contacts(contact)
    if not people:
        return f"No contact matches '{contact}'."
    if len(people) > 1:
        return "Several contacts match, ask which one: " + ", ".join(p[0] for p in people[:8])
    if action == "message" and not message.strip():
        return "Ask what the message should say."
    name, number = people[0]
    number = "".join(c for c in str(number) if c.isdigit()).lstrip("0")
    if len(number) == 10:
        number = "91" + number
    # Open the exact chat by phone number instead of trusting the first search result.
    link = f"whatsapp://send?phone={number}"
    if action == "message":
        link += "&text=" + quote(message)
    try:
        os.startfile(link)
    except OSError:
        return "WhatsApp Desktop is not installed."

    def whatsapp_in_front():
        return "whatsapp" in win32gui.GetWindowText(win32gui.GetForegroundWindow()).lower()
    deadline = time.time() + 15
    while not whatsapp_in_front():
        if time.time() > deadline:
            return "WhatsApp did not come to the front, so nothing was sent."
        time.sleep(0.3)
    time.sleep(3)  # let the chat load
    if not whatsapp_in_front():
        return "Another window took focus, so nothing was sent."
    if action == "message":
        pyautogui.press("enter")
        return f"Pressed send on the message to {name}."
    pyautogui.hotkey("ctrl", "shift", "v" if action == "video_call" else "c")
    return f"Asked WhatsApp to start the call with {name}."
