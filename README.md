# JARVIS - AI Desktop Companion

A small 3D robot that lives on your Windows desktop. Talk or type (no wake word) and JARVIS answers or does it: apps and windows,
music, directions, weather, news, email, todos, expenses, alerts, and clipping videos into YouTube Shorts and
Instagram Reels.

Common commands run instantly without AI. Everything else goes to Groq, which picks the action or answers.

## Setup

You need Python 3.11, a microphone, an internet connection, and ffmpeg for video clips
(`winget install Gyan.FFmpeg`).

```bash
git clone https://github.com/aaryathota/JARVIS.git
cd JARVIS
pip install -r requirements.txt
copy .env.example .env
```

Run `install_hotkey.bat` once to add the desktop shortcut, then press **Ctrl+Alt+J** or double-click it. You can also
double-click `JARVIS.pyw`. For the terminal version without the robot, run `python main.py`.

Opening JARVIS on a day of the 30-day clip plan also makes that day's Short and schedules it on YouTube. To open him
without that, set the environment variable `JARVIS_NO_PLAN=1` first.

## The robot

| Key | What it does |
|---|---|
| **Ctrl+Alt+J** | Opens JARVIS. After that: sleep or wake. Asleep, the microphone is closed but reminders still work |
| **Ctrl+Alt+Space** | Hold to talk, or tap once. If another app uses it, JARVIS takes Ctrl+Alt+K |
| **Ctrl+Alt+H** | Open or close the quick panel |
| **F8** | Mute or unmute the microphone |

- Click him for the quick panel, drag him anywhere, right-click him or the tray icon for the menu (Quit is there).
- Drop a PDF, Word, CSV, text, code or picture file on him, then ask about it.
- "What's on my screen?" takes one look, only when you ask, and never saves the picture. He refuses while a wallet,
  bank, password manager or similar window is showing. What he sees or reads goes to Groq to be answered.
- "Remember that my exam is on the 14th", "what do you remember about me", "forget about my exam". Memories stay in
  `jarvis.db` on this PC; he never stores passwords, codes or card numbers. Learning from chat can be turned off in Settings.
- "Research solid state batteries" writes a short report with links in `reports/`.
- "Stop" ends what he is saying or doing. "Go to sleep" and "wake up" work too. Say "quit" to close him.
- Size, movement, animation strength, voice, shortcuts, do not disturb and "Open with Windows" (off) are in Settings.
  He hides by himself for full-screen games, videos and presentations.

## Keys and accounts

Fill in `.env` (never commit it). Only the Groq key is needed to start:

| Setting | For | Where to get it |
|---|---|---|
| `GROQ_API_KEY` | Understanding commands, answers, captions | https://console.groq.com/keys |
| `EMAIL_SENDER`, `EMAIL_PASSWORD` | Gmail | A Gmail app password, not your normal password |
| `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` | Playing music | https://developer.spotify.com/dashboard, with redirect URI `http://127.0.0.1:9999/callback` |

Weather needs no key. YouTube uploads need `youtube_credentials.json`: in Google Cloud Console enable the YouTube
Data API v3, create an OAuth client (Desktop app), and save the downloaded file under that name.
See [SETUP_GUIDE.md](SETUP_GUIDE.md) for the YouTube workflow and Instagram auto-posting.

Your home city and the caption style are in `settings.json`. The old web dashboard is still at http://localhost:5000 while JARVIS runs.

## Commands

*Instant (no AI call):*
- Apps, sites, folders, settings: "open Exodus", "open YouTube", "open downloads", "open Bluetooth settings", "open Chrome and Notepad", "switch to WhatsApp", "close Notepad"
- Windows and tabs: "minimize", "maximize", "snap left", "show desktop", "switch window", "new tab", "close tab", "next tab", "go back", "refresh", "scroll down", "zoom in"
- Sound: "volume up", "volume 40", "mute", "pause music", "next song"
- Directions: "directions to Gateway of India", "take me to Dadar by train", "directions from Andheri to Bandra", "how far is Pune from Mumbai", "find a petrol pump near me", "show Juhu on the map"
- Saved places: "my home is at ...", "my office is at ...", then "take me home"
- PC: "what time is it", "time in London", "battery", "screenshot", "lock my PC", "refresh apps"

*Understood by AI:*
- "What's the weather today?"
- "Send an email to John with subject hello"
- "Create a todo: buy groceries"
- "Upload Instagram Reels from [YouTube URL]"
- "Tell me a joke"
- "What's the latest news?"
- "Schedule a meeting tomorrow at 2 PM"
- Reminders: "remind me in 20 minutes to call mom", "what are my reminders", "cancel the reminder about mom".
  They go off while JARVIS is open; one that came due while it was closed is read out when it next opens.
- About what you last copied: "translate this to Hindi", "explain this code", "debug this code", "format this code",
  "is this spam", "what's in this picture", "make a QR code", "download this video", "convert it to mp3".
  Text and pictures you ask about are sent to Groq.
- "Backup my data"

## Troubleshooting

- **Microphone not detected:** make it the default input device in Windows, and allow desktop apps to use it.
- **Odd answers or commands not understood:** Groq's free daily limit may be used up. Instant commands still work.
- **Ctrl+Alt+J does nothing:** run `install_hotkey.bat` again; the shortcut must stay on the desktop.
- **The robot doesn't open:** see `logs/companion_crash.txt`.
- **Something went wrong:** everything JARVIS prints is also in `logs/jarvis.log`.

Run the tests with `python -m pytest tests`.
