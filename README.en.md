# Assistant for Windows

[Русский](README.md) · [Roadmap](ROADMAP.md)

Desktop chat, speech, timers and scheduled tasks for Windows x64. The beta installer includes Python and dependencies. Windows needs WebView2 Runtime. Install Ollama separately to chat with a local model. Download a model from Settings → Model. Piper, voices and Whisper models require an initial download.

Choose English at the top of Settings. Set the response language in General and the speech language in Recognition separately. Try “What day is tomorrow?” or “Convert 2.5 km to meters”. Some advanced hints, commands and system responses are still in Russian.

The profile lives in %LOCALAPPDATA%\Assistant. Source and installed builds share this profile by default. Close the app including the tray before updating. Uninstalling keeps the profile. Private mode disables new chat and fact storage. Google recognition sends audio to the cloud. Online tools and remote models may send text.

## Development

Use Python 3.12 x64 and run run.bat. Run run.bat --check for dependency checks and run.bat --smoke for a disposable WebView2 session. Build from a clean checkout using packaging/build.ps1 with -Compiler pointing to Inno Setup 7.1.1 ISCC.exe. The unsigned installer and SHA-256 are written to dist.
