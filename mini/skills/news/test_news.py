"""The news skill (feeds faked: no network)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tests"))
from common import *  # noqa: E402,F401,F403
RSS = (b'<rss><channel><title>BBC News</title>'
       b'<item><title>Storm hits the coast</title><description>Floods &amp; rescues in the south.</description></item>'
       b'<item><title>Apple shows a new Mac</title><description>&lt;p&gt;It is fast.&lt;/p&gt;</description></item>'
       b'<item><title>Elections called</title><description>Vote in March.</description></item>'
       b'<item><title>Fourth story</title></item></channel></rss>')
ATOM = (b'<feed xmlns="http://www.w3.org/2005/Atom"><title>The Verge</title>'
        b'<entry><title>Apple Vision update</title><content type="html">&lt;b&gt;New&lt;/b&gt; things</content></entry></feed>')
check("news: RSS", news.read_feed(RSS)[1][1], {"title": "Apple shows a new Mac", "summary": "It is fast."})
check("news: Atom", news.read_feed(ATOM), ("The Verge", [{"title": "Apple Vision update", "summary": "New things"}]))
nw = Assistant(load_config(), dry_run=True)
nw.cfg["news"] = {"feeds": ["top https://bbc.test/rss", "tech https://verge.test/rss", "local file:///etc/passwd"]}
check("news: only http(s) feeds", list(news.feeds(nw.cfg)), ["top", "tech"])
check("news: parse", [(i.action, i.target) for i in map(lambda t: parse(t, nw.phrases),
      ["what's the latest news", "tech news", "any news about apple", "what's going on in tech", "headlines"])],
      [("news", ""), ("news", "tech"), ("news", "apple"), ("news", "tech"), ("news", "")])
got = []
news._get = lambda url: got.append(url) or (RSS if "bbc" in url else ATOM)
said = []
nw.mac.say = lambda text: said.append(text if isinstance(text, str) else " ".join(text))
nw.handle("what's the latest news")
check("news: reads three", said[-1], "Here's the latest news. One: Storm hits the coast. Two: Apple shows a new Mac. "
      "Three: Elections called.")
check("news: the follow-up window opens", nw.last_answer[1] == said[-1], True)
check("news: headlines go to the AI", ("4. Fourth story" in aimod.ai_prompt(nw, "tell me more about the second one"),
                                       "Floods & rescues" in aimod.ai_prompt(nw, "x")), (True, True))
nw.handle("any news about apple")
check("news: search all feeds, cached", (said[-1], got),
      ("Here's the news about apple. One: Apple shows a new Mac. Two: Apple Vision update.",
       ["https://bbc.test/rss", "https://verge.test/rss"]))
news._get = lambda url: (_ for _ in ()).throw(OSError("offline"))
news._cache.clear()
nw.handle("tech news")
check("news: offline", said[-1], "I couldn't get the news right now.")
news.last["t"] = 0
check("news: old headlines leave the prompt", "Fourth story" in aimod.ai_prompt(nw, "x"), False)

finish()
