"""
JARVIS's ears. One thread keeps the microphone open between commands, so the first words are never lost, and cuts the
sound into phrases with a small speech detector (Silero, on this PC). Each phrase is turned into text by Whisper on this PC;
without its files in voices/ by Groq, and Google is the spare. listen() hands out one phrase at a time.
"""

import io
import os
import queue
import re
import threading
import time
import traceback
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

import numpy as np
import speech_recognition as sr

import jarvis_events
import natural_voice
import stop_word
import tasks
import utils
import who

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

_importing = threading.Lock()           # two threads importing faster_whisper at once lock each other out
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
            with _importing:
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


class _ClearMicrophone:
    """The microphone with Windows' own echo cancellation, as in calls: he can hear you while his voice comes out of the speakers"""

    def __enter__(self):
        import sounddevice as sd
        if natural_voice.playing.acquire(blocking=False):      # not while he talks through it
            try:
                sd._terminate(), sd._initialize()     # notice a headset that was plugged in
            finally:
                natural_voice.playing.release()
        device = next(api["default_input_device"] for api in sd.query_hostapis() if "WASAPI" in api["name"])
        options = sd.WasapiSettings(auto_convert=True)
        options._streaminfo.streamCategory = 9        # "speech": echo cancellation on, and your music isn't turned down as in a call
        self.sound = sd.RawInputStream(RATE, device=device, channels=1, dtype="int16", extra_settings=options)
        self.sound.start()
        self.stream = self
        return self

    def __exit__(self, *_):
        self.sound.close()

    def read(self, size):
        return bytes(self.sound.read(size)[0])


class _Ear:
    """Owns the microphone. Open only while somebody is waiting for a phrase, or was a moment ago."""

    def __init__(self):
        self.phrases = queue.Queue()
        self.forced = self.hearing = self.reading = False      # reading: turning the last phrase into text
        self.until = 0
        self.finish = threading.Event()               # push-to-talk key released: that's the whole phrase
        self.thread = None
        self.lock = threading.Lock()
        self.clear = True                             # echo cancellation works: keep listening while he talks
        self.spotter = None
        self.held = False                             # he paused, because you may be interrupting him
        self.held_at = 0
        self.false_alarms = 0                         # pauses in a row for nothing, such as his own echo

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
                with _ClearMicrophone() if self.clear else sr.Microphone(sample_rate=RATE, chunk_size=BLOCK) as source:
                    jarvis_events.emit("mic", open=True)
                    self._hear(source.stream, detector)
            except Exception as e:
                where = traceback.extract_tb(e.__traceback__)[-1]
                print(f"[MIC] {type(e).__name__}: {str(e)[:80]} ({os.path.basename(where.filename)}:{where.lineno})")       # unplugged or busy: try again, without spinning
                self.clear = not self.clear           # the other way to open it
                time.sleep(1)
            finally:
                self.hearing = False
                jarvis_events.emit("mic", open=False)

    def _put(self, sound, over=False):
        self.phrases.put((time.monotonic(), sound, over))

    def _hear(self, stream, detector):
        detector.reset()
        before, phrase, chances = deque(maxlen=BEFORE), [], deque(maxlen=4)
        quiet = spoken = count = 0
        over = False                                  # what he was saying while you said this, if he was talking
        while self.wanted():
            data = stream.read(BLOCK)
            block = np.frombuffer(data, np.int16)
            count += 1
            if utils.SPEAKING and not self.clear:     # his own voice from the speakers
                before.clear(), chances.clear(), detector.reset()
                phrase, quiet, spoken, self.hearing = [], 0, 0, False
                continue
            loudness = float(np.sqrt(np.mean(block.astype(np.float32) ** 2))) if len(block) else 0.0
            chance = detector(block, loudness)
            chances.append(chance)
            if count % 2 == 0 and not utils.SPEAKING:
                jarvis_events.emit("level", value=loudness, speech=self.hearing)
            if not phrase:
                before.append(data)
                if sum(c > .5 for c in chances) >= 3:
                    phrase, quiet, spoken, self.hearing, self.held = list(before), 0, 3, True, False
                    over = utils.SPEAKING and utils.saying
                elif self.finish.is_set():            # key released and nothing was said
                    self.finish.clear()
                    self._put(b"".join(before) if self.forced and max(chances) > .3 else b"")
                continue
            phrase.append(data)
            over = over or utils.SPEAKING and utils.saying
            if not self.held and over and spoken >= 20 and self.false_alarms < 3:      # his echo gets through for up to .6 s (measured)
                self.held, self.held_at = True, time.monotonic()
            if utils.SPEAKING and count % 6 == 0 and not re.search(r"\b(?:stop|shut|quiet)\b", utils.saying, re.I):     # his own words: let Whisper decide
                self.spotter = self.spotter or stop_word.Spotter(hush)
                self.spotter.check(b"".join(phrase[-70:]))
            spoken += chance > .5
            quiet = 0 if chance > .35 else quiet + 1
            full = len(phrase) * BLOCK / RATE > LONGEST[self.forced]
            if quiet == 9:                            # a pause: start understanding now, so the words are there when it turns out to be the end
                _understand_early(b"".join(phrase))
            if quiet >= (SILENCE if spoken > 20 else SHORT_SILENCE) or full or self.finish.is_set():
                self.finish.clear()
                self._put(b"".join(phrase[:len(phrase) - max(0, quiet - 9)]), over)
                before.clear(), chances.clear()
                phrase, self.hearing = [], False


def hush():
    """You said stop while he was talking"""
    if utils.SPEAKING:
        print("[MIC] Stop")
        jarvis_events.emit("hush")                    # the robot also ends the task that was talking
        utils.stop_speaking()


_STOP = re.compile(r"(?:(?:hey|ok|okay|no|please|just|jarvis|can you) )*(?:stop|be quiet|quiet|shut up|enough|that's enough)(?: (?:stop|it|talking|now|please|jarvis|speaking|reading|there))*", re.I)
_NODDING = re.compile(r"(?:(?:yeah|yes|yep|yup|ya|ok|okay|right|sure|nice|cool|great|good|wow|oh|ah|uh|um|hm+|mm+|huh|haha|i see|got it|alright|really|true|no way|achha|haan) ?)+", re.I)
_ORDER = re.compile(r"(?:(?:hey|ok|okay|no|please) )*(?:jarvis|stop|cancel|shut ?down|quit|exit)\b", re.I)


NAME = re.compile(r"\bjarvis\b", re.I)
FOLLOW_UP = 8                                         # seconds after his answer in which you needn't say his name
_MANNERS = re.compile(r"(?:(?:ok|okay|thank you|thanks|bye|goodbye|good night|so much|very much|a lot|yeah|oh|um|hm+) ?)+", re.I)
attended = called = -99                               # when he last finished something you asked; when you said just his name
began = 0                                             # when the newest phrase started
pressed = False                                       # it was said with the talk key down
by_you = None                                         # the newest phrase was you (True), somebody else (False), or he can't tell
last_sound = b""


def named(text):
    """Is this for him or for one of his agents ("Sage, research cars")?"""
    return bool(NAME.search(text) or tasks.about_agents(re.sub(r"[^\w\s]", "", text.lower()).strip())) or tasks.for_agent(text) != text


def attend():
    """You are talking with each other: a follow-up doesn't need his name"""
    global attended
    attended = time.monotonic()


def _echo(words, his):
    """How many of these words are a run of his own? Single ones match by chance."""
    return sum(m.size for m in SequenceMatcher(None, words, his, False).get_matching_blocks() if m.size >= min(3, len(words)))


def _words(text):
    return re.findall(r"[\w']+", text.lower().replace("’", "'"))


def _about_what_is_open(words):
    import hands                                      # here: it is only needed while you work on something together
    return hands.editing(words)


def clear_order(text):
    """It can hardly be anything but an order for a computer, so for a while after the last one it needs no name"""
    return bool(re.match(r"(?:(?:please|now|and|then|ok|okay|no|can you|could you) )*(?:(?:undo|maximi[sz]e|minimi[sz]e)$|(?:open|close|maximi[sz]e|minimi[sz]e|draw|undo|save|search|play|click) \w+|(?:make|write|add|put|type|insert)\b.* (?:in|on) (?:excel|word|power ?point|figma|paint|notepad)\b)", _tidy(text), re.I))


def for_him(text):
    """Does he act on this phrase? It has his name in it, or follows his answer within seconds"""
    global called
    words = _words(text)
    if words and began - utils.ended < 1.5 and _echo(words, _words(utils.saying)) >= .6 * len(words) and len(words) > 2:      # the end of his own sentence, from the speakers
        return False
    if pressed or named(text):
        if len(words) < 3:
            called = time.monotonic()
        return True
    if by_you is False:                               # somebody else, a video or the TV
        return False
    if len(words) > 1 and began - utils.ended < 45 and f" say {' '.join(words)} " in f" {' '.join(_words(utils.saying))} ":
        return True                                   # the very words he just offered: "Say play the first one to watch it"
    if len(words) < 30 and began - jarvis_events.editing < 90 and _about_what_is_open(re.sub(r"^(?:(?:now|and|then|ok|okay|also|please|no) )+", "", " ".join(words))):
        return True                                   # the next change to what you're working on together
    if len(words) > 1:
        import learned
        if learned.find(text):                        # a phrase you taught him: "I wanna chill"
            return True
    if len(words) < 13 and clear_order(text) and began - max(attended, called, jarvis_events.editing + 45) < 45:
        return True
    return began - max(attended, called) < (FOLLOW_UP * 2 if by_you else FOLLOW_UP) and not _MANNERS.fullmatch(" ".join(words))


def over_him(text, saying=None):
    """What to do with words heard while he was talking: "stop" quiets him; a sentence with his name in it, or the answer to what he
    is asking, is you interrupting: he gives way and listens to that. Anything else is his echo or somebody else."""
    global answering
    saying = (saying or utils.saying).replace("’", "'")
    if _STOP.fullmatch(text):
        hush()
        return ""
    words = _words(text)
    same = _echo(words, _words(saying))               # a short one must match fully: "play some music for me" may answer his offer
    asked = saying.rstrip().endswith("?")
    if words and not asked and _NODDING.fullmatch(" ".join(words)):
        return ""
    named = NAME.search(text) and not NAME.search(saying)
    echo = same >= (.6 if len(words) > 5 else 1) * len(words) and (len(words) > 2 or not asked and not _ORDER.match(text))
    if not words or not named and (echo or not (asked or NAME.search(text) or _ORDER.match(text) or time.monotonic() - called < 4)):
        if text:
            print(f"[MIC] Not meant for him: {text}")
        _ear.false_alarms += 1
        return ""
    _ear.false_alarms = 0
    if utils.SPEAKING:
        print("[MIC] You interrupted him")
        if asked:                                     # an early answer to his question: the task needs it, and its next words
            answering = time.monotonic()
            utils.cut()
        else:
            utils.give_way()
    return text


answering = -9                                        # when you last answered a question before he had finished asking


_YOURS = re.compile(r"\b(?:e-?mails?|mails?|inbox|gmail|memor(?:y|ies)|remember|forget|files?|documents?|notes?|calendar|expenses?|delete|remove|send|shut ?down|agent mode|download|upload|passwords?|about me|my (?:day|screen|tasks?|list))\b", re.I)


def not_for_others(text):
    """Somebody else's voice asks for something private or that can't be undone"""
    return by_you is False and not pressed and bool(_YOURS.search(text))


_SAMPLES = ("Jarvis, what's the weather like today?", "Open YouTube and play some calm music for me.", "Draw a house with a red roof and a big tree.", "Remind me to call my friend tomorrow evening.")


def learn_you(say):
    """Hear you say four sentences, and keep what makes your voice yours"""
    sounds = []
    say("I'll say a sentence, and you repeat it. Be alone in the room if you can.")
    for sentence in _SAMPLES:
        for _ in range(2):
            say(sentence)
            if listen() and len(last_sound) > RATE * 2 * 1.2:
                sounds.append(last_sound)
                break
    if who.learn(sounds):
        say("Thanks, I know your voice now. Other people can still ask me everyday things, but not about your mail, files or memories.")
    else:
        say("I couldn't get a clear picture of your voice. Try again somewhere quieter: say learn my voice.")


_ear = _Ear()


def hearing():
    """Is somebody in the middle of a sentence, or is one being understood?"""
    return _ear.hearing or _ear.reading


PATIENCE = 2.5                                        # a command is said by then; a video or a chat in the room goes on for minutes


def _let_them_finish():
    """Two tasks at once: an answer must not talk over the next command"""
    limit = time.monotonic() + PATIENCE
    while _ear.hearing and time.monotonic() < limit:
        time.sleep(.03)


utils.before_speaking = _let_them_finish
utils.hold = lambda: _ear.held and time.monotonic() - _ear.held_at < PATIENCE and _ear.wanted() and (hearing() or not _ear.phrases.empty())


# ------------------------------------------------------------------------------------------ sound to text
_HINT = "Jarvis, Sage, Scout, Clipper, Penny, Dash, Vera, Claude, Groq, Spotify, lofi, YouTube, Shorts, Instagram, JasonTheWeen, Gmail, Chrome, VS Code, agents, Mumbai, emails, inbox, stop, shut down."     # spellings
_IMAGINED = re.compile(r"(?:thanks|thank you) for watching.*|(?:please )?(?:like and )?subscribe.*|s+h+\W*|you\W*|\W*", re.I | re.S)


def _claude(text):
    """ "OpenClawed", "MyClaud", "clod" """
    return re.sub(r"\b(open|close|my|the)? ?(?:clod|claud|clawed)\b", lambda m: f"{m[1]} Claude" if m[1] else m[0].replace(m[0].strip(), "Claude"), text, flags=re.I)


def _tidy(text):
    """Whisper writes sentences; commands are matched without punctuation ('at 6.30.' -> 'at 6:30')"""
    text = re.sub(r"\b(at|by|to|till|until|from|for|around|before|after) (1?\d|2[0-3])\.([0-5]\d)\b", r"\1 \2:\3", text.strip(), flags=re.I)
    text = re.sub(r"\b(?:j[aeo]+r?v[iaeo]+[sz]h?|jarvi)\b", "Jarvis", text, flags=re.I)
    text = re.sub(r"^(?:here'?s|here is|he'?s|hay|a)[, ]+(?=Jarvis\b)", "Hey ", text, flags=re.I)
    text = re.sub(r"\b((?:draw|sketch)\b.* (?:on|in|with)(?: ms| microsoft)?) (?:pint|paints|pain|point)\b", r"\1 Paint", text, flags=re.I)
    text = re.sub(r"\b(?:onwards?|on ward|on world)[.?!]*$", "on Word", text, flags=re.I)
    text = re.sub(r"^(?:v[ai]v[iu]+s|varvis|garvis|charvis|harvis|jarvius)\b", "Jarvis", text, flags=re.I)
    text = re.sub(r"^(?:Travis|Davis)(?=,? (?:can|could|open|close|click|draw|make|play|what|search|write|add|minimi[sz]e|maximi[sz]e)\b)", "Jarvis", text, flags=re.I)
    text = re.sub(r"^((?:hey )?Jarvis,? )(open|clos|maximi[sz]|minimi[sz])ed\b", lambda m: m[1] + m[2] + ("" if m[2].lower() == "open" else "e"), text, flags=re.I)      # "Jarvis, open the"
    text = re.sub(r"^(Jarvis,? )mix (?=(?:scout|dj|tube|sage|clipper|penny|dash|vera)\b)", r"\1make ", text, flags=re.I)
    text = re.sub(r"^(Jarvis,? )(?:reese|rees|raise|reece)[.!]?$", r"\1race", text, flags=re.I)
    text = re.sub(r"^(Jarvis,? )(?:plea|please|played|spree) (?=tag\b|hide\b)", r"\1play ", text, flags=re.I)
    text = re.sub(r"^(Jarvis,? make) up (?=(?:a )?pyramid)", r"\1 ", text, flags=re.I)
    text = _claude(text)
    text = re.sub(r"\bcloud(?= (?:app|code|desktop)\b)", "Claude", text, flags=re.I)
    text = re.sub(r"\bClaude (?:gore|core|cold|kode|coat)\b", "Claude Code", text, flags=re.I)
    text = re.sub(r"\bClaude (?:dex\w*|desk ?\w*)\b", "Claude desktop", text, flags=re.I)
    text = re.sub(r"\b((?:open|close|maximi[sz]e|minimi[sz]e)(?: up)?(?: the| my)?) (?:clor|claw|clo|clode|clord|clore|cloud)\b-?", r"\1 Claude", text, flags=re.I)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)                         # 9,000
    text = re.sub(r"^(add|open|close|make|draw)(?=[A-Z])", r"\1 ", re.sub(r"(?<=[a-z]{2})(?=\d{2,}$)", " ", text))          # "addGym1200"
    text = re.sub(r"[,!?;…\"]+|\.+(?=\s|$)", " ", text.replace("’", "'"))
    return " ".join(text.split())


_FILES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices", "whisper-small.en")
_NAMES = "Jarvis Sage Scout Clipper Penny Dash Vera Tube Claude Code maximize minimize"
_whisper, _worker, _early = None, ThreadPoolExecutor(1, "hearing"), {}


def load():
    """Get his ears ready: Whisper on this PC has no daily limit, and your voice stays here"""
    global _whisper
    if _whisper is None and os.path.exists(os.path.join(_FILES, "model.bin")):
        try:
            with _importing:
                from faster_whisper import WhisperModel
            model = WhisperModel(_FILES, device="cpu", compute_type="int8", cpu_threads=6)
            whole, model.seconds = model.encode, 30
            # it is made for 30 s of sound, mostly silence here: leaving that out makes it about five times quicker
            model.encode = lambda sound: whole(sound[..., :int(min(30, model.seconds + 2.5) * 100) // 2 * 2])
            _whisper = model
            _worker.submit(_read, np.zeros(RATE, np.float32)).result()
        except Exception as e:
            print(f"[MIC] Hearing on this PC isn't available ({type(e).__name__}: {str(e)[:80]})")
    return _whisper is not None


def _once(text):
    """Whisper often writes a short order many times over ("Undo that Undo that..."): that is the order, once. Noise repeats only in a part of it."""
    words = [re.sub(r"[^\w']", "", w) for w in text.lower().split()]
    for n in range(1, len(words) * 2 // 3 + 1):
        if all(word == words[i % n] or i == len(words) - 1 > n and words[i % n].startswith(word) for i, word in enumerate(words)):
            return " ".join(text.split()[:n])
    if re.search(r"(\b\w{1,12}\W+)\1{4}", text + " ") or re.search(r"(\b(?:[\w']+\W+){2,5})\1{2}", text + " ", re.I):
        return ""
    return text


def _read(samples):
    """(text, how sure it is: 0 = completely, -1 = guessing)"""
    samples = np.pad(samples, (int(.3 * RATE), int(.4 * RATE)))          # without some silence around it the last word gets lost: "Add books 700"
    _whisper.seconds = len(samples) / RATE
    found, _ = _whisper.transcribe(samples, language="en", beam_size=1, temperature=0, condition_on_previous_text=False, without_timestamps=True,
                                   hotwords=_NAMES, max_new_tokens=int(_whisper.seconds * 6) + 12)
    found = [s for s in found if s.no_speech_prob < .6 and s.avg_logprob > -1.1]
    return (_once(_claude(" ".join(s.text.strip() for s in found))), min(s.avg_logprob for s in found)) if found else ("", 0)


def _louder(sound):
    samples = np.frombuffer(sound, np.int16).astype(np.float32)
    return samples * min(12, 22000 / max(1.0, float(np.abs(samples).max()) if len(samples) else 1))      # a quiet microphone


def _understand_early(sound):
    if _whisper:
        _early.clear()
        _early[sound] = _worker.submit(_read, _louder(sound) / 32768)


def transcribe(sound):
    """The words in 16 kHz mono sound, or '' if there are none"""
    samples, here = _louder(sound), ""
    if len(samples) < RATE * .2:
        return ""
    if _whisper:
        try:
            here, sure = (_early.pop(sound, None) or _worker.submit(_read, samples / 32768)).result(20)
            here = "" if _IMAGINED.fullmatch(here) else _tidy(here)
            if not here or sure > -.5 or not (pressed or NAME.search(here)):       # Groq hears better, but only 100 times a day
                return here
        except Exception as e:
            print(f"[MIC] Hearing on this PC failed ({type(e).__name__})")
    sound = samples.astype(np.int16).tobytes()
    try:
        import ai
        model = next(iter(ai.rested(("whisper-large-v3-turbo", "whisper-large-v3"))), None)          # each has its own limit
        client = model and ai._get_client()
        if client:
            file = io.BytesIO()
            with wave.open(file, "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
                w.writeframes(sound)
            answer = client.with_options(timeout=3 if here else 7, max_retries=0).audio.transcriptions.create(
                file=("speech.wav", file.getvalue()), model=model, language="en", prompt=_HINT,
                temperature=0, response_format="verbose_json")
            parts = [s if isinstance(s, dict) else vars(s) for s in (getattr(answer, "segments", None) or [])]
            if parts and all(p.get("no_speech_prob", 0) > .6 or p.get("avg_logprob", 0) < -1.1 for p in parts):
                return ""
            text = answer.text.strip()
            return "" if _IMAGINED.fullmatch(text) or text == _HINT else _tidy(text)
    except Exception as e:
        ai.rest(model, e)
        print(f"[MIC] Groq can't listen now ({type(e).__name__})")
    if here:
        return here
    try:
        return _tidy(sr.Recognizer().recognize_google(sr.AudioData(sound, RATE, 2), language="en-IN"))
    except sr.UnknownValueError:
        return ""
    except sr.RequestError as e:
        print(f"[API ERROR] {str(e)[:60]}")
        return ""


# ------------------------------------------------------------------------------------------ for the rest of JARVIS
_UNFINISHED = re.compile(r"\b(?:my|your|our|the|an?|to|of|and|or|but|because|if|for|in|on|with|from|about|into|at|by|search|called|named)$", re.I)


def _the_rest():
    """You stopped in the middle of a sentence ("open it in my..."): what you say next belongs to it"""
    began = time.monotonic()
    while LISTENING_ACTIVE and not MUTED and time.monotonic() - began < (LONGEST[False] if _ear.hearing else 1.5):
        try:
            _, sound, over = _ear.phrases.get(timeout=.03)
        except queue.Empty:
            continue
        text = transcribe(sound) if sound else ""
        return over_him(text, over) if over else text
    return ""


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
    global began, pressed, by_you, last_sound
    waiting, patience = time.monotonic(), 10 if push_to_talk else 5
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
                said_at, sound, over = _ear.phrases.get(timeout=.03)
                if time.monotonic() - said_at > 12:          # left over from before he slept
                    continue
            except queue.Empty:
                if not _ear.hearing and time.monotonic() - waiting > patience:
                    return ""
                continue
            began, pressed = said_at - len(sound) / 2 / RATE, push_to_talk
            _ear.until = 0 if push_to_talk else time.monotonic() + 10      # keep hearing while this is understood
            _ear.reading = True
            try:
                text = transcribe(sound) if sound else ""
                if text:
                    last_sound, by_you = sound, who.is_you(sound)
                    if not (push_to_talk or named(text)) and who.said_his_name(sound) > .3:       # he was called, but it was written as "Travis"
                        text = f"Jarvis, {text}"
                if over and not push_to_talk:
                    text = over_him(text, over)
                if _UNFINISHED.search(text) and not push_to_talk:
                    text = f"{text} {_the_rest()}".strip()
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
