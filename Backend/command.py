"""Voice and text entry points called from the web UI."""
import os
import threading

import eel
import requests
import speech_recognition as sr

from Backend import agent, store, voice

FOLLOW_UP_SECONDS = 6  # after an answer, keep listening this long for a follow-up

_speech_offline = False  # the last attempt failed because the speech service was unreachable
_session = 0  # increases whenever a voice conversation starts or is stopped


def speak_text(text):
    """Speak text aloud and wait until it finishes."""
    voice.speak(text)


def _transcribe_groq(audio):
    """Whisper on Groq: better with Hinglish and accents than the free Google service."""
    response = requests.post(
        "https://api.groq.com/openai/v1/audio/transcriptions", timeout=(5, 20),
        headers={"Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}"},
        files={"file": ("audio.wav", audio.get_wav_data(convert_rate=16000), "audio/wav")},
        data={"model": os.getenv("GROQ_WHISPER_MODEL") or "whisper-large-v3-turbo",
              "language": os.getenv("ASR_LANGUAGE") or "en"})
    response.raise_for_status()
    return response.json()["text"].strip()


def _transcribe(recognizer, audio):
    if os.getenv("GROQ_API_KEY") and (os.getenv("ASR_PROVIDER") or "groq").lower() == "groq":
        try:
            return _transcribe_groq(audio)
        except Exception as e:
            print(f"⚠️  Groq speech recognition failed, using Google: {e}")
    return recognizer.recognize_google(audio, language="en-in")


@eel.expose
def takecommand(timeout=10):
    """Listen on the microphone and return the recognised text (lowercase), or None."""
    global _speech_offline
    _speech_offline = False
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 1
    try:
        with sr.Microphone() as source:
            print("🎤 Listening...")
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=15)
        query = _transcribe(recognizer, audio)
        print(f"👤 You said: {query}")
        return query.lower().rstrip(".?! ") or None
    except (sr.WaitTimeoutError, sr.UnknownValueError):
        return None
    except sr.RequestError as e:
        _speech_offline = True
        print(f"❌ Speech service error: {e}")
        return None
    except Exception as e:
        print(f"❌ Microphone error: {e}")
        return None


@eel.expose
def allCommands(message=1):
    """Handle typed text (or start listening when called without any).

    Work runs in its own thread: blocking here would freeze the UI connection,
    and a permission question could then never be answered.
    """
    if message == 1:
        return start_listen()
    message = str(message or "").strip()
    if message and not agent.answer_pending(message):
        threading.Thread(target=agent.handle, args=(message,), daemon=True).start()


@eel.expose
def voice_command(text):
    """The browser already turned speech into text; answer it and keep listening for a follow-up."""
    text = str(text or "").strip()
    if text and not agent.answer_pending(text):
        start_listen(text)


@eel.expose
def start_listen(first=None):
    """Start a voice conversation. It continues until you go quiet or stop it."""
    global _session
    _session += 1
    mine = _session

    def conversation():
        try:
            query = first or takecommand()
            if query:
                pass
            elif _speech_offline and mine == _session:
                agent.respond("I can't reach the speech service. Check your internet, or type your request.")
            elif mine == _session:
                agent.ui("receiveRecognitionResult", "Can you repeat?")
                voice.speak("Can you repeat?")
                query = takecommand()
            while query and mine == _session:
                if query != first:  # the browser shows its own text
                    agent.ui("receiveRecognitionResult", query)
                agent.handle(query, by_voice=True)
                if mine != _session or agent.was_cancelled() or query.strip() in ("stop", "cancel", "quiet"):
                    break
                agent.ui("setListening")
                query = takecommand(timeout=FOLLOW_UP_SECONDS)
        finally:
            if mine == _session:
                agent.ui("closeSiriWave")

    threading.Thread(target=conversation, daemon=True).start()
    return {"status": "listening_started"}


@eel.expose
def get_setup():
    """The assistant's name, and whether the welcome screen has been completed."""
    return {"name": store.assistant_name(), "done": store.named()}


@eel.expose
def set_assistant_name(name, greet=False):
    """Rename the assistant. With greet, it introduces itself aloud."""
    saved = store.set_assistant_name(name)
    if not saved:
        return {"success": False, "error": "Please use letters or numbers in the name."}
    if greet:
        threading.Thread(target=voice.speak, args=(f"Hello boss, I'm {saved}.",), daemon=True).start()
    return {"success": True, "name": saved}


@eel.expose
def stop_assistant():
    """Stop talking, listening and working."""
    global _session
    _session += 1
    agent.stop()


@eel.expose
def confirm_answer(answer):
    """The user pressed Yes or No on a permission question."""
    agent.resolve_pending(answer is True)
