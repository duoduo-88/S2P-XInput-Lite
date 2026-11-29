#pragma once
/* Optional Bridge-mode USB keyboard/mouse output driven by the desktop host.
 *
 * Pure state logic with no TinyUSB/FreeRTOS dependency so host tests can run
 * it directly. The caller owns locking: the CDC RX callback parses commands
 * and the cdc_task consumes state, both under one spinlock.
 *
 * Host commands (one line each, no response):
 *   hid kb MMK1K2K3K4K5K6   full keyboard state, 14 hex digits (modifiers +
 *                           six HID usage codes, 00 = unused)
 *   hid ms BB DX DY W H     full button state (hex), relative motion and
 *                           wheel deltas (decimal, accumulated until sent)
 *   hid release             release every key and button
 *
 * Full states double as keepalives. While anything is held the host resends
 * at least every BRIDGE_HID_KEEPALIVE_MS; after BRIDGE_HID_HOLD_TIMEOUT_MS of
 * silence the firmware releases everything so a crashed host cannot leave a
 * key held down. */
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BRIDGE_HID_KEYBOARD_REPORT_ID 1u
#define BRIDGE_HID_MOUSE_REPORT_ID    2u
#define BRIDGE_HID_KEYBOARD_REPORT_LEN 8u
#define BRIDGE_HID_MOUSE_REPORT_LEN    5u
#define BRIDGE_HID_KEYS               6u
#define BRIDGE_HID_KEEPALIVE_MS       200u
#define BRIDGE_HID_HOLD_TIMEOUT_MS    500u
#define BRIDGE_HID_MOUSE_BUTTON_MASK  0x1fu
/* Bound accumulated motion so a stalled endpoint cannot replay a huge jump. */
#define BRIDGE_HID_MOTION_LIMIT       4096
#define BRIDGE_HID_COMMAND_DELTA_LIMIT 32767L

typedef enum {
    BRIDGE_HID_CMD_NONE = 0,
    BRIDGE_HID_CMD_INVALID,
    BRIDGE_HID_CMD_KEYBOARD,
    BRIDGE_HID_CMD_MOUSE,
    BRIDGE_HID_CMD_RELEASE,
} bridge_hid_command_kind_t;

typedef struct {
    bridge_hid_command_kind_t kind;
    uint8_t modifiers;
    uint8_t keys[BRIDGE_HID_KEYS];
    uint8_t buttons;
    int32_t dx, dy, wheel, pan;
} bridge_hid_command_t;

typedef struct {
    uint8_t modifiers;
    uint8_t keys[BRIDGE_HID_KEYS];
    uint8_t buttons;
    int32_t dx, dy, wheel, pan;  /* motion waiting to be reported */
    bool keyboard_dirty;
    bool mouse_dirty;            /* button state changed since last report */
    uint32_t last_command_ms;
    uint32_t invalid_commands;
    uint32_t timeout_releases;
} bridge_hid_state_t;

static inline bool bridge_hid_is_command(const char *line) {
    return line && strncmp(line, "hid ", 4) == 0;
}

static inline int bridge_hid_hex_digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static inline bool bridge_hid_parse_long(
    const char **cursor, long minimum, long maximum, int base, long *value
) {
    const char *p = *cursor;
    if (*p != ' ') return false;
    while (*p == ' ') p++;
    if (!*p) return false;
    char *end = NULL;
    long parsed = strtol(p, &end, base);
    if (end == p || (*end && *end != ' ')) return false;
    if (parsed < minimum || parsed > maximum) return false;
    *cursor = end;
    *value = parsed;
    return true;
}

static inline void bridge_hid_parse_command(
    const char *line, bridge_hid_command_t *command
) {
    memset(command, 0, sizeof(*command));
    if (!bridge_hid_is_command(line)) return;
    command->kind = BRIDGE_HID_CMD_INVALID;
    const char *args = line + 4;
    if (strcmp(args, "release") == 0) {
        command->kind = BRIDGE_HID_CMD_RELEASE;
        return;
    }
    if (strncmp(args, "kb ", 3) == 0) {
        const char *hex = args + 3;
        if (strlen(hex) != 2u * (1u + BRIDGE_HID_KEYS)) return;
        uint8_t bytes[1 + BRIDGE_HID_KEYS];
        for (unsigned i = 0; i < sizeof(bytes); i++) {
            int high = bridge_hid_hex_digit(hex[2 * i]);
            int low = bridge_hid_hex_digit(hex[2 * i + 1]);
            if (high < 0 || low < 0) return;
            bytes[i] = (uint8_t)((high << 4) | low);
        }
        command->modifiers = bytes[0];
        memcpy(command->keys, bytes + 1, BRIDGE_HID_KEYS);
        command->kind = BRIDGE_HID_CMD_KEYBOARD;
        return;
    }
    if (strncmp(args, "ms", 2) == 0) {
        const char *cursor = args + 2;
        long buttons, dx, dy, wheel, pan;
        if (!bridge_hid_parse_long(&cursor, 0, BRIDGE_HID_MOUSE_BUTTON_MASK, 16, &buttons) ||
            !bridge_hid_parse_long(&cursor, -BRIDGE_HID_COMMAND_DELTA_LIMIT,
                                   BRIDGE_HID_COMMAND_DELTA_LIMIT, 10, &dx) ||
            !bridge_hid_parse_long(&cursor, -BRIDGE_HID_COMMAND_DELTA_LIMIT,
                                   BRIDGE_HID_COMMAND_DELTA_LIMIT, 10, &dy) ||
            !bridge_hid_parse_long(&cursor, -127, 127, 10, &wheel) ||
            !bridge_hid_parse_long(&cursor, -127, 127, 10, &pan) ||
            *cursor) return;
        command->buttons = (uint8_t)buttons;
        command->dx = (int32_t)dx;
        command->dy = (int32_t)dy;
        command->wheel = (int32_t)wheel;
        command->pan = (int32_t)pan;
        command->kind = BRIDGE_HID_CMD_MOUSE;
    }
}

static inline int32_t bridge_hid_clamp(int32_t value, int32_t limit) {
    if (value > limit) return limit;
    if (value < -limit) return -limit;
    return value;
}

static inline bool bridge_hid_holding(const bridge_hid_state_t *state) {
    if (state->modifiers || state->buttons) return true;
    for (unsigned i = 0; i < BRIDGE_HID_KEYS; i++)
        if (state->keys[i]) return true;
    return false;
}

static inline bool bridge_hid_motion_pending(const bridge_hid_state_t *state) {
    return state->dx || state->dy || state->wheel || state->pan;
}

static inline bool bridge_hid_report_pending(const bridge_hid_state_t *state) {
    return state->keyboard_dirty || state->mouse_dirty ||
           bridge_hid_motion_pending(state);
}

/* Release everything. Already-idle state stays clean so repeated calls do
 * not emit redundant empty reports. Returns true when anything was held. */
static inline bool bridge_hid_release_all(bridge_hid_state_t *state) {
    bool held = bridge_hid_holding(state);
    bool keyboard_held = state->modifiers != 0;
    for (unsigned i = 0; i < BRIDGE_HID_KEYS; i++)
        if (state->keys[i]) keyboard_held = true;
    if (keyboard_held) state->keyboard_dirty = true;
    if (state->buttons) state->mouse_dirty = true;
    state->modifiers = 0;
    memset(state->keys, 0, sizeof(state->keys));
    state->buttons = 0;
    state->dx = state->dy = state->wheel = state->pan = 0;
    return held;
}

static inline void bridge_hid_apply(
    bridge_hid_state_t *state, const bridge_hid_command_t *command, uint32_t now
) {
    switch (command->kind) {
    case BRIDGE_HID_CMD_KEYBOARD:
        if (state->modifiers != command->modifiers ||
            memcmp(state->keys, command->keys, BRIDGE_HID_KEYS) != 0) {
            state->modifiers = command->modifiers;
            memcpy(state->keys, command->keys, BRIDGE_HID_KEYS);
            state->keyboard_dirty = true;
        }
        state->last_command_ms = now;
        break;
    case BRIDGE_HID_CMD_MOUSE:
        if (state->buttons != command->buttons) {
            state->buttons = command->buttons;
            state->mouse_dirty = true;
        }
        state->dx = bridge_hid_clamp(state->dx + command->dx, BRIDGE_HID_MOTION_LIMIT);
        state->dy = bridge_hid_clamp(state->dy + command->dy, BRIDGE_HID_MOTION_LIMIT);
        state->wheel = bridge_hid_clamp(state->wheel + command->wheel, BRIDGE_HID_MOTION_LIMIT);
        state->pan = bridge_hid_clamp(state->pan + command->pan, BRIDGE_HID_MOTION_LIMIT);
        state->last_command_ms = now;
        break;
    case BRIDGE_HID_CMD_RELEASE:
        bridge_hid_release_all(state);
        state->last_command_ms = now;
        break;
    case BRIDGE_HID_CMD_INVALID:
        state->invalid_commands++;
        break;
    case BRIDGE_HID_CMD_NONE:
    default:
        break;
    }
}

/* Called from the output loop. host_ok is false whenever the host may be gone
 * (DTR dropped, no armed bridge session, feature inactive). Returns true when
 * held input was released by this poll. */
static inline bool bridge_hid_poll(
    bridge_hid_state_t *state, bool host_ok, uint32_t now
) {
    if (!host_ok) return bridge_hid_release_all(state);
    if (bridge_hid_holding(state) &&
        (uint32_t)(now - state->last_command_ms) >= BRIDGE_HID_HOLD_TIMEOUT_MS) {
        state->timeout_releases++;
        return bridge_hid_release_all(state);
    }
    return false;
}

static inline bool bridge_hid_take_keyboard_report(
    bridge_hid_state_t *state, uint8_t report[BRIDGE_HID_KEYBOARD_REPORT_LEN]
) {
    if (!state->keyboard_dirty) return false;
    report[0] = state->modifiers;
    report[1] = 0;
    memcpy(report + 2, state->keys, BRIDGE_HID_KEYS);
    state->keyboard_dirty = false;
    return true;
}

static inline int8_t bridge_hid_take_axis(int32_t *pending) {
    int32_t chunk = bridge_hid_clamp(*pending, 127);
    *pending -= chunk;
    return (int8_t)chunk;
}

/* Motion larger than one report is split across consecutive reports. */
static inline bool bridge_hid_take_mouse_report(
    bridge_hid_state_t *state, uint8_t report[BRIDGE_HID_MOUSE_REPORT_LEN]
) {
    if (!state->mouse_dirty && !bridge_hid_motion_pending(state)) return false;
    report[0] = state->buttons;
    report[1] = (uint8_t)bridge_hid_take_axis(&state->dx);
    report[2] = (uint8_t)bridge_hid_take_axis(&state->dy);
    report[3] = (uint8_t)bridge_hid_take_axis(&state->wheel);
    report[4] = (uint8_t)bridge_hid_take_axis(&state->pan);
    state->mouse_dirty = false;
    return true;
}

/* A report the USB stack refused is restored so the next pump retries it.
 * Newer state wins: a keyboard retry only marks dirty, and refused motion is
 * added back to whatever arrived meanwhile. */
static inline void bridge_hid_restore_keyboard(bridge_hid_state_t *state) {
    state->keyboard_dirty = true;
}

static inline void bridge_hid_restore_mouse(
    bridge_hid_state_t *state, const uint8_t report[BRIDGE_HID_MOUSE_REPORT_LEN]
) {
    state->mouse_dirty = true;
    state->dx = bridge_hid_clamp(state->dx + (int8_t)report[1], BRIDGE_HID_MOTION_LIMIT);
    state->dy = bridge_hid_clamp(state->dy + (int8_t)report[2], BRIDGE_HID_MOTION_LIMIT);
    state->wheel = bridge_hid_clamp(state->wheel + (int8_t)report[3], BRIDGE_HID_MOTION_LIMIT);
    state->pan = bridge_hid_clamp(state->pan + (int8_t)report[4], BRIDGE_HID_MOTION_LIMIT);
}
