"""Plays the five male Supertonic voices on the speaker: python voice_samples.py (add F for the female ones)"""
import sys
import hey_claude as hc
kind = "F" if "F" in sys.argv[1:] else "M"
for n in range(1, 6):
    hc.CFG["voice"] = f"supertonic:{kind}{n}"
    hc.say(f"This is voice {n}. It's fifty-four degrees in Denver, with a chance of drizzle later on.")
