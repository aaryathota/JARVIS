"""
The desktop companion. Qt runs on the main thread; JARVIS itself (main.py) runs on other threads of the same process.
Everything they report goes into a plain queue that the main thread empties into Companion.hear(). Other threads never touch
Qt, not even to emit a signal: doing that from several threads is what crashed him.
"""

import ctypes
import json
import math
import os
import queue
import random
import re
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QPoint, QPointF, QTimer, Qt
from PySide6.QtGui import QAction, QActionGroup, QCursor, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSystemTrayIcon

import instance
import tasks
from companion import games
from companion import mood as moods
from companion import settings as store
from companion import windows
from companion.brain import Brain
from companion.crew import Crew
from companion.habits import kind_of, today as habits
from companion.hotkeys import Hotkeys, show
from companion.lines import CHATTER, about, line
from companion.mood import Mood
from companion.services import Services

HERE = os.path.dirname(os.path.abspath(__file__))
EDGE = 46                                            # closer than this to an edge: dock to it


class Host:
    """JARVIS in the games of his agents (games.py)"""

    def __init__(self, owner):
        self.owner = owner

    def gesture(self, name):
        self.owner.robot.js("gesture", name)

    def bubble(self, text):
        self.owner.bubble_say(text)

    def say(self, text):
        self.owner.tell_user(text)

    def fly(self, to):
        """Next to that place, on the side with more room"""
        robot, area = self.owner.robot, self.owner.robot.screen().availableGeometry()
        x = to.x() + 40 if to.x() < area.center().x() else to.x() - 40 - robot.width()
        self.owner._fly(QPoint(int(min(max(x, area.left()), area.right() - robot.width())), int(min(max(to.y() - robot.height() / 2, area.top()), area.bottom() - robot.height()))), "peek", speed=1000)

    def flying(self):
        return self.owner._flying

    def window(self):
        return windows.front_window(self.owner.robot.screen())

    def mouse(self):
        return QPointF(QCursor.pos())


SILLY_AFTER = 5 * 60            # seconds without you before he gets bored


class Companion(QObject):
    def __init__(self, app, run_plan=True):
        super().__init__()
        self.app, self.settings, self.mood = app, store.load(), Mood()
        self.stopping = False
        self.job, self.question, self.broken, self.ready = None, None, "", False
        self.petting = self.pets = self.next_idle = self.tag = self.shakes = 0
        self.visit = self.next_silly = 0            # until when the agents are out to play; when he may do the next silly thing
        self.antic, self.silly_guests = "", []
        self.focusing, self._swing, self._last_x = False, 0, None
        self.hidden_for_full_screen = False
        self.home = None
        self._then, self._flying = None, False
        self.inbox = queue.SimpleQueue()
        self._voices, self.team, self.clipping = None, [], False

        self.brain = Brain(self.later)
        self.services = Services(self)
        self.pool = ThreadPoolExecutor(4, thread_name_prefix="window")
        self.bridge = windows.Bridge(self.services, self.pool, self.later)
        self.web = windows.Web(self)
        self.panel = self.centre = None

        self.robot = windows.RobotWindow(self.web)
        self.robot.clicked.connect(self._clicked)
        self.robot.petted.connect(self._petted)
        self.robot.menu.connect(lambda at: self.menu.popup(at))
        self.robot.dragging.connect(self._dragging)
        self.robot.dropped.connect(self._dropped)
        self.robot.files.connect(self._files)
        self.robot.hover.connect(self._hover)
        self.robot.twice.connect(lambda: self.robot.js("gesture", "dance"))
        self.robot.glide.finished.connect(self._landed)
        self.bubble = windows.Bubble()
        self.bubble.anchor = self.robot
        self.bubble.pressed.connect(self._bubble_button)
        self.bubble.opened.connect(lambda: self.open_panel())
        self.crew = Crew(self.robot, self._still)
        self.crew.talk.connect(self._agent_clicked)
        self.crew.host = Host(self)
        self.brain.playing = lambda: bool(self.crew.game)
        self.crew.playful = lambda: (self.settings["movement"] == "playful" and not self.focusing and not self.hushed and self.mood.state() in ("idle", "sleepy")
                                     and not self.hidden_for_full_screen)
        self.robot.set_size(self.settings["size"])
        self._restore_place()
        app.screenRemoved.connect(lambda _: QTimer.singleShot(400, self._restore_place))
        app.primaryScreen().availableGeometryChanged.connect(lambda _: QTimer.singleShot(400, self._restore_place))

        self._tray()
        self.keys = Hotkeys(lambda name: self.later("key", name), lambda name: self.later("key_up", name))
        self._set_keys()
        threading.Thread(target=instance.wait_for_toggles, args=(lambda: self.later("key", "key_toggle"),), daemon=True).start()
        self._apply_settings()

        self.leave_controls = QTimer(self, singleShot=True, interval=650, timeout=self._hide_controls)
        self.show_controls = QTimer(self, singleShot=True, interval=220, timeout=lambda: self.bubble.show_controls(self._may_bubble()))
        self.post = QTimer(self, interval=15, timeout=self._read_inbox)
        self.post.start()
        self.fast = QTimer(self, interval=40, timeout=self._fast)
        self.slow = QTimer(self, interval=1000, timeout=self._slow)
        self.fast.start()
        self.slow.start()
        self.robot.show()
        self.robot.js("gesture", "stretch")
        handle = ctypes.WinDLL("kernel32")
        handle.GetCurrentProcess.restype, handle.SetPriorityClass.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_uint)
        handle.SetPriorityClass(handle.GetCurrentProcess(), 0x8000)       # above normal: his voice was 4 times slower while a video rendered. Programs he starts stay normal
        threading.Thread(target=lambda: __import__("screen_reader"), name="imports", daemon=True).start()      # not in the window thread: that stood still for .7 s
        sys.setswitchinterval(.001)                   # drawing waits at most 1 ms for the other threads, so he moves evenly while he works
        self.brain.start(run_plan)

    # ------------------------------------------------------------ what JARVIS reports
    def later(self, kind, data):
        """From any thread: hand something to the window thread"""
        self.inbox.put((kind, data))

    def _read_inbox(self):
        for _ in range(200):
            try:
                kind, data = self.inbox.get_nowait()
            except queue.Empty:
                return
            try:
                self.hear(kind, data)
            except Exception:                         # one bad message must not stop the rest
                traceback.print_exc()

    def _on_reply(self, answer):
        self.bridge.reply.emit(*answer)

    def hear(self, kind, data):
        handler = getattr(self, "_on_" + kind, None)
        if handler:
            handler(data)
        if kind not in ("level", "word", "key", "key_up", "mic", "reply"):
            self.show_mood()

    def _on_ready(self, _):
        import screen_reader
        import utils
        import voice
        self.ready = True
        utils.may_speak = self._may_speak
        voice.MUTED = self.mood.asleep
        screen_reader.before_capture = lambda: self._capture(True)
        screen_reader.after_capture = lambda: self._capture(False)
        self._apply_settings()
        import ai
        import natural_voice
        ai.keep_claude_ready()
        threading.Thread(target=voice.load, name="ears loader", daemon=True).start()
        if voice_name := natural_voice.chosen(self.settings["voice_id"]):
            threading.Thread(target=natural_voice.warm_up, args=(voice_name, self.settings["voice_rate"]), name="voice loader", daemon=True).start()
        if not self.panel:
            self.panel = windows.Panel(self.web, self.bridge)      # ready before the first click
        if not self.settings["welcomed"]:
            self.open_panel()
        elif not self.mood.asleep:
            hour = time.localtime().tm_hour
            self.persona("morning" if 5 <= hour < 12 else "evening" if hour >= 18 else "wake", aloud=True)

    def _on_broken(self, data):
        self.broken = data["text"]
        self.mood.flash("error", 30)
        self.bubble.say(data["text"], 20)
        self.push("status", self.snapshot())

    def _on_level(self, data):
        level = min(1.0, max(0.0, math.log10(max(1, data["value"]) / 60) / 2.0))
        self.robot.js("level", round(level, 2))
        self.bubble.wave.feed(level)
        if self.panel and self.panel.up:
            self.push("level", round(level, 2))
        if data["speech"] or self.mood.talk_key:
            self.mood.hear()

    def _on_user(self, data):
        self.mood.touch()
        self._behave()
        self.push("user", data)

    def _on_tasks(self, data):
        doing = [t for t in data["list"] if not t["answered"]]
        self.mood.command = doing[-1]["intent"] if doing else None
        self.crew.show_tasks(data["list"])
        self.push("tasks", data["list"])
        self.push("busy", bool(doing))

    def _on_intent(self, data):
        for kind, intents in (("researching", moods.RESEARCHING), ("working", moods.WORKING)):
            if data["name"] in intents:
                self.persona(kind)

    def _on_done(self, data):
        if data["result"]:
            self.mood.flash(data["result"], {"happy": 2.4, "error": 4, "confused": 3.2}[data["result"]])
            if data["result"] == "happy":
                self.robot.js("gesture", "nod")
        if data["crashed"]:
            self.bubble_say("Something broke while I did that. The log has the details.")

    def _on_say(self, data):
        if not data["asked"]:                         # a reminder, an alert, or a job finishing by itself
            self.mood.flash("notification", 6)
            if not self.hushed:
                if self.mood.asleep or self.hidden_for_full_screen:
                    self.tray.showMessage("JARVIS", data["text"][:240], self.tray.icon(), 9000)
                else:
                    self.robot.js("gesture", "wave")
        if data["asked"] or not self.hushed:
            self.bubble_say(data["text"])
        self.push("say", data)

    def _on_speaking(self, data):
        self.mood.speaking = data["on"]
        self.mood.touch()

    def _on_word(self, _):
        self.robot.js("word")

    def _on_talk(self, data):
        self.mood.talk_key = data["on"]
        self.push("talk", data["on"])

    def _on_unclear(self, _):
        self.mood.flash("confused", 2.6)
        self.persona("unclear")

    def _on_hands(self, data):
        """He uses the mouse or keyboard himself: his own windows must not catch the clicks or cover the page"""
        if data["on"]:
            self.close_panel()
            self.robot.glide.stop()
            self.robot.move(self.home)
        for window in QApplication.topLevelWidgets():
            if window is not self.robot and window.windowFlags() & Qt.WindowDoesNotAcceptFocus and not window.windowFlags() & Qt.WindowTransparentForInput:
                windows.click_through(window, data["on"])

    def _on_muted(self, _):
        self._refresh_mic()

    def _on_question(self, data):
        self.question, self.mood.question = data, True
        if not (self.centre and self.centre.isActiveWindow()):
            self.open_panel()
        self.push("question", data)

    def _on_answered(self, _):
        self.question, self.mood.question = None, False
        self.push("answered", None)

    def _on_line(self, data):
        self.bubble_say(data["text"])
        self.push("line", data["text"])

    def _on_learned(self, data):
        self.push("learned", data)
        self.bubble_say("I'll remember: " + data["text"][0].lower() + data["text"][1:] if data["text"] else "")

    def _on_focus(self, data):
        self.focusing = data["on"]

    def _on_feel(self, data):
        self._feel(data["name"])

    def _on_ai(self, data):
        self.settings["ai"] = data["name"]

    def _on_team(self, data):
        """The agents for one job come out together, and go home after it unless you called them yourself"""
        if data["names"]:
            self.team = [n for n in data["names"] if n not in self.crew.agents]
            self.crew.call_out(data["names"])
        else:
            self.crew.send_home(self.team)

    def _on_report(self, data):
        self.push("report", {"name": os.path.basename(data["path"])} if data["path"] else None)

    def _on_own(self, data):
        name = data["name"]
        if name == "shut_down":
            self.quit(ask=False)
        elif name in ("stop", "stop_all", "stop_agent", "stop_short"):
            which = {"stop": "", "stop_all": "all", "stop_short": "clipper"}.get(name) if name != "stop_agent" else next(a for a in tasks.AGENTS if a in data["text"].split())
            stopped = self.brain.cancel(which)
            self.robot.js("gesture", "nod")
            if name in ("stop", "stop_all") and self._stop_game() and name == "stop" and not stopped:
                return
            if name in ("stop_all", "stop_agent"):
                self.crew.send_home() if which == "all" else self.crew.send_home([which])
            if any(t.agent == "clipper" for t in stopped):
                self.tell_user("I'm stopping the Short after this step. Say continue the plan to start it again.")
            elif name == "stop_short":
                self.tell_user("No Short is being made right now.")
            elif stopped:
                self.bubble_say("Stopped: " + ", ".join(t.text for t in stopped))
        elif name == "agents":
            self.call_agents()
        elif name == "agents_home":
            self.brain.cancel("others")
            self.crew.send_home()
            self.tell_user("They're on their way home." + (" I'm still making your Short. Say stop the short if you don't want it."
                                                          if any(t.agent == "clipper" for t in tasks.running()) else ""))
        elif name == "status":
            self.tell_user(self._status())
        elif name == "serious":
            self._behave()
            self.change("silly", False)
            self.tell_user("Okay, I'll be good. Say be silly when you want it back.")
        elif name == "silly":
            self.change("silly", True)
            self._antic()
        elif name == "come":
            self._come()
        elif name == "roam":
            self.roam()
        elif name == "trick":
            word = next((w for w in ("jump", "spin", "stretch", "giggle", "nod") if w in data["text"]), "wave")
            self.robot.js("gesture", word)
        elif name == "aloud":
            self.change("quiet", False)
            self.change("voice_on", True)
            self.focusing = False
            self.tell_user("I'm here, and my voice is on. What do you want to talk about?")
        elif name == "feeling":
            self.tell_user(line("feel_" + self.mood.feeling()))
            self.robot.js("gesture", random.choice(moods.FEELINGS[self.mood.feeling()]))
        elif name == "tag":
            self._start_tag()
        elif name == "play":
            self._play(data["text"])
        elif name == "game_over":
            if not self._stop_game():
                self.bubble_say("Nobody is playing right now.")
        elif name in ("quiet", "unquiet"):
            self.change("quiet", name == "quiet")
            self.bubble_say("I'll keep quiet." if name == "quiet" else "I can talk again. Thank you.")
        else:
            self._on_ui((name, None))

    def call_agents(self):
        self.crew.call_out()
        self.robot.js("gesture", "jump")
        self.tell_user("Agents, assemble!")

    def _agent_clicked(self, name):
        if name and not any(t["agent"] == name for t in self.crew.tasks):
            self.crew.poke(self.crew.agents[name])
        else:
            self.open_panel()

    def _status(self):
        import job_status
        running = tasks.running()
        if short := job_status.describe():
            others = [t.text for t in running if t.agent != "clipper"]
            return short + (f" I'm also on: {', '.join(others)}." if others else "")
        if not running:
            return "Nothing right now. What do you need?"
        who = [f"{tasks.AGENTS[t.agent][0] if t.agent else 'I'} {'has' if t.agent else 'have'} {t.text}" for t in running]
        return f"{len(running)} thing{'s' if len(running) > 1 else ''} running. " + ". ".join(who) + "."

    def tell_user(self, text):
        """An answer about the robot himself: shown, and spoken"""
        self.bubble_say(text)
        self.push("say", {"text": text, "asked": True})
        self.brain._log("jarvis", text)
        self._speak(text)

    def _on_quit(self, _):
        self.quit(ask=False)                         # you said it: no question

    # ------------------------------------------------------------ requests from pages, tray and keys
    def ui(self, name, value=None):
        self.later("ui", (name, value))

    def _on_ui(self, request):
        name, value = request
        if name == "talk":
            self._talk()
        elif name == "talk_end":
            self.brain.release_to_talk()
        elif name == "sleep":
            self.sleep()
        elif name == "wake":
            self.wake()
        elif name == "wake_quietly":
            self.wake(greet=False)
        elif name == "close_panel":
            self.close_panel()
        elif name == "panel":
            self.open_panel()
        elif name in ("centre", "settings", "memory"):
            self.open_centre(name if name != "centre" else value)
        elif name == "pick_file":
            path, _ = QFileDialog.getOpenFileName(self.centre or self.panel, "Choose a file for JARVIS to read")
            if path:
                self._files([path])
        elif name == "trick":
            self.robot.js("gesture", value if value in ("wave", "jump", "spin", "stretch", "giggle") else "wave")
        elif name == "say_hello":
            self._speak("Hi, this is how I sound.")
        elif name == "home":
            self.settings["place"] = None
            self._restore_place(520)
            store.save(self.settings)
        elif name == "quit":
            self.quit()
        elif name == "set":
            self._change(*value)
        elif name == "capture":
            windows.hide_from_capture([self.robot, self.bubble, self.panel, self.centre, *self.crew.windows()], value[0])
            done = value[1]        # never hand Qt `done.set` itself: the other thread drops `done` at once, which cuts Qt's connection
            QTimer.singleShot(60 if value[0] else 0, lambda: done.set())        # from that thread while this one uses it, and he crashes

    def _on_key(self, name):
        if name == "key_toggle":
            self.wake() if self.mood.asleep else self.sleep()
        elif name == "key_talk":
            self._talk()
        elif name == "key_panel":
            self.close_panel() if self.panel and self.panel.up else self.open_panel()

    def _on_key_up(self, _):
        self.brain.release_to_talk()

    def _talk(self):
        if not self.ready:
            return
        if self.mood.asleep:
            self.wake(greet=False)
        self.brain.press_to_talk()
        self.mood.touch()

    # ------------------------------------------------------------ sleep and wake
    def sleep(self):
        if self.mood.asleep:
            return
        self.mood.asleep = self.brain.asleep = True       # the microphone closes within one audio block
        self.brain.talk.clear()
        self.brain.release_to_talk()
        if self.ready:
            import utils
            utils.stop_speaking()
        self.bubble.show_controls(False)
        if self._may_bubble():
            self.bubble.say(line("sleep"), 2.6)
        self.close_panel()
        self.crew.send_home()
        self._refresh_mic()
        self.show_mood()

    def wake(self, greet=True):
        if not self.mood.asleep:
            return
        self.mood.asleep = self.brain.asleep = False
        self.mood.touch()
        if self.ready:
            sys.modules["voice"].MUTED = False
            sys.modules["voice"].attend()
        self.robot.js("gesture", "stretch")
        if greet:
            self.persona("wake", aloud=True)
        self._refresh_mic()
        self.show_mood()

    def _may_speak(self):
        if tasks.current() and not tasks.current().answered:       # you asked for this
            return not self.mood.asleep
        return not self.mood.asleep and not self.hushed and not self.hidden_for_full_screen

    @property
    def hushed(self):
        """Do not disturb, or your focus time"""
        return self.settings["quiet"] or self.focusing

    def _speak(self, text, chatter=False):
        if self.ready:
            import utils
            threading.Thread(target=utils.speak, args=(text, chatter), name="persona", daemon=True).start()

    def persona(self, kind, aloud=False):
        """One of his own lines: shown in the bubble, and spoken only when he greets you"""
        if not self.settings["talkative"] or self.hushed:
            return
        text = line(kind)
        self.bubble_say(text)
        self.push("line", text)
        if aloud:
            self._speak(text, True)

    # ------------------------------------------------------------ robot, bubble
    def show_mood(self):
        state = self.mood.state()
        if self.robot._sent.get("set") != state:
            self.robot.put("set", state)
            self.push("mood", state)
        asleep = state == "sleeping"
        lively = state not in ("idle", "sleepy", "sleeping") or self.robot._over
        self.robot.zoom = .68 if asleep else 1.0 if lively else .9
        self.robot.put("zoom", self.robot.zoom)
        self.robot.put("fps", 0 if not self.robot.isVisible() else 24 if asleep else 60)

    def _may_bubble(self):
        return self.robot.isVisible() and not self.mood.dragging and not (self.panel and self.panel.up)

    def bubble_say(self, text):
        if text and self._may_bubble():
            self.bubble.say(text)

    def _hover(self, on):
        self.mood.hovering = on
        if on and self.tag:
            self._caught()
            return
        if on:
            self.leave_controls.stop()
            if self._may_bubble() and not self.mood.asleep:
                self.show_controls.start()
        else:
            self.show_controls.stop()
            self.leave_controls.start()
        self.show_mood()

    def _hide_controls(self):
        if self.robot._over or (self.bubble.isVisible() and self.bubble.geometry().contains(QCursor.pos())):
            self.leave_controls.start()
        else:
            self.bubble.show_controls(False)

    def _bubble_button(self, name):
        if name == "mic":
            self._talk()
        elif name == "chat":
            self.open_panel()
        else:
            self.open_centre("settings" if name == "settings" else None)

    def _clicked(self):
        self._behave()
        if self.mood.asleep:
            self.wake()
        elif self.panel and self.panel.up:
            self.close_panel()
        else:
            self.robot.js("gesture", "poke")
            self.open_panel()
            if self.settings["talkative"]:
                self.push("line", line("click"))

    def _petted(self):
        if time.monotonic() - self.petting > 6 and not self.mood.asleep:
            self.pets = self.pets + 1 if time.monotonic() - self.petting < 40 else 1
            self.petting = time.monotonic()
            if self.pets >= 3:                            # he melts
                self._feel("loved")
                self.robot.js("gesture", "love")
                self.persona("love")
            else:
                self.robot.js("gesture", random.choice(["giggle", "shy"]))
                self.mood.flash("happy", 2)
                self.persona("pet")
            self.show_mood()

    def _dragging(self, on):
        self.mood.dragging = on
        if not on and self.shakes >= 5:
            self._feel("dizzy")
            self.robot.js("gesture", "dizzy")
            QTimer.singleShot(500, lambda: self.persona("dizzy"))
        if on:
            self.shakes, self._swing, self._last_x = 0, 0, None
            self._then, self._flying = None, False
            self.robot.put("drift", 0)
            self.bubble.show_controls(False)
            self.bubble.say_nothing()
        self.show_mood()

    def _files(self, paths):
        if self.ready and paths:
            self.wake(greet=False)
            self.persona("file")
            self.brain.send("\0file:" + os.path.normpath(paths[0]))
            if len(paths) > 1:
                self.push("line", "One file at a time, please. I took the first one.")

    # ------------------------------------------------------------ where he stands
    def _dropped(self):
        """Dock to an edge or corner that is close, and remember the place"""
        screen = (QGuiApplication.screenAt(QCursor.pos()) or self.robot.screen())
        area, at = screen.availableGeometry(), self.robot.pos()
        right, bottom = area.right() - self.robot.width() + 1, area.bottom() - self.robot.height() + 1
        x = area.left() if at.x() - area.left() < EDGE else right if right - at.x() < EDGE else at.x()
        y = area.top() if at.y() - area.top() < EDGE else bottom if bottom - at.y() < EDGE else at.y()
        to = QPoint(min(max(x, area.left()), right), min(max(y, area.top()), bottom))
        self.settings["place"] = {"screen": screen.name(), "x": (to.x() - area.left()) / max(1, right - area.left()),
                                  "y": (to.y() - area.top()) / max(1, bottom - area.top())}
        store.save(self.settings)
        self._go_home(to)
        if self.panel and self.panel.up:
            QTimer.singleShot(540, lambda: self.panel.place(self.robot))
        elif random.random() < .35:
            self.persona("drop")

    def _restore_place(self, ms=0):
        place = self.settings["place"] or {"screen": "", "x": 1, "y": 1}
        screen = next((s for s in self.app.screens() if s.name() == place.get("screen")), self.app.primaryScreen())
        area = screen.availableGeometry()
        fraction = [min(1, max(0, float(place.get(k, 1)))) for k in "xy"]
        self._go_home(QPoint(area.left() + round(fraction[0] * (area.width() - self.robot.width())),
                             area.top() + round(fraction[1] * (area.height() - self.robot.height()))), ms)

    def _go_home(self, to, ms=380):
        self.home = to
        self.robot.js("facing", .35 if to.x() > self.robot.screen().availableGeometry().center().x() else -.35)
        self.robot.travel(to, 0 if self._still() else ms)

    def _still(self):
        return self.settings["movement"] == "still" or _windows_animations_off()

    # ------------------------------------------------------------ feelings and games
    def _feel(self, name, seconds=240):
        self.mood.feel(name, seconds)

    def _play(self, text):
        """"Play hide and seek", "make Scout and Dash fight", "dance party" """
        kind, names, you = games.wanted(text)
        if kind == "tag" and you:
            self._start_tag()
        elif self._still():
            self.tell_user("Our movement is switched off, so we can't play. Turn it on in the settings and we're in.")
        elif kind == "dance" and not self.crew.out and re.search(r"\bdance(?: for me)?\W*$", text) and not names and not re.search(r"agents?|crew|everyone|everybody|you (?:all|guys)", text):
            self.robot.js("gesture", "dance")
        elif not self.crew.play(kind, names, you):
            self.tell_user("They're too busy to play. Ask me again when the work is done.")
        else:
            self.tag = 0
            self.tell_user(games.OPENING[kind + (" you" if you and kind == "hide" else "")])

    def _stop_game(self):
        if self.tag:
            self.tag = 0
            self._fly(self.home)
            self.bubble_say("Okay, game over.")
            return True
        if not self.crew.stop_game():
            return False
        self.bubble_say("Okay, game over.")
        self._fly(self.home)
        return True

    def _start_tag(self):
        if self._still():
            self.tell_user("My movement is switched off, so I can't run. Turn it on in the settings and I'm in.")
            return
        self.tag, self.tag_ends = 3, time.monotonic() + 60
        self._feel("playful", 120)
        self.tell_user("Catch me with your mouse! Three times and you win.")
        self._run_away()

    def _run_away(self):
        area = self.robot.screen().availableGeometry()
        spots = [QPoint(random.randint(area.left(), area.right() - self.robot.width()), random.randint(area.top(), area.bottom() - self.robot.height())) for _ in range(8)]
        mouse = QCursor.pos()
        self._fly(max(spots, key=lambda p: math.hypot(p.x() - mouse.x(), p.y() - mouse.y())), "peek", speed=900)

    def _caught(self):
        self.tag -= 1
        if self.tag:
            self.robot.js("gesture", "giggle")
            self.bubble_say(f"Caught me! {self.tag} to go.")
            QTimer.singleShot(450, self._run_away)
        else:
            self._feel("sulky", 60)
            self.robot.js("gesture", "dance")
            self.tell_user("You got me! Good game.")
            QTimer.singleShot(3200, lambda: self._fly(self.home))

    def _silly(self):
        """You haven't needed him for five minutes: he gets bored, like a kid. Any command, a click or a full-screen app ends it."""
        now, state = time.monotonic(), self.mood.state()
        away = now - self.mood.active > SILLY_AFTER
        self.mood.restless = bool(self.settings["silly"] and away and not self.hushed and not self.mood.asleep and not self._still() and self.settings["talkative"])
        if self.visit and now > self.visit:
            self._behave()
        if (not self.mood.restless or state not in ("idle", "sleepy") or self.hidden_for_full_screen or self._flying or self.tag or self.crew.game or self.crew.tasks
                or self.bubble.controls or self.panel and self.panel.up or windows.idle_seconds() > 180 or kind_of(windows.front_title()) == "video"):
            self.next_silly = max(self.next_silly, now + 20)
        elif now >= self.next_silly:
            self.next_silly = now + random.uniform(120, 300)
            self._antic()

    def _antic(self):
        self.antic = random.choice([a for a in ("game", "game", "chatter", "mouse", "line", "line") if a != self.antic])
        self._feel("playful", 60)
        stay = [n for n, a in self.crew.agents.items() if not a.property("leaving") and n not in self.silly_guests]        # those you called yourself
        self.silly_guests = [n for n in tasks.AGENTS if n not in stay]
        if self.antic == "game" and self.crew.play(random.choice(["tag", "hide", "race", "fight", "dance", "ball", "pyramid", "conga"])):
            self.visit = time.monotonic() + 75
            self.bubble_say(line("silly_game"))
        elif self.antic == "chatter":
            names = random.sample(self.crew.free(), min(4, len(self.crew.free())))
            if len(names) > 1:
                self.visit = time.monotonic() + 40
                self.crew.call_out(names)
                for n, (one, other) in enumerate(random.sample(CHATTER, 3)):
                    first, second = random.sample(names, 2)
                    QTimer.singleShot(2500 + n * 7000, lambda a=first, text=one: self._chat(a, text))
                    QTimer.singleShot(5200 + n * 7000, lambda a=second, text=other: self._chat(a, text))
        elif self.antic == "mouse":
            self._come(line("silly_mouse"), "giggle")
            QTimer.singleShot(9000, lambda: self._flying or self._fly(self.home))
        else:
            self.robot.js("gesture", random.choice(["flip", "juggle", "peekaboo", "dance", "spin", "sneeze", "giggle"]))
            self.bubble_say(line("silly"))

    def _chat(self, name, text):
        if self.visit and name in self.crew.agents and not self.crew.game:
            self.crew._say(self.crew.agents[name], text, 2.6)

    def _behave(self):
        """You need him, or they have played enough"""
        if self.visit:
            self.visit = 0
            self.crew.stop_game()
            self.crew.send_home(self.silly_guests)
            self.silly_guests = []

    def _idle_life(self):
        """Now and then, when nothing happens: something that fits how he feels, a trip across the screen, a look at what you're doing"""
        if self.tag and time.monotonic() > self.tag_ends:
            self.tag = 0
            self._feel("proud", 60)
            self.robot.js("gesture", "proud")
            self.bubble_say("Too slow! I win this one.")
        now, state = time.monotonic(), self.mood.state()
        if (state not in ("idle", "sleepy") or self.robot._over or self._flying or self.bubble.controls or self._still() or self.tag or self.crew.game
                or self.settings["energy"] < .1 or self.panel and self.panel.up or self.hidden_for_full_screen):
            self.next_idle = max(self.next_idle, now + random.uniform(6, 14))
            return
        if now < self.next_idle:
            return
        self.next_idle = now + random.uniform(12, 32) / max(.35, self.settings["energy"])
        if state == "sleepy":
            self.robot.js("gesture", "yawn")
            self._fly(self.home)
        elif self.settings["movement"] == "playful" and not self.focusing and random.random() < .45:
            self.roam()
        else:
            feeling = self.mood.feeling()
            self.robot.js("gesture", random.choice(moods.FEELINGS[feeling]))
            if random.random() < .22:
                self.persona("feel_" + feeling)

    def roam(self):
        """One trip: along the bottom, on top of your window, to the side to see what you're doing, or back home"""
        area, wide, high = self.robot.screen().availableGeometry(), self.robot.width(), self.robot.height()
        right, floor = area.right() - wide + 1, area.bottom() - high + 1
        window = windows.front_window(self.robot.screen())
        trips = ["floor", "floor", "screen", "screen"]
        if window and window.top() - high > area.top() and window.width() > 2 * wide:
            trips += ["top", "top"]
        if self.robot.pos() != self.home:
            trips += ["home", "home"]
        trip = random.choice(trips)
        if trip == "home":
            self._fly(self.home)
        elif trip == "floor":
            self._fly(QPoint(random.randint(area.left(), right), floor), "wave" if random.random() < .3 else None)
        elif trip == "top":
            x = window.left() + int((window.width() - wide) * random.random())
            self._fly(QPoint(min(max(x, area.left()), right), window.top() - high + 8), "stretch")
        else:
            x = area.left() if self.robot.x() < area.center().x() else right
            self._fly(QPoint(x, area.top() + int((area.height() - high) * random.uniform(.35, .7))), "read",
                      about(windows.front_title()) if random.random() < .45 else "")

    def _come(self, words="Here I am!", gesture="wave"):
        """To the mouse"""
        at, area = QCursor.pos(), (QGuiApplication.screenAt(QCursor.pos()) or self.robot.screen()).availableGeometry()
        x = at.x() + 26 if at.x() + 26 + self.robot.width() < area.right() else at.x() - self.robot.width() - 26
        y = min(max(at.y() - self.robot.height() // 2, area.top()), area.bottom() - self.robot.height())
        self._fly(QPoint(x, y), gesture, words, speed=620)

    def _fly(self, to, gesture=None, words="", speed=190):
        way = to - self.robot.pos()
        far = math.hypot(way.x(), way.y())
        self._then, self._flying = (gesture, words), True
        if far < 4 or self._still():
            self.robot.travel(to, 0)
            self._landed()
            return
        self.robot.put("drift", round(max(-1, min(1, way.x() / max(60, far))), 2))
        self.robot.travel(to, int(min(7000, max(750, far / speed * 1000))))

    def _landed(self):
        self.robot.put("drift", 0)
        then, self._then, self._flying = self._then, None, False
        self.robot.js("facing", .35 if self.robot.geometry().center().x() > self.robot.screen().availableGeometry().center().x() else -.35)
        if then and then[0]:
            self.robot.js("gesture", then[0])
        if then and then[1] and self.settings["talkative"] and not self.hushed:
            self.bubble_say(then[1])

    # ------------------------------------------------------------ timers
    def _fast(self):
        cursor = QCursor.pos()
        self.robot.watch(cursor)
        if not self.robot.isVisible():
            return
        head = self.robot.head()
        look = [round(max(-1, min(1, (cursor.x() - head.x()) / 620)), 2), round(max(-1, min(1, (cursor.y() - head.y()) / 420)), 2)]
        if self.mood.dragging:                            # shaken: count the changes of direction
            x, last = self.robot.x(), self._last_x
            way = 0 if last is None or abs(x - last) < 12 else 1 if x > last else -1
            if way:
                self.shakes, self._swing = self.shakes + (way == -self._swing), way
            self._last_x = x
        if not self.mood.asleep:
            self.robot.put("look", look)
            self.robot.put("feeling", self.mood.feeling())
        if self.bubble.isVisible():
            if self.bubble.controls:
                self.bubble.wave.tick()
            if self.robot.glide.state() == self.robot.glide.State.Running:
                self.bubble.place()
        self.show_mood()

    def _slow(self):
        covered = self.settings["hide_fullscreen"] and windows.full_screen_app()
        if covered != self.hidden_for_full_screen:
            self.hidden_for_full_screen = covered
            self.robot.setVisible(not covered)
            self.crew.hide_all(covered)
            if covered:
                self.bubble.hide()
                self.close_panel()
            self.robot._through = None
            self.show_mood()
        self._silly()
        self._idle_life()
        self._watch_job()
        self._notice()

    def _notice(self):
        """Every few seconds: have you been watching, studying or coding for long?"""
        self._look = (getattr(self, "_look", 0) + 1) % 5
        if self._look or not self.settings["notice"] or self.mood.asleep:
            return
        import screen_reader
        private = lambda title: any(p.strip() and p.strip() in title.lower() for p in screen_reader.PRIVATE)
        front = windows.front_title()
        free = (self.mood.state() in ("idle", "sleepy") and self.settings["talkative"] and not self.hushed and not self.tag and not self.crew.game
                and self._may_bubble() and not self.hidden_for_full_screen)
        if found := habits.look("" if private(front) else front, [t for t in windows.open_titles() if not private(t)], windows.idle_seconds(), free):
            self.robot.js("gesture", found[0])
            self.bubble_say(found[1])
            self.push("line", found[1])
            self._speak(found[1], True)

    def _watch_job(self):
        status = sys.modules.get("job_status")
        if not status:
            return
        job = status.snapshot()
        short = {k: job[k] for k in ("running", "step", "total", "error", "percent")} | {"clips": [c["status"] for c in job["clips"]]}
        if short == self.job:
            return
        before, self.job = self.job, short
        self.mood.job = job["running"]
        self.crew.steps = f"{job['step']}, about {job['percent']}%" if job["running"] else ""
        self.crew.percent = job["percent"] if job["running"] else 0
        if job["running"] and not (before and before["running"]):
            self.crew.call_out(["clipper"])                # Clipper stays next to him until the video is done
            self.clipping = True
        elif not job["running"] and self.clipping:
            self.crew.send_home(["clipper"])
            self.clipping = False
        if job["running"] and before and job["step"] != before["step"] and not self.hushed:
            self.bubble_say(f"Your Short: {job['step'][0].lower() + job['step'][1:]}, about {job['percent']}% done.")
        if before and before["running"] and not job["running"]:
            if job["result"]:
                self.mood.flash("happy", 4)
                self._feel("proud")
                self.robot.js("gesture", "proud")
                self.persona("done")
            elif job["error"]:
                self.mood.flash("error", 5)
        self.push("job", short)

    # ------------------------------------------------------------ panel and control centre
    def push(self, kind, data):
        self.bridge.event.emit(json.dumps({"kind": kind, "data": data}, default=str))

    def open_panel(self):
        if not self.panel:
            self.panel = windows.Panel(self.web, self.bridge)
        self.bubble.show_controls(False)
        self.bubble.say_nothing()
        self.panel.open(self.robot)

    def close_panel(self):
        if self.panel:
            self.panel.shut()

    def open_centre(self, page=None):
        if not self.centre:
            self.centre = windows.PageWindow(self.web, self.bridge, "centre.html" + (f"#{page}" if page else ""), Qt.Window, False)
            self.centre.setWindowTitle("JARVIS")
            self.centre.setWindowIcon(self.tray.icon())
            self.centre.setMinimumSize(420, 480)
            area = self.robot.screen().availableGeometry()
            self.centre.resize(min(1120, area.width() - 80), min(740, area.height() - 80))
            self.centre.move(area.center() - self.centre.rect().center())
            self.centre.closed.connect(self._centre_closed)
        elif page:
            self.centre.page.runJavaScript(f"location.hash = {json.dumps(page)}")
        self.close_panel()
        self.centre.showNormal()
        self.centre.activateWindow()

    def _centre_closed(self):
        self.centre.deleteLater()                    # gives its memory back
        self.centre = None

    def snapshot(self):
        return {"ready": self.ready, "broken": self.broken, "mood": self.mood.state(), "asleep": self.mood.asleep, "mic": self.mic(),
                "busy": self.brain.busy, "tasks": [t.public() for t in tasks.running()], "question": self.question, "job": self.job, "welcomed": self.settings["welcomed"],
                "listen": self.settings["listen"], "quiet": self.settings["quiet"], "keys": self.keys_status()}

    def mic(self):
        """asleep, muted, push (opens only while you hold the key) or on"""
        voice = sys.modules.get("voice")
        return ("asleep" if self.mood.asleep else "muted" if voice and voice.MUTED else "push" if self.settings["listen"] == "push" else "on")

    def _capture(self, hide):
        """Called from the brain thread around a screenshot"""
        done = threading.Event()
        self.ui("capture", (hide, done))
        done.wait(1)

    # ------------------------------------------------------------ settings
    def change(self, key, value):
        """From any thread"""
        done = threading.Event()
        self.settings[key] = value
        if threading.current_thread() is threading.main_thread():
            self._change(key, done)
        else:
            self.ui("set", (key, done))
            done.wait(3)

    def _change(self, key, done):
        try:
            store.save(self.settings)
            if key.startswith("key_"):
                self._set_keys()
            if key == "size":
                self.robot.set_size(self.settings["size"])
                self._restore_place()
                if self.panel and self.panel.up:
                    self.panel.place(self.robot)
            self._apply_settings()
        finally:
            done.set()

    def _apply_settings(self):
        s = self.settings
        self.robot.put("motion", 0 if s["movement"] == "still" or _windows_animations_off() else s["energy"])
        self.brain.mode = s["listen"]
        if self.ready:
            import long_memory
            import screen_reader
            import utils
            utils.VOICE.update(on=s["voice_on"], id=s["voice_id"], rate=s["voice_rate"], volume=s["voice_volume"])
            long_memory.LEARN = s["learn"]
            if s["private_windows"] is not None:
                screen_reader.PRIVATE = s["private_windows"]
        self._refresh_mic()

    def voices(self):
        """The natural voices and the Windows ones, which are read once (any worker thread)"""
        import natural_voice
        if self._voices is None:
            try:
                import pythoncom
                from win32com.client import Dispatch
                pythoncom.CoInitialize()
                self._voices = [{"id": v.Id, "name": v.GetDescription().replace("Microsoft ", "").replace(" Desktop", "")}
                                for v in Dispatch("SAPI.SpVoice").GetVoices()]
            except Exception as e:
                print(f"[VOICES] {type(e).__name__}: {e}")
                return natural_voice.voices()
        return natural_voice.voices() + self._voices

    def _set_keys(self):
        self.link_has_key = _shortcut_has_key(self.settings["key_toggle"])
        self.key_state = self.keys.set({k: self.settings[k] for k in ("key_toggle", "key_talk", "key_panel")},
                                       no_spare={"key_toggle"} if self.link_has_key else set())

    def keys_status(self):
        """{setting: {wanted, works, note}} for the settings page"""
        result = {}
        for name in ("key_toggle", "key_talk", "key_panel"):
            wanted, works = self.settings[name], self.key_state.get(name)
            note = ""
            if name == "key_toggle" and not works and self.link_has_key:
                works, note = wanted, "through the JARVIS shortcut"
            elif works and works != wanted:
                note = f"{show(wanted)} is used by another app"
            elif not works:
                note = "Used by another app. Choose a different one"
            result[name] = {"wanted": wanted, "works": works and show(works), "note": note}
        return result

    # ------------------------------------------------------------ tray
    def _tray(self):
        self.tray = QSystemTrayIcon(QIcon(os.path.join(HERE, "icon.ico")), self)
        self.menu = QMenu()
        self.menu.setStyleSheet("QMenu{background:#fffdfe;color:#2f2a3c;border:1px solid #efd6e1;padding:6px;font:10pt 'Segoe UI Variable Text'}"
                                "QMenu::item{padding:7px 26px 7px 14px;border-radius:6px}QMenu::item:selected{background:#dff7eb}"
                                "QMenu::item:disabled{color:#7b728c}QMenu::separator{height:1px;background:#f6e7ee;margin:5px 8px}")
        self.sleep_action = self.menu.addAction("Sleep", lambda: self._on_key("key_toggle"))
        self.mic_action = self.menu.addAction("")
        self.mic_action.triggered.connect(self._toggle_mic)
        self.menu.addSeparator()
        self.menu.addAction("Open JARVIS", self.open_panel)
        self.menu.addAction("Control centre", lambda: self.open_centre())
        self.agents_action = self.menu.addAction("", lambda: self.crew.send_home() if self.crew.out else self.call_agents())
        self.menu.aboutToShow.connect(lambda: self.agents_action.setText("Send my agents home" if self.crew.out else "Run my agents"))
        self.quiet_action = self.menu.addAction("Do not disturb", lambda: self.change("quiet", not self.settings["quiet"]))
        self.quiet_action.setCheckable(True)
        self.menu.addAction("Settings", lambda: self.open_centre("settings"))
        self.menu.addSeparator()
        self.menu.addAction("Quit", self.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda why: self.open_panel() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.messageClicked.connect(self.open_panel)
        self.tray.show()

    def _toggle_mic(self):
        if self.mood.asleep:
            self.wake()
        elif self.ready:
            sys.modules["voice"].toggle_mute()

    def _refresh_mic(self):
        state = self.mic()
        self.sleep_action.setText("Wake" if self.mood.asleep else "Sleep")
        self.mic_action.setText({"on": "Microphone: on", "muted": "Microphone: off", "asleep": "Microphone: off (sleeping)",
                                 "push": "Microphone: only while you hold the key"}[state])
        self.quiet_action.setChecked(self.settings["quiet"])
        self.tray.setToolTip("JARVIS, " + {"on": "listening", "muted": "microphone off", "asleep": "sleeping", "push": "ready"}[state])
        self.bubble.buttons["mic"].setIcon(windows.icon("mic" if state in ("on", "push") else "mic_off"))
        self.robot.put("mic", state == "on")
        self.push("status", self.snapshot())

    # ------------------------------------------------------------ quit
    def quit(self, ask=True):
        if self.stopping:
            return
        if ask and self.job and self.job["running"]:
            answer = QMessageBox.question(None, "JARVIS", "JARVIS is still making a video. Quit and lose that work?")
            if answer != QMessageBox.Yes:
                return
        self.stopping = True
        self.fast.stop()
        self.slow.stop()
        self.crew.timer.stop()
        store.save(self.settings)
        if self.ready:
            import control
            import utils
            import voice
            control.shutdown_event.set()
            utils.stop_speaking()
            voice.stop_listening()
            sys.modules["main"].RUNNING = False
        for window in (self.bubble, self.panel, self.centre, self.robot, *self.crew.windows()):
            if window:
                window.hide()
        self.tray.hide()
        self.brain.thread.join(1.5)                  # lets the microphone close properly
        _end_helpers()
        self.app.quit()


def _end_helpers():
    """The programs JARVIS started to work for him (video tools, Claude) would otherwise go on after he is closed. What he opened for you stays."""
    import psutil
    for child in psutil.Process().children(recursive=True):
        try:
            if child.name().lower().removesuffix(".exe") in ("ffmpeg", "ffprobe", "yt-dlp", "claude", "deno"):
                child.kill()
        except psutil.Error:
            pass


def _windows_animations_off():
    """Windows Settings > Accessibility > Visual effects > Animation effects"""
    import ctypes
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return not on.value


def _shortcut_has_key(combo):
    """Does a JARVIS shortcut hold this key? (it then opens, wakes and sleeps the robot)"""
    try:
        import pythoncom
        from win32com.client import Dispatch
        pythoncom.CoInitialize()
        shell = Dispatch("WScript.Shell")
        for folder in (shell.SpecialFolders("Programs"), shell.SpecialFolders("Desktop")):
            for name in os.listdir(folder):
                if name.startswith("JARVIS") and name.endswith(".lnk"):
                    link = shell.CreateShortcut(os.path.join(folder, name))
                    if sorted(link.Hotkey.lower().split("+")) == sorted(combo.split("+")) and "JARVIS.pyw" in link.Arguments:
                        return True
    except Exception as e:
        print(f"[KEYS] {type(e).__name__}: {e}")
    return False


def run(run_plan=True):
    windows.register_scheme()
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("JARVIS")
    app.setQuitOnLastWindowClosed(False)
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JARVIS.Companion")
    companion = Companion(app, run_plan)
    return app, companion
