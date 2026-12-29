"""A natural voice that runs on this laptop: nothing is sent away, and no connection can make it late.

It is Supertonic 3 (MIT licence) on sherpa-onnx, which the wake word uses too. The model is downloaded once.
"""
import os
import re
import threading
import wave

from Backend import models

MODEL = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{MODEL}.tar.bz2"
SHA256 = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
FILES = {"duration_predictor": "duration_predictor.int8.onnx", "text_encoder": "text_encoder.int8.onnx",
         "vector_estimator": "vector_estimator.int8.onnx", "vocoder": "vocoder.int8.onnx", "tts_json": "tts.json",
         "unicode_indexer": "unicode_indexer.bin", "voice_style": "voice.bin"}
SPEAKERS = {"laptop-male": 9, "laptop-female": 0}  # measured: the clearest of the ten in English and Hinglish
STEPS = 5    # measured: with 4 or fewer, words get unclear; more only takes longer
THREADS = 2  # measured: one is half as fast, and more than three get in each other's way

HINDI = re.compile(r"[\u0900-\u097F]|\b(?:hai|hain|hoon|hun|kya|nahi|nahin|gaya|gayi|kaise|kaisa|kaisi|aap|tum|mera|meri|mujhe|haan|ji|boliye"
                   r"|karo|kar|diya|raha|rahi|rahe|achha|accha|theek|aur|bhi|abhi|aaj|kal|yaar|namaste|badhiya|koi|baat)\b", re.I)

_engine = None
_loading = threading.Lock()
_speaking = threading.Lock()


def folder():
    return models.folder("voice")


def ready():
    """True once it can speak without a wait."""
    return _engine is not None


def load():
    """Download the voice if needed (129 MB) and keep it in memory (about 200 MB). Raises if it cannot."""
    global _engine
    with _loading:
        if _engine:
            return
        import sherpa_onnx as so
        models.fetch(URL, SHA256, folder(), FILES.values(), "laptop voice")
        parts = so.OfflineTtsSupertonicModelConfig(**{k: os.path.join(folder(), name) for k, name in FILES.items()})
        engine = so.OfflineTts(so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(supertonic=parts, num_threads=THREADS)))
        _generate(engine, "Hi.", "laptop-male")  # the first sentence is the slowest
        _engine = engine


def language(text):
    """Hinglish in Roman script is read as Hindi, which also says English words well."""
    return "hi" if HINDI.search(text) else "en"


def _generate(engine, text, speaker):
    import sherpa_onnx as so
    how = so.GenerationConfig()
    how.sid, how.speed, how.num_steps, how.extra = SPEAKERS.get(speaker, 9), 1.05, STEPS, {"lang": language(text)}
    return engine.generate(text, how)


def record(text, path, speaker):
    """Read text into a WAV file."""
    import numpy
    with _speaking:
        sound = _generate(_engine, text, speaker)
    samples = numpy.asarray(sound.samples)
    if not len(samples):
        raise OSError("the laptop voice made no sound")
    with wave.open(path, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(sound.sample_rate)
        file.writeframes((numpy.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
