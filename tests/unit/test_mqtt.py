import importlib.util
import json
import os
import tempfile
import unittest


spec = importlib.util.spec_from_file_location(
    "mqtt_listener", os.path.join(os.environ.get("APP_DIR", "/app"), "mqtt_listener.py")
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = os.path.join(self.directory.name, "status.json")
        self.logs = []
        self.status = module.PrinterStatus(
            self.path, clock=lambda: 123.25,
            logger=lambda *args, **kwargs: self.logs.append((args, kwargs))
        )
        self.status.subscribed()

    def message(self, state, topic="device/one/report"):
        self.status.message(topic, json.dumps({"print": {"gcode_state": state}}).encode())

    def snapshot(self):
        with open(self.path, encoding="utf-8") as stream:
            return json.load(stream)

    def test_only_active_to_terminal_triggers_and_partial_reports_are_ignored(self):
        self.message("FINISH")
        self.message("FINISH")
        self.message("RUNNING")
        self.status.message("device/one/report", b'{"print":{"temperature":200}}')
        self.message("PAUSE")
        self.message("FINISH")
        self.message("FINISH")
        self.message("RUNNING", "device/other/report")
        self.message("PREPARE")
        self.message("FAILED")
        self.assertEqual(self.snapshot()["event_count"], 2)
        self.assertEqual(self.snapshot()["event_at"], 124)
        self.assertEqual(self.snapshot()["state"], "FAILED")
        self.assertEqual(sum(event[0][1] == "print_finished" for event in self.logs), 2)
        self.assertTrue(any(event[0][1] == "mqtt_unexpected_topic" for event in self.logs))

    def test_disconnect_resets_previous_state_but_preserves_unread_event(self):
        self.message("RUNNING")
        self.message("FINISH")
        self.message("RUNNING")
        self.status.disconnected()
        self.assertFalse(self.snapshot()["connected"])
        self.assertTrue(self.snapshot()["attempt_failed"])
        self.status.subscribed()
        self.message("FINISH")
        self.assertEqual(self.snapshot()["event_count"], 1)

    def test_invalid_payloads_and_other_topics_do_not_change_state(self):
        self.message("RUNNING")
        self.status.message("device/one/report", b"{bad")
        self.message("new-state", "device/other/report")
        self.assertEqual(self.snapshot()["state"], "RUNNING")
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_unknown_state_falls_back_and_resets_the_transition(self):
        self.message("RUNNING")
        self.message("new-state")
        self.assertIsNone(self.snapshot()["state"])
        self.message("FINISH")
        self.assertEqual(self.snapshot()["event_count"], 0)
        self.message({"unexpected": "object"})
        self.assertIsNone(self.snapshot()["state"])
        self.assertEqual(self.snapshot()["event_count"], 0)
        self.assertFalse(os.path.exists(self.path + ".tmp"))


if __name__ == "__main__":
    unittest.main()
