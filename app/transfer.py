"""Portable preferences. Only explicitly typed non-secret fields cross profiles."""
import json
import re
from pathlib import Path
import webview
from core.config import DEFAULTS


GROUPS = {
    "performance": "avatar_fps keep_alive eco preload_whisper preload_piper",
    "look": "theme accent avatar_animated avatar_type avatar_visible wide_chat text_size reactor_shape face_kind",
    "voice": "voice_speed voice_pitch voice_fx voice_volume voice_enabled short_speech",
    "listen": "stt_model stt_device stt_engine stt_language mic_mode wake_mode pause_ms mic_device",
    "model": "num_ctx temperature max_tokens show_thinking vram_only vram_manual vram_override_gb mem_mode ram_use_gb",
    "me": "ui_language language sounds greet greet_news history_limit",
}
OPTIONS = {
    "avatar_fps": (0,15,30,60), "keep_alive": ("1m","5m","15m","30m"), "text_size": (14,16,18,20,22),
    "theme": ("arc","mk3","ultron","friday","jade"), "avatar_type": ("reactor","sphere","face","facesphere","aurora"),
    "reactor_shape": ("auto","aurora","jarvis","ultron","friday"),
    "face_kind": "auto smile cat calm happy robot cool wow kawaii sad".split(),
    "language": ("ru","en"), "ui_language": ("ru","en"), "stt_language": ("ru","en","auto"),
    "mic_mode": ("auto","ptt"), "wake_mode": ("name","off"),
    "stt_model": ("tiny","base","small","medium","large-v3-turbo"), "stt_device": ("cpu","cuda"),
    "num_ctx": (2048,4096,8192), "mem_mode": ("gpu","gpu_ram","ram"),
}
RANGES = {
    "voice_speed": (.7,1.4), "voice_pitch": (-6,6), "voice_fx": (0,1.5), "voice_volume": (.2,1),
    "pause_ms": (240,1800), "temperature": (0,2), "max_tokens": (1,32768), "history_limit": (0,100),
    "vram_override_gb": (0,96), "ram_use_gb": (0,512),
}
# Machine-specific devices and cloud recognition require a local choice.
PORTABLE = set(" ".join(GROUPS.values()).split()) - {"mic_device","stt_engine"}


def portable(values):
    if not isinstance(values, dict):
        raise ValueError()
    result = {}
    for key in PORTABLE.intersection(values):
        v = values[key]
        if key == "accent":
            valid = isinstance(v,str) and (not v or re.fullmatch(r"#[0-9a-fA-F]{6}",v))
        elif key in OPTIONS:
            valid = type(v) is type(DEFAULTS[key]) and v in OPTIONS[key]
        elif key in RANGES:
            lo, hi = RANGES[key]
            valid = type(v) in (float,int) and lo <= v <= hi and (type(DEFAULTS[key]) is float or type(v) is int)
        else:
            valid = type(DEFAULTS[key]) is bool and type(v) is bool
        if not valid:
            raise ValueError(key)
        result[key] = v
    return result


class Transfer:
    def reset_section(self, section):
        return self.set_config({k:DEFAULTS[k] for k in GROUPS[section].split()})

    def export_data(self, kind, content=""):
        name = {"json":"assistant-settings","txt":"chat","md":"chat"}[kind]
        if kind == "json":
            content = json.dumps({"format":1,"settings":portable(self._cfg)}, indent=2)
        target = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name+"."+kind,
                                                  file_types=(f"{kind.upper()} (*.{kind})",))
        if target:
            path = Path(target if isinstance(target,str) else target[0])
            if path.suffix.lower() != "."+kind:
                raise ValueError(kind)
            path.write_text(content, encoding="utf8")
            return True

    def import_settings(self):
        choice = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("JSON (*.json)",))
        if choice:
            path = Path(choice[0])
            if path.stat().st_size > 65536:
                raise ValueError()
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            patch = portable(data["settings"])
            if data["format"] != 1 or not patch:
                raise ValueError()
            return self.set_config({k:v for k,v in patch.items() if v != self._cfg[k]})
