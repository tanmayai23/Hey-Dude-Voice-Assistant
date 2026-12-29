"""Voice and text entry points called from the web UI."""
import os
import queue
import random
import re
import threading
import time

import eel
import requests
import speech_recognition as sr

from Backend import agent, desktop, dictation, listen_box, store, voice, wake_word
from Backend.ears import Ears

FOLLOW_UP_SECONDS = 6  # after an answer, keep listening this long for a follow-up

TYPING_PAUSE_SECONDS = 30  # voice typing ends after this much silence
OFFLINE = "I can't reach the speech service. Check your internet."
NO_MICROPHONE = "I can't use the microphone. Check that it is connected and allowed in Windows settings."

_problem = ""  # why the last attempt to listen failed, if it was more than silence
_listening = set()  # threads that have the microphone open for a conversation
_session = 0  # increases whenever a voice conversation starts or is stopped


# The whole sentence must be a goodbye: "send Ravi good night" is a request
_BYE = (r"(?:good ?)?(?:bye|by)(?: ?(?:bye|by))+|(?:good ?)?bye|good ?night|shubh ?ratri|alvida|see you(?: (?:later|soon|tomorrow))?"
        r"|talk to you later|that(?:'s| is| will be|'ll be) all|(?:phir|fir|kal) milte (?:hain|hai|h)|bas(?: itna)?(?: hi)?"
        r"|(?:i am|i'm) (?:going to (?:sleep|bed)|done)|(?:main |mai )?(?:sone|so) ja ?rah[ai] (?:hun|hoon|hu)|(?:ab )?(?:tum )?so ja(?:o)?"
        r"|शुभ रात्रि|गुड नाइट|(?:बाय ?)+|अलविदा")
_POLITE = r"ok|okay|thanks|thank you|thank you so much|dhanyavaad|shukriya|chalo|acha|accha|and|so|then|now|for now|for today|have a nice day|take care|sweet dreams|boss|yaar|bhai|dear"


def is_goodbye(text):
    """True if the sentence only ends the conversation, like "ok good night, bye bye"."""
    words = " ".join(re.sub(r"[.,!?;:।…\"“”–—-]", " ", str(text or "").lower().replace("’", "'")).split())
    names = "|".join(re.escape(name) for name in {store.call_name(), store.assistant_name().lower()})
    return bool(re.fullmatch(rf"(?:(?:{_POLITE}|{names}) )*(?:{_BYE})(?: (?:{_BYE}|{_POLITE}|{names}))*", words))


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


def takecommand(timeout=10, raw=False):
    """Listen on the microphone and return the recognised text, or None. Lowercase unless raw."""
    global _problem
    _problem = ""
    recognizer = Ears(pause=0.8)
    _listening.add(threading.get_ident())
    try:
        with sr.Microphone() as source:
            listen_box.watch_level(source)
            print("🎤 Listening...")
            recognizer.calibrate(source, room=wake_word.room())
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
    if not first:
        agent.get_ready()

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
                if mine != _session or agent.was_cancelled() or query.strip() in ("stop", "cancel", "quiet") or is_goodbye(query):
                    break
                agent.ui("setListening")
                query = takecommand(timeout=FOLLOW_UP_SECONDS)
        finally:
            if mine == _session:
                agent.ui("closeSiriWave")

    threading.Thread(target=conversation, daemon=True).start()
    return {"status": "listening_started"}


# ---------- Being called by name ----------

ANSWERS = ("Yes boss?", "Ji boss, boliye.", "Haan boss, kya hua?")
PHRASES = (*ANSWERS, *agent.GREETINGS)  # recorded ahead, so they are said at once
_last_answer = ""
CALL = re.compile(r"(?:hey|hai|hi|ok|okay|he|a) \S+ (.+)", re.I)
NOT_A_CALL = re.compile(r"(?:hey|hai|hi|ok|okay|he|they|we|i)\W+do (?:you|we|they|i|it|not|that|this)\b", re.I)  # sounds like "hey Duo"
ASKS = re.compile(r"(?:what|who|when|where|why|how|which|is|are|can|could|will|tell|write|make|give|mute|kya|kaun|kab|kahan|kaise|kitn[aie]"
                  r"|mujhe|mera|meri|aaj|kal|batao|bata|chalao|kholo)\b", re.I)


def meant_for_me(guesses):
    """What was asked after the name, or None if those words were not said to the assistant.

    The name is often written wrongly ("hey do open YouTube"), so after "hey" and any one word a clear request counts too.
    """
    if guesses and NOT_A_CALL.match(guesses[0]):
        return None
    for guess in guesses:
        rest = store.after_wake(guess)
        if rest is not None:
            return rest
    for guess in guesses:
        call = CALL.match(guess)
        if call and (agent.instant(agent.normalise(call[1])) or agent.DO_IT.match(call[1]) or ASKS.match(call[1])):
            return call[1]
    return None


def _guesses(sound):
    """The ways a 16 kHz recording may be read, best first; empty if there are no words in it."""
    audio = sr.AudioData(sound, wake_word.RATE, 2)
    if os.getenv("GROQ_API_KEY") and (os.getenv("ASR_PROVIDER") or "groq").lower() == "groq":
        return [_transcribe(sr.Recognizer(), audio)]
    found = sr.Recognizer().recognize_google(audio, language="en-in", show_all=True)
    return [guess["transcript"] for guess in found["alternative"] if guess.get("transcript")] if found else []


def called(sound=None):
    """The wake word was heard. sound is the name and a command said in the same breath, or None for only the name."""
    global _last_answer
    asked = ""
    if sound:
        try:
            guesses = _guesses(sound)
            asked = meant_for_me(guesses) if guesses else ""
        except Exception as e:
            print(f"⚠️  Could not read what followed the name: {e}")  # still answer, so you can say it again
        if asked is None:
            print("👂 Heard something like the name, but it was not a request")
            return
    print(f"✅ Called by name{': ' + asked if asked else ''}")
    _last_answer = random.choice([a for a in ANSWERS if a != _last_answer])
    open_box(asked, "" if asked else _last_answer)


_teaching = threading.Lock()


@eel.expose
def teach_wake():
    """Learn how you say "Hey <name>" from three tries. Progress goes to the page."""
    def lesson():
        recordings, ears = [], Ears(pause=0.6)
        tell = lambda text, state="on": agent.ui("wakeLesson", text, state)  # noqa: E731
        me = threading.get_ident()
        phrase = f"Hey {store.call_name().title()}"
        try:
            stop_assistant()
            _listening.add(me)
            wake_word.fetch()
            with sr.Microphone(sample_rate=wake_word.RATE) as source:
                ears.calibrate(source, room=wake_word.room())
                for turn in range(3):
                    tell(f"{turn + 1} of 3. Say “{phrase}”")
                    recordings.append(ears.listen(source, timeout=8, phrase_time_limit=4).get_raw_data())
            tell("Learning…")
            caught = wake_word.teach(recordings)
            tell(f"Done. I now recognise {caught} of your 3 tries." if caught
                 else f"I could not learn that. Try again, closer to the microphone, with just “{phrase}”.", "off")
        except sr.WaitTimeoutError:
            tell("I did not hear anything. Try again.", "off")
        except Exception as e:
            print(f"❌ Learning the wake word: {type(e).__name__}: {e}")
            tell("That did not work. Check your microphone and internet, then try again.", "off")
        finally:
            _listening.discard(me)
            _teaching.release()

    if not wake_word.available() or not _teaching.acquire(blocking=False):
        return False
    threading.Thread(target=lesson, daemon=True).start()
    return True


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
    if not first:
        agent.get_ready()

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
                    if agent.was_cancelled() or is_goodbye(said):  # off until it is called again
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
                recognizer.calibrate(source, room=wake_word.room())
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
    voice.prepare(PHRASES)
    threading.Thread(target=agent.say, args=(f"Hello boss, I'm {store.assistant_name()}. This is how I sound.",), daemon=True).start()
    return True


@eel.expose
def get_setup():
    """The assistant's name, and whether the welcome screen has been completed."""
    return {"name": store.assistant_name(), "done": store.named(), "shortcut": store.shortcut(),
            "voice": voice.chosen(), "voices": voice.VOICES,
            "wake": wake_word.enabled(), "teach": wake_word.available(), "autostart": desktop.starts_with_windows()}


@eel.expose
def set_autostart(on):
    """Start in the background when you sign in to Windows."""
    return desktop.start_with_windows(on is True)


@eel.expose
def set_assistant_name(name, greet=False):
    """Rename the assistant. With greet, it introduces itself and starts listening."""
    saved = store.set_assistant_name(name)
    if not saved:
        return {"success": False, "error": "Please use letters or numbers in the name."}
    wake_word.refresh()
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
