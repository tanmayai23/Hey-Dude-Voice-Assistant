"""Local storage for memories, notes and reminders (same SQLite file as the rest of the app)."""
import os
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.getenv("HEYDUDE_DB") or os.path.join(ROOT, "HeyDude.db")

_ready = set()
_ready_lock = threading.Lock()


@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    try:
        with _ready_lock:
            if DB_PATH not in _ready:
                con.executescript("""
                    CREATE TABLE IF NOT EXISTS memories(
                        id INTEGER PRIMARY KEY, fact TEXT UNIQUE, created REAL);
                    CREATE TABLE IF NOT EXISTS notes(
                        id INTEGER PRIMARY KEY, text TEXT, created REAL);
                    CREATE TABLE IF NOT EXISTS reminders(
                        id INTEGER PRIMARY KEY, text TEXT, due REAL, done INTEGER DEFAULT 0);
                    CREATE TABLE IF NOT EXISTS settings(
                        key TEXT PRIMARY KEY, value TEXT);
                    -- also made by database.py, which fills them; here so a fresh install works without it
                    CREATE TABLE IF NOT EXISTS sys_commands(
                        id INTEGER PRIMARY KEY, name VARCHAR(100) UNIQUE, path VARCHAR(1000));
                    CREATE TABLE IF NOT EXISTS web_commands(
                        id INTEGER PRIMARY KEY, name VARCHAR(100) UNIQUE, url VARCHAR(1000));
                    CREATE TABLE IF NOT EXISTS contacts(
                        id INTEGER PRIMARY KEY AUTOINCREMENT, name VARCHAR(200), mobile_no VARCHAR(255), email VARCHAR(255));
                """)
                _ready.add(DB_PATH)
        with con:  # commit on success, roll back on error
            yield con
    finally:
        con.close()


def rows(sql, args=()):
    with db() as con:
        return con.execute(sql, args).fetchall()


def add_memory(fact):
    with db() as con:
        con.execute("INSERT OR IGNORE INTO memories(fact, created) VALUES (?, ?)", (fact.strip(), time.time()))


def memories(limit=40):
    return [r[0] for r in rows("SELECT fact FROM memories ORDER BY id DESC LIMIT ?", (limit,))]


def forget(text):
    """Delete memories containing the text; returns what was deleted."""
    text = text.strip().lower()
    if not text:
        return []
    with db() as con:
        hits = [r for r in con.execute("SELECT id, fact FROM memories") if text in r[1].lower()]
        con.executemany("DELETE FROM memories WHERE id = ?", [(h[0],) for h in hits])
    return [h[1] for h in hits]


def add_note(text):
    with db() as con:
        return con.execute("INSERT INTO notes(text, created) VALUES (?, ?)", (text.strip(), time.time())).lastrowid


def notes(limit=30):
    return rows("SELECT id, text FROM notes ORDER BY id DESC LIMIT ?", (limit,))


def delete_note(note_id):
    with db() as con:
        return con.execute("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount > 0


def add_reminder(text, due):
    with db() as con:
        return con.execute("INSERT INTO reminders(text, due) VALUES (?, ?)", (text.strip(), due)).lastrowid


def pending_reminders():
    return rows("SELECT id, text, due FROM reminders WHERE done = 0 ORDER BY due")


def cancel_reminder(reminder_id):
    with db() as con:
        return con.execute("UPDATE reminders SET done = 1 WHERE id = ? AND done = 0", (reminder_id,)).rowcount > 0


def take_due_reminders():
    """Return reminders that are due now and mark them done, so each one fires once."""
    with db() as con:
        due = con.execute("SELECT id, text, due FROM reminders WHERE done = 0 AND due <= ?", (time.time(),)).fetchall()
        con.executemany("UPDATE reminders SET done = 1 WHERE id = ?", [(d[0],) for d in due])
    return due


# ---------- The assistant's name ----------

DEFAULT_NAME = "Hey Dude"
MAX_NAME = 20


def setting(key, default=None):
    found = rows("SELECT value FROM settings WHERE key = ?", (key,))
    return found[0][0] if found else default


def save_setting(key, value):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, value))


def clean_name(name):
    """Letters, numbers, spaces, hyphens and apostrophes in any language; "" if nothing usable is left."""
    kept = "".join(c for c in str(name or "") if unicodedata.category(c)[0] in "LMN" or c in " -'")
    kept = re.sub(r"\s+", " ", kept).strip(" -'")[:MAX_NAME].strip(" -'")
    return kept if any(c.isalnum() for c in kept) else ""


def named():
    """True once the user has chosen a name on the welcome screen."""
    return setting("assistant_name") is not None


def assistant_name():
    return setting("assistant_name", DEFAULT_NAME)


def set_assistant_name(name):
    """Save the name; returns it as saved, or "" if it is not usable."""
    name = clean_name(name)
    if name:
        save_setting("assistant_name", name)
    return name


def call_name():
    """What follows "hey": "Hey Dude" -> "dude", "Nova" -> "nova"."""
    name = assistant_name().lower()
    return re.sub(r"^(?:hey|hi|ok|okay) (?=\S)", "", name)


GREETINGS = {"hey", "hai", "hi", "ok", "okay"}


def _sound(word):
    """A rough spelling by sound: speech recognition writes "Dudo" as dudu, dudho or "do do"."""
    word = re.sub(r"(?<=[bcdgjkpt])h", "", word.lower())
    word = re.sub(r"[ou]+", "u", re.sub(r"[eiy]+", "i", word))
    return re.sub(r"(.)\1+", r"\1", word)


def after_wake(text):
    """What was said after the name ("" if nothing), or None if the assistant was not called.

    "Hey <name>" counts anywhere, the name alone only as the first word. "Hey dude" always works.
    """
    text = text or ""
    words = list(re.finditer(r"[^\s,.!?]+", text))
    name = _sound(call_name().replace(" ", ""))
    for i in range(len(words)):
        greeted = words[i][0].lower() in GREETINGS
        if not greeted and i:
            continue
        start = i + 1 if greeted else i
        for end in range(start + 1, min(start + 4, len(words)) + 1):
            called = "".join(w[0] for w in words[start:end])
            if _sound(called) == name or (greeted and called.lower() in ("dude", "dud")):
                return text[words[end - 1].end():].strip(" ,.!?")
    return None


# ---------- The keyboard shortcut ----------

DEFAULT_SHORTCUT = "Ctrl+Alt+D"


def shortcut():
    return setting("shortcut", DEFAULT_SHORTCUT)


def profile():
    try:
        found = rows("SELECT name, city FROM profile WHERE id = 1")
    except sqlite3.OperationalError:  # table is created the first time the profile is opened
        found = []
    return {"name": found[0][0] or "", "city": found[0][1] or ""} if found else {"name": "", "city": ""}
