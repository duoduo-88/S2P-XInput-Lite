#pragma once
/* CDC command line assembly and hex payload parsing.
 *
 * Pure logic with no TinyUSB/FreeRTOS dependency so host tests can run it
 * directly. A line longer than CDC_LINE_MAX is rejected as a whole instead of
 * being cut short and executed, and a hex payload is accepted only when every
 * character is a hex digit, the length is even and it fits the buffer. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Longest command line, without its newline. Every queued command is copied
 * into a fixed line buffer of this size plus the terminator. */
#define CDC_LINE_MAX 255u

typedef enum {
    CDC_LINE_PENDING = 0,  /* character stored or ignored, line not finished */
    CDC_LINE_READY,        /* text holds one complete, non-empty line */
    CDC_LINE_TOO_LONG,     /* a finished line was longer than CDC_LINE_MAX */
} cdc_line_result_t;

typedef struct {
    char text[CDC_LINE_MAX + 1u];
    size_t length;
    size_t dropped;        /* characters past CDC_LINE_MAX in this line */
} cdc_line_t;

static inline void cdc_line_reset(cdc_line_t *line) {
    line->length = 0;
    line->dropped = 0;
    line->text[0] = '\0';
}

/* Feed one received character. After CDC_LINE_READY the caller uses text and
 * then calls cdc_line_reset; after CDC_LINE_TOO_LONG it reports the length
 * (cdc_line_length) and resets. Empty lines are ignored. */
static inline cdc_line_result_t cdc_line_feed(cdc_line_t *line, char c) {
    if (c == '\r') return CDC_LINE_PENDING;
    if (c == '\n') {
        line->text[line->length] = '\0';
        if (line->dropped) return CDC_LINE_TOO_LONG;
        return line->length ? CDC_LINE_READY : CDC_LINE_PENDING;
    }
    if (line->length < CDC_LINE_MAX) {
        line->text[line->length++] = c;
    } else if (line->dropped < SIZE_MAX) {
        line->dropped++;
    }
    return CDC_LINE_PENDING;
}

static inline size_t cdc_line_length(const cdc_line_t *line) {
    return line->length + line->dropped;
}

static inline int cdc_hex_digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* Decode a whole hex string into output. Returns the byte count, or 0 when
 * the text is empty, has an odd length, holds any non-hex character or does
 * not fit in capacity. Nothing partial is ever reported as valid. */
static inline size_t cdc_parse_hex_exact(
    const char *text, uint8_t *output, size_t capacity
) {
    if (!text || !output) return 0;
    size_t count = 0;
    while (text[0]) {
        if (!text[1] || count >= capacity) return 0;
        int high = cdc_hex_digit(text[0]);
        int low = cdc_hex_digit(text[1]);
        if (high < 0 || low < 0) return 0;
        output[count++] = (uint8_t)((high << 4) | low);
        text += 2;
    }
    return count;
}
