import ast
import configparser
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


class GUITranslationContractTests(unittest.TestCase):
    def test_layer_conflict_warning_uses_the_selected_language(self):
        from config_gui import ConfigGUI

        for language in ("en", "zh"):
            with self.subTest(language=language):
                gui = object.__new__(ConfigGUI)
                gui.language = language
                gui.root = None
                gui.mapping_layers = []
                with patch("config_gui.messagebox.showwarning") as warning:
                    self.assertIsNone(gui._mapping_layer_editor_target({"id": "gone"}, None))
                title, message = warning.call_args.args
                if language == "en":
                    self.assertEqual(title, "Mapping Layer Changed")
                    self.assertIn("changed or deleted", message)
                    self.assertNotRegex(title + message, r"[\u4e00-\u9fff]")
                else:
                    self.assertEqual(title, "映射層已變更")
                    self.assertIn("已被變更或刪除", message)

    def test_mapping_errors_keep_the_users_layer_name(self):
        from config_gui import ConfigGUI

        for language, shown in (("en", '"左搖桿"'), ("zh", "左搖桿")):
            with self.subTest(language=language):
                gui = object.__new__(ConfigGUI)
                gui.language = language
                gui.config = configparser.ConfigParser()
                gui.button_vars = {}
                gui.stick_direction_vars = {"LEFT": {}, "RIGHT": {}}
                gui.stick_direction_mode_vars = {
                    side: Mock(get=lambda: "4WAY") for side in ("LEFT", "RIGHT")
                }
                gui.stick_analog_direction_vars = {
                    side: Mock(get=lambda: "UP") for side in ("LEFT", "RIGHT")
                }
                gui.mapping_layers = [{
                    "name": "左搖桿", "buttons": {"a": "CUSTOM_KEYBOARD"},
                }]
                pending = [gui.tr(item) for item in gui._find_pending_custom_mappings()]
                self.assertEqual(pending, [f"{shown} / a"])
                gui.mapping_layers[0]["buttons"] = {"a": "NOT_A_TARGET"}
                invalid = [gui.tr(item) for item in gui._find_invalid_mapping_targets()]
                self.assertEqual(len(invalid), 1)
                self.assertTrue(invalid[0].startswith(f"{shown} / A: "), invalid)
                if language == "en":
                    self.assertNotRegex(
                        invalid[0].removeprefix(shown), r"[\u4e00-\u9fff]"
                    )

    def test_identity_and_reconnect_errors_have_english_translations(self):
        from localization import translate_text
        expected = {
            "ESP32 韌體身分不符。": "ESP32 firmware identity does not match.",
            "ESP32 裝置序號不符。": "ESP32 device serial number does not match.",
            "ESP32 缺少可安全重連的唯一序號；請更新韌體。":
                "ESP32 has no unique serial number for safe reconnection. Update the firmware.",
        }
        for source, english in expected.items():
            with self.subTest(source=source):
                self.assertEqual(translate_text(source, "en"), english)
                self.assertEqual(translate_text(source, "zh-TW"), source)

    def test_config_gui_translation_calls_take_one_argument(self):
        paths = [
            ROOT / "src" / "config_gui.py",
            ROOT / "src" / "gui_sections" / "footer.py",
        ]
        invalid = []
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "tr"
                    and len(node.args) != 1
                ):
                    invalid.append(
                        f"{path.relative_to(ROOT)}:{node.lineno}"
                    )
        self.assertEqual(invalid, [])

    def test_literal_gui_texts_translate_fully_to_english(self):
        """Every literal Chinese text given to tr() or a message box has English."""
        import re

        from localization import translate_text

        cjk = re.compile(r"[一-鿿]")
        messageboxes = {
            "showinfo", "showwarning", "showerror", "askquestion",
            "askokcancel", "askretrycancel", "askyesno", "askyesnocancel",
        }
        paths = [
            ROOT / "src" / "config_gui.py",
            ROOT / "src" / "gamepad_test_app.py",
            ROOT / "src" / "dialog_layout.py",
            *sorted((ROOT / "src" / "gui_sections").glob("*.py")),
        ]
        untranslated = []
        for path in paths:
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "tr":
                    texts = node.args[:1]
                elif (
                    isinstance(func, ast.Attribute)
                    and func.attr in messageboxes
                    and getattr(func.value, "id", "") == "messagebox"
                ):
                    texts = node.args[:2]
                else:
                    continue
                for text in texts:
                    if (
                        isinstance(text, ast.Constant)
                        and isinstance(text.value, str)
                        and cjk.search(text.value)
                        and cjk.search(translate_text(text.value, "en"))
                    ):
                        untranslated.append(
                            f"{path.relative_to(ROOT)}:{text.lineno} {text.value[:40]!r}"
                        )
        self.assertEqual(untranslated, [])

    def test_module_error_messages_translate_fully_to_english(self):
        """Errors raised outside the GUI reach its message boxes as plain text."""
        import re

        from localization import translate_text

        cjk = re.compile(r"[\u4e00-\u9fff]")
        modules = (
            "config_utils", "settings_import", "standalone_profile",
            "mapping_layers", "mapping_targets", "profile_history",
        )

        def literal(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            if isinstance(node, ast.JoinedStr):
                return "".join(
                    part.value if isinstance(part, ast.Constant)
                    else "左搖桿" if ast.unparse(part.value) == "side_label"
                    else "LEFT"
                    for part in node.values
                )
            if isinstance(node, ast.BinOp):
                left = literal(node.left)
                return None if left is None else left + (literal(node.right) or "LEFT")
            return None

        checked = 0
        untranslated = []
        for module in modules:
            tree = ast.parse((ROOT / "src" / f"{module}.py").read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                    texts = node.exc.args
                elif isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_issue":
                    texts = node.args[2:]
                elif isinstance(node, ast.Return) and module == "mapping_targets":
                    texts = [node.value]
                else:
                    continue
                for text in filter(None, map(literal, texts)):
                    if not cjk.search(text):
                        continue
                    checked += 1
                    english = translate_text(text, "en")
                    if cjk.search(english) or re.search(r"[，。：；「」]", english):
                        untranslated.append(f"{module}:{node.lineno} {text!r} -> {english!r}")
        self.assertGreater(checked, 60)
        self.assertEqual(untranslated, [])

    def test_templates_keep_names_and_translate_the_nested_reason(self):
        from localization import EN_TEXT, TEMPLATES, translate_text

        expected = {
            "映射層「關閉」按鍵 ZL 無效：不支援的鍵盤按鍵：FOO":
                'Mapping layer "關閉", button ZL: Unsupported keyboard key: FOO',
            "映射層「A」左搖桿 UP_LEFT 無效：手把組合須包含 2 到 4 個按鍵":
                'Mapping layer "A", left stick UP_LEFT: A gamepad combo needs 2 to 4 buttons',
            "瞄準：HOME+A 是 ESP32 的 USB 模式救援組合鍵。":
                'Mapping layer "瞄準": HOME+A is the ESP32\'s USB-mode recovery chord.',
            "HOME+A 是 ESP32 的 USB 模式救援組合鍵。":
                "HOME+A is the ESP32's USB-mode recovery chord.",
            "關閉: LEFT 使用 MOUSE。": 'Mapping layer "關閉": LEFT uses MOUSE.',
            "LEFT 使用 映射為滑鼠。": "LEFT uses Mouse.",
            "關閉: A → KEYBOARD:W": 'Mapping layer "關閉": A → KEYBOARD:W',
            "預設: LEFT UP → MOUSE:LEFT":
                'Mapping layer "預設": LEFT UP → MOUSE:LEFT',
            "Standalone schema 1 尚未支援：關閉, Layer 2":
                'Standalone schema 1 does not support: "關閉", "Layer 2"',
            "ESP32 提交後無法重新確認設定：ESP32 回應逾時。":
                "The settings on the ESP32 could not be confirmed after writing: "
                "The ESP32 did not respond in time.",
            "無法啟動連接程式：\n[WinError 2] {x}":
                "Could not start the connector:\n[WinError 2] {x}",
            "鍵盤 CTRL+S": "Key CTRL+S",
        }
        for source, english in expected.items():
            with self.subTest(source=source):
                self.assertEqual(translate_text(source, "en"), english)
                self.assertEqual(translate_text(source, "zh"), source)
        self.assertEqual(len(TEMPLATES), len({source for source, _ in TEMPLATES}))
        self.assertNotIn("許可協議", EN_TEXT)

    def test_translating_an_english_message_again_keeps_quoted_names(self):
        # Message boxes translate the text they are given, which is often
        # already English with the user's layer name kept in quotes.
        from localization import translate_text

        for source in (
            "映射層「關閉」按鍵 ZL 無效：不支援的鍵盤按鍵：FOO",
            "關閉：HOME+A 是 ESP32 的 USB 模式救援組合鍵。",
            "關閉：ESP32 不支援 TOUCHPAD。",
            "關閉: A → KEYBOARD:W",
            "關閉: LEFT UP → MOUSE:LEFT",
            "Standalone schema 1 尚未支援：關閉",
            "方案名稱無效：關閉震動.ini",
            "方案檔無法匯入：關閉.ini",
            "無法讀取設定檔：關閉.ini",
        ):
            with self.subTest(source=source):
                english = translate_text(source, "en")
                self.assertIn('"關閉', english)
                self.assertEqual(
                    translate_text("Error\n\n" + english, "en"),
                    "Error\n\n" + english,
                )
        # Outside quotes the phrases still apply.
        self.assertEqual(translate_text("<空白>", "en"), "<blank>")

    def test_both_magnetometer_prompts_translate_fully(self):
        # The prompt starts with one of two sentences, depending on whether
        # the accelerometer step ran; both forms need complete English.
        import re

        from localization import translate_text

        source = (ROOT / "src" / "config_gui.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        prompt = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "start_magnetometer_stage"
        )
        heads = (
            "陀螺儀與加速度計校正已完成並儲存。",
            "陀螺儀校正已完成；加速度計沿用原有資料。",
        )
        texts = {
            node.value for node in ast.walk(prompt)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        # The instructions that follow the opening sentence.
        rest = next(
            text for text in texts if text.startswith("\n\n請先遠離喇叭")
        )
        for head in heads:
            with self.subTest(head=head):
                self.assertIn(head, texts)
                english = translate_text(head + rest, "en")
                self.assertIsNone(re.search(r"[一-鿿]", english), english)
                self.assertNotRegex(english, r"\.[A-Z]")

    def test_console_prints_in_the_settings_window_translate_fully(self):
        import re

        from localization import translate_text

        cjk = re.compile(r"[一-鿿]")
        tree = ast.parse((ROOT / "src" / "config_gui.py").read_text(encoding="utf-8"))
        untranslated = []
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == "print"
            ):
                continue
            for arg in node.args:
                if isinstance(arg, ast.JoinedStr):
                    text = "".join(
                        part.value if isinstance(part, ast.Constant) else "error"
                        for part in arg.values
                    )
                elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    text = arg.value
                else:
                    continue
                if cjk.search(text) and cjk.search(translate_text(text, "en")):
                    untranslated.append(f"{node.lineno} {text!r}")
        self.assertEqual(untranslated, [])

    def test_audio_source_errors_print_in_the_selected_language(self):
        # audio_haptics prints these after a prefix chosen by language.
        import audio_sources
        from localization import translate_text

        for message, english in (
            (audio_sources.SURVEY_TIMEOUT_MESSAGE,
             "listing the sound sources timed out"),
            ("Windows 沒有傳回程式清單", "Windows returned no process list"),
        ):
            with self.subTest(message=message):
                line = (
                    "Could not update the sound sources; keeping the current "
                    f"capture for now: {message}"
                )
                self.assertEqual(
                    translate_text(line, "en"),
                    line.replace(message, english),
                )
                self.assertEqual(translate_text(line, "zh"), line)

    def test_gamepad_test_shows_english_mapping_targets(self):
        import re

        from localization import translate_text
        from mapping_runtime import MAP_KEYBOARD, MAP_MOUSE
        from xinput_controller import XInputController

        labels = [
            *(XInputController._test_mapping_target(MAP_MOUSE, name)
              for name in ("LEFT", "RIGHT", "MIDDLE", "X1")),
            XInputController._test_mapping_target(MAP_KEYBOARD, "W"),
            *(XInputController._test_direction_target(f"MOUSE:{name}")
              for name in ("LEFT", "RIGHT", "MIDDLE", "WHEEL_UP", "WHEEL_DOWN")),
            XInputController._test_direction_target("KEYBOARD:CTRL+S"),
        ]
        for label in labels:
            with self.subTest(label=label):
                self.assertNotRegex(translate_text(label, "en"), re.compile("[\u4e00-\u9fff]"))

    def test_punctuation_between_translated_parts_follows_the_language(self):
        """A bare "：" beside tr(...) would stay full-width in English."""
        from localization import translate_text

        for mark, english in (("：", ": "), ("；", "; "), (" ～ ", " – ")):
            self.assertEqual(translate_text(mark, "en"), english)
            self.assertEqual(translate_text(mark, "zh"), mark)

        translators = {"tr", "text"}
        for name in ("config_gui.py", "gamepad_test_window.py"):
            tree = ast.parse((ROOT / "src" / name).read_text(encoding="utf-8-sig"))
            for statement in ast.walk(tree):
                if not isinstance(
                    statement, (ast.Assign, ast.AugAssign, ast.Expr, ast.Return)
                ):
                    continue
                chosen = set()  # constants already picked by language
                translated = False
                for node in ast.walk(statement):
                    if isinstance(node, ast.Call):
                        called = getattr(node.func, "attr", getattr(node.func, "id", ""))
                        if called in translators:
                            translated = True
                            chosen.update(node.args)
                    elif isinstance(node, ast.IfExp):
                        chosen.update((node.body, node.orelse))
                if not translated:
                    continue  # one language only, for example inside "if en:"
                for node in ast.walk(statement):
                    if (
                        isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and node not in chosen
                        and any(mark in node.value for mark in "：；～")
                        and not any("\u4e00" <= char <= "\u9fff" for char in node.value)
                    ):
                        self.fail(f"{name}:{node.lineno}: {node.value!r} is never translated")

    def test_esp32_compatibility_lines_use_the_selected_language(self):
        from config_gui import ConfigGUI
        from standalone_profile import CompatibilityIssue

        gui = object.__new__(ConfigGUI)
        issue = CompatibilityIssue(
            "blocking", "陀螺儀滑鼠", "ESP32 不支援 Windows 滑鼠輸出；請改為左或右搖桿。"
        )
        gui.language = "en"
        self.assertEqual(
            gui._esp32_issue_text(issue),
            "• Gyro mouse: The ESP32 cannot send Windows mouse output. "
            "Use the left or right stick instead.",
        )
        gui.language = "zh"
        self.assertEqual(
            gui._esp32_issue_text(issue),
            "• 陀螺儀滑鼠：ESP32 不支援 Windows 滑鼠輸出；請改為左或右搖桿。",
        )

    def test_esp32_compatibility_lines_keep_layer_names(self):
        from config_gui import ConfigGUI
        from standalone_profile import analyze_standalone_v2_compatibility

        gui = object.__new__(ConfigGUI)
        gui.language = "en"
        layer = {
            "name": "關閉",
            "enabled": True,
            "activation_buttons": ["ZL"],
            "buttons": {"A": "KEYBOARD:W"},
            "stick_left": {"mode": "4WAY", "up": "MOUSE:LEFT"},
        }
        lines = [
            gui._esp32_issue_text(issue)
            for issue in analyze_standalone_v2_compatibility({}, [layer])
            if issue.feature in ("映射層 Windows 輸出", "映射層方向輸出")
        ]
        self.assertTrue(lines)
        for line in lines:
            with self.subTest(line=line):
                self.assertIn('"關閉"', line)


if __name__ == "__main__":
    unittest.main()
