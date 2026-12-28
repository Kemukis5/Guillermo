# Guillermo

An always-listening voice assistant for Windows. You talk to it by saying **"Hey Jarvis"**.

Microphone -> speech detector -> local Whisper -> "Hey Jarvis"? -> Claude Code -> a voice made on your PC.

Audio never leaves the PC. Only the words of a request that follows "Hey Jarvis" go to Claude, and many things never do:

| Say | Done on the PC, without Claude |
|---|---|
| "Set a pasta timer for 8 minutes", "remind me in 20 minutes to check the laundry", "wake me up at 7" | yes |
| "Play my Workout playlist", "pause the music", "what song is this?" (Spotify's desktop app) | yes |
| "Switch my sound to my earbuds" | yes |
| "What time is it?" | yes |
| Weather, questions, web searches, your Claude Code sessions, a morning brief from a Google Doc | asks Claude |

It speaks only when spoken to, except when a timer you set runs out. Say "Hey Jarvis, stop" to cut it off. Click the circle on
the screen to put it to sleep or wake it.

## Setup

1. Windows 10 or 11, Python 3.12, and [Claude Code](https://claude.com/claude-code), signed in.
2. `py -3.12 -m pip install numpy sounddevice faster-whisper onnxruntime supertonic pillow`
3. Copy `config.example.json` to `config.json` and put in your own devices, city and names.
   `py -3.12 hey_claude.py --devices` lists your devices. Every setting is explained at the top of `hey_claude.py`.
4. Optional: `py -3.12 make_voice.py` makes the voice use less memory, once supertonic has downloaded it.
5. Open `Start Jarvis.bat`. `tools/start-with-windows.ps1` makes it start when you sign in.

The first start downloads the speech model. Requests use your Claude plan.

## If something does not work

Read `jarvis.log` first: it shows what was heard, what was answered, and why a call was ignored.

| What happens | Try |
|---|---|
| It answers videos or other people | Raise `agree_threshold` a little, such as 0.2 |
| It misses you when you are far away | Lower `speech_threshold`, and check that `microphone` names the right device |
| "Hey Jarvis, stop" is not heard while it talks | Lower `interrupt_threshold`, such as 0.2 |
| A Bluetooth speaker turns itself off | Set `speaker` to its name and `keep_speaker_awake_minutes` to 5 |
| The sound cuts in and out | See whether another program is using most of the processor |

## Tests

`py -3.12 test_hey_claude.py --timers` runs one part; the top of the file lists the others. They are silent, except `--aloud`.

## Credits

- Wake word: models from [openWakeWord](https://github.com/dscripka/openWakeWord), in `wake/`, licensed
  [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) (not for commercial use)
- Speech recognition: [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- Voice: [Supertonic](https://github.com/supertone-inc/supertonic)
- Weather: [Open-Meteo](https://open-meteo.com) and weather.gov
