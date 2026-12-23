# Atlas · Разработка

[English](DEVELOPMENT.en.md) · [Главная](../README.md)

## Окружение

Windows x64, Python 3.12 x64 с Python Launcher, WebView2 Runtime, Git и Node.js для проверки JavaScript. Команды выполняются в PowerShell из корня репозитория. Каждый сеанс получает новый профиль.

```powershell
$env:PYTHONUTF8 = '1'
$env:ASSISTANT_DATA = Join-Path $env:TEMP ("atlas-dev-" + [guid]::NewGuid())
.\run.bat --check
.\.venv\Scripts\python.exe main.py
```

Первый запуск скачивает версии из [requirements.txt](../requirements.txt). Для тестов интерфейса и встроенных команд модель не нужна. Для генерации установите Ollama или настройте провайдера. Закройте программу, включая трей, перед тестами.

## Карта проекта

- `main.py`, `app/` — окно WebView2, API для JavaScript, события и настройки.
- `core/agent.py`, `core/generation.py`, `core/router.py` — маршрутизация, генерация и вызовы функций.
- `core/stt.py`, `core/tts.py`, `core/audio.py` — распознавание, синтез и аудио.
- `core/storage.py`, `core/memory.py`, `core/secrets.py` — профиль, SQLite и ключи.
- `ui/` — HTML, CSS, JavaScript. Обновляйте оба языка в locale.js и english.js.

## Проверки перед коммитом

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

Добавляйте регрессионный тест для исправлений. Проверяйте обе локали и работу без сети. Не добавляйте реальные профили, переписку, логи и модели. Перед отправкой проверьте индекс и историю с Gitleaks. В запросе на слияние опишите изменение, проверки и влияние на данные.

## Сборка и проверка

Используйте свежий клон и отдельную .venv. Скрипт включает установленные пакеты. Установите Inno Setup 7.1.1 и укажите путь к ISCC.exe.

```powershell
.\packaging\build.ps1 -Compiler "C:\Tools\Inno Setup 7\ISCC.exe"
$file = "dist\Atlas-$(Get-Content VERSION -First 1)-Setup.exe"
if ((Get-FileHash $file -Algorithm SHA256).Hash -ne (Get-Content "$file.sha256" -First 1)) {
    throw "SHA-256 mismatch"
}
```

Перед распространением пройдите [проверку лицензий](THIRD_PARTY.md). На чистой Windows проверьте запуск без Python, отсутствие Ollama, установку модели, микрофон, голос, оба языка, перезапуск, обновление и удаление с сохранением профиля. Запишите версию Windows, SHA-256 проверенного EXE и результат каждого шага.
