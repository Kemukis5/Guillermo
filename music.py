"""Plays Spotify by voice: "play my Workout playlist", without Claude and without tokens.

It uses spotify_cli.exe, which Spotify installs next to its own app and which is already signed in with it."""
import difflib
import json
import os
import re
import subprocess
import time
import unicodedata
from pathlib import Path

APP = Path(os.environ.get("APPDATA", ""), "Spotify")
POLITE = (r"(?:(?:please|can|could|would|will|you|hey|okay|ok|so|now|and|just|jarvis|i want you to|i need you to|i want to hear|"
          r"go ahead and|go to spotify and|open spotify and)[\s,]+)*")
MUSIC = r"(?:(?:some|the|my|any) )?(?:music|songs?|tunes|spotify|playback|track)"
END = r"(?: (?:please|now|right now|for me|again|on spotify|from spotify|jarvis))*"
SIMPLE = {
    "pause": rf"(?:pause|stop|turn off|shut off|cut|kill)(?: (?:playing )?{MUSIC})|pause(?: it| that)?|turn {MUSIC} off|stop playing(?: {MUSIC})?",
    "resume": rf"(?:play|resume|unpause|continue|start|turn on|put on|throw on)(?: playing)? {MUSIC}|(?:resume|unpause)(?: it)?|turn {MUSIC} (?:on|back on)",
    "next": r"(?:next|skip|skip to the next|play the next|go to the next)(?: (?:this|the|that|next))?(?: (?:song|track|one))|skip(?: it| this| that)?",
    "previous": r"(?:go back to |play )?(?:the )?(?:previous|last) (?:song|track)|go back a (?:song|track)",
    "now": r"(?:what|which)(?:'s| is)? (?:(?:song|track|music) (?:is )?(?:this|that|playing|on)|playing(?: on spotify)?)|who sings this|what's this song",
}
NOT_MUSIC = re.compile(r"\b(?:game|games|video|videos|movie|news|youtube|netflix|show|voicemail|message|it|that|this|with|chess)\b")


class Trouble(Exception):
    """Something to tell the user."""


def spotify(*args, timeout=10):
    p = subprocess.run([str(APP / "spotify_cli.exe"), *args, "--format", "json"], capture_output=True, text=True,
                       encoding="utf-8", timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout or "no reason given").strip()[:300])
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {}


def get_ready(wait=25):
    """Open Spotify if it is closed."""
    if not (APP / "spotify_cli.exe").exists():
        raise Trouble("I can't find Spotify on this PC.")

    def state():
        try:
            return spotify("status")
        except RuntimeError:
            return {}
    now = state()
    if not now.get("running"):
        subprocess.Popen([str(APP / "Spotify.exe"), "--minimized"], cwd=APP)
    until = time.time() + wait
    while not (now.get("running") and now.get("logged_in")):
        if time.time() > until:
            raise Trouble("Spotify is open but not signed in." if now.get("running") else "Spotify didn't open.")
        time.sleep(0.5)
        now = state()


def plain(name):
    """A name as it would sound: no emoji, accents or punctuation."""
    name = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
    name = re.sub(r"'", "", name).replace("&", " and ").replace("<3", " ")
    name = re.sub(r"(\d)\s*(?:out of|/)\s*(\d)", r"\1 \2", name)
    return " ".join(re.findall(r"[a-z0-9]+", name))


def closest(wanted, names, least):
    """Which name was meant, allowing for mishearing. None if nothing is close enough."""
    want = plain(wanted)

    def score(name):
        have = plain(name)
        if not have or not want:
            return 0
        alike = difflib.SequenceMatcher(None, want.replace(" ", ""), have.replace(" ", "")).ratio()
        if len(want) > 3 and re.search(rf"\b{re.escape(want)}\b", have):
            alike = max(alike, 0.9)                # "beach run" for "7 am beach run"
        return alike
    best = max(names, key=score, default=None)
    return best if best is not None and score(best) >= least else None


def understand(request):
    """(what to do, name, is it surely a playlist, shuffle), or None if this is not about playing music."""
    r = re.sub(r"\s+", " ", request.lower().replace("’", "'")).strip(" .,!?")
    r = re.sub(r"\bplay list\b", "playlist", r)
    if len(r.split()) > 20 or re.search(r"\b(?:tell|ask|session|claude)\b", r):
        return None
    r = re.sub("^" + POLITE, "", r)
    for what, pattern in SIMPLE.items():
        if re.fullmatch(f"(?:{pattern}){END}", r):
            return what, "", False, False
    m = re.match(r"(play|shuffle|put on|turn on|throw on|start|switch to|change to)(?: playing)? (.+)", r)
    if not m:
        return None
    verb, name = m.groups()
    name = re.sub(END + "$", "", name)
    shuffle = verb == "shuffle" or bool(re.search(r" on shuffle$", name))
    name = re.sub(r" on shuffle$", "", name)
    listed = bool(re.search(r"\bplaylist\b", name))
    name = re.sub(r"^(?:my|the|a|some)\b ?", "", name)
    if listed:
        name = re.sub(r"^(?:spotify )?playlist\b(?: (?:called|named|titled))?|\bplaylist$|\bplaylist (?=called|named)", "", name)
        name = re.sub(r"^\s*(?:called|named|titled) ", "", name)
    name = name.strip(" ,.\"'")
    if not name:
        return ("resume", "", False, False) if not listed else ("which", "", True, False)
    if not listed and NOT_MUSIC.search(name) and " by " not in name:
        return None
    if verb not in ("play", "shuffle") and not listed:
        return "maybe", name, False, shuffle       # "turn on Workout", but also "turn on the lights"
    return "play", name, listed, shuffle


def playlists():
    return {i["name"].strip(): i["uri"] for i in spotify("library", "list", "--type", "playlist", "--limit", "200").get("items", [])}


def find(name, listed, only_mine):
    """(name to say, address) of what was asked for. The user's own playlists come first."""
    if re.fullmatch(r"liked songs?|likes|liked music", name):
        me = spotify("me")
        user = me.get("username") or me.get("id") or str(me.get("uri", "")).split(":")[-1]
        return "your liked songs", f"spotify:user:{user}:collection"
    if listed or " by " not in name:
        mine = playlists()
        got = closest(name, mine, 0.6 if listed else 0.85)
        if got:
            return re.sub(r"\s*<3|[^\w\s'’/&:,.!-]", "", got).strip() or name, mine[got]
    if only_mine:
        return None
    if listed:
        raise Trouble(f"I couldn't find a playlist called {name}.")
    title, _, by = name.rpartition(" by ")
    found = spotify("search", name.replace(" by ", " "), "--limit", "5")
    for kind in (["tracks", "albums"] if title else found.get("categories_order") or ["tracks"]):
        for i in found.get(kind) or []:
            if kind in ("tracks", "albums", "artists", "playlists"):
                who = " and ".join((i.get("artists") or [])[:2])
                return i["name"] + (f" by {who}" if who else ""), i["uri"]
    raise Trouble(f"I couldn't find {name} on Spotify.")


def answer(request, say):
    """Do what was asked, telling the user through say. False if it was not about music."""
    asked = understand(request)
    if not asked:
        return False
    what, name, listed, shuffle = asked
    if what == "which":
        say("Which playlist?")
        return True
    try:
        get_ready()
        if what in ("play", "maybe"):
            got = find(name, listed, what == "maybe")
            if not got:
                return False
            say(f"Playing {got[0]}.")              # said first, so he does not talk over the music
            if shuffle:
                spotify("shuffle", "on")
            spotify("play", got[1])
        elif what == "now":
            on = spotify("now-playing").get("currently_playing") or {}
            song = (on.get("description") or "").replace(" — ", " by ")
            say(f"{'This is' if on.get('is_playing') else 'Nothing is playing. The last song was'} {song}." if song
                else "Nothing is playing.")
        else:
            spotify(what)
    except Trouble as e:
        say(str(e))
    return True
