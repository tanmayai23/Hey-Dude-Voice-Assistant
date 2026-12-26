"""Optional offline wake word (Picovoice Porcupine). Lighter and more private than hotword_detection.py.

Needs: pip install pvporcupine pvrecorder, and PICOVOICE_ACCESS_KEY in .env (free at console.picovoice.ai).
Says "jarvis" by default; put the path of a trained .ppn file in WAKE_WORD_PPN_PATH for another phrase.
"""
import os
import time

from Backend import voice


def available():
    if not os.getenv("PICOVOICE_ACCESS_KEY"):
        return False
    try:
        import pvporcupine  # noqa: F401
        import pvrecorder  # noqa: F401
        return True
    except ImportError:
        print("ℹ️  Install pvporcupine and pvrecorder to use the offline wake word.")
        return False


def listen(on_wake):
    """Call on_wake() each time the phrase is heard. Runs forever; raises if it cannot start."""
    import pvporcupine
    from pvrecorder import PvRecorder
    custom = os.getenv("WAKE_WORD_PPN_PATH")
    phrase = {"keyword_paths": [custom]} if custom else {"keywords": ["jarvis"]}
    porcupine = pvporcupine.create(access_key=os.getenv("PICOVOICE_ACCESS_KEY"), **phrase)
    recorder = PvRecorder(frame_length=porcupine.frame_length)
    recorder.start()
    print("🎤 Offline wake word active:", os.path.basename(custom) if custom else "'jarvis'")
    try:
        while True:
            if porcupine.process(recorder.read()) >= 0:
                voice.stop()
                on_wake()
                time.sleep(2)
    finally:
        recorder.delete()
        porcupine.delete()
