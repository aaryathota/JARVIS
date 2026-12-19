"""
Official Instagram API (Instagram Login) - login and Reel publishing. No password, no scraping.

Requirements (one-time, see SETUP_GUIDE.md "Instagram auto-posting"):
  * Instagram PROFESSIONAL account (Business or Creator)
  * A Meta developer app with the "Instagram API with Instagram Login" product
  * INSTAGRAM_ACCESS_TOKEN + INSTAGRAM_USER_ID in .env  (generate in the app dashboard, or log in
    through http://localhost:5000/instagram/login)
Reels are published from a PUBLIC video URL (Meta downloads the file), which
instagram_publisher.py provides with a temporary Cloudflare tunnel.
Used by: dashboard_server.py (login/callback), instagram_publisher.py (publishing)
"""

from __future__ import annotations

import os
import secrets
import time
from datetime import datetime
from urllib.parse import quote

import requests
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(HERE, ".env")
load_dotenv(ENV_PATH)

AUTH_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH_URL = "https://graph.instagram.com"
API_VERSION = os.getenv("INSTAGRAM_API_VERSION", "v27.0")
SCOPES = "instagram_business_basic,instagram_business_content_publish"

_pending_states: dict[str, float] = {}      # OAuth CSRF protection: state -> issued time


def _api(path: str) -> str:
    return f"{GRAPH_URL}/{API_VERSION}/{path.lstrip('/')}"


def redirect_uri() -> str:
    return os.getenv("INSTAGRAM_REDIRECT_URI", "http://localhost:5000/instagram/callback")


def login_url() -> str:
    state = secrets.token_urlsafe(24)
    _pending_states[state] = time.time()
    params = {
        "client_id": os.getenv("INSTAGRAM_APP_ID", ""),
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": SCOPES,
        "state": state,
    }
    return f"{AUTH_URL}?" + "&".join(f"{key}={quote(value)}" for key, value in params.items())


def check_state(state: str) -> bool:
    """True only for a state this server issued in the last 15 minutes (single use)."""
    issued = _pending_states.pop(state or "", None)
    return issued is not None and time.time() - issued < 900


def exchange_code(code: str) -> dict:
    response = requests.post(TOKEN_URL, data={
        "client_id": os.getenv("INSTAGRAM_APP_ID", ""),
        "client_secret": os.getenv("INSTAGRAM_APP_SECRET", ""),
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri(),
        "code": code,
    }, timeout=30)
    response.raise_for_status()
    short_lived = response.json()
    token = short_lived.get("access_token")
    if not token:
        raise RuntimeError("Instagram did not return an access token")

    long_response = requests.get(f"{GRAPH_URL}/access_token", params={
        "grant_type": "ig_exchange_token",
        "client_secret": os.getenv("INSTAGRAM_APP_SECRET", ""),
        "access_token": token,
    }, timeout=30)
    long_response.raise_for_status()
    long_lived = long_response.json()
    long_lived["user_id"] = short_lived.get("user_id") or long_lived.get("user_id")
    return long_lived


def update_env(values: dict, path: str = ENV_PATH) -> None:
    """Set KEY=value lines in .env IN PLACE: comments, order and other keys are kept
    (the old callback rewrote the file and dropped comments and duplicate keys)."""
    lines = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as file:
            lines = file.read().split("\n")
    remaining = dict(values)
    for index, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in remaining and not line.lstrip().startswith("#"):
            lines[index] = f"{key}={remaining.pop(key)}"
    while lines and lines[-1] == "":
        lines.pop()
    lines += [f"{key}={value}" for key, value in remaining.items()]
    with open(path, "w", encoding="utf-8") as file:
        file.write("\n".join(lines) + "\n")
    os.environ.update({key: str(value) for key, value in values.items()})


def save_tokens(token_data: dict) -> None:
    update_env({
        "INSTAGRAM_ACCESS_TOKEN": token_data.get("access_token", ""),
        "INSTAGRAM_USER_ID": str(token_data.get("user_id", "") or os.getenv("INSTAGRAM_USER_ID", "")),
        "INSTAGRAM_TOKEN_SAVED_AT": datetime.now().date().isoformat(),
    })


def refresh_token_if_needed(max_age_days: int = 45) -> bool:
    """Long-lived tokens last 60 days; refresh after `max_age_days` so automation never stops."""
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
    if not token:
        return False
    saved = os.getenv("INSTAGRAM_TOKEN_SAVED_AT", "")
    try:
        age = (datetime.now().date() - datetime.fromisoformat(saved).date()).days if saved else max_age_days
    except ValueError:
        age = max_age_days
    if age < max_age_days:
        return True
    response = requests.get(f"{GRAPH_URL}/refresh_access_token",
                            params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30)
    if response.status_code != 200:
        print(f"[INSTAGRAM] Token refresh failed ({response.status_code}): {response.text[:200]}")
        return False
    save_tokens({"access_token": response.json().get("access_token", token)})
    print("[INSTAGRAM] Access token refreshed (valid for another 60 days)")
    return True


class InstagramGraphUploader:
    def __init__(self):
        self.access_token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
        self.user_id = os.getenv("INSTAGRAM_USER_ID", "")

    @property
    def ready(self) -> bool:
        return bool(self.access_token and self.user_id)

    def account(self) -> dict:
        response = requests.get(_api("me"), params={"fields": "user_id,username,account_type",
                                                    "access_token": self.access_token}, timeout=30)
        response.raise_for_status()
        return response.json()

    def posts_left_today(self) -> int | None:
        try:
            response = requests.get(_api(f"{self.user_id}/content_publishing_limit"),
                                    params={"fields": "quota_usage,config", "access_token": self.access_token},
                                    timeout=30)
            data = (response.json().get("data") or [{}])[0]
            total = int((data.get("config") or {}).get("quota_total", 100))
            return total - int(data.get("quota_usage", 0))
        except Exception:
            return None

    def publish_reel(self, video_url: str, caption: str = "", share_to_feed: bool = True,
                     wait_seconds: int = 600) -> str:
        """Create a Reels container from a PUBLIC url, wait for processing, publish. Returns media id."""
        if not self.ready:
            raise RuntimeError("Set INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID in .env")
        create = requests.post(_api(f"{self.user_id}/media"), data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2200],
            "share_to_feed": "true" if share_to_feed else "false",
            "access_token": self.access_token,
        }, timeout=60)
        if create.status_code != 200:
            raise RuntimeError(f"Container creation failed ({create.status_code}): {create.text[:300]}")
        container_id = create.json().get("id")
        if not container_id:
            raise RuntimeError("Instagram did not return a Reel container ID")

        deadline = time.time() + wait_seconds
        while True:
            status = requests.get(_api(container_id), params={
                "fields": "status_code,status", "access_token": self.access_token}, timeout=30).json()
            code = status.get("status_code")
            if code == "FINISHED":
                break
            if code in {"ERROR", "EXPIRED"}:
                raise RuntimeError(f"Instagram Reel processing failed: {status.get('status', code)}")
            if time.time() > deadline:
                raise TimeoutError("Instagram Reel processing timed out")
            time.sleep(10)

        publish = requests.post(_api(f"{self.user_id}/media_publish"), data={
            "creation_id": container_id, "access_token": self.access_token}, timeout=60)
        if publish.status_code != 200:
            raise RuntimeError(f"Publish failed ({publish.status_code}): {publish.text[:300]}")
        media_id = publish.json().get("id", "")
        print(f"[INSTAGRAM GRAPH] Reel published: {media_id}")
        return media_id
