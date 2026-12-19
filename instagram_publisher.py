"""
Instagram Reels auto-publisher (official API - no password login, no account-ban risk from bots).

Flow:  daily.py / voice command makes a captioned 9:16 clip
         -> instagram_export.save_for_instagram() copies it to instagram_ready/ and QUEUES it with
            the same peak publish time as the YouTube Short
       Task Scheduler runs this script every 30 minutes:
         -> for each queued Reel whose time has come: serve ONLY that file at a random secret URL,
            open a temporary Cloudflare quick tunnel (cloudflared) so Meta can download it,
            publish through the Instagram API, close the tunnel, move the file to instagram_posted/

Usage:
  python instagram_publisher.py            publish Reels that are due
  python instagram_publisher.py --status   show the queue
  python instagram_publisher.py --check    verify the Instagram login/token
  python instagram_publisher.py --now      publish everything queued right now
Called by: Task Scheduler ("JARVIS Instagram Publisher"), instagram_export.py (enqueue)
"""

from __future__ import annotations

import argparse
import http.server
import os
import re
import secrets
import shutil
import socketserver
import subprocess
import threading
import time
from datetime import datetime
from urllib.parse import quote

import requests

from db import connect, init_db
from paths import HERE, INSTAGRAM_POSTED, ensure

SCHEMA = """
CREATE TABLE IF NOT EXISTS instagram_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file TEXT NOT NULL UNIQUE,
    caption TEXT NOT NULL DEFAULT '',
    publish_at TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    media_id TEXT,
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""
MAX_ATTEMPTS = 3
MAX_PER_RUN = 3


def _init():
    init_db()
    with connect() as connection:
        connection.executescript(SCHEMA)


def enabled() -> bool:
    return os.getenv("INSTAGRAM_AUTO_UPLOAD", "true").lower() in ("1", "true", "yes")


def enqueue(file_path: str, caption: str, publish_at: str | None = None) -> None:
    """Queue a Reel. publish_at = ISO time (None = next run)."""
    _init()
    with connect() as connection:
        connection.execute(
            """INSERT INTO instagram_queue (file, caption, publish_at, created_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(file) DO UPDATE SET caption = excluded.caption, publish_at = excluded.publish_at""",
            (os.path.abspath(file_path), caption, publish_at, datetime.now().astimezone().isoformat()))
    print(f"[INSTAGRAM] Queued Reel for {publish_at or 'the next publisher run'}: {os.path.basename(file_path)}")


def queue_status() -> str:
    _init()
    with connect() as connection:
        rows = connection.execute("SELECT status, COUNT(*) AS n FROM instagram_queue GROUP BY status").fetchall()
    return ", ".join(f"{row['n']} {row['status']}" for row in rows) or "queue empty"


def _mark(row_id, status, media_id=None, error="", attempt=False):
    with connect() as connection:
        connection.execute(
            "UPDATE instagram_queue SET status = ?, media_id = COALESCE(?, media_id), error = ?, "
            "attempts = attempts + ? WHERE id = ?", (status, media_id, error[:500], 1 if attempt else 0, row_id))


def _due(publish_now: bool):
    now = datetime.now().astimezone()
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM instagram_queue WHERE status = 'queued' AND attempts < ? ORDER BY publish_at",
            (MAX_ATTEMPTS,)).fetchall()
    due = []
    for row in rows:
        if not os.path.exists(row["file"]):
            _mark(row["id"], "missing", error="file was deleted before publishing")
            continue
        when = row["publish_at"]
        try:
            ready = publish_now or not when or datetime.fromisoformat(when) <= now
        except ValueError:
            ready = True
        if ready:
            due.append(row)
    return due[:MAX_PER_RUN]


# --------------------------------------------------------------------------
# Temporary public URL: one-file HTTP server + Cloudflare quick tunnel
# --------------------------------------------------------------------------
class _OneFileServer:
    """Serves exactly one file at /<random token>/<name>; everything else is 404."""

    def __init__(self, path):
        self.path = path
        self.token = secrets.token_urlsafe(18)
        self.url_path = f"/{self.token}/{quote(os.path.basename(path))}"
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _send(self, body):
                if self.path != owner.url_path:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(os.path.getsize(owner.path)))
                self.end_headers()
                if body:
                    with open(owner.path, "rb") as file:
                        shutil.copyfileobj(file, self.wfile)

            def do_GET(self):
                self._send(True)

            def do_HEAD(self):
                self._send(False)

            def log_message(self, *args):
                pass

        self.httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _cloudflared():
    for candidate in (shutil.which("cloudflared"), r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
                      r"C:\Program Files\cloudflared\cloudflared.exe"):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


class _Tunnel:
    def __init__(self, port, timeout=60):
        exe = _cloudflared()
        if not exe:
            raise RuntimeError("cloudflared is not installed (winget install Cloudflare.cloudflared)")
        self.proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.url = None
        lines: list[str] = []
        threading.Thread(target=self._read, args=(lines,), daemon=True).start()
        deadline = time.time() + timeout
        while time.time() < deadline and not self.url:
            for line in list(lines):
                match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if match:
                    self.url = match.group(0)
            time.sleep(0.5)
        if not self.url:
            self.close()
            raise RuntimeError("Cloudflare tunnel did not start: " + " | ".join(lines[-3:]))

    def _read(self, lines):
        for line in self.proc.stdout:
            lines.append(line.strip())

    def wait_reachable(self, path, timeout=90):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                if requests.head(self.url + path, timeout=10).status_code == 200:
                    return True
            except requests.RequestException:
                pass
            time.sleep(3)
        return False

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def publish_one(uploader, row) -> str:
    server = _OneFileServer(row["file"])
    tunnel = None
    try:
        tunnel = _Tunnel(server.port)
        if not tunnel.wait_reachable(server.url_path):
            raise RuntimeError("tunnel URL not reachable")
        return uploader.publish_reel(tunnel.url + server.url_path, row["caption"])
    finally:
        if tunnel:
            tunnel.close()
        server.close()


def run(publish_now: bool = False) -> int:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(HERE, ".env"))
    from instagram_graph import InstagramGraphUploader, refresh_token_if_needed
    _init()
    if not enabled():
        print("[INSTAGRAM] INSTAGRAM_AUTO_UPLOAD is off")
        return 0
    due = _due(publish_now)
    if not due:
        print(f"[INSTAGRAM] Nothing due ({queue_status()})")
        return 0
    if not InstagramGraphUploader().ready:
        print("[INSTAGRAM] Not connected: add INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID to .env "
              "(see SETUP_GUIDE.md). Reels stay queued in instagram_ready/.")
        return 0
    refresh_token_if_needed()
    uploader = InstagramGraphUploader()            # picks up a refreshed token
    left = uploader.posts_left_today()
    posted = 0
    for row in due:
        if left is not None and left - posted <= 0:
            print("[INSTAGRAM] Daily API publishing limit reached - will retry next run")
            break
        print(f"[INSTAGRAM] Publishing {os.path.basename(row['file'])}...")
        try:
            media_id = publish_one(uploader, row)
            ensure(INSTAGRAM_POSTED)
            dest = os.path.join(INSTAGRAM_POSTED, os.path.basename(row["file"]))
            shutil.move(row["file"], dest)
            txt = os.path.splitext(row["file"])[0] + ".txt"
            if os.path.exists(txt):
                shutil.move(txt, os.path.splitext(dest)[0] + ".txt")
            _mark(row["id"], "posted", media_id=media_id, attempt=True)
            posted += 1
        except Exception as error:
            print(f"[INSTAGRAM] Failed: {error}")
            _mark(row["id"], "queued" if row["attempts"] + 1 < MAX_ATTEMPTS else "failed",
                  error=str(error), attempt=True)
    print(f"[INSTAGRAM] Published {posted} Reel(s); {queue_status()}")
    return posted


def main():
    parser = argparse.ArgumentParser(description="Publish queued Instagram Reels")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--now", action="store_true", help="ignore publish times")
    args = parser.parse_args()
    os.chdir(HERE)
    os.environ.setdefault("JARVIS_SILENT", "1")
    from log_setup import setup_logging
    setup_logging("instagram")
    if args.status:
        print(f"[INSTAGRAM] {queue_status()}")
        return
    if args.check:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(HERE, ".env"))
        from instagram_graph import InstagramGraphUploader
        up = InstagramGraphUploader()
        print(f"[INSTAGRAM] cloudflared: {_cloudflared() or 'NOT INSTALLED'}")
        if not up.ready:
            print("[INSTAGRAM] Not connected - add INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID to .env")
            return
        print(f"[INSTAGRAM] Connected: {up.account()} - posts left today: {up.posts_left_today()}")
        return
    run(publish_now=args.now)


if __name__ == "__main__":
    main()
