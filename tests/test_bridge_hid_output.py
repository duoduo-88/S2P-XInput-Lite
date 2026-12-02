"""Bridge-mode USB keyboard/mouse output: production C logic and wiring."""
from pathlib import Path
import re
import unittest

import test_bridge_firmware_watchdog as host_tests

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "esp32s3/source/esp32s3_usb_bridge_bluedroid/main"


class BridgeHidOutputTests(unittest.TestCase):
    def test_command_parsing_reports_and_release_in_production_c(self):
        self.assertTrue((MAIN / "bridge_hid_output.h").is_file())
        host_tests.BridgeFirmwareWatchdogTests.compile_and_run(
            self, ROOT / "tests/bridge_hid_output_test.c", "bridge_hid_output")

    def test_bridge_has_plain_and_keyboard_mouse_descriptors(self):
        source = (MAIN / "standalone_xinput.c").read_text(encoding="utf-8")
        bridge = re.search(
            r"s_bridge_configuration_descriptor\[\] = \{(.*?)\n\};", source, re.S
        ).group(1)
        self.assertNotIn("TUD_HID_DESCRIPTOR", bridge)
        composite = re.search(
            r"s_bridge_hid_configuration_descriptor\[\] = \{(.*?)\n\};", source, re.S
        ).group(1)
        self.assertIn("TUD_CDC_DESCRIPTOR", composite)
        self.assertIn("TUD_HID_DESCRIPTOR", composite)
        report = re.search(
            r"s_bridge_hid_report_descriptor\[\] = \{(.*?)\n\};", source, re.S
        ).group(1)
        self.assertIn("TUD_HID_REPORT_DESC_KEYBOARD", report)
        self.assertIn("TUD_HID_REPORT_DESC_MOUSE", report)
        # Same honest identity as plain Bridge: Espressif VID, S2P product.
        self.assertIn('"S2P ESP32 Bridge"', source)
        self.assertNotIn("0x045E", source.upper().replace("0X", "0x"))
        self.assertIn('#define STANDALONE_BRIDGE_HID_KEY "bridge_hid"', source)

    def test_main_routes_hid_commands_and_releases_on_host_loss(self):
        source = (MAIN / "main.c").read_text(encoding="utf-8")
        self.assertIn("bridge_hid_is_command(", source)
        self.assertIn('"bridge_hid ', source)
        self.assertRegex(source, r"bridge_hid_enabled\W")
        self.assertRegex(source, r"bridge_hid_active\W")
        # The output pump gates on an armed host session and a live CDC link.
        self.assertRegex(
            source,
            r"standalone_xinput_bridge_hid_pump\(\s*s_bridge_host\.armed\s*&&\s*cdc_host_ready\(\)",
        )


if __name__ == "__main__":
    unittest.main()
