"""Voice and text entry points called from the web UI."""
import os
import queue
import threading
import time

import eel
import requests
import speech_recognition as sr

from Backend import agent, dictation, listen_box, store, voice
from Backend.ears import Ears

FOLLOW_UP_SECONDS = 6  # after an answer, keep listening this long for a follow-up

TYPING_PAUSE_SECONDS = 30  # voice typing ends after this much silence
OFFLINE = "I can't reach the speech service. Check your internet."
NO_MICROPHONE = "I can't use the microphone. Check that it is connected and allowed in Windows settings."

_problem = ""  # why the last attempt to listen failed, if it was more than silence
_listening = set()  # threads that have the microphone open for a conversation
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
def takecommand(timeout=10, raw=False):
    """Listen on the microphone and return the recognised text, or None. Lowercase unless raw."""
    global _problem
    _problem = ""
    recognizer = Ears(pause=1)
    _listening.add(threading.get_ident())
    try:
        with sr.Microphone() as source:
            listen_box.watch_level(source)
            print("🎤 Listening...")
            recognizer.calibrate(source)
            audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=20)
        query = _transcribe(recognizer, audio)
        print(f"👤 You said: {query}")
        return (query if raw else query.lower().rstrip(".?! ")) or None
    except (sr.WaitTimeoutError, sr.UnknownValueError):
        return None
    except sr.RequestError as e:
        _problem = OFFLINE
        print(f"❌ Speech service error: {e}")
        return None
    except Exception as e:
        _problem = NO_MICROPHONE
        print(f"❌ Microphone error: {e}")
        return None
    finally:
        _listening.discard(threading.get_ident())


def is_listening():
    """True while someone is talking to the assistant, so the wake word can stay out of it."""
    return bool(_listening)


@eel.expose
def allCommands(message=1, options=None):
    """Handle typed text (or start listening when called without any).

    Work runs in its own thread: blocking here would freeze the UI connection,
    and a permission question could then never be answered.
    """
    if message == 1:
        return start_listen()
    message = str(message or "").strip()
    if message and not agent.answer_pending(message):
        threading.Thread(target=agent.handle, args=(message, False, options), daemon=True).start()


@eel.expose
def voice_command(text, options=None):
    """The browser already turned speech into text; answer it and keep listening for a follow-up."""
    text = str(text or "").strip()
    if text and not agent.answer_pending(text):
        start_listen(text, options)


@eel.expose
def start_listen(first=None, options=None):
    """Start a voice conversation. It continues until you go quiet or stop it."""
    global _session
    _session += 1
    mine = _session

    def conversation():
        try:
            query = first or takecommand()
            if query:
                pass
            elif _problem and mine == _session:
                agent.respond(f"{_problem} You can also type your request.")
            elif mine == _session:
                agent.ui("receiveRecognitionResult", "Can you repeat?")
                voice.speak("Can you repeat?")
                query = takecommand()
            while query and mine == _session:
                if query != first:  # the browser shows its own text
                    agent.ui("receiveRecognitionResult", query)
                agent.handle(query, by_voice=True, options=options if query is first else None)
                if mine != _session or agent.was_cancelled() or query.strip() in ("stop", "cancel", "quiet"):
                    break
                agent.ui("setListening")
                query = takecommand(timeout=FOLLOW_UP_SECONDS)
        finally:
            if mine == _session:
                agent.ui("closeSiriWave")

    threading.Thread(target=conversation, daemon=True).start()
    return {"status": "listening_started"}


# ---------- The listening box ----------

def open_box(first="", greeting=""):
    """Open the box over whatever is on screen, and do or type what is said.

    first is a command that was already heard ("Hey Dudo, open YouTube").
    """
    global _session
    agent.stop()
    _listening.clear()
    _session += 1
    mine = _session

    def conversation():
        typist = dictation.Typist()
        heard = first
        listen_box.open()
        try:
            if greeting:
                listen_box.show("reply", greeting)
                agent.say(greeting)
            while mine == _session:
                if listen_box.is_typing():
                    if not _type_along(mine, typist):
                        break
                    continue
                if not heard:
                    agent.ui("setListening")
                    heard = takecommand(timeout=8, raw=True)
                if not heard or mine != _session:
                    break
                said, heard = heard, ""
                if listen_box.is_typing():  # switched on with the button while you were speaking
                    typist.hear(said)
                    continue
                rest = store.after_wake(said)  # the name is not part of the command
                if rest is not None and not agent.instant(agent.normalise(said)):
                    said = rest
                if not said:
                    continue
                typing, words = dictation.wants_typing(said)
                if typing and words:
                    typist.type(words)
                elif typing:
                    listen_box.set_typing(True)
                elif (dictation.STOP.fullmatch(agent.normalise(said)) or agent.HUSH.fullmatch(agent.normalise(said))):
                    break
                else:
                    agent.ui("receiveRecognitionResult", said)
                    agent.handle(said, by_voice=True)
                    if agent.was_cancelled():
                        break
        finally:
            if mine == _session:
                if _problem:
                    listen_box.show("reply", _problem)
                agent.ui("closeSiriWave")

    threading.Thread(target=conversation, daemon=True).start()


def _type_along(mine, typist):
    """Voice typing. The microphone stays open while earlier words are recognised, so none are lost.

    Returns True to go on listening for commands, False to close the box.
    """
    global _problem
    _problem = ""
    phrases = queue.Queue()
    recognizer = Ears(pause=0.8)

    def active():
        return mine == _session and listen_box.is_typing()

    def record():
        _listening.add(threading.get_ident())
        try:
            with sr.Microphone() as source:
                listen_box.watch_level(source)
                recognizer.calibrate(source)
                while active():
                    try:
                        phrases.put(recognizer.listen(source, timeout=2, phrase_time_limit=25))
                    except sr.WaitTimeoutError:
                        pass
        except Exception as e:
            print(f"❌ Microphone error: {e}")
            phrases.put(None)
        finally:
            _listening.discard(threading.get_ident())

    threading.Thread(target=record, daemon=True).start()
    last = time.monotonic()
    while active():
        try:
            audio = phrases.get(timeout=0.5)
            if audio is None:
                _problem = NO_MICROPHONE
                return False
            text = _transcribe(recognizer, audio)
        except queue.Empty:
            if time.monotonic() - last > TYPING_PAUSE_SECONDS:
                return False
            continue
        except sr.UnknownValueError:
            continue
        except sr.RequestError as e:
            print(f"❌ Speech service error: {e}")
            _problem = OFFLINE
            return False
        if not active() or not text:
            continue
        last = time.monotonic()
        listen_box.show("listen", text)
        if not typist.hear(text):
            listen_box.set_typing(False)
    return True


def toggle_box():
    """The keyboard shortcut: open the box, or put it away."""
    if listen_box.is_open():
        stop_assistant()
        agent.ui("closeSiriWave")
    else:
        open_box()


@eel.expose
def set_shortcut(keys):
    """Change the keyboard shortcut that opens the box."""
    error = listen_box.set_shortcut(keys)
    if error:
        return {"success": False, "error": error}
    store.save_setting("shortcut", keys)
    return {"success": True, "shortcut": keys}


@eel.expose
def set_voice(name):
    """Choose the speaking voice, and let it introduce itself."""
    if name not in voice.VOICES:
        return False
    store.save_setting("voice", name)
    voice.stop()
    threading.Thread(target=agent.say, args=(f"Hello boss, I'm {store.assistant_name()}. This is how I sound.",), daemon=True).start()
    return True


@eel.expose
def get_setup():
    """The assistant's name, and whether the welcome screen has been completed."""
    return {"name": store.assistant_name(), "done": store.named(), "shortcut": store.shortcut(),
            "voice": voice.chosen(), "voices": voice.VOICES,
            "wake": (os.getenv("ENABLE_HOTWORD") or "true").lower() == "true"}


@eel.expose
def set_assistant_name(name, greet=False):
    """Rename the assistant. With greet, it introduces itself and starts listening."""
    saved = store.set_assistant_name(name)
    if not saved:
        return {"success": False, "error": "Please use letters or numbers in the name."}
    if greet:
        open_box(greeting=f"Hello boss, I'm {saved}. What can I do for you?")
    return {"success": True, "name": saved}


@eel.expose
def stop_assistant():
    """Stop talking, listening and working."""
    global _session
    _session += 1
    _listening.clear()
    agent.stop()
    listen_box.close()


@eel.expose
def confirm_answer(answer):
    """The user pressed Yes or No on a permission question."""
    agent.resolve_pending(answer is True)
