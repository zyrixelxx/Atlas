# Atlas · Privacy

[Русский](PRIVACY.md) · 8.5.0 Beta 5 · 24 December 2026

Atlas runs on your PC without an Atlas account. This version has no dedicated Atlas telemetry service. Settings, components and commands determine network activity. A local language model can still be used alongside online features.

## Local storage

- The default profile in `%LOCALAPPDATA%\Assistant` holds settings, device and hardware information, commands, schedules, uploads, logs, backups and `assistant.sqlite3` with conversations, facts and tasks. `ASSISTANT_DATA` overrides the path. A `portable.flag` next to the app selects portable storage. First launch can copy older data from the application folder.
- The API key form writes to `secrets.json`. Atlas tries Windows DPAPI for the current account. If protection fails, the fallback is unencrypted Base64. Keep profiles private. URLs, prompts and commands can also include sensitive data. Settings export only includes selected fields.
- Optional conversation logs can contain full prompts, file contents, replies and tool results. Chat log cleanup targets 14 days. Diagnostic logs, backups, TXT/MD exports and third-party data have separate lifetimes.
- Piper and voices live in `piper` and `voices` beside the application. Whisper uses the profile. Ollama and WebView2 can maintain their own storage.

## Network activity

| Feature | Data and recipient |
| --- | --- |
| Startup and setup | Weather can load automatically outside private mode. Open-Meteo receives the city and coordinates. GitHub, Hugging Face and model hosts receive download requests, IP addresses and technical metadata. |
| Microphone | With the microphone on, Whisper transcribes locally. Google mode sends speech clips to Google. Wake-word detection uses Whisper before activation. |
| Chat and files | The selected model receives your prompt, context, instructions and potentially file text, images, memories and tool output. Ollama defaults to this PC. Cloud providers, remote Ollama servers and proxies receive data over the network. |
| Search and actions | Search engines, RSS, news, Telegram and other sources receive relevant requests. Authorized desktop control can send screenshots to the selected model. Commands, macros and scheduled tasks can launch other software. |

## Control and deletion

For local use, choose a local Ollama model and Whisper. Disable unwanted online features. Private mode stops new chat and fact storage, detailed conversation logging and Google recognition. It does not block all network requests or erase existing data.

Clear history, memory and logs in Settings. To remove the profile, open its folder from About, quit Atlas including the tray, then remove the intended files and backups. Review older installations, models and exports separately. Uninstalling retains the profile. Providers handle previously transmitted data under their own policies.

For privacy questions, visit the [project page](https://github.com/zyrixelxx/Atlas). Issues and discussions may be public. Do not attach credentials, conversations, recordings or full logs.
