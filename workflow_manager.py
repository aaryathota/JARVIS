"""
Workflow Manager - Save and execute command chains
"""

import json
import os
import re
from datetime import datetime

WORKFLOWS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workflows.json")

# Ready to use. Each line is something you could say yourself.
READY_MADE = {name: {"description": what, "commands": commands, "created": "ready-made", "executions": 0} for name, what, commands in (
    ("morning_routine", "Your day, then the news", ["brief me", "tell me the news"]),
    ("study_session", "Calm music on YouTube and 50 quiet minutes", ["play lofi study music on youtube", "focus for 50 minutes on studying"]),
    ("coding_session", "VS Code, GitHub and 50 quiet minutes", ["open vs code", "open github", "focus for 50 minutes on coding"]),
    ("channel_check", "How today's Short is doing, and YouTube Studio", ["how is today's short", "open youtube studio"]),
    ("client_work", "Mail, calendar and your list for freelance work", ["check my emails", "what's on my calendar", "show my tasks"]),
    ("take_a_break", "A joke, and a reminder to come back", ["tell me a joke", "remind me in 10 minutes to get back to work"]),
    ("wind_down", "What's left and what's next, then quiet", ["show my tasks", "what's on my calendar", "do not disturb"]),
)}

class WorkflowManager:
    def __init__(self):
        self.workflows = self.load_workflows()
    
    def load_workflows(self):
        """The ready-made ones with your own on top; one you deleted is kept as null, so it stays away"""
        try:
            with open(WORKFLOWS_FILE, encoding="utf-8") as f:
                yours = json.load(f)
        except (OSError, ValueError):
            yours = {}
        return {name: dict(w) for name, w in {**READY_MADE, **yours}.items() if w}

    def save_workflows(self):
        """Save workflows to file"""
        try:
            with open(WORKFLOWS_FILE, 'w', encoding='utf-8') as f:
                json.dump({**{name: None for name in READY_MADE if name not in self.workflows}, **self.workflows}, f, indent=2)
            return True
        except Exception as e:
            print(f"[WORKFLOW ERROR] Failed to save: {e}")
            return False
    
    def create_workflow(self, name, commands, description=""):
        """Create a new workflow"""
        if name.lower() in [w.lower() for w in self.workflows.keys()]:
            return False, "Workflow already exists"
        
        self.workflows[name] = {
            'description': description,
            'commands': commands,
            'created': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'executions': 0
        }
        
        self.save_workflows()
        return True, f"Workflow '{name}' created with {len(commands)} commands"

    def list_workflows(self):
        """List all workflows"""
        if not self.workflows:
            return "No workflows created yet"
        
        output = "\n📋 YOUR WORKFLOWS:\n"
        for name, workflow in self.workflows.items():
            output += f"\n  • {name}\n"
            if workflow.get('description'):
                output += f"    Description: {workflow['description']}\n"
            output += f"    Commands: {len(workflow['commands'])}\n"
            output += f"    Run: {workflow['executions']} times\n"
        
        return output
    
    def execute_workflow(self, name, executor_function):
        """Execute a workflow (executor_function should be from main.py)"""
        if name not in self.workflows:
            return False, "Workflow not found"
        
        workflow = self.workflows[name]
        commands = workflow['commands']
        
        print(f"\n🚀 EXECUTING WORKFLOW: {name}")
        print(f"Commands to execute: {len(commands)}")
        print("="*60)
        
        results = []
        for i, command in enumerate(commands, 1):
            print(f"\n[{i}/{len(commands)}] Executing: {command}")
            try:
                # Execute command through the executor
                result = executor_function(command)
                results.append(result)
                print(f"✅ Completed: {command}")
            except Exception as e:
                print(f"❌ Failed: {command} - {e}")
                results.append(f"Failed: {e}")
        
        # Update execution count
        self.workflows[name]['executions'] = workflow.get('executions', 0) + 1
        self.save_workflows()
        
        print("\n" + "="*60)
        print(f"✅ Workflow '{name}' completed!")
        
        return True, results

    def find(self, command):
        """The workflow a command names ("run my morning routine", "wind down"), or None"""
        said = re.sub(r"[^a-z0-9 ]", "", command.lower().replace("_", " ").replace("-", " "))
        said = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|can you|could you|lets|time for|its time for) )+", "", re.sub(r"\s+", " ", said).strip())
        for name in self.workflows:
            spoken = re.escape(name.lower().replace("_", " "))
            if re.fullmatch(rf"(?:(?:run|start|do|begin|launch|execute|play) )?(?:my |the |a )?{spoken}(?P<word> workflow| routine)?(?: (?:please|now))?", said):
                if name.endswith("mode") and "workflow" not in said:
                    continue                                 # "work mode" is one of his modes
                return name
        return None


workflow_manager = WorkflowManager()
