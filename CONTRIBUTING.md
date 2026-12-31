# Contributing to Tarang

Fixes, new features, translations and better documentation are all welcome. You do not need to ask first for small changes. For a big one, open an issue so nobody builds the same thing twice.

## Set up

Fork the repository on GitHub, then:

```powershell
git clone https://github.com/YOUR-NAME/tarang.git
cd tarang
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python run.py
```

Many commands work without an AI key. For the rest, add your own Gemini key to `.env`, or install Ollama. [Choose the AI](README.md#-choose-the-ai) explains both.

## Make a change

1. Create a branch: `git checkout -b my-change`
2. Make the change, and add a test if it changes what the app does.
3. Run the tests: `python -m unittest tests.agent_tests tests.guard_tests tests.install_tests`
4. Push the branch to your fork and open a pull request.

The tests use a temporary database. They never touch your real apps, contacts, microphone or AI account. GitHub runs them again on every pull request.

## Where things are

| To change | Look in |
|---|---|
| What it can do | [Backend/tools.py](Backend/tools.py): one function for each ability |
| How it understands requests and asks permission | [Backend/agent.py](Backend/agent.py) |
| The AI models | [Backend/brain.py](Backend/brain.py) |
| The window | [Frontend/](Frontend/): plain HTML, CSS and JavaScript, no build step |

The README shows [how to add an ability](README.md#-development-and-contributing) in a few lines.

## Build the installer

Install [Inno Setup 7](https://jrsoftware.org/isdl.php), then use a separate virtual environment so nothing extra gets in:

```powershell
python -m venv "$env:LOCALAPPDATA\TarangBuild\venv"
& "$env:LOCALAPPDATA\TarangBuild\venv\Scripts\activate"
pip install -r requirements.txt pyinstaller
python installer/build.py --iscc "C:\path\to\ISCC.exe"
```

The result is `dist/TarangSetup.exe`. Your `.env`, database and contacts are not included. For a new version, change the number in [installer/tarang.iss](installer/tarang.iss) and `get_app_info` in [main.py](main.py).

## Rules that keep people safe

- Anything that messages people, deletes, changes power or runs unknown programs needs `confirm=`, so it asks first.
- A tool that reads outside content (web pages, files, the screen) needs `reads_untrusted=True`.
- `@eel.expose` lets the page call a function. Expose only what the page needs, and check what it sends.
- Show text from users, files or the AI with `textContent`, never `innerHTML`.
- Never commit `.env`, keys, contacts, chats or pictures of real people.

Found a security problem? Please follow [SECURITY.md](SECURITY.md) instead of opening an issue.

## Be kind

Be respectful and patient, and talk about the code, not the person. Harassment is not tolerated, and the maintainer may remove comments or block people who ignore this.

By contributing, you agree that your work is shared under the project's [MIT License](LICENSE).
