"""CDC command line assembly and hex payloads: production C logic and wiring."""
from pathlib import Path
import re
import unittest

import test_bridge_firmware_watchdog as host_tests

ROOT = Path(__file__).resolve().parents[1]
MAIN = ROOT / "esp32s3/source/esp32s3_usb_bridge_bluedroid/main"


def _function(source, name):
    match = re.search(r"^(?:static )?\w[\w ]*\b" + name + r"\([^;]*?\)\s*\{", source, re.M)
    assert match, name
    masked = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"',
                    lambda m: " " * len(m.group()), source, flags=re.S)
    pos, depth = match.end(), 1
    while depth:
        depth += (masked[pos] == "{") - (masked[pos] == "}")
        pos += 1
    return source[match.start():pos]


class CdcCommandLineTests(unittest.TestCase):
    def test_line_limit_and_strict_hex_in_production_c(self):
        self.assertTrue((MAIN / "cdc_command_line.h").is_file())
        host_tests.BridgeFirmwareWatchdogTests.compile_and_run(
            self, ROOT / "tests/cdc_command_line_test.c", "cdc_command_line")

    def test_receive_callback_rejects_overlong_lines(self):
        source = (MAIN / "main.c").read_text(encoding="utf-8")
        self.assertIn("typedef struct { char text[CDC_LINE_MAX + 1u]; } line_t;", source)
        callback = _function(source, "tinyusb_cdc_rx_callback")
        self.assertIn("cdc_line_feed(&s_rx_line", callback)
        self.assertIn("CDC_LINE_TOO_LONG", callback)
        self.assertIn("line_rejected", callback)
        self.assertNotIn("strncpy", callback)
        self.assertNotIn("s_rx_buf", source)

    def test_gatt_writes_use_only_whole_hex_payloads(self):
        source = (MAIN / "main.c").read_text(encoding="utf-8")
        self.assertNotIn("parse_hex(", source)
        self.assertIn("cdc_parse_hex_exact(h_s, buf, sizeof(buf))", _function(source, "do_wr"))
        self.assertIn("cdc_parse_hex_exact(h_s, pkt.data", _function(source, "do_rs"))
        pair = _function(source, "do_wrpair")
        self.assertIn("if (!left || !right) return;", pair)
        self.assertLess(pair.index("if (!left || !right) return;"), pair.index("wr_one("))
        store = (MAIN / "standalone_profile_store.c").read_text(encoding="utf-8")
        self.assertNotIn("static size_t parse_hex(", store)
        self.assertIn("cdc_parse_hex_exact(", _function(store, "standalone_profile_chunk"))

    def test_desktop_commands_fit_the_line_limit(self):
        header = (MAIN / "cdc_command_line.h").read_text(encoding="utf-8")
        limit = int(re.search(r"#define CDC_LINE_MAX (\d+)u", header).group(1))
        from standalone_profile import STANDALONE_CHUNK_BYTES, STANDALONE_PROFILE_MAX_BYTES
        last_offset = STANDALONE_PROFILE_MAX_BYTES - STANDALONE_CHUNK_BYTES
        chunk = f"profile chunk {last_offset} " + "00" * STANDALONE_CHUNK_BYTES
        self.assertLessEqual(len(chunk), limit)


if __name__ == "__main__":
    unittest.main()
