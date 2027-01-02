"""Compares texts by what they mean, not by their words (all-MiniLM-L6-v2 in voices/meaning, on this PC). Without its files everything that uses it goes by words."""

import os
import threading

import numpy as np

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voices", "meaning")
_lock, _loaded = threading.Lock(), []


def ready():
    return os.path.exists(os.path.join(FOLDER, "onnx", "model_quint8_avx2.onnx"))


def vectors(texts):
    """One row per text; the product of two rows is how alike they are (1 = the same)"""
    with _lock:
        if not _loaded:
            import onnxruntime
            from tokenizers import Tokenizer
            tokens = Tokenizer.from_file(os.path.join(FOLDER, "tokenizer.json"))
            tokens.enable_truncation(256)
            tokens.enable_padding()
            quiet = onnxruntime.SessionOptions()
            quiet.intra_op_num_threads = 4
            _loaded[:] = tokens, onnxruntime.InferenceSession(os.path.join(FOLDER, "onnx", "model_quint8_avx2.onnx"), quiet, providers=["CPUExecutionProvider"])
        tokens, model = _loaded
        rows = []
        for n in range(0, len(texts), 32):
            batch = tokens.encode_batch([t or " " for t in texts[n:n + 32]])
            ids, mask = (np.array([getattr(b, k) for b in batch], np.int64) for k in ("ids", "attention_mask"))
            out = model.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
            row = (out * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
            rows.append(row / np.linalg.norm(row, axis=1, keepdims=True))
    return np.concatenate(rows).astype(np.float32) if rows else np.zeros((0, 384), np.float32)
