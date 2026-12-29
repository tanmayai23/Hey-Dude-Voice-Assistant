"""Speech output: a natural voice on this laptop, or online neural voices. The Windows voice is the last resort.

Speech can be interrupted at any time with stop().
Choose a voice in Settings. Before that, HEYDUDE_VOICE decides: offline keeps all speech on this PC; any edge-tts voice name also works.
TTS_PROVIDER=kokoro with DEEPINFRA_API_KEY uses the paid Kokoro voice (text goes to DeepInfra).
"""
import asyncio
import concurrent.futures
import ctypes
import hashlib
import os
import re
import tempfile
import threading
import time
import uuid

from Backend import laptop_voice, models

DEFAULT_VOICE = "laptop-male"
UNTIL_READY = {"laptop-male": "en-IN-PrabhatNeural", "laptop-female": "en-IN-NeerjaExpressiveNeural"}  # while it downloads
VOICES = {
    "laptop-male": "Male, fast and private (runs on this laptop)",
    "laptop-female": "Female, fast and private (runs on this laptop)",
    "en-IN-PrabhatNeural": "Prabhat, Indian male (online)",
    "en-IN-NeerjaExpressiveNeural": "Neerja, Indian female (online)",
    "en-US-AndrewMultilingualNeural": "Andrew, American male (online)",
    "en-US-AvaMultilingualNeural": "Ava, American female (online)",
    "offline": "Windows voice, basic",
}
HINDI_MALE, HINDI_FEMALE = "hi-IN-MadhurNeural", "hi-IN-SwaraNeural"

_speak_lock = threading.Lock()
_generation = 0          # stop() bumps this; anything started earlier goes quiet
_neural_retry_at = 0.0   # after a network failure, use the offline voice for a while
_kokoro_retry_at = 0.0


def chosen():
    from Backend import store
    return store.setting("voice", "") or os.getenv("HEYDUDE_VOICE") or DEFAULT_VOICE


def _local():
    """True if the laptop voice is the one to use, and it can."""
    return chosen() in UNTIL_READY and laptop_voice.ready()


def stop():
    global _generation
    _generation += 1


def clean(text):
    """Remove markdown, links and emoji, which sound terrible when read aloud."""
    text = re.sub(r"```.*?```", " (code is on the screen) ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#`>|~]", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _mci(command):
    buffer = ctypes.create_unicode_buffer(128)
    error = ctypes.windll.winmm.mciSendStringW(command, buffer, 127, None)
    if error:
        raise OSError(f"audio playback error {error}")
    return buffer.value


def _play(path, generation):
    alias = "heydude" + uuid.uuid4().hex[:8]
    _mci(f'open "{path}" type mpegvideo alias {alias}')
    try:
        _mci(f"play {alias}")
        while generation == _generation and _mci(f"status {alias} mode") == "playing":
            time.sleep(0.04)
    finally:
        _mci(f"close {alias}")


def _speak_kokoro(text, generation):
    import requests
    response = requests.post("https://api.deepinfra.com/v1/openai/audio/speech", timeout=(5, 20),
                             headers={"Authorization": f"Bearer {os.getenv('DEEPINFRA_API_KEY')}"},
                             json={"model": "hexgrad/Kokoro-82M", "input": text, "response_format": "mp3",
                                   "voice": os.getenv("KOKORO_VOICE") or "af_heart"})
    response.raise_for_status()
    path = os.path.join(tempfile.gettempdir(), f"heydude_{uuid.uuid4().hex}.mp3")
    try:
        with open(path, "wb") as file:
            file.write(response.content)
        if generation == _generation:
            _play(path, generation)
    finally:
        if os.path.exists(path):
            os.remove(path)


def _speaker():
    """The laptop voice that is, or is closest to, the chosen one."""
    voice = chosen()
    return voice if voice in UNTIL_READY else "laptop-female" if re.search("Neerja|Ava", voice) else "laptop-male"


def _voice_for(text):
    voice = chosen()
    if _local():
        return voice
    voice = UNTIL_READY.get(voice, voice)
    if re.search(r"[\u0900-\u097F]", text):
        return HINDI_FEMALE if re.search("Neerja|Ava", voice) else HINDI_MALE
    return voice


def _record(text, path, wanted=lambda: True, patience=9):
    """Have the neural voice read text into a file. Usually takes about a second.

    The service sometimes drops a connection or stalls. A second try usually works; patience is the seconds each may take.
    """
    import edge_tts
    for left in (1, 0):
        try:
            reading = edge_tts.Communicate(text, _voice_for(text), rate="+8%", connect_timeout=4, max_retries=0)
            return asyncio.run(asyncio.wait_for(reading.save(path), patience))
        except Exception as e:
            if not left or not wanted():
                raise OSError(str(e) or "it took too long") from e


def _kept(text):
    """Where the recording of a phrase that is said often is kept."""
    name = hashlib.sha256(f"{_voice_for(text)}|{text}".encode()).hexdigest()[:20]
    return os.path.join(models.folder("phrases"), name + (".wav" if _local() else ".mp3"))


def prepare(phrases):
    """Get the voice ready and record phrases in the background, so they can be said at once, even without internet."""
    def work():
        if chosen() in UNTIL_READY:
            try:
                laptop_voice.load()
            except Exception as e:
                print(f"⚠️  The laptop voice is not available, using the online one: {e}")
        if chosen().lower() == "offline":
            return
        for text in map(clean, phrases):
            path = _kept(text)
            if os.path.exists(path):
                continue
            part = f"{path}.{uuid.uuid4().hex[:6]}"
            for wait in (5, 60, 0):  # the service may be busy; there is no hurry
                try:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    laptop_voice.record(text, part, _speaker()) if _local() else _record(text, part)
                    os.replace(part, path)
                    break
                except OSError as e:
                    print(f"⚠️  Could not prepare “{text}”: {str(e)[:80]}")
                    time.sleep(wait)
            if os.path.exists(part):
                os.remove(part)
    threading.Thread(target=work, daemon=True).start()


def pieces(text):
    """Sentences to record one by one: the first is short, so speech starts soon; very short ones are joined."""
    out = []
    sentences = re.split(r"(?<=[.!?।])\s+", text)
    if len(sentences[0]) > 45:  # a long start is cut at a comma, so it can be heard sooner
        sentences[:1] = re.split(r"(?<=.{12}[,;:])\s+(?=.{12})", sentences[0], maxsplit=1)
    for sentence in sentences:
        if len(out) > 1 and len(out[-1]) + len(sentence) < 160 or out and len(out[-1]) < 12:
            out[-1] += " " + sentence
        else:
            out.append(sentence)
    return out


class _Unsaid(Exception):
    """The neural voice failed; text is what is still to be said."""
    def __init__(self, text, reason):
        super().__init__(reason)
        self.text = text


def _speak_neural(text, generation, local=False):
    """Play each sentence while the next ones are being recorded."""
    parts, paths = pieces(text), []
    wanted = lambda: generation == _generation  # noqa: E731

    def record(part, patience):
        path = os.path.join(tempfile.gettempdir(), f"heydude_{uuid.uuid4().hex}.{'wav' if local else 'mp3'}")
        paths.append(path)
        if wanted() and local:
            laptop_voice.record(part, path, _speaker())
        elif wanted():
            _record(part, path, wanted, patience)
        return path
    pool = concurrent.futures.ThreadPoolExecutor(1 if local else 2)
    try:
        jobs = [pool.submit(record, part, 9 if i else 3.5) for i, part in enumerate(parts)]  # silence at the start feels longest
        for i, job in enumerate(jobs):
            try:
                path = job.result()
                if not wanted():
                    return
                _play(path, generation)
            except Exception as e:
                raise _Unsaid(" ".join(parts[i:]), e) from e
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        threading.Thread(target=_remove, args=(pool, paths), daemon=True).start()


def _remove(pool, paths):
    pool.shutdown(wait=True)  # a cancelled sentence may still be on its way
    for path in paths:
        try:
            os.remove(path)
        except OSError:
            pass


def _speak_offline(text, generation):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        engine = win32com.client.Dispatch("SAPI.SpVoice")
        engine.Speak(text, 1)  # 1 = return immediately
        while not engine.WaitUntilDone(40):
            if generation != _generation:
                engine.Speak("", 3)  # 3 = async + discard what is queued
                break
        engine = None
    finally:
        pythoncom.CoUninitialize()


def speak(text):
    """Speak and wait until finished or interrupted. Never raises."""
    global _neural_retry_at, _kokoro_retry_at
    text = clean(str(text or ""))
    if not text:
        return
    generation = _generation
    with _speak_lock:
        if generation != _generation:
            return
        offline = chosen().lower() == "offline"
        kokoro = (os.getenv("TTS_PROVIDER") or "").lower() == "kokoro" and os.getenv("DEEPINFRA_API_KEY")
        if kokoro and not offline and time.time() >= _kokoro_retry_at:
            try:
                _speak_kokoro(text, generation)
                return
            except Exception as e:
                print(f"⚠️  Kokoro voice unavailable: {e}")
                _kokoro_retry_at = time.time() + 120
        if not offline and os.path.exists(_kept(text)):
            try:
                return _play(_kept(text), generation)
            except OSError as e:
                print(f"⚠️  {e}")
        if _local():
            try:
                return _speak_neural(text, generation, local=True)
            except Exception as e:
                print(f"⚠️  The laptop voice failed: {e}")
                text = getattr(e, "text", text)
        elif not offline and time.time() >= _neural_retry_at:
            try:
                _speak_neural(text, generation)
                return
            except Exception as e:
                print(f"⚠️  The online voice is unavailable, using one on this laptop: {str(e)[:120]}")
                _neural_retry_at = time.time() + 20
                text = getattr(e, "text", text)
                if generation != _generation:
                    return
                if os.path.isdir(laptop_voice.folder()):  # it was downloaded earlier, and sounds better than Windows
                    try:
                        laptop_voice.load()
                        return _speak_neural(text, generation, local=True)
                    except Exception as e:
                        print(f"⚠️  The laptop voice failed: {e}")
                        text = getattr(e, "text", text)
        if generation != _generation:
            return
        try:
            _speak_offline(text, generation)
        except Exception as e:
            print(f"⚠️  Could not speak: {e}")
