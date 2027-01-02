"""
Intent Router - uses AI (Groq, free tier) to understand what the user wants.

Instead of matching keywords, one small LLM call reads the command (plus the
last bit of conversation) and returns:

    {
      "intent":       one of INTENTS below,
      "target":       the topic / place / person the command is about ("" if none),
      "confidence":   0.0 - 1.0,
      "open_browser": True only if a web page genuinely helps (see rules),
      "quick_reply":  a short reply for greetings / thanks / small talk ("" otherwise),
      "source":       "ai" | "fast" | "cache"
    }

It NEVER raises. If the AI is unavailable the caller gets None and falls back
to the old keyword detector, so nothing that worked before stops working.

Env switches:
  INTENT_ROUTER=off     use the old keyword matcher only
  ROUTER_MODEL=<model>  preferred Groq model (default: gpt-oss-20b, then others your account has)
"""

import json
import os
import re
import threading
import time

import tasks
from video_format import normalize as normalize_format

HERE = os.path.dirname(os.path.abspath(__file__))

ROBOT = ("sleep", "quiet", "unquiet", "tag", "play", "come", "roam", "home", "trick", "feeling", "status", "agents", "agents_home", "centre", "settings", "memory")
# the intents whose command may be put in clearer words
_CLEARER = {"open_website", "play_music", "directions", "weather", "news", "restaurant", "hands", "agent", "chat"}
SURE = 0.7               # below this a second AI is asked

# intent -> one-line description the model sees. Names match the handlers in main.py.
INTENTS = {
    "chat": "Greetings, thanks, small talk, opinions, simple questions or facts "
            "that a short spoken answer fully handles (definitions, quick how-things-work, math, yes/no).",
    "research": "A BIG question that deserves sources: in-depth research, comparisons, buying decisions, "
                "complex multi-step how-tos, current-events deep dives.",
    "open_website": "User explicitly asks to open / visit / search a website or look something up online.",
    "play_music": "Play a song, artist, playlist or music.",
    "weather": "Weather or temperature for a place. target = the place ('' for current location); a follow-up (\"and tomorrow?\") keeps the place from JUST SAID.",
    "news": "Read / show the news. target = topic ('general' if none).",
    "send_email": "Write or send an email.",
    "check_email": "Check the inbox, or any question about the emails they got.",
    "reminder": "Set a reminder or alarm.",
    "calendar": "Calendar events, meetings, scheduling.",
    "alerts": "Create or manage alerts / notifications.",
    "todo": "To-do list and tasks.",
    "expense": "Track expenses, spending, budget.",
    "memory_save": "An order to remember / save a fact or note for later. Just telling something about themselves is chat.",
    "memory_recall": "Recall something the user told JARVIS earlier.",
    "decision": "User wants advice to make a decision.",
    "suggestions": "User wants ideas / tips / suggestions on a topic. target = the topic.",
    "make_suggestions": "User wants help making or building something. target = what to make.",
    "restaurant": "Find places to eat. target = cuisine ('' if none).",
    "directions": "Directions or navigation. target = destination.",
    "maps": "Open Google Earth / satellite maps.",
    "project_starter": "Build a new program, app or coding project. target = its name; if none was said, a fitting one of two or three words.",
    "website_builder": "Build a website or web app.",
    "developer": "Developer tools: debug, format or explain code, git, API tests.",
    "aiml": "Sentiment analysis, translation, spam check, image recognition (what is in this picture / on my screen).",
    "media": "Download / convert media, QR codes.",
    "communication": "Sending words or a file by WhatsApp; SMS, calls, social posts.",
    "entertainment": "Jokes on request, trivia, riddles, games, meditation.",
    "system": "Screenshots, screen recording, system info, backups, processes.",
    "system_stats": "CPU / memory / disk usage stats.",
    "workflow": "Create, list or run workflows / macros, or have all the agents (Scout, DJ, Tube, Sage, Clipper, Penny, Dash, Vera) work together on something.",
    "events_summary": "Summary of what happened while the user was away. Not about their YouTube channel.",
    "dashboard": "Open or show the JARVIS dashboard.",
    "daily_clips": "Run the daily YouTube Shorts clipping batch across permitted channels.",
    "channel_management": "Add / remove / enable / disable a clipping channel.",
    "youtube_shorts": "Make and upload YouTube clips from a normal (not live) YouTube video, either as "
                      "Shorts (vertical) or as proper long-form horizontal videos.",
    "clip_live": "Clip a LIVE / ongoing YouTube stream (user mentions a live stream, a stream that is on "
                 "right now, or gives a /live/ link) into Shorts.",
    "instagram_reels": "Make or upload Instagram Reels.",
    "stop_system": "User clearly wants to shut JARVIS down (exit, quit, goodbye, shut down). "
                   "NOT for 'close the door' or 'stop the music'.",
    "hands": "Work in the programs on the user's screen: arrange, minimise or resize windows, click or fill in something in the app or page in front, "
             "write a note or take notes in Notepad, draw something in Paint, or do several such steps in a row.",
    "agent": "A whole job of several steps that needs real websites, or websites and files together, done for the user from start to finish: compare products or prices and list them, "
             "find flights, hotels, jobs or courses that fit, collect things from sites into Excel, fill in an online form. Not one simple step, and not a plain question.",
    "office": "Write or change something in Microsoft Word, Excel or PowerPoint: a document, letter, report, spreadsheet, budget, table, formula, chart, presentation or slide, also its pictures, animations and transitions.",
    "design": "Draw or change a design in Figma: a mockup of a website or app screen. Only if Figma, a mockup or a design made there is meant; a website that should work is website_builder. Never if Paint or Word is named: a drawing in Paint is hands, a document in Word is office.",
    "self_check": "What went wrong, what JARVIS missed or misheard today or yesterday; checking his own log.",
    "critic": "Review or criticise a design, Figma page or website that exists: what is wrong with it, feedback on it.",
    "site_test": "Test a website: broken links, phone size, errors, slow pictures. target = its address or name ('' for the one open now).",
    "clients": "The user's freelance clients: who to follow up with, who owes money, what was promised to whom by when, adding a client.",
    "quiz": "Be asked exam or quiz questions aloud to study. target = the subject.",
    "phone": "Connect or disconnect the user's phone, or send a file to the user's own phone.",
    "robot": "About JARVIS himself, the little robot on the screen. target = exactly one of: " + ", ".join(ROBOT) + ". tag = a chasing game with him; "
             "play = his agents play together or fight: hide and seek, tag, a race, a dance party, ball, a pyramid, a conga line; "
             "sleep = he should rest or stop listening for now; quiet = he should talk less.",
    "ignore": "Overheard talk that is NOT addressed to JARVIS: people talking to each other, a TV or video "
              "playing, a phone call, random fragments of a story. JARVIS stays silent.",
}

# Intents whose handler needs the user's full sentence as `target`
PASS_COMMAND = {
    "instagram_reels", "youtube_shorts", "clip_live", "memory_save", "decision", "todo", "calendar",
    "expense", "entertainment", "media", "developer", "aiml", "communication", "system",
    "website_builder", "system_stats", "workflow", "events_summary", "alerts", "dashboard",
    "daily_clips", "channel_management",
}
# Intents whose handler needs `target` to be the extracted topic / place
USE_TARGET = {"news", "weather", "suggestions", "make_suggestions", "directions", "restaurant",
              "project_starter", "robot", "site_test", "quiz"}
# Only these may ever ask for a browser tab
BROWSER_INTENTS = {"research", "open_website", "suggestions", "make_suggestions"}  # "chat" = spoken answer is enough

CONFIDENCE_FLOOR = 0.55
STOP_CONFIDENCE = 0.9  # shutting down needs near-certainty
IGNORE_CONFIDENCE = 0.8  # below this JARVIS answers: a stray reply is better than ignoring you

# Zero-cost replies for pure social messages (no AI call, never opens a browser)
_QUICK = {
    ("hi", "hello", "hey", "hey jarvis", "hi jarvis", "hello jarvis", "yo", "sup"):
        "Hello! How can I help you today?",
    ("thanks", "thank you", "thank you jarvis", "thanks jarvis", "thanks a lot", "thank you so much",
     "thx", "ty", "cheers"):
        "You're welcome. Always happy to help.",
    ("good morning", "good morning jarvis"): "Good morning! What can I do for you?",
    ("good afternoon", "good afternoon jarvis"): "Good afternoon! What can I do for you?",
    ("good evening", "good evening jarvis"): "Good evening! What can I do for you?",
    ("good night", "good night jarvis"): "Good night. Rest well.",
    ("how are you", "how are you jarvis", "how are you doing"):
        "I'm doing great! Ready to help you with anything.",
    ("ok", "okay", "cool", "nice", "great", "awesome", "alright", "got it"): "Got it.",
    ("sorry", "my bad"): "No problem, it happens.",
}
_QUICK_LOOKUP = {phrase: reply for phrases, reply in _QUICK.items() for phrase in phrases}

_cache = {}
_cache_lock = threading.Lock()
_CACHE_MAX = 200


def enabled():
    return os.getenv("INTENT_ROUTER", "on").strip().lower() not in {"off", "0", "false", "no"}


def _norm(command):
    return re.sub(r"[^a-z0-9 ]+", "", command.lower()).strip()


def _groq_key():
    key = os.getenv("GROQ_API_KEY", "").strip()
    if key:
        return key
    try:
        with open(os.path.join(HERE, "credentials.json"), "r", encoding="utf-8-sig") as f:
            return json.load(f).get("groq_api_key", "").strip()
    except Exception:
        return ""


def _recent_context():
    """The last exchanges, with what JARVIS did, so "yes do it" and "open that" make sense"""
    try:
        from conversation_memory import just_said
        return just_said()
    except Exception:
        return ""


def _known(command):
    """What he knows about himself and you, for the reply"""
    try:
        import about_me
        import long_memory
        return about_me.facts(command) + long_memory.context(command)
    except Exception as e:
        print(f"[ROUTER] facts skipped: {type(e).__name__}")
        return ""


def _build_prompt(command, context, known=None):
    catalog = "\n".join(f'- "{k}": {v}' for k, v in INTENTS.items())
    recent = context
    return f"""You are the intent router of JARVIS, a voice assistant. Work out what the user MEANS
(not which words they used) and reply with ONLY one JSON object.

INTENTS:
{catalog}

JSON fields:
  "intent": one intent name from the list (use "chat" if nothing else fits)
  "target": the topic/place/destination the command is about, "" if none
  "confidence": number 0-1
  "open_browser": true or false
  "hard": true or false
  "search": words for a web search, or ""
  "meant": the whole command in clear words, only if a word was clearly misheard or it points at something in JUST SAID; else ""
      ("possess me the best cafe" -> "suggest me the best cafe"; after a search for Acme Motors, "open the website" -> "open the Acme Motors website")
  "video_format": "short", "video" or ""   (only for youtube_shorts / clip_live / daily_clips)

  "reply": only for "chat" when "hard" is false and "search" is "": your answer as JARVIS, read aloud: one to three plain sentences, warm, clever and
      a little playful, no Markdown. Never say you opened, made, sent or did something. Otherwise ""
  "remember": a lasting fact the user just stated about themselves (name, family, work, study, likes, dislikes, goals, habits, possessions), or a promise, exam or deadline of theirs with its day, as one short
      sentence starting with "The user". Not moods, plans for today, commands or questions. Otherwise ""

RULES for "open_browser" (be strict - opening a tab is disruptive):
  - false for greetings, thanks, small talk, opinions, simple questions, definitions, quick facts,
    weather, anything a short spoken answer fully handles.
  - true ONLY when the user explicitly asks to open/search/show something online, OR the question is
    big enough that reading sources helps (deep research, comparisons, buying decisions,
    complex projects, in-depth current events).
  - Commands that run a feature (email, reminder, music, clips, todo...) are false.

"hard": true when a good answer needs careful thinking: coding, maths with several steps, comparing options, plans, analysis,
  explaining something complicated. false for quick facts, definitions, small talk, opinions and everything that just runs a feature.

"search": only for "chat" (one fact to look up is "chat", not "research"). Fill it in when the right answer depends on today's world or on details you may not know for sure: prices, scores, results, who holds a post now,
  release dates, opening hours, new products, a specific person, company, film, game or place. Add "India" where the place matters. "" for general knowledge, maths, advice, small talk and questions about JARVIS or the user.

"video_format" rules: "short" if the user says shorts / vertical; "video" if they say a proper / full /
long / normal / horizontal video (NOT just "from this video"); "" if they don't say (they will be asked).

Other rules:
  - A message containing a YouTube link plus words like live / stream / streaming now -> "clip_live".
  - Words like "close", "stop", "bye" inside another request do NOT mean stop_system.
  - "thank you", "thanks", "good morning" etc. are "chat" with open_browser false.
  - website_builder, project_starter and developer are ONLY for a clear order to build, make or start one now. Talking about a website,
    asking about one, or opening one that exists is NOT that order: use "chat" or "open_website". But when one was talked over in JUST SAID, "yes, build it",
    "pick one and start building" and "now create it" ARE the order: "project_starter" (or "website_builder"), with that project as the target. Later wishes for it are "chat" until they say to build.
  - The command comes from speech recognition, so a word can be a wrong one that sounds alike. If it makes no sense, take what they most likely said:
    "important meals I need to tend to" = emails -> "check_email".
  - Any question about the user's mail (important, from whom, about what) is "check_email".
  - "it", "that" and short follow-ups continue what was JUST SAID. A bare topic after a question or advice is "chat".
  - The microphone is always on. Use "ignore" only for talk clearly meant for someone else. Any question,
    request, or half-finished request that JARVIS could answer is NOT "ignore", in English or Hindi.

{_known(command) if known is None else known}{recent}
USER COMMAND: {command}

JSON:"""


def _parse(text):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


_PREFERRED_MODELS = ["qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]      # each has its own 100 free requests a day
_dead_models = set()   # models Groq says no longer exist - never tried again this session
_model_order = None


def _models_to_try(client):
    """Preferred models that Groq actually offers right now (so retired ones are skipped)."""
    global _model_order
    if _model_order is None:
        env = os.getenv("ROUTER_MODEL", "").strip()
        order = [m for m in ([env] if env else []) + _PREFERRED_MODELS if m not in _dead_models]
        try:
            available = {m.id for m in client.models.list().data}
            live = [m for m in order if m in available]
            order = live or order
        except Exception:
            pass
        _model_order = order
    return list(_model_order)


_groq = None


def _client(key):
    """One shared connection: a new one per command cost an extra handshake every time."""
    global _groq
    if _groq is None:
        from groq import Groq
        _groq = Groq(api_key=key, timeout=float(os.getenv("ROUTER_TIMEOUT", "8")), max_retries=0)
    return _groq


def warm_up():
    """Connect and fetch the model list before the first command, so it isn't the slow one."""
    try:
        key = _groq_key()
        if enabled() and key:
            _models_to_try(_client(key))
    except Exception as e:
        print(f"[ROUTER] warm-up skipped: {type(e).__name__}")


def _call_groq(prompt):
    global _model_order
    key = _groq_key()
    if not key:
        return None
    client = _client(key)
    import ai
    for model in ai.rested(_models_to_try(client)):
        try:
            max_tokens = 700 if model.startswith("openai/gpt-oss") else 400       # reasoning models think before the JSON
            resp = client.chat.completions.create(
                model=model, temperature=0, max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}], **ai.groq_extra(model))
            data = _parse(resp.choices[0].message.content or "")
            if data:
                return data
        except Exception as e:
            msg = str(e).lower()
            if "404" in msg or "not found" in msg or "decommission" in msg or "does not exist" in msg:
                _dead_models.add(model)   # retired model: stop trying it
                _model_order = None
                print(f"[ROUTER] {model} is no longer available - skipping it from now on")
            else:
                ai.rest(model, e)
                print(f"[ROUTER] {model} failed: {type(e).__name__}: {str(e)[:80]}")
    return None


# Phrases that can only mean one feature. The AI tends to call these "chat", and matching them saves a request.
_CERTAIN = [(intent, re.compile(pattern)) for intent, pattern in (
    ("reminder", r"remind me (?:in|at|on|to|about|today|tonight|tomorrow|this|next|every)\b|wake me up\b"
                 r"|set (?:an? |the )?(?:[\w ]+ )?(?:alarm|reminder|timer)\b"
                 r"|(?:what are|show|list|read|cancel|delete|remove|clear)\b.*\b(?:reminders?|alarms?|timers?)$"
                 r"|(?:cancel|delete|remove) (?:the|my) (?:reminder|alarm|timer)\b"),
    ("aiml", r"translate\b|how (?:do|would) (?:you|i|we) say .+ in \w+$|is (?:this|that|it) (?:\w+ )?(?:spam|a scam|scam)$"
             r"|(?:whats|what is|describe)(?: in| on)? (?:this|that|the|my) (?:picture|image|photo|screen)$"
             r"|(?:whats|what is) the (?:sentiment|tone) of\b"),
    ("developer", r"(?:write|create|make|generate) (?:me )?(?!.*\b(?:qr|discount|promo|email|story)\b)(?:"
                  r"(?:an? |the |some )?(?:[\w+#]+ ){0,3}(?:code|function|algorithm)\b"
                  r"|(?:an? |some )?(?:\w+ )?(?:python|java|javascript|c|cpp|html|css|sql|powershell|bash)\b)"
                  r"|(?:explain|debug|format|fix|check) (?:this|that|my|the) code\b|debug (?:this|that)$"),
    ("media", r"(?:make|create|generate) (?:an? |the )?qr\b"),
    ("entertainment", r"(?:lets )?(?:play )?(?:twenty|20) questions$|(?:lets )?play (?:word (?:game|chain)|trivia)$"),
)]


def _certain(command):
    c = re.sub(r"[^\w ]", "", (command or "").lower())
    c = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|can you|could you) )+", "", re.sub(r"\s+", " ", c).strip())
    return next((intent for intent, pattern in _CERTAIN if pattern.match(c)), None)


def _unsure(data):
    try:
        return data.get("intent") != "ignore" and (data.get("intent") not in INTENTS or float(data.get("confidence", 0)) < SURE)
    except (TypeError, ValueError):
        return True


def _call_gemini(command):
    """Gemini, while Groq's limit is used up. It gets the command alone, without what JARVIS knows or what was said before."""
    import about_me
    import ai
    data = _parse(ai.ask_gemini(_build_prompt(command, "", about_me.basics()), command) or "")
    if data:
        print(f"[ROUTER] Gemini: {data.get('intent')}")
    return data


_rest_until = 0


def _second_opinion(prompt):
    """Claude, when Groq doesn't answer or isn't sure. Not for a while after it was too slow: you are waiting."""
    global _rest_until
    import ai
    if time.time() < _rest_until or not ai.uses_claude(hard=True):
        return None
    began = time.time()
    data = _parse(ai._ask_claude(prompt, wait=20, quick=True))
    if not data and time.time() - began > 15:
        _rest_until = time.time() + 300
    print(f"[ROUTER] Claude: {data.get('intent') if data else 'no answer'}")
    return data


def route(command):
    """Return a routing dict, or None if the AI router is unavailable."""
    try:
        if intent := _certain(command):
            return {"intent": intent, "target": "", "confidence": 1.0, "open_browser": False,
                    "video_format": "", "quick_reply": "", "source": "fast"}
        if not enabled():
            return None
        norm = _norm(command)
        if not norm:
            return None

        quick = _QUICK_LOOKUP.get(norm)
        if quick:
            return {"intent": "chat", "target": "", "confidence": 1.0, "open_browser": False,
                    "video_format": "", "quick_reply": quick, "source": "fast"}

        context, followup = _recent_context(), bool(getattr(tasks.current(), "followup", False))
        with _cache_lock:
            hit = _cache.get((norm, context, followup))
        if hit and time.time() - hit[0] < 120:
            return dict(hit[1], source="cache")

        prompt = _build_prompt(command, context)
        if followup:
            prompt += "\n(Heard by the microphone without his name: it may be somebody else, a video, or misheard noise. If it isn't clearly a request, question or reply to JARVIS, use \"ignore\".)"
        data = _call_groq(prompt) or (None if followup else _call_gemini(command))      # never what the microphone overheard
        if not data or _unsure(data):
            data = _second_opinion(prompt) or data
        if not data:
            return None

        intent = str(data.get("intent", "chat")).strip().lower()
        if intent not in INTENTS:
            intent = "chat"
        try:
            confidence = float(data.get("confidence", 0))
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence < CONFIDENCE_FLOOR:
            intent = "chat"
        if intent == "stop_system" and confidence < STOP_CONFIDENCE:
            intent = "chat"
        if intent == "robot" and (data.get("target") not in ROBOT or confidence < SURE):
            intent = "chat"
        if intent == "ignore" and (confidence < (.5 if followup else IGNORE_CONFIDENCE) or "jarvis" in norm.split()):
            intent = "chat"
        elif intent == "chat" and followup and confidence < SURE:
            intent = "ignore"                         # he stays quiet rather than guess
        elif followup and confidence < .8 and len(norm.split()) < 3:
            intent = "ignore"                         # a lone word ("cloud") is not a command

        result = {
            "intent": intent,
            "target": str(data.get("target", "") or "").strip(),
            "confidence": confidence,
            "open_browser": bool(data.get("open_browser", False)) and intent in BROWSER_INTENTS,
            "video_format": (normalize_format(data.get("video_format"))
                             if intent in {"youtube_shorts", "clip_live", "daily_clips"} else "") or "",
            "quick_reply": "",
            "meant": str(data.get("meant") or "").strip()[:200] if intent in _CLEARER else "",
            "hard": data.get("hard") is True,
            "search": str(data.get("search") or "").strip()[:120] if intent in ("chat", "research") else "",
            "reply": str(data.get("reply") or "").strip()[:700] if intent == "chat" and data.get("hard") is not True and not data.get("search") else "",
            "source": "ai",
        }
        if tasks.current() and intent != "ignore":
            tasks.current().fact = str(data.get("remember") or "")
        with _cache_lock:
            if len(_cache) >= _CACHE_MAX:
                _cache.clear()
            _cache[norm, context, followup] = (time.time(), result)
        return result
    except Exception as e:
        print(f"[ROUTER] unavailable: {type(e).__name__}: {str(e)[:80]}")
        return None


def to_intent_data(result, command):
    """Convert a route() result into the {intent, target, confidence} dict main.py expects."""
    intent = result["intent"]
    if intent in PASS_COMMAND:
        target = command
    elif intent in USE_TARGET:
        target = result["target"]
        if intent == "news" and not target:
            target = "general"
    else:
        target = ""
    return {"intent": intent, "target": target, "confidence": result["confidence"]}