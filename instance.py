"""One JARVIS at a time. The desktop robot also listens for a "toggle" signal from a second launch."""

import ctypes

_kernel = ctypes.WinDLL("kernel32", use_last_error=True) if hasattr(ctypes, "WinDLL") else None
if _kernel:
    _kernel.CreateMutexW.restype = _kernel.CreateEventW.restype = _kernel.OpenEventW.restype = ctypes.c_void_p
    _kernel.SetEvent.argtypes = _kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    _kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_mutex = None
_TOGGLE = r"Local\JARVIS_Companion_Toggle"


def claim():
    """True if this is the only JARVIS running"""
    global _mutex
    if not _kernel:
        return True
    _mutex = _kernel.CreateMutexW(None, False, r"Local\JARVIS_Running")
    return ctypes.get_last_error() != 183              # ERROR_ALREADY_EXISTS


def toggle_running():
    """Tell the robot that's already open to wake or sleep. False if there isn't one."""
    handle = _kernel.OpenEventW(2, False, _TOGGLE) if _kernel else None
    if not handle:
        return False
    _kernel.SetEvent(handle)
    _kernel.CloseHandle(handle)
    return True


def wait_for_toggles(callback):
    """Runs forever on its own thread"""
    event = _kernel.CreateEventW(None, False, False, _TOGGLE)
    while _kernel.WaitForSingleObject(event, 0xFFFFFFFF) == 0:
        callback()
