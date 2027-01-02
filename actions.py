import os
import re
from datetime import datetime
import smtplib
import requests
import spotipy
from spotipy.oauth2 import SpotifyOAuth

from email.mime.application import MIMEApplication
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from config import (
    EMAIL_SENDER,
    EMAIL_PASSWORD,
    SPOTIFY_CLIENT_ID,
    SPOTIFY_CLIENT_SECRET,
    SPOTIFY_REDIRECT_URI,
)

# -----------------------
# Weather FUNCTION
# -----------------------
# Open-Meteo's weather codes, in words
WEATHER_CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "raining", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snowing", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers",
    95: "a thunderstorm", 96: "a thunderstorm with hail", 99: "a thunderstorm with heavy hail",
}

def headlines(topic="", count=4):
    """[{title, url}] - the newest headlines from Google News"""
    import xml.etree.ElementTree as ET
    general = topic.lower().strip() in ("", "general", "today", "latest", "the news")
    feed = requests.get("https://news.google.com/rss" + ("" if general else "/search"), timeout=8,
                        params={"hl": "en-IN", "gl": "IN", "ceid": "IN:en", **({} if general else {"q": topic})})
    feed.raise_for_status()
    found = [(item.findtext("title") or "", item.findtext("link") or "") for item in ET.fromstring(feed.content).iter("item")]
    return [{"title": title.rsplit(" - ", 1)[0], "url": url} for title, url in found if title][:count]


def days_ahead(command):
    """"weather tomorrow" -> 1, "on friday" -> the days until then, otherwise 0"""
    if "day after tomorrow" in command:
        return 2
    if "tomorrow" in command:
        return 1
    days = "monday tuesday wednesday thursday friday saturday sunday".split()
    day = next((n for n, name in enumerate(days) if re.search(rf"\b{name}\b", command)), None)
    return 0 if day is None else (day - datetime.now().weekday()) % 7


def get_weather(location="", days=0):
    """The weather now, or the forecast that many days ahead, from Open-Meteo (free, no API key)"""
    if not location or location == "current":
        from geolocation import get_user_location
        location = get_user_location()["city"]

    print(f"[WEATHER] Fetching weather for: {location}")

    try:
        found = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": location.split(",")[0].strip(), "count": 1}, timeout=5)
        found.raise_for_status()
        places = found.json().get("results")
        if not places:
            print(f"[WEATHER] No place found called {location}")
            return f"I couldn't find a place called {location}"
        place = places[0]

        response = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code", "timezone": "auto"}, timeout=5)
        response.raise_for_status()
        now = response.json()["current"]

        where = ", ".join(x for x in (place["name"], place.get("country")) if x)
        if days:
            ahead = response.json()["daily"]
            sky, rain = WEATHER_CODES.get(ahead["weather_code"][days]), ahead["precipitation_probability_max"][days]
            when = "tomorrow" if days == 1 else "on " + datetime.fromisoformat(ahead["time"][days]).strftime("%A")
            return (f"In {where} {when}: {round(ahead['temperature_2m_min'][days])} to {round(ahead['temperature_2m_max'][days])} degrees Celsius"
                    f"{' and ' + sky if sky else ''}." + (f" The chance of rain is {rain} percent." if rain is not None else ""))
        condition = WEATHER_CODES.get(now["weather_code"])
        weather_desc = (f"In {where}: It's currently {round(now['temperature_2m'])} degrees Celsius"
                        f"{' and ' + condition if condition else ''}. "
                        f"Humidity is {now['relative_humidity_2m']} percent with winds at "
                        f"{round(now['wind_speed_10m'])} kilometers per hour.")
        print(f"[WEATHER] [OK] Got weather: {weather_desc}")
        return weather_desc
    except Exception as e:
        print(f"[WEATHER ERROR] {e}")
        return f"I couldn't get the weather for {location} just now. Try again in a minute."

# -----------------------
# EMAIL
# -----------------------
def send_email_direct(to_email, subject, body, path=""):
    """Sends it, with a file if there is one. Returns what went wrong, in words, or ''."""
    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_SENDER
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))
        if path:
            if os.path.getsize(path) > 18_000_000:            # Gmail takes 25 MB, and sending makes a file a third bigger
                return "The file is too big for an email. Gmail takes about 18 megabytes."
            with open(path, "rb") as f:
                part = MIMEApplication(f.read())
            part.add_header("Content-Disposition", "attachment", filename=os.path.basename(path))
            msg.attach(part)
        
        # Use Gmail SMTP
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60)
        server.login(EMAIL_SENDER, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        
        print("[EMAIL] Sent")
        return ""
    except smtplib.SMTPAuthenticationError:
        return "Gmail refused the password in your settings. It needs an app password."
    except smtplib.SMTPRecipientsRefused:
        return "Gmail says that address doesn't work."
    except Exception as e:
        print(f"[EMAIL ERROR] {type(e).__name__}: {str(e)[:100]}")
        return "I couldn't reach Gmail. Check your internet connection." if isinstance(e, OSError) else f"Gmail said: {type(e).__name__}."


# -----------------------
# YOUTUBE CLIPS
# -----------------------
def create_youtube_shorts(video_url, num_clips=2, privacy_status="public", video_format=None, clip_duration=None,
                          video_minutes=None):
    """Create and upload YouTube Shorts (default) or proper horizontal videos from any YouTube video.
    video_format: "short" | "video" | None (None = settings.json "upload_format")"""
    try:
        from clip_automation import create_and_upload_clips_from_video
        from utils import speak
        from video_format import resolve, spec as format_spec

        fmt = resolve(video_format)
        fspec = format_spec(fmt, video_minutes)
        
        print(f"[SHORTS] Starting {fspec['label']} creation...")
        speak(f"Creating {num_clips} {fspec['label']} from the video. This may take a few minutes.")
        
        results = create_and_upload_clips_from_video(
            video_url=video_url,
            num_clips=num_clips,
            clip_duration=clip_duration or fspec["clip_seconds"],
            privacy_status=privacy_status,
            wait_between_uploads=60,  # Wait 60 seconds between uploads to avoid quota issues
            video_format=fmt,
            video_minutes=video_minutes
        )
        
        if results:
            speak(f"Successfully created and uploaded {len(results)} {fspec['label']}!")
            print(f"[SHORTS] Uploaded {len(results)} {fspec['label']}: {results}")
            return results
        else:
            speak("Failed to create YouTube Shorts. Check the video URL and try again.")
            return None
    
    except Exception as e:
        print(f"[SHORTS ERROR] {str(e)}")
        speak(f"Error creating Shorts: {str(e)}")
        return None


# -----------------------
# SPOTIFY
# -----------------------
def get_spotify_client():
    try:
        client = spotipy.Spotify(auth_manager=SpotifyOAuth(
            client_id=SPOTIFY_CLIENT_ID,
            client_secret=SPOTIFY_CLIENT_SECRET,
            redirect_uri=SPOTIFY_REDIRECT_URI,
            scope="user-modify-playback-state user-read-playback-state",
            cache_path=".spotifycache",
            show_dialog=False
        ))
        return client
    except Exception as e:
        print(f"[SPOTIFY AUTH ERROR] {e}")
        return None

def play_spotify(song):
    try:
        if not song or song.strip() == "":
            print("[SPOTIFY] Empty song query")
            return False
        
        print(f"[SPOTIFY] Searching for: {song}")
        
        sp = get_spotify_client()
        if not sp:
            print("[SPOTIFY] Failed to authenticate with Spotify")
            return False

        # Search for the song
        try:
            results = sp.search(q=song, type="track", limit=1)
        except Exception as search_err:
            print(f"[SPOTIFY SEARCH ERROR] {search_err}")
            return False

        if not results.get("tracks", {}).get("items"):
            print(f"[SPOTIFY] No tracks found for: {song}")
            return False

        track = results["tracks"]["items"][0]
        uri = track["uri"]
        track_name = track.get("name", "Unknown")
        print(f"[SPOTIFY] Found track: {track_name}")

        # Check for active devices
        try:
            devices = sp.devices()
        except Exception as device_err:
            print(f"[SPOTIFY DEVICES ERROR] {device_err}")
            return False

        if not devices.get("devices"):
            print("[SPOTIFY] ⚠️  NO ACTIVE SPOTIFY DEVICE!")
            print("[SPOTIFY] Make sure Spotify app is open and running")
            print("[SPOTIFY] After opening Spotify, try again")
            return False

        device_id = devices["devices"][0]["id"]
        device_name = devices["devices"][0].get("name", "Unknown Device")
        print(f"[SPOTIFY] Using device: {device_name}")

        # Start playback
        try:
            sp.start_playback(device_id=device_id, uris=[uri])
            print(f"[SPOTIFY] [OK] Now playing: {track_name}")
            return True
        except Exception as playback_err:
            print(f"[SPOTIFY PLAYBACK ERROR] {playback_err}")
            return False

    except Exception as e:
        print(f"[SPOTIFY ERROR] {type(e).__name__}: {e}")
        return False
