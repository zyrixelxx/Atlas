"""Озвучка: Piper (офлайн) + обработка голоса под Джарвиса / Пятницу / Альтрона."""
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
import zipfile
from pathlib import Path

import numpy as np
import requests

from . import audio as aout
from . import fx
from .storage import ROOT as BASE
from .log import log
from .util import has_cyrillic, speech_clean

VOICES_DIR = BASE / "voices"
PIPER_DIR = BASE / "piper"
PIPER_EXE = PIPER_DIR / "piper.exe"
PIPER_ZIP = "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
HF = "https://huggingface.co/rhasspy/piper-voices/resolve/375a0fe641dea077c2a47b4e9a056d6da521eed3/"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

CATALOG = {
    "ru_RU-dmitri-medium": dict(label="Дмитрий (RU, мужской)", lang="ru", url=HF + "ru/ru_RU/dmitri/medium/ru_RU-dmitri-medium"),
    "ru_RU-denis-medium": dict(label="Денис (RU, мужской)", lang="ru", url=HF + "ru/ru_RU/denis/medium/ru_RU-denis-medium"),
    "ru_RU-ruslan-medium": dict(label="Руслан (RU, мужской)", lang="ru", url=HF + "ru/ru_RU/ruslan/medium/ru_RU-ruslan-medium"),
    "ru_RU-irina-medium": dict(label="Ирина (RU, женский)", lang="ru", url=HF + "ru/ru_RU/irina/medium/ru_RU-irina-medium"),
    "en_GB-alan-medium": dict(label="Alan (EN-GB, мужской)", lang="en", url=HF + "en/en_GB/alan/medium/en_GB-alan-medium"),
    "en_GB-northern_english_male-medium": dict(label="Northern male (EN-GB)", lang="en", url=HF + "en/en_GB/northern_english_male/medium/en_GB-northern_english_male-medium"),
    "en_GB-jenny_dioco-medium": dict(label="Jenny (Dioco) (EN, ирландский акцент, женский)", lang="en", url=HF + "en/en_GB/jenny_dioco/medium/en_GB-jenny_dioco-medium"),
    "en_US-ryan-high": dict(label="Ryan (EN-US, мужской)", lang="en", url=HF + "en/en_US/ryan/high/en_US-ryan-high"),
    "jarvis-medium": dict(label="Jarvis (EN, голос из фильмов — комьюнити-модель)", lang="en", community=True,
                          url="https://huggingface.co/jgkawell/jarvis/resolve/main/en/en_GB/jarvis/medium/jarvis-medium"),
    "jarvis-high": dict(label="Jarvis HIGH (EN, качественнее, тяжелее)", lang="en", community=True,
                        url="https://huggingface.co/jgkawell/jarvis/resolve/main/en/en_GB/jarvis/high/jarvis-high"),
}
# pitch — полутона поверх эффекта, fx — пресет обработки
PROFILES = {
    "jarvis": dict(label="Джарвис", ru="ru_RU-dmitri-medium", en="jarvis-medium", fx="jarvis", pitch=0.0),
    "friday": dict(label="Пятница", ru="ru_RU-irina-medium", en="en_GB-jenny_dioco-medium", fx="friday", pitch=0.0),
    "ultron": dict(label="Альтрон", ru="ru_RU-denis-medium", en="en_GB-northern_english_male-medium", fx="ultron",
                   pitch=fx.preset_pitch("ultron")),
}


def engine_ready():
    return PIPER_EXE.exists()


def voice_installed(vid):
    return (VOICES_DIR / f"{vid}.onnx").exists() and (VOICES_DIR / f"{vid}.onnx.json").exists()


def installed_voices():
    VOICES_DIR.mkdir(exist_ok=True)
    return sorted(p.name[:-5] for p in VOICES_DIR.glob("*.onnx") if (VOICES_DIR / (p.name + ".json")).exists())


def _download(url, dest, progress=None):
    dest = Path(dest)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=(10, 60)) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        from .capacity import require_space
        require_space(dest.parent, total or 100 * 2**20)
        done = 0
        last = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
                done += len(chunk)
                if progress and time.time() - last > 0.25:
                    last = time.time()
                    progress(done, total)
    tmp.replace(dest)


def install_engine(progress=None):
    if sys.platform != "win32":
        raise RuntimeError("Piper устанавливается автоматически только на Windows")
    zp = BASE / "piper.zip"
    _download(PIPER_ZIP, zp, progress)
    with zipfile.ZipFile(zp) as z:
        z.extractall(BASE)
    zp.unlink(missing_ok=True)


def install_voice(vid, progress=None):
    info = CATALOG[vid]
    VOICES_DIR.mkdir(exist_ok=True)
    _download(info["url"] + ".onnx.json", VOICES_DIR / f"{vid}.onnx.json")
    _download(info["url"] + ".onnx", VOICES_DIR / f"{vid}.onnx", progress)


def install_custom_voice(url, progress=None):
    """URL на .onnx (рядом должен лежать .onnx.json)."""
    url = url.strip().split("?")[0]
    if not url.endswith(".onnx"):
        raise ValueError("Ссылка должна вести на файл .onnx")
    name = url.rsplit("/", 1)[-1][:-5]
    VOICES_DIR.mkdir(exist_ok=True)
    _download(url + ".json", VOICES_DIR / f"{name}.onnx.json")
    _download(url, VOICES_DIR / f"{name}.onnx", progress)
    return name


def _voice_config(vid, directory):
    """Legacy Piper aborts on multi-codepoint keys. Keep downloaded files intact."""
    source = VOICES_DIR / f"{vid}.onnx.json"
    cfg = json.loads(source.read_text(encoding="utf-8"))
    mapping = cfg.get("phoneme_id_map", {})
    if any(len(key) != 1 for key in mapping):
        cfg["phoneme_id_map"] = {k: v for k, v in mapping.items() if len(k) == 1}
        source = Path(directory) / "voice.json"
        source.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return cfg["audio"]["sample_rate"], ["--config", str(source)]


class _PiperProc:
    """Постоянный процесс Piper: модель грузится один раз при создании, а не на каждую фразу.
    Протокол: в stdin строка JSON {"text": ...}, Piper пишет WAV в папку и печатает путь к файлу."""

    def __init__(self, vid, length_scale):
        self.vid, self.ls = vid, round(length_scale, 3)
        self.out = Path(tempfile.mkdtemp(prefix="piper_"))
        cmd = [str(PIPER_EXE), "--model", str(VOICES_DIR / f"{vid}.onnx"), "--json-input",
               "--output_dir", str(self.out), "--length_scale", f"{self.ls:.3f}", "--sentence_silence", "0.12"]
        self.sr, config = _voice_config(vid, self.out)
        cmd.extend(config)
        self._err_path = self.out / "stderr.txt"
        self._err = open(self._err_path, "wb")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._err,
                                  cwd=str(PIPER_DIR), creationflags=NO_WINDOW)
        self.lines = queue.Queue()
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for raw in iter(self.p.stdout.readline, b""):
                self.lines.put(raw.decode("utf-8", "ignore").strip())
        except Exception:
            pass
        self.lines.put(None)

    def alive(self):
        return self.p.poll() is None

    def err_tail(self, n=300):
        """Последние строки stderr Piper: по ним видно, почему он молчит."""
        try:
            self._err.flush()
            return self._err_path.read_bytes().decode("utf-8", "ignore").strip()[-n:]
        except Exception:
            return ""

    def _read_wav(self, path, deadline):
        """Файл мог ещё дописываться — пробуем прочитать, пока не получится."""
        last = None
        while time.time() < deadline:
            try:
                with wave.open(str(path), "rb") as w:
                    ch = w.getnchannels()
                    raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
                    sr = w.getframerate()
                if ch > 1:
                    raw = raw.reshape(-1, ch).mean(axis=1)
                return raw, sr
            except (wave.Error, EOFError, OSError, ValueError) as e:
                last = e
                time.sleep(0.05)
        raise RuntimeError(f"не удалось прочитать WAV от Piper: {last}")

    def synth(self, text, timeout):
        with self.lock:
            if not self.alive():
                raise RuntimeError("процесс Piper завершился")
            while True:                                   # выбросить устаревшие строки
                try:
                    self.lines.get_nowait()
                except queue.Empty:
                    break
            before = set(self.out.glob("*.wav"))
            self.p.stdin.write((json.dumps({"text": text.replace("\n", " ")}, ensure_ascii=False) + "\n").encode("utf-8"))
            self.p.stdin.flush()
            deadline = time.time() + timeout
            path, sizes = None, {}
            while time.time() < deadline and path is None:
                try:
                    ln = self.lines.get(timeout=0.1)
                except queue.Empty:
                    ln = ""
                if ln is None:
                    raise RuntimeError("процесс Piper завершился")
                if ln.lower().endswith(".wav"):
                    path = Path(ln)
                    break
                # запасной путь: путь в stdout не напечатан, но файл появился и перестал расти
                for f in self.out.glob("*.wav"):
                    if f in before:
                        continue
                    try:
                        sz = f.stat().st_size
                    except OSError:
                        continue
                    if sz > 44 and sizes.get(f) == sz:
                        path = f
                        break
                    sizes[f] = sz
            if path is None:
                raise TimeoutError("Piper не ответил за %d с. stderr: %s" % (timeout, self.err_tail() or "пусто"))
            try:
                audio, sr = self._read_wav(path, time.time() + 3)
            finally:
                try:
                    path.unlink()
                except OSError:
                    pass
            return audio, sr

    def close(self):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.terminate()
        except Exception:
            pass
        try:
            self._err.close()
        except Exception:
            pass
        shutil.rmtree(self.out, ignore_errors=True)


class Speaker:
    def __init__(self, cfg, on_level, on_start, on_idle, on_caption, notify):
        self.cfg = cfg
        self.on_level, self.on_start, self.on_idle = on_level, on_start, on_idle
        self.on_caption, self.notify = on_caption, notify
        self.speaking = False
        self._gen = 0
        self._pending = 0
        self._lock = threading.Lock()
        self._text_q = queue.Queue()
        self._play_q = queue.Queue(maxsize=3)
        self._warned = False
        self._procs = {}                 # vid -> _PiperProc (постоянные процессы)
        self._procs_lock = threading.Lock()
        self._persist_ok = True          # после двух неудач подряд возвращаемся к запуску Piper на каждую фразу
        self._persist_fail = 0
        self._persist_used = False
        threading.Thread(target=self._synth_loop, daemon=True).start()
        threading.Thread(target=self._play_loop, daemon=True).start()

    # ---- публичное ----
    def say(self, text):
        text = speech_clean(text)
        if not text:
            return
        with self._lock:
            self._pending += 1
        self._text_q.put((self._gen, text))

    def stop(self):
        with self._lock:
            self._gen += 1
            self._pending = 0
        for q in (self._text_q, self._play_q):
            try:
                while True:
                    q.get_nowait()
            except queue.Empty:
                pass
        aout.stop()
        self.speaking = False
        self.on_level(0)
        self.on_idle()

    # ---- внутреннее ----
    def _done(self):
        with self._lock:
            if self._pending > 0:
                self._pending -= 1
            fire = self._pending == 0
        if fire and self.speaking:
            self.speaking = False
            self.on_level(0)
            self.on_idle()

    def _synth_loop(self):
        while True:
            gen, text = self._text_q.get()
            if gen != self._gen:
                continue
            try:
                res = self._synth(text)
            except Exception as e:
                res = None
                self.notify("Ошибка озвучки: " + str(e)[:160], "error")
            if gen != self._gen:
                continue
            if res is None:
                self._done()
                continue
            self._play_q.put((gen, res[0], res[1], text))

    def _play_loop(self):
        while True:
            gen, audio, sr, text = self._play_q.get()
            if gen != self._gen:
                continue
            try:
                self._play(audio, sr, gen, text)
            except Exception as e:
                self.notify("Ошибка воспроизведения: " + str(e)[:160], "error")
            self._done()

    def _voice_model(self, lang):
        prof = self.cfg["voice_profile"]
        chosen = (self.cfg["voice_models"].get(prof) or {}).get(lang)
        return chosen or PROFILES[prof][lang]

    def _length_scale(self):
        prof = PROFILES.get(self.cfg["voice_profile"], PROFILES["jarvis"])
        semis = prof["pitch"] + float(self.cfg["voice_pitch"])
        ratio = 2 ** (semis / 12)
        speed = max(0.5, min(1.8, float(self.cfg["voice_speed"])))
        return ratio, speed

    def warmup(self):
        """Заранее поднять Piper для голоса текущего языка: первая фраза без паузы на загрузку модели."""
        try:
            if self.cfg.get("eco") or not self.cfg.get("preload_piper", True):
                return
            vid = self._voice_model(self.cfg["language"])
            if self._persist_ok and engine_ready() and voice_installed(vid):
                ratio, speed = self._length_scale()
                pr = self._get_proc(vid, ratio / speed)
                t0 = time.time()
                try:
                    pr.synth("Готов." if self.cfg["language"] == "ru" else "Ready.", 90)   # холодный старт: модель + антивирус
                except Exception as e:
                    # на коротком слове за 90 с — значит постоянный режим на этом ПК не работает: сразу уходим на запуск на фразу
                    log.warning("прогрев Piper не удался (%s) — постоянный процесс отключён", e)
                    self._persist_ok = False
                    with self._procs_lock:
                        bad = self._procs.pop(vid, None)
                    if bad:
                        bad.close()
                    return
                self._persist_used = True
                log.info("Piper прогрет за %.1f с", time.time() - t0)
        except Exception:
            log.exception("прогрев голоса не удался")

    def close(self):
        with self._procs_lock:
            for pr in self._procs.values():
                pr.close()
            self._procs.clear()

    def _synth(self, text):
        lang = "ru" if has_cyrillic(text) else "en"
        prof = PROFILES.get(self.cfg["voice_profile"], PROFILES["jarvis"])
        ratio, speed = self._length_scale()
        vid = self._voice_model(lang)
        if engine_ready() and voice_installed(vid):
            audio, sr = self._piper(vid, text, ratio / speed)
        else:
            if not self._warned:
                self._warned = True
                self.notify("Голос Piper ещё не установлен — пока говорит системный голос. Настройки → Голос.", "info")
            audio, sr = self._sapi(text, lang, speed)
        if audio is None or len(audio) == 0:
            return None
        audio = fx.process(audio, sr, prof["fx"], float(self.cfg["voice_fx"]), ratio)
        return audio, sr

    def _get_proc(self, vid, length_scale):
        with self._procs_lock:
            pr = self._procs.get(vid)
            if pr is not None and (not pr.alive() or abs(pr.ls - length_scale) > 0.004):
                pr.close()
                pr = None
            if pr is None:
                for k in [k for k in self._procs if k != vid][2:]:     # не держим больше трёх моделей в памяти
                    self._procs.pop(k).close()
                pr = self._procs[vid] = _PiperProc(vid, length_scale)
            return pr

    def _piper(self, vid, text, length_scale):
        if self._persist_ok:
            try:
                pr = self._get_proc(vid, length_scale)
                res = pr.synth(text, 8 if self._persist_used else 45)
                self._persist_used, self._persist_fail = True, 0
                return res
            except Exception as e:
                self._persist_fail += 1
                log.warning("постоянный Piper не сработал (%s) — запускаю по одному разу на фразу", e)
                with self._procs_lock:
                    bad = self._procs.pop(vid, None)
                if bad:
                    bad.close()
                if self._persist_fail >= 2 or not self._persist_used:
                    self._persist_ok = False
        return self._piper_once(vid, text, length_scale)

    def _piper_once(self, vid, text, length_scale):
        cmd = [str(PIPER_EXE), "--model", str(VOICES_DIR / f"{vid}.onnx"), "--output_raw",
               "--length_scale", f"{length_scale:.3f}", "--sentence_silence", "0.12"]
        with tempfile.TemporaryDirectory(prefix="piper_") as tmp:
            sr, config = _voice_config(vid, tmp)
            p = subprocess.run(cmd + config, input=(text.replace("\n", " ") + "\n").encode("utf-8"),
                           capture_output=True, cwd=str(PIPER_DIR), creationflags=NO_WINDOW, timeout=90)
        if not p.stdout:
            raise RuntimeError("Piper ничего не вернул: " + p.stderr.decode("utf-8", "ignore")[-160:])
        return np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0, sr

    def _sapi(self, text, lang, speed):
        """Запасной системный голос Windows (SAPI) через PowerShell — без капризных библиотек."""
        tmp = Path(tempfile.gettempdir()) / f"assistant_sapi_{threading.get_ident()}.wav"
        rate = max(-10, min(10, round((speed - 1) * 10)))
        ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$v = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -like '{lang}*' }} | Select-Object -First 1; "
              "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
              f"$s.Rate = {rate}; $s.SetOutputToWaveFile($env:TTS_OUT); $s.Speak($env:TTS_TEXT); $s.Dispose()")
        env = dict(os.environ, TTS_TEXT=text, TTS_OUT=str(tmp))
        p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env, capture_output=True,
                           timeout=40, creationflags=NO_WINDOW)
        if not tmp.exists():
            raise RuntimeError("системный голос не сработал: " + p.stderr.decode("utf-8", "ignore")[-120:])
        with wave.open(str(tmp), "rb") as w:
            sr, ch = w.getframerate(), w.getnchannels()
            raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        tmp.unlink(missing_ok=True)
        if ch > 1:
            raw = raw.reshape(-1, ch).mean(axis=1)
        return raw, sr

    def _play(self, audio, sr, gen, text):
        audio = np.clip(audio * float(self.cfg["voice_volume"]), -1, 1).astype(np.float32)
        hop = max(1, int(sr * 0.025))
        n = len(audio) // hop
        env = np.sqrt((audio[:n * hop].reshape(n, hop) ** 2).mean(axis=1)) if n else np.zeros(1)
        env = np.clip(env / (np.percentile(env, 95) + 1e-6), 0, 1.2)
        dur = len(audio) / sr
        self.speaking = True
        self.on_start()
        self.on_caption(text)
        aout.play(audio, sr)
        t0 = time.time()
        while gen == self._gen:
            t = time.time() - t0
            if t >= dur + 0.05:
                break
            self.on_level(float(env[min(int(t / 0.025), len(env) - 1)]))
            time.sleep(0.03)
        if gen != self._gen:
            aout.stop()
