"""Spotify: "next song", "pause the music", "what's playing"."""
import re

from ...commands import Intent

FEATURE = "spotify"
HELP = ("Spotify", "Next song, pause, what's playing", "play and skip music", ["next song", "pause the music", "what's playing"])
PHRASES = ["next", "next song", "next track", "skip", "skip this song", "previous song", "previous track", "last song",
           "pause", "pause the music", "stop the music", "play", "play music", "play some music", "resume",
           "resume the music", "what's playing", "what is playing", "what song is this"]
WORDS = {("music", "pause"): "turn off", ("music", "next"): "play"}
AI = "next song, previous song, pause the music, play music, what's playing"
ACTIONS = ["music"]


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.fullmatch(r"(next|skip)( (the |this )?(song|track))?", t):
        return Intent("music", "next")
    if re.fullmatch(r"(previous|last) (song|track)|go back a (song|track)", t):
        return Intent("music", "previous")
    if re.fullmatch(r"(pause|stop)( (the )?(music|song|spotify))?", t) and t != "stop":
        return Intent("music", "pause")       # before "close": "stop the music" pauses, it doesn't quit Spotify
    if re.fullmatch(r"(play|resume)( (the |some )?(music|song|spotify))?", t):
        return Intent("music", "play")
    if re.match(r"^whats?\b.*\b(playing|song)\b", t):
        return Intent("music", "now")
    return None


def handle(a, intent: Intent) -> None:
    now_playing = a.mac.spotify(intent.target)
    if intent.target == "now":
        a.say(f"This is {now_playing}." if now_playing else "Nothing is playing.")
