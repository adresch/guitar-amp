/* Host tests for the ESP32 bridge core:  make -C firmware/esp32/host test */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "pa_bridge.h"

static int fails = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { printf("FAIL %s:%d  %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

/* ---------------------------------------------------------------- fake platform */
typedef struct {
    uint8_t ble[64][600]; size_t ble_len[64]; int ble_n;   /* notifications */
    uint8_t uart[8192]; size_t uart_n;                      /* bytes to the Daisy */
    bool connected;
    char name[24];
    uint32_t pairing_secs; int pairing_calls, forget_calls;
    uint8_t *ota_buf; uint32_t ota_size, ota_written; bool ota_begun, ota_ok_sha; int reboots;
} fake_t;

static bool f_notify(void *c, const uint8_t *p, size_t n) { fake_t *f = c; memcpy(f->ble[f->ble_n], p, n); f->ble_len[f->ble_n++] = n; return true; }
static void f_uart(void *c, const uint8_t *d, size_t n) { fake_t *f = c; memcpy(f->uart + f->uart_n, d, n); f->uart_n += n; }
static bool f_conn(void *c) { return ((fake_t *)c)->connected; }
static void f_get_name(void *c, char n[24]) { memcpy(n, ((fake_t *)c)->name, 24); }
static bool f_set_name(void *c, const char n[24]) { memcpy(((fake_t *)c)->name, n, 24); return true; }
static void f_forget(void *c) { ((fake_t *)c)->forget_calls++; }
static void f_pair(void *c, uint32_t s) { fake_t *f = c; f->pairing_secs = s; f->pairing_calls++; }
static bool f_pairing_open(void *c) { return ((fake_t *)c)->pairing_secs > 0; }
static uint8_t f_a2dp(void *c) { (void)c; return 0; }
static int8_t f_rssi(void *c) { (void)c; return -60; }
static bool f_ota_begin(void *c, uint32_t size) { fake_t *f = c; free(f->ota_buf); f->ota_buf = malloc(size); f->ota_size = size; f->ota_written = 0; f->ota_begun = true; return true; }
static bool f_ota_write(void *c, const uint8_t *d, size_t n) { fake_t *f = c; memcpy(f->ota_buf + f->ota_written, d, n); f->ota_written += (uint32_t)n; return true; }
static bool f_ota_finish(void *c, const uint8_t sha[32]) { fake_t *f = c; (void)sha; return f->ota_ok_sha; }
static void f_ota_abort(void *c) { ((fake_t *)c)->ota_begun = false; }
static void f_reboot(void *c, uint32_t ms) { (void)ms; ((fake_t *)c)->reboots++; }

static fake_t F;
static pa_bridge_t B;

static void setup(uint16_t mtu)
{
    memset(&F, 0, sizeof F);
    F.connected = true;
    strcpy(F.name, "PocketAmp-3F2A");
    /* named fields, so a hook added to pa_bridge_hooks_t can't shift the others */
    pa_bridge_hooks_t h = {.ctx = &F, .ble_notify = f_notify, .uart_write = f_uart, .ble_connected = f_conn,
                           .get_name = f_get_name, .set_name = f_set_name, .forget_all = f_forget,
                           .open_pairing = f_pair, .pairing_open = f_pairing_open, .a2dp_state = f_a2dp,
                           .a2dp_codec = f_a2dp, .rssi = f_rssi, .ota_begin = f_ota_begin, .ota_write = f_ota_write,
                           .ota_finish = f_ota_finish, .ota_abort = f_ota_abort, .reboot_later = f_reboot};
    const uint8_t fw[3] = {0, 1, 0};
    pa_bridge_init(&B, &h, fw);
    pa_bridge_set_mtu(&B, mtu);
}
static void clear_out(void) { F.ble_n = 0; F.uart_n = 0; }

/* phone -> bridge: split a frame into BLE packets exactly like the app will */
static uint8_t app_ctr = 0;
static void app_send(const uint8_t *frame, size_t len, uint16_t mtu)
{
    size_t chunk = mtu - 4u, off = 0;
    int first = 1;
    do {
        uint8_t pkt[600];
        size_t n = len - off < chunk ? len - off : chunk;
        pkt[0] = (uint8_t)((app_ctr & 0x3F) | (first ? 0x80 : 0) | (off + n == len ? 0x40 : 0));
        memcpy(pkt + 1, frame + off, n);
        pa_bridge_ble_rx(&B, pkt, n + 1);
        app_ctr = (uint8_t)((app_ctr + 1) & 0x3F);
        off += n; first = 0;
    } while (off < len);
}

/* bridge -> phone: reassemble notifications into frames */
static int app_frames(uint8_t out[][PA_MAX_FRAME], size_t *lens, int max)
{
    int n = 0; size_t cur = 0; uint8_t expect = 0; int active = 0;
    for (int i = 0; i < F.ble_n && n < max; i++) {
        uint8_t h = F.ble[i][0];
        if (h & 0x80) { active = 1; cur = 0; }
        else if (!active || (h & 0x3F) != expect) { active = 0; continue; }
        expect = (uint8_t)(((h & 0x3F) + 1) & 0x3F);
        memcpy(out[n] + cur, F.ble[i] + 1, F.ble_len[i] - 1); cur += F.ble_len[i] - 1;
        if (h & 0x40) { lens[n++] = cur; active = 0; }
    }
    return n;
}

/* bytes the bridge wrote to the Daisy, decoded into frames */
static int daisy_frames(uint8_t out[][PA_MAX_FRAME], size_t *lens, int max)
{
    int n = 0; size_t start = 0;
    for (size_t i = 0; i < F.uart_n && n < max; i++) {
        if (F.uart[i]) continue;
        lens[n] = pa_cobs_decode(F.uart + start, i - start, out[n], PA_MAX_FRAME);
        n++; start = i + 1;
    }
    return n;
}

static size_t frame(uint8_t *buf, uint8_t type, uint8_t seq, const void *p, uint16_t len)
{
    return pa_frame_build(buf, PA_MAX_FRAME, type, seq, p, len);
}

/* Daisy -> bridge: COBS-encode and feed in odd-sized pieces */
static void daisy_send(const uint8_t *fr, size_t len)
{
    uint8_t enc[PA_COBS_MAX(PA_MAX_FRAME)];
    size_t e = pa_cobs_encode(fr, len, enc, sizeof enc);
    for (size_t off = 0; off < e; off += 7) pa_bridge_uart_rx(&B, enc + off, e - off < 7 ? e - off : 7);
}

static uint8_t got[16][PA_MAX_FRAME];
static size_t gl[16];

int main(void)
{
    uint8_t fr[PA_MAX_FRAME];
    pa_frame_t f;
    const uint16_t mtus[] = {23, 185, 247};

    for (int m = 0; m < 3; m++) {
        uint16_t mtu = mtus[m];
        setup(mtu);

        /* ---- phone -> Daisy: small and preset-sized frames arrive intact */
        pa_set_param_t sp = {2, 1, 6.5f};
        size_t n = frame(fr, PA_SET_PARAM, 0, &sp, sizeof sp);
        app_send(fr, n, mtu);
        uint8_t big[523]; for (int i = 0; i < 523; i++) big[i] = (uint8_t)(i * 7);
        size_t n2 = frame(got[15], PA_SAVE_PRESET, 9, big, sizeof big);
        app_send(got[15], n2, mtu);
        int k = daisy_frames(got, gl, 4);
        CHECK(k == 2);
        CHECK(gl[0] == n && memcmp(got[0], fr, n) == 0);
        CHECK(gl[1] == n2 && pa_frame_parse(got[1], gl[1], &f) == PA_OK && f.type == PA_SAVE_PRESET && f.len == 523);
        CHECK(F.ble_n == 0);

        /* ---- Daisy -> phone: a burst of frames, fragmented to the MTU */
        clear_out();
        uint8_t pd[523]; memset(pd, 0xAB, sizeof pd); pd[5] = 0;   /* include a zero byte */
        pa_ack_t a = {PA_OK, 0};
        n = frame(fr, PA_ACK, 9, &a, sizeof a); daisy_send(fr, n);
        n = frame(fr, PA_PRESET_DATA, 10, pd, sizeof pd); daisy_send(fr, n);
        uint8_t st[12] = {255}; n = frame(fr, PA_STATUS, 0, st, sizeof st); daisy_send(fr, n);
        k = app_frames(got, gl, 8);
        CHECK(k == 3);
        CHECK(pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.type == PA_ACK && f.seq == 9);
        CHECK(pa_frame_parse(got[1], gl[1], &f) == PA_OK && f.type == PA_PRESET_DATA && f.len == 523 && f.payload[5] == 0);
        CHECK(pa_frame_parse(got[2], gl[2], &f) == PA_OK && f.type == PA_STATUS);
        for (int i = 0; i < F.ble_n; i++) CHECK(F.ble_len[i] <= (size_t)(mtu - 3));
        CHECK(F.uart_n == 0);
    }

    setup(185);
    /* ---- local: BT_GET_INFO answered by the ESP32, never forwarded */
    size_t n = frame(fr, PA_BT_GET_INFO, 33, NULL, 0);
    app_send(fr, n, 185);
    int k = app_frames(got, gl, 4);
    CHECK(k == 1 && F.uart_n == 0);
    CHECK(pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.type == PA_BT_INFO && f.seq == 33 && f.len == 31);
    CHECK(strcmp((const char *)f.payload, "PocketAmp-3F2A") == 0 && f.payload[28] == 1 && (int8_t)f.payload[26] == -60);

    /* ---- local: rename, forget */
    clear_out();
    char nm[24] = "Stage amp";
    n = frame(fr, PA_BT_SET_NAME, 34, nm, 24); app_send(fr, n, 185);
    k = app_frames(got, gl, 4);
    CHECK(k == 1 && pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.type == PA_ACK && f.payload[0] == PA_OK);
    CHECK(strcmp(F.name, "Stage amp") == 0);
    n = frame(fr, PA_BT_FORGET_ALL, 35, NULL, 0); app_send(fr, n, 185);
    CHECK(F.forget_calls == 1);

    /* ---- Daisy asks for pairing (both buttons held); ACK goes back to the Daisy */
    clear_out();
    uint8_t on = 1;
    n = frame(fr, PA_BT_PAIRING, 5, &on, 1); daisy_send(fr, n);
    CHECK(F.pairing_calls == 1 && F.pairing_secs == PA_PAIRING_SECONDS && F.ble_n == 0);
    k = daisy_frames(got, gl, 4);
    CHECK(k == 1 && pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.type == PA_ACK && f.seq == 5);

    /* ---- BT_INFO event to both sides */
    clear_out();
    pa_bridge_send_bt_info(&B, PA_SIDES_BOTH);
    CHECK(app_frames(got, gl, 4) == 1 && daisy_frames(got + 4, gl + 4, 4) == 1);
    CHECK(pa_frame_parse(got[4], gl[4], &f) == PA_OK && f.type == PA_BT_INFO && f.seq == 0);

    /* ---- not connected: Daisy frames are dropped, not queued */
    clear_out();
    F.connected = false;
    n = frame(fr, PA_STATUS, 0, NULL, 0); daisy_send(fr, n);
    CHECK(F.ble_n == 0 && B.dropped > 0);
    F.connected = true;

    /* ---- a lost BLE fragment drops only that frame */
    clear_out();
    uint8_t big[300]; memset(big, 1, sizeof big);
    n = frame(fr, PA_SAVE_PRESET, 3, big, sizeof big);
    uint8_t pkt[200];
    pkt[0] = 0x80 | 10; memcpy(pkt + 1, fr, 180); pa_bridge_ble_rx(&B, pkt, 181);       /* first */
    pkt[0] = 0x40 | 12; memcpy(pkt + 1, fr + 180, n - 180); pa_bridge_ble_rx(&B, pkt, n - 180 + 1);  /* ctr 11 lost */
    CHECK(F.uart_n == 0);
    app_ctr = 20;
    n = frame(fr, PA_PING, 4, NULL, 0); app_send(fr, n, 185);
    CHECK(daisy_frames(got, gl, 4) == 1);

    /* ---- OTA: begin, chunks (with a repeated one), end */
    clear_out();
    const uint32_t size = 5000;
    uint8_t img[5000]; for (uint32_t i = 0; i < size; i++) img[i] = (uint8_t)(i ^ (i >> 8));
    uint8_t beg[36] = {0}; memcpy(beg, &size, 4);
    n = frame(fr, PA_ESP_FW_BEGIN, 40, beg, 36); app_send(fr, n, 185);
    k = app_frames(got, gl, 8);
    CHECK(k >= 1 && pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.type == PA_ACK && f.payload[0] == PA_OK);
    CHECK(F.ota_begun);
    int acks = 0;
    uint8_t seq = 41;
    for (uint32_t off = 0; off < size; off += 400) {
        uint8_t ch[404]; uint32_t len = size - off < 400 ? size - off : 400;
        memcpy(ch, &off, 4); memcpy(ch + 4, img + off, len);
        clear_out();
        n = frame(fr, PA_ESP_FW_CHUNK, seq++, ch, (uint16_t)(len + 4)); app_send(fr, n, 185);
        if (off == 800) app_send(fr, n, 185);   /* retry of the same chunk: ignored */
        int c = app_frames(got, gl, 8);
        for (int i = 0; i < c; i++) if (pa_frame_parse(got[i], gl[i], &f) == PA_OK && f.type == PA_ACK) { acks++; CHECK(f.payload[0] == PA_OK); }
    }
    CHECK(acks == 2);   /* 13 chunks -> ACKs on the 8th (end of the first window) and the last */
    CHECK(F.ota_written == size && memcmp(F.ota_buf, img, size) == 0);
    clear_out();
    F.ota_ok_sha = true;
    n = frame(fr, PA_ESP_FW_END, seq++, NULL, 0); app_send(fr, n, 185);
    k = app_frames(got, gl, 8);
    int ok_ack = 0, done = 0;
    for (int i = 0; i < k; i++) {
        pa_frame_parse(got[i], gl[i], &f);
        if (f.type == PA_ACK && f.payload[0] == PA_OK) ok_ack = 1;
        if (f.type == PA_ESP_FW_PROGRESS && f.payload[1] == 4) done = 1;
    }
    CHECK(ok_ack && done && F.reboots == 1);

    /* ---- OTA with a lost chunk: the window is resent and the update goes on */
    n = frame(fr, PA_ESP_FW_BEGIN, 50, beg, 36); app_send(fr, n, 185);
    CHECK(F.ota_begun && F.ota_written == 0);
    int wrong = 0, oks = 0;
    for (int pass = 0; pass < 2; pass++) {               /* pass 0 loses chunk 3; pass 1 resends the window */
        clear_out();
        for (uint32_t c = 0; c < 8; c++) {
            if (pass == 0 && c == 3) continue;
            uint32_t o = c * 400; uint8_t ch[404];
            memcpy(ch, &o, 4); memcpy(ch + 4, img + o, 400);
            n = frame(fr, PA_ESP_FW_CHUNK, (uint8_t)(100 + 8 * pass + c), ch, 404); app_send(fr, n, 185);
        }
        k = app_frames(got, gl, 16);
        for (int i = 0; i < k; i++) {
            pa_frame_parse(got[i], gl[i], &f);
            if (f.type == PA_ACK && f.payload[0] == PA_ERR_WRONG_STATE) wrong++;
            if (f.type == PA_ACK && f.payload[0] == PA_OK) { oks++; CHECK(f.seq == 100 + 8 * pass + 7); }
            CHECK(!(f.type == PA_ESP_FW_PROGRESS && f.payload[1] == 255));   /* no abort */
        }
    }
    CHECK(wrong == 4 && oks == 1 && F.ota_begun);         /* chunks 4-7 refused once; window end ACKed on the resend */
    CHECK(F.ota_written == 3200 && memcmp(F.ota_buf, img, 3200) == 0);

    /* ---- OTA with a bad hash */
    F.ota_ok_sha = false;
    for (uint32_t o = 3200; o < size; o += 400) {
        uint8_t ch[404]; uint32_t len = size - o < 400 ? size - o : 400;
        memcpy(ch, &o, 4); memcpy(ch + 4, img + o, len);
        n = frame(fr, PA_ESP_FW_CHUNK, 120, ch, (uint16_t)(len + 4)); app_send(fr, n, 185);
    }
    clear_out();
    n = frame(fr, PA_ESP_FW_END, 62, NULL, 0); app_send(fr, n, 185);
    k = app_frames(got, gl, 8);
    int bad = 0;
    for (int i = 0; i < k; i++) { pa_frame_parse(got[i], gl[i], &f); if (f.type == PA_ACK && f.payload[0] != PA_OK) bad = 1; }
    CHECK(bad && F.reboots == 1);
    clear_out();
    n = frame(fr, PA_ESP_FW_END, 63, NULL, 0); app_send(fr, n, 185);   /* nothing in progress any more */
    k = app_frames(got, gl, 8);
    CHECK(k == 1 && pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.payload[0] == PA_ERR_WRONG_STATE);

    /* ---- unknown local type, garbage on the UART */
    clear_out();
    n = frame(fr, 0xEE, 70, NULL, 0); app_send(fr, n, 185);
    k = app_frames(got, gl, 4);
    CHECK(k == 1 && pa_frame_parse(got[0], gl[0], &f) == PA_OK && f.payload[0] == PA_ERR_UNKNOWN_TYPE);
    clear_out();
    uint8_t junk[3000]; for (int i = 0; i < 3000; i++) junk[i] = (uint8_t)(1 + i % 200);
    pa_bridge_uart_rx(&B, junk, sizeof junk);
    uint8_t z = 0; pa_bridge_uart_rx(&B, &z, 1);   /* overflowed block is discarded */
    n = frame(fr, PA_STATUS, 0, NULL, 0); daisy_send(fr, n);
    CHECK(app_frames(got, gl, 4) == 1);

    free(F.ota_buf);
    printf(fails ? "%d of %d bridge checks FAILED\n" : "all %d bridge checks passed\n", fails ? fails : checks, checks);
    return fails != 0;
}
