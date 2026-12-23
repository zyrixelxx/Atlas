"""Exercise the real voice dispatch boundary without opening hardware."""
import time
import unittest
from unittest.mock import Mock

from app.api import Api


class VoiceRouting(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.api._cfg = dict(assistant_name="Джарвис", wake_mode="name", sounds=False)
        self.api._conv_until = 0
        self.api._voice_confirm = None
        self.api._speaker.speaking = self.api._thinking = False

    def hear(self, phrase, forced=False):
        Api._on_voice(self.api, phrase, forced)

    def test_pre_activation_text_does_not_reach_chat(self):
        self.hear("посторонний разговор")
        self.api._ui.assert_called_once_with("heard", "", False)
        self.api._submit_text.assert_not_called()

    def test_stop_while_thinking_without_name(self):
        self.api._thinking = True
        self.hear("Стоп!")
        self.api.stop.assert_called_once()
        self.api._submit_text.assert_not_called()

    def test_cancellation_while_speaking(self):
        self.api._speaker.speaking = True
        self.hear("Stop talking.")
        self.api.stop.assert_called_once()

    def test_standby_does_not_trigger_mute(self):
        self.hear("выключи микрофон")
        self.api.toggle_mic.assert_not_called()

    def test_named_mute(self):
        self.hear("Джарвис, выключи микрофон")
        self.api.toggle_mic.assert_called_once_with(False)

    def test_followup_can_mute_speech(self):
        self.api._conv_until = time.time() + 10
        self.hear("выключи озвучку")
        self.api.set_config.assert_called_once_with({"voice_enabled": False})

    def test_ptt_bypasses_name(self):
        self.hear("unmute replies", True)
        self.api.set_config.assert_called_once_with({"voice_enabled": True})

    def test_confirm_rejects_unrelated_sentence(self):
        self.api._voice_confirm = "test"
        self.api._confirms = {"test": object()}
        self.hear("Да нет, подожди")
        self.api.confirm_result.assert_not_called()
        self.api._submit_text.assert_not_called()

    def test_named_explicit_confirmation(self):
        self.api._voice_confirm = "test"
        self.api._confirms = {"test": object()}
        self.hear("Jarvis, yes.")
        self.api.confirm_result.assert_called_once_with("test", True)

    def test_ordinary_command_remains_intact(self):
        self.hear("Джарвис, поставь таймер на минуту")
        self.api._submit_text.assert_called_once_with("поставь таймер на минуту",source="voice")

    def test_stop_detector_preserves_internal_silence_and_stays_local(self):
        import numpy as np
        from core.stt import Listener
        listener = Listener({"mic_mode":"auto"},Mock(),Mock(),Mock(),Mock())
        listener.running = True
        listener.mute_until = time.time()+60
        listener._model = Mock()
        listener._google = Mock()
        def decode(audio, retry, *, interrupt):
            self.assertTrue(interrupt)
            self.assertFalse(retry)
            self.assertEqual(len(audio), 22*480)
            self.assertEqual(audio[10*480], 0)
            return "Stop!"
        listener._transcribe_audio = decode
        listener.on_text.side_effect = lambda *args: listener.stop()
        for level in [0]*5+[.1]*5+[0]*2+[.1]*4+[0]*6:
            listener._q.put(np.full(480,level,dtype=np.float32))
        listener._q.get = Mock(side_effect=[listener._q.get_nowait() for _ in range(22)])
        listener._loop()
        listener._google.assert_not_called()
        listener.on_text.assert_called_once_with("стоп", True)
