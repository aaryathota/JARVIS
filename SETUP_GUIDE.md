# YouTube and Instagram setup

Installing JARVIS is covered in [README.md](README.md).

## YouTube workflow (voice command)

Say **"Jarvis, start today's YouTube workflow with 3 videos"** (also: "start uploading videos with five
shorts", "start upload videos"). No number = JARVIS asks. JARVIS then:
1. Signs in to YouTube if needed (opens Google's page while you're at the PC).
2. Reads today's trending chart (`TRENDING_REGIONS`, default `IN,US`) and the newest videos (48 h) from
   channels with `"clipping_permitted": true`, ranked by views per hour; trending ones rank higher.
3. Picks the best moment (most-replayed heatmap + transcript + AI), renders 9:16 with word-by-word
   captions and a hook card, writes the title, description and hashtags with AI.
4. Uploads each Short as private, scheduled for the next peak slots in `DAILY_PUBLISH_WINDOWS`
   (default `12:00,15:00,18:00,20:00,22:00`); YouTube makes it public at that time.

Nothing runs on its own. Test without uploading: `python daily.py --dry-run --limit 1`.
Approve trending creators: `python discovery.py suggestions`, then `python discovery.py enable <channel_id>`.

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
5. Post the queued Reels that are due: `python instagram_publisher.py`

How it posts: every 30 minutes the publisher takes Reels whose time has come, serves that single
file at a random secret URL through a temporary Cloudflare tunnel (`cloudflared`, must be installed),
lets Meta download it, publishes, then closes the tunnel and moves the file to `instagram_posted/`.
The token is refreshed automatically before its 60-day expiry. Limit: 100 API posts per 24 h.
`python instagram_publisher.py --status` shows the queue.

