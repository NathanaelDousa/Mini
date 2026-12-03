# Homebrew formula for Mini. Lives in the tap repo nathanaeldousa/homebrew-mini as Formula/mini.rb
# (see packaging/homebrew-mini/README.md for how to publish it).
#
#   brew tap nathanaeldousa/mini
#   brew trust --formula nathanaeldousa/mini/mini
#   brew install mini
#   mini-setup          (once, and after each upgrade: features, Python packages, models; asks before each
#                        download. Then ~/Applications/Mini.app runs Mini, starts at login, and the dashboard opens.)
#
# The code lives in libexec, which `brew upgrade` replaces. Your data (venv, models, settings, state,
# memory, reminders) lives in ~/Library/Application Support/Mini: the `.homebrew` file below
# tells run.sh, install.sh and mini/paths.py to use it. Mini.app is the login item (no `brew services`).
class Mini < Formula
  desc "Offline-first voice and clap assistant for macOS"
  homepage "https://github.com/NathanaelDousa/Mini"
  url "https://github.com/NathanaelDousa/Mini/archive/refs/tags/v0.2.5.tar.gz"
  sha256 "c308f16e60362d1f489c966b980e7ea953101567b17d84fdb4d828be9c126b89"
  license "MIT"
  head "https://github.com/NathanaelDousa/Mini.git", branch: "main"

  depends_on arch: :arm64
  depends_on :macos
  depends_on "python@3.13"

  def install
    libexec.install Dir["*"]
    (libexec/".homebrew").write ""
    (bin/"mini").write <<~SH
      #!/bin/bash
      exec "#{opt_libexec}/run.sh" "$@"
    SH
    # --from DIR (first): also copy settings, memory, reminders and models from a git checkout of Mini.
    (bin/"mini-setup").write <<~SH
      #!/bin/bash
      export PATH="#{Formula["python@3.13"].opt_libexec}/bin:$PATH"
      cd "#{opt_libexec}" || exit 1
      from=()
      while [ "$1" = --from ]; do
        [ -n "$2" ] || { echo "--from needs a folder"; exit 1; }
        from+=("$2"); shift 2
      done
      # Copies only what the data folder doesn't have yet; nothing is moved or deleted.
      python3 -m mini.paths migrate "#{HOMEBREW_CELLAR}/mini"/*/libexec "${from[@]}" || exit 1
      exec ./install.sh "$@"
    SH
    # Stops Mini, removes Mini.app, its login item and permissions; asks about your data and keys; brew uninstall.
    (bin/"mini-uninstall").write <<~SH
      #!/bin/bash
      exec "#{opt_libexec}/uninstall.sh" "$@"
    SH
  end

  def caveats
    <<~EOS
      Run once (and again after `brew upgrade mini`):
        mini-setup
      It asks which features you want and before each download (speech model ~40 MB, Kokoro voice ~115 MB),
      then installs ~/Applications/Mini.app, starts it at login and opens the dashboard
      (--no-autostart: not at login, --terminal: no app, --features news,maps: skip the checklist).
      Allow the microphone for "Mini" when macOS asks.
      Coming from a git checkout? Copy its settings and models over (nothing is moved):
        mini-setup --from ~/path/to/Mini
      Your data: ~/Library/Application Support/Mini   Dashboard: http://127.0.0.1:8765
      In a terminal instead: mini
      Remove it all: mini-uninstall   (asks before deleting your data and API keys)
    EOS
  end

  test do
    assert_predicate libexec/"run.sh", :executable?
    assert_predicate libexec/"install.sh", :executable?
    assert_predicate libexec/"ui/build.sh", :executable?
    assert_predicate bin/"mini", :executable?
    assert_predicate bin/"mini-setup", :executable?
    assert_predicate bin/"mini-uninstall", :executable?
    ENV.prepend_path "PATH", Formula["python@3.13"].opt_libexec/"bin"
    cd libexec do
      assert_match "Library/Application Support/Mini", shell_output("python3 -m mini.paths")
    end
  end
end
