/* Host-side tests for pa_protocol.h:  cc -std=c99 -Wall -Wextra -I.. test_protocol.c -o t && ./t */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "pa_protocol.h"

static int fails = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static void cobs_roundtrip(const uint8_t *in, size_t n)
{
    uint8_t enc[PA_COBS_MAX(2000)], dec[2000];
    size_t e = pa_cobs_encode(in, n, enc, sizeof enc);
    CHECK(e > 0 && enc[e - 1] == 0);
    for (size_t i = 0; i + 1 < e; i++) CHECK(enc[i] != 0);     /* no zero before the delimiter */
    size_t d = pa_cobs_decode(enc, e - 1, dec, sizeof dec);
    CHECK(d == n && memcmp(in, dec, n) == 0);
}

int main(void)
{
    /* CRC-16/CCITT-FALSE check value */
    CHECK(pa_crc16((const uint8_t *)"123456789", 9) == 0x29B1);

    /* wire sizes */
    CHECK(sizeof(pa_slot_t) == 60);
    CHECK(sizeof(pa_preset_t) == 520);
    CHECK(sizeof(pa_preset_data_t) == 523);
    CHECK(sizeof(pa_set_param_t) == 6);
    CHECK(sizeof(pa_hello_resp_t) == 27);
    CHECK(sizeof(pa_ack_t) == 3);

    /* frame round trip + corruption detection */
    pa_set_param_t sp = { 3, 1, 0.7f };
    uint8_t fr[PA_MAX_FRAME];
    size_t n = pa_frame_build(fr, sizeof fr, PA_SET_PARAM, 42, &sp, sizeof sp);
    CHECK(n == sizeof sp + PA_FRAME_OVERHEAD);
    pa_frame_t f;
    CHECK(pa_frame_parse(fr, n, &f) == PA_OK);
    CHECK(f.type == PA_SET_PARAM && f.seq == 42 && f.len == sizeof sp);
    pa_set_param_t back; memcpy(&back, f.payload, sizeof back);
    CHECK(back.slot == 3 && back.param == 1 && back.value == 0.7f);
    fr[5] ^= 0x01;
    CHECK(pa_frame_parse(fr, n, &f) == PA_ERR_BAD_FRAME);
    CHECK(pa_frame_build(fr, sizeof fr, PA_ACK, 1, NULL, PA_MAX_PAYLOAD + 1) == 0);

    /* full-size preset frame through COBS */
    pa_preset_t pr; memset(&pr, 0, sizeof pr);
    pr.format = PA_PRESET_FORMAT;
    strcpy(pr.name, "Sunday clean");
    pr.slots[3].type_id = 0x0301; pr.slots[3].enabled = 1;
    pa_preset_data_t pd; memset(&pd, 0, sizeof pd);
    memcpy(pd.preset, &pr, sizeof pr);
    CHECK(sizeof pd.preset == sizeof(pa_preset_t));
    n = pa_frame_build(fr, sizeof fr, PA_PRESET_DATA, 7, &pd, sizeof pd);
    CHECK(n == 529);
    cobs_roundtrip(fr, n);

    /* COBS edge cases */
    uint8_t buf[2000];
    cobs_roundtrip(buf, 0);
    memset(buf, 0, 10);  cobs_roundtrip(buf, 10);
    for (int i = 0; i < 2000; i++) buf[i] = (uint8_t)(1 + i % 255);
    cobs_roundtrip(buf, 254); cobs_roundtrip(buf, 255); cobs_roundtrip(buf, 508); cobs_roundtrip(buf, 2000);
    srand(1);
    for (int t = 0; t < 2000; t++) {
        size_t len = (size_t)(rand() % 1100);
        for (size_t i = 0; i < len; i++) buf[i] = (uint8_t)(rand() % 4 == 0 ? 0 : rand());
        cobs_roundtrip(buf, len);
    }

    CHECK(pa_is_esp_local(PA_BT_INFO) && !pa_is_esp_local(PA_SET_PARAM));
    CHECK(PA_TYPE_CATEGORY(0x0301) == PA_CAT_AMP);

    printf(fails ? "%d FAILURES\n" : "all protocol tests passed\n", fails);
    return fails != 0;
}
