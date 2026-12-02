"""Skills (modules): one folder per feature, so a new one touches one place, and leaving it out
(or switching it off) leaves nothing behind. See CONTRIBUTING.md, "Write a skill".

  mini/skills/news/
    module.toml      what the installer reads, no Python needed:
                       name, label, about, default (on in a fresh install), online,
                       pip = [packages], models = [{url, sha256, to, size}], helpers = [Swift helpers],
                       permissions = [shown before install], needs = [other skills]
    __init__.py      the code: the parts below
    test_news.py     its checks (tests/test_all.py finds them)

A plain file (mini/skills/x.py) works too, without module.toml. mini/commands.py loads them all, by
ORDER then name; one whose module.toml needs a skill that isn't there isn't loaded. One declares:
  FEATURE   its [features] switch (on unless config turns it off)
  HELP      (label, switch text for the panel, what it does in a few spoken words, examples)
  PHRASES   sentences for the speech grammar (whole sentences are heard far better than words)
  WORDS     {(action, target): "more words"}: extra words near-misses may use ("turn the music off")
  AI        how the AI should write its commands, e.g. "what's the weather, weather tomorrow"
  ACTIONS   the intent actions it handles
  parse(t, guard) -> Intent | None   t is normalize()d text; guard: see commands.only_words_of
  handle(a, intent)                  a is the running Assistant (a.say, a.mac, a.cfg, ...)

Optional (commands.OPTIONAL fills in what's left out). The functions only run while FEATURE is on:
  STARTS      starts of sentences whose rest can be any words ("remember that")
  ORDER       skills are tried in this order (default 50); under 50: before Mini's own rules for
              help, undo, menus and shortcuts (reminders 10, maps 20, projects 30)
  FREE_TEXT   its actions whose words can be anything: the audio is re-read without the grammar
  LOCAL_ONLY  its actions the AI may never run
  SETTINGS    {config group: rules} the panel may change, checked like settings.EDITABLE
  installed() -> bool                its model or package is present (False: the skill isn't loaded)
  tick(a, now)                       every second, from the background thread (now = time.time())
  prompt(a, text) -> str             context for the AI prompt ("" for none); text is None in a conversation
  ai_ok(command, a) -> bool          may the AI run this command of yours? (default: yes)
  woken(a)                           a clap just woke the Mac (welcome)
  status(a) -> dict                  merged into GET /status, for the panel
  health(a) -> list                  rows for the Health card (health.item(...))
  fallback(a, intent, text, app) -> bool   "open <words>" that may be yours ("run add artwork", "export
                                     media"); app = the app those words name ("" if none). True: handled.
                                     Tried by ORDER, before the AI gets words Mini doesn't know
  grammar(a) -> list                 grammar sentences known at start-up (your shortcuts' names)
  grammar_now(a) -> list             grammar sentences for the next command only (the front app's menus)
  first(a, text, intent) -> bool     before Mini's own rules (the AI: conversation mode, AI mode "always").
                                     True: handled. a.from_ai: the AI's pick; set a.ai_tried if you asked it
  unknown(a, text, intent) -> bool   words no rule or fallback claimed, and a "yes" with nothing to confirm
                                     (the AI: its question or offer). True: handled; False: "I can't find ..."
The AI module (mini/skills/ai) also sets the follow-up window: a.ai_question (it asked something back:
listen for the answer), a.last_answer (listen [listen] answer_seconds for a follow-up) and a.talk (a
conversation: keep listening). Without it, nothing is sent anywhere and Mini is fully offline.
A skill that asked something ("Which one?") sets a.asking = (answer(intent) -> handled?, time.time()):
the next sentence goes there first. a.from_ai: the command being handled is the AI's pick.

A voice module (kokoro, piper) has no parse/handle; it declares:
  voice(a, pick=None) -> engine | None   the voice to speak with for [assistant] tts (None: not this one);
                                     pick = a voice for the panel's "Listen" sample. An engine has `label`,
                                     speak(parts, play, stop), wav(text, path), warm() and a repr that says
                                     what it sounds like (cached sound files are named after it)
  VOICES      {name: label} it can choose between ([assistant] kokoro_voice), for the panel

An AI provider module (ollama, claude, openai, deepseek) has no parse/handle either; it declares:
  chat(key, p, system, messages, max_tokens, timeout, on_text) -> (reply, (tokens in, out))
                                     p = its [ai.<name>] table; on_text(answer so far) when streaming
  KEY         the environment variable for its API key ("" = needs none); keys live in the Keychain
  ready() -> bool                    can it answer without a key (Ollama: is it running)
  models(key, p) -> list             the models it offers, for the panel (from its API)
  KNOWN       models Mini knows, fastest first ("switch to the faster model"; the list when offline)
  SPOKEN      how you say its name ("deep seek"), for "use deepseek pro"
  SETTINGS    {"ai": {"<name>": {"model": str, ...}}}
The installer lists a voice or provider only when it has something to install (pip or models).

Skills are tried after Mini's own rules for menus and shortcuts (unless ORDER < 50), and
before "open/close <app>".
"""


def __getattr__(name: str):
    """SKILLS and BY_ACTION ({action: skill}), looked up when used: commands.py loads the skill
    modules, and they import from it, so this package can't import it at load time."""
    from .. import commands
    if name == "SKILLS":
        return commands.SKILLS
    if name == "BY_ACTION":
        return {action: s for s in commands.SKILLS for action in s.ACTIONS}
    raise AttributeError(name)
