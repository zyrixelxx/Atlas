import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from app.api import Api


ROOT = Path(__file__).resolve().parents[1]


class PublicationTests(unittest.TestCase):
    def test_voice_download_respects_opt_in(self):
        for profile, automatic in (
            ("jarvis", "ru_RU-dmitri-medium"),
            ("friday", "en_GB-jenny_dioco-medium"),
        ):
            with self.subTest(profile=profile), patch("app.api.ttsmod") as tts, patch("app.api.threading.Thread"):
                from core.tts import PROFILES, CATALOG
                tts.PROFILES = PROFILES
                tts.CATALOG = CATALOG
                tts.engine_ready.return_value = True
                tts.voice_installed.return_value = False
                api = Mock()
                api._cfg = dict(voice_profile=profile, language="ru")
                Api._ensure_voice_pack(api)
                api._notify.assert_not_called()
                self.assertEqual([call.args[0] for call in tts.install_voice.call_args_list], [automatic])

    def test_readme_assets(self):
        ElementTree.parse(ROOT / "docs/images/atlas.svg")
        for name in ("README.md", "README.en.md"):
            text = (ROOT / name).read_text(encoding="utf8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if not target.startswith("https://"):
                    self.assertTrue((ROOT / target).is_file(), target)

    def test_inventory_matches_pins(self):
        inventory = (ROOT / "docs/dependencies.md").read_text(encoding="utf8")
        for entry in (ROOT / "requirements.txt").read_text().splitlines():
            name, version = entry.split("==")
            self.assertIn(f"project/{name}/{version}/", inventory)
