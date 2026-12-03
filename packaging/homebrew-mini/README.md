# homebrew-mini (the tap)

This folder is the whole tap repo, ready to copy. Once it's published, anyone can run:

    brew tap nathanaeldousa/mini
    brew trust --formula nathanaeldousa/mini/mini
    brew install mini
    mini-setup          (features and downloads, then Mini.app starts and the dashboard opens)

`brew trust` is needed once: Homebrew only installs formulas from third-party taps you trust.

## Publish it (the owner does this, once)

1. **Make the release.** On `main`, with the Homebrew changes merged (`mini/paths.py`, `.homebrew` in run.sh/install.sh):

       git tag v0.1.0
       git push origin v0.1.0

   (Optional: a GitHub release for the tag: `gh release create v0.1.0 --generate-notes`.)
   The repo must be public: Homebrew downloads the tarball without signing in.

2. **Get the tarball's checksum** and put it in `Formula/mini.rb` in place of `REPLACE_WITH_THE_RELEASE_TARBALL_SHA256`:

       curl -fsSL https://github.com/NathanaelDousa/Mini/archive/refs/tags/v0.1.0.tar.gz | shasum -a 256

3. **Make the tap repo**: a new public GitHub repo named exactly `homebrew-mini` under `NathanaelDousa`, holding
   this folder's contents (`Formula/mini.rb`, this README):

       gh repo create NathanaelDousa/homebrew-mini --public
       cp -R packaging/homebrew-mini /tmp/homebrew-mini && cd /tmp/homebrew-mini
       git init -b main && git add . && git commit -m "Mini 0.1.0"
       git remote add origin https://github.com/NathanaelDousa/homebrew-mini.git && git push -u origin main

4. **Check it**. Run the tap, trust, and install commands above, then run `brew test mini && brew audit --strict mini`.

## A new version

Tag `vX.Y.Z`, then in the tap change `url` to the new tag, put the new sha256 (step 2), commit, push.
Users get it with `brew upgrade mini`, then run `mini-setup` again (new Python packages, new models).
Mini.app keeps running the new code (it points at `opt/mini/libexec`, which stays the same), and it's only
rebuilt when `ui/MiniMenu.swift` changed, so the microphone and automation permissions stay.

## Where things are

- Code: `$(brew --prefix)/opt/mini/libexec` (replaced by every upgrade; marked by a `.homebrew` file).
- Your data: `~/Library/Application Support/Mini`: the venv, models, `config.local.toml`, `state.json`,
  `memory.json`, `reminders.json`, the built helpers (`bin/`) and `mini.log`. Upgrades don't touch it.
  `MINI_DATA=/some/folder` puts it somewhere else. A git checkout keeps everything in its own folder, as before.
- Moving from a git checkout: `mini-setup --from ~/path/to/Mini` copies its settings, state, memory, reminders and
  models (only what isn't there yet; nothing is moved or deleted).

## Mini.app

`mini-setup` builds `~/Applications/Mini.app` (on your Mac, ad-hoc signed, so no cask or notarized download is
needed), registers it as a login item and opens it. The app runs Mini as its child process, so macOS asks for the
microphone and automation for "Mini". `mini-setup --no-autostart` skips the login item; `--terminal` skips the app
(then start Mini with `mini`). This replaces `brew services`: the formula has no service any more, and
`mini-setup` removes an old `brew services` entry so Mini doesn't run twice.

A cask would only make sense with a signed, notarized `Mini.app` in each GitHub release; not worth it for now.

## Uninstall

`mini-uninstall` stops Mini, removes `~/Applications/Mini.app`, its login item and its macOS permissions, asks
whether to delete your data folder and the API keys in the Keychain (`--yes`: without asking, `--keep-data`: keep
them), then runs `brew uninstall mini`. Then `brew untap nathanaeldousa/mini` if you like.

## Test the formula locally (before publishing)

    brew tap-new nathanaeldousa/mini-local --no-git
    cp packaging/homebrew-mini/Formula/mini.rb "$(brew --repo nathanaeldousa/mini-local)/Formula/"
    brew trust --formula nathanaeldousa/mini-local/mini
    brew install --HEAD nathanaeldousa/mini-local/mini       # HEAD = main on GitHub: the changes must be pushed there
    brew test mini
    brew uninstall mini && brew untap nathanaeldousa/mini-local

`brew install --build-from-source ./Formula/mini.rb` needs the real tag and sha256 first (step 1-2).
