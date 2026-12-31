import os
import bottle
import eel
import threading
import time
import warnings

# Suppress all DeprecationWarnings including pkg_resources
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="eel")

from Backend.features import *
from Backend.command import *
from Backend import agent, desktop, files, guard, listen_box, monitor, paths, store, tray, voice, wake_word
import Backend.config  # noqa: F401  (registers the functions behind the Settings page)
  

def hear_name():
    """Listen for the wake word for as long as the app runs."""
    unspellable = None  # a name the detector on this laptop cannot do
    while True:
        if not wake_word.enabled():
            time.sleep(1)
            continue
        try:
            if wake_word.available() and store.call_name() != unspellable:
                wake_word.fetch()
                wake_word.listen(called, is_listening)
                continue
        except ValueError:
            unspellable = store.call_name()
        except Exception as e:
            print(f"⚠️  The wake word on this laptop does not work, using the online one: {e}")
        name, until = store.call_name(), time.time() + 600  # then try the one on this laptop again
        try:
            from hotword_detection import listen_for_hotword
            listen_for_hotword(lambda rest: open_box(rest, "" if rest else ANSWERS[0]),
                               lambda: time.time() < until and wake_word.enabled() and store.call_name() == name)
        except Exception as e:
            print(f"❌ Wake word: {e}")
            time.sleep(10)


def window_closed(page, still_open):
    """Closing the window leaves the assistant listening; the icon by the clock ends it."""
    if not still_open and not store.setting("told_tray"):
        store.save_setting("told_tray", "yes")
        tray.notify("I'm still here", f"Say “Hey {store.call_name().title()}” any time. To quit, right-click my icon by the clock.")


def quit_app():
    stop_assistant()
    os._exit(0)  # the web server and the microphone threads have no other way to end


# we do this beacuse we have to do multithreading
def start(window=True):
    eel.init(os.path.join(paths.PROGRAM, 'Frontend'))
    
    files.sweep()

    # Reminders, plus the list of installed apps
    agent.start_background()
    
    # The listening box over other apps, opened by the keyboard shortcut
    listen_box.start(on_shortcut=toggle_box, on_close=stop_assistant, on_answer=agent.resolve_pending)

    # Hear "Hey" and the name, even when the window is closed
    threading.Thread(target=hear_name, daemon=True).start()
    voice.prepare(PHRASES)
    tray.start(on_quit=quit_app)

    # Play startup sound when application starts
    print("="*50)
    print("🎙️  Tarang Started")
    print("="*50)
    try:
        def play_startup_sound():
            playassistantsound()
        
        startup_thread = threading.Thread(target=play_startup_sound)
        startup_thread.daemon = True
        if window:
            startup_thread.start()
    except Exception as e:
        pass

    # Add Python functions to be called from JavaScript
    @eel.expose
    def get_app_info():
        return {
            'name': '',
            'version': '2.0.0',
            'status': 'Ready'
        }

    @eel.expose
    def get_system_stats():
        """Live numbers for the bar at the bottom of the window."""
        return {**monitor.stats(), "ai": agent.engine_label()}

    @eel.expose
    def run_cleanup():
        """The user pressed "Haan" on the high-memory alert."""
        threading.Thread(target=lambda: agent.ui("systemAlertResolved", {"message": monitor.clean_up()}), daemon=True).start()

    @eel.expose
    def reset_chat():
        """Forget the current conversation (saved facts, notes and reminders stay)."""
        stop_assistant()
        agent.new_conversation()

    # Start the Eel server and open browser automatically in Edge app mode
    if window:
        desktop.open_window()
    eel.start('index.html', mode=None, host='localhost', port=8006, block=True, close_callback=window_closed,
              app=guard.protect(bottle.default_app()))



        
