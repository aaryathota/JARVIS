"""
Draws the agents' pictures for fights and games again, after a change to POSES in web/robot.js:
    .venv\\Scripts\\python -m companion.draw_agents
The first 8 pictures of every strip (standing, working, happy) stay as they are.
"""

import base64
import io
import os

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from companion import windows
from tasks import AGENTS

OLD, HIGH = 8 * 184, 192


def main():
    windows.register_scheme()
    app = QApplication([])
    web, left = windows.Web(app), list(AGENTS)
    view = QWebEngineView()

    def draw():
        if not left:
            return app.quit()
        page = web.page(view, f"poses.html?skin={left[0]}", transparent=True)
        page.titleChanged.connect(lambda title: title == "ready" and page.runJavaScript("window.strip", save))

    def save(url):
        new = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("RGBA")
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agents", left.pop(0) + ".png")
        both = Image.new("RGBA", (OLD + new.width, HIGH))
        both.paste(Image.open(path).convert("RGBA").crop((0, 0, OLD, HIGH)))
        both.paste(new, (OLD, 0))
        both.quantize(256, method=Image.Quantize.FASTOCTREE).save(path, optimize=True)
        print(path)
        QTimer.singleShot(0, draw)

    draw()
    app.exec()


if __name__ == "__main__":
    main()
