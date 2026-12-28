"""Keeps a Bluetooth speaker from turning itself off when nothing plays: every few minutes it gets a few seconds of a tone
too low and faint to hear. Uses Windows' own sound calls, so it needs no Claude and never touches Jarvis's microphone or voice."""
import ctypes
import math
import struct
import time
from ctypes import wintypes

RATE, SECONDS = 44100, 3


class Caps(ctypes.Structure):              # the start of WAVEOUTCAPSW, with room for the rest
    _fields_ = [("ids", wintypes.WORD * 2), ("version", wintypes.UINT), ("name", wintypes.WCHAR * 32), ("rest", wintypes.DWORD * 4)]


class Header(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", wintypes.DWORD), ("recorded", wintypes.DWORD), ("user", ctypes.c_void_p),
                ("flags", wintypes.DWORD), ("loops", wintypes.DWORD), ("next", ctypes.c_void_p), ("reserved", ctypes.c_void_p)]


def tone(level=33):
    """20 Hz at a thousandth of full volume, faded in and out so it cannot click."""
    n = RATE * SECONDS
    return struct.pack(f"<{n}h", *(round(level * min(1, i / RATE, (n - i) / RATE) * math.sin(2 * math.pi * 20 * i / RATE)) for i in range(n)))


def number(name):
    """Windows' current number for the output with this name, or None if it is not connected."""
    winmm, caps = ctypes.WinDLL("winmm"), Caps()
    for i in range(winmm.waveOutGetNumDevs()):
        if not winmm.waveOutGetDevCapsW(ctypes.c_size_t(i), ctypes.byref(caps), 84) and name.lower() in caps.name.lower():
            return i


def nudge(name, sound):
    """Play it on that output only. False if the output is not there."""
    device = number(name)
    if device is None:
        return False
    winmm, handle = ctypes.WinDLL("winmm"), ctypes.c_void_p()
    kind = struct.pack("<HHIIHHH", 1, 1, RATE, RATE * 2, 2, 16, 0)
    if code := winmm.waveOutOpen(ctypes.byref(handle), device, kind, None, None, 0):
        raise OSError(f"could not open the speaker: {code}")
    head = Header(ctypes.cast(ctypes.c_char_p(sound), ctypes.c_void_p), len(sound))
    size = ctypes.sizeof(head)
    try:
        winmm.waveOutPrepareHeader(handle, ctypes.byref(head), size)
        if code := winmm.waveOutWrite(handle, ctypes.byref(head), size):
            raise OSError(f"could not play: {code}")
        until = time.time() + SECONDS + 10
        while not head.flags & 1 and time.time() < until:
            time.sleep(0.5)
    finally:
        winmm.waveOutReset(handle)
        winmm.waveOutUnprepareHeader(handle, ctypes.byref(head), size)
        winmm.waveOutClose(handle)
    return True


def keep(name, minutes, log=print):
    """Runs for good, in a thread of its own."""
    sound, trouble = tone(), None
    while True:
        try:
            nudge(name, sound)
            trouble = None
        except Exception as e:
            if repr(e) != trouble:                 # say it once, not every few minutes
                trouble = repr(e)
                log("Could not keep the speaker awake:", trouble[:200])
        time.sleep(minutes * 60)
