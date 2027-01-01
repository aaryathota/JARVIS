import queue
import threading
import time

try:
    import audioop
except ImportError:                  # removed from newer Pythons; only the level meter needs it
    audioop = None
import speech_recognition as sr

import jarvis_events
import utils

# ---- MUTE: press this key (any window) to stop / resume listening.  Needs: pip install keyboard
MUTE_KEY = "f8"
MUTED = False


def set_muted(on):
    global MUTED
    MUTED = bool(on)
    print(f"[MUTE] Muted - press {MUTE_KEY.upper()} to unmute" if MUTED else "[MUTE] Listening again")
    jarvis_events.emit("muted", on=MUTED)


def toggle_mute():
    set_muted(not MUTED)


try:
    import keyboard
    keyboard.add_hotkey(MUTE_KEY, toggle_mute)
except Exception:
    print("[MUTE] For the mute key run:  pip install keyboard")

# Global flags
LISTENING_ACTIVE = True
mic = None
recognizer = None
_calibrated = 0

typed = queue.Queue()                # text typed to the robot; listen() returns it as if it was spoken
_finish = threading.Event()          # push-to-talk key released: that's the whole phrase


def should_stop(push_to_talk):
    """The robot replaces this: close the microphone now? (asleep, or the talk key was pressed)"""
    return False


class _Interrupted(Exception):
    pass


class _Stream:
    """The microphone's audio, which can be stopped at any moment and doesn't hear JARVIS's own voice"""

    def __init__(self, stream, forced):
        self.stream, self.forced = stream, forced

    def read(self, size):
        if not typed.empty() or not LISTENING_ACTIVE or (MUTED and not self.forced) or should_stop(self.forced):
            raise _Interrupted
        if _finish.is_set():
            return b""
        data = self.stream.read(size)
        if utils.SPEAKING:
            return bytes(len(data))
        if audioop:
            jarvis_events.emit("level", value=audioop.rms(data, 2))
        return data

    def close(self):
        self.stream.close()


def type_in(text):
    """Hand JARVIS a typed command or answer, even while the microphone is open"""
    typed.put(text)


def finish_phrase():
    """Push-to-talk released"""
    _finish.set()


def stop_listening():
    """Make listen() return immediately from now on"""
    global LISTENING_ACTIVE
    LISTENING_ACTIVE = False


def _typed_or_nothing():
    try:
        return typed.get_nowait()
    except queue.Empty:
        return ""


def listen(push_to_talk=False):
    """One spoken phrase as text ('' if nothing was said). push_to_talk works even while muted."""
    global LISTENING_ACTIVE, mic, recognizer
    
    # Don't listen if stopped
    if not LISTENING_ACTIVE:
        return ""
    if text := _typed_or_nothing():
        return text

    # Muted: don't open the microphone
    if MUTED and not push_to_talk:
        time.sleep(0.25)
        return ""
    
    # One recognizer is kept so its noise level carries over between commands
    global _calibrated
    if recognizer is None:
        recognizer = sr.Recognizer()
        recognizer.energy_threshold = 3000
        recognizer.pause_threshold = 0.7     # silence that ends a command (was 1.0)
        recognizer.non_speaking_duration = 0.4
        _calibrated = 0

    try:
        # Open microphone
        mic = sr.Microphone()
        
        with mic as source:
            source.stream = _Stream(source.stream, push_to_talk)
            jarvis_events.emit("mic", open=True)
            if time.time() - _calibrated > 60 and not push_to_talk:   # it also keeps adapting while it listens
                recognizer.adjust_for_ambient_noise(source, duration=0.3)
                _calibrated = time.time()
            recognizer.energy_threshold = max(recognizer.energy_threshold, 300)
            audio_data = recognizer.listen(source, timeout=5, phrase_time_limit=30 if push_to_talk else 12)
        jarvis_events.emit("mic", open=False)
        if not audio_data.frame_data:
            return ""

        # Process audio
        text = recognizer.recognize_google(audio_data).lower()
        if MUTED and not push_to_talk:  # muted while listening: ignore what it heard
            return ""
        print(f"[You said:] {text}")
        jarvis_events.emit("heard", text=text)
        return text

    except _Interrupted:
        return _typed_or_nothing()

    except sr.WaitTimeoutError:
        return ""

    except sr.UnknownValueError:
        if push_to_talk:
            jarvis_events.emit("unclear")
        return ""

    except sr.RequestError as e:
        print(f"[API ERROR] {str(e)[:40]}")
        return ""
    
    except KeyboardInterrupt:
        LISTENING_ACTIVE = False
        return ""

    except Exception as e:
        err_str = str(e)[:50]
        if "already" in err_str.lower() or "device" in err_str.lower():
            time.sleep(0.5)          # no microphone right now - retry, without spinning
        else:
            print(f"[ERROR] {err_str}")
        return ""
    
    finally:
        _finish.clear()
        jarvis_events.emit("mic", open=False)
