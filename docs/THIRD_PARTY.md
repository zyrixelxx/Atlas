# Atlas · Third-party software and voices

[Inventory of 47 pinned distributions](dependencies.md) · [Atlas license](../LICENSE) · [Packaging rules](../packaging/windows.iss)

## Что можно публиковать

MIT относится к собственным исходникам и оформлению Atlas. В Git нет весов моделей, записей голосов, Piper, Ollama, среды Python или готового установщика. Публикуйте исходники отдельно. **Готовность EXE к публичному распространению не подтверждена.** Перед публикацией выполните проверки ниже. Для голосов таблица описывает лицензии исходных данных, а права на веса, исходные записи и использование узнаваемого голоса требуют отдельной проверки.

В исходниках Atlas после фиксации Beta 5 загрузка Irina и имитации Jarvis требует явного выбора. Существующие файлы продолжают работать. Ранее собранный Assistant Beta 5 скачивал их автоматически для соответствующих профилей. У него другие правила загрузки. Не включайте голоса или их записи в релиз без проверки прав.

## Source and binary scope

The MIT grant covers original Atlas code and artwork. Source checkout contains links to external downloads. No model weights, recordings or third-party runtime installers are part of the source archive. A Windows setup executable includes a Python runtime and wheels, which creates separate obligations. Treat this as an engineering review, not legal clearance.

### Windows release checklist

- [ ] Rebuild from a fresh Python 3.12 x64 environment. Compare every file in the final staging tree against the [inventory](dependencies.md). Preserve copyright, license and NOTICE files, including vendored libraries. Include [Python notices](https://docs.python.org/3/license.html) and review [WebView2 distribution](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution) and loader terms. Atlas expects the system runtime.
- [ ] Supply missing texts for [CTranslate2](https://github.com/OpenNMT/CTranslate2/blob/master/LICENSE), [FlatBuffers](https://github.com/google/flatbuffers/blob/master/LICENSE), [proxy_tools](https://pypi.org/project/proxy_tools/), [pystray](https://github.com/moses-palmer/pystray/blob/master/COPYING.LGPL) and [tokenizers](https://github.com/huggingface/tokenizers/blob/main/LICENSE). Their installed manifests lacked a license-named file. Check the exact versions and include applicable Apache notices.
- [ ] Preserve library replacement and debugging rights, license texts and corresponding sources for [pynput](https://pypi.org/project/pynput/), pystray and FFmpeg. Review [LGPLv3 §§ 4–5](https://www.gnu.org/licenses/lgpl-3.0.en.html) and [FFmpeg guidance](https://ffmpeg.org/legal.html). All seven FFmpeg libraries in the inspected av 19.0.2 wheel reported LGPL v3 or later. Record build configuration and offer exact matching sources, including changes and build scripts. PyAV's BSD metadata alone is insufficient.
- [ ] [SpeechRecognition](https://github.com/Uberi/speech_recognition#license) includes a separate GPLv2 FLAC executable. Preserve the license and make corresponding source available under [GPLv2 §3](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html). The Atlas recipe drops Mac and Linux copies. The Windows encoder is used by Google recognition. Verify all embedded codecs and any speech data notices.
- [ ] Document how recipients can obtain the covered source for certifi and relevant tqdm files under [MPL 2.0 §3](https://www.mozilla.org/en-US/MPL/2.0/). Check native DLLs including OpenBLAS, ONNX Runtime, PortAudio and Microsoft runtime components. Retain all applicable notices and permissions. Review the [Inno Setup license](https://jrsoftware.org/files/is/license.txt) for the compiler used.
- [ ] Publish a matching notice bundle and required sources alongside the installer. Recheck final artifacts and test on a clean Windows machine. Do not infer compliance from a passing smoke test.

## Piper and downloaded content

Atlas calls the separate [rhasspy Piper 2023.11.14-2 executable](https://github.com/rhasspy/piper/releases/tag/2023.11.14-2). Its [repository](https://github.com/rhasspy/piper) and the [current GPL project](https://github.com/OHF-Voice/piper1-gpl) are different releases. Review bundled [eSpeak NG](https://github.com/espeak-ng/espeak-ng) and other native components before mirroring any Piper binaries.

The catalog uses the [v1.0.0 voice snapshot](https://huggingface.co/rhasspy/piper-voices/tree/375a0fe641dea077c2a47b4e9a056d6da521eed3). Several newer cards on main require Piper 1.5+. Each link below points to the dataset statement in the selected snapshot. These statements do not independently grant rights to every trained model, base voice or performance.

Voice | Dataset terms and action
---|---
[Dmitri](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/ru/ru_RU/dmitri/medium/MODEL_CARD), [Denis](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/ru/ru_RU/denis/medium/MODEL_CARD) | CC0 dataset. Check weights separately.
[Irina](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/ru/ru_RU/irina/medium/MODEL_CARD) | Unknown. Do not mirror without permission.
[Ruslan](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/ru/ru_RU/ruslan/medium/MODEL_CARD), [Ryan high](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/en/en_US/ryan/high/MODEL_CARD) | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Attribution, noncommercial use and share-alike for covered adaptations.
[Alan](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_GB/alan/medium/MODEL_CARD) | Current upstream warning reserves rights and excludes commercial use. Do not redistribute without permission.
[Northern English Male](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/en/en_GB/northern_english_male/medium/MODEL_CARD) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Credit [OpenSLR 83](https://www.openslr.org/83/), identify changes and apply share-alike where required.
[Jenny (Dioco)](https://huggingface.co/rhasspy/piper-voices/blob/v1.0.0/en/en_GB/jenny_dioco/medium/MODEL_CARD) | [Dioco terms](https://github.com/dioco-group/jenny-tts-dataset) permit commercial use and require attribution in interactive applications. The voice selector credits Jenny (Dioco).
[Jarvis medium and high](https://huggingface.co/jgkawell/jarvis) | Community imitation. The repository's MIT label does not establish permission for film audio, identity or endorsement. Exclude from packages, demos and marketing.

The project is independent. Persona names identify presets. No endorsement by actors, studios or model publishers is implied. Review each [Ollama model](https://ollama.com/library), [Whisper model](https://huggingface.co/Systran) and custom URL under its own terms before redistribution. Cloud services have separate contracts.
