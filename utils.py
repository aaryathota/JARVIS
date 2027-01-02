import os
import re
import sys
import threading
import time

import pyttsx3

import jarvis_events
import natural_voice
import tasks

# Global engine lock - ensures only one speech at a time
engine_lock = threading.Lock()

SPEAKING = False                                   # True while sound is coming out
speaker = None                                     # the task that is talking, if a task is
VOICE = {"on": True, "id": "", "rate": 220, "volume": 1.0}     # the robot's settings change these
_hushed = 0                                        # counts the times you said stop
_now = _cut = None                                 # the sentence being said; the one that was cut off for something better
_chatting = False                                  # that sentence is only his own chatter
saying = ""                                        # what he is reading out, or read out last
ended = -99                                        # when he stopped talking


def may_speak():
    """The robot replaces this: no voice while he sleeps or in do-not-disturb"""
    return True


def before_speaking():
    """voice.py replaces this: let the user finish their sentence first"""


def hold():
    """voice.py replaces this: wait, somebody may be interrupting"""
    return False


def give_way():
    """You started talking about something: he leaves the rest unsaid, and the task that was talking goes on quietly"""
    if speaker:
        speaker.quiet = time.monotonic() + 1       # long enough for the rest of a list, not for its result
    cut()


def cut():
    """End this sentence only; what other tasks are waiting to say still comes"""
    global _cut
    _cut = _now


def stop_speaking():
    """Cut off the sentence being spoken, and the ones waiting behind it"""
    global _hushed
    _hushed += 1


def _for_the_ear(text):
    """Without the symbols a voice would read out: **bold**, # headings, `code`, emoji"""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)|\[\d+\]", lambda m: m[1] or "", text)      # [title](link), [2]
    text = re.sub(r"(?m)^\s*(?:[-•]|\d+[.)])\s+|^[\s|:-]+$", "", text)            # bullets, table lines
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"[*_`#|>]+", " ", text)
    return re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)


def speak(text, chatter=False):
    """SYNCHRONOUS speech output - waits for audio to complete"""
    if not text or text.strip() == "":
        return
    
    task = tasks.current()
    if task and task.cancel.is_set():
        return                                     # you stopped this one: no late answer
    mine = _hushed
    jarvis_events.emit("say", text=text)           # the robot shows all of it

    # Truncate very long responses
    if len(text) > 1000:
        text = text[:1000] + "..."
    
    print(f"\n[SPEAK OUT LOUD] {text[:100]}...")
    sys.stdout.flush()

    # Scheduled/daily runs set JARVIS_SILENT=1: log only, never talk out loud
    if os.getenv("JARVIS_SILENT", "").lower() in ("1", "true", "yes") or not VOICE["on"] or not may_speak():
        print("[VOICE] Shown, not said: he is asleep, in do not disturb, or his voice is off")
        return
    if task and time.monotonic() < task.quiet:
        print("[VOICE] Shown, not said: you talked over this")
        return
    asked = time.monotonic()
    if chatter and SPEAKING:
        return                                     # small talk never waits in line: by then it is stale
    if _chatting and not chatter:
        cut()                                      # and a real answer doesn't wait for it
    natural = natural_voice.chosen(VOICE["id"])
    
    def speak_sync():
        """Run speech synchronously in a worker thread"""
        global SPEAKING, speaker, saying, ended, _now, _chatting
        me = object()
        stopped = lambda: _hushed != mine or _cut is me
        sounding = []

        def sound_on():
            """The first sound is there: only now does his mouth move"""
            if not sounding:
                sounding.append(1)
                jarvis_events.emit("speaking", on=True)
                if time.monotonic() - asked > 2.5:
                    print(f"[VOICE] Late: {time.monotonic() - asked:.1f} s until the first word")
            jarvis_events.emit("word")
        try:
            with engine_lock:  # Ensure only one speech at a time
                before_speaking()
                if _hushed != mine or task and task.cancel.is_set():
                    return
                try:
                    SPEAKING, speaker, saying, _now, _chatting = True, task, text, me, chatter
                    if natural and natural_voice.say(_for_the_ear(text), natural, VOICE["rate"], VOICE["volume"], stopped,
                                                     lambda: hold(), sound_on):
                        return

                    # Create fresh engine for each speech (more reliable)
                    eng = pyttsx3.engine.Engine()      # not init(): that hands back the last sentence's finished engine, which stays silent
                    eng.setProperty('rate', VOICE["rate"])
                    eng.setProperty('volume', VOICE["volume"])
                    
                    # Set voice
                    try:
                        voices = eng.getProperty('voices')
                        if voices:
                            eng.setProperty('voice', voices[0].id if natural else VOICE["id"] or voices[0].id)
                    except Exception:
                        pass

                    def on_word(name=None, location=0, length=0):
                        if stopped():
                            eng.stop()
                        sound_on()
                    eng.connect('started-word', on_word)
                    
                    print("[SPEAK] Playing audio NOW...")
                    sys.stdout.flush()
                    
                    eng.say(_for_the_ear(text))
                    eng.runAndWait()  # BLOCKS until done
                    
                    print("[SPEAK] [DONE] Audio complete")
                    sys.stdout.flush()
                    
                except Exception as e:
                    print(f"[SPEAK ERROR] {type(e).__name__}: {e}")
                    sys.stdout.flush()
                finally:
                    SPEAKING, speaker, ended, _chatting = False, None, time.monotonic(), False
                    jarvis_events.emit("speaking", on=False)
        except Exception as e:
            print(f"[SPEAK LOCK ERROR] {e}")
            sys.stdout.flush()
    
    # Run in thread so it doesn't block main
    thread = threading.Thread(target=speak_sync, daemon=False)
    thread.start()
    thread.join(timeout=180 if natural else 15)      # the Windows voice sometimes never returns
