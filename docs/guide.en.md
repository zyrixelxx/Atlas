# Atlas · User guide

## 8.5.0-beta.5

Performance controls the avatar frame rate, Whisper and Piper preload, and Ollama idle timeout (1, 5, 15 or 30 minutes from the next request). Power saver caps rendering at 15 FPS and skips startup warm-up. Diagnostics reports assistant, WebView2 and system-wide Ollama memory. Turn off the microphone and wait for active work to finish before releasing models.

Appearance controls chat text size, avatar visibility and full-width chat. Window bounds persist across launches. Ask “What can you do?” for local help. Shortcuts insert editable text. Editing sends a new message and requires reattaching files. Regeneration uses the main model with commands disabled. TXT and MD export visible messages.

About opens the data folder and transfers selected interface, performance, speech and generation preferences through JSON. Keys, URLs, paths, instructions, history and commands are excluded. Hardware results are cached for a day and can be refreshed in Model. Local Ollama downloads check catalog estimates plus a 256 MiB reserve. Unknown tags check only the reserve. Remote servers skip the local check.

[Atlas](../README.en.md) · [Roadmap](../ROADMAP.md)

Desktop chat, speech, timers and scheduled tasks for Windows x64. A locally built beta installer includes Python and dependencies. Windows needs WebView2 Runtime. Install Ollama separately to chat with a local model. Download a model from Settings → Model. Piper, voices and Whisper models require an initial download.

Select English under Settings → General → Interface language or in Quick start. Set the response language in General and the speech language in Recognition separately. Try “What day is tomorrow?” or “Convert 2.5 km to meters”. In Quick start, choose Use English for both to set the response and recognition languages together. Ctrl+F searches settings in both languages. Press Enter to open the first result. Try “new tab”, “set a timer for 10 minutes” or “remind me in 20 minutes to call home”. All built-in packs include English phrases. Device names, editable prompt text and feed content keep their original language. Some runtime errors can still appear in Russian.

The profile lives in %LOCALAPPDATA%\Assistant. Source and installed builds share this profile by default. Close the app including the tray before updating. Uninstalling keeps the profile. Private mode disables new chat and fact storage. Google recognition sends audio to the cloud. Online tools and remote models may send text.

## Chat and speech

Click a suggestion to edit it before sending. Press Ctrl+M in automatic mode or hold F2 in push-to-talk mode. Esc stops the current response. After activation, try “mute microphone”, “mute replies” or “unmute replies”. During playback, voice interruption requires a loaded local Whisper model. Background noise and speaker echo can affect detection.

Choose Appearance → Reactor → Aurora for the new animated avatar or select the classic reactor. Use Avatar animation to control motion independently of Windows.

## Development

Use Python 3.12 x64 and run run.bat. Run run.bat --check for dependency checks and run.bat --smoke for a disposable WebView2 session. Build from a clean checkout using packaging/build.ps1 with -Compiler pointing to Inno Setup 7.1.1 ISCC.exe. The unsigned installer and SHA-256 are written to dist.
