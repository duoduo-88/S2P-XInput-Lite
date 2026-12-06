import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from settings_schema import SECTION_SCHEMAS  # noqa: E402
from unsaved_changes import (  # noqa: E402
    SettingChange,
    describe_layer_changes,
    describe_settings_changes,
)


def snapshot():
    sections = {
        section: {key: "0.00" for key in schema}
        for section, schema in SECTION_SCHEMAS.items()
    }
    sections["audio_haptics"]["mode"] = "GAME"
    sections["gyro_mapping"]["invert_x"] = "false"
    return {
        "sections": sections,
        "buttons": {"a": "B", "b": "A"},
        "direction_mappings": {
            "left": {"up": "NONE", "down": "NONE"},
            "right": {"up": "NONE", "down": "NONE"},
        },
        "gyro_activation_buttons": ("ZL",),
        "gyro_tilt_recenter_button": "NONE",
        "gyro_stabilization_buttons": (),
    }


class DescribeSettingsChangesTests(unittest.TestCase):
    def test_identical_snapshots_have_no_changes(self):
        self.assertEqual(describe_settings_changes(snapshot(), snapshot()), [])

    def test_numbers_bools_and_enums_show_before_and_after(self):
        saved = snapshot()
        current = copy.deepcopy(saved)
        current["sections"]["rumble"]["lf_strength"] = "0.44"
        current["sections"]["gyro_mapping"]["invert_x"] = "true"
        current["sections"]["audio_haptics"]["mode"] = "MIX"

        texts = [change.text() for change in describe_settings_changes(saved, current)]

        self.assertIn("震動 · LF 強度: 0.00 → 0.44", texts)
        self.assertIn("陀螺儀反轉 X: 關 → 開", texts)
        self.assertIn("音訊震動模式: GAME → MIX", texts)

    def test_english_labels_and_value_callbacks(self):
        saved = snapshot()
        current = copy.deepcopy(saved)
        current["sections"]["rumble"]["hf_frequency"] = "320"
        current["sections"]["audio_haptics"]["mode"] = "AUDIO"
        current["buttons"]["a"] = "KEYBOARD:CTRL+A"

        texts = [
            change.text()
            for change in describe_settings_changes(
                saved,
                current,
                language="en",
                value_label=lambda value: value.title(),
                target_label=lambda value: f"<{value}>",
            )
        ]

        self.assertIn("Rumble · HF frequency: 0.00 → 320", texts)
        self.assertIn("Audio haptics mode: Game → Audio", texts)
        self.assertIn("Button mapping · A: <B> → <KEYBOARD:CTRL+A>", texts)

    def test_curve_points_collapse_into_one_line(self):
        saved = snapshot()
        current = copy.deepcopy(saved)
        for key in ("point_1_x", "point_1_y", "point_3_y"):
            current["sections"]["stick_curve_left"][key] = "0.50"

        texts = [change.text() for change in describe_settings_changes(saved, current)]

        self.assertEqual(texts, ["左搖桿曲線 · 曲線點: 已調整"])

    def test_direction_mappings_and_gyro_buttons(self):
        saved = snapshot()
        current = copy.deepcopy(saved)
        current["direction_mappings"]["right"]["up"] = "KEYBOARD:W"
        current["gyro_activation_buttons"] = ("ZL", "ZR")
        current["gyro_stabilization_buttons"] = ("R",)

        texts = [change.text() for change in describe_settings_changes(saved, current)]

        self.assertIn("右搖桿方向映射 · 上: NONE → KEYBOARD:W", texts)
        self.assertIn("陀螺儀啟動按鍵: ZL → ZL, ZR", texts)
        self.assertIn("陀螺儀防晃按鍵: 無 → R", texts)


class DescribeLayerChangesTests(unittest.TestCase):
    def layer(self, layer_id, name, enabled=True, buttons=None):
        return {
            "id": layer_id,
            "name": name,
            "enabled": enabled,
            "buttons": buttons or {"a": "B"},
        }

    def test_added_removed_renamed_toggled_edited_and_reordered(self):
        saved = [
            self.layer("1", "Mouse"),
            self.layer("2", "Racing"),
            self.layer("3", "Old"),
        ]
        current = [
            self.layer("2", "Driving", enabled=False, buttons={"a": "X"}),
            self.layer("1", "Mouse"),
            self.layer("4", "New"),
        ]

        texts = [
            change.text() for change in describe_layer_changes(saved, current)
        ]

        self.assertEqual(texts, [
            "映射層 · 名稱: Racing → Driving",
            "映射層「Driving」: 啟用 → 停用",
            "映射層「Driving」: 內容已修改",
            "映射層「New」: 新增",
            "映射層「Old」: 刪除",
            "映射層順序已調整",
        ])

    def test_unchanged_layers_report_nothing(self):
        layers = [self.layer("1", "Mouse")]
        self.assertEqual(describe_layer_changes(layers, copy.deepcopy(layers)), [])

    def test_english_layer_text(self):
        texts = [
            change.text()
            for change in describe_layer_changes(
                [], [self.layer("1", "")], language="en"
            )
        ]
        self.assertEqual(texts, ['Mapping layer "Unnamed layer": added'])


class SettingChangeTests(unittest.TestCase):
    def test_label_only_change(self):
        self.assertEqual(SettingChange("Mapping layer order changed").text(),
                         "Mapping layer order changed")


if __name__ == "__main__":
    unittest.main()
