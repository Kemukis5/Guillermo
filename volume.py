"""Turns other apps down while Jarvis listens and talks, then puts them back. Windows only, no extra packages.

The original volumes are written to a file first, so they can be put back even if Jarvis is closed half way."""
import ctypes
import json
import os
import queue
import threading
import uuid
from ctypes import POINTER, byref, c_float, c_int, c_ulong, c_void_p, c_wchar_p
from pathlib import Path


def guid(text):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


ENUMERATOR, I_ENUMERATOR = guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
I_MANAGER, I_CONTROL = guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
I_VOLUME = guid("87CE5498-68D6-44E5-9215-6DA47EF883D8")


class Com:
    """A Windows COM object; methods are called by their position in its table."""

    def __init__(self, pointer):
        self.p = pointer

    def call(self, slot, *args):
        table = ctypes.cast(self.p, POINTER(POINTER(c_void_p))).contents
        kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else c_void_p for a in args]
        code = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *kinds)(table[slot])(self.p, *args)
        if code < 0:
            raise OSError(f"audio call {slot} failed: {code & 0xffffffff:#x}")

    def get(self, slot, kind, *args):
        out = kind()
        self.call(slot, *args, ctypes.cast(byref(out), c_void_p))
        return out

    def child(self, slot, *args):
        return Com(self.get(slot, c_void_p, *args))

    def cast(self, interface):
        return self.child(0, ctypes.cast(interface, c_void_p))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.p:
            table = ctypes.cast(self.p, POINTER(POINTER(c_void_p))).contents
            ctypes.WINFUNCTYPE(c_ulong, c_void_p)(table[2])(self.p)
            self.p = None


def text(control, slot):
    raw = control.get(slot, c_void_p)
    value = ctypes.cast(raw, c_wchar_p).value
    ctypes.windll.ole32.CoTaskMemFree(raw)
    return value


def sessions():
    """Every app sound on every playing device: yields (id, process id, active, volume control)."""
    p = c_void_p()
    code = ctypes.windll.ole32.CoCreateInstance(ENUMERATOR, None, 23, I_ENUMERATOR, byref(p))
    if code < 0:
        raise OSError(f"no audio system: {code & 0xffffffff:#x}")
    with Com(p) as root, root.child(3, c_int(0), c_ulong(1)) as devices:
        for i in range(devices.get(3, c_int).value):
            try:
                with devices.child(4, c_int(i)) as device, \
                        device.child(3, ctypes.cast(I_MANAGER, c_void_p), c_ulong(23), c_void_p()) as manager, \
                        manager.child(5) as found:
                    for j in range(found.get(3, c_int).value):
                        with found.child(4, c_int(j)) as basic, basic.cast(I_CONTROL) as control, \
                                basic.cast(I_VOLUME) as volume:
                            try:
                                pid = control.get(14, c_ulong).value
                            except OSError:
                                continue
                            yield text(control, 13), pid, control.get(3, c_int).value == 1, volume
            except OSError:
                continue                          # a device that is just coming or going


def read(volume):
    return volume.get(4, c_float).value


def write(volume, level):
    volume.call(3, c_float(level), c_void_p())


class Dimmer:
    def __init__(self, file, level=0.1, log=print, skip=()):
        self.file, self.level, self.log, self.skip = Path(file), level, log, set(skip)
        self.jobs = queue.Queue()
        self.down = self.left = False             # left: an app closed while turned down
        threading.Thread(target=self._work, daemon=True).start()
        self.jobs.put(self._up)                   # put back anything a crash left turned down

    def dim(self):
        if not self.down:
            self.down = True
            self.jobs.put(self._down)

    def restore(self):
        if self.down:
            self.down = False
            self.jobs.put(self._up)

    def close(self):
        """Put everything back and wait for it."""
        self.down = False
        done = threading.Event()
        self.jobs.put(self._up)
        self.jobs.put(done.set)
        done.wait(3)

    def _work(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        while True:
            try:
                job = self.jobs.get(timeout=600 if self.down else 20 if self.left else None)
            except queue.Empty:                   # never leave things quiet for more than ten minutes
                self.down, job = False, self._up
            try:
                job()
            except Exception as e:
                self.log("Could not change other apps' volume:", repr(e)[:200])

    def _saved(self):
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _down(self):
        saved = self._saved()
        for name, pid, active, volume in sessions():
            if not active or pid in (0, os.getpid()) or name in saved or any(s.lower() in name.lower() for s in self.skip):
                continue
            before = read(volume)
            if before <= 0.01:
                continue
            saved[name] = [before, before * self.level]
            self.file.write_text(json.dumps(saved), encoding="utf-8")     # first note it, then change it
            write(volume, before * self.level)

    def _up(self):
        saved = self._saved()
        if not saved:
            return
        app = lambda name: name.split("%b")[0]
        for name, _, _, volume in sessions():
            # Windows remembers the low volume of an app that closed meanwhile, so recognise it when it is back.
            key = name if name in saved else next((k for k in saved if app(k) == app(name)), None)
            if key:
                before, lowered = saved[key]
                if abs(read(volume) - lowered) < 0.02:    # if it was changed by hand meanwhile, leave that
                    write(volume, before)
                del saved[key]
        self.left = bool(saved)
        if saved:
            self.file.write_text(json.dumps(saved), encoding="utf-8")
        else:
            self.file.unlink(missing_ok=True)
