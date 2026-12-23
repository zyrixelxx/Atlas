import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from app.api import Api
from app.transfer import Transfer, portable, PORTABLE
from core.agent import Agent
from core.config import DEFAULTS
from core.llm import Ollama
from core.tasks import Task


class Beta5Tests(unittest.TestCase):
    def test_portable_settings_roundtrip(self):
        api = Transfer()
        api._cfg = dict(DEFAULTS, avatar_fps=15, reactor_shape="aurora",
                        api_key="secret", base_urls={"x":"secret"}, extra_prompt="secret")
        api._window = Mock()
        api.set_config = Mock()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"config.json"
            api._window.create_file_dialog.return_value = (str(path),)
            self.assertTrue(api.export_data("json"))
            self.assertNotIn("secret", path.read_text())
            data = json.loads(path.read_text())
            self.assertEqual(set(data["settings"]), PORTABLE)
            data["settings"].update(avatar_fps=60, api_key="secret", agent_desktop=True)
            path.write_text(json.dumps(data))
            api.import_settings()
            api.set_config.assert_called_once_with({"avatar_fps":60})

    def test_invalid_settings(self):
        for k,v in (("avatar_fps",55),("eco",1),("accent","<script>"),("voice_volume",float("nan")),
                    ("keep_alive","-1"),("theme","bad")):
            with self.assertRaises(ValueError):
                portable({k:v})

    def test_reset_one_group(self):
        api = Transfer()
        api.set_config = Mock()
        api.reset_section("performance")
        changed = api.set_config.call_args.args[0]
        self.assertEqual(changed["keep_alive"],"30m")
        self.assertNotIn("voice_enabled",changed)

    @patch("core.capacity.shutil.disk_usage")
    def test_disk_check(self, usage):
        usage.return_value.free = 400 * 2**20
        llm = Ollama(dict(DEFAULTS))
        with self.assertRaises(OSError):
            llm.check_space("qwen2.5:1.5b")
        usage.reset_mock()
        llm.cfg["ollama_url"] = "https://example.org"
        llm.check_space("qwen2.5:1.5b")
        usage.assert_not_called()

    def test_cached_probe_and_refresh(self):
        api = Api.__new__(Api)
        with tempfile.TemporaryDirectory() as tmp, patch("app.api.BASE", Path(tmp)), \
                patch("app.api.gpu_info", return_value=[]) as gpu, \
                patch("app.api.hardware",return_value={"cpu":"test","gpu":[]}):
            api._probe_hw()
            api._probe_hw()
            gpu.assert_called_once()
            api._probe_hw(force=True)
            self.assertEqual(gpu.call_count,2)

    def test_interleaved_errors(self):
        api = Api.__new__(Api)
        api._errors, api._error_lock = {}, threading.Lock()
        api._cfg, api._ui = {"sounds":False}, Mock()
        with patch("app.api.log"):
            for message in ("A","B","A"):
                api._notify(message,"error")
        self.assertEqual(api._ui.call_count,4)

    def test_regeneration_does_not_run_commands(self):
        agent = Mock()
        agent.system_prompt.return_value = "Reply briefly."
        agent.cfg = DEFAULTS
        agent.history = [{"role":"user","content":"hello"},{"role":"assistant","content":"old"}]
        stream = agent.brain.endpoint.return_value.client.chat_stream
        stream.return_value = [("think","x"),("tool",[]),("token","new")]
        Agent.regenerate(agent,"hello",Task())
        self.assertIsNone(stream.call_args.args[2])
        self.assertEqual(len(stream.call_args.args[1]),2)
        agent._say_result.assert_called_once_with("new")
        agent.rules.handle.assert_not_called()

    def test_memory_release_respects_microphone(self):
        api = Api.__new__(Api)
        api._tasks = Mock(serial=threading.Lock())
        api._warm_lock = threading.Lock()
        api._speaker = Mock(speaking=False, _pending=0)
        api._listener = Mock(running=True, _load_lock=threading.Lock())
        api._cfg = dict(DEFAULTS, model="local")
        api._llm = Mock()
        self.assertEqual(api.release_memory(),"busy")
        api._llm.unload.assert_not_called()
        api._listener.running = False
        self.assertEqual(api.release_memory(),"ok")
        api._llm.unload.assert_called_once_with("local")
