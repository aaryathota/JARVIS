"""
Conversation Memory Module
Tracks conversation context and topics for intelligent context-aware responses
"""

import json
import os
import threading
from datetime import datetime

CONV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "conversation_history.json")
MAX_HISTORY = 20  # Keep last 20 exchanges

class ConversationMemory:
    def __init__(self):
        self.history = self.load_history()
        self.saving = threading.Lock()          # several commands can finish at the same moment
    
    def load_history(self):
        """Load conversation history from file"""
        try:
            if os.path.exists(CONV_FILE):
                with open(CONV_FILE, 'r') as f:
                    return json.load(f)
        except:
            pass
        return []
    
    def save_history(self):
        """Save conversation history to file"""
        try:
            # Keep only last MAX_HISTORY exchanges
            history_to_save = self.history[-MAX_HISTORY:]
            with open(CONV_FILE, 'w') as f:
                json.dump(history_to_save, f, indent=2)
        except Exception as e:
            print(f"[MEMORY] Error saving history: {e}")
    
    def add_exchange(self, user_input, ai_response, topic=None):
        """Add a user-AI exchange to history"""
        exchange = {
            "timestamp": datetime.now().isoformat(),
            "user": user_input,
            "response": ai_response,
            "topic": topic
        }
        with self.saving:
            self.history.append(exchange)
            self.save_history()
        
    def get_last_topic(self):
        """Get the most recently discussed topic"""
        if not self.history:
            return None
        
        # Look backwards through history for last non-None topic
        for exchange in reversed(self.history):
            if exchange.get("topic"):
                return exchange["topic"]
        return None

    def get_related_exchanges(self, topic, limit=5):
        """Get recent exchanges about a specific topic"""
        related = [ex for ex in self.history if ex.get("topic") == topic]
        return related[-limit:]
    
    def build_context_prompt(self, current_query, topic=None):
        """Build a context-aware prompt for Groq AI"""
        if not topic:
            topic = self.get_last_topic()
        
        context_info = ""
        
        if topic:
            context_info += f"Current topic being discussed: {topic}\n"
            context_info += "Recent conversation context:\n"
            
            related = self.get_related_exchanges(topic, limit=3)
            for exchange in related:
                context_info += f"- User: {exchange['user']}\n"
                context_info += f"  Assistant: {exchange['response'][:100]}...\n"
        
        # Always include the latest three exchanges so references like "that"
        # and "what I said earlier" work even when topic extraction is vague.
        if self.history:
            context_info += "\nLast three exchanges (use only when relevant):\n"
            for exchange in self.history[-3:]:
                context_info += f"- User: {exchange.get('user', '')[:300]}\n"
                context_info += f"  Assistant: {exchange.get('response', '')[:600]}\n"
        
        return context_info
    
    def extract_topic(self, query):
        """Extract or identify topic from query"""
        query_lower = query.lower()
        
        # Keywords to identify topics
        topic_keywords = {
            'fc26': ['fc 26', 'fc26', 'fifa'],
            'game': ['game', 'play', 'gaming'],
            'movie': ['movie', 'film', 'watch'],
            'tech': ['tech', 'computer', 'phone', 'gadget'],
            'money': ['buy', 'cost', 'price', 'expensive', 'afford'],
            'health': ['health', 'exercise', 'diet', 'sick'],
            'work': ['job', 'work', 'career', 'boss'],
            'relationship': ['friend', 'girlfriend', 'boyfriend', 'family'],
        }
        
        for topic, keywords in topic_keywords.items():
            if any(kw in query_lower for kw in keywords):
                return topic
        
        # If can't identify, try to extract key noun-like words
        words = query_lower.split()
        if len(words) > 2:
            # Return first significant word as topic
            stop_words = {'should', 'i', 'do', 'what', 'how', 'why', 'is', 'are', 'the', 'a', 'an', 'or', 'and'}
            for word in words:
                if word not in stop_words and len(word) > 3:
                    return word
        
        return "general"


def just_said(count=3, minutes=30):
    """The last few exchanges, if they were a moment ago: what "it" and "that" mean"""
    now, lines = datetime.now(), []
    for ex in get_memory().history[-count:]:
        try:
            old = (now - datetime.fromisoformat(ex.get("timestamp", ""))).total_seconds() > minutes * 60
        except ValueError:
            old = True
        if not old:
            lines.append(f"User: {ex.get('user', '')[:140]}\nJARVIS: {ex.get('response', '')[:200]}")
    return "JUST SAID:\n" + "\n".join(lines) + "\n" if lines else ""


# Global instance
_conv_memory = None

def get_memory():
    """Get or create conversation memory instance"""
    global _conv_memory
    if _conv_memory is None:
        _conv_memory = ConversationMemory()
    return _conv_memory

def add_to_memory(user_input, ai_response):
    """Add exchange to memory"""
    memory = get_memory()
    topic = memory.extract_topic(user_input)
    memory.add_exchange(user_input, ai_response, topic)

def get_context_for_query(query):
    """Get context for a query"""
    memory = get_memory()
    topic = memory.extract_topic(query)
    try:
        import long_memory
        facts = long_memory.context(query)
    except Exception as e:
        print(f"[MEMORY] Long-term memory skipped: {type(e).__name__}")
        facts = ""
    return facts + memory.build_context_prompt(query, topic)
