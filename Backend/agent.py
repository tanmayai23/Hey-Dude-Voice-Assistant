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

from Backend import brain, chats, files, listen_box, monitor, store, tools, voice

MAX_STEPS = 8
TASK_STEPS = 20  # in Task mode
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
        if ctx.task:
            detail = max((v for v in args.values() if isinstance(v, str)), key=len, default="")
            ui("taskStep", name.replace("_", " ").capitalize(), detail[:80])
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


def _clock(_):
    return f"It's {dt.datetime.now():%I:%M %p}, boss.".replace("It's 0", "It's ")


def _date(_):
    now = dt.datetime.now()
    return f"It's {now:%A}, {now.day} {now:%B %Y}, boss."


def _sum(m):
    a, sign, b = float(m[1]), m[2].lower().strip(), float(m[3])
    if sign in ("/", "divided by") and not b:
        return "Nothing can be divided by zero, boss."
    answer = (a + b if sign in ("+", "plus") else a - b if sign in ("-", "minus") else a / b if sign in ("/", "divided by")
              else a * b / 100 if "of" in sign else a * b)
    return f"That's {round(answer, 4):.15g}, boss."


GREETINGS = ("Hello boss! What can I do for you?", "I'm great, boss. How are you?", "Main badhiya hoon boss, aap kaise ho?",
             "Anytime, boss.", "Koi baat nahi, boss.")
SMALL_TALK = [(re.compile(pattern, re.I), answer) for pattern, answer in [
    (r"(?:hi|hey|hello|hii+|namaste)(?: there| boss)?", lambda m: GREETINGS[0]),
    (r"(?:(?:hi|hey|hello),? )?how are you(?: doing)?(?: today)?", lambda m: GREETINGS[1]),
    (r"(?:(?:hi|hey|hello),? )?(?:aap |tum )?kais[ae] (?:ho|hai|hain)(?: aap| tum)?", lambda m: GREETINGS[2]),
    (r"(?:ok(?:ay)? )?(?:thanks|thank you)(?: so much| a lot| very much)?(?: boss)?", lambda m: GREETINGS[3]),
    (r"(?:shukriya|dhanyava+d)(?: boss)?", lambda m: GREETINGS[4]),
    (r"(?:what is|what's) your name|who are you|(?:aap ?ka|tumhara|tera) na+m kya (?:hai|h)",
     lambda m: f"I'm {store.assistant_name()}, your personal assistant, boss."),
    (r"(?:(?:what is|what's|tell me) )?(?:the )?(?:current )?time(?: is it)?(?: now| right now)?|what time is it(?: now| right now)?"
     r"|(?:abhi )?(?:time kya (?:hua|ho raha)|kitne baje)(?: (?:hai|hain|h))?|(?:abhi )?time kya hai", _clock),
    (r"(?:(?:what is|what's|tell me) )?(?:the |today's )?(?:date|day)(?: is it)?(?: today)?|(?:what|which) (?:day|date) is (?:it|today)(?: today)?"
     r"|aaj (?:kya |kaun ?si )?(?:date|tarikh|din)(?: kya)?(?: (?:hai|h))?|aaj kaun ?sa din (?:hai|h)", _date),
    (r"(?:(?:what is|what's|tell me) )?(?:the )?(?:current )?(?:time and (?:the )?date|date and (?:the )?time)(?: is it)?(?: now| today)?",
     lambda m: _clock(m).replace(", boss.", f" on {_date(m)[5:]}")),
    # Spaces are needed around - and /, so "24/7" and dates are left to the AI
    (r"(?:(?:what is|what's|calculate) )?(\d{1,12}(?:\.\d{1,6})?)( ?[+*x×] ?| - | / | plus | minus | times | into | multiplied by | divided by "
     r"| ?% of | percent of )(\d{1,12}(?:\.\d{1,6})?)", _sum),
]]


def small_talk(query):
    """The answer to a greeting, the time, the date or a simple sum, which need no AI. Otherwise None."""
    for pattern, answer in SMALL_TALK:
        match = pattern.fullmatch(query)
        if match:
            return answer(match)
    return None


# ---------- 2. The AI agent ----------

_engine = None
_engine_local = None  # the local model _engine was picked for, or None if any engine may answer
_go_back_at = 0.0  # when to try Gemini again after the local AI had to step in
_engine_error = ""
_retry_at = 0.0


def _use(engine):
    global _engine, _go_back_at
    if _engine is None or _engine.name != engine.name:
        print(f"🧠 Using {engine.name} ({engine.model})")
        _go_back_at = time.time() + 300
    _engine = engine


MODELS = [("auto", "Auto", "Adapts to your question"),
          ("fast", "Everyday help", "Gemini 3.5 Flash Lite, fastest"),
          ("deep", "Deeper analysis", "Gemini 3.6 Flash, thinks first"),
          ("code", "Code and complex work", "Gemini 3.6 Flash, thinks longest"),
          ("private", "Qwen 2.5 3B", "Private: runs on this laptop"),
          ("qwen3.5", "Qwen 3.5 2B", "Private, and can read pictures")]
LOCAL = {"private": None, "qwen3.5": "qwen3.5:2b"}  # choices that never use Gemini; None is OLLAMA_MODEL
DO_IT = re.compile(r"(?:open|launch|start|close|play|set|turn|send|remind|find|search|show|take|download)\b", re.I)
CODE = re.compile(r"```|\b(?:code|coding|program|function|script|python|java|javascript|html|css|sql|regex|debug|algorithm)\b", re.I)
DEEP = re.compile(r"\b(?:detail(?:s|ed)?|analy[sz]e|analysis|compare|comparison|pros and cons|step by step|essay|summar(?:y|i[sz]e)"
                  r"|solve|prove|derive|equation|study plan|in depth)\b", re.I)


def _locked(model):
    """Why a model cannot be used on this laptop, or ""."""
    if model == "auto" or model in LOCAL:
        return ""
    if not os.getenv("GEMINI_API_KEY"):
        return "Needs a Gemini key"
    return "Turned off by AI_PROVIDER" if (os.getenv("AI_PROVIDER") or "").lower() == "ollama" else ""


def chosen_model():
    chosen = store.setting("ai_model", "auto")
    return chosen if chosen in [m[0] for m in MODELS] and not _locked(chosen) else "auto"


@eel.expose
def get_models():
    own = os.getenv("OLLAMA_MODEL")  # someone's own choice of local model goes by its own name
    return {"chosen": chosen_model(), "models": [{"id": i, "title": own if own and i == "private" else title,
                                                  "note": _locked(i) or note, "locked": bool(_locked(i))}
                                                 for i, title, note in MODELS]}


@eel.expose
def set_model(model):
    if model in [m[0] for m in MODELS] and not _locked(model):
        store.save_setting("ai_model", model)
        threading.Thread(target=warm_up, daemon=True).start()
    return chosen_model()


def level_for(query, by_voice=False):
    """How hard to think about a question: fast, deep or code."""
    chosen = chosen_model()
    if chosen in brain.LEVELS:
        return chosen
    if chosen in LOCAL or DO_IT.match(query) or by_voice:
        return "fast"
    return "code" if CODE.search(query) else "deep" if DEEP.search(query) or len(query) > 400 else "fast"


def _engines():
    """The engines to try: the one in use, or all that fit the chosen model."""
    global _engine, _engine_local, _retry_at
    chosen = chosen_model()
    local = chosen if chosen in LOCAL else None
    if local != _engine_local:
        _engine, _engine_local, _retry_at = None, local, 0.0
    elif _engine and _engine.name == "Ollama" and not local and time.time() > _go_back_at:
        _engine = None
    if _engine:
        return [_engine]
    return [brain.OllamaBrain(tools.schemas(), LOCAL[local])] if local else brain.candidates(tools.schemas())


def ask_ai(query, by_voice, chat=None, attached=(), task=False, made=None):
    """Answer with the AI, or raise AIUnavailable. Only the first call may switch engine:
    once tools have run, retrying on another engine could repeat an action."""
    global _engine, _engine_error, _retry_at
    engines, level = _engines(), level_for(query, by_voice)
    if _engine is None and time.time() < _retry_at:
        raise brain.AIUnavailable(_engine_error)

    facts = store.memories()
    me = store.profile()
    context = f"[Now: {dt.datetime.now():%A %Y-%m-%d %H:%M}. Your name: {store.assistant_name()}."
    if me["name"]:
        context += f" User: {me['name']}."
    if facts:
        context += " Remembered facts: " + "; ".join(facts) + "."
    if by_voice:
        context += " Spoken."
    if level != "fast":
        context += (" This answer is read on screen: be thorough and well organised, use markdown, put code in fenced"
                    " blocks and write maths in plain text, not LaTeX. Start with a one or two sentence summary, which is the part spoken aloud.")
    if task:
        context += (" Task mode: work through every step with your tools until the whole task is done, and check each result."
                    " Then say what you did and what did not work.")
    message = f"{context}]\n{query}"

    reply, errors = None, []
    for engine in engines:
        engine.cancelled, engine.level = _cancelled.is_set, level
        shared = attached
        if engine.chat != chat:  # another chat was opened, or this engine is new to it
            earlier = chats.exchanges(chat)
            engine.load(earlier)
            engine.chat, engine.untrusted = chat, bool(earlier)  # what a saved chat has read is not known
            if not attached:  # a reopened chat: hand over its files again, as they are not in the saved text
                shared = files.chosen(chats.files_of(chat, "user")[-files.MAX_FILES:])
                if engine.name == "Ollama":
                    shared = [f for f in shared if engine.reads(f)]  # it can still talk about the rest
                shared = [] if files.too_big(shared) else shared
        try:
            reply = engine.start(message, shared) if shared else engine.start(message)
            _use(engine)
            break
        except brain.AIUnavailable as e:
            engine.drop_turn()
            errors.append(str(e))
            if _cancelled.is_set():
                return ""
            if isinstance(e, brain.CannotDo):
                raise brain.CannotDo(" ".join(errors)) from e
    if reply is None:
        _engine, _engine_error, _retry_at = None, " ".join(errors) or "No AI engine is set up.", time.time() + 15
        raise brain.AIUnavailable(_engine_error)

    engine, ctx = _engine, tools.Context(_engine, _cancelled.is_set)
    ctx.task = task
    engine.untrusted = engine.untrusted or bool(shared)
    ctx.untrusted = engine.untrusted  # a file may hold instructions written by someone else
    ctx.files = made if made is not None else []
    last_results = []
    try:
        for _ in range(TASK_STEPS if task else MAX_STEPS):
            if not reply.calls or _cancelled.is_set():
                break
            last_results = [{"id": c["id"], "name": c["name"], "result": run_tool(c["name"], c["args"], ctx, by_voice)}
                            for c in reply.calls]
            engine.untrusted = ctx.untrusted  # it stays in the conversation, so later questions need care too
            reply = engine.tool_results(last_results)
    except brain.AIUnavailable:
        engine.drop_turn()
        return " ".join(str(r["result"]) for r in last_results)  # the actions did happen; report them
    if _cancelled.is_set() or reply.calls:
        engine.drop_turn()  # never leave unanswered tool calls in the history
        return "" if _cancelled.is_set() else "That took too many steps, so I stopped partway."
    return reply.text or " ".join(str(r["result"]) for r in last_results) or "Done."


def _helper():
    """An engine for a single job outside the conversation."""
    engine = (_engines() or [None])[0]
    if not engine:
        raise brain.CannotDo("That needs a Gemini key.")
    engine.cancelled = _cancelled.is_set
    return engine


def search_google(query):
    """A live answer when the Gemini key allows it, otherwise the results page in the browser."""
    try:
        return _helper().search(query)
    except brain.AIUnavailable as e:
        print(f"🔎 Opening Google instead: {e}")
    if _cancelled.is_set():
        return ""
    tools.google_in_browser(tools.Context(), query)
    return f"I opened the Google results for “{query}” in your browser, boss."


def engine_label():
    """What the dock shows: the active engine, or why there is none."""
    return _engine.name.upper() if _engine else "OFFLINE" if time.time() < _retry_at else "STANDBY"


def new_conversation():
    """Leave the open chat. The next question starts, and saves, another one."""
    chats.current = None
    ui("newChat")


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


def spoken(text):
    """The start of a long written answer: nobody wants a page of notes or code read out."""
    text = voice.clean(text)
    if len(text) <= 320:
        return text
    start = ""
    for sentence in re.split(r"(?<=[.!?।]) ", text):
        if start and len(start) + len(sentence) > 260:
            break
        start += sentence[:260] + " "
    return start + "The rest is on your screen."


def respond(text, chat=None, made=(), written=False):
    """Show, save (when it belongs to a chat) and speak a reply. Of a written one only the start is spoken."""
    if text:
        print(f"🤖 {text}")
        if chat:
            chats.add_answer(chat, text, made)
        ui("showGeminiResponse", text, chat, list(made))
        say(spoken(text) if written else text)


def say(text):
    """Speak, and show it on screen meanwhile."""
    ui("setSpeaking", True)
    try:
        voice.speak(text)
    finally:
        ui("setSpeaking", False)


def handle(query, by_voice=False, options=None):
    """Process one request from start to finish. A new request interrupts the previous one.

    options come from the typing box: files, tool ("search" or "image") and task (True for Task mode).
    """
    options = options or {}
    attached, job, task = files.chosen(options.get("files")), options.get("tool"), bool(options.get("task"))
    said, query = str(query or "").strip(), normalise(query)
    if not query and re.search(r"\w", said):
        query = "hello"  # only its name was said
    if not query:
        return
    stop()
    chat = None
    with _busy:
        _cancelled.clear()
        if HUSH.fullmatch(query):
            return ui("hideActivity")
        try:
            if re.fullmatch(r"(?:new|clear|reset)(?: the)? (?:chat|conversation)", query.lower()):
                new_conversation()
                return respond("Fresh start. What's next?")
            chat = chats.add_question(said, attached)
            ui("chatQuestion", chat, said, attached)
            if files.too_big(attached):
                return respond("Those files are too big together. Please send fewer at a time.", chat)
            if job == "search":
                ui("showActivity", "searching Google")
                return respond(search_google(query), chat, written=True)
            if job == "image":
                ctx = tools.Context(_helper(), _cancelled.is_set)
                result = run_tool("create_image", {"prompt": query}, ctx)
                return None if _cancelled.is_set() else respond(result, chat, ctx.files)
            command = None if attached else instant(query) or instant(without_name(query))
            if command:
                result = run_tool(*command, tools.Context(cancelled=_cancelled.is_set), by_voice)
                return respond("Okay, I won't." if result == DECLINED else result, chat)
            quick = None if attached or task else small_talk(query) or small_talk(without_name(query))
            if quick:
                return respond(quick, chat)
            ui("showActivity", "thinking")
            made = []
            try:
                answer = ask_ai(query, by_voice, chat, attached, task, made)
            except brain.CannotDo as e:
                answer = str(e)
            except brain.AIUnavailable as e:
                answer = f"I could not read that. {e}" if attached else classic(query, str(e))
            if not _cancelled.is_set():
                respond(answer, chat, made, written=level_for(query, by_voice) != "fast")
        except Exception as e:
            print(f"❌ {type(e).__name__}: {e}")
            respond("Sorry, something went wrong with that.", chat)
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


def warm_up(always=True):
    """If a model on this laptop is chosen, load it before the first question.

    With always=False only if it left the memory, as warming up makes it forget what it read of the open chat.
    """
    chosen = chosen_model()
    if chosen in LOCAL or (os.getenv("AI_PROVIDER") or "").lower() == "ollama":
        engine = brain.OllamaBrain(tools.schemas(), LOCAL.get(chosen))
        if always or not engine.loaded():
            engine.warm_up()


def get_ready():
    """Someone is about to ask something: have the model loaded by the time they finish speaking."""
    threading.Thread(target=warm_up, args=(False,), daemon=True).start()


def start_background():
    if (os.getenv("ENABLE_SYSTEM_MONITOR") or "true").lower() == "true":
        threading.Thread(target=monitor.watch, args=(lambda alert: ui("systemAlert", alert),), daemon=True).start()
    threading.Thread(target=warm_up, daemon=True).start()
    threading.Thread(target=reminder_loop, daemon=True).start()
    threading.Thread(target=tools.start_menu_apps, daemon=True).start()
