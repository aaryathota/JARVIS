"""
JARVIS Dictation & Smart Message Handling
Automatic notepad dictation for large messages
"""

import subprocess
import time
import threading

def open_notepad_for_dictation(text, title="JARVIS Message"):
    """
    Open notepad with text content for large messages
    Runs in background so voice assistant keeps responding
    """
    try:
        # Create a temporary text file
        temp_file = f"jarvis_dictation_{int(time.time())}.txt"
        
        # Write content to file
        with open(temp_file, 'w', encoding='utf-8') as f:
            f.write(f"[{title}]\n")
            f.write("="*60 + "\n\n")
            f.write(text)
            f.write("\n\n" + "="*60)
            f.write(f"\n[Generated at: {time.strftime('%Y-%m-%d %H:%M:%S')}]")
        
        # Open in Notepad in separate thread (non-blocking)
        def open_file():
            try:
                subprocess.Popen(['notepad.exe', temp_file])
            except:
                pass
        
        thread = threading.Thread(target=open_file, daemon=True)
        thread.start()
        
        return True
    except Exception as e:
        print(f"[NOTEPAD ERROR] {e}")
        return False

def should_open_notepad(text):
    """
    Determine if response is large enough to warrant notepad
    Threshold: more than 4000 characters
    """
    if not text:
        return False
    
    if len(text) > 4000:
        return True
    
    return False


def extract_context_from_sentence(text, feature_type):
    """
    Extract relevant context/parameters from natural sentence
    Different extraction for each feature type
    """
    text_lower = text.lower()
    context = {}
    
    if feature_type == 'todo':
        # Extract task and priority
        task = text.lower().replace('add', '').replace('task', '').replace('todo', '').strip()
        context['task'] = task
        context['priority'] = 'high' if 'urgent' in text_lower or 'important' in text_lower else 'normal'
    
    elif feature_type == 'expense':
        # Extract amount and category
        import re
        amounts = re.findall(r'\d+\.?\d*', text)
        context['amount'] = amounts[0] if amounts else '0'
        
        categories = ['food', 'transport', 'entertainment', 'shopping', 'utility', 'health']
        for cat in categories:
            if cat in text_lower:
                context['category'] = cat
                break
        
        context['description'] = text.lower().replace('spent', '').replace('spend', '').strip()
    
    return context

def is_conversational_response(message):
    """
    Detect if response is conversational (should NOT open notepad)
    vs informational (might need notepad)
    """
    conversational_indicators = [
        'i\'m', 'i am', 'you\'re', 'that\'s', 'here\'s',
        'let me', 'sure', 'okay', 'got it', 'done',
        'ok', 'yes', 'no', 'thanks', 'hello'
    ]
    
    message_lower = message.lower()[:50]  # Check first 50 chars
    
    for indicator in conversational_indicators:
        if indicator in message_lower:
            return True
    
    return False
