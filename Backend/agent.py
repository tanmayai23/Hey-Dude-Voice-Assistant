"""The agent: understands a request, uses tools step by step, and asks before risky actions.

handle(query) tries, in order:
  1. instant commands   no AI needed (volume, reminders, briefing, ...)
  2. the AI agent       multi-step requests, questions, follow-ups
  3. classic commands   the original keyword matching, when no AI engine is reachable
"""
import datetime as dt
import os
import re
import threading
import time

import eel

from Backend import brain, listen_box, monitor, store, tools, voice

MAX_STEPS = 8
DECLINED = "The user said no. Nothing was done."
CONFIRM_SECONDS = 45
YES = re.compile(r"\b(yes|yeah|yep|sure|ok|okay|confirm|do it|go ahead|send it|haan|ha|haa|ji)\b|हाँ|हां")
NO = re.compile(r"\b(no|nope|don'?t|do not|cancel|stop|nahi|nahin|mat|never)\b|नहीं|मत")


def ui(function, *args):
    """Call a frontend function without waiting for it; harmless if no window is open."""
    listen_box.follow(function, *args)
    try:
        getattr(eel, function)(*args)
    except Exception:
        pass


# ---------- Asking permission ----------

class Confirmation:
    def __init__(self, question):
        self.question, self.answer, self.event = question, False, threading.Event()

    def resolve(self, answer):
        if not self.event.is_set():
            self.answer = bool(answer)
            self.event.set()


_pending = None
_cancelled = threading.Event()


def yes_or_no(text):
    """True, False, or None if unclear. A 'no' always wins."""
    text = (text or "").lower()
    return False if NO.search(text) else True if YES.search(text) else None


def answer_pending(text):
    """Treat typed text as the answer to an open question. True if it was one."""
    pending, answer = _pending, yes_or_no(text)
    if pending and answer is not None:
        pending.resolve(answer)
        return True
    return False


def resolve_pending(answer):
    if _pending:
        _pending.resolve(answer)


def ask_permission(question, by_voice):
    """Ask on screen and aloud. Silence means no."""
    global _pending
    if _cancelled.is_set():
        return False
    pending = _pending = Confirmation(question)
    ui("showConfirm", question)
    try:
        voice.speak(question)
        if by_voice:
            from Backend.command import takecommand
            for _ in range(2):
                if pending.event.is_set():
                    break
                answer = yes_or_no(takecommand(timeout=6))
                if answer is not None:
                    pending.resolve(answer)
        pending.event.wait(CONFIRM_SECONDS)
        return pending.answer and not _cancelled.is_set()
    finally:
        _pending = None
        ui("hideConfirm")


# ---------- Running tools ----------

def run_tool(name, args, ctx, by_voice=False):
    """Run one tool and always return text the AI can read."""
    entry = tools.TOOLS.get(name)
    if not entry:
        return f"There is no tool called {name}."
    if _cancelled.is_set():
        return "The user stopped this."
    known = entry["schema"]["parameters"]["properties"]
    args = {k: v for k, v in args.items() if k in known and v is not None}
    try:
        if entry["confirm"]:
            question = entry["confirm"](ctx, **args)
            if question and not ask_permission(question, by_voice):
                return DECLINED
        ui("showActivity", name.replace("_", " "))
        print(f"🛠️  {name}")
        result = entry["fn"](ctx, **args)
        if entry["reads_untrusted"]:
            ctx.untrusted = True
        return result
    except brain.AIUnavailable as e:
        return str(e)
    except Exception as e:
        print(f"❌ {name} failed: {type(e).__name__}: {e}")
        return f"{name} failed: {e}"


# ---------- 1. Instant commands ----------

UNITS = {"second": 1 / 60, "minute": 1, "min": 1, "hour": 60}
NUMBER = r"(\d+(?:\.\d+)?|a|an|one|two|three|five|ten|fifteen|twenty|thirty)"
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30}
DURATION = NUMBER + r" (second|minute|min|hour)s?"


def _minutes(number, unit):
    number, unit = number.lower(), unit.lower()
    return (WORDS[number] if number in WORDS else float(number)) * UNITS[unit]


INSTANT = [(re.compile(pattern, re.I), action) for pattern, action in [
    (r"(?:set |change )?(?:the )?volume (?:to |at )?(\d+)(?: ?%| percent)?", lambda m: ("volume", {"action": "set", "level": int(m[1])})),
    (r"(?:turn )?(?:the )?volume (up|down)|(?:turn )(up|down) the volume", lambda m: ("volume", {"action": m[1] or m[2]})),
    (r"(mute|unmute)(?: the)?(?: volume| sound| laptop)?", lambda m: ("volume", {"action": m[1]})),
    (r"(?:set |change )?(?:the )?brightness (?:to |at )?(\d+)(?: ?%| percent)?", lambda m: ("brightness", {"action": "set", "level": int(m[1])})),
    (r"(?:turn )?(?:the )?brightness (up|down)", lambda m: ("brightness", {"action": m[1]})),
    (r"(?:play )?(next|previous)(?: song| track| video)", lambda m: ("media", {"action": m[1]})),
    (r"(?:pause|resume)(?: the)?(?: song| music| video)?", lambda m: ("media", {"action": "play_pause"})),
    (r"(?:take|capture) (?:a )?screenshot|screenshot", lambda m: ("take_screenshot", {})),
    (r"lock(?: the| my)?(?: laptop| pc| computer| screen)", lambda m: ("power", {"action": "lock"})),
    (r"(shut ?down|restart|sleep)(?: the| my)?(?: laptop| pc| computer)", lambda m: ("power", {"action": m[1].replace(" ", "")})),
    (r"(?:battery|system|laptop) status|(?:how much|what is the|what's the) battery(?: left| level)?|battery", lambda m: ("system_status", {})),
    (r"good (?:morning|afternoon|evening)|(?:give me )?(?:my |the )?(?:daily )?briefing|brief me", lambda m: ("daily_briefing", {})),
    (r"(?:what is |what's |how is |how's )?(?:the )?weather(?: today)?(?: in ([a-z ]+?))?(?: today)?", lambda m: ("weather", {"city": m[1] or ""})),
    (r"(?:what is |what's |tell me |show me )?(?:the )?(?:latest )?(?:news|headlines)(?: today)?", lambda m: ("news", {})),
    (r"(?:set |start )?(?:a )?timer (?:for |of )?" + DURATION, lambda m: ("set_reminder", {"text": "Timer finished", "minutes": _minutes(m[1], m[2])})),
    (r"remind me in " + DURATION + r" (?:to |about )?(.+)", lambda m: ("set_reminder", {"text": m[3], "minutes": _minutes(m[1], m[2])})),
    (r"remind me (?:to |about )?(.+) (?:in|after) " + DURATION, lambda m: ("set_reminder", {"text": m[1], "minutes": _minutes(m[2], m[3])})),
    (r"(?:show |list |what are )?(?:my )?reminders", lambda m: ("list_reminders", {})),
    (r"(?:take|make|add) a note(?: that| to)?:? (.+)", lambda m: ("notes", {"action": "add", "text": m[1]})),
    (r"(?:show |list |read )?(?:my )?notes", lambda m: ("notes", {"action": "list"})),
    (r"remember that (.+)", lambda m: ("remember", {"fact": m[1]})),
    (r"play (.+) on youtube", lambda m: ("play_youtube", {"query": m[1]})),
    (r"download (https?://\S+)", lambda m: ("download_file", {"url": m[1]})),
    (r"write (.+) in notepad", lambda m: ("write_in_notepad", {"text": m[1]})),
    (r"(?:clean ?up|clean)(?: the| my)?(?: cache| ram| memory| temp files| laptop)?", lambda m: ("clean_up", {})),
    (r"(?:ram|memory) (?:check|usage|status)", lambda m: ("top_memory_apps", {})),
    # Hinglish
    (r"(?:aaj )?(?:(?!aaj )([a-z]+(?: [a-z]+)?) (?:ka|me|mein) |ka )?mausam(?: kaisa (?:hai|h))?(?: aaj)?", lambda m: ("weather", {"city": m[1] or ""})),
    (r"(?:ram|memory) kitn[ai](?: .+)?", lambda m: ("top_memory_apps", {})),
    (r"battery kitni(?: hai| h| bachi hai)?", lambda m: ("system_status", {})),
    (r"(?:cache |ram |laptop )?saaf kar(?: ?(?:do|de))?", lambda m: ("clean_up", {})),
    (r"screenshot (?:lo|le|le lo|lelo)", lambda m: ("take_screenshot", {})),
    (r"(?:volume|awaaz) (badha|kam)(?: kar)?(?: ?(?:do|de|o))?", lambda m: ("volume", {"action": "up" if m[1].lower() == "badha" else "down"})),
    (r"volume (\d+) (?:kar|pe kar) ?(?:do|de)", lambda m: ("volume", {"action": "set", "level": int(m[1])})),
    (r"(?:screen |laptop )lock kar ?(?:do|de)|lock kar ?(?:do|de)", lambda m: ("power", {"action": "lock"})),
    (r"dhu?u?ndh?o (.+)", lambda m: ("find_files", {"words": m[1]})),
    (r"notepad (?:kholo aur |me |mein )(?:likho )?(.+)", lambda m: ("write_in_notepad", {"text": m[1]})),
]]


def normalise(query):
    query = re.sub(r"\s+", " ", (query or "").strip())
    query = re.sub(r"^(?:(?:hey|hai|hi) (?:dude?|boss|jarvis)|boss|jarvis)\b[, ]*|[, ]+boss$", "", query, flags=re.I)
    query = re.sub(rf"^(?:hey|hai|hi|ok|okay) {re.escape(store.call_name())}(?!\w)[, ]*", "", query, flags=re.I)
    return re.sub(r"^(?:please|can you|could you)\s+|\s+please$", "", query, flags=re.I).rstrip(" .?!")



def without_name(query):
    """"nova take a screenshot" -> "take a screenshot"."""
    return re.sub(rf"^{re.escape(store.call_name())}(?!\w)[, ]+", "", query, flags=re.I)


def instant(query):
    """(tool, args) if the whole sentence is one simple command, else None."""
    for pattern, action in INSTANT:
        match = pattern.fullmatch(query)
        if match:
            tool, args = action(match)
            if tool != "notes" and "action" in args:
                args["action"] = args["action"].lower()
            return tool, args
    match = re.fullmatch(r"open (.+)", query, re.I)
    if match and (tools.saved_command(match[1]) or match[1].lower() in tools.SITES):
        return "open_app", {"name": match[1]}
    return None


# ---------- 2. The AI agent ----------

_engine = None
_engine_error = ""
_retry_at = 0.0


def _use(engine):
    global _engine
    if _engine is None or _engine.name != engine.name:
        print(f"🧠 Using {engine.name} ({engine.model})")
    _engine = engine


def ask_ai(query, by_voice):
    """Answer with the AI, or raise AIUnavailable. Only the first call may switch engine:
    once tools have run, retrying on another engine could repeat an action."""
    global _engine, _engine_error, _retry_at
    if _engine is None and time.time() < _retry_at:
        raise brain.AIUnavailable(_engine_error)

    facts = store.memories()
    me = store.profile()
    context = f"[Now: {dt.datetime.now():%A %Y-%m-%d %H:%M}. Your name: {store.assistant_name()}."
    if me["name"]:
        context += f" User: {me['name']}."
    if facts:
        context += " Remembered facts: " + "; ".join(facts) + "."
    message = f"{context}]\n{query}"

    reply, errors = None, []
    for engine in ([_engine] if _engine else brain.candidates(tools.schemas())):
        engine.cancelled = _cancelled.is_set
        if engine.name == "Ollama":
            ui("showActivity", "thinking on this laptop, may take a few seconds")
        try:
            reply = engine.start(message)
            _use(engine)
            break
        except brain.AIUnavailable as e:
            engine.drop_turn()
            errors.append(str(e))
    if reply is None:
        _engine, _engine_error, _retry_at = None, " ".join(errors) or "No AI engine is set up.", time.time() + 15
        raise brain.AIUnavailable(_engine_error)

    engine, ctx = _engine, tools.Context(_engine, _cancelled.is_set)
    last_results = []
    try:
        for _ in range(MAX_STEPS):
            if not reply.calls or _cancelled.is_set():
                break
            last_results = [{"id": c["id"], "name": c["name"], "result": run_tool(c["name"], c["args"], ctx, by_voice)}
                            for c in reply.calls]
            reply = engine.tool_results(last_results)
    except brain.AIUnavailable:
        engine.drop_turn()
        return " ".join(str(r["result"]) for r in last_results)  # the actions did happen; report them
    if _cancelled.is_set() or reply.calls:
        engine.drop_turn()  # never leave unanswered tool calls in the history
        return "" if _cancelled.is_set() else "That took too many steps, so I stopped partway."
    return reply.text or " ".join(str(r["result"]) for r in last_results) or "Done."


def engine_label():
    """What the dock shows: the active engine, or why there is none."""
    return _engine.name.upper() if _engine else "OFFLINE" if time.time() < _retry_at else "STANDBY"


def new_conversation():
    if _engine:
        _engine.reset()


# ---------- 3. Classic commands ----------

def classic(query, reason):
    from Backend.helper import extract_yt_term
    text, ctx = query.lower(), tools.Context()
    if "whatsapp" in text or "whats app" in text:
        from Backend.whatsapp import whatsapp_handler
        whatsapp_handler(query)
        return ""
    if re.match(r"(open|launch|start) ", text):
        return run_tool("open_app", {"name": text.split(" ", 1)[1]}, ctx)
    if text.startswith("close "):
        return run_tool("close_app", {"name": text[6:]}, ctx)
    if text.startswith("play "):
        return run_tool("play_youtube", {"query": extract_yt_term(query) or text[5:]}, ctx)
    return f"My AI brain is offline. {reason}"


# ---------- Entry points ----------

_busy = threading.Lock()
HUSH = re.compile(r"(?:stop|cancel|quiet|be quiet|shut up|never ?mind|chup)", re.I)


def stop():
    """Interrupt speech, any open question and the running task."""
    _cancelled.set()
    voice.stop()
    resolve_pending(False)


def respond(text):
    if text:
        print(f"🤖 {text}")
        ui("showGeminiResponse", text)
        ui("addToChatHistory", text, "gemini")
        say(text)


def say(text):
    """Speak, and show it on screen meanwhile."""
    ui("setSpeaking", True)
    try:
        voice.speak(text)
    finally:
        ui("setSpeaking", False)


def handle(query, by_voice=False):
    """Process one request from start to finish. A new request interrupts the previous one."""
    query = normalise(query)
    if not query:
        return
    stop()
    with _busy:
        _cancelled.clear()
        if HUSH.fullmatch(query):
            return ui("hideActivity")
        try:
            if re.fullmatch(r"(?:new|clear|reset)(?: the)? (?:chat|conversation)", query.lower()):
                new_conversation()
                return respond("Fresh start. What's next?")
            command = instant(query) or instant(without_name(query))
            if command:
                result = run_tool(*command, tools.Context(cancelled=_cancelled.is_set), by_voice)
                return respond("Okay, I won't." if result == DECLINED else result)
            ui("showActivity", "thinking")
            try:
                answer = ask_ai(query, by_voice)
            except brain.AIUnavailable as e:
                answer = classic(query, str(e))
            if not _cancelled.is_set():
                respond(answer)
        except Exception as e:
            print(f"❌ {type(e).__name__}: {e}")
            respond("Sorry, something went wrong with that.")
        finally:
            ui("hideActivity")


def was_cancelled():
    return _cancelled.is_set()


def reminder_loop():
    """Announce reminders when due, including ones missed while the app was closed."""
    while True:
        try:
            for _, text, due in store.take_due_reminders():
                late = time.time() - due > 120
                message = f"{'Missed reminder' if late else 'Reminder'}: {text}"
                print(f"⏰ {message}")
                ui("showReminder", message)
                voice.speak(message)
        except Exception as e:
            print(f"⚠️  Reminder check failed: {e}")
        time.sleep(1)


def warm_up():
    """If the local model is the chosen engine, load it before the first question."""
    if (os.getenv("AI_PROVIDER") or "").lower() == "ollama":
        brain.OllamaBrain(tools.schemas()).warm_up()


def start_background():
    if (os.getenv("ENABLE_SYSTEM_MONITOR") or "true").lower() == "true":
        threading.Thread(target=monitor.watch, args=(lambda alert: ui("systemAlert", alert),), daemon=True).start()
    threading.Thread(target=warm_up, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    threading.Thread(target=tools.start_menu_apps, daemon=True).start()
