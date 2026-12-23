import json
import tempfile
import unittest
import threading
from pathlib import Path
from unittest.mock import patch

from core.generation import _trim_history, _length_request, _checked_reply
from core.llm import Ollama
from core import tts


class Beta4Tests(unittest.TestCase):
    def test_legacy_piper_config_keeps_source(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(tts, "VOICES_DIR", Path(tmp)):
            source = Path(tmp) / "test.onnx.json"
            data = {"audio": {"sample_rate": 22050}, "phoneme_id_map": {"a": [1], "aɪ": [161]}}
            source.write_text(json.dumps(data), encoding="utf8")
            rate, args = tts._voice_config("test", tmp)
            self.assertEqual(rate, 22050)
            self.assertEqual(json.loads(source.read_text()), data)
            self.assertEqual(json.loads(Path(args[1]).read_text())["phoneme_id_map"], {"a": [1]})

    def test_trim_keeps_latest_file(self):
        messages = [{"role": role, "content": content} for role, content in
                    [("system", "rules"), ("user", "old" * 5000), ("assistant", "ok"), ("user", "[file] 74319")]]
        _trim_history(messages, 4096, [])
        self.assertEqual([m["content"] for m in messages], ["rules", "[file] 74319"])

    @patch("core.llm.requests.get")
    def test_catalog_cache_tracks_url(self, get):
        cfg = {"ollama_url": "http://localhost:1"}
        llm = Ollama(cfg)
        get.return_value.json.return_value = {"models": [{"name": "qwen"}]}
        self.assertEqual(llm.installed(), llm.installed(wait=False))
        self.assertEqual(get.call_count, 1)
        cfg["ollama_url"] = "http://localhost:2"
        llm.installed()
        self.assertEqual(get.call_count, 2)

    @patch("core.llm.requests.get")
    def test_ui_does_not_queue_behind_refresh(self, get):
        llm = Ollama({"ollama_url": "http://localhost:1"})
        with llm._tags_lock:
            self.assertEqual(llm.installed(wait=False), [])
        get.assert_not_called()

    @patch("core.llm.requests.post")
    def test_custom_server_not_redirected(self, post):
        llm = Ollama({"ollama_url": "http://localhost:11446", "model": "qwen3:4b"})
        llm._local_store()
        post.assert_not_called()

    def test_length_limit(self):
        self.assertEqual(_length_request("в двух предложениях"), (2, False))
        self.assertEqual(_length_request("in five words"), (5, True))
        self.assertIsNone(_length_request("до 10 слов"))

    def test_revision_before_display(self):
        from unittest.mock import Mock
        client = Mock()
        client.chat_stream.side_effect = [[("token", "Раз. Два. Три.")], [("token", "Раз. Два.")]]
        result = list(_checked_reply(client, "test", [], threading.Event(), (2, False)))
        self.assertEqual(result, [("token", "Раз. Два.")])

    def test_cancellation_suppresses_revision(self):
        from unittest.mock import Mock
        client = Mock()
        cancel = threading.Event()
        def stopped(*args):
            cancel.set()
            yield "token", "Не показывать"
        client.chat_stream.side_effect = stopped
        self.assertEqual(list(_checked_reply(client, "test", [], cancel, (3, True))), [])
        self.assertEqual(client.chat_stream.call_count, 1)

    def test_word_count_retry_format(self):
        from unittest.mock import Mock
        llm = Ollama({})
        llm.chat_stream = Mock(side_effect=[[("token", "Одно")], [("token", '"Два слова"')]])
        result = list(_checked_reply(llm, "model", [], threading.Event(), (2, True)))
        self.assertEqual(result, [("token", "Два слова")])
        self.assertIn("response_format", llm.chat_stream.call_args.kwargs)
