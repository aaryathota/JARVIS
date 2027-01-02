"""
Two small models on this PC that listen to how a phrase sounds, not to its words: "was that Jarvis?" (openWakeWord, for when his name is
misheard as Travis) and "was that you?" (a voiceprint; only after you say "learn my voice"). The voiceprint is a list of numbers in
voices/who/me.npy; the sound itself is never kept. Without the files both simply don't know.
"""

import os
import threading

import numpy as np

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices")
ME = os.path.join(HERE, "who", "me.npy")
RATE = 16000
SURE, OTHER = .5, .25                                 # alike enough to be you; so different that it is somebody else
_lock, _models, _me = threading.Lock(), {}, []


def _get(name, make):
    with _lock:
        if name not in _models:
            try:
                _models[name] = make()
            except Exception as e:                    # not installed, or its file is missing
                print(f"[VOICE] No {name} model: {type(e).__name__}: {str(e)[:100]}")
                _models[name] = None
        return _models[name]


def _wake():
    import onnxruntime
    one = onnxruntime.SessionOptions()
    one.intra_op_num_threads = one.inter_op_num_threads = 1
    found = []
    for name in ("melspectrogram", "embedding_model", "hey_jarvis_v0.1"):           # sound -> spectrum -> 96 numbers every 80 ms -> how sure
        model = onnxruntime.InferenceSession(os.path.join(HERE, "wake", name + ".onnx"), one, providers=["CPUExecutionProvider"])
        found.append(lambda data, run=model.run, key=model.get_inputs()[0].name: run(None, {key: data.astype(np.float32)})[0])
    return found


def _print():
    import sherpa_onnx
    return sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=os.path.join(HERE, "who", "speaker.onnx"), num_threads=2))


def said_his_name(sound):
    """How much the phrase (16-bit sound) sounds like "hey Jarvis", 0 to 1"""
    model = _get("wake word", _wake)
    if not model or len(sound) < RATE // 2:
        return 0.0
    spectrum, numbers, sure = model
    samples = np.pad(np.frombuffer(sound, np.int16)[:RATE * 4], (RATE * 3 // 2, RATE // 2))       # it judges the last 1.9 s
    with _lock:
        frames = spectrum(samples[None])[0, 0] / 10 + 2
        rows = numbers(np.stack([frames[n:n + 76] for n in range(0, len(frames) - 75, 8)])[..., None])[:, 0, 0]
        return max(float(sure(rows[None, n:n + 16])[0, 0]) for n in range(len(rows) - 15))


def _voiceprint(sound):
    model = _get("voice", _print)
    if not model:
        return None
    samples = np.frombuffer(sound, np.int16).astype(np.float32) / 32768
    with _lock:
        stream = model.create_stream()
        stream.accept_waveform(RATE, samples)
        stream.input_finished()
        if not model.is_ready(stream):
            return None
        row = np.array(model.compute(stream), np.float32)
    return row / (np.linalg.norm(row) or 1)


def knows_you():
    if not _me and os.path.exists(ME):
        _me.append(np.load(ME))
    return bool(_me)


def learn(sounds):
    """Keep the voiceprint of these phrases. False if they don't sound like one person."""
    rows = [r for r in map(_voiceprint, sounds) if r is not None]
    if len(rows) < 3:
        return False
    middle = np.mean(rows, axis=0)
    middle /= np.linalg.norm(middle)
    if min(float(r @ middle) for r in rows) < SURE:
        return False
    np.save(ME, middle)
    _me[:] = [middle]
    return True


def forget():
    _me.clear()
    if os.path.exists(ME):
        os.remove(ME)


def is_you(sound):
    """True: it is you. False: clearly somebody else. None: can't tell (too short, noisy, or he doesn't know your voice)"""
    if len(sound) < RATE * 2 * 1.2 or not knows_you() or (row := _voiceprint(sound)) is None:
        return None
    alike = float(row @ _me[0])
    return True if alike >= SURE else False if alike < OTHER else None
