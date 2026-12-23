"""Capacity checks on the volume receiving the download."""
import shutil
from pathlib import Path


def require_space(folder, size, en=False):
    path = Path(folder)
    while not path.exists() and path != path.parent:
        path = path.parent
    free = shutil.disk_usage(path).free
    needed = int(size) + 256 * 2**20
    if free < needed:
        a, b = needed / 2**30, free / 2**30
        raise OSError(f"Free up space on {path.anchor} ({a:.2f} GB required, {b:.2f} GB available)."
                      if en else f"Освободите место на {path.anchor} (нужно {a:.2f} ГБ, доступно {b:.2f} ГБ).")
