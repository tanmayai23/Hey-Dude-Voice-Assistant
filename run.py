"""Tarang launcher.

By default this skips face authentication (SKIP_FACE_AUTH=true in .env)
so OpenCV is never loaded — saves ~150 MB of RAM at startup. Set
SKIP_FACE_AUTH=false in .env to enable webcam-based login."""
import warnings

warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning)

import multiprocessing
import os
import sys
import traceback

from dotenv import load_dotenv

from Backend import paths

paths.prepare()  # the desktop icon can start it from anywhere
load_dotenv(os.path.join(paths.DATA, ".env"))

from Backend import desktop

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def start():
    skip_auth = os.getenv('SKIP_FACE_AUTH', 'true').lower() == 'true'

    if not skip_auth:
        print("=" * 50)
        print("🔐 Tarang - Face Authentication")
        print("=" * 50)
        try:
            # Import lazily so cv2 isn't loaded when face-auth is disabled.
            from Backend.auth.recognize import AuthenticateFace

            authenticated = AuthenticateFace()

            if not authenticated:
                print("\n❌ Authentication failed. Exiting.\n")
                desktop.tell("Your face was not recognised, so Tarang will close.")
                sys.exit(1)
            print("\n✅ Authentication successful!\n")

        except FileNotFoundError:
            print("\n⚠️  Face recognition model not found. To set up:")
            print("    1. python Backend/auth/sample.py")
            print("    2. python Backend/auth/trainer.py\n")
            if not desktop.ask("Face login is not set up yet. Continue without it?"):
                sys.exit(1)

        except Exception as e:
            print(f"\n⚠️  Face auth error: {e}")
            if not desktop.ask("Face login did not work. Continue without it?"):
                sys.exit(1)
    else:
        print("ℹ️  Face authentication skipped (SKIP_FACE_AUTH=true).")

    # Defer main import so .env is loaded and any auth import errors above
    # don't prevent the app from starting.
    from main import start as app_start
    app_start(window="--background" not in sys.argv)


if __name__ == '__main__':
    multiprocessing.freeze_support()
    if not desktop.first_copy():
        if "--background" not in sys.argv:
            desktop.show_window()
        sys.exit()
    desktop.quiet_output()
    try:
        start()
    except Exception as e:
        traceback.print_exc()
        desktop.tell(f"Tarang could not start.\n\n{e}")
        sys.exit(1)
