"""Распознавание речи: микрофон -> детекция голоса -> faster-whisper (локально).
Режимы: auto (по голосу) и ptt (удерживать кнопку). Все события пишутся в assistant.log."""
import collections
import os
import queue
import threading
import time
from math import gcd

import numpy as np

from .storage import ROOT as BASE
from .log import log

SR = 16000
HALLUCINATIONS = ("субтитры", "продолжение следует", "спасибо за просмотр", "подписывайтесь", "thanks for watching",
                  "dimatorzok", "редактор субтитров", "корректор", "amara.org", "thank you for watching",
                  "до новых встреч", "спасибо за внимание")


def _add_cuda_dll_dirs():
    """Windows: подхватить cublas/cudnn, поставленные через pip (nvidia-cublas-cu12, nvidia-cudnn-cu12)."""
    if os.name != "nt":
        return
    import sys
    from pathlib import Path
    for base in {Path(p) / "nvidia" for p in sys.path if p}:
        if base.is_dir():
            for d in base.glob("*/bin"):
                try:
                    os.add_dll_directory(str(d))
                    os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
                except Exception:
                    pass


GOOGLE_LANG = {"ru": "ru-RU", "uk": "uk-UA", "en": "en-US"}


def list_mics():
    try:
        import sounddevice as sd
        host = sd.default.hostapi
        out = []
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0 and d["hostapi"] == host:
                out.append({"id": i, "name": d["name"]})
        return out
    except Exception:
        return []


class _MicSilent(Exception):
    """Устройство отдаёт ровный ноль — нужно попробовать другое."""


class Listener:
    def __init__(self, cfg, on_text, on_active, on_level, notify):
        self.cfg, self.on_text, self.on_active = cfg, on_text, on_active
        self.on_level, self.notify = on_level, notify
        self.running = False
        self.mute_until = 0.0
        self.latency = 0
        self.noise = 0.003
        self.activated = lambda: False
        self.on_recognition = lambda active: None
        self.thr, self.last_rms = 0.008, 0.0
        self._model = self._model_key = None
        self._q = queue.Queue()
        self._thread = None
        self._in_sr = SR
        self._ptt = False
        self._load_lock = threading.Lock()
        self._skip, self._dev_idx, self._silent_final = set(), None, False

    # ---------- модель ----------
    def reload_model(self):
        self._model = None

    def model_cached(self):
        """Модель уже скачана (тогда её можно грузить заранее, без долгого ожидания)."""
        root = BASE / "models" / "whisper"
        try:
            return any(p.is_file() and (p.parent/"config.json").is_file() for p in
                       root.glob(f"models--*faster-whisper-{self.cfg['stt_model']}/snapshots/*/model.bin"))
        except Exception:
            return False

    def preload(self):
        """Прогрев в фоне при запуске: к первому нажатию на микрофон модель уже в памяти."""
        if self.cfg.get("eco") or not self.cfg.get("preload_whisper", True):
            return
        if self.cfg["stt_device"] == "cpu" and self._model is None and self.model_cached():
            try:
                self.load_model(quiet=True)
            except Exception:
                log.exception("предзагрузка модели речи не удалась")

    def load_model(self, quiet=False):
        with self._load_lock:
            key = (self.cfg["stt_model"], self.cfg["stt_device"])
            if self._model is not None and self._model_key == key:
                return
            if self.cfg["stt_device"] == "cuda":
                _add_cuda_dll_dirs()
            if not self.model_cached():
                from .capacity import require_space
                mb = {"tiny": 80, "base": 150, "small": 500, "medium": 1550, "large-v3-turbo": 1650}
                require_space(BASE / "models" / "whisper", mb.get(key[0], 3100)*2**20,
                              self.cfg.get("ui_language") == "en")
            from faster_whisper import WhisperModel
            if not quiet:
                self.notify("Загружаю модель распознавания речи. При первом запуске она скачивается "
                            "(до ~500 МБ), это может занять несколько минут.", "info")
            t0 = time.time()
            dev = self.cfg["stt_device"]
            self._model = WhisperModel(self.cfg["stt_model"], device=dev,
                                       compute_type="float16" if dev == "cuda" else "int8",
                                       cpu_threads=max(4, min(8, (os.cpu_count() or 8) // 2)),
                                       download_root=str(BASE / "models" / "whisper"))
            self._model_key = key
            log.info("whisper %s/%s загружен за %.1f с", *key, time.time() - t0)

    # ---------- поток микрофона ----------
    def _open_stream(self, cb):
        """Открывает и ЗАПУСКАЕТ поток. Перебирает: выбранное устройство -> системное -> остальные входы,
        на каждом частоты 16000 / родная / 48000 / 44100. Так микрофон заводится на любом железе."""
        import sounddevice as sd
        want = self.cfg["mic_device"]
        want = None if want in (None, "") else int(want)
        cands = [want]
        if want is not None:
            cands.append(None)
        try:
            host = sd.default.hostapi
            cands += [i for i, d in enumerate(sd.query_devices())
                      if d["max_input_channels"] > 0 and d["hostapi"] == host and i not in cands]
        except Exception:
            pass
        last = None
        for dev in cands:
            try:
                info = sd.query_devices(dev, "input")
            except Exception as e:
                last = e
                continue
            idx = info.get("index", dev if dev is not None else -1)
            if idx in self._skip:
                continue
            for sr in dict.fromkeys([SR, int(info["default_samplerate"]), 48000, 44100]):
                try:
                    st = sd.InputStream(samplerate=sr, channels=1, dtype="float32", blocksize=int(sr * 0.03),
                                        device=dev, callback=cb)
                    st.start()
                except Exception as e:
                    last = e
                    log.warning("микрофон «%s» на %d Гц не открылся: %s", info["name"], sr, e)
                    continue
                self._in_sr, self._dev_idx = sr, idx
                log.info("микрофон: %s, %d Гц", info["name"], sr)
                if dev != want and (want is not None):
                    self.notify("Выбранный микрофон недоступен, использую «%s»." % info["name"], "info")
                return st, info["name"], sr
        raise last or RuntimeError("не найдено ни одного устройства ввода")

    def _cb(self, indata, frames, t, status):
        if status:
            log.info("audio status: %s", status)
        self._q.put(indata[:, 0].copy())

    def _to16k(self, block, sr=None):
        sr = sr or self._in_sr
        if sr == SR or len(block) == 0:
            return block
        g = gcd(SR, sr)
        try:
            from scipy.signal import resample_poly
            return resample_poly(block, SR // g, sr // g).astype(np.float32)
        except Exception:
            n = int(len(block) * SR / sr)
            return np.interp(np.linspace(0, len(block) - 1, n), np.arange(len(block)), block).astype(np.float32)

    # ---------- запуск / остановка ----------
    def start(self):
        if self.running:
            return
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
            if self._thread.is_alive():
                self.on_active(False)
                self.notify("Microphone is still closing. Try again." if self.cfg.get("ui_language")=="en"
                            else "Микрофон ещё отключается. Попробуйте снова.", "info")
                return
        with self._q.mutex:
            self._q.queue.clear()
        self.running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._ptt = False
        self.running = False
        self.on_level(0)

    def ptt_down(self):
        self._ptt = True

    def ptt_up(self):
        self._ptt = False

    def _run(self):
        self._skip, self._silent_final = set(), False
        try:
            if self.cfg.get("stt_engine") != "google" or self.cfg.get("wake_mode")=="name" or self.cfg.get("private"):
                self.load_model()
            elif self.model_cached():
                threading.Thread(target=self.preload, daemon=True).start()
            stream, name, sr = self._open_stream(self._cb)
        except Exception as e:
            log.exception("микрофон не запустился")
            self.running = False
            self.on_active(False)
            self.notify("Микрофон не запустился: " + str(e)[:220], "error")
            return
        if not self.running:          # пока грузилась модель, пользователь выключил микрофон
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
            self.on_active(False)
            return
        self.on_active(True)
        try:
            while True:
                try:
                    self._loop()
                    break
                except _MicSilent:
                    try:
                        stream.stop()
                        stream.close()
                    except Exception:
                        pass
                    self._skip.add(self._dev_idx)
                    log.warning("микрофон «%s» отдаёт ровный ноль — пробую другое устройство", name)
                    self.notify("Микрофон «%s» не передаёт звук, пробую другое устройство." % name, "info")
                    with self._q.mutex:
                        self._q.queue.clear()
                    try:
                        stream, name, sr = self._open_stream(self._cb)
                    except Exception:
                        # перебрали все входы и все молчат — вернуться к первому и подсказать про настройки Windows
                        self._skip.clear()
                        self._silent_final = True
                        stream, name, sr = self._open_stream(self._cb)
        except Exception as e:
            log.exception("ошибка в цикле микрофона")
            self.notify("Микрофон остановился: " + str(e)[:200], "error")
        finally:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
            self.running = False
            self.on_active(False)

    def _loop(self):
        noise = 0.003
        self.thr = 0.008
        interrupt = collections.deque(maxlen=56)
        lead = collections.deque(maxlen=5)
        quiet = 0
        pre = collections.deque(maxlen=14)           # ~0.4 с до начала речи
        seg, speaking, silence, above, voiced = [], False, 0, 0, 0
        ptt_buf, ptt_on = [], False
        t_data, zero_since, warned = time.time(), None, set()
        while self.running:
            try:
                block = self._q.get(timeout=0.25)
            except queue.Empty:
                if time.time() - t_data > 3 and "nodata" not in warned:
                    warned.add("nodata")
                    log.warning("с микрофона не приходят данные")
                    self.notify("С микрофона не приходят данные. Выберите другое устройство в настройках → Слух "
                                "или нажмите «Проверить микрофон».", "error")
                continue
            now = time.time()
            t_data = now
            # цифровая тишина (ровный ноль) = Windows блокирует доступ к микрофону или он выключен
            if len(block) and float(np.max(np.abs(block))) < 1e-6:
                zero_since = zero_since or now
                if now - zero_since > 4 and "zero" not in warned:
                    warned.add("zero")
                    log.warning("микрофон отдаёт абсолютную тишину")
                    if not self._silent_final:
                        raise _MicSilent()
                    self.notify("Микрофон открыт, но звука нет вообще. Проверьте Параметры Windows → Конфиденциальность → "
                                "Микрофон (доступ для классических приложений), не выключен ли микрофон кнопкой, "
                                "и выберите другое устройство в настройках → Слух.", "error")
            else:
                zero_since = None
            block = self._to16k(block)
            rms = float(np.sqrt(np.mean(block ** 2))) if len(block) else 0.0
            self.last_rms = rms
            # --- режим «удерживать кнопку» ---
            if self.cfg["mic_mode"] == "ptt":
                self.on_level(rms)
                if self._ptt:
                    ptt_on = True
                    ptt_buf.append(block)
                    if len(ptt_buf) >= 1000:
                        self._ptt = False
                        ptt_buf, ptt_on = [], False
                        self.notify("Recording limit reached. Try a shorter phrase." if self.cfg.get("ui_language")=="en"
                                    else "Запись остановлена через 30 секунд. Скажите фразу короче.", "info")
                elif ptt_on:
                    ptt_on = False
                    audio, ptt_buf = np.concatenate(ptt_buf), []
                    if len(audio) > SR * 0.3:
                        self._transcribe(audio, forced=True)
                    with self._q.mutex:
                        self._q.queue.clear()
                continue
            if ptt_on:
                ptt_buf, ptt_on = [], False
                self._ptt = False
            # --- автоматический режим ---
            if time.time() < self.mute_until:
                if self._model is not None:
                    # Keep the onset and quiet consonants in short stop phrases.
                    loud = rms > self.thr * 1.5
                    if not interrupt and not loud:
                        lead.append(block)
                    else:
                        if not interrupt:
                            interrupt.extend(lead)
                            lead.clear()
                        interrupt.append(block)
                        quiet = 0 if loud else quiet + 1
                        if quiet >= 6:
                            if len(interrupt) >= 14:
                                try:
                                    heard = self._transcribe_audio(np.concatenate(interrupt), False, interrupt=True)
                                    if self.running and heard.lower().strip(" !?.,") in ("стоп","замолчи","хватит","stop","stop talking","be quiet"):
                                        self.on_text("стоп", True)
                                except Exception:
                                    log.exception("interrupt")
                            interrupt.clear()
                pre.clear()
                seg, speaking, silence, above, voiced = [], False, 0, 0, 0
                self.on_level(0)
                continue
            interrupt.clear()
            lead.clear()
            self.on_level(rms)
            thr = self.thr
            if not speaking:
                if rms < thr:
                    noise = noise * 0.98 + rms * 0.02
                    self.noise = noise
                    self.thr = max(noise * 3.0, 0.006)
                    above = 0
                else:
                    above += 1
                pre.append(block)
                if above >= 3:                       # 3 кадра подряд громче порога — началась речь
                    speaking, seg, silence, voiced = True, list(pre), 0, above
            else:
                seg.append(block)
                if rms > thr * 0.7:
                    silence, voiced = 0, voiced + 1
                else:
                    silence += 1
                if silence >= max(8,min(60,int(self.cfg.get("pause_ms",720))//30)) or len(seg) > 660:  # 0.7 с тишины или 20 с речи
                    audio, n = np.concatenate(seg), voiced
                    speaking, seg, silence, above, voiced = False, [], 0, 0, 0
                    pre.clear()
                    log.info("фраза: %.1f с, голосовых кадров %d, порог %.4f", len(audio) / SR, n, thr)
                    if n >= 8 and len(audio) > SR * 0.5:
                        self._transcribe(audio, forced=False)
                    with self._q.mutex:
                        self._q.queue.clear()

    # ---------- распознавание ----------
    def _cuda_failed(self, e):
        msg = str(e).lower()
        return self.cfg["stt_device"] == "cuda" and any(k in msg for k in ("cublas", "cudnn", "cuda", "cudart"))

    def _fallback_cpu(self, e):
        log.warning("CUDA для распознавания речи недоступна (%s) — переключаюсь на процессор", e)
        self.cfg.update({"stt_device": "cpu"})
        self._model = None
        self.notify("Видеокарта недоступна для распознавания речи (нет библиотек CUDA). "
                    "Переключил распознавание на процессор, это работает везде.", "info")

    def _google(self, audio):
        """Облачное распознавание Google (то же, что в старом проекте). Возвращает текст, "" если речи не поняли,
        и None, если сервис недоступен (тогда работает локальный Whisper)."""
        if time.time() < getattr(self, "_google_off_until", 0):
            return None
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak < 1e-4:
            return ""
        audio = np.clip(audio * min(0.9 / peak, 40.0), -1.0, 1.0)
        pcm = (audio * 32767).astype(np.int16).tobytes()
        lang = self.cfg["stt_language"]
        lang = GOOGLE_LANG.get(lang) or GOOGLE_LANG.get(self.cfg.get("language", "ru"), "ru-RU")
        try:
            import speech_recognition as sr
            rec = getattr(self, "_sr", None)
            if rec is None:
                rec = self._sr = sr.Recognizer()
                rec.operation_timeout = 8
            res = self._clean(rec.recognize_google(sr.AudioData(pcm, SR, 2), language=lang))
            self._engine = "google"
            return res
        except Exception as e:
            name = type(e).__name__
            if name == "UnknownValueError":
                return ""                                # Google услышал, но слов не разобрал
            self._google_off_until = time.time() + 60    # минуту не мучаем недоступный сервис
            log.warning("облачное распознавание недоступно (%s: %s) — использую локальный Whisper", name, e)
            if not getattr(self, "_google_warned", False):
                self._google_warned = True
                self.notify("Облачное распознавание Google недоступно (нет интернета или не установлен пакет "
                            "SpeechRecognition). Использую локальное.", "info")
            return None

    def transcribe_audio(self, audio, retry=True):
        if self.cfg.get("stt_engine") == "google" and not self.cfg.get("private") and (self.cfg.get("wake_mode")!="name" or self.activated()):
            text = self._google(audio)
            if text is not None:
                return text
        self._engine = "whisper"
        try:
            return self._transcribe_audio(audio, retry)
        except Exception as e:
            if not self._cuda_failed(e):
                raise
            self._fallback_cpu(e)
            return self._transcribe_audio(audio, retry)

    def _transcribe_audio(self, audio, retry=True, *, interrupt=False):
        self.load_model()
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if peak < 1e-4:
            return ""
        audio = (audio * min(0.9 / peak, 40.0)).astype(np.float32)     # выровнять тихий микрофон
        lang = self.cfg["stt_language"]
        lang = None if lang == "auto" else lang
        # имя ассистента как подсказка нужно только в режиме «по имени»; иначе Whisper любит «слышать» его в шуме
        hot = self.cfg["assistant_name"] if not interrupt and self.cfg["wake_mode"] == "name" else None

        if interrupt:
            hot = {"ru":"Стоп. Замолчи. Хватит.", "en":"Stop. Stop talking. Be quiet."}.get(
                lang, "Стоп. Замолчи. Stop. Stop talking.")

        def run(vad_on):
            kw = dict(language=lang, beam_size=3 if interrupt else 5, condition_on_previous_text=False, temperature=0.0,
                      no_speech_threshold=0.6, vad_filter=vad_on, without_timestamps=True,
                      vad_parameters=dict(threshold=0.35, min_silence_duration_ms=700, speech_pad_ms=300))
            if hot:
                try:
                    segs, _ = self._model.transcribe(audio, hotwords=hot, **kw)
                except TypeError:
                    segs, _ = self._model.transcribe(audio, **kw)
            else:
                segs, _ = self._model.transcribe(audio, **kw)
            parts = [s.text.strip() for s in segs
                     if not (s.no_speech_prob > 0.8 and s.avg_logprob < -1.0)
                     and (not interrupt or s.avg_logprob >= -0.65)]
            return " ".join(p for p in parts if p).strip()

        text = run(not interrupt)
        if not text and retry:
            text = run(False)          # строгий VAD мог отрезать тихую речь (повтор — только для кнопки/проверки)
        return self._clean(text)

    @staticmethod
    def _clean(text):
        low = text.lower()
        if len(text.strip(" .!?,-")) < 2:
            return ""
        if len(text) < 90 and any(h in low for h in HALLUCINATIONS):
            return ""
        words = low.split()
        if len(words) >= 6 and max(words.count(w) for w in set(words)) >= len(words) * 0.6:
            return ""                  # «да да да да да…» — типичная галлюцинация на шуме
        return text

    def _transcribe(self, audio, forced=False):
        t0 = time.time()
        self.on_recognition(True)
        try:
            text = self.transcribe_audio(audio, retry=forced)
        except Exception as e:
            log.exception("ошибка распознавания")
            self.notify("Распознавание речи: " + str(e)[:200], "error")
            return
        finally:
            self.latency = round(time.time()-t0,3)
            self.on_recognition(False)
        if text and self.running:
            self.on_text(text, forced)

    # ---------- проверка микрофона ----------
    def test(self, seconds=4):
        res = {"ok": False}
        was_running = self.running
        if was_running:
            self.stop()
            if self._thread:
                self._thread.join(timeout=3)
        try:
            buf = []
            stream, name, sr = self._open_stream(lambda indata, f, t, s: buf.append(indata[:, 0].copy()))
            res.update(device=name, sr=sr)
            try:
                time.sleep(seconds)
            finally:
                stream.stop()
                stream.close()
            audio = self._to16k(np.concatenate(buf), sr) if buf else np.zeros(1, np.float32)
            res["rms"] = round(float(np.sqrt(np.mean(audio ** 2))), 4)
            res["peak"] = round(float(np.max(np.abs(audio))), 3)
            res["ok"] = True
            if res["peak"] < 0.01:
                res["hint"] = ("Сигнал почти нулевой: микрофон не слышит. Проверьте Параметры Windows → Конфиденциальность → "
                               "Микрофон: включите «Разрешить классическим приложениям доступ к микрофону», "
                               "и выберите другое устройство в списке выше.")
            else:
                res["text"] = self.transcribe_audio(audio)
                if not res["text"]:
                    res["hint"] = "Звук есть, но речь не распознана: говорите ближе и громче, либо выберите модель покрупнее."
        except Exception as e:
            log.exception("проверка микрофона")
            res["error"] = str(e)[:300]
        if was_running:
            self.start()
        return res
