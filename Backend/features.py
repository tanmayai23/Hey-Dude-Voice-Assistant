import os

import eel
from playsound3 import playsound


@eel.expose
def playassistantsound():
    """Play the assistant's start sound."""
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sound = os.path.join(root, "Frontend", "assets( images )", "Audio", "start_sound.mp3")
        if os.path.exists(sound):
            playsound(sound)
    except Exception as e:
        print(f"⚠️  Could not play the start sound: {e}")
