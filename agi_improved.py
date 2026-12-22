"""
AGI Improved Module - Restored
Advanced location and navigation services
"""

import webbrowser
import json

from geolocation import format_location_string, get_user_location

CURRENT_LOCATION = get_user_location()      # Mumbai, Maharashtra (settings.json)


def get_current_location():
    """'Mumbai, India'"""
    return format_location_string(CURRENT_LOCATION)

def find_restaurants(location="", cuisine="", num_results=5):
    """Find restaurants based on location and cuisine"""
    try:
        location = format_location_string(location or CURRENT_LOCATION)
        
        # Open Google Maps search for restaurants
        search_query = f"{cuisine} restaurants in {location}" if cuisine else f"restaurants in {location}"
        url = f"https://www.google.com/maps/search/{search_query.replace(' ', '+')}"
        
        print(f"[RESTAURANTS] Opening: {url}")
        webbrowser.open(url)
        
        return {
            'location': location,
            'cuisine': cuisine,
            'results_url': url,
            'num_results': num_results
        }
    
    except Exception as e:
        print(f"[RESTAURANTS ERROR] {e}")
        return None

def open_restaurants_in_browser(location="", cuisine=""):
    """Open restaurant search in browser"""
    return find_restaurants(location, cuisine)

def get_directions(destination, origin=""):
    """Open directions in Google Maps (server.py uses this; voice uses navigation.directions)"""
    from navigation import expand, maps_url
    url = maps_url(expand(destination), expand(origin) if origin else "")
    webbrowser.open(url)
    return {"origin": origin, "destination": destination, "directions_url": url}

def open_google_earth():
    """Open Google Earth"""
    try:
        print("[EARTH] Opening Google Earth...")
        url = f"https://earth.google.com/web/"
        webbrowser.open(url)
        return True
    
    except Exception as e:
        print(f"[EARTH ERROR] {e}")
        return False

def get_location_recommendations(location=""):
    """Get recommendations for a location"""
    try:
        if not location:
            location = get_current_location()
        
        print(f"[RECOMMENDATIONS] Getting recommendations for {location}...")
        url = f"https://www.google.com/maps/search/things+to+do+in+{location.replace(' ', '+')}"
        
        webbrowser.open(url)
        return url
    
    except Exception as e:
        print(f"[RECOMMENDATIONS ERROR] {e}")
        return None

def navigate_to_location(location):
    """Navigate to a specific location"""
    try:
        print(f"[NAV] Navigating to {location}...")
        url = f"https://www.google.com/maps/search/{location.replace(' ', '+')}"
        webbrowser.open(url)
        return True
    
    except Exception as e:
        print(f"[NAV ERROR] {e}")
        return False

def search_nearby(search_term=""):
    """Search for nearby places"""
    try:
        location = get_current_location()
        print(f"[NEARBY] Searching for {search_term} near {location}...")
        
        url = f"https://www.google.com/maps/search/{search_term.replace(' ', '+')}+near+{location.replace(' ', '+')}"
        webbrowser.open(url)
        return url
    
    except Exception as e:
        print(f"[NEARBY ERROR] {e}")
        return None
