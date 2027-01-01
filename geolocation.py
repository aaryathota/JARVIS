"""
Your location (settings.json)
"""

import json
import os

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


def format_location_string(location_dict):
    """Format location dictionary to string"""
    if isinstance(location_dict, dict):
        return f"{location_dict.get('city', 'Unknown')}, {location_dict.get('country', 'Unknown')}"
    return str(location_dict)
