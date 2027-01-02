"""
What JARVIS is doing right now, announced to whoever is interested (the desktop robot).

    jarvis_events.on(callback)            callback(kind, data) - runs on the thread that announced it
    jarvis_events.emit("intent", name="research")

Kinds: mic(open), level(value), heard(text), say(text), speaking(on), word, intent(name), log(line), muted(on), report(path), hands(on).
In terminal mode nobody listens and emit() does nothing.
"""

_listeners = []
editing = -999                       # when he last changed something in Excel, Word or Paint: the next change needs no name
hands = False                        # he is using the mouse or keyboard himself


def on(callback):
    _listeners.append(callback)


def emit(kind, **data):
    for callback in _listeners:
        try:
            callback(kind, data)
        except Exception:
            pass                     # a display problem must never break a command
