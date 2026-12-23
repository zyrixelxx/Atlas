<div align="center">
  <img src="docs/images/atlas.svg" width="88" alt="Atlas">
  <h1>Atlas</h1>
  <strong>A Windows voice assistant with local models and quick commands</strong>
  <p>Speak, type or run a familiar task with a single phrase.</p>
  <p><a href="README.md">Русский</a> · <a href="README.en.md">English</a> &nbsp; / &nbsp; Windows x64 · Python 3.12 · Beta 5 · MIT</p>
</div>

![Atlas with the Aurora avatar and a sample conversation](docs/images/chat-en.png)

<sub>WebView2 screenshot with a sample conversation and a customized assistant name.</sub>

## Try it out

| Say or type | What happens |
| --- | --- |
| “What can you do?” | Atlas lists available features without calling a language model. |
| “Set a timer for 10 minutes” | A timer appears in Schedule. |
| “System information” | Atlas checks the computer's resources. |
| “Outline a presentation from this file” | Attach a document and choose a local or cloud model. |

## Run from source

Install [Python 3.12 x64](https://www.python.org/downloads/windows/), [Git](https://git-scm.com/downloads/win) and the [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). Open PowerShell.

```powershell
git clone https://github.com/zyrixelxx/Atlas.git
Set-Location Atlas
.\run.bat
```

1. The launcher creates a virtual environment and installs dependencies. First setup needs internet access.
2. For local chat, install [Ollama](https://ollama.com/download/windows) and select a model in Settings → Model. Built-in commands work independently.
3. Choose English in Quick start. Hold **F2** in push-to-talk mode. Press **Esc** to stop a reply.

**Data and network.** Whisper transcribes locally and Piper reads replies aloud. Component downloads, weather, search, Google recognition and cloud models use the network. Check the chosen provider and [privacy policy](docs/PRIVACY.en.md) before attaching files.

## Make it yours

| Appearance | Performance |
| --- | --- |
| [![Avatars and text size](docs/images/appearance-en.png)](docs/images/appearance-en.png) | [![FPS and memory controls](docs/images/performance-en.png)](docs/images/performance-en.png) |
| Pick an avatar, adjust text size or use full-width chat. | Cap the frame rate, enable power saver or set the Ollama idle timeout. |

## Documentation

[User guide](docs/guide.en.md) · [Development](docs/DEVELOPMENT.en.md) · [Changelog](CHANGELOG.md) · [Roadmap](ROADMAP.md) · [Report an issue](https://github.com/zyrixelxx/Atlas/issues)

Atlas code is released under [MIT](LICENSE). [Voices and dependencies](docs/THIRD_PARTY.md) have separate terms. The public installer is still in preparation.
