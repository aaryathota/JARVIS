"""
Context Router Module - Restored
Routes user requests to appropriate handlers based on context
"""

def is_youtube_request(command):
    """Check if command is explicitly asking for YouTube"""
    youtube_keywords = ['youtube', 'ytube', 'yt channel', 'video channel', 'youtube video']
    cmd_lower = command.lower()
    return any(keyword in cmd_lower for keyword in youtube_keywords)

def get_youtube_alternative(search_query):
    """Get alternative search engine result if YouTube isn't explicitly requested"""
    alternatives = {
        'learn': 'https://www.khanacademy.org/search?q=',
        'news': 'https://news.google.com/search?q=',
        'research': 'https://scholar.google.com/scholar?q=',
    }
    
    for key, url in alternatives.items():
        if key in search_query.lower():
            return url + search_query.replace(' ', '+')
    
    # Default to Google
    return f"https://www.google.com/search?q={search_query.replace(' ', '+')}"
