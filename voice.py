import speech_recognition as sr
import time

# ---- MUTE: press this key (any window) to stop / resume listening.  Needs: pip install keyboard
MUTE_KEY = "f8"
MUTED = False


def toggle_mute():
    global MUTED
    MUTED = not MUTED
    print(f"[MUTE] Muted - press {MUTE_KEY.upper()} to unmute" if MUTED else "[MUTE] Listening again")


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

def stop_listening():
    """Make listen() return immediately from now on"""
    global LISTENING_ACTIVE
    LISTENING_ACTIVE = False


def listen():
    global LISTENING_ACTIVE, mic, recognizer
    
    # Don't listen if stopped
    if not LISTENING_ACTIVE:
        return ""

    # Muted: don't open the microphone
    if MUTED:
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
        if not LISTENING_ACTIVE:
            return ""
            
        mic = sr.Microphone()
        
        with mic as source:
            if time.time() - _calibrated > 60:   # it also keeps adapting while it listens
                recognizer.adjust_for_ambient_noise(source, duration=0.3)
                _calibrated = time.time()
            recognizer.energy_threshold = max(recognizer.energy_threshold, 300)
            audio_data = recognizer.listen(source, timeout=5, phrase_time_limit=12)

        # Process audio
        text = recognizer.recognize_google(audio_data).lower()
        if MUTED:  # muted while listening: ignore what it heard
            return ""
        print(f"[You said:] {text}")
        return text

    except sr.WaitTimeoutError:
        return ""

    except sr.UnknownValueError:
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
            # Device error - will retry next iteration
            pass
        else:
            print(f"[ERROR] {err_str}")
        return ""
    
    finally:
        # Simple cleanup: Close microphone device gracefully
        try:
            if mic is not None:
                try:
                    mic.close()
                except:
                    pass
        except:
            pass