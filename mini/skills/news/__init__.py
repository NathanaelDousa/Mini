"""News: "what's the latest news", "tech news", "any news about apple". Headlines come from RSS
feeds ([news] feeds in config.toml, editable in the panel): free, no key or account. Mini reads a
few, keeps them in memory, and sends them along with AI questions for 15 minutes, so "tell me more
about the second one" and "why did that happen" just work in the follow-up window."""
import html
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

from ...commands import Intent

FEATURE = "news"
HELP = ("News", "Headlines from RSS feeds you pick (online, no key)", "read the news",
        ["what's the latest news", "tech news", "any news about apple"])
STARTS = ["any news about", "news about", "what's the news about", "what's going on in"]
PHRASES = [f"{s} [unk]" for s in STARTS] + [
    "news", "the news", "latest news", "the latest news", "what's the news", "what's the latest news",
    "what is the latest news", "what's in the news", "headlines", "the headlines", "what are the headlines",
    "read the news", "tech news", "dutch news", "business news", "science news", "world news"]
WORDS = {}
AI = "what's the news, tech news, news about <topic>"
ACTIONS = ["news"]
SETTINGS = {"news": {"feeds": [str]}}

READ, KEEP, CACHE_SECONDS, CONTEXT_SECONDS = 3, 8, 300, 15 * 60
_cache: dict[str, tuple[float, str, list[dict]]] = {}    # url -> (when, source name, items)
last: dict = {}                                          # what was read: {"t", "source", "items"}


def feeds(cfg: dict) -> dict[str, str]:
    """{"top": url, "tech": url, ...} from lines like "tech https://…". Only http(s): never file://."""
    out = {}
    for line in cfg.get("news", {}).get("feeds", []):
        name, _, url = str(line).strip().partition(" ")
        if re.match(r"https?://\S+$", url.strip()):
            out[name.lower()] = url.strip()
    return out


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mini"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read(3_000_000)


def _text(el, *names) -> str:
    for child in el:
        if child.tag.rsplit("}", 1)[-1] in names and (child.text or "").strip():
            return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", child.text)).split())
    return ""


def read_feed(data: bytes) -> tuple[str, list[dict]]:
    """RSS or Atom -> (source name, [{"title", "summary"}])."""
    root = ET.fromstring(data)
    channel = next((e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == "channel"), root)
    items = [{"title": _text(e, "title"), "summary": _text(e, "description", "summary", "content")[:500]}
             for e in root.iter() if e.tag.rsplit("}", 1)[-1] in ("item", "entry")]
    return _text(channel, "title"), [i for i in items if i["title"]]


def fetch(url: str) -> tuple[str, list[dict]]:
    hit = _cache.get(url)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1], hit[2]
    source, items = read_feed(_get(url))
    _cache[url] = (time.time(), source, items)
    return source, items


def prompt(a, text: str) -> str:
    """For the AI prompt: the headlines just read out, numbered as spoken, while they're fresh."""
    if not last or time.time() - last["t"] > CONTEXT_SECONDS:
        return ""
    lines = "\n".join(f"{n}. {i['title']}: {i['summary']}" for n, i in enumerate(last["items"], 1))
    return (f"\nYou just read the user news headlines{' from ' + last['source'] if last['source'] else ''} "
            f"(the first {READ} out loud, numbered as below). Answer questions about them from this, and say so if it doesn't tell:\n{lines}")


def parse(t: str, guard: bool = True) -> Intent | None:
    if re.fullmatch(r"(read |what s |what is |what are |any )?(in )?(the )?(latest )?(news|headlines)( today)?", t):
        return Intent("news")
    if m := re.fullmatch(r"(?:what s |what is )?(?:any |the |latest )*news (?:about|on|from|in) (?:the )?(.+)", t) or \
            re.fullmatch(r"what s (?:the news about|going on in) (?:the )?(.+)", t) or \
            re.fullmatch(r"(?:what s the )?(?:latest )?(\w+) news", t):
        return Intent("news", m.group(1))
    return None


def handle(a, intent: Intent) -> None:
    urls = feeds(a.cfg)
    if not urls:
        return a.say("Add a news feed in Settings, under News.")
    topic = intent.target if intent.target not in ("world", "top", "today") else ""
    try:
        if not topic or topic in urls:
            source, items = fetch(urls.get(topic) or next(iter(urls.values())))
        else:                                    # "news about apple": search every feed
            source, items = "", []
            for url in urls.values():
                try:
                    found = fetch(url)[1]
                except (OSError, ET.ParseError) as e:
                    print(f"  (news: {url}: {e})")
                    continue
                items += [i for i in found if i not in items
                          and re.search(rf"\b{re.escape(topic)}\b", f"{i['title']} {i['summary']}", re.I)]
    except (OSError, ET.ParseError) as e:
        print(f"  (news: {e})")
        return a.say("I couldn't get the news right now.")
    if not items:
        return a.say(f"I found nothing about {topic} in your news feeds." if topic else "There's no news right now.")
    last.update(t=time.time(), source=source, items=items[:KEEP])
    words = ["One", "Two", "Three"]    # READ of them
    intro = (f"Here's the news about {topic}." if topic and topic not in urls else
             f"Here's the latest {topic + ' ' if topic else ''}news.")
    spoken = intro + " " + " ".join(f"{words[n]}: {i['title'].rstrip('.')}." for n, i in enumerate(items[:READ]))
    a.say(spoken)
    # Like an AI answer: the follow-up window opens, and questions in it go to the AI, no wake word
    a.last_answer = ("what's the news" + (f" about {topic}" if topic else ""), spoken, time.time())
