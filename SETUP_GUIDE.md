# JARVIS Voice Assistant - Setup Guide

This guide will help you configure all necessary credentials and dependencies for JARVIS.

## Installation Steps

### 1. Clone or Download the Repository
```bash
git clone https://github.com/yourusername/JARVIS-Voice-Assistant.git
cd JARVIS-Voice-Assistant
```

### 2. Install Python Dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure Credentials

Copy or rename `credentials.json` and fill in your API keys and credentials:

```bash
cp credentials.json credentials_backup.json
```

Edit `credentials.json` and add your credentials (see detailed instructions below).

---

## Detailed Credential Setup

### Groq API Key (Required)
1. Visit [https://console.groq.com](https://console.groq.com)
2. Sign up or log in
3. Go to API Keys section
4. Create a new API key
5. Copy the key to `credentials.json`:
```json
"groq_api_key": "your_key_here"
```

### Instagram (official API - never your password)
JARVIS no longer logs in with your Instagram password (automated logins get accounts flagged).
Reels are posted through Meta's official API instead - see **Instagram auto-posting** below.

### Google OAuth (Required for Gmail, YouTube, Calendar)
1. Visit [Google Cloud Console](https://console.cloud.google.com)
2. Create a new project or select existing one
3. Enable these APIs:
   - Gmail API
   - YouTube Data API v3
   - Google Calendar API
4. Create OAuth 2.0 credentials (Desktop application)
5. Download as JSON file
6. Copy the contents into the `"installed"` field in `credentials.json`

### Spotify API (Optional - for music features)
1. Visit [Spotify Developer Dashboard](https://developer.spotify.com/dashboard)
2. Create a new application
3. Get Client ID and Client Secret
4. Add these values to the project `.env` file:
```dotenv
SPOTIFY_CLIENT_ID=your_client_id
SPOTIFY_CLIENT_SECRET=your_client_secret
SPOTIFY_REDIRECT_URI=http://127.0.0.1:9999/callback
```
Register the same redirect URI in the Spotify Developer app. Keep Spotify open and signed in for automatic playback; if no playback device is available, JARVIS opens Spotify search instead.

### Weather API (Optional - for weather features)
1. Visit [OpenWeatherMap](https://openweathermap.org/api)
2. Sign up for free API key
3. Add to `credentials.json`:
```json
"weather_api_key": "your_api_key"
```

### ElevenLabs API (Optional - for premium text-to-speech)
1. Visit [ElevenLabs](https://elevenlabs.io)
2. Sign up and get API key
3. Add to `credentials.json`:
```json
"elevenlabs_api_key": "your_api_key"
```

---

## Running JARVIS

### Start the Voice Assistant
```bash
python main.py
```

The assistant will start listening for voice commands.

### Start JARVIS with a keyboard shortcut (Windows)
1. Double-click `install_hotkey.bat` in the JARVIS folder once.
2. Press **Ctrl+Alt+J** whenever you want to start JARVIS. VS Code does not need to be open.

### Access the Dashboard
Once the assistant is running, open your browser and go to:
```
http://localhost:5000
```

You'll see a real-time dashboard with:
- System stats (CPU, memory, disk usage)
- Active alerts and reminders
- Recent events
- Workflow status

---

## Voice Commands Examples

### System Commands
- "What are my stats?" - Get CPU/memory/disk usage
- "Show me the dashboard" - Open web dashboard
- "Create workflow" - Build automated command chains

### Productivity Commands
- "Show my calendar" - Display upcoming events
- "What's on my agenda?" - Get today's tasks
- "Send an email" - Compose and send email
- "Set a reminder" - Create a timed reminder

### Content Creation
- "Create video ideas" - Generate video concepts
- "Download video from [URL]" - Save YouTube videos
- "Upload to Instagram" - Share content to Instagram

### Information
- "What's the weather?" - Get weather forecast
- "Search the web for [query]" - Web search
- "Tell me the news" - Get latest news

---

## Troubleshooting

### "ModuleNotFoundError"
Install missing packages:
```bash
pip install -r requirements.txt
```

### "Authentication failed"
- Check credentials in `credentials.json`
- Ensure API keys are valid and not expired
- For Google APIs, regenerate OAuth tokens

### "No module named 'pyttsx3'"
On macOS, you may need to install additional dependencies:
```bash
brew install espeak
```

### "Dashboard not accessible"
- Ensure Flask is running (should auto-start with main.py)
- Check if port 5000 is available
- Try accessing `http://127.0.0.1:5000` instead

### Microphone Issues
- Check system microphone permissions
- On Windows, ensure microphone is the default device
- Test with: `python -c "import speech_recognition; print(speech_recognition.Microphone().name)"`

---

## Project Structure

```
JARVIS-Voice-Assistant/
├── main.py                  # Main voice assistant
├── credentials.json         # Your API keys (edit this)
├── requirements.txt         # Python dependencies
├── README.md               # Project overview
├── workflow_manager.py      # Workflow creation/execution
├── system_stats.py         # System monitoring
├── alerts_manager.py       # Alert management
├── event_tracker.py        # Event logging
├── dashboard_server.py     # Flask API server
├── ui/
│   └── dashboard.html      # Web dashboard
├── workflows.json          # Saved workflows
├── calendar_manager.py     # Calendar integration
├── memory.py              # Conversation memory
├── ai.py                  # AI intent detection
└── ... (45+ more feature modules)
```

---

## Features Overview

JARVIS includes 50+ features:

**Core Features:**
- Voice command recognition and execution
- Natural language understanding via Groq LLM
- Persistent conversation memory
- Multi-modal operation (voice, text, commands)

**Productivity:**
- Calendar management
- Email automation
- Task/Todo management
- Reminder system
- Event tracking

**Content Creation:**
- YouTube video download/upload
- Instagram Reels creation and upload
- Video automation and editing
- Content ideas generation

**System Control:**
- Real-time system monitoring
- Process management
- File operations
- Website automation

**Automation:**
- Workflow creation and execution
- Custom command chains
- Scheduled tasks
- Alert management

**Information:**
- Web search
- News aggregation
- Weather forecasts
- Location services

---

## Security Notes

⚠️ **IMPORTANT:**
- Never commit `credentials.json` to version control
- Use `.gitignore` to prevent accidental commits
- Keep API keys private and rotate them regularly
- Use strong passwords for social media accounts
- Enable 2FA on accounts with sensitive data

---

## Support & Contributing

For issues, suggestions, or contributions:
1. Check existing issues on GitHub
2. Create detailed bug reports with error messages
3. Follow the coding style in existing modules
4. Test your changes before submitting

---

## License

This project is provided as-is for personal use and learning purposes.

---

**Happy automating with JARVIS! 🚀**

---

## Daily automation (YouTube Shorts at peak times)

What runs every day (`python daily.py`, scheduled by Task Scheduler):
1. Reads today's YouTube **trending** chart (`TRENDING_REGIONS`, default `IN,US`). Trending videos from
   your enabled channels rank higher; trending creators you have not enabled are added to
   `channels.json` as **suggestions** (disabled).
2. Finds the newest videos (last 48 h) from channels with `"clipping_permitted": true`, ranked by
   views per hour, max 2 per channel, skipping videos already clipped.
3. Picks the best moment (most-replayed heatmap + transcript + AI), renders 9:16 with word-by-word
   captions and a hook title card, writes the title/description/tags with AI.
4. Uploads each Short as private with a scheduled publish time spread over
   `DAILY_PUBLISH_WINDOWS` (default `12:00,15:00,18:00,20:00,22:00`); YouTube makes it public then.
5. Queues a Reels copy for Instagram at the same time.

Setup:
```powershell
python youtube_uploader.py                     # sign in to YouTube once (scheduled runs can't open a browser)
python daily.py --dry-run --limit 1            # test: makes a clip in clips/, uploads nothing
python discovery.py suggestions                # trending creators waiting for approval
python discovery.py enable <channel_id>        # allow a creator (only ones you may clip)
powershell -ExecutionPolicy Bypass -File setup_daily_task.ps1 -RunAt 07:00
```
Logs: `logs/daily.log`. Settings in `.env`: `DAILY_CLIP_LIMIT`, `DAILY_PUBLISH_WINDOWS`,
`TRENDING_REGIONS`, `TRENDING_SCAN=false` to turn the trending scan off.

**Note:** YouTube keeps uploads from *unverified* Google Cloud API projects private. If your Shorts
stay private, submit the project for the YouTube API audit (Google Cloud console -> YouTube Data API).

## Instagram auto-posting

Reels are published through the **Instagram API with Instagram Login** (official, free):
1. Switch your Instagram account to **Professional** (Creator or Business) in the Instagram app.
2. At developers.facebook.com create an app -> add **Instagram** -> "API setup with Instagram login".
   Add your Instagram account under *Roles -> Instagram testers* and accept the invite in the app
   (Settings -> Apps and websites). Development mode is enough for your own account.
3. In the app's Instagram API setup page click **Generate token** for your account, then add to `.env`:
   ```
   INSTAGRAM_ACCESS_TOKEN=...
   INSTAGRAM_USER_ID=...          (shown next to the token)
   INSTAGRAM_AUTO_UPLOAD=true
   ```
4. Check it: `python instagram_publisher.py --check`
5. Schedule the publisher: `powershell -ExecutionPolicy Bypass -File setup_daily_task.ps1 -WithInstagram`

How it posts: every 30 minutes the publisher takes Reels whose time has come, serves that single
file at a random secret URL through a temporary Cloudflare tunnel (`cloudflared`, must be installed),
lets Meta download it, publishes, then closes the tunnel and moves the file to `instagram_posted/`.
The token is refreshed automatically before its 60-day expiry. Limit: 100 API posts per 24 h.
`python instagram_publisher.py --status` shows the queue.

