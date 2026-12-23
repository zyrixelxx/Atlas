# Atlas · Development

[Русский](DEVELOPMENT.md) · [Home](../README.en.md)

## Environment

Use Windows x64, Python 3.12 x64 with the Python Launcher, WebView2 Runtime, Git and Node.js for JavaScript checks. Run PowerShell at the repository root. Each session gets an isolated profile.

```powershell
$env:PYTHONUTF8 = '1'
$env:ASSISTANT_DATA = Join-Path $env:TEMP ("atlas-dev-" + [guid]::NewGuid())
.\run.bat --check
.\.venv\Scripts\python.exe main.py
```

Initial setup downloads the versions in [requirements.txt](../requirements.txt). UI tests and built-in commands need no model. For generation install Ollama or configure a provider. Quit the app including the tray before testing.

## Project map

- `main.py`, `app/` — WebView2 host, JavaScript bridge, events and preferences.
- `core/agent.py`, `core/generation.py`, `core/router.py` — routing, generation and tool calls.
- `core/stt.py`, `core/tts.py`, `core/audio.py` — transcription, synthesis and audio.
- `core/storage.py`, `core/memory.py`, `core/secrets.py` — profile, SQLite and credentials.
- `ui/` — HTML, CSS, JavaScript. Keep both languages in sync in locale.js and english.js.

## Before committing

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
Get-ChildItem ui\*.js | ForEach-Object {
    node --check $_.FullName
    if ($LASTEXITCODE) { throw $_.Name }
}
.\run.bat --smoke
git diff --check
git diff --cached --check
git status --short
```

Add regression tests for fixes. Check both locales and offline behavior. Keep real profiles, conversations, logs and models out of Git. Scan staged files and history with Gitleaks before pushing. Include the change, verification and data impact in pull requests.

## Build and verification

Use a clean checkout and a fresh .venv. The build includes installed packages. Install Inno Setup 7.1.1 and supply the path to ISCC.exe.

```powershell
.\packaging\build.ps1 -Compiler "C:\Tools\Inno Setup 7\ISCC.exe"
$file = "dist\Atlas-$(Get-Content VERSION -First 1)-Setup.exe"
if ((Get-FileHash $file -Algorithm SHA256).Hash -ne (Get-Content "$file.sha256" -First 1)) {
    throw "SHA-256 mismatch"
}
```

Complete the [licensing checklist](THIRD_PARTY.md) before distribution. On clean Windows test startup without Python, missing Ollama, model installation, microphone, speech, both languages, restart, upgrade and uninstall with profile retention. Record Windows version, tested EXE SHA-256 and each result.
