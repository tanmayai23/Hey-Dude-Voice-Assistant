"""Saved chats: kept in a database file on this PC, and managed from the sidebar.

The file lives in %LOCALAPPDATA%\\HeyDude, not in the project folder, because OneDrive and similar
services copy folders such as the Desktop to their servers and this one they leave alone.
"""
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

import eel

from Backend import store

TITLE_LENGTH = 60
current = None  # id of the open chat; None is a new chat, saved once something is asked

_ready = set()
_ready_lock = threading.Lock()


def path():
    if os.getenv("HEYDUDE_DB"):  # tests
        return os.environ["HEYDUDE_DB"] + ".chats"
    folder = os.path.join(os.environ["LOCALAPPDATA"], "HeyDude")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "chats.db")


@contextmanager
def db():
    file = path()
    con = sqlite3.connect(file, timeout=10)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA secure_delete = ON")  # overwrite deleted chats instead of only unlinking them
        with _ready_lock:
            if file not in _ready:
                con.executescript("""
                    CREATE TABLE IF NOT EXISTS chats(
                        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, updated REAL, pinned INTEGER DEFAULT 0);
                    CREATE TABLE IF NOT EXISTS messages(
                        id INTEGER PRIMARY KEY AUTOINCREMENT, chat INTEGER REFERENCES chats(id) ON DELETE CASCADE,
                        role TEXT, text TEXT, created REAL);
                    CREATE INDEX IF NOT EXISTS messages_by_chat ON messages(chat);
                """)
                if "files" not in [c[1] for c in con.execute("PRAGMA table_info(messages)")]:
                    con.execute("ALTER TABLE messages ADD COLUMN files TEXT")  # added later; JSON, see files.py
                _ready.add(file)
        with con:  # commit on success, roll back on error
            yield con
    finally:
        con.close()


def _title(text):
    text = " ".join(str(text or "").split())
    if len(text) > TITLE_LENGTH:
        text = text[:TITLE_LENGTH].rsplit(" ", 1)[0] + "…"
    return text[:1].upper() + text[1:]


def add_question(text, files=()):
    """Save what the user said in the open chat, starting one if needed. Returns the chat's id."""
    global current
    now = time.time()
    with db() as con:
        if not con.execute("UPDATE chats SET updated = ? WHERE id = ?", (now, current)).rowcount:
            current = con.execute("INSERT INTO chats(title, updated) VALUES (?, ?)", (_title(text), now)).lastrowid
        con.execute("INSERT INTO messages(chat, role, text, created, files) VALUES (?, 'user', ?, ?, ?)",
                    (current, text, now, json.dumps(files) if files else None))
    return current


def add_answer(chat, text, files=()):
    """Save a reply, unless its chat was deleted meanwhile."""
    now = time.time()
    with db() as con:
        if con.execute("UPDATE chats SET updated = ? WHERE id = ?", (now, chat)).rowcount:
            con.execute("INSERT INTO messages(chat, role, text, created, files) VALUES (?, 'assistant', ?, ?, ?)",
                        (chat, text, now, json.dumps(files) if files else None))


def messages(chat):
    with db() as con:
        return con.execute("SELECT role, text FROM messages WHERE chat = ? ORDER BY id", (chat,)).fetchall()


def files_of(chat, role="%"):
    """Files in one chat, or in every chat when it is None, oldest first."""
    with db() as con:
        found = con.execute("SELECT files FROM messages WHERE files IS NOT NULL AND (? IS NULL OR chat = ?) AND role LIKE ? ORDER BY id",
                            (chat, chat, role)).fetchall()
    return [file for (saved,) in found for file in json.loads(saved)]


def file_ids():
    return {file["id"] for file in files_of(None)}


def exchanges(chat, limit=10):
    """The last answered questions as [(question, answer)], so the AI can pick up an old chat."""
    said, pairs = messages(chat), []
    for (role, text), (next_role, answer) in zip(said, said[1:]):
        if role == "user" and next_role == "assistant":
            pairs.append((text[:2000], answer[:2000]))
    return pairs[-limit:]


# ---------- For the sidebar ----------

@eel.expose
def get_chats(search=""):
    """The open chat's id and the list, newest first. A search looks in titles and messages."""
    words = str(search or "").strip()
    like = "%" + words.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with db() as con:
        found = con.execute("""
            SELECT id, title, updated, pinned FROM chats WHERE ? = '%%' OR title LIKE ? ESCAPE '\\'
            OR id IN (SELECT chat FROM messages WHERE text LIKE ? ESCAPE '\\') ORDER BY updated DESC""",
                            (like, like, like)).fetchall()
    return {"current": current,
            "chats": [{"id": i, "title": t, "updated": u, "pinned": bool(p)} for i, t, u, p in found]}


@eel.expose
def open_chat(chat):
    """Continue a saved chat. Returns its messages, or None if it no longer exists."""
    global current
    with db() as con:
        if not con.execute("SELECT 1 FROM chats WHERE id = ?", (chat,)).fetchone():
            return None
    if chat != current:
        _stop()
        current = chat
    with db() as con:
        said = con.execute("SELECT role, text, files FROM messages WHERE chat = ? ORDER BY id", (chat,)).fetchall()
    return [{"role": role, "text": text, "files": json.loads(files or "[]")} for role, text, files in said]


@eel.expose
def rename_chat(chat, title):
    title = _title(title)
    if title:
        with db() as con:
            con.execute("UPDATE chats SET title = ? WHERE id = ?", (title, chat))
    return title


@eel.expose
def pin_chat(chat, pinned):
    with db() as con:
        con.execute("UPDATE chats SET pinned = ? WHERE id = ?", (1 if pinned else 0, chat))


@eel.expose
def delete_chat(chat=None):
    """Delete one chat, or every chat when called without one."""
    global current
    if chat is None or chat == current:
        _stop()
        current = None
    from Backend import files  # which needs this module
    gone = [files.path(file["id"]) for file in files_of(chat)]
    with db() as con:
        con.execute("DELETE FROM chats WHERE ? IS NULL OR id = ?", (chat, chat))
    for path in filter(None, gone):
        os.remove(path)


@eel.expose
def import_history(items):
    """Bring in the flat history of earlier versions. A pause of half an hour starts another chat."""
    chat, last = None, 0
    with db() as con:
        for item in sorted(items, key=lambda i: i["time"]):
            text, when = str(item["text"]).strip(), float(item["time"])
            if not text:
                continue
            if chat is None or when - last > 1800:
                chat = con.execute("INSERT INTO chats(title, updated) VALUES (?, ?)", (_title(text), when)).lastrowid
            con.execute("INSERT INTO messages(chat, role, text, created) VALUES (?, ?, ?, ?)",
                        (chat, "assistant" if item["answer"] else "user", text, when))
            con.execute("UPDATE chats SET updated = ? WHERE id = ?", (when, chat))
            last = when
    return True


@eel.expose
def get_saved(kind):
    """What the Scheduled and Notes pages of the sidebar list."""
    if kind == "scheduled":
        return [{"id": i, "text": text, "due": due} for i, text, due in store.pending_reminders()]
    return [{"id": i, "text": text} for i, text in store.notes(200)]


@eel.expose
def remove_saved(kind, item):
    return store.cancel_reminder(item) if kind == "scheduled" else store.delete_note(item)


def _stop():
    from Backend.command import stop_assistant  # command imports the agent, which imports this
    stop_assistant()
