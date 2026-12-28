"""Checks everything except the real Claude reply. Silent: python test_hey_claude.py
Parts can run side by side: --zira, --david (speech), --crowd, --voices, --commands, --interrupt, --quiet, --sleep, --weather, --second, --devices, --sound, --music, --saving, --timers and --circle.
--crowd --loud-half and --crowd --quiet-half each run half of the conversation part.
--aloud plays a phrase on the speaker and listens for it on the mic."""
import json
import sys
import threading
import time

import numpy as np

import hey_claude as hc

hc.CFG["microphone"] = hc.CFG["microphone"] or "USB PnP"
hc.TIMERS = hc.Path(hc.tempfile.mkdtemp()) / "timers.json"      # never the user's own timers
spoken = []
real_synthesize, real_say, real_open_speaker = hc.synthesize, hc.say, hc.open_speaker
hc.say = lambda t: spoken.append(t)
hc.chime = lambda up=True: None
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name, detail, flush=True)


def to_16k(audio, rate):
    x = audio.astype("float32") / 32768
    return np.interp(np.arange(0, len(x), rate / hc.RATE), np.arange(len(x)), x).astype("float32")


# --- wake word and speech, through the same detector and model the mic uses
PARTS = [a for a in sys.argv[1:]] or ['--zira', '--david', '--voices', '--crowd', '--commands', '--interrupt', '--quiet', '--sleep', '--weather', '--second', '--devices', '--sound', '--music', '--saving', '--timers', '--circle']
ears = hc.Ears() if {'--zira', '--david', '--aloud', '--crowd', '--interrupt'} & set(PARTS) else None
rng = np.random.default_rng(0)
cases = [("Hey Jarvis, what is the history chat session doing?", "history"), ("Hey Jarvis.", ""),
         ("Turn the lights off and play some music.", None), ("I saved it to the cloud yesterday.", None),
         ("Hey Claude, what time is it?", None), ("Hey Travis, what time is it?", None)]
for voice in ("Microsoft Zira Desktop", "Microsoft David Desktop"):
    if "--" + voice.split()[1].lower() not in PARTS:
        continue
    hc.CFG["voice"] = voice
    for level in (1.0, 0.05):
        for text, want in cases:
            clean = to_16k(*hc.synthesize(text)) * level
            for tries in range(3):                 # an unlucky burst of noise can garble one very faint call
                x = np.concatenate([np.zeros(hc.RATE), clean, np.zeros(2 * hc.RATE)]).astype("float32")
                x += rng.normal(0, 0.0024, len(x)).astype("float32")   # a real microphone's room noise
                x = x[:len(x) // hc.BLOCK * hc.BLOCK]
                t = time.time()
                heard = [ears.transcribe(s) for s in ears.segments(iter(x.reshape(-1, hc.BLOCK)))]
                took = time.time() - t
                got = [r for r in map(hc.after_wake_word, heard) if r is not None]
                ok = not got if want is None else bool(got) and want in " ".join(got).lower()
                if ok or want is None:
                    break
            check(f"{voice.split()[1]} level {level}", ok, f"{took:.1f}s said={text!r} heard={heard}")

if "--crowd" in PARTS:       # people talking non-stop before and after the request; silent
    hc.CFG["voice"] = "Microsoft David Desktop"
    gap = np.zeros(int(0.5 * hc.RATE))
    def talk(text):
        audio, rate = hc.synthesize(text)
        return to_16k(hc.trim_silence(audio, rate), rate)    # voices pad clips with silence; people do not
    chat = ["I was thinking we could go to the store later on.", "Yeah, that sounds good, I need some milk anyway.",
            "Did you see the game last night, it was crazy."]
    def run(parts):
        x = np.concatenate([y for part in parts for y in (part, gap)] + [np.zeros(2 * hc.RATE)]).astype("float32")
        x += rng.normal(0, 0.0024, len(x)).astype("float32")
        blocks, used = x[:len(x) // hc.BLOCK * hc.BLOCK].reshape(-1, hc.BLOCK), [0]
        def feed():
            for b in blocks:
                used[0] += 1
                yield b
        for seg in ears.segments(feed(), peek=hc.Assistant(ears).peek):
            got = ears.request_in(seg, ears.crowded)
            if got is not None:
                return got, used[0] * hc.BLOCK / hc.RATE
        return None, 0
    before, ask = [talk(c) for c in chat], talk("Hey Jarvis, what day is it today?")
if "--crowd" in PARTS and "--quiet-half" not in PARTS:
    got, at = run(before + [ask] + before + before)
    end = sum(len(y) + len(gap) for y in before + [ask]) / hc.RATE
    check("cuts in on a conversation", got is not None and "day" in got and at - end < 4, f"{at - end:.1f}s after the request, got={got!r}")
    check("other people's talk is left out", got is not None and not any(w in got for w in ("store", "milk", "game")))
    got, at = run(before[:1] + [ask] + before + before)
    check("same with less talk first", got is not None and "day" in got and "milk" not in got, repr(got))
if "--crowd" in PARTS and "--loud-half" not in PARTS:
    got, _ = run(before + before)
    check("conversation alone is ignored", got is None, repr(got))
    got, _ = run([talk("Hey Jarvis, tell the writer to make a new script about sleep."),
                  talk("Then make it thirty seconds long."), talk("And add a hook at the start.")])
    check("a long request with pauses is kept whole", got is not None and "hook" in got and "sleep" in got, repr(got))

if "--crowd" in PARTS and "--quiet-half" not in PARTS:      # both checks must agree before he answers
    plain = np.concatenate([gap, talk("The recipe is easy, and the sauce takes ten minutes."), np.zeros(2 * hc.RATE, "float32")])
    plain = plain[:len(plain) // hc.BLOCK * hc.BLOCK].astype("float32")
    real_score, step = ears.spotter.score, [0]

    def fooled(block):
        step[0] += 1
        return 0.98 if 45 <= step[0] <= 50 else 0.0
    ears.spotter.score = fooled
    got = [ears.request_in(x, ears.crowded) for x in ears.segments(iter(plain.reshape(-1, hc.BLOCK)), peek=hc.Assistant(ears).peek)]
    ears.spotter.score = real_score
    check("a fooled detector alone is not enough", step[0] > 50 and not any(g is not None for g in got), repr(got))
    ears.sure = 0.02
    real_words, ears._words = ears._words, lambda audio: "Hey Jarvis, buy a boat."
    check("words alone are not enough", ears.request_in(plain, False) is None)
    ears.sure = 0.32
    check("a weak but real call still counts", ears.request_in(plain, False) == "buy a boat.")
    ears._words = real_words

if "--voices" in PARTS:      # real voices, silent
    for voice in ("supertonic:M2", "Microsoft Zira Desktop"):
        hc.CFG["voice"] = voice
        t = time.time()
        audio, rate = hc.synthesize("The voice works.")
        check(f"{voice}", 0.5 < len(hc.trim_silence(audio, rate)) / rate < 3, f"{time.time() - t:.1f}s")
    hc.CFG["voice"] = "supertonic:NoSuchVoice"
    check("Windows backup voice", len(hc.synthesize("Backup.")[0]) > 5000)
    for text, want in (("Hey Claude, hi", None), ("I saw Jarvis today", None), ("Hey Jarvis, hi", "hi"),
                       ("Okay Jarvis, hi", "hi"), ("Hey, Jarvis. Hi", "Hi")):
        check(f"wake {text!r}", hc.after_wake_word(text) == want)

# --- commands, with a stand-in for Claude
COMMAND = ['ACT', 'ION: {"session": 1, ', '"message": "Add a quiz. Then', ' stop."}']
script = COMMAND
made = []
if "--commands" in PARTS:
    hc.synthesize = lambda text: (made.append(text), (np.full(240, 9000, "int16"), 24000))[1]


class SilentOut:
    samplerate = 24000
    def write(self, x): pass
    def stop(self): pass
    def close(self): pass


hc.open_speaker = lambda rate: SilentOut()
sessions = [{"title": "Biology chat", "cwd": ".", "id": "orig-1", "active": 1.0}]
calls = []


def fake_claude(args, prompt, cwd, timeout, on_text=None, stop=None):
    calls.append((args, prompt() if callable(prompt) else prompt))
    if "dontAsk" in args:
        for piece in script:
            on_text(piece)
        return {"result": "".join(script), "session_id": "chat"}
    return {"result": "Long answer\nSPOKEN: I added a quiz.", "session_id": "copy-1"}


hc.run_claude, hc.app_sessions = fake_claude, lambda limit=15: sessions
hc.last_words = lambda *a, **k: ""


class Reply:
    def __init__(self, text): self.text = text
    def hear(self, timeout): return self.text


def ask(reply, live):
    calls.clear(), spoken.clear()
    hc.live_sessions = lambda: live
    bot = hc.Assistant(Reply(reply))
    bot.state_file = hc.HERE / "test_state.json"
    bot.state = {"copies": {}}
    bot.handle("tell biology chat to add a quiz")
    while bot.working:
        time.sleep(0.01)
    bot.announce()
    return bot


def commands():
    for reply, sends in (("Yes, go ahead.", True), ("No, don't do it.", False), ("", False), ("um the other one", False)):
        ask(reply, {})
        check(f"confirm {reply!r}", (len(calls) == 2) == sends, spoken[-1])
    ask("yes", {})
    check("closed session is continued directly", "--fork-session" not in calls[1][0] and "orig-1" in calls[1][0])
    bot = ask("yes", {"orig-1": "idle"})
    check("open session is worked on in a copy", "--fork-session" in calls[1][0])
    calls.clear()
    bot.dispatch(sessions[0], "more").join()
    check("next command reuses the copy", "copy-1" in calls[0][0] and "--fork-session" not in calls[0][0])
    ask("yes", None)
    check("unknown open state also uses a copy", "--fork-session" in calls[1][0])
    check("raw commands are never read out", not any("ACTION" in m or "session" in m for m in made), str(made))
    global script
    script = ["It is 54.5 deg", "rees at 3 p.m. today. Rain", " later? May", "be.\n", "Bye"]
    made.clear()
    ask("yes", {})
    check("sentences are spoken in order", made == ["It is 54.5 degrees at 3 p.m. today.", "Rain later?", "Maybe.", "Bye"], str(made))
    script = COMMAND
    check("bad session number is refused", hc.parse_action('ACTION: {"session": 9, "message": "x"}', 1) is None)
    (hc.HERE / "test_state.json").unlink(missing_ok=True)


if "--commands" in PARTS:
    commands()

def interruptions():
    """Real detector and speech model; the microphone hears our own voice with someone talking over it."""
    global script
    def voice(name, text, level):
        hc.CFG["voice"] = name
        x = to_16k(*real_synthesize(text))
        return x / np.sqrt(np.mean(x ** 2)) * level
    long_answer = "Tomorrow should be mostly sunny in Denver, with a high near sixty two. " * 5
    own = voice("supertonic:M2", long_answer, 0.02)
    made_audio = real_synthesize(long_answer)
    hc.synthesize = lambda text: (made_audio[0][:int(4 * made_audio[1])], made_audio[1])
    played = []

    class Clock(SilentOut):              # takes as long as a real speaker
        def write(self, x):
            played.append(time.time())
            time.sleep(len(x) / made_audio[1])
        abort = SilentOut.stop
    hc.open_speaker = lambda rate: setattr(o := Clock(), "samplerate", rate) or o
    hc.chime_now = lambda: None
    hc.say = real_say

    def run(said, who="Microsoft David Desktop", news=None):
        """Returns seconds from the end of "Hey Jarvis" to silence, and the later requests."""
        global script
        script = [long_answer]
        ears.cut_in, ears.kept = False, []
        ears.flush()
        hc.mic, bot = ears, hc.Assistant(ears)
        handled, first = [], bot.handle
        wake, rest = voice(who, "Hey Jarvis", 0.04), [voice(who, t, 0.04) for t in said[1:]]
        track = own[:9 * hc.RATE].copy()
        at = 2 * hc.RATE
        if said:
            whole = np.concatenate([wake] + [np.concatenate([np.zeros(int(said[0] * hc.RATE)), y]) for y in rest])
            track[at:] = 0
            track[at:at + len(wake)] = own[at:at + len(wake)]
            track[at:at + len(whole)] += whole[:len(track) - at]
        track = (track + rng.normal(0, 0.0024, len(track))).astype("float32")
        started = time.time()
        def feed():
            for i, b in enumerate(track[:len(track) // hc.BLOCK * hc.BLOCK].reshape(-1, hc.BLOCK)):
                time.sleep(max(0, started + i * hc.BLOCK / hc.RATE - time.time()))
                ears.last_block = time.time()
                ears.blocks.put(b)
        played.clear(), calls.clear()
        threading.Thread(target=feed, daemon=True).start()
        if news:
            bot.news.put(long_answer)
            bot.announce()
        else:
            bot.handle("what's the weather")
        silent = played[-1] - (started + (at + len(wake)) / hc.RATE)
        bot.handle = lambda request, view=None: handled.append(request)
        cut = ears.cut_in
        bot.take_over()
        return cut, silent, handled

    for who in ("Microsoft David Desktop", "Microsoft Zira Desktop"):
        cut, silent, then = run((0.05, "stop."), who)
        check(f"'Hey Jarvis, stop' {who.split()[1]}", cut and silent < 1 and not then, f"silent {silent:.2f}s after the words, then={then}")
    cut, silent, then = run((0.05, "What day is it today?"))
    check("a new question replaces the answer", cut and len(then) == 1 and "day" in then[0].lower(), str(then))
    cut, silent, then = run((0.05, "stop."), news=True)
    check("announcements stop too", cut and silent < 1 and not then, f"{silent:.2f}s")
    cut, silent, then = run(())
    check("our own voice does not cut us off", not cut)
    for text, want in (("Hey Jarvis, stop.", None), ("Denver. Hey Jarvis, stop talking.", None), ("Jarvis", ""), ("", ""),
                       ("Hey Jarvis, never mind.", None), ("Hey Jarvis, stop the biology session from adding more quizzes", 1),
                       ("Hey Jarvis, what's the UV?", "what's the UV"), ("with a high nears", ""),
                       ("with a high near sixty. What day is it today?", "What day is it today"),
                       ("what's the high in Denver tomorrow", "what's the high in Denver tomorrow")):
        got = hc.after_cut(text, long_answer)
        check(f"after cutting in {text!r}", bool(got) if want == 1 else got == want, repr(got))


if "--interrupt" in PARTS:
    interruptions()

if "--aloud" in PARTS:
    hc.CFG["voice"] = hc.DEFAULTS["voice"]
    ears.open()
    time.sleep(0.5)
    audio, rate = hc.synthesize("Hey Jarvis, what time is it?")
    ears.flush()
    hc.play(audio, rate)
    time.sleep(1.5)
    blocks = [ears.blocks.get() for _ in range(ears.blocks.qsize())]
    ears.close()
    peak = max(float(np.abs(b).max()) for b in blocks)
    # Only the phrase we played is printed, never other talk in the room.
    heard = [hc.after_wake_word(ears.transcribe(s)) for s in ears.segments(iter(blocks))]
    check("speaker to mic", any(h is not None and "time" in h.lower() for h in heard),
          f"mic peak={peak:.3f} wake word heard={any(h is not None for h in heard)}")


if "--quiet" in PARTS:       # he must never make a sound unless he hears "Hey Jarvis"
    import threading
    sounds = []
    hc.say = lambda t: sounds.append(("say", t))
    hc.play = lambda *a: sounds.append(("play",))
    hc.chime = lambda up=True: sounds.append(("chime",))
    hc.chime_now = lambda: sounds.append(("chime",))
    hc.open_speaker = lambda *a: sounds.append(("speaker",))
    hc.run_claude = lambda *a, **k: sounds.append(("claude called",)) or {}
    hc.OpenClaude = lambda *a: (_ for _ in ()).throw(OSError("not in this test"))
    hc.CFG["dim_others_to"], hc.CFG["keep_speaker_awake_minutes"] = 1, 0
    hc.Face = lambda *a: hc.NoFace()
    quiet = hc.Ears()
    quiet.open = lambda: None
    bot = hc.Assistant(quiet)
    bot.news.put("Biology is done. I added the quiz.")
    threading.Thread(target=bot.run, daemon=True).start()
    until = time.time() + 20
    while time.time() < until:                       # silence, with finished work waiting
        quiet.last_block = time.time()
        quiet.blocks.put(np.random.normal(0, 0.0024, hc.BLOCK).astype("float32"))
        time.sleep(hc.BLOCK / hc.RATE)
    check("silent for 20 seconds with news waiting", not sounds, str(sounds))
    check("the news is there when asked", "added the quiz" in bot.finished())
    check("no automatic checks", not hasattr(bot, "watch_updates"))
    reopened = []
    hc.rescan_devices = lambda: reopened.append(1)
    quiet.last_block = time.time() - 60
    until = time.time() + 5
    while time.time() < until:
        if reopened:                                 # sound flows again once the devices are re-read
            quiet.blocks.put(np.zeros(hc.BLOCK, "float32"))
        time.sleep(hc.BLOCK / hc.RATE)
    check("a dead microphone is searched for afresh", reopened and not quiet.lost)

if "--weather" in PARTS:     # the forecast he fetches himself
    import datetime
    import weather as wx
    start = datetime.datetime(2026, 12, 23)
    n = 72
    hours = [(start + datetime.timedelta(hours=i)).isoformat()[:16] for i in range(n)]
    temps = [40.0] * n
    temps[5], temps[29], temps[53] = 10.0, 22.0, 5.0        # this morning, tonight at 5 AM, the night after
    fake = {"utc_offset_seconds": -25200,
            "current": {"temperature_2m": 37, "apparent_temperature": 29, "weather_code": 0, "wind_speed_10m": 4, "wind_gusts_10m": 14},
            "hourly": {"time": hours, "temperature_2m": temps, "apparent_temperature": [t - 8 for t in temps],
                       "precipitation_probability": [0] * n, "wind_gusts_10m": [9] * n, "uv_index": [4 if i == 13 else 0 for i in range(n)],
                       "weather_code": [0] * n},
            "daily": {"time": ["2026-12-23", "2026-12-24"], **{k: [1, 2] for k in ("weather_code", "apparent_temperature_max",
                      "apparent_temperature_min", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max",
                      "uv_index_max", "wind_gusts_10m_max")}}}
    warning = [{"properties": {"event": "Freeze Warning", "onset": "2026-12-24T03:00:00+00:00", "ends": "2026-12-25T09:00:00-07:00"}}]
    at = lambda h, a=warning, day=23: wx.lines(fake, a, "Denver", datetime.datetime(2026, 12, day, h))
    check("tonight, asked in the evening", "low 22 at Thu Dec 24, 5 AM; lowest feels like 14" in at(19), at(19).split("\n")[2])
    check("tonight, asked in the morning", "Tonight: low 22" in at(10))
    check("tonight, asked after midnight", "Tonight: low 22" in at(1, day=24))
    check("alert times are local", "Freeze Warning from Wed Dec 23, 8 PM until Fri Dec 25, 9 AM" in at(19))
    check("no alerts", "Official alerts: none" in at(19, []))
    check("alerts that would not open are not called none", "could not be checked" in at(19, None))
    check("peak UV", "peak UV: 4 at Wed Dec 23, 1 PM" in at(19))
    for q, want in (("how cold is it gonna get tonight?", True), ("will it rain this weekend", True), ("do I need a jacket", True),
                    ("read my morning brief", False), ("how is the biology session going", False)):
        check(f"about weather: {q!r}", bool(wx.ABOUT.search(q)) == want)
    denver, boulder = known = [[39.7, -105.0, "Denver, Colorado"], [40.0, -105.3, "Boulder, Colorado"]]
    for q, want in (("how hot is it", [denver]), ("what's the weather in Boulder?", [boulder]), ("what about boulder", [boulder]),
                    ("is Boulder warmer than Denver", known), ("any updates", [])):
        check(f"places for {q!r}", wx.places(q, known) == want)
    seen = []
    bot = hc.Assistant()
    bot.look_around = lambda: ([], "")
    bot.brain = type("B", (), {"ask": lambda s, text, *a: seen.append(text) or {"result": "ok"}})()
    wx.fetch = lambda url, timeout=4: (_ for _ in ()).throw(OSError("offline"))
    wx.kept.clear()
    bot.think("how cold is it tonight")
    check("still answers when the forecast is down", len(seen) == 1 and "</weather>" not in seen[0])

if "--sound" in PARTS:       # "switch my sound to the speaker"
    import sound
    K = {"speaker": {"device": "BoomBox", "also": ["speakers", "boombox", "bluetooth"]},
         "earbuds": {"device": "Speakers (Realtek", "also": ["earbud", "ear buds", "buds", "headphones"]}}
    for q, want in (("Switch my sound to the speaker.", "speaker"), ("switch my sound output to the Bluetooth speaker", "speaker"),
                    ("Put my sound back on my earbuds.", "earbuds"), ("change the audio output to my headphones", "earbuds"),
                    ("play my music through the speaker", "speaker"), ("can you switch it to the speaker?", "speaker"),
                    ("switch from my earbuds to the speaker", "speaker"), ("Switch from the speaker to my ear buds", "earbuds"),
                    ("switch my main sound output to the speaker", "speaker"), ("use the speaker for my sound", "speaker"),
                    ("switch back to my earbuds", "earbuds"), ("make the speaker my main sound output", "speaker"),
                    ("Can you please put everything on the speaker", "speaker"), ("What's my sound playing through?", "?"),
                    ("which output is my sound going to", "?"),
                    ("tell the video session to switch the sound to the speaker", None), ("what's the best bluetooth speaker?", None),
                    ("turn it up on the speaker", None), ("how do I put on earbuds", None), ("read my morning brief", None),
                    ("find me a deal on earbuds and put it on my list", None), ("what's the weather", None),
                    ("change my alarm to seven", None), ("should I switch to wireless earbuds", None), ("put it on my list", None),
                    ("where can I buy a speaker", None), ("play some music", None)):
        got = sound.target(q, K)
        check(f"{q!r}", got == want, repr(got))
    for q, want in (("Doctor is changed my sound to my buds.", "earbuds"), ("sometimes actually switched my sound to my buds.", "earbuds"),
                    ("for a program called switch my sound to my buds.", "earbuds"), ("why did you switch my sound to my buds", None),
                    ("changed my sound system to my earbuds.", "earbuds"), ("change the sound system to my speaker.", "speaker"),
                    ("Moved my audio output over to the speaker", "speaker"), ("I changed my mind about the speaker", None)):
        check(f"garbled {q!r}", sound.target(q, K) == want)
    ids = {"a": "Headphones (BoomBox 3)", "b": "Speakers (Realtek High Definition Audio)", "c": "Monitor (AMD)"}
    on, order = ["b"], []
    real = sound.outputs, sound.set_main
    sound.outputs = lambda: (ids, on[0])
    sound.set_main = lambda d: (order.append("switch"), on.__setitem__(0, d))
    check("switches, with volumes put back first", "on your speaker" in sound.answer("switch my sound to the speaker", K, lambda: order.append("restore"))
          and on == ["a"] and order == ["restore", "switch"])
    check("already there", "already" in sound.answer("switch my sound to the speaker", K))
    check("says which is on", "your speaker" in sound.answer("what's my sound playing through", K))
    del ids["a"]
    on[0] = "b"
    check("speaker is off", "can't find" in sound.answer("switch my sound to the speaker", K) and on == ["b"])
    sound.outputs, sound.set_main = real
    spoken.clear()
    hc.say = lambda t: spoken.append(t)
    bot = hc.Assistant()
    bot.think = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Claude was asked"))
    hc.CFG["outputs"] = K
    bot.handle("what's my sound playing through?")
    check("answered without Claude", len(spoken) == 1 and "sound is playing" in spoken[0], str(spoken))

if "--music" in PARTS:       # "play my Workout playlist"; Spotify itself is a stand-in, so nothing plays
    import music
    MINE = {"Purple": "p:purple", "Workout": "p:workout", "Workout openers": "p:openers", "7 am beach run": "p:beach", "summer <3": "p:summer",
            "Robin\u2019s 10/10": "p:robin", "\U0001f389 party jams": "p:party", "Mix": "p:mix", "favs": "p:favs"}
    done = []

    def fake(*a, timeout=10):
        done.append(a)
        if a[0] == "status":
            return {"running": True, "logged_in": True}
        if a[0] == "library":
            return {"items": [{"name": n, "uri": u} for n, u in MINE.items()]}
        if a[0] == "me":
            return {"username": "me"}
        if a[0] == "search":
            return {"categories_order": ["tracks"], "tracks": [{"name": "Found", "uri": "t:found", "artists": ["Someone"]}]}
        if a[0] == "now-playing":
            return {"currently_playing": {"description": "Song \u2014 Band", "is_playing": True}}
        return {}
    music.spotify = fake
    for q, want in (("Play my Workout playlist.", ("play", "p:workout")), ("play workout", ("play", "p:workout")),
                    ("Can you play the playlist called workout openers on Spotify?", ("play", "p:openers")),
                    ("put on my beach run playlist", ("play", "p:beach")), ("play my summer play list please", ("play", "p:summer")),
                    ("turn on my party jams playlist", ("play", "p:party")), ("Play Robin's 10 out of 10", ("play", "p:robin")),
                    ("play my workouts playlist", ("play", "p:workout")), ("turn on workout", ("play", "p:workout")),
                    ("shuffle my purple playlist", ("play", "p:purple")), ("play my favs", ("play", "p:favs")),
                    ("play purple by Prince", ("play", "t:found")), ("play sicko mode", ("play", "t:found")),
                    ("play my zebra crossing playlist", None), ("play some music", ("resume",)), ("Turn on some music from Spotify.", ("resume",)),
                    ("pause the music", ("pause",)), ("stop the music", ("pause",)), ("turn off the music please", ("pause",)),
                    ("skip this song", ("next",)), ("next song", ("next",)), ("previous song", ("previous",)),
                    ("what song is this?", None), ("play my liked songs", ("play", "spotify:user:me:collection"))):
        done.clear(), spoken.clear()
        told = music.answer(q, spoken.append)
        did = [a for a in done if a[0] in ("play", "resume", "pause", "next", "previous")]
        check(f"{q!r}", told and (did == [want] if want else not did and spoken), f"{did} {spoken}")
    for q in ("turn on the lights", "play a game with me", "tell the video session to play the intro", "read my morning brief",
              "what's the weather", "how do I play guitar", "start a timer", "put on a jacket or not?", "play the news", "stop"):
        done.clear(), spoken.clear()
        check(f"not music: {q!r}", music.answer(q, spoken.append) is False and not spoken)
    bot, moved = hc.Assistant(), []
    hc.say = lambda t: spoken.append(t)
    bot.think = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Claude was asked"))
    bot.switch_sound = lambda r: moved.append(r) if "switch" in r else None
    hc.CFG["outputs"] = {"speaker": {"device": "BoomBox"}}
    done.clear()
    bot.handle("play my workout playlist on the speaker")
    check("on a named speaker, without Claude", moved == ["switch my sound to the speaker"] and ("play", "p:workout") in done)

if "--timers" in PARTS:      # "set a pasta timer for 8 minutes"; nothing is played aloud
    import timers
    for q, want in (("Set a timer for 10 minutes.", ("set", 600, "")), ("set a pasta timer for eight minutes", ("set", 480, "pasta")),
                    ("start a twenty-five minute timer for the pizza", ("set", 1500, "pizza")), ("Set a timer for an hour and a half.", ("set", 5400, "")),
                    ("set a timer for 1 hour and 30 minutes", ("set", 5400, "")), ("set a timer for half an hour", ("set", 1800, "")),
                    ("set a time for 10 minutes", ("set", 600, "")), ("Set a timer.", ("set", None, "")), ("set a wake up timer for 432 minutes", ("set", 25920, "wake up")),
                    ("how much time is left on my timer?", ("left", None, "")), ("is my pasta timer done", ("left", None, "pasta")),
                    ("cancel the pasta timer", ("cancel", None, "pasta")), ("cancel all my timers", ("cancel", None, "*")),
                    ("how do I set a timer on my oven", None), ("tell the video session to set a timer for 5 minutes", None), ("what time is it", None),
                    ("play my workout playlist", None), ("read my morning brief", None)):
        got = timers.understand(q)
        check(f"{q!r}", got == want, repr(got))
    import datetime
    noonish = datetime.datetime(2026, 12, 27, 16, 16)
    for q, want in (("Remind me in 20 minutes to check the laundry.", (1200, "check the laundry", "")),
                    ("remind me to call my mom in half an hour", (1800, "call your mom", "")), ("Remind me to ask Sarah about the phone in 5 minutes", (300, "ask sarah about the phone", "")),
                    ("set a reminder for ten minutes", (600, "", "")), ("wake me up in 30 minutes", (1800, "", "")), ("set an alarm for 10 minutes", (600, "", "")),
                    ("Wake me up at 7 tomorrow morning.", (884 * 60, "", "7 AM")), ("wake me up at seven", (884 * 60, "", "7 AM")),
                    ("set an alarm for 7:30 a.m.", (914 * 60, "", "7:30 AM")), ("remind me at 5 to feed the cat", (44 * 60, "feed the cat", "5 PM")),
                    ("remind me to feed the cat at 6 p.m.", (104 * 60, "feed the cat", "6 PM")), ("set a timer for 5:15 PM", (59 * 60, "", "5:15 PM")),
                    ("set an alarm for noon", (1184 * 60, "", "12 PM")), ("let me know in 5 minutes", (300, "", "")), ("set an alarm for four", (704 * 60, "", "4 AM"))):
        text, note, clock = timers.plainly(q, noonish)
        got = (timers.understand(text)[1], note, clock)
        check(f"{q!r}", got == want, repr(got))
    for q in ("remind me what the brief said", "let me know what you think", "what time is it", "wait, remind me who that was"):
        check(f"no timer: {q!r}", timers.understand(timers.plainly(q)[0]) is None)
    said, T = [], timers.Timers(hc.TIMERS, lambda *a: None)
    T.answer("remind me in 1 second to check the laundry", said.append)
    time.sleep(1.1)
    check("a reminder says what for", T.finished() == "Your 1 second timer is done. Check the laundry.")
    said.clear()
    T.answer("set a pasta timer for 8 minutes", said.append)
    T.answer("set a timer for 2 minutes", said.append)
    check("says what it set", said == ["Pasta timer set for 8 minutes.", "Timer set for 2 minutes."], str(said))
    T.answer("how long is left on the pasta timer", said.append)
    check("time left", said[-1] in ("8 minutes left.", "7 minutes and 59 seconds left."), said[-1])
    check("kept through a restart", len(timers.Timers(hc.TIMERS, lambda *a: None).running) == 2)
    T.answer("cancel my timer", said.append)
    check("asks which when unsure", said[-1].startswith("Which one?") and len(T.running) == 2, said[-1])
    T.answer("cancel the pasta timer", said.append)
    check("cancels the right one", len(T.running) == 1 and T.running[0]["length"] == 120)
    T.answer("Set a timer.", said.append, lambda: "Five minutes.")
    check("asks how long", said[-1] == "Timer set for 5 minutes." and "how long" in said[-2])
    T.answer("cancel all timers", said.append)
    check("cancels all", not T.running and not T.due())

    # the whole program, with a silent microphone and speaker
    out, moods = [], []

    class Heard(SilentOut):
        def __init__(self, rate): self.samplerate = rate
        def write(self, x):
            out.append((time.time(), float(np.abs(x).max())))
            time.sleep(len(x) / self.samplerate)
        abort = SilentOut.stop
    hc.synthesize = lambda text: (made.append(text), (np.full(12000, 9000, "int16"), 24000))[1]
    hc.open_speaker, hc.say = Heard, lambda t: spoken.append(t)
    hc.chime_now = lambda: None
    hc.OpenClaude = lambda *a: (_ for _ in ()).throw(OSError("not in this test"))
    hc.CFG["dim_others_to"], hc.CFG["keep_speaker_awake_minutes"] = 1, 0
    hc.Face = lambda *a: type("F", (), {"show": lambda s, mood=None, deaf=None: moods.append(mood), "close": lambda s: None})()
    quiet = hc.Ears()
    quiet.open = quiet.close = lambda: None
    hc.mic = quiet
    bot = hc.Assistant(quiet)
    made.clear()
    threading.Thread(target=bot.run, daemon=True).start()

    def room(seconds):
        until = time.time() + seconds
        while time.time() < until:
            quiet.last_block = time.time()
            quiet.blocks.put(np.random.normal(0, 0.0024, hc.BLOCK).astype("float32"))
            time.sleep(hc.BLOCK / hc.RATE)
    room(4)
    out.clear()
    bot.think = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Claude was asked"))
    bot.use_timer("set a tea timer for 2 seconds")
    end = bot.timers.running[0]["end"]
    room(4)
    loud = [t for t, level in out if level > 1000]
    check("rings on time", loud and -0.1 < loud[0] - end < 1, f"{loud[0] - end:.2f}s after it ended" if loud else "never rang")
    check("says which one", "Your tea timer is done." in made, str(made))
    bot.clicked("click")
    room(1)
    quiet_from = len(out)
    room(3)
    check("a click quiets it, and he stays awake", len(out) == quiet_from and not hc.asleep.is_set())
    hc.asleep.set()
    room(1)
    bot.use_timer("set a timer for 1 second")
    room(3)
    check("rings while he sleeps", len(out) > quiet_from)
    bot.clicked("click")
    room(1)
    check("and a click then only quiets it", hc.asleep.is_set() and not bot.ringing)
    hc.asleep.clear()

if "--saving" in PARTS:      # only what a question needs is sent to Claude
    hc.app_sessions, hc.live_sessions = lambda limit=15: [{"title": "Biology chat", "cwd": ".", "id": "a", "active": 1.0}], lambda: {}
    hc.last_words = lambda *a, **k: "words"
    sent, replies = [], []

    class Brain:
        def ask(self, text, timeout, on_text=None, stop=None):
            sent.append(text)
            r = replies.pop(0) if replies else "Fine."
            for c in r:
                on_text(c)
            return {"result": r, "session_id": "c", "context": 20000 if "brief" in text else 4000}
    bot = hc.Assistant()
    bot.brain = Brain()
    bot.think("how many cups in a pint")
    check("a plain question is sent alone", len(sent[-1]) < 120, repr(sent[-1]))
    check("remembered for an hour", bot.keep == 3600)
    bot.think("what is my biology session doing")
    check("sessions when asked", "Biology chat" in sent[-1])
    heard = []
    replies[:] = ["NEED: sessions", "It is done."]
    answer, known = bot.think("how is the biology one going", heard.append)
    check("sessions when he finds he needs them", "Biology chat" in sent[-1] and answer == "It is done." and len(known) == 1)
    check("the request for them is not spoken", "".join(heard) == "It is done.", "".join(heard))
    replies[:] = ["No."]
    heard.clear()
    bot.think("is it", heard.append)
    check("short answers are still spoken", "".join(heard) == "No.", "".join(heard))
    real_sound, real_music, ordered = hc.Assistant.switch_sound, hc.Assistant.play_music, []
    bot.switch_sound = lambda r: ordered.append(r) or "sound to the" in r
    bot.play_music = lambda r: False
    made.clear()
    hc.synthesize, hc.say = lambda text: (made.append(text), (np.full(240, 9000, "int16"), 24000))[1], lambda t: spoken.append(t)
    replies[:] = ["DO: switch my sound to the earbuds"]
    bot.handle("chained my sounds is them to my ear birds")
    check("Claude hands a sound request back, unspoken", ordered[-1] == "switch my sound to the earbuds" and not made, f"{ordered} {made}")
    replies[:] = ["DO: dance"]
    spoken.clear()
    bot.handle("dance")
    check("and he admits when nothing was done", spoken and "nothing was changed" in spoken[-1], str(spoken))
    bot.think("give me my morning brief")
    check("the brief guide comes with a brief", "MORNING BRIEF" in sent[-1])
    check("a long conversation is dropped sooner", bot.keep == 600)
    bot.think("say the brief again")
    check("but only once", "MORNING BRIEF" not in sent[-1])
    bot.forget()
    bot.think("my brief")
    check("and again in a new conversation", "MORNING BRIEF" in sent[-1])
    check("time and date need no Claude", hc.clock("What time is it?") and hc.clock("what day is it today?") and not hc.clock("what time is it in Paris"))

if "--devices" in PARTS:     # the sound that keeps the speaker on; nothing is played here
    import awake
    import struct
    wave = struct.unpack(f"<{awake.RATE * awake.SECONDS}h", awake.tone())
    check("the keep-awake sound is faint, and not plain silence", 20 < max(wave) < 40 and abs(wave[0]) + abs(wave[-1]) < 2)
    check("it skips a speaker that is off", awake.nudge("No such speaker", awake.tone()) is False)

if "--devices" in PARTS:     # a PC that has only just started
    q, looks, nap = hc.sd.query_devices, [], hc.time.sleep
    usb = {"name": "Microphone (USB PnP Audio Device)", "max_input_channels": 1}
    hc.sd.query_devices = lambda: looks.append(1) or ([usb] if len(looks) > 3 else [{"name": "Microphone (Realtek)", "max_input_channels": 2}])
    hc.time.sleep = lambda s: None
    hc.wait_for_microphone()
    check("waits for the microphone after Windows starts", len(looks) == 4, str(len(looks)))
    looks.clear()
    hc.wait_for_microphone(-1)
    check("but not for ever", len(looks) == 1)
    hc.sd.query_devices, hc.time.sleep = q, nap

if "--devices" in PARTS:     # Windows renumbering its sound devices must not send him to the wrong speaker
    listed = [{"name": "Speakers (Realtek)", "hostapi": 0, "max_output_channels": 2}, {"name": "Headset (BoomBox)", "hostapi": 1, "max_output_channels": 1}]
    q, apis = hc.sd.query_devices, hc.sd.query_hostapis
    hc.sd.query_devices, hc.sd.query_hostapis = lambda: listed, lambda i=None: {"name": ["MME", "Windows WDM-KS"][i]}
    check("a speaker that is off is not mistaken for one that is on", hc.find_device("BoomBox", "output") is None)
    hc.sd.query_devices, hc.sd.query_hostapis = q, apis
    now = hc.windows_devices()
    check("our device list matches Windows", not hc.devices_moved(), str(now))
    real, swapped = hc.windows_devices, [now[0], now[1][1:] + now[1][:1]]
    hc.windows_devices = lambda: swapped
    check("a changed order is noticed", hc.devices_moved())
    hc.windows_devices = lambda: [now[0], now[1][:-1]]
    check("a missing device is noticed", hc.devices_moved())
    done = []
    hc.windows_devices, old = (lambda: now if done else swapped), hc.rescan_devices
    hc.rescan_devices = lambda: done.append("rescan")
    opened = []
    hc.sd.OutputStream = lambda **k: opened.append((k["device"], list(done))) or type("O", (), {"start": lambda s: None})()
    hc.open_speaker = real_open_speaker
    hc.open_speaker(22050)
    check("devices are re-read before he speaks", opened and opened[0][1] == ["rescan"])
    hc.open_speaker(22050)
    check("and not when nothing changed", done == ["rescan"])
    t = time.time()
    real()
    check("checking is instant", time.time() - t < 0.05, f"{(time.time() - t) * 1000:.0f} ms")

if "--second" in PARTS:      # when Claude does not begin to answer, a second one is asked
    import subprocess
    import threading
    FAKE = """import sys, json, time
wait, name, dies = float(sys.argv[1]), sys.argv[2], sys.argv[3] == "1"
for line in sys.stdin:
    time.sleep(wait)
    if dies: sys.exit("broken")
    say = lambda d: print(json.dumps(d), flush=True)
    say({"type": "stream_event", "event": {"type": "message_start"}})
    for w in ("I am ", name):
        say({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": w}}})
        time.sleep(0.3)
    say({"type": "result", "result": "I am " + name, "session_id": name})
"""
    hc.CFG["second_try_seconds"] = 1

    def pair(*waits, dies=()):
        """A Claude whose first try waits so long, and whose second waits so long."""
        opened, plan = [], list(enumerate(waits, 1))

        class Fake(hc.OpenClaude):
            def open(self, *more):
                n, wait = plan.pop(0)
                q = subprocess.Popen([sys.executable, "-c", FAKE, str(wait), f"number {n}", str(int(n in dies))], text=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                opened.append((q, more))
                return q
        return Fake([], "."), opened

    def ask(b, **k):
        heard, began = [], time.time()
        try:
            out = b.ask("hello", k.pop("timeout", 20), heard.append, k.pop("stop", None)).get("result")
        except Exception as e:
            out = type(e).__name__
        return out, "".join(heard), time.time() - began
    b, opened = pair(0.2, 0)
    out, heard, took = ask(b)
    check("a quick answer needs no second try", out == heard == "I am number 1" and len(opened) == 1, f"{took:.1f}s")
    b, opened = pair(30, 0.2)
    out, heard, took = ask(b)
    check("a hanging one is overtaken", out == heard == "I am number 2" and took < 4, f"{heard!r} {took:.1f}s")
    time.sleep(0.3)
    check("the hanging one is closed, the other kept", opened[0][0].poll() is not None and b.q is opened[1][0] and b.q.poll() is None)
    out, heard, took = ask(b)
    check("and the kept one answers next time", out == heard == "I am number 2", f"{took:.1f}s")
    check("the conversation is carried over", b.chat == "number 2")
    b.close()
    b, opened = pair(2, 5)
    b.chat = "earlier"
    out, heard, took = ask(b)
    check("a late first answer still wins, and only one is heard", out == heard == "I am number 1", repr(heard))
    check("the second try knew the conversation", opened[1][1] == ("--resume", "earlier", "--fork-session"), str(opened[1][1]))
    b.close()
    b, opened = pair(0.1, 0, dies=(1,))
    check("one that breaks is reported", ask(b)[0] == "ConnectionError")
    b, opened = pair(2, 0.1, dies=(2,))
    check("a broken second try does no harm", ask(b)[0] == "I am number 1")
    b.close()
    stop = threading.Event()
    threading.Timer(1.5, stop.set).start()
    b, opened = pair(30, 30)
    out, heard, took = ask(b, stop=stop)
    time.sleep(0.3)
    check("interrupting stops both", out == "Interrupted" and took < 2 and all(q.poll() is not None for q, _ in opened), f"{took:.1f}s")
    b, opened = pair(30, 30)
    check("giving up works", ask(b, timeout=2)[0] == "TimeoutExpired")

if "--sleep" in PARTS:       # a click must switch the microphone off and silence him, and another must bring him back
    import threading
    hc.CFG["dim_others_to"], hc.CFG["keep_speaker_awake_minutes"] = 1, 0
    hc.OpenClaude = lambda *a: (_ for _ in ()).throw(OSError("not in this test"))
    hc.chime = lambda up=True: None
    hc.synthesize = lambda text: (np.random.randint(-9000, 9000, 22050 * 5).astype("int16"), 22050)
    written = []

    class Out:
        samplerate = 22050
        def write(self, a): written.append(time.time()); time.sleep(len(a) / 22050)
        def stop(self): pass
        abort = close = stop
    hc.open_speaker = lambda rate: Out()
    hc.say = real_say
    moods, clicks = [], []

    class Face(hc.NoFace):
        def __init__(self, on_word): clicks.append(on_word); self.mood, self.deaf = "awake", False
        def show(self, mood=None, deaf=None):
            self.mood, self.deaf = mood or self.mood, self.deaf if deaf is None else deaf
            now = "asleep" if hc.asleep.is_set() else "deaf" if self.deaf else self.mood
            if not moods or moods[-1] != now:
                moods.append(now)
    hc.Face = Face
    drowsy = hc.Ears()
    opened = []
    hc.sd.InputStream = lambda **k: type("S", (), {"start": lambda s: opened.append("on"), "close": lambda s: opened.append("off")})()
    bot = hc.Assistant(drowsy)
    threading.Thread(target=bot.run, daemon=True).start()
    while not clicks:
        time.sleep(0.05)
    click = lambda: clicks[0]("click")

    def feed(seconds):
        until = time.time() + seconds
        while time.time() < until:
            drowsy.last_block = time.time()
            if drowsy.stream:
                drowsy.blocks.put(np.zeros(hc.BLOCK, "float32"))
            time.sleep(hc.BLOCK / hc.RATE)
    hc.say("Hello.")
    check("speech works while awake", len(written) > 20)
    feed(1)
    click(); feed(1)
    check("a click switches the microphone off", drowsy.stream is None and opened[-1] == "off", str(opened))
    drowsy.open()
    check("nothing else can switch it back on", drowsy.stream is None)
    before = len(written)
    hc.say("I should not be heard.")
    check("silent while asleep", len(written) == before)
    check("the circle shows him asleep", moods[-1] == "asleep", str(moods))
    click(); feed(1)
    check("another click wakes him", drowsy.stream is not None and opened[-1] == "on" and moods[-1] == "awake", str(moods))
    talk = threading.Thread(target=hc.say, args=("A long answer that goes on.",))
    talk.start(); feed(1)
    check("the circle shows him talking", moods[-1] == "talking", str(moods))
    began = time.time()
    click(); talk.join(3)
    check("a click silences him at once", not talk.is_alive() and time.time() - began < 0.5, f"{time.time() - began:.2f}s")
    click(); feed(0.5)
    check("and he wakes again after that", moods[-1] == "awake" and drowsy.stream is not None, str(moods))

if "--circle" in PARTS:      # the real circle on the screen, for a few seconds
    import ctypes, tempfile, threading
    from ctypes import wintypes
    from pathlib import Path
    import tkinter as tk
    import face as fc
    fc.SAVED = Path(tempfile.gettempdir()) / "jarvis-test-face.json"
    fc.SAVED.unlink(missing_ok=True)
    said = []
    fc.tell = said.append
    fc.Circle.listen = lambda self: None
    front = ctypes.windll.user32.GetForegroundWindow()
    c = fc.Circle()

    def wait(seconds):
        until = time.time() + seconds
        while time.time() < until:
            c.root.update()
            time.sleep(0.01)
    wait(0.5)
    user = c.user
    area = wintypes.RECT()
    user.SystemParametersInfoW(48, 0, ctypes.byref(area), 0)
    x, y = c.root.winfo_x(), c.root.winfo_y()
    check("starts bottom right", area.right - 300 < x < area.right and area.bottom - 400 < y < area.bottom, f"{x},{y} {c.w}x{c.h}")
    check("always on top", bool(user.GetWindowLongW(c.window, -20) & 8))
    check("does not take the keyboard", ctypes.windll.user32.GetForegroundWindow() == front
          and bool(user.GetWindowLongW(c.window, -20) & 0x08000000),
          f"front {front} now {ctypes.windll.user32.GetForegroundWindow()} ours {c.window.value} style {user.GetWindowLongW(c.window, -20):#x}")
    ev = lambda name, dx=0, dy=0: c.label.event_generate(name, x=60, y=90, rootx=x + 60 + dx, rooty=y + 90 + dy)
    ev("<ButtonPress-1>"); ev("<B1-Motion>", 2, 1); ev("<ButtonRelease-1>", 2, 1); wait(0.1)
    check("a click is a click", said == ["click"] and c.root.winfo_x() == x, str(said))
    ev("<ButtonPress-1>"); ev("<B1-Motion>", -200, -150); ev("<ButtonRelease-1>", -200, -150); wait(0.2)
    check("dragging moves it and is not a click", said == ["click"] and (c.root.winfo_x(), c.root.winfo_y()) == (x - 200, y - 150))
    check("it remembers its place", c.start_place() == (x - 200, y - 150))
    fc.SAVED.write_text('{"x": 90000, "y": 90000}')
    check("a place that is off the screen is ignored", c.start_place() == (x, y))
    for mood in ("asleep", "talking", "heard", "deaf", "awake"):
        c.lines.put(mood); wait(0.4)
        check(f"shows {mood}", c.mood == mood)
    c.menu.invoke(0); wait(0.4)
    check("Hide hides it", not user.IsWindowVisible(c.window))
    check("the desktop icon can reach it", hc.show_circle()); wait(0.6)
    check("and brings it back", bool(user.IsWindowVisible(c.window)) and bool(user.GetWindowLongW(c.window, -20) & 8))
    check("and still leaves the keyboard alone", ctypes.windll.user32.GetForegroundWindow() == front)
    from PIL import ImageGrab
    a, b = c.root.winfo_x(), c.root.winfo_y()
    ImageGrab.grab((a, b, a + c.w, b + c.h), include_layered_windows=True, all_screens=True).save(Path(tempfile.gettempdir()) / "jarvis-circle.png")
    here = wintypes.POINT(a + 4, b + 4)
    user.WindowFromPoint.argtypes, user.WindowFromPoint.restype = [wintypes.POINT], ctypes.c_void_p
    check("clicks beside the circle go to what is behind", user.WindowFromPoint(here) != c.label.winfo_id())
    check("clicks on it reach it", user.WindowFromPoint(wintypes.POINT(a + c.w // 2, b + c.h - c.w // 2)) == c.label.winfo_id())
    c.menu.invoke(1)
    check("End Jarvis is passed on", said[-1] == "end")
    c.root.destroy()
    fc.SAVED.unlink(missing_ok=True)
    f = hc.Face(said.append)     # the way Jarvis really runs it
    time.sleep(3)
    check("runs beside Jarvis", f.q.poll() is None and f.starts == 1)
    f.close()
    try:
        f.q.wait(3)
    except Exception:
        pass
    check("goes away when Jarvis does", f.q.poll() is not None)

print("FAILED:" if failed else "ALL PASSED", failed or "")
sys.exit(bool(failed))
