"""
What JARVIS knows about himself: the date, where you are, which accounts he uses, what he can do and what he is doing right now.
facts() goes along with every question to the AI, so he doesn't guess; questions about his accounts are answered here, without AI.
"""

import os
import re
from datetime import datetime

import config
import tasks

CAN = ("do whole jobs of many steps on websites and in programs (agent mode), learn skills the user teaches you, answer from the user's own documents, know the user's voice, open apps, files and websites, write and change Word documents and Excel sheets, control windows, tabs, sound and music (Spotify), search the web and YouTube, research a topic with sources, "
       "look at the screen when asked, read PDFs, Word, CSV and pictures you drop on him, check the Gmail inbox and write emails you confirm, "
       "set reminders, alarms, calendar events, to-dos and expenses, give weather, news, directions and a daily briefing, run workflows and "
       "focus time, write code, start projects and simple websites, make and upload YouTube Shorts, review designs, test websites, keep track of clients and who owes what, quiz the user for exams, go through his own log for missed commands, send files to the user's phone over Telegram, remember facts, play small games")
CANNOT = "make phone calls, send SMS, post on social media by voice, pay or buy anything, read passwords, or hear anything while muted or asleep"


def _account():
    return (config.EMAIL_SENDER or "").strip()


def accounts():
    """One sentence on the accounts he is set up with. Names only: never a key or a password"""
    have = [name for name, there in (
        (f"Gmail as {_account()}", _account()),
        ("your YouTube channel", os.path.exists("token.json")),
        ("Spotify", os.getenv("SPOTIFY_CLIENT_ID")),
        (f"Instagram as {os.getenv('INSTAGRAM_USERNAME', '').strip()}", os.getenv("INSTAGRAM_USERNAME", "").strip() and os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()),
    ) if there]
    return "I'm set up with " + ", ".join(have[:-1]) + (" and " if len(have) > 1 else "") + have[-1] + "." if have else "I'm not connected to any of your accounts yet."


def basics():
    """About himself, without a word about you: for an AI that isn't to know"""
    now = datetime.now()
    return f"You are JARVIS, a voice assistant on a Windows PC in India. It is {now:%A}, {now.day} {now:%B %Y}. You can {CAN}. You can't {CANNOT}. You can only talk here: never say you opened, made, sent or did something."


def facts(question=""):
    """The lines about himself for an AI prompt. Your address only goes along when the question is about mail or accounts."""
    from geolocation import get_user_location
    place, now = get_user_location(), datetime.now()
    doing = [t.text for t in tasks.running() if t is not tasks.current()][:4]
    try:
        import job_status
        short = job_status.describe()
    except Exception:
        short = ""
    about_accounts = re.search(r"\b(?:e-?mails?|mails?|inbox|gmail|accounts?|log(?:ged)? ?in|connected|access)\b", question, re.I)
    return (f"FACTS ABOUT YOU, JARVIS (true, use them only if the question is about you, the date or the place): you run on the user's Windows PC. It is {now:%A}, {now.day} {now:%B %Y}, "
            f"{now.strftime('%I:%M %p').lstrip('0')}, in {place.get('city', 'Mumbai')}, {place.get('country', 'India')}. You can {CAN}. You can't {CANNOT}. Your agents are parts of you: {', '.join(name + ' ' + does for name, does, _ in tasks.AGENTS.values())}. "
            + (accounts() + " " if about_accounts else "")
            + (f"Right now you are also busy with: {'; '.join(doing)}. " if doing else "") + (short + " " if short else "")
            + "If something about you isn't in these facts or the conversation, say you don't know it.\n")


_MAIL = r"(?:e-?mail|mail|gmail|google)"


def handle(low, say):
    """Questions about his agents and his accounts"""
    if answer := tasks.about_agents(low):
        say(answer)
        return True
    if (re.search(rf"\b(?:what|which|whose|whats)\b.*\b{_MAIL}s? ?(?:id|address|account)s?\b", low) and re.search(r"\b(?:you|your|youre|jarvis|using|connected|access|from|signed|logged|linked|checking|showing)\b", low)
            or re.fullmatch(rf"(?:what|which|whose) {_MAIL}s?(?: (?:id|address|account|inbox))?(?: (?:is|are|do|does|did|can|you|this|that|it|have|has|using|use|checking|check|reading|read|connected|linked|logged|signed|in|into|to|with|on|from|access|see))+", low)):
        say(f"I use {_account()}. I can read its inbox and send emails you confirm." if _account() else "I'm not connected to an email account yet. The README says how to add one.")
        return True
    if re.fullmatch(r"(?:what|which)(?: (?:all|other))? (?:accounts?|apps?|services?)(?: (?:are|do|have|can|is|you|i|to|has|been))* (?:connected|linked|signed in|logged in|access(?: to)?|using|use)(?: (?:to|in|into|with|you|right now|now))*|what (?:do|can) you (?:have )?access(?: to)?", low):
        say(accounts())
        return True
    if re.fullmatch(r"what (?:all )?can you do(?: for me)?|what are you (?:able to do|capable of)|(?:tell me )?what (?:are )?your (?:features|abilities|skills)(?: are)?", low):
        say("A lot. I can open apps, files and websites, play music, check your mail, set reminders, research things, look at your screen, write code, and make and upload your Shorts. "
            "Try: brief me, or run my agents. The Tools page has the full list.")
        return True
    return False
