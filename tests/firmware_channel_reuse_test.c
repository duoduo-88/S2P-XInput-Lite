/* Slot teardown and reuse around the actual main.c functions. The Bluetooth
 * task and cdc_task run on different cores; each scenario replays one
 * interleaving of the two. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define MAX_CH 8
#define __ATOMIC_ACQUIRE 0
#define __ATOMIC_RELEASE 0
#ifdef _MSC_VER
#define __atomic_load_n(p, order) (*(p))
#define __atomic_store_n(p, value, order) (*(p) = (value))
#define __atomic_fetch_or(p, value, order) (*(p) |= (value))
static uint32_t exchange_u32(uint32_t *p, uint32_t value) {
    uint32_t old = *p; *p = value; return old;
}
#define __atomic_exchange_n(p, value, order) exchange_u32(p, value)
#endif
#define portENTER_CRITICAL(p) ((void)(p))
#define portEXIT_CRITICAL(p) ((void)(p))
typedef uint8_t esp_bd_addr_t[6];
typedef int esp_gatt_if_t;
typedef int standalone_output_mode_t;
typedef struct { uint8_t report_size, buttons1, buttons2; } xinput_report_t;
static struct { esp_gatt_if_t gattc_if; bool used, link_open;
                uint32_t generation; esp_bd_addr_t bda; } s_ch[MAX_CH];
static int s_in_mux, s_state_mux, s_pending_conn = -1;
static bool s_in_dirty[MAX_CH], s_mode_chord_report_pending[MAX_CH];
static uint32_t s_in_shadow[MAX_CH], s_last_input_digital[MAX_CH];
static bool s_last_input_digital_valid[MAX_CH];
static uint32_t s_last_input_report_time[MAX_CH];
static bool s_last_input_report_time_valid[MAX_CH];
static void *s_cdc_task_h;
static xinput_report_t s_pending_report;
static bool s_hid_report_dirty, s_idle_baseline_valid;
static bool s_mode_chord_is_armed, s_mode_switch_requested;
static int s_active_channel = -1, s_mode_chord_channel = -1;
static standalone_output_mode_t s_mode_chord_candidate;
static int64_t s_mode_chord_started_us;
static uint32_t s_mode_chord_release_mask, s_last_activity_ms, generations;
static bool s_standalone_auto_conn_pending;
static bool s_standalone_auto_conn_pair_required;
static char s_standalone_auto_conn[32];
static int connections;
static void xTaskNotifyGive(void *task) { (void)task; }
static uint32_t idle_now_ms(void) { return 1; }
static uint32_t next_channel_generation(void) { return ++generations; }
static void reset_gatt_output_channel(int ch, uint32_t generation) {
    (void)ch; (void)generation;
}
/* The scan callback's gate, called while cdc_task is inside do_conn. */
static void advertise(const char *request) {
    if (__atomic_load_n(&s_standalone_auto_conn_pending, __ATOMIC_ACQUIRE))
        return;
    for (int i = 0; i < MAX_CH; i++) if (s_ch[i].used) return;
    snprintf(s_standalone_auto_conn, sizeof(s_standalone_auto_conn),
             "%s", request);
    s_standalone_auto_conn_pending = true;
}
static void do_conn(char *args, bool pair_required) {
    assert(pair_required);
    advertise("1 other");
    assert(strcmp(args, "0 first") == 0); /* not rewritten while parsed */
    s_ch[0].used = true;
    s_pending_conn = 0;
    connections++;
}

#include "firmware_channel_reuse.inc"

int main(void) {
    /* cdc_task accepts a report from slot 3 just after its teardown. */
    s_ch[3].used = true;
    s_active_channel = 3;
    clear_channel_state(3);
    assert(s_active_channel == -1);
    s_active_channel = 3;
    s_pending_report.buttons2 = 0x10;
    s_hid_report_dirty = false;
    pump_forgotten_channels();
    assert(s_active_channel == -1);
    assert(s_pending_report.buttons2 == 0 && s_hid_report_dirty);
    /* Nothing left to forget: a new controller keeps its state. */
    s_active_channel = 3;
    pump_forgotten_channels();
    assert(s_active_channel == 3);

    s_standalone_auto_conn_pair_required = true;
    advertise("0 first");
    pump_standalone_auto_conn();
    assert(connections == 1 && !s_standalone_auto_conn_pending);
    s_pending_conn = -1; /* the open was handed to Bluedroid */
    advertise("0 first");
    pump_standalone_auto_conn();
    assert(connections == 1);

    /* A late open for the previous owner of a slot is not the new owner's. */
    esp_bd_addr_t old_owner = {1, 2, 3, 4, 5, 6};
    esp_bd_addr_t new_owner = {6, 5, 4, 3, 2, 1};
    memcpy(s_ch[0].bda, new_owner, sizeof(new_owner));
    assert(!open_event_matches_slot(0, old_owner));
    assert(open_event_matches_slot(0, new_owner));
    s_ch[0].used = false;
    assert(!open_event_matches_slot(0, new_owner));
    puts("firmware channel reuse: all scenarios passed");
    return 0;
}
