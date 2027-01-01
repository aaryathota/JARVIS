"""
Event Summary Module - Track and summarize events while away
"""

import json
import os
from datetime import datetime, timedelta

EVENTS_LOG_FILE = "events_log.json"

class EventTracker:
    def __init__(self):
        self.events = self.load_events()
    
    def load_events(self):
        """Load event log from file"""
        if os.path.exists(EVENTS_LOG_FILE):
            try:
                with open(EVENTS_LOG_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def save_events(self):
        """Save events to file"""
        try:
            with open(EVENTS_LOG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.events, f, indent=2)
            return True
        except Exception as e:
            print(f"[EVENTS ERROR] Failed to save: {e}")
            return False
    
    def add_event(self, event_type, title, details=""):
        """Add an event to the log"""
        event = {
            'type': event_type,  # email, reminder, alert, task, system, etc.
            'title': title,
            'details': details,
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'read': False
        }
        
        self.events.append(event)
        self.save_events()
        return event
    
    def get_events_since(self, minutes=30):
        """Get events from the last N minutes"""
        cutoff_time = datetime.now() - timedelta(minutes=minutes)
        cutoff_str = cutoff_time.strftime('%Y-%m-%d %H:%M:%S')
        
        recent_events = []
        for event in self.events:
            event_time = event.get('timestamp', '')
            if event_time >= cutoff_str:
                recent_events.append(event)
        
        return recent_events

    def summarize_events(self, minutes=None, speak_function=None):
        """Summarize recent events"""
        if minutes is None:
            # Get events since last summary or last hour
            recent_events = self.get_events_since(60)
        else:
            recent_events = self.get_events_since(minutes)
        
        if not recent_events:
            msg = "You don't have any recent events"
            if speak_function:
                speak_function(msg)
            return msg
        
        # Group events by type
        grouped = {}
        for event in recent_events:
            event_type = event.get('type', 'other')
            if event_type not in grouped:
                grouped[event_type] = []
            grouped[event_type].append(event)
        
        # Build summary
        summary = f"\n📊 SUMMARY - Events from the last {minutes or 60} minutes\n"
        summary += "="*60 + "\n"
        
        for event_type, events in grouped.items():
            summary += f"\n📌 {event_type.upper()} ({len(events)})\n"
            for event in events:
                summary += f"  • {event['title']}\n"
                if event.get('details'):
                    summary += f"    {event['details']}\n"
        
        summary += "\n" + "="*60 + "\n"
        
        # Speak summary
        if speak_function:
            spoken_summary = f"Here's what happened: "
            
            for event_type, events in grouped.items():
                spoken_summary += f"{len(events)} {event_type}. "
                for event in events[:2]:  # Only speak first 2 of each type
                    spoken_summary += f"{event['title']}. "
            
            speak_function(spoken_summary)
        
        print(summary)
        return summary


# Global instance
event_tracker = EventTracker()

# Helper functions for integration with main.py


def log_system_event(title, details=""):
    """Log a system event"""
    event_tracker.add_event('system', title, details)


def log_alert_event(title, details=""):
    """Log an alert event"""
    event_tracker.add_event('alert', title, details)
