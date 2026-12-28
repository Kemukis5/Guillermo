"""Changes which device Windows plays everything through: "switch my sound to the speaker".

Microsoft has no official call for this. Like most tools, it uses the one behind Windows' own sound settings."""
import ctypes
import re
from ctypes import byref, c_int, c_ulong, c_void_p, c_wchar_p

from volume import ENUMERATOR, I_ENUMERATOR, Com, guid, text

POLICY, I_POLICY = guid("870AF99C-171D-4F9E-AF0D-E63DF40C2BC9"), guid("F8679F50-850A-41CF-9C72-430F290290C8")


class Key(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte * 16), ("number", c_ulong)]


class Value(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_ushort), ("gap", ctypes.c_ushort * 3), ("text", c_wchar_p), ("more", c_void_p)]


NAME = Key(guid("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)


def _new(kind, interface):
    ctypes.windll.ole32.CoInitializeEx(None, 0)
    p = c_void_p()
    code = ctypes.windll.ole32.CoCreateInstance(kind, None, 23, interface, byref(p))
    if code < 0:
        raise OSError(f"no audio system: {code & 0xffffffff:#x}")
    return Com(p)


def outputs():
    """Connected outputs as {id: name}, and the id of the main one."""
    found = {}
    with _new(ENUMERATOR, I_ENUMERATOR) as root:
        with root.child(3, c_int(0), c_ulong(1)) as devices:
            for i in range(devices.get(3, c_int).value):
                with devices.child(4, c_int(i)) as device, device.child(4, c_ulong(0)) as facts:
                    value = facts.get(5, Value, ctypes.cast(byref(NAME), c_void_p))
                    found[text(device, 5)] = value.text or ""
                    ctypes.windll.ole32.PropVariantClear(byref(value))
        with root.child(4, c_int(0), c_int(1)) as main:
            return found, text(main, 5)


def set_main(device):
    with _new(POLICY, I_POLICY) as policy:
        for role in range(3):                      # ordinary sound, music and calls, as Windows' settings do
            policy.call(13, c_wchar_p(device), c_int(role))


POLITE = r"(?:(?:please|can|could|would|will|you|hey|okay|ok|so|now|and|just|jarvis|i want you to|i need you to|go ahead and)[\s,]+)*"


def target(request, known):
    """Which of the user's names for an output this asks for: a name, "?" for asking which is on, or None if neither.
    known maps a name to {"device": part of its Windows name, "also": other words for it}."""
    r = re.sub(r"\s+", " ", request.lower()).strip(" .,!?")
    if len(r.split()) > 18 or re.search(r"\b(?:tell|ask|session|claude|volume)\b", r):
        return None
    if re.match(POLITE + r"(?:what|which|where)\b.*\b(?:sound|audio|output)\b.*\b(?:playing|going|coming|set|using|on|through|output)\b", r):
        return "?"
    late = re.search(r"\b(?:switch(?:ed)?|changed?|moved?|put|set|swap(?:ped)?) ((?:my|the) (?:main )?(?:sounds?|audio|music)(?: (?:system|output|source|device|playback))? (?:back |over )?(?:to|on|onto) .*)", r)
    if late and len(r.split()) < 14 and not re.match(r"(?:how|why|who|when|did|should|if|does|is|has|what)\b", r):
        r = "switch " + late.group(1)              # Whisper often garbles the words before it
    order = re.match(POLITE + r"(switch|change|move|put|send|play|set|route|use|make|swap)\b (.*)", r)
    if not order:
        return None
    verb, rest = order.groups()
    about_sound = re.search(r"\b(?:sounds?|audio|output|playback|music|everything)\b", rest)
    if not about_sound and not (verb in ("switch", "change", "move", "put", "swap") and
                                re.match(r"(?:it|this|that|back|over|from|to|on|onto)\b", rest)):
        return None
    names = {w: n for n, about in known.items() for w in [n, *about.get("also", [])]}
    words = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
    said = re.findall(rf"\b(to|on|onto|through|over|with|use|make) (?:be )?(?:my |the |a )?(?:bluetooth |main |wired )?({words})\b", f"{verb} {rest}")
    return names[said[-1][1]] if said else None


def answer(request, known, before=lambda: None):
    """Do what was asked and return what to say, or None if it was not about this."""
    name = target(request, known)
    if name is None:
        return None
    found, main = outputs()
    called = lambda device: next((n for n, a in known.items() if a["device"].lower() in found[device].lower()), None)
    if name == "?":
        now = called(main)
        return f"Your sound is playing through your {now}." if now else f"Your sound is playing through {found[main].split(' (')[0]}."
    new = next((i for i, full in found.items() if known[name]["device"].lower() in full.lower()), None)
    if new is None:
        return f"I can't find your {name}. Is it on and connected?" if not name.endswith("s") else f"I can't find your {name}. Are they plugged in?"
    if new == main:
        return f"Your sound is already on your {name}."
    before()
    set_main(new)
    if outputs()[1] != new:
        return f"Windows didn't let me switch to your {name}."
    return f"Done. Your sound is on your {name}."
