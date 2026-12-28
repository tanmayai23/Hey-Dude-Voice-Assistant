"""Hears "Hey" and the assistant's name on this laptop. No sound leaves it until the name is heard.

The detector (sherpa-onnx, about 1% of the processor) listens for sounds rather than words, so any name works without
training: sounds.py says how the name may sound, and teach() adds how you say it. The model is downloaded once.
"""
import collections
import hashlib
import json
import os
import tarfile
import tempfile
import threading
import time

from Backend import sounds, store

MODEL = "sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/{MODEL}.tar.bz2"
SHA256 = "68447f4fbc67e70eee3a93961f36e81e98f47aef73ce7e7ca00885c6cd3616a6"
FOLDER = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "HeyDude", "wake")
FILES = {"encoder": "encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx", "decoder": "decoder-epoch-13-avg-2-chunk-16-left-64.onnx",
         "joiner": "joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx", "tokens": "tokens.txt"}
WORDS = "en.phone"  # how English names are pronounced

RATE = 16000
CHUNK = 1280             # 80 ms
BOOST, THRESHOLD = 1.5, 0.2  # measured: lower wakes on similar words, higher misses calls
PATHS = 20               # possibilities followed at once; with 4, names with many spellings are missed
BEFORE = 2.4             # seconds kept from before the name is recognised, so "Hey Nova, open..." is whole
QUIET = 0.45             # this much silence after the name: only the name was said
END = 0.7                # this much silence ends a command said in the same breath
LONGEST = 12

_stale = threading.Event()   # the name, or how you say it, changed
_levels = collections.deque(maxlen=60)  # loudness of the last 5 seconds
_active = False


def available():
    try:
        import sherpa_onnx  # noqa: F401
        return True
    except ImportError:
        return False


def allowed():
    """False when .env switches the wake word off for good."""
    return (os.getenv("ENABLE_HOTWORD") or "true").lower() == "true"


def enabled():
    return allowed() and store.setting("wake", "on") == "on"


def running():
    return _active


def room():
    """How loud the room is without speech, or None if that is not known."""
    levels = sorted(_levels)
    return levels[len(levels) // 5] if _active and len(levels) > 20 else None


def refresh():
    """Use the new name, or the new way of saying it, from now on."""
    _stale.set()


# ---------- The model ----------

def path(kind):
    return os.path.join(FOLDER, FILES.get(kind, kind))


def fetch():
    """Download the model (33 MB, 6 MB kept) unless it is there. Raises if it cannot."""
    wanted = [*FILES.values(), WORDS]
    if all(os.path.exists(path(name)) for name in wanted):
        return
    import requests
    os.makedirs(FOLDER, exist_ok=True)
    print("⬇️  Downloading the wake word model, once (33 MB)")
    with tempfile.TemporaryFile() as archive:
        digest = hashlib.sha256()
        with requests.get(URL, stream=True, timeout=(10, 30)) as response:
            response.raise_for_status()
            for block in response.iter_content(1 << 16):
                digest.update(block)
                archive.write(block)
        if digest.hexdigest() != SHA256:
            raise OSError("the downloaded wake word model is not the expected file")
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:bz2") as tar:
            for name in wanted:
                data = tar.extractfile(f"{MODEL}/{name}").read()
                with open(path(name) + ".part", "wb") as file:
                    file.write(data)
                os.replace(path(name) + ".part", path(name))


def dictionary(names):
    """The usual pronunciations of these words, for the ones that are in the word list."""
    wanted, found = {sounds.latin(word).upper() for word in names.split()}, {}
    with open(path(WORDS), encoding="utf-8") as file:
        for line in file:
            word, _, spoken = line.strip().partition(" ")
            if word in wanted:
                found.setdefault(word, []).append(spoken)
    return found


def taught():
    """The user's own ways of saying the present name, as sound symbols."""
    try:
        saved = json.loads(store.setting("wake_sounds", "") or "{}")
    except ValueError:
        return []
    return saved.get("ways", []) if saved.get("name") == store.call_name() else []


def spotter(name=None, own=None):
    """A detector for the name, or None if the name cannot be spelled in sounds."""
    import sherpa_onnx
    name = name or store.call_name()
    ways = list(dict.fromkeys([*(taught() if own is None else own), *sounds.phrases(name, dictionary(name))]))
    if not ways:
        return None
    handle, listed = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write("\n".join(f"{way} :{BOOST} #{THRESHOLD} @called" for way in ways))
        return sherpa_onnx.KeywordSpotter(keywords_file=listed, num_threads=1, max_active_paths=PATHS, provider="cpu",
                                          **{k: path(k) for k in FILES})
    finally:
        os.remove(listed)


def heard(detector, stream, samples):
    """Feed 16 kHz sound (floats) to the detector. True if the name was just said."""
    stream.accept_waveform(RATE, samples)
    called = False
    while detector.is_ready(stream):
        detector.decode_stream(stream)
        if detector.get_result(stream):
            called = True
            detector.reset_stream(stream)
    return called


def _floats(data):
    import numpy as np
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768


# ---------- Listening ----------

def listen(on_name, busy):
    """Call on_name(recording) each time the name is said. Runs until the wake word is switched off.

    recording is None if only the name was said, else 16-bit sound of the name and the command after it.
    While busy() the assistant is already listening, so calls are left alone. Raises ValueError for a name
    that cannot be spelled in sounds; a microphone that disappears is waited for.
    """
    global _active
    told = False
    while enabled():
        _stale.clear()
        detector = spotter()
        if detector is None:
            raise ValueError("this name cannot be written as sounds")
        try:
            with Microphone() as microphone:
                print(f"🎤 Say 'Hey {store.call_name().title()}' at any time (heard on this laptop)")
                told, _active = False, True
                _follow(detector, microphone.read, on_name, busy)
        except OSError as e:
            if not told:
                print(f"⚠️  Wake word: no microphone, waiting for one ({e})")
            told = True
            time.sleep(3)
        finally:
            _active = False
            _levels.clear()


class Microphone:
    """The default microphone at 16 kHz."""
    def __enter__(self):
        import pyaudio
        self.audio = pyaudio.PyAudio()
        try:
            self.stream = self.audio.open(format=pyaudio.paInt16, channels=1, rate=RATE, input=True, frames_per_buffer=CHUNK)
        except OSError:
            self.audio.terminate()
            raise
        return self

    def read(self):
        return self.stream.read(CHUNK, exception_on_overflow=False)

    def __exit__(self, *_):
        try:
            self.stream.close()
        finally:
            self.audio.terminate()


def _follow(detector, read, on_name, busy):
    import audioop
    second = RATE / CHUNK
    recent = collections.deque(maxlen=round(BEFORE * second))
    stream = detector.create_stream()

    def take():
        data = read()
        recent.append(data)
        _levels.append(audioop.rms(data, 2))
        return data

    checked = 0
    while not _stale.is_set():
        data = take()
        checked += 1
        if checked % 25 == 0 and not enabled():
            return
        if not heard(detector, stream, _floats(data)) or busy():
            continue
        loud = max(200, (room() or 100) * 2)
        said, quiet, spoken = list(recent), 0, 0
        while quiet < (END if spoken > 2 else QUIET) * second and len(said) < (BEFORE + LONGEST) * second:
            said.append(take())
            if _levels[-1] > loud:
                spoken, quiet = spoken + 1, 0
            else:
                quiet += 1
        on_name(b"".join(said) if spoken > 2 else None)
        stream = detector.create_stream()


# ---------- Learning your voice ----------

def transcribe_sounds(recordings):
    """What the model hears in each 16 kHz recording, as sound symbols."""
    import numpy as np
    import sherpa_onnx
    recogniser = sherpa_onnx.OnlineRecognizer.from_transducer(num_threads=1, decoding_method="modified_beam_search",
                                                              max_active_paths=6, **{k: path(k) for k in FILES})
    out = []
    for data in recordings:
        stream = recogniser.create_stream()
        stream.accept_waveform(RATE, np.concatenate([np.zeros(RATE // 2, np.float32), _floats(data), np.zeros(RATE, np.float32)]))
        stream.input_finished()
        while recogniser.is_ready(stream):
            recogniser.decode_stream(stream)
        out.append(" ".join(recogniser.tokens(stream)))
    return out


def catches(detector, data):
    stream = detector.create_stream()
    return heard(detector, stream, _floats(bytes(RATE) + data + bytes(RATE * 2)))


def teach(recordings):
    """Learn from recordings of "Hey <name>". Returns how many of them are now recognised."""
    usual = len(sounds.HEY[0].split()) + min(len(w.split()) for w in sounds.phrases(store.call_name()) or ["- - - -"]) - 2
    ways = [w for w in transcribe_sounds(recordings) if 4 <= len(w.split()) <= usual + 4]  # shorter ones would match anything
    detector = spotter(own=ways)
    caught = sum(catches(detector, data) for data in recordings) if detector else 0
    if caught:
        store.save_setting("wake_sounds", json.dumps({"name": store.call_name(), "ways": ways}))
        refresh()
    return caught
