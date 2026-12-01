"""Skills: one file per feature, so a new one touches one place. See CONTRIBUTING.md, "Write a skill".

Every module in this folder is a skill (mini/commands.py loads them, in name order). One declares:
  FEATURE   its [features] switch (on unless config turns it off)
  HELP      (label, switch text for the panel, what it does in a few spoken words, examples)
  PHRASES   sentences for the speech grammar (whole sentences are heard far better than words)
  WORDS     {(action, target): "more words"}: extra words near-misses may use ("turn the music off")
  AI        how the AI should write its commands, e.g. "what's the weather, weather tomorrow"
  ACTIONS   the intent actions it handles
  parse(t, guard) -> Intent | None   t is normalize()d text; guard: see commands.only_words_of
  handle(a, intent)                  a is the running Assistant (a.say, a.mac, a.cfg, ...)

Skills are tried after Mini's own rules for reminders, maps, projects, menus and shortcuts, and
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
