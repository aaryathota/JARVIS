# JARVIS - AI Voice Assistant

A voice assistant for Windows. Speak a command (no wake word) and JARVIS answers or does it: apps and windows,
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
python main.py
```

On Windows, run `install_hotkey.bat` once to add a desktop shortcut. After that, **Ctrl+Alt+J** starts JARVIS.
Press **F8** to mute or unmute the microphone.

Fill in `.env` (never commit it). Only the Groq key is needed to start:

| Setting | For | Where to get it |
|---|---|---|
| `GROQ_API_KEY` | Understanding commands, answers, captions | https://console.groq.com/keys |
| `EMAIL_SENDER`, `EMAIL_PASSWORD` | Gmail | A Gmail app password, not your normal password |
| `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` | Playing music | https://developer.spotify.com/dashboard, with redirect URI `http://127.0.0.1:9999/callback` |

Weather needs no key. YouTube uploads need `youtube_credentials.json`: in Google Cloud Console enable the YouTube
Data API v3, create an OAuth client (Desktop app), and save the downloaded file under that name.
See [SETUP_GUIDE.md](SETUP_GUIDE.md) for the YouTube workflow and Instagram auto-posting.

Your home city and the caption style are in `settings.json`. The dashboard is at http://localhost:5000 while JARVIS runs.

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
- "What's on my screen", "backup my data"

## Troubleshooting

- **Microphone not detected:** make it the default input device in Windows, and allow desktop apps to use it.
- **Odd answers or commands not understood:** Groq's free daily limit may be used up. Instant commands still work.
- **Something went wrong:** everything JARVIS prints is also in `logs/jarvis.log`.

Run the tests with `python -m pytest tests`.
