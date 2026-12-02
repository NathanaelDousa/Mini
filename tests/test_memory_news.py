"""Plain checks: memory, news"""
from common import *  # noqa: F401,F403

# ── memory ──
from mini.skills import memory
memory.PATH = Path(tempfile.mkdtemp()) / "memory.json"      # never the real memory.json
mem = Assistant(load_config(), dry_run=True)
said = []
mem.mac.say = lambda text: said.append(text if isinstance(text, str) else " ".join(text))
check("memory: parse", [(i.action, i.target) for i in map(lambda t: parse(t, mem.phrases),
      ["remember that i'm vegetarian", "remember my girlfriend is called sara", "what do you know about me",
       "forget that i'm vegetarian", "forget everything about me"])],
      [("remember", "i m vegetarian"), ("remember", "my girlfriend is called sara"), ("recall", ""),
       ("forget", "i m vegetarian"), ("forget", "*")])
mem.handle("remember that i'm vegetarian")
mem.handle("remember my girlfriend is called sara")
check("memory: said back as 'you'", said[-1], "Got it. I'll remember that your girlfriend is called sara.")
mem.handle("what do you know about me")
check("memory: recall", said[-1], "You told me: you're vegetarian. your girlfriend is called sara.")
check("memory: in the AI prompt", ('"i m vegetarian"' in mem.ai_prompt("x"), '"i m vegetarian"' in mem.talk_prompt()), (True, True))
mem.handle("forget that i am vegetarian")
check("memory: forget the closest one", [f["fact"] for f in memory.facts()], ["my girlfriend is called sara"])
mem.handle("forget everything about me")
mem.handle("yes")
check("memory: forget everything after yes", memory.facts(), [])
check("memory: panel add + forget", (memory.change(mem, {"add": "I like short answers"}),
      memory.change(mem, {"forget": "I like short answers"})), (["I like short answers"], []))

# ── news (feeds faked: no network) ──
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
check("news: headlines go to the AI", ("4. Fourth story" in nw.ai_prompt("tell me more about the second one"),
                                       "Floods & rescues" in nw.ai_prompt("x")), (True, True))
nw.handle("any news about apple")
check("news: search all feeds, cached", (said[-1], got),
      ("Here's the news about apple. One: Apple shows a new Mac. Two: Apple Vision update.",
       ["https://bbc.test/rss", "https://verge.test/rss"]))
news._get = lambda url: (_ for _ in ()).throw(OSError("offline"))
news._cache.clear()
nw.handle("tech news")
check("news: offline", said[-1], "I couldn't get the news right now.")
news.last["t"] = 0
check("news: old headlines leave the prompt", "Fourth story" in nw.ai_prompt("x"), False)

finish()
