"""
Teach a small model to route JARVIS commands, then score it on both test files. Made for Colab's T4 GPU:

    !git clone -q https://github.com/aaryathota/JARVIS
    !pip -q install trl peft
    !python JARVIS/training/train_router.py
"""

import json
import os
import time

import torch
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoTokenizer
from trl import SFTConfig, SFTTrainer

from scoring import HERE, ir, load, report

BASE = "Qwen/Qwen2.5-1.5B-Instruct"
OUT = os.environ.get("ROUTER_OUT", "jarvis-router")
SYSTEM = ("You route commands for JARVIS, a voice assistant that hears English and Hindi. Reply with one JSON "
          "object: intent, target, open_browser, video_format. Intents: " + ", ".join(ir.INTENTS))


def messages(row):
    recent = f"Recent conversation:\n{row['context']}\n\n" if row["context"] else ""
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"{recent}Command: {row['command']}"}]


def answer(row):
    return json.dumps({"intent": row["intent"], "target": row["target"],
                       "open_browser": row["open_browser"] == "true", "video_format": row["video_format"]},
                      ensure_ascii=False)


@torch.no_grad()
def ask(model, tok, row):
    """The model's answer, passed through the same safety rules JARVIS uses in route()."""
    text = tok.apply_chat_template(messages(row), tokenize=False, add_generation_prompt=True)
    ids = tok(text, return_tensors="pt", add_special_tokens=False).to(model.device)
    out = model.generate(**ids, max_new_tokens=80, do_sample=False, output_scores=True,
                         return_dict_in_generate=True, pad_token_id=tok.pad_token_id)
    new = out.sequences[0, ids["input_ids"].shape[1]:]
    data = ir._parse(tok.decode(new, skip_special_tokens=True))
    if not data:
        data = {"intent": "chat"}
    # Confidence = how sure the model was of its least certain word
    data["confidence"] = min(s[0].float().softmax(-1)[t].item() for s, t in zip(out.scores, new))
    ir._cache.clear()
    ir._recent_context = lambda: row["context"]
    ir._call_groq = lambda prompt: data        # route() applies the rules; Groq is never contacted
    return ir.route(row["command"])


def main():
    if not torch.cuda.is_available():
        raise SystemExit("No GPU here. In Colab choose Runtime > Change runtime type > T4 GPU.")
    print("GPU:", torch.cuda.get_device_name(0))
    tok = AutoTokenizer.from_pretrained(BASE)
    train = Dataset.from_list([{"prompt": messages(r), "completion": [{"role": "assistant", "content": answer(r)}]}
                               for r in load("router_examples.csv")])
    bf16 = torch.cuda.is_bf16_supported(including_emulation=False)
    trainer = SFTTrainer(
        model=BASE,
        processing_class=tok,
        train_dataset=train,
        peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules="all-linear",
                               task_type="CAUSAL_LM"),
        args=SFTConfig(output_dir=OUT + "-checkpoints", num_train_epochs=5, per_device_train_batch_size=8,
                       learning_rate=2e-4, warmup_steps=20, max_length=1024, bf16=bf16, fp16=not bf16,
                       model_init_kwargs={"dtype": "float32"}, logging_steps=20, save_strategy="no",
                       report_to="none", seed=7),
    )
    start = time.time()
    trainer.train()
    print(f"Training took {(time.time() - start) / 60:.1f} minutes")

    model = trainer.model.merge_and_unload().half().eval()
    model.config.use_cache = True
    model.save_pretrained(OUT)
    tok.save_pretrained(OUT)

    os.environ["INTENT_ROUTER"] = "on"
    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    # router_test_2 is the one that counts: the later examples were written after seeing router_test's mistakes
    for test in ("router_test.csv", "router_test_2.csv"):
        rows, answers, seconds = load(test), [], []
        for row in rows:
            start = time.time()
            answers.append(ask(model, tok, row))
            seconds.append(time.time() - start)
        with open(os.path.join(HERE, "results", "trained-" + test[:-4] + ".json"), "w", encoding="utf-8") as f:
            json.dump({r["command"]: a for r, a in zip(rows, answers)}, f, indent=1, ensure_ascii=False)
        report(f"Trained {BASE}, {test}:", rows, answers, seconds)


if __name__ == "__main__":
    main()
