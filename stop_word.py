"""
Notices "stop" the moment you say it, while JARVIS is talking. Uses the small speech recognizer that is part of Windows: it only
knows the words below, works on this PC without internet, and needs about a tenth of a second.
"""

import threading

WORDS = ("stop", "stop stop", "stop stop stop", "jarvis stop", "stop jarvis", "hey jarvis stop", "ok stop", "okay stop", "please stop", "just stop",
         "stop it", "stop talking", "stop now", "be quiet", "shut up", "shut down", "jarvis shut down", "shut down jarvis")
SURE = .8                                         # 0-1: below this it was something else


class _Ears:
    """Belongs to the thread that made it (a rule of Windows)"""

    def __init__(self):
        import pythoncom
        from win32com.client import Dispatch, DispatchWithEvents
        pythoncom.CoInitialize()
        ears = self

        class Events:
            def OnRecognition(self, _stream, _at, _kind, result):
                phrase = Dispatch(result).PhraseInfo
                if phrase.Elements.Item(0).EngineConfidence >= SURE:
                    ears.found = phrase.GetText()

            def OnEndStream(self, *_):
                ears.done = True

        self.pump, self.make = pythoncom.PumpWaitingMessages, Dispatch
        self.recognizer = Dispatch("SAPI.SpInprocRecognizer")
        self.recognizer.Recognizer = self.recognizer.GetRecognizers().Item(0)
        self.context = DispatchWithEvents(self.recognizer.CreateRecoContext(), Events)
        self.grammar = self.context.CreateGrammar(1)
        rule = self.grammar.Rules.Add("stop", 33, 1)
        for words in WORDS:
            rule.InitialState.AddWordTransition(None, words, " ", 1, words, 0, "", 1.0)
        self.grammar.Rules.Commit()

    def hear(self, sound):
        """The stop word in 16 kHz mono sound, or ''"""
        import time
        self.found, self.done = "", False
        stream = self.make("SAPI.SpMemoryStream")
        stream.Format.Type = 18
        stream.SetData(memoryview(sound))
        self.recognizer.State = 0
        self.recognizer.AudioInputStream = stream
        self.grammar.CmdSetRuleState("stop", 1)
        self.recognizer.State = 1
        until = time.monotonic() + 1
        while not self.done and not self.found and time.monotonic() < until:
            self.pump()
            time.sleep(.005)
        return self.found


class Spotter:
    """check(sound) returns at once; on_stop() is called from the spotter's own thread. Only the newest sound waits its turn."""

    def __init__(self, on_stop):
        self.on_stop, self.sound, self.new = on_stop, None, threading.Event()
        threading.Thread(target=self._run, name="stop word", daemon=True).start()

    def check(self, sound):
        self.sound = sound
        self.new.set()

    def _run(self):
        try:
            ears = _Ears()
        except Exception as e:
            print(f"[MIC] The Windows recognizer isn't available ({type(e).__name__}): 'stop' takes a second longer")
            return
        while True:
            self.new.wait()
            self.new.clear()
            try:
                if ears.hear(self.sound):
                    self.on_stop()
            except Exception as e:
                print(f"[MIC] Stop word: {type(e).__name__}: {str(e)[:80]}")
