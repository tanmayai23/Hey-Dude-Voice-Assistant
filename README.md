<div align="center">

![Tarang, your personal assistant for Windows](docs/banner.png)

# Tarang

**Talk to your Windows laptop in English or Hinglish. It opens apps, sends WhatsApp messages, sets reminders, explains what is on your screen, and asks before doing anything risky.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D4)](#-quickstart)
[![AI: Gemini or Ollama](https://img.shields.io/badge/AI-Gemini%20or%20Ollama-ff3355)](#-choose-the-ai)
[![Tests](https://github.com/tanmayai23/tarang/actions/workflows/tests.yml/badge.svg)](https://github.com/tanmayai23/tarang/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-5b5cff)](LICENSE)

[Quickstart](#-quickstart) · [What you can say](#-what-you-can-say) · [How it works](#-how-it-works) · [Privacy](#-privacy) · [Contribute](CONTRIBUTING.md)

![Demo: the hello screen, naming the assistant Nova, then setting a reminder by typing](docs/demo.webp)

</div>

## ✨ Highlights

- **Files, pictures and models in the ask bar.** Press **+** to add photos, PDFs, Word, Excel, PowerPoint and text files, a Drive link or a picture of your screen. Search Google, create an image, and choose how hard the AI thinks.
- **Your chats are saved and easy to manage.** The sidebar lists every chat. Open an old one to continue it, or search, rename, pin and delete.
- **It talks with you.** Ask everyday questions or just chat. It answers aloud, remembers the conversation, and shows when it is listening, thinking or speaking.
- **You name it.** Call it Nova, Dudo or anything else, then say "Hey Dudo" from across the room. It answers "Yes boss?" and listens, even with its window closed.
- **It works over any app.** Say its name or press a shortcut, and a small box opens at the top of the screen, ready to do what you say or type it for you.
- **It does several things from one sentence.** "Open Chrome, set the volume to 20 and note that I need milk."
- **It asks first.** WhatsApp messages and calls, clean-up, sleep, restart and shutdown all wait for your yes.
- **Everyday commands need no AI key.** Volume, reminders, weather, notes and more are understood on your laptop.
- **Pick your AI.** Google Gemini in the cloud, or a local model through Ollama.
- **It understands Hinglish.** "Mausam kaisa hai", "volume badha do", "screenshot le lo".

| Hello screen | Main screen |
|:---:|:---:|
| ![Hello friend screen with floating task cards](docs/hello.webp) | ![Main screen with saved chats in the sidebar, the glowing orb and the ask bar](docs/home.webp) |
| **Files and tools** | **Choosing the AI** |
| ![The plus menu with uploads, Google search and image creation](docs/menu.webp) | ![The model picker, from Auto to Qwen](docs/models.webp) |
| **Creating an image** | **Asking permission** |
| ![A robot drinking chai at sunset, drawn by Gemini on a free key](docs/picture.webp) | ![A yes or no question before shutting down the laptop](docs/permission.webp) |

## 🚀 Quickstart

You need Windows, [Python 3.11 or newer](https://www.python.org/downloads/), Microsoft Edge and a microphone. It is developed and tested on Windows 11 with Python 3.13.

```powershell
git clone https://github.com/tanmayai23/tarang.git
cd tarang
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python install.py
```

This adds a **Tarang** icon to your desktop and Start menu. Double-click it and the app opens in its own window. Press **Get started**, name your assistant, then tap the orb and talk, or just type.

> [!TIP]
> Try "remind me to stretch in 5 minutes" first. It works without any AI key.

The icon runs the app from this folder, so keep the folder. If you move it, make a new `.venv` there and run `python install.py` again. To remove Tarang from Windows, use Settings > Apps > Installed apps; your data and this folder stay.

Tarang was called Hey Dude before. Its data folder and settings keep the `HeyDude` name, so nothing is lost when you update. Run `python install.py` once to replace the old icon.

### For people without Python

[installer/build.py](installer/build.py) makes `dist/TarangSetup.exe`, a normal Windows installer that needs no Python or administrator password. [CONTRIBUTING.md](CONTRIBUTING.md#build-the-installer) explains how to build it. After installing, add an AI key with **Tarang settings file (AI key)** in the Start menu, then quit and reopen Tarang. Face login is only in the source version.

While developing, `python run.py` starts the same app with its messages in the terminal.

### Optional: starter shortcuts and contacts

`python Backend/database.py` adds shortcuts for popular apps and websites. If a `contacts.csv` exported from Google Contacts is in the project folder, it imports those contacts for WhatsApp too.

> [!WARNING]
> Run it only during setup. It rebuilds the shortcuts and contacts tables, so anything you added in Settings is removed. Notes, reminders and memories are kept.

## 🎙️ The listening box

![The listening box in four states: listening, thinking, speaking an answer and voice typing](docs/box.webp)

It opens over whatever you are using, and your cursor stays where it was. Open it in any of these ways:

- **Say "Hey" and the name:** "Hey Nova". It answers and listens. You can add the command in the same breath: "Hey Nova, open YouTube".
- **Press the shortcut:** <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>D</kbd>. If another app already uses it, the assistant picks a free one. Choose your own under **Profile > Assistant** in Settings.

Say "good night" or "bye" and it replies, then stops listening until you call it again. It also closes by itself when you stop talking. Press the shortcut again, or ✕, to close it sooner.

### Always ready

Closing the window does not stop the assistant. It keeps listening for its name, with an icon by the clock. Click the icon to open the window, or right-click it to pause listening, start with Windows, or quit.

The name is recognised on your laptop, using about 1% of the processor. The first start downloads the detector (33 MB) and the voice it speaks with (129 MB). Phrases that sound like the name can wake it now and then.

**Voice typing** writes your words into the app you are in. Press the keyboard button in the box or say "start typing":

| Say | It does |
|---|---|
| "Type" and a sentence | Types that one sentence |
| "New line" · "Next field" | Moves on without sending the message or form |
| "Comma" · "Full stop" · "Question mark" | Adds the mark |
| "Delete that" | Removes the last thing it typed |
| "Stop typing" | Goes back to taking commands |

Words appear after each short pause, not letter by letter. The app has to be running; minimised is fine.

## 🧠 Choose the AI

Questions and multi-step requests need one of these. Set it in `.env`:

| | Gemini | Ollama |
|---|---|---|
| **Runs** | In Google's cloud | On your laptop |
| **Setup** | Put a [Gemini API key](https://aistudio.google.com/apikey) in `GEMINI_API_KEY` | Install [Ollama](https://ollama.com), then `ollama pull qwen2.5:3b` |
| **Speed** | Depends on your internet | About 6 seconds for a chat and 15 for an action on our test laptop, without a graphics card |
| **Reads your screen** | Yes | With Qwen 3.5, or a vision model in `OLLAMA_VISION_MODEL` |
| **Live web search** | Yes, with billing on. Otherwise it looks through news headlines | News headlines |

With `AI_PROVIDER=auto`, it tries Gemini first and then Ollama. If Gemini refuses your key, its Google Cloud project may need billing turned on.

## 💬 What you can say

| You want to | Say something like |
|---|---|
| Start the day | "Good morning" · "What's the news" · "Mausam kaisa hai" |
| Remember things | "Remind me to call mom in 10 minutes" · "Take a note: buy milk" · "Remember that my exam is on 5 May" |
| Control the laptop | "Volume 40" · "Brightness 60" · "Mute" · "Lock the laptop" · "Screenshot le lo" |
| Open and play | "Open YouTube" · "Close Notepad" · "Play lofi on YouTube" |
| Message someone | "Tell Ravi I'm running late" · "Make a WhatsApp video call to Ravi" |
| Get help with work | "Explain the error on my screen" · "Summarise the text I copied" · "Find my resume and open it" |
| Check its health | "Battery status" · "RAM check" · "Saaf kar do" |
| Start over | "New chat". The old one stays in the sidebar |

While it is talking or working, press <kbd>Esc</kbd> or say "Hey" and its name to interrupt. <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>J</kbd> starts listening.

Add your own app shortcuts, websites and contacts with the Settings button at the top right. Rename the assistant, or change its shortcut, under **Profile > Assistant**.

## 🎛️ The ask bar

| Choice | What it does |
|---|---|
| **Auto** | Quick model for everyday questions, a deeper one for code, comparisons and long questions |
| **Everyday help** | Gemini 3.5 Flash Lite |
| **Deeper analysis** | Gemini 3.6 Flash, thinks before it answers |
| **Code and complex work** | Gemini 3.6 Flash, thinks the longest |
| **Qwen 2.5 3B** | Private: runs on your laptop. It reads text and Office files, not pictures or PDFs |
| **Qwen 3.5 2B** | Private: runs on your laptop, and reads pictures too. Get it with `ollama pull qwen3.5:2b` |

If a Gemini model is busy, another one steps in. **Task** mode is for jobs with several steps: it allows more of them and shows each one.

**Create image** uses `gemini-3.1-flash-lite-image` if billing is on for your key, and Google charges for that. On a free key, two Gemini models draw an illustration as SVG at the same time: you get the better one if it is ready within 12 seconds, and otherwise the quick one. **Search Google** answers in the chat if your key includes live search, and otherwise opens the results in your browser. **Add from Drive** works for files shared with "Anyone with the link".

You can add 5 files at a time, up to 20 MB each and 14 MB for a PDF.

## 🔍 How it works

Each request tries the quickest route first:

```mermaid
flowchart TD
    You(["You speak or type"]) --> Instant{"Simple command?"}
    Instant -->|yes| Risk{"Risky action?"}
    Instant -->|no| AI["AI agent<br/>Gemini or Ollama"]
    AI -->|picks a tool| Risk
    AI -->|no AI available| Classic["Keyword commands"]
    Classic --> Risk
    Risk -->|yes| Ask["Ask you: yes or no"]
    Risk -->|no| Tool["Run the tool"]
    Ask -->|yes| Tool
    Ask -->|no or no answer| Stop["Do nothing"]
    Tool -->|result, up to 8 rounds| AI
    Tool --> Reply(["Reply on screen and aloud"])
    AI --> Reply
```

The permission check is ordinary Python code around each tool, not an instruction to the AI, so the AI cannot skip it. After the assistant reads something from outside, such as a web page, your screen or your clipboard, it also asks before opening links or saving memories. This protects you from hidden instructions in that text.

| Part | Built with |
|---|---|
| Window and Python bridge | Eel, Microsoft Edge |
| Interface | HTML, CSS, jQuery, Bootstrap, a WebGL shader for the orb |
| Listening | Edge speech recognition, Google through SpeechRecognition, or Groq Whisper |
| Wake word | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), on the laptop |
| Speaking | [Supertonic 3](https://github.com/supertone-inc/supertonic) on the laptop, or edge-tts, Kokoro or the Windows voice |
| AI | Google Gen AI SDK, Ollama |
| Storage | SQLite, on your laptop |
| Face login | OpenCV (LBPH) |

## 🔧 Configuration

Everything is optional. [.env.example](.env.example) has the full list with links to get each key.

| Setting | Default | What it does |
|---|---|---|
| `AI_PROVIDER` | `auto` | `auto`, `gemini` or `ollama` |
| `GEMINI_API_KEY` | none | Turns on Gemini |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Which Gemini model to try first. If it is busy, another one steps in |
| `GEMINI_DEEP_MODEL` | `gemini-3.6-flash` | Model for Deeper analysis and code |
| `OLLAMA_MODEL` | `qwen2.5:3b` | Local model; it must support tools |
| `OLLAMA_VISION_MODEL` | none | Local model that can look at your screen |
| `HEYDUDE_VOICE` | `laptop-male` | The voice until you choose one in Settings: `laptop-male` or `laptop-female` (on your laptop), any edge-tts voice (online), or `offline` for the Windows voice |
| `ENABLE_HOTWORD` | `true` | Listen for "Hey" and the name. To pause it for a while, use the icon by the clock |
| `ENABLE_SYSTEM_MONITOR` | `true` | Alerts for high RAM or CPU and low battery |
| `SKIP_FACE_AUTH` | `true` | Set to `false` to require the face login |
| `GROQ_API_KEY` | none | Speech recognition with Groq Whisper |
| `TTS_PROVIDER`, `DEEPINFRA_API_KEY`, `KOKORO_VOICE` | none | Paid Kokoro voice from DeepInfra |

### Face login

It is off by default. To use it, take photos of your face, train the model, then set `SKIP_FACE_AUTH=false` in `.env`:

```powershell
python Backend/auth/sample.py
python Backend/auth/trainer.py
```

It is a convenience, not strong security: a good photo may fool it. More in the [face login guide](Backend/auth/README.md).

## 🔒 Privacy

There is no server or account for this app. Your chats are saved in `%LOCALAPPDATA%\HeyDude\chats.db` on your laptop, and added files next to it. Deleting a chat deletes its files. Notes, reminders, memories, contacts and your face model are in the project folder, and git ignores them. If you keep that folder somewhere OneDrive syncs, such as the Desktop, OneDrive copies them too. If you installed Tarang with `TarangSetup.exe`, everything is in `%LOCALAPPDATA%\HeyDude` instead, and uninstalling keeps it. Some features do need online services:

| When | What leaves your laptop | Where it goes |
|---|---|---|
| You talk or use voice typing | Your voice | The Edge or Google speech service, or Groq if you add its key |
| The wake word is on | Nothing, until it hears its name. A command said in the same breath is then sent to be written down | Google, or Groq if you add its key. If the detector on your laptop cannot start, clips of sound near the microphone go to Google instead |
| It talks | Nothing with the laptop voices or the Windows voice. The reply text with an online voice, and until the laptop voice has downloaded | Microsoft, or DeepInfra for Kokoro |
| You ask Gemini something | Your request, the earlier messages of that chat, your name from Settings, saved memories, results of the actions it takes, files you add, and any screen or copied text you ask about | Google. Nothing with a **Qwen** model in the model picker or `AI_PROVIDER=ollama` |
| You use Search Google, or add a Drive link | The search, or the link | Google |
| You ask for weather, news or recent facts | The city or topic | Open-Meteo, Google News |

The app only answers its own window, so other websites open on your laptop cannot use it or read your chats. When the AI looks up a contact, it gets matching names but not phone numbers.

## 📁 Project structure

```text
├── install.py               Adds the desktop icon, or removes it
├── installer/               Builds TarangSetup.exe
├── run.py                   Start here: face login, then the app
├── main.py                  Opens the window and starts background work
├── hotword_detection.py     Online wake word, if the one on the laptop cannot start
├── Backend/
│   ├── agent.py             Understands requests, runs steps, asks permission
│   ├── tools.py             The 32 things it can do
│   ├── brain.py             Gemini and Ollama
│   ├── paths.py             Where the program and its data are
│   ├── chats.py             Saved chats, kept outside the project folder
│   ├── files.py             Files added to a question
│   ├── command.py           Microphone and messages from the interface
│   ├── guard.py             Keeps other websites out of the app
│   ├── desktop.py           One copy at a time, its window and log file
│   ├── listen_box.py        The box over other apps, and its shortcut
│   ├── dictation.py         Voice typing
│   ├── ears.py              Hears whole sentences
│   ├── voice.py             Speaking
│   ├── store.py             Memories, notes, reminders, the assistant's name
│   ├── monitor.py           RAM, CPU and battery alerts, clean-up
│   ├── sounds.py            How a name may sound, in any accent
│   ├── tray.py              The icon by the clock
│   ├── wake_word.py         Hears "Hey" and the name on this laptop
│   └── auth/                Face login
├── Frontend/
│   ├── index.html
│   ├── welcome.js           Hello screen and naming
│   ├── orb.js               The living orb
│   ├── main.js              Voice and stats
│   ├── chats.js             Sidebar and conversation
│   ├── composer.js          Ask bar: + menu, model picker, Chat and Task
│   └── vendor/              Bundled libraries, so the window opens offline
└── tests/                   Run them before a pull request
```

## 🧪 Development and contributing

Run the tests. They use a temporary database and never touch your real apps, contacts, microphone or AI account:

```powershell
python -m unittest tests.agent_tests tests.guard_tests tests.install_tests
```

To teach it something new, add a function to [Backend/tools.py](Backend/tools.py). The AI picks it up from the description:

```python
import random

@tool("Flip a coin.")
def flip_coin(ctx):
    return random.choice(["Heads", "Tails"])
```

Add `confirm=` to make it ask first. Issues and pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) explains how. Please report security problems privately, as [SECURITY.md](SECURITY.md) describes.

## 🩺 Troubleshooting

| Problem | Try this |
|---|---|
| "My AI brain is offline" | Read the reason it gives. Usually the Gemini key is missing or needs billing, or Ollama is not running |
| It does not hear you | Allow the microphone in Windows Settings > Privacy & security > Microphone, and check your internet |
| It misses "Hey" and its name | In Settings > Profile > Assistant, press **Teach it my voice** and say the name three times. Longer names work better than very short ones |
| The face login refuses you | Retrain in the light you normally use, or set `SKIP_FACE_AUTH=true` |
| WhatsApp does not open | Install WhatsApp Desktop and sign in |
| The window does not open | Open `http://localhost:8006` in Edge. If that fails, read `HeyDude.log` in `%LOCALAPPDATA%\HeyDude` |

## 📄 License

[MIT](LICENSE) © [tanmayai23](https://github.com/tanmayai23)

Built with [Eel](https://github.com/python-eel/Eel), [Ollama](https://ollama.com), [edge-tts](https://github.com/rany2/edge-tts), [OpenCV](https://opencv.org), [Bootstrap](https://getbootstrap.com), [SiriWave](https://github.com/kopiro/siriwave) and the [Outfit](https://fonts.google.com/specimen/Outfit) font. These keep their own licenses; the face detector file from OpenCV has its Intel license inside it.
