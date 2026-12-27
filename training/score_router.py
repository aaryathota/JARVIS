"""
Score JARVIS's current Groq router on training/router_test_2.csv (made-up commands only).
Run:  python training/score_router.py <label>      (use a new label after changing the prompt)
Needs no GPU. Uses your Groq key and free daily allowance. Safe to stop and rerun: it carries on.
Groq's free plan allows about 100 router requests a day, so one full run uses up nearly all of them.
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from scoring import ir, load, report
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(HERE), ".env"))
MODEL = os.getenv("ROUTER_MODEL", "").strip() or ir._PREFERRED_MODELS[0]
TEST = "router_test_2.csv"
LABEL = sys.argv[1] if len(sys.argv) > 1 else "latest"      # one result file per version you compare
OUT = os.path.join(HERE, "results", f"{MODEL.replace('/', '_')}-{LABEL}.json")

_call = ir._call_groq
seconds = 0.0


def call_one_model(prompt):
    """JARVIS's own call, but with one model only, waiting when Groq's per-minute limit is hit."""
    global seconds
    for _ in range(12):
        ir._model_order = [MODEL]      # otherwise JARVIS would quietly switch to another model
        start = time.time()
        data = _call(prompt)
        seconds = time.time() - start
        if data:
            return data
        time.sleep(10)
    return None


def main():
    rows = load(TEST)
    results = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            results = json.load(f)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    ir._call_groq = call_one_model

    for n, r in enumerate(rows, start=1):
        key = f"{r['context']}|{r['command']}"
        if key not in results:
            ir._cache.clear()
            ir._recent_context = lambda c=r["context"]: c    # never send your real conversation
            got = ir.route(r["command"])
            if got is None:
                sys.exit(f"Groq stopped answering at {n} of {len(rows)}. Rerun later to carry on.")
            results[key] = dict(got, seconds=round(seconds, 2))
            with open(OUT, "w", encoding="utf-8") as f:
                json.dump(results, f, indent=1, ensure_ascii=False)
            print(f"{n}/{len(rows)}", flush=True)

    answers = [results[f"{r['context']}|{r['command']}"] for r in rows]
    report(f"{MODEL} ({LABEL})", rows, answers, [a["seconds"] for a in answers])


if __name__ == "__main__":
    main()
