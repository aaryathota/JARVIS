"""
The natural voice: Kokoro, a small speech model that runs on this PC, without internet. It reads sentence by sentence, so the
first words come quickly, and can pause in the middle of a word. Without its two files in voices/, the Windows voice is used.
"""

import os
import queue
import re
import threading
from functools import lru_cache

import numpy as np

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices")
MODEL, STYLES = os.path.join(FOLDER, "kokoro-v1.0.onnx"), os.path.join(FOLDER, "voices-v1.0.bin")
VOICES = {"bm_george": "George, British", "bm_fable": "Fable, British", "am_michael": "Michael, American", "am_fenrir": "Fenrir, American",
          "bf_emma": "Emma, British", "af_heart": "Heart, American", "af_bella": "Bella, American"}
RATE, CHUNK = 24000, 480                            # 20 ms: how quickly he goes quiet
playing = threading.Lock()                          # held while his sound is open: nobody may restart the sound system then
_loading = threading.Lock()
_model = None


def voices():
    """For the settings page, his usual voice first"""
    return [{"id": "kokoro:" + name, "name": label + " (natural)"} for name, label in VOICES.items()] if os.path.exists(MODEL) and os.path.exists(STYLES) else []


def chosen(voice_id):
    """The Kokoro voice for this setting, or None for a Windows voice. Nothing chosen: the natural one, if it is there."""
    if voice_id and not voice_id.startswith("kokoro:") or not voices():
        return None
    name = voice_id[7:]
    return name if name in VOICES else next(iter(VOICES))


def load():
    """About 4 seconds the first time"""
    global _model
    with _loading:
        if _model is None:
            import onnxruntime
            from kokoro_onnx import Kokoro
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 6                                       # the fastest here, and the robot still draws at 60 fps
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            _model = Kokoro.from_session(onnxruntime.InferenceSession(MODEL, options, providers=["CPUExecutionProvider"]), STYLES)
        return _model


def warm_up(voice, rate):
    """At the start, so the first real answer doesn't wait"""
    try:
        for text in ("Okay.", "On it."):
            _sound(text, voice, _speed(rate))
    except Exception as e:
        print(f"[VOICE] {type(e).__name__}: {str(e)[:120]}")


def _speed(rate):
    """The Windows voice's words a minute, as Kokoro's factor"""
    return round(min(1.6, max(.7, rate / 190)), 2)


@lru_cache(64)
def _sound(text, voice, speed):
    """Kept for a while: "Okay." and "On it." come at once the next time"""
    samples, _ = load().create(text, voice=voice, speed=speed, lang="en-gb" if voice[0] == "b" else "en-us")
    return samples.astype(np.float32)


_BREATH = re.compile(r"(?<=,)\s|\s(?=(?:and|but|or|because|so|which|that|with|for|in|on|at|per|to|from|according|while|when|if)\s)", re.I)


def pieces(text):
    """Sentences; long ones are cut where a speaker could breathe, and the first piece is short: he starts sooner, and the next is ready in time"""
    found = []
    for part in re.split(r"(?<=[.!?;:])\s+|\n+", text):
        part = part.strip()
        if not re.search(r"\w", part):
            continue
        if len(found) > 1 and len(found[-1]) + len(part) < 60:
            found[-1] += " " + part
            continue
        while len(part) > (limit := (45, 75)[len(found)] if len(found) < 2 else 120):
            cuts = [m.start() for m in _BREATH.finditer(part) if 14 < m.start() < len(part) - 12]
            if not cuts:
                break
            commas = [c for c in cuts if part[c - 1] == "," and c <= limit]
            cut = commas[-1] if commas else max([c for c in cuts if c <= limit], default=cuts[0])
            found.append(part[:cut])
            part = part[cut:].strip()
        found.append(part)
    return found


def say(text, voice, rate, volume, stopped, hold, on_word):
    """Read it out. stopped(): be quiet for good; hold(): be quiet for now. False if no sound came out at all."""
    import sounddevice as sd
    speed = _speed(rate)
    ready, over = queue.Queue(2), threading.Event()

    def put(sound):
        while not over.is_set():                     # once he was stopped, nobody takes it
            try:
                return ready.put(sound, timeout=.1)
            except queue.Full:
                pass

    def make():
        try:
            for piece in pieces(text):
                if over.is_set():
                    return
                put(_sound(piece, voice, speed))
        except Exception as e:
            print(f"[VOICE] {type(e).__name__}: {str(e)[:120]}")
        put(None)

    threading.Thread(target=make, name="voice maker", daemon=True).start()
    started = False
    try:
        with playing:
            # this one always leads to the speakers or headset in use, also after you plug one in
            device = next(n for n, d in enumerate(sd.query_devices()) if d["max_output_channels"] and "Sound Mapper" in d["name"])
            with sd.OutputStream(RATE, device=device, channels=1, dtype="float32", blocksize=CHUNK, latency=.12) as out:
                silence = np.zeros((CHUNK, 1), np.float32)
                while True:
                    try:
                        sound = ready.get(timeout=.02)
                    except queue.Empty:
                        if stopped():
                            out.abort()
                            return True
                        continue
                    if sound is None:
                        return started                       # leaving the stream lets the last words play out
                    samples = sound
                    samples = np.append(samples * volume, np.zeros(-len(samples) % CHUNK, np.float32)).reshape(-1, CHUNK, 1)
                    loud = np.sqrt((samples ** 2).mean(axis=(1, 2)))
                    opens = loud >= loud.mean() * .9               # his mouth opens with the loud parts, not by the clock
                    for n, chunk in enumerate(samples):
                        while hold() and not stopped():
                            out.write(silence)
                        if stopped():
                            out.abort()
                            return True
                        if opens[n] and (n == 0 or not opens[n - 1] or n % 8 == 0):
                            on_word()
                        out.write(chunk)
                        started = True
    except Exception as e:
        print(f"[VOICE] {type(e).__name__}: {str(e)[:120]}")
        return started
    finally:
        over.set()
