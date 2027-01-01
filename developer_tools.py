"""
JARVIS Developer Tools - write code, explain, debug, check and format the code you copied, test an API, run git
"""

import os
import re
import subprocess
from datetime import datetime

import checker
import clipboard
import recent
from ai import ask_ai
from ai_features import OFFLINE, subject

CODE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "generated_projects")
_ENDINGS = {"python": "py", "py": "py", "javascript": "js", "js": "js", "java": "java", "c": "c", "cpp": "cpp", "c++": "cpp", "html": "html",
            "css": "css", "sql": "sql", "typescript": "ts", "csharp": "cs", "c#": "cs", "bash": "sh", "powershell": "ps1"}
COPY_FIRST = "Copy the code first, then ask me again."


def web_address(command):
    """The address in the command ('example dot com slash users') or in the clipboard"""
    said = re.sub(r" ?\bslash\b ?", "/", re.sub(r" dot ", ".", command, flags=re.I), flags=re.I)
    for text in (said, clipboard.text()):
        if m := re.search(r"https?://\S+|\b(?:localhost|[a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(?:/\S*)?", text, re.I):
            url = m.group(0).rstrip(".,")
            if url.startswith("http"):
                return url
            return ("http://" if url.startswith(("localhost", "127.")) else "https://") + url
    return None


class DeveloperTools:
    def write_code(self, command):
        """Write the code, save it and open it in Notepad. It is never run."""
        rules = "Reply with one or two short plain sentences on what it does and how to run it, then all of the code in ONE fenced code block that names its language."
        answer = ask_ai(f"The user asked: \"{command}\". Write complete, correct code for it, with short comments a student can follow. Python, unless "
                        f"they want another language. {rules}", 4000, hard=True)
        if not answer:
            return OFFLINE
        better, mistakes = checker.check(command, answer, keep=rules, size=4000)
        block, checked = self._block(better), ""
        if block and (wrong := checker.broken_code(block[1].lower(), block[2])):
            print(f"[CHECK] {wrong}")
            better = ask_ai(f"This code can't run. {wrong}. Correct it. {rules}\n\n{better}", 4000, hard=True) or better
            block = self._block(better)
            if not block or (wrong := checker.broken_code(block[1].lower(), block[2])):
                checked = f" Careful: {wrong or 'it may be incomplete'}."
        if not block:                                 # a correction without code: the first version was better
            better, block = answer, self._block(answer)
        if not block:
            return answer
        answer = better
        if not checked and mistakes is not None:
            checked = " Vera checked it."
        os.makedirs(CODE, exist_ok=True)
        slug = re.sub(r"\W+", "-", command.lower()).strip("-")[:40]
        path = os.path.join(CODE, f"{datetime.now():%Y%m%d_%H%M%S}_{slug}.{_ENDINGS.get(block[1].lower(), 'txt')}")
        with open(path, "w", encoding="utf-8") as f:
            f.write(block[2])
        subprocess.Popen(["notepad.exe", path])
        recent.opened(os.path.basename(path), path)
        return f"{answer[:block.start()].strip()} It's open in Notepad.{checked}"

    @staticmethod
    def _block(answer):
        return re.search(r"```([\w+#]*)[^\n]*\n(.*?)(?:```|\Z)", answer, re.S)

    def explain_code(self, command):
        code = subject(command, ["explain", "code", "snippet", "programming", "please"])
        if not code:
            return COPY_FIRST
        return ask_ai("Explain this code, or programming topic, to a student in at most five short spoken sentences. "
                        f"No markdown.\n\n{code}", 700, hard=True) or OFFLINE

    def debug_code(self):
        code = clipboard.text()[:8000]
        if not code:
            return COPY_FIRST
        return ask_ai("Find the real bugs in this code. In at most five short spoken sentences say what is wrong, where, "
                        f"and the fix. If you see none, say so. No markdown.\n\n{code}", 900, hard=True) or OFFLINE

    def test_api(self, command):
        import requests
        url = web_address(command)
        if not url:
            return "Copy the API address first, then say test the API."
        try:
            response = requests.get(url, timeout=10)
        except requests.RequestException as e:
            return f"{url} didn't answer: {type(e).__name__}."
        print(f"[API] GET {url}\n{response.text[:1000]}")
        return (f"It answered {response.status_code} {response.reason} in {response.elapsed.total_seconds():.1f} seconds. "
                "The reply is in the log.")

    def git_command(self, command):
        """Run one git command in the JARVIS folder"""
        m = re.search(r"\b(status|log|diff|branch|fetch|pull|push|stash)\b", command)
        name = m.group(1) if m else command.strip()
        result = subprocess.run(['git', name] + (['-5', '--oneline'] if name == 'log' else []),
                                capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        return f"Git says:\n{(result.stdout or result.stderr).strip() or 'done, nothing to report.'}"

    def format_code(self):
        """Tidy the copied Python code and put it back on the clipboard"""
        code = clipboard.text()
        if not code:
            return COPY_FIRST
        try:
            import black
            clipboard.set_text(black.format_str(code, mode=black.Mode()))
        except ImportError:
            return "I need the black package to format code. Run pip install black."
        except Exception:
            return "I can only format Python, and that code doesn't read as valid Python."
        return "Formatted. Paste it back wherever you need it."

    def find_syntax_errors(self):
        code = clipboard.text()
        if not code:
            return COPY_FIRST
        try:
            compile(code, "the copied code", 'exec')
            return "No Python syntax errors in the code you copied."
        except SyntaxError as e:
            return f"Syntax error on line {e.lineno}: {e.msg}."
        except ValueError as e:
            return f"I couldn't read that code: {e}."


developer_tools = DeveloperTools()
