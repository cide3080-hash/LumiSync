"""Tests for the local SimHub bridge API contract."""

import json
import unittest
from unittest.mock import patch

from lumisync import simhub_bridge


class SimHubBridgeValidationTests(unittest.TestCase):
    def test_inventory_does_not_expose_secrets(self):
        fixture = {
            "devices": [{
                "device_id": "abc",
                "name": "LSC lamp",
                "local_key": "do-not-leak",
                "account_id": "private-account",
            }],
            "groups": [{"name": "Race", "devices": ["abc"], "brightness": {}}],
        }
        with patch.object(simhub_bridge.devices, "load_settings", return_value=fixture):
            result = simhub_bridge._inventory()
        rendered = json.dumps(result)
        self.assertIn("LSC lamp", rendered)
        self.assertIn("Race", rendered)
        self.assertNotIn("do-not-leak", rendered)
        self.assertNotIn("private-account", rendered)

    def test_rejects_non_loopback_bind(self):
        with self.assertRaises(ValueError):
            simhub_bridge.serve("0.0.0.0", 17891)

    def test_color_validation(self):
        with patch.object(simhub_bridge, "_find_device", return_value={"device_id": "abc"}), patch(
            "lumisync.simhub_bridge.create_adapter"
        ) as create_adapter:
            adapter = create_adapter.return_value
            simhub_bridge._apply("abc", "color", {"r": 1, "g": 2, "b": 3})
            adapter.set_color.assert_called_once_with(1, 2, 3)
            with self.assertRaises(ValueError):
                simhub_bridge._apply("abc", "color", {"r": 256, "g": 2, "b": 3})


if __name__ == "__main__":
    unittest.main()
