"""
ASSISTANT MODES SYSTEM
Each mode opens its own apps and websites
"""

import webbrowser
import subprocess
import threading
from utils import speak

MODES = {
    "work": {
        "name": "Work Mode",
        "greeting": "Switching to Work Mode. I am now in professional mode, ready to assist with your productivity tasks.",
        "apps": ["vscode", "docker"],
        "websites": ["claude.ai", "chatgpt.com", "google.com"],
        "opening_message": "Opening work environment: VS Code, Docker, Claude AI, ChatGPT, and Google.",
    },
    "study": {
        "name": "Study Mode",
        "greeting": "Entering Study Mode. I'll help you learn and research with detailed explanations.",
        "apps": [],
        "websites": ["youtube.com", "khanacademy.org", "udemy.com", "docs.google.com"],
        "opening_message": "Opening educational resources: YouTube tutorials, Khan Academy, Udemy, and Google Docs.",
    },
    "creative": {
        "name": "Creative Mode",
        "greeting": "Let's get creative! I'm now in Creative Mode - super excited to help you bring your ideas to life!",
        "apps": [],
        "websites": ["canva.com", "figma.com", "pinterest.com", "adobe.com", "notion.so"],
        "opening_message": "Fired up! Opening creative tools: Canva, Figma, Pinterest, Adobe, and Notion. Let's make something amazing!",
    },
    "developer": {
        "name": "Developer Mode",
        "greeting": "Developer Mode activated. Standing by for coding tasks and debugging.",
        "apps": ["vscode", "docker"],
        "websites": ["github.com", "stackoverflow.com", "replit.com"],
        "opening_message": "Dev environment ready: VS Code, Docker, GitHub, Stack Overflow, and Replit loaded.",
    },
    "chill": {
        "name": "Chill Mode",
        "greeting": "Yo, let's relax. Chill Mode is on - time to kick back and have some fun!",
        "apps": [],
        "websites": ["youtube.com", "netflix.com", "spotify.com", "reddit.com"],
        "opening_message": "All set for some relaxation: YouTube, Netflix, Spotify, and Reddit ready to go. Enjoy!",
    },
    "research": {
        "name": "Research Mode",
        "greeting": "Research Mode activated. I will provide detailed, thorough analysis and insights.",
        "apps": [],
        "websites": ["scholar.google.com", "wikipedia.org", "reddit.com", "medium.com", "notion.so"],
        "opening_message": "Research environment prepared: Google Scholar, Wikipedia, Reddit, Medium, and Notion ready for deep investigation.",
    },
    "content": {
        "name": "Content Mode",
        "greeting": "Content Creation Mode engaged! Let's make some engaging, creative content!",
        "apps": [],
        "websites": ["youtube.com", "tiktok.com", "medium.com", "twitter.com", "notion.so"],
        "opening_message": "Content creation suite loaded: YouTube, TikTok, Medium, Twitter, and Notion. Time to create magic!",
    },
    "minimalist": {
        "name": "Minimalist Mode",
        "greeting": "Minimalist Mode. Minimal talking. Direct answers.",
        "apps": [],
        "websites": [],
        "opening_message": "Minimalist Mode engaged.",
    },
}

def open_apps_for_mode(apps_list):
    """Open VS Code and Docker from desktop"""
    def open_in_background():
        for app in apps_list:
            try:
                if app.lower() == "vscode":
                    # Open VS Code
                    try:
                        subprocess.Popen(["code"])
                        print("[MODES] Opened VS Code")
                    except:
                        # Try alternative paths
                        try:
                            subprocess.Popen("C:\\Users\\Aarya Raghu Thota\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe")
                        except:
                            print("[MODES] Could not find VS Code")
                
                elif app.lower() == "docker":
                    # Open Docker Desktop
                    try:
                        subprocess.Popen(["docker-desktop"])
                        print("[MODES] Opening Docker Desktop")
                    except:
                        try:
                            subprocess.Popen("C:\\Program Files\\Docker\\Docker\\Docker Desktop.exe")
                        except:
                            print("[MODES] Could not find Docker Desktop")
            except Exception as e:
                print(f"[MODES] Error opening {app}: {e}")
            
            import time
            time.sleep(1.5)
    
    threading.Thread(target=open_in_background, daemon=True).start()

def open_websites_for_mode(websites_list):
    """Open websites in browser"""
    def open_in_background():
        for website in websites_list:
            try:
                if not website.startswith("http"):
                    website = f"https://{website}"
                print(f"[MODES] Opening: {website[:50]}")
                webbrowser.open(website, new=1)
                import time
                time.sleep(1.5)
            except Exception as e:
                print(f"[MODES] Error opening {website}: {e}")
    
    threading.Thread(target=open_in_background, daemon=True).start()

def activate_mode(mode_name):
    """Activate a specific mode"""
    mode_name = mode_name.lower().strip()
    
    if mode_name not in MODES:
        available = ", ".join(MODES.keys())
        speak(f"Mode not recognized. Available modes: {available}")
        print(f"[MODES] Available: {available}")
        return False
    
    mode = MODES[mode_name]
    
    print(f"\n{'='*70}")
    print(f"[MODES] Activating: {mode['name'].upper()}")
    print(f"{'='*70}\n")
    
    # Greet the user
    speak(mode["greeting"])
    print(f"[MODES GREETING] {mode['greeting']}")
    
    # Open apps
    if mode["apps"]:
        print(f"[MODES] Opening apps: {', '.join(mode['apps'])}")
        open_apps_for_mode(mode["apps"])
    
    # Open websites
    if mode["websites"]:
        print(f"[MODES] Opening websites: {', '.join(mode['websites'][:3])}...")
        speak(mode["opening_message"])
        open_websites_for_mode(mode["websites"])
    else:
        if mode_name != "minimalist":
            speak(mode["opening_message"])
    
    print(f"[MODES] {mode_name.upper()} mode activated\n")
    
    return True


def is_mode_command(command):
    """Check if command is a mode activation"""
    cmd_lower = command.lower()
    
    for mode_name in MODES.keys():
        if f"{mode_name} mode" in cmd_lower or cmd_lower == mode_name:
            return True, mode_name
    
    return False, None
