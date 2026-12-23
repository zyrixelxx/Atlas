"""Validate the environment before starting the desktop application."""
import importlib.metadata as metadata
import shutil
import subprocess
import sys
from pathlib import Path


def missing():
    for line in Path("requirements.txt").read_text().splitlines():
        name, version = line.split("==")
        try:
            if metadata.version(name) != version:
                return True
        except metadata.PackageNotFoundError:
            return True
    return False


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        sys.exit("Install Python 3.12 x64")
    if missing():
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        if missing():
            sys.exit("Dependency version mismatch")
    import webview, numpy, sounddevice, requests, sqlite3, psutil
    if not shutil.which("ollama"):
        print("Ollama unavailable in PATH. Local models may be unavailable.")
    if "--check" in sys.argv:
        subprocess.check_call([sys.executable, "-m", "pip", "check"])
