"""
Geolocation and Time Module - your location (settings.json) and current time
"""

import json
import os
from datetime import datetime
import pytz

# Mumbai unless settings.json "location" says otherwise. Internet lookups are not used: they were
# slow at startup, often failed, and placed you wherever your provider or VPN is.
_MUMBAI = {"city": "Mumbai", "state": "Maharashtra", "country": "India", "country_code": "IN",
           "latitude": 19.0760, "longitude": 72.8777, "timezone": "Asia/Kolkata"}


def get_user_location():
    """Your configured home city"""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json"), encoding="utf-8") as f:
            return {**_MUMBAI, **json.load(f).get("location", {})}
    except Exception:
        return dict(_MUMBAI)


TIMEZONE = get_user_location()["timezone"]


def get_current_time():
    """Get current time formatted nicely"""
    try:
        now = datetime.now(pytz.timezone(TIMEZONE))
        return {
            "time": now.strftime("%I:%M %p"),  # 02:30 PM format
            "date": now.strftime("%A, %B %d, %Y"),  # Monday, April 14, 2026
            "hour": now.hour,
            "minute": now.minute,
            "timestamp": now.isoformat(),
            "year": now.year,
            "month": now.month,
            "day": now.day,
        }
    except Exception as e:
        print(f"[TIME] Error: {e}")
        return {}


def get_time_in_timezone(timezone_str):
    """Get current time in specific timezone"""
    try:
        tz = pytz.timezone(timezone_str)
        now = datetime.now(tz)
        return {
            "time": now.strftime("%I:%M %p"),
            "date": now.strftime("%A, %B %d, %Y"),
            "timezone": timezone_str,
        }
    except Exception as e:
        print(f"[TIMEZONE] Error: {e}")
        return get_current_time()


def format_location_string(location_dict):
    """Format location dictionary to string"""
    if isinstance(location_dict, dict):
        return f"{location_dict.get('city', 'Unknown')}, {location_dict.get('country', 'Unknown')}"
    return str(location_dict)


if __name__ == "__main__":
    print("Testing geolocation and time module:\n")
    
    location = get_user_location()
    print(f"Location: {format_location_string(location)}")
    
    time_info = get_current_time()
    print(f"Time: {time_info.get('time')}")
    print(f"Date: {time_info.get('date')}")
