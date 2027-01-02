"""
Vera, the checker. She doubts what the other agents produce before you get it: answers to hard questions, research reports
(against their sources), code and websites. A different AI from the one that wrote it looks for real mistakes; if it finds
any, the writer gets one chance to correct them. She never makes an answer fail: if no AI can be reached it goes out unchecked.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import date

import ai
import tasks

CHECK_WITH = "openai/gpt-oss-120b"          # on Groq: free, and not the AI that writes the hard answers


def _problems(question, work, sources=""):
    """The real mistakes in it: [], or None if it couldn't be checked"""
    said = ai.ask_ai(
        "You are a strict checker. Find REAL mistakes in this work before the user gets it: wrong facts, wrong sums or logic, code that would fail, "
        "not answering what was asked, contradicting itself, " + ("anything the sources below don't say, " if sources else "")
        + "or claiming that something was opened, sent, saved or done (it can only talk). Style, length and missing extras are NOT mistakes. "
        f"Today is {date.today():%d %B %Y}: something newer than what you know is NOT a mistake, and neither is a blank in [brackets] or a source you can't look up. If you are not sure, leave it out. Reply with only JSON: "
        '{"mistakes": ["what is wrong and what is right, in one sentence", ...]}  with an empty list when it is fine.\n\n'
        f"ASKED: {question[:1500]}\n\nWORK:\n{work[:7000]}" + (f"\n\nSOURCES:\n{sources[:9000]}" if sources else ""), 900, model=CHECK_WITH)
    try:
        found = json.loads(re.search(r"\{.*\}", said or "", re.S)[0]).get("mistakes")
        return [str(m)[:300] for m in found if str(m).strip()][:6] if isinstance(found, list) else None
    except (TypeError, ValueError, AttributeError):
        return None


def _watch(text):
    """Show her at work; returns a function that gives the task back to the agent who had it"""
    task = tasks.current()
    before = (task.intent, task.note) if task else None
    tasks.step("check", text)

    def back():
        if task:
            task.intent, task.note = before
            tasks.changed()
    return back


def check(question, work, sources="", keep="", size=900):
    """(work, corrected if needed, and the mistakes that were found: [] = fine, None = not checked). `keep`: what the correction must keep."""
    if not work:
        return work, None
    back = _watch("Checking it")
    try:
        mistakes = _problems(question, work, sources)
        print("[CHECK] " + ("Could not check it" if mistakes is None else "Fine" if not mistakes else f"{len(mistakes)} to correct: " + " | ".join(mistakes)))
        if not mistakes:
            return work, mistakes
        better = ai.ask_ai(
            f"You wrote this for the user, who asked: {question[:1500]}\n\n{work}\n\nA checker says:\n- " + "\n- ".join(mistakes)
            + "\n\nCorrect what is really wrong, and ignore a point if the checker is mistaken. Reply with only the full final version, without mentioning "
            f"the check. {keep}" + (f"\n\nUse only these sources:\n{sources[:9000]}" if sources else ""), size, hard=True)
        return (better.strip() if better else work), mistakes
    finally:
        back()


def broken_code(language, code):
    """Why this code can't run at all ('' if it parses, or if there's no way to tell here). The code is never run."""
    if language in ("python", "py", ""):
        try:
            compile(code, "the code", "exec")
        except (SyntaxError, ValueError) as e:
            return f"Python can't read it: {e}"
    elif language in ("javascript", "js") and shutil.which("node"):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "code.mjs" if re.search(r"(?m)^\s*(?:import|export)\b", code) else "code.cjs")
            with open(path, "w", encoding="utf-8") as f:
                f.write(code)
            run = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=20, creationflags=0x08000000 if os.name == "nt" else 0)
            if run.returncode:
                return "JavaScript can't read it: " + next((x for x in run.stderr.splitlines() if "Error" in x), "syntax error")
    return ""


def broken_site(page):
    """What is missing from a website he made ('' if it is all there)"""
    if not os.path.isfile(page) or os.path.getsize(page) < 200:
        return "its page is empty or missing"
    with open(page, encoding="utf-8") as f:
        text = f.read()
    missing = [link for link in re.findall(r'(?:src|href)="([^"#:?]+\.(?:css|js|png|jpg|jpeg|svg|webp|html))"', text)
               if not os.path.isfile(os.path.join(os.path.dirname(page), link))]
    return "it can't find " + ", ".join(missing[:4]) if missing else ""


def last_answer(say):
    """"are you sure?", "check that": the last thing he told you, looked at again"""
    import conversation_memory
    past = conversation_memory.get_memory().history[-1:]
    if not past:
        say("I haven't told you anything yet.")
        return
    better, mistakes = check(past[0]["user"], past[0]["response"], size=500, keep="It is read aloud: plain sentences, no Markdown.")
    say("I couldn't check it just now. Try again in a minute." if mistakes is None else "I checked it again and found no mistakes." if not mistakes
        else f"Good that you asked. This is better: {better}")
