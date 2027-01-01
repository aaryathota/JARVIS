"""Your location, and finding restaurants near it"""

import webbrowser

from geolocation import format_location_string, get_user_location

CURRENT_LOCATION = get_user_location()      # Mumbai, Maharashtra (settings.json)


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
