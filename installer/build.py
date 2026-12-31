"""Builds dist/TarangSetup.exe, which installs Tarang on a PC without Python.

    pip install -r requirements.txt pyinstaller
    python installer/build.py --iscc "C:\\path\\to\\ISCC.exe"

Use a fresh virtual environment, or packages the app does not need may end up in the installer.
ISCC.exe is part of Inno Setup 7: https://jrsoftware.org/isdl.php
Only the files named here go in, so your .env, database, contacts and face pictures stay out.
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Outside the project folder: OneDrive would upload hundreds of megabytes of temporary files
WORK = os.path.join(os.environ["LOCALAPPDATA"], "TarangBuild", "work")


def build_app(work):
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed", "--name", "Tarang",
        "--icon", os.path.join(ROOT, "Frontend", "bars.ico"),
        "--add-data", os.path.join(ROOT, "Frontend") + os.pathsep + "Frontend",
        "--add-data", os.path.join(ROOT, "LICENSE") + os.pathsep + ".",
        "--collect-all", "sherpa_onnx",
        "--collect-data", "speech_recognition",  # has the FLAC encoder that Google's speech recognition needs
        "--exclude-module", "cv2",  # face login needs its own training scripts, so it is only in the source version
        "--distpath", os.path.join(work, "app"), "--workpath", os.path.join(work, "build"), "--specpath", work,
        os.path.join(ROOT, "run.py"),
    ], check=True, cwd=ROOT)


def write_settings(work):
    """The settings file of a new installation: the example, without its placeholder key."""
    with open(os.path.join(ROOT, ".env.example"), encoding="utf-8") as file:
        text = file.read()
    placeholder = "GEMINI_API_KEY=your_gemini_api_key_here"
    if placeholder not in text:
        sys.exit(f".env.example no longer contains {placeholder}")
    text = text.replace("# Copy this file to .env and fill in what you need.",
                        "# Settings for Tarang. Save this file, then quit Tarang (icon by the clock) and open it again.")
    text = text.replace(placeholder, "GEMINI_API_KEY=")
    with open(os.path.join(work, "settings.env"), "w", encoding="utf-8") as file:
        file.write(text)


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--iscc", default=shutil.which("ISCC"), help="path of ISCC.exe from Inno Setup")
    options.add_argument("--work", default=WORK, help="folder for temporary files")
    options = options.parse_args()
    if not options.iscc or not os.path.exists(options.iscc):
        sys.exit("ISCC.exe was not found. Install Inno Setup and pass its path with --iscc.")
    work = os.path.abspath(options.work)
    os.makedirs(work, exist_ok=True)
    build_app(work)
    write_settings(work)
    subprocess.run([options.iscc, "/Qp", f"/DWork={work}", f"/O{os.path.join(ROOT, 'dist')}",
                    os.path.join(ROOT, "installer", "tarang.iss")], check=True)


if __name__ == "__main__":
    main()
