#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "cdc_command_line.h"

typedef struct {
    int ready;
    int too_long;
    size_t last_length;
    char last_text[CDC_LINE_MAX + 1u];
} feed_result_t;

static feed_result_t feed(cdc_line_t *line, const char *data, size_t size) {
    feed_result_t result;
    memset(&result, 0, sizeof(result));
    for (size_t i = 0; i < size; i++) {
        cdc_line_result_t status = cdc_line_feed(line, data[i]);
        if (status == CDC_LINE_READY) {
            result.ready++;
            snprintf(result.last_text, sizeof(result.last_text), "%s", line->text);
        } else if (status == CDC_LINE_TOO_LONG) {
            result.too_long++;
            result.last_length = cdc_line_length(line);
        }
        if (status != CDC_LINE_PENDING) cdc_line_reset(line);
    }
    return result;
}

static void test_lines(void) {
    cdc_line_t line;
    cdc_line_reset(&line);

    feed_result_t result = feed(&line, "status\r\n", 8);
    assert(result.ready == 1 && result.too_long == 0);
    assert(strcmp(result.last_text, "status") == 0);

    /* Empty lines and lone carriage returns are ignored. */
    result = feed(&line, "\n\r\n\r", 4);
    assert(result.ready == 0 && result.too_long == 0);

    /* A line split across reads is joined. */
    result = feed(&line, "wr 0 c 01", 9);
    assert(result.ready == 0);
    result = feed(&line, "02\n", 3);
    assert(result.ready == 1 && strcmp(result.last_text, "wr 0 c 0102") == 0);

    /* Exactly CDC_LINE_MAX characters is still accepted. */
    char longest[CDC_LINE_MAX + 2u];
    memset(longest, 'a', CDC_LINE_MAX);
    longest[CDC_LINE_MAX] = '\n';
    result = feed(&line, longest, CDC_LINE_MAX + 1u);
    assert(result.ready == 1 && result.too_long == 0);
    assert(strlen(result.last_text) == CDC_LINE_MAX);

    /* One more character rejects the whole line instead of cutting it. */
    char over[600];
    memset(over, 'b', sizeof(over));
    over[CDC_LINE_MAX + 1u] = '\n';
    result = feed(&line, over, CDC_LINE_MAX + 2u);
    assert(result.ready == 0 && result.too_long == 1);
    assert(result.last_length == CDC_LINE_MAX + 1u);

    /* A long line beyond the old 512-byte buffer reports its real length. */
    memset(over, 'b', sizeof(over));
    over[sizeof(over) - 1] = '\n';
    result = feed(&line, over, sizeof(over));
    assert(result.ready == 0 && result.too_long == 1);
    assert(result.last_length == sizeof(over) - 1u);

    /* The next line after a rejected one is clean. */
    result = feed(&line, "status\n", 7);
    assert(result.ready == 1 && strcmp(result.last_text, "status") == 0);
}

static void test_hex(void) {
    uint8_t output[4];
    memset(output, 0, sizeof(output));
    assert(cdc_parse_hex_exact("0aFf", output, sizeof(output)) == 2);
    assert(output[0] == 0x0a && output[1] == 0xff);
    assert(cdc_parse_hex_exact("00112233", output, sizeof(output)) == 4);
    assert(output[3] == 0x33);

    assert(cdc_parse_hex_exact("", output, sizeof(output)) == 0);
    assert(cdc_parse_hex_exact(NULL, output, sizeof(output)) == 0);
    assert(cdc_parse_hex_exact("abc", output, sizeof(output)) == 0);      /* odd */
    assert(cdc_parse_hex_exact("01zz", output, sizeof(output)) == 0);     /* non-hex */
    assert(cdc_parse_hex_exact("0102 3", output, sizeof(output)) == 0);   /* space */
    assert(cdc_parse_hex_exact("-1", output, sizeof(output)) == 0);       /* sign */
    assert(cdc_parse_hex_exact("+f", output, sizeof(output)) == 0);
    assert(cdc_parse_hex_exact(" f", output, sizeof(output)) == 0);
    assert(cdc_parse_hex_exact("0011223344", output, sizeof(output)) == 0); /* too long */
}

int main(void) {
    test_lines();
    test_hex();
    puts("all scenarios passed");
    return 0;
}
