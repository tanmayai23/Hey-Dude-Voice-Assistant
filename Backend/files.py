"""Files added to a question: checked, made small and kept next to the saved chats on this PC.

Pictures become JPEGs, documents become plain text and PDFs stay as they are. Deleting a chat deletes its files.
"""
import io
import json
import os
import re
import threading
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile

import bottle
import eel
import requests

from Backend import chats

MAX_FILES = 5
MAX_UPLOAD = 20 * 2**20
MAX_TOGETHER = 14 * 2**20  # what Gemini accepts in one request, less the encoding
MAX_TEXT = 200_000  # characters
KINDS = {".jpg": "image", ".png": "image", ".svg": "image", ".pdf": "pdf", ".txt": "text"}
STORED = re.compile(r"[0-9a-f]{32}(\.jpg|\.png|\.svg|\.pdf|\.txt)")
PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".ico"}


class Unusable(Exception):
    """The file cannot be added; the message is safe to show the user."""


def folder():
    path = os.path.join(os.path.dirname(chats.path()), "files")
    os.makedirs(path, exist_ok=True)
    return path


def path(file_id):
    """Where a stored file is, or None. Only ids made here are accepted, so no other file can be reached."""
    found = os.path.join(folder(), file_id) if STORED.fullmatch(str(file_id)) else ""
    return found if os.path.isfile(found) else None


def save(name, data, extension):
    file_id = uuid.uuid4().hex + extension
    with open(os.path.join(folder(), file_id), "wb") as file:
        file.write(data)
    return {"id": file_id, "name": str(name)[:120], "kind": KINDS[extension]}


def read(file_id):
    with open(path(file_id), "rb") as file:
        return file.read()


def add(name, data):
    """Store a file the user chose. Returns {"id", "name", "kind"} or raises Unusable."""
    name = os.path.basename(str(name).replace("\\", "/")) or "file"
    kind = os.path.splitext(name)[1].lower()
    if not data:
        raise Unusable(f"{name} is empty.")
    if len(data) > MAX_UPLOAD:
        raise Unusable(f"{name} is too big. The limit is 20 MB.")
    if kind in PICTURES:
        return save(name, _picture(name, data), ".jpg")
    if data[:5] == b"%PDF-":
        if len(data) > MAX_TOGETHER:
            raise Unusable(f"{name} is too big. The limit for a PDF is 14 MB.")
        return save(name, data, ".pdf")
    if kind in OFFICE:
        try:
            text = OFFICE[kind](zipfile.ZipFile(io.BytesIO(data)))
        except Unusable:
            raise
        except Exception as e:
            raise Unusable(f"I could not read {name}. It may be damaged or have a password.") from e
    else:
        text = _plain(name, data)
    if not text.strip():
        raise Unusable(f"I found no text in {name}.")
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n[The rest of this file was left out because it is very long.]"
    return save(name, text.encode("utf-8", "replace"), ".txt")


def _picture(name, data):
    from PIL import Image, ImageOps
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        if image.mode in ("RGBA", "LA", "P"):  # see-through parts would turn black
            image = image.convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
        image = image.convert("RGB")
    except Exception as e:
        raise Unusable(f"I could not open the picture {name}.") from e
    image.thumbnail((1600, 1600))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)  # also drops hidden details such as where a photo was taken
    return out.getvalue()


def _plain(name, data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:8000]:
        raise Unusable(f"I can't read {name}. Try a picture, PDF, Word, Excel, PowerPoint or text file.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


# ---------- Word, PowerPoint and Excel files are zipped XML ----------

def _xml(archive, name):
    if archive.getinfo(name).file_size > 50 * 2**20:
        raise Unusable("That file is too big to read.")
    return ET.fromstring(archive.read(name))


def _tag(node):
    return node.tag.rsplit("}", 1)[-1]


def _paragraphs(root):
    lines = []
    for paragraph in (n for n in root.iter() if _tag(n) == "p"):
        lines.append("".join(n.text or "" if _tag(n) == "t" else "\t" if _tag(n) == "tab" else "" for n in paragraph.iter()))
    return "\n".join(lines)


def _numbered(archive, pattern):
    found = [(int(m[1]), m[0]) for m in (re.fullmatch(pattern, n) for n in archive.namelist()) if m]
    return [name for _, name in sorted(found)]


def _word(archive):
    return _paragraphs(_xml(archive, "word/document.xml"))


def _slides(archive):
    return "\n\n".join(f"Slide {i}\n{_paragraphs(_xml(archive, name))}"
                       for i, name in enumerate(_numbered(archive, r"ppt/slides/slide(\d+)\.xml"), 1))


def _sheets(archive):
    shared = []
    if "xl/sharedStrings.xml" in archive.namelist():
        shared = ["".join(n.text or "" for n in item.iter() if _tag(n) == "t") for item in _xml(archive, "xl/sharedStrings.xml")]
    sheets = []
    for number, name in enumerate(_numbered(archive, r"xl/worksheets/sheet(\d+)\.xml"), 1):
        lines = [f"Sheet {number}"]
        for row in (n for n in _xml(archive, name).iter() if _tag(n) == "row"):
            cells = []
            for cell in row:
                value = "".join(n.text or "" for n in cell.iter() if _tag(n) in ("v", "t"))
                if value:
                    cells.append(cell.get("r", "") + "=" + (shared[int(value)] if cell.get("t") == "s" else value))
            lines.append(" | ".join(cells))
        sheets.append("\n".join(lines))
    return "\n\n".join(sheets)


OFFICE = {".docx": _word, ".pptx": _slides, ".xlsx": _sheets}


# ---------- Between a question and the AI ----------

def chosen(items):
    """The files of a question as the window sent them, without anything that is not stored here."""
    found = []
    for item in (items or [])[:MAX_FILES]:
        if path(item.get("id")):
            extension = os.path.splitext(item["id"])[1]
            found.append({"id": item["id"], "name": str(item.get("name") or "file")[:120], "kind": KINDS[extension]})
    return found


def too_big(items):
    return sum(os.path.getsize(path(i["id"])) for i in items) > MAX_TOGETHER


def sweep():
    """At start: remove files that were added but never sent."""
    used = chats.file_ids()
    for name in os.listdir(folder()):
        if STORED.fullmatch(name) and name not in used:
            os.remove(os.path.join(folder(), name))


# ---------- For the window ----------

def _from_the_app():
    """Other websites open in a browser on this PC must not be able to add files."""
    host = bottle.request.get_header("Host") or ""
    return host.split(":")[0] in ("localhost", "127.0.0.1") and bottle.request.get_header("Origin") == f"http://{host}"


@bottle.post("/upload")
def upload():
    bottle.response.content_type = "application/json"
    if not _from_the_app():
        bottle.response.status = 403
        return json.dumps({"error": "Not allowed."})
    name = bottle.request.query.getunicode("name") or "file"
    if bottle.request.content_length > MAX_UPLOAD:
        return json.dumps({"error": f"{name} is too big. The limit is 20 MB."})
    try:
        return json.dumps(add(name, bottle.request.body.read()))
    except Unusable as e:
        return json.dumps({"error": str(e)})


@bottle.get("/files/<file_id>")
def download(file_id):
    if not path(file_id):
        return bottle.HTTPError(404, "No such file")
    response = bottle.static_file(file_id, root=folder(), mimetype="image/svg+xml" if file_id.endswith(".svg") else "auto")
    response.set_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
    response.set_header("X-Content-Type-Options", "nosniff")
    return response


@eel.expose
def discard_file(file_id):
    """The user took a file off a question that was not sent."""
    if path(file_id) and file_id not in chats.file_ids():
        os.remove(path(file_id))


def _in_background(work):
    """Run slow work without freezing the window, then hand it the file or say what went wrong."""
    from Backend import agent

    def run():
        try:
            agent.ui("fileReady", work())
        except Unusable as e:
            agent.ui("fileFailed", str(e))
        except Exception as e:
            print(f"❌ Could not add a file: {type(e).__name__}: {e}")
            agent.ui("fileFailed", "That did not work. Please try again.")
    threading.Thread(target=run, daemon=True).start()


@eel.expose
def add_screen():
    """A picture of the screen without this app's own window in the way."""
    def work():
        import win32con
        import win32gui
        from PIL import ImageGrab

        from Backend import desktop
        windows = [w for w in desktop.windows() if not win32gui.IsIconic(w)]
        for window in windows:
            win32gui.ShowWindow(window, win32con.SW_MINIMIZE)
        try:
            time.sleep(0.6)  # let the window finish leaving
            out = io.BytesIO()
            ImageGrab.grab().save(out, "PNG")
        finally:
            for window in windows:
                win32gui.ShowWindow(window, win32con.SW_RESTORE)
        return add("Screenshot.png", out.getvalue())
    _in_background(work)


@eel.expose
def add_clipboard():
    """What was copied: a picture, files, or text."""
    def work():
        import pyperclip
        from PIL import ImageGrab
        copied = ImageGrab.grabclipboard()
        if isinstance(copied, list):
            files = [f for f in copied if os.path.isfile(f)]
            if not files:
                raise Unusable("Copy a file, not a folder.")
            if os.path.getsize(files[0]) > MAX_UPLOAD:
                raise Unusable(f"{os.path.basename(files[0])} is too big. The limit is 20 MB.")
            with open(files[0], "rb") as file:
                return add(files[0], file.read())
        if copied is not None:
            out = io.BytesIO()
            copied.save(out, "PNG")
            return add("Copied picture.png", out.getvalue())
        text = pyperclip.paste()
        if not text.strip():
            raise Unusable("Nothing is copied. Copy some text, a picture or a file first.")
        return add("Copied text.txt", text.encode())
    _in_background(work)


# ---------- Google Drive ----------

DRIVE = re.compile(r"https://(?:drive|docs)\.google\.com/(?:(document|spreadsheets|presentation)/d/|file/d/|(?:open|uc)\?(?:.*&)?id=)([\w-]{20,})")
EXPORT = {"document": ("document/d/{}/export?format=docx", ".docx"),
          "spreadsheets": ("spreadsheets/d/{}/export?format=xlsx", ".xlsx"),
          "presentation": ("presentation/d/{}/export/pptx", ".pptx")}
PRIVATE = "Google says that file is private. In Drive choose Share, then “Anyone with the link”, or download it and use Upload files."


def from_drive(link):
    found = DRIVE.match(str(link).strip())
    if not found:
        raise Unusable("That is not a Google Drive file link.")
    kind, file_id = found[1], found[2]
    if kind:
        url, extension = "https://docs.google.com/" + EXPORT[kind][0].format(file_id), EXPORT[kind][1]
    else:
        url, extension = f"https://drive.google.com/uc?export=download&id={file_id}", ""
    try:
        with requests.get(url, stream=True, timeout=20) as response:
            if response.status_code in (401, 403, 404) or "text/html" in response.headers.get("Content-Type", ""):
                raise Unusable(PRIVATE)
            response.raise_for_status()
            data = b""
            for chunk in response.iter_content(1 << 18):
                data += chunk
                if len(data) > MAX_UPLOAD:
                    raise Unusable("That file is too big. The limit is 20 MB.")
            described = response.headers.get("Content-Disposition", "")
    except requests.RequestException as e:
        raise Unusable("I could not reach Google Drive. Check your internet.") from e
    name = re.search(r"filename\*=UTF-8''([^;]+)", described) or re.search(r'filename="([^"]+)"', described)
    name = requests.utils.unquote(name[1]) if name else "Drive file"
    return add(name if not extension or name.endswith(extension) else name + extension, data)


@eel.expose
def add_drive(link):
    _in_background(lambda: from_drive(link))
