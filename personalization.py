"""
PERSONALIZATION ENGINE
Uses ML learning data to personalize responses and interactions
Makes the assistant feel like it truly knows the user
"""

from ml_learner import learner
import random

class PersonalizationEngine:
    """
    Takes learned data and personalizes:
    - Greetings
    - Response formats
    - Conversation tone
    - Suggestions
    - App/website recommendations
    """
    
    def __init__(self):
        self.learner = learner
    
    def personalize_greeting(self):
        """Get personalized greeting based on learned profile"""
        return self.learner.get_smart_greeting()

    def get_personality_summary(self):
        """Get text summary of learned personality"""
        profile = self.learner.get_personality_profile()
        return profile.get("personality_summary", "Getting to know you...")

    def speak_like_knows_them(self, message, context_type="generic"):
        """Add personality to spoken message"""
        profile = self.learner.get_personality_profile()
        traits = profile.get("primary_traits", [])
        
        personalization_map = {
            "communicative": [
                "I know you love staying connected, so ",
                "Since you're always in touch, ",
                "I remember you prefer quick communication, "
            ],
            "curious": [
                "I found something interesting for you: ",
                "Based on your curiosity, ",
                "I know you'd be interested in this: "
            ],
            "creative": [
                "I know you'll love this creative approach: ",
                "Based on your creative style, ",
                "I found something inspiring for you: "
            ],
            "organized": [
                "I've organized this for you: ",
                "Based on your preference for structure, ",
                "I know you like things organized, so "
            ],
            "relaxed": [
                "No rush, but here's something relaxing: ",
                "I know you prefer taking it easy, ",
                "Here's something chill for you: "
            ]
        }
        
        for trait in traits:
            if trait in personalization_map:
                prefix = random.choice(personalization_map[trait])
                return prefix + message
        
        return message


# Create global personalization instance
personalizer = PersonalizationEngine()
