"""Asking the user about permissions an extension tool requests."""
import configparser
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from extension_bridge import (  # noqa: E402
    ExtensionSettings,
    ToolSettings,
    load_extension_settings,
    store_extension_settings,
)
from gui_sections.extensions import (  # noqa: E402
    answer_permission_request,
    permission_request,
)


def status(*conflicts):
    return {"extensions": {"conflicts": list(conflicts)}}


def denied(tool_id, *items):
    return {"kind": "permission", "tool": tool_id, "name": tool_id, "denied": list(items)}


class PermissionRequestTests(unittest.TestCase):
    def test_asks_only_for_undecided_permissions_of_enabled_tools(self):
        settings = ExtensionSettings(tools=(
            ToolSettings("off", r"C:\Off.exe", enabled=False),
            ToolSettings("kbm", r"C:\KBM.exe", allow_read=True, declined=("hardware_output",)),
        ))
        current = status(
            denied("off", "read"),
            {"kind": "stick", "tool": "kbm"},
            denied("kbm", "read", "hardware_output", "desktop_input"),
        )
        tool, asked = permission_request(current, settings)
        self.assertEqual(tool.tool_id, "kbm")
        # read is already allowed (the connector has not caught up yet) and
        # hardware_output was answered "don't allow".
        self.assertEqual(asked, ("desktop_input",))
        self.assertIsNone(permission_request(current, settings, {("kbm", ("desktop_input",))}))
        self.assertIsNone(permission_request(status(), settings))
        self.assertIsNone(permission_request(None, settings))

    def test_answer_allows_ticked_items_and_remembers_the_rest(self):
        settings = ExtensionSettings(tools=(
            ToolSettings("kbm", r"C:\KBM.exe", declined=("read",)),
            ToolSettings("other", r"C:\Other.exe"),
        ))
        answered = answer_permission_request(
            settings, "kbm", allowed=("read", "desktop_input"), declined=("hardware_output",),
        )
        tool = answered.tool("kbm")
        self.assertTrue(tool.allow_read and tool.allow_desktop and tool.allow_input)
        self.assertFalse(tool.allow_hardware)
        self.assertEqual(tool.declined, ("hardware_output",))
        self.assertEqual(answered.tool("other"), settings.tool("other"))
        self.assertIs(answer_permission_request(settings, "missing", ("read",), ()), settings)

    def test_declined_permissions_survive_saving(self):
        config = configparser.ConfigParser()
        store_extension_settings(config, ExtensionSettings(tools=(
            ToolSettings("kbm", r"C:\KBM.exe", declined=("desktop_input", "read")),
            ToolSettings("plain", r"C:\Plain.exe"),
        )))
        self.assertEqual(config.get("extensions.tool.kbm", "declined"), "read,desktop_input")
        self.assertFalse(config.has_option("extensions.tool.plain", "declined"))
        config.set("extensions.tool.plain", "declined", "read, bogus,")
        loaded = load_extension_settings(config)
        self.assertEqual(loaded.tool("kbm").declined, ("read", "desktop_input"))
        self.assertEqual(loaded.tool("plain").declined, ("read",))


class PermissionPollTests(unittest.TestCase):
    def test_an_unchanged_refusal_reads_the_settings_once(self):
        import os
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch

        from gui_sections import extensions

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        config = Path(folder.name) / "config.ini"
        config.write_text("[extensions]\n", encoding="utf-8")
        declined = ExtensionSettings(tools=(
            ToolSettings("kbm", r"C:\KBM.exe", declined=("desktop_input",)),
        ))
        gui = SimpleNamespace(root=SimpleNamespace(winfo_viewable=lambda: True))
        current = status(denied("kbm", "desktop_input"))
        with patch.object(extensions, "CONFIG_PATH", config), \
                patch.object(extensions, "_load_settings", return_value=declined) as load:
            for _ in range(3):
                self.assertIsNone(extensions.check_permission_requests(gui, current))
            self.assertEqual(load.call_count, 1)
            # The settings file changed: decide again.
            stat = config.stat()
            os.utime(config, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
            self.assertIsNone(extensions.check_permission_requests(gui, current))
            self.assertEqual(load.call_count, 2)
            # Other conflicts alone never read the settings.
            gui._permission_prompt_checked = None
            extensions.check_permission_requests(gui, status({"kind": "stick", "tool": "kbm"}))
            self.assertEqual(load.call_count, 2)


if __name__ == "__main__":
    unittest.main()
