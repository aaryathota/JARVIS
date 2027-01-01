"""
Talks to the AI you chose: Groq (free) or Claude (paid, needs ANTHROPIC_API_KEY). use("claude") switches at once.

If Claude can't answer (no credit, no key, no internet) Groq answers instead, and `problem` says why. What JARVIS remembers
about you and the conversation is kept on this PC and sent along with a question, so both know the same things.
Always on Groq: hearing you (Whisper), choosing which feature a command is for, and noticing facts worth remembering.
"""

import base64
import importlib.util
import io
import json
import os
import re
from groq import Groq
from dotenv import load_dotenv
import jarvis_events
from conversation_memory import add_to_memory, get_context_for_query

_ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(_ENV)

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "").strip() or "claude-opus-5-6"
chosen = "groq"             # the robot's settings change this, through use()
problem = ""                # why Claude couldn't answer the last question

_client = None

DETAIL_PHRASES = (
    "in detail", "deep dive", "be thorough", "long answer", "step by step",
    "explain fully", "comprehensive",
)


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


def _claude_key():
    load_dotenv(_ENV)                                  # a key added to .env while JARVIS runs works without a restart
    return os.getenv("ANTHROPIC_API_KEY", "").strip()


def use(name):
    """Switch to "groq" or "claude". Returns what stands in the way, or ''."""
    global chosen, problem
    if name == "claude":
        if not _claude_key():
            return "I need a Claude key first. Put it in the .env file as ANTHROPIC_API_KEY, then ask me again."
        if importlib.util.find_spec("anthropic") is None:
            return "The anthropic package isn't installed yet, so I can't reach Claude."
    chosen, problem = name, ""
    return ""


def _ask_claude(content, big=False):
    """Claude's answer as text, or None. `content` is text or a list of Claude content blocks."""
    global problem
    before = problem
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=_claude_key(), timeout=180 if big else 60, max_retries=1)
        answer = client.beta.messages.create(
            model=CLAUDE_MODEL, max_tokens=16000,      # room for its thinking too; the prompts set the length
            output_config={"effort": "medium" if big else "low"}, messages=[{"role": "user", "content": content}],
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")      # another Claude answers if this one declines
        text = "".join(block.text for block in answer.content if block.type == "text").strip()
        if answer.stop_reason != "refusal" and text:
            problem = ""
            return text
        problem = "it declined that one"
    except ImportError:
        problem = "the anthropic package isn't installed"
    except anthropic.AuthenticationError:
        problem = "it didn't accept the key in .env"
    except anthropic.RateLimitError:
        problem = "it is busy, or you reached its limit"
    except anthropic.APIStatusError as e:
        problem = "your Claude API account has no credit left" if "credit balance" in str(e).lower() else f"it had a problem ({e.status_code})"
    except anthropic.APIConnectionError:
        problem = "I couldn't reach it"
    print(f"[CLAUDE] {problem}. Using Groq for this one.")
    if problem != before:                              # say it once, not at every question
        jarvis_events.emit("line", text=f"Claude didn't answer: {problem}. Groq is answering instead.")
    return None


def _ask_groq(content, max_tokens, model="openai/gpt-oss-120b"):
    try:
        client = _get_client()
        if client is None:
            return None
        effort = {"extra_body": {"reasoning_effort": "low"}} if "gpt-oss" in model else {}
        response = client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": content}], max_tokens=max_tokens, **effort)
        answer = re.sub(r"<think>.*?(?:</think>|$)", "", response.choices[0].message.content or "", flags=re.S)
        return answer.strip() or None
    except Exception as e:
        print(f"[GROQ] ERROR: {type(e).__name__}: {str(e)[:200]}")
        return None


def ask_ai(prompt, max_tokens=500, model=None):
    """Send exactly `prompt` and return the answer, or None. Unlike ask_ai_text it adds no JARVIS persona or past
    conversation, and remembers nothing. `model` asks for that Groq model, whichever AI is chosen."""
    if model:
        return _ask_groq(prompt, max_tokens, model)
    return (chosen == "claude" and _ask_claude(prompt, big=max_tokens >= 2000)) or _ask_groq(prompt, max_tokens)


def ask_picture(picture, prompt, size=1600):
    """Ask about one picture (a PIL image); the answer, or None"""
    picture = picture.convert("RGB")
    picture.thumbnail((size, size))
    data = io.BytesIO()
    picture.save(data, "JPEG", quality=88)
    data = base64.b64encode(data.getvalue()).decode()
    if chosen == "claude" and (answer := _ask_claude([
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


def ask_ai_text(prompt, max_tokens=None, use_context=True):
    """A conversational answer as JARVIS, knowing what was said before; None if no AI can be reached"""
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
        "facts.\n\n" + (f"{context}\n\nUser query: {prompt}" if context else prompt), max_tokens or (900 if detailed else 400))
    if result:
        add_to_memory(prompt, result)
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