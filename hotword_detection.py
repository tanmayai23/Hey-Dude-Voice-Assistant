"""
The online wake word, used only when the one on this laptop (Backend/wake_word.py) cannot be.
It sends what is said near the microphone to Google's free speech service.
"""

import speech_recognition as sr
import time

from Backend import command, store
from Backend.ears import Ears

def listen_for_hotword(on_wake, wanted=lambda: True):
    """Listen while wanted(); call on_wake(command) when called. command is "" if only the name was said."""
    recognizer = Ears(pause=0.6)

    print(f"🎤 Say 'Hey {store.call_name().title()}' at any time")
    with sr.Microphone() as source:
        recognizer.calibrate(source, duration=1)
        while wanted():
            try:
                audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)
                if command.is_listening():
                    continue  # that was meant for the open conversation
                found = recognizer.recognize_google(audio, language="en-in", show_all=True)
                for guess in found["alternative"] if found else []:
                    rest = store.after_wake(guess.get("transcript"))  # read every time, so a new name works at once
                    if rest is not None:
                        print(f"✅ Called: {guess['transcript']}")
                        on_wake(rest)
                        break
            except (sr.WaitTimeoutError, sr.UnknownValueError):
                continue
            except sr.RequestError as e:
                print(f"❌ Wake word: speech service error: {e}")
                time.sleep(5)
            except Exception as e:
                print(f"❌ Wake word: {e}")
                time.sleep(1)


def main():
    """Main function to start hotword detection"""
    try:
        listen_for_hotword(print)
    except KeyboardInterrupt:
        print("\n✅ Hotword detection stopped")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")

if __name__ == "__main__":
    main()
