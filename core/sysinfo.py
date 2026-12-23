"""Железо: процессор, оперативная память, видеокарты. Нужно, чтобы подбирать модели под компьютер."""
import json
import platform
import subprocess
import sys

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _run(cmd, timeout=8):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=NO_WINDOW).stdout
    except Exception:
        return ""


def _nvidia():
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"], 6)
    res = []
    for line in out.strip().splitlines():
        try:
            name, total, free = [p.strip() for p in line.split(",")]
            res.append({"name": name, "vendor": "nvidia", "total_gb": round(float(total) / 1024, 1),
                        "free_gb": round(float(free) / 1024, 1), "exact": True})
        except Exception:
            continue
    return res


def _windows_gpus():
    """AMD / Intel / всё остальное через Windows. Объём памяти берётся из реестра (AdapterRAM режется на 4 ГБ)."""
    if sys.platform != "win32":
        return []
    ps = (
        "$r=@(); Get-CimInstance Win32_VideoController | ForEach-Object { $n=$_.Name; $ram=[double]$_.AdapterRAM; $r+=[pscustomobject]@{n=$n;ram=$ram} };"
        "$k='HKLM:\\SYSTEM\\ControlSet001\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}';"
        "$reg=@{}; Get-ChildItem $k -ErrorAction SilentlyContinue | ForEach-Object { $p=Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue;"
        " if($p.DriverDesc -and $p.'HardwareInformation.qwMemorySize'){ $reg[$p.DriverDesc]=[double]$p.'HardwareInformation.qwMemorySize' } };"
        "$r | ForEach-Object { $x=$_; if($reg.ContainsKey($x.n)){ $x.ram=$reg[$x.n] } };"
        "$r | ConvertTo-Json -Compress"
    )
    out = _run(["powershell", "-NoProfile", "-Command", ps], 15).strip()
    if not out:
        return []
    try:
        data = json.loads(out)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    res = []
    for d in data:
        name = (d.get("n") or "").strip()
        low = name.lower()
        if not name or "nvidia" in low or "microsoft basic" in low or "virtual" in low or "remote" in low:
            continue
        vendor = "amd" if ("amd" in low or "radeon" in low) else "intel" if "intel" in low else "other"
        gb = round(float(d.get("ram") or 0) / 1024 ** 3, 1)
        res.append({"name": name, "vendor": vendor, "total_gb": gb, "free_gb": gb, "exact": False})
    return res


def _cpu_name():
    if sys.platform == "win32":
        out = _run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Select-Object -First 1).Name"], 10).strip()
        if out:
            return " ".join(out.split())
    return platform.processor() or "CPU"


def gpu_info():
    """[{name, vendor, total_gb, free_gb, exact}]: сначала NVIDIA (точно), затем остальные через Windows."""
    res = _nvidia()
    if not res:
        res = [g for g in _windows_gpus() if g["total_gb"] >= 1] or []
    else:
        # встроенную графику рядом с NVIDIA не показываем как основную
        pass
    return res


def ram_info():
    try:
        import psutil
        m = psutil.virtual_memory()
        return {"total_gb": round(m.total / 1024 ** 3, 1), "free_gb": round(m.available / 1024 ** 3, 1)}
    except Exception:
        return {"total_gb": 0, "free_gb": 0}


def hardware(gpus=None):
    """Полная сводка по железу для окна настроек."""
    try:
        import psutil
        cores, threads = psutil.cpu_count(logical=False) or 0, psutil.cpu_count(logical=True) or 0
    except Exception:
        cores = threads = 0
    return {
        "cpu": _cpu_name(), "cores": cores, "threads": threads,
        "ram": ram_info(), "gpu": gpus if gpus is not None else gpu_info(),
        "os": f"{platform.system()} {platform.release()}",
    }
