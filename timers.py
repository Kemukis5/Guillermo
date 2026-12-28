"""Timers by voice: "set a pasta timer for 8 minutes". Done on this PC, without Claude and without tokens.

Nothing runs while a timer waits: its end is a time on the clock, which Jarvis compares with now while he listens anyway.
They are kept in a file, so they survive a restart."""
import datetime
import json
import re
import time

LONGEST = 24 * 3600
ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                                   "seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
UNITS = {"h": 3600, "m": 60, "s": 1}
PART = r"(\d+(?:\.\d+)?|an?) (and a half )?(hours?|hrs?|minutes?|mins?|seconds?|secs?)\b( and a half\b)?"
TIMER = r"\b(?:timers?|time her|alarms?|reminders?)\b"
CLOCK = r"\b(?:at|for|by) (?:(noon|midnight)|(\d{1,2})(?:[: ]([0-5]\d))?(?: ?o'?clock)?(?: ?([ap])\.? ?m\b\.?)?)(?! ?(?:\d|hour|hr|min|sec|and a half))"


class Due(Exception):
    """A timer has run out."""


def digits(text):
    """Lower case, with numbers written as figures: "twenty-five" becomes "25"."""
    words, out = re.sub(r"(?<=\w)-(?=\w)", " ", text.lower().replace("’", "'")).split(), []
    for w in words:
        bare = w.strip(".,!?")
        n = ONES.get(bare, TENS.get(bare))
        if n is None:
            out.append(w)
        elif bare in ONES and 0 < n < 10 and out and out[-1] in {str(t) for t in TENS.values()} and out_was_word:
            out[-1] = str(int(out[-1]) + n) + w[len(bare):]
        else:
            out.append(str(n) + w[len(bare):])
        out_was_word = bare in TENS
    return " ".join(out)


def duration(text):
    """(seconds, the text without it), or (None, text)."""
    t = re.sub(r"\b(?:a )?half (?:an |a )?(hour|minute)\b", lambda m: {"hour": "30 minutes", "minute": "30 seconds"}[m[1]], text)
    t = re.sub(r"\b(?:a )?quarter (?:of )?(?:an )?hour\b", "15 minutes", t)
    t = re.sub(r"\b(?:3 quarters|45) of an hour\b", "45 minutes", t)
    total = 0
    for n, half, unit, half_after in re.findall(PART, t):
        total += ((1 if n[0] == "a" else float(n)) + (0.5 if half or half_after else 0)) * UNITS[unit[0]]
    if not total:
        return None, text
    return round(total), re.sub(rf"(?:\b(?:for|of|in|to) )?{PART}(?:(?:,? and|,)? {PART})*", " ", t)


def spoken(seconds):
    """How long that is, in words."""
    seconds = max(1, round(seconds))
    parts = [(seconds // 3600, "hour"), (seconds % 3600 // 60, "minute"), (seconds % 60, "second")]
    said = [f"{n} {unit}{'s' * (n != 1)}" for n, unit in parts if n]
    return " and ".join(said) if len(said) < 3 else f"{said[0]}, {said[1]} and {said[2]}"


def label(timer):
    """What to call it: "pasta timer", "10 minute timer" or "7 AM alarm"."""
    if timer.get("at"):
        return timer["at"] + " alarm"
    return (timer["name"] or re.sub(r"s\b", "", spoken(timer["length"]))) + " timer"


def clock(text, now=None):
    """The next time the clock shows what they said: (seconds from now, "7:30 AM", the text without it), or None."""
    m = re.search(CLOCK, text)
    if not m:
        return None
    now, (word, hour, minute, half) = now or datetime.datetime.now(), m.groups()
    hour, minute = {"noon": 12, "midnight": 0}.get(word) if word else int(hour), int(minute or 0)
    if hour > 23:
        return None
    if not half and not word and 0 < hour < 13:
        half = "a" if re.search(r"\bmorning\b|\bwake\b", text) else "p" if re.search(r"\b(?:tonight|evening|afternoon)\b", text) else None
    hours = [hour] if word or not 0 < hour < 13 else [hour % 12 + 12 * (half == "p")] if half else [hour % 12, hour % 12 + 12]
    first = now + datetime.timedelta(days=1) if re.search(r"\btomorrow\b", text) else now
    if first is not now:
        hours, first = hours[:1], first.replace(hour=0, minute=0, second=0, microsecond=0)
    ends = [now.replace(hour=h, minute=minute, second=0, microsecond=0) + datetime.timedelta(days=d) for h in hours for d in (0, 1)]
    end = min(e for e in ends if e >= first and e > now)
    said = f"{end.hour % 12 or 12}{f':{end:%M}' if end.minute else ''} {end:%p}"
    return (end - now).total_seconds(), said, (text[:m.start()] + text[m.end():]).strip()


def plainly(request, now=None):
    """Puts a reminder or an alarm as an ordinary timer: (request, what to add when it ends, the clock time if they gave one)."""
    r = re.sub(r"\s+", " ", digits(request)).strip(" .,!?")
    start = re.match(r"(?:(?:please|can you|could you|will you|hey|okay|ok|and|just) )*(remind me|wake me(?: up)?|let me know|"
                     r"(?:set|make|create|start|give me|i need) (?:me )?(?:an? |the |my |another )?(?:reminder|alarm|timer))\b,? ?", r)
    if not start:
        return request, "", ""
    kind, rest = start.group(1), r[start.end():]
    remind = "remind" in kind
    if kind == "let me know" and not re.match(r"(?:in|when|after) ", rest):
        return request, "", ""
    note = re.search(r"\bto (?!\d)(.+)", rest) if remind else None
    note = note.group(1) if note else ""
    seconds, left = duration(rest)
    at = ""
    if not seconds and (found := clock(("wake " if "wake" in kind else "") + rest, now)):
        seconds, at, left = found
    if remind and note:
        note = duration(note)[1] if not at else re.sub(CLOCK, " ", note)
        note = re.sub(r"\b(?:tomorrow|tonight|today|please|(?:in the |this |tomorrow )?(?:morning|evening|afternoon))\b", " ", note)
        note = " ".join(re.sub(r"\bmy\b", "your", note).split()).strip(" .,!?")
    elif kind == "remind me" and not seconds:
        return request, "", ""                     # "remind me what we said"
    elif "timer" in kind and not at:
        return request, "", ""                     # an ordinary timer already
    return "set a timer" + (f" for {round(seconds)} seconds" if seconds else ""), note, at


def understand(request):
    """(what to do, seconds, name), or None if this is not about a timer. What to do: set, left or cancel."""
    r = re.sub(r"\s+", " ", digits(request)).strip(" .,!?")
    r = re.sub(r"\bset (?:a|the|my) time (?=for \d)", "set a timer ", r)
    if not re.search(TIMER, r) or len(r.split()) > 25 or re.search(r"\b(?:tell|ask|session|claude|oven|phone)\b", r):
        return None
    r = re.sub(r"\btime her\b", "timer", r)
    if re.match(r"(?:is|are) (?:my|the)\b.*" + TIMER, r):
        return "left", None, named(r)
    if re.search(r"\b(?:how (?:much|long|many)|what(?:'s| is| are)?|check|is there|are there|do i have|when)\b.*" + TIMER, r):
        if re.search(r"\b(?:left|remaining|check|status|go(?:es)? off|on|do i have|are there|is there|running|many|what(?:'s| is| are) my|long is my|end|done)\b", r) \
                and not re.search(r"\b(?:how do|how to|should|best|buy)\b", r):
            return "left", None, named(re.sub(r"^.*?(?=\b(?:my|the)\b)", "", r))
        return None
    if re.match(r"(?:how|why|what|when|should|did|does|is|was)\b", r):
        return None
    if re.search(r"\b(?:cancel|stop|delete|remove|clear|end|kill|turn off|shut off|get rid of|forget)\b", r):
        return "cancel", duration(r)[0], "*" if re.search(r"\b(?:all|every|both|timers)\b", r) else named(duration(r)[1])
    seconds, rest = duration(r)
    if seconds or re.search(r"\b(?:set|start|make|create|put on|begin|give me|need|want|add)\b", r):
        return "set", seconds, named(rest)
    return None


def named(text):
    """The name in "set a pasta timer", "a timer for the pizza" or "a timer called eggs"."""
    m = re.search(r"\btimers? (?:for|called|named|on|to) (?:the |my |a |an )?([a-z0-9' ]+)", text)
    if not m:
        m = re.search(r"\b(?:a|an|the|my|another|new) ((?:[a-z']+ ){1,3})timers?\b", text)
    got = re.sub(r"\b(?:please|now|jarvis|new|another|other|one|me|again|left|remaining|spotify)\b", " ", m.group(1) if m else "")
    return " ".join(got.split()[:4])


class Timers:
    def __init__(self, file, log=print):
        self.file, self.log, self.running = file, log, []
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = []
        for t in saved:
            if t["end"] > time.time() - 3600:
                self.running.append(t)
            else:
                log(f"The {label(t)} ended over an hour ago, while I was off.")

    def save(self):
        self.running.sort(key=lambda t: t["end"])
        self.file.write_text(json.dumps(self.running), encoding="utf-8")

    def due(self):
        return bool(self.running) and time.time() >= self.running[0]["end"]

    def finished(self):
        """Take out those that have run out, and return what to say, or "" if there are none."""
        now = time.time()
        over, self.running = [t for t in self.running if t["end"] <= now], [t for t in self.running if t["end"] > now]
        if not over:
            return ""
        self.save()
        say = "Your " + " and your ".join(label(t) for t in over) + (" is done." if len(over) == 1 else " are done.")
        late = now - over[0]["end"]
        if late >= 60:
            say = f"{say[:-1].replace(' is done', ' ended').replace(' are done', ' ended')} {spoken(late // 60 * 60)} ago."
        return say + "".join(f" {t['note'][0].upper()}{t['note'][1:]}." for t in over if t.get("note"))

    def answer(self, request, say, hear=None, began=None):
        """Do what was asked, telling the user through say. False if it was not about a timer."""
        request, note, at = plainly(request)
        asked = understand(request)
        if not asked:
            return False
        if at:
            began = None                           # already counted from now to that time
        what, seconds, name = asked
        if what == "set":
            if not seconds:
                say("For how long?")
                reply = hear() if hear else ""
                began, seconds = None, duration(digits(reply))[0]
                if not seconds and (found := clock("at " + re.sub(r"^\W*at ", "", digits(reply)))):
                    seconds, at = found[:2]
                if not seconds:
                    say("Okay, no timer set.")
                    return True
            if seconds > LONGEST:
                say("I can only set timers up to 24 hours.")
                return True
            t = {"name": name, "length": seconds, "end": (began or time.time()) + seconds, "note": note, "at": at}
            self.running.append(t)
            self.save()
            say(f"Alarm set for {at}." if at else f"{name[0].upper() + name[1:]} timer set for {spoken(seconds)}." if name else f"Timer set for {spoken(seconds)}.")
            return True
        if not self.running:
            say("You have no timers running.")
            return True
        some = [t for t in self.running if name and name != "*" and (name in t["name"] or t["name"] and t["name"] in name)]
        if what == "cancel":
            some = self.running if name == "*" else some or [t for t in self.running if seconds and t["length"] == seconds] or \
                (self.running if len(self.running) == 1 and not name else [])
            if not some:
                say("Which one? You have a " + " and a ".join(label(t) for t in self.running) + ".")
                return True
            said = f"Canceled your {label(some[0])}." if len(some) == 1 else f"Canceled {len(some)} timers."
            self.running = [t for t in self.running if t not in some]
            self.save()
            say(said)
            return True
        some = some or self.running
        left = lambda t: spoken(t["end"] - time.time())
        say(f"{left(some[0])} left." if len(some) == 1 else " ".join(f"{left(t)} left on your {label(t)}." for t in some))
        return True
