# JARVIS - AI Desktop Companion

A small 3D robot that lives on your Windows desktop. Say "Jarvis" and what you want, or type, and JARVIS answers or does it: apps and windows,
music, directions, weather, news, email, todos, expenses, alerts, and clipping videos into YouTube Shorts and
Instagram Reels.

Common commands run instantly without AI. Everything else goes to the AI: Groq (free) for quick things, Claude for coding and hard questions.

## Setup

You need Python 3.11, a microphone, an internet connection, and ffmpeg for video clips
(`winget install Gyan.FFmpeg`).

```bash
git clone https://github.com/aaryathota/JARVIS.git
cd JARVIS
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
```

Everything he uses then sits in this folder: about 1.4 GB of packages in `.venv`, his ears and voice (860 MB) in `voices`, and the agent's hands (200 MB) in `tools`. Without a `.venv` folder
he uses the packages of your normal Python. None of these folders is in git, and a moved `.venv` has to be made again.

Run `install_hotkey.bat` once to add JARVIS to the Start Menu and desktop, then press **Ctrl+Alt+J** or double-click the icon. You can also
double-click `JARVIS.pyw`. For the terminal version without the robot, run `.venv\Scripts\python main.py`.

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
  bank, password manager or similar window is showing. What he sees or reads goes to the AI you chose.
- "Remember that my exam is on the 14th", "what do you remember about me", "forget about my exam". Memories stay in
  `jarvis.db` on this PC; he never stores passwords, codes or card numbers. Learning from chat can be turned off in Settings.
- "Research electric cars" is teamwork: the AI plans the questions, Sage finds and reads up to five good sites, Scout looks at the
  best one on your screen (only if that page is in front), and JARVIS explains it with next steps. It opens in Notepad, or as a
  picture in Paint if the topic is visual. Add "in Notepad" or "in Paint" to choose, or say "research what's on my screen".
  Reports stay in `reports/`.
- He works on your screen while you watch: "search lofi on YouTube" is typed into the real search box, and "minimize Chrome", "put Notepad on the left", "Chrome and Spotify side by side",
  "draw a cat", "take notes about photosynthesis in Notepad" or "click the Home button" do what they say. Notes are saved in Documents\JARVIS Notes; drawings only if you say "save it", in Pictures\JARVIS Drawings.
  Say stop or move the mouse and he lets go. Anything that sends, pays, deletes or signs in waits for your typed yes, and he never types in password boxes or terminals.
  For bigger requests the names of your open windows and of the buttons in the front one go to the AI; not those of banking, wallet, password or private windows.
- Arrange windows in your own words: "open Claude next to it", "make this smaller", "resize this to half", "split the screen with Notepad", "swap the windows", "close YouTube" (only that tab), and "put it back" to undo.
- He notices long stretches: an hour of YouTube, a long study or coding session, or YouTube still open while you study. Ask "how long have I been on YouTube" or "what have I been doing today". These comments come from window titles alone, are made on your PC without AI, and skip private windows; nothing is saved. Turn it off in Settings: "Notice what I'm doing".
- "Go to sleep" closes the microphone. Click him or press Ctrl+Alt+J to wake him.
- If Groq doesn't answer or isn't sure what you meant, Claude is asked.
- He only acts on sentences with his name in them, in the 8 seconds after an answer also without it, and "stop" always works while he talks or works. F8 switches the microphone off and on.
- Talk over him whenever you like, with his name: he pauses after about half a second, drops the rest and listens. Anything else counts as his own
  echo or somebody else. Work he has started goes on.
- "Stop" ends what he is saying or doing, also while he is talking. "Go to sleep" and "wake up" work too.
- "Shut down" (or "quit") closes all of JARVIS at once, even while a Short is being made. Your PC stays on.
- He roams: along the bottom of the screen, on top of your window, to the side to see what you're doing. Settings > Movement turns
  that down or off. When nothing happens he hums, juggles, sulks or dances, depending on how he feels: pet him, shake him, leave him
  alone, or say "play tag". "Come here" brings him to the mouse, "go home" sends him back. Double-click him for a dance.
- Size, movement, animation strength, voice, shortcuts, do not disturb and "Open with Windows" (off) are in Settings.
  He hides by himself for full-screen games, videos and presentations.

### Groq and Claude

By default (Auto) Groq takes the quick things, and Claude takes coding, comparisons, plans, research reports, files and questions about your
screen. Say "use Claude", "use Groq" or "use auto", or choose in Settings > Thinking. If one can't answer, the other does, and he says why.

Claude runs through [Claude Code](https://code.claude.com) signed in with your own Claude plan: no API key, but it shares the plan's limits with
your other Claude use. He starts it with no tools, files or settings, so it can only answer. `CLAUDE_MODEL=claude-sonnet-5-6` in `.env` is
lighter on the plan. Both get the same memories, which stay on this PC. Groq's free plan allows
100 requests a day for each model, so he uses several in turn, and one request both understands you and answers an easy question. When they are
used up, Gemini steps in if you gave it a key (free, about 500 requests a day). Google may use what free users send, so Gemini gets only the
sentence itself, never your memories, conversation, files, screen or mail, and sentences that look private ("email", "my sister is", a phone number)
skip it. After that a small Claude (`CLAUDE_QUICK_MODEL`) that is already started and waiting takes over; it needs about 350 MB of memory while he is open.

"Write a python function that ..." saves the code in `generated_projects/` and opens it in Notepad. He never runs it.

### Several things at once, and the agents

Ask for the next thing while he is still busy. Every running task is one file floating around him; hover over it to see what
it is, who is on it and for how long. "What are you doing" lists them, "stop" ends the newest, "stop the DJ" ends that one and
"stop everything" ends all.

"Run my agents" brings the crew onto the screen, and each one carries the files of its own tasks. "Send my agents home" puts them away. Free agents stroll around and greet each other; Scout, Tube and Dash stand on the window they are working on.

| Agent | Does | Try |
|---|---|---|
| Scout | Looks at your screen | "What's on my screen?" |
| DJ | Music | "Play some lofi" |
| Tube | YouTube search | "Search YouTube for drone videos" |
| Sage | Finds and reads good sites | "Research electric cars in depth" |
| Clipper | Shorts and Reels | "Run today's plan" |
| Penny | Email, reminders, todos | "Remind me at 6 to call mum" |
| Dash | Apps, Word, Excel, PowerPoint, Figma, quick PC jobs | "Open Spotify" |
| Vera | Checks the others' work | "Use Vera to check that", "are you sure?" |

Call them by name ("Sage, research cars", "ask Penny to remind me at 6") or ask "who are your agents?" and "what does Vera do?".

They also play. Say one of these, and whoever is free comes out for it; "stop" or "game over" ends it, and real work always comes first:

| Say | What happens |
| --- | --- |
| "Play hide and seek" | JARVIS turns his back, counts, and flies around to find them. They peek over your window and from the edges of the screen |
| "Play hide and seek with me" | You look for them: click everyone you see |
| "Play tag" | One is it and chases the rest. "Play tag with me": you chase JARVIS with the mouse |
| "Make Scout and Dash fight" | Shouting, a dust cloud, a dizzy loser, and they make up again |
| "Race", "dance party", "play ball", "make a pyramid", "conga line" | The conga line follows your mouse |

Click a free agent three times quickly and it loses its temper with the one next to it. With "playful" movement they now and then squabble by themselves, 15 minutes apart at least.

"Stop the agents" sends them home and ends their work, except a Short that is being made: "stop the short" ends that. Ask "how long till the Short
is done" for its progress, which is an estimate until the upload itself.

Vera checks answers to hard questions, research reports (against their sources), code and websites before you get them. She is a second AI, so
she catches many mistakes, not all.

### Whole jobs: agent mode

"Find three laptops under 60000 on Amazon and put them in an Excel sheet": he plans the steps himself, in a Chrome of his own (not signed in
anywhere, separate from yours) and in the programs on your screen. Say "agent mode: ..." to be sure he does it this way. It needs Claude.

- Sending, submitting, deleting, signing and the like wait for your typed yes. The button's real name on the page decides, not what the AI calls it
- He refuses to pay, type passwords or codes, open banks and wallets, use PowerShell or the registry, or reach this PC's own network
- After he has read one of your files or memories for a job, opening a new website needs your yes too. "Stop" ends the job at once

These rules catch a lot, not everything: a web page can still mislead him, so read what he asks before you type yes. To install his hands:

```bash
npm install --prefix tools/browser --ignore-scripts @playwright/mcp@0.0.88
set UV_TOOL_DIR=tools\windows&& set UV_TOOL_BIN_DIR=tools\windows\bin&& uv tool install windows-mcp==0.9.1
```

### Projects he builds

"Start a project called Smart Search in my downloads folder that searches inside PDFs", or talk it over and then say "pick one and start building".
Claude writes the whole program or website in a folder of its own; it can't read, change or run anything else. Then he asks once, and after your typed yes he installs
what it needs into that folder, tests it, has mistakes fixed and opens it. Later: "run my project", "stop my project", "add a dark mode to the project". It needs Claude, and
the program then runs with your rights like any other, without JARVIS's keys and passwords.

### Designs in Figma

"Design a landing page for a gym in Figma": Claude makes a desktop and a mobile version as real, editable layers in your own Figma, and the file opens so you can watch.
Later: "make the heading bigger in my design", "change the green to blue in the Figma design", "open my design". For a file of your own, type the change with its link.

- It needs Claude, and Figma connected to it once: `claude mcp add --transport http --scope user figma https://mcp.figma.com/mcp`, then `/mcp` in Claude Code to sign in
- Before every change he has a version of the file saved, so you can go back with Figma's version history
- He can only touch designs he made and files you gave the link of. Each job takes up to 7 drawing calls to Figma; Figma's free plan has a small number of calls a month
- He has no photos: he leaves marked frames for them

### For your work and studies

- *Design critic:* "review this design" (the Figma window or the page in front) or "review my portfolio website". He names the 3 to 5 worst problems; then "fix the first and third", "fix all",
  or "how do I fix the second". He changes Figma designs and websites he built; for other sites he tells you the fix. A picture of the design goes to the AI
- *Website tester:* "test my site", "test example dot com", "test localhost 3000". Phone, tablet and desktop: dead links, broken or heavy pictures, text that is cut off or hard to read, errors. The report with
  screenshots stays in `reports/sites`. Some sites refuse automatic visits
- *Client desk:* "add client Nina for a cafe website", "Nina owes me 15000 by Friday", "I promised Nina the mockup by Monday", "Nina paid me 5000", "who owes me money",
  "who do I need to follow up with". He drafts the message and sends it on WhatsApp only after your yes. All of it stays on this PC
- *Voice quiz:* "quiz me on operating systems", "quiz me from my notes on databases", "quiz me on my mistakes". What you get wrong comes back after 1, 3, 7 and 14 days
- *Self-check:* "what went wrong today?" He goes through his log, asks what you meant, and remembers it
- *Shorts that work:* "what works on my Shorts?" With 8 measured Shorts or more he compares length, hooks and sources, and uses it to pick the next clip

### Your phone

"Connect my phone" links a Telegram bot of your own: make one with [@BotFather](https://t.me/BotFather), put its token in `.env` as `TELEGRAM_BOT_TOKEN`, restart him and say it again. He shows a code; send it to the bot.
Then write "send me the mockup from downloads", "my day", "add task buy milk", "remind me tomorrow at 9 to call Nina", or a question. Or say "send my resume to my phone".

- It works only while JARVIS is open, and only for the one account you paired. Anybody else gets no answer
- From the phone he can't control the PC, delete anything or write to other people. Files with words like "password" in the name or path, hidden folders and JARVIS's own folder are never sent
- Messages to Telegram bots aren't end-to-end encrypted. "Disconnect my phone" ends it

### Skills you teach him

- "When I say movie night open Netflix and set the volume to 40", or only "when I say movie night" and he asks for the steps, or "learn a skill called weekly report" and then the steps one by one
- "Watch me and learn", do it yourself, then "Jarvis, I'm done". He notes windows and the names of what you click, never what you type, and nothing in private windows
- After a whole job: "save that as laptop hunt". Then just say the name. "What skills do you have", "forget the skill movie night"

### Your own files

"Learn my files" once: he reads the PDF, Word, text and CSV files in Desktop, Documents and Downloads and keeps their passages in `files.db` on this PC.
Then "what do my notes say about databases?". Only the few closest passages go to the AI. Files and passages that look like secrets are left out.
"Forget my files" deletes it all.

### What he remembers of the conversation

"Open YouTube", then "search best anime fights", then "play the second one": it all happens in the same tab, if that tab is the visible one in
its window. "Open the website you just made", "it doesn't run, check again", "what did you just do" and "do that again" work too. He builds a
website or project only when you clearly order it. Everything you said is also in `jarvis.db`, so "what did I ask you about laptops last week?" works.

Facts are found by meaning ("my pet" finds "my dog is called Bruno"), and by the people they name. Promises and exams keep their day:
"I told Raj I'd send the logo by Friday", then "what do I owe people?". What is due soon is in your briefing too.

### His voice

He speaks with [Kokoro](https://github.com/thewh1teagle/kokoro-onnx), a natural voice that runs on your PC: free, offline, and nothing he says leaves it. Choose
another voice or the speed in the settings. It needs these two files (354 MB) in a folder called `voices`; without them he uses the Windows voice:
[kokoro-v1.0.onnx](https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx) and
[voices-v1.0.bin](https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin).

### How he listens

The microphone stays open between commands, so a second command right after the first isn't lost. Whisper turns your words into
text on your PC, with no daily limit. Only a sentence for him that it is unsure of goes to Groq for a second try. It needs the speech model (480 MB) in
`voices/whisper-small.en`; without it everything goes to Groq, or to Google when Groq's limit is used up. To get it:

```bash
.venv\Scripts\python -c "from faster_whisper.utils import download_model; download_model('small.en', output_dir='voices/whisper-small.en')"
```

 While he talks, Windows takes his own voice out of the microphone sound, and "stop" is
recognised on your PC, so he goes quiet before you finish. If your microphone can't do that, press Ctrl+Alt+J: he goes quiet and to sleep.

"Learn my voice" teaches him to tell you from others: he keeps a voiceprint (numbers, no sound) in `voices/who`. Somebody else can then still ask for the
weather, but not for your mail, files or memories. It is a convenience, not a lock: a recording of you would pass. "Forget my voice" removes it.

Three small models do this and the search by meaning; without them he goes by words only:

```bash
.venv\Scripts\python -c "from huggingface_hub import snapshot_download as d; d('sentence-transformers/all-MiniLM-L6-v2', local_dir='voices/meaning', allow_patterns=['tokenizer.json','onnx/model_quint8_avx2.onnx'])"
curl -L --create-dirs -o voices/who/speaker.onnx "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_CAM++.onnx"
```

For his name when it is misheard, put `hey_jarvis_v0.1.onnx`, `embedding_model.onnx` and `melspectrogram.onnx` from the
[openWakeWord release](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1) in `voices/wake` (the models are for non-commercial use).

## Keys and accounts

Fill in `.env` (never commit it). Only the Groq key is needed to start:

| Setting | For | Where to get it |
|---|---|---|
| `GROQ_API_KEY` | Understanding commands, answers, captions | https://console.groq.com/keys |
| `TELEGRAM_BOT_TOKEN` | The link to your phone (optional) | https://t.me/BotFather |
| `GEMINI_API_KEY` | Commands and general questions when Groq's limit is used up (optional) | https://aistudio.google.com/apikey, without billing |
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

*Everyday helpers:*
- "Brief me": weather, calendar, to-dos, today's Short and the headlines
- "Focus for 50 minutes on maths": he stays quiet until then. "How long is left", "stop focus"
- "Find my physics pdf", "open my last download", then "open the second one"
- "Summarize what I copied", "rewrite what I copied politely". Passwords and codes are refused
- "Type Hello Ravi, see you at 5": types into the window in front, when you say it out loud
- "Flip a coin", "roll a dice", "play rock paper scissors"

*Word, Excel and PowerPoint* (they have to be installed):
- "Write a leave letter in Word for two days", "make a budget sheet in Excel with a pie chart"
- With a file open: "add a total row in Excel", "make the second paragraph of my Word document shorter". The AI you chose reads that file to do it
- "Animate the slides and add pictures of the iPhone", "use a push transition on all slides", "zoom in the points on slide 3". These are PowerPoint's own animations; where a picture is from is in the slide's notes.
- "Make a presentation about solar power with 6 slides", then "add a slide about costs after this one", "make slide 3 shorter", "use darker colours in the presentation",
  "move slide 5 to the start", "add speaker notes to this slide". He makes text, tables and colours, not pictures, charts or animations
- "Undo that", "save the document as leave letter" (into Documents, JARVIS). He writes while you watch, scrolls to where he is working, never saves until you ask and never runs macros. Google Sheets isn't supported

*When you leave him alone:* after five minutes without a command, also while he is muted, he gets bored like a kid: the agents come out and play, tell each other nonsense, or he bothers
your mouse. Only in bubbles, never aloud, without any AI, and not during full-screen apps, videos, focus time or while you're away. Talk to him or click him and he stops. "Be silly" starts it
at once, "stop being silly" switches it off (also in the settings).

*Workflows, done by the whole crew together:* each agent gets a part of its own and they work at the same time: Sage looks things up, Tube finds videos, Scout goes
through your files or finds pictures, Clipper writes, Penny keeps your list and DJ puts music on. Then Vera checks it and Dash makes the finished file. Without a subject he asks for one.

| Say | You get |
|---|---|
| "Run research kit about solar power" | A checked Word report |
| "Presentation kit about electric cars" | A PowerPoint with pictures and animations |
| "Study kit for operating systems" | Notes, a quiz with answers, and lessons to watch |
| "Content day about street food" | Three Short scripts, captions and hashtags |
| "Client pitch for a bakery" | A website pitch as slides |
| "Trip plan for Goa" | An itinerary with sights and videos |
| "Run day start" | Mail, calendar, list, news, and what to do first |

"Give every agent a task" starts the research kit. Nothing is saved, sent or uploaded by itself. You can still make your own: "create a workflow".

*Pictures from Google:* "copy an image of a red car and paste it in Word" (or in PowerPoint, Paint, WhatsApp, or "here"); "show me pictures of Goa". He opens Google Images, opens the
first good one, copies it and pastes it. If the page can't be used, he fetches one directly. Pictures belong to whoever made them, so check before you publish one.
Change them or add your own under Tools.

*Understood by AI:*
- "What's the weather today?"
- "Check my email", "Any important emails?", "Any mail from Netlify?": a short answer, and nothing gets marked as read. For questions, the senders and
  subjects of your newest 40 emails go to the AI, never the text of an email
- "Which email account are you using?", "What accounts are you connected to?"
- "What's the gold price today?": things the AI can't know by itself are looked up on the web
- "Send my completion letter from the downloads folder to Sam on WhatsApp", "Email my resume to sam@example.com", "Message Sam saying I'm on my way",
  "Send it to Sam": he looks through Downloads, Documents, Desktop, Pictures, Videos and Music and asks "Is it this one?" until you say yes ("no, the one
  in documents" narrows it down). Before anything is sent he names the file and the person and waits for your yes, said aloud, clicked or typed. For
  WhatsApp the desktop app must be logged in. An email address is always read or typed, never guessed; he remembers the address of a name you used
- "Open my college folder", "Find my physics pdf": if several fit, he asks about one after the other
- "Create a todo: buy groceries"
- "Upload Instagram Reels from [YouTube URL]"
- "Tell me a joke"
- "What's the latest news?"
- "Schedule a meeting tomorrow at 2 PM"
- Reminders: "remind me in 20 minutes to call mom", "what are my reminders", "cancel the reminder about mom".
  They go off while JARVIS is open; one that came due while it was closed is read out when it next opens.
- About what you last copied: "translate this to Hindi", "explain this code", "debug this code", "format this code",
  "is this spam", "what's in this picture", "make a QR code", "download this video", "convert it to mp3".
  Text and pictures you ask about are sent to the AI you chose (Groq or Claude), never to Gemini.
- "Backup my data"

## Troubleshooting

- **Microphone not detected:** make it the default input device in Windows, and allow desktop apps to use it.
- **Odd answers or commands not understood:** Groq's free daily limit may be used up. Instant commands still work.
- **Ctrl+Alt+J does nothing:** run `install_hotkey.bat` again. The key belongs to the JARVIS shortcut in the Start Menu, so keep that one.
- **The robot doesn't open:** see `logs/companion_crash.txt`.
- **Something went wrong:** everything JARVIS prints is also in `logs/jarvis.log`.

Run the tests with `.venv\Scripts\python -m pytest tests`.
