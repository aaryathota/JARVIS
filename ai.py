"""
Talks to the AI: Groq (free, quick) and Claude (through Claude Code, on your own Claude plan). use() switches at once:
"auto" gives Claude the hard questions and Groq the rest, "claude" and "groq" send everything to one of them.

If Claude can't answer (limit used up, not signed in, no internet) Groq answers instead, and `problem` says why. What JARVIS
remembers about you and the conversation is kept on this PC and sent along with a question, so both know the same things.
When Groq's limit is used up, Gemini (free) steps in for plain commands and general questions. Google may use what it is sent, so it only
gets the sentence itself: no memories, no conversation, nothing that looks private.
Always on Groq: hearing you (Whisper), choosing which feature a command is for, and noticing facts worth remembering.
"""

import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import requests
from groq import Groq
from dotenv import load_dotenv
import about_me
import jarvis_events
from conversation_memory import get_context_for_query

_ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(_ENV)

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "").strip() or "claude-opus-5-6"
QUICK_MODEL = os.getenv("CLAUDE_QUICK_MODEL", "").strip() or "claude-sonnet-5-6"     # starts answering within a second: drawings, Word, Excel, and easy things when Groq's limit is used up
GROQ_MODELS = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")       # each may be asked 100 times a day for free
chosen = "auto"             # the robot's settings change this, through use()
_resting = 0                # Claude isn't asked before this time: the plan's limit is used up
problem = ""                # why Claude couldn't answer the last question

_client = None

DETAIL_PHRASES = (
    "in detail", "deep dive", "be thorough", "long answer", "step by step",
    "explain fully", "comprehensive",
)


_HARD = re.compile(r"\b(?:code|coding|algorithm|recursi(?:on|ve)|time complexity|database|debug|regex|sql|python|javascript|java|html|css|stack trace|traceback|compare|pros and cons|trade-?offs?"
                   r"|prove|derive|analy[sz]e|essay|strategy|study plan|business plan|think (?:hard|carefully))\b", re.I)


def is_hard(text):
    """Is this a question for Claude? The router's own judgement is added to this for spoken commands."""
    return _wants_detail(text) or len(text) > 400 or bool(_HARD.search(text))


_UNSURE = re.compile(r"\b(?:(?:don't|do not|can't|cannot|can not|unable to) (?:have|know|access|look|browse|see|provide|check|get|give)[^.]{0,40}\b(?:live|real[- ]time|current|latest|up[- ]to[- ]date|internet|web|prices?|recent|information|details)"
                     r"|(?:as of|since|after) my (?:last|latest|knowledge|training)|knowledge cut-?off|don't have (?:any )?(?:information|details|data) (?:on|about)|not (?:aware of|familiar with))", re.I)


def doesnt_know(answer):
    """Did the AI answer that it can't know this? Then the web may"""
    return bool(_UNSURE.search((answer or "").replace("’", "'")))


def _wants_detail(prompt):
    lowered = prompt.lower()
    return any(phrase in lowered for phrase in DETAIL_PHRASES)

def _get_client():
    """One shared connection (faster than a new one per question), or None if there is no key"""
    global _client
    if _client is None:
        # Prefer the ignored .env file; keep credentials.json as a legacy fallback.
        groq_key = os.getenv("GROQ_API_KEY", "").strip()
        if not groq_key:
            try:
                with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'credentials.json'), 'r', encoding='utf-8-sig') as f:
                    groq_key = json.load(f).get('groq_api_key', '').strip()
            except FileNotFoundError:
                pass
        if not groq_key:
            print("[GROQ] ERROR: No GROQ_API_KEY found in .env or credentials.json")
            return None
        _client = Groq(api_key=groq_key)
    return _client


def _claude_program():
    """Claude Code's program file, or ''. Only the .exe: a .cmd loses the empty --tools, which is what keeps Claude to answering."""
    own = os.path.expanduser(r"~\.local\bin\claude.exe")
    return own if os.path.exists(own) else shutil.which("claude.exe") or ""


def use(name):
    """Switch to "auto", "groq" or "claude". Returns what stands in the way, or ''."""
    global chosen, problem, _resting
    if name == "claude" and not _claude_program():
        return "I reach Claude through Claude Code, and it isn't installed on this PC."
    chosen, problem, _resting = name, "", 0
    return ""


def uses_claude(hard=False):
    """Will Claude get this question? In auto mode: only if it is hard, and the plan's limit isn't used up"""
    return (chosen == "claude" or chosen == "auto" and hard) and time.time() >= _resting and bool(_claude_program())


_limits = {}                # Groq model -> when it may be asked again


def rested(models):
    """Those of these Groq models whose limit isn't used up"""
    return [m for m in models if time.monotonic() >= _limits.get(m, 0)]


def rest(model, error):
    """Groq says the limit is used up: leave that model alone for as long as it says"""
    if getattr(error, "status_code", 0) == 429:
        wait = re.match(r"[\d.]+", str((getattr(getattr(error, "response", None), "headers", None) or {}).get("retry-after", "")))
        _limits[model] = time.monotonic() + min(3600, max(5, float(wait[0]) if wait else 60))


GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
_PRIVATE = re.compile(r"@|\d[\d -]{6,}\d|\b(?:e-?mails?|mails?|inbox|gmail|messages?|whats ?app|send|share|reply|saying|tell (?:him|her|them|my)|remember|forget|memor(?:y|ies)|notes?|remind|diary|calendar|meetings?|appointments?"
                      r"|expenses?|spent|salary|bank|accounts?|cards?|log ?in|files?|folders?|documents?|resume|cv|screen|clipboard|copied|address|phone number|doctor|medicines?|password)\b"
                      r"|\bi(?:'m| am|'ve| have| feel| live| work| love| like| hate| need to)\b|\bmy (?:[\w']+ ){1,4}(?:is|are|was|were)\b", re.I)
_NEEDS_MORE = re.compile(r"\b(?:it|that|this|these|those|them|they|he|she|him|his|her|again|yes|yeah|no|the (?:first|second|last|other)(?: one)?|you (?:said|told)|we)\b", re.I)


def may_leave(text):
    """May this sentence go to Gemini? Not if it looks private, or only makes sense with what was said before"""
    import long_memory
    text = text.replace("’", "'")
    if re.search(r"\b(?:rain|snow|hot|cold|warm|sunny|cloudy|windy|humid)", text, re.I):
        text = re.sub(r"\bit\b", "", text, flags=re.I)                   # "will it rain" points at nothing said before
    return len(text) < 400 and not (_PRIVATE.search(text) or _NEEDS_MORE.search(text) or long_memory._SECRET.search(text))


def ask_gemini(prompt, said, max_tokens=400):
    """Gemini's answer, or None. `said` is what you said: the prompt around it must hold nothing about you."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key or not rested([GEMINI_MODEL]) or not may_leave(said):
        return None
    try:
        reply = requests.post("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=10,
                              json={"model": GEMINI_MODEL, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens, "reasoning_effort": "minimal"})
        if reply.ok:
            return (reply.json()["choices"][0]["message"].get("content") or "").strip() or None
        if reply.status_code < 500:                   # the limit is used up, or the key is wrong: no use asking again soon
            _limits[GEMINI_MODEL] = time.monotonic() + (60 if reply.status_code == 429 and "PerDay" not in reply.text else 3600)
        print(f"[GEMINI] Error {reply.status_code}")
    except (requests.RequestException, ValueError, LookupError, AttributeError) as e:
        print(f"[GEMINI] {type(e).__name__}")
    return None


def groq_extra(model):
    """Settings that keep a model from thinking for long"""
    effort = "low" if "gpt-oss" in model else "none" if "qwen3" in model else ""
    return {"extra_body": {"reasoning_effort": effort}} if effort else {}


def _claude_command(model, effort):
    return [_claude_program(), "-p", "--safe-mode", "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
            "--no-session-persistence", "--setting-sources", "", "--model", model, "--effort", effort,
            "--system-prompt", "You are the thinking part of JARVIS, a voice assistant. Answer from the message itself: you have no tools.",
            "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-partial-messages"]


def _claude_settings():
    # without these it would use an API key (and its bill) instead of your plan, or act as part of another Claude session
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC", "CLAUDE"))}
    return dict(text=True, encoding="utf-8", errors="replace", env=env, cwd=tempfile.gettempdir(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


_waiting, _waiting_lock = [], threading.Lock()      # one quick Claude, started and waiting for a question: that saves its 3 s start


def keep_claude_ready():
    """Start the next quick Claude in the background. It uses nothing of your plan until it is asked something."""
    def start():
        with _waiting_lock:
            if not _waiting and chosen != "groq" and _claude_program():
                try:
                    _waiting.append(subprocess.Popen(_claude_command(QUICK_MODEL, "low"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_claude_settings()))
                except OSError as e:
                    print(f"[CLAUDE] {type(e).__name__}: {str(e)[:120]}")
    threading.Thread(target=start, name="claude ready", daemon=True).start()


def _run_claude(question, big, quick, wait):
    """What Claude Code printed"""
    if quick and _waiting_lock.acquire(blocking=False):
        try:
            ready = _waiting.pop() if _waiting else None
        finally:
            _waiting_lock.release()
        if ready and ready.poll() is None:
            try:
                return ready.communicate(question, timeout=wait)[0], ""
            except subprocess.TimeoutExpired:
                ready.kill()
                raise
            finally:
                keep_claude_ready()
    answer = subprocess.run(_claude_command(QUICK_MODEL if quick else CLAUDE_MODEL, "medium" if big else "low"), input=question,
                            capture_output=True, timeout=wait, **_claude_settings())
    return answer.stdout, answer.stderr


def _outcome(printed, trouble=""):
    """Claude's answer out of what Claude Code printed, or None and why in `problem`"""
    global problem, _resting
    result, limits = {}, {}
    for line in printed.splitlines():
        data = json.loads(line) if line.startswith("{") else {}
        if data.get("type") == "result":
            result = data
        elif data.get("type") == "rate_limit_event":
            limits = data.get("rate_limit_info") or {}
    text = str(result.get("result") or "").strip()
    if text and not result.get("is_error") and result.get("stop_reason") != "refusal":
        problem = ""
        return text
    if result.get("api_error_status") == 429 or limits.get("status") == "rejected" or re.search(r"\blimit\b", text, re.I):
        _resting = limits.get("resetsAt") or time.time() + 900
        problem = f"your Claude plan's limit is used up until about {time.strftime('%I:%M %p', time.localtime(_resting)).lstrip('0')}"
    elif result.get("api_error_status") == 401 or re.search(r"/login|logged in|api key", text, re.I):
        problem = "Claude Code isn't signed in. Open it once and sign in"
    elif result.get("stop_reason") == "refusal":
        problem = "it declined that one"
    else:
        problem = "it had a problem"
        print(f"[CLAUDE] {(text or trouble or 'no answer')[:200]}")
    return None


def _gave_up(before):
    print(f"[CLAUDE] {problem}. Using Groq for this one.")
    if problem != before:                              # say it once, not at every question
        jarvis_events.emit("line", text=f"Claude didn't answer: {problem}. Groq is answering instead.")


def _message(content):
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"


def _ask_claude(content, big=False, wait=0, quick=False):
    """Claude's answer as text, or None. `content` is text or a list of Claude content blocks.
    Runs Claude Code signed in as you, so it counts towards your Claude plan. It gets no tools, settings or files: it can only answer."""
    global problem
    before = problem
    try:
        if text := _outcome(*_run_claude(_message(content), big, quick, wait or (240 if big else 90))):
            return text
    except subprocess.TimeoutExpired:
        problem = "it took too long"
    except (OSError, ValueError) as e:
        problem = "I couldn't start Claude Code"
        print(f"[CLAUDE] {type(e).__name__}: {str(e)[:200]}")
    _gave_up(before)
    return None


def stream_claude(prompt, wait=120):
    """Ask the waiting Claude now; its answer comes piece by piece, while it is still writing the rest"""
    global problem
    before = problem
    with _waiting_lock:
        process = _waiting.pop() if _waiting else None
    try:
        if not process or process.poll() is not None:
            process = subprocess.Popen(_claude_command(QUICK_MODEL, "low"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_claude_settings())
        process.stdin.write(_message(prompt))
        process.stdin.close()
    except OSError as e:
        problem = "I couldn't start Claude Code"
        print(f"[CLAUDE] {type(e).__name__}: {str(e)[:200]}")
        _gave_up(before)
        return iter(())

    def pieces():
        late, printed = threading.Timer(wait, process.kill), []
        late.daemon = True
        late.start()
        try:
            for line in process.stdout:
                event = json.loads(line).get("event", {}) if line.startswith('{"type":"stream_event"') else None
                if event is None:
                    printed.append(line)
                elif event.get("delta", {}).get("type") == "text_delta":
                    yield event["delta"]["text"]
            if not _outcome("".join(printed)):
                _gave_up(before)
        finally:                                      # also when you said stop in the middle
            late.cancel()
            process.kill()
            keep_claude_ready()
    return pieces()


def _ask_groq(content, max_tokens, model=GROQ_MODELS[0]):
    """The answer of that model; for words, of another one while its limit is used up"""
    others = [m for m in GROQ_MODELS if m != model] if model in GROQ_MODELS else []
    for model in rested([model, *others]):
        try:
            client = _get_client()
            if client is None:
                return None
            response = client.with_options(max_retries=0).chat.completions.create(
                model=model, messages=[{"role": "user", "content": content}], max_tokens=max_tokens, **groq_extra(model))
            answer = re.sub(r"<think>.*?(?:</think>|$)", "", response.choices[0].message.content or "", flags=re.S).strip()
            if answer:
                return answer
        except Exception as e:
            rest(model, e)
            print(f"[GROQ] {model}: {type(e).__name__}: {str(e)[:120]}")
    return None


def ask_ai(prompt, max_tokens=500, model=None, hard=False, general=""):
    """Send exactly `prompt` and return the answer, or None. Unlike ask_ai_text it adds no JARVIS persona or past
    conversation, and remembers nothing. `hard` is for Claude in auto mode; `model` always means that Groq model.
    `general`: a general question you asked, which Gemini may answer without knowing who you are."""
    if model:
        return _ask_groq(prompt, max_tokens, model)
    big = max_tokens >= 2000
    first = uses_claude(hard)
    return (first and _ask_claude(prompt, big)) or _ask_groq(prompt, max_tokens) or (
        general and not re.search(r"\bmy\b|\bmine\b", general, re.I) and ask_gemini(f"{about_me.basics()}\nAnswer in 1-4 plain spoken sentences, no Markdown. If you don't know, say so.\n\n{general}", general, max_tokens)) or (
        not first and uses_claude(chosen == "auto") and _ask_claude(prompt, big, quick=not (big or hard))) or None       # auto: each steps in for the other


def ask_picture(picture, prompt, size=1600, hard=True):
    """Ask about one picture (a PIL image); the answer, or None"""
    picture = picture.convert("RGB")
    picture.thumbnail((size, size))
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=88)
    data = base64.b64encode(data.getvalue()).decode()
    if uses_claude(hard) and (answer := _ask_claude([
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
            {"type": "text", "text": prompt}])):
        return answer
    model = _vision_model()
    return model and _ask_groq([{"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}}], 2000, model)


def _vision_model():
    """A Groq model that can see pictures (their names change, so ask which there are)"""
    try:
        client = _get_client()
        for model in client.models.list().data if client else []:
            if "image" in (getattr(model, "input_modalities", None) or []):
                return model.id
        print("[GROQ] No model that accepts pictures is available")
    except Exception as e:
        print(f"[GROQ] ERROR: {type(e).__name__}: {str(e)[:200]}")
    return None


def ask_ai_text(prompt, max_tokens=None, use_context=True, hard=False, general=False):
    """A conversational answer as JARVIS, knowing what was said before; None if no AI can be reached.
    `general`: the prompt is only what you asked, so Gemini may step in for Groq"""
    context = get_context_for_query(prompt) if use_context else ""
    detailed = _wants_detail(prompt)
    answer_style = (
        "Give a thorough, structured answer with useful detail."
        if detailed else
        "Answer concisely by default: 1-4 sentences. "
        "Use only the most relevant and recent information. Do not add background "
        "the user did not request.")
    result = ask_ai(
        f"You are JARVIS, a practical assistant. {answer_style} Your answer is read aloud: plain sentences, no Markdown, "
        "tables or links. If the user asks for current information, be clear about what is known and do not invent "
        "facts. You can only talk here: never say you opened, made, sent, saved, learned, deleted or did something, or that you will do it from now on, and never offer a menu of things you might do. What JARVIS "
        "really did is in the conversation below.\n" + about_me.facts(prompt) + "\n" + (f"{context}\n\nUser query: {prompt}" if context else prompt), max_tokens or (900 if detailed else 400),
        hard=hard or is_hard(prompt), general=prompt if general else "")
    return result


def decide_action(query):
    """
    Provide advice/decision based on query using AI.
    Instead of returning action type, actually generate decision.
    """
    prompt = f"""You are a helpful decision-making assistant. 
The user is asking for advice or a decision. Provide a balanced, thoughtful response.

User's question: {query}

Provide a helpful response that considers pros and cons."""
    
    result = ask_ai_text(prompt, use_context=True)
    return result if result else "I need more information to help you decide."


def is_casual_query(command):
    """Check if command is casual conversation or question"""
    casual_words = ['hello', 'hi', 'hey', 'how are you', 'what is', 'tell me', 'why', 'how', 'what', 'should i', 'can i', 'could i']
    return any(word in command.lower() for word in casual_words)

def handle_casual_query(command):
    """Handle casual conversation and questions with AI"""
    # Quick responses for basic greetings only
    quick_responses = {
        'hello': "Hello! How can I help you today?",
        'hi': "Hi there! What can I do for you?",
        'hey': "Hey! What do you need?",
        'how are you': "I'm doing great! Ready to help you with anything.",
    }
    
    # Check for exact greeting match
    command_lower = command.lower().strip()
    for key, response in quick_responses.items():
        if command_lower == key or command_lower.startswith(key + ' '):
            return response
    
    # For all other queries, use AI to answer
    print("[AI] Answering")
    return ask_ai_text(command, use_context=True)