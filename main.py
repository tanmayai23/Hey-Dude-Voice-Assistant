import os
import eel
import threading
import warnings

# Suppress all DeprecationWarnings including pkg_resources
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="eel")

from Backend.features import *
from Backend.command import *
from Backend import agent, listen_box, monitor, wake_word
  
# we do this beacuse we have to do multithreading
def start():
    eel.init('Frontend')
    
    # Reminders, plus the list of installed apps
    agent.start_background()
    
    # The listening box over other apps, opened by the keyboard shortcut
    listen_box.start(on_shortcut=toggle_box, on_close=stop_assistant, on_answer=agent.resolve_pending)

    # Start hotword detection in background thread
    def start_hotword_detection():
        """Start hotword detection in a separate thread"""
        try:
            if wake_word.available():
                try:
                    wake_word.listen(open_box)
                except Exception as e:
                    print(f"⚠️  Offline wake word failed, using the online one: {e}")
            from hotword_detection import listen_for_hotword
            print("\n🎤 Starting Hotword Detection...")
            listen_for_hotword(open_box)
        except Exception as e:
            print(f"❌ Hotword detection error: {e}")
    
    # Start hotword detection in daemon thread
    if (os.getenv("ENABLE_HOTWORD") or "true").lower() == "true":
        threading.Thread(target=start_hotword_detection, daemon=True).start()
        
    # Play startup sound when application starts
    print("="*50)
    print("🎙️  Hey Dude Voice Assistant Started")
    print("="*50)
    try:
        def play_startup_sound():
            playassistantsound()
        
        startup_thread = threading.Thread(target=play_startup_sound)
        startup_thread.daemon = True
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
    def close_app():
        """Function to close the application"""
        stop_assistant()
        os._exit(0)  # sys.exit() would only end this one request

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

    @eel.expose
    def play_sound(sound_file):
        """Function to play sound files"""
        try:
            # Import playsound here to avoid startup errors
            from playsound import playsound
            
            # Play sound in a separate thread to avoid blocking
            def play_in_thread():
                playsound(sound_file)
            
            thread = threading.Thread(target=play_in_thread)
            thread.daemon = True
            thread.start()
            return {"status": "success", "message": f"Playing {sound_file}"}
        except ImportError:
            return {"status": "error", "message": "Playsound library not found. Install with: pip install playsound==1.2.2"}
        except Exception as e:
            return {"status": "error", "message": str(e)}


    # Debug helper: send a test recognition result from Python to the frontend
    @eel.expose
    def debug_send_test(text="Hello from backend (debug)"):
        """Send a test message to the frontend's receiveRecognitionResult handler.

        Returns a status dict so the frontend can confirm the RPC succeeded.
        """
        try:
            # Call the JS function exposed as receiveRecognitionResult
            eel.receiveRecognitionResult(text)()
            return {"status": "ok", "sent": text}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    # Start the Eel server and open browser automatically in Edge app mode
    os.system('start msedge.exe --app="http://localhost:8006"')
    eel.start('index.html', mode=None, host='localhost', port=8006, block=True)



        
