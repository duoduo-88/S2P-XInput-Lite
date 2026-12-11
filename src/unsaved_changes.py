"""Describe what differs between the saved profile and the settings window.

This module has no Tk imports.  It compares the canonical snapshots that
``ConfigGUI.has_unsaved_changes`` already uses, so the list shown in the
unsaved-changes prompt names exactly the differences that make the profile
dirty.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from settings_schema import SECTION_SCHEMAS

SECTION_LABELS = {
    "stick_curve_left": ("左搖桿曲線", "Left stick curve"),
    "stick_curve_right": ("右搖桿曲線", "Right stick curve"),
    "rumble": ("震動", "Rumble"),
    "audio_haptics": ("音訊震動", "Audio haptics"),
    "stick_direction_left": ("左搖桿方向", "Left stick directions"),
    "stick_direction_right": ("右搖桿方向", "Right stick directions"),
    "gyro_mapping": ("陀螺儀", "Gyro"),
}

DIRECTION_LABELS = {
    "up": ("上", "Up"),
    "up_right": ("右上", "Up-right"),
    "right": ("右", "Right"),
    "down_right": ("右下", "Down-right"),
    "down": ("下", "Down"),
    "down_left": ("左下", "Down-left"),
    "left": ("左", "Left"),
    "up_left": ("左上", "Up-left"),
}

# Keys whose raw value is unreadable in a short list; report them as adjusted.
_SUMMARIZED_KEYS = {"angular_deadzones"}


@dataclass(frozen=True)
class SettingChange:
    """One line of the unsaved-changes list."""

    label: str
    before: str | None = None
    after: str | None = None

    def text(self) -> str:
        if self.before is None and self.after is None:
            return self.label
        return f"{self.label}: {self.before} → {self.after}"


def _pick(pair: tuple[str, str], language: str) -> str:
    return pair[1] if str(language).lower().startswith("en") else pair[0]


def _join(*parts: str) -> str:
    return " · ".join(part for part in parts if part)


def _bool_text(value: Any, language: str) -> str:
    on = str(value).strip().lower() in {"1", "true", "yes", "on"}
    return _pick(("開", "On") if on else ("關", "Off"), language)


def _list_text(values: Sequence[Any], language: str) -> str:
    items = [str(value) for value in values if str(value).strip()]
    return ", ".join(items) if items else _pick(("無", "None"), language)


def _identity(value: str) -> str:
    return value


def _source_list_text(value, language):
    names = list(value or ())
    if not names:
        return _pick(("無", "none"), language)
    return ", ".join(str(name) for name in names)


def describe_settings_changes(
    saved: Mapping[str, Any],
    current: Mapping[str, Any],
    *,
    language: str = "zh",
    value_label: Callable[[str], str] = _identity,
    target_label: Callable[[str], str] = _identity,
) -> list[SettingChange]:
    """List the differences between two canonical settings snapshots.

    ``value_label`` turns enum values into display text and ``target_label``
    turns mapping targets (``KEYBOARD:CTRL+A``) into display text.
    """
    changes: list[SettingChange] = []
    adjusted = _pick(("已調整", "adjusted"), language)

    saved_sections = saved.get("sections", {})
    current_sections = current.get("sections", {})
    for section, schema in SECTION_SCHEMAS.items():
        before_values = saved_sections.get(section, {})
        after_values = current_sections.get(section, {})
        section_label = _pick(SECTION_LABELS[section], language)
        curve_changed = False
        for key, spec in schema.items():
            before = before_values.get(key)
            after = after_values.get(key)
            if before == after:
                continue
            if key.startswith("point_"):
                curve_changed = True
                continue
            item_label = _pick(
                (spec.label_zh, spec.label_en[:1].upper() + spec.label_en[1:]),
                language,
            )
            # "陀螺儀反轉 X" already names its section; skip "陀螺儀 · ".
            label = (
                item_label
                if item_label.casefold().startswith(section_label.casefold())
                else _join(section_label, item_label)
            )
            if key in _SUMMARIZED_KEYS:
                changes.append(SettingChange(f"{label}: {adjusted}"))
            elif spec.kind == "bool":
                changes.append(SettingChange(
                    label, _bool_text(before, language), _bool_text(after, language),
                ))
            elif spec.kind == "enum":
                changes.append(SettingChange(
                    label, value_label(str(before)), value_label(str(after)),
                ))
            elif spec.kind == "source_list":
                changes.append(SettingChange(
                    label,
                    _source_list_text(before, language),
                    _source_list_text(after, language),
                ))
            else:
                changes.append(SettingChange(label, str(before), str(after)))
        if curve_changed:
            changes.append(SettingChange(
                _join(
                    section_label,
                    _pick(("曲線點", "Curve points"), language),
                ) + f": {adjusted}"
            ))

    button_label = _pick(("按鍵映射", "Button mapping"), language)
    saved_buttons = saved.get("buttons", {})
    current_buttons = current.get("buttons", {})
    for name in sorted(set(saved_buttons) | set(current_buttons)):
        before = saved_buttons.get(name, "NONE")
        after = current_buttons.get(name, "NONE")
        if before != after:
            changes.append(SettingChange(
                _join(button_label, name.upper()),
                target_label(before),
                target_label(after),
            ))

    saved_directions = saved.get("direction_mappings", {})
    current_directions = current.get("direction_mappings", {})
    for side, side_pair in (
        ("left", ("左搖桿方向映射", "Left stick direction mapping")),
        ("right", ("右搖桿方向映射", "Right stick direction mapping")),
    ):
        before_side = saved_directions.get(side, {})
        after_side = current_directions.get(side, {})
        for direction in sorted(set(before_side) | set(after_side)):
            before = before_side.get(direction, "NONE")
            after = after_side.get(direction, "NONE")
            if before == after:
                continue
            direction_text = _pick(
                DIRECTION_LABELS.get(direction, (direction, direction)), language
            )
            changes.append(SettingChange(
                _join(_pick(side_pair, language), direction_text),
                target_label(before),
                target_label(after),
            ))

    for key, pair in (
        ("gyro_activation_buttons", ("陀螺儀啟動按鍵", "Gyro activation buttons")),
        ("gyro_stabilization_buttons", ("陀螺儀防晃按鍵", "Gyro stabilization buttons")),
    ):
        before = tuple(saved.get(key, ()))
        after = tuple(current.get(key, ()))
        if before != after:
            changes.append(SettingChange(
                _pick(pair, language),
                _list_text(before, language),
                _list_text(after, language),
            ))
    before = saved.get("gyro_tilt_recenter_button", "NONE")
    after = current.get("gyro_tilt_recenter_button", "NONE")
    if before != after:
        changes.append(SettingChange(
            _pick(("重設中立按鍵", "Recenter button"), language),
            value_label(str(before)),
            value_label(str(after)),
        ))
    return changes


def _layer_name(layer: Mapping[str, Any], language: str) -> str:
    name = str(layer.get("name", "")).strip()
    return name or _pick(("未命名映射層", "Unnamed layer"), language)


def _named(prefix: str, name: str, language: str) -> str:
    if str(language).lower().startswith("en"):
        return f'{prefix} "{name}"'
    return f"{prefix}「{name}」"


def describe_layer_changes(
    saved_layers: Sequence[Mapping[str, Any]],
    current_layers: Sequence[Mapping[str, Any]],
    *,
    language: str = "zh",
) -> list[SettingChange]:
    """List added, removed, renamed, toggled and edited mapping layers."""
    changes: list[SettingChange] = []
    prefix = _pick(("映射層", "Mapping layer"), language)

    def keyed(layers):
        result = {}
        for index, layer in enumerate(layers):
            layer_id = str(layer.get("id", "")).strip() or f"#{index}"
            result[layer_id] = layer
        return result

    before = keyed(saved_layers)
    after = keyed(current_layers)
    for layer_id, layer in after.items():
        name = _layer_name(layer, language)
        if layer_id not in before:
            changes.append(SettingChange(
                _named(prefix, name, language) + ": " + _pick(("新增", "added"), language)
            ))
            continue
        old = before[layer_id]
        old_name = _layer_name(old, language)
        if old_name != name:
            changes.append(SettingChange(
                _join(prefix, _pick(("名稱", "Name"), language)),
                old_name,
                name,
            ))
        if bool(old.get("enabled", True)) != bool(layer.get("enabled", True)):
            changes.append(SettingChange(
                _named(prefix, name, language),
                _pick(("啟用", "On") if old.get("enabled", True) else ("停用", "Off"), language),
                _pick(("啟用", "On") if layer.get("enabled", True) else ("停用", "Off"), language),
            ))
        content_keys = (set(old) | set(layer)) - {"name", "enabled"}
        if any(old.get(key) != layer.get(key) for key in content_keys):
            changes.append(SettingChange(
                _named(prefix, name, language) + ": " + _pick(("內容已修改", "edited"), language)
            ))
    for layer_id, layer in before.items():
        if layer_id not in after:
            changes.append(SettingChange(
                _named(prefix, _layer_name(layer, language), language)
                + ": " + _pick(("刪除", "removed"), language)
            ))
    shared_before = [layer_id for layer_id in before if layer_id in after]
    shared_after = [layer_id for layer_id in after if layer_id in before]
    if shared_before != shared_after:
        changes.append(SettingChange(
            _pick(("映射層順序已調整", "Mapping layer order changed"), language)
        ))
    return changes
