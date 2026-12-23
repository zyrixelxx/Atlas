import unittest
from unittest.mock import Mock, patch

from core.commands import Engine
from core.english import PACK_NAMES, PHRASES
from core.packs import PACKS
from core.router import route


class EnglishCommands(unittest.TestCase):
    def setUp(self):
        with patch("core.commands.Store") as store:
            store.return_value.user = []
            self.engine = Engine({"ui_language": "en", "language": "en"}, Mock(), Mock())

    def test_all_packs_have_translations(self):
        self.assertEqual(set(PACK_NAMES), {p["id"] for p in PACKS})
        self.assertEqual(set(PHRASES), {c["id"] for p in PACKS for c in p["commands"]})
        for pack in self.engine.state()["packs"]:
            for cmd in pack["commands"]:
                with self.subTest(command=cmd["id"]):
                    phrase = cmd["phrases"][0]
                    match = self.engine._phrase(phrase).match(phrase.format(query="sample", n=2), fuzzy=False)
                    self.assertIsNotNone(match)
                    self.assertTrue(phrase.isascii())

    def test_shutdown_requires_confirmation(self):
        cmd, slots = self.engine.find("shut down computer")
        self.engine.tools.confirm.return_value = False
        self.engine.run_command(cmd, slots)
        self.engine.tools.confirm.assert_called_once()
        self.engine.tools.call.assert_not_called()

    def test_no_fuzzy_match_for_english_power_commands(self):
        for phrase in ("do not restart computer", "shut down compute", "restart computers"):
            self.assertIsNone(self.engine.find(phrase))

    def test_window_restriction(self):
        self.assertIsNone(self.engine.find("send message"))
        cmd, _ = self.engine.find("send message", {"proc":"telegram.exe"})
        self.assertTrue(self.engine.is_danger(cmd))

    def test_user_commands_have_priority(self):
        self.engine.store.user=[dict(id="mine", phrases=["new tab"],name="Моя команда")]
        self.assertEqual(self.engine.find("new tab")[0]["id"], "mine")
        self.assertEqual(self.engine.state()["user"][0]["name"], "Моя команда")

    def test_disabled_pack(self):
        self.engine.cfg["cmd_packs_off"] = ["browser"]
        self.assertIsNone(self.engine.find("new tab"))

    def test_timer_units(self):
        for amount, unit, expected in [(1,"hour",3600),(15,"minutes",900),(30,"seconds",30)]:
            self.assertEqual(route(f"set a timer for {amount} {unit}")[1]["seconds"],expected)

    def test_reminder(self):
        self.assertEqual(route("remind me in 20 minutes to call home")[1]["text"], "call home")

    def test_clarification(self):
        self.assertEqual(route("open")[0], "__say__")

    def test_english_builtins(self):
        for text, tool in [("list timers","list_timers"), ("cancel timer","cancel_timer"),
                           ("latest news","news_brief"), ("system info","system_info")]:
            self.assertEqual(route(text)[0],tool)
