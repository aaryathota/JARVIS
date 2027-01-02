"""
SMART WEB BROWSER CONTROLLER
AI-powered intelligent website routing, news with video clips, and context-based suggestions
"""

import json
import re
import webbrowser

import conversation_memory
import desktop_control as pc
import recent
from ai import ask_ai, ask_ai_text
from utils import speak
import threading
import time



def _where(command, hard=False):
    """(site he can search or '', address or '', what to search for) the AI reads from the command and the conversation"""
    query, when = recent.searched
    if query and time.monotonic() - when < recent.FRESH and re.search(r"\b(?:open|visit|go to|show)\b.*\b(?:the|their|its|that|this) (?:official )?(?:web ?site|site|web ?page)$", command.lower().strip(" .?!")):
        if address := _find(query):
            return "", address, ""
    answer = ask_ai(f"""The user told a voice assistant: "{command}"

{conversation_memory.just_said()}
Which ONE web page do they want? "it", "that" and "there" mean what the conversation was about.
A correction ("not A, B", "no, B", "I said B") means B and not A, even if A was just opened.
"Open the website" after something was searched means the website of that thing: put the thing in "name" and leave "site" and "search" empty. Reply with only JSON:
{{"site": one of {", ".join(recent.SEARCH)} if they want to look something up, else "",
 "address": the address of the one website they named, else "",
 "name": the name of the website or company they want to open, else "",
 "search": what to look up there, as few words as needed, else ""}}""", 300, hard=hard) or ""
    try:
        said = json.loads(re.search(r"\{.*\}", answer, re.S)[0])
    except (TypeError, ValueError):
        said = {}
    site, address, search, name = (str(said.get(k) or "").strip() for k in ("site", "address", "search", "name"))
    if not re.fullmatch(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", address, re.I):
        address = ""
    host = re.sub(r"^(?:https?://)?(?:www\.)?|/.*$", "", address.lower())
    known = host and (host in re.sub(r"\bdot\b", ".", command.lower()).replace(" ", "") or any(host in place for place in pc.SITES.values()))
    if name and not known and not (site and search):
        address = _find(name) or address              # the AI makes up addresses that look right
        search = "" if address else search or name
    if not (site or address or search) and not hard:
        return _where(command, hard=True)             # the other AI may understand it
    return site.lower() if site.lower() in recent.SEARCH else "", address, search


def _find(name):
    """The address of a company's own website: the first result that carries its name, or ''"""
    import deep_research
    wanted = re.sub(r"\W", "", name.lower())
    hosts = [deep_research._site(page["url"]) for page in deep_research._search(name + " official website")]
    for host in hosts:
        labels = host.split(".")                      # trucks.acme.com belongs to acme.com
        for n, label in enumerate(labels[:-1]):
            if re.sub(r"\W", "", label) == wanted:
                return "https://" + ".".join(labels[n:])
    plain = {host: re.sub(r"\W", "", host) for host in hosts}
    return next(("https://" + h for fits in (str.startswith, str.__contains__) for h in hosts if fits(plain[h], wanted)), "")


def get_smart_suggestions(topic):
    """Get AI-powered suggestions for how to do something and open relevant websites"""
    try:
        prompt = f"""User wants suggestions about: "{topic}"

Provide:
1. 3-5 specific, actionable suggestions (numbered)
2. Best tools/websites to help them (with URLs)
3. Quick tips

Make it practical and immediately useful. Keep suggestions brief and concrete."""
        
        suggestions = ask_ai_text(prompt)
        return suggestions
    except Exception as e:
        print(f"[SUGGESTIONS] Error: {e}")
        return "I can help, but I'm having trouble generating suggestions right now."

def fetch_news_with_videos(query="general"):
    """Fetch news from multiple sources including video news"""
    try:
        print(f"[NEWS] Opening news sources about: {query}")
        
        # News sources to open
        news_sources = [
            f"https://www.reddit.com/r/news/",  # News discussions
            f"https://www.bbc.com/news/" if "tech" not in query.lower() else "https://www.techcrunch.com/",
            f"https://www.google.com/news/search?q={query.replace(' ', '+')}&hl=en-IN&gl=IN&ceid=IN%3Aen",
        ]
        
        print(f"[NEWS] Opening {len(news_sources)} news sources...")
        
        # Open news in browser - IMPORTANT: Do this in background thread to not block
        def open_sources():
            for i, source in enumerate(news_sources):
                try:
                    print(f"[NEWS] Opening {i+1}: {source[:60]}...")
                    webbrowser.open(source, new=1)
                    time.sleep(1.5)
                except Exception as e:
                    print(f"[NEWS] Could not open {source}: {e}")
        
        # Run in background thread
        threading.Thread(target=open_sources, daemon=True).start()
        
        return f"Opening news sources about {query}. Check your browser."
            
    except Exception as e:
        print(f"[NEWS ERROR] {e}")
        return "Opening news for you now..."

def smart_browser_open(command):
    """Open the one page the user means, and say which"""
    site, address, search = _where(command)
    if address and not (site and search):
        recent.go(address if address.startswith("http") else "https://" + address)
        speak(f"Opening {re.sub(r'^https?://(?:www[.])?|/.*$', '', address)}.")
    elif search:
        recent.search(search, site or recent.site() or "google")
        speak(f"Searching {(site or recent.site() or 'google').title()} for {search}.")
    elif site:
        recent.go(pc.SITES.get(site, "https://www.google.com"), site)
        speak(f"Opening {site.title()}.")
    else:
        speak("I'm not sure which page you mean. Tell me its name, or what to search for.")
