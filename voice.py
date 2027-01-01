"""
JARVIS's ears. One thread keeps the microphone open between commands, so the first words are never lost, and cuts the
sound into phrases with a small speech detector (Silero, on this PC). Each phrase is turned into text by Groq Whisper;
Google is the spare. listen() hands out one phrase at a time.
"""

import io
import queue
import re
import threading
import time
import wave
from collections import deque

import numpy as np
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

LISTENING_ACTIVE = True
typed = queue.Queue()                # text typed to the robot; listen() returns it as if it was spoken

RATE, BLOCK = 16000, 512             # 32 ms of sound, the size the speech detector wants
BEFORE = 18                          # blocks kept from before the voice was noticed (0.6 s)
SILENCE, SHORT_SILENCE = 17, 26      # blocks of quiet that end a phrase; longer after one or two words ("Jarvis...")
LONGEST = {False: 15, True: 30}      # seconds, by push-to-talk


def should_stop(push_to_talk):
    """The robot replaces this: close the microphone now? (asleep, or the talk key was pressed)"""
    return False


def other_listener():
    """The robot replaces this: how a command running beside others gets its spoken answer, or None"""
    return None


# ------------------------------------------------------------------------------------------ is this a voice?
class _Detector:
    """Chance (0-1) that the newest block is speech"""

    def __init__(self):
        self.recent, self.noise, self.model = deque(maxlen=20), 120.0, None
        try:
            from faster_whisper.vad import get_vad_model
            self.model = get_vad_model()
        except Exception as e:
            print(f"[MIC] Speech detector not available ({type(e).__name__}), using loudness instead")

    def __call__(self, block, loudness):
        if self.model:
            self.recent.append(block.astype(np.float32) / 32768)
            return float(np.ravel(self.model(np.concatenate(self.recent)))[-1])
        self.noise = min(self.noise * 1.01 + .1, max(loudness, 20))
        return 1.0 if loudness > max(150, self.noise * 3) else 0.0

    def reset(self):
        self.recent.clear()


class _Ear:
    """Owns the microphone. Open only while somebody is waiting for a phrase, or was a moment ago."""

    def __init__(self):
        self.phrases = queue.Queue()
        self.forced = self.hearing = self.reading = False      # reading: turning the last phrase into text
        self.until = 0
        self.finish = threading.Event()               # push-to-talk key released: that's the whole phrase
        self.thread = None
        self.lock = threading.Lock()

    def want(self, seconds, forced=False):
        self.forced, self.until = forced, time.monotonic() + seconds
        with self.lock:
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._run, name="ear", daemon=True)
                self.thread.start()

    def wanted(self):
        return (LISTENING_ACTIVE and time.monotonic() < self.until and not (MUTED and not self.forced)
                and not should_stop(self.forced))

    def _run(self):
        detector = _Detector()
        while LISTENING_ACTIVE:
            if not self.wanted():
                time.sleep(.02)
                continue
            try:
                with sr.Microphone(sample_rate=RATE, chunk_size=BLOCK) as source:
                    jarvis_events.emit("mic", open=True)
                    self._hear(source.stream, detector)
            except Exception as e:
                print(f"[MIC] {type(e).__name__}: {str(e)[:80]}")       # unplugged or busy: try again, without spinning
                time.sleep(1)
            finally:
                self.hearing = False
                jarvis_events.emit("mic", open=False)

    def _put(self, sound):
        self.phrases.put((time.monotonic(), sound))

    def _hear(self, stream, detector):
        detector.reset()
        before, phrase, chances = deque(maxlen=BEFORE), [], deque(maxlen=4)
        quiet = spoken = count = 0
        while self.wanted():
            data = stream.read(BLOCK)
            block = np.frombuffer(data, np.int16)
            count += 1
            if utils.SPEAKING:                        # his own voice from the speakers
                before.clear(), chances.clear(), detector.reset()
                phrase, quiet, spoken, self.hearing = [], 0, 0, False
                continue
            loudness = float(np.sqrt(np.mean(block.astype(np.float32) ** 2))) if len(block) else 0.0
            chance = detector(block, loudness)
            chances.append(chance)
            if count % 2 == 0:
                jarvis_events.emit("level", value=loudness, speech=self.hearing)
            if not phrase:
                before.append(data)
                if sum(c > .5 for c in chances) >= 3:
                    phrase, quiet, spoken, self.hearing = list(before), 0, 3, True
                elif self.finish.is_set():            # key released and nothing was said
                    self.finish.clear()
                    self._put(b"".join(before) if self.forced and max(chances) > .3 else b"")
                continue
            phrase.append(data)
            spoken += chance > .5
            quiet = 0 if chance > .35 else quiet + 1
            full = len(phrase) * BLOCK / RATE > LONGEST[self.forced]
            if quiet >= (SILENCE if spoken > 20 else SHORT_SILENCE) or full or self.finish.is_set():
                self.finish.clear()
                self._put(b"".join(phrase[:len(phrase) - max(0, quiet - 9)]))
                before.clear(), chances.clear()
                phrase, self.hearing = [], False


_ear = _Ear()


def hearing():
    """Is somebody in the middle of a sentence, or is one being understood?"""
    return _ear.hearing or _ear.reading


def _let_them_finish():
    """Two tasks at once: an answer must not talk over the next command"""
    limit = time.monotonic() + 8
    while _ear.hearing and time.monotonic() < limit:
        time.sleep(.03)


utils.before_speaking = _let_them_finish


# ------------------------------------------------------------------------------------------ sound to text
_HINT = "Jarvis, Sage, Scout, Clipper, Penny, Dash, Vera, Claude, Groq, Spotify, lofi, YouTube, Shorts, Instagram, JasonTheWeen, Gmail, Chrome, VS Code, agents, Mumbai."     # spellings
_IMAGINED = re.compile(r"(?:thanks|thank you) for watching.*|(?:please )?(?:like and )?subscribe.*|s+h+\W*|you\W*|\W*", re.I | re.S)


def _tidy(text):
    """Whisper writes sentences; commands are matched without punctuation ('at 6.30.' -> 'at 6:30')"""
    text = re.sub(r"\b(at|by|to|till|until|from|for|around|before|after) (1?\d|2[0-3])\.([0-5]\d)\b", r"\1 \2:\3", text.strip(), flags=re.I)
    text = re.sub(r"\b(?:javis|jarvish|jervis|jarves|jarvi|jarviz)\b", "Jarvis", text, flags=re.I)
    text = re.sub(r"[,!?;…\"]+|\.(?=\s|$)", " ", text.replace("’", "'"))
    return " ".join(text.split())


def transcribe(sound):
    """The words in 16 kHz mono sound, or '' if there are none"""
    samples = np.frombuffer(sound, np.int16).astype(np.float32)
    if len(samples) < RATE * .2:
        return ""
    samples *= min(12, 22000 / max(1.0, float(np.abs(samples).max())))      # a quiet microphone, made louder
    sound = samples.astype(np.int16).tobytes()
    try:
        from ai import _get_client
        client = _get_client()
        if client:
            file = io.BytesIO()
            with wave.open(file, "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
                w.writeframes(sound)
            answer = client.with_options(timeout=7, max_retries=0).audio.transcriptions.create(
                file=("speech.wav", file.getvalue()), model="whisper-large-v3-turbo", language="en", prompt=_HINT,
                temperature=0, response_format="verbose_json")
            parts = [s if isinstance(s, dict) else vars(s) for s in (getattr(answer, "segments", None) or [])]
            if parts and all(p.get("no_speech_prob", 0) > .6 or p.get("avg_logprob", 0) < -1.1 for p in parts):
                return ""
            text = answer.text.strip()
            return "" if _IMAGINED.fullmatch(text) or text == _HINT else _tidy(text)
    except Exception as e:
        print(f"[MIC] Whisper not available ({type(e).__name__}), using Google")
    try:
        return _tidy(sr.Recognizer().recognize_google(sr.AudioData(sound, RATE, 2), language="en-IN"))
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"[API ERROR] {str(e)[:60]}")
        return ""


# ------------------------------------------------------------------------------------------ for the rest of JARVIS
def type_in(text):
    """Hand JARVIS a typed command or answer, even while the microphone is open"""
    typed.put(text)


def finish_phrase():
    """Push-to-talk released"""
    if _ear.forced:
        _ear.finish.set()


def stop_listening():
    """Make listen() return immediately from now on"""
    global LISTENING_ACTIVE
    LISTENING_ACTIVE = False


def listen(push_to_talk=False):
    """One spoken phrase as text ('' if nothing was said). push_to_talk works even while muted."""
    if ask := other_listener():
        return ask()
    began, patience = time.monotonic(), 10 if push_to_talk else 5
    if push_to_talk:
        _ear.finish.clear()
        while not _ear.phrases.empty():              # something overheard before the key was pressed
            _ear.phrases.get_nowait()
    try:
        while LISTENING_ACTIVE:
            if not typed.empty():
                return typed.get_nowait()
            if MUTED and not push_to_talk:
                time.sleep(.25)
                return ""
            if should_stop(push_to_talk):
                return ""
            _ear.want(3, push_to_talk)
            try:
                said_at, sound = _ear.phrases.get(timeout=.03)
                if time.monotonic() - said_at > 12:          # left over from before he slept
                    continue
            except queue.Empty:
                if not _ear.hearing and time.monotonic() - began > patience:
                    return ""
                continue
            _ear.until = 0 if push_to_talk else time.monotonic() + 10      # keep hearing while this is understood
            _ear.reading = True
            try:
                text = transcribe(sound) if sound else ""
            finally:
                _ear.reading = False
            if MUTED and not push_to_talk:           # muted while listening: ignore what it heard
                return ""
            if text:
                print(f"[You said:] {text}")
                jarvis_events.emit("heard", text=text)
            elif push_to_talk:
                jarvis_events.emit("unclear")
            return text
        return ""
    except KeyboardInterrupt:
        stop_listening()
        return ""
    finally:
        if push_to_talk:
            _ear.forced, _ear.until = False, 0
