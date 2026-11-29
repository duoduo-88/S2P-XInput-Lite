#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "tinyusb.h"

typedef enum {
    STANDALONE_OUTPUT_BRIDGE = 0,
    STANDALONE_OUTPUT_HID = 2,
} standalone_output_mode_t;

typedef void (*standalone_xinput_wakeup_cb_t)(void);

typedef struct {
    uint32_t busy_events;
    uint32_t pending_overwrites;
    uint32_t wait_samples;
    uint32_t wait_max_us;
    uint64_t wait_total_us;
} standalone_usb_latency_metrics_t;

standalone_output_mode_t standalone_output_mode_load(void);
esp_err_t standalone_output_mode_store(standalone_output_mode_t mode);
/* Values 1 and 3 are decoded only while loading legacy NVS data. */
const char *standalone_output_mode_migration(void);
const char *standalone_usb_serial(void);
/* Optional Bridge-mode USB keyboard/mouse (NVS key bridge_hid). */
bool standalone_bridge_hid_load(void);
esp_err_t standalone_bridge_hid_store(bool enabled);
/* Call before standalone_xinput_configure; applies only to Bridge mode. */
void standalone_xinput_request_bridge_hid(bool enabled);
bool standalone_xinput_bridge_hid_active(void);
/* "hid ..." CDC line; safe to call from the CDC RX callback. */
void standalone_xinput_bridge_hid_command(const char *line);
/* host_ok: armed bridge host session with a live CDC link. */
void standalone_xinput_bridge_hid_pump(bool host_ok);
void standalone_xinput_bridge_hid_stats(
    uint32_t *invalid_commands, uint32_t *timeout_releases
);
void standalone_xinput_configure(
    tinyusb_config_t *config, standalone_output_mode_t mode
);
void standalone_xinput_observe_mode_chord(
    int channel, const uint8_t *payload, size_t length
);
void standalone_xinput_set_wakeup_cb(
    standalone_xinput_wakeup_cb_t callback
);
void standalone_xinput_get_latency_metrics(
    standalone_usb_latency_metrics_t *metrics
);
void standalone_xinput_reset_latency_metrics(void);
uint32_t standalone_xinput_recovery_release_mask(int channel);
void standalone_xinput_accept_switch_report(
    int channel, const uint8_t *payload, size_t length,
    uint32_t recovery_release_mask
);
bool standalone_xinput_can_accept_input(void);
void standalone_xinput_forget_channel(int channel);
void standalone_xinput_pump(void);
bool standalone_xinput_idle_disconnect_due(void);
bool standalone_xinput_take_rumble(uint8_t *large_motor, uint8_t *small_motor);
#define STANDALONE_USB_HID_REPORT_SIZE 13
bool standalone_xinput_apply_profile_json(
    const uint8_t *json, size_t length
);
bool standalone_xinput_validate_profile_json(
    const uint8_t *json, size_t length
);
void standalone_xinput_get_rumble_config(
    uint16_t *lf_frequency,
    uint16_t *hf_frequency,
    uint16_t *max_amplitude,
    float *lf_strength,
    float *hf_strength,
    float *lf_curve,
    float *hf_curve,
    float *lf_to_hf,
    float *hf_to_lf
);
void standalone_xinput_set_rumble_ratio(float ratio);
void standalone_xinput_format_runtime_status(char *output, size_t size);
bool standalone_xinput_format_algorithm_test(
    const char *arguments, char *output, size_t size
);
bool standalone_xinput_format_gyro_test(
    const char *arguments, char *output, size_t size
);
