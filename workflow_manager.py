"""
Workflow Manager - Save and execute command chains
"""

import json
import os
import re
from datetime import datetime

WORKFLOWS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "workflows.json")

import team

# Ready to use: the crew does them together
READY_MADE = {name: {"description": about, "commands": team.steps(name), "created": "ready-made", "executions": 0} for name, (about, *_) in team.WORKFLOWS.items()}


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
    
    def find(self, command):
        """The workflow a command names ("run my morning routine", "wind down"), or None"""
        said = re.sub(r"[^a-z0-9 ]", "", command.lower().replace("_", " ").replace("-", " "))
        said = re.sub(r"^(?:(?:hey|ok|okay|jarvis|please|can you|could you|lets|time for|its time for) )+", "", re.sub(r"\s+", " ", said).strip())
        for name in self.workflows.keys() - team.WORKFLOWS.keys():      # those start through team.match
            spoken = re.escape(name.lower().replace("_", " "))
            if re.fullmatch(rf"(?:(?:run|start|do|begin|launch|execute|play) )?(?:my |the |a )?{spoken}(?P<word> workflow| routine)?(?: (?:please|now))?", said):
                if name.endswith("mode") and "workflow" not in said:
                    continue                                 # "work mode" is one of his modes
                return name
        return None


workflow_manager = WorkflowManager()
