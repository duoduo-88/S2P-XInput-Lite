#include <assert.h>
#include <stdio.h>
#include "bridge_hid_output.h"

static bridge_hid_command_t parse(const char *line) {
    bridge_hid_command_t command;
    bridge_hid_parse_command(line, &command);
    return command;
}

static void apply_line(bridge_hid_state_t *state, const char *line, uint32_t now) {
    bridge_hid_command_t command = parse(line);
    bridge_hid_apply(state, &command, now);
}

static void test_parsing(void) {
    assert(!bridge_hid_is_command("host ping 1"));
    assert(parse("status").kind == BRIDGE_HID_CMD_NONE);
    assert(parse("hid release").kind == BRIDGE_HID_CMD_RELEASE);
    assert(parse("hid release now").kind == BRIDGE_HID_CMD_INVALID);

    bridge_hid_command_t kb = parse("hid kb 02040000000000");
    assert(kb.kind == BRIDGE_HID_CMD_KEYBOARD);
    assert(kb.modifiers == 0x02 && kb.keys[0] == 0x04 && kb.keys[5] == 0);
    kb = parse("hid kb e12c1a161a07ff");
    assert(kb.kind == BRIDGE_HID_CMD_KEYBOARD && kb.modifiers == 0xe1);
    assert(kb.keys[0] == 0x2c && kb.keys[5] == 0xff);
    assert(parse("hid kb 020400000000").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid kb 0204000000000000").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid kb 020400000000zz").kind == BRIDGE_HID_CMD_INVALID);

    bridge_hid_command_t ms = parse("hid ms 1f -300 25 -1 1");
    assert(ms.kind == BRIDGE_HID_CMD_MOUSE && ms.buttons == 0x1f);
    assert(ms.dx == -300 && ms.dy == 25 && ms.wheel == -1 && ms.pan == 1);
    assert(parse("hid ms 20 0 0 0 0").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid ms 1 0 0 128 0").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid ms 1 40000 0 0 0").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid ms 1 0 0 0").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid ms 1 0 0 0 0 9").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid msx 1 0 0 0 0").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid ms 1 2x 0 0 0").kind == BRIDGE_HID_CMD_INVALID);
    assert(parse("hid nope").kind == BRIDGE_HID_CMD_INVALID);
}

static void test_keyboard_reports_and_timeout(void) {
    bridge_hid_state_t state = {0};
    uint8_t report[BRIDGE_HID_KEYBOARD_REPORT_LEN];
    assert(!bridge_hid_take_keyboard_report(&state, report));

    apply_line(&state, "hid kb 00040000000000", 1000);
    assert(bridge_hid_holding(&state));
    assert(bridge_hid_take_keyboard_report(&state, report));
    assert(report[0] == 0 && report[1] == 0 && report[2] == 0x04 && report[7] == 0);
    assert(!bridge_hid_take_keyboard_report(&state, report));

    /* An identical keepalive refreshes the lease but emits no new report. */
    apply_line(&state, "hid kb 00040000000000", 1200);
    assert(!state.keyboard_dirty);
    assert(!bridge_hid_poll(&state, true, 1699));
    assert(bridge_hid_holding(&state));
    /* Silence past the hold timeout releases the key exactly once. */
    assert(bridge_hid_poll(&state, true, 1700));
    assert(!bridge_hid_holding(&state) && state.timeout_releases == 1);
    assert(bridge_hid_take_keyboard_report(&state, report));
    for (unsigned i = 0; i < sizeof(report); i++) assert(report[i] == 0);
    assert(!bridge_hid_poll(&state, true, 5000));
    assert(!bridge_hid_take_keyboard_report(&state, report));

    /* An idle lease never times out or emits reports. */
    assert(!bridge_hid_poll(&state, true, 900000));
    assert(state.timeout_releases == 1);

    /* Losing the host releases immediately. */
    apply_line(&state, "hid kb 02000000000000", 6000);
    assert(bridge_hid_take_keyboard_report(&state, report) && report[0] == 0x02);
    assert(bridge_hid_poll(&state, false, 6001));
    assert(bridge_hid_take_keyboard_report(&state, report) && report[0] == 0);

    /* A refused report is retried with the newest state. */
    apply_line(&state, "hid kb 00040000000000", 7000);
    assert(bridge_hid_take_keyboard_report(&state, report));
    bridge_hid_restore_keyboard(&state);
    apply_line(&state, "hid kb 00050000000000", 7001);
    assert(bridge_hid_take_keyboard_report(&state, report) && report[2] == 0x05);

    /* Explicit release clears the keyboard. */
    apply_line(&state, "hid release", 7002);
    assert(bridge_hid_take_keyboard_report(&state, report) && report[2] == 0);
    apply_line(&state, "hid release", 7003);
    assert(!bridge_hid_take_keyboard_report(&state, report));

    apply_line(&state, "hid kb bad", 7004);
    assert(state.invalid_commands == 1);
}

static void test_mouse_reports(void) {
    bridge_hid_state_t state = {0};
    uint8_t report[BRIDGE_HID_MOUSE_REPORT_LEN];
    assert(!bridge_hid_take_mouse_report(&state, report));

    apply_line(&state, "hid ms 1 0 0 0 0", 100);
    assert(bridge_hid_take_mouse_report(&state, report));
    assert(report[0] == 1 && report[1] == 0 && report[2] == 0);
    assert(!bridge_hid_take_mouse_report(&state, report));

    /* Motion accumulates and large moves split into 127-count chunks. */
    apply_line(&state, "hid ms 1 200 -10 0 0", 101);
    apply_line(&state, "hid ms 1 100 -5 1 -1", 102);
    assert(bridge_hid_take_mouse_report(&state, report));
    assert(report[0] == 1 && (int8_t)report[1] == 127 && (int8_t)report[2] == -15);
    assert((int8_t)report[3] == 1 && (int8_t)report[4] == -1);
    assert(bridge_hid_take_mouse_report(&state, report));
    assert((int8_t)report[1] == 127 && report[2] == 0);
    assert(bridge_hid_take_mouse_report(&state, report));
    assert((int8_t)report[1] == 46);
    assert(!bridge_hid_take_mouse_report(&state, report));

    /* Refused motion is added back to newer motion, not lost. */
    apply_line(&state, "hid ms 1 10 0 0 0", 103);
    assert(bridge_hid_take_mouse_report(&state, report));
    bridge_hid_restore_mouse(&state, report);
    apply_line(&state, "hid ms 1 5 0 0 0", 104);
    assert(bridge_hid_take_mouse_report(&state, report) && (int8_t)report[1] == 15);

    /* Accumulated motion is bounded. */
    for (int i = 0; i < 10; i++) apply_line(&state, "hid ms 1 30000 0 0 0", 105);
    assert(state.dx == BRIDGE_HID_MOTION_LIMIT);

    /* A held button times out; pending motion is discarded with it. */
    assert(bridge_hid_poll(&state, true, 105 + BRIDGE_HID_HOLD_TIMEOUT_MS));
    assert(state.dx == 0 && state.buttons == 0);
    assert(bridge_hid_take_mouse_report(&state, report));
    assert(report[0] == 0 && report[1] == 0);
    assert(!bridge_hid_take_mouse_report(&state, report));

    /* Motion alone (no button) does not arm the hold timeout. */
    apply_line(&state, "hid ms 0 3 0 0 0", 2000);
    assert(!bridge_hid_holding(&state) && bridge_hid_report_pending(&state));
    assert(!bridge_hid_poll(&state, true, 9000));
    assert(bridge_hid_take_mouse_report(&state, report) && report[1] == 3);
}

int main(void) {
    test_parsing();
    test_keyboard_reports_and_timeout();
    test_mouse_reports();
    puts("bridge hid output: all scenarios passed");
    return 0;
}
