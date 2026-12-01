# Homebrew formula draft, for a future tap (brew tap nathanaeldousa/mini). Not tested end to end:
# the url/sha256 need a tagged release, and the models still come from ./install.sh on first run.
#
#   brew install --HEAD nathanaeldousa/mini/mini
#   mini-setup          (once: Python packages, speech model, voice)
#   mini                (start; or: brew services start mini)
class Mini < Formula
  desc "Offline-first voice and clap assistant for macOS"
  homepage "https://github.com/NathanaelDousa/Mini"
  url "https://github.com/NathanaelDousa/Mini/archive/refs/tags/v0.1.0.tar.gz"
  sha256 "REPLACE_WITH_THE_RELEASE_TARBALL_SHA256"
  license "MIT"
  head "https://github.com/NathanaelDousa/Mini.git", branch: "main"

  depends_on :macos
  depends_on arch: :arm64
  depends_on "python@3.13"

  def install
    # Mini keeps its venv, models and settings next to its code, so it lives in libexec
    # and is set up there by its own installer (terminal-only: no menu bar build needed).
    libexec.install Dir["*"]
    (bin/"mini").write <<~SH
      #!/bin/bash
      exec "#{libexec}/run.sh" "$@"
    SH
    (bin/"mini-setup").write <<~SH
      #!/bin/bash
      cd "#{libexec}" && PATH="#{Formula["python@3.13"].opt_bin}:$PATH" ./install.sh --terminal "$@"
    SH
  end

  def caveats
    <<~EOS
      Run once to download the speech model (~40 MB) and a voice (~100 MB):
        mini-setup
      Then start it with `mini`. Settings: http://127.0.0.1:8765
      macOS asks for the microphone the first time.
    EOS
  end

  service do
    run [opt_bin/"mini"]
    keep_alive true
    log_path var/"log/mini.log"
    error_log_path var/"log/mini.log"
  end

  test do
    assert_predicate libexec/"run.sh", :executable?
  end
end
