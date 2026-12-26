"""Speech output: natural neural voices, with the offline Windows voice as backup.

Speech can be interrupted at any time with stop().
Choose a voice in Settings. Before that, HEYDUDE_VOICE decides: offline keeps all speech on this PC; any edge-tts voice name also works.
TTS_PROVIDER=kokoro with DEEPINFRA_API_KEY uses the paid Kokoro voice (text goes to DeepInfra).
"""
import ctypes
import os
import re
import tempfile
import threading
import time
import uuid

DEFAULT_VOICE = "en-IN-PrabhatNeural"
VOICES = {
    "en-IN-PrabhatNeural": "Prabhat, Indian male",
    "en-IN-NeerjaExpressiveNeural": "Neerja, Indian female",
    "en-US-AndrewMultilingualNeural": "Andrew, American male",
    "en-US-AvaMultilingualNeural": "Ava, American female",
    "offline": "Windows voice, works without internet",
}
HINDI_MALE, HINDI_FEMALE = "hi-IN-MadhurNeural", "hi-IN-SwaraNeural"

_speak_lock = threading.Lock()
_generation = 0          # stop() bumps this; anything started earlier goes quiet
_neural_retry_at = 0.0   # after a network failure, use the offline voice for a while
_kokoro_retry_at = 0.0


def chosen():
    from Backend import store
    return store.setting("voice", "") or os.getenv("HEYDUDE_VOICE") or DEFAULT_VOICE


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


def _speak_neural(text, generation):
    import edge_tts
    voice = chosen()
    if re.search(r"[\u0900-\u097F]", text):
        voice = HINDI_FEMALE if re.search("Neerja|Ava", voice) else HINDI_MALE
    path = os.path.join(tempfile.gettempdir(), f"heydude_{uuid.uuid4().hex}.mp3")
    try:
        for left in (1, 0):  # the service sometimes drops a connection; a second try usually works
            try:
                edge_tts.Communicate(text, voice, rate="+8%", connect_timeout=5, receive_timeout=15).save_sync(path)
                break
            except Exception:
                if not left or generation != _generation:
                    raise
        if generation == _generation:
            _play(path, generation)
    finally:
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
        if not offline and time.time() >= _neural_retry_at:
            try:
                _speak_neural(text, generation)
                return
            except Exception as e:
                print(f"⚠️  Neural voice unavailable, using the offline voice: {e}")
                _neural_retry_at = time.time() + 20
        try:
            _speak_offline(text, generation)
        except Exception as e:
            print(f"⚠️  Could not speak: {e}")
